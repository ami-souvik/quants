interface Props {
  label: string;
  value: string;
  sub?: string;
  toneClass?: string;
}

export function StatTile({ label, value, sub, toneClass = "text-[#101010]" }: Props) {
  return (
    <div className="border border-black/[0.08] bg-[#ffffff] p-3.5">
      <div className="text-[11px] font-medium uppercase tracking-wider text-[#616161]">
        {label}
      </div>
      <div className={`mt-1 font-mono text-lg font-semibold ${toneClass}`}>
        {value}
      </div>
      {sub && (
        <div className="mt-0.5 text-[12px] text-[#616161] font-mono">{sub}</div>
      )}
    </div>
  );
}
