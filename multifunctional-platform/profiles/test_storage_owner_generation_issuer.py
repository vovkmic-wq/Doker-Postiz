from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import storage_owner_generation_issuer as issuer
from storage_owner_generation import verify_owner_generation_pair
from storage_snapshot_producer import canonical_json


def _case(tmp_path: Path):
    signer = Ed25519PrivateKey.generate()
    public = signer.public_key()
    public_pem = public.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    fingerprint = hashlib.sha256(public.public_bytes_raw()).hexdigest()
    restore = canonical_json({"schema": "synthetic-restore", "state": "verified"})
    common = {
        "schema": "storage-owner-generation-receipt-v1", "owner_lock_sha256": "1" * 64,
        "fence_id": "fence-113-4", "checkpoint_id": "checkpoint-113-4", "instance_id": "vm113",
        "profile": "news", "deployment_sha256": "2" * 64,
    }
    source = {
        **common, "role": "source", "runtime_sha256": "3" * 64, "sequence": 7,
        "source_receipt_sha256": None, "restore_receipt_sha256": None,
    }
    restored = {
        **common, "role": "restored", "runtime_sha256": "4" * 64, "sequence": 8,
        "source_receipt_sha256": None, "restore_receipt_sha256": hashlib.sha256(restore).hexdigest(),
    }
    args = {
        "request_id": "owner-gen-vm113-0001", "source_payload": source,
        "restored_payload_template": restored, "restore_receipt_bytes": restore,
        "authority_public_key_bytes": public_pem, "authority_key_id": "owner-generation-authority",
        "authority_public_key_sha256": fingerprint,
        "expected_owner_lock_sha256": "1" * 64, "expected_fence_id": "fence-113-4",
        "expected_checkpoint_id": "checkpoint-113-4", "expected_instance_id": "vm113",
        "expected_profile": "news", "expected_deployment_sha256": "2" * 64,
        "expected_source_runtime_sha256": "3" * 64, "expected_restored_runtime_sha256": "4" * 64,
        "sequence_floor": 7, "expected_ledger_head_sha256": issuer._GENESIS_HEAD,
    }
    path = tmp_path / "private" / "ledger.sqlite3"
    issuer._initialize_test_ledger(path)
    return signer, public_pem, restore, args, path


def test_reserve_then_sign_commit_and_reopen_exact_replay(tmp_path):
    signer, public_pem, restore, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)
    assert reserved["status"] == "reserved"
    assert reserved["ledger_head_sha256"] != issuer._GENESIS_HEAD
    result = issuer._commit_for_test(
        path, request_id=args["request_id"], expected_ledger_head_sha256=reserved["ledger_head_sha256"],
        signer=signer,
    )
    assert result["status"] == "issued"
    artifact = json.loads(result["artifact"])
    assert artifact["status"] == "verified_not_authorized"
    assert artifact["runtime_admission"] == "not_performed"
    assert artifact["rollback_protection"] == "not_provided"
    verified = verify_owner_generation_pair(
        source_receipt_bytes=base64.b64decode(artifact["source_receipt_b64"], validate=True),
        restored_receipt_bytes=base64.b64decode(artifact["restored_receipt_b64"], validate=True),
        restore_receipt_bytes=restore, expected_restore_receipt_sha256=hashlib.sha256(restore).hexdigest(),
        authority_public_key_bytes=public_pem, authority_key_id=args["authority_key_id"],
        authority_public_key_sha256=args["authority_public_key_sha256"],
        expected_owner_lock_sha256=args["expected_owner_lock_sha256"],
        expected_fence_id=args["expected_fence_id"], expected_checkpoint_id=args["expected_checkpoint_id"],
        expected_instance_id=args["expected_instance_id"], expected_profile=args["expected_profile"],
        expected_deployment_sha256=args["expected_deployment_sha256"],
        expected_source_runtime_sha256=args["expected_source_runtime_sha256"],
        expected_restored_runtime_sha256=args["expected_restored_runtime_sha256"],
        sequence_floor=args["sequence_floor"],
    )
    assert verified["status"] == "verified_not_authorized"

    replay = issuer._reserve_for_test(path, **args)
    assert replay["status"] == "issued"
    assert replay["request_artifact"] == result["artifact"]
    replay_commit = issuer._commit_for_test(
        path, request_id=args["request_id"], expected_ledger_head_sha256=reserved["ledger_head_sha256"],
        signer=signer,
    )
    assert replay_commit["artifact"] == result["artifact"]
    assert replay_commit["ledger_head_sha256"] == result["ledger_head_sha256"]


