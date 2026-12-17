import { cookies } from "next/headers";

export const DATE_COOKIE_NAME = "quants_selected_date";
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Current calendar date in IST formatted as YYYY-MM-DD.
 */
export function getTodayIstDate(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

/**
 * Read the globally selected run date from request cookies, if valid.
 */
export function getServerSelectedDate(): string | undefined {
  const raw = cookies().get(DATE_COOKIE_NAME)?.value;
  return raw && DATE_RE.test(raw) ? raw : undefined;
}
