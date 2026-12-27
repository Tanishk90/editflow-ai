const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const TOKEN_KEY = "editflow_access_token";

type BackendStatusListener = (wakingUp: boolean) => void;
const statusListeners = new Set<BackendStatusListener>();
let activeSlowRequests = 0;
let wakeupTriggered = false;

function notifyBackendStatus() {
  const waking = activeSlowRequests > 0;
  statusListeners.forEach((cb) => cb(waking));
}

export function subscribeBackendStatus(listener: BackendStatusListener): () => void {
  statusListeners.add(listener);
  listener(activeSlowRequests > 0);
  return () => {
    statusListeners.delete(listener);
  };
}

export function wakeUpBackend(): void {
  if (typeof window === "undefined" || wakeupTriggered) return;
  wakeupTriggered = true;
  fetch(`${API_BASE}/health`, { method: "GET", cache: "no-store" }).catch(() => {
    // Silent background wake-up ping for Render free-tier sleep
  });
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function fetchWithColdStartRetry(url: string, options: RequestInit): Promise<Response> {
  const method = (options.method || "GET").toUpperCase();
  const canRetry = method === "GET" || method === "HEAD";
  const maxAttempts = canRetry ? 3 : 2;

  let slowMarked = false;
  const slowTimer =
    typeof window !== "undefined"
      ? window.setTimeout(() => {
          slowMarked = true;
          activeSlowRequests += 1;
          notifyBackendStatus();
        }, 2500)
      : null;

  try {
    let lastError: unknown;
    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      const controller = new AbortController();
      const timeoutId =
        typeof window !== "undefined"
          ? window.setTimeout(() => controller.abort(), 65000)
          : null;

      try {
        const res = await fetch(url, {
          ...options,
          signal: options.signal ?? controller.signal,
        });
        if (timeoutId !== null) window.clearTimeout(timeoutId);

        if ((res.status === 502 || res.status === 503 || res.status === 504) && attempt < maxAttempts) {
          await new Promise((r) => setTimeout(r, 2500 * attempt));
          continue;
        }
        return res;
      } catch (err) {
        if (timeoutId !== null) window.clearTimeout(timeoutId);
        lastError = err;
        if (attempt < maxAttempts && (canRetry || attempt === 1)) {
          await new Promise((r) => setTimeout(r, 2500 * attempt));
          continue;
        }
        throw err;
      }
    }
    throw lastError instanceof Error ? lastError : new Error("Backend request failed");
  } finally {
    if (slowTimer !== null) window.clearTimeout(slowTimer);
    if (slowMarked) {
      activeSlowRequests = Math.max(0, activeSlowRequests - 1);
      notifyBackendStatus();
    }
  }
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetchWithColdStartRetry(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      if (typeof errData?.detail === "string") {
        message = errData.detail;
      } else if (Array.isArray(errData?.detail)) {
        message = errData.detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join("; ");
      }
    } catch {
      // ignore non-json error body
    }
    throw new Error(message);
  }

  return (await res.json()) as T;
}

export function uploadWithProgress(
  url: string,
  file: File,
  contentType: string,
  onProgress: (pct: number) => void
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url, true);
    xhr.setRequestHeader("Content-Type", contentType);
    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable) {
        onProgress(Math.round((evt.loaded / evt.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(100);
        resolve();
      } else {
        reject(new Error(`Upload failed with status ${xhr.status}`));
      }
    };
    xhr.onerror = () => reject(new Error("Network error while uploading video"));
    xhr.send(file);
  });
}

export function formatSeconds(sec: number | null | undefined): string {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "0:00";
  const total = Math.max(0, Math.round(sec));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}
