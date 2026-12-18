"use client";

import { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import {
  Badge,
  Card,
  EmptyState,
  PageHeader,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@polaris-frame/ui";
import { AgentOutputsGrid } from "@/components/AgentOutputsGrid";
import { DateNavButtons } from "@/components/DateNavButtons";
import { StatTile } from "@/components/StatTile";
import { useSelectedDate } from "@/lib/date-state";
import {
  api,
  formatINR,
  pnlColor,
  type DailyReportResponse,
  type ReportTicker,
} from "@/lib/api";

function fmtIst(iso: string | null | undefined): string {
  if (!iso) return "—";
  return (
    new Date(iso).toLocaleString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    }) + " IST"
  );
}

function fmtDuration(s: number): string {
  if (s < 60) return `${s.toFixed(0)}s`;
  return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

function signed(v: number, decimals = 2): string {
  return (v >= 0 ? "+" : "") + v.toFixed(decimals) + "%";
}

function decisionTone(d: string): "success" | "critical" | "neutral" | "info" | "warning" {
  const up = d.toUpperCase();
  if (up === "BUY") return "success";
  if (up === "SELL" || up === "EXIT") return "critical";
  if (up === "SKIP") return "warning";
  if (up === "HOLD") return "neutral";
  return "info";
}

function KVRow({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-black/[0.06] py-1.5 text-[12.5px] last:border-b-0">
      <span className="shrink-0 text-[#616161]">{k}</span>
      <span className="font-mono text-[#101010]">{v}</span>
    </div>
  );
}

function TickerDetailRow({ t }: { t: ReportTicker }) {
  const pm = t.pm_output as Record<string, unknown> | null;
  const decision = (pm?.decision as string) ?? (t.skip_reason ? "SKIP" : "—");
  const hasErrors = t.errors.length > 0;
  const totalTokens = Object.values(t.tokens_used).reduce(
    (s, v) => s + v.input_tokens + v.output_tokens,
    0
  );

  return (
    <details
      className={`group border-l-2 ${
        hasErrors
          ? "border-l-bear"
          : t.status === "skipped"
          ? "border-l-black/[0.15]"
          : "border-l-bull/40"
      }`}
    >
      <summary className="flex cursor-pointer list-none flex-col gap-2 px-3 py-2.5 hover:bg-[#f7f7f7] sm:flex-row sm:items-center sm:justify-between [&::-webkit-details-marker]:hidden">
        <div className="flex flex-wrap items-center gap-3">
          <div className="w-28 shrink-0">
            <div className="font-mono text-[13px] font-semibold text-[#101010]">
              {t.ticker}
            </div>
            <div className="truncate text-[11.5px] text-[#616161]">
              {t.company_name}
              {t.sector ? ` · ${t.sector}` : ""}
            </div>
          </div>

          <div className="w-28 shrink-0 font-mono text-[12px]">
            <span className="text-[#101010]">{formatINR(t.close_price)}</span>{" "}
            <span className={pnlColor(t.pct_change_1d)}>
              {signed(t.pct_change_1d)}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {decision !== "—" && (
              <Badge tone={decisionTone(decision)}>{decision}</Badge>
            )}
            {t.status === "skipped" && t.skip_reason && (
              <Badge tone="warning">SKIP · {t.skip_reason}</Badge>
            )}
            {hasErrors && (
              <Badge tone="critical">
                {t.errors.length} error{t.errors.length > 1 ? "s" : ""}
              </Badge>
            )}
          </div>
        </div>

        <div className="flex items-center gap-3 font-mono text-[11.5px] text-[#616161]">
          <span>${t.ticker_cost_usd.toFixed(4)}</span>
          <span>{(t.processing_time_ms / 1000).toFixed(1)}s</span>
          {totalTokens > 0 && (
            <span className="hidden md:inline">
              {totalTokens.toLocaleString()} tok
            </span>
          )}
          <span className="select-none text-[11px] text-[#8a8a8a] transition-transform group-open:rotate-180">
            ▾
          </span>
        </div>
      </summary>

      <div className="space-y-3 border-t border-black/[0.06] bg-[#fafafa] px-3 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-mono text-[11.5px] text-[#616161]">
            Status: <span className="font-semibold text-[#101010]">{t.status.toUpperCase()}</span>
            {t.skip_reason ? ` · Reason: ${t.skip_reason}` : ""}
          </div>
          <Link
            href={`/stock/${encodeURIComponent(t.ticker)}`}
            className="inline-flex min-h-[36px] items-center border border-black/[0.15] bg-white px-3 text-[12px] font-medium text-[#101010] hover:bg-[#f7f7f7]"
          >
            Open deep dive →
          </Link>
        </div>

        {hasErrors && (
          <div className="border border-bear/30 bg-bear/5 p-3">
            <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-bear">
              Errors
            </div>
            <div className="space-y-1 font-mono text-[11.5px] text-bear">
              {t.errors.map((e, i) => (
                <div key={i} className="break-all">
                  {i + 1}. {e}
                </div>
              ))}
            </div>
          </div>
        )}

        <AgentOutputsGrid
          outputs={{
            news: t.news_output,
            technical: t.technical_output,
            fundamentals: t.fundamentals_output,
            bull_bear: t.bull_bear_output,
            pm: t.pm_output,
          }}
        />

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {t.simulated_fill && (
            <div className="border border-bull/30 bg-white p-3">
              <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-wider text-bull">
                Fill Record
              </div>
              {Object.entries(t.simulated_fill).map(([k, v]) => (
                <KVRow key={k} k={k} v={String(v)} />
              ))}
            </div>
          )}

          {Object.keys(t.tokens_used).length > 0 && (
            <div className="border border-black/[0.08] bg-white p-3">
              <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-wider text-[#616161]">
                Token Usage
              </div>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Agent</TableHead>
                    <TableHead align="right">In</TableHead>
                    <TableHead align="right">Out</TableHead>
                    <TableHead align="right">Cost</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {Object.entries(t.tokens_used).map(([agent, tok]) => (
                    <TableRow key={agent}>
                      <TableCell className="text-[12px] text-[#101010]">{agent}</TableCell>
                      <TableCell align="right" numeric className="font-mono text-[12px]">
                        {tok.input_tokens.toLocaleString()}
                      </TableCell>
                      <TableCell align="right" numeric className="font-mono text-[12px]">
                        {tok.output_tokens.toLocaleString()}
                      </TableCell>
                      <TableCell align="right" numeric className="font-mono text-[12px]">
                        ${tok.cost_usd.toFixed(5)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </div>
      </div>
    </details>
  );
}

export default function ReportPage() {
  const date = useSelectedDate();
  const [report, setReport] = useState<DailyReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (d: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.report(d);
      setReport(data);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Failed to load report";
      if (!msg.includes("404") && !msg.toLowerCase().includes("no report")) {
        setError(msg);
      }
      setReport(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(date);
  }, [date, load]);

  const s = report?.summary;
  const hasRunErrors = (report?.run_errors?.length ?? 0) > 0;
  const hasAnyError =
    hasRunErrors || (report?.tickers ?? []).some((t) => t.errors.length > 0);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Daily Run Report"
        badge={
          report
            ? {
                label: hasAnyError ? "ERRORS DETECTED" : "RUN HEALTH",
                tone: hasAnyError ? "critical" : "success",
              }
            : { label: "OPS TRACE", tone: "info" }
        }
        subtitle={`Execution health, macro context, costs, and per-ticker trace for ${date}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <DateNavButtons />
            <Link
              href="/watchlist"
              className="inline-flex min-h-[44px] items-center border border-black/[0.15] px-4 text-[13px] font-medium text-[#101010] hover:bg-[#f7f7f7]"
            >
              View Watchlist →
            </Link>
          </div>
        }
      />

      {loading && (
        <Card title="Daily Run">
          <p className="py-8 text-center text-[13px] text-[#616161]">
            Loading report…
          </p>
        </Card>
      )}

      {!loading && error && (
        <Card title="API Offline">
          <p className="font-mono text-[13px] text-bear">{error}</p>
        </Card>
      )}

      {!loading && !error && !report && (
        <Card title="Daily Run">
          <EmptyState
            title="FLAT"
            description={`No daily report recorded for ${date}. Run the daily pipeline or select a different date.`}
          />
        </Card>
      )}

      {!loading && report && (
        <div className="space-y-4">
          {hasRunErrors && (
            <Card title="Run-Level Errors">
              <div className="border-l-2 border-l-bear bg-bear/5 p-3 font-mono text-[12px] text-bear">
                {report.run_errors.map((e, i) => (
                  <div key={i}>
                    {i + 1}. {e}
                  </div>
                ))}
              </div>
            </Card>
          )}

          <Card
            title="Run Summary"
            subtitle={`Started ${fmtIst(report.started_at)} · Duration ${fmtDuration(
              report.duration_seconds
            )}`}
          >
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              <StatTile
                label="NAV"
                value={formatINR(s?.nav_inr ?? 0)}
                sub={signed(s?.daily_return_pct ?? 0)}
                subClassName={pnlColor(s?.daily_return_pct ?? 0)}
              />
              <StatTile
                label="Cum. Return"
                value={signed(s?.cumulative_return_pct ?? 0)}
                sub={`DD ${(s?.drawdown_pct ?? 0).toFixed(2)}%`}
                subClassName={pnlColor(-(s?.drawdown_pct ?? 0))}
              />
              <StatTile
                label="LLM Cost"
                value={`$${(s?.total_llm_cost_usd ?? 0).toFixed(4)}`}
                sub={`${s?.schema_errors ?? 0} schema err`}
                subClassName={(s?.schema_errors ?? 0) > 0 ? "text-bear" : "text-[#616161]"}
              />
              <StatTile
                label="Duration"
                value={fmtDuration(report.duration_seconds)}
                sub={fmtIst(report.started_at)}
              />
              <StatTile
                label="Tickers"
                value={s?.tickers_total ?? 0}
                sub={`${s?.tickers_completed ?? 0} ok · ${s?.tickers_skipped ?? 0} skip · ${s?.tickers_errored ?? 0} err`}
                subClassName={(s?.tickers_errored ?? 0) > 0 ? "text-bear" : "text-[#616161]"}
              />
              <StatTile
                label="Open Positions"
                value={s?.open_positions ?? 0}
                sub={`${formatINR(s?.cash_inr ?? 0)} cash`}
              />
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="Proposal Counts" subtitle="PM proposals recorded in this run">
              <div className="flex flex-wrap gap-2">
                {Object.entries(s?.decision_counts ?? {}).length === 0 ? (
                  <p className="text-[13px] text-[#616161]">No proposals recorded.</p>
                ) : (
                  Object.entries(s?.decision_counts ?? {}).map(([d, n]) => (
                    <Badge key={d} tone={decisionTone(d)}>
                      {d} × {n}
                    </Badge>
                  ))
                )}
              </div>
            </Card>

            <Card title="Macro Context" subtitle="Market & institutional snapshot">
              <div className="grid grid-cols-1 gap-x-8 sm:grid-cols-2">
                <KVRow
                  k="Nifty 50"
                  v={report.macro.nifty_close.toLocaleString("en-IN")}
                />
                <KVRow k="Nifty 1d" v={signed(report.macro.nifty_1d_pct)} />
                <KVRow
                  k="FII Net"
                  v={`₹${report.macro.fii_net_buy_cr.toFixed(0)} Cr`}
                />
                <KVRow
                  k="DII Net"
                  v={`₹${report.macro.dii_net_buy_cr.toFixed(0)} Cr`}
                />
                <KVRow k="USD / INR" v={report.macro.usd_inr.toFixed(2)} />
                <KVRow k="RBI Rate" v={`${report.macro.rbi_rate}%`} />
              </div>
            </Card>
          </div>

          <Card
            title="Pipeline Trace"
            subtitle={`${report.tickers.length} ticker${
              report.tickers.length !== 1 ? "s" : ""
            } traced · click any row to expand agent outputs, errors, and token usage`}
            actions={hasAnyError ? <Badge tone="critical">Has Errors</Badge> : undefined}
          >
            {report.tickers.length === 0 ? (
              <EmptyState
                title="FLAT"
                description="No ticker executions recorded for this date."
              />
            ) : (
              <div className="divide-y divide-black/[0.08] border border-black/[0.08]">
                {report.tickers.map((t) => (
                  <TickerDetailRow key={t.ticker} t={t} />
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
