import hashlib
import io
import json
import tarfile

import pytest

from coordinated_archive_bundle import pack_checkpoint, restore_checkpoint


def digest(data):
    return hashlib.sha256(data).hexdigest()


def test_archive_roundtrip_and_existing_destination(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    payload = b"synthetic durable history"
    receipts = {
        "backup.json": json.dumps({"components": [
            {"artifact": "hub.dump", "byte_length": len(payload), "sha256": digest(payload)}
        ]}).encode(),
        "restore.json": b'{"state":"passed"}',
        "boundary.json": b'{"checkpoint_id":"fixture"}',
    }
    for name, data in {**receipts, "hub.dump": payload}.items():
        (source / name).write_bytes(data)

    def verify(path):
        assert (path / "hub.dump").read_bytes() == payload
        assert all((path / name).read_bytes() == data for name, data in receipts.items())
        return {
            "backup_receipt_sha256": digest(receipts["backup.json"]),
            "restore_receipt_sha256": digest(receipts["restore.json"]),
            "boundary_sha256": digest(receipts["boundary.json"]),
        }

    bundle, restored = tmp_path / "archive.tar", tmp_path / "restored"
    packed = pack_checkpoint(source, bundle, verify)
    assert packed["archive_sha256"] == digest(bundle.read_bytes())
    with pytest.raises(ValueError, match="STORAGE_ARCHIVE_BUNDLE_PIN_MISMATCH"):
        restore_checkpoint(bundle, "0" * 64, restored, verify)
    assert not restored.exists()
    result = restore_checkpoint(bundle, packed["archive_sha256"], restored, verify)
    assert result["member_count"] == 4
    with pytest.raises(FileExistsError):
        restore_checkpoint(bundle, packed["archive_sha256"], restored, verify)
    assert (restored / "hub.dump").read_bytes() == payload


@pytest.mark.parametrize("name", ["../hub.dump", "AUX.txt", "a.", "BACKUP.json"])
def test_refuses_unsafe_or_case_colliding_member(tmp_path, name):
    bundle = tmp_path / "archive.tar"
    with tarfile.open(bundle, mode="w") as archive:
        for item in ("backup.json", name):
            member = tarfile.TarInfo(item)
            member.size = 1
            archive.addfile(member, io.BytesIO(b"x"))

    def verify(_path):
        pytest.fail("invalid paths reached the verifier")

    target = tmp_path / "restored"
    with pytest.raises(ValueError, match="STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID"):
        restore_checkpoint(bundle, digest(bundle.read_bytes()), target, verify)
    assert not target.exists()
