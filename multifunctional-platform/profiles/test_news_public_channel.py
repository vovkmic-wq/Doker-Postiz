import pytest

from news_public_channel import max_candidate, max_index, telegram_candidates

DATE = "2026-12-19T19:10:24+03:00"
URL = "https://max.ru/spb/abc"
INDEX = f'<a class="channel-post" href="{URL}"><p class="channel-post__content">Транспорт…</p><time datetime="{DATE}"></time></a>'
DETAIL = f'<link rel="canonical" href="{URL}"><div><time class="date" datetime="{DATE}"></time></div><p class="paragraph">Транспорт Петербурга</p>'
TG = f'<div class="tgme_widget_message" data-post="spbprav/1"><div class="tgme_widget_message_text">Транспорт<br>Петербурга</div><a class="tgme_widget_message_date" href="https://t.me/spbprav/1"><time datetime="{DATE}"></time></a></div>'


def test_telegram_stable_identity_and_partial_rejection():
    bad = TG.replace("prav/1", "prav/2").replace(DATE, "bad")
    items, errors = telegram_candidates("city", "spbprav", (bad + TG + TG).encode())
    assert len(items) == 1 and len(errors) == 1
    assert items[0]["published_at"] == 1797696624
    assert items[0]["text"] == "Транспорт\nПетербурга"
    assert items[0]["external_id"] == "https://t.me/spbprav/1"
    assert items == telegram_candidates("city", "spbprav", TG.encode())[0]


def test_telegram_scope_and_edits():
    with pytest.raises(ValueError, match="CHANNEL_ID_MISMATCH"):
        telegram_candidates("city", "other", TG.encode())
    with pytest.raises(ValueError, match="CHANNEL_REVISION_CONFLICT"):
        telegram_candidates("city", "spbprav", (TG + TG.replace("Транспорт", "Мосты")).encode())
    for bad in (
        TG.replace("t.me", "example.org"),
        TG.replace("+03:00", ""),
        TG.replace("Петербурга", "Петербурга…"),
    ):
        assert not telegram_candidates("city", "spbprav", bad.encode())[0]


def test_max_full_text():
    item = max_candidate("city", "spb", INDEX.encode(), URL, DETAIL.encode())
    assert item["text"] == "Транспорт Петербурга"
    assert item["external_id"] == URL
    assert item["published_at"] == 1797696624
    with pytest.raises(ValueError, match="CHANNEL_LINK_MISMATCH"):
        max_index("spb", INDEX.replace("/abc", "/abc?x=1").encode())


@pytest.mark.parametrize(
    "detail",
    [
        DETAIL.replace(URL, URL + "2"),
        DETAIL.replace("19:10", "19:11"),
        DETAIL.replace("Транспорт", "Мосты"),
        DETAIL.replace("Петербурга", "Петербурга…"),
    ],
)
def test_max_mismatched_evidence(detail):
    with pytest.raises(ValueError, match="CHANNEL_"):
        max_candidate("city", "spb", INDEX.encode(), URL, detail.encode())
