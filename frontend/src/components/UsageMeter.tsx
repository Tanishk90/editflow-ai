"use client";

import Link from "next/link";
import { Calendar, Clock, Film, Shield } from "lucide-react";
import type { UserSubscription } from "@/lib/types";

interface Props {
  subscription: UserSubscription;
  showManageButton?: boolean;
}

export function UsageMeter({ subscription, showManageButton = true }: Props) {
  const allowance = Number(subscription.minutes_allowance) || 1;
  const used = Number(subscription.minutes_used);
  const reserved = Number(subscription.minutes_reserved);
  const remaining = Number(subscription.minutes_remaining);
  const usedPct = Math.min(100, (used / allowance) * 100);
  const reservedPct = Math.min(100 - usedPct, (reserved / allowance) * 100);
  const availablePct = Math.max(0, 100 - usedPct - reservedPct);

  const resetDate = new Date(subscription.current_period_end).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

  const exportQuality =
    subscription.export_resolution ||
    (subscription.watermark_enabled ? "720p Watermarked Preview" : "1080p Full HD MP4");

  return (
    <div className="rounded-2xl border border-white/10 bg-gradient-to-br from-[#131222] via-[#101019] to-[#0b0b12] p-6 shadow-xl shadow-black/30">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Active Subscription
            </span>
            <span className="rounded-full border border-violet-500/40 bg-violet-600/20 px-2.5 py-0.5 text-xs font-semibold text-violet-200">
              {subscription.plan_name}
            </span>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                subscription.cancel_at_period_end
                  ? "border border-amber-500/40 bg-amber-500/15 text-amber-300"
                  : "border border-emerald-500/30 bg-emerald-500/15 text-emerald-300"
              }`}
            >
              {subscription.cancel_at_period_end ? "Cancels at Period End" : subscription.status}
            </span>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
                subscription.payment_mode === "live"
                  ? "bg-emerald-500/20 text-emerald-300"
                  : "bg-amber-500/20 text-amber-300"
              }`}
            >
              {subscription.payment_mode} mode
            </span>
          </div>

          <div className="mt-3 flex items-baseline gap-2.5">
            <span className="text-4xl font-extrabold tracking-tight text-white">
              {remaining.toFixed(2)}
            </span>
            <span className="text-sm font-medium text-zinc-400">
              / {allowance.toFixed(0)} editing minutes remaining
            </span>
          </div>
        </div>

        {showManageButton && (
          <Link
            href="/billing"
            className="rounded-xl border border-violet-500/40 bg-violet-600/20 px-4 py-2 text-xs font-semibold text-violet-200 transition hover:bg-violet-600/30"
          >
            Manage Subscription
          </Link>
        )}
      </div>

      {/* Progress Bar */}
      <div className="mt-5 space-y-2">
        <div
          className="h-3.5 w-full overflow-hidden rounded-full bg-zinc-900 ring-1 ring-white/10"
          role="progressbar"
          aria-valuenow={Math.round(usedPct)}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Monthly editing minutes used"
        >
          <div className="flex h-full w-full">
            <div
              className="bg-gradient-to-r from-violet-600 to-fuchsia-500 transition-all duration-300"
              style={{ width: `${usedPct}%` }}
              title={`Used: ${used.toFixed(2)} min`}
            />
            <div
              className="bg-amber-400/80 transition-all duration-300"
              style={{ width: `${reservedPct}%` }}
              title={`Reserved: ${reserved.toFixed(2)} min`}
            />
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-400">
          <span>{usedPct.toFixed(1)}% used • {availablePct.toFixed(1)}% available</span>
          <span>Allowance resets / ends on <strong className="text-zinc-200">{resetDate}</strong></span>
        </div>
      </div>

      {/* Metric Breakdown */}
      <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-white/10 bg-black/30 p-3">
          <div className="flex items-center gap-1.5 text-[11px] text-zinc-400">
            <Clock className="h-3.5 w-3.5 text-violet-400" />
            <span>Used</span>
          </div>
          <p className="mt-1 text-base font-bold text-white">{used.toFixed(2)}m</p>
        </div>

        <div className="rounded-xl border border-white/10 bg-black/30 p-3">
          <div className="flex items-center gap-1.5 text-[11px] text-zinc-400">
            <Clock className="h-3.5 w-3.5 text-amber-400" />
            <span>Reserved (In-Flight)</span>
          </div>
          <p className="mt-1 text-base font-bold text-amber-300">{reserved.toFixed(2)}m</p>
        </div>

        <div className="rounded-xl border border-white/10 bg-black/30 p-3">
          <div className="flex items-center gap-1.5 text-[11px] text-zinc-400">
            <Film className="h-3.5 w-3.5 text-violet-400" />
            <span>Max Video Length</span>
          </div>
          <p className="mt-1 text-base font-bold text-white">
            {Math.round(subscription.max_video_seconds / 60)} min
          </p>
        </div>

        <div className="rounded-xl border border-white/10 bg-black/30 p-3">
          <div className="flex items-center gap-1.5 text-[11px] text-zinc-400">
            {subscription.watermark_enabled ? (
              <Shield className="h-3.5 w-3.5 text-amber-400" />
            ) : (
              <Calendar className="h-3.5 w-3.5 text-emerald-400" />
            )}
            <span>Export Quality</span>
          </div>
          <p className="mt-1 text-xs font-semibold text-zinc-100">{exportQuality}</p>
        </div>
      </div>
    </div>
  );
}
