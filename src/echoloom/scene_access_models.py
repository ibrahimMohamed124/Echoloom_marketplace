"""Server-owned Marketplace Scene quotas and verified purchase grants."""
from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, now, uid


class SceneAccess(Base):
    __tablename__ = "marketplace_scene_access"

    scene_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rehearsal_scenes.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_accounts.id", ondelete="CASCADE"), index=True
    )
    opening_available: Mapped[int] = mapped_column(default=0, server_default="0")
    directions_available: Mapped[int] = mapped_column(default=0, server_default="0")
    opening_consumed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0"
    )
    trial_granted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0"
    )
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class SceneTrialClaim(Base):
    """Never grant a second account trial, even after its first Scene is deleted."""

    __tablename__ = "marketplace_trial_claims"
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    # Deliberately not a foreign key: deleting a completed Scene does not reset a trial.
    scene_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class SceneUsage(Base):
    """One logical generation, possibly spanning failed/retried worker attempts."""

    __tablename__ = "marketplace_scene_usage"
    operation_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scene_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rehearsal_scenes.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_accounts.id", ondelete="CASCADE")
    )
    category: Mapped[str] = mapped_column(String(16))  # opening | direction
    status: Mapped[str] = mapped_column(String(16))  # reserved | charged | refunded
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class SceneEntitlement(Base):
    """One durable, idempotent sentence grant for a finalized payment order."""

    __tablename__ = "scene_entitlements"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_scene_entitlement_order"),
        Index("ix_scene_entitlements_scene", "scene_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    order_id: Mapped[bytes] = mapped_column(
        ForeignKey("payment_orders.id", ondelete="RESTRICT")
    )
    scene_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rehearsal_scenes.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_accounts.id", ondelete="CASCADE"), index=True
    )
    sentence_count: Mapped[int] = mapped_column(Integer, default=40, server_default="40")
    created_at: Mapped[str] = mapped_column(String(40), default=now)
