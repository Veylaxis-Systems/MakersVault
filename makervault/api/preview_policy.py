from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from config import (
    PREVIEW_AUTO_3MF_ENTRIES,
    PREVIEW_AUTO_3MF_EXPANDED_BYTES,
    PREVIEW_AUTO_MAX_BYTES,
    PREVIEW_AUTO_MAX_TRIANGLES,
    PREVIEW_AUTO_MEMORY_BYTES,
    PREVIEW_AUTO_QUEUE,
    PREVIEW_AUTO_TIMEOUT_SECONDS,
    PREVIEW_DEFERRED_MODELS,
    PREVIEW_DETAIL_3MF_ENTRIES,
    PREVIEW_DETAIL_3MF_EXPANDED_BYTES,
    PREVIEW_DETAIL_MAX_BYTES,
    PREVIEW_DETAIL_MAX_TRIANGLES,
    PREVIEW_DETAIL_MEMORY_BYTES,
    PREVIEW_DETAIL_TIMEOUT_SECONDS,
    PREVIEW_POLICY_VERSION,
)
from models import Asset
from kicad import DRAWINGS, PROJECT_MIME


PREVIEW_MODEL_EXTENSIONS = {".stl", ".obj", ".3mf", ".step", ".stp"}
FABRICATION_EXTENSIONS = {
    ".gbr", ".ger", ".gerber", ".gbrjob", ".drl", ".xln", ".exc",
    ".gtl", ".gbl", ".gts", ".gbs", ".gtp", ".gbp", ".gto", ".gbo", ".gko", ".gml",
    *(f".gm{i}" for i in range(1, 10)),
    *(f".g{i}" for i in range(1, 33)),
}
PREVIEW_AUTOMATIC_EXTENSIONS = PREVIEW_MODEL_EXTENSIONS | FABRICATION_EXTENSIONS | set(DRAWINGS) | {
    ".lbrn", ".lbrn2", ".kicad_mod", ".kicad_sym", ".kicad_pro", ".kicad_prl",
}
PREVIEW_STATES = {"pending", "ready", "failed", "skipped_policy", "retry_requested"}
MODEL_LIMIT_REASONS = {"file_too_large", "too_many_triangles", "archive_entries", "archive_expanded", "memory_budget"}
PREVIEW_REASON_CODES = {
    *MODEL_LIMIT_REASONS,
    # A completed second pass must not start again whenever the grid remounts.
    *(f"deferred_{reason}" for reason in MODEL_LIMIT_REASONS),
    "browser_unsupported",
    "cancelled",
    "invalid_geometry",
    "malformed_3mf",
    "malformed_lightburn",
    "malformed_obj",
    "malformed_step",
    "malformed_stl",
    "step_manual_only",
    "timeout",
    "unsupported_type",
}


def preview_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def automatic_preview_disposition(filename: str, size: int, has_thumbnail: bool = False, mime: str = "") -> tuple[str, Optional[str]]:
    if has_thumbnail:
        return "ready", None
    extension = Path(filename or "").suffix.lower()
    if extension == ".zip" and mime == PROJECT_MIME:
        # The browser requests only one drawing, not the surrounding archive.
        return "pending", None
    if extension not in PREVIEW_AUTOMATIC_EXTENSIONS:
        return "skipped_policy", "unsupported_type"
    if max(0, size) > PREVIEW_AUTO_MAX_BYTES:
        return "skipped_policy", "file_too_large"
    return "pending", None


def card_preview_state(asset: Asset, has_thumbnail: bool) -> tuple[str, Optional[str]]:
    if has_thumbnail:
        return "ready", None
    # Older libraries can have the same policy version pinned in Compose.
    # Reconsider format-only skips on read, without mass writes during startup.
    if asset.preview_status == "skipped_policy" and asset.preview_reason in {"step_manual_only", "unsupported_type"}:
        return automatic_preview_disposition(asset.filename, asset.size, mime=asset.mime)
    return asset.preview_status, asset.preview_reason


def apply_automatic_preview_disposition(asset: Asset, has_thumbnail: bool = False) -> None:
    state, reason = automatic_preview_disposition(asset.filename, asset.size, has_thumbnail, asset.mime)
    asset.preview_status = state
    asset.preview_reason = reason
    asset.preview_policy_version = PREVIEW_POLICY_VERSION
    asset.preview_updated_at = preview_timestamp()
    if state == "ready" and not asset.preview_source:
        asset.preview_source = "embedded"


def validate_preview_state(status: str, reason: Optional[str]) -> tuple[str, Optional[str]]:
    normalized_status = (status or "").strip().lower()
    normalized_reason = (reason or "").strip().lower() or None
    if normalized_status not in PREVIEW_STATES:
        raise ValueError("Unknown preview status")
    if normalized_reason and normalized_reason not in PREVIEW_REASON_CODES:
        raise ValueError("Unknown preview reason")
    if normalized_status in {"failed", "skipped_policy"} and not normalized_reason:
        raise ValueError("A terminal preview status requires a reason")
    if normalized_status in {"pending", "ready", "retry_requested"}:
        normalized_reason = None
    return normalized_status, normalized_reason


def preview_policy_payload() -> dict[str, int | bool]:
    return {
        "version": PREVIEW_POLICY_VERSION,
        "active_jobs": 1,
        "queue_limit": PREVIEW_AUTO_QUEUE,
        "deferred_model_previews": PREVIEW_DEFERRED_MODELS,
        "automatic_max_bytes": PREVIEW_AUTO_MAX_BYTES,
        "automatic_max_triangles": PREVIEW_AUTO_MAX_TRIANGLES,
        "automatic_3mf_expanded_bytes": PREVIEW_AUTO_3MF_EXPANDED_BYTES,
        "automatic_3mf_entries": PREVIEW_AUTO_3MF_ENTRIES,
        "automatic_memory_bytes": PREVIEW_AUTO_MEMORY_BYTES,
        "automatic_timeout_seconds": PREVIEW_AUTO_TIMEOUT_SECONDS,
        "detail_max_bytes": PREVIEW_DETAIL_MAX_BYTES,
        "detail_max_triangles": PREVIEW_DETAIL_MAX_TRIANGLES,
        "detail_3mf_expanded_bytes": PREVIEW_DETAIL_3MF_EXPANDED_BYTES,
        "detail_3mf_entries": PREVIEW_DETAIL_3MF_ENTRIES,
        "detail_memory_bytes": PREVIEW_DETAIL_MEMORY_BYTES,
        "detail_timeout_seconds": PREVIEW_DETAIL_TIMEOUT_SECONDS,
        "automatic_step_enabled": True,
    }
