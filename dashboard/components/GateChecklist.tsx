import { StatusChip } from "@/components/StatusChip";
import type { GateEvaluationItem, GateRuleItem } from "@/lib/api";

interface Props {
  outcome: string;
  rules: GateRuleItem[];
  evaluations?: GateEvaluationItem[];
}

function statusBadgeClass(status: string): string {
  if (status === "PASS") return "bg-bull/15 text-bull";
  if (status === "UNKNOWN") return "bg-gold/15 text-gold";
  return "bg-bear/15 text-bear";
}

function rowBorderClass(status: string): string {
  if (status === "UNKNOWN") return "border-l-2 border-l-gold";
  if (status === "FAIL") return "border-l-2 border-l-bear";
  return "border-l-2 border-l-bull/40";
}

function humanLabel(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\binr\b/gi, "INR")
    .replace(/\busd\b/gi, "USD")
    .replace(/\bbps\b/gi, "bps")
    .replace(/\brr\b/gi, "R:R")
    .replace(/\bpct\b/gi, "%")
    .replace(/\bpm\b/gi, "PM")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatVal(value: unknown, key = ""): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    if (key.endsWith("_inr") || key === "entry_low" || key === "entry_high" || key === "stop_loss" || key === "target1" || key === "target2" || key === "cost_per_share" || key === "entry_round_trip_cost" || key === "exit_slippage_cost" || key === "net_reward" || key === "net_risk" || key === "gross_reward" || key === "stop_distance") {
      return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 4 })}`;
    }
    if (key.endsWith("_usd")) return `$${value.toFixed(4)}`;
    if (key.includes("_pct") || key === "stop_pct") return `${value.toFixed(2)}%`;
    return Number.isInteger(value) ? String(value) : value.toFixed(2);
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return "None";
    return value
      .map((item) => {
        if (typeof item === "object" && item !== null) {
          const rec = item as Record<string, unknown>;
          if ("decision" in rec) {
            const conf =
              typeof rec.confidence === "number"
                ? ` (${Math.round(rec.confidence * 100)}%)`
                : "";
            return `${rec.decision}${conf}`;
          }
          if ("type" in rec && "date" in rec) {
            return `${rec.type}: ${rec.date}`;
          }
          return JSON.stringify(rec);
        }
        return String(item);
      })
      .join(", ");
  }
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${humanLabel(k)}: ${formatVal(v, k)}`)
      .join(" · ");
  }
  return String(value);
}

