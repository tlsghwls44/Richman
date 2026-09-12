"""One migration path; no credentials in alembic.ini or generated SQL."""

from alembic import context
from sqlalchemy import MetaData

from core.config import AppEnvironment, load_settings
from core.database import create_database_engine

target_metadata = MetaData()


def run_migrations() -> None:
    settings = load_settings()
    if settings.app_env == AppEnvironment.PRODUCTION:
        raise RuntimeError("Production migrations are unavailable in Phase 1")
    if context.is_offline_mode():
        context.configure(
            dialect_name="postgresql",
            target_metadata=target_metadata,
            literal_binds=True,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_database_engine(settings)
    if engine is None:
        raise RuntimeError("Set DATABASE_URL for an explicitly approved non-production database")
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
