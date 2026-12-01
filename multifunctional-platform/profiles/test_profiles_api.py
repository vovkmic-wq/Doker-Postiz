from __future__ import annotations

import json
import os
from pathlib import Path
import uuid
from contextlib import ExitStack, nullcontext

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
import pytest

from profiles_api import (PLATFORM_CONTRACT_DIGEST, PLATFORM_CONTRACT_VERSION, ProfileCommand,
                          SourceActivationCommand, TargetBindingCommand, attach_profile_api)
from profiles_api_entry import owner_dependency_for
from registry import initialize, validate_disposable_test_database
from test_registry import temporary_scoped_login


EXAMPLES = Path(__file__).parent / "examples"
CONTRACT_HEADERS = {
    "X-Editorial-Contract-Version": "1",
    "X-Editorial-Contract-Digest": (
        "sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61"
    ),
}


@pytest.fixture
def api_clients():
    dsn = os.environ.get("EDITORIAL_CONTROL_TEST_DSN")
    if not dsn:
        pytest.skip("EDITORIAL_CONTROL_TEST_DSN is not configured")
    validate_disposable_test_database(dsn, disposable_marker=os.environ.get("EDITORIAL_CONTROL_TEST_DISPOSABLE", ""))
    psycopg = pytest.importorskip("psycopg")
    connection = psycopg.connect(dsn)
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA IF EXISTS editorial_control CASCADE")
    initialize(connection)
    connection.close()

    def owner(x_test_key: str | None = Header(default=None)):
        if x_test_key != "test-only":
            raise HTTPException(status_code=403, detail={"code": "EDITORIAL_ACCESS_DENIED"})
        return "postiz:test-owner"

    def scoped_client(instance_id, scoped_dsn):
        app = FastAPI()
        attach_profile_api(app, connection_factory=lambda: psycopg.connect(scoped_dsn),
                           owner_dependency=owner, scope_instance_id=instance_id)
        return TestClient(app)

    try:
        with psycopg.connect(dsn) as admin, ExitStack() as roles:
            clients = {
                instance: scoped_client(instance, roles.enter_context(
                    temporary_scoped_login(admin, dsn, instance)))
                for instance in ("news-template", "finance-template")
            }
            yield clients
    finally:
        with psycopg.connect(dsn) as cleanup:
            with cleanup.cursor() as cursor:
                cursor.execute("DROP SCHEMA IF EXISTS editorial_control CASCADE")


def read_example(name="news.json"):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def test_api_entry_reuses_owner_dependency_from_existing_route():
    from fastapi import Depends

    app = FastAPI()

    def owner():
        return "postiz:test-owner"

    app.get("/internal/editorial/state", dependencies=[Depends(owner)])(lambda: {"ok": True})
    assert owner_dependency_for(app) is owner

    empty = FastAPI()
    with pytest.raises(RuntimeError, match="POSTIZ_OWNER_ROUTE_NOT_FOUND"):
        owner_dependency_for(empty)


def test_profile_read_response_contains_the_exact_instance_id(monkeypatch):
    import profiles_api

    config = read_example()
    revision = "sha256:" + "a" * 64
    monkeypatch.setattr(profiles_api, "get_current_profile", lambda _connection, _instance_id: {
        "config": config, "revision": revision,
    })

    def owner():
        return "postiz:test-owner"

    app = FastAPI()
    attach_profile_api(app, connection_factory=lambda: nullcontext(object()), owner_dependency=owner)
    response = TestClient(app).get(
        f"/internal/editorial/profile-instances/{config['instance_id']}", headers=CONTRACT_HEADERS)
    assert response.status_code == 200
    assert response.json() == {"instance_id": config["instance_id"], "config": config, "revision": revision}


def test_api_command_models_accept_wire_uuid_strings_and_reject_other_values():
    command_id = str(uuid.uuid4())
    value = ProfileCommand.model_validate_json(json.dumps({
        "command_id": command_id, "expected_revision": None, "config": read_example()}))
    assert value.command_id == command_id
    binding = TargetBindingCommand.model_validate_json(json.dumps({
        "command_id": command_id, "platform": "max", "target_id": "synthetic",
        "instance_id": "news-template"}))
    assert binding.command_id == command_id
    activation = SourceActivationCommand.model_validate_json(json.dumps({
        "schema": "SourcePollActivationCommand/v1", "command_id": command_id,
        "expected_profile_revision": "sha256:" + "a" * 64,
        "expected_activation_revision": 0, "state": "paused", "source_ids": [],
    }))
    assert activation.state == "paused"
    with pytest.raises(ValueError):
        SourceActivationCommand.model_validate_json(json.dumps({
            "schema": "SourcePollActivationCommand/v0", "command_id": command_id,
            "expected_profile_revision": "sha256:" + "a" * 64,
            "expected_activation_revision": 0, "state": "paused", "source_ids": [],
        }))
    with pytest.raises(ValueError):
        ProfileCommand.model_validate_json(json.dumps({
            "command_id": "not-a-uuid", "expected_revision": None, "config": read_example()}))


