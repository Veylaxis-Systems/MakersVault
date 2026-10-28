"""Explicit isolated Python/Go TLS download qualification; no native app launch."""
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode

from fastapi import FastAPI
import httpx2 as httpx
import pytest
import uvicorn

import auth
from content_store import LocalContentStore
from gate_make_plate_transfer import certificate
import plate_routes
from preset_contract import digest
import revision_workflow
from session_service import cookie_policy, create_browser_session
from test_plate_export import export_fixture
from test_plate_persistence import seed_plate
from test_printer_presets import vault


def run(binary):
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError("Explicit bridge test executable required")
    with tempfile.TemporaryDirectory(prefix="mv-plate-wire-") as temporary, pytest.MonkeyPatch.context() as patch:
        root = Path(temporary)
        fixture = vault.__wrapped__(root); state = next(fixture)
        content, source_data = export_fixture(copies=2)
        seed_plate(state, content, source_data)
        patch.setattr(auth, "engine", state.engine); patch.setattr(plate_routes, "engine", state.engine)
        patch.setattr(revision_workflow, "LOCAL_CONTENT_STORE", LocalContentStore(state.storage))
        certfile, keyfile = certificate(root)
        listener = socket.socket(); listener.bind(("127.0.0.1", 0))
        origin = "https://127.0.0.1:"+str(listener.getsockname()[1])
        patch.setenv("CORS_ORIGINS", origin)
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        api.router.routes.extend(plate_routes.router.routes); app.mount("/api", api)
        server = uvicorn.Server(uvicorn.Config(app, ssl_certfile=str(certfile), ssl_keyfile=str(keyfile), access_log=False, log_level="critical", log_config=None))
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True); thread.start()
        try:
            deadline = time.monotonic()+10
            while not server.started and thread.is_alive() and time.monotonic() < deadline: time.sleep(.02)
            assert server.started, "Isolated TLS API did not start"
            created = create_browser_session(state.engine, user_id=state.principal.user_id, client_address=None, user_agent=None)
            context = ssl.create_default_context(cafile=str(certfile))
            with httpx.Client(base_url=origin+"/api", verify=context, trust_env=False, timeout=25,
                              headers={"Origin": origin, "X-CSRF-Token": created.csrf_token}) as browser:
                browser.cookies.set(cookie_policy().session_name, created.secret)
                exact = {"version_id": "fixture-version", "sha256": digest(content)}
                exported = browser.post("/plate-recipes/fixture-recipe/export", json=exact)
                assert exported.status_code == 200, "Exact export failed"
                expected = hashlib.sha256(exported.content).hexdigest()
                for adapter in ("bambu", "orca", "prusa"):
                    issued = browser.post("/plate-recipes/fixture-recipe/handoff", json={**exact, "adapter_id": adapter})
                    assert issued.status_code == 200, "Session/CSRF grant creation failed"
                    grant = issued.json()
                    query = {"redeem": origin+"/api"+grant["redeem_url"], "grant": grant["grant"], "filename": grant["filename"],
                        "adapter": adapter, "role": grant["content_role"], "sha256": grant["sha256"], "size": str(grant["size"]), "artifact": grant["artifact_id"]}
                    for fault in ("none", "checksum", "adapter", "revoked"):
                        request = dict(query)
                        if fault == "checksum": request["sha256"] = "0"*64
                        if fault == "adapter": request["adapter"] = "orca" if adapter != "orca" else "bambu"
                        if fault == "revoked":
                            with state.engine.begin() as connection:
                                connection.exec_driver_sql("UPDATE browsersession SET revoked_at=1 WHERE id=?", (created.id,))
                        completed = subprocess.run([str(binary), "--plate-api-fixture"],
                            input=json.dumps({"url": "makersvault-open://open?"+urlencode(request), "root_cert": certfile.read_text()}),
                            capture_output=True, text=True, timeout=30)
                        assert completed.returncode == 0 and not completed.stderr, "Bridge fixture failed; private output not reflected"
                        result = json.loads(completed.stdout)
                        assert result["accepted"] == (fault == "none")
                        if fault == "none":
                            assert result["sha256"] == expected and result["bytes"] == len(exported.content)
                        else: assert result["partial_files"] == 0
                        if fault == "revoked":
                            with state.engine.begin() as connection:
                                connection.exec_driver_sql("UPDATE browsersession SET revoked_at=NULL WHERE id=?", (created.id,))
                    print(json.dumps({"adapter": adapter, "exact_tls_download": "passed", "digest_adapter_revocation_denials": "passed", "native_launch": False}), flush=True)
                assert state.source_path.read_bytes() == source_data
            print(json.dumps({"status": "passed", "adapters": 3, "source_bytes_unchanged": True, "native_launch": False}), flush=True)
        finally:
            server.should_exit = True; thread.join(timeout=5); listener.close()
            assert not thread.is_alive(), "Isolated API did not stop"
            try: next(fixture)
            except StopIteration: pass


if __name__ == "__main__":
    if len(sys.argv) != 2: raise SystemExit("Usage: gate_plate_handoff.py <isolated Go test executable>")
    run(Path(sys.argv[1]).resolve())
