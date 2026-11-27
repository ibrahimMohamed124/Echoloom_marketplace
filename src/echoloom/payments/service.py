"""Payment wallet proof, eligibility, immutable quote and order services."""

import base64
import hashlib
import secrets
import struct
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..companion_models import Account
from ..config import Settings
from ..db import RehearsalScene, now, uid
from ..marketplace_models import CharacterListing, ListingRevision, MarketplaceCreator
from ..scene_access_models import SceneEntitlement
from .codec import associated_token_address, b58decode, b58encode, pubkey_bytes
from .entitlement import grant_paid_order
from .models import AccountWallet, PaymentOrder, WalletChallenge
from .quote import (
    TOKEN_PROGRAM_ID,
    aggregate_payouts,
    derive_config_pda,
    derive_receipt_pda,
    order_reference_hash,
)
from .signer import (
    MarketplaceConfigSnapshot,
    SigningUnavailable,
    sign_order,
)
from .txsize import MAX_TRANSACTION_BYTES, legacy_transaction_size
from .verifier import VerificationOutcome, verify_order

DEVNET_GENESIS_HASH = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"


def encode_u64(value: int) -> bytes:
    if not 0 <= value <= 2**64 - 1:
        raise ValueError("Value must fit in u64.")
    return value.to_bytes(8, "little")


def decode_u64(value: bytes | None) -> int | None:
    return int.from_bytes(value, "little") if value is not None else None


def payment_configured(settings: Settings) -> bool:
    if not settings.payments_enabled:
        return False
    if (
        settings.payments_cluster != "devnet"
        or settings.payments_expected_genesis_hash != DEVNET_GENESIS_HASH
        or not settings.payments_rpc_url.startswith("https://")
        or settings.payments_mint_decimals != 6
        or settings.payments_token_program != TOKEN_PROGRAM_ID
        or not settings.payments_program_id
        or not settings.payments_mint
        or not settings.payments_treasury_wallet
        or len(settings.payments_deployment_domain_hash) != 64
    ):
        return False
    try:
        pubkey_bytes(settings.payments_program_id)
        pubkey_bytes(settings.payments_mint)
        pubkey_bytes(settings.payments_treasury_wallet)
        domain_hash = bytes.fromhex(settings.payments_deployment_domain_hash)
        if len(domain_hash) != 32:
            return False
        from .signer import load_private_key

        load_private_key(settings)
    except (ValueError, TypeError, SigningUnavailable, OSError):
        return False
    return True


def require_payment_configuration(settings: Settings) -> None:
    if not payment_configured(settings):
        raise HTTPException(503, "Wallet checkout is not configured.")


def verify_wallet_signature(wallet: str, signature: str, message: str) -> None:
    try:
        public_key = pubkey_bytes(wallet)
        signature_bytes = b58decode(signature)
        if len(signature_bytes) != 64 or b58encode(signature_bytes) != signature:
            raise ValueError("Signature encoding is invalid.")
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            signature_bytes, message.encode("utf-8")
        )
    except (ValueError, InvalidSignature) as exc:
        raise HTTPException(422, "Wallet signature is invalid.") from exc


def challenge_message(challenge: WalletChallenge) -> str:
    expiry = datetime.fromtimestamp(challenge.expires_at, UTC).isoformat()
    return (
        "Echoloom Marketplace wallet verification\n"
        f"Domain: {challenge.domain}\n"
        f"Origin: {challenge.origin}\n"
        f"Purpose: {challenge.purpose}\n"
        f"Nonce: {challenge.nonce}\n"
        f"Expires: {expiry}\n"
        "Sign this message only to verify this wallet for this account."
    )


def create_wallet_challenge(
    db: Session, *, account_id: str, purpose: str, settings: Settings
) -> WalletChallenge:
    if purpose not in ("buyer_bind", "creator_payout"):
        raise HTTPException(422, "Unsupported wallet challenge purpose.")
    if db.get(Account, account_id) is None:
        raise HTTPException(401, "Authentication required.")
    domain = settings.app_origin.split("://", 1)[-1].split("/", 1)[0]
    issued = int(time.time())
    challenge = WalletChallenge(
        id=uid(),
        account_id=account_id,
        purpose=purpose,
        nonce=secrets.token_urlsafe(32),
        domain=domain,
        origin=settings.app_origin.rstrip("/"),
        issued_at=issued,
        expires_at=issued + 300,
    )
    db.add(challenge)
    db.commit()
    db.refresh(challenge)
    return challenge


