"""Authenticated HTTP endpoints for signed wallet proofs and order lifecycle."""

import hmac
import threading
import time
from collections import defaultdict, deque
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request

from ..config import Settings
from .chain_adapter import RpcChainAdapter
from .models import PaymentOrder
from .schemas import (
    OrderResponse,
    PrepareResponse,
    QuoteRequest,
    QuoteResponse,
    SubmitRequest,
    WalletBindRequest,
    WalletBindResponse,
    WalletChallengeRequest,
    WalletChallengeResponse,
)
from .service import (
    bind_wallet,
    create_quote,
    create_wallet_challenge,
    order_view,
    payment_configured,
    prepare_order,
    reconcile_pending,
    require_payment_configuration,
    submit_order_signature,
    verify_and_update,
)


class _RateLimiter:
    def __init__(self):
        self.guard = threading.Lock()
        self.calls = defaultdict(deque)

    def check(self, key: str, *, maximum: int, window: int) -> None:
        now = time.monotonic()
        with self.guard:
            recent = self.calls[key]
            while recent and recent[0] <= now - window:
                recent.popleft()
            if len(recent) >= maximum:
                raise HTTPException(429, "Too many payment requests. Please wait and retry.")
            recent.append(now)


def register_payments(app: FastAPI, factory, settings: Settings) -> None:
    limiter = _RateLimiter()
    app.state.payments_chain_adapter = getattr(app.state, "payments_chain_adapter", None)

    def chain_for(request: Request):
        adapter = request.app.state.payments_chain_adapter
        if adapter is None:
            adapter = RpcChainAdapter(settings)
            request.app.state.payments_chain_adapter = adapter
        return adapter

    def account_id(request: Request) -> str:
        value = getattr(request.state, "user_id", None)
        if not value:
            raise HTTPException(401, "Authentication required.")
        return value

    def require_login(request: Request) -> None:
        # Runs as a dependency, so a 401 is raised before FastAPI reports
        # body/path validation errors (422) for unauthenticated callers.
        account_id(request)

    def load_order(db, order_id: UUID, owner: str) -> PaymentOrder:
        order = db.get(PaymentOrder, order_id.bytes)
        if order is None or order.account_id != owner:
            raise HTTPException(404, "Order not found.")
        return order

    @app.post(
        "/api/payments/wallet/challenge",
        response_model=WalletChallengeResponse,
        dependencies=[Depends(require_login)],
    )
    def wallet_challenge(body: WalletChallengeRequest, request: Request):
        owner = account_id(request)
        address = request.client.host if request.client else "local"
        limiter.check(f"challenge:{owner}:{address}", maximum=10, window=300)
        with factory() as db:
            challenge = create_wallet_challenge(
                db, account_id=owner, purpose=body.purpose, settings=settings
            )
            from .service import challenge_message

            return {
                "challenge_id": challenge.id,
                "message": challenge_message(challenge),
                "expires_at": challenge.expires_at,
            }

    @app.post(
        "/api/payments/wallet/bind",
        response_model=WalletBindResponse,
        dependencies=[Depends(require_login)],
    )
    def wallet_bind(body: WalletBindRequest, request: Request):
        owner = account_id(request)
        address = request.client.host if request.client else "local"
        limiter.check(f"bind:{owner}:{address}", maximum=10, window=300)
        with factory() as db:
            binding = bind_wallet(
                db,
                challenge_id=body.challenge_id,
                account_id=owner,
                wallet=body.wallet,
                signature=body.signature,
            )
            return {
                "wallet": binding.wallet,
                "kind": binding.kind,
                "verified_at": binding.verified_at,
            }

    @app.post(
        "/api/payments/quotes",
        response_model=QuoteResponse,
        status_code=201,
        dependencies=[Depends(require_login)],
    )
    def quote(body: QuoteRequest, request: Request):
        owner = account_id(request)
        limiter.check(f"quote:{owner}", maximum=10, window=60)
        require_payment_configuration(settings)
        with factory() as db:
            order = create_quote(
                db,
                account_id=owner,
                scene_id=body.scene_id,
                settings=settings,
                chain=chain_for(request),
            )
            return order_view(db, order)

    @app.post(
        "/api/payments/orders/{order_id}/prepare",
        response_model=PrepareResponse,
        dependencies=[Depends(require_login)],
    )
    def prepare(order_id: UUID, request: Request):
        owner = account_id(request)
        limiter.check(f"prepare:{owner}", maximum=20, window=60)
        require_payment_configuration(settings)
        with factory() as db:
            order = load_order(db, order_id, owner)
            return prepare_order(
                db, order, settings=settings, chain=chain_for(request)
            )

    @app.post(
        "/api/payments/orders/{order_id}/submit",
        response_model=OrderResponse,
        dependencies=[Depends(require_login)],
    )
    def submit(order_id: UUID, body: SubmitRequest, request: Request):
        owner = account_id(request)
        limiter.check(f"submit:{owner}", maximum=20, window=60)
        require_payment_configuration(settings)
        with factory() as db:
            order = load_order(db, order_id, owner)
            order = submit_order_signature(
                db,
                order=order,
                account_id=owner,
                signature=body.signature,
                settings=settings,
                chain=chain_for(request),
            )
            return order_view(db, order)

    @app.get(
        "/api/payments/orders/{order_id}",
        response_model=OrderResponse,
        dependencies=[Depends(require_login)],
    )
    def read_order(order_id: UUID, request: Request):
        owner = account_id(request)
        with factory() as db:
            order = load_order(db, order_id, owner)
            if order.status == "pending" and payment_configured(settings):
                order = verify_and_update(
                    db, order, settings=settings, chain=chain_for(request)
                )
            return order_view(db, order)

    @app.post("/api/payments/reconcile")
    def reconcile(request: Request):
        secret = settings.payments_reconciliation_token.get_secret_value()
        if not secret:
            raise HTTPException(404, "Reconciliation endpoint is not configured.")
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {secret}"
        if not hmac.compare_digest(supplied, expected):
            raise HTTPException(403, "Reconciliation authorization failed.")
        address = request.client.host if request.client else "local"
        limiter.check(f"reconcile:{address}", maximum=4, window=60)
        require_payment_configuration(settings)
        with factory() as db:
            return reconcile_pending(
                db, settings=settings, chain=chain_for(request), limit=100
            )
