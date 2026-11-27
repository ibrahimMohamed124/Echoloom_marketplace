# Echoloom Solana Decision Register

**Review required.** Product-owner selections in ../project/HACKATHON_CONTRACT.md await Solana-developer review. Nothing in this register is approved. Decision details and recommended defaults are in [PAYMENT_DECISIONS_PROPOSAL.md](PAYMENT_DECISIONS_PROPOSAL.md). All payment product/integration decisions below are **Proposed — awaiting owner approval**.

| Decision | Proposed option | Alternatives | Reasoning | Status | Responsible developer |
| --- | --- | --- | --- | --- | --- |
| Application boundary | Retain Next.js/FastAPI/SQLAlchemy/Alembic/scene stack; add Solana separately. | Replace backend or chain-first rewrite. | Matches repository; avoids unrelated restructuring. | Proposed — awaiting owner approval | Application/AI |
| Program stack | Anchor Framework and Rust. | Native Rust or other framework. | Requested target and isolated toolchain. | Proposed — awaiting owner approval | Solana |
| Token | Devnet project-created classic SPL test mint, six decimals; dedicated Devnet mint authority; no freeze authority by default. | Existing Devnet test USDC; local only. | Operator verifies six decimals before initialization; backend and transaction preparation reject other decimals; propose Anchor enforcement before deployment. Mint is immutable after initialization; Token-2022 unsupported; authority retention/revocation has supply-control trade-offs. | Proposed — awaiting owner approval | Shared; product owner chooses |
| Cluster | Devnet only for prototype. | Local only; Testnet; later Mainnet. | Provider changes must remain on configured Devnet; verify genesis before sensitive operations. | Proposed — awaiting owner approval | Shared; Solana proposes |
| Mint/decimals/program | Classic SPL mint with six decimals, configured before initialization. | Existing Devnet test USDC or another explicitly selected token. | Proposed security-sensitive Anchor check: require `payment_mint.decimals == 6` inside `initialize_marketplace` before deployment/actual initialization; current code lacks it. On-chain mint is immutable after initialization; replacing it requires a new program/config deployment. | Proposed — awaiting owner approval | Solana proposes; both approve |
| RPC | Configurable Devnet RPC; public endpoint `https://api.devnet.solana.com` as initial default. | Owner-selected Devnet provider. | Endpoint may change only if genesis still matches configured Devnet; no cluster fallback. | Proposed — awaiting owner approval | Solana |
| Free preview | Preserve latest 40 generated sentences/non-demo scene/all casts. | Historical trial or Marketplace-only rules. | Latest contract supersedes old assumptions. | Proposed — awaiting owner approval | Application/AI; shared |
| Paid entitlement | Each finalized, verified purchase grants exactly 40 additional sentences to the same eligible scene; repeatable and cumulative; demo exemption remains. | Defer or another pack. | Current free rule is 40 sentences per non-demo scene; quote expiry is 900 seconds and does not expire an earned entitlement. | Proposed — awaiting owner approval | Shared; product owner owns policy |
| Price | 1,000,000 minor units per +40 sentence pack at six decimals (test hypothesis). | Other integer price or defer. | Illustrative only; must be explicitly approved. | Proposed — awaiting owner approval | Product owner; shared |
| Quote authority | FastAPI immutable quote/order with buyer, product, snapshots, mint, amount, expiry/reference. | On-chain catalog or other protocol. | App owns policy; program still needs verifiable terms. | Proposed — awaiting owner approval | Shared |
| Program authorization | Fixed short-lived backend-signed authorization, as implemented locally. | Other verifiable authorization model. | Signer custody and correctness are security-critical. | Proposed — awaiting owner approval | Shared; Solana leads |
| Order reference | UUIDv4 hashed to the canonical 32-byte order reference. | Sequence or other opaque reference. | Replay namespace, PDA limits, privacy. | Proposed — awaiting owner approval | Shared |
| Split | 45/45/10 using integer minor units; each creator gets floor(gross × 45 / 100), and platform gets the remainder. Reject gross below 3 minor units. | Other split or defer. | All three conceptual allocations must be positive before aggregation; platform remainder makes allocations sum exactly to gross. | Proposed — awaiting owner approval | Product owner proposes; both approve |
| Duplicate recipient | Aggregate allocations for identical raw public keys, then sort final lines by raw key bytes. Creator wallets may be identical or equal treasury. | Multiple transfers or reject duplicates. | Aggregation changes line count, not economic percentages; treasury/creator collision is indistinguishable on-chain. | Proposed — awaiting owner approval | Shared; Solana implements |
| Rounding | Floor each creator's 45%; assign all integer remainder to platform. | Other deterministic minor-unit allocation. | Integer-only formula; final lines remain positive and conserve gross. | Proposed — awaiting owner approval | Shared; product owner approves |
| Creator wallet | Require two verified creator payout-wallet snapshots from applicable stored listing/revision data; wallet addresses may match. | Publish-supplied, mutable latest, on-chain registry, route missing share to platform. | Missing/unverified wallet or private/mixed scene without two eligible snapshots blocks checkout; historical revisions stay immutable. | Proposed — awaiting owner approval | Application/AI; Solana review |
| Wallet binding | Expiring single-use domain-bound signature tied to local account. | Wallet-only, local only, external identity. | Login is prototype; key proof is not unique-person proof. | Proposed — awaiting owner approval | Application/AI |
| Wallet support | Wallet Standard-compatible; support Phantom and Solflare. | Vendor-specific or wider set. | Package/browser validation needed. | Proposed — awaiting owner approval | Solana; shared UX |
| Payout | Direct atomic SPL payouts; no escrow/custody proposed. | Escrow, custody, off-chain settlement. | Avoids holding funds; requires agreement. | Proposed — awaiting owner approval | Shared |
| Escrow/custody | Excluded; separate explicit design/authorization. | Program/app custody. | Scope excludes custody. | Proposed — awaiting owner approval | Shared |
| Instructions | Use implemented `initialize_marketplace`, `update_marketplace_config`, and `purchase` interfaces. | Further interface changes. | Interfaces exist locally; deployment remains out of scope. | Proposed — awaiting owner approval | Solana |
| Config/treasury | Backend always includes platform allocation; propose requiring configured treasury among active payout owners on-chain. | Backend-only invariant. | Current program does not independently enforce treasury inclusion; collision with creator wallet merges economic allocations. | Proposed — awaiting owner approval | Solana; shared |
| Receipt PDA | Domain-separated order-reference PDA with fixed receipt layout. | Event-only, account+event, DB/signature. | Replay protection has rent/privacy/lifecycle costs. | Proposed — awaiting owner approval | Solana; shared |
| Program ID | Use verified current local ID for prototype configuration; deployment ID requires separate approval. | New per-environment ID or release process. | Affects PDA/verifier configuration. | Proposed — awaiting owner approval | Solana |
| Config/upgrade authority | Explicit roles; review multisig/timelock/rotation/emergency. | Single key, multisig, renounce upgrade. | Compromise/loss affects funds and behavior. | Proposed — awaiting owner approval | Shared; Solana leads |
| Finality | Require finalized before entitlement; pending does not unlock; reconcile timeouts and dropped/expired transactions idempotently. | Confirmed. | RPC timeout is not proof of failure; no entitlement without finalized verified purchase. | Proposed — awaiting owner approval | Shared |
| Replay/idempotency | Unique DB order/signature, atomic grant; unique receipt reference. | Signature-only/order-only. | Prevent duplicate processing and grants. | Proposed — awaiting owner approval | Application/AI + Solana |
| Entitlement consistency | SQL grant only after finalized verification; idempotent recovery. | Direct access from receipt or optimistic status. | SQL and Solana cannot share transaction; AI access is server-side. | Proposed — awaiting owner approval | Application/AI |
| Database | SQLite prototype only; review concurrent production store before public launch. | Keep SQLite or migrate before prototype. | Local app is not public concurrency guarantee. | Proposed — awaiting owner approval | Application/AI |
| Secrets/RPC | Server-side signer secret and configurable RPC; never browser/repo. | Public RPC or alternative signer. | Signer requires access control and rotation. | Proposed — awaiting owner approval | Application/AI; Solana ops |

