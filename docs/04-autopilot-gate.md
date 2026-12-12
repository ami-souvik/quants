# 04 · Autopilot Gate & Exit Rules

> Answers: What rules G1–G14, the open-gap rule, and exit rules check before any trade executes.  
> Verified against commit: `82daa34` (Phase 1)

## Autopilot Entry Gate (`G1`–`G14`)

Evaluated in `evaluate_autopilot_gate` (`trader/autopilot/gate.py`). A failed data lookup fails closed. PM confidence is never a gate input.

| ID | Rule | Default / Threshold | Config Key | Fail-Closed Behaviour |
| --- | --- | --- | --- | --- |
| `G1` | Autopilot enabled & paper mode | `true` | `AUTOPILOT_ENABLED`, `PAPER_TRADING_MODE` | Skip all entries |
| `G2` | No buy-blocking circuit breaker | Drawdown < 10%, pos < 15%, sector < 40% | `CIRCUIT_BREAKER_DRAWDOWN`, `MAX_POSITION_PCT` | Skip, alert once |
| `G3` | Clean & liquid | Not ASM/GSM/T2T; 20D avg traded value ≥ ₹5 Cr | `MIN_AVG_TRADED_VALUE_CR` | Skip on `RESTRICTED` or `UNKNOWN` |
| `G4` | Size & cost cap | `qty >= 1`, ≤ 10% NAV autopilot cap, cost ≤ 1% | `AUTOPILOT_MAX_POSITION_PCT` | Skip |
| `G5` | Slots & cash | Open < `max_positions`, cash covers outlay | Profile `max_positions` | Skip |
| `G6` | Net R:R to Target 1 | `net_rr >= 2.0` (after ~28 bps costs) | `MIN_RR` | Skip |
| `G7` | Stop distance within horizon | Swing ≤ 8%, Positional ≤ 15%, Long term ≤ 25% | Profile `horizon` | Skip |
| `G8` | Scorecard threshold | `weighted_total >= 3.5` | `MIN_SCORE` | Skip |
| `G9` | Agent agreement | 3/3 PM `BUY`, ≥ 2/3 analysts supportive, debate != `BEAR` | Fixed | Skip |
| `G10` | Event window | No results/ex-date/board meeting in horizon + 2d | `EVENT_WINDOW_DAYS`, `EVENT_UNKNOWN_POLICY` | Block if calendar unreadable |
| `G11` | Fresh data & no circuit lock | Latest bar == `trade_date`, not circuit-locked | Fixed | Skip |
| `G12` | Daily & sector limits | ≤ 2 entries/day, 1/sector, 3d stop-out cooldown | Fixed | Skip |
| `G13` | Weekly loss brake | Week return > `-3.0%` of NAV | `WEEKLY_LOSS_BRAKE` | Skip all, alert |
| `G14` | Daily LLM budget | Spend < `$1.00`/day | `DAILY_LLM_BUDGET_USD` | Skip |

## Open-Gap Rule (Step 1)

At the next session open (`fill_pending_order` in `trader/ledger/paper_trade.py`):
- If `open_price > entry_high * 1.015` → cancel order (`EXPIRED · gap above zone`).
- If `open_price <= stop` → cancel order (`EXPIRED · opened below stop`).
- If no bar for 2+ days → cancel order (`EXPIRED · no data`).

## Deterministic Exit Rules (Step 2)

Evaluated chronologically in `evaluate_exit_bars` (`trader/ledger/exits.py`):
1. **Restricted (`RESTRICTED`)**: if ASM/GSM/T2T restriction turns true, exit at open/close.
2. **Gap-down stop (`STOP_HIT`, `gapped=True`)**: if `open <= stop_loss_price`, exit at `open`.
3. **Intraday stop (`STOP_HIT`)**: else if `low <= stop_loss_price`, exit at `stop_loss_price`.
4. **Target 1 (`TARGET_HIT`)**: else if `high >= target_price`, exit at `target_price`. *(Stop is checked before Target 1 so stop always wins same-bar ties.)*
5. **Horizon time exit (`TIME_EXIT`)**: if `days_held >= horizon_days`, exit at `close`.

## Where in code
- [gate.py](file:///Users/macbookair/Documents/projects/quants/trader/autopilot/gate.py)
- [exits.py](file:///Users/macbookair/Documents/projects/quants/trader/ledger/exits.py)
- [paper_trade.py](file:///Users/macbookair/Documents/projects/quants/trader/ledger/paper_trade.py)
