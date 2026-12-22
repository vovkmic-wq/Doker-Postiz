import pytest

from max_postiz_agent.editorial import validate_draft


@pytest.mark.parametrize("region", ["47", "78"])
def test_mchs_license_version_is_not_a_claim(region):
    url = f"https://{region}.mchs.gov.ru/deyatelnost/press-centr/novosti/5877311"
    text = "Спасатели напомнили туристам о регистрации маршрута."
    footer = (
        "\n\nМЧС России, сокращено и адаптировано. CC BY 4.0 — "
        "https://creativecommons.org/licenses/by/4.0/deed.ru\nИсточник: " + url
    )

    def check(body, source=url):
        material = dict(id="m", title="Туризм", text=text, url=source)
        draft = dict(
            title="Туризм",
            body=body,
            language="ru",
            source_ids=["m"],
            decision="accept",
            reason_codes=[],
            claims=[dict(text=text, quote=text, material_id="m")],
            confidence=1.0,
            payload={},
        )
        policy = dict(publication={"max_chars": 4000}, exclude_topics=[])
        return validate_draft(draft, [material], policy, model_verified=True)

    assert check(text + footer) == []
    for changed in (
        text + " Срок 4.0 дня." + footer,
        text + " Срок 13 дней." + footer,
        text + footer.replace("4.0", "5.0"),
        text + footer + footer,
        text + footer + " Дополнение.",
    ):
        assert "UNSUPPORTED_NUMBER" in check(changed)
    other = url.replace(".mchs.gov.ru", ".example.org")
    assert "UNSUPPORTED_NUMBER" in check(text + footer.replace(url, other), other)
    assert "MISSING_SOURCE_LINK" in check(text + footer.replace(url, other))
