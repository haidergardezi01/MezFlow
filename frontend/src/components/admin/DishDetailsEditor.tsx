"use client";

import React from "react";
import { Sparkles } from "lucide-react";
import type { StructuredAttributes } from "@/types/menu";

export type DishDetails = {
  ingredients: string;
  flavor: string;
  texture: string;
  heat_level: string;
  portion_size: string;
  shared: string[];
};

const KEYS: { key: keyof Omit<DishDetails, "shared">; label: string; placeholder: string }[] = [
  { key: "ingredients", label: "Ingredients", placeholder: "chicken, tomato, green chilli, ginger" },
  { key: "flavor", label: "Flavour", placeholder: "smoky and tangy" },
  { key: "texture", label: "Texture", placeholder: "tender, thick gravy" },
  { key: "heat_level", label: "Spice level", placeholder: "" },
  { key: "portion_size", label: "Portion", placeholder: "serves 2" },
];

export const emptyDishDetails = (): DishDetails => ({
  ingredients: "", flavor: "", texture: "", heat_level: "", portion_size: "",
  shared: ["ingredients", "flavor", "texture", "heat_level", "portion_size"],
});

export function detailsFromItem(a?: StructuredAttributes | null): DishDetails {
  if (!a) return emptyDishDetails();
  return {
    ingredients: (a.ingredients || []).join(", "),
    flavor: a.flavor || "",
    texture: a.texture || "",
    heat_level: a.heat_level || "",
    portion_size: a.portion_size || "",
    shared: a.shared ?? emptyDishDetails().shared,
  };
}

/** What the API stores; empty fields are left out so they are never shared. */
export function detailsToPayload(d: DishDetails) {
  const ingredients = d.ingredients.split(",").map((s) => s.trim()).filter(Boolean);
  const out: Record<string, unknown> = { shared: d.shared };
  if (ingredients.length) out.ingredients = ingredients;
  for (const k of ["flavor", "texture", "heat_level", "portion_size"] as const) if (d[k].trim()) out[k] = d[k].trim();
  return out;
}

const field =
  "w-full bg-surface-dark border border-surface-border rounded-xl px-3 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-brand-500";

/** Manager enters dish facts for "Explain this dish" and ticks which ones customers may see. */
export function DishDetailsEditor({ value, onChange }: { value: DishDetails; onChange: (v: DishDetails) => void }) {
  const toggle = (k: string) =>
    onChange({ ...value, shared: value.shared.includes(k) ? value.shared.filter((s) => s !== k) : [...value.shared, k] });

  return (
    <section className="pt-4 border-t border-surface-border space-y-2.5">
      <div>
        <h4 className="text-sm font-bold text-white flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-brand-400" /> Dish details for &quot;Explain this dish&quot;
        </h4>
        <p className="text-[11px] text-slate-400">
          Customers can tap &quot;Explain this dish&quot; (English or Urdu). Only the details you tick under Share are used; nothing else is said about the dish.
        </p>
      </div>
      {KEYS.map(({ key, label, placeholder }) => (
        <div key={key} className="grid grid-cols-[1fr_auto] gap-2 items-end">
          <div>
            <label htmlFor={`dd-${key}`} className="block text-[11px] text-slate-300 mb-1">{label}</label>
            {key === "heat_level" ? (
              <select id={`dd-${key}`} value={value.heat_level} onChange={(e) => onChange({ ...value, heat_level: e.target.value })} className={field}>
                <option value="">Not set</option>
                <option value="none">None</option>
                <option value="mild">Mild</option>
                <option value="medium">Medium</option>
                <option value="hot">Hot</option>
                <option value="very hot">Very hot</option>
              </select>
            ) : (
              <input id={`dd-${key}`} value={value[key]} maxLength={key === "ingredients" ? 600 : 120} placeholder={placeholder}
                onKeyDown={(e) => e.key === "Enter" && e.preventDefault()}
                onChange={(e) => onChange({ ...value, [key]: e.target.value })} className={field} />
            )}
          </div>
          <label className="flex items-center gap-1 text-[11px] text-slate-300 pb-2 cursor-pointer select-none">
            <input type="checkbox" checked={value.shared.includes(key)} onChange={() => toggle(key)} /> Share
          </label>
        </div>
      ))}
    </section>
  );
}
