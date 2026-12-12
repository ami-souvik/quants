import { Card, KpiCard, KpiGrid, PageHeader } from "@polaris-frame/ui";
import { LessonList } from "@/components/LessonList";
import { ProposalCard } from "@/components/ProposalCard";
import { getReviewSummary } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";
export const revalidate = 60;

export default async function ReviewPage() {
  let summary = null;
  let error: string | null = null;

  try {
    summary = await getReviewSummary();
  } catch (err) {
    error = err instanceof Error ? err.message : "Database offline";
  }

  const pct = summary
    ? Math.min(100, Math.round((summary.closed_trades / summary.sample_target) * 100))
    : 0;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Weekly Review"
        badge={{ label: "LEARNING LOOP", tone: "info" }}
        subtitle="Closed-trade statistics, advisory lessons, and whitelisted rule proposals"
      />

      {error || !summary ? (
        <Card title="API Offline">
          <p className="text-[13px] text-bear font-mono">{error ?? "Unable to load review"}</p>
        </Card>
      ) : (
        <>
          <Card
            title="Sample Size Progress"
            subtitle={`${summary.closed_trades} of ${summary.sample_target} closed trades`}
          >
            <div className="space-y-2.5">
              <div className="h-2.5 w-full border border-black/[0.08] bg-[#f7f7f7]">
                <div className="h-full bg-[#101010]" style={{ width: `${pct}%` }} />
              </div>
              {summary.closed_trades < summary.sample_target && (
                <p className="text-[13px] text-gold">
                  Sample size warning: statistics before {summary.sample_target} closed trades are noise. Do not overfit rules yet.
                </p>
              )}
            </div>
          </Card>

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

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="This Week's Lessons" subtitle="Injected as advisory context only">
              <LessonList lessons={summary.lessons} />
            </Card>

            <Card
              title="Proposed Rule Changes"
              subtitle="Whitelisted overrides only — never auto-applied"
            >
              {summary.proposals.length === 0 ? (
                <p className="text-[13px] text-[#616161]">
                  No rule proposals yet. Proposals are generated after 20+ closed trades.
                </p>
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
