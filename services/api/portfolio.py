"""Local-only, SELECT-only Portfolio endpoints."""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Path, Query
from sqlalchemy.orm import Session

from core.read_models.portfolio_contracts import (
    PortfolioDeltaPage,
    PortfolioDetail,
    PortfolioHistory,
    PortfolioHoldingPage,
    PortfolioSectorPage,
)
from core.read_models.portfolios import (
    get_portfolio_detail,
    get_portfolio_history,
    get_portfolio_holdings,
    get_portfolio_rebalance_deltas,
    get_portfolio_sector_weights,
)


def portfolio_router(
    application: FastAPI, local_scope: Callable[..., Any], read_session: Callable[..., Any]
) -> None:
    router = application

    @router.get(
        "/api/v1/portfolio-snapshots",
        response_model=PortfolioHistory,
        dependencies=[Depends(local_scope)],
    )
    def history(
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        portfolio_id: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
        portfolio_version: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        as_of_date: date | None = None,
        result_grade: Literal["BOUNDED_RESEARCH_PORTFOLIO"] | None = None,
        published_from: date | None = None,
        published_to: date | None = None,
    ) -> PortfolioHistory:
        try:
            return get_portfolio_history(
                session,
                limit=limit,
                cursor=cursor,
                portfolio_id=portfolio_id,
                portfolio_version=portfolio_version,
                as_of_date=as_of_date,
                result_grade=result_grade,
                published_from=published_from,
                published_to=published_to,
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None

    @router.get(
        "/api/v1/portfolio-snapshots/{sha}",
        response_model=PortfolioDetail,
        dependencies=[Depends(local_scope)],
    )
    def detail(
        sha: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        session: Annotated[Session, Depends(read_session)],
    ) -> PortfolioDetail:
        return get_portfolio_detail(session, sha)

    @router.get(
        "/api/v1/portfolio-snapshots/{sha}/holdings",
        response_model=PortfolioHoldingPage,
        dependencies=[Depends(local_scope)],
    )
    def holdings(
        sha: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Literal["KOSPI", "KOSDAQ"] | None = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    ) -> PortfolioHoldingPage:
        try:
            return get_portfolio_holdings(
                session, sha, limit=limit, cursor=cursor, market=market, short_code=short_code
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None

    @router.get(
        "/api/v1/portfolio-snapshots/{sha}/sector-weights",
        response_model=PortfolioSectorPage,
        dependencies=[Depends(local_scope)],
    )
    def sectors(
        sha: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        source_sector_label: Annotated[str | None, Query(min_length=1, max_length=1000)] = None,
    ) -> PortfolioSectorPage:
        try:
            return get_portfolio_sector_weights(
                session, sha, limit=limit, cursor=cursor, source_sector_label=source_sector_label
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None

    @router.get(
        "/api/v1/portfolio-snapshots/{sha}/rebalance-deltas",
        response_model=PortfolioDeltaPage,
        dependencies=[Depends(local_scope)],
    )
    def deltas(
        sha: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
        session: Annotated[Session, Depends(read_session)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=2048)] = None,
        market: Literal["KOSPI", "KOSDAQ"] | None = None,
        short_code: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    ) -> PortfolioDeltaPage:
        try:
            return get_portfolio_rebalance_deltas(
                session, sha, limit=limit, cursor=cursor, market=market, short_code=short_code
            )
        except ValueError:
            raise HTTPException(422, "INVALID_REQUEST") from None
