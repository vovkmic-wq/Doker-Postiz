"""Focused tests for the Russian-only NEWS intake gate."""

import pytest

from news_ru_language import validate_russian_material


_VSEVOLOZHSK_TITLE = "Во Всеволожском районе при тушении пожара нашли погибшего"
_VSEVOLOZHSK_BODY = "Трагедия произошла в деревне Новосергиевка."


@pytest.mark.parametrize("numeral,accepted", [("XIX", True), ("XXI", True), ("XIX News", False),
                                             ("IIII", False), ("Mix", False), ("XIXa", False)])
def test_strict_title_review_century_context(numeral, accepted):
    title = 'Сгоревший корпус "Невской мануфактуры" займут офисы и жильё'
    result = validate_russian_material(
        title, f"В Петербурге сохранились кронштейны середины {numeral} века, а на фасадах виден декор.",
        "ru", allow_uncertain_title=True, strict_uncertain_title=True,
    )
    assert result["accepted"] is accepted


@pytest.mark.parametrize("fragment,accepted", [
    ("сообщает 78.ru. Ель украсили, пишет 78.ru.", True),
    ("конца XVIII — начала XIX веков у памятника Николаю I.", True),
    ("конца XVIII — начала XIX веков. News.", False),
    ("памятника Николаю IIII.", False),
    ("пишет 78.ru.com.", False),
    ("пишет 78.ru/abc.", False),
    ("пишет 78.ru. Foreign report.", False),
    ("пишет 78.ru@почта.", False),
    ("сообщает News.", False),
])
def test_strict_title_review_neutral_references(fragment, accepted):
    title = "Краткий заголовок новости"
    body = f"В Петербурге открыли новый музей для посетителей. Вход для школьников бесплатный. Об этом {fragment}"
    assert validate_russian_material(title, body, "ru")["reason_code"] == "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"
    assert validate_russian_material(
        title, body, "ru", allow_uncertain_title=True, strict_uncertain_title=True,
    )["accepted"] is accepted


def test_joint_recheck_recognizes_exact_vsevolozhsk_rss_pair():
    title = _VSEVOLOZHSK_TITLE
    body = _VSEVOLOZHSK_BODY
    assert validate_russian_material(title, body, "")["accepted"] is True
    assert not validate_russian_material(title, body, "bg")["accepted"]
    assert not validate_russian_material(title + " EU", body, "ru")["accepted"]
    assert not validate_russian_material(title, body + " Днес.", "ru")["accepted"]
    assert not validate_russian_material(title, body + " Їхня новина.", "ru")["accepted"]
    assert not validate_russian_material(title, "Краткий заголовок новости. Заголовок новости.", "ru")["accepted"]
    assert not validate_russian_material("Краткий заголовок новости", body, "ru")["accepted"]


def test_weather_rss_headline_and_summary_have_russian_evidence_without_feed_tag():
    title = "Неужели полноценная зима? Ленобласть в воскресенье заметет"
    body = (
        'Гидрометцентр России объявил "желтое" погодное предупреждение до часу дня '
        "13 декабря в связи с сильным снегом и обледенением."
    )
    assert validate_russian_material(title, body, "")["accepted"]
    assert not validate_russian_material(title, body, "en")["accepted"]
    assert not validate_russian_material(title, body + " Днес обсъдиха планът.", "")["accepted"]


@pytest.mark.parametrize("body", [
    "Открыт музей, для которого художники оформили залы.",
    "Посетителям показали несколько картин из коллекции.",
])
def test_russian_relative_and_quantity_words_in_news_body(body):
    title = "В Петербурге открыли музей"
    assert validate_russian_material(title, body, "ru")["accepted"]
    assert not validate_russian_material(title, body, "en")["accepted"]
    assert not validate_russian_material(title, body + " Днес представиха проекта.", "ru")["accepted"]


@pytest.mark.parametrize("title", [
    "Петербургские коммунальщики за ночь вывезли снег",
    "Петербургских коммунальщиков вызвали на уборку улиц",
    "Уборка петербургского снега продолжается",
])
def test_petersburg_adjective_is_a_news_title_marker(title):
    body = "В Петербурге ночью работали городские коммунальные службы."
    assert validate_russian_material(title, body, "ru")["accepted"]
    assert not validate_russian_material(title, body, "en")["accepted"]


