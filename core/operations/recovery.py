"""Complete bounded SELECT-only recovery; no new orders, events or repairs."""

import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import Engine, Table, func, select
from sqlalchemy.orm import Session

from core.brokers.kis_paper import persistence as paper
from core.brokers.kis_paper.contracts import BrokerOrderReference, KISPaperSubmissionAttempt
from core.operations.contracts import RecoverySummary
from core.read_models.portfolio_contracts import PortfolioReadLimitError
from core.read_models.research_common import ResearchIntegrityError, ResearchNotFound
from core.read_models.trading_authority import (
    TradingReadBudget,
    _preflight,
    decode_model,
    verify_batch,
    verify_order,
    verify_run,
)
from core.read_models.trading_contracts import (
    MAX_BATCH_CLOSURES,
    MAX_EVENTS_PER_REQUEST,
    MAX_REPLAYED_ORDERS,
    MAX_REQUEST_AUTHORITY_BYTES,
    MAX_RUN_CLOSURES,
    MAX_SCALAR_CANONICAL_BYTES,
    TradingCoreReadLimitError,
)
from core.trading import persistence as db
from core.trading.contracts import OMSState, ReconciliationFindingType


def _inventory(session: Session, table: Table, key: str, maximum: int) -> list[str]:
    count = (
        session.execute(select(func.count().label("count")).select_from(table))
        .mappings()
        .one()["count"]
    )
    if count > maximum:
        raise TradingCoreReadLimitError("Complete recovery inventory exceeds bounded scope")
    rows = (
        session.execute(select(table.c[key]).order_by(table.c[key]).limit(maximum + 1))
        .mappings()
        .all()
    )
    if len(rows) != count:
        raise ResearchIntegrityError("Recovery inventory changed")
    return [row[key] for row in rows]


def inspect_authority(session: Session) -> RecoverySummary:
    """Caller supplies one stable read-only snapshot of the entire bound database."""
    counts: dict[str, Any] = {}
    budget = TradingReadBudget()
    try:
        counts["order_count"] = (
            session.execute(select(func.count().label("count")).select_from(db.oms_orders))
            .mappings()
            .one()["count"]
        )
        counts["event_count"] = (
            session.execute(select(func.count().label("count")).select_from(db.oms_events))
            .mappings()
            .one()["count"]
        )
        if counts["event_count"] > MAX_EVENTS_PER_REQUEST:
            raise TradingCoreReadLimitError("Complete recovery event inventory exceeded")
        batches = _inventory(session, db.trading_batches, "batch_sha256", MAX_BATCH_CLOSURES)
        orders = _inventory(session, db.oms_orders, "order_sha256", MAX_REPLAYED_ORDERS)
        runs = _inventory(
            session, db.reconciliation_runs, "reconciliation_run_sha256", MAX_RUN_CLOSURES
        )
        for sha in batches:
            verify_batch(session, sha, budget)
        # Verify global child membership as well as every admitted parent. This
        # detects orphan children in damaged/restored databases without hiding
        # them behind a join, UI filter or recent-row selection.
        for table, expected in (
            (db.trading_intents, sum(len(v.batch.intents) for v in budget.batches.values())),
            (
                db.trading_risk_decisions,
                sum(len(v.batch.risk_decisions) for v in budget.batches.values()),
            ),
            (db.oms_orders, sum(len(v.batch.oms_orders) for v in budget.batches.values())),
        ):
            actual = (
                session.execute(select(func.count().label("count")).select_from(table))
                .mappings()
                .one()["count"]
            )
            if actual != expected:
                raise ResearchIntegrityError("Recovery complete child inventory differs")
        for sha in orders:
            order = verify_order(session, sha, budget)
            counts["replayed_order_count"] = counts.get("replayed_order_count", 0) + 1
            for field, state in (
                ("unknown_order_count", OMSState.UNKNOWN),
                ("submitting_order_count", OMSState.SUBMITTING),
            ):
                counts[field] = counts.get(field, 0) + int(order.projection.state == state)
            if any(
                e.source_system not in {"SYNTHETIC", "KIS_PAPER_FAKE", "RECONCILIATION"}
                for e in order.projection.events
            ):
                raise ResearchNotFound
        if budget.event_count != counts["event_count"]:
            raise ResearchIntegrityError("Recovery orphan or uninspected events")
        for sha in runs:
            run = verify_run(session, sha, budget)
            counts["reconciliation_mismatch_count"] = counts.get(
                "reconciliation_mismatch_count", 0
            ) + sum(
                finding.finding_type != ReconciliationFindingType.MATCHED
                for finding in run.run.findings
            )
        finding_count = (
            session.execute(
                select(func.count().label("count")).select_from(db.reconciliation_findings)
            )
            .mappings()
            .one()["count"]
        )
        if finding_count != sum(len(v.run.findings) for v in budget.runs.values()):
            raise ResearchIntegrityError("Recovery orphan reconciliation findings")
        _inspect_attempts(session, budget, counts)
        return RecoverySummary(complete=True, **counts)
    except (TradingCoreReadLimitError, PortfolioReadLimitError, TimeoutError):
        return RecoverySummary(**counts, budget_exceeded=True)
    except ResearchNotFound:
        return RecoverySummary(**counts, authority_unavailable=True)
    except (
        ResearchIntegrityError,
        paper.KISPaperPersistenceIntegrityError,
        ValueError,
        TypeError,
        KeyError,
    ):
        return RecoverySummary(**counts, authority_error_count=1)


