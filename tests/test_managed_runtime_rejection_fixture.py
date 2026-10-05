"""Independent preflight orchestration; real Linux execution remains a required CI gate."""

import argparse
import os
from dataclasses import replace
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from core.managed_runtime import ownership
from core.managed_runtime.cli import expected_environment
from core.managed_runtime.contracts import (
    Cleanup,
    CleanupStage,
    Code,
    GuardAttribution,
    GuardPredicate,
    GuardRole,
    GuardStage,
    GuardUnitLabel,
    IntegrityAttribution,
    ManagedError,
    digest,
)
from core.managed_runtime.ownership import OwnedPath, OwnedUnit, SystemdHarness
from core.managed_runtime.systemd import exec_argv, probe_argv, render
from core.recovery_drill.contracts import DrillError, Failure
from core.recovery_drill.ownership import OwnedDatabase, PostgresHarness
from tests.managed_runtime_support import ROOT, profile
from tests.test_managed_runtime_systemd import command_record, rejection_retry_snapshots
from tools import drill_managed_runtime as drill_module

TEMPLATE = (ROOT / "deploy/systemd/richman-worker.service.in").read_text()


@pytest.mark.parametrize(
    "failure",
    [
        None,
        "probe_exit",
        "invocation",
        "guard",
        "sandbox",
        "main_code",
        "restarts",
        "missing_proof",
        "stopped_state",
    ],
)
def test_independent_rejections_close_across_later_additions_without_fake_evidence(
    tmp_path, monkeypatch, failure
):
    base = profile("observer")
    h = SystemdHarness(base.run_id, "123")
    h.root = PurePosixPath(base.root)
    h.prefix = base.unit_name.removesuffix("-observer.service")
    values = {}
    events = []
    mutations = []
    database_url = (
        "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/" + base.database_name
    )

    def mapped(path):
        return tmp_path / Path(path).relative_to(h.root)

    def execute(argv, **_):
        if argv == ["systemctl", "daemon-reload"]:
            events.append("reload")
            for unit in h.units.values():
                values[unit.name]["ExecStartPre"] = command_record(probe_argv(unit.profile))
            if len(h.units) == 4:
                config = next(iter(h.units.values()))
                if failure == "invocation":
                    values[config.name]["InvocationID"] = "f" * 32
                if failure == "sandbox":
                    mapped(config.profile.state).joinpath("sandbox-unexpected.json").write_bytes(
                        b"unexpected"
                    )
                if failure == "missing_proof":
                    config.prestart_rejection = None
        elif argv[1:3] == ["--no-block", "start"]:
            unit = h.units[argv[3]]
            mutation = mutations[-1]
            env = mapped(unit.profile.environment_file).read_bytes()
            if mutation == "config":
                assert b"TRADING_ENABLED=true\n" in env
            elif mutation == "secret":
                assert b"KIS_APP_SECRET=MANAGED_FAKE_KIS_SECRET_12C\n" in env
            elif mutation == "identity":
                assert unit.profile.bundle_sha256 == "0" * 64
            values[unit.name]["ExecStartPre"] = command_record(
                probe_argv(unit.profile),
                pid=123 + len(h.units),
                code="exited",
                status="3" if failure == "probe_exit" else "2",
            )
            values[unit.name].update(ActiveState="activating", SubState="auto-restart")
            if mutation == "config" and failure in {"main_code", "restarts"}:
                values[unit.name]["ExecMainCode" if failure == "main_code" else "NRestarts"] = "1"
            events.append("start:" + mutation)
        elif argv[1] == "stop":
            events.append("stop:" + argv[2].removeprefix(h.prefix + "-"))
            if failure == "stopped_state":
                values[argv[2]]["ActiveState"] = "inactive"
        else:
            raise AssertionError("Unexpected fixture command")
        return b""

    def add(p, url, template):
        assert url == database_url and template == TEMPLATE and p.role == "worker"
        state = mapped(p.state)
        state.mkdir(parents=True)
        env = mapped(p.environment_file)
        env.parent.mkdir(parents=True, exist_ok=True)
        env.write_bytes(
            "".join(f"{k}={v}\n" for k, v in expected_environment(p, url).items()).encode()
        )
        content = render(p, worker_template=template)
        unit = OwnedUnit(
            h.pid,
            p.unit_name,
            p.role,
            p,
            OwnedPath(h.pid, env, 0, 0),
            digest(content.encode()),
            content,
        )
        values[unit.name] = {
            "ActiveState": "inactive",
            "SubState": "dead",
            "Result": "exit-code",
            "MainPID": "0",
            "ExecMainPID": "0",
            "ExecMainStatus": "0",
            "ExecMainCode": "0",
            "ExecMainStartTimestampMonotonic": "0",
            "NRestarts": "0",
            "InvocationID": str(len(h.units) + 1) * 32,
            "ExecStart": command_record(" ".join(exec_argv(p))),
            "Restart": "on-failure",
            "RestartUSec": "5s",
            "RestartPreventExitStatus": "2 3",
            "StartLimitIntervalUSec": "5min",
            "StartLimitBurst": "3",
        }
        h.units[unit.name] = unit
        h.reload()
        return unit

    original_mutation = drill_module.mutate_rejection

    def mutate(p, mutation):
        mutations.append(mutation)
        original_mutation(p, mutation)

    def records(unit):
        if failure == "guard" and len(h.units) == 4 and unit.name.endswith("-config.service"):
            return [Mock()]
        return []

    def retries(check, **_):
        unit = list(h.units.values())[-1]
        for snapshot in rejection_retry_snapshots(unit, values[unit.name]):
            values[unit.name].update(snapshot)
            events.append("poll:" + unit.name)
            if check():
                return True
        raise AssertionError("Missing terminal rejection")

    monkeypatch.setattr(ownership, "command", execute)
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "add", add)
    monkeypatch.setattr(h, "validate", lambda unit: values[unit.name])
    monkeypatch.setattr(h, "validate_identity", lambda unit: values[unit.name])
    monkeypatch.setattr(h, "records", records)
    monkeypatch.setattr(h, "empty_cgroup", lambda _: None)
    monkeypatch.setattr(drill_module, "Path", mapped)
    monkeypatch.setattr(drill_module, "mutate_rejection", mutate)
    monkeypatch.setattr(drill_module, "wait_until", lambda check, **_: check())
    monkeypatch.setattr(ownership, "wait_until", retries)
    drill = drill_module.Drill.__new__(drill_module.Drill)
    drill.system = h
    drill.documents = {}
    drill.cases = []
    drill.expected_rejections = set()
    diagnostic = drill_module.FixtureDiagnostic()
    if failure:
        with pytest.raises(ManagedError) as rejected:
            drill_module.rejection_closeout_fixture(drill, base, database_url, TEMPLATE, diagnostic)
        if failure in {"probe_exit", "main_code", "restarts"}:
            detail = rejected.value.integrity_attribution
            assert rejected.value.code == Code.INTEGRITY
            assert detail.stage == GuardStage.INITIAL_REJECTION
            assert (
                detail.predicate
                == {
                    "probe_exit": GuardPredicate.PRESTART_EXIT_MISMATCH,
                    "main_code": GuardPredicate.MAIN_EXECUTION_OBSERVED,
                    "restarts": GuardPredicate.REJECTION_RESTART_MISMATCH,
                }[failure]
            )
            assert diagnostic.stage == drill_module.FixtureStage.INITIAL_REJECTION
        elif failure == "missing_proof":
            assert (
                rejected.value.guard_attribution.predicate == GuardPredicate.PRESTART_PROOF_MISSING
            )
            assert diagnostic.stage == drill_module.FixtureStage.CLOSEOUT_AFTER_RELOAD
        elif failure == "stopped_state":
            assert (
                rejected.value.guard_attribution.predicate
                == GuardPredicate.REJECTION_STATE_MISMATCH
            )
            assert diagnostic.stage == drill_module.FixtureStage.CLOSEOUT_AFTER_STOP
    else:
        drill_module.rejection_closeout_fixture(drill, base, database_url, TEMPLATE, diagnostic)
        assert mutations == ["config", "secret", "path", "identity"]
        assert events.count("reload") == 5
        assert sum(event.startswith("start:") for event in events) == 4
        assert sum(event.startswith("stop:") for event in events) == 4
        assert all(unit.prestart_rejection is not None for unit in h.units.values())
        assert all(len(unit.prestart_rejection.attempts) == 3 for unit in h.units.values())
        assert all(unit.prestart_rejection.n_restarts == 3 for unit in h.units.values())
        assert all(values[unit.name]["ActiveState"] == "failed" for unit in h.units.values())
        assert not list(tmp_path.rglob("guards"))
    assert drill.documents == {} and drill.cases == []


