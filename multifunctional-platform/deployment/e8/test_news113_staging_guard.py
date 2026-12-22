"""Exercise the same standalone guard that runs inside the RSS container."""

import contextlib
import io
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import Mock, patch


class StagingTest(unittest.TestCase):
    def run_guard(self, *, code="CLASS_BUDGET_EXCEEDED", ready=True, retention=True,
                  scope="news.editorial-state", extra=False, snapshot="k"):
        admission = Mock()
        admission.snapshot_admission_lock.return_value = contextlib.nullcontext()
        admission.check_storage_admission.return_value = {
            "allowed": code == "ALLOWED", "reason_code": "STORAGE_ADMISSION_" + code,
            "policy_sha256": "h", "snapshot_sha256": snapshot,
        }
        admission._read_only_json.side_effect = [({}, "h"), ({}, "k")]
        admission._published_snapshot_ready_sha256.return_value = ready
        runtime = Mock()
        runtime.evaluate_runtime_storage.return_value = {
            "retention_apply_allowed": retention,
            "gates": {"retention_apply": "requires_concrete_archive_package"},
            "issues": [{"code": "HOT_DATA_CLASS_BUDGET_EXCEEDED", "scope": scope}]
            + ([{"code": "OTHER"}] if extra else []),
        }
        out = io.StringIO()
        with patch.dict(sys.modules, storage_admission=admission, storage_governance_runtime=runtime), \
                patch.dict("os.environ", EDITORIAL_STORAGE_ADMISSION_MODE="required"), \
                contextlib.redirect_stdout(out):
            runpy.run_path(str(Path(__file__).with_name("news113_staging_guard.py")))
        return out.getvalue().strip()

    def test_allowed_and_exact_quota(self):
        for code in ("ALLOWED", "CLASS_BUDGET_EXCEEDED"):
            self.assertEqual(self.run_guard(code=code), "C05_STAGING_ONLY")

    def test_other_blockers(self):
        for options in [dict(scope="other"), dict(extra=True), dict(retention=False),
                        dict(code="SAMPLE_STALE"), dict(code="POLICY_EXPIRED")]:
            with self.subTest(options=options), self.assertRaises(RuntimeError):
                self.run_guard(**options)

    def test_missing_ready_or_changed_snapshot(self):
        for options in [dict(ready=False), dict(snapshot="changed")]:
            with self.subTest(options=options), self.assertRaises(AssertionError):
                self.run_guard(**options)
