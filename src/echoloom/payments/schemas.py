"""Strict HTTP schemas: clients supply identities/signatures, never terms."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WalletChallengeRequest(StrictRequest):
    purpose: Literal["buyer_bind", "creator_payout"]


class WalletChallengeResponse(BaseModel):
    challenge_id: UUID
    message: str
    expires_at: int


class WalletBindRequest(StrictRequest):
    challenge_id: UUID
    wallet: str = Field(min_length=32, max_length=64)
    signature: str = Field(min_length=80, max_length=100)


class WalletBindResponse(BaseModel):
    wallet: str
    kind: Literal["buyer", "creator_payout"]
    verified_at: str


class QuoteRequest(StrictRequest):
    scene_id: UUID


class PayoutLine(BaseModel):
    wallet: str
    amount: int


class QuoteResponse(BaseModel):
    order_id: UUID
    scene_id: UUID
    product_id: str
    buyer_wallet: str
    mint: str
    decimals: int
    gross_amount: int
    payout_lines: list[PayoutLine]
    expires_at: int
    status: Literal["quoted", "pending", "paid", "rejected", "expired"]


class SubmitRequest(StrictRequest):
    signature: str = Field(min_length=80, max_length=100)


class OrderResponse(QuoteResponse):
    signature: str | None = None
    slot: int | None = None
    verification_reason: str | None = None
    entitlement_granted: bool


class InstructionAccount(BaseModel):
    pubkey: str
    is_signer: bool
    is_writable: bool


class PlannedInstruction(BaseModel):
    program_id: str
    accounts: list[InstructionAccount]
    data_base64: str
    label: str


class PrepareResponse(BaseModel):
    order_id: UUID
    status: Literal["quoted"]
    setup_instructions: list[PlannedInstruction]
    purchase_instructions: list[PlannedInstruction]
    blockhash: str
    last_valid_block_height: int
    transaction_version: Literal["legacy_plan"] = "legacy_plan"
