"use client";

import React, { useCallback, useRef, useState } from "react";
import { Loader2, Sparkles, Receipt, BellRing, GlassWater, UserRound, HelpCircle, Check, Bell } from "lucide-react";
import apiClient from "@/lib/api";
import { useStaffFeed } from "@/hooks/useStaffFeed";
import { StaffShell, minutesSince } from "@/components/staff/StaffShell";
import { FloorBoard, FloorTable } from "@/components/staff/FloorBoard";
import { askNotificationPermission, browserNotify, notificationsAllowed } from "@/lib/browserNotify";
import { audioAlerts } from "@/lib/audioAlerts";

interface ServiceRequest {
  id: string;
  table_id: string;
  table_number: number;
  table_name?: string | null;
  kind: "waiter" | "water" | "other";
  label: string;
  note?: string | null;
  status: "open" | "acknowledged" | "done";
  diner_name?: string | null;
  created_at: string;
  acknowledged_by?: string | null;
}

type Task =
  | { key: string; kind: "request"; since: string; tableNumber: number; request: ServiceRequest }
  | { key: string; kind: "bill" | "ready" | "cleanup"; since?: string | null; tableNumber: number; table: FloorTable };

const REQUEST_ICON = { waiter: UserRound, water: GlassWater, other: HelpCircle };

