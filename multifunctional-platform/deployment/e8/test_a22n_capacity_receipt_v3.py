"""Synthetic tests for the nonce-bound Docker-network receipt v3 contract."""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from a22n_capacity_challenge import MAX_JSON_BYTES, create_capacity_challenge
from a22n_capacity_receipt_v3 import (
    CapacityChallengeError,
    CapacityReceiptSigningError,
    sign_capacity_receipt_v3,
    verify_capacity_challenge_receipt_v3,
)
from a22n_create_authorization import canonical_bytes


NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
OBSERVER_ID = "omv-a22n-capacity"
KEY_ID = "omv-a22n-key-1"
POLICY_SHA = hashlib.sha256(b"pinned policy").hexdigest()
PLAN_SHA = hashlib.sha256(b"pinned plan").hexdigest()
RUNTIME_SHA = hashlib.sha256(b"pinned runtime binding").hexdigest()
BOOT_ID = "00000000-0000-0000-0000-000000000113"
DOCKER_ID = "synthetic-docker-daemon-vm113"
DOCKER_ROOT = "/srv/max-postiz-e1/docker"
NETWORK_IDS = {
    "news-profile-control": "1" * 64,
    "news-profile-default": "2" * 64,
}
FILESYSTEMS = [
    {
        "paths": ["/"], "mountpoint": "/",
        "mount_uuid": "00000000-0000-0000-0000-000000000001", "device": "8:1",
        "minimum_available_bytes": 100, "minimum_available_inodes": 10,
    },
    {
        "paths": [DOCKER_ROOT], "mountpoint": "/srv/max-postiz-e1",
        "mount_uuid": "00000000-0000-0000-0000-000000000032", "device": "8:32",
        "minimum_available_bytes": 200, "minimum_available_inodes": 20,
    },
]
PRIVATE_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw,
)


def _challenge(*, created_at=datetime(2026, 12, 9, 11, 59, 40, tzinfo=timezone.utc), ttl=30) -> bytes:
    return create_capacity_challenge(
        policy_sha256=POLICY_SHA,
        plan_sha256=PLAN_SHA,
        runtime_binding_sha256=RUNTIME_SHA,
        now=created_at,
        ttl_seconds=ttl,
    )


def _sample() -> dict:
    return {
        "guest": {"vmid": 113, "boot_id": BOOT_ID},
        "docker": {"daemon_id": DOCKER_ID, "data_root": DOCKER_ROOT},
        "filesystems": [
            {
                **{key: list(row[key]) if key == "paths" else row[key]
                   for key in ("paths", "mountpoint", "mount_uuid", "device")},
                "available_bytes": 5000,
                "available_inodes": 500,
            }
            for row in FILESYSTEMS
        ],
    }


def _sign(challenge: bytes | None = None, *, networks=None, observed_at=None, sample=None, now=NOW) -> bytes:
    return sign_capacity_receipt_v3(
        challenge or _challenge(),
        sample=_sample() if sample is None else sample,
        network_ids=NETWORK_IDS if networks is None else networks,
        observed_at=observed_at or datetime(2026, 12, 9, 11, 59, 55, tzinfo=timezone.utc),
        sequence=12,
        observer_id=OBSERVER_ID,
        key_id=KEY_ID,
        signing_key=PRIVATE_KEY,
        expected_policy_sha256=POLICY_SHA,
        expected_plan_sha256=PLAN_SHA,
        expected_runtime_binding_sha256=RUNTIME_SHA,
        now=now,
    )


def _verify(raw_receipt: bytes | None = None, *, challenge: bytes | None = None, **changes):
    challenge = challenge or _challenge()
    values = {
        "pinned_observer_public_key": PUBLIC_KEY,
        "expected_observer_id": OBSERVER_ID,
        "expected_observer_key_id": KEY_ID,
        "expected_policy_sha256": POLICY_SHA,
        "expected_plan_sha256": PLAN_SHA,
        "expected_runtime_binding_sha256": RUNTIME_SHA,
        "expected_guest_boot_id": BOOT_ID,
        "expected_docker_daemon_id": DOCKER_ID,
        "expected_docker_data_root": DOCKER_ROOT,
        "expected_docker_network_ids": NETWORK_IDS,
        "expected_filesystems": FILESYSTEMS,
        "last_sequence": 11,
        "used_nonces": set(),
        "used_receipt_sha256": set(),
        "now": NOW,
    }
    values.update(changes)
    return verify_capacity_challenge_receipt_v3(challenge, raw_receipt or _sign(challenge), **values)


