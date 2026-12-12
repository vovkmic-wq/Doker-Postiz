"""Synthetic regression tests for the nonce-bound A22-N verifier."""

from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator

import a22n_capacity_challenge as challenge_module
from a22n_create_authorization import canonical_bytes


NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
PRIVATE_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw,
)
OBSERVER_ID = "omv-a22n-capacity"
POLICY_SHA = hashlib.sha256(b"verified policy bytes").hexdigest()
PLAN_SHA = hashlib.sha256(b"exact plan bytes").hexdigest()
RUNTIME_SHA = hashlib.sha256(b"owner-pinned runtime binding bytes").hexdigest()
BOOT_ID = "00000000-0000-0000-0000-000000000113"
DOCKER_ID = "docker-daemon-vm113-test"
DATA_ROOT = "/srv/max-postiz-e1/docker"
FILESYSTEMS = [
    {
        "paths": ["/"], "mountpoint": "/", "mount_uuid": "00000000-0000-0000-0000-000000000001",
        "device": "8:1", "minimum_available_bytes": 1000, "minimum_available_inodes": 100,
    },
    {
        "paths": [DATA_ROOT], "mountpoint": "/srv/max-postiz-e1",
        "mount_uuid": "00000000-0000-0000-0000-000000000032", "device": "8:32",
        "minimum_available_bytes": 2000, "minimum_available_inodes": 200,
    },
]


def _challenge(*, created_at="2026-12-07T11:59:40Z", expires_at="2026-12-07T12:00:10Z") -> bytes:
    payload = json.loads(challenge_module.create_capacity_challenge(
        policy_sha256=POLICY_SHA, plan_sha256=PLAN_SHA,
        runtime_binding_sha256=RUNTIME_SHA, now=NOW,
    ))
    payload.update({"created_at": created_at, "expires_at": expires_at})
    return canonical_bytes(payload)