def test_api_contract_identity_matches_pinned_platform_manifest():
    manifest_path = Path(__file__).parents[1] / "contracts" / "platform-v1" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert PLATFORM_CONTRACT_VERSION == manifest["contract_version"]
    assert PLATFORM_CONTRACT_DIGEST == "sha256:" + manifest["schema_sha256_canonical"]


def test_unauthenticated_mutations_are_rejected_before_database_access():
    def forbidden_owner():
        raise HTTPException(status_code=403, detail={"code": "EDITORIAL_ACCESS_DENIED"})

    def forbidden_database_access():
        raise AssertionError("database must not be touched before owner authentication")

    app = FastAPI()
    attach_profile_api(app, connection_factory=forbidden_database_access,
                       owner_dependency=forbidden_owner)
    client = TestClient(app)
    config = read_example()
    profile_path = f"/internal/editorial/profile-instances/{config['instance_id']}"
    command = {"command_id": str(uuid.uuid4()), "expected_revision": None, "config": config}
    binding = {"command_id": str(uuid.uuid4()), "platform": "max", "target_id": "synthetic",
               "instance_id": config["instance_id"]}

    assert client.put(profile_path, headers=CONTRACT_HEADERS, json=command).status_code == 403
    assert client.post("/internal/editorial/profile-target-bindings", headers=CONTRACT_HEADERS,
                       json=binding).status_code == 403
    assert client.get("/internal/editorial/profile-target-bindings",
                      headers=CONTRACT_HEADERS).status_code == 403
    activation = {"schema": "SourcePollActivationCommand/v1", "command_id": str(uuid.uuid4()),
                  "expected_profile_revision": "sha256:" + "a" * 64,
                  "expected_activation_revision": 0, "state": "paused", "source_ids": []}
    assert client.put(f"{profile_path}/activation", headers=CONTRACT_HEADERS,
                      json=activation).status_code == 403


def test_incompatible_contract_is_rejected_before_database_access():
    def owner():
        return "postiz:test-owner"

    def forbidden_database_access():
        raise AssertionError("database must not be touched for an unsupported contract")

    app = FastAPI()
    attach_profile_api(app, connection_factory=forbidden_database_access, owner_dependency=owner)
    headers = {**CONTRACT_HEADERS, "X-Editorial-Contract-Digest": "sha256:" + "0" * 64}
    response = TestClient(app).get("/internal/editorial/profile-instances", headers=headers)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "CONTRACT_VERSION_UNSUPPORTED"


def test_instance_scoped_api_hides_other_instance_before_database_access():
    def owner(x_test_key: str | None = Header(default=None)):
        if x_test_key != "test-only":
            raise HTTPException(status_code=403, detail={"code": "EDITORIAL_ACCESS_DENIED"})
        return "postiz:test-owner"

    def forbidden_database_access():
        raise AssertionError("another instance must be rejected before database access")

    app = FastAPI()
    attach_profile_api(app, connection_factory=forbidden_database_access,
                       owner_dependency=owner, scope_instance_id="news-template")
    client = TestClient(app)
    headers = {**CONTRACT_HEADERS, "X-Test-Key": "test-only"}
    assert client.get("/internal/editorial/profile-instances/recipes-template",
                      headers=headers).status_code == 404
    assert client.get("/internal/editorial/profile-instances/recipes-template/activation",
                      headers=headers).status_code == 404
    config = read_example("recipes.json")
    assert client.put("/internal/editorial/profile-instances/recipes-template", headers=headers,
                      json={"command_id": str(uuid.uuid4()), "expected_revision": None,
                            "config": config}).status_code == 404
    assert client.post("/internal/editorial/profile-target-bindings", headers=headers,
                       json={"command_id": str(uuid.uuid4()), "platform": "max",
                             "target_id": "synthetic-target", "instance_id": "recipes-template"}).status_code == 404