def bind_wallet(
    db: Session,
    *,
    challenge_id: UUID,
    account_id: str,
    wallet: str,
    signature: str,
) -> AccountWallet:
    challenge = db.get(WalletChallenge, str(challenge_id))
    now_unix = int(time.time())
    if (
        challenge is None
        or challenge.account_id != account_id
        or challenge.consumed_at is not None
        or challenge.expires_at <= now_unix
    ):
        raise HTTPException(409, "Wallet challenge is expired, consumed, or unavailable.")
    try:
        pubkey_bytes(wallet)
    except ValueError as exc:
        raise HTTPException(422, "Wallet address is invalid.") from exc
    verify_wallet_signature(wallet, signature, challenge_message(challenge))

    consumed = db.execute(
        update(WalletChallenge)
        .where(
            WalletChallenge.id == challenge.id,
            WalletChallenge.account_id == account_id,
            WalletChallenge.consumed_at.is_(None),
            WalletChallenge.expires_at > now_unix,
        )
        .values(consumed_at=now_unix)
    )
    if consumed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Wallet challenge was already consumed.")

    kind = "buyer" if challenge.purpose == "buyer_bind" else "creator_payout"
    binding = db.scalar(
        select(AccountWallet).where(
            AccountWallet.account_id == account_id, AccountWallet.kind == kind
        )
    )
    if binding is None:
        binding = AccountWallet(
            account_id=account_id,
            wallet=wallet,
            kind=kind,
            verified_at=now().replace("+00:00", "Z"),
        )
        db.add(binding)
    else:
        binding.wallet = wallet
        binding.verified_at = now().replace("+00:00", "Z")
    try:
        db.flush()
        if kind == "creator_payout":
            _snapshot_new_creator_wallet(db, account_id=account_id, wallet=wallet)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Wallet is already bound to another account.") from exc
    db.refresh(binding)
    return binding


def _snapshot_new_creator_wallet(db: Session, *, account_id: str, wallet: str) -> None:
    creator = db.scalar(
        select(MarketplaceCreator).where(MarketplaceCreator.account_id == account_id)
    )
    if creator is None:
        return
    listings = list(
        db.scalars(
            select(CharacterListing).where(
                CharacterListing.creator_id == creator.id,
                CharacterListing.status == "published",
            )
        )
    )
    for listing in listings:
        previous = db.scalar(
            select(ListingRevision).where(
                ListingRevision.listing_id == listing.id,
                ListingRevision.revision == listing.latest_revision,
            )
        )
        if previous is None or previous.payout_wallet_address == wallet:
            if previous is not None and previous.payout_wallet_address == wallet:
                listing.monetization_enabled = True
            continue
        next_revision = listing.latest_revision + 1
        db.add(
            ListingRevision(
                listing_id=listing.id,
                revision=next_revision,
                profile_revision_id=previous.profile_revision_id,
                character_version=previous.character_version,
                portrait_id=previous.portrait_id,
                public_data=previous.public_data,
                payout_wallet_address=wallet,
                rights_basis=previous.rights_basis,
                rights_confirmed_at=previous.rights_confirmed_at,
            )
        )
        listing.latest_revision = next_revision
        listing.monetization_enabled = True
        listing.updated_at = now()


def buyer_wallet_for(db: Session, account_id: str) -> AccountWallet:
    wallet = db.scalar(
        select(AccountWallet).where(
            AccountWallet.account_id == account_id,
            AccountWallet.kind == "buyer",
        )
    )
    if wallet is None or not wallet.verified_at:
        raise HTTPException(409, "Bind and verify a buyer wallet first.")
    return wallet


