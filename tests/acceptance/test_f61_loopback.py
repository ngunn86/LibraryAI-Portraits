"""F-61 acceptance: F-01's loopback test can't hang the suite when loopback is down.

Check covered: "with loopback unavailable, F-01's loopback test fails within its time limit
instead of hanging".

How it is tested, without taking loopback down: F-01's test
`tests/test_setup.py::test_f01_loopback_marked_test_reaches_127_0_0_1` is loaded from its file
and called directly from this test, which is NOT marked `loopback`. Under `tests/conftest.py`
every connection to 127.0.0.1 is then refused at once, exactly as if loopback were down, while
binding and listening still work. So its stand-in server starts and nobody ever connects to it.

Shapes this file fixes:

- `test_f01_loopback_marked_test_reaches_127_0_0_1` keeps its name in `tests/test_setup.py`,
  stays marked `loopback`, and takes no arguments (no fixtures), so it can be called directly.
- Called with loopback refused, it must **fail**: raise an `OSError` (F-01's `NetworkRefused`
  is one, as is `TimeoutError`) or call `pytest.fail`; it must not pass or skip. It returns or
  raises within `CALL_LIMIT` (30 s).
- **No thread left to hang the suite:** every thread it started is either a daemon thread, or
  ends within `THREAD_LIMIT` (10 s) of the call's return (for example because its server
  socket has a timeout, or is shut down). A non-daemon thread still blocked in `accept()` keeps
  the Python process from exiting: that is the hang this card removes. Either fix (a daemon
  thread, a timeout on the socket, or both, as the card says) passes.

This test cleans up after itself whatever the outcome: the sockets the call made are recorded
(a subclass of `socket.socket`, put in place with `monkeypatch` only for the call), and any
listening socket left is shut down afterwards, so a thread still in `accept()` wakes and ends.
"""

from __future__ import annotations

import importlib.util
import os
import socket
import threading
import time
import uuid
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parents[1] / "test_setup.py"
F01_TEST = "test_f01_loopback_marked_test_reaches_127_0_0_1"
CALL_LIMIT = 30.0
THREAD_LIMIT = 10.0


def _load_setup_module():
    name = f"f61_test_setup_{uuid.uuid4().hex[:8]}"
    spec = importlib.util.spec_from_file_location(name, SETUP)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_f61_f01s_loopback_test_is_still_marked_loopback_and_takes_no_arguments():
    import inspect

    fn = getattr(_load_setup_module(), F01_TEST)
    marks = [m.name for m in getattr(fn, "pytestmark", [])]
    assert "loopback" in marks
    assert list(inspect.signature(fn).parameters) == []


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_f61_with_loopback_unavailable_f01s_loopback_test_fails_in_time_instead_of_hanging(
    monkeypatch,
):
    fn = getattr(_load_setup_module(), F01_TEST)
    real_socket = socket.socket
    made: list[socket.socket] = []
    kept_fds: list[int] = []

    class RecordingSocket(real_socket):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self)

        def close(self):
            # Keep a duplicate of the descriptor, so the cleanup can still wake an accept().
            if self.fileno() != -1:
                kept_fds.append(os.dup(self.fileno()))
            super().close()

    before = set(threading.enumerate())
    outcome = None
    started = time.monotonic()
    monkeypatch.setattr(socket, "socket", RecordingSocket)
    try:
        try:
            fn()
            outcome = "passed"
        except (OSError, pytest.fail.Exception) as error:
            outcome = f"failed: {type(error).__name__}"
        except pytest.skip.Exception:
            outcome = "skipped"
    finally:
        monkeypatch.setattr(socket, "socket", real_socket)
    elapsed = time.monotonic() - started

    started_threads = [t for t in threading.enumerate() if t not in before]
    left_hanging = []
    for t in started_threads:
        if not t.daemon:
            t.join(THREAD_LIMIT)
            if t.is_alive():
                left_hanging.append(t.name)

    # Clean up whatever the outcome: wake any accept() still waiting, then close everything.
    for s in made:
        if s.fileno() != -1:
            kept_fds.append(os.dup(s.fileno()))
            real_socket.close(s)
    for fd in kept_fds:
        dup = real_socket(fileno=fd)
        try:
            dup.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        dup.close()
    for t in started_threads:
        t.join(5)

    assert outcome is not None and outcome.startswith("failed"), (
        f"with loopback refused, F-01's loopback test should fail, but it {outcome}"
    )
    assert elapsed < CALL_LIMIT, f"F-01's loopback test took {elapsed:.1f} s to fail"
    assert left_hanging == [], (
        f"F-01's loopback test left non-daemon thread(s) {left_hanging} blocked after it "
        "failed: they would keep the test run from ever finishing"
    )
