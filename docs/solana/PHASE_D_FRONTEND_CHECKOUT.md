# Phase D frontend checkout

The rehearsal unlock UI builds legacy Solana transactions from the backend's
`legacy_plan`. Setup instructions are sent in their own transaction and
confirmed before the purchase transaction. Purchase instructions retain the
backend order exactly. The browser does not set payment amounts, recipients,
or entitlement state. Only a server order marked `paid` with
`entitlement_granted` refreshes scene access.

## Browser RPC configuration

Copy `NEXT_PUBLIC_SOLANA_RPC_URL` and
`NEXT_PUBLIC_SOLANA_EXPECTED_GENESIS_HASH` from the root `.env.example` into
`web/.env.local` when intentionally enabling the checkout UI. Both values must
match the backend's `PAYMENTS_RPC_URL` and
`PAYMENTS_EXPECTED_GENESIS_HASH`. Empty values leave checkout disabled. The
frontend checks the RPC genesis hash before asking the wallet to sign. Do not
use live cluster credentials for this implementation task.

Orders and known signatures are stored in local storage under
`echoloom:payments:order:<wallet-address>`. The rehearsal UI resumes a stored
order on load and polls its authenticated order endpoint until the server
reports `paid`, `rejected`, or `expired`. A wallet signature is submitted to
the backend immediately and retried on transport failures.

## Exact dependency pins

- `@solana/web3.js` `1.98.4` builds the exact legacy transaction message and
  serializes it for the Solana 1,232-byte packet check. The transaction format
  matches the backend's `legacy_plan` and avoids a broader wallet adapter.
- `@wallet-standard/app` `1.1.1` discovers wallets using the Wallet Standard
  registration API. Wallet signing and sending use the wallet's declared
  `solana:signMessage` and `solana:signAndSendTransaction` features.
- Existing frontend runtime packages are pinned to the lockfile versions in
  use (`next` `16.4.5`, `react` and `react-dom` `19.3.1`) to avoid incidental
  framework upgrades while adding payments. Existing tooling is pinned to
  `@playwright/test` `1.64.1`, `@types/node` `24.19.2`, `@types/react` and
  `@types/react-dom` `19.3.0`, `prettier` `3.9.10`, and `typescript` `5.9.3`.
  These versions match the installed lockfile and keep CI and local installs
  on the same resolved toolchain.

All direct dependencies use exact versions in `web/package.json` and
`web/package-lock.json` so checkout behavior does not float with future
releases. No wallet adapter stack was added because the UI only needs Wallet
Standard discovery and features.

## Verification limits

The Playwright spec uses a Wallet Standard stub to exercise the application
flow, instruction order, persistence, submit retry, and server-status gating.
It does not prove compatibility with real Phantom or Solflare builds. Real
wallet testing on Devnet remains a manual follow-up outside Phase D.

## Known transitive advisories

`npm audit` reports four moderate advisories, all transitive through
`@solana/web3.js@1.98.4` → `jayson@4.3.0`:

- `stream-json` (three advisories): `GHSA-528h-pc64-c93x`,
  `GHSA-hqr4-qq8f-hg3x`, and `GHSA-mjw6-4jj6-33hc`.
- `uuid` (one advisory): `GHSA-w5hq-g745-h8pq`.

The affected `stream-json` package is not imported by Jayson's browser client:
inspection of `node_modules/jayson/lib/client/browser` found no `stream-json`
or `StreamValues` reference, and after a successful `npm run build`,
`grep -rlq StreamValues .next/static` found no match (exit status 1). The `uuid` advisory
concerns versions 3, 5, and 6; Jayson’s browser client imports `require('uuid').v4`.

`npm audit fix --force` was not run because npm reports that its available fix
forces the breaking `@solana/web3.js` major upgrade to 3.2.1. Follow up by
evaluating `@solana/kit` after the hackathon. No npm overrides were added.
