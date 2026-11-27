# Echoloom Anchor Program Technical Specification

**Status: Implemented local prototype; validation incomplete; deployment and product decisions remain pending.** This document began as a proposal on 2026-11-24. The implementation status below and the actual generated IDL/README/handoff supersede any proposal details that conflict with the built program.

## 0. Implementation status (2026-11-25)

### Implemented

- Isolated Anchor 1.1.2 workspace under `solana/`; checked-in local program ID `2GKAJH8MWn8qZXB966AGDmbmZztKy5wjRVzLpPuQLjeu`. A fresh local `anchor keys sync` may generate a different ID per machine; keep `declare_id!`, `Anchor.toml`, IDL, and local client settings synchronized. This is not a deployment ID.
- Build-time immutable Bootstrap Authority; missing/invalid/default value fails compilation. Local keys are dedicated and ignored.
- Prefund-tolerant Config and Receipt PDA allocation, fixed account layouts, classic SPL Token `TransferChecked`, permanent receipt, events, and scoped authority/config/pause instructions.
- Canonical 462-byte authorization parsing, official Ed25519 SDK instruction layout checks, and top-level stack-height enforcement.
- `purchase` has no arguments. It extracts signed terms from the prior Ed25519 instruction, avoiding duplicate transaction payload and frontend-controlled economic arguments.
- Fixed three writable destination accounts. Active slots are validated classic-token ATAs. Inactive slots must reuse `buyer_source` as the canonical unused sentinel; this replaces the proposal’s optional-account approach after validating actual Anchor 1.1.2 client/runtime behavior.
- Pause and resume increment `config_version`; outstanding authorizations are invalidated by either transition.
- Generic payout lines supplied by the Backend Authorization Signer; checked positive amounts, sorted unique owners, no buyer payout, checked sum equal to gross. No 45/45/10 rule is encoded.
- Separate local-only CPI wrapper under `tests/cpi_wrapper/`, not in the production Anchor workspace.
- Generated IDL copied from the compiled program; cross-language serialization fixture and FastAPI handoff added.

### Tested on local validator

- Successful bootstrap initialization, unauthorized bootstrap rejection, and rent-exempt prefunded Config PDA initialization.
- Config update and authority transitions; pause/resume version increments.
- A one-recipient authorized payment and durable 287-byte receipt passed in an earlier run; the latest run has an unresolved recipient-account validation failure.
- A three-recipient later-transfer failure reaches the frozen third destination and rolls back prior token changes and receipt creation. Retrying the same authorization after confirmed thaw remains unresolved.
- Purchase through the separate CPI wrapper is rejected by stack-height enforcement.

### Validation incomplete / not fully tested

- Latest local validator run: 4 passing and 2 failing tests. The one-recipient purchase currently fails recipient token-account validation. The atomicity test confirms rollback but retrying the same still-valid authorization after the test ATAs report thawed still fails with `Account is frozen`. Both failures are unresolved; purchase behavior is not ready for approval.
- Full malicious-input matrix (all Ed25519 malformed headers/offsets, every wrong authorization field, all token/account substitutions, config-version overflow, exact-expiry boundary, and every recipient count/failure position) has not completed.
- Standalone CPI wrapper build and local deployment succeed; the CPI rejection integration assertion passes.
- No production deployment, mint approval, FastAPI integration, or paid entitlement logic exists.

### Pending decisions and limitations

- Product, price, payment mint/network/genesis, production program ID, Bootstrap/Upgrade Authorities, Backend signer custody, finality, fee payer, creator wallet verification, creator eligibility, payout percentages/rounding, and paid entitlement remain owner decisions.
- The 1800-second authorization lifetime cap (raised from 900 on 2026-11-26 so a 15-minute Quote leaves room for clock skew) is implemented as a provisional technical limit, not product approval.
- Backend Authorization Signer is trusted to choose correct business terms and exact payout lines. The program enforces authorization, account identity, bounds, and conservation only.
- Existing free 40 generated sentences per non-demo Scene across all cast types remain unchanged.

## 1. Scope and repository constraints

Proposed program name: echoloom_marketplace. Target: Solana, Anchor/Rust and classic SPL Token for an MVP; USDC is proposed subject to exact mint confirmation.

The program may validate a server-authorized order, collect buyer tokens, pay exact authorized recipients atomically, and create a replay-resistant receipt. It is not responsible for AI/character generation, scenes/catalog, user authentication, database/order policy, quotas, fulfillment or entitlements. FastAPI retains those duties. Escrow/custody, NFT behavior, refunds and mainnet launch are out of scope.

Existing code inspection: web is Next.js 16/React 19/TypeScript; API is FastAPI/Python; persistence is SQLAlchemy/SQLite/Alembic. Creator identity uses a local account. Marketplace listing revisions snapshot profile and optional payout wallet, but normal publication stores null wallet; monetization is disabled by default. No wallet proof, quote/order/receipt service, Solana checkout or paid entitlement grant exists. The local login is not a public identity/Sybil system.

Current product rule is 40 generated sentences free per non-demo scene, for every cast type. It supersedes old first-scene trial and Marketplace-only metering. Historical five-direction pack rules do not define the paid product under the latest rule. Price, mint, cluster, decimals, paid product, private/mixed cast payout, finality and fee payer remain pending. 45/45/10 is only a product-owner proposal for eligible paid purchases with two third-party published listings; it is not an approved universal rule.

