"""Deterministic disabled Worker failures; no network or real sleep required."""

from __future__ import annotations

import io
import json
from threading import Event
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from core.operations.config import WorkerSettings
from core.operations.contracts import (
    EXPECTED_REVISION,
    EventType,
    MetricObservation,
    RecoverySummary,
    WorkerState,
    WorkerStatus,
)
from core.operations.logging import WorkerLogger
from core.operations.runtime import Worker
from core.operations.store import Ownership, SchemaMismatch
from services.worker.cli import main

SHA = "a" * 40


def configured(**updates: Any) -> WorkerSettings:
    return WorkerSettings(
        _env_file=None,
        **{
            "git_sha": SHA,
            "worker_expected_git_sha": SHA,
            "worker_runtime_scope": uuid4(),
            "worker_host_reference": uuid4(),
            "database_url": "postgresql://synthetic:canary_db_password@localhost/worker_test",
            "worker_database_name": "worker_test",
            **updates,
        },
    )


class FakeStore:
    def __init__(self) -> None:
        self.owner: Ownership | None = None
        self.generation = 0
        self.connected = True
        self.compatible = True
        self.renew_ok = True
        self.audits: list[tuple[Any, ...]] = []
        self.renewals: list[tuple[WorkerState, RecoverySummary]] = []
        self.releases = 0

    def validate(self) -> str:
        if not self.connected:
            raise ConnectionError("canary_db_password Authorization: Bearer canary_token")
        if not self.compatible:
            raise SchemaMismatch
        return EXPECTED_REVISION

    def acquire(self, instance: UUID) -> Ownership | None:
        if self.owner is not None:
            return None
        self.generation += 1
        self.owner = Ownership(instance, self.generation)
        return self.owner

    def renew(self, owner: Ownership, state: WorkerState, recovery: RecoverySummary) -> bool:
        self.validate()
        self.renewals.append((state, recovery))
        return self.renew_ok and owner == self.owner

    def release(self, owner: Ownership) -> bool:
        if owner != self.owner:
            return False
        self.owner = None
        self.releases += 1
        return True

    def mark_non_ready(self, owner: Ownership, state: WorkerState) -> None:
        self.validate()
        assert state != WorkerState.READY

    def audit(self, *args: Any) -> None:
        self.validate()
        self.audits.append(args)


class Inspector:
    def __init__(self, result: RecoverySummary | None = None) -> None:
        self.result = result if result is not None else RecoverySummary(complete=True)
        self.calls = 0

    def inspect(self) -> RecoverySummary:
        self.calls += 1
        return self.result


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def runtime(
    store: FakeStore | None = None,
    inspector: Inspector | None = None,
    clock: Clock | None = None,
    **kwargs: Any,
) -> Worker:
    settings = configured()
    return Worker(
        settings,
        store or FakeStore(),
        inspector or Inspector(),
        monotonic=clock or Clock(),
        logger=WorkerLogger(settings.identity(), io.StringIO()),
        **kwargs,
    )


