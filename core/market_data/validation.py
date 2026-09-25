"""Bounded source-agnostic validation and logical quarantine framework.

P2-04 validates synthetic bytes through the verified P2-03 artifact store
and records immutable findings without changing raw evidence. P2-06 also
exposes a separate rights-checked read for synthetic normalization; it does
not write validation or normalized data.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Protocol
from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import (
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    TemporaryLocalArtifactStore,
)
from core.market_data.canonical import canonical_sha256
from core.market_data.contracts import (
    ArtifactCaptureRef,
    IngestionRunIdentity,
    LicenseStatus,
    RawArtifactIdentity,
    RightsDecisionCode,
    RightsPolicy,
    SourcePolicyRef,
    SourceResource,
    ValidationDisposition,
    ValidationFinding,
    ValidationSeverity,
    evaluate_rights,
)
from core.market_data.persistence import (
    artifact_captures,
    data_source_policy_versions,
    ingestion_runs,
    validation_findings,
)

SYNTHETIC_VALIDATION_PURPOSE = "synthetic_fixture_validation"
SYNTHETIC_VALIDATION_STORAGE = "temporary_local_synthetic"
SYNTHETIC_NORMALIZATION_PURPOSE = "synthetic_fixture_normalization"
SYNTHETIC_NORMALIZATION_STORAGE = "temporary_local_synthetic"

_RAW_INTEGRITY_RULE_ID = "framework.raw_integrity"
_RAW_INTEGRITY_RULE_VERSION = "p2-04-v1"
_RAW_NOT_FOUND_REASON = "RAW_ARTIFACT_NOT_FOUND"
_RAW_INTEGRITY_REASON = "RAW_ARTIFACT_INTEGRITY_MISMATCH"
_RULE_EXECUTION_FAILURE_REASON = "RULE_EXECUTION_FAILURE"
_RULE_RESULT_INVALID_REASON = "RULE_RESULT_INVALID"
_MUTABLE_RULE_VERSION_ALIASES = frozenset({"latest", "current", "head", "default"})
_RAW_INTEGRITY_REASONS = frozenset({_RAW_NOT_FOUND_REASON, _RAW_INTEGRITY_REASON})
_IDENTITY_PROBE_ARTIFACT = RawArtifactIdentity(content_sha256="0" * 64, content_length=0)
_IDENTITY_PROBE_TIME = datetime(1970, 1, 1, tzinfo=UTC)


class ValidationFrameworkError(RuntimeError):
    """Base error for bounded validation execution."""


class ValidationConfigurationError(ValidationFrameworkError):
    """Raised before raw reads when a configured rule set is invalid."""


class ValidationLineageError(ValidationFrameworkError):
    """Raised when authoritative capture, run, or policy lineage is unresolved."""


class ValidationRightsDeniedError(ValidationFrameworkError):
    """Raised before retry lookup and raw reads when current rights deny validation."""

    def __init__(self, decision: RightsDecisionCode) -> None:
        self.decision = decision
        super().__init__(f"validation denied by rights policy: {decision.value}")


class ValidationConflictError(ValidationFrameworkError):
    """Raised when a deterministic finding ID identifies different evidence."""


class PartialExistingEvaluationError(ValidationConflictError):
    """Raised when only part of an expected deterministic evaluation exists."""


@dataclass(frozen=True, slots=True)
class ValidationSubject:
    """Authoritative capture lineage and verified bytes supplied to a rule."""

    capture: ArtifactCaptureRef
    payload: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class ValidationRuleResult:
    """Bounded rule output without identity, observed values, or free-form details."""

    severity: ValidationSeverity
    disposition: ValidationDisposition
    reason_code: str


class ValidationRule(Protocol):
    """Source-agnostic pure validation rule contract."""

    @property
    def rule_id(self) -> str: ...

    @property
    def rule_version(self) -> str: ...

    def evaluate(self, subject: ValidationSubject) -> ValidationRuleResult: ...


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """Transient immutable report derived from persisted immutable findings."""

    capture_id: UUID
    artifact: RawArtifactIdentity
    evaluated_at: datetime
    findings: tuple[ValidationFinding, ...]
    aggregate_disposition: ValidationDisposition
    rule_set_fingerprint: str
    evaluation_token: UUID


@dataclass(frozen=True, slots=True)
class _PreparedRule:
    rule: ValidationRule
    rule_id: str
    rule_version: str


def _utc_now() -> datetime:
    """Return the private trusted operation clock for rights and evaluation time."""

    return datetime.now(UTC)


def validation_rule_set_fingerprint(rules: Sequence[ValidationRule]) -> str:
    """Return an order-independent fingerprint for a valid non-empty rule set."""

    prepared = _prepare_rules(rules)
    return _prepared_rule_set_fingerprint(prepared)


def validate_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    evaluation_token: UUID,
    rules: Sequence[ValidationRule],
    connection: Connection | None = None,
) -> ValidationReport:
    """Validate one authoritative capture with a bounded source-agnostic rule set."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if connection is not None and not isinstance(connection, Connection):
        raise TypeError("connection must be a SQLAlchemy Connection")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(capture_id, UUID):
        raise TypeError("capture_id must be a UUID")
    if not isinstance(evaluation_token, UUID):
        raise TypeError("evaluation_token must be a UUID")

    prepared = _prepare_rules(rules)
    rule_set_fingerprint = _prepared_rule_set_fingerprint(prepared)
    operation_at = _utc_now()
    _require_aware(operation_at, field_name="operation_at")

    transaction = engine.begin() if connection is None else nullcontext(connection)
    with transaction as active_connection:
        capture, policy = _load_capture_and_policy(active_connection, capture_id)
        if operation_at < capture.fetched_at:
            raise ValidationLineageError("operation_at must not precede capture fetched_at")

        decision = evaluate_rights(
            policy,
            as_of=operation_at,
            purpose=SYNTHETIC_VALIDATION_PURPOSE,
            storage=SYNTHETIC_VALIDATION_STORAGE,
        )
        if decision is not RightsDecisionCode.ELIGIBLE:
            raise ValidationRightsDeniedError(decision)

        configured_ids = tuple(
            (
                item,
                _finding_id(
                    evaluation_token=evaluation_token,
                    capture=capture,
                    rule_set_fingerprint=rule_set_fingerprint,
                    rule_id=item.rule_id,
                    rule_version=item.rule_version,
                ),
            )
            for item in prepared
        )
        raw_integrity_finding_id = _finding_id(
            evaluation_token=evaluation_token,
            capture=capture,
            rule_set_fingerprint=rule_set_fingerprint,
            rule_id=_RAW_INTEGRITY_RULE_ID,
            rule_version=_RAW_INTEGRITY_RULE_VERSION,
        )
        configured_finding_ids = tuple(finding_id for _, finding_id in configured_ids)
        existing = _load_findings(
            active_connection,
            (raw_integrity_finding_id, *configured_finding_ids),
        )
        existing_raw_integrity = existing.get(raw_integrity_finding_id)
        existing_configured = {
            finding_id: finding
            for finding_id, finding in existing.items()
            if finding_id in configured_finding_ids
        }
        if existing_raw_integrity is not None:
            verified_raw_integrity = _verify_existing_raw_integrity_finding(
                capture=capture,
                finding=existing_raw_integrity,
            )
            if existing_configured:
                raise ValidationConflictError(
                    "one evaluation token cannot contain raw-integrity and configured findings"
                )
            return _report(
                capture=capture,
                findings=(verified_raw_integrity,),
                rule_set_fingerprint=rule_set_fingerprint,
                evaluation_token=evaluation_token,
            )
        if existing_configured:
            if len(existing_configured) != len(configured_ids):
                raise PartialExistingEvaluationError(
                    "only part of the deterministic validation evaluation exists"
                )
            findings = _verify_existing_configured_findings(
                capture=capture,
                configured_ids=configured_ids,
                existing=existing,
            )
            return _report(
                capture=capture,
                findings=findings,
                rule_set_fingerprint=rule_set_fingerprint,
                evaluation_token=evaluation_token,
            )

        try:
            payload = store.read(capture.artifact)
        except ArtifactNotFoundError:
            return _raw_integrity_report(
                connection=active_connection,
                capture=capture,
                operation_at=operation_at,
                rule_set_fingerprint=rule_set_fingerprint,
                evaluation_token=evaluation_token,
                configured_ids=configured_ids,
                reason_code=_RAW_NOT_FOUND_REASON,
            )
        except ArtifactIntegrityError:
            return _raw_integrity_report(
                connection=active_connection,
                capture=capture,
                operation_at=operation_at,
                rule_set_fingerprint=rule_set_fingerprint,
                evaluation_token=evaluation_token,
                configured_ids=configured_ids,
                reason_code=_RAW_INTEGRITY_REASON,
            )

        subject = ValidationSubject(capture=capture, payload=payload)
        findings = tuple(
            _execute_rule(
                item,
                subject=subject,
                finding_id=finding_id,
                evaluated_at=operation_at,
            )
            for item, finding_id in configured_ids
        )
        persisted = _insert_or_verify_findings(active_connection, findings)
        return _report(
            capture=capture,
            findings=persisted,
            rule_set_fingerprint=rule_set_fingerprint,
            evaluation_token=evaluation_token,
        )


