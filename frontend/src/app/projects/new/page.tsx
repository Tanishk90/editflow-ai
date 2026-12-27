"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { UploadCloud, Image as ImageIcon, Music, Sparkles, AlertCircle, Wand2 } from "lucide-react";
import { apiFetch, getToken, uploadWithProgress } from "@/lib/api";
import type { EditingPreset, Project } from "@/lib/types";
import { useAuth } from "@/components/AuthProvider";

const PROMPT_EXAMPLES = [
  "Remove long pauses, add English subtitles, lower background noise, and crop to 9:16.",
  'Trim first 3 seconds, add title "Product Launch", and crop to 1:1 square.',
  "Add Hindi subtitles at the top, normalize loudness, and add background music.",
];

export default function NewProjectPage() {
  const router = useRouter();
  const { user, subscription, loading: authLoading } = useAuth();
  const [presets, setPresets] = useState<EditingPreset[]>([]);
  const [selectedPreset, setSelectedPreset] = useState<string>("reels_viral");
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState(PROMPT_EXAMPLES[0]);
  const [videoFile, setVideoFile] = useState<File | null>(null);
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [musicFile, setMusicFile] = useState<File | null>(null);
  const [uploadPct, setUploadPct] = useState(0);
  const [stage, setStage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!authLoading && !user) {
      router.push("/auth/login");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    apiFetch<{ presets: EditingPreset[] }>("/api/projects/presets")
      .then((res) => setPresets(res.presets))
      .catch(() => {});
  }, []);

  const handleSelectPreset = (preset: EditingPreset) => {
    setSelectedPreset(preset.id);
    setPrompt(preset.prompt_template);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!videoFile) {
      setError("Please select an MP4, MOV, or WebM video file.");
      return;
    }

    setError(null);
    setBusy(true);
    setUploadPct(0);

    try {
      setStage("Initializing private storage upload...");
      const initRes = await apiFetch<{
        project_id: string;
        upload_url: string;
      }>("/api/projects/upload-init", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim() || videoFile.name.replace(/\.[^.]+$/, ""),
          filename: videoFile.name,
          mime_type: videoFile.type || "video/mp4",
          size_bytes: videoFile.size,
          prompt,
          preset_id: selectedPreset || null,
        }),
      });

      setStage("Uploading video to private S3 storage...");
      await uploadWithProgress(
        initRes.upload_url,
        videoFile,
        videoFile.type || "video/mp4",
        setUploadPct
      );

      const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
      const token = getToken();

      if (logoFile) {
        setStage("Uploading logo overlay...");
        const fd = new FormData();
        fd.append("file", logoFile);
        const res = await fetch(`${API_BASE}/api/projects/${initRes.project_id}/assets/logo`, {
          method: "POST",
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          body: fd,
        });
        if (!res.ok) throw new Error("Logo upload failed");
      }

      if (musicFile) {
        setStage("Uploading background music...");
        const fd = new FormData();
        fd.append("file", musicFile);
        const res = await fetch(`${API_BASE}/api/projects/${initRes.project_id}/assets/music`, {
          method: "POST",
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          body: fd,
        });
        if (!res.ok) throw new Error("Music upload failed");
      }

      setStage("Validating duration with FFprobe & generating AI plan...");
      await apiFetch<{ project: Project }>(`/api/projects/${initRes.project_id}/upload-complete`, {
        method: "POST",
      });

      router.push(`/projects/${initRes.project_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
      setBusy(false);
      setStage(null);
    }
  };

  const maxMinutes = subscription ? Math.round(subscription.max_video_seconds / 60) : 20;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">New Video Project</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Upload MP4, MOV, or WebM up to {maxMinutes} minutes (your current plan limit). Describe your edits and inspect the plan before rendering.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/30 p-4 text-sm text-rose-200">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-6 rounded-2xl border border-white/10 bg-[#11111b] p-6">
        <div>
          <label className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Project Title</label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Founder Reel Ep 12"
            className="mt-1.5 w-full rounded-xl border border-white/10 bg-black/40 px-3.5 py-2.5 text-sm text-white focus:border-violet-500 focus:outline-none"
          />
        </div>

        {/* Video File Dropzone */}
        <div>
          <label className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
            Source Video (MP4, MOV, WebM)
          </label>
          <label className="mt-2 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed border-white/15 bg-black/30 p-8 text-center transition hover:border-violet-500/60">
            <UploadCloud className="h-10 w-10 text-violet-400" />
            <span className="mt-2 text-sm font-medium text-white">
              {videoFile ? videoFile.name : "Click to select video file"}
            </span>
            <span className="mt-1 text-xs text-zinc-500">
              {videoFile
                ? `${(videoFile.size / (1024 * 1024)).toFixed(2)} MB`
                : `Validated server-side up to ${maxMinutes} min • Private S3 upload`}
            </span>
            <input
              type="file"
              accept=".mp4,.mov,.webm,video/mp4,video/quicktime,video/webm"
              className="hidden"
              onChange={(e) => setVideoFile(e.target.files?.[0] || null)}
            />
          </label>
        </div>

        {/* Optional Logo & Music */}
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-white/10 bg-black/30 p-3.5 hover:border-violet-500/40">
            <ImageIcon className="h-5 w-5 text-violet-400 shrink-0" />
            <div className="min-w-0">
              <p className="text-xs font-medium text-white truncate">
                {logoFile ? logoFile.name : "Optional: Logo Overlay"}
              </p>
              <p className="text-[11px] text-zinc-500">PNG, JPG, WebP</p>
            </div>
            <input
              type="file"
              accept=".png,.jpg,.jpeg,.webp,image/*"
              className="hidden"
              onChange={(e) => setLogoFile(e.target.files?.[0] || null)}
            />
          </label>

          <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-white/10 bg-black/30 p-3.5 hover:border-violet-500/40">
            <Music className="h-5 w-5 text-violet-400 shrink-0" />
            <div className="min-w-0">
              <p className="text-xs font-medium text-white truncate">
                {musicFile ? musicFile.name : "Optional: Background Music"}
              </p>
              <p className="text-[11px] text-zinc-500">MP3, WAV, AAC, M4A</p>
            </div>
            <input
              type="file"
              accept=".mp3,.wav,.aac,.m4a,.ogg,audio/*"
              className="hidden"
              onChange={(e) => setMusicFile(e.target.files?.[0] || null)}
            />
          </label>
        </div>

        {/* AI Editing Presets */}
        {presets.length > 0 && (
          <div>
            <label className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-400">
              <Wand2 className="h-3.5 w-3.5 text-violet-400" /> AI Editing Preset
            </label>
            <div className="mt-2 grid gap-2.5 sm:grid-cols-2">
              {presets.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => handleSelectPreset(p)}
                  className={`rounded-xl border p-3 text-left transition ${
                    selectedPreset === p.id
                      ? "border-violet-500 bg-violet-600/15"
                      : "border-white/10 bg-black/30 hover:border-white/25"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-semibold text-white">
                    <span>{p.name}</span>
                    <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-violet-300">
                      {p.aspect_ratio}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-zinc-400">{p.description}</p>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Natural Language Prompt */}
        <div>
          <label className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
            Describe Your Edits in Plain English
          </label>
          <textarea
            rows={4}
            required
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            className="mt-1.5 w-full rounded-xl border border-white/10 bg-black/40 p-3.5 text-sm text-white focus:border-violet-500 focus:outline-none"
            placeholder="Remove long pauses, add English subtitles, lower background noise, and crop to 9:16."
          />
          <div className="mt-2 flex flex-wrap gap-2">
            {PROMPT_EXAMPLES.map((ex, i) => (
              <button
                key={i}
                type="button"
                onClick={() => setPrompt(ex)}
                className="rounded-lg border border-white/10 bg-white/5 px-2.5 py-1 text-[11px] text-zinc-300 hover:border-violet-500/40 hover:text-white"
              >
                Preset {i + 1}
              </button>
            ))}
          </div>
        </div>

        {busy && (
          <div className="space-y-2 rounded-xl border border-violet-500/30 bg-violet-950/20 p-4">
            <div className="flex justify-between text-xs text-violet-200">
              <span>{stage}</span>
              <span>{uploadPct}%</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-black/50">
              <div
                className="h-full bg-gradient-to-r from-violet-600 to-fuchsia-500 transition-all"
                style={{ width: `${uploadPct}%` }}
              />
            </div>
          </div>
        )}

        <button
          type="submit"
          disabled={busy}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-violet-600 py-3 text-sm font-semibold text-white shadow-lg shadow-violet-600/25 transition hover:bg-violet-500 disabled:opacity-60"
        >
          <Sparkles className="h-4 w-4" />
          <span>{busy ? "Processing Upload..." : "Upload & Generate Editing Plan"}</span>
        </button>
      </form>
    </div>
  );
}
