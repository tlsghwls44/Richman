"""Liveness, database readiness and exact application identity."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal, cast

from fastapi import Depends, FastAPI, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from core.config import Settings, load_settings
from core.database import create_database_engine, create_session_factory, database_is_ready
from core.logging import configure_logging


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
        title="Richman Foundation",
        version=config.application_version,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.state.database_engine = None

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

    return application


app = create_app()
