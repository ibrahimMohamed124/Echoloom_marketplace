"""Independent transaction/receipt verifier over an injectable RPC adapter."""

import hashlib
import struct
import time
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..config import Settings
from .chain_adapter import ChainUnavailable, WrongCluster
from .codec import associated_token_address, pubkey_bytes
from .quote import TOKEN_PROGRAM_ID, derive_config_pda, derive_receipt_pda

SYSTEM_PROGRAM_ID = "11111111111111111111111111111111"
ED25519_PROGRAM_ID = "Ed25519SigVerify111111111111111111111111111"
INSTRUCTIONS_SYSVAR_ID = "Sysvar1nstructions1111111111111111111111111"
CLOCK_SYSVAR_ID = "SysvarC1ock11111111111111111111111111111111"
RECEIPT_VERSION = 1


class TransactionMismatch(RuntimeError):
    pass


@dataclass(frozen=True)
class VerificationOutcome:
    status: str
    reason: str | None = None
    slot: int | None = None


def _account_owner(account) -> str | None:
    if account is None:
        return None
    return account.owner if hasattr(account, "owner") else account.get("owner")


def _account_data(account) -> bytes | None:
    if account is None:
        return None
    return account.data if hasattr(account, "data") else account.get("data")


def _raise_if(condition: bool, message: str) -> None:
    if condition:
        raise TransactionMismatch(message)


def _verify_ed25519_instruction(instruction: dict, order) -> None:
    data = instruction.get("data")
    _raise_if(instruction.get("program_id") != ED25519_PROGRAM_ID, "missing_ed25519_instruction")
    _raise_if(not isinstance(data, bytes) or len(data) != 574, "malformed_ed25519_instruction")
    _raise_if(data[0:2] != b"\x01\x00", "invalid_ed25519_signature_count")
    sig_offset, sig_ix, key_offset, key_ix, msg_offset, msg_size, msg_ix = struct.unpack_from(
        "<7H", data, 2
    )
    _raise_if(
        (sig_offset, sig_ix, key_offset, key_ix, msg_offset, msg_size, msg_ix)
        != (48, 0xFFFF, 16, 0xFFFF, 112, 462, 0xFFFF),
        "invalid_ed25519_offsets",
    )
    signer = data[key_offset : key_offset + 32]
    signature = data[sig_offset : sig_offset + 64]
    message = data[msg_offset : msg_offset + msg_size]
    _raise_if(signer != pubkey_bytes(order.authorization_signer), "authorization_signer_mismatch")
    _raise_if(message != order.authorization_message, "authorization_message_mismatch")
    try:
        Ed25519PublicKey.from_public_bytes(signer).verify(signature, message)
    except (ValueError, InvalidSignature) as exc:
        raise TransactionMismatch("authorization_signature_invalid") from exc


def _verify_purchase_accounts(instruction: dict, order, settings: Settings) -> None:
    expected_receipt, _ = derive_receipt_pda(
        settings.payments_program_id, order.order_reference_hash
    )
    _raise_if(order.receipt_pda != expected_receipt, "receipt_pda_mismatch")
    accounts = instruction.get("accounts", [])
    expected = [
        order.buyer_wallet,
        derive_config_pda(settings.payments_program_id)[0],
        order.receipt_pda,
        order.mint,
        order.buyer_source_ata,
    ]
    expected.extend(
        associated_token_address(line["wallet"], order.mint, TOKEN_PROGRAM_ID)
        for line in order.payout_lines
    )
    expected.extend([order.buyer_source_ata] * (3 - len(order.payout_lines)))
    expected.extend(
        [TOKEN_PROGRAM_ID, SYSTEM_PROGRAM_ID, INSTRUCTIONS_SYSVAR_ID, CLOCK_SYSVAR_ID]
    )
    _raise_if(len(accounts) != 12, "purchase_account_count_mismatch")
    _raise_if(accounts != expected, "purchase_account_order_or_address_mismatch")
    _raise_if(instruction.get("data") != hashlib.sha256(b"global:purchase").digest()[:8], "purchase_data_mismatch")


