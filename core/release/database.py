"""Read-only exact revision classifier; migrations are an explicit separate action."""

from typing import Literal

from sqlalchemy import Engine

from core.release.contract import HEAD, PREVIOUS


def classify_revision(
    revision: str | None,
) -> Literal["COMPATIBLE", "UPGRADE_REQUIRED", "INCOMPATIBLE"]:
    if revision == HEAD:
        return "COMPATIBLE"
    if revision == PREVIOUS:
        return "UPGRADE_REQUIRED"
    return "INCOMPATIBLE"


def inspect_database(engine: Engine) -> Literal["COMPATIBLE", "UPGRADE_REQUIRED", "INCOMPATIBLE"]:
    with engine.connect() as connection, connection.begin():
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        rows = (
            connection.exec_driver_sql("SELECT version_num FROM public.alembic_version")
            .scalars()
            .all()
        )
    return classify_revision(rows[0] if len(rows) == 1 else None)
