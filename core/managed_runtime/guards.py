"""Installed-process tripwires. Persist attempts before denying the operation."""

from __future__ import annotations

import importlib
import os
import time
from contextlib import ExitStack
from pathlib import Path
from typing import Any, NoReturn
from unittest.mock import patch

from core.managed_runtime.contracts import (
    Calls,
    Code,
    GuardRecord,
    ManagedError,
    Profile,
    canonical,
    digest,
    require,
    utc_now,
)
from core.observability.files import SecureDirectory

# Patch aliases as well as defining modules, before either application CLI imports.
TARGETS: tuple[tuple[str, str, str], ...] = (
    ("httpx", "Client.request", "http"),
    ("httpx", "Client.send", "http"),
    ("httpx", "AsyncClient.request", "http"),
    ("httpx", "AsyncClient.send", "http"),
    ("httpx", "HTTPTransport.handle_request", "http"),
    ("httpx", "AsyncHTTPTransport.handle_async_request", "http"),
    ("urllib.request", "urlopen", "http"),
    ("http.client", "HTTPConnection.connect", "http"),
    ("http.client", "HTTPSConnection.connect", "http"),
    ("core.brokers.kis_paper.adapter", "KISPaperExecutionService.submit_order", "broker"),
    (
        "core.brokers.kis_paper.adapter",
        "KISPaperExecutionService.reconcile_order",
        "reconciliation",
    ),
    ("core.brokers.kis_paper.adapter", "build_order_request", "order"),
    ("core.brokers.kis_paper.mapping", "build_order_request", "order"),
    ("core.brokers.kis_paper.adapter", "make_submission_attempt", "retry_order"),
    ("core.brokers.kis_paper.mapping", "make_submission_attempt", "retry_order"),
    ("core.brokers.kis_paper.real_read_transport", "RealKISPaperReadOnlyTransport.__init__", "kis"),
    *(
        ("core.brokers.kis_paper.transport", "FakeKISPaperTransport." + name, "kis")
        for name in (
            "acquire_token",
            "buy_preflight",
            "balance",
            "submit_order",
            "query_orders_page",
        )
    ),
    ("core.market_data.krx", "capture_krx_resource", "provider"),
    ("core.market_data.opendart", "discover_opendart_receipts", "provider"),
    ("core.market_data.opendart", "fetch_opendart_receipt_content", "provider"),
    ("core.trading.service", "build_batch", "order"),
    ("core.trading.risk", "build_batch", "order"),
    ("core.trading.service", "build_trading_batch", "order"),
    ("core.trading.service", "append_execution_observation", "resubmit"),
    ("core.trading.service", "reconcile_persisted_orders", "reconciliation"),
)
COVERAGE_SHA256 = digest(canonical(TARGETS))


class CallGuard:
    def __init__(self, profile: Profile, invocation_id: str) -> None:
        self.path = Path(profile.state) / "guards"
        self.name = invocation_id + ".json"
        self.record = GuardRecord(
            run_id=profile.run_id,
            candidate_sha=profile.candidate_sha,
            unit_name=profile.unit_name,
            invocation_id=invocation_id,
            pid=os.getpid(),
            profile_sha256=digest(canonical(profile)),
            coverage_sha256=COVERAGE_SHA256,
            started_at=utc_now(),
            started_monotonic_us=time.monotonic_ns() // 1000,
            stage="ARMING",
            calls=Calls(),
        )
        self.stack = ExitStack()

    def persist(self) -> None:
        with SecureDirectory(self.path, 0o700) as directory:
            directory.publish(self.name, canonical(self.record), 8192, 0o600)

    def forbidden(self, category: str) -> Any:
        def deny(*_args: Any, **_kwargs: Any) -> NoReturn:
            values = self.record.calls.model_dump()
            values[category] += 1
            self.record = self.record.model_copy(update={"calls": Calls.model_validate(values)})
            self.persist()  # A failed write also prevents the forbidden side effect.
            from core.managed_runtime.contracts import ManagedError

            raise ManagedError(Code.GUARD)

        return deny

    def __enter__(self) -> CallGuard:
        try:
            with SecureDirectory(self.path, 0o700) as directory:
                require(directory.read(self.name, 8192, 0o600) is None, Code.GUARD_MISSING)
            self.persist()
            for module_name, qualified, category in TARGETS:
                target: Any = importlib.import_module(module_name)
                parts = qualified.split(".")
                for part in parts[:-1]:
                    target = getattr(target, part)
                # Missing hooks are failures, never silently omitted coverage.
                self.stack.enter_context(patch.object(target, parts[-1], self.forbidden(category)))
            self.record = self.record.model_copy(update={"stage": "ARMED"})
            self.persist()
            return self
        except ManagedError:
            try:
                self.stack.close()
            except (Exception, SystemExit):
                # The application cannot run after setup failure, even if undo fails.
                pass
            raise
        except (Exception, SystemExit):
            try:
                self.stack.close()
            except (Exception, SystemExit):
                pass
            raise ManagedError(Code.GUARD_MISSING) from None

    def finish(self, exit_code: int) -> None:
        require(self.record.stage == "ARMED", Code.GUARD_MISSING)
        self.record = GuardRecord.model_validate(
            {
                **self.record.model_dump(),
                "stage": "FINISHED",
                "exit_code": exit_code,
                "finished_at": utc_now(),
                "finished_monotonic_us": time.monotonic_ns() // 1000,
            }
        )
        self.persist()
        require(self.record.calls.zero(), Code.GUARD)

    def __exit__(self, *_args: object) -> None:
        self.stack.close()
