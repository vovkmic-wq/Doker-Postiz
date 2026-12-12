"""Synthetic tests for the isolated A22-N receipt-signing primitive."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import a22n_capacity_challenge as challenge_module
import a22n_capacity_receipt_signer as signer_module
from a22n_capacity_receipt_signer import (
    CapacityReceiptSigningError,
    _validate_sample,
    sign_capacity_receipt,
)
from a22n_create_authorization import canonical_bytes


NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
OBSERVER_ID = "omv-a22n-capacity"
KEY_ID = "omv-a22n-key-1"
POLICY_SHA = hashlib.sha256(b"pinned policy").hexdigest()
PLAN_SHA = hashlib.sha256(b"pinned plan").hexdigest()
RUNTIME_SHA = hashlib.sha256(b"pinned runtime binding").hexdigest()
BOOT_ID = "00000000-0000-0000-0000-000000000113"
DOCKER_ID = "synthetic-docker-daemon-vm113"
DOCKER_ROOT = "/srv/max-postiz-e1/docker"
FILESYSTEMS = [
    {
        "paths": ["/"],
        "mountpoint": "/",
        "mount_uuid": "00000000-0000-0000-0000-000000000001",
        "device": "8:1",
        "minimum_available_bytes": 100,
        "minimum_available_inodes": 10,
    },
    {
        "paths": [DOCKER_ROOT],
        "mountpoint": "/srv/max-postiz-e1",
        "mount_uuid": "00000000-0000-0000-0000-000000000032",
        "device": "8:32",
        "minimum_available_bytes": 200,
        "minimum_available_inodes": 20,
    },
]
PRIVATE_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw,
    serialization.PublicFormat.Raw,
)


def _challenge(*, expires_at="2026-12-07T12:00:10Z") -> bytes:
    payload = {
        "schema": challenge_module.CHALLENGE_SCHEMA,
        "request_id": "00000000-0000-0000-0000-000000000114",
        "nonce": "1" * 64,
        "created_at": "2026-12-07T11:59:40Z",
        "expires_at": expires_at,
        "vmid": 113,
        "policy_sha256": POLICY_SHA,
        "plan_sha256": PLAN_SHA,
        "runtime_binding_sha256": RUNTIME_SHA,
    }
    return canonical_bytes(payload)


def _sample():
    return {
        "guest": {"vmid": 113, "boot_id": BOOT_ID},
        "docker": {"daemon_id": DOCKER_ID, "data_root": DOCKER_ROOT},
        "filesystems": [
            {
                **{
                    key: list(row[key]) if key == "paths" else row[key]
                    for key in ("paths", "mountpoint", "mount_uuid", "device")
                },
                "available_bytes": 5000,
                "available_inodes": 500,
            }
            for row in FILESYSTEMS
        ],
    }


def _sign(challenge=None, *, sample=None, observed_at=None, **changes):
    values = {
        "sample": _sample() if sample is None else sample,
        "observed_at": observed_at or datetime(2026, 12, 7, 11, 59, 55, tzinfo=timezone.utc),
        "sequence": 12,
        "observer_id": OBSERVER_ID,
        "key_id": KEY_ID,
        "signing_key": PRIVATE_KEY,
        "expected_policy_sha256": POLICY_SHA,
        "expected_plan_sha256": PLAN_SHA,
        "expected_runtime_binding_sha256": RUNTIME_SHA,
        "now": NOW,
    }
    values.update(changes)
    return sign_capacity_receipt(challenge or _challenge(), **values)


def _verify_kwargs(**changes):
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
        "expected_filesystems": FILESYSTEMS,
        "last_sequence": 11,
        "used_nonces": set(),
        "used_receipt_sha256": set(),
        "now": NOW,
    }
    values.update(changes)
    return values


def test_signed_receipt_roundtrips_against_owner_pinned_verifier():
    raw_challenge = _challenge()
    raw_receipt = _sign(raw_challenge)

    result = challenge_module.verify_capacity_challenge_receipt(
        raw_challenge,
        raw_receipt,
        **_verify_kwargs(),
    )

    assert result["status"] == "nonce_bound_capacity_receipt_verified_not_authorized"
    assert result["sequence"] == 12
    assert result["request_id"] == "00000000-0000-0000-0000-000000000114"
    assert result["plan_sha256"] == PLAN_SHA


def test_signer_rejects_wrong_pinned_challenge_bindings():
    with pytest.raises(CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_BINDING_MISMATCH"):
        _sign(expected_plan_sha256="0" * 64)


def test_signer_rejects_expired_challenge_before_signing():
    with pytest.raises(CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_CHALLENGE_INVALID"):
        _sign(_challenge(expires_at="2026-12-07T11:59:50Z"))


@pytest.mark.parametrize(
    "observed_at",
    [
        datetime(2026, 12, 7, 11, 59, 30, tzinfo=timezone.utc),
        datetime(2026, 12, 7, 12, 0, 1, tzinfo=timezone.utc),
    ],
)
def test_signer_rejects_observation_outside_challenge_window(observed_at):
    with pytest.raises(
        CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_OBSERVATION_STALE_OR_OUTSIDE_WINDOW"
    ):
        _sign(observed_at=observed_at)


def test_signer_rejects_stale_observation():
    with pytest.raises(
        CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_OBSERVATION_STALE_OR_OUTSIDE_WINDOW"
    ):
        _sign(
            observed_at=datetime(2026, 12, 7, 11, 59, 45, tzinfo=timezone.utc),
            now=datetime(2026, 12, 7, 12, 0, 6, tzinfo=timezone.utc),
        )


@pytest.mark.parametrize(
    "change",
    [
        {"guest": {"vmid": 112, "boot_id": BOOT_ID}},
        {"guest": {"vmid": 113, "boot_id": "not-a-uuid"}},
        {"docker": {"daemon_id": "", "data_root": DOCKER_ROOT}},
        {"docker": {"daemon_id": DOCKER_ID, "data_root": "relative/path"}},
        {"filesystems": []},
    ],
)
def test_signer_rejects_invalid_sample_identity(change):
    sample = _sample()
    sample.update(deepcopy(change))
    with pytest.raises(CapacityReceiptSigningError):
        _sign(sample=sample)


def test_validated_sample_is_a_deep_immutable_snapshot():
    sample = _sample()
    snapshot = _validate_sample(sample)

    sample["guest"]["boot_id"] = "00000000-0000-0000-0000-000000000999"
    sample["docker"]["data_root"] = "/changed"
    sample["filesystems"][0]["paths"].append("/changed")
    sample["filesystems"][0]["available_bytes"] = 0

    assert snapshot["guest"]["boot_id"] == BOOT_ID
    assert snapshot["docker"]["data_root"] == DOCKER_ROOT
    assert snapshot["filesystems"][0]["paths"] == ("/",)
    assert snapshot["filesystems"][0]["available_bytes"] == 5000
    with pytest.raises(TypeError):
        snapshot["guest"]["boot_id"] = "changed"
    with pytest.raises(AttributeError):
        snapshot["filesystems"][0]["paths"].append("/changed")


@pytest.mark.parametrize("target", ["paths", "filesystems"])
def test_list_growth_during_snapshot_is_bounded_and_rejected(monkeypatch, target):
    sample = _sample()
    values = sample["filesystems"][0]["paths"] if target == "paths" else sample["filesystems"]
    original_islice = signer_module.islice
    grew = False

    def grow_before_bounded_copy(value, stop):
        nonlocal grew
        if value is values and not grew:
            grew = True
            if target == "paths":
                value.extend(["/raced"] * 10_000)
            else:
                value.extend([deepcopy(value[0])] * 10_000)
        return original_islice(value, stop)

    monkeypatch.setattr(signer_module, "islice", grow_before_bounded_copy)
    with pytest.raises(CapacityReceiptSigningError):
        _validate_sample(sample)
    assert grew
    monkeypatch.undo()
    assert signer_module.islice is original_islice


def test_mapping_growth_during_snapshot_is_bounded_and_rejected(monkeypatch):
    sample = _sample()
    guest = sample["guest"]
    original_islice = signer_module.islice
    grew = False

    def grow_before_bounded_copy(value, stop):
        nonlocal grew
        if value is guest and not grew:
            grew = True
            value.update({f"raced-{index}": index for index in range(10_000)})
        return original_islice(value, stop)

    monkeypatch.setattr(signer_module, "islice", grow_before_bounded_copy)
    with pytest.raises(CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_GUEST_INVALID"):
        _validate_sample(sample)
    assert grew
    monkeypatch.undo()
    assert signer_module.islice is original_islice


@pytest.mark.parametrize(
    "mutation",
    [
        "too_many_filesystems",
        "too_many_paths",
        "long_path",
        "too_many_path_bytes",
        "too_many_mountpoint_bytes",
        "long_docker_id",
        "long_data_root",
        "long_device",
        "oversized_counter",
        "receipt_too_large",
    ],
)
def test_signer_rejects_over_limit_input_before_signing(mutation):
    sample = _sample()
    if mutation == "too_many_filesystems":
        sample["filesystems"] = sample["filesystems"] * 65
    elif mutation == "too_many_paths":
        sample["filesystems"][0]["paths"] = [f"/{index}" for index in range(65)]
    elif mutation == "long_path":
        sample["filesystems"][0]["paths"] = ["/" + "x" * 4096]
    elif mutation == "too_many_path_bytes":
        sample["filesystems"] = [
            {
                "paths": [f"/{index}/" + "x" * 4000],
                "mountpoint": f"/{index}",
                "mount_uuid": f"00000000-0000-0000-0000-{index:012d}",
                "device": f"8:{index}",
                "available_bytes": 1,
                "available_inodes": 1,
            }
            for index in range(13)
        ]
    elif mutation == "too_many_mountpoint_bytes":
        sample["filesystems"] = [
            {
                "paths": [f"/{index}"],
                "mountpoint": f"/{index}/" + "x" * 4000,
                "mount_uuid": f"00000000-0000-0000-0000-{index:012d}",
                "device": f"8:{index}",
                "available_bytes": 1,
                "available_inodes": 1,
            }
            for index in range(13)
        ]
    elif mutation == "long_docker_id":
        sample["docker"]["daemon_id"] = "d" * 257
    elif mutation == "long_data_root":
        sample["docker"]["data_root"] = "/" + "x" * 4096
    elif mutation == "long_device":
        sample["filesystems"][0]["device"] = "8:" + "1" * 33
    elif mutation == "oversized_counter":
        sample["filesystems"][0]["available_bytes"] = 1 << 63
    else:
        paths = [f"/p{index:02}" for index in range(64)]
        sample["filesystems"] = [
            {
                "paths": list(paths),
                "mountpoint": f"/m/{index}",
                "mount_uuid": f"00000000-0000-0000-0000-{index:012d}",
                "device": f"8:{index}",
                "available_bytes": 1,
                "available_inodes": 1,
            }
            for index in range(128)
        ]

    expected_error = (
        "A22N_RECEIPT_SIGNER_OUTPUT_TOO_LARGE" if mutation == "receipt_too_large" else None
    )
    if expected_error is None:
        with pytest.raises(CapacityReceiptSigningError):
            _sign(sample=sample)
    else:
        with pytest.raises(CapacityReceiptSigningError, match=expected_error):
            _sign(sample=sample)


def test_signer_rejects_oversized_sequence():
    with pytest.raises(CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_SEQUENCE_INVALID"):
        _sign(sequence=1 << 63)


def test_signer_requires_an_explicit_ed25519_key_object():
    with pytest.raises(
        CapacityReceiptSigningError, match="A22N_RECEIPT_SIGNER_KEY_OBJECT_REQUIRED"
    ):
        _sign(signing_key=None)


def test_receipt_key_id_is_signed_and_consumer_rejects_an_unpinned_key_id():
    raw_challenge = _challenge()
    raw_receipt = _sign(raw_challenge)
    kwargs = _verify_kwargs(expected_observer_key_id="different-key")

    with pytest.raises(
        challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SIGNATURE_INVALID"
    ):
        challenge_module.verify_capacity_challenge_receipt(raw_challenge, raw_receipt, **kwargs)


@pytest.mark.parametrize(
    ("replay_state", "error"),
    [
        ({"used_nonces": {"1" * 64}}, "A22N_CHALLENGE_NONCE_REPLAY"),
        ({"last_sequence": 12}, "A22N_CHALLENGE_SEQUENCE_REPLAY"),
    ],
)
def test_consumer_replay_fences_apply_to_signed_output(replay_state, error):
    raw_challenge = _challenge()
    raw_receipt = _sign(raw_challenge)
    kwargs = _verify_kwargs(**replay_state)

    with pytest.raises(challenge_module.CapacityChallengeError, match=error):
        challenge_module.verify_capacity_challenge_receipt(raw_challenge, raw_receipt, **kwargs)


def test_consumer_rejects_receipt_digest_replay():
    raw_challenge = _challenge()
    raw_receipt = _sign(raw_challenge)
    verified = challenge_module.verify_capacity_challenge_receipt(
        raw_challenge,
        raw_receipt,
        **_verify_kwargs(),
    )

    with pytest.raises(
        challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_REPLAY"
    ):
        challenge_module.verify_capacity_challenge_receipt(
            raw_challenge,
            raw_receipt,
            **_verify_kwargs(used_receipt_sha256={verified["receipt_sha256"]}),
        )


def test_signer_does_not_authorize_executor_or_persist_replay_state():
    import a22n_execution_gate as execution_gate

    raw_receipt = _sign()
    assert b"private" not in raw_receipt
    assert execution_gate.NEWS_RU_EXECUTABLE_PLAN_STATUSES == frozenset()
