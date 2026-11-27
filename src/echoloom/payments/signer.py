"""Fixed-layout Ed25519 authorization builder and secret-key loader."""

import hashlib
import json
import os
import secrets
import struct
import time
from dataclasses import dataclass

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..config import Settings
from .codec import b58decode, b58encode, pubkey_bytes
from .quote import TOKEN_PROGRAM_ID, derive_config_pda, product_hash

AUTHORIZATION_DOMAIN = hashlib.sha256(b"echoloom:purchase-authorization:v1").digest()
AUTHORIZATION_SIZE = 462
AUTHORIZATION_MAX_TTL = 1800


class SigningUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class MarketplaceConfigSnapshot:
    config_version: int
    authorization_signer: str
    payment_mint: str
    token_program: str
    platform_treasury_owner: str
    deployment_domain_hash: bytes
    paused: bool


def _key_material(settings: Settings) -> tuple[bytes, bytes | None]:
    value = settings.payments_signer_private_key.get_secret_value().strip()
    if value:
        if len(value) == 64:
            try:
                seed = bytes.fromhex(value)
                if len(seed) == 32:
                    return seed, None
            except ValueError:
                pass
        decoded = b58decode(value)
        if len(decoded) == 32:
            return decoded, None
        if len(decoded) == 64:
            return decoded[:32], decoded[32:]
        raise SigningUnavailable("Signer environment value must be a 32-byte seed or 64-byte keypair.")

    path = settings.payments_signer_key_path
    if path is None:
        raise SigningUnavailable("No payment signing key is configured.")
    try:
        stat_result = path.stat()
        if os.name == "posix" and stat_result.st_mode & 0o077:
            raise SigningUnavailable("Signer key file permissions must exclude group and other access.")
        raw = path.read_bytes().strip()
    except OSError as exc:
        raise SigningUnavailable("Configured signer key file is unavailable.") from exc
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == 64 and all(
            isinstance(byte, int) and 0 <= byte <= 255 for byte in parsed
        ):
            return bytes(parsed[:32]), bytes(parsed[32:])
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass
    try:
        decoded = b58decode(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SigningUnavailable("Signer key file format is invalid.") from exc
    if len(decoded) == 32:
        return decoded, None
    if len(decoded) == 64:
        return decoded[:32], decoded[32:]
    raise SigningUnavailable("Signer key file must contain a 32-byte seed or 64-byte keypair.")


def load_private_key(settings: Settings) -> Ed25519PrivateKey:
    seed, expected_public = _key_material(settings)
    key = Ed25519PrivateKey.from_private_bytes(seed)
    if expected_public is not None:
        actual = key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        if not secrets.compare_digest(expected_public, actual):
            raise SigningUnavailable("Signer keypair public half does not match its seed.")
    return key


def public_key(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return b58encode(raw)


def validate_signer_configuration(
    settings: Settings, config: MarketplaceConfigSnapshot
) -> Ed25519PrivateKey:
    if not settings.payments_enabled:
        raise SigningUnavailable("Payments are disabled.")
    if config.paused:
        raise SigningUnavailable("Marketplace is paused.")
    if config.token_program != TOKEN_PROGRAM_ID:
        raise SigningUnavailable("On-chain token program is not the classic SPL Token Program.")
    if config.payment_mint != settings.payments_mint:
        raise SigningUnavailable("On-chain payment mint does not match backend configuration.")
    key = load_private_key(settings)
    if public_key(key) != config.authorization_signer:
        raise SigningUnavailable("Configured signer key does not match MarketplaceConfig.")
    return key


def build_authorization_message(
    *,
    deployment_domain_hash: bytes,
    program_id: str,
    config_pda: str,
    order_reference: bytes,
    buyer: str,
    product: str,
    mint: str,
    token_program: str,
    gross_amount: int,
    recipients: list[dict],
    config_version: int,
    expires_at: int,
    nonce: bytes,
) -> bytes:
    if len(deployment_domain_hash) != 32 or len(order_reference) != 32 or len(nonce) != 32:
        raise ValueError("Authorization hashes and nonce must each be 32 bytes.")
    if nonce == bytes(32):
        raise ValueError("Authorization nonce must be nonzero.")
    if not 1 <= len(recipients) <= 3:
        raise ValueError("Authorization must contain 1-3 payout lines.")
    if not 0 <= gross_amount <= 2**64 - 1:
        raise ValueError("Gross amount must fit in u64.")
    if not 0 <= config_version <= 2**32 - 1:
        raise ValueError("Config version must fit in u32.")
    if not -(2**63) <= expires_at <= 2**63 - 1:
        raise ValueError("Expiry must fit in i64.")

    recipient_bytes = bytearray()
    previous = None
    for item in recipients:
        owner = pubkey_bytes(item["wallet"])
        amount = item["amount"]
        if amount <= 0 or amount > 2**64 - 1 or (previous is not None and owner <= previous):
            raise ValueError("Payout lines must be positive and sorted by unique raw public key.")
        previous = owner
        recipient_bytes.extend(owner)
        recipient_bytes.extend(struct.pack("<Q", amount))
    for _ in range(3 - len(recipients)):
        recipient_bytes.extend(bytes(32))
        recipient_bytes.extend(bytes(8))
    if sum(item["amount"] for item in recipients) != gross_amount:
        raise ValueError("Payout lines must sum exactly to gross amount.")

    message = b"".join(
        (
            AUTHORIZATION_DOMAIN,
            b"\x01",
            deployment_domain_hash,
            pubkey_bytes(program_id),
            pubkey_bytes(config_pda),
            order_reference,
            pubkey_bytes(buyer),
            product_hash(product),
            pubkey_bytes(mint),
            pubkey_bytes(token_program),
            struct.pack("<Q", gross_amount),
            bytes([len(recipients)]),
            bytes(recipient_bytes),
            struct.pack("<I", config_version),
            struct.pack("<q", expires_at),
            nonce,
        )
    )
    if len(message) != AUTHORIZATION_SIZE:
        raise ValueError(f"Authorization message has wrong length: {len(message)}")
    return message


def sign_order(
    order,
    settings: Settings,
    config: MarketplaceConfigSnapshot,
    *,
    now_unix: int | None = None,
) -> tuple[bytes, bytes, str]:
    now_unix = int(time.time()) if now_unix is None else now_unix
    if not now_unix < order.expires_at <= now_unix + AUTHORIZATION_MAX_TTL:
        raise ValueError("Quote expiry must satisfy now < expiry <= now + 1800 seconds.")
    key = validate_signer_configuration(settings, config)
    if order.config_version != config.config_version:
        raise SigningUnavailable("Quote config version is stale.")
    nonce = secrets.token_bytes(32)
    while nonce == bytes(32):
        nonce = secrets.token_bytes(32)
    message = build_authorization_message(
        deployment_domain_hash=config.deployment_domain_hash,
        program_id=settings.payments_program_id,
        config_pda=derive_config_pda(settings.payments_program_id)[0],
        order_reference=order.order_reference_hash,
        buyer=order.buyer_wallet,
        product=order.product_id,
        mint=order.mint,
        token_program=config.token_program,
        gross_amount=int.from_bytes(order.gross_amount, "little"),
        recipients=order.payout_lines,
        config_version=config.config_version,
        expires_at=order.expires_at,
        nonce=nonce,
    )
    signature = key.sign(message)
    return message, signature, public_key(key)
