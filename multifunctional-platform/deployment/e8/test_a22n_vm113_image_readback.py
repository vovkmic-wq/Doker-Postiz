import hashlib
import io
import json
import tarfile

import pytest

import a22n_vm113_image_readback as readback


@pytest.mark.parametrize(
    ("changed", "error"),
    [
        ("", None),
        ("store", "A22N_VM113_CLASSIC_STORE_MISMATCH"),
        ("daemon", "A22N_VM113_DAEMON_CHANGED"),
        ("missing_alias", "A22N_VM113_DOCKER_READBACK_FAILED"),
        ("target_id", "A22N_VM113_IMAGE_READBACK_MISMATCH"),
        ("layers", "A22N_VM113_IMAGE_READBACK_MISMATCH"),
    ],
)
def test_overlay2_readback_requires_exact_config_id_and_layers(tmp_path, monkeypatch, changed, error):
    diff_id = "sha256:" + "d" * 64
    expected = {"config_ids": {}, "target_descriptor_ids": {}}
    archive_path = tmp_path / "images.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        for index, role in enumerate(readback.ALIASES):
            raw = json.dumps({"rootfs": {"type": "layers", "diff_ids": [diff_id]}, "test": role}).encode()
            digest = hashlib.sha256(raw).hexdigest()
            expected["config_ids"][role] = "sha256:" + digest
            expected["target_descriptor_ids"][role] = "sha256:" + f"{index:064x}"
            member = tarfile.TarInfo(f"blobs/sha256/{digest}")
            member.size = len(raw)
            archive.addfile(member, io.BytesIO(raw))
    monkeypatch.setattr(readback, "EXPECTED", expected)
    calls = []

    def fake_archive(lock, archive):
        assert lock == tmp_path / "lock.json" and archive == archive_path
        calls.append("archive")
        return archive.stat().st_size, "a" * 64

    def fake_docker(*args):
        assert calls[0] == "archive"
        if args[0] == "info":
            calls.append("info")
            return {
                "Driver": "overlayfs" if changed == "store" else "overlay2",
                "OSType": "linux",
                "Architecture": "x86_64",
                "ID": "changed-daemon" if changed == "daemon" and calls.count("info") > 1 else "daemon",
                "DockerRootDir": "/srv/editorial-containers/docker",
            }
        assert args[:2] == ("image", "inspect")
        calls.append(args[2])
        prefix, digest = args[2].split(":")
        role = next(role for role, alias in readback.ALIASES.items() if alias == prefix)
        if changed == "missing_alias":
            raise ValueError("A22N_VM113_DOCKER_READBACK_FAILED")
        return [{
            "Id": expected["target_descriptor_ids"][role] if changed == "target_id" else "sha256:" + digest,
            "Os": "linux",
            "Architecture": "amd64",
            "RootFS": {"Type": "layers", "Layers": [] if changed == "layers" else [diff_id]},
            "RepoTags": [args[2]],
        }]

    monkeypatch.setattr(readback, "verify_archive", fake_archive)
    monkeypatch.setattr(readback, "_docker_json", fake_docker)
    if error:
        with pytest.raises(ValueError, match=error):
            readback.verify_readback(tmp_path / "lock.json", archive_path)
        return
    report = readback.verify_readback(tmp_path / "lock.json", archive_path)
    assert report["status"] == "local_images_verified_not_authorized"
    assert {role: row["image_id"] for role, row in report["roles"].items()} == expected["config_ids"]
    assert calls.count("info") == 2
