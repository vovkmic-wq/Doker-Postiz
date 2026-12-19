"""Synthetic-only tests for monotonic external anchor reconciliation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from external_monotonic_anchor import (
    AnchorProtocolError,
    PersistentSQLiteAnchor,
    SyntheticAnchorLedger,
    SyntheticMonotonicAnchor,
)


def _ledger(tmp_path, name="local.sqlite3", anchor=None):
    return SyntheticAnchorLedger(tmp_path / name, anchor or SyntheticMonotonicAnchor())


def test_same_request_replay_is_idempotent_and_payload_change_fails(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    assert ledger.append("r1", {"receipt": 1}) == 1
    assert ledger.append("r1", {"receipt": 1}) == 1
    with pytest.raises(AnchorProtocolError, match="REQUEST_REUSED"):
        ledger.append("r1", {"receipt": 2})
    assert ledger.reconcile("r1").status == "finalized"


def test_same_payload_can_be_a_distinct_request_event(tmp_path):
    ledger = _ledger(tmp_path)
    assert ledger.append("r1", {"receipt": 1}) == 1
    assert ledger.append("r2", {"receipt": 1}) == 2
    assert ledger.reconcile().status == "consistent"


def test_lost_ack_before_finalize_is_read_only_then_resumes_without_duplicate(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    with pytest.raises(TimeoutError):
        ledger.append("lost-before", {"receipt": 1}, fault="after_local_commit")
    before = anchor.read()
    assert ledger.reconcile("lost-before").status == "pending_finalize"
    assert anchor.read() == before  # reconcile performed no mutation
    assert ledger.append("lost-before", {"receipt": 1}) == 1
    assert ledger.reconcile("lost-before").status == "finalized"
    assert len(ledger._local_events()) == 1


def test_reserved_but_not_durable_event_is_not_replayed_as_new_request(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    with pytest.raises(TimeoutError):
        ledger.append("reserved", {"receipt": 1}, fault="after_reserve")
    assert ledger.reconcile("reserved").status == "pending_without_local_event"
    with pytest.raises(AnchorProtocolError, match="CAS_CONFLICT"):
        ledger.append("other", {"receipt": 2})
    assert ledger.append("reserved", {"receipt": 1}) == 1


def test_lost_finalize_ack_is_resolved_by_request_id(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    anchor.fail_next_finalize_ack = True
    with pytest.raises(TimeoutError):
        ledger.append("lost-after", {"receipt": 1})
    assert ledger.reconcile("lost-after").status == "finalized"
    assert ledger.append("lost-after", {"receipt": 1}) == 1
    assert len(ledger._local_events()) == 1


def test_old_sqlite_snapshot_below_anchor_fails_closed(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    ledger.append("r1", {"receipt": 1})
    snapshot = tmp_path / "snapshot.sqlite3"
    shutil.copyfile(ledger.path, snapshot)
    ledger.append("r2", {"receipt": 2})
    restored = SyntheticAnchorLedger(snapshot, anchor)
    with pytest.raises(AnchorProtocolError, match="LOCAL_BELOW_EXTERNAL_HEAD"):
        restored.reconcile()


def test_local_gap_and_local_ahead_of_anchor_fail_closed(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    ledger.append("r1", {"receipt": 1})
    ledger.append("r2", {"receipt": 2})
    with sqlite3.connect(ledger.path) as db:
        db.execute("DELETE FROM receipt_events WHERE sequence=1")
    with pytest.raises(AnchorProtocolError, match="LOCAL_GAP"):
        ledger.reconcile()

    other_anchor = SyntheticMonotonicAnchor()
    ahead = _ledger(tmp_path, "ahead.sqlite3", other_anchor)
    digest = "a" * 64
    chain = ahead._chain_digest(1, "r1", digest, "0" * 64)
    with sqlite3.connect(ahead.path) as db:
        db.execute(
            "INSERT INTO receipt_events(sequence,request_id,event_sha256,previous_chain_sha256,"
            "chain_sha256) VALUES(1,'r1',?,?,?)",
            (digest, "0" * 64, chain),
        )
    with pytest.raises(AnchorProtocolError, match="LOCAL_AHEAD_OF_EXTERNAL_HEAD"):
        ahead.reconcile()


def test_concurrent_compare_and_swap_allows_only_one_reservation(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    left = _ledger(tmp_path, "left.sqlite3", anchor)
    right = _ledger(tmp_path, "right.sqlite3", anchor)

    def append(ledger, request):
        try:
            return ledger.append(request, {"request": request})
        except AnchorProtocolError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: append(*pair), [(left, "left"), (right, "right")]))
    assert sum(value == 1 for value in outcomes) == 1
    assert "E8_ANCHOR_CAS_CONFLICT" in outcomes


def test_anchor_unavailable_and_local_corruption_fail_closed(tmp_path, monkeypatch):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    monkeypatch.setattr(anchor, "read", lambda: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(AnchorProtocolError, match="ANCHOR_UNAVAILABLE"):
        ledger.reconcile()
    monkeypatch.undo()
    anchor._head = (1, None, "corrupt")
    with pytest.raises(AnchorProtocolError, match="ANCHOR_CORRUPT"):
        ledger.reconcile()
    anchor._head = (True, "r1", "a" * 64)
    with pytest.raises(AnchorProtocolError, match="ANCHOR_CORRUPT"):
        ledger.reconcile()
    anchor._head = (0, None, None)
    ledger.path.write_bytes(b"not sqlite")
    with pytest.raises(AnchorProtocolError, match="LOCAL_CORRUPT"):
        ledger.reconcile()


def test_tampering_with_intermediate_event_breaks_chain_even_if_head_row_remains(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    ledger.append("r1", {"receipt": 1})
    ledger.append("r2", {"receipt": 2})
    with sqlite3.connect(ledger.path) as db:
        db.execute("UPDATE receipt_events SET event_sha256=? WHERE sequence=1", ("f" * 64,))
    with pytest.raises(AnchorProtocolError, match="LOCAL_CHAIN_INVALID"):
        ledger.reconcile()


def test_pending_request_id_lookup_does_not_finalize(tmp_path):
    anchor = SyntheticMonotonicAnchor()
    ledger = _ledger(tmp_path, anchor=anchor)
    with pytest.raises(TimeoutError):
        ledger.append("pending", {"receipt": 1}, fault="after_reserve")
    assert ledger.reconcile("pending").status == "pending_without_local_event"
    assert ledger.reconcile("unrelated").status == "other_request_pending"
    assert anchor.read().sequence == 0


def test_reuse_manifest_pins_the_synthetic_protocol_files():
    root = Path(__file__).resolve().parents[3]
    manifest = json.loads(
        (root / "multifunctional-platform/docs/reuse-manifest.json").read_text(encoding="utf-8")
    )
    record = next(
        item for item in manifest["implementation_addenda"]
        if item["id"] == "E8-persistent-sqlite-anchor-candidate-01528-2026-12-10"
    )
    assert record["package_version"] == "0.15.28"
    assert record["classification"] == "uninstalled_non_authorizing_persistent_anchor_candidate"
    self_path = Path(__file__).resolve().relative_to(root).as_posix()
    assert record["files"][self_path] == (
        "9c37195adbba3a8aa110fea10e4d99e4eda7c19abccd0b0ea46d795f4dacf5b3"
    )
    historical_doc_hashes = {
        "multifunctional-platform/deployment/e8/README.md":
            "9e171af08f45ee4f5e3ab5e554693ec85f13496868651992ca969c353dbe9cb8",
        "multifunctional-platform/docs/REUSE_MANIFEST.md":
            "08cef5f749baefda5b18db9407859e6a062b532eec8d76882de94a1b115a06ae",
    }
    for relative, expected in historical_doc_hashes.items():
        assert record["files"][relative] == expected
    for relative, expected in record["files"].items():
        # Dec 10 documentation hashes are historical; current README evidence
        # is pinned by the separate Dec 11 README-only addendum below.
        if relative.lower().endswith(".md") or relative == self_path:
            continue
        payload = (root / relative).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(payload).hexdigest() == expected
    readme_path = "multifunctional-platform/deployment/e8/README.md"
    current_readme = next(
        item for item in reversed(manifest["implementation_addenda"])
        if item["id"].startswith("E8-current-readme-01528-2026-12-11")
        and set(item["files"]) == {readme_path}
    )
    assert set(current_readme["files"]) == {readme_path}
    readme = (root / readme_path).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(readme).hexdigest() == current_readme["files"][readme_path]


def _persistent_ledger(tmp_path, *, name="persistent.sqlite3", anchor_name="external.sqlite3"):
    anchor = PersistentSQLiteAnchor(tmp_path / anchor_name, test_mode=True)
    ledger = SyntheticAnchorLedger(tmp_path / name, anchor)
    return ledger, anchor


def test_persistent_anchor_survives_reopen_and_status_is_read_only(tmp_path):
    ledger, anchor = _persistent_ledger(tmp_path)
    assert ledger.append("durable-1", {"receipt": 1}) == 1
    before = anchor.status()
    reopened = PersistentSQLiteAnchor(anchor.path, test_mode=True)
    assert reopened.status() == before
    restored = SyntheticAnchorLedger(ledger.path, reopened)
    assert restored.reconcile("durable-1").status == "finalized"
    assert restored.append("durable-2", {"receipt": 2}) == 2
    reopened = PersistentSQLiteAnchor(anchor.path, test_mode=True)
    assert reopened.status().sequence == 2
    with sqlite3.connect(anchor.path) as db:
        first = db.execute(
            "SELECT sequence,request_id,event_sha256,previous_chain_sha256,chain_sha256 "
            "FROM anchor_events WHERE sequence=1"
        ).fetchone()
    assert reopened.reserve(0, None, first[1], first[2], first[3], first[4]) == 1
    reopened.finalize(first[0], first[1], first[4])
    assert reopened.status().sequence == 2


def test_persistent_anchor_pending_reservation_resumes_after_reopen(tmp_path):
    ledger, anchor = _persistent_ledger(tmp_path)
    with pytest.raises(TimeoutError):
        ledger.append("pending-reopen", {"receipt": 1}, fault="after_reserve")
    assert anchor.status().pending_request_id == "pending-reopen"
    reopened = PersistentSQLiteAnchor(anchor.path, test_mode=True)
    restored = SyntheticAnchorLedger(ledger.path, reopened)
    assert restored.reconcile("pending-reopen").status == "pending_without_local_event"
    assert restored.append("pending-reopen", {"receipt": 1}) == 1
    assert reopened.status().pending_sequence is None


def test_persistent_anchor_cas_is_serialized_across_backend_instances(tmp_path):
    shared_path = tmp_path / "shared-anchor.sqlite3"
    left = SyntheticAnchorLedger(
        tmp_path / "left-local.sqlite3", PersistentSQLiteAnchor(shared_path, test_mode=True)
    )
    right = SyntheticAnchorLedger(
        tmp_path / "right-local.sqlite3", PersistentSQLiteAnchor(shared_path, test_mode=True)
    )

    def append(ledger, request):
        try:
            return ledger.append(request, {"request": request})
        except AnchorProtocolError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: append(*pair), [(left, "left"), (right, "right")]))
    assert sum(value == 1 for value in outcomes) == 1
    assert "E8_ANCHOR_CAS_CONFLICT" in outcomes


def test_persistent_anchor_lost_finalize_ack_is_resolved_after_reopen(tmp_path):
    ledger, anchor = _persistent_ledger(tmp_path)
    anchor.fail_next_finalize_ack = True
    with pytest.raises(TimeoutError):
        ledger.append("durable-ack-loss", {"receipt": 1})
    reopened = PersistentSQLiteAnchor(anchor.path, test_mode=True)
    restored = SyntheticAnchorLedger(ledger.path, reopened)
    assert restored.reconcile("durable-ack-loss").status == "finalized"
    assert restored.append("durable-ack-loss", {"receipt": 1}) == 1


def test_persistent_anchor_detects_chain_corruption_and_stale_anchor_copy(tmp_path):
    ledger, anchor = _persistent_ledger(tmp_path)
    ledger.append("r1", {"receipt": 1})
    stale_path = tmp_path / "stale-anchor.sqlite3"
    shutil.copyfile(anchor.path, stale_path)
    ledger.append("r2", {"receipt": 2})
    stale = PersistentSQLiteAnchor(stale_path, test_mode=True)
    with pytest.raises(AnchorProtocolError, match="LOCAL_AHEAD_OF_EXTERNAL_HEAD"):
        SyntheticAnchorLedger(ledger.path, stale).reconcile()

    with sqlite3.connect(anchor.path) as db:
        db.execute("UPDATE anchor_events SET event_sha256=? WHERE sequence=1", ("f" * 64,))
    with pytest.raises(AnchorProtocolError, match="CHAIN_CORRUPT"):
        PersistentSQLiteAnchor(anchor.path, test_mode=True).status()


def test_persistent_anchor_requires_separate_filesystem_outside_test_mode(tmp_path):
    with pytest.raises(AnchorProtocolError, match="EXTERNAL_FILESYSTEM_REQUIRED"):
        PersistentSQLiteAnchor(tmp_path / "anchor.sqlite3")
    local_db = tmp_path / "local.sqlite3"
    with pytest.raises(AnchorProtocolError, match="EXTERNAL_FILESYSTEM_REQUIRED"):
        PersistentSQLiteAnchor(
            tmp_path / "anchor.sqlite3", local_database_path=local_db,
        )
