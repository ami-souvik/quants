import { Badge, EmptyState } from "@polaris-frame/ui";
import type { AlertItem } from "@/lib/api";

interface Props {
  alerts: AlertItem[];
}

export function AlertFeed({ alerts }: Props) {
  if (alerts.length === 0) {
    return (
      <EmptyState
        title="NO ALERTS YET"
        description="Fills, stop/target hits, circuit breakers, and digests appear here"
      />
    );
  }

  return (
    <div className="divide-y divide-black/[0.08]">
      {alerts.map((a, idx) => {
        const tone =
          a.severity === "URGENT"
            ? "critical"
            : a.severity === "ACTION"
            ? "warning"
            : "info";
        const summary =
          typeof a.payload?.summary === "string"
            ? a.payload.summary
            : typeof a.payload?.symbol === "string"
            ? `${a.payload.symbol} · ${a.kind}`
            : a.kind;
        return (
          <div
            key={a.id ?? a.dedupe_key ?? idx}
            className="flex items-start justify-between gap-3 py-2.5 text-[13px]"
          >
            <div className="space-y-0.5">
              <div className="flex items-center gap-2">
                <Badge tone={tone}>{a.severity}</Badge>
                <span className="font-mono text-[12px] font-semibold text-[#101010]">
                  {a.kind}
                </span>
              </div>
              <p className="text-[12px] text-[#616161]">{summary}</p>
            </div>
            <div className="shrink-0 font-mono text-[11px] text-[#616161]">
              {a.created_at ? a.created_at.slice(0, 16).replace("T", " ") : ""}
            </div>
          </div>
        );
      })}
    </div>
  );
}
