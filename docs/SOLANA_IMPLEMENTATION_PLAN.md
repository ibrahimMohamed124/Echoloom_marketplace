# Echoloom Solana Integration Implementation Plan

**Planning only.** Conditional on explicit architecture and decision approval. No code, dependencies, toolchain setup or deployment is authorized.

## Ordered phases and ownership

| Phase | Work / exit artifact | Owner |
| --- | --- | --- |
| 0. Approve | Resolve register: paid product, mint/cluster, trust, finality and payout. Record explicit agreement. | Both; product owner for product policy |
| 1. Contract | Version APIs, order/reference, amounts, receipt and transitions; approve valid/invalid JSON fixtures. | Shared |
| 2. Program design | Finalize instructions, accounts, PDAs, authorities, token and payout; threat review. | Solana; shared review |
| 3. App design | Wallet binding, quote/order, DB uniqueness/transactions, verifier and recovery; separate quota policy. | Application/AI; shared review |
| 4. Parallel work | Anchor/tests and app API/domain/DB/RPC verifier use same fixtures. | Solana and Application |
| 5. Local integration | Test signing, submission, pending/success/failure, expiry, replay, retry and recovery. | Shared |
| 6. Devnet | Deploy only approved config; validate real transactions, receipts, RPC and recovery. | Solana leads chain; Application backend |
| 7. Acceptance | Positive/negative E2E and authority/runbook review. Mainnet excluded. | Shared |

## Dependencies and tools (proposals only)

Pin compatible versions after approval; install nothing during preparation. Candidates: Rust, Solana CLI/local validator, Anchor CLI/framework and SPL Token libraries; Wallet Standard-compatible browser integration compatible with Next.js 16/React 19 (evaluate Phantom/Solflare); Python 3.12-compatible RPC client or typed adapter and transaction parser; Anchor harness, approved Devnet wallets/token provisioning, RPC endpoints and managed secret storage if a quote signer is chosen; separate lockfiles/CI and IDL versioning.

## Expected future files (not created)

```text
solana/Anchor.toml
solana/Cargo.toml
solana/programs/echoloom_marketplace/
solana/tests/ and solana/fixtures/
src/echoloom/payments/{schemas,service,verifier,chain_adapter,models,routes}.py
alembic/versions/<reviewed payment schema>
web/components/{solana-wallet-provider,payment-checkout,solana-payment-api}.*
```

Exact layout requires review. Do not move existing modules. Generated IDL is not product-policy source.

## API contracts to agree

1. Wallet challenge: nonce/challenge ID, domain/origin/purpose, issue/expiry, server account binding, single use.
2. Wallet binding: wallet, challenge ID, signed message/signature; server-confirmed result, never a client verified flag.
3. Quote: server-selected product/scene, quote/order IDs, buyer, cast/listing/revision/owner/payout snapshots, mint/decimals, integer total, aggregated lines, expiry, unique reference and version/hash.
4. Preparation: serialized transaction or typed plan; specify whether a backend authorization signature is required and what it authorizes.
5. Submission/verification: signature/reference; pending/paid/rejected, reason/time; same-order retry idempotent, mismatches rejected.
6. Status/access: authenticated buyer reads server-derived order/access; client status cannot grant access.

Agree auth, validation, idempotency, status codes, versioning and finality before coding.

## JSON fixtures

Define deterministic, secret-free quote/order, buyer and cast snapshots, payout snapshots, mint/decimals, integer amount, aggregated recipients, expiry/reference; and transaction/program/cluster/signature/payer/instruction/accounts/token transfers/receipt/slot/commitment/result.

Include valid finalized, pending, failed, wrong payer/mint/token program/total/recipients/reference/program/PDA, stale quote, missing/extra/duplicate recipient, replayed signature/reference, malformed data, dropped/reorged, RPC timeout, concurrent verification and chain-finalized/DB-failed cases. Include rounding for distinct/same creator wallet, platform collision, zero/smallest-unit lines and indivisible percentages. Decide remainder policy first. Placeholder keys are not live addresses or credentials.

## Testing and Devnet

After approval, Anchor tests cover config/authority, mint/program, payer/source owner, PDA validation, quote authorization, exact totals, duplicate receipt/aggregation, atomic CPI rollback and pause/upgrade assumptions. Use a local validator and compare receipt decoding to fixtures.

Application tests cover nonce expiry/replay/binding, immutable quote, verifier vectors, DB uniqueness under concurrency, exactly-once grant and recovery after chain success/DB failure. Preserve existing preview absent approved product change.

After local validation, confirm Devnet mint/decimals/token program, token provisioning and RPC; deploy with reviewed authorities and independently inspect program/config; run wallet transactions and invalid/replay/pending/recovery cases; retain sanitized signatures, slots and fixture versions. Keep keys out of repository/browser. Stop at Devnet; Mainnet is separately authorized.

## Acceptance criteria and ownership

- Wallet flow and signed challenge reject expiry/replay.
- Server quote pins product, buyer, amount, mint, recipients, snapshots, expiry and reference.
- Program cannot receipt unauthorized buyer/mint/amount/recipients/order; payout and receipt are atomic.
- FastAPI verifies terms/finality, keeps pending pending, rejects mismatch/failure/replay.
- Concurrent verification yields one paid order and entitlement; DB failure reconciles without repayment/double grant.
- 40-sentence preview and AI quotas remain server-side; paid scope matches approved contract.
- Fixtures and program/app/browser checks pass; no secrets leak; authorities/runbook match approval.

Application/AI owns account binding, quote/order API/DB, verifier orchestration, entitlement, quota and reconciliation. Solana owns Anchor, SPL CPI, PDAs/receipt, authority, transaction-construction support and Devnet tests. Shared owns product/API/fixtures, trust/finality, payout agreement, threat review and E2E.

Before implementation, both developers approve architecture; define paid access under latest 40-sentence rule and cast eligibility; settle cluster, mint, token, decimals, RPC, integer price, quote expiry, fee payer and finality; approve direct payout versus escrow, split scope, wallet snapshots, aggregation and rounding; approve authorization, PDA/receipt/reference, signer, program ID and authorities; agree wallet recovery, API/fixtures/idempotency and DB recovery; account for local-account/SQLite limits; pin compatible tools. This plan authorizes no custody, initialization, coding, dependency installation or deployment.
