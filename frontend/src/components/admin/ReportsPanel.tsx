"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2, Download, BarChart3, Clock, AlertTriangle, Receipt, ShoppingBag } from "lucide-react";
import apiClient from "@/lib/api";

interface Bucket {
  key: string;
  label: string;
  orders: number;
  items: number;
  sales: string;
  avg_prep_minutes: number | null;
  delayed_rate: number | null;
}
interface Summary {
  date_from: string;
  date_to: string;
  orders: number;
  orders_served: number;
  orders_cancelled: number;
  orders_open: number;
  items_sold: number;
  food_sales: string;
  revenue_collected: string;
  payments: number;
  avg_order_value: string | null;
  avg_prep_minutes: number | null;
  avg_accept_minutes: number | null;
  delayed_orders: number;
  delayed_rate: number | null;
  by_day: Bucket[];
  by_category: Bucket[];
  by_station: Bucket[];
  top_dishes: Bucket[];
}

const rs = (v: string | number | null | undefined) =>
  v === null || v === undefined ? "—" : `Rs ${Number(v).toLocaleString("en-PK", { maximumFractionDigits: 0 })}`;
const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);
const mins = (v: number | null) => (v === null ? "—" : `${v} min`);

const localISO = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const daysAgo = (n: number) => localISO(new Date(Date.now() - n * 86400000));

const field = "bg-surface-dark border border-surface-border rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-brand-500";

