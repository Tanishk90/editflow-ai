"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  Brush,
  CheckCircle2,
  Circle,
  Crop,
  Film,
  Image as ImageIcon,
  Lock,
  MousePointer2,
  Music,
  Pause,
  PenTool,
  Play,
  Scissors,
  Sparkles,
  Square,
  Subtitles,
  Upload,
  Volume2,
  Wand2,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { SubscriptionPlan } from "@/lib/types";

const DEMO_PRESETS = [
  {
    label: "Reels / Shorts Cleanup",
    prompt: "Remove long pauses, add English subtitles, lower background noise, and crop to 9:16.",
    actions: [
      { tag: "remove_pauses", detail: "Silence > 0.8s removed automatically" },
      { tag: "subtitles", detail: "English timed captions (bottom, 28px)" },
      { tag: "audio_cleanup", detail: "FFT denoise + high-pass 80Hz" },
      { tag: "crop", detail: "Reframed to 9:16 vertical (720x1280)" },
    ],
    sourceMins: "1.50 min",
    charge: "1.50 min deducted on completion",
  },
  {
    label: "Podcast Highlight Cut",
    prompt: 'Trim first 5 seconds, cut 0:12 to 0:18, add crossfade transitions, and add title "Founder Insights".',
    actions: [
      { tag: "trim", detail: "Start at 5.0s, cut 12.0s–18.0s" },
      { tag: "transitions", detail: "0.4s crossfade between cuts" },
      { tag: "text_overlay", detail: 'Title "Founder Insights" (0s–4s)' },
    ],
    sourceMins: "4.20 min",
    charge: "4.20 min deducted on completion",
  },
  {
    label: "Unsupported Request Guard",
    prompt: "Crop to 1:1 square, normalize loudness, and replace the background with a 3D dragon.",
    actions: [
      { tag: "crop", detail: "Reframed to 1:1 square (1080x1080)" },
      { tag: "audio_cleanup", detail: "EBU R128 loudness normalization" },
      {
        tag: "unsupported",
        detail: "Blocked: 3D CGI & background replacement not supported — suggested title/logo overlays instead.",
      },
    ],
    sourceMins: "2.00 min",
    charge: "Review warnings before approval",
  },
];

const STUDIO_ASSETS = [
  { name: "Neon_Reel_01", tag: "9:16", gradient: "from-rose-600/70 via-fuchsia-700/60 to-indigo-900" },
  { name: "Podcast_Cam", tag: "16:9", gradient: "from-sky-500/70 via-indigo-700/60 to-slate-900" },
  { name: "Founder_Hook", tag: "1:1", gradient: "from-amber-500/60 via-rose-700/60 to-zinc-900" },
  { name: "Studio_Intro", tag: "4K", gradient: "from-violet-600/70 via-purple-700/60 to-slate-950" },
];

const WAVEFORM_HEIGHTS = [
  28, 52, 74, 42, 88, 65, 34, 92, 78, 48, 84, 60, 38, 70, 95, 55, 40, 82, 68, 44, 76, 58, 32, 86,
  64, 46, 72, 50, 36, 80, 62, 42,
];

