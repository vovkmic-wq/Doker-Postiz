"""Проверка соединения инертного каталога со штатной статистикой NEWS."""
import json
from pathlib import Path

import pytest

import news_catalog_status as status


def catalog():
    path = Path(__file__).parent / "source-candidates" / "565_candidates.disabled.json"
    return json.loads(path.read_bytes())["candidates"]


def test_catalog_no_implicit_activation_or_reference_routes():
    rows = catalog()
    report = status.catalog_report(rows, [], relay_urls=[])
    assert len(report["rows"]) == sum(report["by_status"].values()) == 565
    assert len({r["candidate_id"] for r in report["rows"]}) == 565
    assert all(r["primary_url"] for r in report["rows"])
    routes = [route for r in report["rows"] for route in r["routes"]]
    assert sum(r["kind"] == "rss" for r in routes) == 150
    assert not any(r["allowed_uses"] for r in routes)
    assert all(r["reason"] for r in routes)
    assert not any(r["status"] in ("active", "collect_only") for r in routes)


def test_one_exact_route_one_editorial_row_no_implicit_aliases():
    rows = catalog()
    url = next(e["url"] for r in rows for e in r["endpoints"] if e["field"] == "rss")
    live = dict(url=url, kind="rss", source_id="fixture", status="collect_only", reason="PREPARATION_EXCLUDED")
    other = {**live, "url": url + "?other=1", "source_id": "other"}
    report = status.catalog_report(rows, [live, other])
    assert report["outside_catalog"] == [other]
    assert report["by_status"]["collect_only"] == 1
    assert all(not e["runtime_eligible"] for r in rows for e in r["endpoints"])
    with pytest.raises(ValueError, match="AMBIGUOUS_RUNTIME"):
        status.catalog_report(rows, [live, live])


def test_metrics_scoped_to_profile_and_revision(monkeypatch):
    source = dict(source_id="demo", kind="rss", url="https://example.invalid/rss",
                  rights=dict(status="verified", allowed_uses=["link", "summary"]))
    record = dict(revision="revision", config=dict(instance_id="news-a", profile="news",
                  freshness=dict(poll_interval_seconds=300), sources=[source]))
    activation = dict(instance_id="news-a", profile_revision="revision", activation_revision=3,
                      source_ids=["demo"], state="polling")
    stats = {}

    def read(conn, instance, revision, profile_revision):
        assert (instance, revision, profile_revision) == ("news-a", 3, "revision")
        return {"demo": stats}

    monkeypatch.setattr(status, "read_poll_metrics", read)

    def state(excluded=(), now=1000):
        return status.runtime_rows(None, record, activation, excluded=excluded, now=now)[0]["status"]

    assert state() == "candidate"
    stats.update(last_success_at=900, next_poll_at=1200, outcome="not_modified")
    assert state() == "active"
    assert state(now=1501) == "limited"
    assert state(["demo"]) == "collect_only"
    stats.update(outcome="failure", error="FETCH_FAILED")
    assert state() == "limited"
    activation["pause_pending"] = True
    assert state() == "disabled"
    activation["instance_id"] = "news-b"
    with pytest.raises(ValueError, match="SCOPE_MISMATCH"):
        state()
