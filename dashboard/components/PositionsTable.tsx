import {
  Badge,
  EmptyState,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@polaris-frame/ui";
import type { PositionResponse } from "@/lib/api";

interface Props {
  positions: PositionResponse[];
  openCount: number;
  maxPositions: number;
}

export function PositionsTable({ positions, openCount, maxPositions }: Props) {
  if (positions.length === 0) {
    return (
      <EmptyState
        title="FLAT"
        description="All positions squared off · Portfolio in cash"
      />
    );
  }

  return (
    <div className="space-y-4">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Ticker</TableHead>
            <TableHead align="right">Qty</TableHead>
            <TableHead align="right">Entry</TableHead>
            <TableHead align="right">Stop</TableHead>
            <TableHead align="right">Target</TableHead>
            <TableHead align="right">Time</TableHead>
            <TableHead align="right">Unreal. P&amp;L</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {positions.map((pos) => {
            const pnl = pos.unrealized_pnl_pct;
            const pnlPositive = pnl !== null && pnl >= 0;

            return (
              <TableRow key={pos.ticker}>
                <TableCell>
                  <div className="font-mono text-[13px] font-semibold text-[#101010]">
                    {pos.ticker}
                  </div>
                  <div className="mt-0.5 text-[11px] text-[#8a8a8a]">
                    MIS · LONG
                  </div>
                </TableCell>
                <TableCell align="right" numeric>
                  {pos.qty}
                </TableCell>
                <TableCell align="right" numeric>
                  ₹{pos.avg_price.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                </TableCell>
                <TableCell align="right" numeric className="text-[#616161]">
                  ₹{pos.stop_loss_price.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                </TableCell>
                <TableCell align="right" numeric>
                  ₹{pos.target_price.toLocaleString("en-IN", { maximumFractionDigits: 2 })}
                </TableCell>
                <TableCell align="right" numeric>
                  <div className="font-mono text-xs text-[#101010]">
                    {(pos as unknown as { entry_time_ist?: string }).entry_time_ist ?? "09:20"}
                  </div>
                  <div className="text-[11px] text-[#8a8a8a]">→ 15:15</div>
                </TableCell>
                <TableCell align="right" numeric>
                  {pnl !== null ? (
                    <Badge tone={pnlPositive ? "success" : "critical"}>
                      {pnlPositive ? "+" : ""}
                      {pnl.toFixed(2)}%
                    </Badge>
                  ) : (
                    <span className="text-xs text-[#8a8a8a]">—</span>
                  )}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>

      <div className="flex items-center gap-3 px-1">
        <span className="text-xs text-[#616161]">Slots used</span>
        <div className="flex gap-1.5">
          {Array.from({ length: maxPositions }, (_, i) => (
            <div
              key={i}
              className={`h-2.5 w-2.5 rounded-sm border ${
                i < openCount
                  ? "border-[#101010] bg-[#101010]"
                  : "border-black/15 bg-[#f7f7f7]"
              }`}
            />
          ))}
        </div>
        <span className="font-mono text-xs text-[#616161] tabular-nums">
          {openCount}/{maxPositions}
        </span>
      </div>
    </div>
  );
}
