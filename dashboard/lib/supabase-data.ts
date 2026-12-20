/**
 * Server-side data access layer reading directly from Supabase / PostgreSQL.
 * Replaces FastAPI backend calls. Never import this file in Client Components.
 */
import { assertDatabaseUrl, getPool } from "@/lib/db";
import type {
  AgentDecisionDetail,
  BenchmarkComparison,
  DailyNavPoint,
  DailyNavResponse,
  DailyReportResponse,
  DecisionResponse,
  DecisionsResponse,
  HealthResponse,
  LogLine,
  LogSession,
  LogSessionDetailResponse,
  LogSessionsResponse,
  MetricsSummaryResponse,
  PerformanceAnalyticsResponse,
  PositionResponse,
  PositionsResponse,
  SimulatedFill,
} from "@/lib/api";

const INITIAL_CAPITAL = Number(process.env.INITIAL_CAPITAL_INR ?? 1_000_000);
const MAX_POSITIONS = Number(process.env.MAX_OPEN_POSITIONS ?? 5);
const CIRCUIT_BREAKER_DRAWDOWN = Number(
  process.env.CIRCUIT_BREAKER_DRAWDOWN ?? 0.1
);
const DAILY_LLM_BUDGET_USD = Number(process.env.DAILY_LLM_BUDGET_USD ?? 1.0);
const MIN_OBS_FOR_RELIABLE_STATS = 30;

const EMPTY_BENCHMARKS: BenchmarkComparison = {
  nifty50_tri: [],
  equal_weight: [],
  momentum_5d: [],
  mean_reversion_5d: [],
  buy_and_hold: [],
};

const AGENT_ORDER = [
  "NewsSentiment",
  "Technical",
  "Fundamentals",
  "BullBear",
  "PortfolioManager",
];

function num(v: unknown, fallback = 0): number {
  if (v === null || v === undefined) return fallback;
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
}

function nullableNum(v: unknown): number | null {
  if (v === null || v === undefined) return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

export async function getHealth(): Promise<HealthResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query<{
    date: string;
    drawdown_pct: string | number;
    total_llm_cost_usd_today: string | number | null;
    created_at: Date | string;
  }>(
    `SELECT date::text, drawdown_pct, total_llm_cost_usd_today, created_at
     FROM nav_history
     WHERE instance_id = $1
     ORDER BY date DESC
     LIMIT 1`,
    [INSTANCE_ID]
  );

  const latest = rows[0];
  const circuitBreakers: string[] = [];
  let lastRun: string | null = null;
  let dailyCost = 0;

  if (latest) {
    lastRun =
      latest.created_at instanceof Date
        ? latest.created_at.toISOString()
        : String(latest.created_at ?? latest.date);
    dailyCost = num(latest.total_llm_cost_usd_today, 0);
    const drawdown = num(latest.drawdown_pct, 0);
    if (drawdown <= -CIRCUIT_BREAKER_DRAWDOWN * 100) {
      circuitBreakers.push("DRAWDOWN");
    }
    if (dailyCost > DAILY_LLM_BUDGET_USD) {
      circuitBreakers.push("LLM_COST");
    }
  }

  let isMock =
    process.env.IS_MOCK === "true" ||
    process.env.NEXT_PUBLIC_IS_MOCK === "true";
  if (!isMock) {
    try {
      const repRes = await pool.query<{ is_mock: string | null }>(
        `SELECT macro->>'is_mock' AS is_mock FROM daily_reports WHERE instance_id = $1 ORDER BY run_date DESC LIMIT 1`,
        [INSTANCE_ID]
      );
      if (repRes.rows[0]?.is_mock === "true") {
        isMock = true;
      }
    } catch {
      // ignore if daily_reports unavailable
    }
  }

  return {
    status: "OK",
    last_run: lastRun,
    paper_mode: process.env.PAPER_TRADING_MODE !== "false",
    circuit_breakers_active: circuitBreakers,
    daily_llm_cost_usd: dailyCost,
    environment: process.env.ENVIRONMENT ?? process.env.NODE_ENV ?? "production",
    version: "1.0.0",
    is_mock: isMock,
  };
}

