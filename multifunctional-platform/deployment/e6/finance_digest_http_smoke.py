"""Disposable owner-scope and rights checks through the profile HTTP API and Chromium."""

import argparse
from contextlib import nullcontext
import hashlib
import json
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import psycopg
from psycopg.conninfo import make_conninfo
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
import uvicorn
from finance_batch import batch_digest
import finance_cbr_daily
from finance_cbr_daily import METRIC as CBR_METRIC, PUBLISHER as CBR_PUBLISHER, SOURCE_ID as CBR_SOURCE
from finance_cbr_daily import SOURCE_URL as CBR_URL, build_batch as build_cbr_batch
from finance_ingest_runner import run
from finance_source_policy import canonical_policy_bytes, policy_sha256
from finance_store import initialize as initialize_finance, provision_runtime_roles, writer_role
from finance_profile_view import configured_finance_reader
from news_store import commit_source_poll_outcome, initialize as initialize_events, read_event_digest, record_candidate
from provision_finance_reader import provision, role_for
from profiles_api import PLATFORM_CONTRACT_DIGEST
from profiles_api_entry import create_app
from recipe_schedule_http_smoke import browse_profile
from registry import (begin_source_poll_lease, finish_source_poll_lease,
                      apply_profile_command, initialize, poll_worker_role_name, provision_instance_api_role,
                      provision_instance_poll_worker_role, set_source_polling_activation)
from seed_news_storage_admission import seed as seed_storage


def activate_fixture_source(admin, profile, *, profile_revision, actor):
    """Persist and return the exact synthetic polling activation for this profile."""
    with psycopg.connect(admin) as db:
        result = set_source_polling_activation(
            db, command_id=str(uuid.uuid4()), actor=actor,
            instance_id=profile["instance_id"],
            expected_profile_revision=profile_revision,
            expected_activation_revision=0, state="polling",
            source_ids=[source["source_id"] for source in profile["sources"]],
        )
        from registry import get_source_polling_activation

        activation = get_source_polling_activation(db, profile["instance_id"])
        if (activation is None or activation["activation_revision"] != result["activation_revision"]
                or activation["profile_revision"] != profile_revision):
            raise ValueError("E56_SYNTHETIC_ACTIVATION_MISMATCH")
        return activation


def withdraw_event(admin, profile, activation):
    role_name = poll_worker_role_name(profile["instance_id"])
    poll_password = secrets.token_urlsafe(48)
    with psycopg.connect(admin) as db:
        provision_instance_poll_worker_role(
            db, instance_id=profile["instance_id"], password=poll_password,
        )
    poll_dsn = make_conninfo(admin, user=role_name, password=poll_password)
    poll_id = str(uuid.uuid4())
    with psycopg.connect(poll_dsn) as poll_control:
        lease = begin_source_poll_lease(
            poll_control, instance_id=profile["instance_id"], activation=activation,
            source_id="archive", poll_id=poll_id,
        )
        if lease["status"] != "leased":
            raise ValueError("E56_SYNTHETIC_POLL_LEASE_NOT_GRANTED")
    # The poll-role transaction above commits the lease before the outcome write.
    when = time.time()
    with psycopg.connect(admin) as db:
        commit_source_poll_outcome(
            db,
            profile=profile,
            source_id="archive",
            poll_id=poll_id,
            expected_revision=0,
            activation_revision=activation["activation_revision"],
            profile_revision=activation["profile_revision"],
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
    with psycopg.connect(poll_dsn) as poll_control:
        finish_source_poll_lease(poll_control, instance_id=profile["instance_id"],
                                 poll_id=poll_id, outcome="failure")


def observe_new_fixture_event(admin, profile):
    """Record a distinct synthetic bulletin only after the initial one has expired."""
    instance = profile["instance_id"]
    with psycopg.connect(admin) as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (instance,))
        if db.execute("SELECT 1 FROM editorial_news.source_poll_events WHERE instance_id=%s LIMIT 1",
                      (instance,)).fetchone():
            raise ValueError("E56_SOURCE_POLL_HISTORY_PRESENT")
        if read_event_digest(db, {"config": profile, "revision": 1})["events"]:
            print("E56_FINANCE_EVENT_STILL_FRESH")
            return
        stamp = datetime.now(timezone.utc)
        bulletin = stamp.strftime("%Y%m%dT%H%M%S")
        result = record_candidate(db, profile=profile, candidate={
            "source_id": "archive", "external_id": bulletin,
            "url": "https://example.invalid/bulletin/" + bulletin,
            "title": "Финансы: синтетический бюллетень " + bulletin,
            "text": "Тестовый регулятор выпустил отдельный календарный бюллетень.",
            "language": "ru", "published_at": int(stamp.timestamp()),
        })
        assert result["gate"]["accepted"] and result["persisted"]
        print("E56_FINANCE_NEW_BULLETIN_RECORDED")


