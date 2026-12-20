# 14 · Bhavcopy & Rolling Parquet EOD Archive

> Answers: What NSE Bhavcopy files we ingest, how every day's data and splits are tracked, and how the rolling GitHub Release Parquet archive replaces storing full-EQ raw bars in Postgres.

## Why Bhavcopy

Quants uses **official NSE Bhavcopy EOD files** fetched by `trader/nse` (`NSEClient` with cookie warm-up, browser headers, timeouts, and retries):

1. **Primary file:** `sec_bhavdata_full_{ddmmyyyy}.csv` (contains OHLCV, `PREV_CLOSE`, `SERIES`, `ISIN`, turnover, `DELIV_QTY`, and `DELIV_PER`).
2. **Fallback file:** NSE UDiFF Common Bhavcopy ZIP + MTO delivery file when the full CSV is unavailable.
3. **Single-day `yfinance` fallback (Nifty 500 path only):** Used only when NSE blocks (`HTTP 403`) on `trade_date`; flagged with a `DATA_STALE` alert.

One official file per trading day gives deterministic, reproducible prices, delivery percentages, and `EQ`/`BE` series flags without hitting Yahoo Finance rate limits on 500–2,000+ symbols.

---

## Two Bhavcopy Stores in the Repo

| Store | Symbols | Series | History | Where Stored | Used By |
| --- | --- | --- | --- | --- | --- |
| **`bhavcopy_bars`** *(execution & legacy scan)* | Nifty 500 (`nse500.csv`) + open/queued extras (~500/day) | `EQ` + `BE` | `BHAVCOPY_LOOKBACK_DAYS` (default `300`, ~150K–163K rows) | Supabase Postgres | Steps 0–3 raw fills/exits/NAV & `SCREEN_MODE=legacy` |
| **Full-EQ Store** *(deterministic screen & replay)* | **All NSE `EQ` stocks** (~2,000+/day) | `EQ` only | `EOD_ARCHIVE_MAX_SESSIONS` (default **`520`**, ~2 years) | **Parquet (`EOD_STORE_BACKEND=parquet`)** on GitHub Release `eod-archive`, or Postgres `eod_bars` (`postgres`) | `SCREEN_MODE=shadow` / `deterministic` & `replay_screen.py` |

*(Raw `BL` block-deal rows, ETFs/debt/warrants outside `EQ`/`BE`, and full CSV blobs are never stored.)*

---

## How Bhavcopy Is Tracked & Audited

### 1. Ingest Tracking & Gap-Fill
- **Postgres `bhavcopy_bars` audit (`bhavcopy_ingest_log`):** Every ingested session records:
  - `trade_date` (PK)
  - `file_sha256` (SHA-256 hash of the raw downloaded file for reproducibility)
  - `row_count` (persisted rows)
  - `universe_count` (Nifty 500 symbols present)
  - `source` (`nse_bhavcopy` / `udiff` / `yfinance_fallback`)
  - `ingested_at`
- **Parquet archive tracking:** `get_archive_distinct_dates` inspects stored `YYYY-MM-DD` dates inside `eod_bars.parquet`. On every run, `candidate_trading_dates_for_gap_fill` detects up to `daily_gap_fill_sessions` (`5`) missed non-holiday trading sessions and backfills them chronologically (oldest → newest) before `trade_date`.
- **Inspecting archive state:** Run `.venv/bin/python -m trader.data.archive_cli --info` to print file size (MB), row count, session count, date range, and unique symbols.

### 2. Universe Coverage Guard (`bhavcopy_bars`)
- Each ingested Nifty 500 session must contain at least `99%` of the tracked universe (`~492/497` or `495/500`).
- If NSE publishes a partial file early or a run sees shrunken coverage, the run **refuses to mark complete** and emits `DATA_STALE` instead of ranking an incomplete market.
- `post_close.yml` runs at `18:15 IST` with `BHAVCOPY_POLL_ATTEMPTS=4` and `BHAVCOPY_POLL_INTERVAL_SECONDS=180` to wait out late NSE publication.

