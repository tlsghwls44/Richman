"""Real PostgreSQL read-only evidence and complete authority preservation."""

import io
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, insert, select, update

from core.notifications.adapters import InMemoryNotificationAdapter
from core.notifications.contracts import AlertReason, Decision, IncidentEvidence
from core.notifications.engine import AlertEngine
from core.notifications.evaluation import evaluate
from core.notifications.journal import AlertJournal
from core.observability.contracts import Availability, ObservationReason
from core.observability.reader import ObservationReader, observer_engine
from core.operations.contracts import EventType, RecoverySummary, WorkerState
from core.operations.logging import WorkerLogger
from core.operations.runtime import Worker
from core.operations.schema import worker_audit, worker_leases, worker_progress
from services.observability.cli import publish_once
from tests.test_worker_postgres import database as database
from tests.test_worker_postgres import store_for
from tools.drill_release import authority_snapshot

pytestmark = pytest.mark.integration


def all_authority(engine):
    result = authority_snapshot(engine)
    with engine.connect() as c:
        for table in (worker_leases, worker_progress, worker_audit):
            result[table.name] = sorted(repr(tuple(row)) for row in c.execute(select(table)))
    return result


@pytest.mark.parametrize("unknown_count", [0, 1])
def test_real_snapshot_metrics_alerts_preserve_financial_and_operations_authority(
    database, tmp_path, unknown_count
):
    store = store_for(database)
    engine, settings, _ = database

    class Inspector:
        def inspect(self):
            return RecoverySummary(
                complete=True,
                order_count=1,
                replayed_order_count=1,
                event_count=3,
                unknown_order_count=unknown_count,
            )

    worker = Worker(
        settings, store, Inspector(), logger=WorkerLogger(settings.identity(), io.StringIO())
    )
    worker.step()
    assert worker.state == (WorkerState.DEGRADED if unknown_count else WorkerState.READY)
    before = all_authority(engine)
    observed_sql = []
    reader_engine = observer_engine(settings)

    @event.listens_for(reader_engine, "before_cursor_execute")
    def inspect_sql(connection, cursor, statement, parameters, context, executemany):
        observed_sql.append(statement)
        assert statement.lstrip().upper().startswith(("SELECT", "SET"))

    try:
        s = ObservationReader(reader_engine, settings).observe()
        assert s.worker_availability == s.recovery_availability == Availability.AVAILABLE
        assert s.counts.unknown_order_count == unknown_count
        assert s.recovery_complete is (unknown_count == 0)
        adapter = InMemoryNotificationAdapter()
        alerts = AlertEngine(AlertJournal(tmp_path / "state"), adapter)
        assert (
            publish_once(
                s,
                metrics_directory=tmp_path / "metrics",
                alert_engine=alerts,
                now=datetime.now(UTC),
                emit=lambda _event: None,
            )
            == unknown_count
        )
        assert all_authority(engine) == before
        assert all(
            request.event.reason_code == AlertReason.UNKNOWN_PRESENT for request in adapter.requests
        )
        assert len(adapter.requests) == unknown_count
        assert any("worker_leases" in sql for sql in observed_sql)
        assert any("worker_progress" in sql for sql in observed_sql)
        assert any("worker_audit" in sql for sql in observed_sql)
        assert not any("trading." in sql or "market_data." in sql for sql in observed_sql)
    finally:
        reader_engine.dispose()
        worker.shutdown()


def test_real_repeatable_read_read_only_timeouts_and_schema_rejection(database):
    engine, settings, _ = database
    reader_engine = observer_engine(settings)
    try:
        # Fixture is deliberately at 0012 until store_for upgrades it.
        incompatible = ObservationReader(reader_engine, settings).observe()
        assert (
            incompatible.db_success
            and incompatible.reason == ObservationReason.SCHEMA_OR_BINDING_INCOMPATIBLE
        )
        store_for(database)
        checks = []

        @event.listens_for(reader_engine, "before_cursor_execute")
        def contract(connection, cursor, statement, parameters, context, executemany):
            if statement.startswith("SELECT statement_timestamp()"):
                cursor.execute("SHOW transaction_read_only")
                assert cursor.fetchone()[0] == "on"
                cursor.execute("SHOW transaction_isolation")
                assert cursor.fetchone()[0] == "repeatable read"
                cursor.execute("SHOW statement_timeout")
                assert cursor.fetchone()[0] == "3s"
                checks.append(True)

        assert ObservationReader(reader_engine, settings).observe().binding_checked
        assert checks == [True]
    finally:
        reader_engine.dispose()


