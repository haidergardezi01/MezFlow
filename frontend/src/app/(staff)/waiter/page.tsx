"use client";

import React, { useCallback, useState } from "react";
import { Loader2, Sparkles, Receipt, BellRing } from "lucide-react";
import apiClient from "@/lib/api";
import { useStaffFeed } from "@/hooks/useStaffFeed";
import { StaffShell, minutesSince } from "@/components/staff/StaffShell";
import { FloorBoard, FloorTable } from "@/components/staff/FloorBoard";

type Task = { key: string; table: FloorTable; kind: "bill" | "ready" | "cleanup"; since?: string | null };

export default function WaiterPage() {
  const [tables, setTables] = useState<FloorTable[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const res = await apiClient.get<FloorTable[]>("/billing/floor");
      setTables(res.data);
      setError(null);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoaded(true);
    }
  }, []);
  const { live } = useStaffFeed(refresh);

  const markCleaned = async (t: FloorTable) => {
    setBusy(t.table_id);
    try {
      await apiClient.post(`/tables/${t.table_id}/cleaned`);
      await refresh();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  // One queue for everything a waiter must act on, longest waiting first
  const tasks: Task[] = [
    ...tables.filter((t) => t.bill_requested_at).map((t) => ({ key: `b${t.table_id}`, table: t, kind: "bill" as const, since: t.bill_requested_at })),
    ...tables.filter((t) => t.orders_ready > 0).map((t) => ({ key: `r${t.table_id}`, table: t, kind: "ready" as const, since: t.occupied_since })),
    ...tables.filter((t) => t.status === "awaiting_cleanup").map((t) => ({ key: `c${t.table_id}`, table: t, kind: "cleanup" as const, since: t.waiting_since })),
  ].sort((a, b) => minutesSince(b.since) - minutesSince(a.since) || a.table.table_number - b.table.table_number);

  const cleanButton = (t: FloorTable) =>
    t.status === "awaiting_cleanup" ? (
      <button
        type="button"
        disabled={busy === t.table_id}
        onClick={(e) => {
          e.stopPropagation();
          markCleaned(t);
        }}
        className="mt-1 w-full py-2 rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-50 text-white text-xs font-bold flex items-center justify-center gap-1.5"
      >
        {busy === t.table_id ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
        Mark cleaned
      </button>
    ) : null;

  return (
    <StaffShell
      title="Waiter station"
      subtitle="Tables, bill requests and cleanup, live"
      roles={["service_staff", "manager"]}
      path="/waiter"
      live={live}
      links={[{ href: "/kds", label: "Kitchen" }]}
    >
      {error && <p className="mb-3 text-xs text-rose-400">{error}</p>}
      {!loaded ? (
        <div className="py-20 flex justify-center"><Loader2 className="w-6 h-6 animate-spin text-slate-500" /></div>
      ) : (
        <div className="space-y-6">
          <section>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Needs attention ({tasks.length})</h2>
            {tasks.length === 0 ? (
              <p className="text-sm text-slate-500 rounded-2xl border border-dashed border-surface-border p-4">Nothing waiting. All tables are fine.</p>
            ) : (
              <ul className="space-y-2">
                {tasks.map(({ key, table, kind, since }) => (
                  <li key={key} className="rounded-2xl bg-surface-card border border-surface-border p-3 flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <span className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
                        kind === "bill" ? "bg-amber-500/15 text-amber-300" : kind === "ready" ? "bg-emerald-500/15 text-emerald-300" : "bg-violet-500/15 text-violet-300"
                      }`}>
                        {kind === "bill" ? <Receipt className="w-4 h-4" /> : kind === "ready" ? <BellRing className="w-4 h-4" /> : <Sparkles className="w-4 h-4" />}
                      </span>
                      <div className="min-w-0">
                        <p className="text-sm font-bold text-white truncate">
                          {table.table_name || `Table ${table.table_number}`} ·{" "}
                          {kind === "bill" ? "asked for the bill" : kind === "ready" ? `${table.orders_ready} order(s) ready to serve` : "needs cleaning"}
                        </p>
                        <p className="text-[11px] text-slate-500">waiting {minutesSince(since)} min</p>
                      </div>
                    </div>
                    {kind === "cleanup" && <div className="w-32 shrink-0">{cleanButton(table)}</div>}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Floor</h2>
            <FloorBoard tables={tables} action={cleanButton} />
          </section>
        </div>
      )}
    </StaffShell>
  );
}
