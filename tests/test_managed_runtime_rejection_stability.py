"""Deterministic v255.4 interleavings; never substitutes for Linux acceptance."""

from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from core.managed_runtime import ownership
from core.managed_runtime.contracts import (
    Cleanup,
    Code,
    GuardAttribution,
    GuardPredicate,
    ManagedError,
    PolicyPredicate,
    RejectionObservation,
    canonical,
    decode,
    digest,
)
from core.managed_runtime.evidence import MODELS, verify_evidence, write_evidence
from core.managed_runtime.ownership import SystemdHarness, exec_command_status
from core.managed_runtime.systemd import directives, exec_argv, probe_argv, render
from tests.test_managed_runtime_evidence import SHA, documents
from tests.test_managed_runtime_systemd import TEMPLATE, command_record, rejection_retry_snapshots
from tests.test_managed_runtime_systemd import rejected_unit as rejected_unit
from tools import drill_managed_runtime as drill_module


@pytest.mark.parametrize("label", ["config", "secret", "path", "invalid-identity"])
@pytest.mark.parametrize("phase", ["initial", "retry"])
def test_failed_before_auto_restart_is_a_completed_witness(
    rejected_unit, monkeypatch, label, phase
):
    h, unit, values, records = rejected_unit
    h.prefix = unit.name.removesuffix("-worker.service")
    h.units.clear()
    unit.name = h.prefix + "-" + label + ".service"
    h.units[unit.name] = unit
    unit.profile = unit.profile.model_copy(update={"unit_name": unit.name})
    unit.content = render(unit.profile, worker_template=TEMPLATE)
    unit.sha256 = digest(unit.content.encode())
    values["ExecStart"] = command_record(" ".join(exec_argv(unit.profile)))
    values["ExecStartPre"] = command_record(
        probe_argv(unit.profile), pid=123, code="exited", status="2"
    )
    if phase == "initial":
        values.update(ActiveState="failed", SubState="failed-before-auto-restart")

    def retries(check, **kwargs):
        assert kwargs == {"timeout": 30}
        for snapshot in rejection_retry_snapshots(unit, values):
            if phase == "retry" and snapshot["SubState"] == "auto-restart":
                snapshot.update(ActiveState="failed", SubState="failed-before-auto-restart")
            values.update(snapshot)
            if check():
                return True
        raise AssertionError("No completed proof")

    monkeypatch.setattr(ownership, "wait_until", retries)
    h.rejected_before_main(unit)
    proof = unit.prestart_rejection
    assert proof is not None and len(proof.attempts) == 3 and proof.n_restarts == 3
    assert len(set(proof.attempts)) == 3
    assert not unit.invocations and not records.return_value
    assert (values["ActiveState"], values["SubState"]) == ("failed", "failed")


@pytest.fixture
def service_queries(rejected_unit, monkeypatch):
    h, unit, values, _ = rejected_unit
    expected = directives(unit.content, "Service")
    values.update({key: value for key, value in expected.items() if key not in values})
    values.update(
        ProtectHome="yes",
        NoNewPrivileges="yes",
        UMask="0077",
        KillSignal="15",
        EnvironmentFiles=f"{unit.profile.environment_file} (ignore_errors=no)",
        SuccessExitStatus="",
        TimeoutStopUSec="1min",
    )
    identity = {"ActiveState": "activating", "SubState": "auto-restart"}
    queries = []

    def execute(argv, **kwargs):
        assert argv[:3] == ["systemctl", "show", unit.name]
        properties = argv[3].removeprefix("--property=").split(",")
        queries.append(properties)
        return "".join(f"{key}={values[key]}\n" for key in properties if key in values).encode()

    monkeypatch.setattr(h, "validate", SystemdHarness.validate.__get__(h))
    monkeypatch.setattr(h, "validate_identity", lambda _: dict(identity))
    monkeypatch.setattr(ownership, "command", execute)
    return h, unit, values, identity, queries


