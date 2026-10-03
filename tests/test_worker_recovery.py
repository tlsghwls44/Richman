"""Complete persisted authority recovery reuses the accepted read validators."""

from __future__ import annotations

import copy
from datetime import date
from typing import Any
from uuid import uuid4

import pytest

from core.brokers.kis_paper.contracts import BrokerOrderReference, KISExecutionContext
from core.brokers.kis_paper.mapping import build_order_request, make_submission_attempt
from core.brokers.kis_paper.persistence import _attempt_values, _reference_values
from core.market_data.canonical import canonical_sha256
from core.operations.recovery import inspect_authority
from core.trading.contracts import OMSState
from tests.trading_read_support import (
    STAMP,
    TradingSession,
    allow_portfolio_sources,
    event_chain,
    external,
    sample_batch,
)


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, TradingSession]:
    allow_portfolio_sources(monkeypatch)
    portfolio, batch = sample_batch()
    return batch, TradingSession([portfolio], [batch])


def records(session: TradingSession) -> Any:
    return copy.deepcopy(
        (
            session.batches,
            session.intents,
            session.decisions,
            session.orders,
            session.events,
            session.runs,
            session.findings,
            session.attempt_rows,
            session.reference_rows,
        )
    )


def test_complete_read_only_recovery_empty_and_admitted_scope(stored: Any) -> None:
    batch, session = stored
    before = records(session)
    report = inspect_authority(session)
    assert report.safe
    assert report.order_count == report.replayed_order_count == len(batch.oms_orders)
    assert records(session) == before
    assert inspect_authority(TradingSession([], [])).safe


@pytest.mark.parametrize(
    "specs,unknown,submitting",
    [
        ([("SUBMISSION_STARTED", 0, 0), ("SUBMISSION_UNKNOWN", 0, 0)], 1, 0),
        ([("SUBMISSION_STARTED", 0, 0)], 0, 1),
    ],
)
def test_unknown_and_submitting_preserved_across_restarts(
    stored: Any,
    specs: Any,
    unknown: int,
    submitting: int,
) -> None:
    batch, session = stored
    session.set_events(batch.oms_orders[0], event_chain(batch.oms_orders[0], specs))
    before = records(session)
    for _ in range(2):
        report = inspect_authority(session)
        assert report.complete and not report.safe
        assert report.unknown_order_count == unknown
        assert report.submitting_order_count == submitting
        assert report.event_count == len(specs)
    assert records(session) == before


def test_partial_fill_and_duplicate_observation_semantics_unchanged(stored: Any) -> None:
    batch, session = stored
    order = batch.oms_orders[0]
    events = event_chain(
        order,
        [
            ("SUBMISSION_STARTED", 0, 0),
            ("ACKNOWLEDGED", 0, 0),
            ("FILL_UPDATE", 1, 100),
            ("ACKNOWLEDGED", 1, 100),
        ],
    )
    session.set_events(order, events)
    before = records(session)
    report = inspect_authority(session)
    assert report.safe and report.event_count == 4
    assert records(session) == before
    session.events[order.order_sha256].append(copy.deepcopy(session.events[order.order_sha256][-1]))
    assert inspect_authority(session).authority_error_count == 1


@pytest.mark.parametrize("corruption", ["canonical", "event-gap", "orphan-event", "orphan-intent"])
def test_canonical_and_event_chain_corruption_cannot_be_ready(stored: Any, corruption: str) -> None:
    batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0)])
    )
    if corruption == "canonical":
        session.batches[batch.batch_sha256]["canonical_batch"] = b"{bad_canary_secret}"
    elif corruption == "event-gap":
        session.events[order.order_sha256].pop(0)
    elif corruption == "orphan-event":
        orphan = dict(session.events[order.order_sha256][0], order_sha256="f" * 64)
        session.events["f" * 64] = [orphan]
    else:
        session.intents["f" * 64] = [
            dict(session.intents[batch.batch_sha256][0], batch_sha256="f" * 64)
        ]
    report = inspect_authority(session)
    assert not report.complete and report.authority_error_count == 1


