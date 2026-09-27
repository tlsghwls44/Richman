"""Persist immutable fake-only Phase 10 KIS PAPER attempts and order references."""

import sqlalchemy as sa
from alembic import op

revision = "0012_phase10_kis_paper_adapter"
down_revision = "0011_phase9_trading_core"
branch_labels = None
depends_on = None

SCHEMA = "market_data"


def upgrade() -> None:
    op.create_table(
        "kis_paper_submission_attempts",
        sa.Column("attempt_sha256", sa.Text(), nullable=False),
        sa.Column("oms_order_sha256", sa.Text(), nullable=False),
        sa.Column("paper_account_scope_id", sa.Text(), nullable=False),
        sa.Column("trading_date_kst", sa.Date(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("pdno", sa.Text(), nullable=False),
        sa.Column("requested_quantity", sa.Text(), nullable=False),
        sa.Column("limit_price_krw", sa.Text(), nullable=False),
        sa.Column("execution_notional_krw", sa.Text(), nullable=False),
        sa.Column("tr_id", sa.Text(), nullable=False),
        sa.Column("ord_dvsn", sa.Text(), nullable=False),
        sa.Column("exchange", sa.Text(), nullable=False),
        sa.Column("canonical_attempt", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("attempt_sha256", name="pk_kis_paper_submission_attempts"),
        sa.UniqueConstraint("oms_order_sha256", name="uq_kis_paper_attempts_oms_order"),
        sa.UniqueConstraint(
            "attempt_sha256",
            "oms_order_sha256",
            name="uq_kis_paper_attempts_exact_order",
        ),
        sa.ForeignKeyConstraint(
            ["oms_order_sha256"],
            ["market_data.oms_orders.order_sha256"],
            name="fk_kis_paper_attempts_exact_oms_order",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "attempt_sha256 ~ '^[0-9a-f]{64}$' AND oms_order_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_kis_paper_attempts_hashes",
        ),
        sa.CheckConstraint(
            "paper_account_scope_id ~ "
            "'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' "
            "AND btrim(pdno) <> '' "
            "AND side IN ('BUY', 'SELL') AND exchange = 'KRX' AND ord_dvsn = '00' "
            "AND ((side = 'BUY' AND tr_id = 'VTTC0012U') OR "
            "(side = 'SELL' AND tr_id = 'VTTC0011U'))",
            name="ck_kis_paper_attempts_scope_order_type",
        ),
        sa.CheckConstraint(
            "requested_quantity ~ '^[1-9][0-9]*$' "
            "AND limit_price_krw ~ '^[1-9][0-9]*$' "
            "AND execution_notional_krw ~ '^[1-9][0-9]*$' "
            "AND execution_notional_krw::numeric = requested_quantity::numeric "
            "* limit_price_krw::numeric",
            name="ck_kis_paper_attempts_exact_notional",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_attempt) > 0", name="ck_kis_paper_attempts_canonical"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "kis_paper_broker_order_references",
        sa.Column("broker_order_reference_sha256", sa.Text(), nullable=False),
        sa.Column("attempt_sha256", sa.Text(), nullable=False),
        sa.Column("oms_order_sha256", sa.Text(), nullable=False),
        sa.Column("paper_account_scope_id", sa.Text(), nullable=False),
        sa.Column("trading_date_kst", sa.Date(), nullable=False),
        sa.Column("krx_fwdg_ord_orgno", sa.Text(), nullable=False),
        sa.Column("odno", sa.Text(), nullable=False),
        sa.Column("ord_tmd", sa.Text(), nullable=False),
        sa.Column("pdno", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("exchange", sa.Text(), nullable=False),
        sa.Column("requested_quantity", sa.Text(), nullable=False),
        sa.Column("limit_price_krw", sa.Text(), nullable=False),
        sa.Column("canonical_reference", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "broker_order_reference_sha256", name="pk_kis_paper_broker_order_references"
        ),
        sa.UniqueConstraint("attempt_sha256", name="uq_kis_paper_broker_refs_attempt"),
        sa.UniqueConstraint(
            "paper_account_scope_id",
            "trading_date_kst",
            "krx_fwdg_ord_orgno",
            "odno",
            "ord_tmd",
            name="uq_kis_paper_broker_refs_scoped_provider_identity",
        ),
        sa.ForeignKeyConstraint(
            ["attempt_sha256", "oms_order_sha256"],
            [
                "market_data.kis_paper_submission_attempts.attempt_sha256",
                "market_data.kis_paper_submission_attempts.oms_order_sha256",
            ],
            name="fk_kis_paper_broker_refs_exact_attempt_order",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["oms_order_sha256"],
            ["market_data.oms_orders.order_sha256"],
            name="fk_kis_paper_broker_refs_exact_oms_order",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "broker_order_reference_sha256 ~ '^[0-9a-f]{64}$' "
            "AND attempt_sha256 ~ '^[0-9a-f]{64}$' AND oms_order_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_kis_paper_broker_refs_hashes",
        ),
        sa.CheckConstraint(
            "paper_account_scope_id ~ "
            "'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' "
            "AND btrim(krx_fwdg_ord_orgno) <> '' "
            "AND btrim(odno) <> '' AND ord_tmd ~ '^[0-9]{6}$' AND btrim(pdno) <> '' "
            "AND side IN ('BUY', 'SELL') AND exchange = 'KRX'",
            name="ck_kis_paper_broker_refs_provider_identity",
        ),
        sa.CheckConstraint(
            "requested_quantity ~ '^[1-9][0-9]*$' AND limit_price_krw ~ '^[1-9][0-9]*$'",
            name="ck_kis_paper_broker_refs_order_values",
        ),
        sa.CheckConstraint(
            "octet_length(canonical_reference) > 0", name="ck_kis_paper_broker_refs_canonical"
        ),
        schema=SCHEMA,
    )
    op.execute(
        """
        CREATE FUNCTION market_data.reject_kis_paper_record_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Phase 10 KIS PAPER records are immutable and append-only';
        END;
        $$
        """
    )
    for table_name in (
        "kis_paper_broker_order_references",
        "kis_paper_submission_attempts",
    ):
        op.execute(
            f"CREATE TRIGGER trg_{table_name}_immutable BEFORE UPDATE OR DELETE "
            f"ON market_data.{table_name} FOR EACH ROW "
            "EXECUTE FUNCTION market_data.reject_kis_paper_record_mutation()"
        )
        op.execute(f"REVOKE ALL PRIVILEGES ON market_data.{table_name} FROM PUBLIC")
        op.execute(f"ALTER TABLE market_data.{table_name} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM market_data.kis_paper_broker_order_references)
               OR EXISTS (SELECT 1 FROM market_data.kis_paper_submission_attempts) THEN
                RAISE EXCEPTION 'cannot downgrade while Phase 10 KIS PAPER records exist';
            END IF;
        END;
        $$
        """
    )
    for table_name in (
        "kis_paper_broker_order_references",
        "kis_paper_submission_attempts",
    ):
        op.execute(f"DROP TRIGGER trg_{table_name}_immutable ON market_data.{table_name}")
        op.drop_table(table_name, schema=SCHEMA)
    op.execute("DROP FUNCTION market_data.reject_kis_paper_record_mutation()")
