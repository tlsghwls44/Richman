from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from inspect import signature
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from core.market_data.canonical import canonical_json_bytes, canonical_sha256
from core.market_data.contracts import DatasetVersionRef, PinnedDatasetRef
from core.market_data.dataset_publication import DatasetMaterialization
from core.market_data.krx_normalization import (
    KrxDailyNormalizationResult,
    KrxDailyObservation,
    KrxMarket,
    KrxNormalizationLineage,
    KrxTradability,
    KrxTradeActivity,
)
from core.market_data.portfolio import (
    ExactPortfolioRational,
    PortfolioAuthorityError,
    PortfolioConstraintError,
    PortfolioDefinition,
    PortfolioReferencePrice,
    PortfolioSnapshot,
    _decode_persisted_canonical_model,
    _derive_portfolio_snapshot,
    _reference_prices,
    build_portfolio_snapshot,
)

T1 = date(2025, 3, 6)
T2 = date(2025, 3, 7)
RANKING_SHA = "a" * 64
SECTOR_SHA = "b" * 64
DATASET_SHA = "c" * 64
MATERIALIZATION_SHA = "d" * 64


def _definition(**overrides: object) -> PortfolioDefinition:
    values: dict[str, object] = {
        "portfolio_id": "research-book",
        "portfolio_version": "v1",
        "top_k": 2,
        "initial_cash_krw": 1_000,
        "minimum_cash_reserve_krw": 100,
        "max_single_name_weight": ExactPortfolioRational(numerator=2, denominator=5),
        "max_sector_weight": ExactPortfolioRational(numerator=2, denominator=5),
        "max_turnover": ExactPortfolioRational(numerator=1, denominator=1),
    }
    values.update(overrides)
    return PortfolioDefinition(**values)  # type: ignore[arg-type]


def _authority(
    members: tuple[tuple[str, int, str], ...], *, as_of: date = T1
) -> tuple[SimpleNamespace, SimpleNamespace]:
    entries = tuple(
        SimpleNamespace(
            market=KrxMarket.KOSPI,
            short_code=code,
            standard_code=f"STD-{code}",
            rank=rank,
            entry_sha256=canonical_sha256(("entry", code, rank, as_of)),
        )
        for code, rank, _label in members
    )
    assignments = tuple(
        SimpleNamespace(
            market=KrxMarket.KOSPI,
            short_code=code,
            standard_code=f"STD-{code}",
            source_sector_label=label,
            ranking_entry_sha256=entry.entry_sha256,
            assignment_sha256=canonical_sha256(("assignment", code, label, as_of)),
        )
        for entry, (code, _rank, label) in zip(entries, members, strict=True)
    )
    ranking = SimpleNamespace(
        ranking_snapshot_sha256=canonical_sha256(("ranking", tuple(sorted(members)), as_of)),
        as_of_date=as_of,
        entries=entries,
        pinned_dataset=PinnedDatasetRef(
            dataset=DatasetVersionRef(dataset_id="fixture.krx", dataset_version="v1"),
            manifest_sha256=DATASET_SHA,
        ),
        universe=SimpleNamespace(universe_id="fixture-universe", universe_version="v1"),
    )
    sector = SimpleNamespace(
        ranking_snapshot_sha256=ranking.ranking_snapshot_sha256,
        sector_regime_snapshot_sha256=canonical_sha256(("sector", tuple(sorted(members)), as_of)),
        as_of_date=as_of,
        assignments=assignments,
    )
    return ranking, sector


def _prices(
    members: tuple[tuple[str, int, str], ...],
    *,
    as_of: date = T1,
    close_by_code: dict[str, int] | None = None,
    evidence_suffix: str = "0",
) -> dict[tuple[KrxMarket, str], PortfolioReferencePrice]:
    result: dict[tuple[KrxMarket, str], PortfolioReferencePrice] = {}
    for code, _rank, _label in members:
        evidence = canonical_sha256(("price-evidence", code, as_of, evidence_suffix))
        result[(KrxMarket.KOSPI, code)] = PortfolioReferencePrice(
            market=KrxMarket.KOSPI,
            short_code=code,
            requested_date=as_of,
            session_date=as_of,
            close_krw=(close_by_code or {}).get(code, 100),
            dataset_id="fixture.krx",
            dataset_version="v1",
            manifest_sha256=DATASET_SHA,
            materialization_sha256=MATERIALIZATION_SHA,
            daily_capture_id=uuid4(),
            daily_content_sha256=canonical_sha256(("content", code, as_of)),
            daily_capture_identity_sha256=canonical_sha256(("capture", code, as_of)),
            daily_evidence_sha256=evidence,
        )
    return result


