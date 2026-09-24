"""Explicit, bounded synthetic/evidence KRX session manifest."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import field_validator, model_validator
from sqlalchemy.engine import Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import ContractModel
from core.market_data.krx_normalization import (
    KrxMarket,
    normalize_daily_capture,
)

KRX_SESSION_TIMEZONE: Literal["Asia/Seoul"] = "Asia/Seoul"
KRX_SESSION_RULE_VERSION = "p2-06-session-v1"
KRX_SESSION_MANIFEST_VERSION = "p2-06-session-fixtures-v1"
_SEOUL = ZoneInfo(KRX_SESSION_TIMEZONE)


class KrxSessionStatus(StrEnum):
    TRADING = "TRADING"
    CLOSED = "CLOSED"


class KrxSessionResolutionError(ValueError):
    """Raised when the explicit manifest cannot verify a requested session."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


class KrxSessionEntry(ContractModel):
    """One explicitly evidenced market/date session record."""

    venue: Literal["KRX"]
    market: KrxMarket
    calendar_date: date
    timezone: Literal["Asia/Seoul"]
    session_status: KrxSessionStatus
    date_verified: bool
    time_verified: bool
    regular_open_at: datetime | None
    regular_close_at: datetime | None
    evidence_references: tuple[str, ...]
    rule_version: str
    exception_kind: str | None

    @field_validator("evidence_references")
    @classmethod
    def validate_evidence_references(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if not values or any(not value or not value.strip() for value in values):
            raise ValueError("evidence_references must contain non-blank references")
        return values

    @field_validator("rule_version")
    @classmethod
    def validate_rule_version(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("rule_version must not be blank")
        return value

    @field_validator("exception_kind")
    @classmethod
    def validate_exception_kind(cls, value: str | None) -> str | None:
        if value is not None and (not value or not value.strip()):
            raise ValueError("exception_kind must be omitted or non-blank")
        return value

    @model_validator(mode="after")
    def validate_session_times(self) -> Self:
        if self.time_verified and not self.date_verified:
            raise ValueError("session time cannot be verified before its date")
        if self.session_status is KrxSessionStatus.CLOSED:
            if self.time_verified:
                raise ValueError("closed dates must not have verified session times")
            if self.regular_open_at is not None or self.regular_close_at is not None:
                raise ValueError("closed dates must not have regular open/close times")
            return self

        if self.time_verified:
            if self.regular_open_at is None or self.regular_close_at is None:
                raise ValueError("verified trading time requires both open and close")
        elif self.regular_open_at is not None or self.regular_close_at is not None:
            raise ValueError("unverified trading time must not assert open or close values")

        for field_name, value in (
            ("regular_open_at", self.regular_open_at),
            ("regular_close_at", self.regular_close_at),
        ):
            if value is None:
                continue
            if (
                value.tzinfo is None
                or value.utcoffset() is None
                or getattr(value.tzinfo, "key", None) != KRX_SESSION_TIMEZONE
                or value.date() != self.calendar_date
            ):
                raise ValueError(f"{field_name} must be a Seoul-aware timestamp on calendar_date")
        if (
            self.regular_open_at is not None
            and self.regular_close_at is not None
            and self.regular_open_at >= self.regular_close_at
        ):
            raise ValueError("regular_open_at must precede regular_close_at")
        return self


class KrxSessionManifest(ContractModel):
    """Immutable versioned set of explicit KRX session entries."""

    manifest_version: str
    entries: tuple[KrxSessionEntry, ...]

    @field_validator("manifest_version")
    @classmethod
    def validate_manifest_version(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("manifest_version must not be blank")
        return value

    @field_validator("entries")
    @classmethod
    def sort_entries(cls, values: tuple[KrxSessionEntry, ...]) -> tuple[KrxSessionEntry, ...]:
        return tuple(sorted(values, key=lambda entry: (entry.market.value, entry.calendar_date)))

    @model_validator(mode="after")
    def validate_unique_market_dates(self) -> Self:
        identities = [(entry.market, entry.calendar_date) for entry in self.entries]
        if len(set(identities)) != len(identities):
            raise ValueError("manifest entries must be unique by market and calendar_date")
        return self

    @property
    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self)

    @property
    def content_sha256(self) -> str:
        return canonical_sha256(self)


def _seoul_at(calendar_date: date, hour: int, minute: int) -> datetime:
    return datetime(
        calendar_date.year,
        calendar_date.month,
        calendar_date.day,
        hour,
        minute,
        tzinfo=_SEOUL,
    )


def _fixture_entry(
    *,
    market: KrxMarket,
    calendar_date: date,
    open_hour: int,
    open_minute: int,
    close_hour: int,
    close_minute: int,
    evidence_reference: str,
    exception_kind: str | None = None,
) -> KrxSessionEntry:
    return KrxSessionEntry(
        venue="KRX",
        market=market,
        calendar_date=calendar_date,
        timezone=KRX_SESSION_TIMEZONE,
        session_status=KrxSessionStatus.TRADING,
        date_verified=True,
        time_verified=True,
        regular_open_at=_seoul_at(calendar_date, open_hour, open_minute),
        regular_close_at=_seoul_at(calendar_date, close_hour, close_minute),
        evidence_references=(evidence_reference,),
        rule_version=KRX_SESSION_RULE_VERSION,
        exception_kind=exception_kind,
    )


def build_synthetic_krx_session_manifest() -> KrxSessionManifest:
    """Build only the three bounded synthetic/evidence fixture dates."""

    entries: list[KrxSessionEntry] = []
    for market in (KrxMarket.KOSPI, KrxMarket.KOSDAQ):
        entries.extend(
            (
                _fixture_entry(
                    market=market,
                    calendar_date=date(2024, 11, 13),
                    open_hour=9,
                    open_minute=0,
                    close_hour=15,
                    close_minute=30,
                    evidence_reference="synthetic-fixture:krx:regular-hours:v1",
                ),
                _fixture_entry(
                    market=market,
                    calendar_date=date(2024, 11, 14),
                    open_hour=10,
                    open_minute=0,
                    close_hour=16,
                    close_minute=30,
                    evidence_reference="synthetic-fixture:krx:csat-hours:2024-11-14",
                    exception_kind="CSAT",
                ),
                _fixture_entry(
                    market=market,
                    calendar_date=date(2025, 1, 2),
                    open_hour=10,
                    open_minute=0,
                    close_hour=15,
                    close_minute=30,
                    evidence_reference="synthetic-fixture:krx:year-opening:2025-01-02",
                    exception_kind="YEAR_OPENING",
                ),
            )
        )
    return KrxSessionManifest(
        manifest_version=KRX_SESSION_MANIFEST_VERSION,
        entries=tuple(entries),
    )


SYNTHETIC_KRX_SESSION_MANIFEST = build_synthetic_krx_session_manifest()


def verified_session_for_date(
    manifest: KrxSessionManifest,
    *,
    market: KrxMarket,
    calendar_date: date,
) -> KrxSessionEntry:
    """Resolve one date only when it has an explicit verified manifest entry."""

    _require_manifest_market(manifest, market)
    _require_calendar_date(calendar_date)
    for entry in manifest.entries:
        if entry.market is market and entry.calendar_date == calendar_date:
            if not entry.date_verified:
                break
            return entry
    raise KrxSessionResolutionError("UNVERIFIED_TRADING_SESSION")


def session_entry_from_daily_capture(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    capture_id: UUID,
    resource_key: str,
    business_date: date,
    validation_evaluation_token: UUID,
) -> KrxSessionEntry:
    """Verify a date through authoritative capture binding and VALID-only normalization."""

    daily = normalize_daily_capture(
        engine=engine,
        store=store,
        capture_id=capture_id,
        resource_key=resource_key,
        business_date=business_date,
        validation_evaluation_token=validation_evaluation_token,
    )
    if not daily.observations:
        raise KrxSessionResolutionError("UNVERIFIED_TRADING_SESSION")
    calendar_date = daily.lineage.requested_business_date
    if any(row.session_date != calendar_date for row in daily.observations):
        raise KrxSessionResolutionError("UNVERIFIED_TRADING_SESSION")
    return KrxSessionEntry(
        venue="KRX",
        market=daily.market,
        calendar_date=calendar_date,
        timezone=KRX_SESSION_TIMEZONE,
        session_status=KrxSessionStatus.TRADING,
        date_verified=True,
        time_verified=False,
        regular_open_at=None,
        regular_close_at=None,
        evidence_references=(
            f"capture:{daily.lineage.capture_id}",
            f"content-sha256:{daily.lineage.content_sha256}",
            f"validation-rule-set-sha256:{daily.lineage.validation_rule_set_fingerprint}",
        ),
        rule_version=KRX_SESSION_RULE_VERSION,
        exception_kind=None,
    )


def next_verified_session_after(
    manifest: KrxSessionManifest,
    *,
    market: KrxMarket,
    after_date: date,
    require_open_time: bool = True,
) -> KrxSessionEntry:
    """Walk explicit consecutive dates and fail at the first unverified gap."""

    _require_manifest_market(manifest, market)
    _require_calendar_date(after_date)
    if not isinstance(require_open_time, bool):
        raise TypeError("require_open_time must be a bool")
    market_entries = tuple(entry for entry in manifest.entries if entry.market is market)
    if not market_entries:
        raise KrxSessionResolutionError("UNVERIFIED_TRADING_SESSION")
    last_explicit_date = max(entry.calendar_date for entry in market_entries)
    current_date = after_date + timedelta(days=1)
    entries_by_date = {entry.calendar_date: entry for entry in market_entries}

    while current_date <= last_explicit_date:
        entry = entries_by_date.get(current_date)
        if entry is None or not entry.date_verified:
            raise KrxSessionResolutionError("UNVERIFIED_TRADING_SESSION")
        if entry.session_status is KrxSessionStatus.CLOSED:
            current_date += timedelta(days=1)
            continue
        if require_open_time and (not entry.time_verified or entry.regular_open_at is None):
            raise KrxSessionResolutionError("UNVERIFIED_SESSION_OPEN_TIME")
        return entry

    raise KrxSessionResolutionError("UNVERIFIED_TRADING_SESSION")


def _require_calendar_date(value: date) -> None:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise TypeError("calendar date must be a date, not a datetime or string")


def _require_manifest_market(manifest: KrxSessionManifest, market: KrxMarket) -> None:
    if not isinstance(manifest, KrxSessionManifest):
        raise TypeError("manifest must be a KrxSessionManifest")
    if not isinstance(market, KrxMarket):
        raise TypeError("market must be a KrxMarket")


__all__ = [
    "KRX_SESSION_MANIFEST_VERSION",
    "KRX_SESSION_RULE_VERSION",
    "KRX_SESSION_TIMEZONE",
    "KrxSessionEntry",
    "KrxSessionManifest",
    "KrxSessionResolutionError",
    "KrxSessionStatus",
    "SYNTHETIC_KRX_SESSION_MANIFEST",
    "build_synthetic_krx_session_manifest",
    "next_verified_session_after",
    "session_entry_from_daily_capture",
    "verified_session_for_date",
]
