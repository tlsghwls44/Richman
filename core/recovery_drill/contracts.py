"""Independent, immutable recovery-drill contracts; release schema remains V1."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BASELINE = "ef7ac3e1fb2a7c12325d819771cde0814fff4730"
MAX_ROWS = 4096
MAX_AUTHORITY = 16 * 1024 * 1024
MAX_DUMP = 32 * 1024 * 1024
MAX_SQL = 64 * 1024 * 1024
MAX_SET = 64 * 1024 * 1024
MAX_MEMBER = 1024 * 1024
MAX_EXTERNAL = 8 * 1024 * 1024
MAX_METADATA = 256 * 1024
SHA256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
GitSHA = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class Failure(StrEnum):
    PREFLIGHT = "PREFLIGHT_REJECTED"
    OWNERSHIP = "OWNERSHIP_REJECTED"
    PATH = "UNSAFE_PATH"
    LIMIT = "BOUND_EXCEEDED"
    COMMAND = "COMMAND_FAILED"
    TIMEOUT = "COMMAND_TIMEOUT"
    INTEGRITY = "INTEGRITY_MISMATCH"
    AUTHORITY = "AUTHORITY_MISMATCH"
    QUARANTINE = "QUARANTINE_REJECTED"
    COMPATIBILITY = "COMPATIBILITY_REJECTED"
    SECRET = "SECRET_CANARY_DETECTED"
    PRE_ACTIVATION = "PRE_ACTIVATION_FAILED"
    ACTIVATION = "ACTIVATION_SMOKE_FAILED"


class DrillError(ValueError):
    def __init__(self, code: Failure) -> None:
        self.code = code
        super().__init__(code.value)


def require(condition: bool, code: Failure = Failure.INTEGRITY) -> None:
    if not condition:
        raise DrillError(code)


def canonical(value: Any) -> bytes:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class FrozenV1(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    schema_version: Literal[1] = 1
    classification: Literal["SYNTHETIC_DISPOSABLE"] = "SYNTHETIC_DISPOSABLE"

    @field_validator(
        "schema_version", "restore_contract_version", mode="before", check_fields=False
    )
    @classmethod
    def exact_version(cls, value: object) -> object:
        if type(value) is not int or value != 1:
            raise ValueError("Unsupported contract version")
        return value

    @field_validator("*", mode="after")
    @classmethod
    def utc_only(cls, value: Any) -> Any:
        offset = value.utcoffset() if isinstance(value, datetime) else None
        if isinstance(value, datetime) and (offset is None or offset.total_seconds() != 0):
            raise ValueError("UTC timestamp required")
        return value

    def canonical_bytes(self) -> bytes:
        result = canonical(self)
        require(len(result) <= MAX_METADATA, Failure.LIMIT)
        return result

    @model_validator(mode="after")
    def chronological(self) -> FrozenV1:
        start, end = getattr(self, "started_at", None), getattr(self, "completed_at", None)
        if start is not None and end is not None and end < start:
            raise ValueError("Invalid observation timestamps")
        return self


class Member(FrozenV1):
    path: str = Field(min_length=1, max_length=160)
    size: int = Field(ge=0, le=MAX_DUMP)
    sha256: SHA256
    linkage_digest: SHA256 | None = None

    @field_validator("path")
    @classmethod
    def relative_path(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"[A-Za-z0-9_./-]+", value) or any(
            part in {"", ".", ".."} for part in value.split("/")
        ):
            raise ValueError("Unsafe member path")
        return value


class ReleaseIdentity(FrozenV1):
    source_git_sha: GitSHA
    build_id: str = Field(pattern=r"^richman-[0-9a-f]{64}$")
    bundle_digest: SHA256
    manifest_digest: SHA256
    wheel_digest: SHA256
    runtime_lock_digest: SHA256
    origin: Literal["SOURCE_REBUILT", "CANDIDATE"]


class ToolVersions(FrozenV1):
    server: str = Field(pattern=r"^(?:PostgreSQL )?17\.[0-9]+(?:[ .].*)?$", max_length=512)
    pg_dump: str = Field(pattern=r"^pg_dump \(PostgreSQL\) 17\.[0-9]+.*$", max_length=160)
    pg_restore: str = Field(pattern=r"^pg_restore \(PostgreSQL\) 17\.[0-9]+.*$", max_length=160)
    image_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


class TableSummary(FrozenV1):
    table: str = Field(pattern=r"^(market_data|operations|public)\.[a-z_]+$")
    row_count: int = Field(ge=0, le=MAX_ROWS)
    sha256: SHA256


class AuthoritySummary(FrozenV1):
    tables: tuple[TableSummary, ...] = Field(min_length=39, max_length=39)
    domain_digest: SHA256
    operations_digest: SHA256
    catalog_digest: SHA256
    revision: Literal["0013_phase12a_worker_operations"] = "0013_phase12a_worker_operations"

    @model_validator(mode="after")
    def complete_inventory(self) -> AuthoritySummary:
        from core.recovery_drill.inventory import TABLES

        names = tuple(item.table for item in self.tables)
        if names != TABLES or sum(t.row_count for t in self.tables) > MAX_ROWS:
            raise ValueError("Incomplete or unbounded table inventory")
        return self


class BackupManifestV1(FrozenV1):
    backup_id: UUID
    created_at: datetime
    source_release: ReleaseIdentity
    fixture_generator_sha: GitSHA
    fixture_contract: Literal["ACCEPTED_SYNTHETIC_KRX_FULL_AUTHORITY_V1"]
    source_database_fingerprint: SHA256
    tools: ToolVersions
    dump_format: Literal["CUSTOM_NONE"] = "CUSTOM_NONE"
    dump: Member
    external_members: tuple[Member, ...] = Field(max_length=32)
    external_inventory_digest: SHA256
    authority: AuthoritySummary
    restore_contract_version: Literal[1] = 1

    @model_validator(mode="after")
    def inventory(self) -> BackupManifestV1:
        names = tuple(m.path for m in self.external_members)
        if names != tuple(sorted(set(names))) or self.dump.path != "database.dump":
            raise ValueError("Invalid backup inventory")
        if any(m.size > MAX_MEMBER for m in self.external_members):
            raise ValueError("External member bound exceeded")
        if sum(m.size for m in self.external_members) > MAX_EXTERNAL:
            raise ValueError("External inventory bound exceeded")
        if digest(canonical([m.model_dump(mode="json") for m in self.external_members])) != (
            self.external_inventory_digest
        ):
            raise ValueError("External inventory digest mismatch")
        return self


class RestoreQuarantineReceiptV1(FrozenV1):
    backup_id: UUID
    restore_id: UUID
    target_database_fingerprint: SHA256
    restored_scopes: tuple[SHA256, ...] = Field(max_length=MAX_ROWS)
    original_operations_digest: SHA256
    status: Literal["QUARANTINED_REGARDLESS_OF_CLOCK"]
    isolation: Literal["CURRENT_HARNESS_OWNED"]
    previous_process_proof: Literal["NO_SENDER_PROCESS_CREATED"]

    @field_validator("restored_scopes")
    @classmethod
    def unique_scopes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if value != tuple(sorted(set(value))):
            raise ValueError("Invalid scope inventory")
        return value


class SafetyResult(FrozenV1):
    trading_enabled: Literal[False] = False
    live_trading_enabled: Literal[False] = False
    auto_resubmit_policy: Literal["FORBIDDEN"] = "FORBIDDEN"
    unknown_order_count: int = Field(ge=1, le=256)
    broker_calls: Literal[0] = 0
    real_kis_calls: Literal[0] = 0
    auto_resubmit: Literal[0] = 0
    retry_order_construction: Literal[0] = 0
    order_mutation: Literal[0] = 0
    recovery: Literal["COMPLETE_DISABLED_DEGRADED"]

    @field_validator(
        "broker_calls",
        "real_kis_calls",
        "auto_resubmit",
        "retry_order_construction",
        "order_mutation",
        mode="before",
    )
    @classmethod
    def zero_integer(cls, value: object) -> object:
        if type(value) is not int or value != 0:
            raise ValueError("Zero integer safety counter required")
        return value

    @field_validator("trading_enabled", "live_trading_enabled", mode="before")
    @classmethod
    def exact_disabled(cls, value: object) -> object:
        if value is not False:
            raise ValueError("Explicit disabled boolean required")
        return value


class RestoreReceiptV1(FrozenV1):
    restore_id: UUID
    backup_id: UUID
    manifest_digest: SHA256
    backup_set_digest: SHA256
    target_database_fingerprint: SHA256
    external_root_fingerprint: SHA256
    revision: Literal["0013_phase12a_worker_operations"] = "0013_phase12a_worker_operations"
    authority: AuthoritySummary
    external_verification: Literal["EXACT_BYTES_AND_DB_LINKAGE"]
    quarantine_digest: SHA256
    safety: SafetyResult
    release: ReleaseIdentity
    tools: ToolVersions
    started_at: datetime
    completed_at: datetime
    backup_duration_ms: int = Field(ge=0, le=600000)
    restore_duration_ms: int = Field(ge=0, le=600000)
    verification_duration_ms: int = Field(ge=0, le=600000)
    duration_classification: Literal["SYNTHETIC_CI_OBSERVATION"] = "SYNTHETIC_CI_OBSERVATION"


class RollbackDrillReceiptV1(FrozenV1):
    rollback_id: UUID
    artifact_model: Literal["SOURCE_REBUILT_ROLLBACK_DRILL"]
    n: ReleaseIdentity
    n_plus_1: ReleaseIdentity
    forward_revision: Literal["0013_phase12a_worker_operations"] = "0013_phase12a_worker_operations"
    compatibility: Literal["COMPATIBLE"]
    pre_activation_failure: Literal["PRE_ACTIVATION_FAILED"]
    post_activation_failure: Literal["ACTIVATION_SMOKE_FAILED"]
    candidate_stopped_joined: Literal[True]
    selected_source_sha: GitSHA
    authority_before_digest: SHA256
    authority_after_digest: SHA256
    original_operations_digest: SHA256
    quarantine_digest: SHA256
    safety: SafetyResult
    started_at: datetime
    completed_at: datetime
    duration_ms: int = Field(ge=0, le=600000)

    @field_validator("candidate_stopped_joined", mode="before")
    @classmethod
    def exact_stopped(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Stop/join proof required")
        return value

    @model_validator(mode="after")
    def identities(self) -> RollbackDrillReceiptV1:
        if (
            self.n.source_git_sha != BASELINE
            or self.n.origin != "SOURCE_REBUILT"
            or self.n_plus_1.origin != "CANDIDATE"
            or self.n.build_id == self.n_plus_1.build_id
            or self.selected_source_sha != self.n.source_git_sha
            or self.authority_before_digest != self.authority_after_digest
        ):
            raise ValueError("Rollback identity/authority mismatch")
        return self


def backup_set_digest(manifest: BackupManifestV1) -> tuple[str, str]:
    m = digest(manifest.canonical_bytes())
    members = [manifest.dump, *manifest.external_members]
    value = {
        "contract_version": 1,
        "manifest_digest": m,
        "members": [
            member.model_dump(mode="json") for member in sorted(members, key=lambda x: x.path)
        ],
    }
    return m, digest(canonical(value))
