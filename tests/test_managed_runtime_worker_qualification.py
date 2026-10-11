"""Journal qualification and attribution; mocks do not establish Linux acceptance."""

import json
from dataclasses import FrozenInstanceError, fields, replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from core.managed_runtime.contracts import Code, ManagedError
from core.operations.contracts import EventType, WorkerState
from core.operations.logging import LogRecord
from tests.test_managed_runtime_systemd import running_worker_ready
from tools import drill_managed_runtime as module

CANARY = "PRIVATE_PASSWORD postgres://private DB_URL /private/path TRACEBACK PID=987654"
REAL_JOURNAL = module.journal


class UnlistedError(RuntimeError):
    pass


@pytest.fixture
def qualification(monkeypatch):
    drill, unit, database, status, _ = running_worker_ready(monkeypatch)
    unit.name = unit.profile.unit_name
    drill.system.validate.return_value.update(InvocationID="a" * 32)
    store = module.OperationsStore(database.engine, None)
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
    marker = {**envelope, "MESSAGE": "MANAGED_GUARD=ARMED"}
    command = Mock(return_value=journal_data(marker, envelope))
    monkeypatch.setattr(module, "journal", REAL_JOURNAL)
    monkeypatch.setattr(module, "command", command)
    return SimpleNamespace(
        drill=drill,
        unit=unit,
        database=database,
        status=status,
        store=store,
        record=record,
        envelope=envelope,
        marker=marker,
        command=command,
    )


def journal_data(*envelopes):
    return "\n".join(json.dumps(envelope) for envelope in envelopes).encode()


def fail(case):
    with pytest.raises((Exception, SystemExit)) as caught:
        case.drill.worker_ready(case.unit, case.database, "DEGRADED")
    diagnostic = case.drill.qualification_failure
    assert diagnostic is not None and diagnostic.failure_code is not None
    return diagnostic, caught.value


def test_successful_degraded_qualification_retains_unknown_and_checks_journal(qualification):
    q = qualification
    assert q.drill.worker_ready(q.unit, q.database, "DEGRADED") is q.status
    assert q.drill.qualification_failure is None
    assert not q.status.recovery.complete and not q.status.recovery.safe
    assert q.status.recovery.unknown_order_count == 1
    q.drill.system.bind_running.assert_called_once_with(q.unit)
    module.no_ready_transition.assert_called_once_with(q.unit, q.database, q.status)
    argv = q.command.call_args.args[0]
    assert "--lines=64" in argv
    assert "_SYSTEMD_UNIT=" + q.unit.name in argv
    assert "_SYSTEMD_INVOCATION_ID=" + "a" * 32 in argv
    assert "_PID=123" in argv
    assert "--output-fields=MESSAGE,_PID,_SYSTEMD_UNIT,_SYSTEMD_INVOCATION_ID" in argv
    assert q.command.call_args.kwargs == {}  # Retain command byte/time defaults.


def test_exact_guard_marker_then_worker_event_qualifies_degraded_unknown(qualification):
    q = qualification
    q.command.return_value = journal_data(q.marker, q.envelope)
    # The marker must never reach the JSON MESSAGE decoder.
    loads = module.json.loads

    def decode(value, **kwargs):
        assert value != "MANAGED_GUARD=ARMED"
        return loads(value, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module.json, "loads", decode)
        assert REAL_JOURNAL(q.unit, "a" * 32, 123) == [q.record]
    assert q.drill.worker_ready(q.unit, q.database, "DEGRADED") is q.status
    assert q.drill.qualification_failure is None
    assert q.status.state.value == "DEGRADED" and q.status.recovery.unknown_order_count == 1
    module.no_ready_transition.assert_called_once_with(q.unit, q.database, q.status)


def test_bounded_tail_without_marker_still_requires_worker_event(qualification):
    q = qualification
    q.command.return_value = journal_data(*([q.envelope] * 64))
    assert q.drill.worker_ready(q.unit, q.database, "DEGRADED") is q.status
    module.no_ready_transition.assert_called_once_with(q.unit, q.database, q.status)


