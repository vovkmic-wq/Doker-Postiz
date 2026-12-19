from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_checkpoint_boundary_issue as issuer
from storage_coordinated_recovery import OwnerGenerationEvidence
from storage_snapshot_producer import _verify, canonical_json
from test_storage_owner_generation import _case as owner_case, _receipt as owner_receipt


NOW = datetime(2026, 12, 8, 10, 5, tzinfo=timezone.utc)
OPENED = "2026-12-08T10:00:01Z"
CLOSED = "2026-12-08T10:00:59Z"


def _pem(public):
    return public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def _inputs(tmp_path: Path):
    owner_private, owner_public, owner_pem, _, _, _, pins = owner_case()
    boundary_private = Ed25519PrivateKey.generate()
    roster = [{
        "project": "news-stack", "service": "editorial", "container_id": "a" * 64,
        "image_id": "sha256:" + "b" * 64, "network_mode": "news_internal",
    }]
    components = ["database", "uploads"]
    captures = []
    quiescence = []
    starts = [OPENED, "2026-12-08T10:00:31Z"]
    finishes = ["2026-12-08T10:00:30Z", CLOSED]
    for component, started, finished in zip(components, starts, finishes, strict=True):
        native = {"component_id": component, "fixture_sha256": hashlib.sha256(component.encode()).hexdigest()}
        native_bytes = canonical_json(native)
        captures.append({
            "component_id": component, "started_at": started, "finished_at": finished,
            "facts": {"facts": native, "facts_sha256": hashlib.sha256(native_bytes).hexdigest()},
        })
        quiescence.extend((
            {"component_id": component, "phase": "before", "checked_at": started},
            {"component_id": component, "phase": "after", "checked_at": finished},
        ))
    component_sha = hashlib.sha256(json.dumps(components, separators=(",", ":")).encode()).hexdigest()
    evidence = {
        "schema": "storage-checkpoint-capture-evidence-v2", "state": "captured_unsigned",
        "capture_authorization": "caller_supplied_unverified", "instance_id": "vm113", "profile": "news",
        "checkpoint_id": pins["expected_checkpoint_id"], "fence_id": pins["expected_fence_id"],
        "approved_component_ids": components, "approved_component_set_sha256": component_sha,
        "writer_roster": roster, "capture_interval": {"opened_at": OPENED, "closed_at": CLOSED},
        "captures": captures, "quiescence_checks": quiescence,
        "boundary_signature": "absent", "owner_generation_evidence": "absent",
    }
    evidence_bytes = canonical_json(evidence)
    roster_bytes = canonical_json(roster)
    archive = tmp_path / "archive"
    archive.mkdir()
    backup_rows = []
    restore_rows = []
    for component in components:
        raw = f"fixture-{component}".encode()
        artifact = f"{component}.dump"
        (archive / artifact).write_bytes(raw)
        fingerprint = hashlib.sha256(raw).hexdigest()
        backup_rows.append({
            "component_id": component, "artifact": artifact, "byte_length": len(raw),
            "sha256": fingerprint, "source_fingerprint_sha256": fingerprint,
        })
        restore_rows.append({"component_id": component, "restored_fingerprint_sha256": fingerprint})
    backup = {
        "schema": "storage-backup-receipt-v1", "instance_id": "vm113", "profile": "news",
        "checkpoint_id": pins["expected_checkpoint_id"], "verified_at": "2026-12-08T10:02:00Z",
        "state": "verified", "components": backup_rows,
    }
    backup_bytes = canonical_json(backup)
    backup_sha = hashlib.sha256(backup_bytes).hexdigest()
    restore = {
        "schema": "storage-restore-receipt-v1", "instance_id": "vm113", "profile": "news",
        "checkpoint_id": pins["expected_checkpoint_id"], "verified_at": "2026-12-08T10:03:00Z",
        "state": "passed", "isolated": True, "paused": True,
        "backup_receipt_sha256": backup_sha, "components": restore_rows,
    }
    restore_bytes = canonical_json(restore)
    restore_sha = hashlib.sha256(restore_bytes).hexdigest()
    source = owner_receipt(owner_private, role="source", sequence=7)
    source_sha = hashlib.sha256(source).hexdigest()
    restored = owner_receipt(
        owner_private, role="restored", sequence=8, source_hash=source_sha, restore_hash=restore_sha,
    )
    owner_evidence = OwnerGenerationEvidence(
        source_receipt_bytes=source, restored_receipt_bytes=restored,
        authority_public_key_bytes=owner_pem, authority_key_id=pins["authority_key_id"],
        authority_public_key_sha256=hashlib.sha256(owner_public.public_bytes_raw()).hexdigest(),
        owner_lock_sha256=pins["expected_owner_lock_sha256"],
        deployment_sha256=pins["expected_deployment_sha256"],
        source_runtime_sha256=pins["expected_source_runtime_sha256"],
        restored_runtime_sha256=pins["expected_restored_runtime_sha256"],
        sequence_floor=pins["sequence_floor"],
    )
    kwargs = {
        "capture_evidence_bytes": evidence_bytes,
        "expected_capture_evidence_sha256": hashlib.sha256(evidence_bytes).hexdigest(),
        "approved_writer_roster_bytes": roster_bytes,
        "expected_writer_roster_sha256": hashlib.sha256(roster_bytes).hexdigest(),
        "required_components": set(components), "expected_component_set_sha256": component_sha,
        "expected_instance_id": "vm113", "expected_profile": "news",
        "expected_checkpoint_id": pins["expected_checkpoint_id"], "expected_fence_id": pins["expected_fence_id"],
        "backup_bytes": backup_bytes, "expected_backup_sha256": backup_sha,
        "restore_bytes": restore_bytes, "expected_restore_sha256": hashlib.sha256(restore_bytes).hexdigest(),
        "archive": archive, "owner_generation_evidence": owner_evidence,
        "boundary_key_id": "checkpoint-boundary-authority",
        "boundary_private_key": boundary_private, "boundary_public_key_bytes": _pem(boundary_private.public_key()),
        "expected_boundary_public_key_sha256": hashlib.sha256(boundary_private.public_key().public_bytes_raw()).hexdigest(),
        "now": NOW,
    }
    return kwargs, evidence, roster, boundary_private, owner_private


