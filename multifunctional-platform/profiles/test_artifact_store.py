"""Synthetic acceptance checks for the local-volume C05 backend slice."""

import base64
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event

import pytest
from jsonschema import Draft202012Validator
from fastapi import FastAPI
from fastapi.testclient import TestClient

import artifact_store
from artifact_store import AssetError, VolumeAssetStore
from artifact_store_api import attach_artifact_store_api
from artifact_raw_adapter import C05RawAssetAdapter
from source_observation import RawCaptureHTTP, build_source_observation, capture_and_commit


OWNER = {"subject": "producer-a", "write_scopes": ["source"], "read_scopes": ["source"]}
OTHER = {"subject": "producer-b", "write_scopes": ["source"], "read_scopes": ["source"]}
UNAUTHORIZED = {"subject": "outsider", "write_scopes": [], "read_scopes": []}
BACKUP = {"subject": "backup", "read_scopes": ["maintenance"], "write_scopes": []}
IMPORTER = {
    "subject": "restore-agent",
    "read_scopes": ["maintenance", "source"],
    "write_scopes": ["maintenance", "source"],
}
BODY = b"synthetic source body"


def spec(data=BODY, media="text/plain"):
    return {
        "byte_length": len(data),
        "media_type": media,
        "sha256": hashlib.sha256(data).hexdigest(),
        "metadata": {
            "kind": "source_original",
            "scope": "source",
            "privacy": "public_source",
            "source_url": "https://example.test/item",
            "rights_evidence": [],
        },
    }


def put(store, data=BODY, media="text/plain", operation="op-1"):
    started = store.begin(
        OWNER,
        {
            "mode": "create",
            "operation_id": operation,
            "trace_id": "trace-1",
            "spec": spec(data, media),
        },
    )
    upload = started["upload"]
    store.write_chunk(
        OWNER,
        {
            "upload_id": upload["upload_id"],
            "offset": 0,
            "byte_length": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "data_base64": base64.b64encode(data).decode(),
        },
    )
    return store.finalize(OWNER, {"upload_id": upload["upload_id"], "operation_id": operation})


@pytest.mark.skipif(os.name != "posix", reason="C05 maintenance uses directory descriptors")
def test_reclaim_finalized_staging_preserves_receipt_and_blocks_wrong_scope_or_files(tmp_path):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    upload, = store.stage.iterdir()
    chunk, = upload.iterdir()
    request = {"upload_id": upload.name, "asset": record["asset"]}
    maintenance = {**OWNER, "write_scopes": ["maintenance"]}
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        store.reclaim_finalized_staging(OWNER, request)
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        store.reclaim_finalized_staging(IMPORTER, request)

    unrelated = upload / "untracked"
    unrelated.write_bytes(b"keep")
    with pytest.raises(AssetError, match="STAGING_RECLAIM_UNEXPECTED_FILE"):
        store.reclaim_finalized_staging(maintenance, request)
    assert chunk.read_bytes() == BODY
    unrelated.unlink()
    allocated = chunk.stat().st_blocks * 512
    first = store.reclaim_finalized_staging(maintenance, request)
    assert first == {**request, "chunks_removed": 1, "allocated_bytes": allocated}
    assert store.reclaim_finalized_staging(maintenance, request) == {
        **request, "chunks_removed": 0, "allocated_bytes": 0,
    }
    assert not upload.exists()
    reopened = VolumeAssetStore(tmp_path)
    assert reopened.finalize(OWNER, {"upload_id": upload.name, "operation_id": "op-1"}) == record
    assert reopened.head(OWNER, {"asset": record["asset"]}) == record
    assert base64.b64decode(reopened.read_chunk(
        OWNER, {"asset": record["asset"], "offset": 0, "max_bytes": len(BODY)}
    )["data_base64"]) == BODY


def test_begin_chunk_finalize_read_and_receipt_are_stable(tmp_path):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    assert record["integrity"] == "verified"
    assert store.head(OWNER, {"asset": record["asset"]}) == record
    read = store.read_chunk(OWNER, {"asset": record["asset"], "offset": 0, "max_bytes": 100})
    assert base64.b64decode(read["data_base64"]) == BODY
    assert read["eof"] is True
    finalized = store.begin(
        OWNER, {"mode": "create", "operation_id": "op-1", "trace_id": "trace-1", "spec": spec()}
    )
    assert finalized == {"state": "finalized", "record": record}


