import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

import plate_supervisor as supervisor
from plate_geometry import PlateError
from test_plate_geometry import binary, bed, item


pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Geometry worker requires the supported Linux API runtime")


def fixture_source(tmp_path):
    source = tmp_path / "PRIVATE_STL_NAME.stl"
    data = binary()
    source.write_bytes(data)
    return source, data, hashlib.sha256(data).hexdigest()


def test_real_descriptor_worker_preserves_bytes_and_needs_exact_identity(tmp_path):
    source, data, digest = fixture_source(tmp_path)
    before = source.stat()
    with source.open("rb") as stream:
        result = supervisor.analyze_descriptor(stream.fileno(), len(data), digest)
        assert result["bounds"] == {"min": [-5., -8., -2.], "max": [45., 12., 8.]}
        assert result["sha256"] == digest and result["units"] == "undeclared"
        with pytest.raises(PlateError, match="stl_source_changed"):
            supervisor.analyze_descriptor(stream.fileno(), len(data), "0"*64)
        assert not stream.closed
    assert source.read_bytes() == data and source.stat().st_mtime_ns == before.st_mtime_ns


def test_real_layout_worker_matches_pure_contract_and_rejects_extra_scaling():
    values = [item(str(i)) for i in range(5)]
    arranged = supervisor.compute_layout(bed(), values)
    assert arranged["complete"]
    placed = [{**value, "transform": row["transform"]} for value, row in zip(values, arranged["instances"])]
    assert supervisor.compute_layout(bed(), placed, validate=True)["valid"]
    placed[0]["transform"]["scale"] = .5
    with pytest.raises(PlateError, match="transform_invalid"):
        supervisor.compute_layout(bed(), placed, validate=True)


def test_worker_checks_descriptor_type_access_and_size_before_launch(tmp_path, monkeypatch):
    source, data, digest = fixture_source(tmp_path)
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *a, **k: pytest.fail("Invalid descriptor launched a worker"))
    with source.open("r+b") as stream:
        with pytest.raises(PlateError, match="descriptor_invalid"):
            supervisor.analyze_descriptor(stream.fileno(), len(data), digest)
    read, write = os.pipe()
    try:
        with pytest.raises(PlateError, match="descriptor_invalid"):
            supervisor.analyze_descriptor(read, len(data), digest)
    finally:
        os.close(read); os.close(write)
    with source.open("rb") as stream:
        with pytest.raises(PlateError, match="descriptor_invalid"):
            supervisor.analyze_descriptor(stream.fileno(), len(data)+1, digest)
    with pytest.raises(PlateError, match="descriptor_invalid"):
        supervisor.analyze_descriptor(0, len(data), digest)


def test_worker_has_real_process_limits_and_no_output_files(tmp_path):
    # Same production limit function, executed only inside this disposable child.
    program = """import sys,json,resource
sys.path.insert(0,sys.argv[1])
from plate_worker import apply_limits
apply_limits()
limits={name:resource.getrlimit(getattr(resource,name)) for name in ('RLIMIT_AS','RLIMIT_CPU','RLIMIT_CORE','RLIMIT_FSIZE','RLIMIT_NOFILE')}
try:
    data=bytearray(513*1024*1024)
    limited=False
except MemoryError:
    limited=True
print(json.dumps({'limits':limits,'memory_limited':limited}))
"""
    process = subprocess.run([sys.executable, "-I", "-B", "-c", program, str(supervisor._WORKER.parent)],
                             cwd=tmp_path, env={"LC_ALL": "C"}, capture_output=True, timeout=5, check=True)
    result = json.loads(process.stdout)
    assert result == {"limits": {"RLIMIT_AS": [512*1024*1024]*2, "RLIMIT_CPU": [15]*2,
                                "RLIMIT_CORE": [0, 0], "RLIMIT_FSIZE": [0, 0], "RLIMIT_NOFILE": [64, 64]}, "memory_limited": True}
    assert process.stderr == b"" and list(tmp_path.iterdir()) == []


def private_worker(tmp_path, monkeypatch, source):
    script = tmp_path / "owned-fixture-worker.py"
    script.write_text(source)
    monkeypatch.setattr(supervisor, "_WORKER", script)


