"""One migration path; no credentials in alembic.ini or generated SQL."""

from alembic import context

from core.brokers.kis_paper import persistence as kis_paper_persistence  # noqa: F401
from core.config import AppEnvironment, load_settings
from core.database import create_database_engine
from core.market_data.persistence import MARKET_DATA_SCHEMA, market_data_metadata
from core.operations.schema import OPERATIONS_SCHEMA, operations_metadata

target_metadata = [market_data_metadata, operations_metadata]


def include_name(
    name: str | None,
    type_: str,
    parent_names: dict[str, str | None],
) -> bool:
    """Reflect only Richman-owned Market Data and private operations objects."""

    if type_ == "schema":
        return name in {MARKET_DATA_SCHEMA, OPERATIONS_SCHEMA}
    if type_ == "table":
        return parent_names.get("schema_name") in {MARKET_DATA_SCHEMA, OPERATIONS_SCHEMA}
    return True


CONFIGURE_OPTIONS = {
    "target_metadata": target_metadata,
    "include_schemas": True,
    "include_name": include_name,
    "version_table_schema": "public",
}


def run_migrations() -> None:
    settings = load_settings()
    if settings.app_env == AppEnvironment.PRODUCTION:
        raise RuntimeError("Production migrations are unavailable in Phase 1")
    if context.is_offline_mode():
        context.configure(
            dialect_name="postgresql",
            literal_binds=True,
            **CONFIGURE_OPTIONS,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_database_engine(settings)
    if engine is None:
        raise RuntimeError("Set DATABASE_URL for an explicitly approved non-production database")
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, **CONFIGURE_OPTIONS)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