def test_issues_signed_boundary_and_lineage_companion_only_after_verifiers(monkeypatch, tmp_path):
    kwargs, evidence, roster, boundary_private, _ = _inputs(tmp_path)
    calls = []

    def observe_recovery(**params):
        calls.append(params)
        return {"backup_receipt_sha256": params["backup_pin"],
                "restore_receipt_sha256": params["restore_pin"]}

    def observe_boundary(**params):
        boundary = json.loads(params["boundary_bytes"])
        assert boundary["schema"] == "storage-checkpoint-boundary-v1"
        return {"backup_receipt_sha256": kwargs["expected_backup_sha256"],
                "restore_receipt_sha256": kwargs["expected_restore_sha256"],
                "boundary_sha256": hashlib.sha256(params["boundary_bytes"]).hexdigest()}

    monkeypatch.setattr(issuer, "verify_storage_recovery", observe_recovery)
    monkeypatch.setattr(issuer, "verify_coordinated_recovery", observe_boundary)
    result = issuer.issue_checkpoint_boundary(**kwargs)
    assert len(calls) == 1
    assert calls[0]["required_components"] == {"database", "uploads"}
    assert calls[0]["backup_pin"] == kwargs["expected_backup_sha256"]
    assert result["verification"] == {
        "status": "verified_not_authorized", "runtime_admission": "not_performed",
        "external_writer_exclusion": "not_proven",
    }
    _verify(result["boundary"], boundary_private.public_key(), kwargs["boundary_key_id"], "BAD_BOUNDARY_SIGNATURE")
    _verify(result["issuance"], boundary_private.public_key(), kwargs["boundary_key_id"], "BAD_ISSUANCE_SIGNATURE")
    assert result["boundary"]["writers"] == ["editorial"]
    assert result["issuance"]["capture_evidence_sha256"] == kwargs["expected_capture_evidence_sha256"]
    assert result["issuance"]["writer_roster_sha256"] == kwargs["expected_writer_roster_sha256"]
    assert result["issuance"]["boundary_sha256"] == hashlib.sha256(result["boundary_bytes"]).hexdigest()
    assert result["issuance"]["external_writer_exclusion"] == "not_proven"


