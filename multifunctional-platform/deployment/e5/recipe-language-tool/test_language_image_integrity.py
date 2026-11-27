"""Reject extra or replaced files even if placed next to a genuine scratch runtime."""

import hashlib
import json
import pytest
from verify import verify


def test_exact_runtime_inventory_and_file_hashes(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    jar = root / "rule.jar"
    jar.write_bytes(b"approved")
    manifest = tmp_path / "manifest"
    manifest.write_bytes(
        json.dumps(
            {
                "release": "6.6",
                "ubuntu_jre": "21.0.12.1+1-1~24.04.4",
                "files": {"rule.jar": hashlib.sha256(jar.read_bytes()).hexdigest()},
            }
        ).encode()
    )
    expected = hashlib.sha256(manifest.read_bytes()).hexdigest()
    verify(root, manifest, expected=expected)
    unexpected = root / "old_agent.py"
    unexpected.write_bytes(b"x")
    with pytest.raises(ValueError, match="EXTRA_FILE"):
        verify(root, manifest, expected=expected)
    unexpected.unlink()
    jar.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="FILE_CHANGED"):
        verify(root, manifest, expected=expected)
    jar.unlink()
    with pytest.raises(ValueError, match="MISSING_FILE"):
        verify(root, manifest, expected=expected)
    with pytest.raises(ValueError, match="MANIFEST_MISMATCH"):
        verify(root, manifest)
