"""Local safety checks for preparing a private image job from one exact selection."""

from copy import deepcopy
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path

import pytest

import synthetic_trend_generation_job as job
from comfy_image_workflow_verifier import load_pin
from synthetic_trend_fixture import FIXTURE_ROOT, fixture_hashes
from validate_profiles import validate_profile


ROOT = Path(__file__).resolve().parents[1] / "deployment/e7"
GENERATION_TERMS = ROOT / "trend-synthetic-fixture/generation-terms.md"
GENERATION_TERMS_SHA256 = hashlib.sha256(GENERATION_TERMS.read_bytes()).hexdigest()
PIN = load_pin(ROOT / "sd15-image-fixture/pin.json")
WORKFLOW = json.loads((ROOT / "sd15-image-fixture/workflow.json").read_text(encoding="utf-8"))
MODEL_EVIDENCE = {"license_sha256": job.EXPECTED_LICENSE_SHA256,
                  "model_card_sha256": job.EXPECTED_MODEL_CARD_SHA256}


def _binding():
    return {
        "receipt": {"selection_id": "selection-" + "a" * 40,
                    "selection": {"selected": [{
                        "topic_id": job.EXPECTED_TOPIC_ID,
                        "topic_label": job.EXPECTED_TOPIC_LABEL,
                        "snapshot_id": "score-" + "b" * 40,
                    }] }},
        "selection": {"topic_id": job.EXPECTED_TOPIC_ID,
                      "topic_label": job.EXPECTED_TOPIC_LABEL,
                      "snapshot_id": "score-" + "b" * 40},
        "score_receipt_sha256": "c" * 64,
        "selection_receipt_sha256": "d" * 64,
        "profile_revision": "sha256:" + "e" * 64,
        "observation_ids": ["fixture-a", "fixture-b", "fixture-c"],
        "publisher_evidence_sha256": ["f" * 64, "1" * 64, "2" * 64],
        "source": {"original_sha256": fixture_hashes()["original.md"],
                   "terms_sha256": fixture_hashes()["terms.md"],
                   "generation_terms_sha256": GENERATION_TERMS_SHA256,
                   "rights_evidence_sha256": "3" * 64},
    }


def test_snapshot_is_bound_to_selection_terms_and_exact_model_pin():
    snapshot = job.build_snapshot(
        instance_id="trend-synthetic-716c658aa79c",
        request_id="trend-glass-" + "a" * 40,
        selection_binding=_binding(), pin=PIN, workflow=WORKFLOW,
        backend_binding_sha256="4" * 64, model_evidence=MODEL_EVIDENCE,
        generation_profile_revision="sha256:" + "5" * 64,
        now=datetime(2026, 11, 27, 18, 0, tzinfo=UTC),
    )
    params = snapshot["parameters"]
    assert params["selection_id"] == "selection-" + "a" * 40
    assert params["score_snapshot_id"] == "score-" + "b" * 40
    assert params["source_original_sha256"] == fixture_hashes()["original.md"]
    assert params["source_terms_sha256"] == fixture_hashes()["terms.md"]
    assert params["generation_terms_sha256"] == GENERATION_TERMS_SHA256
    assert params["source_use"] == "private_local_generation_and_visual_qa_only"
    assert params["source_external_distribution_authorized"] is False
    assert params["model_external_output_rights"] == "unknown"
    assert snapshot["model_sha256"] == job.EXPECTED_MODEL_SHA256
    assert snapshot["workflow_sha256"] == PIN.workflow_sha256
    assert snapshot["media_kind"] == "image"
    assert snapshot["parameters"]["publishable"] is False


def test_snapshot_rejects_non_fixture_instance_or_wrong_runtime():
    with pytest.raises(ValueError, match="TREND_GENERATION_RUNTIME_OR_SCOPE_INVALID"):
        job.build_snapshot(
            instance_id="news-live", request_id="trend-glass-" + "a" * 40,
            selection_binding=_binding(), pin=PIN, workflow=WORKFLOW,
            backend_binding_sha256="4" * 64, model_evidence=MODEL_EVIDENCE,
            generation_profile_revision="sha256:" + "5" * 64,
            now=datetime(2026, 11, 27, 18, 0, tzinfo=UTC),
        )


