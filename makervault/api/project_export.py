import json
import hashlib
import os
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from sqlalchemy import func
from sqlmodel import Session, select
from fastapi import HTTPException

from db import LOCAL_CONTENT_STORE, engine
from file_utils import sanitize_filename
from models import (
    ArtifactRevision,
    Asset,
    AssetFile,
    ProjectMembership,
    ProjectRelationship,
    PlateRecipe,
    PlateRecipeVersion,
    PlateRecipeInstance,
    PrinterPreset,
    PrinterPresetSnapshot,
    MachineProfile,
)
from plate_records import check_instance_links, check_version_links, validate_record
from project_service import project_mutation_lock, require_active_project
from resource_limits import ensure_storage_reserve
from revision_export import write_artifact_history


def _project_tags(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [value for value in parsed if isinstance(value, str)] if isinstance(parsed, list) else []


def _snapshot_project(project_id: str):
    with project_mutation_lock, Session(engine) as session:
        project = require_active_project(session, project_id).model_copy(deep=True)
        def batched(statement):
            offset = 0
            while True:
                rows = list(session.exec(statement.offset(offset).limit(200)))
                if not rows:
                    break
                yield from rows
                offset += len(rows)

        memberships = [row.model_copy(deep=True) for row in batched(
            select(ProjectMembership)
            .where(ProjectMembership.project_id == project_id)
            .order_by(ProjectMembership.asset_id)
        )]
        relationships = [row.model_copy(deep=True) for row in batched(
            select(ProjectRelationship)
            .where(ProjectRelationship.project_id == project_id)
            .order_by(
                ProjectRelationship.source_asset_id,
                ProjectRelationship.target_asset_id,
                ProjectRelationship.kind,
                ProjectRelationship.id,
            )
        )]
        plates = {"recipes": [], "versions": [], "instances": []}
        source_assets = set()
        def record(model):
            row = model.model_dump()
            if "content_json" in row:
                row["content"] = json.loads(row.pop("content_json"))
            return row
        types = {"plate-recipes": PlateRecipe, "printer-presets": PrinterPreset,
                 "printer-preset-snapshots": PrinterPresetSnapshot, "machines": MachineProfile,
                 "artifacts": Asset, "revisions": ArtifactRevision}
        def get(catalog, identifier):
            model = session.get(types[catalog], identifier)
            return record(model) if model else None
        for recipe in batched(select(PlateRecipe).where(PlateRecipe.project_id == project_id).order_by(PlateRecipe.id)):
            plates["recipes"].append(validate_record("plate-recipes", record(recipe)))
            versions = 0
            for version in batched(select(PlateRecipeVersion).where(PlateRecipeVersion.recipe_id == recipe.id).order_by(PlateRecipeVersion.version)):
                versions += 1
                row = validate_record("plate-recipe-versions", record(version))
                check_version_links(row, get)
                if version.version != versions:
                    raise ValueError("Plate recipe history is incomplete")
                plates["versions"].append(row)
                identities = set()
                for instance in session.exec(select(PlateRecipeInstance).where(PlateRecipeInstance.version_id == version.id).order_by(PlateRecipeInstance.instance_id)):
                    link = validate_record("plate-recipe-instances", record(instance))
                    check_instance_links(link, row, get)
                    plates["instances"].append(link)
                    identities.add(instance.instance_id)
                    if instance.asset_id:
                        source_assets.add(instance.asset_id)
                if identities != {value["id"] for value in row["content"]["instances"]}:
                    raise ValueError("Plate recipe instance index differs")
            if versions != recipe.current_version:
                raise ValueError("Plate recipe current version differs")
        # Detached recipe sources are an explicit closure, not new memberships.
        member_ids = sorted({membership.asset_id for membership in memberships} | source_assets)
        assets: dict[str, Asset | None] = {}
        for asset_id in member_ids:
            asset = session.get(Asset, asset_id)
            assets[asset_id] = asset.model_copy(deep=True) if asset else None
        expected_bytes = 0
        for start in range(0, len(member_ids), 200):
            batch = member_ids[start:start + 200]
            expected_bytes += int(session.exec(
                select(func.coalesce(func.sum(ArtifactRevision.size), 0)).where(
                    ArtifactRevision.asset_id.in_(batch)
                )
            ).one())
            expected_bytes += int(session.exec(
                select(func.coalesce(func.sum(AssetFile.size), 0)).where(
                    AssetFile.asset_id.in_(batch)
                )
            ).one())
    return project, memberships, relationships, assets, expected_bytes, plates


def _build_project_export(project_id: str) -> tuple[Path, str]:
    project, memberships, relationships, assets, expected_bytes, plates = _snapshot_project(
        project_id
    )
    export_dir = LOCAL_CONTENT_STORE.local_path(".exports")
    export_dir.mkdir(parents=True, exist_ok=True)
    ensure_storage_reserve(export_dir, expected_bytes)
    handle, raw_path = tempfile.mkstemp(
        prefix=f"project-{project_id}-",
        suffix=".zip",
        dir=export_dir,
    )
    os.close(handle)
    Path(raw_path).unlink(missing_ok=True)
    export_path = Path(raw_path)
    manifest = {
        "format": "makersvault-project-export",
        "version": 3,
        "project": {
            "id": project.id,
            "name": project.name,
            "notes": project.notes,
            "creator": project.creator,
            "source_url": project.source_url,
            "license": project.license,
            "tags": _project_tags(project.tags_json),
            "created_at": project.created_at,
            "updated_at": project.updated_at,
        },
        "memberships": [],
        "relationships": [
            {
                "id": relationship.id,
                "source_asset_id": relationship.source_asset_id,
                "target_asset_id": relationship.target_asset_id,
                "kind": relationship.kind,
                "created_at": relationship.created_at,
            }
            for relationship in relationships
        ],
        "machines": [],
        "unresolved_machine_ids": [],
        "artifacts": [],
        "plate_recipes": plates,
        "plate_sources": [],
    }
    machine_snapshots: dict[str, dict] = {}
    unresolved_machine_ids: set[str] = set()
    revision_entries = {}
    try:
        with ZipFile(
            export_path,
            "w",
            compression=ZIP_DEFLATED,
            allowZip64=True,
        ) as archive:
            for membership in memberships:
                asset = assets.get(membership.asset_id)
                state = (
                    "missing"
                    if not asset
                    else "trashed"
                    if asset.deleted_at
                    else "active"
                )
                manifest["memberships"].append({
                    "artifact_id": membership.asset_id,
                    "created_at": membership.created_at,
                    "artifact_state": state,
                })
            member_ids = {membership.asset_id for membership in memberships}
            for asset_id, asset in sorted(assets.items()):
                state = "missing" if not asset else "trashed" if asset.deleted_at else "active"
                if not asset:
                    manifest["artifacts"].append({
                        "id": asset_id,
                        "name": None,
                        "filename": None,
                        "state": state,
                        "export_status": "unavailable",
                        "history_manifest_entry": None,
                        "machine_ids": [],
                        "unresolved_machine_ids": [],
                        "inclusion": "membership" if asset_id in member_ids else "plate_source_closure",
                    })
                    continue
                prefix = f"artifacts/{asset.id}"
                artifact_manifest, status = write_artifact_history(
                    archive,
                    asset.id,
                    prefix=prefix,
                    include_trashed=True,
                )
                for revision in artifact_manifest["revisions"]:
                    revision_entries[revision["id"]] = (asset.id, revision)
                artifact_machine_ids = sorted({
                    machine_id
                    for machine_id in [
                        artifact_manifest["artifact"].get("prepared_machine_id"),
                        *(
                            row["machine_id"]
                            for row in artifact_manifest["machine_associations"]
                        ),
                        *(
                            row.get("prepared_machine_id")
                            for row in artifact_manifest["revisions"]
                        ),
                    ]
                    if machine_id
                })
                for snapshot in artifact_manifest["machines"]:
                    machine_snapshots[snapshot["id"]] = snapshot
                unresolved = artifact_manifest["unresolved_machine_ids"]
                unresolved_machine_ids.update(unresolved)
                manifest["artifacts"].append({
                    "id": asset.id,
                    "name": asset.name,
                    "filename": asset.filename,
                    "state": state,
                    "export_status": status,
                    "history_manifest_entry": f"{prefix}/manifest.json",
                    "machine_ids": artifact_machine_ids,
                    "unresolved_machine_ids": unresolved,
                    "inclusion": "membership" if asset_id in member_ids else "plate_source_closure",
                })
            links = {(row["version_id"], row["instance_id"]): row for row in plates["instances"]}
            checked_entries = set()
            for version in plates["versions"]:
                for instance in version["content"]["instances"]:
                    link = links[(version["id"], instance["id"])]
                    source = instance["source"]
                    found = revision_entries.get(link["revision_id"])
                    entry = None
                    state = "deleted" if link["revision_id"] is None else "unavailable"
                    if found:
                        asset_id, revision = found
                        if asset_id != source["asset_id"] or revision["sha256"] != source["sha256"] or revision["size"] != source["bytes"]:
                            raise HTTPException(status_code=409, detail="A plate source revision changed during export")
                        entry = revision["primary_entry"]
                        state = "available" if entry else revision["content_state"]
                        if not entry and state == "ready":
                            state = "unavailable"
                        if entry and entry not in checked_entries:
                            # Verify bytes actually written to the archive, not a
                            # prior pathname check which could race a file change.
                            sha, size = hashlib.sha256(), 0
                            with archive.open(entry) as payload:
                                while chunk := payload.read(1024*1024):
                                    sha.update(chunk); size += len(chunk)
                            if sha.hexdigest() != source["sha256"] or size != source["bytes"]:
                                raise HTTPException(status_code=409, detail="A plate source changed during export; no archive was published")
                            checked_entries.add(entry)
                    manifest["plate_sources"].append({
                        "version_id": version["id"], "instance_id": instance["id"],
                        "asset_id": source["asset_id"], "revision_id": source["revision_id"],
                        "sha256": source["sha256"], "bytes": source["bytes"],
                        "state": state, "entry": entry,
                        "project_member": source["asset_id"] in member_ids,
                    })
            manifest["machines"] = [
                machine_snapshots[machine_id]
                for machine_id in sorted(machine_snapshots)
            ]
            manifest["unresolved_machine_ids"] = sorted(unresolved_machine_ids)
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, indent=2, sort_keys=True),
            )
    except Exception:
        export_path.unlink(missing_ok=True)
        raise

    download_name = f"{sanitize_filename(project.name)}-project.zip"
    return export_path, download_name


def build_project_export(project_id: str) -> tuple[Path, str]:
    with project_mutation_lock:
        return _build_project_export(project_id)
