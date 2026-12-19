"""Unit checks for the isolated 0.15.28 NEWS preparation role."""

from importlib.metadata import version
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus

from max_postiz_agent.config import AgentError, fingerprint
from news_prepare_runner import (
    _NoExternalEffects,
    _require_exact_base,
    _require_prepare_database_layout,
    _safe_result,
    _healthcheck,
    _status_is_fresh,
    _ProgressModelEditor,
    _status_is_healthy,
    _language_check_receipt,
    _translation_mode_block_reason,
    prepare_one,
)


EVENT_CONNECTION = SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))


def _layout_fixture(monkeypatch, *, hub_endpoint="172.28.1.2", news_login="nrt_news_fixture",
                    hub_login="news_prep_news_fixture", unsafe_role=None, extra_grant=None):
    import news_prepare_hub_role
    import news_prepare_runner
    import news_prepare_schema

    checks = []
    checked_hub = []
    expected_database = "news_fixture_editorial"
    instance = "news-fixture"
    news_identity = (expected_database, 42, "172.28.1.2", 5432, "server-start")
    hub_identity = (expected_database, 42, hub_endpoint, 5432, "server-start")

    class EventsCursor:
        def execute(self, query, parameters=None):
            if query == news_prepare_runner._PREPARATION_DB_IDENTITY_SQL:
                self.row = (*news_identity, news_login, news_login)
            elif query == news_prepare_runner._OWN_SCHEMA_GRANTS_SQL:
                checks.append(parameters)
                schema, _role = parameters
                contract = (news_prepare_schema.news_prepare_grant_contract() if schema == "editorial_news"
                            else news_prepare_hub_role.hub_prepare_grant_contract())
                tables, columns, sequences = contract
                self.rows = []
                for table, table_grants in tables.items():
                    for column in set(columns.get(table, {})) | {"placeholder"}:
                        col_grants = (set(table_grants) & {"SELECT", "INSERT"}) | columns.get(table, {}).get(column, set())
                        self.rows.append((table, "r", column, table_grants, col_grants))
                for sequence, grants in sequences.items():
                    self.rows.append((sequence, "S", None, grants, set()))
                if extra_grant is not None and extra_grant[0] == schema:
                    self.rows.append(extra_grant[1:])
            else:
                assert query == news_prepare_runner._SHARED_ROLE_PRIVILEGES_SQL
                checks.append(parameters)
                self.row = (parameters[-1] != unsafe_role,)

        def fetchone(self):
            return self.row

        def fetchall(self):
            return self.rows

    def hub_execute(query):
        assert str(query) == news_prepare_runner._PREPARATION_DB_IDENTITY_SQL
        return SimpleNamespace(one_or_none=lambda: (*hub_identity, hub_login, hub_login))

    events = SimpleNamespace(info=SimpleNamespace(dbname=expected_database),
                             cursor=lambda: nullcontext(EventsCursor()))
    hub = SimpleNamespace(engine=SimpleNamespace(url=SimpleNamespace(database=expected_database),
                          connect=lambda: nullcontext(SimpleNamespace(execute=hub_execute))))
    control = SimpleNamespace(info=SimpleNamespace(dbname="editorial_control"))
    monkeypatch.setattr(news_prepare_hub_role, "require_hub_prepare_role",
                        lambda *args: checked_hub.append(args))
    monkeypatch.setenv("EDITORIAL_NEWS_PREPARE_DATABASE_LAYOUT", "shared_instance")
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    return (control, events, hub, instance), checks, checked_hub


def test_shared_production_layout_checks_opposing_schema_grants_and_existing_hub_guards(monkeypatch):
    args, checks, checked_hub = _layout_fixture(monkeypatch)
    _require_prepare_database_layout(*args)
    assert checks == [
        ("editorial_news", "public", "nrt_news_fixture"),
        ("public", "editorial_news", "news_prep_news_fixture"),
        ("editorial_news", "nrt_news_fixture"),
        ("public", "news_prep_news_fixture"),
    ]
    assert checked_hub == [(args[2], args[3])]


@pytest.mark.parametrize("change", [
    {"hub_endpoint": "172.28.1.3"},
    {"news_login": "npoll_news_fixture"},
    {"hub_login": "owner"},
])
def test_shared_production_layout_rejects_wrong_endpoint_or_login(monkeypatch, change):
    args, checks, checked_hub = _layout_fixture(monkeypatch, **change)
    with pytest.raises(RuntimeError, match="NEWS_PREPARE_SHARED_DATABASE_IDENTITY_INVALID"):
        _require_prepare_database_layout(*args)
    assert not checks and not checked_hub


@pytest.mark.parametrize("role", ["nrt_news_fixture", "news_prep_news_fixture"])
def test_shared_production_layout_fails_closed_for_either_unsafe_role(monkeypatch, role):
    args, checks, checked_hub = _layout_fixture(monkeypatch, unsafe_role=role)
    with pytest.raises(RuntimeError, match="NEWS_PREPARE_SHARED_DATABASE_PRIVILEGES_UNSAFE"):
        _require_prepare_database_layout(*args)
    assert checks[-1][-1] == role and not checked_hub


@pytest.mark.parametrize("extra_grant", [
    ("public", "hub_approvals", "r", "id", set(), {"UPDATE"}),
    ("public", "hub_dispatches", "r", "id", {"INSERT"}, {"INSERT"}),
    ("editorial_news", "source_observations", "r", "payload", {"SELECT"}, {"SELECT", "UPDATE"}),
    ("editorial_news", "observations", "r", "id", {"SELECT", "SELECT WITH GRANT OPTION"}, {"SELECT"}),
    ("editorial_news", "extra_sequence", "S", None, {"UPDATE"}, set()),
])
def test_shared_production_layout_rejects_extra_effective_own_schema_grants(monkeypatch, extra_grant):
    args, checks, checked_hub = _layout_fixture(monkeypatch, extra_grant=extra_grant)
    with pytest.raises(RuntimeError, match="NEWS_PREPARE_SHARED_DATABASE_GRANTS_MISMATCH"):
        _require_prepare_database_layout(*args)
    assert checks[-1][0] == extra_grant[0] and not checked_hub


def test_prepare_uses_three_distinct_databases_unless_shared_layout_enabled(monkeypatch):
    args, checks, checked_hub = _layout_fixture(monkeypatch)
    monkeypatch.delenv("EDITORIAL_NEWS_PREPARE_DATABASE_LAYOUT")
    with pytest.raises(RuntimeError, match="NEWS_PREPARE_DATABASES_NOT_ISOLATED"):
        _require_prepare_database_layout(*args)
    args[2].engine.url.database = "fixture_hub_database"
    _require_prepare_database_layout(*args)
    assert not checks and not checked_hub


