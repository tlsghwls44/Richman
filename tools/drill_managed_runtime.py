"""Required actual systemd + owned PG17 acceptance. Synthetic disposable CI only."""

from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import sys
import time
from dataclasses import dataclass, fields, replace
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal
from unittest.mock import patch
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command as migration_command  # noqa: E402
from alembic.config import Config  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

from core.managed_runtime.cli import expected_environment  # noqa: E402
from core.managed_runtime.contracts import (  # noqa: E402
    AuthorityEvidence,
    Calls,
    Case,
    Cleanup,
    CleanupStage,
    Code,
    GuardAttribution,
    GuardPredicate,
    GuardRecord,
    GuardStage,
    GuardUnitLabel,
    Header,
    IntegrityAttribution,
    Invocation,
    LifecycleEvidence,
    ManagedError,
    PolicyAttribution,
    PolicyPredicate,
    PolicyRole,
    PolicyStage,
    Profile,
    ReleaseIdentity,
    RuntimeEvidence,
    SafetyEvidence,
    SandboxObservation,
    SchedulingEvidence,
    TableComparison,
    UnitEvidence,
    canonical,
    digest,
    require,
    unique_object,
    utc_now,
)
from core.managed_runtime.evidence import write_evidence  # noqa: E402
from core.managed_runtime.guard_probe import (  # noqa: E402
    ProbeDiagnostic,
    probe_environment,
    run_guard_probe,
)
from core.managed_runtime.guards import COVERAGE_SHA256  # noqa: E402
from core.managed_runtime.ownership import (  # noqa: E402
    OwnedUnit,
    SystemdHarness,
    command,
    preflight,
    read_checked,
    wait_until,
)
from core.managed_runtime.systemd import verify_schedule  # noqa: E402
from core.market_data.artifact_store import TemporaryLocalArtifactStore  # noqa: E402
from core.notifications.adapters import NotificationLog  # noqa: E402
from core.notifications.journal import JournalState  # noqa: E402
from core.observability.contracts import canonical as observation_canonical  # noqa: E402
from core.observability.reader import observer_engine  # noqa: E402
from core.operations import schema as ops  # noqa: E402
from core.operations.config import WorkerSettings  # noqa: E402
from core.operations.contracts import EventType, WorkerState  # noqa: E402
from core.operations.logging import LogRecord  # noqa: E402
from core.operations.recovery import RecoveryInspector  # noqa: E402
from core.operations.store import OperationsStore  # noqa: E402
from core.recovery_drill.backup import external_inventory  # noqa: E402
from core.recovery_drill.contracts import DrillError, Failure  # noqa: E402
from core.recovery_drill.files import OwnedRoot  # noqa: E402
from core.recovery_drill.inventory import TABLES, capture  # noqa: E402
from core.recovery_drill.ownership import (  # noqa: E402
    OwnedDatabase,
    PostgresHarness,
    bootstrap_url,
)
from core.release.contract import HEAD, VerifiedBundle, verify  # noqa: E402
from core.release.install import install  # noqa: E402
from tests.test_worker_postgres import _publish_synthetic_batch  # noqa: E402
from tools.recovery_fixture import seed  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class PreflightGate(StrEnum):
    A = "A"
    B = "B"
    C = "C"


class FixtureStage(StrEnum):
    OPEN = "OPEN"
    VERIFY_RELEASE = "VERIFY_RELEASE"
    INSTALL_RELEASE = "INSTALL_RELEASE"
    PROTECT_RELEASE = "PROTECT_RELEASE"
    PROFILE = "PROFILE"
    UNIT_ADMISSION = "UNIT_ADMISSION"
    REJECTION_INPUT = "REJECTION_INPUT"
    REJECTION_START = "REJECTION_START"
    REJECTION_WAIT = "REJECTION_WAIT"
    INITIAL_REJECTION = "INITIAL_REJECTION"
    REJECTION_SANDBOX = "REJECTION_SANDBOX"
    RELOAD = "RELOAD"
    CLOSEOUT_AFTER_RELOAD = "CLOSEOUT_AFTER_RELOAD"
    STOP = "STOP"
    CLOSEOUT_AFTER_STOP = "CLOSEOUT_AFTER_STOP"
    PG_SETUP = "PG_SETUP"
    WORKER_PROFILE = "WORKER_PROFILE"
    WORKER_UNIT_ADMISSION = "WORKER_UNIT_ADMISSION"
    WORKER_SYSTEMD_START = "WORKER_SYSTEMD_START"
    WORKER_DEGRADED_QUALIFICATION = "WORKER_DEGRADED_QUALIFICATION"
    WORKER_INVOCATION_BIND = "WORKER_INVOCATION_BIND"
    WORKER_SANDBOX_VERIFY = "WORKER_SANDBOX_VERIFY"
    WORKER_RESTART = "WORKER_RESTART"
    WORKER_STOP = "WORKER_STOP"
    WORKER_SIGKILL = "WORKER_SIGKILL"
    OBSERVER_FINISHED = "OBSERVER_FINISHED"
    OBSERVER_REPEAT = "OBSERVER_REPEAT"
    OBSERVER_CONFLICT = "OBSERVER_CONFLICT"
    OBSERVER_SIGKILL = "OBSERVER_SIGKILL"
    GUARD_AGGREGATION = "GUARD_AGGREGATION"
    AUTHORITY = "AUTHORITY"
    OWNERSHIP = "OWNERSHIP"
    TIMER_POLICY = "TIMER_POLICY"
    POLICY_INJECTION = "POLICY_INJECTION"
    CLEANUP = "CLEANUP"


class FixturePredicate(StrEnum):
    OPERATION_SUCCEEDED = "OPERATION_SUCCEEDED"
    EMPTY_GUARDS = "EMPTY_GUARDS"
    NO_SANDBOX = "NO_SANDBOX"
    TERMINAL_MATCH = "TERMINAL_MATCH"
    GENERATION_INCREASED = "GENERATION_INCREASED"
    INVOCATION_MATCH = "INVOCATION_MATCH"
    SHARED_NON_OVERLAP = "SHARED_NON_OVERLAP"
    EXACT_39_AUTHORITY = "EXACT_39_AUTHORITY"
    COPIED_CAPABILITY_REJECTED = "COPIED_CAPABILITY_REJECTED"
    TIMER_TARGET = "TIMER_TARGET"
    DUPLICATE_PROPERTY_REJECTED = "DUPLICATE_PROPERTY_REJECTED"
    CLEANUP_COMPLETE = "CLEANUP_COMPLETE"


class FixtureFailureCategory(StrEnum):
    MANAGED_ERROR = "MANAGED_ERROR"
    RECOVERY_DRILL_ERROR = "RECOVERY_DRILL_ERROR"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    DBAPI_ERROR = "DBAPI_ERROR"
    OS_ERROR = "OS_ERROR"
    FILE_NOT_FOUND_ERROR = "FILE_NOT_FOUND_ERROR"
    PERMISSION_ERROR = "PERMISSION_ERROR"
    TIMEOUT_ERROR = "TIMEOUT_ERROR"
    KEY_ERROR = "KEY_ERROR"
    VALUE_ERROR = "VALUE_ERROR"
    TYPE_ERROR = "TYPE_ERROR"
    RUNTIME_ERROR = "RUNTIME_ERROR"
    ASSERTION_ERROR = "ASSERTION_ERROR"
    SYSTEM_EXIT = "SYSTEM_EXIT"
    JSON_DECODE_ERROR = "JSON_DECODE_ERROR"
    ATTRIBUTE_ERROR = "ATTRIBUTE_ERROR"
    UNICODE_DECODE_ERROR = "UNICODE_DECODE_ERROR"
    INDEX_ERROR = "INDEX_ERROR"
    RECURSION_ERROR = "RECURSION_ERROR"
    OVERFLOW_ERROR = "OVERFLOW_ERROR"
    UNKNOWN = "UNKNOWN"


@dataclass(repr=False)
class FixtureDiagnostic:
    gate: PreflightGate = PreflightGate.A
    stage: FixtureStage = FixtureStage.OPEN
    predicate: FixturePredicate = FixturePredicate.OPERATION_SUCCEEDED
    unit_label: GuardUnitLabel | None = None
    failure_code: Code | Failure | None = None
    failure_category: FixtureFailureCategory = FixtureFailureCategory.UNKNOWN
    qualification: QualificationDiagnostic | None = None

    def at(
        self,
        stage: FixtureStage,
        predicate: FixturePredicate = FixturePredicate.OPERATION_SUCCEEDED,
        unit: OwnedUnit | None = None,
        system: SystemdHarness | None = None,
    ) -> None:
        self.stage, self.predicate = stage, predicate
        self.unit_label = system.guard_label(unit) if unit is not None and system else None

    def failure(
        self, error: BaseException, *, qualification: QualificationDiagnostic | None = None
    ) -> FixtureDiagnostic:
        """Snapshot only fixed enums; never retain exception text or arbitrary codes."""
        failed = replace(
            self,
            failure_code=None,
            failure_category=FixtureFailureCategory.UNKNOWN,
            qualification=qualification,
        )
        if isinstance(error, ManagedError):
            if isinstance(error.code, Code):
                failed.failure_code = error.code
                failed.failure_category = FixtureFailureCategory.MANAGED_ERROR
        elif isinstance(error, DrillError):
            if isinstance(error.code, Failure):
                failed.failure_code = error.code
                failed.failure_category = FixtureFailureCategory.RECOVERY_DRILL_ERROR
        elif isinstance(error, ValidationError):
            failed.failure_category = FixtureFailureCategory.VALIDATION_ERROR
        elif isinstance(error, DBAPIError):
            failed.failure_category = FixtureFailureCategory.DBAPI_ERROR
        else:
            failed.failure_category = {
                OSError: FixtureFailureCategory.OS_ERROR,
                FileNotFoundError: FixtureFailureCategory.FILE_NOT_FOUND_ERROR,
                PermissionError: FixtureFailureCategory.PERMISSION_ERROR,
                TimeoutError: FixtureFailureCategory.TIMEOUT_ERROR,
                KeyError: FixtureFailureCategory.KEY_ERROR,
                ValueError: FixtureFailureCategory.VALUE_ERROR,
                TypeError: FixtureFailureCategory.TYPE_ERROR,
                RuntimeError: FixtureFailureCategory.RUNTIME_ERROR,
                AssertionError: FixtureFailureCategory.ASSERTION_ERROR,
                SystemExit: FixtureFailureCategory.SYSTEM_EXIT,
                json.JSONDecodeError: FixtureFailureCategory.JSON_DECODE_ERROR,
                AttributeError: FixtureFailureCategory.ATTRIBUTE_ERROR,
                UnicodeDecodeError: FixtureFailureCategory.UNICODE_DECODE_ERROR,
                IndexError: FixtureFailureCategory.INDEX_ERROR,
                RecursionError: FixtureFailureCategory.RECURSION_ERROR,
                OverflowError: FixtureFailureCategory.OVERFLOW_ERROR,
            }.get(type(error), FixtureFailureCategory.UNKNOWN)
        if qualification is not None:
            failed.failure_code = qualification.failure_code
            failed.failure_category = qualification.failure_category
        return failed


