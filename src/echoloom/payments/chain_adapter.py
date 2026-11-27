"""Thin typed JSON-RPC adapter; avoids a second Solana SDK dependency."""

import base64
import hashlib
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from ..config import Settings
from .codec import b58decode, b58encode
from .quote import TOKEN_PROGRAM_ID, derive_config_pda
from .signer import MarketplaceConfigSnapshot


class ChainUnavailable(RuntimeError):
    pass


class WrongCluster(ChainUnavailable):
    pass


@dataclass(frozen=True)
class RpcAccount:
    owner: str
    data: bytes
    lamports: int


class RpcChainAdapter:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        parsed = urlparse(settings.payments_rpc_url)
        if parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost"):
            raise ChainUnavailable("Solana RPC must use HTTPS outside loopback.")
        self.settings = settings
        self.client = client or httpx.Client(timeout=settings.payments_rpc_timeout_seconds)
        self._request_id = 0

    def close(self) -> None:
        self.client.close()

    def rpc(self, method: str, params: list | None = None) -> Any:
        self._request_id += 1
        try:
            response = self.client.post(
                self.settings.payments_rpc_url,
                json={"jsonrpc": "2.0", "id": self._request_id, "method": method, "params": params or []},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ChainUnavailable(f"Solana RPC request {method} failed.") from exc
        if payload.get("error"):
            raise ChainUnavailable(f"Solana RPC request {method} returned an error.")
        return payload.get("result")

    def get_genesis_hash(self) -> str:
        result = self.rpc("getGenesisHash")
        if not isinstance(result, str):
            raise ChainUnavailable("RPC omitted genesis hash.")
        return result

    def assert_cluster(self) -> str:
        genesis = self.get_genesis_hash()
        if genesis != self.settings.payments_expected_genesis_hash:
            raise WrongCluster("RPC genesis hash does not match configured cluster.")
        return genesis

    def get_account(
        self,
        address: str,
        *,
        encoding: str = "base64",
        commitment: str = "finalized",
    ) -> RpcAccount | None:
        result = self.rpc(
            "getAccountInfo",
            [address, {"encoding": encoding, "commitment": commitment}],
        )
        value = (result or {}).get("value")
        if value is None:
            return None
        raw = value.get("data")
        if encoding == "base64":
            try:
                data = base64.b64decode(raw[0], validate=True)
            except (TypeError, ValueError, IndexError) as exc:
                raise ChainUnavailable("RPC returned malformed account data.") from exc
        elif encoding == "jsonParsed":
            data = raw
        else:
            raise ValueError("Unsupported account encoding.")
        return RpcAccount(value.get("owner", ""), data, int(value.get("lamports", 0)))

    def get_marketplace_config(self) -> MarketplaceConfigSnapshot:
        address, _ = derive_config_pda(self.settings.payments_program_id)
        account = self.get_account(address)
        if account is None or account.owner != self.settings.payments_program_id:
            raise ChainUnavailable("MarketplaceConfig is missing or has the wrong owner.")
        data = account.data
        expected_disc = hashlib.sha256(b"account:MarketplaceConfig").digest()[:8]
        if len(data) != 239 or data[:8] != expected_disc or data[8] != 1:
            raise ChainUnavailable("MarketplaceConfig has an invalid layout or discriminator.")
        if data[238] not in (0, 1):
            raise ChainUnavailable("MarketplaceConfig paused flag is malformed.")
        return MarketplaceConfigSnapshot(
            config_version=int.from_bytes(data[234:238], "little"),
            authorization_signer=b58encode(data[74:106]),
            payment_mint=b58encode(data[106:138]),
            token_program=b58encode(data[138:170]),
            platform_treasury_owner=b58encode(data[170:202]),
            deployment_domain_hash=data[202:234],
            paused=data[238] != 0,
        )

    def get_mint_decimals(self, mint: str) -> int:
        result = self.rpc("getAccountInfo", [mint, {"encoding": "jsonParsed", "commitment": "finalized"}])
        value = (result or {}).get("value")
        if value is None or value.get("owner") != TOKEN_PROGRAM_ID:
            raise ChainUnavailable("Payment mint is absent or not owned by the classic SPL Token Program.")
        try:
            if value["data"]["parsed"].get("type") != "mint":
                raise ValueError("account is not a mint")
            return int(value["data"]["parsed"]["info"]["decimals"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ChainUnavailable("RPC returned malformed mint metadata.") from exc

    def get_token_account(self, address: str) -> dict | None:
        result = self.rpc("getAccountInfo", [address, {"encoding": "jsonParsed", "commitment": "finalized"}])
        value = (result or {}).get("value")
        if value is None:
            return None
        try:
            parsed = value["data"]["parsed"]
            if parsed.get("type") != "account":
                raise ValueError("account is not a token account")
            return {
                "program_owner": value["owner"],
                "token_owner": parsed["info"]["owner"],
                "mint": parsed["info"]["mint"],
                "state": parsed["info"].get("state"),
            }
        except (KeyError, TypeError) as exc:
            raise ChainUnavailable("RPC returned malformed token account metadata.") from exc

    def get_latest_blockhash(self) -> tuple[str, int]:
        result = self.rpc("getLatestBlockhash", [{"commitment": "finalized"}])
        value = (result or {}).get("value", {})
        try:
            return value["blockhash"], int(value["lastValidBlockHeight"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ChainUnavailable("RPC omitted a valid blockhash window.") from exc

    def get_block_height(self) -> int:
        return int(self.rpc("getBlockHeight", [{"commitment": "finalized"}]))

    def get_signature_status(self, signature: str) -> dict | None:
        result = self.rpc("getSignatureStatuses", [[signature], {"searchTransactionHistory": True}])
        values = (result or {}).get("value", [])
        return values[0] if values else None

    def get_transaction(
        self, signature: str, *, commitment: str = "finalized"
    ) -> dict | None:
        raw = self.rpc(
            "getTransaction",
            [signature, {"encoding": "json", "commitment": commitment, "maxSupportedTransactionVersion": 0}],
        )
        if raw is None:
            return None
        try:
            transaction = raw["transaction"]
            message = transaction["message"]
            keys = [entry if isinstance(entry, str) else entry["pubkey"] for entry in message["accountKeys"]]

            def normalized(ix: dict, *, inner: bool = False) -> dict:
                program_id = keys[int(ix["programIdIndex"])]
                return {
                    "program_id": program_id,
                    "accounts": [keys[int(index)] for index in ix.get("accounts", [])],
                    "data": b58decode(ix.get("data", "")),
                    "inner": inner,
                }

            instructions = [normalized(ix) for ix in message["instructions"]]
            inner = []
            for group in raw.get("meta", {}).get("innerInstructions", []):
                for ix in group.get("instructions", []):
                    inner.append({**normalized(ix, inner=True), "parent_index": int(group["index"])})
            header = message["header"]
            return {
                "slot": int(raw["slot"]),
                "err": raw.get("meta", {}).get("err"),
                "payer": keys[0],
                "account_keys": keys,
                "instructions": instructions,
                "inner_instructions": inner,
                "block_time": raw.get("blockTime"),
                "commitment": "finalized",
                "num_required_signatures": int(header["numRequiredSignatures"]),
            }
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise ChainUnavailable("RPC returned an unsupported or malformed transaction.") from exc

    def get_receipt(
        self, address: str, *, commitment: str = "finalized"
    ) -> RpcAccount | None:
        return self.get_account(address, commitment=commitment)
