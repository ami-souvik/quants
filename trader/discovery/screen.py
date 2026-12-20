"""
Deterministic full-EQ screening pipeline (Steps 3-5):
  - Step 3: Eligible universe built strictly from the trade date's Bhavcopy (no survivorship bias)
  - Step 4: Vectorised deterministic signals in one pandas pass (bars <= trade_date only)
  - Step 5: Staged deterministic gates (cheap local levels/G6/G7 first, rank & sector cap,
            then external gates G3/G10/G11 one symbol at a time until max 8 pass)

Never pads with failing stocks. Fewer than 8 (or 0) may pass.
"""
from __future__ import annotations

import csv
import io
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np
import pandas as pd

from trader.autopilot.gate import (
    evaluate_deterministic_gates,
    evaluate_g6_net_rr,
    evaluate_g7_stop_distance,
)
from trader.config.rules import EffectiveRules
from trader.config.screen import ScreenConfig
from trader.discovery.calendar import EventCheckResult
from trader.discovery.scanner import (
    BREAKOUT_LOOKBACK,
    Candidate,
    is_already_ran,
    is_breakout_trigger,
)
from trader.discovery.universe import get_ticker_meta
from trader.levels.calculator import compute_levels_and_size
from trader.nse import get_nse_client

logger = logging.getLogger(__name__)

_NSE_EQUITY_MASTER_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"

_ETF_MF_NAME_RE = re.compile(
    r"\b(ETF|EXCHANGE TRADED|BEES|MUTUAL FUND|LIQUID FUND|GILT|INDEX FUND|"
    r"NIFTY\s*\d*|SENSEX|GOLD\s*(ETF|BEES|FUND)|SILVER\s*(ETF|BEES|FUND)|"
    r"BHARAT\s*BOND|CPSE\s*ETF|SETF)\b",
    re.IGNORECASE,
)
_ETF_MF_SYM_RE = re.compile(
    r"(BEES|ETF|IETF|LIQUID|GILT|SETF|GOLDCASE|SILVERCASE|NIFTYBETF|SENSEXETF)$",
    re.IGNORECASE,
)
_REIT_INVIT_RE = re.compile(
    r"\b(REIT|INVIT|TRUST|INFRASTRUCTURE\s+INVESTMENT\s+TRUST|REAL\s+ESTATE\s+INVESTMENT)\b",
    re.IGNORECASE,
)
_REIT_INVIT_SYMS = frozenset({
    "EMBASSY", "MINDSPACE", "BIRET", "NEXUS", "INDIGRID", "PGINVIT",
    "IRBINVIT", "SHREM", "INDINFR", "KRT", "NXST", "CUBEINVIT",
})


@dataclass
class UniverseResult:
    trade_date: str
    universe_total: int = 0
    eligible_symbols: list[str] = field(default_factory=list)
    excluded_counts: dict[str, int] = field(default_factory=dict)
    avg_tv_cr_by_symbol: dict[str, float] = field(default_factory=dict)
    close_by_symbol: dict[str, float] = field(default_factory=dict)
    healthy: bool = True
    unhealthy_reason: str = ""
    median_eligible_20d: float | None = None


@dataclass
class ScreenRunResult:
    trade_date: str
    selected: list[Candidate] = field(default_factory=list)
    screen_rows: list[dict[str, Any]] = field(default_factory=list)
    universe_result: UniverseResult = field(default_factory=lambda: UniverseResult(trade_date=""))
    funnel_counts: dict[str, Any] = field(default_factory=dict)
    healthy: bool = True
    unhealthy_reason: str = ""


def fetch_nse_equity_master(client: Any = None) -> dict[str, dict[str, str]] | None:
    """
    Attempt to fetch NSE's listed equity master (`EQUITY_L.csv`).
    Returns `{SYMBOL: {"isin": ..., "name": ...}}` or `None` if unreachable.
    """
    nse = client or get_nse_client()
    try:
        download = getattr(nse, "_download_bytes", None)
        if not callable(download):
            return None
        res = download(_NSE_EQUITY_MASTER_URL, accept="text/csv,text/plain,*/*")
        if not res:
            return None
        raw_bytes, _ = res
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        master: dict[str, dict[str, str]] = {}
        for row in reader:
            clean = {(k.strip() if k else ""): (v.strip() if isinstance(v, str) else "") for k, v in row.items()}
            sym = clean.get("SYMBOL", "").upper()
            if not sym:
                continue
            master[sym] = {
                "isin": clean.get("ISIN NUMBER", "").upper(),
                "name": clean.get("NAME OF COMPANY", sym),
            }
        return master if master else None
    except Exception as exc:
        logger.warning("[screen] NSE EQUITY_L.csv unreachable (using heuristic fallback): %s", exc)
        return None


