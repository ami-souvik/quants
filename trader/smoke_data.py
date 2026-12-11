"""
Data source smoke test — checks each external data source for reachability and cloud-IP blocking.

Usage:
    python -m trader.smoke_data
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

import feedparser
import httpx
import yfinance as yf


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/xml, application/xml, */*",
    "Referer": "https://www.nseindia.com/",
}


def check_yfinance() -> tuple[bool, str, str]:
    try:
        end = date.today()
        start = end - timedelta(days=7)
        df = yf.download("RELIANCE.NS", start=start.isoformat(), end=end.isoformat(), progress=False)
        if df is not None and not df.empty:
            return True, "200", f"{len(df)} rows"
        return False, "200/empty", "empty dataframe"
    except Exception as exc:
        return False, "ERR", str(exc)[:120]


def check_http_rss(url: str) -> tuple[bool, str, str]:
    try:
        with httpx.Client(follow_redirects=True, timeout=15.0, headers=HEADERS) as client:
            resp = client.get(url)
        status = str(resp.status_code)
        if resp.status_code >= 400:
            return False, status, f"HTTP {resp.status_code}"
        parsed = feedparser.parse(resp.text)
        n_entries = len(parsed.entries)
        if n_entries > 0:
            return True, status, f"{n_entries} entries"
        return False, status, "0 entries parsed"
    except Exception as exc:
        return False, "ERR", str(exc)[:120]


def check_http_json(url: str, params: dict | None = None) -> tuple[bool, str, str]:
    try:
        with httpx.Client(follow_redirects=True, timeout=15.0, headers=HEADERS) as client:
            resp = client.get(url, params=params)
        status = str(resp.status_code)
        if resp.status_code >= 400:
            return False, status, f"HTTP {resp.status_code}"
        data = resp.json()
        size = len(data) if isinstance(data, (list, dict)) else 0
        return True, status, f"json len={size}"
    except Exception as exc:
        return False, "ERR", str(exc)[:120]


def check_fii_dii() -> tuple[bool, str, str]:
    ok, status, detail = check_http_json("https://www.nseindia.com/api/fiidiiTradeReact")
    if ok:
        return ok, status, detail
    try:
        from nselib.capital_market.capital_market_data import fii_dii_trading_activity

        df = fii_dii_trading_activity()
        if df is not None and not df.empty:
            return True, status, f"nselib fallback {len(df)} rows (direct HTTP {status})"
        return False, status, f"direct={detail}; nselib empty"
    except Exception as exc:
        return False, status, f"direct={detail}; nselib={str(exc)[:80]}"


def main() -> int:
    today = date.today()
    from_d = (today - timedelta(days=7)).strftime("%d-%m-%Y")
    to_d = (today + timedelta(days=7)).strftime("%d-%m-%Y")

    checks = [
        ("yfinance_price", check_yfinance),
        (
            "rss_nse_financial_results",
            lambda: check_http_rss("https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml"),
        ),
        (
            "rss_economic_times",
            lambda: check_http_rss("https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
        ),
        (
            "rss_livemint",
            lambda: check_http_rss("https://www.livemint.com/rss/markets"),
        ),
        (
            "rss_business_standard",
            lambda: check_http_rss("https://www.business-standard.com/rss/markets-106.rss"),
        ),
        ("fii_dii", check_fii_dii),
        (
            "nse_corporate_actions",
            lambda: check_http_json(
                "https://www.nseindia.com/api/corporates-corporateActions",
                params={"index": "equities", "from_date": from_d, "to_date": to_d},
            ),
        ),
        (
            "nse_holidays",
            lambda: check_http_json(
                "https://www.nseindia.com/api/holiday-master",
                params={"type": "trading"},
            ),
        ),
    ]

    any_failed = False
    for name, fn in checks:
        ok, http_status, detail = fn()
        verdict = "PASS" if ok else "FAIL"
        if not ok:
            any_failed = True
        print(f"[{verdict}] {name} | http={http_status} | {detail}")

    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
