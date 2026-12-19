"""Standalone TestClient acceptance check for profile HTTP routes + PostgreSQL."""

from __future__ import annotations

import json
import os
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import psycopg

from max_postiz_agent import __version__
from profiles_api_entry import create_app
from registry import initialize, validate_disposable_test_database


def main() -> None:
    dsn = os.environ["EDITORIAL_CONTROL_TEST_DSN"]
    validate_disposable_test_database(
        dsn, disposable_marker=os.environ.get("EDITORIAL_CONTROL_TEST_DISPOSABLE", ""),
    )
    examples = Path(__file__).parent / "examples"
    news = json.loads((examples / "news.json").read_text(encoding="utf-8"))
    finance = json.loads((examples / "finance.json").read_text(encoding="utf-8"))
    with psycopg.connect(dsn) as connection:
        with connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA IF EXISTS editorial_control CASCADE")
        initialize(connection)

    def connect():
        return psycopg.connect(dsn)

    assert __version__ == "0.15.28"
    os.environ["EDITORIAL_INTERNAL_KEY"] = "synthetic-test-key-0123456789abcdef"
    os.environ["EDITORIAL_OWNER_USER_ID"] = "synthetic-test-owner"
    os.environ["EDITORIAL_OWNER_ORGANIZATION_ID"] = "synthetic-test-org"
    app = create_app(object(), store=object(), control_connection_factory=connect)
    client = TestClient(app)
    headers = {"X-Editorial-Contract-Version": "1",
               "X-Editorial-Contract-Digest": (
                   "sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61"),
               "X-Editorial-Key": os.environ["EDITORIAL_INTERNAL_KEY"],
               "X-Editorial-Owner": os.environ["EDITORIAL_OWNER_USER_ID"],
               "X-Editorial-Organization": os.environ["EDITORIAL_OWNER_ORGANIZATION_ID"]}
    path = "/internal/editorial/profile-instances/news-template"
    assert client.get(path, headers={key: value for key, value in headers.items()
                                     if key.startswith("X-Editorial-Contract-")}).status_code == 403
    assert client.get("/health").json()["version"] == "0.15.28"
    created = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": None, "config": news})
    assert created.status_code == 200, created.text
    initial = created.json()
    assert initial["result"] == "created"
    assert client.get(path, headers=headers).json()["config"] == news
    assert len(client.get("/internal/editorial/profile-instances", headers=headers).json()) == 1

    updated_config = json.loads(json.dumps(news, ensure_ascii=False))
    updated_config["topics"]["include"] = ["космос"]
    updated = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": initial["revision"],
        "config": updated_config})
    assert updated.status_code == 200 and updated.json()["result"] == "updated"
    bad_config = json.loads(json.dumps(updated_config, ensure_ascii=False))
    bad_config["state"] = "active"
    invalid = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": updated.json()["revision"],
        "config": bad_config})
    assert invalid.status_code == 422 and invalid.json()["detail"]["code"] == "PROFILE_INVALID"
    stale = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": initial["revision"], "config": news})
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "REVISION_CONFLICT"

    assert client.put("/internal/editorial/profile-instances/finance-template", headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": None, "config": finance}).status_code == 200
    from recipe_editorial_plan import reserve_preview

    recipe = json.loads((examples / "recipes.json").read_text(encoding="utf-8"))
    recipe_path = "/internal/editorial/profile-instances/recipes-template"
    counts = {"ready": 24, "assigned": 0, "preparing": 0, "rejected": 0,
              "cancelled": 0, "unknown": 0}

    def save_recipe(config, revision):
        return client.put(recipe_path, headers=headers, json={
            "command_id": str(uuid.uuid4()), "expected_revision": revision, "config": config})

    options = recipe["profile_options"].pop("editorial_plan")
    assert save_recipe(recipe, None).status_code == 200
    legacy = client.get(recipe_path, headers=headers).json()
    assert legacy["config"] == recipe
    assert reserve_preview(legacy["config"], counts)["available_preparations"] == 1
    options.update({"daily_recipes": 12, "reader_requests_enabled": True})
    options["reserve"].update({"target": 8, "refill_at": 4, "maximum": 10})
    recipe["profile_options"]["editorial_plan"] = options
    assert save_recipe(recipe, legacy["revision"]).status_code == 200
    saved = client.get(recipe_path, headers=headers).json()
    assert saved["config"] == recipe
    preview = reserve_preview(saved["config"], {**counts, "ready": 4})
    assert preview["plan"]["reader_logical_limit"] == 1 and preview["available_preparations"] == 1
    assert reserve_preview(recipe, {**counts, "ready": 4, "unknown": 6})["available_preparations"] == 0
    assert reserve_preview(recipe, {**counts, "ready": 5})["available_preparations"] == 0
    options["reserve"]["refill_at"] = 9
    assert save_recipe(recipe, saved["revision"]).status_code == 422
    assert client.get(recipe_path, headers=headers).json()["revision"] == saved["revision"]

    target = {"command_id": str(uuid.uuid4()), "platform": "max",
              "target_id": "synthetic-channel", "instance_id": "news-template"}
    assert client.post("/internal/editorial/profile-target-bindings", headers=headers,
                       json=target).json()["result"] == "bound"
    target_list = client.get("/internal/editorial/profile-target-bindings", headers=headers)
    assert target_list.status_code == 200
    assert [(row["platform"], row["target_id"], row["instance_id"])
            for row in target_list.json()] == [("max", "synthetic-channel", "news-template")]
    target["command_id"] = str(uuid.uuid4())
    target["instance_id"] = "finance-template"
    conflict = client.post("/internal/editorial/profile-target-bindings", headers=headers, json=target)
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "TARGET_ALREADY_OWNED"

    with psycopg.connect(dsn) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM editorial_control.profile_revisions")
            assert cursor.fetchone()[0] == 5
            cursor.execute("SELECT instance_id FROM editorial_control.target_bindings "
                           "WHERE platform='max' AND target_id='synthetic-channel'")
            assert cursor.fetchone()[0] == "news-template"
        with connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA editorial_control CASCADE")
    print("E3_PROFILE_API_POSTGRES_OK: auth, CAS, validation, revision history, unique target owner, recipe plan and reserve")


if __name__ == "__main__":
    main()
