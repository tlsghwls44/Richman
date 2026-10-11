import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from core.managed_runtime.contracts import (
    PROBE_EXIT_CODES,
    Calls,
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
    PolicyAttribution,
    PolicyPredicate,
    PolicyRole,
    PolicyStage,
    ProbeStage,
    ResultEvidence,
    canonical,
)
from core.managed_runtime.evidence import MODELS, verify_evidence, write_evidence
from core.managed_runtime.guard_probe import ProbeDiagnostic
from core.observability.files import LocalFileError
from tests.managed_runtime_support import SHA, complete_cleanup, documents


def test_exact_eight_files_roundtrip(tmp_path):
    root = tmp_path / "evidence"
    write_evidence(root, documents(), complete_cleanup())
    assert {p.name for p in root.iterdir()} == set(MODELS)
    result = verify_evidence(root, SHA)
    assert result["result.json"].result == "PASS"
    assert result["result.json"].unexpected_env_keys == ()
    assert result["result.json"].observed_bpf_attach_types == ()
    assert result["result.json"].probe_failure_stage is None
    assert result["result.json"].probe_exit_code is None
    assert result["result.json"].policy_attribution is None
    assert result["result.json"].guard_attribution is None
    assert result["result.json"].cleanup_failure_stage is None
    assert b"policy_attribution" not in (root / "result.json").read_bytes()
    assert b"guard_attribution" not in (root / "result.json").read_bytes()
    observations = result["unit-policy.json"].sandbox_observations
    assert len(observations) == 2
    assert all(
        observation.observed_bpf_attach_types == ("cgroup_inet_egress", "cgroup_inet_ingress")
        and not observation.bind4_observed
        and not observation.bind6_observed
        for observation in observations
    )
    for path in root.iterdir():
        assert path.read_bytes() == canonical(json.loads(path.read_bytes()))
    assert b"ownership_token" not in b"".join(p.read_bytes() for p in root.iterdir())


def test_bounded_policy_and_cleanup_attribution_keeps_eight_file_failure(tmp_path):
    detail = PolicyAttribution(
        role=PolicyRole.OBSERVER,
        stage=PolicyStage.EFFECTIVE,
        predicate=PolicyPredicate.PROTECT_SYSTEM,
    )
    root = tmp_path / "failure"
    write_evidence(
        root,
        documents(),
        Cleanup(),
        (Code.POLICY, Code.CLEANUP),
        policy_attribution=detail,
        cleanup_failure_stage=CleanupStage.STOP_UNITS,
    )
    assert {p.name for p in root.iterdir()} == set(MODELS)
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.result == "FAIL" and result.failure_codes == (Code.POLICY, Code.CLEANUP)
    assert result.policy_attribution == detail
    assert result.cleanup_failure_stage == CleanupStage.STOP_UNITS
    with pytest.raises(ManagedError):
        verify_evidence(root, SHA)
    payload = (root / "result.json").read_bytes()
    assert b"systemctl" not in payload and b"/run/systemd" not in payload


def test_policy_detail_cannot_make_pass_or_attach_to_unrelated_failure(tmp_path):
    detail = PolicyAttribution(
        role=PolicyRole.TIMER,
        stage=PolicyStage.EFFECTIVE,
        predicate=PolicyPredicate.TRIGGERS,
    )
    for failures in ((), (Code.COMMAND,)):
        with pytest.raises((ManagedError, ValidationError)):
            write_evidence(
                tmp_path / ("pass" if not failures else "other"),
                documents(),
                complete_cleanup(),
                failures,
                policy_attribution=detail,
            )


@pytest.mark.parametrize(
    "code,predicate",
    [
        (Code.GUARD_MISSING, GuardPredicate.JOURNAL_PID_MISMATCH),
        (Code.GUARD, GuardPredicate.GUARD_NONZERO),
    ],
)
def test_guard_failure_metadata_is_bounded_in_exact_eight_files(tmp_path, code, predicate):
    detail = GuardAttribution(
        unit_label=GuardUnitLabel.CRASH,
        role=GuardRole.WORKER,
        stage=GuardStage.TERMINAL,
        predicate=predicate,
        code=code,
    )
    root = tmp_path / "failure"
    write_evidence(root, documents(), Cleanup(), (code,), guard_attribution=detail)
    assert {path.name for path in root.iterdir()} == set(MODELS)
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.guard_attribution == detail and result.result == "FAIL"
    with pytest.raises(ManagedError):
        verify_evidence(root, SHA)
    payload = (root / "result.json").read_bytes()
    assert b'"pid":' not in payload and b'"_PID":' not in payload
    assert b"journalctl" not in payload and b"/var/" not in payload


