# Glossary

> Answers: Plain-language definitions of trading and system terms used in this repo.  
> Verified against commit: `e433379` (Phase 5)

- **CNC**: Cash and Carry — equity delivery product (no intraday margin square-off).
- **ATR**: Average True Range (14-day volatility measure used for stop placement).
- **R-multiple**: Realised P&L divided by initial per-share risk (`entry - stop`).
- **Gate (`G1`–`G14`)**: Deterministic 14-rule checklist every BUY proposal must pass before queueing.
- **Fail closed**: Defaulting to blocking/skipping an entry when a data source (calendar, restrictions, prices) is unreadable.
- **NAV**: Net Asset Value (`cash_inr + sum(qty * current_price)`).
- **Slippage**: Simulated adverse execution spread (3 bps = `0.03%`).
- **bps**: Basis points (`1 bps = 0.01%`, `100 bps = 1%`).
