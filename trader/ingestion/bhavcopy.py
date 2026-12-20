"""
NSE full Bhavcopy (`sec_bhavdata_full_{ddmmyyyy}.csv`) ingestion, backward split/bonus
adjustment, universe coverage guard, and chunked yfinance single-day fallback.

Design rules:
  - Raw Bhavcopy OHLC (`EQ` and `BE` series) is stored keyed on `(trade_date, symbol, series)`
    so BL/block-deal rows cannot corrupt volume and EQ<->BE flips do not leave holes.
  - Steps 1-3 (fills, exits, NAV) ALWAYS use unadjusted (raw) bars, with any ex-date
    split/bonus factor applied directly to open positions and QUEUED pending orders.
  - Step 4 (Stage 1 scan, Stage 2 indicators & levels) uses backward-chained split-adjusted
    series (`factor = PREV_CLOSE_t / close_{t-1}` when > 3% off 1.0, volume scaled inversely).
"""
from __future__ import annotations

import csv
import io
import logging
import math
import time
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

import pandas as pd
import yfinance as yf

from trader.config.screen import CORPORATE_ACTION_THRESHOLD
from trader.discovery.calendar import is_nse_holiday
from trader.discovery.universe import get_equity_symbol_set
from trader.nse import BhavcopyBlockedError, NSEClient, get_nse_client

logger = logging.getLogger(__name__)

REQUIRED_BHAVCOPY_COLUMNS = frozenset({
    "SYMBOL",
    "SERIES",
    "PREV_CLOSE",
    "OPEN_PRICE",
    "HIGH_PRICE",
    "LOW_PRICE",
    "CLOSE_PRICE",
    "TTL_TRD_QNTY",
    "DELIV_QTY",
    "DELIV_PER",
})

ALLOWED_SERIES = frozenset({"EQ", "BE"})
SPLIT_THRESHOLD = CORPORATE_ACTION_THRESHOLD

REQUIRED_UDIFF_COLUMNS = frozenset({
    "TckrSymb",
    "SctySrs",
    "PrvsClsgPric",
    "OpnPric",
    "HghPric",
    "LwPric",
    "ClsPric",
    "TtlTradgVol",
})


@dataclass
class SplitEvent:
    symbol: str
    ex_date: str
    factor: float
    prev_close: float
    prior_close: float


@dataclass
class BhavcopySyncResult:
    trade_date: str
    ready: bool
    stale_reason: str = ""
    used_yfinance_fallback: bool = False
    blocked: bool = False
    source: str = ""
    file_sha256: str = ""
    universe_coverage: int = 0
    universe_total: int = 0
    backfilled_dates: list[str] = field(default_factory=list)
    split_events: dict[str, list[SplitEvent]] = field(default_factory=dict)


def _to_float_or_none(val: str | None) -> float | None:
    if val is None:
        return None
    s = val.strip()
    if not s or s == "-":
        return None
    try:
        f = float(s)
        return None if math.isnan(f) else f
    except ValueError:
        return None


def _to_int_or_none(val: str | None) -> int | None:
    f = _to_float_or_none(val)
    if f is None:
        return None
    return int(round(f))


