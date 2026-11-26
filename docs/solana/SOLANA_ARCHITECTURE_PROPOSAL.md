# Echoloom Solana Integration Architecture Proposal

**Status: review proposal only.** This is architecture documentation, not approval or implementation. Product-owner choices await Solana-developer review. Nothing is Approved.

## Executive summary

Retain the existing Next.js, FastAPI, SQLAlchemy/Alembic and scene stack. Propose a separate future solana/ tree for Anchor/Rust. FastAPI owns identity binding, immutable quotes/orders, chain verification and server-side access grants. Anchor, if approved, enforces agreed on-chain payment invariants and atomic SPL Token payouts. The wallet signs; it is not the source of prices, payment status or entitlement.

USDC is proposed, pending cluster, exact mint and decimals. The latest contract decision is 40 generated sentences free per non-demo scene for all casts. It supersedes historical first-scene trial and Marketplace-only metering assumptions. 45/45/10 remains a product-owner proposal for eligible purchases involving two third-party published listings; teammate approval and private/mixed cast rules are unresolved. Historical five-direction packs do not settle the paid product under the latest preview rule.

## Existing architecture assessment

- web/ is Next.js 16 / React 19 / TypeScript. The layout mounts AppChrome; clients use same-origin /api. package.json has no wallet dependency.
- src/echoloom/api.py registers local accounts, creator, rehearsal and marketplace routes. local_accounts.py uses local username/password plus a session cookie, not public verified identity or Sybil resistance.
- marketplace routes/services implement public listings and owner-checked publish/unpublish. MarketplaceCreator links to local accounts; payout wallets are optional. CharacterListing.monetization_enabled is currently false.
- ListingRevision preserves profile/portrait/public-data versions and an optional payout-wallet snapshot. Normal publishing stores null. Public DTOs exclude payout and private profile details. No payment quote/order/receipt API or paid-entitlement model exists.
- scene_access.py enforces a server-side 40-generated-sentence preview for every non-demo scene and gates reads/exports past the cap. Checkout availability is false. SceneAccess, SceneTrialClaim, SceneUsage and Alembic 0008 retain older quota schema; current access code cannot grant paid access.
- Alembic 0006 adds marketplace records; 0007 makes wallet fields optional and separates monetization from publishing; 0008 adds prior scene-access tables. There is no payment migration.
- Scene/AI orchestration uses rehearsal services and LangGraph. SQLite/local-account assumptions are prototype limits, not a public payment concurrency design.
- docs/project/HACKATHON_CONTRACT.md preserves history; its final 40-sentence rule supersedes older assumptions and says wallet verification, checkout, receipt verification and paid entitlements are not implemented.

No existing modules should be moved and no behavior should change for this proposal.

## Proposed architecture and responsibilities

```mermaid
flowchart LR
  W[Next.js UI and Wallet Standard] -->|quote, signature, status| A[FastAPI payment domain]
  A --> D[(SQL orders and entitlements)]
  A -->|RPC read and verify| R[Solana RPC]
  W -->|sign and submit| R
  R --> P[Anchor program]
  P -->|atomic SPL Token CPI| T[Buyer and recipient token accounts]
  A --> S[Existing scene access and AI services]
```

### Frontend (future)

Add Wallet Standard-compatible connection/disconnection; test Phantom and Solflare subject to package/browser review. A domain/origin-bound signed challenge binds key control to an existing account; it does not prove payment or unique human identity. Display server quotes and recipients; request transaction preparation and wallet signing; show status only from FastAPI verification. Never grant access from browser state or wallet callback.

### FastAPI (future)

Verify expiring, single-use wallet nonces and bind to the authenticated account. Decide recovery and whether wallet login supplements/replaces local login. Own quote/order creation and immutable snapshots: scene/product, listing revisions, ownership, verified payout wallets, mint, integer amount, expiry and unique reference. Reject browser-supplied price, recipients and paid flags.

Separate product/payment services from the Solana RPC/program adapter. Verify payer, program/instruction, successful execution, mint/token program, exact totals and recipients, reference/receipt, and agreed finality against stored quote. Track replayed signatures/references. In one SQL transaction, mark paid and grant the approved entitlement once. Make retries/reconciliation safe if chain confirmation succeeds but DB writing fails. Scene access and AI quotas stay server-side.

### Anchor proposal

Evaluate conceptual instructions initialize_marketplace, update_marketplace_config and purchase_scene; names/accounts are not final. Program responsibilities may include configured mint, buyer signer, token-account constraints, unique receipt, approved payout constraints and atomic CPI transfers. It does not own catalog, AI or SQL entitlements.

The program needs a trusted source for quote terms and payout snapshots. Evaluate an on-chain registry, backend-signed short-lived authorization, or another design with server-side quote matching. A reference alone is not authorization; arbitrary recipient accounts cannot prove a backend snapshot. Any backend signing key adds operational risk. Use integer minor units, checked arithmetic, canonical token program and agreed aggregation/rounding; failed payout or receipt creation must revert atomically.

## Candidate accounts and PDAs

