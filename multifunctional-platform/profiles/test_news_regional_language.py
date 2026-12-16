"""Регрессии проверки неопределённого языка в региональных заметках."""

import pytest

from news_ru_language import validate_russian_material


_TITLE = "Жителей Сланцев и соседних деревень предупреждают об отключении воды"
_BODY = (
    "Ремонт на трубопроводе запланирован в Сланцевском районе Ленобласти. "
    "Временно подачу воды приостановят как в самом райцентре, так и соседних деревнях."
)


@pytest.mark.parametrize(
    ("title", "body"),
    [
        (_TITLE, _BODY),
        ("Глава района рассказал о строительстве моста", "В этом сезоне ремонт затронет сеть дорог."),
        ("Пассажиров уведомили об изменении схемы", "В Приморском районе обновят маршруты автобусов."),
        ("Город расширит перечень парков", "В список добавят парки двух районов города."),
        ("Ремонт обойдётся городу в миллион", "К концу марта обещают завершить ремонт дороги."),
        ("Рост следует из данных отчёта", "В области зафиксировали изменение цен на бензин."),
    ],
)
def test_regional_phrases_support_both_fields(title, body):
    assert validate_russian_material(title, body, "ru")["accepted"]


@pytest.mark.parametrize(
    ("title", "body", "language"),
    [
        ("Жителите предупреждают об отключении", _BODY, "ru"),
        (_TITLE, _BODY + " і", "ru"),
        (_TITLE, _BODY, "bg"),
        (_TITLE + " water", _BODY, "ru"),
        (_TITLE, "Тестовая строка без характерных языковых признаков", "ru"),
        ("Сланцы и окрестности", _BODY, "ru"),
        ("Жителей предупреждают об отключениях", _BODY, "ru"),
    ],
)
def test_regional_phrases_preserve_language_guards(title, body, language):
    assert not validate_russian_material(title, body, language)["accepted"]
