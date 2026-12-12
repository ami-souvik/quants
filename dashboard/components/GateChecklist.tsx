import { StatusChip } from "@/components/StatusChip";
import type { GateRuleItem } from "@/lib/api";

interface Props {
  outcome: string;
  rules: GateRuleItem[];
}

export function GateChecklist({ outcome, rules }: Props) {
  if (rules.length === 0) {
    return (
      <p className="text-[13px] text-[#616161]">
        No gate evaluation recorded for this stock yet.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-[12px] font-medium uppercase tracking-wider text-[#616161]">
          Gate outcome
        </span>
        <StatusChip status={outcome} />
      </div>
      <div className="divide-y divide-black/[0.08] border border-black/[0.08]">
        {rules.map((r) => (
          <div
            key={r.id}
            className="flex flex-col gap-1 px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="flex items-center gap-2 text-[13px]">
              <span className="font-mono text-[12px] font-semibold text-[#616161]">
                {r.id}
              </span>
              <span className="font-medium text-[#101010]">{r.name}</span>
            </div>
            <div className="flex items-center gap-2 text-[12px]">
              <span className="text-[#616161] font-mono">{r.detail}</span>
              <span
                className={`px-2 py-0.5 font-mono text-[11px] font-semibold ${
                  r.passed
                    ? "bg-bull/15 text-bull"
                    : "bg-bear/15 text-bear"
                }`}
              >
                {r.passed ? "PASS" : "FAIL"}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
