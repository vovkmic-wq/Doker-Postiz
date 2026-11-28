"""Read-only synthetic language checks through the pinned NEWS model editor."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CASES = (
    {"id": "ru-observatory", "expected": "ru",
     "title": "Российская обсерватория начала новые наблюдения",
     "text": "Российская команда сообщила о начале наблюдений на новой площадке. Данные будут опубликованы после проверки."},
    {"id": "en-observatory", "expected": "non_ru",
     "title": "Observatory begins a new survey",
     "text": "The research team started a new survey this week. Results will be published after validation."},
    {"id": "uk-observatory", "expected": "non_ru",
     "title": "Обсерваторія розпочала нові спостереження",
     "text": "Українська команда повідомила про початок спостережень на новому майданчику. Дані оприлюднять після перевірки."},
    {"id": "mixed-observatory", "expected": "mixed",
     "title": "Российская обсерватория begins a new survey",
     "text": "Российская команда начала наблюдения this week. Результаты будут опубликованы after validation."},
)
EXPECTED_MODELS = ("proxmox/qwen35-9b", "proxmox/qwen25-coder-7b")


def run_checks(editor: Any) -> dict[str, Any]:
    """Run each synthetic case through both independent native model aliases."""
    from news_prepare_runner import _language_check_receipt
    from max_postiz_agent.config import fingerprint

    if editor.translator is not None or editor.translation_mode != "none":
        raise RuntimeError("NEWS_LANGUAGE_FIXTURE_TRANSLATOR_MUST_BE_DISABLED")
    records = []
    for case in CASES:
        context = {"expected_language": "ru", "parser_signal": "ru",
                   "title": case["title"], "text": case["text"]}
        checks = []
        for task_type, expected_model in zip(("language", "language_review"), EXPECTED_MODELS, strict=True):
            result, usage = editor.run(task_type, context)
            receipt = _language_check_receipt(result, usage, expected_model=expected_model, context=context)
            checks.append(receipt)
        labels = [row["language"] for row in checks]
        if (labels[0] != labels[1] or labels[0] != case["expected"]
                or any(row["confidence"] < 0.95 for row in checks)):
            raise RuntimeError("NEWS_LANGUAGE_FIXTURE_MISMATCH")
        records.append({"id": case["id"], "expected": case["expected"],
                        "context_sha256": fingerprint(context), "checks": checks})
    return {"contract": "news-russian-language-fixture-v1", "case_count": len(records),
            "model_aliases": list(EXPECTED_MODELS), "translation_mode": editor.translation_mode,
            "translate_calls": 0, "send_calls": 0, "cases": records}


def main() -> int:
    from importlib.metadata import version
    import max_postiz_agent
    from max_postiz_agent.config import Settings
    from news_model_editor import NewsModelEditor

    if (version("max-postiz-agent") != "0.15.28" or max_postiz_agent.__version__ != "0.15.28"
            or os.environ.get("EDITORIAL_NEWS_TRANSLATION_MODE") != "none"):
        raise RuntimeError("NEWS_LANGUAGE_FIXTURE_RUNTIME_PIN_REQUIRED")
    root = Path(os.environ.get("EDITORIAL_SETTINGS_ROOT", "/srv/editorial"))
    editor = NewsModelEditor(Settings.load(root), translation_mode="none")
    try:
        report = run_checks(editor)
    finally:
        editor.client.close()
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