def _derive(
    members: tuple[tuple[str, int, str], ...],
    *,
    definition: PortfolioDefinition | None = None,
    as_of: date = T1,
    prices: dict[tuple[KrxMarket, str], PortfolioReferencePrice] | None = None,
    previous=None,
    previous_sha: str | None = None,
):
    ranking, sector = _authority(members, as_of=as_of)
    return _derive_portfolio_snapshot(
        ranking=ranking,  # type: ignore[arg-type]
        sector_regime=sector,  # type: ignore[arg-type]
        definition=definition or _definition(),
        prices=prices or _prices(members, as_of=as_of),
        previous=previous,
        previous_portfolio_snapshot_sha256=previous_sha,
        manifest_digest=DATASET_SHA,
        materialization_digest=MATERIALIZATION_SHA,
    )


def test_definition_rejects_invalid_static_portfolio_inputs() -> None:
    base = {
        "portfolio_id": "research-book",
        "portfolio_version": "v1",
        "top_k": 1,
        "initial_cash_krw": 1_000,
        "minimum_cash_reserve_krw": 100,
        "max_single_name_weight": {"numerator": 1, "denominator": 1},
        "max_sector_weight": {"numerator": 1, "denominator": 1},
        "max_turnover": {"numerator": 0, "denominator": 1},
    }
    invalid = (
        {**base, "initial_cash_krw": 0},
        {**base, "initial_cash_krw": -1},
        {**base, "minimum_cash_reserve_krw": 1_000},
        {**base, "max_single_name_weight": {"numerator": 2, "denominator": 1}},
        {**base, "max_sector_weight": {"numerator": 0, "denominator": 1}},
        {**base, "max_turnover": {"numerator": -1, "denominator": 1}},
        {**base, "top_k": 0},
        {**base, "allocation_policy_version": "HIDDEN_OPTIMIZER"},
        {**base, "result_grade": "BACKTEST_GRADE"},
        {**base, "max_turnover": {"numerator": 0.5, "denominator": 1}},
    )
    for value in invalid:
        with pytest.raises(ValidationError):
            PortfolioDefinition.model_validate(value)


def test_public_builder_revalidates_copied_definition_before_database_access() -> None:
    base = _definition()
    invalid_copies = (
        base.model_copy(update={"initial_cash_krw": 0}),
        base.model_copy(update={"initial_cash_krw": -1}),
        base.model_copy(update={"minimum_cash_reserve_krw": base.initial_cash_krw}),
        base.model_copy(
            update={"max_single_name_weight": ExactPortfolioRational(numerator=2, denominator=1)}
        ),
        base.model_copy(
            update={"max_turnover": ExactPortfolioRational(numerator=-1, denominator=1)}
        ),
        base.model_copy(update={"top_k": 0}),
        base.model_copy(update={"allocation_policy_version": "GREEDY"}),
        base.model_copy(update={"result_grade": "BACKTEST_GRADE"}),
    )
    for definition in invalid_copies:
        with pytest.raises(ValidationError):
            build_portfolio_snapshot(
                engine=object(),  # type: ignore[arg-type]
                store=object(),  # type: ignore[arg-type]
                ranking_snapshot_sha256=RANKING_SHA,
                sector_regime_snapshot_sha256=SECTOR_SHA,
                definition=definition,
            )


def test_public_builder_only_accepts_exact_snapshot_references_and_policy() -> None:
    assert set(signature(build_portfolio_snapshot).parameters) == {
        "engine",
        "store",
        "ranking_snapshot_sha256",
        "sector_regime_snapshot_sha256",
        "definition",
        "previous_portfolio_snapshot_sha256",
    }


