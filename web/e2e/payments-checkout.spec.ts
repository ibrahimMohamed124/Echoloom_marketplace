import { expect, test, type Page } from "@playwright/test";
import { PublicKey, Transaction } from "@solana/web3.js";

const GENESIS = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG";
const WALLET = "11111111111111111111111111111111";
const ORDER = "e12d7f42-8083-4f1f-9fce-b0540ea8b247";

declare global {
  interface Window {
    __checkoutTransactions: number[][];
  }
}

async function makeMeteredScene(page: Page): Promise<string> {
  const first = await page.request.post("/api/rehearsal/characters", {
    data: {
      operation_id: "ca0bd3a2-dfe2-4d09-989b-0d134b9b6a12",
      name: "Mira",
      description: "An archivist who protects a hidden family letter.",
    },
  });
  const second = await page.request.post("/api/rehearsal/characters", {
    data: {
      operation_id: "13e34cc6-574b-48e0-a1bd-223fed3b4bd2",
      name: "Ilan",
      description:
        "A former courier seeking the truth about his last delivery.",
    },
  });
  expect(first.ok()).toBeTruthy();
  expect(second.ok()).toBeTruthy();
  const a = await first.json();
  const b = await second.json();
  const created = await page.request.post("/api/rehearsal/scenes", {
    data: {
      operation_id: "e8b4b6b7-84d5-4dad-a700-2eccb3bf7fe2",
      character_ids: [a.character_id, b.character_id],
      setup: {
        premise:
          "Two old friends meet in an archive after a letter goes missing.",
        language: "en",
      },
      demo: false,
    },
  });
  expect(created.ok()).toBeTruthy();
  const scene = await created.json();
  await page.reload();
  await page
    .locator(".rh-card-open")
    .filter({ hasText: /Two old friends/ })
    .click();
  await expect(page.getByRole("heading", { name: /Give them/ })).toBeVisible();
  await page.getByRole("button", { name: /Connect wallet to unlock/ }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  return scene.id;
}

async function mockRpc(page: Page) {
  await page.route("**/mock-rpc", async (route) => {
    const request = route.request().postDataJSON() as {
      method: string;
      id: number;
    };
    const result =
      request.method === "getGenesisHash"
        ? GENESIS
        : request.method === "getBlockHeight"
          ? 100
          : request.method === "getSignatureStatuses"
            ? {
                context: { slot: 10 },
                value: [
                  {
                    err: null,
                    confirmationStatus: "confirmed",
                    slot: 10,
                    confirmations: 1,
                  },
                ],
              }
            : null;
    await route.fulfill({ json: { jsonrpc: "2.0", id: request.id, result } });
  });
}

function installWalletStandardStub(page: Page) {
  return page.addInitScript((walletAddress) => {
    const account = {
      address: walletAddress,
      publicKey: new Uint8Array(32),
      chains: ["solana:devnet"],
      features: ["solana:signMessage", "solana:signAndSendTransaction"],
    };
    const wallet = {
      version: "1.0.0",
      name: "Playwright Wallet Standard Stub",
      icon: "data:image/svg+xml;base64,PHN2Zy8+",
      chains: ["solana:devnet"],
      accounts: [] as (typeof account)[],
      features: {
        "standard:connect": {
          version: "1.0.0",
          connect: async () => {
            wallet.accounts = [account];
            return { accounts: [account] };
          },
        },
        "solana:signMessage": {
          version: "1.0.0",
          signMessage: async () => [{ signature: new Uint8Array(64).fill(1) }],
        },
        "solana:signAndSendTransaction": {
          version: "1.0.0",
          signAndSendTransaction: async ({
            transaction,
          }: {
            transaction: Uint8Array;
          }) => {
            (window.__checkoutTransactions ||= []).push(
              Array.from(transaction),
            );
            return [{ signature: new Uint8Array(64).fill(2) }];
          },
        },
      },
    };
    window.addEventListener("wallet-standard:app-ready", (event) => {
      (
        event as CustomEvent<{ register: (wallet: unknown) => void }>
      ).detail.register(wallet);
    });
  }, WALLET);
}

test.beforeEach(async ({ request }) => {
  await request.post("http://127.0.0.1:8001/__test/reset");
});

test("checkout builds separate setup and ordered purchase transactions, then trusts server status", async ({
  page,
}) => {
  await installWalletStandardStub(page);
  await mockRpc(page);
  let finalized = false;
  const submitted: string[] = [];
  let sceneId = "";
  await page.route("**/api/rehearsal/scenes/*/access", (route) =>
    route.fulfill({
      json: {
        mode: "metered",
        free_sentence_limit: 40,
        generated_sentences: 40,
        free_sentences_remaining: 0,
        payment_required: true,
        wallet_checkout_available: true,
      },
    }),
  );
  await page.route("**/api/payments/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/wallet/challenge")) {
      await route.fulfill({
        json: {
          challenge_id: "3420adab-1739-4942-8077-327ca617cb9c",
          message: "test-only wallet challenge",
          expires_at: 2_000_000_000,
        },
      });
    } else if (path.endsWith("/wallet/bind")) {
      await route.fulfill({
        json: {
          wallet: WALLET,
          kind: "buyer",
          verified_at: "2026-01-01T00:00:00Z",
        },
      });
    } else if (path.endsWith("/quotes")) {
      await route.fulfill({
        json: {
          order_id: ORDER,
          scene_id: sceneId,
          product_id: "server-plan",
          buyer_wallet: WALLET,
          mint: "TokenMintFromServer",
          decimals: 6,
          gross_amount: 1000000,
          payout_lines: [{ wallet: "CreatorWalletFromServer", amount: 900000 }],
          expires_at: Math.floor(Date.now() / 1000) + 600,
          status: "quoted",
        },
      });
    } else if (path.endsWith("/prepare")) {
      await route.fulfill({
        json: {
          order_id: ORDER,
          status: "quoted",
          transaction_version: "legacy_plan",
          blockhash: new PublicKey(new Uint8Array(32).fill(3)).toBase58(),
          last_valid_block_height: 500,
          setup_instructions: [
            {
              program_id: "11111111111111111111111111111111",
              accounts: [],
              data_base64: "",
              label: "ATA setup",
            },
          ],
          purchase_instructions: [
            {
              program_id: "Ed25519SigVerify111111111111111111111111111",
              accounts: [],
              data_base64: "AQ==",
              label: "verify",
            },
            {
              program_id: "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
              accounts: [],
              data_base64: "Ag==",
              label: "purchase",
            },
          ],
        },
      });
    } else if (path.endsWith("/submit")) {
      submitted.push((await request.postDataJSON()).signature);
      await route.fulfill({
        json: {
          order_id: ORDER,
          scene_id: sceneId,
          product_id: "server-plan",
          buyer_wallet: WALLET,
          mint: "TokenMintFromServer",
          decimals: 6,
          gross_amount: 1000000,
          payout_lines: [{ wallet: "CreatorWalletFromServer", amount: 900000 }],
          expires_at: Math.floor(Date.now() / 1000) + 600,
          status: "pending",
          signature: submitted.at(-1),
          slot: null,
          verification_reason: null,
          entitlement_granted: false,
        },
      });
    } else if (path.endsWith(`/orders/${ORDER}`)) {
      await route.fulfill({
        json: {
          order_id: ORDER,
          scene_id: sceneId,
          product_id: "server-plan",
          buyer_wallet: WALLET,
          mint: "TokenMintFromServer",
          decimals: 6,
          gross_amount: 1000000,
          payout_lines: [{ wallet: "CreatorWalletFromServer", amount: 900000 }],
          expires_at: Math.floor(Date.now() / 1000) + 600,
          status: finalized ? "paid" : "pending",
          signature: submitted[0] ?? null,
          slot: finalized ? 10 : null,
          verification_reason: null,
          entitlement_granted: finalized,
        },
      });
    } else {
      await route.fulfill({
        status: 404,
        json: { detail: "unmocked payment route" },
      });
    }
  });
  await page.goto("/rehearsal");
  sceneId = await makeMeteredScene(page);
  await page.getByRole("button", { name: /Connect wallet and unlock/ }).click();
  await expect.poll(() => submitted.length).toBe(1);
  await expect(page.getByText(/Order status: pending/)).toBeVisible();
  await expect(page.getByText(/Payment verified/)).toHaveCount(0);
  const stored = await page.evaluate(() =>
    Object.keys(localStorage)
      .filter((key) => key.startsWith("echoloom:payments:order:"))
      .map((key) => JSON.parse(localStorage.getItem(key) || "null")),
  );
  expect(stored[0].order_id).toBe(ORDER);
  expect(stored[0].signature).toBe(submitted[0]);
  const transactions = await page.evaluate(() => window.__checkoutTransactions);
  expect(transactions).toHaveLength(2);
  const setup = Transaction.from(Uint8Array.from(transactions[0]));
  const purchase = Transaction.from(Uint8Array.from(transactions[1]));
  expect(setup.instructions.map((ix) => ix.programId.toBase58())).toEqual([
    "11111111111111111111111111111111",
  ]);
  expect(purchase.instructions.map((ix) => ix.programId.toBase58())).toEqual([
    "Ed25519SigVerify111111111111111111111111111",
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
  ]);
  finalized = true;
  await expect(page.getByText(/Payment verified/)).toBeVisible({
    timeout: 8000,
  });
});

test("checkout distinguishes a missing Wallet Standard wallet", async ({
  page,
}) => {
  await page.route("**/api/rehearsal/scenes/*/access", (route) =>
    route.fulfill({
      json: {
        mode: "metered",
        free_sentence_limit: 40,
        generated_sentences: 40,
        free_sentences_remaining: 0,
        payment_required: true,
        wallet_checkout_available: true,
      },
    }),
  );
  await page.goto("/rehearsal");
  await makeMeteredScene(page);
  await page.getByRole("button", { name: /Connect wallet and unlock/ }).click();
  await expect(page.locator("p[role=alert]")).toContainText(
    "No compatible wallet is installed",
  );
});