/** Real shift and period numbers from stored orders and payments, with CSV export. */
export function ReportsPanel({ categories }: { categories: { id: string; name: string }[] }) {
  const [from, setFrom] = useState(daysAgo(6));
  const [to, setTo] = useState(daysAgo(0));
  const [category, setCategory] = useState("");
  const [data, setData] = useState<Summary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  const query = `from=${from}&to=${to}${category ? `&category_id=${category}` : ""}`;

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get<Summary>(`/reports/summary?${query}`);
      setData(res.data);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    load();
  }, [load]);

  const preset = (days: number) => {
    setFrom(daysAgo(days - 1));
    setTo(daysAgo(0));
  };

  const downloadCsv = async () => {
    setDownloading(true);
    try {
      const res = await apiClient.get(`/reports/orders.csv?${query}`, { responseType: "blob" });
      const url = URL.createObjectURL(res.data as Blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `mezflow-orders-${from}-to-${to}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setDownloading(false);
    }
  };

  const maxDayOrders = Math.max(1, ...(data?.by_day.map((d) => d.orders) || [1]));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-emerald-400" /> Reports
          </h2>
          <p className="text-xs text-slate-400">From real orders and payments (Pakistan time)</p>
        </div>
        <button
          type="button"
          onClick={downloadCsv}
          disabled={downloading || !data}
          className="px-3.5 py-2 rounded-xl border border-surface-border text-xs font-bold text-slate-200 hover:text-white disabled:opacity-50 flex items-center gap-1.5"
        >
          {downloading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />} Download CSV
        </button>
      </div>

      <div className="glass-panel p-3 rounded-2xl border border-surface-border flex flex-wrap items-end gap-2">
        {[1, 7, 30].map((n) => (
          <button key={n} type="button" onClick={() => preset(n)}
            className="px-2.5 py-1.5 rounded-lg border border-surface-border text-[11px] font-semibold text-slate-300 hover:text-white">
            {n === 1 ? "Today" : `Last ${n} days`}
          </button>
        ))}
        <label className="text-[11px] text-slate-400">
          From
          <input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} className={`${field} block mt-0.5`} />
        </label>
        <label className="text-[11px] text-slate-400">
          To
          <input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} className={`${field} block mt-0.5`} />
        </label>
        <label className="text-[11px] text-slate-400">
          Category
          <select value={category} onChange={(e) => setCategory(e.target.value)} className={`${field} block mt-0.5`}>
            <option value="">All categories</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
        </label>
        {loading && <Loader2 className="w-4 h-4 animate-spin text-slate-500 mb-2" />}
      </div>

      {error && <p className="text-xs text-rose-400">{error}</p>}

      {data && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <Tile icon={ShoppingBag} label="Orders" value={String(data.orders)}
              note={`${data.orders_served} served · ${data.orders_open} open · ${data.orders_cancelled} cancelled`} />
            <Tile icon={Clock} label="Average prep time" value={mins(data.avg_prep_minutes)}
              note={`accepted in ${mins(data.avg_accept_minutes)} on average`} />
            <Tile icon={AlertTriangle} label="Delayed orders" value={pct(data.delayed_rate)}
              note={`${data.delayed_orders} cooked past their target`} tone={data.delayed_rate && data.delayed_rate > 0.2 ? "bad" : undefined} />
            <Tile icon={Receipt} label="Money collected" value={rs(data.revenue_collected)}
              note={`${data.payments} bill(s) · food sold ${rs(data.food_sales)}`} />
          </div>

          <section className="glass-panel p-5 rounded-2xl border border-surface-border">
            <h3 className="text-sm font-bold text-white mb-3">By day</h3>
            <div className="space-y-1.5">
              {data.by_day.map((d) => (
                <div key={d.key} className="grid grid-cols-[84px_1fr_auto] items-center gap-3 text-[11px]">
                  <span className="text-slate-400">{d.label}</span>
                  <div className="h-4 rounded bg-surface-dark overflow-hidden" title={`${d.orders} orders`}>
                    <div className="h-full bg-brand-500/80" style={{ width: `${(d.orders / maxDayOrders) * 100}%` }} />
                  </div>
                  <span className="text-slate-300 tabular-nums whitespace-nowrap">
                    {d.orders} orders · {rs(d.sales)} · prep {mins(d.avg_prep_minutes)} · late {pct(d.delayed_rate)}
                  </span>
                </div>
              ))}
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Table title="By category" rows={data.by_category} withPrep />
            <Table title="Top dishes" rows={data.top_dishes} />
            <Table title="By kitchen station" rows={data.by_station} />
          </div>
        </>
      )}
    </div>
  );
}

function Tile({ icon: Icon, label, value, note, tone }: { icon: any; label: string; value: string; note: string; tone?: "bad" }) {
  return (
    <div className="glass-panel p-4 rounded-2xl border border-surface-border">
      <p className="text-[11px] text-slate-400 font-semibold flex items-center gap-1.5"><Icon className="w-3.5 h-3.5" /> {label}</p>
      <p className={`text-2xl font-black mt-1 ${tone === "bad" ? "text-rose-400" : "text-white"}`}>{value}</p>
      <p className="text-[11px] text-slate-500 mt-1">{note}</p>
    </div>
  );
}

function Table({ title, rows, withPrep }: { title: string; rows: Bucket[]; withPrep?: boolean }) {
  return (
    <section className="glass-panel p-5 rounded-2xl border border-surface-border overflow-x-auto">
      <h3 className="text-sm font-bold text-white mb-3">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500">No orders in this period.</p>
      ) : (
        <table className="w-full text-xs">
          <thead className="text-slate-500 text-left">
            <tr>
              <th className="py-1 pr-2 font-semibold">Name</th>
              <th className="py-1 pr-2 font-semibold text-right">Orders</th>
              <th className="py-1 pr-2 font-semibold text-right">Items</th>
              <th className="py-1 pr-2 font-semibold text-right">Sales</th>
              {withPrep && <th className="py-1 pr-2 font-semibold text-right">Avg prep</th>}
              {withPrep && <th className="py-1 font-semibold text-right">Late</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-surface-border text-slate-200">
            {rows.map((r) => (
              <tr key={r.key}>
                <td className="py-1.5 pr-2">{r.label}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{r.orders}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{r.items}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{rs(r.sales)}</td>
                {withPrep && <td className="py-1.5 pr-2 text-right tabular-nums">{mins(r.avg_prep_minutes)}</td>}
                {withPrep && <td className="py-1.5 text-right tabular-nums">{pct(r.delayed_rate)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
