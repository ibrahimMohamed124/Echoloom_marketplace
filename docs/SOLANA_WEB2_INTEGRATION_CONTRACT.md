# Echoloom Solana ↔ Web2 Integration Contract

**Status: Proposed interface only.** These endpoints, schemas and fixtures do not exist in the current application. No FastAPI or Next.js code is changed by this document. Product-dependent fields require approval; cluster, mint, price and paid product remain pending.

**Reference/tool retrieval date:** 2026-11-24. See technical references in ANCHOR_PROGRAM_SPEC.md.

## 1. Existing state and integration overview

Current Next.js clients call same-origin /api; FastAPI registers local account, creator, rehearsal and marketplace routes. Local session-cookie identity is prototype-only. Marketplace publication does not require a wallet and writes null payout snapshots. Scene access currently grants only the server-side 40-sentence preview; checkout is unavailable and no payment/receipt/entitlement endpoints exist.

Future flow: account binds wallet using signed nonce; FastAPI creates immutable quote/order snapshots; backend signs canonical fixed-byte authorization; frontend builds Ed25519 + Anchor transaction and buyer signs; Solana performs atomic token payouts and creates receipt; frontend sends signature to FastAPI; server verifies transaction, receipt, finality and quote; server grants approved entitlement once.

## 2. Component boundaries

| Layer | Future responsibility | Not responsible for |
| --- | --- | --- |
| Next.js | Wallet connect/disconnect and identity display; request challenge/quote; show immutable terms; build/request transaction; wallet sign/submit; submit signature; poll status/access | Price/payout authority, signature verification, paid flag, quota source of truth |
| FastAPI | Account↔wallet proof; product/listing eligibility; immutable quote/order and snapshots; authorization signing; RPC verifier; replay state; entitlement and reconciliation | Rust execution, browser key custody, client-supplied payment truth |
| Anchor | Validate auth, buyer, config/mint/program, recipients/sums/expiry; atomic TransferChecked CPIs; unique receipt | Catalog, identity, scenes, AI, SQL, quotas, entitlements |

**Transaction construction proposal:** Next.js uses IDL-derived Anchor TypeScript client to build purchase, plus standard Ed25519 verification instruction and optional idempotent ATA creates. Wallet signs/submits. FastAPI may return typed transaction plan or serialized unsigned transaction if that reduces client complexity; it must not hold buyer key. This avoids a second custom instruction codec and uses IDL account metas.

Current @anchor-lang/core client requires legacy @solana/web3.js v1 and legacy spl-token; it is not web3.js v2 compatible. Installed Node 24.10 meets documented Node >=20.18 floor. Existing web package has no Solana dependencies; Wallet Standard peer compatibility with React 19/Next 16 must be reviewed before install. Keep one transaction object family. Alternative: generate Kit-native client through Codama, adding codegen; not selected for MVP. No dependencies are added here.

## 3. API conventions

- Proposed base: /api/payments/v1; existing /api behavior unchanged.
- Cookie-auth mutations use same-origin/CSRF protections. Wallet signature proves key control, not unique identity.
- Token amounts are unsigned integer base units as JSON decimal strings to avoid JavaScript precision loss. IDs opaque; keys base58.
- Reject unknown fields. Derive account from authenticated session. Quotes immutable after creation.
- Mutations use idempotency key or stable object ID. Pending is not paid; paid means server verification reached agreed finality.
- All endpoints and response contracts are Proposed, not implemented.

## 4. Proposed endpoints

### 4.1 Create wallet challenge

| Property | Contract |
| --- | --- |
| Method/route | POST /api/payments/v1/wallet-challenges |
| Auth | Existing authenticated account |
| Request | { wallet_address: string, purpose: "bind" } |
| Response 201 | { challenge_id: uuid, wallet_address: base58, message: string, issued_at: RFC3339, expires_at: RFC3339 } |
| Validation | Canonical 32-byte pubkey; nonce bound to session account, wallet, purpose and exact origin; one use and short expiry |
| Errors | 401 unauthenticated; 422 malformed key/purpose; 409 challenge conflict/rate limit; 429 throttled |
| Idempotency | New nonce each successful request; never reuse |

