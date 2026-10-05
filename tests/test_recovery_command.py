"""Portable lifecycle checks and real POSIX command I/O regression tests."""

from __future__ import annotations

import io
import os
import selectors
import signal
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from core.recovery_drill import ownership
from core.recovery_drill.contracts import MAX_DUMP, DrillError, Failure
from core.recovery_drill.ownership import bounded_command


@pytest.fixture
def command_doubles(monkeypatch):
    """Exercise resource ownership on Windows without pretending its pipes are POSIX."""
    original_popen = subprocess.Popen
    process = Mock(pid=12345, stdout=io.BytesIO(), stderr=io.BytesIO())
    process.wait.return_value = 0
    process.poll.return_value = 0
    launch = Mock(return_value=process)
    selector = MagicMock()
    selector.__enter__.return_value = selector
    selector.get_map.return_value = {}
    kill_group = Mock()
    monkeypatch.setattr(ownership.subprocess, "Popen", launch)
    monkeypatch.setattr(ownership.selectors, "DefaultSelector", lambda: selector)
    monkeypatch.setattr(ownership.os, "killpg", kill_group, raising=False)
    monkeypatch.setattr(ownership.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(
        threading.Thread, "start", Mock(side_effect=AssertionError("No I/O thread"))
    )
    return SimpleNamespace(
        process=process,
        launch=launch,
        selector=selector,
        kill_group=kill_group,
        original_popen=original_popen,
    )


@pytest.mark.parametrize("size", [None, 0, MAX_DUMP])
def test_input_ready_before_spawn_and_closed_after_exit(command_doubles, tmp_path, size):
    payload = None if size is None else bytes(range(256)) * (size // 256)
    argv = ["literal executable", "argument with ; $() and spaces"]
    env = {"COMMAND_TEST": "literal value"}
    sources = []

    def launch(actual_argv, **kwargs):
        assert actual_argv is argv
        assert kwargs == {
            "stdin": kwargs["stdin"],
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "start_new_session": True,
            "env": env,
            "cwd": tmp_path,
        }
        source = kwargs["stdin"]
        if payload is None:
            assert source == subprocess.DEVNULL
        else:
            sources.append(source)
            assert source.seekable() and source.tell() == 0
            assert source.read() == payload
            info = os.fstat(source.fileno())
            assert stat.S_ISREG(info.st_mode)
            if os.name == "posix":
                assert stat.S_IMODE(info.st_mode) == 0o600
                assert info.st_nlink == 0
        return command_doubles.process

    command_doubles.launch.side_effect = launch
    assert bounded_command(argv, payload=payload, cwd=tmp_path, env=env) == b""
    assert all(source.closed for source in sources)
    assert command_doubles.process.stdout.closed and command_doubles.process.stderr.closed
    command_doubles.kill_group.assert_called_once_with(command_doubles.process.pid, signal.SIGKILL)


@pytest.mark.parametrize("mode", ["eof", "echo", "slow", "early"])
def test_real_child_inherits_prepared_stdin(command_doubles, mode):
    """Real stdin inheritance is portable; only output readiness is doubled here."""
    payload = None if mode == "eof" else bytes(range(256)) * 1024
    script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    if mode == "early":
        script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read(1)); sys.stdin.close()"
    elif mode == "slow":
        script = """
import sys, time
while chunk := sys.stdin.buffer.read(1024):
    sys.stdout.buffer.write(chunk)
    time.sleep(0.005)
"""

    def launch(argv, **kwargs):
        # A regular output file lets Windows test the production stdin handle
        # without introducing reader threads or a new production pipe transport.
        with ownership.tempfile.TemporaryFile(mode="w+b") as output:
            kwargs.update(stdout=output, stderr=subprocess.DEVNULL)
            child = command_doubles.original_popen(argv, **kwargs)
            try:
                assert child.wait(timeout=15) == 0
                output.seek(0)
                assert output.read() == (
                    (payload or b"")[:1] if mode == "early" else payload or b""
                )
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
        return command_doubles.process

    command_doubles.launch.side_effect = launch
    for _ in range(10 if mode == "early" else 1):
        assert bounded_command([sys.executable, "-c", script], payload=payload) == b""
        source = command_doubles.launch.call_args.kwargs["stdin"]
        assert source == subprocess.DEVNULL or source.closed


@pytest.mark.parametrize("failure", ["create", "write", "short_write", "seek"])
def test_input_preparation_failure_is_closed_and_redacted(command_doubles, monkeypatch, failure):
    source = MagicMock()
    source.__enter__.return_value = source
    source.write.return_value = 7
    create = Mock(return_value=source)
    if failure == "create":
        create.side_effect = OSError("PRIVATE_INPUT_DETAIL")
    elif failure == "short_write":
        source.write.return_value = 6
    else:
        getattr(source, failure).side_effect = OSError("PRIVATE_INPUT_DETAIL")
    monkeypatch.setattr(ownership.tempfile, "TemporaryFile", create)
    with pytest.raises(DrillError) as caught:
        bounded_command(["unused"], payload=b"payload")
    assert caught.value.code is Failure.COMMAND
    assert str(caught.value) == Failure.COMMAND.value
    command_doubles.launch.assert_not_called()
    if failure != "create":
        source.__exit__.assert_called_once()


@pytest.mark.parametrize("failure", ["spawn", "selector", "wait", "exit"])
def test_failure_paths_close_input_and_child_streams(command_doubles, failure):
    sources = []

    def launch(*args, **kwargs):
        sources.append(kwargs["stdin"])
        if failure == "spawn":
            raise OSError("spawn failed")
        return command_doubles.process

    command_doubles.launch.side_effect = launch
    if failure == "selector":
        command_doubles.selector.register.side_effect = OSError("selector failed")
    elif failure == "wait":
        command_doubles.process.wait.side_effect = [subprocess.TimeoutExpired("child", 1), -9]
    elif failure == "exit":
        command_doubles.process.wait.return_value = 9
    with pytest.raises((OSError, DrillError)) as caught:
        bounded_command(["unused"], payload=b"private payload")
    assert all(source.closed for source in sources)
    if failure != "spawn":
        assert command_doubles.process.stdout.closed and command_doubles.process.stderr.closed
        command_doubles.kill_group.assert_called_once()
        command_doubles.selector.__exit__.assert_called_once()
    if failure in {"wait", "exit"}:
        assert caught.value.code is (Failure.TIMEOUT if failure == "wait" else Failure.COMMAND)
        assert "private" not in str(caught.value)


def test_opt_in_failure_observer_distinguishes_spawn_and_exit(command_doubles):
    seen = []
    secret = "PRIVATE_COMMAND_DIAGNOSTIC"
    command_doubles.launch.side_effect = OSError(secret)
    with pytest.raises(OSError):
        bounded_command(["unused"], failure_observer=lambda *value: seen.append(value))
    assert seen == [("SPAWN", None, b"")]

    command_doubles.launch.side_effect = None
    command_doubles.process.wait.return_value = 23
    with pytest.raises(DrillError, match=Failure.COMMAND.value):
        bounded_command(["unused"], failure_observer=lambda *value: seen.append(value))
    assert seen[-1] == ("EXIT", 23, b"")
    assert secret not in repr(seen)


def test_default_command_failure_does_not_invoke_probe_observer(command_doubles):
    command_doubles.process.wait.return_value = 23
    with pytest.raises(DrillError, match=Failure.COMMAND.value):
        bounded_command(["unused"])
    assert command_doubles.launch.call_count == 1


@pytest.mark.parametrize("stream,limit", [("stdout", 32), ("stderr", 65536)])
def test_cumulative_output_limit_closes_resources(command_doubles, monkeypatch, stream, limit):
    key = selectors.SelectorKey(getattr(command_doubles.process, stream), 100, 1, stream)
    command_doubles.selector.get_map.return_value = {100: key}
    command_doubles.selector.select.return_value = [(key, selectors.EVENT_READ)]
    monkeypatch.setattr(ownership.os, "read", Mock(side_effect=[b"x" * limit, b"x"]))
    with pytest.raises(DrillError) as caught:
        bounded_command(["unused"], payload=b"private", maximum=32)
    assert caught.value.code is Failure.LIMIT
    assert command_doubles.launch.call_args.kwargs["stdin"].closed
    assert command_doubles.process.stdout.closed and command_doubles.process.stderr.closed
    command_doubles.kill_group.assert_called_once()


# This is the existing command transport's platform boundary, also used by
# test_recovery_drill.py. Every real-process regression below runs in Linux CI.
@pytest.mark.skipif(os.name != "posix", reason="Linux subprocess bounds authoritative")
class TestPosixCommandIO:
    @pytest.fixture(autouse=True)
    def resources(self, monkeypatch):
        processes, sources = [], []
        original_popen = subprocess.Popen
        original_temporary_file = ownership.tempfile.TemporaryFile
        threads = set(threading.enumerate())
        fd_root = Path("/proc/self/fd")
        fd_count = len(list(fd_root.iterdir())) if fd_root.exists() else None

        def launch(*args, **kwargs):
            process = original_popen(*args, **kwargs)
            processes.append(process)
            return process

        def temporary_file(*args, **kwargs):
            source = original_temporary_file(*args, **kwargs)
            sources.append(source)
            return source

        monkeypatch.setattr(ownership.subprocess, "Popen", launch)
        monkeypatch.setattr(ownership.tempfile, "TemporaryFile", temporary_file)
        try:
            yield processes
            assert set(threading.enumerate()) == threads
            assert all(source.closed for source in sources)
            for process in processes:
                assert process.returncode is not None
                assert process.stdout.closed and process.stderr.closed
                with pytest.raises(ChildProcessError):
                    os.waitpid(process.pid, os.WNOHANG)
            if fd_count is not None:
                assert len(list(fd_root.iterdir())) == fd_count
        finally:
            for process in processes:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=5)
                process.stdout.close()
                process.stderr.close()
            for source in sources:
                source.close()

    @pytest.mark.parametrize("size", [0, 65537, MAX_DUMP])
    def test_payload_exact_round_trip(self, size):
        payload = (bytes(range(256)) * (size // 256 + 1))[:size]
        script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
        assert (
            bounded_command([sys.executable, "-c", script], payload=payload, maximum=size)
            == payload
        )

    def test_none_is_eof_and_argv_env_cwd_are_preserved(self, tmp_path):
        argument = "literal ; $(not-a-command) with spaces"
        script = (
            "import os,sys; assert sys.stdin.buffer.read() == b''; "
            "sys.stdout.buffer.write(os.fsencode(os.getcwd()) + b'|' + "
            "os.environ['COMMAND_TEST'].encode() + b'|' + sys.argv[1].encode())"
        )
        env = {**os.environ, "COMMAND_TEST": "exact-value"}
        actual = bounded_command([sys.executable, "-c", script, argument], cwd=tmp_path, env=env)
        assert actual == os.fsencode(tmp_path) + b"|exact-value|" + argument.encode()

    def test_slow_reader_with_simultaneous_output(self):
        payload = bytes(range(256)) * 1024
        script = """
import sys, time
while chunk := sys.stdin.buffer.read(1024):
    sys.stdout.buffer.write(chunk)
    sys.stdout.buffer.flush()
    sys.stderr.buffer.write(b'.')
    sys.stderr.buffer.flush()
    time.sleep(0.005)
"""
        actual = bounded_command(
            [sys.executable, "-c", script], payload=payload, maximum=len(payload), timeout=15
        )
        assert actual == payload

    @pytest.mark.parametrize("read_size", [0, 1, 8192])
    def test_repeated_early_stdin_close(self, read_size):
        # Larger than pipe capacity: the old background writer hits BrokenPipe
        # even though a TOC-like reader deliberately returns success.
        payload = bytes(range(256)) * 16384
        script = (
            f"import sys; sys.stdin.buffer.read({read_size}); "
            "sys.stdin.close(); sys.stdout.buffer.write(b'toc-ok')"
        )
        for _ in range(10):
            assert bounded_command([sys.executable, "-c", script], payload=payload) == b"toc-ok"

    @pytest.mark.parametrize("stream", ["stdout", "stderr"])
    @pytest.mark.parametrize("overflow", [False, True])
    def test_output_bounds(self, stream, overflow):
        size = 65536 + int(overflow)
        script = (
            f"import sys,time; sys.{stream}.buffer.write(b'x'*{size}); "
            f"sys.{stream}.buffer.flush(); " + ("time.sleep(60)" if overflow else "")
        )
        if overflow:
            with pytest.raises(DrillError) as caught:
                bounded_command([sys.executable, "-c", script], payload=b"input", maximum=65536)
            assert caught.value.code is Failure.LIMIT
        else:
            actual = bounded_command([sys.executable, "-c", script], maximum=65536)
            assert actual == (b"x" * size if stream == "stdout" else b"")

    def test_nonzero_exit_redacts_stderr(self):
        script = "import sys; sys.stderr.write('PRIVATE_CHILD_STDERR'); raise SystemExit(9)"
        with pytest.raises(DrillError) as caught:
            bounded_command([sys.executable, "-c", script], payload=b"unread input")
        assert caught.value.code is Failure.COMMAND
        assert str(caught.value) == Failure.COMMAND.value

    @pytest.mark.parametrize("close_output", [False, True])
    def test_timeout_reaps_child(self, resources, close_output):
        script = (
            "import os,time; "
            + ("os.close(1); os.close(2); " if close_output else "")
            + "time.sleep(60)"
        )
        with pytest.raises(DrillError) as caught:
            bounded_command([sys.executable, "-c", script], payload=b"unread", timeout=0.2)
        assert caught.value.code is Failure.TIMEOUT
        assert resources[-1].returncode == -signal.SIGKILL

    @pytest.mark.parametrize("leader_exits", [False, True])
    def test_timeout_kills_descendant_group(self, tmp_path, leader_exits):
        # On Linux, adopt/reap the killed grandchild instead of relying on PID 1.
        import ctypes

        libc = ctypes.CDLL(None)
        previous = ctypes.c_int()
        if sys.platform == "linux":
            assert libc.prctl(37, ctypes.byref(previous), 0, 0, 0) == 0  # GET_CHILD_SUBREAPER
            assert libc.prctl(36, 1, 0, 0, 0) == 0  # SET_CHILD_SUBREAPER
        pid_file = tmp_path / "descendant.pid"
        script = """
import os, sys, time
pid = os.fork()
if pid == 0:
    time.sleep(60)
    os._exit(0)
with open(sys.argv[1], 'w') as stream:
    stream.write(str(pid))
if sys.argv[2] == 'exit':
    os._exit(0)
time.sleep(60)
"""
        descendant = None
        descendant_reaped = False
        try:
            with pytest.raises(DrillError) as caught:
                bounded_command(
                    [
                        sys.executable,
                        "-c",
                        script,
                        str(pid_file),
                        "exit" if leader_exits else "wait",
                    ],
                    timeout=2,
                )
            assert caught.value.code is Failure.TIMEOUT
            descendant = int(pid_file.read_text())
            if sys.platform == "linux":
                deadline = time.monotonic() + 5
                while True:
                    reaped, status = os.waitpid(descendant, os.WNOHANG)
                    if reaped:
                        descendant_reaped = True
                        descendant = None
                        break
                    assert time.monotonic() < deadline, "Descendant survived command cleanup"
                    time.sleep(0.01)
                assert os.waitstatus_to_exitcode(status) == -signal.SIGKILL
        finally:
            if descendant is None and not descendant_reaped and pid_file.exists():
                descendant = int(pid_file.read_text())
            if descendant is not None:
                try:
                    os.kill(descendant, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                if sys.platform == "linux":
                    try:
                        os.waitpid(descendant, 0)
                    except ChildProcessError:
                        pass
            if sys.platform == "linux":
                assert libc.prctl(36, previous.value, 0, 0, 0) == 0
