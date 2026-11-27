from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from verify_reuse_source_matrix import verify_matrix


def digest(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


class ReuseSourceMatrixTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "release"
        self.root.mkdir()
        subprocess.run(["git", "init", str(self.root)], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(self.root), "config", "user.email", "test@example.invalid"],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(self.root), "config", "user.name", "Test"],
            check=True,
            capture_output=True,
        )
        (self.root / "adapter.py").write_bytes(b"final adapter\n")
        subprocess.run(["git", "-C", str(self.root), "add", "adapter.py"], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "commit", "-m", "release"],
            check=True,
            capture_output=True,
        )
        self.bundle = Path(self.temp.name) / "source.zip"
        with zipfile.ZipFile(self.bundle, "w") as archive:
            archive.writestr("pyproject.toml", '[project]\nversion = "0.15.28"\n')
            archive.writestr("src/max_postiz_agent/example.py", b"pinned package\n")
        self.bundle_sha = hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        self.old = digest(b"historical adapter\n")
        self.current = digest(b"final adapter\n")
        self.manifest = Path(self.temp.name) / "reuse-manifest.json"
        self.write_manifest(
            overrides={
                "adapter.py": {"origin": "release_checkout", "sha256": self.current}
            }
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_manifest(self, *, overrides: dict[str, object]) -> None:
        head = subprocess.check_output(
            ["git", "-C", str(self.root), "rev-parse", "HEAD"], text=True
        ).strip()
        document = {
            "components": [{"source": {"adapter.py": self.old}}],
            "current_source_matrix": {
                "release_git_head": head,
                "package_version": "0.15.28",
                "source_bundle_sha256": self.bundle_sha,
                "final_overrides": overrides,
                "historical_evidence_paths": [],
                "metadata_keys": [],
                "path_aliases": {},
            },
        }
        self.manifest.write_text(json.dumps(document), encoding="utf-8")

    def verify(self, *, require_clean: bool = True) -> dict[str, object]:
        return verify_matrix(
            self.manifest, self.root, self.bundle, require_clean=require_clean
        )

    def test_historical_hash_is_retained_and_final_override_is_checked(self) -> None:
        result = self.verify()
        self.assertEqual(self.old, json.loads(self.manifest.read_text())["components"][0]["source"]["adapter.py"])
        self.assertEqual(1, result["overrides"])
        self.assertEqual(1, result["checked"]["release_checkout"])

    def test_unrecorded_final_change_fails_closed(self) -> None:
        (self.root / "adapter.py").write_bytes(b"tampered\n")
        with self.assertRaisesRegex(ValueError, "final source hash mismatch"):
            self.verify(require_clean=False)

    def test_conflicting_historical_hashes_need_override(self) -> None:
        document = json.loads(self.manifest.read_text(encoding="utf-8"))
        document["components"].append({"source": {"adapter.py": digest(b"another historical version\n")}})
        document["current_source_matrix"]["final_overrides"] = {}
        self.manifest.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflicting historical source requires final override"):
            self.verify()

    def test_source_bundle_hash_is_pinned(self) -> None:
        self.bundle.write_bytes(self.bundle.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "source bundle SHA-256"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