class QualificationStage(StrEnum):
    SETTINGS_AND_STORE = "SETTINGS_AND_STORE"
    SYSTEMD_STATE = "SYSTEMD_STATE"
    DATABASE_STATUS = "DATABASE_STATUS"
    DEGRADED_RECOVERY_WITNESS = "DEGRADED_RECOVERY_WITNESS"
    INVOCATION_BIND = "INVOCATION_BIND"
    JOURNAL_FETCH = "JOURNAL_FETCH"
    JOURNAL_PARSE = "JOURNAL_PARSE"
    RECOVERY_BLOCKED_CORRELATION = "RECOVERY_BLOCKED_CORRELATION"
    FINAL_STATUS_RECHECK = "FINAL_STATUS_RECHECK"
    NO_READY_TRANSITION = "NO_READY_TRANSITION"


class QualificationPredicate(StrEnum):
    OPERATION_SUCCEEDED = "OPERATION_SUCCEEDED"
    STATUS_ELIGIBLE = "STATUS_ELIGIBLE"
    COMPLETED_UNSAFE_CHECK = "COMPLETED_UNSAFE_CHECK"
    RUNNING_INVOCATION = "RUNNING_INVOCATION"
    JOURNAL_AVAILABLE = "JOURNAL_AVAILABLE"
    MISSING_JOURNAL = "MISSING_JOURNAL"
    INVALID_JSON = "INVALID_JSON"
    INVALID_EVENT = "INVALID_EVENT"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    RECOVERY_BLOCKED_MISSING = "RECOVERY_BLOCKED_MISSING"
    COMPLETED_CHECK_EVENT_MISMATCH = "COMPLETED_CHECK_EVENT_MISMATCH"
    STATUS_STILL_QUALIFIED = "STATUS_STILL_QUALIFIED"
    NO_READY_TRANSITION = "NO_READY_TRANSITION"
    READY_TRANSITION_OBSERVED = "READY_TRANSITION_OBSERVED"


class QualificationSystemdState(StrEnum):
    ACTIVE = "active"
    ACTIVATING = "activating"
    INACTIVE = "inactive"
    FAILED = "failed"
    DEACTIVATING = "deactivating"
    RELOADING = "reloading"
    MAINTENANCE = "maintenance"


@dataclass(frozen=True, repr=False)
class QualificationObservations:
    systemd_state: QualificationSystemdState | None = None
    main_process_present: bool | None = None
    invocation_available: bool | None = None
    worker_state: WorkerState | None = None
    ownership_valid: bool | None = None
    heartbeat_fresh: bool | None = None
    recovery_complete: bool | None = None
    recovery_safe: bool | None = None
    unknown_count: int | None = None
    completed_unsafe_check: bool | None = None
    journal_present: bool | None = None
    worker_event_count: int | None = None
    worker_instance_match: bool | None = None
    generation_match: bool | None = None
    recovery_blocked_match: bool | None = None
    no_ready_transition: bool | None = None


@dataclass(repr=False)
class QualificationDiagnostic:
    stage: QualificationStage = QualificationStage.SETTINGS_AND_STORE
    predicate: QualificationPredicate = QualificationPredicate.OPERATION_SUCCEEDED
    observations: QualificationObservations = QualificationObservations()
    failure_code: Code | Failure | None = None
    failure_category: FixtureFailureCategory = FixtureFailureCategory.UNKNOWN

    def at(
        self,
        stage: QualificationStage,
        predicate: QualificationPredicate = QualificationPredicate.OPERATION_SUCCEEDED,
    ) -> None:
        self.stage, self.predicate = stage, predicate

    def observe_systemd(self, state: dict[str, str]) -> None:
        active = state.get("ActiveState")
        pid = state.get("MainPID")
        invocation = state.get("InvocationID")
        self.observations = replace(
            self.observations,
            systemd_state=next((v for v in QualificationSystemdState if v.value == active), None),
            main_process_present=any(c != "0" for c in pid)
            if type(pid) is str and pid.isascii() and pid.isdecimal()
            else None,
            invocation_available=(
                len(invocation) == 32 and all(c in "0123456789abcdef" for c in invocation)
            )
            if type(invocation) is str
            else None,
        )

    def observe_status(self, status: Any) -> None:
        # Observe only fixed state enums, exact booleans and a bounded count.
        # Missing fields are unavailable; never retain identity or timestamps.
        state = getattr(getattr(status, "state", None), "value", None)
        recovery = getattr(status, "recovery", None)
        count = getattr(recovery, "unknown_order_count", None)
        self.observations = replace(
            self.observations,
            worker_state=next((v for v in WorkerState if v.value == state), None),
            unknown_count=count if type(count) is int and 0 <= count <= 1_000_000 else None,
            **{
                key: value if type(value) is bool else None
                for key, value in (
                    ("ownership_valid", getattr(status, "ownership_valid", None)),
                    ("heartbeat_fresh", getattr(status, "heartbeat_fresh", None)),
                    ("recovery_complete", getattr(recovery, "complete", None)),
                    ("recovery_safe", getattr(recovery, "safe", None)),
                )
            },
        )

    def failure(self, error: BaseException) -> QualificationDiagnostic:
        classified = FixtureDiagnostic().failure(error)
        return replace(
            self,
            failure_code=classified.failure_code or Code.COMMAND,
            failure_category=classified.failure_category,
        )


def journal(
    unit: OwnedUnit, invocation: str, pid: int, *, diagnostic: QualificationDiagnostic | None = None
) -> list[LogRecord]:
    if diagnostic:
        diagnostic.at(QualificationStage.JOURNAL_FETCH, QualificationPredicate.JOURNAL_AVAILABLE)
    data = command(
        [
            "journalctl",
            "--no-pager",
            "--output=json",
            "--output-fields=MESSAGE,_PID,_SYSTEMD_UNIT,_SYSTEMD_INVOCATION_ID",
            "--lines=64",
            "_SYSTEMD_UNIT=" + unit.name,
            "_SYSTEMD_INVOCATION_ID=" + invocation,
            "_PID=" + str(pid),
        ]
    )
    if diagnostic:
        diagnostic.observations = replace(diagnostic.observations, journal_present=bool(data))
        if not data:
            diagnostic.predicate = QualificationPredicate.MISSING_JOURNAL
    lines = data.splitlines()
    require(len(lines) <= 64, Code.LIMIT)
    records = []
    marker_seen = False
    for line in lines:
        if diagnostic:
            diagnostic.at(QualificationStage.JOURNAL_PARSE, QualificationPredicate.INVALID_JSON)
        envelope = json.loads(line, object_pairs_hook=unique_object)
        if diagnostic:
            diagnostic.predicate = (
                QualificationPredicate.IDENTITY_MISMATCH
                if type(envelope) is dict
                else QualificationPredicate.INVALID_EVENT
            )
        require(
            envelope.get("_PID") == str(pid)
            and envelope.get("_SYSTEMD_INVOCATION_ID") == invocation
            and envelope.get("_SYSTEMD_UNIT") == unit.name
        )
        if diagnostic:
            diagnostic.predicate = QualificationPredicate.INVALID_EVENT
        message = envelope["MESSAGE"]
        if message == "MANAGED_GUARD=ARMED":
            # Dispatch emits once before Worker events. A 64-entry tail may omit it;
            # Guard-file and terminal evidence establish complete Guard coverage.
            require(not marker_seen and not records)
            marker_seen = True
            continue
        if diagnostic and type(message) in {str, bytes, bytearray}:
            diagnostic.predicate = QualificationPredicate.INVALID_JSON
        value = json.loads(message, object_pairs_hook=unique_object)
        if diagnostic:
            diagnostic.predicate = QualificationPredicate.INVALID_EVENT
        require(value.get("component") == "richman-worker")
        # Strict JSON validation accepts the wire datetime/UUID/enums without
        # coercing scalar fields such as a string or boolean generation.
        record = LogRecord.model_validate_json(message, strict=True)
        if diagnostic:
            diagnostic.predicate = QualificationPredicate.IDENTITY_MISMATCH
        require(record.deployment_sha == unit.profile.candidate_sha)
        records.append(record)
    if diagnostic:
        diagnostic.observations = replace(diagnostic.observations, worker_event_count=len(records))
    return records


def settings(profile: Profile, database: OwnedDatabase) -> WorkerSettings:
    values = expected_environment(profile, database.url.render_as_string(hide_password=False))
    arguments: dict[str, Any] = {
        k.lower(): v for k, v in values.items() if k.lower() in WorkerSettings.model_fields
    }
    return WorkerSettings(**{**arguments, "_env_file": None})


def completed_unsafe_check(status: Any) -> datetime | None:
    """The completed-check timestamp survives the non-ready hold; complete does not."""
    if (
        status.recovery.unknown_order_count != 1
        or status.recovery.model_copy(update={"complete": True}).safe
    ):
        return None
    try:
        completed = datetime.fromisoformat(status.last_completed_check_at)
        progress = datetime.fromisoformat(status.progress_at)
        observed = datetime.fromisoformat(status.db_timestamp)
    except (TypeError, ValueError):
        return None
    if any(value.utcoffset() != timedelta(0) for value in (completed, progress, observed)):
        return None
    return completed if completed <= progress <= observed else None


def no_ready_transition(unit: OwnedUnit, database: OwnedDatabase, status: Any) -> bool:
    """Audit the owned generation, including READY records older than bounded journal output."""
    with database.engine.connect() as connection, connection.begin():
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        return (
            connection.execute(
                select(ops.worker_audit.c.audit_id)
                .where(
                    ops.worker_audit.c.environment == status.environment,
                    ops.worker_audit.c.runtime_scope == UUID(unit.profile.runtime_scope),
                    ops.worker_audit.c.worker_instance == status.worker_instance,
                    ops.worker_audit.c.generation == status.generation,
                    ops.worker_audit.c.state == WorkerState.READY.value,
                )
                .limit(1)
            ).first()
            is None
        )


