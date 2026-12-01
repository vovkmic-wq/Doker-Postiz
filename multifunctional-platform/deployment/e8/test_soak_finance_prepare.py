"""Exercise the historical finance preparation path with four disposable PostgreSQL databases."""

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
from types import SimpleNamespace
from uuid import uuid4
import json
import os

import psycopg
from psycopg.conninfo import make_conninfo
import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from finance_store import initialize as initialize_finance
from finance_store import provision_runtime_roles, reader_role, writer_role
from max_postiz_agent.db import Database, Job
from max_postiz_agent.hub import HubService
from max_postiz_agent.hub_models import Dispatch
from news_store import NewsStoreError, read_event_digest, record_candidate
from news_store import commit_source_poll_outcome
from soak_feed import SOURCE_ORIGIN, TERMS, identity, item_fields, render_feed
from soak_finance_prepare import prepare_finance
from soak_finance_projection import bulletin, project
from soak_hub_setup import create_tree, initialize_hub
from soak_inbox import FixtureMAX, FixtureTelegram, Inbox
from soak_seed import register
from soak_verify_finance import verify


def _configure_finance_fixture(root, admin_dsn, instance, monkeypatch):
    url = make_url(admin_dsn)
    assert url.host in {"127.0.0.1", "localhost", "::1"}
    assert (url.database or "").endswith(("_fixture", "_test"))
    writer, reader = writer_role(instance), reader_role(instance)
    write_password, read_password = secrets.token_hex(24), secrets.token_hex(24)
    with psycopg.connect(admin_dsn) as admin:
        for role, password in ((writer, write_password), (reader, read_password)):
            admin.execute(psycopg.sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                psycopg.sql.Identifier(role), psycopg.sql.Literal(password),
            ))
        initialize_finance(admin, instance_id=instance)
        provision_runtime_roles(admin, instance_id=instance)
    target = root / "facts.dsn"
    target.write_text(url.set(username=writer, password=write_password).render_as_string(hide_password=False))
    target.chmod(0o600)
    from seed_news_storage_admission import seed

    admission = root / "storage-admission"
    admission.mkdir(mode=0o700)
    seed(admission, instance, profile="finance")
    monkeypatch.setenv("EDITORIAL_STORAGE_ADMISSION_MODE", "synthetic_test")
    monkeypatch.setenv("EDITORIAL_STORAGE_ADMISSION_INPUT_DIR", str(admission))
    monkeypatch.setenv("E8_SYNTHETIC_TRANSPORT", "1")
    from finance_source_policy import policy_sha256
    from seed_historical_bulletin import planned_source_policy

    monkeypatch.setenv("EDITORIAL_FINANCE_SOURCE_POLICY_FILE", str(root / "finance-source-policy.json"))
    monkeypatch.setenv("EDITORIAL_FINANCE_SOURCE_POLICY_SHA256", policy_sha256(planned_source_policy(instance)))
    return url.set(username=reader, password=read_password).render_as_string(hide_password=False)


def test_finance_bulletin_contains_only_source_link_and_permitted_summary():
    event = {"title": "Synthetic finance event", "url": "https://example.invalid/item/1"}
    preview = {"body": "Historical summary: value 12 USD."}

    rendered = bulletin(event, preview)

    assert rendered == event["title"] + "\n" + event["url"] + "\n\n" + preview["body"]
    assert "full source text" not in rendered


def test_finance_source_preview_requires_explicit_finance_scope():
    from news_preview import preview_news_item

    class CursorReached(Exception):
        pass

    class Events:
        def cursor(self):
            raise CursorReached

    record = {"revision": "r1", "config": {"instance_id": "e3-finance", "profile": "finance"}}
    with pytest.raises(CursorReached):
        preview_news_item(Events(), record, "r1", "observation", expected_profile="finance")
    with pytest.raises(NewsStoreError, match="NEWS_PREVIEW_PROFILE_INVALID"):
        preview_news_item(Events(), record, "r1", "observation")