def test_postgres_commits_attempt_before_model_and_preserves_unknown_after_failure(monkeypatch):
    from contextlib import nullcontext
    import os
    from uuid import uuid4

    import psycopg

    import news_prepare_runner
    import news_preview
    import news_store
    import registry
    from news_prepare_claims import read_claim

    dsn = os.getenv("EDITORIAL_NEWS_TEST_DSN")
    if not dsn:
        pytest.skip("isolated NEWS claims PostgreSQL unavailable")
    identity = registry.validate_disposable_test_database(
        dsn, disposable_marker=os.getenv("EDITORIAL_CONTROL_TEST_DISPOSABLE", ""),
    )
    if identity["dbname"] != "editorial_news_claims_test":
        pytest.skip("dedicated editorial_news_claims_test database required")

    instance = "news-attempt-" + uuid4().hex[:8]
    revision = "sha256:" + "a" * 64
    scope = {"instance_id": instance, "observation_id": "test-observation"}
    candidate = {"observation_id": scope["observation_id"], "source_id": "feed-00"}
    profile = {"instance_id": instance, "profile": "news", "topics": {"languages": ["ru"]},
               "pipeline": {"translation": "none", "independent_review": "required"}}
    item = SimpleNamespace(language="ru", title="Тест", text="Синтетический текст")
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: {"config": profile, "revision": revision})
    monkeypatch.setattr(registry, "get_source_polling_activation", lambda *_: {
        "state": "polling", "profile_revision": revision, "source_ids": ["feed-00"],
    })
    monkeypatch.setattr(news_store, "read_event_digest", lambda *_, **_kwargs: {"events": [candidate]})
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (
        item, {"source_id": "feed-00", "evidence_sha256": "b" * 64},
    ))
    monkeypatch.setattr(news_prepare_runner, "_profile_source_binding", lambda *_: None)
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission",
                        lambda *_: {"allowed": True, "state": "disabled"})

    calls = []

    def observe_then_fail(task, _context):
        calls.append(task)
        with psycopg.connect(dsn, autocommit=True) as observer:
            claim = read_claim(observer, **scope)
            assert claim is not None and claim["state"] == "claimed"
            assert claim["profile_revision"] == revision
        raise AgentError("OPENCODE_PROVIDER_UNAVAILABLE")

    core = SimpleNamespace(editor=SimpleNamespace(run=observe_then_fail),
                           db=SimpleNamespace(session=SimpleNamespace(begin=nullcontext)))
    with psycopg.connect(dsn, autocommit=True) as events:
        news_store.initialize(events)
        with events.transaction(), pytest.raises(RuntimeError, match="TRANSACTION_NOT_INDEPENDENT"):
            prepare_one(core, None, events, **scope)
        with pytest.raises(AgentError, match="OPENCODE_PROVIDER_UNAVAILABLE"):
            prepare_one(core, None, events, **scope)
    with psycopg.connect(dsn, autocommit=True) as after_restart:
        assert read_claim(after_restart, **scope)["state"] == "blocked_unknown"
        assert prepare_one(core, None, after_restart, **scope)["state"] == "no_candidate"
    assert calls == ["language"]


def _valid_language_usage(context, result):
    files = {name: "a" * 64 for name in {
        "intent.json", "session.json", "create.json", "create.raw", "response.json",
        "response.raw", "validated.json",
    }}
    completion = {
        "contract": "opencode-completed-generation-v1",
        "directory": "data/opencode-requests/123e4567-e89b-12d3-a456-426614174000",
        "prompt_sha256": "b" * 64,
        "text_sha256": "c" * 64,
        "files": files,
    }
    return {
        "model": "proxmox/qwen35-9b",
        "context_sha256": fingerprint(context),
        "result_sha256": fingerprint(result),
        "native_completion": completion,
    }


def test_language_receipt_validates_model_context_result_and_native_completion():
    context = {"expected_language": "ru", "title": "Научное событие", "text": "Текст"}
    result = {"language": "ru", "confidence": 0.95, "reason_code": "RU_CONFIRMED"}
    usage = _valid_language_usage(context, result)

    receipt = _language_check_receipt(
        result, usage, expected_model="proxmox/qwen35-9b", context=context,
    )

    assert receipt == {**result, "model": "proxmox/qwen35-9b",
                       "context_sha256": usage["context_sha256"],
                       "result_sha256": usage["result_sha256"],
                       "native_completion": usage["native_completion"]}


@pytest.mark.parametrize("corruption, error_code", [
    ("model", "NEWS_LANGUAGE_EVIDENCE_INVALID"),
    ("context_sha256", "NEWS_LANGUAGE_EVIDENCE_INVALID"),
    ("result_sha256", "NEWS_LANGUAGE_EVIDENCE_INVALID"),
    ("missing_completion", "NEWS_LANGUAGE_EVIDENCE_INVALID"),
    ("completion_file", "NEWS_LANGUAGE_EVIDENCE_INVALID"),
    ("reason_code", "NEWS_LANGUAGE_CLASSIFICATION_INVALID"),
])
def test_language_receipt_rejects_unbound_or_incomplete_evidence(corruption, error_code):
    context = {"expected_language": "ru", "title": "Научное событие", "text": "Текст"}
    result = {"language": "ru", "confidence": 0.99, "reason_code": "RU_CONFIRMED"}
    usage = _valid_language_usage(context, result)
    if corruption == "model":
        usage["model"] = "proxmox/other"
    elif corruption == "context_sha256":
        usage["context_sha256"] = "d" * 64
    elif corruption == "result_sha256":
        usage["result_sha256"] = "e" * 64
    elif corruption == "missing_completion":
        usage.pop("native_completion")
    elif corruption == "completion_file":
        usage["native_completion"]["files"].pop("response.raw")
    elif corruption == "reason_code":
        result["reason_code"] = "MIXED"
        usage["result_sha256"] = fingerprint(result)

    with pytest.raises(RuntimeError, match=error_code):
        _language_check_receipt(result, usage, expected_model="proxmox/qwen35-9b", context=context)


@pytest.fixture(autouse=True)
def persisted_language_checks(monkeypatch):
    import news_prepare_claims

    rows = []
    monkeypatch.setattr(
        news_prepare_claims, "record_language_check",
        lambda *_args, **kwargs: rows.append(kwargs["receipt"]) or "recorded",
    )
    return rows


def test_prepare_role_is_pinned_to_exact_01528_source():
    _require_exact_base()
    assert version("max-postiz-agent") == "0.15.28"


