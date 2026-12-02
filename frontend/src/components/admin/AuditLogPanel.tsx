"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2, ScrollText, ChevronLeft, ChevronRight } from "lucide-react";
import apiClient from "@/lib/api";

interface AuditEntry {
  id: string;
  action: string;
  resource_type?: string | null;
  resource_id?: string | null;
  details?: Record<string, any> | null;
  actor?: string | null;
  ip_address?: string | null;
  created_at: string;
}

const PAGE = 50;
const GROUPS: { label: string; value: string }[] = [
  { label: "Everything", value: "" },
  { label: "Orders", value: "ORDER" },
  { label: "Kitchen", value: "KDS" },
  { label: "Bills & payments", value: "BILL" },
  { label: "Tables", value: "TABLE" },
  { label: "Menu", value: "MENU" },
  { label: "Choices", value: "MODIFIER" },
  { label: "Staff", value: "STAFF" },
  { label: "Sign-ins", value: "LOGIN" },
  { label: "Service requests", value: "SERVICE" },
  { label: "Settings", value: "SETTINGS" },
];

const nice = (action: string) => action.toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

function summary(e: AuditEntry): string {
  const d = e.details || {};
  const parts: string[] = [];
  if (d.order_number) parts.push(typeof d.order_number === "number" ? `ORD-${String(d.order_number).padStart(3, "0")}` : String(d.order_number));
  if (d.table_number) parts.push(`Table ${d.table_number}`);
  if (d.name) parts.push(String(d.name));
  if (d.previous_status && d.new_status) parts.push(`${d.previous_status} → ${d.new_status}`);
  if (d.from && d.to) parts.push(`${d.from} → ${d.to}`);
  if (d.reason) parts.push(`“${d.reason}”`);
  if (d.total) parts.push(`Rs ${Number(d.total).toLocaleString("en-PK")}`);
  if (d.method) parts.push(String(d.method));
  if (d.kind) parts.push(String(d.kind));
  if (d.email) parts.push(String(d.email));
  return parts.join(" · ");
}

/** Read-only operational audit trail: who did what, when. */
export function AuditLogPanel() {
  const [group, setGroup] = useState("");
  const [page, setPage] = useState(0);
  const [rows, setRows] = useState<AuditEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async () => {
    setRows(null);
    setError(null);
    try {
      const res = await apiClient.get<AuditEntry[]>(
        `/auth/audit-logs?limit=${PAGE}&offset=${page * PAGE}${group ? `&action=${group}` : ""}`
      );
      setRows(res.data);
    } catch (e: any) {
      setError(e.message);
      setRows([]);
    }
  }, [group, page]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-white flex items-center gap-2">
          <ScrollText className="w-5 h-5 text-brand-400" /> Activity log
        </h2>
        <p className="text-xs text-slate-400">Every order change, payment, table change, menu edit and sign-in. Entries cannot be edited.</p>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {GROUPS.map((g) => (
          <button
            key={g.value || "all"}
            type="button"
            onClick={() => {
              setGroup(g.value);
              setPage(0);
            }}
            className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border ${
              group === g.value ? "bg-brand-500 border-brand-400 text-white" : "border-surface-border text-slate-300 hover:text-white"
            }`}
          >
            {g.label}
          </button>
        ))}
      </div>

      {error && <p className="text-xs text-rose-400">{error}</p>}
      <div className="glass-panel rounded-2xl border border-surface-border overflow-x-auto">
        {rows === null ? (
          <div className="py-10 flex justify-center"><Loader2 className="w-5 h-5 animate-spin text-slate-500" /></div>
        ) : rows.length === 0 ? (
          <p className="p-4 text-xs text-slate-500">Nothing recorded here yet.</p>
        ) : (
          <table className="w-full text-xs">
            <thead className="text-slate-500 text-left">
              <tr>
                <th className="py-2 px-3 font-semibold">When</th>
                <th className="py-2 px-3 font-semibold">Who</th>
                <th className="py-2 px-3 font-semibold">What</th>
                <th className="py-2 px-3 font-semibold">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-border text-slate-200">
              {rows.map((e) => (
                <React.Fragment key={e.id}>
                  <tr className="cursor-pointer hover:bg-surface-cardHover" onClick={() => setOpen(open === e.id ? null : e.id)}>
                    <td className="py-2 px-3 whitespace-nowrap text-slate-400">
                      {new Date(e.created_at).toLocaleString("en-PK", { day: "2-digit", month: "short", hour: "numeric", minute: "2-digit" })}
                    </td>
                    <td className="py-2 px-3 whitespace-nowrap">{e.actor || (e.resource_type === "order" || e.action.startsWith("SERVICE") || e.action === "BILL_REQUESTED" ? "Diner" : "System")}</td>
                    <td className="py-2 px-3 whitespace-nowrap font-semibold">{nice(e.action)}</td>
                    <td className="py-2 px-3 text-slate-400">{summary(e)}</td>
                  </tr>
                  {open === e.id && (
                    <tr>
                      <td colSpan={4} className="px-3 pb-3">
                        <pre className="text-[11px] text-slate-400 bg-surface-dark rounded-lg p-2 overflow-x-auto whitespace-pre-wrap">
                          {JSON.stringify(e.details || {}, null, 2)}
                        </pre>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="flex items-center justify-end gap-2">
        <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)}
          className="px-2.5 py-1.5 rounded-lg border border-surface-border text-xs text-slate-300 disabled:opacity-40 flex items-center gap-1">
          <ChevronLeft className="w-3.5 h-3.5" /> Newer
        </button>
        <span className="text-[11px] text-slate-500">Page {page + 1}</span>
        <button type="button" disabled={!rows || rows.length < PAGE} onClick={() => setPage(page + 1)}
          className="px-2.5 py-1.5 rounded-lg border border-surface-border text-xs text-slate-300 disabled:opacity-40 flex items-center gap-1">
          Older <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
}