@pytest.mark.parametrize("messages", ["duplicate", "late", "over_bound", "marker_only"])
def test_marker_count_order_and_query_bound_fail_closed(qualification, messages):
    q = qualification
    entries = {
        "duplicate": [q.marker, q.marker, q.envelope],
        "late": [q.envelope, q.marker],
        "over_bound": [q.envelope] * 65,
        "marker_only": [q.marker],
    }[messages]
    q.command.return_value = journal_data(*entries)
    diagnostic, _ = fail(q)
    if messages == "marker_only":
        assert diagnostic.stage is module.QualificationStage.RECOVERY_BLOCKED_CORRELATION
        assert diagnostic.observations.worker_event_count == 0
        assert diagnostic.observations.recovery_blocked_match is False
        assert diagnostic.failure_code is Code.GUARD_MISSING
    else:
        assert diagnostic.failure_code is (
            Code.LIMIT if messages == "over_bound" else Code.INTEGRITY
        )
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize(
    "message",
    [
        CANARY,
        "MANAGED_GUARD=DISARMED",
        "managed_guard=ARMED",
        " MANAGED_GUARD=ARMED",
        "MANAGED_GUARD=ARMED ",
        "MANAGED_GUARD=ARMED\n" + CANARY,
        "MANAGED_GUARD=ARMED PID=123",
        json.dumps("MANAGED_GUARD=ARMED"),
        json.dumps({"MANAGED_GUARD": "ARMED"}),
    ],
)
def test_altered_spoofed_or_unknown_marker_cannot_qualify(qualification, capsys, message):
    q = qualification
    q.command.return_value = journal_data({**q.marker, "MESSAGE": message}, q.envelope)
    diagnostic, _ = fail(q)
    assert diagnostic.stage is module.QualificationStage.JOURNAL_PARSE
    module.print_qualification_failure(diagnostic)
    output = capsys.readouterr().out
    assert all(part not in output for part in CANARY.split())
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize("entry", ["marker", "event"])
@pytest.mark.parametrize("field", ["_PID", "_SYSTEMD_INVOCATION_ID", "_SYSTEMD_UNIT"])
def test_marker_and_event_metadata_are_validated_before_classification(qualification, entry, field):
    q = qualification
    marker, event = dict(q.marker), dict(q.envelope)
    (marker if entry == "marker" else event)[field] = CANARY
    q.command.return_value = journal_data(marker, event)
    diagnostic, _ = fail(q)
    assert diagnostic.predicate is module.QualificationPredicate.IDENTITY_MISMATCH
    assert diagnostic.failure_code is Code.INTEGRITY
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize(
    "invalid",
    [
        "malformed",
        "sha",
        "component",
        "missing_component",
        "string_generation",
        "bool_generation",
        "float_generation",
        "extra",
        "duplicate",
    ],
)
def test_marker_does_not_hide_invalid_structured_worker_event(qualification, capsys, invalid):
    q = qualification
    value = q.record.model_dump(mode="json")
    if invalid == "sha":
        value["deployment_sha"] = "f" * 40
    elif invalid == "component":
        value["component"] = "richman-observe"
    elif invalid == "missing_component":
        del value["component"]
    elif invalid.endswith("generation"):
        value["generation"] = {
            "string_generation": "1",
            "bool_generation": True,
            "float_generation": 1.0,
        }[invalid]
    elif invalid == "extra":
        value["secret"] = CANARY
    message = json.dumps(value)
    if invalid == "malformed":
        message = "{" + CANARY
    elif invalid == "duplicate":
        message = message[:-1] + ', "deployment_sha": "' + q.unit.profile.candidate_sha + '"}'
    q.command.return_value = journal_data(q.marker, {**q.envelope, "MESSAGE": message})
    diagnostic, _ = fail(q)
    assert diagnostic.stage is module.QualificationStage.JOURNAL_PARSE
    if invalid == "malformed":
        assert diagnostic.predicate is module.QualificationPredicate.INVALID_JSON
        assert diagnostic.failure_category is module.FixtureFailureCategory.JSON_DECODE_ERROR
    module.print_qualification_failure(diagnostic)
    output = capsys.readouterr().out
    assert all(part not in output for part in CANARY.split())
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize("field", ["MESSAGE", "_PID", "_SYSTEMD_INVOCATION_ID", "_SYSTEMD_UNIT"])
def test_duplicate_envelope_fields_cannot_spoof_marker_identity(qualification, field):
    q = qualification
    marker = json.dumps(q.marker)
    marker = marker[:-1] + ", " + json.dumps(field) + ": " + json.dumps(q.marker[field]) + "}"
    q.command.return_value = (marker + "\n" + json.dumps(q.envelope)).encode()
    diagnostic, _ = fail(q)
    assert diagnostic.stage is module.QualificationStage.JOURNAL_PARSE
    assert diagnostic.failure_code is Code.INTEGRITY
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize("stage", list(module.QualificationStage))
def test_failure_at_every_internal_checkpoint_is_exact_and_does_not_continue(
    qualification, monkeypatch, stage
):
    q = qualification
    error = UnlistedError(CANARY)
    reached = []
    original = module.QualificationDiagnostic.at

    def at(diagnostic, current, *args):
        original(diagnostic, current, *args)
        reached.append(current)

    monkeypatch.setattr(module.QualificationDiagnostic, "at", at)
    if stage is module.QualificationStage.SETTINGS_AND_STORE:
        monkeypatch.setattr(module, "settings", Mock(side_effect=error))
    elif stage is module.QualificationStage.SYSTEMD_STATE:
        q.drill.system.validate.side_effect = error
    elif stage is module.QualificationStage.DATABASE_STATUS:
        q.store.status.side_effect = error
    elif stage is module.QualificationStage.DEGRADED_RECOVERY_WITNESS:
        monkeypatch.setattr(module, "completed_unsafe_check", Mock(side_effect=error))
    elif stage is module.QualificationStage.INVOCATION_BIND:
        q.drill.system.bind_running.side_effect = error
    elif stage is module.QualificationStage.JOURNAL_FETCH:
        q.command.side_effect = error
    elif stage is module.QualificationStage.JOURNAL_PARSE:
        monkeypatch.setattr(module.json, "loads", Mock(side_effect=error))
    elif stage is module.QualificationStage.RECOVERY_BLOCKED_CORRELATION:
        record = SimpleNamespace(**q.record.model_dump())
        record.timestamp = SimpleNamespace(utcoffset=Mock(side_effect=error))
        monkeypatch.setattr(module, "journal", Mock(return_value=[record]))
    elif stage is module.QualificationStage.FINAL_STATUS_RECHECK:
        q.store.status.side_effect = [q.status, error]
    else:
        module.no_ready_transition.side_effect = error
    failed, caught = fail(q)
    assert caught is error
    assert failed.stage is stage
    assert failed.failure_code is Code.COMMAND
    assert failed.failure_category is module.FixtureFailureCategory.UNKNOWN
    assert not reached or reached[-1] is stage
    if stage not in {
        module.QualificationStage.FINAL_STATUS_RECHECK,
        module.QualificationStage.NO_READY_TRANSITION,
    }:
        module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize("invalid", ["lease", "heartbeat", "recovery", "invocation"])
