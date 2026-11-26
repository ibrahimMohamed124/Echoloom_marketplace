# Echoloom Marketplace Anchor program

This workspace contains the local-only Anchor program that authorizes generic SPL token purchases, pays the exact payout lines approved by the backend signer, and creates a permanent order receipt. It contains no catalog, login, scene, quota, entitlement, escrow, or refund logic.

## Toolchain and build

Use the installed Anchor CLI 1.1.2 and Solana CLI 3.x. Rust crates are pinned to Anchor `=1.1.2`, `anchor-spl =1.1.2`, and the resolved Solana 3.x API family. Do not run `solana config set` for this workspace.

Every build requires `ECHOOLOOM_BOOTSTRAP_AUTHORITY`, a base58 public key decoding to exactly 32 nonzero bytes. `build.rs` fails closed when the value is missing or malformed; it generates an immutable byte-array constant. The initializer accepts only that public key as a signer. The local test runner sets this from its dedicated test key; production must supply a separately reviewed authority.

For a local development build, run the helper from this `solana/` directory. It creates or reuses the ignored `.local/bootstrap-authority.json` keypair, exports only its public key for the build, and copies the newly generated IDL into `idl/` after a successful build:

```bash
./scripts/build-local.sh
cargo fmt --all -- --check
cargo clippy --all-targets -- -D warnings
```

For a deliberately configured non-local build, supply the reviewed public key explicitly (the matching signer must be managed separately):

```bash
export ECHOOLOOM_BOOTSTRAP_AUTHORITY="<approved public key>"
anchor build
```

The local program ID must match the public key derived from `target/deploy/echoloom_marketplace-keypair.json`. On a fresh local workspace, if Anchor reports a mismatch after creating that keypair, run `anchor keys sync` once and rebuild. Keep `declare_id!`, `Anchor.toml`, the generated IDL address, and client configuration synchronized. The static authorization fixture in `fixtures/authorization-v1.json` is a deterministic serialization test vector; its sample `program_id` is intentionally independent of the active local program ID. A local program ID is not a deployment approval.

## Local validator tests

```bash
./scripts/test-localnet.sh
```

The script creates ignored keys in `.local/` with owner-only permissions, builds the Anchor program and refreshes `idl/echoloom_marketplace.json`, starts `solana-test-validator` bound to `127.0.0.1`, funds only local accounts, deploys the separate test-only CPI wrapper to that validator, and runs the TypeScript suite against the already-running validator without rebuilding. It installs the locked npm dependencies when the `ts-mocha` runner is missing, including when a partial `node_modules/` directory exists. It does not read the default Solana wallet, edit global Solana CLI configuration, or contact Devnet/Mainnet. `.local/`, the validator ledger, `target/`, and `node_modules/` are ignored.

The local payment mint is created by the suite with six decimals. It is a mock classic SPL Token mint; Token-2022 is rejected. No USDC mint or public cluster is configured.

The integration suite covers the shared authorization vector, prefunded bootstrap initialization, authority rotation and pause/resume, one-recipient payout with unused recipient slots, atomic rollback after a later payout fails, retry after unfreezing, and rejection of CPI invocation. The rollback test reissues a fresh authorization for the same order after the failed transaction; the failed transaction must leave balances unchanged and the receipt PDA uncreated. The archived validator log shows a successful one-recipient purchase; its `Unauthorized` results and frozen-token `0x11` result are negative test cases, not evidence of unexpected on-chain failures. The log is historical, however, and does not prove the updated retry case passes. Run `./scripts/test-localnet.sh` in the pinned toolchain environment before treating the program as verified or release-ready.

## Accounts and authorization

- `MarketplaceConfig` is the singleton PDA `[b"marketplace_config"]`; its serialized data is 231 bytes and its allocation is 239 bytes with discriminator.
- `PurchaseReceipt` is the permanent PDA `[b"purchase_receipt", order_reference_hash]`; its serialized data is 279 bytes and allocation is 287 bytes. There is no close instruction.
- Purchase terms are parsed from the immediately preceding Ed25519 precompile instruction. `purchase` has no instruction arguments, keeping the signed message the only source of payout data and keeping a valid transaction within Solana packet limits.
- The fixed signed authorization is exactly 462 bytes. The backend signer authorizes the economic terms; the buyer signs the transaction and funds direct `TransferChecked` CPIs.
- Payout lines are 1–3 unique, positive, raw-public-key-sorted owners. Their checked sum must equal gross amount. The program does not hardcode a business percentage or know whether FastAPI selected the right product, price, listing, creator, or wallet.
- Purchase has three explicit writable destination slots. Active slots must be classic-token ATAs for the signed owners. Inactive slots must equal the buyer source token account as a canonical unused sentinel. The source account is rejected as a destination for active payouts.
- PDA creation accepts only a system-owned, non-executable, zero-data target. It tops up rent, allocates exact space, and assigns with PDA seeds, so a rent-exempt prefund does not block initialization.
- Purchase is top-level only. The standalone wrapper exists under `tests/cpi_wrapper/` and is deployed only by the local test script.

See [`../docs/solana/FASTAPI_SOLANA_IMPLEMENTATION_HANDOFF.md`](../docs/solana/FASTAPI_SOLANA_IMPLEMENTATION_HANDOFF.md) for the full instruction, serialization, RPC verification, and future FastAPI contract.

## Configuration and authority roles

Bootstrap Authority is a build-time constant and becomes the initial Config Authority. Pause Authority and Backend Authorization Signer must be distinct from one another and from the bootstrap key. Program Upgrade Authority is configured by the local validator deployment tooling and is not stored in MarketplaceConfig. Local test keypairs are never deployment keys.

The accepted mint, classic Token Program, and deployment domain hash are immutable after initialization. Treasury, signer, and authority changes use separate instructions and checked config-version increments. Pause and resume also increment the version, invalidating outstanding authorizations.

## Deployment boundary and pending decisions

Do not deploy this program. The exact production program ID, Bootstrap Authority, Upgrade Authority governance, network/genesis, payment mint, finality policy, product, price, payout policy, and signer custody remain owner decisions. The 900-second authorization lifetime is provisional. The backend signer is trusted to choose commercial terms and exact payout splits; the program checks signatures, bounds, recipient account identity, and conservation only.

No FastAPI/Next.js integration is included. The existing 40 free generated sentences per non-demo Scene across all cast types remains unchanged until a separate paid product and entitlement policy are approved.

## Sharing the source

Never include `.local/`, `.anchor/`, `target/`, or `node_modules/` in a source archive. `.local/` contains private test keypairs and validator state; the scripts recreate it when absent. These keys are for disposable local testing only and must never be reused for Devnet or Mainnet.