## Approval record

Record reviewer, date and decision IDs after explicit review. The statuses above are standardized as **Proposed — awaiting owner approval**; none is approved.

## Local implementation decisions (2026-11-25)

These are technical choices made to produce the requested local prototype. They do not approve a product, production network, mint, price, payout policy, or deployment.

| Technical choice | Implemented behavior | Decision status |
| --- | --- | --- |
| Bootstrap authentication | Build-time `ECHOOLOOM_BOOTSTRAP_AUTHORITY`, strict 32-byte nonzero validation, immutable generated program constant; first caller cannot select itself. | Implemented locally; production value pending |
| Program ID | Anchor-generated local ID synchronized in code, config, and IDL. | Local only; deployment ID pending |
| Purchase authority | Fixed 462-byte Backend Ed25519 authorization; transaction buyer separately signs token debit. | Implemented locally; signer custody approval pending |
| Purchase data source | No purchase instruction args; all commercial terms parsed from the verified preceding Ed25519 instruction. | Implemented locally |
| Recipient account slots | Three fixed writable accounts; active canonical classic-token ATA; inactive sentinel is buyer source. | Implemented and IDL-generated |
| Pause invalidation | Both pause and resume increment config version. | Implemented locally |
| PDA prefunding | System-owned zero-data PDA is rent-topped-up, allocated, and assigned with signed seeds. | Implemented locally |
| CPI restriction | Runtime stack height must equal transaction-level height; separate local test wrapper validates rejection. | Implemented and tested locally |
| Test status | Local validator run on 2026-11-26 passed all 6 integration tests, including the one-recipient payout, atomic rollback/retry after a frozen-recipient failure, and CPI rejection. | Local validation passed; production/release approval remains pending |

All payment decisions in the register remain **Proposed — awaiting owner approval** until the product owner explicitly records approval. The latest 40-free-sentence Scene behavior remains unchanged.

## Local implementation decisions (2026-11-26, pre-deploy review)

| Technical choice | Implemented behavior | Decision status |
| --- | --- | --- |
| Authorization lifetime cap | Raised from 900 to 1800 seconds so a 15-minute Quote leaves clock-skew margin. | Implemented locally; value still provisional |
| Platform treasury | Stored and updatable, not enforced by `purchase`; proposal recommends adding enforcement before deployment. | Proposed — awaiting owner approval |
| Buyer as recipient | Program rejects buyer in payout lines; backend must reject buyer/creator self-purchase at quote time. | Proposed — awaiting owner approval |
| Negative-case tests | Added `purchase rejects invalid authorizations, accounts and payouts` to the TS suite. An isolated fresh-workspace run after synchronizing its generated local program ID passed all 26 TypeScript tests, 0 failed, including this block; the earlier 6-test run remains historical. | Local validation passed; production/release approval remains pending |
