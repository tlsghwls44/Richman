"""Storage-independent contracts for bounded market-data lineage."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SYMBOLIC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")
_REQUEST_KEY_SEPARATOR_RE = re.compile(r"[_.\-\s]+")
_RAW_URL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")

_FORBIDDEN_REQUEST_KEYS = frozenset(
    {
        "authorization",
        "proxyauthorization",
        "apikey",
        "authkey",
        "servicekey",
        "accesskey",
        "secretkey",
        "clientsecret",
        "clientid",
        "token",
        "accesstoken",
        "refreshtoken",
        "password",
        "passwd",
        "cookie",
        "setcookie",
        "signature",
        "xamzsignature",
        "credential",
        "signedurl",
        "account",
        "accountid",
        "accountno",
        "accountnumber",
        "acct",
        "cano",
        # Explicit header-style variants without broad substring matching.
        "xapikey",
        "xauthkey",
        "xauthorization",
    }
)
_FORBIDDEN_CREDENTIAL_SUFFIXES = frozenset(
    {
        "apikey",
        "authkey",
        "servicekey",
        "accesskey",
        "secretkey",
        "clientsecret",
        "accesstoken",
        "refreshtoken",
        "password",
        "passwd",
        "accountid",
        "accountno",
        "accountnumber",
        "cano",
    }
)
_MUTABLE_DATASET_ALIASES = frozenset({"latest", "current", "head", "default"})


class ContractModel(BaseModel):
    """Strict, frozen base for P2-01 value contracts."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        strict=True,
    )


class LicenseStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    REVOKED = "REVOKED"
    UNKNOWN = "UNKNOWN"


