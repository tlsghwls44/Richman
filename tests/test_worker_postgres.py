"""Real PostgreSQL acceptance in isolated disposable databases, never an external DB."""

from __future__ import annotations

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event, func, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from core.operations.config import WorkerSettings
from core.operations.contracts import EXPECTED_REVISION, RecoverySummary, WorkerState
from core.operations.recovery import RecoveryInspector
from core.operations.runtime import Worker
from core.operations.schema import worker_audit, worker_leases, worker_progress
from core.operations.store import OperationsStore, Ownership, SchemaMismatch
from core.trading import persistence as trading
from tests.test_worker_runtime import SHA

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.integration


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Engine, WorkerSettings, Config]]:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to a disposable non-production PostgreSQL database")
    url = make_url(dsn).set(drivername="postgresql+psycopg")
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail("Worker acceptance requires explicitly disposable loopback PostgreSQL")
    # A fresh DB also proves upgrade from 0012 without existing operational
    # evidence. Only this generated, checked identifier is ever dropped.
    name = "richman_worker_test_" + uuid4().hex
    admin = create_engine(url, isolation_level="AUTOCOMMIT", hide_parameters=True)
    with admin.connect() as c:
        c.exec_driver_sql(f'CREATE DATABASE "{name}"')
    worker_url = url.set(database=name)
    engine = create_engine(
        worker_url,
        hide_parameters=True,
        pool_size=4,
        connect_args={"options": "-c statement_timeout=3000"},
    )
    monkeypatch.setenv("DATABASE_URL", worker_url.render_as_string(hide_password=False))
    monkeypatch.setenv("APP_ENV", "DEVELOPMENT")
    config = Config(str(ROOT / "alembic.ini"))
    settings = WorkerSettings(
        _env_file=None,
        git_sha=SHA,
        worker_expected_git_sha=SHA,
        worker_runtime_scope=uuid4(),
        worker_host_reference=uuid4(),
        worker_database_name=name,
    )
    try:
        command.upgrade(config, "0012_phase10_kis_paper_adapter")
        yield engine, settings, config
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.dispose()


def store_for(database: Any) -> OperationsStore:
    engine, settings, config = database
    command.upgrade(config, "head")
    return OperationsStore(engine, settings)


def test_additive_upgrade_schema_constraints_security_and_safe_downgrade(database: Any) -> None:
    engine, _, config = database
    with engine.connect() as c:
        before = inspect(c).get_table_names(schema="market_data")
        definitions = c.exec_driver_sql("""
            SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod)
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            JOIN pg_attribute a ON a.attrelid=c.oid
            WHERE n.nspname='market_data' AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY c.relname, a.attname
        """).all()
    command.upgrade(config, "head")
    command.check(config)
    with engine.connect() as c:
        assert inspect(c).get_table_names(schema="market_data") == before
        assert (
            c.exec_driver_sql("""
            SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod)
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            JOIN pg_attribute a ON a.attrelid=c.oid
            WHERE n.nspname='market_data' AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY c.relname, a.attname
        """).all()
            == definitions
        )
        assert set(inspect(c).get_table_names(schema="operations")) == {
            "worker_leases",
            "worker_progress",
            "worker_audit",
        }
        assert (
            c.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalar_one()
            == EXPECTED_REVISION
        )
        assert (
            c.exec_driver_sql("""
            SELECT bool_and(c.relrowsecurity) FROM pg_class c
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='operations' AND c.relkind='r'
        """).scalar_one()
            is True
        )
        assert (
            c.exec_driver_sql(
                "SELECT count(*) FROM pg_policies WHERE schemaname='operations'"
            ).scalar_one()
            == 0
        )
        assert (
            c.exec_driver_sql("""
            SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace,
            LATERAL aclexplode(c.relacl) a WHERE n.nspname='operations' AND a.grantee=0
        """).scalar_one()
            == 0
        )
    command.downgrade(config, "0012_phase10_kis_paper_adapter")
    command.upgrade(config, "head")
    command.check(config)
    store = OperationsStore(engine, database[1])
    owner = store.acquire(uuid4())
    assert owner is not None
    with pytest.raises(DBAPIError), engine.begin() as c:
        c.execute(update(worker_leases).values(generation=0))
    with pytest.raises(DBAPIError), engine.begin() as c:
        c.execute(update(worker_progress).values(trading_enabled=True))
    with pytest.raises(DBAPIError), engine.begin() as c:
        c.execute(update(worker_progress).values(state="READY", complete=False))
    with pytest.raises(DBAPIError):
        command.downgrade(config, "0012_phase10_kis_paper_adapter")


