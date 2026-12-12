# Cleanup Log

> Answers: Every deleted/archived file with proof of zero consumers and test counts.  
> Verified against commit: `7f55a8b` (Phase 4)

## Baseline & Post-Cleanup Verification
- Before cleanup: `pytest` **229 passed**
- After cleanup: `pytest` **229 passed**

## Deletions & Archives

| Path | Lines Removed | Evidence | Decision | Commit |
| --- | --- | --- | --- | --- |
| `trader/storage/dynamo.py`, `trader/storage/s3.py` | 462 | `grep -rn "storage\.dynamo\|storage\.s3"` returned 0 consumers | Deleted | `6bcacbf` |
| `trader/ingestion/reddit.py` | 121 | `grep -rn "fetch_reddit_mentions\|trader\.ingestion\.reddit"` returned 0 consumers | Deleted | `33253e0` |
| `dashboard/tsconfig.tsbuildinfo` | 1 (binary/build) | Tracked build artifact; added to `dashboard/.gitignore` | Untracked | `7f55a8b` |
| `PLAN.md`, `papers/ai-driven-algorithmic-trading.md` | — | Planning & reference material | Archived to `docs/archive/` | Phase 4 |

## Needs Owner Decision

| Candidate | Why Flagged | Recommendation |
| --- | --- | --- |
| `legacy/infra/` | Retired AWS ECS/DynamoDB/S3 Terraform | **Delete** (git history preserves it). |
| `trader/main.py`, `trader/api/`, `api/index.py` | Dashboard reads Postgres directly; FastAPI layer may have no live consumer unless external clients hit `/api/*` | **Keep** until confirmed no external scripts/webhooks call FastAPI, or delete if unused. |
| `trader/ingestion/cache.py` | Only used by `market_data.py` & `test_ingestion.py` | **Keep** as in-memory TTL cache for local runs, or delete if unneeded. |
| `trader/config/tickers.py` (`UNIVERSE`) | Only used by `discovery/scanner.py` quiet-day fallback & `test_ingestion.py` | **Keep** minimal fallback list or move fallback into `nse500.csv`. |
| `requirements.txt` | Workflows use `uv sync --frozen` (`pyproject.toml` + `uv.lock`) | **Keep** if Vercel Python runtime (`api/index.py`) reads it, otherwise delete. |
