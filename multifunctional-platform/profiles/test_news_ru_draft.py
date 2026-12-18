"""Synthetic tests for the deterministic NEWS RU draft projection contract."""

from copy import deepcopy

import pytest

from news_review_evidence import reprints_news_source
from news_ru_draft import (RAW_CONTRACT_VERSION_V4, RAW_CONTRACT_VERSION_V5, RAW_PROMPT_SHA256_V2,
                           RAW_PROMPT_SHA256_V3, RAW_PROMPT_SHA256_V4, RAW_PROMPT_SHA256_V5,
                           news_ru_draft_budget, news_ru_draft_v3_budget,
                           project_news_ru_draft, project_versioned_news_ru_draft)


@pytest.fixture
def trusted_context():
    return {
        "channel": {"id": "news-ru"},
        "materials": [{
            "id": "source-ru-1",
            "language": "ru",
            "title": "Наблюдения за далёкой планетой",
            "text": (
                "Российская команда обсерватории несколько месяцев изучала атмосферу далёкой планеты. "
                "По итогам наблюдений спектр планеты показывает признаки водяного пара. "
                "Учёные подчеркнули, что результаты пока не подтверждают наличие жизни "
                "и требуют дальнейших наблюдений."
            ),
            "url": "https://example.invalid/news/ru-fixture",
            "rights": {"status": "unknown", "allowed_uses": []},
        }],
    }


@pytest.fixture
def valid_raw():
    return {
        "title": "В спектре планеты обнаружили признаки водяного пара",
        "segments": [
            {
                "text": "Наблюдения выявили признаки водяного пара в атмосфере планеты.",
                "quote": "спектр планеты показывает признаки водяного пара.",
            },
            {
                "text": "Команда отмечает, что данные пока не подтверждают наличие жизни.",
                "quote": "не подтверждают наличие жизни",
            },
        ],
        "decision": "accept",
        "reason_codes": [],
        "confidence": 0.9,
        "payload": {},
    }


def test_projection_derives_body_claims_and_source_link_only_from_trusted_context(
        trusted_context, valid_raw):
    result = project_news_ru_draft(valid_raw, trusted_context)
    material = trusted_context["materials"][0]
    texts = [segment["text"] for segment in valid_raw["segments"]]

    assert result["body"] == "\n\n".join(texts) + f"\n\nИсточник: {material['url']}"
    assert result["source_ids"] == [material["id"]]
    assert result["claims"] == [
        {"text": segment["text"], "material_id": material["id"], "quote": segment["quote"]}
        for segment in valid_raw["segments"]
    ]
    assert "rights" not in result
    assert not reprints_news_source(result["body"], material["text"])


def test_v2_prompt_example_projects_own_words_with_source_digits_unchanged():
    from hashlib import sha256

    from max_postiz_agent.editorial import numbers, validate_draft
    from news_model_editor import NEWS_RU_DRAFT_V2_PROMPT

    prompt = NEWS_RU_DRAFT_V2_PROMPT.read_text(encoding="utf-8").rstrip()
    assert sha256(prompt.encode("utf-8")).hexdigest() == RAW_PROMPT_SHA256_V2
    assert "не преобразуй число словами в цифры или цифры в слова" in prompt.casefold()
    assert "небесных" not in prompt
    context = {"channel": {}, "materials": [{
        "id": "synthetic-radio-telescope",
        "language": "ru",
        "title": "Новый радиотелескоп",
        "text": (
            "На площадке установили новый радиотелескоп. Его зеркало диаметром 2,4 метра "
            "позволит наблюдать слабые объекты. Первые наблюдения начнутся весной 2027 года."
        ),
        "url": "https://example.invalid/synthetic/telescope",
    }]}
    raw = {
        "title": "Радиотелескоп начнёт наблюдения весной 2027 года",
        "segments": [
            {"text": "Новый радиотелескоп предназначен для наблюдений слабых объектов.",
             "quote": "позволит наблюдать слабые объекты."},
            {"text": "Диаметр зеркала телескопа — 2,4 метра.",
             "quote": "зеркало диаметром 2,4 метра"},
            {"text": "Первые наблюдения запланированы на весну 2027 года.",
             "quote": "наблюдения начнутся весной 2027 года."},
        ],
        "decision": "accept", "reason_codes": [], "confidence": 0.9, "payload": {},
    }
    result = project_news_ru_draft(raw, context)
    material = context["materials"][0]
    assert validate_draft(
        result, [material], {"publication": {"max_chars": 4000}, "exclude_topics": []},
        model_verified=True,
    ) == []
    assert numbers(result["body"]) == {"2,4", "2027"}
    assert all(claim["text"] in result["body"] for claim in result["claims"])
    assert all(claim["quote"] in material["text"] for claim in result["claims"])
    assert material["url"] in result["body"]
    assert not reprints_news_source(result["body"], material["text"])
    assert "небесных" not in result["body"]


