"""Private export worker: held readonly STLs and one anonymous writable output."""
import json
import os
from pathlib import Path
import sys


def main():
    if not sys.platform.startswith("linux") or not 3 <= len(sys.argv) <= 34:
        return 2
    geometry_error = None
    try:
        import resource
        for name, requested in ((resource.RLIMIT_AS, 512*1024*1024), (resource.RLIMIT_CPU, 15),
                                (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 256*1024*1024), (resource.RLIMIT_NOFILE, 64)):
            _, hard = resource.getrlimit(name)
            limit = requested if hard == resource.RLIM_INFINITY else min(requested, hard)
            resource.setrlimit(name, (limit, limit))
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from contextlib import ExitStack
        import fcntl
        import stat
        from plate_geometry import Budget, PlateError
        from plate_contract import recipe_content
        from plate_export import write_3mf
        from plate_worker import pairs, invalid_constant, MAX_REQUEST_BYTES
        geometry_error = PlateError
        raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES+1)
        if len(raw) > MAX_REQUEST_BYTES:
            return 2
        request = json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_constant)
        if (not isinstance(request, dict) or set(request) != {"schema_version", "content", "recipe_sha256"}
            or type(request["schema_version"]) is not int or request["schema_version"] != 1):
            return 2
        # Check metadata structure before using declared sources/descriptors.
        content = recipe_content(request["content"], check_layout=False)
        sources = {value["source"]["revision_id"]: value["source"] for value in content["instances"]}
        descriptors = tuple(int(value) for value in sys.argv[1:])
        if len(descriptors) != 1+len(sources) or len(set(descriptors)) != len(descriptors) or min(descriptors) <= 2:
            raise PlateError("plate_export_descriptor_invalid")
        output_fd, *source_fds = descriptors
        output_stat = os.fstat(output_fd)
        if (not stat.S_ISREG(output_stat.st_mode) or output_stat.st_size != 0 or output_stat.st_nlink != 0
            or fcntl.fcntl(output_fd, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDWR):
            raise PlateError("plate_export_descriptor_invalid")
        with ExitStack() as stack:
            streams, before = {}, []
            for (revision_id, source), descriptor in zip(sources.items(), source_fds):
                status = os.fstat(descriptor)
                if (not stat.S_ISREG(status.st_mode) or status.st_size != source["bytes"]
                    or fcntl.fcntl(descriptor, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY):
                    raise PlateError("stl_descriptor_invalid")
                before.append(status)
                streams[revision_id] = stack.enter_context(os.fdopen(descriptor, "rb", closefd=False))
            output = stack.enter_context(os.fdopen(output_fd, "r+b", closefd=False))
            result = write_3mf(output, content, request["recipe_sha256"], streams, budget=Budget())
            for descriptor, initial in zip(source_fds, before):
                after = os.fstat(descriptor)
                if any(getattr(initial, key) != getattr(after, key) for key in ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")):
                    raise PlateError("stl_source_changed")
        response = {"schema_version": 1, "ok": True, "result": result}
    except Exception as exc:
        code = str(exc) if geometry_error is not None and isinstance(exc, geometry_error) else "plate_worker_refused"
        response = {"schema_version": 1, "ok": False, "error": code}
    try:
        data = json.dumps(response, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(data) > 64*1024:
            return 2
        sys.stdout.buffer.write(data); sys.stdout.buffer.flush()
    except Exception:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
