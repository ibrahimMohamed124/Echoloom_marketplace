# Solana Review Notes — 2026-11-26

## Confirmed fixes in this revision

1. Uses the project-local Anchor provider wallet path `.local/test-payer.json`; the local test runner also passes its dedicated wallet explicitly.
2. Kept the checked-in IDL address and the local program-ID references in the implementation handoff/spec synchronized with `declare_id!` and `Anchor.toml` (`EvA16sfyymuYQa7NffWUuZ4ehZvj2MVMGZAPeGdKMnct`).
3. Updated `build-local.sh` to copy `target/idl/echoloom_marketplace.json` into `idl/` only after a successful build.
4. Updated `test-localnet.sh` to reject zero-byte local key files, apply owner-only permissions, build the program before starting the validator, refresh the checked-in IDL, then run `anchor test --skip-build` against the manually started legacy validator bound to localhost.
5. Kept the static authorization fixture's `4f2...` program ID unchanged. That value is a deterministic cross-language serialization vector, not the active deployment ID; the README documents this distinction.
6. Removed generated `.local/`, `.anchor/`, `target/`, `node_modules/`, OS metadata, and local validator state from the delivered source archive. The local scripts recreate needed test artifacts.

## Logic reviewed

- The signed authorization uses a fixed 462-byte layout and includes the domain/schema, deployment domain, program/config IDs, order and product hashes, buyer, mint, token program, gross amount, payout lines, config version, expiry, and nonce.
- The program validates the immediately preceding Ed25519 precompile instruction, its single-signature layout and offsets, expected configured signer, and transaction-level invocation.
- Payout validation checks count, positive values, sorted unique owners, buyer exclusion, classic SPL Token ownership, mint, canonical ATAs, unused-slot sentinels, and exact gross-amount conservation.
- The receipt PDA prevents duplicate processing. Token transfers and receipt creation are in one Solana transaction, so a failed later transfer must revert earlier transfers.
- Config and receipt allocation sizes are 239 and 287 bytes including Anchor discriminators.

## Evidence from the uploaded run

- The local program log records successful authority/config operations and a successful one-recipient `purchase`.
- The log also records the deliberately frozen third payout account failing with SPL Token error `0x11` after earlier `TransferChecked` calls. This is the expected failure injection for the atomic rollback test.
- The uploaded program log ends at that failed purchase. It does not contain the later retry transaction or the CPI rejection test, and the uploaded terminal output does not include a final Mocha summary. Therefore the complete integration suite is **not yet proven to pass**.
- The uploaded `anchor build` output shows the release build stage completed, but the pasted output ends at the Rust unit-test runner and omits its final test summary/exit code. Re-run with an explicit success marker to confirm the command status.

## Local commands

From `Echoloom_marketplace/solana/`:

```bash
bash scripts/build-local.sh
bash scripts/test-localnet.sh
```

A successful test run must end with Mocha's passing summary and exit code 0. Do not use `npm audit fix --force` blindly; the reported npm vulnerabilities need dependency-by-dependency review and regression testing.

## Key material warning

The uploaded input archive contained private local test keypairs and validator ledger material under `solana/.local/`. They are excluded from this reviewed archive. Keep `.local/` private and untracked. If any of those keypairs were ever reused on a public cluster or held real funds/authority, treat them as compromised and rotate them immediately; if they were used only on a disposable local validator, recreate them before packaging or sharing again.

## Validation performed for this archive

- Parsed the updated `Anchor.toml` and IDL JSON.
- Verified Bash syntax for both local scripts.
- Verified `Anchor.toml`, `lib.rs`, static IDL and local documentation use the same active local program ID.
- Verified the static authorization fixture remains its separate test vector.
- Verified the delivered ZIP contains no `.local/`, `.anchor/`, `target/`, `node_modules/`, or `Zone.Identifier` entries.
- No Rust/SBF or local-validator tests were executed in this packaging environment; the user's WSL toolchain must run those commands.