Labels are conceptual, not finalized seeds or layouts.

| Concept | Candidate | Purpose and questions |
| --- | --- | --- |
| Marketplace config | Singleton PDA | Mint, decimals source, split, platform destination, authorities, pause/version; decide mutable fields and rotation. |
| Purchase receipt | PDA using domain-separated unique order reference/hash | Buyer, mint, total, canonical recipients, reference and slot; decide size, rent payer, privacy and retention. |
| Order reference | Value committed by receipt | One-to-one server order mapping and replay namespace; bounded/unique; not authorization by itself. |
| Treasury config | Config fields or separate PDA | Platform destination; separate only if lifecycle needs it. Config is not custody. |
| Token accounts | Buyer source and recipient accounts | Validate token program, mint, owner and authority. Direct payouts avoid Echoloom escrow balance. |

Program validates PDA derivation, seeds, bump and owners. FastAPI independently validates receipt program/owner/version/fields and order mapping.

## Payment flow

```mermaid
sequenceDiagram
  actor Buyer
  participant Web as Next.js
  participant API as FastAPI
  participant DB as SQL database
  participant Wallet
  participant Chain as Anchor and Solana RPC
  Buyer->>Web: Select approved access product
  Web->>API: Request quote
  API->>DB: Store immutable order and snapshots
  DB-->>API: Quote and reference
  API-->>Web: Quote and transaction plan
  Web->>Wallet: Request signature
  Wallet-->>Web: Signed transaction
  Web->>Chain: Submit transaction
  Chain-->>Web: Signature
  Web->>API: Submit signature and reference
  API->>Chain: Fetch transaction, receipt and finality
  Chain-->>API: Chain evidence
  API->>DB: Atomically consume order and grant once
  API-->>Web: Verified status and access
```

Submission is pending, not paid. Reconciliation handles chain-finalized/DB-failed cases without repayment or duplicate grant.

## Boundaries and repository structure

**Application/AI developer:** catalog, creator listings, scene creation/casting, account binding, quote/order, database, verification orchestration, entitlements, quotas and recovery.

**Solana developer:** Anchor program, Wallet Standard support, transaction construction boundary, SPL Token CPI, atomic payout, receipt/PDA design, authorities and Devnet tests.

**Shared:** payment contract, APIs/fixtures, reference and receipt semantics, account/PDA review, finality/replay rules and E2E.

The repository already separates web, Python, Alembic and docs. A separate solana/programs/echoloom_marketplace/ tree is justified. A Python payments package may be considered later if warranted; do not reorganize current files.

## Security review

| Control | FastAPI/database | On chain |
| --- | --- | --- |
| Wallet proof | Domain/origin/purpose nonce, expiry, single use; account binding and recovery | Require buyer signer for purchase |
| Mint/decimals | Quote configured mint; integer amounts; verify interpretation | Configured mint/token program, checked units |
| Buyer authorization | Match quote to bound wallet/order | Buyer signer controls source account |
| Payout snapshot | Verify wallet and pin listing revision in quote | Registry/authorized quote; passed accounts alone are insufficient |
| Duplicate recipient | Canonicalize/aggregate and conserve exact total | Enforce canonical set under approved trust model |
| Replay/idempotency | Unique order/signature; atomic state transition and grant | Unique receipt PDA/reference |
| PDA validation | Verify fetched program owner/version/fields | Validate seeds, bump and account owners |
| Authority/upgrades | Protect RPC/signing secrets and monitor config | Explicit init/config/quote/pause/upgrade authorities, rotation and emergency policy |
| Atomic payout | Compare each verified transfer with quote | CPI payouts and receipt in one atomic transaction |
| Finality | Pending until agreed threshold; handle RPC outages/forks/drops | Receipt is evidence; application chooses threshold |
| Concurrency/split-brain | DB uniqueness/transaction/reconciliation; SQLite prototype is not production concurrency | Receipt prevents duplicate reference; account locks serialize writes |

Solana and SQL cannot share one transaction. Persist evidence and reconcile idempotently. Also review CSRF, quote clock skew, rounding, RPC fallback, transaction size, logging and recipient display.

## Advantages, costs and unresolved questions

Advantages: preserves existing stack; separates business policy from RPC parsing; fixtures enable parallel work; on-chain payouts/receipts are inspectable; immutable quotes and snapshots reduce ambiguity.

Costs: cross-system reconciliation; authority, finality, token-account and RPC operations; possible quote-signing key or registry; multi-recipient account/size/compute cost; wallet availability variation; local account/SQLite limits; unsettled economics and product scope.

Team approval is needed for cluster, mint/token program/decimals, RPC, price/expiry/fee payer/finality; paid product under the 40-sentence rule and cast eligibility; split applicability and payout verification/rounding; direct payouts versus escrow; order-reference/authorization; receipt/PDA/retention; program ID, config and upgrade authority, multisig/timelock, pause/rotation; wallet nonce/recovery; DB concurrency/reconciliation.

Direct atomic payouts are proposed. Escrow/custody is excluded and not authorized. No proposal is approved without both developers' explicit agreement.
