"""Installed artifact plus disposable PostgreSQL acceptance, never remote runtime."""

import io
import json
import os
import signal
import subprocess
import sys
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, insert

from core.operations.contracts import EventType, RecoverySummary, WorkerState
from core.operations.logging import WorkerLogger
from core.operations.runtime import Worker
from core.operations.schema import worker_audit
from core.release.contract import ReleaseError
from tests.test_release_delivery import release_candidate  # noqa: F401
from tests.test_worker_postgres import database, store_for  # noqa: F401
from tests.test_worker_runtime import FakeStore, configured
from tools import drill_release as tool
from tools.drill_release import accepts_status, authority_snapshot, drill


@pytest.fixture
def baseline() -> dict[str, Any]:
    return {
        "generation": 4,
        "worker_instance": str(uuid4()),
        "owner_status": "RELEASED",
        "ownership_valid": False,
        "db_timestamp": "2026-10-04T00:00:00+00:00",
    }


def checkpoint(state: str = "DEGRADED") -> dict[str, Any]:
    return {
        "environment": "DEVELOPMENT",
        "state": state,
        "generation": 5,
        "worker_instance": str(uuid4()),
        "owner_status": "CURRENT",
        "ownership_valid": True,
        "heartbeat_fresh": True,
        "progress_at": "2026-10-04T00:00:01+00:00",
        "last_completed_check_at": "2026-10-04T00:00:01+00:00",
        "db_timestamp": "2026-10-04T00:00:02+00:00",
        "receipt_verification_status": "VERIFIED",
        "trading_enabled": False,
        "live_trading_enabled": False,
        "recovery": RecoverySummary(
            complete=state == "READY",
            order_count=2,
            replayed_order_count=2,
            event_count=2,
            unknown_order_count=int(state != "READY"),
            attempt_count=int(state != "READY"),
        ).model_dump(),
    }


@pytest.mark.parametrize("state,unknown", [("READY", 0), ("DEGRADED", 1)])
def test_observer_accepts_stable_checkpoint(
    baseline: dict[str, Any], state: str, unknown: int
) -> None:
    status = checkpoint(state)
    assert accepts_status(status, state, unknown, baseline)
    assert status["recovery"]["complete"] is (state == "READY")
    assert not accepts_status(status, state, unknown + 1, baseline)


@pytest.mark.parametrize("state,unknown", [("READY", 0), ("DEGRADED", 1)])
@pytest.mark.parametrize(
    "field,value",
    [
        ("state", "RECOVERING"),
        ("owner_status", "STALE"),
        ("ownership_valid", False),
        ("heartbeat_fresh", False),
        ("generation", 4),
        ("generation", 6),
        ("worker_instance", None),
        ("last_completed_check_at", None),
        ("last_completed_check_at", "2026-10-04T00:00:00+00:00"),
        ("last_completed_check_at", "2026-10-04T00:00:01"),
        ("progress_at", "2026-10-04T00:00:02+00:00"),
        ("db_timestamp", "2026-10-04T00:00:00+00:00"),
        ("receipt_verification_status", "UNVERIFIED"),
        ("trading_enabled", True),
        ("live_trading_enabled", True),
        ("recovery", {}),
        ("recovery", RecoverySummary().model_dump()),
    ],
)
def test_observer_rejects_unsafe_or_old_checkpoint(
    baseline: dict[str, Any], state: str, unknown: int, field: str, value: Any
) -> None:
    status = checkpoint(state)
    status[field] = value
    assert not accepts_status(status, state, unknown, baseline)


@pytest.mark.parametrize("state,unknown", [("READY", 0), ("DEGRADED", 1)])
@pytest.mark.parametrize(
    "field,value",
    [
        ("authority_error_count", 1),
        ("budget_exceeded", True),
        ("authority_unavailable", True),
        ("replayed_order_count", 0),
        ("submitting_order_count", 1),
        ("unfinished_attempt_count", 1),
        ("attempt_inconsistency_count", 1),
        ("consumed_ready_attempt_count", 1),
        ("reconciliation_mismatch_count", 1),
    ],
)
def test_observer_rejects_other_recovery_failures(
    baseline: dict[str, Any], state: str, unknown: int, field: str, value: Any
) -> None:
    status = checkpoint(state)
    status["recovery"][field] = value
    assert not accepts_status(status, state, unknown, baseline)


def test_observer_requires_new_owner_and_completed_current_unknown_inspection(
    baseline: dict[str, Any],
) -> None:
    status = checkpoint()
    status["worker_instance"] = baseline["worker_instance"]
    assert not accepts_status(status, "DEGRADED", 1, baseline)
    status = checkpoint()
    status["last_completed_check_at"] = baseline["db_timestamp"]
    status["progress_at"] = baseline["db_timestamp"]
    assert not accepts_status(status, "DEGRADED", 1, baseline)
    # First acquisition in a new scope is also supported.
    first = {**baseline, "generation": None, "worker_instance": None, "owner_status": "NONE"}
    status = checkpoint()
    status["generation"] = 1
    assert accepts_status(status, "DEGRADED", 1, first)


