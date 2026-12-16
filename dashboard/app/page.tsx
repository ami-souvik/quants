import Link from "next/link";
import {
  Badge,
  Card,
  EmptyState,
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
import { formatINR, formatPct } from "@/lib/api";
import {
  getDailyNav,
  getHealth,
  getMetricsSummary,
  getPendingOrders,
  getPositions,
  getProfile,
  getRecentAlerts,
  getWalletTransactions,
} from "@/lib/supabase-data";
import { NavChart } from "@/components/NavChart";
import { PositionsTable } from "@/components/PositionsTable";
import { CircuitBreakerBanner } from "@/components/CircuitBreakerBanner";
import { AgentCostWidget } from "@/components/AgentCostWidget";
import { RefreshButton } from "@/components/RefreshButton";
import { AlertFeed } from "@/components/AlertFeed";
import { StatusChip } from "@/components/StatusChip";

export const revalidate = 60;

async function getData() {
  try {
    const [health, positions, metrics, nav] = await Promise.all([
      getHealth(),
      getPositions(),
      getMetricsSummary(),
      getDailyNav(),
    ]);
    const [profile, pendingOrders, alerts, walletTxs] = await Promise.all([
      getProfile().catch(() => null),
      getPendingOrders().catch(() => []),
      getRecentAlerts(10).catch(() => []),
      getWalletTransactions(15).catch(() => []),
    ]);
    return { health, positions, metrics, nav, profile, pendingOrders, alerts, walletTxs, error: null };
  } catch (err) {
    return {
      health: null,
      positions: null,
      metrics: null,
      nav: null,
      profile: null,
      pendingOrders: [],
      alerts: [],
      walletTxs: [],
      error: err instanceof Error ? err.message : "Failed to load data",
    };
  }
}

function signed(v: number) {
  return (v >= 0 ? "+" : "") + v.toFixed(2) + "%";
}

export default async function DashboardPage() {
  const { health, positions, metrics, nav, profile, pendingOrders, alerts, walletTxs, error } = await getData();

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

  const autopilotOn = profile ? profile.autopilot_enabled : true;

  return (
    <div className="space-y-4">
      <CircuitBreakerBanner health={health} />

      {profile && !profile.exists && (
        <Card className="border-black/20 bg-[#f7f7f7]">
          <div className="flex flex-wrap items-center justify-between gap-3 text-[13px]">
            <div>
              <span className="font-semibold text-[#101010]">First-run setup: </span>
              <span className="text-[#616161]">
                Answer 3 quick questions (horizon, risk per trade, max positions) to lock your autopilot rules.
              </span>
            </div>
            <Link
              href="/profile"
              className="inline-flex min-h-[44px] items-center border border-[#101010] bg-[#101010] px-4 text-[13px] font-medium text-[#ffffff]"
            >
              Configure Profile →
            </Link>
          </div>
        </Card>
      )}

      <PageHeader
        title="Portfolio"
        badge={{ label: "PAPER TRADING", tone: "success" }}
        subtitle={`NSE Delivery · CNC · Dynamic Watchlist · Last run: ${lastRun} (${metrics.days_running} day${
          metrics.days_running !== 1 ? "s" : ""
        })`}
        actions={
          <div className="flex items-center gap-2">
            {health.is_mock && <Badge tone="warning">MOCK DATA</Badge>}
            <Badge tone={autopilotOn ? "info" : "warning"}>
              {autopilotOn ? "AUTOPILOT ON" : "AUTOPILOT OFF"}
            </Badge>
            <RefreshButton />
          </div>
        }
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
          title="Open Delivery Positions · CNC"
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

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card
          title="Orders Queued for Next Open"
          subtitle={`${pendingOrders.length} order${pendingOrders.length !== 1 ? "s" : ""} waiting for 09:15 IST open`}
        >
          {pendingOrders.length === 0 ? (
            <EmptyState
              title="NO QUEUED ORDERS"
              description="Passing candidates from the 16:30 IST scan appear here"
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Symbol</TableHead>
                  <TableHead align="right">Qty</TableHead>
                  <TableHead align="right">Entry Zone</TableHead>
                  <TableHead align="right">Stop</TableHead>
                  <TableHead align="right">Target 1</TableHead>
                  <TableHead>Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {pendingOrders.map((o) => (
                  <TableRow key={`${o.created_date}-${o.symbol}`}>
                    <TableCell>
                      <Link
                        href={`/stock/${encodeURIComponent(o.symbol)}`}
                        className="font-mono text-[13px] font-semibold text-[#101010] underline"
                      >
                        {o.symbol}
                      </Link>
                    </TableCell>
                    <TableCell align="right" numeric>{o.qty}</TableCell>
                    <TableCell align="right" numeric>
                      ₹{o.entry_low.toLocaleString("en-IN")}–{o.entry_high.toLocaleString("en-IN")}
                    </TableCell>
                    <TableCell align="right" numeric>
                      ₹{o.stop.toLocaleString("en-IN")}
                    </TableCell>
                    <TableCell align="right" numeric>
                      ₹{o.target1.toLocaleString("en-IN")}
                    </TableCell>
                    <TableCell>
                      <StatusChip status={o.status} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Card>

        <Card title="Recent Alerts" subtitle="Last 10 deterministic engine notifications">
          <AlertFeed alerts={alerts} />
        </Card>
      </div>

      <Card
        title="Wallet Ledger"
        subtitle={`Latest ${walletTxs.length} cash debit/credit entries · Balance ${formatINR(positions.cash_inr)}`}
      >
        {walletTxs.length === 0 ? (
          <EmptyState
            title="NO WALLET TRANSACTIONS"
            description="Cash debits (BUY fills) and credits (exits) appear here after the next post-close fill"
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Time</TableHead>
                <TableHead>Side</TableHead>
                <TableHead>Reference</TableHead>
                <TableHead align="right">Amount</TableHead>
                <TableHead align="right">Balance After</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {walletTxs.map((tx) => {
                const isCredit = tx.side === "CREDIT";
                return (
                  <TableRow key={tx.tx_id}>
                    <TableCell className="font-mono text-[12px] text-[#616161]">
                      {tx.created_at
                        ? tx.created_at.slice(0, 16).replace("T", " ")
                        : "—"}
                    </TableCell>
                    <TableCell>
                      <Badge tone={isCredit ? "success" : "warning"}>
                        {tx.side}
                      </Badge>
                    </TableCell>
                    <TableCell className="font-mono text-[13px] font-medium text-[#101010]">
                      {tx.reference}
                    </TableCell>
                    <TableCell
                      align="right"
                      numeric
                      className={isCredit ? "text-bull" : "text-[#101010]"}
                    >
                      {isCredit ? "+" : "-"}
                      {formatINR(tx.amount_inr, 2)}
                    </TableCell>
                    <TableCell align="right" numeric>
                      {formatINR(tx.balance_after_inr, 2)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </Card>

      <Card muted className="py-3">
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2">
            <span className="text-[#616161]">Mode</span>
            <Badge tone="neutral">PAPER TRADING · CNC</Badge>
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
              DYNAMIC WATCHLIST · NSE 500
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