def test_begin_and_inspect_upload_replies_match_pinned_contract_datetime(tmp_path):
    contract = json.loads(
        (Path(__file__).parents[1]
         / "contracts/recipes-v1/specs/integration/schemas.json").read_text(encoding="utf-8")
    )
    store = VolumeAssetStore(tmp_path)
    request = {
        "mode": "create",
        "operation_id": "contract-time-op",
        "trace_id": "contract-time-trace",
        "spec": spec(),
    }
    begin = store.begin(OWNER, request)
    inspect = store.inspect_upload(OWNER, request["operation_id"])
    validator = Draft202012Validator({
        "$defs": contract["$defs"], "$ref": "#/$defs/CoreAssetBeginReply"
    })
    assert list(validator.iter_errors(begin)) == []
    inspect_validator = Draft202012Validator({
        "$defs": contract["$defs"], "$ref": "#/$defs/CoreAssetInspectReply"
    })
    assert list(inspect_validator.iter_errors(inspect)) == []
    assert begin == inspect
    assert begin["upload"]["expires_at"].endswith("Z")


def test_operation_id_is_idempotent_only_for_same_spec(tmp_path):
    store = VolumeAssetStore(tmp_path)
    request = {"mode": "create", "operation_id": "op-1", "trace_id": "trace-1", "spec": spec()}
    first = store.begin(OWNER, request)
    assert store.begin(OWNER, request) == first
    with pytest.raises(AssetError, match="INPUT_CONFLICT"):
        store.begin(OWNER, {**request, "spec": spec(b"different")})


def test_incomplete_and_wrong_mime_never_publish(tmp_path):
    store = VolumeAssetStore(tmp_path)
    started = store.begin(
        OWNER, {"mode": "create", "operation_id": "op-1", "trace_id": "trace-1", "spec": spec()}
    )
    with pytest.raises(AssetError, match="ASSET_INCOMPLETE"):
        store.finalize(OWNER, {"upload_id": started["upload"]["upload_id"], "operation_id": "op-1"})
    with pytest.raises(AssetError, match="MEDIA_TYPE_REJECTED"):
        put(store, media="image/png", operation="op-2")
    assert store.inspect_upload(OWNER, "op-2")["state"] == "staging"


def test_chunk_integer_fields_reject_json_booleans(tmp_path):
    store = VolumeAssetStore(tmp_path)
    data = b"x"
    started = store.begin(
        OWNER,
        {"mode": "create", "operation_id": "bool-op", "trace_id": "bool-trace", "spec": spec(data)},
    )["upload"]
    chunk = {
        "upload_id": started["upload_id"],
        "offset": 0,
        "byte_length": True,
        "sha256": hashlib.sha256(data).hexdigest(),
        "data_base64": base64.b64encode(data).decode(),
    }
    with pytest.raises(AssetError, match="INPUT_INVALID"):
        store.write_chunk(OWNER, chunk)
    chunk["byte_length"] = 1
    chunk["offset"] = True
    with pytest.raises(AssetError, match="INPUT_INVALID"):
        store.write_chunk(OWNER, chunk)
    assert store.inspect_upload(OWNER, "bool-op")["upload"]["next_offset"] == 0

    record = put(store, operation="bool-read-op")
    with pytest.raises(AssetError, match="INPUT_INVALID"):
        store.read_chunk(OWNER, {"asset": record["asset"], "offset": True, "max_bytes": 1})
    with pytest.raises(AssetError, match="INPUT_INVALID"):
        store.read_chunk(OWNER, {"asset": record["asset"], "offset": 0, "max_bytes": True})


def test_acl_blocks_foreign_reader_and_writer(tmp_path):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    assert store.head(OTHER, {"asset": record["asset"]}) == record
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        store.head(UNAUTHORIZED, {"asset": record["asset"]})
    started = store.begin(
        OWNER, {"mode": "create", "operation_id": "op-2", "trace_id": "trace-2", "spec": spec(b"x")}
    )
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        store.write_chunk(
            OTHER,
            {
                "upload_id": started["upload"]["upload_id"],
                "offset": 0,
                "byte_length": 1,
                "sha256": hashlib.sha256(b"x").hexdigest(),
                "data_base64": base64.b64encode(b"x").decode(),
            },
        )


