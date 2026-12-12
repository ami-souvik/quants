"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Card } from "@polaris-frame/ui";
import { OptionGroup } from "@/components/OptionGroup";
import { formatINR, type HorizonType, type InvestorProfile } from "@/lib/api";

interface Props {
  initial: InvestorProfile;
}

export function ProfileForm({ initial }: Props) {
  const router = useRouter();
  const [horizon, setHorizon] = useState<HorizonType>(initial.horizon);
  const [riskPct, setRiskPct] = useState<number>(initial.risk_pct);
  const [maxPositions, setMaxPositions] = useState<number>(initial.max_positions);
  const [capitalInr, setCapitalInr] = useState<number>(initial.capital_inr);
  const [autopilotEnabled, setAutopilotEnabled] = useState<boolean>(
    initial.autopilot_enabled
  );
  const [slackEnabled, setSlackEnabled] = useState<boolean>(initial.slack_enabled);
  const [saving, setSaving] = useState(false);
  const [testingSlack, setTestingSlack] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const res = await fetch("/api/profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          horizon,
          risk_pct: riskPct,
          max_positions: maxPositions,
          capital_inr: capitalInr,
          autopilot_enabled: autopilotEnabled,
          slack_enabled: slackEnabled,
        }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      setMessage("Profile saved. Future runs will enforce these rules.");
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save profile");
    } finally {
      setSaving(false);
    }
  }

  async function handleTestSlack() {
    setTestingSlack(true);
    setMessage(null);
    setError(null);
    try {
      const res = await fetch("/api/alerts/test", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.delivered) {
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      setMessage("Test Slack message delivered.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Slack test failed");
    } finally {
      setTestingSlack(false);
    }
  }

  const maxStopLabel =
    horizon === "swing" ? "8%" : horizon === "positional" ? "15%" : "25%";
  const horizonWindowLabel =
    horizon === "swing"
      ? "up to 15 trading days"
      : horizon === "positional"
      ? "up to 126 trading days"
      : "open-ended";

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <form onSubmit={handleSave} className="space-y-4 lg:col-span-2">
        <Card title="Trading Rules" subtitle="Answer once — every gate and sizing calculation obeys these limits">
          <div className="space-y-5">
            <OptionGroup<HorizonType>
              label="1. Holding horizon"
              value={horizon}
              onChange={setHorizon}
              options={[
                { value: "swing", label: "Swing", hint: "Up to 15d · stop ≤ 8%" },
                { value: "positional", label: "Positional", hint: "Up to 6m · stop ≤ 15%" },
                { value: "long_term", label: "Long term", hint: "Open · stop ≤ 25%" },
              ]}
            />

            <OptionGroup<number>
              label="2. Risk per trade"
              value={riskPct}
              onChange={setRiskPct}
              options={[
                { value: 0.005, label: "0.5%", hint: formatINR(capitalInr * 0.005) },
                { value: 0.01, label: "1.0%", hint: formatINR(capitalInr * 0.01) },
                { value: 0.02, label: "2.0%", hint: formatINR(capitalInr * 0.02) },
              ]}
            />

            <OptionGroup<number>
              label="3. Max open positions"
              value={maxPositions}
              onChange={setMaxPositions}
              options={[
                { value: 3, label: "3 positions", hint: "Concentrated" },
                { value: 5, label: "5 positions", hint: "Balanced" },
                { value: 8, label: "8 positions", hint: "Diversified" },
              ]}
            />

            <div className="grid grid-cols-1 gap-4 border-t border-black/[0.08] pt-4 sm:grid-cols-2">
              <label className="block space-y-1.5">
                <span className="text-[13px] font-medium text-[#101010]">
                  Paper capital (₹)
                </span>
                <input
                  type="number"
                  min={10000}
                  step={10000}
                  value={capitalInr}
                  onChange={(e) => setCapitalInr(Number(e.target.value))}
                  className="min-h-[44px] w-full border border-black/[0.15] bg-[#ffffff] px-3 font-mono text-[14px] text-[#101010] focus:outline-none focus:ring-2 focus:ring-[#101010]"
                />
              </label>

              <div className="space-y-2.5 pt-1">
                <label className="flex min-h-[44px] cursor-pointer items-center justify-between border border-black/[0.15] px-3">
                  <span className="text-[13px] font-medium text-[#101010]">
                    Autopilot paper trading
                  </span>
                  <input
                    type="checkbox"
                    checked={autopilotEnabled}
                    onChange={(e) => setAutopilotEnabled(e.target.checked)}
                    className="h-5 w-5 accent-[#101010]"
                  />
                </label>

                <label className="flex min-h-[44px] cursor-pointer items-center justify-between border border-black/[0.15] px-3">
                  <span className="text-[13px] font-medium text-[#101010]">
                    Slack alerts enabled
                  </span>
                  <input
                    type="checkbox"
                    checked={slackEnabled}
                    onChange={(e) => setSlackEnabled(e.target.checked)}
                    className="h-5 w-5 accent-[#101010]"
                  />
                </label>
              </div>
            </div>

            {message && (
              <div className="border border-bull/30 bg-bull/10 px-3 py-2 text-[13px] text-bull">
                {message}
              </div>
            )}
            {error && (
              <div className="border border-bear/30 bg-bear/10 px-3 py-2 text-[13px] text-bear">
                {error}
              </div>
            )}

            <div className="flex flex-wrap gap-3 pt-1">
              <button
                type="submit"
                disabled={saving}
                className="min-h-[44px] border border-[#101010] bg-[#101010] px-5 text-[13px] font-medium text-[#ffffff] hover:opacity-90 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-[#101010]"
              >
                {saving ? "Saving..." : "Save profile"}
              </button>
              <button
                type="button"
                disabled={testingSlack}
                onClick={handleTestSlack}
                className="min-h-[44px] border border-black/[0.15] bg-[#ffffff] px-4 text-[13px] font-medium text-[#101010] hover:bg-[#f7f7f7] disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-[#101010]"
              >
                {testingSlack ? "Sending..." : "Send test Slack message"}
              </button>
            </div>
          </div>
        </Card>
      </form>

      <Card title="Saved Rules" subtitle="Active constraints enforced by Python code">
        <dl className="divide-y divide-black/[0.08] text-[13px]">
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Horizon</dt>
            <dd className="font-mono font-medium text-[#101010]">{horizonWindowLabel}</dd>
          </div>
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Risk per trade</dt>
            <dd className="font-mono font-medium text-[#101010]">
              {(riskPct * 100).toFixed(1)}% ({formatINR(capitalInr * riskPct)})
            </dd>
          </div>
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Max stop distance</dt>
            <dd className="font-mono font-medium text-[#101010]">{maxStopLabel}</dd>
          </div>
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Max open positions</dt>
            <dd className="font-mono font-medium text-[#101010]">{maxPositions}</dd>
          </div>
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Autopilot position cap</dt>
            <dd className="font-mono font-medium text-[#101010]">10% of NAV</dd>
          </div>
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Hard position cap</dt>
            <dd className="font-mono font-medium text-[#101010]">15% of NAV</dd>
          </div>
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Drawdown breaker</dt>
            <dd className="font-mono font-medium text-[#101010]">10% from peak</dd>
          </div>
          <div className="flex justify-between py-2.5">
            <dt className="text-[#616161]">Weekly loss brake</dt>
            <dd className="font-mono font-medium text-[#101010]">3% of NAV</dd>
          </div>
        </dl>
      </Card>
    </div>
  );
}
