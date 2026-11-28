from __future__ import annotations

import pytest

from check_news_russian_language import CASES, EXPECTED_MODELS, run_checks


class FixtureEditor:
    translation_mode = "none"
    translator = None

    def __init__(self, *, mismatch: str | None = None):
        self.calls = []
        self.mismatch = mismatch

    def run(self, task_type, context):
        from max_postiz_agent.config import fingerprint

        idx = len(self.calls)
        case = CASES[idx // 2]
        model = EXPECTED_MODELS[idx % 2]
        language = case["expected"]
        if self.mismatch == case["id"] and idx % 2:
            language = "uncertain"
        reason = {"ru": "RU_CONFIRMED", "non_ru": "NON_RUSSIAN",
                  "mixed": "MIXED", "uncertain": "UNCERTAIN"}[language]
        result = {"language": language, "confidence": 0.99, "reason_code": reason}
        completion = {"contract": "opencode-completed-generation-v1",
                      "directory": f"data/opencode-requests/00000000-0000-0000-0000-{idx + 1:012d}",
                      "prompt_sha256": "a" * 64, "text_sha256": "b" * 64,
                      "files": {name: "c" * 64 for name in (
                          "intent.json", "session.json", "create.json", "create.raw",
                          "response.json", "response.raw", "validated.json")}}
        usage = {"model": model, "context_sha256": fingerprint(context),
                 "result_sha256": fingerprint(result), "native_completion": completion}
        self.calls.append((task_type, context, usage))
        return result, usage


def test_language_fixture_checks_four_cases_with_two_models_and_no_translation():
    editor = FixtureEditor()
    report = run_checks(editor)
    assert report["contract"] == "news-russian-language-fixture-v1"
    assert report["case_count"] == len(CASES) == 4
    assert report["model_aliases"] == list(EXPECTED_MODELS)
    assert report["translate_calls"] == report["send_calls"] == 0
    assert len(editor.calls) == 8


def test_language_fixture_fails_on_model_disagreement():
    with pytest.raises(RuntimeError, match="NEWS_LANGUAGE_FIXTURE_MISMATCH"):
        run_checks(FixtureEditor(mismatch="ru-observatory"))


def test_language_fixture_refuses_translation_enabled_editor():
    editor = FixtureEditor()
    editor.translation_mode = "required"
    with pytest.raises(RuntimeError, match="NEWS_LANGUAGE_FIXTURE_TRANSLATOR_MUST_BE_DISABLED"):
        run_checks(editor)
