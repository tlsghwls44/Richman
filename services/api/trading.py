"""Local-only, GET-only bounded Trading Core and OMS read endpoints."""

from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Path, Query
from sqlalchemy.orm import Session

from core.read_models.trading import (
    get_order_detail,
    get_order_events,
    get_reconciliation_detail,
    get_reconciliation_findings,
    get_reconciliation_history,
    get_trading_batch_detail,
    get_trading_batch_history,
    get_trading_batch_items,
)
from core.read_models.trading_contracts import (
    OrderDetail,
    OrderEventPage,
    ReconciliationDetail,
    ReconciliationFindingPage,
    ReconciliationHistory,
    TradingBatchDetail,
    TradingBatchHistory,
    TradingBatchItemPage,
)
from core.trading.contracts import (
    OMSEventType,
    OMSState,
    OrderSide,
    ReconciliationFindingType,
    RiskDisposition,
    TradingBatchStatus,
)

SHA_PATTERN = r"^[0-9a-f]{64}$"


def trading_router(
    application: FastAPI, local_scope: Callable[..., Any], read_session: Callable[..., Any]
) -> None:
    @application.get(
        "/api/v1/trading-batches",
        response_model=TradingBatchHistory,
        dependencies=[Depends(local_scope)],
    )
    def batch_history(
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        portfolio_snapshot_sha256: Annotated[str | None, Query(pattern=SHA_PATTERN)] = None,
        definition_sha256: Annotated[str | None, Query(pattern=SHA_PATTERN)] = None,
        status: TradingBatchStatus | None = None,
        as_of_date: date | None = None,
        result_grade: Literal["BOUNDED_TRADING_CORE_SIMULATION"] | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> TradingBatchHistory:
        try:
            return get_trading_batch_history(
                session,
                limit=limit,
                cursor=cursor,
                portfolio_snapshot_sha256=portfolio_snapshot_sha256,
                definition_sha256=definition_sha256,
                status=status,
                as_of_date=as_of_date,
                result_grade=result_grade,
                created_from=created_from,
                created_to=created_to,
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None

    @application.get(
        "/api/v1/trading-batches/{sha}",
        response_model=TradingBatchDetail,
        dependencies=[Depends(local_scope)],
    )
    def batch_detail(
        sha: Annotated[str, Path(pattern=SHA_PATTERN)],
        session: Annotated[Session, Depends(read_session)],
    ) -> TradingBatchDetail:
        return get_trading_batch_detail(session, sha)

    @application.get(
        "/api/v1/trading-batches/{sha}/items",
        response_model=TradingBatchItemPage,
        dependencies=[Depends(local_scope)],
    )
    def batch_items(
        sha: Annotated[str, Path(pattern=SHA_PATTERN)],
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Literal["KOSPI", "KOSDAQ"] | None = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        side: OrderSide | None = None,
        risk_disposition: RiskDisposition | None = None,
    ) -> TradingBatchItemPage:
        try:
            return get_trading_batch_items(
                session,
                sha,
                limit=limit,
                cursor=cursor,
                market=market,
                short_code=short_code,
                side=side,
                risk_disposition=risk_disposition,
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None

    @application.get(
        "/api/v1/orders/{sha}",
        response_model=OrderDetail,
        dependencies=[Depends(local_scope)],
    )
    def order_detail(
        sha: Annotated[str, Path(pattern=SHA_PATTERN)],
        session: Annotated[Session, Depends(read_session)],
    ) -> OrderDetail:
        return get_order_detail(session, sha)

    @application.get(
        "/api/v1/orders/{sha}/events",
        response_model=OrderEventPage,
        dependencies=[Depends(local_scope)],
    )
    def order_events(
        sha: Annotated[str, Path(pattern=SHA_PATTERN)],
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        event_type: OMSEventType | None = None,
        resulting_state: OMSState | None = None,
    ) -> OrderEventPage:
        try:
            return get_order_events(
                session,
                sha,
                limit=limit,
                cursor=cursor,
                event_type=event_type,
                resulting_state=resulting_state,
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None

    @application.get(
        "/api/v1/reconciliation-runs",
        response_model=ReconciliationHistory,
        dependencies=[Depends(local_scope)],
    )
    def reconciliation_history(
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        batch_sha256: Annotated[str | None, Query(pattern=SHA_PATTERN)] = None,
        order_sha256: Annotated[str | None, Query(pattern=SHA_PATTERN)] = None,
        finding_type: ReconciliationFindingType | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> ReconciliationHistory:
        try:
            return get_reconciliation_history(
                session,
                limit=limit,
                cursor=cursor,
                batch_sha256=batch_sha256,
                order_sha256=order_sha256,
                finding_type=finding_type,
                created_from=created_from,
                created_to=created_to,
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None

    @application.get(
        "/api/v1/reconciliation-runs/{sha}",
        response_model=ReconciliationDetail,
        dependencies=[Depends(local_scope)],
    )
    def reconciliation_detail(
        sha: Annotated[str, Path(pattern=SHA_PATTERN)],
        session: Annotated[Session, Depends(read_session)],
    ) -> ReconciliationDetail:
        return get_reconciliation_detail(session, sha)

    @application.get(
        "/api/v1/reconciliation-runs/{sha}/findings",
        response_model=ReconciliationFindingPage,
        dependencies=[Depends(local_scope)],
    )
    def reconciliation_findings(
        sha: Annotated[str, Path(pattern=SHA_PATTERN)],
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        finding_type: ReconciliationFindingType | None = None,
        order_sha256: Annotated[str | None, Query(pattern=SHA_PATTERN)] = None,
    ) -> ReconciliationFindingPage:
        try:
            return get_reconciliation_findings(
                session,
                sha,
                limit=limit,
                cursor=cursor,
                finding_type=finding_type,
                order_sha256=order_sha256,
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None