def _record_polled_finance_event(control, control_dsn, events, profile_record,
                                 instance, epoch, raw_root):
    """Persist one synthetic source item, exact raw pages, and successful poll together."""
    from artifact_raw_adapter import C05RawAssetAdapter
    from artifact_store import VolumeAssetStore
    from registry import (begin_source_poll_lease, finish_source_poll_lease,
                          get_source_polling_activation, poll_worker_role_name,
                          provision_instance_poll_worker_role)
    from source_observation import build_source_observation
    import hashlib

    profile = profile_record["config"]
    external = identity("finance", 0, 0, 0)
    title, body = item_fields("finance", external, 0, 0)
    source = profile["sources"][0]
    source_url = SOURCE_ORIGIN + "/materials/" + external
    candidate = {"source_id":source["source_id"], "external_id":external, "url":source_url,
                 "title":title, "text":body, "language":"en", "published_at":epoch}
    adapter = C05RawAssetAdapter(VolumeAssetStore(raw_root / instance),
                                 principal={"subject":instance, "write_scopes":["source"]})
    fetched = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    rights = source["rights"]
    pages = []
    raw_feed = render_feed("finance", 0, epoch, 0)
    assert body.encode() in raw_feed
    for url, content in ((source["url"], raw_feed),
                         (rights["license_url"], TERMS)):
        digest = hashlib.sha256(content).hexdigest()
        receipt = adapter.put(content, expected_sha256=digest)
        observation = build_source_observation(
            instance_id=instance, source_id=source["source_id"], cursor=None, url=url,
            fetched_at=fetched, raw_sha256=digest, parser_version="finance-fixture-v1",
            rights={"status":rights["status"], "basis":rights["basis"],
                    "evidence_hashes":rights["evidence_hashes"], "license_url":rights["license_url"]},
            completeness="complete", published_at=fetched,
        )
        pages.append({"observation":observation, "receipt":receipt})
    activation = get_source_polling_activation(control, instance)
    assert activation is not None and activation["profile_revision"] == profile_record["revision"]
    poll_id = str(uuid4())
    password = secrets.token_urlsafe(48)
    role_name = poll_worker_role_name(instance)
    provision_instance_poll_worker_role(control, instance_id=instance, password=password)
    control.commit()
    poll_dsn = make_conninfo(control_dsn, user=role_name, password=password)
    with psycopg.connect(poll_dsn) as poll_control:
        lease = begin_source_poll_lease(
            poll_control, instance_id=instance, activation=activation,
            source_id=source["source_id"], poll_id=poll_id,
        )
        assert lease["status"] == "leased"
    with events.transaction():
        result = record_candidate(events, profile=profile, candidate=candidate)
        assert result["persisted"] and result["decision"] == "new_event"
        state = {"consecutive_failures":0, "last_attempt_at":float(epoch),
                 "last_success_at":float(epoch), "next_poll_at":float(epoch + 60),
                 "last_error_code":None, "last_outcome":"success"}
        commit_source_poll_outcome(events, profile=profile, source_id=source["source_id"],
                                   poll_id=poll_id, state=state, expected_revision=0,
                                   activation_revision=activation["activation_revision"],
                                   profile_revision=activation["profile_revision"], raw_pages=pages)
    # register() may have opened an outer transaction on this shared connection;
    # confirm the event is durable before marking its control lease complete.
    events.commit()
    stored = events.execute(
        "SELECT activation_revision,profile_revision,outcome FROM "
        "editorial_news.source_poll_events WHERE instance_id=%s AND source_id=%s AND poll_id=%s",
        (instance, source["source_id"], poll_id),
    ).fetchone()
    if stored != (activation["activation_revision"], activation["profile_revision"], "success"):
        raise ValueError("SOAK_FINANCE_POLL_OUTCOME_READBACK_MISMATCH")
    events.commit()
    with psycopg.connect(poll_dsn) as poll_control:
        finish_source_poll_lease(
            poll_control, instance_id=instance, poll_id=poll_id, outcome="success",
        )
    return result