def test_top_k_keeps_all_cutoff_ties_and_floor_allocation_is_exact() -> None:
    members = (("000001", 1, "Opaque/sector A"), ("000002", 1, "Opaque/sector B"))
    snapshot = _derive(
        members,
        definition=_definition(
            top_k=1,
            max_single_name_weight=ExactPortfolioRational(numerator=2, denominator=5),
        ),
    )
    assert snapshot.selected_count == 2
    assert [item.target_quantity for item in snapshot.holdings] == [4, 4]
    assert snapshot.ideal_target_notional_krw == ExactPortfolioRational(
        numerator=450, denominator=1
    )
    assert snapshot.ending_cash_krw == 200
    assert snapshot.pretrade_equity_krw == 1_000
    assert (
        sum(item.holding_value_krw for item in snapshot.holdings) + snapshot.ending_cash_krw
        == 1_000
    )
    assert [item.realized_weight for item in snapshot.holdings] == [
        ExactPortfolioRational(numerator=2, denominator=5),
        ExactPortfolioRational(numerator=2, denominator=5),
    ]
    assert snapshot.cash_weight == ExactPortfolioRational(numerator=1, denominator=5)
    assert (
        sum(
            (
                Fraction(item.realized_weight.numerator, item.realized_weight.denominator)
                for item in snapshot.holdings
            ),
            Fraction(0),
        )
        + Fraction(snapshot.cash_weight.numerator, snapshot.cash_weight.denominator)
        == 1
    )


def test_cash_reserve_and_single_sector_boundaries_pass_without_overspend() -> None:
    members = (("000001", 1, "Opaque source label"), ("000002", 2, "Opaque source label"))
    snapshot = _derive(
        members,
        definition=_definition(
            max_sector_weight=ExactPortfolioRational(numerator=4, denominator=5)
        ),
    )
    assert snapshot.sector_weights[0].source_sector_label == "Opaque source label"
    assert snapshot.sector_weights[0].realized_weight == ExactPortfolioRational(
        numerator=4, denominator=5
    )
    assert snapshot.ending_cash_krw == 200
    assert snapshot.ending_cash_krw >= snapshot.definition.minimum_cash_reserve_krw
    assert snapshot.gross_trade_notional_krw == 800
    assert snapshot.turnover == ExactPortfolioRational(numerator=4, denominator=5)


