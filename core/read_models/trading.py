"""Eight complete-authority, keyset-paginated Trading Core GET projections."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from core.market_data.persistence import portfolio_snapshots
from core.read_models.research_common import (
    ResearchIntegrityError,
    ResearchNotFound,
    _cursor_decode,
    _cursor_encode,
    _normalized_text,
)
from core.read_models.trading_authority import (
    TradingReadBudget,
    VerifiedBatch,
    VerifiedRun,
    exact_sha,
    linked_runs,
    verify_batch,
    verify_order,
    verify_run,
)
from core.read_models.trading_contracts import (
    HISTORY_CANDIDATE_SCAN_LIMIT,
    MAX_DTO_RESPONSE_BYTES,
    OMSOrderReference,
    OrderDetail,
    OrderEventDto,
    OrderEventPage,
    ReconciliationDetail,
    ReconciliationFindingDto,
    ReconciliationFindingPage,
    ReconciliationHistory,
    ReconciliationHistoryItem,
    ReconciliationReference,
    RiskDecisionDto,
    TradingBatchDetail,
    TradingBatchHistory,
    TradingBatchHistoryItem,
    TradingBatchItem,
    TradingBatchItemPage,
    TradingCoreReadLimitError,
    TradingDefinitionDto,
    TradingIntentDto,
)
from core.trading import persistence as db
from core.trading.contracts import (
    OMSEventType,
    OMSState,
    OrderSide,
    ReconciliationFindingType,
    RiskDisposition,
    TradingBatchStatus,
)

_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]*$")


def _bounded[DtoT: BaseModel](dto: DtoT) -> DtoT:
    if len(dto.model_dump_json().encode("utf-8")) > MAX_DTO_RESPONSE_BYTES:
        raise TradingCoreReadLimitError("Allowlisted DTO response bytes exceeded")
    return dto


def _optional_sha(value: str | None) -> str | None:
    return exact_sha(value) if value is not None else None


def _enum(value: str | None, enum_type: Any) -> str | None:
    if value is not None and value not in {item.value for item in enum_type}:
        raise ValueError("Invalid enum filter")
    return value


def _dates(created_from: datetime | None, created_to: datetime | None) -> None:
    if any(
        value is not None and (value.tzinfo is None or value.utcoffset() is None)
        for value in (created_from, created_to)
    ):
        raise ValueError("Creation filters require timezone-aware timestamps")
    if created_from and created_to and created_from > created_to:
        raise ValueError("Inverted creation range")


def _batch_item(value: VerifiedBatch) -> TradingBatchHistoryItem:
    batch = value.batch
    return TradingBatchHistoryItem(
        batch_sha256=batch.batch_sha256,
        portfolio_snapshot_sha256=batch.portfolio_snapshot_sha256,
        definition_sha256=batch.definition_sha256,
        status=batch.status,
        as_of_date=value.portfolio.snapshot.as_of_date,
        created_at=value.created_at,
        result_grade=batch.result_grade,
        intent_count=str(len(batch.intents)),
        risk_decision_count=str(len(batch.risk_decisions)),
        oms_order_count=str(len(batch.oms_orders)),
    )


def _run_item(value: VerifiedRun) -> ReconciliationHistoryItem:
    run = value.run
    return ReconciliationHistoryItem(
        reconciliation_run_sha256=run.reconciliation_run_sha256,
        reconciliation_input_sha256=run.reconciliation_input_sha256,
        reconciliation_policy_version=run.reconciliation_policy_version,
        created_at=value.created_at,
        finding_count=str(len(run.findings)),
        local_order_count=str(len(value.orders)),
        resolved_unknown_count=str(len(run.resolved_unknown_order_sha256s)),
    )


def _history(
    session: Session,
    collection: str,
    filters: dict[str, Any],
    limit: int,
    cursor: str | None,
    verify: Callable[..., Any],
    matches: Callable[[Any], bool],
) -> tuple[list[Any], str | None]:
    if not 1 <= limit <= 50:
        raise ValueError("Invalid history limit")
    filters = {**filters, "limit": limit, "collection": collection}
    last = _cursor_decode(cursor, parent_sha=collection, filters=filters, last_length=2)
    batch_history = collection == "trading-batches"
    table = db.trading_batches if batch_history else db.reconciliation_runs
    name = "batch_sha256" if batch_history else "reconciliation_run_sha256"
    statement = select(table.c[name], table.c.created_at)
    for key in ("portfolio_snapshot_sha256", "definition_sha256", "status", "result_grade"):
        if batch_history and filters.get(key) is not None:
            statement = statement.where(table.c[key] == filters[key])
    if batch_history and filters.get("as_of_date") is not None:
        statement = statement.join(
            portfolio_snapshots,
            portfolio_snapshots.c.portfolio_snapshot_sha256 == table.c.portfolio_snapshot_sha256,
        ).where(portfolio_snapshots.c.as_of_date == date.fromisoformat(filters["as_of_date"]))
    for key, operator in (("created_from", "ge"), ("created_to", "le")):
        if filters.get(key) is not None:
            value = datetime.fromisoformat(filters[key])
            statement = statement.where(
                table.c.created_at >= value if operator == "ge" else table.c.created_at <= value
            )
    budget = TradingReadBudget()
    if last:
        try:
            stamp = datetime.fromisoformat(last[0].replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError("Invalid cursor timestamp")
            exact_sha(last[1])
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid cursor key") from exc
        anchor = verify(session, last[1], budget)
        if anchor.created_at != stamp or not matches(anchor):
            raise ValueError("Cursor outside filtered history")
        statement = statement.where(
            or_(
                table.c.created_at < stamp,
                and_(table.c.created_at == stamp, table.c[name] > last[1]),
            )
        )
    rows = (
        session.execute(
            statement.order_by(table.c.created_at.desc(), table.c[name].asc()).limit(
                HISTORY_CANDIDATE_SCAN_LIMIT
            )
        )
        .mappings()
        .all()
    )
    visible: list[Any] = []
    for row in rows:
        try:
            value = verify(session, row[name], budget)
        except ResearchNotFound:
            continue
        if value.created_at != row["created_at"]:
            raise ResearchIntegrityError("History candidate materialized ordering changed")
        if not matches(value):
            # Reconciliation membership filters are canonical, absent from table
            # columns; nonmatching authorized candidates are expected.
            if batch_history:
                raise ResearchIntegrityError("Batch filtered materialized candidate changed")
            continue
        visible.append(value)
        if len(visible) > limit:
            break
    if len(rows) == HISTORY_CANDIDATE_SCAN_LIMIT and len(visible) <= limit:
        raise TradingCoreReadLimitError("Bounded history cannot establish safe continuation")
    next_cursor = None
    if len(visible) > limit:
        tail = visible[limit - 1]
        sha = tail.batch.batch_sha256 if batch_history else tail.run.reconciliation_run_sha256
        next_cursor = _cursor_encode(
            collection,
            filters,
            [tail.created_at.astimezone(UTC).isoformat().replace("+00:00", "Z"), sha],
        )
    return visible[:limit], next_cursor


def get_trading_batch_history(
    session: Session,
    *,
    limit: int = 25,
    cursor: str | None = None,
    portfolio_snapshot_sha256: str | None = None,
    definition_sha256: str | None = None,
    status: str | None = None,
    as_of_date: date | None = None,
    result_grade: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
) -> TradingBatchHistory:
    _optional_sha(portfolio_snapshot_sha256)
    _optional_sha(definition_sha256)
    _enum(status, TradingBatchStatus)
    if result_grade not in (None, "BOUNDED_TRADING_CORE_SIMULATION"):
        raise ValueError("Invalid Trading grade")
    _dates(created_from, created_to)
    filters = {
        "portfolio_snapshot_sha256": portfolio_snapshot_sha256,
        "definition_sha256": definition_sha256,
        "status": status,
        "as_of_date": as_of_date.isoformat() if as_of_date else None,
        "result_grade": result_grade,
        "created_from": created_from.astimezone(UTC).isoformat() if created_from else None,
        "created_to": created_to.astimezone(UTC).isoformat() if created_to else None,
    }

    def matches(value: VerifiedBatch) -> bool:
        item = _batch_item(value)
        return (
            all(
                wanted is None or getattr(item, key) == wanted
                for key, wanted in (
                    ("portfolio_snapshot_sha256", portfolio_snapshot_sha256),
                    ("definition_sha256", definition_sha256),
                    ("status", status),
                    ("as_of_date", as_of_date),
                    ("result_grade", result_grade),
                )
            )
            and (created_from is None or item.created_at >= created_from)
            and (created_to is None or item.created_at <= created_to)
        )

    values, next_cursor = _history(
        session, "trading-batches", filters, limit, cursor, verify_batch, matches
    )
    return _bounded(
        TradingBatchHistory(items=tuple(_batch_item(v) for v in values), next_cursor=next_cursor)
    )


def get_trading_batch_detail(session: Session, sha: str) -> TradingBatchDetail:
    value = verify_batch(session, sha)
    batch, snapshot = value.batch, value.portfolio.snapshot
    definition = batch.definition
    fields = definition.model_dump(exclude={"contract_version", "result_grade"})
    for name in (
        "max_intent_count",
        "max_order_quantity",
        "max_order_reference_notional_krw",
        "max_batch_reference_notional_krw",
    ):
        fields[name] = str(fields[name])
    fields["allowed_markets"] = tuple(market.value for market in definition.allowed_markets)
    return _bounded(
        TradingBatchDetail(
            **_batch_item(value).model_dump(),
            definition=TradingDefinitionDto(definition_sha256=batch.definition_sha256, **fields),
            batch_reference_notional_krw=str(sum(i.reference_notional_krw for i in batch.intents)),
            passed_risk_count=str(
                sum(d.disposition == RiskDisposition.PASS for d in batch.risk_decisions)
            ),
            blocked_risk_count=str(
                sum(d.disposition == RiskDisposition.BLOCKED for d in batch.risk_decisions)
            ),
            dataset_id=snapshot.dataset_id,
            dataset_version=snapshot.dataset_version,
            manifest_sha256=snapshot.manifest_sha256,
            materialization_sha256=snapshot.materialization_sha256,
            ranking_snapshot_sha256=snapshot.ranking_snapshot_sha256,
            sector_regime_snapshot_sha256=snapshot.sector_regime_snapshot_sha256,
        )
    )


def _page(
    values: list[Any],
    sha: str,
    collection: str,
    filters: dict[str, Any],
    limit: int,
    cursor: str | None,
    key: Callable[[Any], list[str]],
    *,
    numeric: bool = False,
) -> tuple[list[Any], str | None]:
    if not 1 <= limit <= 100:
        raise ValueError("Invalid child page limit")
    filters = {**filters, "collection": collection, "limit": limit}
    length = len(key(values[0])) if values else (3 if collection == "batch-items" else 1)
    last = _cursor_decode(cursor, parent_sha=sha, filters=filters, last_length=length)
    if last is not None and not any(key(item) == last for item in values):
        raise ValueError("Cursor outside exact authorized collection")

    def comparison(item: Any) -> Any:
        return int(key(item)[0]) if numeric else key(item)

    values.sort(key=comparison)
    anchor = int(last[0]) if numeric and last else last
    page = [item for item in values if last is None or comparison(item) > anchor][: limit + 1]
    next_cursor = _cursor_encode(sha, filters, key(page[limit - 1])) if len(page) > limit else None
    return page[:limit], next_cursor


def get_trading_batch_items(
    session: Session,
    sha: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    market: str | None = None,
    short_code: str | None = None,
    side: str | None = None,
    risk_disposition: str | None = None,
) -> TradingBatchItemPage:
    market = _normalized_text(market, upper=True)
    short_code = _normalized_text(short_code)
    if market not in (None, "KOSPI", "KOSDAQ") or (
        short_code is not None and not _CODE.fullmatch(short_code)
    ):
        raise ValueError("Invalid exact security filter")
    _enum(side, OrderSide)
    _enum(risk_disposition, RiskDisposition)
    batch = verify_batch(session, sha).batch
    decisions = {item.intent_sha256: item for item in batch.risk_decisions}
    orders = {item.intent_sha256: item for item in batch.oms_orders}
    values = [
        i
        for i in batch.intents
        if (market is None or i.market.value == market)
        and (short_code is None or i.short_code == short_code)
        and (side is None or i.side.value == side)
        and (
            risk_disposition is None
            or decisions[i.intent_sha256].disposition.value == risk_disposition
        )
    ]
    page, next_cursor = _page(
        values,
        sha,
        "batch-items",
        {
            "market": market,
            "short_code": short_code,
            "side": side,
            "risk_disposition": risk_disposition,
        },
        limit,
        cursor,
        lambda i: [i.market.value, i.short_code, i.intent_sha256],
    )
    items = []
    for intent in page:
        fields = intent.model_dump(
            exclude={"contract_version", "portfolio_snapshot_sha256", "result_grade"}
        )
        for name in (
            "current_quantity",
            "target_quantity",
            "quantity_delta",
            "quantity",
            "reference_close_krw",
            "reference_notional_krw",
        ):
            fields[name] = str(fields[name])
        fields["market"] = intent.market.value
        decision = decisions[intent.intent_sha256]
        risk = decision.model_dump(exclude={"contract_version", "intent_sha256"})
        for name in (
            "checked_reference_notional_krw",
            "batch_reference_notional_krw",
            "batch_intent_count",
        ):
            risk[name] = str(risk[name])
        order = orders.get(intent.intent_sha256)
        items.append(
            TradingBatchItem(
                intent=TradingIntentDto(**fields),
                risk_decision=RiskDecisionDto(**risk),
                order=None
                if order is None
                else OMSOrderReference(
                    order_sha256=order.order_sha256,
                    requested_quantity=str(order.requested_quantity),
                ),
            )
        )
    return _bounded(TradingBatchItemPage(items=tuple(items), next_cursor=next_cursor))


def get_order_detail(session: Session, sha: str) -> OrderDetail:
    budget = TradingReadBudget()
    value = verify_order(session, sha, budget)
    order, projection = value.order, value.projection
    fields = order.model_dump(exclude={"contract_version"})
    fields["market"] = order.market.value
    for name in ("requested_quantity", "reference_close_krw", "reference_notional_krw"):
        fields[name] = str(fields[name])
    return _bounded(
        OrderDetail(
            **fields,
            current_state=projection.state,
            cumulative_filled_quantity=str(projection.cumulative_filled_quantity),
            cumulative_fill_notional_krw=str(projection.cumulative_fill_notional_krw),
            remaining_quantity=str(
                order.requested_quantity - projection.cumulative_filled_quantity
            ),
            event_count=str(len(projection.events)),
            reconciliation_runs=tuple(
                ReconciliationReference(
                    reconciliation_run_sha256=run.run.reconciliation_run_sha256,
                    created_at=run.created_at,
                )
                for run in linked_runs(session, value, budget)
            ),
        )
    )


def get_order_events(
    session: Session,
    sha: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    event_type: str | None = None,
    resulting_state: str | None = None,
) -> OrderEventPage:
    _enum(event_type, OMSEventType)
    _enum(resulting_state, OMSState)
    value = verify_order(session, sha)
    values = [
        event
        for event in value.projection.events
        if (event_type is None or event.event_type.value == event_type)
        and (resulting_state is None or event.resulting_state.value == resulting_state)
    ]
    page, next_cursor = _page(
        values,
        sha,
        "order-events",
        {
            "event_type": event_type,
            "resulting_state": resulting_state,
        },
        limit,
        cursor,
        lambda e: [str(e.event_index)],
        numeric=True,
    )
    return _bounded(
        OrderEventPage(
            items=tuple(
                OrderEventDto(
                    event_sha256=e.event_sha256,
                    event_index=str(e.event_index),
                    source_system=e.source_system,
                    source_event_id=e.source_event_id,
                    event_type=e.event_type,
                    external_order_id=e.external_order_id,
                    resulting_state=e.resulting_state,
                    cumulative_filled_quantity=str(e.cumulative_filled_quantity),
                    cumulative_fill_notional_krw=str(e.cumulative_fill_notional_krw),
                )
                for e in page
            ),
            next_cursor=next_cursor,
        )
    )


def get_reconciliation_history(
    session: Session,
    *,
    limit: int = 25,
    cursor: str | None = None,
    batch_sha256: str | None = None,
    order_sha256: str | None = None,
    finding_type: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
) -> ReconciliationHistory:
    _optional_sha(batch_sha256)
    _optional_sha(order_sha256)
    _enum(finding_type, ReconciliationFindingType)
    _dates(created_from, created_to)
    filters = {
        "batch_sha256": batch_sha256,
        "order_sha256": order_sha256,
        "finding_type": finding_type,
        "created_from": created_from.astimezone(UTC).isoformat() if created_from else None,
        "created_to": created_to.astimezone(UTC).isoformat() if created_to else None,
    }

    def matches(value: VerifiedRun) -> bool:
        return (
            (order_sha256 is None or order_sha256 in value.orders)
            and (
                batch_sha256 is None
                or any(o.order.batch_sha256 == batch_sha256 for o in value.orders.values())
            )
            and (
                finding_type is None
                or any(f.finding_type.value == finding_type for f in value.run.findings)
            )
            and (created_from is None or value.created_at >= created_from)
            and (created_to is None or value.created_at <= created_to)
        )

    values, next_cursor = _history(
        session, "reconciliation-runs", filters, limit, cursor, verify_run, matches
    )
    return _bounded(
        ReconciliationHistory(items=tuple(_run_item(v) for v in values), next_cursor=next_cursor)
    )


def get_reconciliation_detail(session: Session, sha: str) -> ReconciliationDetail:
    value = verify_run(session, sha)
    return _bounded(
        ReconciliationDetail(
            **_run_item(value).model_dump(),
            local_order_sha256s=tuple(sorted(value.orders)),
            batch_sha256s=tuple(sorted({o.order.batch_sha256 for o in value.orders.values()})),
            resolved_unknown_order_sha256s=value.run.resolved_unknown_order_sha256s,
        )
    )


def get_reconciliation_findings(
    session: Session,
    sha: str,
    *,
    limit: int = 25,
    cursor: str | None = None,
    finding_type: str | None = None,
    order_sha256: str | None = None,
) -> ReconciliationFindingPage:
    _enum(finding_type, ReconciliationFindingType)
    _optional_sha(order_sha256)
    value = verify_run(session, sha)
    values = [
        (index, finding)
        for index, finding in enumerate(value.run.findings, start=1)
        if (finding_type is None or finding.finding_type.value == finding_type)
        and (order_sha256 is None or finding.order_sha256 == order_sha256)
    ]
    page, next_cursor = _page(
        values,
        sha,
        "reconciliation-findings",
        {
            "finding_type": finding_type,
            "order_sha256": order_sha256,
        },
        limit,
        cursor,
        lambda item: [str(item[0])],
        numeric=True,
    )
    external_by_key = {item.order_correlation_key: item for item in value.external}
    items = []
    for index, finding in page:
        order_sha = finding.order_sha256
        local = value.historical.get(order_sha) if order_sha else None
        order = value.orders.get(order_sha) if order_sha else None
        external = (
            external_by_key.get(order_sha)
            if order_sha
            else next(
                (
                    item
                    for item in value.external
                    if item.order_correlation_key in finding.detail_codes
                ),
                None,
            )
        )
        resolution = value.resolution_events.get(order_sha) if order_sha else None
        items.append(
            ReconciliationFindingDto(
                finding_index=str(index),
                finding_type=finding.finding_type,
                order_sha256=order_sha,
                external_order_id=finding.external_order_id,
                historical_local_state=local.state if local else None,
                external_state=external.state if external else None,
                requested_quantity=str(order.order.requested_quantity) if order else None,
                external_requested_quantity=str(external.requested_quantity) if external else None,
                local_filled_quantity=str(local.cumulative_filled_quantity) if local else None,
                external_filled_quantity=str(external.cumulative_filled_quantity)
                if external
                else None,
                local_fill_notional_krw=str(local.cumulative_fill_notional_krw) if local else None,
                external_fill_notional_krw=str(external.cumulative_fill_notional_krw)
                if external
                else None,
                historical_event_count=str(len(local.events)) if local else None,
                resolution_event_sha256=resolution.event_sha256 if resolution else None,
            )
        )
    return _bounded(ReconciliationFindingPage(items=tuple(items), next_cursor=next_cursor))
