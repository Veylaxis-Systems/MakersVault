"""Real URI owner -> local consent -> file workers -> TLS API -> saved presets.

The test executable substitutes only native browser launch with a private pipe.
HTML forms use the unchanged production handler, CSRF and revision checks. No
installed profiles, OS trust settings, native UI or existing vault are touched.
"""
from contextlib import contextmanager
import hashlib
from html.parser import HTMLParser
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
from urllib.parse import urlsplit

from fastapi import FastAPI
import httpx2 as httpx
import uvicorn

import auth
import preset_routes
from gate_make_plate_transfer import certificate, read_record
from session_service import cookie_policy, create_browser_session
from test_printer_presets import vault


class Form(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.hidden, self.choices, self.data = {}, [], []
        self.preview, self.in_preview = "", False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input":
            if attrs.get("type") == "hidden":
                self.hidden[attrs["name"]] = attrs["value"]
            elif attrs.get("name") == "choice":
                assert "checked" not in attrs, "Consent cannot preselect profiles"
                self.choices.append(attrs["value"])
        if tag == "pre":
            self.in_preview = True

    def handle_endtag(self, tag):
        if tag == "pre":
            self.in_preview = False

    def handle_data(self, data):
        self.data.append(data)
        if self.in_preview:
            self.preview += data


def sources(root, fixtures):
    def put(path, value):
        path = root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) if not isinstance(value, str) else value)
    base = {"type": "machine", "name": "Base", "instantiation": False, "printer_technology": "FFF",
            "printer_structure": "corexy", "printable_area": ["0x0", "200x0", "200x200", "0x200"],
            "printable_height": "200", "bed_exclude_area": [], "nozzle_diameter": ["0.4"]}
    put("BambuStudio/system/BBL.json", {"name": "Bambulab", "version": "1.2.3.4", "machine_list": [
        {"name": "Printer", "sub_path": "machine/child.json"}, {"name": "Base", "sub_path": "machine/base.json"}]})
    put("BambuStudio/system/BBL/machine/base.json", base)
    put("BambuStudio/system/BBL/machine/child.json", {"type": "machine", "name": "Printer", "instantiation": True,
        "inherits": "Base", "machine_start_gcode": "fixture-private-script", "secret": "fixture-private-credential"})
    put("OrcaSlicer/system/FixtureVendor.json", {"name": "FixtureVendor", "version": "1.2.3.4", "machine_list": [
        {"name": "Fixture Orca base", "sub_path": "machine/base.json"},
        {"name": "Fixture Orca 0.6", "sub_path": "machine/child.json"}]})
    for name in ("base", "child"):
        put(f"OrcaSlicer/system/FixtureVendor/machine/{name}.json", (fixtures / f"orca-{name}.json").read_text())
    put("PrusaSlicer/vendor/FixtureVendor.ini", (fixtures / "prusa-bundle.ini").read_text())
    for name in ("BambuStudio", "OrcaSlicer", "PrusaSlicer"):
        put(name + "/private-unselected-trap.json", "INVALID private content must not be read")


def hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


