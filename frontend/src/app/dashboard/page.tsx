"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Plus, Trash2, Video, Clock, ArrowRight } from "lucide-react";
import { apiFetch, formatSeconds } from "@/lib/api";
import type { Project } from "@/lib/types";
import { useAuth } from "@/components/AuthProvider";
import { UsageMeter } from "@/components/UsageMeter";

export default function DashboardPage() {
  const router = useRouter();
  const { user, subscription, loading: authLoading, refreshMe } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = async () => {
    try {
      const res = await apiFetch<{ projects: Project[] }>("/api/projects");
      setProjects(res.projects);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load projects");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!authLoading && !user) {
      router.push("/auth/login");
      return;
    }
    if (user) {
      refreshMe();
      loadProjects();
    }
  }, [authLoading, user, router, refreshMe]);

  const handleDelete = async (id: string) => {
    if (!confirm("Delete this project and all uploaded/rendered media permanently?")) return;
    try {
      await apiFetch(`/api/projects/${id}`, { method: "DELETE" });
      setProjects((prev) => prev.filter((p) => p.id !== id));
    } catch (err) {
      alert(err instanceof Error ? err.message : "Delete failed");
    }
  };

  if (authLoading || !user) {
    return <div className="py-12 text-center text-sm text-zinc-400">Loading workspace...</div>;
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="mb-1.5 inline-flex items-center gap-2 rounded-full border border-violet-500/30 bg-violet-600/10 px-3 py-0.5 text-[11px] font-medium text-violet-300">
            <span>EditFlow AI Studio</span>
            <span className="text-zinc-500">•</span>
            <span>Founded by <strong className="text-white">Tanishk</strong></span>
          </div>
          <h1 className="text-2xl font-bold text-white">Welcome, {user.full_name}</h1>
          <p className="text-sm text-zinc-400">
            Auto-deletion retention: {user.retention_days} days • Private S3 storage active
          </p>
        </div>
        <Link
          href="/projects/new"
          className="inline-flex items-center gap-2 rounded-xl bg-violet-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-violet-600/25 transition hover:bg-violet-500"
        >
          <Plus className="h-4 w-4" />
          <span>New Video Project</span>
        </Link>
      </div>

      {subscription && <UsageMeter subscription={subscription} />}

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 p-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      <div className="space-y-4">
        <h2 className="text-lg font-semibold text-white">Recent Projects</h2>
        {loading ? (
          <div className="rounded-2xl border border-white/10 bg-[#11111b] p-8 text-center text-sm text-zinc-400">
            Loading projects...
          </div>
        ) : projects.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/15 bg-[#11111b] p-12 text-center">
            <Video className="mx-auto h-10 w-10 text-violet-400" />
            <h3 className="mt-3 text-base font-semibold text-white">No projects yet</h3>
            <p className="mt-1 text-sm text-zinc-400">
              Upload an MP4, MOV, or WebM video and describe your edits in natural language.
            </p>
            <Link
              href="/projects/new"
              className="mt-5 inline-flex items-center gap-2 rounded-xl bg-violet-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-violet-500"
            >
              Upload your first video
            </Link>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {projects.map((p) => (
              <div
                key={p.id}
                className="flex flex-col justify-between rounded-2xl border border-white/10 bg-[#11111b] p-5 transition hover:border-violet-500/40"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="font-semibold text-white line-clamp-1">{p.title}</h3>
                    <span className="rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium capitalize text-violet-300">
                      {p.status}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-zinc-400 line-clamp-2">
                    {p.prompt || "No editing prompt yet"}
                  </p>
                  <div className="mt-4 flex flex-wrap gap-3 text-xs text-zinc-400">
                    <span className="flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5 text-violet-400" />
                      {formatSeconds(p.source_duration_seconds)}
                    </span>
                    {p.source_width && p.source_height && (
                      <span>
                        {p.source_width}×{p.source_height}
                      </span>
                    )}
                    <span>Est: {Number(p.estimated_charge_minutes).toFixed(2)}m</span>
                  </div>
                </div>

                <div className="mt-5 flex items-center justify-between border-t border-white/10 pt-3">
                  <button
                    type="button"
                    onClick={() => handleDelete(p.id)}
                    className="flex items-center gap-1 text-xs text-zinc-500 hover:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Delete
                  </button>
                  <Link
                    href={`/projects/${p.id}`}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-violet-400 hover:text-violet-300"
                  >
                    Open Workspace <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
