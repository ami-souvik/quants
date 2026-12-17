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
    from trader.nse import get_nse_client

    try:
        rows = get_nse_client().fetch_fii_dii()
        if rows:
            return True, "200", f"json len={len(rows)}"
        return False, "200", "empty response"
    except Exception as exc:
        return False, "ERR", str(exc)[:120]


def check_bhavcopy() -> tuple[bool, str, str]:
    from trader.discovery.calendar import prev_trading_day
    from trader.ingestion.bhavcopy import parse_bhavcopy_csv, parse_udiff_bhavcopy_zip
    from trader.nse import BhavcopyBlockedError, get_nse_client

    client = get_nse_client()
    probe_date = prev_trading_day(date.today())
    for _ in range(5):
        try:
            fetched = client.fetch_bhavcopy_csv(probe_date)
            if fetched is not None:
                raw_bytes, sha = fetched
                rows, univ_cnt = parse_bhavcopy_csv(raw_bytes, probe_date)
                if univ_cnt >= 490:
                    return True, "200", f"{probe_date.isoformat()} full rows={len(rows)} univ={univ_cnt} sha={sha[:8]}"
            udiff = client.fetch_udiff_bhavcopy_zip(probe_date)
            if udiff is not None:
                zip_bytes, sha = udiff
                rows, univ_cnt = parse_udiff_bhavcopy_zip(zip_bytes, probe_date)
                if univ_cnt >= 490:
                    return True, "200", f"{probe_date.isoformat()} udiff rows={len(rows)} univ={univ_cnt} sha={sha[:8]}"
            probe_date = prev_trading_day(probe_date)
        except BhavcopyBlockedError as exc:
            return False, "403", str(exc)[:120]
        except Exception as exc:
            return False, "ERR", str(exc)[:120]
    return False, "404", "no complete bhavcopy published in last 5 trading days"


def check_nse_endpoint(label: str, fn) -> tuple[bool, str, str]:
    try:
        data = fn()
        size = len(data) if hasattr(data, "__len__") else 0
        if size > 0:
            return True, "200", f"len={size}"
        return False, "200", "empty response"
    except Exception as exc:
        return False, "ERR", str(exc)[:120]


def main() -> int:
    from trader.nse import get_nse_client

    today = date.today()
    from_d = (today - timedelta(days=7)).strftime("%d-%m-%Y")
    to_d = (today + timedelta(days=7)).strftime("%d-%m-%Y")
    nse = get_nse_client()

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
        ("nse_corporate_actions", lambda: check_nse_endpoint("corporate_actions", lambda: nse.fetch_corporate_actions(from_d, to_d))),
        ("nse_holidays", lambda: check_nse_endpoint("holidays", nse.fetch_trading_holidays)),
        ("nse_asm", lambda: check_nse_endpoint("asm", nse.fetch_asm_symbols)),
        ("nse_gsm", lambda: check_nse_endpoint("gsm", nse.fetch_gsm_symbols)),
        ("nse_bhavcopy", check_bhavcopy),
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