@pytest.fixture
def observer_harness(monkeypatch: pytest.MonkeyPatch, baseline: dict[str, Any]) -> Any:
    output: dict[str, Any] = {"samples": [], "now": 0.0, "guards": []}

    class Child:
        returncode: int | None = None

        def __init__(self, _args: Any, **kwargs: Any) -> None:
            self.stdout, self.stderr = kwargs["stdout"], kwargs["stderr"]
            output["child"] = self

        def poll(self) -> int | None:
            return self.returncode

        def send_signal(self, sig: int) -> None:
            assert sig == signal.SIGTERM
            self.stdout.write(b'{"state":"DISABLED"}\n')
            self.stderr.write(b'{"event_type":"LEASE_RELEASED"}\n')
            self.returncode = 0

        def wait(self, timeout: float) -> int | None:
            return self.returncode

        def kill(self) -> None:
            output["killed"] = True
            self.returncode = -9

    monkeypatch.setattr(tool.subprocess, "Popen", Child)
    monkeypatch.setattr(tool.time, "monotonic", lambda: output["now"])

    def sleep(delay: float) -> None:
        output["now"] += output.get("poll_cost", delay)

    monkeypatch.setattr(tool.time, "sleep", sleep)
    monkeypatch.setattr(tool, "command", lambda *args: output["guards"].append(args))

    def run(
        samples: list[dict[str, Any]], state: str = "DEGRADED", unknown: int = 1, engine: Any = None
    ) -> Any:
        sequence = iter([baseline, *samples])

        def read(*args: Any) -> dict[str, Any]:
            sample = next(sequence, samples[-1])
            output["samples"].append(sample)
            return sample

        monkeypatch.setattr(tool, "read_worker_status", read)
        return tool.observe_worker(
            Path("installed/richman-worker"), {}, Path("."), state, unknown, engine=engine
        )

    output["run"] = run
    return output


@pytest.mark.parametrize(
    "sequence",
    [
        ["HOLD"],
        ["RECOVERING", "HOLD"],
        ["RECOVERING", "WRONG", "RECOVERING", "HOLD"],
        ["TRANSIENT", "RECOVERING", "HOLD"],
    ],
)
def test_observer_waits_for_durable_hold_without_transient_dependency(
    observer_harness: Any, sequence: list[str]
) -> None:
    samples = []
    for label in sequence:
        status = checkpoint()
        if label == "RECOVERING":
            status.update(state="RECOVERING", last_completed_check_at=None)
            status["recovery"] = RecoverySummary().model_dump()
        elif label == "WRONG":
            status["recovery"]["unknown_order_count"] = 0
        elif label == "TRANSIENT":
            status["recovery"]["complete"] = True
        samples.append(status)
    # The old break predicate can NEVER succeed when the transient is missed.
    if "TRANSIENT" not in sequence:
        assert not any(s["state"] == "DEGRADED" and s["recovery"]["complete"] for s in samples)
    assert observer_harness["run"](samples) == samples[-1]
    assert len(observer_harness["samples"]) == len(samples) + 1
    assert observer_harness["guards"][0][0][-3:] == ["DEGRADED", "0", "collision"]
    child = observer_harness["child"]
    assert child.returncode == 0 and child.stdout.closed and child.stderr.closed


@pytest.mark.parametrize("last_state", ["RECOVERING", "DEGRADED"])
def test_timeout_cannot_accept_invalid_final_sample(observer_harness: Any, last_state: str) -> None:
    status = checkpoint()
    status["state"] = last_state
    status["recovery"]["complete"] = True
    observer_harness["poll_cost"] = 15
    with pytest.raises(
        tool.DrillObservationError, match='"failure_code":"DRILL_RECOVERY_FAILED"'
    ) as failure:
        observer_harness["run"]([status])
    assert failure.value.evidence["observed_state"] == last_state
    assert observer_harness["killed"]
    assert observer_harness["child"].stdout.closed
    assert not observer_harness["guards"]


def test_ready_polling_accepts_only_complete_safe_checkpoint(observer_harness: Any) -> None:
    partial = checkpoint("READY")
    partial["recovery"]["complete"] = False
    ready = checkpoint("READY")
    assert observer_harness["run"]([partial, ready], "READY", 0) == ready
    assert len(observer_harness["samples"]) == 3


