"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  base58Encode,
  buildTransactionFromPlan,
  createPaymentConnection,
  errorKind,
  paymentApi,
  paymentErrorText,
  readSavedOrders,
  removeSavedOrder,
  saveOrder,
  verifyPaymentCluster,
  waitForSignature,
} from "./solana-payment-api";
import type {
  CheckoutError,
  Order,
  PreparePlan,
  Quote,
  SavedOrder,
} from "./solana-payment-api";
import {
  SOLANA_PAYMENT_CHAIN,
  useSolanaWalletProvider,
} from "./solana-wallet-provider";
import type { StandardWallet, WalletAccount } from "./solana-wallet-provider";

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
  const {
    wallets,
    connect: connectWallet,
    signMessage,
    signAndSendTransaction,
  } = useSolanaWalletProvider();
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

  const persist = useCallback((value: SavedOrder) => {
    setSaved(value);
    saveOrder(value);
  }, []);

  const clearSaved = useCallback((value: SavedOrder) => {
    removeSavedOrder(value);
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
        let current = await paymentApi.getOrder(saved.order_id);
        observed = current;
        // An expired quote can still accept a late signature during the
        // backend's configured submit grace window.
        if (
          saved.signature &&
          (current.status === "quoted" || current.status === "expired")
        ) {
          current = await paymentApi.submitOrderSignature(
            saved.order_id,
            saved.signature,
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

  async function connectAndBind(
    wallet: StandardWallet,
  ): Promise<{ address: string; account: WalletAccount } | null> {
    setBusy(true);
    setFailure(null);
    setMessage("");
    try {
      const account = await connectWallet(wallet);
      const challenge = await paymentApi.createWalletChallenge();
      const signature = await signMessage(
        wallet,
        account,
        new TextEncoder().encode(challenge.message),
      );
      await paymentApi.bindWallet({
        challenge_id: challenge.challenge_id,
        wallet: account.address,
        signature: base58Encode(signature),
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
        const updated = await paymentApi.submitOrderSignature(
          orderId,
          signature,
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
        const connected = await connectAndBind(wallet);
        address = connected?.address ?? "";
        if (!address) return;
        // Use the account object issued by the wallet for its feature calls.
        connectedAccount = connected?.account ?? null;
      }
      if (!wallet || !address) return;
      const connection = createPaymentConnection();
      await verifyPaymentCluster(connection);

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
        : await paymentApi.createQuote(sceneId);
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
      let plan = await paymentApi.prepareOrder(quoted.order_id);
      if (
        plan.transaction_version !== "legacy_plan" ||
        plan.order_id !== quoted.order_id
      )
        throw new Error("invalid preparation response");
      const account = connectedAccount ??
        wallet.accounts.find((item) => item.address === address) ?? {
          address,
          chains: wallet.chains,
        };

      if (plan.setup_instructions.length) {
        const sendSetup = async (setupPlan: PreparePlan) => {
          const { wire } = buildTransactionFromPlan(
            setupPlan,
            setupPlan.setup_instructions,
            address,
          );
          const setupSignature = base58Encode(
            await signAndSendTransaction(
              wallet,
              account,
              SOLANA_PAYMENT_CHAIN,
              wire,
              { preflightCommitment: "confirmed" },
            ),
          );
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
          plan = await paymentApi.prepareOrder(quoted.order_id);
          if (plan.setup_instructions.length) await sendSetup(plan);
        }
      }

      // Reprepare only when the shared blockhash expired before purchase. The quote remains server-authoritative.
      const purchase = (activePlan: PreparePlan) => {
        return buildTransactionFromPlan(
          activePlan,
          activePlan.purchase_instructions,
          address,
        );
      };
      let built = purchase(plan);
      let signature: string;
      try {
        signature = base58Encode(
          await signAndSendTransaction(
            wallet,
            account,
            SOLANA_PAYMENT_CHAIN,
            built.wire,
            { preflightCommitment: "confirmed" },
          ),
        );
      } catch (error) {
        if (errorKind(error) !== "blockhash_expired") throw error;
        plan = await paymentApi.prepareOrder(quoted.order_id);
        built = purchase(plan);
        signature = base58Encode(
          await signAndSendTransaction(
            wallet,
            account,
            SOLANA_PAYMENT_CHAIN,
            built.wire,
            { preflightCommitment: "confirmed" },
          ),
        );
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
          {failure && <p role="alert">{paymentErrorText(failure, language)}</p>}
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
