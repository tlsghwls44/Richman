"""Deterministic Phase 3 Universe semantics and persistence acceptance."""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from inspect import signature
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine, event, func, insert, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from starlette.requests import Request

from core.brokers.kis_paper.adapter import (
    KISPaperAttemptAlreadyConsumedError,
    KISPaperExecutionService,
)
from core.brokers.kis_paper.contracts import (
    KISExecutionContext,
    KISPaperSubmissionAttempt,
)
from core.brokers.kis_paper.persistence import (
    kis_paper_broker_order_references,
    kis_paper_submission_attempts,
    load_submission_attempt,
    persist_submission_attempt,
)
from core.brokers.kis_paper.transport import FakeKISPaperTransport, KISOrderQueryPage
from core.config import Settings
from core.database import create_database_engine
from core.market_data import portfolio as portfolio_module
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.backtesting import (
    BacktestAuthorityError,
    BacktestConflictError,
    BacktestDefinition,
    RankingSnapshotRef,
    build_backtest,
)
from core.market_data.canonical import canonical_sha256
from core.market_data.capture import capture_raw_artifact, request_set_sha256
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.dataset_publication import (
    DatasetPublicationManifest,
    DatasetReplayRecipe,
    KrxDailyReplayInput,
    KrxMasterReplayInput,
    dataset_materialization_sha256,
)
from core.market_data.dataset_publisher import (
    DatasetPublicationRightsError,
    DatasetPublicationSpec,
    build_and_publish_dataset,
)
from core.market_data.factors import (
    FACTOR_SET_V1,
    FactorConflictError,
    FactorIntegrityError,
    FactorSetDefinition,
    build_factor_snapshot,
)
from core.market_data.krx import (
    KRX_CAPTURE_PURPOSE,
    KRX_CAPTURE_STORAGE,
    KRX_SOURCE_KEY,
    krx_request_identity,
)
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxMasterNormalizationResult,
    KrxMasterObservation,
    KrxNormalizationLineage,
    KrxTradability,
    KrxTradeActivity,
)
from core.market_data.persistence import (
    backtest_fills,
    backtest_runs,
    backtest_steps,
    data_source_policy_versions,
    factor_observations,
    factor_snapshots,
    ingestion_runs,
    portfolio_holdings,
    portfolio_rebalance_deltas,
    portfolio_snapshots,
    ranking_entries,
    ranking_factor_contributions,
    ranking_snapshots,
    research_run_input_pins,
    sector_assignments,
    sector_breadth_observations,
    sector_exposures,
    sector_regime_snapshots,
    trading_intents,
    trading_risk_decisions,
    universe_membership_decisions,
    universe_snapshots,
)
from core.market_data.portfolio import (
    ExactPortfolioRational,
    PortfolioAuthorityError,
    PortfolioConflictError,
    PortfolioDefinition,
    build_portfolio_snapshot,
)
from core.market_data.ranking import (
    RANKING_DEFINITION_V1,
    RankingConflictError,
    RankingDefinition,
    build_ranking_snapshot,
)
from core.market_data.sector_regime import (
    SECTOR_REGIME_DEFINITION_V1,
    SectorRegimeAuthorityError,
    SectorRegimeConflictError,
    build_sector_regime_snapshot,
)
from core.market_data.sector_regime import (
    _snapshot_values as _sector_regime_snapshot_values,
)
from core.market_data.universe import (
    ResearchRunConflictError,
    ResearchRunInputPin,
    UniverseConflictError,
    UniverseDecisionStatus,
    UniverseDefinition,
    UniverseEvidenceError,
    UniverseReasonCode,
    UniverseRef,
    UniverseSnapshot,
    _definition_from_bytes,
    _derive_snapshot,
    build_research_universe,
    pin_research_run,
)
from core.market_data.validation import (
    SYNTHETIC_NORMALIZATION_PURPOSE,
    SYNTHETIC_NORMALIZATION_STORAGE,
    SYNTHETIC_VALIDATION_PURPOSE,
    SYNTHETIC_VALIDATION_STORAGE,
)
from core.read_models.research_common import ResearchIntegrityError
from core.trading.contracts import (
    NormalizedExecutionObservation,
    NormalizedExternalOrderSnapshot,
    OMSEventType,
    OMSState,
    TradingBatchStatus,
    TradingCoreDefinition,
)
from core.trading.oms import OMSDuplicateConflictError, OMSStateError
from core.trading.persistence import oms_events, oms_orders, reconciliation_runs, trading_batches
from core.trading.service import (
    TradingCoreAuthorityError,
    TradingCoreNotFoundError,
    append_execution_observation,
    build_trading_batch,
    load_oms_projection,
    reconcile_persisted_orders,
)
from services.api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
AS_OF = date(2025, 3, 6)
FUTURE_DATE = date(2025, 3, 7)
P10_DATE = date(2026, 9, 25)
TRUSTED_NOW = datetime(2026, 9, 25, 0, 0, tzinfo=UTC)
RUN_STARTED_AT = datetime(2025, 3, 6, 0, 0, tzinfo=UTC)
FETCHED_AT = datetime(2025, 3, 6, 0, 1, tzinfo=UTC)


def _daily_observation(
    code: str,
    *,
    session_date: date = AS_OF,
    no_trade: bool = False,
    market_cap: int = 5_000_000,
    trading_value: int = 101_000,
    volume: int = 1_000,
) -> KrxDailyObservation:
    return KrxDailyObservation(
        session_date=session_date,
        short_code=code,
        source_name=f"Synthetic {code}",
        provider_market_label="opaque provider market text",
        provider_sector_label="opaque provider sector text",
        close=101 if not no_trade else 101,
        previous_day_difference=-2 if not no_trade else 0,
        fluctuation_rate=Decimal("0"),
        open=100 if not no_trade else 0,
        high=103 if not no_trade else 0,
        low=98 if not no_trade else 0,
        volume=volume if not no_trade else 0,
        trading_value=trading_value if not no_trade else 0,
        market_cap=market_cap,
        listed_shares=50_000,
        trade_activity=KrxTradeActivity.NO_TRADE if no_trade else KrxTradeActivity.TRADED,
        status_annotation=("NO_TRADE_OR_SUSPENSION_CANDIDATE" if no_trade else None),
        tradability=KrxTradability.UNKNOWN,
    )


def _master_observation(
    code: str,
    *,
    listing_date: date = date(2020, 1, 2),
    standard_code: str | None = None,
    security_type: str = "COMMON",
) -> KrxMasterObservation:
    return KrxMasterObservation(
        standard_code=standard_code or f"STANDARD-{code}",
        short_code=code,
        source_name=f"Synthetic {code}",
        source_abbreviation=f"S{code}",
        source_english_name=f"Synthetic {code}",
        listing_date=listing_date,
        provider_market_label="opaque provider market text",
        source_security_group_label="opaque security group",
        source_sector_label="opaque sector",
        source_security_type_label=security_type,
        par_value_source_text="opaque par value text",
        listed_shares=50_000,
    )


def _lineage(kind: str, market: KrxMarket, business_date: date) -> KrxNormalizationLineage:
    market_name = "kospi" if market is KrxMarket.KOSPI else "kosdaq"
    resource = f"{market_name}_{'daily_trading' if kind == 'daily' else 'security_master'}"
    return KrxNormalizationLineage(
        capture_id=uuid4(),
        content_sha256=sha256(f"{resource}:{business_date}".encode()).hexdigest(),
        content_length=100,
        resource=resource,
        requested_business_date=business_date,
        normalization_version="p2-06-v1",
        validation_evaluation_token=uuid4(),
        validation_rule_set_fingerprint=canonical_sha256({"resource": resource}),
    )


def _daily_result(
    *codes: str,
    market: KrxMarket = KrxMarket.KOSPI,
    business_date: date = AS_OF,
    observations: tuple[KrxDailyObservation, ...] | None = None,
) -> KrxDailyNormalizationResult:
    rows = observations or tuple(
        _daily_observation(code, session_date=business_date) for code in codes
    )
    return KrxDailyNormalizationResult(
        market=market,
        lineage=_lineage("daily", market, business_date),
        observations=rows,
    )


def _master_result(
    *codes: str,
    market: KrxMarket = KrxMarket.KOSPI,
    business_date: date = AS_OF,
    observations: tuple[KrxMasterObservation, ...] | None = None,
) -> KrxMasterNormalizationResult:
    rows = observations or tuple(_master_observation(code) for code in codes)
    return KrxMasterNormalizationResult(
        market=market,
        lineage=_lineage("master", market, business_date),
        observations=rows,
    )


def _materialization(
    *,
    daily: tuple[KrxDailyNormalizationResult, ...] = (),
    master: tuple[KrxMasterNormalizationResult, ...] = (),
) -> object:
    from core.market_data.dataset_publication import DatasetMaterialization

    return DatasetMaterialization(krx_daily=daily, krx_master=master)


def _definition(
    *,
    pin: PinnedDatasetRef | None = None,
    **overrides: object,
) -> UniverseDefinition:
    values: dict[str, object] = {
        "universe_id": "krx-bounded-research",
        "universe_version": "v1",
        "pinned_dataset": pin
        or PinnedDatasetRef(
            dataset=DatasetVersionRef(dataset_id="synthetic.krx", dataset_version="v1"),
            manifest_sha256="a" * 64,
        ),
        "as_of_date": AS_OF,
        "selected_markets": (KrxMarket.KOSPI,),
        "rule_version": "p3-bounded-v1",
    }
    values.update(overrides)
    return UniverseDefinition(**values)  # type: ignore[arg-type]


def _manifest(
    materialization: object, definition: UniverseDefinition
) -> DatasetPublicationManifest:
    return DatasetPublicationManifest.model_construct(
        dataset=definition.pinned_dataset.dataset,
        coverage_start=AS_OF,
        coverage_end=FUTURE_DATE,
        markets=(KrxMarket.KOSPI, KrxMarket.KOSDAQ),
        materialization_sha256=dataset_materialization_sha256(materialization),
    )


def _derive(
    materialization: object,
    definition: UniverseDefinition | None = None,
) -> UniverseSnapshot:
    actual_definition = definition or _definition()
    return _derive_snapshot(
        definition=actual_definition,
        manifest=_manifest(materialization, actual_definition),
        materialization=materialization,
    )


def test_definition_requires_exact_published_pin_and_rejects_mutable_aliases() -> None:
    with pytest.raises(ValueError):
        UniverseDefinition.model_validate(
            {
                "universe_id": "u",
                "universe_version": "v1",
                "as_of_date": AS_OF,
                "selected_markets": (KrxMarket.KOSPI,),
                "rule_version": "v1",
            }
        )
    for alias in ("latest", "current", "head", "default"):
        with pytest.raises(ValueError):
            PinnedDatasetRef(
                dataset=DatasetVersionRef(dataset_id="synthetic.krx", dataset_version=alias),
                manifest_sha256="a" * 64,
            )


def test_build_api_does_not_accept_caller_rows_or_current_universe() -> None:
    parameters = set(signature(build_research_universe).parameters)
    assert parameters == {"engine", "store", "definition"}


def test_persisted_definition_decodes_as_exact_canonical_contract() -> None:
    from core.market_data.canonical import canonical_json_bytes

    definition = _definition(
        allowed_security_type_labels=("COMMON", "PREFERRED"),
        min_market_cap=123,
    )
    decoded = _definition_from_bytes(canonical_json_bytes(definition))
    assert decoded == definition


def test_only_exact_as_of_daily_and_master_evidence_is_used() -> None:
    old_daily = _daily_result("A", business_date=AS_OF - timedelta(days=1))
    future_daily = _daily_result("B", business_date=FUTURE_DATE)
    exact_master = _master_result("A")
    snapshot = _derive(_materialization(daily=(old_daily, future_daily), master=(exact_master,)))
    assert [(item.short_code, item.status, item.reason_codes) for item in snapshot.decisions] == [
        (
            "A",
            UniverseDecisionStatus.EXCLUDED,
            (UniverseReasonCode.MISSING_DAILY_EVIDENCE,),
        )
    ]
    with pytest.raises(UniverseEvidenceError) as error:
        _derive(_materialization(daily=(future_daily,), master=()))
    assert set(error.value.reason_codes) == {
        UniverseReasonCode.MISSING_DAILY_EVIDENCE,
        UniverseReasonCode.MISSING_MASTER_EVIDENCE,
    }


def test_future_listing_is_excluded_with_a_machine_reason() -> None:
    from core.market_data.dataset_publication import DatasetMaterialization

    future_master_row = _master_observation("A", listing_date=FUTURE_DATE)
    future_master_result = KrxMasterNormalizationResult.model_construct(
        market=KrxMarket.KOSPI,
        lineage=_lineage("master", KrxMarket.KOSPI, AS_OF),
        observations=(future_master_row,),
    )
    materialization = DatasetMaterialization.model_construct(
        krx_daily=(_daily_result("A"),),
        krx_master=(future_master_result,),
        financial_pit=(),
        financial_reconstructions=(),
    )
    snapshot = _derive(materialization)
    assert snapshot.decisions[0].status is UniverseDecisionStatus.EXCLUDED
    assert snapshot.decisions[0].reason_codes == (UniverseReasonCode.LISTING_AFTER_AS_OF,)


def test_market_exclusion_is_explicit_and_unknown_tradability_is_not_executable() -> None:
    materialization = _materialization(
        daily=(
            _daily_result("A"),
            _daily_result("Q", market=KrxMarket.KOSDAQ),
        ),
        master=(
            _master_result("A"),
            _master_result("Q", market=KrxMarket.KOSDAQ),
        ),
    )
    snapshot = _derive(materialization)
    by_code = {item.short_code: item for item in snapshot.decisions}
    assert by_code["A"].status is UniverseDecisionStatus.INCLUDED
    assert by_code["A"].reason_codes == (UniverseReasonCode.INCLUDED_BOUNDED_RESEARCH_ELIGIBLE,)
    assert by_code["A"].evidence.tradability is KrxTradability.UNKNOWN
    assert by_code["Q"].status is UniverseDecisionStatus.EXCLUDED
    assert by_code["Q"].reason_codes == (UniverseReasonCode.MARKET_NOT_ALLOWED,)
    assert snapshot.universe_type == "BOUNDED_RESEARCH_UNIVERSE"


def test_missing_daily_or_master_pairing_is_excluded_with_explicit_reasons() -> None:
    materialization = _materialization(
        daily=(_daily_result("A", "DAILY_ONLY"),),
        master=(_master_result("A", "MASTER_ONLY"),),
    )
    snapshot = _derive(materialization)
    by_code = {item.short_code: item for item in snapshot.decisions}
    assert by_code["A"].status is UniverseDecisionStatus.INCLUDED
    assert set(by_code["DAILY_ONLY"].reason_codes) == {
        UniverseReasonCode.MISSING_MASTER_EVIDENCE,
        UniverseReasonCode.DAILY_MASTER_PAIRING_MISMATCH,
    }
    assert set(by_code["MASTER_ONLY"].reason_codes) == {
        UniverseReasonCode.MISSING_DAILY_EVIDENCE,
        UniverseReasonCode.DAILY_MASTER_PAIRING_MISMATCH,
    }
    assert by_code["DAILY_ONLY"].evidence.master_capture_id is None
    assert by_code["MASTER_ONLY"].evidence.daily_capture_id is None


def test_no_trade_label_and_bounded_thresholds_have_structured_reasons() -> None:
    daily_rows = (
        _daily_observation("NO_TRADE", no_trade=True),
        _daily_observation("SMALL", market_cap=10, trading_value=20, volume=30),
        _daily_observation("OTHER_TYPE"),
    )
    master_rows = (
        _master_observation("NO_TRADE"),
        _master_observation("SMALL"),
        _master_observation("OTHER_TYPE", security_type="PROVIDER LABEL"),
    )
    snapshot = _derive(
        _materialization(
            daily=(_daily_result(observations=daily_rows),),
            master=(_master_result(observations=master_rows),),
        ),
        _definition(
            allowed_security_type_labels=("COMMON",),
            min_market_cap=100,
            min_trading_value=200,
            min_volume=300,
        ),
    )
    by_code = {item.short_code: item for item in snapshot.decisions}
    assert UniverseReasonCode.NO_TRADE_OR_SUSPENSION_CANDIDATE in by_code["NO_TRADE"].reason_codes
    assert set(by_code["SMALL"].reason_codes) == {
        UniverseReasonCode.BELOW_MIN_MARKET_CAP,
        UniverseReasonCode.BELOW_MIN_TRADING_VALUE,
        UniverseReasonCode.BELOW_MIN_VOLUME,
    }
    assert by_code["OTHER_TYPE"].reason_codes == (UniverseReasonCode.SECURITY_TYPE_NOT_ALLOWED,)
    assert by_code["OTHER_TYPE"].evidence.source_security_type_label == "PROVIDER LABEL"