function KVGrid({
  title,
  data,
}: {
  title: string;
  data: Record<string, unknown>;
}) {
  const entries = Object.entries(data).filter(
    ([, v]) => v !== undefined && !(typeof v === "object" && v !== null && !Array.isArray(v) && Object.keys(v).length === 0)
  );
  if (entries.length === 0) return null;

  return (
    <div className="space-y-1.5">
      <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[#616161]">
        {title}
      </div>
      <div className="divide-y divide-black/[0.06] border border-black/[0.08] bg-white">
        {entries.map(([k, v]) => (
          <div
            key={k}
            className="flex flex-col gap-0.5 px-2.5 py-1.5 text-[11.5px] sm:flex-row sm:items-start sm:justify-between sm:gap-3"
          >
            <span className="shrink-0 text-[#616161]">{humanLabel(k)}</span>
            <span className="break-words text-left font-mono text-[#101010] sm:text-right">
              {formatVal(v, k)}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function G6Breakdown({ ev }: { ev: GateEvaluationItem }) {
  const obs = ev.observed ?? {};
  const thr = ev.threshold ?? {};
  const costComp =
    obs.cost_components && typeof obs.cost_components === "object"
      ? (obs.cost_components as Record<string, unknown>)
      : {};
  const resistances = Array.isArray(obs.resistances_considered)
    ? (obs.resistances_considered as unknown[])
    : [];

  return (
    <div className="grid grid-cols-2 gap-2 text-[11.5px] sm:grid-cols-4">
      <div className="border border-black/[0.08] bg-white p-2">
        <div className="text-[10px] uppercase tracking-wider text-[#616161]">Entry zone</div>
        <div className="mt-0.5 font-mono font-semibold text-[#101010]">
          {formatVal(obs.entry_low, "entry_low")} – {formatVal(obs.entry_high, "entry_high")}
        </div>
      </div>
      <div className="border border-black/[0.08] bg-white p-2">
        <div className="text-[10px] uppercase tracking-wider text-[#616161]">Stop loss</div>
        <div className="mt-0.5 font-mono font-semibold text-bear">
          {formatVal(obs.stop_loss, "stop_loss")} ({formatVal(obs.stop_pct, "stop_pct")})
        </div>
        <div className="font-mono text-[10.5px] text-[#616161]">
          dist {formatVal(obs.stop_distance, "stop_distance")}
        </div>
      </div>
      <div className="border border-black/[0.08] bg-white p-2">
        <div className="text-[10px] uppercase tracking-wider text-[#616161]">Target 1</div>
        <div className="mt-0.5 font-mono font-semibold text-bull">
          {formatVal(obs.target1, "target1")}
        </div>
        <div className="font-mono text-[10.5px] text-[#616161]">
          method: {String(obs.target_method ?? "unknown")}
        </div>
      </div>
      <div className="border border-black/[0.08] bg-white p-2">
        <div className="text-[10px] uppercase tracking-wider text-[#616161]">Net vs Min R:R</div>
        <div className="mt-0.5 font-mono font-semibold text-[#101010]">
          {formatVal(obs.net_rr)} / {formatVal(thr.min_rr)}
        </div>
        <div className="font-mono text-[10.5px] text-[#616161]">
          gross: {formatVal(obs.gross_rr)}
        </div>
      </div>
      <div className="col-span-2 border border-black/[0.08] bg-white p-2">
        <div className="text-[10px] uppercase tracking-wider text-[#616161]">Cost per share</div>
        <div className="mt-0.5 font-mono text-[#101010]">
          {formatVal(obs.cost_per_share, "cost_per_share")}{" "}
          <span className="text-[10.5px] text-[#616161]">
            (entry {formatVal(costComp.entry_round_trip_cost, "entry_round_trip_cost")} + exit slip{" "}
            {formatVal(costComp.exit_slippage_cost, "exit_slippage_cost")})
          </span>
        </div>
      </div>
      <div className="col-span-2 border border-black/[0.08] bg-white p-2">
        <div className="text-[10px] uppercase tracking-wider text-[#616161]">
          Resistances considered
        </div>
        <div className="mt-0.5 font-mono text-[#101010]">
          {resistances.length > 0
            ? resistances.map((r) => `₹${Number(r).toLocaleString("en-IN")}`).join(", ")
            : "None above entry × 1.01"}
        </div>
      </div>
    </div>
  );
}

function G8Breakdown({ ev }: { ev: GateEvaluationItem }) {
  const criteria =
    ev.observed?.criteria_scores && typeof ev.observed.criteria_scores === "object"
      ? Object.entries(ev.observed.criteria_scores as Record<string, unknown>)
      : [];
  if (criteria.length === 0) return null;

  return (
    <div className="grid grid-cols-2 gap-2 text-[11.5px] sm:grid-cols-3">
      {criteria.map(([k, v]) => (
        <div key={k} className="flex items-center justify-between border border-black/[0.08] bg-white px-2.5 py-1.5">
          <span className="text-[#616161]">{humanLabel(k)}</span>
          <span className="font-mono font-semibold text-[#101010]">
            {typeof v === "number" ? v.toFixed(1) : String(v)}/5
          </span>
        </div>
      ))}
    </div>
  );
}

function G9Breakdown({ ev }: { ev: GateEvaluationItem }) {
  const obs = ev.observed ?? {};
  const samples = Array.isArray(obs.samples)
    ? (obs.samples as Array<{ decision?: string; confidence?: number | null }>)
    : [];
  if (samples.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 text-[11.5px]">
      {samples.map((s, idx) => (
        <span
          key={idx}
          className={`border px-2 py-0.5 font-mono font-semibold ${
            s.decision === "BUY"
              ? "border-bull/30 bg-bull/10 text-bull"
              : "border-black/[0.12] bg-white text-[#616161]"
          }`}
        >
          Sample {idx + 1}: {s.decision ?? "—"}
          {typeof s.confidence === "number" ? ` · ${Math.round(s.confidence * 100)}%` : ""}
        </span>
      ))}
      <span className="font-mono text-[#616161]">
        Agreement: {formatVal(obs.agreement_pct, "agreement_pct")}
        {typeof obs.avg_confidence === "number"
          ? ` · Avg conf: ${Math.round(obs.avg_confidence * 100)}%`
          : ""}
      </span>
    </div>
  );
}

export function GateChecklist({ outcome, rules, evaluations = [] }: Props) {
  const hasRich = evaluations.length > 0;

  if (!hasRich && rules.length === 0) {
    return (
      <p className="text-[13px] text-[#616161]">
        No gate evaluation recorded for this stock yet.
      </p>
    );
  }

  const passCount = hasRich
    ? evaluations.filter((e) => e.status === "PASS").length
    : rules.filter((r) => r.passed).length;
  const failCount = hasRich
    ? evaluations.filter((e) => e.status === "FAIL").length
    : rules.filter((r) => !r.passed).length;
  const unknownCount = hasRich
    ? evaluations.filter((e) => e.status === "UNKNOWN").length
    : 0;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-[12px] font-mono">
          <span className="text-[11.5px] font-sans font-medium uppercase tracking-wider text-[#616161]">
            Gate outcome
          </span>
          <span className="bg-bull/15 px-2 py-0.5 text-[11px] font-semibold text-bull">
            {passCount} PASS
          </span>
          {failCount > 0 && (
            <span className="bg-bear/15 px-2 py-0.5 text-[11px] font-semibold text-bear">
              {failCount} FAIL
            </span>
          )}
          {unknownCount > 0 && (
            <span className="bg-gold/15 px-2 py-0.5 text-[11px] font-semibold text-gold">
              {unknownCount} UNKNOWN
            </span>
          )}
        </div>
        <StatusChip status={outcome} />
      </div>

      {hasRich ? (
        <div className="divide-y divide-black/[0.08] border border-black/[0.08]">
          {evaluations.map((ev) => (
            <details
              key={ev.gate_id}
              open={ev.status !== "PASS"}
              className={`group ${rowBorderClass(ev.status)}`}
            >
              <summary className="flex cursor-pointer list-none flex-col gap-1 px-3 py-2.5 hover:bg-[#f7f7f7] sm:flex-row sm:items-center sm:justify-between [&::-webkit-details-marker]:hidden">
                <div className="flex items-center gap-2 text-[13px]">
                  <span className="font-mono text-[12px] font-semibold text-[#616161]">
                    {ev.gate_id}
                  </span>
                  <span className="font-medium text-[#101010]">{ev.gate_name}</span>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[12px]">
                  <span className="font-mono text-[#616161]">{ev.reason}</span>
                  <span
                    className={`px-2 py-0.5 font-mono text-[11px] font-semibold ${statusBadgeClass(
                      ev.status
                    )}`}
                  >
                    {ev.status}
                  </span>
                  <span className="select-none text-[11px] text-[#8a8a8a] transition-transform group-open:rotate-180">
                    ▾
                  </span>
                </div>
              </summary>

              <div className="space-y-3 border-t border-black/[0.06] bg-[#fafafa] px-3 py-3">
                {ev.gate_id === "G6" && <G6Breakdown ev={ev} />}
                {ev.gate_id === "G8" && <G8Breakdown ev={ev} />}
                {ev.gate_id === "G9" && <G9Breakdown ev={ev} />}
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
                  <KVGrid title="Observed" data={ev.observed ?? {}} />
                  <KVGrid title="Threshold" data={ev.threshold ?? {}} />
                  <KVGrid title="Inputs" data={ev.inputs ?? {}} />
                </div>
              </div>
            </details>
          ))}
        </div>
      ) : (
        <div className="divide-y divide-black/[0.08] border border-black/[0.08]">
          {rules.map((r) => (
            <div
              key={r.id}
              className={`flex flex-col gap-1 px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between ${
                r.passed ? "border-l-2 border-l-bull/40" : "border-l-2 border-l-bear"
              }`}
            >
              <div className="flex items-center gap-2 text-[13px]">
                <span className="font-mono text-[12px] font-semibold text-[#616161]">
                  {r.id}
                </span>
                <span className="font-medium text-[#101010]">{r.name}</span>
              </div>
              <div className="flex items-center gap-2 text-[12px]">
                <span className="font-mono text-[#616161]">{r.detail}</span>
                <span
                  className={`px-2 py-0.5 font-mono text-[11px] font-semibold ${
                    r.passed ? "bg-bull/15 text-bull" : "bg-bear/15 text-bear"
                  }`}
                >
                  {r.passed ? "PASS" : "FAIL"}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}

      {hasRich && (
        <p className="text-[11px] text-[#616161]">
          Click any gate row to expand or collapse observed values, thresholds, and raw inputs. Failed and UNKNOWN gates open automatically.
        </p>
      )}
    </div>
  );
}
