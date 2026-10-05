"""Guard closeout fixtures; no test claims actual systemd acceptance."""

import json
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from core.managed_runtime import ownership
from core.managed_runtime.cli import invoke
from core.managed_runtime.contracts import (
    Calls,
    Code,
    GuardPredicate,
    GuardRecord,
    GuardRole,
    GuardStage,
    GuardUnitLabel,
    ManagedError,
    canonical,
    decode,
    digest,
)
from core.managed_runtime.guards import CallGuard
from core.managed_runtime.ownership import OwnedPath, OwnedUnit, SystemdHarness
from core.managed_runtime.systemd import exec_argv, probe_argv
from core.observability.files import SecureDirectory
from tests.managed_runtime_support import ROOT, documents, local_profile
from tests.test_managed_runtime_systemd import command_record


@pytest.fixture(params=["worker", "observer"])
def collection(request, tmp_path, monkeypatch):
    p = local_profile(tmp_path, request.param)
    h = SystemdHarness(p.run_id, "123")
    label = "worker" if p.role == "worker" else "observe"
    p = p.model_copy(update={"unit_name": h.prefix + "-" + label + ".service"})
    unit = OwnedUnit(
        h.pid, p.unit_name, p.role, p, OwnedPath(h.pid, tmp_path / "fragment", 0, 0), "a" * 64, ""
    )
    h.units[unit.name] = unit
    values = {"ActiveState": "inactive", "MainPID": "0", "ExecMainStatus": "0"}
    entries, queries = [], []
    monkeypatch.setattr(h, "validate", lambda _: values)
    monkeypatch.setattr(h, "empty_cgroup", lambda _: setattr(unit, "empty_verified", True))
    monkeypatch.setattr(ownership, "check_directory", lambda *_, **__: None)
    monkeypatch.setattr(ownership, "read_checked", lambda path, **_: path.read_bytes())

    def journal(argv, **bounds):
        assert argv[:2] == ["journalctl", "--no-pager"]
        assert "--output-fields=_PID,_SYSTEMD_UNIT,_SYSTEMD_INVOCATION_ID" in argv
        assert bounds == {"maximum": 2 * 1024 * 1024}
        queries.append(argv)
        return b"".join((json.dumps(entry) + "\n").encode() for entry in entries)

    monkeypatch.setattr(ownership, "command", journal)
    return SimpleNamespace(h=h, unit=unit, values=values, entries=entries, queries=queries)


def publish(collection, invocation="a" * 32, *, finish=True):
    with CallGuard(collection.unit.profile, invocation) as guard:
        if finish:
            guard.finish(0 if collection.unit.role == "worker" else 1)
    record = guard.record
    collection.entries.append(
        {
            "_SYSTEMD_UNIT": collection.unit.name,
            "_SYSTEMD_INVOCATION_ID": invocation,
            "_PID": str(record.pid),
        }
    )
    return record


def rewrite(collection, record):
    path = Path(collection.unit.profile.state) / "guards" / (record.invocation_id + ".json")
    path.write_bytes(canonical(record))


def assert_failure(collection, predicate, stage, *, code=Code.GUARD_MISSING):
    with pytest.raises(ManagedError) as rejected:
        collection.h.terminal_records(collection.unit)
    assert rejected.value.code == code
    detail = rejected.value.guard_attribution
    assert detail.predicate == predicate and detail.stage == stage and detail.code == code
    assert detail.role == GuardRole(collection.unit.role.upper())
    assert detail.unit_label == (
        GuardUnitLabel.WORKER if collection.unit.role == "worker" else GuardUnitLabel.OBSERVE
    )
    return detail


def test_normal_finished_guard_is_collected(collection):
    record = publish(collection)
    assert collection.h.terminal_records(collection.unit) == [record]
    assert collection.unit.empty_verified
    assert collection.unit.invocations == {record.invocation_id: (record.pid, 0)}


