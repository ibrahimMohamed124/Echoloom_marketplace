"""HTTP authorization and order-lifecycle tests use only fake chain adapters."""

from uuid import UUID

from pydantic import SecretStr
from test_payments_service import configured_setup, seed_paid_scene
from test_payments_wallet import add_account, login

from echoloom.companion_models import Account
from echoloom.db import RehearsalScene, now, sessions
from echoloom.local_accounts import password_hash
from echoloom.payments.codec import b58encode
from echoloom.payments.models import PaymentOrder
from echoloom.scene_access_models import SceneEntitlement


def login_scene_buyer(client, username):
    response = client.post(
        "/api/account/login",
        json={"username": username, "password": "payments-test-password"},
    )
    assert response.status_code == 200, response.text


def test_wallet_routes_require_login_and_quote_auth_precedes_body_validation(setup):
    client, _, _, _, _ = setup

    assert client.post("/api/payments/wallet/challenge", json={"purpose": "buyer_bind"}).status_code == 401
    assert client.post(
        "/api/payments/wallet/bind",
        json={"challenge_id": "00000000-0000-0000-0000-000000000000", "wallet": "x", "signature": "x"},
    ).status_code == 401
    assert client.post("/api/payments/quotes", json={"invalid": True}).status_code == 401

    add_account(setup[4], "http_quote_login")
    login(client, "http_quote_login")
    assert client.post("/api/payments/quotes", json={"invalid": True}).status_code == 422