def test_service_dynamic_fields_come_from_one_observation(service_queries):
    h, unit, values, _, queries = service_queries
    # The restart timer fires after the identity read, before the policy read.
    values.update(ActiveState="activating", SubState="start-pre", Result="success", NRestarts="1")
    observed = h.validate(unit)
    assert (observed["ActiveState"], observed["SubState"], observed["Result"]) == (
        "activating",
        "start-pre",
        "success",
    )
    assert {
        "ActiveState",
        "SubState",
        "Result",
        "InvocationID",
        "NRestarts",
        "ExecStartPre",
    } <= set(queries[-1])


@pytest.mark.parametrize("missing", ["ActiveState", "SubState"])
def test_missing_dynamic_field_cannot_fall_back_to_older_identity(service_queries, missing):
    h, unit, values, _, _ = service_queries
    del values[missing]
    observed = h.validate(unit)
    assert missing not in observed


def test_independent_identity_failure_precedes_dynamic_observation(service_queries, monkeypatch):
    h, unit, _, _, queries = service_queries

    def foreign(_):
        raise ManagedError(Code.OWNERSHIP)

    monkeypatch.setattr(h, "validate_identity", foreign)
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.validate(unit)
    assert not queries and not unit.verified


def timeline(unit, first):
    """Include pending observations, completed failures, queued jobs and the denied fourth start."""
    observations = []
    for count in range(3):
        invocation = f"{int(first['InvocationID'], 16) + count:032x}"
        current = {
            **first,
            "ActiveState": "activating",
            "SubState": "start-pre",
            "Result": "success",
            "NRestarts": str(count),
            "InvocationID": invocation,
        }
        for pid in (0, 123 + count):
            current["ExecStartPre"] = command_record(probe_argv(unit.profile), pid=pid)
            observations.append(dict(current))
        current.update(
            Result="exit-code",
            ExecStartPre=command_record(
                probe_argv(unit.profile), pid=123 + count, code="exited", status="2"
            ),
        )
        for substate in (
            "stop-sigterm",
            "stop-sigkill",
            "stop-post",
            "final-sigterm",
            "final-sigkill",
        ):
            current.update(ActiveState="deactivating", SubState=substate)
            observations.append(dict(current))
        current.update(ActiveState="failed", SubState="failed-before-auto-restart")
        observations.extend([dict(current), dict(current)])
        current.update(ActiveState="activating", SubState="auto-restart")
        observations.extend([dict(current), dict(current)])
        current.update(SubState="auto-restart-queued", NRestarts=str(count + 1))
        observations.extend([dict(current), dict(current)])
    observations.append({**current, "ActiveState": "failed", "SubState": "failed"})
    return observations


def drive(monkeypatch, h, unit, values, observations, mutate=None):
    values.clear()
    values.update(observations[0])

    def bounded(check, **kwargs):
        assert kwargs == {"timeout": 30}
        for index, observation in enumerate(observations[1:], 1):
            assert unit.prestart_rejection is None
            values.clear()
            values.update(observation)
            if mutate is not None:
                mutate(index)
            if check():
                assert index == len(observations) - 1
                return True
        raise ManagedError(Code.TIMEOUT)

    monkeypatch.setattr(ownership, "wait_until", bounded)


