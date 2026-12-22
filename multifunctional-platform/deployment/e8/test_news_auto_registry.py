import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import news_auto_cycle as cycle


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


class RegistryTest(unittest.TestCase):
    def test_worker_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            host = root / "sources.json"
            host.write_bytes(b'{"sources":[{"id":"rss"}]}')
            dest = "/srv/editorial/config/sources.json"
            view = root / "123/root" / dest.lstrip("/")
            view.parent.mkdir(parents=True)
            view.hardlink_to(host)
            mounts = [{"Type": "bind", "Source": str(host), "Destination": dest, "RW": False}]
            policy = SimpleNamespace(require=require, SOURCES=hashlib.sha256(host.read_bytes()).hexdigest())

            def inspect(cmd, timeout):
                prefix = "a" * 64 + " true 123 start " if ".State.Pid" in cmd[-2] else ""
                return (prefix + json.dumps(mounts)).encode()

            with (
                patch.object(cycle, "PROC", root, create=True),
                patch.object(cycle, "policy", policy, create=True),
                patch.object(cycle.subprocess, "check_output", side_effect=inspect) as docker,
            ):
                self.assertEqual(list(cycle.sources()), ["rss"])
                new = root / "replacement"
                new.write_bytes(b'{"sources":[{"id":"new"}]}')
                new.replace(host)
                policy.SOURCES = hashlib.sha256(host.read_bytes()).hexdigest()
                with self.assertRaisesRegex(RuntimeError, "REGISTRY_VIEW_CHANGED"):
                    cycle.sources()
                view.unlink()
                view.hardlink_to(host)
                self.assertEqual(list(cycle.sources()), ["new"])
                raw = inspect([".State.Pid", ""], 10)
                docker.side_effect = [raw, raw.replace(b"start", b"restart")]
                with self.assertRaisesRegex(RuntimeError, "REGISTRY_WORKER_CHANGED"):
                    cycle.sources()