export async function getPositions(): Promise<PositionsResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const [navRes, posRes] = await Promise.all([
    pool.query<{
      cash_inr: string | number;
      equity_value_inr: string | number;
    }>(
      `SELECT cash_inr, equity_value_inr
       FROM nav_history
       WHERE instance_id = $1
       ORDER BY date DESC
       LIMIT 1`,
      [INSTANCE_ID]
    ),
    pool.query<{
      ticker: string;
      qty: number;
      avg_price: string | number;
      days_held: number;
      current_price: string | number | null;
      unrealized_pnl_inr: string | number | null;
      unrealized_pnl_pct: string | number | null;
      stop_loss_price: string | number;
      target_price: string | number;
      kill_conditions: unknown;
      entry_date: string;
      horizon_days: number;
      sector: string;
    }>(
      `SELECT ticker, qty, avg_price, days_held, current_price,
              unrealized_pnl_inr, unrealized_pnl_pct, stop_loss_price,
              target_price, kill_conditions, entry_date::text, horizon_days, sector
       FROM positions
       WHERE instance_id = $1 AND status = 'OPEN' AND is_closed = FALSE AND qty > 0
       ORDER BY ticker ASC`,
      [INSTANCE_ID]
    ),
  ]);

  const latestNav = navRes.rows[0];
  const cashInr = latestNav ? num(latestNav.cash_inr, INITIAL_CAPITAL) : INITIAL_CAPITAL;
  const equityValue = latestNav ? num(latestNav.equity_value_inr, 0) : 0;

  const positions: PositionResponse[] = posRes.rows.map((r) => ({
    ticker: r.ticker,
    qty: Number(r.qty),
    avg_price: num(r.avg_price),
    days_held: Number(r.days_held),
    current_price: nullableNum(r.current_price),
    unrealized_pnl_inr: nullableNum(r.unrealized_pnl_inr),
    unrealized_pnl_pct: nullableNum(r.unrealized_pnl_pct),
    stop_loss_price: num(r.stop_loss_price),
    target_price: num(r.target_price),
    kill_conditions: Array.isArray(r.kill_conditions)
      ? (r.kill_conditions as string[])
      : [],
    entry_date: r.entry_date,
    horizon_days: Number(r.horizon_days),
    sector: r.sector ?? "",
  }));

  return {
    positions,
    open_count: positions.length,
    max_positions: MAX_POSITIONS,
    cash_inr: cashInr,
    equity_value_inr: equityValue,
    nav_inr: cashInr + equityValue,
  };
}

export async function getMetricsSummary(): Promise<MetricsSummaryResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const [navRes, metricsRes] = await Promise.all([
    pool.query<{
      nav_inr: string | number;
      daily_return_pct: string | number;
      cumulative_return_pct: string | number;
      drawdown_pct: string | number;
      total_llm_cost_usd_today: string | number | null;
    }>(
      `SELECT nav_inr, daily_return_pct, cumulative_return_pct, drawdown_pct, total_llm_cost_usd_today
       FROM nav_history
       WHERE instance_id = $1
       ORDER BY date DESC
       LIMIT 1`,
      [INSTANCE_ID]
    ),
    pool.query<{
      initial_capital_inr: string | number;
      sharpe: string | number;
      sortino: string | number;
      max_drawdown_pct: string | number;
      current_drawdown_pct: string | number;
      win_rate: string | number;
      profit_factor: string | number;
      avg_win_loss_ratio: string | number;
      total_trades: number;
      total_llm_cost_usd: string | number;
      days_running: number;
      benchmark_comparison: BenchmarkComparison | null;
    }>(
      `SELECT initial_capital_inr, sharpe, sortino, max_drawdown_pct,
              current_drawdown_pct, win_rate, profit_factor, avg_win_loss_ratio,
              total_trades, total_llm_cost_usd, days_running, benchmark_comparison
       FROM portfolio_metrics
       WHERE instance_id = $1
       ORDER BY run_date DESC
       LIMIT 1`,
      [INSTANCE_ID]
    ),
  ]);

  const latestNav = navRes.rows[0];
  const pm = metricsRes.rows[0];

  if (!latestNav && !pm) {
    return {
      nav: INITIAL_CAPITAL,
      initial_capital_inr: INITIAL_CAPITAL,
      cumulative_return_pct: 0,
      daily_return_pct: 0,
      sharpe: 0,
      sortino: 0,
      max_drawdown_pct: 0,
      current_drawdown_pct: 0,
      win_rate: 0,
      profit_factor: 0,
      avg_win_loss_ratio: 0,
      total_trades: 0,
      total_llm_cost_usd: 0,
      days_running: 0,
      data_warning: "No trading data available yet.",
      benchmark_comparison: EMPTY_BENCHMARKS,
    };
  }

  const daysRunning = pm ? Number(pm.days_running) : 1;
  const dataWarning =
    daysRunning < MIN_OBS_FOR_RELIABLE_STATS
      ? `Only ${daysRunning} trading-day observations — statistics are not yet reliable. Revisit after ${MIN_OBS_FOR_RELIABLE_STATS} days.`
      : null;

  return {
    nav: latestNav ? num(latestNav.nav_inr, INITIAL_CAPITAL) : INITIAL_CAPITAL,
    initial_capital_inr: pm ? num(pm.initial_capital_inr, INITIAL_CAPITAL) : INITIAL_CAPITAL,
    cumulative_return_pct: latestNav ? num(latestNav.cumulative_return_pct, 0) : 0,
    daily_return_pct: latestNav ? num(latestNav.daily_return_pct, 0) : 0,
    sharpe: pm ? num(pm.sharpe, 0) : 0,
    sortino: pm ? num(pm.sortino, 0) : 0,
    max_drawdown_pct: pm ? num(pm.max_drawdown_pct, 0) : 0,
    current_drawdown_pct: pm
      ? num(pm.current_drawdown_pct, 0)
      : latestNav
      ? num(latestNav.drawdown_pct, 0)
      : 0,
    win_rate: pm ? num(pm.win_rate, 0) : 0,
    profit_factor: pm ? num(pm.profit_factor, 0) : 0,
    avg_win_loss_ratio: pm ? num(pm.avg_win_loss_ratio, 0) : 0,
    total_trades: pm ? Number(pm.total_trades) : 0,
    total_llm_cost_usd: pm
      ? num(pm.total_llm_cost_usd, 0)
      : num(latestNav?.total_llm_cost_usd_today, 0),
    days_running: daysRunning,
    data_warning: dataWarning,
    benchmark_comparison: {
      ...EMPTY_BENCHMARKS,
      ...(pm?.benchmark_comparison ?? {}),
    },
  };
}

