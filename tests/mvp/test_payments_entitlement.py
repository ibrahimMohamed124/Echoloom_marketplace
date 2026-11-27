"""Paid sentence grants are durable, cumulative and idempotent."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from echoloom.companion_models import Account
from echoloom.db import Base, RehearsalScene, make_engine, now, sessions
from echoloom.payments.entitlement import grant_paid_order, paid_sentence_allowance
from echoloom.payments.models import PaymentOrder
from echoloom.scene_access import check_generation, check_read, remaining
from echoloom.scene_access_models import SceneEntitlement


def create_order(db, *, account_id, scene_id):
    order_id = uuid4().bytes
    order = PaymentOrder(
        id=order_id,
        account_id=account_id,
        buyer_wallet="buyer",
        scene_id=scene_id,
        product_id="scene_sentences_40_v1",
        status="paid",
        mint="mint",
        decimals=6,
        gross_amount=(100).to_bytes(8, "little"),
        payout_lines=[],
        listing_snapshot=[],
        scene_revision=1,
        config_version=1,
        signer_key_version="test",
        expires_at=1,
        order_reference_hash=uuid4().bytes * 2,
        authorization_message=bytes(462),
        authorization_signature=bytes(64),
        authorization_signer="signer",
        receipt_pda="receipt",
        buyer_source_ata="source",
        created_at=now(),
        updated_at=now(),
    )
    db.add(order)
    db.flush()
    return order


def test_verified_orders_add_one_idempotent_pack_and_keep_demo_exempt(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'entitlement.db'}")
    Base.metadata.create_all(engine)
    with sessions(engine)() as db:
        account = Account(username="buyer", password_hash="unused")
        scene = RehearsalScene(
            owner_id=None,
            document={
                "demo": False,
                "free_generated_sentences": 40,
                "nodes": {},
                "versions": {},
            },
        )
        db.add_all([account, scene])
        db.flush()
        scene.owner_id = account.id
        order = create_order(db, account_id=account.id, scene_id=scene.id)
        assert grant_paid_order(db, order) is True
        db.commit()
        assert grant_paid_order(db, order) is False
        assert paid_sentence_allowance(db, scene.id) == 40
        assert remaining(scene.document, paid_sentence_allowance(db, scene.id)) == 40

        second = create_order(db, account_id=account.id, scene_id=scene.id)
        grant_paid_order(db, second)
        db.commit()
        assert paid_sentence_allowance(db, scene.id) == 80
        check_generation(scene.document, 80)
        check_read(scene.document, 120, 80)

        with pytest.raises(HTTPException) as exc_info:
            check_generation(scene.document, 0)
        assert exc_info.value.status_code == 402
        demo = {"demo": True, "nodes": {}, "versions": {}}
        assert remaining(demo, 0) is None
        check_generation(demo, 0)
    engine.dispose()


def test_concurrent_grant_attempts_create_one_entitlement(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'concurrent-entitlement.db'}")
    Base.metadata.create_all(engine)
    with sessions(engine)() as db:
        account = Account(username="concurrent_buyer", password_hash="unused")
        scene = RehearsalScene(document={"demo": False, "nodes": {}, "versions": {}})
        db.add_all([account, scene])
        db.flush()
        order = create_order(db, account_id=account.id, scene_id=scene.id)
        db.commit()
        order_id = order.id

    barrier = Barrier(2)

    def grant():
        with sessions(engine)() as db:
            order = db.get(PaymentOrder, order_id)
            barrier.wait(timeout=5)
            try:
                grant_paid_order(db, order)
                db.commit()
                return "committed"
            except IntegrityError:
                db.rollback()
                return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: grant(), range(2)))
    with sessions(engine)() as db:
        count = db.scalar(
            select(func.count()).select_from(SceneEntitlement).where(
                SceneEntitlement.order_id == order_id
            )
        )
        assert count == 1
    assert sorted(results) in (["committed", "committed"], ["committed", "duplicate"])
    engine.dispose()