def test_multiple_invocations_include_bound_restart_and_completed_oneshot(collection, monkeypatch):
    first = publish(collection)
    collection.values.update(
        ActiveState="active",
        MainPID=str(first.pid),
        InvocationID=first.invocation_id,
        ControlGroup="/system.slice/" + collection.unit.name,
    )
    real_read_text, real_stat = Path.read_text, Path.stat
    group = Path("/sys/fs/cgroup/system.slice") / collection.unit.name

    def read_process(path, *args, **kwargs):
        if path == Path(f"/proc/{first.pid}/cgroup"):
            return "0::/system.slice/" + collection.unit.name
        if path == Path(f"/proc/{first.pid}/stat"):
            return "1 (fixture) " + " ".join(["0"] * 19 + ["500"])
        return real_read_text(path, *args, **kwargs)

    def cgroup_stat(path, *args, **kwargs):
        return (
            SimpleNamespace(st_dev=1, st_ino=2)
            if path == group
            else real_stat(path, *args, **kwargs)
        )

    monkeypatch.setattr(Path, "read_text", read_process)
    monkeypatch.setattr(Path, "stat", cgroup_stat)
    collection.h.bind_running(collection.unit)
    second = publish(collection, "b" * 32)
    # The second invocation finishes between polls; records() must discover it.
    collection.values.update(ActiveState="inactive", MainPID="0")
    assert collection.h.terminal_records(collection.unit) == [first, second]
    assert collection.unit.invocations[first.invocation_id] == (first.pid, 500)
    assert collection.unit.invocations[second.invocation_id] == (second.pid, 0)


def test_owned_sigkill_armed_record_is_collected(collection):
    record = publish(collection, finish=False)
    collection.unit.invocations[record.invocation_id] = (record.pid, 500)
    collection.unit.killed[record.invocation_id] = record.started_monotonic_us + 1
    assert collection.h.terminal_records(collection.unit) == [record]


@pytest.mark.parametrize(
    "missing", ["kill", "pid", "start", "armed", "boolean_start", "boolean_kill", "unbounded_kill"]
)
def test_sigkill_requires_every_owned_kill_proof(collection, missing):
    record = publish(collection, finish=False)
    collection.unit.invocations[record.invocation_id] = (record.pid, 500)
    collection.unit.killed[record.invocation_id] = record.started_monotonic_us + 1
    if missing == "kill":
        collection.unit.killed.clear()
    elif missing == "pid":
        collection.unit.invocations[record.invocation_id] = (record.pid + 1, 500)
    elif missing == "start":
        collection.unit.invocations[record.invocation_id] = (record.pid, 0)
    elif missing == "boolean_start":
        collection.unit.invocations[record.invocation_id] = (record.pid, True)
    elif missing == "boolean_kill":
        collection.unit.killed[record.invocation_id] = True
    elif missing == "unbounded_kill":
        collection.unit.killed[record.invocation_id] = 2**63
    else:
        rewrite(collection, record.model_copy(update={"stage": "ARMING"}))
    assert_failure(
        collection,
        GuardPredicate.RECORD_PID_MISMATCH
        if missing == "pid"
        else GuardPredicate.SIGKILL_EVIDENCE_MISMATCH,
        GuardStage.RECORDS if missing == "pid" else GuardStage.TERMINAL,
    )


def test_missing_tracked_invocation_guard_file_is_rejected(collection):
    collection.unit.invocations["a" * 32] = (os.getpid(), 500)
    detail = assert_failure(collection, GuardPredicate.INVOCATION_SET_MISMATCH, GuardStage.TERMINAL)
    assert (detail.expected_count, detail.observed_count) == (1, 0)


def test_missing_untracked_guard_file_cannot_publish_aggregate_pass(collection):
    from tools.drill_managed_runtime import Drill

    drill = Drill.__new__(Drill)
    drill.system = collection.h
    drill.expected_rejections = set()
    drill.documents = documents()
    initial = drill.documents["safety-summary.json"]
    with pytest.raises(ManagedError) as rejected:
        drill.collect_guards()
    detail = rejected.value.guard_attribution
    assert (
        detail.predicate == GuardPredicate.RECORD_MISSING and detail.stage == GuardStage.AGGREGATION
    )
    assert (detail.expected_count, detail.observed_count) == (1, 0)
    assert drill.documents["safety-summary.json"] is initial