def test_v3_receipt_roundtrips_with_network_ids_bound_to_daemon():
    result = _verify()
    assert result["status"] == "nonce_bound_capacity_receipt_v3_verified_not_authorized"
    assert result["docker_network_ids"] == NETWORK_IDS
    assert result["sequence"] == 12


@pytest.mark.parametrize("networks", [
    {"news-profile-control": "1" * 64},
    {**NETWORK_IDS, "unapproved": "3" * 64},
    {"news-profile-control": "9" * 64, "news-profile-default": "2" * 64},
])
def test_v3_verifier_rejects_missing_extra_or_drifted_network_ids(networks):
    challenge = _challenge()
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_DOCKER_NETWORK_IDENTITY_CHANGED"):
        _verify(_sign(challenge, networks=networks), challenge=challenge)


@pytest.mark.parametrize("networks", [
    {},
    {"bad name": "1" * 64},
    {"network": "xyz"},
    {f"n{index}": f"{index:064x}" for index in range(33)},
])
def test_v3_signer_rejects_invalid_or_unbounded_network_mapping(networks):
    with pytest.raises(CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_NETWORK_IDS_INVALID"):
        _sign(networks=networks)


def test_v3_receipt_signature_covers_network_ids():
    raw = _sign()
    envelope = json.loads(raw)
    envelope["payload"]["docker"]["network_ids"]["news-profile-default"] = "f" * 64
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_SIGNATURE_INVALID"):
        _verify(canonical_bytes(envelope))


@pytest.mark.parametrize("observed_at", [
    datetime(2026, 12, 9, 11, 59, 30, tzinfo=timezone.utc),
    datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc),
    datetime(2026, 12, 9, 12, 0, 1, tzinfo=timezone.utc),
])
def test_v3_signer_rejects_measurement_outside_challenge_window(observed_at):
    with pytest.raises(CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_OBSERVATION_STALE_OR_OUTSIDE_WINDOW"):
        _sign(_challenge(ttl=20), observed_at=observed_at, now=NOW - timedelta(seconds=1))


def test_v3_receipt_stale_replay_and_unknown_field_fail_closed():
    challenge = _challenge()
    raw = _sign(challenge)
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_REPLAY"):
        _verify(raw, challenge=challenge, used_receipt_sha256={hashlib.sha256(raw).hexdigest()})
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _verify(raw, challenge=challenge, used_nonces={json.loads(challenge)["nonce"]})
    stale_challenge = _challenge(created_at=datetime(2026, 12, 9, 11, 59, 20, tzinfo=timezone.utc), ttl=30)
    stale_receipt = _sign(
        stale_challenge,
        observed_at=datetime(2026, 12, 9, 11, 59, 28, tzinfo=timezone.utc),
        now=datetime(2026, 12, 9, 11, 59, 48, tzinfo=timezone.utc),
    )
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_STALE"):
        _verify(stale_receipt, challenge=stale_challenge,
                now=datetime(2026, 12, 9, 11, 59, 49, tzinfo=timezone.utc))
    envelope = json.loads(raw)
    envelope["payload"]["unapproved"] = True
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(canonical_bytes(envelope), challenge=challenge)


def test_v3_output_is_canonical_bounded_and_challenge_duplicate_keys_reject():
    raw = _sign()
    assert len(raw) <= MAX_JSON_BYTES
    assert raw == canonical_bytes(json.loads(raw))
    challenge = _challenge()
    duplicated = challenge[:-1] + b',"vmid":113}'
    with pytest.raises(CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_CHALLENGE_INVALID"):
        _sign(duplicated)


def test_v3_receipt_rejects_signed_sequence_above_sqlite_integer_maximum():
    schema = json.loads(Path(__file__).with_name("a22n-capacity-receipt-v3.schema.json").read_text())
    assert schema["$defs"]["payload"]["properties"]["sequence"]["maximum"] == 9223372036854775807

    challenge = _challenge()
    envelope = json.loads(_sign(challenge))
    envelope["payload"]["sequence"] = 9223372036854775808
    envelope["signature"]["value"] = base64.b64encode(
        PRIVATE_KEY.sign(canonical_bytes(envelope["payload"])),
    ).decode("ascii")
    signed_out_of_range_receipt = canonical_bytes(envelope)

    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(signed_out_of_range_receipt, challenge=challenge)


def test_v3_signer_does_not_mutate_caller_network_mapping():
    networks = deepcopy(NETWORK_IDS)
    _sign(networks=networks)
    assert networks == NETWORK_IDS
