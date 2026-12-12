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
import { DecisionsDatePicker } from "@/components/DecisionsDatePicker";
import { StatusChip } from "@/components/StatusChip";
import { getWatchlist } from "@/lib/supabase-data";

export const dynamic = "force-dynamic";
export const revalidate = 60;

export default async function WatchlistPage({
  searchParams,
}: {
  searchParams: { date?: string };
}) {
  const dateParam = searchParams?.date;
  let data = null;
  let error: string | null = null;

  try {
    data = await getWatchlist(dateParam);
  } catch (err) {
    error = err instanceof Error ? err.message : "Database offline";
  }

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
          <DecisionsDatePicker
            selectedDate={data?.date ?? dateParam ?? new Date().toISOString().slice(0, 10)}
          />
        }
      />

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
                      href={`/stock/${encodeURIComponent(entry.symbol)}${
                        data.date ? `?date=${data.date}` : ""
                      }`}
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