export async function getDailyNav(
  fromDate?: string,
  toDate?: string
): Promise<DailyNavResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const params: string[] = [INSTANCE_ID];
  const clauses: string[] = [`instance_id = $1`];
  if (fromDate) {
    params.push(fromDate);
    clauses.push(`date >= $${params.length}::date`);
  }
  if (toDate) {
    params.push(toDate);
    clauses.push(`date <= $${params.length}::date`);
  }
  const where = `WHERE ${clauses.join(" AND ")}`;

  const { rows } = await pool.query<{
    date: string;
    nav_inr: string | number;
    daily_return_pct: string | number;
    nifty50_daily_return_pct: string | number | null;
    drawdown_pct: string | number;
    total_llm_cost_usd_today: string | number | null;
    open_positions: number;
  }>(
    `SELECT date::text, nav_inr, daily_return_pct, nifty50_daily_return_pct,
            drawdown_pct, total_llm_cost_usd_today, open_positions
     FROM nav_history
     ${where}
     ORDER BY date ASC`,
    params
  );

  const points: DailyNavPoint[] = rows.map((r) => ({
    date: r.date,
    nav: num(r.nav_inr),
    daily_return_pct: num(r.daily_return_pct),
    nifty_return_pct: num(r.nifty50_daily_return_pct, 0),
    drawdown_pct: num(r.drawdown_pct),
    llm_cost_usd: num(r.total_llm_cost_usd_today, 0),
    open_positions: Number(r.open_positions ?? 0),
  }));

  return {
    points,
    from_date: fromDate ?? null,
    to_date: toDate ?? new Date().toISOString().split("T")[0],
  };
}

export async function getAnalytics(): Promise<PerformanceAnalyticsResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query<{
    sharpe: string | number;
    sortino: string | number;
    max_drawdown_pct: string | number;
    win_rate: string | number;
    profit_factor: string | number;
    days_running: number;
    agent_hit_rates: PerformanceAnalyticsResponse["agent_hit_rates"] | null;
    agent_cost_breakdown: PerformanceAnalyticsResponse["agent_cost_breakdown"] | null;
    benchmark_comparison: BenchmarkComparison | null;
  }>(
    `SELECT sharpe, sortino, max_drawdown_pct, win_rate, profit_factor,
            days_running, agent_hit_rates, agent_cost_breakdown, benchmark_comparison
     FROM portfolio_metrics
     WHERE instance_id = $1
     ORDER BY run_date DESC
     LIMIT 1`,
    [INSTANCE_ID]
  );

  const pm = rows[0];
  const nObs = pm ? Number(pm.days_running) : 0;

  return {
    sharpe: pm ? num(pm.sharpe, 0) : 0,
    sortino: pm ? num(pm.sortino, 0) : 0,
    max_drawdown_pct: pm ? num(pm.max_drawdown_pct, 0) : 0,
    win_rate: pm ? num(pm.win_rate, 0) : 0,
    profit_factor: pm ? num(pm.profit_factor, 0) : 0,
    agent_hit_rates: Array.isArray(pm?.agent_hit_rates) ? pm.agent_hit_rates : [],
    agent_cost_breakdown: Array.isArray(pm?.agent_cost_breakdown)
      ? pm.agent_cost_breakdown
      : [],
    benchmark_comparison: {
      ...EMPTY_BENCHMARKS,
      ...(pm?.benchmark_comparison ?? {}),
    },
    statistical_warning:
      nObs < MIN_OBS_FOR_RELIABLE_STATS
        ? `Only ${nObs} trading-day observations — statistics are not yet reliable. Revisit after ${MIN_OBS_FOR_RELIABLE_STATS} days of live paper data.`
        : "Statistics are based on sufficient observations.",
  };
}

