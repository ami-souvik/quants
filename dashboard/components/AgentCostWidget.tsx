interface Props {
  costUsd: number;
  budgetUsd?: number;
}

export function AgentCostWidget({ costUsd, budgetUsd = 1.0 }: Props) {
  const pct = Math.min((costUsd / budgetUsd) * 100, 100);
  const nearBudget = pct > 80;

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-baseline justify-between">
        <span className="text-xs text-[#616161]">Today</span>
        <span
          className={`font-mono text-base font-semibold tabular-nums ${
            nearBudget ? "text-[#b91c1c]" : "text-[#101010]"
          }`}
        >
          ${costUsd.toFixed(4)}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#f2f2f2]">
        <div
          className={`h-full rounded-full transition-all ${
            nearBudget ? "bg-[#b91c1c]" : "bg-[#101010]"
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="flex justify-between text-[11px] text-[#8a8a8a] tabular-nums">
        <span>$0</span>
        <span>
          {pct.toFixed(0)}% of ${budgetUsd.toFixed(2)}
        </span>
      </div>
    </div>
  );
}
