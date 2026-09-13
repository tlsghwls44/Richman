"""Enable RLS on Alembic's public version table without granting API access."""

from alembic import op

revision = "0002_alembic_version_rls"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Protect migration state in Supabase's exposed public schema."""

    op.execute("ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Restore the pre-hardening state if this revision is rolled back."""

    op.execute("ALTER TABLE public.alembic_version DISABLE ROW LEVEL SECURITY")
