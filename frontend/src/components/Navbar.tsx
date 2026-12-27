"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Film, LogOut, Plus, Shield, CreditCard, LayoutDashboard, Play } from "lucide-react";
import { useAuth } from "./AuthProvider";

export function Navbar() {
  const { user, subscription, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const isLanding = pathname === "/";

  const handleLogout = () => {
    logout();
    router.push("/");
  };

  if (isLanding) {
    return (
      <header className="sticky top-0 z-40 border-b border-white/[0.06] bg-[#08070e]/85 backdrop-blur-xl">
        <div className="mx-auto flex h-20 max-w-7xl items-center justify-between px-4 sm:px-8">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-white text-[#08070e] shadow-md shadow-violet-500/20">
              <Play className="ml-0.5 h-3.5 w-3.5 fill-current" />
            </div>
            <span className="text-base font-semibold tracking-tight text-white">
              EditFlow <span className="text-violet-400">AI</span>
            </span>
          </Link>

          <nav className="hidden md:flex items-center gap-7 rounded-full border border-white/10 bg-white/[0.03] px-7 py-2.5 text-[11px] font-medium tracking-[0.14em] text-zinc-300 uppercase">
            <a href="#use-cases" className="transition hover:text-white">
              Use Cases
            </a>
            <a href="#tools" className="transition hover:text-white">
              Tools
            </a>
            <a href="#demo" className="transition hover:text-white">
              Workflow
            </a>
            <a href="#pricing" className="transition hover:text-white">
              Pricing
            </a>
          </nav>

          <div className="flex items-center gap-4">
            {user ? (
              <>
                <Link
                  href="/dashboard"
                  className="text-[11px] font-semibold tracking-[0.12em] text-zinc-300 uppercase transition hover:text-white"
                >
                  Dashboard
                </Link>
                <Link
                  href="/projects/new"
                  className="rounded-full bg-gradient-to-r from-rose-500 via-violet-500 to-sky-500 p-[1px] transition hover:brightness-110"
                >
                  <span className="block rounded-full bg-[#090810] px-5 py-2 text-[11px] font-semibold tracking-[0.12em] text-white uppercase">
                    New Edit
                  </span>
                </Link>
              </>
            ) : (
              <>
                <Link
                  href="/auth/login"
                  className="text-[11px] font-semibold tracking-[0.12em] text-zinc-300 uppercase transition hover:text-white"
                >
                  Log in
                </Link>
                <Link
                  href="/auth/signup"
                  className="rounded-full bg-gradient-to-r from-rose-500 via-violet-500 to-sky-500 p-[1px] shadow-lg shadow-violet-600/20 transition hover:brightness-110"
                >
                  <span className="block rounded-full bg-[#090810] px-5 py-2 text-[11px] font-semibold tracking-[0.12em] text-white uppercase">
                    Get Started
                  </span>
                </Link>
              </>
            )}
          </div>
        </div>
      </header>
    );
  }

  return (
    <header className="sticky top-0 z-40 border-b border-white/10 bg-[#090910]/90 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-violet-600 to-fuchsia-600 shadow-lg shadow-violet-600/30">
            <Film className="h-5 w-5 text-white" />
          </div>
          <span className="text-lg font-bold tracking-tight text-white">
            EditFlow <span className="text-violet-400">AI</span>
          </span>
        </Link>

        <nav className="flex items-center gap-2 sm:gap-4">
          {user ? (
            <>
              <Link
                href="/dashboard"
                className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                  pathname === "/dashboard"
                    ? "bg-violet-600/20 text-violet-300"
                    : "text-zinc-300 hover:bg-white/5 hover:text-white"
                }`}
              >
                <LayoutDashboard className="h-4 w-4" />
                <span className="hidden sm:inline">Dashboard</span>
              </Link>
              <Link
                href="/projects/new"
                className="flex items-center gap-1.5 rounded-lg bg-violet-600 px-3.5 py-1.5 text-sm font-medium text-white shadow-md shadow-violet-600/25 transition hover:bg-violet-500"
              >
                <Plus className="h-4 w-4" />
                <span>New Edit</span>
              </Link>
              <Link
                href="/billing"
                className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                  pathname === "/billing"
                    ? "bg-violet-600/20 text-violet-300"
                    : "text-zinc-300 hover:bg-white/5 hover:text-white"
                }`}
              >
                <CreditCard className="h-4 w-4" />
                <span className="hidden md:inline">
                  {subscription ? `${Number(subscription.minutes_remaining).toFixed(1)}m left` : "Billing"}
                </span>
              </Link>
              {user.role === "admin" && (
                <Link
                  href="/admin"
                  className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    pathname === "/admin"
                      ? "bg-violet-600/20 text-violet-300"
                      : "text-zinc-300 hover:bg-white/5 hover:text-white"
                  }`}
                >
                  <Shield className="h-4 w-4" />
                  <span className="hidden sm:inline">Admin</span>
                </Link>
              )}
              <button
                onClick={handleLogout}
                title="Sign out"
                className="flex items-center gap-1 rounded-lg border border-white/10 px-2.5 py-1.5 text-sm text-zinc-400 transition hover:border-white/20 hover:text-white"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </>
          ) : (
            <>
              <Link
                href="/auth/login"
                className="rounded-lg px-3.5 py-1.5 text-sm font-medium text-zinc-300 transition hover:text-white"
              >
                Log in
              </Link>
              <Link
                href="/auth/signup"
                className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-semibold text-white shadow-md shadow-violet-600/25 transition hover:bg-violet-500"
              >
                Start Free Trial
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