def test_terms_must_match_the_original_fixture_bytes(tmp_path):
    copied = tmp_path / "fixture"
    copied.mkdir()
    for path in FIXTURE_ROOT.iterdir():
        if path.is_file():
            (copied / path.name).write_bytes(path.read_bytes())
    terms_path = copied / "terms.md"
    terms_path.write_text("May be published anywhere.", encoding="utf-8")
    with pytest.raises(ValueError, match="TREND_GENERATION_TERMS_UNVERIFIED"):
        job._verify_local_terms(copied)


def test_profile_gate_only_enables_local_image_on_paused_fixture(monkeypatch):
    template = json.loads((Path(__file__).parent / "examples/trend-media.json").read_text())
    from synthetic_trend_fixture import build_profile

    config = build_profile(instance_id="trend-synthetic-test", source_template=template)
    before = deepcopy(config)
    current = {"config": config, "revision": "sha256:" + "6" * 64}
    writes = []
    reads = []
    admin_connection = object()
    runtime_connection = object()

    def read_profile(_connection, _instance_id):
        reads.append(_connection)
        return deepcopy(current)

    def apply(_connection, *, command_id, actor, config, expected_revision):
        assert _connection is admin_connection
        assert expected_revision == "sha256:" + "6" * 64
        assert actor == "e7-synthetic-image-test"
        writes.append((command_id, deepcopy(config)))
        current["config"] = deepcopy(config)
        current["revision"] = "sha256:" + "7" * 64
        return {"revision": current["revision"]}

    monkeypatch.setattr(job, "get_current_profile", read_profile)
    monkeypatch.setattr(job, "apply_profile_command", apply)
    revision = job.enable_private_image_generation(
        admin_connection, readback_connection=runtime_connection, instance_id="trend-synthetic-test",
        expected_source={"original_sha256": fixture_hashes()["original.md"],
                         "terms_sha256": fixture_hashes()["terms.md"],
                         "generation_terms_sha256": GENERATION_TERMS_SHA256},
        selection_id="selection-" + "a" * 40)
    assert revision == "sha256:" + "7" * 64
    assert len(writes) == 1
    assert reads == [admin_connection, admin_connection, runtime_connection]
    changed = writes[0][1]
    before["media"]["image_generation_enabled"] = True
    before["profile_options"]["synthetic_generation_terms_sha256"] = GENERATION_TERMS_SHA256
    for source in before["sources"]:
        source["rights"]["evidence_hashes"] = sorted(
            set(source["rights"]["evidence_hashes"]) | {GENERATION_TERMS_SHA256})
    assert changed == before
    validate_profile(changed)
    assert changed["state"] == "paused" and changed["approval"] == {"mode": "manual"}
    assert changed["publication"]["targets"] == []
    assert all(GENERATION_TERMS_SHA256 in source["rights"]["evidence_hashes"]
               and source["rights"]["allowed_uses"] == ["summary"]
               for source in changed["sources"])
    assert changed["media"]["video_generation_enabled"] is False


def test_profile_gate_refuses_changed_or_enabled_sources(monkeypatch):
    template = json.loads((Path(__file__).parent / "examples/trend-media.json").read_text())
    from synthetic_trend_fixture import build_profile

    config = build_profile(instance_id="trend-synthetic-test", source_template=template)
    config["sources"][0]["enabled"] = True
    monkeypatch.setattr(job, "get_current_profile", lambda *_: {
        "config": config, "revision": "sha256:" + "6" * 64})
    monkeypatch.setattr(job, "apply_profile_command", lambda *_, **__: pytest.fail("unexpected write"))
    with pytest.raises(ValueError, match="TREND_GENERATION_PROFILE_SCOPE_INVALID"):
        job.enable_private_image_generation(
            object(), readback_connection=object(), instance_id="trend-synthetic-test",
            expected_source={"original_sha256": fixture_hashes()["original.md"],
                             "terms_sha256": fixture_hashes()["terms.md"],
                             "generation_terms_sha256": GENERATION_TERMS_SHA256},
            selection_id="selection-" + "a" * 40)


def test_snapshot_uses_a_deterministic_seed_for_the_same_selection():
    kwargs = dict(
        instance_id="trend-synthetic-716c658aa79c",
        request_id="trend-glass-" + "a" * 40,
        selection_binding=_binding(), pin=PIN, workflow=WORKFLOW,
        backend_binding_sha256="4" * 64, model_evidence=MODEL_EVIDENCE,
        generation_profile_revision="sha256:" + "5" * 64,
        now=datetime(2026, 11, 27, 18, 0, tzinfo=UTC),
    )
    assert job.build_snapshot(**kwargs)["seed"] == job.build_snapshot(**kwargs)["seed"]
