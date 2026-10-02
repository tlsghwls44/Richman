"""Bounded, currently authorized Portfolio history and exact child pages."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from core.market_data.persistence import portfolio_snapshots as table
from core.market_data.portfolio import ExactPortfolioRational
from core.read_models.portfolio_authority import ReadBudget, VerifiedPortfolio, verify_portfolio
from core.read_models.portfolio_contracts import (
    HISTORY_CANDIDATE_SCAN_LIMIT,
    PortfolioConstraintsDto,
    PortfolioDefinitionDto,
    PortfolioDeltaDto,
    PortfolioDeltaPage,
    PortfolioDetail,
    PortfolioHistory,
    PortfolioHistoryItem,
    PortfolioHoldingDto,
    PortfolioHoldingPage,
    PortfolioReadLimitError,
    PortfolioSectorDto,
    PortfolioSectorPage,
)
from core.read_models.research_common import (
    ExactRationalValue,
    ResearchNotFound,
    _cursor_decode,
    _cursor_encode,
    _normalized_text,
)

_HISTORY = "published-portfolio-snapshots"
_SYMBOL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


def exact(value: ExactPortfolioRational) -> ExactRationalValue:
    return ExactRationalValue(numerator=str(value.numerator), denominator=str(value.denominator))


def history_item(publication: VerifiedPortfolio) -> PortfolioHistoryItem:
    snapshot = publication.snapshot
    return PortfolioHistoryItem(
        portfolio_snapshot_sha256=snapshot.portfolio_snapshot_sha256,
        portfolio_id=snapshot.portfolio_id,
        portfolio_version=snapshot.portfolio_version,
        as_of_date=snapshot.as_of_date,
        published_at=publication.published_at,
        result_grade=snapshot.result_grade,
    )


def get_portfolio_history(
    session: Session,
    *,
    limit: int = 25,
    cursor: str | None = None,
    portfolio_id: str | None = None,
    portfolio_version: str | None = None,
    as_of_date: date | None = None,
    result_grade: str | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
) -> PortfolioHistory:
    if not 1 <= limit <= 50:
        raise ValueError("Invalid history limit")
    portfolio_id = _normalized_text(portfolio_id)
    portfolio_version = _normalized_text(portfolio_version)
    if any(
        value is not None and not _SYMBOL.fullmatch(value)
        for value in (portfolio_id, portfolio_version)
    ):
        raise ValueError("Invalid Portfolio filter")
    if result_grade not in (None, "BOUNDED_RESEARCH_PORTFOLIO"):
        raise ValueError("Invalid Portfolio grade")
    if published_from and published_to and published_from > published_to:
        raise ValueError("Inverted publication range")
    filters: dict[str, Any] = {
        "portfolio_id": portfolio_id,
        "portfolio_version": portfolio_version,
        "as_of_date": as_of_date.isoformat() if as_of_date else None,
        "result_grade": result_grade,
        "published_from": published_from.isoformat() if published_from else None,
        "published_to": published_to.isoformat() if published_to else None,
    }
    last = _cursor_decode(cursor, parent_sha=_HISTORY, filters=filters, last_length=2)
    statement = select(table.c.portfolio_snapshot_sha256, table.c.published_at).where(
        table.c.publication_state == "PUBLISHED"
    )
    for name in ("portfolio_id", "portfolio_version", "as_of_date", "result_grade"):
        value = as_of_date if name == "as_of_date" else filters[name]
        if value is not None:
            statement = statement.where(table.c[name] == value)
    if published_from:
        statement = statement.where(
            table.c.published_at >= datetime.combine(published_from, time.min, UTC)
        )
    if published_to:
        # datetime/date.max is handled without overflowing the inclusive endpoint.
        end = datetime.combine(published_to, time.max, UTC)
        statement = statement.where(table.c.published_at <= end)
    budget = ReadBudget()
    if last:
        try:
            stamp = datetime.fromisoformat(last[0].replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("Invalid cursor timestamp") from None
        if stamp.tzinfo is None or stamp.utcoffset() != timedelta(0):
            raise ValueError("Invalid cursor timestamp")
        anchor = history_item(verify_portfolio(session, last[1], budget))
        if (
            anchor.published_at != stamp
            or any(
                value is not None and getattr(anchor, key) != value
                for key, value in (
                    ("portfolio_id", portfolio_id),
                    ("portfolio_version", portfolio_version),
                    ("as_of_date", as_of_date),
                    ("result_grade", result_grade),
                )
            )
            or (published_from and stamp.date() < published_from)
            or (published_to and stamp.date() > published_to)
        ):
            raise ValueError("Cursor is outside filtered history")
        statement = statement.where(
            or_(
                table.c.published_at < stamp,
                and_(table.c.published_at == stamp, table.c.portfolio_snapshot_sha256 > last[1]),
            )
        )
    rows = (
        session.execute(
            statement.order_by(
                table.c.published_at.desc(), table.c.portfolio_snapshot_sha256.asc()
            ).limit(HISTORY_CANDIDATE_SCAN_LIMIT)
        )
        .mappings()
        .all()
    )
    visible: list[PortfolioHistoryItem] = []
    for row in rows:
        try:
            item = history_item(verify_portfolio(session, row["portfolio_snapshot_sha256"], budget))
        except ResearchNotFound:
            continue
        visible.append(item)
        if len(visible) > limit:
            break
    if len(rows) == HISTORY_CANDIDATE_SCAN_LIMIT and len(visible) <= limit:
        raise PortfolioReadLimitError("Cannot safely continue bounded Portfolio history")
    next_cursor = None
    if len(visible) > limit:
        tail = visible[limit - 1]
        next_cursor = _cursor_encode(
            _HISTORY,
            filters,
            [
                tail.published_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                tail.portfolio_snapshot_sha256,
            ],
        )
    return PortfolioHistory(items=tuple(visible[:limit]), next_cursor=next_cursor)


def get_portfolio_detail(session: Session, sha: str) -> PortfolioDetail:
    publication = verify_portfolio(session, sha)
    snapshot = publication.snapshot
    definition = snapshot.definition
    fields = definition.model_dump(
        exclude={"contract_version", "portfolio_id", "portfolio_version", "result_grade"}
    )
    for name in ("top_k", "initial_cash_krw", "minimum_cash_reserve_krw"):
        fields[name] = str(fields[name])
    for name in ("max_single_name_weight", "max_sector_weight", "max_turnover"):
        fields[name] = exact(getattr(definition, name))
    summary = snapshot.constraint_summary.model_dump(exclude={"contract_version"})
    for name in ("selected_count", "sector_count", "delta_count"):
        summary[name] = str(summary[name])
    return PortfolioDetail(
        **history_item(publication).model_dump(),
        definition=PortfolioDefinitionDto(definition_sha256=snapshot.definition_sha256, **fields),
        constraint_summary=PortfolioConstraintsDto(**summary),
        pretrade_equity_krw=str(snapshot.pretrade_equity_krw),
        previous_cash_krw=None
        if snapshot.previous_cash_krw is None
        else str(snapshot.previous_cash_krw),
        investable_budget_krw=str(snapshot.investable_budget_krw),
        ideal_target_notional_krw=exact(snapshot.ideal_target_notional_krw),
        ending_cash_krw=str(snapshot.ending_cash_krw),
        cash_weight=exact(snapshot.cash_weight),
        gross_trade_notional_krw=str(snapshot.gross_trade_notional_krw),
        turnover=exact(snapshot.turnover),
        holding_count=str(len(snapshot.holdings)),
        sector_count=str(len(snapshot.sector_weights)),
        delta_count=str(len(snapshot.rebalance_deltas)),
        ranking_snapshot_sha256=snapshot.ranking_snapshot_sha256,
        sector_regime_snapshot_sha256=snapshot.sector_regime_snapshot_sha256,
        previous_portfolio_snapshot_sha256=snapshot.previous_portfolio_snapshot_sha256,
        dataset_id=snapshot.dataset_id,
        dataset_version=snapshot.dataset_version,
        manifest_sha256=snapshot.manifest_sha256,
        materialization_sha256=snapshot.materialization_sha256,
        universe_id=snapshot.universe_id,
        universe_version=snapshot.universe_version,
    )


def _child_page(
    session: Session,
    sha: str,
    collection: str,
    *,
    limit: int,
    cursor: str | None,
    market: str | None = None,
    short_code: str | None = None,
    source_sector_label: str | None = None,
) -> tuple[list[Any], str | None]:
    if not 1 <= limit <= 100:
        raise ValueError("Invalid child limit")
    market = _normalized_text(market, upper=True)
    short_code = _normalized_text(short_code)
    if market not in (None, "KOSPI", "KOSDAQ"):
        raise ValueError("Invalid market")
    if source_sector_label is not None and not source_sector_label.strip():
        raise ValueError("Invalid exact sector label")
    filters: dict[str, object] = {
        "collection": collection,
        "market": market,
        "short_code": short_code,
        "source_sector_label": source_sector_label,
    }
    last = _cursor_decode(
        cursor,
        parent_sha=sha,
        filters=filters,
        last_length=1 if collection == "sector_weights" else 2,
    )
    snapshot = verify_portfolio(session, sha).snapshot
    values = list(getattr(snapshot, collection))

    def key(item: Any) -> list[str]:
        return (
            [item.source_sector_label]
            if collection == "sector_weights"
            else [item.market.value, item.short_code]
        )

    values = [
        item
        for item in values
        if (market is None or item.market.value == market)
        and (short_code is None or item.short_code == short_code)
        and (source_sector_label is None or item.source_sector_label == source_sector_label)
    ]
    values.sort(key=key)
    if last is not None and not any(key(item) == last for item in values):
        raise ValueError("Cursor key is outside filtered collection")
    page = [item for item in values if last is None or key(item) > last][: limit + 1]
    next_cursor = _cursor_encode(sha, filters, key(page[limit - 1])) if len(page) > limit else None
    return page[:limit], next_cursor


def get_portfolio_holdings(
    session: Session,
    sha: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
) -> PortfolioHoldingPage:
    items, next_cursor = _child_page(
        session, sha, "holdings", limit=limit, cursor=cursor, market=market, short_code=short_code
    )
    return PortfolioHoldingPage(
        items=tuple(
            PortfolioHoldingDto(
                market=item.market.value,
                short_code=item.short_code,
                standard_code=item.standard_code,
                signal_rank=str(item.signal_rank),
                source_ranking_entry_sha256=item.source_ranking_entry_sha256,
                source_sector_label=item.source_sector_label,
                sector_assignment_sha256=item.sector_assignment_sha256,
                target_quantity=str(item.target_quantity),
                holding_value_krw=str(item.holding_value_krw),
                realized_weight=exact(item.realized_weight),
                holding_sha256=item.holding_sha256,
                reference_date=item.reference_price.requested_date,
                reference_close_krw=str(item.reference_price.close_krw),
                daily_evidence_sha256=item.reference_price.daily_evidence_sha256,
            )
            for item in items
        ),
        next_cursor=next_cursor,
    )


def get_portfolio_sector_weights(
    session: Session,
    sha: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    source_sector_label: str | None = None,
) -> PortfolioSectorPage:
    items, next_cursor = _child_page(
        session,
        sha,
        "sector_weights",
        limit=limit,
        cursor=cursor,
        source_sector_label=source_sector_label,
    )
    return PortfolioSectorPage(
        items=tuple(
            PortfolioSectorDto(
                source_sector_label=item.source_sector_label,
                holding_value_krw=str(item.holding_value_krw),
                realized_weight=exact(item.realized_weight),
                sector_weight_sha256=item.sector_weight_sha256,
            )
            for item in items
        ),
        next_cursor=next_cursor,
    )


def get_portfolio_rebalance_deltas(
    session: Session,
    sha: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
) -> PortfolioDeltaPage:
    items, next_cursor = _child_page(
        session,
        sha,
        "rebalance_deltas",
        limit=limit,
        cursor=cursor,
        market=market,
        short_code=short_code,
    )
    return PortfolioDeltaPage(
        items=tuple(
            PortfolioDeltaDto(
                market=item.market.value,
                short_code=item.short_code,
                current_quantity=str(item.current_quantity),
                target_quantity=str(item.target_quantity),
                quantity_delta=str(item.quantity_delta),
                absolute_delta_notional_krw=str(item.absolute_delta_notional_krw),
                delta_sha256=item.delta_sha256,
                reference_date=item.reference_price.requested_date,
                reference_close_krw=str(item.reference_price.close_krw),
                daily_evidence_sha256=item.reference_price.daily_evidence_sha256,
            )
            for item in items
        ),
        next_cursor=next_cursor,
    )