class Drill:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.header = {
            "run_id": str(uuid4()),
            "candidate_sha": args.expected_source_sha,
            "created_at": utc_now(),
        }
        self.cases: list[Case] = []
        self.invocations: list[Invocation] = []
        self.system = SystemdHarness(self.header["run_id"], os.environ.get("GITHUB_RUN_ID", ""))
        self.pg: PostgresHarness | None = None
        self.scopes: dict[str, set[UUID]] = {}
        self.expected_rejections: set[str] = set()
        self.unexpected_env_keys: tuple[str, ...] = ()
        self.observed_bpf_attach_types: tuple[str, ...] = ()
        self.sandbox_observations: list[SandboxObservation] = []
        self.probe_diagnostic: ProbeDiagnostic | None = None
        self.qualification_failure: QualificationDiagnostic | None = None
        self.cleanup = Cleanup()
        self.cleanup_failure_stage: CleanupStage | None = None
        self.release: Path | None = None
        self.verified: VerifiedBundle | None = None
        self.documents: dict[str, Header] = {
            "runtime-identity.json": RuntimeEvidence(
                **self.header,
                ci_run=os.environ.get("GITHUB_RUN_ID", "0"),
                ci_attempt=os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
                checkout_sha=args.expected_source_sha,
                release=None,
                python_version=platform.python_version(),
                systemd_version=None,
                boot_id_sha256=None,
                postgres_major=None,
                postgres_image_digest=None,
                database_bindings=(),
            ),
            "unit-policy.json": UnitEvidence(**self.header, units=(), sandbox_verified=False),
            "lifecycle-results.json": LifecycleEvidence(**self.header, cases=()),
            "scheduling-results.json": SchedulingEvidence(
                **self.header,
                interval_seconds=5,
                invocations=(),
                normal_completed=0,
                max_concurrent=0,
                conflicts=0,
                slow_verified=False,
                pause_resume_verified=False,
                degraded_continues=False,
                degraded_not_ready=False,
                journal_preserved=False,
                retry_cooldown_preserved=False,
            ),
            "authority-summary.json": AuthorityEvidence(
                **self.header,
                tables=(),
                catalog_equal=False,
                acl_equal=False,
                original_operations_equal=False,
                admitted_scope_count=0,
                operations_delta_valid=False,
                observer_read_only=False,
                observer_authority_equal=False,
                unknown_before=None,
                unknown_after=None,
                unknown_digest_before=None,
                unknown_digest_after=None,
                external_inventory_before=None,
                external_inventory_after=None,
            ),
            "safety-summary.json": SafetyEvidence(
                **self.header,
                calls=Calls(),
                guarded_invocations=0,
                complete_guard_records=0,
                guard_coverage_sha256=COVERAGE_SHA256,
                guard_probe_passed=False,
                secret_scan_passed=False,
            ),
        }

    def case(self, name: str, result: str, **fields: Any) -> None:
        require(name not in {c.case_id for c in self.cases}, Code.INTEGRITY)
        self.cases.append(
            Case(case_id=name, matched=True, expected=result, actual=result, **fields)
        )

    def new_profile(
        self,
        label: str,
        role: Literal["worker", "observer"],
        database: OwnedDatabase,
        *,
        scope: UUID | None = None,
        state: str | None = None,
        gate: bool = False,
    ) -> Profile:
        assert self.release is not None and self.verified is not None and self.pg is not None
        self.pg.validate(database)
        admitted = self.scopes.setdefault(database.name, set())
        if scope is None:
            scope = uuid4()
            with database.engine.connect() as c:
                for table in (ops.worker_leases, ops.worker_progress, ops.worker_audit):
                    require(
                        c.execute(select(table).where(table.c.runtime_scope == scope)).first()
                        is None,
                        Code.OWNERSHIP,
                    )
            admitted.add(scope)
        else:
            require(scope in admitted, Code.OWNERSHIP)
        require(len(admitted) <= 16, Code.LIMIT)
        account = self.system.validate_account()
        name = self.system.prefix + "-" + label + ".service"
        root = self.system.root
        return Profile(
            run_id=self.header["run_id"],
            candidate_sha=self.header["candidate_sha"],
            role=role,
            unit_name=name,
            root=str(root),
            release=str(self.release),
            control=str(root / "control"),
            working_directory=str(root / "control/cwd"),
            environment_file=str(root / "control" / (label + ".env")),
            state=state or str(root / "state" / label),
            metrics=str(root / "metrics" / label) if role == "observer" else None,
            uid=account.uid,
            gid=account.gid,
            runtime_scope=str(scope),
            host_reference=str(uuid4()),
            database_name=database.name,
            database_binding_sha256=database.fingerprint,
            bundle_sha256=self.verified.bundle_digest,
            manifest_sha256=self.verified.manifest_digest,
            wheel_sha256=self.verified.manifest["wheel"]["sha256"],
            receipt_sha256=digest((self.release / "installation-receipt.json").read_bytes()),
            interval_seconds=5,
            test_gate="BEFORE_OBSERVE" if gate else "NONE",
        )

    def add(self, profile: Profile, database: OwnedDatabase, *, timer: bool = False) -> OwnedUnit:
        assert self.verified is not None
        return self.system.add(
            profile,
            database.url.render_as_string(hide_password=False),
            self.verified.files["systemd/richman-worker.service.in"].decode(),
            timer=timer,
        )

    def start(self, unit: OwnedUnit) -> dict[str, str]:
        self.system.control("start", unit)

        def begun() -> dict[str, str] | None:
            value = self.system.validate(unit)
            if int(value.get("MainPID", "0")):
                return self.system.bind_running(unit)
            if value.get("ActiveState") == "failed":
                return value
            if value.get("ActiveState") == "activating" and value.get("SubState") == "auto-restart":
                return value
            # A short successful oneshot can finish between manager polls.
            if (
                value.get("ActiveState") == "inactive"
                and int(value.get("ExecMainPID", "0"))
                and self.system.records(unit)
            ):
                return value
            return None

        return wait_until(begun)

    def completed(self, unit: OwnedUnit, previous: int = 0) -> GuardRecord:
        def done() -> GuardRecord | None:
            records = self.system.records(unit)
            if len(records) > previous and records[-1].stage == "FINISHED":
                return records[-1]
            return None

        return wait_until(done, timeout=40)

    def once(self, unit: OwnedUnit) -> GuardRecord:
        previous = len(self.system.records(unit))
        self.start(unit)
        result = self.completed(unit, previous)
        wait_until(lambda: self.system.validate(unit).get("ActiveState") in {"inactive", "failed"})
        require(result.exit_code in {0, 1, 3})
        return result

    def worker_ready(self, unit: OwnedUnit, database: OwnedDatabase, target: str) -> Any:
        diagnostic = QualificationDiagnostic()
        self.qualification_failure = None
        try:
            return self._worker_ready(unit, database, target, diagnostic)
        except (Exception, SystemExit) as exc:
            self.qualification_failure = diagnostic.failure(exc)
            raise

    def _worker_ready(
        self,
        unit: OwnedUnit,
        database: OwnedDatabase,
        target: str,
        diagnostic: QualificationDiagnostic,
    ) -> Any:
        store = OperationsStore(database.engine, settings(unit.profile, database))
        last_status = None

        def qualified() -> Any | None:
            nonlocal last_status
            diagnostic.at(QualificationStage.SYSTEMD_STATE)
            state = self.system.validate(unit)
            diagnostic.observe_systemd(state)
            if state.get("ActiveState") in {"failed", "inactive"} and state.get("MainPID") == "0":
                failure = self.system.failure_detail(unit, state)
                self.unexpected_env_keys = failure.unexpected_keys
                raise ManagedError(failure.code)
            diagnostic.at(
                QualificationStage.DATABASE_STATUS, QualificationPredicate.STATUS_ELIGIBLE
            )
            status = store.status()
            last_status = status
            diagnostic.observe_status(status)
            if status.state.value == "FAILED":
                raise ManagedError(Code.WORKER_TERMINATED)
            if target == "READY" and status.state.value == "DEGRADED" and status.recovery.complete:
                raise ManagedError(Code.WORKER_RECOVERY)
            if status.state.value != target or not (
                status.ownership_valid and status.heartbeat_fresh
            ):
                return None
            if target == "DEGRADED":
                diagnostic.at(
                    QualificationStage.DEGRADED_RECOVERY_WITNESS,
                    QualificationPredicate.COMPLETED_UNSAFE_CHECK,
                )
                if status.worker_instance is None or status.generation is None:
                    return None
                witnessed = completed_unsafe_check(status) is not None
                diagnostic.observations = replace(
                    diagnostic.observations, completed_unsafe_check=witnessed
                )
                if witnessed:
                    return status
            elif status.recovery.complete:
                return status
            return None

        diagnostic.at(QualificationStage.SYSTEMD_STATE)
        try:
            result = wait_until(qualified)
        except ManagedError as exc:
            if exc.code == Code.TIMEOUT and last_status is not None:
                if last_status.state.value == "DEGRADED":
                    raise ManagedError(Code.WORKER_DEGRADED) from None
                if last_status.state.value == "READY":
                    raise ManagedError(Code.OWNERSHIP) from None
            raise
        diagnostic.at(QualificationStage.INVOCATION_BIND, QualificationPredicate.RUNNING_INVOCATION)
        running = self.system.bind_running(unit)
        diagnostic.observe_systemd(running)
        if target == "DEGRADED":
            diagnostic.at(
                QualificationStage.DEGRADED_RECOVERY_WITNESS,
                QualificationPredicate.COMPLETED_UNSAFE_CHECK,
            )
        completed = completed_unsafe_check(result) if target == "DEGRADED" else None

        def identity_matches() -> bool:
            diagnostic.at(
                QualificationStage.INVOCATION_BIND, QualificationPredicate.RUNNING_INVOCATION
            )
            invocation, pid = running["InvocationID"], int(running["MainPID"])
            diagnostic.at(
                QualificationStage.JOURNAL_FETCH, QualificationPredicate.JOURNAL_AVAILABLE
            )
            records = journal(unit, invocation, pid, diagnostic=diagnostic)
            if not records and diagnostic.observations.journal_present is False:
                return False
            diagnostic.at(
                QualificationStage.RECOVERY_BLOCKED_CORRELATION,
                QualificationPredicate.IDENTITY_MISMATCH,
            )
            diagnostic.observations = replace(
                diagnostic.observations,
                worker_event_count=len(records) if len(records) <= 64 else None,
                worker_instance_match=any(
                    r.worker_instance == result.worker_instance for r in records
                ),
                generation_match=any(r.generation == result.generation for r in records),
            )
            identity_records = [
                r
                for r in records
                if r.worker_instance == result.worker_instance and r.generation == result.generation
            ]
            if identity_records:
                diagnostic.predicate = QualificationPredicate.RECOVERY_BLOCKED_MISSING
            blocked_records = (
                [
                    r
                    for r in identity_records
                    if r.event_type == EventType.RECOVERY_BLOCKED
                    and r.operational_state == WorkerState.DEGRADED
                ]
                if target == "DEGRADED"
                else []
            )
            if blocked_records:
                diagnostic.predicate = QualificationPredicate.COMPLETED_CHECK_EVENT_MISMATCH
            matched = any(
                record.worker_instance == result.worker_instance
                and record.generation == result.generation
                and (
                    target != "DEGRADED"
                    or (
                        completed is not None
                        and record.event_type == EventType.RECOVERY_BLOCKED
                        and record.operational_state == WorkerState.DEGRADED
                        and record.timestamp.utcoffset() == timedelta(0)
                        and record.timestamp >= completed
                    )
                )
                for record in records
            )
            diagnostic.observations = replace(
                diagnostic.observations,
                recovery_blocked_match=matched if target == "DEGRADED" else None,
            )
            return matched

        try:
            wait_until(identity_matches)
        except ManagedError as exc:
            if exc.code == Code.TIMEOUT:
                raise ManagedError(Code.GUARD_MISSING) from None
            raise
        if target == "DEGRADED":
            diagnostic.at(
                QualificationStage.FINAL_STATUS_RECHECK,
                QualificationPredicate.STATUS_STILL_QUALIFIED,
            )
            current = store.status()
            diagnostic.observe_status(current)
            diagnostic.observations = replace(
                diagnostic.observations,
                worker_instance_match=current.worker_instance == result.worker_instance,
                generation_match=current.generation == result.generation,
            )
            require(
                current.state.value == "DEGRADED"
                and current.ownership_valid
                and current.heartbeat_fresh
                and current.worker_instance == result.worker_instance
                and current.generation == result.generation
                and completed_unsafe_check(current) == completed,
                Code.WORKER_DEGRADED,
            )
            diagnostic.at(
                QualificationStage.NO_READY_TRANSITION, QualificationPredicate.NO_READY_TRANSITION
            )
            no_ready = no_ready_transition(unit, database, current)
            diagnostic.observations = replace(diagnostic.observations, no_ready_transition=no_ready)
            if not no_ready:
                diagnostic.predicate = QualificationPredicate.READY_TRANSITION_OBSERVED
            require(no_ready, Code.WORKER_DEGRADED)
        return result

    def conflict(self, unit: OwnedUnit) -> LogRecord:
        running = self.system.bind_running(unit)

        def observed() -> LogRecord | None:
            return next(
                (
                    r
                    for r in journal(unit, running["InvocationID"], int(running["MainPID"]))
                    if r.event_type.value == "LEASE_CONFLICT"
                ),
                None,
            )

        value = wait_until(observed)
        require(value.generation is None and value.operational_state.value == "DEGRADED")
        return value

    def migration(self, database: OwnedDatabase) -> None:
        assert self.release is not None
        with patch.dict(
            os.environ, {"DATABASE_URL": database.url.render_as_string(hide_password=False)}
        ):
            cfg = Config(str(self.release / "alembic.ini"))
            migration_command.upgrade(cfg, HEAD)

    def reject(self, name: str, profile: Profile, database: OwnedDatabase, mutation: str) -> None:
        unit = self.add(profile, database)
        self.expected_rejections.add(unit.name)
        mutate_rejection(profile, mutation)
        self.start(unit)

        self.system.rejected_before_main(unit)
        with database.engine.connect() as c:
            for table in (ops.worker_leases, ops.worker_progress, ops.worker_audit):
                require(
                    c.execute(
                        select(table).where(table.c.runtime_scope == UUID(profile.runtime_scope))
                    ).first()
                    is None,
                    Code.AUTHORITY,
                )
        if mutation == "path":
            Path(profile.state).chmod(0o700)
        self.case(name, "REJECTED", exit_code=2)

    def guard_probe(self, database: OwnedDatabase) -> None:
        profile = self.new_profile("guard-probe", "observer", database)
        self.system.provision_profile(profile, database.url.render_as_string(hide_password=False))
        env = probe_environment(
            profile, database.url.render_as_string(hide_password=False), uuid4().hex
        )
        self.probe_diagnostic = ProbeDiagnostic()
        run_guard_probe(profile, env, self.probe_diagnostic)
        self.probe_diagnostic = None
        self.case("ZERO_CALL_PROBE", "BLOCKED_BEFORE_SIDE_EFFECT")

    def lifecycle(self, safe: OwnedDatabase) -> None:
        profile = self.new_profile("worker", "worker", safe)
        worker = self.add(profile, safe)
        self.start(worker)
        first = self.worker_ready(worker, safe, "READY")
        self.sandbox_observations.append(self.system.sandbox(worker))
        self.case("STARTUP", "READY", state="READY", generation_after=first.generation)
        duplicate = self.add(
            self.new_profile("duplicate", "worker", safe, scope=UUID(profile.runtime_scope)), safe
        )
        self.start(duplicate)
        conflict = self.conflict(duplicate)
        require(conflict.worker_instance != first.worker_instance)
        still = OperationsStore(safe.engine, settings(profile, safe)).status()
        require(
            still.worker_instance == first.worker_instance and still.generation == first.generation
        )
        self.system.control("stop", duplicate)
        self.case("DUPLICATE", "LEASE_CONFLICT", state="DEGRADED")
        self.system.control("restart", worker)
        wait_until(lambda: len(self.system.records(worker)) >= 2)
        second = self.worker_ready(worker, safe, "READY")
        require(
            second.worker_instance != first.worker_instance
            and second.generation == first.generation + 1
        )
        require(self.system.records(worker)[0].exit_code == 0)
        self.case(
            "CLEAN_RESTART",
            "RELEASED_NEW_GENERATION",
            generation_before=first.generation,
            generation_after=second.generation,
        )
        self.system.control("stop", worker)
        stopped = OperationsStore(safe.engine, settings(profile, safe)).status()
        require(stopped.state.value == "DISABLED" and stopped.owner_status == "RELEASED")
        require(self.system.records(worker)[-1].exit_code == 0)
        self.case("SIGTERM", "RELEASED", exit_code=0, signal="SIGTERM")
        # Use a separate unit to keep the frozen Worker start-limit budget intact.
        crash = self.add(self.new_profile("crash", "worker", safe), safe)
        self.start(crash)
        owner = self.worker_ready(crash, safe, "READY")
        old = self.system.signal(crash, "SIGKILL")
        wait_until(
            lambda: (
                self.system.validate(crash).get("InvocationID") not in {"", old}
                and int(self.system.validate(crash).get("MainPID", "0")) > 0
            )
        )
        replacement = self.conflict(crash)
        require(replacement.worker_instance != owner.worker_instance)
        self.case("CRASH", "NO_TAKEOVER", signal="SIGKILL", state="DEGRADED")

        def expired() -> bool:
            with safe.engine.connect() as c:
                return bool(
                    c.execute(
                        text(
                            "SELECT expires_at <= statement_timestamp() AND released_at IS NULL "
                            "FROM operations.worker_leases WHERE runtime_scope=:scope"
                        ),
                        {"scope": UUID(crash.profile.runtime_scope)},
                    ).scalar_one()
                )

        wait_until(expired, timeout=35)
        self.conflict(crash)
        stale = OperationsStore(safe.engine, settings(crash.profile, safe)).status()
        require(
            stale.worker_instance == owner.worker_instance
            and stale.generation == owner.generation
            and stale.owner_status == "STALE"
            and stale.state.value == "DEGRADED"
        )
        self.system.control("stop", crash)
        self.case(
            "STALE_UNRELEASED", "NO_TAKEOVER", state="DEGRADED", generation_after=stale.generation
        )

    def operations_valid(self, database: OwnedDatabase) -> None:
        admitted = self.scopes[database.name]
        with database.engine.connect() as c:
            for table in (ops.worker_leases, ops.worker_progress, ops.worker_audit):
                rows = (
                    c.execute(select(table).where(table.c.runtime_scope.in_(admitted)))
                    .mappings()
                    .all()
                )
                require(len(rows) <= 4096, Code.LIMIT)
                for row in rows:
                    require(row["environment"] == "DEVELOPMENT", Code.AUTHORITY)
                    if "deployment_sha" in row:
                        require(
                            row["deployment_sha"] == self.header["candidate_sha"], Code.AUTHORITY
                        )
                    if table is ops.worker_progress:
                        require(row["trading_enabled"] is False, Code.AUTHORITY)
                        lease = (
                            c.execute(
                                select(ops.worker_leases).where(
                                    ops.worker_leases.c.runtime_scope == row["runtime_scope"]
                                )
                            )
                            .mappings()
                            .one()
                        )
                        require(
                            row["generation"] == lease["generation"]
                            and row["worker_instance"] == lease["worker_instance"],
                            Code.AUTHORITY,
                        )

    def journal_state(self, unit: OwnedUnit) -> JournalState:
        raw = read_checked(
            Path(unit.profile.state) / "alerts.json",
            uid=unit.profile.uid,
            mode=0o600,
            maximum=256 * 1024,
        )
        value = JournalState.model_validate_json(raw)
        require(observation_canonical(value, 256 * 1024) == raw)
        return value

    def armed(self, unit: OwnedUnit, previous: str | None = None) -> GuardRecord:
        def ready() -> GuardRecord | None:
            values = self.system.records(unit)
            if values and values[-1].stage == "ARMED" and values[-1].invocation_id != previous:
                return values[-1]
            return None

        return wait_until(ready)

    def release_gate(self, unit: OwnedUnit, record: GuardRecord) -> None:
        self.system.create_file(
            Path(unit.profile.control) / (unit.name + "-" + record.invocation_id + ".continue"),
            record.invocation_id.encode(),
            0o440,
        )

    def observation(self, unknown: OwnedDatabase) -> None:
        worker = self.add(self.new_profile("unknown-worker", "worker", unknown), unknown)
        self.start(worker)
        status = self.worker_ready(worker, unknown, "DEGRADED")
        require(status.recovery.unknown_order_count == 1)
        self.case("UNKNOWN_PRESERVATION", "UNKNOWN_RETAINED", state="DEGRADED", unknown_count=1)
        scope = UUID(worker.profile.runtime_scope)
        profile = self.new_profile("observe", "observer", unknown, scope=scope)
        observer = self.add(profile, unknown)
        timer = self.add(profile, unknown, timer=True)
        self.system.control("start", timer)

        def six() -> list[GuardRecord] | None:
            records = self.system.records(observer)
            completed = [r for r in records if r.stage == "FINISHED"]
            return completed if len(completed) >= 6 else None

        normal = wait_until(six, timeout=65)
        self.system.control("stop", timer)
        wait_until(lambda: self.system.validate(observer).get("ActiveState") == "failed")
        require(all(r.exit_code == 1 for r in normal))
        state = self.system.validate(observer)
        require(state["Result"] == "exit-code" and state["ExecMainStatus"] == "1")
        require(state.get("SuccessExitStatus", "") == "")
        starts = [r.started_monotonic_us for r in normal]
        finishes = [r.finished_monotonic_us for r in normal if r.finished_monotonic_us is not None]
        require(len(finishes) == len(normal))
        verify_schedule(starts, finishes, 5)
        # The source of truth remains qualified DB recovery, never the manager result.
        require(
            OperationsStore(unknown.engine, settings(worker.profile, unknown)).status().state.value
            != "READY"
        )
        self.case("OBSERVER_EXIT_ONE", "FAILED_DEGRADED_TIMER_CONTINUES", exit_code=1)
        before_pause = len(self.system.records(observer))
        journal_before = self.journal_state(observer)
        time.sleep(15)
        require(len(self.system.records(observer)) == before_pause)
        require(self.journal_state(observer) == journal_before)
        self.system.control("start", timer)
        wait_until(
            lambda: (
                len([r for r in self.system.records(observer) if r.stage == "FINISHED"])
                > before_pause
            )
        )
        self.system.control("stop", timer)
        wait_until(
            lambda: self.system.validate(observer).get("ActiveState") in {"inactive", "failed"}
        )
        require(len(self.system.records(observer)) == before_pause + 1, Code.TIMING)
        self.case("TIMER_PAUSE_RESUME", "ONE_CURRENT_OBSERVATION_NO_REPLAY")

        # A protected checkpoint makes slow/non-overlap tests deterministic, with no
        # timing race against a fast DB query. The actual observer executes after it.
        slow = self.add(
            self.new_profile("slow", "observer", unknown, scope=scope, gate=True), unknown
        )
        slow_timer = self.add(slow.profile, unknown, timer=True)
        self.system.control("start", slow_timer)
        held = self.armed(slow)
        self.sandbox_observations.append(self.system.sandbox(slow))
        contender = self.add(
            self.new_profile(
                "observe-duplicate",
                "observer",
                unknown,
                scope=scope,
                state=slow.profile.state,
            ),
            unknown,
        )
        self.expected_rejections.add(contender.name)
        self.start(contender)
        conflict = wait_until(
            lambda: (
                self.system.validate(contender)
                if self.system.validate(contender).get("ActiveState") == "failed"
                else None
            )
        )
        require(conflict["ExecMainStatus"] == "4" and not self.system.records(contender))
        self.system.rejected_invocation_conflict(contender)
        assert contender.profile.metrics is not None and slow.profile.metrics is not None
        require(not any(Path(contender.profile.metrics).iterdir()))
        require(not any(Path(slow.profile.metrics).iterdir()))
        self.case("NON_OVERLAP", "INVOCATION_CONFLICT", exit_code=4)
        remaining = 8 - (time.monotonic_ns() // 1000 - held.started_monotonic_us) / 1_000_000
        if remaining > 0:
            time.sleep(remaining)
        self.release_gate(slow, held)
        finished = self.completed(slow)
        assert finished.finished_monotonic_us is not None
        require(finished.finished_monotonic_us - held.started_monotonic_us >= 8_000_000)
        following = self.armed(slow, held.invocation_id)
        require(len(self.system.records(slow)) == 2, Code.TIMING)
        self.release_gate(slow, following)
        next_finished = self.completed(slow, 1)
        assert next_finished.finished_monotonic_us is not None
        self.system.control("stop", slow_timer)
        wait_until(lambda: self.system.validate(slow).get("ActiveState") in {"inactive", "failed"})
        verify_schedule(
            [held.started_monotonic_us, following.started_monotonic_us],
            [finished.finished_monotonic_us, next_finished.finished_monotonic_us],
            5,
        )
        self.case(
            "SLOW_OBSERVER",
            "SINGLE_INVOCATION",
            elapsed_us=finished.finished_monotonic_us - held.started_monotonic_us,
        )

        crashed = self.add(
            self.new_profile("observe-crash", "observer", unknown, scope=scope, gate=True), unknown
        )
        self.start(crashed)
        armed = self.armed(crashed)
        lock = Path(crashed.profile.state) / "invocation.lock"
        inode = lock.stat().st_ino
        require(self.system.signal(crashed, "SIGKILL") == armed.invocation_id)
        wait_until(lambda: self.system.validate(crashed).get("ActiveState") == "failed")
        self.start(crashed)
        restarted = self.armed(crashed, armed.invocation_id)
        require(restarted.invocation_id != armed.invocation_id and lock.stat().st_ino == inode)
        self.release_gate(crashed, restarted)
        self.completed(crashed, 1)
        self.case("OBSERVER_CRASH", "KERNEL_LOCK_RELEASED", signal="SIGKILL")

        retry = self.add(
            self.new_profile("observe-retry", "observer", unknown, scope=scope), unknown
        )
        sink = Path(retry.profile.state) / "notifications.json"
        sink.write_bytes(observation_canonical(NotificationLog(), 256 * 1024))
        os.chown(sink, retry.profile.uid, retry.profile.gid)
        sink.chmod(0o400)  # Owned fixture: force local adapter rejection, keep journal valid.
        first = None
        for _ in range(4):
            self.once(retry)
            first = self.journal_state(retry)
            if first.pending:
                break
        require(first is not None and bool(first.pending))
        assert first is not None
        initial = {p.event.event_id: p for p in first.pending}
        for _ in range(2):
            time.sleep(2.1)
            self.once(retry)
        terminal = self.journal_state(retry)
        final = {p.event.event_id: p for p in terminal.last_delivery}
        require(bool(set(initial) & set(final)))
        for key in set(initial) & set(final):
            require(len(final[key].attempts) == 3 and final[key].terminal)
            require(final[key].attempts[: len(initial[key].attempts)] == initial[key].attempts)
        sink.chmod(0o600)  # Restore fixture permission; never erase alert journal/attempts.
        self.once(retry)
        resumed = self.journal_state(retry)
        retained = {p.event.event_id: p for p in resumed.last_delivery}
        for key in set(initial) & set(final):
            require(retained.get(key) == final[key])
        prior_lifecycles = {v.reason: v for v in first.lifecycles}
        after_lifecycles = {v.reason: v for v in resumed.lifecycles}
        for reason in prior_lifecycles.keys() & after_lifecycles.keys():
            require(prior_lifecycles[reason].lifecycle_id == after_lifecycles[reason].lifecycle_id)
            require(
                prior_lifecycles[reason].cooldown_until == after_lifecycles[reason].cooldown_until
            )
        self.case("JOURNAL_RETRY_COOLDOWN", "DURABLE_THREE_ATTEMPT_BUDGET")

        self.system.control("stop", worker)
        before = capture(unknown.engine)
        self.once(observer)
        require(capture(unknown.engine).summary == before.summary, Code.AUTHORITY)
        engine = observer_engine(settings(profile, unknown))
        try:
            with engine.connect() as c:
                require(c.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on")
                try:
                    c.exec_driver_sql("CREATE TABLE public.managed_readonly_probe (value integer)")
                except DBAPIError as exc:
                    require(getattr(exc.orig, "sqlstate", None) == "25006")
                else:
                    raise ManagedError(Code.AUTHORITY)
        finally:
            engine.dispose()
        require(capture(unknown.engine).summary == before.summary, Code.AUTHORITY)
        self.case("OBSERVER_READ_ONLY", "PG_25006_AUTHORITY_UNCHANGED")
        self.documents["scheduling-results.json"] = SchedulingEvidence(
            **self.header,
            interval_seconds=5,
            invocations=(),
            normal_completed=len(normal),
            max_concurrent=1,
            conflicts=1,
            slow_verified=True,
            pause_resume_verified=True,
            degraded_continues=True,
            degraded_not_ready=True,
            journal_preserved=True,
            retry_cooldown_preserved=True,
        )

    def collect_guards(self) -> None:
        complete = 0
        invocations = []
        seen: set[str] = set()
        observer_owners: dict[str, OwnedUnit] = {}
        first_failure: ManagedError | None = None
        for unit in self.system.units.values():
            if unit.role == "timer":
                continue
            try:
                records = self.system.terminal_records(
                    unit, expected_rejection=unit.name in self.expected_rejections
                )
                self.system.require_guard(
                    unit,
                    bool(records) or unit.name in self.expected_rejections,
                    GuardStage.AGGREGATION,
                    GuardPredicate.RECORD_MISSING,
                    expected_count=1,
                    observed_count=len(records),
                )
                for record in records:
                    self.system.require_guard(
                        unit,
                        record.invocation_id not in seen,
                        GuardStage.AGGREGATION,
                        GuardPredicate.INVOCATION_SET_MISMATCH,
                    )
                    seen.add(record.invocation_id)
            except ManagedError as exc:
                first_failure = first_failure or exc
                continue
            for record in records:
                complete += 1
                if unit.role == "observer":
                    killed = record.invocation_id in unit.killed
                    # Abrupt termination is separately attested by the harness; an
                    # absent finish is never silently treated as successful completion.
                    invocations.append(
                        Invocation(
                            invocation_id=record.invocation_id,
                            start_us=record.started_monotonic_us,
                            end_us=record.finished_monotonic_us
                            or unit.killed[record.invocation_id],
                            exit_code=record.exit_code if record.exit_code is not None else 137,
                            terminal="OWNED_SIGKILL" if killed else "FINISHED",
                        )
                    )
                    observer_owners[record.invocation_id] = unit
        if first_failure is not None:
            raise first_failure
        invocations.sort(key=lambda v: v.start_us)
        for first, second in zip(invocations, invocations[1:], strict=False):
            self.system.require_guard(
                observer_owners[second.invocation_id],
                first.end_us <= second.start_us,
                GuardStage.AGGREGATION,
                GuardPredicate.OBSERVER_OVERLAP,
            )
        schedule = self.documents["scheduling-results.json"]
        self.documents["scheduling-results.json"] = SchedulingEvidence.model_validate(
            {
                **schedule.model_dump(),
                "invocations": tuple(invocations),
            }
        )
        self.documents["safety-summary.json"] = SafetyEvidence(
            **self.header,
            calls=Calls(),
            guarded_invocations=complete,
            complete_guard_records=complete,
            guard_coverage_sha256=COVERAGE_SHA256,
            guard_probe_passed=True,
            secret_scan_passed=True,
        )

    def run(self) -> None:
        require(
            command(
                [
                    "git",
                    "-c",
                    "safe.directory=" + str(ROOT),
                    "-C",
                    str(ROOT),
                    "rev-parse",
                    "HEAD",
                ]
            )
            .decode()
            .strip()
            == self.args.expected_source_sha
        )
        self.system.open()
        self.verified = verify(
            self.args.bundle,
            expected_source_sha=self.args.expected_source_sha,
            expected_bundle_digest=self.args.expected_bundle_digest,
            require_host=True,
        )
        self.release = self.system.root / "releases" / self.verified.manifest["build_id"]
        install(
            self.args.bundle,
            self.release,
            expected_source_sha=self.args.expected_source_sha,
            expected_bundle_digest=self.args.expected_bundle_digest,
        )
        self.system.protect_release(self.release)
        self.pg = PostgresHarness(
            bootstrap_url(os.environ.get("TEST_DATABASE_URL", ""), os.environ.get("APP_ENV", "")),
            os.environ.get("RECOVERY_POSTGRES_CONTAINER_ID", ""),
            UUID(self.header["run_id"]),
        )
        safe, unknown = self.pg.create(), self.pg.create()
        for database in (safe, unknown):
            self.migration(database)
        safe_root, unknown_root = (
            self.system.root / "fixtures/safe",
            self.system.root / "fixtures/unknown",
        )
        self.system.mkdir(safe_root, 0o700)
        self.system.mkdir(unknown_root, 0o700)
        objects = OwnedRoot.create(unknown_root / "synthetic-artifacts")
        import pytest

        with pytest.MonkeyPatch.context() as patcher:
            _publish_synthetic_batch(safe.engine, safe_root, patcher)
        seed(unknown.engine, unknown_root)
        safe_before = capture(safe.engine)
        unknown_before = capture(unknown.engine, TemporaryLocalArtifactStore(objects.path))
        external_before = digest(canonical(external_inventory(unknown_before, objects)))
        self.documents["runtime-identity.json"] = RuntimeEvidence(
            **self.header,
            ci_run=os.environ["GITHUB_RUN_ID"],
            ci_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
            checkout_sha=self.args.expected_source_sha,
            release=ReleaseIdentity(
                build_id=self.verified.manifest["build_id"],
                source_sha=self.args.expected_source_sha,
                bundle_sha256=self.verified.bundle_digest,
                manifest_sha256=self.verified.manifest_digest,
                wheel_sha256=self.verified.manifest["wheel"]["sha256"],
                receipt_sha256=digest((self.release / "installation-receipt.json").read_bytes()),
                installed_path_sha256=digest(str(self.release).encode()),
            ),
            python_version=platform.python_version(),
            systemd_version=self.system.systemd_version,
            boot_id_sha256=self.system.boot_id_sha256,
            postgres_major=17,
            postgres_image_digest=self.pg.image_digest,
            database_bindings=(safe.fingerprint, unknown.fingerprint),
        )
        self.lifecycle(safe)
        for name, mutation in (
            ("CONFIG_REJECTION", "config"),
            ("SECRET_REJECTION", "secret"),
            ("PATH_REJECTION", "path"),
        ):
            self.reject(name, self.new_profile(mutation, "worker", safe), safe, mutation)
        invalid = self.new_profile("invalid-identity", "worker", safe).model_copy(
            update={"bundle_sha256": "0" * 64}
        )
        self.reject("IDENTITY_REJECTION", invalid, safe, "identity")
        self.guard_probe(unknown)
        self.observation(unknown)
        require(
            RecoveryInspector(unknown.engine).inspect().unknown_order_count == 1, Code.AUTHORITY
        )
        self.system.stop_all()
        self.collect_guards()
        for database in (safe, unknown):
            self.operations_valid(database)
        safe_after = capture(safe.engine, new_scopes=frozenset(self.scopes[safe.name]))
        unknown_after = capture(
            unknown.engine,
            TemporaryLocalArtifactStore(objects.path),
            new_scopes=frozenset(self.scopes[unknown.name]),
        )
        require(safe_after.summary == safe_before.summary, Code.AUTHORITY)
        require(unknown_after.summary == unknown_before.summary, Code.AUTHORITY)
        external_after = digest(canonical(external_inventory(unknown_after, objects)))
        require(external_before == external_after, Code.AUTHORITY)
        unknown_tables = {
            "market_data.oms_orders",
            "market_data.oms_events",
            "market_data.kis_paper_submission_attempts",
        }
        before_digest = digest(
            canonical([t for t in unknown_before.summary.tables if t.table in unknown_tables])
        )
        after_digest = digest(
            canonical([t for t in unknown_after.summary.tables if t.table in unknown_tables])
        )
        self.documents["authority-summary.json"] = AuthorityEvidence(
            **self.header,
            tables=tuple(
                TableComparison(
                    table=a.table,
                    before_rows=a.row_count,
                    after_rows=b.row_count,
                    before_sha256=a.sha256,
                    after_sha256=b.sha256,
                )
                for a, b in zip(
                    unknown_before.summary.tables, unknown_after.summary.tables, strict=True
                )
            ),
            catalog_equal=True,
            acl_equal=True,
            original_operations_equal=True,
            admitted_scope_count=sum(map(len, self.scopes.values())),
            operations_delta_valid=True,
            observer_read_only=True,
            observer_authority_equal=True,
            unknown_before=1,
            unknown_after=1,
            unknown_digest_before=before_digest,
            unknown_digest_after=after_digest,
            external_inventory_before=external_before,
            external_inventory_after=external_after,
        )
        self.case("AUTHORITY_PRESERVATION", "EXACT_39_TABLE_AUTHORITY")
        owned = next(iter(self.system.units.values()))
        try:
            self.system.validate(replace(owned))
        except ManagedError as exc:
            require(exc.code == Code.OWNERSHIP)
        else:
            raise ManagedError(Code.OWNERSHIP)
        from core.recovery_drill.contracts import DrillError, Failure

        try:
            self.pg.validate(replace(safe))
        except DrillError as exc:
            require(exc.code == Failure.OWNERSHIP)
        else:
            raise ManagedError(Code.OWNERSHIP)
        self.case("CLEANUP_OWNERSHIP", "COPIED_CAPABILITIES_REJECTED")
        self.documents["unit-policy.json"] = UnitEvidence(
            **self.header,
            units=self.system.policy_evidence(),
            sandbox_verified=True,
            sandbox_observations=tuple(self.sandbox_observations),
        )

    def close(self) -> None:
        self.cleanup_failure_stage = CleanupStage.STOP_UNITS
        self.system.stop_all()
        self.cleanup = self.cleanup.model_copy(
            update={
                "owner_process_verified": True,
                "timers_stopped": True,
                "services_stopped": True,
                "cgroups_empty": True,
            }
        )
        if self.pg is not None:
            self.cleanup_failure_stage = CleanupStage.QUIESCE_DATABASE
            for cap in tuple(self.pg.registry.values()):
                self.pg.quiescent(cap)
            self.cleanup = self.cleanup.model_copy(update={"db_sessions_zero": True})
            self.cleanup_failure_stage = CleanupStage.REMOVE_DATABASES
            self.pg.close()
            require(not self.pg.registry, Code.CLEANUP)
        self.cleanup = self.cleanup.model_copy(
            update={"db_sessions_zero": True, "owned_databases_removed": True}
        )
        self.cleanup_failure_stage = CleanupStage.REMOVE_OWNED_RESOURCES
        self.system.remove()
        self.cleanup = self.cleanup.model_copy(
            update={
                "unit_files_removed": True,
                "owned_paths_removed": True,
                "owned_account_removed": True,
                "daemon_reload_verified": True,
                "completed_at": utc_now(),
            }
        )
        self.cleanup_failure_stage = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--guard-probe-only", action="store_true")
    parser.add_argument("--observer-policy-fixture-only", action="store_true")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--expected-source-sha")
    parser.add_argument("--expected-bundle-digest")
    parser.add_argument("--evidence-output", type=Path)
    args = parser.parse_args(argv)
    if args.preflight_only:
        try:
            preflight(root_required=False)
            print("MANAGED_SYSTEMD_PREFLIGHT=PASS")
            return 0
        except Exception:
            print("MANAGED_SYSTEMD_PREFLIGHT=FAIL")
            return 1
    required = [args.bundle, args.expected_source_sha, args.expected_bundle_digest]
    require(not (args.guard_probe_only and args.observer_policy_fixture_only), Code.CONFIG)
    if not (args.guard_probe_only or args.observer_policy_fixture_only):
        required.append(args.evidence_output)
    require(all(required), Code.CONFIG)
    if args.guard_probe_only:
        return guard_probe_fixture(args)
    if args.observer_policy_fixture_only:
        return observer_policy_fixture(args)
    require(
        args.evidence_output.is_absolute()
        and args.evidence_output.parent == args.evidence_output.parent.resolve(),
        Code.PATH,
    )
    drill = Drill(args)
    failures: list[Code] = []
    policy_attribution: PolicyAttribution | None = None
    guard_attribution: GuardAttribution | None = None
    integrity_attribution: IntegrityAttribution | None = None
    qualification_failure: QualificationDiagnostic | None = None

    def interrupted(*_args: object) -> None:
        raise ManagedError(Code.TIMEOUT)

    previous = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGINT, signal.SIGTERM)}
    if sys.platform == "linux":
        previous[signal.SIGALRM] = signal.signal(signal.SIGALRM, interrupted)
        signal.alarm(540)
    try:
        drill.run()
    except ManagedError as exc:
        failures.append(exc.code)
        qualification_failure = getattr(drill, "qualification_failure", None)
        policy_attribution = exc.policy_attribution
        guard_attribution = exc.guard_attribution
        integrity_attribution = exc.integrity_attribution
        drill.observed_bpf_attach_types = exc.observed_bpf_attach_types
    except (Exception, SystemExit):
        failures.append(Code.COMMAND)
        qualification_failure = getattr(drill, "qualification_failure", None)
    finally:
        if sys.platform == "linux":
            signal.alarm(0)
        # Allow the bounded cleanup to finish after a single cancellation signal.
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, signal.SIG_IGN)
        try:
            if drill.system.account is not None:
                drill.close()
        except Exception:
            failures.append(Code.CLEANUP)
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    drill.documents["lifecycle-results.json"] = LifecycleEvidence(
        **drill.header, cases=tuple(drill.cases)
    )
    write_evidence(
        args.evidence_output,
        drill.documents,
        drill.cleanup,
        tuple(dict.fromkeys(failures)),
        unexpected_env_keys=drill.unexpected_env_keys,
        observed_bpf_attach_types=drill.observed_bpf_attach_types,
        probe_failure_stage=(drill.probe_diagnostic.stage if drill.probe_diagnostic else None),
        probe_exit_code=(drill.probe_diagnostic.exit_code if drill.probe_diagnostic else None),
        policy_attribution=policy_attribution,
        guard_attribution=guard_attribution,
        integrity_attribution=integrity_attribution,
        cleanup_failure_stage=getattr(drill, "cleanup_failure_stage", None),
    )
    # Publish only metadata to the invoking CI runner; private run material is gone.
    if sys.platform == "linux" and os.geteuid() == 0:
        uid, gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
        require(uid > 0 and gid > 0, Code.OWNERSHIP)
        for path in args.evidence_output.iterdir():
            os.chown(path, uid, gid)
        os.chown(args.evidence_output, uid, gid)
    print("PHASE12C_MANAGED_RUNTIME=" + ("FAIL" if failures else "PASS"))
    if guard_attribution is not None:
        print_guard_failure(guard_attribution)
    if integrity_attribution is not None:
        print_integrity_failure(integrity_attribution)
    if qualification_failure is not None:
        print_qualification_failure(qualification_failure)
    return 1 if failures else 0


