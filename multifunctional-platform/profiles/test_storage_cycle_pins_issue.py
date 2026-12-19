from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from storage_cycle_pins import verify_cycle_pins
from storage_cycle_pins_issue import _DOCUMENTS, _public_fingerprint, build_cycle_pins, main
from storage_snapshot_producer import canonical_json


IMAGE = "sha256:" + "a" * 64
KEY_ID = "synthetic-pin-authority"


def _case(now: datetime | None = None):
    now = now or datetime.now(timezone.utc).replace(microsecond=0)
    signer = Ed25519PrivateKey.generate()
    public = signer.public_key()
    hashes = {name: hashlib.sha256(("synthetic " + name).encode()).hexdigest()
              for name in _DOCUMENTS}
    scope = {
        "project": "test-news", "instance_id": "test-news", "profile": "news",
        "image_digest": IMAGE, "sequence": 7,
        "issued_at": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "policy_key_id": "synthetic-policy",
    }
    approval = {
        "schema": "storage-cycle-pins-approval-v1", **scope,
        "pin_authority_key_id": KEY_ID,
        "pin_authority_public_sha256": _public_fingerprint(public),
        "documents": hashes,
    }
    return now, signer, public, hashes, scope, approval


def test_offline_pin_builder_signs_exact_approved_documents_and_verifies_roundtrip():
    now, signer, public, hashes, scope, approval = _case()
    result = build_cycle_pins(
        approval=approval, approval_sha256=hashlib.sha256(canonical_json(approval)).hexdigest(),
        document_hashes=hashes, signer=signer, trusted_public_key=public,
        key_id=KEY_ID, public_fingerprint_sha256=_public_fingerprint(public),
        **scope, now=now,
    )
    verify_cycle_pins(result, key=public, key_id=KEY_ID,
                      project=scope["project"], instance_id=scope["instance_id"],
                      profile=scope["profile"], image=scope["image_digest"], now=now)
    assert result["pins"] == hashes
    assert result["sequence"] == scope["sequence"]


@pytest.mark.parametrize("field,value,reason", [
    ("image_digest", "sha256:" + "b" * 64, "STORAGE_CYCLE_ISSUER_APPROVAL_MISMATCH"),
    ("sequence", 8, "STORAGE_CYCLE_ISSUER_APPROVAL_MISMATCH"),
    ("issued_at", "2026-12-01T10:00:00Z", "STORAGE_CYCLE_ISSUER_APPROVAL_MISMATCH"),
    ("project", "other-project", "STORAGE_CYCLE_ISSUER_APPROVAL_MISMATCH"),
])
def test_approval_scope_image_sequence_and_time_are_exact(field, value, reason):
    now, signer, public, hashes, scope, approval = _case()
    changed = {**scope, field: value}
    with pytest.raises(ValueError, match=reason):
        build_cycle_pins(
            approval=approval, approval_sha256="d" * 64, document_hashes=hashes,
            signer=signer, trusted_public_key=public, key_id=KEY_ID,
            public_fingerprint_sha256=_public_fingerprint(public), **changed, now=now,
        )


