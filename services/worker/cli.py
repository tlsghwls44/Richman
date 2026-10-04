"""Local CLI only. JSON stdout, allowlisted operational logs on stderr."""

import argparse
import json
import os
import signal
from collections.abc import Sequence
from typing import Any

from dotenv import dotenv_values

from core.database import create_database_engine
from core.operations.config import WorkerSettings
from core.operations.contracts import WorkerState, WorkerStatus
from core.operations.recovery import RecoveryInspector
from core.operations.runtime import Worker
from core.operations.store import OperationsStore, SchemaMismatch


def _settings() -> WorkerSettings:
    # The Worker must also reject misplaced legacy/live broker secrets that
    # Settings would otherwise ignore. Values never enter error output.
    placement = {**dotenv_values(".env"), **os.environ}
    benign = {
        "KIS_PAPER_TRANSPORT_ENABLED",
        "KIS_EXECUTION_TRANSPORT_ENABLED",
        "KIS_LIVE_TRANSPORT_ENABLED",
    }
    if any(
        name.upper().startswith("KIS_") and name.upper() not in benign and value
        for name, value in placement.items()
    ):
        raise ValueError("Broker secret placement is unavailable for the Worker")
    settings = WorkerSettings()
    settings.identity()  # Invalid release receipts fail through the safe CONFIG_REJECTED path.
    return settings


def _json(value: Any) -> None:
    print(json.dumps(value, separators=(",", ":")))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="richman-worker")
    parser.add_argument("command", choices=("run", "status", "version"))
    command = parser.parse_args(argv).command
    try:
        settings = _settings()
    except Exception:
        _json(
            {
                "component": "richman-worker",
                "state": "FAILED",
                "error": "CONFIG_REJECTED",
                "trading_enabled": False,
                "live_trading_enabled": False,
            }
        )
        return 2
    if command == "version":
        _json(settings.identity().model_dump(mode="json"))
        return 0
    try:
        settings.require_runtime()
    except ValueError:
        _json(
            WorkerStatus(
                **settings.identity().model_dump(),
                state=WorkerState.FAILED,
                owner_status="UNAVAILABLE",
            ).model_dump(mode="json")
        )
        return 2
    engine = create_database_engine(settings)
    assert engine is not None
    try:
        store = OperationsStore(engine, settings)
        if command == "status":
            status = store.status()
            _json(status.model_dump(mode="json"))
            return 0 if status.state == WorkerState.READY else 3
        worker = Worker(settings, store, RecoveryInspector(engine))

        def stop(_signum: int, _frame: Any) -> None:
            worker.stop.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, stop)
        state = worker.run()
        _json({**settings.identity().model_dump(mode="json"), "state": state.value})
        return 2 if state == WorkerState.FAILED else 3 if state == WorkerState.DEGRADED else 0
    except SchemaMismatch:
        _json(
            WorkerStatus(
                **settings.identity().model_dump(),
                state=WorkerState.FAILED,
                owner_status="UNAVAILABLE",
            ).model_dump(mode="json")
        )
        return 2
    except Exception:
        _json(
            WorkerStatus(
                **settings.identity().model_dump(),
                state=WorkerState.DEGRADED,
                owner_status="UNAVAILABLE",
            ).model_dump(mode="json")
        )
        return 3
    finally:
        engine.dispose()