export default function LandingPage() {
  const [plans, setPlans] = useState<SubscriptionPlan[]>([]);
  const [activeDemo, setActiveDemo] = useState(0);
  const [canvasAspect, setCanvasAspect] = useState<"1:1" | "16:9" | "9:16">("16:9");
  const [studioPrompt, setStudioPrompt] = useState("Remove pauses, add subtitles & crop...");
  const [activeDock, setActiveDock] = useState<"magic" | "subtitles" | "audio" | "crop">("magic");
  const [isPlayingPreview, setIsPlayingPreview] = useState(false);

  useEffect(() => {
    apiFetch<{ plans: SubscriptionPlan[] }>("/api/billing/plans")
      .then((res) => setPlans(res.plans))
      .catch(() => {});
  }, []);

  const demo = DEMO_PRESETS[activeDemo];

  return (
    <div className="relative -mx-4 -mt-8 overflow-hidden bg-[#08070e] px-4 pt-12 pb-20 sm:-mx-6 sm:px-6">
      {/* Subtle studio grid + ambient neon glows */}
      <div className="bg-studio-grid pointer-events-none absolute inset-0 opacity-75" />
      <div className="pointer-events-none absolute -top-24 left-1/4 h-96 w-96 rounded-full bg-violet-700/20 blur-[120px]" />
      <div className="pointer-events-none absolute top-40 right-1/4 h-80 w-80 rounded-full bg-fuchsia-600/15 blur-[120px]" />
      <div className="pointer-events-none absolute top-[540px] left-1/2 h-96 w-[600px] -translate-x-1/2 rounded-full bg-sky-500/10 blur-[140px]" />

      {/* Decorative subtle stars */}
      <Sparkles className="pointer-events-none absolute top-24 left-[16%] h-3.5 w-3.5 text-rose-400/60" />
      <Sparkles className="pointer-events-none absolute top-32 right-[18%] h-3 w-3 text-sky-400/60" />
      <Sparkles className="pointer-events-none absolute top-72 left-[22%] h-4 w-4 text-violet-400/60" />
      <Sparkles className="pointer-events-none absolute top-64 right-[28%] h-4 w-4 text-sky-300/50" />

      <div className="relative mx-auto max-w-6xl space-y-24">
        {/* HERO SECTION */}
        <section className="text-center">
          <h1 className="mx-auto max-w-4xl text-4xl font-bold tracking-tight text-white sm:text-6xl sm:leading-[1.1]">
            Redefining Video Editing
            <br />
            with{" "}
            <span className="bg-gradient-to-r from-rose-400 via-fuchsia-400 to-sky-400 bg-clip-text text-transparent">
              Intelligent Automation
            </span>
          </h1>
          <p className="mx-auto mt-5 max-w-xl text-sm leading-relaxed text-zinc-400 sm:text-base">
            Our advanced AI technology intuitively aligns with your creative vision, simplifying complex
            edits and enhancing every aspect of your videos up to 20 minutes.
          </p>

          <div className="mt-8 flex flex-col items-center gap-2.5">
            <Link
              href="/auth/signup"
              className="rounded-full bg-white px-8 py-3 text-xs font-bold tracking-[0.14em] text-zinc-950 uppercase shadow-xl shadow-white/10 transition hover:scale-[1.02] hover:bg-zinc-100"
            >
              Try For Free
            </Link>
            <span className="text-[10px] font-medium tracking-[0.2em] text-zinc-500 uppercase">
              No Credit Card Required
            </span>
          </div>

          {/* CENTERPIECE STUDIO EDITOR MOCKUP */}
          <div className="relative mx-auto mt-12 max-w-5xl text-left">
            {/* Floating Left Tool Dock */}
            <div className="hidden lg:flex absolute -left-5 top-40 z-20 w-11 flex-col items-center gap-1.5 rounded-2xl border border-white/10 bg-[#141320]/95 py-2 shadow-2xl backdrop-blur-md">
              {[
                { id: "magic" as const, icon: Wand2, label: "Magic effects" },
                { id: "crop" as const, icon: ImageIcon, label: "Smart reframe" },
                { id: "subtitles" as const, icon: Subtitles, label: "Auto captions" },
                { id: "audio" as const, icon: Music, label: "Audio cleanup" },
              ].map((tool) => {
                const active = activeDock === tool.id;
                return (
                  <button
                    key={tool.id}
                    type="button"
                    onClick={() => setActiveDock(tool.id)}
                    title={tool.label}
                    className={`relative flex h-8 w-8 items-center justify-center rounded-xl transition ${
                      active
                        ? "bg-violet-600/30 text-violet-300 ring-1 ring-violet-400/50"
                        : "text-zinc-400 hover:bg-white/5 hover:text-white"
                    }`}
                  >
                    <tool.icon className="h-4 w-4" />
                  </button>
                );
              })}

              {/* Floating Magic Effects pill + pointer badge protruding to the right */}
              <div className="relative mt-0.5 flex items-center">
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-violet-600 to-fuchsia-600 text-white shadow-lg shadow-violet-600/40">
                  <Sparkles className="h-4 w-4" />
                </div>
                <div className="pointer-events-none absolute left-10 flex items-center gap-1 whitespace-nowrap rounded-lg bg-gradient-to-r from-violet-500 to-indigo-500 px-2.5 py-1 text-[11px] font-semibold text-white shadow-lg">
                  <MousePointer2 className="h-3 w-3 -ml-1 fill-white text-white" />
                  <span>
                    {activeDock === "magic"
                      ? "Magic effects"
                      : activeDock === "subtitles"
                      ? "Auto captions"
                      : activeDock === "audio"
                      ? "Audio cleanup"
                      : "Smart reframe"}
                  </span>
                </div>
              </div>
            </div>

            {/* Floating Right "Add elements" Bar */}
            <div className="hidden lg:block absolute -right-6 top-20 z-20 rounded-2xl border border-white/10 bg-[#141320]/95 px-4 py-3 shadow-2xl backdrop-blur-md">
              <p className="text-[10px] font-medium text-zinc-400">Add elements</p>
              <div className="mt-2 flex items-center gap-3 text-zinc-300">
                <PenTool className="h-3.5 w-3.5 hover:text-white cursor-pointer" />
                <Square className="h-3.5 w-3.5 hover:text-white cursor-pointer" />
                <Circle className="h-3.5 w-3.5 hover:text-white cursor-pointer" />
                <Brush className="h-3.5 w-3.5 hover:text-white cursor-pointer" />
              </div>
            </div>

            {/* Glowing Gradient Frame */}
            <div className="rounded-2xl bg-gradient-to-r from-rose-500/80 via-violet-500/90 to-sky-400/80 p-[1.5px] shadow-[0_25px_90px_-20px_rgba(124,58,237,0.45)]">
              <div className="overflow-hidden rounded-[15px] bg-[#0e0d16]">
                {/* Top 3-Column Studio Workspace */}
                <div className="grid border-b border-white/10 lg:grid-cols-12">
                  {/* Left Assets Panel */}
                  <div className="border-b border-white/10 p-3.5 lg:col-span-3 lg:border-r lg:border-b-0">
                    <div className="flex items-center justify-between text-[11px] font-semibold text-zinc-300">
                      <span>Assets</span>
                      <span className="text-[10px] text-zinc-500">MP4 / MOV / WebM</span>
                    </div>
                    <div className="mt-2 rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-[10px] text-zinc-500">
                      Prompt or preset URL
                    </div>

                    <div className="mt-3 grid grid-cols-2 gap-2">
                      {STUDIO_ASSETS.map((asset) => (
                        <button
                          key={asset.name}
                          type="button"
                          onClick={() => {
                            if (asset.tag === "9:16" || asset.tag === "16:9" || asset.tag === "1:1") {
                              setCanvasAspect(asset.tag);
                            }
                          }}
                          className="group overflow-hidden rounded-lg border border-white/10 bg-black/50 text-left transition hover:border-violet-400/60"
                        >
                          <div
                            className={`relative h-14 w-full bg-gradient-to-br ${asset.gradient} flex items-end justify-between p-1.5`}
                          >
                            <span className="rounded bg-black/55 px-1 py-0.5 text-[9px] font-semibold text-white">
                              {asset.tag}
                            </span>
                          </div>
                          <p className="truncate px-1.5 py-1 text-[9px] text-zinc-400 group-hover:text-zinc-200">
                            {asset.name}
                          </p>
                        </button>
                      ))}
                    </div>

                    <div className="mt-3 space-y-1.5">
                      <Link
                        href="/projects/new"
                        className="flex w-full items-center justify-center gap-1.5 rounded-full bg-gradient-to-r from-violet-600 to-indigo-500 py-1.5 text-[10px] font-semibold text-white transition hover:brightness-110"
                      >
                        <Upload className="h-3 w-3" />
                        <span>Upload file</span>
                      </Link>
                      <Link
                        href="/auth/signup"
                        className="flex w-full items-center justify-center rounded-full border border-white/15 bg-white/[0.03] py-1.5 text-[10px] font-medium text-zinc-300 transition hover:bg-white/10"
                      >
                        Download
                      </Link>
                    </div>
                  </div>

                  {/* Center Video Preview Canvas */}
                  <div className="relative flex flex-col justify-between bg-[#08070d] p-3 lg:col-span-6">
                    <div className="relative flex h-64 sm:h-72 items-center justify-center overflow-hidden rounded-xl bg-black">
                      <div
                        className={`relative h-full overflow-hidden transition-all duration-300 ${
                          canvasAspect === "9:16"
                            ? "w-44 rounded-lg ring-1 ring-violet-400/50"
                            : canvasAspect === "1:1"
                            ? "w-64 rounded-lg ring-1 ring-violet-400/50"
                            : "w-full"
                        }`}
                      >
                        <img
                          src="/hero-frame.png"
                          alt="EditFlow AI Video Editor Preview"
                          className="h-full w-full object-cover object-center"
                        />
                        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/75 via-transparent to-black/20" />

                        {/* Live Caption Preview Overlay */}
                        {activeDock === "subtitles" && (
                          <div className="absolute bottom-14 left-1/2 -translate-x-1/2 rounded-md bg-black/75 px-3 py-1 text-center text-xs font-semibold text-white shadow">
                            “Redefining creator workflows with AI.”
                          </div>
                        )}
                      </div>

                      {/* Floating "Ask AI to create..." Pill */}
                      <div className="absolute bottom-3 left-1/2 flex w-[88%] max-w-sm -translate-x-1/2 items-center gap-2 rounded-full border border-violet-400/35 bg-[#12101e]/85 px-3.5 py-2 shadow-xl backdrop-blur-md">
                        <div className="h-4 w-4 shrink-0 rounded-full border-2 border-violet-400 border-t-transparent" />
                        <input
                          type="text"
                          value={studioPrompt}
                          onChange={(e) => setStudioPrompt(e.target.value)}
                          aria-label="Ask AI to edit"
                          className="w-full bg-transparent text-xs text-zinc-100 placeholder-zinc-400 focus:outline-none"
                        />
                        <Link
                          href="/projects/new"
                          className="shrink-0 rounded-full bg-violet-600 px-2.5 py-0.5 text-[10px] font-semibold text-white hover:bg-violet-500"
                        >
                          Run
                        </Link>
                      </div>
                    </div>

                    {/* Transport & Scrubber Bar */}
                    <div className="mt-2.5 flex items-center gap-3 px-1 text-[10px] text-zinc-400">
                      <button
                        type="button"
                        onClick={() => setIsPlayingPreview((v) => !v)}
                        aria-label="Toggle preview playback"
                        className="flex h-6 w-6 items-center justify-center rounded-full bg-white/10 text-white hover:bg-violet-600"
                      >
                        {isPlayingPreview ? <Pause className="h-3 w-3" /> : <Play className="ml-0.5 h-3 w-3" />}
                      </button>
                      <span className="font-mono text-zinc-300">04:22 / 10:25</span>
                      <Volume2 className="h-3.5 w-3.5 text-zinc-400" />
                      <div className="relative h-1 flex-1 rounded-full bg-white/10">
                        <div className="h-full w-[42%] rounded-full bg-gradient-to-r from-violet-500 to-sky-400" />
                        <div className="absolute top-1/2 left-[42%] h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white shadow ring-2 ring-violet-500" />
                      </div>
                      <Scissors className="h-3.5 w-3.5 text-zinc-500" />
                      <Crop className="h-3.5 w-3.5 text-zinc-500" />
                    </div>
                  </div>

                  {/* Right Tools / Exports Inspector */}
                  <div className="flex flex-col justify-between border-t border-white/10 p-3.5 lg:col-span-3 lg:border-t-0 lg:border-l">
                    <div className="space-y-3">
                      <div className="flex items-center gap-4 border-b border-white/10 pb-2 text-[10px] font-semibold tracking-wider uppercase">
                        <span className="text-white">Tools</span>
                        <span className="text-zinc-500">Exports</span>
                      </div>

                      <div className="pt-8 lg:pt-12 space-y-2.5 text-[10px]">
                        <div>
                          <span className="text-zinc-400">Canvas Background</span>
                          <div className="mt-1 flex items-center justify-between rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-zinc-300">
                            <span className="flex items-center gap-1.5">
                              <span className="h-2.5 w-2.5 rounded-sm bg-[#08070e] ring-1 ring-white/30" />
                              08070E
                            </span>
                            <span className="text-zinc-500">100%</span>
                          </div>
                        </div>

                        <div>
                          <span className="text-zinc-400">Audio Cleanup</span>
                          <div className="mt-1 flex items-center justify-between rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-zinc-300">
                            <span>FFT Denoise + Loudnorm</span>
                            <span className="text-violet-400">ON</span>
                          </div>
                        </div>

                        <div>
                          <span className="text-zinc-400">Canvas Aspect</span>
                          <div className="mt-1 grid grid-cols-3 gap-1.5">
                            {(["1:1", "16:9", "9:16"] as const).map((ratio) => (
                              <button
                                key={ratio}
                                type="button"
                                onClick={() => setCanvasAspect(ratio)}
                                className={`rounded-md border py-1 font-semibold transition ${
                                  canvasAspect === ratio
                                    ? "border-violet-400 bg-violet-600/25 text-white"
                                    : "border-white/10 bg-black/30 text-zinc-400 hover:text-white"
                                }`}
                              >
                                {ratio}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>
                    </div>

                    <Link
                      href="/projects/new"
                      className="mt-4 block w-full rounded-full bg-white py-1.5 text-center text-[10px] font-bold text-zinc-950 transition hover:bg-zinc-200"
                    >
                      Export Now
                    </Link>
                  </div>
                </div>

                {/* Bottom Multi-Track Timeline */}
                <div className="relative space-y-1.5 bg-[#0a0910] px-3.5 py-3">
                  {/* Playhead line across timeline */}
                  <div className="pointer-events-none absolute top-0 bottom-0 left-[38%] z-10 w-[1.5px] bg-violet-400 shadow-[0_0_8px_rgba(167,139,250,0.9)]">
                    <div className="-ml-1 h-2 w-2.5 rounded-b-sm bg-violet-400" />
                  </div>

                  {/* Subtitle Track */}
                  <div className="flex h-5 items-center rounded-md bg-white/[0.03] px-2">
                    <div className="w-[46%] truncate rounded bg-rose-500/75 px-2 py-0.5 text-[9px] font-medium text-white">
                      T Redefining creator workflows with instant AI captions and smart cuts...
                    </div>
                  </div>

                  {/* Audio Waveform Track */}
                  <div className="flex h-6 items-center gap-0.5 rounded-md bg-white/[0.03] px-2">
                    <div className="ml-[28%] flex h-4 items-center gap-0.5 rounded bg-fuchsia-600/35 px-2">
                      {WAVEFORM_HEIGHTS.map((h, i) => (
                        <span
                          key={i}
                          className="w-0.5 rounded-full bg-fuchsia-400"
                          style={{ height: `${Math.max(20, h)}%` }}
                        />
                      ))}
                    </div>
                  </div>

                  {/* AI Highlight / Silence Cut Track */}
                  <div className="flex h-5 items-center rounded-md bg-white/[0.03] px-2">
                    <div className="ml-[52%] w-[36%] truncate rounded bg-sky-500/75 px-2 py-0.5 text-[9px] font-semibold text-white">
                      Smart Cut • Silences & Fillers Removed
                    </div>
                  </div>

                  {/* Filmstrip Thumbnail Track */}
                  <div className="flex h-7 items-center gap-1 overflow-hidden rounded-md border border-white/10 bg-black/50 px-1.5">
                    {Array.from({ length: 12 }).map((_, i) => (
                      <div
                        key={i}
                        className="h-5 flex-1 rounded-sm bg-gradient-to-r from-violet-900/60 via-fuchsia-800/40 to-sky-900/60"
                      />
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* INTERACTIVE WORKFLOW DEMO */}
        <section id="demo" className="space-y-6">
          <div id="use-cases" className="text-center">
            <h2 className="text-2xl font-bold text-white sm:text-3xl">How EditFlow AI Works</h2>
            <p className="mt-2 text-sm text-zinc-400">
              Review the exact validated JSON editing plan and minute charge before rendering a single frame.
            </p>
          </div>

          <div className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-5">
              {DEMO_PRESETS.map((item, idx) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => setActiveDemo(idx)}
                  className={`w-full rounded-2xl border p-4 text-left transition ${
                    activeDemo === idx
                      ? "border-violet-500 bg-violet-600/15"
                      : "border-white/10 bg-[#100f1a] hover:border-white/20"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-white">{item.label}</span>
                    <span className="text-xs text-violet-300">{item.sourceMins}</span>
                  </div>
                  <p className="mt-1.5 text-xs text-zinc-400">“{item.prompt}”</p>
                </button>
              ))}
            </div>

            <div className="rounded-2xl border border-white/10 bg-[#100f1a] p-6 lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-4">
                <div>
                  <span className="text-xs font-semibold uppercase tracking-wider text-violet-400">
                    Validated Edit Plan Preview
                  </span>
                  <h3 className="mt-1 text-lg font-semibold text-white">{demo.label}</h3>
                </div>
                <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
                  {demo.charge}
                </span>
              </div>

              <div className="mt-4 space-y-3">
                {demo.actions.map((act, i) => (
                  <div
                    key={i}
                    className={`flex items-start justify-between gap-3 rounded-xl border p-3 text-sm ${
                      act.tag === "unsupported"
                        ? "border-amber-500/30 bg-amber-950/25 text-amber-200"
                        : "border-white/10 bg-black/30 text-zinc-200"
                    }`}
                  >
                    <div>
                      <span className="rounded bg-white/10 px-2 py-0.5 font-mono text-xs text-violet-300">
                        {act.tag}
                      </span>
                      <p className="mt-1.5 text-xs sm:text-sm">{act.detail}</p>
                    </div>
                    <CheckCircle2
                      className={`h-4 w-4 shrink-0 ${
                        act.tag === "unsupported" ? "text-amber-400" : "text-violet-400"
                      }`}
                    />
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* SUPPORTED TOOLS */}
        <section id="tools" className="space-y-6">
          <div className="text-center">
            <h2 className="text-2xl font-bold text-white sm:text-3xl">Deterministic FFmpeg & AI Intelligence</h2>
            <p className="mt-2 text-sm text-zinc-400">
              PySceneDetect, Whisper transcription, OpenCV face reframing, and safe parameterized FFmpeg rendering.
            </p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { icon: Scissors, title: "Trim & Silence Cut", desc: "Trim start/end, remove filler words, and strip dead-air pauses automatically." },
              { icon: Subtitles, title: "Timed Subtitles", desc: "Whisper speech-to-text captions with editable cues, font size, and position." },
              { icon: Crop, title: "Smart Face Reframe", desc: "Face-tracked reframing to 9:16 Reels/Shorts, 16:9 YouTube, or 1:1 Square." },
              { icon: Volume2, title: "Audio & Music Mix", desc: "FFT noise reduction, loudness normalization, background music, and transitions." },
            ].map((f) => (
              <div key={f.title} className="rounded-2xl border border-white/10 bg-[#100f1a] p-5">
                <f.icon className="h-6 w-6 text-violet-400" />
                <h3 className="mt-3 font-semibold text-white">{f.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">{f.desc}</p>
              </div>
            ))}
          </div>
        </section>

        {/* PRICING */}
        <section id="pricing" className="space-y-6">
          <div className="text-center">
            <h2 className="text-2xl font-bold text-white sm:text-3xl">Monthly Plans in INR</h2>
            <p className="mt-2 text-sm text-zinc-400">
              Minutes are counted by source video duration per approved render. Failed jobs release reserved minutes automatically.
            </p>
          </div>

          <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">
            {(plans.length > 0
              ? plans
              : [
                  { id: "1", code: "free_trial", name: "Free Trial", description: "One watermarked preview, up to 2 minutes", price_inr: 0, monthly_minutes: 2, max_video_seconds: 120, max_renders_per_period: 1, watermark_enabled: true, is_active: true },
                  { id: "2", code: "starter", name: "Starter", description: "60 editing minutes / month, videos up to 20 min", price_inr: 499, monthly_minutes: 60, max_video_seconds: 1200, max_renders_per_period: null, watermark_enabled: false, is_active: true },
                  { id: "3", code: "creator", name: "Creator", description: "150 editing minutes / month, videos up to 20 min", price_inr: 999, monthly_minutes: 150, max_video_seconds: 1200, max_renders_per_period: null, watermark_enabled: false, is_active: true },
                  { id: "4", code: "pro", name: "Pro", description: "400 editing minutes / month, videos up to 20 min", price_inr: 1999, monthly_minutes: 400, max_video_seconds: 1200, max_renders_per_period: null, watermark_enabled: false, is_active: true },
                ]
            ).map((plan) => (
              <div
                key={plan.code}
                className={`flex flex-col justify-between rounded-2xl border p-6 ${
                  plan.code === "creator"
                    ? "border-violet-500 bg-gradient-to-b from-violet-950/40 to-[#100f1a]"
                    : "border-white/10 bg-[#100f1a]"
                }`}
              >
                <div>
                  <div className="flex items-center justify-between">
                    <h3 className="text-lg font-bold text-white">{plan.name}</h3>
                    {plan.code === "creator" && (
                      <span className="rounded-full bg-violet-600 px-2.5 py-0.5 text-[11px] font-semibold text-white">
                        Popular
                      </span>
                    )}
                  </div>
                  <p className="mt-3 text-3xl font-extrabold text-white">
                    ₹{plan.price_inr.toLocaleString("en-IN")}
                    <span className="text-sm font-normal text-zinc-400"> / mo</span>
                  </p>
                  <p className="mt-2 text-xs text-zinc-400">{plan.description}</p>
                  <ul className="mt-4 space-y-2 text-xs text-zinc-300">
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="h-4 w-4 text-violet-400" />
                      <span>
                        {plan.code === "free_trial"
                          ? "1 watermarked preview (up to 2 min)"
                          : `${Number(plan.monthly_minutes)} editing minutes / month`}
                      </span>
                    </li>
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="h-4 w-4 text-violet-400" />
                      <span>Max video length: {Math.round(plan.max_video_seconds / 60)} minutes</span>
                    </li>
                    <li className="flex items-center gap-2">
                      <Lock className="h-4 w-4 text-violet-400" />
                      <span>Private storage & zero model training</span>
                    </li>
                  </ul>
                </div>
                <Link
                  href={plan.code === "free_trial" ? "/auth/signup" : "/billing"}
                  className={`mt-6 flex items-center justify-center gap-1.5 rounded-full py-2.5 text-xs font-semibold transition ${
                    plan.code === "creator"
                      ? "bg-white text-zinc-950 hover:bg-zinc-200"
                      : "border border-white/15 bg-white/5 text-white hover:bg-white/10"
                  }`}
                >
                  <span>{plan.code === "free_trial" ? "Try For Free" : `Choose ${plan.name}`}</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            ))}
          </div>
        </section>

        {/* PRIVACY FOOTER */}
        <footer className="rounded-2xl border border-white/10 bg-[#0d0c15] p-6 text-center text-xs text-zinc-400">
          <div className="flex items-center justify-center gap-2 font-medium text-zinc-200">
            <Film className="h-4 w-4 text-violet-400" />
            <span>EditFlow AI Privacy Promise</span>
          </div>
          <p className="mt-2">
            All uploaded videos and rendered exports live in private S3-compatible storage accessed exclusively via time-limited signed URLs.
            Customer videos are never used to train AI models and can be deleted anytime or auto-purged on your configured retention schedule.
          </p>
        </footer>
      </div>
    </div>
  );
}
