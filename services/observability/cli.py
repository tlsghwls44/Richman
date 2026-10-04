"""One snapshot, independent metric and notification branches; safe JSON output."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Never, cast

from dotenv import dotenv_values

from core.notifications.adapters import LocalFileNotificationAdapter
from core.notifications.engine import AlertEngine
from core.notifications.journal import AlertJournal
from core.observability.contracts import (
    Availability,
    Environment,
    ObservationReason,
    ObservationSnapshot,
    ObserverEvent,
    ObserverEventType,
)
from core.observability.files import LocalFileError, atomic_publish
from core.observability.metrics import PROMETHEUS_MAX_BYTES, render
from core.observability.reader import ObservationReader, observer_engine, scope_binding
from core.operations.config import WorkerSettings
from core.operations.contracts import WorkerState
from core.release.contract import ReleaseError


class SafeParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        raise ValueError("CONFIG_REJECTED")


def _settings() -> WorkerSettings:
    placement = {**dotenv_values(".env"), **os.environ}
    benign = {
        "KIS_PAPER_TRANSPORT_ENABLED",
        "KIS_EXECUTION_TRANSPORT_ENABLED",
        "KIS_LIVE_TRANSPORT_ENABLED",
    }
    if any(
        k.upper().startswith("KIS_") and k.upper() not in benign and v for k, v in placement.items()
    ):
        raise ValueError("CONFIG_REJECTED")
    return WorkerSettings()


def _emit(event: ObserverEvent) -> None:
    print(event.model_dump_json(), file=sys.stderr)


def publish_once(
    snapshot: ObservationSnapshot,
    *,
    metrics_directory: Path,
    alert_engine: AlertEngine,
    now: datetime,
    emit: Callable[[ObserverEvent], None] = _emit,
) -> int:
    emit(ObserverEvent(event=ObserverEventType.METRICS_EXPORT_STARTED, at=now))
    metrics_ok = True
    try:
        atomic_publish(
            metrics_directory / "richman.prom", render(snapshot), limit=PROMETHEUS_MAX_BYTES
        )
        emit(ObserverEvent(event=ObserverEventType.METRICS_EXPORT_COMPLETED, at=now))
    except (LocalFileError, ValueError) as exc:
        metrics_ok = False
        emit(
            ObserverEvent(
                event=ObserverEventType.METRICS_EXPORT_FAILED,
                at=now,
                durability_uncertain=isinstance(exc, LocalFileError) and exc.durability_uncertain,
            )
        )
    alerts_ok = alert_engine.once(snapshot, now=now, metrics_success=metrics_ok)
    if not metrics_ok or not alerts_ok:
        return 3
    if snapshot.worker_availability != Availability.AVAILABLE or snapshot.state not in {
        WorkerState.READY,
        WorkerState.DISABLED,
    }:
        return 1
    return 0


def _result(
    code: int,
    reason: Literal[
        "OK",
        "OBSERVATION_DEGRADED",
        "CONFIG_REJECTED",
        "LOCAL_PERSISTENCE_FAILED",
        "RELEASE_IDENTITY_INVALID",
    ],
) -> int:
    print(
        json.dumps(
            {
                "schema_version": 1,
                "component": "richman-observe",
                "result": reason,
                "exit_code": code,
                "trading_enabled": False,
                "live_trading_enabled": False,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return code


def main(argv: Sequence[str] | None = None) -> int:
    parser = SafeParser(prog="richman-observe", add_help=False, allow_abbrev=False)
    parser.add_argument("command", choices=("once",))
    parser.add_argument("--metrics-directory", type=Path, required=True)
    parser.add_argument("--state-directory", type=Path, required=True)
    try:
        args = parser.parse_args(argv)
        settings = _settings()
        # Check non-secret scope binding before creating any local incident state.
        if settings.worker_runtime_scope is None or settings.worker_database_name is None:
            raise ValueError("CONFIG_REJECTED")
    except ReleaseError:
        # Invalid embedded identity cannot supply a trusted scope/configuration.
        return _result(2, "RELEASE_IDENTITY_INVALID")
    except Exception:
        return _result(2, "CONFIG_REJECTED")
    alerts = AlertEngine(
        AlertJournal(args.state_directory),
        LocalFileNotificationAdapter(args.state_directory),
        emit=_emit,
    )
    try:
        settings.identity()
        settings.require_runtime()
    except ReleaseError:
        # Actual receipt verification rejection, with an already validated scope.
        snapshot = ObservationSnapshot(
            environment=cast(Environment, settings.app_env.value),
            scope_fingerprint=scope_binding(settings),
            observed_at=datetime.now(UTC),
            reason=ObservationReason.RELEASE_IDENTITY_INVALID,
            release_identity_valid=False,
        )
        publish_once(
            snapshot,
            metrics_directory=args.metrics_directory,
            alert_engine=alerts,
            now=datetime.now(UTC),
        )
        return _result(2, "RELEASE_IDENTITY_INVALID")
    except Exception:
        return _result(2, "CONFIG_REJECTED")
    try:
        engine = observer_engine(settings)
        try:
            snapshot = ObservationReader(engine, settings).observe()
        finally:
            engine.dispose()
        code = publish_once(
            snapshot,
            metrics_directory=args.metrics_directory,
            alert_engine=alerts,
            now=datetime.now(UTC),
        )
    except Exception:
        # Unexpected errors never print raw configuration, SQL, paths or exceptions.
        return _result(3, "LOCAL_PERSISTENCE_FAILED")
    return _result(
        code,
        "OK" if code == 0 else "OBSERVATION_DEGRADED" if code == 1 else "LOCAL_PERSISTENCE_FAILED",
    )