@pytest.mark.parametrize("bad_output", ["invalid-json", "[]", '{"state":"RECOVERING"}'])
def test_sigterm_failure_retains_known_code_and_cleans_output(
    observer_harness: Any, bad_output: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Supply a terminal child with malformed/unsafe shutdown JSON.
    def stop(child: Any, sig: int) -> None:
        child.stdout.write(bad_output.encode())
        child.returncode = 0

    child_type = tool.subprocess.Popen
    monkeypatch.setattr(child_type, "send_signal", stop)
    with pytest.raises(tool.DrillObservationError, match='"failure_code":"DRILL_SIGTERM_FAILED"'):
        observer_harness["run"]([checkpoint()])
    assert observer_harness["child"].stderr.closed


def test_worker_early_exit_is_diagnosed_and_cleaned(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool.subprocess.Popen, "returncode", 7)
    with pytest.raises(
        tool.DrillObservationError, match='"failure_code":"DRILL_WORKER_EXITED_EARLY"'
    ) as failure:
        observer_harness["run"]([checkpoint()])
    assert failure.value.evidence["child_exit_status"] == 7
    assert observer_harness["child"].stdout.closed


def test_sigterm_timeout_keeps_failure_code_and_kills_child(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool.subprocess.Popen, "send_signal", lambda *_: None)
    original_wait = tool.subprocess.Popen.wait

    def wait(child: Any, timeout: float) -> Any:
        if child.poll() is None:
            raise subprocess.TimeoutExpired("SECRET_CHILD_COMMAND", timeout)
        return original_wait(child, timeout)

    monkeypatch.setattr(tool.subprocess.Popen, "wait", wait)
    with pytest.raises(
        tool.DrillObservationError, match='"failure_code":"DRILL_SIGTERM_FAILED"'
    ) as failure:
        observer_harness["run"]([checkpoint()])
    assert observer_harness["killed"]
    assert "SECRET_CHILD_COMMAND" not in str(failure.value)
    assert observer_harness["child"].stderr.closed


def test_lease_release_requires_allowlisted_lifecycle_evidence(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stop(child: Any, sig: int) -> None:
        child.stdout.write(b'{"state":"DISABLED"}\n')
        # Raw substring and unrecognized event payload cannot prove lease release.
        child.stderr.write(b'LEASE_RELEASED SECRET\n{"event_type":"SECRET_PROVIDER_PAYLOAD"}\n')
        child.returncode = 0

    monkeypatch.setattr(tool.subprocess.Popen, "send_signal", stop)
    with pytest.raises(
        tool.DrillObservationError, match='"failure_code":"DRILL_LEASE_RELEASE_FAILED"'
    ) as failure:
        observer_harness["run"]([checkpoint()])
    assert failure.value.events == []
    assert observer_harness["child"].stderr.closed


@pytest.mark.parametrize(
    "returncode,stdout,expected",
    [
        (0, '{"state":"READY"}', {"state": "READY"}),
        (3, '{"state":"DEGRADED"}', {"state": "DEGRADED"}),
        (2, '{"error":"SECRET"}', {}),
        (3, "invalid SECRET", {}),
        (3, "[]", {}),
    ],
)
def test_status_polling_handles_exit_codes_and_invalid_json(
    monkeypatch: pytest.MonkeyPatch, returncode: int, stdout: str, expected: dict[str, Any]
) -> None:
    monkeypatch.setattr(
        tool.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=returncode, stdout=stdout),
    )
    assert tool.read_worker_status(Path("worker"), {}, Path(".")) == expected


def test_status_poll_timeout_is_retryable(monkeypatch: pytest.MonkeyPatch) -> None:
    def timeout(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired("SECRET_COMMAND", 5)

    monkeypatch.setattr(tool.subprocess, "run", timeout)
    assert tool.read_worker_status(Path("worker"), {}, Path(".")) == {}


def test_existing_owner_cannot_be_mistaken_for_launched_child(
    monkeypatch: pytest.MonkeyPatch, baseline: dict[str, Any]
) -> None:
    monkeypatch.setattr(
        tool,
        "read_worker_status",
        lambda *args: {**baseline, "owner_status": "CURRENT", "ownership_valid": True},
    )

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("No child may launch against an existing owner")

    monkeypatch.setattr(tool.subprocess, "Popen", forbidden)
    with pytest.raises(ReleaseError, match="^DRILL_BASELINE_FAILED$"):
        tool.observe_worker(Path("worker"), {}, Path("."), "DEGRADED", 1)


def test_verbose_child_progresses_while_polling_and_shuts_down_with_bounded_tails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, baseline: dict[str, Any]
) -> None:
    ready = tmp_path / "ready"
    child_script = tmp_path / "verbose.py"
    child_script.write_text(
        "import json, signal, sys, threading\n"
        "from pathlib import Path\n"
        "stopped = threading.Event()\n"
        "signal.signal(signal.SIGTERM, lambda *_: stopped.set())\n"
        "for _ in range(256):\n"
        "    sys.stdout.write('x' * 4096 + '\\n')\n"
        "    sys.stderr.write('SECRET_RAW_PROVIDER_PAYLOAD' * 170 + '\\n')\n"
        "sys.stdout.flush(); sys.stderr.flush()\n"
        "Path(sys.argv[1]).touch()\n"
        "if sys.platform == 'win32':\n"
        "    sys.stdin.readline()\n"
        "else:\n"
        "    assert stopped.wait(5)\n"
        "print(json.dumps({'event_type': 'LEASE_RELEASED'}), file=sys.stderr, flush=True)\n"
        "print(json.dumps({'state': 'DISABLED'}), flush=True)\n",
        encoding="utf-8",
    )
    original_popen = subprocess.Popen
    evidence: dict[str, Any] = {"polls": 0}

    def launch(_args: Any, **kwargs: Any) -> Any:
        assert kwargs["stdout"] != subprocess.PIPE and kwargs["stderr"] != subprocess.PIPE
        child = original_popen(
            [sys.executable, "-u", str(child_script), str(ready)], stdin=subprocess.PIPE, **kwargs
        )
        evidence.update(child=child, stdout=kwargs["stdout"], stderr=kwargs["stderr"])
        if sys.platform == "win32":
            # Windows terminates on SIGTERM; exercise orderly shutdown via stdin.
            def stop(_sig: int) -> None:
                assert child.stdin is not None
                child.stdin.write("stop\n")
                child.stdin.flush()

            monkeypatch.setattr(child, "send_signal", stop)
        return child

    monkeypatch.setattr(tool.subprocess, "Popen", launch)

    def read(*args: Any) -> dict[str, Any]:
        evidence["polls"] += 1
        if evidence["polls"] == 1:
            return baseline
        return checkpoint() if ready.exists() else {"state": "RECOVERING"}

    monkeypatch.setattr(tool, "read_worker_status", read)

    def collision(*args: Any) -> dict[str, Any]:
        assert evidence["child"].poll() is None
        assert os.fstat(evidence["stdout"].fileno()).st_size > 1024 * 1024
        assert os.fstat(evidence["stderr"].fileno()).st_size > 1024 * 1024
        return {}

    monkeypatch.setattr(tool, "command", collision)
    original_events = tool.lifecycle_events

    def events(stream: Any) -> list[str]:
        tail = tool.output_tail(stream)
        assert len(tail) == tool.OUTPUT_TAIL_BYTES
        result = original_events(stream)
        assert result == ["LEASE_RELEASED"]
        assert "SECRET_RAW_PROVIDER_PAYLOAD" not in json.dumps(result)
        evidence["tail_checked"] = True
        return result

    monkeypatch.setattr(tool, "lifecycle_events", events)
    try:
        result = tool.observe_worker(
            Path("installed-worker"), dict(os.environ), tmp_path, "DEGRADED", 1
        )
        assert result["recovery"]["complete"] is False
        assert evidence["polls"] >= 2 and evidence["tail_checked"]
        assert evidence["child"].returncode == 0
        assert evidence["stdout"].closed and evidence["stderr"].closed
    finally:
        child = evidence.get("child")
        if child is not None:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            if child.stdin is not None:
                child.stdin.close()


@pytest.mark.parametrize(
    "error,expected",
    [
        (ReleaseError("DRILL_RECOVERY_FAILED"), "DRILL_RECOVERY_FAILED"),
        (ReleaseError("DRILL_WORKER_EXITED_EARLY"), "DRILL_WORKER_EXITED_EARLY"),
        (ReleaseError("DRILL_SIGTERM_FAILED"), "DRILL_SIGTERM_FAILED"),
        (
            ReleaseError("DATABASE_URL=secret Authorization token KIS_ACCOUNT_ID=12345678"),
            "RELEASE_CHECK_FAILED",
        ),
        (
            RuntimeError("DATABASE_URL=secret Authorization token KIS_ACCOUNT_ID=12345678"),
            "UNEXPECTED_FAILURE",
        ),
    ],
)
def test_standalone_failure_codes_are_allowlisted_without_exception_text(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
    expected: str,
) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", "never-used-secret")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "drill",
            "--bundle",
            "unused",
            "--expected-source-sha",
            "unused",
            "--expected-bundle-digest",
            "unused",
        ],
    )

    def fail(*args: Any) -> Any:
        raise error

    monkeypatch.setattr(tool, "drill", fail)
    assert tool.main() == 2
    captured = capsys.readouterr()
    assert not captured.err
    result = json.loads(captured.out)
    assert result == {
        "classification": "DISPOSABLE_LOCAL_RELEASE_DRILL",
        "verification": "FAILED",
        "failure_code": expected,
    }
    assert "secret" not in captured.out and "12345678" not in captured.out


