"""Isolated Go/Python HTTPS contract drill; invoke explicitly with a test binary.

No UI, installed slicer, workstation configuration or existing vault is used.
Secrets and matching codes travel only over private pipes/HTTPS, not stdout.
"""
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import selectors
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import FastAPI
import httpx2 as httpx
from sqlmodel import Session, select
import uvicorn

import auth
import preset_routes
from models import UserAccount
from session_service import cookie_policy, create_browser_session
from test_printer_presets import vault


def certificate(directory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MakersVault isolated fixture")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1))
            .not_valid_after(now+timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True).sign(key, hashes.SHA256()))
    certfile, keyfile = directory / "server.pem", directory / "key.pem"
    certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    keyfile.chmod(0o600)
    return certfile, keyfile


def read_record(process):
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        if not selector.select(15):
            raise AssertionError("Bridge fixture response deadline")
        line = process.stdout.readline(16385)
    if not line or len(line) > 16384:
        raise AssertionError("Invalid bridge fixture response")
    return json.loads(line)


def run(binary):
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError("Explicit bridge test executable required")
    with tempfile.TemporaryDirectory(prefix="mv-preset-wire-") as temporary:
        root = Path(temporary)
        fixture = vault.__wrapped__(root)
        state = next(fixture)
        auth.engine = preset_routes.engine = state.engine
        certfile, keyfile = certificate(root)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
        os.environ["CORS_ORIGINS"] = origin
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        api.router.routes.extend(preset_routes.router.routes)
        app.mount("/api", api)
        config = uvicorn.Config(app, ssl_certfile=str(certfile), ssl_keyfile=str(keyfile),
                                access_log=False, log_level="critical", log_config=None)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.02)
            assert server.started, "Isolated API did not start"
            created = create_browser_session(state.engine, user_id=state.principal.user_id,
                                             client_address=None, user_agent=None)
            context = ssl.create_default_context(cafile=str(certfile))
            with httpx.Client(base_url=origin+"/api", verify=context, trust_env=False, timeout=15,
                              headers={"Origin": origin, "X-CSRF-Token": created.csrf_token}) as browser:
                browser.cookies.set(cookie_policy().session_name, created.secret)
                for adapter in ("bambu", "orca", "prusa"):
                    response = browser.post("/preset-imports", json={"adapter_id": adapter})
                    assert response.status_code == 201, f"Session-owned request creation failed: HTTP {response.status_code}"
                    request = response.json()
                    candidate = json.loads((Path(__file__).parent / "fixtures" / f"preset-{adapter}-v1.json").read_text())
                    process = subprocess.Popen([str(binary), "--preset-api-fixture"], stdin=subprocess.PIPE,
                                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                    try:
                        process.stdin.write(json.dumps({"launch_url": request["launch_url"], "root_cert_pem": certfile.read_text(), "presets": [candidate]})+"\n")
                        process.stdin.flush()
                        claimed = read_record(process)
                        path = "/preset-imports/"+request["id"]
                        observed = browser.get(path)
                        assert observed.status_code == 200
                        assert observed.json()["matching_code"] == claimed["matching_code"], "Matching code disagreement"
                        assert "launch_url" not in observed.json()
                        assert browser.post(path+"/approve", json=claimed).status_code == 200
                        process.stdin.write(json.dumps("submit-reviewed-fixture")+"\n")
                        process.stdin.flush()
                        receipt = read_record(process)
                        process.stdin.close()
                        assert process.wait(timeout=10) == 0, "Bridge fixture failed"
                        assert process.stderr.read() == "" and process.stdout.read() == "", "Unexpected private fixture output"
                        staged = browser.get(path).json()
                        assert receipt["preview_digest"] == staged["preview_digest"]
                        assert staged["preview"] == {"schema_version": 1, "presets": [candidate]}
                        result = browser.post(path+"/commit", json={"preview_digest": receipt["preview_digest"], "selections": [{
                            "index": 0, "machine_id": state.machine_id, "label": adapter+" HTTPS fixture", "preset_id": None,
                            "expected_version": None, "overrides": {}}]})
                        assert result.status_code == 200, "Reviewed snapshot commit failed"
                        assert len(result.json()["presets"]) == 1
                        print(json.dumps({"adapter": adapter, "claim_code_submit_commit": "passed"}), flush=True)
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.wait(timeout=5)
                        process.stdout.close()
                        process.stderr.close()
                        if not process.stdin.closed:
                            process.stdin.close()
                saved = browser.get("/printer-presets", params={"machine_id": state.machine_id})
                assert saved.status_code == 200 and len(saved.json()["items"]) == 3
                assert {p["snapshot"]["content"]["imported"]["adapter_id"] for p in saved.json()["items"]} == {"bambu", "orca", "prusa"}
                # Current roles are rechecked; possession of the cookie is not enough.
                with Session(state.engine) as session:
                    owner = session.exec(select(UserAccount)).first()
                    owner.role = "viewer"
                    session.add(owner)
                    session.commit()
                assert browser.post("/preset-imports", json={"adapter_id": "bambu"}).status_code == 403
                assert browser.get("/printer-presets").status_code == 200
            print(json.dumps({"status": "passed", "adapters": 3, "saved_snapshots": 3, "viewer_read_only": True}), flush=True)
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            listener.close()
            assert not thread.is_alive(), "Isolated API did not stop"
            try:
                next(fixture)
            except StopIteration:
                pass


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: gate_make_plate_transfer.py <isolated Go test executable>")
    run(Path(sys.argv[1]).resolve())
