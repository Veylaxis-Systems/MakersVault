import io
import stat
import zipfile

import pytest
from fastapi.testclient import TestClient

import kicad
import mount_import
from asset_service import cleanup_asset, managed_asset_path
from db import engine
from main import app
from models import Asset
from sqlmodel import Session, select


def archive(extra=(), descriptor=b'{"board": {}}'):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Drone FC/flight.kicad_pro", descriptor)
        z.writestr("Drone FC/power.kicad_sch", b"(kicad_sch (wire))")
        z.writestr("Drone FC/flight.kicad_sch", b"(kicad_sch)")
        z.writestr("Drone FC/flight.kicad_pcb", b"(kicad_pcb)")
        z.writestr("Drone FC/docs/assembly.pdf", b"original documentation")
        for name, data in extra:
            z.writestr(name, data)
    return out.getvalue()


@pytest.fixture
def session():
    with TestClient(app) as client:
        token = client.post("/login", json={"username": "admin", "password": "test-only-password"}).json()
        headers = {"Origin": "http://testserver", "X-CSRF-Token": token["csrf_token"]}
        yield client, headers


def test_archive_round_trip_revisions_and_adapter(session, monkeypatch):
    client, headers = session
    original = archive()
    asset = client.post("/upload", headers=headers, files={"file": ("flight.zip", original)}).json()
    base = f"/asset/{asset['id']}"
    rev = asset["current_revision_id"]
    preview = f"{base}/revisions/{rev}/kicad"
    try:
        assert asset["mime"] == kicad.PROJECT_MIME and asset["preview_status"] == "pending"
        assert client.get(asset["url"]).content == original
        assert client.get(preview).json() == {
            "project": "Drone FC/flight.kicad_pro", "files": 5,
            "drawings": ["Drone FC/flight.kicad_pcb", "Drone FC/flight.kicad_sch", "Drone FC/power.kicad_sch"],
        }
        assert client.get(preview + "?drawing=0").content == b"(kicad_pcb)"
        with monkeypatch.context() as patch:
            patch.setattr(kicad, "PREVIEW_AUTO_MAX_BYTES", 1)
            assert client.get(preview + "?drawing=0").status_code == 413
            assert client.get(preview + "?drawing=0&detail=true").content == b"(kicad_pcb)"
            patch.setattr(kicad, "PREVIEW_DETAIL_MAX_BYTES", 1)
            assert client.get(preview + "?drawing=0&detail=true").status_code == 413
        assert client.get(preview + "?drawing=2").content == b"(kicad_sch (wire))"
        assert client.get(preview + "?drawing=3").status_code == 422
        assert client.get(preview + "?drawing=-1").status_code == 422
        assert client.get(f"{base}/revisions/missing/kicad").status_code == 404
        assert TestClient(app).get(preview).status_code == 401
        for body in [{"adapter_id": "freecad", "content_role": "primary"}, {"tool": "slicer"}]:
            assert client.post(base + "/handoff", headers=headers, json=body).status_code == 415
        newer = archive([("notes.txt", b"v2")])
        result = client.post(base + "/revisions", headers=headers, files={"file": ("flight.zip", newer)}).json()
        assert result["asset"]["mime"] == kicad.PROJECT_MIME
        assert client.post(base + "/thumbnail-generated", headers=headers, data={"revision_id": rev},
                           files={"file": ("thumb.png", b"stale", "image/png")}).status_code == 409
        for role, selection, expected in [("primary", {}, newer), ("revision_primary", {"revision_id": rev}, original)]:
            grant = client.post(base + "/handoff", headers=headers, json={
                "adapter_id": "kicad", "content_role": role, **selection
            }).json()
            auth = {"Authorization": "MakerVault-Handoff " + grant["grant"], "X-MakerVault-Handoff-Tool": "open",
                    "X-MakerVault-Handoff-Role": role, "X-MakerVault-Handoff-Adapter": "kicad"}
            assert client.get(grant["redeem_url"], headers=auth).content == expected
            assert client.get(grant["redeem_url"], headers={**auth, "X-MakerVault-Handoff-Adapter": "freecad"}).status_code == 403
    finally:
        client.delete(base, headers=headers)
    assert client.get(preview).status_code == 404


@pytest.mark.parametrize("entry", [
    "../path", "/absolute", "C:/path", "bad\\path", "x/./ambiguous", "a//b",
    "Drone FC/FLIGHT.KICAD_PCB", "other.kicad_pro", "AUX.csv",
])
def test_unsafe_or_ambiguous_archives_are_download_only(tmp_path, entry):
    path = tmp_path / "bad.zip"
    path.write_bytes(archive([(entry, b"{}")]))
    assert kicad.classify_project(path.name, kicad.PROJECT_MIME, path) != kicad.PROJECT_MIME


def test_symlink_invalid_descriptor_and_expansion_limit(tmp_path, monkeypatch):
    path = tmp_path / "unsafe.zip"
    link = zipfile.ZipInfo("sym-lib-table")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    for data in [archive([(link, b"outside")]), archive(descriptor=b"[]"), b"not a zip"]:
        path.write_bytes(data)
        assert kicad.inspect_project(path) is None
    path.write_bytes(archive())
    monkeypatch.setattr(kicad, "MAX_EXPANDED", 10)
    assert kicad.inspect_project(path) is None


@pytest.mark.parametrize("copy_files", [False, True])
def test_mounted_archive_preserves_storage_mode(session, tmp_path, monkeypatch, copy_files):
    client, _ = session
    source = tmp_path / "flight.zip"
    source.write_bytes(archive())
    monkeypatch.setattr(mount_import, "MOUNT_IMPORT_PATH", str(tmp_path))
    result = mount_import.scan_mount_imports(str(tmp_path), copy_files=copy_files)
    assert (result.imported, result.failed) == (1, 0)
    with Session(engine) as db:
        asset = db.exec(select(Asset).where(Asset.source_path == str(source))).one()
    try:
        assert asset.mime == kicad.PROJECT_MIME
        assert managed_asset_path(asset).exists() == copy_files
        url = f"/asset/{asset.id}/revisions/{asset.current_revision_id}/kicad"
        assert client.get(url + "?drawing=0").content == b"(kicad_pcb)"
    finally:
        cleanup_asset(asset.id)
    assert source.is_file()


def test_spoofed_mime_cannot_open_a_generic_zip(session):
    client, headers = session
    asset = client.post("/upload", headers=headers, files={
        "file": ("ordinary.zip", b"unreadable", kicad.PROJECT_MIME),
    }).json()
    base = f"/asset/{asset['id']}"
    try:
        assert asset["mime"] != kicad.PROJECT_MIME
        assert client.get(asset["url"]).content == b"unreadable"
        assert client.post(base + "/handoff", headers=headers, json={
            "adapter_id": "kicad", "content_role": "primary",
        }).status_code == 415
    finally:
        client.delete(base, headers=headers)