## 2. Program architecture

```mermaid
flowchart LR
  FE[Next.js wallet UI] -->|buyer signs| TX[Solana transaction]
  API[FastAPI quote and authorization] -->|fixed-format Ed25519 authorization| TX
  TX --> ED[Ed25519 precompile]
  TX --> MP[echoloom_marketplace]
  MP --> CFG[(MarketplaceConfig PDA)]
  MP -->|TransferChecked CPI| SPL[Classic SPL Token]
  SPL --> DST[Buyer debit and recipient credits]
  MP --> R[(PurchaseReceipt PDA)]
  API -->|RPC verification| R
  API --> DB[(Orders and entitlements)]
```

The backend signature authorizes exact terms; the buyer signature authorizes token debit. The app must verify chain evidence independently and only then grant service access.

### Purchase execution

```mermaid
sequenceDiagram
  actor Buyer
  participant Web as Next.js
  participant API as FastAPI
  participant Wallet
  participant Chain as Solana runtime
  participant Auth as Ed25519 precompile
  participant Program as Echoloom Anchor
  participant Token as SPL Token
  participant DB as FastAPI database
  Buyer->>Web: Select approved product
  Web->>API: Request quote
  API-->>Web: Immutable quote and signed authorization
  Web->>Wallet: Request buyer transaction signature
  Wallet-->>Web: Signed transaction
  Web->>Chain: Submit ordered transaction
  Chain->>Auth: Verify backend signature
  Chain->>Program: Execute purchase after precompile succeeds
  Program->>Program: Validate auth, config, buyer, PDA and recipients
  Program->>Token: TransferChecked to each recipient
  Program->>Program: Create receipt and emit event
  Chain-->>Web: Transaction signature/status
  Web->>API: Submit signature and order reference
  API->>Chain: Verify transaction, receipt and finality
  API->>DB: Atomically mark paid and grant once
  API-->>Web: Verified payment/access status
```

### Authorization verification

```mermaid
flowchart TD
  A[FastAPI freezes quote] --> B[Serialize canonical 462-byte message]
  B --> C[Dedicated backend Ed25519 signer]
  C --> D[Client constructs Ed25519 precompile instruction]
  D --> E[Purchase is immediately next top-level instruction]
  E --> F[Anchor reads Instructions sysvar]
  F --> G{Previous instruction is canonical Ed25519 verify?}
  G -->|No| X[Reject]
  G -->|Yes| H{Same-instruction offsets, configured key, exact message?}
  H -->|No| X
  H -->|Yes| I{Buyer, config, expiry, mint, recipients and sum match?}
  I -->|No| X
  I -->|Yes| J[Execute atomic token CPIs and create receipt]
```

## 3. Instructions and account contracts

### initialize_marketplace

**Implemented:** singleton config PDA, initialized once. `bootstrap_authority` is checked against the build-time constant, signs, and becomes initial config authority and rent payer. Instruction args contain treasury owner, backend signer, pause authority, and deployment-domain hash; mint is a typed account and Token Program is fixed classic SPL Token. Mint decimals are read from the on-chain Mint at purchase time. Default/overlapping signer roles and uninitialized/wrong-owner mint are rejected.

| Account | Type | Signer | Writable | Validation | Purpose |
| --- | --- | --- | --- | --- | --- |
| bootstrap_authority | Signer | Yes | Yes | Equals immutable build-time Bootstrap Authority | Initial Config Authority and payer |
| config | MarketplaceConfig PDA | No | Yes | marketplace_config seed, canonical bump, init-only, exact space | Singleton state |
| payment_mint | typed Mint | No | No | Owner is classic Token Program; initialized | Initial accepted mint |
| token_program | Program<Token> | No | No | Canonical classic Token ID | Fix token behavior |
| system_program | Program<System> | No | No | Canonical system ID | Allocate config |

Initializer is not stored separately: config authority is the bootstrap authority and config transitions are logged. Treasury wallet ownership must be verified by FastAPI/team bootstrap review; requiring treasury signer can exclude multisig/PDAs and is a pending policy. Canonical singleton PDA plus init prevents normal reinitialization; never use init-if-needed or a second config address.

Config PDA prefunding was tested on Anchor 1.1.2. The initializer accepts only a system-owned, zero-data, non-executable PDA, tops it up to rent exemption, then allocates and assigns exact space with PDA seeds. Other owners, non-empty data, and executable targets fail.

Failures: already initialized, wrong mint owner/state, wrong token program, default keys, bad PDA/space, account creation/rent failure, malformed args.

### Configuration and authorities

Do not use a general arbitrary config overwrite. Proposed narrow operations:

- update_marketplace_config changes only platform treasury owner; config authority signs; increments config_version. New destination ownership is verified off chain; whether it must also sign is pending.
- rotate_authorized_signer is separate; current config authority and proposed new signer both sign. Increments config_version, invalidating outstanding authorizations.
- Rotate config/pause authority separately with current and proposed authorities both signing.
- Mint and token program are immutable for MVP. A new mint requires separately reviewed migration/new deployment.
- No payout ratio in config. Exact recipient lines come from signed authorization. Do not encode 45/45/10 universally.
- config_version increments for treasury/signer/authority changes and both pause and resume; checked arithmetic, no wrap. This invalidates signatures issued before an emergency pause, including after resume.
- pause_marketplace requires Pause Authority. resume_marketplace requires Config Authority. Pause blocks purchases only; no fund movement or receipt edits.

