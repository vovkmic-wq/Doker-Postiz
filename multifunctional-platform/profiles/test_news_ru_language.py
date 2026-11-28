"""Focused tests for the Russian-only NEWS intake gate."""

import pytest

from news_ru_language import validate_russian_material


def test_accepts_russian_text_when_parser_and_both_fields_agree():
    result = validate_russian_material(
        "Российская обсерватория обнаружила новую планету",
        "Российские астрономы сообщили о новой планете после наблюдений в течение нескольких месяцев.",
        "ru",
    )
    assert result["accepted"] is True
    assert result["language"] == "ru"


@pytest.mark.parametrize(("title", "text", "hint", "reason"), [
    ("New discovery announced today", "Scientists reported a new discovery after months of observation.",
     "en", "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"),
    ("Смешанный заголовок new discovery", "Российские учёные сообщили о новом открытии после долгих наблюдений.",
     "ru", "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"),
    ("Коротко", "Несколько слов.", "ru", "NEWS_RU_MATERIAL_TOO_SHORT"),
    ("Российская обсерватория открыла объект", "Scientists reported a new discovery after months of observation.",
     "ru", "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"),
])
def test_rejects_non_russian_mixed_or_short_content(title, text, hint, reason):
    result = validate_russian_material(title, text, hint)
    assert result == {"accepted": False, "reason_code": reason}


def test_unknown_parser_signal_is_not_inferred_from_ru_domain_or_text():
    result = validate_russian_material("Заголовок новости сегодня", "Русский текст достаточно длинный для проверки материала.", "unknown")
    assert result == {"accepted": False, "reason_code": "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED"}


@pytest.mark.parametrize(("title", "text"), [
    ("Това е важна новина за хората", "Това е много важна новина, която беше съобщена от институциите. "
     "Хората очакват повече подробности за събитието."),
    ("Това е важна новина за хората", "Това е много важна новина, която беше съобщена от институциите. "
     "Хората очакват повече подробности за събитието. Это было."),
    ("Това е важна новина за хората это было что",
     "Това е много важна новина, която беше съобщена от институциите. "
     "Хората очакват повече подробности за събитието."),
    ("Абвгдеёжзийклмнопрстуфхцчшщъыьэюя", ("Абвгдеёжзийклмнопрстуфхцчшщъыьэюя " * 3)),
])
def test_preliminary_script_gate_defers_non_russian_cyrillic_to_models(title, text):
    result = validate_russian_material(title, text, "ru")
    assert result["accepted"] is True
    assert result["language"] == "ru"  # Provisional parser/script gate only; worker model consensus is still mandatory.


def test_preliminary_script_gate_rejects_distinctively_ukrainian_characters():
    result = validate_russian_material(
        "Їхня важлива новина для людей",
        "Їхня важлива новина, що була повідомлена сьогодні для всіх людей.",
        "ru",
    )
    assert result == {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}


def test_preliminary_script_gate_counts_non_latin_unicode_letters_as_mixed():
    russian = "Российские астрономы сообщили о новой планете после наблюдений в течение нескольких месяцев. "
    result = validate_russian_material(
        "Российская обсерватория обнаружила новую планету",
        russian * 3 + "宇宙科学消息" * 40,
        "ru",
    )
    assert result == {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}


def test_script_ratio_boundary_is_per_field_and_includes_exact_eighty_percent():
    at_boundary = validate_russian_material(
        "Кириллический заголовок",
        "аб" * 16 + "宇宙科学" * 2,
        "ru",
    )
    below_boundary_in_body = validate_russian_material(
        "Кириллический заголовок",
        "аб" * 16 + "宇宙科学" * 2 + "宇",
        "ru",
    )
    below_boundary_in_title = validate_russian_material(
        "Кирилл宇宇", "аб" * 20, "ru"
    )

    assert at_boundary["accepted"] is True  # 32 of 40 Unicode letters are Cyrillic.
    assert below_boundary_in_body == {
        "accepted": False,
        "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    }
    assert below_boundary_in_title == {
        "accepted": False,
        "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    }
