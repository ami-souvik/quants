import { NextRequest, NextResponse } from "next/server";
import { getPool } from "@/lib/db";
import { INSTANCE_ID, requireSession } from "@/lib/server-auth";

export const dynamic = "force-dynamic";

const WHITELISTED_KEYS = new Set([
  "MIN_RR",
  "MIN_SCORE",
  "EVENT_WINDOW_DAYS",
  "STOP_METHOD",
]);

export async function POST(
  request: NextRequest,
  context: { params: { id: string } }
) {
  const denied = await requireSession(request);
  if (denied) return denied;

  const proposalId = Number(context.params.id);
  if (!Number.isFinite(proposalId)) {
    return NextResponse.json({ error: "Invalid proposal id" }, { status: 400 });
  }

  try {
    const body = await request.json();
    const decision = String(body.decision ?? "").toUpperCase();
    if (decision !== "APPROVE" && decision !== "REJECT") {
      return NextResponse.json({ error: "Decision must be APPROVE or REJECT" }, { status: 400 });
    }
    const status = decision === "APPROVE" ? "APPROVED" : "REJECTED";

    const pool = getPool();
    const { rows } = await pool.query(
      `UPDATE rule_proposals
       SET status = $1, decided_at = NOW()
       WHERE id = $2 AND instance_id = $3
       RETURNING *`,
      [status, proposalId, INSTANCE_ID]
    );
    const row = rows[0];
    if (!row) {
      return NextResponse.json({ error: "Proposal not found" }, { status: 404 });
    }

    if (status === "APPROVED") {
      if (!WHITELISTED_KEYS.has(row.key)) {
        return NextResponse.json(
          { error: `Key '${row.key}' is not whitelisted for override` },
          { status: 400 }
        );
      }
      await pool.query(
        `INSERT INTO rule_overrides (instance_id, key, value, approved_at)
         VALUES ($1, $2, $3, NOW())
         ON CONFLICT (instance_id, key) DO UPDATE SET
           value = EXCLUDED.value,
           approved_at = NOW()`,
        [INSTANCE_ID, row.key, row.proposed_value]
      );
    }

    return NextResponse.json(row);
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to update proposal" },
      { status: 500 }
    );
  }
}
