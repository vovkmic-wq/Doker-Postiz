"""Cold tests for the exact G2 private preview and historical scope boundary."""

from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import synthetic_trend_video_g2 as g2
from synthetic_trend_fixture import G2_FIXTURE, build_observations, build_profile


BEFORE_EXPIRY = g2.SELECTED_AT + timedelta(minutes=5)


def _fixture(monkeypatch, *, all_sources=False, publisher=g2.SOURCE_ID):
    template = json.loads((Path(__file__).parent / "examples/trend-media.json").read_text(encoding="utf-8"))
    profile = build_profile(instance_id=g2.INSTANCE_ID, source_template=template, fixture=G2_FIXTURE)
    if not all_sources:
        profile["sources"] = [row for row in profile["sources"] if row["source_id"] == publisher]
    original = deepcopy(profile)
    binding = {
        "receipt": {
            "instance_id": g2.INSTANCE_ID, "selection_id": g2.SELECTION_ID,
            "selection": {"selected_at": g2.SELECTED_AT.isoformat()},
        },
        "selection_receipt_sha256": g2.SELECTION_SHA256,
        "profile_revision": g2.SELECTION_REVISION,
        "selection": {"snapshot_id": g2.SCORE_ID},
        "score_receipt_sha256": "a" * 64,
        "score": {"score": {"provenance": build_observations(
            window_start=(g2.SELECTED_AT - timedelta(hours=1)).isoformat(),
            window_end=g2.SELECTED_AT.isoformat(), observed_at=g2.SELECTED_AT.isoformat(),
            fixture=G2_FIXTURE,
        )}},
    }
    trend = SimpleNamespace(info=SimpleNamespace(dbname=g2.TREND_DATABASE))
    control = SimpleNamespace(info=SimpleNamespace(dbname=g2.DESTINATION_DATABASE))

    def replay(connection, **kwargs):
        assert connection is trend
        assert kwargs["instance_id"] == g2.INSTANCE_ID and kwargs["selection_id"] == g2.SELECTION_ID
        assert kwargs["topic_id"] == g2.TOPIC_ID and kwargs["topic_label"] == g2.TOPIC_LABEL
        return binding

    def read_profile(connection, instance_id):
        assert connection is control and instance_id == g2.INSTANCE_ID
        assert original == profile
        return {"config": profile, "revision": "sha256:" + "b" * 64}

    monkeypatch.setattr(g2, "_read_replayed_selection", replay)
    monkeypatch.setattr(g2, "get_current_profile", read_profile)
    return trend, control, binding, profile


def test_g2_preview_is_deterministic_exact_and_readonly(monkeypatch):
    trend, control, _binding, profile = _fixture(monkeypatch)
    before = deepcopy(profile)
    first = g2.preview_private_video(trend, control, now=BEFORE_EXPIRY)
    second = g2.preview_private_video(trend, control, now=BEFORE_EXPIRY + timedelta(minutes=2))
    assert first == second and before == profile
    assert first["selection_receipt_sha256"] == g2.SELECTION_SHA256
    assert first["selection_profile_revision"] == g2.SELECTION_REVISION
    assert first["source"]["publisher_evidence_sha256"] == g2.PUBLISHER_SHA256
    assert first["video_generation_terms_sha256"] == g2.VIDEO_TERMS_SHA256
    assert first["deadline"] == g2.EXPIRES_AT.isoformat()
    assert first["request_id"] == g2.REQUEST_ID
    assert first["state"] == "private_video_preview_only"
    assert first["rights_status"] == "unknown" and first["qa_status"] == "pending"
    assert not first["runtime_authorized"] and not first["publishable"]
    assert first["submit_count"] == 0 and first["external_sends"] == 0
    assert "middle lantern rocks" in first["prompt"]


@pytest.mark.parametrize("now", [g2.SELECTED_AT - timedelta(microseconds=1), g2.EXPIRES_AT,
                                g2.SELECTED_AT.replace(tzinfo=None)])
