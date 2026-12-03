"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2, Banknote, CreditCard, Receipt, X, CheckCircle2, Printer } from "lucide-react";
import apiClient from "@/lib/api";
import { useStaffFeed } from "@/hooks/useStaffFeed";
import { StaffShell, minutesSince } from "@/components/staff/StaffShell";
import { FloorBoard, FloorTable } from "@/components/staff/FloorBoard";
import { Bill, BillLines, money } from "@/components/customer/BillSheet";

export default function CashierPage() {
  const [tables, setTables] = useState<FloorTable[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [selected, setSelected] = useState<FloorTable | null>(null);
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

  const open = tables.filter((t) => t.session_id);
  const waiting = open
    .filter((t) => t.bill_requested_at)
    .sort((a, b) => minutesSince(b.bill_requested_at) - minutesSince(a.bill_requested_at));

  return (
    <StaffShell
      title="Cashier"
      subtitle="Review bills, take cash or card, close tables"
      roles={["cashier", "manager"]}
      path="/cashier"
      live={live}
      links={[{ href: "/waiter", label: "Floor" }]}
    >
      {error && <p className="mb-3 text-xs text-rose-400">{error}</p>}
      {!loaded ? (
        <div className="py-20 flex justify-center"><Loader2 className="w-6 h-6 animate-spin text-slate-500" /></div>
      ) : (
        <div className="space-y-6">
          <section>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Bills requested ({waiting.length})</h2>
            {waiting.length === 0 ? (
              <p className="text-sm text-slate-500 rounded-2xl border border-dashed border-surface-border p-4">No table is waiting for its bill.</p>
            ) : (
              <ul className="space-y-2">
                {waiting.map((t) => (
                  <li key={t.table_id}>
                    <button
                      type="button"
                      onClick={() => setSelected(t)}
                      className="w-full text-left rounded-2xl bg-surface-card border border-amber-500/40 p-3 flex items-center justify-between gap-3 hover:bg-surface-cardHover"
                    >
                      <span className="flex items-center gap-3">
                        <Receipt className="w-4 h-4 text-amber-300" />
                        <span>
                          <span className="block text-sm font-bold text-white">{t.table_name || `Table ${t.table_number}`}</span>
                          <span className="block text-[11px] text-slate-500">asked {minutesSince(t.bill_requested_at)} min ago</span>
                        </span>
                      </span>
                      <span className="text-sm font-extrabold text-white">Rs {Number(t.running_total).toLocaleString("en-PK")}+</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section>
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">All tables (tap an occupied table to open its bill)</h2>
            <FloorBoard tables={tables} onSelect={(t) => t.session_id && setSelected(t)} />
          </section>
        </div>
      )}

      {selected?.session_id && (
        <PaymentDialog
          table={selected}
          onClose={() => setSelected(null)}
          onPaid={async () => {
            await refresh();
          }}
        />
      )}
    </StaffShell>
  );
}

function PaymentDialog({ table, onClose, onPaid }: { table: FloorTable; onClose: () => void; onPaid: () => Promise<void> }) {
  const [bill, setBill] = useState<Bill | null>(null);
  const [method, setMethod] = useState<"cash" | "card">("cash");
  const [received, setReceived] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient
      .get<Bill>(`/billing/sessions/${table.session_id}`)
      .then((r) => setBill(r.data))
      .catch((e) => setError(e.message));
  }, [table.session_id]);

  const total = bill ? Number(bill.total) : 0;
  const cash = Number(received || 0);
  const change = method === "cash" && received ? cash - total : 0;
  const cashTooLow = method === "cash" && received !== "" && cash < total;

  const pay = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.post<Bill>(`/billing/sessions/${table.session_id}/pay`, {
        method,
        amount_received: method === "cash" && received ? received : null,
        expected_total: bill?.total, // refused if the bill changed while this window was open
      });
      setBill(res.data);
      await onPaid();
    } catch (e: any) {
      setError(e.message);
      // Show the current bill so the cashier collects the right amount
      apiClient.get<Bill>(`/billing/sessions/${table.session_id}`).then((r) => setBill(r.data)).catch(() => {});
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex items-end sm:items-center justify-center p-0 sm:p-4" onClick={onClose}>
      <div
        className="w-full sm:max-w-md max-h-[90vh] overflow-y-auto rounded-t-3xl sm:rounded-3xl bg-surface-card border border-surface-border p-5 print:max-h-none"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-base font-extrabold text-white">{table.table_name || `Table ${table.table_number}`} · bill</h2>
          <button type="button" onClick={onClose} className="p-1.5 text-slate-400 hover:text-white" aria-label="Close"><X className="w-4 h-4" /></button>
        </div>

        {!bill ? (
          <div className="py-10 flex justify-center"><Loader2 className="w-5 h-5 animate-spin text-slate-500" /></div>
        ) : (
          <>
            <BillLines bill={bill} />

            {bill.paid ? (
              <div className="mt-4 space-y-3">
                <div className="p-3 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4" /> Paid by {bill.payment_method}. Table is now waiting for cleanup.
                </div>
                <button type="button" onClick={() => window.print()} className="w-full py-2.5 rounded-xl border border-surface-border text-sm text-slate-200 flex items-center justify-center gap-2">
                  <Printer className="w-4 h-4" /> Print receipt
                </button>
              </div>
            ) : (
              <div className="mt-4 space-y-3">
                {bill.orders_in_kitchen > 0 && (
                  <p className="text-xs text-amber-300">{bill.orders_in_kitchen} order(s) are still in the kitchen. You can close the bill once all food is served.</p>
                )}
                <div className="grid grid-cols-2 gap-2">
                  {(["cash", "card"] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setMethod(m)}
                      className={`py-2.5 rounded-xl text-sm font-bold flex items-center justify-center gap-2 border ${
                        method === m ? "bg-brand-500 border-brand-400 text-white" : "border-surface-border text-slate-300"
                      }`}
                    >
                      {m === "cash" ? <Banknote className="w-4 h-4" /> : <CreditCard className="w-4 h-4" />}
                      {m === "cash" ? "Cash" : "Card"}
                    </button>
                  ))}
                </div>
                {method === "cash" && (
                  <div>
                    <label htmlFor="cash-received" className="block text-xs text-slate-400 mb-1">Cash received (leave empty for exact amount)</label>
                    <input
                      id="cash-received"
                      inputMode="decimal"
                      value={received}
                      onChange={(e) => setReceived(e.target.value.replace(/[^\d.]/g, ""))}
                      placeholder={String(total)}
                      className="w-full bg-surface-dark border border-surface-border rounded-xl px-3 py-2.5 text-sm text-white focus:outline-none focus:border-brand-500"
                    />
                    {received !== "" && (
                      <p className={`mt-1 text-xs ${cashTooLow ? "text-rose-400" : "text-emerald-300"}`}>
                        {cashTooLow ? `Short by ${money(bill.currency, total - cash)}` : `Change to return: ${money(bill.currency, change)}`}
                      </p>
                    )}
                  </div>
                )}
                <button
                  type="button"
                  disabled={busy || cashTooLow || bill.orders_in_kitchen > 0}
                  onClick={pay}
                  className="w-full py-3 rounded-2xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white text-sm font-extrabold flex items-center justify-center gap-2"
                >
                  {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
                  Record {method} payment · {money(bill.currency, bill.total)}
                </button>
              </div>
            )}
          </>
        )}
        {error && <p className="mt-3 text-xs text-rose-400">{error}</p>}
      </div>
    </div>
  );
}
