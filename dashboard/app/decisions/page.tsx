/**
 * Decisions page — decision log viewer.
 */
import { Badge, Card, EmptyState, PageHeader } from "@polaris-frame/ui";
import { getDecisions } from "@/lib/supabase-data";
import { DecisionCard } from "@/components/DecisionCard";
import { DecisionsDatePicker } from "@/components/DecisionsDatePicker";
import { RefreshButton } from "@/components/RefreshButton";

export const revalidate = 60;

interface Props {
  searchParams: { date?: string };
}

export default async function DecisionsPage({ searchParams }: Props) {
  const selectedDate =
    searchParams.date ?? new Date().toISOString().split("T")[0];

  let data = null;
  let error: string | null = null;

  try {
    data = await getDecisions(selectedDate);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load decisions";
  }

  const toneMap: Record<string, "success" | "warning" | "critical" | "neutral"> = {
    BUY: "success",
    HOLD: "warning",
    EXIT: "critical",
    SKIP: "neutral",
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Decision Log"
        subtitle="5-agent pipeline outputs for all 15 tickers"
        actions={
          <div className="flex gap-2">
            <DecisionsDatePicker selectedDate={selectedDate} />
            <RefreshButton />
          </div>
        }
      />

      {error && (
        <Card className="border border-[#fca5a5] bg-[#fef2f2]">
          <p className="text-sm text-[#991b1b]">{error}</p>
        </Card>
      )}

      {!error && data && data.decisions.length === 0 && (
        <Card>
          <EmptyState
            title={`No decisions recorded for ${selectedDate}`}
            description="Run the daily pipeline or select a different date."
          />
        </Card>
      )}

      {data && data.decisions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {(["BUY", "HOLD", "EXIT", "SKIP"] as const).map((action) => {
            const count = data.decisions.filter(
              (d) => d.pm_decision === action
            ).length;
            if (count === 0) return null;
            return (
              <Badge key={action} tone={toneMap[action]} dot>
                {count} {action}
              </Badge>
            );
          })}
          <Badge tone="neutral">{data.total} total</Badge>
        </div>
      )}

      {data && data.decisions.length > 0 && (
        <div className="space-y-3">
          {data.decisions.map((decision) => (
            <DecisionCard key={decision.ticker} decision={decision} />
          ))}
        </div>
      )}
    </div>
  );
}
