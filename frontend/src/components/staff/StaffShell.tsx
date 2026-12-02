"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LogOut, Radio } from "lucide-react";
import { useAuthStore } from "@/lib/authStore";

interface StaffShellProps {
  title: string;
  subtitle?: string;
  roles: string[];
  path: string;
  live?: boolean;
  links?: { href: string; label: string }[];
  children: React.ReactNode;
}

/** Page frame for staff screens: role check, header, live indicator, sign out. */
export function StaffShell({ title, subtitle, roles, path, live, links = [], children }: StaffShellProps) {
  const router = useRouter();
  const { logout } = useAuthStore();
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    const token = localStorage.getItem("mezflow_token");
    const role = localStorage.getItem("mezflow_role");
    if (!token || !roles.includes(role ?? "")) {
      router.replace(`/login?next=${encodeURIComponent(path)}`);
    } else {
      setAllowed(true);
    }
  }, [router, roles, path]);

  if (!allowed) return <div className="min-h-screen bg-surface-dark" />;

  return (
    <div className="min-h-screen bg-surface-dark text-slate-200">
      <header className="sticky top-0 z-30 border-b border-surface-border bg-surface-card/95 backdrop-blur px-4 py-3 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-base font-extrabold text-white truncate">{title}</h1>
          {subtitle && <p className="text-[11px] text-slate-500 truncate">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {links.map((l) => (
            <Link key={l.href} href={l.href} className="hidden sm:inline-flex px-3 py-1.5 rounded-xl text-xs font-semibold text-slate-300 hover:text-white border border-surface-border">
              {l.label}
            </Link>
          ))}
          <span
            className={`px-2 py-1 rounded-lg text-[10px] font-bold flex items-center gap-1 ${
              live ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/15 text-amber-300"
            }`}
            title={live ? "Live updates" : "Refreshing every few seconds"}
          >
            <Radio className="w-3 h-3" />
            {live ? "LIVE" : "SYNC"}
          </span>
          <button
            type="button"
            onClick={() => {
              logout();
              router.replace("/login");
            }}
            className="p-2 rounded-xl border border-surface-border text-slate-400 hover:text-white"
            aria-label="Sign out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>
      <main className="p-4 max-w-6xl mx-auto">{children}</main>
    </div>
  );
}

export function minutesSince(iso?: string | null): number {
  if (!iso) return 0;
  return Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 60000));
}
