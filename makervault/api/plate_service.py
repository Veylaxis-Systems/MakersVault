"""Project-scoped planning and immutable recipe lifecycle; no slicing or byte cache."""
from contextlib import contextmanager
import copy
import json
import time

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from models import (ArtifactRevision, Asset, BrowserSession, MachineProfile, PlateRecipe,
                    PlateRecipeInstance, PlateRecipeVersion, PrinterPreset,
                    PrinterPresetSnapshot, ProjectMembership, UserAccount)
from plate_contract import (INSTANCE_ID, MAX_SOURCE_BYTES, MAX_SOURCE_TRIANGLES, MAX_UNIQUE_SOURCES, checksum, identity, integer,
                            layout_input, layout_verdict, preset_reference, recipe_content,
                            recipe_instances)
from plate_geometry import ALGORITHM, MAX_INSTANCES, TOLERANCE_MM, finite
from plate_sources import analyze_revisions, checkpoint
from plate_supervisor import compute_layout
from preset_contract import canonical, digest, exact, label
from preset_service import timestamp
from project_service import project_mutation_lock, require_active_project


CORE_FIELDS = {"base_version_id", "preset", "spacing_mm", "clearance_mm", "instances"}


def fail(status, message):
    raise HTTPException(status_code=status, detail=message)


@contextmanager
def transaction(engine):
    with project_mutation_lock, Session(engine) as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        try:
            yield session
            session.commit()
        except IntegrityError:
            session.rollback()
            fail(409, "Plate name or version conflicts; reload and review")


def live_owner(session, principal):
    account = session.get(UserAccount, principal.user_id)
    browser = session.get(BrowserSession, principal.session_id)
    if (account is None or browser is None or browser.user_id != principal.user_id or not account.enabled
        or account.password_change_required or account.role not in {"member", "administrator"}
        or browser.revoked_at is not None or min(browser.idle_expires_at, browser.absolute_expires_at) <= int(time.time())):
        fail(403, "Plate planning authorization is no longer valid")
    return account


def require_recipe(session, recipe_id, *, archived=False):
    recipe = session.get(PlateRecipe, identity(recipe_id))
    if recipe is None or (recipe.archived_at and not archived):
        fail(404, "Plate recipe not found")
    require_active_project(session, recipe.project_id)
    return recipe


def new_source(session, project_id, revision_id, expected_sha=None):
    revision = session.get(ArtifactRevision, identity(revision_id))
    asset = session.get(Asset, revision.asset_id) if revision else None
    membership = session.get(ProjectMembership, (project_id, asset.id)) if asset else None
    if revision is None or asset is None or asset.deleted_at or membership is None:
        fail(409, "New plate sources must be active Project members")
    if revision.content_state != "ready" or not revision.sha256 or not revision.filename.lower().endswith(".stl"):
        fail(409, "Choose an available verified STL revision")
    if expected_sha is not None and revision.sha256 != checksum(expected_sha):
        fail(409, "Source identity changed; review dimensions again")
    return revision


def analyze(engine, principal, project_id, body, *, cancelled, deadline):
    exact(body, {"revision_ids"})
    ids = body["revision_ids"]
    if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_UNIQUE_SOURCES:
        fail(422, "Select between 1 and 32 STL revisions")
    for value in ids:
        identity(value)
    if len(set(ids)) != len(ids):
        fail(422, "Select each source revision once")
    checkpoint(cancelled, deadline)
    with Session(engine) as session:
        live_owner(session, principal); require_active_project(session, identity(project_id))
        revisions = [new_source(session, project_id, value).model_copy(deep=True) for value in ids]
    sources = analyze_revisions(revisions, cancelled=cancelled, deadline=deadline)
    with Session(engine) as session:
        live_owner(session, principal); require_active_project(session, project_id)
        for source in sources:
            current = new_source(session, project_id, source["revision_id"], source["sha256"])
            if current.size != source["bytes"]:
                fail(409, "Source changed during analysis")
    checkpoint(cancelled, deadline)
    return {"sources": sources, "units": "undeclared", "requires_dimension_confirmation": True}