def test_same_request_id_with_changed_payload_is_conflict_without_mutation(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)
    connection, _ = issuer._open(path, test_mode=True)
    try:
        before = issuer._ledger_head(connection)
    finally:
        connection.close()
    changed = deepcopy(args)
    changed["sequence_floor"] = 6
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_REQUEST_CONFLICT"):
        issuer._reserve_for_test(path, **changed)
    assert issuer._commit_for_test(
        path, request_id=args["request_id"], expected_ledger_head_sha256=reserved["ledger_head_sha256"],
        signer=signer,
    )["status"] == "issued"
    connection, _ = issuer._open(path, test_mode=True)
    try:
        assert connection.execute("SELECT count(*) FROM issued_pairs").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM generation_slots").fetchone()[0] == 2
        assert issuer._ledger_head(connection) != before
    finally:
        connection.close()


def test_sequence_floor_and_head_compare_and_set_refuse_stale_new_request(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)
    issuer._commit_for_test(path, request_id=args["request_id"],
                            expected_ledger_head_sha256=reserved["ledger_head_sha256"], signer=signer)
    stale = deepcopy(args)
    stale["request_id"] = "owner-gen-vm113-0002"
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_HEAD_MISMATCH"):
        issuer._reserve_for_test(path, **stale)
    fresh = deepcopy(stale)
    connection, _ = issuer._open(path, test_mode=True)
    try:
        fresh["expected_ledger_head_sha256"] = issuer._ledger_head(connection)
    finally:
        connection.close()
    fresh["source_payload"]["sequence"] = 8
    fresh["restored_payload_template"]["sequence"] = 9
    fresh["source_payload"]["runtime_sha256"] = "5" * 64
    fresh["restored_payload_template"]["runtime_sha256"] = "6" * 64
    fresh["expected_source_runtime_sha256"] = "5" * 64
    fresh["expected_restored_runtime_sha256"] = "6" * 64
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_SEQUENCE_CAS"):
        issuer._reserve_for_test(path, **fresh)


def test_monotonic_sequence_scope_carries_across_checkpoint_and_fence(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)
    issued = issuer._commit_for_test(path, request_id=args["request_id"],
                                     expected_ledger_head_sha256=reserved["ledger_head_sha256"], signer=signer)
    next_request = deepcopy(args)
    next_request.update({
        "request_id": "owner-gen-vm113-0002", "expected_ledger_head_sha256": issued["ledger_head_sha256"],
        "expected_fence_id": "fence-113-5", "expected_checkpoint_id": "checkpoint-113-5",
    })
    next_request["source_payload"].update({
        "fence_id": "fence-113-5", "checkpoint_id": "checkpoint-113-5", "sequence": 9,
        "runtime_sha256": "5" * 64,
    })
    next_request["restored_payload_template"].update({
        "fence_id": "fence-113-5", "checkpoint_id": "checkpoint-113-5", "sequence": 10,
        "runtime_sha256": "6" * 64,
    })
    next_request["expected_source_runtime_sha256"] = "5" * 64
    next_request["expected_restored_runtime_sha256"] = "6" * 64
    second_reservation = issuer._reserve_for_test(path, **next_request)
    assert second_reservation["status"] == "reserved"
    assert second_reservation["ledger_head_sha256"] != issued["ledger_head_sha256"]


def test_signer_failure_keeps_exact_reservation_and_blocks_sequence_reuse(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)
    wrong_signer = Ed25519PrivateKey.generate()
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_SIGNER_BINDING_MISMATCH"):
        issuer._commit_for_test(
            path, request_id=args["request_id"],
            expected_ledger_head_sha256=reserved["ledger_head_sha256"], signer=wrong_signer,
        )
    assert issuer._reserve_for_test(path, **args)["status"] == "reserved"
    duplicate = deepcopy(args)
    duplicate["request_id"] = "owner-gen-vm113-0002"
    duplicate["expected_ledger_head_sha256"] = reserved["ledger_head_sha256"]
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_PENDING_RESERVATION_EXISTS"):
        issuer._reserve_for_test(path, **duplicate)
    assert issuer._commit_for_test(
        path, request_id=args["request_id"], expected_ledger_head_sha256=reserved["ledger_head_sha256"],
        signer=signer,
    )["status"] == "issued"