def test_input_order_does_not_change_decisions_or_identity() -> None:
    daily_rows = (_daily_observation("A"), _daily_observation("B", no_trade=True))
    master_rows = (_master_observation("A"), _master_observation("B"))
    first = _materialization(
        daily=(_daily_result(observations=daily_rows),),
        master=(_master_result(observations=master_rows),),
    )
    reversed_order = _materialization(
        daily=(_daily_result(observations=tuple(reversed(daily_rows))),),
        master=(_master_result(observations=tuple(reversed(master_rows))),),
    )
    # Hold the authoritative source IDs constant when testing presentation order only.
    first_daily = first.krx_daily[0]  # type: ignore[attr-defined]
    first_master = first.krx_master[0]  # type: ignore[attr-defined]
    reversed_daily = reversed_order.krx_daily[0].model_copy(  # type: ignore[attr-defined]
        update={"lineage": first_daily.lineage}
    )
    reversed_master = reversed_order.krx_master[0].model_copy(  # type: ignore[attr-defined]
        update={"lineage": first_master.lineage}
    )
    reversed_order = _materialization(daily=(reversed_daily,), master=(reversed_master,))
    a = _derive(first)
    b = _derive(reversed_order)
    assert dataset_materialization_sha256(first) == dataset_materialization_sha256(reversed_order)
    assert [item.decision_sha256 for item in a.decisions] == [
        item.decision_sha256 for item in b.decisions
    ]
    assert a.universe_sha256 == b.universe_sha256


def test_future_snapshots_do_not_change_past_membership_and_pin_or_rules_change_identity() -> None:
    past = _materialization(
        daily=(_daily_result("A"),),
        master=(_master_result("A"),),
    )
    future = _materialization(
        daily=(_daily_result("A"), _daily_result("A", business_date=FUTURE_DATE)),
        master=(_master_result("A"), _master_result("A", business_date=FUTURE_DATE)),
    )
    base = _derive(past)
    extended = _derive(future)
    base_membership = [
        (item.market, item.short_code, item.status, item.reason_codes) for item in base.decisions
    ]
    extended_membership = [
        (item.market, item.short_code, item.status, item.reason_codes)
        for item in extended.decisions
    ]
    assert base_membership == extended_membership
    assert base.universe_sha256 != extended.universe_sha256

    threshold_variant = _derive(past, _definition(min_market_cap=1))
    rule_variant = _derive(past, _definition(rule_version="p3-bounded-v2"))
    different_pin = PinnedDatasetRef(
        dataset=DatasetVersionRef(dataset_id="synthetic.krx", dataset_version="v2"),
        manifest_sha256="b" * 64,
    )
    pin_variant = _derive(past, _definition(pin=different_pin))
    assert threshold_variant.universe_sha256 != base.universe_sha256
    assert rule_variant.universe_sha256 != base.universe_sha256
    assert pin_variant.universe_sha256 != base.universe_sha256


def test_duplicate_decision_identity_is_rejected() -> None:
    decision = _derive(
        _materialization(daily=(_daily_result("A"),), master=(_master_result("A"),))
    ).decisions[0]
    with pytest.raises(ValueError, match="duplicate security decision"):
        UniverseSnapshot(
            definition=_definition(),
            source_materialization_sha256="c" * 64,
            decisions=(decision, decision),
        )


def _disposable_engine(monkeypatch: pytest.MonkeyPatch) -> Engine:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    if "supabase" in (make_url(dsn).host or "").casefold():
        pytest.fail("Universe integration tests must not target shared Supabase")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    engine = create_database_engine(Settings())
    assert engine is not None
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    return engine


def _payload(rows: list[dict[str, str]]) -> bytes:
    return json.dumps({"OutBlock_1": rows}, separators=(",", ":")).encode()


def _persisted_dataset(
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    *,
    business_dates: tuple[date, ...] = (AS_OF,),
    include_portfolio_rebalance_members: bool = False,
    include_research_ranking_tie_members: bool = False,
) -> tuple[PinnedDatasetRef, str]:
    if not business_dates or len(set(business_dates)) != len(business_dates):
        raise ValueError("fixture dates must be non-empty and unique")
    daily_requests = tuple(
        krx_request_identity("kospi_daily_trading", business_date)
        for business_date in business_dates
    )
    master_requests = tuple(
        krx_request_identity("kospi_security_master", business_date)
        for business_date in business_dates
    )
    request_set = (*daily_requests, *master_requests)
    run_id = uuid4()
    daily_capture_ids = tuple(uuid4() for _ in business_dates)
    master_capture_ids = tuple(uuid4() for _ in business_dates)
    policy_version = f"synthetic.p3.{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(
            data_source_policy_versions.insert().values(
                source_key=KRX_SOURCE_KEY,
                policy_version=policy_version,
                license_status="ACTIVE",
                valid_from=RUN_STARTED_AT - timedelta(days=1),
                valid_until=TRUSTED_NOW + timedelta(days=365),
                permitted_purposes=[
                    KRX_CAPTURE_PURPOSE,
                    SYNTHETIC_VALIDATION_PURPOSE,
                    SYNTHETIC_NORMALIZATION_PURPOSE,
                ],
                permitted_storage=[
                    KRX_CAPTURE_STORAGE,
                    SYNTHETIC_VALIDATION_STORAGE,
                    SYNTHETIC_NORMALIZATION_STORAGE,
                ],
                retention_class="synthetic.temporary",
                purge_dependency="synthetic.test_end",
                created_at=RUN_STARTED_AT,
            )
        )
        connection.execute(
            ingestion_runs.insert().values(
                run_id=run_id,
                source_key=KRX_SOURCE_KEY,
                policy_version=policy_version,
                started_at=RUN_STARTED_AT,
                request_set_sha256=request_set_sha256(request_set),
            )
        )
    captures: list[tuple[UUID, object, list[dict[str, str]]]] = []
    for index, (business_date, daily_request, master_request) in enumerate(
        zip(business_dates, daily_requests, master_requests, strict=True)
    ):
        opening = 100 + 10 * index
        closing = opening + 10
        daily_row = {
            "BAS_DD": business_date.strftime("%Y%m%d"),
            "ISU_CD": "000001",
            "ISU_NM": "Synthetic Security",
            "MKT_NM": "Provider Label",
            "SECT_TP_NM": "Provider Sector",
            "TDD_CLSPRC": str(closing),
            "CMPPREVDD_PRC": "-2",
            "FLUC_RT": "-1.92",
            "TDD_OPNPRC": str(opening),
            "TDD_HGPRC": str(closing + 2),
            "TDD_LWPRC": str(opening - 2),
            "ACC_TRDVOL": "1000",
            "ACC_TRDVAL": "101000",
            "MKTCAP": "5000000",
            "LIST_SHRS": "50000",
        }
        master_row = {
            "ISU_CD": "STANDARD-000001",
            "ISU_SRT_CD": "000001",
            "ISU_NM": "Synthetic Security",
            "ISU_ABBRV": "Synthetic",
            "ISU_ENG_NM": "Synthetic Security",
            "LIST_DD": "20200102",
            "MKT_TP_NM": "Provider market label",
            "SECUGRP_NM": "Provider security group",
            "SECT_TP_NM": "Provider sector",
            "KIND_STKCERT_TP_NM": "COMMON",
            "PARVAL": "opaque source text",
            "LIST_SHRS": "50000",
        }
        daily_rows = [daily_row]
        master_rows = [master_row]
        if include_portfolio_rebalance_members:
            if len(business_dates) != 2:
                raise ValueError("Portfolio rebalance fixture requires exactly two dates")
            metric_values = (
                {
                    "000001": (3_000_000, 300_000, 3_000),
                    "000002": (2_000_000, 200_000, 2_000),
                    "000003": (1_000_000, 100_000, 1_000),
                }
                if index == 0
                else {
                    "000001": (1_000_000, 100_000, 1_000),
                    "000002": (3_000_000, 300_000, 3_000),
                    "000003": (2_000_000, 200_000, 2_000),
                }
            )
            closing = 100 if index == 0 else 105
            daily_rows = [
                {
                    **daily_row,
                    "ISU_CD": code,
                    "ISU_NM": f"Synthetic {code}",
                    "TDD_CLSPRC": str(closing),
                    "TDD_OPNPRC": str(closing - 1),
                    "TDD_HGPRC": str(closing + 2),
                    "TDD_LWPRC": str(closing - 2),
                    "ACC_TRDVOL": str(metrics[2]),
                    "ACC_TRDVAL": str(metrics[1]),
                    "MKTCAP": str(metrics[0]),
                }
                for code, metrics in metric_values.items()
            ]
            master_rows = [
                {
                    **master_row,
                    "ISU_CD": f"STANDARD-{code}",
                    "ISU_SRT_CD": code,
                    "ISU_NM": f"Synthetic {code}",
                    "ISU_ABBRV": f"S{code}",
                    "ISU_ENG_NM": f"Synthetic {code}",
                }
                for code in metric_values
            ]
        elif include_research_ranking_tie_members:
            metric_values = {
                "000001": (9_007_199_254_740_993, 9_007_199_254_740_995, 9_007_199_254_740_997),
                "000002": (9_007_199_254_740_993, 9_007_199_254_740_995, 9_007_199_254_740_997),
                "000003": (1_000_000, 1_000_001, 1_000_002),
            }
            # Two decliners and one advancer exercise exact signed breadth of -1/3.
            daily_rows = [
                {
                    **daily_row,
                    "ISU_CD": code,
                    "ISU_NM": f"Synthetic {code}",
                    "CMPPREVDD_PRC": {"000001": "-2", "000002": "-2", "000003": "1"}[code],
                    "ACC_TRDVOL": str(metrics[2]),
                    "ACC_TRDVAL": str(metrics[1]),
                    "MKTCAP": str(metrics[0]),
                }
                for code, metrics in metric_values.items()
            ]
            master_rows = [
                {
                    **master_row,
                    "ISU_CD": f"STANDARD-{code}",
                    "ISU_SRT_CD": code,
                    "ISU_NM": f"Synthetic {code}",
                    "ISU_ABBRV": f"S{code}",
                    "ISU_ENG_NM": f"Synthetic {code}",
                }
                for code in metric_values
            ]
        captures.extend(
            (
                (daily_capture_ids[index], daily_request, daily_rows),
                (master_capture_ids[index], master_request, master_rows),
            )
        )
    for capture_id, request, rows in captures:
        capture_raw_artifact(
            engine=engine,
            store=store,
            run_id=run_id,
            capture_id=capture_id,
            request=request,
            request_set=request_set,
            payload=_payload(rows),
            fetched_at=FETCHED_AT,
            purpose=KRX_CAPTURE_PURPOSE,
            storage=KRX_CAPTURE_STORAGE,
            source_revision=None,
            artifact_format="json",
        )

    recipe = DatasetReplayRecipe(
        krx_daily_inputs=tuple(
            KrxDailyReplayInput(
                capture_id=capture_id,
                resource_key="kospi_daily_trading",
                business_date=business_date,
                validation_evaluation_token=uuid4(),
            )
            for capture_id, business_date in zip(daily_capture_ids, business_dates, strict=True)
        ),
        krx_master_inputs=tuple(
            KrxMasterReplayInput(
                capture_id=capture_id,
                resource_key="kospi_security_master",
                business_date=business_date,
                validation_evaluation_token=uuid4(),
            )
            for capture_id, business_date in zip(master_capture_ids, business_dates, strict=True)
        ),
    )
    spec = DatasetPublicationSpec(
        dataset=DatasetVersionRef(dataset_id=f"synthetic.p3.{uuid4().hex}", dataset_version="v1"),
        git_sha="1" * 40,
        dependency_lock_sha256="2" * 64,
        replay_recipe=recipe,
        coverage_start=min(business_dates),
        coverage_end=max(business_dates),
    )
    publication = build_and_publish_dataset(engine=engine, store=store, spec=spec)
    return (
        PinnedDatasetRef(
            dataset=publication.manifest.dataset,
            manifest_sha256=publication.manifest_sha256,
        ),
        policy_version,
    )