| Account | Type | Signer | Writable | Validation | Purpose |
| --- | --- | --- | --- | --- | --- |
| config_authority | Signer | Yes | No | equals stored authority | Admin action |
| config | Account<MarketplaceConfig> | No | Yes | canonical PDA, has_one authority | Target config |
| new authority/signer | Signer when rotating | Yes | No | non-default and distinct; old authority also signs | Explicit key acceptance |
| pause_authority | Signer | Yes | No | equals config.pause_authority | Emergency pause |
| treasury | key-only account | No* | No | non-default; optional signer under approved policy | New destination |

*Treasury signature is not mandatory in proposed base design; FastAPI proves wallet binding and the governance process reviews the change.

Per-instruction account requirements (operations remain separate):

| Instruction | Required accounts and validation |
| --- | --- |
| update_marketplace_config | config_authority: Signer, equals stored config_authority; config: writable canonical MarketplaceConfig PDA; new_treasury: key-only, non-default, distinct as required; if treasury signature is approved, new_treasury must be Signer. Checked config_version increment. |
| rotate_authorized_signer | config_authority: Signer and stored authority; new_authorized_signer: Signer, non-default and distinct; config: writable canonical PDA. Both keys co-sign; checked version increment. |
| rotate_config_authority | current_config_authority: Signer and stored authority; new_config_authority: Signer, non-default and distinct; config: writable canonical PDA. Both co-sign to prevent typo/hostile unilateral transfer. |
| rotate_pause_authority | config_authority: Signer and stored authority; new_pause_authority: Signer, non-default and distinct; config: writable canonical PDA. Both co-sign. |
| pause_marketplace | pause_authority: Signer and stored pause key; config: writable canonical PDA; clock. Reject if already paused; checked config version increment. |
| resume_marketplace | config_authority: Signer and stored authority; config: writable canonical PDA; clock. Reject if not paused; checked config version increment. |

### purchase (preferred instruction name)

Prefer generic purchase over purchase_scene: chain records a paid product reference, not scene state. Product hash stays generic. No product, amount or revenue share is hardcoded.

Signed authorization contains gross u64 and 1–3 unique, positive, raw-Pubkey-sorted recipient/amount entries, padded to three entries. The actual `purchase` instruction takes no args; it parses the exact terms from the preceding Ed25519 message. This replaces the proposed duplicated instruction-argument copy so all terms have one source and the transaction stays within packet size. The program checks authorization, config/version/domain, buyer, mint/token program, order/product hash, amounts/accounts, and exact conservation. It does not enforce a business percentage or require a positive platform line.

| Account | Type | Signer | Writable | Validation | Purpose |
| --- | --- | --- | --- | --- | --- |
| buyer | Signer | Yes | Yes | equals signed buyer; writable because it funds receipt rent | Explicit payer consent and receipt rent payer |
| config | MarketplaceConfig | No | No | canonical PDA, current version, not paused | Rules |
| receipt | PurchaseReceipt PDA, init/payer buyer | No | Yes | purchase_receipt + order hash seeds, exact space | Replay barrier/audit |
| mint | typed Mint | No | No | address=config mint, owner=classic token program | Checked transfer |
| buyer_source | classic token account | No | Yes | configured mint and authority=buyer | Debit source |
| recipient_0/1/2 | fixed classic-token ATA slots | No | Yes | active slots match signed owner/mint and canonical ATA; inactive slots reuse buyer_source | Receive funds |
| token_program | Program<Token> | No | No | address=config and canonical ID | Transfer CPI |
| system_program | Program<System> | No | No | canonical | Receipt allocation |
| instructions_sysvar | unchecked/sysvar account | No | No | exact Instructions sysvar address | Inspect precompile |
| clock | Clock sysvar | No | No | canonical | Expiry and timestamp |

Do not use unbounded remaining accounts. The implementation uses three explicit writable slots. Active slots are manually validated as classic SPL token accounts and canonical ATAs. Inactive slots must equal the buyer source account as a canonical unused sentinel; they are not dereferenced. This avoids optional-account ambiguity and is reflected in the generated IDL. Duplicate owners are rejected on chain; backend aggregates before signing.

Use one TransferChecked CPI per unique positive recipient; buyer signs source debit; no PDA/vault signer. Recipient token accounts must already exist. Client may prepend idempotent ATA creation, paid by buyer; transaction atomicity rolls back ATA creations if purchase fails. Insufficient funds is decided by Token CPI. Receipt init, all CPIs and event are one atomic transaction; any failure rolls all state/transfers back.

## 4. Exact account layout and allocation

Borsh serialized sizes, no Rust alignment padding; include Anchor's 8-byte discriminator. No Vec/String in accounts. Anchor account-space docs confirm primitive sizes and discriminator requirement.

### MarketplaceConfig

| Ordered field | Rust type | Bytes | Purpose / mutability / security |
| --- | --- | ---: | --- |
| account_version | u8 | 1 | Immutable layout version |
| bump | u8 | 1 | Canonical config bump |
| config_authority | Pubkey | 32 | Admin; co-signed rotation |
| pause_authority | Pubkey | 32 | Emergency pause; controlled rotation |
| authorization_signer | Pubkey | 32 | Backend key; rotate with new key signature |
| payment_mint | Pubkey | 32 | Exact accepted mint; immutable MVP |
| token_program | Pubkey | 32 | Classic Token ID; immutable MVP |
| platform_treasury_owner | Pubkey | 32 | Platform payout owner; update increments version |
| deployment_domain_hash | [u8;32] | 32 | Configured environment label; not proof of actual cluster |
| config_version | u32 | 4 | Signed generation; checked increment |
| paused | bool | 1 | Purchase circuit breaker |