def test_v3_budget_accounts_for_exact_footer_and_four_paragraph_separators(trusted_context, valid_raw):
    from news_ru_draft import V3_MAX_SEGMENTS

    material = trusted_context["materials"][0]
    while len("Источник: " + material["url"]) < 100:
        material["url"] += "x"
    footer_chars = len("Источник: " + material["url"])
    context = {**trusted_context, "channel": {"publication": {"max_chars": footer_chars + 8 + 4}}}
    raw = deepcopy(valid_raw)
    raw["segments"] = [
        {"text": text, "quote": quote}
        for text, quote in zip(("А", "Б", "В", "Г"),
                               ("спектр планеты", "признаки водяного пара",
                                "не подтверждают наличие жизни", "дальнейших наблюдений"), strict=True)
    ]
    max_chars = context["channel"]["publication"]["max_chars"]
    budget = news_ru_draft_v3_budget(context)
    assert budget == {
        "max_body_chars": max_chars, "max_segments": V3_MAX_SEGMENTS,
        "footer_chars": footer_chars, "paragraph_separator_chars": 2,
        "max_content_chars": 12,
    }
    exact = project_news_ru_draft(
        raw, context, max_body_chars=max_chars, max_segments=V3_MAX_SEGMENTS,
        max_content_chars=budget["max_content_chars"],
    )
    assert len(exact["body"]) == max_chars
    raw["segments"][0]["text"] += "!"
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_BUDGET_EXCEEDED"):
        project_news_ru_draft(
            raw, context, max_body_chars=max_chars, max_segments=V3_MAX_SEGMENTS,
            max_content_chars=budget["max_content_chars"],
        )
    minimum = {**trusted_context, "channel": {"publication": {"max_chars": footer_chars}}}
    assert news_ru_draft_v3_budget(minimum)["max_content_chars"] == 0
    empty_review = {**valid_raw, "segments": [], "decision": "review",
                    "reason_codes": ["INSUFFICIENT_SOURCE_FOR_SAFE_SUMMARY"]}
    assert len(project_news_ru_draft(empty_review, minimum, max_body_chars=footer_chars,
                                    max_segments=V3_MAX_SEGMENTS,
                                    max_content_chars=0)["body"]) == footer_chars
    below_minimum = {**trusted_context,
                     "channel": {"publication": {"max_chars": footer_chars - 1}}}
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_BUDGET_INVALID"):
        news_ru_draft_v3_budget(below_minimum)
    upper = {**trusted_context, "channel": {"publication": {"max_chars": 40000}}}
    assert news_ru_draft_v3_budget(upper)["max_body_chars"] == 40000
    unsupported_upper = {**trusted_context, "channel": {"publication": {"max_chars": 40001}}}
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_BUDGET_INVALID"):
        news_ru_draft_v3_budget(unsupported_upper)


def test_v3_prompt_pin_is_exact_and_mentions_trusted_body_budget():
    from hashlib import sha256

    from news_model_editor import NEWS_RU_DRAFT_PROMPT

    prompt = NEWS_RU_DRAFT_PROMPT.with_name("NEWS_RU_DRAFT_V3.md").read_text(
        encoding="utf-8",
    ).rstrip()
    assert sha256(prompt.encode("utf-8")).hexdigest() == RAW_PROMPT_SHA256_V3
    assert "max_content_chars" in prompt
    assert "max_body_chars" in prompt
    assert "независимую проверку" in prompt