def parse_bhavcopy_csv(
    raw_bytes: bytes,
    trade_date: date,
    *,
    universe_symbols: set[str] | None = None,
    keep_symbols: set[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """
    Parse raw NSE `sec_bhavdata_full_{ddmmyyyy}.csv` bytes strictly.
    - Strips whitespace on headers & values.
    - Asserts `REQUIRED_BHAVCOPY_COLUMNS`; raises ValueError loudly on format churn.
    - Keeps only `SERIES in ('EQ', 'BE')` (ignores BL/block-deal/debt rows).
    - Coerces '-' in delivery/numeric fields to None.

    Returns `(rows_to_persist, universe_symbols_present_count)`.
    """
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise ValueError("Empty bhavcopy CSV") from exc

    headers = [h.strip() for h in raw_headers]
    missing = REQUIRED_BHAVCOPY_COLUMNS - set(headers)
    if missing:
        raise ValueError(f"Bhavcopy schema mismatch — missing required columns: {sorted(missing)}")

    idx = {name: i for i, name in enumerate(headers)}
    universe = universe_symbols if universe_symbols is not None else get_equity_symbol_set()
    allowed = keep_symbols  # None => keep all parsed EQ/BE symbols

    def _cell(row: list[str], col: str) -> str:
        pos = idx.get(col)
        if pos is None or pos >= len(row):
            return ""
        return row[pos].strip()

    parsed_rows: list[dict[str, Any]] = []
    present_in_universe: set[str] = set()
    date_iso = trade_date.isoformat()

    for raw_row in reader:
        if not raw_row:
            continue
        sym = _cell(raw_row, "SYMBOL").upper()
        series = _cell(raw_row, "SERIES").upper()
        if not sym or series not in ALLOWED_SERIES:
            continue

        open_p = _to_float_or_none(_cell(raw_row, "OPEN_PRICE"))
        high_p = _to_float_or_none(_cell(raw_row, "HIGH_PRICE"))
        low_p = _to_float_or_none(_cell(raw_row, "LOW_PRICE"))
        close_p = _to_float_or_none(_cell(raw_row, "CLOSE_PRICE"))
        if open_p is None or high_p is None or low_p is None or close_p is None:
            continue

        if sym in universe:
            present_in_universe.add(sym)

        if allowed is not None and sym not in allowed:
            continue

        vol = _to_int_or_none(_cell(raw_row, "TTL_TRD_QNTY")) or 0
        parsed_rows.append({
            "trade_date": date_iso,
            "symbol": sym,
            "series": series,
            "isin": _cell(raw_row, "ISIN_CODE").upper(),
            "prev_close": _to_float_or_none(_cell(raw_row, "PREV_CLOSE")),
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "last_price": _to_float_or_none(_cell(raw_row, "LAST_PRICE")),
            "avg_price": _to_float_or_none(_cell(raw_row, "AVG_PRICE")),
            "volume": vol,
            "turnover_lacs": _to_float_or_none(_cell(raw_row, "TURNOVER_LACS")),
            "deliv_qty": _to_int_or_none(_cell(raw_row, "DELIV_QTY")),
            "deliv_pct": _to_float_or_none(_cell(raw_row, "DELIV_PER")),
        })

    return parsed_rows, len(present_in_universe)


def parse_mto_delivery(raw_bytes: bytes) -> dict[tuple[str, str], tuple[int | None, float | None]]:
    """
    Parse NSE `MTO_{ddmmyyyy}.DAT` delivery positions file.
    Record Type 20 lines have: `20,<SrNo>,<Symbol>,<Series>,<QtyTraded>,<DelivQty>,<DelivPct>`.
    Returns mapping `{(SYMBOL, SERIES): (deliv_qty, deliv_pct)}`.
    """
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    result: dict[tuple[str, str], tuple[int | None, float | None]] = {}
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 7 and parts[0] == "20":
            sym = parts[2].upper()
            series = parts[3].upper()
            if sym and series in ALLOWED_SERIES:
                result[(sym, series)] = (
                    _to_int_or_none(parts[5]),
                    _to_float_or_none(parts[6]),
                )
    return result


def parse_udiff_bhavcopy_zip(
    zip_bytes: bytes,
    trade_date: date,
    *,
    delivery_map: dict[tuple[str, str], tuple[int | None, float | None]] | None = None,
    universe_symbols: set[str] | None = None,
    keep_symbols: set[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """
    Parse NSE UDiFF Common Bhavcopy ZIP (`BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip`)
    and optionally join delivery data from `MTO_{ddmmyyyy}.DAT`.
    Raises ValueError loudly on schema mismatch.
    """
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            raise ValueError("UDiFF bhavcopy ZIP contains no CSV file")
        text = zf.read(csv_names[0]).decode("utf-8-sig", errors="replace")

    reader = csv.reader(io.StringIO(text))
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise ValueError("Empty UDiFF bhavcopy CSV") from exc

    headers = [h.strip() for h in raw_headers]
    missing = REQUIRED_UDIFF_COLUMNS - set(headers)
    if missing:
        raise ValueError(f"UDiFF bhavcopy schema mismatch — missing columns: {sorted(missing)}")

    idx = {name: i for i, name in enumerate(headers)}
    universe = universe_symbols if universe_symbols is not None else get_equity_symbol_set()
    deliv = delivery_map or {}
    date_iso = trade_date.isoformat()

    def _cell(row: list[str], col: str) -> str:
        pos = idx.get(col)
        if pos is None or pos >= len(row):
            return ""
        return row[pos].strip()

    parsed_rows: list[dict[str, Any]] = []
    present_in_universe: set[str] = set()

    for raw_row in reader:
        if not raw_row:
            continue
        sym = _cell(raw_row, "TckrSymb").upper()
        series = _cell(raw_row, "SctySrs").upper()
        if not sym or series not in ALLOWED_SERIES:
            continue

        open_p = _to_float_or_none(_cell(raw_row, "OpnPric"))
        high_p = _to_float_or_none(_cell(raw_row, "HghPric"))
        low_p = _to_float_or_none(_cell(raw_row, "LwPric"))
        close_p = _to_float_or_none(_cell(raw_row, "ClsPric"))
        if open_p is None or high_p is None or low_p is None or close_p is None:
            continue

        if sym in universe:
            present_in_universe.add(sym)

        if keep_symbols is not None and sym not in keep_symbols:
            continue

        trf_val = _to_float_or_none(_cell(raw_row, "TtlTrfVal"))
        turnover_lacs = round(trf_val / 1e5, 4) if trf_val is not None else None
        deliv_qty, deliv_pct = deliv.get((sym, series), (None, None))

        parsed_rows.append({
            "trade_date": date_iso,
            "symbol": sym,
            "series": series,
            "isin": _cell(raw_row, "ISIN").upper(),
            "prev_close": _to_float_or_none(_cell(raw_row, "PrvsClsgPric")),
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "last_price": _to_float_or_none(_cell(raw_row, "LastPric")),
            "avg_price": None,
            "volume": _to_int_or_none(_cell(raw_row, "TtlTradgVol")) or 0,
            "turnover_lacs": turnover_lacs,
            "deliv_qty": deliv_qty,
            "deliv_pct": deliv_pct,
        })

    return parsed_rows, len(present_in_universe)


def deduplicate_symbol_bars(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Collapse rows for one symbol across `trade_date`, preferring `EQ` if both
    `EQ` and `BE` appear on the same day while keeping `BE`-only days intact.
    Returns rows sorted ascending by date with canonical `date` key.
    """
    by_date: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = str(r.get("trade_date") or r.get("date") or "")[:10]
        if not d:
            continue
        series = str(r.get("series", "EQ")).upper()
        existing = by_date.get(d)
        if existing is None or (series == "EQ" and str(existing.get("series", "")).upper() != "EQ"):
            by_date[d] = {
                "date": d,
                "series": series,
                "prev_close": float(r["prev_close"]) if r.get("prev_close") is not None else None,
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": int(r.get("volume", 0) or 0),
                "deliv_pct": float(r["deliv_pct"]) if r.get("deliv_pct") is not None else None,
            }
    return [by_date[d] for d in sorted(by_date)]


def adjust_bars_for_splits(
    raw_bars: list[dict[str, Any]],
    *,
    symbol: str = "",
    threshold: float = SPLIT_THRESHOLD,
) -> tuple[list[dict[str, Any]], list[SplitEvent]]:
    """
    Build a backward-adjusted OHLCV series from raw chronological Bhavcopy bars.
    On any day `t` where `factor = prev_close_t / raw_close_{t-1}` deviates from 1.0
    by more than `threshold` (default 3%), scale all earlier bars' prices by `factor`
    and earlier volumes inversely by `1 / factor`.
    """
    ordered = deduplicate_symbol_bars(raw_bars)
    if not ordered:
        return [], []

    adjusted = [dict(b) for b in ordered]
    events: list[SplitEvent] = []

    for i in range(1, len(ordered)):
        prev_close_t = ordered[i].get("prev_close")
        prior_raw_close = ordered[i - 1]["close"]
        if not prev_close_t or prev_close_t <= 0 or prior_raw_close <= 0:
            continue
        factor = float(prev_close_t) / float(prior_raw_close)
        if abs(factor - 1.0) > threshold:
            events.append(SplitEvent(
                symbol=symbol,
                ex_date=ordered[i]["date"],
                factor=round(factor, 6),
                prev_close=float(prev_close_t),
                prior_close=float(prior_raw_close),
            ))
            inv_factor = 1.0 / factor
            for j in range(i):
                for col in ("open", "high", "low", "close"):
                    adjusted[j][col] = round(float(adjusted[j][col]) * factor, 4)
                if adjusted[j].get("prev_close") is not None:
                    adjusted[j]["prev_close"] = round(float(adjusted[j]["prev_close"]) * factor, 4)
                adjusted[j]["volume"] = int(round(float(adjusted[j]["volume"]) * inv_factor))

    return adjusted, events


def apply_split_events_to_ledger(
    *,
    trade_date: str,
    ledger: Any,
    queued_orders: list[dict[str, Any]],
    split_events: dict[str, list[SplitEvent]],
) -> list[SplitEvent]:
    """
    If any open position or QUEUED pending order hits an ex-date on `trade_date`,
    scale qty inversely and entry/stop/target levels by `factor` BEFORE Steps 1-2
    execute raw fills/exits on `trade_date`.
    """
    applied: list[SplitEvent] = []
    for sym, events in split_events.items():
        todays = [ev for ev in events if ev.ex_date == trade_date]
        if not todays:
            continue
        factor = todays[-1].factor
        applied.extend(todays)

        pos = ledger.positions.get(sym)
        if pos is not None and pos.qty > 0:
            pos.qty = max(1, int(round(pos.qty / factor)))
            pos.avg_price = round(pos.avg_price * factor, 4)
            if pos.stop_loss_price > 0:
                pos.stop_loss_price = round(pos.stop_loss_price * factor, 4)
            if pos.target_price > 0:
                pos.target_price = round(pos.target_price * factor, 4)
            if pos.current_price > 0:
                pos.current_price = round(pos.current_price * factor, 4)
            logger.info("[bhavcopy][%s] Adjusted open position for ex-date %s (factor=%.4f)", sym, trade_date, factor)

        for order in queued_orders:
            if str(order.get("symbol", "")).upper() != sym:
                continue
            if str(order.get("created_date", ""))[:10] >= trade_date:
                continue
            order["qty"] = max(1, int(round(int(order.get("qty", 0)) / factor)))
            for k in ("entry_low", "entry_high", "stop", "target1", "target2"):
                if order.get(k) is not None and float(order[k]) > 0:
                    order[k] = round(float(order[k]) * factor, 4)
            logger.info("[bhavcopy][%s] Adjusted queued order %s for ex-date %s (factor=%.4f)", sym, order.get("id"), trade_date, factor)

    return applied


def fetch_yfinance_day_fallback(
    symbols: list[str],
    trade_date_str: str,
    *,
    chunk_size: int = 50,
    pause_seconds: float = 0.5,
) -> list[dict[str, Any]]:
    """
    Chunked single-day yfinance fallback (for cloud-blocked days only).
    Never mutates prior days' Bhavcopy history; only fetches `trade_date_str` bar.
    """
    dt = date.fromisoformat(trade_date_str)
    start = (dt - timedelta(days=5)).isoformat()
    end = (dt + timedelta(days=1)).isoformat()
    rows: list[dict[str, Any]] = []

    for i in range(0, len(symbols), chunk_size):
        chunk = [s.strip().upper() for s in symbols[i : i + chunk_size]]
        yf_syms = [f"{s}.NS" for s in chunk]
        try:
            df = yf.download(
                yf_syms,
                start=start,
                end=end,
                auto_adjust=False,
                group_by="ticker",
                threads=False,
                progress=False,
            )
        except Exception as exc:
            logger.warning("[bhavcopy] yfinance chunk fallback failed: %s", exc)
            continue
        if df is None or df.empty:
            continue

        for sym in chunk:
            yf_key = f"{sym}.NS"
            try:
                sub = df[yf_key] if isinstance(df.columns, pd.MultiIndex) else df
                if sub is None or sub.empty:
                    continue
                sub = sub.dropna(subset=["Close"])
                for idx_dt, rec in sub.iterrows():
                    bar_date = pd.Timestamp(idx_dt).date().isoformat()
                    if bar_date != trade_date_str:
                        continue
                    rows.append({
                        "trade_date": trade_date_str,
                        "symbol": sym,
                        "series": "EQ",
                        "isin": "",
                        "prev_close": None,
                        "open": float(rec["Open"]),
                        "high": float(rec["High"]),
                        "low": float(rec["Low"]),
                        "close": float(rec["Close"]),
                        "volume": int(rec.get("Volume", 0) or 0),
                        "deliv_qty": None,
                        "deliv_pct": None,
                    })
            except Exception:
                continue
        if pause_seconds > 0 and i + chunk_size < len(symbols):
            time.sleep(pause_seconds)

    return rows


def _fetch_complete_day_bhavcopy(
    target_dt: date,
    *,
    client: NSEClient,
    shared_http: Any,
    equity_syms: set[str],
    keep_syms: set[str],
    min_required: int,
) -> tuple[list[dict[str, Any]], int, str, str, int | None]:
    """
    Fetch and parse one trading day's Bhavcopy with automatic UDiFF + MTO fallback
    when `sec_bhavdata_full` is 404 or truncated/shrunk (< min_required coverage).

    Returns `(rows, univ_cnt, sha, source, last_partial_cov)`.
    `rows` is non-empty only when `univ_cnt >= min_required`.
    """
    kw = {"client": shared_http} if shared_http is not None else {}
    last_partial_cov: int | None = None

    fetched_full = client.fetch_bhavcopy_csv(target_dt, **kw)
    if fetched_full is not None:
        raw_bytes, sha = fetched_full
        rows, univ_cnt = parse_bhavcopy_csv(
            raw_bytes, target_dt, universe_symbols=equity_syms, keep_symbols=keep_syms
        )
        if univ_cnt >= min_required:
            return rows, univ_cnt, sha, "nse_bhavcopy", None
        last_partial_cov = univ_cnt
        logger.warning(
            "[bhavcopy] sec_bhavdata_full incomplete for %s (%d/%d < %d) — trying UDiFF Common Bhavcopy",
            target_dt.isoformat(), univ_cnt, len(equity_syms), min_required,
        )

    fetch_udiff = getattr(client, "fetch_udiff_bhavcopy_zip", None)
    if callable(fetch_udiff):
        fetched_zip = fetch_udiff(target_dt, **kw)
        if isinstance(fetched_zip, tuple) and len(fetched_zip) == 2:
            zip_bytes, sha = fetched_zip
            deliv_map: dict[tuple[str, str], tuple[int | None, float | None]] = {}
            fetch_mto = getattr(client, "fetch_mto_delivery_dat", None)
            if callable(fetch_mto):
                try:
                    mto_res = fetch_mto(target_dt, **kw)
                    if isinstance(mto_res, tuple) and len(mto_res) == 2:
                        deliv_map = parse_mto_delivery(mto_res[0])
                except Exception as exc:
                    logger.debug("[bhavcopy] MTO delivery fetch failed for %s (continuing): %s", target_dt, exc)

            rows, univ_cnt = parse_udiff_bhavcopy_zip(
                zip_bytes,
                target_dt,
                delivery_map=deliv_map,
                universe_symbols=equity_syms,
                keep_symbols=keep_syms,
            )
            if univ_cnt >= min_required:
                logger.info(
                    "[bhavcopy] Using UDiFF Common Bhavcopy for %s (%d/%d symbols, mto_deliv=%d)",
                    target_dt.isoformat(), univ_cnt, len(equity_syms), len(deliv_map),
                )
                return rows, univ_cnt, sha, "nse_udiff_bhavcopy", None
            last_partial_cov = max(last_partial_cov or 0, univ_cnt)
            logger.warning(
                "[bhavcopy] UDiFF Bhavcopy also incomplete for %s (%d/%d < %d)",
                target_dt.isoformat(), univ_cnt, len(equity_syms), min_required,
            )

    return [], 0, "", "", last_partial_cov


def sync_bhavcopy_history(
    target_date: str,
    *,
    extra_symbols: set[str] | None = None,
    lookback_trading_days: int = 300,
    min_coverage_ratio: float = 0.99,
    poll_attempts: int = 1,
    poll_interval_seconds: float = 0.0,
    backfill_sleep_seconds: float = 0.25,
    db: Any = None,
    nse_client: NSEClient | None = None,
    is_holiday_fn: Callable[[str], bool] = is_nse_holiday,
    yf_fallback_fn: Callable[[list[str], str], list[dict[str, Any]]] | None = None,
) -> BhavcopySyncResult:
    """
    Ensure Postgres `bhavcopy_bars` has up to `lookback_trading_days` ending at `target_date`.
    - Always fills any missing weekdays since the latest stored date (prevents holes after
      interrupted runs), and backfills full lookback when DB has fewer than `lookback_trading_days`.
    - Reuses one HTTP session across all backfill requests and logs progress every 10 dates.
    - Requires universe coverage >= `int(round(len(universe) * min_coverage_ratio))` (~492/497 or 495/500).
    - On HTTP 403/block, falls back to chunked yfinance for `target_date` only and flags `used_yfinance_fallback=True`.
    - On missing/incomplete `target_date` with no fallback recovery, returns `ready=False` (caller emits DATA_STALE).
    """
    if db is None:
        from trader.storage import postgres as db
    client = nse_client or get_nse_client()
    fallback_loader = yf_fallback_fn or fetch_yfinance_day_fallback

    equity_syms = get_equity_symbol_set()
    keep_syms = set(equity_syms) | {s.strip().upper() for s in (extra_symbols or set()) if s}
    min_required = min(len(equity_syms), max(1, int(math.floor(len(equity_syms) * min_coverage_ratio))))

    res = BhavcopySyncResult(
        trade_date=target_date,
        ready=False,
        universe_total=len(equity_syms),
    )

    target_dt = date.fromisoformat(target_date)
    prior_dates = sorted(
        d for d in db.get_bhavcopy_distinct_dates(target_date, limit=lookback_trading_days + 30)
        if d < target_date
    )
    existing_set = set(prior_dates)

    # Determine which historical window needs gap-filling:
    # 1) Full lookback window if DB has fewer than lookback_trading_days - 1 prior sessions
    # 2) Otherwise always check recent gap since max(prior_dates) (capped at ~45 calendar days)
    if len(existing_set) < max(0, lookback_trading_days - 1):
        start_dt = target_dt - timedelta(days=int(lookback_trading_days * 1.6) + 15)
    elif prior_dates:
        latest_prior = date.fromisoformat(prior_dates[-1])
        start_dt = max(latest_prior + timedelta(days=1), target_dt - timedelta(days=60))
    else:
        start_dt = target_dt - timedelta(days=45)

    candidate_dates: list[date] = []
    cur = start_dt
    while cur < target_dt:
        ds = cur.isoformat()
        if cur.weekday() < 5 and ds not in existing_set and not is_holiday_fn(ds):
            candidate_dates.append(cur)
        cur += timedelta(days=1)

    new_http = getattr(client, "_new_client", None)
    shared_http = new_http() if callable(new_http) else None

    try:
        if candidate_dates:
            logger.info(
                "[bhavcopy] Syncing %d missing historical trading day(s) up to %s (%d already in DB)…",
                len(candidate_dates), target_date, len(existing_set),
            )
        total_cand = len(candidate_dates)
        for idx_d, d in enumerate(candidate_dates, start=1):
            try:
                rows, univ_cnt, sha, source, _ = _fetch_complete_day_bhavcopy(
                    d,
                    client=client,
                    shared_http=shared_http,
                    equity_syms=equity_syms,
                    keep_syms=keep_syms,
                    min_required=min_required,
                )
            except BhavcopyBlockedError as exc:
                logger.warning("[bhavcopy] Historical backfill blocked on %s: %s", d.isoformat(), exc)
                res.blocked = True
                break
            except Exception as exc:
                logger.warning("[bhavcopy] Historical fetch failed on %s: %s", d.isoformat(), exc)
                continue
            if rows:
                db.upsert_bhavcopy_bars(
                    d.isoformat(), rows, file_sha256=sha, universe_count=univ_cnt, source=source
                )
                res.backfilled_dates.append(d.isoformat())
            if idx_d % 10 == 0 or idx_d == total_cand:
                logger.info(
                    "[bhavcopy] Backfill progress: %d/%d checked (%d ingested, latest=%s)",
                    idx_d, total_cand, len(res.backfilled_dates), d.isoformat(),
                )
            if backfill_sleep_seconds > 0 and idx_d < total_cand:
                time.sleep(backfill_sleep_seconds)

        # Check if target_date is already persisted with valid coverage
        ingest_info = db.get_bhavcopy_ingest_info(target_date)
        if ingest_info and int(ingest_info.get("universe_count", 0)) >= min_required:
            res.ready = True
            res.source = str(ingest_info.get("source", "nse_bhavcopy"))
            res.file_sha256 = str(ingest_info.get("file_sha256", ""))
            res.universe_coverage = int(ingest_info.get("universe_count", 0))
            return res

        # Download target_date Bhavcopy (always attempted even if holiday calendar says holiday).
        # Retries across poll_attempts on BOTH 404 (not published) AND truncated/partial files.
        today_rows: list[dict[str, Any]] = []
        today_cov = 0
        today_sha = ""
        today_source = "nse_bhavcopy"
        last_partial_cov: int | None = None
        blocked_today = False
        for attempt in range(max(1, poll_attempts)):
            try:
                rows, univ_cnt, sha, source, partial_cov = _fetch_complete_day_bhavcopy(
                    target_dt,
                    client=client,
                    shared_http=shared_http,
                    equity_syms=equity_syms,
                    keep_syms=keep_syms,
                    min_required=min_required,
                )
                if partial_cov is not None:
                    last_partial_cov = partial_cov
                if rows:
                    today_rows, today_cov, today_sha, today_source = rows, univ_cnt, sha, source
                    break
            except BhavcopyBlockedError as exc:
                logger.warning("[bhavcopy] Blocked on %s: %s", target_date, exc)
                blocked_today = True
                res.blocked = True
                break
            except Exception as exc:
                logger.warning("[bhavcopy] Fetch error for %s (attempt %d): %s", target_date, attempt + 1, exc)
            if attempt < poll_attempts - 1 and poll_interval_seconds > 0:
                time.sleep(poll_interval_seconds)
    finally:
        if shared_http is not None:
            shared_http.close()

    if today_rows:
        res.file_sha256 = today_sha
        res.universe_coverage = today_cov
        res.source = today_source
        db.upsert_bhavcopy_bars(
            target_date, today_rows, file_sha256=today_sha, universe_count=today_cov, source=today_source
        )
        res.ready = True
        return res

    if last_partial_cov is not None and not blocked_today:
        res.universe_coverage = last_partial_cov
        res.stale_reason = f"Shrunk Bhavcopy universe coverage for {target_date}: {last_partial_cov}/{len(equity_syms)} (<{min_required})"
        logger.error("[bhavcopy] %s", res.stale_reason)
        return res

    # If Bhavcopy 403/blocked (or failed after polls when blocked), fall back to chunked yfinance for today only
    if blocked_today:
        logger.warning("[bhavcopy] Falling back to chunked yfinance for %s only", target_date)
        all_syms = sorted(keep_syms)
        fb_rows = fallback_loader(all_syms, target_date)
        univ_cnt = len({r["symbol"] for r in fb_rows if r["symbol"] in equity_syms})
        res.universe_coverage = univ_cnt
        res.used_yfinance_fallback = True
        res.source = "yfinance_fallback"
        if univ_cnt >= min_required:
            db.upsert_bhavcopy_bars(
                target_date, fb_rows, file_sha256="yfinance_fallback", universe_count=univ_cnt, source="yfinance_fallback"
            )
            res.ready = True
            return res
        res.stale_reason = f"Bhavcopy blocked and yfinance fallback coverage insufficient ({univ_cnt}/{len(equity_syms)})"
        return res

    res.stale_reason = f"Bhavcopy 404/unavailable for {target_date}"
    return res


def load_universe_bars_from_db(
    target_date: str,
    *,
    symbols: list[str] | None = None,
    trading_days: int = 21,
    db: Any = None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]], dict[str, list[SplitEvent]]]:
    """
    Load the trailing `trading_days` distinct trading sessions from `bhavcopy_bars`
    ending at `target_date`.

    Returns `(raw_by_symbol, adjusted_by_symbol, split_events_by_symbol)`.
    """
    if db is None:
        from trader.storage import postgres as db
    dates = db.get_bhavcopy_distinct_dates(target_date, limit=trading_days)
    if not dates or dates[-1] != target_date:
        return {}, {}, {}

    rows = db.get_bhavcopy_bars_for_dates(dates, symbols=symbols)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        sym = str(r["symbol"]).upper()
        grouped.setdefault(sym, []).append(r)

    raw_by_sym: dict[str, list[dict[str, Any]]] = {}
    adj_by_sym: dict[str, list[dict[str, Any]]] = {}
    splits_by_sym: dict[str, list[SplitEvent]] = {}

    for sym, sym_rows in grouped.items():
        deduped = deduplicate_symbol_bars(sym_rows)
        adj, evs = adjust_bars_for_splits(deduped, symbol=sym)
        raw_by_sym[sym] = deduped
        adj_by_sym[sym] = adj
        if evs:
            splits_by_sym[sym] = evs

    return raw_by_sym, adj_by_sym, splits_by_sym


def load_symbol_history_from_db(
    symbol: str,
    target_date: str,
    *,
    trading_days: int = 300,
    db: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[SplitEvent]]:
    """Load up to `trading_days` chronological raw & split-adjusted Bhavcopy bars for one symbol."""
    if db is None:
        from trader.storage import postgres as db
    rows = db.get_bhavcopy_symbol_bars(symbol, target_date, limit=trading_days)
    if not rows:
        return [], [], []
    raw_bars = deduplicate_symbol_bars(rows)
    adj_bars, events = adjust_bars_for_splits(raw_bars, symbol=symbol.upper())
    return raw_bars, adj_bars, events