def _read_only_prepared_state(monkeypatch, *, body, claim_text, quote, conflict=False):
    from contextlib import nullcontext

    import news_prepare_runner
    import news_review_evidence
    from max_postiz_agent.config import fingerprint
    from max_postiz_agent.db import Material, Draft, DraftRevision

    material_id = "material-news-ru-fixture"
    story_id = "story-news-ru-fixture"
    config_id = "d" * 64
    source_text = (
        "Российская команда обсерватории несколько месяцев изучала атмосферу далёкой планеты. "
        "По итогам наблюдений спектр планеты показывает признаки водяного пара. "
        "Учёные подчеркнули, что результаты пока не подтверждают наличие жизни "
        "и требуют дальнейших наблюдений."
    )
    source_url = "https://example.invalid/news/ru-fixture"
    material = Material(
        id=material_id, source_id="fixture-source", external_id="fixture-item",
        story_id=story_id, title="Российская команда изучила атмосферу далёкой планеты",
        text=source_text, url=source_url, text_hash=fingerprint(source_text),
        published_at=1796144744.0, language="ru",
    )
    candidate = {
        "title": "Наблюдения выявили признаки водяного пара",
        "body": body,
        "language": "ru",
        "source_ids": [material_id],
        "decision": "accept",
        "reason_codes": [],
        "claims": [{"text": claim_text, "material_id": material_id, "quote": quote}],
        "confidence": 0.9,
        "payload": {},
    }
    current = {**candidate, "checks": []}
    draft = SimpleNamespace(
        id="draft-news-ru-fixture", story_id=story_id, config_id=config_id,
        revision=1, current=current, state="approved",
    )
    revision = SimpleNamespace(payload=current)

    class Session:
        def get(self, model, _key):
            if model is Draft:
                return draft
            if model is DraftRevision:
                return revision
            if model is Material:
                return material
            raise AssertionError(f"unexpected model lookup: {model}")

        def scalars(self, _statement):
            return SimpleNamespace(one=lambda: revision)

    channel = {"publication": {"max_chars": 4000}, "exclude_topics": []}
    core = SimpleNamespace(
        db=SimpleNamespace(session=lambda: nullcontext(Session())),
        settings=SimpleNamespace(hash=config_id, channel=lambda _channel_id: channel),
    )
    generation_checks = []
    monkeypatch.setattr(
        news_review_evidence, "check_generation_rows",
        lambda _session, _settings, _candidate, _material, _channel, **kwargs:
            generation_checks.append(kwargs),
    )
    if conflict:
        def conflicting_verdict(*args, **kwargs):
            raise news_review_evidence.ReviewWithIssues("NEWS_REVIEW_DECISION_INVALID")
        monkeypatch.setattr(news_review_evidence, "check_generation_rows", conflicting_verdict)
    result = news_prepare_runner._verify_prepared_draft(
        core, draft.id, story_id, material_id, russian_only=True,
    )
    return result, candidate, material, channel, generation_checks


def test_russian_source_reprint_is_fail_closed_with_explicit_reason(monkeypatch):
    from max_postiz_agent.editorial import validate_draft
    from news_review_evidence import reprints_news_source

    source = (
        "Российская команда обсерватории несколько месяцев изучала атмосферу далёкой планеты. "
        "По итогам наблюдений спектр планеты показывает признаки водяного пара. "
        "Учёные подчеркнули, что результаты пока не подтверждают наличие жизни "
        "и требуют дальнейших наблюдений."
    )
    url = "https://example.invalid/news/ru-fixture"
    copied_body = source + "\nИсточник: " + url
    exact_claim = "Российская команда обсерватории несколько месяцев изучала атмосферу далёкой планеты."
    result, candidate, material, channel, generation_checks = _read_only_prepared_state(
        monkeypatch, body=copied_body, claim_text=exact_claim, quote=exact_claim,
    )

    validation_material = {key: getattr(material, key) for key in ("id", "text", "title", "url")}
    assert validate_draft(candidate, [validation_material], channel, model_verified=True) == []
    assert reprints_news_source(candidate["body"], material.text)
    assert result["state"] == "review_required"
    assert result["checks"] == ["NEWS_SOURCE_REPRINTED"]
    assert result["publishable"] is False
    assert generation_checks == [{"require_verified": False}]


def test_russian_standalone_summary_keeps_exact_claim_and_short_origin_quote(monkeypatch):
    from max_postiz_agent.editorial import validate_draft
    from news_review_evidence import reprints_news_source

    url = "https://example.invalid/news/ru-fixture"
    claim = "Наблюдения выявили в спектре далёкой планеты признаки водяного пара"
    quote = "спектр планеты показывает признаки водяного пара."
    summary = claim + ". Жизнь пока не подтверждена; нужны дальнейшие наблюдения.\nИсточник: " + url
    result, candidate, material, channel, generation_checks = _read_only_prepared_state(
        monkeypatch, body=summary, claim_text=claim, quote=quote,
    )

    assert claim in candidate["body"]
    assert quote in material.text and len(quote) < len(material.text)
    assert material.url in candidate["body"]
    assert len(candidate["body"]) < len(material.text)
    validation_material = {key: getattr(material, key) for key in ("id", "text", "title", "url")}
    assert validate_draft(candidate, [validation_material], channel, model_verified=True) == []
    assert not reprints_news_source(candidate["body"], material.text)
    assert result["state"] == "ready"
    assert result["checks"] == []
    assert result["publishable"] is False
    assert generation_checks == [{"require_verified": True}]
    conflict, *_ = _read_only_prepared_state(
        monkeypatch, body=summary, claim_text=claim, quote=quote, conflict=True,
    )
    assert conflict["state"] == "review_required"
    assert conflict["publishable"] is False
    assert conflict["checks"] == ["NEWS_REVIEW_HAS_ISSUES"]
    assert conflict["draft_revision"] == 1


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


def test_translation_mode_mismatch_fails_closed():
    ru_profile = {"profile": "news", "topics": {"languages": ["ru"]},
                  "pipeline": {"translation": "none", "independent_review": "required"}}
    assert _translation_mode_block_reason(ru_profile, "required") == \
        "NEWS_RU_NO_TRANSLATION_RUNTIME_REQUIRED"
    assert _translation_mode_block_reason(ru_profile, "none") is None
    assert _translation_mode_block_reason(
        {**ru_profile, "topics": {"languages": ["ru", "en"]}}, "none"
    ) == "NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED"


def test_prepare_blocks_runtime_profile_mismatch_before_activation(monkeypatch):
    import registry

    record = {"config": {"instance_id": "news-ru", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 3}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)

    def activation_must_not_run(*_):
        raise AssertionError("mode mismatch must block before activation lookup")

    monkeypatch.setattr(registry, "get_source_polling_activation", activation_must_not_run)
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "required")
    result = prepare_one(object(), object(), EVENT_CONNECTION, instance_id="news-ru")
    assert result == {"state": "blocked_configuration",
                      "error_code": "NEWS_RU_NO_TRANSLATION_RUNTIME_REQUIRED",
                      "instance_id": "news-ru", "profile_revision": 3}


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
    assert not _status_is_healthy({**payload, "phase": "configuration_blocked", "consecutive_errors": 0})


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

    result = _ProgressModelEditor(Editor(), lambda: events.append("leader_checked")).run(
        "classify", {"synthetic": True},
    )
    assert result == ({"decision": "accept"}, {"receipt": "synthetic"})
    assert events == ["leader_checked", "model_call_started", "leader_checked", "model_call_completed"]


