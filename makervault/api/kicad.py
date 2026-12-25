"""Identify one archived KiCad design. Keep the uploaded ZIP byte-for-byte."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import stat
import struct
from zipfile import BadZipFile, ZipFile, ZipInfo
import zlib

from archive_limits import bounded_archive_infos, validate_archive_member
from config import (
    ARCHIVE_MAX_EXPANDED_BYTES, ARCHIVE_METADATA_MAX_BYTES, PREVIEW_AUTO_MAX_BYTES,
    PREVIEW_DETAIL_MAX_BYTES,
)


PROJECT_MIME = "application/vnd.kicad.project+zip"
DRAWINGS = (".kicad_pcb", ".kicad_sch")
MAX_ENTRIES = 4096
MAX_EXPANDED = 512 * 1024 * 1024
MAX_PROJECT = 2 * 1024 * 1024
MAX_DIRECTORY = 2 * 1024 * 1024
ARCHIVE_ERRORS = (OSError, ValueError, BadZipFile, EOFError, RuntimeError, zlib.error, struct.error)
UNSAFE_NAME = re.compile(r'[<>:"\\|?*\x00-\x1f]|(?:^|/)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|/|$)', re.I)


class DrawingTooLarge(ValueError):
    pass


@dataclass(frozen=True)
class Project:
    name: str
    drawings: list[ZipInfo]
    files: int


def _check_directory(path: Path) -> None:
    # ZipFile builds all ZipInfo objects before exposing infolist(). Bound the
    # central directory first, including for unrelated ZIPs supplied on upload.
    with path.open("rb") as src:
        # End record, maximum ZIP comment and optional ZIP64 locator.
        length = 22 + 65535 + 20
        src.seek(max(0, path.stat().st_size - length))
        tail = src.read(length)
    pos = tail.rfind(b"PK\x05\x06")
    if pos < 0 or len(tail) - pos < 22:
        raise ValueError("Missing ZIP directory")
    disk, start, count, total, size, offset, comment = struct.unpack_from("<4H2IH", tail, pos + 4)
    if (disk or start or count != total or not 0 < total <= MAX_ENTRIES
            or size > min(MAX_DIRECTORY, ARCHIVE_METADATA_MAX_BYTES)
            or pos + 22 + comment != len(tail)
            or offset + size + 22 + comment != path.stat().st_size
            or (pos >= 20 and tail[pos-20:pos-16] == b"PK\x06\x07")):
        raise ValueError("Unsupported or oversized ZIP directory")


def _inspect(archive: ZipFile) -> Project:
    seen = set()
    projects = []
    drawings = []
    expanded = files = 0
    infos = bounded_archive_infos(archive)
    if len(infos) > MAX_ENTRIES:
        raise ValueError("Too many project entries")
    for info in infos:
        name = info.filename.removesuffix("/")
        key = name.casefold()
        kind = stat.S_IFMT(info.external_attr >> 16)
        if (info.orig_filename != info.filename or info.flag_bits & 1
                or kind not in (0, stat.S_IFREG, stat.S_IFDIR)
                or key in seen or UNSAFE_NAME.search(name)
                or len(name.encode("utf-8")) > 1024
                or any(not part or part.endswith((".", " ")) for part in name.split("/"))):
            raise ValueError("Ambiguous or unsafe archive member")
        seen.add(key)
        validate_archive_member(info)
        expanded += info.file_size
        if expanded > min(MAX_EXPANDED, ARCHIVE_MAX_EXPANDED_BYTES):
            raise ValueError("Project exceeds expansion limit")
        if info.is_dir():
            continue
        files += 1
        if key.endswith(".kicad_pro"):
            projects.append(info)
        elif key.endswith(DRAWINGS):
            drawings.append(info)
    if len(projects) != 1:
        raise ValueError("Expected a single KiCad project")
    project = projects[0]
    stem = project.filename.rsplit(".", 1)[0]
    primary = [stem + ext for ext in DRAWINGS]
    if not any(d.filename in primary for d in drawings):
        raise ValueError("No matching board or schematic")
    if project.file_size > min(MAX_PROJECT, ARCHIVE_METADATA_MAX_BYTES):
        raise ValueError("Project descriptor exceeds metadata limit")
    if not isinstance(json.loads(archive.read(project).decode("utf-8-sig")), dict):
        raise ValueError("Invalid project descriptor")
    # Show the matching board first, then its root schematic, then other sheets.
    drawings.sort(key=lambda d: (primary.index(d.filename) if d.filename in primary else 2, d.filename))
    return Project(project.filename, drawings, files)


def inspect_project(path: Path) -> Project | None:
    try:
        _check_directory(path)
        with ZipFile(path) as archive:
            return _inspect(archive)
    except ARCHIVE_ERRORS:
        return None


def classify_project(filename: str, mime: str, path: Path) -> str:
    if filename.lower().endswith(".zip") and inspect_project(path):
        return PROJECT_MIME
    # Client-provided MIME alone never enables archive handoff.
    return "application/octet-stream" if mime == PROJECT_MIME else mime


def read_project(path: Path, drawing: int | None, *, detail: bool = False) -> dict | bytes:
    _check_directory(path)
    with ZipFile(path) as archive:
        project = _inspect(archive)
        if drawing is None:
            return {"project": project.name, "files": project.files,
                    "drawings": [info.filename for info in project.drawings]}
        if not 0 <= drawing < len(project.drawings):
            raise ValueError("Unknown KiCad drawing")
        selected = project.drawings[drawing]
        if selected.file_size > (PREVIEW_DETAIL_MAX_BYTES if detail else PREVIEW_AUTO_MAX_BYTES):
            raise DrawingTooLarge("Drawing exceeds preview limit")
        return archive.read(selected)