export default function WaiterPage() {
  const [tables, setTables] = useState<FloorTable[]>([]);
  const [requests, setRequests] = useState<ServiceRequest[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [alerts, setAlerts] = useState(() => notificationsAllowed());
  const seen = useRef<Set<string> | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [floor, queue] = await Promise.all([
        apiClient.get<FloorTable[]>("/billing/floor"),
        apiClient.get<ServiceRequest[]>("/service-requests"),
      ]);
      setTables(floor.data);
      setRequests(queue.data);
      // Alert once for anything new since the last refresh (works with or without the socket)
      const keys = new Set([
        ...queue.data.map((r) => `r${r.id}`),
        ...floor.data.filter((t) => t.bill_requested_at).map((t) => `b${t.session_id}`),
      ]);
      if (seen.current) {
        const fresh = Array.from(keys).filter((k) => !seen.current!.has(k));
        if (fresh.length) {
          audioAlerts.playNewOrderChime();
          fresh.forEach((k) => {
            const r = queue.data.find((x) => `r${x.id}` === k);
            const t = floor.data.find((x) => `b${x.session_id}` === k);
            if (r) browserNotify(`${r.table_name || `Table ${r.table_number}`}: ${r.label}`, r.note || "A diner needs help.", k);
            if (t) browserNotify(`${t.table_name || `Table ${t.table_number}`} wants the bill`, "Bring the bill to the table.", k);
          });
        }
      }
      seen.current = keys;
      setError(null);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoaded(true);
    }
  }, []);
  const { live } = useStaffFeed(refresh);

  const act = async (key: string, url: string) => {
    setBusy(key);
    try {
      await apiClient.post(url);
      await refresh();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  // One queue for everything a waiter must act on, longest waiting first, then by table
  const tasks: Task[] = [
    ...requests.map((r) => ({ key: `r${r.id}`, kind: "request" as const, since: r.created_at, tableNumber: r.table_number, request: r })),
    ...tables.filter((t) => t.bill_requested_at).map((t) => ({ key: `b${t.table_id}`, kind: "bill" as const, since: t.bill_requested_at, tableNumber: t.table_number, table: t })),
    ...tables.filter((t) => t.orders_ready > 0).map((t) => ({ key: `o${t.table_id}`, kind: "ready" as const, since: t.occupied_since, tableNumber: t.table_number, table: t })),
    ...tables.filter((t) => t.status === "awaiting_cleanup").map((t) => ({ key: `c${t.table_id}`, kind: "cleanup" as const, since: t.waiting_since, tableNumber: t.table_number, table: t })),
  ].sort((a, b) => {
    const at = a.since ? new Date(a.since).getTime() : Date.now();
    const bt = b.since ? new Date(b.since).getTime() : Date.now();
    return at - bt || a.tableNumber - b.tableNumber;
  });

  const tableAction = (t: FloorTable) =>
    t.status === "occupied" && t.session_id && Number(t.running_total) === 0 && t.orders_in_kitchen === 0 ? (
      <button
        type="button"
        disabled={busy !== null}
        onClick={(e) => {
          e.stopPropagation();
          act(`x${t.table_id}`, `/billing/sessions/${t.session_id}/close`);
        }}
        className="mt-1 w-full py-2 rounded-xl border border-surface-border text-slate-300 hover:text-white disabled:opacity-50 text-xs font-bold"
        title="The table left without ordering, or every order was cancelled"
      >
        Close table (nothing to pay)
      </button>
    ) : (
      cleanButton(t)
    );

  const cleanButton = (t: FloorTable) =>
    t.status === "awaiting_cleanup" ? (
      <button
        type="button"
        disabled={busy === `c${t.table_id}`}
        onClick={(e) => {
          e.stopPropagation();
          act(`c${t.table_id}`, `/tables/${t.table_id}/cleaned`);
        }}
        className="mt-1 w-full py-2 rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-50 text-white text-xs font-bold flex items-center justify-center gap-1.5"
      >
        {busy === `c${t.table_id}` ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
        Mark cleaned
      </button>
    ) : null;

  const describe = (task: Task) => {
    if (task.kind === "request") {
      const r = task.request;
      return `${r.label}${r.note ? `: "${r.note}"` : ""}${r.status === "acknowledged" ? ` · ${r.acknowledged_by || "someone"} is on it` : ""}`;
    }
    if (task.kind === "bill") return "asked for the bill";
    if (task.kind === "ready") return `${task.table.orders_ready} order(s) ready to serve`;
    return "needs cleaning";
  };

  return (
    <StaffShell
      title="Waiter station"
      subtitle="Requests, bills, food to serve and cleanup, live"
      roles={["service_staff", "manager"]}
      path="/waiter"
      live={live}
      links={[{ href: "/kds", label: "Kitchen" }]}
    >
      {!alerts && (
        <button
          type="button"
          onClick={async () => setAlerts(await askNotificationPermission())}
          className="mb-4 w-full sm:w-auto px-3 py-2 rounded-xl border border-sky-500/40 bg-sky-500/10 text-sky-200 text-xs font-semibold flex items-center gap-2"
        >
          <Bell className="w-3.5 h-3.5" /> Turn on alerts for new requests
        </button>
      )}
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
                {tasks.map((task) => {
                  const Icon =
                    task.kind === "request" ? REQUEST_ICON[task.request.kind] : task.kind === "bill" ? Receipt : task.kind === "ready" ? BellRing : Sparkles;
                  const tone =
                    task.kind === "request"
                      ? task.request.status === "open" ? "bg-sky-500/15 text-sky-300" : "bg-slate-500/15 text-slate-300"
                      : task.kind === "bill" ? "bg-amber-500/15 text-amber-300" : task.kind === "ready" ? "bg-emerald-500/15 text-emerald-300" : "bg-violet-500/15 text-violet-300";
                  const name = task.kind === "request" ? task.request.table_name || `Table ${task.request.table_number}` : task.table.table_name || `Table ${task.table.table_number}`;
                  return (
                    <li key={task.key} className="rounded-2xl bg-surface-card border border-surface-border p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <span className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${tone}`}>
                          <Icon className="w-4 h-4" />
                        </span>
                        <div className="min-w-0">
                          <p className="text-sm font-bold text-white">{name} · {describe(task)}</p>
                          <p className="text-[11px] text-slate-500">waiting {minutesSince(task.since)} min</p>
                        </div>
                      </div>
                      {task.kind === "request" && (
                        <div className="flex gap-2 shrink-0">
                          {task.request.status === "open" && (
                            <button
                              type="button"
                              disabled={busy !== null}
                              onClick={() => act(task.key, `/service-requests/${task.request.id}/acknowledge`)}
                              className="px-3 py-2 rounded-xl bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white text-xs font-bold"
                            >
                              On my way
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busy !== null}
                            onClick={() => act(task.key, `/service-requests/${task.request.id}/done`)}
                            className="px-3 py-2 rounded-xl border border-surface-border text-slate-200 hover:text-white disabled:opacity-50 text-xs font-bold flex items-center gap-1"
                          >
                            <Check className="w-3.5 h-3.5" /> Done
                          </button>
                        </div>
                      )}
                      {task.kind === "cleanup" && <div className="sm:w-32 shrink-0">{cleanButton(task.table)}</div>}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Floor</h2>
            <FloorBoard tables={tables} action={tableAction} />
          </section>
        </div>
      )}
    </StaffShell>
  );
}
