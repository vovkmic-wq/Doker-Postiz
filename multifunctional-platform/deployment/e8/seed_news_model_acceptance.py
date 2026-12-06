"""Initialize an isolated native editor with synthetic sources and a profile-scoped permit."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_hex
import time
from uuid import uuid4

import psycopg
from psycopg.conninfo import make_conninfo
from sqlalchemy.engine import make_url

from max_postiz_agent.config import Settings
from rehearse_soak_collectors import poll_one
from registry import get_current_profile, provision_instance_metrics_role
from check_news_reviewer import review_response_format
from soak_backlog import DATABASE_IDENTITY_SQL, database_scope
from soak_feed import HOURS, RU_MIRROR_CASE, RU_REJECTION_CASES, identity
from soak_hub_setup import check_tree_inputs, create_tree, initialize_hub


def _write_json_secret(directory, filename, payload):
    """Create one private, non-overwritable JSON input for Compose secrets."""
    path = directory / filename
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, sort_keys=True, ensure_ascii=False,
                  separators=(",", ":"), allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(0o600)
    return path


def _write_fixture_hub_dsn(settings, state):
    """Persist the already-scoped disposable Hub URL for fixture read-back."""
    env_name = settings.app.get("database_url_env")
    if not isinstance(env_name, str) or not env_name.isidentifier():
        raise ValueError("SOAK_HUB_DATABASE_ENV_INVALID")
    value = os.environ.get(env_name)
    try:
        uri = make_url(value or "")
    except Exception:
        raise ValueError("SOAK_HUB_DATABASE_URL_INVALID") from None
    loopback = uri.host in {"localhost", "127.0.0.1", "::1"}
    if (os.environ.get("E8_SYNTHETIC_TRANSPORT") != "1"
            or uri.get_backend_name() != "postgresql" or not uri.database
            or not uri.database.endswith(("_fixture", "_test")) or not uri.host
            or (loopback and os.environ.get("E8_DATABASE_LOOPBACK_FIXTURE") != "1")):
        raise ValueError("SOAK_HUB_DATABASE_NOT_DISPOSABLE_OR_NOT_CONTAINER_REACHABLE")
    path = state / "hub.dsn"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(uri.set(drivername="postgresql").render_as_string(hide_password=False))
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(0o600)
    return path


def _verified_ru_news_topics(pair, instance):
    """Read the exact synthetic RU profile before its Hub config is initialized."""
    control_dsn = Path(pair["control_dsn_file"]).read_text(encoding="utf-8").strip()
    with psycopg.connect(control_dsn) as control:
        current = get_current_profile(control, instance)
    if not isinstance(current, dict) or not isinstance(current.get("config"), dict):
        raise ValueError("SOAK_RU_NEWS_PROFILE_MISSING")
    config = current["config"]
    pipeline = config.get("pipeline")
    if (config.get("instance_id") != instance or config.get("profile") != "news"
            or config.get("state") != "paused"
            or not isinstance(pipeline, dict) or pipeline.get("translation") != "none"):
        raise ValueError("SOAK_RU_NEWS_PROFILE_INVALID")
    topics = config.get("topics")
    if (not isinstance(topics, dict) or topics.get("languages") != ["ru"]
            or not isinstance(current.get("revision"), str) or not current["revision"]):
        raise ValueError("SOAK_RU_NEWS_PROFILE_INVALID")
    return {key: topics.get(key) for key in ("include", "exclude", "languages")}, current["revision"]


def _initialize_russian_hub(source, state, settings_root, pair, instance):
    """Bind Hub topics from the registered synthetic profile before DB initialization."""
    topics, revision = _verified_ru_news_topics(pair, instance)
    settings = create_tree(source, settings_root, "news", source / "config/app.example.json",
                           pinned_news_russian=True, news_topics=topics)
    hub_dsn = _write_fixture_hub_dsn(settings, state)
    initialize_hub(settings, hub_dsn, state / "inboxes")
    return settings, hub_dsn, revision


def seed(source, state, settings_root, profile="news", hours=1, news_russian=False,
         gateway_token_file=None):
    if profile not in {"news", "finance"}:
        raise ValueError("SOAK_MODEL_FIXTURE_PROFILE_INVALID")
    if news_russian and profile != "news":
        raise ValueError("SOAK_NEWS_RUSSIAN_PROFILE_REQUIRED")
    if not 1 <= hours <= HOURS or (profile != "finance" and hours != 1):
        raise ValueError("SOAK_MODEL_FIXTURE_HOURS_INVALID")
    epoch = int(time.time())
    pair = {role + "_dsn_file": state / (role + ".dsn") for role in ("control", "events")}
    ru_profile_revision = None
    if news_russian:
        check_tree_inputs(source, settings_root, profile)
        # The registry profile is created by the synthetic poll setup. Read its
        # immutable topic config before the Hub settings hash is initialized.
        report = poll_one(profile, pair, epoch, 2, uuid4().hex[:8], state,
                          news_russian=True, russian_worker_fixture=True)
    else:
        # Preserve the established setup order and defaults for non-RU callers.
        settings = create_tree(source, settings_root, profile, source / "config/app.example.json",
                               pinned_news_models=profile == "news",
                               pinned_finance_models=profile == "finance")
        hub_dsn = _write_fixture_hub_dsn(settings, state)
        initialize_hub(settings, hub_dsn, state / "inboxes")
        report = poll_one(profile, pair, epoch, 2, uuid4().hex[:8], state)
    expected_unique = 4 if news_russian else 20
    if (report["successful_polls"] != 2 or report["ingestion"]["detected_items"] != expected_unique
            or (news_russian and (report["ingestion"]["duplicate_rows"] != 1
                                  or report["ingestion"]["unexpected_rows"] != 0))):
        raise ValueError("NEWS_FIXTURE_INGESTION_INCOMPLETE")
    instance = report["instance"]
    hub_scope = None
    if news_russian:
        settings, hub_dsn, ru_profile_revision = _initialize_russian_hub(
            source, state, settings_root, pair, instance,
        )
        from news_prepare_hub_role import provision_hub_prepare_role

        hub_uri = make_url(hub_dsn.read_text(encoding="utf-8").strip())
        password = token_hex(32)
        with psycopg.connect(hub_dsn.read_text(encoding="utf-8").strip()) as hub:
            hub_scope = database_scope(hub.execute(DATABASE_IDENTITY_SQL).fetchone())
            role = provision_hub_prepare_role(hub, instance_id=instance, password=password)
        with (state / "hub-prepare.dsn").open("x", encoding="utf-8") as stream:
            stream.write(hub_uri.set(username=role, password=password).render_as_string(hide_password=False))
            stream.flush()
            os.fsync(stream.fileno())
        (state / "hub-prepare.dsn").chmod(0o600)
    control_dsn = pair["control_dsn_file"].read_text().strip()
    with psycopg.connect(control_dsn) as control:
        if news_russian:
            password = token_hex(32)
            role = provision_instance_metrics_role(
                control, instance_id=instance, password=password, require_new=True,
            )
            path = state / "control-reader.dsn"
            with path.open("x", encoding="utf-8") as stream:
                stream.write(make_conninfo(control_dsn, user=role, password=password))
                stream.flush()
                os.fsync(stream.fileno())
            path.chmod(0o600)
        revision = ru_profile_revision or get_current_profile(control, instance)["revision"]
    rejected_cases = []
    duplicate_cases = []
    finance_scope = {}
    if news_russian:
        with psycopg.connect(pair["events_dsn_file"].read_text().strip()) as events:
            with events.cursor() as cursor:
                for item_index, reason_code in RU_REJECTION_CASES.items():
                    cursor.execute(
                        "SELECT observation_id, gate_accepted, gate_reason_codes "
                        "FROM editorial_news.observations WHERE instance_id=%s AND source_id=%s "
                        "AND external_id=%s",
                        (instance, "feed-01", identity("news", 0, 1, item_index)),
                    )
                    rows = cursor.fetchall()
                    if (len(rows) != 1 or rows[0][1] is not False
                            or reason_code not in rows[0][2]):
                        raise ValueError("NEWS_RU_REJECTION_FIXTURE_INVALID")
                    rejected_cases.append({"item_index": item_index,
                                           "observation_id": rows[0][0],
                                           "reason_code": reason_code})
                primary_id = identity("news", 0, 0, 0)
                mirror_id = identity("news", 0, 1, 0)
                cursor.execute(
                    "SELECT observation_id, source_id, canonical_url, text_hash, event_id, published_at, "
                    "decision, gate_accepted, reason_codes FROM editorial_news.observations "
                    "WHERE instance_id=%s AND external_id=ANY(%s)",
                    (instance, [primary_id, mirror_id]),
                )
                rows = {row[1]: row for row in cursor.fetchall()}
                primary, mirror = rows.get("feed-00"), rows.get("feed-01")
                if (len(rows) != 2 or primary is None or mirror is None
                        or primary[0] == mirror[0] or primary[2] != mirror[2]
                        or primary[3] != mirror[3] or primary[4] is None or primary[4] != mirror[4]
                        or primary[5] != epoch or mirror[5] != epoch - 60
                        or primary[6] != "new_event" or mirror[6] != "duplicate"
                        or primary[7] is not True or mirror[7] is not True
                        or RU_MIRROR_CASE["reason_code"] not in mirror[8]):
                    raise ValueError("NEWS_RU_MIRROR_FIXTURE_INVALID")
                duplicate_cases.append({"observation_id": mirror[0], "primary_observation_id": primary[0],
                                        "source_index": RU_MIRROR_CASE["source_index"],
                                        "item_index": RU_MIRROR_CASE["item_index"],
                                        "reason_code": RU_MIRROR_CASE["reason_code"]})
    permit = {"scope": f"synthetic-{profile}-prepare", "instance": instance, "revision": revision,
              "hours": hours, "start": epoch}
    if profile == "news":
        permit.update(source_index=0, item_index=0)
        if news_russian:
            permit["hub_database_scope"] = hub_scope
            permit["russian_rejections"] = rejected_cases
            permit["russian_duplicates"] = duplicate_cases
    else:
        from finance_source_policy import policy_sha256
        from seed_historical_bulletin import (
            planned_batch, planned_source_policy, provision_fixture_facts, stage_batch,
        )
        from unittest.mock import patch

        admin_endpoint = state / "facts-admin.dsn"
        provision_fixture_facts(state, instance, admin_endpoint.read_text(encoding="utf-8").strip())
        admin_endpoint.unlink()
        finance_scope["finance_source_policy_sha256"] = policy_sha256(planned_source_policy(instance))
        permit["batch_sha256"] = {str(hour): planned_batch(instance, epoch, hour)[1]["batch_sha256"]
                                  for hour in range(hours)}
        with patch.dict(os.environ, {"EDITORIAL_INSTANCE_ID": instance}):
            if stage_batch(state, instance, epoch) != permit["batch_sha256"]["0"]:
                raise ValueError("SOAK_FINANCE_AUTHORIZATION_MISMATCH")
    with (state / "permit.json").open("x") as stream:
        json.dump(permit, stream)
    (state / "journal").mkdir(mode=0o700)
    runtime = settings.root / "data/opencode-runtime"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    if news_russian:
        if (gateway_token_file is None or gateway_token_file.is_symlink()
                or not gateway_token_file.is_file()):
            raise ValueError("NEWS_RUSSIAN_GATEWAY_TOKEN_REQUIRED")
        from news_opencode_native import configure
        native = {
            "base_url": "http://model-gateway:8083/v1",
            "models": {
                "qwen35-9b": {"parameters": {"temperature": 0, "seed": 42},
                              "response_format": {"type": "json_object"},
                              "chat_template_kwargs": {"enable_thinking": False}},
                # This alias handles both language and editorial verdicts.
                "qwen25-coder-7b": {"parameters": {"temperature": 0},
                                     "response_format": {"type": "json_object"}},
            },
        }
        canonical = json.dumps(native, sort_keys=True, ensure_ascii=False,
                               separators=(",", ":"), allow_nan=False).encode()
        policy = {
            "scope": "synthetic-news-prepare",
            "native_profile_sha256": sha256(canonical).hexdigest(),
            "writer_model": "proxmox/qwen35-9b",
            "reviewer_model": "proxmox/qwen25-coder-7b",
            "max_output_tokens": 4096,
        }
        # The production Compose sidecar consumes these as file-backed secrets.
        # Keep the fixture token separate: it must never be serialized beside
        # the non-secret policy/profile documents or into a tracked artifact.
        _write_json_secret(state, "news-model-policy.json", policy)
        _write_json_secret(state, "news-model-profile.json", native)
        token = gateway_token_file.read_text(encoding="utf-8").strip()
        configure(settings.root, policy, native, token)
    else:
        provider = json.loads((source / "config/opencode.example.json").read_bytes())
        route = provider["providers"]["proxmox"]
        route["settings"] = {"baseURL":"http://llama-router:8083/v1"}
        for alias, limit in (("qwen35-9b", 1536), ("qwen25-coder-7b", 512)):
            route["models"][alias]["body"] = {"max_tokens":limit, "temperature":0,
                                             "chat_template_kwargs":{"enable_thinking":False}}
        route["models"]["qwen25-coder-7b"]["body"]["response_format"] = review_response_format()
        with (runtime / "opencode.json").open("x") as stream:
            json.dump(provider, stream)
    assert Settings.load(settings.root).hash == settings.hash
    return {"start": epoch, "instance": instance, "profile_revision": revision,
            "observations": report["ingestion"]["detected_items"],
            "russian_rejections": rejected_cases, "russian_duplicates": duplicate_cases,
            **finance_scope,
            **({"hub_database_scope": hub_scope,
                "editor_prompt_sha256": sha256(
                    (settings.root / "prompts/EDITOR_AGENT_PROMPT.md").read_bytes(),
                ).hexdigest()} if news_russian else {})}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source","state","settings-root"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--profile", choices=["news", "finance"], default="news")
    parser.add_argument("--news-russian", action="store_true",
                        help="Seed Russian-only NEWS without a translation service")
    parser.add_argument("--gateway-token-file", type=Path,
                        help="Private per-fixture token for the isolated NEWS model gateway")
    parser.add_argument("--hours", type=int, choices=range(1, HOURS + 1), default=1)
    args = parser.parse_args()
    print(json.dumps(seed(args.source, args.state, args.settings_root, args.profile, args.hours,
                          news_russian=args.news_russian, gateway_token_file=args.gateway_token_file)))
