"""Session-authorized planning API: bounded metadata in, no browser source paths."""
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from auth import require_auth
from db import engine
from plate_geometry import PlateError
import plate_jobs
import plate_export_service
import plate_handoff
import plate_service as service
from preset_contract import exact
from preset_routes import PrivateJSONResponse, bounded_json


MAX_REQUEST_BYTES = 128 * 1024
router = APIRouter(default_response_class=PrivateJSONResponse)


@contextmanager
def public_errors():
    try:
        yield
    except PlateError as exc:
        code = str(exc)
        if code in {"plate_jobs_busy", "plate_workers_busy", "plate_exports_busy"}:
            raise HTTPException(429, "Plate planning is busy; retry shortly", headers={"Retry-After": "2"}) from exc
        if code == "plate_deadline":
            raise HTTPException(408, "Plate planning reached its time limit; select fewer sources and retry") from exc
        if code == "plate_cancelled":
            raise HTTPException(499, "Plate planning cancelled") from exc
        if code in {"stl_source_changed", "stl_size_changed", "stl_source_unavailable", "stl_descriptor_invalid"}:
            raise HTTPException(409, "Exact source bytes are unavailable or changed; restore or review the source") from exc
        if code in {"plate_worker_failed", "plate_worker_response_invalid", "plate_worker_output_budget", "plate_worker_platform_unsupported", "plate_export_storage_unavailable"}:
            raise HTTPException(503, "Plate worker unavailable; retry or contact the administrator") from exc
        if code in {"plate_export_mesh_topology", "plate_export_mesh_orientation", "plate_export_degenerate_mesh"}:
            raise HTTPException(422, "3MF export requires closed, consistently wound, outward-facing STL shells. Open, degenerate or negative-volume shells are unsupported; the original was not repaired or changed") from exc
        if code in {"plate_export_byte_budget", "plate_export_triangle_budget"}:
            raise HTTPException(422, "3MF export exceeds the 256 MiB or 4 million output-triangle budget, including copies; use fewer objects. Upload limits are unchanged") from exc
        if code == "plate_export_layout_invalid":
            raise HTTPException(422, "Save a valid, fully placed layout before exporting") from exc
        # Do not reflect even an unexpected worker diagnostic/path in HTTP.
        raise HTTPException(422, "STL geometry or planning limits could not be satisfied; review sources, units and selection size") from exc
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise HTTPException(422, "Invalid or incomplete plate metadata; review the selected sources and dimensions") from exc


async def invoke(function, *args):
    with public_errors():
        return await run_in_threadpool(function, engine, *args)


async def planning(request, function, *args):
    with public_errors():
        return await plate_jobs.execute(request, function, engine, *args)


@router.post("/project/{project_id}/plate-analysis")
async def analyze(project_id: str, request: Request, principal=Depends(require_auth)):
    body = await bounded_json(request, 16*1024, kind="Plate")
    return await planning(request, service.analyze, principal, project_id, body)


@router.post("/project/{project_id}/plate-layout")
async def layout(project_id: str, request: Request, principal=Depends(require_auth)):
    body = await bounded_json(request, MAX_REQUEST_BYTES, kind="Plate")
    with public_errors():
        exact(body, service.CORE_FIELDS | {"recipe_id", "operation"})
    return await planning(request, service.plan, principal, project_id, body["recipe_id"],
                          {key: body[key] for key in service.CORE_FIELDS}, body["operation"])


@router.get("/project/{project_id}/plates")
async def recipes(project_id: str, include_archived: bool = False,
                  offset: int = Query(0, ge=0, le=1_000_000), limit: int = Query(100, ge=1, le=200),
                  principal=Depends(require_auth)):
    return {"items": await invoke(service.list_recipes, project_id, include_archived, offset, limit)}


@router.post("/project/{project_id}/plates", status_code=201)
async def create(project_id: str, request: Request, principal=Depends(require_auth)):
    return await planning(request, service.save, principal, project_id, None,
                          await bounded_json(request, MAX_REQUEST_BYTES, kind="Plate"))


