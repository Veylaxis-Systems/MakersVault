"""Held-handle access for already authorized vault revisions, never browser paths.

Run resolution/opening only inside a bounded planning job. Linux O_PATH walks
reject symlinks/special files before opening for data I/O. Mount/kernel stalls
remain possible; cancellation cannot promise hard-real-time filesystem behavior.
"""
import os
from pathlib import Path
import stat
import sys
import time

from plate_contract import MAX_SOURCE_BYTES, MAX_SOURCE_TRIANGLES, MAX_UNIQUE_SOURCES, source_reference
from plate_geometry import MAX_STL_BYTES, PlateError
from plate_supervisor import analyze_descriptor


def checkpoint(cancelled, deadline):
    if cancelled is not None and cancelled.is_set():
        raise PlateError("plate_cancelled")
    if time.monotonic() >= deadline:
        raise PlateError("plate_deadline")


def open_regular(path):
    if not sys.platform.startswith("linux"):
        raise PlateError("plate_worker_platform_unsupported")
    path = Path(path)
    if not path.is_absolute() or len(path.parts) > 128 or ".." in path.parts or len(path.parts) < 2:
        raise PlateError("stl_source_unavailable")
    directory = held = readable = None
    flags = os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        directory = os.open("/", flags | os.O_DIRECTORY)
        for part in path.parts[1:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory); directory = child
        held = os.open(path.name, flags, dir_fd=directory)
        before = os.fstat(held)
        if not stat.S_ISREG(before.st_mode) or not 1 <= before.st_size <= MAX_STL_BYTES:
            raise PlateError("stl_source_unavailable")
        # Reopen our held inode, not a pathname which an external writer can swap.
        readable = os.open(f"/proc/self/fd/{held}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        after = os.fstat(readable)
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
            raise PlateError("stl_source_changed")
        result, readable = readable, None
        return result
    except OSError as exc:
        raise PlateError("stl_source_unavailable") from exc
    finally:
        for descriptor in (readable, held, directory):
            if descriptor is not None:
                os.close(descriptor)


def analyze_revisions(revisions, *, cancelled, deadline):
    # Callers must check permission, Project membership, Trash state and exact
    # revision identity before reaching this function. No DB writes occur here.
    if not 1 <= len(revisions) <= MAX_UNIQUE_SOURCES or len({r.id for r in revisions}) != len(revisions):
        raise PlateError("plate_source_count_budget")
    if any(type(r.size) is not int or not 1 <= r.size <= MAX_STL_BYTES for r in revisions) or sum(r.size for r in revisions) > MAX_SOURCE_BYTES:
        raise PlateError("plate_source_bytes_budget")
    from revision_workflow import resolve_revision_content_path
    result, triangles = [], 0
    for revision in revisions:
        checkpoint(cancelled, deadline)
        path = resolve_revision_content_path(revision)
        if path is None:
            raise PlateError("stl_source_unavailable")
        checkpoint(cancelled, deadline)
        descriptor = open_regular(path)
        try:
            checkpoint(cancelled, deadline)
            analysis = analyze_descriptor(descriptor, revision.size, revision.sha256, cancelled=cancelled, deadline=deadline)
        finally:
            os.close(descriptor)
        triangles += analysis["triangles"]
        if triangles > MAX_SOURCE_TRIANGLES:
            raise PlateError("plate_source_triangles_budget")
        result.append(source_reference({"asset_id": revision.asset_id, "revision_id": revision.id,
            "sha256": revision.sha256, "bytes": revision.size, "filename": revision.filename,
            "format": analysis["format"], "triangles": analysis["triangles"], "bounds": analysis["bounds"]}))
    checkpoint(cancelled, deadline)
    return result
