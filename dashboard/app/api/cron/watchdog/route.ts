import { NextRequest, NextResponse } from "next/server";
import { assertDatabaseUrl, getPool } from "@/lib/db";

export const dynamic = "force-dynamic";

function getIstDateInfo(now: Date = new Date()) {
  const istStr = now.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }); // YYYY-MM-DD
  const weekday = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Kolkata",
    weekday: "short",
  }).format(now);
  // DD-MMM-YYYY format used by NSE holiday-master (e.g. 26-Jan-2026)
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).formatToParts(now);
  const day = parts.find((p) => p.type === "day")?.value ?? "";
  const month = parts.find((p) => p.type === "month")?.value ?? "";
  const year = parts.find((p) => p.type === "year")?.value ?? "";
  const nseDateStr = `${day}-${month}-${year}`;

  return { istDate: istStr, weekday, nseDateStr };
}

type HolidayCheck =
  | { certain: true; isHoliday: boolean }
  | { certain: false };

async function checkNseHoliday(nseDateStr: string): Promise<HolidayCheck> {
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    const res = await fetch(
      "https://www.nseindia.com/api/holiday-master?type=trading",
      {
        headers: {
          "User-Agent": "Mozilla/5.0",
          Accept: "application/json",
          Referer: "https://www.nseindia.com/",
        },
        signal: controller.signal,
        cache: "no-store",
      }
    );
    clearTimeout(timeout);
    if (!res.ok) return { certain: false };
    const data = (await res.json()) as { CM?: Array<{ tradingDate?: string }> };
    if (!Array.isArray(data?.CM)) return { certain: false };
    const isHoliday = data.CM.some(
      (entry) => entry.tradingDate?.trim().toLowerCase() === nseDateStr.toLowerCase()
    );
    return { certain: true, isHoliday };
  } catch {
    return { certain: false };
  }
}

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

  const { istDate, weekday, nseDateStr } = getIstDateInfo();

  if (weekday === "Sat" || weekday === "Sun") {
    return NextResponse.json({ ok: true, skipped: "weekend", date: istDate });
  }

  const holiday = await checkNseHoliday(nseDateStr);
  if (!holiday.certain) {
    // Fail safe: if unsure whether today is an NSE holiday, do nothing.
    return NextResponse.json({
      ok: true,
      skipped: "holiday_check_uncertain",
      date: istDate,
    });
  }
  if (holiday.isHoliday) {
    return NextResponse.json({
      ok: true,
      skipped: "nse_holiday",
      date: istDate,
    });
  }

  assertDatabaseUrl();
  const pool = getPool();
  const instanceId = process.env.INSTANCE_ID ?? "main";
  const { rows } = await pool.query<{ run_date: string }>(
    `SELECT run_date::text
     FROM daily_reports
     WHERE instance_id = $1 AND run_date = $2::date AND completed_at IS NOT NULL
     LIMIT 1`,
    [instanceId, istDate]
  );

  if (rows.length > 0) {
    return NextResponse.json({
      ok: true,
      status: "present",
      date: istDate,
    });
  }

  const slackUrl = process.env.SLACK_WEBHOOK_URL;
  let alerted = false;
  if (slackUrl) {
    try {
      const resp = await fetch(slackUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: `WATCHDOG_ALERT: No completed post_close run recorded for ${istDate} by 19:37 IST.`,
        }),
      });
      alerted = resp.ok;
    } catch {
      alerted = false;
    }
  }

  return NextResponse.json({
    ok: false,
    status: "missing",
    date: istDate,
    alerted,
  });
}