def test_atomic_two_worker_collision_generation_renew_release_db_time(database: Any) -> None:
    store = store_for(database)
    instances = [uuid4(), uuid4()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        owners = list(pool.map(store.acquire, instances))
    assert sum(o is not None for o in owners) == 1
    owner = next(o for o in owners if o is not None)
    assert owner.generation == 1
    assert store.status().state == WorkerState.STARTING
    assert not store.renew(
        Ownership(owner.instance, 2), WorkerState.READY, RecoverySummary(complete=True)
    )
    assert not store.renew(Ownership(uuid4(), 1), WorkerState.READY, RecoverySummary(complete=True))
    assert store.renew(owner, WorkerState.READY, RecoverySummary(complete=True))
    status = store.status()
    assert status.state == WorkerState.READY and status.heartbeat_fresh
    assert status.heartbeat_age is not None and 0 <= status.heartbeat_age < 15
    assert status.db_timestamp.endswith("+00:00")
    progress_at = status.progress_at
    store.mark_non_ready(owner, WorkerState.DEGRADED)
    assert store.status().state == WorkerState.DEGRADED
    assert store.status().progress_at == progress_at
    assert store.renew(owner, WorkerState.READY, RecoverySummary(complete=True))
    with store.engine.connect() as c:
        row = c.execute(select(worker_leases)).mappings().one()
        assert (row["expires_at"] - row["last_db_at"]).total_seconds() == 30
    assert not store.release(Ownership(uuid4(), 1))
    assert not store.release(Ownership(owner.instance, 2))
    assert store.release(owner)
    assert not store.release(owner)
    next_owner = store.acquire(uuid4())
    assert next_owner is not None and next_owner.generation == 2
    assert not store.release(owner)


@pytest.mark.parametrize("failure", ["expired", "stale-progress", "db-clock-reversal"])
def test_stale_owner_no_automatic_takeover_or_renew_and_restored_metadata(
    database: Any, failure: str
) -> None:
    store = store_for(database)
    owner = store.acquire(uuid4())
    assert owner is not None
    assert store.renew(owner, WorkerState.READY, RecoverySummary(complete=True))
    with store.engine.begin() as c:
        if failure == "expired":
            c.execute(
                update(worker_leases).values(
                    acquired_at=text("statement_timestamp() - interval '60 seconds'"),
                    last_db_at=text("statement_timestamp() - interval '40 seconds'"),
                    expires_at=text("statement_timestamp() - interval '10 seconds'"),
                )
            )
        elif failure == "stale-progress":
            c.execute(
                update(worker_progress).values(
                    progress_at=text("statement_timestamp() - interval '16 seconds'")
                )
            )
        else:
            c.execute(
                update(worker_leases).values(
                    last_db_at=text("statement_timestamp() + interval '1 hour'")
                )
            )
    assert store.status().state == WorkerState.DEGRADED
    assert not store.renew(owner, WorkerState.READY, RecoverySummary(complete=True))
    assert store.acquire(uuid4()) is None
    assert store.acquire(owner.instance) is None
    # Expiry-looking and unexpired-looking restored rows both remain held.
    assert store.status().generation == 1


def test_audit_append_only_no_delete_truncate_or_evidence_downgrade(database: Any) -> None:
    store = store_for(database)
    assert store.acquire(uuid4()) is not None
    for query in (
        "UPDATE operations.worker_audit SET state='FAILED'",
        "DELETE FROM operations.worker_audit",
        "TRUNCATE operations.worker_audit",
        "DELETE FROM operations.worker_leases",
        "TRUNCATE operations.worker_leases CASCADE",
    ):
        with pytest.raises(DBAPIError), store.engine.begin() as c:
            c.exec_driver_sql(query)
    with store.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(worker_audit)).scalar_one() > 0


def test_actual_schema_mismatch_prevents_ownership(database: Any) -> None:
    engine, settings, _ = database
    with pytest.raises(SchemaMismatch):
        OperationsStore(engine, settings).validate()