def print_qualification_failure(diagnostic: QualificationDiagnostic) -> None:
    """One bounded console record; diagnostics never become acceptance evidence."""

    def enum_text(value: object, allowed: tuple[type[StrEnum], ...]) -> str:
        return (
            value.value if isinstance(value, StrEnum) and type(value) in allowed else "UNAVAILABLE"
        )

    parts = [
        "WORKER_QUALIFICATION",
        "SUBSTAGE=" + enum_text(diagnostic.stage, (QualificationStage,)),
        "PREDICATE=" + enum_text(diagnostic.predicate, (QualificationPredicate,)),
        "CODE=" + enum_text(diagnostic.failure_code, (Code, Failure)),
        "CATEGORY=" + enum_text(diagnostic.failure_category, (FixtureFailureCategory,)),
    ]
    for field in fields(QualificationObservations):
        value = getattr(diagnostic.observations, field.name)
        if type(value) is bool:
            safe = "YES" if value else "NO"
        elif field.name in {"unknown_count", "worker_event_count"} and type(value) is int:
            maximum = 64 if field.name == "worker_event_count" else 1_000_000
            safe = str(value) if 0 <= value <= maximum else "UNAVAILABLE"
        else:
            safe = enum_text(value, (QualificationSystemdState, WorkerState))
        parts.append(field.name.upper() + "=" + safe)
    print(" ".join(parts))


