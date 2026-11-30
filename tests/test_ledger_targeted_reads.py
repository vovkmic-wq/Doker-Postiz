"""PostgreSQL projections preserve ledger order and reserve policy semantics."""

from max_postiz_agent.article_cycle import HourlyArticleCycle
from max_postiz_agent.article_reserve import ready_for_policy
from max_postiz_agent.server_models import EditorialLedger
from max_postiz_agent.server_state import DatabaseArticleLedger

pytest_plugins = ["test_hub_postgres"]


def test_postgres_projections_match_full_history(pg_hub):
    core, _ = pg_hub
    records = [
        {"id": "legacy", "state": "quality_ready"},
        {"id": "published", "state": "published", "presentation_contract": "illustrated"},
        {"id": "ready", "state": "quality_ready", "presentation_contract": "illustrated"},
    ]
    with core.db.session.begin() as session:
        session.add(EditorialLedger(id="hourly", revision=1, payload={"records": records}))
    ledger = DatabaseArticleLedger(HourlyArticleCycle(core))
    assert ledger.read_records(record_id="ready") == records[2:]
    assert ledger.read_records(record_id="missing") == []
    assert ledger.read_records(exclude_states={"published"}) == [records[0], records[2]]
    for presentation in (None, "illustrated", "other"):
        policy = {"presentation_contract": presentation}
        assert ledger.read_records(state="quality_ready", presentation=presentation, count=True) == sum(
            ready_for_policy(record, policy) for record in records)


def test_status_reads_one_stable_record(pg_hub, monkeypatch):
    core, _ = pg_hub
    record = {"id": "ready", "state": "quality_ready"}
    with core.db.session.begin() as session:
        session.add(EditorialLedger(id="hourly", revision=1, payload={"records": [record]}))
    cycle = HourlyArticleCycle(core)
    monkeypatch.setattr(cycle, "_policy", lambda **kwargs: {})

    def unexpected(*args):
        raise AssertionError("stable status accessed the full write base")

    monkeypatch.setattr(cycle, "_load", unexpected)
    monkeypatch.setattr(cycle, "_save", unexpected)
    assert cycle.status("ready") == record
