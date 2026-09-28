"""Liveness, database readiness and exact application identity."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from ipaddress import ip_address
from typing import Annotated, Literal, cast
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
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
from core.read_models.dashboard import DashboardSummary, get_dashboard_summary
from core.read_models.system import DatabaseStatus, SystemStatus, build_system_status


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

    return application


app = create_app()