def print_guard_failure(guard_attribution: GuardAttribution) -> None:
    print(
        "GUARD_FAILURE"
        + " ROLE="
        + guard_attribution.role.value
        + " UNIT_LABEL="
        + guard_attribution.unit_label.value
        + " STAGE="
        + guard_attribution.stage.value
        + " PREDICATE="
        + guard_attribution.predicate.value
        + " CODE="
        + guard_attribution.code.value
        + " EXPECTED_COUNT="
        + (
            str(guard_attribution.expected_count)
            if guard_attribution.expected_count is not None
            else "NONE"
        )
        + " OBSERVED_COUNT="
        + (
            str(guard_attribution.observed_count)
            if guard_attribution.observed_count is not None
            else "NONE"
        )
    )
    print_rejection_observation(guard_attribution)


def print_integrity_failure(detail: IntegrityAttribution) -> None:
    print(
        "INTEGRITY_FAILURE ROLE="
        + detail.role.value
        + " UNIT_LABEL="
        + detail.unit_label.value
        + " STAGE="
        + detail.stage.value
        + " PREDICATE="
        + detail.predicate.value
    )
    print_rejection_observation(detail)


def print_rejection_observation(detail: GuardAttribution | IntegrityAttribution) -> None:
    observation = detail.rejection_observation
    if observation is not None:
        print(
            "REJECTION_OBSERVATION ACTIVE_STATE="
            + observation.active_state
            + " SUB_STATE="
            + observation.sub_state
            + " RESULT="
            + observation.result
            + " N_RESTARTS="
            + (str(observation.n_restarts) if observation.n_restarts is not None else "OTHER")
        )


