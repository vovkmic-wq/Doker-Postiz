"""Cold checks for the separate private synthetic video job."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import synthetic_trend_video_job as video_job
from synthetic_trend_fixture import build_observations, build_profile
from synthetic_trend_generation_job import _verify_local_terms


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "deployment/e7"
TREND_FIXTURE = FIXTURES / "trend-synthetic-fixture"
WAN = FIXTURES / "wan-video-fixture"
NOW = datetime(2026, 11, 27, 20, 0, tzinfo=UTC)
FRESH_INSTANCE = "trend-synthetic-" + "a" * 12
FRESH_SELECTION = "selection-" + "b" * 40


def _binding():
    return {
        "selection": {
            "selection_id": video_job.SELECTION_ID,
            "snapshot_id": "score-a6eb3f838a74222e3d026137ef8c011d9f060ca6",
            "topic_id": video_job.TOPIC_ID,
            "topic_label": video_job.TOPIC_LABEL,
        },
        "receipt": {"selection_id": video_job.SELECTION_ID},
        "score_receipt_sha256": "a" * 64,
        "selection_receipt_sha256": "b" * 64,
        "profile_revision": "sha256:" + "c" * 64,
        "observation_ids": ["fixture-a", "fixture-b", "fixture-c"],
        "publisher_evidence_sha256": ["d" * 64, "e" * 64, "f" * 64],
        "source": {
            "original_sha256": video_job.ORIGINAL_SHA256,
            "terms_sha256": "1" * 64,
            "rights_evidence_sha256": "2" * 64,
        },
    }


def test_video_terms_and_pins_are_separate_and_exact():
    pin, workflow, evidence = video_job.verify_video_inputs(
        fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE,
        pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
        sources_lock_path=WAN / "sources.lock.json")

    assert pin.model_sha256 == video_job.WAN_MODEL_SHA256
    assert pin.workflow_sha256 == video_job.WAN_WORKFLOW_SHA256
    assert evidence["video_generation_terms_sha256"] == video_job.TERMS_SHA256
    assert len(pin.artifacts) == 3
    assert workflow["48"]["class_type"] == "ModelSamplingSD3"


def test_fresh_wan_candidate_is_new_and_historical_video_terms_do_not_apply():
    candidate = FIXTURES / "trend-wan-candidate-fixture"
    original = (candidate / "original.md").read_bytes()
    assert hashlib.sha256(original).hexdigest() == "28e4abe5aa301a561d35b2d2ec16ef0d2fbc593d4421a5bb61d3fc0fba4c189c"
    assert (TREND_FIXTURE / "original.md").read_bytes() != original
    with pytest.raises(ValueError, match="TREND_VIDEO_EVIDENCE_UNVERIFIED"):
        video_job.verify_video_inputs(
            fixture_root=candidate, fixture_dir=TREND_FIXTURE,
            pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
            sources_lock_path=WAN / "sources.lock.json")


def test_video_snapshot_is_deterministic_and_review_only():
    pin, _workflow, evidence = video_job.verify_video_inputs(
        fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE,
        pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
        sources_lock_path=WAN / "sources.lock.json")
    kwargs = dict(selection_binding=_binding(), pin=pin,
                  backend_binding_sha256="a" * 64, source_evidence=evidence,
                  request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
                  now=NOW)

    first = video_job.build_video_snapshot(**kwargs)
    second = video_job.build_video_snapshot(**kwargs)
    assert first == second
    assert first["media_kind"] == "video"
    assert first["parameters"]["video_generation_terms_sha256"] == video_job.TERMS_SHA256
    assert first["parameters"]["rights_status"] == "unknown"
    assert first["parameters"]["publishable"] is False
    assert first["parameters"]["source_external_distribution_authorized"] is False
    assert first["parameters"]["frames"] == 9
    assert first["parameters"]["fps"] == 8


def test_snapshot_rejects_changed_selection_or_terms():
    pin, _workflow, evidence = video_job.verify_video_inputs(
        fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE,
        pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
        sources_lock_path=WAN / "sources.lock.json")
    bad = _binding()
    bad["selection"]["topic_id"] = "unrelated"
    with pytest.raises(ValueError, match="TREND_VIDEO_SELECTION_BINDING_INVALID"):
        video_job.build_video_snapshot(
            selection_binding=bad, pin=pin, backend_binding_sha256="a" * 64,
            source_evidence=evidence,
            request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
            now=NOW)
    broken = deepcopy(evidence)
    broken["video_generation_terms_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="TREND_VIDEO_SELECTION_BINDING_INVALID"):
        video_job.build_video_snapshot(
            selection_binding=_binding(), pin=pin, backend_binding_sha256="a" * 64,
            source_evidence=broken,
            request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
            now=NOW)


@pytest.mark.parametrize(("offset", "valid"), [(0, True), (-11, True), (-12, False), (1, False)])
def test_fresh_inspection_replays_exact_selection_with_bounded_age(monkeypatch, offset, valid):
    trend = SimpleNamespace(info=SimpleNamespace(dbname="new_trend_fixture"))
    binding = _binding()
    binding["receipt"] = {
        "selection_id": FRESH_SELECTION,
        "selection": {"selected_at": (NOW + timedelta(hours=offset)).isoformat()},
    }

    def replay(connection, **kwargs):
        assert connection is trend
        assert kwargs == {"instance_id": FRESH_INSTANCE, "selection_id": FRESH_SELECTION,
                          "fixture_root": TREND_FIXTURE}
        return binding

    monkeypatch.setattr(video_job, "_selection_binding", replay)
    if not valid:
        with pytest.raises(ValueError, match="TREND_VIDEO_SELECTION_TIME_INVALID"):
            video_job.inspect_fresh_selection(trend, instance_id=FRESH_INSTANCE, selection_id=FRESH_SELECTION,
                                              fixture_root=TREND_FIXTURE, now=NOW)
        return
    result = video_job.inspect_fresh_selection(trend, instance_id=FRESH_INSTANCE, selection_id=FRESH_SELECTION,
                                               fixture_root=TREND_FIXTURE, now=NOW)
    assert result["selection_id"] == FRESH_SELECTION
    assert result["source_original_sha256"] == video_job.ORIGINAL_SHA256
    assert result["selection_receipt_sha256"] == binding["selection_receipt_sha256"]
    assert result["state"] == "selection_verified_video_terms_required"
    assert result["rights_status"] == "unknown"
    assert result["publishable"] is False
    assert result["submit_count"] == result["external_sends"] == 0


@pytest.mark.parametrize(("instance_id", "selection_id", "database", "reason"), [
    (video_job.INSTANCE_ID, FRESH_SELECTION, "trend_fixture", "TREND_VIDEO_SCOPE_INVALID"),
    (FRESH_INSTANCE, video_job.SELECTION_ID, "trend_fixture", "TREND_VIDEO_SCOPE_INVALID"),
    (FRESH_INSTANCE, FRESH_SELECTION, "control", "TREND_VIDEO_DATABASE_NOT_DISPOSABLE"),
    ("news-synthetic-" + "a" * 12, FRESH_SELECTION, "trend_fixture", "TREND_VIDEO_SCOPE_INVALID"),
])
def test_invalid_fresh_candidate_rejected_before_replay(monkeypatch, instance_id, selection_id, database, reason):
    def forbidden(*args, **kwargs):
        pytest.fail("invalid fixture must not replay")

    monkeypatch.setattr(video_job, "_selection_binding", forbidden)
    trend = SimpleNamespace(info=SimpleNamespace(dbname=database))
    with pytest.raises(ValueError, match=reason):
        video_job.inspect_fresh_selection(trend, instance_id=instance_id, selection_id=selection_id,
                                          fixture_root=TREND_FIXTURE, now=NOW)


def test_inspection_cli_uses_only_readonly_trend_connection(monkeypatch, tmp_path, capsys):
    from contextlib import contextmanager

    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    path = tmp_path / "trend-dsn"
    path.write_text("dbname=ignored host=127.0.0.1 user=fixture_viewer", encoding="utf-8")
    monkeypatch.setenv("TREND_VIDEO_TREND_DATABASE", "new_trend_fixture")
    monkeypatch.setenv("TREND_VIDEO_TREND_RUNTIME_DSN_FILE", str(path))
    monkeypatch.setenv("TREND_VIDEO_SOURCE_ROOT", str(ROOT))
    monkeypatch.delenv("TREND_VIDEO_CONTROL_ADMIN_DSN_FILE", raising=False)
    monkeypatch.delenv("TREND_VIDEO_CONTROL_RUNTIME_DSN_FILE", raising=False)
    executed = []
    connection = SimpleNamespace(execute=executed.append)

    @contextmanager
    def connect(dsn, *, autocommit):
        assert autocommit is True
        assert conninfo_to_dict(dsn)["dbname"] == "new_trend_fixture"
        yield connection

    def inspect(trend, **kwargs):
        assert trend is connection
        assert executed == ["SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"]
        assert kwargs["instance_id"] == FRESH_INSTANCE
        assert kwargs["selection_id"] == FRESH_SELECTION
        return {"state": "selection_verified_video_terms_required"}

    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setattr(video_job, "inspect_fresh_selection", inspect)
    assert video_job.main(["--inspect-selection", "--instance-id", FRESH_INSTANCE,
                           "--selection-id", FRESH_SELECTION]) == 0
    assert json.loads(capsys.readouterr().out) == {"state": "selection_verified_video_terms_required"}


@pytest.mark.parametrize(("existing", "reason"), [
    (None, "TREND_VIDEO_SELECTION_TIME_INVALID"),
    ({"state": "unknown"}, "TREND_VIDEO_JOB_ALREADY_EXISTS"),
])
def test_historical_prepare_refuses_stale_selection_or_existing_unknown(monkeypatch, existing, reason):
    trend = SimpleNamespace(info=SimpleNamespace(dbname="trend_fixture"))
    control = SimpleNamespace(info=SimpleNamespace(dbname="control_fixture"))
    recorded = _binding()
    recorded["receipt"]["selection"] = {"selected_at": (NOW - timedelta(hours=12)).isoformat()}
    monkeypatch.setattr(video_job, "load_job", lambda *args, **kwargs: existing)

    def replay(*args, **kwargs):
        assert existing is None
        return recorded

    def forbidden(*args, **kwargs):
        pytest.fail("stale or existing job must not reach fixture preparation")

    monkeypatch.setattr(video_job, "_selection_binding", replay)
    monkeypatch.setattr(video_job, "verify_video_inputs", forbidden)
    monkeypatch.setattr(video_job, "initialize", forbidden)
    monkeypatch.setattr(video_job, "prepare_job", forbidden)
    with pytest.raises(ValueError, match=reason):
        video_job.prepare_selected_video_job(
            trend_connection=trend, jobs_connection=control, jobs_admin_connection=control,
            control_connection=control, instance_id=video_job.INSTANCE_ID,
            selection_id=video_job.SELECTION_ID,
            request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
            fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE, editorial_root=ROOT,
            pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
            sources_lock_path=WAN / "sources.lock.json", now=NOW)


def _control_profile_and_frozen_selection():
    template = json.loads((ROOT / "profiles/examples/trend-media.json").read_text(encoding="utf-8"))
    profile = build_profile(instance_id=video_job.INSTANCE_ID, source_template=template)
    window_start = (NOW - timedelta(hours=1)).isoformat()
    provenance = build_observations(window_start=window_start, window_end=NOW.isoformat(),
                                    observed_at=NOW.isoformat())
    binding = _binding()
    binding["receipt"]["instance_id"] = video_job.INSTANCE_ID
    binding["source"] = _verify_local_terms(TREND_FIXTURE)
    binding["score"] = {"score": {"provenance": provenance}}
    return profile, binding


@pytest.mark.parametrize("defect", ["two_sources", "three_sources", "wrong_url", "wrong_group",
                                    "wrong_profile_evidence", "extra_profile_evidence",
                                    "wrong_selection_evidence"])
def test_video_profile_rejects_nonexact_single_source_before_write(monkeypatch, defect):
    profile, binding = _control_profile_and_frozen_selection()
    profile["sources"] = profile["sources"][:{"two_sources": 2, "three_sources": 3}.get(defect, 1)]
    source = profile["sources"][0]
    if defect == "wrong_url":
        source["url"] = "https://different.fixture.invalid/synthetic-only"
    elif defect == "wrong_group":
        source["publisher_group"] = "different-group"
    elif defect == "wrong_profile_evidence":
        source["rights"]["evidence_hashes"].remove(video_job.ORIGINAL_SHA256)
    elif defect == "extra_profile_evidence":
        source["rights"]["evidence_hashes"].append("9" * 64)
    elif defect == "wrong_selection_evidence":
        binding["score"]["score"]["provenance"][0]["rights_evidence_sha256"] = "0" * 64
    before = deepcopy(profile)
    monkeypatch.setattr(video_job, "get_current_profile", lambda *args: {"config": profile, "revision": "old"})

    def forbidden(*args, **kwargs):
        pytest.fail("profile scope mismatch must not write a revision")

    monkeypatch.setattr(video_job, "apply_profile_command", forbidden)
    with pytest.raises(ValueError, match="TREND_VIDEO_PROFILE_SCOPE_INVALID"):
        video_job.enable_private_video_profile(
            object(), readback_connection=object(), instance_id=video_job.INSTANCE_ID,
            selection_id=video_job.SELECTION_ID, selection_binding=binding,
            expected_revision="old")
    assert profile == before


@pytest.mark.parametrize("image_enabled", [False, True])
def test_video_profile_writes_only_exact_disabled_source_and_reads_it_back(monkeypatch, image_enabled):
    profile, binding = _control_profile_and_frozen_selection()
    profile["sources"] = profile["sources"][:1]
    if image_enabled:
        image_terms = binding["source"]["generation_terms_sha256"]
        profile["media"]["image_generation_enabled"] = True
        profile["profile_options"]["synthetic_generation_terms_sha256"] = image_terms
        profile["sources"][0]["rights"]["evidence_hashes"].append(image_terms)
    original = deepcopy(profile)
    current = {"config": profile, "revision": "old"}
    writes = []
    monkeypatch.setattr(video_job, "get_current_profile", lambda *args: deepcopy(current))

    def apply(_connection, *, config, expected_revision, **kwargs):
        assert expected_revision == "old"
        writes.append(config)
        current.update(config=config, revision="new")
        return {"revision": "new"}

    monkeypatch.setattr(video_job, "apply_profile_command", apply)
    kwargs = {"readback_connection": object(), "instance_id": video_job.INSTANCE_ID,
              "selection_id": video_job.SELECTION_ID, "selection_binding": binding}
    assert video_job.enable_private_video_profile(object(), **kwargs, expected_revision="old") == "new"
    assert video_job.enable_private_video_profile(object(), **kwargs, expected_revision="new") == "new"
    assert len(writes) == 1
    saved = writes[0]
    saved_source, = saved["sources"]
    original_source, = original["sources"]
    assert saved_source["enabled"] is False
    assert saved_source["source_id"] == original_source["source_id"]
    assert saved_source["rights"]["allowed_uses"] == ["summary", "video"]
    assert set(saved_source["rights"]["evidence_hashes"]) == {
        *original_source["rights"]["evidence_hashes"], video_job.TERMS_SHA256,
    }
    assert saved["state"] == "paused"
    assert saved["publication"]["targets"] == []
    assert profile == original


@pytest.mark.parametrize("race", [False, True])
def test_prepare_checks_eligibility_before_schema_or_grant_and_rejects_revision_race(monkeypatch, race):
    from max_postiz_agent import comfy
    from max_postiz_agent.config import Settings, fingerprint

    profile, binding = _control_profile_and_frozen_selection()
    binding["receipt"]["selection"] = {"selected_at": NOW.isoformat()}
    if race:
        profile["sources"] = profile["sources"][:1]
    current = {"config": profile, "revision": "preflight-revision"}
    calls = []
    trend = SimpleNamespace(info=SimpleNamespace(dbname="trend_fixture"))
    jobs = SimpleNamespace(info=SimpleNamespace(dbname="control_fixture"))
    admin = SimpleNamespace(info=SimpleNamespace(dbname="control_fixture"))
    readback = SimpleNamespace(info=SimpleNamespace(dbname="control_fixture"))

    def read_profile(connection, instance_id):
        assert instance_id == video_job.INSTANCE_ID
        assert connection is (readback if not calls else admin)
        calls.append("read-profile")
        return deepcopy(current)

    def initialize(*args):
        calls.append("initialize-schema")
        current["revision"] = "concurrent-revision"

    def forbidden(*args, **kwargs):
        pytest.fail("profile or job write must not happen after scope/revision failure")

    workflow = {"fixture": {}}
    backend = SimpleNamespace(
        base_url="http://comfyui:8188",
        configuration=lambda: workflow,
        prepare=lambda *_: {"6": {"inputs": {"text": "fixture"}}},
        binding_hash="0" * 64,
        client=SimpleNamespace(close=lambda: None),
    )
    monkeypatch.setattr(comfy, "ComfyUI", lambda _: backend)
    monkeypatch.setattr(Settings, "load", lambda _: None)
    monkeypatch.setattr(video_job, "load_job", lambda *args, **kwargs: None)
    monkeypatch.setattr(video_job, "_selection_binding", lambda *args, **kwargs: binding)
    monkeypatch.setattr(video_job, "verify_video_inputs",
                        lambda **kwargs: (SimpleNamespace(workflow_sha256=fingerprint(workflow)), workflow, {}))
    monkeypatch.setattr(video_job, "get_current_profile", read_profile)
    monkeypatch.setattr(video_job, "initialize", initialize)
    monkeypatch.setattr(video_job, "_grant_isolated_media_role", lambda *args: calls.append("grant"))
    monkeypatch.setattr(video_job, "apply_profile_command", forbidden)
    monkeypatch.setattr(video_job, "prepare_job", forbidden)
    reason = "TREND_VIDEO_PROFILE_REVISION_MISMATCH" if race else "TREND_VIDEO_PROFILE_SCOPE_INVALID"
    with pytest.raises(ValueError, match=reason):
        video_job.prepare_selected_video_job(
            trend_connection=trend, jobs_connection=jobs, jobs_admin_connection=admin,
            control_connection=readback, instance_id=video_job.INSTANCE_ID,
            selection_id=video_job.SELECTION_ID,
            request_id="trend-glass-video-" + video_job.SELECTION_ID.removeprefix("selection-"),
            fixture_root=TREND_FIXTURE, fixture_dir=TREND_FIXTURE, editorial_root=ROOT,
            pin_path=WAN / "pin.json", workflow_path=WAN / "workflow.json",
            sources_lock_path=WAN / "sources.lock.json", now=NOW)
    expected = ["read-profile", "initialize-schema", "grant", "read-profile"] if race else ["read-profile"]
    assert calls == expected
