interface Dimension {
  score: number;
  reason: string;
}

interface Props {
  scores: {
    weighted_total?: number;
    label?: string;
    business_quality?: Dimension;
    growth?: Dimension;
    balance_sheet?: Dimension;
    valuation?: Dimension;
    technical_setup?: Dimension;
    catalyst_context?: Dimension;
  };
}

const DIMS: Array<{ key: keyof Props["scores"]; label: string; weight: string }> = [
  { key: "business_quality", label: "Business quality", weight: "20%" },
  { key: "growth", label: "Growth", weight: "20%" },
  { key: "balance_sheet", label: "Balance sheet", weight: "15%" },
  { key: "valuation", label: "Valuation", weight: "20%" },
  { key: "technical_setup", label: "Technical setup", weight: "15%" },
  { key: "catalyst_context", label: "Catalyst & context", weight: "10%" },
];

export function ScoreBars({ scores }: Props) {
  return (
    <div className="space-y-3">
      {DIMS.map(({ key, label, weight }) => {
        const dim = scores[key] as Dimension | undefined;
        const val = dim?.score ?? 0;
        const pct = Math.min(100, Math.max(0, (val / 5) * 100));
        return (
          <div key={key} className="space-y-1">
            <div className="flex items-center justify-between text-[12px]">
              <span className="font-medium text-[#101010]">
                {label} <span className="text-[#616161]">({weight})</span>
              </span>
              <span className="font-mono font-semibold text-[#101010]">
                {val.toFixed(1)} / 5
              </span>
            </div>
            <div className="h-2 w-full bg-[#f7f7f7] border border-black/[0.08]">
              <div
                className="h-full bg-[#101010]"
                style={{ width: `${pct}%` }}
              />
            </div>
            {dim?.reason && (
              <p className="text-[12px] text-[#616161]">{dim.reason}</p>
            )}
          </div>
        );
      })}
    </div>
  );
}