@pytest.mark.parametrize("field", ["run_id", "candidate_sha", "profile_sha256", "coverage_sha256"])
def test_record_identity_mismatch_is_rejected(collection, field):
    record = publish(collection)
    rewrite(
        collection,
        record.model_copy(
            update={field: str(uuid4()) if field == "run_id" else "0" * len(getattr(record, field))}
        ),
    )
    assert_failure(collection, GuardPredicate.RECORD_IDENTITY_MISMATCH, GuardStage.RECORDS)


@pytest.mark.parametrize("mismatch", ["extra_invocation", "malformed_invocation", "pid", "missing"])
def test_journal_identity_mismatch_is_rejected(collection, mismatch):
    publish(collection)
    if mismatch == "extra_invocation":
        collection.entries[0]["_SYSTEMD_INVOCATION_ID"] = "c" * 32
    elif mismatch == "malformed_invocation":
        collection.entries[0]["_SYSTEMD_INVOCATION_ID"] = "PRIVATE_JOURNAL_CANARY"
    elif mismatch == "pid":
        collection.entries[0]["_PID"] = str(os.getpid() + 1)
    else:
        collection.entries.clear()
    predicate = (
        GuardPredicate.JOURNAL_INVOCATION_MISMATCH
        if "invocation" in mismatch
        else GuardPredicate.JOURNAL_PID_MISMATCH
    )
    assert_failure(collection, predicate, GuardStage.JOURNAL)


def test_nonzero_forbidden_counter_keeps_original_failure_code(collection):
    record = publish(collection)
    rewrite(collection, record.model_copy(update={"calls": Calls(http=1)}))
    assert_failure(collection, GuardPredicate.GUARD_NONZERO, GuardStage.TERMINAL, code=Code.GUARD)


def test_incomplete_atomic_publication_is_never_zero_call_proof(collection):
    publish(collection)
    (Path(collection.unit.profile.state) / "guards/.observer-fixture.tmp").write_bytes(
        b"PRIVATE_FILE_CANARY"
    )
    assert_failure(collection, GuardPredicate.GUARD_PUBLICATION_INCOMPLETE, GuardStage.RECORDS)


def test_expected_rejection_cannot_hide_published_guard(collection):
    publish(collection)
    collection.values["ExecMainStatus"] = "4"
    with pytest.raises(ManagedError) as rejected:
        collection.h.terminal_records(collection.unit, expected_rejection=True)
    assert rejected.value.guard_attribution.predicate == GuardPredicate.EXPECTED_REJECTION_MISMATCH


def test_incomplete_finished_record_is_rejected_at_terminal_boundary(collection, monkeypatch):
    record = publish(collection)
    collection.unit.invocations[record.invocation_id] = (record.pid, 0)
    monkeypatch.setattr(
        collection.h, "records", lambda _: [record.model_copy(update={"exit_code": None})]
    )
    assert_failure(collection, GuardPredicate.FINISHED_INCOMPLETE, GuardStage.TERMINAL)