@pytest.mark.integration
def test_exact_replay_universe_publication_run_pinning_rights_and_immutability(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _disposable_engine(monkeypatch)
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "artifacts")
    try:
        pin, policy_version = _persisted_dataset(engine, store)
        definition = _definition(pin=pin, allowed_security_type_labels=("COMMON",))
        publication = build_research_universe(
            engine=engine,
            store=store,
            definition=definition,
        )
        assert publication.reused is False
        assert publication.snapshot.included_count == 1
        assert publication.snapshot.decisions[0].evidence.daily_capture_id is not None
        retried = build_research_universe(engine=engine, store=store, definition=definition)
        assert retried.reused is True
        assert retried.snapshot.universe_sha256 == publication.snapshot.universe_sha256

        conflict = definition.model_copy(update={"min_market_cap": 1})
        with pytest.raises(UniverseConflictError):
            build_research_universe(engine=engine, store=store, definition=conflict)

        run_pin = ResearchRunInputPin(
            research_run_id=uuid4(),
            pinned_dataset=pin,
            universe=UniverseRef(
                universe_id=definition.universe_id,
                universe_version=definition.universe_version,
                as_of_date=definition.as_of_date,
                universe_sha256=publication.snapshot.universe_sha256,
            ),
            code_git_sha="3" * 40,
            research_config_version="phase4-input-v1",
            research_config_sha256="4" * 64,
        )
        pinned = pin_research_run(engine=engine, store=store, input_pin=run_pin)
        assert not pinned.reused
        assert pin_research_run(engine=engine, store=store, input_pin=run_pin).reused
        with pytest.raises(ResearchRunConflictError):
            pin_research_run(
                engine=engine,
                store=store,
                input_pin=run_pin.model_copy(update={"code_git_sha": "5" * 40}),
            )

        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count()).select_from(universe_snapshots)
                ).scalar_one()
                == 1
            )
            assert (
                connection.execute(
                    select(func.count()).select_from(universe_membership_decisions)
                ).scalar_one()
                == 1
            )
            assert (
                connection.execute(
                    select(func.count()).select_from(research_run_input_pins)
                ).scalar_one()
                == 1
            )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(universe_membership_decisions)
                        .values(status="EXCLUDED")
                        .where(
                            universe_membership_decisions.c.universe_id == definition.universe_id
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(universe_snapshots)
                        .values(rule_version="tampered")
                        .where(universe_snapshots.c.universe_id == definition.universe_id)
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(research_run_input_pins)
                        .values(code_git_sha="6" * 40)
                        .where(research_run_input_pins.c.research_run_id == run_pin.research_run_id)
                    )

            connection.execute(
                update(data_source_policy_versions)
                .where(
                    data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                    data_source_policy_versions.c.policy_version == policy_version,
                )
                .values(license_status="REVOKED")
            )
        with pytest.raises(DatasetPublicationRightsError):
            build_research_universe(engine=engine, store=store, definition=definition)
        with pytest.raises(DatasetPublicationRightsError):
            pin_research_run(engine=engine, store=store, input_pin=run_pin)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_phase11b2_all_seven_research_apis_read_persisted_postgres_publications(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _disposable_engine(monkeypatch)
    from core.market_data.sector_regime import ExactSectorRegimeRational
    from services.api import main as api_main

    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "phase11b2-research-api-artifacts")
    try:
        pin, policy_version = _persisted_dataset(
            engine,
            store,
            include_research_ranking_tie_members=True,
        )
        universe_definition = _definition(
            pin=pin,
            universe_id=f"phase11b2-api-{uuid4().hex}",
            allowed_security_type_labels=("COMMON",),
        )
        universe_publication = build_research_universe(
            engine=engine,
            store=store,
            definition=universe_definition,
        )
        input_pin = ResearchRunInputPin(
            research_run_id=uuid4(),
            pinned_dataset=pin,
            universe=UniverseRef(
                universe_id=universe_definition.universe_id,
                universe_version=universe_definition.universe_version,
                as_of_date=AS_OF,
                universe_sha256=universe_publication.snapshot.universe_sha256,
            ),
            code_git_sha="3" * 40,
            research_config_version="phase11b2-read-api-v1",
            research_config_sha256="4" * 64,
        )
        pin_research_run(engine=engine, store=store, input_pin=input_pin)
        factor_publication = build_factor_snapshot(
            engine=engine,
            store=store,
            research_run_id=input_pin.research_run_id,
        )
        ranking_definition = RANKING_DEFINITION_V1.model_copy(
            update={"ranking_id": f"phase11b2-api-{uuid4().hex}"}
        )
        ranking_publication = build_ranking_snapshot(
            engine=engine,
            store=store,
            research_run_id=input_pin.research_run_id,
            ranking_definition=ranking_definition,
        )
        sector_publication = build_sector_regime_snapshot(
            engine=engine,
            store=store,
            ranking_snapshot_sha256=ranking_publication.snapshot.ranking_snapshot_sha256,
            definition=SECTOR_REGIME_DEFINITION_V1.model_copy(
                update={"definition_id": f"phase11b2-api-{uuid4().hex}"}
            ),
        )

        universe_sha = universe_publication.snapshot.universe_sha256
        factor_sha = factor_publication.snapshot.factor_snapshot_sha256
        ranking_sha = ranking_publication.snapshot.ranking_snapshot_sha256
        sector_sha = sector_publication.snapshot.sector_regime_snapshot_sha256
        factor_set_id = factor_publication.snapshot.factor_set.factor_set_id
        factor_set_version = factor_publication.snapshot.factor_set.factor_set_version
        assert len(universe_publication.snapshot.decisions) == 3
        assert len(factor_publication.snapshot.observations) == 9
        assert len(ranking_publication.snapshot.entries) == 3
        assert sector_publication.snapshot.breadth.net_breadth == ExactSectorRegimeRational(
            numerator=-1,
            denominator=3,
        )

        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(factor_observations)
                    .where(factor_observations.c.factor_snapshot_sha256 == factor_sha)
                ).scalar_one()
                == 9
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(ranking_entries)
                    .where(ranking_entries.c.ranking_snapshot_sha256 == ranking_sha)
                ).scalar_one()
                == 3
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(sector_assignments)
                    .where(sector_assignments.c.sector_regime_snapshot_sha256 == sector_sha)
                ).scalar_one()
                == 3
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(sector_exposures)
                    .where(sector_exposures.c.sector_regime_snapshot_sha256 == sector_sha)
                ).scalar_one()
                == 1
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(sector_breadth_observations)
                    .where(
                        sector_breadth_observations.c.sector_regime_snapshot_sha256 == sector_sha
                    )
                ).scalar_one()
                == 3
            )

        app = create_app(Settings())
        assert app.dependency_overrides == {}
        read_only_modes: list[str] = []

        def record_read_only_mode(
            connection: Any,
            _cursor: Any,
            statement: str,
            _parameters: Any,
            _context: Any,
            _executemany: bool,
        ) -> None:
            if statement.strip().upper() == "SET TRANSACTION READ ONLY":
                mode = connection.exec_driver_sql("SHOW transaction_read_only").scalar_one()
                read_only_modes.append(str(mode))

        with TestClient(app, client=("127.0.0.1", 43121)) as client:
            api_engine = app.state.database_engine
            assert api_engine is not None
            event.listen(api_engine, "after_cursor_execute", record_read_only_mode)
            try:
                factor_history = client.get(
                    "/api/v1/research/factor-snapshots",
                    params={
                        "limit": 50,
                        "factor_set_id": factor_set_id,
                        "factor_set_version": factor_set_version,
                        "universe_sha256": universe_sha,
                    },
                )
                factor_detail = client.get(f"/api/v1/research/factor-snapshots/{factor_sha}")
                factor_observations_response = client.get(
                    f"/api/v1/research/factor-snapshots/{factor_sha}/observations",
                    params={"limit": 100},
                )
                sector_history = client.get(
                    "/api/v1/research/sector-regime-snapshots",
                    params={"limit": 50, "ranking_snapshot_sha256": ranking_sha},
                )
                sector_detail = client.get(f"/api/v1/research/sector-regime-snapshots/{sector_sha}")
                sector_assignments_response = client.get(
                    f"/api/v1/research/sector-regime-snapshots/{sector_sha}/assignments",
                    params={"limit": 100},
                )
                sector_exposures_response = client.get(
                    f"/api/v1/research/sector-regime-snapshots/{sector_sha}/exposures",
                    params={"limit": 100},
                )

                initial_responses = (
                    factor_history,
                    factor_detail,
                    factor_observations_response,
                    sector_history,
                    sector_detail,
                    sector_assignments_response,
                    sector_exposures_response,
                )
                assert [response.status_code for response in initial_responses] == [200] * 7
                assert len(read_only_modes) == 7
                assert read_only_modes == ["on"] * 7

                factor_history_items = factor_history.json()["items"]
                assert [item["snapshot_sha256"] for item in factor_history_items] == [factor_sha]
                assert factor_history_items[0]["universe_snapshot_sha256"] == universe_sha
                assert factor_detail.json()["snapshot_sha256"] == factor_sha
                assert factor_detail.json()["universe_snapshot_sha256"] == universe_sha
                factor_rows = factor_observations_response.json()["items"]
                assert len(factor_rows) == 9
                assert factor_observations_response.json()["next_cursor"] is None
                assert {item["short_code"] for item in factor_rows} == {
                    "000001",
                    "000002",
                    "000003",
                }
                assert {item["factor_id"] for item in factor_rows} == {
                    "SIZE_MARKET_CAP_RAW",
                    "LIQUIDITY_TRADING_VALUE_RAW",
                    "ACTIVITY_VOLUME_RAW",
                }
                assert all(isinstance(item["raw_value"], str) for item in factor_rows)
                factor_values = {
                    (item["short_code"], item["factor_id"]): item["raw_value"]
                    for item in factor_rows
                }
                large_factor_value = next(
                    item["raw_value"]
                    for item in factor_rows
                    if item["short_code"] == "000001" and item["factor_id"] == "SIZE_MARKET_CAP_RAW"
                )
                assert large_factor_value == "9007199254740993"
                assert int(large_factor_value) > 2**53
                assert factor_values[("000001", "LIQUIDITY_TRADING_VALUE_RAW")] == (
                    "9007199254740995"
                )
                assert factor_values[("000001", "ACTIVITY_VOLUME_RAW")] == "9007199254740997"

                sector_history_items = sector_history.json()["items"]
                assert [item["snapshot_sha256"] for item in sector_history_items] == [sector_sha]
                assert sector_history_items[0]["ranking_snapshot_sha256"] == ranking_sha
                sector_detail_body = sector_detail.json()
                assert sector_detail_body["sector_regime_snapshot_sha256"] == sector_sha
                assert sector_detail_body["breadth"]["net_breadth"] == {
                    "numerator": "-1",
                    "denominator": "3",
                }
                assert sector_detail_body["breadth"]["negative_threshold"] == {
                    "numerator": "-1",
                    "denominator": "3",
                }
                assignment_rows = sector_assignments_response.json()["items"]
                assert len(assignment_rows) == 3
                assert {item["source_sector_label"] for item in assignment_rows} == {
                    "Provider sector"
                }
                exposure_rows = sector_exposures_response.json()["items"]
                assert exposure_rows == [
                    {
                        "source_sector_label": "Provider sector",
                        "member_count": "3",
                        "member_share": {"numerator": "1", "denominator": "1"},
                        "threshold": {"numerator": "1", "denominator": "2"},
                        "threshold_status": "ABOVE_THRESHOLD",
                    }
                ]

                write_probe_policy_version = f"phase11b2-read-only-probe-{uuid4().hex}"
                request = Request(
                    {
                        "type": "http",
                        "asgi": {"version": "3.0", "spec_version": "2.3"},
                        "http_version": "1.1",
                        "method": "GET",
                        "scheme": "http",
                        "path": "/",
                        "raw_path": b"/",
                        "query_string": b"",
                        "headers": [],
                        "client": ("127.0.0.1", 43121),
                        "server": ("testserver", 80),
                        "app": app,
                    }
                )
                read_session_dependency = api_main.get_read_session(request)
                read_session = next(read_session_dependency)
                try:
                    assert (
                        str(read_session.execute(text("SHOW transaction_read_only")).scalar_one())
                        == "on"
                    )
                    with pytest.raises(DBAPIError):
                        with read_session.begin_nested():
                            read_session.execute(
                                insert(data_source_policy_versions).values(
                                    source_key=KRX_SOURCE_KEY,
                                    policy_version=write_probe_policy_version,
                                    license_status="ACTIVE",
                                    valid_from=RUN_STARTED_AT - timedelta(days=1),
                                    valid_until=TRUSTED_NOW + timedelta(days=365),
                                    permitted_purposes=[KRX_CAPTURE_PURPOSE],
                                    permitted_storage=[KRX_CAPTURE_STORAGE],
                                    retention_class="synthetic.temporary",
                                    purge_dependency="synthetic.test_end",
                                    created_at=RUN_STARTED_AT,
                                )
                            )
                finally:
                    read_session_dependency.close()

                with api_engine.connect() as connection:
                    assert (
                        connection.execute(
                            select(func.count())
                            .select_from(data_source_policy_versions)
                            .where(
                                data_source_policy_versions.c.policy_version
                                == write_probe_policy_version
                            )
                        ).scalar_one()
                        == 0
                    )

                with engine.begin() as connection:
                    connection.execute(
                        update(data_source_policy_versions)
                        .where(
                            data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                            data_source_policy_versions.c.policy_version == policy_version,
                        )
                        .values(license_status="REVOKED")
                    )

                restricted_responses = (
                    client.get(
                        "/api/v1/research/factor-snapshots",
                        params={
                            "limit": 50,
                            "factor_set_id": factor_set_id,
                            "factor_set_version": factor_set_version,
                            "universe_sha256": universe_sha,
                        },
                    ),
                    client.get(f"/api/v1/research/factor-snapshots/{factor_sha}"),
                    client.get(
                        f"/api/v1/research/factor-snapshots/{factor_sha}/observations",
                        params={"limit": 100},
                    ),
                    client.get(
                        "/api/v1/research/sector-regime-snapshots",
                        params={"limit": 50, "ranking_snapshot_sha256": ranking_sha},
                    ),
                    client.get(f"/api/v1/research/sector-regime-snapshots/{sector_sha}"),
                    client.get(
                        f"/api/v1/research/sector-regime-snapshots/{sector_sha}/assignments",
                        params={"limit": 100},
                    ),
                    client.get(
                        f"/api/v1/research/sector-regime-snapshots/{sector_sha}/exposures",
                        params={"limit": 100},
                    ),
                )
                assert [response.status_code for response in restricted_responses] == [
                    200,
                    404,
                    404,
                    200,
                    404,
                    404,
                    404,
                ]
                assert restricted_responses[0].json()["items"] == []
                assert restricted_responses[3].json()["items"] == []
                assert all(
                    value not in response.text
                    for response in restricted_responses
                    for value in (factor_sha, sector_sha, pin.manifest_sha256)
                )
                assert read_only_modes == ["on"] * len(read_only_modes)
            finally:
                event.remove(api_engine, "after_cursor_execute", record_read_only_mode)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_factor_publication_is_exact_idempotent_immutable_and_atomic(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _disposable_engine(monkeypatch)
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "artifacts")
    try:
        pin, policy_version = _persisted_dataset(engine, store)
        definition = _definition(
            pin=pin,
            universe_id=f"factor-publication-{uuid4().hex}",
            allowed_security_type_labels=("COMMON",),
        )
        universe_publication = build_research_universe(
            engine=engine,
            store=store,
            definition=definition,
        )
        run_pin = ResearchRunInputPin(
            research_run_id=uuid4(),
            pinned_dataset=pin,
            universe=UniverseRef(
                universe_id=definition.universe_id,
                universe_version=definition.universe_version,
                as_of_date=definition.as_of_date,
                universe_sha256=universe_publication.snapshot.universe_sha256,
            ),
            code_git_sha="3" * 40,
            research_config_version="phase4-input-v1",
            research_config_sha256="4" * 64,
        )
        assert not pin_research_run(engine=engine, store=store, input_pin=run_pin).reused

        incomplete_factor_set = FACTOR_SET_V1.model_copy(
            update={"factors": FACTOR_SET_V1.factors[:2]}
        )
        with pytest.raises(ValidationError, match="exactly all three v1 factors"):
            build_factor_snapshot(
                engine=engine,
                store=store,
                research_run_id=run_pin.research_run_id,
                factor_set=incomplete_factor_set,
            )
        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(factor_snapshots)
                    .where(
                        factor_snapshots.c.research_run_id == run_pin.research_run_id,
                        factor_snapshots.c.factor_set_id == FACTOR_SET_V1.factor_set_id,
                        factor_snapshots.c.factor_set_version == FACTOR_SET_V1.factor_set_version,
                    )
                ).scalar_one()
                == 0
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(factor_observations)
                    .where(factor_observations.c.research_run_id == run_pin.research_run_id)
                ).scalar_one()
                == 0
            )

        with pytest.raises(FactorIntegrityError, match="input pin was not found"):
            build_factor_snapshot(
                engine=engine,
                store=store,
                research_run_id=uuid4(),
            )

        published = build_factor_snapshot(
            engine=engine,
            store=store,
            research_run_id=run_pin.research_run_id,
        )
        assert not published.reused
        assert published.snapshot.as_of_date == AS_OF
        assert published.snapshot.observation_count == 3
        assert published.snapshot.factor_snapshot_sha256
        raw_values = {
            item.factor_id.value: item.raw_value for item in published.snapshot.observations
        }
        assert raw_values == {
            "SIZE_MARKET_CAP_RAW": 5_000_000,
            "LIQUIDITY_TRADING_VALUE_RAW": 101_000,
            "ACTIVITY_VOLUME_RAW": 1_000,
        }
        assert {item.short_code for item in published.snapshot.observations} == {"000001"}
        included = next(
            item
            for item in universe_publication.snapshot.decisions
            if item.status is UniverseDecisionStatus.INCLUDED
        )
        assert all(
            item.universe_decision_sha256 == included.decision_sha256
            and item.source_evidence_sha256 == included.evidence_sha256
            and item.input_pin_sha256 == run_pin.input_pin_sha256
            and item.universe_sha256 == universe_publication.snapshot.universe_sha256
            for item in published.snapshot.observations
        )

        retried = build_factor_snapshot(
            engine=engine,
            store=store,
            research_run_id=run_pin.research_run_id,
        )
        assert retried.reused
        assert retried.snapshot.factor_snapshot_sha256 == published.snapshot.factor_snapshot_sha256
        equivalent_factor_set = FactorSetDefinition(**FACTOR_SET_V1.model_dump(mode="python"))
        equivalent_retry = build_factor_snapshot(
            engine=engine,
            store=store,
            research_run_id=run_pin.research_run_id,
            factor_set=equivalent_factor_set,
        )
        assert equivalent_retry.reused
        assert (
            equivalent_retry.snapshot.factor_snapshot_sha256
            == published.snapshot.factor_snapshot_sha256
        )

        conflicting_set = FactorSetDefinition(
            factor_set_id=FACTOR_SET_V1.factor_set_id,
            factor_set_version=FACTOR_SET_V1.factor_set_version,
            calculation_contract_version=FACTOR_SET_V1.calculation_contract_version,
            factors=tuple(
                item.model_copy(update={"factor_version": "v2"})
                if item.factor_id.value == "SIZE_MARKET_CAP_RAW"
                else item
                for item in FACTOR_SET_V1.factors
            ),
        )
        with pytest.raises(FactorConflictError):
            build_factor_snapshot(
                engine=engine,
                store=store,
                research_run_id=run_pin.research_run_id,
                factor_set=conflicting_set,
            )

        from core.market_data import factors as factor_module

        def fail_after_draft(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise RuntimeError("synthetic factor observation persistence failure")

        with monkeypatch.context() as patch_context:
            patch_context.setattr(factor_module, "_observation_values", fail_after_draft)
            with pytest.raises(RuntimeError, match="synthetic factor observation"):
                build_factor_snapshot(
                    engine=engine,
                    store=store,
                    research_run_id=run_pin.research_run_id,
                    factor_set=FACTOR_SET_V1.model_copy(
                        update={"factor_set_version": "rollback-test-v1"}
                    ),
                )

        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(factor_snapshots)
                    .where(
                        factor_snapshots.c.research_run_id == run_pin.research_run_id,
                        factor_snapshots.c.factor_set_version == "rollback-test-v1",
                    )
                ).scalar_one()
                == 0
            )
            persisted = (
                connection.execute(
                    select(factor_observations)
                    .where(
                        factor_observations.c.factor_snapshot_sha256
                        == published.snapshot.factor_snapshot_sha256
                    )
                    .order_by(factor_observations.c.factor_id)
                )
                .mappings()
                .all()
            )
            assert len(persisted) == 3
            assert {row["raw_value_integer"] for row in persisted} == {
                "5000000",
                "101000",
                "1000",
            }

            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(factor_snapshots)
                        .where(
                            factor_snapshots.c.factor_snapshot_sha256
                            == published.snapshot.factor_snapshot_sha256
                        )
                        .values(factor_set_version="tampered")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(factor_observations)
                        .where(
                            factor_observations.c.factor_snapshot_sha256
                            == published.snapshot.factor_snapshot_sha256
                        )
                        .values(raw_value_integer="999")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        factor_observations.delete().where(
                            factor_observations.c.factor_snapshot_sha256
                            == published.snapshot.factor_snapshot_sha256
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        factor_snapshots.delete().where(
                            factor_snapshots.c.factor_snapshot_sha256
                            == published.snapshot.factor_snapshot_sha256
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        insert(factor_snapshots).values(
                            factor_snapshot_sha256="9" * 64,
                            factor_set_id="bad-run-binding",
                            factor_set_version="v1",
                            factor_contract_version="p4-raw-factor-v1",
                            research_run_id=uuid4(),
                            input_pin_sha256=run_pin.input_pin_sha256,
                            dataset_id=pin.dataset.dataset_id,
                            dataset_version=pin.dataset.dataset_version,
                            manifest_sha256=pin.manifest_sha256,
                            universe_id=run_pin.universe.universe_id,
                            universe_version=run_pin.universe.universe_version,
                            as_of_date=run_pin.universe.as_of_date,
                            universe_sha256=run_pin.universe.universe_sha256,
                            factor_set_sha256="8" * 64,
                            canonical_factor_set=b"{}",
                            observation_count=0,
                            publication_state="DRAFT",
                            created_at=TRUSTED_NOW,
                            published_at=None,
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        insert(factor_snapshots).values(
                            factor_snapshot_sha256="7" * 64,
                            factor_set_id="bad-universe-binding",
                            factor_set_version="v1",
                            factor_contract_version="p4-raw-factor-v1",
                            research_run_id=run_pin.research_run_id,
                            input_pin_sha256=run_pin.input_pin_sha256,
                            dataset_id=pin.dataset.dataset_id,
                            dataset_version=pin.dataset.dataset_version,
                            manifest_sha256=pin.manifest_sha256,
                            universe_id=run_pin.universe.universe_id,
                            universe_version=run_pin.universe.universe_version,
                            as_of_date=run_pin.universe.as_of_date,
                            universe_sha256="6" * 64,
                            factor_set_sha256="5" * 64,
                            canonical_factor_set=b"{}",
                            observation_count=0,
                            publication_state="DRAFT",
                            created_at=TRUSTED_NOW,
                            published_at=None,
                        )
                    )

            connection.execute(
                update(data_source_policy_versions)
                .where(
                    data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                    data_source_policy_versions.c.policy_version == policy_version,
                )
                .values(license_status="REVOKED")
            )
        with pytest.raises(DatasetPublicationRightsError):
            build_factor_snapshot(
                engine=engine,
                store=store,
                research_run_id=run_pin.research_run_id,
            )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_ranking_migration_publish_retry_immutability_binding_and_rollback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _disposable_engine(monkeypatch)
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "ranking-artifacts")
    try:
        with engine.begin() as connection:
            assert (
                connection.execute(
                    text("SELECT version_num FROM public.alembic_version")
                ).scalar_one()
                == "0013_phase12a_worker_operations"
            )

        pin, policy_version = _persisted_dataset(engine, store)
        definition = _definition(
            pin=pin,
            universe_id=f"ranking-universe-{uuid4().hex}",
            allowed_security_type_labels=("COMMON",),
        )
        universe_publication = build_research_universe(
            engine=engine,
            store=store,
            definition=definition,
        )
        run_pin = ResearchRunInputPin(
            research_run_id=uuid4(),
            pinned_dataset=pin,
            universe=UniverseRef(
                universe_id=definition.universe_id,
                universe_version=definition.universe_version,
                as_of_date=definition.as_of_date,
                universe_sha256=universe_publication.snapshot.universe_sha256,
            ),
            code_git_sha="3" * 40,
            research_config_version="phase5-input-v1",
            research_config_sha256="4" * 64,
        )
        pin_research_run(engine=engine, store=store, input_pin=run_pin)

        with pytest.raises(FactorIntegrityError, match="persisted FactorSnapshot"):
            build_ranking_snapshot(
                engine=engine,
                store=store,
                research_run_id=run_pin.research_run_id,
            )
        factor_publication = build_factor_snapshot(
            engine=engine,
            store=store,
            research_run_id=run_pin.research_run_id,
        )
        ranking_publication = build_ranking_snapshot(
            engine=engine,
            store=store,
            research_run_id=run_pin.research_run_id,
        )
        assert ranking_publication.reused is False
        assert ranking_publication.snapshot.entry_count == 1
        assert ranking_publication.snapshot.factor_snapshot_sha256 == (
            factor_publication.snapshot.factor_snapshot_sha256
        )
        assert ranking_publication.snapshot.entries[0].rank == 1
        assert ranking_publication.snapshot.entries[0].composite_score.numerator == 3
        assert ranking_publication.snapshot.entries[0].composite_score.denominator == 2

        retry = build_ranking_snapshot(
            engine=engine,
            store=store,
            research_run_id=run_pin.research_run_id,
        )
        assert retry.reused is True
        assert (
            retry.snapshot.ranking_snapshot_sha256
            == ranking_publication.snapshot.ranking_snapshot_sha256
        )
        changed_definition_data = RANKING_DEFINITION_V1.model_dump(mode="python")
        changed_definition_data["factors"] = tuple(
            {**factor, "weight": 2 if factor["factor_id"].value == "SIZE_MARKET_CAP_RAW" else 1}
            for factor in changed_definition_data["factors"]
        )
        changed_definition = RankingDefinition.model_validate(changed_definition_data)
        with pytest.raises(RankingConflictError, match="conflicting semantics"):
            build_ranking_snapshot(
                engine=engine,
                store=store,
                research_run_id=run_pin.research_run_id,
                ranking_definition=changed_definition,
            )

        from core.market_data import ranking as ranking_module

        original_contribution_values = ranking_module._contribution_values

        def fail_while_writing_contributions(
            *_args: object, **_kwargs: object
        ) -> dict[str, object]:
            raise RuntimeError("synthetic ranking contribution persistence failure")

        rollback_definition = RankingDefinition.model_validate(
            {
                **RANKING_DEFINITION_V1.model_dump(mode="python"),
                "ranking_id": "ranking-rollback-test",
            }
        )
        expected_rollback_sha256 = ranking_module._derive_ranking_snapshot(
            factor_snapshot=factor_publication.snapshot,
            ranking_definition=rollback_definition,
        ).ranking_snapshot_sha256
        with monkeypatch.context() as patch_context:
            patch_context.setattr(
                ranking_module,
                "_contribution_values",
                fail_while_writing_contributions,
            )
            with pytest.raises(RuntimeError, match="contribution persistence"):
                build_ranking_snapshot(
                    engine=engine,
                    store=store,
                    research_run_id=run_pin.research_run_id,
                    ranking_definition=rollback_definition,
                )
        monkeypatch.setattr(
            ranking_module,
            "_contribution_values",
            original_contribution_values,
        )

        with engine.begin() as connection:
            factor_rows = (
                connection.execute(
                    select(factor_observations).where(
                        factor_observations.c.factor_snapshot_sha256
                        == factor_publication.snapshot.factor_snapshot_sha256
                    )
                )
                .mappings()
                .all()
            )
            assert len(factor_rows) == 3
            stored_snapshot = (
                connection.execute(
                    select(ranking_snapshots).where(
                        ranking_snapshots.c.ranking_snapshot_sha256
                        == ranking_publication.snapshot.ranking_snapshot_sha256
                    )
                )
                .mappings()
                .one()
            )
            entry_rows = (
                connection.execute(
                    select(ranking_entries).where(
                        ranking_entries.c.ranking_snapshot_sha256
                        == ranking_publication.snapshot.ranking_snapshot_sha256
                    )
                )
                .mappings()
                .all()
            )
            contribution_rows = (
                connection.execute(
                    select(ranking_factor_contributions).where(
                        ranking_factor_contributions.c.ranking_snapshot_sha256
                        == ranking_publication.snapshot.ranking_snapshot_sha256
                    )
                )
                .mappings()
                .all()
            )
            assert stored_snapshot["publication_state"] == "PUBLISHED"
            assert stored_snapshot["factor_snapshot_sha256"] == (
                factor_publication.snapshot.factor_snapshot_sha256
            )
            assert len(entry_rows) == 1
            assert len(contribution_rows) == 3
            assert {row["source_factor_observation_sha256"] for row in contribution_rows} == {
                row["observation_sha256"] for row in factor_rows
            }
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(ranking_snapshots)
                    .where(ranking_snapshots.c.ranking_id == "ranking-rollback-test")
                ).scalar_one()
                == 0
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(ranking_entries)
                    .where(ranking_entries.c.ranking_snapshot_sha256 == expected_rollback_sha256)
                ).scalar_one()
                == 0
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(ranking_factor_contributions)
                    .where(
                        ranking_factor_contributions.c.ranking_snapshot_sha256
                        == expected_rollback_sha256
                    )
                ).scalar_one()
                == 0
            )

            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(ranking_snapshots)
                        .where(
                            ranking_snapshots.c.ranking_snapshot_sha256
                            == ranking_publication.snapshot.ranking_snapshot_sha256
                        )
                        .values(ranking_version="tampered")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        ranking_snapshots.delete().where(
                            ranking_snapshots.c.ranking_snapshot_sha256
                            == ranking_publication.snapshot.ranking_snapshot_sha256
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(ranking_entries)
                        .where(
                            ranking_entries.c.ranking_snapshot_sha256
                            == ranking_publication.snapshot.ranking_snapshot_sha256
                        )
                        .values(rank=2)
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        ranking_entries.delete().where(
                            ranking_entries.c.ranking_snapshot_sha256
                            == ranking_publication.snapshot.ranking_snapshot_sha256
                        )
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(ranking_factor_contributions)
                        .where(
                            ranking_factor_contributions.c.ranking_snapshot_sha256
                            == ranking_publication.snapshot.ranking_snapshot_sha256
                        )
                        .values(weight_integer="99")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        ranking_factor_contributions.delete().where(
                            ranking_factor_contributions.c.ranking_snapshot_sha256
                            == ranking_publication.snapshot.ranking_snapshot_sha256
                        )
                    )

            bad_binding = dict(stored_snapshot)
            bad_binding.update(
                ranking_snapshot_sha256="9" * 64,
                factor_snapshot_sha256="8" * 64,
                ranking_id="bad-factor-binding",
                publication_state="DRAFT",
                created_at=TRUSTED_NOW,
                published_at=None,
            )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(insert(ranking_snapshots).values(**bad_binding))

            connection.execute(
                update(data_source_policy_versions)
                .where(
                    data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                    data_source_policy_versions.c.policy_version == policy_version,
                )
                .values(license_status="REVOKED")
            )
        with pytest.raises(DatasetPublicationRightsError):
            build_ranking_snapshot(
                engine=engine,
                store=store,
                research_run_id=run_pin.research_run_id,
            )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_backtest_migration_authority_publication_retry_immutability_rollback_and_rights(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from core.market_data import backtesting as backtesting_module

    engine = _disposable_engine(monkeypatch)
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "backtest-artifacts")
    dates = (AS_OF, FUTURE_DATE, date(2025, 3, 10))
    try:
        with engine.begin() as connection:
            assert (
                connection.execute(
                    text("SELECT version_num FROM public.alembic_version")
                ).scalar_one()
                == "0013_phase12a_worker_operations"
            )
        pinned_dataset, policy_version = _persisted_dataset(
            engine,
            store,
            business_dates=dates,
            include_research_ranking_tie_members=True,
        )
        ranking_snapshots_for_test = []
        for index, business_date in enumerate(dates):
            universe_definition = _definition(
                pin=pinned_dataset,
                universe_id=f"phase6-universe-{index}-{uuid4().hex}",
                as_of_date=business_date,
                allowed_security_type_labels=("COMMON",),
            )
            universe = build_research_universe(
                engine=engine,
                store=store,
                definition=universe_definition,
            )
            input_pin = ResearchRunInputPin(
                research_run_id=uuid4(),
                pinned_dataset=pinned_dataset,
                universe=UniverseRef(
                    universe_id=universe_definition.universe_id,
                    universe_version=universe_definition.universe_version,
                    as_of_date=business_date,
                    universe_sha256=universe.snapshot.universe_sha256,
                ),
                code_git_sha="3" * 40,
                research_config_version="phase6-input-v1",
                research_config_sha256="4" * 64,
            )
            pin_research_run(engine=engine, store=store, input_pin=input_pin)
            build_factor_snapshot(
                engine=engine,
                store=store,
                research_run_id=input_pin.research_run_id,
            )
            ranking = build_ranking_snapshot(
                engine=engine,
                store=store,
                research_run_id=input_pin.research_run_id,
            )
            ranking_snapshots_for_test.append(ranking.snapshot)

        definition = BacktestDefinition(
            backtest_id=f"phase6-{uuid4().hex}",
            backtest_version="v1",
            ranking_sequence=tuple(
                RankingSnapshotRef(
                    ranking_snapshot_sha256=snapshot.ranking_snapshot_sha256,
                    as_of_date=snapshot.as_of_date,
                )
                for snapshot in ranking_snapshots_for_test
            ),
            top_k=1,
            entry_cost_bps=5,
            exit_cost_bps=5,
            oos_start_signal_date=FUTURE_DATE,
        )
        published = build_backtest(engine=engine, store=store, definition=definition)
        assert published.reused is False
        assert published.result.result_grade == "BOUNDED_SYNTHETIC_BACKTEST"
        assert [step.split.value for step in published.result.steps] == [
            "IN_SAMPLE",
            "OUT_OF_SAMPLE",
        ]
        assert tuple(step.execution_date for step in published.result.steps) == dates[1:]
        assert len(published.result.steps) == 2
        assert sum(len(step.fills) for step in published.result.steps) == 4

        second_history_publication = build_backtest(
            engine=engine,
            store=store,
            definition=definition.model_copy(update={"backtest_version": "v2"}),
        )
        assert second_history_publication.reused is False

        from core.read_models import backtests as backtest_read_model
        from services.api import main as api_main

        read_only_modes: list[str] = []
        write_rejected: list[bool] = []
        with engine.begin() as connection:
            published_count_before = connection.execute(
                select(func.count())
                .select_from(backtest_runs)
                .where(backtest_runs.c.backtest_id == definition.backtest_id)
            ).scalar_one()

        def instrument_detail(session: Session, result_sha256: str) -> Any:
            detail = backtest_read_model.get_backtest_detail(session, result_sha256)
            assert str(session.execute(text("SHOW transaction_read_only")).scalar_one()) == "on"
            if not write_rejected:
                with pytest.raises(DBAPIError):
                    with session.begin_nested():
                        session.execute(
                            update(backtest_runs)
                            .where(backtest_runs.c.backtest_result_sha256 == result_sha256)
                            .values(result_grade="WRITE_MUST_FAIL"),
                        )
                write_rejected.append(True)
            return detail

        monkeypatch.setattr(api_main, "get_backtest_detail", instrument_detail)
        app = create_app(Settings())
        with TestClient(app, client=("127.0.0.1", 43121)) as client:
            api_engine = app.state.database_engine
            assert api_engine is not None

            def record_backtest_read_only(
                connection: Any,
                _cursor: Any,
                statement: str,
                _parameters: Any,
                _context: Any,
                _executemany: bool,
            ) -> None:
                if statement.strip().upper() == "SET TRANSACTION READ ONLY":
                    read_only_modes.append(
                        str(connection.exec_driver_sql("SHOW transaction_read_only").scalar_one())
                    )

            event.listen(api_engine, "after_cursor_execute", record_backtest_read_only)
            try:
                history = client.get(
                    "/api/v1/backtests",
                    params={"backtest_id": definition.backtest_id, "limit": 1},
                )
                history_cursor = history.json()["next_cursor"]
                history_second_page = client.get(
                    "/api/v1/backtests",
                    params={
                        "backtest_id": definition.backtest_id,
                        "limit": 1,
                        "cursor": history_cursor,
                    },
                )
                mismatched_history_cursor = client.get(
                    "/api/v1/backtests",
                    params={
                        "backtest_id": definition.backtest_id,
                        "backtest_version": "v1",
                        "limit": 1,
                        "cursor": history_cursor,
                    },
                )
                detail = client.get(f"/api/v1/backtests/{published.result.backtest_result_sha256}")
                first_steps = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps",
                    params={"limit": 1},
                )
                assert first_steps.status_code == 200
                step_cursor = first_steps.json()["next_cursor"]
                second_steps = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps",
                    params={"limit": 1, "cursor": step_cursor},
                )
                filtered_steps = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps",
                    params={"split": "OUT_OF_SAMPLE", "signal_date_from": FUTURE_DATE.isoformat()},
                )
                mismatched_step_cursor = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps",
                    params={"limit": 1, "cursor": step_cursor, "split": "OUT_OF_SAMPLE"},
                )
                first_fills = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps/1/fills",
                    params={"limit": 1},
                )
                fill_cursor = first_fills.json()["next_cursor"]
                second_fills = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps/1/fills",
                    params={"limit": 1, "cursor": fill_cursor},
                )
                filtered_fills = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps/1/fills",
                    params={"market": "KOSPI", "short_code": "000002"},
                )
                mismatched_fill_cursor = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/steps/1/fills",
                    params={"limit": 1, "cursor": fill_cursor, "market": "KOSDAQ"},
                )
                equity = client.get(
                    f"/api/v1/backtests/{published.result.backtest_result_sha256}/equity"
                )
                missing_detail = client.get(f"/api/v1/backtests/{'0' * 64}")
                malformed_sha = client.get("/api/v1/backtests/NOT_A_SHA")
            finally:
                event.remove(api_engine, "after_cursor_execute", record_backtest_read_only)

        assert [
            response.status_code
            for response in (
                history,
                history_second_page,
                detail,
                first_steps,
                second_steps,
                filtered_steps,
                first_fills,
                second_fills,
                filtered_fills,
                equity,
            )
        ] == [200] * 10
        assert mismatched_history_cursor.status_code == 422
        assert mismatched_step_cursor.status_code == 422
        assert mismatched_fill_cursor.status_code == 422
        assert missing_detail.status_code == 404
        assert malformed_sha.status_code == 422
        history_payload = history.json()
        assert [item["result_sha256"] for item in history_payload["items"]] == [
            second_history_publication.result.backtest_result_sha256
        ]
        assert [item["result_sha256"] for item in history_second_page.json()["items"]] == [
            published.result.backtest_result_sha256
        ]
        detail_payload = detail.json()
        assert detail_payload["result_sha256"] == published.result.backtest_result_sha256
        assert detail_payload["result_grade"] == "BOUNDED_SYNTHETIC_BACKTEST"
        assert detail_payload["definition"]["ranking_sequence"][0] == {
            "ranking_sha256": ranking_snapshots_for_test[0].ranking_snapshot_sha256,
            "as_of_date": dates[0].isoformat(),
        }
        assert "canonical_result" not in detail_payload
        assert [item["step_index"] for item in first_steps.json()["items"]] == [1]
        assert [item["step_index"] for item in second_steps.json()["items"]] == [2]
        assert [item["step_index"] for item in filtered_steps.json()["items"]] == [2]
        assert first_fills.json()["items"][0]["short_code"] == "000001"
        assert second_fills.json()["items"][0]["short_code"] == "000002"
        assert [item["short_code"] for item in filtered_fills.json()["items"]] == ["000002"]
        assert first_fills.json()["items"][0]["entry_open"] == "110"
        assert all(
            isinstance(first_fills.json()["items"][0][key], str)
            for key in ("entry_open", "exit_close")
        )
        assert [item["sequence_index"] for item in equity.json()["items"]] == [0, 1, 2]
        assert equity.json()["items"][0]["label"] == "Start"
        assert equity.json()["items"][0]["execution_date"] is None
        assert write_rejected == [True]
        assert read_only_modes == ["on"] * 15
        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(backtest_runs)
                    .where(backtest_runs.c.backtest_id == definition.backtest_id)
                ).scalar_one()
                == published_count_before
            )

        retry = build_backtest(engine=engine, store=store, definition=definition)
        assert retry.reused is True
        assert retry.result.backtest_result_sha256 == published.result.backtest_result_sha256

        conflicting_definition = definition.model_copy(
            update={"entry_cost_bps": definition.entry_cost_bps + 1}
        )
        with pytest.raises(BacktestConflictError):
            build_backtest(engine=engine, store=store, definition=conflicting_definition)

        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(backtest_runs)
                    .where(backtest_runs.c.backtest_id == definition.backtest_id)
                ).scalar_one()
                == 2
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(backtest_steps)
                    .where(
                        backtest_steps.c.backtest_result_sha256
                        == published.result.backtest_result_sha256
                    )
                ).scalar_one()
                == 2
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(backtest_fills)
                    .where(
                        backtest_fills.c.backtest_result_sha256
                        == published.result.backtest_result_sha256
                    )
                ).scalar_one()
                == 4
            )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(backtest_runs)
                        .where(
                            backtest_runs.c.backtest_result_sha256
                            == published.result.backtest_result_sha256
                        )
                        .values(result_grade="BACKTEST_GRADE")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(backtest_steps)
                        .where(
                            backtest_steps.c.backtest_result_sha256
                            == published.result.backtest_result_sha256
                        )
                        .values(split="OUT_OF_SAMPLE")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(backtest_fills)
                        .where(
                            backtest_fills.c.backtest_result_sha256
                            == published.result.backtest_result_sha256
                        )
                        .values(entry_open="999")
                    )
            partial_sha = canonical_sha256(("partial-backtest", uuid4()))
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        insert(backtest_runs).values(
                            backtest_result_sha256=partial_sha,
                            backtest_id=f"phase6-partial-{uuid4().hex}",
                            backtest_version="v1",
                            definition_sha256=canonical_sha256(("partial-definition", partial_sha)),
                            canonical_definition=b"{}",
                            ranking_sequence_sha256=canonical_sha256(
                                ("partial-sequence", partial_sha)
                            ),
                            canonical_ranking_sequence=b"[]",
                            result_grade="BOUNDED_SYNTHETIC_BACKTEST",
                            step_count=2,
                            canonical_result=b"{}",
                            overall_metrics_sha256=canonical_sha256(("overall", partial_sha)),
                            is_metrics_sha256=canonical_sha256(("is", partial_sha)),
                            oos_metrics_sha256=canonical_sha256(("oos", partial_sha)),
                            publication_state="DRAFT",
                            created_at=TRUSTED_NOW,
                            published_at=None,
                        )
                    )
                    connection.execute(
                        update(backtest_runs)
                        .where(backtest_runs.c.backtest_result_sha256 == partial_sha)
                        .values(publication_state="PUBLISHED", published_at=TRUSTED_NOW)
                    )

        rollback_definition = definition.model_copy(update={"backtest_id": "phase6-rollback"})

        def fail_fill_persistence(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise RuntimeError("synthetic Backtest fill persistence failure")

        with monkeypatch.context() as patch_context:
            patch_context.setattr(backtesting_module, "_fill_values", fail_fill_persistence)
            with pytest.raises(RuntimeError, match="fill persistence"):
                build_backtest(
                    engine=engine,
                    store=store,
                    definition=rollback_definition,
                )
        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(backtest_runs)
                    .where(backtest_runs.c.backtest_id == "phase6-rollback")
                ).scalar_one()
                == 0
            )
            assert (
                connection.execute(select(func.count()).select_from(ranking_snapshots)).scalar_one()
                >= 3
            )
            connection.execute(
                update(data_source_policy_versions)
                .where(
                    data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                    data_source_policy_versions.c.policy_version == policy_version,
                )
                .values(license_status="REVOKED")
            )
        with pytest.raises(BacktestAuthorityError):
            build_backtest(engine=engine, store=store, definition=definition)

        with TestClient(create_app(Settings()), client=("127.0.0.1", 43122)) as client:
            restricted = client.get(f"/api/v1/backtests/{published.result.backtest_result_sha256}")
            assert restricted.status_code == 404
            assert restricted.json()["error"]["code"] == "NOT_FOUND"
            assert len(restricted.json()["error"]["request_id"]) == 32
            assert "canonical_result" not in restricted.text

            def over_limit(_session: Session, _sha: str) -> Any:
                raise backtest_read_model.BacktestReadLimitError("private limit details")

            monkeypatch.setattr(api_main, "get_backtest_detail", over_limit)
            size_limited = client.get(
                f"/api/v1/backtests/{published.result.backtest_result_sha256}"
            )
            assert size_limited.status_code == 500
            assert size_limited.json()["error"]["code"] == "BACKTEST_READ_LIMIT_EXCEEDED"
            assert len(size_limited.json()["error"]["request_id"]) == 32
            assert "private limit details" not in size_limited.text

            def corrupt_authority(_session: Session, _sha: str) -> Any:
                raise ResearchIntegrityError("private canonical payload")

            monkeypatch.setattr(api_main, "get_backtest_detail", corrupt_authority)
            corrupt = client.get(f"/api/v1/backtests/{published.result.backtest_result_sha256}")
            assert corrupt.status_code == 500
            assert corrupt.json()["error"]["code"] == "INTEGRITY_FAILURE"
            assert len(corrupt.json()["error"]["request_id"]) == 32
            assert "private canonical payload" not in corrupt.text
    finally:
        engine.dispose()