Message deterministically includes Echoloom domain/origin, purpose, challenge, wallet, issued/expiry and nonce. It is not payment authorization. Exact message encoding/anti-phishing UI require technical approval.

### 4.2 Verify wallet signature / bind

| Property | Contract |
| --- | --- |
| Method/route | POST /api/payments/v1/wallet-bindings |
| Auth | Existing authenticated account |
| Request | { challenge_id: uuid, wallet_address: base58, message: string, signature_base64: string } |
| Response 200 | { wallet_address: base58, verified: true, bound_at: RFC3339 } |
| Validation | Reconstruct stored message; verify Ed25519 against requested key; check expiry, unused state, origin, account binding; consume nonce transactionally; enforce uniqueness |
| Errors | 401; 409 expired/used/already bound; 422 bad key/signature/message; 429 |
| Idempotency | Same successful challenge returns same binding only to same account; replay cannot rebind |

Replacement/unbinding/recovery is Pending product/security policy. Never accept a verified boolean from client.

### 4.3 Wallet binding status

| Property | Contract |
| --- | --- |
| Method/route | GET /api/payments/v1/wallet-binding |
| Auth | Existing authenticated account |
| Response 200 | { wallet_address: base58|null, verified_at: RFC3339|null } |
| Validation | Current account only; never expose nonce/signature |
| Errors/idempotency | 401; read-only |

### 4.4 Quote and order creation

| Property | Contract |
| --- | --- |
| Method/route | POST /api/payments/v1/quotes |
| Auth | Existing account plus verified buyer wallet |
| Request | { scene_id: uuid, product_id: string, idempotency_key: uuid } |
| Response 201 | Immutable quote schema below |
| Validation | Scene/access and product eligibility, cast source, listing revision/creator snapshots, verified payout wallets, approved amount and mint. No client amount/recipient/wallet truth. |
| Errors | 401; 404 scene; 409 ineligible/already fulfilled/conflict; 422 invalid product; 429; 503 paused |
| Idempotency | Same account/key returns same quote; changed body under key gives 409 |

Quote response example:

```json
{
  "quote_id": "PLACEHOLDER_QUOTE_UUID",
  "order_id": "PLACEHOLDER_ORDER_UUID",
  "order_reference": "PLACEHOLDER_OPAQUE_REFERENCE",
  "scene_id": "PLACEHOLDER_SCENE_UUID",
  "product_id": "PLACEHOLDER_PRODUCT_ID",
  "buyer_wallet": "PLACEHOLDER_BUYER_PUBKEY",
  "cast_snapshots": [
    {"listing_id":"PLACEHOLDER_LISTING_A","revision":1,"creator_id":"PLACEHOLDER_CREATOR_A","payout_wallet":"PLACEHOLDER_WALLET_A"},
    {"listing_id":"PLACEHOLDER_LISTING_B","revision":1,"creator_id":"PLACEHOLDER_CREATOR_B","payout_wallet":"PLACEHOLDER_WALLET_B"}
  ],
  "token_mint": "PLACEHOLDER_MINT",
  "token_program": "PLACEHOLDER_CLASSIC_TOKEN_PROGRAM",
  "decimals": null,
  "total_minor_units": "PLACEHOLDER_INTEGER_STRING",
  "payout_lines": [
    {"wallet":"PLACEHOLDER_RECIPIENT","amount_minor_units":"PLACEHOLDER_INTEGER_STRING"}
  ],
  "expires_at": "PLACEHOLDER_RFC3339",
  "quote_version": 1,
  "authorization_status": "not_issued"
}
```

All keys are placeholders, not live addresses. Product and price are unset. Decimals stay null until exact mint confirmation; afterwards metadata only, while amounts remain integer base units.

### 4.5 Prepare order / authorization