def test_required_preflight_runs_all_rejections_before_injected_policy_and_cleanup():
    source = (ROOT / "tools/drill_managed_runtime.py").read_text()
    fixture = source.split("def observer_policy_fixture", 1)[1]
    assert (
        fixture.index("rejection_closeout_fixture(")
        < fixture.index("with patch(")
        < fixture.index("drill.close()")
    )
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    assert workflow.index("--observer-policy-fixture-only") < workflow.index(
        "Required actual systemd managed runtime"
    )


@pytest.mark.parametrize("gate", list(drill_module.PreflightGate))
def test_failed_gate_blocks_later_gates_and_preserves_first_failure_during_cleanup(
    monkeypatch, capsys, gate
):
    base = profile()

    class FixturePath(PurePosixPath):
        def read_bytes(self):
            return b"owned receipt"

    events = []
    system = SimpleNamespace(
        root=FixturePath(base.root),
        prefix=base.unit_name.removesuffix("-observer.service"),
        account=object(),
        open=lambda: None,
        protect_release=lambda _: None,
        validate_account=lambda: SimpleNamespace(uid=1001, gid=1001),
    )
    fake = SimpleNamespace(
        header={"run_id": base.run_id},
        system=system,
        cleanup=Cleanup(),
        cleanup_failure_stage=None,
    )
    primary = IntegrityAttribution(
        unit_label=GuardUnitLabel.CONFIG,
        role=GuardRole.WORKER,
        predicate=GuardPredicate.MAIN_EXECUTION_OBSERVED,
    )

    def reject(_drill, _profile, _url, _template, diagnostic):
        events.append("A")
        diagnostic.at(drill_module.FixtureStage.INITIAL_REJECTION)
        if gate == drill_module.PreflightGate.A:
            raise ManagedError(Code.INTEGRITY, integrity_attribution=primary)

    timer = SimpleNamespace(name="timer", verified=False)

    def terminals(_drill, diagnostic):
        events.append("B")
        diagnostic.gate = drill_module.PreflightGate.B
        diagnostic.at(drill_module.FixtureStage.OBSERVER_SIGKILL)
        if gate == drill_module.PreflightGate.B:
            raise ManagedError(
                Code.GUARD_MISSING,
                guard_attribution=GuardAttribution(
                    unit_label=GuardUnitLabel.OBSERVE_CRASH,
                    role=GuardRole.OBSERVER,
                    stage=GuardStage.JOURNAL,
                    predicate=GuardPredicate.JOURNAL_PID_MISMATCH,
                ),
            )
        return SimpleNamespace(name="observer"), timer

    def validate(_):
        events.append("C")
        return {"Triggers": "wrong"}

    system.validate = validate

    def close():
        events.append("CLEANUP")
        fake.cleanup_failure_stage = CleanupStage.STOP_UNITS
        raise RuntimeError("PRIVATE_CLEANUP_MESSAGE_CANARY")

    fake.close = close
    monkeypatch.setattr(drill_module, "Drill", lambda _: fake)
    monkeypatch.setattr(
        drill_module,
        "verify",
        lambda *_, **__: SimpleNamespace(
            manifest={"build_id": "richman-" + "a" * 64, "wheel": {"sha256": "b" * 64}},
            files={"systemd/richman-worker.service.in": TEMPLATE.encode()},
            bundle_digest="c" * 64,
            manifest_digest="d" * 64,
        ),
    )
    monkeypatch.setattr(drill_module, "install", lambda *_, **__: None)
    monkeypatch.setattr(drill_module, "rejection_closeout_fixture", reject)
    monkeypatch.setattr(drill_module, "guard_terminal_fixture", terminals)
    assert (
        drill_module.observer_policy_fixture(
            argparse.Namespace(
                bundle=FixturePath("/bundle"),
                expected_source_sha=base.candidate_sha,
                expected_bundle_digest="c" * 64,
            )
        )
        == 1
    )
    expected = {"A": ["A", "CLEANUP"], "B": ["A", "B", "CLEANUP"], "C": ["A", "B", "C", "CLEANUP"]}
    assert events == expected[gate.value]
    output = capsys.readouterr().out
    assert "MANAGED_PREFLIGHT GATE=" + gate.value + " RESULT=FAIL" in output
    assert "CLEANUP_STAGE=STOP_UNITS" in output
    assert "PRIVATE" not in output and "_PID=" not in output and "/var/" not in output
    if gate == drill_module.PreflightGate.A:
        assert "INTEGRITY_FAILURE" in output and "MAIN_EXECUTION_OBSERVED" in output
        assert "STAGE=INITIAL_REJECTION" in output
    elif gate == drill_module.PreflightGate.B:
        assert "GUARD_FAILURE" in output and "STAGE=OBSERVER_SIGKILL" in output
    else:
        assert "STAGE=TIMER_POLICY" in output and "PREDICATE=TIMER_TARGET" in output


