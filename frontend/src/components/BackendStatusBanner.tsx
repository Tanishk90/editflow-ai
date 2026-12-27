"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { subscribeBackendStatus, wakeUpBackend } from "@/lib/api";

export function BackendStatusBanner() {
  const [wakingUp, setWakingUp] = useState(false);

  useEffect(() => {
    wakeUpBackend();
    return subscribeBackendStatus(setWakingUp);
  }, []);

  if (!wakingUp) return null;

  return (
    <div
      role="status"
      className="border-b border-violet-500/30 bg-violet-950/60 px-4 py-2 text-center text-xs text-violet-200 backdrop-blur"
    >
      <span className="inline-flex items-center gap-2">
        <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-400" />
        Waking up EditFlow backend server (free-tier cold start can take ~30–50 seconds)...
      </span>
    </div>
  );
}