| Property | Contract |
| --- | --- |
| Method/route | POST /api/payments/v1/orders/{order_id}/prepare |
| Auth | Bound buyer account and same wallet |
| Request | { quote_id: uuid, wallet_address: base58 } |
| Response 200 | { order_id, status:"authorized", authorization:{schema_version:1,message_hex:924 hex chars,signer_pubkey,expires_at,key_version}, transaction_plan:{...} } |
| Validation | Quote belongs to account/wallet, immutable/unexpired/unpaid; serialize exactly 462 bytes; sign once; persist nonce/hash/key version; ignore caller-supplied terms |
| Errors | 401; 404; 409 expired/paid/config changed; 422 wallet mismatch; 503 signer unavailable |
| Idempotency | Same live order returns same auth bytes; do not silently sign changed terms. Backend-only nonce revocation does not invalidate signed bytes on chain. Replacement must preserve terms/reference until old auth expiry; changed terms require a new reference or approved on-chain revocation. |

```json
{
  "cluster": "PENDING",
  "program_id": "PLACEHOLDER_PROGRAM_ID",
  "config_pda": "PLACEHOLDER_CONFIG_PDA",
  "receipt_pda": "PLACEHOLDER_RECEIPT_PDA",
  "authorization_message_hex": "PLACEHOLDER_462_BYTE_MESSAGE_HEX",
  "authorization_signature_hex": "PLACEHOLDER_64_BYTE_SIGNATURE_HEX",
  "authorization_signer": "PLACEHOLDER_BACKEND_SIGNER_PUBKEY",
  "required_instruction_order": [
    "optional_compute_or_idempotent_ata_setup",
    "ed25519_verify",
    "echoloom_marketplace.purchase"
  ],
  "buyer_source_token_account": "PLACEHOLDER_BUYER_TOKEN_ACCOUNT",
  "recipient_token_accounts": ["PLACEHOLDER_RECIPIENT_TOKEN_ACCOUNT"],
  "last_valid_block_height": null
}
```

This plan is conceptual; all fields are placeholders. It contains no secret. Whether API returns serialized unsigned transaction or typed instructions is a technical decision. Fee/rent payer is Pending.

### 4.6 Submit transaction signature

| Property | Contract |
| --- | --- |
| Method/route | POST /api/payments/v1/orders/{order_id}/transactions |
| Auth | Bound buyer account/wallet |
| Request | { quote_id: uuid, signature: base58_signature, order_reference: opaque string } |
| Response 202 | { order_id, signature, status:"pending_verification", submitted_at } |
| Validation | Canonical transaction signature; order/reference match; persist before polling; signature is not proof |
| Errors | 401; 404; 409 conflict/already paid; 422 mismatch/malformed; 429 |
| Idempotency | Same signature returns status. Different signature requires verified absence of prior successful receipt and explicit retry policy. |

### 4.7 Order status

GET /api/payments/v1/orders/{order_id}; authenticated owner only. Response: { order_id, status, signature|null, verified_at|null, failure_code|null, entitlement_status, product_summary }. 401/404 for auth/ownership. Read-only. Status proposal: created, quoted, authorized, submitted, pending_verification, finalized_unprocessed, paid, failed, expired. Confirmed may be transient. Entitlement state is separate: none/pending/granted.

### 4.8 Receipt retrieval

GET /api/payments/v1/orders/{order_id}/receipt; authenticated owner by default. Response: { order_id, signature, cluster, program_id, receipt_pda, parsed_receipt, slot, commitment, verified_at }. Fetch/verify receipt against stored quote; no scene content. Errors 401/404/409 not final/no receipt/503 RPC unavailable. Read-only. Public receipt access needs separate privacy approval.

## 5. Canonical authorization

Sign exact 462-byte binary format in ANCHOR_PROGRAM_SPEC.md, never JSON. Pubkeys/hashes raw 32 bytes; integers LE; fixed three payout slots; sorted unique positive recipients; unused slots zero. Store exact bytes/hash, nonce, expiry, signer key version and order link. Checked sum equals gross. Product hash opaque/domain separated. Program/config IDs and config version bind terms.

