"""Synthetic integration tests for owner-derived VM113 capacity trust."""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import timedelta
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_capacity_replay as replay
import a22n_capacity_trust_preflight as trust_preflight
import a22n_create_authorization as authorization
import test_a22n_capacity_receipt_v3 as receipt_fixtures
import test_a22n_create_authorization as owner_fixtures


NOW = receipt_fixtures.NOW
BOOT_ID = receipt_fixtures.BOOT_ID
DOCKER_ID = receipt_fixtures.DOCKER_ID
DOCKER_ROOT = receipt_fixtures.DOCKER_ROOT
NETWORK_IDS = receipt_fixtures.NETWORK_IDS
FILESYSTEMS = receipt_fixtures.FILESYSTEMS
OWNER_PRIVATE = owner_fixtures.PRIVATE
OWNER_PUBLIC = owner_fixtures.PUBLIC
OWNER_KEY_ID = owner_fixtures.KEY_ID
POLICY_PIN = owner_fixtures.sha_bytes(b"policy")
OWNER_LOCK_PIN = owner_fixtures.sha_bytes(b"owner-lock")


def _sign(payload: dict, *, key_id: str, signing_key: Ed25519PrivateKey) -> bytes:
    envelope = {
        "payload": payload,
        "signature": {
            "algorithm": "Ed25519",
            "key_id": key_id,
            "value": base64.b64encode(
                signing_key.sign(authorization.canonical_bytes(payload))
            ).decode("ascii"),
        },
    }
    return authorization.canonical_bytes(envelope)


def _capacity_policy(
    *, observer_private: Ed25519PrivateKey | None = None, max_receipt_age_seconds: int = 900
) -> bytes:
    observer_private = observer_private or receipt_fixtures.PRIVATE_KEY
    payload = {
        "schema": "a22n-capacity-policy-v1",
        "policy_id": "synthetic-vm113-capacity",
        "policy_version": "test-v1",
        "issued_at": (NOW - timedelta(minutes=1))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "expires_at": (NOW + timedelta(hours=1))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "max_receipt_age_seconds": max_receipt_age_seconds,
        "plan_sha256": receipt_fixtures.PLAN_SHA,
        "observer": {"observer_id": receipt_fixtures.OBSERVER_ID},
        "guest": {"vmid": 113, "boot_id": BOOT_ID},
        "docker": {"daemon_id": DOCKER_ID, "data_root": DOCKER_ROOT},
        "filesystems": deepcopy(FILESYSTEMS),
    }
    return _sign(payload, key_id=receipt_fixtures.KEY_ID, signing_key=observer_private)


def _receipt(
    raw_challenge: bytes,
    *,
    policy_sha256: str,
    runtime_binding_sha256: str,
    signing_key: Ed25519PrivateKey | None = None,
    networks=None,
    observed_age_seconds: int = 5,
) -> bytes:
    return receipt_fixtures.sign_capacity_receipt_v3(
        raw_challenge,
        sample=receipt_fixtures._sample(),
        network_ids=NETWORK_IDS if networks is None else networks,
        observed_at=NOW - timedelta(seconds=observed_age_seconds),
        sequence=12,
        observer_id=receipt_fixtures.OBSERVER_ID,
        key_id=receipt_fixtures.KEY_ID,
        signing_key=signing_key or receipt_fixtures.PRIVATE_KEY,
        expected_policy_sha256=policy_sha256,
        expected_plan_sha256=receipt_fixtures.PLAN_SHA,
        expected_runtime_binding_sha256=runtime_binding_sha256,
        now=NOW,
    )


