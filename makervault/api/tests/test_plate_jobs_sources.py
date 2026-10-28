import asyncio
import hashlib
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest

import plate_jobs as jobs
import plate_sources as sources
import plate_supervisor as supervisor
from plate_geometry import PlateError
from test_plate_geometry import binary


def test_read_handle_survives_path_replacement_without_opening_replacement(tmp_path, monkeypatch):
    path = tmp_path / "original.stl"; path.write_bytes(binary())
    replacement = tmp_path / "replacement.stl"; replacement.write_bytes(b"different")
    native_open = os.open
    def swapped(name, flags, *args, **kwargs):
        if str(name).startswith("/proc/self/fd/"):
            path.rename(tmp_path / "held-original.stl")
            replacement.rename(path)
        return native_open(name, flags, *args, **kwargs)
    monkeypatch.setattr(sources.os, "open", swapped)
    descriptor = sources.open_regular(path)
    try:
        assert os.read(descriptor, 4096) == binary()
        assert not os.get_inheritable(descriptor)
    finally:
        os.close(descriptor)
    assert path.read_bytes() == b"different"


@pytest.mark.parametrize("kind", ["symlink", "ancestor_symlink", "fifo", "directory", "empty", "denied"])
def test_special_or_symlink_sources_never_get_opened_for_data(tmp_path, monkeypatch, kind):
    path = tmp_path / "source.stl"
    original = tmp_path / "actual.stl"; original.write_bytes(binary())
    if kind == "symlink": path.symlink_to(original)
    elif kind == "ancestor_symlink":
        directory = tmp_path / "actual"; directory.mkdir(); (directory / "source.stl").write_bytes(binary())
        (tmp_path / "alias").symlink_to(directory, target_is_directory=True)
        path = tmp_path / "alias/source.stl"
    elif kind == "fifo": os.mkfifo(path)
    elif kind == "directory": path.mkdir()
    elif kind == "empty": path.touch()
    else: path.write_bytes(binary()); path.chmod(0)
    opens = []
    native_open = os.open
    def observed(name, flags, *args, **kwargs):
        if str(name).startswith("/proc/self/fd/"):
            opens.append(name)
        return native_open(name, flags, *args, **kwargs)
    monkeypatch.setattr(sources.os, "open", observed)
    try:
        with pytest.raises(PlateError, match="source_unavailable"):
            sources.open_regular(path)
        if kind != "denied":
            assert opens == []
    finally:
        if kind == "denied": path.chmod(0o600)


def test_real_authorized_analysis_hashes_original_and_closes_all_owned_descriptors(tmp_path, monkeypatch):
    import revision_workflow
    path = tmp_path / "source.stl"; path.write_bytes(binary())
    revision = SimpleNamespace(id="revision", asset_id="asset", filename=path.name, size=path.stat().st_size,
                               sha256=hashlib.sha256(binary()).hexdigest())
    monkeypatch.setattr(revision_workflow, "resolve_revision_content_path", lambda _: path)
    before = set(os.listdir("/proc/self/fd"))
    result = sources.analyze_revisions([revision], cancelled=threading.Event(), deadline=time.monotonic()+5)
    assert result[0]["sha256"] == revision.sha256 and result[0]["triangles"] == 2
    assert set(os.listdir("/proc/self/fd")) == before
    assert path.read_bytes() == binary()


def test_aggregate_deadline_is_not_reset_for_another_worker(tmp_path, monkeypatch):
    path = tmp_path / "source.stl"; path.write_bytes(binary())
    descriptor = sources.open_regular(path)
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *a, **k: pytest.fail("expired operation spawned a child"))
    try:
        with pytest.raises(PlateError, match="deadline"):
            supervisor.analyze_descriptor(descriptor, len(binary()), hashlib.sha256(binary()).hexdigest(), deadline=time.monotonic()-1)
    finally:
        os.close(descriptor)


def test_source_count_and_aggregate_byte_limits_apply_before_resolution(monkeypatch):
    import revision_workflow
    monkeypatch.setattr(revision_workflow, "resolve_revision_content_path", lambda _: pytest.fail("must reject before filesystem work"))
    revision = SimpleNamespace(id="a", size=100*1024*1024)
    with pytest.raises(PlateError, match="count_budget"):
        sources.analyze_revisions([revision]*33, cancelled=None, deadline=time.monotonic()+1)
    with pytest.raises(PlateError, match="bytes_budget"):
        sources.analyze_revisions([SimpleNamespace(id=str(i), size=100*1024*1024) for i in range(3)], cancelled=None, deadline=time.monotonic()+1)


class Request:
    async def is_disconnected(self):
        return False


def test_bounded_job_returns_value_and_releases_slot_on_failure(monkeypatch):
    monkeypatch.setattr(jobs, "_JOBS", threading.BoundedSemaphore(1))
    def work(value, *, cancelled, deadline):
        assert not cancelled.is_set() and deadline > time.monotonic()
        if value == "fail": raise ValueError("fixture")
        return value
    async def run():
        with pytest.raises(ValueError): await jobs.execute(Request(), work, "fail")
        assert await jobs.execute(Request(), work, "ok") == "ok"
    asyncio.run(run())


def test_timed_out_blocked_work_keeps_capacity_until_thread_really_returns(monkeypatch):
    monkeypatch.setattr(jobs, "_JOBS", threading.BoundedSemaphore(1))
    monkeypatch.setattr(jobs, "WALL_SECONDS", .03)
    release, finished = threading.Event(), threading.Event()
    def blocked(*, cancelled, deadline):
        try:
            assert release.wait(2)
            assert cancelled.is_set()
        finally:
            finished.set()
    async def run():
        try:
            with pytest.raises(PlateError, match="deadline"):
                await jobs.execute(Request(), blocked)
            with pytest.raises(PlateError, match="jobs_busy"):
                await jobs.execute(Request(), blocked)
        finally:
            release.set()
            assert await asyncio.to_thread(finished.wait, 2)
        assert await jobs.execute(Request(), lambda **_: "recovered") == "recovered"
    asyncio.run(run())


def test_disconnect_and_task_cancellation_signal_work_without_releasing_capacity_early(monkeypatch):
    monkeypatch.setattr(jobs, "_JOBS", threading.BoundedSemaphore(1))
    started, finished = threading.Event(), threading.Event()
    def work(*, cancelled, deadline):
        started.set()
        assert cancelled.wait(2)
        finished.set()
    class Disconnected:
        async def is_disconnected(self): return started.is_set()
    async def run():
        with pytest.raises(PlateError, match="cancelled"):
            await jobs.execute(Disconnected(), work)
        assert await asyncio.to_thread(finished.wait, 2)
        started.clear(); finished.clear()
        task = asyncio.create_task(jobs.execute(Request(), work))
        assert await asyncio.to_thread(started.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert await asyncio.to_thread(finished.wait, 2)
    asyncio.run(run())