def classify_equity_exclusion(
    symbol: str,
    *,
    name: str = "",
    isin: str = "",
) -> str | None:
    """
    Return exclusion reason if `symbol` is NOT a company equity, else None.
    Prefers ISIN prefix (`INE` = Indian company equity; `INF` = MF/ETF, etc.) when known.
    Falls back to symbol/name heuristics for ETFs, MF units, and REITs/InvITs.
    """
    sym_u = symbol.strip().upper()
    isin_u = (isin or "").strip().upper()
    name_s = (name or "").strip()

    if isin_u:
        if isin_u.startswith("INF"):
            return "etf_mf"
        if not isin_u.startswith("INE"):
            return "non_ine_isin"
        # Even for INE ISINs, guard explicit REIT/InvIT trust symbols
        if sym_u in _REIT_INVIT_SYMS or (name_s and _REIT_INVIT_RE.search(name_s)):
            return "reit_invit"
        return None

    if sym_u in _REIT_INVIT_SYMS or (name_s and _REIT_INVIT_RE.search(name_s)):
        return "reit_invit"
    if _ETF_MF_SYM_RE.search(sym_u) or (name_s and _ETF_MF_NAME_RE.search(name_s)):
        return "etf_mf"
    return None


def slice_bars_up_to(bars_df: pd.DataFrame, trade_date: str) -> pd.DataFrame:
    """
    Strictly return bars with `date <= trade_date`.
    Single choke-point used by both live screen and historical replay to prevent lookahead.
    """
    if bars_df is None or bars_df.empty:
        return pd.DataFrame(columns=[
            "symbol", "date", "series", "open", "high", "low", "close",
            "volume", "traded_value", "delivery_pct", "isin",
        ])
    df = bars_df.copy()
    df["date"] = df["date"].astype(str).str.slice(0, 10)
    return df.loc[df["date"] <= trade_date].copy()


def check_universe_health(
    eligible_count: int,
    prior_eligible_counts: list[int] | None,
    trade_date: str,
    config: ScreenConfig,
    *,
    trade_date_row_count: int = 0,
) -> tuple[bool, str, float | None]:
    """
    Guard against missing/truncated Bhavcopy days:
      - If trade date has 0 Bhavcopy rows -> unhealthy.
      - If prior median eligible size is available and eligible_count < 70% of median -> unhealthy.
    """
    if trade_date_row_count <= 0:
        return False, f"Missing Bhavcopy data for {trade_date}", None
    if not prior_eligible_counts:
        return True, "", None
    recent = [int(c) for c in prior_eligible_counts[-config.universe_median_lookback_sessions:] if c > 0]
    if not recent:
        return True, "", None
    median_cnt = float(np.median(recent))
    floor = median_cnt * config.universe_size_floor_ratio
    if eligible_count < floor:
        return (
            False,
            f"Eligible universe {eligible_count} < {config.universe_size_floor_ratio:.0%} of "
            f"{config.universe_median_lookback_sessions}D median ({median_cnt:.0f})",
            round(median_cnt, 1),
        )
    return True, "", round(median_cnt, 1)


