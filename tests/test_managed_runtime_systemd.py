import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import UUID, uuid4

import pytest

from core.managed_runtime import ownership
from core.managed_runtime.contracts import (
    CleanupStage,
    Code,
    GuardPredicate,
    ManagedError,
    PolicyPredicate,
    PolicyRole,
    PolicyStage,
    ProbeRecord,
    canonical,
    digest,
)
from core.managed_runtime.ownership import (
    Account,
    FailureDetail,
    OwnedPath,
    OwnedUnit,
    SystemdHarness,
    exec_command_status,
)
from core.managed_runtime.systemd import (
    directives,
    exec_argv,
    probe_argv,
    render,
    verify_policy,
    verify_schedule,
)
from core.operations.contracts import EventType, RecoverySummary, WorkerState
from tests.managed_runtime_support import ROOT, profile

TEMPLATE = (ROOT / "deploy/systemd/richman-worker.service.in").read_text()


def command_record(argv: str, *, pid: int = 0, code: str = "(null)", status: str = "0/0") -> str:
    return (
        "{ path="
        + argv.split(" ", 1)[0]
        + " ; argv[]="
        + argv
        + " ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid="
        + str(pid)
        + " ; code="
        + code
        + " ; status="
        + status
        + " }"
    )


def rejection_retry_snapshots(unit, first):
    """Model v255.4 queued-job counters separately from actual probe attempts."""
    current = dict(first)
    result = [dict(current)]
    for count in (1, 2, 3):
        current.update(
            ActiveState="activating", SubState="auto-restart-queued", NRestarts=str(count)
        )
        result.append(dict(current))
        if count == 3:
            current.update(ActiveState="failed", SubState="failed")
            result.append(dict(current))
            break
        invocation = f"{int(first['InvocationID'], 16) + count:032x}"
        pid = exec_command_status(first["ExecStartPre"], probe_argv(unit.profile))[0] + count
        current.update(
            ActiveState="activating",
            SubState="start-pre",
            Result="success",
            InvocationID=invocation,
            ExecStartPre=command_record(probe_argv(unit.profile), pid=pid),
        )
        result.append(dict(current))
        current.update(
            SubState="auto-restart",
            Result="exit-code",
            ExecStartPre=command_record(
                probe_argv(unit.profile), pid=pid, code="exited", status="2"
            ),
        )
        result.append(dict(current))
    return result


@pytest.fixture
def rejected_unit(monkeypatch, tmp_path):
    p = profile("worker")
    h = SystemdHarness(p.run_id, "123")
    content = render(p, worker_template=TEMPLATE)
    unit = OwnedUnit(
        h.pid,
        p.unit_name,
        "worker",
        p,
        OwnedPath(h.pid, tmp_path, 0, 0),
        digest(content.encode()),
        content,
    )
    h.units[unit.name] = unit
    values = {
        "ActiveState": "failed",
        "SubState": "failed",
        "Result": "exit-code",
        "MainPID": "0",
        "ExecMainPID": "0",
        "ExecMainStatus": "0",
        "ExecMainCode": "0",
        "ExecMainStartTimestampMonotonic": "0",
        "InvocationID": "a" * 32,
        "NRestarts": "0",
        "ExecStartPre": command_record(probe_argv(p), pid=123, code="exited", status="2"),
        "ExecStart": command_record(" ".join(exec_argv(p))),
        "Restart": "on-failure",
        "RestartUSec": "5s",
        "RestartPreventExitStatus": "2 3",
        "StartLimitIntervalUSec": "5min",
        "StartLimitBurst": "3",
    }
    monkeypatch.setattr(h, "validate", lambda _: values)
    records = Mock(return_value=[])
    monkeypatch.setattr(h, "records", records)

    def retries(check, **_):
        for snapshot in rejection_retry_snapshots(unit, values):
            values.update(snapshot)
            if check():
                return True
        raise AssertionError("Missing bounded terminal rejection")

    monkeypatch.setattr(ownership, "wait_until", retries)
    return h, unit, values, records


def test_prestart_rejection_requires_probe_exit_and_never_started_main(rejected_unit):
    h, unit, values, records = rejected_unit
    h.rejected_before_main(unit)
    assert records.call_count >= 3
    assert all(call.args == (unit,) for call in records.call_args_list)
    assert values["ExecMainStatus"] == "0"
    values["ExecMainStatus"] = "2"
    values["ExecStartPre"] = command_record(
        probe_argv(unit.profile), pid=123, code="exited", status="0"
    )
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        h.rejected_before_main(unit)


def test_worker_prestart_retries_have_three_witnesses_but_three_queued_jobs(rejected_unit):
    h, unit, values, records = rejected_unit
    values.update(ActiveState="activating", SubState="auto-restart")
    h.rejected_before_main(unit)
    proof = unit.prestart_rejection
    assert proof is not None
    assert proof.attempts[0] == ("a" * 32, 123)
    assert len(proof.attempts) == len({invocation for invocation, _ in proof.attempts}) == 3
    assert proof.attempts[-1] == (proof.invocation_id, proof.probe_pid)
    # The fourth start is queued (NRestarts=3) but rate-limited before a new
    # invocation/probe is acquired. None of the three probes starts the main.
    assert proof.n_restarts == 3 and values["NRestarts"] == "3"
    assert values["ActiveState"] == values["SubState"] == "failed"
    assert not unit.invocations and records.return_value == []


@pytest.mark.parametrize("count", ["1", "2", "3", "4", "", "01", "-1"])
def test_first_rejection_never_accepts_already_retried_or_invalid_counter(rejected_unit, count):
    h, unit, values, _ = rejected_unit
    values["NRestarts"] = count
    with pytest.raises(ManagedError) as failure:
        h.rejected_before_main(unit)
    assert (
        failure.value.integrity_attribution.predicate == GuardPredicate.REJECTION_RESTART_MISMATCH
    )
    assert unit.prestart_rejection is None