def test_v4_instruction_remains_pinned_and_reads_the_v5_lead_budget():
    from hashlib import sha256

    from news_model_editor import NEWS_RU_DRAFT_PROMPT

    prompt = NEWS_RU_DRAFT_PROMPT.with_name("NEWS_RU_DRAFT_V4.md").read_text(encoding="utf-8").rstrip()
    assert sha256(prompt.encode("utf-8")).hexdigest() == RAW_PROMPT_SHA256_V4 == RAW_PROMPT_SHA256_V5
    assert "aim_lead_chars" in prompt and "max_lead_chars" in prompt
    assert "независимый редактор" in prompt


@pytest.mark.parametrize("long_url", [False, True])
@pytest.mark.parametrize("version,cap", [(RAW_CONTRACT_VERSION_V4, 180), (RAW_CONTRACT_VERSION_V5, 300)])
def test_versioned_projection_checks_one_lead_and_exact_bound(trusted_context, valid_raw, long_url, version, cap):
    context = deepcopy(trusted_context)
    context["channel"]["publication"] = {"max_chars": 360}
    material = context["materials"][0]
    if long_url:
        material["url"] += "/" + "a" * 170
    budget = news_ru_draft_budget(context, version)
    footer = "Источник: " + material["url"]
    expected_limit = min(cap, 360 - len(footer) - 2)
    assert budget["max_segments"] == 1
    assert budget["max_lead_chars"] == expected_limit
    assert budget["aim_lead_chars"] == min(130, expected_limit)
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_RAW_INVALID"):
        project_versioned_news_ru_draft(valid_raw, context, version)
    valid_raw["segments"] = valid_raw["segments"][:1]
    segment = valid_raw["segments"][0]
    segment["text"] = "я" * expected_limit
    result = project_versioned_news_ru_draft(valid_raw, context, version)
    assert result["body"] == segment["text"] + "\n\n" + footer
    assert len(result["body"]) <= 360
    assert result["claims"] == [{**segment, "material_id": material["id"]}]
    segment["text"] += "я"
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_BUDGET_EXCEEDED"):
        project_versioned_news_ru_draft(valid_raw, context, version)


def test_265_character_lead_requires_v5_and_keeps_source_fact_lineage(trusted_context, valid_raw):
    trusted_context["channel"]["publication"] = {"max_chars": 3500}
    material = trusted_context["materials"][0]
    quote = ("В Петербурге на Рябовском шоссе с 15 декабря планируют ввести временное ограничение из-за ремонта; "
             "условие — разрешение подрядчику на специальные работы; автобусы останутся на утверждённых маршрутах.")
    material["text"] = quote + " Схему объезда на момент сообщения не публиковали."
    lead = ("В Санкт-Петербурге с 15 декабря планируют ограничить движение на участке Рябовского шоссе "
            "на время ремонта, если подрядчик получит разрешение на специальные работы, при этом автобусы через данный участок "
            "продолжат ходить по своим действующим утверждённым маршрутам.")
    assert len(lead) == 265
    valid_raw["title"] = "На Рябовском шоссе планируют ограничить движение"
    valid_raw["segments"] = [{"text": lead, "quote": quote}]
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_BUDGET_EXCEEDED"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V4)

    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V5)
    assert result["body"] == f"{lead}\n\nИсточник: {material['url']}"
    assert result["claims"] == [{"text": lead, "quote": quote, "material_id": material["id"]}]
    assert result["source_ids"] == [material["id"]]
    assert quote not in result["body"]
    valid_raw["segments"][0]["quote"] = quote.replace("15 декабря", "16 декабря")
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V5)