def build_eligible_universe(
    bars_df: pd.DataFrame,
    trade_date: str,
    rules: EffectiveRules,
    config: ScreenConfig | None = None,
    *,
    cooldown_symbols: set[str] | None = None,
    equity_master: dict[str, dict[str, str]] | None = None,
    prior_eligible_counts: list[int] | None = None,
) -> UniverseResult:
    """
    Step 3: Build eligible company-equity universe strictly from `trade_date`'s Bhavcopy rows.
    """
    cfg = config or ScreenConfig()
    cooldown = {s.upper() for s in (cooldown_symbols or set())}
    sliced = slice_bars_up_to(bars_df, trade_date)
    res = UniverseResult(trade_date=trade_date)

    if sliced.empty:
        res.healthy = False
        res.unhealthy_reason = f"Missing Bhavcopy data for {trade_date}"
        return res

    sliced["symbol"] = sliced["symbol"].astype(str).str.upper()
    sliced["series"] = sliced["series"].astype(str).str.upper()

    today_df = sliced.loc[sliced["date"] == trade_date]
    res.universe_total = int(len(today_df))
    if today_df.empty:
        res.healthy = False
        res.unhealthy_reason = f"Missing Bhavcopy data for {trade_date}"
        return res

    # History counts and 20-day avg traded value computed vectorised over sliced (date <= trade_date)
    sliced["traded_value_num"] = pd.to_numeric(sliced.get("traded_value"), errors="coerce").fillna(0.0)
    # Derive traded_value if absent or zero using close * volume
    close_num = pd.to_numeric(sliced["close"], errors="coerce").fillna(0.0)
    vol_num = pd.to_numeric(sliced["volume"], errors="coerce").fillna(0.0)
    derived_tv = close_num * vol_num
    sliced["traded_value_num"] = np.where(sliced["traded_value_num"] > 0, sliced["traded_value_num"], derived_tv)

    eq_history = sliced.loc[sliced["series"] == "EQ"].sort_values(["symbol", "date"])
    hist_counts = eq_history.groupby("symbol")["date"].count().to_dict()
    avg_tv_20 = (
        eq_history.groupby("symbol")["traded_value_num"]
        .apply(lambda s: float(s.tail(cfg.liquidity_lookback_sessions).mean()))
        .to_dict()
    )

    excluded: dict[str, int] = {}
    def _excl(reason: str) -> None:
        excluded[reason] = excluded.get(reason, 0) + 1

    min_tv_cr = float(rules.min_avg_traded_value_cr)

    for row in today_df.itertuples(index=False):
        sym = str(row.symbol).upper()
        series = str(row.series).upper()
        if series != "EQ":
            _excl("non_eq_series")
            continue

        raw_isin = getattr(row, "isin", None)
        row_isin = "" if (raw_isin is None or pd.isna(raw_isin)) else str(raw_isin).strip().upper()
        master_entry = equity_master.get(sym) if equity_master else None
        eff_isin = (master_entry.get("isin") if master_entry else "") or row_isin
        eff_name = (master_entry.get("name") if master_entry else "") or get_ticker_meta(sym, isin=eff_isin).name
        if eff_name == sym:
            eff_name = ""

        eq_excl = classify_equity_exclusion(sym, name=eff_name, isin=eff_isin)
        if eq_excl is not None:
            _excl(eq_excl)
            continue

        if sym in cooldown:
            _excl("ca_cooldown")
            continue

        n_bars = int(hist_counts.get(sym, 0))
        if n_bars < cfg.min_history_sessions:
            _excl("insufficient_history")
            continue

        close_p = float(row.close)
        if not math.isfinite(close_p) or close_p < cfg.min_price:
            _excl("below_min_price")
            continue

        avg_tv_cr = float(avg_tv_20.get(sym, 0.0)) / 1e7
        if avg_tv_cr < min_tv_cr:
            _excl("illiquid")
            continue

        res.eligible_symbols.append(sym)
        res.avg_tv_cr_by_symbol[sym] = round(avg_tv_cr, 4)
        res.close_by_symbol[sym] = close_p

    res.eligible_symbols.sort()
    res.excluded_counts = excluded

    healthy, reason, med = check_universe_health(
        len(res.eligible_symbols),
        prior_eligible_counts,
        trade_date,
        cfg,
        trade_date_row_count=res.universe_total,
    )
    res.healthy = healthy
    res.unhealthy_reason = reason
    res.median_eligible_20d = med

    logger.info(
        "[screen][universe] date=%s total=%d eligible=%d median_20d=%s excluded=%s",
        trade_date,
        res.universe_total,
        len(res.eligible_symbols),
        med if med is not None else "n/a",
        excluded,
    )
    return res


def _compute_nifty_return_63d(
    nifty_df: pd.DataFrame | None,
    trade_date: str,
    lookback: int,
) -> float | None:
    if nifty_df is None or nifty_df.empty:
        return None
    nf = nifty_df.copy()
    nf["date"] = nf["date"].astype(str).str.slice(0, 10)
    nf = nf.loc[nf["date"] <= trade_date].sort_values("date")
    closes = pd.to_numeric(nf["close"], errors="coerce").dropna()
    if len(closes) <= lookback:
        return None
    c_now = float(closes.iloc[-1])
    c_prev = float(closes.iloc[-(lookback + 1)])
    if c_prev <= 0:
        return None
    return (c_now - c_prev) / c_prev * 100.0