def test_deadline_cancel_and_reaping_release_the_slot(tmp_path, monkeypatch):
    private_worker(tmp_path, monkeypatch, "import time\ntime.sleep(30)\n")
    monkeypatch.setattr(supervisor, "WALL_SECONDS", .1)
    processes = []
    real_popen = subprocess.Popen
    def record(*args, **kwargs):
        process = real_popen(*args, **kwargs)
        processes.append(process)
        return process
    monkeypatch.setattr(supervisor.subprocess, "Popen", record)
    started = time.monotonic()
    with pytest.raises(PlateError, match="plate_deadline"):
        supervisor.compute_layout(bed(), [item()])
    assert time.monotonic()-started < 3 and processes[0].poll() is not None
    monkeypatch.setattr(supervisor, "WALL_SECONDS", 20)
    cancelled = threading.Event()
    timer = threading.Timer(.1, cancelled.set); timer.start()
    try:
        with pytest.raises(PlateError, match="plate_cancelled"):
            supervisor.compute_layout(bed(), [item()], cancelled=cancelled)
    finally:
        timer.cancel(); timer.join()
    assert processes[-1].poll() is not None
    assert supervisor._SLOTS.acquire(False) and supervisor._SLOTS.acquire(False)
    assert not supervisor._SLOTS.acquire(False)
    supervisor._SLOTS.release(); supervisor._SLOTS.release()


def test_busy_and_pre_cancel_never_spawn(monkeypatch):
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *a, **k: pytest.fail("Denied job spawned"))
    assert supervisor._SLOTS.acquire(False) and supervisor._SLOTS.acquire(False)
    try:
        with pytest.raises(PlateError, match="workers_busy"):
            supervisor.compute_layout(bed(), [item()])
    finally:
        supervisor._SLOTS.release(); supervisor._SLOTS.release()
    cancel = threading.Event(); cancel.set()
    with pytest.raises(PlateError, match="cancelled"):
        supervisor.compute_layout(bed(), [item()], cancelled=cancel)


@pytest.mark.parametrize("program,code", [
    ("import os; os.write(1,b'x'*1000000)", "output_budget"),
    ("import os; os.write(2,b'PRIVATE_DIAGNOSTIC')", "worker_failed"),
    ("print('{\"schema_version\":1,\"schema_version\":1,\"ok\":true,\"result\":{}}')", "response_invalid"),
    ("print('{\"schema_version\":1,\"ok\":true,\"result\":{}}')", "response_invalid"),
    ("print('{\"schema_version\":1,\"ok\":true,\"result\":{}}{}')", "response_invalid"),
])
def test_bounded_private_output_and_redacted_protocol_errors(tmp_path, monkeypatch, program, code):
    private_worker(tmp_path, monkeypatch, program)
    with pytest.raises(PlateError, match=code) as error:
        supervisor.compute_layout(bed(), [item()])
    assert "PRIVATE" not in str(error.value) and str(tmp_path) not in str(error.value)


def test_worker_cannot_inherit_ambient_env_or_extra_descriptors(tmp_path, monkeypatch):
    source, data, digest = fixture_source(tmp_path)
    monkeypatch.setenv("PRIVATE_APPLICATION_SECRET", "must-not-cross")
    real_popen = subprocess.Popen
    options = []
    def inspect(*args, **kwargs):
        options.append(kwargs)
        assert args[0][1:3] == ["-I", "-B"]
        assert kwargs["env"] == {"LC_ALL": "C", "PYTHONHASHSEED": "0"}
        assert kwargs["close_fds"] and kwargs["start_new_session"]
        assert not kwargs.get("shell") and "preexec_fn" not in kwargs
        return real_popen(*args, **kwargs)
    monkeypatch.setattr(supervisor.subprocess, "Popen", inspect)
    with source.open("rb") as stream:
        supervisor.analyze_descriptor(stream.fileno(), len(data), digest)
        assert options[-1]["pass_fds"] == (stream.fileno(),)
    supervisor.compute_layout(bed(), [item()])
    assert options[-1]["pass_fds"] == ()


def test_parent_does_not_block_writing_large_request_to_hung_worker(tmp_path, monkeypatch):
    private_worker(tmp_path, monkeypatch, "import time\ntime.sleep(30)\n")
    monkeypatch.setattr(supervisor, "WALL_SECONDS", .1)
    started = time.monotonic()
    with pytest.raises(PlateError, match="deadline"):
        supervisor.compute_layout({"padding": "x"*200000}, [item()])
    assert time.monotonic()-started < 3