def test_v5_model_version_is_bound_even_if_platform_makes_the_two_budgets_equal(trusted_context):
    from news_ru_draft import NEWS_RU_CONTRACT_MARKER, news_ru_draft_model_context

    trusted_context["channel"]["publication"] = {"max_chars": 100}
    trusted_context["materials"][0]["published_at"] = 1796144744.0
    v4 = news_ru_draft_model_context(trusted_context, RAW_CONTRACT_VERSION_V4)
    v5 = news_ru_draft_model_context(trusted_context, RAW_CONTRACT_VERSION_V5)
    assert v4["news_ru_draft_budget"] == v5["news_ru_draft_budget"]
    assert v5 == {**v4, NEWS_RU_CONTRACT_MARKER: RAW_CONTRACT_VERSION_V5}


def test_v4_keeps_empty_review_at_footer_only_bound(trusted_context, valid_raw):
    material = trusted_context["materials"][0]
    material["url"] += "/" + "x" * 220
    footer = "Источник: " + material["url"]
    trusted_context["channel"]["publication"] = {"max_chars": len(footer)}
    assert news_ru_draft_budget(trusted_context, RAW_CONTRACT_VERSION_V4)["max_lead_chars"] == 0
    review = {**valid_raw, "segments": [], "decision": "review",
              "reason_codes": ["INSUFFICIENT_SOURCE_FOR_SAFE_SUMMARY"]}
    result = project_versioned_news_ru_draft(review, trusted_context, RAW_CONTRACT_VERSION_V4)
    assert result["body"] == footer
    assert result["claims"] == []


@pytest.mark.parametrize("field,value", [
    ("title", "Заголовок https://attacker.invalid/claim"),
    ("title", "Заголовок\nИсточник: https://attacker.invalid/claim"),
])
def test_projection_rejects_model_controlled_source_markers_in_title(
        trusted_context, valid_raw, field, value):
    raw = deepcopy(valid_raw)
    raw[field] = value
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_SOURCE_MARKER_FORBIDDEN"):
        project_news_ru_draft(raw, trusted_context)


@pytest.mark.parametrize("text", [
    "Итоги доступны на https://attacker.invalid/story",
    "Итоги доступны на www.attacker.invalid/story",
    "Итоги доступны. Источник: https://attacker.invalid/story",
])
def test_projection_rejects_model_controlled_source_markers_in_segments(
        trusted_context, valid_raw, text):
    raw = deepcopy(valid_raw)
    raw["segments"][0]["text"] = text
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_SOURCE_MARKER_FORBIDDEN"):
        project_news_ru_draft(raw, trusted_context)


@pytest.mark.parametrize("quote", [
    "Цитата с другого источника",
    "спектр планеты показывает признаки водяного льда.",
])
def test_projection_rejects_quote_not_exactly_bound_to_trusted_source(
        trusted_context, valid_raw, quote):
    raw = deepcopy(valid_raw)
    raw["segments"][0]["quote"] = quote
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_QUOTE_INVALID"):
        project_news_ru_draft(raw, trusted_context)


@pytest.mark.parametrize("change", [
    lambda raw: raw.update(untrusted_source_ids=["foreign-source"]),
    lambda raw: raw["segments"][0].update(material_id="foreign-source"),
    lambda raw: raw["segments"][0].update(extra="unexpected"),
])
def test_projection_rejects_model_controlled_lineage_fields(trusted_context, valid_raw, change):
    raw = deepcopy(valid_raw)
    change(raw)
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_RAW_INVALID"):
        project_news_ru_draft(raw, trusted_context)


def test_projection_does_not_remove_existing_full_source_reprint_blocker(
        trusted_context, valid_raw):
    raw = deepcopy(valid_raw)
    source_text = trusted_context["materials"][0]["text"]
    raw["segments"] = [{"text": source_text, "quote": "спектр планеты показывает признаки водяного пара."}]

    projected = project_news_ru_draft(raw, trusted_context)

    assert reprints_news_source(projected["body"], source_text)