@pytest.mark.parametrize(
    ("members", "overrides", "message"),
    (
        (
            (("000001", 1, "A"), ("000002", 2, "B")),
            {"max_single_name_weight": ExactPortfolioRational(numerator=39, denominator=100)},
            "single-name",
        ),
        (
            (("000001", 1, "same"), ("000002", 2, "same")),
            {"max_sector_weight": ExactPortfolioRational(numerator=79, denominator=100)},
            "source-sector",
        ),
        (
            (("000001", 1, "A"), ("000002", 2, "B")),
            {"max_turnover": ExactPortfolioRational(numerator=79, denominator=100)},
            "turnover",
        ),
    ),
)
def test_constraint_violations_fail_closed(
    members: tuple[tuple[str, int, str], ...],
    overrides: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(PortfolioConstraintError, match=message):
        _derive(members, definition=_definition(**overrides))


def test_zero_quantity_or_empty_selection_fails_closed() -> None:
    one = (("000001", 1, "sector"),)
    with pytest.raises(PortfolioConstraintError, match="zero shares"):
        _derive(
            one,
            definition=_definition(
                top_k=1,
                initial_cash_krw=100,
                minimum_cash_reserve_krw=0,
                max_single_name_weight=ExactPortfolioRational(numerator=1, denominator=1),
                max_sector_weight=ExactPortfolioRational(numerator=1, denominator=1),
                max_turnover=ExactPortfolioRational(numerator=1, denominator=1),
            ),
            prices=_prices(one, close_by_code={"000001": 101}),
        )
    with pytest.raises(PortfolioConstraintError, match="selected no Ranking entries"):
        _derive((("000001", 2, "sector"),), definition=_definition(top_k=1))


def test_genesis_turnover_boundary_and_residual_cash_are_exact() -> None:
    one = (("000001", 1, "sector"),)
    snapshot = _derive(
        one,
        definition=_definition(
            top_k=1,
            initial_cash_krw=100,
            minimum_cash_reserve_krw=10,
            max_single_name_weight=ExactPortfolioRational(numerator=9, denominator=10),
            max_sector_weight=ExactPortfolioRational(numerator=9, denominator=10),
            max_turnover=ExactPortfolioRational(numerator=9, denominator=10),
        ),
        prices=_prices(one, close_by_code={"000001": 90}),
    )
    assert snapshot.holdings[0].target_quantity == 1
    assert snapshot.ending_cash_krw == 10
    assert snapshot.gross_trade_notional_krw == 90
    assert snapshot.turnover == ExactPortfolioRational(numerator=9, denominator=10)
    assert snapshot.previous_portfolio_snapshot_sha256 is None


def test_successor_reprices_previous_holdings_and_emits_union_deltas() -> None:
    previous_members = (("000001", 1, "sector A"), ("000002", 2, "sector B"))
    previous = _derive(previous_members)
    current_members = (("000002", 1, "sector B"), ("000003", 1, "sector C"))
    current_prices = _prices(
        (("000001", 3, "sector A"), *current_members),
        as_of=T2,
        evidence_suffix="T2",
    )
    current = _derive(
        current_members,
        as_of=T2,
        prices=current_prices,
        previous=previous,
        previous_sha=previous.portfolio_snapshot_sha256,
    )
    assert current.previous_cash_krw == previous.ending_cash_krw == 200
    assert current.pretrade_equity_krw == 1_000
    assert [
        (item.short_code, item.current_quantity, item.target_quantity, item.quantity_delta)
        for item in current.rebalance_deltas
    ] == [
        ("000001", 4, 0, -4),
        ("000002", 4, 4, 0),
        ("000003", 0, 4, 4),
    ]
    assert current.gross_trade_notional_krw == 800
    assert current.turnover == ExactPortfolioRational(numerator=4, denominator=5)
    assert current.ending_cash_krw == 200


def test_previous_portfolio_snapshot_decodes_canonical_tags_and_round_trips() -> None:
    snapshot = _derive((("000001", 1, "sector A"), ("000002", 2, "sector B")))
    payload = canonical_json_bytes(snapshot)

    assert b'"$uuid":' in payload
    assert b'"$date":' in payload
    with pytest.raises(ValidationError):
        PortfolioSnapshot.model_validate_json(payload)

    decoded = _decode_persisted_canonical_model(payload, PortfolioSnapshot)
    assert isinstance(decoded.as_of_date, date)
    assert decoded.as_of_date == snapshot.as_of_date == T1
    assert decoded.holdings == snapshot.holdings
    assert decoded.rebalance_deltas == snapshot.rebalance_deltas
    assert decoded.holdings[0].reference_price.requested_date == T1
    assert decoded.holdings[0].reference_price.session_date == T1
    assert (
        decoded.holdings[0].reference_price.daily_capture_id
        == snapshot.holdings[0].reference_price.daily_capture_id
    )
    assert isinstance(decoded.holdings[0].reference_price.daily_capture_id, UUID)
    assert decoded.portfolio_snapshot_sha256 == snapshot.portfolio_snapshot_sha256
    assert canonical_json_bytes(decoded) == payload


def test_persisted_canonical_model_rejects_malformed_or_noncanonical_payloads() -> None:
    with pytest.raises(ValueError, match="malformed canonical UUID tag"):
        _decode_persisted_canonical_model(b'{"$uuid":"NOT-A-UUID"}', PortfolioSnapshot)

    payload = canonical_json_bytes(_derive((("000001", 1, "sector A"), ("000002", 2, "sector B"))))
    with pytest.raises(ValueError, match="canonical bytes are not stable"):
        _decode_persisted_canonical_model(b" " + payload, PortfolioSnapshot)


def test_identity_changes_with_definition_price_evidence_and_previous_snapshot() -> None:
    members = (("000001", 1, "A"), ("000002", 2, "B"))
    base_prices = _prices(members)
    base = _derive(members, prices=base_prices)
    changed_definition = _derive(
        members,
        definition=_definition(max_turnover=ExactPortfolioRational(numerator=99, denominator=100)),
    )
    changed_price = _derive(members, prices=_prices(members, evidence_suffix="changed"))
    reversed_inputs = _derive(members[::-1], prices=dict(reversed(tuple(base_prices.items()))))
    assert base.portfolio_snapshot_sha256 != changed_definition.portfolio_snapshot_sha256
    assert base.portfolio_snapshot_sha256 != changed_price.portfolio_snapshot_sha256
    assert base.portfolio_snapshot_sha256 == reversed_inputs.portfolio_snapshot_sha256

    alternate_previous = _derive(
        members,
        definition=_definition(portfolio_version="v2"),
    )
    current_members = (("000001", 1, "A"), ("000002", 2, "B"))
    first_successor = _derive(
        current_members,
        as_of=T2,
        prices=_prices(current_members, as_of=T2),
        previous=base,
        previous_sha=base.portfolio_snapshot_sha256,
    )
    second_successor = _derive(
        current_members,
        as_of=T2,
        prices=_prices(current_members, as_of=T2),
        previous=alternate_previous,
        previous_sha=alternate_previous.portfolio_snapshot_sha256,
    )
    assert first_successor.portfolio_snapshot_sha256 != second_successor.portfolio_snapshot_sha256


def _daily_result(
    *, requested_date: date, short_code: str, close: int = 100, no_trade: bool = False
) -> KrxDailyNormalizationResult:
    lineage = KrxNormalizationLineage(
        capture_id=uuid4(),
        content_sha256="1" * 64,
        content_length=100,
        resource="kospi_daily_trading",
        requested_business_date=requested_date,
        normalization_version="p2-06-v1",
        validation_evaluation_token=uuid4(),
        validation_rule_set_fingerprint="2" * 64,
    )
    observation = KrxDailyObservation(
        session_date=requested_date,
        short_code=short_code,
        source_name="Fixture",
        provider_market_label="opaque provider market",
        provider_sector_label="opaque provider sector",
        close=close,
        previous_day_difference=0,
        fluctuation_rate=Decimal("0"),
        open=0 if no_trade else close,
        high=0 if no_trade else close,
        low=0 if no_trade else close,
        volume=0 if no_trade else 1,
        trading_value=0 if no_trade else close,
        market_cap=close,
        listed_shares=1,
        trade_activity=KrxTradeActivity.NO_TRADE if no_trade else KrxTradeActivity.TRADED,
        status_annotation="NO_TRADE_OR_SUSPENSION_CANDIDATE" if no_trade else None,
        tradability=KrxTradability.UNKNOWN,
    )
    return KrxDailyNormalizationResult(
        market=KrxMarket.KOSPI,
        lineage=lineage,
        observations=(observation,),
    )


@pytest.mark.parametrize("price_date", (date(2025, 3, 5), date(2025, 3, 7)))
def test_stale_or_future_daily_evidence_cannot_supply_reference_price(price_date: date) -> None:
    ranking = SimpleNamespace(
        as_of_date=T1,
        pinned_dataset=PinnedDatasetRef(
            dataset=DatasetVersionRef(dataset_id="fixture.krx", dataset_version="v1"),
            manifest_sha256=DATASET_SHA,
        ),
    )
    materialization = DatasetMaterialization(
        krx_daily=(_daily_result(requested_date=price_date, short_code="000001"),)
    )
    with pytest.raises(PortfolioAuthorityError, match="missing exact-date"):
        _reference_prices(
            ranking=ranking,  # type: ignore[arg-type]
            materialization=materialization,
            manifest_digest=DATASET_SHA,
            materialization_digest=MATERIALIZATION_SHA,
            needed_keys={(KrxMarket.KOSPI, "000001")},
        )


def test_exact_date_daily_reference_rejects_no_trade_and_preserves_close_evidence() -> None:
    ranking = SimpleNamespace(
        as_of_date=T1,
        pinned_dataset=PinnedDatasetRef(
            dataset=DatasetVersionRef(dataset_id="fixture.krx", dataset_version="v1"),
            manifest_sha256=DATASET_SHA,
        ),
    )
    key = (KrxMarket.KOSPI, "000001")
    materialization = DatasetMaterialization(
        krx_daily=(_daily_result(requested_date=T1, short_code=key[1]),)
    )
    price = _reference_prices(
        ranking=ranking,  # type: ignore[arg-type]
        materialization=materialization,
        manifest_digest=DATASET_SHA,
        materialization_digest=MATERIALIZATION_SHA,
        needed_keys={key},
    )[key]
    assert price.close_krw == 100
    assert price.requested_date == price.session_date == T1
    assert price.materialization_sha256 == MATERIALIZATION_SHA
    no_trade = DatasetMaterialization(
        krx_daily=(_daily_result(requested_date=T1, short_code=key[1], no_trade=True),)
    )
    with pytest.raises(PortfolioAuthorityError, match="NO_TRADE"):
        _reference_prices(
            ranking=ranking,  # type: ignore[arg-type]
            materialization=no_trade,
            manifest_digest=DATASET_SHA,
            materialization_digest=MATERIALIZATION_SHA,
            needed_keys={key},
        )
