"""Two in-flight planning operations, no waiting queue or persistent job authority."""
import asyncio
import threading
import time

from plate_geometry import PlateError


WALL_SECONDS = 20
_JOBS = threading.BoundedSemaphore(2)


def _consume(task):
    if not task.cancelled():
        task.exception()


async def execute(request, function, *args, dispose=None):
    if not _JOBS.acquire(blocking=False):
        raise PlateError("plate_jobs_busy")
    cancelled = threading.Event()
    deadline = time.monotonic()+WALL_SECONDS
    def work():
        try:
            return function(*args, cancelled=cancelled, deadline=deadline)
        finally:
            # Even after the HTTP request leaves, a filesystem-blocked thread
            # retains its capacity slot until it really returns.
            _JOBS.release()
    try:
        task = asyncio.create_task(asyncio.to_thread(work))
    except BaseException:
        _JOBS.release()
        raise
    task.add_done_callback(_consume)
    delivered = False
    try:
        while True:
            if await request.is_disconnected():
                raise PlateError("plate_cancelled")
            if time.monotonic() >= deadline:
                raise PlateError("plate_deadline")
            done, _ = await asyncio.wait((task,), timeout=.05)
            if done:
                result = task.result()
                delivered = True
                return result
    finally:
        cancelled.set()
        if not delivered and dispose is not None:
            def discard(completed):
                if not completed.cancelled() and completed.exception() is None:
                    dispose(completed.result())
            task.add_done_callback(discard)