def test_unqualified_worker_has_bounded_observations(qualification, invalid):
    q = qualification
    stage = module.QualificationStage.DATABASE_STATUS
    if invalid == "lease":
        q.status.ownership_valid = False
    elif invalid == "heartbeat":
        q.status.heartbeat_fresh = False
    elif invalid == "recovery":
        q.status.last_completed_check_at = None
        stage = module.QualificationStage.DEGRADED_RECOVERY_WITNESS
    else:
        q.drill.system.validate.return_value["InvocationID"] = ""
        q.drill.system.bind_running.side_effect = ManagedError(Code.OWNERSHIP)
        stage = module.QualificationStage.INVOCATION_BIND
    diagnostic, _ = fail(q)
    assert diagnostic.stage is stage
    assert diagnostic.observations.worker_state is WorkerState.DEGRADED
    assert diagnostic.observations.unknown_count == 1
    assert diagnostic.observations.recovery_safe is False
    if invalid == "lease":
        assert diagnostic.observations.ownership_valid is False
    elif invalid == "heartbeat":
        assert diagnostic.observations.heartbeat_fresh is False
    elif invalid == "recovery":
        assert diagnostic.observations.completed_unsafe_check is False
    else:
        assert diagnostic.observations.invocation_available is False
    q.command.assert_not_called()
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize(
    "invalid,stage,predicate,category,code",
    [
        ("fetch", "JOURNAL_FETCH", "JOURNAL_AVAILABLE", "MANAGED_ERROR", Code.COMMAND),
        ("missing", "JOURNAL_FETCH", "MISSING_JOURNAL", "MANAGED_ERROR", Code.GUARD_MISSING),
        ("json", "JOURNAL_PARSE", "INVALID_JSON", "JSON_DECODE_ERROR", Code.COMMAND),
        ("message_json", "JOURNAL_PARSE", "INVALID_JSON", "JSON_DECODE_ERROR", Code.COMMAND),
        ("encoding", "JOURNAL_PARSE", "INVALID_JSON", "UNICODE_DECODE_ERROR", Code.COMMAND),
        ("envelope", "JOURNAL_PARSE", "INVALID_EVENT", "ATTRIBUTE_ERROR", Code.COMMAND),
        ("message_object", "JOURNAL_PARSE", "INVALID_EVENT", "TYPE_ERROR", Code.COMMAND),
        ("message_list", "JOURNAL_PARSE", "INVALID_EVENT", "ATTRIBUTE_ERROR", Code.COMMAND),
        ("missing_message", "JOURNAL_PARSE", "INVALID_EVENT", "KEY_ERROR", Code.COMMAND),
        ("event", "JOURNAL_PARSE", "INVALID_EVENT", "VALIDATION_ERROR", Code.COMMAND),
        ("extra_field", "JOURNAL_PARSE", "INVALID_EVENT", "VALIDATION_ERROR", Code.COMMAND),
        ("pid", "JOURNAL_PARSE", "IDENTITY_MISMATCH", "MANAGED_ERROR", Code.INTEGRITY),
        ("invocation", "JOURNAL_PARSE", "IDENTITY_MISMATCH", "MANAGED_ERROR", Code.INTEGRITY),
        ("sha", "JOURNAL_PARSE", "IDENTITY_MISMATCH", "MANAGED_ERROR", Code.INTEGRITY),
    ],
)
def test_journal_failures_are_differentiated_and_remain_fail_closed(
    qualification, capsys, invalid, stage, predicate, category, code
):
    q = qualification
    raw = None
    if invalid == "fetch":
        q.command.side_effect = ManagedError(Code.COMMAND)
    elif invalid == "missing":
        raw = b""
    elif invalid == "json":
        raw = ("{" + CANARY).encode()
    elif invalid == "encoding":
        raw = b"\xff"
    elif invalid == "envelope":
        raw = b"[]"
    elif invalid == "message_object":
        q.envelope["MESSAGE"] = {"secret": CANARY}
    elif invalid == "message_list":
        q.envelope["MESSAGE"] = json.dumps([CANARY])
    elif invalid == "missing_message":
        del q.envelope["MESSAGE"]
    elif invalid == "message_json":
        q.envelope["MESSAGE"] = "{" + CANARY
    elif invalid in {"event", "extra_field", "sha"}:
        value = q.record.model_dump(mode="json")
        if invalid == "event":
            value["event_type"] = CANARY
        elif invalid == "extra_field":
            value["secret"] = CANARY
        else:
            value["deployment_sha"] = "f" * 40
        q.envelope["MESSAGE"] = json.dumps(value)
    else:
        q.envelope["_PID" if invalid == "pid" else "_SYSTEMD_INVOCATION_ID"] = CANARY
    if invalid != "fetch":
        q.command.return_value = raw if raw is not None else journal_data(q.marker, q.envelope)
    diagnostic, _ = fail(q)
    assert diagnostic.stage.value == stage and diagnostic.predicate.value == predicate
    assert diagnostic.failure_category.value == category and diagnostic.failure_code is code
    module.print_qualification_failure(diagnostic)
    output = capsys.readouterr().out
    assert all(part not in output for part in CANARY.split())
    assert "Traceback" not in output and "a" * 32 not in output
    assert q.unit.name not in output and q.unit.profile.candidate_sha not in output
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize("mismatch", ["generation", "instance", "event", "state", "timestamp"])
def test_recovery_blocked_must_correlate_to_qualified_generation(qualification, mismatch):
    q = qualification
    update = {
        "generation": {"generation": q.status.generation + 1},
        "instance": {"worker_instance": uuid4()},
        "event": {"event_type": EventType.RECOVERY_STARTED},
        "state": {"operational_state": WorkerState.READY},
        "timestamp": {"timestamp": datetime(2025, 1, 1, tzinfo=UTC)},
    }[mismatch]
    q.envelope["MESSAGE"] = q.record.model_copy(update=update).model_dump_json()
    q.command.return_value = journal_data(q.marker, q.envelope)
    diagnostic, _ = fail(q)
    assert diagnostic.stage is module.QualificationStage.RECOVERY_BLOCKED_CORRELATION
    assert diagnostic.failure_code is Code.GUARD_MISSING
    assert diagnostic.observations.recovery_blocked_match is False
    expected = (
        "IDENTITY_MISMATCH"
        if mismatch in {"generation", "instance"}
        else (
            "COMPLETED_CHECK_EVENT_MISMATCH"
            if mismatch == "timestamp"
            else "RECOVERY_BLOCKED_MISSING"
        )
    )
    assert diagnostic.predicate.value == expected
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize(
    "invalid", ["generation", "heartbeat", "status_exception", "audit_exception", "ready"]
)
def test_final_status_and_no_ready_audit_have_independent_failure_stages(qualification, invalid):
    q = qualification
    if invalid == "generation":
        q.store.status.side_effect = [
            q.status,
            SimpleNamespace(**{**vars(q.status), "generation": 2}),
        ]
    elif invalid == "heartbeat":
        q.store.status.side_effect = [
            q.status,
            SimpleNamespace(**{**vars(q.status), "heartbeat_fresh": False}),
        ]
    elif invalid == "status_exception":
        q.store.status.side_effect = [q.status, AttributeError(CANARY)]
    elif invalid == "audit_exception":
        module.no_ready_transition.side_effect = UnlistedError(CANARY)
    else:
        module.no_ready_transition.return_value = False
    diagnostic, _ = fail(q)
    expected = (
        "NO_READY_TRANSITION" if invalid in {"audit_exception", "ready"} else "FINAL_STATUS_RECHECK"
    )
    assert diagnostic.stage.value == expected
    if invalid == "ready":
        assert diagnostic.predicate.value == "READY_TRANSITION_OBSERVED"
        assert diagnostic.observations.no_ready_transition is False
    elif invalid == "generation":
        assert diagnostic.observations.generation_match is False


