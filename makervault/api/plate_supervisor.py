"""Bounded one-shot geometry subprocesses; no shell, path selection or API.

Two in-flight workers per API process; excess work is refused, never queued.
The caller owns authorized read-only file descriptors and cancellation events.
This resource/process boundary is not a filesystem or network sandbox.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import threading
import time

from plate_geometry import ALGORITHM, MAX_STL_BYTES, MAX_TRIANGLES, PlateError, TOLERANCE_MM, checked_bounds, envelope


MAX_REQUEST_BYTES = 512 * 1024
MAX_RESPONSE_BYTES = 64 * 1024
WALL_SECONDS = 20
_SLOTS = threading.BoundedSemaphore(2)
_WORKER = Path(__file__).with_name("plate_worker.py").resolve()


def _pairs(values):
    result = {}
    for key, value in values:
        if key in result:
            raise ValueError("duplicate worker field")
        result[key] = value
    return result


def _constant(_):
    raise ValueError("nonfinite worker value")


def _collect(process, request, cancelled, deadline):
    output, diagnostic = bytearray(), bytearray()
    sent = 0
    with selectors.DefaultSelector() as selector:
        for pipe, event in ((process.stdin, selectors.EVENT_WRITE), (process.stdout, selectors.EVENT_READ), (process.stderr, selectors.EVENT_READ)):
            os.set_blocking(pipe.fileno(), False)
            selector.register(pipe, event)
        while selector.get_map() or process.poll() is None:
            if cancelled is not None and cancelled.is_set():
                raise PlateError("plate_cancelled")
            if time.monotonic() >= deadline:
                raise PlateError("plate_deadline")
            for key, event in selector.select(.05):
                pipe = key.fileobj
                if event & selectors.EVENT_WRITE:
                    try:
                        sent += os.write(pipe.fileno(), request[sent:sent+4096])
                    except BrokenPipeError:
                        sent = len(request)
                    if sent == len(request):
                        selector.unregister(pipe)
                        pipe.close()
                    continue
                chunk = os.read(pipe.fileno(), 65536)
                if not chunk:
                    selector.unregister(pipe)
                    continue
                buffer, limit = (output, MAX_RESPONSE_BYTES) if pipe is process.stdout else (diagnostic, 4096)
                if len(buffer)+len(chunk) > limit:
                    raise PlateError("plate_worker_output_budget")
                buffer.extend(chunk)
        if process.wait() != 0 or diagnostic:
            raise PlateError("plate_worker_failed")
    if cancelled is not None and cancelled.is_set():
        raise PlateError("plate_cancelled")
    try:
        result = json.loads(output, object_pairs_hook=_pairs, parse_constant=_constant)
        if not isinstance(result, dict) or type(result.get("schema_version")) is not int or result["schema_version"] != 1 or type(result.get("ok")) is not bool:
            raise ValueError("worker schema")
        if result["ok"] and set(result) == {"schema_version", "ok", "result"}:
            return result["result"]
        if result["ok"] is False and set(result) == {"schema_version", "ok", "error"} and isinstance(result["error"], str) and re.fullmatch(r"[a-z_]{1,80}", result["error"]):
            raise PlateError(result["error"])
        raise ValueError("worker frame")
    except PlateError:
        raise
    except (ValueError, TypeError, RecursionError) as exc:
        raise PlateError("plate_worker_response_invalid") from exc


def _late_reap(process):
    # A kernel-blocked read can outlive SIGKILL. Keep its slot reserved until reaped.
    try:
        process.wait()
    finally:
        _SLOTS.release()


def _run(request, descriptor=-1, cancelled=None, deadline=None):
    return _invoke(request, _WORKER, (descriptor,) if descriptor > 2 else (),
                   (str(descriptor),), cancelled, deadline)


def _invoke(request, worker, descriptors, arguments, cancelled=None, deadline=None):
    """Shared process budget for fixed internal geometry/export worker entrypoints."""
    if not sys.platform.startswith("linux"):
        raise PlateError("plate_worker_platform_unsupported")
    if cancelled is not None and cancelled.is_set():
        raise PlateError("plate_cancelled")
    deadline = min(deadline, time.monotonic()+WALL_SECONDS) if deadline is not None else time.monotonic()+WALL_SECONDS
    if time.monotonic() >= deadline:
        raise PlateError("plate_deadline")
    try:
        data = json.dumps({"schema_version": 1, **request}, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (ValueError, TypeError, RecursionError) as exc:
        raise PlateError("plate_request_invalid") from exc
    if len(data) > MAX_REQUEST_BYTES:
        raise PlateError("plate_request_budget")
    if not _SLOTS.acquire(blocking=False):
        raise PlateError("plate_workers_busy")
    process, retained = None, False
    try:
        process = subprocess.Popen([sys.executable, "-I", "-B", str(worker), *arguments],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            close_fds=True, pass_fds=descriptors,
            start_new_session=True, cwd=str(worker.parent), env={"LC_ALL": "C", "PYTHONHASHSEED": "0"})
        return _collect(process, data, cancelled, deadline)
    except (OSError, subprocess.SubprocessError) as exc:
        raise PlateError("plate_worker_failed") from exc
    finally:
        if process is not None:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                retained = True
                threading.Thread(target=_late_reap, args=(process,), daemon=True).start()
            finally:
                for pipe in (process.stdin, process.stdout, process.stderr):
                    if pipe is not None:
                        pipe.close()
        if not retained:
            _SLOTS.release()


def analyze_descriptor(descriptor, size, sha256, *, cancelled=None, deadline=None):
    if not sys.platform.startswith("linux"):
        raise PlateError("plate_worker_platform_unsupported")
    import fcntl
    if type(descriptor) is not int or descriptor <= 2 or type(size) is not int or not 1 <= size <= MAX_STL_BYTES or not isinstance(sha256, str) or re.fullmatch(r"[a-f0-9]{64}", sha256) is None:
        raise PlateError("stl_descriptor_invalid")
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode) or status.st_size != size or fcntl.fcntl(descriptor, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY:
            raise PlateError("stl_descriptor_invalid")
    except OSError as exc:
        raise PlateError("stl_descriptor_invalid") from exc
    result = _run({"operation": "analyze", "size": size, "sha256": sha256}, descriptor, cancelled, deadline)
    try:
        if not isinstance(result, dict) or set(result) != {"schema_version", "format", "sha256", "bytes", "triangles", "bounds", "units", "attributes_ignored"} or type(result["schema_version"]) is not int or result["schema_version"] != 1 or result["format"] not in ("ascii", "binary") or result["sha256"] != sha256 or type(result["bytes"]) is not int or result["bytes"] != size or type(result["triangles"]) is not int or not 1 <= result["triangles"] <= MAX_TRIANGLES or result["units"] != "undeclared" or type(result["attributes_ignored"]) is not bool:
            raise ValueError("geometry result")
        checked_bounds(result["bounds"])
    except (ValueError, TypeError, KeyError) as exc:
        raise PlateError("plate_worker_response_invalid") from exc
    return result


def compute_layout(preset, items, *, spacing=2, clearance=1, validate=False, cancelled=None, deadline=None):
    result = _run({"operation": "validate" if validate else "arrange", "preset": preset, "instances": items, "spacing": spacing, "clearance": clearance}, cancelled=cancelled, deadline=deadline)
    try:
        state_key = "valid" if validate else "complete"
        if not isinstance(result, dict) or set(result) != {"algorithm", "tolerance_mm", state_key, "instances"} or result["algorithm"] != ALGORITHM or result["tolerance_mm"] != TOLERANCE_MM or type(result[state_key]) is not bool or not isinstance(result["instances"], list) or len(result["instances"]) != len(items):
            raise ValueError("layout result")
        for item, record in zip(items, result["instances"]):
            keys = {"id", "reasons"} if validate else {"id", "reasons", "transform"}
            if not isinstance(record, dict) or set(record) != keys or record["id"] != item["id"] or not isinstance(record["reasons"], list) or len(record["reasons"]) > 16 or any(not isinstance(code, str) or re.fullmatch(r"[a-z_]{1,80}", code) is None for code in record["reasons"]):
                raise ValueError("instance result")
            if not validate and record["transform"] is not None:
                envelope(item["bounds"], item["units"], record["transform"])
        if result[state_key] != all(not r["reasons"] for r in result["instances"]):
            raise ValueError("layout state")
    except (ValueError, TypeError, KeyError) as exc:
        raise PlateError("plate_worker_response_invalid") from exc
    return result