### 3. Corporate Actions (Splits & Bonuses)
Bhavcopy prices are **raw (unadjusted)**, so on an ex-date a split looks like a price crash and volume surge unless adjusted:

- **Detection (`detect_corporate_actions`):** Compares each symbol's stored previous close against today's exchange-adjusted `prev_close` from Bhavcopy.
  - Full-EQ store (`eod_store.py` / `parquet_archive.py`): flags any variance **`> 2%`** (`factor = bhavcopy_prev_close / stored_prev_close`).
  - Nifty 500 `bhavcopy_bars` loader (`bhavcopy.py`): chains `PREV_CLOSE_t / close_{t-1}` backward when variance exceeds **`3%`**.
- **Tracking:** Detected events are recorded in Postgres **`corporate_action_events`** (`symbol`, `date`, `factor`, `stored_prev_close`, `bhavcopy_prev_close`) — only a handful of rows per month.
- **Back-adjustment:**
  - Prices (`open`, `high`, `low`, `close`, `prev_close`) strictly before `ex_date` are multiplied by `factor`.
  - `volume` strictly before `ex_date` is divided by `factor`.
  - In `SCREEN_MODE=deterministic`, affected symbols enter a **5-session cooldown** (`corporate_action_cooldown_sessions`).
- **Raw vs Adjusted separation:**
  - **Steps 1–3** (fills, stops/targets, MTM NAV) always use **raw bars** (and apply ex-date split factors directly to open positions and `QUEUED` orders).
  - **Step 4** (screen signals, technical indicators, levels) always uses **adjusted bars**.

### 4. Series Handling (`EQ` vs `BE`)
- `bhavcopy_bars` is keyed by `(trade_date, symbol, series)` so `EQ ↔ BE` migrations never corrupt volume or leave holes; `BE` (Trade-to-Trade) symbols are flagged `RESTRICTED` for gate `G3`.
- The full-EQ archive (`eod_bars.parquet` / `eod_bars`) stores only `EQ`-series equities.

---

## Rolling GitHub Release Parquet Archive (`EOD_STORE_BACKEND=parquet`)

Instead of storing 500K–1M+ full-EQ rows in Supabase Postgres, the archive keeps up to **`520` trading sessions (~2 years)** inside a single `zstd`-compressed Parquet file (`eod_bars.parquet`, ~20–25 MB) attached to GitHub Release tag **`eod-archive`**.

```mermaid
flowchart LR
    NSE["NSE Bhavcopy CSV / UDiFF"] --> Parse["parse_full_eq_day()"]
    GH[("GitHub Release: eod-archive<br/>eod_bars.parquet")] -->|"download_to()"| Local["data/eod_bars.parquet"]
    Local --> DF["pandas DataFrame"]
    Parse --> CA["detect & back-adjust splits"]
    DF --> CA
    CA -->|"tiny event rows"| PG[("Postgres:<br/>corporate_action_events")]
    CA --> Prune["prune to latest 520 sessions"]
    Prune --> Screen["run_deterministic_screen() / replay_screen"]
    Prune -->|"atomic save + upload_from()"| GH
```

### Archive Schema (`ARCHIVE_COLUMNS`)
`symbol`, `date` (`YYYY-MM-DD`), `series` (`EQ`), `open`, `high`, `low`, `close`, `prev_close` (nullable), `volume` (`int64`), `traded_value`, `delivery_pct` (nullable), `isin` (nullable).

- Deduplicated on `(symbol, date)` (keep last), sorted ascending by `(symbol, date)`.
- Written atomically via `.tmp` → `os.replace`.
- `DRY_RUN=true` never overwrites the local Parquet file or uploads to GitHub Release.
- `IS_MOCK=true` skips all GitHub Release network calls and reads only local Parquet if present.
- Tokens (`GITHUB_TOKEN` / `EOD_ARCHIVE_TOKEN`) are sent via `Authorization: Bearer` headers and are never logged.

