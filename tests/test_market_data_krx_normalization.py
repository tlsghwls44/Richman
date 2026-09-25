"""Synthetic-only KRX normalization tests; PostgreSQL cases require a disposable DB."""

from __future__ import annotations

import inspect
import json
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import Engine, func, select
from sqlalchemy.engine import make_url

import core.market_data.krx_normalization as normalization_module
import core.market_data.validation as validation_module
from core.config import Settings
from core.database import create_database_engine
from core.market_data import (
    KRX_CAPTURE_PURPOSE,
    KRX_CAPTURE_STORAGE,
    KRX_SOURCE_KEY,
    NORMALIZATION_VERSION,
    SYNTHETIC_NORMALIZATION_PURPOSE,
    SYNTHETIC_VALIDATION_PURPOSE,
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxMasterNormalizationResult,
    KrxMasterObservation,
    KrxNormalizationError,
    KrxNormalizationLineage,
    KrxNormalizationValidationError,
    KrxPairingMismatchError,
    KrxSessionStatus,
    KrxTradability,
    KrxTradeActivity,
    TemporaryLocalArtifactStore,
    ValidationDisposition,
    ValidationRightsDeniedError,
    capture_raw_artifact,
    krx_request_identity,
    normalize_daily_capture,
    normalize_master_capture,
    pair_daily_master,
    raw_artifact_identity,
    request_set_sha256,
    session_entry_from_daily_capture,
)
from core.market_data.persistence import (
    data_source_policy_versions,
    ingestion_runs,
    validation_findings,
)

ROOT = Path(__file__).resolve().parents[1]
BUSINESS_DATE = date(2025, 3, 6)
BUSINESS_DATE_TEXT = "20250306"
RUN_STARTED_AT = datetime(2025, 3, 6, 0, 0, tzinfo=UTC)
FETCHED_AT = datetime(2025, 3, 6, 0, 1, tzinfo=UTC)
OPERATION_AT = datetime(2025, 3, 6, 0, 2, tzinfo=UTC)


class CountingStore(TemporaryLocalArtifactStore):
    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.read_count = 0

    def read(self, identity):  # type: ignore[no-untyped-def]
        self.read_count += 1
        return super().read(identity)


def _disposable_test_dsn() -> str | None:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if dsn is None:
        return None
    host = (make_url(dsn).host or "").casefold()
    if "supabase" in host:
        raise RuntimeError("P2-06 tests must not target a shared Supabase project")
    return dsn


@pytest.fixture
def database_engine(monkeypatch: pytest.MonkeyPatch) -> Engine:
    dsn = _disposable_test_dsn()
    if dsn is None:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    engine = create_database_engine(Settings())
    assert engine is not None
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def trusted_validation_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: OPERATION_AT)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: OPERATION_AT)


