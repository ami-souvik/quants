/**
 * Shared response types, Indian formatting helpers, and client-side fetchers
 * for Next.js Route Handlers (/api/logs/*, /api/report).
 *
 * Server Components should import directly from "@/lib/supabase-data".
 */

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers ?? {}),
    },
  });

  if (!res.ok) {
    throw new Error(`API ${path} returned ${res.status}: ${await res.text()}`);
  }
  return res.json() as Promise<T>;
}

// ─── Response types (mirrors api/schemas.py) ─────────────────────────────────

export interface HealthResponse {
  status: string;
  last_run: string | null;
  paper_mode: boolean;
  circuit_breakers_active: string[];
  daily_llm_cost_usd: number;
  environment: string;
  version: string;
  autopilot_enabled?: boolean;
  queued_orders_count?: number;
  instance_id?: string;
  is_mock?: boolean;
}

export interface PositionResponse {
  ticker: string;
  qty: number;
  avg_price: number;
  days_held: number;
  current_price: number | null;
  unrealized_pnl_inr: number | null;
  unrealized_pnl_pct: number | null;
  stop_loss_price: number;
  target_price: number;
  kill_conditions: string[];
  entry_date: string;
  horizon_days: number;
  sector: string;
  status?: string;
  entry_fill_date?: string | null;
}

export interface PositionsResponse {
  positions: PositionResponse[];
  open_count: number;
  max_positions: number;
  cash_inr: number;
  equity_value_inr: number;
  nav_inr: number;
}

// ─── Logs ─────────────────────────────────────────────────────────────────────

export interface LogLine {
  timestamp: string;
  level: "INFO" | "WARNING" | "ERROR" | "CRITICAL" | "DEBUG";
  logger: string;
  message: string;
  raw: string;
}

export interface LogsResponse {
  date: string;
  lines: LogLine[];
  total: number;
  has_error: boolean;
}

export interface LogSession {
  key: string;
  run_datetime: string;
  size_bytes: number;
  last_modified: string;
  line_count: number;
  error_count: number;
  warning_count: number;
  has_error: boolean;
}

export interface LogSessionsResponse {
  date: string;
  sessions: LogSession[];
  total: number;
}

export interface LogSessionDetailResponse {
  key: string;
  run_datetime: string;
  lines: LogLine[];
  total: number;
  error_count: number;
  warning_count: number;
  has_error: boolean;
}

export interface AgentDecisionDetail {
  agent: string;
  model: string | null;
  sentiment_score: number | null;
  sentiment_label: string | null;
  key_events: string[];
  data_quality: string | null;
  technical_signal: string | null;
  trend: string | null;
  momentum: string | null;
  volume_signal: string | null;
  suggested_stop_loss_pct: number | null;
  suggested_target_pct: number | null;
  fundamental_bias: string | null;
  valuation: string | null;
  institutional_flow: string | null;
  macro_tailwind: boolean | null;
  red_flags: string[];
  bull_thesis: string[];
  bear_thesis: string[];
  debate_winner: string | null;
  conviction_delta: number | null;
  key_risk: string | null;
  decision: string | null;
  quantity_shares: number | null;
  estimated_trade_value_inr: number | null;
  horizon_days: number | null;
  target_price: number | null;
  stop_loss_price: number | null;
  primary_thesis: string | null;
  agent_agreement: string | null;
  estimated_cost_bps: number | null;
  risk_reward_ratio: number | null;
  confidence: number | null;
  reasoning: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
  schema_valid: boolean | null;
  retry_count: number | null;
}

export interface SimulatedFill {
  side: string;
  qty: number;
  fill_price: number;
  trade_value_inr: number;
  simulated_cost_inr: number;
  simulated_cost_bps: number;
  slippage_bps: number;
}

export interface DecisionResponse {
  ticker: string;
  date: string;
  pm_decision: string | null;
  pm_confidence: number | null;
  pm_reasoning: string | null;
  agent_agreement: string | null;
  news_sentiment: string | null;
  technical_signal: string | null;
  fundamental_bias: string | null;
  debate_winner: string | null;
  estimated_cost_bps: number | null;
  risk_reward_ratio: number | null;
  skip_reason: string | null;
  actual_fill: SimulatedFill | null;
  agents: AgentDecisionDetail[];
}

export interface DecisionsResponse {
  date: string;
  decisions: DecisionResponse[];
  total: number;
}

export interface BenchmarkPoint { date: string; nav: number; }

export interface BenchmarkComparison {
  nifty50_tri: BenchmarkPoint[];
  equal_weight: BenchmarkPoint[];
  momentum_5d: BenchmarkPoint[];
  mean_reversion_5d: BenchmarkPoint[];
  buy_and_hold: BenchmarkPoint[];
}