def test_observer_diagnostics_only_copy_safe_values() -> None:
    malicious = "DATABASE_URL=secret Authorization KIS_ACCOUNT_ID=12345678"
    status = {
        "state": malicious,
        "owner_status": malicious,
        "ownership_valid": malicious,
        "heartbeat_fresh": malicious,
        "last_completed_check_at": malicious,
        "recovery": {"complete": malicious, "unknown_order_count": malicious},
        "raw_provider_payload": malicious,
    }
    result = tool.observer_evidence(malicious, status, 7)
    assert result["last_completed_check_present"] is True
    assert result["child_exit_status"] == 7
    assert malicious not in json.dumps(result)
    assert "raw_provider_payload" not in result


def test_standalone_observer_failure_reports_bounded_safe_evidence(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status = checkpoint()
    status["heartbeat_fresh"] = False
    status["DATABASE_URL"] = "SECRET"
    observer_harness["poll_cost"] = 15
    monkeypatch.setenv("TEST_DATABASE_URL", "SECRET")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "drill",
            "--bundle",
            "unused",
            "--expected-source-sha",
            "unused",
            "--expected-bundle-digest",
            "unused",
        ],
    )
    monkeypatch.setattr(tool, "drill", lambda *_: observer_harness["run"]([status]))
    assert tool.main() == 2
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["failure_code"] == "DRILL_RECOVERY_FAILED"
    assert result["observer"] == {
        "expected_state": "DEGRADED",
        "observed_state": "DEGRADED",
        "owner_status": "CURRENT",
        "ownership_valid": True,
        "heartbeat_fresh": False,
        "recovery_complete": False,
        "unknown_order_count": 1,
        "last_completed_check_present": True,
        "child_exit_status": -9,
        "generation_match": True,
        "instance_match": True,
        "recovery_safe": False,
        "ready_milestone_present": False,
        "ready_milestone_after_baseline": False,
        "ready_lease_acquired": False,
        "ready_state_changed": False,
        "unsafe_after_ready": False,
    }
    assert result["child_events"] == []
    assert len(captured.out) < 1024 and "SECRET" not in captured.out and not captured.err


