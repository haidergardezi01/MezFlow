"use client";

import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { BellRing, X, Loader2, GlassWater, UserRound, HelpCircle, CheckCircle2 } from "lucide-react";
import apiClient from "@/lib/api";
import { askNotificationPermission, browserNotify } from "@/lib/browserNotify";

interface ServiceRequest {
  id: string;
  kind: "waiter" | "water" | "other";
  label: string;
  note?: string | null;
  status: "open" | "acknowledged" | "done";
  created_at: string;
  acknowledged_by?: string | null;
}

const OPTIONS = [
  { kind: "waiter", en: "Call a waiter", ur: "ویٹر بلائیں", icon: UserRound },
  { kind: "water", en: "Water refill", ur: "پانی", icon: GlassWater },
  { kind: "other", en: "Something else", ur: "کچھ اور", icon: HelpCircle },
] as const;

/** Diner help button: call a waiter, ask for water or other help, and see when staff respond. */
export function ServiceRequestButton({ sessionId, dinerId, isUrdu = false }: { sessionId?: string; dinerId?: string; isUrdu?: boolean }) {
  const [open, setOpen] = useState(false);
  const [requests, setRequests] = useState<ServiceRequest[]>([]);
  const [note, setNote] = useState("");
  const [showNote, setShowNote] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!sessionId || !dinerId) return;
    try {
      const res = await apiClient.get<ServiceRequest[]>(`/sessions/${sessionId}/service-requests`, {
        headers: { "X-Diner-ID": dinerId },
      });
      setRequests((prev) => {
        // Tell the diner when staff pick up a request (also as a system notification if allowed)
        res.data.forEach((r) => {
          const before = prev.find((p) => p.id === r.id);
          if (before && before.status === "open" && r.status !== "open") {
            browserNotify("Staff are on the way", `${r.label}: ${r.acknowledged_by || "A waiter"} is coming to your table.`, r.id);
          }
        });
        return res.data;
      });
    } catch {
      // keep last known state
    }
  }, [sessionId, dinerId]);

  const active = requests.filter((r) => r.status !== "done");

  useEffect(() => {
    load();
    if (!active.length && !open) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [load, active.length, open]);

  if (!sessionId || !dinerId) return null;

  const send = async (kind: string) => {
    if (kind === "other" && !showNote) {
      setShowNote(true);
      return;
    }
    setBusy(kind);
    setError(null);
    askNotificationPermission(); // asked on this tap so we can tell them when staff respond
    try {
      await apiClient.post(
        `/sessions/${sessionId}/service-requests`,
        { kind, note: kind === "other" ? note.trim() || null : null },
        { headers: { "X-Diner-ID": dinerId } }
      );
      setNote("");
      setShowNote(false);
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={isUrdu ? "مدد" : "Call staff"}
        className={`relative px-2.5 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1 border ${
          active.length ? "bg-sky-500/15 border-sky-500/30 text-sky-300" : "glass-panel border-surface-border text-slate-300 hover:text-white"
        }`}
      >
        <BellRing className="w-3.5 h-3.5" />
        <span className="hidden sm:inline">{isUrdu ? "مدد" : "Help"}</span>
        {active.length > 0 && <span className="w-1.5 h-1.5 rounded-full bg-sky-400 animate-pulse" />}
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div className="fixed inset-0 z-50 bg-black/60 flex items-end sm:items-center justify-center" onClick={() => setOpen(false)}>
            <div
              dir={isUrdu ? "rtl" : "ltr"}
              className="w-full sm:max-w-sm rounded-t-3xl sm:rounded-3xl bg-surface-dark border border-surface-border p-5"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-base font-extrabold text-white">{isUrdu ? "عملے کو بلائیں" : "Need something?"}</h2>
                <button type="button" onClick={() => setOpen(false)} className="p-1.5 text-slate-400 hover:text-white" aria-label="Close">
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="grid grid-cols-3 gap-2">
                {OPTIONS.map((o) => {
                  const Icon = o.icon;
                  const pending = active.find((r) => r.kind === o.kind);
                  return (
                    <button
                      key={o.kind}
                      type="button"
                      disabled={busy !== null || Boolean(pending)}
                      onClick={() => send(o.kind)}
                      className="p-3 rounded-2xl border border-surface-border bg-surface-card text-slate-200 disabled:opacity-50 flex flex-col items-center gap-1.5 text-[11px] font-semibold hover:border-brand-500/50"
                    >
                      {busy === o.kind ? <Loader2 className="w-5 h-5 animate-spin" /> : <Icon className="w-5 h-5 text-brand-400" />}
                      {isUrdu ? o.ur : o.en}
                    </button>
                  );
                })}
              </div>

              {showNote && (
                <div className="mt-3 flex gap-2">
                  <input
                    value={note}
                    maxLength={200}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder={isUrdu ? "کیا چاہیے؟" : "What do you need? (e.g. high chair)"}
                    aria-label="What do you need"
                    className="flex-1 bg-surface-card border border-surface-border rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                  />
                  <button
                    type="button"
                    onClick={() => send("other")}
                    disabled={busy !== null}
                    className="px-3 rounded-xl bg-brand-500 text-white text-xs font-bold disabled:opacity-50"
                  >
                    {isUrdu ? "بھیجیں" : "Send"}
                  </button>
                </div>
              )}

              {active.length > 0 && (
                <ul className="mt-4 space-y-2">
                  {active.map((r) => (
                    <li key={r.id} className="p-2.5 rounded-xl bg-surface-card border border-surface-border text-xs flex items-center gap-2">
                      {r.status === "open" ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-300" />
                      ) : (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300" />
                      )}
                      <span className="text-slate-200">
                        {r.label}
                        {r.note ? ` · ${r.note}` : ""}:{" "}
                        <span className={r.status === "open" ? "text-sky-300" : "text-emerald-300"}>
                          {r.status === "open"
                            ? isUrdu ? "بھیج دیا" : "sent, waiting for staff"
                            : `${r.acknowledged_by || (isUrdu ? "ویٹر" : "A waiter")} ${isUrdu ? "آ رہے ہیں" : "is on the way"}`}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {error && <p className="mt-3 text-xs text-rose-400">{error}</p>}
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