@pytest.mark.parametrize("mutation,code", [
    ("capture_pin", "STORAGE_CHECKPOINT_ISSUER_CAPTURE_PIN_MISMATCH"),
    ("roster_pin", "STORAGE_CHECKPOINT_ISSUER_ROSTER_INVALID"),
    ("fence", "STORAGE_CHECKPOINT_ISSUER_CAPTURE_SCOPE_MISMATCH"),
    ("quiescence", "STORAGE_CHECKPOINT_ISSUER_QUIESCENCE_MISMATCH"),
    ("component", "STORAGE_CHECKPOINT_ISSUER_COMPONENT_PIN_MISMATCH"),
    ("owner_key", "STORAGE_CHECKPOINT_ISSUER_OWNER_KEY_NOT_INDEPENDENT"),
])
def test_rejects_unpinned_or_mismatched_evidence_before_signing(monkeypatch, tmp_path, mutation, code):
    kwargs, evidence, roster, boundary_private, _ = _inputs(tmp_path)
    if mutation == "capture_pin":
        kwargs["expected_capture_evidence_sha256"] = "0" * 64
    elif mutation == "roster_pin":
        kwargs["approved_writer_roster_bytes"] = b"[]"
    elif mutation == "fence":
        kwargs["expected_fence_id"] = "other-fence"
    elif mutation == "quiescence":
        changed = deepcopy(evidence)
        changed["quiescence_checks"][0]["checked_at"] = "2026-12-08T10:00:02Z"
        kwargs["capture_evidence_bytes"] = canonical_json(changed)
        kwargs["expected_capture_evidence_sha256"] = hashlib.sha256(kwargs["capture_evidence_bytes"]).hexdigest()
    elif mutation == "component":
        kwargs["expected_component_set_sha256"] = "0" * 64
    else:
        from dataclasses import replace

        kwargs["owner_generation_evidence"] = replace(
            kwargs["owner_generation_evidence"],
            authority_key_id=kwargs["boundary_key_id"],
            authority_public_key_sha256=kwargs["expected_boundary_public_key_sha256"],
        )
    signed = []
    monkeypatch.setattr(issuer, "_sign", lambda *a, **k: signed.append(True))
    with pytest.raises(ValueError, match=code):
        issuer.issue_checkpoint_boundary(**kwargs)
    assert signed == []


def test_recovery_failure_prevents_boundary_signature(monkeypatch, tmp_path):
    kwargs, *_ = _inputs(tmp_path)
    signed = []
    monkeypatch.setattr(issuer, "verify_storage_recovery",
                        lambda **_params: (_ for _ in ()).throw(ValueError("STORAGE_RECOVERY_ARTIFACT_MISMATCH")))
    monkeypatch.setattr(issuer, "_sign", lambda *a, **k: signed.append(True))
    with pytest.raises(ValueError, match="STORAGE_RECOVERY_ARTIFACT_MISMATCH"):
        issuer.issue_checkpoint_boundary(**kwargs)
    assert signed == []


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="actual archived restore verification requires POSIX directory descriptors")
def test_uses_real_backup_restore_and_owner_generation_verifiers(tmp_path):
    kwargs, _, _, boundary_private, owner_private = _inputs(tmp_path)
    result = issuer.issue_checkpoint_boundary(**kwargs)
    assert result["boundary"]["source_owner_generation"] != result["boundary"]["restored_owner_generation"]
    assert result["issuance"]["source_sequence"] < result["issuance"]["restored_sequence"]
    assert owner_private.public_key().public_bytes_raw() != boundary_private.public_key().public_bytes_raw()