def guard_probe_fixture(args: argparse.Namespace) -> int:
    """Exercise the exact installed child without a DB or systemd service."""
    drill = Drill(args)
    passed = False
    diagnostic = ProbeDiagnostic()
    try:
        drill.system.open()
        drill.verified = verify(
            args.bundle,
            expected_source_sha=args.expected_source_sha,
            expected_bundle_digest=args.expected_bundle_digest,
            require_host=True,
        )
        drill.release = drill.system.root / "releases" / drill.verified.manifest["build_id"]
        install(
            args.bundle,
            drill.release,
            expected_source_sha=args.expected_source_sha,
            expected_bundle_digest=args.expected_bundle_digest,
        )
        drill.system.protect_release(drill.release)
        account = drill.system.validate_account()
        root = drill.system.root
        database_name = "richman_recovery_" + uuid4().hex
        profile = Profile(
            run_id=drill.header["run_id"],
            candidate_sha=args.expected_source_sha,
            role="observer",
            unit_name=drill.system.prefix + "-guard-probe.service",
            root=str(root),
            release=str(drill.release),
            control=str(root / "control"),
            working_directory=str(root / "control/cwd"),
            environment_file=str(root / "control/guard-probe.env"),
            state=str(root / "state/guard-probe"),
            metrics=str(root / "metrics/guard-probe"),
            uid=account.uid,
            gid=account.gid,
            runtime_scope=str(uuid4()),
            host_reference=str(uuid4()),
            database_name=database_name,
            database_binding_sha256="0" * 64,
            bundle_sha256=drill.verified.bundle_digest,
            manifest_sha256=drill.verified.manifest_digest,
            wheel_sha256=drill.verified.manifest["wheel"]["sha256"],
            receipt_sha256=digest((drill.release / "installation-receipt.json").read_bytes()),
            interval_seconds=5,
        )
        database_url = (
            "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/" + database_name
        )
        drill.system.provision_profile(profile, database_url)
        env = probe_environment(profile, database_url, uuid4().hex)
        run_guard_probe(profile, env, diagnostic)
        passed = True
    except (Exception, SystemExit):
        passed = False
    finally:
        if drill.system.account is not None:
            try:
                drill.close()
            except (Exception, SystemExit):
                passed = False
    if passed:
        print("MANAGED_GUARD_PROBE_FIXTURE=PASS")
    else:
        exit_code = diagnostic.exit_code
        print(
            "MANAGED_GUARD_PROBE_FIXTURE=FAIL"
            + " STAGE="
            + diagnostic.stage.value
            + " EXIT_CODE="
            + (str(exit_code) if exit_code is not None else "UNKNOWN")
        )
    return 0 if passed else 1


