interface StatTileProps {
  label: string;
  value: string | number;
  sub?: string;
  subClassName?: string;
}

/**
 * Uniform sharp-border metric tile shared across Watchlist and Report pages.
 */
export function StatTile({ label, value, sub, subClassName = "text-[#616161]" }: StatTileProps) {
  return (
    <div className="border border-black/[0.08] bg-[#fafafa] px-3 py-2">
      <div className="text-[10.5px] uppercase tracking-wider text-[#616161]">
        {label}
      </div>
      <div className="mt-0.5 font-mono text-[16px] font-semibold text-[#101010]">
        {value}
      </div>
      {sub && (
        <div className={`mt-0.5 font-mono text-[11px] ${subClassName}`}>
          {sub}
        </div>
      )}
    </div>
  );
}
