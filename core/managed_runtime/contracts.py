"""Strict, bounded Phase 12C profiles and metadata-only evidence V1."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Any, Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

MIN_INTERVAL = 1
MAX_INTERVAL = 60
CI_TEST_INTERVAL = 5
PHASE: Final = "PHASE_12C_DISABLED_MANAGED_RUNTIME_SCHEDULING_FOUNDATION"
MIGRATION_HEAD: Final = "0013_phase12a_worker_operations"
MAX_DOCUMENT = 128 * 1024
MAX_TOTAL = 512 * 1024
SHA = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
GitSHA = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
RunId = Annotated[
    str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
]
UnitName = Annotated[
    str,
    Field(pattern=r"^richman-p12c-[0-9]{1,20}-[0-9a-f]{32}-[a-z0-9-]{1,32}\.(service|timer)$"),
]
Count = Annotated[int, Field(ge=0, le=1_000_000)]
Tick = Annotated[int, Field(ge=0, le=2**63 - 1)]
PathText = Annotated[str, Field(min_length=1, max_length=512)]
EnvKeyName = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
BpfAttachName = Annotated[
    str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
]
Utc = Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$")]
Role = Literal["worker", "observer", "timer"]
State = Literal["DISABLED", "STARTING", "RECOVERING", "READY", "DEGRADED", "STOPPING", "FAILED"]


class Code(StrEnum):
    CONFIG = "CONFIG_REJECTED"
    CONFIG_ARGUMENT = "CONFIG_ARGUMENT_REJECTED"
    CONFIG_PROFILE_ROLE = "CONFIG_PROFILE_ROLE_REJECTED"
    CONFIG_ENV_KEYS = "CONFIG_ENV_KEYS_REJECTED"
    CONFIG_ENV_VALUE = "CONFIG_ENV_VALUE_REJECTED"
    CONFIG_DATABASE_URL = "CONFIG_DATABASE_URL_REJECTED"
    CONFIG_INVOCATION_ID = "CONFIG_INVOCATION_ID_REJECTED"
    IDENTITY = "RELEASE_IDENTITY_INVALID"
    PATH = "UNSAFE_PATH"
    OWNERSHIP = "OWNERSHIP_REJECTED"
    SYSTEMD = "SYSTEMD_UNAVAILABLE"
    SYSTEMD_BPF_QUERY_FAILED = "SYSTEMD_BPF_QUERY_FAILED"
    SYSTEMD_BPF_RESULT_REJECTED = "SYSTEMD_BPF_RESULT_REJECTED"
    SYSTEMD_BPF_INGRESS_MISSING = "SYSTEMD_BPF_INGRESS_MISSING"
    SYSTEMD_BPF_EGRESS_MISSING = "SYSTEMD_BPF_EGRESS_MISSING"
    SYSTEMD_BPF_BIND4_MISSING = "SYSTEMD_BPF_BIND4_MISSING"
    SYSTEMD_BPF_BIND6_MISSING = "SYSTEMD_BPF_BIND6_MISSING"
    POLICY = "SYSTEMD_POLICY_REJECTED"
    CONFLICT = "INVOCATION_CONFLICT"
    GUARD = "GUARD_CALL_FORBIDDEN"
    GUARD_MISSING = "GUARD_EVIDENCE_INCOMPLETE"
    LIMIT = "BOUND_EXCEEDED"
    INTEGRITY = "INTEGRITY_MISMATCH"
    AUTHORITY = "AUTHORITY_MISMATCH"
    SECRET = "SECRET_CANARY_DETECTED"
    TIMING = "SCHEDULE_TOLERANCE_EXCEEDED"
    CLOCK = "MONOTONIC_INVALID"
    CLEANUP = "CLEANUP_INCOMPLETE"
    COMMAND = "COMMAND_FAILED"
    TIMEOUT = "COMMAND_TIMEOUT"
    WORKER_TERMINATED = "WORKER_TERMINATED"
    WORKER_DEGRADED = "WORKER_DEGRADED"
    WORKER_RECOVERY = "WORKER_RECOVERY_INCOMPLETE"


class PolicyRole(StrEnum):
    WORKER = "WORKER"
    OBSERVER = "OBSERVER"
    TIMER = "TIMER"


class PolicyStage(StrEnum):
    RENDER = "RENDER"
    STATIC = "STATIC"
    SHOW = "SHOW"
    EFFECTIVE = "EFFECTIVE"


class PolicyPredicate(StrEnum):
    SOCKET_BIND_ANCHOR = "SOCKET_BIND_ANCHOR"
    TIMER_ROLE = "TIMER_ROLE"
    TEMPLATE_BINDING = "TEMPLATE_BINDING"
    RENDER_MATCH = "RENDER_MATCH"
    SANDBOX_DIRECTIVES = "SANDBOX_DIRECTIVES"
    ENV_SANITIZATION = "ENV_SANITIZATION"
    SHOW_FORMAT = "SHOW_FORMAT"
    SHOW_MISSING_SEPARATOR = "SHOW_MISSING_SEPARATOR"
    SHOW_UNKNOWN_PROPERTY = "SHOW_UNKNOWN_PROPERTY"
    SHOW_DUPLICATE_PROPERTY = "SHOW_DUPLICATE_PROPERTY"
    TRIGGERS = "TRIGGERS"
    PERSISTENT = "PERSISTENT"
    RANDOMIZED_DELAY_USEC = "RANDOMIZED_DELAY_USEC"
    USER = "USER"
    GROUP = "GROUP"
    TYPE = "TYPE"
    WORKING_DIRECTORY = "WORKING_DIRECTORY"
    RESTART = "RESTART"
    KILL_MODE = "KILL_MODE"
    PROTECT_SYSTEM = "PROTECT_SYSTEM"
    READ_ONLY_PATHS = "READ_ONLY_PATHS"
    READ_WRITE_PATHS = "READ_WRITE_PATHS"
    RESTRICT_ADDRESS_FAMILIES = "RESTRICT_ADDRESS_FAMILIES"
    PROTECT_HOME = "PROTECT_HOME"
    NO_NEW_PRIVILEGES = "NO_NEW_PRIVILEGES"
    EXEC_START_PRE = "EXEC_START_PRE"
    UMASK = "UMASK"
    KILL_SIGNAL = "KILL_SIGNAL"
    ENVIRONMENT_FILES = "ENVIRONMENT_FILES"
    EXEC_START = "EXEC_START"
    SUCCESS_EXIT_STATUS = "SUCCESS_EXIT_STATUS"
    RESTART_PREVENT_EXIT_STATUS = "RESTART_PREVENT_EXIT_STATUS"
    RESTART_USEC = "RESTART_USEC"
    TIMEOUT_STOP_USEC = "TIMEOUT_STOP_USEC"
    REMAIN_AFTER_EXIT = "REMAIN_AFTER_EXIT"
    TIMEOUT_START_USEC = "TIMEOUT_START_USEC"


class CleanupStage(StrEnum):
    STOP_UNITS = "STOP_UNITS"
    QUIESCE_DATABASE = "QUIESCE_DATABASE"
    REMOVE_DATABASES = "REMOVE_DATABASES"
    REMOVE_OWNED_RESOURCES = "REMOVE_OWNED_RESOURCES"


class GuardRole(StrEnum):
    WORKER = "WORKER"
    OBSERVER = "OBSERVER"


class GuardUnitLabel(StrEnum):
    WORKER = "WORKER"
    DUPLICATE = "DUPLICATE"
    CRASH = "CRASH"
    CONFIG = "CONFIG"
    SECRET = "SECRET"
    PATH = "PATH"
    INVALID_IDENTITY = "INVALID_IDENTITY"
    UNKNOWN_WORKER = "UNKNOWN_WORKER"
    OBSERVE = "OBSERVE"
    SLOW = "SLOW"
    OBSERVE_DUPLICATE = "OBSERVE_DUPLICATE"
    OBSERVE_CRASH = "OBSERVE_CRASH"
    OBSERVE_RETRY = "OBSERVE_RETRY"
    GUARD_PRESTART = "GUARD_PRESTART"
    OTHER_OWNED = "OTHER_OWNED"


class GuardStage(StrEnum):
    INITIAL_REJECTION = "INITIAL_REJECTION"
    RECORDS = "RECORDS"
    EXPECTED_REJECTION = "EXPECTED_REJECTION"
    TERMINAL = "TERMINAL"
    JOURNAL = "JOURNAL"
    AGGREGATION = "AGGREGATION"


class GuardPredicate(StrEnum):
    RECORD_MISSING = "RECORD_MISSING"
    RECORD_IDENTITY_MISMATCH = "RECORD_IDENTITY_MISMATCH"
    INVOCATION_SET_MISMATCH = "INVOCATION_SET_MISMATCH"
    JOURNAL_INVOCATION_MISMATCH = "JOURNAL_INVOCATION_MISMATCH"
    JOURNAL_PID_MISMATCH = "JOURNAL_PID_MISMATCH"
    FINISHED_INCOMPLETE = "FINISHED_INCOMPLETE"
    SIGKILL_EVIDENCE_MISMATCH = "SIGKILL_EVIDENCE_MISMATCH"
    GUARD_NONZERO = "GUARD_NONZERO"
    GUARD_PUBLICATION_INCOMPLETE = "GUARD_PUBLICATION_INCOMPLETE"
    EXPECTED_REJECTION_MISMATCH = "EXPECTED_REJECTION_MISMATCH"
    PRESTART_COMMAND_MISMATCH = "PRESTART_COMMAND_MISMATCH"
    PRESTART_EXIT_MISMATCH = "PRESTART_EXIT_MISMATCH"
    PRESTART_PROOF_MISSING = "PRESTART_PROOF_MISSING"
    REJECTION_IDENTITY_MISMATCH = "REJECTION_IDENTITY_MISMATCH"
    REJECTION_INVOCATION_MISMATCH = "REJECTION_INVOCATION_MISMATCH"
    REJECTION_RESTART_MISMATCH = "REJECTION_RESTART_MISMATCH"
    REJECTION_TERMINAL_MISMATCH = "REJECTION_TERMINAL_MISMATCH"
    REJECTION_STATE_MISMATCH = "REJECTION_STATE_MISMATCH"
    REJECTION_RESULT_MISMATCH = "REJECTION_RESULT_MISMATCH"
    MAIN_COMMAND_MISMATCH = "MAIN_COMMAND_MISMATCH"
    MAIN_EXECUTION_OBSERVED = "MAIN_EXECUTION_OBSERVED"
    RECORD_PID_MISMATCH = "RECORD_PID_MISMATCH"
    RECORD_INVALID = "RECORD_INVALID"
    LOCK_CONFLICT_PROOF_MISSING = "LOCK_CONFLICT_PROOF_MISSING"
    LOCK_CONFLICT_MISMATCH = "LOCK_CONFLICT_MISMATCH"
    OBSERVER_OVERLAP = "OBSERVER_OVERLAP"


class ProbeStage(StrEnum):
    SPAWN = "SPAWN"
    IMPORT = "IMPORT"
    PROFILE = "PROFILE"
    ENVIRONMENT = "ENVIRONMENT"
    IDENTITY = "IDENTITY"
    GUARD_ARM = "GUARD_ARM"
    TARGETS = "TARGETS"
    COUNTERS = "COUNTERS"
    FINISH = "FINISH"
    GUARD_CLOSE = "GUARD_CLOSE"
    SUCCESS_MARKER = "SUCCESS_MARKER"
    UNKNOWN = "UNKNOWN"


PROBE_EXIT_CODES: Final[dict[ProbeStage, int]] = {
    ProbeStage.IMPORT: 20,
    ProbeStage.PROFILE: 21,
    ProbeStage.ENVIRONMENT: 22,
    ProbeStage.IDENTITY: 23,
    ProbeStage.GUARD_ARM: 24,
    ProbeStage.TARGETS: 25,
    ProbeStage.COUNTERS: 26,
    ProbeStage.FINISH: 27,
    ProbeStage.GUARD_CLOSE: 28,
}


def bounded_env_keys(keys: Iterable[str]) -> tuple[str, ...]:
    """Keep only bounded variable names; never copy environment values."""
    return tuple(
        sorted({key for key in keys if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", key)})[:16]
    )


def bounded_bpf_attach_types(names: Iterable[str]) -> tuple[str, ...]:
    """Keep only safe attach-type names from a validated bpftool result."""
    return tuple(
        sorted({name for name in names if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name)})[:32]
    )


class ManagedError(ValueError):
    def __init__(
        self,
        code: Code,
        *,
        unexpected_keys: Iterable[str] = (),
        observed_bpf_attach_types: Iterable[str] = (),
        policy_attribution: PolicyAttribution | None = None,
        guard_attribution: GuardAttribution | None = None,
        integrity_attribution: IntegrityAttribution | None = None,
    ) -> None:
        self.code = code
        self.policy_attribution = policy_attribution if code == Code.POLICY else None
        self.guard_attribution = (
            guard_attribution if code in {Code.GUARD_MISSING, Code.GUARD} else None
        )
        self.integrity_attribution = integrity_attribution if code == Code.INTEGRITY else None
        self.unexpected_keys = (
            bounded_env_keys(unexpected_keys) if code == Code.CONFIG_ENV_KEYS else ()
        )
        self.observed_bpf_attach_types = (
            bounded_bpf_attach_types(observed_bpf_attach_types)
            if code
            in {
                Code.SYSTEMD_BPF_INGRESS_MISSING,
                Code.SYSTEMD_BPF_EGRESS_MISSING,
                Code.SYSTEMD_BPF_BIND4_MISSING,
                Code.SYSTEMD_BPF_BIND6_MISSING,
            }
            else ()
        )
        super().__init__(code.value)


def require(condition: bool, code: Code = Code.INTEGRITY) -> None:
    if not condition:
        raise ManagedError(code)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical(value: Any) -> bytes:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return (
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
            default=_json_model,
        )
        + "\n"
    ).encode("ascii")


def _json_model(value: object) -> object:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    raise TypeError("NON_METADATA_VALUE")


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def safe_path(value: str) -> str:
    require(
        bool(re.fullmatch(r"/[A-Za-z0-9_./-]+", value))
        and str(PurePosixPath(value)) == value
        and ".." not in PurePosixPath(value).parts
        and value != "/",
        Code.PATH,
    )
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @field_validator("*", mode="after")
    @classmethod
    def validate_timestamp(cls, value: Any) -> Any:
        if isinstance(value, str) and re.fullmatch(r"\d{4}-.*Z", value):
            parsed = datetime.fromisoformat(value)
            offset = parsed.utcoffset()
            require(offset is not None and offset.total_seconds() == 0)
        return value


class PolicyAttribution(StrictModel):
    role: PolicyRole
    stage: PolicyStage
    predicate: PolicyPredicate
    code: Literal[Code.POLICY] = Code.POLICY


class RejectionObservation(StrictModel):
    """Allowlisted diagnostics only; never retain arbitrary systemctl values."""

    active_state: Literal["failed", "activating", "deactivating", "inactive", "active", "OTHER"]
    sub_state: Literal[
        "failed",
        "failed-before-auto-restart",
        "auto-restart",
        "auto-restart-queued",
        "start-pre",
        "stop-sigterm",
        "stop-sigkill",
        "stop-post",
        "final-sigterm",
        "final-sigkill",
        "dead",
        "running",
        "OTHER",
    ]
    result: Literal["success", "exit-code", "start-limit-hit", "signal", "timeout", "OTHER"]
    n_restarts: int | None = Field(ge=0, le=3)

    @classmethod
    def from_values(cls, values: dict[str, str]) -> Self:
        from typing import get_args

        bounded: dict[str, object] = {}
        for field, key in (
            ("active_state", "ActiveState"),
            ("sub_state", "SubState"),
            ("result", "Result"),
        ):
            value = values.get(key)
            bounded[field] = (
                value if value in get_args(cls.model_fields[field].annotation) else "OTHER"
            )
        count = values.get("NRestarts", "")
        bounded["n_restarts"] = int(count) if count in {"0", "1", "2", "3"} else None
        return cls.model_validate(bounded)


class RejectionAttribution(StrictModel):
    rejection_observation: RejectionObservation | None = None

    @model_serializer(mode="wrap")
    def serialize_optional_observation(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        value = handler(self)
        assert isinstance(value, dict)
        if self.rejection_observation is None:
            value.pop("rejection_observation", None)
        return value


class GuardAttribution(RejectionAttribution):
    unit_label: GuardUnitLabel
    role: GuardRole
    stage: GuardStage
    predicate: GuardPredicate
    code: Literal[Code.GUARD_MISSING, Code.GUARD] = Code.GUARD_MISSING
    expected_count: int | None = Field(default=None, ge=0, le=4096)
    observed_count: int | None = Field(default=None, ge=0, le=4096)

    @model_validator(mode="after")
    def bounded_failure(self) -> Self:
        require((self.expected_count is None) == (self.observed_count is None))
        require((self.predicate == GuardPredicate.GUARD_NONZERO) == (self.code == Code.GUARD))
        return self


class IntegrityAttribution(RejectionAttribution):
    unit_label: GuardUnitLabel
    role: GuardRole
    stage: Literal[GuardStage.INITIAL_REJECTION] = GuardStage.INITIAL_REJECTION
    predicate: GuardPredicate
    code: Literal[Code.INTEGRITY] = Code.INTEGRITY


def require_policy(
    condition: bool, role: PolicyRole, stage: PolicyStage, predicate: PolicyPredicate
) -> None:
    if not condition:
        raise ManagedError(
            Code.POLICY,
            policy_attribution=PolicyAttribution(role=role, stage=stage, predicate=predicate),
        )


class V1(StrictModel):
    schema_version: Literal[1] = 1

    @field_validator("schema_version", mode="before")
    @classmethod
    def exact_version(cls, value: object) -> object:
        require(type(value) is int and value == 1)
        return value


def decode[T: BaseModel](data: bytes, model: type[T], *, maximum: int = MAX_DOCUMENT) -> T:
    require(0 < len(data) <= maximum, Code.LIMIT)
    try:
        value = json.loads(data, object_pairs_hook=unique_object)
        require(data == canonical(value))
        # JSON mode accepts JSON arrays for tuples, but still rejects coerced scalars.
        result = model.model_validate_json(data, strict=True)
        # Omitted defaults (especially a missing guard counter) are not evidence.
        require(canonical(result) == data)
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ManagedError(Code.INTEGRITY) from None


class Profile(V1):
    run_id: RunId
    candidate_sha: GitSHA
    role: Literal["worker", "observer"]
    unit_name: UnitName
    root: PathText
    release: PathText
    control: PathText
    working_directory: PathText
    environment_file: PathText
    state: PathText
    metrics: PathText | None = None
    uid: int = Field(ge=1, le=2**31 - 1)
    gid: int = Field(ge=1, le=2**31 - 1)
    runtime_scope: RunId
    host_reference: RunId
    database_name: str = Field(pattern=r"^richman_recovery_[0-9a-f]{32}$")
    database_binding_sha256: SHA
    bundle_sha256: SHA
    manifest_sha256: SHA
    wheel_sha256: SHA
    receipt_sha256: SHA
    interval_seconds: int = Field(ge=MIN_INTERVAL, le=MAX_INTERVAL)
    test_gate: Literal["NONE", "BEFORE_OBSERVE"] = "NONE"

    @model_validator(mode="after")
    def placements(self) -> Self:
        paths = [
            self.root,
            self.release,
            self.control,
            self.working_directory,
            self.environment_file,
            self.state,
        ]
        if self.metrics is not None:
            paths.append(self.metrics)
        for path in paths:
            safe_path(path)
        root, release, control = map(PurePosixPath, (self.root, self.release, self.control))
        require(
            root.parent == PurePosixPath("/var/lib")
            and root.name.startswith("richman-p12c-")
            and all(PurePosixPath(p).is_relative_to(root) and p != self.root for p in paths[1:])
            and release.parent == root / "releases"
            and control == root / "control"
            and PurePosixPath(self.working_directory) == control / "cwd"
            and PurePosixPath(self.environment_file).parent == control
            and PurePosixPath(self.state).parent == root / "state"
            and (self.metrics is None or PurePosixPath(self.metrics).parent == root / "metrics")
            and (self.role == "observer") == (self.metrics is not None)
            and (self.role == "observer" or self.test_gate == "NONE")
            and self.unit_name.endswith(".service"),
            Code.PATH,
        )
        return self


class Calls(StrictModel):
    broker: Count = 0
    kis: Count = 0
    provider: Count = 0
    http: Count = 0
    order: Count = 0
    retry_order: Count = 0
    resubmit: Count = 0
    reconciliation: Count = 0

    def zero(self) -> bool:
        return all(value == 0 for value in self.model_dump().values())


class GuardRecord(V1):
    run_id: RunId
    candidate_sha: GitSHA
    unit_name: UnitName
    invocation_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    pid: int = Field(ge=1, le=2**31 - 1)
    profile_sha256: SHA
    coverage_sha256: SHA
    started_at: Utc
    started_monotonic_us: Tick
    finished_at: Utc | None = None
    finished_monotonic_us: Tick | None = None
    stage: Literal["ARMING", "ARMED", "FINISHED"]
    calls: Calls
    exit_code: int | None = Field(default=None, ge=0, le=255)

    @model_validator(mode="after")
    def terminal_state(self) -> Self:
        if self.stage == "FINISHED":
            require(
                self.exit_code is not None
                and self.finished_at is not None
                and self.finished_at >= self.started_at
                and self.finished_monotonic_us is not None
                and self.finished_monotonic_us >= self.started_monotonic_us,
                Code.GUARD_MISSING,
            )
        else:
            require(
                self.exit_code is None
                and self.finished_at is None
                and self.finished_monotonic_us is None,
                Code.GUARD_MISSING,
            )
        return self


class Header(V1):
    run_id: RunId
    candidate_sha: GitSHA
    phase: Literal["PHASE_12C_DISABLED_MANAGED_RUNTIME_SCHEDULING_FOUNDATION"] = PHASE
    created_at: Utc


class ReleaseIdentity(StrictModel):
    build_id: str = Field(pattern=r"^richman-[0-9a-f]{64}$")
    source_sha: GitSHA
    bundle_sha256: SHA
    manifest_sha256: SHA
    wheel_sha256: SHA
    receipt_sha256: SHA
    installed_path_sha256: SHA


class RuntimeEvidence(Header):
    artifact_kind: Literal["runtime-identity"] = "runtime-identity"
    ci_run: str = Field(pattern=r"^[0-9]{1,20}$")
    ci_attempt: str = Field(pattern=r"^[0-9]{1,5}$")
    checkout_sha: GitSHA
    release: ReleaseIdentity | None
    python_version: str = Field(pattern=r"^3\.12\.[0-9]+$", max_length=32)
    systemd_version: str | None = Field(pattern=r"^[0-9]{3}[A-Za-z0-9_.+-]{0,29}$")
    boot_id_sha256: SHA | None
    postgres_major: Literal[17] | None
    postgres_image_digest: str | None = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    database_bindings: tuple[SHA, ...] = Field(max_length=2)
    migration_head: Literal["0013_phase12a_worker_operations"] = MIGRATION_HEAD

    @field_validator("postgres_major", mode="before")
    @classmethod
    def exact_postgres(cls, value: object) -> object:
        require(value is None or type(value) is int)
        return value


class UnitPolicy(StrictModel):
    name: UnitName
    role: Role
    rendered_sha256: SHA
    effective_sha256: SHA
    fragment_sha256: SHA
    profile_sha256: SHA
    policy_verified: bool
    cgroup_verified: bool


class ProbeRecord(V1):
    invocation_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    profile_sha256: SHA
    ipv4_bind_denied: bool
    ipv6_bind_denied: bool
    listen_denied: bool
    postgres_connected: bool
    unix_ipc_succeeded: bool


class SandboxObservation(StrictModel):
    name: UnitName
    role: Literal["worker", "observer"]
    seccomp_policy_verified: bool
    no_new_privileges_verified: bool
    ipv4_bind_denied: bool
    ipv6_bind_denied: bool
    listen_denied: bool
    postgres_connected: bool
    unix_ipc_succeeded: bool
    observed_bpf_attach_types: tuple[BpfAttachName, ...] = Field(max_length=32)
    bind4_observed: bool
    bind6_observed: bool

    @model_validator(mode="after")
    def bounded_observation(self) -> Self:
        names = self.observed_bpf_attach_types
        require(names == bounded_bpf_attach_types(names))
        require(self.bind4_observed == bool(set(names) & {"bind4", "cgroup_inet4_bind"}))
        require(self.bind6_observed == bool(set(names) & {"bind6", "cgroup_inet6_bind"}))
        return self


class UnitEvidence(Header):
    artifact_kind: Literal["unit-policy"] = "unit-policy"
    units: tuple[UnitPolicy, ...] = Field(max_length=32)
    exit_one_policy: Literal["DEGRADED_REMAINS_FAILED"] = "DEGRADED_REMAINS_FAILED"
    sandbox_verified: bool
    sandbox_observations: tuple[SandboxObservation, ...] = Field(default=(), max_length=2)


class Case(StrictModel):
    case_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")
    matched: bool
    expected: str = Field(pattern=r"^[A-Z0-9_]{1,64}$")
    actual: str = Field(pattern=r"^[A-Z0-9_]{1,64}$")
    elapsed_us: Tick = 0
    invocation_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    pid: int | None = Field(default=None, ge=1, le=2**31 - 1)
    exit_code: int | None = Field(default=None, ge=0, le=255)
    signal: Literal["SIGKILL", "SIGTERM"] | None = None
    generation_before: Count | None = None
    generation_after: Count | None = None
    state: State | None = None
    unknown_count: Count | None = None


class LifecycleEvidence(Header):
    artifact_kind: Literal["lifecycle-results"] = "lifecycle-results"
    cases: tuple[Case, ...] = Field(max_length=64)


class Invocation(StrictModel):
    invocation_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    start_us: Tick
    end_us: Tick
    exit_code: int = Field(ge=0, le=255)
    terminal: Literal["FINISHED", "OWNED_SIGKILL"]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        require(self.end_us >= self.start_us, Code.CLOCK)
        return self


class SchedulingEvidence(Header):
    artifact_kind: Literal["scheduling-results"] = "scheduling-results"
    interval_seconds: int = Field(ge=MIN_INTERVAL, le=MAX_INTERVAL)
    tolerance_seconds: Literal[5] = 5
    invocations: tuple[Invocation, ...] = Field(max_length=64)
    normal_completed: Count
    max_concurrent: int = Field(ge=0, le=1)
    conflicts: Count
    slow_verified: bool
    pause_resume_verified: bool
    degraded_continues: bool
    degraded_not_ready: bool
    journal_preserved: bool
    retry_cooldown_preserved: bool

    @field_validator("tolerance_seconds", mode="before")
    @classmethod
    def exact_tolerance(cls, value: object) -> object:
        require(type(value) is int)
        return value


class TableComparison(StrictModel):
    table: str = Field(pattern=r"^(market_data|operations|public)\.[a-z_]+$")
    before_rows: int = Field(ge=0, le=4096)
    after_rows: int = Field(ge=0, le=4096)
    before_sha256: SHA
    after_sha256: SHA


class AuthorityEvidence(Header):
    artifact_kind: Literal["authority-summary"] = "authority-summary"
    tables: tuple[TableComparison, ...] = Field(max_length=39)
    catalog_equal: bool
    acl_equal: bool
    original_operations_equal: bool
    admitted_scope_count: int = Field(ge=0, le=16)
    operations_delta_valid: bool
    observer_read_only: bool
    observer_authority_equal: bool
    unknown_before: Count | None
    unknown_after: Count | None
    unknown_digest_before: SHA | None
    unknown_digest_after: SHA | None
    external_inventory_before: SHA | None
    external_inventory_after: SHA | None
    migration_head: Literal["0013_phase12a_worker_operations"] = MIGRATION_HEAD


class SafetyEvidence(Header):
    artifact_kind: Literal["safety-summary"] = "safety-summary"
    trading_enabled: Literal[False] = False
    live_trading_enabled: Literal[False] = False
    auto_resubmit: Literal["FORBIDDEN"] = "FORBIDDEN"
    calls: Calls
    guarded_invocations: Count
    complete_guard_records: Count
    guard_coverage_sha256: SHA
    guard_probe_passed: bool
    secret_scan_passed: bool

    @field_validator("trading_enabled", "live_trading_enabled", mode="before")
    @classmethod
    def exact_disabled(cls, value: object) -> object:
        require(type(value) is bool and value is False, Code.CONFIG)
        return value


class Cleanup(StrictModel):
    owner_process_verified: bool = False
    timers_stopped: bool = False
    services_stopped: bool = False
    cgroups_empty: bool = False
    db_sessions_zero: bool = False
    owned_databases_removed: bool = False
    unit_files_removed: bool = False
    owned_paths_removed: bool = False
    owned_account_removed: bool = False
    daemon_reload_verified: bool = False
    completed_at: Utc | None = None

    def complete(self) -> bool:
        return self.completed_at is not None and all(
            value is True for key, value in self.model_dump().items() if key != "completed_at"
        )


class Member(StrictModel):
    name: str = Field(pattern=r"^[a-zA-Z0-9-]+\.json$", max_length=64)
    size: int = Field(ge=1, le=MAX_DOCUMENT)
    sha256: SHA


class ResultEvidence(Header):
    artifact_kind: Literal["result"] = "result"
    result: Literal["PASS", "FAIL"]
    failure_codes: tuple[Code, ...] = Field(max_length=16)
    unexpected_env_keys: tuple[EnvKeyName, ...] = Field(default=(), max_length=16)
    observed_bpf_attach_types: tuple[BpfAttachName, ...] = Field(default=(), max_length=32)
    probe_failure_stage: ProbeStage | None = None
    probe_exit_code: int | None = Field(default=None, ge=1, le=255)
    policy_attribution: PolicyAttribution | None = None
    guard_attribution: GuardAttribution | None = None
    integrity_attribution: IntegrityAttribution | None = None
    cleanup_failure_stage: CleanupStage | None = None
    inputs: tuple[Member, ...] = Field(min_length=6, max_length=6)
    cleanup: Cleanup

    @model_serializer(mode="wrap")
    def serialize_optional_attribution(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        value = handler(self)
        assert isinstance(value, dict)
        if self.policy_attribution is None:
            value.pop("policy_attribution", None)
        if self.guard_attribution is None:
            value.pop("guard_attribution", None)
        if self.integrity_attribution is None:
            value.pop("integrity_attribution", None)
        if self.cleanup_failure_stage is None:
            value.pop("cleanup_failure_stage", None)
        return value

    @model_validator(mode="after")
    def pass_after_cleanup(self) -> Self:
        require(self.result != "PASS" or (not self.failure_codes and self.cleanup.complete()))
        require(self.cleanup.completed_at is None or self.cleanup.completed_at >= self.created_at)
        require(self.result != "FAIL" or bool(self.failure_codes))
        require(
            (self.policy_attribution is None or Code.POLICY in self.failure_codes)
            and (
                self.guard_attribution is None or self.guard_attribution.code in self.failure_codes
            )
            and (self.cleanup_failure_stage is None or Code.CLEANUP in self.failure_codes)
            and (self.integrity_attribution is None or Code.INTEGRITY in self.failure_codes)
            and (
                self.result != "PASS"
                or (
                    self.policy_attribution is None
                    and self.guard_attribution is None
                    and self.integrity_attribution is None
                    and self.cleanup_failure_stage is None
                )
            )
        )
        require(
            self.probe_failure_stage is None
            or (
                self.result == "FAIL"
                and bool(
                    set(self.failure_codes) & {Code.COMMAND, Code.TIMEOUT, Code.LIMIT, Code.GUARD}
                )
            )
        )
        if self.probe_failure_stage in PROBE_EXIT_CODES:
            require(self.probe_exit_code == PROBE_EXIT_CODES[self.probe_failure_stage])
        elif self.probe_failure_stage in {None, ProbeStage.SPAWN, ProbeStage.SUCCESS_MARKER}:
            require(self.probe_exit_code is None)
        require(
            self.unexpected_env_keys == bounded_env_keys(self.unexpected_env_keys)
            and (not self.unexpected_env_keys or Code.CONFIG_ENV_KEYS in self.failure_codes)
            and (self.result != "PASS" or not self.unexpected_env_keys)
        )
        require(
            self.observed_bpf_attach_types
            == bounded_bpf_attach_types(self.observed_bpf_attach_types)
            and (
                not self.observed_bpf_attach_types
                or bool(
                    set(self.failure_codes)
                    & {
                        Code.SYSTEMD_BPF_INGRESS_MISSING,
                        Code.SYSTEMD_BPF_EGRESS_MISSING,
                        Code.SYSTEMD_BPF_BIND4_MISSING,
                        Code.SYSTEMD_BPF_BIND6_MISSING,
                    }
                )
            )
        )
        return self


class Checksums(Header):
    artifact_kind: Literal["checksums"] = "checksums"
    members: tuple[Member, ...] = Field(min_length=7, max_length=7)