def _input(body):
    exact(body, CORE_FIELDS)
    if body["base_version_id"] is not None:
        identity(body["base_version_id"])
    if body["preset"] is not None:
        exact(body["preset"], {"id", "version"})
        identity(body["preset"]["id"]); integer(body["preset"]["version"], 1, 2**31-1)
    finite(body["spacing_mm"], 0, 100); finite(body["clearance_mm"], 0, 100)
    values = body["instances"]
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_INSTANCES:
        fail(422, "A plate supports between 1 and 100 instances")
    ids = set()
    for value in values:
        exact(value, {"id", "revision_id", "sha256", "units", "units_confirmed", "transform"})
        if not isinstance(value["id"], str) or INSTANCE_ID.fullmatch(value["id"]) is None or value["id"] in ids:
            fail(422, "Instance identities must be distinct")
        ids.add(value["id"])
        identity(value["revision_id"]); checksum(value["sha256"])
        if value["units"] not in ("mm", "inch") or value["units_confirmed"] is not True:
            fail(422, "Confirm mm or inch dimensions for each instance")


def _preset(session, selection, base):
    if selection is None:
        if base is None:
            fail(422, "Choose an active saved printer preset")
        content = json.loads(base.content_json)
        return content["preset"], {"preset_id": base.preset_id, "preset_snapshot_id": base.preset_snapshot_id, "machine_id": base.machine_id}
    preset = session.get(PrinterPreset, selection["id"])
    machine = session.get(MachineProfile, preset.machine_id) if preset and preset.machine_id else None
    if preset is None or preset.archived_at or machine is None or machine.archived_at or machine.category != "fdm_printer" or preset.current_version != selection["version"]:
        fail(409, "Preset changed or target is unavailable; choose an active FDM preset")
    stored = session.exec(select(PrinterPresetSnapshot).where(PrinterPresetSnapshot.preset_id == preset.id, PrinterPresetSnapshot.version == preset.current_version)).first()
    if stored is None:
        fail(409, "Preset snapshot is unavailable")
    value = preset_reference({"id": preset.id, "snapshot_id": stored.id, "version": stored.version, "sha256": stored.sha256,
        "content": json.loads(stored.content_json), "machine": {key: getattr(machine, key) for key in ("id", "name", "category", "manufacturer", "model")}})
    return value, {"preset_id": preset.id, "preset_snapshot_id": stored.id, "machine_id": machine.id}


def _target_warnings(session, links):
    preset = session.get(PrinterPreset, links["preset_id"]) if links["preset_id"] else None
    machine = session.get(MachineProfile, links["machine_id"]) if links["machine_id"] else None
    return (["preset_deleted"] if preset is None else ["preset_archived"] if preset.archived_at else []) + (
            ["machine_deleted"] if machine is None else ["machine_archived"] if machine.archived_at else [])