def compute_screen_features(
    bars_df: pd.DataFrame,
    eligible_symbols: list[str],
    trade_date: str,
    *,
    nifty_df: pd.DataFrame | None = None,
    config: ScreenConfig | None = None,
) -> pd.DataFrame:
    """
    Step 4: Vectorised deterministic signal computation in ONE pandas pass over all
    eligible symbols using bars strictly up to and including `trade_date`.

    Reuses `is_breakout_trigger`, `is_already_ran`, and `BREAKOUT_LOOKBACK` from `scanner.py`.
    Returns one row per eligible symbol on `trade_date` with all computed feature values.
    """
    cfg = config or ScreenConfig()
    if not eligible_symbols or bars_df is None or bars_df.empty:
        return pd.DataFrame()

    elig_set = {s.upper() for s in eligible_symbols}
    df = slice_bars_up_to(bars_df, trade_date)
    df["symbol"] = df["symbol"].astype(str).str.upper()
    df["series"] = df["series"].astype(str).str.upper()
    df = df.loc[(df["series"] == "EQ") & (df["symbol"].isin(elig_set))].copy()
    if df.empty:
        return pd.DataFrame()

    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if "traded_value" in df.columns:
        df["traded_value"] = pd.to_numeric(df["traded_value"], errors="coerce").fillna(0.0)
    else:
        df["traded_value"] = df["close"] * df["volume"]
    df["traded_value"] = np.where(df["traded_value"] > 0, df["traded_value"], df["close"] * df["volume"])
    if "delivery_pct" in df.columns:
        df["delivery_pct"] = pd.to_numeric(df["delivery_pct"], errors="coerce")
    else:
        df["delivery_pct"] = np.nan

    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    g = df.groupby("symbol", sort=False)

    # Trend SMAs
    df["sma20"] = g["close"].transform(lambda s: s.rolling(cfg.sma_fast_period, min_periods=cfg.sma_fast_period).mean())
    df["sma50"] = g["close"].transform(lambda s: s.rolling(cfg.sma_slow_period, min_periods=cfg.sma_slow_period).mean())

    # True Range & ATR14
    prev_close = g["close"].shift(1)
    tr1 = df["high"] - df["low"]
    tr2 = (df["high"] - prev_close).abs()
    tr3 = (df["low"] - prev_close).abs()
    df["tr"] = np.maximum(tr1, np.maximum(tr2.fillna(0.0), tr3.fillna(0.0)))
    df["atr14"] = g["tr"].transform(lambda s: s.rolling(cfg.pullback_atr_period, min_periods=cfg.pullback_atr_period).mean())

    # 20D Breakout & already_ran (reusing scanner.py constants & predicates)
    df["high_20"] = g["high"].transform(lambda s: s.shift(1).rolling(BREAKOUT_LOOKBACK, min_periods=BREAKOUT_LOOKBACK).max())
    vol_nz = df["volume"].where(df["volume"] > 0, np.nan)
    df["vol_nz"] = vol_nz
    df["median_vol_20"] = df.groupby("symbol", sort=False)["vol_nz"].transform(
        lambda s: s.shift(1).rolling(BREAKOUT_LOOKBACK, min_periods=1).median()
    )
    df["vol_ratio"] = np.where(df["median_vol_20"] > 0, df["volume"] / df["median_vol_20"], 0.0)
    df["close_start_20"] = g["close"].shift(BREAKOUT_LOOKBACK)
    df["return_20d_pct"] = np.where(
        df["close_start_20"] > 0,
        (df["close"] - df["close_start_20"]) / df["close_start_20"] * 100.0,
        0.0,
    )
    df["avg_tv_cr"] = g["traded_value"].transform(
        lambda s: s.rolling(cfg.liquidity_lookback_sessions, min_periods=1).mean()
    ) / 1e7

    # 63-session return for relative strength
    df["close_start_63"] = g["close"].shift(cfg.rs_lookback_sessions)
    df["return_63d_pct"] = np.where(
        df["close_start_63"] > 0,
        (df["close"] - df["close_start_63"]) / df["close_start_63"] * 100.0,
        np.nan,
    )

    # Pullback touches within pullback_atr_tolerance * ATR14 of SMA20 or SMA50
    tol = cfg.pullback_atr_tolerance * df["atr14"]
    df["touch_sma20_bar"] = (
        df["sma20"].notna() & df["atr14"].notna()
        & (df["low"] <= df["sma20"] + tol) & (df["high"] >= df["sma20"] - tol)
    ).astype(int)
    df["touch_sma50_bar"] = (
        df["sma50"].notna() & df["atr14"].notna()
        & (df["low"] <= df["sma50"] + tol) & (df["high"] >= df["sma50"] - tol)
    ).astype(int)
    df["touched_sma20_3d"] = g["touch_sma20_bar"].transform(
        lambda s: s.rolling(cfg.pullback_touch_lookback_sessions, min_periods=1).max()
    ) > 0
    df["touched_sma50_3d"] = g["touch_sma50_bar"].transform(
        lambda s: s.rolling(cfg.pullback_touch_lookback_sessions, min_periods=1).max()
    ) > 0

    # Extract trade_date cross-section
    snap = df.loc[df["date"] == trade_date].copy()
    if snap.empty:
        return pd.DataFrame()

    # Relative strength vs Nifty 50 (percentile rank across eligible symbols)
    nifty_ret_63 = _compute_nifty_return_63d(nifty_df, trade_date, cfg.rs_lookback_sessions)
    snap["nifty_return_63d_pct"] = nifty_ret_63 if nifty_ret_63 is not None else 0.0
    snap["rs_63d"] = np.where(
        snap["return_63d_pct"].notna(),
        snap["return_63d_pct"] - snap["nifty_return_63d_pct"],
        np.nan,
    )
    if snap["rs_63d"].notna().any():
        snap["rs_pct"] = snap["rs_63d"].rank(pct=True, method="average") * 100.0
        snap["rs_pct"] = snap["rs_pct"].fillna(0.0)
    else:
        snap["rs_pct"] = 0.0

    # Trend, setups using exact reused scanner.py predicates
    snap["trend"] = (snap["close"] > snap["sma50"]) & (snap["sma20"] > snap["sma50"])
    snap["trend_strength"] = np.where(
        snap["sma50"] > 0,
        ((snap["close"] / snap["sma50"]) - 1.0) + ((snap["sma20"] / snap["sma50"]) - 1.0),
        0.0,
    )
    snap["breakout_trigger"] = [
        bool(pd.notna(h) and is_breakout_trigger(c, h))
        for c, h in zip(snap["close"], snap["high_20"])
    ]
    snap["already_ran"] = [is_already_ran(r) for r in snap["return_20d_pct"]]
    snap["breakout_setup"] = (
        snap["breakout_trigger"]
        & (snap["vol_ratio"] >= cfg.breakout_min_vol_ratio)
        & (~snap["already_ran"])
    )
    snap["pullback_setup"] = (
        snap["trend"]
        & (snap["touched_sma20_3d"] | snap["touched_sma50_3d"])
        & (snap["close"] > snap["sma20"])
        & (snap["rs_pct"] >= cfg.pullback_min_rs_pct)
    )
    snap["qualifies"] = snap["breakout_setup"] | snap["pullback_setup"]

    keep_cols = [
        "symbol", "date", "close", "volume", "sma20", "sma50", "atr14",
        "high_20", "median_vol_20", "vol_ratio", "avg_tv_cr",
        "return_20d_pct", "return_63d_pct", "nifty_return_63d_pct", "rs_63d", "rs_pct",
        "delivery_pct", "trend_strength", "trend",
        "breakout_trigger", "already_ran",
        "touched_sma20_3d", "touched_sma50_3d",
        "breakout_setup", "pullback_setup", "qualifies",
    ]
    return snap[keep_cols].reset_index(drop=True)


