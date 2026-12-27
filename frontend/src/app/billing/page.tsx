"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  CreditCard,
  Download,
  FileText,
  History,
  Receipt,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  X,
  XOctagon,
} from "lucide-react";
import { apiFetch, getToken } from "@/lib/api";
import type {
  PaymentTransaction,
  SubscriptionHistoryItem,
  SubscriptionPlan,
  UserSubscription,
} from "@/lib/types";
import { useAuth } from "@/components/AuthProvider";
import { UsageMeter } from "@/components/UsageMeter";

interface LedgerEntry {
  id: string;
  action: string;
  minutes_delta: number;
  note: string;
  render_job_id: string;
  created_at: string;
}

type ConfirmAction =
  | { kind: "cancel" }
  | { kind: "renew" }
  | { kind: "downgrade_free" }
  | { kind: "switch_plan"; plan: SubscriptionPlan; direction: "upgrade" | "downgrade" | "renew" };

declare global {
  interface Window {
    Razorpay?: new (opts: Record<string, unknown>) => { open: () => void };
  }
}

const AI_FEATURES_BY_CODE: Record<string, string[]> = {
  free_trial: [
    "AI scene & silence detection",
    "Timed captions & basic crop",
    "Watermarked preview export",
  ],
  starter: [
    "AI scene, silence & filler-word cuts",
    "Whisper/VAD timed captions",
    "Smart 9:16 face-tracked reframing",
    "Noise reduction & background music",
  ],
  creator: [
    "Everything in Starter",
    "150 editing minutes / month",
    "AI highlight reel & emphasis callouts",
    "Clean 1080p MP4 exports",
  ],
  pro: [
    "Everything in Creator",
    "400 editing minutes / month",
    "High-volume studio allowance",
    "Clean 1080p MP4 exports",
  ],
};