@pytest.mark.parametrize(
    "bound",
    ["orders", "events", "per-order-events", "canonical-bytes", "batches", "portfolio-ancestry"],
)
def test_scope_and_read_budget_overflow_never_truncated_success(
    stored: Any, bound: str, monkeypatch: Any
) -> None:
    batch, session = stored
    order = batch.oms_orders[0]
    if bound == "orders":
        session.orders["overflow"] = [
            dict(session.orders[batch.batch_sha256][0], order_sha256=f"{i:064x}")
            for i in range(257)
        ]
    elif bound in {"events", "per-order-events"}:
        event = event_chain(order, [("SUBMISSION_STARTED", 0, 0)])[0]
        session.set_events(order, (event,) * (4097 if bound == "events" else 1025))
    elif bound == "canonical-bytes":
        session.batches[batch.batch_sha256]["canonical_batch"] = b"x" * (8 * 1024 * 1024 + 1)
    elif bound == "batches":
        session.batches.update(
            {
                f"{i:064x}": dict(session.batches[batch.batch_sha256], batch_sha256=f"{i:064x}")
                for i in range(65)
            }
        )
    else:
        from core.read_models.portfolio_contracts import PortfolioReadLimitError

        def overflow(*_args: Any) -> None:
            raise PortfolioReadLimitError

        monkeypatch.setattr("core.read_models.trading_authority.verify_portfolio", overflow)
    report = inspect_authority(session)
    assert not report.complete and report.budget_exceeded


def test_reconciliation_mismatch_and_crosslink_corruption(stored: Any) -> None:
    batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0)])
    )
    run = session.add_run((order,), (external(order, OMSState.FILLED, filled=4, notional=400),))
    report = inspect_authority(session)
    assert report.complete and not report.safe
    assert report.reconciliation_mismatch_count > 0
    session.runs[run.reconciliation_run_sha256]["canonical_input"] = b"{}"
    assert inspect_authority(session).authority_error_count == 1


def test_non_admitted_provider_evidence_is_incomplete(stored: Any) -> None:
    batch, session = stored
    order = batch.oms_orders[0]
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0)], source_system="REAL_KIS")
    )
    report = inspect_authority(session)
    assert not report.complete and report.authority_unavailable


def add_attempt(session: TradingSession, order: Any) -> Any:
    request = build_order_request(
        order=order,
        limit_price_krw=100,
        context=KISExecutionContext(
            paper_account_scope_id=str(uuid4()), trading_date_kst=date(2026, 10, 3)
        ),
    )
    attempt = make_submission_attempt(request=request, created_at=STAMP)
    session.attempt_rows.append(_attempt_values(attempt))
    return attempt


def test_consumed_ready_and_unfinished_attempts_are_reported_without_repair(stored: Any) -> None:
    batch, session = stored
    order = batch.oms_orders[0]
    add_attempt(session, order)
    before = records(session)
    report = inspect_authority(session)
    assert report.complete and report.attempt_count == 1
    assert report.consumed_ready_attempt_count == report.unfinished_attempt_count == 1
    assert not report.safe
    assert records(session) == before
    session.set_events(
        order, event_chain(order, [("SUBMISSION_STARTED", 0, 0)], source_system="KIS_PAPER_FAKE")
    )
    report = inspect_authority(session)
    assert report.complete and report.submitting_order_count == report.unfinished_attempt_count == 1


def test_attempt_reference_inconsistencies_and_integrity(stored: Any) -> None:
    batch, session = stored
    order = batch.oms_orders[0]
    attempt = add_attempt(session, order)
    data = dict(
        attempt.model_dump(
            exclude={"attempt_sha256", "execution_notional_krw", "tr_id", "ord_dvsn"}
        ),
        krx_fwdg_ord_orgno="synthetic",
        odno="synthetic",
        ord_tmd="090000",
        attempt_sha256=attempt.attempt_sha256,
    )
    identity = {k: v for k, v in data.items() if k != "created_at"}
    reference = BrokerOrderReference(
        broker_order_reference_sha256=canonical_sha256(identity), **data
    )
    session.reference_rows.append(_reference_values(reference))
    session.set_events(
        order,
        event_chain(
            order,
            [("SUBMISSION_STARTED", 0, 0), ("ACKNOWLEDGED", 0, 0)],
            source_system="KIS_PAPER_FAKE",
        ),
    )
    report = inspect_authority(session)
    assert report.complete and report.attempt_inconsistency_count == 1
    assert not report.safe
    session.attempt_rows[0]["canonical_attempt"] = b"{}"
    assert inspect_authority(session).authority_error_count == 1
