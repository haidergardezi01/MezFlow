"use client";

import React, { useEffect, useState } from "react";
import { Sparkles, Loader2 } from "lucide-react";
import apiClient from "@/lib/api";

interface Explanation {
  text: string;
  source: "ai" | "restaurant";
  fields: string[];
}

/** "Explain this dish" in English or Urdu, built only from details the restaurant chose to share. */
export function ExplainDish({ restaurantId, itemId, language }: { restaurantId: string; itemId: string; language: "en" | "ur" }) {
  const [lang, setLang] = useState<"en" | "ur">(language);
  const [result, setResult] = useState<Explanation | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "none" | "error">("idle");
  const [message, setMessage] = useState<string | null>(null);

  // A different dish (or a reopened pop-up) starts closed again
  useEffect(() => {
    setResult(null);
    setState("idle");
    setLang(language);
  }, [itemId, language]);

  const load = async (l: "en" | "ur") => {
    setLang(l);
    setState("loading");
    try {
      const res = await apiClient.get<Explanation>(`/restaurants/${restaurantId}/menu/items/${itemId}/explain?lang=${l}`);
      setResult(res.data);
      setState("idle");
    } catch (e: any) {
      setResult(null);
      setMessage(e.message);
      setState(/not added|شامل نہیں/.test(e.message || "") ? "none" : "error");
    }
  };

  return (
    <div className="rounded-2xl border border-brand-500/25 bg-brand-500/5 p-3 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => load(lang)}
          disabled={state === "loading"}
          className="text-xs font-bold text-brand-300 hover:text-brand-200 flex items-center gap-1.5 disabled:opacity-60"
        >
          {state === "loading" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
          {lang === "ur" ? "اس ڈش کے بارے میں بتائیں" : "Explain this dish"}
        </button>
        <div className="flex rounded-lg border border-surface-border overflow-hidden text-[11px]" role="group" aria-label="Explanation language">
          {(["en", "ur"] as const).map((l) => (
            <button
              key={l}
              type="button"
              onClick={() => (result || state !== "idle" ? load(l) : setLang(l))}
              className={`px-2 py-0.5 font-semibold ${lang === l ? "bg-brand-500 text-white" : "text-slate-400 hover:text-white"}`}
            >
              {l === "en" ? "English" : "اردو"}
            </button>
          ))}
        </div>
      </div>
      {result && (
        <div dir={lang === "ur" ? "rtl" : "ltr"}>
          <p className="text-xs text-slate-200 leading-relaxed">{result.text}</p>
          <p className="text-[10px] text-slate-500 mt-1">
            {result.source === "ai"
              ? lang === "ur" ? "AI خلاصہ، صرف ریسٹورنٹ کی دی گئی معلومات سے" : "AI summary of the restaurant's own details only"
              : lang === "ur" ? "ریسٹورنٹ کی دی گئی معلومات" : "From the restaurant's own details"}
          </p>
        </div>
      )}
      {state === "none" && <p className="text-[11px] text-slate-400">{message}</p>}
      {state === "error" && <p className="text-[11px] text-rose-400">{message || "Could not load the explanation. Please try again."}</p>}
    </div>
  );
}
