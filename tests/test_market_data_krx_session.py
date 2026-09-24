"""Focused tests for the bounded, explicit KRX session manifest."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine

import core.market_data.krx_session as session_module
from core.market_data import (
    NORMALIZATION_VERSION,
    SYNTHETIC_KRX_SESSION_MANIFEST,
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxNormalizationLineage,
    KrxSessionEntry,
    KrxSessionManifest,
    KrxSessionResolutionError,
    KrxSessionStatus,
    KrxTradability,
    KrxTradeActivity,
    TemporaryLocalArtifactStore,
    build_synthetic_krx_session_manifest,
    next_verified_session_after,
    session_entry_from_daily_capture,
    verified_session_for_date,
)

SEOUL = ZoneInfo("Asia/Seoul")


def _entry(
    calendar_date: date,
    *,
    status: KrxSessionStatus = KrxSessionStatus.TRADING,
    date_verified: bool = True,
    time_verified: bool = True,
    open_at: datetime | None = None,
    close_at: datetime | None = None,
    exception_kind: str | None = None,
) -> KrxSessionEntry:
    if status is KrxSessionStatus.TRADING and time_verified and open_at is None:
        open_at = datetime(
            calendar_date.year,
            calendar_date.month,
            calendar_date.day,
            9,
            0,
            tzinfo=SEOUL,
        )
        close_at = datetime(
            calendar_date.year,
            calendar_date.month,
            calendar_date.day,
            15,
            30,
            tzinfo=SEOUL,
        )
    return KrxSessionEntry(
        venue="KRX",
        market=KrxMarket.KOSPI,
        calendar_date=calendar_date,
        timezone="Asia/Seoul",
        session_status=status,
        date_verified=date_verified,
        time_verified=time_verified,
        regular_open_at=open_at,
        regular_close_at=close_at,
        evidence_references=(f"synthetic-test:{calendar_date.isoformat()}",),
        rule_version="synthetic-session-test-v1",
        exception_kind=exception_kind,
    )


def _manifest(*entries: KrxSessionEntry) -> KrxSessionManifest:
    return KrxSessionManifest(manifest_version="synthetic-test-manifest-v1", entries=entries)


def _daily_result() -> KrxDailyNormalizationResult:
    calendar_date = date(2025, 3, 6)
    return KrxDailyNormalizationResult(
        market=KrxMarket.KOSPI,
        lineage=KrxNormalizationLineage(
            capture_id=uuid4(),
            content_sha256="a" * 64,
            content_length=10,
            resource="kospi_daily_trading",
            requested_business_date=calendar_date,
            normalization_version=NORMALIZATION_VERSION,
            validation_evaluation_token=uuid4(),
            validation_rule_set_fingerprint="b" * 64,
        ),
        observations=(
            KrxDailyObservation(
                session_date=calendar_date,
                short_code="000001",
                source_name="Synthetic Security",
                provider_market_label="Provider label",
                provider_sector_label="Synthetic sector",
                close=101,
                previous_day_difference=-1,
                fluctuation_rate=Decimal("-0.98"),
                open=100,
                high=102,
                low=99,
                volume=10,
                trading_value=1010,
                market_cap=10000,
                listed_shares=100,
                trade_activity=KrxTradeActivity.TRADED,
                status_annotation=None,
                tradability=KrxTradability.UNKNOWN,
            ),
        ),
    )


def test_bounded_manifest_has_only_explicit_fixture_dates_and_stable_hash() -> None:
    first = build_synthetic_krx_session_manifest()
    second = build_synthetic_krx_session_manifest()

    assert len(first.entries) == 6
    assert {entry.calendar_date for entry in first.entries} == {
        date(2024, 11, 13),
        date(2024, 11, 14),
        date(2025, 1, 2),
    }
    assert first.canonical_bytes == second.canonical_bytes
    assert first.content_sha256 == second.content_sha256
    assert first is not second
    assert len(SYNTHETIC_KRX_SESSION_MANIFEST.entries) == 6


def test_normal_regular_session_is_seoul_aware_0900_to_1530() -> None:
    entry = verified_session_for_date(
        SYNTHETIC_KRX_SESSION_MANIFEST,
        market=KrxMarket.KOSPI,
        calendar_date=date(2024, 11, 13),
    )

    assert entry.venue == "KRX"
    assert entry.timezone == "Asia/Seoul"
    assert entry.session_status is KrxSessionStatus.TRADING
    assert entry.date_verified is True
    assert entry.time_verified is True
    assert entry.regular_open_at == datetime(2024, 11, 13, 9, 0, tzinfo=SEOUL)
    assert entry.regular_close_at == datetime(2024, 11, 13, 15, 30, tzinfo=SEOUL)
    assert entry.regular_open_at.tzinfo is SEOUL


def test_csat_and_year_opening_hours_are_explicit_exceptions() -> None:
    csat = verified_session_for_date(
        SYNTHETIC_KRX_SESSION_MANIFEST,
        market=KrxMarket.KOSDAQ,
        calendar_date=date(2024, 11, 14),
    )
    year_opening = verified_session_for_date(
        SYNTHETIC_KRX_SESSION_MANIFEST,
        market=KrxMarket.KOSPI,
        calendar_date=date(2025, 1, 2),
    )

    assert (
        csat.regular_open_at.hour,
        csat.regular_close_at.hour,
        csat.regular_close_at.minute,
    ) == (
        10,
        16,
        30,
    )
    assert csat.exception_kind == "CSAT"
    assert (year_opening.regular_open_at.hour, year_opening.regular_close_at.hour) == (10, 15)
    assert year_opening.regular_close_at.minute == 30
    assert year_opening.exception_kind == "YEAR_OPENING"


def test_unknown_weekday_or_unlisted_date_does_not_imply_a_session() -> None:
    with pytest.raises(KrxSessionResolutionError, match="UNVERIFIED_TRADING_SESSION"):
        verified_session_for_date(
            SYNTHETIC_KRX_SESSION_MANIFEST,
            market=KrxMarket.KOSPI,
            calendar_date=date(2025, 1, 3),  # Friday, absent from the bounded manifest.
        )
    with pytest.raises(KrxSessionResolutionError, match="UNVERIFIED_TRADING_SESSION"):
        verified_session_for_date(
            SYNTHETIC_KRX_SESSION_MANIFEST,
            market=KrxMarket.KOSPI,
            calendar_date=date(2024, 11, 15),
        )


def test_next_session_uses_explicit_entries_and_stops_at_unknown_gap() -> None:
    next_session = next_verified_session_after(
        SYNTHETIC_KRX_SESSION_MANIFEST,
        market=KrxMarket.KOSPI,
        after_date=date(2024, 11, 13),
    )
    assert next_session.calendar_date == date(2024, 11, 14)
    assert next_session.exception_kind == "CSAT"

    with pytest.raises(KrxSessionResolutionError, match="UNVERIFIED_TRADING_SESSION"):
        next_verified_session_after(
            SYNTHETIC_KRX_SESSION_MANIFEST,
            market=KrxMarket.KOSPI,
            after_date=date(2024, 11, 14),
        )


def test_verified_closed_date_can_be_crossed_but_missing_date_cannot() -> None:
    closed = _entry(
        date(2025, 1, 3),
        status=KrxSessionStatus.CLOSED,
        time_verified=False,
    )
    trading = _entry(date(2025, 1, 4))
    manifest = _manifest(closed, trading)
    result = next_verified_session_after(
        manifest,
        market=KrxMarket.KOSPI,
        after_date=date(2025, 1, 2),
    )
    assert result.calendar_date == date(2025, 1, 4)
    assert closed.regular_open_at is None
    assert closed.regular_close_at is None

    gap_manifest = _manifest(_entry(date(2025, 1, 4)))
    with pytest.raises(KrxSessionResolutionError, match="UNVERIFIED_TRADING_SESSION"):
        next_verified_session_after(
            gap_manifest,
            market=KrxMarket.KOSPI,
            after_date=date(2025, 1, 2),
        )


def test_trading_date_without_verified_open_time_fails_open_time_resolution() -> None:
    unknown_time = _entry(
        date(2025, 2, 4),
        time_verified=False,
    )
    manifest = _manifest(unknown_time)

    with pytest.raises(KrxSessionResolutionError, match="UNVERIFIED_SESSION_OPEN_TIME"):
        next_verified_session_after(
            manifest,
            market=KrxMarket.KOSPI,
            after_date=date(2025, 2, 3),
        )

    assert (
        next_verified_session_after(
            manifest,
            market=KrxMarket.KOSPI,
            after_date=date(2025, 2, 3),
            require_open_time=False,
        )
        == unknown_time
    )


def test_unverified_entry_cannot_resolve_and_manifest_is_frozen() -> None:
    unverified = _entry(
        date(2025, 2, 4),
        date_verified=False,
        time_verified=False,
    )
    manifest = _manifest(unverified)

    with pytest.raises(KrxSessionResolutionError, match="UNVERIFIED_TRADING_SESSION"):
        verified_session_for_date(
            manifest,
            market=KrxMarket.KOSPI,
            calendar_date=date(2025, 2, 4),
        )
    with pytest.raises(ValidationError):
        unverified.session_status = KrxSessionStatus.CLOSED


def test_caller_constructed_daily_result_cannot_verify_session_date() -> None:
    with pytest.raises(TypeError):
        session_entry_from_daily_capture(_daily_result())
    with pytest.raises(TypeError):
        session_entry_from_daily_capture(daily=_daily_result())


@pytest.mark.parametrize("date_verified", [True, False])
def test_closed_session_never_has_verified_times(date_verified: bool) -> None:
    entry = _entry(
        date(2025, 3, 6),
        status=KrxSessionStatus.CLOSED,
        date_verified=date_verified,
        time_verified=False,
    )
    assert entry.date_verified is date_verified
    assert entry.time_verified is False
    assert entry.regular_open_at is None
    assert entry.regular_close_at is None
    with pytest.raises(ValidationError):
        _entry(
            date(2025, 3, 6),
            status=KrxSessionStatus.CLOSED,
            date_verified=date_verified,
            time_verified=True,
        )


def test_available_at_is_absent_from_session_contracts() -> None:
    entry = verified_session_for_date(
        SYNTHETIC_KRX_SESSION_MANIFEST,
        market=KrxMarket.KOSPI,
        calendar_date=date(2024, 11, 13),
    )
    assert "available_at" not in KrxSessionEntry.model_fields
    assert not hasattr(entry, "available_at")


def test_session_factory_delegates_lineage_inputs_to_normalization(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    daily = _daily_result()
    normalizer = Mock(return_value=daily)
    monkeypatch.setattr(session_module, "normalize_daily_capture", normalizer)
    engine = create_engine("sqlite://")
    inputs = dict(
        engine=engine,
        store=TemporaryLocalArtifactStore(tmp_path),
        capture_id=daily.lineage.capture_id,
        resource_key=daily.lineage.resource,
        business_date=daily.lineage.requested_business_date,
        validation_evaluation_token=daily.lineage.validation_evaluation_token,
    )
    try:
        entry = session_entry_from_daily_capture(**inputs)
        normalizer.assert_called_once_with(**inputs)
        assert entry.date_verified is True
        assert entry.time_verified is False
        assert entry.regular_open_at is None
        assert entry.regular_close_at is None
        with pytest.raises(KrxSessionResolutionError, match="UNVERIFIED_SESSION_OPEN_TIME"):
            next_verified_session_after(
                _manifest(entry),
                market=KrxMarket.KOSPI,
                after_date=date(2025, 3, 5),
            )
    finally:
        engine.dispose()


def test_session_verification_rejects_master_resource_before_read(tmp_path: Path) -> None:
    engine = create_engine("sqlite://")
    try:
        with pytest.raises(ValueError, match="resource_key"):
            session_entry_from_daily_capture(
                engine=engine,
                store=TemporaryLocalArtifactStore(tmp_path),
                capture_id=uuid4(),
                resource_key="kospi_security_master",
                business_date=date(2025, 3, 6),
                validation_evaluation_token=uuid4(),
            )
    finally:
        engine.dispose()
