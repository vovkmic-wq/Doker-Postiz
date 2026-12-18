"""Fail-closed language gate for the NEWS Russian-only pass-through profile."""

from __future__ import annotations

import re
import unicodedata

from max_postiz_agent.collectors import (
    NON_RUSSIAN_CYRILLIC_CHARS,
    detect_language_evidence,
    normalize_language_tag,
    recheck_news_ru_language,
)


_NON_RUSSIAN_CYRILLIC = NON_RUSSIAN_CYRILLIC_CHARS
# Contextual references only affect the final script check. The original
# body still supplies lexical evidence, language ratios and review input.
_ROMAN = r"(?:XXI?|X?(?:IX|IV|V?I{1,3}|V)|X)"
_NAME = r"(?:[A-Z][A-Za-z0-9]{1,23}|[0-9][A-Z]{1,4})"
_REFERENCE = re.compile(
    r"(?<![\w@./-])(?:Telegram|MAX)(?:-канал(?:е|а|у|ом|ы|ах|ов)?)?(?![\w/-])"
    rf"|\b{_ROMAN}\b(?=\s+созыв(?:а|е|у|ом)?\b)"
    rf"|\b(?:компани[яиюей]|бренда?|портала?|бюро|издани[ея]|АК|сервис[а]?|газет[ыа])\s+[«\"]?"
    rf"{_NAME}(?:[ ]{_NAME})?(?![\w/-])"
    r"|\bтранспондер[а-я]*\s+[A-Z][–-][a-z]{2,10}\b"
    r"|\b(?:формат[ае]?|стандарт[ае]?|технологи[ияи]|протокол[ае]?)\s+[A-Z]{2,6}(?:-[0-9]{1,4})?\b"
    rf"|\b{_ROMAN}(?:\s*[-–—]\s*(?:начала\s+)?{_ROMAN})?\b(?=\s+век(?:а|е|у|ом|ов|ах)?\b)"
    rf"|\bпамятник[ауе]?\s+[А-ЯЁ][а-яё]+\s+{_ROMAN}\b"
    r"|\b(?:сообщает|пишет)\s+[0-9]{1,3}\.ru(?=[.,!?]?(?:\s|$))"
)


def _script_ratio(text: str) -> tuple[int, float]:
    letters = [char for char in text if char.isalpha()]
    cyrillic = sum(unicodedata.name(char, "").startswith("CYRILLIC ") for char in letters)
    return len(letters), (cyrillic / len(letters)) if letters else 0.0


def validate_russian_material(
    title: str, text: str, parser_language: str, *, allow_uncertain_title: bool = False,
    strict_uncertain_title: bool = False,
) -> dict[str, object]:
    """Require both Russian script proportions and conservative lexical evidence."""
    if not isinstance(title, str) or not isinstance(text, str):
        return {"accepted": False, "reason_code": "NEWS_RU_LANGUAGE_TEXT_INVALID"}
    # NFKC expands the numero sign into Latin "No". Only remove the
    # original symbol in a numeric reference, never literal Latin letters.
    if strict_uncertain_title:
        title = re.sub(r"№(?=[ \u00a0\u202f]*[0-9])", " ", title)
        text = re.sub(r"№(?=[ \u00a0\u202f]*[0-9])", " ", text)
    title = unicodedata.normalize("NFKC", title)
    text = unicodedata.normalize("NFKC", text)
    title_count, title_ratio = _script_ratio(title)
    body_count, body_ratio = _script_ratio(text)
    parser_tag = normalize_language_tag(parser_language)
    if parser_tag and parser_tag != "ru":
        return {"accepted": False, "reason_code": "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"}
    if title_count < 6 or body_count < 30:
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_TOO_SHORT"}
    if title_ratio < 0.8 or body_ratio < 0.8:
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}
    if any(char.casefold() in _NON_RUSSIAN_CYRILLIC for char in title + text):
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}
    title_evidence = detect_language_evidence(
        title,
        parser_language=parser_language,
        min_text_chars=6,
        min_russian_markers=1,
        min_bulgarian_markers=1,
        marker_profile="news_ru",
    )
    body_evidence = detect_language_evidence(
        text,
        parser_language=parser_language,
        min_russian_markers=1,
        min_bulgarian_markers=1,
        marker_profile="news_ru",
    )
    if recheck_news_ru_language(title, text, title_evidence, body_evidence):
        return {"accepted": True, "language": "ru", "title_cyrillic_ratio": title_ratio,
                "body_cyrillic_ratio": body_ratio}
    title_language = title_evidence["language"]
    title_recheck = (allow_uncertain_title and title_language == "und"
                     and not title_evidence["bulgarian_markers"])
    if strict_uncertain_title and any(
        char.isalpha() and char.casefold() not in "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
        for char in _REFERENCE.sub(" ", title)
    ):
        return {"accepted": False, "reason_code": "NEWS_RU_TITLE_NOT_RUSSIAN"}
    if title_language != "ru" and not title_recheck:
        reason = (
            "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"
            if title_language == "und"
            else "NEWS_RU_TITLE_NOT_RUSSIAN"
        )
        return {"accepted": False, "reason_code": reason}
    if body_evidence["language"] == "und" and not body_evidence["bulgarian_markers"]:
        return {"accepted": False, "reason_code": "NEWS_RU_BODY_LANGUAGE_UNCERTAIN"}
    if (body_evidence["language"] != "ru" or strict_uncertain_title and (
            body_evidence["other_letters"] or body_evidence["latin_chars"]
            and any(char.isalpha() and char.casefold() not in "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
                    for char in _REFERENCE.sub("", text))
    )):
        return {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}
    return {"accepted": True, "language": "ru", "title_cyrillic_ratio": title_ratio,
            "body_cyrillic_ratio": body_ratio}
