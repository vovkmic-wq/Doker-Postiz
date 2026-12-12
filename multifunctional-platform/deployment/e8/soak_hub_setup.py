"""Create a fresh E8 Hub settings tree with the same fixture sources as its collector."""

import argparse
import json
from pathlib import Path
import shutil
import tomllib

from max_postiz_agent.config import Settings, read_topic
from soak_feed import PROFILES, RU_NEWS_TOPIC, SOURCES, SOURCE_ORIGIN, TERMS_SHA256, TOPIC_KEYWORDS

TITLES = {"news": "Новости Санкт-Петербурга", "finance": "Финансы", "recipes": "Рецепты", "trend-media": "Медиатренды"}


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _pin_fixture_article_url_policy_schema(root):
    schema_path = root / "schemas/sources.schema.json"
    schema = json.loads(schema_path.read_bytes())
    schema["$defs"]["source"]["properties"]["article_url_policy"] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["origin", "path_prefixes"],
        "properties": {
            "origin": {"const": SOURCE_ORIGIN},
            "path_prefixes": {"const": ["/materials/"]},
        },
    }
    write_json(schema_path, schema)


def _validated_news_topics(value):
    if (not isinstance(value, dict) or set(value) != {"include", "exclude", "languages"}
            or value.get("languages") != ["ru"]):
        raise ValueError("SOAK_NEWS_TOPICS_INVALID")
    topics = {}
    for key in ("include", "exclude"):
        values = value.get(key)
        if (not isinstance(values, list) or (key == "include" and not values)
                or len(values) > 20
                or any(not isinstance(item, str) or not item.strip() or len(item) > 120
                       or item != item.strip() or any(ord(char) < 32 for char in item)
                       for item in values)
                or len(set(values)) != len(values)):
            raise ValueError("SOAK_NEWS_TOPICS_INVALID")
        topics[key] = list(values)
    topics["languages"] = ["ru"]
    return topics


def check_tree_inputs(source, destination, profile):
    if (profile not in PROFILES or tomllib.loads((source/"pyproject.toml").read_text(encoding="utf-8"))
            ["project"]["version"] != "0.15.28"):
        raise ValueError("SOAK_PIN_INVALID")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise FileNotFoundError(destination.parent)


