from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from fractions import Fraction
from inspect import signature
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event

from core.market_data import sector_regime
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, canonical_sha256, manifest_sha256
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.dataset_publication import (
    DatasetKnownGapCode,
    DatasetMaterialization,
    DatasetPublicationManifest,
    DatasetReplayRecipe,
    DatasetRestrictionCode,
)
from core.market_data.factors import FACTOR_SET_V1, FactorId, FactorObservation, FactorSnapshot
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
from core.market_data.portfolio import _decode_persisted_canonical_model
from core.market_data.ranking import (
    RANKING_DEFINITION_V1,
    RankingSnapshot,
    _derive_ranking_snapshot,
)
from core.market_data.universe import ResearchRunInputPin, UniverseRef

AS_OF = date(2025, 3, 6)
FUTURE_DATE = date(2025, 3, 7)


def _lineage(business_date: date, resource: str, *, suffix: str) -> KrxNormalizationLineage:
    return KrxNormalizationLineage(
        capture_id=uuid5(NAMESPACE_URL, f"p7/capture/{business_date}/{resource}/{suffix}"),
        content_sha256=canonical_sha256(("capture-content", business_date, resource, suffix)),
        content_length=17,
        resource=resource,
        requested_business_date=business_date,
        normalization_version="p2-06-v1",
        validation_evaluation_token=uuid5(
            NAMESPACE_URL, f"p7/validation/{business_date}/{resource}/{suffix}"
        ),
        validation_rule_set_fingerprint="a" * 64,
    )


def _daily(business_date: date, code: str, difference: int) -> KrxDailyObservation:
    return KrxDailyObservation(
        session_date=business_date,
        short_code=code,
        source_name=f"Source {code}",
        provider_market_label="provider market",
        provider_sector_label="provider category",
        close=101,
        previous_day_difference=difference,
        fluctuation_rate=Decimal("0"),
        open=100,
        high=101,
        low=100,
        volume=10,
        trading_value=1000,
        market_cap=10000,
        listed_shares=100,
        trade_activity=KrxTradeActivity.TRADED,
        status_annotation=None,
        tradability=KrxTradability.UNKNOWN,
    )


def _master(business_date: date, code: str, label: str) -> KrxMasterObservation:
    return KrxMasterObservation(
        standard_code=f"STANDARD-{code}",
        short_code=code,
        source_name=f"Source {code}",
        source_abbreviation=code,
        source_english_name=f"Source {code}",
        listing_date=date(2000, 1, 1),
        provider_market_label="provider market",
        source_security_group_label="COMMON",
        source_sector_label=label,
        source_security_type_label="COMMON",
        par_value_source_text="5000",
        listed_shares=100,
    )


def _result_materialization(
    *,
    business_date: date,
    sector_labels: dict[str, str],
    differences: dict[str, int],
    reverse: bool = False,
) -> tuple[
    KrxDailyNormalizationResult,
    KrxMasterNormalizationResult,
]:
    daily_rows = tuple(_daily(business_date, code, value) for code, value in differences.items())
    master_rows = tuple(
        _master(business_date, code, label) for code, label in sector_labels.items()
    )
    if reverse:
        daily_rows = tuple(reversed(daily_rows))
        master_rows = tuple(reversed(master_rows))
    daily = KrxDailyNormalizationResult(
        market=KrxMarket.KOSPI,
        lineage=_lineage(business_date, "kospi_daily_trading", suffix="daily"),
        observations=daily_rows,
    )
    master = KrxMasterNormalizationResult(
        market=KrxMarket.KOSPI,
        lineage=_lineage(business_date, "kospi_security_master", suffix="master"),
        observations=master_rows,
    )
    return daily, master


