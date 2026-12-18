"""Independent examples for the opt-in NEWS RU V16 contract."""

from copy import deepcopy

import pytest

from news_ru_draft import copied_sentence, validate_copy_repair
from news_ru_language import validate_russian_material


@pytest.mark.parametrize("fragment", [
    "в своём Telegram-канале", "в MAX", "депутатом Госдумы VIII созыва",
    "адвокатского бюро Nordic Star", "портала Autonews", "транспондеры T–pass",
    "компании Simetra", "АК 4R Group", "стандарта HDMI", "бренда Polar Light",
])
def test_name_context(fragment):
    gate = validate_russian_material(
        "Краткий заголовок новости",
        f"В Петербурге открыли новый музей для посетителей. Об этом сообщили представители {fragment}.",
        "ru", allow_uncertain_title=True, strict_uncertain_title=True)
    assert gate["accepted"]


@pytest.mark.parametrize("token,ok", [
    ("MAX", True), ("Telegram", True), ("Telegram-канале", True), ("МАX", False),
    ("TelegramNews", False), ("English phrase", False), ("MAX сегодня News", False),
    ("бренда Green Star English", False), ("канале Telegрам", False),
])
def test_title_context(token, ok):
    gate = validate_russian_material(
        f"Краткий заголовок городской новости в {token}",
        "В Петербурге открыли новый музей для посетителей и школьников.",
        "ru", allow_uncertain_title=True, strict_uncertain_title=True)
    assert gate["accepted"] is ok


def test_v16_copy_check():
    source = "Открылся музей «Новый берег». На ремонт выделили 95,3% средств."
    assert copied_sentence("На ремонт   выделили 95,3% средств!", source)
    assert not copied_sentence("В городе начал работу музей «Новый берег».", source)
    assert not copied_sentence("На ремонт выделили", source)
    with pytest.raises(ValueError, match="DIRECT_QUOTE"):
        copied_sentence("Он сказал: «Открылся музей».", source)


@pytest.mark.parametrize("changed", ["На ремонт не выделили 95,3% средств.", "Выделили 94% средств."])
def test_repair_cannot_change_polarity_or_amount(changed):
    raw = {"decision": "accept", "title": "Смета", "payload": {}, "reason_codes": [],
           "segments": [{"text": "На ремонт выделили 95,3% средств.", "evidence_id": 1},
                        {"text": "Работы завершены.", "evidence_id": 2}]}
    after = deepcopy(raw)
    after["segments"][0]["text"] = changed
    with pytest.raises(ValueError, match="COPY_REPAIR_INVALID"):
        validate_copy_repair({"previous": raw, "rewrite_only": [1]}, after)
