"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2, Plus, Trash2, SlidersHorizontal } from "lucide-react";
import apiClient from "@/lib/api";
import type { ModifierGroup } from "@/types/menu";

const input =
  "bg-surface-dark border border-surface-border rounded-lg px-2.5 py-1.5 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-brand-500";

// Enter inside these fields must not submit the surrounding dish form
const noSubmit = (e: React.KeyboardEvent) => {
  if (e.key === "Enter") e.preventDefault();
};

const PRESETS = [
  { name: "Spice level", type: "single", required: true, options: [["Mild", "0"], ["Medium", "0"], ["Hot", "0"]] },
  { name: "Size", type: "single", required: true, options: [["Regular", "0"], ["Large", "250"]] },
  { name: "Add-ons", type: "multiple", required: false, options: [["Extra cheese", "150"]] },
  { name: "Remove ingredients", type: "multiple", required: false, options: [["No onions", "0"], ["No mayo", "0"]] },
] as const;

/** Manager builds a dish's choices: spice level, size, add-ons, ingredient removal. Changes reach open menus live. */
export function ModifierEditor({ restaurantId, itemId }: { restaurantId: string; itemId: string }) {
  const [groups, setGroups] = useState<ModifierGroup[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [newGroup, setNewGroup] = useState({ name: "", type: "single", required: false, max: "3" });
  const [newOption, setNewOption] = useState<Record<string, { name: string; price: string }>>({});

  const load = useCallback(async () => {
    try {
      const res = await apiClient.get<{ modifier_groups: ModifierGroup[] }>(`/restaurants/${restaurantId}/menu/items/${itemId}`);
      setGroups(res.data.modifier_groups || []);
    } catch (e: any) {
      setError(e.message);
    }
  }, [restaurantId, itemId]);

  useEffect(() => {
    load();
  }, [load]);

  const run = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  const addGroup = (preset?: (typeof PRESETS)[number]) =>
    run("group", async () => {
      const g = preset ?? { name: newGroup.name.trim(), type: newGroup.type, required: newGroup.required, options: [] as const };
      if (!g.name) throw new Error("Give the choice group a name, e.g. Spice level.");
      const res = await apiClient.post<ModifierGroup>(`/menu/items/${itemId}/modifier-groups`, {
        name: g.name,
        selection_type: g.type,
        is_required: g.required,
        max_selections: g.type === "single" ? 1 : Math.max(1, Number(newGroup.max) || 1),
      });
      for (const [name, price] of g.options) {
        await apiClient.post(`/menu/modifier-groups/${res.data.id}/options`, { name, price_delta: price });
      }
      setNewGroup({ name: "", type: "single", required: false, max: "3" });
    });

  const addOption = (groupId: string) =>
    run(`opt-${groupId}`, async () => {
      const o = newOption[groupId] || { name: "", price: "0" };
      if (!o.name.trim()) throw new Error("Give the choice a name, e.g. Extra cheese.");
      await apiClient.post(`/menu/modifier-groups/${groupId}/options`, { name: o.name.trim(), price_delta: o.price || "0" });
      setNewOption({ ...newOption, [groupId]: { name: "", price: "0" } });
    });

  return (
    <section className="pt-4 border-t border-surface-border space-y-3">
      <div>
        <h4 className="text-sm font-bold text-white flex items-center gap-2">
          <SlidersHorizontal className="w-4 h-4 text-brand-400" /> Customer choices
        </h4>
        <p className="text-[11px] text-slate-400">Spice level, size, add-ons and things to leave out. Price change can be + or − (Rs). Saved straight away.</p>
      </div>

      {groups === null ? (
        <Loader2 className="w-4 h-4 animate-spin text-slate-500" />
      ) : (
        <>
          {groups.length === 0 && (
            <div className="flex flex-wrap gap-1.5">
              <span className="text-[11px] text-slate-500 w-full">Quick start:</span>
              {PRESETS.map((p) => (
                <button key={p.name} type="button" disabled={busy !== null} onClick={() => addGroup(p)}
                  className="px-2.5 py-1 rounded-lg border border-surface-border text-[11px] text-slate-300 hover:text-white hover:border-brand-500/50 disabled:opacity-50">
                  + {p.name}
                </button>
              ))}
            </div>
          )}

          {groups.map((g) => (
            <div key={g.id} className="rounded-xl border border-surface-border bg-surface-dark/60 p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-bold text-white">
                  {g.name}{" "}
                  <span className="font-normal text-slate-400">
                    · {g.selection_type === "single" ? "pick one" : `pick up to ${g.max_selections}`} · {g.is_required ? "required" : "optional"}
                  </span>
                </p>
                <div className="flex items-center gap-1.5">
                  <button type="button" disabled={busy !== null}
                    onClick={() => run(`req-${g.id}`, () => apiClient.patch(`/menu/modifier-groups/${g.id}`, { is_required: !g.is_required }))}
                    className="px-2 py-1 rounded-lg border border-surface-border text-[11px] text-slate-300 hover:text-white disabled:opacity-50">
                    Make {g.is_required ? "optional" : "required"}
                  </button>
                  <button type="button" disabled={busy !== null} aria-label={`Delete ${g.name}`}
                    onClick={() => run(`del-${g.id}`, () => apiClient.delete(`/menu/modifier-groups/${g.id}`))}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 disabled:opacity-50">
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              <ul className="space-y-1">
                {g.options.map((o) => (
                  <OptionRow key={o.id} option={o} disabled={busy !== null} onSave={(patch) => run(`o-${o.id}`, () => apiClient.patch(`/menu/modifier-options/${o.id}`, patch))}
                    onDelete={() => run(`od-${o.id}`, () => apiClient.delete(`/menu/modifier-options/${o.id}`))} />
                ))}
              </ul>

              <div className="flex gap-1.5">
                <input placeholder="New choice, e.g. Extra cheese" aria-label={`New choice for ${g.name}`} className={`${input} flex-1 min-w-0`} onKeyDown={noSubmit}
                  value={newOption[g.id]?.name ?? ""} onChange={(e) => setNewOption({ ...newOption, [g.id]: { price: newOption[g.id]?.price ?? "0", name: e.target.value } })} />
                <input aria-label="Price change" inputMode="decimal" className={`${input} w-20`} onKeyDown={noSubmit}
                  value={newOption[g.id]?.price ?? "0"} onChange={(e) => setNewOption({ ...newOption, [g.id]: { name: newOption[g.id]?.name ?? "", price: e.target.value.replace(/[^\d.-]/g, "") } })} />
                <button type="button" disabled={busy !== null} onClick={() => addOption(g.id)}
                  className="px-2.5 rounded-lg bg-brand-500 text-white text-[11px] font-bold disabled:opacity-50 flex items-center gap-1">
                  {busy === `opt-${g.id}` ? <Loader2 className="w-3 h-3 animate-spin" /> : <Plus className="w-3 h-3" />} Add
                </button>
              </div>
              {g.is_required && g.options.length === 0 && (
                <p className="text-[11px] text-amber-300">Add at least one choice, or customers cannot order this dish.</p>
              )}
            </div>
          ))}

          <div className="rounded-xl border border-dashed border-surface-border p-3 grid grid-cols-2 sm:grid-cols-[1fr_auto_auto_auto] gap-2 items-center">
            <input placeholder="New group, e.g. Sauce" aria-label="New choice group name" className={`${input} col-span-2 sm:col-span-1`} onKeyDown={noSubmit}
              value={newGroup.name} onChange={(e) => setNewGroup({ ...newGroup, name: e.target.value })} />
            <select aria-label="How many can be picked" className={input} value={newGroup.type} onChange={(e) => setNewGroup({ ...newGroup, type: e.target.value })}>
              <option value="single">Pick one</option>
              <option value="multiple">Pick several</option>
            </select>
            <label className="flex items-center gap-1 text-[11px] text-slate-300">
              <input type="checkbox" checked={newGroup.required} onChange={(e) => setNewGroup({ ...newGroup, required: e.target.checked })} /> Required
            </label>
            <button type="button" disabled={busy !== null} onClick={() => addGroup()}
              className="px-3 py-1.5 rounded-lg border border-brand-500/50 text-brand-300 text-[11px] font-bold disabled:opacity-50 flex items-center justify-center gap-1">
              {busy === "group" ? <Loader2 className="w-3 h-3 animate-spin" /> : <Plus className="w-3 h-3" />} Add group
            </button>
          </div>
        </>
      )}
      {error && <p className="text-[11px] text-rose-400">{error}</p>}
    </section>
  );
}

function OptionRow({
  option,
  disabled,
  onSave,
  onDelete,
}: {
  option: ModifierGroup["options"][number];
  disabled: boolean;
  onSave: (patch: Record<string, unknown>) => void;
  onDelete: () => void;
}) {
  const [price, setPrice] = useState(String(Number(option.price_delta)));
  const changed = Number(price || 0) !== Number(option.price_delta);
  return (
    <li className="flex items-center gap-1.5 text-xs">
      <span className={`flex-1 min-w-0 truncate ${option.is_available ? "text-slate-200" : "text-slate-500 line-through"}`}>{option.name}</span>
      <input aria-label={`Price change for ${option.name}`} inputMode="decimal" className={`${input} w-20`} onKeyDown={noSubmit}
        value={price} onChange={(e) => setPrice(e.target.value.replace(/[^\d.-]/g, ""))} />
      {changed && (
        <button type="button" disabled={disabled} onClick={() => onSave({ price_delta: price || "0" })}
          className="px-2 py-1 rounded-lg bg-brand-500 text-white text-[11px] font-bold disabled:opacity-50">Save</button>
      )}
      <button type="button" disabled={disabled} onClick={() => onSave({ is_available: !option.is_available })}
        className={`px-2 py-1 rounded-lg border text-[11px] disabled:opacity-50 ${option.is_available ? "border-surface-border text-slate-300" : "border-emerald-500/40 text-emerald-300"}`}>
        {option.is_available ? "Sold out" : "Back on"}
      </button>
      <button type="button" disabled={disabled} aria-label={`Delete ${option.name}`} onClick={onDelete} className="p-1 text-slate-400 hover:text-rose-400 disabled:opacity-50">
        <Trash2 className="w-3.5 h-3.5" />
      </button>
    </li>
  );
}
