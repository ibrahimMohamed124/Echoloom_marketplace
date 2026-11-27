"""Quote inputs are server-owned, snapshots immutable and plans typed."""

import base64
import struct
from datetime import UTC, datetime
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr
from sqlalchemy import select

from echoloom.companion_models import Account
from echoloom.config import Settings
from echoloom.db import (
    Base,
    Character,
    ProfileRevision,
    RehearsalScene,
    make_engine,
    sessions,
)
from echoloom.local_accounts import password_hash
from echoloom.marketplace_models import (
    CharacterListing,
    ListingRevision,
    MarketplaceCreator,
)
from echoloom.payments.codec import b58encode
from echoloom.payments.models import AccountWallet, PaymentOrder
from echoloom.payments.quote import TOKEN_PROGRAM_ID
from echoloom.payments.service import create_quote, prepare_order
from echoloom.payments.signer import MarketplaceConfigSnapshot


def pubkey(value):
    return b58encode(bytes([value]) * 32)


def create_account(db, username):
    row = Account(username=username, password_hash=password_hash("payments-test-password"))
    db.add(row)
    db.flush()
    return row


def signing_key():
    private = Ed25519PrivateKey.generate()
    public = b58encode(
        private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    )
    return private, public


class FakeChain:
    def __init__(self, settings, signer):
        self.settings = settings
        self.config = MarketplaceConfigSnapshot(
            config_version=7,
            authorization_signer=signer,
            payment_mint=settings.payments_mint,
            token_program=TOKEN_PROGRAM_ID,
            platform_treasury_owner=settings.payments_treasury_wallet,
            deployment_domain_hash=bytes.fromhex(
                settings.payments_deployment_domain_hash
            ),
            paused=False,
        )

    def assert_cluster(self):
        return self.settings.payments_expected_genesis_hash

    def get_mint_decimals(self, mint):
        assert mint == self.settings.payments_mint
        return 6

    def get_marketplace_config(self):
        return self.config

    def get_token_account(self, address):
        return None

    def get_latest_blockhash(self):
        return pubkey(31), 999_999


def configured_setup(setup, *, buyer_wallet=None):
    client, _, _, settings, engine = setup
    private, signer = signing_key()
    settings.payments_enabled = True
    settings.payments_program_id = "2GKAJH8MWn8qZXB966AGDmbmZztKy5wjRVzLpPuQLjeu"
    settings.payments_mint = pubkey(22)
    settings.payments_mint_decimals = 6
    settings.payments_treasury_wallet = pubkey(23)
    settings.payments_deployment_domain_hash = "03" * 32
    settings.payments_signer_private_key = SecretStr(
        private.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        ).hex()
    )
    client.app.state.payments_chain_adapter = FakeChain(settings, signer)
    return client, settings, engine


def seed_paid_scene(
    engine,
    *,
    buyer_username="scene_buyer",
    buyer_wallet=None,
    buyer_is_creator=False,
    creator_prefix=None,
):
    with sessions(engine)() as db:
        buyer = create_account(db, buyer_username)
        creators = [
            buyer
            if buyer_is_creator
            else create_account(db, f"{creator_prefix}_0" if creator_prefix else "creator_a"),
            create_account(db, f"{creator_prefix}_1" if creator_prefix else "creator_b"),
        ]
        buyer_wallet = buyer_wallet or pubkey(21)
        db.add(
            AccountWallet(
                account_id=buyer.id,
                wallet=buyer_wallet,
                kind="buyer",
                verified_at=datetime.now(UTC).isoformat(),
            )
        )
        cast = []
        for index, account in enumerate(creators):
            character = Character(
                owner_id=account.id,
                original_description=f"Creator character {index}",
                current_profile_version=1,
            )
            db.add(character)
            db.flush()
            profile = ProfileRevision(
                character_id=character.id,
                version=1,
                profile_json={},
                change_summary="Test profile",
            )
            db.add(profile)
            creator = MarketplaceCreator(
                account_id=account.id,
                display_name=f"Creator {index}",
            )
            db.add(creator)
            db.flush()
            listing = CharacterListing(
                character_id=character.id,
                creator_id=creator.id,
                status="published",
                monetization_enabled=True,
                latest_revision=1,
            )
            db.add(listing)
            db.flush()
            wallet = pubkey(24 + index)
            db.add(
                ListingRevision(
                    listing_id=listing.id,
                    revision=1,
                    profile_revision_id=profile.id,
                    character_version=1,
                    portrait_id=None,
                    public_data={"name": f"Public character {index}"},
                    payout_wallet_address=wallet,
                    rights_basis="original",
                )
            )
            db.add(
                AccountWallet(
                    account_id=account.id,
                    wallet=wallet,
                    kind="creator_payout",
                    verified_at=datetime.now(UTC).isoformat(),
                )
            )
            cast.append(
                {
                    "source_listing_id": listing.id,
                    "source_listing_revision": 1,
                }
            )
        scene = RehearsalScene(
            owner_id=buyer.id,
            document={"demo": False, "cast": cast, "nodes": {}, "versions": {}},
        )
        db.add(scene)
        db.commit()
        return buyer.id, buyer.username, scene.id, buyer_wallet, [account.id for account in creators]


