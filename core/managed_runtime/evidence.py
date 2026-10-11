"""Eight canonical documents, externally bound identity, no cyclic hashes."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from core.managed_runtime.contracts import (
    MAX_DOCUMENT,
    MAX_TOTAL,
    AuthorityEvidence,
    Checksums,
    Cleanup,
    CleanupStage,
    Code,
    GuardAttribution,
    Header,
    IntegrityAttribution,
    LifecycleEvidence,
    Member,
    PolicyAttribution,
    ProbeStage,
    ResultEvidence,
    RuntimeEvidence,
    SafetyEvidence,
    SchedulingEvidence,
    UnitEvidence,
    canonical,
    decode,
    digest,
    require,
)
from core.managed_runtime.guards import COVERAGE_SHA256
from core.managed_runtime.systemd import verify_schedule
from core.observability.files import SecureDirectory
from core.recovery_drill.inventory import TABLES

MODELS: dict[str, type[Header]] = {
    "runtime-identity.json": RuntimeEvidence,
    "unit-policy.json": UnitEvidence,
    "lifecycle-results.json": LifecycleEvidence,
    "scheduling-results.json": SchedulingEvidence,
    "authority-summary.json": AuthorityEvidence,
    "safety-summary.json": SafetyEvidence,
    "result.json": ResultEvidence,
    "SHA256SUMS.json": Checksums,
}
DATA_FILES = tuple(sorted(set(MODELS) - {"result.json", "SHA256SUMS.json"}))
REQUIRED_CASES = frozenset(
    {
        "STARTUP",
        "CLEAN_RESTART",
        "CRASH",
        "SIGTERM",
        "DUPLICATE",
        "STALE_UNRELEASED",
        "CONFIG_REJECTION",
        "SECRET_REJECTION",
        "PATH_REJECTION",
        "IDENTITY_REJECTION",
        "OBSERVER_READ_ONLY",
        "UNKNOWN_PRESERVATION",
        "ZERO_CALL_PROBE",
        "NON_OVERLAP",
        "SLOW_OBSERVER",
        "TIMER_PAUSE_RESUME",
        "OBSERVER_CRASH",
        "OBSERVER_EXIT_ONE",
        "JOURNAL_RETRY_COOLDOWN",
        "AUTHORITY_PRESERVATION",
        "CLEANUP_OWNERSHIP",
    }
)
CANARIES = (
    b"ci_disposable_only",
    b"MANAGED_FAKE_KIS_SECRET_12C",
    b"MANAGED_FAKE_PROVIDER_SECRET_12C",
    b"postgresql://",
    b"postgresql+psycopg://",
    b"Bearer ",
)


def bound(name: str) -> int:
    if name in {"lifecycle-results.json", "scheduling-results.json"}:
        return MAX_DOCUMENT
    return 16 * 1024 if name == "SHA256SUMS.json" else 64 * 1024


def member(name: str, data: bytes) -> Member:
    return Member(name=name, size=len(data), sha256=digest(data))


def validate_pass(documents: dict[str, Header]) -> None:
    runtime = cast(RuntimeEvidence, documents["runtime-identity.json"])
    units = cast(UnitEvidence, documents["unit-policy.json"])
    life = cast(LifecycleEvidence, documents["lifecycle-results.json"])
    schedule = cast(SchedulingEvidence, documents["scheduling-results.json"])
    authority = cast(AuthorityEvidence, documents["authority-summary.json"])
    safety = cast(SafetyEvidence, documents["safety-summary.json"])
    require(
        runtime.release is not None
        and runtime.release.source_sha == runtime.checkout_sha == runtime.candidate_sha
        and runtime.postgres_major == 17
        and runtime.postgres_image_digest is not None
        and runtime.boot_id_sha256 is not None
        and runtime.systemd_version is not None
        and bool(runtime.database_bindings)
    )
    require(
        units.sandbox_verified
        and {u.role for u in units.units} == {"worker", "observer", "timer"}
        and all(
            u.policy_verified and u.cgroup_verified and u.rendered_sha256 == u.fragment_sha256
            for u in units.units
        )
        and len({u.name for u in units.units}) == len(units.units)
    )
    require(
        {observation.role for observation in units.sandbox_observations} == {"worker", "observer"}
        and len(units.sandbox_observations) == 2
        and all(
            observation.name in {u.name for u in units.units if u.role == observation.role}
            and observation.seccomp_policy_verified
            and observation.no_new_privileges_verified
            and observation.ipv4_bind_denied
            and observation.ipv6_bind_denied
            and observation.listen_denied
            and observation.postgres_connected
            and observation.unix_ipc_succeeded
            and bool(
                set(observation.observed_bpf_attach_types) & {"ingress", "cgroup_inet_ingress"}
            )
            and bool(set(observation.observed_bpf_attach_types) & {"egress", "cgroup_inet_egress"})
            for observation in units.sandbox_observations
        )
    )
    require(
        REQUIRED_CASES <= {c.case_id for c in life.cases}
        and len({c.case_id for c in life.cases}) == len(life.cases)
        and all(c.matched and c.actual == c.expected for c in life.cases)
    )
    require(
        schedule.normal_completed >= 6
        and schedule.max_concurrent == 1
        and schedule.conflicts >= 1
        and schedule.slow_verified
        and schedule.pause_resume_verified
        and schedule.degraded_continues
        and schedule.degraded_not_ready
        and schedule.journal_preserved
        and schedule.retry_cooldown_preserved
        and bool(schedule.invocations)
    )
    invocations = schedule.invocations
    require(len({v.invocation_id for v in invocations}) == len(invocations))
    require(all(a.end_us <= b.start_us for a, b in zip(invocations, invocations[1:], strict=False)))
    normal = invocations[: schedule.normal_completed]
    require(len(normal) == schedule.normal_completed)
    require(all(v.exit_code == 1 and v.terminal == "FINISHED" for v in normal))
    verify_schedule(
        [v.start_us for v in normal], [v.end_us for v in normal], schedule.interval_seconds
    )
    require(
        tuple(t.table for t in authority.tables) == TABLES
        and all(
            t.before_rows == t.after_rows and t.before_sha256 == t.after_sha256
            for t in authority.tables
        )
        and authority.catalog_equal
        and authority.acl_equal
        and authority.original_operations_equal
        and authority.operations_delta_valid
        and authority.observer_read_only
        and authority.observer_authority_equal
        and authority.unknown_before == authority.unknown_after == 1
        and authority.unknown_digest_before is not None
        and authority.unknown_digest_before == authority.unknown_digest_after
        and authority.external_inventory_before is not None
        and authority.external_inventory_before == authority.external_inventory_after
    )
    require(
        safety.calls.zero()
        and safety.guard_coverage_sha256 == COVERAGE_SHA256
        and safety.guarded_invocations == safety.complete_guard_records
        and safety.guarded_invocations >= len(schedule.invocations)
        and safety.guarded_invocations > 0
        and safety.guard_probe_passed
        and safety.secret_scan_passed,
        Code.GUARD_MISSING,
    )


def write_evidence(
    path: Path,
    documents: dict[str, Header],
    cleanup: Cleanup,
    failures: tuple[Code, ...] = (),
    *,
    unexpected_env_keys: tuple[str, ...] = (),
    observed_bpf_attach_types: tuple[str, ...] = (),
    probe_failure_stage: ProbeStage | None = None,
    probe_exit_code: int | None = None,
    policy_attribution: PolicyAttribution | None = None,
    guard_attribution: GuardAttribution | None = None,
    integrity_attribution: IntegrityAttribution | None = None,
    cleanup_failure_stage: CleanupStage | None = None,
) -> None:
    require(set(documents) == set(DATA_FILES))
    # model_copy/model_construct never bypass the publication boundary.
    documents = {n: decode(canonical(v), MODELS[n], maximum=bound(n)) for n, v in documents.items()}
    cleanup = decode(canonical(cleanup), Cleanup)
    first = documents[DATA_FILES[0]]
    header = {k: getattr(first, k) for k in ("run_id", "candidate_sha", "created_at")}
    require(all(all(getattr(d, k) == v for k, v in header.items()) for d in documents.values()))
    payloads = {name: canonical(value) for name, value in documents.items()}
    result = ResultEvidence(
        **header,
        result="FAIL" if failures else "PASS",
        failure_codes=failures,
        unexpected_env_keys=unexpected_env_keys,
        observed_bpf_attach_types=observed_bpf_attach_types,
        probe_failure_stage=probe_failure_stage,
        probe_exit_code=probe_exit_code,
        policy_attribution=policy_attribution,
        guard_attribution=guard_attribution,
        integrity_attribution=integrity_attribution,
        cleanup_failure_stage=cleanup_failure_stage,
        inputs=tuple(member(n, payloads[n]) for n in DATA_FILES),
        cleanup=cleanup,
    )
    if not failures:
        validate_pass(documents)
    payloads["result.json"] = canonical(result)
    payloads["SHA256SUMS.json"] = canonical(
        Checksums(**header, members=tuple(member(n, payloads[n]) for n in sorted(payloads)))
    )
    require(sum(map(len, payloads.values())) <= MAX_TOTAL, Code.LIMIT)
    for name, data in payloads.items():
        require(len(data) <= bound(name), Code.LIMIT)
        require(not any(secret in data for secret in CANARIES), Code.SECRET)
    # Exclusively create this output. Never repair/adopt an earlier evidence set.
    path.mkdir(mode=0o700)
    with SecureDirectory(path, 0o700) as directory:
        for name, data in payloads.items():
            directory.publish(name, data, bound(name), 0o600)
    verify_evidence(path, first.candidate_sha, require_pass=not failures)


def verify_evidence(
    path: Path, expected_sha: str, *, require_pass: bool = True
) -> dict[str, Header]:
    require({p.name for p in path.iterdir()} == set(MODELS))
    payloads: dict[str, bytes] = {}
    documents: dict[str, Header] = {}
    with SecureDirectory(path, 0o700) as directory:
        for name, model in MODELS.items():
            data = directory.read(name, bound(name), 0o600)
            require(data is not None)
            assert data is not None
            require(not any(secret in data for secret in CANARIES), Code.SECRET)
            payloads[name] = data
            documents[name] = decode(data, model, maximum=bound(name))
    require(sum(map(len, payloads.values())) <= MAX_TOTAL, Code.LIMIT)
    first = documents["runtime-identity.json"]
    require(
        all(
            d.candidate_sha == expected_sha
            and d.run_id == first.run_id
            and d.created_at == first.created_at
            for d in documents.values()
        )
    )
    checksums = cast(Checksums, documents["SHA256SUMS.json"])
    result = cast(ResultEvidence, documents["result.json"])
    require(
        checksums.members
        == tuple(member(n, payloads[n]) for n in sorted(set(MODELS) - {"SHA256SUMS.json"}))
    )
    require(result.inputs == tuple(member(n, payloads[n]) for n in DATA_FILES))
    if require_pass:
        require(result.result == "PASS")
    if result.result == "PASS":
        validate_pass(documents)
    return documents