def _fixture(
    *,
    differences: dict[str, int] | None = None,
    labels: dict[str, str] | None = None,
    future_differences: dict[str, int] | None = None,
    future_labels: dict[str, str] | None = None,
    reverse: bool = False,
    change_ranking: bool = False,
) -> tuple[RankingSnapshot, DatasetPublicationManifest, DatasetMaterialization]:
    differences = differences or {"000001": 1, "000002": 0, "000003": -1}
    labels = labels or {"000001": "Source A", "000002": "Source A", "000003": "Source B"}
    member_codes = tuple(sorted(set(differences) | set(labels)))
    run_id = uuid5(NAMESPACE_URL, "p7/research-run")
    materialization_sha = "f" * 64
    dataset_ref = DatasetVersionRef(dataset_id="p7.synthetic", dataset_version="v1")
    manifest = DatasetPublicationManifest.model_construct(
        manifest_schema_version="p2-09-v1",
        dataset=dataset_ref,
        created_at=datetime(2025, 3, 11, tzinfo=UTC),
        git_sha="1" * 40,
        dependency_lock_sha256="2" * 64,
        replay_recipe=DatasetReplayRecipe.model_construct(),
        authoritative_captures=(),
        validation_finding_ids=(),
        materialization_sha256=materialization_sha,
        coverage_start=AS_OF,
        coverage_end=FUTURE_DATE,
        markets=(KrxMarket.KOSPI,),
        restrictions=tuple(DatasetRestrictionCode),
        known_gaps=tuple(DatasetKnownGapCode),
        observation_count=6,
        excluded_observation_count=0,
        quarantine_count=0,
        research_grade="NOT_BACKTEST_GRADE",
        publication_state="PUBLISHED",
    )
    pin = PinnedDatasetRef(
        dataset=dataset_ref,
        manifest_sha256=manifest_sha256(manifest),
    )
    universe = UniverseRef(
        universe_id="p7-universe",
        universe_version="v1",
        as_of_date=AS_OF,
        universe_sha256=canonical_sha256(("universe", AS_OF)),
    )
    input_pin = ResearchRunInputPin(
        research_run_id=run_id,
        pinned_dataset=pin,
        universe=universe,
        code_git_sha="3" * 40,
        research_config_version="p7-test-v1",
        research_config_sha256=canonical_sha256("p7-config"),
    )
    factor_definitions = {item.factor_id: item for item in FACTOR_SET_V1.factors}
    default_raw_values = {
        "000001": (10, 30, 40),
        "000002": (20, 20, 20),
        "000003": (30, 10, 10),
    }
    if change_ranking:
        default_raw_values["000001"] = (40, 30, 10)
    raw_values = {code: default_raw_values[code] for code in member_codes}
    factor_observations = tuple(
        FactorObservation(
            as_of_date=AS_OF,
            market=KrxMarket.KOSPI,
            short_code=code,
            standard_code=f"STANDARD-{code}",
            factor_id=factor_id,
            factor_version=factor_definitions[factor_id].factor_version,
            factor_definition_sha256=factor_definitions[factor_id].factor_definition_sha256,
            source_metric=factor_definitions[factor_id].source_metric,
            raw_value=raw_value,
            research_run_id=run_id,
            input_pin_sha256=input_pin.input_pin_sha256,
            universe_id=universe.universe_id,
            universe_version=universe.universe_version,
            universe_sha256=universe.universe_sha256,
            universe_decision_sha256=canonical_sha256(("decision", code)),
            source_evidence_sha256=canonical_sha256(("factor-evidence", code, factor_id)),
        )
        for code, values in raw_values.items()
        for factor_id, raw_value in zip(FactorId, values, strict=True)
    )
    factor_snapshot = FactorSnapshot(
        research_run_id=run_id,
        input_pin_sha256=input_pin.input_pin_sha256,
        pinned_dataset=pin,
        universe=universe,
        factor_set=FACTOR_SET_V1,
        observations=tuple(reversed(factor_observations)) if reverse else factor_observations,
    )
    ranking = _derive_ranking_snapshot(
        factor_snapshot=factor_snapshot,
        ranking_definition=RANKING_DEFINITION_V1,
    )
    daily_t, master_t = _result_materialization(
        business_date=AS_OF,
        sector_labels=labels,
        differences=differences,
        reverse=reverse,
    )
    daily_results: tuple[KrxDailyNormalizationResult, ...] = (daily_t,)
    master_results: tuple[KrxMasterNormalizationResult, ...] = (master_t,)
    if future_labels is not None or future_differences is not None:
        daily_t2, master_t2 = _result_materialization(
            business_date=FUTURE_DATE,
            sector_labels=future_labels or labels,
            differences=future_differences or differences,
            reverse=reverse,
        )
        daily_results = (daily_t, daily_t2)
        master_results = (master_t, master_t2)
    materialization = DatasetMaterialization(
        krx_daily=tuple(reversed(daily_results)) if reverse else daily_results,
        krx_master=tuple(reversed(master_results)) if reverse else master_results,
    )
    return ranking, manifest, materialization


