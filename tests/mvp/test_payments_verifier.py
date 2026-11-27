"""Synthetic finalized RPC fixtures exercise transaction and receipt checks."""

import hashlib
import struct
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from echoloom.companion_models import Account
from echoloom.config import Settings
from echoloom.db import Base, RehearsalScene, make_engine, now, sessions
from echoloom.payments.chain_adapter import RpcAccount
from echoloom.payments.codec import associated_token_address, b58encode, pubkey_bytes
from echoloom.payments.models import PaymentOrder
from echoloom.payments.quote import (
    TOKEN_PROGRAM_ID,
    aggregate_payouts,
    derive_config_pda,
    derive_receipt_pda,
)
from echoloom.payments.service import verify_and_update
from echoloom.payments.signer import build_authorization_message, public_key
from echoloom.payments.verifier import (
    ED25519_PROGRAM_ID,
    VerificationOutcome,
    verify_order,
)
from echoloom.scene_access_models import SceneEntitlement

PROGRAM_ID = "2GKAJH8MWn8qZXB966AGDmbmZztKy5wjRVzLpPuQLjeu"
SYSTEM_PROGRAM_ID = "11111111111111111111111111111111"
INSTRUCTIONS_SYSVAR_ID = "Sysvar1nstructions1111111111111111111111111"
CLOCK_SYSVAR_ID = "SysvarC1ock11111111111111111111111111111111"


def key(value):
    return b58encode(bytes([value]) * 32)


class FixtureChain:
    def __init__(self, tx=None, receipt=None, status=None):
        self.tx = tx
        self.receipt = receipt
        self.status = (
            {"confirmationStatus": "finalized", "err": None}
            if status is None
            else status
        )
        self.height = 50

    def assert_cluster(self):
        return "fixture-genesis"

    def get_signature_status(self, signature):
        return self.status

    def get_transaction(self, signature, *, commitment="finalized"):
        return self.tx

    def get_receipt(self, address, *, commitment="finalized"):
        return self.receipt

    def get_block_height(self):
        return self.height


@pytest.fixture
def valid_fixture():
    settings = Settings(
        _env_file=None,
        payments_program_id=PROGRAM_ID,
        payments_mint=key(40),
        payments_treasury_wallet=key(43),
    )
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    buyer, creator_a, creator_b = key(41), key(42), key(44)
    recipients = aggregate_payouts(
        100, (creator_a, creator_b), settings.payments_treasury_wallet, buyer
    )
    order_uuid_bytes = bytes([7]) * 16
    order_ref = hashlib.sha256(b"echoloom:order-ref:v1" + order_uuid_bytes).digest()
    receipt_pda, receipt_bump = derive_receipt_pda(PROGRAM_ID, order_ref)
    config_pda, _ = derive_config_pda(PROGRAM_ID)
    message = build_authorization_message(
        deployment_domain_hash=bytes([3]) * 32,
        program_id=PROGRAM_ID,
        config_pda=config_pda,
        order_reference=order_ref,
        buyer=buyer,
        product="scene_sentences_40_v1",
        mint=settings.payments_mint,
        token_program=TOKEN_PROGRAM_ID,
        gross_amount=100,
        recipients=recipients,
        config_version=7,
        expires_at=1000,
        nonce=bytes([5]) * 32,
    )
    signature = private.sign(message)
    signer = public_key(private)
    buyer_source = associated_token_address(buyer, settings.payments_mint, TOKEN_PROGRAM_ID)
    ed_data = b"".join(
        (
            b"\x01\x00",
            struct.pack("<7H", 48, 0xFFFF, 16, 0xFFFF, 112, 462, 0xFFFF),
            pubkey_bytes(signer),
            signature,
            message,
        )
    )
    purchase_accounts = [
        buyer,
        config_pda,
        receipt_pda,
        settings.payments_mint,
        buyer_source,
        *[
            associated_token_address(line["wallet"], settings.payments_mint, TOKEN_PROGRAM_ID)
            for line in recipients
        ],
        TOKEN_PROGRAM_ID,
        SYSTEM_PROGRAM_ID,
        INSTRUCTIONS_SYSVAR_ID,
        CLOCK_SYSVAR_ID,
    ]
    purchase = {
        "program_id": PROGRAM_ID,
        "accounts": purchase_accounts,
        "data": hashlib.sha256(b"global:purchase").digest()[:8],
    }
    transfers = []
    for line, destination in zip(recipients, purchase_accounts[5:8], strict=True):
        transfers.append(
            {
                "program_id": TOKEN_PROGRAM_ID,
                "parent_index": 1,
                "accounts": [buyer_source, settings.payments_mint, destination, buyer],
                "data": b"\x0c" + struct.pack("<Q", line["amount"]) + b"\x06",
            }
        )
    raw_receipt = bytearray(287)
    raw_receipt[:8] = hashlib.sha256(b"account:PurchaseReceipt").digest()[:8]
    raw_receipt[8] = 1
    raw_receipt[9] = receipt_bump
    raw_receipt[10:42] = pubkey_bytes(buyer)
    raw_receipt[42:74] = order_ref
    raw_receipt[74:106] = message[193:225]
    raw_receipt[106:138] = pubkey_bytes(settings.payments_mint)
    raw_receipt[138:146] = (100).to_bytes(8, "little")
    raw_receipt[146] = 3
    for index, line in enumerate(recipients):
        offset = 147 + index * 40
        raw_receipt[offset : offset + 32] = pubkey_bytes(line["wallet"])
        raw_receipt[offset + 32 : offset + 40] = line["amount"].to_bytes(8, "little")
    raw_receipt[267:271] = (7).to_bytes(4, "little")
    raw_receipt[271:279] = (500).to_bytes(8, "little", signed=True)
    raw_receipt[279:287] = (55).to_bytes(8, "little")
    order = SimpleNamespace(
        status="pending",
        signature=key(45),
        last_valid_block_height=100,
        buyer_wallet=buyer,
        authorization_signer=signer,
        authorization_message=message,
        authorization_signature=signature,
        payout_lines=recipients,
        order_reference_hash=order_ref,
        receipt_pda=receipt_pda,
        buyer_source_ata=buyer_source,
        mint=settings.payments_mint,
        decimals=6,
        gross_amount=(100).to_bytes(8, "little"),
        config_version=7,
        expires_at=1000,
    )
    tx = {
        "err": None,
        "slot": 55,
        "payer": buyer,
        "instructions": [
            {"program_id": ED25519_PROGRAM_ID, "data": ed_data, "accounts": []},
            purchase,
        ],
        "inner_instructions": transfers,
    }
    chain = FixtureChain(
        tx,
        RpcAccount(PROGRAM_ID, bytes(raw_receipt), 1_000_000),
    )
    return settings, order, chain


