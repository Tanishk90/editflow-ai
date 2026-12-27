"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Sparkles, Play, Save, Clock, AlertCircle, CheckCircle2, ArrowRight, Brain, RefreshCw, Loader2 } from "lucide-react";
import { apiFetch, formatSeconds } from "@/lib/api";
import type { AnalysisJob, EditPlan, EditingPreset, Project, RenderJob } from "@/lib/types";
import { useAuth } from "@/components/AuthProvider";
import { EditPlanEditor } from "@/components/EditPlanEditor";

export default function ProjectWorkspacePage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { user, subscription, loading: authLoading, refreshMe } = useAuth();

  const [project, setProject] = useState<Project | null>(null);
  const [analysisJob, setAnalysisJob] = useState<AnalysisJob | null>(null);
  const [presets, setPresets] = useState<EditingPreset[]>([]);
  const [selectedPreset, setSelectedPreset] = useState<string>("");
  const [jobs, setJobs] = useState<RenderJob[]>([]);
  const [prompt, setPrompt] = useState("");
  const [plan, setPlan] = useState<EditPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadProject = useCallback(async () => {
    try {
      const res = await apiFetch<{
        project: Project;
        analysis_job: AnalysisJob | null;
        render_jobs: RenderJob[];
      }>(`/api/projects/${params.id}`);
      setProject(res.project);
      setAnalysisJob(res.analysis_job);
      setSelectedPreset(res.project.preset_id || "");
      setJobs(res.render_jobs);
      setPrompt(res.project.prompt || "");
      setPlan(res.project.edit_plan_json);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load project");
    } finally {
      setLoading(false);
    }
  }, [params.id]);

  useEffect(() => {
    apiFetch<{ presets: EditingPreset[] }>("/api/projects/presets")
      .then((res) => setPresets(res.presets))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!authLoading && !user) {
      router.push("/auth/login");
      return;
    }
    if (user) {
      loadProject();
    }
  }, [authLoading, user, router, loadProject]);

  useEffect(() => {
    if (!analysisJob || (analysisJob.status !== "queued" && analysisJob.status !== "processing")) return;
    const timer = setInterval(async () => {
      try {
        const res = await apiFetch<{
          analysis_status: string;
          analysis_job: AnalysisJob | null;
        }>(`/api/projects/${params.id}/analysis`);
        if (res.analysis_job) {
          setAnalysisJob(res.analysis_job);
          if (res.analysis_job.status === "completed" || res.analysis_job.status === "failed") {
            loadProject();
          }
        }
      } catch {
        // ignore transient polling error
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [analysisJob, params.id, loadProject]);

  const handleRetryAnalysis = async () => {
    setError(null);
    try {
      const res = await apiFetch<{ analysis_job: AnalysisJob }>(`/api/projects/${params.id}/analysis/retry`, {
        method: "POST",
      });
      setAnalysisJob(res.analysis_job);
      setMessage("Re-queued AI Video Intelligence analysis.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retry analysis");
    }
  };

  const handleGeneratePlan = async () => {
    if (!prompt.trim()) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<{ project: Project; ai_provider: string }>(
        `/api/projects/${params.id}/plan`,
        {
          method: "POST",
          body: JSON.stringify({ prompt, preset_id: selectedPreset || null }),
        }
      );
      setProject(res.project);
      setPlan(res.project.edit_plan_json);
      setMessage(`Generated editing plan v${res.project.plan_version} (provider: ${res.ai_provider}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate plan");
    } finally {
      setBusy(false);
    }
  };

  const handleSavePlan = async () => {
    if (!plan) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<{ project: Project }>(`/api/projects/${params.id}/plan`, {
        method: "PUT",
        body: JSON.stringify({ edit_plan: plan }),
      });
      setProject(res.project);
      setPlan(res.project.edit_plan_json);
      setMessage(`Saved editing plan v${res.project.plan_version}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save plan");
    } finally {
      setBusy(false);
    }
  };

  const handleApproveAndRender = async () => {
    if (!plan || !project) return;
    setBusy(true);
    setError(null);
    try {
      // Save latest edits first, then enqueue with unique idempotency key
      await apiFetch(`/api/projects/${params.id}/plan`, {
        method: "PUT",
        body: JSON.stringify({ edit_plan: plan }),
      });
      const idempotencyKey =
        typeof crypto !== "undefined" && crypto.randomUUID
          ? crypto.randomUUID()
          : `${project.id}-${Date.now()}`;
      const res = await apiFetch<{ render_job: RenderJob }>(`/api/projects/${params.id}/renders`, {
        method: "POST",
        body: JSON.stringify({
          idempotency_key: idempotencyKey,
          confirm_revision_charge: true,
        }),
      });
      await refreshMe();
      router.push(`/projects/${params.id}/renders/${res.render_job.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start render");
      setBusy(false);
    }
  };

  if (loading) return <div className="py-12 text-center text-sm text-zinc-400">Loading editing workspace...</div>;
  if (!project) return <div className="py-12 text-center text-sm text-rose-400">{error || "Project not found"}</div>;

  const estMinutes = Number(project.estimated_charge_minutes || 0);
  const remainingMinutes = subscription ? Number(subscription.minutes_remaining) : 0;
  const hasInsufficientMinutes = remainingMinutes < estMinutes;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold text-white">{project.title}</h1>
            <span className="rounded-full bg-violet-600/20 px-2.5 py-0.5 text-xs font-semibold text-violet-300">
              Plan v{project.plan_version}
            </span>
          </div>
          <p className="mt-1 text-xs text-zinc-400">
            Source: {project.source_filename} • {formatSeconds(project.source_duration_seconds)} •{" "}
            {project.source_width}×{project.source_height}
          </p>
        </div>
        <Link href="/dashboard" className="text-xs text-zinc-400 hover:text-white">
          ← Back to Dashboard
        </Link>
      </div>

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/30 p-3.5 text-sm text-rose-200">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}
      {message && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/25 p-3.5 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          <span>{message}</span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Video Preview + Prompt + Approval Box */}
        <div className="space-y-5 lg:col-span-5">
          <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Source Video Preview
            </span>
            {project.source_preview_url ? (
              <video
                src={project.source_preview_url}
                controls
                playsInline
                className="mt-3 max-h-[320px] w-full rounded-xl bg-black object-contain"
              />
            ) : (
              <div className="mt-3 flex h-48 items-center justify-center rounded-xl bg-black/40 text-xs text-zinc-500">
                Preview unavailable
              </div>
            )}
          </div>

          {/* Video Intelligence Progress & Insights */}
          <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-violet-300">
                <Brain className="h-4 w-4 text-violet-400" />
                <span>AI Video Intelligence</span>
              </div>
              <button
                type="button"
                onClick={handleRetryAnalysis}
                className="inline-flex items-center gap-1 text-[11px] text-zinc-400 hover:text-white"
              >
                <RefreshCw className="h-3 w-3" /> Re-analyze
              </button>
            </div>

            {analysisJob && (analysisJob.status === "queued" || analysisJob.status === "processing") && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-xs text-zinc-300">
                  <span className="flex items-center gap-1.5">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-400" />
                    {analysisJob.current_step}
                  </span>
                  <span>{analysisJob.progress_pct}%</span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-black/50">
                  <div
                    className="h-full bg-violet-500 transition-all"
                    style={{ width: `${analysisJob.progress_pct}%` }}
                  />
                </div>
              </div>
            )}

            {analysisJob && analysisJob.status === "failed" && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 p-3 text-xs text-rose-200 space-y-2">
                <p>Analysis failed: {analysisJob.error_message || "Unknown worker error"}</p>
                <button
                  type="button"
                  onClick={handleRetryAnalysis}
                  className="rounded-lg bg-rose-600 px-3 py-1 font-semibold text-white hover:bg-rose-500"
                >
                  Retry Analysis
                </button>
              </div>
            )}

            {project.analysis_json && (
              <div className="space-y-2 text-xs">
                <div className="grid grid-cols-3 gap-2">
                  <div className="rounded-lg bg-black/30 p-2">
                    <p className="text-zinc-500">Scenes</p>
                    <p className="font-semibold text-white">{project.analysis_json.scenes.length}</p>
                  </div>
                  <div className="rounded-lg bg-black/30 p-2">
                    <p className="text-zinc-500">Silences</p>
                    <p className="font-semibold text-white">{project.analysis_json.silences.length}</p>
                  </div>
                  <div className="rounded-lg bg-black/30 p-2">
                    <p className="text-zinc-500">Fillers</p>
                    <p className="font-semibold text-white">{project.analysis_json.filler_words.length}</p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 text-[11px] text-zinc-400">
                  <span>Transcript cues: {project.analysis_json.transcript.length}</span>
                  <span>• Key moments: {project.analysis_json.important_moments.length}</span>
                  <span>• Faces tracked: {project.analysis_json.face_tracking.faces_detected_frames}f</span>
                </div>
                {project.analysis_json.transcription_warning && (
                  <p className="rounded-lg border border-amber-500/30 bg-amber-950/25 p-2 text-[11px] text-amber-200">
                    {project.analysis_json.transcription_warning}
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Natural Language Prompt Box */}
          <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                AI Editing Instruction
              </label>
              {presets.length > 0 && (
                <select
                  value={selectedPreset}
                  onChange={(e) => {
                    const id = e.target.value;
                    setSelectedPreset(id);
                    const found = presets.find((p) => p.id === id);
                    if (found) setPrompt(found.prompt_template);
                  }}
                  className="rounded-lg border border-white/10 bg-black/40 px-2 py-1 text-[11px] text-violet-200"
                >
                  <option value="">Custom prompt</option>
                  {presets.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              )}
            </div>
            <textarea
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              className="w-full rounded-xl border border-white/10 bg-black/40 p-3 text-sm text-white focus:border-violet-500 focus:outline-none"
              placeholder="Describe changes..."
            />
            <button
              type="button"
              disabled={busy}
              onClick={handleGeneratePlan}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-violet-500/40 bg-violet-600/15 py-2 text-xs font-semibold text-violet-200 transition hover:bg-violet-600/25"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Re-generate Plan from Prompt</span>
            </button>
          </div>

          {/* Approval & Minute Cost Disclosure */}
          <div className="rounded-2xl border border-violet-500/40 bg-gradient-to-b from-violet-950/35 to-[#11111b] p-5 space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-white">Render Approval & Cost</span>
              <span className="flex items-center gap-1 rounded-full bg-violet-600/30 px-2.5 py-0.5 text-xs font-semibold text-violet-200">
                <Clock className="h-3.5 w-3.5" />
                {estMinutes.toFixed(2)} min
              </span>
            </div>

            <div className="space-y-1.5 text-xs text-zinc-300">
              <p>
                • <strong>Charge calculation:</strong> Based on source video duration (
                {formatSeconds(project.source_duration_seconds)} = <strong>{estMinutes.toFixed(2)} editing min</strong>).
              </p>
              <p>
                • <strong>Safe reservation:</strong> Minutes are reserved when the job starts, deducted only when rendering succeeds, and released automatically if it fails.
              </p>
              <p>
                • <strong>Revisions:</strong> Modifying the plan later and re-rendering counts as a new render and requires another{" "}
                <strong>{estMinutes.toFixed(2)} min</strong> charge.
              </p>
              {subscription?.watermark_enabled && (
                <p className="text-amber-300">
                  • <strong>Free Trial:</strong> Output will include an EditFlow AI preview watermark.
                </p>
              )}
            </div>

            {hasInsufficientMinutes ? (
              <div className="space-y-2 rounded-xl border border-rose-500/40 bg-rose-950/30 p-3 text-xs text-rose-200">
                <p>
                  Insufficient allowance ({remainingMinutes.toFixed(2)}m remaining, {estMinutes.toFixed(2)}m required).
                </p>
                <Link
                  href="/billing"
                  className="inline-block rounded-lg bg-violet-600 px-3 py-1.5 font-semibold text-white hover:bg-violet-500"
                >
                  Upgrade Plan
                </Link>
              </div>
            ) : (
              <div className="flex flex-col gap-2 sm:flex-row">
                <button
                  type="button"
                  disabled={busy || !plan}
                  onClick={handleSavePlan}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-white/15 bg-white/5 py-2.5 text-xs font-semibold text-white hover:bg-white/10 disabled:opacity-50"
                >
                  <Save className="h-4 w-4" />
                  <span>Save Plan</span>
                </button>
                <button
                  type="button"
                  disabled={busy || !plan}
                  onClick={handleApproveAndRender}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-violet-600 py-2.5 text-xs font-semibold text-white shadow-lg shadow-violet-600/30 hover:bg-violet-500 disabled:opacity-50"
                >
                  <Play className="h-4 w-4" />
                  <span>Approve & Render ({estMinutes.toFixed(2)}m)</span>
                </button>
              </div>
            )}
          </div>

          {/* Past Renders */}
          {jobs.length > 0 && (
            <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Render History</h3>
              {jobs.map((j) => (
                <Link
                  key={j.id}
                  href={`/projects/${project.id}/renders/${j.id}`}
                  className="flex items-center justify-between rounded-xl border border-white/10 bg-black/30 px-3 py-2 text-xs hover:border-violet-500/40"
                >
                  <div>
                    <span className="font-medium text-white">Plan v{j.plan_version}</span>
                    <span className="ml-2 capitalize text-violet-300">({j.status})</span>
                  </div>
                  <span className="flex items-center gap-1 text-zinc-400">
                    {Number(j.minutes_charged).toFixed(2)}m <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </Link>
              ))}
            </div>
          )}
        </div>

        {/* Right: Editable Structured Plan */}
        <div className="lg:col-span-7">
          {plan ? (
            <EditPlanEditor
              plan={plan}
              onChange={setPlan}
              hasLogo={project.has_logo}
              hasMusic={project.has_music}
              maxDurationSec={project.source_duration_seconds || 1200}
            />
          ) : (
            <div className="rounded-2xl border border-dashed border-white/15 bg-[#11111b] p-8 text-center text-sm text-zinc-400">
              Enter an editing instruction on the left and click “Re-generate Plan” to inspect the structured timeline.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