def test_snapshot_query_passes_actual_psycopg_parameter_adaptation() -> None:
    """Exercise the driver boundary without claiming PostgreSQL execution."""
    from psycopg._queries import PostgresQuery
    from psycopg.adapt import Transformer
    from sqlalchemy.dialects.postgresql.psycopg import dialect

    driver = dialect()

    class Connection:
        def execution_options(self, **kwargs: Any) -> Any:
            return nullcontext(self)

        def begin(self) -> Any:
            return nullcontext()

        def execute(self, statement: Any, parameters: Any) -> Any:
            compiled = statement.compile(dialect=driver)
            query = PostgresQuery(Transformer())
            query.convert(str(compiled), parameters)
            assert b"NOT LIKE $1" in query.query
            assert query.params == [b"pg_toast%"]
            return SimpleNamespace(
                all=lambda: [("market_data", "oms_orders"), ("operations", "worker_audit")]
            )

        def exec_driver_sql(self, statement: str) -> Any:
            query = PostgresQuery(Transformer())
            query.convert(statement, {})
            return SimpleNamespace(scalars=lambda: ['{"financial":"preserved"}'])

    engine = SimpleNamespace(dialect=driver, connect=Connection)
    assert authority_snapshot(engine) == {"market_data.oms_orders": ['{"financial":"preserved"}']}


def recovering_checkpoint() -> dict[str, Any]:
    status = checkpoint("RECOVERING")
    status.update(
        progress_at="2026-10-04T00:00:03+00:00",
        db_timestamp="2026-10-04T00:00:04+00:00",
        last_completed_check_at=None,
    )
    status["recovery"] = RecoverySummary().model_dump()
    return status


def ready_milestone(status: dict[str, Any]) -> tool.ReadyMilestone:
    return tool.ReadyMilestone(
        instance=tool.UUID(status["worker_instance"]),
        generation=status["generation"],
        acquired_at=datetime(2026, 10, 4, 0, 0, 1, tzinfo=UTC),
        changed_at=datetime(2026, 10, 4, 0, 0, 2, tzinfo=UTC),
        completed_at=datetime(2026, 10, 4, 0, 0, 2, tzinfo=UTC),
        unsafe_at=None,
        checked_at=datetime(2026, 10, 4, 0, 0, 3, tzinfo=UTC),
    )


@pytest.mark.parametrize("duration", [0.5, 0.6, 1.0])
def test_actual_worker_long_inspection_has_ready_window_shorter_than_poll(duration: float) -> None:
    """Execute the accepted run loop with virtual time, never real sleeps."""
    settings = configured(heartbeat_interval=0.5)
    now = [0.0]
    timeline: list[tuple[float, WorkerState]] = []
    audits: list[tuple[float, WorkerState, EventType]] = []
    waits: list[float] = []

    class Store(FakeStore):
        def renew(self, owner: Any, state: WorkerState, recovery: RecoverySummary) -> bool:
            result = super().renew(owner, state, recovery)
            if result:
                timeline.append((now[0], state))
            return result

        def audit(
            self, instance: Any, generation: Any, state: WorkerState, kind: EventType
        ) -> None:
            super().audit(instance, generation, state, kind)
            audits.append((now[0], state, kind))

    class Inspector:
        def inspect(self) -> RecoverySummary:
            now[0] += duration
            return RecoverySummary(complete=True)

    class Stop:
        stopped = False

        def is_set(self) -> bool:
            return self.stopped

        def set(self) -> None:
            self.stopped = True

        def wait(self, delay: float) -> None:
            waits.append(delay)
            now[0] += delay

    worker = Worker(
        settings,
        Store(),
        Inspector(),
        monotonic=lambda: now[0],
        stop=Stop(),
        logger=WorkerLogger(settings.identity(), io.StringIO()),
    )
    assert worker.run(max_iterations=3) == WorkerState.DISABLED
    assert waits == [0.01, 0.01]
    # Choose a fixed 0.1-second polling phase that misses every READY interval.
    samples = []
    for index in range(int(now[0] / 0.1)):
        at = 0.025 + index * 0.1
        samples.append(next(state for timestamp, state in reversed(timeline) if timestamp <= at))
    assert samples and set(samples) == {WorkerState.RECOVERING}
    completed = [(at, state) for at, state, kind in audits if kind == EventType.RECOVERY_COMPLETED]
    assert len(completed) == 3 and all(state == WorkerState.READY for _, state in completed)
    # The old READY-only predicate necessarily fails despite safe completions.
    assert not any(state == WorkerState.READY for state in samples)