@pytest.mark.parametrize(
    "unsafe",
    [
        {"trading_enabled": True},
        {"live_trading_enabled": True},
        {"trading_mode": "LIVE"},
        {"kis_execution_transport_enabled": True},
        {"kis_live_transport_enabled": True},
        {"kis_paper_transport_enabled": True},
        {"worker_transport": "REAL"},
        {"worker_scope": "LIVE"},
        {"app_env": "PRODUCTION"},
        {"git_sha": "latest"},
        {"worker_expected_git_sha": "b" * 40},
        {"heartbeat_interval": 15},
        {"lease_ttl": 14},
        {"lease_ttl": float("nan")},
        {"kis_paper_app_key": "canary_app_key"},
        {"kis_paper_app_secret": "canary_app_secret"},
        {"kis_paper_account_number": "11223344"},
        {"kis_paper_account_product_code": "01"},
    ],
)
def test_unsafe_configuration_rejected(unsafe: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        configured(**unsafe)


def test_missing_or_wrong_runtime_binding_rejected() -> None:
    with pytest.raises(ValueError):
        configured(worker_database_name="another_database").require_runtime()
    with pytest.raises(ValueError):
        WorkerSettings(_env_file=None).require_runtime()


def test_complete_summary_requires_full_replay_membership() -> None:
    assert not RecoverySummary(complete=True, order_count=2, replayed_order_count=1).safe


@pytest.mark.parametrize(
    "updates",
    [
        {"trading_enabled": True},
        {"live_trading_enabled": True},
        {"trading_mode": "LIVE"},
        {"kis_paper_transport_enabled": True},
        {"worker_scope": "LIVE"},
        {"git_sha": "latest"},
        {"application_version": "another"},
    ],
)
def test_unchecked_config_copy_revalidated_before_runtime(updates: Any) -> None:
    copied = configured().model_copy(update=updates)
    with pytest.raises(ValidationError):
        copied.require_runtime()


def test_invalid_copied_config_never_emits_serializer_secret_canary(capsys: Any) -> None:
    copied = configured().model_copy(update={"trading_mode": "COPIED_CONFIG_SECRET_CANARY"})
    with pytest.raises(ValidationError):
        copied.require_runtime()
    captured = capsys.readouterr()
    assert "COPIED_CONFIG_SECRET_CANARY" not in captured.out + captured.err


def test_state_contract_and_progress_only_heartbeat() -> None:
    store, inspector = FakeStore(), Inspector()
    worker = runtime(store, inspector)
    assert worker.state == WorkerState.DISABLED
    assert store.renewals == []
    worker.step()
    assert worker.state == WorkerState.READY
    assert inspector.calls == 1
    assert [s for s, _ in store.renewals] == [WorkerState.RECOVERING, WorkerState.READY]
    states = [args[2] for args in store.audits if args[3] == EventType.STATE_CHANGED]
    assert states == [WorkerState.STARTING, WorkerState.RECOVERING, WorkerState.READY]
    assert worker.settings.trading_enabled is False
    assert worker.settings.live_trading_enabled is False


def test_collision_and_crash_restart_never_inherit_ready_or_takeover() -> None:
    store = FakeStore()
    old = runtime(store)
    old.step()
    restarted = runtime(store)
    assert old.instance != restarted.instance
    assert restarted.state == WorkerState.DISABLED
    restarted.step()
    assert restarted.state == WorkerState.DEGRADED
    assert restarted.inspector.calls == 0
    assert store.releases == 0
    assert old.shutdown() == WorkerState.DISABLED
    restarted.step()
    assert restarted.state == WorkerState.READY
    assert restarted.owner.generation == 2
    assert restarted.inspector.calls == 1


def test_renew_failure_immediately_removes_ready_and_cannot_reacquire() -> None:
    store = FakeStore()
    worker = runtime(store)
    worker.step()
    store.renew_ok = False
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    before = len(store.renewals)
    store.renew_ok = True
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    assert len(store.renewals) == before
    assert worker.shutdown() == WorkerState.DEGRADED
    assert store.releases == 0


def test_db_reconnect_requires_generation_and_fresh_complete_recovery() -> None:
    store, inspector = FakeStore(), Inspector()
    worker = runtime(store, inspector)
    worker.step()
    store.connected = False
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    assert worker.recovery.complete is False
    store.connected = True
    inspector.result = RecoverySummary(budget_exceeded=True)
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    assert inspector.calls == 2
    inspector.result = RecoverySummary(complete=True)
    worker.step()
    assert worker.state == WorkerState.READY
    assert inspector.calls == 3
    store.connected = False
    worker.step()
    store.connected = True
    store.owner = Ownership(worker.instance, 2)
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    assert inspector.calls == 3


@pytest.mark.parametrize(
    "report",
    [
        RecoverySummary(complete=True, unknown_order_count=1),
        RecoverySummary(complete=True, submitting_order_count=1),
        RecoverySummary(complete=True, unfinished_attempt_count=1),
        RecoverySummary(complete=True, consumed_ready_attempt_count=1),
        RecoverySummary(complete=True, attempt_inconsistency_count=1),
        RecoverySummary(complete=True, reconciliation_mismatch_count=1),
        RecoverySummary(budget_exceeded=True),
        RecoverySummary(authority_unavailable=True),
    ],
)
def test_safety_blockers_remain_degraded_and_preserve_report(report: RecoverySummary) -> None:
    worker = runtime(inspector=Inspector(report))
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    assert worker.recovery == report
    assert not report.safe


def test_corruption_and_schema_mismatch_fail_without_clean_release() -> None:
    for mismatch in (False, True):
        store = FakeStore()
        store.compatible = not mismatch
        worker = runtime(store, Inspector(RecoverySummary(authority_error_count=1)))
        assert worker.run(max_iterations=1) == WorkerState.FAILED
        assert store.releases == 0


def test_stale_progress_and_clock_reversal_remove_ready() -> None:
    clock = Clock()
    inspector = Inspector()
    worker = runtime(inspector=inspector, clock=clock)
    worker.step()
    clock.now = -1
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    clock.now = 0

    def stalled() -> RecoverySummary:
        clock.now += 16
        return RecoverySummary(complete=True)

    inspector.inspect = stalled
    worker.step()
    assert worker.state == WorkerState.DEGRADED
    assert any(args[3] == EventType.HEARTBEAT_STALE for args in worker.store.audits)


def test_bounded_loop_controlled_wait_graceful_shutdown() -> None:
    clock = Clock()

    class ControlledStop(Event):
        waits: list[float] = []

        def wait(self, timeout: float | None = None) -> bool:
            assert timeout is not None and timeout > 0
            self.waits.append(timeout)
            clock.now += timeout
            return self.is_set()

    stop = ControlledStop()
    worker = runtime(clock=clock, stop=stop)
    assert worker.run(max_iterations=3) == WorkerState.DISABLED
    assert stop.waits == [5, 5]
    assert worker.inspector.calls == 3
    assert worker.store.releases == 1
    worker.step()
    assert worker.inspector.calls == 3


def test_secret_canaries_in_db_exception_and_json_logs_are_never_emitted() -> None:
    settings, store = configured(), FakeStore()
    stream = io.StringIO()
    worker = Worker(
        settings,
        store,
        Inspector(),
        monotonic=Clock(),
        logger=WorkerLogger(settings.identity(), stream),
    )
    worker.step()
    store.connected = False
    worker.step()
    output = stream.getvalue()
    for secret in (
        "canary_db_password",
        "canary_token",
        "Authorization",
        "DATABASE_URL",
        "postgresql://",
    ):
        assert secret not in output
    for line in output.splitlines():
        assert set(json.loads(line)) == {
            "timestamp",
            "level",
            "component",
            "environment",
            "event_type",
            "deployment_sha",
            "worker_instance",
            "generation",
            "operational_state",
        }


@pytest.mark.parametrize(
    "name,value",
    [
        ("KIS_APP_KEY", "canary_app_key"),
        ("KIS_APP_SECRET", "canary_secret"),
        ("KIS_ACCESS_TOKEN", "canary_access_token"),
        ("KIS_PAPER_ACCOUNT_NUMBER", "11223344"),
        ("KIS_PAPER_ACCOUNT_PRODUCT_CODE", "01"),
        ("GIT_SHA", "canary_sha_invalid"),
        ("DATABASE_URL", "canary_dsn_invalid"),
    ],
)
def test_cli_rejects_unsafe_secret_placement_without_exposure(
    name: str,
    value: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(name, value)
    assert main(["status"]) == 2
    output = capsys.readouterr()
    assert value not in output.out + output.err
    assert json.loads(output.out)["state"] == "FAILED"


def test_cli_version_and_unconfigured_status_are_installed_identity_json(capsys: Any) -> None:
    assert main(["version"]) == 0
    version = json.loads(capsys.readouterr().out)
    assert version["deployment_sha"] == "UNKNOWN"
    assert version["expected_schema_revision"] == EXPECTED_REVISION
    assert version["broker_connectivity"] == "NOT_AVAILABLE"
    assert main(["status"]) == 2
    status = json.loads(capsys.readouterr().out)
    assert status["trading_enabled"] is False
    assert status["state"] == "FAILED"


def test_api_restart_independence_and_provider_neutral_metrics() -> None:
    from core.config import Settings
    from services.api.main import create_app

    worker = runtime()
    worker.step()
    for _ in range(2):
        create_app(Settings(_env_file=None))
    assert worker.state == WorkerState.READY
    assert worker.inspector.calls == 1
    observations = MetricObservation.from_status(
        WorkerStatus(
            **worker.settings.identity().model_dump(),
            state=WorkerState.READY,
            ownership_valid=True,
            heartbeat_fresh=True,
            recovery=worker.recovery,
        )
    )
    assert observations.worker_up is True
    assert "worker_instance" not in observations.model_dump()
