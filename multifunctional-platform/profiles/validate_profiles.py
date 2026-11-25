"""Validate inactive profile templates and cross-instance isolation invariants."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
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
        _fail("template must remain paused and manual until separately activated")
    if profile["sources"] != [] or profile["publication"].get("targets") != []:
        _fail("template may not contain sources or external targets")
    topics = profile["topics"]
    if not isinstance(topics, dict) or set(topics) != {"include", "exclude", "languages"}:
        _fail("topics has invalid shape")
    if not all(isinstance(topics[key], list) for key in topics):
        _fail("topic values must be arrays")
    if not topics["languages"] or len(set(topics["languages"])) != len(topics["languages"]):
        _fail("languages must be nonempty and unique")
    for group in ("include", "exclude", "languages"):
        if any(not isinstance(item, str) or not item.strip() for item in topics[group]):
            _fail("topics must contain nonempty strings")
    freshness = profile["freshness"]
    if not 60 <= freshness.get("poll_interval_seconds", 0) <= 86400:
        _fail("poll_interval_seconds is outside bounds")
    if freshness.get("max_publish_age_seconds", 0) < 60:
        _fail("max_publish_age_seconds is outside bounds")
    publication = profile["publication"]
    if (publication.get("min_delivery_interval_seconds", 0) < 3600
            or publication.get("missed_slot_policy") != "skip"
            or publication.get("route_mode") != "independent"):
        _fail("unsafe publication schedule")
    if not isinstance(profile["profile_options"], dict):
        _fail("profile_options must be an object")
    _check_secret_keys(profile)


def validate_directory(directory: Path) -> list[dict]:
    entries = []
    instance_ids = set()
    for path in sorted(directory.glob("*.json")):
        if path.name == "profile.schema.json":
            continue
        value = json.loads(path.read_text(encoding="utf-8"))
        validate_profile(value)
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
