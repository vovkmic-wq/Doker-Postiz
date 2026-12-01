"""Recompute a news preparation pin independently from registry, event and Hub records."""

import argparse
from datetime import datetime
import json
from pathlib import Path

import psycopg
from sqlalchemy import text
from sqlalchemy.engine import make_url

from max_postiz_agent.config import Settings, fingerprint
from max_postiz_agent.db import Database, Material, serialize
from news_review_evidence import check_generation_rows, reprints_news_source
from news_preview import preview_news_item
from registry import get_current_profile
from soak_inbox import draft_pin, require_editorial_readiness


def verify_news(control, events, hub_session, settings, *, instance, profile_revision, observation_id, draft_id, epoch, hour):
    record = get_current_profile(control, instance)
    item, evidence = preview_news_item(events, record, profile_revision, observation_id)
    config = record["config"]
    channel = settings.channel("main")
    if (channel["include_topics"] != config["topics"]["include"]
            or channel["exclude_topics"] != config["topics"]["exclude"]):
        raise ValueError("SOAK_NEWS_TOPIC_BINDING_MISMATCH")
    source = next(s for s in config["sources"] if s["source_id"] == evidence["source_id"])
    if item.published_at != epoch + hour * 3600:
        raise ValueError("SOAK_SOURCE_HOUR_MISMATCH")
    pin = draft_pin(hub_session, draft_id, config_id=settings.hash)
    sources = pin["draft"]["source_ids"]
    if len(sources) != 1:
        raise ValueError("SOAK_NEWS_SOURCE_AMBIGUOUS")
    material = hub_session.get(Material, sources[0])
    if material is None or material.story_id != pin["story_id"]:
        raise ValueError("SOAK_DRAFT_MATERIAL_MISMATCH")
    legacy = settings.source(material.source_id)
    native = (material.external_id, material.title, material.text, material.url, material.published_at, material.language)
    if (native != (item.external_id, item.title, item.text, item.url, item.published_at, item.language)
            or material.text_hash != fingerprint(" ".join(item.text.casefold().split()))
            or legacy["endpoint"] != source["url"] or not legacy["enabled"] or "main" not in legacy["channel_ids"]
            or not legacy["rights"]["verified"] or not legacy["rights"]["allow_derivative"] or not legacy["rights"]["allow_storage"]
            or legacy["rights"]["evidence_ref"] != "sha256:" + evidence["license_terms_sha256"]):
        raise ValueError("SOAK_DRAFT_SOURCE_BINDING_MISMATCH")
    if config["pipeline"]["translation"] == "none" and reprints_news_source(pin["draft"]["body"], material.text):
        raise ValueError("SOAK_NEWS_SOURCE_REPRINTED")
    require_editorial_readiness(pin)
    candidate = {key: value for key, value in pin["draft"].items() if key != "checks"}
    check_generation_rows(hub_session, settings, candidate, serialize(material), channel)
    return {"profile":"news","instance_id":instance,"hour":hour,"draft_id":draft_id,
            "draft_revision":pin["draft_revision"], "draft_content_sha256":pin["draft_content_sha256"],
            "material_id":material.id, "story_id":pin["story_id"], "evidence_sha256":evidence["evidence_sha256"],
            "profile_revision":profile_revision, "observation_id":observation_id}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("start","instance","profile-revision","observation-id","draft-id"):
        parser.add_argument("--"+name,required=True)
    for name in ("control-dsn-file","events-dsn-file","hub-dsn-file","settings-root"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--hour",type=int,required=True)
    args=parser.parse_args()
    stamp=datetime.fromisoformat(args.start.replace("Z","+00:00"))
    if stamp.utcoffset() is None or stamp.utcoffset().total_seconds() or stamp.microsecond or not 0<=args.hour<72:
        parser.error("invalid soak window")
    settings = Settings.load(args.settings_root)
    uri = make_url(args.hub_dsn_file.read_text().strip())
    if uri.get_backend_name() != "postgresql" or not (uri.database or "").endswith(("_test","_fixture")):
        parser.error("dedicated Hub fixture required")
    hub = Database(settings, uri.set(drivername="postgresql+psycopg").render_as_string(hide_password=False))
    try:
        with (psycopg.connect(args.control_dsn_file.read_text().strip(),connect_timeout=5) as control,
              psycopg.connect(args.events_dsn_file.read_text().strip(),connect_timeout=5) as events,
              hub.session() as session):
            control.execute("SET TRANSACTION READ ONLY")
            events.execute("SET TRANSACTION READ ONLY")
            session.execute(text("SET TRANSACTION READ ONLY"))
            result = verify_news(control,events,session,settings,instance=args.instance,profile_revision=args.profile_revision,
                                 observation_id=args.observation_id,draft_id=args.draft_id,epoch=int(stamp.timestamp()),hour=args.hour)
        print(json.dumps(result,sort_keys=True))
    finally:
        hub.engine.dispose()


if __name__=="__main__":
    main()
