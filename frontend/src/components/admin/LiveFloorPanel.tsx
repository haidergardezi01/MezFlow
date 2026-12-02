"use client";

import React, { useCallback, useState } from "react";
import Link from "next/link";
import { QrCode, ArrowRight, Radio, Loader2 } from "lucide-react";
import apiClient from "@/lib/api";
import { useStaffFeed } from "@/hooks/useStaffFeed";
import { FloorBoard, FloorTable } from "@/components/staff/FloorBoard";
import { minutesSince } from "@/components/staff/StaffShell";

/** Manager view of the floor: every table's state plus the active dining sessions. */
export function LiveFloorPanel() {
  const [tables, setTables] = useState<FloorTable[]>([]);
  const [loaded, setLoaded] = useState(false);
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
  const { live } = useStaffFeed(refresh, 5000);

  const sessions = tables.filter((t) => t.session_id);
  const open = sessions.reduce((sum, t) => sum + Number(t.running_total), 0);

  return (
    <div className="glass-panel p-6 rounded-2xl border border-surface-border space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <QrCode className="w-5 h-5 text-brand-400" />
            <span>Live floor</span>
            <span className={`text-[10px] px-1.5 py-0.5 rounded-md font-bold flex items-center gap-1 ${live ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/15 text-amber-300"}`}>
              <Radio className="w-3 h-3" /> {live ? "LIVE" : "SYNC"}
            </span>
          </h2>
          <p className="text-xs text-slate-400">Table states and active dining sessions, updated as they happen</p>
        </div>
        <Link
          href="/admin/tables"
          className="px-4 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-bold flex items-center gap-1.5"
        >
          <span>Manage tables & QR</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </div>

      {error && <p className="text-xs text-rose-400">{error}</p>}
      {!loaded ? (
        <div className="py-10 flex justify-center"><Loader2 className="w-5 h-5 animate-spin text-slate-500" /></div>
      ) : (
        <>
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
              Active sessions ({sessions.length}) · open bills Rs {open.toLocaleString("en-PK")}
            </h3>
            {sessions.length === 0 ? (
              <p className="text-xs text-slate-500 rounded-xl border border-dashed border-surface-border p-3">No table is dining right now.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="text-slate-500 text-left">
                    <tr>
                      <th className="py-1.5 pr-3 font-semibold">Table</th>
                      <th className="py-1.5 pr-3 font-semibold">Seated</th>
                      <th className="py-1.5 pr-3 font-semibold">Diners</th>
                      <th className="py-1.5 pr-3 font-semibold">Orders</th>
                      <th className="py-1.5 pr-3 font-semibold">In kitchen</th>
                      <th className="py-1.5 pr-3 font-semibold">Running total</th>
                      <th className="py-1.5 font-semibold">Bill</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-border text-slate-200">
                    {sessions.map((t) => (
                      <tr key={t.table_id}>
                        <td className="py-2 pr-3 font-bold text-white">{t.table_name || `Table ${t.table_number}`}</td>
                        <td className="py-2 pr-3">{minutesSince(t.occupied_since)} min</td>
                        <td className="py-2 pr-3">{t.diners}</td>
                        <td className="py-2 pr-3">{t.orders}</td>
                        <td className="py-2 pr-3">{t.orders_in_kitchen}</td>
                        <td className="py-2 pr-3">Rs {Number(t.running_total).toLocaleString("en-PK")}</td>
                        <td className="py-2">{t.bill_requested_at ? <span className="text-amber-300 font-semibold">requested</span> : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          <FloorBoard tables={tables} />
        </>
      )}
    </div>
  );
}