def test_archival_batch_is_claimed_once_and_real_review_is_preserved(tmp_path, monkeypatch):
    paths = {role: os.environ.get("SOAK_FINANCE_" + role.upper() + "_DSN_FILE")
             for role in ("control","events","facts","hub")}
    source_root = os.environ.get("SOAK_PINNED_SOURCE_DIR")
    if not all(paths.values()) or not source_root:
        pytest.skip("requires four disposable PostgreSQL databases and the 0.15.28 source")
    files = {role:Path(path) for role,path in paths.items()}
    uris = {role:path.read_text().strip() for role,path in files.items()}
    names = {role:make_url(uri).database for role,uri in uris.items()}
    assert len(set(names.values())) == 4 and all(name.endswith(("_fixture","_test")) for name in names.values())
    source = Path(source_root)
    settings = create_tree(source,tmp_path/"settings","finance",source/"config/app.example.json")
    live = create_tree(source,tmp_path/"model-settings","finance",source/"config/app.example.json",pinned_finance_models=True)
    assert live.app["opencode"]["adapter_mode"] == "live" and live.app["opencode"]["max_format_repairs"] == 0
    assert json.loads((live.root/"config/translation.json").read_bytes())["base_url"] == "http://madlad:18099"
    initialize_hub(settings,files["hub"],tmp_path/"inbox")
    instance = "finance-" + uuid4().hex[:10]
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID",instance)
    clock = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(seconds=30)
    epoch = int(clock.timestamp())
    from seed_historical_bulletin import stage_batch
    facts_reader = _configure_finance_fixture(tmp_path, uris["facts"], instance, monkeypatch)
    facts_reader_file = tmp_path / "facts-reader.dsn"
    facts_reader_file.write_text(facts_reader, encoding="utf-8")
    facts_reader_file.chmod(0o600)
    files["facts"] = facts_reader_file
    stage_batch(tmp_path, instance, epoch)
    batch_path = tmp_path / "batches/00.json"
    batch = json.loads(batch_path.read_bytes())
    hub_uri = make_url(uris["hub"]).set(drivername="postgresql+psycopg").render_as_string(hide_password=False)
    database = Database(settings,hub_uri)
    sinks = {target:Inbox(tmp_path/"inbox"/(target+".sqlite3"),dest,existing=True)
             for target,dest in (("max","-123"),("telegram","-1001234567890"))}
    hub = HubService(settings,database,publisher=FixtureMAX(sinks["max"]),
                     route_publishers={"telegram":FixtureTelegram(sinks["telegram"],settings.root)},bootstrap_targets=False)
    try:
        with (psycopg.connect(uris["control"]) as control, psycopg.connect(uris["events"]) as events,
              psycopg.connect(facts_reader) as facts):
            profile_dir = Path(__file__).parents[2]/"profiles/examples"
            profile = register(control,events,template_dir=profile_dir,instance=instance,profile="finance",source_count=1)
            from registry import get_current_profile
            record = get_current_profile(control,instance)
            external_id = identity("finance", 0, 0, 0)
            title, text = item_fields("finance", external_id, 0, 0)
            item = {"source_id":"feed-00","external_id":external_id,"url":SOURCE_ORIGIN+"/materials/"+external_id,
                    "title":title, "text":text,
                    "language":"en","published_at":epoch}
            _record_polled_finance_event(
                control, uris["control"], events, record, instance, epoch, tmp_path,
            )
            observed = events.execute(
                "SELECT observation_id FROM editorial_news.observations WHERE instance_id=%s AND external_id=%s",
                (instance, external_id),
            ).fetchone()[0]
            event, source, body, source_proof, _ = project(
                record, events, facts, batch_path=batch_path, instance=instance,
                observation_id=observed, epoch=epoch,
            )
            original = source_proof["source_message"]
            assert "body" not in original and original["body_sha256"]
            assert "Исходное сообщение:" not in body
            assert original["provenance"]["poll_id"]
            assert original["provenance"]["current_rights"]["status"] == "verified"
            assert original["provenance"]["current_rights"]["allowed_uses"] == ["summary"]
            assert original["provenance"]["body_sha256"]
            assert source["source_id"] == event["source_id"] == original["provenance"]["source_id"]
            permit = {"scope":"synthetic-finance-prepare","instance":instance,"revision":profile["revision"],
                      "start":epoch,"hours":1,"batch_sha256":{"0":batch["batch_sha256"]}}
            kwargs = dict(start=epoch,hour=0,batch_path=batch_path,journal=tmp_path)
            for patch,code in (({"scope":"synthetic-news-prepare"},"SOAK_FINANCE_PERMIT_INVALID"),
                               ({"batch_sha256":{"0":"0"*64}},"SOAK_FINANCE_AUTHORIZATION_MISMATCH")):
                with pytest.raises(ValueError,match=code):
                    prepare_finance(hub,control,events,facts,permit={**permit,**patch},**kwargs)
            native_model_task = hub.model_task

            def synthetic_translation(task_type, channel_id, context):
                if task_type == "translate":
                    from max_postiz_agent.editorial import numbers
                    source_text = context["materials"][0]["text"]
                    preserved = " ".join(sorted(numbers(source_text)))
                    return {"text":"Регулятор опубликовал архивную сводку для контрольного выпуска. " + preserved}
                return native_model_task(task_type, channel_id, context)

            with monkeypatch.context() as patch:
                patch.setattr(hub, "model_task", synthetic_translation)
                receipt = prepare_finance(hub,control,events,facts,permit=permit,**kwargs)
            assert receipt["state"] == "review_required" and "EDITOR_REVIEW_REQUIRED" in receipt["checks"]
            with pytest.raises(ValueError,match="SOAK_FINANCE_CLAIM_REQUIRES_RECONCILIATION"):
                prepare_finance(hub,control,events,facts,permit=permit,**kwargs)
            # Independent source arrivals during inference may push a valid pin off the UI list.
            for i in range(21):
                token = uuid4().hex
                newer = {**item, "external_id": token, "url": SOURCE_ORIGIN + "/materials/" + token,
                         "title": "regulator " + token, "text": "regulator " + token,
                         "published_at": epoch + i + 1}
                assert record_candidate(events, profile=record["config"], candidate=newer)["persisted"]
            events.commit()
            pin = receipt["observation_id"]
            recent = read_event_digest(events, record)["events"]
            assert len(recent) == 20 and pin not in {row["observation_id"] for row in recent}
            assert [row["observation_id"] for row in read_event_digest(events, record, observation_id=pin)["events"]] == [pin]
            args = SimpleNamespace(**{role+"_dsn_file":path for role,path in files.items()},settings_root=settings.root,
                start=clock.isoformat(),hour=0,instance=instance,profile_revision=profile["revision"],batch_file=batch_path,
                draft_id=receipt["draft_id"],observation_id=receipt["observation_id"])
            with pytest.raises(ValueError,match="SOAK_EDITORIAL_REVIEW_REQUIRED"):
                verify(args)
            # Even a positive readiness flag from the Hub cannot replace native model receipts.
            import soak_profile_evidence
            original_pin = soak_profile_evidence.draft_pin

            def unproven_pin(*positional, **keywords):
                value = original_pin(*positional, **keywords)
                return {**value, "draft":{**value["draft"], "decision":"accept", "checks":[]}}

            with monkeypatch.context() as patch:
                patch.setattr(soak_profile_evidence, "draft_pin", unproven_pin)
                with pytest.raises(ValueError, match="NEWS_MODEL_GENERATION_MISSING"):
                    verify(args)
            args.observation_id = "wrong-observation"
            with pytest.raises(ValueError,match="SOAK_FINANCE_PREVIEW_INCOMPLETE"):
                verify(args)
            correction = {**item, "updated_at":epoch + 25,
                          "text":"The regulator clarified the historical directory entry 0."}
            changed = record_candidate(events, profile=record["config"], candidate=correction)
            assert changed["decision"] == "possible_update"
            events.commit()
            assert not read_event_digest(events, record, observation_id=pin)["events"]
            with database.session() as session:
                assert session.scalars(select(Job.state)).all() == ["succeeded"]
                assert session.scalar(select(func.count()).select_from(Dispatch)) == 0
            assert all(inbox.count() == 0 for inbox in sinks.values())
    finally:
        hub.close()

