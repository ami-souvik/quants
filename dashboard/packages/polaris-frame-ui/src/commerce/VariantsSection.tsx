"use client";

import { ChangeEvent, useEffect, useRef, useState } from "react";
import { SearchIcon } from "../icons/AdminIcons";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../primitives/Table";

export interface ProductOptionValue {
  label: string;
  colorHex?: string;
}

export interface ProductOption {
  name: string;
  values: ProductOptionValue[];
}

export interface ProductVariantInput {
  id: string;
  title: string;
  optionValues: Record<string, string>;
  priceAed: number;
  inventory: number;
  sku: string;
  image?: string;
}

const RECOMMENDED_OPTIONS = [
  "Color",
  "Size",
  "Fabric",
  "Age group",
  "Care instructions",
  "Clothing features",
  "Size type",
  "Target gender",
];

const DEFAULT_COLOR_ENTRIES: ProductOptionValue[] = [
  { label: "Beige", colorHex: "#DFCE9F" },
  { label: "Black", colorHex: "#000000" },
  { label: "Blue", colorHex: "#0A53CE" },
  { label: "Bronze", colorHex: "#C77A28" },
  { label: "Brown", colorHex: "#854B27" },
  { label: "Clear", colorHex: "#FFFFFF" },
  { label: "Gold", colorHex: "#D49B00" },
  { label: "Gray", colorHex: "#7A7A7A" },
  { label: "Green", colorHex: "#009B3A" },
  { label: "Indigo", colorHex: "#3F4FA8" },
  { label: "White", colorHex: "#FFFFFF" },
];

const DEFAULT_SIZE_ENTRIES: ProductOptionValue[] = [
  { label: "100ml" },
  { label: "200ml" },
  { label: "250ml" },
  { label: "S" },
  { label: "M" },
  { label: "L" },
  { label: "XL" },
];

function getDefaultEntries(optionName: string): ProductOptionValue[] {
  const lower = optionName.trim().toLowerCase();
  if (lower.includes("color") || lower.includes("colour")) {
    return DEFAULT_COLOR_ENTRIES;
  }
  if (lower.includes("size")) {
    return DEFAULT_SIZE_ENTRIES;
  }
  return [];
}

function buildCombinations(
  options: ProductOption[],
  existingVariants: ProductVariantInput[],
  basePrice: number,
  baseSku: string,
  baseInventory: number
): ProductVariantInput[] {
  const validOptions = options.filter((o) => o.name.trim() && o.values.length > 0);
  if (validOptions.length === 0) return [];

  let combos: Record<string, string>[] = [{}];
  for (const opt of validOptions) {
    const next: Record<string, string>[] = [];
    for (const prefix of combos) {
      for (const val of opt.values) {
        next.push({ ...prefix, [opt.name]: val.label });
      }
    }
    combos = next;
  }

  const existingByKey = new Map(existingVariants.map((v) => [v.id, v]));

  return combos.map((optionValues, idx) => {
    const title = validOptions.map((o) => optionValues[o.name]).join(" / ");
    const key = title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/(^-|-$)/g, "");
    const existing =
      existingByKey.get(key) ||
      existingVariants.find((v) => v.title === title);

    return {
      id: key || `var-${idx + 1}`,
      title,
      optionValues,
      priceAed: existing ? existing.priceAed : basePrice,
      inventory: existing ? existing.inventory : baseInventory,
      sku:
        existing?.sku ||
        (baseSku ? `${baseSku}-${idx + 1}` : `VAR-${idx + 1}`),
      image: existing?.image,
    };
  });
}

export interface VariantsSectionProps {
  options: ProductOption[];
  variants: ProductVariantInput[];
  basePrice: number;
  baseSku: string;
  baseInventory: number;
  currencySymbol?: string;
  locationName?: string;
  onUploadImage?: (file: File) => Promise<string | undefined>;
  onChange: (options: ProductOption[], variants: ProductVariantInput[]) => void;
}