### What Still Lives in Postgres
Even with `EOD_STORE_BACKEND=parquet`, Postgres remains the single operational store for:
- `corporate_action_events` (tiny split/bonus audit + cooldown lookup)
- `screen_results`, `watchlist_entries`, `research_reports`, `gate_results`, `gate_evaluations`, `run_context`
- `pending_orders`, `positions`, `trades`, `wallet_transactions`, `nav_history`, `portfolio_metrics`, `alerts`, `profile`, `lessons`, `rule_proposals`, `rule_overrides`
- `bhavcopy_bars` + `bhavcopy_ingest_log` (if kept enabled for Nifty 500 execution/legacy mode)

---

## Operations & Cutover

### 1. Create / Seed the Parquet Archive
- **Option A — Export existing Postgres `eod_bars` (no NSE re-fetch):**
  ```bash
  EOD_ARCHIVE_REPO=ami-souvik/quants EOD_ARCHIVE_TOKEN=<pat> \
    .venv/bin/python -m trader.data.archive_cli --from-postgres --upload
  ```
- **Option B — Backfill 520 full-EQ sessions directly from NSE (checkpoints every 25 days):**
  ```bash
  EOD_ARCHIVE_REPO=ami-souvik/quants EOD_ARCHIVE_TOKEN=<pat> \
    .venv/bin/python -m trader.data.archive_cli --sessions 520 --upload
  ```
- **Inspect local archive:**
  ```bash
  .venv/bin/python -m trader.data.archive_cli --info
  ```

### 2. Enable in Production & Local
- Local `.env`: set `EOD_STORE_BACKEND=parquet`.
- GitHub Actions: add repository variable `EOD_STORE_BACKEND = parquet` under **Settings → Secrets and variables → Actions → Variables**.
- [post_close.yml](../.github/workflows/post_close.yml) already includes `permissions: contents: write` and passes `GITHUB_TOKEN`, `EOD_ARCHIVE_REPO`, `EOD_ARCHIVE_RELEASE_TAG`, `EOD_ARCHIVE_ASSET_NAME`, and `EOD_ARCHIVE_MAX_SESSIONS`.

### 3. Run Local Replays From Parquet
```bash
.venv/bin/python -m trader.research.replay_screen \
  --from 2026-06-01 --to 2026-12-15 \
  --source parquet --parquet data/eod_bars.parquet
```

### 4. Reclaim Postgres Space (Optional, Manual)
Once you've confirmed daily runs and replays succeed cleanly on `EOD_STORE_BACKEND=parquet`, you can manually prune or truncate old rows from `eod_bars` in Supabase SQL Editor. Nothing is dropped automatically.

---

## Where in Code
- [bhavcopy.py](file:///Users/macbookair/Documents/projects/quants/trader/ingestion/bhavcopy.py) — Nifty 500 `bhavcopy_bars` parser, coverage guard, split chaining
- [eod_store.py](file:///Users/macbookair/Documents/projects/quants/trader/data/eod_store.py) — Full-EQ parsers, corporate-action detection, gap-fill planner
- [parquet_archive.py](file:///Users/macbookair/Documents/projects/quants/trader/data/parquet_archive.py) — Rolling Parquet archive, vectorized split back-adjust, `GitHubReleaseArchive`
- [archive_cli.py](file:///Users/macbookair/Documents/projects/quants/trader/data/archive_cli.py) — `--from-postgres`, `--sessions`, `--info`, `--upload` CLI
- [replay_screen.py](file:///Users/macbookair/Documents/projects/quants/trader/research/replay_screen.py) — `--source auto|parquet|postgres` replay reader
- [post_close.yml](file:///Users/macbookair/Documents/projects/quants/.github/workflows/post_close.yml) — Scheduled CI wiring