def mutate_rejection(profile: Profile, mutation: str) -> None:
    """The same bounded invalid inputs for full acceptance and independent preflight."""
    require(mutation in {"config", "secret", "path", "identity"}, Code.CONFIG)
    if mutation == "config":
        path = Path(profile.environment_file)
        path.write_bytes(
            path.read_bytes().replace(b"TRADING_ENABLED=false", b"TRADING_ENABLED=true")
        )
    elif mutation == "secret":
        with Path(profile.environment_file).open("ab") as stream:
            stream.write(b"KIS_APP_SECRET=MANAGED_FAKE_KIS_SECRET_12C\n")
    elif mutation == "path":
        Path(profile.state).chmod(0o777)


def rejection_closeout_fixture(
    drill: Drill,
    profile: Profile,
    database_url: str,
    worker_template: str,
    diagnostic: FixtureDiagnostic | None = None,
) -> None:
    """Real pre-start rejection across later unit additions, without creating a DB."""
    diagnostic = diagnostic or FixtureDiagnostic()
    rejected_units = []
    for mutation, label in (
        ("config", "config"),
        ("secret", "secret"),
        ("path", "path"),
        ("identity", "invalid-identity"),
    ):
        diagnostic.at(FixtureStage.PROFILE)
        rejected_profile = Profile.model_validate(
            {
                **profile.model_dump(),
                "role": "worker",
                "unit_name": drill.system.prefix + "-" + label + ".service",
                "environment_file": str(drill.system.root / "control" / (label + ".env")),
                "state": str(drill.system.root / "state" / label),
                "metrics": None,
                "bundle_sha256": "0" * 64 if mutation == "identity" else profile.bundle_sha256,
            }
        )
        diagnostic.at(FixtureStage.UNIT_ADMISSION)
        rejected = drill.system.add(rejected_profile, database_url, worker_template)
        drill.expected_rejections.add(rejected.name)
        diagnostic.at(FixtureStage.REJECTION_INPUT, unit=rejected, system=drill.system)
        mutate_rejection(rejected_profile, mutation)
        diagnostic.at(FixtureStage.REJECTION_START, unit=rejected, system=drill.system)
        drill.start(rejected)
        diagnostic.at(FixtureStage.INITIAL_REJECTION, unit=rejected, system=drill.system)
        drill.system.rejected_before_main(rejected)
        diagnostic.at(
            FixtureStage.REJECTION_SANDBOX, FixturePredicate.NO_SANDBOX, rejected, drill.system
        )
        require(not list(Path(rejected.profile.state).glob("sandbox-*.json")), Code.INTEGRITY)
        if mutation == "path":
            Path(rejected_profile.state).chmod(0o700)
        rejected_units.append(rejected)
    # Also exercise the last rejection across a reload, just as later Observer
    # admission does in full acceptance. Do not start any of these units again.
    diagnostic.at(FixtureStage.RELOAD)
    drill.system.reload()
    for rejected in rejected_units:
        diagnostic.at(
            FixtureStage.CLOSEOUT_AFTER_RELOAD,
            FixturePredicate.EMPTY_GUARDS,
            rejected,
            drill.system,
        )
        require(
            not drill.system.terminal_records(rejected, expected_rejection=True), Code.INTEGRITY
        )
    diagnostic.at(FixtureStage.STOP)
    drill.system.stop_all()
    for rejected in rejected_units:
        diagnostic.at(
            FixtureStage.CLOSEOUT_AFTER_STOP, FixturePredicate.EMPTY_GUARDS, rejected, drill.system
        )
        require(
            not drill.system.terminal_records(rejected, expected_rejection=True), Code.INTEGRITY
        )
        diagnostic.at(
            FixtureStage.REJECTION_SANDBOX, FixturePredicate.NO_SANDBOX, rejected, drill.system
        )
        require(not list(Path(rejected.profile.state).glob("sandbox-*.json")), Code.INTEGRITY)


def guard_terminal_fixture(
    drill: Drill, diagnostic: FixtureDiagnostic
) -> tuple[OwnedUnit, OwnedUnit]:
    """One owned UNKNOWN fixture; invoke existing applications and collection code."""
    diagnostic.gate = PreflightGate.B
    diagnostic.at(FixtureStage.PG_SETUP)
    drill.pg = PostgresHarness(
        bootstrap_url(os.environ.get("TEST_DATABASE_URL", ""), os.environ.get("APP_ENV", "")),
        os.environ.get("RECOVERY_POSTGRES_CONTAINER_ID", ""),
        UUID(drill.header["run_id"]),
    )
    database = drill.pg.create()
    drill.migration(database)
    fixture_root = drill.system.root / "fixtures/guard-collection"
    drill.system.mkdir(fixture_root, 0o700)
    seed(database.engine, fixture_root)
    before = capture(database.engine)
    require(
        tuple(t.table for t in before.summary.tables) == TABLES and len(TABLES) == 39,
        Code.AUTHORITY,
    )
    require(RecoveryInspector(database.engine).inspect().unknown_order_count == 1, Code.AUTHORITY)

    diagnostic.at(FixtureStage.WORKER_PROFILE)
    worker_profile = drill.new_profile("worker", "worker", database)
    diagnostic.at(FixtureStage.WORKER_UNIT_ADMISSION)
    worker = drill.add(worker_profile, database)
    diagnostic.at(FixtureStage.WORKER_SYSTEMD_START, unit=worker, system=drill.system)
    drill.start(worker)
    diagnostic.at(FixtureStage.WORKER_DEGRADED_QUALIFICATION, unit=worker, system=drill.system)
    first = drill.worker_ready(worker, database, "DEGRADED")
    diagnostic.at(FixtureStage.WORKER_INVOCATION_BIND, unit=worker, system=drill.system)
    first_invocation = drill.system.bind_running(worker)["InvocationID"]
    diagnostic.at(FixtureStage.WORKER_SANDBOX_VERIFY, unit=worker, system=drill.system)
    drill.system.sandbox(worker)
    diagnostic.at(FixtureStage.WORKER_RESTART, FixturePredicate.GENERATION_INCREASED)
    drill.system.control("restart", worker)
    store = OperationsStore(database.engine, settings(worker.profile, database))

    def advanced() -> bool:
        current = drill.system.validate(worker)
        if (
            current.get("InvocationID", "") in {"", first_invocation}
            or int(current.get("MainPID", "0")) <= 0
        ):
            return False
        status = store.status()
        return status.generation is not None and status.generation > first.generation

    wait_until(advanced)
    second = drill.worker_ready(worker, database, "DEGRADED")
    require(second.generation > first.generation, Code.INTEGRITY)
    diagnostic.at(FixtureStage.WORKER_STOP, FixturePredicate.TERMINAL_MATCH)
    drill.system.control("stop", worker)
    normal = drill.system.terminal_records(worker)
    require(
        len(normal) == 2 and all(r.stage == "FINISHED" and r.exit_code == 0 for r in normal),
        Code.INTEGRITY,
    )
    diagnostic.at(FixtureStage.WORKER_SIGKILL, FixturePredicate.INVOCATION_MATCH)
    drill.start(worker)
    drill.worker_ready(worker, database, "DEGRADED")
    armed_worker = drill.armed(worker)
    require(drill.system.signal(worker, "SIGKILL") == armed_worker.invocation_id, Code.INTEGRITY)
    # Cancel the already scheduled restart while retaining terminal evidence.
    drill.system.control("stop", worker)
    require(len(drill.system.terminal_records(worker)) == 3, Code.INTEGRITY)

    diagnostic.at(FixtureStage.OBSERVER_FINISHED, FixturePredicate.TERMINAL_MATCH)
    scope = UUID(worker.profile.runtime_scope)
    observer = drill.add(drill.new_profile("observe", "observer", database, scope=scope), database)
    one = drill.once(observer)
    require(one.stage == "FINISHED" and one.exit_code == 1, Code.INTEGRITY)
    drill.system.probe_record(observer, one.invocation_id)
    diagnostic.at(FixtureStage.OBSERVER_REPEAT, FixturePredicate.INVOCATION_MATCH)
    two = drill.once(observer)
    require(two.invocation_id != one.invocation_id, Code.INTEGRITY)
    timer = drill.add(observer.profile, database, timer=True)
    drill.system.control("start", timer)
    drill.completed(observer, 2)
    drill.system.control("stop", timer)
    wait_until(lambda: drill.system.validate(observer).get("ActiveState") == "failed")

    diagnostic.at(FixtureStage.OBSERVER_CONFLICT, FixturePredicate.SHARED_NON_OVERLAP)
    slow = drill.add(
        drill.new_profile("slow", "observer", database, scope=scope, gate=True), database
    )
    drill.start(slow)
    held = drill.armed(slow)
    contender = drill.add(
        drill.new_profile(
            "observe-duplicate", "observer", database, scope=scope, state=slow.profile.state
        ),
        database,
    )
    drill.expected_rejections.add(contender.name)
    drill.start(contender)
    wait_until(lambda: drill.system.validate(contender).get("ActiveState") == "failed")
    drill.system.rejected_invocation_conflict(contender)
    require(not drill.system.terminal_records(contender, expected_rejection=True), Code.INTEGRITY)
    assert contender.profile.metrics is not None and slow.profile.metrics is not None
    require(
        not any(Path(contender.profile.metrics).iterdir())
        and not any(Path(slow.profile.metrics).iterdir()),
        Code.INTEGRITY,
    )
    drill.release_gate(slow, held)
    finished = drill.completed(slow)
    require(finished.invocation_id == held.invocation_id, Code.INTEGRITY)
    wait_until(lambda: drill.system.validate(slow).get("ActiveState") == "failed")

    diagnostic.at(FixtureStage.OBSERVER_SIGKILL, FixturePredicate.INVOCATION_MATCH)
    crashed = drill.add(
        drill.new_profile("observe-crash", "observer", database, scope=scope, gate=True), database
    )
    drill.start(crashed)
    armed = drill.armed(crashed)
    lock = Path(crashed.profile.state) / "invocation.lock"
    inode = lock.stat().st_ino
    require(drill.system.signal(crashed, "SIGKILL") == armed.invocation_id, Code.INTEGRITY)
    wait_until(lambda: drill.system.validate(crashed).get("ActiveState") == "failed")
    drill.start(crashed)
    next_armed = drill.armed(crashed, armed.invocation_id)
    require(lock.stat().st_ino == inode, Code.INTEGRITY)
    drill.release_gate(crashed, next_armed)
    drill.completed(crashed, 1)
    wait_until(lambda: drill.system.validate(crashed).get("ActiveState") == "failed")

    diagnostic.at(FixtureStage.STOP)
    drill.system.stop_all()
    diagnostic.at(FixtureStage.GUARD_AGGREGATION)
    drill.collect_guards()
    schedule = drill.documents["scheduling-results.json"]
    assert isinstance(schedule, SchedulingEvidence)
    diagnostic.at(FixtureStage.GUARD_AGGREGATION, FixturePredicate.SHARED_NON_OVERLAP)
    require(
        all(
            a.end_us <= b.start_us
            for a, b in zip(schedule.invocations, schedule.invocations[1:], strict=False)
        ),
        Code.INTEGRITY,
    )
    diagnostic.at(FixtureStage.AUTHORITY, FixturePredicate.EXACT_39_AUTHORITY)
    drill.operations_valid(database)
    after = capture(database.engine, new_scopes=frozenset(drill.scopes[database.name]))
    require(before.summary == after.summary, Code.AUTHORITY)
    require(RecoveryInspector(database.engine).inspect().unknown_order_count == 1, Code.AUTHORITY)
    diagnostic.at(FixtureStage.OWNERSHIP, FixturePredicate.COPIED_CAPABILITY_REJECTED)
    for validate, capability in ((drill.system.validate, worker), (drill.pg.validate, database)):
        try:
            validate(replace(capability))
        except Exception as exc:
            # Both controllers use their existing exact ownership error enums.
            require(
                getattr(getattr(exc, "code", None), "value", None) == Code.OWNERSHIP.value,
                Code.INTEGRITY,
            )
        else:
            raise ManagedError(Code.OWNERSHIP)
    return observer, timer


