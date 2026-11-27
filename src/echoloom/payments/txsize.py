"""Legacy Solana transaction size accounting.

A serialized transaction must fit one packet (1232 bytes). The payment plan is
handed to the wallet as instructions, so the backend measures the exact legacy
wire size here and refuses to prepare a plan that could never be submitted.
"""

import base64

MAX_TRANSACTION_BYTES = 1232
SIGNATURE_BYTES = 64
PUBKEY_BYTES = 32
BLOCKHASH_BYTES = 32
MESSAGE_HEADER_BYTES = 3


def compact_u16_len(value: int) -> int:
    """Byte length of Solana's shortvec encoding of ``value``."""
    if value < 0 or value > 0xFFFF:
        raise ValueError("compact-u16 value out of range.")
    if value < 0x80:
        return 1
    if value < 0x4000:
        return 2
    return 3


def legacy_transaction_size(instructions: list[dict], fee_payer: str) -> int:
    """Wire size in bytes of a legacy transaction carrying ``instructions``.

    Instructions use the planned shape: ``program_id``, ``accounts`` (each with
    ``pubkey``/``is_signer``) and ``data_base64``. The fee payer is the single
    signer unless an instruction marks another account as a signer.
    """
    signers = {fee_payer}
    keys = {fee_payer}
    body = 0
    for instruction in instructions:
        keys.add(instruction["program_id"])
        for account in instruction["accounts"]:
            keys.add(account["pubkey"])
            if account.get("is_signer"):
                signers.add(account["pubkey"])
        data_length = len(base64.b64decode(instruction["data_base64"]))
        account_count = len(instruction["accounts"])
        body += (
            1  # program id index
            + compact_u16_len(account_count)
            + account_count
            + compact_u16_len(data_length)
            + data_length
        )
    message = (
        MESSAGE_HEADER_BYTES
        + compact_u16_len(len(keys))
        + len(keys) * PUBKEY_BYTES
        + BLOCKHASH_BYTES
        + compact_u16_len(len(instructions))
        + body
    )
    return compact_u16_len(len(signers)) + len(signers) * SIGNATURE_BYTES + message