function parseAgentDetail(item: Record<string, unknown>): AgentDecisionDetail {
  const full = (item.full_output as Record<string, unknown> | undefined) ?? {};
  const str = (k: string): string | null => {
    const v = item[k] ?? full[k];
    return typeof v === "string" ? v : null;
  };
  const arr = (k: string): string[] => {
    const v = item[k] ?? full[k];
    return Array.isArray(v) ? (v as string[]) : [];
  };
  const boolVal = (k: string): boolean | null => {
    const v = item[k] ?? full[k];
    return typeof v === "boolean" ? v : null;
  };

  return {
    agent: (item.agent as string) || "Unknown",
    model: typeof item.model === "string" ? item.model : null,
    sentiment_score: nullableNum(item.sentiment_score ?? full.sentiment_score),
    sentiment_label: str("sentiment_label"),
    key_events: arr("key_events"),
    data_quality: str("data_quality"),
    technical_signal: str("technical_signal"),
    trend: str("trend"),
    momentum: str("momentum"),
    volume_signal: str("volume_signal"),
    suggested_stop_loss_pct: nullableNum(
      item.suggested_stop_loss_pct ?? full.suggested_stop_loss_pct
    ),
    suggested_target_pct: nullableNum(
      item.suggested_target_pct ?? full.suggested_target_pct
    ),
    fundamental_bias: str("fundamental_bias"),
    valuation: str("valuation"),
    institutional_flow: str("institutional_flow"),
    macro_tailwind: boolVal("macro_tailwind"),
    red_flags: arr("red_flags"),
    bull_thesis: arr("bull_thesis"),
    bear_thesis: arr("bear_thesis"),
    debate_winner: str("debate_winner"),
    conviction_delta: nullableNum(item.conviction_delta ?? full.conviction_delta),
    key_risk: str("key_risk"),
    decision: str("decision"),
    quantity_shares: nullableNum(item.quantity_shares ?? full.quantity_shares),
    estimated_trade_value_inr: nullableNum(
      item.estimated_trade_value_inr ?? full.estimated_trade_value_inr
    ),
    horizon_days: nullableNum(item.horizon_days ?? full.horizon_days),
    target_price: nullableNum(item.target_price ?? full.target_price),
    stop_loss_price: nullableNum(item.stop_loss_price ?? full.stop_loss_price),
    primary_thesis: str("primary_thesis") ?? str("reasoning"),
    agent_agreement: str("agent_agreement"),
    estimated_cost_bps: nullableNum(
      item.estimated_cost_bps ?? full.estimated_cost_bps
    ),
    risk_reward_ratio: nullableNum(
      item.risk_reward_ratio ?? full.risk_reward_ratio
    ),
    confidence: nullableNum(item.confidence ?? full.confidence),
    reasoning: str("reasoning") ?? str("primary_thesis"),
    input_tokens: nullableNum(item.input_tokens),
    output_tokens: nullableNum(item.output_tokens),
    cost_usd: nullableNum(item.cost_usd),
    schema_valid: typeof item.schema_valid === "boolean" ? item.schema_valid : null,
    retry_count: nullableNum(item.retry_count),
  };
}

export async function getDecisions(dateStr: string): Promise<DecisionsResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const [decRes, tradeRes] = await Promise.all([
    pool.query<{
      ticker: string;
      agent: string;
      decision_data: Record<string, unknown>;
    }>(
      `SELECT ticker, agent, decision_data
       FROM decisions
       WHERE instance_id = $1 AND date = $2::date
       ORDER BY ticker ASC, agent ASC`,
      [INSTANCE_ID, dateStr]
    ),
    pool.query<{
      ticker: string;
      side: string;
      qty: number;
      price: string | number;
      trade_value_inr: string | number;
      cost_inr: string | number;
      cost_bps: string | number;
      slippage_bps: string | number;
    }>(
      `SELECT ticker, side, qty, price, trade_value_inr, cost_inr, cost_bps, slippage_bps
       FROM trades
       WHERE instance_id = $1 AND date = $2::date`,
      [INSTANCE_ID, dateStr]
    ),
  ]);

  const tradesByTicker = new Map<string, SimulatedFill>();
  for (const t of tradeRes.rows) {
    tradesByTicker.set(t.ticker, {
      side: t.side,
      qty: Number(t.qty),
      fill_price: num(t.price),
      trade_value_inr: num(t.trade_value_inr),
      simulated_cost_inr: num(t.cost_inr),
      simulated_cost_bps: num(t.cost_bps),
      slippage_bps: num(t.slippage_bps),
    });
  }

  const byTicker = new Map<string, AgentDecisionDetail[]>();
  for (const row of decRes.rows) {
    const list = byTicker.get(row.ticker) ?? [];
    list.push(parseAgentDetail(row.decision_data ?? {}));
    byTicker.set(row.ticker, list);
  }

  const decisions: DecisionResponse[] = Array.from(byTicker.entries()).map(
    ([ticker, agents]) => {
      agents.sort(
        (a, b) =>
          (AGENT_ORDER.indexOf(a.agent) === -1 ? 99 : AGENT_ORDER.indexOf(a.agent)) -
          (AGENT_ORDER.indexOf(b.agent) === -1 ? 99 : AGENT_ORDER.indexOf(b.agent))
      );
      const pm = agents.find((a) => a.agent === "PortfolioManager");
      const news = agents.find((a) => a.agent === "NewsSentiment");
      const tech = agents.find((a) => a.agent === "Technical");
      const fund = agents.find((a) => a.agent === "Fundamentals");
      const bb = agents.find((a) => a.agent === "BullBear");

      return {
        ticker,
        date: dateStr,
        pm_decision: pm?.decision ?? null,
        pm_confidence: pm?.confidence ?? null,
        pm_reasoning: pm?.primary_thesis ?? pm?.reasoning ?? null,
        agent_agreement: pm?.agent_agreement ?? null,
        news_sentiment: news?.sentiment_label ?? null,
        technical_signal: tech?.technical_signal ?? null,
        fundamental_bias: fund?.fundamental_bias ?? null,
        debate_winner: bb?.debate_winner ?? null,
        estimated_cost_bps: pm?.estimated_cost_bps ?? null,
        risk_reward_ratio: pm?.risk_reward_ratio ?? null,
        skip_reason: null,
        actual_fill: tradesByTicker.get(ticker) ?? null,
        agents,
      };
    }
  );

  return {
    date: dateStr,
    decisions,
    total: decisions.length,
  };
}

