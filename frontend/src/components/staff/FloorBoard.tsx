"use client";

import React from "react";
import { Users, Receipt, Sparkles, ChefHat, BellRing } from "lucide-react";
import { minutesSince } from "@/components/staff/StaffShell";

export interface FloorTable {
  table_id: string;
  table_number: number;
  table_name?: string | null;
  capacity: number;
  status: "available" | "occupied" | "awaiting_cleanup";
  session_id?: string | null;
  diners: number;
  orders: number;
  orders_in_kitchen: number;
  orders_ready: number;
  running_total: string;
  bill_requested_at?: string | null;
  occupied_since?: string | null;
  waiting_since?: string | null;
}

const STATUS_STYLE: Record<FloorTable["status"], { label: string; card: string; dot: string }> = {
  available: { label: "Available", card: "border-surface-border", dot: "bg-emerald-400" },
  occupied: { label: "Occupied", card: "border-blue-500/40", dot: "bg-blue-400" },
  awaiting_cleanup: { label: "Needs cleaning", card: "border-violet-500/60", dot: "bg-violet-400" },
};

interface FloorBoardProps {
  tables: FloorTable[];
  currency?: string;
  onSelect?: (t: FloorTable) => void;
  action?: (t: FloorTable) => React.ReactNode;
}

/** Grid of every table with its physical state and what is happening at it. */
export function FloorBoard({ tables, currency = "Rs", onSelect, action }: FloorBoardProps) {
  const counts = tables.reduce(
    (acc, t) => ({ ...acc, [t.status]: (acc[t.status] || 0) + 1 }),
    {} as Record<string, number>
  );
  return (
    <section>
      <div className="flex flex-wrap gap-2 mb-3 text-[11px] font-semibold">
        {(Object.keys(STATUS_STYLE) as FloorTable["status"][]).map((s) => (
          <span key={s} className="px-2 py-1 rounded-lg bg-surface-card border border-surface-border flex items-center gap-1.5">
            <span className={`w-2 h-2 rounded-full ${STATUS_STYLE[s].dot}`} />
            {STATUS_STYLE[s].label}: {counts[s] || 0}
          </span>
        ))}
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
        {tables.map((t) => {
          const st = STATUS_STYLE[t.status];
          return (
            <div
              key={t.table_id}
              role={onSelect ? "button" : undefined}
              tabIndex={onSelect ? 0 : undefined}
              onClick={() => onSelect?.(t)}
              onKeyDown={(e) => e.key === "Enter" && onSelect?.(t)}
              className={`rounded-2xl border bg-surface-card p-3 flex flex-col gap-2 ${st.card} ${onSelect ? "cursor-pointer hover:bg-surface-cardHover" : ""}`}
            >
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-sm font-extrabold text-white">{t.table_name || `Table ${t.table_number}`}</p>
                  <p className="text-[11px] text-slate-500 flex items-center gap-1">
                    <span className={`w-1.5 h-1.5 rounded-full ${st.dot}`} />
                    {st.label}
                    {t.status === "occupied" && t.occupied_since && ` · ${minutesSince(t.occupied_since)}m`}
                    {t.status === "awaiting_cleanup" && t.waiting_since && ` · ${minutesSince(t.waiting_since)}m`}
                  </p>
                </div>
                {t.bill_requested_at && (
                  <span className="px-1.5 py-0.5 rounded-md bg-amber-500/20 text-amber-300 text-[10px] font-bold flex items-center gap-1">
                    <Receipt className="w-3 h-3" /> Bill
                  </span>
                )}
              </div>
              {t.status === "occupied" && (
                <div className="text-[11px] text-slate-400 space-y-0.5">
                  <p className="flex items-center gap-1"><Users className="w-3 h-3" /> {t.diners} diner(s) · {t.orders} order(s)</p>
                  {t.orders_in_kitchen > 0 && <p className="flex items-center gap-1 text-blue-300"><ChefHat className="w-3 h-3" /> {t.orders_in_kitchen} in kitchen</p>}
                  {t.orders_ready > 0 && <p className="flex items-center gap-1 text-emerald-300"><BellRing className="w-3 h-3" /> {t.orders_ready} ready to serve</p>}
                  <p className="text-white font-bold">{currency} {Number(t.running_total).toLocaleString("en-PK")}</p>
                </div>
              )}
              {t.status === "awaiting_cleanup" && (
                <p className="text-[11px] text-violet-300 flex items-center gap-1"><Sparkles className="w-3 h-3" /> Guests left, waiting to be cleaned</p>
              )}
              {action?.(t)}
            </div>
          );
        })}
      </div>
    </section>
  );
}
