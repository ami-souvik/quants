"""
Read-only historical replay for the deterministic full-EQ screen (no LLM).

Usage:
    .venv/bin/python -m trader.research.replay_screen --from 2025-01-01 --to 2026-06-30 [--csv replay.csv]

Notes:
  - Strictly point-in-time for bars: on signal date D, only bars <= D are passed
    to `run_deterministic_screen` via `slice_bars_up_to`.
  - External event window (G10) and ASM/GSM surveillance (G3 restriction) are NOT
    point-in-time historical datasets, so they are skipped during replay (G3 liquidity,
    G6, G7, and G11 remain enforced).
  - Entry/gap-expiry rules reuse `PaperTradingLedger.fill_pending_order`.
  - Exit order (gap-down stop, intraday stop before target, T1, 15-session max hold)
    reuses `evaluate_exit_bars`.
  - Regulatory charges and 3 bps per-leg slippage reuse `trader.ledger.cost_model`.
"""
from __future__ import annotations

import argparse
import csv
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from trader.config.rules import EffectiveRules, get_effective_rules
from trader.config.screen import ScreenConfig
from trader.discovery.screen import run_deterministic_screen, slice_bars_up_to
from trader.ledger.cost_model import SLIPPAGE_BPS, TradeType, calculate_trade_cost, slippage_amount
from trader.ledger.exits import evaluate_exit_bars
from trader.ledger.paper_trade import PaperTradingLedger
from trader.logging_config import setup_logging

logger = logging.getLogger(__name__)


def _stop_bucket(stop_pct: float) -> str:
    if stop_pct <= 3.0:
        return "<=3%"
    if stop_pct <= 5.0:
        return "3-5%"
    if stop_pct <= 8.0:
        return "5-8%"
    return ">8%"


def _setup_label(setups: list[str]) -> str:
    s = set(setups)
    if "breakout" in s and "pullback" in s:
        return "both"
    if "breakout" in s:
        return "breakout"
    if "pullback" in s:
        return "pullback"
    return "other"


@dataclass
class ReplayTrade:
    signal_date: str
    symbol: str
    setup: str
    target_method: str
    stop_pct: float
    stop_bucket: str
    entry_high: float
    stop_loss: float
    target1: float
    net_rr_planned: float
    status: str                  # "FILLED" | "EXPIRED" | "OPEN_END"
    expiry_reason: str = ""
    entry_date: str = ""
    entry_fill_price: float = 0.0
    exit_date: str = ""
    exit_reason: str = ""
    exit_fill_price: float = 0.0
    days_held: int = 0
    qty: int = 0
    net_pnl_inr: float = 0.0
    net_r: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "signal_date": self.signal_date,
            "symbol": self.symbol,
            "setup": self.setup,
            "target_method": self.target_method,
            "stop_pct": round(self.stop_pct, 2),
            "stop_bucket": self.stop_bucket,
            "entry_high": round(self.entry_high, 2),
            "stop_loss": round(self.stop_loss, 2),
            "target1": round(self.target1, 2),
            "net_rr_planned": round(self.net_rr_planned, 2),
            "status": self.status,
            "expiry_reason": self.expiry_reason,
            "entry_date": self.entry_date,
            "entry_fill_price": round(self.entry_fill_price, 2),
            "exit_date": self.exit_date,
            "exit_reason": self.exit_reason,
            "exit_fill_price": round(self.exit_fill_price, 2),
            "days_held": self.days_held,
            "qty": self.qty,
            "net_pnl_inr": round(self.net_pnl_inr, 2),
            "net_r": round(self.net_r, 4) if self.net_r is not None else "",
        }


