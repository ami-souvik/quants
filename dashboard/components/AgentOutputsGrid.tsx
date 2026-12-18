import { Badge } from "@polaris-frame/ui";
import { formatINR } from "@/lib/api";

export interface AgentOutputsMap {
  news?: Record<string, unknown> | null;
  technical?: Record<string, unknown> | null;
  fundamentals?: Record<string, unknown> | null;
  bull_bear?: Record<string, unknown> | null;
  pm?: Record<string, unknown> | null;
}

function KVRow({
  k,
  v,
  emphasis = false,
}: {
  k: string;
  v: string;
  emphasis?: boolean;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1 text-[12px]">
      <span className="shrink-0 text-[#616161]">{k}</span>
      <span
        className={`text-right font-mono ${
          emphasis ? "font-semibold text-[#101010]" : "text-[#101010]"
        }`}
      >
        {v}
      </span>
    </div>
  );
}

function signalTone(label: string): "success" | "critical" | "neutral" | "info" {
  const up = label.toUpperCase();
  if (up.includes("BULL") || up === "BUY") return "success";
  if (up.includes("BEAR") || up === "SELL" || up === "EXIT") return "critical";
  if (up === "HOLD" || up === "DRAW" || up === "NEUTRAL") return "neutral";
  return "info";
}

