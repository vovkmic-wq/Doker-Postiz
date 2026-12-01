"""Register fixed synthetic RSS sources in a dedicated E8 pair of databases."""

import json
from pathlib import Path
from uuid import uuid4

import news_store
import registry
from soak_feed import PROFILES, RU_NEWS_TOPIC, SOURCE_ORIGIN, SOURCES, TERMS_SHA256, TOPIC_KEYWORDS


def fixture_config(*, template_dir, instance, profile, source_count=SOURCES, news_russian=False):
    """Build a validated profile config for a synthetic E8 collector run."""
    if profile not in PROFILES or not 1 <= source_count <= SOURCES:
        raise ValueError("SOAK_PROFILE_INVALID")
    if news_russian and profile != "news":
        raise ValueError("SOAK_RU_NEWS_PROFILE_REQUIRED")
    config = json.loads((Path(template_dir) / f"{profile}.json").read_bytes())
    config["instance_id"] = instance
    language = "ru" if news_russian else "en"
    topic = RU_NEWS_TOPIC if news_russian else TOPIC_KEYWORDS[profile]
    config["topics"] = {"include": [topic], "exclude": [], "languages": [language]}
    if news_russian:
        config["pipeline"] = {"translation": "none", "independent_review": "required"}
    config["freshness"]["poll_interval_seconds"] = 60
    if news_russian and source_count == 2:
        config["freshness"]["poll_concurrency"] = 1
    config["sources"] = [{
        "source_id": f"feed-{n:02}", "kind": "rss", "url": f"{SOURCE_ORIGIN}/{profile}/replay/{n:02}",
        "enabled": False, "collector": {"max_items_per_run": 10, "language_hint": language, "full_text": False},
        "rights": {"status": "verified", "basis": "Synthetic E8 input. Fixture use only.",
                   "license_url": SOURCE_ORIGIN + "/terms", "license_terms_sha256": TERMS_SHA256,
                   "evidence_hashes": [TERMS_SHA256], "allowed_uses": ["summary"]},
    } for n in range(source_count)]
    return config


def register(control, events, *, template_dir, instance, profile, source_count=SOURCES, news_russian=False):
    """Provision once on an empty disposable instance. Existing state is preserved."""
    for db in (control, events):
        name = db.execute("SELECT current_database()").fetchone()[0]
        if not name.endswith(("_fixture", "_test")):
            raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    if control.info.dbname == events.info.dbname:
        raise ValueError("SOAK_SEPARATE_DATABASES_REQUIRED")
    registry.initialize(control)
    if registry.get_current_profile(control, instance):
        raise ValueError("SOAK_INSTANCE_ALREADY_EXISTS")
    config = fixture_config(template_dir=template_dir, instance=instance, profile=profile,
                            source_count=source_count, news_russian=news_russian)
    command = registry.apply_profile_command(control, config=config, expected_revision=None,
                                            actor="soak-fixture", command_id=str(uuid4()))
    news_store.initialize(events)
    source_ids = [row["source_id"] for row in config["sources"]]
    registry.set_source_polling_activation(control, instance_id=instance,
                                           expected_profile_revision=command["revision"],
                                           expected_activation_revision=0, state="polling",
                                           source_ids=source_ids,
                                           actor="soak-fixture", command_id=str(uuid4()))
    return command


def main():
    import argparse
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control-dsn-file", type=Path, required=True)
    parser.add_argument("--events-dsn-file", type=Path, required=True)
    parser.add_argument("--template-dir", type=Path, required=True)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--news-russian", action="store_true",
                        help="Use the RU-only NEWS/no-translation fixture configuration")
    args = parser.parse_args()
    with (psycopg.connect(args.control_dsn_file.read_text().strip()) as control,
          psycopg.connect(args.events_dsn_file.read_text().strip()) as events):
        command = register(control, events, template_dir=args.template_dir, instance=args.instance,
                           profile=args.profile, news_russian=args.news_russian)
    print(json.dumps({"instance": args.instance, "revision": command["revision"], "source_count": SOURCES}))


if __name__ == "__main__":
    main()