def _json_rows(rows: list[dict[str, str]]) -> bytes:
    return json.dumps(
        {"OutBlock_1": rows},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def _daily_row(**overrides: str) -> dict[str, str]:
    row = {
        "BAS_DD": BUSINESS_DATE_TEXT,
        "ISU_CD": "000001",
        "ISU_NM": "Synthetic Security",
        "MKT_NM": "Provider Label Kept As Supplied",
        "SECT_TP_NM": "Synthetic Sector",
        "TDD_CLSPRC": "101",
        "CMPPREVDD_PRC": "-2",
        "FLUC_RT": "-1.92",
        "TDD_OPNPRC": "100",
        "TDD_HGPRC": "103",
        "TDD_LWPRC": "98",
        "ACC_TRDVOL": "1000",
        "ACC_TRDVAL": "101000",
        "MKTCAP": "5000000",
        "LIST_SHRS": "50000",
    }
    row.update(overrides)
    return row


def _master_row(**overrides: str) -> dict[str, str]:
    row = {
        "ISU_CD": "STANDARD-CODE-000001",
        "ISU_SRT_CD": "000001",
        "ISU_NM": "Synthetic Security",
        "ISU_ABBRV": "Synthetic",
        "ISU_ENG_NM": "Synthetic Security",
        "LIST_DD": "20200102",
        "MKT_TP_NM": "Provider market description",
        "SECUGRP_NM": "Source security group",
        "SECT_TP_NM": "Source sector",
        "KIND_STKCERT_TP_NM": "Source security type",
        "PARVAL": "NOT_NUMERIC_IN_THIS_FIXTURE",
        "LIST_SHRS": "50000",
    }
    row.update(overrides)
    return row


def _direct_daily(row: dict[str, str] | None = None) -> KrxDailyObservation:
    return normalization_module._normalize_daily_row(
        _daily_row() if row is None else row,
        business_date=BUSINESS_DATE,
    )


def _direct_master(
    row: dict[str, str] | None = None,
    *,
    business_date: date = BUSINESS_DATE,
) -> KrxMasterObservation:
    return normalization_module._normalize_master_row(
        _master_row() if row is None else row,
        business_date=business_date,
    )


def _lineage(
    *,
    resource: str = "kospi_daily_trading",
    token: UUID | None = None,
    fingerprint: str = "a" * 64,
    normalization_version: str = NORMALIZATION_VERSION,
    capture_id: UUID | None = None,
) -> KrxNormalizationLineage:
    return KrxNormalizationLineage(
        capture_id=uuid4() if capture_id is None else capture_id,
        content_sha256="b" * 64,
        content_length=42,
        resource=resource,
        requested_business_date=BUSINESS_DATE,
        normalization_version=normalization_version,
        validation_evaluation_token=uuid4() if token is None else token,
        validation_rule_set_fingerprint=fingerprint,
    )


def _daily_result(
    *,
    short_codes: tuple[str, ...] = ("000001",),
    market: KrxMarket = KrxMarket.KOSPI,
    token: UUID | None = None,
    fingerprint: str = "a" * 64,
) -> KrxDailyNormalizationResult:
    resource = "kospi_daily_trading" if market is KrxMarket.KOSPI else "kosdaq_daily_trading"
    return KrxDailyNormalizationResult(
        market=market,
        lineage=_lineage(resource=resource, token=token, fingerprint=fingerprint),
        observations=tuple(
            _direct_daily(_daily_row(ISU_CD=short_code)) for short_code in short_codes
        ),
    )


def _master_result(
    *,
    short_codes: tuple[str, ...] = ("000001",),
    market: KrxMarket = KrxMarket.KOSPI,
) -> KrxMasterNormalizationResult:
    resource = "kospi_security_master" if market is KrxMarket.KOSPI else "kosdaq_security_master"
    return KrxMasterNormalizationResult(
        market=market,
        lineage=_lineage(resource=resource),
        observations=tuple(
            _direct_master(_master_row(ISU_SRT_CD=short_code)) for short_code in short_codes
        ),
    )


def _create_capture(
    engine: Engine,
    store: CountingStore,
    *,
    resource_key: str = "kospi_daily_trading",
    business_date: date = BUSINESS_DATE,
    payload: bytes,
    valid_until: datetime | None = OPERATION_AT + timedelta(days=1),
) -> UUID:
    request = krx_request_identity(resource_key, business_date)
    run_id = uuid4()
    capture_id = uuid4()
    policy_version = f"synthetic.p2-06.{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.insert(),
            {
                "source_key": KRX_SOURCE_KEY,
                "policy_version": policy_version,
                "license_status": "ACTIVE",
                "valid_from": RUN_STARTED_AT - timedelta(days=1),
                "valid_until": valid_until,
                "permitted_purposes": [
                    KRX_CAPTURE_PURPOSE,
                    SYNTHETIC_VALIDATION_PURPOSE,
                    SYNTHETIC_NORMALIZATION_PURPOSE,
                ],
                "permitted_storage": [KRX_CAPTURE_STORAGE],
                "retention_class": "synthetic.temporary",
                "purge_dependency": "synthetic.test_end",
                "created_at": RUN_STARTED_AT,
            },
        )
        connection.execute(
            ingestion_runs.insert(),
            {
                "run_id": run_id,
                "source_key": KRX_SOURCE_KEY,
                "policy_version": policy_version,
                "started_at": RUN_STARTED_AT,
                "request_set_sha256": request_set_sha256((request,)),
            },
        )
    capture_raw_artifact(
        engine=engine,
        store=store,
        run_id=run_id,
        capture_id=capture_id,
        request=request,
        request_set=(request,),
        payload=payload,
        fetched_at=FETCHED_AT,
        purpose=KRX_CAPTURE_PURPOSE,
        storage=KRX_CAPTURE_STORAGE,
        source_revision="synthetic-p2-06",
        artifact_format="json",
    )
    return capture_id


