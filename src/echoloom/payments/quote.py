"""Deterministic hashes and integer-only payout allocation."""

import hashlib
import struct
from collections import defaultdict

from .codec import b58encode, find_program_address, pubkey_bytes

TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
CONFIG_SEED = b"marketplace_config"
RECEIPT_SEED = b"purchase_receipt"


def order_reference_hash(order_uuid_bytes: bytes) -> bytes:
    if len(order_uuid_bytes) != 16:
        raise ValueError("Order ID must be exactly 16 UUID bytes.")
    return hashlib.sha256(b"echoloom:order-ref:v1" + order_uuid_bytes).digest()


def product_hash(product_identifier: str) -> bytes:
    encoded = product_identifier.encode("utf-8")
    if not 1 <= len(encoded) <= 128:
        raise ValueError("Product identifier must encode to 1-128 UTF-8 bytes.")
    return hashlib.sha256(b"echoloom:product:v1" + struct.pack("<H", len(encoded)) + encoded).digest()


def payout_allocations(
    gross_amount: int, creator_a_percent: int = 45, creator_b_percent: int = 45
) -> tuple[int, int, int]:
    if not 0 <= gross_amount <= 2**64 - 1:
        raise ValueError("Gross amount must fit in u64.")
    if creator_a_percent <= 0 or creator_b_percent <= 0 or creator_a_percent + creator_b_percent >= 100:
        raise ValueError("Creator percentages must be positive and leave a positive platform share.")
    creator_a = (gross_amount * creator_a_percent) // 100
    creator_b = (gross_amount * creator_b_percent) // 100
    platform = gross_amount - creator_a - creator_b
    if min(creator_a, creator_b, platform) <= 0:
        raise ValueError("Each conceptual payout allocation must be positive; minimum is 3 minor units.")
    assert creator_a + creator_b + platform == gross_amount
    return creator_a, creator_b, platform


def aggregate_payouts(
    gross_amount: int,
    creator_wallets: tuple[str, str],
    treasury_wallet: str,
    buyer_wallet: str,
    creator_a_percent: int = 45,
    creator_b_percent: int = 45,
) -> list[dict]:
    creator_a, creator_b, platform = payout_allocations(
        gross_amount, creator_a_percent, creator_b_percent
    )
    allocations = (
        (creator_wallets[0], creator_a),
        (creator_wallets[1], creator_b),
        (treasury_wallet, platform),
    )
    totals: dict[bytes, int] = defaultdict(int)
    for wallet, amount in allocations:
        totals[pubkey_bytes(wallet)] += amount
    if 1 > len(totals) or len(totals) > 3:
        raise ValueError("Payout must resolve to 1-3 unique recipient wallets.")
    if any(amount <= 0 for amount in totals.values()):
        raise ValueError("Every payout line must be positive.")
    buyer = pubkey_bytes(buyer_wallet)
    if buyer in totals:
        raise ValueError("Buyer wallet cannot be a payout recipient.")
    lines = [
        {"wallet": b58encode(wallet), "amount": amount}
        for wallet, amount in sorted(totals.items(), key=lambda item: item[0])
    ]
    if sum(line["amount"] for line in lines) != gross_amount:
        raise ValueError("Payout lines must sum to gross amount.")
    return lines


def derive_config_pda(program_id: str) -> tuple[str, int]:
    return find_program_address([CONFIG_SEED], program_id)


def derive_receipt_pda(program_id: str, order_ref_hash: bytes) -> tuple[str, int]:
    if len(order_ref_hash) != 32:
        raise ValueError("Order reference hash must be 32 bytes.")
    return find_program_address([RECEIPT_SEED, order_ref_hash], program_id)
