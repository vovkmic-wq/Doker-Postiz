"""Offline tests for the signed, non-authorizing A22-N capacity preflight."""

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

import a22n_capacity_receipt as capacity
from a22n_create_authorization import canonical_bytes


NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
KEY_ID = "a22n-capacity-test-v1"
PRIVATE_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw,
)
TRUSTED_KEYS = {KEY_ID: PUBLIC_KEY}
PLAN_SHA256 = hashlib.sha256(b"pinned synthetic A22-N plan").hexdigest()
GUEST = {"vmid": 113, "boot_id": "00000000-0000-0000-0000-000000000113"}
DOCKER = {"daemon_id": "docker-daemon-synthetic-113", "data_root": "/srv/a22n/docker"}
FILESYSTEMS = [
    {
        "paths": ["/"],
        "mountpoint": "/",
        "mount_uuid": "00000000-0000-0000-0000-000000000001",
        "device": "8:1",
        "minimum_available_bytes": 1000,
        "minimum_available_inodes": 100,
    },
    {
        "paths": ["/srv/a22n/docker"],
        "mountpoint": "/srv/a22n",
        "mount_uuid": "00000000-0000-0000-0000-000000000032",
        "device": "8:32",
        "minimum_available_bytes": 1000,
        "minimum_available_inodes": 100,
    },
]
EXPECTED_FILESYSTEMS = {
    "plan_sha256": PLAN_SHA256,
    "filesystems": [
        {key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
        for row in FILESYSTEMS
    ],
}


def _sign(payload: dict) -> bytes:
    envelope = {
        "payload": payload,
        "signature": {
            "algorithm": "Ed25519",
            "key_id": KEY_ID,
            "value": base64.b64encode(PRIVATE_KEY.sign(canonical_bytes(payload))).decode("ascii"),
        },
    }
    return json.dumps(envelope, separators=(",", ":")).encode("utf-8")


def _policy(**changes) -> dict:
    value = {
        "schema": capacity.CAPACITY_POLICY_SCHEMA,
        "policy_id": "synthetic-vm113-capacity",
        "policy_version": "test-v1",
        "issued_at": "2026-12-06T11:00:00Z",
        "expires_at": "2026-12-06T13:00:00Z",
        "max_receipt_age_seconds": 900,
        "plan_sha256": PLAN_SHA256,
        "observer": {"observer_id": "omv-observer-synthetic"},
        "guest": deepcopy(GUEST),
        "docker": deepcopy(DOCKER),
        "filesystems": deepcopy(FILESYSTEMS),
    }
    value.update(changes)
    return value


def _observation(
    *, observed_at="2026-12-06T11:59:00Z", policy_sha256=None, plan_sha256=PLAN_SHA256,
    observer_id="omv-observer-synthetic", guest=None, docker=None, filesystems=None,
) -> dict:
    raw_policy = _sign(_policy())
    return {
        "schema": capacity.CAPACITY_RECEIPT_SCHEMA,
        "policy_sha256": policy_sha256 or hashlib.sha256(raw_policy).hexdigest(),
        "plan_sha256": plan_sha256,
        "observed_at": observed_at,
        "observer_id": observer_id,
        "guest": deepcopy(guest if guest is not None else GUEST),
        "docker": deepcopy(docker if docker is not None else DOCKER),
        "filesystems": deepcopy(filesystems if filesystems is not None else [
            {**{key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")},
             "available_bytes": 5000, "available_inodes": 500}
            for row in FILESYSTEMS
        ]),
    }


def _bundle(*, policy=None, first=None, second=None):
    raw_policy = _sign(policy or _policy())
    policy_sha = hashlib.sha256(raw_policy).hexdigest()

    def adjusted(value, observed_at):
        value = deepcopy(value or _observation(observed_at=observed_at))
        value["policy_sha256"] = policy_sha
        return value

    raw_first = _sign(adjusted(first, "2026-12-06T11:59:00Z"))
    raw_second = _sign(adjusted(second, "2026-12-06T11:59:30Z"))
    return raw_policy, raw_first, raw_second


def _verify(
    bundle, *, trusted_keys=TRUSTED_KEYS, plan_sha=PLAN_SHA256,
    expected_filesystems=EXPECTED_FILESYSTEMS, now=NOW,
):
    return capacity.verify_capacity_preflight(
        *bundle, trusted_keys=trusted_keys, expected_plan_sha256=plan_sha,
        expected_filesystems=expected_filesystems, now=now,
    )


def test_two_signed_fresh_observations_return_exact_raw_reobservation_digest():
    bundle = _bundle()
    result = _verify(bundle)
    assert result == {
        "status": "capacity_preflight_matched_not_authorized",
        "observer_id": "omv-observer-synthetic",
        "guest": GUEST,
        "docker": DOCKER,
        "policy_sha256": hashlib.sha256(bundle[0]).hexdigest(),
        "capacity_receipt_sha256": hashlib.sha256(bundle[2]).hexdigest(),
        "plan_sha256": PLAN_SHA256,
    }


def test_changed_signed_payload_bytes_fail_signature_verification():
    bundle = list(_bundle())
    envelope = json.loads(bundle[1])
    envelope["payload"]["observer_id"] = "forged-observer"
    bundle[1] = json.dumps(envelope, separators=(",", ":")).encode()
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_SIGNATURE_INVALID"):
        _verify(tuple(bundle))


@pytest.mark.parametrize("which", ["policy", "observation", "reobservation"])
def test_untrusted_or_missing_signature_key_is_rejected(which):
    bundle = _bundle()
    keys = {} if which == "policy" else TRUSTED_KEYS
    if which != "policy":
        envelope = json.loads(bundle[1 if which == "observation" else 2])
        envelope["signature"]["key_id"] = "foreign-key"
        index = 1 if which == "observation" else 2
        bundle = list(bundle)
        bundle[index] = json.dumps(envelope, separators=(",", ":")).encode()
    expected_error = (
        "A22N_CAPACITY_TRUST_OR_PLAN_UNAVAILABLE" if which == "policy"
        else "A22N_CAPACITY_SIGNATURE_INVALID"
    )
    with pytest.raises(capacity.CapacityReceiptError, match=expected_error):
        _verify(bundle, trusted_keys=keys)


@pytest.mark.parametrize("which", ["first", "second"])
def test_stale_signed_observation_is_rejected(which):
    stale = _observation(observed_at="2026-12-06T11:00:00Z")
    bundle = _bundle(**{which: stale})
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_RECEIPT_STALE"):
        _verify(bundle)


def test_expired_or_future_issued_capacity_policy_is_rejected():
    for fields in (
        {"expires_at": "2026-12-06T12:00:00Z"},
        {"issued_at": "2026-12-06T12:00:01Z"},
    ):
        with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_EXPIRED"):
            _verify(_bundle(policy=_policy(**fields)))


@pytest.mark.parametrize(("field", "error"), [
    ("guest", "A22N_CAPACITY_GUEST_IDENTITY_CHANGED"),
    ("docker", "A22N_CAPACITY_DOCKER_IDENTITY_CHANGED"),
])
def test_reboot_or_docker_replacement_invalidates_observation(field, error):
    changed = deepcopy(GUEST if field == "guest" else DOCKER)
    changed["boot_id" if field == "guest" else "daemon_id"] = "replacement-identity"
    observation = _observation(**{field: changed})
    with pytest.raises(capacity.CapacityReceiptError, match=error):
        _verify(_bundle(first=observation))


@pytest.mark.parametrize(("field", "value"), [
    ("mountpoint", "/"),
    ("mount_uuid", "00000000-0000-0000-0000-000000000099"),
    ("device", "8:1"),
    ("paths", ["/srv/a22n"]),
])
def test_mount_identity_or_covered_path_change_is_rejected(field, value):
    row = _observation()["filesystems"][1]
    row[field] = value
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_MOUNT_MISSING_OR_CHANGED"):
        changed_rows = _observation()["filesystems"]
        changed_rows[1] = row
        _verify(_bundle(first=_observation(filesystems=changed_rows)))


@pytest.mark.parametrize(("field", "value"), [
    ("available_bytes", 999),
    ("available_inodes", 99),
])
def test_each_filesystem_must_meet_both_signed_reserves(field, value):
    row = _observation()["filesystems"][1]
    row[field] = value
    rows = _observation()["filesystems"]
    rows[1] = row
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_BELOW_RESERVE"):
        _verify(_bundle(second=_observation(filesystems=rows)))


@pytest.mark.parametrize("defect", ["missing_row", "duplicate_filesystem", "negative_bytes", "boolean_inode"])
def test_partial_or_malformed_filesystem_coverage_is_rejected(defect):
    policy = _policy()
    first = _observation()
    second = _observation(observed_at="2026-12-06T11:59:30Z")
    if defect == "missing_row":
        second["filesystems"] = []
    elif defect == "duplicate_filesystem":
        policy["filesystems"].append(deepcopy(policy["filesystems"][0]))
    elif defect == "negative_bytes":
        first["filesystems"][0]["available_bytes"] = -1
    else:
        second["filesystems"][0]["available_inodes"] = True
    with pytest.raises(capacity.CapacityReceiptError):
        _verify(_bundle(policy=policy, first=first, second=second))


@pytest.mark.parametrize("missing_path", ["/", "/srv/a22n/docker"])
def test_external_inventory_must_cover_root_and_exact_docker_data_root(missing_path):
    inventory = deepcopy(EXPECTED_FILESYSTEMS)
    inventory["filesystems"] = [
        row for row in inventory["filesystems"] if missing_path not in row["paths"]
    ]
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_REQUIRED_PATH_MISSING"):
        _verify(_bundle(), expected_filesystems=inventory)


@pytest.mark.parametrize("defect", ["plan", "extra", "identity", "device", "mountpoint", "policy_omission"])
def test_independent_plan_inventory_must_match_signed_policy_exactly(defect):
    inventory = deepcopy(EXPECTED_FILESYSTEMS)
    policy = _policy()
    if defect == "plan":
        inventory["plan_sha256"] = "0" * 64
    elif defect == "extra":
        inventory["filesystems"][0]["paths"].append("/var/lib/extra")
        inventory["filesystems"][0]["paths"].sort()
    elif defect == "identity":
        inventory["filesystems"][1]["mount_uuid"] = "00000000-0000-0000-0000-000000000099"
    elif defect == "device":
        inventory["filesystems"][1]["device"] = "8:99"
    elif defect == "mountpoint":
        inventory["filesystems"][1]["mountpoint"] = "/srv"
    else:
        policy["filesystems"] = [policy["filesystems"][1]]
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_PLAN_FILESYSTEM_INVENTORY_MISMATCH"):
        _verify(_bundle(policy=policy), expected_filesystems=inventory)


@pytest.mark.parametrize("bad_path", [
    "/srv//a22n/docker", "/srv/a22n/./docker", "/srv/a22n/../docker", "/srv/a22n/docker/",
])
def test_external_inventory_rejects_noncanonical_paths(bad_path):
    inventory = deepcopy(EXPECTED_FILESYSTEMS)
    inventory["filesystems"][1]["paths"] = [bad_path]
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID"):
        _verify(_bundle(), expected_filesystems=inventory)


@pytest.mark.parametrize("bad_path", [[], {"path": "/srv/a22n/docker"}])
def test_external_inventory_rejects_non_string_path_types(bad_path):
    inventory = deepcopy(EXPECTED_FILESYSTEMS)
    inventory["filesystems"][1]["paths"] = [bad_path]
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID"):
        _verify(_bundle(), expected_filesystems=inventory)


def test_signed_policy_rejects_noncanonical_path_even_with_valid_signature():
    policy = _policy()
    policy["filesystems"][1]["paths"] = ["/srv/a22n/../docker"]
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_INVALID"):
        _verify(_bundle(policy=policy))


def test_guest_vmid_requires_exact_integer_not_integral_float():
    policy = _policy()
    policy["guest"]["vmid"] = 113.0
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_INVALID"):
        _verify(_bundle(policy=policy))


@pytest.mark.parametrize("bad_path", [[], {"path": "/srv/a22n/docker"}])
def test_signed_policy_rejects_non_string_path_types(bad_path):
    policy = _policy()
    policy["filesystems"][1]["paths"] = [bad_path]
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_INVALID"):
        _verify(_bundle(policy=policy))


@pytest.mark.parametrize("control", ["\x00", "\x1f", "\x7f", "\x85", "\x9f"])
@pytest.mark.parametrize("location", ["policy_path", "policy_mountpoint", "docker_data_root"])
def test_signed_policy_rejects_control_characters_in_paths(control, location):
    policy = _policy()
    if location == "policy_path":
        policy["filesystems"][1]["paths"] = ["/srv/a22n/" + control + "docker"]
    elif location == "policy_mountpoint":
        policy["filesystems"][1]["mountpoint"] = "/srv/" + control + "a22n"
    else:
        policy["docker"]["data_root"] = "/srv/a22n/" + control + "docker"
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_INVALID"):
        _verify(_bundle(policy=policy))


@pytest.mark.parametrize("control", ["\x00", "\x1f", "\x7f", "\x85", "\x9f"])
@pytest.mark.parametrize("location", ["inventory_path", "inventory_mountpoint"])
def test_external_inventory_rejects_control_characters_in_paths(control, location):
    inventory = deepcopy(EXPECTED_FILESYSTEMS)
    if location == "inventory_path":
        inventory["filesystems"][1]["paths"] = ["/srv/a22n/" + control + "docker"]
    else:
        inventory["filesystems"][1]["mountpoint"] = "/srv/" + control + "a22n"
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_FILESYSTEM_INVENTORY_INVALID"):
        _verify(_bundle(), expected_filesystems=inventory)


def test_json_schema_is_valid_and_runtime_rejects_control_path_it_allows_structurally():
    schema_path = Path(__file__).with_name("a22n-capacity-receipt.schema.json")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    policy = _policy()
    policy["filesystems"][1]["paths"] = ["/srv/a22n/\x00docker"]
    raw_policy = _sign(policy)
    envelope = json.loads(raw_policy)
    Draft202012Validator(schema).validate(envelope)
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_INVALID"):
        _verify(_bundle(policy=policy))


def test_overlapping_path_claims_without_a_distinct_child_mount_are_rejected():
    inventory = deepcopy(EXPECTED_FILESYSTEMS)
    inventory["filesystems"][0]["paths"].append("/srv/a22n")
    inventory["filesystems"][0]["paths"].sort()
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_PATH_OVERLAP_INVALID"):
        _verify(_bundle(), expected_filesystems=inventory)


@pytest.mark.parametrize("second_time", ["2026-12-06T11:59:00Z", "2026-12-06T12:00:01Z"])
def test_reobservation_must_be_newer_and_not_from_the_future(second_time):
    bundle = _bundle(second=_observation(observed_at=second_time))
    expected = "A22N_CAPACITY_REOBSERVATION_INVALID" if second_time.endswith("59:00Z") else "A22N_CAPACITY_RECEIPT_FROM_FUTURE"
    with pytest.raises(capacity.CapacityReceiptError, match=expected):
        _verify(bundle)


def test_policy_plan_and_observation_hash_binding_are_required():
    bundle = _bundle()
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_PLAN_FILESYSTEM_INVENTORY_MISMATCH"):
        _verify(bundle, plan_sha="0" * 64)
    wrong_plan_ref = _observation(plan_sha256="0" * 64)
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_OR_PLAN_MISMATCH"):
        _verify(_bundle(first=wrong_plan_ref))

    raw_policy, _raw_first, raw_second = _bundle()
    wrong_policy_ref = _observation(policy_sha256="0" * 64)
    with pytest.raises(capacity.CapacityReceiptError, match="A22N_CAPACITY_POLICY_OR_PLAN_MISMATCH"):
        _verify((raw_policy, _sign(wrong_policy_ref), raw_second))


def test_capacity_preflight_never_opens_executable_a22n_allowlist():
    import a22n_execution_gate as gate

    assert _verify(_bundle())["status"] == "capacity_preflight_matched_not_authorized"
    assert gate.NEWS_RU_EXECUTABLE_PLAN_STATUSES == frozenset()
    with pytest.raises(gate.ExecutionGateError, match="A22N_CANDIDATE_PLAN_NOT_EXECUTABLE"):
        gate.require_news_russian_executable_plan({"plan_status": "capacity_preflight_matched_not_authorized"})