Exact calculation: 1+1+(6×32)+32+4+1=231 serialized bytes; +8 discriminator = **239 bytes**.

No separate initializer field (no post-init purpose), mint decimals duplicate, ratio, timestamp, URI, counter or product registry.

### PurchaseReceipt

PayoutEntry is fixed Borsh struct { owner: Pubkey, amount: u64 } = 40 bytes. Exactly three fixed entries; inactive entries are zero-filled. Active entries are sorted by raw pubkey bytes, unique, positive; count 1–3.

| Ordered field | Type | Bytes | Purpose |
| --- | --- | ---: | --- |
| receipt_version | u8 | 1 | Layout version |
| bump | u8 | 1 | Canonical bump |
| buyer | Pubkey | 32 | Payer |
| order_reference_hash | [u8;32] | 32 | Opaque order commitment |
| product_hash | [u8;32] | 32 | Generic product commitment |
| mint | Pubkey | 32 | Paid mint |
| gross_amount | u64 | 8 | Base token units |
| recipient_count | u8 | 1 | Active line count |
| recipients | [PayoutEntry;3] | 120 | Exact aggregated payout records |
| config_version | u32 | 4 | Configuration generation |
| created_at_unix | i64 | 8 | Clock timestamp |
| created_at_slot | u64 | 8 | Slot |

Exact: 1+1+32+32+32+32+8+1+(3×40)+4+8+8=279 serialized bytes; +8 discriminator = **287 bytes**.

Buyer pays rent. Rent amount is runtime dependent and not stated as a fixed SOL figure. No close instruction in MVP: closing would permit recreating the same order PDA and weaken durable replay evidence. Receipt publicly exposes buyer, mint, amount, wallet graph and hashes; opaque random product/order identifiers reduce direct linkage but do not make payments private. Never store scene text, account name, email, or personal data.

## 5. Exact PDA seeds

**Proposed; requires technical approval.** PDA depends on selected deployment program ID; none is finalized or hardcoded. Solana limit: max 16 seeds including bump, max 32 bytes per seed. Always use canonical bump.

| PDA | Exact seeds | Lengths / derivation | Replay/collision |
| --- | --- | --- | --- |
| Config | [b"marketplace_config"] | Prefix is 18 ASCII bytes; one seed + canonical bump; per program ID | Singleton per deployed program |
| Receipt | [b"purchase_receipt", order_reference_hash] | Prefix is 16 bytes; hash fixed 32 bytes; two seeds + canonical bump | One receipt per order hash/program |

Backend generates opaque UUIDv4, sends canonical 16 raw UUID bytes, and stores it. Hash = SHA256(ASCII "echoloom:order-ref:v1" || uuid_bytes). Product hash = SHA256(ASCII "echoloom:product:v1" || u16_le(UTF8 length) || UTF8 opaque product ID), length 1–128 bytes. Never use raw variable user strings as seeds. Hash is an identifier, not authorization.

Rust pseudocode (not implementation):

```text
config = find_program_address([b"marketplace_config"], program_id)
receipt = find_program_address([b"purchase_receipt", order_reference_hash], program_id)
```

TypeScript pseudocode using web3.js v1 and Uint8Array:

```ts
configPda = PublicKey.findProgramAddressSync(
  [new TextEncoder().encode("marketplace_config")], programId
)
receiptPda = PublicKey.findProgramAddressSync(
  [new TextEncoder().encode("purchase_receipt"), orderReferenceHash], programId
)
```

Backend independently recomputes UUID hash and PDA; verify account owner=program, discriminator/version, all receipt fields, and transaction success. Cross-language hash/PDA vectors are required. Program ID and configured domain bind the deployment.

```mermaid
flowchart LR
  PID[Selected program ID] --> CFGPDA[marketplace_config PDA]
  PID --> REFPDA[purchase_receipt plus order hash PDA]
  CFGPDA --> CFG[MarketplaceConfig]
  CFG --> MINT[Configured mint]
  CFG --> AUTH[Authorization public key]
  CFG --> TREASURY[Platform treasury owner]
  REFPDA --> RECEIPT[PurchaseReceipt]
  RECEIPT --> BUYER[Buyer]
  RECEIPT --> ORDER[Order reference hash]
  RECEIPT --> PRODUCT[Product hash]
  RECEIPT --> PAYOUTS[Sorted recipient owners and amounts]
  RECEIPT --> MINT
```

## 6. Purchase authorization (critical)

### Comparison and recommendation

