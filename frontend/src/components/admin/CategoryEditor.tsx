"use client";

import React, { useState } from "react";
import { Loader2, Save, Trash2 } from "lucide-react";
import apiClient from "@/lib/api";
import type { MenuCategory } from "@/types/menu";

interface CategoryEditorProps {
  category: MenuCategory;
  onSaved: (message: string) => Promise<void> | void;
  onDeleted: (message: string) => Promise<void> | void;
}

/** Rename a category, change its kitchen station (re-routes its dishes), or delete it when empty. */
export function CategoryEditor({ category, onSaved, onDeleted }: CategoryEditorProps) {
  const [name, setName] = useState(category.name);
  const [station, setStation] = useState(category.default_station || "hot_kitchen");
  const [busy, setBusy] = useState<"save" | "delete" | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const changed = name.trim() !== category.name || station !== (category.default_station || "hot_kitchen");

  const save = async () => {
    if (name.trim().length < 2) {
      setError("Category name needs at least 2 characters.");
      return;
    }
    setBusy("save");
    setError(null);
    try {
      await apiClient.patch(`/menu/categories/${category.id}`, { name: name.trim(), default_station: station });
      await onSaved(
        station !== category.default_station
          ? `Saved. All ${category.items.length} dish(es) in "${name.trim()}" now go to the ${station.replace("_", " ")} station.`
          : `Category renamed to "${name.trim()}".`
      );
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  const remove = async () => {
    setBusy("delete");
    setError(null);
    try {
      await apiClient.delete(`/menu/categories/${category.id}`);
      await onDeleted(`Category "${category.name}" deleted.`);
    } catch (e: any) {
      setError(e.message);
      setConfirmDelete(false);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="glass-panel p-3 rounded-2xl border border-surface-border flex flex-wrap items-end gap-2">
      <div className="flex-1 min-w-[160px]">
        <label htmlFor="cat-name" className="block text-[11px] text-slate-400 mb-1">Category name</label>
        <input
          id="cat-name"
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            setError(null);
          }}
          className="w-full bg-surface-dark border border-surface-border rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:border-brand-500"
        />
      </div>
      <div>
        <label htmlFor="cat-station" className="block text-[11px] text-slate-400 mb-1">Kitchen station</label>
        <select
          id="cat-station"
          value={station}
          onChange={(e) => setStation(e.target.value)}
          className="bg-surface-dark border border-surface-border rounded-lg px-2 py-1.5 text-xs text-white focus:outline-none focus:border-brand-500"
        >
          <option value="hot_kitchen">Hot Kitchen</option>
          <option value="grill">Grill</option>
          <option value="fry">Fry</option>
          <option value="beverage">Beverage & Desserts</option>
        </select>
      </div>
      <button
        type="button"
        disabled={!changed || busy !== null}
        onClick={save}
        className="px-3 py-1.5 rounded-lg bg-brand-500 hover:bg-brand-600 disabled:opacity-40 text-white text-xs font-bold flex items-center gap-1"
      >
        {busy === "save" ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />} Save
      </button>
      {confirmDelete ? (
        <span className="flex items-center gap-1.5 text-[11px] text-rose-300">
          Delete &quot;{category.name}&quot;?
          <button type="button" disabled={busy !== null} onClick={remove} className="px-2 py-1 rounded-lg bg-rose-600 text-white font-bold">
            {busy === "delete" ? "Deleting..." : "Yes, delete"}
          </button>
          <button type="button" onClick={() => setConfirmDelete(false)} className="px-2 py-1 rounded-lg border border-surface-border text-slate-300">
            Cancel
          </button>
        </span>
      ) : (
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => setConfirmDelete(true)}
          className="px-3 py-1.5 rounded-lg border border-rose-500/40 text-rose-300 hover:bg-rose-500/10 text-xs font-bold flex items-center gap-1"
        >
          <Trash2 className="w-3.5 h-3.5" /> Delete
        </button>
      )}
      {error && <p className="w-full text-[11px] text-rose-400">{error}</p>}
    </div>
  );
}
