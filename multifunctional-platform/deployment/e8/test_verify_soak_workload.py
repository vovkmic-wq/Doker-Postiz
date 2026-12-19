"""Verify that a controller finish marker cannot conceal missing hourly evidence."""

from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from guest_capacity_vm113 import VM113_FILESYSTEMS
from verify_soak_workload import HOURS, PROFILES, verify, verify_vm113_capacity_overlap


START = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def journal_rows():
    yield {"event": "start", "time_utc": START.isoformat(), "start": START.isoformat(), "requested_hours": HOURS}
    for hour in range(HOURS):
        for profile in PROFILES:
            scope = {"hour": hour, "profile": profile}
            total = 999 if profile == "news" else 1000
            draft = f"draft-{profile}-{hour}"
            routes = {
                route: {"dispatch_id": f"{route}-{profile}-{hour}", "attempts": 1, "revision": 1,
                        "snapshot_hash": "b" * 64, "body_sha256": "c" * 64,
                        "message_id": f"inbox-{profile}-{hour}", "synthetic_readback": True,
                        "media_sha256": ["d" * 64] if profile == "trend-media" else []}
                for route in ("max", "telegram")
            }
            fields = (
                ("ingestion", {"result": {**scope, "meets_ingestion_target": True,
                                         "expected_items": total, "detected_items": total,
                                         "missing_items": 0, "unexpected_rows": 0,
                                         "duplicate_rows": 1000 - total, "detected_sources": 100,
                                         "within_two_polls": total, "sample_truncated": False,
                                         "detection_p95_seconds": 12}}),
                ("start_prepare", {}),
                ("prepared", {"draft_id": draft, "evidence_sha256": "a" * 64,
                              "draft_content_sha256": "c" * 64}),
                ("start_dispatch", {"draft_id": draft}),
                ("synthetic_routes", {"draft_id": draft, "routes": routes}),
            )
            for index, (event, values) in enumerate(fields):
                stamp = START + timedelta(hours=hour, minutes=index + 2)
                yield {"event": event, "time_utc": stamp.isoformat(), **scope, **values}
    yield {"event": "finished", "time_utc": (START + timedelta(hours=HOURS)).isoformat(),
           "hours": HOURS, "full_duration": True, "gaps_or_failed_stages": False}


def write_rows(path, rows):
    raw = "".join(json.dumps(row) + "\n" for row in rows).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def test_full_coverage_is_distinct_from_a22_acceptance(tmp_path):
    path = tmp_path / "closed.jsonl"
    digest = write_rows(path, journal_rows())
    report = verify(path, digest)
    assert report["prepared"] == 288 and report["synthetic_readbacks"] == 576
    assert report["controller_journal_sha256"] == digest
    assert report["full_a22_acceptance"] is False
    with pytest.raises(ValueError, match="E8_WORKLOAD_HASH_MISMATCH"):
        verify(path, "0" * 64)


@pytest.mark.parametrize(("defect", "code"), [
    (None, None),
    ("mode", "MODE_MISMATCH"),
    ("translate_calls", "NEWS_RU_PREPARATION_INVALID"),
    ("target_revision", "DRAFT_REVISION_MISMATCH"),
    ("different_body", "NEWS_RU_BODY_MISMATCH"),
    ("missing_hour", "COVERAGE_INCOMPLETE"),
])
def test_news_russian_coverage_is_bound_to_hour_and_exact_revision(tmp_path, defect, code):
    rows = [row for row in journal_rows() if row.get("profile") in {None, "news"}]
    rows[0]["mode"] = "news-russian"
    for row in rows:
        if row["event"] == "ingestion":
            row["result"].update(expected_items=4, detected_items=4, detected_sources=2, within_two_polls=4)
        if row["event"] == "prepared":
            row.update(draft_revision=1, translate_calls=0, madlad_enabled=False, verified=True)
    if defect == "mode":
        rows[0].pop("mode")
    elif defect == "translate_calls":
        rows[3]["translate_calls"] = 1
    elif defect == "target_revision":
        rows[5]["routes"]["telegram"]["revision"] = 2
    elif defect == "different_body":
        rows[5]["routes"]["telegram"]["body_sha256"] = "d" * 64
    elif defect == "missing_hour":
        rows = [row for row in rows if row.get("hour") != 71]
    path = tmp_path / "news-russian.jsonl"
    digest = write_rows(path, rows)
    if code:
        with pytest.raises(ValueError, match=f"E8_WORKLOAD_{code}"):
            verify(path, digest, news_russian=True)
    else:
        report = verify(path, digest, news_russian=True)
        assert report["profiles"] == ["news"]
        assert report["prepared"] == 72 and report["synthetic_readbacks"] == 144
        assert report["full_a22_acceptance"] is False
        with pytest.raises(ValueError, match="E8_WORKLOAD_MODE_MISMATCH"):
            verify(path, digest)


