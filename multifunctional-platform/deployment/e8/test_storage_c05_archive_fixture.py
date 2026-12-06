"""Synthetic regression for exact C05 archive copy and restore proof."""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import jsonschema
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import storage_c05_archive_fixture as archive_fixture
from artifact_store import VolumeAssetStore
from volume_checkpoint import make_archive, restore_archive
from storage_governance import evaluate_storage, plan_retention, validate_archive_restore_proof
from retention_proposal import (
    build_retention_review_proposal,
    preflight_retention_review_proposal,
)


SOURCE = {"subject": "source-writer", "read_scopes": ["source", "maintenance"],
          "write_scopes": ["source", "maintenance"]}
ARCHIVE = {"subject": "archive-writer", "read_scopes": ["source", "maintenance"],
           "write_scopes": ["source", "maintenance"]}
NOW = datetime(2026, 11, 28, tzinfo=timezone.utc)


def _policy():
    return {
        "schema": "storage-policy-v1", "policy_id": "e8-news-storage", "revision": 7,
        "profile": "news", "mode": "dry_run", "synthetic_only": True,
        "metric_max_age_seconds": 600, "backup_max_age_seconds": 86400,
        "restore_max_age_seconds": 604800,
        "volumes": [{
            "volume_id": "hot", "mount_path": "/srv/hot", "sharing_scope": "instance",
            "consumers": ["c05"], "hard_free_bytes": 100, "soft_free_bytes": 200,
            "hard_free_inodes": 10, "soft_free_inodes": 20,
            "wal_peak_bytes": 0, "temporary_peak_bytes": 0, "restore_reserve_bytes": 0,
            "log_reserve_bytes": 0, "backup_build_reserve_bytes": 0, "measured_peak_bytes": 0,
            "temporary_peak_inodes": 0, "restore_reserve_inodes": 0,
            "log_reserve_inodes": 0, "backup_build_reserve_inodes": 0,
            "measured_peak_inodes": 0,
        }, {
            "volume_id": "archive", "mount_path": "/srv/archive", "sharing_scope": "instance",
            "consumers": ["c05"], "hard_free_bytes": 100, "soft_free_bytes": 200,
            "hard_free_inodes": 10, "soft_free_inodes": 20,
            "wal_peak_bytes": 0, "temporary_peak_bytes": 0, "restore_reserve_bytes": 0,
            "log_reserve_bytes": 0, "backup_build_reserve_bytes": 0, "measured_peak_bytes": 0,
            "temporary_peak_inodes": 0, "restore_reserve_inodes": 0,
            "log_reserve_inodes": 0, "backup_build_reserve_inodes": 0,
            "measured_peak_inodes": 0,
        }],
        "data_classes": [{
            "class_id": "raw", "owner": "news",
            "locations": [{"kind": "path", "reference": "/srv/hot/raw"}],
            "restore_procedure": "C05 import then exact asset ref and content SHA read-back",
            "dedupe_keys_hot": True,
            "protected_states": ["sending", "unknown", "quarantine", "disputed"],
            "max_hot_bytes": 100000, "hot_retention_days": 30,
            "archive_allowed": True, "archive_after_days": 60,
            "archive_retention_days": 365, "auto_expire": False,
        }],
    }