def compute_composite_score(
    row: dict[str, Any],
    net_rr: float,
    min_rr: float,
    config: ScreenConfig,
) -> float:
    """
    Documented composite ranking score in [0, 1] combining:
      - trend_strength (close/sma50 - 1 + sma20/sma50 - 1, capped at 0.30)
      - rs_pct (0..100 -> 0..1)
      - vol_ratio (1.0..4.0 -> 0..1)
      - delivery_pct (0..100 -> 0..1; neutral_delivery_pct when null)
      - net_rr headroom ((net_rr - min_rr) / 2.0, clipped 0..1)
    """
    def _clip01(x: float) -> float:
        return max(0.0, min(1.0, x))

    ts_raw = float(row.get("trend_strength") or 0.0)
    ts_norm = _clip01(ts_raw / 0.30)
    rs_norm = _clip01(float(row.get("rs_pct") or 0.0) / 100.0)
    vr_norm = _clip01((float(row.get("vol_ratio") or 0.0) - 1.0) / 3.0)
    deliv_raw = row.get("delivery_pct")
    deliv_val = config.neutral_delivery_pct if (deliv_raw is None or (isinstance(deliv_raw, float) and math.isnan(deliv_raw))) else float(deliv_raw)
    deliv_norm = _clip01(deliv_val / 100.0)
    rr_norm = _clip01((float(net_rr) - float(min_rr)) / 2.0)

    return round(
        config.weight_trend_strength * ts_norm
        + config.weight_rs_pct * rs_norm
        + config.weight_vol_ratio * vr_norm
        + config.weight_delivery_pct * deliv_norm
        + config.weight_net_rr_headroom * rr_norm,
        6,
    )