def _finding_count(engine: Engine, capture_id: UUID) -> int:
    with engine.connect() as connection:
        return connection.execute(
            select(func.count())
            .select_from(validation_findings)
            .where(validation_findings.c.capture_id == capture_id)
        ).scalar_one()


def test_public_normalizers_accept_authoritative_ids_not_caller_payloads() -> None:
    for normalizer in (
        normalize_daily_capture,
        normalize_master_capture,
        session_entry_from_daily_capture,
    ):
        parameters = set(inspect.signature(normalizer).parameters)
        expected_parameters = {
            "engine",
            "store",
            "capture_id",
            "resource_key",
            "business_date",
            "validation_evaluation_token",
        }
        if normalizer is session_entry_from_daily_capture:
            assert parameters == expected_parameters
        else:
            assert parameters == expected_parameters | {"connection"}
        assert {
            "payload",
            "raw_bytes",
            "content_sha256",
            "capture",
            "disposition",
        }.isdisjoint(parameters)


def test_daily_mapping_preserves_codes_provider_labels_signed_values_and_decimal() -> None:
    observation = _direct_daily(_daily_row(ISU_CD="000042", MKT_NM="Noncanonical provider label"))

    assert observation.short_code == "000042"
    assert observation.provider_market_label == "Noncanonical provider label"
    assert observation.previous_day_difference == -2
    assert observation.fluctuation_rate == Decimal("-1.92")
    assert isinstance(observation.fluctuation_rate, Decimal)
    assert not isinstance(observation.fluctuation_rate, float)
    assert observation.trade_activity is KrxTradeActivity.TRADED
    assert observation.status_annotation is None
    assert observation.tradability is KrxTradability.UNKNOWN
    assert observation.close == 101
    assert not {"adjusted_close", "adjustment_factor"}.intersection(
        KrxDailyObservation.model_fields
    )


@pytest.mark.parametrize(
    "field_name,value",
    [
        ("TDD_CLSPRC", "-1"),
        ("ACC_TRDVOL", "-1"),
        ("ACC_TRDVAL", "-1"),
        ("MKTCAP", "-1"),
        ("LIST_SHRS", "-1"),
    ],
)
def test_daily_unsigned_values_reject_negative_source_values(field_name: str, value: str) -> None:
    with pytest.raises(KrxNormalizationError):
        _direct_daily(_daily_row(**{field_name: value}))


def test_daily_no_trade_is_preserved_without_suspension_inference() -> None:
    observation = _direct_daily(
        _daily_row(
            TDD_OPNPRC="0",
            TDD_HGPRC="0",
            TDD_LWPRC="0",
            ACC_TRDVOL="0",
            ACC_TRDVAL="0",
        )
    )

    assert observation.trade_activity is KrxTradeActivity.NO_TRADE
    assert observation.status_annotation == "NO_TRADE_OR_SUSPENSION_CANDIDATE"
    assert observation.tradability is KrxTradability.UNKNOWN
    assert observation.open == observation.high == observation.low == 0
    assert observation.close == 101


@pytest.mark.parametrize(
    "overrides",
    [
        {"ACC_TRDVOL": "0"},
        {"ACC_TRDVAL": "0"},
        {"TDD_OPNPRC": "0"},
        {"TDD_HGPRC": "0"},
        {"TDD_LWPRC": "0"},
        {"TDD_HGPRC": "97"},
        {"TDD_LWPRC": "102"},
    ],
)
def test_daily_mixed_zero_and_invalid_traded_ohlc_fail_closed(
    overrides: dict[str, str],
) -> None:
    with pytest.raises(KrxNormalizationError):
        _direct_daily(_daily_row(**overrides))


def test_blank_source_values_and_locale_forms_are_not_coerced() -> None:
    with pytest.raises(KrxNormalizationError):
        _direct_daily(_daily_row(TDD_CLSPRC=""))
    with pytest.raises(KrxNormalizationError):
        _direct_daily(_daily_row(TDD_CLSPRC="1,000"))
    with pytest.raises(KrxNormalizationError):
        _direct_daily(_daily_row(FLUC_RT="NaN"))


