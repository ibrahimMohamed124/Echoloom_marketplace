"""Signer refuses stale, paused, overlong and misconfigured authorization."""

from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr

from echoloom.config import Settings
from echoloom.payments.codec import b58encode
from echoloom.payments.quote import TOKEN_PROGRAM_ID
from echoloom.payments.signer import (
    MarketplaceConfigSnapshot,
    SigningUnavailable,
    sign_order,
)


def test_signer_expiry_pause_and_config_version_guards():
    seed = bytes(range(32))
    key = Ed25519PrivateKey.from_private_bytes(seed)
    signer = b58encode(
        key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    )
    program = "2GKAJH8MWn8qZXB966AGDmbmZztKy5wjRVzLpPuQLjeu"
    mint = b58encode(bytes([12]) * 32)
    buyer = b58encode(bytes([13]) * 32)
    wallet_a = b58encode(bytes([14]) * 32)
    wallet_b = b58encode(bytes([15]) * 32)
    treasury = b58encode(bytes([16]) * 32)
    settings = Settings(
        _env_file=None,
        payments_enabled=True,
        payments_program_id=program,
        payments_mint=mint,
        payments_treasury_wallet=treasury,
        payments_deployment_domain_hash="02" * 32,
        payments_signer_private_key=SecretStr(seed.hex()),
    )
    config = MarketplaceConfigSnapshot(
        config_version=4,
        authorization_signer=signer,
        payment_mint=mint,
        token_program=TOKEN_PROGRAM_ID,
        platform_treasury_owner=treasury,
        deployment_domain_hash=bytes.fromhex("02" * 32),
        paused=False,
    )
    order = SimpleNamespace(
        expires_at=1600,
        config_version=4,
        order_reference_hash=bytes([3]) * 32,
        buyer_wallet=buyer,
        product_id="scene_sentences_40_v1",
        mint=mint,
        gross_amount=(100).to_bytes(8, "little"),
        payout_lines=[
            {"wallet": wallet_a, "amount": 45},
            {"wallet": wallet_b, "amount": 45},
            {"wallet": treasury, "amount": 10},
        ],
    )
    message, signature, actual_signer = sign_order(
        order, settings, config, now_unix=1000
    )
    assert len(message) == 462
    assert len(signature) == 64
    assert actual_signer == signer

    order.expires_at = 2801
    with pytest.raises(ValueError, match="1800"):
        sign_order(order, settings, config, now_unix=1000)
    order.expires_at = 1600
    with pytest.raises(SigningUnavailable, match="paused"):
        sign_order(
            order,
            settings,
            MarketplaceConfigSnapshot(**(config.__dict__ | {"paused": True})),
            now_unix=1000,
        )
    with pytest.raises(SigningUnavailable, match="version"):
        sign_order(
            order,
            settings,
            MarketplaceConfigSnapshot(**(config.__dict__ | {"config_version": 5})),
            now_unix=1000,
        )


def test_signer_refuses_to_start_without_private_key():
    settings = Settings(_env_file=None, payments_enabled=True)
    with pytest.raises(SigningUnavailable, match="No payment signing key"):
        from echoloom.payments.signer import load_private_key

        load_private_key(settings)