@pytest.mark.parametrize(
    "field,value,predicate",
    [
        ("NRestarts", "2", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("NRestarts", "4", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("NRestarts", "1.0", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("InvocationID", "", GuardPredicate.REJECTION_INVOCATION_MISMATCH),
        ("InvocationID", "a" * 32, GuardPredicate.REJECTION_INVOCATION_MISMATCH),
        ("ExecMainPID", "999", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("ExecMainCode", "1", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("ExecMainStartTimestampMonotonic", "1", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("SubState", "running", GuardPredicate.REJECTION_STATE_MISMATCH),
        ("Result", "success", GuardPredicate.REJECTION_RESULT_MISMATCH),
        ("Restart", "always", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("RestartUSec", "1s", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("RestartPreventExitStatus", "", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("StartLimitBurst", "4", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("StartLimitIntervalUSec", "10s", GuardPredicate.REJECTION_RESTART_MISMATCH),
    ],
)
def test_each_retry_requires_bounded_counter_exact_invocation_and_no_main(
    rejected_unit, monkeypatch, field, value, predicate
):
    h, unit, values, _ = rejected_unit

    def retries(check, **_):
        snapshots = rejection_retry_snapshots(unit, values)
        # The second completed probe must have count=1 and a new invocation.
        snapshots[3][field] = value
        for snapshot in snapshots:
            values.update(snapshot)
            if check():
                return True
        raise AssertionError("Unexpected retry acceptance")

    monkeypatch.setattr(ownership, "wait_until", retries)
    with pytest.raises(ManagedError) as failure:
        h.rejected_before_main(unit)
    assert failure.value.integrity_attribution.predicate == predicate
    assert unit.prestart_rejection is None


@pytest.mark.parametrize(
    "mutation", ["probe_exit", "probe_pid", "guard", "sandbox", "reload", "profile", "fragment"]
)
def test_retry_failure_cannot_publish_closeout_proof(
    rejected_unit, monkeypatch, tmp_path, mutation
):
    h, unit, values, records = rejected_unit
    unit.profile = unit.profile.model_copy(update={"state": str(tmp_path)})

    def retries(check, **_):
        snapshots = rejection_retry_snapshots(unit, values)
        for index, snapshot in enumerate(snapshots):
            values.update(snapshot)
            if index == 3:
                if mutation in {"probe_exit", "probe_pid"}:
                    values["ExecStartPre"] = command_record(
                        probe_argv(unit.profile),
                        pid=123 if mutation == "probe_pid" else 124,
                        code="exited",
                        status="3" if mutation == "probe_exit" else "2",
                    )
                elif mutation == "guard":
                    records.return_value = [Mock()]
                elif mutation == "sandbox":
                    (tmp_path / "sandbox-unexpected.json").write_text("unexpected")
                elif mutation == "reload":
                    h.reload_serial += 1
                elif mutation == "profile":
                    unit.profile = unit.profile.model_copy(update={"bundle_sha256": "f" * 64})
                else:
                    unit.sha256 = "f" * 64
            if check():
                return True
        raise AssertionError("Unexpected retry acceptance")

    monkeypatch.setattr(ownership, "wait_until", retries)
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        h.rejected_before_main(unit)
    assert unit.prestart_rejection is None


def test_prestart_retry_deadline_fails_without_cached_exclusion(rejected_unit, monkeypatch):
    h, unit, _, _ = rejected_unit

    def timeout(check, **kwargs):
        assert kwargs == {"timeout": 30}
        assert not check()
        raise ManagedError(Code.TIMEOUT)

    monkeypatch.setattr(ownership, "wait_until", timeout)
    with pytest.raises(ManagedError, match=Code.TIMEOUT.value):
        h.rejected_before_main(unit)
    assert unit.prestart_rejection is None


def test_observer_prestart_rejection_has_no_automatic_retries(rejected_unit, monkeypatch):
    h, unit, values, _ = rejected_unit
    p = profile("observer")
    h.units.clear()
    unit.name, unit.role, unit.profile = p.unit_name, p.role, p
    unit.content = render(p)
    unit.sha256 = digest(unit.content.encode())
    h.units[unit.name] = unit
    values["ExecStart"] = command_record(" ".join(exec_argv(p)))
    values["ExecStartPre"] = command_record(probe_argv(p), pid=123, code="exited", status="2")
    retries = Mock(side_effect=AssertionError("Observer must not retry"))
    monkeypatch.setattr(ownership, "wait_until", retries)
    h.rejected_before_main(unit)
    assert unit.prestart_rejection.n_restarts == 0
    assert unit.prestart_rejection.attempts == (("a" * 32, 123),)
    retries.assert_not_called()


def test_start_observes_worker_rejection_during_restart_delay(rejected_unit):
    import tools.drill_managed_runtime as drill_module

    _, unit, values, _ = rejected_unit
    values.update(ActiveState="activating", SubState="auto-restart")
    drill = drill_module.Drill.__new__(drill_module.Drill)
    drill.system = Mock()
    drill.system.validate.return_value = values
    assert drill.start(unit) == values
    drill.system.bind_running.assert_not_called()


def test_prestart_rejection_guard_closeout_uses_never_started_main_proof(
    rejected_unit, monkeypatch
):
    h, unit, _, _ = rejected_unit
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    h.rejected_before_main(unit)
    assert h.terminal_records(unit, expected_rejection=True) == []


def test_prestart_closeout_survives_later_owned_unit_reload(rejected_unit, monkeypatch):
    h, unit, values, _ = rejected_unit
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    monkeypatch.setattr(ownership, "command", Mock(return_value=b""))
    h.rejected_before_main(unit)
    # systemd 255.4 reload serializes invocation/main status, but not the
    # completed control command's exec_status. A later add() resets it.
    monkeypatch.setattr(h, "owner", lambda: None)
    h.reload()
    values["ExecStartPre"] = command_record(probe_argv(unit.profile))
    assert h.terminal_records(unit, expected_rejection=True) == []


@pytest.mark.parametrize("initial_proof,later_reload", [(False, True), (True, False)])
def test_reset_prestart_status_needs_both_real_proof_and_later_reload(
    rejected_unit, monkeypatch, initial_proof, later_reload
):
    h, unit, values, _ = rejected_unit
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    if initial_proof:
        h.rejected_before_main(unit)
    if later_reload:
        h.reload_serial += 1
    values["ExecStartPre"] = command_record(probe_argv(unit.profile))
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value) as failure:
        h.terminal_records(unit, expected_rejection=True)
    assert failure.value.guard_attribution.predicate == (
        GuardPredicate.PRESTART_EXIT_MISMATCH
        if initial_proof
        else GuardPredicate.PRESTART_PROOF_MISSING
    )


@pytest.mark.parametrize(
    "field,value,predicate",
    [
        ("InvocationID", "b" * 32, GuardPredicate.REJECTION_INVOCATION_MISMATCH),
        ("InvocationID", "", GuardPredicate.REJECTION_INVOCATION_MISMATCH),
        ("InvocationID", "0" * 32, GuardPredicate.REJECTION_INVOCATION_MISMATCH),
        ("NRestarts", "1", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("NRestarts", "", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("Result", "success", GuardPredicate.REJECTION_RESULT_MISMATCH),
        ("ActiveState", "inactive", GuardPredicate.REJECTION_STATE_MISMATCH),
        ("ExecMainPID", "124", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("ExecMainCode", "1", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("ExecMainStartTimestampMonotonic", "1", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("ExecMainStatus", "2", GuardPredicate.EXPECTED_REJECTION_MISMATCH),
        ("ExecMainStatus", "4", GuardPredicate.EXPECTED_REJECTION_MISMATCH),
        ("ExecStart", "malformed", GuardPredicate.MAIN_COMMAND_MISMATCH),
    ],
)
def test_preserved_rejection_proof_cannot_hide_later_execution_or_state_change(
    rejected_unit, monkeypatch, field, value, predicate
):
    h, unit, values, _ = rejected_unit
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    h.rejected_before_main(unit)
    h.reload_serial += 2
    values["ExecStartPre"] = command_record(probe_argv(unit.profile))
    values[field] = value
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value) as failure:
        h.terminal_records(unit, expected_rejection=True)
    assert failure.value.guard_attribution.predicate == predicate


@pytest.mark.parametrize(
    "pid,code,status",
    [(123, "exited", "3"), (124, "exited", "2"), (0, "exited", "2"), (0, "(null)", "0")],
)
def test_reload_closeout_only_accepts_exact_preserved_exit_or_exact_reset_tuple(
    rejected_unit, monkeypatch, pid, code, status
):
    h, unit, values, _ = rejected_unit
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    h.rejected_before_main(unit)
    h.reload_serial += 1
    values["ExecStartPre"] = command_record(
        probe_argv(unit.profile), pid=pid, code=code, status=status
    )
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value) as failure:
        h.terminal_records(unit, expected_rejection=True)
    assert failure.value.guard_attribution.predicate == GuardPredicate.PRESTART_EXIT_MISMATCH


@pytest.mark.parametrize("changed", ["profile", "fragment", "tracked_main"])
def test_cached_rejection_is_bound_to_exact_profile_fragment_and_no_main(
    rejected_unit, monkeypatch, changed
):
    h, unit, _, _ = rejected_unit
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    h.rejected_before_main(unit)
    if changed == "profile":
        unit.profile = unit.profile.model_copy(update={"bundle_sha256": "f" * 64})
    elif changed == "fragment":
        unit.sha256 = "f" * 64
    else:
        unit.invocations["a" * 32] = (124, 1)
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value) as failure:
        h.terminal_records(unit, expected_rejection=True)
    assert failure.value.guard_attribution.predicate == (
        GuardPredicate.MAIN_EXECUTION_OBSERVED
        if changed == "tracked_main"
        else GuardPredicate.REJECTION_IDENTITY_MISMATCH
    )


@pytest.mark.parametrize("action", ["start", "restart", "stop"])
def test_owned_start_and_restart_invalidate_previous_rejection_proof(
    rejected_unit, monkeypatch, action
):
    h, unit, _, _ = rejected_unit
    h.rejected_before_main(unit)
    proof = unit.prestart_rejection
    monkeypatch.setattr(ownership, "command", Mock(return_value=b""))
    h.control(action, unit)
    assert unit.prestart_rejection == (proof if action == "stop" else None)


def test_failed_reload_cannot_authorize_reset_status(rejected_unit, monkeypatch):
    h, unit, values, _ = rejected_unit
    h.rejected_before_main(unit)
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    monkeypatch.setattr(ownership, "command", Mock(side_effect=ManagedError(Code.COMMAND)))
    with pytest.raises(ManagedError, match=Code.COMMAND.value):
        h.reload()
    assert h.reload_serial == 0
    values["ExecStartPre"] = command_record(probe_argv(unit.profile))
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value):
        h.terminal_records(unit, expected_rejection=True)


def test_cached_rejection_cannot_bypass_current_ownership_failure(rejected_unit, monkeypatch):
    h, unit, _, _ = rejected_unit
    h.rejected_before_main(unit)
    primary = ManagedError(Code.OWNERSHIP)
    monkeypatch.setattr(h, "validate", Mock(side_effect=primary))
    with pytest.raises(ManagedError) as failure:
        h.terminal_records(unit, expected_rejection=True)
    assert failure.value is primary


@pytest.mark.parametrize(
    "field,value,predicate",
    [
        ("Result", "signal", GuardPredicate.REJECTION_RESULT_MISMATCH),
        ("ExecMainPID", "123", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("ExecMainStartTimestampMonotonic", "1", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("ExecStartPre", "malformed", GuardPredicate.PRESTART_COMMAND_MISMATCH),
    ],
)
def test_prestart_guard_exclusion_requires_complete_never_started_proof(
    rejected_unit, monkeypatch, field, value, predicate
):
    from core.managed_runtime.contracts import GuardStage

    h, unit, values, _ = rejected_unit
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    values[field] = value
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value) as rejected:
        h.terminal_records(unit, expected_rejection=True)
    assert rejected.value.guard_attribution.predicate == predicate
    assert rejected.value.guard_attribution.stage == GuardStage.EXPECTED_REJECTION


@pytest.mark.parametrize("ownership_failure", [False, True])
def test_prestart_closeout_preserves_first_verifier_failure(
    rejected_unit, monkeypatch, ownership_failure
):
    from core.managed_runtime.contracts import (
        GuardAttribution,
        GuardPredicate,
        GuardRole,
        GuardStage,
        GuardUnitLabel,
    )

    h, unit, _, _ = rejected_unit
    detail = GuardAttribution(
        unit_label=GuardUnitLabel.CONFIG,
        role=GuardRole.WORKER,
        stage=GuardStage.RECORDS,
        predicate=GuardPredicate.GUARD_PUBLICATION_INCOMPLETE,
    )
    primary = (
        ManagedError(Code.OWNERSHIP)
        if ownership_failure
        else ManagedError(Code.GUARD_MISSING, guard_attribution=detail)
    )
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    monkeypatch.setattr(h, "rejected_before_main", Mock(side_effect=primary))
    with pytest.raises(ManagedError) as rejected:
        h.terminal_records(unit, expected_rejection=True)
    assert rejected.value is primary


@pytest.mark.parametrize(
    "field,value",
    [
        ("ActiveState", "inactive"),
        ("Result", "signal"),
        ("MainPID", "123"),
        ("ExecMainPID", "123"),
        ("ExecMainStartTimestampMonotonic", "1"),
    ],
)
def test_prestart_rejection_requires_terminal_failure_and_no_main(rejected_unit, field, value):
    h, unit, values, _ = rejected_unit
    values[field] = value
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        h.rejected_before_main(unit)


@pytest.mark.parametrize("status", ["0", "1", "3", "4", "203/EXEC"])
def test_prestart_rejection_rejects_wrong_status(rejected_unit, status):
    h, unit, values, _ = rejected_unit
    values["ExecStartPre"] = command_record(
        probe_argv(unit.profile), pid=123, code="exited", status=status
    )
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        h.rejected_before_main(unit)


def test_prestart_rejection_rejects_main_command_and_guard_record(rejected_unit):
    h, unit, values, records = rejected_unit
    values["ExecStart"] = command_record(" ".join(exec_argv(unit.profile)), pid=124)
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        h.rejected_before_main(unit)
    values["ExecStart"] = command_record(" ".join(exec_argv(unit.profile)))
    records.return_value = [Mock()]
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        h.rejected_before_main(unit)


@pytest.mark.parametrize(
    "value",
    [
        lambda argv: command_record(
            argv.replace("core.managed_runtime.probe", "other.probe"),
            pid=123,
            code="exited",
            status="2",
        ),
        lambda argv: (
            command_record(argv, pid=123, code="exited", status="2") + " " + command_record(argv)
        ),
        lambda argv: command_record(argv, pid=123, code="exited", status="2").replace(
            "ignore_errors=no", "ignore_errors=yes"
        ),
    ],
)
def test_prestart_command_requires_exact_owned_probe(rejected_unit, value):
    h, unit, values, _ = rejected_unit
    values["ExecStartPre"] = value(probe_argv(unit.profile))
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        h.rejected_before_main(unit)


def test_successful_prestart_and_main_command_records_are_distinct(rejected_unit):
    h, unit, values, _ = rejected_unit
    values["ExecStartPre"] = command_record(
        probe_argv(unit.profile), pid=123, code="exited", status="0"
    )
    values["ExecStart"] = command_record(" ".join(exec_argv(unit.profile)), pid=124)
    assert exec_command_status(values["ExecStartPre"], probe_argv(unit.profile)) == (
        123,
        "exited",
        "0",
    )
    assert exec_command_status(values["ExecStart"], " ".join(exec_argv(unit.profile)))[0] == 124
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        h.rejected_before_main(unit)


@pytest.mark.parametrize("mutation", ["config", "secret", "path", "identity"])
@pytest.mark.parametrize(
    "occupied_table", [None, "worker_leases", "worker_progress", "worker_audit"]
)
def test_expected_rejection_checks_no_scope_side_effects(
    rejected_unit, monkeypatch, tmp_path, mutation, occupied_table
):
    import tools.drill_managed_runtime as drill_module

    h, unit, values, _ = rejected_unit
    env = tmp_path / "worker.env"
    env.write_text("TRADING_ENABLED=false\n")
    state = tmp_path / "state"
    state.mkdir()
    p = unit.profile.model_copy(update={"environment_file": str(env), "state": str(state)})
    unit.profile = p
    drill = drill_module.Drill.__new__(drill_module.Drill)
    drill.system = Mock()
    drill.system.validate.return_value = values
    drill.system.rejected_before_main.side_effect = lambda _: h.rejected_before_main(unit)
    drill.add = Mock(return_value=unit)
    drill.start = Mock()
    drill.case = Mock()
    drill.expected_rejections = set()
    db = MagicMock()
    connection = db.engine.connect.return_value.__enter__.return_value

    def query(statement):
        table = str(statement).split(" ", 2)[1].split(".", 2)[1]
        result = Mock()
        result.first.return_value = object() if table == occupied_table else None
        return result

    connection.execute.side_effect = query
    monkeypatch.setattr(drill_module, "wait_until", lambda check: check())
    if occupied_table:
        with pytest.raises(ManagedError, match=Code.AUTHORITY.value):
            drill.reject(mutation.upper() + "_REJECTION", p, db, mutation)
        drill.case.assert_not_called()
    else:
        drill.reject(mutation.upper() + "_REJECTION", p, db, mutation)
        assert connection.execute.call_count == 3
        drill.case.assert_called_once_with(mutation.upper() + "_REJECTION", "REJECTED", exit_code=2)


@pytest.fixture
def environment_writer(tmp_path, monkeypatch):
    p = profile()
    harness = SystemdHarness(p.run_id, "123")
    harness.root = p.root
    monkeypatch.setattr(harness, "validate_account", lambda: Account(harness.pid, p.uid, p.gid))
    monkeypatch.setattr(harness, "mkdir", lambda *args, **kwargs: None)

    def create_file(path, data, mode):
        output = tmp_path / path.name
        output.write_bytes(data)
        return output

    monkeypatch.setattr(harness, "create_file", create_file)
    return p, harness, tmp_path


def test_canonical_database_url_generates_environment_file(environment_writer):
    p, harness, output = environment_writer
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    harness.provision_profile(p, url)
    content = (output / Path(p.environment_file).name).read_text()
    assert f"DATABASE_URL={url}\n" in content
    assert "\nLD_PRELOAD=" not in content


@pytest.mark.parametrize("suffix", ["\nLD_PRELOAD=/tmp/x", "\r", " ", "'", '"', "\\"])
def test_environment_file_rejects_url_injection(environment_writer, suffix):
    p, harness, output = environment_writer
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    with pytest.raises(ManagedError, match=Code.CONFIG.value):
        harness.provision_profile(p, url + suffix)
    assert not (output / Path(p.environment_file).name).exists()


@pytest.mark.parametrize(
    "unsafe", ["bad value", "bad\nLD_PRELOAD=/tmp/x", 'bad"value', "bad\\value"]
)
def test_environment_file_keeps_simple_value_guard(environment_writer, unsafe):
    p, harness, output = environment_writer
    p = p.model_copy(update={"host_reference": unsafe})
    url = f"postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/{p.database_name}"
    with pytest.raises(ManagedError, match=Code.CONFIG.value):
        harness.provision_profile(p, url)
    assert not (output / Path(p.environment_file).name).exists()


def test_frozen_worker_policy_and_managed_dispatch():
    p = profile("worker")
    text = render(p, worker_template=TEMPLATE)
    service = directives(text, "Service")
    assert service["ExecStart"] == " ".join(exec_argv(p))
    assert service["WorkingDirectory"] == p.working_directory
    assert service["User"] == service["Group"] == "richman-worker"
    assert service["RestartPreventExitStatus"] == "2 3"
    assert service["KillMode"] == "control-group" and service["TimeoutStopSec"] == "60s"
    assert service["ProtectSystem"] == "strict" and service["IPAddressDeny"] == "any"
    assert service["ReadWritePaths"] == p.state
    assert service["UnsetEnvironment"] == "SGX_AESM_ADDR"
    assert text.count("UnsetEnvironment=SGX_AESM_ADDR\n") == 1
    assert "PassEnvironment" not in service
    assert "SGX_AESM_ADDR=" not in text
    assert "richman-worker run" in TEMPLATE
    assert "UnsetEnvironment" not in TEMPLATE
    verify_policy(text, p, worker_template=TEMPLATE)


@pytest.mark.parametrize("role", ["worker", "observer"])
def test_managed_service_enforces_syscall_and_probe_policy(role):
    p = profile(role)
    service = directives(render(p, worker_template=TEMPLATE), "Service")
    assert service["SystemCallArchitectures"] == "native"
    assert service["SystemCallFilter"] == (
        "~bind listen io_uring_setup io_uring_enter io_uring_register"
    )
    assert "connect" not in service["SystemCallFilter"]
    assert service["SystemCallErrorNumber"] == "EPERM"
    assert service["ExecStartPre"] == probe_argv(p)
    assert service["ExecStart"].startswith(p.release + "/venv/bin/python ")
    for key, expected in (
        ("SocketBindDeny", "any"),
        ("IPAddressDeny", "any"),
        ("IPAddressAllow", "localhost"),
        ("RestrictAddressFamilies", "AF_UNIX AF_INET AF_INET6"),
        ("NoNewPrivileges", "true"),
        ("ProtectSystem", "strict"),
        ("ProtectHome", "true"),
    ):
        assert service[key] == expected


@pytest.mark.parametrize("role", ["worker", "observer"])
@pytest.mark.parametrize(
    "old,new",
    [
        ("SystemCallArchitectures=native", "SystemCallArchitectures=all"),
        (
            "SystemCallFilter=~bind listen io_uring_setup io_uring_enter io_uring_register",
            "SystemCallFilter=~bind",
        ),
        ("SystemCallErrorNumber=EPERM", "SystemCallErrorNumber=EACCES"),
        ("ExecStartPre=", "ExecStartPre=-"),
    ],
)
def test_seccomp_or_prestart_mutation_is_rejected(role, old, new):
    p = profile(role)
    value = render(p, worker_template=TEMPLATE)
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        verify_policy(value.replace(old, new), p, worker_template=TEMPLATE)


def test_legacy_phase12b1_worker_template_is_frozen():
    template = ROOT / "deploy/systemd/richman-worker.service.in"
    assert sha256(template.read_text(encoding="utf-8").encode()).hexdigest() == (
        "6172c294c19a635ed21b774b55d93986164be977af22332f4fa56c41f6eed2ec"
    )


def test_degraded_is_not_masked_and_timer_uses_completion_interval():
    p = profile()
    service_text = render(p)
    service = directives(service_text, "Service")
    timer_text = render(p, timer=True)
    timer = directives(timer_text, "Timer")
    assert service["UnsetEnvironment"] == "SGX_AESM_ADDR"
    assert service_text.count("UnsetEnvironment=SGX_AESM_ADDR\n") == 1
    assert "PassEnvironment" not in service
    assert "SGX_AESM_ADDR=" not in service_text
    assert "UnsetEnvironment" not in timer_text
    verify_policy(service_text, p)
    verify_policy(timer_text, p, timer=True)
    assert "SuccessExitStatus" not in service
    assert service["Restart"] == "no" and service["RemainAfterExit"] == "no"
    assert service["TimeoutStartSec"] == "30s"
    assert "Requires=" not in render(p) and "BindsTo=" not in render(p)
    assert timer == dict(
        OnActiveSec="0",
        OnUnitInactiveSec="5s",
        AccuracySec="100ms",
        RandomizedDelaySec="0",
        Persistent="false",
        Unit=p.unit_name,
    )
    assert "OnCalendar" not in timer and "OnUnitActiveSec" not in timer


@pytest.fixture
def effective_observer_timer(monkeypatch, tmp_path):
    p = profile("observer")
    h = SystemdHarness(p.run_id, "123")
    fragment = OwnedPath(h.pid, tmp_path / "owned", 0, 0)
    observer_text = render(p)
    timer_text = render(p, timer=True)
    observer = OwnedUnit(
        h.pid, p.unit_name, "observer", p, fragment, digest(observer_text.encode()), observer_text
    )
    timer = OwnedUnit(
        h.pid,
        p.unit_name.removesuffix(".service") + ".timer",
        "timer",
        p,
        fragment,
        digest(timer_text.encode()),
        timer_text,
    )
    expected = directives(observer_text, "Service")
    values = {
        **expected,
        "ProtectHome": "yes",
        "NoNewPrivileges": "yes",
        "ExecStartPre": command_record(expected["ExecStartPre"]),
        "ExecStart": command_record(expected["ExecStart"]),
        "UMask": "0077",
        "KillSignal": "15",
        "EnvironmentFiles": f"{p.environment_file} (ignore_errors=no)",
        "SuccessExitStatus": "",
        "RemainAfterExit": "no",
        "TimeoutStartUSec": "30s",
        "TimeoutStopUSec": "5s",
    }
    timer_values = {
        "Triggers": p.unit_name,
        "Persistent": "no",
        "RandomizedDelayUSec": "0",
    }
    monkeypatch.setattr(h, "validate_identity", lambda unit: {})
    monkeypatch.setattr(
        h, "show_name", lambda name, **_: timer_values if name == timer.name else values
    )
    return h, observer, timer, values, timer_values


def test_effective_observer_and_timer_policy_pass(effective_observer_timer):
    h, observer, timer, _, _ = effective_observer_timer
    h.validate(observer)
    h.validate(timer)
    assert observer.verified and timer.verified


@pytest.mark.parametrize(
    ("property_name", "predicate"),
    [
        ("Triggers", PolicyPredicate.TRIGGERS),
        ("Persistent", PolicyPredicate.PERSISTENT),
        ("RandomizedDelayUSec", PolicyPredicate.RANDOMIZED_DELAY_USEC),
    ],
)
def test_effective_timer_rejects_exact_wrong_predicate(
    effective_observer_timer, property_name, predicate
):
    h, _, timer, _, values = effective_observer_timer
    values[property_name] = "wrong"
    with pytest.raises(ManagedError, match=Code.POLICY.value) as rejected:
        h.validate(timer)
    detail = rejected.value.policy_attribution
    assert (detail.role, detail.stage, detail.predicate, detail.code) == (
        PolicyRole.TIMER,
        PolicyStage.EFFECTIVE,
        predicate,
        Code.POLICY,
    )
    assert not timer.verified


def test_effective_observer_rejects_exact_wrong_service_policy(effective_observer_timer):
    h, observer, _, values, _ = effective_observer_timer
    values["ProtectSystem"] = "full"
    with pytest.raises(ManagedError, match=Code.POLICY.value) as rejected:
        h.validate(observer)
    detail = rejected.value.policy_attribution
    assert (detail.role, detail.stage, detail.predicate, detail.code) == (
        PolicyRole.OBSERVER,
        PolicyStage.EFFECTIVE,
        PolicyPredicate.PROTECT_SYSTEM,
        Code.POLICY,
    )
    assert not observer.verified


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("OnUnitInactiveSec=5s", "OnUnitInactiveSec=1s"),
        ("AccuracySec=100ms", "AccuracySec=1s"),
        ("RandomizedDelaySec=0", "RandomizedDelaySec=1s"),
        ("Unit=", "Unit=foreign-"),
    ],
)
def test_static_timer_settings_reject_exact_mutation(old, new):
    p = profile("observer")
    with pytest.raises(ManagedError, match=Code.POLICY.value) as rejected:
        verify_policy(render(p, timer=True).replace(old, new), p, timer=True)
    detail = rejected.value.policy_attribution
    assert (detail.role, detail.stage, detail.predicate) == (
        PolicyRole.TIMER,
        PolicyStage.STATIC,
        PolicyPredicate.RENDER_MATCH,
    )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda s: s + "SuccessExitStatus=1\n",
        lambda s: s.replace("User=richman-worker", "User=root"),
        lambda s: s.replace("ProtectSystem=strict", "ProtectSystem=false"),
        lambda s: s.replace("Restart=no", "Restart=always"),
        lambda s: s.replace("KillMode=control-group", "KillMode=process"),
        lambda s: s.replace("TimeoutStartSec=30s", "TimeoutStartSec=infinity"),
        lambda s: s.replace("EnvironmentFile=", "EnvironmentFile=-"),
        lambda s: s + "ExecStart=/bin/sh -c arbitrary\n",
    ],
)
def test_unsafe_units_rejected(mutation):
    p = profile()
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        verify_policy(mutation(render(p)), p)


@pytest.mark.parametrize("role", ["worker", "observer"])
@pytest.mark.parametrize(
    "mutation",
    [
        lambda s: s.replace("UnsetEnvironment=SGX_AESM_ADDR\n", ""),
        lambda s: s.replace("UnsetEnvironment=SGX_AESM_ADDR", "UnsetEnvironment=*"),
        lambda s: s.replace(
            "UnsetEnvironment=SGX_AESM_ADDR", "UnsetEnvironment=SGX_AESM_ADDR OTHER"
        ),
        lambda s: s + "PassEnvironment=SGX_AESM_ADDR\n",
        lambda s: s + "Environment=SGX_AESM_ADDR=bad\n",
    ],
)
def test_managed_service_requires_exact_sgx_sanitization(role, mutation):
    p = profile(role)
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        verify_policy(mutation(render(p, worker_template=TEMPLATE)), p, worker_template=TEMPLATE)


def test_unchecked_interval_cannot_bypass_renderer():
    with pytest.raises(ValueError):
        render(profile().model_copy(update={"interval_seconds": 0}), timer=True)


def test_cadence_tolerance_and_slow_completion():
    verify_schedule([0, 13_000_000, 22_000_000], [8_000_000, 14_000_000, 23_000_000], 5)
    for starts, ends in (
        ([0, 4_000_000], [1_000_000, 5_000_000]),
        ([0, 12_000_001], [1_000_000, 13_000_000]),
        ([0, 6_000_000], [1_000_000, 5_000_000]),
    ):
        with pytest.raises(ManagedError):
            verify_schedule(starts, ends, 5)


def test_missing_actual_linux_fails_preflight(monkeypatch):
    monkeypatch.setattr(ownership.sys, "platform", "win32")
    with pytest.raises(ManagedError, match=Code.SYSTEMD.value):
        ownership.preflight()


@pytest.fixture
def sandbox_probe(monkeypatch):
    p = profile("worker")
    harness = SystemdHarness(p.run_id, "123")
    harness.test_unit = SimpleNamespace(
        name=p.unit_name,
        profile=p,
        role="worker",
        content=render(p, worker_template=TEMPLATE),
        verified=True,
    )
    monkeypatch.setattr(
        harness,
        "bind_running",
        lambda _: {
            "ControlGroup": "/system.slice/owned.service",
            "MainPID": "123",
            "InvocationID": "a" * 32,
        },
    )
    monkeypatch.setattr(ownership, "bpftool_path", lambda: "/usr/lib/linux-tools/test/bpftool")
    query = Mock()
    monkeypatch.setattr(ownership, "command", query)
    monkeypatch.setattr(Path, "read_text", lambda *_: "NoNewPrivs:\t1\nSeccomp:\t2")
    monkeypatch.setattr(
        harness,
        "probe_record",
        lambda *_: ProbeRecord(
            invocation_id="a" * 32,
            profile_sha256=digest(canonical(p)),
            ipv4_bind_denied=True,
            ipv6_bind_denied=True,
            listen_denied=True,
            postgres_connected=True,
            unix_ipc_succeeded=True,
        ),
    )
    return harness, query


def test_sandbox_bpf_query_failure_has_bounded_code(sandbox_probe):
    harness, query = sandbox_probe
    query.side_effect = ManagedError(Code.COMMAND)
    with pytest.raises(ManagedError) as rejected:
        harness.sandbox(harness.test_unit)
    assert rejected.value.code == Code.SYSTEMD_BPF_QUERY_FAILED
    assert str(rejected.value) == Code.SYSTEMD_BPF_QUERY_FAILED.value
    assert rejected.value.observed_bpf_attach_types == ()
    assert query.call_args.args[0][-1] == "effective"


def test_sandbox_bpf_query_failure_does_not_expose_command_diagnostic(sandbox_probe, capsys):
    harness, query = sandbox_probe
    query.side_effect = OSError("raw bpftool stderr and secret kernel metadata")
    with pytest.raises(ManagedError) as rejected:
        harness.sandbox(harness.test_unit)
    assert rejected.value.code == Code.SYSTEMD_BPF_QUERY_FAILED
    assert str(rejected.value) == Code.SYSTEMD_BPF_QUERY_FAILED.value
    assert rejected.value.observed_bpf_attach_types == ()
    assert capsys.readouterr() == ("", "")


def test_sandbox_bpftool_lookup_failure_has_bounded_code(sandbox_probe, monkeypatch):
    harness, query = sandbox_probe

    def unavailable():
        raise ManagedError(Code.SYSTEMD)

    monkeypatch.setattr(ownership, "bpftool_path", unavailable)
    with pytest.raises(ManagedError) as rejected:
        harness.sandbox(harness.test_unit)
    assert rejected.value.code == Code.SYSTEMD_BPF_QUERY_FAILED
    query.assert_not_called()


@pytest.mark.parametrize(
    "raw",
    [
        b"{",
        b"{}",
        b"[1]",
        b'[{"attach_type":[]}]',
        b'[{"attach_type":"bind/4"}]',
        b'[{"attach_type":"ingress"},{"attach_type":"bind/4"}]',
        json.dumps([{"attach_type": "x" * 65}]).encode(),
        json.dumps([{"attach_type": "ingress"}] * 65).encode(),
    ],
)
def test_sandbox_bpf_result_rejection_has_bounded_code(sandbox_probe, raw):
    harness, query = sandbox_probe
    query.return_value = raw
    with pytest.raises(ManagedError) as rejected:
        harness.sandbox(harness.test_unit)
    assert rejected.value.code == Code.SYSTEMD_BPF_RESULT_REJECTED
    assert str(rejected.value) == Code.SYSTEMD_BPF_RESULT_REJECTED.value
    assert rejected.value.observed_bpf_attach_types == ()


@pytest.mark.parametrize(
    ("missing", "expected"),
    [
        ("ingress", Code.SYSTEMD_BPF_INGRESS_MISSING),
        ("egress", Code.SYSTEMD_BPF_EGRESS_MISSING),
    ],
)
def test_sandbox_bpf_missing_attachment_is_attributed(sandbox_probe, missing, expected):
    harness, query = sandbox_probe
    query.return_value = json.dumps(
        [
            {"attach_type": name}
            for name in ("ingress", "egress", "bind4", "bind6")
            if name != missing
        ]
    ).encode()
    with pytest.raises(ManagedError) as rejected:
        harness.sandbox(harness.test_unit)
    assert rejected.value.code == expected
    assert str(rejected.value) == expected.value
    assert rejected.value.observed_bpf_attach_types == tuple(
        sorted({"ingress", "egress", "bind4", "bind6"} - {missing})
    )


def test_sandbox_bpf_names_are_sorted_deduplicated_and_bounded(sandbox_probe):
    harness, query = sandbox_probe
    names = ["ingress", "egress", "bind6", "bind6"] + [f"a_{n:02}" for n in range(40)]
    query.return_value = json.dumps([{"attach_type": name} for name in names]).encode()
    with pytest.raises(ManagedError) as rejected:
        harness.sandbox(harness.test_unit)
    assert rejected.value.code == Code.SYSTEMD_BPF_RESULT_REJECTED
    assert rejected.value.observed_bpf_attach_types == ()


@pytest.mark.parametrize(
    "names", [("ingress", "egress"), ("cgroup_inet_ingress", "cgroup_inet_egress")]
)
def test_missing_bind_hooks_require_probe_and_record_absence(sandbox_probe, names, monkeypatch):
    harness, query = sandbox_probe
    query.return_value = json.dumps([{"attach_type": name} for name in names]).encode()
    observation = harness.sandbox(harness.test_unit)
    assert observation.observed_bpf_attach_types == tuple(sorted(names))
    assert not observation.bind4_observed and not observation.bind6_observed
    monkeypatch.setattr(
        harness,
        "probe_record",
        lambda *_: ProbeRecord(
            invocation_id="a" * 32,
            profile_sha256="a" * 64,
            ipv4_bind_denied=False,
            ipv6_bind_denied=True,
            listen_denied=True,
            postgres_connected=True,
            unix_ipc_succeeded=True,
        ),
    )
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        harness.sandbox(harness.test_unit)


def test_present_bind_hooks_are_recorded_as_additional_evidence(sandbox_probe):
    harness, query = sandbox_probe
    query.return_value = json.dumps(
        [{"attach_type": name} for name in ("ingress", "egress", "bind4", "bind6")]
    ).encode()
    observation = harness.sandbox(harness.test_unit)
    assert observation.bind4_observed and observation.bind6_observed
    assert observation.observed_bpf_attach_types == ("bind4", "bind6", "egress", "ingress")


@pytest.mark.parametrize(
    "names",
    [
        ("ingress", "egress", "bind4", "bind6"),
        ("cgroup_inet_ingress", "cgroup_inet_egress", "cgroup_inet4_bind", "cgroup_inet6_bind"),
    ],
)
def test_sandbox_bpf_attachments_still_require_no_new_privs(sandbox_probe, monkeypatch, names):
    harness, query = sandbox_probe
    query.return_value = json.dumps([{"attach_type": name} for name in names]).encode()
    harness.sandbox(harness.test_unit)
    monkeypatch.setattr(Path, "read_text", lambda *_: "NoNewPrivs:\t0")
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        harness.sandbox(harness.test_unit)


def test_foreign_and_copied_capabilities_fail_before_control(tmp_path, monkeypatch):
    h = SystemdHarness(profile().run_id, "123")
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "validate_account", lambda: None)
    execute = Mock(side_effect=AssertionError("Unowned commands must never execute"))
    monkeypatch.setattr(ownership, "command", execute)
    path = tmp_path / "owned"
    path.write_bytes(b"owned")
    cap = h.remember(path)
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.validate_path(replace(cap))
    p = profile()
    unit = OwnedUnit(h.pid, p.unit_name, "observer", p, cap, digest(b"owned"), "owned")
    h.units[unit.name] = unit
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.control("stop", replace(unit))
    unit.pid = -1
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.control("stop", unit)
    execute.assert_not_called()


def test_replaced_directory_cannot_be_deleted(tmp_path, monkeypatch):
    h = SystemdHarness(profile().run_id, "123")
    monkeypatch.setattr(h, "owner", lambda: None)
    path = tmp_path / "owned"
    path.mkdir()
    cap = h.remember(path)
    path.rename(tmp_path / "old")
    path.mkdir()
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.validate_path(cap)
    assert (tmp_path / "old").exists() and path.exists()


def test_cleanup_orders_units_before_database_work(tmp_path, monkeypatch):
    from tools.drill_managed_runtime import Drill

    h = SystemdHarness(profile().run_id, "123")
    monkeypatch.setattr(h, "owner", lambda: None)
    phases = []
    units = []
    for role in ("worker", "timer", "observer"):
        p = profile("worker" if role == "worker" else "observer")
        name = p.unit_name.replace(".service", ".timer") if role == "timer" else p.unit_name
        cap = OwnedPath(os.getpid(), tmp_path / name, 0, 0)
        units.append(OwnedUnit(h.pid, name, role, p, cap, "a" * 64, ""))
    h.units = {u.name: u for u in units}
    monkeypatch.setattr(h, "validate_identity", lambda u: {"ActiveState": "inactive"})
    monkeypatch.setattr(h, "empty_cgroup", lambda u: phases.append("empty:" + u.role))
    roles = {u.name: u.role for u in units}
    monkeypatch.setattr(
        ownership, "command", lambda argv, **_: phases.append(argv[1] + ":" + roles[argv[2]])
    )
    h.stop_all()
    assert phases[:3] == ["stop:timer", "stop:observer", "stop:worker"]
    assert all(p.startswith("empty:") for p in phases[3:])
    # A cleanup failure never advances into DB deletion.
    fake = Mock()
    fake.system.stop_all.side_effect = ManagedError(Code.CLEANUP)
    with pytest.raises(ManagedError):
        Drill.close(fake)
    assert fake.cleanup_failure_stage == CleanupStage.STOP_UNITS
    fake.pg.close.assert_not_called()


def test_policy_rejection_still_cleans_exact_registered_unit(tmp_path, monkeypatch):
    p = profile("observer")
    h = SystemdHarness(p.run_id, "123")
    fragment_path = tmp_path / "owned.service"
    fragment_path.write_text("owned")
    cap = OwnedPath(h.pid, fragment_path, 0, 0)
    unit = OwnedUnit(h.pid, p.unit_name, "observer", p, cap, digest(b"owned"), "owned")
    h.units[unit.name] = unit
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "validate_identity", lambda owned: {"ActiveState": "inactive"})
    monkeypatch.setattr(h, "validate_path", lambda owned: None)
    monkeypatch.setattr(h, "show_name", lambda *_args, **_kwargs: {"LoadState": "not-found"})
    monkeypatch.setattr(h, "validate", Mock(side_effect=ManagedError(Code.POLICY)))
    actions = []
    monkeypatch.setattr(ownership, "command", lambda argv, **_: actions.append(tuple(argv)))
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        h.validate(unit)
    h.stop_all()
    h.remove()
    assert not fragment_path.exists()
    assert actions == [
        ("systemctl", "stop", unit.name),
        ("systemctl", "daemon-reload"),
    ]
    assert not unit.verified


def test_cleanup_refuses_foreign_registered_unit_before_commands(monkeypatch):
    p = profile("observer")
    h = SystemdHarness(p.run_id, "123")
    h.units[p.unit_name] = OwnedUnit(
        h.pid,
        p.unit_name,
        "observer",
        p,
        OwnedPath(h.pid, Path("/tmp/foreign"), 0, 0),
        digest(b"owned"),
        "owned",
    )
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "validate_account", lambda: None)
    execute = Mock(side_effect=AssertionError("foreign unit command"))
    monkeypatch.setattr(ownership, "command", execute)
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.stop_all()
    execute.assert_not_called()


def test_first_worker_terminal_failure_is_not_timeout(monkeypatch):
    import tools.drill_managed_runtime as drill_module

    drill = drill_module.Drill.__new__(drill_module.Drill)
    drill.system = Mock()
    drill.system.validate.return_value = {"ActiveState": "failed", "MainPID": "0"}
    drill.system.failure_detail.return_value = FailureDetail(Code.CONFIG_ENV_KEYS, ("LC_CTYPE",))
    store = Mock()
    monkeypatch.setattr(drill_module, "OperationsStore", lambda *_: store)
    monkeypatch.setattr(drill_module, "settings", lambda *_: None)
    monkeypatch.setattr(drill_module, "wait_until", lambda check, **_: check())
    with pytest.raises(ManagedError, match=Code.CONFIG_ENV_KEYS.value):
        drill.worker_ready(Mock(profile=profile("worker")), Mock(engine=Mock()), "READY")
    assert drill.unexpected_env_keys == ("LC_CTYPE",)
    store.status.assert_not_called()


@pytest.mark.parametrize(
    ("state", "complete", "expected"),
    [
        ("DEGRADED", True, Code.WORKER_RECOVERY),
        ("DEGRADED", False, Code.WORKER_DEGRADED),
        ("STARTING", False, Code.TIMEOUT),
        ("READY", True, Code.OWNERSHIP),
    ],
)
def test_first_worker_running_state_classification(monkeypatch, state, complete, expected):
    import tools.drill_managed_runtime as drill_module

    drill = drill_module.Drill.__new__(drill_module.Drill)
    drill.system = Mock()
    drill.system.validate.return_value = {"ActiveState": "active", "MainPID": "123"}
    status = SimpleNamespace(
        state=SimpleNamespace(value=state),
        recovery=SimpleNamespace(complete=complete),
        ownership_valid=False,
        heartbeat_fresh=False,
    )
    store = Mock()
    store.status.return_value = status
    monkeypatch.setattr(drill_module, "OperationsStore", lambda *_: store)
    monkeypatch.setattr(drill_module, "settings", lambda *_: None)

    def pending(check, **_):
        check()
        raise ManagedError(Code.TIMEOUT)

    monkeypatch.setattr(drill_module, "wait_until", pending)
    with pytest.raises(ManagedError, match=expected.value):
        drill.worker_ready(Mock(profile=profile("worker")), Mock(engine=Mock()), "READY")


def running_worker_ready(monkeypatch):
    import tools.drill_managed_runtime as drill_module

    drill = drill_module.Drill.__new__(drill_module.Drill)
    drill.system = Mock()
    drill.system.validate.return_value = {"ActiveState": "active", "MainPID": "123"}
    drill.system.bind_running.return_value = {"InvocationID": "a" * 32, "MainPID": "123"}
    instance = uuid4()
    status = SimpleNamespace(
        state=SimpleNamespace(value="DEGRADED"),
        recovery=RecoverySummary(
            complete=False, order_count=1, replayed_order_count=1, unknown_order_count=1
        ),
        ownership_valid=True,
        heartbeat_fresh=True,
        worker_instance=instance,
        generation=1,
        environment="DEVELOPMENT",
        last_completed_check_at="2026-01-01T00:00:00+00:00",
        progress_at="2026-01-01T00:00:00+00:00",
        db_timestamp="2026-01-01T00:00:01+00:00",
    )
    store = Mock()
    store.status.return_value = status
    monkeypatch.setattr(drill_module, "OperationsStore", lambda *_: store)
    monkeypatch.setattr(drill_module, "settings", lambda *_: None)
    records = Mock(
        return_value=[
            SimpleNamespace(
                worker_instance=instance,
                generation=1,
                event_type=EventType.RECOVERY_BLOCKED,
                operational_state=WorkerState.DEGRADED,
                timestamp=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(milliseconds=1),
            )
        ]
    )
    monkeypatch.setattr(drill_module, "journal", records)
    monkeypatch.setattr(drill_module, "no_ready_transition", Mock(return_value=True))

    def immediate(check, **_):
        result = check()
        if not result:
            raise ManagedError(Code.TIMEOUT)
        return result

    monkeypatch.setattr(drill_module, "wait_until", immediate)
    unit = Mock(profile=profile("worker"))
    database = Mock(engine=Mock())
    return drill, unit, database, status, records


@pytest.mark.parametrize("target", ["DEGRADED", "READY"])
def test_worker_ready_qualifies_only_expected_state_and_matching_journal(monkeypatch, target):
    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    if target == "READY":
        status.state.value = "READY"
        status.recovery = RecoverySummary(complete=True)
    assert status.recovery.safe is (target == "READY")
    assert drill.worker_ready(unit, database, target) is status
    records.assert_called_once_with(
        unit, "a" * 32, 123, diagnostic=records.call_args.kwargs["diagnostic"]
    )


def test_ready_target_rejects_completed_degraded_recovery(monkeypatch):
    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    status.recovery = status.recovery.model_copy(update={"complete": True})
    with pytest.raises(ManagedError, match=Code.WORKER_RECOVERY.value):
        drill.worker_ready(unit, database, "READY")
    records.assert_not_called()


@pytest.mark.parametrize(
    "failure", ["uninspected", "invalid_timestamp", "stale", "ownership", "wrong_count", "safe"]
)
def test_degraded_target_rejects_unqualified_recovery(monkeypatch, failure):
    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    if failure == "uninspected":
        status.last_completed_check_at = None
    elif failure == "invalid_timestamp":
        status.last_completed_check_at = "2026-01-01T00:00:02+00:00"
    elif failure == "stale":
        status.heartbeat_fresh = False
    elif failure == "ownership":
        status.ownership_valid = False
    elif failure == "wrong_count":
        status.recovery = status.recovery.model_copy(update={"unknown_order_count": 2})
    else:
        status.recovery = RecoverySummary(complete=True)
    with pytest.raises(ManagedError, match=Code.WORKER_DEGRADED.value):
        drill.worker_ready(unit, database, "DEGRADED")
    records.assert_not_called()


def test_degraded_target_rejects_terminal_failed_worker(monkeypatch):
    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    status.state.value = "FAILED"
    with pytest.raises(ManagedError, match=Code.WORKER_TERMINATED.value):
        drill.worker_ready(unit, database, "DEGRADED")
    records.assert_not_called()


def test_degraded_target_rejects_ready_state(monkeypatch):
    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    status.state.value = "READY"
    status.recovery = RecoverySummary(complete=True)
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        drill.worker_ready(unit, database, "DEGRADED")
    records.assert_not_called()


@pytest.mark.parametrize("mismatch", ["worker", "generation"])
def test_degraded_target_rejects_journal_identity_mismatch(monkeypatch, mismatch):
    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    records.return_value = [
        SimpleNamespace(
            worker_instance=uuid4() if mismatch == "worker" else status.worker_instance,
            generation=status.generation + 1 if mismatch == "generation" else status.generation,
            event_type=EventType.RECOVERY_BLOCKED,
            operational_state=WorkerState.DEGRADED,
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        )
    ]
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value):
        drill.worker_ready(unit, database, "DEGRADED")


@pytest.mark.parametrize(
    "failure", ["missing", "wrong_event", "wrong_state", "old_event", "ready_transition"]
)
def test_degraded_target_requires_current_blocked_event_and_no_ready(monkeypatch, failure):
    import tools.drill_managed_runtime as drill_module

    drill, unit, database, _, records = running_worker_ready(monkeypatch)
    if failure == "missing":
        records.return_value = []
    elif failure == "wrong_event":
        records.return_value[0].event_type = EventType.RECOVERY_STARTED
    elif failure == "wrong_state":
        records.return_value[0].operational_state = WorkerState.READY
    elif failure == "old_event":
        records.return_value[0].timestamp -= timedelta(seconds=1)
    else:
        drill_module.no_ready_transition.return_value = False
    expected = Code.WORKER_DEGRADED if failure == "ready_transition" else Code.GUARD_MISSING
    with pytest.raises(ManagedError, match=expected.value):
        drill.worker_ready(unit, database, "DEGRADED")


def test_degraded_qualification_survives_complete_cleared_by_non_ready_hold(monkeypatch):
    from io import StringIO

    import tools.drill_managed_runtime as drill_module
    from core.operations.logging import LogRecord, WorkerLogger
    from core.operations.runtime import Worker
    from core.operations.store import Ownership
    from tests.test_worker_runtime import configured

    drill, unit, database, status, records = running_worker_ready(monkeypatch)
    stream = StringIO()
    worker_settings = configured()
    store = Mock()
    inspector = Mock()
    inspector.inspect.return_value = RecoverySummary(
        complete=True, order_count=1, replayed_order_count=1, unknown_order_count=1
    )
    worker = Worker(
        worker_settings,
        store,
        inspector,
        logger=WorkerLogger(worker_settings.identity(), stream),
    )
    status.worker_instance = worker.instance
    store.acquire.side_effect = lambda instance: Ownership(instance, 1)
    store.status.return_value = status
    monkeypatch.setattr(drill_module, "OperationsStore", lambda *_: store)
    calls = []

    def renew(_owner, state, recovery):
        calls.append(("renew", state, recovery.complete))
        status.state.value = state.value
        status.recovery = recovery
        if recovery.complete:
            stamp = datetime.now(UTC).isoformat()
            status.last_completed_check_at = stamp
            status.progress_at = stamp
        else:
            status.last_completed_check_at = None
        return True

    def mark_non_ready(_owner, state):
        calls.append(("mark_non_ready", state, status.recovery.complete))
        status.recovery = status.recovery.model_copy(update={"complete": False})

    store.renew.side_effect = renew
    store.mark_non_ready.side_effect = mark_non_ready
    for cycle in range(2):
        worker.step()
        status.db_timestamp = datetime.now(UTC).isoformat()
        records.return_value = [
            LogRecord.model_validate_json(line) for line in stream.getvalue().splitlines()
        ]
        assert status.state.value == "DEGRADED"
        assert status.recovery.unknown_order_count == 1 and not status.recovery.complete
        assert calls[cycle * 3 : (cycle + 1) * 3] == [
            ("renew", WorkerState.RECOVERING, False),
            ("renew", WorkerState.DEGRADED, True),
            ("mark_non_ready", WorkerState.DEGRADED, True),
        ]
        assert drill.worker_ready(unit, database, "DEGRADED") is status


def test_degraded_ready_audit_is_scoped_to_owned_generation(monkeypatch):
    import tools.drill_managed_runtime as drill_module

    real_no_ready = drill_module.no_ready_transition
    _, unit, database, status, _ = running_worker_ready(monkeypatch)
    connection = MagicMock()
    connection.__enter__.return_value = connection
    database.engine.connect.return_value = connection
    connection.execute.return_value.first.return_value = None
    assert real_no_ready(unit, database, status)
    statement = connection.execute.call_args.args[0]
    parameters = statement.compile().params
    assert status.environment in parameters.values()
    assert status.worker_instance in parameters.values()
    assert status.generation in parameters.values()
    assert UUID(unit.profile.runtime_scope) in parameters.values()
    assert WorkerState.READY.value in parameters.values()
    connection.execute.return_value.first.return_value = object()
    assert not real_no_ready(unit, database, status)


def test_unknown_blocked_event_rejects_foreign_journal_invocation(monkeypatch):
    import tools.drill_managed_runtime as drill_module
    from core.operations.logging import LogRecord

    real_journal = drill_module.journal
    _, unit, _, status, _ = running_worker_ready(monkeypatch)
    unit.name = unit.profile.unit_name
    record = LogRecord(
        timestamp=datetime.now(UTC),
        level="WARNING",
        environment="DEVELOPMENT",
        event_type=EventType.RECOVERY_BLOCKED,
        deployment_sha=unit.profile.candidate_sha,
        worker_instance=status.worker_instance,
        generation=status.generation,
        operational_state=WorkerState.DEGRADED,
    )
    envelope = {
        "_PID": "123",
        "_SYSTEMD_UNIT": unit.name,
        "_SYSTEMD_INVOCATION_ID": "b" * 32,
        "MESSAGE": record.model_dump_json(),
    }
    monkeypatch.setattr(drill_module, "command", lambda *_: json.dumps(envelope).encode())
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        real_journal(unit, "a" * 32, 123)


@pytest.mark.parametrize("unknown_count", [0, 2])
def test_unknown_preservation_rejects_wrong_count(monkeypatch, unknown_count):
    drill, unit, _, status, _ = running_worker_ready(monkeypatch)
    status.recovery = RecoverySummary(
        complete=True,
        order_count=unknown_count,
        replayed_order_count=unknown_count,
        unknown_order_count=unknown_count,
    )
    drill.new_profile = Mock()
    drill.add = Mock(return_value=unit)
    drill.start = Mock()
    drill.worker_ready = Mock(return_value=status)
    drill.case = Mock()
    with pytest.raises(ManagedError, match=Code.INTEGRITY.value):
        drill.observation(Mock())
    drill.case.assert_not_called()


def test_terminal_result_reads_only_owned_bounded_journal(monkeypatch, tmp_path, capsys):
    p = profile("worker")
    h = SystemdHarness(p.run_id, "123")
    cap = OwnedPath(h.pid, tmp_path / "unit", 0, 0)
    unit = OwnedUnit(h.pid, p.unit_name, "worker", p, cap, "a" * 64, "")
    values = {
        "ActiveState": "failed",
        "MainPID": "0",
        "InvocationID": "a" * 32,
        "ExecMainPID": "123",
        "ExecMainStatus": "2",
    }

    def validate(owned):
        if owned is not unit:
            raise ManagedError(Code.OWNERSHIP)
        return values

    monkeypatch.setattr(h, "validate", validate)
    secret = "raw-journal-secret-must-not-escape"
    message = {
        "schema_version": 1,
        "result": Code.CONFIG_ENV_KEYS.value,
        "exit_code": 2,
        "unexpected_keys": ["LC_CTYPE"],
    }
    envelope = {
        "_SYSTEMD_UNIT": unit.name,
        "_SYSTEMD_INVOCATION_ID": values["InvocationID"],
        "_PID": "123",
        "MESSAGE": json.dumps(message),
    }
    captured = []

    def journal_only(argv, **bounds):
        captured.append((argv, bounds))
        return (json.dumps({**envelope, "MESSAGE": secret}) + "\n" + json.dumps(envelope)).encode()

    monkeypatch.setattr(ownership, "command", journal_only)
    assert h.failure_detail(unit, values) == FailureDetail(Code.CONFIG_ENV_KEYS, ("LC_CTYPE",))
    assert h.failure_code(unit, values) == Code.CONFIG_ENV_KEYS
    assert captured[0][1] == {"timeout": 5, "maximum": 16384}
    assert "_SYSTEMD_UNIT=" + unit.name in captured[0][0]
    assert capsys.readouterr() == ("", "")
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.failure_code(replace(unit), values)


@pytest.mark.parametrize(
    "message",
    [
        {
            "schema_version": 1,
            "result": Code.CONFIG_ENV_KEYS.value,
            "exit_code": 2,
            "unexpected_keys": ["LC_CTYPE"],
            "DATABASE_URL": "secret",
        },
        {
            "schema_version": 1,
            "result": Code.CONFIG_ENV_KEYS.value,
            "exit_code": 2,
            "unexpected_keys": ["Z_KEY", "A_KEY"],
        },
        {
            "schema_version": 1,
            "result": Code.CONFIG_ENV_KEYS.value,
            "exit_code": 2,
            "unexpected_keys": ["BAD=NAME"],
        },
        {
            "schema_version": 1,
            "result": Code.CONFIG_ENV_KEYS.value,
            "exit_code": 2,
            "unexpected_keys": [f"KEY_{n}" for n in range(17)],
        },
        {"schema_version": 1, "result": Code.CONFIG_ENV_KEYS.value, "exit_code": 2},
        {"schema_version": True, "result": Code.CONFIG_ARGUMENT.value, "exit_code": 2},
        {"schema_version": 1, "result": Code.CONFIG_ARGUMENT.value, "exit_code": 4},
    ],
)
def test_terminal_result_rejects_unbounded_or_extra_journal_fields(monkeypatch, tmp_path, message):
    p = profile("worker")
    h = SystemdHarness(p.run_id, "123")
    cap = OwnedPath(h.pid, tmp_path / "unit", 0, 0)
    unit = OwnedUnit(h.pid, p.unit_name, "worker", p, cap, "a" * 64, "")
    values = {
        "ActiveState": "failed",
        "MainPID": "0",
        "InvocationID": "a" * 32,
        "ExecMainPID": "123",
        "ExecMainStatus": "2",
    }
    monkeypatch.setattr(h, "validate", lambda _: values)
    envelope = {
        "_SYSTEMD_UNIT": unit.name,
        "_SYSTEMD_INVOCATION_ID": values["InvocationID"],
        "_PID": "123",
        "MESSAGE": json.dumps(message),
    }
    monkeypatch.setattr(
        ownership, "command", lambda *_args, **_kwargs: json.dumps(envelope).encode()
    )
    assert h.failure_detail(unit, values) == FailureDetail(Code.WORKER_TERMINATED)


@pytest.mark.parametrize("field", ["_SYSTEMD_UNIT", "_SYSTEMD_INVOCATION_ID", "_PID"])
def test_terminal_result_ignores_other_unit_invocation_or_pid(monkeypatch, tmp_path, field):
    p = profile("worker")
    h = SystemdHarness(p.run_id, "123")
    cap = OwnedPath(h.pid, tmp_path / "unit", 0, 0)
    unit = OwnedUnit(h.pid, p.unit_name, "worker", p, cap, "a" * 64, "")
    values = {
        "ActiveState": "failed",
        "MainPID": "0",
        "InvocationID": "a" * 32,
        "ExecMainPID": "123",
        "ExecMainStatus": "2",
    }
    monkeypatch.setattr(h, "validate", lambda _: values)
    envelope = {
        "_SYSTEMD_UNIT": unit.name,
        "_SYSTEMD_INVOCATION_ID": values["InvocationID"],
        "_PID": "123",
        "MESSAGE": json.dumps(
            {"schema_version": 1, "result": Code.CONFIG_ARGUMENT.value, "exit_code": 2}
        ),
    }
    envelope[field] = "unowned"
    monkeypatch.setattr(
        ownership, "command", lambda *_args, **_kwargs: json.dumps(envelope).encode()
    )
    assert h.failure_detail(unit, values) == FailureDetail(Code.WORKER_TERMINATED)


def test_inner_worker_config_result_is_not_outer_managed_result(monkeypatch, tmp_path):
    p = profile("worker")
    h = SystemdHarness(p.run_id, "123")
    cap = OwnedPath(h.pid, tmp_path / "unit", 0, 0)
    unit = OwnedUnit(h.pid, p.unit_name, "worker", p, cap, "a" * 64, "")
    values = {
        "ActiveState": "failed",
        "MainPID": "0",
        "InvocationID": "a" * 32,
        "ExecMainPID": "123",
        "ExecMainStatus": "2",
    }
    monkeypatch.setattr(h, "validate", lambda _: values)
    inner = {
        "component": "richman-worker",
        "state": "FAILED",
        "error": "CONFIG_REJECTED",
        "trading_enabled": False,
        "live_trading_enabled": False,
    }
    envelope = {
        "_SYSTEMD_UNIT": unit.name,
        "_SYSTEMD_INVOCATION_ID": values["InvocationID"],
        "_PID": "123",
        "MESSAGE": json.dumps(inner),
    }
    monkeypatch.setattr(
        ownership, "command", lambda *_args, **_kwargs: json.dumps(envelope).encode()
    )
    assert h.failure_code(unit, values) == Code.WORKER_TERMINATED


@pytest.mark.parametrize("stage,killed", [("ARMING", True), ("ARMED", False)])
def test_incomplete_guard_cannot_be_counted_as_zero(tmp_path, monkeypatch, stage, killed):
    from core.managed_runtime.contracts import Calls, GuardRecord, canonical, utc_now
    from core.managed_runtime.guards import COVERAGE_SHA256

    h, p = SystemdHarness(profile().run_id, "123"), profile()
    cap = OwnedPath(os.getpid(), tmp_path / "unit", 0, 0)
    unit = OwnedUnit(h.pid, p.unit_name, "observer", p, cap, "a" * 64, "")
    h.units[unit.name] = unit
    record = GuardRecord(
        run_id=p.run_id,
        candidate_sha=p.candidate_sha,
        unit_name=p.unit_name,
        invocation_id="a" * 32,
        pid=123,
        profile_sha256=digest(canonical(p)),
        coverage_sha256=COVERAGE_SHA256,
        started_at=utc_now(),
        started_monotonic_us=1,
        stage=stage,
        calls=Calls(),
    )
    unit.invocations[record.invocation_id] = (123, 456)
    if killed:
        unit.killed[record.invocation_id] = 2
    monkeypatch.setattr(h, "validate", lambda u: {"ActiveState": "failed", "MainPID": "0"})
    monkeypatch.setattr(h, "records", lambda u: [record])
    monkeypatch.setattr(h, "empty_cgroup", lambda u: None)
    monkeypatch.setattr(ownership, "command", lambda *a, **kw: b"")
    with pytest.raises(ManagedError, match=Code.GUARD_MISSING.value):
        h.terminal_records(unit)


def test_ci_lane_is_required_and_upload_is_exact():
    source = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "Required actual systemd managed runtime" in source
    section = source.split("Required actual systemd managed runtime", 1)[1].split("- name:", 1)[0]
    assert "continue-on-error" not in section
    assert "tools/drill_managed_runtime.py" in section
    upload = source.split("name: phase12c-managed-runtime-evidence", 1)[1].split(
        "if-no-files-found", 1
    )[0]
    from core.managed_runtime.evidence import MODELS

    assert {
        Path(line.strip()).name for line in upload.splitlines() if line.strip().endswith(".json")
    } == set(MODELS)