export default function BillingPage() {
  const router = useRouter();
  const { user, loading: authLoading, refreshMe } = useAuth();
  const [plans, setPlans] = useState<SubscriptionPlan[]>([]);
  const [subscription, setSubscription] = useState<UserSubscription | null>(null);
  const [subscriptionHistory, setSubscriptionHistory] = useState<SubscriptionHistoryItem[]>([]);
  const [transactions, setTransactions] = useState<PaymentTransaction[]>([]);
  const [ledger, setLedger] = useState<LedgerEntry[]>([]);
  const [retentionDays, setRetentionDays] = useState(30);
  const [activeTab, setActiveTab] = useState<"transactions" | "subscriptions" | "ledger">("transactions");
  const [confirmModal, setConfirmModal] = useState<ConfirmAction | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [downloadingInvoiceId, setDownloadingInvoiceId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadBilling = useCallback(async () => {
    try {
      const [plansRes, meRes] = await Promise.all([
        apiFetch<{ plans: SubscriptionPlan[] }>("/api/billing/plans"),
        apiFetch<{
          subscription: UserSubscription;
          subscription_history: SubscriptionHistoryItem[];
          transactions: PaymentTransaction[];
          ledger: LedgerEntry[];
        }>("/api/billing/me"),
      ]);
      setPlans(plansRes.plans);
      setSubscription(meRes.subscription);
      setSubscriptionHistory(meRes.subscription_history || []);
      setTransactions(meRes.transactions);
      setLedger(meRes.ledger);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load billing details");
    }
  }, []);

  useEffect(() => {
    if (!authLoading && !user) {
      router.push("/auth/login");
      return;
    }
    if (user) {
      setRetentionDays(user.retention_days);
      loadBilling();
    }
  }, [authLoading, user, router, loadBilling]);

  const executePlanCheckout = async (planCode: string) => {
    const idempotencyKey =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? `chk_${planCode}_${crypto.randomUUID()}`
        : `chk_${planCode}_${Date.now()}`;

    const checkout = await apiFetch<{
      transaction_id: string;
      plan_name: string;
      amount_inr: number;
      payment_mode: string;
      razorpay_key_id: string | null;
      razorpay_order_id: string | null;
      test_simulation_available: boolean;
    }>("/api/billing/checkout", {
      method: "POST",
      body: JSON.stringify({ plan_code: planCode, idempotency_key: idempotencyKey }),
    });

    if (checkout.test_simulation_available) {
      await apiFetch("/api/billing/verify", {
        method: "POST",
        body: JSON.stringify({
          transaction_id: checkout.transaction_id,
          simulate_test_payment: true,
        }),
      });
      setNotice(`Activated ${checkout.plan_name} in TEST mode (₹${checkout.amount_inr}).`);
      await refreshMe();
      await loadBilling();
      return;
    }

    if (checkout.razorpay_key_id && checkout.razorpay_order_id) {
      if (!window.Razorpay) {
        await new Promise<void>((resolve, reject) => {
          const script = document.createElement("script");
          script.src = "https://checkout.razorpay.com/v1/checkout.js";
          script.onload = () => resolve();
          script.onerror = () => reject(new Error("Failed to load Razorpay Checkout script"));
          document.body.appendChild(script);
        });
      }
      const rzp = new window.Razorpay!({
        key: checkout.razorpay_key_id,
        amount: checkout.amount_inr * 100,
        currency: "INR",
        name: "EditFlow AI",
        description: `${checkout.plan_name} Monthly Subscription`,
        order_id: checkout.razorpay_order_id,
        handler: async (resp: Record<string, string>) => {
          await apiFetch("/api/billing/verify", {
            method: "POST",
            body: JSON.stringify({
              transaction_id: checkout.transaction_id,
              razorpay_payment_id: resp.razorpay_payment_id,
              razorpay_order_id: resp.razorpay_order_id,
              razorpay_signature: resp.razorpay_signature,
            }),
          });
          setNotice(`Activated ${checkout.plan_name} subscription!`);
          await refreshMe();
          await loadBilling();
        },
      });
      rzp.open();
    }
  };

  const handleConfirmAction = async () => {
    if (!confirmModal || actionBusy) return;
    setActionBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (confirmModal.kind === "cancel") {
        await apiFetch("/api/billing/cancel", { method: "POST" });
        setNotice("Subscription scheduled to cancel at the end of the current billing period.");
      } else if (confirmModal.kind === "renew") {
        const res = await apiFetch<{ resumed: boolean }>("/api/billing/renew", { method: "POST" });
        if (res.resumed) {
          setNotice("Auto-renewal has been resumed on your subscription.");
        } else {
          await executePlanCheckout(subscription?.plan_code || "starter");
        }
      } else if (confirmModal.kind === "downgrade_free") {
        await apiFetch("/api/billing/downgrade-free", { method: "POST" });
        setNotice("Switched account to Free Trial plan.");
      } else if (confirmModal.kind === "switch_plan") {
        await executePlanCheckout(confirmModal.plan.code);
      }
      await refreshMe();
      await loadBilling();
      setConfirmModal(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Subscription action failed");
    } finally {
      setActionBusy(false);
    }
  };

  const handleDownloadInvoice = async (txId: string) => {
    setDownloadingInvoiceId(txId);
    setError(null);
    try {
      const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
      const token = getToken();
      const res = await fetch(`${API_BASE}/api/billing/transactions/${txId}/invoice`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || "Failed to download invoice");
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `EditFlow_Invoice_${txId.slice(0, 8).toUpperCase()}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invoice download failed");
    } finally {
      setDownloadingInvoiceId(null);
    }
  };

  const handleSaveRetention = async () => {
    setError(null);
    setNotice(null);
    try {
      await apiFetch("/api/auth/retention", {
        method: "PATCH",
        body: JSON.stringify({ retention_days: retentionDays }),
      });
      setNotice(`Auto-deletion retention period updated to ${retentionDays} days.`);
      await refreshMe();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update retention");
    }
  };

  if (authLoading || !user) {
    return <div className="py-12 text-center text-sm text-zinc-400">Loading billing settings...</div>;
  }

  const currentPlanSort =
    subscription?.plan_sort_order ??
    plans.find((p) => p.code === subscription?.plan_code)?.sort_order ??
    0;

  const periodEndFormatted = subscription
    ? new Date(subscription.current_period_end).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "—";

  return (
    <div className="space-y-8 pb-12">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">
            Subscription & Billing
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Manage editing-minute allowances, Razorpay subscriptions, invoices, and privacy retention.
          </p>
        </div>
        {subscription && (
          <div className="rounded-xl border border-white/10 bg-[#11111b] px-4 py-2 text-xs text-zinc-300">
            {subscription.payment_mode === "test" ? (
              <span>
                Environment: <strong className="text-amber-300">Razorpay Test Mode</strong> (no real charges)
              </span>
            ) : (
              <span>
                Environment: <strong className="text-emerald-300">Live Billing Mode</strong>
              </span>
            )}
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/30 p-3.5 text-sm text-rose-200"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {notice && (
        <div
          role="status"
          className="flex items-center gap-2.5 rounded-xl border border-emerald-500/40 bg-emerald-950/25 p-3.5 text-sm text-emerald-200"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          <span>{notice}</span>
        </div>
      )}

      {/* 1. Premium Usage Dashboard + 2. Subscription Management */}
      {subscription && (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <UsageMeter subscription={subscription} showManageButton={false} />
          </div>

          <div className="flex flex-col justify-between rounded-2xl border border-white/10 bg-[#11111b] p-6 lg:col-span-4">
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Subscription Management</h2>
                <CalendarClock className="h-4 w-4 text-violet-400" />
              </div>

              <div className="space-y-2.5 text-xs">
                <div className="flex items-center justify-between border-b border-white/5 pb-2">
                  <span className="text-zinc-400">Status</span>
                  <span className="font-semibold capitalize text-white">
                    {subscription.cancel_at_period_end ? "Active (Cancelling)" : subscription.status}
                  </span>
                </div>
                <div className="flex items-center justify-between border-b border-white/5 pb-2">
                  <span className="text-zinc-400">
                    {subscription.cancel_at_period_end ? "Cancellation Date" : "Next Billing Date"}
                  </span>
                  <span className="font-medium text-zinc-100">{periodEndFormatted}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-zinc-400">Renders This Cycle</span>
                  <span className="font-medium text-zinc-100">{subscription.renders_completed}</span>
                </div>
              </div>
            </div>

            <div className="mt-5 space-y-2.5">
              {subscription.plan_code !== "free_trial" ? (
                <>
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={() => setConfirmModal({ kind: "renew" })}
                    className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-violet-600/20 border border-violet-500/40 py-2.5 text-xs font-semibold text-violet-200 transition hover:bg-violet-600/30 disabled:opacity-50"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    <span>
                      {subscription.cancel_at_period_end ? "Resume Auto-Renewal" : "Renew / Top-up Cycle"}
                    </span>
                  </button>

                  {!subscription.cancel_at_period_end && (
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => setConfirmModal({ kind: "cancel" })}
                      className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-rose-500/30 bg-rose-950/20 py-2.5 text-xs font-semibold text-rose-200 transition hover:bg-rose-950/40 disabled:opacity-50"
                    >
                      <XOctagon className="h-3.5 w-3.5" />
                      <span>Cancel Subscription</span>
                    </button>
                  )}
                </>
              ) : (
                <p className="rounded-xl border border-white/10 bg-black/30 p-3 text-center text-xs text-zinc-400">
                  Upgrade to Starter, Creator, or Pro below for 20-minute videos and clean exports.
                </p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 3. Pricing Cards */}
      <div className="space-y-4">
        <div>
          <h2 className="text-lg font-semibold text-white">Monthly Plans (INR)</h2>
          <p className="text-xs text-zinc-400">
            All plan prices and limits are verified server-side. Switch anytime.
          </p>
        </div>

        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">
          {plans.map((p, idx) => {
            const sortOrder = p.sort_order ?? idx;
            const isCurrent = subscription?.plan_code === p.code;
            const isUpgrade = sortOrder > currentPlanSort;
            const features = AI_FEATURES_BY_CODE[p.code] || [
              "AI Video Intelligence pipeline",
              "Editable JSON plans",
              "Private S3 storage",
            ];

            return (
              <div
                key={p.code}
                className={`relative flex flex-col justify-between rounded-2xl border p-6 transition ${
                  isCurrent
                    ? "border-violet-500 bg-gradient-to-b from-violet-950/35 to-[#11111b] shadow-lg shadow-violet-950/25"
                    : p.code === "creator"
                    ? "border-violet-500/40 bg-[#11111b]"
                    : "border-white/10 bg-[#11111b]"
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-base font-bold text-white">{p.name}</h3>
                    {isCurrent ? (
                      <span className="rounded-full bg-violet-600 px-2.5 py-0.5 text-[10px] font-bold uppercase text-white">
                        Current
                      </span>
                    ) : p.code === "creator" ? (
                      <span className="rounded-full border border-violet-500/40 bg-violet-600/20 px-2.5 py-0.5 text-[10px] font-semibold uppercase text-violet-300">
                        Popular
                      </span>
                    ) : null}
                  </div>

                  <p className="mt-3 text-3xl font-extrabold text-white">
                    ₹{p.price_inr.toLocaleString("en-IN")}
                    <span className="text-xs font-normal text-zinc-400"> / mo</span>
                  </p>
                  <p className="mt-2 min-h-[32px] text-xs text-zinc-400">{p.description}</p>

                  <div className="mt-4 space-y-2 border-t border-white/10 pt-4 text-xs text-zinc-200">
                    <div className="flex justify-between">
                      <span className="text-zinc-400">Allowance</span>
                      <span className="font-semibold">
                        {p.code === "free_trial"
                          ? "1 preview (2 min)"
                          : `${Number(p.monthly_minutes)} min / mo`}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">Max Duration</span>
                      <span className="font-semibold">{Math.round(p.max_video_seconds / 60)} min / video</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">Export Resolution</span>
                      <span className="font-semibold">
                        {p.watermark_enabled ? "720p Preview" : "1080p HD MP4"}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-400">Watermark</span>
                      <span
                        className={`font-semibold ${
                          p.watermark_enabled ? "text-amber-300" : "text-emerald-300"
                        }`}
                      >
                        {p.watermark_enabled ? "Watermarked" : "No Watermark"}
                      </span>
                    </div>
                  </div>

                  <ul className="mt-4 space-y-1.5 border-t border-white/10 pt-4 text-xs text-zinc-300">
                    {features.map((feat) => (
                      <li key={feat} className="flex items-start gap-2">
                        <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-400" />
                        <span>{feat}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="mt-6">
                  {isCurrent ? (
                    <button
                      type="button"
                      disabled
                      className="w-full rounded-xl border border-violet-500/40 bg-violet-600/15 py-2.5 text-xs font-semibold text-violet-200 opacity-80"
                    >
                      Current Plan
                    </button>
                  ) : p.code === "free_trial" ? (
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => setConfirmModal({ kind: "downgrade_free" })}
                      className="w-full rounded-xl border border-white/15 bg-white/5 py-2.5 text-xs font-semibold text-zinc-200 transition hover:bg-white/10 disabled:opacity-50"
                    >
                      Downgrade to Free
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() =>
                        setConfirmModal({
                          kind: "switch_plan",
                          plan: p,
                          direction: isUpgrade ? "upgrade" : "downgrade",
                        })
                      }
                      className={`flex w-full items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-semibold transition disabled:opacity-50 ${
                        isUpgrade
                          ? "bg-violet-600 text-white shadow-md shadow-violet-600/25 hover:bg-violet-500"
                          : "border border-white/15 bg-white/5 text-white hover:bg-white/10"
                      }`}
                    >
                      <CreditCard className="h-3.5 w-3.5" />
                      <span>
                        {isUpgrade ? `Upgrade to ${p.name}` : `Downgrade to ${p.name}`}
                      </span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Retention Privacy Setting */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <ShieldCheck className="mt-0.5 h-5 w-5 text-violet-400" />
            <div>
              <h3 className="text-sm font-semibold text-white">Automatic Video Deletion Period</h3>
              <p className="text-xs text-zinc-400">
                Uploaded source videos and rendered MP4s are purged automatically from private storage after this period.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="retention-days" className="sr-only">
              Retention days
            </label>
            <input
              id="retention-days"
              type="number"
              min={1}
              max={365}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
              className="w-20 rounded-xl border border-white/10 bg-black/40 px-3 py-1.5 text-sm text-white"
            />
            <span className="text-xs text-zinc-400">days</span>
            <button
              type="button"
              onClick={handleSaveRetention}
              className="rounded-xl bg-white/10 px-4 py-1.5 text-xs font-semibold text-white hover:bg-white/20"
            >
              Save
            </button>
          </div>
        </div>
      </div>

      {/* 4. Billing History (Transactions, Subscription History, Minute Ledger) */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
          <h2 className="text-base font-semibold text-white">Billing & Usage History</h2>
          <div className="flex flex-wrap gap-1.5 rounded-xl border border-white/10 bg-black/40 p-1 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab("transactions")}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                activeTab === "transactions" ? "bg-violet-600 text-white" : "text-zinc-400 hover:text-white"
              }`}
            >
              <Receipt className="h-3.5 w-3.5" /> Transactions ({transactions.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("subscriptions")}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                activeTab === "subscriptions" ? "bg-violet-600 text-white" : "text-zinc-400 hover:text-white"
              }`}
            >
              <History className="h-3.5 w-3.5" /> Subscriptions ({subscriptionHistory.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("ledger")}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                activeTab === "ledger" ? "bg-violet-600 text-white" : "text-zinc-400 hover:text-white"
              }`}
            >
              <FileText className="h-3.5 w-3.5" /> Minute Ledger ({ledger.length})
            </button>
          </div>
        </div>

        {activeTab === "transactions" && (
          transactions.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/10 py-10 text-center">
              <Receipt className="mx-auto h-8 w-8 text-zinc-600" />
              <p className="mt-2 text-sm font-medium text-zinc-300">No payment transactions yet</p>
              <p className="mt-1 text-xs text-zinc-500">
                Completed Razorpay subscriptions and invoices will appear here.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-white/10 text-zinc-400">
                  <tr>
                    <th className="py-2.5 pr-4">Payment Date</th>
                    <th className="py-2.5 pr-4">Plan</th>
                    <th className="py-2.5 pr-4">Amount</th>
                    <th className="py-2.5 pr-4">Mode</th>
                    <th className="py-2.5 pr-4">Status</th>
                    <th className="py-2.5 pr-4">Reference</th>
                    <th className="py-2.5 text-right">Invoice</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {transactions.map((t) => (
                    <tr key={t.id}>
                      <td className="py-3 pr-4 text-zinc-300">
                        {new Date(t.created_at).toLocaleString("en-IN", {
                          day: "numeric",
                          month: "short",
                          year: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </td>
                      <td className="py-3 pr-4 font-semibold uppercase text-white">{t.plan_code}</td>
                      <td className="py-3 pr-4 font-semibold text-white">
                        ₹{t.amount_inr.toLocaleString("en-IN")}
                      </td>
                      <td className="py-3 pr-4">
                        <span
                          className={`rounded px-2 py-0.5 text-[10px] font-bold uppercase ${
                            t.payment_mode === "live"
                              ? "bg-emerald-500/20 text-emerald-300"
                              : "bg-amber-500/20 text-amber-300"
                          }`}
                        >
                          {t.payment_mode}
                        </span>
                      </td>
                      <td className="py-3 pr-4">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize ${
                            t.status === "paid"
                              ? "bg-emerald-500/15 text-emerald-300"
                              : t.status === "failed"
                              ? "bg-rose-500/15 text-rose-300"
                              : "bg-zinc-800 text-zinc-300"
                          }`}
                        >
                          {t.status}
                        </span>
                      </td>
                      <td className="py-3 pr-4 font-mono text-[11px] text-zinc-400">
                        {t.razorpay_payment_id || t.razorpay_order_id}
                      </td>
                      <td className="py-3 text-right">
                        {t.status === "paid" ? (
                          <button
                            type="button"
                            disabled={downloadingInvoiceId === t.id}
                            onClick={() => handleDownloadInvoice(t.id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] font-semibold text-violet-200 hover:bg-white/10 disabled:opacity-50"
                          >
                            <Download className="h-3 w-3" />
                            <span>{downloadingInvoiceId === t.id ? "..." : "PDF"}</span>
                          </button>
                        ) : (
                          <span className="text-zinc-600">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}

        {activeTab === "subscriptions" && (
          subscriptionHistory.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/10 py-10 text-center text-xs text-zinc-500">
              No subscription history found.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-white/10 text-zinc-400">
                  <tr>
                    <th className="py-2.5 pr-4">Plan</th>
                    <th className="py-2.5 pr-4">Status</th>
                    <th className="py-2.5 pr-4">Mode</th>
                    <th className="py-2.5 pr-4">Period Start</th>
                    <th className="py-2.5 pr-4">Period End</th>
                    <th className="py-2.5 text-right">Usage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {subscriptionHistory.map((s) => (
                    <tr key={s.id}>
                      <td className="py-3 pr-4 font-semibold text-white">{s.plan_name}</td>
                      <td className="py-3 pr-4 capitalize text-zinc-200">
                        {s.cancel_at_period_end ? `${s.status} (cancelling)` : s.status}
                      </td>
                      <td className="py-3 pr-4 uppercase text-zinc-400">{s.payment_mode}</td>
                      <td className="py-3 pr-4 text-zinc-300">
                        {new Date(s.current_period_start).toLocaleDateString("en-IN")}
                      </td>
                      <td className="py-3 pr-4 text-zinc-300">
                        {new Date(s.current_period_end).toLocaleDateString("en-IN")}
                      </td>
                      <td className="py-3 text-right font-mono text-zinc-200">
                        {s.minutes_used.toFixed(2)} / {s.minutes_allowance.toFixed(0)}m
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}

        {activeTab === "ledger" && (
          ledger.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/10 py-10 text-center">
              <FileText className="mx-auto h-8 w-8 text-zinc-600" />
              <p className="mt-2 text-sm font-medium text-zinc-300">No render charges recorded yet</p>
              <p className="mt-1 text-xs text-zinc-500">
                Minute reservations, deductions, and failure releases will appear here.
              </p>
            </div>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {ledger.map((l) => (
                <div
                  key={l.id}
                  className="flex items-center justify-between rounded-xl border border-white/10 bg-black/30 px-3.5 py-2.5 text-xs"
                >
                  <div className="min-w-0 pr-3">
                    <p className="font-semibold capitalize text-white">{l.action}</p>
                    <p className="truncate text-zinc-400">{l.note}</p>
                  </div>
                  <div className="text-right shrink-0">
                    <span
                      className={`font-mono font-semibold ${
                        l.action === "release"
                          ? "text-emerald-400"
                          : l.action === "deduct"
                          ? "text-violet-300"
                          : "text-amber-300"
                      }`}
                    >
                      {l.minutes_delta > 0 ? `+${l.minutes_delta}` : l.minutes_delta}m
                    </span>
                    <p className="text-[10px] text-zinc-500">
                      {new Date(l.created_at).toLocaleDateString("en-IN")}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )
        )}
      </div>

      {/* Confirmation Modal */}
      {confirmModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="confirm-dialog-title"
        >
          <div className="w-full max-w-md rounded-2xl border border-white/15 bg-[#12121d] p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 id="confirm-dialog-title" className="text-base font-bold text-white">
                {confirmModal.kind === "cancel" && "Confirm Subscription Cancellation"}
                {confirmModal.kind === "renew" &&
                  (subscription?.cancel_at_period_end ? "Resume Auto-Renewal" : "Confirm Cycle Renewal")}
                {confirmModal.kind === "downgrade_free" && "Downgrade to Free Trial"}
                {confirmModal.kind === "switch_plan" &&
                  `${confirmModal.direction === "upgrade" ? "Upgrade" : "Downgrade"} to ${confirmModal.plan.name}`}
              </h3>
              <button
                type="button"
                aria-label="Close confirmation dialog"
                onClick={() => !actionBusy && setConfirmModal(null)}
                className="rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <p className="text-xs leading-relaxed text-zinc-300">
              {confirmModal.kind === "cancel" &&
                `Your ${subscription?.plan_name} plan will remain active until ${periodEndFormatted}, after which it will not renew.`}
              {confirmModal.kind === "renew" &&
                (subscription?.cancel_at_period_end
                  ? `Resume monthly renewal for ${subscription?.plan_name} (₹${subscription?.plan_price_inr}/mo)?`
                  : `Start a new ${subscription?.plan_name} billing cycle via Razorpay?`)}
              {confirmModal.kind === "downgrade_free" &&
                "Your paid subscription will be cancelled immediately and your account will switch to Free Trial (1 watermarked preview up to 2 minutes)."}
              {confirmModal.kind === "switch_plan" &&
                `Proceed to checkout for ${confirmModal.plan.name} at ₹${confirmModal.plan.price_inr.toLocaleString(
                  "en-IN"
                )}/month (${Number(confirmModal.plan.monthly_minutes)} editing minutes)?`}
            </p>

            <div className="flex justify-end gap-2.5 pt-2">
              <button
                type="button"
                disabled={actionBusy}
                onClick={() => setConfirmModal(null)}
                className="rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-xs font-semibold text-zinc-200 hover:bg-white/10"
              >
                Keep Current
              </button>
              <button
                type="button"
                disabled={actionBusy}
                onClick={handleConfirmAction}
                className={`rounded-xl px-4 py-2 text-xs font-semibold text-white disabled:opacity-50 ${
                  confirmModal.kind === "cancel" || confirmModal.kind === "downgrade_free"
                    ? "bg-rose-600 hover:bg-rose-500"
                    : "bg-violet-600 hover:bg-violet-500"
                }`}
              >
                {actionBusy ? "Processing..." : "Confirm"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