def test_master_codes_labels_and_par_value_text_remain_separate_and_lossless() -> None:
    observation = _direct_master(
        _master_row(
            ISU_CD="STANDARD-CODE-000042",
            ISU_SRT_CD="000042",
            PARVAL="KRW 5,000 (source form)",
            ISU_ABBRV="  Synthetic Abbr.  ",
            ISU_ENG_NM="  Synthetic English Name  ",
        )
    )

    assert observation.source_abbreviation == "  Synthetic Abbr.  "
    assert observation.source_english_name == "  Synthetic English Name  "
    assert observation.standard_code == "STANDARD-CODE-000042"
    assert observation.short_code == "000042"
    assert observation.standard_code != observation.short_code
    assert observation.provider_market_label == "Provider market description"
    assert observation.source_security_group_label == "Source security group"
    assert observation.source_sector_label == "Source sector"
    assert observation.source_security_type_label == "Source security type"
    assert observation.par_value_source_text == "KRW 5,000 (source form)"
    assert observation.listed_shares == 50000
    assert "par_value" not in KrxMasterObservation.model_fields


def test_master_future_listing_and_negative_listed_shares_fail_closed() -> None:
    with pytest.raises(KrxNormalizationError, match="future listing date"):
        _direct_master(_master_row(LIST_DD="20260101"))
    with pytest.raises(KrxNormalizationError):
        _direct_master(_master_row(LIST_SHRS="-1"))


@pytest.mark.parametrize("kind", ["daily", "master"])
@pytest.mark.parametrize("changed_ids", ["capture", "evaluation", "both"])
def test_semantic_hash_is_provenance_id_independent(kind: str, changed_ids: str) -> None:
    first = _daily_result() if kind == "daily" else _master_result()
    lineage = first.lineage.model_dump()
    if changed_ids in {"capture", "both"}:
        lineage["capture_id"] = uuid4()
    if changed_ids in {"evaluation", "both"}:
        lineage["validation_evaluation_token"] = uuid4()
    second = type(first)(
        market=first.market,
        lineage=KrxNormalizationLineage(**lineage),
        observations=first.observations,
    )
    assert first.lineage != second.lineage
    assert first.semantic_content == second.semantic_content
    assert first.canonical_bytes == second.canonical_bytes
    assert first.content_sha256 == second.content_sha256


@pytest.mark.parametrize("kind", ["daily", "master"])
@pytest.mark.parametrize("field", ["content_sha256", "validation_rule_set_fingerprint"])
def test_semantic_hash_is_artifact_and_rule_sensitive(kind: str, field: str) -> None:
    first = _daily_result() if kind == "daily" else _master_result()
    lineage = {**first.lineage.model_dump(), field: "c" * 64}
    second = type(first)(
        market=first.market,
        lineage=KrxNormalizationLineage(**lineage),
        observations=first.observations,
    )
    assert first.content_sha256 != second.content_sha256


@pytest.mark.parametrize("field", ["ISU_ABBRV", "ISU_ENG_NM"])
@pytest.mark.parametrize("value", ["", "   "])
def test_master_names_require_nonblank_source_text(field: str, value: str) -> None:
    with pytest.raises(KrxNormalizationError):
        _direct_master(_master_row(**{field: value}))


def test_rule_fingerprint_and_normalization_version_are_semantic_hash_inputs() -> None:
    base = _daily_result(fingerprint="a" * 64)
    changed_fingerprint = _daily_result(fingerprint="c" * 64)
    changed_version = KrxDailyNormalizationResult(
        market=KrxMarket.KOSPI,
        lineage=_lineage(normalization_version="p2-06-v2"),
        observations=base.observations,
    )

    assert base.content_sha256 != changed_fingerprint.content_sha256
    assert base.content_sha256 != changed_version.content_sha256


def test_market_is_resource_derived_and_provider_label_is_not_hardcoded() -> None:
    result = _daily_result(market=KrxMarket.KOSDAQ)
    assert normalization_module._market_for_resource("kosdaq_daily_trading") is KrxMarket.KOSDAQ
    assert result.market is KrxMarket.KOSDAQ
    assert result.observations[0].provider_market_label == "Provider Label Kept As Supplied"