def test_quote_uses_server_terms_and_reuses_unexpired_order(setup):
    client, settings, engine = configured_setup(setup)
    buyer_id, username, scene_id, _, _ = seed_paid_scene(engine)
    login = client.post(
        "/api/account/login",
        json={"username": username, "password": "payments-test-password"},
    )
    assert login.status_code == 200, login.text

    quoted = client.post("/api/payments/quotes", json={"scene_id": scene_id})
    assert quoted.status_code == 201, quoted.text
    body = quoted.json()
    assert body["gross_amount"] == settings.payments_quote_price_minor
    assert body["decimals"] == 6
    assert body["status"] == "quoted"
    assert len(body["payout_lines"]) == 3
    repeat = client.post("/api/payments/quotes", json={"scene_id": scene_id})
    assert repeat.status_code == 201
    assert repeat.json()["order_id"] == body["order_id"]
    with sessions(engine)() as db:
        order = db.get(PaymentOrder, UUID(body["order_id"]).bytes)
        assert order.account_id == buyer_id
        snapshotted = list(order.payout_lines)
        # Even a later listing wallet change does not rewrite this order.
        revision = db.scalar(
            select(ListingRevision).where(
                ListingRevision.listing_id == order.listing_snapshot[0]["listing_id"],
                ListingRevision.revision == order.listing_snapshot[0]["listing_revision"],
            )
        )
        revision.payout_wallet_address = pubkey(50)
        db.commit()
    repeated_after_edit = client.post("/api/payments/quotes", json={"scene_id": scene_id})
    assert repeated_after_edit.json()["order_id"] == body["order_id"]
    assert repeated_after_edit.json()["payout_lines"] == snapshotted


def test_quote_rejects_client_supplied_terms_and_creator_self_purchase(setup):
    client, _, engine = configured_setup(setup)
    _, _username, scene_id, _, _ = seed_paid_scene(
        engine, buyer_username="creator_a", buyer_is_creator=True
    )
    login = client.post(
        "/api/account/login",
        json={"username": "creator_a", "password": "payments-test-password"},
    )
    assert login.status_code == 200, login.text

    # An extra client-provided amount is rejected by the strict request schema.
    extra = client.post(
        "/api/payments/quotes",
        json={"scene_id": scene_id, "gross_amount": 1},
    )
    assert extra.status_code == 422

    own_scene = client.post("/api/payments/quotes", json={"scene_id": scene_id})
    assert own_scene.status_code == 409
    assert "own scene" in own_scene.json()["detail"]

def test_prepare_returns_separate_ata_setup_and_exact_ed25519_purchase_order(setup):
    client, _, engine = configured_setup(setup)
    _, username, scene_id, _, _ = seed_paid_scene(engine, buyer_username="prepare_buyer")
    client.post(
        "/api/account/login",
        json={"username": username, "password": "payments-test-password"},
    )
    quote = client.post("/api/payments/quotes", json={"scene_id": scene_id}).json()
    prepared = client.post(f"/api/payments/orders/{quote['order_id']}/prepare")
    assert prepared.status_code == 200, prepared.text
    plan = prepared.json()
    assert len(plan["setup_instructions"]) == 4  # buyer plus three recipient ATAs
    assert len(plan["purchase_instructions"]) == 2
    ed25519, purchase = plan["purchase_instructions"]
    assert ed25519["label"] == "verify_purchase_authorization"
    assert purchase["label"] == "purchase"
    raw = base64.b64decode(ed25519["data_base64"])
    assert len(raw) == 574
    assert struct.unpack_from("<7H", raw, 2) == (48, 65535, 16, 65535, 112, 462, 65535)
    assert len(purchase["accounts"]) == 12


def test_service_quote_and_prepare_work_without_rpc_or_http(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'payments-service.db'}")
    Base.metadata.create_all(engine)
    private, signer = signing_key()
    settings = Settings(
        _env_file=None,
        payments_enabled=True,
        payments_program_id="2GKAJH8MWn8qZXB966AGDmbmZztKy5wjRVzLpPuQLjeu",
        payments_mint=pubkey(22),
        payments_mint_decimals=6,
        payments_treasury_wallet=pubkey(23),
        payments_deployment_domain_hash="03" * 32,
        payments_signer_private_key=SecretStr(
            private.private_bytes(
                serialization.Encoding.Raw,
                serialization.PrivateFormat.Raw,
                serialization.NoEncryption(),
            ).hex()
        ),
    )
    chain = FakeChain(settings, signer)
    buyer_id, _, scene_id, _, _ = seed_paid_scene(engine)
    with sessions(engine)() as db:
        order = create_quote(
            db,
            account_id=buyer_id,
            scene_id=UUID(scene_id),
            settings=settings,
            chain=chain,
        )
        assert order.status == "quoted"
        assert order.decimals == 6
        assert sum(line["amount"] for line in order.payout_lines) == 1_000_000
        repeated = create_quote(
            db,
            account_id=buyer_id,
            scene_id=UUID(scene_id),
            settings=settings,
            chain=chain,
        )
        assert repeated.id == order.id
        prepared = prepare_order(db, order, settings=settings, chain=chain)
        assert [item["label"] for item in prepared["purchase_instructions"]] == [
            "verify_purchase_authorization",
            "purchase",
        ]
        assert len(prepared["setup_instructions"]) == 4
    engine.dispose()