@pytest.mark.parametrize(
    "mutation",
    [None, "missing_proof", "status_two", "reload", "unwitnessed_reload", "journal", "profile"],
)
def test_expected_lock_conflict_excludes_only_its_own_unit_guard(tmp_path, monkeypatch, mutation):
    p = local_profile(tmp_path)
    h = SystemdHarness(p.run_id, "123")
    p = p.model_copy(update={"unit_name": h.prefix + "-slow.service"})
    contender = p.model_copy(update={"unit_name": h.prefix + "-observe-duplicate.service"})
    for profile in (p, contender):
        h.units[profile.unit_name] = OwnedUnit(
            h.pid,
            profile.unit_name,
            "observer",
            profile,
            OwnedPath(h.pid, tmp_path, 0, 0),
            "a" * 64,
            "[Service]\nExecStartPre="
            + probe_argv(profile)
            + "\nExecStart="
            + " ".join(exec_argv(profile))
            + "\n",
        )
    with CallGuard(p, "a" * 32) as guard:
        guard.finish(1)
    monkeypatch.setenv("INVOCATION_ID", "b" * 32)
    effects = []
    with SecureDirectory(Path(p.state), 0o700) as directory, directory.lock("invocation.lock"):
        with pytest.raises(ManagedError, match=Code.CONFLICT.value):
            invoke(contender, lambda: 0, lambda: effects.append(1) or 0)
    assert not effects
    monkeypatch.setattr(ownership, "check_directory", lambda *_, **__: None)
    monkeypatch.setattr(ownership, "read_checked", lambda path, **_: path.read_bytes())
    values = {
        "ActiveState": "failed",
        "MainPID": "0",
        "Result": "exit-code",
        "ExecMainStatus": "4",
        "ExecMainCode": "1",
        "ExecMainPID": str(os.getpid()),
        "ExecMainStartTimestampMonotonic": "500",
        "InvocationID": "b" * 32,
        "NRestarts": "0",
        "ExecStart": command_record(
            " ".join(exec_argv(contender)), pid=os.getpid(), code="exited", status="4"
        ),
        "ExecStartPre": command_record(probe_argv(contender), pid=123, code="exited", status="0"),
    }
    monkeypatch.setattr(h, "validate", lambda _: values)
    entry = {
        "_SYSTEMD_UNIT": contender.unit_name,
        "_SYSTEMD_INVOCATION_ID": "b" * 32,
        "_PID": str(os.getpid()),
        "MESSAGE": json.dumps({"schema_version": 1, "result": Code.CONFLICT.value, "exit_code": 4}),
    }
    monkeypatch.setattr(ownership, "command", lambda *_, **__: json.dumps(entry).encode())
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    unit = h.units[contender.unit_name]
    unit.invocations["b" * 32] = (os.getpid(), 500)
    h.rejected_invocation_conflict(unit)
    if mutation == "missing_proof":
        unit.invocation_conflict = None
    elif mutation == "status_two":
        values["ExecMainStatus"] = "2"
    elif mutation in {"reload", "unwitnessed_reload"}:
        values["ExecStartPre"] = command_record(probe_argv(contender))
        values["ExecStart"] = command_record(" ".join(exec_argv(contender)))
        if mutation == "reload":
            h.reload_serial += 1
    elif mutation == "journal":
        entry["_SYSTEMD_INVOCATION_ID"] = "c" * 32
    elif mutation == "profile":
        unit.profile = contender.model_copy(update={"bundle_sha256": "f" * 64})
    if mutation not in {None, "reload"}:
        with pytest.raises(ManagedError) as rejected:
            h.terminal_records(unit, expected_rejection=True)
        assert (
            rejected.value.guard_attribution.predicate
            == {
                "missing_proof": GuardPredicate.LOCK_CONFLICT_PROOF_MISSING,
                "status_two": GuardPredicate.LOCK_CONFLICT_MISMATCH,
                "unwitnessed_reload": GuardPredicate.PRESTART_EXIT_MISMATCH,
                "journal": GuardPredicate.LOCK_CONFLICT_MISMATCH,
                "profile": GuardPredicate.LOCK_CONFLICT_MISMATCH,
            }[mutation]
        )
    else:
        assert h.terminal_records(unit, expected_rejection=True) == []
    record = decode(next((Path(p.state) / "guards").glob("*.json")).read_bytes(), GuardRecord)
    assert record.unit_name == p.unit_name and record.stage == "FINISHED"


def test_required_preflight_reproduces_prestart_guard_closeout_before_full_acceptance():
    source = (ROOT / "tools/drill_managed_runtime.py").read_text()
    fixture = source.split("def rejection_closeout_fixture", 1)[1].split(
        "def observer_policy_fixture", 1
    )[0]
    assert '"bundle_sha256": "0" * 64 if mutation == "identity"' in fixture
    assert "terminal_records(rejected, expected_rejection=True)" in fixture
    assert (
        "rejection_closeout_fixture(drill, profile, database_url, worker_template, diagnostic)"
        in source
    )
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    assert workflow.index("--observer-policy-fixture-only") < workflow.index(
        "Required actual systemd managed runtime"
    )


