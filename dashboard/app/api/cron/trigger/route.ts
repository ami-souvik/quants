import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const ALLOWED_WORKFLOWS = new Set([
  "pre_market.yml",
  "post_close.yml",
  "weekly_review.yml",
]);

function getIstWeekday(): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Kolkata",
    weekday: "short",
  }).format(new Date());
}

/**
 * Deterministic GitHub workflow_dispatch trigger for Vercel Cron (or external scheduler).
 * Usage: GET /api/cron/trigger?workflow=pre_market.yml
 * Requires Authorization: Bearer <CRON_SECRET> when CRON_SECRET is set,
 * and GITHUB_DISPATCH_TOKEN (repo Actions:write) to dispatch on GitHub.
 */
export async function GET(request: NextRequest) {
  const cronSecret = process.env.CRON_SECRET;
  const isVercelProd = process.env.VERCEL_ENV === "production";
  if (isVercelProd && !cronSecret) {
    return NextResponse.json(
      { error: "Server misconfigured: CRON_SECRET is required in production" },
      { status: 500 }
    );
  }
  if (cronSecret) {
    const authHeader = request.headers.get("authorization");
    if (authHeader !== `Bearer ${cronSecret}`) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
  }

  const workflow = request.nextUrl.searchParams.get("workflow") ?? "pre_market.yml";
  if (!ALLOWED_WORKFLOWS.has(workflow)) {
    return NextResponse.json({ error: "Unsupported workflow" }, { status: 400 });
  }

  const weekday = getIstWeekday();
  if (workflow === "weekly_review.yml" && weekday !== "Sat") {
    return NextResponse.json({ ok: true, skipped: "not_saturday", workflow });
  }
  if (workflow !== "weekly_review.yml" && (weekday === "Sat" || weekday === "Sun")) {
    return NextResponse.json({ ok: true, skipped: "weekend", workflow });
  }

  const token = process.env.GITHUB_DISPATCH_TOKEN;
  if (!token) {
    return NextResponse.json({
      ok: true,
      skipped: "GITHUB_DISPATCH_TOKEN not set",
      workflow,
    });
  }

  const repo = process.env.GITHUB_REPO || "ami-souvik/quants";
  const ref = process.env.GITHUB_REF || "main";

  const res = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref }),
      cache: "no-store",
    }
  );

  if (!res.ok) {
    const body = await res.text().catch(() => "");
    return NextResponse.json(
      { ok: false, status: res.status, workflow, error: body.slice(0, 300) },
      { status: 502 }
    );
  }

  return NextResponse.json({ ok: true, dispatched: workflow, repo, ref });
}