class RightsDecisionCode(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    LICENSE_NOT_ACTIVE = "LICENSE_NOT_ACTIVE"
    NOT_YET_VALID = "NOT_YET_VALID"
    EXPIRED = "EXPIRED"
    PURPOSE_NOT_ALLOWED = "PURPOSE_NOT_ALLOWED"
    STORAGE_NOT_ALLOWED = "STORAGE_NOT_ALLOWED"


class ValidationDisposition(StrEnum):
    VALID = "VALID"
    QUARANTINED = "QUARANTINED"
    REJECTED = "REJECTED"


class ValidationSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class DatasetGrade(StrEnum):
    NOT_BACKTEST_GRADE = "NOT_BACKTEST_GRADE"
    BOUNDED_RESEARCH = "BOUNDED_RESEARCH"
    BACKTEST_GRADE = "BACKTEST_GRADE"


class PublicationState(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"


def _normalize_text(value: str, *, field_name: str) -> str:
    normalized = unicodedata.normalize("NFC", value).strip()
    if not normalized:
        raise ValueError(f"{field_name} must not be empty")
    return normalized


def _normalize_symbol(value: str, *, field_name: str) -> str:
    normalized = _normalize_text(value, field_name=field_name)
    if not _SYMBOLIC_RE.fullmatch(normalized):
        raise ValueError(f"{field_name} must be a symbolic identifier")
    return normalized


def _require_aware(value: datetime, *, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value


def _normalize_text_tuple(
    values: tuple[str, ...], *, field_name: str, allow_empty: bool
) -> tuple[str, ...]:
    normalized = tuple(sorted({_normalize_text(value, field_name=field_name) for value in values}))
    if not allow_empty and not normalized:
        raise ValueError(f"{field_name} must not be empty")
    return normalized


def _normalize_request_key(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value).casefold()
    return _REQUEST_KEY_SEPARATOR_RE.sub("", normalized)


def _is_forbidden_request_key(value: str) -> bool:
    security_key = _normalize_request_key(value)
    return security_key in _FORBIDDEN_REQUEST_KEYS or any(
        security_key != suffix and security_key.endswith(suffix)
        for suffix in _FORBIDDEN_CREDENTIAL_SUFFIXES
    )


def _validate_sha256(value: str, *, field_name: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 hex digest")
    return value


def _field_name(info: ValidationInfo) -> str:
    if info.field_name is None:
        raise ValueError("validator field context is required")
    return info.field_name


class SourceResource(ContractModel):
    source_key: str
    resource_key: str

    @field_validator("source_key", "resource_key")
    @classmethod
    def validate_symbols(cls, value: str, info: ValidationInfo) -> str:
        return _normalize_symbol(value, field_name=_field_name(info))


class SourcePolicyRef(ContractModel):
    source_key: str
    policy_version: str

    @field_validator("source_key", "policy_version")
    @classmethod
    def validate_symbols(cls, value: str, info: ValidationInfo) -> str:
        return _normalize_symbol(value, field_name=_field_name(info))


class RightsPolicy(ContractModel):
    policy: SourcePolicyRef
    license_status: LicenseStatus
    valid_from: datetime | None
    valid_until: datetime | None
    permitted_purposes: tuple[str, ...]
    permitted_storage: tuple[str, ...]
    retention_class: str
    purge_dependency: str

    @field_validator("valid_from", "valid_until")
    @classmethod
    def validate_timestamps(cls, value: datetime | None, info: ValidationInfo) -> datetime | None:
        if value is None:
            return None
        return _require_aware(value, field_name=_field_name(info))

    @field_validator("permitted_purposes", "permitted_storage")
    @classmethod
    def normalize_permissions(
        cls, values: tuple[str, ...], info: ValidationInfo
    ) -> tuple[str, ...]:
        return _normalize_text_tuple(values, field_name=_field_name(info), allow_empty=False)

    @field_validator("retention_class", "purge_dependency")
    @classmethod
    def validate_policy_tokens(cls, value: str, info: ValidationInfo) -> str:
        return _normalize_symbol(value, field_name=_field_name(info))

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if (
            self.valid_from is not None
            and self.valid_until is not None
            and self.valid_until <= self.valid_from
        ):
            raise ValueError("valid_until must be later than valid_from")
        return self


class RequestParameter(ContractModel):
    name: str
    value: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        normalized = _normalize_text(value, field_name="name")
        if _is_forbidden_request_key(normalized):
            raise ValueError("secret-bearing request parameter names are forbidden")
        return normalized

    @field_validator("value")
    @classmethod
    def validate_value(cls, value: str) -> str:
        normalized = unicodedata.normalize("NFC", value)
        folded = normalized.casefold()
        if _RAW_URL_RE.match(normalized) or normalized.startswith("//"):
            raise ValueError("raw URL values are forbidden in request identity")
        if "x-amz-signature" in folded or "x-amz-credential" in folded:
            raise ValueError("signed credential URL material is forbidden")
        return normalized


class SanitizedRequestIdentity(ContractModel):
    resource: SourceResource
    operation: str
    parameters: tuple[RequestParameter, ...]

    @field_validator("operation")
    @classmethod
    def validate_operation(cls, value: str) -> str:
        return _normalize_symbol(value, field_name="operation")

    @field_validator("parameters")
    @classmethod
    def normalize_parameters(
        cls, values: tuple[RequestParameter, ...]
    ) -> tuple[RequestParameter, ...]:
        unique: dict[tuple[str, str], RequestParameter] = {}
        for parameter in values:
            key = (parameter.name, parameter.value)
            unique[key] = parameter
        return tuple(unique[key] for key in sorted(unique))


class IngestionRunIdentity(ContractModel):
    run_id: UUID
    policy: SourcePolicyRef
    started_at: datetime
    request_set_sha256: str

    @field_validator("started_at")
    @classmethod
    def validate_started_at(cls, value: datetime) -> datetime:
        return _require_aware(value, field_name="started_at")

    @field_validator("request_set_sha256")
    @classmethod
    def validate_request_set_sha256(cls, value: str) -> str:
        return _validate_sha256(value, field_name="request_set_sha256")


class RawArtifactIdentity(ContractModel):
    content_sha256: str
    content_length: int = Field(ge=0)

    @field_validator("content_sha256")
    @classmethod
    def validate_content_sha256(cls, value: str) -> str:
        return _validate_sha256(value, field_name="content_sha256")


class ArtifactCaptureRef(ContractModel):
    capture_id: UUID
    run: IngestionRunIdentity
    resource: SourceResource
    request_sha256: str
    artifact: RawArtifactIdentity
    fetched_at: datetime
    source_revision: str | None
    artifact_format: str

    @field_validator("request_sha256")
    @classmethod
    def validate_request_sha256(cls, value: str) -> str:
        return _validate_sha256(value, field_name="request_sha256")

    @field_validator("fetched_at")
    @classmethod
    def validate_fetched_at(cls, value: datetime) -> datetime:
        return _require_aware(value, field_name="fetched_at")

    @field_validator("source_revision")
    @classmethod
    def validate_source_revision(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_text(value, field_name="source_revision")

    @field_validator("artifact_format")
    @classmethod
    def validate_artifact_format(cls, value: str) -> str:
        return _normalize_symbol(value, field_name="artifact_format")

    @model_validator(mode="after")
    def validate_lineage(self) -> Self:
        if self.resource.source_key != self.run.policy.source_key:
            raise ValueError("resource source_key must match the run policy source_key")
        return self


class ValidationFinding(ContractModel):
    finding_id: UUID
    capture_id: UUID
    artifact: RawArtifactIdentity
    rule_id: str
    rule_version: str
    severity: ValidationSeverity
    disposition: ValidationDisposition
    reason_code: str
    evaluated_at: datetime

    @field_validator("rule_id", "rule_version", "reason_code")
    @classmethod
    def validate_tokens(cls, value: str, info: ValidationInfo) -> str:
        return _normalize_symbol(value, field_name=_field_name(info))

    @field_validator("evaluated_at")
    @classmethod
    def validate_evaluated_at(cls, value: datetime) -> datetime:
        return _require_aware(value, field_name="evaluated_at")


class DatasetVersionRef(ContractModel):
    dataset_id: str
    dataset_version: str

    @field_validator("dataset_id", "dataset_version")
    @classmethod
    def validate_identifiers(cls, value: str, info: ValidationInfo) -> str:
        field_name = _field_name(info)
        normalized = _normalize_symbol(value, field_name=field_name)
        if field_name == "dataset_version" and normalized.casefold() in _MUTABLE_DATASET_ALIASES:
            raise ValueError("mutable dataset version aliases are forbidden")
        return normalized


class DatasetManifest(ContractModel):
    manifest_schema_version: Literal["p2-01-v1"]
    dataset: DatasetVersionRef
    created_at: datetime
    git_sha: str
    dependency_lock_sha256: str
    captures: tuple[ArtifactCaptureRef, ...]
    validation_finding_ids: tuple[UUID, ...]
    normalization_version: str
    validation_rule_version: str
    calendar_version: str
    pit_rule_version: str
    coverage_start: date
    coverage_end: date
    markets: tuple[str, ...]
    restrictions: tuple[str, ...]
    observation_count: int = Field(ge=0)
    excluded_observation_count: int = Field(ge=0)
    quarantine_count: int = Field(ge=0)
    known_gaps: tuple[str, ...]
    research_grade: DatasetGrade
    publication_state: PublicationState

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        return _require_aware(value, field_name="created_at")

    @field_validator("git_sha")
    @classmethod
    def validate_git_sha(cls, value: str) -> str:
        if not _GIT_SHA_RE.fullmatch(value):
            raise ValueError("git_sha must be a lowercase 40-character hex digest")
        return value

    @field_validator("dependency_lock_sha256")
    @classmethod
    def validate_dependency_lock_sha256(cls, value: str) -> str:
        return _validate_sha256(value, field_name="dependency_lock_sha256")

    @field_validator("captures")
    @classmethod
    def normalize_captures(
        cls, values: tuple[ArtifactCaptureRef, ...]
    ) -> tuple[ArtifactCaptureRef, ...]:
        if not values:
            raise ValueError("captures must not be empty")
        unique: dict[UUID, ArtifactCaptureRef] = {}
        for capture in values:
            prior = unique.get(capture.capture_id)
            if prior is not None and prior != capture:
                raise ValueError("capture_id cannot identify conflicting captures")
            unique[capture.capture_id] = capture
        return tuple(unique[key] for key in sorted(unique, key=str))

    @field_validator("validation_finding_ids")
    @classmethod
    def normalize_finding_ids(cls, values: tuple[UUID, ...]) -> tuple[UUID, ...]:
        return tuple(sorted(set(values), key=str))

    @field_validator(
        "normalization_version",
        "validation_rule_version",
        "calendar_version",
        "pit_rule_version",
    )
    @classmethod
    def validate_versions(cls, value: str, info: ValidationInfo) -> str:
        return _normalize_symbol(value, field_name=_field_name(info))

    @field_validator("markets", "restrictions", "known_gaps")
    @classmethod
    def normalize_collections(
        cls, values: tuple[str, ...], info: ValidationInfo
    ) -> tuple[str, ...]:
        field_name = _field_name(info)
        return _normalize_text_tuple(
            values,
            field_name=field_name,
            allow_empty=field_name == "known_gaps",
        )

    @field_validator("research_grade")
    @classmethod
    def reject_backtest_grade(cls, value: DatasetGrade) -> DatasetGrade:
        if value is DatasetGrade.BACKTEST_GRADE:
            raise ValueError("P2-01 cannot approve BACKTEST_GRADE")
        return value

    @model_validator(mode="after")
    def validate_coverage(self) -> Self:
        if self.coverage_start > self.coverage_end:
            raise ValueError("coverage_start must not be later than coverage_end")
        return self


class PinnedDatasetRef(ContractModel):
    dataset: DatasetVersionRef
    manifest_sha256: str

    @field_validator("manifest_sha256")
    @classmethod
    def validate_manifest_sha256(cls, value: str) -> str:
        return _validate_sha256(value, field_name="manifest_sha256")


def evaluate_rights(
    policy: RightsPolicy,
    *,
    as_of: datetime,
    purpose: str,
    storage: str,
) -> RightsDecisionCode:
    """Evaluate rights deterministically at a caller-supplied timestamp."""

    _require_aware(as_of, field_name="as_of")
    normalized_purpose = _normalize_text(purpose, field_name="purpose")
    normalized_storage = _normalize_text(storage, field_name="storage")

    if policy.license_status is not LicenseStatus.ACTIVE:
        return RightsDecisionCode.LICENSE_NOT_ACTIVE
    if policy.valid_from is not None and as_of < policy.valid_from:
        return RightsDecisionCode.NOT_YET_VALID
    if policy.valid_until is not None and as_of >= policy.valid_until:
        return RightsDecisionCode.EXPIRED
    if normalized_purpose not in policy.permitted_purposes:
        return RightsDecisionCode.PURPOSE_NOT_ALLOWED
    if normalized_storage not in policy.permitted_storage:
        return RightsDecisionCode.STORAGE_NOT_ALLOWED
    return RightsDecisionCode.ELIGIBLE
