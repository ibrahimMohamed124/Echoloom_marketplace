# Solana Review Notes — 2026-11-26

## Confirmed fixes in this revision

1. Uses the project-local Anchor provider wallet path `.local/test-payer.json`; the local test runner also passes its dedicated wallet explicitly.
2. Kept the checked-in IDL address and the local program-ID references in the implementation handoff/spec synchronized with `declare_id!` and `Anchor.toml` (`2GKAJH8MWn8qZXB966AGDmbmZztKy5wjRVzLpPuQLjeu`).
3. Updated `build-local.sh` to copy `target/idl/echoloom_marketplace.json` into `idl/` only after a successful build.
4. Updated `test-localnet.sh` to reject zero-byte local key files, apply owner-only permissions, build the program before starting the validator, refresh the checked-in IDL, then run `anchor test --skip-build` against the manually started legacy validator bound to localhost.
5. Kept the static authorization fixture's `4f2...` program ID unchanged. That value is a deterministic cross-language serialization vector, not the active deployment ID; the README documents this distinction.
6. The previously submitted archive contained `solana/.anchor/`, `solana/node_modules/`, and `.git/`; it did not contain `solana/.local/` or `solana/target/`. It failed the source-sharing rule documented below. The local scripts recreate needed test artifacts.

## Logic reviewed

- The signed authorization uses a fixed 462-byte layout and includes the domain/schema, deployment domain, program/config IDs, order and product hashes, buyer, mint, token program, gross amount, payout lines, config version, expiry, and nonce.
- The program validates the immediately preceding Ed25519 precompile instruction, its single-signature layout and offsets, expected configured signer, and transaction-level invocation.
- Payout validation checks count, positive values, sorted unique owners, buyer exclusion, classic SPL Token ownership, mint, canonical ATAs, unused-slot sentinels, and exact gross-amount conservation.
- The receipt PDA prevents duplicate processing. Token transfers and receipt creation are in one Solana transaction, so a failed later transfer must revert earlier transfers.
- Config and receipt allocation sizes are 239 and 287 bytes including Anchor discriminators.

## Evidence from the uploaded run (historical; later result supersedes the incomplete log evidence)

- The local program log records successful authority/config operations and a successful one-recipient `purchase`.
- The log also records the deliberately frozen third payout account failing with SPL Token error `0x11` after earlier `TransferChecked` calls. This is the expected failure injection for the atomic rollback test.
- At the time this log was reviewed, it ended at that failed purchase, lacked the later retry and CPI rejection transactions, and the terminal output lacked a final Mocha summary. This is historical evidence only; the owner subsequently supplied the ground truth that the expanded 26-test TypeScript local validator suite passed, including the negative-case block.
- The archived `anchor build` output at that time omitted the Rust unit-test summary and exit code. A fresh `cargo test` run for this audit completed with **4 passed, 0 failed** (three explicit Rust `#[test]` functions plus Anchor's generated `test_id`).

## Local commands

From `Echoloom_marketplace/solana/`:

```bash
bash scripts/build-local.sh
bash scripts/test-localnet.sh
```

A successful test run must end with Mocha's passing summary and exit code 0. Do not use `npm audit fix --force` blindly; the reported npm vulnerabilities need dependency-by-dependency review and regression testing.

## Key material warning

The uploaded input archive contained private local test keypairs and validator ledger material under `solana/.local/`. They are excluded from this reviewed archive. Keep `.local/` private and untracked. If any of those keypairs were ever reused on a public cluster or held real funds/authority, treat them as compromised and rotate them immediately; if they were used only on a disposable local validator, recreate them before packaging or sharing again.

## Validation performed for the previous archive (historical)

- Parsed the updated `Anchor.toml` and IDL JSON.
- Verified Bash syntax for both local scripts.
- Verified `Anchor.toml`, `lib.rs`, static IDL and local documentation use the same active local program ID.
- Verified the static authorization fixture remains its separate test vector.
- The previously submitted ZIP contained `solana/.anchor/`, `solana/node_modules/`, and `.git/`; it excluded `solana/.local/` and `solana/target/`. That archive did not meet the source-sharing exclusion rule below.
- At the time of that packaging validation, no Rust/SBF or local-validator tests were executed in that packaging environment. This is historical; see the later local test evidence below.

## Update 2026-11-26 (later review)

- The program log in the later archive (`.anchor/program-logs/`) shows a successful one-recipient purchase and a successful three-recipient purchase (the retry after thawing), so the "not yet proven" statement under "Evidence from the uploaded run" is superseded for those two cases. The decision register records the 6-test local pass. The CPI-rejection result is not visible in that program log.
- The authorization lifetime cap is now 1800 seconds (was 900).
- The owner-supplied subsequent local validator result reports **26 TypeScript tests passed, 0 failed**, including the negative-case block. A previous reviewer reported reproducing this result in an isolated fresh-workspace test after synchronizing its generated local program ID; that reproduction is reported history, not a new verification in this pass.
- That earlier submitted archive contained `.anchor/`, `node_modules/`, and `.git/`; it omitted `.local/` and `target/`. Do not include those generated directories or Git metadata in distributable source ZIPs.

## Source-sharing rule

For every distributable source archive, exclude these path components at every depth:

```text
.git/ and **/.git/
.local/ and **/.local/
.anchor/ and **/.anchor/
target/ and **/target/
node_modules/ and **/node_modules/
.venv/, venv/, __pycache__/, .pytest_cache/, .next/
```

Also exclude `.env` and `.env.*` except `.env.example`, local databases, logs, and private key material. Keep public fixtures and source artifacts such as `solana/fixtures/authorization-v1.json` and `solana/idl/echoloom_marketplace.json`.

## Phase B verification status

- `npm audit --json` completed against the registry and reported 18 vulnerabilities: 1 low, 7 moderate, 10 high, 0 critical. Four directly affected packages are `@anchor-lang/core` (high), `@solana/spl-token` (high), `@solana/web3.js` (moderate), and `mocha` (high); 14 findings are transitive. npm reports a non-forced fix for transitive `js-yaml`; fixing the other direct dependency paths requires major-version changes. No dependency remediation was applied pending compatibility review and regression tests.
- CI locally parses as YAML. Rust format, clippy, and unit tests passed. Running `test-localnet.sh` against the checked-in ID without a matching generated program keypair failed (1 passed, 25 failed). In an isolated fresh source snapshot, `anchor build` followed by `anchor keys sync` and then `test-localnet.sh` passed all 26 TypeScript tests. CI now performs that synchronization only in its ephemeral checkout and removes temporary keys/local validator state in an `always()` cleanup step. Backend pytest was unavailable because Python/pytest is not installed. GitHub-hosted CI was not independently verified for the uncommitted working-tree state. A fresh run requires a pushed commit, which was intentionally not performed.