def _derive(
    ranking: RankingSnapshot,
    manifest: DatasetPublicationManifest,
    materialization: DatasetMaterialization,
    definition: sector_regime.SectorRegimeDefinition = sector_regime.SECTOR_REGIME_DEFINITION_V1,
) -> sector_regime.SectorRegimeSnapshot:
    return sector_regime._derive_sector_regime_snapshot(
        ranking=ranking,
        manifest=manifest,
        materialization=materialization,
        definition=definition,
    )


def test_exact_source_sector_labels_equal_member_shares_and_boundary_status() -> None:
    ranking, manifest, materialization = _fixture(
        differences={"000001": 1, "000002": -1},
        labels={"000001": "Opaque / label  ", "000002": "Other"},
    )
    snapshot = _derive(ranking, manifest, materialization)
    assert {item.source_sector_label for item in snapshot.assignments} == {
        "Opaque / label  ",
        "Other",
    }
    assert [item.member_share for item in snapshot.exposures] == [
        sector_regime.ExactSectorRegimeRational(numerator=1, denominator=2),
        sector_regime.ExactSectorRegimeRational(numerator=1, denominator=2),
    ]
    assert all(
        item.threshold_status is sector_regime.SectorThresholdStatus.AT_OR_BELOW_THRESHOLD
        for item in snapshot.exposures
    )
    assert (
        sum(
            (
                Fraction(item.member_share.numerator, item.member_share.denominator)
                for item in snapshot.exposures
            ),
            Fraction(0),
        )
        == 1
    )


def test_breadth_uses_only_exact_source_difference_and_threshold_boundaries() -> None:
    ranking, manifest, materialization = _fixture(
        differences={"000001": 1, "000002": 1, "000003": -1}
    )
    at_positive_boundary = sector_regime.SectorRegimeDefinition(
        definition_id="thresholds",
        definition_version="positive-v1",
        max_sector_member_share=sector_regime.ExactSectorRegimeRational(numerator=1, denominator=1),
        positive_breadth_threshold=sector_regime.ExactSectorRegimeRational(
            numerator=1, denominator=3
        ),
        negative_breadth_threshold=sector_regime.ExactSectorRegimeRational(
            numerator=-1, denominator=3
        ),
    )
    positive = _derive(ranking, manifest, materialization, at_positive_boundary)
    assert positive.breadth.net_breadth == sector_regime.ExactSectorRegimeRational(
        numerator=1, denominator=3
    )
    assert positive.breadth.classification is sector_regime.BreadthRegime.POSITIVE_BREADTH
    assert (
        positive.breadth.advancing_count,
        positive.breadth.unchanged_count,
        positive.breadth.declining_count,
    ) == (2, 0, 1)

    at_negative_boundary = at_positive_boundary.model_copy(
        update={
            "positive_breadth_threshold": sector_regime.ExactSectorRegimeRational(
                numerator=1, denominator=2
            ),
            "negative_breadth_threshold": sector_regime.ExactSectorRegimeRational(
                numerator=-1, denominator=3
            ),
        }
    )
    negative_ranking, negative_manifest, negative_materialization = _fixture(
        differences={"000001": -1, "000002": -1, "000003": 1}
    )
    negative = _derive(
        negative_ranking, negative_manifest, negative_materialization, at_negative_boundary
    )
    assert negative.breadth.net_breadth == sector_regime.ExactSectorRegimeRational(
        numerator=-1, denominator=3
    )
    assert negative.breadth.classification is sector_regime.BreadthRegime.NEGATIVE_BREADTH