def test_v6_removes_only_unambiguous_decorative_quote_wrappers(valid_raw, trusted_context):
    trusted_context["channel"]["publication"] = {"max_chars": 3500}
    valid_raw["segments"] = valid_raw["segments"][:1]
    original = valid_raw["segments"][0]["quote"]
    wrapped = f"«{original}»"
    valid_raw["segments"][0]["quote"] = wrapped
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, "news-ru-draft-segments-v6")
    assert result["claims"][0]["quote"] == original
    assert valid_raw["segments"][0]["quote"] == wrapped
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V5)
    trusted_context["materials"][0]["text"] += " " + original
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, "news-ru-draft-segments-v6")


def test_v6_body_over_300_is_not_a_lead_rejection(valid_raw, trusted_context):
    valid_raw["segments"] = valid_raw["segments"][:1]
    trusted_context["channel"]["publication"] = {"max_chars": 4000}
    from news_ru_draft import RAW_CONTRACT_VERSION_V6

    valid_raw["segments"][0]["text"] = "Редакционная заметка. " * 18 + "Последняя подробность."
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_BUDGET_EXCEEDED"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V5)
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V6)
    assert result["body"] == valid_raw["segments"][0]["text"] + "\n\nИсточник: " + trusted_context["materials"][0]["url"]
    assert result["claims"][0]["text"] == valid_raw["segments"][0]["text"]


def test_v6_distinct_complete_optional_tail_is_trimmed(valid_raw, trusted_context):
    from news_ru_draft import RAW_CONTRACT_VERSION_V6, V6_FULL_DRAFT

    trusted_context["channel"]["publication"] = {"max_chars": 4000}
    first, second = valid_raw["segments"]
    optional = {**second, "text": second["text"] * 2}
    raw = {**valid_raw, "segments": [first, second, optional],
           "payload": {"optional_trailing_segments": 1}}
    original = project_versioned_news_ru_draft(raw, trusted_context, RAW_CONTRACT_VERSION_V6)
    trusted_context["channel"]["publication"]["max_chars"] = len(original["body"]) - len(optional["text"]) - 2
    result = project_versioned_news_ru_draft(raw, trusted_context, RAW_CONTRACT_VERSION_V6)
    assert result["body"] == "\n\n".join(
        [first["text"], second["text"], "Источник: " + trusted_context["materials"][0]["url"]]
    )
    assert [claim["text"] for claim in result["claims"]] == [first["text"], second["text"]]
    assert [claim["quote"] for claim in result["claims"]] == [first["quote"], second["quote"]]
    assert result["payload"][V6_FULL_DRAFT] == original
    assert len(raw["segments"]) == 3


@pytest.mark.parametrize("optional", [-1, True, 2, "1"])
def test_v6_expected_optional_tail_validation(valid_raw, trusted_context, optional):
    from news_ru_draft import RAW_CONTRACT_VERSION_V6

    trusted_context["channel"]["publication"] = {"max_chars": 4000}
    valid_raw["payload"]["optional_trailing_segments"] = optional
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_OPTIONAL_TAIL_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V6)


def test_v6_does_not_trim_incomplete_or_unmarked_tail(valid_raw, trusted_context):
    from news_ru_draft import RAW_CONTRACT_VERSION_V6

    trusted_context["channel"]["publication"] = {"max_chars": 160}
    valid_raw["segments"][-1]["text"] = valid_raw["segments"][-1]["text"].rstrip(".") * 4
    for optional in (0, 1):
        valid_raw["payload"]["optional_trailing_segments"] = optional
        result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V6)
        assert result["decision"] == "review"
        assert valid_raw["segments"][-1]["text"] in result["body"]


def test_v6_unshortenable_draft_is_preserved_and_publication_blocked(valid_raw, trusted_context):
    valid_raw["segments"] = valid_raw["segments"][:1]
    trusted_context["channel"]["publication"] = {"max_chars": 4000}
    from max_postiz_agent.editorial import validate_draft
    from news_ru_draft import RAW_CONTRACT_VERSION_V6

    body = "Редакция проверила первоисточник и сохранила все существенные детали. " * 10 + "Факты зафиксированы."
    valid_raw["segments"][0]["text"] = body
    trusted_context["channel"]["publication"]["max_chars"] = 200
    trusted_context["channel"]["exclude_topics"] = []
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V6)
    assert result["decision"] == "review" and result["reason_codes"] == ["LENGTH_EXCEEDED"]
    assert result["body"].startswith(body + "\n\nИсточник: ")
    assert result["claims"][0]["text"] == body
    material = trusted_context["materials"][0]
    material.setdefault("title", "Заголовок")
    assert "LENGTH_EXCEEDED" in validate_draft(result, [material], trusted_context["channel"], model_verified=True)