Backend independently checks RPC cluster/genesis; on-chain deployment-domain field is configured metadata, not runtime cluster proof. Exact 45/45/10 and platform-line rules remain pending.

Authorization response supplies message and detached signature for a top-level Ed25519 precompile instruction. Purchase must introspect the Instructions sysvar and require immediate prior verification with exact signer/message. A body signature or unrelated Ed25519 instruction is insufficient.

## 6. Transaction and verification contract

1. Display buyer, amount, token, recipients and expiry from server quote.
2. Derive config/receipt PDA, request token accounts, optionally add idempotent ATA creation.
3. Add Ed25519 verify for signed authorization immediately before Anchor purchase; no intervening instruction.
4. Build Anchor instruction from approved IDL; buyer signs/submits.
5. Submit signature to FastAPI; return pending while server checks.
6. Require tx meta.err null; expected cluster/program/purchase discriminator; payer equals bound buyer; mint/token program; exact token transfer amounts/destinations; receipt exists, program-owned, correct discriminator/version/PDA and fields equal quote; no replay; agreed commitment/finality.
7. In a DB transaction with unique order/receipt/signature and entitlement key, mark paid and grant once.

Receipt proof must not rely on logs only. Fetch account and transaction at policy commitment; handle versioned transactions/address lookup tables if used. Verify exact transfer deltas, not just signature. Store signature, slot, commitment, receipt/data hash and verifier version.

## 7. Shared JSON fixtures

All values below are placeholders and structural examples, not valid signatures or live addresses. Cross-language raw-byte and PDA vectors wait for approved program ID.

Valid authorization fixture:

```json
{
  "schema_version": 1,
  "domain_hash_hex": "PLACEHOLDER_32_BYTES",
  "deployment_domain_hash_hex": "PLACEHOLDER_32_BYTES",
  "program_id": "PLACEHOLDER_PROGRAM_ID",
  "config_pda": "PLACEHOLDER_CONFIG_PDA",
  "order_reference_hash_hex": "PLACEHOLDER_32_BYTES",
  "buyer": "PLACEHOLDER_BUYER_PUBKEY",
  "product_hash_hex": "PLACEHOLDER_32_BYTES",
  "mint": "PLACEHOLDER_MINT",
  "token_program": "PLACEHOLDER_CLASSIC_TOKEN_PROGRAM",
  "gross_amount": "PLACEHOLDER_INTEGER_STRING",
  "recipient_count": 1,
  "recipients": [
    {"owner":"PLACEHOLDER_RECIPIENT","amount":"PLACEHOLDER_INTEGER_STRING"},
    {"owner":"ZERO_32_BYTES","amount":"0"},
    {"owner":"ZERO_32_BYTES","amount":"0"}
  ],
  "config_version": 1,
  "expires_at_unix": 0,
  "nonce_hex": "PLACEHOLDER_32_BYTES",
  "message_hex": "PLACEHOLDER_EXACT_462_BYTES",
  "signature_hex": "PLACEHOLDER_SIGNATURE"
}
```

Receipt fixture:

```json
{
  "receipt_version": 1,
  "buyer": "PLACEHOLDER_BUYER_PUBKEY",
  "order_reference_hash_hex": "PLACEHOLDER_32_BYTES",
  "product_hash_hex": "PLACEHOLDER_32_BYTES",
  "mint": "PLACEHOLDER_MINT",
  "gross_amount": "PLACEHOLDER_INTEGER_STRING",
  "recipient_count": 1,
  "recipients": [{"owner":"PLACEHOLDER_RECIPIENT","amount":"PLACEHOLDER_INTEGER_STRING"}],
  "config_version": 1,
  "created_at_unix": 0,
  "created_at_slot": 0,
  "receipt_pda": "PLACEHOLDER_RECEIPT_PDA"
}
```

Valid verification response:

