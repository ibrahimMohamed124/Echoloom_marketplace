"""Legacy transaction size accounting for the purchase and setup plans."""

import base64

from echoloom.payments.txsize import (
    MAX_TRANSACTION_BYTES,
    compact_u16_len,
    legacy_transaction_size,
)


def key(index):
    return f"K{index:03d}".ljust(32, "x")


def planned(program, accounts, data_length):
    return {
        "program_id": program,
        "accounts": [
            {"pubkey": pubkey, "is_signer": signer, "is_writable": True}
            for pubkey, signer in accounts
        ],
        "data_base64": base64.b64encode(bytes(data_length)).decode(),
    }


BUYER = key(1)
# config, receipt, mint, buyer source, three recipient ATAs, token, system, sysvars
PURCHASE_ACCOUNTS = [(BUYER, True)] + [(key(index), False) for index in range(2, 13)]
ED25519 = planned(key(51), [], 574)
PURCHASE = planned(key(50), PURCHASE_ACCOUNTS, 8)


def create_ata(owner_index):
    # Recipient ATA addresses are already purchase accounts; the owner is new.
    return planned(
        key(60),
        [
            (BUYER, True),
            (key(6), False),
            (key(200 + owner_index), False),
            (key(4), False),
            (key(10), False),
            (key(9), False),
        ],
        1,
    )


def test_compact_u16_length_boundaries():
    assert [compact_u16_len(v) for v in (0, 127, 128, 16383, 16384, 65535)] == [
        1,
        1,
        2,
        2,
        3,
        3,
    ]


def test_three_distinct_recipient_purchase_fits_with_small_margin():
    size = legacy_transaction_size([ED25519, PURCHASE], BUYER)
    assert size == 1151
    assert size <= MAX_TRANSACTION_BYTES


def test_extra_signer_adds_a_signature_and_key():
    other = planned(key(70), [(key(71), True)], 0)
    base = legacy_transaction_size([ED25519, PURCHASE], BUYER)
    assert legacy_transaction_size([ED25519, PURCHASE, other], BUYER) > base + 64 + 32


def test_creating_ata_inside_purchase_transaction_busts_the_packet_limit():
    one = legacy_transaction_size([create_ata(0), ED25519, PURCHASE], BUYER)
    three = legacy_transaction_size(
        [create_ata(0), create_ata(1), create_ata(2), ED25519, PURCHASE], BUYER
    )
    assert one == 1225 <= MAX_TRANSACTION_BYTES
    assert three > MAX_TRANSACTION_BYTES


def test_separate_setup_transaction_with_four_atas_is_small():
    setup = [create_ata(index) for index in range(4)]
    assert legacy_transaction_size(setup, BUYER) < 700