@pytest.mark.parametrize(
    "update",
    [
        {"unit_label": "PRIVATE_UNIT_CANARY"},
        {"role": "TIMER"},
        {"stage": "PRIVATE_STAGE_CANARY"},
        {"predicate": "PRIVATE_MESSAGE_CANARY"},
        {"pid": 123},
        {"path": "/var/private"},
        {"raw_journal": "PRIVATE_SECRET_CANARY"},
        {"expected_count": -1, "observed_count": 0},
        {"expected_count": 1, "observed_count": 4097},
        {"expected_count": "1", "observed_count": 0},
        {"expected_count": 1},
        {"code": Code.GUARD},
    ],
)
def test_guard_failure_metadata_rejects_unbounded_or_unrelated_fields(update):
    with pytest.raises((ValidationError, ManagedError)):
        GuardAttribution.model_validate(
            {
                "unit_label": GuardUnitLabel.WORKER,
                "role": GuardRole.WORKER,
                "stage": GuardStage.RECORDS,
                "predicate": GuardPredicate.RECORD_MISSING,
                **update,
            }
        )


@pytest.mark.parametrize("failures", [(), (Code.POLICY,), (Code.GUARD,)])
def test_guard_metadata_cannot_make_pass_or_attach_to_another_code(tmp_path, failures):
    detail = GuardAttribution(
        unit_label=GuardUnitLabel.WORKER,
        role=GuardRole.WORKER,
        stage=GuardStage.RECORDS,
        predicate=GuardPredicate.RECORD_MISSING,
    )
    with pytest.raises((ManagedError, ValidationError)):
        write_evidence(
            tmp_path / "invalid",
            documents(),
            complete_cleanup(),
            failures,
            guard_attribution=detail,
        )