@pytest.mark.parametrize("duplicate", [False, True])
def test_copied_or_renamed_record_cannot_change_invocation_identity(collection, duplicate):
    record = publish(collection)
    path = Path(collection.unit.profile.state) / "guards" / (record.invocation_id + ".json")
    path.with_name("b" * 32 + ".json").write_bytes(path.read_bytes())
    if not duplicate:
        path.unlink()
    assert_failure(collection, GuardPredicate.RECORD_IDENTITY_MISMATCH, GuardStage.RECORDS)


def test_finished_record_cannot_rebind_an_already_witnessed_pid(collection):
    record = publish(collection)
    collection.unit.invocations[record.invocation_id] = (record.pid + 1, 500)
    assert_failure(collection, GuardPredicate.RECORD_PID_MISMATCH, GuardStage.RECORDS)


@pytest.mark.parametrize("mutation", ["foreign_state", "run", "profile", "coverage"])
def test_registered_peer_cannot_hide_unrelated_or_forged_shared_evidence(collection, mutation):
    record = publish(collection)
    peer_profile = collection.unit.profile.model_copy(
        update={"unit_name": collection.h.prefix + "-peer.service"}
    )
    peer = replace(
        collection.unit, name=peer_profile.unit_name, profile=peer_profile, invocations={}
    )
    collection.h.units[peer.name] = peer
    record = record.model_copy(
        update={"unit_name": peer.name, "profile_sha256": digest(canonical(peer_profile))}
    )
    if mutation == "foreign_state":
        peer.profile = peer_profile.model_copy(update={"state": peer_profile.state + "-other"})
        record = record.model_copy(update={"profile_sha256": digest(canonical(peer.profile))})
    elif mutation == "run":
        record = record.model_copy(update={"run_id": str(uuid4())})
    elif mutation == "profile":
        record = record.model_copy(update={"profile_sha256": "0" * 64})
    else:
        record = record.model_copy(update={"coverage_sha256": "0" * 64})
    rewrite(collection, record)
    assert_failure(collection, GuardPredicate.RECORD_IDENTITY_MISMATCH, GuardStage.RECORDS)


@pytest.mark.parametrize("mutation", ["no_journal", "early_kill", "finished"])
def test_sigkill_cannot_close_with_missing_or_contradictory_evidence(collection, mutation):
    record = publish(collection, finish=mutation == "finished")
    collection.unit.invocations[record.invocation_id] = (record.pid, 500)
    collection.unit.killed[record.invocation_id] = record.started_monotonic_us + 1
    if mutation == "no_journal":
        collection.entries.clear()
    elif mutation == "early_kill":
        collection.unit.killed[record.invocation_id] = record.started_monotonic_us - 1
    assert_failure(
        collection,
        GuardPredicate.JOURNAL_PID_MISMATCH
        if mutation == "no_journal"
        else GuardPredicate.SIGKILL_EVIDENCE_MISMATCH,
        GuardStage.JOURNAL if mutation == "no_journal" else GuardStage.TERMINAL,
    )


@pytest.mark.parametrize(
    "raw",
    [
        b"PRIVATE_INVALID_JSON",
        b"[]",
        b'{"_SYSTEMD_UNIT":"x","_SYSTEMD_UNIT":"y"}',
        b"[" * 1500 + b"0" + b"]" * 1500,
    ],
)
def test_malformed_journal_is_a_bounded_failure(collection, monkeypatch, raw):
    publish(collection)
    monkeypatch.setattr(ownership, "command", lambda *_, **__: raw)
    detail = assert_failure(
        collection, GuardPredicate.JOURNAL_INVOCATION_MISMATCH, GuardStage.JOURNAL
    )
    assert "PRIVATE" not in canonical(detail).decode()


@pytest.mark.parametrize(
    "pid",
    [
        None,
        123,
        "-1",
        "0",
        str(2**31),
        ["123"],
        "0" + str(os.getpid()),
        str(os.getpid()).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")),
    ],
)
def test_journal_pid_requires_exact_bounded_metadata(collection, pid):
    publish(collection)
    collection.entries[0]["_PID"] = pid
    assert_failure(collection, GuardPredicate.JOURNAL_PID_MISMATCH, GuardStage.JOURNAL)