def _receipt_payload(challenge: bytes, **changes):
    request = json.loads(challenge)
    payload = {
        "schema": challenge_module.RECEIPT_SCHEMA,
        "observer_id": OBSERVER_ID,
        "sequence": 12,
        "request_id": request["request_id"],
        "challenge_sha256": hashlib.sha256(challenge).hexdigest(),
        "nonce": request["nonce"],
        "policy_sha256": POLICY_SHA,
        "plan_sha256": PLAN_SHA,
        "runtime_binding_sha256": RUNTIME_SHA,
        "vmid": 113,
        "observed_at": "2026-12-07T11:59:55Z",
        "guest": {"vmid": 113, "boot_id": BOOT_ID},
        "docker": {"daemon_id": DOCKER_ID, "data_root": DATA_ROOT},
        "filesystems": [
            {key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
            | {"available_bytes": 5000, "available_inodes": 500}
            for row in FILESYSTEMS
        ],
    }
    payload.update(changes)
    return payload


def _sign(payload: dict, *, key_id: str = OBSERVER_ID) -> bytes:
    return json.dumps({
        "payload": payload,
        "signature": {
            "algorithm": "Ed25519", "key_id": key_id,
            "value": base64.b64encode(PRIVATE_KEY.sign(canonical_bytes(payload))).decode("ascii"),
        },
    }, separators=(",", ":")).encode("utf-8")


def _verify(raw_challenge: bytes | None = None, raw_receipt: bytes | None = None, **kwargs):
    request = raw_challenge or _challenge()
    receipt = raw_receipt or _sign(_receipt_payload(request))
    values = _verify_kwargs()
    values.update(kwargs)
    return challenge_module.verify_capacity_challenge_receipt(
        request, receipt,
        **values,
    )


def test_generated_challenge_has_random_nonce_and_maximum_bounded_window():
    raw = challenge_module.create_capacity_challenge(
        policy_sha256=POLICY_SHA, plan_sha256=PLAN_SHA,
        runtime_binding_sha256=RUNTIME_SHA, now=NOW,
    )
    payload = json.loads(raw)
    assert len(bytes.fromhex(payload["nonce"])) == 32
    assert payload["vmid"] == 113
    assert (datetime.fromisoformat(payload["expires_at"].replace("Z", "+00:00"))
            - datetime.fromisoformat(payload["created_at"].replace("Z", "+00:00"))).total_seconds() == 30
    assert not {"host", "hostname", "command", "url", "endpoint"}.intersection(payload)
    assert raw == canonical_bytes(payload)


def test_receipt_requires_owner_pinned_signature_and_matches_exact_bindings():
    raw_challenge = _challenge()
    raw_receipt = _sign(_receipt_payload(raw_challenge))
    result = _verify(raw_challenge, raw_receipt)
    assert result["status"] == "nonce_bound_capacity_receipt_verified_not_authorized"
    assert result["sequence"] == 12
    assert result["receipt_sha256"] == hashlib.sha256(
        canonical_bytes(json.loads(raw_receipt))
    ).hexdigest()
    assert result["nonce_sha256"] == hashlib.sha256(
        json.loads(raw_challenge)["nonce"].encode("ascii")
    ).hexdigest()


def test_receipt_digest_replay_is_stable_across_json_whitespace_and_key_order():
    request = _challenge()
    receipt = _sign(_receipt_payload(request))
    digest = _verify(request, receipt)["receipt_sha256"]
    reformatted = json.dumps(json.loads(receipt), indent=2, sort_keys=False).encode("utf-8")
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_REPLAY"):
        _verify(request, reformatted, used_receipt_sha256=frozenset({digest}))


def test_signed_receipt_binds_exact_challenge_expiry_window():
    original = _challenge(created_at="2026-12-07T11:59:55Z", expires_at="2026-12-07T12:00:00Z")
    receipt = _sign(_receipt_payload(original, observed_at="2026-12-07T11:59:56Z"))
    changed = json.loads(original)
    changed["expires_at"] = "2026-12-07T12:00:10Z"
    changed_challenge = canonical_bytes(changed)
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_BINDING_MISMATCH"):
        _verify(changed_challenge, receipt)


def test_signature_base64_must_be_canonical():
    request = _challenge()
    envelope = json.loads(_sign(_receipt_payload(request)))
    value = envelope["signature"]["value"]
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    last_data_index = len(value) - 3
    index = alphabet.index(value[last_data_index])
    assert index & 0x0F == 0
    envelope["signature"]["value"] = value[:last_data_index] + alphabet[index | 1] + value[-2:]
    noncanonical = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SIGNATURE_INVALID"):
        _verify(request, noncanonical)


def test_challenge_must_be_the_canonical_bytes_returned_by_generator():
    request = _challenge()
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_NOT_CANONICAL"):
        _verify(b" " + request, _sign(_receipt_payload(request)))


def test_replay_snapshots_are_required_explicit_inputs():
    request = _challenge()
    receipt = _sign(_receipt_payload(request))
    kwargs = _verify_kwargs()
    kwargs.pop("used_nonces")
    with pytest.raises(TypeError):
        challenge_module.verify_capacity_challenge_receipt(request, receipt, **kwargs)


def test_observer_id_and_owner_pinned_signing_key_id_are_independent():
    request = _challenge()
    raw = _sign(_receipt_payload(request), key_id="capacity-key-2026")
    result = challenge_module.verify_capacity_challenge_receipt(
        request, raw,
        pinned_observer_public_key=PUBLIC_KEY,
        expected_observer_id=OBSERVER_ID,
        expected_observer_key_id="capacity-key-2026",
        expected_policy_sha256=POLICY_SHA,
        expected_plan_sha256=PLAN_SHA,
        expected_runtime_binding_sha256=RUNTIME_SHA,
        expected_guest_boot_id=BOOT_ID,
        expected_docker_daemon_id=DOCKER_ID,
        expected_docker_data_root=DATA_ROOT,
        expected_filesystems=FILESYSTEMS,
        last_sequence=11,
        used_nonces=frozenset(),
        used_receipt_sha256=frozenset(),
        now=NOW,
    )
    assert result["observer_id"] == OBSERVER_ID


def test_wrong_owner_pinned_public_key_and_key_id_fail_closed():
    request = _challenge()
    receipt = _sign(_receipt_payload(request))
    kwargs = _verify_kwargs()
    kwargs["pinned_observer_public_key"] = Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw,
    )
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SIGNATURE_INVALID"):
        challenge_module.verify_capacity_challenge_receipt(request, receipt, **kwargs)
    kwargs = _verify_kwargs(expected_observer_key_id="wrong-key-id")
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SIGNATURE_INVALID"):
        challenge_module.verify_capacity_challenge_receipt(request, receipt, **kwargs)


@pytest.mark.parametrize("ttl", [0, -1, 31, True])
def test_challenge_ttl_is_bounded(ttl):
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_TTL_INVALID"):
        challenge_module.create_capacity_challenge(
            policy_sha256=POLICY_SHA, plan_sha256=PLAN_SHA,
            runtime_binding_sha256=RUNTIME_SHA, now=NOW, ttl_seconds=ttl,
        )


@pytest.mark.parametrize("field", ["policy_sha256", "plan_sha256", "runtime_binding_sha256"])
def test_challenge_must_match_each_exact_hash(field):
    payload = json.loads(_challenge())
    payload[field] = "0" * 64
    request = canonical_bytes(payload)
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_BINDING_MISMATCH"):
        _verify(request)


