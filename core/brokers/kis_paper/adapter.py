"""Bounded single-order PAPER simulation over Phase 9 OMS authority."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import SecretStr, ValidationError
from sqlalchemy import select
from sqlalchemy.engine import Engine

from core.brokers.kis_paper.auth import KISTokenCache
from core.brokers.kis_paper.contracts import (
    KISExecutionContext,
    KISSubmissionDisposition,
    KISSubmissionResult,
)
from core.brokers.kis_paper.mapping import (
    KISProviderContractError,
    build_order_request,
    check_buy_preflight,
    check_sell_preflight,
    make_submission_attempt,
    normalize_submission_response,
)
from core.brokers.kis_paper.persistence import (
    KISPaperAttemptExistsError,
    load_broker_reference,
    load_submission_attempt,
    persist_broker_reference,
    persist_submission_attempt,
)
from core.brokers.kis_paper.reconciliation import (
    KISQueryCorrelation,
    correlate_order_query,
    query_date_is_within_provider_window,
    read_all_order_query_rows,
)
from core.brokers.kis_paper.transport import FakeKISPaperTransport
from core.market_data.artifact_store import TemporaryLocalArtifactStore
from core.market_data.canonical import canonical_json_bytes, decode_canonical_json_bytes
from core.market_data.persistence import oms_orders, trading_batches
from core.trading.contracts import (
    NormalizedExecutionObservation,
    NormalizedExternalOrderSnapshot,
    OMSEventType,
    OMSOrder,
    OMSState,
    OrderSide,
    TradingBatch,
)
from core.trading.oms import OMSProjection
from core.trading.service import (
    ReconciliationPublicationResult,
    TradingCoreIntegrityError,
    TradingCoreNotFoundError,
    append_execution_observation,
    build_trading_batch,
    load_oms_projection,
    reconcile_persisted_orders,
)


class KISPaperExecutionBlockedError(RuntimeError):
    """Exact OMS order is not currently eligible for bounded PAPER simulation."""


class KISPaperAttemptAlreadyConsumedError(RuntimeError):
    """The OMS order already has a persisted attempt; automatic resubmission is forbidden."""


@dataclass(frozen=True, slots=True)
class KISPaperReconciliationResult:
    correlation: KISQueryCorrelation | None
    reconciliation: ReconciliationPublicationResult
    projection: OMSProjection
    reason_code: str | None


class KISPaperExecutionService:
    """Fake-only orchestration; no method exists to retry or resubmit an OMS order."""

    def __init__(
        self,
        *,
        engine: Engine,
        store: TemporaryLocalArtifactStore,
        transport: FakeKISPaperTransport,
        token_cache: KISTokenCache | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not isinstance(engine, Engine):
            raise TypeError("engine must be a SQLAlchemy Engine")
        if not isinstance(store, TemporaryLocalArtifactStore):
            raise TypeError("store must be the exact Phase 9 artifact store")
        if type(transport) is not FakeKISPaperTransport:
            raise TypeError("Phase 10 broker transport is FakeKISPaperTransport only")
        self._engine = engine
        self._store = store
        self._transport = transport
        self._token_cache = token_cache or KISTokenCache()
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("KIS PAPER service clock must be timezone-aware")
        return value

    def _token(self) -> SecretStr:
        return self._token_cache.get_or_acquire(self._transport.acquire_token, now=self._now())

    def _load_and_revalidate_order(self, order_sha256: str) -> tuple[OMSOrder, OMSProjection]:
        """Extract replay inputs, then call Phase 9 authority replay before using the order."""

        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(trading_batches.c.canonical_batch)
                    .select_from(
                        oms_orders.join(
                            trading_batches,
                            oms_orders.c.batch_sha256 == trading_batches.c.batch_sha256,
                        )
                    )
                    .where(oms_orders.c.order_sha256 == order_sha256)
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise TradingCoreNotFoundError("exact persisted OMS order was not found")
        try:
            decoded = decode_canonical_json_bytes(bytes(row["canonical_batch"]))
            if not isinstance(decoded, dict):
                raise ValueError("canonical batch must be an object")
            persisted_batch = TradingBatch.model_validate(decoded, strict=False)
            if canonical_json_bytes(persisted_batch) != bytes(row["canonical_batch"]):
                raise ValueError("canonical batch does not round trip")
        except (TypeError, ValueError, ValidationError) as exc:
            raise TradingCoreIntegrityError("persisted Trading Batch is malformed") from exc
        persisted_order = next(
            (order for order in persisted_batch.oms_orders if order.order_sha256 == order_sha256),
            None,
        )
        if persisted_order is None:
            raise TradingCoreIntegrityError("batch does not bind the exact OMS order")

        # Phase 9 replays the exact persisted Portfolio and current rights before it returns an
        # authoritative batch. The stored OMS JSON above only supplies replay inputs.
        authority = build_trading_batch(
            engine=self._engine,
            store=self._store,
            portfolio_snapshot_sha256=persisted_batch.portfolio_snapshot_sha256,
            definition=persisted_batch.definition,
        )
        verified_order = next(
            (order for order in authority.batch.oms_orders if order.order_sha256 == order_sha256),
            None,
        )
        if authority.batch.batch_sha256 != persisted_batch.batch_sha256 or verified_order != (
            persisted_order
        ):
            raise TradingCoreIntegrityError("Phase 9 replay differs from exact persisted OMS order")
        return verified_order, load_oms_projection(
            engine=self._engine, order_sha256=verified_order.order_sha256
        )

    def submit_order(
        self,
        *,
        order_sha256: str,
        limit_price_krw: int,
        context: KISExecutionContext,
    ) -> KISSubmissionResult:
        """Consume one persisted attempt, append Phase 9 events, and call fake transport once."""

        existing = load_submission_attempt(engine=self._engine, oms_order_sha256=order_sha256)
        if existing is not None:
            raise KISPaperAttemptAlreadyConsumedError(
                "OMS order already has a Phase 10 attempt; reconcile instead of resubmitting"
            )

        order, projection = self._load_and_revalidate_order(order_sha256)
        if projection.state != OMSState.READY:
            raise KISPaperExecutionBlockedError("Phase 9 OMS order is not READY")
        if order.side not in {OrderSide.BUY, OrderSide.SELL}:
            raise KISPaperExecutionBlockedError("only long-only cash BUY and SELL are supported")
        request = build_order_request(
            order=order,
            limit_price_krw=limit_price_krw,
            context=context,
        )
        access_token = self._token()
        if order.side == OrderSide.BUY:
            check_buy_preflight(
                self._transport.buy_preflight(request, access_token), request=request
            )
        else:
            check_sell_preflight(self._transport.balance(request, access_token), request=request)

        attempt = make_submission_attempt(request=request, created_at=self._now())
        try:
            persist_submission_attempt(engine=self._engine, attempt=attempt)
        except KISPaperAttemptExistsError as exc:
            raise KISPaperAttemptAlreadyConsumedError(
                "OMS order already has a Phase 10 attempt; reconcile instead of resubmitting"
            ) from exc

        append_execution_observation(
            engine=self._engine,
            order_sha256=order.order_sha256,
            observation=NormalizedExecutionObservation(
                source_system="KIS_PAPER_FAKE",
                source_event_id=f"attempt-start:{attempt.attempt_sha256}",
                event_type=OMSEventType.SUBMISSION_STARTED,
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
            ),
        )

        try:
            raw_response = self._transport.submit_order(request, access_token)
            result = normalize_submission_response(
                raw_response,
                request=request,
                attempt=attempt,
                created_at=self._now(),
            )
        except (TimeoutError, ConnectionError, OSError):
            result = KISSubmissionResult(
                disposition=KISSubmissionDisposition.UNKNOWN,
                oms_order_sha256=order.order_sha256,
                attempt_sha256=attempt.attempt_sha256,
                reason_code="TRANSPORT_AMBIGUOUS",
            )

        if result.disposition == KISSubmissionDisposition.ACCEPTED:
            reference = result.broker_order_reference
            assert reference is not None
            persist_broker_reference(engine=self._engine, reference=reference)
            event_type = OMSEventType.ACKNOWLEDGED
            reason = None
            external_id = reference.broker_order_reference_sha256
        elif result.disposition == KISSubmissionDisposition.REJECTED:
            event_type = OMSEventType.REJECTED
            reason = result.reason_code
            external_id = None
        else:
            event_type = OMSEventType.SUBMISSION_UNKNOWN
            reason = result.reason_code
            external_id = None
        append_execution_observation(
            engine=self._engine,
            order_sha256=order.order_sha256,
            observation=NormalizedExecutionObservation(
                source_system="KIS_PAPER_FAKE",
                source_event_id=f"submission-result:{attempt.attempt_sha256}",
                external_order_id=external_id,
                event_type=event_type,
                cumulative_filled_quantity=0,
                cumulative_fill_notional_krw=0,
                reason_code=reason,
            ),
        )
        return result

    def reconcile_order(self, *, order_sha256: str) -> KISPaperReconciliationResult:
        """Query every fake REST page and integrate only exact evidence through Phase 9."""

        attempt = load_submission_attempt(engine=self._engine, oms_order_sha256=order_sha256)
        if attempt is None:
            raise KISPaperExecutionBlockedError("OMS order has no persisted KIS PAPER attempt")
        reference = load_broker_reference(
            engine=self._engine, attempt_sha256=attempt.attempt_sha256
        )
        projection = load_oms_projection(engine=self._engine, order_sha256=order_sha256)
        if projection.state in {OMSState.READY, OMSState.SUBMITTING}:
            # An attempt with no completed local event may have crossed the transport boundary
            # before a process failure. Consume the ambiguous state; never submit again.
            if projection.state == OMSState.READY:
                append_execution_observation(
                    engine=self._engine,
                    order_sha256=order_sha256,
                    observation=NormalizedExecutionObservation(
                        source_system="KIS_PAPER_RECOVERY",
                        source_event_id=f"attempt-recovery-start:{attempt.attempt_sha256}",
                        event_type=OMSEventType.SUBMISSION_STARTED,
                        cumulative_filled_quantity=0,
                        cumulative_fill_notional_krw=0,
                    ),
                )
            append_execution_observation(
                engine=self._engine,
                order_sha256=order_sha256,
                observation=NormalizedExecutionObservation(
                    source_system="KIS_PAPER_RECOVERY",
                    source_event_id=f"attempt-recovery-unknown:{attempt.attempt_sha256}",
                    event_type=OMSEventType.SUBMISSION_UNKNOWN,
                    cumulative_filled_quantity=0,
                    cumulative_fill_notional_krw=0,
                    reason_code="RESTART_AFTER_PERSISTED_ATTEMPT",
                ),
            )
            projection = load_oms_projection(engine=self._engine, order_sha256=order_sha256)

        if projection.state not in {
            OMSState.ACKNOWLEDGED,
            OMSState.PARTIALLY_FILLED,
            OMSState.FILLED,
            OMSState.UNKNOWN,
        }:
            raise KISPaperExecutionBlockedError(
                "REST reconciliation is limited to ACKNOWLEDGED, fill, or UNKNOWN orders"
            )

        context = KISExecutionContext(
            paper_account_scope_id=attempt.paper_account_scope_id,
            trading_date_kst=attempt.trading_date_kst,
        )
        query_now = self._now()
        correlation: KISQueryCorrelation | None
        if not query_date_is_within_provider_window(
            order_date=attempt.trading_date_kst,
            now=query_now,
        ):
            correlation = None
            reason_code: str | None = "QUERY_DATE_OUTSIDE_PROVIDER_WINDOW"
        else:
            try:
                rows, pages = read_all_order_query_rows(
                    transport=self._transport,
                    access_token=self._token(),
                    context=context,
                )
                correlation = correlate_order_query(
                    rows=rows,
                    attempt=attempt,
                    existing_reference=reference,
                    created_at=query_now,
                    page_count=pages,
                )
            except (KISProviderContractError, TimeoutError, ConnectionError, OSError):
                correlation = None
                reason_code = "QUERY_EVIDENCE_MALFORMED_OR_UNAVAILABLE"

        if correlation is None:
            if reason_code is None:
                reason_code = "QUERY_EVIDENCE_MALFORMED_OR_UNAVAILABLE"
            snapshots: tuple[NormalizedExternalOrderSnapshot, ...] = ()
        else:
            reason_code = correlation.reason_code
            if correlation.reference is not None and reference is None:
                persist_broker_reference(engine=self._engine, reference=correlation.reference)
            snapshots = (correlation.snapshot,) if correlation.snapshot is not None else ()

        if snapshots and projection.state in {OMSState.ACKNOWLEDGED, OMSState.PARTIALLY_FILLED}:
            snapshot = snapshots[0]
            if (
                snapshot.cumulative_filled_quantity > projection.cumulative_filled_quantity
                and snapshot.cumulative_fill_notional_krw >= projection.cumulative_fill_notional_krw
            ):
                try:
                    append_execution_observation(
                        engine=self._engine,
                        order_sha256=order_sha256,
                        observation=NormalizedExecutionObservation(
                            source_system="KIS_PAPER_REST_QUERY",
                            source_event_id=(
                                f"rest-fill:{snapshot.external_order_id}:"
                                f"{snapshot.cumulative_filled_quantity}:"
                                f"{snapshot.cumulative_fill_notional_krw}"
                            ),
                            external_order_id=snapshot.external_order_id,
                            event_type=OMSEventType.FILL_UPDATE,
                            cumulative_filled_quantity=snapshot.cumulative_filled_quantity,
                            cumulative_fill_notional_krw=snapshot.cumulative_fill_notional_krw,
                        ),
                    )
                except ValueError:
                    # A Phase 9 monotonicity conflict remains a finding; it is never corrected
                    # by the broker adapter.
                    pass

        reconciliation = reconcile_persisted_orders(
            engine=self._engine,
            external_snapshots=snapshots,
            order_sha256s=(order_sha256,),
        )
        projection = load_oms_projection(engine=self._engine, order_sha256=order_sha256)
        return KISPaperReconciliationResult(
            correlation=correlation,
            reconciliation=reconciliation,
            projection=projection,
            reason_code=reason_code,
        )


__all__ = [
    "KISPaperAttemptAlreadyConsumedError",
    "KISPaperExecutionBlockedError",
    "KISPaperExecutionService",
    "KISPaperReconciliationResult",
]