def test_mixed_breadth_and_sector_concentration_threshold() -> None:
    ranking, manifest, materialization = _fixture()
    snapshot = _derive(ranking, manifest, materialization)
    assert snapshot.breadth.net_breadth == sector_regime.ExactSectorRegimeRational(
        numerator=0, denominator=1
    )
    assert snapshot.breadth.classification is sector_regime.BreadthRegime.MIXED_BREADTH
    largest = max(snapshot.exposures, key=lambda item: item.member_count)
    assert largest.member_share == sector_regime.ExactSectorRegimeRational(
        numerator=2, denominator=3
    )
    assert largest.threshold_status is sector_regime.SectorThresholdStatus.ABOVE_THRESHOLD


def test_persisted_sector_snapshot_decodes_canonical_tags_and_round_trips() -> None:
    ranking, manifest, materialization = _fixture()
    snapshot = _derive(ranking, manifest, materialization)
    payload = canonical_json_bytes(snapshot)

    assert b'"$uuid":' in payload
    assert b'"$date":' in payload
    with pytest.raises(ValidationError):
        sector_regime.SectorRegimeSnapshot.model_validate_json(payload)

    decoded = _decode_persisted_canonical_model(payload, sector_regime.SectorRegimeSnapshot)
    assert isinstance(decoded.research_run_id, UUID)
    assert isinstance(decoded.as_of_date, date)
    assert decoded.research_run_id == snapshot.research_run_id
    assert decoded.as_of_date == snapshot.as_of_date == AS_OF
    assert isinstance(decoded.assignments[0].master_capture_id, UUID)
    assert isinstance(decoded.breadth_observations[0].daily_capture_id, UUID)
    assert decoded.assignments[0].master_capture_id == snapshot.assignments[0].master_capture_id
    assert (
        decoded.breadth_observations[0].daily_capture_id
        == snapshot.breadth_observations[0].daily_capture_id
    )
    assert decoded.sector_regime_snapshot_sha256 == snapshot.sector_regime_snapshot_sha256
    assert canonical_json_bytes(decoded) == payload


def test_missing_daily_or_master_coverage_and_no_trade_fail_closed() -> None:
    ranking, manifest, materialization = _fixture()
    with pytest.raises(sector_regime.SectorRegimeAuthorityError, match="Master evidence"):
        _derive(ranking, manifest, DatasetMaterialization(krx_daily=materialization.krx_daily))
    with pytest.raises(sector_regime.SectorRegimeAuthorityError, match="Daily evidence"):
        _derive(ranking, manifest, DatasetMaterialization(krx_master=materialization.krx_master))

    row = _daily(AS_OF, "000001", 1).model_copy(
        update={
            "open": 0,
            "high": 0,
            "low": 0,
            "volume": 0,
            "trading_value": 0,
            "trade_activity": KrxTradeActivity.NO_TRADE,
            "status_annotation": "NO_TRADE_OR_SUSPENSION_CANDIDATE",
        }
    )
    daily_result = materialization.krx_daily[0].model_copy(
        update={"observations": (row, *materialization.krx_daily[0].observations[1:])}
    )
    with pytest.raises(sector_regime.SectorRegimeAuthorityError, match="NO_TRADE"):
        _derive(
            ranking,
            manifest,
            SimpleNamespace(krx_daily=(daily_result,), krx_master=materialization.krx_master),
        )


