"""Unit contracts for append-only deterministic NEWS event planning."""

import json
from pathlib import Path

import pytest

from news_events import plan_news_observation


PROFILE = json.loads((Path(__file__).parent / "examples" / "news.json").read_text(encoding="utf-8"))


def profile_with_sources():
    value = json.loads(json.dumps(PROFILE, ensure_ascii=False))
    value["sources"] = [
        {"source_id": "wire-a", "enabled": False, "publisher_group": "agency-a",
         "publisher_group_evidence_hash": "a" * 64},
        {"source_id": "wire-a-copy", "enabled": False, "publisher_group": "agency-a",
         "publisher_group_evidence_hash": "a" * 64},
        {"source_id": "wire-b", "enabled": False, "publisher_group": "agency-b",
         "publisher_group_evidence_hash": "b" * 64},
        {"source_id": "wire-unknown", "enabled": False},
    ]
    return value


def candidate(**updates):
    value = {
        "source_id": "wire-a", "external_id": "item-1",
        "url": "https://news.example.test/story?id=7&utm_source=feed#section",
        "title": "Central bank releases new statement",
        "text": "Officials describe the latest policy decision and next steps.",
        "published_at": 1_000,
    }
    value.update(updates)
    return value


def stored(plan):
    return {**plan["observation"], "event_id": plan["event_id"]}


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("kind", ["telegram", "max"])
def test_fire_brief_keeps_both_observations_without_second_event(reverse, kind):
    profile, brief, dispatch = fire_pair(kind)
    if reverse:
        brief, dispatch = dispatch, brief
    prior = plan_news_observation(profile, [], brief)
    history = [{**stored(prior), "gate_accepted": True, "decision": "new_event"}]
    if not reverse:
        dispatch["text"] = dispatch["text"].replace("Пострадал мужчина", "Пострадал один мужчина")
        dispatch["text"] += " Эвакуация не потребовалась."
    result = plan_news_observation(profile, history, dispatch)
    assert result["decision"] == "ambiguous_cluster_review"
    assert result["reason_codes"] == ["POSSIBLE_CROSS_PLATFORM_INCIDENT"]
    assert result["event_id"] is None
    assert result["observation"]["url"] == dispatch["url"]
    assert result["related_observation_ids"] == [prior["observation"]["observation_id"]]


def fire_pair(kind):
    profile, brief, dispatch = messenger_pair()
    profile["sources"][0]["kind"] = "rss"
    profile["sources"][1]["kind"] = kind
    brief.update(title="В Курортном районе Петербурга мужчина пострадал при пожаре",
                 text="Возгорание возникло в подвальном помещении.", url="https://example.org/fire")
    dispatch.update(title="Во время пожара в Курортном районе пострадал человек",
                    text="Пожар произошёл в подвале дома на улице Тестовой. Пострадал мужчина.",
                    url="https://max.ru/example/1" if kind == "max" else "https://t.me/example/1")
    return profile, brief, dispatch


@pytest.mark.parametrize("change", ["place", "victim", "facility", "late", "repeat", "address",
                                    "same_kind", "strict", "negation", "rejected", "town"])
def test_fire_brief_unrelated_or_conflicting(change):
    profile, brief, dispatch = fire_pair("max")
    if change == "place":
        dispatch["title"] = dispatch["title"].replace("Курортном", "Невском")
    if change == "victim":
        dispatch["text"] = dispatch["text"].replace("Пострадал мужчина", "Пострадала женщина")
    if change == "facility":
        dispatch["text"] = dispatch["text"].replace("подвале", "гараже")
    if change == "late":
        dispatch["published_at"] = brief["published_at"] + 1801
    if change == "repeat":
        dispatch["title"] += " повторно"
    if change == "address":
        brief["text"] += " Адрес — улица Другая, дом 4."
    if change == "same_kind":
        profile["sources"][0]["kind"] = "max"
    if change == "negation":
        dispatch["text"] = dispatch["text"].replace("Пострадал мужчина", "Мужчина не пострадал")
    if change == "town":
        brief["text"] += " В Зеленогорске."
        dispatch["text"] += " В Сестрорецке."
    first = plan_news_observation(profile, [], brief)
    history = [{**stored(first), "gate_accepted": change != "rejected", "decision": "new_event"}]
    plan = plan_news_observation(profile, history, dispatch,
                                 similarity_threshold=1 if change == "strict" else 0.86)
    assert plan["decision"] == "new_event"


