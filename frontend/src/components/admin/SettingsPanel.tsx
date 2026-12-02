"use client";

import React, { useEffect, useState } from "react";
import { Loader2, Save, Settings, Percent, Clock } from "lucide-react";
import apiClient from "@/lib/api";

type Day = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";
interface DayHours {
  open: string;
  close: string;
  closed: boolean;
}
interface RestaurantSettings {
  name: string;
  address?: string | null;
  phone?: string | null;
  currency: string;
  tax_rate: string;
  service_charge_rate: string;
  operating_hours: Record<Day, DayHours>;
}

const DAYS: { key: Day; label: string }[] = [
  { key: "mon", label: "Monday" },
  { key: "tue", label: "Tuesday" },
  { key: "wed", label: "Wednesday" },
  { key: "thu", label: "Thursday" },
  { key: "fri", label: "Friday" },
  { key: "sat", label: "Saturday" },
  { key: "sun", label: "Sunday" },
];

const field =
  "w-full bg-surface-dark border border-surface-border rounded-xl px-3 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-brand-500";

/** Restaurant settings: name and contact, tax and service charge, opening hours. */
export function SettingsPanel() {
  const [form, setForm] = useState<RestaurantSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    apiClient
      .get<RestaurantSettings>("/restaurant/settings")
      .then((r) => setForm(r.data))
      .catch((e) => setMessage({ ok: false, text: e.message }));
  }, []);

  if (!form) {
    return (
      <div className="py-16 flex justify-center">
        {message ? <p className="text-xs text-rose-400">{message.text}</p> : <Loader2 className="w-5 h-5 animate-spin text-slate-500" />}
      </div>
    );
  }

  const set = (patch: Partial<RestaurantSettings>) => {
    setForm({ ...form, ...patch });
    setMessage(null);
  };
  const setDay = (d: Day, patch: Partial<DayHours>) =>
    set({ operating_hours: { ...form.operating_hours, [d]: { ...form.operating_hours[d], ...patch } } });

  const badHours = DAYS.filter(({ key }) => {
    const h = form.operating_hours[key];
    return !h.closed && h.open === h.close;
  });
  const rateOk = (v: string) => v !== "" && Number(v) >= 0 && Number(v) <= 50;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rateOk(form.tax_rate) || !rateOk(form.service_charge_rate)) {
      setMessage({ ok: false, text: "Tax and service charge must be between 0 and 50 percent." });
      return;
    }
    if (badHours.length) {
      setMessage({ ok: false, text: `${badHours[0].label}: opening and closing time cannot be the same.` });
      return;
    }
    setSaving(true);
    try {
      const res = await apiClient.patch<RestaurantSettings>("/restaurant/settings", {
        name: form.name.trim(),
        address: form.address || null,
        phone: form.phone || null,
        tax_rate: form.tax_rate,
        service_charge_rate: form.service_charge_rate,
        operating_hours: form.operating_hours,
      });
      setForm(res.data);
      setMessage({ ok: true, text: "Settings saved. New bills use these rates straight away." });
    } catch (err: any) {
      setMessage({ ok: false, text: err.message });
    } finally {
      setSaving(false);
    }
  };

  const example = 1000;
  const sc = (example * Number(form.service_charge_rate || 0)) / 100;
  const tx = (example * Number(form.tax_rate || 0)) / 100;

  return (
    <form onSubmit={save} className="space-y-6">
      <div>
        <h2 className="text-lg font-bold text-white flex items-center gap-2">
          <Settings className="w-5 h-5 text-brand-400" /> Restaurant settings
        </h2>
        <p className="text-xs text-slate-400">Applied to every new bill and shown to staff.</p>
      </div>

      <section className="glass-panel p-5 rounded-2xl border border-surface-border grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="sm:col-span-2">
          <label htmlFor="rs-name" className="block text-xs font-medium text-slate-300 mb-1">Restaurant name</label>
          <input id="rs-name" required minLength={2} value={form.name} onChange={(e) => set({ name: e.target.value })} className={field} />
        </div>
        <div>
          <label htmlFor="rs-phone" className="block text-xs font-medium text-slate-300 mb-1">Phone</label>
          <input id="rs-phone" value={form.phone || ""} onChange={(e) => set({ phone: e.target.value })} className={field} />
        </div>
        <div>
          <label htmlFor="rs-address" className="block text-xs font-medium text-slate-300 mb-1">Address</label>
          <input id="rs-address" value={form.address || ""} onChange={(e) => set({ address: e.target.value })} className={field} />
        </div>
      </section>

      <section className="glass-panel p-5 rounded-2xl border border-surface-border">
        <h3 className="text-sm font-bold text-white mb-3 flex items-center gap-2"><Percent className="w-4 h-4 text-brand-400" /> Tax and service charge</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {([
            ["tax_rate", "Sales tax (%)"],
            ["service_charge_rate", "Service charge (%)"],
          ] as const).map(([key, label]) => (
            <div key={key}>
              <label htmlFor={`rs-${key}`} className="block text-xs font-medium text-slate-300 mb-1">{label}</label>
              <input
                id={`rs-${key}`}
                inputMode="decimal"
                value={form[key]}
                onChange={(e) => set({ [key]: e.target.value.replace(/[^\d.]/g, "") } as Partial<RestaurantSettings>)}
                className={`${field} ${rateOk(form[key]) ? "" : "border-rose-500"}`}
              />
            </div>
          ))}
        </div>
        <p className="mt-3 text-[11px] text-slate-500">
          Example: a {form.currency} {example.toLocaleString()} order is billed {form.currency}{" "}
          {(example + sc + tx).toLocaleString("en-PK", { maximumFractionDigits: 2 })} ({sc.toLocaleString()} service + {tx.toLocaleString()} tax).
        </p>
      </section>

      <section className="glass-panel p-5 rounded-2xl border border-surface-border">
        <h3 className="text-sm font-bold text-white mb-3 flex items-center gap-2"><Clock className="w-4 h-4 text-brand-400" /> Opening hours</h3>
        <div className="space-y-2">
          {DAYS.map(({ key, label }) => {
            const h = form.operating_hours[key];
            return (
              <div key={key} className="grid grid-cols-[90px_1fr] sm:grid-cols-[110px_auto_auto_auto] items-center gap-2 text-xs">
                <span className="text-slate-300 font-semibold">{label}</span>
                <label className="flex items-center gap-1.5 text-slate-400 sm:order-last">
                  <input type="checkbox" checked={h.closed} onChange={(e) => setDay(key, { closed: e.target.checked })} />
                  Closed
                </label>
                {!h.closed && (
                  <>
                    <input type="time" aria-label={`${label} opens`} value={h.open} onChange={(e) => setDay(key, { open: e.target.value })} className={`${field} col-start-2 sm:col-start-auto`} />
                    <input type="time" aria-label={`${label} closes`} value={h.close} onChange={(e) => setDay(key, { close: e.target.value })} className={`${field} col-start-2 sm:col-start-auto`} />
                  </>
                )}
              </div>
            );
          })}
        </div>
        <p className="mt-2 text-[11px] text-slate-500">A closing time earlier than the opening time means the restaurant closes after midnight.</p>
      </section>

      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={saving}
          className="px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 disabled:opacity-50 text-white text-xs font-bold flex items-center gap-1.5"
        >
          {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />} Save settings
        </button>
        {message && <p className={`text-xs ${message.ok ? "text-emerald-300" : "text-rose-400"}`}>{message.text}</p>}
      </div>
    </form>
  );
}
