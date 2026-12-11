/**
 * Analytics / Metrics page.
 */
import {
  Card,
  KpiCard,
  KpiGrid,
  PageHeader,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@polaris-frame/ui";
import { formatPct } from "@/lib/api";
import { getAnalytics, getDailyNav } from "@/lib/supabase-data";
import { BenchmarkChart } from "@/components/BenchmarkChart";
import { AgentHitRateChart } from "@/components/AgentHitRateChart";
import { RefreshButton } from "@/components/RefreshButton";

export const revalidate = 120;

export default async function MetricsPage() {
  let data = null;
  let navData = null;
  let error: string | null = null;

  try {
    [data, navData] = await Promise.all([getAnalytics(), getDailyNav()]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load analytics";
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Performance Analytics"
        subtitle="Strategy vs benchmarks · Per-agent signal quality · LLM cost breakdown"
        actions={<RefreshButton />}
      />

      {error && (
        <Card className="border border-[#fca5a5] bg-[#fef2f2]">
          <p className="text-sm text-[#991b1b]">{error}</p>
        </Card>
      )}

      {data && (
        <>
          <Card className="border border-[#fcd34d] bg-[#fffbeb] py-3">
            <p className="text-xs font-medium text-[#92400e]">
              ⚠ {data.statistical_warning}
            </p>
          </Card>

          <KpiGrid columns={4}>
            <KpiCard label="Sharpe" value={data.sharpe.toFixed(2)} />
            <KpiCard label="Sortino" value={data.sortino.toFixed(2)} />
            <KpiCard
              label="Max Drawdown"
              value={formatPct(data.max_drawdown_pct)}
              deltaTone={data.max_drawdown_pct < -5 ? "negative" : "neutral"}
            />
            <KpiCard
              label="Win Rate / PF"
              value={formatPct(data.win_rate * 100, 1)}
              delta={`Profit Factor ${data.profit_factor.toFixed(2)}`}
            />
          </KpiGrid>

          <Card title="Portfolio vs Benchmarks">
            <BenchmarkChart
              portfolioNav={navData?.points ?? []}
              benchmarks={data.benchmark_comparison}
              initialCapital={1_000_000}
            />
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card
              title="Per-Agent Signal Quality"
              subtitle="Hit rate = % of directional calls aligned with market direction (Nifty proxy)"
            >
              <AgentHitRateChart agentHitRates={data.agent_hit_rates} />
            </Card>

            <Card title="LLM Cost Breakdown">
              {data.agent_cost_breakdown.length === 0 ? (
                <p className="py-12 text-center text-sm text-[#616161]">
                  No LLM cost records yet.
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Agent</TableHead>
                      <TableHead>Model</TableHead>
                      <TableHead align="right">Calls</TableHead>
                      <TableHead align="right">Cost</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.agent_cost_breakdown.map((row) => (
                      <TableRow key={`${row.agent}-${row.model}`}>
                        <TableCell className="font-medium text-[#101010]">
                          {row.agent}
                        </TableCell>
                        <TableCell className="font-mono text-xs text-[#616161]">
                          {row.model}
                        </TableCell>
                        <TableCell align="right" numeric>
                          {row.call_count}
                        </TableCell>
                        <TableCell align="right" numeric>
                          ${row.total_cost_usd.toFixed(4)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
