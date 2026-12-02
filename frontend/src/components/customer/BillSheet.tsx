"use client";

import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Receipt, X, Loader2, CheckCircle2, BellRing } from "lucide-react";
import apiClient from "@/lib/api";

export interface Bill {
  session_id: string;
  table_number: number;
  table_name?: string | null;
  restaurant_name: string;
  currency: string;
  status: string;
  lines: {
    order_number: string;
    item_name: string;
    quantity: number;
    unit_price: string;
    total_price: string;
    options: string[];
  }[];
  subtotal: string;
  service_charge_rate: string;
  service_charge: string;
  tax_rate: string;
  tax_amount: string;
  total: string;
  orders_in_kitchen: number;
  bill_requested_at?: string | null;
  paid: boolean;
  payment_method?: string | null;
  paid_at?: string | null;
}

export const money = (currency: string, v: string | number) =>
  `${currency === "PKR" ? "Rs" : currency} ${Number(v).toLocaleString("en-PK", { maximumFractionDigits: 2 })}`;

export function BillLines({ bill }: { bill: Bill }) {
  return (
    <div className="space-y-3">
      <ul className="divide-y divide-surface-border">
        {bill.lines.map((l, i) => (
          <li key={i} className="py-2 flex justify-between gap-3 text-xs">
            <div>
              <p className="text-white font-semibold">
                {l.quantity} × {l.item_name}
              </p>
              {l.options.length > 0 && <p className="text-slate-500">{l.options.join(", ")}</p>}
              <p className="text-[10px] text-slate-600">{l.order_number}</p>
            </div>
            <span className="text-slate-200 font-semibold whitespace-nowrap">{money(bill.currency, l.total_price)}</span>
          </li>
        ))}
      </ul>
      <dl className="text-xs space-y-1 border-t border-surface-border pt-3">
        <div className="flex justify-between text-slate-400">
          <dt>Subtotal</dt>
          <dd>{money(bill.currency, bill.subtotal)}</dd>
        </div>
        {Number(bill.service_charge_rate) > 0 && (
          <div className="flex justify-between text-slate-400">
            <dt>Service charge ({Number(bill.service_charge_rate)}%)</dt>
            <dd>{money(bill.currency, bill.service_charge)}</dd>
          </div>
        )}
        {Number(bill.tax_rate) > 0 && (
          <div className="flex justify-between text-slate-400">
            <dt>Tax ({Number(bill.tax_rate)}%)</dt>
            <dd>{money(bill.currency, bill.tax_amount)}</dd>
          </div>
        )}
        <div className="flex justify-between text-white font-extrabold text-sm pt-1">
          <dt>Total</dt>
          <dd>{money(bill.currency, bill.total)}</dd>
        </div>
      </dl>
    </div>
  );
}

interface BillSheetProps {
  sessionId?: string;
  dinerId?: string;
  isUrdu?: boolean;
}

/** Customer bill: see the running bill, ask for it, and see when the cashier has closed it. */
export function BillSheet({ sessionId, dinerId, isUrdu = false }: BillSheetProps) {
  const [open, setOpen] = useState(false);
  const [bill, setBill] = useState<Bill | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!sessionId || !dinerId) return;
    try {
      const res = await apiClient.get<Bill>(`/sessions/${sessionId}/bill`, { headers: { "X-Diner-ID": dinerId } });
      setBill(res.data);
    } catch (e: any) {
      setError(e.message);
    }
  }, [sessionId, dinerId]);

  // Keep the bill fresh while the sheet is open, and in the background once requested (to see "paid")
  useEffect(() => {
    if (!sessionId || !dinerId) return;
    load();
    if (!open && !bill?.bill_requested_at) return;
    if (bill?.paid) return;
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [open, load, sessionId, dinerId, bill?.bill_requested_at, bill?.paid]);

  if (!sessionId || !dinerId) return null;

  const requestBill = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.post<Bill>(`/sessions/${sessionId}/bill-request`, null, {
        headers: { "X-Diner-ID": dinerId },
      });
      setBill(res.data);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const label = bill?.paid
    ? isUrdu ? "ادا ہو گیا" : "Paid"
    : bill?.bill_requested_at
    ? isUrdu ? "بل آ رہا ہے" : "Bill requested"
    : isUrdu ? "بل" : "Bill";

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={`px-2.5 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1 border transition-colors ${
          bill?.paid
            ? "bg-emerald-500/15 border-emerald-500/30 text-emerald-300"
            : bill?.bill_requested_at
            ? "bg-amber-500/15 border-amber-500/30 text-amber-300"
            : "glass-panel border-surface-border text-slate-300 hover:text-white"
        }`}
      >
        <Receipt className="w-3.5 h-3.5" />
        <span>{label}</span>
      </button>

      {open && typeof document !== "undefined" && createPortal(
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 p-0 sm:p-4" onClick={() => setOpen(false)}>
          <div
            dir={isUrdu ? "rtl" : "ltr"}
            className="w-full sm:max-w-md max-h-[85vh] overflow-y-auto rounded-t-3xl sm:rounded-3xl bg-surface-dark border border-surface-border p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-base font-extrabold text-white flex items-center gap-2">
                <Receipt className="w-4 h-4 text-brand-400" />
                {isUrdu ? "آپ کا بل" : "Your bill"}
              </h2>
              <button type="button" onClick={() => setOpen(false)} className="p-1.5 rounded-lg text-slate-400 hover:text-white" aria-label="Close">
                <X className="w-4 h-4" />
              </button>
            </div>

            {!bill ? (
              <div className="py-10 flex justify-center">
                <Loader2 className="w-5 h-5 animate-spin text-slate-500" />
              </div>
            ) : bill.lines.length === 0 ? (
              <p className="text-sm text-slate-400 py-6 text-center">
                {isUrdu ? "ابھی کوئی آرڈر نہیں ہوا۔" : "No orders yet. Your bill will appear here after you order."}
              </p>
            ) : (
              <>
                <BillLines bill={bill} />

                {bill.paid ? (
                  <div className="mt-4 p-3 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    <span>
                      {isUrdu ? "ادائیگی ہو گئی۔ شکریہ!" : `Paid by ${bill.payment_method}. Thank you for dining with us!`}
                    </span>
                  </div>
                ) : bill.bill_requested_at ? (
                  <div className="mt-4 p-3 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-amber-200 text-xs flex items-center gap-2">
                    <BellRing className="w-4 h-4 shrink-0" />
                    <span>
                      {isUrdu
                        ? "بل مانگ لیا گیا ہے۔ کیشیئر جلد آئیں گے۔"
                        : "Bill requested. A staff member will bring it to your table; pay by cash or card."}
                    </span>
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={requestBill}
                    className="mt-4 w-full py-3 rounded-2xl bg-brand-500 hover:bg-brand-600 disabled:opacity-50 text-white text-sm font-bold flex items-center justify-center gap-2"
                  >
                    {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <BellRing className="w-4 h-4" />}
                    {isUrdu ? "بل منگوائیں" : "Ask for the bill"}
                  </button>
                )}
                {bill.orders_in_kitchen > 0 && !bill.paid && (
                  <p className="mt-2 text-[11px] text-slate-500">
                    {bill.orders_in_kitchen} order(s) still being prepared.
                  </p>
                )}
              </>
            )}
            {error && <p className="mt-3 text-xs text-rose-400">{error}</p>}
          </div>
        </div>,
        document.body
      )}
    </>
  );
}
