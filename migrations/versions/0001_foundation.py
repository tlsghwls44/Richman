"""Establish the Alembic revision baseline without creating trading tables."""

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Alembic owns its version table; no application schema is needed yet."""


def downgrade() -> None:
    """No application objects exist in this baseline revision."""