export function VariantsSection({
  options,
  variants,
  basePrice,
  baseSku,
  baseInventory,
  currencySymbol = "AED",
  locationName = "Shop location",
  onUploadImage,
  onChange,
}: VariantsSectionProps) {
  const [optionPickerOpen, setOptionPickerOpen] = useState(false);
  const [optionSearch, setOptionSearch] = useState("");
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [valueInput, setValueInput] = useState("");
  const [entriesDropdownOpen, setEntriesDropdownOpen] = useState(false);
  const [variantSearch, setVariantSearch] = useState("");
  const [showVariantSearch, setShowVariantSearch] = useState(false);
  const [uploadingVariantId, setUploadingVariantId] = useState<string | null>(
    null
  );

  const pickerRef = useRef<HTMLDivElement | null>(null);
  const entriesRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const uploadTargetVariantId = useRef<string | null>(null);

  useEffect(() => {
    function onDocMouseDown(e: MouseEvent) {
      if (pickerRef.current && !pickerRef.current.contains(e.target as Node)) {
        setOptionPickerOpen(false);
      }
      if (
        entriesRef.current &&
        !entriesRef.current.contains(e.target as Node)
      ) {
        setEntriesDropdownOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocMouseDown);
    return () => document.removeEventListener("mousedown", onDocMouseDown);
  }, []);

  function commitUpdate(nextOptions: ProductOption[], nextVariants?: ProductVariantInput[]) {
    const syncedVariants =
      nextVariants ??
      buildCombinations(
        nextOptions,
        variants,
        basePrice,
        baseSku,
        baseInventory
      );
    onChange(nextOptions, syncedVariants);
  }

  function handleSelectOptionType(optionName: string) {
    const newOption: ProductOption = { name: optionName, values: [] };
    const nextOptions = [...options, newOption];
    setOptionPickerOpen(false);
    setOptionSearch("");
    setValueInput("");
    setEditingIndex(nextOptions.length - 1);
    commitUpdate(nextOptions);
  }

  function handleDeleteOption(idx: number) {
    const nextOptions = options.filter((_, i) => i !== idx);
    setEditingIndex(null);
    commitUpdate(nextOptions);
  }

  function toggleOptionValue(optIdx: number, entry: ProductOptionValue) {
    const opt = options[optIdx];
    if (!opt) return;
    const exists = opt.values.some(
      (v) => v.label.toLowerCase() === entry.label.toLowerCase()
    );
    const nextValues = exists
      ? opt.values.filter(
          (v) => v.label.toLowerCase() !== entry.label.toLowerCase()
        )
      : [...opt.values, entry];

    const nextOptions = options.map((o, i) =>
      i === optIdx ? { ...o, values: nextValues } : o
    );
    commitUpdate(nextOptions);
  }

  function handleAddCustomValue(optIdx: number) {
    const trimmed = valueInput.trim();
    if (!trimmed) return;
    const opt = options[optIdx];
    if (!opt) return;

    const defaultMatch = getDefaultEntries(opt.name).find(
      (d) => d.label.toLowerCase() === trimmed.toLowerCase()
    );
    const entry: ProductOptionValue = defaultMatch || { label: trimmed };

    if (
      !opt.values.some(
        (v) => v.label.toLowerCase() === entry.label.toLowerCase()
      )
    ) {
      const nextOptions = options.map((o, i) =>
        i === optIdx ? { ...o, values: [...o.values, entry] } : o
      );
      commitUpdate(nextOptions);
    }
    setValueInput("");
  }

  function updateVariantField(
    variantId: string,
    patch: Partial<ProductVariantInput>
  ) {
    const nextVariants = variants.map((v) =>
      v.id === variantId ? { ...v, ...patch } : v
    );
    onChange(options, nextVariants);
  }

  async function handleVariantImageChange(e: ChangeEvent<HTMLInputElement>) {
    const files = e.target.files;
    const targetId = uploadTargetVariantId.current;
    if (!files || !files.length || !targetId) return;
    setUploadingVariantId(targetId);
    try {
      const file = files[0];
      if (!file) return;
      const uploadedUrl = onUploadImage
        ? await onUploadImage(file)
        : URL.createObjectURL(file);
      if (uploadedUrl) {
        updateVariantField(targetId, { image: uploadedUrl });
      }
    } finally {
      setUploadingVariantId(null);
      e.target.value = "";
    }
  }

  const totalInventory = variants.reduce(
    (sum, v) => sum + (Number(v.inventory) || 0),
    0
  );

  const filteredVariants = variants.filter((v) => {
    const q = variantSearch.trim().toLowerCase();
    return !q || v.title.toLowerCase().includes(q);
  });

  const filteredRecommended = RECOMMENDED_OPTIONS.filter(
    (name) =>
      !options.some((o) => o.name.toLowerCase() === name.toLowerCase()) &&
      name.toLowerCase().includes(optionSearch.trim().toLowerCase())
  );

  return (
    <section
      className="rounded-xl bg-white p-4 shadow-[0_9px_10px_-8px_rgba(0,0,0,0.13),0_-2px_4px_rgba(255,255,255,0.5),0_2px_1px_-1px_rgba(0,0,0,0.05),0_0_0_1px_rgba(0,0,0,0.07)]"
      aria-label="Variants"
    >
      <h2 style={{ margin: "0 0 12px", fontSize: "14px", fontWeight: 600 }}>
        Variants
      </h2>

      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        hidden
        onChange={handleVariantImageChange}
      />

      {/* Options list + Add option box */}
      <div
        style={{
          border: "1px solid rgba(0,0,0,0.1)",
          borderRadius: "12px",
          background: "#ffffff",
          position: "relative",
        }}
      >
        {options.map((opt, idx) => {
          const isEditing = editingIndex === idx;
          const defaults = getDefaultEntries(opt.name);
          const filteredDefaults = defaults.filter((d) =>
            d.label.toLowerCase().includes(valueInput.trim().toLowerCase())
          );

          if (isEditing) {
            return (
              <div
                key={`${opt.name}-${idx}`}
                style={{
                  padding: "14px",
                  borderBottom: "1px solid rgba(0,0,0,0.08)",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "6px" }}>
                  <span style={{ fontSize: "12.5px", fontWeight: 500, color: "#303030" }}>
                    Option name
                  </span>
                  <span
                    style={{
                      background: "#dff4ff",
                      color: "#0b5c7a",
                      fontSize: "11.5px",
                      fontWeight: 500,
                      padding: "2px 8px",
                      borderRadius: "6px",
                    }}
                  >
                    {opt.name || "Custom"}
                  </span>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "10px" }}>
                  <span style={{ color: "#9e9e9e", fontSize: "14px", userSelect: "none" }}>
                    ⋮⋮
                  </span>
                  <input
                    type="text"
                    className="h-[34px] w-full rounded-lg border border-black/15 bg-white px-2.5 text-[13px] text-[#101010] outline-none focus:border-[#005bd3] focus:shadow-[0_0_0_2px_rgba(0,91,211,0.16)]"
                    value={opt.name}
                    onChange={(e) => {
                      const nextOptions = options.map((o, i) =>
                        i === idx ? { ...o, name: e.target.value } : o
                      );
                      commitUpdate(nextOptions);
                    }}
                    placeholder="Option name (e.g. Color, Size)"
                  />
                </div>

                {/* Selected value chips */}
                {opt.values.length > 0 ? (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", marginLeft: "20px", marginBottom: "8px" }}>
                    {opt.values.map((val) => (
                      <span
                        key={val.label}
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "6px",
                          background: "#dff4ff",
                          color: "#101010",
                          padding: "3px 8px",
                          borderRadius: "7px",
                          fontSize: "12.5px",
                          fontWeight: 500,
                        }}
                      >
                        {val.colorHex ? (
                          <span
                            style={{
                              width: "12px",
                              height: "12px",
                              borderRadius: "3px",
                              background: val.colorHex,
                              border: "1px solid rgba(0,0,0,0.18)",
                            }}
                          />
                        ) : null}
                        <span>{val.label}</span>
                        <button
                          type="button"
                          aria-label={`Remove ${val.label}`}
                          onClick={() => toggleOptionValue(idx, val)}
                          style={{
                            border: 0,
                            background: "transparent",
                            cursor: "pointer",
                            padding: 0,
                            fontSize: "13px",
                            lineHeight: 1,
                          }}
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                ) : null}

                {/* Add option value input + searchable Default entries dropdown */}
                <div
                  ref={entriesRef}
                  style={{ position: "relative", marginLeft: "20px", marginBottom: "12px" }}
                >
                  <input
                    type="text"
                    className="h-[34px] w-full rounded-lg border border-black/15 bg-white px-2.5 text-[13px] text-[#101010] outline-none focus:border-[#005bd3] focus:shadow-[0_0_0_2px_rgba(0,91,211,0.16)]"
                    value={valueInput}
                    onFocus={() => setEntriesDropdownOpen(true)}
                    onChange={(e) => {
                      setValueInput(e.target.value);
                      setEntriesDropdownOpen(true);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        handleAddCustomValue(idx);
                      }
                    }}
                    placeholder={`Add ${opt.name.toLowerCase() || "value"}`}
                    style={{
                      borderColor: entriesDropdownOpen ? "#2563eb" : undefined,
                      boxShadow: entriesDropdownOpen
                        ? "0 0 0 1px #2563eb"
                        : undefined,
                    }}
                  />

                  {entriesDropdownOpen ? (
                    <div
                      style={{
                        position: "absolute",
                        left: 0,
                        right: 0,
                        top: "100%",
                        marginTop: "4px",
                        background: "#ffffff",
                        borderRadius: "12px",
                        boxShadow:
                          "0 14px 32px rgba(0,0,0,0.14), 0 0 0 1px rgba(0,0,0,0.08)",
                        maxHeight: "230px",
                        overflowY: "auto",
                        padding: "6px",
                        zIndex: 50,
                      }}
                    >
                      {filteredDefaults.length > 0 ? (
                        <>
                          <div style={{ padding: "4px 8px", fontSize: "11.5px", fontWeight: 500, color: "#616161" }}>
                            Default entries
                          </div>
                          {filteredDefaults.map((entry) => {
                            const checked = opt.values.some(
                              (v) =>
                                v.label.toLowerCase() ===
                                entry.label.toLowerCase()
                            );
                            return (
                              <button
                                key={entry.label}
                                type="button"
                                onClick={() => toggleOptionValue(idx, entry)}
                                style={{
                                  width: "100%",
                                  border: 0,
                                  background: checked ? "#f3f4f6" : "transparent",
                                  borderRadius: "8px",
                                  padding: "6px 8px",
                                  display: "flex",
                                  alignItems: "center",
                                  gap: "8px",
                                  cursor: "pointer",
                                  font: "inherit",
                                  fontSize: "12.5px",
                                  textAlign: "left",
                                }}
                              >
                                <input
                                  type="checkbox"
                                  readOnly
                                  checked={checked}
                                  style={{ pointerEvents: "none" }}
                                />
                                {entry.colorHex ? (
                                  <span
                                    style={{
                                      width: "16px",
                                      height: "16px",
                                      borderRadius: "4px",
                                      background: entry.colorHex,
                                      border: "1px solid rgba(0,0,0,0.16)",
                                    }}
                                  />
                                ) : null}
                                <span>{entry.label}</span>
                              </button>
                            );
                          })}
                        </>
                      ) : null}

                      <button
                        type="button"
                        onClick={() => handleAddCustomValue(idx)}
                        style={{
                          width: "100%",
                          border: 0,
                          borderTop:
                            filteredDefaults.length > 0
                              ? "1px solid rgba(0,0,0,0.07)"
                              : 0,
                          background: "transparent",
                          padding: "8px",
                          display: "flex",
                          alignItems: "center",
                          gap: "6px",
                          cursor: "pointer",
                          font: "inherit",
                          fontSize: "12.5px",
                          fontWeight: 500,
                          color: "#101010",
                          marginTop: filteredDefaults.length > 0 ? "4px" : 0,
                        }}
                      >
                        <span>⊕</span>
                        <span>
                          {valueInput.trim()
                            ? `Add "${valueInput.trim()}"`
                            : "Add new entry"}
                        </span>
                      </button>
                    </div>
                  ) : null}
                </div>

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginLeft: "20px" }}>
                  <button
                    type="button"
                    className="inline-flex h-7 cursor-pointer items-center justify-center rounded-lg border-0 bg-[#fee2e2] px-2.5 text-xs font-medium text-[#b91c1c] hover:bg-[#fecaca]"
                    onClick={() => handleDeleteOption(idx)}
                  >
                    Delete
                  </button>
                  <button
                    type="button"
                    className="inline-flex h-7 cursor-pointer items-center justify-center rounded-lg border-0 bg-[#1a1a1a] px-3 text-xs font-medium text-white hover:bg-[#303030]"
                    onClick={() => {
                      setEditingIndex(null);
                      setEntriesDropdownOpen(false);
                    }}
                  >
                    Done
                  </button>
                </div>
              </div>
            );
          }

          return (
            <div
              key={`${opt.name}-${idx}`}
              onClick={() => {
                setEditingIndex(idx);
                setValueInput("");
              }}
              style={{
                padding: "12px 14px",
                borderBottom: "1px solid rgba(0,0,0,0.08)",
                cursor: "pointer",
                display: "flex",
                alignItems: "flex-start",
                justifyContent: "space-between",
                gap: "12px",
              }}
            >
              <div style={{ display: "flex", alignItems: "flex-start", gap: "10px" }}>
                <span style={{ color: "#9e9e9e", fontSize: "14px", marginTop: "2px" }}>
                  ⋮⋮
                </span>
                <div>
                  <div style={{ fontWeight: 600, fontSize: "13px", marginBottom: "6px" }}>
                    {opt.name}
                  </div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
                    {opt.values.map((val) => (
                      <span
                        key={val.label}
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "5px",
                          background: "#dff4ff",
                          color: "#101010",
                          padding: "3px 8px",
                          borderRadius: "7px",
                          fontSize: "12px",
                          fontWeight: 500,
                        }}
                      >
                        {val.colorHex ? (
                          <span
                            style={{
                              width: "12px",
                              height: "12px",
                              borderRadius: "3px",
                              background: val.colorHex,
                              border: "1px solid rgba(0,0,0,0.16)",
                            }}
                          />
                        ) : null}
                        <span>{val.label}</span>
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              <span
                style={{
                  background: "#dff4ff",
                  color: "#0b5c7a",
                  fontSize: "11px",
                  padding: "2px 7px",
                  borderRadius: "6px",
                }}
              >
                Edit
              </span>
            </div>
          );
        })}

        {/* Add options / Add another option trigger */}
        {options.length < 3 ? (
          <div ref={pickerRef} style={{ position: "relative" }}>
            <button
              type="button"
              onClick={() => setOptionPickerOpen((prev) => !prev)}
              style={{
                width: "100%",
                padding: "10px 14px",
                border: 0,
                background: "transparent",
                display: "flex",
                alignItems: "center",
                gap: "8px",
                cursor: "pointer",
                font: "inherit",
                fontSize: "13px",
                fontWeight: 500,
                color: "#101010",
                textAlign: "left",
              }}
            >
              <span>⊕</span>
              <span>
                {options.length === 0
                  ? "Add options like size or color"
                  : "Add another option"}
              </span>
            </button>

            {optionPickerOpen ? (
              <div
                style={{
                  position: "absolute",
                  left: "10px",
                  top: "calc(100% + 4px)",
                  width: "260px",
                  background: "#ffffff",
                  borderRadius: "14px",
                  boxShadow:
                    "0 14px 36px rgba(0,0,0,0.16), 0 0 0 1px rgba(0,0,0,0.08)",
                  padding: "8px",
                  zIndex: 60,
                }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "6px",
                    padding: "5px 8px",
                    borderRadius: "8px",
                    border: "1.5px solid #2563eb",
                    marginBottom: "8px",
                  }}
                >
                  <SearchIcon size={13} />
                  <input
                    autoFocus
                    type="text"
                    value={optionSearch}
                    onChange={(e) => setOptionSearch(e.target.value)}
                    placeholder="Search"
                    style={{
                      border: 0,
                      outline: "none",
                      width: "100%",
                      font: "inherit",
                      fontSize: "12.5px",
                    }}
                  />
                </div>

                <div style={{ padding: "2px 8px 4px", fontSize: "11.5px", color: "#616161", fontWeight: 500 }}>
                  Recommended
                </div>

                <div style={{ maxHeight: "220px", overflowY: "auto" }}>
                  {filteredRecommended.map((name) => (
                    <button
                      key={name}
                      type="button"
                      onClick={() => handleSelectOptionType(name)}
                      style={{
                        width: "100%",
                        textAlign: "left",
                        border: 0,
                        background: "transparent",
                        borderRadius: "8px",
                        padding: "6px 8px",
                        cursor: "pointer",
                        font: "inherit",
                        fontSize: "12.5px",
                      }}
                    >
                      {name}
                    </button>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={() =>
                    handleSelectOptionType(optionSearch.trim() || "Custom")
                  }
                  style={{
                    width: "100%",
                    textAlign: "left",
                    border: 0,
                    borderTop: "1px solid rgba(0,0,0,0.08)",
                    background: "transparent",
                    padding: "8px",
                    marginTop: "4px",
                    cursor: "pointer",
                    font: "inherit",
                    fontSize: "12.5px",
                    fontWeight: 500,
                    display: "flex",
                    alignItems: "center",
                    gap: "6px",
                  }}
                >
                  <span>⊕</span>
                  <span>
                    {optionSearch.trim()
                      ? `Create "${optionSearch.trim()}"`
                      : "Create custom option"}
                  </span>
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
      </div>

      {/* Generated Variants Table */}
      {variants.length > 0 ? (
        <div style={{ marginTop: "14px" }}>
          <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", gap: "8px", marginBottom: "8px" }}>
            {showVariantSearch ? (
              <input
                type="search"
                value={variantSearch}
                onChange={(e) => setVariantSearch(e.target.value)}
                placeholder="Search variants..."
                className="h-7 max-w-[220px] rounded-lg border border-black/15 bg-white px-2.5 text-[13px] text-[#101010] outline-none focus:border-[#005bd3]"
              />
            ) : null}
            <button
              type="button"
              className="inline-flex h-7 cursor-pointer items-center justify-center rounded-lg border border-black/12 bg-[#f7f7f7] px-2.5 text-[#101010] hover:bg-[#efefef]"
              onClick={() => setShowVariantSearch((prev) => !prev)}
              aria-label="Filter variants"
            >
              <SearchIcon size={13} />
            </button>
          </div>

          <div className="overflow-hidden rounded-xl border border-black/10">
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead style={{ width: "36px" }}>
                    <input type="checkbox" aria-label="Select all variants" />
                  </TableHead>
                  <TableHead>Variant</TableHead>
                  <TableHead style={{ width: "140px" }}>Price</TableHead>
                  <TableHead style={{ width: "110px" }}>Available</TableHead>
                  <TableHead style={{ width: "90px" }}>Publishing</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredVariants.map((variant) => (
                  <TableRow key={variant.id}>
                    <TableCell>
                      <input
                        type="checkbox"
                        aria-label={`Select ${variant.title}`}
                      />
                    </TableCell>
                    <TableCell>
                      <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                        <button
                          type="button"
                          onClick={() => {
                            uploadTargetVariantId.current = variant.id;
                            fileInputRef.current?.click();
                          }}
                          style={{
                            width: "40px",
                            height: "40px",
                            borderRadius: "9px",
                            border: "1px dashed rgba(0,0,0,0.2)",
                            background: "#fafafa",
                            padding: 0,
                            overflow: "hidden",
                            cursor: "pointer",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            flex: "0 0 40px",
                          }}
                          title="Upload variant image"
                        >
                          {uploadingVariantId === variant.id ? (
                            <span style={{ fontSize: "10px", color: "#616161" }}>
                              ...
                            </span>
                          ) : variant.image ? (
                            <img
                              src={variant.image}
                              alt={variant.title}
                              style={{
                                width: "100%",
                                height: "100%",
                                objectFit: "cover",
                              }}
                            />
                          ) : (
                            <span style={{ fontSize: "14px", color: "#2563eb" }}>
                              🖼
                            </span>
                          )}
                        </button>
                        <div>
                          <div style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
                            <span style={{ fontWeight: 500 }}>{variant.title}</span>
                            <span
                              style={{
                                background: "#dff4ff",
                                color: "#0b5c7a",
                                fontSize: "10.5px",
                                fontWeight: 500,
                                padding: "1px 6px",
                                borderRadius: "6px",
                              }}
                            >
                              New
                            </span>
                          </div>
                          <div style={{ fontSize: "11px", color: "#616161" }}>
                            {variant.sku}
                          </div>
                        </div>
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="flex h-[30px] items-center overflow-hidden rounded-lg border border-black/15 bg-white px-2 focus-within:border-[#005bd3]">
                        <span style={{ color: "#616161", fontSize: "11.5px" }}>
                          {currencySymbol}
                        </span>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={variant.priceAed}
                          onChange={(e) =>
                            updateVariantField(variant.id, {
                              priceAed: parseFloat(e.target.value) || 0,
                            })
                          }
                          className="h-full min-w-0 flex-1 border-0 bg-transparent pl-1.5 text-[13px] text-[#101010] outline-none"
                          aria-label={`${variant.title} price`}
                        />
                      </div>
                    </TableCell>
                    <TableCell>
                      <input
                        type="number"
                        min="0"
                        value={variant.inventory}
                        onChange={(e) =>
                          updateVariantField(variant.id, {
                            inventory: parseInt(e.target.value, 10) || 0,
                          })
                        }
                        className="h-[30px] w-full rounded-lg border border-black/15 bg-white px-2.5 text-[13px] text-[#101010] outline-none focus:border-[#005bd3]"
                        aria-label={`${variant.title} available quantity`}
                      />
                    </TableCell>
                    <TableCell muted className="text-xs">
                      2 · 0
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>

            <div
              style={{
                padding: "10px 14px",
                borderTop: "1px solid rgba(0,0,0,0.08)",
                background: "#fafafa",
                fontSize: "12.5px",
                color: "#303030",
              }}
            >
              Total inventory at {locationName}: {totalInventory} available
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