@pytest.mark.parametrize("lose_after_call", [False, True])
def test_native_editor_fails_closed_when_worker_loses_leadership(monkeypatch, lose_after_call):
    states = []
    model_calls = []
    monkeypatch.setattr("news_prepare_runner._write_worker_status", lambda phase, **_: states.append(phase))

    def check_leader():
        if not lose_after_call or model_calls:
            raise AgentError("EDITORIAL_LEADERSHIP_LOST")

    editor = SimpleNamespace(run=lambda *_: model_calls.append("language"))
    with pytest.raises(AgentError, match="EDITORIAL_LEADERSHIP_LOST"):
        _ProgressModelEditor(editor, check_leader).run("language", {})
    assert model_calls == (["language"] if lose_after_call else [])
    assert states == (["model_call_started", "model_call_failed"] if lose_after_call else [])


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
                        lambda *_, **_kwargs: {"events": [{"observation_id": "synthetic-observation",
                                                 "source_id": "source-a"}]})
    from types import SimpleNamespace
    item = SimpleNamespace(language="ru", title="Тестовая новость",
                           text="Российская команда сообщила о событии сегодня.")
    proof = {"source_id": "source-a", "evidence_sha256": "a" * 64}
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, proof))
    monkeypatch.setattr("news_prepare_runner._profile_source_binding", lambda *_: {})
    monkeypatch.setattr(news_prepare_claims, "begin_claim",
                        lambda *_args, **_kwargs: {"created": True, "claim_id": "claim"})
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_args, **_kwargs: None)
    transitions = []
    monkeypatch.setattr(news_prepare_claims, "transition_claim", lambda *a, **k: transitions.append(k))
    monkeypatch.setattr("news_prepare_runner._language_check_receipt",
                        lambda result, usage, **_: {"language": result["language"], "confidence": 0.99,
                            "reason_code": "RU_CONFIRMED", "model": usage,
                            "context_sha256": "a" * 64, "result_sha256": "b" * 64,
                            "native_completion": {"fixture": True}})

    class Core:
        def __init__(self):
            self.ingest_calls = 0
            self.edit_calls = 0
            self.editor = type("Editor", (), {"run": lambda _self, task, _context:
                ({"language": "ru", "confidence": 0.99, "reason_code": "RU_CONFIRMED"},
                 "proxmox/qwen35-9b" if task == "language" else "proxmox/qwen25-coder-7b")})()

        def ingest(self, *_args, record_poll_cursor, pinned_title_review):
            assert record_poll_cursor is False
            assert pinned_title_review is False
            self.ingest_calls += 1
            return 0

        def edit_story(self, *_args):
            self.edit_calls += 1
            raise AssertionError("duplicate must not be reprocessed")

    core = Core()
    result = prepare_one(core, object(), EVENT_CONNECTION, instance_id="e3-news")
    assert result["state"] == "no_candidate"
    assert core.ingest_calls == 1 and core.edit_calls == 0
    assert [(row["expected_state"], row["state"]) for row in transitions] == [("claimed", "duplicate")]
    assert transitions[0]["details"]["error_code"] == "NEWS_PREPARE_INGEST_DUPLICATE"


def test_model_language_disagreement_fences_claim_before_ingestion(monkeypatch, persisted_language_checks):
    import news_preview
    import news_prepare_claims
    import news_store
    import registry
    from types import SimpleNamespace

    observation_id = "synthetic-language-check"
    record = {"config": {"instance_id": "e3-news", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 7}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 7, "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": observation_id, "source_id": "source-a"}]})
    item = SimpleNamespace(language="ru", title="Смешанная лента", text="Текст с mixed English content.")
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, {
        "source_id": "source-a", "evidence_sha256": "a" * 64}))
    monkeypatch.setattr("news_prepare_runner._profile_source_binding", lambda *_: {})
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    claim = {"created": True, "claim_id": "claim-language"}
    monkeypatch.setattr(news_prepare_claims, "begin_claim", lambda *_a, **_k: claim)
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_a, **_k: None)
    transitions = []
    monkeypatch.setattr(news_prepare_claims, "transition_claim", lambda *_a, **kwargs: transitions.append(kwargs))
    monkeypatch.setattr("news_prepare_runner._language_check_receipt",
                        lambda result, usage, **_: {"language": result["language"],
                            "confidence": result["confidence"], "reason_code": result["reason_code"],
                            "model": usage, "context_sha256": "a" * 64, "result_sha256": "b" * 64,
                            "native_completion": {"fixture": True}})

    class Core:
        ingest_calls = 0
        edit_calls = 0
        def __init__(self):
            self.editor = type("Editor", (), {"run": lambda _self, task, _context:
                (({"language": "ru", "confidence": 0.99, "reason_code": "RU_CONFIRMED"},
                  "proxmox/qwen35-9b") if task == "language" else
                 ({"language": "mixed", "confidence": 0.99, "reason_code": "MIXED"},
                  "proxmox/qwen25-coder-7b"))})()
        def ingest(self, *_a, record_poll_cursor, pinned_title_review):
            assert record_poll_cursor is False
            assert pinned_title_review is False
            self.ingest_calls += 1
            raise AssertionError("unconfirmed language must not enter ingestion")
        def edit_story(self, *_a):
            self.edit_calls += 1
            raise AssertionError("unconfirmed language must not create a draft")

    core = Core()
    result = prepare_one(core, object(), EVENT_CONNECTION, instance_id="e3-news")
    assert result == {"state": "review_required", "observation_id": observation_id,
                      "error_code": "NEWS_RU_MODEL_LANGUAGE_UNCONFIRMED"}
    assert core.ingest_calls == core.edit_calls == 0
    assert [(row["expected_state"], row["state"]) for row in transitions] == [("claimed", "review_required")]
    assert [row["model"] for row in persisted_language_checks] == [
        "proxmox/qwen35-9b", "proxmox/qwen25-coder-7b",
    ]
    assert "language_checks" not in transitions[0]["details"]


