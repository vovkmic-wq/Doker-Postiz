"""Fail-closed language gate for the NEWS Russian-only pass-through profile."""

from __future__ import annotations

import re
import unicodedata


_RUSSIAN_SIGNAL_WORDS = frozenset({
    "будет", "были", "был", "быть", "если", "из-за", "когда", "которое",
    "которой", "котором", "которому", "которую", "которые", "который",
    "которых", "потому", "поэтому", "поскольку", "сейчас", "также", "чтобы",
    "что", "это", "этого", "этой", "этом", "этот", "эти", "этих",
    "было", "новой", "новую", "после", "сообщили",
})
_NON_RUSSIAN_CYRILLIC = frozenset("ієїґўғқҳђћќњљѓѕј")


def _script_ratio(text: str) -> tuple[int, float]:
    letters = re.findall(r"[A-Za-zА-Яа-яЁё]", text)
    cyrillic = sum("А" <= char.upper() <= "Я" or char in "Ёё" for char in letters)
    return len(letters), (cyrillic / len(letters)) if letters else 0.0


def validate_russian_material(title: str, text: str, parser_language: str) -> dict[str, object]:
    """Conservatively require a per-item RU signal and Russian lexical evidence.

    Short, mixed-script, non-Russian-Cyrillic, or lexically ambiguous material is
    rejected. This deterministic gate is intentionally conservative; it is not a
    general-purpose language detector or a substitute for editorial review.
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
    title_words = re.findall(r"[а-яё]+", title.casefold())
    body_words = re.findall(r"[а-яё]+", text.casefold())
    words = title_words + body_words
    title_signals = {word for word in title_words if word in _RUSSIAN_SIGNAL_WORDS}
    body_signals = {word for word in body_words if word in _RUSSIAN_SIGNAL_WORDS}
    signal_count = sum(word in _RUSSIAN_SIGNAL_WORDS for word in words)
    if (not title_signals or len(body_signals) < 2
            or signal_count / len(words) < 0.15):
        return {"accepted": False, "reason_code": "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED"}
    return {"accepted": True, "language": "ru", "title_cyrillic_ratio": title_ratio,
            "body_cyrillic_ratio": body_ratio}