def _storage_report(policy):
    stamp = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
    components = (
        "postgres_database", "postgres_wal", "c05_media_raw", "postiz", "temporal",
        "search", "backup_archive", "docker", "temporary",
    )
    sample = {
        "schema": "storage-snapshot-v1", "instance_id": "e8-news-fixture", "profile": "news",
        "observed_at": stamp,
        "volumes": [{
            "volume_id": volume["volume_id"], "mount_path": volume["mount_path"], "mounted": True,
            "consumers": volume["consumers"], "total_bytes": 10000, "free_bytes": 5000,
            "total_inodes": 10000, "free_inodes": 5000,
        } for volume in policy["volumes"]],
        "postgres": [{"cluster_id": "e8-cluster", "database": "e8-news-fixture",
                      "database_bytes": 1000, "wal_bytes": 100,
                      "relation_size_method": "pg_total_relation_size",
                      "relation_scope": "non_toast_user_tables", "relations": []}],
        "components": [{"component_id": item, "volume_id": "hot", "path": f"/srv/hot/{item}",
                        "state": "measured", "bytes": 10, "inodes": 1} for item in components],
        "data_class_bytes": {"raw": 100},
        "critical_services": {name: "ready" for name in (
            "editorial_db", "job_api", "artifact_store", "durable_attempt_journal",
        )},
        "backup_restore": {"last_verified_backup_at": stamp, "last_restore_test_at": stamp,
                           "last_restore_test_state": "passed"},
    }
    report = evaluate_storage(sample, policy, now=NOW)
    report["policy_id"] = policy["policy_id"]
    report["policy_revision"] = policy["revision"]
    report["policy_sha256"] = hashlib.sha256(json.dumps(
        policy, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    return report


def _retention_record(asset_ref, byte_length):
    return {
        "resource_id": asset_ref["asset_id"], "instance_id": "e8-news-fixture", "profile": "news",
        "data_class": "raw", "state": "completed", "created_at": "2026-01-01T00:00:00Z",
        "bytes": byte_length, "sha256": asset_ref["sha256"],
        "asset_revision": asset_ref["revision"], "ref_count": 0,
        "dedup_key_hot": True, "used_or_cancelled": False, "temporary": False,
        "expires_at": None, "archive_ref": None, "archive_readback_verified": False,
        "archive_restore_verified": False, "active": False, "pinned": False,
        "has_live_links": False, "has_claim": False, "has_approval": False,
        "has_dispatch": False, "has_receipt": False, "sending_or_unknown": False,
        "quarantined": False, "disputed": False, "legal_hold": False,
    }


def _put(store, data):
    ref_spec = {
        "byte_length": len(data), "media_type": "text/plain",
        "sha256": hashlib.sha256(data).hexdigest(),
        "metadata": {"kind": "source_original", "scope": "source", "privacy": "public_source",
                     "source_url": "https://fixture.invalid/news/1", "rights_evidence": []},
    }
    begin = store.begin(SOURCE, {"mode": "create", "operation_id": "e8-source-put",
                                 "trace_id": "e8-source-trace", "spec": ref_spec})
    upload = begin["upload"]
    for offset in range(0, len(data), store.chunk_limit):
        content = data[offset:offset + store.chunk_limit]
        store.write_chunk(SOURCE, {
            "upload_id": upload["upload_id"], "offset": offset, "byte_length": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "data_base64": base64.b64encode(content).decode(),
        })
    record = store.finalize(SOURCE, {"upload_id": upload["upload_id"], "operation_id": "e8-source-put"})
    return record["asset"], record


def test_d10_volume_restore_keeps_signed_pin_without_minting_one(tmp_path):
    source = VolumeAssetStore(tmp_path / "source")
    asset, _ = _put(source, b"immutable pinned evidence")
    request = {"asset": asset, "scope": "source", "reference_id": "d10-reference"}
    key = Ed25519PrivateKey.generate()
    scope = {"pin_request": request, "public_key": key.public_key(), "key_id": "fixture"}
    fingerprint = archive_fixture.fingerprint_c05_checkpoint_pin
    with pytest.raises(ValueError, match="E8_C05_CHECKPOINT_PIN_MISSING"):
        fingerprint(source, SOURCE, **scope)
    source.pin(SOURCE, request, signer=key.sign, key_id="fixture")
    expected = fingerprint(source, SOURCE, **scope)
    package = tmp_path / "checkpoint.tar"
    make_archive(source.root, package)
    target = tmp_path / "target"
    target.mkdir()
    restore_archive(package, target)
    restored = VolumeAssetStore(target)
    assert fingerprint(restored, SOURCE, **scope) == expected
    with pytest.raises(ValueError, match="E8_C05_CHECKPOINT_PIN_INVALID"):
        fingerprint(restored, SOURCE, **{**scope, "public_key": Ed25519PrivateKey.generate().public_key()})


def _run(source, archive, record, ref):
    return archive_fixture.build_c05_archive_restore_proof(
        source_store=source, archive_store=archive,
        source_principal=SOURCE, archive_principal=ARCHIVE,
        policy=_policy(), retention_record=record, asset_ref=ref,
        source_volume_id="hot", archive_volume_id="archive",
        operation_id="e8-retention-package-001", now=NOW,
    )


def _rehash(proof):
    unsigned = {key: value for key, value in proof.items() if key != "proof_sha256"}
    encoded = json.dumps(unsigned, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    proof["proof_sha256"] = hashlib.sha256(encoded).hexdigest()


def _separate_devices(monkeypatch, source, archive):
    real = archive_fixture._filesystem_device
    monkeypatch.setattr(archive_fixture, "_filesystem_device",
                        lambda root: 11 if root == source.root else 22 if root == archive.root else real(root))


def test_news_reference_check_rejects_counts_filtered_by_row_security():
    from unittest.mock import MagicMock

    from news_retention_references import read_news_raw_reference_state

    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [("test_news", "on"), (0, 0, 0, True)]
    with pytest.raises(ValueError, match="NEWS_RAW_REFERENCE_VISIBILITY_UNPROVEN"):
        read_news_raw_reference_state(
            connection,
            expected_database="test_news",
            instance_id="news-fixture",
            asset={"asset_id": "raw-1", "revision": 1, "sha256": "a" * 64},
            receipt_id="receipt-1",
            byte_length=100,
        )


def test_news_archive_preflight_rechecks_current_links_and_sealed_bytes(tmp_path, monkeypatch):
    import psycopg

    from news_retention_references import preflight_news_archive_review
    from news_store import initialize
    from registry import validate_disposable_test_database

    dsn = os.environ.get("EDITORIAL_NEWS_TEST_DSN")
    if not dsn:
        pytest.skip("dedicated NEWS test PostgreSQL unavailable")
    database = validate_disposable_test_database(
        dsn, disposable_marker=os.environ.get("EDITORIAL_CONTROL_TEST_DISPOSABLE"),
    )["dbname"]
    source = VolumeAssetStore(tmp_path / "source")
    archive = VolumeAssetStore(tmp_path / "archive")
    _separate_devices(monkeypatch, source, archive)
    asset, source_record = _put(source, b"synthetic NEWS observation backing bytes")
    record = _retention_record(asset, source_record["byte_length"])
    record["instance_id"] = "e8-news-fixture-" + uuid4().hex[:8]
    proof = _run(source, archive, record, asset)
    record["archive_ref"] = proof["archive_ref"]
    policy = _policy()
    report = {**_storage_report(policy), "instance_id": record["instance_id"]}
    proposal = build_retention_review_proposal(
        policy, record, proof, report, expected_record_revision=1, now=NOW,
    )

    def run(connection):
        return preflight_news_archive_review(
            proposal, policy, record, proof, report, current_record_revision=1,
            connection=connection, expected_database=database, archive_store=archive,
            archive_principal=ARCHIVE, now=NOW,
        )

    insert = (
        "INSERT INTO editorial_news.source_observations "
        "(instance_id,observation_hash,source_id,raw_asset_id,raw_sha256,raw_size_bytes,"
        "raw_asset_revision,raw_receipt_id,observation) VALUES (%s,%s,'source-a',%s,%s,%s,%s,%s,'{}')"
    )
    instance, foreign = record["instance_id"], record["instance_id"] + "-foreign"
    with psycopg.connect(dsn, autocommit=True) as writer, psycopg.connect(dsn) as reader:
        initialize(writer)
        reader.read_only = True
        args = (asset["asset_id"], asset["sha256"], record["bytes"])
        revision, receipt_id = asset["revision"], source_record["receipt_id"]
        try:
            writer.execute(insert, (foreign, "other-instance", *args, revision, receipt_id))
            writer.execute(insert, (instance, "other-revision", *args, revision + 1, "other"))
            assert run(reader)["state"] == "news_references_checked"
            for name, rev, receipt in (
                ("exact", revision, receipt_id), ("legacy", None, None),
                ("conflict", revision, "unrelated-receipt"),
            ):
                writer.execute(insert, (instance, name, *args, rev, receipt))
            result = run(reader)
            assert result["state"] == "news_source_retained"
            assert result["apply_allowed"] is False
            assert result["news_observation_links"] == {
                "state": "links_present", "exact": 1, "legacy_unresolved": 1, "conflicting": 1,
            }
            with pytest.raises(ValueError, match="NEWS_RAW_REFERENCE_DATABASE_SCOPE_INVALID"):
                run(writer)
            object_path = next(archive.objects.iterdir())
            object_path.unlink()
            with pytest.raises(ValueError, match="ASSET_INCOMPLETE"):
                run(reader)
            assert source.verify_asset(SOURCE, asset) == source_record
        finally:
            writer.execute("DELETE FROM editorial_news.source_observations WHERE instance_id IN (%s,%s)",
                           (instance, foreign))


def test_c05_archive_import_and_independent_readback_are_idempotent(tmp_path, monkeypatch):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    data = b"synthetic archive fixture\n" * 20000
    ref, source_record = _put(source, data)
    record = _retention_record(ref, source_record["byte_length"])
    _separate_devices(monkeypatch, source, archive)

    first = _run(source, archive, record, ref)
    replay = _run(source, archive, record, ref)

    assert first["verified"] is replay["verified"] is True
    assert first["proof_sha256"] == replay["proof_sha256"]
    seal_args = {"checkpoint_id": first["archive_checkpoint_id"],
                 "manifest_sha256": first["archive_manifest_sha256"], "total_revisions": 1}
    sealed = archive.verify_import_checkpoint(ARCHIVE, **seal_args, expected_asset=ref)
    assert sealed["asset_record"] == source_record
    with pytest.raises(ValueError, match="INPUT_CONFLICT"):
        archive.verify_import_checkpoint(ARCHIVE, **seal_args, expected_asset={**ref, "revision": 2})
    assert first["source_manifest_sha256"] == replay["source_manifest_sha256"]
    assert first["archive_manifest_sha256"] == replay["archive_manifest_sha256"]
    assert first["archive_content_sha256"] == ref["sha256"]
    assert first["source_preserved"] is True
    assert first["source_purge_invoked"] is False
    assert archive.head(ARCHIVE, {"asset": ref}) == source_record
    assert archive_fixture._verify_bytes(archive, ARCHIVE, source_record) == ref["sha256"]
    assert source_fixture_count(source) == 1


def test_proof_is_bound_to_current_record_and_never_authorizes_purge(tmp_path, monkeypatch):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    ref, source_record = _put(source, b"proof binding")
    record = _retention_record(ref, source_record["byte_length"])
    _separate_devices(monkeypatch, source, archive)
    proof = _run(source, archive, record, ref)
    proof_schema_path = Path(__file__).resolve().parents[2] / "profiles" / "c05-archive-restore-proof.schema.json"
    proof_schema = json.loads(proof_schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(proof_schema)
    proof_validator = jsonschema.Draft202012Validator(proof_schema)
    assert proof_validator.is_valid(proof)
    invalid_contract = deepcopy(proof)
    invalid_contract["source_purge_invoked"] = True
    assert not proof_validator.is_valid(invalid_contract)
    archived = deepcopy(record)
    archived["archive_ref"] = proof["archive_ref"]

    assert validate_archive_restore_proof(proof, _policy(), archived) == proof
    plan = plan_retention([archived], _policy(), archive_proofs={ref["asset_id"]: proof}, now=NOW)
    assert plan["items"][0]["action"] == "preserve"
    assert plan["items"][0]["reason"] == "PURGE_REQUIRES_C05_AUTHORIZER"
    assert plan["purge_invoked"] is False

    changed = deepcopy(archived)
    changed["legal_hold"] = True
    held_plan = plan_retention([changed], _policy(), archive_proofs={ref["asset_id"]: proof}, now=NOW)
    assert held_plan["items"][0]["reason"] == "ACTIVE_REFERENCE_OR_HOLD"
    tampered = deepcopy(proof)
    tampered["archive_readback_manifest_sha256"] = "f" * 64
    assert proof_validator.is_valid(tampered)
    invalid_plan = plan_retention([archived], _policy(), archive_proofs={ref["asset_id"]: tampered}, now=NOW)
    assert invalid_plan["items"][0]["reason"] == "ARCHIVE_READBACK_OR_RESTORE_UNVERIFIED"

    rehashed = deepcopy(proof)
    rehashed["asset"]["revision"] += 1
    _rehash(rehashed)
    with pytest.raises(ValueError, match="RETENTION_ARCHIVE_PROOF_ASSET_INVALID"):
        validate_archive_restore_proof(rehashed, _policy(), archived)


def source_fixture_count(store):
    with store._db() as db:
        return db.execute("SELECT count(*) FROM assets WHERE retired_at IS NULL").fetchone()[0]


def test_archive_restarts_after_copy_before_seal_without_duplicate_revision(tmp_path, monkeypatch):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    data = b"crash-between-copy-and-seal" * 12000
    ref, source_record = _put(source, data)
    record = _retention_record(ref, source_record["byte_length"])
    _separate_devices(monkeypatch, source, archive)
    real_seal = archive.import_seal
    calls = 0

    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("synthetic crash after content finalization")
        return real_seal(*args, **kwargs)

    monkeypatch.setattr(archive, "import_seal", fail_once)
    with pytest.raises(RuntimeError, match="synthetic crash"):
        _run(source, archive, record, ref)
    monkeypatch.setattr(archive, "import_seal", real_seal)
    proof = _run(source, archive, record, ref)

    assert proof["verified"] is True
    assert archive.head(ARCHIVE, {"asset": ref}) == source_record
    assert source_fixture_count(archive) == 1


@pytest.mark.parametrize("failure_stage", ["import_begin", "chunk_write", "archive_readback"])
def test_archive_restart_after_each_copy_boundary_reuses_one_revision(
    tmp_path, monkeypatch, failure_stage,
):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    data = b"archive boundary retry fixture\n" * 24000
    ref, source_record = _put(source, data)
    record = _retention_record(ref, source_record["byte_length"])
    _separate_devices(monkeypatch, source, archive)

    if failure_stage == "import_begin":
        real = archive.import_begin
        calls = 0

        def fail_after_begin(*args, **kwargs):
            nonlocal calls
            result = real(*args, **kwargs)
            calls += 1
            if calls == 1:
                raise RuntimeError("synthetic lost import_begin response")
            return result

        monkeypatch.setattr(archive, "import_begin", fail_after_begin)
    elif failure_stage == "chunk_write":
        real = archive.write_chunk
        calls = 0

        def fail_after_chunk(*args, **kwargs):
            nonlocal calls
            result = real(*args, **kwargs)
            calls += 1
            if calls == 1:
                raise RuntimeError("synthetic lost chunk_write response")
            return result

        monkeypatch.setattr(archive, "write_chunk", fail_after_chunk)
    else:
        real = archive_fixture._verify_bytes
        calls = 0

        def fail_archive_readback(store, *args, **kwargs):
            nonlocal calls
            if store is archive:
                calls += 1
                if calls == 1:
                    raise RuntimeError("synthetic archive read-back interruption")
            return real(store, *args, **kwargs)

        monkeypatch.setattr(archive_fixture, "_verify_bytes", fail_archive_readback)

    with pytest.raises(RuntimeError, match="synthetic"):
        _run(source, archive, record, ref)

    if failure_stage == "import_begin":
        monkeypatch.setattr(archive, "import_begin", real)
    elif failure_stage == "chunk_write":
        monkeypatch.setattr(archive, "write_chunk", real)
    else:
        monkeypatch.setattr(archive_fixture, "_verify_bytes", real)

    proof = _run(source, archive, record, ref)
    assert proof["verified"] is True
    assert archive.head(ARCHIVE, {"asset": ref}) == source_record
    assert archive_fixture._verify_bytes(archive, ARCHIVE, source_record) == ref["sha256"]
    assert source_fixture_count(archive) == 1
    assert source_fixture_count(source) == 1


def test_new_pin_or_hold_blocks_archive_candidate(tmp_path, monkeypatch):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    ref, source_record = _put(source, b"held source")
    record = _retention_record(ref, source_record["byte_length"])
    record["legal_hold"] = True
    _separate_devices(monkeypatch, source, archive)
    with pytest.raises(ValueError, match="E8_C05_RETENTION_CANDIDATE_REQUIRED"):
        _run(source, archive, record, ref)
    assert source_fixture_count(archive) == 0


def test_changed_archive_bytes_fail_readback_and_source_is_retained(tmp_path, monkeypatch):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    ref, source_record = _put(source, b"exact source contents")
    record = _retention_record(ref, source_record["byte_length"])
    _separate_devices(monkeypatch, source, archive)
    _run(source, archive, record, ref)
    path = archive.objects / f"{ref['asset_id']}-{ref['revision']}-{ref['sha256']}"
    path.write_bytes(b"x" * source_record["byte_length"])
    with pytest.raises(ValueError, match="E8_C05_READBACK_HASH_MISMATCH"):
        _run(source, archive, record, ref)
    assert source_fixture_count(source) == 1


def test_retention_review_proposal_is_repeatable_non_executable_and_rechecks_live_holds(
    tmp_path, monkeypatch,
):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    data = b"retention proposal fixture\n" * 100
    ref, source_record = _put(source, data)
    record = _retention_record(ref, source_record["byte_length"])
    _separate_devices(monkeypatch, source, archive)
    proof = _run(source, archive, record, ref)
    archived_record = {**record, "archive_ref": proof["archive_ref"]}
    storage_report = _storage_report(_policy())

    proposal = build_retention_review_proposal(
        _policy(), archived_record, proof, storage_report,
        expected_record_revision=3, now=NOW,
    )
    replay = build_retention_review_proposal(
        _policy(), archived_record, proof, storage_report,
        expected_record_revision=3, now=NOW,
    )
    schema_path = Path(__file__).resolve().parents[2] / "profiles" / "retention-review-proposal.schema.json"
    proposal_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(proposal_schema)
    assert jsonschema.Draft202012Validator(proposal_schema).is_valid(proposal)
    assert proposal == replay
    assert proposal["proposal_sha256"] == replay["proposal_sha256"]
    assert proposal["state"] == "review_required"
    assert proposal["applied"] is False
    assert proposal["apply_allowed"] is False
    assert proposal["purge_authorization_required"] is True
    assert proposal["source_removal_allowed"] is False
    assert proposal["archive_proof_sha256"] == proof["proof_sha256"]
    assert proposal["record_revision"] == 3
    assert proposal["storage_report_sha256"]
    assert proposal["archive_proof_authentication"] == "caller_supplied_unkeyed_digest_only"
    preflight = preflight_retention_review_proposal(
        proposal, _policy(), archived_record, proof, storage_report,
        current_record_revision=3, now=NOW,
    )
    assert preflight == {
        "schema": "retention-review-preflight-v1",
        "state": "preflight_passed",
        "proposal_sha256": proposal["proposal_sha256"],
        "apply_allowed": False,
        "purge_authorization_required": True,
    }
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_STORAGE_REPORT_STALE"):
        preflight_retention_review_proposal(
            proposal, _policy(), archived_record, proof, storage_report,
            current_record_revision=3, now=NOW + timedelta(seconds=601),
        )
    proposal_body = dict(proposal)
    proposal_digest = proposal_body.pop("proposal_sha256")
    assert hashlib.sha256(json.dumps(
        proposal_body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest() == proposal_digest
    assert source_fixture_count(source) == 1

    for malformed_gate in ({}, {"retention_apply": "ready"}):
        with pytest.raises(ValueError, match="RETENTION_PROPOSAL_STORAGE_GATE_BLOCKED"):
            preflight_retention_review_proposal(
                proposal, _policy(), archived_record, proof, {**storage_report, "gates": malformed_gate},
                current_record_revision=3, now=NOW,
            )

    held_record = {**archived_record, "pinned": True}
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_ARCHIVE_REVIEW_GATE_FAILED"):
        build_retention_review_proposal(
            _policy(), held_record, proof, storage_report,
            expected_record_revision=4, now=NOW,
        )
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_ARCHIVE_REVIEW_GATE_FAILED"):
        preflight_retention_review_proposal(
            proposal, _policy(), held_record, proof, storage_report,
            current_record_revision=3, now=NOW,
        )
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_STALE"):
        preflight_retention_review_proposal(
            proposal, _policy(), archived_record, proof, storage_report,
            current_record_revision=4, now=NOW,
        )
    newer_policy = _policy()
    newer_policy["revision"] += 1
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_POLICY_SCOPE_MISMATCH"):
        preflight_retention_review_proposal(
            proposal, newer_policy, archived_record, proof, storage_report,
            current_record_revision=3, now=NOW,
        )
    changed_report = {**storage_report, "sample_age_seconds": 1}
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_STALE"):
        preflight_retention_review_proposal(
            proposal, _policy(), archived_record, proof, changed_report,
            current_record_revision=3, now=NOW,
        )
    for stale_report in (
        {**storage_report, "sample_age_seconds": 601},
        {**storage_report, "observed_at": "2026-11-28T00:00:01Z"},
        {**storage_report, "observed_at": "unknown"},
        {**storage_report, "backup_restore_age_seconds": {
            **storage_report["backup_restore_age_seconds"], "verified_backup": 86401,
        }},
        {**storage_report, "backup_restore_age_seconds": {
            **storage_report["backup_restore_age_seconds"], "restore_test": 604801,
        }},
        {**storage_report, "backup_restore_age_seconds": {
            **storage_report["backup_restore_age_seconds"], "restore_test": None,
        }},
    ):
        with pytest.raises(ValueError, match="RETENTION_PROPOSAL_STORAGE_REPORT_STALE"):
            build_retention_review_proposal(
                _policy(), archived_record, proof, stale_report,
                expected_record_revision=3, now=NOW,
            )
    aging_backup_report = {**storage_report, "backup_restore_age_seconds": {
        **storage_report["backup_restore_age_seconds"], "verified_backup": 86400,
    }}
    aging_proposal = build_retention_review_proposal(
        _policy(), archived_record, proof, aging_backup_report,
        expected_record_revision=3, now=NOW,
    )
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_STORAGE_REPORT_STALE"):
        preflight_retention_review_proposal(
            aging_proposal, _policy(), archived_record, proof, aging_backup_report,
            current_record_revision=3, now=NOW + timedelta(seconds=1),
        )
    changed_proof = deepcopy(proof)
    changed_proof["archive_readback_count"] += 1
    _rehash(changed_proof)
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_STALE"):
        preflight_retention_review_proposal(
            proposal, _policy(), archived_record, changed_proof, storage_report,
            current_record_revision=3, now=NOW,
        )
    tampered_proposal = {**proposal, "source_removal_allowed": True}
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_HASH_INVALID"):
        preflight_retention_review_proposal(
            tampered_proposal, _policy(), archived_record, proof, storage_report,
            current_record_revision=3, now=NOW,
        )
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_RECORD_REVISION_INVALID"):
        build_retention_review_proposal(
            _policy(), archived_record, proof, storage_report,
            expected_record_revision=0, now=NOW,
        )

    altered_proof = deepcopy(proof)
    altered_proof["archive_content_sha256"] = "f" * 64
    _rehash(altered_proof)
    with pytest.raises(ValueError, match="RETENTION_ARCHIVE_PROOF_CONTENT_INVALID"):
        build_retention_review_proposal(
            _policy(), archived_record, altered_proof, storage_report,
            expected_record_revision=3, now=NOW,
        )

    newer_policy = _policy()
    newer_policy["revision"] += 1
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_POLICY_SCOPE_MISMATCH"):
        build_retention_review_proposal(
            newer_policy, archived_record, proof, storage_report,
            expected_record_revision=3, now=NOW,
        )
    newer_report = _storage_report(newer_policy)
    with pytest.raises(ValueError, match="RETENTION_ARCHIVE_PROOF_IDENTITY_INVALID"):
        build_retention_review_proposal(
            newer_policy, archived_record, proof, newer_report,
            expected_record_revision=3, now=NOW,
        )

    mismatched_report = {**storage_report, "instance_id": "e8-other-instance"}
    with pytest.raises(ValueError, match="RETENTION_PROPOSAL_INSTANCE_SCOPE_MISMATCH"):
        build_retention_review_proposal(
            _policy(), archived_record, proof, mismatched_report,
            expected_record_revision=3, now=NOW,
        )


def test_same_backing_device_is_rejected_before_checkpoint_or_copy(tmp_path, monkeypatch):
    source = VolumeAssetStore(tmp_path / "hot")
    archive = VolumeAssetStore(tmp_path / "archive")
    ref, source_record = _put(source, b"synthetic data")
    record = _retention_record(ref, source_record["byte_length"])
    monkeypatch.setattr(archive_fixture, "_filesystem_device", lambda _root: 11)
    with pytest.raises(ValueError, match="E8_C05_ARCHIVE_VOLUME_NOT_SEPARATE"):
        _run(source, archive, record, ref)
    assert source_fixture_count(archive) == 0


def _mark_fixture_tree(root, instance_id="e8-storage-cli"):
    root.mkdir(parents=True, exist_ok=True)
    (root / archive_fixture._FIXTURE_MARKER).write_text(
        json.dumps({"schema": "e8-c05-fixture-root-v1", "synthetic_only": True}),
        encoding="utf-8",
    )
    stores = root / "stores" / instance_id
    for role in ("source", "archive"):
        path = stores / role
        path.mkdir(parents=True)
        (path / archive_fixture._STORE_MARKER).write_text(json.dumps({
            "schema": "e8-c05-store-v1", "synthetic_only": True,
            "instance_id": instance_id, "role": role,
        }), encoding="utf-8")
    return stores


def test_cli_fixture_markers_bind_exact_instance_and_store_roles(tmp_path):
    root = tmp_path / "fixture"
    stores = _mark_fixture_tree(root)
    archive_fixture._require_fixture_markers(
        root, "e8-storage-cli", stores / "source", stores / "archive",
    )
    with pytest.raises(ValueError, match="E8_C05_STORE_MARKER_INVALID"):
        (stores / "archive" / archive_fixture._STORE_MARKER).write_text(
            json.dumps({"schema": "e8-c05-store-v1", "synthetic_only": True,
                        "instance_id": "e8-other", "role": "archive"}), encoding="utf-8",
        )
        archive_fixture._require_fixture_markers(
            root, "e8-storage-cli", stores / "source", stores / "archive",
        )


def test_cli_rejects_arbitrary_live_looking_path_before_store_open(tmp_path, monkeypatch, capsys):
    root = tmp_path / "fixture"
    stores = _mark_fixture_tree(root)
    live = tmp_path / "live"
    live.mkdir()
    sentinel = live / "manifest.sqlite3"
    sentinel.write_bytes(b"must remain untouched")
    input_path = root / "input.json"
    input_path.write_text(json.dumps({
        "instance_id": "e8-storage-cli", "policy": {}, "retention_record": {},
        "asset_ref": {}, "source_volume_id": "hot", "archive_volume_id": "cold",
        "operation_id": "e8-cli-op",
    }), encoding="utf-8")

    def forbidden_open(_path):
        raise AssertionError("C05 store must not be opened before marker validation")

    monkeypatch.setattr(archive_fixture, "VolumeAssetStore", forbidden_open)
    result = archive_fixture.main([
        "--input", str(input_path), "--fixture-root", str(root),
        "--source-root", str(live), "--archive-root", str(stores / "archive"),
    ])
    assert result == 2
    assert json.loads(capsys.readouterr().out) == {
        "code": "E8_C05_STORE_PATH_INVALID", "verified": False,
    }
    assert sentinel.read_bytes() == b"must remain untouched"