def read_krx_normalization_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    connection: Connection | None = None,
) -> ValidationSubject:
    """Reload, rights-check, and verify one authoritative KRX capture for normalization.

    This read is deliberately separate from ``validate_capture``: it uses the
    private trusted clock and fixed synthetic normalization rights, writes no
    database state, and never accepts caller-provided bytes or lineage.
    """

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if connection is not None and not isinstance(connection, Connection):
        raise TypeError("connection must be a SQLAlchemy Connection")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")
    if not isinstance(capture_id, UUID):
        raise TypeError("capture_id must be a UUID")

    operation_at = _utc_now()
    _require_aware(operation_at, field_name="operation_at")
    if connection is None:
        with engine.connect() as active_connection:
            capture, policy = _load_capture_and_policy(active_connection, capture_id)
    else:
        capture, policy = _load_capture_and_policy(connection, capture_id)
    if operation_at < capture.fetched_at:
        raise ValidationLineageError("operation_at must not precede capture fetched_at")

    decision = evaluate_rights(
        policy,
        as_of=operation_at,
        purpose=SYNTHETIC_NORMALIZATION_PURPOSE,
        storage=SYNTHETIC_NORMALIZATION_STORAGE,
    )
    if decision is not RightsDecisionCode.ELIGIBLE:
        raise ValidationRightsDeniedError(decision)

    _verify_krx_capture_request_binding(
        capture=capture,
        resource_key=resource_key,
        business_date=business_date,
    )
    return ValidationSubject(capture=capture, payload=store.read(capture.artifact))


