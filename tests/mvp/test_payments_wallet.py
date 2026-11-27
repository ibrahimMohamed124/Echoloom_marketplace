"""Wallet challenge is account-bound, expiring, single-use and version-safe."""

from datetime import UTC, datetime
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from echoloom.companion_models import Account
from echoloom.db import Character, ProfileRevision, sessions
from echoloom.local_accounts import password_hash
from echoloom.marketplace_models import (
    CharacterListing,
    ListingRevision,
    MarketplaceCreator,
)
from echoloom.payments.codec import b58encode
from echoloom.payments.models import AccountWallet, WalletChallenge


def add_account(engine, username):
    with sessions(engine)() as db:
        account = Account(
            username=username,
            password_hash=password_hash("test-password-long"),
        )
        db.add(account)
        db.commit()
        return account.id


def login(client, username):
    response = client.post(
        "/api/account/login",
        json={"username": username, "password": "test-password-long"},
    )
    assert response.status_code == 200, response.text


def wallet_identity():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return private, b58encode(public)


def test_wallet_challenge_signature_binds_one_wallet_once(setup):
    client, _, _, _, engine = setup
    add_account(engine, "buyer_one")
    login(client, "buyer_one")
    private, wallet = wallet_identity()
    challenge = client.post(
        "/api/payments/wallet/challenge", json={"purpose": "buyer_bind"}
    )
    assert challenge.status_code == 200, challenge.text
    data = challenge.json()
    assert "Domain:" in data["message"]
    assert "Purpose: buyer_bind" in data["message"]
    assert "Nonce:" in data["message"] and "Expires:" in data["message"]
    signature = b58encode(private.sign(data["message"].encode()))
    bound = client.post(
        "/api/payments/wallet/bind",
        json={"challenge_id": data["challenge_id"], "wallet": wallet, "signature": signature},
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["wallet"] == wallet
    assert bound.json()["kind"] == "buyer"
    replay = client.post(
        "/api/payments/wallet/bind",
        json={"challenge_id": data["challenge_id"], "wallet": wallet, "signature": signature},
    )
    assert replay.status_code == 409


def test_challenge_rejects_wrong_account_wrong_signature_and_expired(setup):
    client, _, _, _, engine = setup
    first = add_account(engine, "buyer_first")
    second = add_account(engine, "buyer_second")
    login(client, "buyer_first")
    private, wallet = wallet_identity()
    issued = client.post(
        "/api/payments/wallet/challenge", json={"purpose": "buyer_bind"}
    ).json()
    signature = b58encode(private.sign(issued["message"].encode()))

    login(client, "buyer_second")
    mismatch = client.post(
        "/api/payments/wallet/bind",
        json={"challenge_id": issued["challenge_id"], "wallet": wallet, "signature": signature},
    )
    assert mismatch.status_code == 409

    login(client, "buyer_first")
    bad_signature = client.post(
        "/api/payments/wallet/bind",
        json={"challenge_id": issued["challenge_id"], "wallet": wallet, "signature": b58encode(bytes(64))},
    )
    assert bad_signature.status_code == 422
    with sessions(engine)() as db:
        challenge = db.get(WalletChallenge, issued["challenge_id"])
        challenge.expires_at = int(datetime.now(UTC).timestamp()) - 1
        db.commit()
    expired = client.post(
        "/api/payments/wallet/bind",
        json={"challenge_id": issued["challenge_id"], "wallet": wallet, "signature": signature},
    )
    assert expired.status_code == 409
    with sessions(engine)() as db:
        assert db.scalar(
            select(AccountWallet.id).where(
                AccountWallet.account_id == first
            )
        ) is None
        assert second != first


def test_creator_payout_binding_creates_new_revision_without_rewriting_history(setup):
    client, _, _, _, engine = setup
    creator_account_id = add_account(engine, "wallet_creator")
    listing_id = str(uuid4())
    character_id = str(uuid4())
    profile_id = str(uuid4())
    with sessions(engine)() as db:
        db.add(
            Character(
                id=character_id,
                owner_id=creator_account_id,
                original_description="A public character description.",
                current_profile_version=1,
            )
        )
        db.add(
            ProfileRevision(
                id=profile_id,
                character_id=character_id,
                version=1,
                profile_json={},
                change_summary="Initial profile",
            )
        )
        creator = MarketplaceCreator(
            account_id=creator_account_id, display_name="Creator"
        )
        db.add(creator)
        db.flush()
        db.add(
            CharacterListing(
                id=listing_id,
                character_id=character_id,
                creator_id=creator.id,
                status="published",
                monetization_enabled=False,
                latest_revision=1,
            )
        )
        db.add(
            ListingRevision(
                listing_id=listing_id,
                revision=1,
                profile_revision_id=profile_id,
                character_version=1,
                portrait_id=None,
                public_data={"name": "Character"},
                payout_wallet_address=None,
                rights_basis="original",
                rights_confirmed_at="2026-01-01T00:00:00Z",
            )
        )
        db.commit()

    login(client, "wallet_creator")
    private, wallet = wallet_identity()
    challenge = client.post(
        "/api/payments/wallet/challenge", json={"purpose": "creator_payout"}
    )
    assert challenge.status_code == 200, challenge.text
    challenge = challenge.json()
    assert "Purpose: creator_payout" in challenge["message"]
    signature = b58encode(private.sign(challenge["message"].encode()))
    bound = client.post(
        "/api/payments/wallet/bind",
        json={"challenge_id": challenge["challenge_id"], "wallet": wallet, "signature": signature},
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["kind"] == "creator_payout"

    with sessions(engine)() as db:
        old = db.scalar(
            select(ListingRevision).where(
                ListingRevision.listing_id == listing_id,
                ListingRevision.revision == 1,
            )
        )
        current = db.scalar(
            select(CharacterListing).where(
                CharacterListing.id == listing_id
            )
        )
        newest = db.scalar(
            select(ListingRevision).where(
                ListingRevision.listing_id == listing_id,
                ListingRevision.revision == current.latest_revision,
            )
        )
        assert old.payout_wallet_address is None
        assert current.latest_revision == 2
        assert current.monetization_enabled is True
        assert newest.payout_wallet_address == wallet
