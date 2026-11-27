import {
  Connection,
  PublicKey,
  Transaction,
  TransactionInstruction,
} from "@solana/web3.js";

export type InstructionAccount = {
  pubkey: string;
  is_signer: boolean;
  is_writable: boolean;
};

export type PlanInstruction = {
  program_id: string;
  accounts: InstructionAccount[];
  data_base64: string;
  label: string;
};

export type Quote = {
  order_id: string;
  scene_id: string;
  product_id: string;
  buyer_wallet: string;
  mint: string;
  decimals: number;
  gross_amount: number;
  payout_lines: { wallet: string; amount: number }[];
  expires_at: number;
  status: "quoted" | "pending" | "paid" | "rejected" | "expired";
};

export type Order = Quote & {
  signature: string | null;
  entitlement_granted: boolean;
  verification_reason: string | null;
};

export type PreparePlan = {
  order_id: string;
  status: "quoted";
  setup_instructions: PlanInstruction[];
  purchase_instructions: PlanInstruction[];
  blockhash: string;
  last_valid_block_height: number;
  transaction_version: "legacy_plan";
};

export type SavedOrder = {
  order_id: string;
  signature: string | null;
  wallet: string;
  scene_id: string;
};

export type CheckoutError =
  | "no_wallet"
  | "rejected"
  | "wrong_network"
  | "insufficient_balance"
  | "transaction_too_large"
  | "blockhash_expired"
  | "quote_expired"
  | "network_error"
  | "generic";

export const PAYMENT_STORAGE_PREFIX = "echoloom:payments:order:";
export const MAX_TRANSACTION_BYTES = 1232;

const STORAGE_PREFIX = PAYMENT_STORAGE_PREFIX;

function paymentError(
  kind: CheckoutError,
  message: string,
): Error & {
  checkoutError: CheckoutError;
} {
  return Object.assign(new Error(message), { checkoutError: kind });
}

export function errorKind(error: unknown): CheckoutError {
  const source = error as {
    code?: number | string;
    message?: string;
    name?: string;
    checkoutError?: CheckoutError;
  };
  if (source?.checkoutError) return source.checkoutError;
  const message =
    `${source?.name ?? ""} ${source?.message ?? error ?? ""}`.toLowerCase();
  if (
    source?.code === 4001 ||
    /user rejected|user denied|declined|cancelled|canceled/.test(message)
  )
    return "rejected";
  if (/wrong cluster|genesis|network mismatch|wrong network/.test(message))
    return "wrong_network";
  if (
    /blockhash not found|block height exceeded|blockhash expired|expired blockhash/.test(
      message,
    )
  )
    return "blockhash_expired";
  if (
    /insufficient funds|insufficient lamports|insufficient token|token balance/.test(
      message,
    )
  )
    return "insufficient_balance";
  if (/transaction.{0,20}too large|packet too large|1232 bytes/.test(message))
    return "transaction_too_large";
  if (/network|failed to fetch|fetch failed|timeout|rpc/.test(message))
    return "network_error";
  return "generic";
}

export function paymentErrorText(
  kind: CheckoutError,
  language: "en" | "zh",
): string {
  const text: Record<CheckoutError, [string, string]> = {
    no_wallet: ["No compatible wallet is installed.", "未检测到兼容的钱包。"],
    rejected: ["The wallet request was cancelled.", "钱包请求已取消。"],
    wrong_network: [
      "Wallet or RPC is on the wrong network. Select the configured Solana cluster and retry.",
      "钱包或 RPC 网络不匹配，请切换到已配置的 Solana 网络后重试。",
    ],
    insufficient_balance: [
      "The wallet does not have enough token or SOL balance.",
      "钱包中的代币或 SOL 余额不足。",
    ],
    transaction_too_large: [
      "This wallet would exceed Solana’s 1,232-byte transaction limit. No transaction was sent.",
      "此交易将超过 Solana 的 1,232 字节限制，未发送交易。",
    ],
    blockhash_expired: [
      "The blockhash expired. Prepare the order again and retry.",
      "区块哈希已过期，请重新准备订单后重试。",
    ],
    quote_expired: [
      "This quote expired. Request a new quote to continue.",
      "报价已过期，请重新获取报价。",
    ],
    network_error: [
      "A network request failed. Your order will keep checking; retry if it remains pending.",
      "网络请求失败，订单仍会继续查询；若持续待处理，请重试。",
    ],
    generic: [
      "Checkout could not continue. Please retry.",
      "无法继续结账，请重试。",
    ],
  };
  return text[kind][language === "zh" ? 1 : 0];
}

async function requestPayment<T>(
  path: string,
  body?: unknown,
  method = body ? "POST" : "GET",
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers:
        body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw paymentError("network_error", "network request failed");
  }
  const value = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401)
      window.dispatchEvent(new Event("echoloom-auth-required"));
    const error = new Error(
      typeof value.detail === "string"
        ? value.detail
        : `HTTP ${response.status}`,
    ) as Error & { status: number };
    error.status = response.status;
    throw error;
  }
  return value as T;
}

