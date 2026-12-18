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
import { DateNavButtons } from "@/components/DateNavButtons";
import { StatTile } from "@/components/StatTile";
import { StatusChip } from "@/components/StatusChip";
import { getServerSelectedDate } from "@/lib/server-date";
import { getRunContext, getWatchlist } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";
export const revalidate = 60;

export default async function WatchlistPage() {
  const selectedDate = getServerSelectedDate();
  let data = null;
  let runContext = null;
  let error: string | null = null;

  try {
    [data, runContext] = await Promise.all([
      getWatchlist(selectedDate),
      getRunContext(selectedDate),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Database offline";
  }

  const funnel = runContext?.funnel;
  const gateIssues = funnel
    ? Object.entries(funnel.per_gate ?? {}).filter(
        ([, c]) => (c?.FAIL ?? 0) > 0 || (c?.UNKNOWN ?? 0) > 0
      )
    : [];

  return (
    <div className="space-y-4">
      <PageHeader
        title="Watchlist"
        badge={{ label: "DYNAMIC SCAN", tone: "info" }}
        subtitle={
          data?.date
            ? `Candidates for ${data.date} from breakouts, results, order wins & FII/DII flows`
            : "Pre-market / post-close candidate scan"
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <DateNavButtons />
            <Link
              href="/report"
              className="inline-flex min-h-[44px] items-center border border-black/[0.15] px-4 text-[13px] font-medium text-[#101010] hover:bg-[#f7f7f7]"
            >
              View Report →
            </Link>
          </div>
        }
      />

      {!error && runContext && funnel && (
        <Card
          title="Run Funnel & Gate Summary"
          subtitle={`Run ${runContext.date}${runContext.git_sha ? ` · sha ${runContext.git_sha}` : ""}`}
        >
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              <StatTile label="Scanned" value={funnel.scanned} />
              <StatTile label="Candidates" value={funnel.candidates} />
              <StatTile label="Researched" value={funnel.researched} />
              <StatTile label="BUY Proposals" value={funnel.buy_proposals} />
              <StatTile label="Passed All" value={funnel.passed_all_gates} />
              <StatTile label="Queued" value={funnel.queued} />
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11.5px]">
              <span className="text-[11px] font-medium uppercase tracking-wider text-[#616161]">
                Gate blocks
              </span>
              {gateIssues.length === 0 ? (
                <Badge tone="success">None</Badge>
              ) : (
                gateIssues.map(([gid, c]) => (
                  <Badge
                    key={gid}
                    tone={(c?.UNKNOWN ?? 0) > 0 ? "warning" : "critical"}
                  >
                    {gid}: {c?.FAIL ?? 0} FAIL
                    {(c?.UNKNOWN ?? 0) > 0 ? ` · ${c.UNKNOWN} UNKNOWN` : ""}
                  </Badge>
                ))
              )}
            </div>
          </div>
        </Card>
      )}

      {error ? (
        <Card title="API Offline">
          <p className="text-[13px] text-bear font-mono">{error}</p>
        </Card>
      ) : !data || data.entries.length === 0 ? (
        <Card title="Daily Candidates">
          <EmptyState
            title="FLAT"
            description="No watchlist candidates recorded for this date yet."
          />
        </Card>
      ) : (
        <Card
          title="Candidates"
          subtitle={`${data.entries.length} stock${data.entries.length !== 1 ? "s" : ""} evaluated`}
        >
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Stock</TableHead>
                <TableHead>Why it&apos;s here</TableHead>
                <TableHead>Watch out</TableHead>
                <TableHead align="right">Score</TableHead>
                <TableHead>Autopilot</TableHead>
                <TableHead align="right">Deep dive</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.entries.map((entry) => (
                <TableRow key={entry.symbol}>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[13px] font-semibold text-[#101010]">
                        {entry.symbol}
                      </span>
                      {entry.already_ran && (
                        <Badge tone="warning">RAN &gt;20%</Badge>
                      )}
                    </div>
                    <div className="text-[12px] text-[#616161]">
                      {entry.name} {entry.sector ? `· ${entry.sector}` : ""}
                    </div>
                  </TableCell>
                  <TableCell className="max-w-[260px] text-[13px] text-[#101010]">
                    {entry.trigger || "—"}
                  </TableCell>
                  <TableCell className="max-w-[240px] text-[13px] text-[#616161]">
                    {entry.watch_out || "—"}
                  </TableCell>
                  <TableCell align="right" numeric>
                    <div className="font-mono text-[13px] font-semibold text-[#101010]">
                      {entry.score.toFixed(2)} / 5
                    </div>
                    <div className="text-[12px] text-[#616161]">{entry.label}</div>
                  </TableCell>
                  <TableCell>
                    <StatusChip
                      status={
                        entry.status === "QUEUED"
                          ? "QUEUED FOR OPEN"
                          : entry.status
                      }
                      detail={
                        entry.status === "SKIPPED" && entry.skip_reasons.length > 0
                          ? entry.skip_reasons.join(", ")
                          : undefined
                      }
                    />
                  </TableCell>
                  <TableCell align="right">
                    <Link
                      href={`/stock/${encodeURIComponent(entry.symbol)}`}
                      className="inline-flex min-h-[44px] items-center border border-black/[0.15] px-3 text-[13px] font-medium text-[#101010] hover:bg-[#f7f7f7] focus:outline-none focus:ring-2 focus:ring-[#101010]"
                    >
                      Open deep dive
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="mt-3 text-[12px] text-[#616161]">
            Note: Trending means momentum, not value. Names up &gt;20% in 20 trading days are flagged for chase risk.
          </p>
        </Card>
      )}
    </div>
  );
}