def test_failure_snapshot_is_independent_and_success_clears_stale_failure(qualification):
    q = qualification
    q.status.ownership_valid = False
    diagnostic, _ = fail(q)
    q.status.ownership_valid = True
    assert q.drill.worker_ready(q.unit, q.database, "DEGRADED") is q.status
    assert q.drill.qualification_failure is None
    assert diagnostic.observations.ownership_valid is False
    with pytest.raises(FrozenInstanceError):
        diagnostic.observations.unknown_count = 0


@pytest.mark.parametrize("field", fields(module.QualificationObservations))
def test_diagnostic_output_excludes_unallowlisted_values_in_every_observation(capsys, field):
    observations = replace(module.QualificationObservations(), **{field.name: CANARY})
    diagnostic = module.QualificationDiagnostic(observations=observations)
    module.print_qualification_failure(diagnostic)
    output = capsys.readouterr().out
    assert CANARY not in output and f"{field.name.upper()}=UNAVAILABLE" in output


@pytest.mark.parametrize("count", [-1, 1_000_001, True, CANARY])
def test_status_observations_reject_unbounded_or_inexact_counts(qualification, count):
    diagnostic = module.QualificationDiagnostic()
    status = SimpleNamespace(
        **{**vars(qualification.status), "recovery": SimpleNamespace(unknown_order_count=count)}
    )
    diagnostic.observe_status(status)
    assert diagnostic.observations.unknown_count is None


