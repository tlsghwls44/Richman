"""Bounded immutable Phase 9 read authority and historical reconciliation closure."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import LargeBinary, Table, func, select
from sqlalchemy.orm import Session

from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    decode_canonical_json_bytes,
)
from core.read_models.portfolio_authority import ReadBudget, VerifiedPortfolio, verify_portfolio
from core.read_models.portfolio_contracts import PortfolioReadLimitError
from core.read_models.research_common import (
    ResearchIntegrityError,
    ResearchNotFound,
    _as_bytes,
    _require_sha,
    _same,
)
from core.read_models.trading_contracts import (
    MAX_AGGREGATE_CANONICAL_BYTES,
    MAX_BATCH_CHILD_BYTES,
    MAX_BATCH_CLOSURES,
    MAX_BATCH_INTENTS,
    MAX_BATCH_ORDERS,
    MAX_BATCH_RISK_DECISIONS,
    MAX_CANONICAL_DECODE_NODES,
    MAX_EVENTS_PER_ORDER,
    MAX_EVENTS_PER_REQUEST,
    MAX_ORDER_EVENT_BYTES,
    MAX_REPLAYED_ORDERS,
    MAX_REQUEST_AUTHORITY_BYTES,
    MAX_RUN_BUNDLE_BYTES,
    MAX_RUN_CLOSURES,
    MAX_RUN_EXTERNAL_SNAPSHOTS,
    MAX_RUN_FINDINGS,
    MAX_RUN_LOCAL_ORDERS,
    MAX_SCALAR_CANONICAL_BYTES,
    TradingCoreReadLimitError,
)
from core.trading import persistence as db
from core.trading.contracts import (
    NormalizedExecutionObservation,
    NormalizedExternalOrderSnapshot,
    OMSEvent,
    OMSEventType,
    OMSOrder,
    OMSState,
    ReconciliationFinding,
    ReconciliationRun,
    RiskDecision,
    TradingBatch,
    TradingIntent,
)
from core.trading.oms import OMSProjection, make_event, replay_oms_events
from core.trading.reconciliation import reconcile_orders
from core.trading.risk import derive_intents, evaluate_risk
from core.trading.service import (
    _batch_rows,
    _event_values,
    _reconciliation_finding_values,
    _reconciliation_input,
)


@dataclass
class TradingReadBudget(ReadBudget):
    batches: dict[str, VerifiedBatch] = field(default_factory=dict)
    orders: dict[str, VerifiedOrder] = field(default_factory=dict)
    runs: dict[str, VerifiedRun] = field(default_factory=dict)
    active_runs: set[str] = field(default_factory=set)
    event_count: int = 0
    order_edges_verified: set[str] = field(default_factory=set)

    def reserve(self, size: int) -> None:
        if type(size) is not int or size < 0:
            raise ResearchIntegrityError("Invalid canonical byte count")
        self.bytes_reserved += size
        if self.bytes_reserved > MAX_REQUEST_AUTHORITY_BYTES:
            raise TradingCoreReadLimitError("Shared authority byte budget exceeded")


@dataclass(frozen=True)
class VerifiedBatch:
    batch: TradingBatch
    created_at: datetime
    portfolio: VerifiedPortfolio


@dataclass(frozen=True)
class VerifiedOrder:
    order: OMSOrder
    batch: VerifiedBatch
    projection: OMSProjection


@dataclass(frozen=True)
class VerifiedRun:
    run: ReconciliationRun
    created_at: datetime
    orders: dict[str, VerifiedOrder]
    historical: dict[str, OMSProjection]
    external: tuple[NormalizedExternalOrderSnapshot, ...]
    resolution_events: dict[str, OMSEvent]


def exact_sha(sha: str) -> str:
    from core.read_models.research_common import _SHA256

    if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
        raise ValueError("SHA must be exact lowercase 64-hex")
    return sha


def decode_value(payload: bytes, *, maximum: int = MAX_AGGREGATE_CANONICAL_BYTES) -> Any:
    try:
        value = decode_canonical_json_bytes(
            payload, max_bytes=maximum, max_nodes=MAX_CANONICAL_DECODE_NODES
        )
        if canonical_json_bytes(value) != payload:
            raise ValueError("Canonical roundtrip changed")
        return value
    except (TypeError, ValueError, RecursionError) as exc:
        if any(term in str(exc) for term in ("byte limit", "node limit", "nesting limit")):
            raise TradingCoreReadLimitError("Canonical decode budget exceeded") from exc
        raise ResearchIntegrityError("Invalid canonical Trading authority") from exc


def decode_model[ModelT: BaseModel](
    payload: bytes, model_type: type[ModelT], *, maximum: int = MAX_SCALAR_CANONICAL_BYTES
) -> ModelT:
    value = decode_value(payload, maximum=maximum)
    if model_type in (TradingBatch, ReconciliationRun) and isinstance(value, dict):
        collections = (
            (
                ("intents", MAX_BATCH_INTENTS),
                ("risk_decisions", MAX_BATCH_RISK_DECISIONS),
                ("oms_orders", MAX_BATCH_ORDERS),
            )
            if model_type is TradingBatch
            else (("findings", MAX_RUN_FINDINGS),)
        )
        for name, count_limit in collections:
            children = value.get(name)
            if isinstance(children, list):
                if len(children) > count_limit:
                    raise TradingCoreReadLimitError("Embedded canonical membership exceeded")
                if any(
                    len(canonical_json_bytes(child)) > MAX_SCALAR_CANONICAL_BYTES
                    for child in children
                ):
                    raise TradingCoreReadLimitError("Embedded scalar canonical bytes exceeded")
    try:
        model = model_type.model_validate(value, strict=False)
        if canonical_json_bytes(model) != payload:
            raise ValueError("Canonical model roundtrip changed")
        return model
    except (TypeError, ValueError, ValidationError, RecursionError) as exc:
        raise ResearchIntegrityError("Trading canonical semantic identity invalid") from exc


def _preflight(
    session: Session,
    table: Table,
    predicate: Any,
    budget: TradingReadBudget,
    *,
    max_count: int,
    maximum: int,
    max_total: int,
) -> tuple[int, int]:
    blobs = [column for column in table.c if isinstance(column.type, LargeBinary)]
    fields: list[Any] = [func.count().label("count")]
    for column in blobs:
        fields.extend(
            (
                func.coalesce(func.sum(func.length(column)), 0).label(f"sum_{column.name}"),
                func.coalesce(func.max(func.length(column)), 0).label(f"max_{column.name}"),
            )
        )
    row = session.execute(select(*fields).select_from(table).where(predicate)).mappings().one()
    values = [row["count"], *[row[f"sum_{c.name}"] for c in blobs]]
    maxima = [row[f"max_{c.name}"] for c in blobs]
    if any(type(value) is not int or value < 0 for value in (*values, *maxima)):
        raise ResearchIntegrityError("Invalid authority preflight size")
    count, total = row["count"], sum(values[1:])
    if count > max_count or total > max_total or any(row[f"max_{c.name}"] > maximum for c in blobs):
        raise TradingCoreReadLimitError("Trading authority preflight budget exceeded")
    budget.reserve(total)
    return count, total


def _header(session: Session, table: Table, key: str, sha: str) -> dict[str, Any]:
    row = (
        session.execute(
            select(*[c for c in table.c if not isinstance(c.type, LargeBinary)]).where(
                table.c[key] == sha
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ResearchNotFound
    stamp = row["created_at"]
    if not isinstance(stamp, datetime) or stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ResearchIntegrityError("Invalid authority creation timestamp")
    return dict(row)


def _compare(row: Any, expected: dict[str, object]) -> None:
    if any(not _same(row.get(name), value) for name, value in expected.items()):
        raise ResearchIntegrityError("Trading materialized columns changed")


def _children(
    session: Session,
    table: Table,
    predicate: Any,
    expected: list[dict[str, object]],
    identity: str,
    model_type: type[BaseModel],
    blob: str,
    maximum: int,
) -> None:
    rows = session.execute(select(table).where(predicate).limit(maximum + 1)).mappings().all()
    actual = {row[identity]: row for row in rows}
    wanted = {row[identity]: row for row in expected}
    if (
        len(rows) != len(expected)
        or len(actual) != len(rows)
        or len(wanted) != len(expected)
        or actual.keys() != wanted.keys()
    ):
        raise ResearchIntegrityError("Trading complete child coverage changed")
    for key, values in wanted.items():
        row = actual[key]
        decode_model(_as_bytes(row[blob]), model_type)
        _compare(row, values)


def verify_batch(
    session: Session, sha: str, budget: TradingReadBudget | None = None
) -> VerifiedBatch:
    exact_sha(sha)
    budget = budget or TradingReadBudget()
    if sha in budget.batches:
        return budget.batches[sha]
    if len(budget.batches) >= MAX_BATCH_CLOSURES:
        raise TradingCoreReadLimitError("Distinct Batch closure budget exceeded")
    header = _header(session, db.trading_batches, "batch_sha256", sha)
    try:
        portfolio = verify_portfolio(
            session, _require_sha(header["portfolio_snapshot_sha256"]), budget
        )
    except PortfolioReadLimitError as exc:
        raise TradingCoreReadLimitError("Portfolio ancestry read budget exceeded") from exc
    _preflight(
        session,
        db.trading_batches,
        db.trading_batches.c.batch_sha256 == sha,
        budget,
        max_count=1,
        maximum=MAX_AGGREGATE_CANONICAL_BYTES,
        max_total=MAX_AGGREGATE_CANONICAL_BYTES,
    )
    total = 0
    for table, maximum, count_name in (
        (db.trading_intents, MAX_BATCH_INTENTS, "intent_count"),
        (db.trading_risk_decisions, MAX_BATCH_RISK_DECISIONS, "risk_decision_count"),
        (db.oms_orders, MAX_BATCH_ORDERS, "oms_order_count"),
    ):
        count, size = _preflight(
            session,
            table,
            table.c.batch_sha256 == sha,
            budget,
            max_count=maximum,
            maximum=MAX_SCALAR_CANONICAL_BYTES,
            max_total=MAX_BATCH_CHILD_BYTES,
        )
        total += size
        if count != header[count_name]:
            raise ResearchIntegrityError("Trading Batch child count changed")
    if total > MAX_BATCH_CHILD_BYTES:
        raise TradingCoreReadLimitError("Batch child byte budget exceeded")
    row = (
        session.execute(select(db.trading_batches).where(db.trading_batches.c.batch_sha256 == sha))
        .mappings()
        .one()
    )
    batch = decode_model(
        _as_bytes(row["canonical_batch"]), TradingBatch, maximum=MAX_AGGREGATE_CANONICAL_BYTES
    )
    _compare(
        row,
        {
            "batch_sha256": batch.batch_sha256,
            "portfolio_snapshot_sha256": batch.portfolio_snapshot_sha256,
            "definition_sha256": batch.definition_sha256,
            "status": batch.status.value,
            "result_grade": batch.result_grade,
            "intent_count": len(batch.intents),
            "risk_decision_count": len(batch.risk_decisions),
            "oms_order_count": len(batch.oms_orders),
        },
    )
    if batch.batch_sha256 != sha or batch.portfolio_snapshot_sha256 != (
        portfolio.snapshot.portfolio_snapshot_sha256
    ):
        raise ResearchIntegrityError("Batch exact parent binding changed")
    # Reuse accepted Phase 9 construction predicates over accepted 11D Portfolio
    # authority. Rights are a prerequisite, never a risk decision reason.
    intents = derive_intents(portfolio.snapshot)
    if batch.intents != intents or batch.risk_decisions != evaluate_risk(
        intents=intents, definition=batch.definition
    ):
        raise ResearchIntegrityError("Batch exact Portfolio delta or Risk predicates changed")
    by_intent = {intent.intent_sha256: intent for intent in intents}
    if len(by_intent) != len(intents):
        raise ResearchIntegrityError("Duplicate Batch-scoped Intent identity")
    # Batch semantic SHA explicitly excludes oms_orders. Every Order independently
    # binds exact approved Intent semantics; the Batch validator alone is insufficient.
    for order in batch.oms_orders:
        intent = by_intent.get(order.intent_sha256)
        if intent is None or (
            order.batch_sha256,
            order.portfolio_snapshot_sha256,
            order.market,
            order.short_code,
            order.side,
            order.requested_quantity,
            order.reference_close_krw,
            order.reference_notional_krw,
        ) != (
            sha,
            batch.portfolio_snapshot_sha256,
            intent.market,
            intent.short_code,
            intent.side,
            intent.quantity,
            intent.reference_close_krw,
            intent.reference_notional_krw,
        ):
            raise ResearchIntegrityError("OMSOrder differs from exact approved Batch Intent")
    intent_rows, decision_rows, order_rows = _batch_rows(batch)
    for table, rows, key, model, blob, maximum in (
        (
            db.trading_intents,
            intent_rows,
            "intent_sha256",
            TradingIntent,
            "canonical_intent",
            MAX_BATCH_INTENTS,
        ),
        (
            db.trading_risk_decisions,
            decision_rows,
            "decision_sha256",
            RiskDecision,
            "canonical_decision",
            MAX_BATCH_RISK_DECISIONS,
        ),
        (db.oms_orders, order_rows, "order_sha256", OMSOrder, "canonical_order", MAX_BATCH_ORDERS),
    ):
        _children(session, table, table.c.batch_sha256 == sha, rows, key, model, blob, maximum)
    result = VerifiedBatch(batch, header["created_at"], portfolio)
    budget.batches[sha] = result
    return result


def _order_base(session: Session, sha: str, budget: TradingReadBudget) -> VerifiedOrder:
    exact_sha(sha)
    if sha in budget.orders:
        return budget.orders[sha]
    if len(budget.orders) >= MAX_REPLAYED_ORDERS:
        raise TradingCoreReadLimitError("Distinct replayed Order budget exceeded")
    parent = (
        session.execute(
            select(db.oms_orders.c.batch_sha256).where(db.oms_orders.c.order_sha256 == sha)
        )
        .mappings()
        .one_or_none()
    )
    if parent is None:
        raise ResearchNotFound
    batch = verify_batch(session, _require_sha(parent["batch_sha256"]), budget)
    order = next((order for order in batch.batch.oms_orders if order.order_sha256 == sha), None)
    if order is None:
        raise ResearchIntegrityError("OMSOrder missing from complete parent Batch")
    count, _ = _preflight(
        session,
        db.oms_events,
        db.oms_events.c.order_sha256 == sha,
        budget,
        max_count=MAX_EVENTS_PER_ORDER,
        maximum=MAX_SCALAR_CANONICAL_BYTES,
        max_total=MAX_ORDER_EVENT_BYTES,
    )
    budget.event_count += count
    if budget.event_count > MAX_EVENTS_PER_REQUEST:
        raise TradingCoreReadLimitError("Distinct event request budget exceeded")
    rows = (
        session.execute(
            select(db.oms_events)
            .where(db.oms_events.c.order_sha256 == sha)
            .order_by(db.oms_events.c.event_index)
            .limit(MAX_EVENTS_PER_ORDER + 1)
        )
        .mappings()
        .all()
    )
    if len(rows) != count:
        raise ResearchIntegrityError("OMS event preflight count changed")
    events: list[OMSEvent] = []
    for row in rows:
        event = decode_model(_as_bytes(row["canonical_event"]), OMSEvent)
        # Admission normalizes observation fields independently of the event codec.
        try:
            NormalizedExecutionObservation.model_validate(
                event.model_dump(
                    exclude={
                        "contract_version",
                        "order_sha256",
                        "event_index",
                        "resulting_state",
                        "event_sha256",
                    }
                ),
                strict=False,
            )
        except (ValidationError, ValueError, TypeError) as exc:
            raise ResearchIntegrityError("Invalid normalized execution evidence") from exc
        _compare(row, _event_values(event))
        events.append(event)
    try:
        projection = replay_oms_events(order, tuple(events))
    except (ValueError, TypeError) as exc:
        raise ResearchIntegrityError("Complete OMS event replay invalid") from exc
    result = VerifiedOrder(order, batch, projection)
    budget.orders[sha] = result
    return result


def _resolution_edges(
    session: Session, order: VerifiedOrder, events: tuple[OMSEvent, ...], budget: TradingReadBudget
) -> None:
    for event in events:
        if event.event_type != OMSEventType.RECONCILIATION_RESOLVED:
            continue
        if event.source_system != "RECONCILIATION" or not event.source_event_id.startswith(
            "resolve:"
        ):
            raise ResearchIntegrityError("UNKNOWN resolution source cross-link invalid")
        run_sha = event.source_event_id.removeprefix("resolve:")
        try:
            exact_sha(run_sha)
        except ValueError as exc:
            raise ResearchIntegrityError("UNKNOWN resolution Run cross-link missing") from exc
        # A missing persisted resolution Run is corrupt authority. A present
        # Run whose required local ancestry is now restricted remains protected
        # 404; rights denial must not be relabeled as an integrity/risk reason.
        exists = (
            session.execute(
                select(db.reconciliation_runs.c.reconciliation_run_sha256).where(
                    db.reconciliation_runs.c.reconciliation_run_sha256 == run_sha
                )
            )
            .mappings()
            .one_or_none()
        )
        if exists is None:
            raise ResearchIntegrityError("UNKNOWN resolution Run cross-link missing")
        run = verify_run(session, run_sha, budget)
        if run.resolution_events.get(order.order.order_sha256) != event:
            raise ResearchIntegrityError("UNKNOWN resolution event cross-link changed")


def verify_order(
    session: Session, sha: str, budget: TradingReadBudget | None = None
) -> VerifiedOrder:
    budget = budget or TradingReadBudget()
    order = _order_base(session, sha, budget)
    if sha not in budget.order_edges_verified:
        _resolution_edges(session, order, order.projection.events, budget)
        budget.order_edges_verified.add(sha)
    return order


def verify_run(session: Session, sha: str, budget: TradingReadBudget | None = None) -> VerifiedRun:
    exact_sha(sha)
    budget = budget or TradingReadBudget()
    if sha in budget.runs:
        return budget.runs[sha]
    if sha in budget.active_runs:
        raise ResearchIntegrityError("Reconciliation historical dependency cycle")
    if len(budget.runs) + len(budget.active_runs) >= MAX_RUN_CLOSURES:
        raise TradingCoreReadLimitError("Distinct reconciliation closure budget exceeded")
    budget.active_runs.add(sha)
    try:
        result = _verify_run(session, sha, budget)
        # Historical prefixes have already passed cycle detection and exact
        # comparison. Admit the completed Run before checking future resolution
        # edges so the legitimate Order -> its own resolution Run link does not
        # become a false cycle. All complete chains still pass their cross-links.
        budget.runs[sha] = result
        for order_sha in result.orders:
            verify_order(session, order_sha, budget)
        return result
    except Exception:
        budget.runs.pop(sha, None)
        raise
    finally:
        budget.active_runs.remove(sha)


def _verify_run(session: Session, sha: str, budget: TradingReadBudget) -> VerifiedRun:
    header = _header(session, db.reconciliation_runs, "reconciliation_run_sha256", sha)
    _, parent_bytes = _preflight(
        session,
        db.reconciliation_runs,
        db.reconciliation_runs.c.reconciliation_run_sha256 == sha,
        budget,
        max_count=1,
        maximum=MAX_AGGREGATE_CANONICAL_BYTES,
        max_total=MAX_RUN_BUNDLE_BYTES,
    )
    finding_count, finding_bytes = _preflight(
        session,
        db.reconciliation_findings,
        db.reconciliation_findings.c.reconciliation_run_sha256 == sha,
        budget,
        max_count=MAX_RUN_FINDINGS,
        maximum=MAX_SCALAR_CANONICAL_BYTES,
        max_total=MAX_RUN_BUNDLE_BYTES,
    )
    if parent_bytes + finding_bytes > MAX_RUN_BUNDLE_BYTES:
        raise TradingCoreReadLimitError("Reconciliation bundle bytes exceeded")
    if finding_count != header["finding_count"]:
        raise ResearchIntegrityError("Reconciliation finding count changed")
    row = (
        session.execute(
            select(db.reconciliation_runs).where(
                db.reconciliation_runs.c.reconciliation_run_sha256 == sha
            )
        )
        .mappings()
        .one()
    )
    data = decode_value(_as_bytes(row["canonical_input"]))
    run = decode_model(
        _as_bytes(row["canonical_run"]), ReconciliationRun, maximum=MAX_AGGREGATE_CANONICAL_BYTES
    )
    if (
        not isinstance(data, dict)
        or set(data) != {"local_order_states", "external_snapshots"}
        or not isinstance(data["local_order_states"], list)
        or not isinstance(data["external_snapshots"], list)
    ):
        raise ResearchIntegrityError("Invalid reconciliation historical input shape")
    local = data["local_order_states"]
    external_values = data["external_snapshots"]
    if len(local) > MAX_RUN_LOCAL_ORDERS or len(external_values) > MAX_RUN_EXTERNAL_SNAPSHOTS:
        raise TradingCoreReadLimitError("Reconciliation input membership budget exceeded")
    if not local:
        raise ResearchNotFound
    if run.reconciliation_run_sha256 != sha or canonical_sha256(data) != (
        run.reconciliation_input_sha256
    ):
        raise ResearchIntegrityError("Reconciliation input identity changed")
    _compare(
        row,
        {
            "reconciliation_run_sha256": run.reconciliation_run_sha256,
            "reconciliation_input_sha256": run.reconciliation_input_sha256,
            "reconciliation_policy_version": run.reconciliation_policy_version,
            "finding_count": len(run.findings),
        },
    )
    try:
        external = tuple(
            NormalizedExternalOrderSnapshot.model_validate(value, strict=False)
            for value in external_values
        )
    except (ValueError, TypeError, ValidationError) as exc:
        raise ResearchIntegrityError("Invalid normalized reconciliation external evidence") from exc
    orders: dict[str, VerifiedOrder] = {}
    historical: dict[str, OMSProjection] = {}
    for entry in local:
        if (
            not isinstance(entry, list)
            or len(entry) != 5
            or not isinstance(entry[0], str)
            or not isinstance(entry[4], list)
        ):
            raise ResearchIntegrityError("Invalid historical local Order tuple")
        order_sha, state, filled, notional, hashes = entry
        try:
            exact_sha(order_sha)
        except ValueError as exc:
            raise ResearchIntegrityError("Invalid historical local Order SHA") from exc
        if order_sha in orders:
            raise ResearchIntegrityError("Duplicate historical local Order")
        try:
            order = _order_base(session, order_sha, budget)
        except ResearchNotFound as exc:
            # Missing persisted Order is integrity; current rights denial remains
            # protected 404 because it is intentionally indistinguishable here.
            raise ResearchNotFound from exc
        if len(hashes) > MAX_EVENTS_PER_ORDER:
            raise TradingCoreReadLimitError("Historical event prefix budget exceeded")
        complete = order.projection.events
        prefix = complete[: len(hashes)]
        if list(event.event_sha256 for event in prefix) != hashes:
            raise ResearchIntegrityError("Historical event SHA prefix changed")
        _resolution_edges(session, order, prefix, budget)
        try:
            projection = replay_oms_events(order.order, prefix)
        except ValueError as exc:
            raise ResearchIntegrityError("Historical event prefix invalid") from exc
        if (
            state != projection.state.value
            or type(filled) is not int
            or filled != projection.cumulative_filled_quantity
            or type(notional) is not int
            or notional != projection.cumulative_fill_notional_krw
        ):
            raise ResearchIntegrityError("Historical local projection changed")
        orders[order_sha] = order
        historical[order_sha] = projection
    canonical_input = canonical_json_bytes(
        _reconciliation_input(
            {key: value.order for key, value in orders.items()}, historical, external
        )
    )
    if canonical_input != _as_bytes(row["canonical_input"]):
        raise ResearchIntegrityError("Reconciliation normalized input roundtrip changed")
    correlated = len(set(orders) & {item.order_correlation_key for item in external})
    if len(run.findings) > len(orders) + len(external) + correlated:
        raise ResearchIntegrityError("Reconciliation findings exceed L + X + C")
    try:
        expected = reconcile_orders(
            orders={key: value.order for key, value in orders.items()},
            projections=historical,
            external_snapshots=external,
        )
    except (ValueError, TypeError) as exc:
        raise ResearchIntegrityError(
            "Reconciliation historical semantic comparison invalid"
        ) from exc
    if expected != run:
        raise ResearchIntegrityError("Historical finding classification changed")
    findings = [
        _reconciliation_finding_values(finding, run_sha256=sha, finding_index=index)
        for index, finding in enumerate(run.findings, start=1)
    ]
    _children(
        session,
        db.reconciliation_findings,
        db.reconciliation_findings.c.reconciliation_run_sha256 == sha,
        findings,
        "finding_index",
        ReconciliationFinding,
        "canonical_finding",
        MAX_RUN_FINDINGS,
    )
    external_by_key = {item.order_correlation_key: item for item in external}
    resolution_events: dict[str, OMSEvent] = {}
    for order_sha in run.resolved_unknown_order_sha256s:
        order, snapshot = orders[order_sha], external_by_key[order_sha]
        historical_prefix = historical[order_sha]
        observation = NormalizedExecutionObservation(
            source_system="RECONCILIATION",
            source_event_id=f"resolve:{sha}",
            external_order_id=snapshot.external_order_id,
            event_type=OMSEventType.RECONCILIATION_RESOLVED,
            cumulative_filled_quantity=snapshot.cumulative_filled_quantity,
            cumulative_fill_notional_krw=snapshot.cumulative_fill_notional_krw,
        )
        try:
            resolution = make_event(
                order=order.order,
                previous=historical_prefix,
                observation=observation,
                event_index=len(historical_prefix.events) + 1,
                resolving_unknown_to=snapshot.state,
            )
        except ValueError as exc:
            raise ResearchIntegrityError("UNKNOWN resolution normalized evidence invalid") from exc
        if (
            historical_prefix.state != OMSState.UNKNOWN
            or len(order.projection.events) <= len(historical_prefix.events)
            or order.projection.events[len(historical_prefix.events)] != resolution
        ):
            raise ResearchIntegrityError("UNKNOWN resolution persisted cross-link changed")
        resolution_events[order_sha] = resolution
    return VerifiedRun(run, header["created_at"], orders, historical, external, resolution_events)


def linked_runs(
    session: Session, order: VerifiedOrder, budget: TradingReadBudget
) -> tuple[VerifiedRun, ...]:
    rows = (
        session.execute(
            select(db.reconciliation_findings.c.reconciliation_run_sha256)
            .where(db.reconciliation_findings.c.order_sha256 == order.order.order_sha256)
            .distinct()
            .limit(MAX_RUN_CLOSURES + 1)
        )
        .mappings()
        .all()
    )
    if len(rows) > MAX_RUN_CLOSURES:
        raise TradingCoreReadLimitError("Linked reconciliation closure budget exceeded")
    result = []
    for row in rows:
        try:
            run = verify_run(session, row["reconciliation_run_sha256"], budget)
        except ResearchNotFound:
            continue
        if order.order.order_sha256 not in run.orders:
            raise ResearchIntegrityError("Linked reconciliation local membership changed")
        result.append(run)
    return tuple(
        sorted(
            result,
            key=lambda item: (-item.created_at.timestamp(), item.run.reconciliation_run_sha256),
        )
    )
