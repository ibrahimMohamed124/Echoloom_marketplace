# Echoloom Payments Decisions Proposal

**Status: Proposed — awaiting owner approval for every decision below.** This proposal authorizes no deployment, mint creation, token distribution, external RPC use, or real-fund transaction. Any implementation defaults remain configurable and are not approved product policy.

## Decision 4 — cluster and payment token

**Options:** Devnet with a project-created test mint; Devnet with an existing test USDC mint; or local validator only until a later network decision.

**Recommended default:** Devnet only, using a project-created classic SPL Token mint with six decimals. The default Devnet RPC endpoint is `https://api.devnet.solana.com`; the endpoint must be configurable so an owner-selected provider can be used. A provider change may change the RPC service, but must never change the configured cluster. Before quote preparation, transaction preparation, submission, verification, or reconciliation, compare the endpoint's genesis hash with the configured Devnet genesis hash and fail closed on mismatch. Do not silently fall back to another cluster.

**Provisioning proposal:** use the Solana Devnet faucet/airdrop for Devnet SOL needed for fees and rent. A controlled operator then creates a classic SPL mint with six decimals, creates buyer and recipient token accounts, and mints test units. A documented project faucet/provisioning script may distribute only these Devnet test tokens. Token-2022 must be rejected. No key material should be stored in the repository or printed by provisioning tools.

The operator must verify `payment_mint.decimals == 6` before calling `initialize_marketplace`. Backend configuration and transaction preparation must independently reject any configured or observed payment mint whose decimals differ from six. The current Anchor initializer does not explicitly enforce six decimals; before deployment or any actual initialization, the Anchor program should enforce `payment_mint.decimals == 6` inside `initialize_marketplace`. This is a security-sensitive implementation dependency because mint decimals determine the meaning of every integer minor-unit price and transfer. No Anchor code change is authorized in this Phase A task.

The mint authority must be a dedicated Devnet-only authority, distinct from the backend payment authorization signer and all production secrets. Two authority policies are possible: retain it under restricted operator/secret-manager custody to permit controlled refills, accepting the risk of unlimited test-token issuance; or revoke it after initial minting, fixing supply but preventing further refills. **Proposed default:** retain it only for the Devnet prototype under restricted custody, then review revocation before any wider test distribution. The freeze authority should be absent/revoked by default. Keeping a freeze authority can let its holder freeze buyer or recipient accounts and block payment transfers; omitting/revoking it removes that control but also prevents emergency unfreezing.

`initialize_marketplace` stores the payment mint in the singleton config, and the program has no mint-update instruction. Changing only a backend setting would make backend transactions disagree with the on-chain config and fail validation. Replacing the mint therefore requires a new program/config deployment and migration of users; it is not an operational setting change. The fixed mint rule also prevents an operator from silently redirecting purchases to a different asset.

**Alternatives and risks:** an existing Devnet test USDC mint offers familiar labeling but requires independent provenance verification and depends on a third-party mint; local validator only avoids public RPC but does not exercise a public Devnet endpoint. Public Devnet RPC can be rate limited or unavailable. Custom test tokens have no real value and must never be labeled as USDC.

**Code that depends on this:** cluster/genesis and RPC settings, operator mint-decimal verification, backend configuration and transaction-preparation checks, the proposed security-sensitive Anchor six-decimal constraint in `initialize_marketplace`, bootstrap runbook, quote display, token-account preparation, verifier/reconciler, frontend network handling, and payment tests.

## Finality for access grants

**Options:** grant entitlement at `confirmed`; or wait for `finalized` while reporting a pending state.

**Recommended default:** require `finalized` before granting entitlement. Pending transactions never unlock content. Poll every 2 seconds for the first minute, then back off to no more than every 10 seconds. After five minutes, stop the foreground wait and leave the order pending for reconciliation. An RPC timeout or unavailable endpoint is not proof of transaction failure. A dropped or expired transaction grants no entitlement; mark it expired/rejected only after reconciling signature status and the receipt PDA, and only when the result is sufficiently established. If the state remains ambiguous, keep the order pending. A finalized failed transaction grants nothing.

Reconciliation must resume the existing order and signature association, check the on-chain receipt and transfer evidence, and commit an entitlement idempotently. It must never ask the buyer to pay again solely because the database or RPC timed out, submit a second payment for an unresolved order, or create a second grant. A new quote is appropriate only after the old transaction is established as not landed and the old authorization can no longer execute.

