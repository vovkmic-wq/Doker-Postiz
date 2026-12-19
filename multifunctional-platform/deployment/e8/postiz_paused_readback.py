"""Read and validate one synthetic Postiz profile before recovery startup."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
from http.client import HTTPConnection
import json
import os
import re
import stat
from pathlib import Path


BASE_ORIGIN = "http://127.0.0.1:14007"
CONTRACT_HEADERS = {
    "X-Editorial-Contract-Version": "1",
    "X-Editorial-Contract-Digest":
        "sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61",
}
READ_HEADERS = {**CONTRACT_HEADERS, "Origin": BASE_ORIGIN,
                "Referer": BASE_ORIGIN + "/profiles", "Accept": "application/json"}
PROFILES = {"news", "recipes", "finance", "trend-media"}


def draft_recovery_fingerprint(client, *, post_id: str, integration_id: str,
                               expected_content: str, expected_date: datetime) -> str:
    """Fetch one exact Postiz draft and return a digest of its complete API record."""
    from max_postiz_agent.config import fingerprint

    record = client.get_post_fresh(post_id)
    if not isinstance(record, dict):
        raise ValueError("E8_POSTIZ_DRAFT_RECOVERY_MISMATCH")
    integration = record.get("integration")
    try:
        scheduled = datetime.fromisoformat(record["publishDate"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("E8_POSTIZ_DRAFT_RECOVERY_MISMATCH") from None
    if (record.get("id") != post_id or record.get("state") != "DRAFT"
            or not isinstance(integration, dict) or integration.get("id") != integration_id
            or record.get("content") != expected_content or scheduled.tzinfo is None
            or expected_date.tzinfo is None or scheduled != expected_date):
        raise ValueError("E8_POSTIZ_DRAFT_RECOVERY_MISMATCH")
    return fingerprint(record)


def _login() -> tuple[str, str]:
    path = Path(os.environ["E8_TEST_LOGIN_FILE"])
    if not path.is_absolute() or path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("E8_LOGIN_FILE_INVALID")
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ValueError("E8_LOGIN_FILE_PERMISSIONS_INVALID")
    raw = path.read_bytes()
    value = json.loads(raw.decode("utf-8"))
    if (not isinstance(value, dict) or set(value) != {"email", "password"}
            or not isinstance(value["email"], str)
            or not value["email"].lower().endswith(".invalid")
            or not isinstance(value["password"], str)
            or not 12 <= len(value["password"]) <= 256):
        raise ValueError("E8_SYNTHETIC_LOGIN_REQUIRED")
    return value["email"], value["password"]


def validate_readback(instance_id: str, record: object, activation: object,
                      bindings: object) -> dict:
    prefix = "e3-"
    if (instance_id not in {f"{prefix}{profile}" for profile in PROFILES}
            or not isinstance(record, dict) or record.get("instance_id") != instance_id):
        raise ValueError("E8_PROFILE_READ_INVALID")
    config = record.get("config")
    profile = instance_id.removeprefix(prefix)
    if (not isinstance(config, dict) or config.get("instance_id") != instance_id
            or config.get("profile") != profile or config.get("state") != "paused"
            or config.get("approval") != {"mode": "manual"}
            or config.get("sources") != []):
        raise ValueError("E8_PROFILE_NOT_PAUSED_MANUAL")
    publication = config.get("publication")
    revision = record.get("revision")
    if (not isinstance(publication, dict) or publication.get("targets") != []
            or not isinstance(revision, str) or not revision):
        raise ValueError("E8_PROFILE_TARGETS_OR_REVISION_INVALID")
    if (not isinstance(activation, dict) or activation.get("state") != "paused"
            or activation.get("source_ids") != []):
        raise ValueError("E8_ACTIVATION_NOT_PAUSED")
    if not isinstance(bindings, list) or bindings:
        raise ValueError("E8_TARGET_BINDINGS_NOT_EMPTY")
    serialized = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"schema": "e8-postiz-paused-readback/v1", "state": "safe_to_start_postiz",
            "instance_id": instance_id, "revision_sha256": hashlib.sha256(
                revision.encode("utf-8")).hexdigest(), "config_sha256": hashlib.sha256(
                serialized.encode("utf-8")).hexdigest(), "profile_state": "paused",
            "approval_mode": "manual", "activation_state": "paused", "sources": 0,
            "publication_targets": 0, "target_bindings": 0, "http_mutations": 0,
            "cookie_values_read": False, "cookie_values_logged": False}


def run() -> dict:
    email, password = _login()
    instance_id = os.environ.get("E8_INSTANCE_ID", "")
    if instance_id not in {f"e3-{profile}" for profile in PROFILES}:
        raise ValueError("E8_INSTANCE_ID_INVALID")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ValueError("E8_PLAYWRIGHT_UNAVAILABLE") from None
    with sync_playwright() as playwright:
        context = playwright.request.new_context()
        try:
            login = context.post(BASE_ORIGIN + "/api/auth/login",
                                 data={"email": email, "password": password,
                                       "provider": "LOCAL"},
                                 max_redirects=0, timeout=15000)
            if login.status != 200:
                raise ValueError("E8_TEST_OWNER_LOGIN_FAILED")
            path = f"/api/editorial/profile-instances/{instance_id}"
            responses = [context.get(BASE_ORIGIN + endpoint,
                                     headers=READ_HEADERS, max_redirects=0,
                                     timeout=15000)
                         for endpoint in (path, path + "/activation",
                                          "/api/editorial/profile-target-bindings")]
            for name, response in zip(("profile", "activation", "bindings"), responses, strict=True):
                if response.status != 200:
                    raise ValueError(f"E8_PROFILE_READBACK_HTTP_{name.upper()}_{response.status}")
            return validate_readback(instance_id, *(response.json() for response in responses))
        finally:
            context.dispose()


def read_before_start(expected_revision: str, expected_config: str) -> dict:
    """Read the running profile API while Postiz itself is stopped."""
    instance = os.environ["EDITORIAL_INSTANCE_ID"]
    if instance not in {"e3-" + name for name in PROFILES}:
        raise ValueError("E8_INSTANCE_INVALID")
    headers = dict(CONTRACT_HEADERS)
    for header, variable in (("Key", "EDITORIAL_INTERNAL_KEY_FILE"),
                             ("Owner", "EDITORIAL_OWNER_USER_ID_FILE"),
                             ("Organization", "EDITORIAL_OWNER_ORGANIZATION_ID_FILE")):
        headers["X-Editorial-" + header] = Path(os.environ[variable]).read_text().strip()
    base = "/internal/editorial/profile-instances/" + instance
    values = []
    for path in (base, base + "/activation", "/internal/editorial/profile-target-bindings"):
        conn = HTTPConnection("127.0.0.1", int(os.environ["PROFILE_API_PORT"]), timeout=5)
        try:
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            raw = response.read(262145)
            if response.status != 200 or len(raw) > 262144:
                raise ValueError("E8_PROFILE_API_READ_FAILED")
            values.append(json.loads(raw))
        finally:
            conn.close()
    record, activation, bindings = values
    result = validate_readback(instance, record, activation, bindings)
    if activation.get("instance_id") != instance or activation.get("profile_revision") != record["revision"]:
        raise ValueError("E8_ACTIVATION_REVISION_MISMATCH")
    if result["revision_sha256"] != expected_revision or result["config_sha256"] != expected_config:
        raise ValueError("E8_PRESTART_BASELINE_MISMATCH")
    return {**result, "read_path": "profile_api_before_postiz_start"}


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--before-start", nargs=2, metavar=("REVISION_SHA256", "CONFIG_SHA256"))
        args = parser.parse_args()
        result = read_before_start(*args.before_start) if args.before_start else run()
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    except Exception as error:
        code = (str(error) if isinstance(error, ValueError) and re.fullmatch(r"E8_[A-Z0-9_]{1,90}", str(error))
                else f"E8_PROFILE_READBACK_{type(error).__name__.upper()}")
        print(json.dumps({"schema": "e8-postiz-paused-readback/v1", "state": "blocked",
                          "code": code, "http_mutations": 0}, sort_keys=True))
        raise SystemExit(1) from None