```json
{
  "order_id": "PLACEHOLDER_ORDER_UUID",
  "status": "paid",
  "signature": "PLACEHOLDER_TRANSACTION_SIGNATURE",
  "cluster": "PENDING",
  "program_id": "PLACEHOLDER_PROGRAM_ID",
  "receipt_pda": "PLACEHOLDER_RECEIPT_PDA",
  "slot": 0,
  "commitment": "PENDING",
  "gross_amount": "PLACEHOLDER_INTEGER_STRING",
  "verified_at": "PLACEHOLDER_RFC3339",
  "entitlement_status": "granted"
}
```

Invalid/expired/replayed vectors:

```json
{
  "invalid_expired": {"order_id":"PLACEHOLDER_ORDER_UUID","failure_code":"expired_authorization"},
  "replayed": {"order_id":"PLACEHOLDER_ORDER_UUID","signature":"PLACEHOLDER_USED_SIGNATURE"},
  "invalid_mint": {"mint":"PLACEHOLDER_WRONG_MINT","failure_code":"invalid_mint"},
  "invalid_recipient": {"recipient":"PLACEHOLDER_UNAUTHORIZED_WALLET","failure_code":"invalid_recipient"},
  "wrong_total": {"gross_amount":"1000","recipient_sum":"999","failure_code":"invalid_total_amount"}
}
```

Do not use zero expiry as a real valid order. Wrong mint, recipient and total must fail on chain where applicable and again in FastAPI.

## 8. Errors, idempotency and reconciliation

| Failure | HTTP proposal | Behavior |
| --- | ---: | --- |
| Not authenticated/wallet mismatch | 401/403 | Reauthenticate/rebind |
| Invalid signature/fields/quote | 422 | Refresh quote; do not retry malformed transaction |
| Quote/auth expired | 409 | Request fresh quote/auth |
| Receipt/order already paid | 409 or existing paid result | Never pay again |
| Insufficient balance/missing ATA | 422 | User funds account/creates ATA; show fee/rent |
| Pending/not final | 202 | Poll with backoff; no grant |
| Failed transaction | 422 normalized | Store raw signature/error; retry only after authoritative receipt absence |
| RPC/signer unavailable | 503 | Keep pending/retry; do not call paid/rejected |
| Program paused | 503 | No purchase; refresh later |
| Unknown chain error | 500/normalized 422 | Preserve raw logs/version for investigation |

DB uniqueness proposal: unique order hash; unique accepted transaction signature; one receipt PDA/order; one paid transition; one entitlement grant per order/product. Use row lock/atomic compare-and-set. SQLite prototype is not a public concurrency guarantee.

If transaction finalizes but DB fails, retain/recover signature, refetch receipt and transaction, retry idempotent verifier, then atomically mark paid and grant. Never ask user to pay twice solely due DB outage. Pending/dropped status follows finality and expiry policy. Wallet signature/submission response is not success.

## 9. Acceptance criteria

Frontend: supported Wallet Standard connect/disconnect; challenge distinct from payment signature; quote shows server values, recipients, token and expiry; correct approved IDL and Ed25519 adjacency; handles rejection, funds, ATA, pending/failure; never optimistic paid state; renders only server-verified access.

Backend: nonce bound/expiring/one-use; quote and payout snapshots immutable; canonical auth cross-language vectors; key stays server side; verifier checks cluster/program/execution/payer/mint/transfers/receipt/finality; replay rejected; concurrent verification yields one grant; chain success/DB failure reconciles; current 40-sentence preview remains unchanged absent approved product change.

## 10. Pending approval

Product-owner: paid product under 40-sentence preview, eligible cast types, price, cluster/mint/decimals, creator payout eligibility, whether platform receives positive share, 45/45/10 scope, rounding and fee/rent payer.

Technical: API version/status/CSRF; Wallet Standard package and Anchor TS v1 peer family; transaction-plan vs serialized transaction; challenge format; auth TTL/key custody/rotation; cluster domain; RPC/finality/tx-version handling; DB uniqueness/production concurrency/recovery.

No endpoint exists today. Nothing here is Approved.