def _inspect_attempts(session: Session, budget: TradingReadBudget, counts: dict[str, Any]) -> None:
    attempts: dict[str, KISPaperSubmissionAttempt] = {}
    references: dict[str, BrokerOrderReference] = {}
    for table, model, blob, label in (
        (
            paper.kis_paper_submission_attempts,
            KISPaperSubmissionAttempt,
            "canonical_attempt",
            "attempt",
        ),
        (
            paper.kis_paper_broker_order_references,
            BrokerOrderReference,
            "canonical_reference",
            "reference",
        ),
    ):
        count, _ = _preflight(
            session,
            table,
            True,
            budget,
            max_count=MAX_REPLAYED_ORDERS,
            maximum=MAX_SCALAR_CANONICAL_BYTES,
            max_total=MAX_REQUEST_AUTHORITY_BYTES,
        )
        rows = session.execute(select(table).limit(MAX_REPLAYED_ORDERS + 1)).mappings().all()
        if len(rows) != count:
            raise ResearchIntegrityError("Phase 10 inventory changed")
        for row in rows:
            value = decode_model(bytes(row[blob]), model)
            if isinstance(value, KISPaperSubmissionAttempt):
                paper._verify_row(row, paper._attempt_values(value), label)
                if value.attempt_sha256 in attempts:
                    raise ResearchIntegrityError("Duplicate Phase 10 attempt identity")
                attempts[value.attempt_sha256] = value
            elif isinstance(value, BrokerOrderReference):
                paper._verify_row(row, paper._reference_values(value), label)
                if value.attempt_sha256 in references:
                    raise ResearchIntegrityError("Duplicate Phase 10 reference identity")
                references[value.attempt_sha256] = value
    counts["attempt_count"] = len(attempts)
    counts["attempt_inconsistency_count"] = len(set(references) - set(attempts))
    for sha, attempt in attempts.items():
        order = budget.orders.get(attempt.oms_order_sha256)
        if order is None:
            counts["attempt_inconsistency_count"] += 1
            continue
        if (attempt.side, attempt.pdno, attempt.requested_quantity) != (
            order.order.side,
            order.order.short_code,
            order.order.requested_quantity,
        ):
            counts["attempt_inconsistency_count"] += 1
        state = order.projection.state
        counts["consumed_ready_attempt_count"] = counts.get(
            "consumed_ready_attempt_count", 0
        ) + int(state == OMSState.READY)
        reference = references.get(sha)
        unfinished = state in {OMSState.READY, OMSState.SUBMITTING} or (
            reference is None and state != OMSState.REJECTED
        )
        counts["unfinished_attempt_count"] = counts.get("unfinished_attempt_count", 0) + int(
            unfinished
        )
        if reference is not None:
            fields = (
                "oms_order_sha256",
                "paper_account_scope_id",
                "trading_date_kst",
                "side",
                "pdno",
                "exchange",
                "requested_quantity",
                "limit_price_krw",
            )
            if any(getattr(reference, f) != getattr(attempt, f) for f in fields):
                counts["attempt_inconsistency_count"] += 1
            if any(
                e.external_order_id is not None
                and e.external_order_id != reference.broker_order_reference_sha256
                for e in order.projection.events
            ):
                counts["attempt_inconsistency_count"] += 1


class RecoveryInspector:
    def __init__(self, engine: Engine, monotonic: Callable[[], float] = time.monotonic) -> None:
        self.engine = engine
        self.monotonic = monotonic

    def inspect(self) -> RecoverySummary:
        deadline = self.monotonic() + 10
        with self.engine.connect().execution_options(isolation_level="REPEATABLE READ") as c:
            with c.begin():
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                # Server statement timeout and an overall monotonic read deadline
                # bound shutdown latency, including a long authority inventory.
                c.exec_driver_sql("SET LOCAL statement_timeout = 3000")
                with Session(bind=c) as session:
                    from sqlalchemy import event

                    def check_deadline(*_args: Any) -> None:
                        if self.monotonic() >= deadline:
                            raise TimeoutError("Recovery deadline exceeded")

                    event.listen(c, "before_execute", check_deadline)
                    try:
                        return inspect_authority(session)
                    finally:
                        event.remove(c, "before_execute", check_deadline)
