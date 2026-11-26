# Echoloom Solana Decision Register

**Review required.** Product-owner selections in ../project/HACKATHON_CONTRACT.md await Solana-developer review. Nothing in this register is approved.

| Decision | Proposed option | Alternatives | Reasoning | Status | Responsible developer |
| --- | --- | --- | --- | --- | --- |
| Application boundary | Retain Next.js/FastAPI/SQLAlchemy/Alembic/scene stack; add Solana separately. | Replace backend or chain-first rewrite. | Matches repository; avoids unrelated restructuring. | Proposed | Application/AI |
| Program stack | Anchor Framework and Rust. | Native Rust or other framework. | Requested target and isolated toolchain. | Proposed | Solana |
| Token | USDC pending exact mint/token program/decimals. | Other SPL or custom test token. | Requested proposal; exact token open. | Pending | Shared; product owner chooses |
| Cluster | Choose environment; Devnet candidate, not approved final. | Local only, Testnet, later Mainnet. | Contract leaves cluster open. | Pending | Shared; Solana proposes |
| Mint/decimals/program | Confirm per cluster; integer minor units. | Existing test USDC, custom mint, alternate token. | Addresses and decimals vary. | Pending | Solana proposes; both approve |
| RPC | Select provider and fallback/rate policy. | Public, commercial, multiple/indexer. | Cost, trust and availability unresolved. | Pending | Solana |
| Free preview | Preserve latest 40 generated sentences/non-demo scene/all casts. | Historical trial or Marketplace-only rules. | Latest contract supersedes old assumptions. | Proposed | Application/AI; shared |
| Paid entitlement | Define purchase scope and private/mixed/published eligibility. | Historical five-direction pack, sentence pack, defer. | Latest rule does not decide paid scope. | Pending | Shared; product owner owns policy |
| Price | No amount; agree integer minor-unit price. | Illustrative 1.00 test USDC or other. | Contract calls 1.00 illustrative only. | Pending | Product owner; shared |
| Quote authority | FastAPI immutable quote/order with buyer, product, snapshots, mint, amount, expiry/reference. | On-chain catalog or other protocol. | App owns policy; program still needs verifiable terms. | Proposed | Shared |
| Program authorization | Select registry, backend-signed short-lived authorization or other verifiable model; reference alone insufficient. | Caller-supplied terms plus server check. | Protect direct calls; signer adds risk. | Pending | Shared; Solana leads |
| Order reference | Unique opaque reference maps one-to-one to order/receipt; finalize before fixtures. | UUID, hash, sequence, order ID. | Replay namespace, PDA limits, privacy. | Pending | Shared |
| Split | 45/45/10 only a product-owner proposal for eligible two-third-party-listing purchase. | Other split, platform-only, none, cast-specific. | Teammate approval pending; cast rules unresolved. | Proposed | Product owner proposes; both approve |
| Duplicate recipient | Aggregate same destinations and conserve total. | Multiple transfers or reject duplicates. | Contract asks for aggregation; platform collision/rounding open. | Proposed | Shared; Solana implements |
| Rounding | Agree integer remainder policy. | Reject, fixed allocation, largest remainder. | Percentages may not divide minor units. | Pending | Shared; product owner approves |
| Creator wallet | Server-verified wallet snapshotted at quote/revision. | Publish-supplied, mutable latest, on-chain registry. | Current wallet optional; publishing writes null. | Proposed | Application/AI; Solana review |
| Wallet binding | Expiring single-use domain-bound signature tied to local account; decide recovery/login relation. | Wallet-only, local only, external identity. | Login is prototype; key proof is not unique-person proof. | Proposed | Application/AI |
| Wallet support | Wallet Standard-compatible; test Phantom and Solflare. | Vendor-specific or wider set. | Requested, package/browser validation needed. | Proposed | Solana; shared UX |
| Payout | Prefer direct atomic SPL payouts; no escrow/custody proposed. | Escrow, custody, off-chain settlement. | Avoids holding funds; requires agreement. | Proposed | Shared |
| Escrow/custody | Excluded; separate explicit design/authorization. | Program/app custody. | Scope excludes custody. | Proposed | Shared |
| Instructions | Evaluate initialize_marketplace, update_marketplace_config, purchase_scene. | Other/fewer instructions, immutable config. | Concepts are not final interfaces. | Proposed | Solana |
| Config/treasury | Consider config PDA; separate treasury only if needed. | Separate PDAs or immutable config. | Avoid extra accounts; authority is sensitive. | Proposed | Solana; shared |
| Receipt PDA | Consider domain-separated order-reference PDA; decide fields/size/payer/retention/evidence. | Event-only, account+event, DB/signature. | Replay protection has rent/privacy/lifecycle costs. | Proposed | Solana; shared |
| Program ID | Reserve/review per cluster before deployment. | Dev key or release process. | Affects PDA/verifier configuration. | Pending | Solana |
| Config/upgrade authority | Explicit roles; review multisig/timelock/rotation/emergency. | Single key, multisig, renounce upgrade. | Compromise/loss affects funds and behavior. | Pending | Shared; Solana leads |
| Finality | Server returns pending until agreed threshold; reconcile. | Confirmed or finalized. | Contract requires verification but picks no level. | Pending | Shared |
| Replay/idempotency | Unique DB order/signature, atomic grant; unique receipt reference if adopted. | Signature-only/order-only. | Contract requires replay rejection and one-time access. | Proposed | Application/AI + Solana |
| Entitlement consistency | SQL grant only after verification; idempotent recovery. | Direct access from receipt or optimistic status. | SQL and Solana cannot share transaction; AI access is server-side. | Proposed | Application/AI |
| Database | SQLite prototype only; review concurrent production store before public launch. | Keep SQLite or migrate before prototype. | Local app is not public concurrency guarantee. | Pending | Application/AI |
| Secrets/RPC | Managed server-side secrets; never browser/repo. | Public RPC or alternative signer. | Signer requires access control and rotation. | Proposed | Application/AI; Solana ops |

## Approval record

Record reviewer, date and decision IDs after explicit review. Leave status Pending or Proposed until then.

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

All business decisions in the register remain Proposed/Pending until the product owner explicitly records approval. The latest 40-free-sentence Scene behavior remains unchanged.