def _verify_transfers(tx: dict, purchase_index: int, order) -> None:
    for instruction in tx.get("instructions", []):
        data = instruction.get("data")
        _raise_if(
            instruction.get("program_id") == TOKEN_PROGRAM_ID
            and isinstance(data, bytes)
            and data[:1] == b"\x0c",
            "unexpected_top_level_transfer_checked",
        )
    all_inner = tx.get("inner_instructions", [])
    transfers = []
    for instruction in all_inner:
        data = instruction.get("data")
        if instruction.get("program_id") == TOKEN_PROGRAM_ID and isinstance(data, bytes) and data[:1] == b"\x0c":
            transfers.append(instruction)
    _raise_if(len(transfers) != len(order.payout_lines), "transfer_count_mismatch")
    for instruction, line in zip(transfers, order.payout_lines, strict=True):
        accounts = instruction.get("accounts", [])
        data = instruction["data"]
        _raise_if(instruction.get("parent_index") != purchase_index, "transfer_outside_purchase_cpi")
        _raise_if(len(accounts) < 4 or len(data) != 10, "malformed_transfer_checked")
        source, mint, destination, authority = accounts[:4]
        amount = struct.unpack_from("<Q", data, 1)[0]
        decimals = data[9]
        _raise_if(source != order.buyer_source_ata, "transfer_source_mismatch")
        _raise_if(mint != order.mint, "transfer_mint_mismatch")
        expected_ata = associated_token_address(line["wallet"], order.mint, TOKEN_PROGRAM_ID)
        _raise_if(destination != expected_ata, "transfer_destination_mismatch")
        _raise_if(authority != order.buyer_wallet, "transfer_authority_mismatch")
        _raise_if(amount != line["amount"], "transfer_amount_mismatch")
        _raise_if(decimals != order.decimals, "transfer_decimals_mismatch")
    _raise_if(
        sum(struct.unpack_from("<Q", item["data"], 1)[0] for item in transfers)
        != int.from_bytes(order.gross_amount, "little"),
        "transfer_total_mismatch",
    )


def _parse_receipt(data: bytes) -> dict:
    discriminator = hashlib.sha256(b"account:PurchaseReceipt").digest()[:8]
    _raise_if(len(data) != 287, "receipt_length_mismatch")
    _raise_if(data[:8] != discriminator, "receipt_discriminator_mismatch")
    recipients = []
    offset = 147
    for _ in range(3):
        recipients.append((data[offset : offset + 32], int.from_bytes(data[offset + 32 : offset + 40], "little")))
        offset += 40
    return {
        "version": data[8],
        "bump": data[9],
        "buyer": data[10:42],
        "order_reference_hash": data[42:74],
        "product_hash": data[74:106],
        "mint": data[106:138],
        "gross_amount": int.from_bytes(data[138:146], "little"),
        "recipient_count": data[146],
        "recipients": recipients,
        "config_version": int.from_bytes(data[267:271], "little"),
        "created_at": int.from_bytes(data[271:279], "little", signed=True),
        "slot": int.from_bytes(data[279:287], "little"),
    }


def _verify_receipt(account, order, settings: Settings, tx_slot: int) -> None:
    _raise_if(_account_owner(account) != settings.payments_program_id, "receipt_owner_mismatch")
    data = _account_data(account)
    _raise_if(not isinstance(data, bytes), "receipt_data_malformed")
    receipt = _parse_receipt(data)
    expected_pda, expected_bump = derive_receipt_pda(
        settings.payments_program_id, order.order_reference_hash
    )
    _raise_if(order.receipt_pda != expected_pda, "receipt_pda_mismatch")
    _raise_if(receipt["version"] != RECEIPT_VERSION, "receipt_version_mismatch")
    _raise_if(receipt["bump"] != expected_bump, "receipt_bump_mismatch")
    _raise_if(receipt["buyer"] != pubkey_bytes(order.buyer_wallet), "receipt_buyer_mismatch")
    _raise_if(receipt["order_reference_hash"] != order.order_reference_hash, "receipt_reference_mismatch")
    _raise_if(receipt["product_hash"] != order.authorization_message[193:225], "receipt_product_mismatch")
    _raise_if(receipt["mint"] != pubkey_bytes(order.mint), "receipt_mint_mismatch")
    _raise_if(receipt["gross_amount"] != int.from_bytes(order.gross_amount, "little"), "receipt_amount_mismatch")
    _raise_if(receipt["recipient_count"] != len(order.payout_lines), "receipt_recipient_count_mismatch")
    expected_recipients = [
        (pubkey_bytes(line["wallet"]), int(line["amount"])) for line in order.payout_lines
    ] + [(bytes(32), 0)] * (3 - len(order.payout_lines))
    _raise_if(receipt["recipients"] != expected_recipients, "receipt_recipients_mismatch")
    _raise_if(receipt["config_version"] != order.config_version, "receipt_config_version_mismatch")
    _raise_if(receipt["created_at"] <= 0 or receipt["created_at"] > order.expires_at, "receipt_timestamp_outside_quote")
    _raise_if(receipt["slot"] != tx_slot, "receipt_slot_mismatch")