@pytest.mark.parametrize(
    "error,category",
    [
        (json.JSONDecodeError(CANARY, CANARY, 0), "JSON_DECODE_ERROR"),
        (AttributeError(CANARY), "ATTRIBUTE_ERROR"),
        (UnicodeDecodeError("utf-8", b"\xff", 0, 1, CANARY), "UNICODE_DECODE_ERROR"),
        (IndexError(CANARY), "INDEX_ERROR"),
        (RecursionError(CANARY), "RECURSION_ERROR"),
        (OverflowError(CANARY), "OVERFLOW_ERROR"),
        (SystemExit(CANARY), "SYSTEM_EXIT"),
        (UnlistedError(CANARY), "UNKNOWN"),
    ],
)
def test_exact_exception_categories_keep_known_fallback_code_and_exclude_details(
    qualification, capsys, error, category
):
    q = qualification
    error.add_note(CANARY)
    q.drill.system.bind_running.side_effect = error
    diagnostic, caught = fail(q)
    assert caught is error and diagnostic.failure_code is Code.COMMAND
    assert diagnostic.failure_category.value == category
    module.print_qualification_failure(diagnostic)
    output = capsys.readouterr().out
    assert all(s not in output for s in CANARY.split())
    assert "Traceback" not in output


@pytest.mark.parametrize("code", list(Code))
def test_qualification_preserves_known_managed_codes(code):
    diagnostic = module.QualificationDiagnostic().failure(ManagedError(code))
    assert diagnostic.failure_code is code
    assert diagnostic.failure_category is module.FixtureFailureCategory.MANAGED_ERROR


