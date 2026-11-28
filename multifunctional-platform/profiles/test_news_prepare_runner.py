"""Unit checks for the isolated 0.15.28 NEWS preparation role."""

from importlib.metadata import version

import pytest

from max_postiz_agent.config import AgentError
from news_prepare_runner import (
    _NoExternalEffects,
    _require_exact_base,
    _safe_result,
    _healthcheck,
    _status_is_fresh,
    _ProgressModelEditor,
    _status_is_healthy,
    prepare_one,
)


def test_prepare_role_is_pinned_to_exact_01528_source():
    _require_exact_base()
    assert version("max-postiz-agent") == "0.15.28"


def test_external_effects_are_rejected_by_the_injected_transports():
    no_effects = _NoExternalEffects()
    for name, args in (("publish", ("destination", "text")),
                       ("create_post", ({"body": "synthetic"},)),
                       ("schedule", ("draft", "target", 123))):
        with pytest.raises(AgentError, match="NEWS_PREPARE_EXTERNAL_EFFECT_FORBIDDEN"):
            getattr(no_effects, name)(*args)


def test_worker_result_allowlist_drops_private_and_unexpected_fields():
    result = _safe_result({"state": "completed", "observation_id": "synthetic-observation",
                           "draft_id": "draft-id", "draft_revision": 1,
                           "draft_sha256": "a" * 64, "publishable": False,
                           "source_url": "https://private.invalid/item", "text": "private"})
    assert result == {"state": "completed", "observation_id": "synthetic-observation",
                      "draft_id": "draft-id", "draft_revision": 1,
                      "draft_sha256": "a" * 64, "publishable": False}
    assert _safe_result({"state": "../etc/passwd", "secret": "never"}) == {"state": "unknown"}


def test_worker_result_preserves_only_bounded_configuration_reason():
    assert _safe_result({"state": "blocked_configuration",
                         "error_code": "NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED",
                         "source_url": "https://private.invalid"}) == {
        "state": "blocked_configuration",
        "error_code": "NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED",
    }


def test_worker_health_is_not_ready_without_a_database_leader_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv("EDITORIAL_PREPARE_STATUS_FILE", str(tmp_path / "status.json"))
    assert _healthcheck(tmp_path) is False


def test_health_status_requires_recent_model_or_cycle_progress():
    payload = {"version": "0.15.28", "backend_pid": 451, "phase": "model_call_started",
               "timestamp": 1000.0, "consecutive_errors": 0}
    assert _status_is_fresh(payload, now=1599, max_age=600)
    assert not _status_is_fresh(payload, now=1601, max_age=600)
    assert not _status_is_fresh({**payload, "timestamp": True}, now=1000, max_age=600)
    assert _status_is_healthy({**payload, "consecutive_errors": 2})
    assert not _status_is_healthy({**payload, "phase": "cycle_error", "consecutive_errors": 3})


def test_worker_status_counts_consecutive_cycle_errors_and_resets_on_success(tmp_path, monkeypatch):
    import json
    import news_prepare_runner

    path = tmp_path / "status.json"
    monkeypatch.setenv("EDITORIAL_PREPARE_STATUS_FILE", str(path))
    core = type("Core", (), {"editorial_leader_backend_pid": 451})()
    news_prepare_runner._write_worker_status("leader_acquired", core=core)
    for expected in (1, 2, 3):
        news_prepare_runner._write_worker_status("cycle_error")
        assert json.loads(path.read_text())["consecutive_errors"] == expected
    news_prepare_runner._write_worker_status("cycle_complete")
    assert json.loads(path.read_text())["consecutive_errors"] == 0


def test_native_editor_progress_wrapper_reports_no_model_content(monkeypatch):
    events = []
    monkeypatch.setattr("news_prepare_runner._write_worker_status", lambda phase, **_: events.append(phase))

    class Editor:
        def run(self, task_type, context):
            assert task_type == "classify" and context == {"synthetic": True}
            return {"decision": "accept"}, {"receipt": "synthetic"}

    result = _ProgressModelEditor(Editor()).run("classify", {"synthetic": True})
    assert result == ({"decision": "accept"}, {"receipt": "synthetic"})
    assert events == ["model_call_started", "model_call_completed"]


def test_duplicate_ingestion_is_terminal_without_model_retry(monkeypatch):
    import news_preview
    import news_prepare_claims
    import news_store
    import registry

    record = {"config": {"instance_id": "e3-news"}, "revision": 7}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 7, "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_: {"events": [{"observation_id": "synthetic-observation"}]})
    item = object()
    proof = {"source_id": "source-a", "evidence_sha256": "a" * 64}
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, proof))
    monkeypatch.setattr("news_prepare_runner._profile_source_binding", lambda *_: {})
    monkeypatch.setattr(news_prepare_claims, "begin_claim",
                        lambda *_args, **_kwargs: {"created": True, "claim_id": "claim"})
    transitions = []
    monkeypatch.setattr(news_prepare_claims, "transition_claim", lambda *a, **k: transitions.append(k))

    class Core:
        def __init__(self):
            self.ingest_calls = 0
            self.edit_calls = 0

        def ingest(self, *_args):
            self.ingest_calls += 1
            return 0

        def edit_story(self, *_args):
            self.edit_calls += 1
            raise AssertionError("duplicate must not be reprocessed")

    core = Core()
    result = prepare_one(core, object(), object(), instance_id="e3-news")
    assert result["state"] == "no_candidate"
    assert core.ingest_calls == 1 and core.edit_calls == 0
    assert [(row["expected_state"], row["state"]) for row in transitions] == [("claimed", "duplicate")]
    assert transitions[0]["details"]["error_code"] == "NEWS_PREPARE_INGEST_DUPLICATE"