| Criterion | Backend-signed authorization | On-chain creator/payout registry | Buyer-signed terms only |
| --- | --- | --- | --- |
| Security | Exact terms signed; signer compromise can authorize theft/invalid commerce | Verifiable registered wallets; registration/admin can be abused | Buyer consent does not prove correct product/price/payout |
| Complexity | Medium/high: key custody, canonical bytes, sysvar parsing | High: creator/listing/revision PDAs and updates | Low, but unsuitable |
| Backend dependency | Backend signs per order | Registry can validate wallet offline; app still fulfills access | Server still needed for entitlement |
| On-chain cost | Ed25519 precompile + bounded parser | More accounts/state and rent | Lowest |
| Payout changes | Immutable order snapshot; future quotes use new wallet | Registry updates affect later lookup; receipts preserve history | Caller arbitrary |
| Implementation difficulty | Moderate/high; exact offset tests critical | High, duplicates catalog governance | Easy/insecure |
| Operational key risk | Dedicated high-value signer | Registry authority is also high-value | No quote key |
| Long-term scaling | Flexible app product rules; signer/availability dependency | Transparent but state/account fanout | Not suitable |

**Recommendation: Proposed Option A**, because listings, versions and product eligibility live in FastAPI and order-specific wallet snapshots are off chain. It avoids duplicate catalog state. Trade-off: signer/API are high-value dependencies. Requires technical approval; purchase scope/split requires product-owner approval. Use a dedicated Ed25519 key, separate from deploy/config/pause keys; managed signer, limited access, alerts, rate limits, rotation, short TTL, no key in repository/browser. If safe key custody is unavailable, do not ship this model.

### Ed25519 and Instructions sysvar requirements

Solana's Ed25519 precompile verifies a top-level instruction and is not callable by CPI. Instructions sysvar exposes top-level instructions, not inner CPIs. Proposed transaction order: optional compute/ATA instructions, then one Ed25519 verify instruction, immediately followed by purchase.

Purchase must require canonical Instructions sysvar address; current instruction index >0; immediately prior program ID equals canonical Ed25519 precompile; exactly one signature and valid header/padding; signature/public-key/message offsets in bounds and all reference only that same precompile instruction (canonical self-index sentinel allowed only as encoded by pinned SDK); signer bytes equal config.authorization_signer; message length exactly 462 and bytes equal freshly serialized expected fields. Reject cross-instruction references, extra signatures, bad padding, trailing/overlapping/malformed ranges, wrong program, non-adjacent verification, substituted signer/message. Transaction reaches purchase only if prior precompile succeeded.

Do not accept signature bytes or a verified boolean as proof. Merely seeing an Ed25519 instruction is insufficient. Offset parser must use checked arithmetic and fixed-length bounds. Exact Solana 3.x sysvar accessor names are version-sensitive; verify pinned crate API before coding. Add test vectors using the SDK builder. The instruction indexes use u16 offsets as specified by Solana docs; require same-instruction data to prevent substitution.

### Canonical signed message: fixed 462 bytes

No JSON, map serialization, decimal text, locale numbers, or native struct padding. Exact order; Pubkeys and hashes raw bytes; integers little-endian; fixed padding:

| Offset | Size | Field | Encoding |
| ---: | ---: | --- | --- |
| 0 | 32 | domain_hash | SHA256 ASCII echoloom:purchase-authorization:v1 |
| 32 | 1 | schema_version | u8 = 1 |
| 33 | 32 | deployment_domain_hash | Config value; label only |
| 65 | 32 | program_id | Raw pubkey |
| 97 | 32 | config_pda | Canonical config address |
| 129 | 32 | order_reference_hash | Domain-separated UUID hash |
| 161 | 32 | buyer | Raw pubkey |
| 193 | 32 | product_hash | Domain-separated length-prefixed opaque ID hash |
| 225 | 32 | mint | Configured mint |
| 257 | 32 | token_program | Configured program ID |
| 289 | 8 | gross_amount | u64 LE base units |
| 297 | 1 | recipient_count | u8 1–3 |
| 298 | 120 | recipients | 3 × (Pubkey32 + u64 LE); sorted, unique; unused all zero |
| 418 | 4 | config_version | u32 LE |
| 422 | 8 | expires_at_unix | i64 LE UTC seconds; reject now >= expiry |
| 430 | 32 | nonce | Cryptographically random per-order nonce |
|  | **462** | Total | Reject trailing bytes |

Count: domain32 + version1 + eight 32-byte fields (cluster/config/program/order/buyer/product/mint/token = 256) + gross8 + count1 + recipients120 + config version4 + expiry8 + nonce32 = 462.

Deployment domain hash is configured at initialization; it is not proof of actual cluster because a program cannot read genesis hash from its instruction context. Use distinct program IDs per environment and FastAPI independently verifies RPC cluster/genesis. A signed message includes the actual program ID and config PDA to prevent cross-program replay.

Nonce generated once and persisted with order, signer key version and message hash. PDA prevents order replay even with a newly signed nonce. Expiry max TTL of 1800 seconds (raised from 900 on 2026-11-26; the check is `expires_at - now <= 1800` at execution time, so a 900-second Quote window would otherwise leave no clock-skew margin) is a **Proposed technical parameter requiring approval**; use strict Clock check and short quote policy. Key rotation increments config_version and invalidates outstanding signatures. A database-side nonce revocation does not revoke an already signed message on chain. Therefore a replacement authorization for the same order must preserve identical economic terms and reference; any changed quote must use a new order reference and wait for the old authorization to expire or use a separately approved on-chain revocation design.

## 7. SPL Token CPI and revenue distribution

### Token behavior

**Proposed MVP: classic SPL Token only.** Exact USDC mint and cluster pending. Classic typed Program<Token>, Mint and TokenAccount checks: canonical token program, configured mint, mint account owner, source authority=buyer, destination owner=authorized recipient, every account mint matches. Use TransferChecked and read decimals from on-chain mint; API uses integer base units and must verify the same mint. Never identify token by symbol/name.