def test_repeated_invocation_bind_revalidates_without_adding_an_invocation(monkeypatch):
    from core.managed_runtime import ownership
    from core.managed_runtime.ownership import SystemdHarness
    from tests.managed_runtime_support import profile

    p = profile("worker")
    harness = SystemdHarness(p.run_id, "123")
    unit = SimpleNamespace(role="worker", name=p.unit_name, invocations={})
    values = {
        "MainPID": "123",
        "InvocationID": "a" * 32,
        "ControlGroup": "/system.slice/" + unit.name,
    }
    validate = Mock(return_value=values)
    monkeypatch.setattr(harness, "validate", validate)

    def read_text(path):
        if path.name == "cgroup":
            return "0::" + values["ControlGroup"]
        return "123 (worker) " + " ".join(["0"] * 19 + ["456"])

    monkeypatch.setattr(ownership.Path, "read_text", read_text)
    monkeypatch.setattr(ownership.Path, "stat", lambda _: SimpleNamespace(st_dev=1, st_ino=2))
    assert harness.bind_running(unit) is values
    first = dict(unit.invocations)
    assert harness.bind_running(unit) is values
    assert unit.invocations == first and validate.call_count == 2
    validate.side_effect = FileNotFoundError(CANARY)
    with pytest.raises(FileNotFoundError):
        harness.bind_running(unit)
    assert unit.invocations == first


