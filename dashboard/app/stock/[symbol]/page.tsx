import Link from "next/link";
import { Card, EmptyState, PageHeader } from "@polaris-frame/ui";
import { AgentOutputsGrid, type AgentOutputsMap } from "@/components/AgentOutputsGrid";
import { GateChecklist } from "@/components/GateChecklist";
import { LevelsCard } from "@/components/LevelsCard";
import { ScoreBars } from "@/components/ScoreBars";
import { StatusChip } from "@/components/StatusChip";
import { getServerSelectedDate } from "@/lib/server-date";
import { getStockDeepDive } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";
export const revalidate = 60;

export default async function StockDeepDivePage({
  params,
}: {
  params: { symbol: string };
}) {
  const symbol = decodeURIComponent(params.symbol).toUpperCase();
  const selectedDate = getServerSelectedDate();

  let data = null;
  let error: string | null = null;
  try {
    data = await getStockDeepDive(symbol, selectedDate);
  } catch (err) {
    error = err instanceof Error ? err.message : "Database offline";
  }

  const scores = data?.research?.scores ?? {};
  const totalScore = Number(scores.weighted_total ?? 0);
  const label = scores.label ?? "Avoid for now";
  const thesis = data?.research?.thesis ?? [];
  const risks = data?.research?.risks ?? [];
  const invalidation = scores.invalidation ?? [];
  const levels = data?.research?.levels ?? {};
  const sources = data?.research?.sources ?? [];
  const rawAgents = (data?.research?.raw_agents ?? {}) as AgentOutputsMap;
  const hasRawAgents = Boolean(
    rawAgents.news || rawAgents.technical || rawAgents.fundamentals || rawAgents.bull_bear || rawAgents.pm
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title={`${symbol}${data?.name && data.name !== symbol ? ` · ${data.name}` : ""}`}
        badge={{ label: `${totalScore.toFixed(2)} / 5 · ${label}`, tone: totalScore >= 4 ? "success" : totalScore >= 3 ? "info" : "warning" }}
        subtitle={`${data?.sector || "NSE Equity"} · Research date: ${data?.date ?? "—"}`}
        actions={
          <Link
            href="/watchlist"
            className="inline-flex min-h-[44px] items-center border border-black/[0.15] px-4 text-[13px] font-medium text-[#101010] hover:bg-[#f7f7f7]"
          >
            ← Back to Watchlist
          </Link>
        }
      />

      {error ? (
        <Card title="API Offline">
          <p className="text-[13px] text-bear font-mono">{error}</p>
        </Card>
      ) : !data?.research && !data?.gate ? (
        <Card title="Deep Dive">
          <EmptyState
            title="FLAT"
            description={`No research report or gate evaluation recorded for ${symbol} yet.`}
          />
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="Thesis" subtitle="Up to 3 sourced claims">
              {thesis.length === 0 ? (
                <p className="text-[13px] text-[#616161]">No thesis bullets recorded.</p>
              ) : (
                <ul className="space-y-2.5 text-[13px] text-[#101010]">
                  {thesis.map((t, i) => (
                    <li key={i} className="border-l-2 border-[#101010] pl-3">
                      <div>{t.claim}</div>
                      <div className="mt-0.5 text-[12px] text-[#616161] font-mono">
                        {t.as_of_date ? `${t.as_of_date} · ` : ""}
                        {t.source_url && t.source_url !== "unverified" ? (
                          <a
                            href={t.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="underline"
                          >
                            Source
                          </a>
                        ) : (
                          "unverified"
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card
              title="Levels & Sizing"
              subtitle="Deterministic Python levels from OHLCV & profile risk"
            >
              <LevelsCard levels={levels} />
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card
              title="Scorecard"
              subtitle={`Weighted total: ${totalScore.toFixed(2)} / 5 (${label})`}
            >
              <ScoreBars scores={scores} />
            </Card>

            <Card
              title="What Would Make This Thesis Wrong"
              subtitle="Risks & explicit invalidation triggers"
            >
              <div className="space-y-4 text-[13px]">
                <div>
                  <div className="text-[12px] font-semibold uppercase tracking-wider text-[#616161] mb-1.5">
                    Key risks
                  </div>
                  {risks.length === 0 ? (
                    <p className="text-[#616161]">None listed.</p>
                  ) : (
                    <ul className="list-disc pl-5 space-y-1 text-[#101010]">
                      {risks.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  )}
                </div>
                <div>
                  <div className="text-[12px] font-semibold uppercase tracking-wider text-[#616161] mb-1.5">
                    Invalidation
                  </div>
                  {invalidation.length === 0 ? (
                    <p className="text-[#616161]">None listed.</p>
                  ) : (
                    <ul className="list-disc pl-5 space-y-1 text-bear">
                      {invalidation.map((inv, i) => (
                        <li key={i}>{inv}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </Card>
          </div>

          <Card
            title="Autopilot Gate"
            subtitle="Deterministic 14-rule checklist — explains why the trade was queued or skipped"
            actions={
              data.gate?.outcome ? <StatusChip status={data.gate.outcome} /> : undefined
            }
          >
            <GateChecklist
              outcome={data.gate?.outcome ?? "SKIPPED"}
              rules={data.gate?.rules ?? []}
              evaluations={data.gate?.evaluations ?? []}
            />
          </Card>

          {hasRawAgents && (
            <Card
              title="Agent Research & Debate"
              subtitle="Per-agent LLM reasoning behind the thesis, scorecard, and trade proposal"
            >
              <AgentOutputsGrid outputs={rawAgents} />
            </Card>
          )}

          {sources.length > 0 && (
            <Card title="Sources">
              <ul className="space-y-1 text-[12px] font-mono text-[#616161]">
                {sources.map((s, i) => (
                  <li key={i}>
                    <a href={s} target="_blank" rel="noreferrer" className="underline">
                      {s}
                    </a>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