def test_finalized_purchase_and_receipt_match_entire_order(valid_fixture):
    settings, order, chain = valid_fixture
    result = verify_order(order, settings, chain)
    assert result == VerificationOutcome("paid", slot=55)


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        ("payer", "transaction_payer_mismatch"),
        ("amount", "transfer_amount_mismatch"),
        ("mint", "receipt_mint_mismatch"),
        ("recipient", "receipt_recipients_mismatch"),
        ("program", "purchase_instruction_count_mismatch"),
        ("pda", "receipt_pda_mismatch"),
        ("reference", "receipt_reference_mismatch"),
        ("token_program", "transfer_count_mismatch"),
        ("missing_recipient", "purchase_account_count_mismatch"),
        ("duplicate_recipient", "purchase_account_order_or_address_mismatch"),
        ("token_program_account", "purchase_account_order_or_address_mismatch"),
        ("extra_recipient", "purchase_account_order_or_address_mismatch"),
        ("stale_receipt", "receipt_timestamp_outside_quote"),
        ("malformed", "malformed_ed25519_instruction"),
    ],
)
def test_finalized_transaction_mismatch_is_rejected(valid_fixture, mutation, reason):
    settings, order, chain = valid_fixture
    if mutation == "payer":
        chain.tx["payer"] = key(90)
    elif mutation == "amount":
        chain.tx["inner_instructions"][0]["data"] = b"\x0c" + (44).to_bytes(8, "little") + b"\x06"
    elif mutation == "mint":
        raw = bytearray(chain.receipt.data)
        raw[106] ^= 1
        chain.receipt = RpcAccount(PROGRAM_ID, bytes(raw), 1)
    elif mutation == "recipient":
        raw = bytearray(chain.receipt.data)
        raw[147] ^= 1
        chain.receipt = RpcAccount(PROGRAM_ID, bytes(raw), 1)
    elif mutation == "program":
        chain.tx["instructions"][1]["program_id"] = key(91)
    elif mutation == "pda":
        order.receipt_pda = key(92)
    elif mutation == "reference":
        raw = bytearray(chain.receipt.data)
        raw[42] ^= 1
        chain.receipt = RpcAccount(PROGRAM_ID, bytes(raw), 1)
    elif mutation == "token_program":
        chain.tx["inner_instructions"][0]["program_id"] = key(93)
    elif mutation == "missing_recipient":
        chain.tx["instructions"][1]["accounts"].pop(6)
    elif mutation == "duplicate_recipient":
        chain.tx["instructions"][1]["accounts"][6] = chain.tx["instructions"][1]["accounts"][5]
    elif mutation == "token_program_account":
        chain.tx["instructions"][1]["accounts"][8] = key(94)
    elif mutation == "extra_recipient":
        order.payout_lines.append({"wallet": key(95), "amount": 1})
    elif mutation == "stale_receipt":
        raw = bytearray(chain.receipt.data)
        raw[271:279] = (1001).to_bytes(8, "little", signed=True)
        chain.receipt = RpcAccount(PROGRAM_ID, bytes(raw), 1)
    elif mutation == "malformed":
        chain.tx["instructions"][0]["data"] = b"\x01"
    outcome = verify_order(order, settings, chain)
    assert outcome.status == "rejected"
    assert outcome.reason == reason