def test_v6_applies_native_max_browser_body_limit(valid_raw, trusted_context):
    from max_postiz_agent.browser_worker import MAX_BROWSER_TEXT_MAX_CHARS
    from max_postiz_agent.telegram_publisher import telegram_message_text, telegram_utf16_length
    from news_ru_draft import RAW_CONTRACT_VERSION_V6, V6_FULL_DRAFT

    trusted_context["channel"]["publication"] = {"max_chars": 40000}
    valid_raw["title"] = "Новость"
    valid_raw["segments"][1]["text"] = "А" * 3930 + "."
    valid_raw["payload"]["optional_trailing_segments"] = 1
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V6)
    full = result["payload"][V6_FULL_DRAFT]
    assert len(full["body"]) > MAX_BROWSER_TEXT_MAX_CHARS >= len(result["body"])
    assert telegram_utf16_length(telegram_message_text(full["title"], full["body"])) <= 4096


@pytest.mark.parametrize("fault", ["copy", "speech", "ambiguous", "missing", "one", "too_many"])
def test_short_news_fails_closed(trusted_context, valid_raw, fault):
    from news_ru_draft import RAW_CONTRACT_VERSION_V8

    trusted_context["channel"]["publication"] = {"max_chars": 2000}
    material = trusted_context["materials"][0]
    segments = valid_raw["segments"]
    for segment in segments:
        segment["anchor"] = segment.pop("quote")
    if fault == "copy":
        segments[0]["text"] = material["text"].split(".")[0] + "."
    elif fault == "speech":
        valid_raw["title"] = "Команда заявила «Это открытие»"
    elif fault == "ambiguous":
        material["text"] *= 2
    elif fault == "missing":
        segments[1]["anchor"] = "несуществующий факт новости"
    elif fault == "one":
        segments.pop()
    else:
        segments *= 3
    with pytest.raises(ValueError, match="NEWS_RU_(DIRECT_QUOTE_FORBIDDEN|DRAFT_QUOTE_INVALID|DRAFT_RAW_INVALID)"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V8)


def test_short_anchor_uses_original_even_when_generated_long_quote_was_inexact(trusted_context, valid_raw):
    from news_ru_draft import RAW_CONTRACT_VERSION_V7, RAW_CONTRACT_VERSION_V8

    trusted_context["channel"]["publication"] = {"max_chars": 2000}
    valid_raw["segments"][0]["quote"] = "спектр планеты показывает следы водяного пара"
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V7)
    for segment, anchor in zip(valid_raw["segments"], ["спектр планеты показывает", "не подтверждают наличие жизни"], strict=True):
        del segment["quote"]
        segment["anchor"] = anchor
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V8)
    assert result["claims"][0]["quote"] == "По итогам наблюдений спектр планеты показывает признаки водяного пара."
    assert all(c["quote"] not in result["body"] for c in result["claims"])


