"""Commit/reconnect test. Use only a disposable PostgreSQL database."""

import os
from contextlib import nullcontext
from datetime import datetime, timezone
from uuid import uuid4

import pytest


@pytest.mark.parametrize("runner", [False, True])
def test_committed_reader_restart(tmp_path, monkeypatch, runner):
    dsn = os.getenv("NEWS_INBOX_DISPOSABLE_DSN")
    if not dsn:
        pytest.skip("requires a disposable inbox database and news_ingest")
    import psycopg

    regular = os.getenv("EDITORIAL_NEWS_TEST_DSN")
    if regular:
        from psycopg.conninfo import conninfo_to_dict

        if conninfo_to_dict(regular).get("dbname") == conninfo_to_dict(dsn).get("dbname"):
            pytest.fail("committed reader tests require a separate disposable database")
    from artifact_raw_adapter import C05RawAssetAdapter
    from artifact_store import VolumeAssetStore
    from news_ingest_reader import commit_version, read_versions
    from psycopg.types.json import Jsonb
    from news_store import initialize, record_candidate
    from test_news_inbox import NOW, TEXT, source
    from test_news_store import profile
    from test_profile_activation import request

    instance = "news-" + uuid4().hex[:12]
    cfg = profile(instance)
    rss = cfg["sources"][0]
    versions = []
    stamp = datetime.fromtimestamp(NOW, timezone.utc)
    for kind in ("telegram", "max"):
        tg = kind == "telegram"
        channel = {**rss, **source(kind)}
        base = channel["url"]
        channel["article_url_policy"] = dict(
            origin=base.rsplit("/", 1)[0], path_prefixes=["/district/"]
        )
        channel["inbox_reader"] = dict(
            contract="news-ingest-v1", automatic_read=True, storage=True, evidence_hash="b" * 64
        )
        cfg["sources"].append(channel)
        url = base + ("/29" if tg else "/AAAAAAAAAB0")
        connector = "telegram_user" if tg else "max_user_pymax"
        proof = (
            dict(channel_id=-123, username="district")
            if tg
            else dict(chat_id="-123", canonical=url, connector=connector)
        )
        versions.append(
            dict(
                source_id=channel["source_id"],
                platform=kind,
                channel_id="-123",
                base=base,
                url=url,
                raw_id="29",
                external_id="29",
                raw_chat=None,
                matches=1,
                run_id=5,
                published_at=stamp,
                finished_at=stamp,
                edited_at=None,
                content_hash="a" * 64,
                body=TEXT,
                original=TEXT,
                provenance=proof,
                connector=connector,
                original_time=stamp.isoformat() if tg else str(NOW * 1000),
            )
        )
    ids = sorted(v["source_id"] for v in versions)
    plan = request(cfg, source_ids=ids)
    activation = dict(plan, source_ids=ids, activation_revision=2)
    record = dict(config=cfg, revision=plan["profile_revision"])
    admission = dict(
        allowed=True,
        state="allowed",
        reason_code="STORAGE_ADMISSION_ALLOWED",
        policy_id="fixture",
        policy_revision=1,
        policy_sha256="b" * 64,
        snapshot_sha256="c" * 64,
        operation="new_collection",
        profile="news",
        instance_id=instance,
    )
    if runner:
        from types import SimpleNamespace
        from uuid import UUID
        import news_ingest_runner as bridge

        control = SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchall=lambda: []))
        starts, finishes = [], []

        def begin(db, **kwargs):
            starts.append(str(UUID(kwargs["poll_id"])))
            return dict(status="leased", poll_id=starts[-1], admission_receipt=admission)

        def finish(db, **kwargs):
            finishes.append(kwargs["poll_id"])
            return dict(status="committed")

        monkeypatch.setattr(bridge, "snapshot_admission_lock", nullcontext)
        monkeypatch.setattr(bridge, "begin_source_poll_lease", begin)
        monkeypatch.setattr(bridge, "finish_source_poll_lease", finish)
        monkeypatch.setattr(bridge, "source_polling_commit_fence", lambda *_: nullcontext(activation))
    for revision in (0, 1):
        store = C05RawAssetAdapter(
            VolumeAssetStore(tmp_path / "assets"),
            principal={"subject": "fixture", "write_scopes": ["source"], "read_scopes": ["source"]},
        )
        with psycopg.connect(dsn, autocommit=True) as db:
            if not (db.info.dbname.startswith("inbox") and db.info.dbname.endswith("_test")):
                pytest.fail("requires disposable inbox*_test")
            if not revision:
                initialize(db)
                original = record_candidate(
                    db,
                    profile=cfg,
                    candidate=dict(
                        source_id=rss["source_id"],
                        external_id="rss1",
                        url="https://feed.example.test/1",
                        title=TEXT,
                        text=TEXT,
                        published_at=NOW,
                    ),
                )
            # Separate upstream transaction rolled back after each pass. Refuse an
            # existing schema and run the actual fully qualified reader query.
            with psycopg.connect(dsn) as upstream, upstream.transaction(force_rollback=True):
                upstream.execute("CREATE SCHEMA news_ingest")
                upstream.execute("SET LOCAL search_path TO news_ingest")
                upstream.execute("""
                    CREATE TABLE sources(id text, enabled bool, platform text, connector text, url text);
                    CREATE TABLE messages(source_id text, platform text, channel_id text, external_id text,
                        body text, url text, published_at timestamptz, edited_at timestamptz,
                        content_hash text, updated_at timestamptz);
                    CREATE TABLE message_revisions(source_id text, external_id text, content_hash text,
                        observed_at timestamptz, raw jsonb);
                    CREATE TABLE fetch_runs(source_id text, id int, started_at timestamptz,
                        finished_at timestamptz, outcome text, inserted int, updated int);
                """)
                for v in versions:
                    sid = v["source_id"]
                    upstream.execute(
                        "INSERT INTO sources VALUES (%s,true,%s,%s,%s)",
                        (sid, v["platform"], v["connector"], v["base"]),
                    )
                    upstream.execute(
                        "INSERT INTO messages VALUES (%s,%s,'-123','29',%s,%s,%s,NULL,%s,%s)",
                        (sid, v["platform"], TEXT, v["url"], stamp, v["content_hash"], stamp),
                    )
                    raw = dict(id=29, _news_ingest=v["provenance"])
                    if v["platform"] == "telegram":
                        raw.update(message=TEXT, date=v["original_time"])
                    else:
                        raw.update(text=TEXT, time=NOW * 1000)
                    upstream.execute(
                        "INSERT INTO message_revisions VALUES (%s,'29',%s,%s,%s)",
                        (sid, v["content_hash"], stamp, Jsonb(raw)),
                    )
                    upstream.execute(
                        "INSERT INTO fetch_runs VALUES (%s,5,%s,%s,'success',1,0)",
                        (sid, stamp, stamp),
                    )
                inputs = []
                for route in cfg["sources"][1:]:
                    [(version, issue)] = list(read_versions(upstream, route, 5))
                    assert issue is None
                    inputs.append(version)
                if runner:
                    for route in cfg["sources"][1:]:
                        args = dict(
                            upstream=upstream, news=db, control_connect=lambda: nullcontext(control),
                            record=record, activation=activation, source_id=route["source_id"],
                            raw_store=store,
                        )
                        if not revision:
                            denied = bridge.import_source(**args, request=lambda **_: dict(status="blocked"))
                            assert denied["status"] == "storage_blocked"
                        result = bridge.import_source(
                            **args, request=lambda **_: dict(status="issued", assertion_id=str(uuid4()))
                        )
                        assert result["status"] == "ok" and result["eligible"] == 0
                        assert result["replayed"] == revision and result["imported"] == 1 - revision
                    assert starts == finishes and len(set(starts)) == len(starts) == 2
                    assert set(starts) == {row[0] for row in db.execute(
                        "SELECT poll_id FROM editorial_news.source_poll_events WHERE instance_id=%s",
                        (instance,),
                    )}
                    assert db.execute(
                        "SELECT count(*),count(DISTINCT event_id) FROM editorial_news.observations "
                        "WHERE instance_id=%s", (instance,),
                    ).fetchone() == (3, 1)
                    continue
            if not revision:
                from news_poll_worker import _poll_lock
                from news_store import NewsStoreError

                with psycopg.connect(dsn, autocommit=True) as rival:
                    assert _poll_lock(
                        rival, instance_id=instance, source_id=inputs[0]["source_id"], acquire=True
                    )
                    with pytest.raises(NewsStoreError, match="NEWS_INBOX_SOURCE_BUSY"):
                        commit_version(
                            db,
                            version=inputs[0],
                            profile_record=record,
                            activation=activation,
                            activation_fence=lambda: nullcontext(activation),
                            admission=admission,
                            raw_store=store,
                            expected_cursor_revision=0,
                            expected_poll_revision=0,
                        )
            for version in inputs:
                page, result, poll = commit_version(
                    db,
                    version=version,
                    profile_record=record,
                    activation=activation,
                    activation_fence=lambda: nullcontext(activation),
                    admission=admission,
                    raw_store=store,
                    expected_cursor_revision=revision,
                    expected_poll_revision=revision,
                )
                assert page["cursor_revision"] == 1
                assert not result["eligible_for_preparation"]
                if revision:
                    assert poll["replayed"] and not result["persisted"]
                else:
                    assert result["event_id"] == original["event_id"]
            assert db.execute(
                "SELECT count(*), count(DISTINCT event_id), count(DISTINCT canonical_url) "
                "FROM editorial_news.observations WHERE instance_id=%s",
                (instance,),
            ).fetchone() == (3, 1, 3)
            assert db.execute(
                "SELECT count(*) FROM editorial_news.source_poll_events WHERE instance_id=%s",
                (instance,),
            ).fetchone() == (2,)
