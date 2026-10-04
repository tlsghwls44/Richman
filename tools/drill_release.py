"""Disposable local release drill only; no deployment or Broker connectivity claim."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from sqlalchemy import Engine, create_engine, func, insert, or_, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from core.operations.contracts import EventType, RecoverySummary, WorkerState  # noqa: E402
from core.operations.schema import worker_audit  # noqa: E402
from core.release.contract import (  # noqa: E402
    HEAD,
    PREVIOUS,
    ReleaseError,
    canonical,
    require,
    verify,
)
from core.release.database import inspect_database  # noqa: E402
from core.release.install import install, safe_environment  # noqa: E402
from tests.test_worker_postgres import _publish_synthetic_batch  # noqa: E402

# This guard runs exclusively against installed modules in the release venv,
# without PYTHONPATH/Git. Attempted financial writes, request construction or any
# fake/real Broker/HTTP call fail the drill, including caught errors.
INSTALLED_GUARD = """
import json, sys
calls = []
def forbidden(*args, **kwargs):
    calls.append(1)
    raise RuntimeError('FINANCIAL_CALL_FORBIDDEN')
import httpx
httpx.Client.request = forbidden
httpx.AsyncClient.request = forbidden
from core.brokers.kis_paper import adapter, mapping, transport, real_read_transport
adapter.KISPaperExecutionService.submit_order = forbidden
adapter.build_order_request = forbidden
adapter.make_submission_attempt = forbidden
mapping.build_order_request = forbidden
real_read_transport.RealKISPaperReadOnlyTransport.__init__ = forbidden
for name in ('acquire_token', 'buy_preflight', 'balance', 'submit_order', 'query_orders_page'):
    setattr(transport.FakeKISPaperTransport, name, forbidden)
from core.trading import service
from core.trading import risk
service.build_batch = forbidden
risk.build_batch = forbidden
service.build_trading_batch = forbidden
service.append_execution_observation = forbidden
service.reconcile_persisted_orders = forbidden
from core.database import create_database_engine
from core.operations.config import WorkerSettings
from core.operations.store import OperationsStore
from core.operations.recovery import RecoveryInspector
from core.operations.runtime import Worker
settings = WorkerSettings()
engine = create_database_engine(settings)
worker = Worker(settings, OperationsStore(engine, settings), RecoveryInspector(engine))
for _ in range(2):
    worker.step()
    assert worker.state.value == sys.argv[1]
if 'collision' in sys.argv[3:]:
    assert worker.owner is None
else:
    assert worker.recovery.complete
    assert worker.recovery.unknown_order_count == int(sys.argv[2])
