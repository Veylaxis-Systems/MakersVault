"""Separate, download-only authority for one exact generated plate and adapter.

Keys/purpose/routes are distinct from legacy asset grants and preset-import
capabilities. A grant is reusable for its short lifetime, but every redemption
rechecks its issuing session, current role, lifecycle and exact source bytes.
"""
import hashlib
import hmac
import time
from types import SimpleNamespace
import uuid

import jwt
from jwt import PyJWTError

import auth
from authorization import Permission
from plate_contract import checksum, identity, integer
from plate_export import EXPORTER, MAX_OUTPUT_BYTES, export_identity
from plate_export_service import generate
from plate_service import fail
from plate_sources import checkpoint
from preset_contract import exact


ADAPTERS = frozenset({"bambu", "orca", "prusa"})
ROLE = "generated_plate"
PURPOSE = "plate-handoff-v1"
TTL = 90
FIELDS = {"iss", "aud", "typ", "sub", "version_id", "recipe_sha256", "exporter", "file_id", "sha256", "size", "filename",
          "tool", "adapter_id", "content_role", "user_id", "session_id", "jti", "iat", "nbf", "exp"}


def signing_key():
    return hmac.new(auth.AUTH_SECRET.encode("utf-8"), b"makersvault-v5.1-plate-handoff", hashlib.sha256).digest()


def decode(token):
    if not isinstance(token, str) or not 16 <= len(token) <= 4096:
        fail(401, "Invalid or expired plate handoff grant")
    try:
        payload = jwt.decode(token, signing_key(), algorithms=["HS256"], audience=auth.HANDOFF_AUDIENCE,
                             issuer=auth.HANDOFF_ISSUER, options={"require": sorted(FIELDS)})
        exact(payload, FIELDS)
        if (payload["typ"] != PURPOSE or payload["tool"] != "open" or payload["content_role"] != ROLE
            or payload["adapter_id"] not in ADAPTERS or payload["exporter"] != EXPORTER):
            raise ValueError("plate scope")
        for name in ("sub", "version_id", "user_id", "session_id"):
            identity(payload[name])
        if str(uuid.UUID(payload["jti"])) != payload["jti"]:
            raise ValueError("plate nonce")
        checksum(payload["recipe_sha256"]); checksum(payload["sha256"])
        integer(payload["size"], 1, MAX_OUTPUT_BYTES)
        for name in ("iat", "nbf", "exp"):
            integer(payload[name], 1, 2**53-1)
        if payload["nbf"] != payload["iat"] or payload["exp"]-payload["iat"] != TTL:
            raise ValueError("plate lifetime")
        artifact_id = export_identity(payload["recipe_sha256"])
        if payload["file_id"] != artifact_id or payload["filename"] != "plate-"+artifact_id+".3mf":
            raise ValueError("plate identity")
        return payload
    except (PyJWTError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        fail(401, "Invalid or expired plate handoff grant")


def create(engine, principal, recipe_id, body, *, cancelled, deadline):
    exact(body, {"version_id", "sha256", "adapter_id"})
    if not isinstance(body["adapter_id"], str) or body["adapter_id"] not in ADAPTERS:
        fail(422, "Choose Bambu Studio, OrcaSlicer or PrusaSlicer explicitly")
    artifact = generate(engine, principal, recipe_id, body["version_id"], body["sha256"],
                        cancelled=cancelled, deadline=deadline, permission=Permission.HANDOFF_CREATE)
    try:
        checkpoint(cancelled, deadline)
        now = int(time.time())
        payload = {"iss": auth.HANDOFF_ISSUER, "aud": auth.HANDOFF_AUDIENCE, "typ": PURPOSE,
            "sub": recipe_id, "version_id": artifact.version_id, "recipe_sha256": artifact.recipe_sha256,
            "exporter": EXPORTER, "file_id": artifact.metadata["identity"], "sha256": artifact.metadata["sha256"],
            "size": artifact.metadata["bytes"], "filename": artifact.filename, "tool": "open", "adapter_id": body["adapter_id"],
            "content_role": ROLE, "user_id": principal.user_id, "session_id": principal.session_id,
            "jti": str(uuid.uuid4()), "iat": now, "nbf": now, "exp": now+TTL}
        grant = jwt.encode(payload, signing_key(), algorithm="HS256")
        return {"redeem_url": "/plates/handoff/redeem", "grant": grant, "filename": artifact.filename, "expires_in": TTL,
                "adapter_id": body["adapter_id"], "content_role": ROLE, "sha256": payload["sha256"], "size": payload["size"],
                "artifact_id": payload["file_id"]}
    finally:
        artifact.close()


def redeem(engine, payload, *, cancelled, deadline):
    principal = SimpleNamespace(user_id=payload["user_id"], session_id=payload["session_id"])
    if int(time.time()) >= payload["exp"]:
        fail(401, "Plate handoff expired; request a fresh grant")
    artifact = generate(engine, principal, payload["sub"], payload["version_id"], payload["recipe_sha256"],
                        cancelled=cancelled, deadline=deadline, permission=Permission.HANDOFF_CREATE)
    try:
        if int(time.time()) >= payload["exp"]:
            fail(401, "Plate handoff expired; request a fresh grant")
        if (artifact.metadata["identity"] != payload["file_id"] or artifact.metadata["sha256"] != payload["sha256"]
            or artifact.metadata["bytes"] != payload["size"] or artifact.filename != payload["filename"]):
            fail(409, "Generated plate differs from its exact grant; request a fresh grant")
        return artifact
    except BaseException:
        artifact.close()
        raise
