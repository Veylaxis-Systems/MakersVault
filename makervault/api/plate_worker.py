"""Private one-shot Linux geometry worker. No HTTP endpoint or path input."""
import json
import os
from pathlib import Path
import sys


MAX_REQUEST_BYTES = 512 * 1024


def pairs(values):
    result = {}
    for key, value in values:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError("nonfinite constant")


def apply_limits():
    import resource
    for name, requested in ((resource.RLIMIT_AS, 512*1024*1024), (resource.RLIMIT_CPU, 15),
                            (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_NOFILE, 64)):
        _, hard = resource.getrlimit(name)
        limit = requested if hard == resource.RLIM_INFINITY else min(requested, hard)
        resource.setrlimit(name, (limit, limit))


def main():
    if not sys.platform.startswith("linux") or len(sys.argv) != 2:
        return 2
    geometry_error = None
    try:
        apply_limits()  # fail closed before parsing input or reading the source
        descriptor = int(sys.argv[1])
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from plate_geometry import PlateError, Budget, analyze_stl, arrange, validate_layout
        geometry_error = PlateError
        raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES+1)
        if len(raw) > MAX_REQUEST_BYTES:
            return 2
        request = json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_constant)
        if not isinstance(request, dict) or type(request.get("schema_version")) is not int or request["schema_version"] != 1:
            return 2
        operation = request.get("operation")
        if operation == "analyze" and set(request) == {"schema_version", "operation", "size", "sha256"} and descriptor > 2:
            import fcntl
            import stat
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode) or before.st_size != request["size"] or fcntl.fcntl(descriptor, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY:
                raise PlateError("stl_descriptor_invalid")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                result = analyze_stl(stream, request["size"], request["sha256"], budget=Budget())
            after = os.fstat(descriptor)
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise PlateError("stl_source_changed")
        elif operation in ("arrange", "validate") and descriptor == -1 and set(request) == {"schema_version", "operation", "preset", "instances", "spacing", "clearance"}:
            function = arrange if operation == "arrange" else validate_layout
            result = function(request["preset"], request["instances"], spacing=request["spacing"], clearance=request["clearance"], budget=Budget())
        else:
            return 2
        response = {"schema_version": 1, "ok": True, "result": result}
    except Exception as exc:
        # Known geometry codes only. No exception repr, source paths or raw input.
        code = str(exc) if geometry_error is not None and isinstance(exc, geometry_error) else "plate_worker_refused"
        response = {"schema_version": 1, "ok": False, "error": code}
    try:
        data = json.dumps(response, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(data) > 64*1024:
            return 2
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    except Exception:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
