import hashlib
import json

import pytest

from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from artifact_store import VolumeAssetStore
from artifact_store_service import CONTRACT_SHA256, _contract_operations, create_app


def test_staging_reclaim_checks_instance_marker_before_constructing_store(tmp_path, monkeypatch):
    import artifact_store_service as service

    root = tmp_path / "store"
    root.mkdir()
    (root / "manifest.sqlite3").touch()
    (root / ".e8-c05-fixture-store.json").write_text(json.dumps({
        "schema": "e8-c05-store-v1", "synthetic_only": True, "instance_id": "e8-foreign", "role": "archive",
    }))
    job = tmp_path / "job.json"
    job.write_text("{}")
    monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "e8-own")
    monkeypatch.setenv("S06_STORE_ROOT", str(root))
    monkeypatch.setenv("S06_STAGING_JOB_FILE", str(job))
    monkeypatch.setattr(service, "VolumeAssetStore", lambda *_: pytest.fail("store opened before scope check"))
    with pytest.raises(RuntimeError, match="C05_STAGING_FIXTURE_REQUIRED"):
        service.reclaim_fixture_staging()


def _fixture(tmp_path):
    token = "synthetic-service-token-" + "x" * 40
    path = ("POST", "/v1/artifact-store/begin")
    operations = {
        path: {"provider": "S06", "callers": ["S08"], "method": "POST",
               "path": path[1]}
    }
    credentials = [{
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
        "role": "S08",
        "subject": "s08-test-instance",
        "read_scopes": ["preparation"],
        "write_scopes": ["preparation"],
    }]
    app = create_app(
        store=VolumeAssetStore(tmp_path / "store"),
        credentials=credentials,
        signer=Ed25519PrivateKey.generate(),
        key_id="s06-test-key-v1",
        operations=operations,
    )
    return TestClient(app), token


def test_s06_health_and_contract_bound_service_auth(tmp_path):
    assert ("POST", "/v1/artifact-store/begin") in _contract_operations()
    client, token = _fixture(tmp_path)
    assert client.get("/health/live").json() == {"state": "live"}
    assert client.get("/health/ready").json() == {"state": "ready"}
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Recept-Contract": "1",
        "X-Recept-Contract-SHA256": CONTRACT_SHA256,
    }
    body = {
        "mode": "create",
        "operation_id": "s06-test-operation",
        "trace_id": "s06-test-trace",
        "spec": {
            "byte_length": 0,
            "media_type": "text/plain",
            "sha256": hashlib.sha256(b"").hexdigest(),
            "metadata": {
                "kind": "conversion_map",
                "scope": "preparation",
                "privacy": "internal",
                "rights_evidence": [],
            },
        },
    }
    created = client.post("/v1/artifact-store/begin", json=body, headers=headers)
    assert created.status_code == 200
    assert created.json()["state"] == "staging"

    wrong_digest = {**headers, "X-Recept-Contract-SHA256": "0" * 64}
    assert client.post("/v1/artifact-store/begin", json=body,
                       headers=wrong_digest).status_code == 412
    assert client.post("/v1/artifact-store/begin", json=body,
                       headers={**headers, "Authorization": "Bearer invalid"}).status_code == 403


def test_s06_rejects_credentials_that_do_not_match_provider_role(tmp_path):
    token = "synthetic-service-token-" + "y" * 40
    credentials = [{
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
        "role": "S02",
        "subject": "s02-test-instance",
        "read_scopes": ["preparation"],
        "write_scopes": ["preparation"],
    }]
    operations = {
        ("POST", "/v1/artifact-store/begin"):
            {"provider": "S06", "callers": ["S08"], "method": "POST",
             "path": "/v1/artifact-store/begin"}
    }
    try:
        create_app(store=VolumeAssetStore(tmp_path / "store"), credentials=credentials,
                   signer=Ed25519PrivateKey.generate(), key_id="s06-test-key-v1",
                   operations=operations)
    except RuntimeError as error:
        assert str(error) == "S06_CREDENTIAL_ROLE_HAS_NO_OPERATIONS"
    else:
        raise AssertionError("mismatched provider role was accepted")