def test_order_http_ownership_signature_replay_and_pending_finalized_status(setup):
    client, settings, engine = configured_setup(setup)
    _, username_a, scene_a, _, _ = seed_paid_scene(engine, buyer_username="http_order_a")
    _, username_b, scene_b, _, _ = seed_paid_scene(
        engine, buyer_username="http_order_b", creator_prefix="http_order_creator"
    )
    login_scene_buyer(client, username_a)
    quote_a = client.post("/api/payments/quotes", json={"scene_id": scene_a})
    login_scene_buyer(client, username_b)
    quote_b = client.post("/api/payments/quotes", json={"scene_id": scene_b})
    assert quote_a.status_code == quote_b.status_code == 201
    login_scene_buyer(client, username_a)

    chain = client.app.state.payments_chain_adapter
    chain.get_signature_status = lambda _signature: {"confirmationStatus": "confirmed", "err": None}
    signature = b58encode(bytes(range(64)))
    order_a = quote_a.json()["order_id"]
    submitted = client.post(
        f"/api/payments/orders/{order_a}/submit", json={"signature": signature}
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "pending"
    assert client.get(f"/api/payments/orders/{order_a}").json()["status"] == "pending"

    order_b = quote_b.json()["order_id"]
    login_scene_buyer(client, username_b)  # order_b belongs to buyer B
    duplicate = client.post(
        f"/api/payments/orders/{order_b}/submit", json={"signature": signature}
    )
    assert duplicate.status_code == 409

    login_scene_buyer(client, username_b)
    assert client.get(f"/api/payments/orders/{order_a}").status_code == 404
    assert client.post(
        f"/api/payments/orders/{order_a}/submit", json={"signature": signature}
    ).status_code == 404

    # A confirmed signature remains pending under the default finalized policy.
    assert settings.payments_finality == "finalized"
    login_scene_buyer(client, username_a)
    assert client.get(f"/api/payments/orders/{order_a}").json()["status"] == "pending"


def test_order_http_grants_only_after_fake_chain_finalizes(setup, valid_fixture):
    client, settings, engine = configured_setup(setup)
    fixture_settings, fixture_order, chain = valid_fixture
    settings.payments_mint = fixture_settings.payments_mint
    settings.payments_treasury_wallet = fixture_settings.payments_treasury_wallet
    chain.assert_cluster = lambda: settings.payments_expected_genesis_hash
    client.app.state.payments_chain_adapter = chain  # route the app to the fixture chain
    chain.status = {"confirmationStatus": "confirmed", "err": None}

    with sessions(engine)() as db:
        account = Account(
            username="http_finality_buyer",
            password_hash=password_hash("payments-test-password"),
        )
        scene = RehearsalScene(
            owner_id=None,
            document={"demo": False, "nodes": {}, "versions": {}},
        )
        db.add_all([account, scene])
        db.flush()
        scene.owner_id = account.id
        order = PaymentOrder(
            id=bytes([72]) * 16,
            account_id=account.id,
            buyer_wallet=fixture_order.buyer_wallet,
            scene_id=scene.id,
            product_id="scene_sentences_40_v1",
            status="pending",
            mint=fixture_order.mint,
            decimals=6,
            gross_amount=fixture_order.gross_amount,
            payout_lines=fixture_order.payout_lines,
            listing_snapshot=[],
            scene_revision=1,
            config_version=fixture_order.config_version,
            signer_key_version="test",
            expires_at=fixture_order.expires_at,
            order_reference_hash=fixture_order.order_reference_hash,
            signature=b58encode(bytes(range(64))),
            authorization_message=fixture_order.authorization_message,
            authorization_signature=fixture_order.authorization_signature,
            authorization_signer=fixture_order.authorization_signer,
            receipt_pda=fixture_order.receipt_pda,
            buyer_source_ata=fixture_order.buyer_source_ata,
            last_valid_block_height=fixture_order.last_valid_block_height,
            created_at=now(),
            updated_at=now(),
        )
        db.add(order)
        db.commit()
        order_id = str(UUID(bytes=order.id))
        username = account.username

    login_scene_buyer(client, username)
    pending = client.get(f"/api/payments/orders/{order_id}")
    assert pending.status_code == 200, pending.text
    assert pending.json()["status"] == "pending"
    assert pending.json()["entitlement_granted"] is False

    chain.status = {"confirmationStatus": "finalized", "err": None}
    paid = client.get(f"/api/payments/orders/{order_id}")
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "paid"
    assert paid.json()["entitlement_granted"] is True


def test_reconciliation_finalized_retry_does_not_double_grant(setup, valid_fixture):
    client, settings, engine = configured_setup(setup)
    fixture_settings, fixture_order, chain = valid_fixture
    settings.payments_mint = fixture_settings.payments_mint
    settings.payments_treasury_wallet = fixture_settings.payments_treasury_wallet
    settings.payments_reconciliation_token = SecretStr("reconcile-test-secret")
    chain.assert_cluster = lambda: settings.payments_expected_genesis_hash
    client.app.state.payments_chain_adapter = chain  # route the app to the fixture chain
    chain.status = {"confirmationStatus": "finalized", "err": None}

    with sessions(engine)() as db:
        account = Account(username="http_reconcile_finalized", password_hash="unused")
        scene = RehearsalScene(
            owner_id=None,
            document={"demo": False, "nodes": {}, "versions": {}},
        )
        db.add_all([account, scene])
        db.flush()
        scene.owner_id = account.id
        order = PaymentOrder(
            id=bytes([73]) * 16,
            account_id=account.id,
            buyer_wallet=fixture_order.buyer_wallet,
            scene_id=scene.id,
            product_id="scene_sentences_40_v1",
            status="pending",
            mint=fixture_order.mint,
            decimals=6,
            gross_amount=fixture_order.gross_amount,
            payout_lines=fixture_order.payout_lines,
            listing_snapshot=[],
            scene_revision=1,
            config_version=fixture_order.config_version,
            signer_key_version="test",
            expires_at=fixture_order.expires_at,
            order_reference_hash=fixture_order.order_reference_hash,
            signature=b58encode(bytes(reversed(range(64)))),
            authorization_message=fixture_order.authorization_message,
            authorization_signature=fixture_order.authorization_signature,
            authorization_signer=fixture_order.authorization_signer,
            receipt_pda=fixture_order.receipt_pda,
            buyer_source_ata=fixture_order.buyer_source_ata,
            last_valid_block_height=fixture_order.last_valid_block_height,
            created_at=now(),
            updated_at=now(),
        )
        db.add(order)
        db.commit()
        order_id = order.id
        scene_id = scene.id

    headers = {"Authorization": "Bearer reconcile-test-secret"}
    first = client.post("/api/payments/reconcile", headers=headers)
    second = client.post("/api/payments/reconcile", headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json() == {"checked": 1, "paid": 1, "pending": 0, "rejected": 0, "expired": 0}
    assert second.json() == {"checked": 0, "paid": 0, "pending": 0, "rejected": 0, "expired": 0}
    with sessions(engine)() as db:
        assert db.get(PaymentOrder, order_id).status == "paid"
        assert db.query(SceneEntitlement).filter_by(scene_id=scene_id).count() == 1


def test_reconciliation_http_requires_nonempty_secret_and_is_idempotent(setup):
    client, settings, engine = configured_setup(setup)
    settings.payments_reconciliation_token = SecretStr("")
    assert client.post("/api/payments/reconcile").status_code == 404

    settings.payments_reconciliation_token = SecretStr("reconcile-test-secret")
    assert client.post("/api/payments/reconcile").status_code == 403
    assert client.post(
        "/api/payments/reconcile", headers={"Authorization": "Bearer wrong"}
    ).status_code == 403

    _, username, scene_id, _, _ = seed_paid_scene(engine, buyer_username="reconcile_buyer")
    login_scene_buyer(client, username)
    quote = client.post("/api/payments/quotes", json={"scene_id": scene_id})
    assert quote.status_code == 201
    signature = b58encode(bytes(reversed(range(64))))
    chain = client.app.state.payments_chain_adapter
    chain.get_signature_status = lambda _signature: {"confirmationStatus": "confirmed", "err": None}
    submitted = client.post(
        f"/api/payments/orders/{quote.json()['order_id']}/submit",
        json={"signature": signature},
    )
    assert submitted.json()["status"] == "pending"

    headers = {"Authorization": "Bearer reconcile-test-secret"}
    first = client.post("/api/payments/reconcile", headers=headers)
    second = client.post("/api/payments/reconcile", headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json() == {"checked": 1, "paid": 0, "pending": 1, "rejected": 0, "expired": 0}
    assert second.json() == first.json()
    with sessions(engine)() as db:
        order = db.get(PaymentOrder, UUID(quote.json()["order_id"]).bytes)
        assert order.status == "pending"
        assert db.query(PaymentOrder).count() == 1


def test_disabled_payments_reject_checkout_and_report_unavailable(setup):
    client, settings, engine = configured_setup(setup)
    _, username, scene_id, _, _ = seed_paid_scene(engine, buyer_username="disabled_buyer")
    login_scene_buyer(client, username)

    quote = client.post("/api/payments/quotes", json={"scene_id": scene_id})
    assert quote.status_code == 201
    settings.payments_enabled = False
    order_id = quote.json()["order_id"]
    assert client.post(f"/api/payments/orders/{order_id}/prepare").status_code == 503
    assert client.post(
        f"/api/payments/orders/{order_id}/submit",
        json={"signature": b58encode(bytes(range(64)))},
    ).status_code == 503
    assert client.post("/api/payments/quotes", json={"scene_id": scene_id}).status_code == 503
    access = client.get(f"/api/rehearsal/scenes/{scene_id}/access")
    assert access.status_code == 200, access.text
    assert access.json()["wallet_checkout_available"] is False