def simulate_signal_forward(
    *,
    signal_date: str,
    symbol: str,
    setups: list[str],
    levels: dict[str, Any],
    future_bars: list[dict[str, Any]],
    rules: EffectiveRules,
    config: ScreenConfig,
) -> ReplayTrade:
    """
    Simulate one selected signal on subsequent bars using the live entry/gap-expiry
    rule, live exit order (stop before target if both hit in one bar), 15-session
    max hold, and live delivery cost model + 3 bps slippage per leg.
    """
    entry_high = float(levels.get("entry_high", 0.0))
    stop_loss = float(levels.get("stop_loss", 0.0))
    target1 = float(levels.get("target1", 0.0))
    stop_pct = float(levels.get("stop_pct", 0.0))
    target_method = str(levels.get("target_method", "unknown"))
    net_rr_planned = float(levels.get("net_rr", 0.0))
    qty = max(1, int(levels.get("qty", 1) or 1))

    base = ReplayTrade(
        signal_date=signal_date,
        symbol=symbol,
        setup=_setup_label(setups),
        target_method=target_method,
        stop_pct=stop_pct,
        stop_bucket=_stop_bucket(stop_pct),
        entry_high=entry_high,
        stop_loss=stop_loss,
        target1=target1,
        net_rr_planned=net_rr_planned,
        status="OPEN_END",
        qty=qty,
    )

    strict_future = [b for b in future_bars if str(b["date"])[:10] > signal_date]
    if not strict_future:
        return base

    entry_bar = strict_future[0]
    entry_date = str(entry_bar["date"])[:10]
    entry_open = float(entry_bar["open"])

    # Reuse live entry & gap-expiry logic from PaperTradingLedger
    ledger = PaperTradingLedger.from_scratch(entry_date)
    # Give ample cash so replay measures signal quality rather than portfolio contention
    ledger.cash_inr = max(rules.capital_inr * 10.0, entry_open * qty * 2.0)
    if ledger.wallet is not None:
        ledger.wallet._balance = ledger.cash_inr  # noqa: SLF001

    order = {
        "symbol": symbol,
        "qty": qty,
        "entry_high": entry_high,
        "stop": stop_loss,
        "target1": target1,
        "horizon_days": config.replay_max_hold_sessions,
        "sector": "",
    }
    fill, exp_reason = ledger.fill_pending_order(
        order,
        open_price=entry_open,
        trade_date=entry_date,
        max_positions=10,
    )
    if fill is None:
        base.status = "EXPIRED"
        base.expiry_reason = exp_reason or "expired"
        return base

    base.status = "FILLED"
    base.entry_date = entry_date
    base.entry_fill_price = fill.fill_price
    pos = ledger.positions[symbol]

    # Reuse live exit engine (gap-down stop -> intraday stop -> T1 -> max hold time exit)
    trig = evaluate_exit_bars(pos, strict_future, is_restricted=False)
    if trig is None:
        base.days_held = pos.days_held
        return base

    slip_bps = int(SLIPPAGE_BPS)
    exit_price_raw = float(trig.exit_price)
    exit_fill_price = round(exit_price_raw * (1.0 - slip_bps / 10_000.0), 4)
    exit_val = exit_fill_price * qty
    exit_reg_cost = float(calculate_trade_cost(exit_val, TradeType.DELIVERY, "SELL").total)
    exit_slip = float(slippage_amount(exit_val, bps=slip_bps))
    exit_total_cost = exit_reg_cost + exit_slip

    entry_total_outlay = fill.trade_value_inr + fill.total_cost_inr
    exit_net_proceeds = exit_val - exit_total_cost
    net_pnl = exit_net_proceeds - entry_total_outlay

    risk_inr = (fill.fill_price - stop_loss) * qty
    net_r = (net_pnl / risk_inr) if risk_inr > 0 else 0.0

    base.exit_date = trig.exit_date
    base.exit_reason = trig.reason
    base.exit_fill_price = exit_fill_price
    base.days_held = trig.days_held
    base.net_pnl_inr = round(net_pnl, 2)
    base.net_r = round(net_r, 4)
    return base


def _summarize_slice(
    trades: list[ReplayTrade],
    signal_days: list[str],
    signals_per_day_map: dict[str, int],
) -> dict[str, Any]:
    n_days = len(signal_days)
    total_signals = sum(signals_per_day_map.get(d, 0) for d in signal_days)
    zero_days = sum(1 for d in signal_days if signals_per_day_map.get(d, 0) == 0)

    closed = [t for t in trades if t.status == "FILLED" and t.exit_reason]
    t1_hits = sum(1 for t in closed if t.exit_reason == "TARGET_HIT")
    stop_hits = sum(1 for t in closed if t.exit_reason == "STOP_HIT")
    decided = t1_hits + stop_hits
    avg_net_r = (
        sum(t.net_r for t in closed if t.net_r is not None) / len(closed)
        if closed else 0.0
    )

    return {
        "days": n_days,
        "signals": total_signals,
        "signals_per_day": round(total_signals / n_days, 2) if n_days > 0 else 0.0,
        "zero_signal_day_pct": round(100.0 * zero_days / n_days, 1) if n_days > 0 else 0.0,
        "filled": sum(1 for t in trades if t.status == "FILLED"),
        "expired": sum(1 for t in trades if t.status == "EXPIRED"),
        "closed": len(closed),
        "t1_hits": t1_hits,
        "stop_hits": stop_hits,
        "t1_before_stop_pct": round(100.0 * t1_hits / decided, 1) if decided > 0 else 0.0,
        "avg_net_r": round(avg_net_r, 3),
    }