@pytest.mark.parametrize("confidence, expected_state", [(0.95, "ready"), (0.949, "review_required")])
def test_russian_worker_checks_language_confidence_boundary_before_ingestion(
        monkeypatch, persisted_language_checks, confidence, expected_state):
    import contextlib
    import news_preview
    import news_prepare_claims
    import news_prepare_runner
    import news_store
    import registry
    from types import SimpleNamespace

    observation_id = "synthetic-russian-worker-success"
    record = {"config": {"instance_id": "e3-news", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 11}
    item = SimpleNamespace(language="ru", title="Российская обсерватория начала наблюдения",
                           text="Российская команда сообщила о начале наблюдений на новой площадке и проверит результаты сегодня.",
                           external_id="synthetic-ru-1", url="https://fixture.invalid/news/1")
    proof = {"source_id": "source-a", "evidence_sha256": "a" * 64}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 11, "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": "other-observation", "source_id": "source-a"},
                                               {"observation_id": observation_id, "source_id": "source-a"}]})
    previewed = []
    monkeypatch.setattr(news_preview, "preview_news_item",
                        lambda _events, _record, _revision, ident: (previewed.append(ident) or (item, proof)))
    monkeypatch.setattr(news_prepare_runner, "_profile_source_binding", lambda *_: {})
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    claim = {"created": True, "claim_id": "claim-success"}
    monkeypatch.setattr(news_prepare_claims, "begin_claim", lambda *_a, **_k: claim)
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_a, **_k: None)
    transitions = []
    monkeypatch.setattr(news_prepare_claims, "transition_claim",
                        lambda *_a, **kwargs: transitions.append(kwargs))
    monkeypatch.setattr(news_prepare_runner, "_language_check_receipt",
                        lambda result, usage, **_: {"language": result["language"],
                            "confidence": result["confidence"], "reason_code": result["reason_code"],
                            "model": usage, "context_sha256": "a" * 64, "result_sha256": "b" * 64,
                            "native_completion": {"fixture": True}})
    calls = []
    receipts = {
        "language": ({"language": "ru", "confidence": confidence, "reason_code": "RU_CONFIRMED"},
                     "proxmox/qwen35-9b"),
        "language_review": ({"language": "ru", "confidence": confidence, "reason_code": "RU_CONFIRMED"},
                             "proxmox/qwen25-coder-7b"),
    }

    class Editor:
        def run(self, task, _context):
            calls.append(task)
            assert task in receipts, "translate and unplanned model tasks are forbidden in RU mode"
            if task == "language":
                assert persisted_language_checks == [], "first model must start before any receipt exists"
            else:
                assert [row["model"] for row in persisted_language_checks] == [
                    "proxmox/qwen35-9b",
                ], "Qwen receipt must be durable before the independent reviewer runs"
            return receipts[task]

    class FakeColumn:
        def __eq__(self, _other):
            return True

    class FakeMaterial:
        source_id = external_id = url = title = text = FakeColumn()
        story_id = "story-success"

    class FakeSelect:
        def where(self, *_args):
            return self

    class FakeSession:
        def scalars(self, _query):
            return SimpleNamespace(one=lambda: FakeMaterial())

    import sqlalchemy
    import max_postiz_agent.db
    monkeypatch.setattr(sqlalchemy, "select", lambda *_args: FakeSelect())
    monkeypatch.setattr(max_postiz_agent.db, "Material", FakeMaterial)
    monkeypatch.setattr(news_prepare_runner, "_mark_hub_job_attempt",
                        lambda *_a, **_k: {"job_id": "job-success", "material_id": "material-success",
                                           "state": "claimed"})
    monkeypatch.setattr(news_prepare_runner, "_verify_prepared_draft",
                        lambda *_a, **_k: {"state": "ready", "draft_id": "draft-success", "draft_revision": 1,
                                     "draft_sha256": "c" * 64, "checks": [], "publishable": False})
    monkeypatch.setattr(news_prepare_runner, "_finish_hub_job", lambda *_a, **_k: None)

    class Core:
        editor = Editor()
        db = SimpleNamespace(session=lambda: contextlib.nullcontext(FakeSession()))
        ingest_calls = 0
        def ingest(self, _source, items, *, record_poll_cursor, pinned_title_review):
            assert record_poll_cursor is False
            assert pinned_title_review is False
            self.ingest_calls += 1
            assert [row["model"] for row in persisted_language_checks] == [
                "proxmox/qwen35-9b", "proxmox/qwen25-coder-7b",
            ], "both exact native receipts must be durable before Hub ingestion"
            calls.append("ingest")
            assert items == [item]
            return 1
        def edit_story(self, channel, story_id):
            calls.append("draft")
            assert (channel, story_id) == ("main", "story-success")
            return "draft-success"

    result = news_prepare_runner.prepare_one(Core(), object(), EVENT_CONNECTION, instance_id="e3-news",
                                            observation_id=observation_id)
    assert previewed == [observation_id]
    assert len(persisted_language_checks) == 2
    if expected_state == "ready":
        assert result["state"] == "ready" and result["draft_id"] == "draft-success"
        assert calls == ["language", "language_review", "ingest", "draft"]
        assert [(row["expected_state"], row["state"]) for row in transitions] == [
            ("claimed", "bound"), ("bound", "model_started"), ("model_started", "completed")]
        assert "language_checks" not in transitions[0]["details"]
        assert all(row["details"].get("result", {}).get("publishable") is False
                   for row in transitions[-1:])
    else:
        assert result == {"state": "review_required", "observation_id": observation_id,
                          "error_code": "NEWS_RU_MODEL_LANGUAGE_UNCONFIRMED"}
        assert calls == ["language", "language_review"]
        assert transitions == [{"instance_id": "e3-news", "observation_id": observation_id,
                                "claim_id": "claim-success", "expected_state": "claimed",
                                "state": "review_required",
                                "details": {"error_code": "NEWS_RU_MODEL_LANGUAGE_UNCONFIRMED"}}]


