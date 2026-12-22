import sys
import gzip
import tarfile
import pytest
import volume_checkpoint as vc


def test_media_restore(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "rss").mkdir()
    (source / "rss" / "data.bin").write_bytes(bytes(range(256)) * 8192)
    original = vc.inventory(source)
    raw = tmp_path / "legacy.tar"
    packed = tmp_path / "new.media.tar"
    vc.make_archive(source, raw)
    vc.make_archive(source, packed, compress=True)
    assert gzip.decompress(packed.read_bytes()) == raw.read_bytes()
    assert packed.stat().st_size < raw.stat().st_size / 10
    for name in (raw, packed):
        dest = tmp_path / (name.name + ".out")
        dest.mkdir()
        vc.restore_archive(name, dest)
        assert vc.inventory(dest) == original
        with pytest.raises(ValueError, match="NOT_EMPTY"):
            vc.restore_archive(name, dest)


def test_compressed_rejects_escape(tmp_path):
    archive = tmp_path / "bad.tar"
    with tarfile.open(archive, "w:gz") as t:
        t.addfile(tarfile.TarInfo("../outside"))
    dest = tmp_path / "dest"
    dest.mkdir()
    with pytest.raises(ValueError, match="MEMBER_INVALID"):
        vc.restore_archive(archive, dest)
    assert not (tmp_path / "outside").exists()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux capture requires two isolated mount devices")
@pytest.mark.parametrize("component,checkpoint,compressed", [
    ("media", "news-vm113-000000000001", True),
    ("media", "news-other-000000000001", False),
    ("uploads", "news-vm113-000000000001", False),
])
def test_real_capture_adapter(tmp_path, component, checkpoint, compressed):
    import tempfile
    from pathlib import Path
    import hashlib
    import news_checkpoint_capture as capture
    assert Path(capture.__file__).parent == Path(__file__).parent
    with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
        source = Path(d)
        (source / "article").write_bytes(b"rss" * 4096)
        facts = capture._capture_file(
            capture.FileVolumeTarget(component, source, tmp_path), checkpoint
        )
        artifact = tmp_path / facts["artifact"]
        raw = artifact.read_bytes()
        assert raw.startswith(b"\x1f\x8b") == compressed
        assert hashlib.sha256(raw).hexdigest() == facts["artifact_sha256"]
        assert len(raw) == facts["byte_length"]
        dest = tmp_path / "restore"
        dest.mkdir()
        vc.restore_archive(artifact, dest)
        assert vc.inventory(source) == vc.inventory(dest)
