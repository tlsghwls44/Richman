"""Transactional Trading Core publication, event append, replay, and reconciliation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, insert, select, text
from sqlalchemy.engine import Connection, Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import (
    canonical_json_bytes,
    canonical_sha256,
    decode_canonical_json_bytes,
)
from core.market_data.portfolio import (
    PortfolioAuthorityError,
    PortfolioIntegrityError,
    replay_persisted_portfolio_snapshot,
)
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
    TradingCoreDefinition,
)
from core.trading.oms import (
    OMSDuplicateConflictError,
    OMSProjection,
    OMSStateError,
    make_event,
    replay_oms_events,
)
from core.trading.persistence import (
    oms_events,
    oms_orders,
    reconciliation_findings,
    reconciliation_runs,
    trading_batches,
    trading_intents,
    trading_risk_decisions,
)
from core.trading.reconciliation import reconcile_orders
from core.trading.risk import build_batch


class TradingCoreAuthorityError(RuntimeError):
    """Exact Portfolio or current-rights replay did not pass."""


class TradingCoreConflictError(RuntimeError):
    """A deterministic Trading Core identity is already bound to other semantics."""


class TradingCoreIntegrityError(RuntimeError):
    """Persisted Trading Core rows differ from their immutable canonical records."""


class TradingCoreNotFoundError(RuntimeError):
    """The exact persisted Trading Core object does not exist."""


@dataclass(frozen=True, slots=True)
class TradingBatchPublicationResult:
    batch: TradingBatch
    reused: bool


@dataclass(frozen=True, slots=True)
class OMSAppendResult:
    event: OMSEvent
    projection: OMSProjection
    reused: bool


@dataclass(frozen=True, slots=True)
class ReconciliationPublicationResult:
    reconciliation: ReconciliationRun
    reused: bool


def _fresh_model[ModelT: BaseModel](value: ModelT, model_type: type[ModelT], name: str) -> ModelT:
    """Canonical round-trip forces copied Pydantic instances through fresh validation."""

    if not isinstance(value, model_type):
        raise TypeError(f"{name} must be a {model_type.__name__}")
    payload = canonical_json_bytes(value)
    decoded = decode_canonical_json_bytes(payload)
    if not isinstance(decoded, dict):
        raise TypeError(f"{name} canonical form must be an object")
    fresh = model_type.model_validate(decoded, strict=False)
    if canonical_json_bytes(fresh) != payload:
        raise ValueError(f"{name} changed during canonical reconstruction")
    return fresh


def _decode_model[ModelT: BaseModel](payload: bytes, model_type: type[ModelT], name: str) -> ModelT:
    try:
        decoded = decode_canonical_json_bytes(payload)
        if not isinstance(decoded, dict):
            raise ValueError("canonical model must decode to an object")
        value = model_type.model_validate(decoded, strict=False)
        if canonical_json_bytes(value) != payload:
            raise ValueError("canonical bytes do not round-trip exactly")
        return value
    except (TypeError, ValueError, ValidationError) as exc:
        raise TradingCoreIntegrityError(f"persisted {name} is malformed") from exc


def _hash_text(value: str, field: str) -> None:
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise ValueError(f"{field} must be lowercase SHA-256 hex")


def _decision_values(item: RiskDecision, batch_sha256: str) -> dict[str, object]:
    return {
        "decision_sha256": item.decision_sha256,
        "intent_sha256": item.intent_sha256,
        "batch_sha256": batch_sha256,
        "disposition": item.disposition.value,
        "reason_codes": canonical_json_bytes(item.reason_codes),
        "risk_policy_version": item.risk_policy_version,
        "checked_reference_notional_krw": str(item.checked_reference_notional_krw),
        "batch_reference_notional_krw": str(item.batch_reference_notional_krw),
        "batch_intent_count": item.batch_intent_count,
        "canonical_decision": canonical_json_bytes(item),
    }


def _order_values(item: OMSOrder) -> dict[str, object]:
    return {
        "order_sha256": item.order_sha256,
        "batch_sha256": item.batch_sha256,
        "intent_sha256": item.intent_sha256,
        "portfolio_snapshot_sha256": item.portfolio_snapshot_sha256,
        "market": item.market.value,
        "short_code": item.short_code,
        "side": item.side.value,
        "requested_quantity": str(item.requested_quantity),
        "reference_close_krw": str(item.reference_close_krw),
        "reference_notional_krw": str(item.reference_notional_krw),
        "result_grade": item.result_grade,
        "canonical_order": canonical_json_bytes(item),
    }


def _event_values(event: OMSEvent) -> dict[str, object]:
    return {
        "order_sha256": event.order_sha256,
        "event_index": event.event_index,
        "source_system": event.source_system,
        "source_event_id": event.source_event_id,
        "event_type": event.event_type.value,
        "external_order_id": event.external_order_id,
        "reason_code": event.reason_code,
        "cumulative_filled_quantity": str(event.cumulative_filled_quantity),
        "cumulative_fill_notional_krw": str(event.cumulative_fill_notional_krw),
        "resulting_state": event.resulting_state.value,
        "event_sha256": event.event_sha256,
        "canonical_event": event.canonical_bytes,
    }


def _reconciliation_finding_values(
    finding: ReconciliationFinding, *, run_sha256: str, finding_index: int
) -> dict[str, object]:
    return {
        "reconciliation_run_sha256": run_sha256,
        "finding_index": finding_index,
        "order_sha256": finding.order_sha256,
        "finding_type": finding.finding_type.value,
        "external_order_id": finding.external_order_id,
        "canonical_finding": canonical_json_bytes(finding),
    }


def _batch_rows(
    batch: TradingBatch,
) -> tuple[list[dict[str, object]], list[dict[str, object]], list[dict[str, object]]]:
    intent_rows: list[dict[str, object]] = []
    for item in batch.intents:
        values: dict[str, object] = {
            "intent_sha256": item.intent_sha256,
            "batch_sha256": batch.batch_sha256,
            "portfolio_snapshot_sha256": item.portfolio_snapshot_sha256,
            "portfolio_delta_sha256": item.portfolio_delta_sha256,
            "market": item.market.value,
            "short_code": item.short_code,
            "current_quantity": str(item.current_quantity),
            "target_quantity": str(item.target_quantity),
            "quantity_delta": str(item.quantity_delta),
            "side": item.side.value,
            "quantity": str(item.quantity),
            "reference_close_krw": str(item.reference_close_krw),
            "reference_notional_krw": str(item.reference_notional_krw),
            "result_grade": item.result_grade,
            "canonical_intent": canonical_json_bytes(item),
        }
        intent_rows.append(values)
    return (
        intent_rows,
        [_decision_values(item, batch.batch_sha256) for item in batch.risk_decisions],
        [_order_values(item) for item in batch.oms_orders],
    )


def _verify_children(
    connection: Connection,
    table: Any,
    expected: list[dict[str, object]],
    identity_fields: tuple[str, ...],
    where: Any,
    label: str,
) -> None:
    if not identity_fields:
        raise ValueError("identity_fields must not be empty")
    actual = connection.execute(select(table).where(where)).mappings().all()
    if len(actual) != len(expected):
        raise TradingCoreIntegrityError(f"persisted Trading Core {label} count changed")

    def identity(values: Any) -> tuple[object, ...]:
        return tuple(values[name] for name in identity_fields)

    actual_by_identity: dict[tuple[object, ...], Any] = {}
    for stored in actual:
        key = identity(stored)
        if key in actual_by_identity:
            raise TradingCoreIntegrityError(
                f"persisted Trading Core {label} has duplicate identity={key}"
            )
        actual_by_identity[key] = stored

    expected_by_identity: dict[tuple[object, ...], dict[str, object]] = {}
    for values in expected:
        key = identity(values)
        if key in expected_by_identity:
            raise TradingCoreIntegrityError(
                f"expected Trading Core {label} has duplicate identity={key}"
            )
        expected_by_identity[key] = values

    if actual_by_identity.keys() != expected_by_identity.keys():
        raise TradingCoreIntegrityError(f"persisted Trading Core {label} identity set changed")

    for key, values in expected_by_identity.items():
        stored = actual_by_identity[key]
        mismatched_fields = [name for name, value in values.items() if stored[name] != value]
        if mismatched_fields:
            fields = ",".join(mismatched_fields)
            raise TradingCoreIntegrityError(
                f"persisted Trading Core {label} changed: identity={key}, fields={fields}"
            )


def _verify_batch(connection: Connection, batch: TradingBatch) -> None:
    row = (
        connection.execute(
            select(trading_batches).where(trading_batches.c.batch_sha256 == batch.batch_sha256)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise TradingCoreIntegrityError("Trading batch parent row is missing")
    expected = {
        "portfolio_snapshot_sha256": batch.portfolio_snapshot_sha256,
        "definition_sha256": batch.definition_sha256,
        "status": batch.status.value,
        "result_grade": batch.result_grade,
        "intent_count": len(batch.intents),
        "risk_decision_count": len(batch.risk_decisions),
        "oms_order_count": len(batch.oms_orders),
        "canonical_batch": canonical_json_bytes(batch),
    }
    if any(row[key] != value for key, value in expected.items()):
        raise TradingCoreIntegrityError(
            "persisted Trading batch differs from exact canonical result"
        )
    intent_rows, decision_rows, order_rows = _batch_rows(batch)
    _verify_children(
        connection,
        trading_intents,
        intent_rows,
        ("intent_sha256",),
        trading_intents.c.batch_sha256 == batch.batch_sha256,
        "intents",
    )
    _verify_children(
        connection,
        trading_risk_decisions,
        decision_rows,
        ("decision_sha256",),
        trading_risk_decisions.c.batch_sha256 == batch.batch_sha256,
        "risk decisions",
    )
    _verify_children(
        connection,
        oms_orders,
        order_rows,
        ("order_sha256",),
        oms_orders.c.batch_sha256 == batch.batch_sha256,
        "OMS orders",
    )


def build_trading_batch(
    *,
    engine: Engine,
    store: TemporaryLocalArtifactStore,
    portfolio_snapshot_sha256: str,
    definition: TradingCoreDefinition,
) -> TradingBatchPublicationResult:
    """Recheck exact P8 authority, derive nonzero intents, gate risk, and atomically publish."""

    fresh_definition = _fresh_model(definition, TradingCoreDefinition, "definition")
    _hash_text(portfolio_snapshot_sha256, "portfolio_snapshot_sha256")
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(store, TemporaryLocalArtifactStore):
        raise TypeError("store must be a TemporaryLocalArtifactStore")

    try:
        with engine.begin() as connection:
            snapshot = replay_persisted_portfolio_snapshot(
                connection=connection,
                engine=engine,
                store=store,
                portfolio_snapshot_sha256=portfolio_snapshot_sha256,
            )
            if snapshot.result_grade != "BOUNDED_RESEARCH_PORTFOLIO":
                raise TradingCoreAuthorityError("Portfolio result grade is not explicitly allowed")
            batch = build_batch(snapshot=snapshot, definition=fresh_definition)
            connection.execute(
                text(
                    "SELECT pg_advisory_xact_lock(hashtext('trading_batch'), "
                    "hashtext(:logical_key))"
                ),
                {
                    "logical_key": (
                        f"{portfolio_snapshot_sha256}:{fresh_definition.definition_sha256}"
                    )
                },
            )
            existing = connection.execute(
                select(trading_batches.c.batch_sha256).where(
                    trading_batches.c.portfolio_snapshot_sha256 == portfolio_snapshot_sha256,
                    trading_batches.c.definition_sha256 == fresh_definition.definition_sha256,
                )
            ).scalar_one_or_none()
            if existing is not None:
                if existing != batch.batch_sha256:
                    raise TradingCoreConflictError(
                        "Portfolio and Trading Core definition already name different semantics"
                    )
                _verify_batch(connection, batch)
                return TradingBatchPublicationResult(batch, True)

            connection.execute(
                insert(trading_batches).values(
                    batch_sha256=batch.batch_sha256,
                    portfolio_snapshot_sha256=batch.portfolio_snapshot_sha256,
                    definition_sha256=batch.definition_sha256,
                    status=batch.status.value,
                    result_grade=batch.result_grade,
                    intent_count=len(batch.intents),
                    risk_decision_count=len(batch.risk_decisions),
                    oms_order_count=len(batch.oms_orders),
                    canonical_batch=canonical_json_bytes(batch),
                    created_at=func.now(),
                )
            )
            intent_rows, decision_rows, order_rows = _batch_rows(batch)
            if intent_rows:
                connection.execute(insert(trading_intents), intent_rows)
            if decision_rows:
                connection.execute(insert(trading_risk_decisions), decision_rows)
            if order_rows:
                connection.execute(insert(oms_orders), order_rows)
            _verify_batch(connection, batch)
            return TradingBatchPublicationResult(batch, False)
    except (PortfolioAuthorityError, PortfolioIntegrityError) as exc:
        raise TradingCoreAuthorityError(
            "exact persisted Portfolio or current-rights replay failed"
        ) from exc


def _load_order(connection: Connection, order_sha256: str, *, lock: bool) -> OMSOrder:
    statement = select(oms_orders).where(oms_orders.c.order_sha256 == order_sha256)
    if lock:
        statement = statement.with_for_update()
    row = connection.execute(statement).mappings().one_or_none()
    if row is None:
        raise TradingCoreNotFoundError("exact persisted OMS order was not found")
    order = _decode_model(bytes(row["canonical_order"]), OMSOrder, "OMS order")
    expected = _order_values(order)
    if any(row[key] != value for key, value in expected.items()):
        raise TradingCoreIntegrityError("persisted OMS order identity changed")
    return order


def _load_events(connection: Connection, order: OMSOrder) -> tuple[OMSEvent, ...]:
    rows = (
        connection.execute(
            select(oms_events)
            .where(oms_events.c.order_sha256 == order.order_sha256)
            .order_by(oms_events.c.event_index)
        )
        .mappings()
        .all()
    )
    events: list[OMSEvent] = []
    for row in rows:
        event = _decode_model(bytes(row["canonical_event"]), OMSEvent, "OMS event")
        if any(row[key] != value for key, value in _event_values(event).items()):
            raise TradingCoreIntegrityError("persisted OMS event differs from canonical semantics")
        events.append(event)
    return tuple(events)


def _same_observation(event: OMSEvent, observation: NormalizedExecutionObservation) -> bool:
    return (
        event.source_system == observation.source_system
        and event.source_event_id == observation.source_event_id
        and event.event_type == observation.event_type
        and event.external_order_id == observation.external_order_id
        and event.reason_code == observation.reason_code
        and event.cumulative_filled_quantity == observation.cumulative_filled_quantity
        and event.cumulative_fill_notional_krw == observation.cumulative_fill_notional_krw
    )


def _append_observation(
    connection: Connection,
    *,
    order: OMSOrder,
    observation: NormalizedExecutionObservation,
    resolving_unknown_to: OMSState | None = None,
) -> OMSAppendResult:
    events = _load_events(connection, order)
    projection = replay_oms_events(order, events)
    prior = next(
        (event for event in events if event.source_event_id == observation.source_event_id),
        None,
    )
    if prior is not None:
        if _same_observation(prior, observation):
            return OMSAppendResult(prior, projection, True)
        raise OMSDuplicateConflictError(
            "source event ID was reused with conflicting canonical semantics"
        )
    try:
        event = make_event(
            order=order,
            previous=projection,
            observation=observation,
            event_index=len(events) + 1,
            resolving_unknown_to=resolving_unknown_to,
        )
        next_projection = replay_oms_events(order, (*events, event))
    except OMSStateError:
        raise
    connection.execute(insert(oms_events).values(**_event_values(event)))
    return OMSAppendResult(event, next_projection, False)


def append_execution_observation(
    *,
    engine: Engine,
    order_sha256: str,
    observation: NormalizedExecutionObservation,
) -> OMSAppendResult:
    """Lock one order, enforce idempotency/state policy, and append one immutable event."""

    fresh_observation = _fresh_model(observation, NormalizedExecutionObservation, "observation")
    _hash_text(order_sha256, "order_sha256")
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    with engine.begin() as connection:
        order = _load_order(connection, order_sha256, lock=True)
        return _append_observation(connection, order=order, observation=fresh_observation)


def load_oms_projection(*, engine: Engine, order_sha256: str) -> OMSProjection:
    """Discard runtime state and reconstruct the current order state only from DB events."""

    _hash_text(order_sha256, "order_sha256")
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    with engine.connect() as connection:
        with connection.begin():
            order = _load_order(connection, order_sha256, lock=False)
            return replay_oms_events(order, _load_events(connection, order))


def _reconciliation_input(
    orders: dict[str, OMSOrder],
    projections: dict[str, OMSProjection],
    external: tuple[NormalizedExternalOrderSnapshot, ...],
) -> dict[str, object]:
    return {
        "local_order_states": tuple(
            (
                key,
                projections[key].state,
                projections[key].cumulative_filled_quantity,
                projections[key].cumulative_fill_notional_krw,
                tuple(event.event_sha256 for event in projections[key].events),
            )
            for key in sorted(orders)
        ),
        "external_snapshots": tuple(sorted(external, key=lambda item: item.order_correlation_key)),
    }


def _verify_reconciliation(
    connection: Connection,
    run: ReconciliationRun,
    *,
    canonical_input: bytes,
) -> None:
    row = (
        connection.execute(
            select(reconciliation_runs).where(
                reconciliation_runs.c.reconciliation_run_sha256 == run.reconciliation_run_sha256
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise TradingCoreIntegrityError("reconciliation run parent row is missing")
    expected = {
        "reconciliation_input_sha256": run.reconciliation_input_sha256,
        "reconciliation_policy_version": run.reconciliation_policy_version,
        "finding_count": len(run.findings),
        "canonical_input": canonical_input,
        "canonical_run": canonical_json_bytes(run),
    }
    if any(row[key] != value for key, value in expected.items()):
        raise TradingCoreIntegrityError("persisted reconciliation run differs from exact result")
    rows = (
        connection.execute(
            select(reconciliation_findings).where(
                reconciliation_findings.c.reconciliation_run_sha256 == run.reconciliation_run_sha256
            )
        )
        .mappings()
        .all()
    )
    if len(rows) != len(run.findings):
        raise TradingCoreIntegrityError("persisted reconciliation finding count changed")
    actual_by_index: dict[int, Any] = {}
    for stored in rows:
        index = int(stored["finding_index"])
        if index in actual_by_index:
            raise TradingCoreIntegrityError(
                f"persisted reconciliation finding has duplicate identity={index}"
            )
        actual_by_index[index] = stored
    expected_by_index = {
        index: _reconciliation_finding_values(
            finding, run_sha256=run.reconciliation_run_sha256, finding_index=index
        )
        for index, finding in enumerate(run.findings, start=1)
    }
    if actual_by_index.keys() != expected_by_index.keys():
        raise TradingCoreIntegrityError("persisted reconciliation finding identity set changed")
    for index, expected_finding in expected_by_index.items():
        stored = actual_by_index[index]
        mismatched_fields = [
            name for name, value in expected_finding.items() if stored[name] != value
        ]
        if mismatched_fields:
            fields = ",".join(mismatched_fields)
            raise TradingCoreIntegrityError(
                f"persisted reconciliation finding changed: identity={index}, fields={fields}"
            )


def reconcile_persisted_orders(
    *,
    engine: Engine,
    external_snapshots: Sequence[NormalizedExternalOrderSnapshot],
    order_sha256s: Sequence[str] | None = None,
    allow_external_orphans: bool = False,
) -> ReconciliationPublicationResult:
    """Persist deterministic order findings and explicitly resolve proven UNKNOWN states.

    With ``order_sha256s=None``, reconcile every persisted OMS order. A supplied sequence
    limits the locked local order set and snapshots to those exact orders. Scoped callers may
    explicitly include external orphan snapshots; keys matching another persisted OMS order
    are rejected.
    """

    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")
    if not isinstance(allow_external_orphans, bool):
        raise TypeError("allow_external_orphans must be a boolean")
    scoped_order_sha256s: tuple[str, ...] | None = None
    if order_sha256s is not None:
        if isinstance(order_sha256s, (str, bytes)) or not isinstance(order_sha256s, Sequence):
            raise TypeError("order_sha256s must be a sequence of lowercase SHA-256 values")
        requested_order_sha256s = tuple(order_sha256s)
        if not requested_order_sha256s:
            raise ValueError("order_sha256s must contain at least one OMS order")
        for order_sha256 in requested_order_sha256s:
            if not isinstance(order_sha256, str):
                raise TypeError("order_sha256s entries must be strings")
            _hash_text(order_sha256, "order_sha256")
        if len(set(requested_order_sha256s)) != len(requested_order_sha256s):
            raise ValueError("order_sha256s must not contain duplicate OMS orders")
        scoped_order_sha256s = tuple(sorted(requested_order_sha256s))
    elif allow_external_orphans:
        raise ValueError("allow_external_orphans requires an explicit OMS order scope")

    external = tuple(
        _fresh_model(item, NormalizedExternalOrderSnapshot, "external snapshot")
        for item in external_snapshots
    )
    external_out_of_scope_keys: set[str] = set()
    if scoped_order_sha256s is not None:
        allowed_order_sha256s = set(scoped_order_sha256s)
        external_out_of_scope_keys = {
            item.order_correlation_key
            for item in external
            if item.order_correlation_key not in allowed_order_sha256s
        }
        if external_out_of_scope_keys and not allow_external_orphans:
            raise ValueError("scoped reconciliation snapshot is outside the requested OMS orders")

    with engine.begin() as connection:
        order_statement = select(oms_orders).order_by(oms_orders.c.order_sha256).with_for_update()
        if scoped_order_sha256s is not None:
            order_statement = order_statement.where(
                oms_orders.c.order_sha256.in_(scoped_order_sha256s)
            )
        order_rows = connection.execute(order_statement).mappings().all()
        if scoped_order_sha256s is not None:
            persisted_order_sha256s = {str(row["order_sha256"]) for row in order_rows}
            if persisted_order_sha256s != set(scoped_order_sha256s):
                raise TradingCoreNotFoundError("an exact requested OMS order was not persisted")
            if external_out_of_scope_keys:
                persisted_external_keys = set(
                    connection.execute(
                        select(oms_orders.c.order_sha256).where(
                            oms_orders.c.order_sha256.in_(external_out_of_scope_keys)
                        )
                    ).scalars()
                )
                if persisted_external_keys:
                    raise ValueError(
                        "scoped reconciliation snapshot matches an out-of-scope persisted OMS order"
                    )

        orders: dict[str, OMSOrder] = {}
        projections: dict[str, OMSProjection] = {}
        for row in order_rows:
            order_sha = str(row["order_sha256"])
            order = _load_order(connection, order_sha, lock=False)
            orders[order_sha] = order
            projections[order_sha] = replay_oms_events(order, _load_events(connection, order))
        result = reconcile_orders(
            orders=orders,
            projections=projections,
            external_snapshots=external,
        )
        canonical_input = canonical_json_bytes(_reconciliation_input(orders, projections, external))
        if result.reconciliation_input_sha256 != canonical_sha256(
            decode_canonical_json_bytes(canonical_input)
        ):
            raise TradingCoreIntegrityError("reconciliation input identity is unstable")
        existing = connection.execute(
            select(reconciliation_runs.c.reconciliation_run_sha256).where(
                reconciliation_runs.c.reconciliation_run_sha256 == result.reconciliation_run_sha256
            )
        ).scalar_one_or_none()
        if existing is not None:
            _verify_reconciliation(connection, result, canonical_input=canonical_input)
            return ReconciliationPublicationResult(result, True)

        connection.execute(
            insert(reconciliation_runs).values(
                reconciliation_run_sha256=result.reconciliation_run_sha256,
                reconciliation_input_sha256=result.reconciliation_input_sha256,
                reconciliation_policy_version=result.reconciliation_policy_version,
                finding_count=len(result.findings),
                canonical_input=canonical_input,
                canonical_run=canonical_json_bytes(result),
                created_at=func.now(),
            )
        )
        for index, finding in enumerate(result.findings, start=1):
            connection.execute(
                insert(reconciliation_findings).values(
                    **_reconciliation_finding_values(
                        finding,
                        run_sha256=result.reconciliation_run_sha256,
                        finding_index=index,
                    )
                )
            )

        external_by_key = {item.order_correlation_key: item for item in external}
        for order_sha in result.resolved_unknown_order_sha256s:
            order = orders[order_sha]
            snapshot = external_by_key[order_sha]
            observation = NormalizedExecutionObservation(
                source_system="RECONCILIATION",
                source_event_id=f"resolve:{result.reconciliation_run_sha256}",
                external_order_id=snapshot.external_order_id,
                event_type=OMSEventType.RECONCILIATION_RESOLVED,
                cumulative_filled_quantity=snapshot.cumulative_filled_quantity,
                cumulative_fill_notional_krw=snapshot.cumulative_fill_notional_krw,
            )
            _append_observation(
                connection,
                order=order,
                observation=observation,
                resolving_unknown_to=snapshot.state,
            )
        _verify_reconciliation(connection, result, canonical_input=canonical_input)
        return ReconciliationPublicationResult(result, False)


__all__ = [
    "OMSAppendResult",
    "ReconciliationPublicationResult",
    "TradingBatchPublicationResult",
    "TradingCoreAuthorityError",
    "TradingCoreConflictError",
    "TradingCoreIntegrityError",
    "TradingCoreNotFoundError",
    "append_execution_observation",
    "build_trading_batch",
    "load_oms_projection",
    "reconcile_persisted_orders",
]
