"""Bounded fixture diagnostics; mocks never establish actual Linux acceptance."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from core.managed_runtime import ownership
from core.managed_runtime.contracts import (
    CleanupStage,
    Code,
    GuardUnitLabel,
    ManagedError,
    PolicyAttribution,
    PolicyPredicate,
    PolicyRole,
    PolicyStage,
)
from core.managed_runtime.ownership import SystemdHarness
from core.operations.contracts import EventType, WorkerState
from core.operations.logging import LogRecord
from core.recovery_drill.contracts import DrillError, Failure
from core.recovery_drill.inventory import TABLES
from tests.managed_runtime_support import complete_cleanup, profile
from tests.test_managed_runtime_systemd import running_worker_ready
from tools import drill_managed_runtime as module

STAGES = (
    module.FixtureStage.WORKER_PROFILE,
    module.FixtureStage.WORKER_UNIT_ADMISSION,
    module.FixtureStage.WORKER_SYSTEMD_START,
    module.FixtureStage.WORKER_DEGRADED_QUALIFICATION,
    module.FixtureStage.WORKER_INVOCATION_BIND,
    module.FixtureStage.WORKER_SANDBOX_VERIFY,
)
CANARY = "PRIVATE_PASSWORD DB_URL RAW_EXCEPTION TRACEBACK /private/path PID=987654 journal"
REAL_DRILL = module.Drill
REAL_JOURNAL = module.journal


class BeyondStartup(Exception):
    pass


class UnlistedError(RuntimeError):
    pass


@pytest.fixture
def worker_fixture(monkeypatch):
    base = profile("worker")

    class FixturePath(PurePosixPath):
        def read_bytes(self):
            return b"owned receipt"

    system = Mock()
    system.root = FixturePath(base.root)
    system.prefix = base.unit_name.removesuffix("-worker.service")
    system.validate_account.return_value = SimpleNamespace(uid=base.uid, gid=base.gid)
    system.guard_label.return_value = GuardUnitLabel.WORKER
    system.control.side_effect = BeyondStartup
    database = SimpleNamespace(engine=Mock())
    pg = Mock()
    pg.create.return_value = database
    unit = SimpleNamespace(name=base.unit_name, role="worker", profile=base)
    drill = SimpleNamespace(
        header={"run_id": base.run_id},
        system=system,
        migration=Mock(),
        new_profile=Mock(return_value=base),
        add=Mock(return_value=unit),
        start=Mock(),
        worker_ready=Mock(return_value=object()),
        cleanup=complete_cleanup(),
        cleanup_failure_stage=None,
        close=Mock(),
    )
    system.bind_running.return_value = {"InvocationID": "a" * 32}
    monkeypatch.setattr(module, "PostgresHarness", lambda *_: pg)
    monkeypatch.setattr(module, "bootstrap_url", lambda *_: None)
    monkeypatch.setattr(module, "seed", Mock())
    monkeypatch.setattr(
        module,
        "capture",
        lambda *_: SimpleNamespace(summary=SimpleNamespace(tables=[Mock(table=t) for t in TABLES])),
    )
    monkeypatch.setattr(
        module,
        "RecoveryInspector",
        lambda *_: SimpleNamespace(inspect=lambda: SimpleNamespace(unknown_order_count=1)),
    )
    monkeypatch.setattr(module, "Drill", lambda _: drill)
    monkeypatch.setattr(
        module,
        "verify",
        lambda *_, **__: SimpleNamespace(
            manifest={"build_id": "richman-" + "a" * 64, "wheel": {"sha256": "b" * 64}},
            files={"systemd/richman-worker.service.in": b"template"},
            bundle_digest="c" * 64,
            manifest_digest="d" * 64,
        ),
    )
    monkeypatch.setattr(module, "install", Mock())
    monkeypatch.setattr(module, "rejection_closeout_fixture", Mock())
    args = argparse.Namespace(
        bundle=FixturePath("/bundle"),
        expected_source_sha=base.candidate_sha,
        expected_bundle_digest="c" * 64,
    )
    operations = (
        drill.new_profile,
        drill.add,
        drill.start,
        drill.worker_ready,
        system.bind_running,
        system.sandbox,
    )
    return drill, database, unit, args, operations


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("fails", [False, True])
def test_each_startup_operation_records_stage_before_execution_and_stops_on_failure(
    worker_fixture, stage, fails
):
    drill, database, unit, _, operations = worker_fixture
    diagnostic = module.FixtureDiagnostic()
    index = STAGES.index(stage)
    calls = []
    failure = ManagedError(Code.OWNERSHIP)
    for i, operation in enumerate(operations):
        result = operation.return_value

        def execute(*args, i=i, result=result):
            assert diagnostic.gate == module.PreflightGate.B
            assert diagnostic.stage == STAGES[i]
            assert diagnostic.unit_label == (None if i < 2 else GuardUnitLabel.WORKER)
            if i > index:
                raise BeyondStartup
            calls.append(STAGES[i])
            if i == index and fails:
                raise failure
            return result

        operation.side_effect = execute
    with pytest.raises(ManagedError if fails else BeyondStartup) as caught:
        module.guard_terminal_fixture(drill, diagnostic)
    assert calls == list(STAGES[: index + 1])
    if fails:
        assert caught.value is failure and diagnostic.stage == stage
        drill.system.control.assert_not_called()
    elif index == len(STAGES) - 1:
        assert diagnostic.stage == module.FixtureStage.WORKER_RESTART
    if index >= 3:
        drill.worker_ready.assert_called_once_with(unit, database, "DEGRADED")


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("kind", ["managed", "recovery", "allowlisted", "unknown"])
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_first_worker_failure_and_cleanup_diagnostics_are_independent_and_secret_safe(
    worker_fixture, capsys, stage, kind, cleanup_fails
):
    drill, _, _, args, operations = worker_fixture
    errors = {
        "managed": (ManagedError(Code.POLICY), "SYSTEMD_POLICY_REJECTED", "MANAGED_ERROR"),
        "recovery": (DrillError(Failure.OWNERSHIP), "OWNERSHIP_REJECTED", "RECOVERY_DRILL_ERROR"),
        "allowlisted": (PermissionError(CANARY), "UNKNOWN", "PERMISSION_ERROR"),
        "unknown": (UnlistedError(CANARY), "UNKNOWN", "UNKNOWN"),
    }
    error, code, category = errors[kind]
    error.add_note(CANARY)
    operations[STAGES.index(stage)].side_effect = error
    if cleanup_fails:

        def close():
            drill.cleanup_failure_stage = CleanupStage.STOP_UNITS
            raise DrillError(Failure.COMMAND)

        drill.close.side_effect = close
    assert module.observer_policy_fixture(args) == 1
    drill.close.assert_called_once()
    output = capsys.readouterr().out
    assert "GATE=A RESULT=PASS" in output
    assert f"GATE=B RESULT=FAIL STAGE={stage.value}" in output
    assert f"CODE={code} CATEGORY={category}" in output
    assert "GATE=B RESULT=PASS" not in output and "GATE=C RESULT=PASS" not in output
    assert "OBSERVER_POLICY_FIXTURE=PASS" not in output
    if cleanup_fails:
        assert "CLEANUP_STAGE=STOP_UNITS" in output
        assert "CLEANUP_CODE=COMMAND_FAILED CLEANUP_CATEGORY=RECOVERY_DRILL_ERROR" in output
    else:
        assert "CLEANUP_STAGE=NONE CLEANUP_CODE=NONE CLEANUP_CATEGORY=NONE" in output
    assert all(s not in output for s in CANARY.split())
    assert "Traceback" not in output and "_PID=" not in output and "postgresql" not in output
    drill.system.control.assert_not_called()


@pytest.mark.parametrize("code", list(Code))
def test_diagnostic_preserves_every_managed_error_code(code):
    diagnostic = module.FixtureDiagnostic(stage=STAGES[2])
    failed = diagnostic.failure(ManagedError(code))
    assert failed.failure_code is code
    assert failed.failure_category == module.FixtureFailureCategory.MANAGED_ERROR
    diagnostic.at(module.FixtureStage.CLEANUP)
    assert failed.stage == STAGES[2]


@pytest.mark.parametrize("code", list(Failure))
def test_diagnostic_preserves_every_recovery_drill_error_code(code):
    failed = module.FixtureDiagnostic().failure(DrillError(code))
    assert failed.failure_code is code
    assert failed.failure_category == module.FixtureFailureCategory.RECOVERY_DRILL_ERROR


@pytest.mark.parametrize(
    "error_type, category",
    [
        (OSError, "OS_ERROR"),
        (FileNotFoundError, "FILE_NOT_FOUND_ERROR"),
        (PermissionError, "PERMISSION_ERROR"),
        (TimeoutError, "TIMEOUT_ERROR"),
        (KeyError, "KEY_ERROR"),
        (ValueError, "VALUE_ERROR"),
        (TypeError, "TYPE_ERROR"),
        (RuntimeError, "RUNTIME_ERROR"),
        (AssertionError, "ASSERTION_ERROR"),
        (SystemExit, "SYSTEM_EXIT"),
        (UnlistedError, "UNKNOWN"),
    ],
)
def test_only_allowlisted_exception_categories_are_emitted(error_type, category):
    failed = module.FixtureDiagnostic().failure(error_type(CANARY))
    assert failed.failure_code is None and failed.failure_category.value == category


@pytest.mark.parametrize("kind", ["managed", "recovery", "arbitrary"])
def test_arbitrary_error_code_and_class_name_cannot_enter_diagnostic(kind):
    error = {"managed": ManagedError(Code.COMMAND), "recovery": DrillError(Failure.COMMAND)}.get(
        kind, type(CANARY, (Exception,), {})(CANARY)
    )
    error.code = CANARY
    failed = module.FixtureDiagnostic().failure(error)
    assert failed.failure_code is None
    assert failed.failure_category == module.FixtureFailureCategory.UNKNOWN


def test_validation_and_database_errors_do_not_copy_details():
    try:
        profile(uid=CANARY)
    except ValidationError as error:
        failed = module.FixtureDiagnostic().failure(error)
        assert failed.failure_category == module.FixtureFailureCategory.VALIDATION_ERROR
        assert failed.failure_code is None
    error = OperationalError(CANARY, {"password": CANARY}, RuntimeError(CANARY))
    failed = module.FixtureDiagnostic().failure(error)
    assert failed.failure_category == module.FixtureFailureCategory.DBAPI_ERROR
    assert failed.failure_code is None


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_gate_c_requires_policy_rejection_and_complete_cleanup_and_keeps_first_cleanup_error(
    worker_fixture, monkeypatch, capsys, cleanup_fails
):
    drill, _, _, args, _ = worker_fixture
    observer = SimpleNamespace(name="observer")
    timer = SimpleNamespace(name="timer", verified=False)
    monkeypatch.setattr(module, "guard_terminal_fixture", lambda *_: (observer, timer))
    calls = []

    def validate(unit):
        assert unit is timer
        calls.append("validate")
        if len(calls) == 1:
            return {"Triggers": observer.name}
        assert ownership.command(["systemctl", "show", timer.name, "--property=Persistent"]) == (
            b"Persistent=no\nPersistent=no\n"
        )
        raise ManagedError(
            Code.POLICY,
            policy_attribution=PolicyAttribution(
                role=PolicyRole.TIMER,
                stage=PolicyStage.SHOW,
                predicate=PolicyPredicate.SHOW_DUPLICATE_PROPERTY,
            ),
        )

    drill.system.validate.side_effect = validate
    if cleanup_fails:

        def close():
            if drill.close.call_count == 1:
                drill.cleanup_failure_stage = CleanupStage.STOP_UNITS
                raise ManagedError(Code.CLEANUP)
            drill.cleanup_failure_stage = CleanupStage.REMOVE_DATABASES
            raise DrillError(Failure.OWNERSHIP)

        drill.close.side_effect = close
    assert module.observer_policy_fixture(args) == int(cleanup_fails)
    assert calls == ["validate", "validate"]
    output = capsys.readouterr().out
    assert "GATE=A RESULT=PASS" in output and "GATE=B RESULT=PASS" in output
    if cleanup_fails:
        assert "GATE=C RESULT=FAIL STAGE=CLEANUP" in output
        assert "CODE=CLEANUP_INCOMPLETE CATEGORY=MANAGED_ERROR" in output
        assert "CLEANUP_STAGE=STOP_UNITS" in output
        assert "CLEANUP_CODE=CLEANUP_INCOMPLETE CLEANUP_CATEGORY=MANAGED_ERROR" in output
        assert "OWNERSHIP_REJECTED" not in output and "REMOVE_DATABASES" not in output
        assert "GATE=C RESULT=PASS" not in output
        assert drill.close.call_count == 2
    else:
        assert "GATE=C RESULT=PASS STAGE=CLEANUP" in output
        assert "OBSERVER_POLICY_FIXTURE=PASS" in output
        drill.close.assert_called_once()


@pytest.mark.parametrize("invalid", ["invocation", "manager_cgroup", "process_cgroup", None])
def test_real_invocation_binding_rejects_foreign_identity_before_recording(monkeypatch, invalid):
    base = profile("worker")
    harness = SystemdHarness(base.run_id, "123")
    unit = SimpleNamespace(role="worker", name=base.unit_name, invocations={})
    cgroup = "/system.slice/" + unit.name
    values = {"MainPID": "123", "InvocationID": "a" * 32, "ControlGroup": cgroup}
    if invalid == "invocation":
        values["InvocationID"] = "INVALID"
    elif invalid == "manager_cgroup":
        values["ControlGroup"] = "/foreign"
    monkeypatch.setattr(harness, "validate", lambda _: values)

    def proc_text(path):
        if path.name == "cgroup":
            return "0::" + ("/foreign" if invalid == "process_cgroup" else cgroup)
        assert path.name == "stat"
        return "123 (worker) " + " ".join(["0"] * 19 + ["456"])

    monkeypatch.setattr(ownership.Path, "read_text", proc_text)
    monkeypatch.setattr(ownership.Path, "stat", lambda _: SimpleNamespace(st_dev=1, st_ino=2))
    if invalid:
        with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
            harness.bind_running(unit)
        assert unit.invocations == {}
    else:
        assert harness.bind_running(unit) is values
        assert unit.invocations == {"a" * 32: (123, 456)}
        assert unit.cgroup_identity == (1, 2) and not unit.empty_verified


@pytest.mark.parametrize("invalid", ["ownership", "stale", None])
def test_startup_qualification_keeps_unknown_degraded_and_rejects_invalid_lease(
    monkeypatch, invalid
):
    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    if invalid == "ownership":
        status.ownership_valid = False
    elif invalid == "stale":
        status.heartbeat_fresh = False
    diagnostic = module.FixtureDiagnostic(stage=module.FixtureStage.WORKER_DEGRADED_QUALIFICATION)
    if invalid:
        with pytest.raises(ManagedError) as caught:
            drill.worker_ready(unit, database, "DEGRADED")
        failed = diagnostic.failure(caught.value)
        assert failed.failure_code == Code.WORKER_DEGRADED
        assert failed.stage == module.FixtureStage.WORKER_DEGRADED_QUALIFICATION
        records.assert_not_called()
    else:
        assert drill.worker_ready(unit, database, "DEGRADED") is status
    assert status.state.value == "DEGRADED"
    assert status.recovery.unknown_order_count == 1 and not status.recovery.safe


@pytest.mark.parametrize("stage", list(module.QualificationStage))
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_internal_qualification_snapshot_survives_cleanup_and_blocks_later_gates(
    worker_fixture, monkeypatch, capsys, stage, cleanup_fails
):
    drill, database, unit, args, _ = worker_fixture
    monkeypatch.setattr(module, "Drill", REAL_DRILL)
    _, _, _, status, _ = running_worker_ready(monkeypatch)
    monkeypatch.setattr(module, "Drill", lambda _: drill)
    drill._worker_ready = lambda *values: REAL_DRILL._worker_ready(drill, *values)
    drill.worker_ready.side_effect = lambda *values: REAL_DRILL.worker_ready(drill, *values)
    drill.system.validate.return_value = {
        "ActiveState": "active",
        "MainPID": "123",
        "InvocationID": "a" * 32,
    }
    drill.system.bind_running.return_value = {"MainPID": "123", "InvocationID": "a" * 32}
    record = LogRecord(
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        level="WARNING",
        environment=status.environment,
        event_type=EventType.RECOVERY_BLOCKED,
        deployment_sha=unit.profile.candidate_sha,
        worker_instance=status.worker_instance,
        generation=status.generation,
        operational_state=WorkerState.DEGRADED,
    )
    envelope = {
        "_PID": "123",
        "_SYSTEMD_UNIT": unit.name,
        "_SYSTEMD_INVOCATION_ID": "a" * 32,
        "MESSAGE": record.model_dump_json(),
    }
    monkeypatch.setattr(module, "journal", REAL_JOURNAL)
    marker = {**envelope, "MESSAGE": "MANAGED_GUARD=ARMED"}
    monkeypatch.setattr(
        module,
        "command",
        Mock(return_value=(json.dumps(marker) + "\n" + json.dumps(envelope)).encode()),
    )
    error = UnlistedError(CANARY)
    error.add_note(CANARY)
    original = module.QualificationDiagnostic.at

    def at(diagnostic, current, *values):
        original(diagnostic, current, *values)
        if current is stage:
            raise error

    if stage is module.QualificationStage.SETTINGS_AND_STORE:
        monkeypatch.setattr(module, "settings", Mock(side_effect=error))
    else:
        monkeypatch.setattr(module.QualificationDiagnostic, "at", at)

    def close():
        # A later diagnostic mutation must not alter the retained primary failure.
        drill.qualification_failure = module.QualificationDiagnostic().failure(KeyError(CANARY))
        if cleanup_fails:
            drill.cleanup_failure_stage = CleanupStage.STOP_UNITS
            raise DrillError(Failure.COMMAND)

    drill.close.side_effect = close
    assert module.observer_policy_fixture(args) == 1
    output = capsys.readouterr().out
    assert "GATE=A RESULT=PASS" in output
    assert "GATE=B RESULT=FAIL STAGE=WORKER_DEGRADED_QUALIFICATION" in output
    assert f"WORKER_QUALIFICATION SUBSTAGE={stage.value}" in output
    assert "CODE=COMMAND_FAILED CATEGORY=UNKNOWN" in output
    assert "GATE=B RESULT=PASS" not in output and "GATE=C RESULT=PASS" not in output
    assert "OBSERVER_POLICY_FIXTURE=PASS" not in output
    if cleanup_fails:
        assert "CLEANUP_STAGE=STOP_UNITS" in output
        assert "CLEANUP_CODE=COMMAND_FAILED CLEANUP_CATEGORY=RECOVERY_DRILL_ERROR" in output
    else:
        assert "CLEANUP_CODE=NONE CLEANUP_CATEGORY=NONE" in output
    assert "CATEGORY=KEY_ERROR" not in output
    assert all(s not in output for s in CANARY.split())
    assert "Traceback" not in output and "a" * 32 not in output
    drill.system.control.assert_not_called()
    drill.close.assert_called_once()