def verify_order(order, settings: Settings, chain, *, now_unix: int | None = None) -> VerificationOutcome:
    if order.status == "paid":
        return VerificationOutcome("paid", slot=int.from_bytes(order.slot, "little") if order.slot else None)
    if order.signature is None:
        if order.status == "quoted" and order.expires_at <= (now_unix or int(time.time())):
            return VerificationOutcome("expired", "quote_expired")
        return VerificationOutcome("quoted" if order.status == "quoted" else order.status)

    try:
        chain.assert_cluster()
    except WrongCluster:
        return VerificationOutcome("rejected", "rpc_genesis_mismatch")
    except ChainUnavailable:
        return VerificationOutcome("pending", "rpc_unavailable")

    try:
        signature_status = chain.get_signature_status(order.signature)
        commitment = settings.payments_finality
        commitment_rank = {"processed": 0, "confirmed": 1, "finalized": 2}
        current_commitment = (
            signature_status.get("confirmationStatus") if signature_status else None
        )
        has_target_commitment = commitment_rank.get(current_commitment, -1) >= commitment_rank[commitment]
        if signature_status and signature_status.get("err") is not None:
            if has_target_commitment:
                return VerificationOutcome("rejected", "transaction_failed")
            return VerificationOutcome("pending", "awaiting_selected_finality_failure")
        if signature_status is None:
            current_height = chain.get_block_height()
            if order.last_valid_block_height and current_height > order.last_valid_block_height:
                receipt = chain.get_receipt(order.receipt_pda)
                if receipt is None:
                    return VerificationOutcome("expired", "transaction_dropped_or_expired")
            return VerificationOutcome("pending", "signature_not_finalized")
        if not has_target_commitment:
            return VerificationOutcome("pending", f"awaiting_{commitment}_commitment")
        tx = chain.get_transaction(order.signature, commitment=commitment)
        if tx is None:
            return VerificationOutcome("pending", "finalized_transaction_not_yet_available")
        if tx.get("err") is not None:
            return VerificationOutcome("rejected", "transaction_failed")
        _raise_if(tx.get("payer") != order.buyer_wallet, "transaction_payer_mismatch")
        instructions = tx.get("instructions", [])
        ed_indices = [i for i, ix in enumerate(instructions) if ix.get("program_id") == ED25519_PROGRAM_ID]
        purchase_indices = [i for i, ix in enumerate(instructions) if ix.get("program_id") == settings.payments_program_id]
        _raise_if(len(ed_indices) != 1, "ed25519_instruction_count_mismatch")
        _raise_if(len(purchase_indices) != 1, "purchase_instruction_count_mismatch")
        _raise_if(ed_indices[0] + 1 != purchase_indices[0], "authorization_not_immediately_before_purchase")
        _verify_ed25519_instruction(instructions[ed_indices[0]], order)
        purchase = instructions[purchase_indices[0]]
        _verify_purchase_accounts(purchase, order, settings)
        _verify_transfers(tx, purchase_indices[0], order)
        receipt = chain.get_receipt(order.receipt_pda, commitment=commitment)
        if receipt is None:
            if commitment != "finalized":
                return VerificationOutcome("pending", "receipt_not_visible_at_selected_finality")
            raise TransactionMismatch("purchase_receipt_missing")
        slot = int(tx.get("slot", 0))
        _verify_receipt(receipt, order, settings, slot)
        return VerificationOutcome("paid", slot=slot)
    except WrongCluster:
        return VerificationOutcome("rejected", "rpc_genesis_mismatch")
    except ChainUnavailable:
        # RPC timeout is not proof the transaction failed; never grant or reject.
        return VerificationOutcome("pending", "rpc_unavailable")
    except (TransactionMismatch, ValueError, TypeError, struct.error, KeyError) as exc:
        reason = str(exc) if isinstance(exc, TransactionMismatch) else "malformed_chain_data"
        return VerificationOutcome("rejected", reason)