def test_g2_first_read_refuses_time_outside_fixed_grant(monkeypatch, now):
    trend, control, _, _ = _fixture(monkeypatch)
    monkeypatch.setattr(g2, "_read_pinned_source", lambda: pytest.fail("stale scope must not read terms or DB"))
    with pytest.raises(ValueError, match="G2_VIDEO_TERMS_EXPIRED_OR_NOT_YET_VALID"):
        g2.preview_private_video(trend, control, now=now)


@pytest.mark.parametrize(("field", "value"), [
    ("selection_receipt_sha256", "0" * 64),
    ("profile_revision", "sha256:" + "0" * 64),
])
def test_changed_exact_selection_binding_refuses_preview(monkeypatch, field, value):
    trend, control, binding, _ = _fixture(monkeypatch)
    binding[field] = value
    with pytest.raises(ValueError, match="G2_VIDEO_SELECTION_PIN_MISMATCH"):
        g2.preview_private_video(trend, control, now=BEFORE_EXPIRY)


def test_tampered_canonical_provenance_refuses_preview(monkeypatch):
    trend, control, binding, _ = _fixture(monkeypatch)
    us = next(row for row in binding["score"]["score"]["provenance"] if row["source_id"] == g2.SOURCE_ID)
    us["rights_evidence_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="G2_VIDEO_CANONICAL_SOURCE_MISMATCH"):
        g2.preview_private_video(trend, control, now=BEFORE_EXPIRY)


@pytest.mark.parametrize(("all_sources", "publisher", "reason"), [
    (True, g2.SOURCE_ID, "G2_VIDEO_DESTINATION_PROFILE_INELIGIBLE"),
    (False, "fixture-g2-gb", "G2_VIDEO_DESTINATION_SOURCE_INELIGIBLE"),
])
def test_three_signal_standby_or_wrong_single_source_never_becomes_destination(
    monkeypatch, all_sources, publisher, reason,
):
    trend, control, _, _ = _fixture(monkeypatch, all_sources=all_sources, publisher=publisher)
    with pytest.raises(ValueError, match=reason):
        g2.preview_private_video(trend, control, now=BEFORE_EXPIRY)


def test_g2_rejects_reuse_of_standby_control_database(monkeypatch):
    trend, control, _, _ = _fixture(monkeypatch)
    control.info.dbname = "e7_control_64bf71a32c09_fixture"
    with pytest.raises(ValueError, match="G2_VIDEO_EXACT_DATABASES_REQUIRED"):
        g2.preview_private_video(trend, control, now=BEFORE_EXPIRY)


def test_changed_exact_video_terms_are_rejected(monkeypatch, tmp_path):
    for name in ("original.md", "terms.md", "video-generation-terms.md"):
        (tmp_path / name).write_bytes((g2.G2_FIXTURE_ROOT / name).read_bytes())
    with (tmp_path / "video-generation-terms.md").open("ab") as file:
        file.write(b"\n")
    monkeypatch.setattr(g2, "G2_FIXTURE_ROOT", tmp_path)
    with pytest.raises(ValueError, match="G2_VIDEO_SOURCE_TERMS_INVALID"):
        g2._read_pinned_source()


def test_g2_dsn_accepts_explicit_fixture_only(tmp_path):
    path = tmp_path / "test.dsn"
    path.write_text(f"host=trend-pg port=5432 dbname={g2.TREND_DATABASE} user=reader", encoding="utf-8")
    assert g2._restricted_dsn(path, g2.TREND_DATABASE) == path.read_text()
    with pytest.raises(ValueError, match="G2_VIDEO_EXACT_DATABASES_REQUIRED"):
        g2._restricted_dsn(path, g2.DESTINATION_DATABASE)
    path.write_text(path.read_text().replace("trend-pg", "127.0.0.1"), encoding="utf-8")
    with pytest.raises(ValueError, match="G2_VIDEO_EXACT_DATABASES_REQUIRED"):
        g2._restricted_dsn(path, g2.TREND_DATABASE)