def _prepare(session, principal, project_id, recipe_id, body, expected_version=None):
    live_owner(session, principal); require_active_project(session, identity(project_id))
    recipe, base = None, None
    if recipe_id is not None:
        recipe = require_recipe(session, recipe_id)
        if recipe.project_id != project_id:
            fail(404, "Plate recipe not found in this Project")
        if expected_version is not None and recipe.current_version != expected_version:
            fail(409, "Plate changed; reload and review before saving")
        base = session.get(PlateRecipeVersion, body["base_version_id"]) if body["base_version_id"] else None
        if base is None or base.recipe_id != recipe_id:
            fail(409, "Choose an existing version of this recipe")
    elif body["base_version_id"] is not None:
        fail(422, "A new plate cannot silently borrow another recipe's sources")
    preset, target_links = _preset(session, body["preset"], base)
    old_sources, old_links = {}, {}
    if base:
        base_content = recipe_content(json.loads(base.content_json), check_layout=False)
        if digest(base_content) != base.sha256 or base_content["project_id"] != project_id:
            fail(409, "Saved recipe identity is inconsistent")
        for value in base_content["instances"]:
            source = value["source"]
            old_sources[source["revision_id"]] = source
            link = session.get(PlateRecipeInstance, (base.id, value["id"]))
            if link is None:
                fail(409, "Recipe source index is incomplete")
            if (link.asset_id is not None and link.asset_id != source["asset_id"]) or (link.revision_id is not None and link.revision_id != source["revision_id"]):
                fail(409, "Saved source identity is inconsistent")
            old_links[source["revision_id"]] = {"asset_id": link.asset_id, "revision_id": link.revision_id}
    sources, live_links, revisions, statuses, facts, identities = {}, {}, [], [], [], {}
    for value in body["instances"]:
        revision_id = value["revision_id"]
        if revision_id in live_links:
            if value["sha256"] != identities[revision_id]:
                fail(422, "One revision cannot have conflicting identities")
            continue
        identities[revision_id] = value["sha256"]
        detached, reason = False, None
        if revision_id in old_sources:
            source, link = old_sources[revision_id], old_links[revision_id]
            if value["sha256"] != source["sha256"]:
                fail(409, "Saved source identity cannot be replaced")
            revision = session.get(ArtifactRevision, link["revision_id"]) if link["revision_id"] else None
            asset = session.get(Asset, link["asset_id"]) if link["asset_id"] else None
            if revision is not None and (revision.asset_id != source["asset_id"] or revision.sha256 != source["sha256"] or revision.size != source["bytes"]):
                fail(409, "Saved revision identity is inconsistent")
            if revision is None or asset is None:
                reason = "source_deleted"
            elif asset.deleted_at:
                reason = "source_trashed"
            elif revision.content_state != "ready":
                reason = "source_" + revision.content_state
            detached = asset is not None and session.get(ProjectMembership, (project_id, asset.id)) is None
            sources[revision_id] = copy.deepcopy(source)
            live_links[revision_id] = dict(link)
        else:
            revision = new_source(session, project_id, revision_id, value["sha256"])
            live_links[revision_id] = {"asset_id": revision.asset_id, "revision_id": revision.id}
        if reason is None:
            revisions.append(revision.model_copy(deep=True))
        statuses.append({"revision_id": revision_id, "state": reason or "requires_byte_check", "detached": detached})
        facts.append({"id": revision_id, "expected_sha256": value["sha256"], "live": live_links[revision_id],
                      "revision": {key: getattr(revision, key) for key in ("asset_id", "sha256", "size", "filename", "storage_path", "source_path", "content_state")} if revision else None})
    if len(live_links) > MAX_UNIQUE_SOURCES:
        fail(422, "Select at most 32 unique STL revisions")
    sizes = {row.id: row.size for row in revisions}
    sizes.update({key: value["bytes"] for key, value in sources.items()})
    if sum(sizes.values()) > MAX_SOURCE_BYTES or sum(value["triangles"] for value in sources.values()) > MAX_SOURCE_TRIANGLES:
        fail(422, "Plate source budget exceeded; select fewer sources")
    target_warnings = _target_warnings(session, target_links)
    guard = canonical({"facts": facts, "preset": preset, "links": target_links, "statuses": statuses, "target_warnings": target_warnings})
    return {"recipe": recipe, "preset": preset, "target_links": target_links, "sources": sources, "source_links": live_links,
            "revisions": revisions, "statuses": statuses, "target_warnings": target_warnings, "guard": guard}