export interface MetricsSummaryResponse {
  nav: number;
  initial_capital_inr: number;
  cumulative_return_pct: number;
  daily_return_pct: number;
  sharpe: number;
  sortino: number;
  max_drawdown_pct: number;
  current_drawdown_pct: number;
  win_rate: number;
  profit_factor: number;
  avg_win_loss_ratio: number;
  total_trades: number;
  total_llm_cost_usd: number;
  days_running: number;
  data_warning: string | null;
  benchmark_comparison: BenchmarkComparison;
}

export interface DailyNavPoint {
  date: string;
  nav: number;
  daily_return_pct: number;
  nifty_return_pct: number;
  drawdown_pct: number;
  llm_cost_usd: number;
  open_positions: number;
}

export interface DailyNavResponse {
  points: DailyNavPoint[];
  from_date: string | null;
  to_date: string | null;
}

export interface AgentHitRate {
  agent: string;
  hit_rate: number;
  n_calls: number;
  avg_confidence: number;
}

export interface AgentCostBreakdown {
  agent: string;
  model: string;
  total_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  call_count: number;
}

export interface PerformanceAnalyticsResponse {
  sharpe: number;
  sortino: number;
  max_drawdown_pct: number;
  win_rate: number;
  profit_factor: number;
  agent_hit_rates: AgentHitRate[];
  agent_cost_breakdown: AgentCostBreakdown[];
  benchmark_comparison: BenchmarkComparison;
  statistical_warning: string;
}

// ─── Daily Report ─────────────────────────────────────────────────────────────

export interface ReportMacro {
  nifty_close: number;
  nifty_1d_pct: number;
  nifty_5d_pct: number;
  rbi_rate: number;
  usd_inr: number;
  fii_net_buy_cr: number;
  dii_net_buy_cr: number;
  fii_dii_source: string;
}

export interface ReportSummary {
  tickers_total: number;
  tickers_completed: number;
  tickers_skipped: number;
  tickers_errored: number;
  decision_counts: Record<string, number>;
  total_llm_cost_usd: number;
  schema_errors: number;
  nav_inr: number;
  cash_inr: number;
  daily_return_pct: number;
  cumulative_return_pct: number;
  drawdown_pct: number;
  open_positions: number;
}

export interface ReportTickerTokens {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface ReportTicker {
  ticker: string;
  company_name: string;
  sector: string;
  status: "completed" | "skipped" | "errored";
  skip_reason: string | null;
  errors: string[];
  processing_time_ms: number;
  close_price: number;
  pct_change_1d: number;
  news_output: Record<string, unknown> | null;
  technical_output: Record<string, unknown> | null;
  fundamentals_output: Record<string, unknown> | null;
  bull_bear_output: Record<string, unknown> | null;
  pm_output: Record<string, unknown> | null;
  simulated_fill: Record<string, unknown> | null;
  tokens_used: Record<string, ReportTickerTokens>;
  ticker_cost_usd: number;
}

export interface DailyReportResponse {
  run_date: string;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number;
  macro: ReportMacro;
  summary: ReportSummary;
  run_errors: string[];
  tickers: ReportTicker[];
}

// ─── API functions ────────────────────────────────────────────────────────────

export const api = {
  logSessions: (date?: string) =>
    apiFetch<LogSessionsResponse>(`/api/logs/sessions${date ? `?date=${date}` : ""}`),

  logSession: (key: string) =>
    apiFetch<LogSessionDetailResponse>(`/api/logs/session?key=${encodeURIComponent(key)}`),

  report: (date?: string) =>
    apiFetch<DailyReportResponse>(`/api/report${date ? `?date=${date}` : ""}`),
};

// ─── Indian number formatting helpers ────────────────────────────────────────

/** Format a number in Indian lakh/crore notation with ₹ prefix. */
export function formatINR(value: number, decimals = 0): string {
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 1_00_00_000) {
    return `${sign}₹${(abs / 1_00_00_000).toFixed(2)} Cr`;
  }
  if (abs >= 1_00_000) {
    return `${sign}₹${(abs / 1_00_000).toFixed(2)} L`;
  }
  return `${sign}₹${abs.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

/** Format a percentage with sign and fixed decimals. */
export function formatPct(value: number, decimals = 2): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(decimals)}%`;
}

/** Return Tailwind colour class based on positive/negative value. */
export function pnlColor(value: number): string {
  if (value > 0) return "text-bull";
  if (value < 0) return "text-bear";
  return "text-subtle";
}

/** Map a PM decision string to a badge colour class. */
export function decisionColor(decision: string | null): string {
  switch (decision) {
    case "BUY": return "bg-bull/20 text-bull";
    case "EXIT":
    case "SELL": return "bg-bear/20 text-bear";
    case "HOLD": return "bg-gold/20 text-gold";
    case "SKIP": return "bg-muted/20 text-subtle";
    default: return "bg-muted/20 text-subtle";
  }
}


// ─── Autopilot v1 Types ───────────────────────────────────────────────────────

export type HorizonType = "swing" | "positional" | "long_term";