@pytest.mark.parametrize("failure_task", ["language", "language_review"])
def test_russian_worker_model_failure_is_unknown_and_never_retried(
        monkeypatch, persisted_language_checks, failure_task):
    import contextlib
    import news_preview
    import news_prepare_claims
    import news_prepare_runner
    import news_store
    import registry
    from types import SimpleNamespace

    observation_id = "synthetic-russian-model-unknown"
    record = {"config": {"instance_id": "e3-news", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 12}
    item = SimpleNamespace(language="ru", title="Российская обсерватория объявила о наблюдениях",
                           text="Российская команда сообщила о начале наблюдений на новой площадке и проверит результаты сегодня.",
                           external_id="synthetic-ru-unknown", url="https://fixture.invalid/news/unknown")
    proof = {"source_id": "source-a", "evidence_sha256": "d" * 64}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 12, "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": observation_id, "source_id": "source-a"}]})
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, proof))
    monkeypatch.setattr(news_prepare_runner, "_profile_source_binding", lambda *_: {})
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    claim = {"claim_id": "claim-unknown", "created": True, "state": "claimed"}
    transitions = []

    def read_claim(*_args, **_kwargs):
        return None if claim["created"] else {"claim_id": claim["claim_id"], "state": claim["state"]}

    def begin_claim(*_args, **_kwargs):
        claim["created"] = False
        return {"created": True, "claim_id": claim["claim_id"], "state": "claimed"}

    def transition(*_args, **kwargs):
        claim["state"] = kwargs["state"]
        transitions.append(kwargs)

    monkeypatch.setattr(news_prepare_claims, "read_claim", read_claim)
    monkeypatch.setattr(news_prepare_claims, "begin_claim", begin_claim)
    monkeypatch.setattr(news_prepare_claims, "transition_claim", transition)
    monkeypatch.setattr(news_prepare_runner, "_language_check_receipt",
                        lambda result, usage, **_: {"language": result["language"],
                            "confidence": result["confidence"], "reason_code": result["reason_code"],
                            "model": usage, "context_sha256": "a" * 64, "result_sha256": "b" * 64,
                            "native_completion": {"fixture": True}})
    model_results = {
        "language": ("proxmox/qwen35-9b", {"language": "ru", "confidence": 0.99,
                                              "reason_code": "RU_CONFIRMED"}),
        "language_review": ("proxmox/qwen25-coder-7b", {"language": "ru", "confidence": 0.98,
                                                           "reason_code": "RU_CONFIRMED"}),
    }
    calls = []

    class Editor:
        def run(self, task, _context):
            calls.append(task)
            if task == failure_task:
                raise RuntimeError("synthetic model timeout")
            model, result = model_results[task]
            return result, model

    class FakeDB:
        session = SimpleNamespace(begin=lambda: contextlib.nullcontext(SimpleNamespace(get=lambda *_a: None)))

    class Core:
        editor = Editor()
        db = FakeDB()
        def ingest(self, *_args, record_poll_cursor, pinned_title_review):
            assert record_poll_cursor is False
            assert pinned_title_review is False
            raise AssertionError("unknown model outcome must not ingest")
        def edit_story(self, *_args):
            raise AssertionError("unknown model outcome must not draft")

    with pytest.raises(RuntimeError, match="synthetic model timeout"):
        news_prepare_runner.prepare_one(Core(), object(), EVENT_CONNECTION, instance_id="e3-news")
    assert claim["state"] == "blocked_unknown"
    expected_calls = ["language"] if failure_task == "language" else ["language", "language_review"]
    assert calls == expected_calls
    assert [row["model"] for row in persisted_language_checks] == (
        [] if failure_task == "language" else ["proxmox/qwen35-9b"])
    assert transitions[0]["state"] == "blocked_unknown"
    assert transitions[0]["details"]["error_code"] == "NEWS_PREPARATION_INTERRUPTED_UNKNOWN"

    result = news_prepare_runner.prepare_one(Core(), object(), EVENT_CONNECTION, instance_id="e3-news")
    assert result["state"] == "no_candidate"
    assert calls == expected_calls
    assert len(transitions) == 1


def test_hub_ingest_failure_keeps_both_durable_language_receipts_and_never_replays(monkeypatch,
                                                                                 persisted_language_checks):
    import contextlib
    import news_prepare_claims
    import news_prepare_runner
    import news_preview
    import news_store
    import registry
    from types import SimpleNamespace

    observation_id = "synthetic-ingest-crash-after-language-checks"
    record = {"config": {"instance_id": "e3-news", "profile": "news",
                         "topics": {"languages": ["ru"]},
                         "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 17}
    item = SimpleNamespace(language="ru", title="Российская станция подтвердила открытие",
                           text="Российская научная группа подтвердила новое наблюдение после независимой проверки данных.",
                           external_id="synthetic-ru-ingest-crash", url="https://fixture.invalid/news/crash")
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 17, "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": observation_id, "source_id": "source-a"}]})
    monkeypatch.setattr(news_preview, "preview_news_item",
                        lambda *_: (item, {"source_id": "source-a", "evidence_sha256": "f" * 64}))
    monkeypatch.setattr(news_prepare_runner, "_profile_source_binding", lambda *_: {})
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission",
                        lambda *_: {"allowed": True, "state": "disabled"})
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")

    claim = {"created": True, "claim_id": "00000000-0000-0000-0000-000000000017", "state": "claimed"}
    monkeypatch.setattr(news_prepare_claims, "read_claim",
                        lambda *_args, **_kwargs: None if claim["created"] else dict(claim))
    def begin_claim(*_args, **_kwargs):
        claim["created"] = False
        return {**claim, "created": True}

    monkeypatch.setattr(news_prepare_claims, "begin_claim", begin_claim)
    transitions = []

    def transition(_connection, **kwargs):
        claim["state"] = kwargs["state"]
        transitions.append(kwargs)

    monkeypatch.setattr(news_prepare_claims, "transition_claim", transition)
    monkeypatch.setattr(news_prepare_runner, "_language_check_receipt",
                        lambda result, usage, **_: {"language": result["language"],
                            "confidence": result["confidence"], "reason_code": result["reason_code"],
                            "model": usage, "context_sha256": "a" * 64, "result_sha256": "b" * 64,
                            "native_completion": {"fixture": True}})
    models_called = []
    model_results = {
        "language": ({"language": "ru", "confidence": 0.99, "reason_code": "RU_CONFIRMED"},
                     "proxmox/qwen35-9b"),
        "language_review": ({"language": "ru", "confidence": 0.98, "reason_code": "RU_CONFIRMED"},
                             "proxmox/qwen25-coder-7b"),
    }

    class Editor:
        def run(self, task, _context):
            models_called.append(task)
            return model_results[task]

    class Core:
        editor = Editor()
        db = SimpleNamespace(session=SimpleNamespace(begin=lambda: contextlib.nullcontext(
            SimpleNamespace(get=lambda *_args: None))))

        def ingest(self, *_args, record_poll_cursor, pinned_title_review):
            assert record_poll_cursor is False
            assert pinned_title_review is False
            assert len(persisted_language_checks) == 2
            raise RuntimeError("synthetic Hub ingest interruption")

        def edit_story(self, *_args):
            raise AssertionError("interrupted ingestion cannot create a draft")

    try:
        prepare_one(Core(), object(), EVENT_CONNECTION, instance_id="e3-news", observation_id=observation_id)
    except RuntimeError as exc:
        assert str(exc) == "synthetic Hub ingest interruption"
    else:
        pytest.fail(f"expected interrupted Hub ingestion; state={claim['state']}, models={models_called}")
    assert claim["state"] == "blocked_unknown"
    assert len(persisted_language_checks) == 2
    assert models_called == ["language", "language_review"]
    assert [(row["expected_state"], row["state"]) for row in transitions] == [
        ("claimed", "blocked_unknown"),
    ]

    result = prepare_one(Core(), object(), EVENT_CONNECTION, instance_id="e3-news", observation_id=observation_id)
    assert result["state"] == "no_candidate"
    assert models_called == ["language", "language_review"]


