"""Exact contracts, PIT guards, and deterministic Phase 6 simulation checks."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from fractions import Fraction
from inspect import signature
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event
from sqlalchemy.dialects import postgresql

from core.market_data import backtesting
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.factors import FACTOR_SET_V1, FactorId, FactorObservation, FactorSnapshot
from core.market_data.krx_normalization import (
    KrxDailyObservation,
    KrxMarket,
    KrxTradability,
    KrxTradeActivity,
)
from core.market_data.ranking import (
    RANKING_DEFINITION_V1,
    _derive_ranking_snapshot,
)
from core.market_data.universe import ResearchRunInputPin, UniverseRef
from core.read_models import (
    backtest_authority,
)
from core.read_models import (
    backtest_queries as backtest_query_impl,
)
from core.read_models import (
    backtests as backtest_reads,
)
from core.read_models.research_common import ResearchIntegrityError

DATE_1 = date(2025, 3, 6)
DATE_2 = date(2025, 3, 7)
DATE_3 = date(2025, 3, 10)
FACTOR_METRICS = {
    FactorId.SIZE_MARKET_CAP_RAW: "market_cap",
    FactorId.LIQUIDITY_TRADING_VALUE_RAW: "trading_value",
    FactorId.ACTIVITY_VOLUME_RAW: "volume",
}


def _ranking(
    as_of_date: date,
    raw_values: dict[str, tuple[int, int, int]],
    *,
    reverse_observations: bool = False,
) -> backtesting._AuthoritativeRanking:
    run_id = uuid5(NAMESPACE_URL, f"phase6-test/{as_of_date.isoformat()}")
    pinned_dataset = PinnedDatasetRef(
        dataset=DatasetVersionRef(
            dataset_id=f"synthetic.{as_of_date.isoformat()}", dataset_version="v1"
        ),
        manifest_sha256=canonical_sha256(("manifest", as_of_date)),
    )
    universe = UniverseRef(
        universe_id=f"universe-{as_of_date.isoformat()}",
        universe_version="v1",
        as_of_date=as_of_date,
        universe_sha256=canonical_sha256(("universe", as_of_date)),
    )
    input_pin = ResearchRunInputPin(
        research_run_id=run_id,
        pinned_dataset=pinned_dataset,
        universe=universe,
        code_git_sha="1" * 40,
        research_config_version="test-v1",
        research_config_sha256=canonical_sha256(("config", as_of_date)),
    )
    definitions = {item.factor_id: item for item in FACTOR_SET_V1.factors}
    observations = tuple(
        FactorObservation(
            as_of_date=as_of_date,
            market=KrxMarket.KOSPI,
            short_code=code,
            standard_code=f"STANDARD-{code}",
            factor_id=factor_id,
            factor_version=definitions[factor_id].factor_version,
            factor_definition_sha256=definitions[factor_id].factor_definition_sha256,
            source_metric=definitions[factor_id].source_metric,
            raw_value=value,
            research_run_id=run_id,
            input_pin_sha256=input_pin.input_pin_sha256,
            universe_id=universe.universe_id,
            universe_version=universe.universe_version,
            universe_sha256=universe.universe_sha256,
            universe_decision_sha256=canonical_sha256(("decision", code)),
            source_evidence_sha256=canonical_sha256(("evidence", code, factor_id, value)),
        )
        for code, values in raw_values.items()
        for factor_id, value in zip(FactorId, values, strict=True)
    )
    factor_snapshot = FactorSnapshot(
        research_run_id=run_id,
        input_pin_sha256=input_pin.input_pin_sha256,
        pinned_dataset=pinned_dataset,
        universe=universe,
        factor_set=FACTOR_SET_V1,
        observations=tuple(reversed(observations)) if reverse_observations else observations,
    )
    return backtesting._AuthoritativeRanking(
        snapshot=_derive_ranking_snapshot(
            factor_snapshot=factor_snapshot,
            ranking_definition=RANKING_DEFINITION_V1,
        ),
        input_pin=input_pin,
    )


def _daily(
    as_of_date: date,
    code: str,
    *,
    open_price: int = 100,
    close_price: int = 101,
    no_trade: bool = False,
) -> KrxDailyObservation:
    return KrxDailyObservation(
        session_date=as_of_date,
        short_code=code,
        source_name=f"Synthetic {code}",
        provider_market_label="opaque market",
        provider_sector_label="opaque sector",
        close=close_price,
        previous_day_difference=0,
        fluctuation_rate=Decimal("0"),
        open=0 if no_trade else open_price,
        high=0 if no_trade else max(open_price, close_price),
        low=0 if no_trade else min(open_price, close_price),
        volume=0 if no_trade else 1,
        trading_value=0 if no_trade else 1,
        market_cap=1,
        listed_shares=1,
        trade_activity=KrxTradeActivity.NO_TRADE if no_trade else KrxTradeActivity.TRADED,
        status_annotation="NO_TRADE_OR_SUSPENSION_CANDIDATE" if no_trade else None,
        tradability=KrxTradability.UNKNOWN,
    )


def _definition(
    rankings: tuple[backtesting._AuthoritativeRanking, ...],
    *,
    top_k: int = 1,
    entry_cost_bps: int = 5,
    exit_cost_bps: int = 5,
    backtest_id: str = "test-backtest",
) -> backtesting.BacktestDefinition:
    return backtesting.BacktestDefinition(
        backtest_id=backtest_id,
        backtest_version="v1",
        ranking_sequence=tuple(
            backtesting.RankingSnapshotRef(
                ranking_snapshot_sha256=item.snapshot.ranking_snapshot_sha256,
                as_of_date=item.snapshot.as_of_date,
            )
            for item in rankings
        ),
        top_k=top_k,
        entry_cost_bps=entry_cost_bps,
        exit_cost_bps=exit_cost_bps,
        oos_start_signal_date=DATE_2,
    )


def _prices(
    as_of_date: date,
    *,
    open_price: int,
    close_price: int,
    codes: tuple[str, ...] = ("000001", "000002"),
) -> dict[tuple[KrxMarket, str], tuple[KrxDailyObservation, str]]:
    return {
        (KrxMarket.KOSPI, code): (
            _daily(as_of_date, code, open_price=open_price, close_price=close_price),
            canonical_sha256(("daily-price", as_of_date, code, open_price, close_price)),
        )
        for code in codes
    }


def _simulate(
    definition: backtesting.BacktestDefinition,
    rankings: tuple[backtesting._AuthoritativeRanking, ...],
    prices: tuple[dict[tuple[KrxMarket, str], tuple[KrxDailyObservation, str]], ...] | None = None,
) -> backtesting.BacktestResult:
    source_prices = prices or (
        _prices(DATE_2, open_price=100, close_price=110),
        _prices(DATE_3, open_price=100, close_price=90),
    )
    return backtesting._simulate(
        definition=definition,
        rankings=rankings,
        prices_by_step=tuple(
            (price_rows, canonical_sha256(("materialization", index)))
            for index, price_rows in enumerate(source_prices)
        ),
    )


@pytest.fixture
def tied_rankings() -> tuple[backtesting._AuthoritativeRanking, ...]:
    same = {"000001": (10, 10, 10), "000002": (10, 10, 10)}
    return tuple(_ranking(day, same) for day in (DATE_1, DATE_2, DATE_3))


def test_definition_requires_exact_unique_increasing_ranking_sequence_and_is_oos_steps(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    valid = _definition(tied_rankings)
    assert len(valid.ranking_sequence) == 3
    with pytest.raises(ValidationError, match="at least three"):
        backtesting.BacktestDefinition(
            backtest_id="short",
            backtest_version="v1",
            ranking_sequence=valid.ranking_sequence[:2],
            top_k=1,
            entry_cost_bps=0,
            exit_cost_bps=0,
            oos_start_signal_date=DATE_2,
        )
    with pytest.raises(ValidationError, match="unique"):
        backtesting.BacktestDefinition(
            **{
                **valid.model_dump(mode="python"),
                "ranking_sequence": (valid.ranking_sequence[0],) * 3,
            }
        )
    with pytest.raises(ValidationError, match="strictly increasing"):
        backtesting.BacktestDefinition(
            **{
                **valid.model_dump(mode="python"),
                "ranking_sequence": (
                    valid.ranking_sequence[0],
                    valid.ranking_sequence[2],
                    valid.ranking_sequence[1],
                ),
            }
        )
    with pytest.raises(ValidationError, match="out-of-sample"):
        backtesting.BacktestDefinition(
            **{
                **valid.model_dump(mode="python"),
                "oos_start_signal_date": date(2025, 3, 11),
            }
        )


@pytest.mark.parametrize(
    "changes",
    (
        {"top_k": 0},
        {"entry_cost_bps": -1},
        {"exit_cost_bps": -1},
        {"fill_policy": "SAME_DAY_CLOSE_V1"},
        {"result_grade": "BACKTEST_GRADE"},
        {"oos_start_signal_date": date(2025, 3, 11)},
    ),
)
def test_public_builder_revalidates_definition_and_nested_copies_before_sql(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
    tmp_path,
    changes: dict[str, object],
) -> None:
    definition = _definition(tied_rankings).model_copy(update=changes)
    engine = create_engine("sqlite+pysqlite:///:memory:")
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *_args: statements.append("query"))
    try:
        with pytest.raises(ValidationError):
            backtesting.build_backtest(
                engine=engine,
                store=TemporaryLocalArtifactStore(tmp_path / "artifacts"),
                definition=definition,
            )
        assert statements == []

        valid = _definition(tied_rankings)
        invalid_ref = valid.ranking_sequence[1].model_copy(
            update={"ranking_snapshot_sha256": "invalid"}
        )
        nested_invalid = valid.model_copy(
            update={
                "ranking_sequence": (
                    valid.ranking_sequence[0],
                    invalid_ref,
                    valid.ranking_sequence[2],
                )
            }
        )
        with pytest.raises(ValidationError):
            backtesting.build_backtest(
                engine=engine,
                store=TemporaryLocalArtifactStore(tmp_path / "artifacts"),
                definition=nested_invalid,
            )
        assert statements == []
    finally:
        engine.dispose()


def test_builder_has_no_caller_price_return_ranking_entry_or_portfolio_inputs() -> None:
    assert set(signature(backtesting.build_backtest).parameters) == {
        "engine",
        "store",
        "definition",
    }


def test_backtest_rational_is_signed_reduced_and_rejects_floating_point() -> None:
    assert backtesting.ExactBacktestRational(numerator=-6, denominator=8) == (
        backtesting.ExactBacktestRational(numerator=-3, denominator=4)
    )
    with pytest.raises(ValidationError):
        backtesting.ExactBacktestRational.model_validate({"numerator": 0.5, "denominator": 1})
    with pytest.raises(ValidationError):
        backtesting.ExactBacktestRational.model_validate({"numerator": True, "denominator": 1})


def test_top_k_includes_all_cutoff_ties_with_exact_equal_weights_and_prior_signal_authority(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    result = _simulate(_definition(tied_rankings, top_k=1), tied_rankings)
    first = result.steps[0]
    assert [(target.market, target.short_code) for target in first.targets] == [
        (KrxMarket.KOSPI, "000001"),
        (KrxMarket.KOSPI, "000002"),
    ]
    assert [target.target_weight for target in first.targets] == [
        backtesting.ExactBacktestRational(numerator=1, denominator=2),
        backtesting.ExactBacktestRational(numerator=1, denominator=2),
    ]
    assert {target.signal_rank for target in first.targets} == {1}
    assert first.execution_date == DATE_2
    assert all(fill.order_intent.execution_date == DATE_2 for fill in first.fills)


def test_future_ranking_scores_cannot_change_prior_step_selection(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    changed_future = _ranking(
        DATE_2,
        {"000001": (1, 1, 1), "000002": (100, 100, 100)},
    )
    changed_sequence = (tied_rankings[0], changed_future, tied_rankings[2])
    changed_result = _simulate(_definition(changed_sequence, top_k=1), changed_sequence)
    original_result = _simulate(_definition(tied_rankings, top_k=1), tied_rankings)
    assert original_result.steps[0].targets == changed_result.steps[0].targets
    assert original_result.steps[1].targets != changed_result.steps[1].targets


def test_exact_gross_cost_net_compounding_cumulative_return_and_drawdown(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    result = _simulate(_definition(tied_rankings, top_k=1), tied_rankings)
    first, second = result.steps
    assert first.gross_return == backtesting.ExactBacktestRational(numerator=1, denominator=10)
    assert first.cost == backtesting.ExactBacktestRational(numerator=1, denominator=1000)
    assert first.net_return == backtesting.ExactBacktestRational(numerator=99, denominator=1000)
    assert all(
        fill.gross_contribution == backtesting.ExactBacktestRational(numerator=1, denominator=20)
        for fill in first.fills
    )
    assert all(
        fill.cost_contribution == backtesting.ExactBacktestRational(numerator=1, denominator=2000)
        for fill in first.fills
    )
    assert first.equity_before == backtesting.ExactBacktestRational(numerator=1, denominator=1)
    assert first.equity_after == backtesting.ExactBacktestRational(numerator=1099, denominator=1000)
    assert second.net_return == backtesting.ExactBacktestRational(numerator=-101, denominator=1000)
    assert second.equity_after == backtesting.ExactBacktestRational(
        numerator=988001, denominator=1_000_000
    )
    exact_drawdown = (Fraction(1099, 1000) - Fraction(988001, 1_000_000)) / Fraction(1099, 1000)
    assert Fraction(second.drawdown.numerator, second.drawdown.denominator) == exact_drawdown
    assert Fraction(
        result.overall_metrics.net_return.numerator, result.overall_metrics.net_return.denominator
    ) == Fraction(-11999, 1_000_000)
    assert result.is_metrics.step_count == 1
    assert result.oos_metrics.step_count == 1
    assert result.steps[0].split is backtesting.BacktestSplit.IN_SAMPLE
    assert result.steps[1].split is backtesting.BacktestSplit.OUT_OF_SAMPLE


def test_definition_and_ranking_identity_changes_change_result_hash(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    original = _simulate(_definition(tied_rankings), tied_rankings)
    changed_cost = _simulate(
        _definition(tied_rankings, entry_cost_bps=6),
        tied_rankings,
    )
    changed_rankings = (
        _ranking(DATE_1, {"000001": (20, 20, 20), "000002": (20, 20, 20)}),
        tied_rankings[1],
        tied_rankings[2],
    )
    changed_ranking_hash = _simulate(_definition(changed_rankings), changed_rankings)
    assert original.backtest_result_sha256 != changed_cost.backtest_result_sha256
    assert original.backtest_result_sha256 != changed_ranking_hash.backtest_result_sha256


def test_ranking_and_price_input_order_does_not_change_result_identity(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    reversed_first = _ranking(
        DATE_1,
        {"000001": (10, 10, 10), "000002": (10, 10, 10)},
        reverse_observations=True,
    )
    assert reversed_first.snapshot.ranking_snapshot_sha256 == (
        tied_rankings[0].snapshot.ranking_snapshot_sha256
    )
    reverse_prices = (
        dict(reversed(_prices(DATE_2, open_price=100, close_price=110).items())),
        dict(reversed(_prices(DATE_3, open_price=100, close_price=90).items())),
    )
    left = _simulate(_definition(tied_rankings), tied_rankings)
    right_sequence = (reversed_first, *tied_rankings[1:])
    right = _simulate(_definition(right_sequence), right_sequence, reverse_prices)
    assert left.backtest_result_sha256 == right.backtest_result_sha256


def test_same_day_signal_and_execution_is_rejected(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    target = backtesting.BacktestTarget(
        market=KrxMarket.KOSPI,
        short_code="000001",
        signal_rank=1,
        target_weight=backtesting.ExactBacktestRational(numerator=1, denominator=1),
    )
    with pytest.raises(ValidationError, match="same-day"):
        backtesting.SimulatedOrderIntent(
            signal_ranking_snapshot_sha256=tied_rankings[0].snapshot.ranking_snapshot_sha256,
            signal_date=DATE_1,
            execution_ranking_snapshot_sha256=tied_rankings[0].snapshot.ranking_snapshot_sha256,
            execution_date=DATE_1,
            target=target,
        )


def _patch_execution_replay(monkeypatch, ranking, *, request_date, observations):
    manifest = SimpleNamespace(
        dataset=ranking.snapshot.pinned_dataset.dataset,
        materialization_sha256=canonical_sha256(("materialization", request_date)),
    )
    result = SimpleNamespace(
        market=KrxMarket.KOSPI,
        lineage=SimpleNamespace(
            requested_business_date=request_date,
            resource="kospi_daily_trading",
        ),
        observations=tuple(observations),
    )
    materialization = SimpleNamespace(krx_daily=(result,))
    monkeypatch.setattr(
        backtesting,
        "manifest_sha256",
        lambda _manifest: ranking.snapshot.pinned_dataset.manifest_sha256,
    )
    monkeypatch.setattr(
        backtesting,
        "replay_published_dataset",
        lambda **_kwargs: (manifest, materialization),
    )
    return manifest


def test_exact_next_pinned_date_evidence_required(monkeypatch, tied_rankings) -> None:
    _patch_execution_replay(
        monkeypatch,
        tied_rankings[1],
        request_date=DATE_1,
        observations=(_daily(DATE_2, "000001"),),
    )
    target = backtesting.BacktestTarget(
        market=KrxMarket.KOSPI,
        short_code="000001",
        signal_rank=1,
        target_weight=backtesting.ExactBacktestRational(numerator=1, denominator=1),
    )
    with pytest.raises(backtesting.BacktestAuthorityError, match="exact-date Daily"):
        backtesting._exact_execution_prices(
            store=TemporaryLocalArtifactStore(Path("unused")),
            engine=object(),
            connection=object(),
            authority=tied_rankings[1],
            execution_date=DATE_2,
            selected=(target,),
        )


@pytest.mark.parametrize(
    ("row", "message"),
    (
        (_daily(DATE_2, "000001", no_trade=True), "NO_TRADE"),
        (
            KrxDailyObservation.model_construct(
                **{
                    **_daily(DATE_2, "000001").model_dump(mode="python"),
                    "open": 0,
                }
            ),
            "OPEN/CLOSE",
        ),
        (
            KrxDailyObservation.model_construct(
                **{
                    **_daily(DATE_2, "000001").model_dump(mode="python"),
                    "close": 0,
                }
            ),
            "OPEN/CLOSE",
        ),
    ),
)
def test_invalid_selected_daily_evidence_fails_closed(
    monkeypatch, tied_rankings, row, message
) -> None:
    _patch_execution_replay(
        monkeypatch,
        tied_rankings[1],
        request_date=DATE_2,
        observations=(row,),
    )
    target = backtesting.BacktestTarget(
        market=KrxMarket.KOSPI,
        short_code="000001",
        signal_rank=1,
        target_weight=backtesting.ExactBacktestRational(numerator=1, denominator=1),
    )
    with pytest.raises(backtesting.BacktestAuthorityError, match=message):
        backtesting._exact_execution_prices(
            store=TemporaryLocalArtifactStore(Path("unused")),
            engine=object(),
            connection=object(),
            authority=tied_rankings[1],
            execution_date=DATE_2,
            selected=(target,),
        )


def test_missing_selected_security_fails_closed(monkeypatch, tied_rankings) -> None:
    _patch_execution_replay(
        monkeypatch,
        tied_rankings[1],
        request_date=DATE_2,
        observations=(_daily(DATE_2, "000002"),),
    )
    target = backtesting.BacktestTarget(
        market=KrxMarket.KOSPI,
        short_code="000001",
        signal_rank=1,
        target_weight=backtesting.ExactBacktestRational(numerator=1, denominator=1),
    )
    with pytest.raises(backtesting.BacktestAuthorityError, match="selected security is missing"):
        backtesting._exact_execution_prices(
            store=TemporaryLocalArtifactStore(Path("unused")),
            engine=object(),
            connection=object(),
            authority=tied_rankings[1],
            execution_date=DATE_2,
            selected=(target,),
        )


def _read_authority_row(result: backtesting.BacktestResult) -> dict[str, object]:
    definition = canonical_json_bytes(result.definition)
    sequence = canonical_json_bytes(result.ranking_sequence)
    payload = canonical_json_bytes(result)
    return {
        "backtest_result_sha256": result.backtest_result_sha256,
        "backtest_id": result.definition.backtest_id,
        "backtest_version": result.definition.backtest_version,
        "definition_sha256": result.definition_sha256,
        "canonical_definition_size": len(definition),
        "canonical_definition": definition,
        "ranking_sequence_sha256": canonical_sha256(result.ranking_sequence),
        "canonical_ranking_sequence_size": len(sequence),
        "canonical_ranking_sequence": sequence,
        "result_grade": result.result_grade,
        "step_count": len(result.steps),
        "canonical_result_size": len(payload),
        "canonical_result": payload,
        "overall_metrics_sha256": canonical_sha256(result.overall_metrics),
        "is_metrics_sha256": canonical_sha256(result.is_metrics),
        "oos_metrics_sha256": canonical_sha256(result.oos_metrics),
        "publication_state": "PUBLISHED",
        "published_at": datetime(2026, 1, 1, tzinfo=UTC),
    }


def test_phase11c_canonical_result_round_trip_and_authority_hashes(
    monkeypatch: pytest.MonkeyPatch,
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    result = _simulate(_definition(tied_rankings), tied_rankings)
    payload = canonical_json_bytes(result)
    assert backtest_authority._canonical_result(payload) == result

    authority_row = _read_authority_row(result)
    monkeypatch.setattr(
        backtest_authority,
        "_select_published_row",
        lambda _session, _sha: authority_row,
    )
    monkeypatch.setattr(backtest_authority, "_verify_persisted_children", lambda *_args: None)
    monkeypatch.setattr(
        backtest_authority, "_require_current_rights", lambda *_args, **_kwargs: None
    )
    assert (
        backtest_authority._verify_published_backtest(
            object(), result.backtest_result_sha256
        ).result
        == result
    )

    for field in (
        "definition_sha256",
        "ranking_sequence_sha256",
        "overall_metrics_sha256",
        "is_metrics_sha256",
        "oos_metrics_sha256",
    ):
        corrupted = {**authority_row, field: "0" * 64}
        monkeypatch.setattr(
            backtest_authority,
            "_select_published_row",
            lambda _session, _sha, row=corrupted: row,
        )
        with pytest.raises(ResearchIntegrityError):
            backtest_authority._verify_published_backtest(object(), result.backtest_result_sha256)

    monkeypatch.setattr(
        backtest_authority,
        "_select_published_row",
        lambda _session, _sha: authority_row,
    )
    with pytest.raises(ResearchIntegrityError):
        backtest_authority._canonical_result(payload + b" ")


def test_phase11c_signed_dtos_equity_and_keyset_cursor_binding(
    monkeypatch: pytest.MonkeyPatch,
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    result = _simulate(_definition(tied_rankings), tied_rankings)
    publication = backtest_authority._VerifiedPublication(_read_authority_row(result), result)
    monkeypatch.setattr(
        backtest_query_impl, "_verify_published_backtest", lambda *_args: publication
    )

    first_steps = backtest_reads.get_backtest_steps(
        object(), result.backtest_result_sha256, limit=1
    )
    assert first_steps.items[0].split == "IN_SAMPLE"
    assert first_steps.items[0].net_return.numerator == "99"
    assert first_steps.next_cursor is not None
    second_steps = backtest_reads.get_backtest_steps(
        object(), result.backtest_result_sha256, limit=1, cursor=first_steps.next_cursor
    )
    assert second_steps.items[0].split == "OUT_OF_SAMPLE"
    assert second_steps.items[0].net_return.numerator == "-101"
    with pytest.raises(ValueError, match="cursor"):
        backtest_reads.get_backtest_steps(
            object(),
            result.backtest_result_sha256,
            limit=1,
            cursor=first_steps.next_cursor,
            split="OUT_OF_SAMPLE",
        )

    first_fills = backtest_reads.get_backtest_fills(
        object(), result.backtest_result_sha256, 1, limit=1
    )
    assert first_fills.items[0].short_code == "000001"
    assert first_fills.items[0].target_weight.numerator == "1"
    assert first_fills.items[0].target_weight.denominator == "2"
    assert first_fills.items[0].gross_contribution.numerator == "1"
    assert first_fills.next_cursor is not None
    second_fills = backtest_reads.get_backtest_fills(
        object(),
        result.backtest_result_sha256,
        1,
        limit=1,
        cursor=first_fills.next_cursor,
    )
    assert second_fills.items[0].short_code == "000002"
    with pytest.raises(ValueError, match="cursor"):
        backtest_reads.get_backtest_fills(
            object(),
            result.backtest_result_sha256,
            1,
            limit=1,
            cursor=first_fills.next_cursor,
            market="KOSDAQ",
        )

    equity = backtest_reads.get_backtest_equity(object(), result.backtest_result_sha256)
    assert [point.sequence_index for point in equity.items] == [0, 1, 2]
    assert equity.items[0].label == "Start"
    assert equity.items[0].execution_date is None
    assert equity.items[0].equity.numerator == "1"
    assert equity.items[0].equity.denominator == "1"
    assert equity.items[2].drawdown == backtest_authority._signed(result.steps[1].drawdown)


def test_phase11c_full_persisted_child_integrity_rejects_any_mismatch(
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    result = _simulate(_definition(tied_rankings), tied_rankings)
    expected_steps = [
        backtest_authority._step_persistence_values(result, step) for step in result.steps
    ]
    expected_fills = [
        backtest_authority._fill_persistence_values(result, step, fill)
        for step in result.steps
        for fill in step.fills
    ]

    class ResultRows:
        def __init__(self, row: dict[str, object] | None = None, rows=None) -> None:
            self.row = row
            self.rows = rows or []

        def mappings(self) -> ResultRows:
            return self

        def one(self) -> dict[str, object]:
            assert self.row is not None
            return self.row

        def all(self) -> list[dict[str, object]]:
            return self.rows

    class FakeSession:
        def __init__(self, step_rows, fill_rows) -> None:
            step_bytes = sum(len(row["canonical_step"]) for row in step_rows)
            fill_bytes = sum(len(row["canonical_fill"]) for row in fill_rows)
            self.results = iter(
                (
                    ResultRows({"step_count": len(step_rows), "step_bytes": step_bytes}),
                    ResultRows({"fill_count": len(fill_rows), "fill_bytes": fill_bytes}),
                    ResultRows(rows=step_rows),
                    ResultRows(rows=fill_rows),
                )
            )

        def execute(self, _statement):
            return next(self.results)

    backtest_authority._verify_persisted_children(
        FakeSession(expected_steps, expected_fills),  # type: ignore[arg-type]
        result,
    )

    for step_field in (
        "step_index",
        "signal_ranking_snapshot_sha256",
        "execution_ranking_snapshot_sha256",
        "split",
        "drawdown_numerator",
        "step_sha256",
        "canonical_step",
    ):
        corrupted_steps = [dict(row) for row in expected_steps]
        corrupted_steps[0][step_field] = "CORRUPTED"
        with pytest.raises(ResearchIntegrityError):
            backtest_authority._verify_persisted_children(
                FakeSession(corrupted_steps, expected_fills),  # type: ignore[arg-type]
                result,
            )

    for fill_field in (
        "market",
        "short_code",
        "signal_rank",
        "entry_open",
        "price_evidence_sha256",
        "gross_numerator",
        "fill_sha256",
        "canonical_fill",
    ):
        corrupted_fills = [dict(row) for row in expected_fills]
        corrupted_fills[0][fill_field] = "CORRUPTED"
        with pytest.raises(ResearchIntegrityError):
            backtest_authority._verify_persisted_children(
                FakeSession(expected_steps, corrupted_fills),  # type: ignore[arg-type]
                result,
            )


class _ExecutionDatasetSession:
    def __init__(self, dataset_count: int, step_count: int) -> None:
        self.rows = [
            {"execution_dataset_id": f"dataset.{index:05d}", "execution_dataset_version": "v1"}
            for index in range(dataset_count)
        ]
        self.step_count = step_count
        self.fetched_count = 0

    def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        assert "SELECT DISTINCT" in str(compiled)
        assert "ORDER BY" in str(compiled)
        assert "LIMIT %(param_1)s" in str(compiled)
        assert compiled.params["backtest_result_sha256_1"] == "a" * 64
        limit = compiled.params["param_1"]
        assert limit == self.step_count + 1
        assert limit <= backtest_reads.MAX_BACKTEST_STEPS + 1
        fetched = self.rows[:limit]
        self.fetched_count = len(fetched)
        return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: fetched))


@pytest.mark.parametrize(
    ("dataset_count", "step_count"),
    (
        (101, 101),
        (101, backtest_reads.MAX_BACKTEST_STEPS),
        (backtest_reads.MAX_BACKTEST_STEPS, backtest_reads.MAX_BACKTEST_STEPS),
    ),
)
def test_phase11c_execution_datasets_above_100_use_bounded_step_count(
    dataset_count: int, step_count: int
) -> None:
    session = _ExecutionDatasetSession(dataset_count, step_count)
    keys = backtest_authority._execution_dataset_keys(
        session,
        "a" * 64,
        step_count,  # type: ignore[arg-type]
    )
    assert keys == [
        (row["execution_dataset_id"], row["execution_dataset_version"]) for row in session.rows
    ]
    assert session.fetched_count == dataset_count


@pytest.mark.parametrize("step_count", (2, 101, backtest_reads.MAX_BACKTEST_STEPS))
def test_phase11c_execution_dataset_overflow_is_detected_without_unbounded_fetch(
    step_count: int,
) -> None:
    session = _ExecutionDatasetSession(step_count + 2, step_count)
    with pytest.raises(ResearchIntegrityError, match="dataset count exceeds step count"):
        backtest_authority._execution_dataset_keys(
            session,
            "a" * 64,
            step_count,  # type: ignore[arg-type]
        )
    assert session.fetched_count == step_count + 1


def test_phase11c_execution_datasets_require_nonempty_identities() -> None:
    session = _ExecutionDatasetSession(0, 2)
    with pytest.raises(ResearchIntegrityError, match="identities are missing"):
        backtest_authority._execution_dataset_keys(
            session,
            "a" * 64,
            2,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("step_count", (0, -1, True))
def test_phase11c_execution_dataset_invalid_step_count_rejected_before_query(step_count) -> None:
    with pytest.raises(ResearchIntegrityError, match="step count is invalid"):
        backtest_authority._execution_dataset_keys(object(), "a" * 64, step_count)


def test_phase11c_execution_dataset_read_bound_rejected_before_query() -> None:
    with pytest.raises(backtest_reads.BacktestReadLimitError, match="step count exceeds"):
        backtest_authority._execution_dataset_keys(
            object(), "a" * 64, backtest_reads.MAX_BACKTEST_STEPS + 1
        )


def test_phase11c_later_ranking_restriction_and_read_bounds_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
    tied_rankings: tuple[backtesting._AuthoritativeRanking, ...],
) -> None:
    result = _simulate(_definition(tied_rankings), tied_rankings)
    checked: list[str] = []

    def ranking_detail(_session: object, ranking_sha: str) -> SimpleNamespace:
        checked.append(ranking_sha)
        if ranking_sha == result.ranking_sequence[2].ranking_snapshot_sha256:
            raise backtest_authority._ResearchNotFound
        return SimpleNamespace(
            as_of_date=next(
                reference.as_of_date
                for reference in result.ranking_sequence
                if reference.ranking_snapshot_sha256 == ranking_sha
            ),
            dataset_id="dataset.synthetic",
            dataset_version="v1",
            factor_dataset_id="factor.synthetic",
            factor_dataset_version="v1",
            universe_dataset_id="universe.synthetic",
            universe_dataset_version="v1",
        )

    monkeypatch.setattr(backtest_authority, "get_ranking_detail", ranking_detail)
    with pytest.raises(backtest_authority._ResearchNotFound):
        backtest_authority._dataset_keys_from_rankings(object(), result.ranking_sequence)
    assert checked == [
        result.ranking_sequence[0].ranking_snapshot_sha256,
        result.ranking_sequence[1].ranking_snapshot_sha256,
        result.ranking_sequence[2].ranking_snapshot_sha256,
    ]

    with pytest.raises(backtest_reads.BacktestReadLimitError):
        backtest_authority._checked_blob(
            {"canonical_result_size": backtest_reads.MAX_CANONICAL_RESULT_BYTES + 1},
            "canonical_result",
        )
    over_steps = canonical_json_bytes(
        {"steps": [{"fills": []}] * (backtest_reads.MAX_BACKTEST_STEPS + 1), "ranking_sequence": []}
    )
    with pytest.raises(backtest_reads.BacktestReadLimitError, match="step or Ranking count"):
        backtest_authority._canonical_result(over_steps)
    over_fills = canonical_json_bytes(
        {
            "steps": [{"fills": [{}] * (backtest_reads.MAX_BACKTEST_TOTAL_FILLS + 1)}],
            "ranking_sequence": [],
        }
    )
    with pytest.raises(backtest_reads.BacktestReadLimitError, match="fill count"):
        backtest_authority._canonical_result(over_fills)
