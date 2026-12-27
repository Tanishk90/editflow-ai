"use client";

import { useState } from "react";

interface Props {
  sourceUrl: string | null;
  outputUrl: string | null;
}

export function VideoComparePlayer({ sourceUrl, outputUrl }: Props) {
  const [mode, setMode] = useState<"side-by-side" | "after" | "before">("side-by-side");

  return (
    <div className="rounded-2xl border border-white/10 bg-[#11111b] p-4">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-white">Before & After Preview</h3>
        <div className="flex rounded-xl border border-white/10 bg-black/40 p-1 text-xs">
          {(["side-by-side", "after", "before"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setMode(tab)}
              className={`rounded-lg px-3 py-1.5 font-medium capitalize transition ${
                mode === tab ? "bg-violet-600 text-white" : "text-zinc-400 hover:text-white"
              }`}
            >
              {tab.replace("-", " ")}
            </button>
          ))}
        </div>
      </div>

      <div className={`grid gap-4 ${mode === "side-by-side" ? "md:grid-cols-2" : "grid-cols-1"}`}>
        {(mode === "side-by-side" || mode === "before") && (
          <div className="space-y-2">
            <span className="inline-block rounded-md bg-zinc-800 px-2 py-0.5 text-[11px] font-semibold uppercase text-zinc-300">
              Before (Original)
            </span>
            {sourceUrl ? (
              <video
                src={sourceUrl}
                controls
                playsInline
                className="max-h-[420px] w-full rounded-xl border border-white/10 bg-black object-contain"
              />
            ) : (
              <div className="flex h-60 items-center justify-center rounded-xl bg-black/50 text-sm text-zinc-500">
                Original video unavailable
              </div>
            )}
          </div>
        )}

        {(mode === "side-by-side" || mode === "after") && (
          <div className="space-y-2">
            <span className="inline-block rounded-md bg-violet-600/30 px-2 py-0.5 text-[11px] font-semibold uppercase text-violet-300 border border-violet-500/30">
              After (Rendered MP4)
            </span>
            {outputUrl ? (
              <video
                src={outputUrl}
                controls
                playsInline
                className="max-h-[420px] w-full rounded-xl border border-violet-500/30 bg-black object-contain"
              />
            ) : (
              <div className="flex h-60 items-center justify-center rounded-xl bg-black/50 text-sm text-zinc-500">
                Rendered output unavailable
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