def test_short_v9_trims_only_optional_tail_and_bounds_389_char_evidence(trusted_context, valid_raw):
    from news_ru_draft import RAW_CONTRACT_VERSION_V9, V6_FULL_DRAFT

    material = trusted_context["materials"][0]
    long_sentence = ("наблюдения " * 18 + "спектр планеты показывает признаки водяного пара " +
                     "исследования " * 15)[:388].rstrip().ljust(388, "а") + "."
    assert len(long_sentence) == 389
    material["text"] = long_sentence + " Данные не подтверждают наличие жизни. Исследование продолжается и зимой."
    segments = valid_raw["segments"]
    for s, anchor in zip(segments, ["спектр планеты показывает", "не подтверждают наличие жизни"], strict=True):
        del s["quote"]
        s["anchor"] = anchor
    segments.append({"text": "Зимой команда продолжит исследования.", "anchor": "продолжается и зимой"})
    valid_raw["payload"] = {"optional_trailing_segments": 1}
    expected = "\n\n".join([s["text"] for s in segments[:2]] + ["Источник: " + material["url"]])
    trusted_context["channel"]["publication"] = {"max_chars": len(expected)}
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V9)
    assert result["body"] == expected
    assert len(result["claims"]) == 2
    assert len(result["payload"][V6_FULL_DRAFT]["claims"]) == 3
    evidence = result["claims"][0]["quote"]
    assert segments[0]["anchor"] in evidence and evidence in long_sentence and len(evidence) <= 240
    assert evidence not in result["body"]
    valid_raw["payload"]["optional_trailing_segments"] = 0
    assert project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V9)["decision"] == "review"
    valid_raw["payload"]["optional_trailing_segments"] = 2
    with pytest.raises(ValueError, match="OPTIONAL_TAIL_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V9)


def test_numbered_source_is_lossless_and_rejects_split_tampering():
    from news_ru_draft import numbered_evidence, unnumber_draft_context

    text = "  В Петербурге " + "сегодня " * 48 + "пошёл дождь.\r\nВ области 10 мм.  "
    parts = numbered_evidence(text)
    assert "".join(parts.values()) == text
    assert all(0 < len(s.strip()) <= 240 and s in text for s in parts.values())
    wire = {"materials": [{"text": parts}]}
    assert unnumber_draft_context(wire)["materials"][0]["text"] == text
    parts["1"] += parts["2"][:2]
    parts["2"] = parts["2"][2:]
    with pytest.raises(ValueError, match="CONTEXT_MISMATCH"):
        unnumber_draft_context(wire)


@pytest.mark.parametrize("bad_ref", [0, -1, 4, "1", True, None, 1.0])
def test_numbered_draft_rejects_invalid_evidence(trusted_context, valid_raw, bad_ref):
    from news_ru_draft import RAW_CONTRACT_VERSION_V10

    trusted_context["channel"]["publication"] = {"max_chars": 2000}
    for ref, s in enumerate(valid_raw["segments"], 2):
        del s["quote"]
        s["evidence_id"] = ref
    raw = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V10)
    assert raw["claims"][0]["quote"] == "По итогам наблюдений спектр планеты показывает признаки водяного пара."
    valid_raw["segments"][0]["evidence_id"] = bad_ref
    with pytest.raises(ValueError, match="QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V10)


def test_short_overflow_keeps_exact_full_evidence(trusted_context, valid_raw):
    from news_ru_draft import RAW_CONTRACT_VERSION_V10, RAW_CONTRACT_VERSION_V11, V6_FULL_DRAFT

    trusted_context["channel"]["publication"] = {"max_chars": 2000}
    valid_raw["segments"] = [
        {"text": f"Наблюдения группы {k} требуют проверки.", "evidence_id": 3}
        for k in range(7)
    ]
    valid_raw["payload"] = {"optional_trailing_segments": 0}
    original = deepcopy(valid_raw)
    with pytest.raises(ValueError, match="RAW_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V10)
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V11)
    assert valid_raw == original
    full = result["payload"][V6_FULL_DRAFT]
    assert len(full["claims"]) == 7
    assert result["claims"] == full["claims"][:4]
    assert result["body"] == "\n\n".join(
        [x["text"] for x in original["segments"][:4]] + ["Источник: " + trusted_context["materials"][0]["url"]]
    )
    copied = full["claims"][-1]["quote"]
    valid_raw["segments"][-1]["text"] = copied
    cut = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V11)
    assert copied not in cut["body"]
    valid_raw["segments"][3]["text"] = copied
    with pytest.raises(ValueError, match="DIRECT_QUOTE_FORBIDDEN"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V11)
    valid_raw["segments"][3] = original["segments"][3]
    valid_raw["segments"][-1]["evidence_id"] = 999
    with pytest.raises(ValueError, match="QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V11)


def test_initials_preserve_real_boundaries_and_history():
    from news_ru_draft import RAW_CONTRACT_VERSION_V12, RAW_CONTRACT_VERSION_V13, _multiple_sentences

    name = "Курсы откроют в ЛГУ имени А. С. Пушкина."
    assert _multiple_sentences(name, RAW_CONTRACT_VERSION_V12)
    assert not _multiple_sentences(name, RAW_CONTRACT_VERSION_V13)
    assert not _multiple_sentences("Музей А.С. Пушкина открыт.", RAW_CONTRACT_VERSION_V13)
    for line in ("Открыт корпус А. Вход свободный.", name + " Вход свободный.", "Музей открыт. А. С. Пушкин здесь жил.",
                 "Где музей? На площади.", "Музей закрыт! Вход запрещён."):
        assert _multiple_sentences(line, RAW_CONTRACT_VERSION_V13)


def test_v14_does_not_borrow_numbers_from_another_fragment(valid_raw, trusted_context):
    from news_ru_draft import RAW_CONTRACT_VERSION_V13, RAW_CONTRACT_VERSION_V14

    trusted_context["channel"]["publication"] = {"max_chars": 2000}
    trusted_context["materials"][0]["text"] = (
        "В городе обучаются 549 воспитанниц, среди них 201 дочь участников проекта. "
        "Более 75% учениц получили высокие оценки."
    )
    valid_raw["title"] = "В городе подвели итоги учебного года"
    valid_raw["segments"] = [
        {"text": "Из 549 учениц более 75% хорошо учатся.", "evidence_id": 1},
        {"text": "Высокие оценки получили свыше 75% воспитанниц.", "evidence_id": 2},
    ]
    assert project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V13)
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V14)
    valid_raw["segments"][0]["text"] = "В городе учатся 549 девочек."
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V14)
    assert len(result["claims"]) == 2
    assert news_ru_draft_budget(trusted_context, RAW_CONTRACT_VERSION_V14)["max_segments"] == 2