export async function getLogSessions(
  dateStr: string
): Promise<LogSessionsResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query<{
    run_datetime: string;
    total_lines: number;
    error_count: number;
    warning_count: number;
    created_at: Date | string;
  }>(
    `SELECT run_datetime, total_lines, error_count, warning_count, created_at
     FROM daily_logs
     WHERE instance_id = $1 AND date = $2::date
     ORDER BY created_at DESC`,
    [INSTANCE_ID, dateStr]
  );

  const sessions: LogSession[] = rows.map((r) => ({
    key: `logs/${dateStr}/run-${r.run_datetime}.log`,
    run_datetime: r.run_datetime,
    size_bytes: Number(r.total_lines ?? 0) * 80,
    last_modified:
      r.created_at instanceof Date
        ? r.created_at.toISOString()
        : String(r.created_at ?? ""),
    line_count: Number(r.total_lines ?? 0),
    error_count: Number(r.error_count ?? 0),
    warning_count: Number(r.warning_count ?? 0),
    has_error: Number(r.error_count ?? 0) > 0,
  }));

  return {
    date: dateStr,
    sessions,
    total: sessions.length,
  };
}

export async function getLogSessionDetail(
  key: string
): Promise<LogSessionDetailResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  // Key format: logs/{date}/run-{run_datetime}.log
  const match = key.match(/run-(.+)\.log$/);
  const runDatetime = match ? match[1] : key;

  const { rows } = await pool.query<{
    run_datetime: string;
    lines: LogLine[];
    total_lines: number;
    error_count: number;
    warning_count: number;
  }>(
    `SELECT run_datetime, lines, total_lines, error_count, warning_count
     FROM daily_logs
     WHERE instance_id = $1 AND run_datetime = $2
     LIMIT 1`,
    [INSTANCE_ID, runDatetime]
  );

  const row = rows[0];
  if (!row) {
    return {
      key,
      run_datetime: runDatetime,
      lines: [],
      total: 0,
      error_count: 0,
      warning_count: 0,
      has_error: false,
    };
  }

  return {
    key,
    run_datetime: row.run_datetime,
    lines: Array.isArray(row.lines) ? row.lines : [],
    total: Number(row.total_lines ?? 0),
    error_count: Number(row.error_count ?? 0),
    warning_count: Number(row.warning_count ?? 0),
    has_error: Number(row.error_count ?? 0) > 0,
  };
}

export async function getDailyReport(
  dateStr: string
): Promise<DailyReportResponse | null> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query<{
    run_date: string;
    started_at: Date | string | null;
    completed_at: Date | string | null;
    duration_seconds: string | number;
    macro: DailyReportResponse["macro"];
    summary: DailyReportResponse["summary"];
    run_errors: string[];
    tickers: DailyReportResponse["tickers"];
  }>(
    `SELECT run_date::text, started_at, completed_at, duration_seconds,
            macro, summary, run_errors, tickers
     FROM daily_reports
     WHERE instance_id = $1 AND run_date = $2::date
     LIMIT 1`,
    [INSTANCE_ID, dateStr]
  );

  const row = rows[0];
  if (!row) return null;

  return {
    run_date: row.run_date,
    started_at:
      row.started_at instanceof Date
        ? row.started_at.toISOString()
        : row.started_at,
    completed_at:
      row.completed_at instanceof Date
        ? row.completed_at.toISOString()
        : row.completed_at,
    duration_seconds: num(row.duration_seconds, 0),
    macro: row.macro,
    summary: row.summary,
    run_errors: Array.isArray(row.run_errors) ? row.run_errors : [],
    tickers: Array.isArray(row.tickers) ? row.tickers : [],
  };
}


// ─── Autopilot v1 Queries ─────────────────────────────────────────────────────

const INSTANCE_ID = process.env.INSTANCE_ID ?? "main";

export async function getProfile(): Promise<import("@/lib/api").InvestorProfile> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query(
    `SELECT instance_id, horizon, risk_pct, max_positions, capital_inr,
            autopilot_enabled, slack_enabled, updated_at
     FROM profile WHERE instance_id = $1 LIMIT 1`,
    [INSTANCE_ID]
  );
  const row = rows[0];
  if (!row) {
    return {
      instance_id: INSTANCE_ID,
      exists: false,
      horizon: "swing",
      risk_pct: 0.01,
      max_positions: MAX_POSITIONS,
      capital_inr: INITIAL_CAPITAL,
      autopilot_enabled: true,
      slack_enabled: false,
      updated_at: null,
    };
  }
  return {
    instance_id: row.instance_id,
    exists: true,
    horizon: row.horizon,
    risk_pct: num(row.risk_pct, 0.01),
    max_positions: num(row.max_positions, MAX_POSITIONS),
    capital_inr: num(row.capital_inr, INITIAL_CAPITAL),
    autopilot_enabled: Boolean(row.autopilot_enabled),
    slack_enabled: Boolean(row.slack_enabled),
    updated_at:
      row.updated_at instanceof Date ? row.updated_at.toISOString() : row.updated_at,
  };
}

