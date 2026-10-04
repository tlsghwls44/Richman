"""Compose accepted synthetic fixtures before the recovery drill freezes writes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import Engine

from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.backtesting import BacktestDefinition, RankingSnapshotRef, build_backtest
from core.market_data.factors import build_factor_snapshot
from core.market_data.persistence import raw_artifacts
from core.market_data.ranking import build_ranking_snapshot
from core.market_data.universe import (
    ResearchRunInputPin,
    UniverseRef,
    build_research_universe,
    pin_research_run,
)
from core.operations import schema as ops
from core.operations.contracts import RecoverySummary
from core.recovery_drill.contracts import BASELINE
from core.trading.service import reconcile_persisted_orders
from tests.test_market_data_universe import AS_OF, _definition, _persisted_dataset
from tests.test_worker_postgres import _publish_synthetic_batch
from tools.drill_release import publish_unknown_fixture


def seed(engine: Engine, root: Path) -> str:
    with pytest.MonkeyPatch.context() as patch:
        batch = _publish_synthetic_batch(engine, root, patch)
        unknown = publish_unknown_fixture(engine, batch)
        reconcile_persisted_orders(engine=engine, external_snapshots=())
        store = TemporaryLocalArtifactStore(root / "synthetic-artifacts")
        dates = (AS_OF, AS_OF + timedelta(days=1), AS_OF + timedelta(days=4))
        pin, _ = _persisted_dataset(
            engine, store, business_dates=dates, include_research_ranking_tie_members=True
        )
        rankings = []
        for i, day in enumerate(dates):
            definition = _definition(
                pin=pin,
                universe_id=f"recovery-{i}-{uuid4().hex}",
                as_of_date=day,
                allowed_security_type_labels=("COMMON",),
            )
            universe = build_research_universe(engine=engine, store=store, definition=definition)
            input_pin = ResearchRunInputPin(
                research_run_id=uuid4(),
                pinned_dataset=pin,
                universe=UniverseRef(
                    universe_id=definition.universe_id,
                    universe_version=definition.universe_version,
                    as_of_date=day,
                    universe_sha256=universe.snapshot.universe_sha256,
                ),
                code_git_sha=BASELINE,
                research_config_version="synthetic-recovery-v1",
                research_config_sha256="4" * 64,
            )
            pin_research_run(engine=engine, store=store, input_pin=input_pin)
            build_factor_snapshot(
                engine=engine, store=store, research_run_id=input_pin.research_run_id
            )
            rankings.append(
                build_ranking_snapshot(
                    engine=engine, store=store, research_run_id=input_pin.research_run_id
                ).snapshot
            )
        build_backtest(
            engine=engine,
            store=store,
            definition=BacktestDefinition(
                backtest_id=f"recovery-{uuid4().hex}",
                backtest_version="v1",
                ranking_sequence=tuple(
                    RankingSnapshotRef(
                        ranking_snapshot_sha256=r.ranking_snapshot_sha256, as_of_date=r.as_of_date
                    )
                    for r in rankings
                ),
                top_k=1,
                entry_cost_bps=5,
                exit_cost_bps=5,
                oos_start_signal_date=dates[1],
            ),
        )
    now = datetime.now(UTC)
    # A DB-referenced raw object with no published lineage must still be backed up.
    extra = store.put(b"SYNTHETIC_UNPUBLISHED_RECOVERY_RAW_V1")
    with engine.begin() as c:
        c.execute(
            raw_artifacts.insert().values(
                content_sha256=extra.identity.content_sha256,
                content_length=extra.identity.content_length,
            )
        )
        for offset, released in (
            (-86400, False),
            (-120, False),
            (-1, False),
            (86400, False),
            (-86400, True),
        ):
            stamp = now + timedelta(seconds=offset)
            scope, instance = uuid4(), uuid4()
            values: dict[str, Any] = dict(
                environment="DEVELOPMENT",
                runtime_scope=scope,
                worker_instance=instance,
                generation=1,
            )
            c.execute(
                ops.worker_leases.insert().values(
                    **values,
                    foundation_scope="DISABLED_SYNTHETIC_FOUNDATION",
                    host_reference=uuid4(),
                    deployment_sha=BASELINE,
                    acquired_at=stamp,
                    expires_at=stamp + timedelta(seconds=60),
                    last_db_at=stamp,
                    released_at=stamp + timedelta(seconds=1) if released else None,
                )
            )
            c.execute(
                ops.worker_progress.insert().values(
                    **values,
                    state="READY",
                    trading_enabled=False,
                    progress_at=stamp,
                    last_completed_check_at=stamp,
                    **RecoverySummary(complete=True).model_dump(),
                )
            )
            c.execute(
                ops.worker_audit.insert().values(
                    **values,
                    audit_id=uuid4(),
                    deployment_sha=BASELINE,
                    state="READY",
                    event_type="LEASE_ACQUIRED",
                    recorded_at=stamp,
                )
            )
    # Every audited table must be represented by the accepted fixture union.
    from core.recovery_drill.inventory import capture

    frozen = capture(engine)
    assert all(t.row_count > 0 for t in frozen.summary.tables)
    return unknown
