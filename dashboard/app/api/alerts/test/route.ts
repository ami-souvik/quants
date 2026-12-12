import { NextRequest, NextResponse } from "next/server";
import { requireSession } from "@/lib/server-auth";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  const denied = await requireSession(request);
  if (denied) return denied;

  const webhook = process.env.SLACK_WEBHOOK_URL;
  if (!webhook) {
    return NextResponse.json(
      { delivered: false, error: "SLACK_WEBHOOK_URL is not configured on the server" },
      { status: 400 }
    );
  }

  try {
    const res = await fetch(webhook, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: `PAPER · ${new Date().toISOString().slice(0, 10)} · Test Slack message from Quants Autopilot Dashboard`,
      }),
      signal: AbortSignal.timeout(5000),
    });
    if (!res.ok) {
      return NextResponse.json(
        { delivered: false, error: `Slack returned HTTP ${res.status}` },
        { status: 502 }
      );
    }
    return NextResponse.json({ delivered: true, error: null });
  } catch (err) {
    return NextResponse.json(
      { delivered: false, error: err instanceof Error ? err.message : "Slack request failed" },
      { status: 500 }
    );
  }
}
