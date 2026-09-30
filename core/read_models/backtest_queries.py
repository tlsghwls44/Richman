"""History, detail, step, fill, and equity read queries."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.orm import Session

from core.market_data.backtesting import BacktestSplit
from core.market_data.persistence import backtest_fills, backtest_runs, backtest_steps
from core.read_models.backtest_authority import (
    _SHA256,
    _limited_bytes,
    _ResearchNotFound,
    _signed,
    _VerifiedPublication,
    _verify_history_authority,
    _verify_published_backtest,
)
from core.read_models.backtest_contracts import (
    _POSITIVE_DECIMAL,
    _SYMBOL,
    MAX_BACKTEST_STEPS,
    BacktestDefinitionDto,
    BacktestDetail,
    BacktestEquity,
    BacktestEquityPoint,
    BacktestFillDto,
    BacktestFillPage,
    BacktestHistory,
    BacktestHistoryItem,
    BacktestMetricsDto,
    BacktestRankingRef,
    BacktestStepDto,
    BacktestStepPage,
    ExactRationalValue,
    SignedExactRationalValue,
)
from core.read_models.research_common import (
    _cursor_decode,
    _cursor_encode,
    _normalized_text,
    _rows,
)

_BACKTEST_HISTORY_PARENT = "published-backtests"


def get_backtest_history(
    session: Session,
    *,
    limit: int = 25,
    cursor: str | None = None,
    backtest_id: str | None = None,
    backtest_version: str | None = None,
    result_grade: str | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
) -> BacktestHistory:
    if not 1 <= limit <= 50:
        raise ValueError("Backtest history limit is outside the supported bound")
    backtest_id = _normalized_text(backtest_id)
    backtest_version = _normalized_text(backtest_version)
    if backtest_id is not None and not _SYMBOL.fullmatch(backtest_id):
        raise ValueError("Backtest ID filter is malformed")
    if backtest_version is not None and not _SYMBOL.fullmatch(backtest_version):
        raise ValueError("Backtest version filter is malformed")
    if result_grade is not None and result_grade != "BOUNDED_SYNTHETIC_BACKTEST":
        raise ValueError("Backtest result grade is unsupported")
    if published_from is not None and published_to is not None and published_from > published_to:
        raise ValueError("Backtest publication date range is inverted")
    filters: dict[str, object] = {
        "backtest_id": backtest_id,
        "backtest_version": backtest_version,
        "result_grade": result_grade,
        "published_from": published_from.isoformat() if published_from else None,
        "published_to": published_to.isoformat() if published_to else None,
    }
    last = _cursor_decode(
        cursor,
        parent_sha=_BACKTEST_HISTORY_PARENT,
        filters=filters,
        last_length=2,
    )
    after_published_at: datetime | None = None
    after_sha: str | None = None
    if last is not None:
        try:
            after_published_at = datetime.fromisoformat(last[0].replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("Backtest cursor timestamp is malformed") from exc
        if after_published_at.tzinfo is None or not _SHA256.fullmatch(last[1]):
            raise ValueError("Backtest cursor key is malformed")
        after_sha = last[1]

    definition_size, definition_bytes = _limited_bytes(
        backtest_runs.c.canonical_definition,
        label="canonical_definition",
    )
    sequence_size, sequence_bytes = _limited_bytes(
        backtest_runs.c.canonical_ranking_sequence,
        label="canonical_ranking_sequence",
    )
    persisted_steps = (
        select(func.count(backtest_steps.c.step_index))
        .where(backtest_steps.c.backtest_result_sha256 == backtest_runs.c.backtest_result_sha256)
        .scalar_subquery()
        .label("persisted_step_count")
    )
    persisted_fills = (
        select(func.count(backtest_fills.c.short_code))
        .where(backtest_fills.c.backtest_result_sha256 == backtest_runs.c.backtest_result_sha256)
        .scalar_subquery()
        .label("persisted_fill_count")
    )
    canonical_result_size = func.length(backtest_runs.c.canonical_result).label(
        "canonical_result_size"
    )
    statement = select(
        backtest_runs.c.backtest_result_sha256,
        backtest_runs.c.backtest_id,
        backtest_runs.c.backtest_version,
        backtest_runs.c.definition_sha256,
        definition_size,
        definition_bytes,
        backtest_runs.c.ranking_sequence_sha256,
        sequence_size,
        sequence_bytes,
        backtest_runs.c.result_grade,
        backtest_runs.c.step_count,
        backtest_runs.c.publication_state,
        backtest_runs.c.published_at,
        persisted_steps,
        persisted_fills,
        canonical_result_size,
    ).where(backtest_runs.c.publication_state == "PUBLISHED")
    if backtest_id is not None:
        statement = statement.where(backtest_runs.c.backtest_id == backtest_id)
    if backtest_version is not None:
        statement = statement.where(backtest_runs.c.backtest_version == backtest_version)
    if result_grade is not None:
        statement = statement.where(backtest_runs.c.result_grade == result_grade)
    if published_from is not None:
        start_at = datetime.combine(published_from, datetime.min.time(), UTC)
        statement = statement.where(backtest_runs.c.published_at >= start_at)
    if published_to is not None:
        day_after = published_to + timedelta(days=1)
        end_at = datetime.combine(day_after, datetime.min.time(), UTC)
        statement = statement.where(backtest_runs.c.published_at < end_at)
    if after_published_at is not None and after_sha is not None:
        statement = statement.where(
            or_(
                backtest_runs.c.published_at < after_published_at,
                and_(
                    backtest_runs.c.published_at == after_published_at,
                    backtest_runs.c.backtest_result_sha256 > after_sha,
                ),
            )
        )
    rows = _rows(
        session,
        statement.order_by(
            backtest_runs.c.published_at.desc(),
            backtest_runs.c.backtest_result_sha256.asc(),
        ).limit(101),
    )
    visible: list[BacktestHistoryItem] = []
    checked_rows: list[RowMapping] = []
    for row in rows:
        item = _verify_history_authority(session, row)
        checked_rows.append(row)
        if item is not None:
            visible.append(item)
        if len(visible) == limit + 1:
            break

    has_more = len(visible) > limit or len(rows) > len(checked_rows) or len(rows) == 101
    next_cursor = None
    if has_more and checked_rows:
        if len(visible) > limit:
            cursor_row = checked_rows[-1]
            visible = visible[:limit]
            cursor_row = next(
                row
                for row in checked_rows
                if row["backtest_result_sha256"] == visible[-1].result_sha256
            )
        else:
            cursor_row = checked_rows[-1]
        stamp = cursor_row["published_at"].astimezone(UTC).isoformat().replace("+00:00", "Z")
        next_cursor = _cursor_encode(
            _BACKTEST_HISTORY_PARENT,
            filters,
            [stamp, str(cursor_row["backtest_result_sha256"])],
        )
    return BacktestHistory(items=tuple(visible[:limit]), next_cursor=next_cursor)


def _detail_dto(publication: _VerifiedPublication) -> BacktestDetail:
    result = publication.result
    definition = result.definition
    return BacktestDetail(
        result_sha256=result.backtest_result_sha256,
        backtest_id=definition.backtest_id,
        backtest_version=definition.backtest_version,
        definition_sha256=definition.definition_sha256,
        published_at=publication.row["published_at"],
        result_grade=result.result_grade,
        step_count=len(result.steps),
        definition=BacktestDefinitionDto(
            selection_policy=definition.selection_policy,
            top_k=definition.top_k,
            fill_policy=definition.fill_policy,
            cost_policy=definition.cost_policy,
            entry_cost_bps=str(definition.entry_cost_bps),
            exit_cost_bps=str(definition.exit_cost_bps),
            oos_start_signal_date=definition.oos_start_signal_date,
            ranking_sequence=tuple(
                BacktestRankingRef(
                    ranking_sha256=item.ranking_snapshot_sha256,
                    as_of_date=item.as_of_date,
                )
                for item in result.ranking_sequence
            ),
        ),
        overall=_metrics_dto(result.overall_metrics),
        in_sample=_metrics_dto(result.is_metrics),
        out_of_sample=_metrics_dto(result.oos_metrics),
    )


def _metrics_dto(metrics: Any) -> BacktestMetricsDto:
    return BacktestMetricsDto(
        step_count=metrics.step_count,
        selected_count=metrics.selected_count,
        fill_count=metrics.fill_count,
        gross_return=_signed(metrics.gross_return),
        cost_total=_signed(metrics.cost_total),
        net_return=_signed(metrics.net_return),
        max_drawdown=_signed(metrics.max_drawdown),
    )


def get_backtest_detail(session: Session, result_sha256: str) -> BacktestDetail:
    return _detail_dto(_verify_published_backtest(session, result_sha256))


def _step_dto(step: Any) -> BacktestStepDto:
    return BacktestStepDto(
        step_index=step.step_index,
        signal_ranking_snapshot_sha256=step.signal_ranking_snapshot_sha256,
        signal_date=step.signal_date,
        execution_ranking_snapshot_sha256=step.execution_ranking_snapshot_sha256,
        execution_date=step.execution_date,
        split=step.split.value,
        selected_count=len(step.targets),
        fill_count=len(step.fills),
        gross_return=_signed(step.gross_return),
        cost=_signed(step.cost),
        net_return=_signed(step.net_return),
        equity_before=_signed(step.equity_before),
        equity_after=_signed(step.equity_after),
        cumulative_return=_signed(step.cumulative_return),
        peak_equity=_signed(step.peak_equity),
        drawdown=_signed(step.drawdown),
    )


def get_backtest_steps(
    session: Session,
    result_sha256: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    split: str | None = None,
    signal_date_from: date | None = None,
    signal_date_to: date | None = None,
) -> BacktestStepPage:
    if not 1 <= limit <= 100:
        raise ValueError("Backtest step page limit is outside the supported bound")
    if split is not None and split not in {item.value for item in BacktestSplit}:
        raise ValueError("Backtest split filter is invalid")
    if (
        signal_date_from is not None
        and signal_date_to is not None
        and signal_date_from > signal_date_to
    ):
        raise ValueError("Backtest signal date range is inverted")
    publication = _verify_published_backtest(session, result_sha256)
    filters: dict[str, object] = {
        "split": split,
        "signal_date_from": signal_date_from.isoformat() if signal_date_from else None,
        "signal_date_to": signal_date_to.isoformat() if signal_date_to else None,
    }
    last = _cursor_decode(cursor, parent_sha=result_sha256, filters=filters, last_length=1)
    after_index: int | None = None
    if last is not None:
        if not _POSITIVE_DECIMAL.fullmatch(last[0]):
            raise ValueError("Backtest step cursor index is malformed")
        after_index = int(last[0])
        if after_index > MAX_BACKTEST_STEPS:
            raise ValueError("Backtest step cursor index exceeds the read bound")
        previous = next(
            (step for step in publication.result.steps if step.step_index == after_index),
            None,
        )
        if (
            previous is None
            or (split is not None and previous.split.value != split)
            or (signal_date_from is not None and previous.signal_date < signal_date_from)
            or (signal_date_to is not None and previous.signal_date > signal_date_to)
        ):
            raise ValueError("Backtest step cursor is outside the filtered collection")
    selected = [
        step
        for step in publication.result.steps
        if (split is None or step.split.value == split)
        and (signal_date_from is None or step.signal_date >= signal_date_from)
        and (signal_date_to is None or step.signal_date <= signal_date_to)
        and (after_index is None or step.step_index > after_index)
    ]
    page = selected[: limit + 1]
    has_more = len(page) > limit
    items = page[:limit]
    next_cursor = None
    if has_more and items:
        next_cursor = _cursor_encode(
            result_sha256,
            filters,
            [str(items[-1].step_index)],
        )
    return BacktestStepPage(items=tuple(_step_dto(step) for step in items), next_cursor=next_cursor)


def _fill_dto(fill: Any) -> BacktestFillDto:
    target = fill.order_intent.target
    return BacktestFillDto(
        market=target.market.value,
        short_code=target.short_code,
        signal_rank=str(target.signal_rank),
        target_weight=ExactRationalValue(
            numerator=str(target.target_weight.numerator),
            denominator=str(target.target_weight.denominator),
        ),
        entry_open=str(fill.entry_open),
        exit_close=str(fill.exit_close),
        entry_cost_bps=str(fill.entry_cost_bps),
        exit_cost_bps=str(fill.exit_cost_bps),
        gross_contribution=_signed(fill.gross_contribution),
        cost_contribution=_signed(fill.cost_contribution),
        net_contribution=_signed(fill.net_contribution),
    )


def get_backtest_fills(
    session: Session,
    result_sha256: str,
    step_index: int,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
) -> BacktestFillPage:
    if not 1 <= limit <= 100:
        raise ValueError("Backtest fill page limit is outside the supported bound")
    if not 1 <= step_index <= MAX_BACKTEST_STEPS:
        raise ValueError("Backtest step index is outside the supported bound")
    market = _normalized_text(market, upper=True)
    short_code = _normalized_text(short_code)
    if market is not None and not re.fullmatch(r"[A-Z0-9_-]{1,32}", market):
        raise ValueError("Backtest market filter is malformed")
    if short_code is not None and not re.fullmatch(r"[A-Za-z0-9._:/+-]{1,32}", short_code):
        raise ValueError("Backtest short code filter is malformed")
    publication = _verify_published_backtest(session, result_sha256)
    step = next(
        (item for item in publication.result.steps if item.step_index == step_index),
        None,
    )
    if step is None:
        raise _ResearchNotFound
    filters: dict[str, object] = {"market": market, "short_code": short_code}
    last = _cursor_decode(
        cursor,
        parent_sha=result_sha256,
        filters={"step_index": step_index, **filters},
        last_length=2,
    )
    if last is not None:
        if not re.fullmatch(r"[A-Z0-9_-]{1,32}", last[0]) or not re.fullmatch(
            r"[A-Za-z0-9._:/+-]{1,32}", last[1]
        ):
            raise ValueError("Backtest fill cursor key is malformed")
        if not any(
            (fill.market.value, fill.short_code) == (last[0], last[1])
            and (market is None or fill.market.value == market)
            and (short_code is None or fill.short_code == short_code)
            for fill in step.fills
        ):
            raise ValueError("Backtest fill cursor is outside the filtered collection")
    ordered = [
        fill
        for fill in step.fills
        if (market is None or fill.market.value == market)
        and (short_code is None or fill.short_code == short_code)
        and (last is None or (fill.market.value, fill.short_code) > (last[0], last[1]))
    ]
    page = ordered[: limit + 1]
    has_more = len(page) > limit
    items = page[:limit]
    next_cursor = None
    if has_more and items:
        tail = items[-1]
        next_cursor = _cursor_encode(
            result_sha256,
            {"step_index": step_index, **filters},
            [tail.market.value, tail.short_code],
        )
    return BacktestFillPage(items=tuple(_fill_dto(item) for item in items), next_cursor=next_cursor)


def get_backtest_equity(session: Session, result_sha256: str) -> BacktestEquity:
    publication = _verify_published_backtest(session, result_sha256)
    points: list[BacktestEquityPoint] = [
        BacktestEquityPoint(
            sequence_index=0,
            label="Start",
            execution_date=None,
            split=None,
            equity=SignedExactRationalValue(numerator="1", denominator="1"),
            cumulative_return=None,
            drawdown=SignedExactRationalValue(numerator="0", denominator="1"),
        )
    ]
    points.extend(
        BacktestEquityPoint(
            sequence_index=step.step_index,
            label=None,
            execution_date=step.execution_date,
            split=step.split.value,
            equity=_signed(step.equity_after),
            cumulative_return=_signed(step.cumulative_return),
            drawdown=_signed(step.drawdown),
        )
        for step in publication.result.steps
    )
    return BacktestEquity(items=tuple(points))