@pytest.mark.parametrize("kind", ["guard", "integrity"])
def test_first_guard_failure_survives_secondary_cleanup_failure(
    tmp_path, monkeypatch, capsys, kind
):
    import tools.drill_managed_runtime as drill_module

    values = documents()
    first = values["runtime-identity.json"]
    primary = GuardAttribution(
        unit_label=GuardUnitLabel.WORKER,
        role=GuardRole.WORKER,
        stage=GuardStage.JOURNAL,
        predicate=GuardPredicate.JOURNAL_PID_MISMATCH,
        expected_count=1,
        observed_count=0,
    )
    secondary = primary.model_copy(
        update={"unit_label": GuardUnitLabel.OBSERVE, "role": GuardRole.OBSERVER}
    )

    class FailingDrill:
        def __init__(self, _args):
            self.header = {
                "run_id": first.run_id,
                "candidate_sha": first.candidate_sha,
                "created_at": first.created_at,
            }
            self.documents, self.cases, self.cleanup = values, [], Cleanup()
            self.cleanup_failure_stage = None
            self.system = SimpleNamespace(account=object())
            self.observed_bpf_attach_types, self.unexpected_env_keys = (), ()
            self.probe_diagnostic = None

        def run(self):
            if kind == "integrity":
                raise ManagedError(
                    Code.INTEGRITY,
                    integrity_attribution=IntegrityAttribution(
                        unit_label=GuardUnitLabel.CONFIG,
                        role=GuardRole.WORKER,
                        predicate=GuardPredicate.MAIN_EXECUTION_OBSERVED,
                    ),
                )
            raise ManagedError(Code.GUARD_MISSING, guard_attribution=primary)

        def close(self):
            self.cleanup_failure_stage = CleanupStage.STOP_UNITS
            raise ManagedError(Code.GUARD_MISSING, guard_attribution=secondary)

    monkeypatch.setattr(drill_module, "Drill", FailingDrill)
    root = tmp_path / "failure"
    assert (
        drill_module.main(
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
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.failure_codes == (
        Code.INTEGRITY if kind == "integrity" else Code.GUARD_MISSING,
        Code.CLEANUP,
    )
    if kind == "integrity":
        assert result.integrity_attribution.predicate == GuardPredicate.MAIN_EXECUTION_OBSERVED
        assert result.guard_attribution is None
    else:
        assert result.guard_attribution == primary
    assert result.cleanup_failure_stage == CleanupStage.STOP_UNITS
    output = capsys.readouterr().out
    if kind == "integrity":
        assert "UNIT_LABEL=CONFIG" in output and "MAIN_EXECUTION_OBSERVED" in output
    else:
        assert "UNIT_LABEL=WORKER" in output and "JOURNAL_PID_MISMATCH" in output
    assert "UNIT_LABEL=OBSERVE" not in output
    assert "PRIVATE" not in output and "_PID=" not in output and str(tmp_path) not in output


def test_integrity_attribution_remains_enum_only_in_exact_eight_files(tmp_path):
    detail = IntegrityAttribution(
        unit_label=GuardUnitLabel.CONFIG,
        role=GuardRole.WORKER,
        predicate=GuardPredicate.REJECTION_RESTART_MISMATCH,
    )
    root = tmp_path / "bounded-failure"
    write_evidence(root, documents(), Cleanup(), (Code.INTEGRITY,), integrity_attribution=detail)
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.integrity_attribution == detail
    assert len(list(root.iterdir())) == len(MODELS) == 8
    for update in ({"predicate": "PRIVATE_CANARY"}, {"pid": 123}, {"path": "/PRIVATE"}):
        with pytest.raises((ManagedError, ValidationError)):
            IntegrityAttribution.model_validate({**detail.model_dump(), **update})
    with pytest.raises((ManagedError, ValidationError)):
        write_evidence(
            tmp_path / "pass", documents(), complete_cleanup(), integrity_attribution=detail
        )


@pytest.mark.parametrize("index", range(39))
@pytest.mark.parametrize("field", ["after_rows", "after_sha256"])
def test_each_authority_table_must_remain_exact_before_pass(tmp_path, index, field):
    values = documents()
    authority = values["authority-summary.json"]
    tables = list(authority.tables)
    table = tables[index]
    tables[index] = table.model_copy(
        update={field: table.before_rows + 1 if field == "after_rows" else "f" * 64}
    )
    values["authority-summary.json"] = authority.model_copy(update={"tables": tuple(tables)})
    with pytest.raises(ManagedError):
        write_evidence(tmp_path / "invalid", values, complete_cleanup())


@pytest.mark.parametrize(
    "field,value",
    [
        ("catalog_equal", False),
        ("acl_equal", False),
        ("original_operations_equal", False),
        ("observer_authority_equal", False),
        ("unknown_after", 0),
        ("unknown_digest_after", "f" * 64),
        ("external_inventory_after", "f" * 64),
    ],
)
def test_authority_acl_unknown_and_external_inventory_cannot_be_relaxed(tmp_path, field, value):
    values = documents()
    values["authority-summary.json"] = values["authority-summary.json"].model_copy(
        update={field: value}
    )
    with pytest.raises(ManagedError):
        write_evidence(tmp_path / "invalid", values, complete_cleanup())


@pytest.mark.parametrize("stage,status", list(PROBE_EXIT_CODES.items()))
def test_probe_stage_failure_is_bounded_in_existing_result(tmp_path, stage, status):
    root = tmp_path / "failure"
    write_evidence(
        root,
        documents(),
        Cleanup(),
        (Code.COMMAND,),
        probe_failure_stage=stage,
        probe_exit_code=status,
    )
    assert {p.name for p in root.iterdir()} == set(MODELS)
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert (result.probe_failure_stage, result.probe_exit_code) == (stage, status)
    payload = b"".join(p.read_bytes() for p in root.iterdir())
    assert b"PRIVATE_STDERR" not in payload
    assert b"ci_disposable_only" not in payload


@pytest.mark.parametrize(
    "stage,status",
    [
        (ProbeStage.PROFILE, 22),
        (ProbeStage.SPAWN, 1),
        (ProbeStage.SUCCESS_MARKER, 1),
        (None, 1),
        (ProbeStage.UNKNOWN, 0),
        (ProbeStage.UNKNOWN, 256),
        ("PRIVATE_STDERR", 1),
    ],
)
def test_probe_stage_contract_rejects_unbound_or_unbounded_status(tmp_path, stage, status):
    with pytest.raises((ManagedError, ValidationError)):
        write_evidence(
            tmp_path / "failure",
            documents(),
            Cleanup(),
            (Code.COMMAND,),
            probe_failure_stage=stage,
            probe_exit_code=status,
        )


def test_probe_spawn_exception_is_redacted_in_failure_evidence(tmp_path, monkeypatch, capsys):
    import tools.drill_managed_runtime as drill_module

    values = documents()
    first = values["runtime-identity.json"]
    canary = "PRIVATE_SPAWN_PASSWORD"

    class FailingDrill:
        def __init__(self, _args):
            self.header = {
                "run_id": first.run_id,
                "candidate_sha": first.candidate_sha,
                "created_at": first.created_at,
            }
            self.documents = values
            self.cases = []
            self.cleanup = Cleanup()
            self.system = SimpleNamespace(account=None)
            self.observed_bpf_attach_types = ()
            self.unexpected_env_keys = ()
            self.probe_diagnostic = ProbeDiagnostic(ProbeStage.SPAWN)

        def run(self):
            raise OSError(canary)

    monkeypatch.setattr(drill_module, "Drill", FailingDrill)
    root = tmp_path / "failure"
    assert (
        drill_module.main(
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
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.failure_codes == (Code.COMMAND,)
    assert result.probe_failure_stage == ProbeStage.SPAWN
    assert result.probe_exit_code is None
    assert canary not in capsys.readouterr().out
    assert canary.encode() not in b"".join(p.read_bytes() for p in root.iterdir())


@pytest.mark.parametrize(
    "stage,predicate",
    [
        (PolicyStage.EFFECTIVE, PolicyPredicate.TRIGGERS),
        (PolicyStage.SHOW, PolicyPredicate.SHOW_DUPLICATE_PROPERTY),
    ],
)
def test_policy_failure_stays_primary_when_cleanup_fails(tmp_path, monkeypatch, stage, predicate):
    import tools.drill_managed_runtime as drill_module

    values = documents()
    first = values["runtime-identity.json"]
    detail = PolicyAttribution(
        role=PolicyRole.TIMER,
        stage=stage,
        predicate=predicate,
    )

    class FailingDrill:
        def __init__(self, _args):
            self.header = {
                "run_id": first.run_id,
                "candidate_sha": first.candidate_sha,
                "created_at": first.created_at,
            }
            self.documents = values
            self.cases = []
            self.cleanup = Cleanup()
            self.cleanup_failure_stage = None
            self.system = SimpleNamespace(account=object())
            self.observed_bpf_attach_types = ()
            self.unexpected_env_keys = ()
            self.probe_diagnostic = None

        def run(self):
            raise ManagedError(Code.POLICY, policy_attribution=detail)

        def close(self):
            self.cleanup_failure_stage = CleanupStage.STOP_UNITS
            raise ManagedError(Code.CLEANUP)

    monkeypatch.setattr(drill_module, "Drill", FailingDrill)
    root = tmp_path / "failure"
    assert (
        drill_module.main(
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
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.failure_codes == (Code.POLICY, Code.CLEANUP)
    assert result.policy_attribution == detail
    assert result.cleanup_failure_stage == CleanupStage.STOP_UNITS


@pytest.mark.parametrize(
    "kind", ["missing", "extra", "bytes", "duplicate", "unknown", "sha", "run", "mode"]
)
def test_tampering_is_never_a_pass(tmp_path, kind):
    root = tmp_path / "evidence"
    write_evidence(root, documents(), complete_cleanup())
    target = root / "safety-summary.json"
    if kind == "missing":
        target.unlink()
    elif kind == "extra":
        (root / "raw.log").write_bytes(b"extra")
    elif kind == "bytes":
        target.write_bytes(target.read_bytes() + b" ")
    elif kind == "duplicate":
        target.write_bytes(
            target.read_bytes().replace(
                b'"schema_version":1', b'"schema_version":1,"schema_version":1'
            )
        )
    elif kind == "mode":
        # A directory at a member path is rejected on both local platforms.
        target.unlink()
        target.mkdir()
    else:
        value = json.loads(target.read_bytes())
        if kind == "unknown":
            value["DSN"] = "forbidden"
        elif kind == "sha":
            value["candidate_sha"] = "0" * 40
        else:
            value["run_id"] = "00000000-0000-4000-8000-000000000000"
        target.write_bytes(canonical(value))
    with pytest.raises((ManagedError, LocalFileError)):
        verify_evidence(root, SHA)


@pytest.mark.parametrize("field", [k for k in Cleanup.model_fields if k != "completed_at"])
def test_each_cleanup_proof_is_required_for_pass(tmp_path, field):
    with pytest.raises((ManagedError, ValueError)):
        write_evidence(
            tmp_path / "evidence", documents(), complete_cleanup().model_copy(update={field: False})
        )


@pytest.mark.parametrize(
    "name,update",
    [
        ("safety-summary.json", {"complete_guard_records": 0}),
        ("safety-summary.json", {"guard_coverage_sha256": "0" * 64}),
        ("safety-summary.json", {"calls": Calls(provider=1)}),
        ("scheduling-results.json", {"degraded_not_ready": False}),
        ("scheduling-results.json", {"normal_completed": 0}),
        ("authority-summary.json", {"unknown_after": 0}),
        ("authority-summary.json", {"tables": ()}),
        ("lifecycle-results.json", {"cases": ()}),
        ("runtime-identity.json", {"release": None}),
    ],
)
def test_missing_actual_acceptance_proof_rejected(tmp_path, name, update):
    values = documents()
    values[name] = values[name].model_copy(update=update)
    with pytest.raises(ManagedError):
        write_evidence(tmp_path / "evidence", values, complete_cleanup())


@pytest.mark.parametrize(
    "field",
    [
        "seccomp_policy_verified",
        "no_new_privileges_verified",
        "ipv4_bind_denied",
        "ipv6_bind_denied",
        "listen_denied",
        "postgres_connected",
        "unix_ipc_succeeded",
    ],
)
def test_missing_bind_hooks_without_each_behavioral_proof_fail(tmp_path, field):
    values = documents()
    units = values["unit-policy.json"]
    observations = list(units.sandbox_observations)
    observations[0] = observations[0].model_copy(update={field: False})
    values["unit-policy.json"] = units.model_copy(
        update={"sandbox_observations": tuple(observations)}
    )
    with pytest.raises(ManagedError):
        write_evidence(tmp_path / "evidence", values, complete_cleanup())


@pytest.mark.parametrize("missing", ["cgroup_inet_ingress", "cgroup_inet_egress"])
def test_bpf_ingress_and_egress_still_mandatory_in_pass_evidence(tmp_path, missing):
    values = documents()
    units = values["unit-policy.json"]
    observations = tuple(
        observation.model_copy(
            update={
                "observed_bpf_attach_types": tuple(
                    name for name in observation.observed_bpf_attach_types if name != missing
                )
            }
        )
        for observation in units.sandbox_observations
    )
    values["unit-policy.json"] = units.model_copy(update={"sandbox_observations": observations})
    with pytest.raises(ManagedError):
        write_evidence(tmp_path / "evidence", values, complete_cleanup())


@pytest.mark.parametrize(
    "code",
    [
        Code.SYSTEMD,
        Code.SYSTEMD_BPF_QUERY_FAILED,
        Code.SYSTEMD_BPF_RESULT_REJECTED,
        Code.SYSTEMD_BPF_INGRESS_MISSING,
        Code.SYSTEMD_BPF_EGRESS_MISSING,
        Code.SYSTEMD_BPF_BIND4_MISSING,
        Code.SYSTEMD_BPF_BIND6_MISSING,
    ],
)
def test_safe_failure_evidence_cannot_be_accepted(tmp_path, code):
    root = tmp_path / "failure"
    write_evidence(root, documents(), Cleanup(), (code,))
    assert {path.name for path in root.iterdir()} == set(MODELS)
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.result == "FAIL"
    assert result.failure_codes == (code,)
    with pytest.raises(ManagedError):
        verify_evidence(root, SHA)


def test_bounded_config_key_names_are_only_in_existing_failure_result(tmp_path):
    root = tmp_path / "failure"
    write_evidence(
        root,
        documents(),
        Cleanup(),
        (Code.CONFIG_ENV_KEYS,),
        unexpected_env_keys=("KIS_APP_SECRET", "LC_CTYPE"),
    )
    assert {p.name for p in root.iterdir()} == set(MODELS)
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.failure_codes == (Code.CONFIG_ENV_KEYS,)
    assert result.unexpected_env_keys == ("KIS_APP_SECRET", "LC_CTYPE")
    payload = b"".join(p.read_bytes() for p in root.iterdir())
    assert b"NEVER_RENDER_THIS_SECRET" not in payload
    assert b"DATABASE_URL=postgresql" not in payload
    with pytest.raises(ValidationError):
        ResultEvidence.model_validate(
            {**result.model_dump(), "raw_environment": "SECRET_ENV_VALUE"}
        )


@pytest.mark.parametrize(
    "keys",
    [
        ("Z_KEY", "A_KEY"),
        ("A_KEY", "A_KEY"),
        ("BAD=NAME",),
        ("X" * 65,),
        tuple(f"KEY_{n:02}" for n in range(17)),
    ],
)
def test_config_key_evidence_requires_strict_sorted_bounded_names(tmp_path, keys):
    with pytest.raises((ManagedError, ValidationError)):
        write_evidence(
            tmp_path / "failure",
            documents(),
            Cleanup(),
            (Code.CONFIG_ENV_KEYS,),
            unexpected_env_keys=keys,
        )


def test_bounded_bpf_names_are_only_in_existing_failure_result(tmp_path):
    root = tmp_path / "failure"
    write_evidence(
        root,
        documents(),
        Cleanup(),
        (Code.SYSTEMD_BPF_BIND4_MISSING,),
        observed_bpf_attach_types=("bind6", "egress", "ingress"),
    )
    assert {p.name for p in root.iterdir()} == set(MODELS)
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.observed_bpf_attach_types == ("bind6", "egress", "ingress")
    payload = b"".join(p.read_bytes() for p in root.iterdir())
    assert b'"attach_type":' not in payload
    assert b"program_id" not in payload
    assert b"/sys/fs/cgroup" not in payload
    with pytest.raises(ValidationError):
        ResultEvidence.model_validate({**result.model_dump(), "raw_bpftool_json": "secret"})


@pytest.mark.parametrize(
    "names",
    [
        ("ingress", "egress"),
        ("ingress", "ingress"),
        ("bind/4",),
        ("x" * 65,),
        tuple(f"type_{n:02}" for n in range(33)),
    ],
)
def test_bpf_result_requires_strict_sorted_bounded_names(tmp_path, names):
    with pytest.raises((ManagedError, ValidationError)):
        write_evidence(
            tmp_path / "failure",
            documents(),
            Cleanup(),
            (Code.SYSTEMD_BPF_BIND4_MISSING,),
            observed_bpf_attach_types=names,
        )


@pytest.mark.parametrize(
    "code",
    [Code.SYSTEMD_BPF_QUERY_FAILED, Code.SYSTEMD_BPF_RESULT_REJECTED, Code.SYSTEMD],
)
def test_bpf_names_require_missing_hook_failure(tmp_path, code):
    with pytest.raises((ManagedError, ValidationError)):
        write_evidence(
            tmp_path / "failure",
            documents(),
            Cleanup(),
            (code,),
            observed_bpf_attach_types=("ingress",),
        )


def test_drill_publishes_bpf_failure_names_in_result(tmp_path, monkeypatch):
    import tools.drill_managed_runtime as drill_module

    values = documents()
    first = values["runtime-identity.json"]

    class FailingDrill:
        def __init__(self, _args):
            self.header = {
                "run_id": first.run_id,
                "candidate_sha": first.candidate_sha,
                "created_at": first.created_at,
            }
            self.documents = values
            self.cases = []
            self.cleanup = Cleanup()
            self.system = SimpleNamespace(account=None)
            self.observed_bpf_attach_types = ()
            self.unexpected_env_keys = ()
            self.probe_diagnostic = None

        def run(self):
            raise ManagedError(
                Code.SYSTEMD_BPF_BIND4_MISSING,
                observed_bpf_attach_types=("ingress", "bind6", "egress", "egress"),
            )

    monkeypatch.setattr(drill_module, "Drill", FailingDrill)
    root = tmp_path / "failure"
    assert (
        drill_module.main(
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
    assert len(list(root.iterdir())) == 8
    result = verify_evidence(root, SHA, require_pass=False)["result.json"]
    assert result.failure_codes == (Code.SYSTEMD_BPF_BIND4_MISSING,)
    assert result.observed_bpf_attach_types == ("bind6", "egress", "ingress")


def test_pass_evidence_rejects_config_key_diagnostic(tmp_path):
    with pytest.raises((ManagedError, ValidationError)):
        write_evidence(
            tmp_path / "evidence",
            documents(),
            complete_cleanup(),
            unexpected_env_keys=("LC_CTYPE",),
        )


def test_overlap_cannot_be_hidden_by_max_concurrent_flag(tmp_path):
    values = documents()
    schedule = values["scheduling-results.json"]
    invocations = list(schedule.invocations)
    invocations[1] = invocations[1].model_copy(update={"start_us": invocations[0].start_us})
    values["scheduling-results.json"] = schedule.model_copy(
        update={"invocations": tuple(invocations)}
    )
    with pytest.raises(ManagedError):
        write_evidence(tmp_path / "evidence", values, complete_cleanup())
    assert not (tmp_path / "evidence").exists()