**Risks:** finality takes longer than confirmation and RPC lag can prolong a pending display; granting at `confirmed` risks a reorg and access without durable payment. Incorrectly treating timeout as failure can prompt duplicate payment.

**Code that depends on this:** order states, status endpoint, verifier, reconciliation, unique order/signature constraints, exactly-once entitlement grant, frontend polling/resume behavior, and finality tests.

## Paid pack, price, and quote lifetime

**Options:** sell a fixed sentence allowance for one scene; propose another pack; or defer paid checkout. The earlier five-direction purchase model is superseded and is not the current product proposal.

**Recommended default:** the latest free-use rule remains 40 AI-generated sentences per non-demo scene. Each successful paid purchase adds exactly 40 sentences to that same scene. Purchases are repeatable and cumulative. Demo-scene exemption remains intact. A purchase does not grant a global balance, unlock a different scene, or change the free allowance. Propose a test price of **1,000,000 minor units** (1.000000 token at six decimals) per pack; it is not a production price and requires owner approval. Quote expiry is **900 seconds (15 minutes)**. On-chain authorization expiry must satisfy `now < exp <= now + 1800` at execution, with backend/cluster clock synchronization.

Quote expiry limits how long an authorization may be used to make a purchase. It does not expire or remove an entitlement that was already earned from a finalized, verified purchase. The server derives the scene, product, price, payout terms, and eligibility. A verified payment grant adds 40 to that scene's durable server-side allowance. Preserve the existing 40-sentence preview, demo exemption, read filtering, and HTTP 402 when no free or paid allowance remains; wallet connection or client state cannot grant access.

**Risks:** the pack and price are proposed commercial rules. Repeat purchases require cumulative allowance accounting, and old scene content must remain protected by server-side read filtering.

**Code that depends on this:** product/hash, configurable quote price and TTL, order snapshot, entitlement/access accounting, English and Chinese UI copy, and quote/entitlement tests.

## Payout split, integer allocation, aggregation, and eligibility

**Options:** apply 45%/45%/10% to a scene with two eligible creator payout snapshots; choose another split; or defer paid checkout for unsupported cast types.

**Recommended default:** for every gross amount expressed as an integer number of token minor units, calculate the conceptual allocations using integer arithmetic only:

```python
creator_a_amount = (gross_amount * 45) // 100
creator_b_amount = (gross_amount * 45) // 100
platform_amount = gross_amount - creator_a_amount - creator_b_amount
```

The platform receives all rounding remainder. This construction guarantees conservation because the platform amount is defined as gross less both creator amounts; therefore `creator_a_amount + creator_b_amount + platform_amount == gross_amount` exactly, without floating-point arithmetic.

Each conceptual allocation must be positive before wallet aggregation. Since `floor(45*gross/100)` is zero for gross 1 or 2 and positive starting at gross 3, the minimum gross amount under this rule is **3 minor units**. Reject quotes below that threshold and reject any allocation whose creator amount is zero. This is an economic validation rule: all three economic participants must receive positive value. It is separate from the on-chain account-count rule, which permits 1–3 recipient lines after wallet aggregation.

| Gross minor units | Creator A | Creator B | Platform | Result |
| ---: | ---: | ---: | ---: | --- |
| 1 | 0 | 0 | 1 | Reject: both creator allocations are zero |
| 2 | 0 | 0 | 2 | Reject: both creator allocations are zero |
| 3 | 1 | 1 | 1 | Accept |
| 10 | 4 | 4 | 2 | Accept; rounding remainder goes to platform |
| 101 | 45 | 45 | 11 | Accept; rounding remainder goes to platform |

Two verified creator payout-wallet snapshots are required. Their wallet addresses may be identical. Quote payout addresses must come from the applicable stored listing/revision snapshots, not client input. Binding a new wallet must not rewrite historical `ListingRevision` snapshots; a later revision may snapshot the newly verified wallet. If either required creator wallet is absent or unverified, reject paid checkout. Never redirect a missing creator allocation to the platform treasury. Private-cast scenes without eligible creator payout wallets, and mixed scenes lacking two eligible creator snapshots, are not eligible for paid checkout under this proposal.