@router.get("/plate-recipes/{recipe_id}")
async def detail(recipe_id: str, principal=Depends(require_auth)):
    return await invoke(service.recipe_detail, recipe_id)


@router.get("/plate-recipes/{recipe_id}/versions")
async def versions(recipe_id: str, offset: int = Query(0, ge=0, le=1_000_000),
                   limit: int = Query(100, ge=1, le=200), principal=Depends(require_auth)):
    return {"items": await invoke(service.list_versions, recipe_id, offset, limit)}


@router.get("/plate-recipes/{recipe_id}/versions/{version_number}")
async def historical(recipe_id: str, version_number: int, principal=Depends(require_auth)):
    return await invoke(service.recipe_detail, recipe_id, version_number)


@router.post("/plate-recipes/{recipe_id}/versions", status_code=201)
async def save_version(recipe_id: str, request: Request, principal=Depends(require_auth)):
    return await planning(request, service.save_version, principal, recipe_id,
                          await bounded_json(request, MAX_REQUEST_BYTES, kind="Plate"))


@router.post("/plate-recipes/{recipe_id}/archive")
async def archive(recipe_id: str, principal=Depends(require_auth)):
    return await invoke(service.archive_recipe, principal, recipe_id, True)


@router.post("/plate-recipes/{recipe_id}/restore")
async def restore(recipe_id: str, principal=Depends(require_auth)):
    return await invoke(service.archive_recipe, principal, recipe_id, False)


@router.post("/plate-recipes/{recipe_id}/permanent")
async def permanent(recipe_id: str, request: Request, principal=Depends(require_auth)):
    return await invoke(service.delete_recipe, principal, recipe_id, await bounded_json(request, 4096, kind="Plate"))


class PlateDownload(StreamingResponse):
    def __init__(self, artifact):
        self.artifact = artifact
        async def chunks():
            while data := await run_in_threadpool(artifact.stream.read, 65536):
                yield data
        super().__init__(chunks(), media_type="model/3mf", headers={
            "Content-Length": str(artifact.metadata["bytes"]),
            "Content-Disposition": f'attachment; filename="{artifact.filename}"',
            "Cache-Control": "private, no-store", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff",
            "X-MakersVault-Content-SHA256": artifact.metadata["sha256"],
            "X-MakersVault-Plate-Identity": artifact.metadata["identity"],
        })

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.artifact.close()


@router.post("/plate-recipes/{recipe_id}/export")
async def export_plate(recipe_id: str, request: Request, principal=Depends(require_auth)):
    body = await bounded_json(request, 4096, kind="Plate")
    with public_errors():
        exact(body, {"version_id", "sha256"})
        artifact = await plate_jobs.execute(request, plate_export_service.generate, engine, principal,
            recipe_id, body["version_id"], body["sha256"], dispose=lambda value: value.close())
        try:
            return PlateDownload(artifact)
        except BaseException:
            artifact.close()
            raise


@router.post("/plate-recipes/{recipe_id}/handoff")
async def create_plate_handoff(recipe_id: str, request: Request, principal=Depends(require_auth)):
    return await planning(request, plate_handoff.create, principal, recipe_id,
                          await bounded_json(request, 4096, kind="Plate"))


@router.get("/plates/handoff/redeem")
async def redeem_plate_handoff(request: Request):
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("MakerVault-Handoff "):
        raise HTTPException(401, "Plate handoff grant required")
    payload = plate_handoff.decode(authorization[len("MakerVault-Handoff "):])
    if (request.headers.get("X-MakerVault-Handoff-Tool") != "open"
        or request.headers.get("X-MakerVault-Handoff-Role") != plate_handoff.ROLE
        or request.headers.get("X-MakerVault-Handoff-Adapter") != payload["adapter_id"]):
        raise HTTPException(403, "Plate handoff grant is not valid for this tool, role or adapter")
    with public_errors():
        artifact = await plate_jobs.execute(request, plate_handoff.redeem, engine, payload, dispose=lambda value: value.close())
        try:
            return PlateDownload(artifact)
        except BaseException:
            artifact.close()
            raise
