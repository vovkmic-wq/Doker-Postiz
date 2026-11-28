"""Fail-closed language gate for the NEWS Russian-only pass-through profile."""

from __future__ import annotations

import unicodedata


_NON_RUSSIAN_CYRILLIC = frozenset("ієїґўғқҳђћќњљѓѕј")


def _script_ratio(text: str) -> tuple[int, float]:
    letters = [char for char in text if char.isalpha()]
    cyrillic = sum(unicodedata.name(char, "").startswith("CYRILLIC ") for char in letters)
    return len(letters), (cyrillic / len(letters)) if letters else 0.0


def validate_russian_material(title: str, text: str, parser_language: str) -> dict[str, object]:
    """Apply the preliminary script gate before two-model language classification.

    Short, mixed-script, or text with distinctively non-Russian Cyrillic letters is
    rejected. This gate is not a language classifier: Bulgarian and gibberish with
    ordinary Cyrillic must be classified by the independent models before ingestion or draft.
    """
    if not isinstance(title, str) or not isinstance(text, str):
        return {"accepted": False, "reason_code": "NEWS_RU_LANGUAGE_TEXT_INVALID"}
    title = unicodedata.normalize("NFKC", title)
    text = unicodedata.normalize("NFKC", text)
    title_count, title_ratio = _script_ratio(title)
    body_count, body_ratio = _script_ratio(text)
    if parser_language != "ru":
        return {"accepted": False, "reason_code": "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"}
    if title_count < 6 or body_count < 30:
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_TOO_SHORT"}
    if title_ratio < 0.8 or body_ratio < 0.8:
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}
    if any(char.casefold() in _NON_RUSSIAN_CYRILLIC for char in title + text):
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}
    return {"accepted": True, "language": "ru", "title_cyrillic_ratio": title_ratio,
            "body_cyrillic_ratio": body_ratio}