def test_remove_requires_stop_witness_and_rechecks_empty_cgroups_before_deletion(
    tmp_path, monkeypatch
):
    h = SystemdHarness(profile().run_id, "123")
    p = profile()
    fragment = tmp_path / "owned.service"
    fragment.write_bytes(b"owned")
    unit = OwnedUnit(h.pid, p.unit_name, p.role, p, OwnedPath(h.pid, fragment, 0, 0), "a" * 64, "")
    h.units[unit.name] = unit
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "validate_identity", lambda _: {"ActiveState": "failed"})
    execute = Mock(side_effect=AssertionError("Deletion must remain blocked"))
    monkeypatch.setattr(ownership, "command", execute)
    with pytest.raises(ManagedError, match=Code.CLEANUP.value):
        h.remove()
    unit.empty_verified = True
    monkeypatch.setattr(h, "empty_cgroup", Mock(side_effect=ManagedError(Code.CLEANUP)))
    with pytest.raises(ManagedError, match=Code.CLEANUP.value):
        h.remove()
    assert fragment.read_bytes() == b"owned"
    execute.assert_not_called()


def test_copied_database_capability_fails_before_connection_or_cleanup():
    run_id = uuid4()
    engine = Mock()
    cap = OwnedDatabase(
        run_id,
        os.getpid(),
        "richman_recovery_" + "a" * 32,
        1,
        "richman",
        "a" * 64,
        "b" * 64,
        b"c" * 32,
        engine,
        Mock(),
        "d" * 64,
    )
    harness = PostgresHarness.__new__(PostgresHarness)
    harness.run_id, harness.binding, harness.registry = run_id, "d" * 64, {cap.name: cap}
    for action in (harness.validate, harness.quiescent):
        with pytest.raises(DrillError) as rejected:
            action(replace(cap))
        assert rejected.value.code == Failure.OWNERSHIP
    engine.connect.assert_not_called()