export interface InvestorProfile {
  instance_id: string;
  exists: boolean;
  horizon: HorizonType;
  risk_pct: number;
  max_positions: number;
  capital_inr: number;
  autopilot_enabled: boolean;
  slack_enabled: boolean;
  updated_at?: string | null;
}

export interface WatchlistEntry {
  date: string;
  symbol: string;
  name: string;
  sector: string;
  trigger: string;
  watch_out: string;
  already_ran: boolean;
  score: number;
  label: string;
  status: string;
  skip_reasons: string[];
  sources: string[];
}

export interface WatchlistResponse {
  date: string | null;
  entries: WatchlistEntry[];
}

export interface PendingOrder {
  id?: number;
  created_date: string;
  symbol: string;
  qty: number;
  entry_low: number;
  entry_high: number;
  stop: number;
  target1: number;
  target2: number;
  horizon_days: number;
  sector: string;
  thesis_summary: string;
  score: number;
  status: string;
  expiry_reason?: string | null;
}

export interface GateRuleItem {
  id: string;
  name: string;
  passed: boolean;
  detail: string;
}

export interface GateEvaluationItem {
  gate_id: string;
  gate_name: string;
  status: "PASS" | "FAIL" | "UNKNOWN" | string;
  observed: Record<string, unknown>;
  threshold: Record<string, unknown>;
  inputs: Record<string, unknown>;
  reason: string;
}

export interface RunContextFunnel {
  scanned: number;
  candidates: number;
  researched: number;
  buy_proposals: number;
  passed_all_gates: number;
  queued: number;
  gated_candidates: number;
  candidates_with_unknown: number;
  unknown_gates: string[];
  per_gate: Record<string, { PASS: number; FAIL: number; UNKNOWN: number }>;
}

export interface RunContextSummary {
  date: string;
  git_sha: string;
  agent_models: Record<string, unknown>;
  effective_rules: Record<string, unknown>;
  funnel: RunContextFunnel;
  updated_at?: string | null;
}

export interface StockDeepDiveResponse {
  symbol: string;
  name: string;
  sector: string;
  date: string | null;
  research: {
    thesis?: Array<{ claim: string; source_url: string; as_of_date: string }>;
    risks?: string[];
    scores?: {
      weighted_total?: number;
      label?: string;
      business_quality?: { score: number; reason: string };
      growth?: { score: number; reason: string };
      balance_sheet?: { score: number; reason: string };
      valuation?: { score: number; reason: string };
      technical_setup?: { score: number; reason: string };
      catalyst_context?: { score: number; reason: string };
      invalidation?: string[];
    };
    levels?: {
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
    sources?: string[];
    raw_agents?: Record<string, unknown>;
  } | null;
  gate: {
    outcome?: string;
    rules?: GateRuleItem[];
    failing_rules?: string[];
    evaluations?: GateEvaluationItem[];
  } | null;
}

export interface AlertItem {
  id?: number;
  created_at: string | null;
  kind: string;
  severity: "INFO" | "ACTION" | "URGENT" | string;
  dedupe_key: string;
  payload: Record<string, unknown>;
  delivered: boolean;
  error?: string | null;
}

export interface LessonItem {
  id?: number;
  week_start: string;
  text: string;
  supporting_stats: Record<string, unknown>;
  created_at?: string | null;
}

export interface RuleProposalItem {
  id: number;
  key: string;
  current_value: string;
  proposed_value: string;
  rationale: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | string;
  evidence?: Record<string, unknown>;
  created_at?: string | null;
  decided_at?: string | null;
}

export interface WeeklyReportSnapshot {
  week_start: string;
  week_end: string;
  version: string;
  status: string;
  stats: Record<string, unknown>;
  funnel: Record<string, unknown>;
  blockers: Record<string, unknown>;
  sensitivity: Record<string, unknown>;
  near_misses: Record<string, unknown>;
  agents: Record<string, unknown>;
  data_health: Record<string, unknown>;
  performance: Record<string, unknown>;
  config_snapshot: Record<string, unknown>;
  config_diff: Record<string, unknown>;
  regime: Record<string, unknown>;
  findings: Array<Record<string, unknown>>;
  narrative?: { generated?: boolean; label?: string; model?: string; text?: string } | null;
  report_md?: string;
  updated_at?: string | null;
}

export interface ReviewSummaryResponse {
  closed_trades: number;
  sample_target: number;
  hit_rate_pct: number;
  avg_r: number;
  portfolio_return_pct: number;
  nifty_return_pct: number;
  lessons: LessonItem[];
  proposals: RuleProposalItem[];
  weekly_report: WeeklyReportSnapshot | null;
}


export interface WalletTransactionItem {
  tx_id: string;
  side: "DEBIT" | "CREDIT" | string;
  amount_inr: number;
  balance_after_inr: number;
  reference: string;
  metadata: Record<string, unknown>;
  created_at: string | null;
}
