"""Read-only CLI for synthetic storage reports and dry-run retention plans."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

from retention_proposal import build_retention_review_proposal
from storage_governance import evaluate_storage, plan_retention


def _read_input(root: Path, name: str) -> object:
    path = root / name
    if path.parent != root or path.is_symlink() or not path.is_file():
        raise ValueError("STORAGE_INPUT_FILE_INVALID")
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("STORAGE_INPUT_TOO_LARGE")
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Produce a read-only storage report")
    parser.add_argument("--policy", default="policy.json")
    parser.add_argument("--snapshot", default="snapshot.json")
    parser.add_argument("--history", default=None)
    parser.add_argument("--retention-records", default=None)
    parser.add_argument("--retention-review", default=None,
                        help="one row snapshot/revision and C05 proof; emits a read-only, non-executable proposal")
    args = parser.parse_args(argv)
    root = Path(os.environ.get("STORAGE_GOVERNANCE_INPUT_DIR", "/run/inputs"))
    if root.is_symlink() or not root.is_dir():
        print("STORAGE_INPUT_DIRECTORY_INVALID", file=sys.stderr)
        return 2
    try:
        policy = _read_input(root, args.policy)
        snapshot = _read_input(root, args.snapshot)
        history = _read_input(root, args.history) if args.history else None
        report = evaluate_storage(snapshot, policy, history=history)
        policy_bytes = json.dumps(
            policy, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        report.update({
            "policy_id": policy["policy_id"],
            "policy_revision": policy["revision"],
            "policy_sha256": hashlib.sha256(policy_bytes).hexdigest(),
        })
        result = {"report": report}
        if args.retention_records:
            records = _read_input(root, args.retention_records)
            result["retention_plan"] = plan_retention(records, policy)
        if args.retention_review:
            if not report["retention_apply_allowed"]:
                raise ValueError("RETENTION_PROPOSAL_STORAGE_GATE_BLOCKED")
            review = _read_input(root, args.retention_review)
            if not isinstance(review, dict) or set(review) != {
                "record", "record_revision", "archive_proof",
            } or not isinstance(review["record"], dict):
                raise ValueError("RETENTION_PROPOSAL_INPUT_INVALID")
            if review["record"].get("instance_id") != report["instance_id"]:
                raise ValueError("RETENTION_PROPOSAL_INSTANCE_SCOPE_MISMATCH")
            result["retention_review_proposal"] = build_retention_review_proposal(
                policy, review["record"], review["archive_proof"],
                report,
                expected_record_revision=review["record_revision"],
            )
        json.dump(result, sys.stdout, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        sys.stdout.write("\n")
        return 0
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        code = str(exc) if str(exc).startswith(("STORAGE_", "RETENTION_")) else "STORAGE_INPUT_INVALID"
        print(code, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
