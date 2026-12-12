import { NextRequest, NextResponse } from "next/server";
import { getPool } from "@/lib/db";
import { getProfile } from "@/lib/supabase-data";
import { INSTANCE_ID, requireSession } from "@/lib/server-auth";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const profile = await getProfile();
    return NextResponse.json(profile);
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load profile" },
      { status: 500 }
    );
  }
}

export async function PUT(request: NextRequest) {
  const denied = await requireSession(request);
  if (denied) return denied;

  try {
    const body = await request.json();
    const horizon = ["swing", "positional", "long_term"].includes(body.horizon)
      ? body.horizon
      : "swing";
    const riskPct = Math.min(0.05, Math.max(0.001, Number(body.risk_pct ?? 0.01)));
    const maxPos = Math.min(20, Math.max(1, Math.round(Number(body.max_positions ?? 5))));
    const capitalInr = Math.max(10_000, Number(body.capital_inr ?? 1_000_000));
    const autopilotEnabled = Boolean(body.autopilot_enabled ?? true);
    const slackEnabled = Boolean(body.slack_enabled ?? false);

    const pool = getPool();
    const { rows } = await pool.query(
      `INSERT INTO profile (
         instance_id, horizon, risk_pct, max_positions, capital_inr,
         autopilot_enabled, slack_enabled, updated_at
       ) VALUES ($1, $2, $3, $4, $5, $6, $7, NOW())
       ON CONFLICT (instance_id) DO UPDATE SET
         horizon = EXCLUDED.horizon,
         risk_pct = EXCLUDED.risk_pct,
         max_positions = EXCLUDED.max_positions,
         capital_inr = EXCLUDED.capital_inr,
         autopilot_enabled = EXCLUDED.autopilot_enabled,
         slack_enabled = EXCLUDED.slack_enabled,
         updated_at = NOW()
       RETURNING *`,
      [INSTANCE_ID, horizon, riskPct, maxPos, capitalInr, autopilotEnabled, slackEnabled]
    );
    return NextResponse.json({ ...rows[0], exists: true });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to save profile" },
      { status: 500 }
    );
  }
}