def test_polling_keeps_first_exception_after_pending_recovery(qualification, monkeypatch):
    q = qualification
    q.store.status.side_effect = [
        SimpleNamespace(**{**vars(q.status), "last_completed_check_at": None}),
        q.status,
    ]
    q.command.return_value = ("{" + CANARY).encode()

    def twice(check, **_):
        value = check()
        return value if value else check()

    monkeypatch.setattr(module, "wait_until", twice)
    diagnostic, _ = fail(q)
    assert diagnostic.stage is module.QualificationStage.JOURNAL_PARSE
    assert diagnostic.failure_category is module.FixtureFailureCategory.JSON_DECODE_ERROR
    assert diagnostic.observations.completed_unsafe_check is True
    module.no_ready_transition.assert_not_called()


@pytest.mark.parametrize("cleanup_fails", [False, True])
@pytest.mark.parametrize("kind", ["unknown", "system_exit", "managed"])
def test_full_drill_keeps_qualification_snapshot_and_exact_eight_files(
    tmp_path, monkeypatch, capsys, cleanup_fails, kind
):
    from core.managed_runtime.contracts import Cleanup, CleanupStage
    from core.managed_runtime.evidence import MODELS, verify_evidence
    from tests.managed_runtime_support import SHA, complete_cleanup, documents

    values = documents()
    first = values["runtime-identity.json"]
    error = {
        "unknown": UnlistedError(CANARY),
        "system_exit": SystemExit(CANARY),
        "managed": ManagedError(Code.WORKER_DEGRADED),
    }[kind]
    error.add_note(CANARY)
    primary = module.QualificationDiagnostic(
        stage=module.QualificationStage.JOURNAL_PARSE,
        predicate=module.QualificationPredicate.INVALID_JSON,
    ).failure(error)

    class FailingDrill:
        def __init__(self, _args):
            self.header = {
                "run_id": first.run_id,
                "candidate_sha": SHA,
                "created_at": first.created_at,
            }
            self.documents, self.cases = values, []
            self.cleanup = complete_cleanup() if not cleanup_fails else Cleanup()
            self.cleanup_failure_stage = None
            self.system = SimpleNamespace(account=object())
            self.observed_bpf_attach_types, self.unexpected_env_keys = (), ()
            self.probe_diagnostic = None
            self.qualification_failure = primary

        def run(self):
            raise error

        def close(self):
            self.qualification_failure = module.QualificationDiagnostic().failure(KeyError(CANARY))
            if cleanup_fails:
                self.cleanup_failure_stage = CleanupStage.STOP_UNITS
                raise ManagedError(Code.CLEANUP)

    monkeypatch.setattr(module, "Drill", FailingDrill)
    root = tmp_path / "evidence"
    assert (
        module.main(
            [
                "--bundle",
                str(tmp_path / "bundle"),
                "--expected-source-sha",
                SHA,
                "--expected-bundle-digest",
                "a" * 64,
                "--evidence-output",
                str(root),
            ]
        )
        == 1
    )
    output = capsys.readouterr().out
    assert "WORKER_QUALIFICATION SUBSTAGE=JOURNAL_PARSE PREDICATE=INVALID_JSON" in output
    assert "CATEGORY=KEY_ERROR" not in output
    assert all(s not in output for s in CANARY.split()) and "Traceback" not in output
    assert {path.name for path in root.iterdir()} == set(MODELS) and len(MODELS) == 8
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    expected = Code.WORKER_DEGRADED if kind == "managed" else Code.COMMAND
    assert result.failure_codes == ((expected, Code.CLEANUP) if cleanup_fails else (expected,))
    assert result.result == "FAIL"
    assert all(CANARY.encode() not in path.read_bytes() for path in root.iterdir())