def test_revision_is_immutable_and_parent_uses_cas(tmp_path):
    store = VolumeAssetStore(tmp_path)
    first = put(store)
    data = b"revised source body"

    def staged(operation, content):
        start = store.begin(
            OWNER,
            {
                "mode": "revise",
                "operation_id": operation,
                "trace_id": operation,
                "spec": spec(content),
                "parent": first["asset"],
            },
        )["upload"]
        store.write_chunk(
            OWNER,
            {
                "upload_id": start["upload_id"],
                "offset": 0,
                "byte_length": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "data_base64": base64.b64encode(content).decode(),
            },
        )
        return start["upload_id"]

    upload_id = staged("op-revise", data)
    stale_id = staged("op-stale", b"another revision")
    second = store.finalize(OWNER, {"upload_id": upload_id, "operation_id": "op-revise"})
    assert second["asset"]["asset_id"] == first["asset"]["asset_id"]
    assert second["asset"]["revision"] == first["asset"]["revision"] + 1
    assert store.head(OWNER, {"asset": first["asset"]}) == first
    with pytest.raises(AssetError, match="INPUT_CONFLICT"):
        store.finalize(OWNER, {"upload_id": stale_id, "operation_id": "op-stale"})


def test_finalize_recovers_after_crash_between_object_rename_and_manifest_commit(
    tmp_path, monkeypatch
):
    store = VolumeAssetStore(tmp_path)
    started = store.begin(
        OWNER,
        {
            "mode": "create",
            "operation_id": "recover-op",
            "trace_id": "trace-recover",
            "spec": spec(),
        },
    )["upload"]
    store.write_chunk(
        OWNER,
        {
            "upload_id": started["upload_id"],
            "offset": 0,
            "byte_length": len(BODY),
            "sha256": hashlib.sha256(BODY).hexdigest(),
            "data_base64": base64.b64encode(BODY).decode(),
        },
    )
    replace = artifact_store.os.replace
    crashed = False

    def fail_after_rename(source, target):
        nonlocal crashed
        replace(source, target)
        if not crashed:
            crashed = True
            raise OSError("synthetic crash after durable object rename")

    monkeypatch.setattr(artifact_store.os, "replace", fail_after_rename)
    with pytest.raises(OSError, match="synthetic crash"):
        store.finalize(OWNER, {"upload_id": started["upload_id"], "operation_id": "recover-op"})
    monkeypatch.setattr(artifact_store.os, "replace", replace)
    recovered = store.finalize(
        OWNER, {"upload_id": started["upload_id"], "operation_id": "recover-op"}
    )
    assert recovered["integrity"] == "verified"
    assert (
        store.finalize(OWNER, {"upload_id": started["upload_id"], "operation_id": "recover-op"})
        == recovered
    )
    assert (
        base64.b64decode(
            store.read_chunk(OWNER, {"asset": recovered["asset"], "offset": 0, "max_bytes": 100})[
                "data_base64"
            ]
        )
        == BODY
    )


def test_persisted_manifest_has_no_physical_path_or_supplied_filename(tmp_path):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    serialized = json.dumps(record)
    assert str(tmp_path) not in serialized
    assert "filename" not in serialized


