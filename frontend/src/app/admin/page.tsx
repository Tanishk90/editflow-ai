"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Trash2, Save, Users, Activity, AlertTriangle, IndianRupee } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { SubscriptionPlan } from "@/lib/types";
import { useAuth } from "@/components/AuthProvider";

interface AdminOverview {
  metrics: {
    total_users: number;
    total_projects: number;
    total_jobs: number;
    completed_jobs: number;
    failed_jobs: number;
    total_minutes_charged: number;
    estimated_processing_cost_inr: number;
    test_revenue_inr: number;
    live_revenue_inr: number;
  };
  users: Array<{
    id: string;
    email: string;
    full_name: string;
    role: string;
    plan_name: string;
    minutes_used: number;
    minutes_allowance: number;
  }>;
  jobs: Array<{
    id: string;
    project_id: string;
    status: string;
    charge_status: string;
    minutes_charged: number;
    estimated_cost_inr: number;
    error_message: string | null;
    retry_count: number;
  }>;
  plans: SubscriptionPlan[];
}

export default function AdminDashboardPage() {
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();
  const [data, setData] = useState<AdminOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAdmin = useCallback(async () => {
    try {
      const res = await apiFetch<AdminOverview>("/api/admin/overview");
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load admin dashboard");
    }
  }, []);

  useEffect(() => {
    if (!authLoading) {
      if (!user) {
        router.push("/auth/login");
      } else if (user.role !== "admin") {
        setError("Admin privileges required to view this dashboard.");
      } else {
        loadAdmin();
      }
    }
  }, [authLoading, user, router, loadAdmin]);

  const handlePlanSave = async (plan: SubscriptionPlan) => {
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/api/admin/plans/${plan.code}`, {
        method: "PATCH",
        body: JSON.stringify({
          price_inr: plan.price_inr,
          monthly_minutes: Number(plan.monthly_minutes),
          max_video_seconds: plan.max_video_seconds,
          watermark_enabled: plan.watermark_enabled,
        }),
      });
      setNotice(`Updated ${plan.name} pricing.`);
      loadAdmin();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Plan update failed");
    }
  };

  const handleRetentionRun = async () => {
    setError(null);
    try {
      const res = await apiFetch<{ purged_projects: number }>("/api/admin/retention/run", {
        method: "POST",
      });
      setNotice(`Auto-retention sweep completed: ${res.purged_projects} expired projects purged.`);
      loadAdmin();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retention sweep failed");
    }
  };

  if (error && !data) {
    return <div className="py-12 text-center text-sm text-rose-400">{error}</div>;
  }
  if (!data) {
    return <div className="py-12 text-center text-sm text-zinc-400">Loading admin console...</div>;
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Admin Operations Console</h1>
          <p className="mt-1 text-sm text-zinc-400">
            Users, render jobs, usage, failures, editable INR pricing, and estimated processing costs.
          </p>
        </div>
        <button
          type="button"
          onClick={handleRetentionRun}
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-xs font-semibold text-white hover:bg-white/10"
        >
          <Trash2 className="h-4 w-4 text-violet-400" />
          <span>Run Retention Purge Now</span>
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 p-3 text-sm text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/25 p-3 text-sm text-emerald-200">
          {notice}
        </div>
      )}

      {/* KPIs */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <Users className="h-4 w-4 text-violet-400" /> Users & Projects
          </div>
          <p className="mt-2 text-2xl font-bold text-white">
            {data.metrics.total_users} <span className="text-xs text-zinc-400">users / {data.metrics.total_projects} proj</span>
          </p>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <Activity className="h-4 w-4 text-violet-400" /> Charged Render Minutes
          </div>
          <p className="mt-2 text-2xl font-bold text-white">
            {data.metrics.total_minutes_charged.toFixed(2)}m
          </p>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <AlertTriangle className="h-4 w-4 text-amber-400" /> Jobs (Completed / Failed)
          </div>
          <p className="mt-2 text-2xl font-bold text-white">
            {data.metrics.completed_jobs} <span className="text-sm text-rose-400">/ {data.metrics.failed_jobs} failed</span>
          </p>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <IndianRupee className="h-4 w-4 text-emerald-400" /> Est. Compute Cost & Revenue
          </div>
          <p className="mt-2 text-xl font-bold text-white">
            ₹{data.metrics.estimated_processing_cost_inr.toFixed(2)}{" "}
            <span className="text-xs font-normal text-zinc-400">cost</span>
          </p>
          <p className="mt-1 text-xs text-zinc-400">
            Test rev: ₹{data.metrics.test_revenue_inr} • Live rev: ₹{data.metrics.live_revenue_inr}
          </p>
        </div>
      </div>

      {/* Editable Plan Pricing */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5 space-y-4">
        <h2 className="text-base font-semibold text-white">Editable Subscription Plans (INR)</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-white/10 text-zinc-400">
              <tr>
                <th className="py-2 pr-4">Plan</th>
                <th className="py-2 pr-4">Price (₹)</th>
                <th className="py-2 pr-4">Minutes</th>
                <th className="py-2 pr-4">Max Sec</th>
                <th className="py-2 pr-4">Watermark</th>
                <th className="py-2">Save</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {data.plans.map((p, idx) => (
                <tr key={p.code}>
                  <td className="py-2.5 pr-4 font-semibold text-white">{p.name}</td>
                  <td className="py-2.5 pr-4">
                    <input
                      type="number"
                      value={p.price_inr}
                      onChange={(e) => {
                        const next = [...data.plans];
                        next[idx] = { ...p, price_inr: Number(e.target.value) };
                        setData({ ...data, plans: next });
                      }}
                      className="w-24 rounded-lg border border-white/10 bg-black/40 px-2 py-1 text-white"
                    />
                  </td>
                  <td className="py-2.5 pr-4">
                    <input
                      type="number"
                      value={Number(p.monthly_minutes)}
                      onChange={(e) => {
                        const next = [...data.plans];
                        next[idx] = { ...p, monthly_minutes: Number(e.target.value) };
                        setData({ ...data, plans: next });
                      }}
                      className="w-24 rounded-lg border border-white/10 bg-black/40 px-2 py-1 text-white"
                    />
                  </td>
                  <td className="py-2.5 pr-4">
                    <input
                      type="number"
                      value={p.max_video_seconds}
                      onChange={(e) => {
                        const next = [...data.plans];
                        next[idx] = { ...p, max_video_seconds: Number(e.target.value) };
                        setData({ ...data, plans: next });
                      }}
                      className="w-24 rounded-lg border border-white/10 bg-black/40 px-2 py-1 text-white"
                    />
                  </td>
                  <td className="py-2.5 pr-4">
                    <input
                      type="checkbox"
                      checked={p.watermark_enabled}
                      onChange={(e) => {
                        const next = [...data.plans];
                        next[idx] = { ...p, watermark_enabled: e.target.checked };
                        setData({ ...data, plans: next });
                      }}
                      className="accent-violet-600"
                    />
                  </td>
                  <td className="py-2.5">
                    <button
                      type="button"
                      onClick={() => handlePlanSave(p)}
                      className="inline-flex items-center gap-1 rounded-lg bg-violet-600 px-3 py-1 font-semibold text-white hover:bg-violet-500"
                    >
                      <Save className="h-3.5 w-3.5" /> Save
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Users & Recent Jobs */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5">
          <h3 className="text-sm font-semibold text-white">Users & Minute Usage</h3>
          <div className="mt-3 space-y-2 max-h-80 overflow-y-auto text-xs">
            {data.users.map((u) => (
              <div key={u.id} className="flex items-center justify-between rounded-xl border border-white/10 bg-black/30 px-3 py-2">
                <div>
                  <p className="font-semibold text-white">{u.full_name} ({u.role})</p>
                  <p className="text-zinc-400">{u.email}</p>
                </div>
                <div className="text-right">
                  <p className="text-violet-300">{u.plan_name}</p>
                  <p className="text-zinc-400">{u.minutes_used.toFixed(2)} / {u.minutes_allowance.toFixed(2)}m</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-5">
          <h3 className="text-sm font-semibold text-white">Recent Render Jobs & Failures</h3>
          <div className="mt-3 space-y-2 max-h-80 overflow-y-auto text-xs">
            {data.jobs.map((j) => (
              <div key={j.id} className="rounded-xl border border-white/10 bg-black/30 px-3 py-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-zinc-300">{j.id.slice(0, 8)}</span>
                  <span className={`font-semibold uppercase ${j.status === "failed" ? "text-rose-400" : "text-emerald-400"}`}>
                    {j.status} ({j.charge_status})
                  </span>
                </div>
                <p className="mt-1 text-zinc-400">
                  {j.minutes_charged}m • Est. cost ₹{j.estimated_cost_inr} • Retries: {j.retry_count}
                </p>
                {j.error_message && <p className="mt-1 text-rose-300">{j.error_message}</p>}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