def test_ready_missed_by_every_poll_uses_durable_milestone_and_post_query_status(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = recovering_checkpoint()
    milestone = ready_milestone(current)
    monkeypatch.setattr(tool, "read_ready_milestone", lambda *args: milestone)
    result = observer_harness["run"]([current, current], "READY", 0, engine=object())
    assert result["state"] == "RECOVERING"
    assert len(observer_harness["samples"]) == 3  # baseline, before audit, AFTER audit
    assert not any(sample.get("state") == "READY" for sample in observer_harness["samples"])
    assert observer_harness["guards"] and observer_harness["child"].returncode == 0


@pytest.mark.parametrize(
    "problem",
    [
        "absent",
        "generation",
        "instance",
        "before-baseline",
        "no-lease",
        "no-state-change",
        "out-of-order",
        "unsafe-after",
        "future-query",
    ],
)
def test_recovering_rejects_absent_or_inapplicable_ready_milestone(
    baseline: dict[str, Any], problem: str
) -> None:
    status = recovering_checkpoint()
    milestone = ready_milestone(status)
    if problem == "absent":
        milestone = None
    else:
        changes = {
            "generation": {"generation": 4},
            "instance": {"instance": uuid4()},
            "before-baseline": {"acquired_at": datetime(2026, 10, 3, tzinfo=UTC)},
            "no-lease": {"acquired_at": None},
            "no-state-change": {"changed_at": None},
            "out-of-order": {"changed_at": datetime(2026, 10, 4, 0, 0, 3, tzinfo=UTC)},
            "unsafe-after": {"unsafe_at": datetime(2026, 10, 4, 0, 0, 3, tzinfo=UTC)},
            "future-query": {"checked_at": datetime(2026, 10, 4, 0, 0, 5, tzinfo=UTC)},
        }[problem]
        milestone = replace(milestone, **changes)
    assert not accepts_status(status, "READY", 0, baseline, milestone)


@pytest.mark.parametrize(
    "field,value",
    [
        ("state", "DEGRADED"),
        ("state", "FAILED"),
        ("state", "STOPPING"),
        ("state", "DISABLED"),
        ("owner_status", "STALE"),
        ("ownership_valid", False),
        ("heartbeat_fresh", False),
        ("receipt_verification_status", "UNVERIFIED"),
        ("trading_enabled", True),
        ("live_trading_enabled", True),
        ("generation", 4),
        ("worker_instance", str(uuid4())),
        ("last_completed_check_at", "2026-10-04T00:00:01+00:00"),
        ("progress_at", "2026-10-04T00:00:01+00:00"),
    ],
)
def test_ready_milestone_does_not_accept_unsafe_current_status(
    baseline: dict[str, Any], field: str, value: Any
) -> None:
    status = recovering_checkpoint()
    milestone = ready_milestone(status)
    status[field] = value
    assert not accepts_status(status, "READY", 0, baseline, milestone)


def test_audit_milestone_cannot_weaken_sampled_ready_recovery(baseline: dict[str, Any]) -> None:
    status = checkpoint("READY")
    milestone = ready_milestone(status)
    assert accepts_status(status, "READY", 0, baseline, milestone)
    status["recovery"]["unknown_order_count"] = 1
    assert not accepts_status(status, "READY", 0, baseline, milestone)
    status["recovery"]["unknown_order_count"] = 0
    status["recovery"]["complete"] = False
    assert not accepts_status(status, "READY", 0, baseline, milestone)


@pytest.mark.parametrize("unsafe_state", ["DEGRADED", "FAILED"])
def test_post_audit_current_status_is_rechecked_before_ready_acceptance(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch, unsafe_state: str
) -> None:
    first = recovering_checkpoint()
    unsafe = {**first, "state": unsafe_state}
    monkeypatch.setattr(tool, "read_ready_milestone", lambda *args: ready_milestone(first))
    observer_harness["poll_cost"] = 15
    with pytest.raises(tool.DrillObservationError) as failure:
        observer_harness["run"]([first, unsafe], "READY", 0, engine=object())
    assert failure.value.evidence["ready_milestone_present"] is True
    assert failure.value.evidence["observed_state"] == unsafe_state
    assert not observer_harness["guards"] and observer_harness["killed"]


def test_recovering_without_current_ready_milestone_times_out_with_safe_evidence(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = recovering_checkpoint()
    monkeypatch.setattr(tool, "read_ready_milestone", lambda *args: None)
    observer_harness["poll_cost"] = 15
    with pytest.raises(tool.DrillObservationError) as failure:
        observer_harness["run"]([current], "READY", 0, engine=object())
    rendered = str(failure.value)
    data = json.loads(rendered)
    assert data["observer"]["expected_state"] == "READY"
    assert data["observer"]["observed_state"] == "RECOVERING"
    assert data["observer"]["ready_milestone_present"] is False
    assert data["observer"]["generation_match"] is True
    assert data["observer"]["instance_match"] is True
    assert data["observer"]["recovery_safe"] is False
    assert rendered == tool.canonical(data).decode() and len(rendered) < 2048


def test_child_must_still_be_alive_after_ready_audit_query(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = recovering_checkpoint()

    def completed(*args: Any) -> tool.ReadyMilestone:
        observer_harness["child"].returncode = 7
        return ready_milestone(current)

    monkeypatch.setattr(tool, "read_ready_milestone", completed)
    with pytest.raises(tool.DrillObservationError) as failure:
        observer_harness["run"]([current, current], "READY", 0, engine=object())
    assert failure.value.code == "DRILL_WORKER_EXITED_EARLY"
    assert failure.value.evidence["ready_milestone_present"] is True
    assert not observer_harness["guards"]


@pytest.mark.parametrize("summary", [{}, {"complete": False}, {"unknown_order_count": False}])
def test_ready_milestone_requires_real_reset_recovering_summary(
    baseline: dict[str, Any], summary: dict[str, Any]
) -> None:
    status = recovering_checkpoint()
    milestone = ready_milestone(status)
    status["recovery"] = (
        summary
        if len(summary) != 1 or "complete" in summary
        else {
            **status["recovery"],
            **summary,
        }
    )
    assert not accepts_status(status, "READY", 0, baseline, milestone)


def test_exception_rendering_revalidates_allowlist_and_redacts_all_raw_values() -> None:
    secret = "DATABASE_URL=secret Authorization token KIS_ACCOUNT_ID=12345678 raw provider"
    failure = tool.DrillObservationError(
        secret,
        {
            "expected_state": "READY",
            "observed_state": secret,
            "raw_provider_payload": secret,
            "owner_status": secret,
            "heartbeat_fresh": secret,
            "generation_match": True,
            "unknown_order_count": 10**100,
            "instance_match": secret,
        },
        [secret, "LEASE_ACQUIRED"] * 100,
    )
    rendered = str(failure)
    assert json.loads(rendered) == failure.failure()
    assert failure.code == "RELEASE_CHECK_FAILED"
    assert failure.evidence == {"expected_state": "READY", "generation_match": True}
    assert failure.events == ["LEASE_ACQUIRED"] * 16
    assert secret not in rendered and "12345678" not in rendered
    assert "raw_provider_payload" not in rendered and len(rendered) < 1024


def test_real_pytest_traceback_renders_canonical_redacted_observer_failure(tmp_path: Path) -> None:
    test_file = tmp_path / "test_safe_failure.py"
    root = Path(__file__).resolve().parents[1]
    test_file.write_text(
        "import os, sys\n"
        f"sys.path.insert(0, {str(root)!r})\n"
        "from tools.drill_release import DrillObservationError\n"
        "def test_failure():\n"
        "    secret = os.environ['DIAGNOSTIC_CANARY']\n"
        "    raise DrillObservationError('DRILL_RECOVERY_FAILED', {\n"
        "        'expected_state': 'READY', 'observed_state': 'RECOVERING',\n"
        "        'ready_milestone_present': False, 'raw_provider_payload': secret,\n"
        "    }, [secret, 'RECOVERY_COMPLETED'])\n",
        encoding="utf-8",
    )
    secret = "DATABASE_URL_SECRET_KIS_TOKEN_AUTHORIZATION_ACCOUNT_12345678"
    result = subprocess.run(
        [sys.executable, "-I", "-m", "pytest", "-q", "--tb=short", str(test_file)],
        cwd=tmp_path,
        env={**os.environ, "DIAGNOSTIC_CANARY": secret},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert '"failure_code":"DRILL_RECOVERY_FAILED"' in output
    assert '"observed_state":"RECOVERING"' in output
    assert '"ready_milestone_present":false' in output
    assert secret not in output and "12345678" not in output


@pytest.fixture
def audit_database() -> Any:
    """Execute the real aggregate/filter SQL on SQLite; no PostgreSQL claim."""
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS operations")
        # Query columns only; unchanged PostgreSQL constraints have real DB tests.
        connection.exec_driver_sql("""
            CREATE TABLE operations.worker_audit (
                audit_id TEXT PRIMARY KEY, environment TEXT, runtime_scope TEXT,
                worker_instance TEXT, deployment_sha TEXT, generation INTEGER,
                state TEXT, event_type TEXT, recorded_at DATETIME
            )
        """)

    @event.listens_for(engine, "connect")
    def configure(connection: Any, record: Any) -> None:
        connection.create_function("statement_timestamp", 0, lambda: "2026-10-04T00:00:03+00:00")

    # The existing pooled connection predates the connect hook.
    with engine.connect() as connection:
        connection.connection.driver_connection.create_function(
            "statement_timestamp", 0, lambda: "2026-10-04T00:00:03+00:00"
        )

    class Connection:
        def __init__(self) -> None:
            self.connection = engine.connect()
            self.read_only = False

        def execution_options(self, **kwargs: Any) -> Any:
            assert kwargs == {"isolation_level": "REPEATABLE READ"}
            return self

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> None:
            self.connection.close()

        def begin(self) -> Any:
            return self.connection.begin()

        def exec_driver_sql(self, statement: str) -> None:
            assert statement == "SET TRANSACTION READ ONLY"
            self.read_only = True

        def execute(self, statement: Any) -> Any:
            assert self.read_only and statement.is_select
            row = dict(self.connection.execute(statement).mappings().one())
            # Normalize SQLite's timezone-free driver values to PG UTC values.
            row = {
                key: value.replace(tzinfo=UTC)
                if isinstance(value, datetime)
                else datetime.fromisoformat(value)
                if key == "checked"
                else value
                for key, value in row.items()
            }
            return SimpleNamespace(mappings=lambda: SimpleNamespace(one=lambda: row))

    try:
        yield engine, SimpleNamespace(connect=Connection)
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "problem",
    [
        "valid",
        "generation",
        "instance",
        "scope",
        "environment",
        "before-baseline",
        "no-completion",
        "no-state-change",
        "no-lease",
        "unsafe-after",
    ],
)
def test_ready_audit_query_is_read_only_and_scoped_to_exact_current_owner(
    audit_database: Any, baseline: dict[str, Any], problem: str
) -> None:
    engine, reader = audit_database
    status = recovering_checkpoint()
    scope = uuid4()
    events = [
        ("LEASE_ACQUIRED", "STARTING", 1),
        ("STATE_CHANGED", "READY", 2),
        ("RECOVERY_COMPLETED", "READY", 2),
    ]
    env = {"APP_ENV": "DEVELOPMENT", "WORKER_RUNTIME_SCOPE": str(scope)}
    if problem == "unsafe-after":
        events.append(("RECOVERY_BLOCKED", "DEGRADED", 3))
    omitted = {
        "no-completion": "RECOVERY_COMPLETED",
        "no-state-change": "STATE_CHANGED",
        "no-lease": "LEASE_ACQUIRED",
    }.get(problem)
    with engine.begin() as connection:
        for kind, state, second in events:
            if kind == omitted:
                continue
            stamp = (
                datetime(2026, 10, 3, tzinfo=UTC)
                if problem == "before-baseline"
                else datetime(2026, 10, 4, 0, 0, second, tzinfo=UTC)
            )
            connection.execute(
                insert(worker_audit).values(
                    audit_id=uuid4(),
                    environment="LOCAL" if problem == "environment" else "DEVELOPMENT",
                    runtime_scope=uuid4() if problem == "scope" else scope,
                    worker_instance=uuid4()
                    if problem == "instance"
                    else tool.UUID(status["worker_instance"]),
                    deployment_sha="a" * 40,
                    generation=4 if problem == "generation" else 5,
                    state=state,
                    event_type=kind,
                    recorded_at=stamp,
                )
            )
    milestone = tool.read_ready_milestone(reader, env, status, baseline)
    assert accepts_status(status, "READY", 0, baseline, milestone) is (problem == "valid")


@pytest.mark.integration
def test_postgres_current_ready_milestone_survives_next_recovering_checkpoint(
    database: Any,  # noqa: F811
) -> None:
    store = store_for(database)
    baseline = store.status().model_dump(mode="json")
    settings = database[1]

    class Inspector:
        def inspect(self) -> RecoverySummary:
            return RecoverySummary(complete=True)

    worker = Worker(
        settings, store, Inspector(), logger=WorkerLogger(settings.identity(), io.StringIO())
    )
    try:
        worker.step()
        assert worker.state == WorkerState.READY and worker.owner is not None
        # Deterministically persist the next bounded inspection's startup checkpoint.
        assert store.renew(worker.owner, WorkerState.RECOVERING, RecoverySummary())
        current = store.status().model_dump(mode="json")
        env = {
            "APP_ENV": settings.app_env.value,
            "WORKER_RUNTIME_SCOPE": str(settings.worker_runtime_scope),
        }
        milestone = tool.read_ready_milestone(database[0], env, current, baseline)
        current = store.status().model_dump(mode="json")
        # Receipt validation is covered by installed release acceptance separately.
        current["receipt_verification_status"] = "VERIFIED"
        assert current["state"] == "RECOVERING"
        assert not accepts_status(current, "READY", 0, baseline)
        assert accepts_status(current, "READY", 0, baseline, milestone)
        store.audit(
            worker.instance,
            worker.owner.generation,
            WorkerState.DEGRADED,
            EventType.RECOVERY_BLOCKED,
        )
        blocked = tool.read_ready_milestone(database[0], env, current, baseline)
        current = {
            **store.status().model_dump(mode="json"),
            "receipt_verification_status": "VERIFIED",
        }
        assert not accepts_status(current, "READY", 0, baseline, blocked)
    finally:
        worker.shutdown()


@pytest.mark.integration
def test_disposable_installed_release_preserves_financial_and_unknown_authority(
    release_candidate: Any,  # noqa: F811
) -> None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL unavailable: disposable PostgreSQL release drill")
    if sys.platform != "linux":
        pytest.skip("Supported installed release runtime is Linux CPython 3.12")
    bundle, evidence = release_candidate
    result = drill(bundle, evidence["source_git_sha"], evidence["bundle_digest"], dsn)
    assert result["classification"] == "DISPOSABLE_LOCAL_RELEASE_DRILL"
    assert result["verification"] == "PASS"
    assert result["financial_authority_preserved"] is True
    assert result["unknown_auto_resubmit_attempts"] == result["broker_calls"] == 0
    assert result["retry_order_construction"] == 0
    assert result["sigterm"] == "PASS" and result["installed_identity"] == "VERIFIED"
