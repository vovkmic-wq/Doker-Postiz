"""Disposable owner-scope and rights checks through the profile HTTP API and Chromium."""

import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import psycopg
import uvicorn
from finance_batch import batch_digest
from finance_ingest_runner import run
from finance_profile_view import configured_finance_reader
from news_store import commit_source_poll_outcome, initialize as initialize_events, record_candidate
from provision_finance_reader import provision, role_for
from profiles_api import PLATFORM_CONTRACT_DIGEST
from profiles_api_entry import create_app
from recipe_schedule_http_smoke import browse_profile
from registry import initialize


def main():
    admin = "postgresql://postgres@digest-db/finance_view_test"
    instance = "finance-template"
    now = datetime.now(timezone.utc).replace(microsecond=0)
    old = now - timedelta(days=2)
    proof = "b" * 64
    title = "Финансы: синтетическое событие"
    profile = json.loads(Path("/probe/finance.json").read_text())
    profile["topics"]["include"] = ["финансы"]
    profile["sources"] = [
        {
            "source_id": "archive",
            "kind": "rss",
            "url": "https://example.invalid/rss",
            "enabled": False,
            "collector": {"max_items_per_run": 5, "language_hint": "ru", "full_text": False},
            "rights": {
                "status": "verified",
                "basis": "synthetic fixture",
                "evidence_hashes": [proof],
                "allowed_uses": ["summary"],
            },
        }
    ]
    with psycopg.connect(admin) as db:
        initialize(db)
        initialize_events(db)
        for scope in (instance, "foreign-finance"):
            item = record_candidate(
                db,
                profile={**profile, "instance_id": scope},
                candidate={
                    "source_id": "archive",
                    "external_id": scope,
                    "url": "https://example.invalid/" + scope,
                    "title": title if scope == instance else "Финансы: чужое событие",
                    "text": "Демонстрационная запись",
                    "language": "ru",
                    "published_at": int(now.timestamp()) - 10,
                },
            )
            assert item["gate"]["accepted"] and item["persisted"]
    os.environ.update(
        EDITORIAL_INTERNAL_KEY=uuid.uuid4().hex,
        EDITORIAL_OWNER_USER_ID="fixture-owner",
        EDITORIAL_OWNER_ORGANIZATION_ID="fixture-org",
        EDITORIAL_INSTANCE_ID=instance,
    )
    with TemporaryDirectory() as folder:
        folder = Path(folder)
        batch_path = folder / "batch.json"
        source = {
            "publisher": "Synthetic archive",
            "source_id": "archive",
            "url": "https://example.invalid/archive",
            "content_sha256": "a" * 64,
            "rights_status": "verified",
            "rights_evidence_sha256": proof,
        }
        fact = {
            "fact_id": "historical-a",
            "metric": "official_reference_rate",
            "instrument": "SYNTH-A",
            "unit": "currency_per_unit",
            "currency": "SYN",
            "venue": "fixture",
            "period": old.date().isoformat(),
            "value": "12.50",
            "availability": "historical",
            "market_time": old.isoformat(),
            "observed_at": old.isoformat(),
            "received_at": old.isoformat(),
            "source": source,
        }

        def stage(facts):
            batch = {
                "version": "finance-fact-batch-v1",
                "instance_id": instance,
                "checked_at": now.isoformat(),
                "ttl_seconds": 3600,
                "facts": facts,
            }
            batch["batch_sha256"] = batch_digest(batch)
            batch_path.write_text(json.dumps(batch))
            return run(batch_path, dsn=admin)

        assert (
            stage([{**fact, "fact_id": "historical-peer", "value": "13.50"}])["counts"]["inserted"]
            == 1
        )
        assert stage([fact])["counts"]["inserted"] == 1
        original = run(batch_path, dsn=admin, review=True)
        assert len(original["conflicts"]) == 1
        with psycopg.connect(admin) as db:
            db.execute("CREATE ROLE finance_view_finance_template LOGIN")
            for store in ("events", "facts", "events"):
                provision(db, instance, store)
        reader_dsn = f"postgresql://{role_for(instance)}@digest-db/finance_view_test"
        with psycopg.connect(reader_dsn) as reader_db:
            assert reader_db.execute(
                "SELECT DISTINCT instance_id FROM editorial_news.observations"
            ).fetchall() == [(instance,)]
            assert not reader_db.execute(
                "SELECT has_column_privilege(current_user,'editorial_news.source_poll_events','state','SELECT')"
            ).fetchone()[0]
        secret = folder / "reader"
        secret.write_text(reader_dsn)
        env = {
            "EDITORIAL_INSTANCE_ID": instance,
            "FINANCE_VIEW_EVENTS_DSN_FILE": str(secret),
            "FINANCE_VIEW_FACTS_DSN_FILE": str(secret),
            "FINANCE_VIEW_BATCH_FILE": str(batch_path),
        }
        app = create_app(
            object(),
            store=object(),
            scope_instance_id=instance,
            control_connection_factory=lambda: psycopg.connect(admin),
            finance_reader=configured_finance_reader(env),
        )
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=18092, log_level="error", access_log=False)
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(120):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            path = "/internal/editorial/profile-instances/" + instance
            route = path + "/finance-digest"
            headers = {
                "X-Editorial-Contract-Version": "1",
                "X-Editorial-Contract-Digest": PLATFORM_CONTRACT_DIGEST,
                "X-Editorial-Key": os.environ["EDITORIAL_INTERNAL_KEY"],
                "X-Editorial-Owner": "fixture-owner",
                "X-Editorial-Organization": "fixture-org",
            }
            with httpx.Client(
                base_url="http://127.0.0.1:18092", headers=headers, trust_env=False
            ) as client:

                def save(revision):
                    result = client.put(
                        path,
                        json={
                            "command_id": str(uuid.uuid4()),
                            "expected_revision": revision,
                            "config": profile,
                        },
                    )
                    result.raise_for_status()
                    return result.json()["revision"]

                revision = save(None)
                assert client.get(route.replace(instance, "foreign-finance")).status_code == 404
                assert client.get(route, headers={"X-Editorial-Owner": "other"}).status_code == 403
                response = client.get(route)
                response.raise_for_status()
                digest = response.json()
                assert [e["title"] for e in digest["events"]] == [title]
                assert (
                    digest["facts"]["body"] == original["body"]
                    and digest["facts"]["conflict_count"] == 1
                )
                assert digest["profile_revision"] == revision and not digest["publishable"]

                def verify(page):
                    area = page.get_by_role("region", name="Финансовая сводка")
                    for reload_page in (False, True):
                        if reload_page:
                            page.reload()
                        area.get_by_role("button", name="Показать сводку").click()
                        link = area.get_by_role("link", name=title)
                        link.wait_for(timeout=10000)
                        assert link.get_attribute("href") == "https://example.invalid/" + instance
                        assert area.locator("pre").inner_text() == original["body"]

                browse_profile("/browser", "finance", verify)
                with psycopg.connect(admin) as db:
                    when = time.time()
                    commit_source_poll_outcome(
                        db,
                        profile=profile,
                        source_id="archive",
                        poll_id="license-change",
                        expected_revision=0,
                        state={
                            "consecutive_failures": 1,
                            "last_attempt_at": when,
                            "last_success_at": None,
                            "next_poll_at": when + 60,
                            "last_error_code": "SOURCE_LICENSE_TERMS_CHANGED",
                            "last_outcome": "failure",
                            "backoff_seconds": 60,
                        },
                    )
                withdrawn = client.get(route)
                withdrawn.raise_for_status()
                assert (
                    withdrawn.json()["events"] == []
                    and withdrawn.json()["facts"]["conflict_count"] == 1
                )
                profile["sources"][0]["rights"]["evidence_hashes"] = ["c" * 64]
                revision = save(revision)
                denied = client.get(route).json()
                assert denied["facts_state"] == "rights_review" and denied["facts"] is None
                profile["sources"] = []
                save(revision)
                assert client.get(route).json()["events"] == []
                secret.write_text(admin)
                assert client.get(route).status_code == 503
        finally:
            server.should_exit = True
            thread.join(10)
    print(
        "E6_FINANCE_DIGEST_OK events=1 foreign=404 owner=403 historical_facts=2 conflict=1 rights_revoked=hidden writer=503 browser_reload=pass outbound=0"
    )


if __name__ == "__main__":
    main()