Token-2022 is not required for MVP and should be rejected explicitly. Transfer-fee extensions can alter net received amounts; transfer hooks require extra accounts and execute hook logic; other extensions affect transfer/freeze/authority semantics. Generic interface support is not full extension support. Later support requires extension allowlist, state checks, correct CPI and observed net delta tests.

Buyer source may be any token account controlled by buyer (ATA is UX default). Require existing recipient ATAs, derived for each signed owner and configured mint; this prevents a caller choosing an unrelated token account that happens to be controlled by the same key. Client may add idempotent ATA-create instructions before verify/purchase; buyer pays rent. No program ATA creation and no escrow/vault.

### Atomic payouts

One checked CPI per unique, positive recipient; sum recipient amounts with checked arithmetic and require exactly gross_amount >0. Use u128 accumulation or checked u64 addition. Sort and reject duplicate owners; backend aggregates duplicates before signing. Every CPI, receipt write and event is one transaction: second/third transfer failure reverts first transfer and receipt. Do not catch/ignore token failures.

| Edge case | Required rule |
| --- | --- |
| Different creator wallets | Up to 3 unique lines including platform when approved |
| Same creator owns both roles | Aggregate creator amounts before authorization |
| Duplicate payout wallets | Aggregate; program rejects duplicates |
| Creator equals platform | One aggregate transfer; role attribution remains in DB quote, not inferable from on-chain wallet |
| Zero line | Omit; zero-value recipient rejected |
| Small amount | Follow approved rounding/product minimum; never silently transfer zero |
| Invalid recipient | Signed owner/account mismatch rejected; platform owner checked if product policy requires |
| Failed transfer | Full transaction rollback, no receipt |

45/45/10 is not universal. It is product-owner proposal for eligible purchase involving two third-party published listings only, teammate approval pending. Platform line requirement and private/mixed rules also pending.

Rounding options: per-role floor with residual to platform (simple but favors platform); largest remainder with stable role tie-break (proportional, more logic); reject non-divisible totals (simple but restrictive); server-computed exact lines authorized on chain without ratio logic (recommended MVP flexibility, signer correctness trusted). **Proposed recommendation:** backend computes exact integer lines; program enforces signed lines, positive unique sorted recipients and exact conservation; do not encode a ratio until product approves. If a fixed split is approved, largest remainder is the proposed deterministic formula below, pending joint approval.

If a proportional split is later approved, proposed deterministic largest-remainder algorithm: for each semantic role, compute checked numerator = gross_amount × role_basis_points in u128; base_i = floor(numerator / 10,000); rem_i = numerator mod 10,000; leftover = gross_amount − sum(base_i); distribute one unit at a time to roles in descending rem_i, breaking equal remainder by fixed role order Creator A, Creator B, Platform. Then aggregate role amounts by destination wallet, drop zero entries only if approved minimum policy allows, sort unique destination keys for signature format, and require final sum == gross. Product must approve whether a zero role is rejected or whether pack price has a minimum. Example is algorithmic only; it does not approve the 45/45/10 ratio.

## 8. Security boundaries and account validation

| Threat / constraint | Solana program | FastAPI |
| --- | --- | --- |
| Account substitution | typed owner, address, mint, seeds/bump, signer checks | independently validate program-owned receipt/order |
| Admin update | Signer + has_one/config authority; co-signed new authority | audit change, verify destination binding |
| Wrong mint/token program | immutable config, typed classic Program<Token>, TransferChecked | verify expected mint and decimals |
| Malicious source/destination | source owner buyer; destination owner signed recipient; all mint exact | verify inner token transfers and balance deltas |
| Frontend/direct invocation bypass | exact signed auth required; buyer signer; no client trust | quote is server authoritative |
| Payout manipulation | auth binds recipient count/order/amounts; sum gross | compare to immutable quote snapshots |
| PDA/canonical bump | seeds/bump/account owner/discriminator/version constraints | recompute PDA and compare |
| Signature substitution | previous top-level Ed25519 instruction, exact signer/message and offsets | signer version and expected message persisted |
| Expiry | Clock; now < expiry; max lifetime | quote/auth expiry and status |
| Overflow | checked amount and config version | Python integer checks plus DB bounds |
| Replay/concurrency | receipt PDA unique writable account | unique order hash/signature; atomic DB state and entitlement |
| Reinitialization | singleton init-only; no close | unique config/program allowlist |
| CPI failure | propagate error; runtime atomic rollback | confirm transaction error, no grant |

Use Signer, typed Account, Program, PDA seeds/bump, has_one/address/owner/token mint/token authority/associated-token constraints only where they enforce the stated invariant. Sysvars may be unchecked only with exact canonical address. Avoid unchecked remaining accounts. Anchor account constraints are defense in depth, not a replacement for checks inside the signed authorization parser.

FastAPI also validates authenticated account-wallet binding, quote expiry, cluster/genesis, program ID, transaction version, meta.err, payer, token mint, exact recipient deltas, receipt state, finality, signature/order uniqueness and exactly-once grant. A chain receipt is not an entitlement.

## 9. Errors and events

Proposed stable Anchor custom IDs start at 6000; freeze after first program release. Native SPL/Ed25519 errors can surface separately. FastAPI normalizes while retaining raw transaction/log evidence.

