import {
  Badge,
  Card,
  EmptyState,
  KpiCard,
  KpiGrid,
  PageHeader,
} from "@polaris-frame/ui";
import { formatINR, formatPct } from "@/lib/api";
import {
  getDailyNav,
  getHealth,
  getMetricsSummary,
  getPositions,
} from "@/lib/supabase-data";
import { NavChart } from "@/components/NavChart";
import { PositionsTable } from "@/components/PositionsTable";
import { CircuitBreakerBanner } from "@/components/CircuitBreakerBanner";
import { AgentCostWidget } from "@/components/AgentCostWidget";
import { RefreshButton } from "@/components/RefreshButton";

export const revalidate = 60;

async function getData() {
  try {
    const [health, positions, metrics, nav] = await Promise.all([
      getHealth(),
      getPositions(),
      getMetricsSummary(),
      getDailyNav(),
    ]);
    return { health, positions, metrics, nav, error: null };
  } catch (err) {
    return {
      health: null,
      positions: null,
      metrics: null,
      nav: null,
      error: err instanceof Error ? err.message : "Failed to load data",
    };
  }
}

function signed(v: number) {
  return (v >= 0 ? "+" : "") + v.toFixed(2) + "%";
}

export default async function DashboardPage() {
  const { health, positions, metrics, nav, error } = await getData();

  if (error || !health || !positions || !metrics || !nav) {
    return (
      <Card className="mt-8">
        <EmptyState
          title="API Offline"
          description={
            error ??
            "Could not reach Supabase Postgres. Check DATABASE_URL and refresh."
          }
          action={<RefreshButton />}
        />
      </Card>
    );
  }

  const lastRun = health.last_run
    ? new Date(health.last_run).toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      }) + " IST"
    : "—";

  return (
    <div className="space-y-4">
      <CircuitBreakerBanner health={health} />

      <PageHeader
        title="Portfolio"
        badge={{ label: "PAPER TRADING", tone: "success" }}
        subtitle={`NSE Intraday · MIS · Nifty 50 Basket · Last run: ${lastRun} (${metrics.days_running} day${
          metrics.days_running !== 1 ? "s" : ""
        })`}
        actions={<RefreshButton />}
      />

      <KpiGrid columns={4}>
        <KpiCard
          label="Portfolio NAV"
          value={formatINR(metrics.nav)}
          delta={`Initial ${formatINR(metrics.initial_capital_inr)}`}
        />
        <KpiCard
          label="Today's Return"
          value={signed(metrics.daily_return_pct)}
          deltaTone={metrics.daily_return_pct >= 0 ? "positive" : "negative"}
          delta={metrics.daily_return_pct >= 0 ? "Positive session" : "Negative session"}
        />
        <KpiCard
          label="Cumulative Return"
          value={signed(metrics.cumulative_return_pct)}
          deltaTone={metrics.cumulative_return_pct >= 0 ? "positive" : "negative"}
          delta={`Across ${metrics.days_running} days`}
        />
        <KpiCard
          label="Max Drawdown"
          value={signed(metrics.max_drawdown_pct)}
          deltaTone={metrics.max_drawdown_pct < -5 ? "negative" : "neutral"}
          delta={`Current ${signed(metrics.current_drawdown_pct)}`}
        />
      </KpiGrid>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card
          title="NAV vs Nifty 50 TRI"
          subtitle="30-day cumulative curve"
          className="lg:col-span-2"
          actions={
            <div className="flex items-center gap-4 text-xs text-[#616161]">
              <span className="flex items-center gap-1.5">
                <span className="inline-block h-0.5 w-3.5 bg-[#136835]" />
                Portfolio
              </span>
              <span className="flex items-center gap-1.5">
                <span className="inline-block h-0.5 w-3.5 border-t border-dashed border-[#8a8a8a]" />
                Nifty 50
              </span>
            </div>
          }
        >
          <NavChart
            navPoints={nav.points}
            niftyPoints={metrics.benchmark_comparison.nifty50_tri}
            initialCapital={metrics.initial_capital_inr}
          />
        </Card>

        <Card title="Performance" subtitle="Risk & trade statistics">
          <div className="divide-y divide-black/8">
            {[
              { label: "Sharpe Ratio", value: metrics.sharpe.toFixed(2) },
              { label: "Sortino Ratio", value: metrics.sortino.toFixed(2) },
              { label: "Win Rate", value: formatPct(metrics.win_rate * 100, 1) },
              { label: "Profit Factor", value: metrics.profit_factor.toFixed(2) },
              { label: "Total Trades", value: String(metrics.total_trades) },
              {
                label: "Open Positions",
                value: `${positions.open_count} / ${positions.max_positions}`,
              },
            ].map(({ label, value }) => (
              <div
                key={label}
                className="flex items-center justify-between py-2.5 text-[13px]"
              >
                <span className="text-[#616161]">{label}</span>
                <span className="font-mono font-medium text-[#101010] tabular-nums">
                  {value}
                </span>
              </div>
            ))}
          </div>
          {metrics.data_warning && (
            <p className="mt-3 rounded-lg bg-[#f7f7f7] px-3 py-2 text-xs leading-relaxed text-[#616161]">
              {metrics.data_warning}
            </p>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card
          title="Open Intraday Positions · MIS"
          subtitle={`${positions.open_count} / ${positions.max_positions} slots active`}
          className="lg:col-span-2"
        >
          <PositionsTable
            positions={positions.positions}
            openCount={positions.open_count}
            maxPositions={positions.max_positions}
          />
        </Card>

        <div className="space-y-4">
          <Card title="Capital Allocation" subtitle="Cash vs deployed equity">
            <div className="space-y-4">
              <AllocRow
                label="Cash"
                value={formatINR(positions.cash_inr)}
                pct={Math.round((positions.cash_inr / positions.nav_inr) * 100)}
              />
              <AllocRow
                label="Equity"
                value={formatINR(positions.equity_value_inr)}
                pct={Math.round(
                  (positions.equity_value_inr / positions.nav_inr) * 100
                )}
              />
              <div className="flex items-baseline justify-between border-t border-black/8 pt-3">
                <span className="text-xs text-[#616161]">Total NAV</span>
                <span className="text-xl font-semibold text-[#101010] tabular-nums">
                  {formatINR(positions.nav_inr)}
                </span>
              </div>
            </div>
          </Card>

          <Card title="LLM Budget" subtitle="Daily & cumulative spend">
            <AgentCostWidget
              costUsd={health.daily_llm_cost_usd}
              budgetUsd={1.0}
            />
            <div className="mt-4 flex items-center justify-between border-t border-black/8 pt-3">
              <span className="text-xs text-[#616161]">All-time</span>
              <span className="font-mono text-[13px] font-medium text-[#101010] tabular-nums">
                ${metrics.total_llm_cost_usd.toFixed(4)}
              </span>
            </div>
          </Card>
        </div>
      </div>

      <Card muted className="py-3">
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2">
            <span className="text-[#616161]">Mode</span>
            <Badge tone="neutral">PAPER TRADING</Badge>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[#616161]">Circuit Breakers</span>
            <Badge
              tone={
                health.circuit_breakers_active?.length ? "critical" : "success"
              }
              dot
            >
              {health.circuit_breakers_active?.length
                ? health.circuit_breakers_active.join(" · ")
                : "NONE ACTIVE"}
            </Badge>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[#616161]">Universe</span>
            <span className="font-mono text-[#101010]">
              15 NSE STOCKS · NIFTY 50
            </span>
          </div>
        </div>
      </Card>
    </div>
  );
}

function AllocRow({
  label,
  value,
  pct,
}: {
  label: string;
  value: string;
  pct: number;
}) {
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-[13px] text-[#616161]">{label}</span>
        <span className="font-mono text-[13px] font-medium text-[#101010] tabular-nums">
          {value}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#f2f2f2]">
        <div
          className="h-full rounded-full bg-[#101010]"
          style={{ width: `${Math.min(100, pct)}%` }}
        />
      </div>
      <p className="mt-1 text-[11px] text-[#8a8a8a] tabular-nums">{pct}%</p>
    </div>
  );
}