def _publish_synthetic_batch(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Any:
    """Use existing accepted fixture publishers, only during test setup."""
    from core.market_data.artifact_store import TemporaryLocalArtifactStore
    from core.market_data.factors import build_factor_snapshot
    from core.market_data.krx_normalization import KrxMarket
    from core.market_data.portfolio import (
        ExactPortfolioRational,
        PortfolioDefinition,
        build_portfolio_snapshot,
    )
    from core.market_data.ranking import build_ranking_snapshot
    from core.market_data.sector_regime import (
        SECTOR_REGIME_DEFINITION_V1,
        build_sector_regime_snapshot,
    )
    from core.market_data.universe import (
        ResearchRunInputPin,
        UniverseRef,
        build_research_universe,
        pin_research_run,
    )
    from core.trading.contracts import TradingCoreDefinition
    from core.trading.service import build_trading_batch
    from tests.test_market_data_universe import AS_OF, TRUSTED_NOW, _definition, _persisted_dataset

    for module in ("capture", "validation", "dataset_publisher"):
        monkeypatch.setattr(f"core.market_data.{module}._utc_now", lambda: TRUSTED_NOW)
    artifacts = TemporaryLocalArtifactStore(tmp_path / "synthetic-artifacts")
    pin, _ = _persisted_dataset(
        engine, artifacts, business_dates=(AS_OF,), include_research_ranking_tie_members=True
    )
    definition = _definition(
        pin=pin, universe_id=f"worker-test-{uuid4().hex}", allowed_security_type_labels=("COMMON",)
    )
    universe = build_research_universe(engine=engine, store=artifacts, definition=definition)
    research_pin = ResearchRunInputPin(
        research_run_id=uuid4(),
        pinned_dataset=pin,
        universe=UniverseRef(
            universe_id=definition.universe_id,
            universe_version=definition.universe_version,
            as_of_date=AS_OF,
            universe_sha256=universe.snapshot.universe_sha256,
        ),
        code_git_sha=SHA,
        research_config_version="worker-test",
        research_config_sha256="4" * 64,
    )
    pin_research_run(engine=engine, store=artifacts, input_pin=research_pin)
    build_factor_snapshot(
        engine=engine, store=artifacts, research_run_id=research_pin.research_run_id
    )
    ranking = build_ranking_snapshot(
        engine=engine, store=artifacts, research_run_id=research_pin.research_run_id
    )
    sector = build_sector_regime_snapshot(
        engine=engine,
        store=artifacts,
        ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
        definition=SECTOR_REGIME_DEFINITION_V1,
    )
    rational = ExactPortfolioRational(numerator=1, denominator=1)
    portfolio = build_portfolio_snapshot(
        engine=engine,
        store=artifacts,
        ranking_snapshot_sha256=ranking.snapshot.ranking_snapshot_sha256,
        sector_regime_snapshot_sha256=sector.snapshot.sector_regime_snapshot_sha256,
        definition=PortfolioDefinition(
            portfolio_id="worker-test",
            portfolio_version="v1",
            top_k=2,
            initial_cash_krw=1_000_000,
            minimum_cash_reserve_krw=100,
            max_single_name_weight=rational,
            max_sector_weight=rational,
            max_turnover=rational,
        ),
    )
    return build_trading_batch(
        engine=engine,
        store=artifacts,
        portfolio_snapshot_sha256=portfolio.snapshot.portfolio_snapshot_sha256,
        definition=TradingCoreDefinition(
            trading_core_id="worker-test",
            trading_core_version="v1",
            max_intent_count=10,
            max_order_quantity=10_000,
            max_order_reference_notional_krw=10_000_000,
            max_batch_reference_notional_krw=20_000_000,
            allowed_markets=(KrxMarket.KOSPI, KrxMarket.KOSDAQ),
        ),
    ).batch


def test_postgres_read_only_recovery_preserves_authority_and_crash_restart(
    database: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = store_for(database)
    batch = _publish_synthetic_batch(store.engine, tmp_path, monkeypatch)
    tables = [
        trading.trading_batches,
        trading.trading_intents,
        trading.trading_risk_decisions,
        trading.oms_orders,
        trading.oms_events,
        trading.reconciliation_runs,
        trading.reconciliation_findings,
    ]

    def durable() -> Any:
        with store.engine.connect() as c:
            return [c.execute(select(t)).all() for t in tables]

    before = durable()
    statements: list[str] = []

    def observe(_c: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        statements.append(statement)

    event.listen(store.engine, "before_cursor_execute", observe)
    try:
        report = RecoveryInspector(store.engine).inspect()
    finally:
        event.remove(store.engine, "before_cursor_execute", observe)
    assert report.safe and report.order_count == len(batch.oms_orders) == 2
    assert all(s.lstrip().upper().startswith(("SELECT", "SET", "SHOW")) for s in statements)
    assert durable() == before
    worker = Worker(store.settings, store, RecoveryInspector(store.engine))
    worker.step()
    assert worker.state == WorkerState.READY
    restarted = Worker(store.settings, store, RecoveryInspector(store.engine))
    restarted.step()
    assert restarted.instance != worker.instance
    assert restarted.state == WorkerState.DEGRADED
    assert durable() == before
    assert worker.shutdown() == WorkerState.DISABLED
    restarted.step()
    assert restarted.state == WorkerState.READY
    assert restarted.owner.generation == 2
    restarted.shutdown()
