"""Wallet challenge rules tested directly with an in-memory chain-free DB."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException

from echoloom.companion_models import Account
from echoloom.config import Settings
from echoloom.db import Base, Character, ProfileRevision, make_engine, sessions
from echoloom.local_accounts import password_hash
from echoloom.marketplace_models import CharacterListing, ListingRevision
from echoloom.marketplace_schemas import ListingPublishRequest
from echoloom.marketplace_service import publish_listing
from echoloom.payments.codec import b58encode
from echoloom.payments.models import AccountWallet
from echoloom.payments.service import (
    bind_wallet,
    challenge_message,
    create_wallet_challenge,
)


def identity():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return private, b58encode(public)


def test_wallet_challenge_expiry_wrong_account_signature_and_replay(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'wallet-challenge.db'}")
    Base.metadata.create_all(engine)
    with sessions(engine)() as db:
        first = Account(username="wallet_first", password_hash=password_hash("password"))
        second = Account(username="wallet_second", password_hash=password_hash("password"))
        db.add_all([first, second])
        db.commit()
        private, wallet = identity()
        challenge = create_wallet_challenge(
            db,
            account_id=first.id,
            purpose="buyer_bind",
            settings=Settings(_env_file=None),
        )
        signature = b58encode(private.sign(challenge_message(challenge).encode()))
        with pytest.raises(HTTPException) as wrong_account:
            bind_wallet(
                db,
                challenge_id=__import__("uuid").UUID(challenge.id),
                account_id=second.id,
                wallet=wallet,
                signature=signature,
            )
        assert wrong_account.value.status_code == 409
        with pytest.raises(HTTPException) as invalid_signature:
            bind_wallet(
                db,
                challenge_id=UUID(challenge.id),
                account_id=first.id,
                wallet=wallet,
                signature=b58encode(bytes(64)),
            )
        assert invalid_signature.value.status_code == 422
        binding = bind_wallet(
            db,
            challenge_id=UUID(challenge.id),
            account_id=first.id,
            wallet=wallet,
            signature=signature,
        )
        assert binding.kind == "buyer"
        with pytest.raises(HTTPException) as replay:
            bind_wallet(
                db,
                challenge_id=UUID(challenge.id),
                account_id=first.id,
                wallet=wallet,
                signature=signature,
            )
        assert replay.value.status_code == 409

        expired = create_wallet_challenge(
            db,
            account_id=first.id,
            purpose="buyer_bind",
            settings=Settings(_env_file=None),
        )
        expired.expires_at = int(datetime.now(UTC).timestamp()) - 1
        db.commit()
        with pytest.raises(HTTPException) as expired_result:
            bind_wallet(
                db,
                challenge_id=UUID(expired.id),
                account_id=first.id,
                wallet=wallet,
                signature=b58encode(private.sign(challenge_message(expired).encode())),
            )
        assert expired_result.value.status_code == 409
        assert db.query(AccountWallet).count() == 1
    engine.dispose()


def test_listing_created_after_payout_verification_snapshots_wallet(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'verified-payout-snapshot.db'}")
    Base.metadata.create_all(engine)
    _, wallet = identity()
    with sessions(engine)() as db:
        account = Account(username="verified_creator", password_hash="unused")
        db.add(account)
        db.flush()
        character = Character(
            owner_id=account.id,
            original_description="A public character.",
            current_profile_version=1,
        )
        db.add(character)
        db.flush()
        db.add(
            ProfileRevision(
                character_id=character.id,
                version=1,
                profile_json={},
                change_summary="Initial profile",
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
        db.commit()
        request = ListingPublishRequest(
            character_id=character.id,
            name="Public Character",
            short_description="An eligible published listing.",
            rights_basis="original",
            rights_confirmed=True,
        )
        publish_listing(db, request, account_id=account.id)
        listing = db.query(CharacterListing).one()
        revision = db.query(ListingRevision).one()
        assert revision.payout_wallet_address == wallet
        assert listing.monetization_enabled is True
    engine.dispose()