def _require_krx_capture_request_binding(
    *,
    engine: Engine,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    connection: Connection | None = None,
) -> ArtifactCaptureRef:
    """Check request/resource authority before validation can write findings."""

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(capture_id, UUID):
        raise TypeError("capture_id must be a UUID")
    if connection is not None and not isinstance(connection, Connection):
        raise TypeError("connection must be a SQLAlchemy Connection")
    if connection is None:
        with engine.connect() as active_connection:
            capture, _policy = _load_capture_and_policy(active_connection, capture_id)
    else:
        capture, _policy = _load_capture_and_policy(connection, capture_id)
    _verify_krx_capture_request_binding(
        capture=capture,
        resource_key=resource_key,
        business_date=business_date,
    )
    return capture


def _verify_krx_capture_request_binding(
    *,
    capture: ArtifactCaptureRef,
    resource_key: str,
    business_date: date,
) -> None:
    from core.market_data.krx import KRX_SOURCE_KEY, krx_request_identity

    request = krx_request_identity(resource_key, business_date)
    if (
        capture.resource.source_key != KRX_SOURCE_KEY
        or capture.resource.resource_key != resource_key
        or canonical_sha256(request) != capture.request_sha256
    ):
        raise ValidationLineageError("authoritative KRX capture request/resource mismatch")


