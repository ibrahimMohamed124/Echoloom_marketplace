"""Durable wallet proof, immutable quotes, and payment-to-scene grants."""

from sqlalchemy import (
    JSON,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, now, uid


class WalletChallenge(Base):
    __tablename__ = "wallet_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(24))
    nonce: Mapped[str] = mapped_column(String(96), unique=True)
    domain: Mapped[str] = mapped_column(String(255))
    origin: Mapped[str] = mapped_column(String(512))
    issued_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer, index=True)
    consumed_at: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AccountWallet(Base):
    __tablename__ = "account_wallets"
    __table_args__ = (
        UniqueConstraint("account_id", "kind", name="uq_account_wallet_kind"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="CASCADE"), index=True
    )
    wallet: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    verified_at: Mapped[str] = mapped_column(String(40))


class PaymentOrder(Base):
    __tablename__ = "payment_orders"
    __table_args__ = (
        UniqueConstraint("order_reference_hash", name="uq_payment_order_reference"),
        UniqueConstraint("signature", name="uq_payment_order_signature"),
        Index("ix_payment_orders_account_status", "account_id", "status"),
        Index("ix_payment_orders_scene_status", "scene_id", "status"),
        Index(
            "uq_payment_orders_active_quote",
            "account_id",
            "buyer_wallet",
            "scene_id",
            unique=True,
            sqlite_where=text("status = 'quoted'"),
            postgresql_where=text("status = 'quoted'"),
        ),
    )

    # UUIDv4 is persisted as its 16 raw bytes; API paths use the canonical UUID.
    id: Mapped[bytes] = mapped_column(LargeBinary(16), primary_key=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT"), index=True
    )
    buyer_wallet: Mapped[str] = mapped_column(String(64))
    scene_id: Mapped[str] = mapped_column(
        ForeignKey("rehearsal_scenes.id", ondelete="RESTRICT"), index=True
    )
    product_id: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), index=True)
    mint: Mapped[str] = mapped_column(String(64))
    decimals: Mapped[int] = mapped_column(Integer)
    gross_amount: Mapped[int] = mapped_column(LargeBinary(8))
    payout_lines: Mapped[list] = mapped_column(JSON)
    listing_snapshot: Mapped[list] = mapped_column(JSON)
    scene_revision: Mapped[int] = mapped_column(Integer)
    config_version: Mapped[int] = mapped_column(Integer)
    signer_key_version: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(Integer, index=True)
    order_reference_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    signature: Mapped[str | None] = mapped_column(String(96), nullable=True)
    slot: Mapped[int | None] = mapped_column(LargeBinary(8), nullable=True)
    authorization_message: Mapped[bytes] = mapped_column(LargeBinary(462))
    authorization_signature: Mapped[bytes] = mapped_column(LargeBinary(64))
    authorization_signer: Mapped[str] = mapped_column(String(64))
    receipt_pda: Mapped[str] = mapped_column(String(64))
    buyer_source_ata: Mapped[str] = mapped_column(String(64))
    last_valid_block_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verification_reason: Mapped[str | None] = mapped_column(String(240), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
