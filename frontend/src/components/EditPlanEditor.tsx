"use client";

import React from "react";
import { AlertTriangle, Plus, Trash2, Scissors, Subtitles, Crop, Volume2, Music, Sparkles, Image as ImageIcon, Type } from "lucide-react";
import type { EditPlan } from "@/lib/types";

interface Props {
  plan: EditPlan;
  onChange: (next: EditPlan) => void;
  hasLogo: boolean;
  hasMusic: boolean;
  maxDurationSec: number;
}

export function EditPlanEditor({ plan, onChange, hasLogo, hasMusic, maxDurationSec }: Props) {
  const update = (patch: Partial<EditPlan>) => onChange({ ...plan, ...patch });

  return (
    <div className="space-y-5">
      {/* Unsupported Requests Warning */}
      {plan.unsupported_requests.length > 0 && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-950/25 p-4">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
            <div className="space-y-2 text-sm">
              <p className="font-semibold text-amber-200">
                Some requested edits cannot be performed automatically
              </p>
              {plan.unsupported_requests.map((item, idx) => (
                <div key={idx} className="rounded-xl border border-amber-500/20 bg-black/30 p-3">
                  <p className="font-medium text-amber-100">Request: “{item.request}”</p>
                  <p className="mt-1 text-zinc-300">Why: {item.reason}</p>
                  <p className="mt-1 text-violet-300">Suggested alternative: {item.suggested_alternative}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Summary, Style & Recommended Duration */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Plan Summary & Style</label>
          <div className="flex items-center gap-2 text-xs">
            {plan.recommended_duration_sec && (
              <span className="rounded-full bg-violet-600/20 px-2.5 py-0.5 text-violet-300">
                Recommended output: ~{plan.recommended_duration_sec.toFixed(1)}s
              </span>
            )}
            <select
              value={plan.editing_style || "talking_head"}
              onChange={(e) =>
                update({ editing_style: e.target.value as EditPlan["editing_style"] })
              }
              className="rounded-lg border border-white/10 bg-black/40 px-2.5 py-1 text-white"
            >
              <option value="talking_head">Talking Head</option>
              <option value="fast_paced">Fast-Paced Reels</option>
              <option value="highlight_reel">Highlight Reel</option>
              <option value="cinematic">Cinematic</option>
              <option value="minimal">Minimal</option>
            </select>
          </div>
        </div>
        <input
          type="text"
          value={plan.summary}
          onChange={(e) => update({ summary: e.target.value })}
          className="w-full rounded-xl border border-white/10 bg-black/40 px-3 py-2 text-sm text-white focus:border-violet-500 focus:outline-none"
        />
      </div>

      {/* AI Video Intelligence Cuts & Emphasis */}
      {((plan.removed_sections && plan.removed_sections.length > 0) ||
        (plan.emphasis_moments && plan.emphasis_moments.length > 0) ||
        (plan.retained_clips && plan.retained_clips.length > 0)) && (
        <div className="rounded-2xl border border-violet-500/30 bg-[#11111b] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-white">AI Intelligence Decisions</span>
            <span className="text-[11px] text-violet-300">Editable before render</span>
          </div>

          {plan.removed_sections && plan.removed_sections.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-xs font-medium text-zinc-400">
                Auto-Removed Silences & Filler Words ({plan.removed_sections.length})
              </p>
              <div className="max-h-36 space-y-1 overflow-y-auto">
                {plan.removed_sections.map((rem, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between rounded-lg border border-white/5 bg-black/30 px-2.5 py-1.5 text-xs"
                  >
                    <span className="text-zinc-300">
                      {rem.start_sec.toFixed(2)}s – {rem.end_sec.toFixed(2)}s •{" "}
                      <span className="text-amber-300">{rem.reason}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        update({
                          removed_sections: plan.removed_sections?.filter((_, i) => i !== idx),
                        })
                      }
                      className="text-zinc-500 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {plan.emphasis_moments && plan.emphasis_moments.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-xs font-medium text-zinc-400">
                Emphasis Moments ({plan.emphasis_moments.length})
              </p>
              <div className="space-y-1">
                {plan.emphasis_moments.map((emp, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between rounded-lg border border-white/5 bg-black/30 px-2.5 py-1.5 text-xs"
                  >
                    <span className="text-zinc-300">
                      {emp.start_sec.toFixed(1)}s – {emp.end_sec.toFixed(1)}s •{" "}
                      <strong className="text-violet-300">{emp.label}</strong> ({emp.effect})
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        update({
                          emphasis_moments: plan.emphasis_moments?.filter((_, i) => i !== idx),
                        })
                      }
                      className="text-zinc-500 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 1. Trim & Cut Segments */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-white">
            <Scissors className="h-4 w-4 text-violet-400" />
            <span>Trim & Cut Sections</span>
          </div>
          <label className="flex items-center gap-2 text-sm text-zinc-300">
            <input
              type="checkbox"
              checked={plan.trim.enabled}
              onChange={(e) => update({ trim: { ...plan.trim, enabled: e.target.checked } })}
              className="accent-violet-600"
            />
            Enabled
          </label>
        </div>

        {plan.trim.enabled && (
          <div className="space-y-3 pt-1">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-zinc-400">Start Timestamp (sec)</label>
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  max={maxDurationSec}
                  value={plan.trim.start_sec}
                  onChange={(e) =>
                    update({ trim: { ...plan.trim, start_sec: Math.max(0, Number(e.target.value)) } })
                  }
                  className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-3 py-1.5 text-sm text-white"
                />
              </div>
              <div>
                <label className="text-xs text-zinc-400">End Timestamp (sec, empty = end)</label>
                <input
                  type="number"
                  step="0.5"
                  min={0.5}
                  max={maxDurationSec}
                  value={plan.trim.end_sec ?? ""}
                  placeholder={String(maxDurationSec)}
                  onChange={(e) =>
                    update({
                      trim: {
                        ...plan.trim,
                        end_sec: e.target.value ? Number(e.target.value) : null,
                      },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-3 py-1.5 text-sm text-white"
                />
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs text-zinc-400">Remove middle sections</span>
                <button
                  type="button"
                  onClick={() =>
                    update({
                      trim: {
                        ...plan.trim,
                        cut_segments: [
                          ...plan.trim.cut_segments,
                          { start_sec: 2, end_sec: Math.min(4, maxDurationSec) },
                        ],
                      },
                    })
                  }
                  className="flex items-center gap-1 rounded-lg bg-white/5 px-2.5 py-1 text-xs text-violet-300 hover:bg-white/10"
                >
                  <Plus className="h-3.5 w-3.5" /> Add Cut
                </button>
              </div>
              {plan.trim.cut_segments.map((seg, i) => (
                <div key={i} className="flex items-center gap-2">
                  <input
                    type="number"
                    step="0.5"
                    min={0}
                    value={seg.start_sec}
                    onChange={(e) => {
                      const next = [...plan.trim.cut_segments];
                      next[i] = { ...seg, start_sec: Number(e.target.value) };
                      update({ trim: { ...plan.trim, cut_segments: next } });
                    }}
                    className="w-24 rounded-lg border border-white/10 bg-black/40 px-2.5 py-1 text-sm text-white"
                  />
                  <span className="text-xs text-zinc-500">to</span>
                  <input
                    type="number"
                    step="0.5"
                    min={0.5}
                    value={seg.end_sec}
                    onChange={(e) => {
                      const next = [...plan.trim.cut_segments];
                      next[i] = { ...seg, end_sec: Number(e.target.value) };
                      update({ trim: { ...plan.trim, cut_segments: next } });
                    }}
                    className="w-24 rounded-lg border border-white/10 bg-black/40 px-2.5 py-1 text-sm text-white"
                  />
                  <span className="text-xs text-zinc-500">sec</span>
                  <button
                    type="button"
                    onClick={() => {
                      const next = plan.trim.cut_segments.filter((_, idx) => idx !== i);
                      update({ trim: { ...plan.trim, cut_segments: next } });
                    }}
                    className="ml-auto text-zinc-500 hover:text-rose-400"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* 2. Remove Long Pauses & Transitions */}
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-white text-sm">Remove Long Pauses</span>
            <input
              type="checkbox"
              checked={plan.remove_pauses.enabled}
              onChange={(e) =>
                update({ remove_pauses: { ...plan.remove_pauses, enabled: e.target.checked } })
              }
              className="accent-violet-600"
            />
          </div>
          {plan.remove_pauses.enabled && (
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <label className="text-zinc-400">Min silence (s)</label>
                <input
                  type="number"
                  step="0.1"
                  min={0.3}
                  max={5}
                  value={plan.remove_pauses.min_silence_sec}
                  onChange={(e) =>
                    update({
                      remove_pauses: {
                        ...plan.remove_pauses,
                        min_silence_sec: Number(e.target.value),
                      },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
                />
              </div>
              <div>
                <label className="text-zinc-400">Threshold (dB)</label>
                <input
                  type="number"
                  min={-60}
                  max={-15}
                  value={plan.remove_pauses.silence_threshold_db}
                  onChange={(e) =>
                    update({
                      remove_pauses: {
                        ...plan.remove_pauses,
                        silence_threshold_db: Number(e.target.value),
                      },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
                />
              </div>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-white text-sm">
              <Sparkles className="h-4 w-4 text-violet-400" />
              <span>Cut Transitions</span>
            </div>
            <input
              type="checkbox"
              checked={plan.transitions.enabled}
              onChange={(e) =>
                update({ transitions: { ...plan.transitions, enabled: e.target.checked } })
              }
              className="accent-violet-600"
            />
          </div>
          {plan.transitions.enabled && (
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <label className="text-zinc-400">Style</label>
                <select
                  value={plan.transitions.transition_type}
                  onChange={(e) =>
                    update({
                      transitions: {
                        ...plan.transitions,
                        transition_type: e.target.value as EditPlan["transitions"]["transition_type"],
                      },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2 py-1.5 text-white"
                >
                  <option value="crossfade">Crossfade</option>
                  <option value="fade_black">Fade to Black</option>
                  <option value="dissolve">Dissolve</option>
                </select>
              </div>
              <div>
                <label className="text-zinc-400">Duration (s)</label>
                <input
                  type="number"
                  step="0.1"
                  min={0.2}
                  max={1.5}
                  value={plan.transitions.duration_sec}
                  onChange={(e) =>
                    update({
                      transitions: { ...plan.transitions, duration_sec: Number(e.target.value) },
                    })
                  }
                  className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
                />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 3. Subtitles */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-white">
            <Subtitles className="h-4 w-4 text-violet-400" />
            <span>Timed Subtitles</span>
          </div>
          <label className="flex items-center gap-2 text-sm text-zinc-300">
            <input
              type="checkbox"
              checked={plan.subtitles.enabled}
              onChange={(e) =>
                update({ subtitles: { ...plan.subtitles, enabled: e.target.checked } })
              }
              className="accent-violet-600"
            />
            Enabled
          </label>
        </div>

        {plan.subtitles.enabled && (
          <div className="grid grid-cols-3 gap-3 text-xs">
            <div>
              <label className="text-zinc-400">Language</label>
              <input
                type="text"
                value={plan.subtitles.language}
                onChange={(e) =>
                  update({ subtitles: { ...plan.subtitles, language: e.target.value } })
                }
                className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="text-zinc-400">Font Size</label>
              <input
                type="number"
                min={14}
                max={72}
                value={plan.subtitles.font_size}
                onChange={(e) =>
                  update({ subtitles: { ...plan.subtitles, font_size: Number(e.target.value) } })
                }
                className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="text-zinc-400">Position</label>
              <select
                value={plan.subtitles.position}
                onChange={(e) =>
                  update({
                    subtitles: {
                      ...plan.subtitles,
                      position: e.target.value as EditPlan["subtitles"]["position"],
                    },
                  })
                }
                className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
              >
                <option value="bottom">Bottom</option>
                <option value="center">Center</option>
                <option value="top">Top</option>
              </select>
            </div>
          </div>
        )}
      </div>

      {/* 4. Crop & Aspect Ratio */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
        <div className="flex items-center gap-2 font-semibold text-white">
          <Crop className="h-4 w-4 text-violet-400" />
          <span>Aspect Ratio & Framing</span>
        </div>
        <div className="grid grid-cols-2 gap-3 text-xs">
          <div>
            <label className="text-zinc-400">Aspect Ratio</label>
            <select
              value={plan.crop.aspect_ratio}
              onChange={(e) =>
                update({
                  crop: {
                    ...plan.crop,
                    aspect_ratio: e.target.value as EditPlan["crop"]["aspect_ratio"],
                  },
                })
              }
              className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
            >
              <option value="original">Original</option>
              <option value="9:16">9:16 (Reels / Shorts)</option>
              <option value="16:9">16:9 (YouTube Landscape)</option>
              <option value="1:1">1:1 (Square)</option>
            </select>
          </div>
          <div>
            <label className="text-zinc-400">Crop Focus</label>
            <select
              value={plan.crop.focus}
              onChange={(e) =>
                update({
                  crop: { ...plan.crop, focus: e.target.value as EditPlan["crop"]["focus"] },
                })
              }
              className="mt-1 w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
            >
              <option value="center">Center</option>
              <option value="top">Top</option>
              <option value="bottom">Bottom</option>
              <option value="left">Left</option>
              <option value="right">Right</option>
            </select>
          </div>
        </div>
      </div>

      {/* 5. Text Overlays & Logo */}
      <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-white">
            <Type className="h-4 w-4 text-violet-400" />
            <span>Titles & Text Overlays</span>
          </div>
          <button
            type="button"
            onClick={() =>
              update({
                text_overlays: [
                  ...plan.text_overlays,
                  {
                    kind: "title",
                    text: "New Title",
                    start_sec: 0,
                    end_sec: Math.min(4, maxDurationSec),
                    position: "top",
                    font_size: 40,
                    color: "#FFFFFF",
                  },
                ],
              })
            }
            className="flex items-center gap-1 rounded-lg bg-white/5 px-2.5 py-1 text-xs text-violet-300 hover:bg-white/10"
          >
            <Plus className="h-3.5 w-3.5" /> Add Overlay
          </button>
        </div>

        {plan.text_overlays.map((ov, i) => (
          <div key={i} className="grid grid-cols-12 gap-2 rounded-xl border border-white/5 bg-black/30 p-2.5 text-xs">
            <input
              type="text"
              value={ov.text}
              onChange={(e) => {
                const next = [...plan.text_overlays];
                next[i] = { ...ov, text: e.target.value };
                update({ text_overlays: next });
              }}
              className="col-span-12 sm:col-span-5 rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-white"
              placeholder="Overlay text"
            />
            <input
              type="number"
              step="0.5"
              min={0}
              value={ov.start_sec}
              onChange={(e) => {
                const next = [...plan.text_overlays];
                next[i] = { ...ov, start_sec: Number(e.target.value) };
                update({ text_overlays: next });
              }}
              className="col-span-3 sm:col-span-2 rounded-lg border border-white/10 bg-black/40 px-2 py-1.5 text-white"
              title="Start sec"
            />
            <input
              type="number"
              step="0.5"
              min={0.5}
              value={ov.end_sec}
              onChange={(e) => {
                const next = [...plan.text_overlays];
                next[i] = { ...ov, end_sec: Number(e.target.value) };
                update({ text_overlays: next });
              }}
              className="col-span-3 sm:col-span-2 rounded-lg border border-white/10 bg-black/40 px-2 py-1.5 text-white"
              title="End sec"
            />
            <select
              value={ov.position}
              onChange={(e) => {
                const next = [...plan.text_overlays];
                next[i] = { ...ov, position: e.target.value as typeof ov.position };
                update({ text_overlays: next });
              }}
              className="col-span-4 sm:col-span-2 rounded-lg border border-white/10 bg-black/40 px-2 py-1.5 text-white"
            >
              <option value="top">Top</option>
              <option value="center">Center</option>
              <option value="bottom">Bottom</option>
              <option value="top-left">Top Left</option>
              <option value="top-right">Top Right</option>
            </select>
            <button
              type="button"
              onClick={() => update({ text_overlays: plan.text_overlays.filter((_, idx) => idx !== i) })}
              className="col-span-2 sm:col-span-1 flex items-center justify-center text-zinc-500 hover:text-rose-400"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ))}

        {/* Logo */}
        <div className="border-t border-white/10 pt-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm text-zinc-200">
            <ImageIcon className="h-4 w-4 text-violet-400" />
            <span>Logo Overlay</span>
            {!hasLogo && <span className="text-xs text-zinc-500">(upload a logo below to enable)</span>}
          </div>
          <div className="flex items-center gap-3 text-xs">
            <select
              disabled={!hasLogo}
              value={plan.logo_overlay.position}
              onChange={(e) =>
                update({
                  logo_overlay: {
                    ...plan.logo_overlay,
                    position: e.target.value as EditPlan["logo_overlay"]["position"],
                  },
                })
              }
              className="rounded-lg border border-white/10 bg-black/40 px-2 py-1 text-white disabled:opacity-40"
            >
              <option value="top-right">Top Right</option>
              <option value="top-left">Top Left</option>
              <option value="bottom-right">Bottom Right</option>
              <option value="bottom-left">Bottom Left</option>
            </select>
            <label className="flex items-center gap-1.5 text-zinc-300">
              <input
                type="checkbox"
                disabled={!hasLogo}
                checked={plan.logo_overlay.enabled && hasLogo}
                onChange={(e) =>
                  update({ logo_overlay: { ...plan.logo_overlay, enabled: e.target.checked } })
                }
                className="accent-violet-600"
              />
              Enable
            </label>
          </div>
        </div>
      </div>

      {/* 6. Audio Cleanup & Background Music */}
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
          <div className="flex items-center gap-2 font-semibold text-white text-sm">
            <Volume2 className="h-4 w-4 text-violet-400" />
            <span>Audio & Noise Cleanup</span>
          </div>
          <div className="space-y-2 text-xs">
            <label className="flex items-center justify-between text-zinc-300">
              <span>Noise reduction (FFT denoise)</span>
              <input
                type="checkbox"
                checked={plan.audio_cleanup.noise_reduction}
                onChange={(e) =>
                  update({
                    audio_cleanup: { ...plan.audio_cleanup, noise_reduction: e.target.checked },
                  })
                }
                className="accent-violet-600"
              />
            </label>
            <label className="flex items-center justify-between text-zinc-300">
              <span>Loudness normalization</span>
              <input
                type="checkbox"
                checked={plan.audio_cleanup.normalize_loudness}
                onChange={(e) =>
                  update({
                    audio_cleanup: { ...plan.audio_cleanup, normalize_loudness: e.target.checked },
                  })
                }
                className="accent-violet-600"
              />
            </label>
            <div>
              <div className="flex justify-between text-zinc-400">
                <span>Volume gain</span>
                <span>{plan.audio_cleanup.volume_db} dB</span>
              </div>
              <input
                type="range"
                min={-15}
                max={15}
                step={1}
                value={plan.audio_cleanup.volume_db}
                onChange={(e) =>
                  update({
                    audio_cleanup: { ...plan.audio_cleanup, volume_db: Number(e.target.value) },
                  })
                }
                className="mt-1 w-full accent-violet-600"
              />
            </div>
          </div>
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-white text-sm">
              <Music className="h-4 w-4 text-violet-400" />
              <span>Background Music</span>
            </div>
            <input
              type="checkbox"
              disabled={!hasMusic}
              checked={plan.background_music.enabled && hasMusic}
              onChange={(e) =>
                update({
                  background_music: { ...plan.background_music, enabled: e.target.checked },
                })
              }
              className="accent-violet-600"
            />
          </div>
          {!hasMusic ? (
            <p className="text-xs text-zinc-500">Upload a music track in project assets to mix background audio.</p>
          ) : (
            <div className="space-y-2 text-xs">
              <div>
                <div className="flex justify-between text-zinc-400">
                  <span>Music volume</span>
                  <span>{Math.round(plan.background_music.music_volume * 100)}%</span>
                </div>
                <input
                  type="range"
                  min={0.05}
                  max={0.8}
                  step={0.05}
                  value={plan.background_music.music_volume}
                  onChange={(e) =>
                    update({
                      background_music: {
                        ...plan.background_music,
                        music_volume: Number(e.target.value),
                      },
                    })
                  }
                  className="mt-1 w-full accent-violet-600"
                />
              </div>
              <div>
                <div className="flex justify-between text-zinc-400">
                  <span>Original voice volume</span>
                  <span>{Math.round(plan.background_music.original_volume * 100)}%</span>
                </div>
                <input
                  type="range"
                  min={0.4}
                  max={1.5}
                  step={0.1}
                  value={plan.background_music.original_volume}
                  onChange={(e) =>
                    update({
                      background_music: {
                        ...plan.background_music,
                        original_volume: Number(e.target.value),
                      },
                    })
                  }
                  className="mt-1 w-full accent-violet-600"
                />
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