def _prepare_rules(rules: Sequence[ValidationRule]) -> tuple[_PreparedRule, ...]:
    if isinstance(rules, (str, bytes, bytearray)):
        raise TypeError("rules must be a sequence of ValidationRule values")
    try:
        configured = tuple(rules)
    except TypeError as exc:
        raise TypeError("rules must be a sequence of ValidationRule values") from exc
    if not configured:
        raise ValidationConfigurationError("validation rule set must not be empty")

    prepared: list[_PreparedRule] = []
    for rule in configured:
        try:
            rule_id = rule.rule_id
            rule_version = rule.rule_version
            evaluator = rule.evaluate
        except Exception:
            raise ValidationConfigurationError("validation rule contract is invalid") from None
        if not callable(evaluator):
            raise ValidationConfigurationError("validation rule evaluate must be callable")
        rule_id, rule_version = _validated_rule_identity(rule_id, rule_version)
        if rule_version.casefold() in _MUTABLE_RULE_VERSION_ALIASES:
            raise ValidationConfigurationError("mutable rule version alias is not allowed")
        prepared.append(_PreparedRule(rule=rule, rule_id=rule_id, rule_version=rule_version))

    prepared.sort(key=lambda item: (item.rule_id, item.rule_version))
    identities = [(item.rule_id, item.rule_version) for item in prepared]
    if len(set(identities)) != len(identities):
        raise ValidationConfigurationError("duplicate validation rule identity")
    return tuple(prepared)


def _validated_rule_identity(rule_id: str, rule_version: str) -> tuple[str, str]:
    try:
        probe = ValidationFinding(
            finding_id=UUID(int=0),
            capture_id=UUID(int=0),
            artifact=_IDENTITY_PROBE_ARTIFACT,
            rule_id=rule_id,
            rule_version=rule_version,
            severity=ValidationSeverity.INFO,
            disposition=ValidationDisposition.VALID,
            reason_code="RULE_IDENTITY_PROBE",
            evaluated_at=_IDENTITY_PROBE_TIME,
        )
    except (ValidationError, TypeError, ValueError):
        raise ValidationConfigurationError("validation rule identity is invalid") from None
    return probe.rule_id, probe.rule_version


def _prepared_rule_set_fingerprint(prepared: Sequence[_PreparedRule]) -> str:
    identities = tuple(
        {"rule_id": item.rule_id, "rule_version": item.rule_version} for item in prepared
    )
    return canonical_sha256(identities)


def _finding_id(
    *,
    evaluation_token: UUID,
    capture: ArtifactCaptureRef,
    rule_set_fingerprint: str,
    rule_id: str,
    rule_version: str,
) -> UUID:
    name_digest = canonical_sha256(
        {
            "capture_id": capture.capture_id,
            "content_sha256": capture.artifact.content_sha256,
            "content_length": capture.artifact.content_length,
            "rule_set_fingerprint": rule_set_fingerprint,
            "rule_id": rule_id,
            "rule_version": rule_version,
        }
    )
    return uuid5(evaluation_token, name_digest)