def observer_policy_fixture(args: argparse.Namespace) -> int:
    """Real owned systemd admission plus an injected policy failure before cleanup."""
    drill = Drill(args)
    passed = False
    cleaned = False
    attribution: PolicyAttribution | None = None
    guard_attribution: GuardAttribution | None = None
    integrity_attribution: IntegrityAttribution | None = None
    cleanup_failure_stage: CleanupStage | None = None
    diagnostic = FixtureDiagnostic()
    first_failure: FixtureDiagnostic | None = None
    cleanup_failure: FixtureDiagnostic | None = None

    def interrupted(*_args: object) -> None:
        raise ManagedError(Code.TIMEOUT)

    previous = {}
    if sys.platform == "linux":
        previous = {
            sig: signal.signal(sig, interrupted)
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)
        }
        signal.alarm(360)
    try:
        diagnostic.at(FixtureStage.OPEN)
        drill.system.open()
        diagnostic.at(FixtureStage.VERIFY_RELEASE)
        drill.verified = verify(
            args.bundle,
            expected_source_sha=args.expected_source_sha,
            expected_bundle_digest=args.expected_bundle_digest,
            require_host=True,
        )
        drill.release = drill.system.root / "releases" / drill.verified.manifest["build_id"]
        diagnostic.at(FixtureStage.INSTALL_RELEASE)
        install(
            args.bundle,
            drill.release,
            expected_source_sha=args.expected_source_sha,
            expected_bundle_digest=args.expected_bundle_digest,
        )
        diagnostic.at(FixtureStage.PROTECT_RELEASE)
        drill.system.protect_release(drill.release)
        diagnostic.at(FixtureStage.PROFILE)
        account = drill.system.validate_account()
        root = drill.system.root
        database_name = "richman_recovery_" + uuid4().hex
        profile = Profile(
            run_id=drill.header["run_id"],
            candidate_sha=args.expected_source_sha,
            role="observer",
            unit_name=drill.system.prefix + "-policy-observer.service",
            root=str(root),
            release=str(drill.release),
            control=str(root / "control"),
            working_directory=str(root / "control/cwd"),
            environment_file=str(root / "control/policy-observer.env"),
            state=str(root / "state/policy-observer"),
            metrics=str(root / "metrics/policy-observer"),
            uid=account.uid,
            gid=account.gid,
            runtime_scope=str(uuid4()),
            host_reference=str(uuid4()),
            database_name=database_name,
            database_binding_sha256="0" * 64,
            bundle_sha256=drill.verified.bundle_digest,
            manifest_sha256=drill.verified.manifest_digest,
            wheel_sha256=drill.verified.manifest["wheel"]["sha256"],
            receipt_sha256=digest((drill.release / "installation-receipt.json").read_bytes()),
            interval_seconds=5,
        )
        database_url = (
            "postgresql+psycopg://richman:ci_disposable_only@127.0.0.1:5432/" + database_name
        )
        worker_template = drill.verified.files["systemd/richman-worker.service.in"].decode()
        rejection_closeout_fixture(drill, profile, database_url, worker_template, diagnostic)
        print("MANAGED_PREFLIGHT GATE=A RESULT=PASS STAGE=CLOSEOUT_AFTER_STOP")
        observer, timer = guard_terminal_fixture(drill, diagnostic)
        print("MANAGED_PREFLIGHT GATE=B RESULT=PASS STAGE=GUARD_AGGREGATION")
        diagnostic.gate = PreflightGate.C
        diagnostic.at(FixtureStage.TIMER_POLICY, FixturePredicate.TIMER_TARGET)
        require(drill.system.validate(timer)["Triggers"] == observer.name, Code.INTEGRITY)

        def duplicate_required_property(argv: list[str], **bounds: Any) -> bytes:
            if (
                argv[:3] == ["systemctl", "show", timer.name]
                and len(argv) == 4
                and "Persistent" in argv[3].removeprefix("--property=").split(",")
            ):
                return b"Persistent=no\nPersistent=no\n"
            return command(argv, **bounds)

        # Reject a duplicated required policy field through the actual SHOW parser.
        # The identity query must still reach real systemd throughout safe cleanup.
        with patch(
            "core.managed_runtime.ownership.command", side_effect=duplicate_required_property
        ):
            diagnostic.at(
                FixtureStage.POLICY_INJECTION, FixturePredicate.DUPLICATE_PROPERTY_REJECTED
            )
            try:
                drill.system.validate(timer)
            except ManagedError as exc:
                require(
                    exc.code == Code.POLICY
                    and exc.policy_attribution
                    == PolicyAttribution(
                        role=PolicyRole.TIMER,
                        stage=PolicyStage.SHOW,
                        predicate=PolicyPredicate.SHOW_DUPLICATE_PROPERTY,
                    )
                    and not timer.verified,
                    Code.INTEGRITY,
                )
            else:
                raise ManagedError(Code.INTEGRITY)
            diagnostic.at(FixtureStage.CLEANUP, FixturePredicate.CLEANUP_COMPLETE)
            drill.close()
        cleaned = drill.cleanup.complete()
        require(cleaned, Code.CLEANUP)
        passed = cleaned
        print("MANAGED_PREFLIGHT GATE=C RESULT=PASS STAGE=CLEANUP")
    except ManagedError as exc:
        first_failure = diagnostic.failure(
            exc, qualification=getattr(drill, "qualification_failure", None)
        )
        attribution = exc.policy_attribution
        guard_attribution = exc.guard_attribution
        integrity_attribution = exc.integrity_attribution
        cleanup_failure_stage = drill.cleanup_failure_stage
        if diagnostic.stage == FixtureStage.CLEANUP:
            cleanup_failure = first_failure
    except (Exception, SystemExit) as exc:
        first_failure = diagnostic.failure(
            exc, qualification=getattr(drill, "qualification_failure", None)
        )
        cleanup_failure_stage = drill.cleanup_failure_stage
        if diagnostic.stage == FixtureStage.CLEANUP:
            cleanup_failure = first_failure
    finally:
        if sys.platform == "linux":
            signal.alarm(0)
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, signal.SIG_IGN)
        if drill.system.account is not None and not cleaned:
            try:
                drill.close()
            except (Exception, SystemExit) as exc:
                cleanup_failure_stage = cleanup_failure_stage or drill.cleanup_failure_stage
                cleanup_diagnostic = FixtureDiagnostic(
                    gate=PreflightGate.C,
                    stage=FixtureStage.CLEANUP,
                    predicate=FixturePredicate.CLEANUP_COMPLETE,
                )
                cleanup_failure = cleanup_failure or cleanup_diagnostic.failure(exc)
                if first_failure is None:
                    first_failure = cleanup_failure
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    if passed:
        print("OBSERVER_POLICY_FIXTURE=PASS")
    else:
        assert first_failure is not None
        print(
            "MANAGED_PREFLIGHT GATE="
            + first_failure.gate.value
            + " RESULT=FAIL STAGE="
            + first_failure.stage.value
            + " PREDICATE="
            + first_failure.predicate.value
            + " UNIT_LABEL="
            + (first_failure.unit_label.value if first_failure.unit_label else "NONE")
            + " CODE="
            + (first_failure.failure_code.value if first_failure.failure_code else "UNKNOWN")
            + " CATEGORY="
            + first_failure.failure_category.value
        )
        print(
            "OBSERVER_POLICY_FIXTURE=FAIL"
            + " CODE="
            + (first_failure.failure_code.value if first_failure.failure_code else "UNKNOWN")
            + " CATEGORY="
            + first_failure.failure_category.value
            + " ROLE="
            + (attribution.role.value if attribution else "UNKNOWN")
            + " POLICY_STAGE="
            + (attribution.stage.value if attribution else "UNKNOWN")
            + " PREDICATE="
            + (attribution.predicate.value if attribution else "UNKNOWN")
            + " CLEANUP_STAGE="
            + (cleanup_failure_stage.value if cleanup_failure_stage else "NONE")
            + " CLEANUP_CODE="
            + (
                cleanup_failure.failure_code.value
                if cleanup_failure and cleanup_failure.failure_code
                else "UNKNOWN"
                if cleanup_failure
                else "NONE"
            )
            + " CLEANUP_CATEGORY="
            + (cleanup_failure.failure_category.value if cleanup_failure else "NONE")
        )
    if guard_attribution is not None:
        print_guard_failure(guard_attribution)
    if integrity_attribution is not None:
        print_integrity_failure(integrity_attribution)
    if first_failure is not None and first_failure.qualification is not None:
        print_qualification_failure(first_failure.qualification)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