def test_stale_digest_entry_does_not_block_preparation_queue(monkeypatch):
    import news_prepare_claims
    import news_preview
    import news_store
    import registry

    record = {"config": {"instance_id": "e3-news", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 7}
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    monkeypatch.delenv("EDITORIAL_NEWS_RECHECK_TITLE_ID", raising=False)
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation", lambda *_: {
        "state": "polling", "profile_revision": 7, "source_ids": ["source-a"],
    })
    monkeypatch.setattr(news_store, "read_event_digest", lambda *_, **_kwargs: {"events": [
        {"observation_id": observation_id, "source_id": "source-a"}
        for observation_id in ("superseded", "next")
    ]})
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_, **__: None)
    calls = []

    def preview(*args):
        calls.append(args[3])
        code = ("NEWS_PREVIEW_OBSERVATION_UNAVAILABLE" if args[3] == "superseded"
                else "NEWS_PREVIEW_SOURCE_UNAVAILABLE")
        raise news_store.NewsStoreError(code)

    monkeypatch.setattr(news_preview, "preview_news_item", preview)
    with pytest.raises(news_store.NewsStoreError, match="NEWS_PREVIEW_SOURCE_UNAVAILABLE"):
        prepare_one(object(), object(), EVENT_CONNECTION, instance_id="e3-news")
    assert calls == ["superseded", "next"]
    with pytest.raises(news_store.NewsStoreError, match="NEWS_PREVIEW_OBSERVATION_UNAVAILABLE"):
        prepare_one(object(), object(), EVENT_CONNECTION, instance_id="e3-news", observation_id="superseded")


def test_preview_language_rejection_becomes_durable_and_is_not_retried(monkeypatch):
    import news_prepare_claims
    import news_preview
    import news_store
    import registry

    observation_id = "synthetic-observation"
    record = {"config": {"instance_id": "e3-news", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 7}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 7, "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": observation_id, "source_id": "source-a"}]})
    claims = {}
    transitions = []

    def read_claim(*_args, **_kwargs):
        return claims.get(observation_id)

    def begin_claim(*_args, **kwargs):
        claim = {"created": True, "claim_id": "claim-gate", "state": "claimed",
                 "profile_revision": kwargs["profile_revision"],
                 "evidence_sha256": kwargs["evidence_sha256"]}
        claims[observation_id] = {**claim, "created": False}
        return claim

    def transition_claim(*_args, **kwargs):
        claims[observation_id]["state"] = kwargs["state"]
        transitions.append(kwargs)

    monkeypatch.setattr(news_prepare_claims, "read_claim", read_claim)
    monkeypatch.setattr(news_prepare_claims, "begin_claim", begin_claim)
    monkeypatch.setattr(news_prepare_claims, "transition_claim", transition_claim)
    calls = []

    def rejected_preview(*_args):
        calls.append("preview")
        raise news_store.NewsStoreError("NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED")

    monkeypatch.setattr(news_preview, "preview_news_item", rejected_preview)
    monkeypatch.setattr("news_prepare_runner._profile_source_binding", lambda *_: {})
    monkeypatch.setattr("news_prepare_runner._check_new_prepare_admission",
                        lambda *_: (_ for _ in ()).throw(AssertionError(
                            "deterministic rejection claim must not be starved by capacity admission")))
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    core = object()
    first = prepare_one(core, object(), EVENT_CONNECTION, instance_id="e3-news")
    second = prepare_one(core, object(), EVENT_CONNECTION, instance_id="e3-news")
    assert first == {"state": "review_required", "observation_id": observation_id,
                     "error_code": "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED"}
    assert second == {"state": "no_candidate", "instance_id": "e3-news", "profile_revision": 7}
    assert calls == ["preview"]
    assert transitions[0]["expected_state"] == "claimed"
    assert transitions[0]["state"] == "review_required"
    assert transitions[0]["details"]["error_code"] == "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED"


def test_storage_admission_blocks_valid_new_prepare_before_claim_or_model(monkeypatch):
    import news_prepare_claims
    import news_prepare_runner
    import news_preview
    import news_store
    import registry
    from types import SimpleNamespace

    observation_id = "synthetic-storage-deferred"
    record = {"config": {"instance_id": "e3-news", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 7}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 7,
                                    "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": observation_id, "source_id": "source-a"}]})
    item = SimpleNamespace(language="ru", title="Русская новость",
                           text="Достаточно длинный синтетический текст на русском языке для проверки.")
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, {
        "source_id": "source-a", "evidence_sha256": "a" * 64}))
    monkeypatch.setattr("news_prepare_runner._profile_source_binding", lambda *_: {})
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", lambda *_: {
        "allowed": False, "state": "blocked", "reason_code": "STORAGE_ADMISSION_INPUT_UNAVAILABLE",
        "policy_id": None, "policy_revision": None,
    })
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_a, **_k: None)

    def forbidden_claim(*_args, **_kwargs):
        raise AssertionError("new claim must wait for storage admission")

    monkeypatch.setattr(news_prepare_claims, "begin_claim", forbidden_claim)
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    result = prepare_one(object(), object(), EVENT_CONNECTION, instance_id="e3-news",
                         observation_id=observation_id)
    assert result == {"state": "storage_blocked", "observation_id": observation_id,
                      "instance_id": "e3-news", "profile_revision": 7,
                      "error_code": "STORAGE_ADMISSION_INPUT_UNAVAILABLE"}


def test_active_prepare_claim_reconciliation_is_not_delayed_by_storage_gate(monkeypatch):
    import news_prepare_claims
    import news_store
    import registry

    observation_id = "synthetic-active-claim"
    record = {"config": {"instance_id": "e3-news", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 7}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 7,
                                    "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": observation_id, "source_id": "source-a"}]})
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_a, **_k: {
        "claim_id": "claim-active", "state": "model_started"})
    recovered = []
    monkeypatch.setattr(news_prepare_claims, "recover_active_claim",
                        lambda *_a, **kwargs: recovered.append(kwargs))
    monkeypatch.setattr("news_prepare_runner._check_new_prepare_admission",
                        lambda *_: (_ for _ in ()).throw(AssertionError(
                            "active durable claim recovery bypasses new-work admission")))
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    result = prepare_one(object(), object(), EVENT_CONNECTION, instance_id="e3-news")
    assert result == {"state": "blocked_unknown", "observation_id": observation_id}
    assert len(recovered) == 1 and recovered[0]["claim_id"] == "claim-active"
