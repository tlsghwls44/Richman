"""Installed artifact plus disposable PostgreSQL acceptance, never remote runtime."""

import json
import os
import signal
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from core.operations.contracts import RecoverySummary
from core.release.contract import ReleaseError
from tests.test_release_delivery import release_candidate  # noqa: F401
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

    def run(samples: list[dict[str, Any]], state: str = "DEGRADED", unknown: int = 1) -> Any:
        sequence = iter([baseline, *samples])

        def read(*args: Any) -> dict[str, Any]:
            sample = next(sequence, samples[-1])
            output["samples"].append(sample)
            return sample

        monkeypatch.setattr(tool, "read_worker_status", read)
        return tool.observe_worker(Path("installed/richman-worker"), {}, Path("."), state, unknown)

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
    with pytest.raises(tool.DrillObservationError, match="^DRILL_RECOVERY_FAILED$") as failure:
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
    with pytest.raises(tool.DrillObservationError, match="^DRILL_SIGTERM_FAILED$"):
        observer_harness["run"]([checkpoint()])
    assert observer_harness["child"].stderr.closed


def test_worker_early_exit_is_diagnosed_and_cleaned(
    observer_harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool.subprocess.Popen, "returncode", 7)
    with pytest.raises(tool.DrillObservationError, match="^DRILL_WORKER_EXITED_EARLY$") as failure:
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
    with pytest.raises(tool.DrillObservationError, match="^DRILL_SIGTERM_FAILED$") as failure:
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
    with pytest.raises(tool.DrillObservationError, match="^DRILL_LEASE_RELEASE_FAILED$") as failure:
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