def _bucket_stats(trades: list[ReplayTrade], key_fn) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[ReplayTrade]] = {}
    for t in trades:
        if t.status != "FILLED" or not t.exit_reason:
            continue
        k = str(key_fn(t))
        buckets.setdefault(k, []).append(t)
    out: dict[str, dict[str, Any]] = {}
    for k in sorted(buckets):
        grp = buckets[k]
        t1 = sum(1 for t in grp if t.exit_reason == "TARGET_HIT")
        st = sum(1 for t in grp if t.exit_reason == "STOP_HIT")
        dec = t1 + st
        avg_r = sum(t.net_r for t in grp if t.net_r is not None) / len(grp)
        out[k] = {
            "n": len(grp),
            "t1_before_stop_pct": round(100.0 * t1 / dec, 1) if dec > 0 else 0.0,
            "avg_net_r": round(avg_r, 3),
        }
    return out


def run_replay(
    *,
    bars_df: pd.DataFrame,
    from_date: str,
    to_date: str,
    rules: EffectiveRules | None = None,
    config: ScreenConfig | None = None,
    nifty_df: pd.DataFrame | None = None,
    equity_master: dict[str, dict[str, str]] | None = None,
    cooldown_map: dict[str, set[str]] | None = None,
) -> tuple[list[ReplayTrade], dict[str, Any]]:
    """
    Run read-only replay over `from_date <= D <= to_date`.
    Strictly slices `bars_df` to `date <= D` before calling `run_deterministic_screen`.
    """
    eff = rules or get_effective_rules()
    cfg = config or ScreenConfig()
    cd_map = cooldown_map or {}

    if bars_df is None or bars_df.empty:
        return [], {"note": "no bars", "external_gates_skipped": True}

    full = bars_df.copy()
    full["date"] = full["date"].astype(str).str.slice(0, 10)
    full["symbol"] = full["symbol"].astype(str).str.upper()

    all_dates = sorted(full["date"].unique().tolist())
    replay_dates = [d for d in all_dates if from_date <= d <= to_date]

    # Pre-index forward bars by symbol for simulation (never passed into screen!)
    future_by_sym: dict[str, list[dict[str, Any]]] = {}
    for sym, grp in full.loc[full["date"] > from_date].sort_values(["symbol", "date"]).groupby("symbol", sort=False):
        future_by_sym[str(sym).upper()] = [
            {
                "date": str(r.date)[:10],
                "open": float(r.open),
                "high": float(r.high),
                "low": float(r.low),
                "close": float(r.close),
                "volume": int(float(r.volume or 0)),
            }
            for r in grp.itertuples(index=False)
        ]

    trades: list[ReplayTrade] = []
    signals_per_day: dict[str, int] = {}
    prior_eligible: list[int] = []

    for d in replay_dates:
        # Point-in-time choke point: screen ONLY ever receives bars <= d
        pit_df = slice_bars_up_to(full, d)
        screen_res = run_deterministic_screen(
            bars_df=pit_df,
            trade_date=d,
            rules=eff,
            nav_inr=eff.capital_inr,
            config=cfg,
            nifty_df=nifty_df,
            cooldown_symbols=cd_map.get(d, set()),
            equity_master=equity_master,
            prior_eligible_counts=prior_eligible,
            run_external_gates=False,
        )
        prior_eligible.append(screen_res.funnel_counts.get("eligible_count", 0))
        signals_per_day[d] = len(screen_res.selected)

        srow_map = {r["symbol"]: r for r in screen_res.screen_rows}
        for cand in screen_res.selected:
            srow = srow_map[cand.symbol]
            f_bars = [b for b in future_by_sym.get(cand.symbol, []) if b["date"] > d]
            trade = simulate_signal_forward(
                signal_date=d,
                symbol=cand.symbol,
                setups=srow.get("setups", []),
                levels=srow.get("levels", {}),
                future_bars=f_bars,
                rules=eff,
                config=cfg,
            )
            trades.append(trade)

    # Split into earlier period and final 6 months hold-out
    holdout_cutoff = (date.fromisoformat(to_date) - timedelta(days=183)).isoformat() if replay_dates else to_date
    early_dates = [d for d in replay_dates if d < holdout_cutoff]
    holdout_dates = [d for d in replay_dates if d >= holdout_cutoff]
    early_trades = [t for t in trades if t.signal_date < holdout_cutoff]
    holdout_trades = [t for t in trades if t.signal_date >= holdout_cutoff]

    summary = {
        "from_date": from_date,
        "to_date": to_date,
        "holdout_start": holdout_cutoff,
        "external_gates_skipped": True,
        "note": "Events (G10) and ASM/GSM (G3 restriction) are skipped in replay (not point-in-time).",
        "overall": _summarize_slice(trades, replay_dates, signals_per_day),
        "earlier_period": _summarize_slice(early_trades, early_dates, signals_per_day),
        "holdout_final_6m": _summarize_slice(holdout_trades, holdout_dates, signals_per_day),
        "by_setup": _bucket_stats(trades, lambda t: t.setup),
        "by_target_method": _bucket_stats(trades, lambda t: t.target_method),
        "by_stop_bucket": _bucket_stats(trades, lambda t: t.stop_bucket),
    }
    return trades, summary


