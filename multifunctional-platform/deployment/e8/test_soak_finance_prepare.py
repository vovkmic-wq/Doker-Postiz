"""Exercise the historical finance preparation path with four disposable PostgreSQL databases."""

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import json
import os

import psycopg
import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from finance_batch import batch_digest
from finance_ingest_runner import run
from max_postiz_agent.db import Database, Job
from max_postiz_agent.hub import HubService
from max_postiz_agent.hub_models import Dispatch
from news_store import record_candidate
from soak_feed import SOURCE_ORIGIN, TERMS_SHA256
from soak_finance_prepare import prepare_finance
from soak_hub_setup import create_tree, initialize_hub
from soak_inbox import FixtureMAX, FixtureTelegram, Inbox
from soak_seed import register
from soak_verify_finance import verify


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
    clock = datetime.now(timezone.utc).replace(microsecond=0)
    epoch = int(clock.timestamp())
    old = clock - timedelta(days=2)
    batch_path = tmp_path/"00.json"
    archive = {"publisher":"Synthetic archive","source_id":"feed-00","url":SOURCE_ORIGIN+"/finance/archive",
               "content_sha256":"a"*64,"rights_status":"verified","rights_evidence_sha256":TERMS_SHA256}
    fact = {"fact_id":"historical-a","metric":"official_reference_rate","instrument":"SYNTH-A",
            "unit":"currency_per_unit","currency":"SYN","venue":"fixture","period":old.date().isoformat(),
            "value":"12.50","availability":"historical","market_time":old.isoformat(),"observed_at":old.isoformat(),
            "received_at":old.isoformat(),"source":archive}
    batch = {"version":"finance-fact-batch-v1","instance_id":instance,"checked_at":clock.isoformat(),
             "ttl_seconds":3600,"facts":[fact]}
    batch["batch_sha256"] = batch_digest(batch)
    batch_path.write_text(json.dumps(batch),encoding="utf8")
    assert run(batch_path,dsn=uris["facts"])["counts"]["inserted"] == 1

    hub_uri = make_url(uris["hub"]).set(drivername="postgresql+psycopg").render_as_string(hide_password=False)
    database = Database(settings,hub_uri)
    sinks = {target:Inbox(tmp_path/"inbox"/(target+".sqlite3"),dest,existing=True)
             for target,dest in (("max","-123"),("telegram","-1001234567890"))}
    hub = HubService(settings,database,publisher=FixtureMAX(sinks["max"]),
                     route_publishers={"telegram":FixtureTelegram(sinks["telegram"],settings.root)},bootstrap_targets=False)
    try:
        with (psycopg.connect(uris["control"]) as control, psycopg.connect(uris["events"]) as events,
              psycopg.connect(uris["facts"]) as facts):
            profile_dir = Path(__file__).parents[2]/"profiles/examples"
            profile = register(control,events,template_dir=profile_dir,instance=instance,profile="finance",source_count=1)
            from registry import get_current_profile
            record = get_current_profile(control,instance)
            token = "soak-finance-00-00-0"
            item = {"source_id":"feed-00","external_id":token,"url":SOURCE_ORIGIN+"/materials/"+token,
                    "title":"Регулятор regulator опубликовал новую архивную сводку",
                    "text":"Регулятор представил отдельную архивную сводку для контрольного выпуска.",
                    "language":"en","published_at":epoch}
            assert record_candidate(events,profile=record["config"],candidate=item)["persisted"]
            control.commit()
            events.commit()
            permit = {"scope":"synthetic-finance-prepare","instance":instance,"revision":profile["revision"],
                      "start":epoch,"hours":1,"batch_sha256":{"0":batch["batch_sha256"]}}
            kwargs = dict(start=epoch,hour=0,batch_path=batch_path,journal=tmp_path)
            for patch,code in (({"scope":"synthetic-news-prepare"},"SOAK_FINANCE_PERMIT_INVALID"),
                               ({"batch_sha256":{"0":"0"*64}},"SOAK_FINANCE_AUTHORIZATION_MISMATCH")):
                with pytest.raises(ValueError,match=code):
                    prepare_finance(hub,control,events,facts,permit={**permit,**patch},**kwargs)
            receipt = prepare_finance(hub,control,events,facts,permit=permit,**kwargs)
            assert receipt["state"] == "review_required" and receipt["checks"] == ["EDITOR_REVIEW_REQUIRED"]
            with pytest.raises(ValueError,match="SOAK_FINANCE_CLAIM_REQUIRES_RECONCILIATION"):
                prepare_finance(hub,control,events,facts,permit=permit,**kwargs)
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
            with database.session() as session:
                assert session.scalars(select(Job.state)).all() == ["succeeded"]
                assert session.scalar(select(func.count()).select_from(Dispatch)) == 0
            assert all(inbox.count() == 0 for inbox in sinks.values())
    finally:
        hub.close()

def test_fixture_batch_persists_exact_synthetic_quote(tmp_path, monkeypatch):
    from artifact_store import VolumeAssetStore
    from seed_historical_bulletin import stage_batch

    dsn_file = os.getenv("SOAK_FINANCE_FACTS_DSN_FILE")
    if not dsn_file:
        pytest.skip("dedicated finance facts PostgreSQL required")
    (tmp_path / "facts.dsn").write_bytes(Path(dsn_file).read_bytes())
    instance = "finance-" + uuid4().hex[:10]
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", instance)
    batch_hash = stage_batch(tmp_path, instance, int(datetime.now(timezone.utc).timestamp()))
    batch = json.loads((tmp_path / "batches/00.json").read_bytes())
    raw = json.loads((tmp_path / "batches/source-receipt.json").read_bytes())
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