def _load_capture_and_policy(
    connection: Connection,
    capture_id: UUID,
) -> tuple[ArtifactCaptureRef, RightsPolicy]:
    statement = (
        select(
            artifact_captures.c.capture_id,
            artifact_captures.c.run_id,
            artifact_captures.c.source_key,
            artifact_captures.c.resource_key,
            artifact_captures.c.request_sha256,
            artifact_captures.c.content_sha256,
            artifact_captures.c.content_length,
            artifact_captures.c.fetched_at,
            artifact_captures.c.source_revision,
            artifact_captures.c.artifact_format,
            ingestion_runs.c.policy_version,
            ingestion_runs.c.started_at,
            ingestion_runs.c.request_set_sha256,
            data_source_policy_versions.c.license_status,
            data_source_policy_versions.c.valid_from,
            data_source_policy_versions.c.valid_until,
            data_source_policy_versions.c.permitted_purposes,
            data_source_policy_versions.c.permitted_storage,
            data_source_policy_versions.c.retention_class,
            data_source_policy_versions.c.purge_dependency,
        )
        .select_from(
            artifact_captures.join(
                ingestion_runs,
                (artifact_captures.c.run_id == ingestion_runs.c.run_id)
                & (artifact_captures.c.source_key == ingestion_runs.c.source_key),
            ).join(
                data_source_policy_versions,
                (ingestion_runs.c.source_key == data_source_policy_versions.c.source_key)
                & (ingestion_runs.c.policy_version == data_source_policy_versions.c.policy_version),
            )
        )
        .where(artifact_captures.c.capture_id == capture_id)
    )
    row = connection.execute(statement).mappings().one_or_none()
    if row is None:
        raise ValidationLineageError("capture, ingestion run, or source policy does not exist")

    try:
        policy_ref = SourcePolicyRef(
            source_key=row["source_key"],
            policy_version=row["policy_version"],
        )
        run = IngestionRunIdentity(
            run_id=row["run_id"],
            policy=policy_ref,
            started_at=row["started_at"],
            request_set_sha256=row["request_set_sha256"],
        )
        artifact = RawArtifactIdentity(
            content_sha256=row["content_sha256"],
            content_length=row["content_length"],
        )
        capture = ArtifactCaptureRef(
            capture_id=row["capture_id"],
            run=run,
            resource=SourceResource(
                source_key=row["source_key"],
                resource_key=row["resource_key"],
            ),
            request_sha256=row["request_sha256"],
            artifact=artifact,
            fetched_at=row["fetched_at"],
            source_revision=row["source_revision"],
            artifact_format=row["artifact_format"],
        )
        policy = RightsPolicy(
            policy=policy_ref,
            license_status=LicenseStatus(row["license_status"]),
            valid_from=row["valid_from"],
            valid_until=row["valid_until"],
            permitted_purposes=tuple(row["permitted_purposes"]),
            permitted_storage=tuple(row["permitted_storage"]),
            retention_class=row["retention_class"],
            purge_dependency=row["purge_dependency"],
        )
    except (ValidationError, TypeError, ValueError):
        raise ValidationLineageError("persisted capture lineage is invalid") from None
    return capture, policy


def _load_findings(
    connection: Connection,
    finding_ids: Sequence[UUID],
) -> dict[UUID, ValidationFinding]:
    if not finding_ids:
        return {}
    rows = (
        connection.execute(
            select(validation_findings).where(
                validation_findings.c.finding_id.in_(tuple(finding_ids))
            )
        )
        .mappings()
        .all()
    )
    loaded: dict[UUID, ValidationFinding] = {}
    for row in rows:
        try:
            finding = ValidationFinding(
                finding_id=row["finding_id"],
                capture_id=row["capture_id"],
                artifact=RawArtifactIdentity(
                    content_sha256=row["content_sha256"],
                    content_length=row["content_length"],
                ),
                rule_id=row["rule_id"],
                rule_version=row["rule_version"],
                severity=ValidationSeverity(row["severity"]),
                disposition=ValidationDisposition(row["disposition"]),
                reason_code=row["reason_code"],
                evaluated_at=row["evaluated_at"],
            )
        except (ValidationError, TypeError, ValueError):
            raise ValidationConflictError("persisted validation finding is invalid") from None
        loaded[finding.finding_id] = finding
    return loaded


def _verify_existing_configured_findings(
    *,
    capture: ArtifactCaptureRef,
    configured_ids: Sequence[tuple[_PreparedRule, UUID]],
    existing: dict[UUID, ValidationFinding],
) -> tuple[ValidationFinding, ...]:
    verified: list[ValidationFinding] = []
    for item, finding_id in configured_ids:
        finding = existing.get(finding_id)
        if finding is None:
            raise PartialExistingEvaluationError(
                "only part of the deterministic validation evaluation exists"
            )
        if (
            finding.capture_id != capture.capture_id
            or finding.artifact != capture.artifact
            or finding.rule_id != item.rule_id
            or finding.rule_version != item.rule_version
        ):
            raise ValidationConflictError(
                "deterministic finding ID identifies different immutable evidence"
            )
        verified.append(finding)

    evaluated_at = {finding.evaluated_at for finding in verified}
    if len(evaluated_at) != 1:
        raise ValidationConflictError("existing evaluation has inconsistent evaluated_at values")
    return tuple(sorted(verified, key=lambda item: (item.rule_id, item.rule_version)))