export const paymentApi = {
  createWalletChallenge(): Promise<{ challenge_id: string; message: string }> {
    return requestPayment("/api/payments/wallet/challenge", {
      purpose: "buyer_bind",
    });
  },
  bindWallet(input: {
    challenge_id: string;
    wallet: string;
    signature: string;
  }): Promise<unknown> {
    return requestPayment("/api/payments/wallet/bind", input);
  },
  createQuote(sceneId: string): Promise<Quote> {
    return requestPayment("/api/payments/quotes", { scene_id: sceneId });
  },
  prepareOrder(orderId: string): Promise<PreparePlan> {
    return requestPayment(
      `/api/payments/orders/${encodeURIComponent(orderId)}/prepare`,
    );
  },
  getOrder(orderId: string): Promise<Order> {
    return requestPayment(
      `/api/payments/orders/${encodeURIComponent(orderId)}`,
    );
  },
  submitOrderSignature(orderId: string, signature: string): Promise<Order> {
    return requestPayment(
      `/api/payments/orders/${encodeURIComponent(orderId)}/submit`,
      { signature },
    );
  },
};

function storageKey(wallet: string) {
  return STORAGE_PREFIX + encodeURIComponent(wallet);
}

export function readSavedOrders(): SavedOrder[] {
  const orders: SavedOrder[] = [];
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(STORAGE_PREFIX)) continue;
      const value = JSON.parse(
        localStorage.getItem(key) || "null",
      ) as SavedOrder | null;
      if (value?.order_id && value.wallet) orders.push(value);
    }
  } catch {
    // Storage may be disabled; checkout still works for this page session.
  }
  return orders;
}

export function saveOrder(value: SavedOrder) {
  try {
    localStorage.setItem(storageKey(value.wallet), JSON.stringify(value));
  } catch {
    // Storage may be disabled; checkout still works for this page session.
  }
}

export function removeSavedOrder(value: SavedOrder) {
  try {
    localStorage.removeItem(storageKey(value.wallet));
  } catch {
    // Storage may be disabled.
  }
}

function b64Bytes(value: string): Uint8Array {
  const binary = atob(value);
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function decodeInstruction(plan: PlanInstruction): TransactionInstruction {
  return new TransactionInstruction({
    programId: new PublicKey(plan.program_id),
    keys: plan.accounts.map((account) => ({
      pubkey: new PublicKey(account.pubkey),
      isSigner: account.is_signer,
      isWritable: account.is_writable,
    })),
    data: b64Bytes(plan.data_base64) as import("buffer").Buffer,
  });
}

export function buildTransactionFromPlan(
  plan: PreparePlan,
  instructions: PlanInstruction[],
  payer: string,
): { transaction: Transaction; wire: Uint8Array } {
  const transaction = new Transaction({
    feePayer: new PublicKey(payer),
    recentBlockhash: plan.blockhash,
  });
  transaction.add(...instructions.map(decodeInstruction));
  const wire = transaction.serialize({
    requireAllSignatures: false,
    verifySignatures: false,
  });
  if (wire.length > MAX_TRANSACTION_BYTES)
    throw paymentError(
      "transaction_too_large",
      "transaction exceeds Solana packet size limit",
    );
  return { transaction, wire };
}

export function base58Encode(bytes: Uint8Array): string {
  const alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
  let digits = [0];
  for (const byte of bytes) {
    let carry = byte;
    for (let i = 0; i < digits.length; i++) {
      carry += digits[i] * 256;
      digits[i] = carry % 58;
      carry = Math.floor(carry / 58);
    }
    while (carry) {
      digits.push(carry % 58);
      carry = Math.floor(carry / 58);
    }
  }
  let zeros = 0;
  while (zeros < bytes.length && bytes[zeros] === 0) zeros++;
  return (
    "1".repeat(zeros) +
    digits
      .reverse()
      .map((digit) => alphabet[digit])
      .join("")
      .replace(/^1+/, "")
  );
}

export function createPaymentConnection(): Connection {
  const rpcUrl = process.env.NEXT_PUBLIC_SOLANA_RPC_URL;
  const expectedGenesis = process.env.NEXT_PUBLIC_SOLANA_EXPECTED_GENESIS_HASH;
  if (!rpcUrl || !expectedGenesis)
    throw paymentError("wrong_network", "RPC cluster is not configured");
  return new Connection(rpcUrl, "confirmed");
}

export async function verifyPaymentCluster(connection: Connection) {
  const expectedGenesis = process.env.NEXT_PUBLIC_SOLANA_EXPECTED_GENESIS_HASH;
  if (
    !expectedGenesis ||
    (await connection.getGenesisHash()) !== expectedGenesis
  )
    throw paymentError("wrong_network", "RPC cluster mismatch");
}

export async function waitForSignature(
  connection: Connection,
  signature: string,
  lastValidBlockHeight: number,
) {
  for (;;) {
    const { value } = await connection.getSignatureStatuses([signature]);
    const status = value[0];
    if (status?.err) throw new Error("setup transaction failed");
    if (
      status?.confirmationStatus === "confirmed" ||
      status?.confirmationStatus === "finalized"
    )
      return;
    if ((await connection.getBlockHeight("confirmed")) > lastValidBlockHeight)
      throw new Error("blockhash expired");
    await new Promise((resolve) => setTimeout(resolve, 1500));
  }
}