def write_replay_csv(trades: list[ReplayTrade], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "signal_date", "symbol", "setup", "target_method", "stop_pct", "stop_bucket",
        "entry_high", "stop_loss", "target1", "net_rr_planned", "status", "expiry_reason",
        "entry_date", "entry_fill_price", "exit_date", "exit_reason", "exit_fill_price",
        "days_held", "qty", "net_pnl_inr", "net_r",
    ]
    with open(p, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for t in trades:
            writer.writerow(t.as_dict())


def print_replay_summary(summary: dict[str, Any]) -> None:
    print("=" * 72)
    print(f"REPLAY SUMMARY  {summary['from_date']} -> {summary['to_date']}")
    print(f"NOTE: {summary.get('note', '')}")
    print("-" * 72)
    for label, key in (
        ("Overall", "overall"),
        ("Earlier period", "earlier_period"),
        (f"Hold-out (final 6m, >= {summary.get('holdout_start')})", "holdout_final_6m"),
    ):
        s = summary.get(key, {})
        print(
            f"{label}: days={s.get('days', 0)} signals/day={s.get('signals_per_day', 0)} "
            f"zero_days={s.get('zero_signal_day_pct', 0)}% "
            f"closed={s.get('closed', 0)} (filled={s.get('filled', 0)}, expired={s.get('expired', 0)}) "
            f"T1_before_stop={s.get('t1_before_stop_pct', 0)}% avg_net_R={s.get('avg_net_r', 0)}"
        )
    print("-" * 72)
    for title, key in (
        ("By setup", "by_setup"),
        ("By target_method", "by_target_method"),
        ("By stop_bucket", "by_stop_bucket"),
    ):
        print(f"{title}:")
        buckets = summary.get(key, {})
        if not buckets:
            print("  (none)")
        for bname, bs in buckets.items():
            print(
                f"  {bname:<16} n={bs['n']:<4} "
                f"T1_before_stop={bs['t1_before_stop_pct']}% avg_net_R={bs['avg_net_r']}"
            )
    print("=" * 72)


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only replay of deterministic full-EQ screen.")
    parser.add_argument("--from", dest="from_date", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--to", dest="to_date", required=True, help="End date YYYY-MM-DD")
    parser.add_argument("--csv", default="logs/replay_screen.csv", help="Output CSV path")
    parser.add_argument(
        "--source",
        choices=("auto", "parquet", "postgres"),
        default="auto",
        help="Bar store source (default: auto follows EOD_STORE_BACKEND)",
    )
    parser.add_argument(
        "--parquet",
        default="",
        help="Path to rolling Parquet archive (default: EOD_ARCHIVE_LOCAL_PATH)",
    )
    args = parser.parse_args()

    setup_logging()
    from trader.config.settings import get_settings
    settings = get_settings()

    # Load generous warmup before from_date (>= 120 sessions + buffer) and tail after to_date for exits
    load_start = (date.fromisoformat(args.from_date) - timedelta(days=260)).isoformat()
    load_end = (date.fromisoformat(args.to_date) + timedelta(days=35)).isoformat()

    source = args.source
    if source == "auto":
        source = "parquet" if (args.parquet or settings.eod_store_backend == "parquet") else "postgres"

    if source == "parquet":
        from trader.data.parquet_archive import filter_archive_range, load_archive_df
        archive_path = args.parquet or settings.eod_archive_local_path
        archive_df = load_archive_df(archive_path)
        bars_df = filter_archive_range(archive_df, load_start, load_end)
        logger.info("[replay] Loaded %d rows from %s (%s -> %s)", len(bars_df), archive_path, load_start, load_end)
    else:
        from trader.storage import postgres as db
        raw_rows = db.get_eod_bars_range(load_start, load_end)
        bars_df = pd.DataFrame(raw_rows) if raw_rows else pd.DataFrame()

    nifty_df = None
    try:
        from trader.ingestion.market_data import fetch_nifty50_index
        total_days = (date.fromisoformat(load_end) - date.fromisoformat(load_start)).days + 30
        nifty_df = fetch_nifty50_index(days=total_days)
    except Exception as exc:
        logger.warning("[replay] Nifty fetch failed (RS will be neutral): %s", exc)

    trades, summary = run_replay(
        bars_df=bars_df,
        from_date=args.from_date,
        to_date=args.to_date,
        nifty_df=nifty_df,
    )
    write_replay_csv(trades, args.csv)
    print_replay_summary(summary)
    print(f"CSV written to {args.csv} ({len(trades)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
