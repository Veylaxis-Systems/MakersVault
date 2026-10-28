"""Bounded session-owned and independently scoped preset import endpoints."""
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from auth import require_auth, _normalize_origin
from db import engine
from preset_contract import MAX_SUBMISSION_BYTES
import preset_service as service


class PrivateJSONResponse(JSONResponse):
    def __init__(self, *args, **kwargs):
        kwargs["headers"] = {**(kwargs.get("headers") or {}), "Cache-Control": "private, no-store"}
        super().__init__(*args, **kwargs)


router = APIRouter(default_response_class=PrivateJSONResponse)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _constant(value):
    raise ValueError("Nonfinite JSON number")


async def bounded_json(request, limit=MAX_SUBMISSION_BYTES, *, kind="Preset"):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "JSON content required")
    length = request.headers.get("content-length")
    if length is not None:
        if not length.isascii() or not length.isdecimal() or len(length) > 20:
            raise HTTPException(400, "Invalid content length")
        if int(length) > limit:
            raise HTTPException(413, f"{kind} request exceeds its metadata budget")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, f"{kind} request exceeds its metadata budget")
        data.extend(chunk)
    try:
        return json.loads(data, object_pairs_hook=_pairs, parse_constant=_constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise HTTPException(422, f"Invalid {kind.lower()} JSON") from exc


async def invoke(function, *args):
    try:
        return await run_in_threadpool(function, engine, *args)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        # Decoder/source values are deliberately excluded from errors and audit.
        raise HTTPException(422, "Invalid or incomplete preset metadata; review the selected geometry") from exc


def scoped_headers(request, *, verifier=False):
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Preset import capability required")
    result = (authorization[7:], request.headers.get("X-MakersVault-Origin", ""))
    return (*result, request.headers.get("X-MakersVault-Verifier", "")) if verifier else result


@router.post("/preset-imports", status_code=201)
async def create_import(request: Request, principal=Depends(require_auth)):
    body = await bounded_json(request, 4096)
    try:
        service.exact(body, {"adapter_id"})
    except ValueError as exc:
        raise HTTPException(422, "Choose one preset adapter") from exc
    return await invoke(service.create_request, principal, _normalize_origin(request.headers.get("Origin", "")), body["adapter_id"])


@router.get("/preset-imports/{request_id}")
async def import_status(request_id: str, principal=Depends(require_auth)):
    return await invoke(service.browser_status, principal, request_id)


@router.post("/preset-imports/{request_id}/approve")
async def approve_import(request_id: str, request: Request, principal=Depends(require_auth)):
    return await invoke(service.approve, principal, request_id, await bounded_json(request, 4096))


@router.post("/preset-imports/{request_id}/cancel")
async def cancel_import(request_id: str, principal=Depends(require_auth)):
    return await invoke(service.cancel, principal, request_id)


@router.post("/preset-imports/{request_id}/commit")
async def commit_import(request_id: str, request: Request, principal=Depends(require_auth)):
    return await invoke(service.commit, principal, request_id, await bounded_json(request))


@router.post("/preset-imports/{request_id}/claim")
async def claim_import(request_id: str, request: Request):
    await invoke(service.claim_authority, request_id, *scoped_headers(request))
    return await invoke(service.claim, request_id, *scoped_headers(request), await bounded_json(request, 4096))


@router.get("/preset-imports/{request_id}/bridge-status")
async def bridge_status(request_id: str, request: Request):
    return await invoke(service.scoped_status, request_id, *scoped_headers(request, verifier=True))


@router.post("/preset-imports/{request_id}/submit")
async def submit_import(request_id: str, request: Request):
    await invoke(service.scoped_status, request_id, *scoped_headers(request, verifier=True))
    return await invoke(service.submit, request_id, *scoped_headers(request, verifier=True), await bounded_json(request))


@router.get("/printer-presets")
async def list_presets(machine_id: str | None = None, include_archived: bool = False,
                       offset: int = Query(0, ge=0, le=1_000_000), limit: int = Query(100, ge=1, le=200),
                       principal=Depends(require_auth)):
    return await invoke(service.list_presets, machine_id, include_archived, offset, limit)


@router.post("/printer-presets/{preset_id}/archive")
async def archive_preset(preset_id: str, principal=Depends(require_auth)):
    return await invoke(service.archive_preset, preset_id, True)


@router.post("/printer-presets/{preset_id}/restore")
async def restore_preset(preset_id: str, principal=Depends(require_auth)):
    return await invoke(service.archive_preset, preset_id, False)


@router.post("/printer-presets/{preset_id}/permanent")
async def delete_preset(preset_id: str, request: Request, principal=Depends(require_auth)):
    return await invoke(service.delete_preset, preset_id, await bounded_json(request, 4096))