def _clean_feature_dict(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if k in ("symbol", "date", "qualifies"):
            continue
        if isinstance(v, (np.floating, float)):
            out[k] = round(float(v), 4) if math.isfinite(float(v)) else None
        elif isinstance(v, (np.integer, int)) and not isinstance(v, bool):
            out[k] = int(v)
        elif isinstance(v, (np.bool_, bool)):
            out[k] = bool(v)
        else:
            out[k] = v
    return out


def _build_candidate_from_row(
    row: dict[str, Any],
    setups: list[str],
    composite_score: float,
    meta_sector: str,
    meta_name: str,
) -> Candidate:
    deliv_raw = row.get("delivery_pct")
    deliv = float(deliv_raw) if deliv_raw is not None and not (isinstance(deliv_raw, float) and math.isnan(deliv_raw)) else None
    vr = float(row.get("vol_ratio") or 0.0)
    rs_pct = float(row.get("rs_pct") or 0.0)

    parts: list[str] = []
    if "breakout" in setups:
        parts.append(f"20D breakout on {vr:.1f}x median vol")
    if "pullback" in setups:
        parts.append(f"Pullback to SMA (RS pct {rs_pct:.0f})")
    if deliv is not None:
        parts.append(f"{deliv:.0f}% deliv")
    trigger = " · ".join(parts) if parts else "Deterministic screen"

    return Candidate(
        symbol=str(row["symbol"]).upper(),
        name=meta_name,
        sector=meta_sector,
        series="EQ",
        trigger=trigger,
        watch_out="Verify external catalysts and level discipline.",
        already_ran=bool(row.get("already_ran", False)),
        return_20d_pct=float(row.get("return_20d_pct") or 0.0),
        avg_traded_value_cr=float(row.get("avg_tv_cr") or 0.0),
        deliv_pct=deliv,
        priority_score=composite_score,
    )


def run_deterministic_screen(
    *,
    bars_df: pd.DataFrame,
    trade_date: str,
    rules: EffectiveRules,
    nav_inr: float,
    config: ScreenConfig | None = None,
    nifty_df: pd.DataFrame | None = None,
    cooldown_symbols: set[str] | None = None,
    equity_master: dict[str, dict[str, str]] | None = None,
    prior_eligible_counts: list[int] | None = None,
    run_external_gates: bool = True,
    event_check_fn: Callable[[str], EventCheckResult] | None = None,
    restriction_status_fn: Callable[[str], str] | None = None,
    restriction_meta_fn: Callable[[str], dict[str, Any]] | None = None,
) -> ScreenRunResult:
    """
    Execute Steps 3-5 end-to-end:
      1. Eligible universe (with health guard).
      2. Vectorised deterministic features & setups.
      3. Cheap local checks: live `compute_levels_and_size` -> G6 -> G7.
      4. Composite ranking & sector cap (max 3 per sector).
      5. Walk down ranked list running external gates (G3 restriction, G10, G11)
         one symbol at a time until `config.max_candidates` (8) pass.
    """
    cfg = config or ScreenConfig()
    out = ScreenRunResult(trade_date=trade_date)

    # Step 3: Universe
    univ = build_eligible_universe(
        bars_df,
        trade_date,
        rules,
        cfg,
        cooldown_symbols=cooldown_symbols,
        equity_master=equity_master,
        prior_eligible_counts=prior_eligible_counts,
    )
    out.universe_result = univ
    out.healthy = univ.healthy
    out.unhealthy_reason = univ.unhealthy_reason

    funnel: dict[str, Any] = {
        "universe_total": univ.universe_total,
        "eligible_count": len(univ.eligible_symbols),
        "setup_qualified_count": 0,
        "passed_g6_count": 0,
        "passed_g7_count": 0,
        "passed_external_count": 0,
        "selected_count": 0,
        "excluded_counts": dict(univ.excluded_counts),
    }
    out.funnel_counts = funnel

    if not univ.healthy or not univ.eligible_symbols:
        return out

    # Step 4: Features & setups (vectorised single pass, strictly date <= trade_date)
    sliced = slice_bars_up_to(bars_df, trade_date)
    feat_df = compute_screen_features(
        sliced,
        univ.eligible_symbols,
        trade_date,
        nifty_df=nifty_df,
        config=cfg,
    )
    if feat_df.empty:
        return out

    qualified_df = feat_df.loc[feat_df["qualifies"]].copy()
    funnel["setup_qualified_count"] = int(len(qualified_df))
    if qualified_df.empty:
        return out

    # Prepare bar lookup ONLY for setup-qualified symbols (strictly <= trade_date)
    qual_syms = set(qualified_df["symbol"].astype(str).str.upper())
    bars_by_sym: dict[str, list[dict[str, Any]]] = {}
    qbars = sliced.loc[(sliced["series"].astype(str).str.upper() == "EQ") & (sliced["symbol"].astype(str).str.upper().isin(qual_syms))].sort_values(["symbol", "date"])
    for sym, grp in qbars.groupby("symbol", sort=False):
        tail_grp = grp.tail(cfg.levels_bar_window)
        bars_by_sym[str(sym).upper()] = [
            {
                "date": str(r.date)[:10],
                "open": float(r.open),
                "high": float(r.high),
                "low": float(r.low),
                "close": float(r.close),
                "volume": 0 if pd.isna(r.volume) else int(float(r.volume)),
            }
            for r in tail_grp.itertuples(index=False)
        ]

    # Step 5.1: Cheap local checks — live compute_levels_and_size -> G6 -> G7
    g6_g7_survivors: list[dict[str, Any]] = []
    rows_by_sym: dict[str, dict[str, Any]] = {}

    for rec in qualified_df.to_dict(orient="records"):
        sym = str(rec["symbol"]).upper()
        setups: list[str] = []
        if rec.get("breakout_setup"):
            setups.append("breakout")
        if rec.get("pullback_setup"):
            setups.append("pullback")

        sym_bars = bars_by_sym.get(sym, [])
        levels = compute_levels_and_size(sym_bars, nav_inr=nav_inr, rules=rules)
        target_method = str((levels.details or {}).get("target_method", "unknown"))
        levels_summary = {
            "entry_low": levels.entry_low,
            "entry_high": levels.entry_high,
            "stop_loss": levels.stop_loss,
            "stop_pct": levels.stop_distance_pct,
            "target1": levels.target1,
            "target2": levels.target2,
            "gross_rr": levels.gross_rr,
            "net_rr": levels.net_rr,
            "qty": levels.qty,
            "target_method": target_method,
        }

        g6_r, g6_e = evaluate_g6_net_rr(eff=rules, levels=levels)
        g7_r, g7_e = evaluate_g7_stop_distance(eff=rules, levels=levels)

        gate_map: dict[str, Any] = {
            "G6": {"status": g6_e.status, "passed": g6_r.passed, "reason": g6_e.reason, "value": g6_e.value, "threshold": g6_e.threshold_num},
            "G7": {"status": g7_e.status, "passed": g7_r.passed, "reason": g7_e.reason, "value": g7_e.value, "threshold": g7_e.threshold_num},
        }

        meta = get_ticker_meta(sym)
        screen_row: dict[str, Any] = {
            "date": trade_date,
            "symbol": sym,
            "stage_reached": "setup",
            "setups": setups,
            "features": _clean_feature_dict(rec),
            "levels": levels_summary,
            "gate_results": gate_map,
            "rank": None,
            "selected": False,
            "reason": "",
        }
        rows_by_sym[sym] = screen_row

        if not g6_r.passed:
            screen_row["stage_reached"] = "g6_fail"
            screen_row["reason"] = g6_e.reason
            continue
        funnel["passed_g6_count"] += 1

        if not g7_r.passed:
            screen_row["stage_reached"] = "g7_fail"
            screen_row["reason"] = g7_e.reason
            continue
        funnel["passed_g7_count"] += 1
        screen_row["stage_reached"] = "g7_pass"

        comp_score = compute_composite_score(rec, levels.net_rr, rules.min_rr, cfg)
        screen_row["features"]["composite_score"] = comp_score
        g6_g7_survivors.append({
            "symbol": sym,
            "rec": rec,
            "setups": setups,
            "levels": levels,
            "score": comp_score,
            "sector": meta.sector,
            "name": meta.name,
            "avg_tv_cr": float(univ.avg_tv_cr_by_symbol.get(sym, rec.get("avg_tv_cr", 0.0))),
            "latest_bar_date": str(sym_bars[-1]["date"])[:10] if sym_bars else trade_date,
        })

    # Step 5.2: Rank by composite score & cap at max_per_sector (3)
    g6_g7_survivors.sort(key=lambda x: (x["score"], float(x["levels"].net_rr), x["symbol"]), reverse=True)
    sector_counts: dict[str, int] = {}
    ranked_pool: list[dict[str, Any]] = []
    for rank_idx, item in enumerate(g6_g7_survivors, start=1):
        sym = item["symbol"]
        rows_by_sym[sym]["rank"] = rank_idx
        sec = item["sector"]
        # Only enforce cap on known sectors (treat "Unknown" cautiously: still cap at max_per_sector to stay safe)
        if sector_counts.get(sec, 0) >= cfg.max_per_sector:
            rows_by_sym[sym]["stage_reached"] = "sector_cap"
            rows_by_sym[sym]["reason"] = f"sector_cap ({sec} >= {cfg.max_per_sector})"
            continue
        sector_counts[sec] = sector_counts.get(sec, 0) + 1
        ranked_pool.append(item)

    # Step 5.3: Walk ranked pool one symbol at a time; stop once max_candidates (8) pass external gates
    for item in ranked_pool:
        if len(out.selected) >= cfg.max_candidates:
            rows_by_sym[item["symbol"]]["reason"] = "cutoff_max_8"
            continue

        sym = item["symbol"]
        srow = rows_by_sym[sym]

        if run_external_gates:
            rest_status = restriction_status_fn(sym) if restriction_status_fn else "UNKNOWN"
            rmeta = dict(restriction_meta_fn(sym)) if restriction_meta_fn else {"series": "EQ"}
            ev_check = event_check_fn(sym) if event_check_fn else None
        else:
            rest_status = "CLEAR"
            rmeta = {"source": "skipped_replay"}
            ev_check = None

        det_res = evaluate_deterministic_gates(
            symbol=sym,
            run_date=trade_date,
            rules=rules,
            levels=item["levels"],
            avg_traded_value_cr=item["avg_tv_cr"],
            is_restricted=(rest_status == "RESTRICTED"),
            restriction_status=rest_status,
            restriction_meta=rmeta,
            event_check=ev_check,
            data_is_fresh=True,
            is_circuit_locked=False,
            latest_bar_date=item["latest_bar_date"],
            include_external=run_external_gates,
        )

        for ev in det_res.evaluations:
            srow["gate_results"][ev.gate_id] = {
                "status": ev.status,
                "passed": ev.status == "PASS",
                "reason": ev.reason,
                "value": ev.value,
                "threshold": ev.threshold_num,
            }
        if not run_external_gates:
            srow["gate_results"]["G10"] = {
                "status": "SKIPPED",
                "passed": True,
                "reason": "skipped_replay (not point-in-time)",
                "value": None,
                "threshold": None,
            }
            srow["gate_results"]["G3"]["source"] = "liquidity_only_replay"

        srow["stage_reached"] = "external_checked" if run_external_gates else "selected_check"
        if det_res.passed:
            funnel["passed_external_count"] += 1
            srow["stage_reached"] = "selected"
            srow["selected"] = True
            srow["reason"] = "passed_all_deterministic_gates"
            out.selected.append(
                _build_candidate_from_row(
                    item["rec"],
                    item["setups"],
                    item["score"],
                    item["sector"],
                    item["name"],
                )
            )
        else:
            reasons = [
                f"{ev.gate_id}={ev.status}:{ev.reason}"
                for ev in det_res.evaluations
                if ev.gate_id in det_res.failing_rules
            ]
            srow["reason"] = "; ".join(reasons) or f"failed:{','.join(det_res.failing_rules)}"

    funnel["selected_count"] = len(out.selected)
    out.screen_rows = sorted(
        rows_by_sym.values(),
        key=lambda r: (0 if r["selected"] else 1, r["rank"] if r["rank"] is not None else 10**9, r["symbol"]),
    )

    for cand in out.selected:
        srow = rows_by_sym[cand.symbol]
        logger.info(
            "[screen][selected] %s rank=%s setups=%s score=%.3f net_rr=%.2f stop=%.1f%% method=%s rs_pct=%.1f",
            cand.symbol,
            srow.get("rank"),
            ",".join(srow.get("setups", [])),
            srow["features"].get("composite_score", 0.0),
            srow["levels"].get("net_rr", 0.0),
            srow["levels"].get("stop_pct", 0.0),
            srow["levels"].get("target_method", "unknown"),
            srow["features"].get("rs_pct", 0.0),
        )

    logger.info(
        "[screen][funnel] date=%s total=%d eligible=%d setup=%d g6=%d g7=%d external=%d selected=%d",
        trade_date,
        funnel["universe_total"],
        funnel["eligible_count"],
        funnel["setup_qualified_count"],
        funnel["passed_g6_count"],
        funnel["passed_g7_count"],
        funnel["passed_external_count"],
        funnel["selected_count"],
    )
    return out