@pytest.mark.integration
def test_sector_regime_migration_exact_ranking_retry_conflict_immutability_and_rollback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from core.market_data import sector_regime as sector_regime_module

    engine = _disposable_engine(monkeypatch)
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "sector-regime-artifacts")
    try:
        pin, policy_version = _persisted_dataset(engine, store)
        universe_definition = _definition(
            pin=pin,
            universe_id=f"phase7-universe-{uuid4().hex}",
            allowed_security_type_labels=("COMMON",),
        )
        universe = build_research_universe(
            engine=engine,
            store=store,
            definition=universe_definition,
        )
        input_pin = ResearchRunInputPin(
            research_run_id=uuid4(),
            pinned_dataset=pin,
            universe=UniverseRef(
                universe_id=universe_definition.universe_id,
                universe_version=universe_definition.universe_version,
                as_of_date=AS_OF,
                universe_sha256=universe.snapshot.universe_sha256,
            ),
            code_git_sha="3" * 40,
            research_config_version="phase7-input-v1",
            research_config_sha256="4" * 64,
        )
        pin_research_run(engine=engine, store=store, input_pin=input_pin)
        factor = build_factor_snapshot(
            engine=engine,
            store=store,
            research_run_id=input_pin.research_run_id,
        )
        ranking = build_ranking_snapshot(
            engine=engine,
            store=store,
            research_run_id=input_pin.research_run_id,
        )
        assert factor.snapshot.research_run_id == input_pin.research_run_id

        published = build_sector_regime_snapshot(
            engine=engine,
            store=store,
            ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
            definition=SECTOR_REGIME_DEFINITION_V1,
        )
        assert published.reused is False
        assert published.snapshot.result_grade == "BOUNDED_SECTOR_REGIME_RESEARCH"
        assert len(published.snapshot.assignments) == ranking.snapshot.entry_count
        assert published.snapshot.assignments[0].source_sector_label == "Provider sector"
        assert published.snapshot.breadth.classification.value == "NEGATIVE_BREADTH"

        retry = build_sector_regime_snapshot(
            engine=engine,
            store=store,
            ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
            definition=SECTOR_REGIME_DEFINITION_V1,
        )
        assert retry.reused is True
        assert (
            retry.snapshot.sector_regime_snapshot_sha256
            == published.snapshot.sector_regime_snapshot_sha256
        )
        conflicting_definition = SECTOR_REGIME_DEFINITION_V1.model_copy(
            update={
                "max_sector_member_share": sector_regime_module.ExactSectorRegimeRational(
                    numerator=1, denominator=3
                )
            }
        )
        with pytest.raises(SectorRegimeConflictError):
            build_sector_regime_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
                definition=conflicting_definition,
            )

        with engine.begin() as connection:
            snapshot_sha = published.snapshot.sector_regime_snapshot_sha256
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(sector_regime_snapshots)
                    .where(sector_regime_snapshots.c.sector_regime_snapshot_sha256 == snapshot_sha)
                ).scalar_one()
                == 1
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(sector_assignments)
                    .where(sector_assignments.c.sector_regime_snapshot_sha256 == snapshot_sha)
                ).scalar_one()
                == ranking.snapshot.entry_count
            )
            assert connection.execute(
                select(func.count())
                .select_from(sector_exposures)
                .where(sector_exposures.c.sector_regime_snapshot_sha256 == snapshot_sha)
            ).scalar_one() == len(published.snapshot.exposures)
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(sector_breadth_observations)
                    .where(
                        sector_breadth_observations.c.sector_regime_snapshot_sha256 == snapshot_sha
                    )
                ).scalar_one()
                == ranking.snapshot.entry_count
            )

            for table, values in (
                (sector_regime_snapshots, {"result_grade": "BACKTEST_GRADE"}),
                (sector_assignments, {"source_sector_label": "mutated"}),
                (sector_exposures, {"member_count": 9}),
                (sector_breadth_observations, {"direction": "ADVANCING"}),
            ):
                with pytest.raises(DBAPIError):
                    with connection.begin_nested():
                        connection.execute(
                            update(table)
                            .where(table.c.sector_regime_snapshot_sha256 == snapshot_sha)
                            .values(**values)
                        )

            incomplete_sha = canonical_sha256(("phase7-incomplete", uuid4()))
            incomplete_values = _sector_regime_snapshot_values(published.snapshot)
            incomplete_values.update(
                {
                    "sector_regime_snapshot_sha256": incomplete_sha,
                    "definition_id": f"incomplete-{uuid4().hex}",
                    "canonical_snapshot": b"{}",
                }
            )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        insert(sector_regime_snapshots).values(
                            **incomplete_values,
                            publication_state="DRAFT",
                            created_at=TRUSTED_NOW,
                            published_at=None,
                        )
                    )
                    connection.execute(
                        update(sector_regime_snapshots)
                        .where(
                            sector_regime_snapshots.c.sector_regime_snapshot_sha256
                            == incomplete_sha
                        )
                        .values(publication_state="PUBLISHED", published_at=TRUSTED_NOW)
                    )

        rollback_definition = SECTOR_REGIME_DEFINITION_V1.model_copy(
            update={"definition_id": f"phase7-rollback-{uuid4().hex}"}
        )

        def fail_assignment_persistence(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise RuntimeError("synthetic Sector/Regime assignment persistence failure")

        with monkeypatch.context() as patch_context:
            patch_context.setattr(
                sector_regime_module, "_assignment_values", fail_assignment_persistence
            )
            with pytest.raises(RuntimeError, match="assignment persistence"):
                build_sector_regime_snapshot(
                    engine=engine,
                    store=store,
                    ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
                    definition=rollback_definition,
                )
        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(sector_regime_snapshots)
                    .where(
                        sector_regime_snapshots.c.definition_id == rollback_definition.definition_id
                    )
                ).scalar_one()
                == 0
            )
            connection.execute(
                update(data_source_policy_versions)
                .where(
                    data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                    data_source_policy_versions.c.policy_version == policy_version,
                )
                .values(license_status="REVOKED")
            )
        with pytest.raises(SectorRegimeAuthorityError):
            build_sector_regime_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
                definition=SECTOR_REGIME_DEFINITION_V1,
            )
    finally:
        engine.dispose()