def _verify_existing_raw_integrity_finding(
    *,
    capture: ArtifactCaptureRef,
    finding: ValidationFinding,
) -> ValidationFinding:
    if (
        finding.capture_id != capture.capture_id
        or finding.artifact != capture.artifact
        or finding.rule_id != _RAW_INTEGRITY_RULE_ID
        or finding.rule_version != _RAW_INTEGRITY_RULE_VERSION
        or finding.severity is not ValidationSeverity.CRITICAL
        or finding.disposition is not ValidationDisposition.REJECTED
        or finding.reason_code not in _RAW_INTEGRITY_REASONS
    ):
        raise ValidationConflictError(
            "raw-integrity finding ID identifies different immutable evidence"
        )
    return finding


def _execute_rule(
    item: _PreparedRule,
    *,
    subject: ValidationSubject,
    finding_id: UUID,
    evaluated_at: datetime,
) -> ValidationFinding:
    try:
        result = item.rule.evaluate(subject)
    except Exception:
        result = ValidationRuleResult(
            severity=ValidationSeverity.CRITICAL,
            disposition=ValidationDisposition.REJECTED,
            reason_code=_RULE_EXECUTION_FAILURE_REASON,
        )
    if not isinstance(result, ValidationRuleResult):
        result = _invalid_rule_result()

    try:
        return _finding_from_result(
            item,
            subject=subject,
            finding_id=finding_id,
            evaluated_at=evaluated_at,
            result=result,
        )
    except (ValidationError, TypeError, ValueError):
        return _finding_from_result(
            item,
            subject=subject,
            finding_id=finding_id,
            evaluated_at=evaluated_at,
            result=_invalid_rule_result(),
        )


def _invalid_rule_result() -> ValidationRuleResult:
    return ValidationRuleResult(
        severity=ValidationSeverity.CRITICAL,
        disposition=ValidationDisposition.REJECTED,
        reason_code=_RULE_RESULT_INVALID_REASON,
    )


def _finding_from_result(
    item: _PreparedRule,
    *,
    subject: ValidationSubject,
    finding_id: UUID,
    evaluated_at: datetime,
    result: ValidationRuleResult,
) -> ValidationFinding:
    return ValidationFinding(
        finding_id=finding_id,
        capture_id=subject.capture.capture_id,
        artifact=subject.capture.artifact,
        rule_id=item.rule_id,
        rule_version=item.rule_version,
        severity=result.severity,
        disposition=result.disposition,
        reason_code=result.reason_code,
        evaluated_at=evaluated_at,
    )


def _raw_integrity_report(
    *,
    connection: Connection,
    capture: ArtifactCaptureRef,
    operation_at: datetime,
    rule_set_fingerprint: str,
    evaluation_token: UUID,
    configured_ids: Sequence[tuple[_PreparedRule, UUID]],
    reason_code: str,
) -> ValidationReport:
    finding_id = _finding_id(
        evaluation_token=evaluation_token,
        capture=capture,
        rule_set_fingerprint=rule_set_fingerprint,
        rule_id=_RAW_INTEGRITY_RULE_ID,
        rule_version=_RAW_INTEGRITY_RULE_VERSION,
    )
    configured_finding_ids = tuple(item_id for _, item_id in configured_ids)
    existing = _load_findings(connection, (finding_id, *configured_finding_ids))
    existing_raw_integrity = existing.get(finding_id)
    existing_configured = {
        item_id: finding
        for item_id, finding in existing.items()
        if item_id in configured_finding_ids
    }
    findings: tuple[ValidationFinding, ...]
    if existing_raw_integrity is not None:
        verified_raw_integrity = _verify_existing_raw_integrity_finding(
            capture=capture,
            finding=existing_raw_integrity,
        )
        if existing_configured:
            raise ValidationConflictError(
                "one evaluation token cannot contain raw-integrity and configured findings"
            )
        findings = (verified_raw_integrity,)
    elif existing_configured:
        if len(existing_configured) != len(configured_ids):
            raise PartialExistingEvaluationError(
                "only part of the deterministic validation evaluation exists"
            )
        findings = _verify_existing_configured_findings(
            capture=capture,
            configured_ids=configured_ids,
            existing=existing_configured,
        )
    else:
        finding = ValidationFinding(
            finding_id=finding_id,
            capture_id=capture.capture_id,
            artifact=capture.artifact,
            rule_id=_RAW_INTEGRITY_RULE_ID,
            rule_version=_RAW_INTEGRITY_RULE_VERSION,
            severity=ValidationSeverity.CRITICAL,
            disposition=ValidationDisposition.REJECTED,
            reason_code=reason_code,
            evaluated_at=operation_at,
        )
        findings = _insert_or_verify_findings(connection, (finding,))
    return _report(
        capture=capture,
        findings=findings,
        rule_set_fingerprint=rule_set_fingerprint,
        evaluation_token=evaluation_token,
    )