def test_fixture_batch_persists_exact_synthetic_quote(tmp_path, monkeypatch):
    from artifact_store import VolumeAssetStore
    from seed_historical_bulletin import stage_batch

    dsn_file = os.getenv("SOAK_FINANCE_BATCH_FACTS_DSN_FILE") or os.getenv("SOAK_FINANCE_FACTS_DSN_FILE")
    if not dsn_file:
        pytest.skip("dedicated finance facts PostgreSQL required")
    instance = "finance-" + uuid4().hex[:10]
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", instance)
    _configure_finance_fixture(tmp_path, Path(dsn_file).read_text().strip(), instance, monkeypatch)
    epoch = int(datetime.now(timezone.utc).timestamp())
    batch_hash = stage_batch(tmp_path, instance, epoch)
    assert stage_batch(tmp_path, instance, epoch) == batch_hash
    batch = json.loads((tmp_path / "batches/00.json").read_bytes())
    source_receipt = tmp_path / "batches" / ("source-" + batch["facts"][0]["source"]["content_sha256"] + ".json")
    raw = json.loads(source_receipt.read_bytes())
    fact, = batch["facts"]
    assert batch["batch_sha256"] == batch_hash
    assert fact["source"]["content_sha256"] == raw["sha256"]
    store = VolumeAssetStore(tmp_path / instance)
    ref = {key: raw[key] for key in ("asset_id","revision","sha256")}
    principal = {"subject":instance, "read_scopes":["source"]}
    response = store.read_chunk(principal, {"asset": ref, "offset":0, "max_bytes":raw["size_bytes"]})
    quote = json.loads(base64.b64decode(response["data_base64"], validate=True))
    assert quote == {key:fact[key] for key in quote}
    assert quote["value"] == "12.50" and fact["availability"] == "historical"

    from finance_ingest_runner import load_staged_batch
    from soak_finance_projection import verify_source_quotes

    path = tmp_path / "batches/00.json"
    checked = load_staged_batch(path, instance)
    verify_source_quotes(path, checked)
    altered = {**checked["facts"][0], "value": "125"}
    with pytest.raises(ValueError, match="SOAK_FINANCE_SOURCE_QUOTE_MISMATCH"):
        verify_source_quotes(path, {**checked, "facts": [altered]})
    source_receipt.write_text(json.dumps({**raw, "receipt_id": "wrong"}))
    with pytest.raises(ValueError, match="SOAK_FINANCE_SOURCE_RECEIPT_MISMATCH"):
        verify_source_quotes(path, checked)