def main(seed_dir=None, *, fixture_dsn=None, fixture_profile=None, browser_fixture=None, cbr_fixture=False):
    if cbr_fixture and seed_dir is None:
        raise ValueError("E56_CBR_SEED_DIRECTORY_REQUIRED")
    if any(value is not None for value in (fixture_dsn, fixture_profile, browser_fixture)):
        if seed_dir is not None or any(value is None for value in (fixture_dsn, fixture_profile, browser_fixture)):
            raise ValueError("E56_BROWSER_FIXTURE_SCOPE_INVALID")
        endpoint = conninfo_to_dict(fixture_dsn)
        if (endpoint.get("dbname") != "finance_view_test"
                or not Path(endpoint.get("host", "")).is_absolute()
                or not Path(endpoint["host"]).is_dir()
                or set(endpoint) - {"host", "dbname", "user"}):
            raise ValueError("E56_BROWSER_FIXTURE_SCOPE_INVALID")
    admin = (Path("/run/secrets/setup_dsn").read_text().strip() if seed_dir is not None
             else fixture_dsn or "postgresql://postgres@digest-db/finance_view_test")
    instance = "e56-finance" if seed_dir is not None else "finance-template"
    if seed_dir is not None:
        if conninfo_to_dict(admin).get("dbname") != "e56_finance_test":
            raise ValueError("E56_TEST_DATABASE_REQUIRED")
        seed_dir.mkdir(mode=0o700)

    now = datetime.now(timezone.utc).replace(microsecond=0)
    old = now - timedelta(days=2)
    proof = "b" * 64
    title = "Финансы: синтетическое событие"
    profile = json.loads(Path(fixture_profile or "/probe/finance.json").read_text())
    profile["instance_id"] = instance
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
    if cbr_fixture:
        profile["sources"][0].update(source_id=CBR_SOURCE, kind="xml", url=CBR_URL)
        profile["sources"][0]["rights"]["basis"] = "isolated archived CBR acceptance fixture"
    writer, reader = writer_role(instance), role_for(instance)
    writer_password, reader_password = secrets.token_hex(32), secrets.token_hex(32)
    writer_dsn = make_conninfo(admin, user=writer, password=writer_password)
    reader_dsn = make_conninfo(admin, user=reader, password=reader_password)
    with psycopg.connect(admin) as db:
        initialize_finance(db, instance_id=instance)
        for role, password in ((writer, writer_password), (reader, reader_password)):
            db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT").format(
                sql.Identifier(role), sql.Literal(password)))
        provision_runtime_roles(db, instance_id=instance)
        initialize(db)
        initialize_events(db)
        if seed_dir is not None:
            command = apply_profile_command(
                db, config=profile, expected_revision=None,
                actor="e56-synthetic-fixture", command_id=str(uuid.uuid4()),
            )
            db.commit()
            if not cbr_fixture:
                activation = activate_fixture_source(
                    admin, profile, profile_revision=command["revision"],
                    actor="e56-synthetic-fixture",
                )
                (seed_dir / "activation.json").write_text(json.dumps(activation))
        for scope in (() if cbr_fixture else (instance, "foreign-finance")):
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
        if seed_dir is None:
            owner_password = secrets.token_hex(32)
            owner_role = provision_instance_api_role(db, instance_id=instance, password=owner_password)
            owner_dsn = make_conninfo(admin, user=owner_role, password=owner_password)
    os.environ.update(
        EDITORIAL_INTERNAL_KEY=uuid.uuid4().hex,
        EDITORIAL_OWNER_USER_ID="fixture-owner",
        EDITORIAL_OWNER_ORGANIZATION_ID="fixture-org",
        EDITORIAL_INSTANCE_ID=instance,
    )
    with (nullcontext(seed_dir) if seed_dir is not None else TemporaryDirectory()) as folder:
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
        source_policy = {
            "schema_version": "finance-source-policy-v1",
            "policy_id": "e6-synthetic-finance-policy",
            "revision": 1,
            "instance_id": instance,
            "state": "enabled",
            "sources": [{
                "source_id": source["source_id"], "publisher": source["publisher"],
                "url_template": source["url"], "rights_evidence_sha256": proof,
                "metrics": ["official_reference_rate"], "instruments": ["SYNTH-A"],
                "currencies": ["SYN"], "availabilities": ["historical"],
            }],
        }
        if cbr_fixture:
            source_policy["sources"][0].update(
                source_id=CBR_SOURCE, publisher=CBR_PUBLISHER, url_template=CBR_URL,
                metrics=[CBR_METRIC], instruments=["CNY/RUB", "EUR/RUB", "USD/RUB"], currencies=["RUB"],
            )
        source_policy_path = folder / "finance-source-policy.json"
        source_policy_path.write_bytes(canonical_policy_bytes(source_policy))
        source_policy_receipt = {
            "policy_id": source_policy["policy_id"], "revision": source_policy["revision"],
            "policy_sha256": policy_sha256(source_policy),
        }
        os.environ.update(
            EDITORIAL_FINANCE_SOURCE_POLICY_FILE=str(source_policy_path),
            EDITORIAL_FINANCE_SOURCE_POLICY_SHA256=source_policy_receipt["policy_sha256"],
        )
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
        admission_dir = folder / "storage-admission"
        admission_dir.mkdir(mode=0o700)
        seed_storage(admission_dir, instance, profile="finance")

        def stage(facts):
            batch = {
                "version": "finance-fact-batch-v2",
                "instance_id": instance,
                "checked_at": now.isoformat(),
                "ttl_seconds": 3600,
                "facts": facts,
                "source_policy": source_policy_receipt,
            }
            batch["batch_sha256"] = batch_digest(batch)
            batch_path.write_text(json.dumps(batch))
            with patch.dict(os.environ, {
                "EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
                "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(admission_dir),
                "E8_SYNTHETIC_TRANSPORT": "1",
            }):
                return run(batch_path, dsn=writer_dsn)

        if cbr_fixture:
            xml = (Path(finance_cbr_daily.__file__).with_name("fixtures") / "cbr-official-20261205.xml").read_bytes()
            assert hashlib.sha256(xml).hexdigest() == "536600dda1a4583ee3f6f3d879f211bd4d990b9c725162ea5404062702a90c6a"
            captured = datetime.fromisoformat("2026-12-05T15:11:58.280940+00:00")
            batch = build_cbr_batch(xml, instance_id=instance, source_policy=source_policy,
                                    source_policy_sha256=source_policy_receipt["policy_sha256"],
                                    observed_at=captured, received_at=captured)
            assert {row["instrument"]: row["value"] for row in batch["facts"]} == {
                "CNY/RUB": "12.4365", "EUR/RUB": "90.2736", "USD/RUB": "83.3782",
            }
            batch_path.write_text(json.dumps(batch))
            with patch.dict(os.environ, {
                "EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
                "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(admission_dir),
                "E8_SYNTHETIC_TRANSPORT": "1",
            }):
                assert run(batch_path, dsn=writer_dsn)["counts"]["inserted"] == 3
        else:
            assert stage([{**fact, "fact_id": "historical-peer", "value": "13.50"}])["counts"]["inserted"] == 1
            assert stage([fact])["counts"]["inserted"] == 1
        original = run(batch_path, dsn=reader_dsn, review=True)
        assert len(original["conflicts"]) == (0 if cbr_fixture else 1)
        with psycopg.connect(admin) as db:
            for store in ("events", "facts", "events"):
                provision(db, instance, store)
        with psycopg.connect(reader_dsn) as reader_db:
            assert reader_db.execute(
                "SELECT DISTINCT instance_id FROM editorial_news.observations"
            ).fetchall() == ([] if cbr_fixture else [(instance,)])
            assert not reader_db.execute(
                "SELECT has_column_privilege(current_user,'editorial_news.source_poll_events','state','SELECT')"
            ).fetchone()[0]
        secret = folder / "reader"
        secret.write_text(reader_dsn)
        if seed_dir is not None:
            secret.chmod(0o400)
            (seed_dir / "profile.json").write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
            if cbr_fixture:
                assert len(original["facts"]) == 3
                expected = {"schema": "E6NativeFinanceExpectation/v1", "instance_id": instance,
                            "events": [], "facts_state": "historical_review",
                            "facts": {"body": original["body"], "fact_count": 3, "conflict_count": 0}}
                (seed_dir / "cbr-initial.expected.json").write_text(
                    json.dumps(expected, ensure_ascii=False), encoding="utf-8")
                denied = {**expected, "facts_state": "rights_review", "facts": None}
                (seed_dir / "cbr-withdrawn.expected.json").write_text(
                    json.dumps(denied, ensure_ascii=False), encoding="utf-8")
                profile["sources"][0]["rights"].update(status="rejected", allowed_uses=[])
                (seed_dir / "cbr-withdrawn.profile.json").write_text(
                    json.dumps(profile, ensure_ascii=False), encoding="utf-8")
                print("E56_CBR_SEEDED historical_facts=3 conflicts=0 events=0")
                return
            print("E56_FINANCE_SEEDED historical_facts=2 conflicts=1 events=1")
            return
        env = {
            "EDITORIAL_INSTANCE_ID": instance,
            "FINANCE_VIEW_EVENTS_DSN_FILE": str(secret),
            "FINANCE_VIEW_FACTS_DSN_FILE": str(secret),
            "FINANCE_VIEW_BATCH_FILE": str(batch_path),
            "EDITORIAL_FINANCE_SOURCE_POLICY_FILE": str(source_policy_path),
            "EDITORIAL_FINANCE_SOURCE_POLICY_SHA256": source_policy_receipt["policy_sha256"],
        }
        app = create_app(
            object(),
            store=object(),
            scope_instance_id=instance,
            control_connection_factory=lambda: psycopg.connect(owner_dsn),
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
                activation = activate_fixture_source(
                    admin, profile, profile_revision=revision, actor="e6-http-smoke",
                )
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

                browse_profile(browser_fixture or "/browser", "finance", verify)
                withdraw_event(admin, profile, activation)
                withdrawn = client.get(route)
                withdrawn.raise_for_status()
                assert (
                    withdrawn.json()["events"] == []
                    and withdrawn.json()["facts"]["conflict_count"] == 1
                )
                with psycopg.connect(owner_dsn) as control:
                    set_source_polling_activation(
                        control, command_id=str(uuid.uuid4()), actor="e6-http-smoke",
                        instance_id=instance, expected_profile_revision=revision,
                        expected_activation_revision=activation["activation_revision"],
                        state="paused", source_ids=[],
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
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--seed-e56", type=Path)
    modes.add_argument("--seed-e56-cbr", type=Path)
    modes.add_argument("--withdraw-e56", type=Path)
    modes.add_argument("--observe-e56", type=Path)
    args = parser.parse_args()
    if args.withdraw_e56 or args.observe_e56:
        config = json.loads(((args.withdraw_e56 or args.observe_e56) / "profile.json").read_bytes())
        admin = Path("/run/secrets/setup_dsn").read_text().strip()
        if config["instance_id"] != "e56-finance" or conninfo_to_dict(admin).get("dbname") != "e56_finance_test":
            raise ValueError("E56_TEST_DATABASE_REQUIRED")
        if args.withdraw_e56:
            activation = json.loads((args.withdraw_e56 / "activation.json").read_bytes())
            withdraw_event(admin, config, activation)
        else:
            observe_new_fixture_event(admin, config)
    else:
        main(args.seed_e56 or args.seed_e56_cbr, cbr_fixture=args.seed_e56_cbr is not None)