def test_http_routes_reuse_authenticated_principal_dependency(tmp_path):
    app = FastAPI()
    attach_artifact_store_api(
        app, store=VolumeAssetStore(tmp_path), principal_dependency=lambda: OWNER
    )
    client = TestClient(app)
    response = client.post(
        "/v1/artifact-store/begin",
        json={
            "mode": "create",
            "operation_id": "http-op",
            "trace_id": "http-trace",
            "spec": spec(),
        },
    )
    assert response.status_code == 200
    upload = response.json()["upload"]
    assert (
        client.post(
            "/v1/artifact-store/finalize",
            json={"upload_id": upload["upload_id"], "operation_id": "http-op"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/v1/artifact-store/head",
            json={"asset": {"asset_id": "missing", "revision": 1, "sha256": "0" * 64}},
        ).status_code
        == 404
    )
    assert client.post("/v1/artifact-store/import-begin", json={}).status_code == 422
    assert client.post("/v1/artifact-store/import-seal", json={}).status_code == 422
    assert client.post("/v1/artifact-store/pin", json={}).status_code == 503


def test_source_raw_capture_uses_c05_and_preserves_exact_bytes(tmp_path):
    store = VolumeAssetStore(tmp_path)
    raw_store = C05RawAssetAdapter(store, principal=OWNER)

    class SyntheticHTTP:
        def get(self, url, headers=None):
            return 200, BODY, {"etag": '"synthetic"'}, url

    capture = RawCaptureHTTP(SyntheticHTTP(), raw_store)
    status, content, headers, url = capture.get("https://feed.example.test/rss")
    assert (status, content, headers["etag"], url) == (
        200,
        BODY,
        '"synthetic"',
        "https://feed.example.test/rss",
    )
    receipt = capture.receipts[0]
    ref = {
        "asset_id": receipt["asset_id"],
        "revision": receipt["revision"],
        "sha256": receipt["sha256"],
    }
    record = store.head(OWNER, {"asset": ref})
    data = store.read_chunk(OWNER, {"asset": record["asset"], "offset": 0, "max_bytes": 262144})
    assert base64.b64decode(data["data_base64"]) == BODY
    assert receipt["size_bytes"] == len(BODY)

    envelope = build_source_observation(
        instance_id="news-c05-test",
        source_id="feed-1",
        cursor=None,
        url=url,
        fetched_at="2026-11-26T12:00:00Z",
        raw_sha256=receipt["sha256"],
        parser_version="rss-v1",
        rights={"status": "unknown", "basis": "synthetic fixture", "evidence_hashes": []},
        completeness="complete",
    )

    def commit_page(observation, raw_receipt, cursor, revision):
        assert raw_receipt["asset_id"] == receipt["asset_id"]
        return {
            "cursor_revision": revision + 1,
            "cursor": cursor,
            "observation_hash": hashlib.sha256(
                json.dumps(
                    observation, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest(),
        }

    committed = capture_and_commit(
        content=BODY,
        raw_store=raw_store,
        observation=envelope,
        next_cursor={"etag": '"synthetic"'},
        expected_cursor_revision=0,
        commit_page=commit_page,
    )
    assert committed["raw_asset"]["sha256"] == receipt["sha256"]


def test_source_raw_adapter_reconciles_same_operation_finalized_by_peer(tmp_path, monkeypatch):
    store = VolumeAssetStore(tmp_path)
    raw_store = C05RawAssetAdapter(store, principal=OWNER)
    operation_id = "raw-" + hashlib.sha256(BODY).hexdigest()[:48]
    original_write_chunk = store.write_chunk

    def peer_finishes_upload(principal, request):
        original_write_chunk(principal, request)
        store.finalize(
            principal,
            {"upload_id": request["upload_id"], "operation_id": operation_id},
        )
        raise AssetError("ACCESS_DENIED")

    monkeypatch.setattr(store, "write_chunk", peer_finishes_upload)
    receipt = raw_store.put(BODY, expected_sha256=hashlib.sha256(BODY).hexdigest())
    record = store.head(OWNER, {"asset": {
        "asset_id": receipt["asset_id"],
        "revision": receipt["revision"],
        "sha256": receipt["sha256"],
    }})

    assert receipt["sha256"] == hashlib.sha256(BODY).hexdigest()
    assert record["integrity"] == "verified"


def test_export_checkpoint_is_frozen_paginated_and_requires_maintenance_scope(tmp_path):
    store = VolumeAssetStore(tmp_path)
    first = put(store)
    second = put(store, b"second immutable file", operation="op-2")
    page_one = store.export_manifest(BACKUP, {"checkpoint_id": "checkpoint-1", "limit": 1})
    assert page_one["total_revisions"] == 2
    assert len(page_one["entries"]) == 1
    assert page_one["next_cursor"]
    assert page_one["entries"][0]["pins"] == []

    put(store, b"added after checkpoint", operation="op-3")
    page_two = store.export_manifest(
        BACKUP,
        {"checkpoint_id": "checkpoint-1", "limit": 20, "cursor": page_one["next_cursor"]},
    )
    assert page_two["total_revisions"] == 2
    assert len(page_two["entries"]) == 1
    assert {first["asset"]["asset_id"], second["asset"]["asset_id"]} == {
        page_one["entries"][0]["record"]["asset"]["asset_id"],
        page_two["entries"][0]["record"]["asset"]["asset_id"],
    }
    assert page_two["manifest_sha256"] == page_one["manifest_sha256"]
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        store.export_manifest(OWNER, {"checkpoint_id": "checkpoint-other", "limit": 10})


def test_export_import_seal_preserves_ids_metadata_and_exact_bytes(tmp_path):
    source = VolumeAssetStore(tmp_path / "source")
    destination = VolumeAssetStore(tmp_path / "destination")
    original_records = [
        put(source),
        put(source, b"another exact source payload", operation="op-2"),
    ]
    page = source.export_manifest(BACKUP, {"checkpoint_id": "restore-checkpoint", "limit": 20})
    assert page["total_revisions"] == 2

    for index, entry in enumerate(page["entries"]):
        record = entry["record"]
        begin = destination.import_begin(
            IMPORTER,
            {
                "checkpoint_id": page["checkpoint_id"],
                "manifest_sha256": page["manifest_sha256"],
                "operation_id": f"restore-op-{index}",
                "entry": entry,
            },
        )
        upload = begin["upload"]
        offset = 0
        while offset < record["byte_length"]:
            size = min(262144, record["byte_length"] - offset)
            block = source.read_chunk(
                OWNER, {"asset": record["asset"], "offset": offset, "max_bytes": size}
            )
            raw = base64.b64decode(block["data_base64"])
            destination.write_chunk(
                IMPORTER,
                {
                    "upload_id": upload["upload_id"],
                    "offset": offset,
                    "byte_length": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "data_base64": base64.b64encode(raw).decode(),
                },
            )
            offset += len(raw)
        restored = destination.finalize(
            IMPORTER,
            {"upload_id": upload["upload_id"], "operation_id": f"restore-op-{index}"},
        )
        assert restored == record
        if index == 0:
            with pytest.raises(AssetError, match="ASSET_INCOMPLETE"):
                destination.import_seal(
                    IMPORTER,
                    {
                        "checkpoint_id": page["checkpoint_id"],
                        "manifest_sha256": page["manifest_sha256"],
                        "total_revisions": page["total_revisions"],
                        "operation_id": "premature-seal",
                    },
                )

    seal_request = {
        "checkpoint_id": page["checkpoint_id"],
        "manifest_sha256": page["manifest_sha256"],
        "total_revisions": page["total_revisions"],
        "operation_id": "restore-seal-1",
    }
    sealed = destination.import_seal(IMPORTER, seal_request)
    assert sealed["state"] == "verified"
    assert destination.import_seal(IMPORTER, seal_request) == sealed
    verify_request = {key: value for key, value in seal_request.items() if key != "operation_id"}
    assert destination.verify_import_checkpoint(BACKUP, **verify_request) == sealed
    with pytest.raises(AssetError, match="ACCESS_DENIED"):
        destination.verify_import_checkpoint(OWNER, **verify_request)
    with pytest.raises(AssetError, match="CHECKPOINT_NOT_FOUND"):
        destination.verify_import_checkpoint(BACKUP, **{**verify_request, "checkpoint_id": "absent"})
    with pytest.raises(AssetError, match="INPUT_CONFLICT"):
        destination.verify_import_checkpoint(BACKUP, **{**verify_request, "manifest_sha256": "0" * 64})
    for record in original_records:
        assert destination.head(IMPORTER, {"asset": record["asset"]}) == record
        readback = destination.read_chunk(
            IMPORTER, {"asset": record["asset"], "offset": 0, "max_bytes": 262144}
        )
        assert (
            hashlib.sha256(base64.b64decode(readback["data_base64"])).hexdigest()
            == record["asset"]["sha256"]
        )
    object_path = next(destination.objects.iterdir())
    object_path.write_bytes(b"X" * object_path.stat().st_size)
    assert destination.import_seal(IMPORTER, seal_request) == sealed
    with pytest.raises(AssetError, match="HASH_MISMATCH"):
        destination.verify_import_checkpoint(BACKUP, **verify_request)
    object_path.unlink()
    with pytest.raises(AssetError, match="ASSET_INCOMPLETE"):
        destination.verify_import_checkpoint(BACKUP, **verify_request)


def test_empty_export_checkpoint_can_be_imported_and_sealed(tmp_path):
    source = VolumeAssetStore(tmp_path / "empty-source")
    destination = VolumeAssetStore(tmp_path / "empty-destination")
    manifest = source.export_manifest(BACKUP, {"checkpoint_id": "empty-checkpoint", "limit": 20})
    assert manifest["entries"] == [] and manifest["total_revisions"] == 0
    seal = destination.import_seal(
        IMPORTER,
        {
            "checkpoint_id": manifest["checkpoint_id"],
            "manifest_sha256": manifest["manifest_sha256"],
            "total_revisions": 0,
            "operation_id": "empty-seal",
        },
    )
    assert seal["state"] == "verified"


def test_pin_is_ed25519_signed_idempotent_and_included_in_export(tmp_path):
    crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    key = crypto.Ed25519PrivateKey.generate()
    request = {
        "asset": record["asset"],
        "reference_id": "news-observation-1",
        "scope": "source",
    }
    pin = store.pin(OWNER, request, signer=key.sign, key_id="test-key-v1")
    signature = base64.urlsafe_b64decode(pin["signature"] + "==")
    unsigned = {key_name: value for key_name, value in pin.items() if key_name != "signature"}
    key.public_key().verify(
        signature,
        json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
    )
    assert store.pin(OWNER, request, signer=key.sign, key_id="rotated-key") == pin
    exported = store.export_manifest(BACKUP, {"checkpoint_id": "pin-export", "limit": 20})
    assert exported["entries"][0]["pins"] == [
        {"asset": record["asset"], "reference_id": "news-observation-1", "scope": "source"}
    ]


def _retention_proof(authorization_id, request):
    return {
        "verified": True,
        "decision": "approved",
        "authorization_id": authorization_id,
        "asset": request["asset"],
        "checkpoint_id": request["checkpoint_id"],
        "unreferenced_evidence": request["unreferenced_evidence"],
        "decision_sha256": "a" * 64,
        "writer_barrier": True,
        "references_clear": True,
        "holds_clear": True,
        "historical_refs_clear": True,
        "unknown_refs_clear": True,
    }


def _purge_request(record, evidence_record, checkpoint="purge-checkpoint"):
    return {
        "asset": record["asset"],
        "operation_id": "purge-op-1",
        "checkpoint_id": checkpoint,
        "authorization_id": "retention-auth-1",
        "unreferenced_evidence": [evidence_record["asset"]],
    }


@pytest.mark.parametrize(
    ("damage", "code"),
    [("retired", "ASSET_RETIRED"), ("missing", "ASSET_INCOMPLETE"), ("corrupted", "HASH_MISMATCH")],
)
def test_raw_capture_replay_requires_current_source_bytes(tmp_path, damage, code):
    store = VolumeAssetStore(tmp_path)
    adapter = C05RawAssetAdapter(store, principal=OWNER)
    digest = hashlib.sha256(BODY).hexdigest()
    receipt = adapter.put(BODY, expected_sha256=digest)
    assert adapter.put(BODY, expected_sha256=digest) == receipt
    object_path = next(store.objects.iterdir())
    if damage == "retired":
        ref = {key: receipt[key] for key in ("asset_id", "revision", "sha256")}
        evidence = put(store, b"rights evidence", operation="op-evidence")
        store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
        store.purge(IMPORTER, _purge_request({"asset": ref}, evidence),
                    retention_authorizer=_retention_proof)
    elif damage == "missing":
        object_path.unlink()
    else:
        object_path.write_bytes(b"x" * len(BODY))

    with pytest.raises(AssetError, match=code):
        adapter.put(BODY, expected_sha256=digest)
    historical = store.inspect_upload(OWNER, "raw-" + digest[:48])
    assert historical["record"]["receipt_id"] == receipt["receipt_id"]


@pytest.mark.parametrize(
    ("reference_kind", "blocked_by"),
    [("pin", "CHECKPOINT_STALE"), ("rights", "RETENTION_BLOCKED"), ("revision_parent", "RETENTION_BLOCKED")],
)
def test_c05_reference_write_cannot_race_hot_retirement(tmp_path, monkeypatch, reference_kind, blocked_by):
    store = VolumeAssetStore(tmp_path)
    target = put(store)
    evidence = put(store, b"rights evidence", operation="op-evidence")
    store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
    request = _purge_request(target, evidence)
    ref = target["asset"]
    original_db = store._db
    races = []
    armed = True

    @contextmanager
    def interleaved_writer():
        nonlocal armed
        with original_db() as db:
            yield db
        if armed:
            armed = False
            try:
                store.purge(IMPORTER, request, retention_authorizer=_retention_proof)
            except AssetError as error:
                races.append(error.code)
            else:
                races.append("retired")

    monkeypatch.setattr(store, "_db", interleaved_writer)
    if reference_kind == "pin":
        pin = store.pin(OWNER, {"asset": ref, "reference_id": "test-reference", "scope": "source"},
                        signer=lambda _data: b"x" * 64, key_id="fixture")
        assert pin["pin"]["asset"] == ref
    else:
        upload = {"mode": "create", "operation_id": "dependent", "trace_id": "trace",
                  "spec": spec(b"new revision contents")}
        if reference_kind == "rights":
            upload["spec"]["metadata"]["rights_evidence"] = [ref]
        else:
            upload.update(mode="revise", parent=ref)
        assert store.begin(OWNER, upload)["state"] == "staging"
    assert races == [blocked_by]
    assert store.verify_asset(OWNER, ref) == target


def test_purge_requires_exact_checkpoint_and_authorized_proof(tmp_path):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    evidence = put(store, b"rights evidence", operation="op-evidence")
    store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
    request = _purge_request(record, evidence)
    called = []

    def authorize(auth_id, proof_request):
        called.append((auth_id, proof_request))
        return _retention_proof(auth_id, proof_request)

    result = store.purge(IMPORTER, request, retention_authorizer=authorize)
    assert result["state"] == "retired"
    assert result["asset"] == record["asset"]
    assert len(called) == 1
    with pytest.raises(AssetError, match="ASSET_RETIRED"):
        store.head(OWNER, {"asset": record["asset"]})
    manifest = store.export_manifest(BACKUP, {"checkpoint_id": "after-purge", "limit": 20})
    assert len(manifest["entries"]) == 1
    assert manifest["entries"][0]["record"]["asset"] == evidence["asset"]
    assert store.purge(IMPORTER, request, retention_authorizer=authorize) == result
    assert len(called) == 1


def test_purge_rejects_stale_checkpoint_before_authorization(tmp_path):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    evidence = put(store, b"rights evidence", operation="op-evidence")
    store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
    put(store, b"new asset after checkpoint", operation="op-2")
    called = False

    def authorize(auth_id, proof_request):
        nonlocal called
        called = True
        return _retention_proof(auth_id, proof_request)

    with pytest.raises(AssetError, match="CHECKPOINT_STALE"):
        store.purge(IMPORTER, _purge_request(record, evidence), retention_authorizer=authorize)
    assert called is False


def test_purge_blocks_pinned_asset_before_authorization(tmp_path):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    evidence = put(store, b"rights evidence", operation="op-evidence")
    store.pin(
        OWNER,
        {"asset": record["asset"], "reference_id": "live-material-1", "scope": "source"},
        signer=lambda payload: b"s" * 64,
        key_id="test-key-v1",
    )
    store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
    called = False

    def authorize(auth_id, proof_request):
        nonlocal called
        called = True
        return _retention_proof(auth_id, proof_request)

    with pytest.raises(AssetError, match="RETENTION_BLOCKED"):
        store.purge(
            IMPORTER,
            _purge_request(record, evidence),
            retention_authorizer=authorize,
        )
    assert called is False


def test_purge_recovers_after_object_unlink_crash_without_reauthorization(tmp_path, monkeypatch):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    evidence = put(store, b"rights evidence", operation="op-evidence")
    store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
    request = _purge_request(record, evidence)
    calls = 0

    def authorize(auth_id, proof_request):
        nonlocal calls
        calls += 1
        return _retention_proof(auth_id, proof_request)

    original_unlink = type(store.objects.joinpath("dummy")).unlink
    crashed = False

    def fail_after_unlink(path, *args, **kwargs):
        nonlocal crashed
        result = original_unlink(path, *args, **kwargs)
        if path.parent == store.objects and not crashed:
            crashed = True
            raise OSError("synthetic crash after object unlink")
        return result

    monkeypatch.setattr(type(store.objects.joinpath("dummy")), "unlink", fail_after_unlink)
    with pytest.raises(OSError, match="synthetic crash"):
        store.purge(IMPORTER, request, retention_authorizer=authorize)
    monkeypatch.setattr(type(store.objects.joinpath("dummy")), "unlink", original_unlink)
    recovered = store.purge(IMPORTER, request, retention_authorizer=None)
    assert recovered["state"] == "retired"
    assert calls == 1


@pytest.mark.skipif(os.name != "posix", reason="requires directory fsync")
def test_purge_retry_syncs_unlinked_object_before_recording_retirement(tmp_path, monkeypatch):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    evidence = put(store, b"rights evidence", operation="op-evidence")
    store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
    request = _purge_request(record, evidence)
    real_fsync = os.fsync
    directory_inode = store.objects.stat().st_ino
    sync_attempts = []

    def sync(fd):
        assert os.fstat(fd).st_ino == directory_inode
        sync_attempts.append(fd)
        if len(sync_attempts) == 1:
            raise OSError("synthetic directory sync failure")
        real_fsync(fd)

    monkeypatch.setattr(artifact_store.os, "fsync", sync)
    with pytest.raises(AssetError, match="STORAGE_INVALID"):
        store.purge(IMPORTER, request, retention_authorizer=_retention_proof)
    with store._db() as db:
        assert db.execute("SELECT state FROM purge_audit").fetchone()["state"] == "purging"
    recovered = store.purge(IMPORTER, request, retention_authorizer=None)
    assert recovered["state"] == "retired"
    assert store.purge(IMPORTER, request, retention_authorizer=None) == recovered
    assert len(sync_attempts) == 2


def test_concurrent_purge_retry_returns_the_original_receipt(tmp_path, monkeypatch):
    store = VolumeAssetStore(tmp_path)
    record = put(store)
    evidence = put(store, b"rights evidence", operation="op-evidence")
    store.export_manifest(BACKUP, {"checkpoint_id": "purge-checkpoint", "limit": 20})
    request = _purge_request(record, evidence)
    real_unlink = Path.unlink
    about_to_unlink = Event()
    retry_started = Event()
    release_unlink = Event()
    unlink_attempts = []

    def unlink(path, *args, **kwargs):
        if path.parent == store.objects:
            unlink_attempts.append(path)
            if len(unlink_attempts) == 1:
                about_to_unlink.set()
                assert release_unlink.wait(5)
        return real_unlink(path, *args, **kwargs)

    def retry():
        retry_started.set()
        return store.purge(IMPORTER, request, retention_authorizer=None)

    monkeypatch.setattr(Path, "unlink", unlink)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(store.purge, IMPORTER, request, retention_authorizer=_retention_proof)
        try:
            assert about_to_unlink.wait(5)
            second = pool.submit(retry)
            assert retry_started.wait(5)
            with pytest.raises(TimeoutError):
                second.result(timeout=0.25)
        finally:
            release_unlink.set()
        assert first.result(timeout=5) == second.result(timeout=5)
    assert len(unlink_attempts) == 1


def test_purge_http_route_fails_closed_without_retention_authorizer(tmp_path):
    app = FastAPI()
    attach_artifact_store_api(
        app, store=VolumeAssetStore(tmp_path), principal_dependency=lambda: IMPORTER
    )
    response = TestClient(app).post("/v1/artifact-store/purge", json={})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "RETENTION_AUTHORIZER_UNAVAILABLE"
