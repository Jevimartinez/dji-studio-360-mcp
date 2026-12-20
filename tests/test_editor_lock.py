import subprocess
import sys
import uuid

import pytest

from dji360 import editor_lock as lock


def test_second_client_fails_immediately_and_can_retry_after_release(monkeypatch):
    monkeypatch.setattr(lock, "NAME", "Local\\DJIStudio360MCP.Test." + uuid.uuid4().hex)
    code = """
import sys
from dji360 import editor_lock as lock
lock.NAME = sys.argv[1]
try:
    with lock.editor_access():
        print('acquired')
except RuntimeError as err:
    print(str(err))
"""

    def second():
        return subprocess.check_output([sys.executable, "-c", code, lock.NAME], timeout=10,
                                       text=True, creationflags=subprocess.CREATE_NO_WINDOW).strip()

    with lock.editor_access():
        assert second().startswith("Another MCP process")
        with lock.editor_access():
            pass
        assert second().startswith("Another MCP process")
    assert second() == "acquired"


def test_release_on_exception(monkeypatch):
    monkeypatch.setattr(lock, "NAME", "Local\\DJIStudio360MCP.Test." + uuid.uuid4().hex)
    with pytest.raises(ValueError):
        with lock.editor_access():
            raise ValueError("test")
    with lock.editor_access():
        pass


def test_interrupted_owner_released_without_action(monkeypatch):
    events = []

    class MockKernel:
        def CreateMutexW(self, *args):
            return 12

        def WaitForSingleObject(self, handle, milliseconds):
            assert milliseconds == 0
            return lock.WAIT_ABANDONED

        def ReleaseMutex(self, handle):
            events.append(("release", handle))

        def CloseHandle(self, handle):
            events.append(("close", handle))

    monkeypatch.setattr(lock, "kernel", MockKernel())
    with pytest.raises(RuntimeError, match="interrupted"):
        with lock.editor_access():
            pytest.fail("No gesture should run after an interrupted request")
    assert events == [("release", 12), ("close", 12)]
