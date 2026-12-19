import hashlib
import io
import json
import tarfile

import pytest

from coordinated_archive_bundle import pack_checkpoint, restore_checkpoint


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize("artifact", ["hub.dump", "h" * 123 + ".dump"])
def test_archive_roundtrip_and_existing_destination(tmp_path, artifact):
    source = tmp_path / "source"
    source.mkdir()
    payload = b"synthetic durable history"
    receipts = {
        "backup.json": json.dumps({"components": [
            {"artifact": artifact, "byte_length": len(payload), "sha256": digest(payload)}
        ]}).encode(),
        "restore.json": b'{"state":"passed"}',
        "boundary.json": b'{"checkpoint_id":"fixture"}',
    }
    for name, data in {**receipts, artifact: payload}.items():
        (source / name).write_bytes(data)

    def verify(path):
        assert (path / artifact).read_bytes() == payload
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
    assert (restored / artifact).read_bytes() == payload

    oversized = tmp_path / "exceeds-cap.tar"
    payload = b"q" * 9500
    (source / artifact).write_bytes(payload)
    receipts["backup.json"] = json.dumps({"components": [
        {"artifact": artifact, "byte_length": len(payload), "sha256": digest(payload)}
    ]}).encode()
    (source / "backup.json").write_bytes(receipts["backup.json"])
    with pytest.raises(ValueError, match="STORAGE_ARCHIVE_BUNDLE_TOO_LARGE"):
        pack_checkpoint(source, oversized, verify, max_archive_bytes=tarfile.RECORDSIZE)
    assert not oversized.exists()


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


def test_refuses_oversized_extended_header_before_parsing(tmp_path):
    bundle = tmp_path / "archive.tar"
    with tarfile.open(bundle, mode="w") as archive:
        member = tarfile.TarInfo("pax-fixture")
        member.type = tarfile.XHDTYPE
        member.size = 4097
        archive.addfile(member, io.BytesIO(b"x" * member.size))
    with pytest.raises(ValueError, match="STORAGE_ARCHIVE_BUNDLE_MEMBER_INVALID"):
        restore_checkpoint(bundle, digest(bundle.read_bytes()), tmp_path / "out",
                           lambda _: pytest.fail("invalid metadata reached the verifier"))
    assert not (tmp_path / "out").exists()
