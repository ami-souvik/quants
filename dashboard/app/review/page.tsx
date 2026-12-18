import { Card, EmptyState, KpiCard, KpiGrid, PageHeader } from "@polaris-frame/ui";
import { CopyAnalysisButton } from "@/components/CopyAnalysisButton";
import { LessonList } from "@/components/LessonList";
import { ProposalCard } from "@/components/ProposalCard";
import { StatusChip } from "@/components/StatusChip";
import { getReviewSummary } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";
export const revalidate = 60;

type AnyRecord = Record<string, unknown>;

function asArr(v: unknown): AnyRecord[] {
  return Array.isArray(v) ? (v as AnyRecord[]) : [];
}

function asObj(v: unknown): AnyRecord {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as AnyRecord) : {};
}

function fmtNum(v: unknown, decimals = 2): string {
  const n = Number(v);
  if (!Number.isFinite(n)) return "—";
  return n.toFixed(decimals);
}

function fmtPct(v: unknown, decimals = 1): string {
  if (v === null || v === undefined) return "—";
  const n = Number(v);
  if (!Number.isFinite(n)) return "—";
  return `${n >= 0 ? "+" : ""}${n.toFixed(decimals)}%`;
}

export default async function ReviewPage() {
  let summary = null;
  let error: string | null = null;

  try {
    summary = await getReviewSummary();
  } catch (err) {
    error = err instanceof Error ? err.message : "Database offline";
  }

  const wr = summary?.weekly_report ?? null;
  const funnel = asObj(wr?.funnel);
  const funnelStages = asArr(funnel.stages);
  const biggestDrop = asObj(funnel.biggest_drop);
  const blockers = asObj(wr?.blockers);
  const blockerRules = asArr(blockers.rules);
  const commonPairs = asArr(blockers.common_pairs);
  const sensitivityRules = asObj(asObj(wr?.sensitivity).rules);
  const nearMisses = asObj(wr?.near_misses);
  const nearMissCohorts = asArr(nearMisses.cohorts);
  const agents = asObj(wr?.agents);
  const dataHealth = asObj(wr?.data_health);
  const healthDays = asArr(dataHealth.per_day);
  const perf = asObj(wr?.performance);
  const evalClock = asObj(perf.eval_clock);
  const engActions = asArr(perf.engineering_actions);
  const verdict = String(perf.verdict ?? "");
  const regime = asObj(wr?.regime);
  const configDiff = asObj(wr?.config_diff);
  const configChanges = asArr(configDiff.changes);
  const findings = asArr(wr?.findings);

  const maxStageCount = funnelStages.reduce(
    (acc, s) => Math.max(acc, Number(s.count ?? 0)),
    1
  );

  const closedTrades = summary?.closed_trades ?? 0;
  const sampleTarget = summary?.sample_target ?? 50;
  const tradePct = Math.min(100, Math.round((closedTrades / sampleTarget) * 100));
  const daysElapsed = Number(evalClock.trading_days_elapsed ?? 0);
  const daysTarget = Number(evalClock.target_days ?? 60);
  const dayPct = Math.min(100, Math.round((daysElapsed / daysTarget) * 100));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeader
          title="Weekly Review"
          badge={{ label: "DIAGNOSTIC REPORT", tone: "info" }}
          subtitle={
            wr
              ? `Week of ${wr.week_start} to ${wr.week_end} · runs Saturday 10:13 IST · deterministic Python`
              : "Saturday 10:13 IST diagnostic review, funnel blockers, counterfactuals, and rule proposals"
          }
        />
        {summary && (
          <div className="pt-1">
            <CopyAnalysisButton data={wr ?? summary} />
          </div>
        )}
      </div>

      {error || !summary ? (
        <Card title="Database Offline">
          <p className="text-[13px] text-bear font-mono">{error ?? "Unable to load review"}</p>
        </Card>
      ) : (
        <>
          {/* 1. Verdict Banner */}
          <Card
            title={verdict ? `Verdict: ${verdict}` : "Verdict Pending"}
            subtitle={
              wr
                ? `Report v${wr.version} · ${wr.status}${perf.summary_note ? ` · ${String(perf.summary_note)}` : ""}`
                : "No weekly_reports snapshot yet — appears after the next Saturday 10:13 IST run."
            }
          >
            {!wr ? (
              <EmptyState
                title="NO DIAGNOSTIC REPORT YET"
                description="Run `python -m trader.weekly_review` (Saturday 10:13 IST) after migration 007 to populate full diagnostics."
              />
            ) : (
              <div className="space-y-2">
                {wr.narrative?.text && (
                  <div className="border border-black/[0.08] bg-[#f7f7f7] p-3 text-[13px] text-[#101010]">
                    <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-[#616161]">
                      {wr.narrative.label ?? "Generated narrative (non-authoritative)"}
                    </div>
                    <p>{wr.narrative.text}</p>
                  </div>
                )}
                {regime.label ? (
                  <div className="text-[12px] font-mono text-[#616161]">
                    Market regime context: <span className="text-[#101010]">{String(regime.label)}</span>
                    {regime.pct_above_50d_sma != null ? ` · ${String(regime.pct_above_50d_sma)}% above 50D SMA` : ""}
                    {regime.pct_at_20d_high != null ? ` · ${String(regime.pct_at_20d_high)}% at 20D high` : ""}
                    {regime.median_volume_ratio != null ? ` · median vol ${String(regime.median_volume_ratio)}x` : ""}
                  </div>
                ) : null}
              </div>
            )}
          </Card>

          {/* 2. Findings List & Separate Engineering Action Items */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <Card title="Ranked Findings" subtitle="Deterministic triggers sorted by severity">
                {findings.length === 0 ? (
                  <EmptyState
                    title="NO FINDINGS"
                    description="Findings populate automatically when weekly_review runs."
                  />
                ) : (
                  <div className="divide-y divide-black/[0.08] border border-black/[0.08]">
                    {findings.map((f, i) => (
                      <div key={`${String(f.id ?? i)}-${i}`} className="p-3.5 space-y-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono text-[12px] font-semibold text-[#101010]">
                            {String(f.id ?? "FINDING")} — {String(f.title ?? "")}
                          </span>
                          <StatusChip status={String(f.severity ?? "INFO")} />
                        </div>
                        <p className="text-[12px] text-[#616161]">{String(f.evidence ?? "")}</p>
                        {f.suggested_action ? (
                          <p className="text-[12px] text-[#101010]">Next: {String(f.suggested_action)}</p>
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </div>

            <Card title="Engineering Action Items" subtitle="Data/ops issues — never rule changes">
              {engActions.length === 0 ? (
                <EmptyState
                  title="NO OPS ACTIONS"
                  description="Data failures, run gaps, and elevated LLM fallbacks surface here."
                />
              ) : (
                <div className="space-y-2.5">
                  {engActions.map((ea, i) => (
                    <div key={`${String(ea.id ?? i)}-${i}`} className="border border-black/[0.08] p-3 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-semibold text-[#101010]">
                          {String(ea.area ?? "Ops")}
                        </span>
                        <StatusChip status={String(ea.severity ?? "WARN")} />
                      </div>
                      <p className="text-[12px] text-[#101010]">{String(ea.summary ?? "")}</p>
                      <p className="text-[11px] text-[#616161]">{String(ea.detail ?? "")}</p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {/* 3. Funnel */}
          <Card
            title="Pipeline Funnel"
            subtitle={
              biggestDrop.label
                ? `Biggest drop: ${String(biggestDrop.label)}`
                : "Stage-by-stage counts and conversions across the week"
            }
          >
            {funnelStages.length === 0 ? (
              <EmptyState
                title="NO FUNNEL DATA"
                description="Populated daily by run_funnel in post-close runs and rolled up every Saturday."
              />
            ) : (
              <div className="space-y-2">
                {funnelStages.map((st) => {
                  const cnt = Number(st.count ?? 0);
                  const widthPct = Math.max(cnt > 0 ? 2 : 0, Math.round((cnt / maxStageCount) * 100));
                  const conv = st.conversion_from_prev_pct;
                  return (
                    <div key={String(st.key)} className="grid grid-cols-12 items-center gap-2 text-[12px]">
                      <div className="col-span-4 sm:col-span-3 truncate text-[#101010]">
                        {String(st.label ?? st.key)}
                      </div>
                      <div className="col-span-5 sm:col-span-7 h-4 border border-black/[0.08] bg-[#f7f7f7]">
                        <div className="h-full bg-[#101010]" style={{ width: `${widthPct}%` }} />
                      </div>
                      <div className="col-span-3 sm:col-span-2 text-right font-mono text-[#101010]">
                        {cnt}
                        {conv !== null && conv !== undefined ? (
                          <span className="ml-1 text-[#616161]">({String(conv)}%)</span>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
                {funnel.recorded_note ? (
                  <p className="pt-1 text-[11px] font-mono text-[#616161]">
                    {String(funnel.recorded_note)}
                  </p>
                ) : null}
              </div>
            )}
          </Card>

          {/* 4. Blocker Table (Data vs Strategy split) */}
          <Card
            title="Gate Blockers (Data vs Strategy)"
            subtitle={
              blockers.total_evaluations
                ? `${String(blockers.total_evaluations)} evaluations · ${String(blockers.data_blocked_pct ?? 0)}% had data-caused blocks`
                : "Failure counts, sole blockers, and cause classification"
            }
          >
            {blockerRules.length === 0 ? (
              <EmptyState
                title="NO GATE BLOCKERS"
                description="Appears once candidates are evaluated through G1–G14."
              />
            ) : (
              <div className="space-y-3 overflow-x-auto">
                <table className="w-full text-left text-[12px] font-mono">
                  <thead className="border-b border-black/[0.08] text-[#616161]">
                    <tr>
                      <th className="py-2 pr-3">Rule</th>
                      <th className="py-2 px-2 text-right">Fails</th>
                      <th className="py-2 px-2 text-right">Share</th>
                      <th className="py-2 px-2 text-right">Sole</th>
                      <th className="py-2 px-2 text-right">Data</th>
                      <th className="py-2 px-2 text-right">Strategy</th>
                      <th className="py-2 px-2 text-right">WoW</th>
                      <th className="py-2 pl-2">Primary</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-black/[0.06]">
                    {blockerRules.map((r) => (
                      <tr key={String(r.rule_id)}>
                        <td className="py-2 pr-3 text-[#101010]">
                          {String(r.rule_id)} · {String(r.name ?? "")}
                        </td>
                        <td className="py-2 px-2 text-right">{String(r.fail_count ?? 0)}</td>
                        <td className="py-2 px-2 text-right">{fmtNum(r.share_pct, 1)}%</td>
                        <td className="py-2 px-2 text-right">{String(r.sole_blocker_count ?? 0)}</td>
                        <td className="py-2 px-2 text-right">{String(r.data_count ?? 0)}</td>
                        <td className="py-2 px-2 text-right">{String(r.strategy_count ?? 0)}</td>
                        <td className="py-2 px-2 text-right">
                          {r.delta_wow === null || r.delta_wow === undefined
                            ? "—"
                            : `${Number(r.delta_wow) >= 0 ? "+" : ""}${String(r.delta_wow)}`}
                        </td>
                        <td className="py-2 pl-2 uppercase">{String(r.primary_cause ?? "strategy")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {commonPairs.length > 0 && (
                  <p className="text-[11px] font-mono text-[#616161]">
                    Common pairs:{" "}
                    {commonPairs.map((p) => `${String(p.label)} (${String(p.count)})`).join(" · ")}
                  </p>
                )}
              </div>
            )}
          </Card>

          {/* 5. Sensitivity & 6. Near-Miss Counterfactuals */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="Threshold Sensitivity" subtitle="Information only — never changes a rule">
              {Object.keys(sensitivityRules).length === 0 ? (
                <EmptyState
                  title="NO SENSITIVITY DATA"
                  description="Populated from structured numeric gate values (G3, G6, G7, G8)."
                />
              ) : (
                <div className="space-y-4">
                  {Object.entries(sensitivityRules).map(([rid, raw]) => {
                    const info = asObj(raw);
                    const dist = asObj(info.distribution);
                    const steps = asArr(info.steps);
                    return (
                      <div key={rid} className="space-y-1.5 border border-black/[0.08] p-3">
                        <div className="flex items-center justify-between text-[12px] font-mono">
                          <span className="font-semibold text-[#101010]">{String(info.label ?? rid)}</span>
                          <span className="text-[#616161]">
                            med {dist.median != null ? String(dist.median) : "—"} (min {dist.min != null ? String(dist.min) : "—"} / max {dist.max != null ? String(dist.max) : "—"})
                          </span>
                        </div>
                        <div className="grid grid-cols-4 gap-1 text-[11px] font-mono">
                          {steps.map((s) => (
                            <div
                              key={`${rid}-${String(s.threshold)}`}
                              className={`border p-1.5 text-center ${
                                s.is_current
                                  ? "border-[#101010] bg-[#101010] text-[#ffffff]"
                                  : "border-black/[0.08] bg-[#f7f7f7] text-[#101010]"
                              }`}
                            >
                              <div>{String(s.threshold)}</div>
                              <div className="opacity-80">
                                {String(s.pass_rule)}/{String(s.pass_all)}
                              </div>
                            </div>
                          ))}
                        </div>
                        <div className="text-[10px] font-mono text-[#616161]">
                          cell: pass rule / pass all rules
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </Card>

            <Card
              title="Near-Miss Counterfactuals"
              subtitle="Counterfactual, not real P&L — separate from live paper stats"
            >
              {nearMissCohorts.length === 0 ? (
                <EmptyState
                  title="NO NEAR-MISS REPLAYS"
                  description="Skipped candidates failing <=2 rules are replayed on future Bhavcopy bars."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[12px] font-mono">
                    <thead className="border-b border-black/[0.08] text-[#616161]">
                      <tr>
                        <th className="py-2 pr-2">Rule</th>
                        <th className="py-2 px-2 text-right">n</th>
                        <th className="py-2 px-2 text-right">Hit%</th>
                        <th className="py-2 px-2 text-right">Avg R</th>
                        <th className="py-2 px-2 text-right">+5d</th>
                        <th className="py-2 pl-2">Note</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-black/[0.06]">
                      {nearMissCohorts.map((c) => {
                        const tooFew = Boolean(c.too_few_to_act);
                        return (
                          <tr
                            key={String(c.rule_id)}
                            className={tooFew ? "text-[#9ca3af]" : "text-[#101010]"}
                          >
                            <td className="py-2 pr-2">{String(c.rule_id)}</td>
                            <td className="py-2 px-2 text-right">{String(c.sample_size ?? 0)}</td>
                            <td className="py-2 px-2 text-right">
                              {c.hit_rate_pct != null ? `${fmtNum(c.hit_rate_pct, 1)}%` : "—"}
                            </td>
                            <td className="py-2 px-2 text-right">
                              {c.avg_r != null ? `${Number(c.avg_r) >= 0 ? "+" : ""}${fmtNum(c.avg_r, 2)}R` : "—"}
                            </td>
                            <td className="py-2 px-2 text-right">{fmtPct(c.fwd_5d_pct, 1)}</td>
                            <td className="py-2 pl-2 text-[11px]">{String(c.note ?? "")}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>

          {/* 7. Agent Behaviour & 8. Data Health */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="Agent Behaviour" subtitle="PM votes, agreement, fallbacks, and LLM spend">
              {!wr || Number(agents.candidates_researched ?? 0) === 0 ? (
                <EmptyState
                  title="NO AGENT SNAPSHOTS"
                  description="Populated from research_reports after post-close research runs."
                />
              ) : (
                <div className="space-y-2 text-[12px] font-mono">
                  <div>Researched: {String(agents.candidates_researched ?? 0)} · Near score threshold (±0.25): {String(agents.within_0_25_of_threshold ?? 0)}</div>
                  <div>PM votes: {JSON.stringify(agents.pm_votes ?? {})}</div>
                  <div>PM agreement: {JSON.stringify(agents.pm_agreement ?? {})}</div>
                  <div>Debate winners: {JSON.stringify(agents.debate_winners ?? {})}</div>
                  <div>
                    Fallbacks: {String(agents.fallback_count ?? 0)} ({fmtNum(agents.fallback_rate_pct, 1)}%) · Schema errors: {String(agents.schema_error_count ?? 0)}
                  </div>
                  <div>
                    LLM cost: ${fmtNum(agents.cost_total_usd, 4)} total · ${fmtNum(agents.cost_per_day_usd, 4)}/day · ${fmtNum(agents.cost_per_candidate_usd, 4)}/cand
                  </div>
                </div>
              )}
            </Card>

            <Card title="Data & Infra Health" subtitle="Daily coverage vs 492-symbol minimum">
              {healthDays.length === 0 ? (
                <EmptyState
                  title="NO HEALTH ROWS"
                  description="Populated daily from run_funnel, bhavcopy_ingest_log, and daily_reports."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[11px] font-mono">
                    <thead className="border-b border-black/[0.08] text-[#616161]">
                      <tr>
                        <th className="py-1.5 pr-2">Date</th>
                        <th className="py-1.5 px-2 text-right">Bars</th>
                        <th className="py-1.5 px-2">Source</th>
                        <th className="py-1.5 px-2 text-right">ASM?</th>
                        <th className="py-1.5 px-2 text-right">Evt?</th>
                        <th className="py-1.5 pl-2 text-right">Dur</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-black/[0.06]">
                      {healthDays.map((d) => (
                        <tr key={String(d.date)}>
                          <td className="py-1.5 pr-2">{String(d.date)}</td>
                          <td className="py-1.5 px-2 text-right">
                            {d.universe_symbols_with_bars != null ? String(d.universe_symbols_with_bars) : "—"}
                          </td>
                          <td className="py-1.5 px-2">{String(d.bhavcopy_source ?? "—")}</td>
                          <td className="py-1.5 px-2 text-right">{String(d.asm_unknown_count ?? 0)}</td>
                          <td className="py-1.5 px-2 text-right">{String(d.event_unknown_count ?? 0)}</td>
                          <td className="py-1.5 pl-2 text-right">
                            {d.duration_seconds != null ? `${fmtNum(d.duration_seconds, 0)}s` : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>

          {/* 9. Performance vs Nifty */}
          <KpiGrid columns={4}>
            <KpiCard
              label="Closed Trades"
              value={`${summary.closed_trades}`}
              delta={`Target ${summary.sample_target}`}
            />
            <KpiCard
              label="Hit Rate"
              value={`${summary.hit_rate_pct.toFixed(1)}%`}
            />
            <KpiCard
              label="Average R"
              value={`${summary.avg_r >= 0 ? "+" : ""}${summary.avg_r.toFixed(2)}R`}
            />
            <KpiCard
              label="Portfolio vs Nifty 50"
              value={`${summary.portfolio_return_pct >= 0 ? "+" : ""}${summary.portfolio_return_pct.toFixed(2)}%`}
              delta={`Nifty ${summary.nifty_return_pct >= 0 ? "+" : ""}${summary.nifty_return_pct.toFixed(2)}%`}
            />
          </KpiGrid>

          {/* 10. Evaluation Clock & 11. Config Diff */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card
              title="Evaluation Clock"
              subtitle={`Target: ${sampleTarget} closed trades AND ${daysTarget} trading days`}
            >
              <div className="space-y-3">
                <div className="space-y-1">
                  <div className="flex justify-between text-[12px] font-mono">
                    <span>Closed trades</span>
                    <span>{closedTrades}/{sampleTarget}</span>
                  </div>
                  <div className="h-2.5 w-full border border-black/[0.08] bg-[#f7f7f7]">
                    <div className="h-full bg-[#101010]" style={{ width: `${tradePct}%` }} />
                  </div>
                </div>
                <div className="space-y-1">
                  <div className="flex justify-between text-[12px] font-mono">
                    <span>Trading days elapsed</span>
                    <span>{daysElapsed}/{daysTarget}</span>
                  </div>
                  <div className="h-2.5 w-full border border-black/[0.08] bg-[#f7f7f7]">
                    <div className="h-full bg-[#101010]" style={{ width: `${dayPct}%` }} />
                  </div>
                </div>
                <p className="text-[12px] font-mono text-[#616161]">
                  Pace: {String(evalClock.trades_per_week ?? 0)} trades/week · Projected 50 trades:{" "}
                  <span className="text-[#101010]">{String(evalClock.projection_label ?? "not estimable")}</span>
                </p>
              </div>
            </Card>

            <Card
              title="Configuration Diff"
              subtitle={
                configDiff.has_previous
                  ? `${configChanges.length} change(s) vs previous week`
                  : "Baseline snapshot captured — diff starts next week"
              }
            >
              {configChanges.length === 0 ? (
                <EmptyState
                  title={configDiff.has_previous ? "CONFIG FROZEN" : "FIRST SNAPSHOT"}
                  description={
                    configDiff.has_previous
                      ? "No configuration changes detected since last week."
                      : "Next week's review will diff effective rules, models, and limits against this week."
                  }
                />
              ) : (
                <div className="divide-y divide-black/[0.08] border border-black/[0.08] text-[12px] font-mono">
                  {configChanges.map((c) => (
                    <div key={String(c.key)} className="flex justify-between gap-2 p-2.5">
                      <span className="text-[#101010]">{String(c.key)}</span>
                      <span className="text-[#616161]">
                        {String(c.previous)} → <span className="text-[#101010]">{String(c.current)}</span>
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {/* 12. Lessons & Rule Proposals */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="This Week's Lessons" subtitle="Up to 5 deduplicated advisory lessons">
              <LessonList lessons={summary.lessons} />
            </Card>

            <Card
              title="Proposed Rule Changes"
              subtitle="Whitelisted overrides only — manual approval resets evaluation clock"
            >
              {summary.proposals.length === 0 ? (
                <EmptyState
                  title="NO RULE PROPOSALS"
                  description="Requires >=20 closed trades or a near-miss cohort with n>=30 and clear counterfactual edge."
                />
              ) : (
                <div className="space-y-3">
                  {summary.proposals.map((p) => (
                    <ProposalCard key={p.id} proposal={p} />
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