def test_unknown_worker_error_reports_phase_without_exception_text(capsys):
    import json
    import news_prepare_runner as runner

    try:
        raise RuntimeError("private diagnostic payload")
    except RuntimeError as error:
        runner._report_worker_error(error, phase="cycle")

    output = capsys.readouterr()
    reason = "NEWS_PREPARATION_INTERRUPTED_UNKNOWN"
    assert json.loads(output.out) == {"state": "error", "code": reason}
    assert json.loads(output.err) == {"phase": "cycle", "reason_code": reason, "runner_line": None}


def test_topic_binding_mismatch_reports_configuration_conflict():
    import news_prepare_runner as runner

    url = "https://source.example.invalid/feed"
    rights_hash = "a" * 64
    settings = SimpleNamespace(
        source=lambda _: {"endpoint": url, "channel_ids": ["main"],
                          "rights": {"evidence_ref": "sha256:" + rights_hash}},
        channel=lambda _: {"include_topics": ["old"], "exclude_topics": [],
                           "publication": {"mode": "review"}},
    )
    profile = {"profile": "news", "state": "paused", "instance_id": "news-fixture",
               "topics": {"include": ["new"], "exclude": []},
               "sources": [{"source_id": "feed-00", "url": url,
                            "rights": {"evidence_hashes": [rights_hash]}}]}
    with pytest.raises(AgentError) as caught:
        runner._profile_source_binding(
            SimpleNamespace(settings=settings), {"config": profile, "revision": "fixture"}, "feed-00",
        )
    assert runner._error_code(caught.value) == "NEWS_PREPARE_PROFILE_BINDING_MISMATCH"


def test_unknown_hub_source_does_not_starve_other_sources(monkeypatch, capsys):
    import news_prepare_claims
    import news_prepare_runner as runner
    import news_preview
    import news_store
    import registry

    record = {"config": {"instance_id": "e3-news", "profile": "news",
                         "topics": {"languages": ["ru"]},
                         "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 7}
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    monkeypatch.delenv("EDITORIAL_NEWS_RECHECK_TITLE_ID", raising=False)
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation", lambda *_: {
        "state": "polling", "profile_revision": 7, "source_ids": ["missing", "ready"]})
    rows = [{"observation_id": sid, "source_id": sid} for sid in ("missing", "ready")]
    monkeypatch.setattr(news_store, "read_event_digest", lambda *a, **kw: {"events": rows})
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *a, **kw: None)
    monkeypatch.setattr(news_prepare_claims, "begin_claim", lambda *a, **kw: pytest.fail("unexpected claim"))
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *a: (object(), {"source_id": a[3]}))
    monkeypatch.setattr(runner, "_check_new_prepare_admission",
                        lambda *_: {"allowed": False, "reason_code": "STORAGE_LIMIT"})

    def binding(_, __, source):
        if source == "missing":
            raise AgentError("UNKNOWN_SOURCE", 404)

    monkeypatch.setattr(runner, "_profile_source_binding", binding)
    result = prepare_one(object(), object(), EVENT_CONNECTION, instance_id="e3-news")
    assert result["state"] == "storage_blocked" and result["observation_id"] == "ready"
    assert "UNKNOWN_SOURCE" in capsys.readouterr().err
    rows.pop()
    for requested in (None, "missing"):
        with pytest.raises(AgentError) as err:
            prepare_one(object(), object(), EVENT_CONNECTION, instance_id="e3-news", observation_id=requested)
        assert err.value.code == "UNKNOWN_SOURCE"


def test_aif_mixed_qwen_is_diagnostic(monkeypatch, persisted_language_checks):
    monkeypatch.setenv("NEWS_RU_INPUT_DIAGNOSTIC", "1")
    import news_preview
    import news_prepare_claims
    import news_store
    import registry
    from types import SimpleNamespace

    observation_id = "synthetic-language-check"
    record = {"config": {"instance_id": "news-ru-production-vm113", "profile": "news",
                          "topics": {"languages": ["ru"]},
                          "pipeline": {"translation": "none", "independent_review": "required"}},
              "revision": 7}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation",
                        lambda *_: {"state": "polling", "profile_revision": 7, "source_ids": ["source-a"]})
    monkeypatch.setattr(news_store, "read_event_digest",
                        lambda *_, **_kwargs: {"events": [{"observation_id": observation_id, "source_id": "source-a"}]})
    item = SimpleNamespace(language="ru", title="Мокрый снег и плюсовая температура ожидаются в Петербурге", text="Температура воздуха в течение суток составит от −1 до +1 градуса.")
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, {
        "input_language_diagnostic": {"parser_signal": "ru"}, "source_id": "source-a", "evidence_sha256": "a" * 64}))
    monkeypatch.setattr("news_prepare_runner._profile_source_binding", lambda *_: {})
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    claim = {"created": True, "claim_id": "claim-language"}
    monkeypatch.setattr(news_prepare_claims, "begin_claim", lambda *_a, **_k: claim)
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_a, **_k: None)
    transitions = []
    monkeypatch.setattr(news_prepare_claims, "transition_claim", lambda *_a, **kwargs: transitions.append(kwargs))
    monkeypatch.setattr("news_prepare_runner._language_check_receipt",
                        lambda result, usage, **_: {"language": result["language"],
                            "confidence": result["confidence"], "reason_code": result["reason_code"],
                            "model": usage, "context_sha256": "a" * 64, "result_sha256": "b" * 64,
                            "native_completion": {"fixture": True}})

    class Core:
        ingest_calls = 0
        edit_calls = 0
        def __init__(self):
            self.editor = type("Editor", (), {"run": lambda _self, task, _context:
                (({"language": "mixed", "confidence": 0.95, "reason_code": "MIXED"},
                  "proxmox/qwen35-9b") if task == "language" else
                 ({"language": "ru", "confidence": 1.0, "reason_code": "RU_CONFIRMED"},
                  "proxmox/qwen25-coder-7b"))})()
        def ingest(self, *_a, record_poll_cursor, pinned_title_review, input_language_diagnostic):
            assert input_language_diagnostic["parser_signal"] == "ru"
            assert record_poll_cursor is False
            assert pinned_title_review is False
            self.ingest_calls += 1
            return 0
        def edit_story(self, *_a):
            self.edit_calls += 1
            raise AssertionError("unconfirmed language must not create a draft")

    core = Core()
    result = prepare_one(core, object(), EVENT_CONNECTION, instance_id="news-ru-production-vm113")
    assert result["state"] == "no_candidate"
    assert core.ingest_calls == 1 and core.edit_calls == 0
    assert transitions[0]["state"] == "duplicate"
    assert [row["language"] for row in persisted_language_checks] == ["mixed", "ru"]
