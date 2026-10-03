"""Independent persisted Trading rows for read/API acceptance; no broker transport."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from core.brokers.kis_paper.persistence import (
    kis_paper_broker_order_references,
    kis_paper_submission_attempts,
)
from core.market_data.canonical import canonical_json_bytes
from core.market_data.persistence import portfolio_snapshots
from core.read_models import portfolio_authority
from core.trading import persistence as db
from core.trading.contracts import (
    NormalizedExecutionObservation,
    NormalizedExternalOrderSnapshot,
    OMSEvent,
    OMSEventType,
    OMSOrder,
    OMSState,
    TradingBatch,
    TradingCoreDefinition,
)
from core.trading.oms import make_event, replay_oms_events
from core.trading.reconciliation import reconcile_orders
from core.trading.risk import build_batch
from core.trading.service import (
    _batch_rows,
    _event_values,
    _reconciliation_finding_values,
    _reconciliation_input,
)
from tests.test_market_data_portfolio import _derive
from tests.test_portfolio_read_models import PortfolioSession, Result

STAMP = datetime(2026, 10, 3, 0, tzinfo=UTC)


def definition(**overrides: Any) -> TradingCoreDefinition:
    return TradingCoreDefinition.model_validate(
        {
            "trading_core_id": "read-tests",
            "trading_core_version": "v1",
            "max_intent_count": 2000,
            "max_order_quantity": 10**25,
            "max_order_reference_notional_krw": 10**30,
            "max_batch_reference_notional_krw": 10**32,
            "allowed_markets": ("KOSPI", "KOSDAQ"),
            **overrides,
        },
        strict=False,
    )


def sample_batch(**definition_overrides: Any) -> tuple[Any, TradingBatch]:
    portfolio = _derive((("000001", 1, "sector A"), ("000002", 2, "sector B")))
    return portfolio, build_batch(snapshot=portfolio, definition=definition(**definition_overrides))


class TradingSession:
    """SELECT-only SQLAlchemy query double with mutable independent stored rows.

    SQLite executes only the read expressions against unconstrained test rows;
    this is not a production database implementation or a PostgreSQL PASS claim.
    The existing Portfolio SELECT double supplies accepted parent verification.
    """

    def __init__(self, portfolios: list[Any], batches: list[TradingBatch]) -> None:
        self.portfolio_session = PortfolioSession(portfolios)
        self.batches: dict[str, dict[str, Any]] = {}
        self.intents: dict[str, list[dict[str, Any]]] = {}
        self.decisions: dict[str, list[dict[str, Any]]] = {}
        self.orders: dict[str, list[dict[str, Any]]] = {}
        self.events: dict[str, list[dict[str, Any]]] = {}
        self.runs: dict[str, dict[str, Any]] = {}
        self.findings: dict[str, list[dict[str, Any]]] = {}
        self.attempt_rows: list[dict[str, Any]] = []
        self.reference_rows: list[dict[str, Any]] = []
        self.statements: list[Select[Any]] = []
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        self.connection = self.engine.connect()
        self.connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS market_data")
        self.tables = [
            db.trading_batches,
            db.trading_intents,
            db.trading_risk_decisions,
            db.oms_orders,
            db.oms_events,
            db.reconciliation_runs,
            db.reconciliation_findings,
            portfolio_snapshots,
            kis_paper_submission_attempts,
            kis_paper_broker_order_references,
        ]
        for table in self.tables:
            fields = []
            for column in table.c:
                kind = (
                    "BLOB"
                    if column.type.__class__.__name__ == "LargeBinary"
                    else (
                        "INTEGER"
                        if column.type.__class__.__name__ in ("BigInteger", "Integer")
                        else "TEXT"
                    )
                )
                fields.append(f'"{column.name}" {kind}')
            self.connection.exec_driver_sql(
                f'CREATE TABLE market_data."{table.name}" ({", ".join(fields)})'
            )
        self.session = Session(bind=self.connection)
        for index, batch in enumerate(batches):
            self.add_batch(batch, created_at=STAMP + timedelta(minutes=index))

    def add_batch(self, batch: TradingBatch, *, created_at: datetime = STAMP) -> None:
        sha = batch.batch_sha256
        self.batches[sha] = {
            "batch_sha256": sha,
            "portfolio_snapshot_sha256": batch.portfolio_snapshot_sha256,
            "definition_sha256": batch.definition_sha256,
            "status": batch.status.value,
            "result_grade": batch.result_grade,
            "intent_count": len(batch.intents),
            "risk_decision_count": len(batch.risk_decisions),
            "oms_order_count": len(batch.oms_orders),
            "canonical_batch": canonical_json_bytes(batch),
            "created_at": created_at,
        }
        self.intents[sha], self.decisions[sha], self.orders[sha] = _batch_rows(batch)

    def set_events(self, order: OMSOrder, events: tuple[OMSEvent, ...]) -> None:
        self.events[order.order_sha256] = [_event_values(event) for event in events]

    def add_run(
        self,
        orders: tuple[OMSOrder, ...],
        external: tuple[NormalizedExternalOrderSnapshot, ...],
        *,
        created_at: datetime = STAMP,
        resolve: bool = True,
    ) -> Any:
        local = {order.order_sha256: order for order in orders}
        projections = {
            key: replay_oms_events(
                order,
                tuple(
                    OMSEvent.model_validate_json(row["canonical_event"])
                    for row in self.events.get(key, [])
                ),
            )
            for key, order in local.items()
        }
        run = reconcile_orders(orders=local, projections=projections, external_snapshots=external)
        sha = run.reconciliation_run_sha256
        self.runs[sha] = {
            "reconciliation_run_sha256": sha,
            "reconciliation_input_sha256": run.reconciliation_input_sha256,
            "reconciliation_policy_version": run.reconciliation_policy_version,
            "finding_count": len(run.findings),
            "canonical_input": canonical_json_bytes(
                _reconciliation_input(local, projections, external)
            ),
            "canonical_run": canonical_json_bytes(run),
            "created_at": created_at,
        }
        self.findings[sha] = [
            _reconciliation_finding_values(finding, run_sha256=sha, finding_index=index)
            for index, finding in enumerate(run.findings, start=1)
        ]
        if resolve:
            ext = {item.order_correlation_key: item for item in external}
            for key in run.resolved_unknown_order_sha256s:
                snapshot = ext[key]
                event = make_event(
                    order=local[key],
                    previous=projections[key],
                    observation=NormalizedExecutionObservation(
                        source_system="RECONCILIATION",
                        source_event_id=f"resolve:{sha}",
                        external_order_id=snapshot.external_order_id,
                        event_type=OMSEventType.RECONCILIATION_RESOLVED,
                        cumulative_filled_quantity=snapshot.cumulative_filled_quantity,
                        cumulative_fill_notional_krw=snapshot.cumulative_fill_notional_krw,
                    ),
                    event_index=len(projections[key].events) + 1,
                    resolving_unknown_to=snapshot.state,
                )
                self.events.setdefault(key, []).append(_event_values(event))
        return run

    def execute(self, statement: Any) -> Any:
        assert isinstance(statement, Select), "Product reads must only execute SELECT"
        self.statements.append(statement)
        sources = statement.get_final_froms()
        if len(sources) == 1 and getattr(sources[0], "name", "").startswith("portfolio_"):
            return self.portfolio_session.execute(statement)
        rows = {
            "trading_batches": list(self.batches.values()),
            "trading_intents": [row for values in self.intents.values() for row in values],
            "trading_risk_decisions": [row for values in self.decisions.values() for row in values],
            "oms_orders": [row for values in self.orders.values() for row in values],
            "oms_events": [row for values in self.events.values() for row in values],
            "reconciliation_runs": list(self.runs.values()),
            "reconciliation_findings": [row for values in self.findings.values() for row in values],
            "portfolio_snapshots": list(self.portfolio_session.parents.values()),
            "kis_paper_submission_attempts": self.attempt_rows,
            "kis_paper_broker_order_references": self.reference_rows,
        }
        for table in self.tables:
            self.connection.exec_driver_sql(f'DELETE FROM market_data."{table.name}"')
            for row in rows[table.name]:
                fields = list(row)
                values = tuple(
                    value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
                    if isinstance(value, datetime)
                    else value.isoformat()
                    if hasattr(value, "isoformat")
                    else value
                    for value in row.values()
                )
                names = ", ".join(f'"{name}"' for name in fields)
                markers = ", ".join("?" for _ in fields)
                self.connection.exec_driver_sql(
                    f'INSERT INTO market_data."{table.name}" ({names}) VALUES ({markers})', values
                )
        selected = self.session.execute(statement).mappings().all()
        normalized = []
        for selected_row in selected:
            record = dict(selected_row)
            if isinstance(record.get("created_at"), datetime):
                record["created_at"] = record["created_at"].replace(tzinfo=UTC)
            normalized.append(record)
        return Result(normalized)


def allow_portfolio_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(portfolio_authority, "_verify_sources", lambda *_args: None)
    monkeypatch.setattr(portfolio_authority, "datasets_displayable", lambda *_args, **_kw: True)


def event_chain(
    order: OMSOrder,
    specs: list[tuple[OMSEventType | str, int, int]],
    *,
    source_system: str = "SYNTHETIC",
) -> tuple[OMSEvent, ...]:
    events: tuple[OMSEvent, ...] = ()
    for index, (kind, filled, notional) in enumerate(specs, start=1):
        event = make_event(
            order=order,
            previous=replay_oms_events(order, events),
            observation=NormalizedExecutionObservation(
                source_system=source_system,
                source_event_id=f"test-event-{index}",
                external_order_id="DEMO-EXT-TEST",
                event_type=OMSEventType(kind),
                cumulative_filled_quantity=filled,
                cumulative_fill_notional_krw=notional,
            ),
            event_index=index,
        )
        events += (event,)
    return events


def external(
    order: OMSOrder,
    state: OMSState = OMSState.ACKNOWLEDGED,
    *,
    filled: int = 0,
    notional: int = 0,
    quantity: int | None = None,
) -> Any:
    return NormalizedExternalOrderSnapshot(
        order_correlation_key=order.order_sha256,
        external_order_id="DEMO-EXT-TEST",
        state=state,
        requested_quantity=quantity or order.requested_quantity,
        cumulative_filled_quantity=filled,
        cumulative_fill_notional_krw=notional,
    )