def _case(
    tmp_path,
    monkeypatch,
    *,
    observer_private=None,
    max_receipt_age_seconds=900,
    observed_age_seconds=5,
):
    tmp_path = tmp_path.resolve()
    pins = {
        "schema_version": 1,
        "key_id": OWNER_KEY_ID,
        "public_key_b64": base64.b64encode(OWNER_PUBLIC).decode("ascii"),
        "public_key_sha256": hashlib.sha256(OWNER_PUBLIC).hexdigest(),
        "policy_sha256": POLICY_PIN,
        "owner_lock_sha256": OWNER_LOCK_PIN,
        "public_key": OWNER_PUBLIC,
    }
    monkeypatch.setattr(authorization, "_read_trusted_pins", lambda: pins)
    monkeypatch.setattr(authorization, "_utc_now", lambda: NOW)
    ledger_path = (tmp_path / "replay.sqlite3").resolve()
    replay._initialize_test_ledger(ledger_path)
    monkeypatch.setattr(replay, "REPLAY_PRIVATE_DIRECTORY", tmp_path)
    monkeypatch.setattr(replay, "REPLAY_DATABASE_PATH", ledger_path)

    def consume_in_test_ledger(raw_challenge, raw_receipt, **verifier_args):
        envelope = authorization.parse_authorization_json(raw_receipt, max_bytes=256 * 1024)
        if envelope.get("payload", {}).get("schema") != replay.RECEIPT_SCHEMA_V3:
            raise replay.CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_VM113_V3_REQUIRED")
        return replay._consume_for_test(
            raw_challenge,
            raw_receipt,
            replay_path=ledger_path,
            verifier_args=verifier_args,
        )

    monkeypatch.setattr(replay, "consume_vm113_capacity_receipt_v3", consume_in_test_ledger)

    observer_private = observer_private or receipt_fixtures.PRIVATE_KEY
    observer_public = observer_private.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    raw_policy = _capacity_policy(
        observer_private=observer_private,
        max_receipt_age_seconds=max_receipt_age_seconds,
    )
    raw_compose = authorization.canonical_bytes(
        {
            "name": "news-a22n",
            "services": {
                "news-api": {"image": "sha256:" + owner_fixtures.sha_bytes(b"news-image")}
            },
        }
    )
    raw_compose_cli = b"synthetic pinned compose plugin"
    runtime_identity = {
        "vmid": 113,
        "boot_id": BOOT_ID,
        "daemon_id": DOCKER_ID,
        "docker_data_root": DOCKER_ROOT,
        "socket_device": 25,
        "socket_inode": 1214,
        "socket_peer_pid": 1,
        "socket_peer_uid": 0,
        "socket_peer_gid": 0,
    }
    target_artifacts = {
        "owner_compose": b"owner compose",
        "oci_index": b"OCI index",
        "network_inventory": b"network inventory",
        "mount_inventory": authorization.canonical_bytes(
            {
                "schema": "a22n-vm113-filesystem-inventory-v1",
                "plan_sha256": receipt_fixtures.PLAN_SHA,
                "filesystems": [
                    {key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
                    for row in FILESYSTEMS
                ],
            }
        ),
    }
    binding_payload = {
        "schema": "a22n-vm113-runtime-binding-v3",
        "expires_at": (NOW + timedelta(minutes=4))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "runtime": runtime_identity,
        "policy_sha256": POLICY_PIN,
        "owner_lock_sha256": OWNER_LOCK_PIN,
        "merged_compose_sha256": hashlib.sha256(raw_compose).hexdigest(),
        "compose_cli_sha256": hashlib.sha256(raw_compose_cli).hexdigest(),
        "capacity_observer_id": receipt_fixtures.OBSERVER_ID,
        "capacity_observer_key_id": receipt_fixtures.KEY_ID,
        "capacity_observer_public_key_b64": base64.b64encode(observer_public).decode("ascii"),
        "capacity_observer_public_key_sha256": hashlib.sha256(observer_public).hexdigest(),
        **{
            f"{name}_sha256": hashlib.sha256(data).hexdigest()
            for name, data in target_artifacts.items()
        },
    }
    raw_binding = _sign(binding_payload, key_id=OWNER_KEY_ID, signing_key=OWNER_PRIVATE)

    payload = owner_fixtures._v4_authorization_payload()
    payload["issued_at"] = (
        (NOW - timedelta(minutes=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    payload["expires_at"] = (
        (NOW + timedelta(minutes=4)).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    payload["target"].update(
        vmid=113,
        daemon_id=DOCKER_ID,
        project="news-a22n",
        volume_uuid="53669360-37ee-4259-a109-287c190cb355",
    )
    payload["bindings"].update(
        candidate_sha256=receipt_fixtures.PLAN_SHA,
        merged_compose_sha256=hashlib.sha256(raw_compose).hexdigest(),
        policy_sha256=POLICY_PIN,
        owner_lock_sha256=OWNER_LOCK_PIN,
        networks=NETWORK_IDS,
        volume_uuid=payload["target"]["volume_uuid"],
        capacity_policy_sha256=hashlib.sha256(raw_policy).hexdigest(),
    )
    payload["vm113_runtime_binding_sha256"] = hashlib.sha256(raw_binding).hexdigest()
    raw_auth = authorization.canonical_bytes(
        {
            "schema_version": 4,
            "payload": payload,
            "signature": {
                "algorithm": "Ed25519",
                "key_id": OWNER_KEY_ID,
                "value": base64.b64encode(
                    OWNER_PRIVATE.sign(authorization.canonical_bytes(payload))
                ).decode("ascii"),
            },
        }
    )
    raw_challenge = receipt_fixtures.create_capacity_challenge(
        policy_sha256=hashlib.sha256(raw_policy).hexdigest(),
        plan_sha256=receipt_fixtures.PLAN_SHA,
        runtime_binding_sha256=hashlib.sha256(raw_binding).hexdigest(),
        now=NOW - timedelta(seconds=10),
    )
    raw_receipt = _receipt(
        raw_challenge,
        policy_sha256=hashlib.sha256(raw_policy).hexdigest(),
        runtime_binding_sha256=hashlib.sha256(raw_binding).hexdigest(),
        observed_age_seconds=observed_age_seconds,
    )
    arguments = {
        "raw_authorization": raw_auth,
        "raw_runtime_binding": raw_binding,
        "raw_capacity_policy": raw_policy,
        "raw_challenge": raw_challenge,
        "raw_receipt": raw_receipt,
        "measured_runtime_identity": runtime_identity,
        "measured_network_ids": dict(NETWORK_IDS),
        "merged_compose": raw_compose,
        "compose_cli": raw_compose_cli,
        "target_artifacts": target_artifacts,
        "now": NOW,
    }
    return arguments, ledger_path, observer_public


def test_owner_trust_path_verifies_and_consumes_only_capacity_replay(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    monkeypatch.setattr(
        authorization,
        "consume_vm113_authorization",
        lambda *_args, **_kwargs: pytest.fail("create authorization consume must not run"),
    )
    result = trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    assert result["status"] == "vm113_capacity_evidence_verified_not_authorized"
    assert result["execution_authorized"] is False
    assert result["network_ids"] == NETWORK_IDS
    assert result["replay"]["status"].endswith("verified_not_authorized")
    assert ledger_path.exists()
    assert not (tmp_path / "authorization.sqlite3").exists()


def test_signed_policy_receipt_age_limit_is_enforced_before_replay(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(
        tmp_path,
        monkeypatch,
        max_receipt_age_seconds=5,
        observed_age_seconds=6,
    )
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError,
        match="A22N_CHALLENGE_RECEIPT_STALE",
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)

    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM observer_key_sequences").fetchone()[0] == 0
    finally:
        connection.close()


def test_invalid_now_type_fails_before_replay(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    arguments["now"] = "2026-12-09T12:00:00Z"
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError,
        match="A22N_TRUST_PREFLIGHT_CLOCK_INVALID",
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_owner_signed_network_mapping_is_required_before_replay(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    arguments["measured_network_ids"] = {**NETWORK_IDS, "news-profile-default": "f" * 64}
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError, match="A22N_AUTH_NETWORK_BINDING_MISMATCH"
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_owner_binding_digest_is_exact_raw_bytes(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    arguments["raw_runtime_binding"] += b"\n"
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError,
        match="A22N_TRUST_PREFLIGHT_AUTH_BINDING_MISMATCH",
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_measured_boot_must_match_owner_signed_runtime_binding(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    arguments["measured_runtime_identity"] = {
        **arguments["measured_runtime_identity"],
        "boot_id": "00000000-0000-0000-0000-000000000114",
    }
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError, match="A22N_VM113_BINDING_RUNTIME_MISMATCH"
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_receipt_network_ids_are_checked_against_owner_auth_v4(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    changed_networks = {**NETWORK_IDS, "news-profile-default": "f" * 64}
    arguments["raw_receipt"] = _receipt(
        arguments["raw_challenge"],
        policy_sha256=hashlib.sha256(arguments["raw_capacity_policy"]).hexdigest(),
        runtime_binding_sha256=hashlib.sha256(arguments["raw_runtime_binding"]).hexdigest(),
        networks=changed_networks,
    )
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError,
        match="A22N_CHALLENGE_DOCKER_NETWORK_IDENTITY_CHANGED",
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_signed_observer_key_must_match_policy_and_receipt(tmp_path, monkeypatch):
    alternate = Ed25519PrivateKey.generate()
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch, observer_private=alternate)
    # Keep the original receipt signed by receipt_fixtures.PRIVATE_KEY; it must
    # fail under the owner-authorized alternate observer key.
    arguments["raw_receipt"] = _receipt(
        arguments["raw_challenge"],
        policy_sha256=hashlib.sha256(arguments["raw_capacity_policy"]).hexdigest(),
        runtime_binding_sha256=hashlib.sha256(arguments["raw_runtime_binding"]).hexdigest(),
    )
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError, match="A22N_CHALLENGE_SIGNATURE_INVALID"
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_changed_policy_bytes_fail_before_replay(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    arguments["raw_capacity_policy"] += b" "
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError,
        match="A22N_TRUST_PREFLIGHT_AUTH_BINDING_MISMATCH",
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_expired_challenge_is_rejected_without_replay(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    arguments["now"] = NOW + timedelta(seconds=31)
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError,
        match="A22N_CHALLENGE_EXPIRED_OR_INVALID_WINDOW",
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert (
            connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_duplicate_replay_is_rejected_and_unknown_ledger_stays_unknown(tmp_path, monkeypatch):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError, match="A22N_CHALLENGE_NONCE_REPLAY"
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)

    arguments, _ledger_path, _ = _case(tmp_path / "unknown", monkeypatch)
    monkeypatch.setattr(
        replay,
        "consume_vm113_capacity_receipt_v3",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            replay.CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN")
        ),
    )
    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError, match="A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN"
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)


def test_unexpected_replay_status_with_success_suffix_is_rejected_before_acceptance(
    tmp_path, monkeypatch
):
    arguments, ledger_path, _ = _case(tmp_path, monkeypatch)
    monkeypatch.setattr(
        replay,
        "consume_vm113_capacity_receipt_v3",
        lambda *_args, **_kwargs: {
            "status": "unexpected_verified_not_authorized"
        },
    )

    with pytest.raises(
        trust_preflight.CapacityTrustPreflightError,
        match="A22N_TRUST_PREFLIGHT_REPLAY_RESULT_INVALID",
    ):
        trust_preflight.consume_vm113_capacity_receipt_with_owner_trust(**arguments)

    connection = replay.sqlite3.connect(ledger_path)
    try:
        assert connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM observer_key_sequences").fetchone()[0] == 0
    finally:
        connection.close()