def test_pending_finality_rpc_timeout_failed_and_expired_dropped_are_not_granted(valid_fixture):
    settings, order, chain = valid_fixture
    chain.status = {"confirmationStatus": "confirmed", "err": None}
    assert verify_order(order, settings, chain).status == "pending"
    chain.status = {"confirmationStatus": "confirmed", "err": "forked failure"}
    assert verify_order(order, settings, chain).status == "pending"
    chain.status = {"confirmationStatus": "finalized", "err": "failed"}
    failed = verify_order(order, settings, chain)
    assert (failed.status, failed.reason) == ("rejected", "transaction_failed")

    class TimeoutChain(FixtureChain):
        def get_signature_status(self, signature):
            from echoloom.payments.chain_adapter import ChainUnavailable

            raise ChainUnavailable("fixture timeout")

    assert verify_order(order, settings, TimeoutChain()).status == "pending"

    dropped = FixtureChain(status={})
    dropped.status = None
    dropped.height = order.last_valid_block_height + 1
    assert verify_order(order, settings, dropped).status == "expired"


def test_finality_setting_defaults_finalized_and_confirmed_is_explicit(valid_fixture):
    settings, order, chain = valid_fixture
    assert settings.payments_finality == "finalized"
    chain.status = {"confirmationStatus": "confirmed", "err": None}
    assert verify_order(order, settings, chain).status == "pending"
    settings.payments_finality = "confirmed"
    assert verify_order(order, settings, chain).status == "paid"


def test_genesis_mismatch_never_grants(valid_fixture):
    settings, order, _chain = valid_fixture

    class WrongGenesis(FixtureChain):
        def assert_cluster(self):
            from echoloom.payments.chain_adapter import WrongCluster

            raise WrongCluster("wrong genesis fixture")

    outcome = verify_order(order, settings, WrongGenesis())
    assert (outcome.status, outcome.reason) == ("rejected", "rpc_genesis_mismatch")


def test_database_failure_after_finalized_chain_is_reconciled_without_double_grant(
    tmp_path, valid_fixture
):
    settings, fixture_order, chain = valid_fixture
    engine = make_engine(f"sqlite:///{tmp_path / 'recovery.db'}")
    Base.metadata.create_all(engine)
    with sessions(engine)() as db:
        account = Account(username="recovery_buyer", password_hash="unused")
        scene = RehearsalScene(document={"demo": False, "nodes": {}, "versions": {}})
        db.add_all([account, scene])
        db.flush()
        order = PaymentOrder(
            id=bytes([8]) * 16,
            account_id=account.id,
            buyer_wallet=fixture_order.buyer_wallet,
            scene_id=scene.id,
            product_id="scene_sentences_40_v1",
            status="pending",
            mint=fixture_order.mint,
            decimals=6,
            gross_amount=fixture_order.gross_amount,
            payout_lines=fixture_order.payout_lines,
            listing_snapshot=[],
            scene_revision=1,
            config_version=fixture_order.config_version,
            signer_key_version="test",
            expires_at=fixture_order.expires_at,
            order_reference_hash=fixture_order.order_reference_hash,
            signature=fixture_order.signature,
            authorization_message=fixture_order.authorization_message,
            authorization_signature=fixture_order.authorization_signature,
            authorization_signer=fixture_order.authorization_signer,
            receipt_pda=fixture_order.receipt_pda,
            buyer_source_ata=fixture_order.buyer_source_ata,
            last_valid_block_height=fixture_order.last_valid_block_height,
            created_at=now(),
            updated_at=now(),
        )
        db.add(order)
        db.commit()
        order_id = order.id

        failed_once = {"value": False}

        def fail_first_commit(session):
            if not failed_once["value"]:
                failed_once["value"] = True
                raise IntegrityError("injected DB write failure", {}, RuntimeError())

        event.listen(db, "before_commit", fail_first_commit)
        with pytest.raises(HTTPException) as write_failure:
            verify_and_update(db, order, settings=settings, chain=chain)
        assert write_failure.value.status_code == 409
        assert db.get(PaymentOrder, order_id).status == "pending"
        assert db.scalar(select(SceneEntitlement.id)) is None

        event.remove(db, "before_commit", fail_first_commit)
        recovered = verify_and_update(
            db, db.get(PaymentOrder, order_id), settings=settings, chain=chain
        )
        assert recovered.status == "paid"
        assert db.query(SceneEntitlement).filter_by(order_id=order_id).count() == 1
    engine.dispose()