def _resolve_scene_payouts(db: Session, scene: RehearsalScene, account_id: str):
    document = scene.document
    if document.get("demo"):
        raise HTTPException(409, "Demo scenes are not eligible for paid checkout.")
    cast = document.get("cast", [])
    if len(cast) != 2 or any(not actor.get("source_listing_id") for actor in cast):
        raise HTTPException(409, "Paid checkout requires two eligible Marketplace creators.")

    snapshots = []
    payout_wallets = []
    for actor in cast:
        listing_id = actor.get("source_listing_id")
        revision_number = actor.get("source_listing_revision")
        listing = db.get(CharacterListing, listing_id)
        if (
            listing is None
            or listing.status != "published"
            or not listing.monetization_enabled
            or not isinstance(revision_number, int)
        ):
            raise HTTPException(409, "Scene listing is not currently eligible for paid checkout.")
        revision = db.scalar(
            select(ListingRevision).where(
                ListingRevision.listing_id == listing.id,
                ListingRevision.revision == revision_number,
            )
        )
        creator = db.get(MarketplaceCreator, listing.creator_id)
        if revision is None or creator is None or not creator.account_id:
            raise HTTPException(409, "Creator payout snapshot is unavailable.")
        if creator.account_id == account_id:
            raise HTTPException(409, "Creators cannot purchase their own scene.")
        wallet = revision.payout_wallet_address
        verified = db.scalar(
            select(AccountWallet).where(
                AccountWallet.account_id == creator.account_id,
                AccountWallet.kind == "creator_payout",
                AccountWallet.wallet == wallet,
                AccountWallet.verified_at.is_not(None),
            )
        ) if wallet else None
        if verified is None:
            raise HTTPException(409, "Both creators must have verified payout-wallet snapshots.")
        try:
            pubkey_bytes(wallet)
        except ValueError as exc:
            raise HTTPException(409, "Stored creator payout wallet is invalid.") from exc
        payout_wallets.append(wallet)
        snapshots.append(
            {
                "listing_id": listing.id,
                "character_id": listing.character_id,
                "creator_id": listing.creator_id,
                "listing_revision": revision.revision,
                "latest_revision_at_quote": listing.latest_revision,
                "monetization_enabled_at_quote": listing.monetization_enabled,
                "profile_revision_id": revision.profile_revision_id,
                "character_version": revision.character_version,
                "portrait_id": revision.portrait_id,
                "public_data": revision.public_data,
                "rights_basis": revision.rights_basis,
                "rights_confirmed_at": revision.rights_confirmed_at,
                "creator_account_id": creator.account_id,
                "payout_wallet": wallet,
                "listing_status": listing.status,
            }
        )
    return tuple(payout_wallets), snapshots


