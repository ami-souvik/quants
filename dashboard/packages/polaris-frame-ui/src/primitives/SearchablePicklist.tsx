"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";

export interface PicklistItem {
  value: string;
  label: string;
  colorHex?: string;
  meta?: string;
}

export interface SearchablePicklistProps {
  items: PicklistItem[];
  selectedValues: string[];
  onChange: (nextValues: string[]) => void;
  multiple?: boolean;
  placeholder?: string;
  searchPlaceholder?: string;
  emptyText?: string;
  sectionLabel?: string;
  onCreateNew?: (query: string) => void;
  createNewLabel?: (query: string) => string;
  className?: string;
}

export function SearchablePicklist({
  items,
  selectedValues,
  onChange,
  multiple = true,
  placeholder = "Select...",
  searchPlaceholder = "Search...",
  emptyText = "No matching items",
  sectionLabel,
  onCreateNew,
  createNewLabel = (q) => `Add "${q}"`,
  className = "",
}: SearchablePicklistProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function handleOutside(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [open]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.value.toLowerCase().includes(q)
    );
  }, [items, query]);

  const selectedSet = useMemo(() => new Set(selectedValues), [selectedValues]);
  const itemByValue = useMemo(
    () => new Map(items.map((item) => [item.value, item])),
    [items]
  );

  function toggleValue(val: string) {
    if (multiple) {
      if (selectedSet.has(val)) {
        onChange(selectedValues.filter((v) => v !== val));
      } else {
        onChange([...selectedValues, val]);
      }
    } else {
      onChange([val]);
      setOpen(false);
    }
  }

  return (
    <div ref={rootRef} className={`relative ${className}`.trim()}>
      <div
        className={`flex min-h-9 cursor-pointer items-center rounded-lg border bg-white px-2.5 py-1 transition-[border-color,box-shadow] duration-150 ${
          open
            ? "border-[#005bd3] shadow-[0_0_0_2px_rgba(0,91,211,0.16)]"
            : "border-black/15"
        }`}
        onClick={() => setOpen((prev) => !prev)}
        role="combobox"
        aria-expanded={open}
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            setOpen((prev) => !prev);
          }
        }}
      >
        {selectedValues.length === 0 ? (
          <span className="text-[13px] text-[#8a8a8a]">{placeholder}</span>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {selectedValues.map((val) => {
              const item = itemByValue.get(val);
              return (
                <span
                  key={val}
                  className="inline-flex items-center gap-1 rounded-full bg-[#d6f2ff] px-2 py-0.5 text-xs font-medium text-[#0d5c82]"
                >
                  {item?.colorHex ? (
                    <span
                      className="inline-block h-2.5 w-2.5 rounded-[3px] border border-black/15"
                      style={{ backgroundColor: item.colorHex }}
                    />
                  ) : null}
                  <span>{item?.label ?? val}</span>
                  <button
                    type="button"
                    className="cursor-pointer border-0 bg-transparent px-0.5 text-sm leading-none text-inherit"
                    aria-label={`Remove ${item?.label ?? val}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onChange(selectedValues.filter((v) => v !== val));
                    }}
                  >
                    ×
                  </button>
                </span>
              );
            })}
          </div>
        )}
      </div>

      {open ? (
        <div className="absolute top-[calc(100%+6px)] right-0 left-0 z-40 rounded-xl bg-white p-2 shadow-[0_10px_28px_rgba(0,0,0,0.14),0_0_0_1px_rgba(0,0,0,0.08)]">
          <div className="mb-1.5">
            <input
              type="text"
              className="h-[34px] w-full rounded-lg border border-black/15 bg-white px-2.5 text-[13px] text-[#101010] outline-none focus:border-[#005bd3] focus:shadow-[0_0_0_2px_rgba(0,91,211,0.16)]"
              placeholder={searchPlaceholder}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              autoFocus
            />
          </div>
          {sectionLabel ? (
            <div className="px-2 py-1 text-xs font-medium text-[#616161]">
              {sectionLabel}
            </div>
          ) : null}
          <div className="flex max-h-[220px] flex-col gap-0.5 overflow-y-auto">
            {filtered.length === 0 ? (
              <div className="px-2 py-3 text-center text-xs text-[#616161]">
                {emptyText}
              </div>
            ) : (
              filtered.map((item) => {
                const checked = selectedSet.has(item.value);
                return (
                  <button
                    key={item.value}
                    type="button"
                    className={`flex w-full cursor-pointer items-center gap-2 rounded-lg border-0 px-2 py-[7px] text-left text-[13px] text-[#101010] hover:bg-[#f7f7f7] ${
                      checked ? "bg-[#f7f7f7]" : "bg-transparent"
                    }`}
                    onClick={() => toggleValue(item.value)}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      readOnly
                      tabIndex={-1}
                      className="h-[15px] w-[15px] cursor-pointer accent-[#1a1a1a]"
                    />
                    {item.colorHex ? (
                      <span
                        className="inline-block h-4 w-4 rounded border border-black/15"
                        style={{ backgroundColor: item.colorHex }}
                      />
                    ) : null}
                    <span className="flex-1">{item.label}</span>
                    {item.meta ? (
                      <span className="text-xs text-[#616161]">
                        {item.meta}
                      </span>
                    ) : null}
                  </button>
                );
              })
            )}
          </div>
          {onCreateNew ? (
            <button
              type="button"
              className="mt-1.5 w-full cursor-pointer border-0 border-t border-black/8 bg-transparent p-2 text-left text-[13px] font-medium text-[#101010]"
              onClick={() => {
                onCreateNew(query.trim());
                setQuery("");
              }}
            >
              + {query.trim() ? createNewLabel(query.trim()) : "Add new entry"}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