function AgentCard({
  title,
  raw,
}: {
  title: string;
  raw: Record<string, unknown> | null | undefined;
}) {
  if (!raw || typeof raw !== "object" || Object.keys(raw).length === 0) return null;
  const conf = typeof raw.confidence === "number" ? raw.confidence : null;
  const sentiment = typeof raw.sentiment_label === "string" ? raw.sentiment_label : null;
  const techSignal = typeof raw.technical_signal === "string" ? raw.technical_signal : null;
  const fundBias = typeof raw.fundamental_bias === "string" ? raw.fundamental_bias : null;
  const bullThesis = Array.isArray(raw.bull_thesis) ? (raw.bull_thesis as string[]) : null;
  const bearThesis = Array.isArray(raw.bear_thesis) ? (raw.bear_thesis as string[]) : null;
  const pmDecision =
    typeof raw.decision === "string" && !bullThesis && !techSignal && !sentiment && !fundBias
      ? raw.decision
      : null;

  return (
    <div className="flex flex-col gap-2 border border-black/[0.08] bg-[#fafafa] p-3">
      <div className="flex items-center justify-between gap-2 border-b border-black/[0.06] pb-2">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[#101010]">
          {title}
        </span>
        {conf !== null && (
          <span className="font-mono text-[11px] text-[#616161]">
            {Math.round(conf * 100)}% conf
          </span>
        )}
      </div>

      {sentiment && (
        <div className="space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-[12px] text-[#616161]">Sentiment</span>
            <Badge tone={signalTone(sentiment)}>{sentiment}</Badge>
          </div>
          {typeof raw.sentiment_score === "number" && (
            <KVRow k="Score" v={raw.sentiment_score.toFixed(2)} />
          )}
          {Array.isArray(raw.key_events) && raw.key_events.length > 0 && (
            <ul className="space-y-0.5 pt-1 text-[11.5px] text-[#616161]">
              {(raw.key_events as string[]).map((ev, i) => (
                <li key={i} className="flex gap-1.5">
                  <span className="text-[#8a8a8a]">·</span>
                  <span>{ev}</span>
                </li>
              ))}
            </ul>
          )}
          {typeof raw.reasoning === "string" && raw.reasoning && (
            <p className="pt-1 text-[11.5px] italic text-[#616161]">{raw.reasoning}</p>
          )}
        </div>
      )}

      {techSignal && (
        <div className="space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-[12px] text-[#616161]">Signal</span>
            <Badge tone={signalTone(techSignal)}>{techSignal}</Badge>
          </div>
          {typeof raw.trend === "string" && <KVRow k="Trend" v={raw.trend} />}
          {typeof raw.momentum === "string" && <KVRow k="Momentum" v={raw.momentum} />}
          {typeof raw.volume_signal === "string" && (
            <KVRow k="Volume" v={raw.volume_signal} />
          )}
          {typeof raw.reasoning === "string" && raw.reasoning && (
            <p className="pt-1 text-[11.5px] italic text-[#616161]">{raw.reasoning}</p>
          )}
        </div>
      )}

      {fundBias && (
        <div className="space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-[12px] text-[#616161]">Bias</span>
            <Badge tone={signalTone(fundBias)}>{fundBias}</Badge>
          </div>
          {typeof raw.valuation === "string" && <KVRow k="Valuation" v={raw.valuation} />}
          {typeof raw.institutional_flow === "string" && (
            <KVRow k="Inst. Flow" v={raw.institutional_flow} />
          )}
          <KVRow k="Macro Tailwind" v={raw.macro_tailwind ? "Yes" : "No"} />
          {Array.isArray(raw.red_flags) && raw.red_flags.length > 0 && (
            <p className="pt-1 text-[11.5px] font-medium text-bear">
              Flags: {(raw.red_flags as string[]).join(", ")}
            </p>
          )}
          {typeof raw.reasoning === "string" && raw.reasoning && (
            <p className="pt-1 text-[11.5px] italic text-[#616161]">{raw.reasoning}</p>
          )}
        </div>
      )}

      {(bullThesis || bearThesis) && (
        <div className="space-y-2">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div>
              <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-wider text-bull">
                Bull
              </div>
              <ul className="space-y-1 text-[11.5px] text-[#101010]">
                {(bullThesis ?? []).map((b, i) => (
                  <li key={i} className="flex gap-1.5">
                    <span className="text-bull">+</span>
                    <span>{b}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-wider text-bear">
                Bear
              </div>
              <ul className="space-y-1 text-[11.5px] text-[#101010]">
                {(bearThesis ?? []).map((b, i) => (
                  <li key={i} className="flex gap-1.5">
                    <span className="text-bear">−</span>
                    <span>{b}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
          {typeof raw.debate_winner === "string" && (
            <div className="flex items-center justify-between border-t border-black/[0.06] pt-2">
              <span className="text-[12px] text-[#616161]">Winner</span>
              <Badge tone={signalTone(raw.debate_winner)}>{raw.debate_winner}</Badge>
            </div>
          )}
          {typeof raw.key_risk === "string" && raw.key_risk && (
            <p className="text-[11.5px] text-gold">Key risk: {raw.key_risk}</p>
          )}
        </div>
      )}

      {pmDecision && (
        <div className="space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-[12px] text-[#616161]">Proposal</span>
            <Badge tone={signalTone(pmDecision)}>{pmDecision}</Badge>
          </div>
          <KVRow k="Proposed Qty" v={String(raw.quantity_shares ?? 0)} />
          <KVRow
            k="Est. Value"
            v={formatINR(Number(raw.estimated_trade_value_inr ?? 0))}
          />
          <KVRow k="Horizon" v={`${raw.horizon_days ?? 0}d`} />
          <KVRow k="LLM Target" v={formatINR(Number(raw.target_price ?? 0))} />
          <KVRow k="LLM Stop" v={formatINR(Number(raw.stop_loss_price ?? 0))} />
          <KVRow
            k="R:R"
            v={Number(raw.risk_reward_ratio ?? 0).toFixed(2)}
            emphasis
          />
          {typeof raw.agent_agreement === "string" && (
            <KVRow k="Agreement" v={raw.agent_agreement} />
          )}
          {typeof raw.primary_thesis === "string" && raw.primary_thesis && (
            <p className="pt-1 text-[11.5px] italic text-[#616161]">
              {raw.primary_thesis}
            </p>
          )}
          {Array.isArray(raw.kill_conditions) && raw.kill_conditions.length > 0 && (
            <ul className="space-y-0.5 pt-1 text-[11.5px] text-[#616161]">
              {(raw.kill_conditions as string[]).map((k, i) => (
                <li key={i} className="flex gap-1.5">
                  <span className="text-bear">×</span>
                  <span>{k}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * Shared grid rendering agent outputs consistently on Stock Deep Dive and Report.
 */
export function AgentOutputsGrid({ outputs }: { outputs: AgentOutputsMap }) {
  const hasAny = Boolean(
    outputs.news || outputs.technical || outputs.fundamentals || outputs.bull_bear || outputs.pm
  );
  if (!hasAny) {
    return (
      <p className="text-[13px] text-[#616161]">
        No agent research outputs recorded for this stock.
      </p>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
      <AgentCard title="News Sentiment" raw={outputs.news} />
      <AgentCard title="Technical" raw={outputs.technical} />
      <AgentCard title="Fundamentals" raw={outputs.fundamentals} />
      <AgentCard title="Bull / Bear Debate" raw={outputs.bull_bear} />
      <AgentCard title="Portfolio Manager" raw={outputs.pm} />
    </div>
  );
}
