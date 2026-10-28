"""Export-specific descriptor/result checks around the shared worker boundary."""
import os
from pathlib import Path
import stat
import sys

from plate_contract import checksum
from plate_export import EXPORTER, MAX_OUTPUT_BYTES, MAX_OUTPUT_TRIANGLES, export_identity
from plate_geometry import PlateError
from plate_supervisor import _invoke


_WORKER = Path(__file__).with_name("plate_export_worker.py").resolve()


def export_descriptors(output, descriptors, content, recipe_sha256, *, cancelled=None, deadline=None):
    if not sys.platform.startswith("linux"):
        raise PlateError("plate_worker_platform_unsupported")
    import fcntl
    checksum(recipe_sha256)
    sources = {value["source"]["revision_id"]: value["source"] for value in content["instances"]}
    if set(descriptors) != set(sources) or not 1 <= len(sources) <= 32:
        raise PlateError("plate_export_sources_invalid")
    fds = (output.fileno(), *(descriptors[key] for key in sources))
    try:
        if any(type(fd) is not int or fd <= 2 for fd in fds) or len(set(fds)) != len(fds):
            raise PlateError("plate_export_descriptor_invalid")
        out = os.fstat(fds[0])
        if (not stat.S_ISREG(out.st_mode) or out.st_size != 0 or out.st_nlink != 0
            or fcntl.fcntl(fds[0], fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDWR):
            raise PlateError("plate_export_descriptor_invalid")
        for revision_id, fd in zip(sources, fds[1:]):
            status = os.fstat(fd)
            if (not stat.S_ISREG(status.st_mode) or status.st_size != sources[revision_id]["bytes"]
                or fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY):
                raise PlateError("stl_descriptor_invalid")
    except OSError as exc:
        raise PlateError("plate_export_descriptor_invalid") from exc
    result = _invoke({"content": content, "recipe_sha256": recipe_sha256}, _WORKER, fds,
                     tuple(str(fd) for fd in fds), cancelled, deadline)
    try:
        if (not isinstance(result, dict) or set(result) != {"exporter", "identity", "sha256", "bytes", "objects", "triangles"}
            or result["exporter"] != EXPORTER or result["identity"] != export_identity(recipe_sha256)
            or type(result["bytes"]) is not int or not 1 <= result["bytes"] <= MAX_OUTPUT_BYTES
            or type(result["objects"]) is not int or result["objects"] != len(content["instances"])
            or type(result["triangles"]) is not int or not 1 <= result["triangles"] <= MAX_OUTPUT_TRIANGLES
            or result["triangles"] != sum(value["source"]["triangles"] for value in content["instances"])
            or result["bytes"] != os.fstat(fds[0]).st_size):
            raise ValueError("export result")
        checksum(result["sha256"])
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise PlateError("plate_worker_response_invalid") from exc
    output.seek(0)
    return result