export async function getWatchlist(
  dateStr?: string
): Promise<import("@/lib/api").WatchlistResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = dateStr
    ? await pool.query(
        `SELECT date::text, symbol, name, sector, trigger, watch_out, already_ran,
                score, label, status, skip_reasons, sources
         FROM watchlist_entries
         WHERE instance_id = $1 AND date = $2::date
         ORDER BY score DESC, symbol ASC`,
        [INSTANCE_ID, dateStr]
      )
    : await pool.query(
        `SELECT date::text, symbol, name, sector, trigger, watch_out, already_ran,
                score, label, status, skip_reasons, sources
         FROM watchlist_entries
         WHERE instance_id = $1
           AND date = (SELECT MAX(date) FROM watchlist_entries WHERE instance_id = $1)
         ORDER BY score DESC, symbol ASC`,
        [INSTANCE_ID]
      );

  const entries: import("@/lib/api").WatchlistEntry[] = rows.map((r) => ({
    date: r.date,
    symbol: r.symbol,
    name: r.name ?? "",
    sector: r.sector ?? "",
    trigger: r.trigger ?? "",
    watch_out: r.watch_out ?? "",
    already_ran: Boolean(r.already_ran),
    score: num(r.score, 0),
    label: r.label ?? "Avoid for now",
    status: r.status ?? "SKIPPED",
    skip_reasons: Array.isArray(r.skip_reasons) ? r.skip_reasons : [],
    sources: Array.isArray(r.sources) ? r.sources : [],
  }));

  return {
    date: entries[0]?.date ?? dateStr ?? null,
    entries,
  };
}

export async function getStockDeepDive(
  symbol: string,
  dateStr?: string
): Promise<import("@/lib/api").StockDeepDiveResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const sym = symbol.trim().toUpperCase();

  const resQuery = dateStr
    ? await pool.query(
        `SELECT date::text, thesis, risks, scores, levels, sources, raw_agents
         FROM research_reports
         WHERE instance_id = $1 AND symbol = $2 AND date = $3::date LIMIT 1`,
        [INSTANCE_ID, sym, dateStr]
      )
    : await pool.query(
        `SELECT date::text, thesis, risks, scores, levels, sources, raw_agents
         FROM research_reports
         WHERE instance_id = $1 AND symbol = $2 ORDER BY date DESC LIMIT 1`,
        [INSTANCE_ID, sym]
      );

  const gateQuery = dateStr
    ? await pool.query(
        `SELECT date::text, rules, outcome, failing_rules
         FROM gate_results
         WHERE instance_id = $1 AND symbol = $2 AND date = $3::date LIMIT 1`,
        [INSTANCE_ID, sym, dateStr]
      )
    : await pool.query(
        `SELECT date::text, rules, outcome, failing_rules
         FROM gate_results
         WHERE instance_id = $1 AND symbol = $2 ORDER BY date DESC LIMIT 1`,
        [INSTANCE_ID, sym]
      );

  const wlQuery = await pool.query(
    `SELECT name, sector FROM watchlist_entries
     WHERE instance_id = $1 AND symbol = $2 ORDER BY date DESC LIMIT 1`,
    [INSTANCE_ID, sym]
  );

  const rRow = resQuery.rows[0] ?? null;
  const gRow = gateQuery.rows[0] ?? null;
  const wlRow = wlQuery.rows[0] ?? null;
  const resolvedDate = rRow?.date ?? gRow?.date ?? dateStr ?? null;

  let evaluations: import("@/lib/api").GateEvaluationItem[] = [];
  if (resolvedDate) {
    try {
      const evalRes = await pool.query(
        `SELECT gate_id, gate_name, status, observed, threshold, inputs, reason
         FROM gate_evaluations
         WHERE instance_id = $1 AND symbol = $2 AND date = $3::date
         ORDER BY CAST(SUBSTRING(gate_id FROM 2) AS INTEGER) ASC, gate_id ASC`,
        [INSTANCE_ID, sym, resolvedDate]
      );
      evaluations = evalRes.rows.map((ev) => ({
        gate_id: String(ev.gate_id ?? ""),
        gate_name: String(ev.gate_name ?? ""),
        status: String(ev.status ?? "FAIL"),
        observed: ev.observed && typeof ev.observed === "object" ? ev.observed : {},
        threshold: ev.threshold && typeof ev.threshold === "object" ? ev.threshold : {},
        inputs: ev.inputs && typeof ev.inputs === "object" ? ev.inputs : {},
        reason: String(ev.reason ?? ""),
      }));
    } catch {
      // Migration 006 may not be applied yet — keep rendering legacy gate_results safely.
      evaluations = [];
    }
  }

  return {
    symbol: sym,
    name: wlRow?.name ?? sym,
    sector: wlRow?.sector ?? "",
    date: resolvedDate,
    research: rRow
      ? {
          thesis: rRow.thesis ?? [],
          risks: rRow.risks ?? [],
          scores: rRow.scores ?? {},
          levels: rRow.levels ?? {},
          sources: rRow.sources ?? [],
          raw_agents: rRow.raw_agents ?? {},
        }
      : null,
    gate: gRow || evaluations.length > 0
      ? {
          outcome: gRow?.outcome ?? (evaluations.every((e) => e.status === "PASS") ? "QUEUED" : "SKIPPED"),
          rules: Array.isArray(gRow?.rules) ? gRow.rules : [],
          failing_rules: Array.isArray(gRow?.failing_rules) ? gRow.failing_rules : [],
          evaluations,
        }
      : null,
  };
}