After computing all three positive conceptual allocations, aggregate allocations by identical public key using raw public-key bytes as the identity. Sum every allocation for each key, sort the resulting distinct recipients by raw public-key bytes, then build the payout lines. Each final line must be strictly positive; there must be 1–3 lines; and their sum must equal gross. These cases follow the same procedure:

1. **Creator A and B have different wallets:** two creator lines and a platform line if all three keys differ; sort the three lines.
2. **Creator A and B share a wallet:** combine both creator allocations into that wallet's line; normally this leaves one creator and one platform line.
3. **Creator A equals the platform treasury:** combine Creator A and platform allocations; normally two lines remain.
4. **Creator B equals the platform treasury:** combine Creator B and platform allocations; normally two lines remain.
5. **All three allocations resolve to one wallet:** produce one line for the gross amount.

The same grouping rule handles any additional equality among those cases. Aggregation changes only the number of on-chain recipient lines; it does not change the underlying 45%/45%/10% economic allocations. Where a creator wallet equals the treasury, the resulting on-chain transfer to that address cannot distinguish how much was economically allocated to the creator versus the platform.

**Risks:** assigning rounding remainder to the platform gives it minor-unit dust. Requiring two verified snapshots limits initial eligibility to scenes backed by two monetizable creator roles. Wallet changes must not rewrite a quote or historical listing revision.

**Code that depends on this:** integer payout calculator, minimum-price validation, quote eligibility and immutable snapshots, wallet verification, listing revision creation, aggregation/sorting, user-facing eligibility errors, and payout tests.

## Treasury enforcement

**Backend enforcement:** the backend must always compute a positive platform allocation and include it in aggregation before signing payout lines, even if that allocation merges into a creator's identical wallet.

**On-chain enforcement:** the current Anchor program does not independently guarantee that the configured treasury is a recipient. It validates the signed payout lines but does not require `MarketplaceConfig.platform_treasury_owner` in them.

**Options:** keep treasury inclusion as a backend-signer invariant; or add a `validate_payouts` check requiring the configured treasury owner to appear among active payout owners.

**Recommended default:** propose adding the on-chain check before deployment. It provides defense in depth against a backend signer omission. A creator/treasury address collision still counts as treasury inclusion, but the receipt and transfer cannot identify the split between those economic roles. This recommendation remains unapproved; do not modify Anchor code under this Phase A proposal.

**Risks:** requiring treasury inclusion constrains future platform-free products and treasury changes during outstanding quotes; backend-only enforcement leaves omission risk concentrated in the trusted signer.

**Code that depends on this:** future Anchor `validate_payouts` change and tests, quote/signer checks, treasury rotation policy, and config-version handling.

## Buyer versus recipient and creator self-purchase

**Options:** reject only when the buyer wallet equals a payout recipient; or also reject creator self-purchases using the authenticated account's relationship to the scene.

**Recommended default:** enforce both checks separately before issuing/signing a quote:

1. Reject if the buyer's bound wallet equals any final aggregated payout recipient. The current program also rejects a buyer pubkey in payout lines, so this check avoids a transaction that the program will reject.
2. Reject a creator buying their own scene by checking the authenticated account's ownership/creator relationship to the scene, even if they try to use a different wallet.

**Risks and limitation:** local-account authentication cannot reliably establish whether two separate accounts belong to the same real-world person. These checks do not prevent all Sybil, multi-account, or alternate-identity abuse. Do not treat wallet binding as proof of a unique human, and do not introduce a new identity system as part of this proposal.

**Code that depends on this:** quote authorization, wallet/account association, scene ownership checks, error mapping, and self-purchase tests.

## Local-account identity and anti-abuse limits

**Options:** retain the current local cookie account as prototype identity and document its limits; or separately scope a future external identity/anti-abuse system.

**Recommended default:** retain current authentication for this integration as prototype-only. A wallet challenge proves key control for that challenge; it does not prove unique identity, prevent Sybil accounts, establish legal identity, or make per-account free-scene quotas resistant to farming. No new authentication system is proposed here.

**Risks:** users can create multiple local accounts and wallets; the current identity system is not a hardened hosted identity or anti-abuse service.

**Code that depends on this:** wallet challenge wording, account-wallet binding, rate limits, abuse monitoring, product copy, and future identity design.

## Approval record

All seven decisions above remain **Proposed — awaiting owner approval**. The owner should approve or amend each independently before the defaults become product policy. No deployment or real-fund operation is authorized by this document.
