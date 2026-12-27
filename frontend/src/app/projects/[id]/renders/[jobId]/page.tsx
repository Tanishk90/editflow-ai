"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw, ArrowLeft, CheckCircle2, XCircle, Loader2, Edit3 } from "lucide-react";
import { apiFetch, formatSeconds } from "@/lib/api";
import type { RenderJob } from "@/lib/types";
import { useAuth } from "@/components/AuthProvider";
import { VideoComparePlayer } from "@/components/VideoComparePlayer";

export default function RenderStatusPage() {
  const params = useParams<{ id: string; jobId: string }>();
  const router = useRouter();
  const { user, loading: authLoading, refreshMe } = useAuth();
  const [job, setJob] = useState<RenderJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);

  const loadJob = useCallback(async () => {
    try {
      const res = await apiFetch<{ render_job: RenderJob }>(`/api/renders/${params.jobId}`);
      setJob(res.render_job);
      if (res.render_job.status === "completed" || res.render_job.status === "failed") {
        refreshMe();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load render status");
    }
  }, [params.jobId, refreshMe]);

  useEffect(() => {
    if (!authLoading && !user) {
      router.push("/auth/login");
      return;
    }
    if (user) {
      loadJob();
    }
  }, [authLoading, user, router, loadJob]);

  useEffect(() => {
    if (!job || (job.status !== "queued" && job.status !== "processing")) return;
    const timer = setInterval(loadJob, 2000);
    return () => clearInterval(timer);
  }, [job, loadJob]);

  const handleRetry = async () => {
    setRetrying(true);
    setError(null);
    try {
      const res = await apiFetch<{ render_job: RenderJob }>(`/api/renders/${params.jobId}/retry`, {
        method: "POST",
      });
      setJob(res.render_job);
      await refreshMe();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed");
    } finally {
      setRetrying(false);
    }
  };

  if (!job) {
    return (
      <div className="py-12 text-center text-sm text-zinc-400">
        {error ? <span className="text-rose-400">{error}</span> : "Loading render status..."}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link
            href={`/projects/${params.id}`}
            className="inline-flex items-center gap-1 text-xs text-zinc-400 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Editing Workspace
          </Link>
          <h1 className="mt-1 text-2xl font-bold text-white">Render Job (Plan v{job.plan_version})</h1>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Link
            href={`/projects/${params.id}`}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-xs font-semibold text-white hover:bg-white/10"
          >
            <Edit3 className="h-4 w-4 text-violet-400" />
            <span>Revise Plan (Requires New Render)</span>
          </Link>

          {job.status === "completed" && job.download_url && (
            <a
              href={job.download_url}
              className="inline-flex items-center gap-1.5 rounded-xl bg-violet-600 px-5 py-2 text-xs font-semibold text-white shadow-lg shadow-violet-600/30 hover:bg-violet-500"
            >
              <Download className="h-4 w-4" />
              <span>Download Finished MP4</span>
            </a>
          )}
        </div>
      </div>

      {/* Status Card */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            {(job.status === "queued" || job.status === "processing") && (
              <Loader2 className="h-6 w-6 animate-spin text-violet-400" />
            )}
            {job.status === "completed" && <CheckCircle2 className="h-6 w-6 text-emerald-400" />}
            {job.status === "failed" && <XCircle className="h-6 w-6 text-rose-400" />}
            <div>
              <p className="text-base font-semibold capitalize text-white">
                {job.status} — {job.current_step}
              </p>
              <p className="text-xs text-zinc-400">
                Minutes: {Number(job.minutes_charged).toFixed(2)}m • Charge status:{" "}
                <strong className="uppercase text-violet-300">{job.charge_status}</strong>
                {job.watermarked ? " • Watermarked Preview" : ""}
              </p>
            </div>
          </div>
          <span className="text-sm font-bold text-violet-300">{job.progress_pct}%</span>
        </div>

        <div className="h-2.5 w-full overflow-hidden rounded-full bg-black/50">
          <div
            className={`h-full transition-all ${
              job.status === "failed"
                ? "bg-rose-500"
                : job.status === "completed"
                ? "bg-emerald-500"
                : "bg-gradient-to-r from-violet-600 to-fuchsia-500"
            }`}
            style={{ width: `${job.progress_pct}%` }}
          />
        </div>

        {job.status === "failed" && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 p-4 space-y-3">
            <p className="text-sm text-rose-200">
              <strong>Render failed:</strong> {job.error_message || "Unknown FFmpeg error"}
            </p>
            <p className="text-xs text-zinc-300">
              Reserved minutes have been released. You can retry this job without being double-charged.
            </p>
            <button
              type="button"
              disabled={retrying}
              onClick={handleRetry}
              className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-60"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>{retrying ? "Re-queueing..." : "Retry Failed Render"}</span>
            </button>
          </div>
        )}

        {job.status === "completed" && (
          <div className="flex flex-wrap gap-6 text-xs text-zinc-400">
            <span>Output duration: {formatSeconds(job.output_duration_seconds)}</span>
            {job.output_size_bytes && (
              <span>Output size: {(job.output_size_bytes / (1024 * 1024)).toFixed(2)} MB</span>
            )}
            <span>Download link expires automatically in 15 minutes for privacy.</span>
          </div>
        )}
      </div>

      {job.status === "completed" && (
        <VideoComparePlayer sourceUrl={job.source_preview_url} outputUrl={job.output_preview_url} />
      )}

      {job.worker_logs && (
        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Render Logs</h3>
          <pre className="mt-2 overflow-x-auto whitespace-pre-wrap text-xs text-zinc-300">
            {job.worker_logs}
          </pre>
        </div>
      )}
    </div>
  );
}