def test_duplicate_daily_evidence_is_rejected() -> None:
    ranking, manifest, materialization = _fixture()
    daily_result = materialization.krx_daily[0]
    duplicate_result = daily_result.model_copy(
        update={
            "lineage": daily_result.lineage.model_copy(
                update={"capture_id": uuid5(NAMESPACE_URL, "duplicate-capture")}
            )
        }
    )
    with pytest.raises(
        sector_regime.SectorRegimeAuthorityError, match="duplicate exact-date Daily"
    ):
        _derive(
            ranking,
            manifest,
            SimpleNamespace(
                krx_daily=(daily_result, duplicate_result),
                krx_master=materialization.krx_master,
            ),
        )


def test_duplicate_sector_assignment_is_rejected_by_snapshot_contract() -> None:
    ranking, manifest, materialization = _fixture()
    snapshot = _derive(ranking, manifest, materialization)
    values = snapshot.model_dump(mode="python")
    values["assignments"] = (snapshot.assignments[0], *snapshot.assignments)
    with pytest.raises(ValidationError, match="duplicate sector assignment"):
        sector_regime.SectorRegimeSnapshot.model_validate(values)


def test_future_t2_sector_and_breadth_evidence_cannot_change_t_snapshot() -> None:
    ranking, manifest, materialization = _fixture()
    with_future_a, future_manifest_a, future_materialization_a = _fixture(
        future_labels={"000001": "Future A", "000002": "Future A", "000003": "Future B"},
        future_differences={"000001": 99, "000002": -99, "000003": 99},
    )
    with_future_b, future_manifest_b, future_materialization_b = _fixture(
        future_labels={"000001": "Different sector", "000002": "Elsewhere", "000003": "Third"},
        future_differences={"000001": -40, "000002": -50, "000003": -60},
    )
    assert with_future_a.ranking_snapshot_sha256 == with_future_b.ranking_snapshot_sha256
    assert manifest_sha256(future_manifest_a) == manifest_sha256(future_manifest_b)
    original = _derive(ranking, manifest, materialization)
    first = _derive(with_future_a, future_manifest_a, future_materialization_a)
    second = _derive(with_future_b, future_manifest_b, future_materialization_b)
    assert first.sector_regime_snapshot_sha256 == original.sector_regime_snapshot_sha256
    assert second.sector_regime_snapshot_sha256 == original.sector_regime_snapshot_sha256
    assert first.breadth == original.breadth == second.breadth
    assert first.assignments == original.assignments == second.assignments


def test_exact_t_sector_or_daily_evidence_change_changes_identity() -> None:
    ranking, manifest, materialization = _fixture()
    changed_label_ranking, changed_label_manifest, changed_label_mat = _fixture(
        labels={"000001": "Revised source label", "000002": "Source A", "000003": "Source B"}
    )
    changed_daily_ranking, changed_daily_manifest, changed_daily_mat = _fixture(
        differences={"000001": 20, "000002": 0, "000003": -1}
    )
    baseline = _derive(ranking, manifest, materialization)
    changed_label = _derive(changed_label_ranking, changed_label_manifest, changed_label_mat)
    changed_daily = _derive(changed_daily_ranking, changed_daily_manifest, changed_daily_mat)
    assert changed_label.assignments[0].source_sector_label == "Revised source label"
    assert changed_label.sector_regime_snapshot_sha256 != baseline.sector_regime_snapshot_sha256
    assert changed_daily.sector_regime_snapshot_sha256 != baseline.sector_regime_snapshot_sha256


