"""Startup must repair stale previews without rewriting an already-current library."""

import pytest
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

import asset_service
from config import PREVIEW_POLICY_VERSION
from models import ArtifactRevision, Asset
from revision_service import initial_revision_for_asset


@pytest.fixture
def library(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'library.db'}")
    SQLModel.metadata.create_all(engine)
    thumbs = tmp_path / "thumbs"
    thumbs.mkdir()
    monkeypatch.setattr(asset_service, "engine", engine)
    monkeypatch.setattr(asset_service, "THUMBS", thumbs)
    writes = []

    @event.listens_for(engine, "before_cursor_execute")
    def record_write(_conn, _cursor, statement, _params, _context, _many):
        if statement.split()[0].upper() in {"INSERT", "UPDATE", "DELETE"}:
            writes.append(statement.split()[0].upper())

    yield engine, thumbs, writes
    engine.dispose()


def seed(library, *, thumbnail=True, **fields):
    engine, thumbs, _writes = library
    values = dict(filename="example.stl", mime="model/stl", size=100,
                  preview_status="ready", preview_source="browser",
                  preview_updated_at="2026-01-01T00:00:00Z",
                  preview_policy_version=PREVIEW_POLICY_VERSION)
    values.update(fields)
    asset = Asset(**values)
    revision = initial_revision_for_asset(asset)
    revision_id = revision.id
    asset.current_revision_id = revision.id
    with Session(engine) as session:
        session.add(asset)
        session.add(revision)
        session.commit()
        session.refresh(asset)
    if thumbnail:
        (thumbs / f"{asset.id}.jpg").write_bytes(b"existing-preview")
    return asset.id, revision_id


def test_current_cached_previews_do_not_write_on_repeated_startup(library):
    engine, _thumbs, writes = library
    asset_id, revision_id = seed(library)
    writes.clear()
    for _ in range(3):
        asset_service.backfill_embedded_thumbnails()
    assert writes == []
    with Session(engine) as session:
        for row in [session.get(Asset, asset_id), session.get(ArtifactRevision, revision_id)]:
            assert row.preview_updated_at == "2026-01-01T00:00:00Z"
            assert row.preview_status == "ready"
            assert row.preview_source == "browser"


@pytest.mark.parametrize("fields", [
    {"preview_status": "pending"},
    {"preview_status": "failed", "preview_reason": "timeout"},
    {"preview_reason": "timeout"},
    {"preview_source": None},
    {"preview_updated_at": None},
    {"preview_policy_version": PREVIEW_POLICY_VERSION - 1},
])
def test_cached_preview_repairs_stale_state_once(library, fields):
    engine, _thumbs, writes = library
    asset_id, revision_id = seed(library, **fields)
    writes.clear()
    asset_service.backfill_embedded_thumbnails()
    assert writes
    with Session(engine) as session:
        for row in [session.get(Asset, asset_id), session.get(ArtifactRevision, revision_id)]:
            assert row.preview_status == "ready"
            assert row.preview_reason is None
            assert row.preview_source in {"browser", "embedded"}
            assert row.preview_policy_version == PREVIEW_POLICY_VERSION
            assert row.preview_updated_at
    writes.clear()
    asset_service.backfill_embedded_thumbnails()
    assert writes == []


def test_missing_cached_preview_is_invalidated_once(library):
    engine, _thumbs, writes = library
    asset_id, revision_id = seed(library, thumbnail=False)
    asset_service.backfill_embedded_thumbnails()
    with Session(engine) as session:
        for row in [session.get(Asset, asset_id), session.get(ArtifactRevision, revision_id)]:
            assert row.preview_status == "pending"
            assert row.preview_reason is None
    writes.clear()
    asset_service.backfill_embedded_thumbnails()
    assert writes == []


def test_old_failed_3mf_is_retried_once_after_converter_update(library, monkeypatch):
    engine, _thumbs, writes = library
    monkeypatch.setattr(asset_service, "ensure_model_thumbnail", lambda *_args: None)
    asset_id, revision_id = seed(library, thumbnail=False, filename="assembly.3mf",
                                preview_status="failed", preview_reason="invalid_geometry",
                                preview_policy_version=PREVIEW_POLICY_VERSION - 1)
    asset_service.backfill_embedded_thumbnails()
    with Session(engine) as session:
        for row in [session.get(Asset, asset_id), session.get(ArtifactRevision, revision_id)]:
            assert row.preview_status == "pending"
            assert row.preview_reason is None
            assert row.preview_policy_version == PREVIEW_POLICY_VERSION
    writes.clear()
    asset_service.backfill_embedded_thumbnails()
    assert writes == []


@pytest.mark.parametrize("fields", [
    {"preview_status": "failed", "preview_reason": "timeout"},
    {"preview_status": "skipped_policy", "preview_reason": "file_too_large"},
    {"preview_status": "skipped_policy", "preview_reason": "deferred_too_many_triangles"},
    {"preview_status": "retry_requested"},
    {"preview_status": "pending"},
    {"deleted_at": "2026-01-02T00:00:00Z"},
])
def test_current_terminal_retry_and_deleted_state_is_preserved(library, fields):
    engine, _thumbs, writes = library
    asset_id, _revision_id = seed(library, thumbnail=False, **fields)
    writes.clear()
    asset_service.backfill_embedded_thumbnails()
    assert writes == []
    with Session(engine) as session:
        asset = session.get(Asset, asset_id)
        assert all(getattr(asset, key) == value for key, value in fields.items())
