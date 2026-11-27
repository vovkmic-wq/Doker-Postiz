"""Prepare one explicitly authorized synthetic news item through the pinned Hub."""
import argparse
from importlib.metadata import version
import json
import sys
from pathlib import Path

from soak_native_prepare import prepare_item, utc_start
from news_preview import preview_news_item
from registry import get_current_profile
from soak_feed import HOURS, PER_SOURCE, SOURCES, SOURCE_ORIGIN, TERMS_SHA256, identity
from soak_inbox import FixtureMAX, FixtureTelegram


def prepare_news(hub, events, control, *, instance, revision, observation_id, expected_evidence, start, hour, journal):
    """A local fixture call authorizes this exact input only. Never send or approve."""
    if (type(hour) is not int or not 0 <= hour < HOURS or version("max-postiz-agent") != "0.15.28"
            or not isinstance(hub.publisher, FixtureMAX) or not isinstance(hub.routes.injected.get("telegram"), FixtureTelegram)
            or hub.settings.channel("main")["publication"]["mode"] != "review"):
        raise ValueError("SOAK_NEWS_ISOLATION_REQUIRED")
    for db in (control, events):
        if not db.info.dbname.endswith(("_test", "_fixture")):
            raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    hub_db = hub.db.engine.url.database
    if (hub.db.engine.dialect.name != "postgresql" or not hub_db.endswith(("_test", "_fixture"))
            or len({hub_db, control.info.dbname, events.info.dbname}) != 3):
        raise ValueError("SOAK_SEPARATE_DATABASES_REQUIRED")
    record = get_current_profile(control, instance)
    item, proof = preview_news_item(events, record, revision, observation_id)
    topics = record["config"]["topics"]
    channel = hub.settings.channel("main")
    if channel["include_topics"] != topics["include"] or channel["exclude_topics"] != topics["exclude"]:
        raise ValueError("SOAK_NEWS_TOPIC_BINDING_MISMATCH")
    source_id = proof["source_id"]
    source = hub.settings.source(source_id)
    binding = next(s for s in record["config"]["sources"] if s["source_id"] == source_id)
    if (item.published_at != start + hour * 3600 or not item.external_id.startswith(f"soak-news-{hour:02}-") or proof["evidence_sha256"] != expected_evidence
            or proof["license_terms_sha256"] != TERMS_SHA256 or source.get("endpoint") != binding["url"]
            or not binding["url"].startswith(SOURCE_ORIGIN + "/news/replay/") or source["channel_ids"] != ["main"]
            or source["rights"]["evidence_ref"] != "sha256:" + TERMS_SHA256):
        raise ValueError("SOAK_NEWS_AUTHORIZATION_MISMATCH")
    result = prepare_item(hub, item=item, source_id=source_id, profile="news", instance=instance,
                        revision=revision, observation_id=observation_id, expected_evidence=expected_evidence,
                        hour=hour, journal=journal)
    if result["state"] == "ready":
        from soak_verify_news import verify_news
        with hub.db.session() as session:
            verified = verify_news(control, events, session, hub.settings, instance=instance,
                                   profile_revision=revision, observation_id=observation_id,
                                   draft_id=result["draft_id"], epoch=start, hour=hour)
        if any(result.get(key) != value for key, value in verified.items()):
            raise ValueError("SOAK_NEWS_PREPARATION_REPLAY_MISMATCH")
    return result


def main():
    import psycopg
    from soak_dispatch import open_fixture_hub

    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "dsn-file", "inbox-dir", "control-dsn-file", "events-dsn-file", "permit-file", "journal"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--hour", type=int, required=True)
    parser.add_argument("--start", type=utc_start, required=True)
    parser.add_argument("--pinned-models", action="store_true",
                        help="Run Qwen/MADLAD/Ministral on the configured private test model services")
    args = parser.parse_args()
    try:
        permit = json.loads(args.permit_file.read_bytes())
        fields = {"scope", "instance", "revision", "start", "hours"}
        source, item = permit.get("source_index", 0), permit.get("item_index", 0)
        if (set(permit) not in (fields, fields | {"source_index", "item_index"})
                or type(source) is not int or not 0 <= source < SOURCES
                or type(item) is not int or not 0 <= item < PER_SOURCE
                or permit["scope"] != "synthetic-news-prepare" or type(permit["hours"]) is not int
                or permit["start"] != args.start or not 0 <= args.hour < permit["hours"] <= HOURS):
            raise ValueError("SOAK_NEWS_PERMIT_INVALID")
        instance, revision = permit["instance"], permit["revision"]
        with psycopg.connect(args.events_dsn_file.read_text().strip()) as events, psycopg.connect(
                args.control_dsn_file.read_text().strip()) as control:
            with events.cursor() as cursor:
                cursor.execute("SELECT observation_id FROM editorial_news.observations WHERE instance_id=%s "
                               "AND source_id=%s AND external_id=%s AND published_at=%s AND gate_accepted "
                               "AND decision='new_event'", (instance, f"feed-{source:02}", identity("news", args.hour, source, item),
                                                            args.start + args.hour * 3600))
                rows = cursor.fetchall()
            if len(rows) != 1:
                raise ValueError("SOAK_NEWS_EXACT_INPUT_REQUIRED")
            ident, = rows[0]
            _, proof = preview_news_item(events, get_current_profile(control, instance), revision, ident)
            from news_model_editor import NewsModelEditor
            with open_fixture_hub(args.root, args.dsn_file, args.inbox_dir, profile="news",
                                  editor_factory=NewsModelEditor if args.pinned_models else None) as (hub, _):
                result = prepare_news(hub, events, control, instance=instance, revision=revision, observation_id=ident,
                                      expected_evidence=proof["evidence_sha256"], start=args.start, hour=args.hour, journal=args.journal)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["state"] == "ready" else 2
    except Exception as exc:
        # The transport, model and database errors may contain sensitive context.
        code = getattr(exc, "code", None)
        if not isinstance(code, str) and isinstance(exc, ValueError) and str(exc).startswith("SOAK_"):
            code = str(exc)
        if not isinstance(code, str) or not code.replace("_", "").isalnum() or not code.isupper() or len(code) > 96:
            code = "SOAK_NEWS_PREPARE_FAILED"
        print(json.dumps({"state": "failed", "code": code}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