| Code | Identifier | Message / trigger | API mapping and action |
| ---: | --- | --- | --- |
| 6000 | AlreadyInitialized | Config exists | 409; operator review |
| 6001 | Unauthorized | Wrong admin/pause/rotation signer | 403; investigate |
| 6002 | InvalidConfiguration | Default key/version/setup | 500; operator action |
| 6003 | MarketplacePaused | Purchase while paused | 503; retry later |
| 6004 | InvalidBuyer | Buyer differs from auth | 422; refresh quote |
| 6005 | InvalidMint | Mint differs or owner invalid | 422; investigate |
| 6006 | InvalidTokenProgram | Not configured classic SPL | 422; unsupported token |
| 6007 | InvalidTokenAccount | Mint/owner/state mismatch | 422; fix account |
| 6008 | InvalidAuthorization | Message malformed/mismatch | 422; regenerate |
| 6009 | InvalidAuthorizationSigner | Signer not configured | 422; investigate key/config |
| 6010 | InvalidAuthorizationInstruction | Missing, malformed or non-adjacent Ed25519 ix | 422; transaction construction |
| 6011 | ExpiredAuthorization | now >= expiry or TTL invalid | 409; new quote |
| 6012 | InvalidOrderReference | Hash/PDA mismatch | 422; investigate |
| 6013 | PurchaseAlreadyProcessed | Receipt exists | 409; fetch status, do not repay |
| 6014 | InvalidRecipient | Account owner not authorized | 422; investigate quote |
| 6015 | InvalidPayoutCount | Count outside 1–3 | 422; quote defect |
| 6016 | InvalidPayoutAmounts | Zero, duplicate, unsorted or malformed | 422; quote defect |
| 6017 | InvalidTotalAmount | Sum != positive gross | 422; backend defect |
| 6018 | ArithmeticOverflow | Checked sum/version fails | 500; developer |
| 6019 | UnsupportedTokenExtension | Token-2022/unsupported extension | 422; unsupported asset |
| 6020 | InvalidPDA | Wrong seeds/owner/bump/discriminator | 422/500; possible attack |
| 6021 | InsufficientFunds | SPL transfer insufficient balance | 422; user action |
| 6022 | InvalidAuthorityRotation | New key invalid/not accepted | 403/422; operator |
| 6023 | InvalidTreasury | Invalid/policy mismatch | 422; operator |
| 6024 | InvalidAccountVersion | Unknown state layout | 500; compatibility issue |
| 6025 | TokenTransferFailed | CPI failed and cannot be safely classified | 422 known balance; otherwise 500, retain raw CPI error |

Ed25519 precompile failure occurs before purchase and may not be an Anchor error. Do not mislabel external runtime errors as custom errors.

| Event | Fields |
| --- | --- |
| MarketplaceInitialized | config, initializer, mint, token program, treasury, config version |
| MarketplaceConfigUpdated | config, field tag, old/new keys, version, authority |
| MarketplacePaused / MarketplaceResumed | config, authority, timestamp |
| PurchaseExecuted | order hash, buyer, mint, gross, recipient count, config version, receipt PDA |

PurchaseExecuted fields: 32+32+32+8+1+4+32=141 bytes; add 8-byte Anchor event discriminator = **149 bytes**, excluding log prefix. Event logs are not persistent account state and RPC retention can vary. PurchaseReceipt is canonical durable proof; do not use event-only verification.

## 10. Payment state machine

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> QUOTED
  QUOTED --> AUTHORIZED
  AUTHORIZED --> SUBMITTED
  SUBMITTED --> CONFIRMED
  CONFIRMED --> FINALIZED
  FINALIZED --> PAID
  PAID --> ENTITLED
  QUOTED --> EXPIRED
  AUTHORIZED --> EXPIRED
  SUBMITTED --> FAILED
  FINALIZED --> RECONCILIATION
  RECONCILIATION --> PAID
