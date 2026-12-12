import { Badge } from "@polaris-frame/ui";
import { formatINR } from "@/lib/api";

interface Props {
  levels: {
    entry_low?: number;
    entry_high?: number;
    stop_loss?: number;
    stop_distance_pct?: number;
    target1?: number;
    target2?: number;
    gross_rr?: number;
    net_rr?: number;
    qty?: number;
    position_value_inr?: number;
    sizing_note?: string;
  };
}

export function LevelsCard({ levels }: Props) {
  const netRr = levels.net_rr ?? 0;
  const lowRr = netRr > 0 && netRr < 2;

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 text-[13px]">
        <div className="border border-black/[0.08] p-3">
          <div className="text-[11px] uppercase tracking-wider text-[#616161]">Entry zone</div>
          <div className="mt-1 font-mono font-semibold text-[#101010]">
            ₹{(levels.entry_low ?? 0).toLocaleString("en-IN")} – ₹{(levels.entry_high ?? 0).toLocaleString("en-IN")}
          </div>
        </div>
        <div className="border border-black/[0.08] p-3">
          <div className="text-[11px] uppercase tracking-wider text-[#616161]">Stop-loss</div>
          <div className="mt-1 font-mono font-semibold text-bear">
            ₹{(levels.stop_loss ?? 0).toLocaleString("en-IN")}{" "}
            <span className="text-[12px]">(-{(levels.stop_distance_pct ?? 0).toFixed(1)}%)</span>
          </div>
        </div>
        <div className="border border-black/[0.08] p-3">
          <div className="text-[11px] uppercase tracking-wider text-[#616161]">Target 1 (Exit)</div>
          <div className="mt-1 font-mono font-semibold text-bull">
            ₹{(levels.target1 ?? 0).toLocaleString("en-IN")}
          </div>
        </div>
        <div className="border border-black/[0.08] p-3">
          <div className="text-[11px] uppercase tracking-wider text-[#616161]">Target 2 (Info)</div>
          <div className="mt-1 font-mono font-semibold text-[#101010]">
            ₹{(levels.target2 ?? 0).toLocaleString("en-IN")}
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-black/[0.08] pt-3 text-[13px]">
        <div>
          <span className="text-[#616161]">Net R:R to T1: </span>
          <span className="font-mono font-semibold text-[#101010]">{netRr.toFixed(2)}</span>
          {lowRr && <Badge tone="warning">Below 2.0</Badge>}
        </div>
        <div>
          <span className="text-[#616161]">Size: </span>
          <span className="font-mono font-semibold text-[#101010]">
            {levels.qty ?? 0} sh ({formatINR(levels.position_value_inr ?? 0)})
          </span>
          {levels.sizing_note && (
            <span className="ml-1.5 text-[12px] text-[#616161]">
              · set by {levels.sizing_note.replace(/_/g, " ")}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