assert not calls
assert worker.shutdown().value == 'DISABLED'
engine.dispose()
print(json.dumps({'broker_calls':len(calls),'retry_order_construction':len(calls)}))
"""


@contextmanager
def disposable_database(dsn: str) -> Any:
    url = make_url(dsn).set(drivername="postgresql+psycopg")
    require(url.host in {"localhost", "127.0.0.1", "::1"}, "DISPOSABLE_LOOPBACK_DATABASE_REQUIRED")
    name = "richman_release_drill_" + uuid4().hex
    admin = create_engine(url, isolation_level="AUTOCOMMIT", hide_parameters=True)
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
    isolated = url.set(database=name)
    engine = create_engine(
        isolated, hide_parameters=True, connect_args={"options": "-c statement_timeout=3000"}
    )
    try:
        yield engine, isolated.render_as_string(hide_password=False), name
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.dispose()


def authority_snapshot(engine: Engine) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    with (
        engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection,
        connection.begin(),
    ):
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        tables = connection.execute(
            text("""
            SELECT n.nspname, c.relname FROM pg_class c
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE c.relkind='r' AND n.nspname NOT IN ('pg_catalog','information_schema')
            AND n.nspname NOT LIKE :toast_prefix
            ORDER BY n.nspname,c.relname
        """),
            {"toast_prefix": "pg_toast%"},
        ).all()
        quote = engine.dialect.identifier_preparer.quote
        for schema, name in tables:
            if schema == "operations" and name in {
                "worker_leases",
                "worker_progress",
                "worker_audit",
            }:
                continue
            table = f"{quote(schema)}.{quote(name)}"
            result[schema + "." + name] = list(
                connection.exec_driver_sql(
                    f"SELECT to_jsonb(t)::text FROM {table} t ORDER BY to_jsonb(t)::text"
                ).scalars()
            )
    return result


def command(
    command: list[str], env: dict[str, str], cwd: Path, expected: int = 0
) -> dict[str, Any]:
    result = subprocess.run(
        command, env=env, cwd=cwd, capture_output=True, text=True, timeout=20, check=False
    )
    require(result.returncode == expected, "DRILL_COMMAND_FAILED")
    return json.loads(result.stdout)


OUTPUT_TAIL_BYTES = 64 * 1024
SAFE_FAILURE_CODES = frozenset(
    {
        "DRILL_BASELINE_FAILED",
        "DRILL_COMMAND_FAILED",
        "DRILL_RECOVERY_FAILED",
        "DRILL_READY_AUDIT_FAILED",
        "DRILL_WORKER_EXITED_EARLY",
        "DRILL_SIGTERM_FAILED",
        "DRILL_LEASE_RELEASE_FAILED",
        "DRILL_EXPLICIT_MIGRATION_FAILED",
        "DRILL_FUTURE_REVISION_GATE_FAILED",
        "DRILL_FINANCIAL_FIXTURE_EMPTY",
        "DRILL_VERSION_FAILED",
        "DRILL_FINANCIAL_AUTHORITY_CHANGED",
        "DRILL_UNKNOWN_AUTHORITY_CHANGED",
        "DRILL_UNKNOWN_RESET",
        "DISPOSABLE_LOOPBACK_DATABASE_REQUIRED",
    }
)


def _timestamp(value: Any) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Timezone required")
    return stamp


def accepts_status(
    status: dict[str, Any],
    state: str,
    unknown: int,
    baseline: dict[str, Any],
    milestone: ReadyMilestone | None = None,
) -> bool:
    """Accept the persisted checkpoint for this restart, never the transient hold."""
    if state == "READY" and unknown == 0 and status.get("state") == "RECOVERING":
        return accepts_ready_milestone(status, baseline, milestone)
    try:
        recovery_data = status["recovery"]
        # Defaults must not manufacture evidence for an empty/partial checkpoint.
        if not RecoverySummary.model_fields.keys() <= recovery_data.keys():
            return False
        recovery = RecoverySummary.model_validate(recovery_data, strict=True)
        completed = _timestamp(status["last_completed_check_at"])
        instance = UUID(status["worker_instance"])
        previous_instance = baseline.get("worker_instance")
        return (
            state in {"READY", "DEGRADED"}
            and status["state"] == state
            and recovery.unknown_order_count == unknown
            and (
                recovery.safe
                if state == "READY"
                else unknown > 0
                and not recovery.complete
                and recovery.replayed_order_count == recovery.order_count
                and recovery.order_count >= unknown
                and recovery.event_count > 0
                and recovery.authority_error_count == 0
                and not recovery.budget_exceeded
                and not recovery.authority_unavailable
                and not any(
                    (
                        recovery.submitting_order_count,
                        recovery.unfinished_attempt_count,
                        recovery.consumed_ready_attempt_count,
                        recovery.attempt_inconsistency_count,
                        recovery.reconciliation_mismatch_count,
                    )
                )
            )
            and status["owner_status"] == "CURRENT"
            and status["ownership_valid"] is True
            and status["heartbeat_fresh"] is True
            and type(status["generation"]) is int
            and status["generation"] == (baseline.get("generation") or 0) + 1
            and (previous_instance is None or instance != UUID(previous_instance))
            # acquire resets progress; RECOVERING renew clears completed evidence.
            # The completed renew sets both times together, and mark_non_ready
            # preserves them and the counts. An older checkpoint cannot pass.
            and _timestamp(baseline["db_timestamp"]) < completed
            and completed == _timestamp(status["progress_at"])
            and completed <= _timestamp(status["db_timestamp"])
            and status["receipt_verification_status"] == "VERIFIED"
            and status["trading_enabled"] is False
            and status["live_trading_enabled"] is False
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


@dataclass(frozen=True)
class ReadyMilestone:
    instance: UUID
    generation: int
    acquired_at: datetime | None
    changed_at: datetime | None
    completed_at: datetime | None
    unsafe_at: datetime | None
    checked_at: datetime

    def after(self, baseline: dict[str, Any]) -> bool:
        if self.acquired_at is None or self.changed_at is None or self.completed_at is None:
            return False
        return _timestamp(
            baseline["db_timestamp"]
        ) < self.acquired_at <= self.changed_at <= self.completed_at <= self.checked_at and (
            self.unsafe_at is None or self.unsafe_at < self.completed_at
        )


def read_ready_milestone(
    engine: Engine, env: dict[str, str], status: dict[str, Any], baseline: dict[str, Any]
) -> ReadyMilestone | None:
    """One bounded aggregate in a DB-authoritative, read-only snapshot."""
    try:
        instance = UUID(status["worker_instance"])
        generation = status["generation"]
        environment = env["APP_ENV"]
        scope = UUID(env["WORKER_RUNTIME_SCOPE"])
        after = _timestamp(baseline["db_timestamp"])
        if (
            environment not in {"LOCAL", "DEVELOPMENT"}
            or status["environment"] != environment
            or type(generation) is not int
            or generation != (baseline.get("generation") or 0) + 1
            or status["worker_instance"] == baseline.get("worker_instance")
        ):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    audit = worker_audit.c
    statement = select(
        func.min(audit.recorded_at).filter(audit.event_type == "LEASE_ACQUIRED").label("acquired"),
        func.max(audit.recorded_at)
        .filter((audit.event_type == "STATE_CHANGED") & (audit.state == "READY"))
        .label("changed"),
        func.max(audit.recorded_at)
        .filter((audit.event_type == "RECOVERY_COMPLETED") & (audit.state == "READY"))
        .label("completed"),
        func.max(audit.recorded_at)
        .filter(
            or_(
                audit.state.in_(["DEGRADED", "FAILED", "STOPPING", "DISABLED"]),
                audit.event_type.in_(["RECOVERY_BLOCKED", "HEARTBEAT_STALE", "LEASE_RENEW_FAILED"]),
            )
        )
        .label("unsafe"),
        func.statement_timestamp().label("checked"),
    ).where(
        audit.environment == environment,
        audit.runtime_scope == scope,
        audit.worker_instance == instance,
        audit.generation == generation,
        audit.recorded_at > after,
    )
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                row = connection.execute(statement).mappings().one()
        return ReadyMilestone(
            instance,
            generation,
            row["acquired"],
            row["changed"],
            row["completed"],
            row["unsafe"],
            row["checked"],
        )
    except SQLAlchemyError:
        raise ReleaseError("DRILL_READY_AUDIT_FAILED") from None


def accepts_ready_milestone(
    status: dict[str, Any], baseline: dict[str, Any], milestone: ReadyMilestone | None
) -> bool:
    if milestone is None:
        return False
    try:
        recovery = status["recovery"]
        # RECOVERING is an in-progress inspection, never a fresh READY claim.
        # A successful RECOVERING renewal resets all summary/checkpoint fields.
        return (
            status["state"] == "RECOVERING"
            and RecoverySummary.model_fields.keys() <= recovery.keys()
            and RecoverySummary.model_validate(recovery, strict=True) == RecoverySummary()
            and status["last_completed_check_at"] is None
            and status["owner_status"] == "CURRENT"
            and status["ownership_valid"] is True
            and status["heartbeat_fresh"] is True
            and type(status["generation"]) is int
            and status["generation"]
            == milestone.generation
            == (baseline.get("generation") or 0) + 1
            and UUID(status["worker_instance"]) == milestone.instance
            and status["worker_instance"] != baseline.get("worker_instance")
            and milestone.after(baseline)
            and milestone.completed_at < _timestamp(status["progress_at"])
            and _timestamp(status["progress_at"]) <= _timestamp(status["db_timestamp"])
            and milestone.checked_at <= _timestamp(status["db_timestamp"])
            and status["receipt_verification_status"] == "VERIFIED"
            and status["trading_enabled"] is False
            and status["live_trading_enabled"] is False
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def read_worker_status(worker: Path, env: dict[str, str], cwd: Path) -> dict[str, Any]:
    try:
        result = subprocess.run(
            [str(worker), "status"],
            env=env,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        status = json.loads(result.stdout) if result.returncode in {0, 3} else {}
        return status if isinstance(status, dict) else {}
    except (subprocess.TimeoutExpired, ValueError):
        return {}


def output_tail(stream: BinaryIO) -> bytes:
    """Read only after the child exits; memory use is independent of output size."""
    stream.seek(0, os.SEEK_END)
    stream.seek(max(0, stream.tell() - OUTPUT_TAIL_BYTES))
    return stream.read(OUTPUT_TAIL_BYTES)


def lifecycle_events(stream: BinaryIO) -> list[str]:
    events: list[str] = []
    for line in output_tail(stream).splitlines():
        try:
            record = json.loads(line)
            events.append(EventType(record["event_type"]).value)
        except (ValueError, KeyError, TypeError):
            continue
    return events[-16:]


def observer_evidence(
    state: str,
    status: dict[str, Any],
    exit_status: int | None,
    baseline: dict[str, Any] | None = None,
    milestone: ReadyMilestone | None = None,
) -> dict[str, Any]:
    """Allowlist both keys and values; never copy arbitrary child strings."""
    recovery = status.get("recovery")
    recovery = recovery if isinstance(recovery, dict) else {}
    evidence: dict[str, Any] = {
        "last_completed_check_present": isinstance(status.get("last_completed_check_at"), str)
        and bool(status["last_completed_check_at"]),
        "child_exit_status": exit_status if type(exit_status) is int else None,
    }
    for key, value, allowed in (
        ("expected_state", state, {s.value for s in WorkerState}),
        ("observed_state", status.get("state"), {s.value for s in WorkerState}),
        (
            "owner_status",
            status.get("owner_status"),
            {"NONE", "CURRENT", "RELEASED", "STALE", "UNAVAILABLE"},
        ),
    ):
        evidence[key] = value if isinstance(value, str) and value in allowed else "UNAVAILABLE"
    for key, value in (
        ("ownership_valid", status.get("ownership_valid")),
        ("heartbeat_fresh", status.get("heartbeat_fresh")),
        ("recovery_complete", recovery.get("complete")),
    ):
        evidence[key] = value if type(value) is bool else None
    count = recovery.get("unknown_order_count")
    evidence["unknown_order_count"] = (
        count if type(count) is int and 0 <= count <= 1_000_000 else None
    )
    if baseline is not None:
        try:
            evidence["generation_match"] = (
                type(status.get("generation")) is int
                and status["generation"] == (baseline.get("generation") or 0) + 1
            )
            instance = UUID(status["worker_instance"])
            evidence["instance_match"] = status["worker_instance"] != baseline.get(
                "worker_instance"
            ) and (milestone is None or instance == milestone.instance)
        except (KeyError, TypeError, ValueError):
            evidence["instance_match"] = False
        try:
            evidence["recovery_safe"] = RecoverySummary.model_validate(recovery, strict=True).safe
        except ValueError:
            evidence["recovery_safe"] = None
        evidence.update(
            ready_milestone_present=milestone is not None and milestone.completed_at is not None,
            ready_milestone_after_baseline=milestone is not None and milestone.after(baseline),
            ready_lease_acquired=milestone is not None and milestone.acquired_at is not None,
            ready_state_changed=milestone is not None and milestone.changed_at is not None,
            unsafe_after_ready=milestone is not None
            and milestone.unsafe_at is not None
            and (milestone.completed_at is None or milestone.unsafe_at >= milestone.completed_at),
        )
    return evidence


class DrillObservationError(ReleaseError):
    def __init__(self, code: str, evidence: dict[str, Any], events: list[str]) -> None:
        self.code = code if code in SAFE_FAILURE_CODES else "RELEASE_CHECK_FAILED"
        super().__init__(self.code)
        # Revalidate at the rendering boundary, including unexpected caller data.
        self.evidence = {
            key: value
            for key, value in evidence.items()
            if (
                key in {"expected_state", "observed_state"}
                and isinstance(value, str)
                and value in {s.value for s in WorkerState} | {"UNAVAILABLE"}
            )
            or (
                key == "owner_status"
                and isinstance(value, str)
                and value in {"NONE", "CURRENT", "RELEASED", "STALE", "UNAVAILABLE"}
            )
            or (
                key
                in {
                    "ownership_valid",
                    "heartbeat_fresh",
                    "recovery_complete",
                    "last_completed_check_present",
                    "recovery_safe",
                    "generation_match",
                    "instance_match",
                    "ready_milestone_present",
                    "ready_milestone_after_baseline",
                    "ready_lease_acquired",
                    "ready_state_changed",
                    "unsafe_after_ready",
                }
                and (type(value) is bool or value is None)
            )
            or (
                key in {"unknown_order_count", "child_exit_status"}
                and (value is None or type(value) is int and -1_000_000 <= value <= 1_000_000)
            )
        }
        self.events = [
            e for e in events if isinstance(e, str) and e in {v.value for v in EventType}
        ][-16:]

    def failure(self) -> dict[str, Any]:
        return {
            "classification": "DISPOSABLE_LOCAL_RELEASE_DRILL",
            "verification": "FAILED",
            "failure_code": self.code,
            "observer": self.evidence,
            "child_events": self.events,
        }

    def __str__(self) -> str:
        # pytest tracebacks and CLI failures show the same safe canonical JSON.
        return canonical(self.failure()).decode()


def observe_worker(
    worker: Path,
    env: dict[str, str],
    cwd: Path,
    state: str,
    unknown: int,
    *,
    engine: Engine | None = None,
) -> dict[str, Any]:
    baseline = read_worker_status(worker, env, cwd)
    require(
        baseline.get("owner_status") in {"NONE", "RELEASED"}
        and baseline.get("ownership_valid") is False
        and isinstance(baseline.get("db_timestamp"), str),
        "DRILL_BASELINE_FAILED",
    )
    # Disk-backed temporary files have no pipe capacity and no memory accumulation.
    # Context exit closes/removes them after all paths, including failed polling.
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            [str(worker), "run"],
            env=env,
            cwd=cwd,
            stdout=stdout,
            stderr=stderr,
            text=True,
        )
        status: dict[str, Any] = {}
        milestone: ReadyMilestone | None = None
        try:
            try:
                deadline = time.monotonic() + 15
                accepted = False
                while time.monotonic() < deadline:
                    require(process.poll() is None, "DRILL_WORKER_EXITED_EARLY")
                    status = read_worker_status(worker, env, cwd)
                    valid = accepts_status(status, state, unknown, baseline)
                    if not valid and state == "READY" and engine is not None:
                        milestone = read_ready_milestone(engine, env, status, baseline)
                        # Audit may advance while status is queried. Always check
                        # live status AFTER the audit snapshot for this same owner.
                        if milestone is not None and milestone.after(baseline):
                            status = read_worker_status(worker, env, cwd)
                            valid = accepts_status(status, state, unknown, baseline, milestone)
                    if valid:
                        accepted = True
                        break
                    time.sleep(0.1)
                # Timeout can never turn the final invalid sample into acceptance.
                require(accepted, "DRILL_RECOVERY_FAILED")
                require(process.poll() is None, "DRILL_WORKER_EXITED_EARLY")
                # Independent installed guard: second Worker cannot own the lease.
                python = worker.parent / "python"
                command(
                    [str(python), "-I", "-c", INSTALLED_GUARD, "DEGRADED", "0", "collision"],
                    env,
                    cwd,
                )
                try:
                    process.send_signal(signal.SIGTERM)
                    process.wait(timeout=15)
                except (subprocess.TimeoutExpired, OSError):
                    raise ReleaseError("DRILL_SIGTERM_FAILED") from None
                try:
                    final = json.loads(output_tail(stdout).splitlines()[-1])
                except (ValueError, IndexError):
                    raise ReleaseError("DRILL_SIGTERM_FAILED") from None
                require(
                    process.returncode == 0
                    and isinstance(final, dict)
                    and final.get("state") == "DISABLED",
                    "DRILL_SIGTERM_FAILED",
                )
                require("LEASE_RELEASED" in lifecycle_events(stderr), "DRILL_LEASE_RELEASE_FAILED")
                return status
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
        except ReleaseError as error:
            raise DrillObservationError(
                str(error),
                observer_evidence(state, status, process.returncode, baseline, milestone),
                lifecycle_events(stderr),
            ) from None


def publish_unknown_fixture(engine: Engine, batch: Any) -> str:
    from core.brokers.kis_paper.contracts import BrokerOrderReference, KISExecutionContext
    from core.brokers.kis_paper.mapping import build_order_request, make_submission_attempt
    from core.brokers.kis_paper.persistence import (
        _attempt_values,
        _reference_values,
        kis_paper_broker_order_references,
        kis_paper_submission_attempts,
    )
    from core.market_data.canonical import canonical_sha256
    from core.trading.contracts import NormalizedExecutionObservation, OMSEventType
    from core.trading.service import append_execution_observation

    order = batch.oms_orders[0]
    stamp = datetime.now(UTC)
    context = KISExecutionContext(
        paper_account_scope_id=str(uuid4()), trading_date_kst=stamp.date()
    )
    request = build_order_request(
        order=order, limit_price_krw=order.reference_close_krw, context=context
    )
    attempt = make_submission_attempt(request=request, created_at=stamp)
    values = {
        "attempt_sha256": attempt.attempt_sha256,
        "oms_order_sha256": order.order_sha256,
        "paper_account_scope_id": context.paper_account_scope_id,
        "trading_date_kst": context.trading_date_kst,
        "krx_fwdg_ord_orgno": "SYNTHETIC",
        "odno": "DEMO-EXT-12B1",
        "ord_tmd": "090000",
        "pdno": order.short_code,
        "side": order.side,
        "exchange": "KRX",
        "requested_quantity": order.requested_quantity,
        "limit_price_krw": order.reference_close_krw,
    }
    reference = BrokerOrderReference.model_validate(
        {**values, "created_at": stamp, "broker_order_reference_sha256": canonical_sha256(values)}
    )
    with engine.begin() as connection:
        connection.execute(insert(kis_paper_submission_attempts).values(**_attempt_values(attempt)))
        connection.execute(
            insert(kis_paper_broker_order_references).values(**_reference_values(reference))
        )
    for index, kind in enumerate(("SUBMISSION_STARTED", "SUBMISSION_UNKNOWN"), 1):
        append_execution_observation(
            engine=engine,
            order_sha256=order.order_sha256,
            observation=NormalizedExecutionObservation(
                source_system="SYNTHETIC",
                source_event_id=f"release-drill-{index}",
                external_order_id=reference.broker_order_reference_sha256,
                event_type=OMSEventType(kind),
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
            ),
        )
    return str(order.order_sha256)


def drill(
    bundle: Path, expected_source_sha: str, expected_bundle_digest: str, dsn: str
) -> dict[str, Any]:
    verified = verify(
        bundle,
        expected_source_sha=expected_source_sha,
        expected_bundle_digest=expected_bundle_digest,
        require_host=True,
    )
    with tempfile.TemporaryDirectory(prefix="richman-local-release-drill-") as temporary:
        root = Path(temporary).resolve()
        release = root / verified.manifest["build_id"]
        receipt = install(
            bundle,
            release,
            expected_source_sha=expected_source_sha,
            expected_bundle_digest=expected_bundle_digest,
        )
        outside = root / "outside-checkout"
        outside.mkdir()
        python, worker, alembic = (
            release / "venv/bin" / name for name in ("python", "richman-worker", "alembic")
        )
        env = safe_environment()
        env.update(
            PATH=str(python.parent),
            APP_ENV="DEVELOPMENT",
            TRADING_ENABLED="false",
            LIVE_TRADING_ENABLED="false",
            WORKER_RUNTIME_SCOPE=str(uuid4()),
            WORKER_HOST_REFERENCE=str(uuid4()),
            HEARTBEAT_INTERVAL="0.5",
            HEARTBEAT_STALE_THRESHOLD="15",
            LEASE_TTL="30",
        )
        with disposable_database(dsn) as (engine, database_url, database_name):
            env.update(DATABASE_URL=database_url, WORKER_DATABASE_NAME=database_name)
            # Explicit migrator subprocess against installed wheel and bundle material.
            for revision, expected in ((PREVIOUS, "UPGRADE_REQUIRED"), (HEAD, "COMPATIBLE")):
                result = subprocess.run(
                    [str(alembic), "-c", str(release / "alembic.ini"), "upgrade", revision],
                    env=env,
                    cwd=outside,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                require(
                    result.returncode == 0 and inspect_database(engine) == expected,
                    "DRILL_EXPLICIT_MIGRATION_FAILED",
                )
                if revision == PREVIOUS:
                    command([str(worker), "run"], env, outside, expected=2)
            command([str(python), "-I", "-m", "core.release.cli", "database-check"], env, outside)
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE public.alembic_version SET version_num=:revision"),
                    {"revision": "0014_future_unsupported"},
                )
            require(inspect_database(engine) == "INCOMPATIBLE", "DRILL_FUTURE_REVISION_GATE_FAILED")
            command([str(worker), "run"], env, outside, expected=2)
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE public.alembic_version SET version_num=:revision"),
                    {"revision": HEAD},
                )
            monkeypatch = pytest.MonkeyPatch()
            try:
                batch = _publish_synthetic_batch(engine, outside, monkeypatch)
            finally:
                monkeypatch.undo()
            before = authority_snapshot(engine)
            require(any(before.values()), "DRILL_FINANCIAL_FIXTURE_EMPTY")
            version = command([str(worker), "version"], env, outside)
            require(
                version["bundle_digest"] == receipt["bundle_digest"]
                and version["source_git_sha"] == expected_source_sha,
                "DRILL_VERSION_FAILED",
            )
            first = observe_worker(worker, env, outside, "READY", 0, engine=engine)
            command([str(python), "-I", "-c", INSTALLED_GUARD, "READY", "0"], env, outside)
            require(authority_snapshot(engine) == before, "DRILL_FINANCIAL_AUTHORITY_CHANGED")
            unknown_order = publish_unknown_fixture(engine, batch)
            unknown_before = authority_snapshot(engine)
            # Repeat installed restarts; each must recover UNKNOWN without a reset/resubmit.
            for _ in range(2):
                observe_worker(worker, env, outside, "DEGRADED", 1)
                command([str(python), "-I", "-c", INSTALLED_GUARD, "DEGRADED", "1"], env, outside)
                require(
                    authority_snapshot(engine) == unknown_before, "DRILL_UNKNOWN_AUTHORITY_CHANGED"
                )
            from core.trading.service import load_oms_projection

            require(
                load_oms_projection(engine=engine, order_sha256=unknown_order).state.value
                == "UNKNOWN",
                "DRILL_UNKNOWN_RESET",
            )
            return {
                "classification": "DISPOSABLE_LOCAL_RELEASE_DRILL",
                "verification": "PASS",
                "financial_authority_preserved": True,
                "unknown_auto_resubmit_attempts": 0,
                "broker_calls": 0,
                "retry_order_construction": 0,
                "installed_identity": "VERIFIED",
                "migration_head": HEAD,
                "first_generation": first["generation"],
                "sigterm": "PASS",
                "source_checkout_required": False,
                "git_required": False,
            }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--expected-source-sha", required=True)
    parser.add_argument("--expected-bundle-digest", required=True)
    args = parser.parse_args()
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        print('{"classification":"DISPOSABLE_LOCAL_RELEASE_DRILL","postgres":"SKIPPED"}')
        return 2
    try:
        print(
            canonical(
                drill(args.bundle, args.expected_source_sha, args.expected_bundle_digest, dsn)
            ).decode()
        )
        return 0
    except ReleaseError as error:
        if isinstance(error, DrillObservationError):
            failure = error.failure()
        else:
            code = str(error)
            failure = {
                "classification": "DISPOSABLE_LOCAL_RELEASE_DRILL",
                "verification": "FAILED",
                "failure_code": code if code in SAFE_FAILURE_CODES else "RELEASE_CHECK_FAILED",
            }
        print(canonical(failure).decode())
        return 2
    except Exception:
        print(
            canonical(
                {
                    "classification": "DISPOSABLE_LOCAL_RELEASE_DRILL",
                    "verification": "FAILED",
                    "failure_code": "UNEXPECTED_FAILURE",
                }
            ).decode()
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