def _insert_or_verify_findings(
    connection: Connection,
    findings: Sequence[ValidationFinding],
) -> tuple[ValidationFinding, ...]:
    expected = tuple(findings)
    if not expected:
        raise ValidationFrameworkError("cannot persist an empty finding set")
    values = [
        {
            "finding_id": finding.finding_id,
            "capture_id": finding.capture_id,
            "content_sha256": finding.artifact.content_sha256,
            "content_length": finding.artifact.content_length,
            "rule_id": finding.rule_id,
            "rule_version": finding.rule_version,
            "severity": finding.severity.value,
            "disposition": finding.disposition.value,
            "reason_code": finding.reason_code,
            "evaluated_at": finding.evaluated_at,
        }
        for finding in expected
    ]
    statement = postgresql_insert(validation_findings).values(values)
    connection.execute(
        statement.on_conflict_do_nothing(index_elements=[validation_findings.c.finding_id])
    )

    loaded = _load_findings(connection, tuple(finding.finding_id for finding in expected))
    if len(loaded) != len(expected):
        raise ValidationConflictError("complete deterministic finding set was not persisted")
    for finding in expected:
        if loaded.get(finding.finding_id) != finding:
            raise ValidationConflictError(
                "deterministic finding ID identifies different immutable evidence"
            )
    return tuple(sorted(loaded.values(), key=lambda item: (item.rule_id, item.rule_version)))


def _aggregate(findings: Sequence[ValidationFinding]) -> ValidationDisposition:
    dispositions = {finding.disposition for finding in findings}
    if not dispositions:
        raise ValidationFrameworkError("aggregate disposition requires at least one finding")
    if ValidationDisposition.REJECTED in dispositions:
        return ValidationDisposition.REJECTED
    if ValidationDisposition.QUARANTINED in dispositions:
        return ValidationDisposition.QUARANTINED
    return ValidationDisposition.VALID


def _report(
    *,
    capture: ArtifactCaptureRef,
    findings: Sequence[ValidationFinding],
    rule_set_fingerprint: str,
    evaluation_token: UUID,
) -> ValidationReport:
    ordered = tuple(sorted(findings, key=lambda item: (item.rule_id, item.rule_version)))
    evaluated_at = {finding.evaluated_at for finding in ordered}
    if len(evaluated_at) != 1:
        raise ValidationConflictError("validation report has inconsistent evaluated_at values")
    return ValidationReport(
        capture_id=capture.capture_id,
        artifact=capture.artifact,
        evaluated_at=next(iter(evaluated_at)),
        findings=ordered,
        aggregate_disposition=_aggregate(ordered),
        rule_set_fingerprint=rule_set_fingerprint,
        evaluation_token=evaluation_token,
    )


def _require_aware(value: datetime, *, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


__all__ = [
    "PartialExistingEvaluationError",
    "SYNTHETIC_NORMALIZATION_PURPOSE",
    "SYNTHETIC_NORMALIZATION_STORAGE",
    "SYNTHETIC_VALIDATION_PURPOSE",
    "SYNTHETIC_VALIDATION_STORAGE",
    "ValidationConfigurationError",
    "ValidationConflictError",
    "ValidationFrameworkError",
    "ValidationLineageError",
    "ValidationReport",
    "ValidationRightsDeniedError",
    "ValidationRule",
    "ValidationRuleResult",
    "ValidationSubject",
    "read_krx_normalization_capture",
    "validate_capture",
    "validation_rule_set_fingerprint",
]
