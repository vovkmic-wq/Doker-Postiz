"""Fail-closed language gate for the NEWS Russian-only pass-through profile."""

from __future__ import annotations

import re


def _script_ratio(text: str) -> tuple[int, float]:
    letters = re.findall(r"[A-Za-zА-Яа-яЁё]", text)
    cyrillic = sum("А" <= char.upper() <= "Я" or char in "Ёё" for char in letters)
    return len(letters), (cyrillic / len(letters)) if letters else 0.0


def validate_russian_material(title: str, text: str, parser_language: str) -> dict[str, object]:
    """Require parser and independent title/body script checks to agree on Russian.

    Short title/body material and mixed or Latin-dominant text is quarantined. This
    deterministic check is an intake gate, not a general-purpose language detector.
    """
    if not isinstance(title, str) or not isinstance(text, str):
        return {"accepted": False, "reason_code": "NEWS_RU_LANGUAGE_TEXT_INVALID"}
    title_count, title_ratio = _script_ratio(title)
    body_count, body_ratio = _script_ratio(text)
    if parser_language != "ru":
        return {"accepted": False, "reason_code": "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"}
    if title_count < 6 or body_count < 30:
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_TOO_SHORT"}
    if title_ratio < 0.8 or body_ratio < 0.8:
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}
    return {"accepted": True, "language": "ru", "title_cyrillic_ratio": title_ratio,
            "body_cyrillic_ratio": body_ratio}
