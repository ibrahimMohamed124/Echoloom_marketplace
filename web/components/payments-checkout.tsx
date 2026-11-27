"use client";

import { getWallets } from "@wallet-standard/app";
import {
  Connection,
  PublicKey,
  Transaction,
  TransactionInstruction,
} from "@solana/web3.js";
import { useCallback, useEffect, useRef, useState } from "react";

type WalletAccount = { address: string; chains: readonly string[] };
type StandardWallet = {
  name: string;
  chains: readonly string[];
  accounts: readonly WalletAccount[];
  features: Record<string, unknown>;
};
type WalletRegistry = ReturnType<typeof getWallets>;
type PlanInstruction = {
  program_id: string;
  accounts: { pubkey: string; is_signer: boolean; is_writable: boolean }[];
  data_base64: string;
  label: string;
};
type Quote = {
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
type Order = Quote & {
  signature: string | null;
  entitlement_granted: boolean;
  verification_reason: string | null;
};
type PreparePlan = {
  order_id: string;
  status: "quoted";
  setup_instructions: PlanInstruction[];
  purchase_instructions: PlanInstruction[];
  blockhash: string;
  last_valid_block_height: number;
  transaction_version: "legacy_plan";
};
type SavedOrder = {
  order_id: string;
  signature: string | null;
  wallet: string;
  scene_id: string;
};
type CheckoutError =
  | "no_wallet"
  | "rejected"
  | "wrong_network"
  | "insufficient_balance"
  | "transaction_too_large"
  | "blockhash_expired"
  | "quote_expired"
  | "network_error"
  | "generic";

const STORAGE_PREFIX = "echoloom:payments:order:";
const MAX_TRANSACTION_BYTES = 1232;
const DEVNET_CHAIN = "solana:devnet";

function b64Bytes(value: string): Uint8Array {
  const binary = atob(value);
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function base58(bytes: Uint8Array): string {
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

function walletFeature<T>(wallet: StandardWallet, name: string): T | null {
  return (wallet.features[name] as T | undefined) ?? null;
}

function errorKind(error: unknown): CheckoutError {
  const source = error as {
    code?: number | string;
    message?: string;
    name?: string;
  };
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

// HTTP polling instead of connection.confirmTransaction: that call opens a
// WebSocket, which many RPC proxies block and test mocks do not serve.
async function waitForSignature(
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

async function api<T>(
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
    throw Object.assign(new Error("network request failed"), {
      checkoutError: "network_error" as CheckoutError,
    });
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

function storageKey(wallet: string) {
  return STORAGE_PREFIX + encodeURIComponent(wallet);
}

function readSavedOrders(): SavedOrder[] {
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

export function PaymentsCheckout({
  sceneId,
  language,
  open,
  checkoutAvailable,
  onPaid,
}: {
  sceneId: string;
  language: "en" | "zh";
  open: boolean;
  checkoutAvailable: boolean;
  onPaid: (sceneId: string) => void;
}) {
  const [wallets, setWallets] = useState<readonly StandardWallet[]>([]);
  const [selectedWallet, setSelectedWallet] = useState<StandardWallet | null>(
    null,
  );
  const [walletAddress, setWalletAddress] = useState("");
  const [quote, setQuote] = useState<Quote | null>(null);
  const [saved, setSaved] = useState<SavedOrder | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const [message, setMessage] = useState("");
  const [failure, setFailure] = useState<CheckoutError | null>(null);
  const [busy, setBusy] = useState(false);
  const processing = useRef(false);
  const lang = language === "zh";
  const tr = (english: string, chinese: string) => (lang ? chinese : english);

  useEffect(() => {
    const registry: WalletRegistry = getWallets();
    const update = () =>
      setWallets(registry.get() as readonly StandardWallet[]);
    update();
    const off = registry.on("register", update);
    const offUnregister = registry.on("unregister", update);
    return () => {
      off();
      offUnregister();
    };
  }, []);

  const persist = useCallback((value: SavedOrder) => {
    setSaved(value);
    try {
      localStorage.setItem(storageKey(value.wallet), JSON.stringify(value));
    } catch {
      /* storage is optional */
    }
  }, []);

  const clearSaved = useCallback((value: SavedOrder) => {
    try {
      localStorage.removeItem(storageKey(value.wallet));
    } catch {
      /* storage is optional */
    }
    setSaved((current) =>
      current?.order_id === value.order_id ? null : current,
    );
  }, []);

  useEffect(() => {
    if (saved || typeof window === "undefined") return;
    const [first] = readSavedOrders();
    if (first) setSaved(first);
  }, [saved]);

  useEffect(() => {
    if (!saved) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      let observed: Order | null = null;
      try {
        let current = await api<Order>(
          `/api/payments/orders/${encodeURIComponent(saved.order_id)}`,
        );
        observed = current;
        // An expired quote can still accept a late signature during the
        // backend's configured submit grace window.
        if (
          saved.signature &&
          (current.status === "quoted" || current.status === "expired")
        ) {
          current = await api<Order>(
            `/api/payments/orders/${encodeURIComponent(saved.order_id)}/submit`,
            { signature: saved.signature },
          );
        }
        if (!active) return;
        setOrder(current);
        if (
          current.status === "paid" ||
          current.status === "rejected" ||
          current.status === "expired"
        ) {
          clearSaved(saved);
          if (current.status === "paid" && current.entitlement_granted)
            onPaid(saved.scene_id);
          return;
        }
      } catch (error) {
        if (
          saved.signature &&
          observed?.status === "expired" &&
          (error as { status?: number }).status
        ) {
          setOrder(observed);
          clearSaved(saved);
          return;
        }
        if (active) setFailure("network_error");
      }
      if (active) timer = setTimeout(poll, 3000);
    };
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [saved, clearSaved, onPaid]);

  function rememberWallet(wallet: StandardWallet, address: string) {
    setSelectedWallet(wallet);
    setWalletAddress(address);
  }

  async function connect(
    wallet: StandardWallet,
  ): Promise<{ address: string; account: WalletAccount } | null> {
    setBusy(true);
    setFailure(null);
    setMessage("");
    try {
      if (!wallet.chains.includes(DEVNET_CHAIN))
        throw Object.assign(
          new Error("wallet is not on the configured cluster"),
          { checkoutError: "wrong_network" as CheckoutError },
        );
      const connectFeature = walletFeature<{
        connect: () => Promise<{ accounts: readonly WalletAccount[] }>;
      }>(wallet, "standard:connect");
      const result = await connectFeature?.connect();
      const account = result?.accounts[0];
      if (!account) throw new Error("wallet did not return an account");
      const signMessageFeature = walletFeature<{
        signMessage: (input: {
          account: WalletAccount;
          message: Uint8Array;
        }) => Promise<{ signature: Uint8Array }[]>;
      }>(wallet, "solana:signMessage");
      if (!signMessageFeature)
        throw new Error("wallet cannot sign verification messages");
      const challenge = await api<{ challenge_id: string; message: string }>(
        "/api/payments/wallet/challenge",
        { purpose: "buyer_bind" },
      );
      const signed = await signMessageFeature.signMessage({
        account,
        message: new TextEncoder().encode(challenge.message),
      });
      const signature = signed[0]?.signature;
      if (!signature) throw new Error("wallet did not return a signature");
      await api("/api/payments/wallet/bind", {
        challenge_id: challenge.challenge_id,
        wallet: account.address,
        signature: base58(signature),
      });
      rememberWallet(wallet, account.address);
      return { address: account.address, account };
    } catch (error) {
      setFailure(
        (error as { checkoutError?: CheckoutError }).checkoutError ??
          errorKind(error),
      );
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function submitSignature(
    orderId: string,
    wallet: string,
    signature: string,
  ) {
    const value: SavedOrder = {
      order_id: orderId,
      wallet,
      signature,
      scene_id: sceneId,
    };
    persist(value);
    let attempt = 0;
    for (;;) {
      try {
        const updated = await api<Order>(
          `/api/payments/orders/${encodeURIComponent(orderId)}/submit`,
          { signature },
        );
        setOrder(updated);
        if (updated.status === "paid" && updated.entitlement_granted) {
          clearSaved(value);
          onPaid(sceneId);
        }
        return;
      } catch (error) {
        if ((error as { status?: number }).status) {
          setFailure(errorKind(error));
          return;
        }
        setFailure("network_error");
        await new Promise((resolve) =>
          setTimeout(resolve, Math.min(1000 * 2 ** attempt++, 15000)),
        );
      }
    }
  }

  async function checkout() {
    if (processing.current || busy) return;
    processing.current = true;
    setBusy(true);
    setFailure(null);
    setMessage("");
    try {
      let wallet = selectedWallet;
      let address = walletAddress;
      let connectedAccount: WalletAccount | null = null;
      if (!wallet) {
        if (!wallets.length)
          throw Object.assign(new Error("wallet not installed"), {
            checkoutError: "no_wallet" as CheckoutError,
          });
        if (wallets.length > 1) {
          setMessage(
            tr(
              "Choose a wallet, then select Unlock again.",
              "请选择钱包，然后再次点击解锁。",
            ),
          );
          return;
        }
        wallet = wallets[0];
      }
      if (!address) {
        const connected = await connect(wallet);
        address = connected?.address ?? "";
        if (!address) return;
        // Use the account object issued by the wallet for its feature calls.
        connectedAccount = connected?.account ?? null;
      }
      if (!wallet || !address) return;
      if (!wallet.chains.includes(DEVNET_CHAIN))
        throw Object.assign(new Error("wrong network"), {
          checkoutError: "wrong_network" as CheckoutError,
        });
      const rpcUrl = process.env.NEXT_PUBLIC_SOLANA_RPC_URL;
      const expectedGenesis =
        process.env.NEXT_PUBLIC_SOLANA_EXPECTED_GENESIS_HASH;
      if (!rpcUrl || !expectedGenesis)
        throw Object.assign(new Error("RPC cluster is not configured"), {
          checkoutError: "wrong_network" as CheckoutError,
        });
      const connection = new Connection(rpcUrl, "confirmed");
      if ((await connection.getGenesisHash()) !== expectedGenesis)
        throw Object.assign(new Error("RPC cluster mismatch"), {
          checkoutError: "wrong_network" as CheckoutError,
        });

      const resumeQuote = Boolean(
        saved &&
        !saved.signature &&
        order?.order_id === saved.order_id &&
        order.status === "quoted",
      );
      if (resumeQuote && saved && address !== saved.wallet)
        throw new Error(
          "Reconnect the wallet account that created this saved order.",
        );
      const quoted: Quote = resumeQuote
        ? (order as Order)
        : await api<Quote>("/api/payments/quotes", {
            scene_id: sceneId,
          });
      if (quoted.buyer_wallet !== address)
        throw new Error(
          "The quote is for a different wallet. Reconnect the wallet bound to this account.",
        );
      setQuote(quoted);
      const localOrder: SavedOrder = {
        order_id: quoted.order_id,
        signature: null,
        wallet: address,
        scene_id: quoted.scene_id,
      };
      persist(localOrder);
      let plan = await api<PreparePlan>(
        `/api/payments/orders/${encodeURIComponent(quoted.order_id)}/prepare`,
      );
      if (
        plan.transaction_version !== "legacy_plan" ||
        plan.order_id !== quoted.order_id
      )
        throw new Error("invalid preparation response");
      const signSend = walletFeature<{
        signAndSendTransaction: (input: {
          account: WalletAccount;
          chain: string;
          transaction: Uint8Array;
          options?: { preflightCommitment?: string };
        }) => Promise<{ signature: Uint8Array }[]>;
      }>(wallet, "solana:signAndSendTransaction");
      const account = connectedAccount ??
        wallet.accounts.find((item) => item.address === address) ?? {
          address,
          chains: wallet.chains,
        };
      if (!signSend)
        throw new Error("wallet cannot sign and send Solana transactions");

      if (plan.setup_instructions.length) {
        const sendSetup = async (setupPlan: PreparePlan) => {
          const setup = new Transaction({
            feePayer: new PublicKey(address),
            recentBlockhash: setupPlan.blockhash,
          });
          setup.add(...setupPlan.setup_instructions.map(decodeInstruction));
          const setupWire = setup.serialize({
            requireAllSignatures: false,
            verifySignatures: false,
          });
          if (setupWire.length > MAX_TRANSACTION_BYTES)
            throw Object.assign(new Error("setup transaction too large"), {
              checkoutError: "transaction_too_large" as CheckoutError,
            });
          const setupResult = await signSend.signAndSendTransaction({
            account,
            chain: DEVNET_CHAIN,
            transaction: setupWire,
            options: { preflightCommitment: "confirmed" },
          });
          const setupSignature = base58(setupResult[0].signature);
          await waitForSignature(
            connection,
            setupSignature,
            setupPlan.last_valid_block_height,
          );
        };
        try {
          await sendSetup(plan);
        } catch (error) {
          if (errorKind(error) !== "blockhash_expired") throw error;
          plan = await api<PreparePlan>(
            `/api/payments/orders/${encodeURIComponent(quoted.order_id)}/prepare`,
          );
          if (plan.setup_instructions.length) await sendSetup(plan);
        }
      }

      // Reprepare only when the shared blockhash expired before purchase. The quote remains server-authoritative.
      const purchase = (activePlan: PreparePlan) => {
        const transaction = new Transaction({
          feePayer: new PublicKey(address),
          recentBlockhash: activePlan.blockhash,
        });
        transaction.add(
          ...activePlan.purchase_instructions.map(decodeInstruction),
        );
        const wire = transaction.serialize({
          requireAllSignatures: false,
          verifySignatures: false,
        });
        if (wire.length > MAX_TRANSACTION_BYTES)
          throw Object.assign(new Error("purchase transaction too large"), {
            checkoutError: "transaction_too_large" as CheckoutError,
          });
        return { transaction, wire };
      };
      let built = purchase(plan);
      let signature: string;
      try {
        const sent = await signSend.signAndSendTransaction({
          account,
          chain: DEVNET_CHAIN,
          transaction: built.wire,
          options: { preflightCommitment: "confirmed" },
        });
        signature = base58(sent[0].signature);
      } catch (error) {
        if (errorKind(error) !== "blockhash_expired") throw error;
        plan = await api<PreparePlan>(
          `/api/payments/orders/${encodeURIComponent(quoted.order_id)}/prepare`,
        );
        built = purchase(plan);
        const sent = await signSend.signAndSendTransaction({
          account,
          chain: DEVNET_CHAIN,
          transaction: built.wire,
          options: { preflightCommitment: "confirmed" },
        });
        signature = base58(sent[0].signature);
      }
      // Persist and report immediately after the wallet returns the signature, before confirmation or UI work.
      await submitSignature(quoted.order_id, address, signature);
      setMessage(
        tr(
          "Signature sent for server verification. Access unlocks after confirmation.",
          "签名已提交服务器核验，确认后即可解锁。",
        ),
      );
    } catch (error) {
      const status = (error as { status?: number }).status;
      if (
        status === 410 ||
        /quote.*expired|quote has expired/i.test(String(error))
      )
        setFailure("quote_expired");
      else
        setFailure(
          (error as { checkoutError?: CheckoutError }).checkoutError ??
            errorKind(error),
        );
    } finally {
      setBusy(false);
      processing.current = false;
    }
  }

  const errorText: Record<CheckoutError, [string, string]> = {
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
  const visibleOrder = order?.scene_id === sceneId ? order : null;
  const paid =
    visibleOrder?.status === "paid" && visibleOrder.entitlement_granted;
  const canResumeQuote = Boolean(
    saved &&
    !saved.signature &&
    visibleOrder?.order_id === saved.order_id &&
    visibleOrder.status === "quoted",
  );

  return (
    <div className="rh-payment-checkout" aria-live="polite">
      {open && (
        <>
          <p>
            {tr(
              "Secure checkout uses the exact price and recipients returned by Echoloom.",
              "结账金额与收款方均由 Echoloom 服务器报价。",
            )}
          </p>
          {!checkoutAvailable && !saved && (
            <p role="status">
              {tr(
                "Wallet checkout is unavailable for this story right now.",
                "当前无法为本场故事使用钱包结账。",
              )}
            </p>
          )}
          {wallets.length > 1 && !walletAddress && (
            <label>
              {tr("Wallet", "钱包")}
              <select
                defaultValue=""
                onChange={(event) => {
                  const wallet = wallets[Number(event.target.value)];
                  if (wallet) {
                    setSelectedWallet(wallet);
                    setWalletAddress("");
                  }
                }}
              >
                <option value="">{tr("Choose a wallet", "选择钱包")}</option>
                {wallets.map((wallet, index) => (
                  <option key={wallet.name + index} value={index}>
                    {wallet.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {(quote ?? visibleOrder) && (
            <dl>
              <div>
                <dt>{tr("Total", "总额")}</dt>
                <dd>
                  {(quote ?? visibleOrder)!.gross_amount}{" "}
                  {(quote ?? visibleOrder)!.mint}
                </dd>
              </div>
              <div>
                <dt>{tr("Quote expires", "报价到期")}</dt>
                <dd>
                  {new Date(
                    (quote ?? visibleOrder)!.expires_at * 1000,
                  ).toLocaleString()}
                </dd>
              </div>
              {(quote ?? visibleOrder)!.payout_lines.map((line) => (
                <div key={line.wallet}>
                  <dt>{line.wallet}</dt>
                  <dd>{line.amount}</dd>
                </div>
              ))}
            </dl>
          )}
          {visibleOrder && (
            <p role="status">
              {paid
                ? tr(
                    "Payment verified. Story access is unlocked.",
                    "支付已核验，故事已解锁。",
                  )
                : tr(
                    `Order status: ${visibleOrder.status}.`,
                    `订单状态：${visibleOrder.status}。`,
                  )}
            </p>
          )}
          {failure && <p role="alert">{tr(...errorText[failure])}</p>}
          {message && <p role="status">{message}</p>}
          {saved && !visibleOrder && (
            <p role="status">
              {tr("Resuming your saved order…", "正在恢复已保存的订单…")}
            </p>
          )}
          {!paid && (checkoutAvailable || Boolean(saved)) && (
            <button
              type="button"
              className="rh-primary"
              disabled={busy || (Boolean(saved) && !canResumeQuote)}
              onClick={() => void checkout()}
            >
              {busy
                ? tr("Preparing checkout…", "正在准备结账…")
                : canResumeQuote
                  ? tr("Resume checkout", "继续结账")
                  : tr(
                      saved ? "Checking order…" : "Connect wallet and unlock",
                      saved ? "正在查询订单…" : "连接钱包并解锁",
                    )}
            </button>
          )}
        </>
      )}
      {!open && saved && (
        <p role="status">
          {tr(
            "A saved payment order is being checked.",
            "正在查询已保存的付款订单。",
          )}
        </p>
      )}
    </div>
  );
}