def test_aggregation_checks_later_units_and_preserves_first_failure(collection, monkeypatch):
    from tools.drill_managed_runtime import Drill

    original = collection.unit
    later = replace(original, name=collection.h.prefix + "-later.service")
    last = replace(original, name=collection.h.prefix + "-last.service")
    collection.h.units.update({later.name: later, last.name: last})
    inspected = []
    primary, secondary = ManagedError(Code.OWNERSHIP), ManagedError(Code.GUARD_MISSING)

    def terminal(unit, **_):
        inspected.append(unit.name)
        if unit is original:
            raise primary
        if unit is last:
            raise secondary
        return []

    monkeypatch.setattr(collection.h, "terminal_records", terminal)
    drill = Drill.__new__(Drill)
    drill.system, drill.expected_rejections, drill.documents = (
        collection.h,
        {later.name},
        documents(),
    )
    initial = dict(drill.documents)
    with pytest.raises(ManagedError) as failure:
        drill.collect_guards()
    assert failure.value is primary
    assert inspected == list(collection.h.units)
    assert drill.documents == initial


def test_polling_does_not_replace_adversarial_evidence_with_a_timeout(collection):
    primary = ManagedError(Code.OWNERSHIP)

    def fail():
        raise primary

    with pytest.raises(ManagedError) as failure:
        ownership.wait_until(fail, timeout=0)
    assert failure.value is primary


@pytest.mark.parametrize("mode", ["normal", "replayed_invocation", "overlap"])
def test_aggregate_requires_every_service_unique_invocations_and_observer_non_overlap(
    collection, tmp_path, monkeypatch, mode
):
    import core.managed_runtime.guards as guard_module
    from tools.drill_managed_runtime import Drill

    ticks = iter(range(1000, 10000, 1000))
    monkeypatch.setattr(guard_module.time, "monotonic_ns", lambda: next(ticks))
    first = collection.unit
    other_state = tmp_path / "other-state"
    other_state.mkdir(mode=0o700)
    other_profile = first.profile.model_copy(
        update={
            "unit_name": collection.h.prefix + "-second.service",
            "state": str(other_state),
        }
    )
    second = replace(
        first, name=other_profile.unit_name, profile=other_profile, invocations={}, killed={}
    )
    collection.h.units[second.name] = second
    with CallGuard(first.profile, "a" * 32) as first_guard:
        if mode == "normal":
            first_guard.finish(0 if first.role == "worker" else 1)
        invocation = "a" * 32 if mode == "replayed_invocation" else "b" * 32
        with CallGuard(second.profile, invocation) as second_guard:
            second_guard.finish(0 if second.role == "worker" else 1)
        if mode != "normal":
            first_guard.finish(0 if first.role == "worker" else 1)
    entries = [
        {
            "_SYSTEMD_UNIT": r.unit_name,
            "_SYSTEMD_INVOCATION_ID": r.invocation_id,
            "_PID": str(r.pid),
        }
        for r in (first_guard.record, second_guard.record)
    ]

    def journal(argv, **_):
        return b"".join(
            json.dumps(e).encode() + b"\n"
            for e in entries
            if argv[-1] == "_SYSTEMD_UNIT=" + e["_SYSTEMD_UNIT"]
        )

    monkeypatch.setattr(ownership, "command", journal)
    drill = Drill.__new__(Drill)
    drill.system, drill.expected_rejections, drill.documents = collection.h, set(), documents()
    header = drill.documents["runtime-identity.json"]
    drill.header = {key: getattr(header, key) for key in ("run_id", "candidate_sha", "created_at")}
    initial = dict(drill.documents)
    if mode == "replayed_invocation" or (mode == "overlap" and first.role == "observer"):
        with pytest.raises(ManagedError) as rejected:
            drill.collect_guards()
        assert rejected.value.guard_attribution.predicate == (
            GuardPredicate.INVOCATION_SET_MISMATCH
            if mode == "replayed_invocation"
            else GuardPredicate.OBSERVER_OVERLAP
        )
        assert drill.documents == initial
    else:
        drill.collect_guards()
        safety = drill.documents["safety-summary.json"]
        assert (
            safety.calls.zero() and safety.guarded_invocations == safety.complete_guard_records == 2
        )