def test_real_ready_milestone_and_scope_generation_audit_fencing(database):
    store = store_for(database)
    engine, settings, _ = database

    class Inspector:
        def inspect(self):
            return RecoverySummary(complete=True)

    worker = Worker(
        settings, store, Inspector(), logger=WorkerLogger(settings.identity(), io.StringIO())
    )
    before_recovery = store.status().db_timestamp
    worker.step()
    assert store.renew(worker.owner, WorkerState.RECOVERING, RecoverySummary())
    reader = ObservationReader(engine, settings)
    s = reader.observe()
    assert s.ready_milestone_at is not None and s.counts is None
    prior = IncidentEvidence(
        latest_at=datetime.fromisoformat(before_recovery),
        epoch_fingerprint=s.epoch_fingerprint,
        generation=s.generation,
    )
    assert {
        d.reason: d.decision
        for d in evaluate(s, now=datetime.now(UTC), incidents={AlertReason.UNKNOWN_PRESENT: prior})
    }[AlertReason.UNKNOWN_PRESENT] == Decision.CLEAR
    with engine.begin() as c:
        # Same scope but different contender with null generation never becomes
        # current-owner FAILED / renewal-loss authority.
        c.execute(
            insert(worker_audit).values(
                audit_id=uuid4(),
                environment=settings.app_env.value,
                runtime_scope=settings.worker_runtime_scope,
                worker_instance=uuid4(),
                deployment_sha=settings.git_sha,
                generation=None,
                state="FAILED",
                event_type="FAILED",
            )
        )
    assert reader.observe().ready_milestone_at is not None
    store.audit(
        worker.instance, worker.owner.generation, WorkerState.DEGRADED, EventType.RECOVERY_BLOCKED
    )
    assert reader.observe().ready_milestone_at is None
    worker.shutdown()


@pytest.mark.parametrize("case", ["binding", "stale", "future", "old_generation", "released"])
def test_real_reader_rejects_unqualified_progress(database, case):
    store = store_for(database)
    engine, settings, _ = database
    owner = store.acquire(uuid4())
    assert store.renew(owner, WorkerState.READY, RecoverySummary(complete=True))
    with engine.begin() as c:
        row = c.execute(select(worker_leases)).mappings().one()
        if case == "binding":
            c.execute(update(worker_leases).values(deployment_sha="b" * 40))
        elif case == "stale":
            c.execute(
                update(worker_leases).values(acquired_at=row["acquired_at"] - timedelta(seconds=20))
            )
            c.execute(
                update(worker_progress).values(
                    progress_at=row["acquired_at"] - timedelta(seconds=16),
                    last_completed_check_at=row["acquired_at"] - timedelta(seconds=16),
                )
            )
        elif case == "future":
            future = datetime.now(UTC) + timedelta(seconds=30)
            c.execute(
                update(worker_progress).values(progress_at=future, last_completed_check_at=future)
            )
        elif case == "old_generation":
            c.execute(update(worker_progress).values(generation=2))
    if case == "released":
        assert store.release(owner)
    s = ObservationReader(engine, settings).observe()
    assert s.counts is None and s.recovery_availability != Availability.AVAILABLE
    if case == "binding":
        assert s.reason == ObservationReason.SCHEMA_OR_BINDING_INCOMPATIBLE and s.db_success
    if case == "future":
        assert s.reason == ObservationReason.CLOCK_INVALID
    if case == "stale":
        assert s.ownership_valid and not s.heartbeat_fresh