export async function getRunContext(
  dateStr?: string
): Promise<import("@/lib/api").RunContextSummary | null> {
  assertDatabaseUrl();
  const pool = getPool();
  try {
    const res = dateStr
      ? await pool.query(
          `SELECT date::text, git_sha, agent_models, effective_rules, funnel, updated_at
           FROM run_context
           WHERE instance_id = $1 AND date = $2::date
           LIMIT 1`,
          [INSTANCE_ID, dateStr]
        )
      : await pool.query(
          `SELECT date::text, git_sha, agent_models, effective_rules, funnel, updated_at
           FROM run_context
           WHERE instance_id = $1
           ORDER BY date DESC
           LIMIT 1`,
          [INSTANCE_ID]
        );
    const row = res.rows[0];
    if (!row) return null;
    const rawFunnel = row.funnel && typeof row.funnel === "object" ? row.funnel : {};
    return {
      date: String(row.date),
      git_sha: String(row.git_sha ?? ""),
      agent_models: row.agent_models && typeof row.agent_models === "object" ? row.agent_models : {},
      effective_rules: row.effective_rules && typeof row.effective_rules === "object" ? row.effective_rules : {},
      funnel: {
        scanned: num(rawFunnel.scanned, 0),
        candidates: num(rawFunnel.candidates, 0),
        researched: num(rawFunnel.researched, 0),
        buy_proposals: num(rawFunnel.buy_proposals, 0),
        passed_all_gates: num(rawFunnel.passed_all_gates, 0),
        queued: num(rawFunnel.queued, 0),
        gated_candidates: num(rawFunnel.gated_candidates, 0),
        candidates_with_unknown: num(rawFunnel.candidates_with_unknown, 0),
        unknown_gates: Array.isArray(rawFunnel.unknown_gates) ? rawFunnel.unknown_gates : [],
        per_gate: rawFunnel.per_gate && typeof rawFunnel.per_gate === "object" ? rawFunnel.per_gate : {},
      },
      updated_at:
        row.updated_at instanceof Date ? row.updated_at.toISOString() : row.updated_at ?? null,
    };
  } catch {
    // Migration 006 may not be applied yet.
    return null;
  }
}

export async function getPendingOrders(): Promise<import("@/lib/api").PendingOrder[]> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query(
    `SELECT id, created_date::text, symbol, qty, entry_low, entry_high, stop,
            target1, target2, horizon_days, sector, thesis_summary, score, status, expiry_reason
     FROM pending_orders
     WHERE instance_id = $1 AND status = 'QUEUED'
     ORDER BY created_date DESC, score DESC`,
    [INSTANCE_ID]
  );
  return rows.map((r) => ({
    id: r.id,
    created_date: r.created_date,
    symbol: r.symbol,
    qty: num(r.qty, 0),
    entry_low: num(r.entry_low, 0),
    entry_high: num(r.entry_high, 0),
    stop: num(r.stop, 0),
    target1: num(r.target1, 0),
    target2: num(r.target2, 0),
    horizon_days: num(r.horizon_days, 5),
    sector: r.sector ?? "",
    thesis_summary: r.thesis_summary ?? "",
    score: num(r.score, 0),
    status: r.status ?? "QUEUED",
    expiry_reason: r.expiry_reason ?? null,
  }));
}

export async function getRecentAlerts(
  limit = 10
): Promise<import("@/lib/api").AlertItem[]> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query(
    `SELECT id, created_at, kind, severity, dedupe_key, payload, delivered, error
     FROM alerts
     WHERE instance_id = $1
     ORDER BY created_at DESC LIMIT $2`,
    [INSTANCE_ID, limit]
  );
  return rows.map((r) => ({
    id: r.id,
    created_at:
      r.created_at instanceof Date ? r.created_at.toISOString() : r.created_at,
    kind: r.kind,
    severity: r.severity ?? "INFO",
    dedupe_key: r.dedupe_key,
    payload: r.payload ?? {},
    delivered: Boolean(r.delivered),
    error: r.error ?? null,
  }));
}