def _compute(context, body, operation, cancelled, deadline):
    checkpoint(cancelled, deadline)
    sources = context["sources"]
    if context["revisions"]:
        analyses = analyze_revisions(context["revisions"], cancelled=cancelled, deadline=deadline)
        for source in analyses:
            old = sources.get(source["revision_id"])
            # Renaming is descriptive; old geometry/identity must still match.
            if old is not None and any(old[key] != source[key] for key in source if key != "filename"):
                fail(409, "Saved geometry differs from its exact STL; source review required")
            if old is None:
                sources[source["revision_id"]] = source
        for status in context["statuses"]:
            if status["state"] == "requires_byte_check":
                status["state"] = "verified"
    instances = [{"id": value["id"], "source": sources[value["revision_id"]], "units": value["units"],
                  "units_confirmed": True, "unit_scale": 1 if value["units"] == "mm" else 25.4,
                  "transform": copy.deepcopy(value["transform"])} for value in body["instances"]]
    recipe_instances(instances)
    effective = context["preset"]["content"]["effective"]
    if operation == "arrange":
        arranged = compute_layout(effective, [{"id": value["id"], "bounds": value["source"]["bounds"], "units": value["units"]} for value in instances],
                                  spacing=body["spacing_mm"], clearance=body["clearance_mm"], cancelled=cancelled, deadline=deadline)
        for value, result in zip(instances, arranged["instances"]):
            value["transform"] = result["transform"]
    placed = layout_input(instances)
    checked = compute_layout(effective, placed, spacing=body["spacing_mm"], clearance=body["clearance_mm"], validate=True,
                             cancelled=cancelled, deadline=deadline) if placed else {
        "algorithm": ALGORITHM, "tolerance_mm": TOLERANCE_MM, "valid": True, "instances": []}
    verdict = layout_verdict(effective, instances, body["spacing_mm"], body["clearance_mm"], placed_verdict=checked)
    return instances, verdict


def _content(project_id, context, body, instances, verdict):
    return recipe_content({"schema_version": 1, "project_id": project_id, "preset": context["preset"],
        "algorithm": ALGORITHM, "spacing_mm": body["spacing_mm"], "clearance_mm": body["clearance_mm"],
        "tolerance_mm": TOLERANCE_MM, "instances": instances, "validation": verdict, "captured_at": timestamp()}, check_layout=False)


def plan(engine, principal, project_id, recipe_id, body, operation, *, cancelled, deadline):
    _input(body)
    if operation not in ("arrange", "validate"):
        fail(422, "Choose arrange or validate")
    with Session(engine) as session:
        context = _prepare(session, principal, project_id, recipe_id, body)
    instances, verdict = _compute(context, body, operation, cancelled, deadline)
    with Session(engine) as session:
        after = _prepare(session, principal, project_id, recipe_id, body)
        if after["guard"] != context["guard"]:
            fail(409, "Project sources or target changed during planning; review again")
    checkpoint(cancelled, deadline)
    return {"content": _content(project_id, context, body, instances, verdict), "source_status": context["statuses"],
            "target_warnings": context["target_warnings"], "can_generate": verdict["valid"] and
            all(row["state"] == "verified" for row in context["statuses"]) and not any(code.endswith("_deleted") for code in context["target_warnings"])}


def save(engine, principal, project_id, recipe_id, body, *, cancelled, deadline):
    exact(body, CORE_FIELDS | {"name", "expected_version"})
    name = label(body["name"]).strip()
    expected = body["expected_version"]
    if recipe_id is None:
        if expected is not None:
            fail(422, "A new recipe has no expected version")
    else:
        integer(expected, 1, 2**31-2)
    core = {key: body[key] for key in CORE_FIELDS}
    _input(core)
    checkpoint(cancelled, deadline)
    with Session(engine) as session:
        context = _prepare(session, principal, project_id, recipe_id, core, expected)
    instances, verdict = _compute(context, core, "validate", cancelled, deadline)
    content = _content(project_id, context, core, instances, verdict)
    with transaction(engine) as session:
        checkpoint(cancelled, deadline)
        current = _prepare(session, principal, project_id, recipe_id, core, expected)
        if current["guard"] != context["guard"]:
            fail(409, "Project sources or target changed during planning; review again")
        captured = content["captured_at"]
        recipe = current["recipe"] or PlateRecipe(project_id=project_id, name=name, created_at=captured, updated_at=captured)
        if recipe_id is not None:
            recipe.current_version += 1
        recipe.name, recipe.updated_at = name, captured
        session.add(recipe); session.flush()
        version = PlateRecipeVersion(recipe_id=recipe.id, version=recipe.current_version,
            content_json=canonical(content), sha256=digest(content), created_at=captured, **current["target_links"])
        session.add(version); session.flush()
        for instance in instances:
            links = current["source_links"][instance["source"]["revision_id"]]
            session.add(PlateRecipeInstance(version_id=version.id, instance_id=instance["id"], **links))
        session.flush()
        checkpoint(cancelled, deadline)
        return {"id": recipe.id, "version_id": version.id, "version": version.version, "sha256": version.sha256,
                "validation": verdict, "source_status": context["statuses"], "target_warnings": context["target_warnings"]}