def test_approval_rejects_document_digest_key_id_fingerprint_and_expiry_mismatch():
    now, signer, public, hashes, scope, approval = _case()
    changed_hashes = {**hashes, "backup": "0" * 64}
    with pytest.raises(ValueError, match="STORAGE_CYCLE_ISSUER_APPROVAL_MISMATCH"):
        build_cycle_pins(
            approval=approval, approval_sha256="d" * 64, document_hashes=changed_hashes,
            signer=signer, trusted_public_key=public, key_id=KEY_ID,
            public_fingerprint_sha256=_public_fingerprint(public), **scope, now=now,
        )
    for key_id, fingerprint in (("other-key", _public_fingerprint(public)),
                                (KEY_ID, "0" * 64)):
        with pytest.raises(ValueError, match="STORAGE_CYCLE_ISSUER_APPROVAL_MISMATCH"):
            build_cycle_pins(
                approval=approval, approval_sha256="d" * 64, document_hashes=hashes,
                signer=signer, trusted_public_key=public, key_id=key_id,
                public_fingerprint_sha256=fingerprint, **scope, now=now,
            )
    expired = {**scope, "expires_at": (now - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")}
    expired_approval = {**approval, "expires_at": expired["expires_at"]}
    with pytest.raises(ValueError, match="STORAGE_CYCLE_ISSUER_TIME_INVALID"):
        build_cycle_pins(
            approval=expired_approval, approval_sha256="d" * 64, document_hashes=hashes,
            signer=signer, trusted_public_key=public, key_id=KEY_ID,
            public_fingerprint_sha256=_public_fingerprint(public), **expired, now=now,
        )


def _write(path: Path, payload: bytes, mode: int = 0o600):
    path.write_bytes(payload)
    if os.name == "posix":
        path.chmod(mode)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="CLI requires Linux no-follow directory-relative writes")
def test_cli_checks_trusted_key_and_exact_approval_before_atomic_output(tmp_path, capsys, monkeypatch):
    now, signer, public, hashes, scope, approval = _case()
    roots = {name: tmp_path / name for name in ("documents", "approval", "keys", "trust", "output")}
    for path in roots.values():
        path.mkdir(mode=0o700)
        path.chmod(0o700)
    for name in _DOCUMENTS:
        value = {"document": name}
        if name == "policy":
            value["signature"] = {
                "algorithm": "Ed25519", "key_id": scope["policy_key_id"],
                "value": base64.b64encode(b"s" * 64).decode("ascii"),
            }
        raw = canonical_json(value) + b"\n"
        _write(roots["documents"] / f"{name}.json", raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()
    approval["documents"] = hashes
    approval_raw = canonical_json(approval) + b"\n"
    _write(roots["approval"] / "approved.json", approval_raw)
    _write(roots["trust"] / "pins.pub.pem", public.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ), 0o644)
    _write(roots["keys"] / "pins.key.pem", signer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    arguments = [
        "--documents-dir", str(roots["documents"]),
        "--approval-file", str(roots["approval"] / "approved.json"),
        "--approval-sha256", hashlib.sha256(approval_raw).hexdigest(),
        "--private-key", str(roots["keys"] / "pins.key.pem"),
        "--trust-dir", str(roots["trust"]), "--key-id", KEY_ID,
        "--public-fingerprint-sha256", _public_fingerprint(public),
        "--output-dir", str(roots["output"]),
        "--project", scope["project"], "--instance", scope["instance_id"],
        "--profile", scope["profile"], "--image", scope["image_digest"],
        "--sequence", str(scope["sequence"]), "--issued-at", scope["issued_at"],
        "--expires-at", scope["expires_at"], "--policy-key-id", scope["policy_key_id"],
    ]
    assert main(arguments) == 0
    emitted = json.loads((roots["output"] / "cycle-pins.json").read_text(encoding="utf-8"))
    verify_cycle_pins(emitted, key=public, key_id=KEY_ID, project=scope["project"],
                      instance_id=scope["instance_id"], profile=scope["profile"],
                      image=scope["image_digest"], now=datetime.now(timezone.utc))
    assert json.loads(capsys.readouterr().out)["state"] == "issued"
    before = (roots["output"] / "cycle-pins.json").read_bytes()
    assert main(arguments) == 2
    assert (roots["output"] / "cycle-pins.json").read_bytes() == before

    roots["output"] = tmp_path / "output-untrusted"
    roots["output"].mkdir(mode=0o700)
    roots["output"].chmod(0o700)
    wrong_fingerprint = arguments.copy()
    fingerprint_index = wrong_fingerprint.index("--public-fingerprint-sha256") + 1
    wrong_fingerprint[fingerprint_index] = "0" * 64
    output_index = wrong_fingerprint.index("--output-dir") + 1
    wrong_fingerprint[output_index] = str(roots["output"])
    assert main(wrong_fingerprint) == 2
    assert not (roots["output"] / "cycle-pins.json").exists()

    raced_output = tmp_path / "output-race"
    raced_output.mkdir(mode=0o700)
    raced_output.chmod(0o700)
    race_args = arguments.copy()
    output_index = race_args.index("--output-dir") + 1
    race_args[output_index] = str(raced_output)
    original_link = os.link

    def replace_output_after_link(*args, **kwargs):
        original_link(*args, **kwargs)
        moved = tmp_path / "output-race-moved"
        raced_output.rename(moved)
        raced_output.mkdir(mode=0o700)
        raced_output.chmod(0o700)

    monkeypatch.setattr(os, "link", replace_output_after_link)
    assert main(race_args) == 2
    assert not (raced_output / "cycle-pins.json").exists()
    assert (tmp_path / "output-race-moved" / "cycle-pins.json").is_file()
