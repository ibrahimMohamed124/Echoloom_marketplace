"""Exactly-once scene grant helpers used only after finalized verification."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import now
from ..scene_access_models import SceneEntitlement

PAID_PACK_SENTENCES = 40


def paid_sentence_allowance(db: Session, scene_id: str) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(SceneEntitlement.sentence_count), 0)).where(
                SceneEntitlement.scene_id == scene_id
            )
        )
        or 0
    )


def grant_paid_order(db: Session, order) -> bool:
    """Stage one unique grant in the caller's transaction; return whether new."""
    current = db.scalar(
        select(SceneEntitlement.id).where(SceneEntitlement.order_id == order.id)
    )
    if current is not None:
        return False
    db.add(
        SceneEntitlement(
            order_id=order.id,
            scene_id=order.scene_id,
            account_id=order.account_id,
            sentence_count=PAID_PACK_SENTENCES,
            created_at=now(),
        )
    )
    db.flush()
    return True
