"use client";

export interface OptionItem<T extends string | number> {
  value: T;
  label: string;
  hint?: string;
}

interface Props<T extends string | number> {
  label: string;
  options: OptionItem<T>[];
  value: T;
  onChange: (val: T) => void;
}

export function OptionGroup<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: Props<T>) {
  return (
    <div className="space-y-2">
      <div className="text-[13px] font-medium text-[#101010]">{label}</div>
      <div className="flex flex-wrap gap-2">
        {options.map((opt) => {
          const selected = opt.value === value;
          return (
            <button
              key={String(opt.value)}
              type="button"
              onClick={() => onChange(opt.value)}
              className={`min-h-[44px] border px-4 py-2 text-left text-[13px] transition focus:outline-none focus:ring-2 focus:ring-[#101010] ${
                selected
                  ? "border-[#101010] bg-[#101010] text-[#ffffff]"
                  : "border-black/[0.15] bg-[#ffffff] text-[#101010] hover:bg-[#f7f7f7]"
              }`}
            >
              <div className="font-medium">{opt.label}</div>
              {opt.hint && (
                <div
                  className={`text-[12px] font-mono ${
                    selected ? "text-[#e5e5e5]" : "text-[#616161]"
                  }`}
                >
                  {opt.hint}
                </div>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