@contextmanager
def owner(binary, launch_url, certfile, profiles):
    env = {"SSL_CERT_FILE": str(certfile), "SSL_CERT_DIR": str(profiles / "no-system-certs"),
           "XDG_CONFIG_HOME": str(profiles), "GORACE": "atexit_sleep_ms=0"}
    process = subprocess.Popen([str(binary), "--preset-owner-fixture"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        process.stdin.write(json.dumps({"launch_url": launch_url})+"\n")
        process.stdin.close()
        local_url = read_record(process)["local_url"]
        parts = urlsplit(local_url)
        assert parts.scheme == "http" and parts.hostname == "127.0.0.1" and parts.port
        with httpx.Client(trust_env=False, timeout=20, headers={"Origin": "http://"+parts.netloc}) as local:
            yield process, local, local_url
        assert process.wait(timeout=5) == 0, "Owner did not shut down"
        assert process.stdout.read() == "" and process.stderr.read() == "", "Unexpected owner output"
        with socket.socket() as probe:
            probe.settimeout(1)
            assert probe.connect_ex((parts.hostname, parts.port)) != 0, "Listener survived close"
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


def run(binary, fixtures):
    with tempfile.TemporaryDirectory(prefix="mv-owner-wire-") as temporary:
        root = Path(temporary)
        profiles = root / "profiles"
        sources(profiles, fixtures)
        before = hashes(profiles)
        fixture = vault.__wrapped__(root)
        state = next(fixture)
        auth.engine = preset_routes.engine = state.engine
        certfile, keyfile = certificate(root)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        origin = "https://127.0.0.1:"+str(listener.getsockname()[1])
        os.environ["CORS_ORIGINS"] = origin
        app, api = FastAPI(), FastAPI()
        api.router.routes.extend(preset_routes.router.routes)
        app.mount("/api", api)
        server = uvicorn.Server(uvicorn.Config(app, ssl_certfile=str(certfile), ssl_keyfile=str(keyfile),
            access_log=False, log_level="critical", log_config=None))
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        try:
            deadline = time.monotonic()+10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.02)
            assert server.started
            created = create_browser_session(state.engine, user_id=state.principal.user_id, client_address=None, user_agent=None)
            with httpx.Client(base_url=origin+"/api", verify=ssl.create_default_context(cafile=str(certfile)),
                trust_env=False, timeout=20, headers={"Origin": origin, "X-CSRF-Token": created.csrf_token}) as browser:
                browser.cookies.set(cookie_policy().session_name, created.secret)
                for adapter in ("bambu", "orca", "prusa"):
                    made = browser.post("/preset-imports", json={"adapter_id": adapter})
                    assert made.status_code == 201
                    request = made.json()
                    path = "/preset-imports/"+request["id"]
                    with owner(binary, request["launch_url"], certfile, profiles) as (process, local, url):
                        page = local.get(url)
                        assert page.status_code == 200 and "Connect this import request?" in page.text
                        assert browser.get(path).json()["state"] == "pending", "GET claimed without consent"
                        def step(decision, choice=False, expected=200):
                            nonlocal page
                            form = Form(page.text)
                            data = {**form.hidden, "decision": decision}
                            if choice:
                                assert form.choices, "No selectable synthetic profile"
                                data["choice"] = form.choices[0]
                            page = local.post(url, data=data)
                            assert page.status_code == expected, f"{adapter}/{decision}: HTTP {page.status_code}"
                            return Form(page.text)
                        # CSRF and origin denial cannot consume the request.
                        assert local.post(url, data={"decision": "connect"}).status_code == 403
                        assert local.post(url, data=Form(page.text).hidden, headers={"Origin": "https://foreign.invalid"}).status_code == 403
                        step("connect")
                        claimed = browser.get(path).json()
                        assert claimed["state"] == "claimed" and claimed["matching_code"] in Form(page.text).data
                        assert browser.post(path+"/approve", json={"matching_code": claimed["matching_code"]}).status_code == 200
                        step("check-approval")
                        step("allow")
                        step("choose", True)
                        if adapter != "bambu":
                            step("choose", True)
                        step("choose", True)
                        review = step("preview", True)
                        normalized = json.loads(review.preview)
                        assert len(normalized) == 1 and normalized[0]["adapter_id"] == adapter
                        assert "fixture-private" not in review.preview and str(profiles) not in review.preview
                        assert browser.get(path).json()["preview"] is None, "Local review transmitted before approval"
                        step("approve")
                        assert "Metadata sent for review" in page.text
                        staged = browser.get(path).json()
                        assert staged["preview"]["presets"] == normalized
                        assert len(browser.get("/printer-presets").json()["items"]) == ("bambu", "orca", "prusa").index(adapter)
                        commit = browser.post(path+"/commit", json={"preview_digest": staged["preview_digest"], "selections": [{
                            "index": 0, "machine_id": state.machine_id, "label": adapter+" complete owner fixture",
                            "preset_id": None, "expected_version": None, "overrides": {}}]})
                        assert commit.status_code == 200, f"{adapter} reviewed commit failed: HTTP {commit.status_code}"
                        step("cancel")
                    assert hashes(profiles) == before, "Input profiles changed"
                    print(json.dumps({"adapter": adapter, "production_owner_reader_consent_tls_save": "passed"}), flush=True)
                assert len(browser.get("/printer-presets").json()["items"]) == 3
            print(json.dumps({"status": "passed", "adapters": 3, "sources_unchanged": True,
                "listeners_closed": True, "native_browser_replaced_by_private_pipe": True}), flush=True)
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            listener.close()
            assert not thread.is_alive()
            try:
                next(fixture)
            except StopIteration:
                pass


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: gate_make_plate_owner.py <Go main test executable> <printerpreset fixtures>")
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
