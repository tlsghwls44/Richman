"""Metadata fixtures only; they do not claim an actual systemd acceptance."""

from pathlib import Path
from uuid import uuid4

from core.managed_runtime.contracts import (
    AuthorityEvidence,
    Calls,
    Case,
    Cleanup,
    Header,
    Invocation,
    LifecycleEvidence,
    Profile,
    ReleaseIdentity,
    RuntimeEvidence,
    SafetyEvidence,
    SandboxObservation,
    SchedulingEvidence,
    TableComparison,
    UnitEvidence,
    UnitPolicy,
    utc_now,
)
from core.managed_runtime.evidence import REQUIRED_CASES
from core.managed_runtime.guards import COVERAGE_SHA256
from core.recovery_drill.inventory import TABLES

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def profile(role="observer", **updates):
    root = "/var/lib/richman-p12c-fixture"
    values = dict(
        run_id=str(uuid4()),
        candidate_sha=SHA,
        role=role,
        unit_name="richman-p12c-123-" + "a" * 32 + "-" + role + ".service",
        root=root,
        release=root + "/releases/richman-" + "b" * 64,
        control=root + "/control",
        working_directory=root + "/control/cwd",
        environment_file=root + "/control/" + role + ".env",
        state=root + "/state/" + role,
        metrics=root + "/metrics/" + role if role == "observer" else None,
        uid=1001,
        gid=1001,
        runtime_scope=str(uuid4()),
        host_reference=str(uuid4()),
        database_name="richman_recovery_" + "c" * 32,
        database_binding_sha256="d" * 64,
        bundle_sha256="e" * 64,
        manifest_sha256="f" * 64,
        wheel_sha256="1" * 64,
        receipt_sha256="2" * 64,
        interval_seconds=5,
    )
    values.update(updates)
    return Profile(**values)


def local_profile(tmp_path, role="observer"):
    (tmp_path / "state").mkdir(mode=0o700, exist_ok=True)
    return profile(role).model_copy(
        update={
            "state": str(tmp_path / "state"),
            "metrics": str(tmp_path / "metrics") if role == "observer" else None,
        }
    )


def complete_cleanup():
    return Cleanup(
        **{key: utc_now() if key == "completed_at" else True for key in Cleanup.model_fields}
    )


def documents() -> dict[str, Header]:
    header = dict(run_id=str(uuid4()), candidate_sha=SHA, created_at=utc_now())
    return {
        "runtime-identity.json": RuntimeEvidence(
            **header,
            ci_run="123",
            ci_attempt="1",
            checkout_sha=SHA,
            release=ReleaseIdentity(
                build_id="richman-" + "b" * 64,
                source_sha=SHA,
                bundle_sha256="e" * 64,
                manifest_sha256="f" * 64,
                wheel_sha256="1" * 64,
                receipt_sha256="2" * 64,
                installed_path_sha256="3" * 64,
            ),
            python_version="3.12.13",
            systemd_version="255.4",
            boot_id_sha256="4" * 64,
            postgres_major=17,
            postgres_image_digest="sha256:" + "5" * 64,
            database_bindings=("6" * 64,),
        ),
        "unit-policy.json": UnitEvidence(
            **header,
            units=tuple(
                UnitPolicy(
                    name=profile().unit_name.replace(
                        "observer.service", role + (".timer" if role == "timer" else ".service")
                    ),
                    role=role,
                    rendered_sha256="a" * 64,
                    effective_sha256="b" * 64,
                    fragment_sha256="a" * 64,
                    profile_sha256="c" * 64,
                    policy_verified=True,
                    cgroup_verified=True,
                )
                for role in ("worker", "observer", "timer")
            ),
            sandbox_verified=True,
            sandbox_observations=tuple(
                SandboxObservation(
                    name=profile().unit_name.replace("observer.service", role + ".service"),
                    role=role,
                    seccomp_policy_verified=True,
                    no_new_privileges_verified=True,
                    ipv4_bind_denied=True,
                    ipv6_bind_denied=True,
                    listen_denied=True,
                    postgres_connected=True,
                    unix_ipc_succeeded=True,
                    observed_bpf_attach_types=("cgroup_inet_egress", "cgroup_inet_ingress"),
                    bind4_observed=False,
                    bind6_observed=False,
                )
                for role in ("worker", "observer")
            ),
        ),
        "lifecycle-results.json": LifecycleEvidence(
            **header,
            cases=tuple(
                Case(case_id=k, matched=True, expected="OK", actual="OK")
                for k in sorted(REQUIRED_CASES)
            ),
        ),
        "scheduling-results.json": SchedulingEvidence(
            **header,
            interval_seconds=5,
            invocations=tuple(
                Invocation(
                    invocation_id=f"{i:032x}",
                    start_us=i * 6_000_000,
                    end_us=i * 6_000_000 + 1_000_000,
                    exit_code=1,
                    terminal="FINISHED",
                )
                for i in range(6)
            ),
            normal_completed=6,
            max_concurrent=1,
            conflicts=1,
            slow_verified=True,
            pause_resume_verified=True,
            degraded_continues=True,
            degraded_not_ready=True,
            journal_preserved=True,
            retry_cooldown_preserved=True,
        ),
        "authority-summary.json": AuthorityEvidence(
            **header,
            tables=tuple(
                TableComparison(
                    table=t,
                    before_rows=1,
                    after_rows=1,
                    before_sha256="a" * 64,
                    after_sha256="a" * 64,
                )
                for t in TABLES
            ),
            catalog_equal=True,
            acl_equal=True,
            original_operations_equal=True,
            admitted_scope_count=2,
            operations_delta_valid=True,
            observer_read_only=True,
            observer_authority_equal=True,
            unknown_before=1,
            unknown_after=1,
            unknown_digest_before="b" * 64,
            unknown_digest_after="b" * 64,
            external_inventory_before="c" * 64,
            external_inventory_after="c" * 64,
        ),
        "safety-summary.json": SafetyEvidence(
            **header,
            calls=Calls(),
            guarded_invocations=8,
            complete_guard_records=8,
            guard_coverage_sha256=COVERAGE_SHA256,
            guard_probe_passed=True,
            secret_scan_passed=True,
        ),
    }
