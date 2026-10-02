"""Liveness, database readiness and exact application identity."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import date
from ipaddress import ip_address
from typing import Annotated, Literal, cast
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.config import Settings, load_settings
from core.database import create_database_engine, create_session_factory, database_is_ready
from core.logging import configure_logging
from core.read_models.backtests import (
    MAX_BACKTEST_STEPS,
    BacktestDetail,
    BacktestEquity,
    BacktestFillPage,
    BacktestHistory,
    BacktestReadLimitError,
    BacktestStepPage,
    get_backtest_detail,
    get_backtest_equity,
    get_backtest_fills,
    get_backtest_history,
    get_backtest_steps,
)
from core.read_models.dashboard import DashboardSummary, get_dashboard_summary
from core.read_models.portfolio_contracts import PortfolioReadLimitError
from core.read_models.research import (
    FactorDetail,
    FactorHistory,
    FactorObservationPage,
    RankingDetail,
    RankingEntryPage,
    RankingHistory,
    ResearchIntegrityError,
    ResearchNotFound,
    SectorAssignmentPage,
    SectorDetail,
    SectorExposurePage,
    SectorHistory,
    UniverseDetail,
    UniverseHistory,
    UniverseMembershipPage,
    get_factor_detail,
    get_factor_history,
    get_factor_observations,
    get_ranking_detail,
    get_ranking_entries,
    get_ranking_history,
    get_sector_regime_assignments,
    get_sector_regime_detail,
    get_sector_regime_exposures,
    get_sector_regime_history,
    get_universe_detail,
    get_universe_history,
    get_universe_memberships,
)
from core.read_models.system import DatabaseStatus, SystemStatus, build_system_status
from core.read_models.trading_contracts import TradingCoreReadLimitError
from services.api.portfolio import portfolio_router
from services.api.trading import trading_router


class LiveResponse(BaseModel):
    status: Literal["alive"] = "alive"


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["connected", "not_configured", "unavailable"]


class VersionResponse(BaseModel):
    application_name: str
    application_version: str
    git_sha: str
    environment: str
    trading_mode: str
    trading_enabled: Literal[False] = False
    live_trading_enabled: Literal[False] = False


def get_database(request: Request) -> Engine | None:
    return cast(Engine | None, request.app.state.database_engine)


def require_local_product_scope(request: Request) -> None:
    """Block product/private metadata endpoints for remote or non-local deployments."""

    if request.app.state.app_environment not in {"LOCAL", "DEVELOPMENT"}:
        raise HTTPException(status_code=404)
    client = request.client
    if client is None:
        raise HTTPException(status_code=404)
    try:
        is_local = ip_address(client.host).is_loopback
    except ValueError:
        is_local = False
    if not is_local:
        raise HTTPException(status_code=404)


def get_read_session(request: Request) -> Iterator[Session]:
    """Yield a transaction-scoped session that cannot write on PostgreSQL."""

    factory = request.app.state.session_factory
    if factory is None:
        raise HTTPException(status_code=503, detail="DATABASE_NOT_CONFIGURED")
    with factory() as session:
        with session.begin():
            if session.get_bind().dialect.name == "postgresql":
                session.execute(text("SET TRANSACTION READ ONLY"))
                session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            yield session


def _request_id(request: Request) -> str:
    value = getattr(request.state, "request_id", None)
    if isinstance(value, str):
        return value
    value = uuid4().hex
    request.state.request_id = value
    return value


def _safe_error(request: Request, code: str) -> dict[str, object]:
    return {"error": {"code": code, "request_id": _request_id(request)}}


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else load_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configure_logging(config)
        engine = create_database_engine(config)
        application.state.database_engine = engine
        application.state.session_factory = (
            create_session_factory(engine) if engine is not None else None
        )
        logging.getLogger("richman").info("application_start")
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()
            logging.getLogger("richman").info("application_stop")

    application = FastAPI(
        title="Richman API",
        version=config.application_version,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.state.database_engine = None
    application.state.session_factory = None
    application.state.app_environment = config.app_env.value
    portfolio_router(application, require_local_product_scope, get_read_session)
    trading_router(application, require_local_product_scope, get_read_session)

    @application.middleware("http")
    async def add_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request.state.request_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = _request_id(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(StarletteHTTPException)
    async def safe_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else "REQUEST_REJECTED"
        if exc.status_code == 422 and request.url.path.startswith(
            (
                "/api/v1/portfolio-snapshots",
                "/api/v1/trading-batches",
                "/api/v1/orders",
                "/api/v1/reconciliation-runs",
            )
        ):
            code = "INVALID_REQUEST"
        if exc.status_code == 503 and exc.detail == "DATABASE_NOT_CONFIGURED":
            code = "DATABASE_NOT_CONFIGURED"
        return JSONResponse(
            status_code=exc.status_code,
            content=_safe_error(request, code),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(RequestValidationError)
    async def safe_validation_error(request: Request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_safe_error(request, "INVALID_REQUEST"),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(SQLAlchemyError)
    async def safe_database_error(request: Request, _exc: SQLAlchemyError) -> JSONResponse:
        logging.getLogger("richman").warning("database_unavailable")
        return JSONResponse(
            status_code=503,
            content=_safe_error(request, "DATABASE_UNAVAILABLE"),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(Exception)
    async def safe_internal_error(request: Request, _exc: Exception) -> JSONResponse:
        logging.getLogger("richman").error("api_internal_error")
        return JSONResponse(
            status_code=500,
            content=_safe_error(request, "INTERNAL_ERROR"),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(ResearchNotFound)
    async def research_not_found(request: Request, _exc: ResearchNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=_safe_error(request, "NOT_FOUND"),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(ResearchIntegrityError)
    async def research_integrity_failure(
        request: Request, _exc: ResearchIntegrityError
    ) -> JSONResponse:
        logging.getLogger("richman").error("research_integrity_failure")
        return JSONResponse(
            status_code=500,
            content=_safe_error(request, "INTEGRITY_FAILURE"),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(BacktestReadLimitError)
    async def backtest_read_limit_failure(
        request: Request, _exc: BacktestReadLimitError
    ) -> JSONResponse:
        logging.getLogger("richman").error("backtest_read_limit_exceeded")
        return JSONResponse(
            status_code=500,
            content=_safe_error(request, "BACKTEST_READ_LIMIT_EXCEEDED"),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(PortfolioReadLimitError)
    async def portfolio_read_limit_failure(
        request: Request, _exc: PortfolioReadLimitError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=_safe_error(request, "PORTFOLIO_READ_LIMIT_EXCEEDED"),
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(TradingCoreReadLimitError)
    async def trading_read_limit_failure(
        request: Request, _exc: TradingCoreReadLimitError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=_safe_error(request, "TRADING_CORE_READ_LIMIT_EXCEEDED"),
            headers={"Cache-Control": "no-store"},
        )

    @application.get("/health/live", response_model=LiveResponse)
    def live() -> LiveResponse:
        return LiveResponse()

    @application.get("/health/ready", response_model=ReadyResponse)
    def ready(
        response: Response, engine: Annotated[Engine | None, Depends(get_database)]
    ) -> ReadyResponse:
        response.headers["Cache-Control"] = "no-store"
        if engine is None:
            response.status_code = 503
            return ReadyResponse(status="not_ready", database="not_configured")
        try:
            if database_is_ready(engine):
                return ReadyResponse(status="ready", database="connected")
        except SQLAlchemyError:
            logging.getLogger("richman").warning("database_unavailable")
        response.status_code = 503
        return ReadyResponse(status="not_ready", database="unavailable")

    @application.get("/version", response_model=VersionResponse)
    def version(response: Response) -> VersionResponse:
        response.headers["Cache-Control"] = "no-store"
        return VersionResponse(
            application_name=config.application_name,
            application_version=config.application_version,
            git_sha=config.git_sha,
            environment=config.app_env.value,
            trading_mode=config.trading_mode.value,
        )

    @application.get("/api/v1/system/status", response_model=SystemStatus)
    def system_status(
        request: Request,
        response: Response,
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        engine: Annotated[Engine | None, Depends(get_database)],
    ) -> SystemStatus:
        del _local_scope
        database_status: DatabaseStatus = "not_configured"
        if engine is not None:
            try:
                database_status = "connected" if database_is_ready(engine) else "unavailable"
            except SQLAlchemyError:
                logging.getLogger("richman").warning("database_unavailable")
                database_status = "unavailable"
        response.headers["Cache-Control"] = "no-store"
        if database_status != "connected":
            response.status_code = 503
        _request_id(request)
        return build_system_status(config, database_status)

    @application.get("/api/v1/dashboard/summary", response_model=DashboardSummary)
    def dashboard_summary(
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
    ) -> DashboardSummary:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        return get_dashboard_summary(session)

    @application.get("/api/v1/backtests", response_model=BacktestHistory)
    def backtest_history(
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        backtest_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
        backtest_version: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        result_grade: Literal["BOUNDED_SYNTHETIC_BACKTEST"] | None = None,
        published_from: date | None = None,
        published_to: date | None = None,
    ) -> BacktestHistory:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_backtest_history(
                session,
                limit=limit,
                cursor=cursor,
                backtest_id=backtest_id,
                backtest_version=backtest_version,
                result_grade=result_grade,
                published_from=published_from,
                published_to=published_to,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/backtests/{result_sha256}",
        response_model=BacktestDetail,
    )
    def backtest_detail(
        result_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
    ) -> BacktestDetail:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_backtest_detail(session, result_sha256)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/backtests/{result_sha256}/steps",
        response_model=BacktestStepPage,
    )
    def backtest_step_page(
        result_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        split: Literal["IN_SAMPLE", "OUT_OF_SAMPLE"] | None = None,
        signal_date_from: date | None = None,
        signal_date_to: date | None = None,
    ) -> BacktestStepPage:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_backtest_steps(
                session,
                result_sha256,
                limit=limit,
                cursor=cursor,
                split=split,
                signal_date_from=signal_date_from,
                signal_date_to=signal_date_to,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/backtests/{result_sha256}/steps/{step_index}/fills",
        response_model=BacktestFillPage,
    )
    def backtest_fill_page(
        result_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        step_index: Annotated[int, Path(ge=1, le=MAX_BACKTEST_STEPS)],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
    ) -> BacktestFillPage:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_backtest_fills(
                session,
                result_sha256,
                step_index,
                limit=limit,
                cursor=cursor,
                market=market,
                short_code=short_code,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/backtests/{result_sha256}/equity",
        response_model=BacktestEquity,
    )
    def backtest_equity(
        result_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
    ) -> BacktestEquity:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_backtest_equity(session, result_sha256)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get("/api/v1/research/universes", response_model=UniverseHistory)
    def research_universes(
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        universe_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
        universe_version: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        market: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        as_of_date: date | None = None,
    ) -> UniverseHistory:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_universe_history(
                session,
                limit=limit,
                universe_id=universe_id,
                universe_version=universe_version,
                market=market,
                as_of_date=as_of_date,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get("/api/v1/research/universes/{snapshot_sha256}", response_model=UniverseDetail)
    def research_universe_detail(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
    ) -> UniverseDetail:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_universe_detail(session, snapshot_sha256)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/universes/{snapshot_sha256}/memberships",
        response_model=UniverseMembershipPage,
    )
    def research_universe_memberships(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        status: Annotated[str | None, Query(min_length=1, max_length=16)] = None,
    ) -> UniverseMembershipPage:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_universe_memberships(
                session,
                snapshot_sha256,
                limit=limit,
                cursor=cursor,
                market=market,
                short_code=short_code,
                status=status,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get("/api/v1/research/ranking-snapshots", response_model=RankingHistory)
    def research_ranking_history(
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        ranking_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
        ranking_version: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        as_of_date: date | None = None,
    ) -> RankingHistory:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_ranking_history(
                session,
                limit=limit,
                ranking_id=ranking_id,
                ranking_version=ranking_version,
                as_of_date=as_of_date,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/ranking-snapshots/{snapshot_sha256}", response_model=RankingDetail
    )
    def research_ranking_detail(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
    ) -> RankingDetail:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_ranking_detail(session, snapshot_sha256)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/ranking-snapshots/{snapshot_sha256}/entries",
        response_model=RankingEntryPage,
    )
    def research_ranking_entries(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        rank_min: Annotated[str | None, Query(min_length=1, max_length=19)] = None,
        rank_max: Annotated[str | None, Query(min_length=1, max_length=19)] = None,
    ) -> RankingEntryPage:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_ranking_entries(
                session,
                snapshot_sha256,
                limit=limit,
                cursor=cursor,
                market=market,
                short_code=short_code,
                rank_min=rank_min,
                rank_max=rank_max,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get("/api/v1/research/factor-snapshots", response_model=FactorHistory)
    def research_factor_history(
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        factor_set_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
        factor_set_version: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        universe_sha256: Annotated[str | None, Query(max_length=64)] = None,
        as_of_date: date | None = None,
    ) -> FactorHistory:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_factor_history(
                session,
                limit=limit,
                factor_set_id=factor_set_id,
                factor_set_version=factor_set_version,
                universe_sha256=universe_sha256,
                as_of_date=as_of_date,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/factor-snapshots/{snapshot_sha256}", response_model=FactorDetail
    )
    def research_factor_detail(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
    ) -> FactorDetail:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_factor_detail(session, snapshot_sha256)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/factor-snapshots/{snapshot_sha256}/observations",
        response_model=FactorObservationPage,
    )
    def research_factor_observations(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        factor_id: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    ) -> FactorObservationPage:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_factor_observations(
                session,
                snapshot_sha256,
                limit=limit,
                cursor=cursor,
                market=market,
                short_code=short_code,
                factor_id=factor_id,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get("/api/v1/research/sector-regime-snapshots", response_model=SectorHistory)
    def research_sector_regime_history(
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        definition_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
        definition_version: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        ranking_snapshot_sha256: Annotated[str | None, Query(max_length=64)] = None,
        as_of_date: date | None = None,
    ) -> SectorHistory:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_sector_regime_history(
                session,
                limit=limit,
                definition_id=definition_id,
                definition_version=definition_version,
                ranking_snapshot_sha256=ranking_snapshot_sha256,
                as_of_date=as_of_date,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/sector-regime-snapshots/{snapshot_sha256}",
        response_model=SectorDetail,
    )
    def research_sector_regime_detail(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
    ) -> SectorDetail:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_sector_regime_detail(session, snapshot_sha256)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/sector-regime-snapshots/{snapshot_sha256}/assignments",
        response_model=SectorAssignmentPage,
    )
    def research_sector_regime_assignments(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
        source_sector_label: Annotated[str | None, Query(min_length=1, max_length=1000)] = None,
    ) -> SectorAssignmentPage:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_sector_regime_assignments(
                session,
                snapshot_sha256,
                limit=limit,
                cursor=cursor,
                market=market,
                short_code=short_code,
                source_sector_label=source_sector_label,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    @application.get(
        "/api/v1/research/sector-regime-snapshots/{snapshot_sha256}/exposures",
        response_model=SectorExposurePage,
    )
    def research_sector_regime_exposures(
        snapshot_sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        _local_scope: Annotated[None, Depends(require_local_product_scope)],
        session: Annotated[Session, Depends(get_read_session)],
        response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        source_sector_label: Annotated[str | None, Query(min_length=1, max_length=1000)] = None,
    ) -> SectorExposurePage:
        del _local_scope
        response.headers["Cache-Control"] = "no-store"
        try:
            return get_sector_regime_exposures(
                session,
                snapshot_sha256,
                limit=limit,
                cursor=cursor,
                source_sector_label=source_sector_label,
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_REQUEST") from None

    return application


app = create_app()