@pytest.mark.parametrize(("defect", "error"), [
    (None, None),
    ("late_start", "CAPACITY_WINDOW_NOT_COVERED"),
    ("early_end", "CAPACITY_WINDOW_NOT_COVERED"),
    ("wrong_vm", "VM113_CAPACITY_SUMMARY_INVALID"),
    ("incomplete", "VM113_CAPACITY_SUMMARY_INVALID"),
    ("wrong_hash", "CAPACITY_SUMMARY_HASH_MISMATCH"),
])
def test_vm113_capacity_window_must_cover_the_workload(defect, error):
    end = START + timedelta(hours=HOURS)
    workload = {"profiles": ["news"], "hours": HOURS, "start_utc": START.isoformat(),
                "finished_utc": end.isoformat(), "full_a22_acceptance": False}
    summary = {
        "schema": "capacity-window-summary-v1", "scope": "capacity_samples_only",
        "capacity_sample_gate_status": "passed", "window_complete": True,
        "psi_complete": True, "oom_kills_during_window": 0, "input_sha256": "a" * 64,
        "start_observed_at": START.isoformat(), "end_observed_at": end.isoformat(),
        "containerd_storage_identity": {"mountpoint": "/", "data_root": "/var/lib/containerd",
                                        "mount_uuid": VM113_FILESYSTEMS["/"]},
        "docker_storage_identity": {"mountpoint": "/srv/editorial-containers",
                                    "data_root": "/srv/editorial-containers/docker"},
    }
    if defect == "late_start":
        summary["start_observed_at"] = (START + timedelta(seconds=1)).isoformat()
    elif defect == "early_end":
        summary["end_observed_at"] = (end - timedelta(seconds=1)).isoformat()
    elif defect == "wrong_vm":
        summary["containerd_storage_identity"]["mount_uuid"] = "other"
    elif defect == "incomplete":
        summary["window_complete"] = False
    data = json.dumps(summary).encode()
    digest = "0" * 64 if defect == "wrong_hash" else hashlib.sha256(data).hexdigest()
    if error:
        with pytest.raises(ValueError, match=f"E8_WORKLOAD_{error}"):
            verify_vm113_capacity_overlap(workload, data, digest)
    else:
        assert verify_vm113_capacity_overlap(workload, data, digest) == {
            "capacity_window_covers_workload": True,
            "capacity_summary_sha256": digest,
            "capacity_journal_sha256": "a" * 64,
        }


@pytest.mark.parametrize(
    ("defect", "code"),
    [
        ("drop_last_routes", "COVERAGE_INCOMPLETE"),
        ("duplicate_draft", "ID_REUSED"),
        ("duplicate_dispatch", "ID_REUSED"),
        ("duplicate_message", "ID_REUSED"),
        ("malformed_body_hash", "ROUTES_INVALID"),
        ("different_media", "MEDIA_READBACK_INVALID"),
        ("wrong_draft", "DRAFT_MISMATCH"),
        ("wrong_hour", "HOUR_MISMATCH"),
        ("ingestion_missing", "INGESTION_FAILED"),
        ("failed_stage", "EVENT_INVALID"),
        ("early_finish", "FINISH_INVALID"),
    ],
)
def test_success_marker_does_not_override_invalid_evidence(tmp_path, defect, code):
    rows = list(journal_rows())
    if defect == "drop_last_routes":
        rows.pop(-2)
    elif defect == "duplicate_draft":
        rows[8]["draft_id"] = rows[3]["draft_id"]
    elif defect == "duplicate_dispatch":
        rows[10]["routes"]["max"]["dispatch_id"] = rows[5]["routes"]["max"]["dispatch_id"]
    elif defect == "duplicate_message":
        rows[10]["routes"]["max"]["message_id"] = rows[5]["routes"]["max"]["message_id"]
    elif defect == "malformed_body_hash":
        rows[5]["routes"]["telegram"]["body_sha256"] = "missing"
    elif defect == "different_media":
        rows[20]["routes"]["telegram"]["media_sha256"] = ["e" * 64]
    elif defect == "wrong_draft":
        rows[5]["draft_id"] = "other-draft"
    elif defect == "wrong_hour":
        rows[5]["time_utc"] = (START + timedelta(hours=1)).isoformat()
    elif defect == "ingestion_missing":
        rows[1]["result"]["missing_items"] = 1
    elif defect == "failed_stage":
        rows[5]["event"] = "stage_failed"
    elif defect == "early_finish":
        rows[-1]["time_utc"] = (START + timedelta(hours=HOURS, seconds=-1)).isoformat()
    path = tmp_path / "closed.jsonl"
    with pytest.raises(ValueError, match=f"E8_WORKLOAD_{code}"):
        verify(path, write_rows(path, rows))