def test_accepts_russian_text_when_parser_and_both_fields_agree():
    result = validate_russian_material(
        "Российская обсерватория обнаружила новую планету",
        "Российские астрономы сообщили о новой планете после наблюдений в течение нескольких месяцев.",
        "ru",
    )
    assert result["accepted"] is True
    assert result["language"] == "ru"


def test_accepts_russian_news_with_one_body_marker():
    result = validate_russian_material(
        "В Петербурге открыли новый музей",
        "В Петербурге открылся новый музей рядом с центром города для посетителей.",
        "ru",
    )
    assert result["accepted"] is True
    assert result["language"] == "ru"


def test_accepts_russian_weather_excerpt_with_one_body_marker():
    result = validate_russian_material(
        "Снег продолжит заваливать Петербург и Ленобласть",
        "Температура воздуха -2…-4°, в Ленинградской области -2…-7°. Ветер восточный 5-10 м/с.",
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


def test_missing_parser_signal_does_not_override_ambiguous_content():
    result = validate_russian_material("Краткий заголовок новости", "Несколько слов без языковых маркеров.", "unknown")
    assert result == {"accepted": False, "reason_code": "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"}


def test_pinned_title_recheck_requires_confident_russian_body():
    title = "Краткий заголовок новости"
    russian = "В Петербурге открыли новый музей для посетителей."
    assert not validate_russian_material(title, russian, "ru")["accepted"]
    assert validate_russian_material(title, russian, "ru", allow_uncertain_title=True)["accepted"]
    for rejected_title, body in (
        (title, "Краткий заголовок новости. Заголовок новости."),
        ("Това е важна новина за хората", russian),
        ("New museum opens today", russian),
        ("Зал", russian),
    ):
        assert not validate_russian_material(
            rejected_title, body, "ru", allow_uncertain_title=True,
        )["accepted"]


def test_recognizes_russian_verb_forms_in_local_news_excerpt():
    title = "Свалка рядом с дачным посёлком"
    body = "Внезапная свалка строительного мусора появилась в Ломоносовском районе Ленобласти."
    assert validate_russian_material(title, body, "ru")["reason_code"] == "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"
    assert validate_russian_material(title, body, "ru", allow_uncertain_title=True)["accepted"]
    assert not validate_russian_material(title, body + " Днес представиха проекта.", "ru",
                                         allow_uncertain_title=True)["accepted"]


def test_explicit_non_russian_parser_signal_conflicts_with_russian_text():
    result = validate_russian_material(
        "Российская обсерватория обнаружила новую планету",
        "Российские астрономы сообщили о новой планете после наблюдений в течение нескольких месяцев.",
        "bg-BG",
    )
    assert result == {
        "accepted": False,
        "reason_code": "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED",
    }


def test_missing_or_malformed_parser_tag_uses_actual_russian_text_evidence():
    text = "Российские астрономы сообщили о новой планете после наблюдений в течение нескольких месяцев."
    title = "Российская обсерватория обнаружила новую планету"
    from max_postiz_agent.collectors import normalize_language_tag

    for parser_language in ("auto", "und", "ru;ignored", "ru-" + ("x" * 80)):
        assert normalize_language_tag(parser_language) == ""
        result = validate_russian_material(title, text, parser_language)
        assert result["accepted"] is True

    from max_postiz_agent.collectors import detect_language_evidence

    evidence = detect_language_evidence(text, parser_language="auto")
    assert evidence["language"] == "ru"
    assert evidence["parser_language"] == ""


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
def test_language_gate_rejects_ambiguous_or_non_russian_cyrillic(title, text):
    result = validate_russian_material(title, text, "ru")
    assert result["accepted"] is False
    assert result["reason_code"] in {
        "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN",
        "NEWS_RU_TITLE_NOT_RUSSIAN",
        "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    }


def test_russian_looking_title_with_bulgarian_body_is_rejected():
    result = validate_russian_material(
        "В Петербурге сегодня открыли новый объект",
        "Това е много важна новина, която беше съобщена от институциите. "
        "Хората очакват повече подробности за събитието.",
        "ru",
    )
    assert result == {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}


def test_bulgarian_with_shared_industry_words_does_not_pass_new_russian_markers():
    result = validate_russian_material(
        "Избранный избранному металлолом не прощает",
        "Общинският комитет обсъди металлолом и старо желязо в района на заседанието. "
        "Комисията подготви местни данни за жителите. Разошлись во взглядах.",
        "ru",
    )
    assert result["accepted"] is False


def test_bulgarian_body_with_one_russian_insertion_is_still_rejected():
    result = validate_russian_material(
        "В Петербурге сегодня открыли новый объект",
        "Общинският съвет разгледа планът за строителни дейности в района, сегодня.",
        "ru",
    )
    assert result == {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}


def test_bulgarian_body_without_old_markers_and_one_russian_insertion_is_rejected():
    result = validate_russian_material(
        "В Петербурге сегодня открыли новый объект",
        "Днес представиха нов план за строителни дейности в района след подробен "
        "преглед на местните данни и проекта, сегодня.",
        "ru",
    )
    assert result == {"accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"}


def test_russian_use_of_vazhna_does_not_trigger_bulgarian_classifier():
    result = validate_russian_material(
        "В Петербурге утвердили важное решение",
        "Эта мера важна для Петербурга и поможет сохранить исторические здания.",
        "ru",
    )
    assert result["accepted"] is True


def test_default_language_profile_keeps_its_original_marker_vocabulary():
    from max_postiz_agent.collectors import detect_language_evidence

    russian = "Избранный кандидат получил поддержку после длительного обсуждения проекта."
    assert detect_language_evidence(russian)["language"] == "und"
    assert detect_language_evidence(
        russian, min_russian_markers=1, marker_profile="news_ru"
    )["language"] == "ru"

    bulgarian = "Днес представиха нов план за строителни дейности в района след подробен преглед."
    assert detect_language_evidence(bulgarian + " сегодня")["language"] == "und"
    assert detect_language_evidence(
        bulgarian + " сегодня",
        min_russian_markers=1,
        min_bulgarian_markers=1,
        marker_profile="news_ru",
    )["language"] == "bg"


def test_short_ambiguous_title_does_not_pass_on_body_language_alone():
    result = validate_russian_material(
        "Событие",
        "Сегодня в Петербурге сообщили о новой городской инициативе для жителей района.",
        "ru",
    )
    assert result == {"accepted": False, "reason_code": "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"}


def test_language_tags_are_normalized_and_uzbek_tajik_characters_are_rejected():
    russian = validate_russian_material(
        "Российская обсерватория обнаружила новую планету",
        "Российские астрономы сообщили о новой планете после наблюдений в течение нескольких месяцев.",
        "ru-RU",
    )
    assert russian["accepted"] is True

    from max_postiz_agent.collectors import detect_language_evidence

    non_russian = detect_language_evidence(
        "Ғоялар ва маълумотлар ҳақида муҳим хабар берилди. Қишлоқ аҳолиси янги қарорни кутмоқда.",
        parser_language="ru",
    )
    assert non_russian["language"] == "non_ru_cyrillic"
    assert non_russian["non_russian_cyrillic"]

    rejected = validate_russian_material(
        "Ғоялар ҳақида муҳим хабар берилди",
        "Ғоялар ва маълумотлар ҳақида муҳим хабар берилди. Қишлоқ аҳолиси янги қарорни кутмоқда.",
        "ru-RU",
    )
    assert rejected == {
        "accepted": False,
        "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    }


@pytest.mark.parametrize(("title", "text", "reason"), [
    (
        "Това е важна новина за хората",
        "Това е много важна новина, която беше съобщена от институциите. "
        "Хората очакват повече подробности за събитието.",
        "SOURCE_LANGUAGE_NOT_RU",
    ),
    (
        "В Петербурге сегодня открыли новый объект",
        "Това е много важна новина, която беше съобщена от институциите. "
        "Хората очакват повече подробности за събитието.",
        "SOURCE_LANGUAGE_NOT_RU",
    ),
    (
        "Событие",
        "Сегодня в Петербурге сообщили о новой городской инициативе для жителей района.",
        "SOURCE_LANGUAGE_UNCERTAIN",
    ),
])
@pytest.mark.parametrize("record_poll_cursor", [True, False])
def test_non_russian_or_ambiguous_material_is_quarantined_before_preparation(title, text, reason, record_poll_cursor):
    from types import SimpleNamespace

    from max_postiz_agent.collectors import Item, detect_language_evidence
    from max_postiz_agent.service import Service

    evidence = detect_language_evidence(
        "Това е важна новина за хората. Институциите съобщиха подробности за събитието.",
        parser_language="ru",
    )

    assert evidence["language"] == "bg"
    assert evidence["heuristic_language"] == "bg"

    audit = []

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, model, _key):
            assert model.__name__ == "Cursor"
            assert record_poll_cursor, "prepare-only ingest has no Hub polling cursor"
            return SimpleNamespace(last_success=None, next_due=None, status=None, data=None)

        def add(self, _value):
            pytest.fail("a quarantined non-Russian item must not create material, story or job")

        def flush(self):
            pytest.fail("a quarantined non-Russian item must not flush database rows")

        def scalar(self, *_args):
            pytest.fail("a quarantined non-Russian item must not enter deduplication/preparation")

    class SessionAccessor:
        def __call__(self):
            return Session()

        def begin(self):
            return Session()

    class FakeDB:
        session = SessionAccessor()

        @staticmethod
        def audit(_session, _actor, action, _subject, **details):
            audit.append((action, details))

    source = {
        "enabled": True,
        "rights": {"verified": True},
        "purpose": "news",
        "language_hint": "ru",
        "type": "rss",
        "max_items_per_run": 10,
        "article_url_policy": {"origin": "https://news.example.test", "path_prefixes": ["/spb"]},
        "channel_ids": [],
        "interval_seconds": 3600,
    }
    service = Service.__new__(Service)
    service.settings = SimpleNamespace(source=lambda _source_id: source)
    service.db = FakeDB()
    service.editor = SimpleNamespace(mode="dry_run")
    item = Item(
        external_id="bg-1",
        title=title,
        text=text,
        url="https://news.example.test/spb/event-1",
        published_at=1_798_000_000,
        language="ru",
    )

    assert service.ingest("spb-feed", [item], record_poll_cursor=record_poll_cursor) == 0
    assert len(audit) == 1
    assert audit[0][0] == "source_language_quarantined"
    assert audit[0][1]["reason_code"] == reason
    evidence = audit[0][1]["language_evidence"]
    assert evidence["title"]["language"] != "ru" or evidence["body"]["language"] != "ru"


@pytest.mark.parametrize("joint_recheck", [False, True])
def test_hub_ingest_verifies_joint_language_or_prepare_only_pinned_review(tmp_path, joint_recheck):
    from types import SimpleNamespace

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from max_postiz_agent.collectors import Item
    from max_postiz_agent.db import Audit, Cursor, Database, Material, Story
    from max_postiz_agent.service import Service

    engine = create_engine(f"sqlite:///{tmp_path / 'news.db'}")
    for model in (Audit, Cursor, Material, Story):
        model.__table__.create(engine)
    db = Database.__new__(Database)
    db.session = sessionmaker(engine)
    source = {
        "enabled": True, "rights": {"verified": True}, "purpose": "news",
        "language_hint": "ru", "type": "rss", "max_items_per_run": 10,
        "article_url_policy": {"origin": "https://news.example.test", "path_prefixes": ["/spb"]},
        "channel_ids": [], "interval_seconds": 3600,
    }
    service = Service.__new__(Service)
    service.settings = SimpleNamespace(source=lambda _: source)
    service.db = db
    service.editor = SimpleNamespace(mode="dry_run")
    title, body = (
        (_VSEVOLOZHSK_TITLE, _VSEVOLOZHSK_BODY) if joint_recheck
        else ("Краткий заголовок новости", "В Петербурге открыли новый музей для посетителей.")
    )
    item = Item("pinned", title, body, "https://news.example.test/spb/event-1", 1_798_000_000, "ru")
    with db.session.begin() as conn:
        conn.add(Cursor(id="spb-feed"))
    try:
        if joint_recheck:
            assert service.ingest("spb-feed", [item]) == 1
        else:
            assert service.ingest("spb-feed", [item], pinned_title_review=True) == 0
            assert service.ingest("spb-feed", [item], record_poll_cursor=False) == 0
            assert service.ingest("spb-feed", [item], record_poll_cursor=False, pinned_title_review=True) == 1
        with db.session() as conn:
            assert conn.scalars(select(Material)).one().title == item.title
            audit = conn.scalars(select(Audit).where(Audit.action == "source_language_verified")).one()
            field = "joint_news_ru_recheck" if joint_recheck else "pinned_title_review"
            assert audit.details["language_evidence"][field] is True
    finally:
        engine.dispose()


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

    assert at_boundary == {"accepted": False, "reason_code": "NEWS_RU_TITLE_LANGUAGE_UNCERTAIN"}
    assert below_boundary_in_body == {
        "accepted": False, "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN"
    }
    assert below_boundary_in_title == {
        "accepted": False,
        "reason_code": "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN",
    }


def test_local_news_with_feminine_reporting_verb():
    title = "На Рябовском шоссе в Петербурге автомобиль сбил женщину"
    body = (
        "Полиция Красногвардейского района проверяет обстоятельства ДТП на Рябовском шоссе. "
        "Об этом сообщила пресс-служба управления МВД."
    )
    assert validate_russian_material(title, body, "ru")["accepted"] is True


def test_cyrillic_body_without_language_markers_has_distinct_reason():
    title = "В Петербурге сегодня открыли новый объект"
    body = "Ремонт завершён. Бригада проверила исправность оборудования и освещение."
    assert validate_russian_material(title, body, "ru") == {
        "accepted": False,
        "reason_code": "NEWS_RU_BODY_LANGUAGE_UNCERTAIN",
    }


@pytest.mark.parametrize("mark", ["№", "№ ", "№\u202f", "№\xa0", "No ", "NO ", "№ ABC ", "Nº "])
def test_numero_before_digits_does_not_invent_latin_letters(mark):
    title = f"В Гимназии {mark}397 им. Г. В. Старовойтовой состоялось районное родительское собрание"
    body = f"В Петербурге в гимназии {mark}397 состоялось районное собрание. В нём приняли участие 110 родителей."
    gate = validate_russian_material(title, body, "ru", allow_uncertain_title=True, strict_uncertain_title=True)
    assert gate["accepted"] is (mark.strip() == "№")


def test_vm113_hub_diagnostic(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from max_postiz_agent.collectors import Item
    from max_postiz_agent.db import Audit, Cursor, Database, Material, Story
    from max_postiz_agent.service import Service

    engine = create_engine(f"sqlite:///{tmp_path / 'news.db'}")
    for model in (Audit, Cursor, Material, Story):
        model.__table__.create(engine)
    db = Database.__new__(Database)
    db.session = sessionmaker(engine)
    source = {
        "enabled": True, "rights": {"verified": True}, "purpose": "news",
        "language_hint": "ru", "type": "rss", "max_items_per_run": 10,
        "article_url_policy": {"origin": "https://news.example.test", "path_prefixes": ["/spb"]},
        "channel_ids": [], "interval_seconds": 3600,
    }
    service = Service.__new__(Service)
    service.settings = SimpleNamespace(source=lambda _: source)
    service.db = db
    service.editor = SimpleNamespace(mode="dry_run")

    title = "Мокрый снег и плюсовая температура ожидаются в Петербурге"
    body = "Температура воздуха в течение суток составит от −1 до +1 градуса."
    item = Item("weather", title, body, "https://news.example.test/spb/event-1", 1_798_000_000, "ru")
    from max_postiz_agent.collectors import detect_language

    diagnostic = {"parser_signal": detect_language(title + " " + body),
                  "check": {"accepted": False, "reason_code": "NEWS_RU_BODY_LANGUAGE_UNCERTAIN"}}
    try:
        monkeypatch.setenv("NEWS_RU_INPUT_DIAGNOSTIC", "1")
        monkeypatch.setenv("EDITORIAL_INSTANCE_ID", "news-ru-production-vm113")
        with pytest.raises(ValueError, match="NEWS_RU_DIAGNOSTIC_INVALID"):
            service.ingest("spb-feed", [item], input_language_diagnostic=diagnostic)
        def ingest():
            return service.ingest("spb-feed", [item], record_poll_cursor=False,
                                  input_language_diagnostic=diagnostic)

        with monkeypatch.context() as wrong:
            wrong.setenv("EDITORIAL_INSTANCE_ID", "another-instance")
            with pytest.raises(ValueError, match="NEWS_RU_DIAGNOSTIC_INVALID"):
                ingest()
        assert ingest() == 1
        assert ingest() == 0
        with db.session() as conn:
            assert conn.scalars(select(Material)).one().text == body
            audit = conn.scalars(select(Audit)).one()
            assert audit.action == "source_language_diagnostic"
            assert audit.details["language_evidence"]["input_language_diagnostic"] == diagnostic
    finally:
        engine.dispose()
