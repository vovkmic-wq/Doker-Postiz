"""Owner-only review of committed historical finance facts and current event references."""

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from finance_ingest_runner import load_staged_batch
from finance_preview import build_persisted_preview
from news_store import read_event_digest


class FinanceViewUnavailable(ValueError):
    pass


@contextmanager
def readonly_connection(path, table):
    with Path(path).open("rb") as stream:
        raw = stream.read(4097)
    if not raw or len(raw) > 4096:
        raise FinanceViewUnavailable()
    with psycopg.connect(
        raw.decode().strip(),
        connect_timeout=3,
        options="-c default_transaction_read_only=on -c statement_timeout=5000",
    ) as conn:
        with conn.transaction():
            row = conn.execute(
                "SELECT has_table_privilege(current_user,%s,'SELECT'), "
                "has_table_privilege(current_user,%s,'INSERT, UPDATE, DELETE, TRUNCATE')",
                (table, table),
            ).fetchone()
            if row != (True, False):
                raise FinanceViewUnavailable()
        yield conn


def configured_finance_reader(env):
    events_dsn = env.get("FINANCE_VIEW_EVENTS_DSN_FILE")
    facts_dsn = env.get("FINANCE_VIEW_FACTS_DSN_FILE")
    batch_path = env.get("FINANCE_VIEW_BATCH_FILE")
    if not (events_dsn or facts_dsn or batch_path):
        return None
    if (
        not events_dsn
        or bool(facts_dsn) != bool(batch_path)
        or not env.get("EDITORIAL_INSTANCE_ID")
    ):
        raise ValueError("FINANCE_VIEW_CONFIGURATION_INVALID")
    instance_id = env["EDITORIAL_INSTANCE_ID"]

    def read(record):
        config = record["config"]
        if config["instance_id"] != instance_id or config["profile"] != "finance":
            raise FinanceViewUnavailable()
        try:
            batch = None
            if batch_path:
                source_policy_path = env.get("EDITORIAL_FINANCE_SOURCE_POLICY_FILE")
                source_policy_sha256 = env.get("EDITORIAL_FINANCE_SOURCE_POLICY_SHA256")
                if not source_policy_path or not source_policy_sha256:
                    raise ValueError("FINANCE_SOURCE_POLICY_REQUIRED")
                batch = load_staged_batch(
                    Path(batch_path), instance_id,
                    source_policy_path=source_policy_path,
                    source_policy_sha256=source_policy_sha256,
                )
            with readonly_connection(events_dsn, "editorial_news.observations") as db:
                event_digest = read_event_digest(db, record)
            events = [
                {
                    "event_id": event["event_id"],
                    "title": event["title"],
                    "url": event["url"],
                    "source_id": event["source_id"],
                    "event_at": datetime.fromtimestamp(
                        event["event_time"], timezone.utc
                    ).isoformat(),
                }
                for event in event_digest["events"]
            ]
            facts = None
            state = "no_batch"
            if batch is not None:
                with readonly_connection(facts_dsn, "editorial_finance.facts") as db:
                    preview = build_persisted_preview(db, batch, now=datetime.now(timezone.utc))
                sources = {source["source_id"]: source["rights"] for source in config["sources"]}
                state = "rights_review"
                if all(
                    (rights := sources.get(source["source_id"]))
                    and rights["status"] == "verified"
                    and "summary" in rights["allowed_uses"]
                    and source["rights_status"] == "verified"
                    and source["rights_evidence_sha256"] in rights["evidence_hashes"]
                    for source in preview["evidence"]["source_evidence"]
                ):
                    state = "historical_review"
                    facts = {
                        "body": preview["body"],
                        "evidence_sha256": preview["evidence_sha256"],
                        "fact_count": len(preview["facts"]),
                        "conflict_count": len(preview["conflicts"]),
                    }
            result = {
                "schema": "FinanceDigest/v1",
                "instance_id": instance_id,
                "profile_revision": record["revision"],
                "events": events,
                "facts_state": state,
                "facts": facts,
                "publishable": False,
            }
            if len(json.dumps(result, ensure_ascii=False).encode()) > 500_000:
                raise FinanceViewUnavailable()
            return result
        except (psycopg.Error, OSError, ValueError, KeyError, OverflowError):
            raise FinanceViewUnavailable() from None

    return read