@pytest.mark.parametrize(("created", "expires", "now", "error"), [
    ("2026-12-07T11:59:00Z", "2026-12-07T11:59:30Z", NOW, "A22N_CHALLENGE_EXPIRED_OR_INVALID_WINDOW"),
    ("2026-12-07T11:59:40Z", "2026-12-07T12:00:00Z", NOW, "A22N_CHALLENGE_EXPIRED_OR_INVALID_WINDOW"),
    ("2026-12-07T12:00:01Z", "2026-12-07T12:00:20Z", NOW, "A22N_CHALLENGE_EXPIRED_OR_INVALID_WINDOW"),
    ("2026-12-07T11:59:40Z", "2026-12-07T12:00:11Z", NOW, "A22N_CHALLENGE_EXPIRED_OR_INVALID_WINDOW"),
])
def test_expired_future_or_overlong_challenges_fail_closed(created, expires, now, error):
    payload = json.loads(_challenge())
    payload.update(created_at=created, expires_at=expires)
    with pytest.raises(challenge_module.CapacityChallengeError, match=error):
        challenge_module.verify_capacity_challenge_receipt(
            canonical_bytes(payload), _sign(_receipt_payload(canonical_bytes(payload))),
            **_verify_kwargs(now=now),
        )


def _verify_kwargs(**overrides):
    values = {
        "pinned_observer_public_key": PUBLIC_KEY,
        "expected_observer_id": OBSERVER_ID,
        "expected_observer_key_id": OBSERVER_ID,
        "expected_policy_sha256": POLICY_SHA,
        "expected_plan_sha256": PLAN_SHA,
        "expected_runtime_binding_sha256": RUNTIME_SHA,
        "expected_guest_boot_id": BOOT_ID,
        "expected_docker_daemon_id": DOCKER_ID,
        "expected_docker_data_root": DATA_ROOT,
        "expected_filesystems": FILESYSTEMS,
        "last_sequence": 11,
        "used_nonces": frozenset(),
        "used_receipt_sha256": frozenset(),
        "now": NOW,
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(("observed_at", "error"), [
    ("2026-12-07T12:00:01Z", "A22N_CHALLENGE_RECEIPT_FROM_FUTURE"),
    ("2026-12-07T11:59:39Z", "A22N_CHALLENGE_RECEIPT_OUTSIDE_WINDOW"),
    ("2026-12-07T11:59:39.999Z", "A22N_CHALLENGE_RECEIPT_OUTSIDE_WINDOW"),
])
def test_receipt_future_or_outside_challenge_window_is_rejected(observed_at, error):
    request = _challenge()
    with pytest.raises(challenge_module.CapacityChallengeError, match=error):
        _verify(request, _sign(_receipt_payload(request, observed_at=observed_at)))


def test_receipt_stale_at_verification_is_rejected_inside_live_challenge_window():
    request = _challenge(created_at="2026-12-07T11:59:20Z", expires_at="2026-12-07T11:59:50Z")
    receipt = _sign(_receipt_payload(request, observed_at="2026-12-07T11:59:28Z"))
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_STALE"):
        _verify(request, receipt, now=datetime(2026, 12, 7, 11, 59, 49, tzinfo=timezone.utc))


def test_v2_receipt_at_exact_challenge_expiry_is_outside_window():
    request = _challenge(created_at="2026-12-07T11:59:30Z", expires_at="2026-12-07T12:00:00Z")
    receipt = _sign(_receipt_payload(request, observed_at="2026-12-07T12:00:00Z"))
    with pytest.raises(challenge_module.CapacityChallengeError,
                       match="A22N_CHALLENGE_RECEIPT_OUTSIDE_WINDOW"):
        _verify(request, receipt, now=datetime(2026, 12, 7, 11, 59, 59, tzinfo=timezone.utc))


def test_replay_nonce_hash_and_non_increasing_sequence_are_rejected():
    request = _challenge()
    receipt = _sign(_receipt_payload(request))
    nonce = json.loads(request)["nonce"]
    digest = hashlib.sha256(canonical_bytes(json.loads(receipt))).hexdigest()
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _verify(request, receipt, used_nonces=frozenset({nonce}))
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_REPLAY"):
        _verify(request, receipt, used_receipt_sha256=frozenset({digest}))
    receipt_same_sequence = _sign(_receipt_payload(request, sequence=11))
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SEQUENCE_REPLAY"):
        _verify(request, receipt_same_sequence)
    receipt_nonpositive_sequence = _sign(_receipt_payload(request, sequence=0))
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(request, receipt_nonpositive_sequence)


@pytest.mark.parametrize(("field", "value"), [
    ("policy_sha256", "0" * 64),
    ("plan_sha256", "0" * 64),
    ("runtime_binding_sha256", "0" * 64),
    ("challenge_sha256", "0" * 64),
    ("nonce", "f" * 64),
    ("request_id", "00000000-0000-0000-0000-000000000099"),
])
def test_receipt_replay_or_binding_fields_must_match_challenge(field, value):
    request = _challenge()
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_BINDING_MISMATCH"):
        _verify(request, _sign(_receipt_payload(request, **{field: value})))


def test_receipt_vmid_must_be_vm113():
    request = _challenge()
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(request, _sign(_receipt_payload(request, vmid=112)))


@pytest.mark.parametrize("changes", [
    {"sequence": 12.0},
    {"vmid": 113.0},
    {"guest": {"vmid": 113.0, "boot_id": BOOT_ID}},
])
def test_json_integral_floats_do_not_pass_integer_contracts(changes):
    request = _challenge()
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(request, _sign(_receipt_payload(request, **changes)))


@pytest.mark.parametrize(("field", "value", "error"), [
    ("guest", {"vmid": 113, "boot_id": "00000000-0000-0000-0000-000000000114"}, "A22N_CHALLENGE_GUEST_IDENTITY_CHANGED"),
    ("docker", {"daemon_id": "changed", "data_root": DATA_ROOT}, "A22N_CHALLENGE_DOCKER_IDENTITY_CHANGED"),
])
def test_guest_and_docker_identity_are_bound(field, value, error):
    request = _challenge()
    with pytest.raises(challenge_module.CapacityChallengeError, match=error):
        _verify(request, _sign(_receipt_payload(request, **{field: value})))


@pytest.mark.parametrize(("field", "value"), [
    ("available_bytes", 1999),
    ("available_inodes", 199),
])
def test_every_mount_must_meet_byte_and_inode_floors(field, value):
    request = _challenge()
    rows = deepcopy(_receipt_payload(request)["filesystems"])
    rows[1][field] = value
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_BELOW_RESERVE"):
        _verify(request, _sign(_receipt_payload(request, filesystems=rows)))


@pytest.mark.parametrize("field", ["available_bytes", "available_inodes"])
def test_json_integral_float_capacity_is_not_accepted(field):
    request = _challenge()
    rows = deepcopy(_receipt_payload(request)["filesystems"])
    rows[1][field] = 5000.0
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(request, _sign(_receipt_payload(request, filesystems=rows)))


@pytest.mark.parametrize("defect", ["mountpoint", "uuid", "device", "path", "missing", "extra"])
def test_filesystems_must_match_verified_inventory_exactly(defect):
    request = _challenge()
    rows = deepcopy(_receipt_payload(request)["filesystems"])
    if defect == "mountpoint":
        rows[1]["mountpoint"] = "/srv"
    elif defect == "uuid":
        rows[1]["mount_uuid"] = "00000000-0000-0000-0000-000000000099"
    elif defect == "device":
        rows[1]["device"] = "8:99"
    elif defect == "path":
        rows[1]["paths"] = ["/srv/elsewhere"]
    elif defect == "missing":
        rows.pop()
    else:
        rows.append(deepcopy(rows[0]))
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_FILESYSTEM_MISMATCH"):
        _verify(request, _sign(_receipt_payload(request, filesystems=rows)))


def test_duplicate_json_keys_and_unknown_fields_are_rejected():
    request = _challenge()
    duplicate_challenge = b'{"schema":"a22n-capacity-challenge-v1","schema":"other"}'
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_JSON_OR_SCHEMA_INVALID"):
        _verify(duplicate_challenge, _sign(_receipt_payload(_challenge())))

    receipt = _sign(_receipt_payload(request))
    duplicate_receipt = receipt.replace(b'"observer_id":"omv-a22n-capacity"',
                                        b'"observer_id":"omv-a22n-capacity","observer_id":"forged"')
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_JSON_OR_SCHEMA_INVALID"):
        _verify(request, duplicate_receipt)

    payload = json.loads(request)
    payload["endpoint"] = "https://untrusted.invalid"
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(canonical_bytes(payload))

    receipt_payload = _receipt_payload(request)
    receipt_payload["host"] = "observer.internal"
    with pytest.raises(challenge_module.CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _verify(request, _sign(receipt_payload))


@pytest.mark.parametrize("filename", [
    "a22n-capacity-challenge-v1.schema.json", "a22n-capacity-receipt-v2.schema.json",
])
def test_static_schemas_are_valid_draft_2020_12_documents(filename):
    schema = json.loads((Path(__file__).parent / filename).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)


def test_verified_result_never_opens_executor_allowlist():
    import a22n_execution_gate as execution_gate

    assert _verify()["status"] == "nonce_bound_capacity_receipt_verified_not_authorized"
    assert execution_gate.NEWS_RU_EXECUTABLE_PLAN_STATUSES == frozenset()