export async function getReviewSummary(): Promise<import("@/lib/api").ReviewSummaryResponse> {
  assertDatabaseUrl();
  const pool = getPool();
  const [closedRes, lessonsRes, propsRes, navRes] = await Promise.all([
    pool.query(
      `SELECT realised_pnl_inr, r_multiple FROM positions
       WHERE instance_id = $1 AND is_closed = TRUE`,
      [INSTANCE_ID]
    ),
    pool.query(
      `SELECT id, week_start::text, text, supporting_stats, created_at
       FROM lessons WHERE instance_id = $1 ORDER BY created_at DESC LIMIT 10`,
      [INSTANCE_ID]
    ),
    pool.query(
      `SELECT id, key, current_value, proposed_value, rationale, status, created_at, decided_at
       FROM rule_proposals WHERE instance_id = $1 ORDER BY created_at DESC`,
      [INSTANCE_ID]
    ),
    pool.query(
      `SELECT cumulative_return_pct, nifty50_close
       FROM nav_history WHERE instance_id = $1 ORDER BY date ASC`,
      [INSTANCE_ID]
    ),
  ]);

  const closed = closedRes.rows;
  const n = closed.length;
  const wins = closed.filter((r) => num(r.realised_pnl_inr, 0) > 0).length;
  const hitRate = n > 0 ? Math.round((wins / n) * 1000) / 10 : 0;
  const avgR =
    n > 0
      ? Math.round(
          (closed.reduce((acc, r) => acc + num(r.r_multiple, 0), 0) / n) * 100
        ) / 100
      : 0;

  const navRows = navRes.rows;
  const portRet =
    navRows.length > 0
      ? num(navRows[navRows.length - 1].cumulative_return_pct, 0)
      : 0;
  let niftyRet = 0;
  if (navRows.length >= 2) {
    const startN = num(navRows[0].nifty50_close, 0);
    const endN = num(navRows[navRows.length - 1].nifty50_close, 0);
    if (startN > 0 && endN > 0) {
      niftyRet = Math.round(((endN - startN) / startN) * 10000) / 100;
    }
  }

  let weeklyReport: import("@/lib/api").WeeklyReportSnapshot | null = null;
  try {
    const wrRes = await pool.query(
      `SELECT week_start::text, week_end::text, version, status,
              stats, funnel, blockers, sensitivity, near_misses,
              agents, data_health, performance, config_snapshot, config_diff,
              regime, findings, narrative, report_md, updated_at
       FROM weekly_reports
       WHERE instance_id = $1
       ORDER BY week_start DESC
       LIMIT 1`,
      [INSTANCE_ID]
    );
    const wr = wrRes.rows[0];
    if (wr) {
      weeklyReport = {
        week_start: String(wr.week_start),
        week_end: String(wr.week_end),
        version: String(wr.version ?? "2.0"),
        status: String(wr.status ?? "COMPLETE"),
        stats: wr.stats ?? {},
        funnel: wr.funnel ?? {},
        blockers: wr.blockers ?? {},
        sensitivity: wr.sensitivity ?? {},
        near_misses: wr.near_misses ?? {},
        agents: wr.agents ?? {},
        data_health: wr.data_health ?? {},
        performance: wr.performance ?? {},
        config_snapshot: wr.config_snapshot ?? {},
        config_diff: wr.config_diff ?? {},
        regime: wr.regime ?? {},
        findings: Array.isArray(wr.findings) ? wr.findings : [],
        narrative: wr.narrative ?? null,
        report_md: String(wr.report_md ?? ""),
        updated_at:
          wr.updated_at instanceof Date ? wr.updated_at.toISOString() : wr.updated_at ?? null,
      };
    }
  } catch {
    // Migration 007 may not be applied yet — keep rendering review safely.
    weeklyReport = null;
  }

  return {
    closed_trades: n,
    sample_target: 50,
    hit_rate_pct: hitRate,
    avg_r: avgR,
    portfolio_return_pct: Math.round(portRet * 100) / 100,
    nifty_return_pct: niftyRet,
    lessons: lessonsRes.rows.map((r) => ({
      id: r.id,
      week_start: r.week_start,
      text: r.text,
      supporting_stats: r.supporting_stats ?? {},
      created_at:
        r.created_at instanceof Date ? r.created_at.toISOString() : r.created_at,
    })),
    proposals: propsRes.rows.map((r) => ({
      id: r.id,
      key: r.key,
      current_value: String(r.current_value),
      proposed_value: String(r.proposed_value),
      rationale: r.rationale,
      status: r.status,
      created_at:
        r.created_at instanceof Date ? r.created_at.toISOString() : r.created_at,
      decided_at:
        r.decided_at instanceof Date ? r.decided_at.toISOString() : r.decided_at,
    })),
    weekly_report: weeklyReport,
  };
}


export async function getWalletTransactions(
  limit = 15
): Promise<import("@/lib/api").WalletTransactionItem[]> {
  assertDatabaseUrl();
  const pool = getPool();
  const { rows } = await pool.query(
    `SELECT tx_id, side, amount_inr, balance_after_inr, reference, metadata, created_at
     FROM wallet_transactions
     WHERE instance_id = $1
     ORDER BY created_at DESC
     LIMIT $2`,
    [INSTANCE_ID, limit]
  );
  return rows.map((r) => ({
    tx_id: r.tx_id,
    side: r.side,
    amount_inr: num(r.amount_inr, 0),
    balance_after_inr: num(r.balance_after_inr, 0),
    reference: r.reference ?? "",
    metadata: r.metadata ?? {},
    created_at:
      r.created_at instanceof Date ? r.created_at.toISOString() : r.created_at,
  }));
}
