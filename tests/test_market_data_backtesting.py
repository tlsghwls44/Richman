"""Exact contracts, PIT guards, and deterministic Phase 6 simulation checks."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from inspect import signature
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event

from core.market_data import backtesting
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_sha256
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