def test_v14_title_numbers_must_survive_in_the_reviewed_claims(valid_raw, trusted_context):
    from news_ru_draft import RAW_CONTRACT_VERSION_V14

    trusted_context["channel"]["publication"] = {"max_chars": 2000}
    trusted_context["materials"][0].update(
        title="Выставка к 60-летию палитры", text=(
            "В Петербурге открылась выставка, посвящённая истории городских фасадов. "
            "Палитру утвердили в 1966 году. Вход на выставку свободный."
        ),
    )
    valid_raw.update(title="В Петербурге отмечают 60-летие палитры", segments=[
        {"text": "В городе открыли выставку о фасадах.", "evidence_id": 1},
        {"text": "Палитра получила утверждение в 1966 году.", "evidence_id": 2},
    ])
    with pytest.raises(ValueError, match="NEWS_RU_DRAFT_QUOTE_INVALID"):
        project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V14)
    valid_raw["title"] = "В Петербурге показали палитру 1966 года"
    result = project_versioned_news_ru_draft(valid_raw, trusted_context, RAW_CONTRACT_VERSION_V14)
    assert result["title"] == valid_raw["title"]


def test_v15_long_sentence_keeps_surname_with_context_and_replays_legacy():
    from news_ru_draft import RAW_CONTRACT_VERSION_V15, numbered_evidence, unnumber_draft_context

    source = "слово " * 36 + "на встрече Алла Астратова. Следующая новость."
    legacy = numbered_evidence(source)
    assert legacy["2"].strip() == "Астратова."
    balanced = numbered_evidence(source, balance=True)
    assert "на встрече Алла Астратова." in balanced["2"]
    assert all(len(value.strip()) <= 240 for value in balanced.values())
    for chunks, version in ((legacy, None), (balanced, RAW_CONTRACT_VERSION_V15)):
        context = {"materials": [{"text": chunks}]}
        assert unnumber_draft_context(context, version)["materials"][0]["text"] == source
    with pytest.raises(ValueError, match="NEWS_REVIEW_CONTEXT_MISMATCH"):
        unnumber_draft_context(context)
