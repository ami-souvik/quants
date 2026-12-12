import { NextRequest, NextResponse } from "next/server";
import { getPool } from "@/lib/db";
import { INSTANCE_ID, requireSession } from "@/lib/server-auth";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  const denied = await requireSession(request);
  if (denied) return denied;

  try {
    const body = await request.json();
    const enabled = Boolean(body.enabled);
    const pool = getPool();
    const { rows } = await pool.query(
      `INSERT INTO profile (instance_id, autopilot_enabled, updated_at)
       VALUES ($1, $2, NOW())
       ON CONFLICT (instance_id) DO UPDATE SET
         autopilot_enabled = EXCLUDED.autopilot_enabled,
         updated_at = NOW()
       RETURNING instance_id, autopilot_enabled`,
      [INSTANCE_ID, enabled]
    );
    return NextResponse.json(rows[0]);
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to toggle autopilot" },
      { status: 500 }
    );
  }
}
