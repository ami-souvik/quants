import { Badge, Card } from "@polaris-frame/ui";
import type { HealthResponse } from "@/lib/api";

interface Props {
  health: HealthResponse;
}

export function CircuitBreakerBanner({ health }: Props) {
  const active = health.circuit_breakers_active;
  if (!active || active.length === 0) return null;

  const labels: Record<string, string> = {
    DRAWDOWN: "Portfolio drawdown ≥ 10% — no new BUY orders today",
    CONCENTRATION: "Position concentration ≥ 15% NAV — no adds",
    SECTOR_CAP: "Sector allocation ≥ 40% NAV — no adds in that sector",
    LLM_COST: "Daily LLM budget exceeded — downgraded to cheaper models",
    RESTRICTED: "Stock on NSE ASM/GSM list — forced skip active",
  };

  return (
    <Card className="border border-[#fca5a5] bg-[#fef2f2]">
      <div className="flex flex-wrap items-center gap-3">
        <Badge tone="critical" dot>
          Circuit Breaker{active.length > 1 ? "s" : ""} Active
        </Badge>
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          {active.map((cb) => (
            <span key={cb} className="font-mono text-xs text-[#991b1b]">
              {cb}: {labels[cb] ?? cb}
            </span>
          ))}
        </div>
      </div>
    </Card>
  );
}