def create_quote(
    db: Session,
    *,
    account_id: str,
    scene_id: UUID,
    settings: Settings,
    chain,
) -> PaymentOrder:
    require_payment_configuration(settings)
    scene = db.get(RehearsalScene, str(scene_id))
    if scene is None or scene.owner_id != account_id:
        raise HTTPException(404, "Scene not found.")
    buyer_wallet = buyer_wallet_for(db, account_id)
    timestamp = int(time.time())
    db.execute(
        update(PaymentOrder)
        .where(
            PaymentOrder.account_id == account_id,
            PaymentOrder.scene_id == scene.id,
            PaymentOrder.buyer_wallet == buyer_wallet.wallet,
            PaymentOrder.status == "quoted",
            PaymentOrder.expires_at <= timestamp,
        )
        .values(
            status="expired",
            verification_reason="quote_expired_without_submission",
            updated_at=now(),
        )
    )
    existing = db.scalar(
        select(PaymentOrder)
        .where(
            PaymentOrder.account_id == account_id,
            PaymentOrder.scene_id == scene.id,
            PaymentOrder.buyer_wallet == buyer_wallet.wallet,
            PaymentOrder.status == "quoted",
            PaymentOrder.expires_at > timestamp,
        )
        .order_by(PaymentOrder.created_at.desc())
    )
    if existing is not None:
        return existing

    creator_wallets, listing_snapshot = _resolve_scene_payouts(db, scene, account_id)
    chain.assert_cluster()
    observed_mint_decimals = chain.get_mint_decimals(settings.payments_mint)
    if observed_mint_decimals != 6 or observed_mint_decimals != settings.payments_mint_decimals:
        raise HTTPException(503, "Configured payment mint must use six classic SPL decimals.")
    config = chain.get_marketplace_config()
    if not isinstance(config, MarketplaceConfigSnapshot):
        # Injectable adapters may return mapping fixtures.
        config = MarketplaceConfigSnapshot(**config)
    expected_domain = bytes.fromhex(settings.payments_deployment_domain_hash)
    if (
        config.paused
        or config.payment_mint != settings.payments_mint
        or config.token_program != TOKEN_PROGRAM_ID
        or config.platform_treasury_owner != settings.payments_treasury_wallet
        or config.deployment_domain_hash != expected_domain
    ):
        raise HTTPException(503, "Marketplace configuration does not match backend settings.")

    try:
        lines = aggregate_payouts(
            settings.payments_quote_price_minor,
            creator_wallets,
            settings.payments_treasury_wallet,
            buyer_wallet.wallet,
            settings.payments_creator_a_percent,
            settings.payments_creator_b_percent,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    order_uuid = uuid4()
    reference = order_reference_hash(order_uuid.bytes)
    receipt_pda, _ = derive_receipt_pda(settings.payments_program_id, reference)
    order = PaymentOrder(
        id=order_uuid.bytes,
        account_id=account_id,
        buyer_wallet=buyer_wallet.wallet,
        scene_id=scene.id,
        product_id=settings.payments_product_identifier,
        status="quoted",
        mint=settings.payments_mint,
        decimals=observed_mint_decimals,
        gross_amount=encode_u64(settings.payments_quote_price_minor),
        payout_lines=lines,
        listing_snapshot=listing_snapshot,
        scene_revision=scene.revision,
        config_version=config.config_version,
        signer_key_version=settings.payments_signer_key_version,
        expires_at=int(time.time()) + settings.payments_quote_ttl_seconds,
        order_reference_hash=reference,
        authorization_message=bytes(462),
        authorization_signature=bytes(64),
        authorization_signer=config.authorization_signer,
        receipt_pda=receipt_pda,
        buyer_source_ata=associated_token_address(
            buyer_wallet.wallet, settings.payments_mint, TOKEN_PROGRAM_ID
        ),
        created_at=now(),
        updated_at=now(),
    )
    message, signature, signer = sign_order(order, settings, config)
    order.authorization_message = message
    order.authorization_signature = signature
    order.authorization_signer = signer
    try:
        db.add(order)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # A concurrent identical quote may have won the reference/scene race.
        winner = db.scalar(
            select(PaymentOrder).where(
                PaymentOrder.account_id == account_id,
                PaymentOrder.scene_id == scene.id,
                PaymentOrder.buyer_wallet == buyer_wallet.wallet,
                PaymentOrder.status == "quoted",
                PaymentOrder.expires_at > int(time.time()),
            )
        )
        if winner is not None:
            return winner
        raise HTTPException(409, "Could not persist payment quote; retry.") from exc
    db.refresh(order)
    return order


def order_view(db: Session, order: PaymentOrder) -> dict:
    if order.status == "quoted" and order.expires_at <= int(time.time()):
        order.status = "expired"
        order.updated_at = now()
        db.commit()
    grant = db.scalar(
        select(SceneEntitlement.id).where(SceneEntitlement.order_id == order.id)
    )
    return {
        "order_id": str(UUID(bytes=order.id)),
        "scene_id": order.scene_id,
        "product_id": order.product_id,
        "buyer_wallet": order.buyer_wallet,
        "mint": order.mint,
        "decimals": order.decimals,
        "gross_amount": decode_u64(order.gross_amount),
        "payout_lines": order.payout_lines,
        "expires_at": order.expires_at,
        "status": order.status,
        "signature": order.signature,
        "slot": decode_u64(order.slot),
        "verification_reason": order.verification_reason,
        "entitlement_granted": grant is not None,
    }


def _instruction(program_id: str, accounts: list[dict], data: bytes, label: str) -> dict:
    return {
        "program_id": program_id,
        "accounts": accounts,
        "data_base64": base64.b64encode(data).decode("ascii"),
        "label": label,
    }


def _token_account_matches(account: dict | None, *, owner: str, mint: str) -> bool:
    return bool(
        account
        and account.get("program_owner") == TOKEN_PROGRAM_ID
        and account.get("token_owner") == owner
        and account.get("mint") == mint
        and account.get("state") != "frozen"
    )


def prepare_order(db: Session, order: PaymentOrder, *, settings: Settings, chain) -> dict:
    require_payment_configuration(settings)
    current = int(time.time())
    if order.status != "quoted":
        raise HTTPException(409, "Only a quoted order can be prepared.")
    if order.expires_at <= current:
        order.status = "expired"
        order.updated_at = now()
        db.commit()
        raise HTTPException(409, "Quote expired; request a new quote.")

    chain.assert_cluster()
    if chain.get_mint_decimals(order.mint) != 6:
        raise HTTPException(503, "Payment mint decimals do not match the six-decimal quote.")
    config = chain.get_marketplace_config()
    if not isinstance(config, MarketplaceConfigSnapshot):
        config = MarketplaceConfigSnapshot(**config)
    if config.paused:
        raise HTTPException(409, "Marketplace is paused.")
    if config.config_version != order.config_version:
        raise HTTPException(409, "Quote config version is stale; request a new quote.")
    if (
        config.authorization_signer != order.authorization_signer
        or config.payment_mint != order.mint
        or config.token_program != settings.payments_token_program
        or config.platform_treasury_owner != settings.payments_treasury_wallet
    ):
        raise HTTPException(409, "Marketplace configuration changed after quoting.")

    source = associated_token_address(order.buyer_wallet, order.mint, TOKEN_PROGRAM_ID)
    source_info = chain.get_token_account(source)
    setup = []
    ata_program = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
    system_program = "11111111111111111111111111111111"

    def add_create_ata(owner: str, address: str, label: str) -> None:
        setup.append(
            _instruction(
                ata_program,
                [
                    {"pubkey": order.buyer_wallet, "is_signer": True, "is_writable": True},
                    {"pubkey": address, "is_signer": False, "is_writable": True},
                    {"pubkey": owner, "is_signer": False, "is_writable": False},
                    {"pubkey": order.mint, "is_signer": False, "is_writable": False},
                    {"pubkey": system_program, "is_signer": False, "is_writable": False},
                    {"pubkey": TOKEN_PROGRAM_ID, "is_signer": False, "is_writable": False},
                ],
                b"\x01",  # Associated Token Program CreateIdempotent.
                label,
            )
        )

    if source_info is None:
        add_create_ata(order.buyer_wallet, source, "create_buyer_source_ata")
    elif not _token_account_matches(source_info, owner=order.buyer_wallet, mint=order.mint):
        raise HTTPException(409, "Buyer source ATA has wrong owner, mint, token program, or state.")

    recipient_addresses = []
    for line in order.payout_lines:
        address = associated_token_address(line["wallet"], order.mint, TOKEN_PROGRAM_ID)
        account = chain.get_token_account(address)
        if account is None:
            add_create_ata(line["wallet"], address, "create_recipient_ata")
        elif not _token_account_matches(account, owner=line["wallet"], mint=order.mint):
            raise HTTPException(409, "Recipient ATA has wrong owner, mint, token program, or state.")
        recipient_addresses.append(address)

    recipient_slots = [
        {"pubkey": recipient_addresses[index], "is_signer": False, "is_writable": True}
        if index < len(recipient_addresses)
        else {"pubkey": source, "is_signer": False, "is_writable": True}
        for index in range(3)
    ]
    message = order.authorization_message
    signer_key = pubkey_bytes(order.authorization_signer)
    ed25519_header = b"".join(
        (
            b"\x01\x00",
            struct.pack("<H", 48),
            struct.pack("<H", 0xFFFF),
            struct.pack("<H", 16),
            struct.pack("<H", 0xFFFF),
            struct.pack("<H", 112),
            struct.pack("<H", len(message)),
            struct.pack("<H", 0xFFFF),
        )
    )
    ed_data = ed25519_header + signer_key + order.authorization_signature + message
    if len(ed_data) != 574:
        raise HTTPException(500, "Stored Ed25519 instruction layout is invalid.")
    ed_instruction = _instruction(
        "Ed25519SigVerify111111111111111111111111111",
        [],
        ed_data,
        "verify_purchase_authorization",
    )
    purchase_accounts = [
        {"pubkey": order.buyer_wallet, "is_signer": True, "is_writable": True},
        {"pubkey": derive_config_pda(settings.payments_program_id)[0], "is_signer": False, "is_writable": False},
        {"pubkey": order.receipt_pda, "is_signer": False, "is_writable": True},
        {"pubkey": order.mint, "is_signer": False, "is_writable": False},
        {"pubkey": source, "is_signer": False, "is_writable": True},
        *recipient_slots,
        {"pubkey": TOKEN_PROGRAM_ID, "is_signer": False, "is_writable": False},
        {"pubkey": system_program, "is_signer": False, "is_writable": False},
        {"pubkey": "Sysvar1nstructions1111111111111111111111111", "is_signer": False, "is_writable": False},
        {"pubkey": "SysvarC1ock11111111111111111111111111111111", "is_signer": False, "is_writable": False},
    ]
    purchase_data = hashlib.sha256(b"global:purchase").digest()[:8]
    purchase_instruction = _instruction(
        settings.payments_program_id,
        purchase_accounts,
        purchase_data,
        "purchase",
    )
    for label, planned in (
        ("setup", setup),
        ("purchase", [ed_instruction, purchase_instruction]),
    ):
        if planned and legacy_transaction_size(planned, order.buyer_wallet) > MAX_TRANSACTION_BYTES:
            raise HTTPException(
                500, f"Planned {label} transaction exceeds Solana's 1232-byte packet limit."
            )
    blockhash, last_valid = chain.get_latest_blockhash()
    order.buyer_source_ata = source
    order.last_valid_block_height = last_valid
    order.updated_at = now()
    db.commit()
    return {
        "order_id": str(UUID(bytes=order.id)),
        "status": order.status,
        "setup_instructions": setup,
        "purchase_instructions": [ed_instruction, purchase_instruction],
        "blockhash": blockhash,
        "last_valid_block_height": last_valid,
    }


def _apply_verification(db: Session, order: PaymentOrder, outcome: VerificationOutcome) -> PaymentOrder:
    try:
        if outcome.status == "paid":
            order.status = "paid"
            order.slot = encode_u64(outcome.slot) if outcome.slot is not None else None
            order.verification_reason = None
            order.updated_at = now()
            grant_paid_order(db, order)
        elif outcome.status in ("pending", "rejected", "expired"):
            order.status = outcome.status
            order.verification_reason = outcome.reason
            order.updated_at = now()
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        current = db.get(PaymentOrder, order.id)
        granted = db.scalar(
            select(SceneEntitlement.id).where(SceneEntitlement.order_id == order.id)
        )
        if granted is not None and current is not None:
            current.status = "paid"
            current.verification_reason = None
            current.updated_at = now()
            db.commit()
            return current
        raise HTTPException(409, "Order was concurrently processed; reconcile its status.") from exc
    db.refresh(order)
    return order


def verify_and_update(db: Session, order: PaymentOrder, *, settings: Settings, chain) -> PaymentOrder:
    if order.status == "paid":
        return order
    outcome = verify_order(order, settings, chain)
    return _apply_verification(db, order, outcome)


def submit_order_signature(
    db: Session,
    *,
    order: PaymentOrder,
    account_id: str,
    signature: str,
    settings: Settings,
    chain,
) -> PaymentOrder:
    if order.account_id != account_id:
        raise HTTPException(404, "Order not found.")
    try:
        raw_signature = b58decode(signature)
        if len(raw_signature) != 64 or b58encode(raw_signature) != signature:
            raise ValueError("Invalid signature length or encoding.")
    except ValueError as exc:
        raise HTTPException(422, "Transaction signature is invalid.") from exc
    if order.signature is not None and order.signature != signature:
        raise HTTPException(409, "A different transaction signature is already associated with this order.")
    if order.status == "paid":
        return order
    # The program enforces the authorization expiry when the transaction runs,
    # and the verifier rejects receipts created after the quote expiry. A
    # client may therefore report an already-sent transaction slightly after
    # the quote lapsed (wallet delay, reload); the chain, not this clock,
    # decides whether it paid. After the grace window nothing is accepted.
    reporting_deadline = order.expires_at + settings.payments_submit_grace_seconds
    if order.status == "rejected" or (
        order.status == "expired"
        and (order.signature is not None or reporting_deadline <= int(time.time()))
    ):
        raise HTTPException(409, "Order cannot accept another transaction signature.")
    if order.signature is None and reporting_deadline <= int(time.time()):
        order.status = "expired"
        order.verification_reason = "quote_expired_before_submission"
        order.updated_at = now()
        db.commit()
        raise HTTPException(409, "Quote expired; request a new quote.")
    if order.signature is None:
        order.signature = signature
    order.status = "pending"
    order.verification_reason = None
    order.updated_at = now()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Transaction signature has already been submitted.") from exc
    db.refresh(order)
    return verify_and_update(db, order, settings=settings, chain=chain)


def reconcile_pending(db: Session, *, settings: Settings, chain, limit: int = 100) -> dict:
    orders = list(
        db.scalars(
            select(PaymentOrder)
            .where(PaymentOrder.status == "pending", PaymentOrder.signature.is_not(None))
            .order_by(PaymentOrder.updated_at)
            .limit(limit)
        )
    )
    counts = {"checked": 0, "paid": 0, "pending": 0, "rejected": 0, "expired": 0}
    for order in orders:
        current = verify_and_update(db, order, settings=settings, chain=chain)
        counts["checked"] += 1
        counts[current.status] += 1
    expired_quotes = list(
        db.scalars(
            select(PaymentOrder)
            .where(PaymentOrder.status == "quoted", PaymentOrder.expires_at <= int(time.time()))
            .limit(max(0, limit - len(orders)))
        )
    )
    for order in expired_quotes:
        order.status = "expired"
        order.verification_reason = "quote_expired_without_submission"
        order.updated_at = now()
        counts["expired"] += 1
    if expired_quotes:
        db.commit()
    return counts