def test_existing_postiz_auth_cas_history_and_target_ownership(api_clients):
    client = api_clients["news-template"]
    finance_client = api_clients["finance-template"]
    path = "/internal/editorial/profile-instances/news-template"
    assert client.get(path, headers=CONTRACT_HEADERS).status_code == 403

    headers = {**CONTRACT_HEADERS, "X-Test-Key": "test-only"}
    config = read_example()
    config["sources"] = [{
        "source_id": "source-one", "kind": "rss", "url": "https://example.org/feed.xml",
        "enabled": False,
        "collector": {"max_items_per_run": 20, "language_hint": "auto", "full_text": True},
        "rights": {"status": "verified", "basis": "synthetic API test rights",
                   "evidence_hashes": ["b" * 64], "allowed_uses": ["summary"]},
    }]
    first = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": None, "config": config})
    assert first.status_code == 200, first.text
    created = first.json()
    assert created["result"] == "created" and created["revision"].startswith("sha256:")

    loaded = client.get(path, headers=headers)
    assert loaded.status_code == 200
    assert loaded.json()["config"] == config
    assert loaded.json()["config"]["state"] == "paused"
    assert client.get("/internal/editorial/profile-instances", headers=headers).json() == [{
        "instance_id": "news-template", "profile": "news", "revision": created["revision"],
        "profile_state": "paused", "polling_state": "paused", "activation_revision": 0,
        "enabled_sources": 0, "in_flight_polls": 0}]

    revised = json.loads(json.dumps(config, ensure_ascii=False))
    revised["topics"]["include"] = ["космос"]
    update = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": created["revision"], "config": revised})
    assert update.status_code == 200 and update.json()["result"] == "updated"
    invalid = json.loads(json.dumps(revised, ensure_ascii=False))
    invalid["state"] = "active"
    rejected = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": update.json()["revision"],
        "config": invalid})
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "PROFILE_INVALID"
    stale = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": created["revision"], "config": config})
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "REVISION_CONFLICT"

    activation_path = f"{path}/activation"
    activation = {"schema": "SourcePollActivationCommand/v1", "command_id": str(uuid.uuid4()),
                  "expected_profile_revision": update.json()["revision"],
                  "expected_activation_revision": 0, "state": "polling", "source_ids": ["source-one"]}
    activated = client.put(activation_path, headers=headers, json=activation)
    assert activated.status_code == 200 and activated.json()["activation_revision"] == 1
    assert client.get(activation_path, headers=headers).json()["state"] == "polling"
    listed = client.get("/internal/editorial/profile-instances", headers=headers).json()[0]
    assert listed["profile_state"] == "paused" and listed["polling_state"] == "polling"
    assert listed["enabled_sources"] == 1
    revised_while_active = json.loads(json.dumps(revised, ensure_ascii=False))
    revised_while_active["topics"]["include"] = ["тема во время polling"]
    blocked = client.put(path, headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": update.json()["revision"],
        "config": revised_while_active})
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "PROFILE_POLLING_ACTIVE"
    paused = client.put(activation_path, headers=headers, json={
        "schema": "SourcePollActivationCommand/v1", "command_id": str(uuid.uuid4()),
        "expected_profile_revision": update.json()["revision"],
        "expected_activation_revision": 1, "state": "paused", "source_ids": []})
    assert paused.status_code == 200 and paused.json()["activation_revision"] == 2

    finance = read_example("finance.json")
    finance_create = finance_client.put("/internal/editorial/profile-instances/finance-template",
                                        headers=headers, json={
        "command_id": str(uuid.uuid4()), "expected_revision": None, "config": finance})
    assert finance_create.status_code == 200
    assert finance_client.get(path, headers=headers).status_code == 404
    assert client.get("/internal/editorial/profile-instances/finance-template", headers=headers).status_code == 404
    target = {"command_id": str(uuid.uuid4()), "platform": "max",
              "target_id": "synthetic-channel", "instance_id": "news-template"}
    assert client.post("/internal/editorial/profile-target-bindings", headers=headers,
                       json=target).json()["result"] == "bound"
    bindings = client.get("/internal/editorial/profile-target-bindings", headers=headers)
    assert bindings.status_code == 200 and len(bindings.json()) == 1
    assert {key: bindings.json()[0][key] for key in ("platform", "target_id", "instance_id")} == {
        "platform": "max", "target_id": "synthetic-channel", "instance_id": "news-template"}
    target["command_id"] = str(uuid.uuid4())
    target["instance_id"] = "finance-template"
    conflict = finance_client.post("/internal/editorial/profile-target-bindings", headers=headers, json=target)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "TARGET_ALREADY_OWNED"