def create_tree(source, destination, profile, app_path, *, pinned_news_models=False, pinned_news_russian=False,
                pinned_finance_models=False, pinned_recipe_models=False, news_topics=None):
    check_tree_inputs(source, destination, profile)
    if pinned_news_models and profile != "news":
        raise ValueError("SOAK_NEWS_MODEL_PROFILE_REQUIRED")
    if pinned_news_russian and profile != "news":
        raise ValueError("SOAK_NEWS_RUSSIAN_PROFILE_REQUIRED")
    if pinned_news_models and pinned_news_russian:
        raise ValueError("SOAK_NEWS_MODEL_MODE_CONFLICT")
    if news_topics is not None and not pinned_news_russian:
        raise ValueError("SOAK_NEWS_TOPICS_PROFILE_REQUIRED")
    if news_topics is not None:
        news_topics = _validated_news_topics(news_topics)
    if pinned_finance_models and profile != "finance":
        raise ValueError("SOAK_FINANCE_MODEL_PROFILE_REQUIRED")
    if pinned_recipe_models and profile != "recipes":
        raise ValueError("SOAK_RECIPE_MODEL_PROFILE_REQUIRED")
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    for folder in ("schemas","prompts","migrations"):
        shutil.copytree(source/folder, destination/folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    _pin_fixture_article_url_policy_schema(destination)
    if pinned_news_russian:
        prompt = destination / "prompts/EDITOR_AGENT_PROMPT.md"
        evidence_rules = Path(__file__).resolve().parents[2] / "prompts/NEWS_MODEL_EVIDENCE.md"
        prompt.write_bytes(evidence_rules.read_bytes())
    shutil.copyfile(source/"alembic.ini",destination/"alembic.ini")
    config = destination/"config"
    config.mkdir()
    app = json.loads(app_path.read_bytes())
    app.update(topic_path="TOPIC.md", sources_path="config/sources.json", database_url_env="DATABASE_URL",
               require_postgresql=True, state_dir="data/state", media_dir="data/media", logs_dir="data/logs")
    if pinned_news_models or pinned_news_russian or pinned_finance_models or pinned_recipe_models:
        app["opencode"].update(adapter_mode="live", required_version="2.0.17", local_zero_cost=True,
                               generate_transport="session", max_format_repairs=0,
                               local_access_path="data/opencode-runtime/access.json",
                               runtime_dir="data/opencode-runtime",
                               task_timeout_seconds=900 if pinned_news_russian else 600)
    if pinned_news_models or pinned_finance_models or pinned_recipe_models:
        from max_postiz_agent.translation import MADLAD_MODEL
        write_json(config/"translation.json", {"enabled": True, "model": MADLAD_MODEL,
                                               "base_url": "http://madlad:18099"})
    write_json(config/"app.json", app)
    shutil.copyfile(source/"config/image_sources.example.json",config/"image_sources.example.json")
    topic = read_topic(source)
    main = next(row for row in topic["channels"] if row["id"] == "main")
    title = TITLES[profile]
    keyword = RU_NEWS_TOPIC if pinned_news_russian else TOPIC_KEYWORDS[profile]
    include_topics = news_topics["include"] if news_topics is not None else [keyword]
    exclude_topics = news_topics["exclude"] if news_topics is not None else []
    main.update(enabled=True, name=title, theme=title, audience="Читатели тестовой редакции",
                include_topics=include_topics, exclude_topics=exclude_topics, content_pillars=[title])
    main["publication"].update(mode="review", max_posts_per_day=24, min_gap_minutes=60)
    if pinned_news_russian:
        main["publication"]["max_chars"] = 360
    topic["channels"] = [main]
    (destination/"TOPIC.md").write_text("<!-- TOPIC_CONFIG_BEGIN -->\n```json\n" +
                                      json.dumps(topic, ensure_ascii=False) +
                                      "\n```\n<!-- TOPIC_CONFIG_END -->", encoding="utf-8")
    sources = json.loads((source/"config/sources.example.json").read_bytes())
    prototype = next(r for r in sources["sources"] if r["type"] == "rss")
    sources["sources"] = []
    language = "ru" if pinned_news_russian else "en"
    for n in range(SOURCES):
        endpoint = f"{SOURCE_ORIGIN}/{profile}/replay/{n:02}"
        row = {**prototype, "id":f"feed-{n:02}", "enabled": True, "channel_ids":["main"],
               "name":f"E8 {profile} {n:02}", "endpoint":endpoint, "language_hint":language,
               "article_url_policy":{"origin":SOURCE_ORIGIN,"path_prefixes":["/materials/"]},
               "trust":"primary", "interval_seconds":60, "max_items_per_run":10,
               "rights":{**prototype["rights"], "verified":True, "basis":"permission",
                         "evidence_ref":"sha256:"+TERMS_SHA256, "allow_storage":True,
                         "allow_derivative":True, "allow_full_repost":False, "allow_media":False}}
        sources["sources"].append(row)
    write_json(config/"sources.json", sources)
    write_json(config/"publishing.json", {"schema_version":"1.0","postiz":{},"tasks":[],"targets":[
        {"id":name, "profile_id":"main", "platform":name, "route":route, "enabled":True,
         "destination":dest, "options":{"max_chars":3500, "adapter_mode":"fake"}}
        for name,route,dest in [("max","max_api","-123"),("telegram","telegram_api","-1001234567890")]]})
    return Settings.load(destination)


def initialize_hub(settings, dsn_file, inbox_dir):
    from psycopg import connect
    from sqlalchemy.engine import make_url
    from max_postiz_agent.db import Database
    from max_postiz_agent.hub import HubService
    from soak_inbox import FixtureMAX, FixtureTelegram, Inbox

    dsn = dsn_file.read_text().strip()
    with connect(dsn,connect_timeout=5) as db:
        if (not db.info.dbname.endswith(("_test","_fixture"))
                or db.execute("SELECT count(*) FROM pg_catalog.pg_tables WHERE schemaname='public'").fetchone()[0]):
            raise ValueError("SOAK_FRESH_DATABASE_REQUIRED")
        parsed = make_url(dsn).set(drivername="postgresql+psycopg")
    database = Database(settings, parsed.render_as_string(hide_password=False))
    database.initialize()
    inbox_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
    max_sink = Inbox(inbox_dir/"max.sqlite3","-123")
    tg_sink = Inbox(inbox_dir/"telegram.sqlite3","-1001234567890")
    hub = HubService(settings, database, publisher=FixtureMAX(max_sink),
                     route_publishers={"telegram": FixtureTelegram(tg_sink,settings.root)})
    try:
        hub.activate()
        for route in ("max","telegram"):
            hub.pause_target(route,False)
    finally:
        hub.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--profile", required=True, choices=PROFILES)
    parser.add_argument("--dsn-file", required=True, type=Path)
    parser.add_argument("--inbox-dir", required=True, type=Path)
    parser.add_argument("--pinned-news-models", action="store_true")
    parser.add_argument("--pinned-finance-models", action="store_true")
    parser.add_argument("--pinned-recipe-models", action="store_true")
    args=parser.parse_args()
    settings=create_tree(args.source,args.root,args.profile,args.app, pinned_news_models=args.pinned_news_models,
                         pinned_finance_models=args.pinned_finance_models,pinned_recipe_models=args.pinned_recipe_models)
    initialize_hub(settings,args.dsn_file,args.inbox_dir)
    print(json.dumps({"profile":args.profile,"hub_config_hash":settings.hash,
                      "sources":SOURCES,"channel":"main","synthetic_targets":["max","telegram"]}))


if __name__ == "__main__":
    main()