@pytest.mark.integration
def test_portfolio_genesis_successor_authority_and_atomic_publication(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _disposable_engine(monkeypatch)
    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "portfolio-artifacts")
    dates = (AS_OF, FUTURE_DATE)
    try:
        pin, policy_version = _persisted_dataset(
            engine,
            store,
            business_dates=dates,
            include_portfolio_rebalance_members=True,
        )
        universe_id = f"phase8-universe-{uuid4().hex}"
        authorities = []
        for business_date in dates:
            universe_definition = _definition(
                pin=pin,
                universe_id=universe_id,
                as_of_date=business_date,
                allowed_security_type_labels=("COMMON",),
            )
            universe = build_research_universe(
                engine=engine,
                store=store,
                definition=universe_definition,
            )
            assert universe.snapshot.included_count == 3
            input_pin = ResearchRunInputPin(
                research_run_id=uuid4(),
                pinned_dataset=pin,
                universe=UniverseRef(
                    universe_id=universe_definition.universe_id,
                    universe_version=universe_definition.universe_version,
                    as_of_date=business_date,
                    universe_sha256=universe.snapshot.universe_sha256,
                ),
                code_git_sha="3" * 40,
                research_config_version="phase8-input-v1",
                research_config_sha256="4" * 64,
            )
            pin_research_run(engine=engine, store=store, input_pin=input_pin)
            build_factor_snapshot(
                engine=engine,
                store=store,
                research_run_id=input_pin.research_run_id,
            )
            ranking = build_ranking_snapshot(
                engine=engine,
                store=store,
                research_run_id=input_pin.research_run_id,
            )
            sector = build_sector_regime_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
                definition=SECTOR_REGIME_DEFINITION_V1,
            )
            authorities.append((ranking.snapshot, sector.snapshot))

        definition = PortfolioDefinition(
            portfolio_id=f"phase8-{uuid4().hex}",
            portfolio_version="v1",
            top_k=2,
            initial_cash_krw=1_000_000,
            minimum_cash_reserve_krw=100,
            max_single_name_weight=ExactPortfolioRational(numerator=1, denominator=1),
            max_sector_weight=ExactPortfolioRational(numerator=1, denominator=1),
            max_turnover=ExactPortfolioRational(numerator=1, denominator=1),
        )
        first_ranking, first_sector = authorities[0]
        assert [
            (entry.rank, entry.short_code)
            for entry in sorted(first_ranking.entries, key=lambda item: item.rank)
        ] == [(1, "000001"), (2, "000002"), (3, "000003")]
        with pytest.raises(PortfolioAuthorityError):
            build_portfolio_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256="f" * 64,
                sector_regime_snapshot_sha256=first_sector.sector_regime_snapshot_sha256,
                definition=definition,
            )
        with pytest.raises(PortfolioAuthorityError):
            build_portfolio_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256=first_ranking.ranking_snapshot_sha256,
                sector_regime_snapshot_sha256="e" * 64,
                definition=definition,
            )
        genesis = build_portfolio_snapshot(
            engine=engine,
            store=store,
            ranking_snapshot_sha256=first_ranking.ranking_snapshot_sha256,
            sector_regime_snapshot_sha256=first_sector.sector_regime_snapshot_sha256,
            definition=definition,
        )
        assert genesis.reused is False
        assert genesis.snapshot.pretrade_equity_krw == 1_000_000
        assert [item.short_code for item in genesis.snapshot.holdings] == ["000001", "000002"]
        assert all(item.reference_price.close_krw == 100 for item in genesis.snapshot.holdings)
        assert all(item.target_quantity == 4_999 for item in genesis.snapshot.holdings)
        assert genesis.snapshot.ending_cash_krw == 200
        assert genesis.snapshot.result_grade == "BOUNDED_RESEARCH_PORTFOLIO"

        trading_definition = TradingCoreDefinition(
            trading_core_id=f"phase9-{uuid4().hex}",
            trading_core_version="v1",
            max_intent_count=10,
            max_order_quantity=10_000,
            max_order_reference_notional_krw=10_000_000,
            max_batch_reference_notional_krw=20_000_000,
            allowed_markets=(KrxMarket.KOSPI, KrxMarket.KOSDAQ),
        )
        trading_publication = build_trading_batch(
            engine=engine,
            store=store,
            portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
            definition=trading_definition,
        )
        assert trading_publication.reused is False
        assert trading_publication.batch.status == TradingBatchStatus.READY
        assert len(trading_publication.batch.intents) == 2
        assert len(trading_publication.batch.oms_orders) == 2
        assert all(
            item.portfolio_snapshot_sha256 == genesis.snapshot.portfolio_snapshot_sha256
            for item in trading_publication.batch.intents
        )
        assert all(
            item.portfolio_delta_sha256
            in {delta.delta_sha256 for delta in genesis.snapshot.rebalance_deltas}
            for item in trading_publication.batch.intents
        )
        trading_retry = build_trading_batch(
            engine=engine,
            store=store,
            portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
            definition=trading_definition,
        )
        assert trading_retry.reused is True
        assert trading_retry.batch.batch_sha256 == trading_publication.batch.batch_sha256
        with engine.begin() as connection:
            assert connection.execute(
                select(func.count())
                .select_from(trading_intents)
                .where(trading_intents.c.batch_sha256 == trading_publication.batch.batch_sha256)
            ).scalar_one() == len(trading_publication.batch.intents)
            assert connection.execute(
                select(func.count())
                .select_from(trading_risk_decisions)
                .where(
                    trading_risk_decisions.c.batch_sha256 == trading_publication.batch.batch_sha256
                )
            ).scalar_one() == len(trading_publication.batch.risk_decisions)
            assert connection.execute(
                select(func.count())
                .select_from(oms_orders)
                .where(oms_orders.c.batch_sha256 == trading_publication.batch.batch_sha256)
            ).scalar_one() == len(trading_publication.batch.oms_orders)
        with pytest.raises(TradingCoreAuthorityError):
            build_trading_batch(
                engine=engine,
                store=store,
                portfolio_snapshot_sha256="f" * 64,
                definition=trading_definition,
            )

        second_ready_definition = trading_definition.model_copy(
            update={"trading_core_version": "v1-ready-variant", "max_order_quantity": 9_999}
        )
        second_ready = build_trading_batch(
            engine=engine,
            store=store,
            portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
            definition=second_ready_definition,
        )
        assert second_ready.reused is False
        assert second_ready.batch.status == TradingBatchStatus.READY
        assert second_ready.batch.definition_sha256 != trading_publication.batch.definition_sha256
        assert second_ready.batch.batch_sha256 != trading_publication.batch.batch_sha256
        first_intent_shas = {item.intent_sha256 for item in trading_publication.batch.intents}
        assert {item.intent_sha256 for item in second_ready.batch.intents} == first_intent_shas
        first_decision_shas = {
            item.decision_sha256 for item in trading_publication.batch.risk_decisions
        }
        assert {item.decision_sha256 for item in second_ready.batch.risk_decisions} == (
            first_decision_shas
        )
        assert {item.order_sha256 for item in second_ready.batch.oms_orders}.isdisjoint(
            item.order_sha256 for item in trading_publication.batch.oms_orders
        )
        assert len(second_ready.batch.oms_orders) == len(second_ready.batch.intents)

        p10_orders = second_ready.batch.oms_orders
        accepted_order = next(order for order in p10_orders if order.short_code == "000001")
        unknown_order = next(order for order in p10_orders if order.short_code == "000002")
        p10_context = KISExecutionContext(
            paper_account_scope_id="00000000-0000-4000-8000-000000000010",
            trading_date_kst=P10_DATE,
        )

        def query_row(
            order,
            *,
            order_number: str,
            branch: str,
            order_time: str,
            filled: int,
        ) -> dict[str, str]:
            return {
                "ord_dt": P10_DATE.strftime("%Y%m%d"),
                "ord_gno_brno": branch,
                "odno": order_number,
                "orgn_odno": "",
                "ord_tmd": order_time,
                "pdno": order.short_code,
                "sll_buy_dvsn_cd": "02" if order.side.value == "BUY" else "01",
                "excg_id_dvsn_cd": "KRX",
                "ord_qty": str(order.requested_quantity),
                "ord_unpr": "100",
                "tot_ccld_qty": str(filled),
                "tot_ccld_amt": str(filled * 100),
                "rmn_qty": str(order.requested_quantity - filled),
                "rjct_qty": "0",
                "cncl_cfrm_qty": "0",
                "cncl_yn": "N",
                "avg_prvs": "100" if filled else "0",
            }

        fake_irrelevant_rows = tuple(
            {
                "ord_dt": P10_DATE.strftime("%Y%m%d"),
                "ord_gno_brno": "00999",
                "odno": f"FAKE-{index:02d}",
                "orgn_odno": "",
                "ord_tmd": "090000",
                "pdno": "999999",
                "sll_buy_dvsn_cd": "02",
                "excg_id_dvsn_cd": "KRX",
                "ord_qty": "1",
                "ord_unpr": "100",
                "tot_ccld_qty": "0",
                "tot_ccld_amt": "0",
                "rmn_qty": "1",
                "rjct_qty": "0",
                "cncl_cfrm_qty": "0",
                "cncl_yn": "N",
                "avg_prvs": "0",
            }
            for index in range(15)
        )
        accepted_transport = FakeKISPaperTransport(
            buy_preflight_response={
                "rt_cd": "0",
                "output": {"nrcvb_buy_amt": str(accepted_order.reference_notional_krw)},
            },
            submission_response={
                "rt_cd": "0",
                "output": {
                    "KRX_FWDG_ORD_ORGNO": "00301",
                    "ODNO": "P10-ACCEPTED-1",
                    "ORD_TMD": "090101",
                },
            },
        )
        accepted_service = KISPaperExecutionService(
            engine=engine,
            store=store,
            transport=accepted_transport,
        )
        accepted_result = accepted_service.submit_order(
            order_sha256=accepted_order.order_sha256,
            limit_price_krw=100,
            context=p10_context,
        )
        assert accepted_result.disposition.value == "ACCEPTED"
        assert accepted_transport.submit_calls == 1
        accepted_query_transport = FakeKISPaperTransport(
            query_pages=(
                KISOrderQueryPage(output1=fake_irrelevant_rows),
                KISOrderQueryPage(
                    output1=(
                        query_row(
                            accepted_order,
                            order_number="P10-ACCEPTED-1",
                            branch="00301",
                            order_time="090101",
                            filled=1,
                        ),
                    )
                ),
            )
        )
        unrelated_projection_before = load_oms_projection(
            engine=engine, order_sha256=unknown_order.order_sha256
        )
        with engine.connect() as connection:
            unrelated_event_count_before = connection.execute(
                select(func.count())
                .select_from(oms_events)
                .where(oms_events.c.order_sha256 == unknown_order.order_sha256)
            ).scalar_one()
        zero_match_transport = FakeKISPaperTransport(
            query_pages=(KISOrderQueryPage(output1=fake_irrelevant_rows),)
        )
        zero_match_reconciliation = KISPaperExecutionService(
            engine=engine,
            store=store,
            transport=zero_match_transport,
        ).reconcile_order(order_sha256=accepted_order.order_sha256)
        assert zero_match_reconciliation.correlation is not None
        assert zero_match_reconciliation.correlation.snapshot is None
        assert zero_match_reconciliation.reason_code == "UNKNOWN_ZERO_EXACT_MATCH"
        zero_match_findings = zero_match_reconciliation.reconciliation.reconciliation.findings
        assert [(item.finding_type.value, item.order_sha256) for item in zero_match_findings] == [
            ("EXTERNAL_MISSING", accepted_order.order_sha256)
        ]
        assert load_oms_projection(engine=engine, order_sha256=unknown_order.order_sha256) == (
            unrelated_projection_before
        )
        with engine.connect() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(oms_events)
                    .where(oms_events.c.order_sha256 == unknown_order.order_sha256)
                ).scalar_one()
                == unrelated_event_count_before
            )
        assert zero_match_transport.query_calls == 1

        accepted_reconciliation = KISPaperExecutionService(
            engine=engine,
            store=store,
            transport=accepted_query_transport,
        ).reconcile_order(order_sha256=accepted_order.order_sha256)
        assert accepted_reconciliation.correlation is not None
        assert accepted_reconciliation.correlation.page_count == 2
        assert accepted_reconciliation.projection.state == OMSState.PARTIALLY_FILLED
        accepted_findings = accepted_reconciliation.reconciliation.reconciliation.findings
        accepted_reconciliation_run = accepted_reconciliation.reconciliation.reconciliation
        assert [(item.finding_type.value, item.order_sha256) for item in accepted_findings] == [
            ("MATCHED", accepted_order.order_sha256)
        ]
        assert load_oms_projection(engine=engine, order_sha256=unknown_order.order_sha256) == (
            unrelated_projection_before
        )
        with engine.connect() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(oms_events)
                    .where(oms_events.c.order_sha256 == unknown_order.order_sha256)
                ).scalar_one()
                == unrelated_event_count_before
            )
            accepted_reconciliation_input = json.loads(
                bytes(
                    connection.execute(
                        select(reconciliation_runs.c.canonical_input).where(
                            reconciliation_runs.c.reconciliation_run_sha256
                            == accepted_reconciliation_run.reconciliation_run_sha256
                        )
                    ).scalar_one()
                )
            )
        assert [item[0] for item in accepted_reconciliation_input["local_order_states"]] == [
            accepted_order.order_sha256
        ]
        assert [
            item["order_correlation_key"]
            for item in accepted_reconciliation_input["external_snapshots"]
        ] == [accepted_order.order_sha256]
        assert accepted_query_transport.query_calls == 2

        accepted_restart_transport = FakeKISPaperTransport()
        with pytest.raises(KISPaperAttemptAlreadyConsumedError):
            KISPaperExecutionService(
                engine=engine,
                store=store,
                transport=accepted_restart_transport,
            ).submit_order(
                order_sha256=accepted_order.order_sha256,
                limit_price_krw=100,
                context=p10_context,
            )
        assert accepted_restart_transport.submit_calls == 0
        assert accepted_restart_transport.token_calls == 0
        assert accepted_restart_transport.buy_preflight_calls == 0

        unknown_transport = FakeKISPaperTransport(
            buy_preflight_response={
                "rt_cd": "0",
                "output": {"nrcvb_buy_amt": str(unknown_order.reference_notional_krw)},
            },
            submission_error=TimeoutError("synthetic timeout"),
        )
        p10_submission_time = datetime(2026, 9, 25, 0, 1, tzinfo=UTC)
        unknown_service = KISPaperExecutionService(
            engine=engine,
            store=store,
            transport=unknown_transport,
            clock=lambda: p10_submission_time,
        )
        unknown_result = unknown_service.submit_order(
            order_sha256=unknown_order.order_sha256,
            limit_price_krw=100,
            context=p10_context,
        )
        assert unknown_result.disposition.value == "UNKNOWN"
        assert unknown_transport.submit_calls == 1
        unknown_query_transport = FakeKISPaperTransport(
            query_pages=(
                KISOrderQueryPage(
                    output1=(
                        query_row(
                            unknown_order,
                            order_number="P10-UNKNOWN-2",
                            branch="00302",
                            order_time="090202",
                            filled=2,
                        ),
                    )
                ),
            )
        )
        unknown_reconciliation = KISPaperExecutionService(
            engine=engine,
            store=store,
            transport=unknown_query_transport,
        ).reconcile_order(order_sha256=unknown_order.order_sha256)
        assert unknown_reconciliation.projection.state == OMSState.PARTIALLY_FILLED
        assert any(
            finding.finding_type.value == "UNKNOWN_RESOLVED"
            and finding.order_sha256 == unknown_order.order_sha256
            for finding in unknown_reconciliation.reconciliation.reconciliation.findings
        )
        assert any(
            event.event_type == OMSEventType.RECONCILIATION_RESOLVED
            for event in unknown_reconciliation.projection.events
        )
        assert unknown_query_transport.query_calls == 1
        unknown_restart_transport = FakeKISPaperTransport()
        with pytest.raises(KISPaperAttemptAlreadyConsumedError):
            KISPaperExecutionService(
                engine=engine,
                store=store,
                transport=unknown_restart_transport,
            ).submit_order(
                order_sha256=unknown_order.order_sha256,
                limit_price_krw=100,
                context=p10_context,
            )
        assert unknown_restart_transport.submit_calls == 0

        accepted_attempt = load_submission_attempt(
            engine=engine, oms_order_sha256=accepted_order.order_sha256
        )
        assert accepted_attempt is not None
        invalid_attempt_values = accepted_attempt.model_dump(
            mode="python", exclude={"attempt_sha256"}
        )
        invalid_attempt_values["oms_order_sha256"] = "f" * 64
        invalid_attempt = KISPaperSubmissionAttempt.model_validate(
            {
                **invalid_attempt_values,
                "attempt_sha256": canonical_sha256(invalid_attempt_values),
            }
        )
        with pytest.raises(DBAPIError):
            persist_submission_attempt(engine=engine, attempt=invalid_attempt)
        with engine.connect() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(kis_paper_submission_attempts)
                    .where(
                        kis_paper_submission_attempts.c.attempt_sha256
                        == invalid_attempt.attempt_sha256
                    )
                ).scalar_one()
                == 0
            )

        with engine.begin() as connection:
            for order in (accepted_order, unknown_order):
                assert (
                    connection.execute(
                        select(func.count())
                        .select_from(kis_paper_submission_attempts)
                        .where(
                            kis_paper_submission_attempts.c.oms_order_sha256 == order.order_sha256
                        )
                    ).scalar_one()
                    == 1
                )
            accepted_attempt = load_submission_attempt(
                engine=engine, oms_order_sha256=accepted_order.order_sha256
            )
            assert accepted_attempt is not None
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(kis_paper_broker_order_references)
                    .where(
                        kis_paper_broker_order_references.c.attempt_sha256
                        == accepted_attempt.attempt_sha256
                    )
                ).scalar_one()
                == 1
            )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(kis_paper_submission_attempts)
                        .where(
                            kis_paper_submission_attempts.c.attempt_sha256
                            == accepted_attempt.attempt_sha256
                        )
                        .values(paper_account_scope_id="mutated-scope")
                    )
            accepted_reference = accepted_result.broker_order_reference
            assert accepted_reference is not None
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(kis_paper_broker_order_references)
                        .where(
                            kis_paper_broker_order_references.c.broker_order_reference_sha256
                            == accepted_reference.broker_order_reference_sha256
                        )
                        .values(paper_account_scope_id="mutated-scope")
                    )

        risk_blocked_definition = trading_definition.model_copy(
            update={
                "trading_core_version": "v1-quantity-blocked",
                "max_order_quantity": 1,
            }
        )
        risk_blocked = build_trading_batch(
            engine=engine,
            store=store,
            portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
            definition=risk_blocked_definition,
        )
        assert risk_blocked.batch.status == TradingBatchStatus.RISK_BLOCKED
        assert risk_blocked.batch.oms_orders == ()
        assert risk_blocked.batch.batch_sha256 != trading_publication.batch.batch_sha256
        assert risk_blocked.batch.batch_sha256 != second_ready.batch.batch_sha256
        assert {item.intent_sha256 for item in risk_blocked.batch.intents} == first_intent_shas
        with engine.begin() as connection:
            for batch in (
                trading_publication.batch,
                second_ready.batch,
                risk_blocked.batch,
            ):
                assert connection.execute(
                    select(func.count())
                    .select_from(trading_intents)
                    .where(trading_intents.c.batch_sha256 == batch.batch_sha256)
                ).scalar_one() == len(batch.intents)
                assert connection.execute(
                    select(func.count())
                    .select_from(trading_risk_decisions)
                    .where(trading_risk_decisions.c.batch_sha256 == batch.batch_sha256)
                ).scalar_one() == len(batch.risk_decisions)
                assert connection.execute(
                    select(func.count())
                    .select_from(oms_orders)
                    .where(oms_orders.c.batch_sha256 == batch.batch_sha256)
                ).scalar_one() == len(batch.oms_orders)
            for decision_sha256 in first_decision_shas:
                assert (
                    connection.execute(
                        select(func.count())
                        .select_from(trading_risk_decisions)
                        .where(trading_risk_decisions.c.decision_sha256 == decision_sha256)
                    ).scalar_one()
                    == 2
                )

            exact_intent_row = dict(
                connection.execute(
                    select(trading_intents)
                    .where(trading_intents.c.batch_sha256 == trading_publication.batch.batch_sha256)
                    .limit(1)
                )
                .mappings()
                .one()
            )
            exact_intent_row["batch_sha256"] = "b" * 64
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(insert(trading_intents).values(exact_intent_row))

            exact_risk_row = dict(
                connection.execute(
                    select(trading_risk_decisions)
                    .where(
                        trading_risk_decisions.c.batch_sha256
                        == trading_publication.batch.batch_sha256
                    )
                    .limit(1)
                )
                .mappings()
                .one()
            )
            exact_risk_row["decision_sha256"] = "e" * 64
            exact_risk_row["batch_sha256"] = "f" * 64
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(insert(trading_risk_decisions).values(exact_risk_row))

            exact_order_row = dict(
                connection.execute(
                    select(oms_orders).where(
                        oms_orders.c.order_sha256
                        == trading_publication.batch.oms_orders[0].order_sha256
                    )
                )
                .mappings()
                .one()
            )
            exact_order_row["order_sha256"] = "d" * 64
            exact_order_row["batch_sha256"] = "c" * 64
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(insert(oms_orders).values(exact_order_row))

        first_order, second_order = trading_publication.batch.oms_orders
        start = append_execution_observation(
            engine=engine,
            order_sha256=first_order.order_sha256,
            observation=NormalizedExecutionObservation(
                source_system="SYNTHETIC_TEST",
                source_event_id="submit-1",
                event_type=OMSEventType.SUBMISSION_STARTED,
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
            ),
        )
        assert start.projection.state == OMSState.SUBMITTING
        ack_observation = NormalizedExecutionObservation(
            source_system="SYNTHETIC_TEST",
            source_event_id="ack-1",
            event_type=OMSEventType.ACKNOWLEDGED,
            cumulative_filled_quantity=0,
            cumulative_fill_notional_krw=0,
        )
        ack = append_execution_observation(
            engine=engine, order_sha256=first_order.order_sha256, observation=ack_observation
        )
        assert ack.projection.state == OMSState.ACKNOWLEDGED
        duplicate_ack = append_execution_observation(
            engine=engine, order_sha256=first_order.order_sha256, observation=ack_observation
        )
        assert duplicate_ack.reused is True
        with pytest.raises(OMSDuplicateConflictError):
            append_execution_observation(
                engine=engine,
                order_sha256=first_order.order_sha256,
                observation=ack_observation.model_copy(
                    update={"source_system": "OTHER_SYNTHETIC_SOURCE"}
                ),
            )
        partial_observation = NormalizedExecutionObservation(
            source_system="SYNTHETIC_TEST",
            source_event_id="fill-1",
            event_type=OMSEventType.FILL_UPDATE,
            cumulative_filled_quantity=1,
            cumulative_fill_notional_krw=100,
        )
        partial = append_execution_observation(
            engine=engine,
            order_sha256=first_order.order_sha256,
            observation=partial_observation,
        )
        assert partial.projection.state == OMSState.PARTIALLY_FILLED
        assert load_oms_projection(engine=engine, order_sha256=first_order.order_sha256) == (
            partial.projection
        )
        append_execution_observation(
            engine=engine,
            order_sha256=second_order.order_sha256,
            observation=NormalizedExecutionObservation(
                source_system="SYNTHETIC_TEST",
                source_event_id="submit-2",
                event_type=OMSEventType.SUBMISSION_STARTED,
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
            ),
        )
        unknown = append_execution_observation(
            engine=engine,
            order_sha256=second_order.order_sha256,
            observation=NormalizedExecutionObservation(
                source_system="SYNTHETIC_TEST",
                source_event_id="ambiguous-2",
                event_type=OMSEventType.SUBMISSION_UNKNOWN,
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
            ),
        )
        assert unknown.projection.state == OMSState.UNKNOWN
        assert load_oms_projection(engine=engine, order_sha256=second_order.order_sha256) == (
            unknown.projection
        )
        with pytest.raises(OMSStateError):
            append_execution_observation(
                engine=engine,
                order_sha256=second_order.order_sha256,
                observation=NormalizedExecutionObservation(
                    source_system="SYNTHETIC_TEST",
                    source_event_id="automatic-retry",
                    event_type=OMSEventType.SUBMISSION_STARTED,
                    cumulative_filled_quantity=0,
                    cumulative_fill_notional_krw=0,
                ),
            )
        reconciliation_inputs = (
            NormalizedExternalOrderSnapshot(
                order_correlation_key=first_order.order_sha256,
                external_order_id="synthetic-external-1",
                state=OMSState.PARTIALLY_FILLED,
                requested_quantity=first_order.requested_quantity,
                cumulative_filled_quantity=1,
                cumulative_fill_notional_krw=100,
            ),
            NormalizedExternalOrderSnapshot(
                order_correlation_key=second_order.order_sha256,
                external_order_id="synthetic-external-2",
                state=OMSState.ACKNOWLEDGED,
                requested_quantity=second_order.requested_quantity,
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
            ),
            NormalizedExternalOrderSnapshot(
                order_correlation_key="orphan-correlation-key",
                external_order_id="synthetic-orphan",
                state=OMSState.ACKNOWLEDGED,
                requested_quantity=1,
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
            ),
        )
        scoped_reconciliation = reconcile_persisted_orders(
            engine=engine,
            external_snapshots=(reconciliation_inputs[0],),
            order_sha256s=(first_order.order_sha256,),
        )
        assert [
            (item.finding_type.value, item.order_sha256)
            for item in scoped_reconciliation.reconciliation.findings
        ] == [("MATCHED", first_order.order_sha256)]
        with engine.connect() as connection:
            scoped_reconciliation_input = json.loads(
                bytes(
                    connection.execute(
                        select(reconciliation_runs.c.canonical_input).where(
                            reconciliation_runs.c.reconciliation_run_sha256
                            == scoped_reconciliation.reconciliation.reconciliation_run_sha256
                        )
                    ).scalar_one()
                )
            )
        assert [item[0] for item in scoped_reconciliation_input["local_order_states"]] == [
            first_order.order_sha256
        ]
        assert [
            item["order_correlation_key"]
            for item in scoped_reconciliation_input["external_snapshots"]
        ] == [first_order.order_sha256]
        assert canonical_sha256(scoped_reconciliation_input) == (
            scoped_reconciliation.reconciliation.reconciliation_input_sha256
        )
        scoped_orphan_reconciliation = reconcile_persisted_orders(
            engine=engine,
            external_snapshots=(reconciliation_inputs[0], reconciliation_inputs[2]),
            order_sha256s=(first_order.order_sha256,),
            allow_external_orphans=True,
        )
        assert {
            item.finding_type.value for item in scoped_orphan_reconciliation.reconciliation.findings
        } == {"MATCHED", "EXTERNAL_ORPHAN"}
        with pytest.raises(ValueError, match="lowercase SHA-256"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(),
                order_sha256s=("malformed",),
            )
        with pytest.raises(ValueError, match="duplicate"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(),
                order_sha256s=(first_order.order_sha256, first_order.order_sha256),
            )
        with pytest.raises(TradingCoreNotFoundError, match="not persisted"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(),
                order_sha256s=("f" * 64,),
            )
        with pytest.raises(ValueError, match="outside the requested"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(reconciliation_inputs[0],),
                order_sha256s=(second_order.order_sha256,),
            )
        with pytest.raises(ValueError, match="out-of-scope persisted OMS order"):
            reconcile_persisted_orders(
                engine=engine,
                external_snapshots=(reconciliation_inputs[0], reconciliation_inputs[1]),
                order_sha256s=(first_order.order_sha256,),
                allow_external_orphans=True,
            )

        reconciliation = reconcile_persisted_orders(
            engine=engine, external_snapshots=reconciliation_inputs
        )
        reconciliation_kinds = {
            item.finding_type for item in reconciliation.reconciliation.findings
        }
        assert "MATCHED" in {item.value for item in reconciliation_kinds}
        assert "UNKNOWN_RESOLVED" in {item.value for item in reconciliation_kinds}
        assert "EXTERNAL_ORPHAN" in {item.value for item in reconciliation_kinds}
        assert load_oms_projection(engine=engine, order_sha256=second_order.order_sha256).state == (
            OMSState.ACKNOWLEDGED
        )
        repeated_reconciliation = reconcile_persisted_orders(
            engine=engine, external_snapshots=reconciliation_inputs
        )
        assert repeated_reconciliation.reused is False
        stable_reconciliation = reconcile_persisted_orders(
            engine=engine, external_snapshots=reconciliation_inputs
        )
        assert stable_reconciliation.reused is True
        filled = append_execution_observation(
            engine=engine,
            order_sha256=first_order.order_sha256,
            observation=NormalizedExecutionObservation(
                source_system="SYNTHETIC_TEST",
                source_event_id="fill-complete-1",
                event_type=OMSEventType.FILL_UPDATE,
                cumulative_filled_quantity=first_order.requested_quantity,
                cumulative_fill_notional_krw=first_order.requested_quantity * 100,
            ),
        )
        assert filled.projection.state == OMSState.FILLED
        assert load_oms_projection(engine=engine, order_sha256=first_order.order_sha256) == (
            filled.projection
        )

        rollback_definition = trading_definition.model_copy(
            update={"trading_core_version": "v1-rollback"}
        )

        def fail_after_batch_insert(_batch):
            raise RuntimeError("synthetic Trading batch publication failure")

        from core.trading import service as trading_service

        with monkeypatch.context() as patch_context:
            patch_context.setattr(trading_service, "_batch_rows", fail_after_batch_insert)
            with pytest.raises(RuntimeError, match="Trading batch publication"):
                build_trading_batch(
                    engine=engine,
                    store=store,
                    portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
                    definition=rollback_definition,
                )
        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(trading_batches)
                    .where(
                        trading_batches.c.definition_sha256 == rollback_definition.definition_sha256
                    )
                ).scalar_one()
                == 0
            )
            blocked_order_count = connection.execute(
                select(func.count())
                .select_from(oms_orders)
                .where(oms_orders.c.batch_sha256 == risk_blocked.batch.batch_sha256)
            ).scalar_one()
            assert blocked_order_count == 0
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(trading_batches)
                        .where(
                            trading_batches.c.batch_sha256 == trading_publication.batch.batch_sha256
                        )
                        .values(status="RISK_BLOCKED")
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(oms_events)
                        .where(oms_events.c.order_sha256 == first_order.order_sha256)
                        .values(event_sha256="0" * 64)
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        update(reconciliation_runs)
                        .where(
                            reconciliation_runs.c.reconciliation_run_sha256
                            == reconciliation.reconciliation.reconciliation_run_sha256
                        )
                        .values(finding_count=0)
                    )

        retry = build_portfolio_snapshot(
            engine=engine,
            store=store,
            ranking_snapshot_sha256=first_ranking.ranking_snapshot_sha256,
            sector_regime_snapshot_sha256=first_sector.sector_regime_snapshot_sha256,
            definition=definition,
        )
        assert retry.reused is True
        assert (
            retry.snapshot.portfolio_snapshot_sha256 == genesis.snapshot.portfolio_snapshot_sha256
        )

        conflicting_definition = definition.model_copy(update={"minimum_cash_reserve_krw": 200})
        with pytest.raises(PortfolioConflictError):
            build_portfolio_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256=first_ranking.ranking_snapshot_sha256,
                sector_regime_snapshot_sha256=first_sector.sector_regime_snapshot_sha256,
                definition=conflicting_definition,
            )

        with pytest.raises(PortfolioAuthorityError):
            build_portfolio_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256=first_ranking.ranking_snapshot_sha256,
                sector_regime_snapshot_sha256=authorities[1][1].sector_regime_snapshot_sha256,
                definition=definition,
            )
        retry_after_unrelated_bad_portfolio = build_trading_batch(
            engine=engine,
            store=store,
            portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
            definition=trading_definition,
        )
        assert retry_after_unrelated_bad_portfolio.reused is True
        assert (
            retry_after_unrelated_bad_portfolio.batch.batch_sha256
            == trading_publication.batch.batch_sha256
        )

        second_ranking, second_sector = authorities[1]
        assert [
            (entry.rank, entry.short_code)
            for entry in sorted(second_ranking.entries, key=lambda item: item.rank)
        ] == [(1, "000002"), (2, "000003"), (3, "000001")]
        successor = build_portfolio_snapshot(
            engine=engine,
            store=store,
            ranking_snapshot_sha256=second_ranking.ranking_snapshot_sha256,
            sector_regime_snapshot_sha256=second_sector.sector_regime_snapshot_sha256,
            definition=definition,
            previous_portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
        )
        assert successor.snapshot.pretrade_equity_krw == 1_049_990
        assert successor.snapshot.previous_cash_krw == genesis.snapshot.ending_cash_krw == 200
        assert (
            successor.snapshot.previous_portfolio_snapshot_sha256
            == genesis.snapshot.portfolio_snapshot_sha256
        )
        assert [item.short_code for item in successor.snapshot.holdings] == ["000002", "000003"]
        assert all(item.reference_price.close_krw == 105 for item in successor.snapshot.holdings)
        assert all(
            item.reference_price.requested_date == FUTURE_DATE
            for item in successor.snapshot.holdings
        )
        assert all(
            item.reference_price.close_krw == 105
            and item.reference_price.requested_date == FUTURE_DATE
            for item in successor.snapshot.rebalance_deltas
        )
        assert all(item.target_quantity == 4_999 for item in successor.snapshot.holdings)
        assert [
            (item.short_code, item.current_quantity, item.target_quantity, item.quantity_delta)
            for item in successor.snapshot.rebalance_deltas
        ] == [
            ("000001", 4_999, 0, -4_999),
            ("000002", 4_999, 4_999, 0),
            ("000003", 0, 4_999, 4_999),
        ]
        assert successor.snapshot.ending_cash_krw == 200
        assert successor.snapshot.result_grade == "BOUNDED_RESEARCH_PORTFOLIO"

        with engine.begin() as connection:
            snapshot_sha = genesis.snapshot.portfolio_snapshot_sha256
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(portfolio_snapshots)
                    .where(portfolio_snapshots.c.portfolio_snapshot_sha256 == snapshot_sha)
                ).scalar_one()
                == 1
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(portfolio_holdings)
                    .where(portfolio_holdings.c.portfolio_snapshot_sha256 == snapshot_sha)
                ).scalar_one()
                == 2
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(portfolio_rebalance_deltas)
                    .where(portfolio_rebalance_deltas.c.portfolio_snapshot_sha256 == snapshot_sha)
                ).scalar_one()
                == 2
            )
            successor_sha = successor.snapshot.portfolio_snapshot_sha256
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(portfolio_snapshots)
                    .where(portfolio_snapshots.c.portfolio_snapshot_sha256 == successor_sha)
                ).scalar_one()
                == 1
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(portfolio_holdings)
                    .where(portfolio_holdings.c.portfolio_snapshot_sha256 == successor_sha)
                ).scalar_one()
                == 2
            )
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(portfolio_rebalance_deltas)
                    .where(portfolio_rebalance_deltas.c.portfolio_snapshot_sha256 == successor_sha)
                ).scalar_one()
                == 3
            )
            persisted_deltas = (
                connection.execute(
                    select(portfolio_rebalance_deltas)
                    .where(
                        portfolio_rebalance_deltas.c.portfolio_snapshot_sha256
                        == successor.snapshot.portfolio_snapshot_sha256
                    )
                    .order_by(
                        portfolio_rebalance_deltas.c.market,
                        portfolio_rebalance_deltas.c.short_code,
                    )
                )
                .mappings()
                .all()
            )
            assert len(persisted_deltas) == 3
            delta_rows = {row["short_code"]: row for row in persisted_deltas}
            removed = delta_rows["000001"]
            assert str(removed["current_quantity"]) == "4999"
            assert str(removed["target_quantity"]) == "0"
            assert str(removed["quantity_delta"]) == "-4999"
            assert (
                removed["previous_portfolio_snapshot_sha256"]
                == genesis.snapshot.portfolio_snapshot_sha256
            )

            added = delta_rows["000003"]
            assert str(added["current_quantity"]) == "0"
            assert str(added["target_quantity"]) == "4999"
            assert str(added["quantity_delta"]) == "4999"
            assert added["previous_portfolio_snapshot_sha256"] is None

            unchanged = delta_rows["000002"]
            assert str(unchanged["current_quantity"]) == "4999"
            assert str(unchanged["target_quantity"]) == "4999"
            assert str(unchanged["quantity_delta"]) == "0"
            assert (
                unchanged["previous_portfolio_snapshot_sha256"]
                == genesis.snapshot.portfolio_snapshot_sha256
            )
            for table, values in (
                (portfolio_snapshots, {"portfolio_version": "mutated"}),
                (portfolio_holdings, {"source_sector_label": "mutated"}),
                (portfolio_rebalance_deltas, {"quantity_delta": "1"}),
            ):
                with pytest.raises(DBAPIError):
                    with connection.begin_nested():
                        connection.execute(
                            update(table)
                            .where(table.c.portfolio_snapshot_sha256 == snapshot_sha)
                            .values(**values)
                        )

            partial_sha = canonical_sha256(("phase8-incomplete", uuid4()))
            partial_values = portfolio_module._snapshot_values(genesis.snapshot)
            partial_values.update(
                {
                    "portfolio_snapshot_sha256": partial_sha,
                    "portfolio_id": f"incomplete-{uuid4().hex}",
                }
            )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        insert(portfolio_snapshots).values(
                            **partial_values,
                            publication_state="DRAFT",
                            created_at=TRUSTED_NOW,
                            published_at=None,
                        )
                    )
                    connection.execute(
                        update(portfolio_snapshots)
                        .where(portfolio_snapshots.c.portfolio_snapshot_sha256 == partial_sha)
                        .values(publication_state="PUBLISHED", published_at=TRUSTED_NOW)
                    )

        rollback_definition = definition.model_copy(
            update={"portfolio_id": f"phase8-rollback-{uuid4().hex}"}
        )

        def fail_holding_persistence(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise RuntimeError("synthetic Portfolio holding persistence failure")

        with monkeypatch.context() as patch_context:
            patch_context.setattr(portfolio_module, "_holding_values", fail_holding_persistence)
            with pytest.raises(RuntimeError, match="holding persistence"):
                build_portfolio_snapshot(
                    engine=engine,
                    store=store,
                    ranking_snapshot_sha256=first_ranking.ranking_snapshot_sha256,
                    sector_regime_snapshot_sha256=first_sector.sector_regime_snapshot_sha256,
                    definition=rollback_definition,
                )
        with engine.begin() as connection:
            assert (
                connection.execute(
                    select(func.count())
                    .select_from(portfolio_snapshots)
                    .where(portfolio_snapshots.c.portfolio_id == rollback_definition.portfolio_id)
                ).scalar_one()
                == 0
            )
            connection.execute(
                update(data_source_policy_versions)
                .where(
                    data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                    data_source_policy_versions.c.policy_version == policy_version,
                )
                .values(license_status="REVOKED")
            )
        with pytest.raises(PortfolioAuthorityError):
            build_portfolio_snapshot(
                engine=engine,
                store=store,
                ranking_snapshot_sha256=first_ranking.ranking_snapshot_sha256,
                sector_regime_snapshot_sha256=first_sector.sector_regime_snapshot_sha256,
                definition=definition,
            )
        with pytest.raises(TradingCoreAuthorityError):
            build_trading_batch(
                engine=engine,
                store=store,
                portfolio_snapshot_sha256=genesis.snapshot.portfolio_snapshot_sha256,
                definition=trading_definition,
            )
        rights_revoked_transport = FakeKISPaperTransport(
            buy_preflight_response={
                "rt_cd": "0",
                "output": {"nrcvb_buy_amt": str(first_order.reference_notional_krw)},
            },
            submission_response={
                "rt_cd": "0",
                "output": {
                    "KRX_FWDG_ORD_ORGNO": "00303",
                    "ODNO": "MUST-NOT-SUBMIT",
                    "ORD_TMD": "090303",
                },
            },
        )
        with pytest.raises(TradingCoreAuthorityError):
            KISPaperExecutionService(
                engine=engine,
                store=store,
                transport=rights_revoked_transport,
            ).submit_order(
                order_sha256=first_order.order_sha256,
                limit_price_krw=100,
                context=KISExecutionContext(
                    paper_account_scope_id="00000000-0000-4000-8000-000000000011",
                    trading_date_kst=P10_DATE,
                ),
            )
        assert rights_revoked_transport.token_calls == 0
        assert rights_revoked_transport.buy_preflight_calls == 0
        assert rights_revoked_transport.submit_calls == 0
    finally:
        engine.dispose()


@pytest.mark.integration
def test_phase11b1_research_api_reads_real_postgres_publications_with_exactness_and_rights(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _disposable_engine(monkeypatch)
    from core.read_models import research as research_read_model
    from services.api import main as api_main

    monkeypatch.setattr("core.market_data.capture._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.validation._utc_now", lambda: TRUSTED_NOW)
    monkeypatch.setattr("core.market_data.dataset_publisher._utc_now", lambda: TRUSTED_NOW)
    store = TemporaryLocalArtifactStore(tmp_path / "phase11b1-research-api-artifacts")
    try:
        pin, policy_version = _persisted_dataset(
            engine,
            store,
            include_research_ranking_tie_members=True,
        )
        universe_definition = _definition(
            pin=pin,
            universe_id=f"phase11b1-api-{uuid4().hex}",
            allowed_security_type_labels=("COMMON",),
        )
        universe_publication = build_research_universe(
            engine=engine,
            store=store,
            definition=universe_definition,
        )
        input_pin = ResearchRunInputPin(
            research_run_id=uuid4(),
            pinned_dataset=pin,
            universe=UniverseRef(
                universe_id=universe_definition.universe_id,
                universe_version=universe_definition.universe_version,
                as_of_date=AS_OF,
                universe_sha256=universe_publication.snapshot.universe_sha256,
            ),
            code_git_sha="3" * 40,
            research_config_version="phase11b1-read-api-v1",
            research_config_sha256="4" * 64,
        )
        pin_research_run(engine=engine, store=store, input_pin=input_pin)
        factor_publication = build_factor_snapshot(
            engine=engine,
            store=store,
            research_run_id=input_pin.research_run_id,
        )
        ranking_definition = RANKING_DEFINITION_V1.model_copy(
            update={"ranking_id": f"phase11b1-api-{uuid4().hex}"}
        )
        ranking_publication = build_ranking_snapshot(
            engine=engine,
            store=store,
            research_run_id=input_pin.research_run_id,
            ranking_definition=ranking_definition,
        )
        universe_sha = universe_publication.snapshot.universe_sha256
        ranking_sha = ranking_publication.snapshot.ranking_snapshot_sha256
        factor_sha = factor_publication.snapshot.factor_snapshot_sha256
        assert ranking_publication.snapshot.factor_snapshot_sha256 == factor_sha
        assert [
            (entry.rank, entry.short_code)
            for entry in sorted(
                ranking_publication.snapshot.entries,
                key=lambda item: (item.rank, item.market.value, item.short_code),
            )
        ] == [(1, "000001"), (1, "000002"), (3, "000003")]

        with engine.begin() as connection:
            persisted_ranks = connection.execute(
                select(
                    ranking_entries.c.rank,
                    ranking_entries.c.short_code,
                )
                .where(ranking_entries.c.ranking_snapshot_sha256 == ranking_sha)
                .order_by(
                    ranking_entries.c.rank,
                    ranking_entries.c.market,
                    ranking_entries.c.short_code,
                )
            ).all()
        assert [(rank, code) for rank, code in persisted_ranks] == [
            (1, "000001"),
            (1, "000002"),
            (3, "000003"),
        ]

        read_only_probes: list[tuple[str, str, object, bool]] = []
        rejected_write: list[bool] = []

        def instrument_read(name: str, reader: Any) -> Any:
            def instrumented(session: Session, *args: Any, **kwargs: Any) -> Any:
                assert isinstance(session, Session)
                try:
                    result = reader(session, *args, **kwargs)
                    if name == "get_universe_history" and not rejected_write:
                        with pytest.raises(DBAPIError):
                            with session.begin_nested():
                                session.execute(
                                    update(universe_snapshots)
                                    .where(universe_snapshots.c.universe_sha256 == universe_sha)
                                    .values(publication_state="DRAFT")
                                )
                        rejected_write.append(True)
                    return result
                finally:
                    transaction_mode = str(
                        session.execute(text("SHOW transaction_read_only")).scalar_one()
                    )
                    assigned_transaction_id = session.execute(
                        text("SELECT txid_current_if_assigned()")
                    ).scalar_one()
                    read_only_probes.append((name, transaction_mode, assigned_transaction_id, True))

            return instrumented

        read_names = (
            "get_universe_history",
            "get_universe_detail",
            "get_universe_memberships",
            "get_ranking_history",
            "get_ranking_detail",
            "get_ranking_entries",
        )
        for name in read_names:
            monkeypatch.setattr(
                api_main,
                name,
                instrument_read(name, getattr(research_read_model, name)),
            )

        app = create_app(Settings())
        assert app.dependency_overrides == {}
        with TestClient(app, client=("127.0.0.1", 43121)) as client:
            universe_history = client.get(
                "/api/v1/research/universes",
                params={"limit": 50, "universe_id": universe_definition.universe_id},
            )
            assert universe_history.status_code == 200
            history_items = universe_history.json()["items"]
            assert [item["snapshot_sha256"] for item in history_items] == [universe_sha]
            assert history_items[0]["bounded_grade"] == "NOT_BACKTEST_GRADE"

            universe_detail = client.get(f"/api/v1/research/universes/{universe_sha}")
            assert universe_detail.status_code == 200
            universe_metadata = universe_detail.json()
            assert universe_metadata["snapshot_sha256"] == universe_sha
            assert universe_metadata["source_dataset_id"] == pin.dataset.dataset_id
            assert universe_metadata["source_manifest_sha256"] == pin.manifest_sha256
            assert "canonical_evidence" not in universe_metadata
            assert "capture_id" not in universe_metadata

            membership_path = f"/api/v1/research/universes/{universe_sha}/memberships"
            membership_params = {"limit": 1, "market": "KOSPI", "status": "INCLUDED"}
            membership_pages = []
            membership_cursor = None
            for _ in range(3):
                params = dict(membership_params)
                if membership_cursor is not None:
                    params["cursor"] = membership_cursor
                membership_page = client.get(membership_path, params=params)
                assert membership_page.status_code == 200
                page = membership_page.json()
                membership_pages.extend(page["items"])
                membership_cursor = page["next_cursor"]
            assert membership_cursor is None
            assert [item["short_code"] for item in membership_pages] == [
                "000001",
                "000002",
                "000003",
            ]
            assert all(
                set(item).issubset(
                    {"market", "short_code", "standard_code", "status", "reason_codes"}
                )
                for item in membership_pages
            )
            one_membership = client.get(
                membership_path,
                params={**membership_params, "short_code": "000002"},
            )
            assert [item["short_code"] for item in one_membership.json()["items"]] == ["000002"]

            ranking_history = client.get(
                "/api/v1/research/ranking-snapshots",
                params={"limit": 50, "ranking_id": ranking_definition.ranking_id},
            )
            assert ranking_history.status_code == 200
            ranking_history_items = ranking_history.json()["items"]
            assert [item["snapshot_sha256"] for item in ranking_history_items] == [ranking_sha]
            assert ranking_history_items[0]["universe_snapshot_sha256"] == universe_sha
            assert ranking_history_items[0]["factor_snapshot_sha256"] == factor_sha

            ranking_detail = client.get(f"/api/v1/research/ranking-snapshots/{ranking_sha}")
            assert ranking_detail.status_code == 200
            ranking_metadata = ranking_detail.json()
            assert ranking_metadata["snapshot_sha256"] == ranking_sha
            assert ranking_metadata["universe_snapshot_sha256"] == universe_sha
            assert ranking_metadata["factor_snapshot_sha256"] == factor_sha
            assert ranking_metadata["dataset_id"] == pin.dataset.dataset_id
            assert ranking_metadata["manifest_sha256"] == pin.manifest_sha256
            assert "canonical_snapshot" not in ranking_metadata

            entry_path = f"/api/v1/research/ranking-snapshots/{ranking_sha}/entries"
            entry_pages = []
            entry_cursor = None
            for _ in range(3):
                params = {"limit": 1}
                if entry_cursor is not None:
                    params["cursor"] = entry_cursor
                entry_page = client.get(entry_path, params=params)
                assert entry_page.status_code == 200
                page = entry_page.json()
                entry_pages.extend(page["items"])
                entry_cursor = page["next_cursor"]
            assert entry_cursor is None
            assert [(item["rank"], item["short_code"]) for item in entry_pages] == [
                ("1", "000001"),
                ("1", "000002"),
                ("3", "000003"),
            ]
            assert all(
                isinstance(item["composite_score"][key], str)
                for item in entry_pages
                for key in ("numerator", "denominator")
            )
            for item in entry_pages:
                for contribution in item["factor_contributions"]:
                    assert isinstance(contribution["raw_value_integer"], str)
                    assert isinstance(contribution["normalized_score"]["numerator"], str)
                    assert isinstance(contribution["normalized_score"]["denominator"], str)
                    assert isinstance(contribution["contribution"]["numerator"], str)
                    assert isinstance(contribution["contribution"]["denominator"], str)
            large_market_cap = next(
                contribution["raw_value_integer"]
                for contribution in entry_pages[0]["factor_contributions"]
                if contribution["factor_id"] == "SIZE_MARKET_CAP_RAW"
            )
            normal_market_cap = next(
                contribution["raw_value_integer"]
                for contribution in entry_pages[2]["factor_contributions"]
                if contribution["factor_id"] == "SIZE_MARKET_CAP_RAW"
            )
            assert large_market_cap == str(2**53 + 1)
            assert normal_market_cap == "1000000"

            tied_rank_filter = client.get(
                entry_path,
                params={"limit": 25, "rank_min": "1", "rank_max": "1"},
            )
            assert [item["rank"] for item in tied_rank_filter.json()["items"]] == ["1", "1"]

            missing_universe = client.get(f"/api/v1/research/universes/{'f' * 64}")
            missing_ranking = client.get(f"/api/v1/research/ranking-snapshots/{'f' * 64}")
            assert missing_universe.status_code == 404
            assert missing_ranking.status_code == 404
            malformed_sha = client.get(f"/api/v1/research/universes/{'A' * 64}")
            assert malformed_sha.status_code == 422

            with engine.begin() as connection:
                connection.execute(
                    update(data_source_policy_versions)
                    .where(
                        data_source_policy_versions.c.source_key == KRX_SOURCE_KEY,
                        data_source_policy_versions.c.policy_version == policy_version,
                    )
                    .values(license_status="REVOKED")
                )

            restricted_responses = [
                client.get(
                    "/api/v1/research/universes",
                    params={"universe_id": universe_definition.universe_id},
                ),
                client.get(f"/api/v1/research/universes/{universe_sha}"),
                client.get(membership_path, params={"limit": 1}),
                client.get(
                    "/api/v1/research/ranking-snapshots",
                    params={"ranking_id": ranking_definition.ranking_id},
                ),
                client.get(f"/api/v1/research/ranking-snapshots/{ranking_sha}"),
                client.get(entry_path, params={"limit": 1}),
            ]

        assert restricted_responses[0].status_code == 200
        assert restricted_responses[0].json()["items"] == []
        assert restricted_responses[1].status_code == 404
        assert restricted_responses[2].status_code == 404
        assert restricted_responses[3].status_code == 200
        assert restricted_responses[3].json()["items"] == []
        assert restricted_responses[4].status_code == 404
        assert restricted_responses[5].status_code == 404
        protected_values = (
            universe_sha,
            ranking_sha,
            pin.dataset.dataset_id,
            pin.manifest_sha256,
            policy_version,
        )
        for response in restricted_responses:
            assert all(value not in response.text for value in protected_values)
        assert rejected_write == [True]
        assert read_only_probes
        assert {name for name, *_ in read_only_probes} == set(read_names)
        assert all(
            mode == "on" and transaction_id is None
            for _, mode, transaction_id, _ in read_only_probes
        )
    finally:
        engine.dispose()
