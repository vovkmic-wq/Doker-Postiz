"""The completed checkpoint authorizes one exact Postiz uploads volume."""
import hashlib
import json

import pytest

import e3_upload_volume_checkpoint as check


def test_mount_requires_authentic_completed_receipt_and_exact_current_volume(tmp_path, monkeypatch):
    name = "e8-uploadrestore-news-12345678"
    source = "e3ui-news-postiz-uploads"
    reservation = "a" * 32
    inventory = [{"path": "logo.png", "sha256": "b" * 64}]
    report = {"schema": "e8-e3-upload-volumes-checkpoint/v1", "runtime_image_id": check.IMAGE_ID,
              "reservation": reservation, "restore_volumes_attached_to_running_profiles": False,
              "profiles": {p: {} for p in check.PROFILES}}
    report["profiles"]["news"] = {"source_volume": source, "restore_volume": name,
                                  "mode_size_hash_and_scope_match": True, "inventory": inventory}
    receipt = tmp_path / "receipt.json"
    labels = {"org.maxpostiz.e3.instance": "e3-news", "org.maxpostiz.e8.source-volume": source,
              "org.maxpostiz.e8.restore-state": "candidate", "org.maxpostiz.e8.reservation": reservation}
    monkeypatch.setattr(check, "inspect_volume", lambda n: {"Name": n, "Labels": labels})
    monkeypatch.setattr(check, "inventory", lambda n: inventory)

    def save():
        raw = json.dumps(report).encode()
        receipt.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    with pytest.raises(FileNotFoundError):
        check.verified_volume(tmp_path, "news", "0" * 64)
    digest = save()
    assert check.verified_volume(tmp_path, "news", digest) == name
    with pytest.raises(ValueError, match="RECEIPT_CHANGED"):
        check.verified_volume(tmp_path, "news", "0" * 64)
    labels["org.maxpostiz.e8.reservation"] = "c" * 32
    with pytest.raises(ValueError, match="RESERVATION_MISMATCH"):
        check.verified_volume(tmp_path, "news", digest)
    labels["org.maxpostiz.e8.restore-state"] = "verified"
    del report["reservation"]
    digest = save()
    assert check.verified_volume(tmp_path, "news", digest) == name
    monkeypatch.setattr(check, "inventory", lambda n: [])
    with pytest.raises(ValueError, match="VOLUME_MISMATCH"):
        check.verified_volume(tmp_path, "news", digest)
