"""Small shared contracts and validation helpers for Phase 11B read models."""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from math import gcd
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session
from sqlalchemy.sql import Executable

from core.market_data.canonical import canonical_json_bytes, decode_canonical_json_bytes

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DECIMAL = re.compile(r"^(0|[1-9][0-9]*)$")
_POSITIVE_DECIMAL = re.compile(r"^[1-9][0-9]*$")
_SIGNED_DECIMAL = re.compile(r"^(0|[1-9][0-9]*|-[1-9][0-9]*)$")
_MAX_HISTORY = 50
_MAX_UNIVERSE_DECISIONS = 50_000
_MAX_HISTORY_DECISIONS = 100_000
_MAX_HISTORY_RANKING_ENTRIES = 50_000
_MAX_RANKING_ENTRIES = _MAX_UNIVERSE_DECISIONS
_MAX_FACTOR_OBSERVATIONS = _MAX_UNIVERSE_DECISIONS * 3
RowData = Mapping[Any, Any]


class ResearchNotFound(LookupError):
    """Exact publication is missing, unpublished, or not displayable."""


class ResearchIntegrityError(RuntimeError):
    """Persisted publication lineage or canonical child rows do not verify."""


class ExactRationalValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    numerator: str = Field(pattern=_DECIMAL.pattern)
    denominator: str = Field(pattern=_POSITIVE_DECIMAL.pattern)


class SignedExactRationalValue(BaseModel):
    """Reduced canonical rational for persisted values whose domain permits negatives."""

    model_config = ConfigDict(frozen=True)

    numerator: str = Field(pattern=_SIGNED_DECIMAL.pattern)
    denominator: str = Field(pattern=_POSITIVE_DECIMAL.pattern)

    @model_validator(mode="after")
    def validate_reduced_form(self) -> SignedExactRationalValue:
        if gcd(abs(int(self.numerator)), int(self.denominator)) != 1:
            raise ValueError("signed rational must use reduced canonical form")
        return self


class UniverseHistoryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    universe_id: str
    universe_version: str
    as_of_date: date
    published_at: datetime
    market_scope: tuple[str, ...]
    bounded_grade: str
    included_count: str = Field(pattern=_DECIMAL.pattern)
    excluded_count: str = Field(pattern=_DECIMAL.pattern)


class UniverseHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[UniverseHistoryItem, ...]


class UniverseDetail(UniverseHistoryItem):
    source_dataset_id: str
    source_dataset_version: str
    source_manifest_sha256: str = Field(pattern=_SHA256.pattern)


class UniverseMembership(BaseModel):
    model_config = ConfigDict(frozen=True)

    market: str
    short_code: str
    standard_code: str | None
    status: Literal["INCLUDED", "EXCLUDED"]
    reason_codes: tuple[str, ...]


class UniverseMembershipPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[UniverseMembership, ...]
    next_cursor: str | None


class RankingHistoryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    ranking_id: str
    ranking_version: str
    as_of_date: date
    published_at: datetime
    universe_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    factor_snapshot_sha256: str = Field(pattern=_SHA256.pattern)
    bounded_grade: str


class RankingHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[RankingHistoryItem, ...]


class RankingDetail(RankingHistoryItem):
    ranking_definition_sha256: str = Field(pattern=_SHA256.pattern)
    factor_set_id: str
    factor_set_version: str
    dataset_id: str
    dataset_version: str
    manifest_sha256: str = Field(pattern=_SHA256.pattern)
    factor_dataset_id: str
    factor_dataset_version: str
    factor_manifest_sha256: str = Field(pattern=_SHA256.pattern)
    universe_dataset_id: str
    universe_dataset_version: str
    universe_manifest_sha256: str = Field(pattern=_SHA256.pattern)


class FactorContributionValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    factor_id: str
    factor_version: str
    factor_definition_sha256: str = Field(pattern=_SHA256.pattern)
    raw_value_integer: str = Field(pattern=_DECIMAL.pattern)
    normalized_score: ExactRationalValue
    direction: Literal["HIGHER_IS_BETTER"]
    weight_integer: str = Field(pattern=_POSITIVE_DECIMAL.pattern)
    contribution: ExactRationalValue


class RankingEntryValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    rank: str = Field(pattern=_POSITIVE_DECIMAL.pattern)
    market: str
    short_code: str
    standard_code: str | None
    composite_score: ExactRationalValue
    factor_contributions: tuple[FactorContributionValue, ...]


class RankingEntryPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[RankingEntryValue, ...]
    next_cursor: str | None


def _canonical_model[ModelT: BaseModel](payload: bytes, model_type: type[ModelT]) -> ModelT:
    try:
        decoded = decode_canonical_json_bytes(payload)
        model = model_type.model_validate(decoded, strict=False)
    except (ValidationError, TypeError, ValueError, RecursionError) as exc:
        raise ResearchIntegrityError("persisted canonical row failed contract validation") from exc
    if canonical_json_bytes(model) != payload:
        raise ResearchIntegrityError("persisted canonical row is not canonical")
    return model


def _same(actual: object, expected: object) -> bool:
    if isinstance(actual, memoryview):
        actual = actual.tobytes()
    if isinstance(expected, memoryview):
        expected = expected.tobytes()
    if isinstance(expected, tuple) and isinstance(actual, list):
        actual = tuple(actual)
    return actual == expected


def _require_sha(value: object) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ResearchIntegrityError("persisted SHA-256 value is malformed")
    return value


def _as_bytes(value: object) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, (bytearray, memoryview)):
        return bytes(value)
    raise ResearchIntegrityError("persisted canonical bytes are malformed")


def _as_strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or any(not isinstance(item, str) for item in value):
        raise ResearchIntegrityError("persisted string collection is malformed")
    return tuple(value)


def _as_count(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ResearchIntegrityError("persisted count is malformed")
    return value


def _rows(session: Session, statement: Executable) -> list[RowMapping]:
    return list(session.execute(statement).mappings().all())


def _now() -> datetime:
    return datetime.now(UTC)


def _source_dataset_key(row: RowData) -> tuple[str, str]:
    return str(row["source_dataset_id"]), str(row["source_dataset_version"])


def _normalized_text(value: str | None, *, upper: bool = False) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        raise ValueError("filter must not be blank")
    return normalized.upper() if upper else normalized


def _cursor_encode(parent_sha: str, filters: dict[str, object], last: list[str]) -> str:
    payload = json.dumps(
        {"v": 1, "parent": parent_sha, "filters": filters, "last": last},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _cursor_decode(
    cursor: str | None,
    *,
    parent_sha: str,
    filters: dict[str, object],
    last_length: int,
) -> list[str] | None:
    if cursor is None:
        return None
    if len(cursor) > 2048 or not re.fullmatch(r"[A-Za-z0-9_-]+", cursor):
        raise ValueError("cursor is malformed")
    try:
        payload = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
        decoded = json.loads(payload)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("cursor is malformed") from exc
    if not isinstance(decoded, dict) or set(decoded) != {"v", "parent", "filters", "last"}:
        raise ValueError("cursor has an invalid shape")
    canonical = json.dumps(
        decoded, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    if canonical != payload or type(decoded["v"]) is not int or decoded["v"] != 1:
        raise ValueError("cursor is not canonical")
    if decoded["parent"] != parent_sha or decoded["filters"] != filters:
        raise ValueError("cursor does not match this publication and filter set")
    last = decoded["last"]
    if (
        not isinstance(last, list)
        or len(last) != last_length
        or any(not isinstance(value, str) for value in last)
    ):
        raise ValueError("cursor has an invalid ordering key")
    return last
