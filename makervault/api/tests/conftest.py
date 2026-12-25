import os

import pytest


os.environ["MAKERSVAULT_ENV"] = "test"
os.environ["AUTH_USERNAME"] = "admin"
os.environ["AUTH_PASSWORD"] = "test-only-password"
os.environ["AUTH_SECRET"] = (
    "test-only-signing-secret-that-is-never-used-in-production"
)
os.environ["CORS_ORIGINS"] = "http://testserver"


@pytest.fixture
def open_descriptors():
    """Compare live handles by number and target, allowing unrelated handles to close."""
    def snapshot():
        handles = set()
        for fd in os.listdir("/proc/self/fd"):
            try:
                handles.add((fd, os.readlink(f"/proc/self/fd/{fd}")))
            except FileNotFoundError:
                # listdir's own directory handle is closed before readlink.
                continue
        return handles

    return snapshot