def test_ranking_definition_and_input_order_are_identity_sensitive_and_stable() -> None:
    ranking, manifest, materialization = _fixture()
    reversed_ranking, reversed_manifest, reversed_materialization = _fixture(reverse=True)
    first = _derive(ranking, manifest, materialization)
    reordered = _derive(reversed_ranking, reversed_manifest, reversed_materialization)
    assert first.sector_regime_snapshot_sha256 == reordered.sector_regime_snapshot_sha256

    altered = sector_regime.SectorRegimeDefinition(
        definition_id="source-sector-breadth",
        definition_version="v2",
        max_sector_member_share=sector_regime.ExactSectorRegimeRational(numerator=3, denominator=4),
        positive_breadth_threshold=sector_regime.ExactSectorRegimeRational(
            numerator=1, denominator=3
        ),
        negative_breadth_threshold=sector_regime.ExactSectorRegimeRational(
            numerator=-1, denominator=3
        ),
    )
    changed = _derive(ranking, manifest, materialization, altered)
    assert changed.sector_regime_snapshot_sha256 != first.sector_regime_snapshot_sha256

    changed_ranking, changed_ranking_manifest, changed_ranking_mat = _fixture(change_ranking=True)
    assert changed_ranking.ranking_snapshot_sha256 != ranking.ranking_snapshot_sha256
    assert (
        _derive(
            changed_ranking, changed_ranking_manifest, changed_ranking_mat
        ).sector_regime_snapshot_sha256
        != first.sector_regime_snapshot_sha256
    )


def test_exact_rational_rejects_float_and_invalid_policy_boundaries() -> None:
    with pytest.raises(ValidationError):
        sector_regime.ExactSectorRegimeRational.model_validate({"numerator": 0.5, "denominator": 1})
    with pytest.raises(ValidationError):
        sector_regime.SectorRegimeDefinition(
            definition_id="bad",
            definition_version="v1",
            max_sector_member_share=sector_regime.ExactSectorRegimeRational(
                numerator=2, denominator=1
            ),
            positive_breadth_threshold=sector_regime.ExactSectorRegimeRational(
                numerator=1, denominator=3
            ),
            negative_breadth_threshold=sector_regime.ExactSectorRegimeRational(
                numerator=-1, denominator=3
            ),
        )
    with pytest.raises(ValidationError):
        sector_regime.SectorRegimeDefinition(
            definition_id="bad",
            definition_version="v1",
            max_sector_member_share=sector_regime.ExactSectorRegimeRational(
                numerator=1, denominator=2
            ),
            positive_breadth_threshold=sector_regime.ExactSectorRegimeRational(
                numerator=1, denominator=4
            ),
            negative_breadth_threshold=sector_regime.ExactSectorRegimeRational(
                numerator=1, denominator=3
            ),
        )


def test_public_builder_has_no_evidence_or_result_injection_parameters() -> None:
    assert set(signature(sector_regime.build_sector_regime_snapshot).parameters) == {
        "engine",
        "store",
        "ranking_snapshot_sha256",
        "definition",
    }


@pytest.mark.parametrize(
    "changes",
    (
        {
            "max_sector_member_share": sector_regime.ExactSectorRegimeRational.model_construct(
                numerator=-1, denominator=2
            )
        },
        {
            "max_sector_member_share": sector_regime.ExactSectorRegimeRational.model_construct(
                numerator=2, denominator=1
            )
        },
        {
            "positive_breadth_threshold": sector_regime.ExactSectorRegimeRational.model_construct(
                numerator=4, denominator=3
            )
        },
        {
            "positive_breadth_threshold": sector_regime.ExactSectorRegimeRational.model_construct(
                numerator=1, denominator=3
            ),
            "negative_breadth_threshold": sector_regime.ExactSectorRegimeRational.model_construct(
                numerator=1, denominator=2
            ),
        },
        {"exposure_policy_version": "PORTFOLIO_EXPOSURE_V1"},
        {"ranking_policy_version": "LATEST_RANKING"},
        {"result_grade": "BACKTEST_GRADE"},
    ),
)
def test_invalid_definition_rejected_before_any_database_access(
    tmp_path: Path, changes: dict[str, object]
) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *_args: statements.append("query"))
    invalid = sector_regime.SECTOR_REGIME_DEFINITION_V1.model_copy(update=changes)
    try:
        with pytest.raises(ValidationError):
            sector_regime.build_sector_regime_snapshot(
                engine=engine,
                store=TemporaryLocalArtifactStore(tmp_path / "unused"),
                ranking_snapshot_sha256="a" * 64,
                definition=invalid,
            )
        assert statements == []
    finally:
        engine.dispose()