def list_recipes(engine, project_id, include_archived=False, offset=0, limit=100):
    with Session(engine) as session:
        require_active_project(session, identity(project_id))
        statement = select(PlateRecipe).where(PlateRecipe.project_id == project_id)
        if not include_archived:
            statement = statement.where(PlateRecipe.archived_at.is_(None))
        return [row.model_dump() for row in session.exec(statement.order_by(PlateRecipe.updated_at.desc(), PlateRecipe.id).offset(offset).limit(limit))]


def save_version(engine, principal, recipe_id, body, *, cancelled, deadline):
    with Session(engine) as session:
        live_owner(session, principal)
        project_id = require_recipe(session, recipe_id).project_id
    return save(engine, principal, project_id, recipe_id, body, cancelled=cancelled, deadline=deadline)


def list_versions(engine, recipe_id, offset=0, limit=100):
    with Session(engine) as session:
        require_recipe(session, recipe_id, archived=True)
        return [{"id": row.id, "version": row.version, "sha256": row.sha256, "created_at": row.created_at}
                for row in session.exec(select(PlateRecipeVersion).where(PlateRecipeVersion.recipe_id == recipe_id)
                    .order_by(PlateRecipeVersion.version.desc()).offset(offset).limit(limit))]


def recipe_detail(engine, recipe_id, version_number=None):
    with Session(engine) as session:
        recipe = require_recipe(session, recipe_id, archived=True)
        selected = recipe.current_version if version_number is None else integer(version_number, 1, 2**31-1)
        version = session.exec(select(PlateRecipeVersion).where(PlateRecipeVersion.recipe_id == recipe_id, PlateRecipeVersion.version == selected)).first()
        if version is None:
            fail(404, "Recipe version not found")
        content = json.loads(version.content_json)
        statuses = []
        for instance in content["instances"]:
            link = session.get(PlateRecipeInstance, (version.id, instance["id"]))
            asset = session.get(Asset, link.asset_id) if link and link.asset_id else None
            revision = session.get(ArtifactRevision, link.revision_id) if link and link.revision_id else None
            reason = "source_deleted" if asset is None or revision is None else "source_trashed" if asset.deleted_at else (
                "requires_byte_check" if revision.content_state == "ready" else "source_"+revision.content_state)
            statuses.append({"instance_id": instance["id"], "state": reason,
                             "detached": asset is not None and session.get(ProjectMembership, (recipe.project_id, asset.id)) is None})
        links = {key: getattr(version, key) for key in ("preset_id", "preset_snapshot_id", "machine_id")}
        return {**recipe.model_dump(), "version": {"id": version.id, "version": version.version, "sha256": version.sha256,
                "content": content, "created_at": version.created_at}, "source_status": statuses,
                "target_warnings": _target_warnings(session, links), "requires_regeneration_check": True}


def archive_recipe(engine, principal, recipe_id, archived):
    with transaction(engine) as session:
        live_owner(session, principal)
        recipe = require_recipe(session, recipe_id, archived=True)
        recipe.archived_at, recipe.updated_at = timestamp() if archived else None, timestamp()
        session.add(recipe)
        return recipe.model_dump()


def delete_recipe(engine, principal, recipe_id, body):
    exact(body, {"confirmation"})
    if body["confirmation"] != "PERMANENTLY DELETE PLATE":
        fail(400, "Type PERMANENTLY DELETE PLATE")
    with transaction(engine) as session:
        account = live_owner(session, principal)
        if account.role != "administrator":
            fail(403, "Administrator permission required")
        recipe = require_recipe(session, recipe_id, archived=True)
        if not recipe.archived_at:
            fail(409, "Archive the recipe before permanent deletion")
        session.delete(recipe)
        return {"deleted": True}