```

Minimum DB states proposed: created, quoted, authorized, submitted, pending_verification, finalized_unprocessed, paid, failed, expired. CONFIRMED can be an observed status; entitlement is a separate row but paid state and grant should commit in one DB transaction. These are conceptual; not existing code.

Flow: FastAPI authenticates and binds buyer wallet; stores quote/order with immutable scene/product/listing revision/ownership/payout snapshots; signs fixed message once and stores nonce/key version/hash; frontend creates Ed25519 + purchase tx and buyer signs; chain validates, transfers and creates receipt; frontend submits signature; FastAPI fetches tx/receipt and checks error, program, payer, mint, exact transfers, reference and finality; then atomically marks paid and grants only approved entitlement. A wallet-returned signature is SUBMITTED, never proof of success.

If chain finalizes but DB update fails, retain finalized_unprocessed and retry idempotently; never demand another payment solely due SQL outage. Receipt PDA blocks same order on chain; DB unique constraints on order hash/signature and entitlement prevent service replay. A new auth for same order cannot bypass an existing receipt. Backend revocation only blocks server processing; it does not invalidate signed bytes on chain. Replacements must retain identical terms and reference until previous auth expires; changed terms require a new reference or separately approved on-chain revocation mechanism. Old auth remains executable until expiry unless signer/config version changes.

## 11. Testing, deployment, versions and references

The following was the original test plan. The Anchor program and local tests now exist; current local results are summarized below, while application and E2E coverage remains planned:

- **A. Configuration / Anchor:** successful init; second init; invalid mint owner/state; invalid token program; default keys; unauthorized config updates; treasury change; unauthorized/successful signer and role rotations; pause/resume authorization/state; config version overflow; prefunded PDA behavior under Anchor 1.1.2.
- **B. Authorization / Anchor:** valid authorization; bad signature; wrong signer/buyer/amount/mint/token program/recipient/program ID/config PDA/deployment domain; expired and overlong TTL; reused order; malformed/trailing data; wrong message length; missing/wrong Instructions sysvar; missing/wrong/non-adjacent Ed25519 instruction; multiple signatures; bad offsets, cross-instruction offsets and arithmetic overflow.
- **C. PDA / Anchor and cross-language:** known config/receipt vectors from Rust/TS/Python; bad seed/bump/program ID; duplicate order receipt; different references; wrong account owner/discriminator/version; noncanonical PDA.
- **D. Token / Anchor:** successful TransferChecked; insufficient balance; wrong mint/program; wrong source authority; destination wrong owner/mint/non-ATA; missing ATA; CPI error; reject Token-2022 and unsupported extensions.
- **E. Revenue / Anchor + FastAPI:** distinct creators; same creator; duplicate recipient aggregation/rejection; creator/platform collision; zero line; minimum amount; deterministic rounding vector; overflow; exact total conservation; invalid recipient amount; fail second/third transfer.
- **F. Atomicity / Anchor:** force each later CPI to fail; assert all earlier transfers and receipt account creation revert; retry is possible only while auth remains valid and receipt absent. Verify no partial state survives.
- **G. Application / FastAPI and E2E:** pending/final success, dropped tx, RPC outage, wrong/replayed signature/order, concurrent verification, finalized-chain/DB-failed recovery, exactly-one entitlement. E2E uses approved Devnet/mint/program/wallets only.

Anchor tests run in the local validator harness. As of 2026-11-26, `cargo test` reports 4 passed and 0 failed; the owner-supplied local-validator result reports 26 TypeScript tests passed and 0 failed. FastAPI tests use mocked/fixture RPC and remain unimplemented; E2E requires an approved environment and remains unrun. The program is local-only and has not been deployed.

Workspace toolchain verified 2026-11-26: WSL2 Linux x86_64, Bash. Local paths are omitted from this shared document.

| Tool | Version | Status |
| --- | --- | --- |
| solana / solana-keygen | 3.1.10 (Agave) | Available locally |
| Anchor CLI | 1.1.2 | Available locally |
| rustc / cargo | 1.89.0 / 1.89.0 | Pinned by `solana/rust-toolchain.toml` |
| node / npm | v24.10.0 / 11.6.1 | Available locally |
| pnpm / bun | unavailable | not on PATH |

Compatibility proposal: use Rust edition 2021, as shown in Anchor's official Rust client example; pin anchor-lang and anchor-spl both exactly 1.1.2; use compatible Solana granular crates v3; installed Solana CLI 3.1.10 matches the Anchor 1.1.x release recommendation. The pinned Rust 1.89.0 is the documented Anchor 1.x MSRV; SBF/platform-tools target compatibility is locally exercised by the validator build but should remain pinned in CI. Anchor TypeScript client `@anchor-lang/core` requires legacy web3.js v1 and legacy spl-token; it does not support web3.js v2. Node 24.10 exceeds documented 20.18 minimum. Existing Next app has no wallet packages. Proposed client uses matching Anchor TS client + web3.js v1 after wallet adapter peer review; do not mix v2 objects.

Deployment gates: approve product/mint/cluster/price/split/rounding/platform destination/finality/fee payer; approve 462-byte message and cross-language vectors, TTL, Ed25519 builder/parser and sysvar API, token support, program ID, authorities/upgrade policy, rent/privacy and DB recovery. Local test first; reviewed Devnet only; independently verify deployed program/config. Mainnet requires separate approval/audit.

Official references retrieved 2026-11-24:

- Anchor [installation](https://www.anchor-lang.com/docs/installation), [1.1.2 release notes](https://www.anchor-lang.com/docs/updates/release-notes/1-1-2), [changelog](https://www.anchor-lang.com/docs/updates/changelog), [TypeScript client](https://www.anchor-lang.com/docs/clients/typescript).
- Anchor [account constraints](https://www.anchor-lang.com/docs/references/account-constraints), [account space](https://www.anchor-lang.com/docs/references/space), [CPI](https://www.anchor-lang.com/docs/basics/cpi), [TransferChecked](https://www.anchor-lang.com/docs/tokens/basics/transfer-tokens), [extensions](https://www.anchor-lang.com/docs/tokens/extensions).
- Solana [core](https://solana.com/docs/core), [PDA accounts](https://solana.com/docs/core/pda/pda-accounts), [PDA derivation](https://solana.com/docs/core/pda/pda-derivation), [constants](https://solana.com/docs/core/constants-reference), [Ed25519 precompile](https://solana.com/docs/core/programs/precompiles), [instruction introspection](https://solana.com/docs/core/instructions/instruction-introspection), [token transfer](https://solana.com/docs/tokens/basics/transfer-tokens), [Token Extensions](https://solana.com/docs/tokens/extensions), [payments](https://solana.com/docs/payments/how-payments-work).

Exact helper names in Solana 3.x sysvar parsing and exact target platform-tools pairing are unverified until future dependency pins/build. No tool was installed or changed. Nothing is Approved; product and technical decisions remain Pending.