def test_daily_master_pair_requires_equal_market_date_and_short_code_sets() -> None:
    daily = _daily_result(short_codes=("000001", "000002"))
    master = _master_result(short_codes=("000002", "000001"))
    paired = pair_daily_master(daily, master)
    assert paired.daily is daily
    assert paired.master is master

    with pytest.raises(KrxPairingMismatchError, match="PAIRING_MISMATCH"):
        pair_daily_master(daily, _master_result(short_codes=("000001",)))
    with pytest.raises(KrxPairingMismatchError, match="PAIRING_MISMATCH"):
        pair_daily_master(daily, _master_result(market=KrxMarket.KOSDAQ))


def test_frozen_models_reject_float_rates_and_no_available_at_field() -> None:
    with pytest.raises(ValidationError):
        KrxDailyObservation(
            **{
                **_direct_daily().model_dump(),
                "fluctuation_rate": 1.5,
            }
        )
    assert "available_at" not in KrxDailyObservation.model_fields
    with pytest.raises(ValidationError):
        _direct_daily().__setattr__("close", 101)


@pytest.mark.parametrize("factory", [normalize_daily_capture, session_entry_from_daily_capture])
def test_authoritative_request_date_and_resource_binding_precede_validation_writes(
    factory,
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(
        database_engine,
        store,
        payload=_json_rows([_daily_row()]),
    )

    with pytest.raises(validation_module.ValidationLineageError, match="request/resource mismatch"):
        factory(
            engine=database_engine,
            store=store,
            capture_id=capture_id,
            resource_key="kospi_daily_trading",
            business_date=date(2025, 3, 7),
            validation_evaluation_token=uuid4(),
        )
    assert store.read_count == 0
    assert _finding_count(database_engine, capture_id) == 0

    with pytest.raises(validation_module.ValidationLineageError, match="request/resource mismatch"):
        factory(
            engine=database_engine,
            store=store,
            capture_id=capture_id,
            resource_key="kosdaq_daily_trading",
            business_date=BUSINESS_DATE,
            validation_evaluation_token=uuid4(),
        )
    assert store.read_count == 0
    assert _finding_count(database_engine, capture_id) == 0


def test_valid_capture_normalizes_authoritative_bytes_and_rechecks_rights(
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(
        database_engine,
        store,
        payload=_json_rows([_daily_row(ISU_CD="000009")]),
    )

    result = normalize_daily_capture(
        engine=database_engine,
        store=store,
        capture_id=capture_id,
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
        validation_evaluation_token=UUID(int=99),
    )

    assert result.lineage.capture_id == capture_id
    assert result.lineage.resource == "kospi_daily_trading"
    assert result.lineage.requested_business_date == BUSINESS_DATE
    assert result.lineage.normalization_version == NORMALIZATION_VERSION
    assert result.lineage.validation_evaluation_token == UUID(int=99)
    assert result.observations[0].short_code == "000009"
    assert store.read_count == 2  # P2-05 validation and separate normalization read.
    assert _finding_count(database_engine, capture_id) == 5


@pytest.mark.parametrize(
    "payload,expected_disposition",
    [
        (_json_rows([]), ValidationDisposition.QUARANTINED),
        (b"{}", ValidationDisposition.REJECTED),
    ],
)
@pytest.mark.parametrize("factory", [normalize_daily_capture, session_entry_from_daily_capture])
def test_only_valid_nonempty_capture_can_produce_normalized_output(
    factory,
    database_engine: Engine,
    tmp_path: Path,
    payload: bytes,
    expected_disposition: ValidationDisposition,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store, payload=payload)

    with pytest.raises(KrxNormalizationValidationError) as error:
        factory(
            engine=database_engine,
            store=store,
            capture_id=capture_id,
            resource_key="kospi_daily_trading",
            business_date=BUSINESS_DATE,
            validation_evaluation_token=uuid4(),
        )

    assert error.value.disposition is expected_disposition
    assert store.read_count == 1  # Validation read only; normalization read is not reached.
    assert _finding_count(database_engine, capture_id) == 5


def test_expired_rights_mean_zero_reads_normalized_output_and_validation_writes(
    database_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = CountingStore(tmp_path)
    valid_until = OPERATION_AT + timedelta(hours=1)
    capture_id = _create_capture(
        database_engine,
        store,
        payload=_json_rows([_daily_row()]),
        valid_until=valid_until,
    )
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: valid_until)

    with pytest.raises(ValidationRightsDeniedError):
        normalize_daily_capture(
            engine=database_engine,
            store=store,
            capture_id=capture_id,
            resource_key="kospi_daily_trading",
            business_date=BUSINESS_DATE,
            validation_evaluation_token=uuid4(),
        )

    assert store.read_count == 0
    assert _finding_count(database_engine, capture_id) == 0


def test_normalization_read_helper_has_fixed_rights_and_no_db_write(
    database_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = CountingStore(tmp_path)
    valid_until = OPERATION_AT + timedelta(hours=1)
    capture_id = _create_capture(
        database_engine,
        store,
        payload=_json_rows([_daily_row()]),
        valid_until=valid_until,
    )
    helper_parameters = set(
        inspect.signature(validation_module.read_krx_normalization_capture).parameters
    )
    assert helper_parameters == {
        "engine",
        "store",
        "capture_id",
        "resource_key",
        "business_date",
        "connection",
    }
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: valid_until)

    with pytest.raises(ValidationRightsDeniedError):
        validation_module.read_krx_normalization_capture(
            engine=database_engine,
            store=store,
            capture_id=capture_id,
            resource_key="kospi_daily_trading",
            business_date=BUSINESS_DATE,
        )

    assert store.read_count == 0
    assert _finding_count(database_engine, capture_id) == 0


def test_normalization_read_helper_returns_authoritative_capture_and_verified_bytes(
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    store = CountingStore(tmp_path)
    payload = _json_rows([_daily_row()])
    capture_id = _create_capture(database_engine, store, payload=payload)

    subject = validation_module.read_krx_normalization_capture(
        engine=database_engine,
        store=store,
        capture_id=capture_id,
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
    )

    assert subject.capture.capture_id == capture_id
    assert subject.capture.resource.resource_key == "kospi_daily_trading"
    assert subject.capture.artifact == raw_artifact_identity(payload)
    assert subject.payload == payload
    assert store.read_count == 1
    assert _finding_count(database_engine, capture_id) == 0


def test_master_normalizer_uses_standard_and_short_codes_separately(
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(
        database_engine,
        store,
        resource_key="kospi_security_master",
        payload=_json_rows([_master_row()]),
    )

    result = normalize_master_capture(
        engine=database_engine,
        store=store,
        capture_id=capture_id,
        resource_key="kospi_security_master",
        business_date=BUSINESS_DATE,
        validation_evaluation_token=uuid4(),
    )

    observation = result.observations[0]
    assert observation.standard_code == "STANDARD-CODE-000001"
    assert observation.short_code == "000001"
    assert observation.par_value_source_text == "NOT_NUMERIC_IN_THIS_FIXTURE"
    assert result.market is KrxMarket.KOSPI


def test_store_identity_helper_fixture_is_derived_from_payload() -> None:
    payload = _json_rows([_daily_row()])
    identity = raw_artifact_identity(payload)
    assert identity.content_length == len(payload)
    assert len(identity.content_sha256) == 64


def test_session_verification_requires_existing_authoritative_capture(
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    store = CountingStore(tmp_path)
    with pytest.raises(validation_module.ValidationLineageError):
        session_entry_from_daily_capture(
            engine=database_engine,
            store=store,
            capture_id=uuid4(),
            resource_key="kospi_daily_trading",
            business_date=BUSINESS_DATE,
            validation_evaluation_token=uuid4(),
        )
    assert store.read_count == 0


def test_authoritative_daily_capture_verifies_date_only(
    database_engine: Engine,
    tmp_path: Path,
) -> None:
    store = CountingStore(tmp_path)
    capture_id = _create_capture(database_engine, store, payload=_json_rows([_daily_row()]))
    entry = session_entry_from_daily_capture(
        engine=database_engine,
        store=store,
        capture_id=capture_id,
        resource_key="kospi_daily_trading",
        business_date=BUSINESS_DATE,
        validation_evaluation_token=uuid4(),
    )
    assert entry.calendar_date == BUSINESS_DATE
    assert entry.session_status is KrxSessionStatus.TRADING
    assert entry.date_verified is True
    assert entry.time_verified is False
    assert entry.regular_open_at is None
    assert entry.regular_close_at is None
    assert f"capture:{capture_id}" in entry.evidence_references
    assert store.read_count == 2