def messenger_pair():
    profile = profile_with_sources()
    profile["sources"] = [
        {"source_id": "wire-a", "kind": "telegram"},
        {"source_id": "wire-a-copy", "kind": "max"},
    ]
    title = "В Петербурге открыли новый пешеходный мост"
    lead = "Жители Приморского района теперь могут пешком добраться до станции метро через парк."
    extra = (" На торжественной церемонии выступили музыканты городского оркестра. "
             "Проект благоустройства включал установку освещения, скамеек, урн, ограждения, "
             "укладку плитки, озеленение набережной, ремонт тротуара и обустройство велодорожки.")
    first = candidate(title=title, text=title + "\n\n" + lead, url="https://t.me/wire/70")
    second = candidate(source_id="wire-a-copy", external_id="mirror", title=title,
                       text=title + "\n" + lead + "\n" + extra,
                       url="https://max.ru/wire/post", published_at=1600)
    return profile, first, second


@pytest.mark.parametrize("reverse", [False, True])
def test_messenger_mirrors_share_event_but_keep_distinct_observations(reverse):
    profile, first, second = messenger_pair()
    if reverse:
        first, second = second, first
    initial = plan_news_observation(profile, [], first)
    result = plan_news_observation(profile, [stored(initial)], second)
    assert result["decision"] == "related_event_observation"
    assert result["event_id"] == initial["event_id"]
    assert result["observation"]["observation_id"] != initial["observation"]["observation_id"]
    assert result["observation"]["url"] == second["url"]
    assert result["independent_publisher_groups"] == []
    assert result["related_observation_ids"] == [initial["observation"]["observation_id"]]


@pytest.mark.parametrize("change", ["different_lead", "generic", "late", "rss", "strict"])
def test_messenger_mirror_needs_specific_lead_and_close_publication_times(change):
    profile, first, second = messenger_pair()
    options = {}
    if change == "different_lead":
        second["text"] = second["text"].replace("могут", "не могут")
    elif change == "generic":
        lead = first["text"].splitlines()[-1]
        for item in (first, second):
            item["text"] = item["text"].replace(lead, "Подробности ниже.")
    elif change == "late":
        second["published_at"] += 7200
    elif change == "rss":
        profile["sources"][1]["kind"] = "rss"
    else:
        options["similarity_threshold"] = 1
    initial = plan_news_observation(profile, [], first)
    result = plan_news_observation(profile, [stored(initial)], second, **options)
    assert result["decision"] == "new_event"


def test_messenger_mirror_keeps_numeric_conflict_for_review():
    profile, first, second = messenger_pair()
    second["text"] += " Установили 30 фонарей."
    initial = plan_news_observation(profile, [], first)
    result = plan_news_observation(profile, [stored(initial)], second)
    assert result["decision"] == "conflict_review"
    assert result["fact_conflict"] is True


def test_new_event_plan_is_stable_and_normalizes_tracking_parameters():
    profile = profile_with_sources()
    first = plan_news_observation(profile, [], candidate())
    second = plan_news_observation(profile, [], candidate())
    assert first["decision"] == "new_event"
    assert first["event_id"] == second["event_id"]
    assert first["observation"]["observation_id"] == second["observation"]["observation_id"]
    assert first["observation"]["url"] == "https://news.example.test/story?id=7"


def test_same_source_exact_replay_is_duplicate_and_keeps_same_observation_identity():
    profile = profile_with_sources()
    initial = plan_news_observation(profile, [], candidate())
    replay = plan_news_observation(profile, [stored(initial)], candidate())
    assert replay["decision"] == "duplicate"
    assert replay["observation"]["observation_id"] == initial["observation"]["observation_id"]


def test_same_canonical_url_is_never_counted_as_independent_confirmation():
    profile = profile_with_sources()
    initial = plan_news_observation(profile, [], candidate())
    repost = candidate(source_id="wire-b", external_id="mirror-id")
    result = plan_news_observation(profile, [stored(initial)], repost)
    assert result["decision"] == "duplicate"
    assert result["reason_codes"] == ["SAME_CANONICAL_URL_ALREADY_SEEN"]


def test_timestamp_change_preserves_a_distinct_observation_even_when_content_is_same():
    profile = profile_with_sources()
    initial = plan_news_observation(profile, [], candidate())
    later = plan_news_observation(profile, [stored(initial)], candidate(updated_at=1_200))
    assert later["decision"] == "duplicate"
    assert later["observation"]["observation_id"] != initial["observation"]["observation_id"]


def test_changed_same_url_is_possible_update_and_preserves_previous_revision_reference():
    profile = profile_with_sources()
    initial = plan_news_observation(profile, [], candidate())
    updated = candidate(text="Officials describe the latest policy decision and next steps today.",
                        updated_at=1_200)
    plan = plan_news_observation(profile, [stored(initial)], updated)
    assert plan["decision"] == "possible_update"
    assert "REVIEW_REQUIRED" in plan["reason_codes"]
    assert plan["related_observation_ids"] == [initial["observation"]["observation_id"]]
    assert plan["observation"]["observation_id"] != initial["observation"]["observation_id"]