@pytest.mark.parametrize("label", ["config", "secret", "path", "invalid-identity"])
@pytest.mark.parametrize("first_state", ["start-pre", "failed-before-auto-restart", "auto-restart"])
@pytest.mark.parametrize("final_result", ["exit-code", "start-limit-hit"])
def test_full_interleaving_matrix_survives_reload_and_stop(
    rejected_unit, monkeypatch, tmp_path, label, first_state, final_result
):
    h, unit, values, records = rejected_unit
    h.prefix = unit.name.removesuffix("-worker.service")
    h.units.clear()
    unit.name = h.prefix + "-" + label + ".service"
    h.units[unit.name] = unit
    unit.profile = unit.profile.model_copy(update={"unit_name": unit.name})
    unit.content = render(unit.profile, worker_template=TEMPLATE)
    unit.sha256 = digest(unit.content.encode())
    unit.profile = unit.profile.model_copy(update={"state": str(tmp_path)})
    values["ExecStart"] = command_record(" ".join(exec_argv(unit.profile)))
    snapshots = timeline(unit, values)
    snapshots = snapshots[
        next(i for i, item in enumerate(snapshots) if item["SubState"] == first_state) :
    ]
    snapshots[-1]["Result"] = final_result
    drive(monkeypatch, h, unit, values, snapshots)
    h.rejected_before_main(unit)
    proof = unit.prestart_rejection
    assert proof is not None and proof.n_restarts == 3
    assert proof.attempts == tuple((f"{int('a' * 32, 16) + i:032x}", 123 + i) for i in range(3))
    assert proof.result == final_result
    assert len(proof.attempts) - 1 == 2  # Only two automatic retries execute.
    assert records.call_count >= 3 and not records.return_value and not unit.invocations

    def command(argv, **_):
        if argv == ["systemctl", "daemon-reload"]:
            values["ExecStartPre"] = command_record(probe_argv(unit.profile))
        else:
            assert argv == ["systemctl", "stop", unit.name]
        return b""

    monkeypatch.setattr(ownership, "command", command)
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "validate_identity", lambda _: values)
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    h.reload()
    assert h.terminal_records(unit, expected_rejection=True) == []
    h.stop_all()
    assert h.terminal_records(unit, expected_rejection=True) == []
    assert unit.prestart_rejection is proof
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("phase", ["initial", "retry", "completed", "queued", "final"])
@pytest.mark.parametrize(
    "fault,predicate",
    [
        ("main", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("guard", GuardPredicate.EXPECTED_REJECTION_MISMATCH),
        ("sandbox", GuardPredicate.MAIN_EXECUTION_OBSERVED),
        ("exit", GuardPredicate.PRESTART_EXIT_MISMATCH),
        ("count", GuardPredicate.REJECTION_RESTART_MISMATCH),
        ("missing_state", GuardPredicate.REJECTION_STATE_MISMATCH),
        ("result", GuardPredicate.REJECTION_RESULT_MISMATCH),
        ("missing_main", GuardPredicate.MAIN_EXECUTION_OBSERVED),
    ],
)
def test_interleavings_fail_closed_without_proof(
    rejected_unit, monkeypatch, tmp_path, phase, fault, predicate
):
    h, unit, values, records = rejected_unit
    unit.profile = unit.profile.model_copy(update={"state": str(tmp_path)})
    snapshots = timeline(unit, values)
    index = {"initial": 1, "retry": 14, "completed": 7, "queued": 11, "final": len(snapshots) - 1}[
        phase
    ]

    def corrupt(current):
        if current != index:
            return
        if fault == "main":
            values["ExecMainStartTimestampMonotonic"] = "1"
        elif fault == "guard":
            records.return_value = [Mock()]
        elif fault == "sandbox":
            (tmp_path / "sandbox-unexpected.json").write_text("unexpected")
        elif fault == "exit":
            values["ExecStartPre"] = command_record(
                probe_argv(unit.profile),
                pid=exec_command_status(values["ExecStartPre"], probe_argv(unit.profile))[0],
                code="exited",
                status="3",
            )
        elif fault == "count":
            values["NRestarts"] = "4"
        elif fault == "missing_state":
            del values["SubState"]
        elif fault == "missing_main":
            del values["MainPID"]
        else:
            values["Result"] = "signal"

    drive(monkeypatch, h, unit, values, snapshots, corrupt)
    with pytest.raises(ManagedError) as rejected:
        h.rejected_before_main(unit)
    assert rejected.value.integrity_attribution.predicate == predicate
    assert unit.prestart_rejection is None


@pytest.mark.parametrize("phase", ["initial", "retry"])
@pytest.mark.parametrize("fault", ["invocation", "pid", "reload", "profile", "fragment"])
def test_in_progress_attempt_cannot_change_identity(rejected_unit, monkeypatch, phase, fault):
    h, unit, values, _ = rejected_unit
    snapshots = timeline(unit, values)
    index = 2 if phase == "initial" else 15

    def corrupt(current):
        if current != index:
            return
        if fault == "invocation":
            values["InvocationID"] = "f" * 32
        elif fault == "pid":
            values["ExecStartPre"] = command_record(
                probe_argv(unit.profile), pid=999, code="exited", status="2"
            )
        elif fault == "reload":
            h.reload_serial += 1
        elif fault == "profile":
            unit.profile = unit.profile.model_copy(update={"bundle_sha256": "f" * 64})
        else:
            unit.sha256 = "f" * 64

    drive(monkeypatch, h, unit, values, snapshots, corrupt)
    with pytest.raises(ManagedError) as rejected:
        h.rejected_before_main(unit)
    assert rejected.value.integrity_attribution.predicate == (
        GuardPredicate.REJECTION_INVOCATION_MISMATCH
        if fault in {"invocation", "pid"}
        else GuardPredicate.REJECTION_IDENTITY_MISMATCH
    )
    assert unit.prestart_rejection is None


@pytest.mark.parametrize(
    "raw", [b"SubState=auto-restart\nSubState=start-pre\n", b"Result=exit-code\nResult=success\n"]
)
def test_dynamic_snapshot_rejects_duplicate_properties(service_queries, monkeypatch, raw):
    h, unit, _, _, _ = service_queries
    monkeypatch.setattr(ownership, "command", lambda *_: raw)
    with pytest.raises(ManagedError) as rejected:
        h.validate(unit)
    assert rejected.value.policy_attribution.predicate == PolicyPredicate.SHOW_DUPLICATE_PROPERTY
    assert not unit.verified


@pytest.mark.parametrize("closeout", [False, True])
def test_failure_publishes_only_allowlisted_observation_in_eight_files(
    rejected_unit, monkeypatch, tmp_path, capsys, closeout
):
    h, unit, values, _ = rejected_unit
    if closeout:
        h.rejected_before_main(unit)
    values.update(
        ActiveState="PRIVATE_PATH_PID_CREDENTIAL",
        SubState="PRIVATE_JOURNAL",
        Result="PRIVATE_ENV",
        NRestarts="999999999999",
    )
    with pytest.raises(ManagedError) as rejected:
        h.rejected_before_main(unit, closeout=closeout)
    detail = rejected.value.guard_attribution if closeout else rejected.value.integrity_attribution
    observation = detail.rejection_observation
    assert observation.model_dump() == {
        "active_state": "OTHER",
        "sub_state": "OTHER",
        "result": "OTHER",
        "n_restarts": None,
    }
    kwargs = {"guard_attribution" if closeout else "integrity_attribution": detail}
    root = tmp_path / "evidence"
    write_evidence(root, documents(), Cleanup(), (rejected.value.code,), **kwargs)
    verified = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert getattr(verified, next(iter(kwargs))) == detail
    assert len(list(root.iterdir())) == len(MODELS) == 8
    drill_module.print_rejection_observation(detail)
    payload = capsys.readouterr().out + (root / "result.json").read_text()
    assert "PRIVATE" not in payload and "999999999999" not in payload
    assert (
        "REJECTION_OBSERVATION ACTIVE_STATE=OTHER SUB_STATE=OTHER RESULT=OTHER N_RESTARTS=OTHER"
        in payload
    )


@pytest.mark.parametrize(
    "update",
    [
        {"n_restarts": 4},
        {"n_restarts": -1},
        {"n_restarts": True},
        {"n_restarts": "1"},
        {"result": "private"},
        {"sub_state": "private"},
        {"active_state": "private"},
        {"pid": 123},
        {"path": "/private"},
    ],
)
def test_diagnostic_schema_rejects_unbounded_values(update):
    observation = RejectionObservation.from_values({})
    with pytest.raises(ValidationError):
        RejectionObservation.model_validate({**observation.model_dump(), **update})


@pytest.mark.parametrize(
    "substate", ["failed-before-auto-restart", "auto-restart", "auto-restart-queued"]
)
def test_transient_state_is_never_final_closeout(rejected_unit, substate):
    h, unit, values, _ = rejected_unit
    h.rejected_before_main(unit)
    values.update(
        ActiveState="failed" if substate.startswith("failed") else "activating", SubState=substate
    )
    with pytest.raises(ManagedError) as rejected:
        h.rejected_before_main(unit, closeout=True)
    assert rejected.value.guard_attribution.predicate == GuardPredicate.REJECTION_STATE_MISMATCH


@pytest.mark.parametrize("substate", ["start-pre", "failed-before-auto-restart", "auto-restart"])
def test_incomplete_sequence_times_out_without_rejection_proof(
    rejected_unit, monkeypatch, substate
):
    h, unit, values, _ = rejected_unit
    snapshots = timeline(unit, values)
    observation = next(item for item in snapshots if item["SubState"] == substate)
    drive(monkeypatch, h, unit, values, [observation, observation, observation])
    with pytest.raises(ManagedError, match=Code.TIMEOUT.value):
        h.rejected_before_main(unit)
    assert unit.prestart_rejection is None


@pytest.mark.parametrize(
    "missing",
    [
        "ActiveState",
        "SubState",
        "Result",
        "InvocationID",
        "NRestarts",
        "ExecStartPre",
        "ExecMainPID",
    ],
)
def test_missing_dynamic_snapshot_is_not_rejection_evidence(service_queries, missing):
    h, unit, values, _, _ = service_queries
    del values[missing]
    with pytest.raises(ManagedError):
        h.rejected_before_main(unit)
    assert unit.prestart_rejection is None


def test_prior_guard_metadata_encoding_is_preserved():
    from core.managed_runtime.contracts import GuardRole, GuardStage, GuardUnitLabel

    previous = {
        "unit_label": GuardUnitLabel.CONFIG,
        "role": GuardRole.WORKER,
        "stage": GuardStage.EXPECTED_REJECTION,
        "predicate": GuardPredicate.REJECTION_TERMINAL_MISMATCH,
        "code": Code.GUARD_MISSING,
        "expected_count": None,
        "observed_count": None,
    }
    raw = canonical(previous)
    assert canonical(decode(raw, GuardAttribution)) == raw


def test_wait_until_cannot_accept_observation_finishing_after_deadline(monkeypatch):
    # A systemctl read begun inside the window can finish outside it.
    ticks = iter([0.0, 0.0, 29.0, 31.0])
    monkeypatch.setattr(ownership.time, "monotonic", lambda: next(ticks))
    with pytest.raises(ManagedError, match=Code.TIMEOUT.value):
        ownership.wait_until(lambda: True, timeout=30)


@pytest.mark.parametrize(
    "finished,value,code",
    [(29.5, True, None), (31.0, False, Code.TIMEOUT), (28.0, True, Code.CLOCK)],
)
def test_wait_until_checks_completion_time_without_relaxing_predicates(
    monkeypatch, finished, value, code
):
    ticks = iter([0.0, 0.0, 29.0, finished])
    monkeypatch.setattr(ownership.time, "monotonic", lambda: next(ticks))
    if code is None:
        assert ownership.wait_until(lambda: value, timeout=30)
    else:
        with pytest.raises(ManagedError, match=code.value):
            ownership.wait_until(lambda: value, timeout=30)