def test_planning_72_finance_inputs_records_no_future_acceptance(tmp_path):
    from seed_historical_bulletin import planned_batch, stage_batch
    epoch = int(datetime.now(timezone.utc).timestamp())
    inputs = [planned_batch("finance-fixture", epoch, hour)[1] for hour in range(72)]
    assert len({batch["batch_sha256"] for batch in inputs}) == 72
    assert len({batch["facts"][0]["source"]["content_sha256"] for batch in inputs}) == 72
    with pytest.raises(ValueError, match="SOAK_FINANCE_HOUR_NOT_CURRENT"):
        stage_batch(tmp_path, "finance-fixture", epoch, 1)
    assert not list(tmp_path.iterdir())


def test_finance_hour_writer_requires_the_permitted_batch(tmp_path):
    from seed_historical_bulletin import stage_permitted_hour
    epoch = int(datetime.now(timezone.utc).timestamp())
    instance = "finance-fixture"
    permit = {"scope": "synthetic-finance-prepare", "instance": instance, "start": epoch,
              "hours": 72, "batch_sha256": {"0": "0" * 64}}
    (tmp_path / "permit.json").write_text(json.dumps(permit))
    with pytest.raises(ValueError, match="SOAK_FINANCE_AUTHORIZATION_MISMATCH"):
        stage_permitted_hour(tmp_path, instance, epoch, 0)
    assert not (tmp_path / "batches").exists()
