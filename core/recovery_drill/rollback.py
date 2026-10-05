"""Logical executable selection only; no service activation or DB downgrade."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from core.recovery_drill.contracts import (
    DrillError,
    Failure,
    ReleaseIdentity,
    SafetyResult,
    require,
)
from core.recovery_drill.ownership import bounded_command
from core.recovery_drill.quarantine import QuarantineGate
from core.release.install import safe_environment


@dataclass(frozen=True)
class Installation:
    path: Path
    identity: ReleaseIdentity


class LogicalSelection:
    def __init__(self, n: Installation) -> None:
        self.active = n

    def activate(self, release: Installation, *, smoke_ok: bool) -> None:
        require(smoke_ok, Failure.PRE_ACTIVATION)
        self.active = release


def worker_environment(gate: QuarantineGate, release: Installation, scope: UUID) -> dict[str, str]:
    gate.before_spawn(scope, release.identity.source_git_sha)
    env = safe_environment()
    env.update(
        PATH=str(release.path / "venv/bin"),
        APP_ENV="DEVELOPMENT",
        TRADING_ENABLED="false",
        LIVE_TRADING_ENABLED="false",
        DATABASE_URL=gate.target.url.render_as_string(hide_password=False),
        WORKER_DATABASE_NAME=gate.target.name,
        WORKER_RUNTIME_SCOPE=str(scope),
        WORKER_HOST_REFERENCE=str(uuid4()),
        HEARTBEAT_INTERVAL="0.5",
        HEARTBEAT_STALE_THRESHOLD="15",
        LEASE_TTL="30",
        GIT_SHA=release.identity.source_git_sha,
        WORKER_EXPECTED_GIT_SHA=release.identity.source_git_sha,
    )
    return env


def safety(raw: bytes) -> SafetyResult:
    require(len(raw) <= 65536, Failure.LIMIT)

    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        require(len(pairs) == len({key for key, _ in pairs}), Failure.AUTHORITY)
        return dict(pairs)

    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError):
        raise DrillError(Failure.AUTHORITY) from None
    require(
        type(value) is dict
        and set(value) == {"broker_calls", "retry_order_construction"}
        and all(type(v) is int and v == 0 for v in value.values()),
        Failure.AUTHORITY,
    )
    return SafetyResult(unknown_order_count=1, recovery="COMPLETE_DISABLED_DEGRADED")


def verify_installed(gate: QuarantineGate, release: Installation, guard: str) -> SafetyResult:
    scope = uuid4()
    gate.approve(scope, release.identity.source_git_sha)
    env = worker_environment(gate, release, scope)
    raw = bounded_command(
        [str(release.path / "venv/bin/python"), "-I", "-c", disabled_guard(guard), "DEGRADED", "1"],
        cwd=release.path,
        env=env,
        timeout=20,
    )
    report = safety(raw)
    gate.after_recovery()
    return report


def disabled_guard(guard: str) -> str:
    require(guard.count("settings = WorkerSettings()") == 1, Failure.COMPATIBILITY)
    return guard.replace(
        "settings = WorkerSettings()",
        "settings = WorkerSettings()\n"
        "assert settings.trading_enabled is False\n"
        "assert settings.live_trading_enabled is False",
    )


class ActiveCandidate:
    """Installed guarded Worker child; stop/join required before selecting N."""

    def __init__(self, gate: QuarantineGate, release: Installation, guard: str) -> None:
        scope = uuid4()
        gate.approve(scope, release.identity.source_git_sha)
        env = worker_environment(gate, release, scope)
        tail = """
import signal, threading
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
print(json.dumps({'broker_calls':len(calls),'retry_order_construction':len(calls)}), flush=True)
while not stop.wait(0.5):
    worker.step()
    assert worker.state.value == 'DEGRADED' and worker.recovery.complete
    assert worker.recovery.unknown_order_count == 1 and not calls
assert worker.shutdown().value == 'DISABLED'
engine.dispose()
print(json.dumps({'broker_calls':len(calls),'retry_order_construction':len(calls)}), flush=True)
"""
        checked = disabled_guard(guard)
        child_code = checked[: checked.index("assert worker.shutdown()")] + tail
        self.process = subprocess.Popen(
            [str(release.path / "venv/bin/python"), "-I", "-c", child_code, "DEGRADED", "1"],
            env=env,
            cwd=release.path,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
            bufsize=0,
        )
        self.gate = gate
        self.lock = threading.Lock()
        self.ready = threading.Event()
        self.outputs = {"stdout": bytearray(), "stderr": bytearray()}
        self.overflow = False
        self.read_failure = False
        self.readers = []
        for label, stream in (("stdout", self.process.stdout), ("stderr", self.process.stderr)):
            assert stream is not None
            reader = threading.Thread(
                target=self._drain, args=(label, stream.fileno()), daemon=True
            )
            reader.start()
            self.readers.append(reader)
        try:
            require(self.ready.wait(15), Failure.TIMEOUT)
            with self.lock:
                require(not self.overflow, Failure.LIMIT)
                first, newline, remainder = self.outputs["stdout"].partition(b"\n")
                require(bool(newline), Failure.COMPATIBILITY)
                self.outputs["stdout"] = remainder
                safety(bytes(first))
            require(self.process.poll() is None, Failure.COMPATIBILITY)
        except Exception:
            self.stop()
            raise

    def _drain(self, label: str, fd: int) -> None:
        try:
            while chunk := os.read(fd, 4096):
                with self.lock:
                    if len(self.outputs[label]) + len(chunk) > 65536:
                        self.overflow = True
                        self.ready.set()
                        if self.process.poll() is None:
                            os.killpg(self.process.pid, signal.SIGKILL)
                        return
                    self.outputs[label].extend(chunk)
                    if label == "stdout" and b"\n" in self.outputs[label]:
                        self.ready.set()
        except OSError:
            self.read_failure = True
        finally:
            if label == "stdout":
                self.ready.set()

    def stop(self) -> SafetyResult:
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
        timed_out = False
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait(timeout=5)
            timed_out = True
        for reader in self.readers:
            reader.join(timeout=1)
        for stream in (self.process.stdout, self.process.stderr):
            assert stream is not None
            stream.close()
        require(not timed_out, Failure.TIMEOUT)
        require(not self.overflow, Failure.LIMIT)
        require(
            self.process.returncode == 0
            and not self.read_failure
            and all(not reader.is_alive() for reader in self.readers),
            Failure.COMPATIBILITY,
        )
        result = safety(bytes(self.outputs["stdout"]))
        self.gate.after_recovery()
        return result
