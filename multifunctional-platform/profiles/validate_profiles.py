"""Validate paused profile templates and configurations without activation."""

from __future__ import annotations

import json
import ipaddress
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jsonschema import Draft202012Validator, FormatChecker


PROFILE_IDS = {"science", "news", "recipes", "finance", "trend-media"}
SECRET_KEYS = {"password", "token", "cookie", "secret", "api_key", "private_key"}
SCHEMA_PATH = Path(__file__).with_name("profile.schema.json")
PROFILE_SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
PROFILE_VALIDATOR = Draft202012Validator(PROFILE_SCHEMA, format_checker=FormatChecker())


def _fail(message: str) -> None:
    raise ValueError(message)


def _check_secret_keys(value, path="$"):
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in SECRET_KEYS or str(key).lower().endswith(("_token", "_password", "_secret")):
                _fail(f"secret-like key is forbidden in profile config: {path}.{key}")
            _check_secret_keys(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_secret_keys(item, f"{path}[{index}]")


def validate_profile(profile: dict) -> None:
    if not isinstance(profile, dict):
        _fail("profile must be an object")
    schema_error = next(iter(PROFILE_VALIDATOR.iter_errors(profile)), None)
    if schema_error is not None:
        location = "/".join(str(part) for part in schema_error.absolute_path) or "$"
        _fail(f"profile does not match schema at {location}: {schema_error.validator}")
    required = {"schema_version", "instance_id", "profile", "timezone", "state", "approval",
                "topics", "sources", "pipeline", "freshness", "publication", "media", "budgets",
                "profile_options"}
    if set(profile) != required:
        _fail("profile has missing or unexpected top-level fields")
    if profile["schema_version"] != 1 or profile["profile"] not in PROFILE_IDS:
        _fail("unsupported schema version or profile")
    if not isinstance(profile["instance_id"], str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", profile["instance_id"]):
        _fail("invalid instance_id")
    try:
        ZoneInfo(profile["timezone"])
    except (ZoneInfoNotFoundError, TypeError):
        _fail("unknown timezone")
    if profile["state"] != "paused" or profile["approval"] != {"mode": "manual"}:
        _fail("profile must remain paused and manual until separately activated")
    if profile["publication"].get("targets") != []:
        _fail("profile config may not contain external targets; bind them separately")
    if profile["profile"] not in ("news", "finance", "trend-media") and set(profile["topics"]) & {
        "entities", "places", "authors", "publisher_groups"
    }:
        _fail("news metadata filters require a news, finance or trend-media profile")
    source_ids = set()
    inbox_bindings = set()
    for source in profile["sources"]:
        if source["enabled"] is not False:
            _fail("profile sources must remain disabled until separately activated")
        if source["source_id"] in source_ids:
            _fail("source_id values must be unique within a profile")
        source_ids.add(source["source_id"])
        if bool(source.get("publisher_group")) != bool(source.get("publisher_group_evidence_hash")):
            _fail("publisher group identity requires its evidence hash")
        collector = source["collector"]
        if source["kind"] in {"telegram", "max"}:
            origin = "https://t.me/" if source["kind"] == "telegram" else "https://max.ru/"
            chat = source.get("external_chat_id", "")
            if (profile["profile"] != "news" or not re.fullmatch(r"-?[1-9][0-9]{0,18}", chat)
                    or not -(2**63) <= int(chat) < 2**63
                    or not re.fullmatch(re.escape(origin) + r"[A-Za-z0-9_-]+", source["url"])
                    or collector.get("full_text") or collector.get("extraction_profile")):
                _fail("invalid NEWS Inbox channel binding")
            for binding in ((source["kind"], chat), ("url", source["url"].lower())):
                if binding in inbox_bindings:
                    _fail("duplicate NEWS Inbox channel binding")
                inbox_bindings.add(binding)
            if "inbox_reader" in source:
                origin, handle = source["url"].rsplit("/", 1)
                if (not re.fullmatch(r"[A-Za-z0-9_]{3,64}", handle)
                        or source.get("article_url_policy") != {
                            "origin": origin, "path_prefixes": [f"/{handle}/"]}
                        or source["inbox_reader"]["evidence_hash"] not in source["rights"]["evidence_hashes"]):
                    _fail("invalid NEWS Inbox evidence or post scope")
        elif "external_chat_id" in source or "inbox_reader" in source:
            _fail("external_chat_id requires a NEWS Inbox channel")
        if source["kind"] == "html" and not collector.get("extraction_profile"):
            _fail("HTML sources require a pinned extraction profile")
        if source["kind"] == "api" and not collector.get("api"):
            _fail("JSON API sources require an explicit field and pagination mapping")
        if source["kind"] == "xml" and (
            profile["profile"] != "finance" or source["url"] != "https://www.cbr.ru/scripts/XML_daily.asp"
        ):
            _fail("XML sources are limited to the dedicated Finance CBR importer")
        if source["kind"] != "api" and collector.get("api") is not None:
            _fail("API collector options are valid only for api sources")
        polling = collector.get("polling", {})
        interval = polling.get("min_interval_seconds", profile["freshness"]["poll_interval_seconds"])
        backoff_base = polling.get("backoff_base_seconds", 30)
        backoff_max = polling.get("backoff_max_seconds", 3600)
        if (not 60 <= interval <= 86400 or not 1 <= backoff_base <= 3600
                or not backoff_base <= backoff_max <= 86400):
            _fail("source polling policy is outside bounds")
        parsed = urlsplit(source["url"])
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.fragment):
            _fail("source URL must be HTTPS without credentials or fragment")
        hostname = parsed.hostname.rstrip(".").lower()
        if hostname == "localhost" or hostname.endswith((".localhost", ".local", ".internal")):
            _fail("source URL may not target local or internal hostnames")
        try:
            address = ipaddress.ip_address(hostname.strip("[]"))
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            _fail("source URL may not target non-public IP addresses")
        rights = source["rights"]
        if rights.get("license_terms_format") == "mchs-regional-cc-by-v1":
            terms = rights.get("license_url")
            if (profile["profile"] != "news" or source["kind"] != "rss"
                    or terms not in ("https://78.mchs.gov.ru/deyatelnost/press-centr/novosti",
                                     "https://47.mchs.gov.ru/deyatelnost/press-centr/novosti")
                    or source["url"] != terms + "/rss" or rights["status"] != "verified"
                    or set(rights["allowed_uses"]) - {"link", "summary"}):
                _fail("license terms format requires the exact verified regional MCHS feed and terms")
        elif "license_terms_format" in rights:
            feed, terms, label = {
                "47news-terms-html-v1": ("https://47news.ru/rss/", "https://47news.ru/pages/14/", "47news"),
                "pro-volhov-terms-html-v1": (
                    "https://pro-volhov.ru/feed/", "https://pro-volhov.ru/privacy-policy/", "pro-volhov"),
            }[rights["license_terms_format"]]
            if (profile["profile"] != "news" or source["kind"] != "rss"
                    or source["url"] != feed or rights.get("license_url") != terms
                    or rights["status"] != "verified"):
                _fail(f"license terms format requires the exact verified {label} source and terms URL")
        if bool(rights.get("license_url")) != bool(rights.get("license_terms_sha256")):
            _fail("license URL and pinned terms hash must be configured together")
        if rights.get("license_url"):
            license = urlsplit(rights["license_url"])
            license_host = (license.hostname or "").rstrip(".").lower()
            if (license.scheme != "https" or not license_host or license.username
                    or license.password or license.fragment
                    or license_host == "localhost"
                    or license_host.endswith((".localhost", ".local", ".internal"))):
                _fail("license URL must be public HTTPS without credentials or fragment")
            try:
                license_address = ipaddress.ip_address(license_host.strip("[]"))
            except ValueError:
                license_address = None
            if license_address is not None and not license_address.is_global:
                _fail("license URL may not target non-public IP addresses")
        if (rights.get("license_terms_sha256")
                and rights["license_terms_sha256"] not in rights["evidence_hashes"]):
            _fail("pinned license terms hash must be included in immutable rights evidence")
        if rights["status"] == "verified" and not rights["evidence_hashes"]:
            _fail("verified source rights require immutable evidence hashes")
        if rights["status"] != "verified" and rights["allowed_uses"]:
            _fail("source uses require verified rights evidence")
    topics = profile["topics"]
    if not {"include", "exclude", "languages"}.issubset(topics):
        _fail("topics has invalid shape")
    if not all(isinstance(topics[key], list) for key in topics):
        _fail("topic values must be arrays")
    if not topics["languages"] or len(set(topics["languages"])) != len(topics["languages"]):
        _fail("languages must be nonempty and unique")
    for group in topics:
        if any(not isinstance(item, str) or not item.strip() for item in topics[group]):
            _fail("topics must contain nonempty strings")
    freshness = profile["freshness"]
    if not 60 <= freshness.get("poll_interval_seconds", 0) <= 86400:
        _fail("poll_interval_seconds is outside bounds")
    poll_concurrency = freshness.get("poll_concurrency", 1)
    if type(poll_concurrency) is not int or not 1 <= poll_concurrency <= 16:
        _fail("poll_concurrency is outside bounds")
    if freshness.get("max_publish_age_seconds", 0) < 60:
        _fail("max_publish_age_seconds is outside bounds")
    publication = profile["publication"]
    if (publication.get("min_delivery_interval_seconds", 0) < 3600
            or publication.get("missed_slot_policy") != "skip"
            or publication.get("route_mode") != "independent"):
        _fail("unsafe publication schedule")
    if not isinstance(profile["profile_options"], dict):
        _fail("profile_options must be an object")
    topic_match_mode = profile["profile_options"].get("topic_match_mode", "any")
    if topic_match_mode not in {"any", "all", "any_token"}:
        _fail("topic_match_mode is invalid")
    if topic_match_mode == "any_token" and (
        profile["profile"] != "news"
        or topics["languages"] != ["ru"]
        or profile["pipeline"].get("translation") != "none"
    ):
        _fail("any_token is only allowed for RU-only NEWS without translation")
    if profile["profile"] == "recipes" and "editorial_plan" in profile["profile_options"]:
        from recipe_editorial_plan import resolve_plan

        resolve_plan(profile)
    _check_secret_keys(profile)


def is_auxiliary_config(value: object) -> bool:
    """Recognize the two versioned policy documents stored beside the templates."""
    if not isinstance(value, dict):
        return False
    if "schema_version" not in value and value.get("schema") == "storage-policy-v1":
        return True
    return (
        "schema" not in value and "profile" not in value
        and value.get("schema_version") == "finance-source-policy-v1"
    )


def validate_directory(directory: Path) -> list[dict]:
    entries = []
    instance_ids = set()
    for path in sorted(directory.glob("*.json")):
        if path.name == "profile.schema.json":
            continue
        value = json.loads(path.read_text(encoding="utf-8"))
        if is_auxiliary_config(value):
            continue
        validate_profile(value)
        if value["sources"]:
            _fail("starter templates must not contain configured sources")
        if value["instance_id"] in instance_ids:
            _fail("duplicate instance_id")
        instance_ids.add(value["instance_id"])
        entries.append({"file": path.name, "instance_id": value["instance_id"], "profile": value["profile"]})
    if {entry["profile"] for entry in entries} != PROFILE_IDS:
        _fail("expected exactly one template for each supported profile")
    return entries


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "examples"
    print(json.dumps(validate_directory(root), ensure_ascii=False, sort_keys=True))
