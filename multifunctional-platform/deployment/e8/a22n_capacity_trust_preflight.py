"""Join owner-pinned VM113 authorization to the v3 capacity receipt ledger.

This module derives receipt trust from the signed authorization and the
owner-signed runtime binding. It records only capacity evidence replay state;
it never consumes create authorization, opens Docker, or runs an effect.
Network IDs supplied here must be freshly measured from the same held Docker
socket used by the caller's runtime probe. The values are checked against the
owner-signed v4 mapping and then against the signed receipt.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Any, Mapping

import a22n_capacity_challenge as challenge_contract
import a22n_capacity_receipt as capacity_policy
import a22n_capacity_replay as replay
import a22n_create_authorization as authorization


class CapacityTrustPreflightError(ValueError):
    """Stable fail-closed error while joining signed capacity evidence."""


def _fail(code: str) -> None:
    raise CapacityTrustPreflightError(code)


def consume_vm113_capacity_receipt_with_owner_trust(
    raw_authorization: bytes,
    raw_runtime_binding: bytes,
    raw_capacity_policy: bytes,
    raw_challenge: bytes,
    raw_receipt: bytes,
    *,
    measured_runtime_identity: dict[str, Any],
    measured_network_ids: Mapping[str, str],
    merged_compose: bytes,
    compose_cli: bytes,
    target_artifacts: Mapping[str, bytes],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Verify/consume one VM113 capacity receipt using owner-derived trust.

    Owner pins are loaded only by the existing fixed-path authorization
    verifier. The observer ID/key are obtained from the owner-signed runtime
    binding, and approved Docker network IDs from signed auth-v4. The supplied
    observations are compared to those signed claims before the durable v3
    replay ledger is touched. A successful result remains
    ``verified_not_authorized``; this function grants no permission to create
    containers or otherwise execute the plan.

    ``measured_network_ids`` must originate from a fresh, double-read of the
    held Docker socket by the existing read-only probe. This Python function
    validates the join and value, not the provenance of an arbitrary caller's
    mapping. Callers must preserve that boundary and must not treat a result as
    proof that an observation source was authenticated.
    """
    if now is not None and not isinstance(now, datetime):
        _fail("A22N_TRUST_PREFLIGHT_CLOCK_INVALID")
    instant = now if now is not None else datetime.now(timezone.utc)
    if instant.tzinfo != timezone.utc:
        _fail("A22N_TRUST_PREFLIGHT_CLOCK_INVALID")
    if not all(
        isinstance(value, bytes)
        for value in (
            raw_authorization,
            raw_runtime_binding,
            raw_capacity_policy,
            raw_challenge,
            raw_receipt,
            merged_compose,
            compose_cli,
        )
    ):
        _fail("A22N_TRUST_PREFLIGHT_BYTES_REQUIRED")
    if not isinstance(measured_runtime_identity, dict) or not isinstance(
        measured_network_ids, Mapping
    ):
        _fail("A22N_TRUST_PREFLIGHT_RUNTIME_OBSERVATION_INVALID")
    try:
        runtime_snapshot = dict(measured_runtime_identity)
        network_snapshot = dict(measured_network_ids)
        artifact_snapshot = (
            dict(target_artifacts) if isinstance(target_artifacts, Mapping) else None
        )
    except (TypeError, ValueError, RuntimeError) as exc:
        raise CapacityTrustPreflightError(
            "A22N_TRUST_PREFLIGHT_RUNTIME_OBSERVATION_INVALID"
        ) from exc
    if (
        artifact_snapshot is None
        or artifact_snapshot.keys()
        != {
            "owner_compose",
            "oci_index",
            "network_inventory",
            "mount_inventory",
        }
        or any(not isinstance(value, bytes) for value in artifact_snapshot.values())
    ):
        _fail("A22N_TRUST_PREFLIGHT_TARGET_ARTIFACTS_INVALID")

    try:
        owner_auth = authorization.verify_vm113_authorization_v4(
            raw_authorization,
            reported_networks=network_snapshot,
        )
        owner_runtime = authorization.verify_vm113_runtime_binding(
            raw_runtime_binding,
            identity=runtime_snapshot,
            merged_compose=merged_compose,
            compose_cli=compose_cli,
            target_artifacts=artifact_snapshot,
        )
        auth_envelope = authorization.parse_authorization_json(raw_authorization)
        binding_envelope = authorization.parse_authorization_json(raw_runtime_binding)
    except authorization.CreateAuthorizationError as exc:
        raise CapacityTrustPreflightError(str(exc)) from exc

    if (
        owner_auth.get("status")
        != "vm113_authorization_v4_pins_and_network_claim_matched_not_executable"
        or owner_runtime.get("status") != "vm113_runtime_binding_matched_not_authorized"
    ):
        _fail("A22N_TRUST_PREFLIGHT_OWNER_EVIDENCE_UNVERIFIED")
    auth_payload = auth_envelope.get("payload")
    binding_payload = binding_envelope.get("payload")
    trust = owner_runtime.get("capacity_trust")
    runtime = owner_runtime.get("runtime_identity")
    if (
        not isinstance(auth_payload, dict)
        or not isinstance(binding_payload, dict)
        or not isinstance(trust, dict)
        or set(trust) != {"observer_id", "key_id", "public_key"}
        or not isinstance(runtime, dict)
    ):
        _fail("A22N_TRUST_PREFLIGHT_OWNER_EVIDENCE_INVALID")

    raw_binding_sha256 = hashlib.sha256(raw_runtime_binding).hexdigest()
    bindings = auth_payload.get("bindings")
    if (
        not isinstance(bindings, dict)
        or auth_payload.get("vm113_runtime_binding_sha256") != raw_binding_sha256
        or owner_auth.get("runtime_binding_sha256") != raw_binding_sha256
        or owner_auth.get("networks") != network_snapshot
        or owner_auth.get("capacity_policy_sha256")
        != hashlib.sha256(raw_capacity_policy).hexdigest()
        or bindings.get("merged_compose_sha256") != hashlib.sha256(merged_compose).hexdigest()
        or auth_payload.get("target", {}).get("daemon_id") != runtime_snapshot.get("daemon_id")
        or auth_payload.get("target", {}).get("agent_version") != "0.15.28"
    ):
        _fail("A22N_TRUST_PREFLIGHT_AUTH_BINDING_MISMATCH")

    if (
        not isinstance(bindings, dict)
        or bindings.get("policy_sha256") != binding_payload.get("policy_sha256")
        or bindings.get("owner_lock_sha256") != binding_payload.get("owner_lock_sha256")
        or bindings.get("capacity_policy_sha256") != hashlib.sha256(raw_capacity_policy).hexdigest()
        or runtime.get("vmid") != 113
        or runtime_snapshot.get("vmid") != 113
    ):
        _fail("A22N_TRUST_PREFLIGHT_AUTH_BINDING_MISMATCH")

    capacity_trust = {
        trust["key_id"]: trust["public_key"],
    }
    try:
        policy = capacity_policy._parse_signed(
            raw_capacity_policy,
            capacity_trust,
            kind="policy",
        )
        capacity_policy._validate_policy(policy, now=instant)
    except (capacity_policy.CapacityReceiptError, ValueError, TypeError, KeyError) as exc:
        raise CapacityTrustPreflightError(str(exc)) from exc

    if (
        policy.get("observer", {}).get("observer_id") != trust.get("observer_id")
        or policy.get("plan_sha256") != bindings.get("candidate_sha256")
        or policy.get("guest")
        != {
            "vmid": runtime.get("vmid"),
            "boot_id": runtime.get("boot_id"),
        }
        or policy.get("docker")
        != {
            "daemon_id": runtime.get("daemon_id"),
            "data_root": runtime.get("docker_data_root"),
        }
    ):
        _fail("A22N_TRUST_PREFLIGHT_POLICY_RUNTIME_MISMATCH")

    try:
        inventory = authorization.parse_authorization_json(
            artifact_snapshot["mount_inventory"],
            max_bytes=256 * 1024,
        )
        challenge = challenge_contract._parse_challenge(raw_challenge, now=instant)
    except authorization.CreateAuthorizationError as exc:
        raise CapacityTrustPreflightError("A22N_TRUST_PREFLIGHT_CAPACITY_INPUT_INVALID") from exc
    except challenge_contract.CapacityChallengeError as exc:
        raise CapacityTrustPreflightError(str(exc)) from exc
    if (
        not isinstance(inventory, dict)
        or set(inventory) != {"schema", "plan_sha256", "filesystems"}
        or inventory.get("schema") != "a22n-vm113-filesystem-inventory-v1"
        or inventory.get("plan_sha256") != bindings.get("candidate_sha256")
        or not isinstance(inventory.get("filesystems"), list)
    ):
        _fail("A22N_TRUST_PREFLIGHT_MOUNT_INVENTORY_INVALID")
    policy_inventory = [
        {key: row[key] for key in ("paths", "mountpoint", "mount_uuid", "device")}
        for row in policy["filesystems"]
    ]
    if inventory["filesystems"] != policy_inventory:
        _fail("A22N_TRUST_PREFLIGHT_MOUNT_INVENTORY_MISMATCH")
    if (
        challenge.get("schema") != "a22n-capacity-challenge-v1"
        or challenge.get("vmid") != 113
        or challenge.get("policy_sha256") != bindings.get("capacity_policy_sha256")
        or challenge.get("plan_sha256") != bindings.get("candidate_sha256")
        or challenge.get("runtime_binding_sha256") != raw_binding_sha256
    ):
        _fail("A22N_TRUST_PREFLIGHT_CHALLENGE_BINDING_MISMATCH")

    expected_filesystems = policy["filesystems"]
    try:
        result = replay.consume_vm113_capacity_receipt_v3(
            raw_challenge,
            raw_receipt,
            pinned_observer_public_key=trust["public_key"],
            expected_observer_id=trust["observer_id"],
            expected_observer_key_id=trust["key_id"],
            expected_policy_sha256=bindings["capacity_policy_sha256"],
            expected_plan_sha256=bindings["candidate_sha256"],
            expected_runtime_binding_sha256=raw_binding_sha256,
            expected_guest_boot_id=runtime["boot_id"],
            expected_docker_daemon_id=runtime["daemon_id"],
            expected_docker_data_root=runtime["docker_data_root"],
            expected_docker_network_ids=owner_auth["networks"],
            expected_filesystems=expected_filesystems,
            max_receipt_age_seconds=min(
                policy["max_receipt_age_seconds"],
                challenge_contract.MAX_RECEIPT_AGE_SECONDS,
            ),
            now=instant,
        )
    except replay.CapacityReplayUnavailable as exc:
        raise CapacityTrustPreflightError(str(exc)) from exc
    except challenge_contract.CapacityChallengeError as exc:
        raise CapacityTrustPreflightError(str(exc)) from exc
    if (
        not isinstance(result, dict)
        or result.get("status")
        != "nonce_bound_capacity_receipt_v3_verified_not_authorized"
    ):
        _fail("A22N_TRUST_PREFLIGHT_REPLAY_RESULT_INVALID")
    return {
        "status": "vm113_capacity_evidence_verified_not_authorized",
        "authorization_id": owner_auth["authorization_id"],
        "runtime_binding_sha256": raw_binding_sha256,
        "network_ids": owner_auth["networks"],
        "capacity_policy_sha256": bindings["capacity_policy_sha256"],
        "replay": result,
        "execution_authorized": False,
    }
