"""Issue existing VM113 checkpoint artifacts under an independently verified mandate."""

import base64
from hashlib import sha256

from storage_admission import _parse_read_only_json_bytes
from storage_checkpoint_boundary_issue import (
    _capture_evidence,
    _component_set,
    _public_key,
    _roster,
    issue_checkpoint_boundary,
)
from storage_coordinated_recovery import OwnerGenerationEvidence
from storage_governance_runtime import validate_runtime_policy
from storage_news_renewal import INSTANCE, next_checkpoint
from storage_owner_generation_issuer import (
    _normalize_request,
    commit_reserved_owner_generation_pair,
    reserve_owner_generation_pair,
)
from storage_snapshot_producer import _verify, canonical_json


_HASHED_INPUTS = {
    "policy", "request", "owner_lock", "capture", "roster", "capture_plan", "deployment",
    "source_runtime", "restored_runtime", "backup", "restore",
}


def _read(documents, name):
    value, _ = _parse_read_only_json_bytes(documents[name])
    if not isinstance(value, dict):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_DOCUMENT_INVALID")
    return value


def issue_mandated_checkpoint(
    *, documents: dict[str, bytes], approved_hashes: dict[str, str], renewal: dict,
    owner_key, verifier_key, owner_generation_signer, authority_public_key_bytes: bytes,
    authority_key_id: str, authority_public_key_sha256: str, boundary_signer,
    boundary_public_key_bytes: bytes, boundary_key_id: str, boundary_public_key_sha256: str,
    previous_renewal_sequence: int, previous_renewal_sha256: str, expected_ledger_head_sha256: str,
    sequence_floor: int, archive, verified_archive_uuid: str, now,
) -> dict:
    """Reserve and issue after an independent controller has pinned the captured bundle.

    The controller must supply exact hashes from the verified capture, not derive
    expected values from untrusted input at this call. It also owns mount UUID
    verification, revocation, cycle locking and durable output publication. On
    retry it supplies the same request ID and input bytes to the stock ledger.
    """
    if (set(documents) != _HASHED_INPUTS or set(approved_hashes) != _HASHED_INPUTS
            or any(not isinstance(value, bytes) or sha256(value).hexdigest() != approved_hashes[name]
                   for name, value in documents.items())):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_INPUT_PIN_MISMATCH")
    policy = _read(documents, "policy")
    if policy.get("schema") != "storage-policy-v4" or policy.get("owner_public_key_hex") != owner_key.public_bytes_raw().hex():
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_POLICY_INVALID")
    _verify(policy, owner_key, "vm113-news-ru-storage-policy", "STORAGE_CHECKPOINT_AUTHORITY_POLICY_INVALID")
    validate_runtime_policy(policy, now=now)
    mandate = policy["mandate"]
    rules = mandate["rules"]
    if (rules["publication_authority"] is not False or rules["archive_uuid"] != verified_archive_uuid
            or authority_key_id == boundary_key_id
            or len({owner_key.public_bytes_raw(), verifier_key.public_bytes_raw(),
                    owner_generation_signer.public_key().public_bytes_raw(),
                    boundary_signer.public_key().public_bytes_raw()}) != 4
            or sha256(owner_generation_signer.public_key().public_bytes_raw()).hexdigest()
            != authority_public_key_sha256):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_SCOPE_INVALID")
    proof = next_checkpoint(
        mandate, renewal, owner_key=owner_key, verifier_key=verifier_key, pinned_rules=rules,
        previous_sequence=previous_renewal_sequence, previous_digest=previous_renewal_sha256,
        archive=archive, backup=documents["backup"], restore=documents["restore"], now=now,
    )
    if proof["backup_due"]:
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_RENEWAL_STALE")
    request = _read(documents, "request")
    lock = _read(documents, "owner_lock")
    checkpoint_id, fence_id = lock["checkpoint_id"], lock["fence_id"]
    if (lock.get("instance_id") != INSTANCE or lock.get("profile") != "news"
            or lock.get("operation") != "new_collection" or lock.get("publication_authority") is not False
            or lock.get("expected_ledger_head_sha256") != expected_ledger_head_sha256
            or lock.get("authority_public_key_sha256") != authority_public_key_sha256
            or any(lock.get(field) != approved_hashes[name] for field, name in (
                ("policy_sha256", "policy"), ("backup_sha256", "backup"), ("restore_sha256", "restore"),
                ("capture_evidence_sha256", "capture"), ("capture_plan_sha256", "capture_plan"),
                ("deployment_sha256", "deployment"), ("source_runtime_sha256", "source_runtime"),
                ("restored_runtime_sha256", "restored_runtime"),
            ))):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_OWNER_LOCK_MISMATCH")
    components = set(mandate["components"])
    component_sha = sha256(canonical_json(sorted(components))).hexdigest()
    ordered, _ = _component_set(components, component_sha)
    roster, roster_sha = _roster(documents["roster"], approved_hashes["roster"])
    if {row["service"] for row in roster} != set(rules["expected_writers"]):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_WRITER_MISMATCH")
    _capture_evidence(
        documents["capture"], expected_sha256=approved_hashes["capture"], expected_fence_id=fence_id,
        expected_checkpoint_id=checkpoint_id, instance_id=INSTANCE, profile="news", components=ordered,
        component_sha256=component_sha, roster=roster, roster_sha256=roster_sha,
    )
    if _read(documents, "backup").get("checkpoint_id") != checkpoint_id:
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_SCOPE_INVALID")
    expected_request = {
        "schema": "storage-owner-generation-issue-request-v1",
        "authority_public_key_pem_b64": base64.b64encode(authority_public_key_bytes).decode("ascii"),
        "restore_receipt_b64": base64.b64encode(documents["restore"]).decode("ascii"),
        "authority_key_id": authority_key_id, "authority_public_key_sha256": authority_public_key_sha256,
        "expected_owner_lock_sha256": approved_hashes["owner_lock"], "expected_fence_id": fence_id,
        "expected_checkpoint_id": checkpoint_id, "expected_instance_id": INSTANCE, "expected_profile": "news",
        "expected_deployment_sha256": approved_hashes["deployment"],
        "expected_source_runtime_sha256": approved_hashes["source_runtime"],
        "expected_restored_runtime_sha256": approved_hashes["restored_runtime"],
        "sequence_floor": sequence_floor, "expected_ledger_head_sha256": expected_ledger_head_sha256,
    }
    if (set(request) != set(expected_request) | {"request_id", "source_payload", "restored_payload_template"}
            or any(request[key] != value for key, value in expected_request.items())):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_REQUEST_MISMATCH")
    issue_args = {key: value for key, value in request.items()
                  if key not in {"schema", "authority_public_key_pem_b64", "restore_receipt_b64"}}
    issue_args.update(authority_public_key_bytes=authority_public_key_bytes, restore_receipt_bytes=documents["restore"])
    _normalize_request(**issue_args)
    # Verify both provisioned capabilities before consuming a sequence.
    boundary_public = _public_key(boundary_public_key_bytes, key_id=boundary_key_id,
                                  expected_sha256=boundary_public_key_sha256)
    if boundary_signer.public_key().public_bytes_raw() != boundary_public.public_bytes_raw():
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_BOUNDARY_SIGNER_MISMATCH")
    reservation = reserve_owner_generation_pair(**issue_args)
    if reservation["status"] == "issued":
        pair_bytes = reservation["request_artifact"]
    elif reservation["status"] == "reserved":
        issued = commit_reserved_owner_generation_pair(
            request_id=request["request_id"], expected_ledger_head_sha256=reservation["ledger_head_sha256"],
            signer=owner_generation_signer,
        )
        if issued["status"] != "issued":
            raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_LEDGER_STATUS_INVALID")
        pair_bytes = issued["artifact"]
    else:
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_LEDGER_STATUS_INVALID")
    pair, _ = _parse_read_only_json_bytes(pair_bytes)
    generation = OwnerGenerationEvidence(
        source_receipt_bytes=base64.b64decode(pair["source_receipt_b64"], validate=True),
        restored_receipt_bytes=base64.b64decode(pair["restored_receipt_b64"], validate=True),
        authority_public_key_bytes=authority_public_key_bytes, authority_key_id=authority_key_id,
        authority_public_key_sha256=authority_public_key_sha256, owner_lock_sha256=approved_hashes["owner_lock"],
        deployment_sha256=approved_hashes["deployment"], source_runtime_sha256=approved_hashes["source_runtime"],
        restored_runtime_sha256=approved_hashes["restored_runtime"], sequence_floor=sequence_floor,
    )
    boundary = issue_checkpoint_boundary(
        capture_evidence_bytes=documents["capture"], expected_capture_evidence_sha256=approved_hashes["capture"],
        approved_writer_roster_bytes=documents["roster"], expected_writer_roster_sha256=approved_hashes["roster"],
        required_components=components, expected_component_set_sha256=component_sha,
        expected_instance_id=INSTANCE, expected_profile="news", expected_checkpoint_id=checkpoint_id,
        expected_fence_id=fence_id, backup_bytes=documents["backup"], expected_backup_sha256=approved_hashes["backup"],
        restore_bytes=documents["restore"], expected_restore_sha256=approved_hashes["restore"], archive=archive,
        owner_generation_evidence=generation, boundary_key_id=boundary_key_id, boundary_private_key=boundary_signer,
        boundary_public_key_bytes=boundary_public_key_bytes, expected_boundary_public_key_sha256=boundary_public_key_sha256,
        now=now,
    )
    return {**boundary, "owner_pair_bytes": pair_bytes, "renewal_sequence": proof["sequence"],
            "renewal_sha256": proof["digest"]}