def test_lost_commit_ack_reconciles_exact_pair_after_reopen(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)

    def commit_then_drop_ack(connection):
        connection.commit()
        raise OSError("synthetic lost commit acknowledgement")

    result = issuer._commit_for_test(
        path, request_id=args["request_id"], expected_ledger_head_sha256=reserved["ledger_head_sha256"],
        signer=signer, commit_for_test=commit_then_drop_ack,
    )
    assert result["status"] == "issued"
    assert json.loads(result["artifact"])["status"] == "verified_not_authorized"
    reopened = issuer._commit_for_test(
        path, request_id=args["request_id"], expected_ledger_head_sha256=reserved["ledger_head_sha256"],
        signer=signer,
    )
    assert reopened["artifact"] == result["artifact"]


def test_commit_failure_before_durable_commit_is_not_applied_and_reservation_remains(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)

    def fail_before_commit(_connection):
        raise OSError("synthetic pre-commit failure")

    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_COMMIT_NOT_APPLIED"):
        issuer._commit_for_test(
            path, request_id=args["request_id"], expected_ledger_head_sha256=reserved["ledger_head_sha256"],
            signer=signer, commit_for_test=fail_before_commit,
        )
    reopened = issuer._reserve_for_test(path, **args)
    assert reopened["status"] == "reserved"
    assert reopened["ledger_head_sha256"] == reserved["ledger_head_sha256"]


def test_concurrent_exact_request_has_one_durable_pair(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reservations = list(pool.map(lambda _: issuer._reserve_for_test(path, **args), range(2)))
    assert reservations[0]["request_artifact"] == reservations[1]["request_artifact"]
    head = reservations[0]["ledger_head_sha256"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda _: issuer._commit_for_test(
                path, request_id=args["request_id"], expected_ledger_head_sha256=head, signer=signer,
            ),
            range(2),
        ))
    assert results[0]["artifact"] == results[1]["artifact"]
    connection, _ = issuer._open(path, test_mode=True)
    try:
        assert connection.execute("SELECT count(*) FROM issued_pairs").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM generation_slots WHERE receipt_sha256 IS NOT NULL").fetchone()[0] == 2
    finally:
        connection.close()


def test_distinct_concurrent_requests_leave_only_one_pending_reservation(tmp_path):
    _, _, _, args, path = _case(tmp_path)
    second = deepcopy(args)
    second["request_id"] = "owner-gen-vm113-0002"
    second["source_payload"]["sequence"] = 9
    second["restored_payload_template"]["sequence"] = 10
    outcomes = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(issuer._reserve_for_test, path, **request) for request in (args, second)]
        for request, future in zip((args, second), futures, strict=True):
            try:
                outcomes.append((request, future.result()))
            except ValueError as exc:
                outcomes.append((request, exc))
    reserved = [(request, result) for request, result in outcomes if isinstance(result, dict)]
    rejected = [(request, result) for request, result in outcomes if isinstance(result, ValueError)]
    assert len(reserved) == len(rejected) == 1
    assert "STORAGE_OWNER_GENERATION_ISSUER_PENDING_RESERVATION_EXISTS" in str(rejected[0][1])
    rejected_request = deepcopy(rejected[0][0])
    rejected_request["expected_ledger_head_sha256"] = reserved[0][1]["ledger_head_sha256"]
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_PENDING_RESERVATION_EXISTS"):
        issuer._reserve_for_test(path, **rejected_request)
    connection, _ = issuer._open(path, test_mode=True)
    try:
        assert connection.execute("SELECT count(*) FROM issued_pairs WHERE state='reserved'").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM generation_slots").fetchone()[0] == 2
        assert issuer._ledger_head(connection) == reserved[0][1]["ledger_head_sha256"]
    finally:
        connection.close()


