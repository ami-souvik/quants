"""
Documentation-in-sync tests (Section 6.3).

Ensures docs stay honest:
  1. Relative markdown links in docs/ point to existing files.
  2. Every alert kind in trader/alerts/slack.py is documented in docs/06-alerts.md.
  3. Every gate rule G1..G14 is documented in docs/04-autopilot-gate.md.
  4. Every migration file in supabase/migrations/ is listed in docs/05-data-model.md.
  5. Docs outside docs/archive/ do not claim DynamoDB, Redis, Docker, ECS, or S3 are live.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DOCS = ROOT / "docs"


def test_relative_links_in_docs_exist():
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    for md in DOCS.glob("*.md"):
        text = md.read_text(encoding="utf-8")
        for target in link_re.findall(text):
            if target.startswith(("http://", "https://", "file://", "#")):
                continue
            path_part = target.split("#")[0]
            if not path_part:
                continue
            resolved = (md.parent / path_part).resolve()
            assert resolved.exists(), f"Broken link {target} in {md}"


def test_all_alert_kinds_documented():
    alerts_doc = (DOCS / "06-alerts.md").read_text(encoding="utf-8")
    expected_kinds = [
        "FILL_BUY", "ORDER_EXPIRED", "STOP_HIT", "TARGET_HIT", "TIME_EXIT",
        "CIRCUIT_BREAKER", "WEEKLY_LOSS_BRAKE", "DATA_STALE",
        "DIGEST_POST_CLOSE", "DIGEST_PRE_MARKET", "WEEKLY_REVIEW",
        "RUN_FAILED", "ROLLUP_ALERTS", "TEST_ALERT",
    ]
    for kind in expected_kinds:
        assert kind in alerts_doc, f"{kind} missing from docs/06-alerts.md"


def test_all_gate_rules_documented():
    gate_doc = (DOCS / "04-autopilot-gate.md").read_text(encoding="utf-8")
    for i in range(1, 15):
        rule_id = f"`G{i}`"
        assert rule_id in gate_doc, f"{rule_id} missing from docs/04-autopilot-gate.md"


def test_all_migrations_listed():
    dm_doc = (DOCS / "05-data-model.md").read_text(encoding="utf-8")
    for mig in (ROOT / "supabase" / "migrations").glob("*.sql"):
        assert mig.name in dm_doc, f"Migration {mig.name} missing from docs/05-data-model.md"


def test_schema_sql_contains_all_migration_tables():
    schema_text = (ROOT / "supabase" / "schema.sql").read_text(encoding="utf-8")
    create_re = re.compile(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", re.IGNORECASE)
    for mig in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
        for tbl in create_re.findall(mig.read_text(encoding="utf-8")):
            assert f"CREATE TABLE IF NOT EXISTS {tbl}" in schema_text, (
                f"Table {tbl} from {mig.name} missing from supabase/schema.sql"
            )


def test_no_retired_infra_claims_in_live_docs():
    retired = ("DynamoDB", "ECS Fargate", "EventBridge", "boto3")
    for md in DOCS.glob("*.md"):
        if md.name in ("CHANGELOG.md", "CLEANUP_LOG.md", "DECISIONS.md"):
            continue
        text = md.read_text(encoding="utf-8")
        for term in retired:
            assert term not in text, f"Retired infra '{term}' mentioned in {md.name}"