def prepare_generation_request(*, pins, checkpoint_id, fence_id, authority_key_id,
                               authority_public_key_bytes, authority_public_key_sha256,
                               expected_ledger_head_sha256, sequence_floor, restore_bytes):
    """Render the offline issuer inputs deterministically from the controller's trusted pins."""
    if (set(pins) != _HASHED_INPUTS - {"request", "owner_lock"}
            or sha256(restore_bytes).hexdigest() != pins["restore"]
            or type(sequence_floor) is not int or sequence_floor < 1):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_INPUT_PIN_MISMATCH")
    import re
    if (not re.fullmatch(r"news-vm113-[a-f0-9]{12}", checkpoint_id)
            or any(not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value)
                   for value in pins.values())):
        raise ValueError("STORAGE_CHECKPOINT_AUTHORITY_SCOPE_INVALID")
    scope = dict(instance_id=INSTANCE, profile="news", checkpoint_id=checkpoint_id,
                 fence_id=fence_id, deployment_sha256=pins["deployment"])
    lock = dict(**scope, schema="news-rss-recovery-owner-lock-v1", state="candidate",
                operation="new_collection", publication_authority=False,
                source_sequence=sequence_floor, restored_sequence=sequence_floor + 1,
                authority_public_key_sha256=authority_public_key_sha256,
                expected_ledger_head_sha256=expected_ledger_head_sha256,
                capture_evidence_sha256=pins["capture"],
                **{name + "_sha256": pins[name] for name in (
                    "policy", "capture_plan", "backup", "restore", "source_runtime", "restored_runtime")})
    lock_bytes = canonical_json(lock)
    scope["owner_lock_sha256"] = sha256(lock_bytes).hexdigest()
    common = dict(**scope, schema="storage-owner-generation-receipt-v1", source_receipt_sha256=None)
    request = dict(
        request_id="vm113-news-" + checkpoint_id.removeprefix("news-vm113-") + "-ownerpair-v1",
        authority_key_id=authority_key_id, authority_public_key_sha256=authority_public_key_sha256,
        expected_ledger_head_sha256=expected_ledger_head_sha256, sequence_floor=sequence_floor,
        expected_source_runtime_sha256=pins["source_runtime"],
        expected_restored_runtime_sha256=pins["restored_runtime"],
        source_payload=dict(**common, role="source", sequence=sequence_floor,
                            runtime_sha256=pins["source_runtime"], restore_receipt_sha256=None),
        restored_payload_template=dict(**common, role="restored", sequence=sequence_floor + 1,
                                       runtime_sha256=pins["restored_runtime"], restore_receipt_sha256=pins["restore"]),
        **{"expected_" + name: value for name, value in scope.items()})
    _normalize_request(**request, authority_public_key_bytes=authority_public_key_bytes,
                       restore_receipt_bytes=restore_bytes)
    return lock_bytes, canonical_json(dict(
        **request, schema="storage-owner-generation-issue-request-v1",
        authority_public_key_pem_b64=base64.b64encode(authority_public_key_bytes).decode("ascii"),
        restore_receipt_b64=base64.b64encode(restore_bytes).decode("ascii")))
