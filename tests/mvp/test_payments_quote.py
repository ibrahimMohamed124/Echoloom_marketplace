"""Pure quote arithmetic and authorization serialization regressions."""

import json
from pathlib import Path

import pytest

from echoloom.payments.codec import b58encode, pubkey_bytes
from echoloom.payments.quote import (
    TOKEN_PROGRAM_ID,
    aggregate_payouts,
    order_reference_hash,
    payout_allocations,
    product_hash,
)
from echoloom.payments.signer import build_authorization_message

FIXTURE = json.loads(
    (Path(__file__).resolve().parents[2] / "solana/fixtures/authorization-v1.json").read_text()
)


def key(value: int) -> str:
    return b58encode(bytes([value]) * 32)


@pytest.mark.parametrize(
    ("gross", "expected"),
    [
        (1, None),
        (2, None),
        (3, (1, 1, 1)),
        (10, (4, 4, 2)),
        (101, (45, 45, 11)),
    ],
)
def test_integer_split_rounding_vectors(gross, expected):
    if expected is None:
        with pytest.raises(ValueError, match="positive"):
            payout_allocations(gross)
        return
    result = payout_allocations(gross)
    assert result == expected
    assert sum(result) == gross


def test_distinct_wallets_produce_one_two_or_three_sorted_positive_lines():
    buyer, a, b, treasury = (key(value) for value in (1, 2, 3, 4))
    cases = [
        ((a, b), treasury, 3),
        ((a, a), treasury, 2),
        ((a, b), a, 2),
        ((a, b), b, 2),
        ((a, a), a, 1),
    ]
    for creator_wallets, platform, expected_count in cases:
        lines = aggregate_payouts(101, creator_wallets, platform, buyer)
        assert len(lines) == expected_count
        assert [line["wallet"] for line in lines] == sorted(
            (line["wallet"] for line in lines), key=pubkey_bytes
        )
        assert all(line["amount"] > 0 for line in lines)
        assert sum(line["amount"] for line in lines) == 101


def test_buyer_as_aggregated_recipient_is_rejected():
    buyer = key(2)
    with pytest.raises(ValueError, match="Buyer wallet"):
        aggregate_payouts(101, (buyer, key(3)), key(4), buyer)


def test_separate_creators_may_snapshot_the_same_verified_wallet():
    buyer, shared, treasury = key(8), key(9), key(10)
    lines = aggregate_payouts(101, (shared, shared), treasury, buyer)
    assert lines == [
        {"wallet": shared, "amount": 90},
        {"wallet": treasury, "amount": 11},
    ]


def test_order_and_product_hashes_match_shared_fixture():
    assert order_reference_hash(bytes.fromhex(FIXTURE["order_uuid_hex"])).hex() == FIXTURE[
        "order_reference_hash_hex"
    ]
    assert product_hash(FIXTURE["product_identifier"]).hex() == FIXTURE[
        "product_hash_hex"
    ]


def test_python_authorization_bytes_match_rust_fixture_exactly():
    message = build_authorization_message(
        deployment_domain_hash=bytes.fromhex(FIXTURE["deployment_domain_hash_hex"]),
        program_id=FIXTURE["program_id"],
        config_pda=FIXTURE["config_pda"],
        order_reference=bytes.fromhex(FIXTURE["order_reference_hash_hex"]),
        buyer=FIXTURE["buyer"],
        product=FIXTURE["product_identifier"],
        mint=FIXTURE["mint"],
        token_program=TOKEN_PROGRAM_ID,
        gross_amount=FIXTURE["gross_amount"],
        recipients=[
            {"wallet": recipient["owner"], "amount": recipient["amount"]}
            for recipient in FIXTURE["recipients"][: FIXTURE["recipient_count"]]
        ],
        config_version=FIXTURE["config_version"],
        expires_at=FIXTURE["expires_at_unix"],
        nonce=bytes.fromhex(FIXTURE["nonce_hex"]),
    )
    assert len(message) == 462
    assert message.hex() == FIXTURE["serialized_message_hex"]