@pytest.mark.parametrize(("source_id", "decision", "groups"), [
    ("wire-b", "independent_confirmation", ["agency-a", "agency-b"]),
    ("wire-a-copy", "same_publisher_repost", ["agency-a"]),
    ("wire-unknown", "confirmation_unverified", ["agency-a"]),
])
def test_cross_source_repeat_distinguishes_verified_publisher_groups(source_id, decision, groups):
    profile = profile_with_sources()
    initial = plan_news_observation(profile, [], candidate())
    cross_post = candidate(source_id=source_id, external_id="copied-item",
                           url=f"https://{source_id}.example.test/repost")
    result = plan_news_observation(profile, [stored(initial)], cross_post)
    assert result["decision"] == decision
    assert result["independent_publisher_groups"] == groups


def test_three_sources_share_event_and_later_revision_stays_linked():
    profile = profile_with_sources()
    first = plan_news_observation(profile, [], candidate())
    same_publisher = plan_news_observation(
        profile, [stored(first)],
        candidate(source_id="wire-a-copy", external_id="copy-1",
                  url="https://mirror.example.test/story"),
    )
    independent = plan_news_observation(
        profile, [stored(first), stored(same_publisher)],
        candidate(source_id="wire-b", external_id="wire-b-1",
                  url="https://agency-b.example.test/story"),
    )
    assert first["decision"] == "new_event"
    assert same_publisher["decision"] == "same_publisher_repost"
    assert independent["decision"] == "independent_confirmation"
    assert {first["event_id"], same_publisher["event_id"], independent["event_id"]} == {
        first["event_id"]
    }

    update = plan_news_observation(
        profile, [stored(first), stored(same_publisher), stored(independent)],
        candidate(text="Officials describe a revised policy decision and next steps today.",
                  updated_at=1_200),
    )
    assert update["decision"] == "possible_update"
    assert update["event_id"] == first["event_id"]
    assert first["observation"]["observation_id"] in update["related_observation_ids"]


def test_numeric_conflict_same_url_requires_review_and_never_auto_merges_revisions():
    profile = profile_with_sources()
    initial = plan_news_observation(profile, [], candidate(text="The bank held rates at 4.5 percent."))
    changed = candidate(text="The bank held rates at 5.5 percent.", updated_at=1_200)
    result = plan_news_observation(profile, [stored(initial)], changed)
    assert result["decision"] == "conflict_review"
    assert result["reason_codes"] == ["NUMERIC_FACTS_DIFFER"]
    assert result["fact_conflict"] is True


def test_multiple_existing_clusters_are_not_merged_automatically():
    profile = profile_with_sources()
    first = plan_news_observation(profile, [], candidate())
    second = plan_news_observation(profile, [], candidate(
        external_id="item-2", url="https://other.example.test/story",
        title="Central bank releases new statement",
        text="Officials describe the latest policy decision and next steps.",
    ))
    ambiguous = plan_news_observation(profile, [stored(first), stored(second)], candidate(
        external_id="item-3", url="https://another.example.test/story",
    ))
    assert ambiguous["decision"] == "ambiguous_cluster_review"
    assert ambiguous["event_id"] is None
    assert "MULTIPLE_EVENT_MATCHES" in ambiguous["reason_codes"]


@pytest.mark.parametrize("bad", [
    {"url": "http://news.example.test/story"},
    {"url": "https://user:pass@news.example.test/story"},
    {"published_at": None},
    {"published_at": 10**1000},
    {"published_at": float("inf")},
    {"updated_at": True},
    {"updated_at": 10**1000},
    {"external_id": ""},
])
def test_invalid_identity_or_time_is_rejected(bad):
    with pytest.raises(ValueError):
        plan_news_observation(profile_with_sources(), [], candidate(**bad))


def test_oversized_timestamp_in_history_is_ignored_for_time_window_matching():
    prior = plan_news_observation(
        profile_with_sources(), [],
        candidate(external_id="old", url="https://prior.example.test/item",
                  title="Local transit advisory", text="Service is delayed on line seven."),
    )
    prior_row = {**stored(prior), "published_at": 10**1000}
    result = plan_news_observation(
        profile_with_sources(), [prior_row],
        candidate(external_id="new", url="https://different.example.test/story"),
    )
    assert result["decision"] == "new_event"


def test_similar_other_source_timestamp_does_not_suppress_exact_source_update():
    profile = profile_with_sources()
    initial = plan_news_observation(profile, [], candidate(published_at=100))
    other = plan_news_observation(
        profile, [], candidate(source_id="wire-b", external_id="other", published_at=200,
                               url="https://other.example.test/story"),
    )
    history = [stored(initial), {**stored(other), "event_id": initial["event_id"]}]
    update = plan_news_observation(
        profile, history,
        candidate(text="Officials describe the latest policy decision and next steps today.",
                  published_at=100, updated_at=150),
    )
    assert update["decision"] == "possible_update"