def test_read_head_uses_one_sqlite_snapshot_during_concurrent_reservation(tmp_path):
    _, _, _, args, path = _case(tmp_path)
    reader = sqlite3.connect(path, isolation_level=None, timeout=1)
    writer = sqlite3.connect(path, isolation_level=None, timeout=0)
    try:
        old_head = issuer._ledger_head(reader)
        request_args = deepcopy(args)
        request_args["request_id"] = "owner-gen-vm113-0002"
        request_args["expected_ledger_head_sha256"] = old_head
        request = issuer._request_from_args(**request_args)
        request_raw = canonical_json(request)
        request_sha = hashlib.sha256(request_raw).hexdigest()
        writer_result = {"attempted": False, "blocked": False}

        class InterleavingCursor:
            def __init__(self, cursor):
                self.cursor = cursor

            def fetchall(self):
                rows = self.cursor.fetchall()
                if not writer_result["attempted"]:
                    writer_result["attempted"] = True
                    writer.execute("BEGIN IMMEDIATE")
                    authority, instance, profile = issuer._scope(request)
                    source_seq = request["source_payload"]["sequence"]
                    restored_seq = request["restored_payload_template"]["sequence"]
                    writer.execute(
                        "INSERT INTO issued_pairs(request_id,authority_key_id,instance_id,profile,source_sequence,"
                        "restored_sequence,input_sha256,request_json,state,reservation_head_sha256,result_bytes,"
                        "result_sha256,reserved_at) VALUES(?,?,?,?,?,?,?,?, 'reserved', ?,NULL,NULL,?)",
                        (request["request_id"], authority, instance, profile, source_seq, restored_seq,
                         request_sha, request_raw, old_head, "2026-12-08T00:00:00Z"),
                    )
                    writer.executemany(
                        "INSERT INTO generation_slots(authority_key_id,instance_id,profile,sequence,request_id,role,receipt_sha256) "
                        "VALUES(?,?,?,?,?,?,NULL)",
                        ((authority, instance, profile, source_seq, request["request_id"], "source"),
                         (authority, instance, profile, restored_seq, request["request_id"], "restored")),
                    )
                    try:
                        writer.commit()
                    except sqlite3.OperationalError as exc:
                        if "locked" not in str(exc).lower():
                            raise
                        writer_result["blocked"] = True
                return rows

        class InterleavingConnection:
            def execute(self, sql, *parameters):
                cursor = reader.execute(sql, *parameters)
                if sql.startswith("SELECT request_id,input_sha256,state,result_sha256 FROM issued_pairs"):
                    return InterleavingCursor(cursor)
                return cursor

            @property
            def in_transaction(self):
                return reader.in_transaction

            def commit(self):
                return reader.commit()

            def rollback(self):
                return reader.rollback()

        head = issuer._read_ledger_head_snapshot(InterleavingConnection())
        if writer.in_transaction:
            writer.commit()
        new_head = issuer._ledger_head(reader)
        assert writer_result == {"attempted": True, "blocked": True}
        assert head == old_head
        assert new_head != old_head
    finally:
        if reader.in_transaction:
            reader.rollback()
        if writer.in_transaction:
            writer.rollback()
        reader.close()
        writer.close()


def test_tampered_pending_reservation_head_fails_before_replay_or_signing(tmp_path):
    signer, _, _, args, path = _case(tmp_path)
    reserved = issuer._reserve_for_test(path, **args)
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "UPDATE issued_pairs SET reservation_head_sha256=? WHERE request_id=?",
            ("f" * 64, args["request_id"]),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT"):
        issuer._reserve_for_test(path, **args)
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT"):
        issuer._commit_for_test(
            path, request_id=args["request_id"],
            expected_ledger_head_sha256=reserved["ledger_head_sha256"], signer=signer,
        )


def test_extra_trigger_invalidates_ledger_before_reservation(tmp_path):
    _, _, _, args, path = _case(tmp_path)
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TRIGGER sabotage AFTER INSERT ON issued_pairs BEGIN DELETE FROM generation_slots; END")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT"):
        issuer._reserve_for_test(path, **args)


def test_corrupt_or_unavailable_ledger_fails_closed(tmp_path):
    _, _, _, args, path = _case(tmp_path)
    path.write_bytes(b"not a sqlite ledger")
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_LEDGER_CORRUPT"):
        issuer._reserve_for_test(path, **args)
    with pytest.raises(ValueError, match="STORAGE_OWNER_GENERATION_ISSUER_PATH_INVALID"):
        issuer._reserve_for_test(tmp_path / "missing" / "ledger.sqlite3", **args)
