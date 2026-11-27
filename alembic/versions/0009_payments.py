"""Create server-verified wallet, quote, order and scene grant tables."""

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wallet_challenges",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String(24), nullable=False),
        sa.Column("nonce", sa.String(96), nullable=False, unique=True),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("origin", sa.String(512), nullable=False),
        sa.Column("issued_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("consumed_at", sa.Integer(), nullable=True),
    )
    op.create_index("ix_wallet_challenges_account_id", "wallet_challenges", ["account_id"])
    op.create_index("ix_wallet_challenges_expires_at", "wallet_challenges", ["expires_at"])

    op.create_table(
        "account_wallets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("wallet", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("verified_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("account_id", "kind", name="uq_account_wallet_kind"),
    )
    op.create_index("ix_account_wallets_account_id", "account_wallets", ["account_id"])
    op.create_index("ix_account_wallets_wallet", "account_wallets", ["wallet"])

    op.create_table(
        "payment_orders",
        sa.Column("id", sa.LargeBinary(16), primary_key=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("buyer_wallet", sa.String(64), nullable=False),
        sa.Column("scene_id", sa.String(36), sa.ForeignKey("rehearsal_scenes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("mint", sa.String(64), nullable=False),
        sa.Column("decimals", sa.Integer(), nullable=False),
        sa.Column("gross_amount", sa.LargeBinary(8), nullable=False),
        sa.Column("payout_lines", sa.JSON(), nullable=False),
        sa.Column("listing_snapshot", sa.JSON(), nullable=False),
        sa.Column("scene_revision", sa.Integer(), nullable=False),
        sa.Column("config_version", sa.Integer(), nullable=False),
        sa.Column("signer_key_version", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("order_reference_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("signature", sa.String(96), nullable=True),
        sa.Column("slot", sa.LargeBinary(8), nullable=True),
        sa.Column("authorization_message", sa.LargeBinary(462), nullable=False),
        sa.Column("authorization_signature", sa.LargeBinary(64), nullable=False),
        sa.Column("authorization_signer", sa.String(64), nullable=False),
        sa.Column("receipt_pda", sa.String(64), nullable=False),
        sa.Column("buyer_source_ata", sa.String(64), nullable=False),
        sa.Column("last_valid_block_height", sa.Integer(), nullable=True),
        sa.Column("verification_reason", sa.String(240), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("order_reference_hash", name="uq_payment_order_reference"),
        sa.UniqueConstraint("signature", name="uq_payment_order_signature"),
    )
    op.create_index("ix_payment_orders_account_id", "payment_orders", ["account_id"])
    op.create_index("ix_payment_orders_scene_id", "payment_orders", ["scene_id"])
    op.create_index("ix_payment_orders_status", "payment_orders", ["status"])
    op.create_index("ix_payment_orders_expires_at", "payment_orders", ["expires_at"])
    op.create_index("ix_payment_orders_account_status", "payment_orders", ["account_id", "status"])
    op.create_index("ix_payment_orders_scene_status", "payment_orders", ["scene_id", "status"])
    op.create_index(
        "uq_payment_orders_active_quote",
        "payment_orders",
        ["account_id", "buyer_wallet", "scene_id"],
        unique=True,
        sqlite_where=sa.text("status = 'quoted'"),
        postgresql_where=sa.text("status = 'quoted'"),
    )

    op.create_table(
        "scene_entitlements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("order_id", sa.LargeBinary(16), sa.ForeignKey("payment_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("scene_id", sa.String(36), sa.ForeignKey("rehearsal_scenes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sentence_count", sa.Integer(), nullable=False, server_default="40"),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("order_id", name="uq_scene_entitlement_order"),
    )
    op.create_index("ix_scene_entitlements_scene_id", "scene_entitlements", ["scene_id"])
    op.create_index("ix_scene_entitlements_account_id", "scene_entitlements", ["account_id"])
    op.create_index("ix_scene_entitlements_scene", "scene_entitlements", ["scene_id"])


def downgrade() -> None:
    op.drop_index("ix_scene_entitlements_scene", table_name="scene_entitlements")
    op.drop_index("ix_scene_entitlements_account_id", table_name="scene_entitlements")
    op.drop_index("ix_scene_entitlements_scene_id", table_name="scene_entitlements")
    op.drop_table("scene_entitlements")
    op.drop_index("ix_payment_orders_scene_status", table_name="payment_orders")
    op.drop_index("ix_payment_orders_account_status", table_name="payment_orders")
    op.drop_index("uq_payment_orders_active_quote", table_name="payment_orders")
    op.drop_index("ix_payment_orders_expires_at", table_name="payment_orders")
    op.drop_index("ix_payment_orders_status", table_name="payment_orders")
    op.drop_index("ix_payment_orders_scene_id", table_name="payment_orders")
    op.drop_index("ix_payment_orders_account_id", table_name="payment_orders")
    op.drop_table("payment_orders")
    op.drop_index("ix_account_wallets_wallet", table_name="account_wallets")
    op.drop_index("ix_account_wallets_account_id", table_name="account_wallets")
    op.drop_table("account_wallets")
    op.drop_index("ix_wallet_challenges_expires_at", table_name="wallet_challenges")
    op.drop_index("ix_wallet_challenges_account_id", table_name="wallet_challenges")
    op.drop_table("wallet_challenges")
