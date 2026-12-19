from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path

import pytest

from finance_cbr_daily import METRIC, PUBLISHER, SOURCE_ID, SOURCE_URL, build_batch
from finance_facts import freshness_gate
from finance_source_policy import policy_sha256


_OBSERVED = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
_XML = b"""<ValCurs Date="05.12.2026">
<Valute><CharCode>JPY</CharCode><Nominal>100</Nominal><Value>50,1234</Value><VunitRate>0,501234</VunitRate></Valute>
<Valute><CharCode>EUR</CharCode><Nominal>1</Nominal><Value>88,22</Value><VunitRate>88,22</VunitRate></Valute>
<Valute><CharCode>IRR</CharCode><Nominal>100000</Nominal><Value>4,22298</Value><VunitRate>4,22298E-05</VunitRate></Valute>
</ValCurs>"""


def _batch(payload=_XML, *, state="enabled", publisher=PUBLISHER, observed_at=_OBSERVED):
    source = {
        "source_id": SOURCE_ID, "publisher": publisher, "url_template": SOURCE_URL,
        "rights_evidence_sha256": "a" * 64, "metrics": [METRIC],
        "instruments": ["JPY/RUB"], "currencies": ["RUB"], "availabilities": ["historical"],
    }
    policy = {
        "schema_version": "finance-source-policy-v1", "policy_id": "cbr-synthetic-test",
        "revision": 1, "instance_id": "finance-test", "state": state,
        "sources": [source] if state == "enabled" else [],
    }
    return build_batch(
        payload, instance_id="finance-test", source_policy=policy,
        source_policy_sha256=policy_sha256(policy), observed_at=observed_at, received_at=observed_at,
    )


def test_daily_rate_preserves_per_unit_value_effective_date_and_provenance():
    batch = _batch()
    fact, = batch["facts"]
    assert fact["instrument"] == "JPY/RUB"
    assert fact["value"] == "0.501234"
    assert fact["market_time"] == "2026-12-05T00:00:00+03:00"
    assert fact["source"]["content_sha256"] == hashlib.sha256(_XML).hexdigest()
    assert not freshness_gate(fact, now=_OBSERVED, ttl_seconds=86_400)["supports_current_claim"]


def test_recapture_keeps_fact_identity_and_archived_xml_digest():
    first = _batch()
    later = _batch(observed_at=_OBSERVED + timedelta(hours=1))
    assert first["batch_sha256"] != later["batch_sha256"]
    prior, = first["facts"]
    refreshed, = later["facts"]
    assert prior["fact_id"] == refreshed["fact_id"]
    assert prior["source"]["content_sha256"] == refreshed["source"]["content_sha256"]


@pytest.mark.parametrize("payload", [
    b"<!DOCTYPE ValCurs [<!ENTITY x 'test'>]>" + _XML,
    _XML.replace(b"05.12.2026", b"2026-12-05"),
    _XML.replace(b"<CharCode>EUR", b"<CharCode>JPY"),
    _XML.replace(b"0,501234", b"0,000000"),
    _XML.replace(b"<VunitRate>0,501234</VunitRate>", b""),
])
def test_ambiguous_or_unsafe_xml_is_rejected(payload):
    with pytest.raises(ValueError, match="FINANCE_CBR_XML_INVALID"):
        _batch(payload)


def test_disabled_and_mismatched_policy_are_rejected():
    with pytest.raises(ValueError, match="FINANCE_CBR_SOURCE_NOT_ENABLED"):
        _batch(state="disabled")
    with pytest.raises(ValueError, match="FINANCE_CBR_SOURCE_POLICY_MISMATCH"):
        _batch(publisher="fixture publisher")


def test_captured_cbr_xml_reaches_the_same_persisted_preview_and_profile(tmp_path, monkeypatch):
    """Replay the exact archived public bytes with fixture-only rights on an isolated PostgreSQL."""
    admin_dsn, writer_dsn, reader_dsn = (
        os.environ.get(f"EDITORIAL_FINANCE_CBR_TEST_{role}_DSN")
        for role in ("ADMIN", "WRITER", "READER")
    )
    if not all((admin_dsn, writer_dsn, reader_dsn)):
        pytest.skip("isolated CBR fixture admin, writer and reader DSNs are required")
    psycopg = pytest.importorskip("psycopg")
    endpoints = [psycopg.conninfo.conninfo_to_dict(dsn) for dsn in (admin_dsn, writer_dsn, reader_dsn)]
    scopes = {(endpoint.get("host"), endpoint.get("port"), endpoint.get("dbname")) for endpoint in endpoints}
    assert len(scopes) == 1
    host, _, dbname = next(iter(scopes))
    assert host == "127.0.0.1" and dbname and dbname.startswith("finance_cbr_") and dbname.endswith("_fixture")
    from finance_batch import validate_batch
    from finance_ingest_runner import run
    from finance_preview import build_persisted_preview
    import finance_profile_view as profile_view
    from finance_source_policy import canonical_policy_bytes
    from finance_store import initialize, provision_runtime_roles, reader_role, writer_role
    from news_store import initialize as initialize_events

    scope = "finance-db-fixture"
    assert endpoints[1]["user"] == writer_role(scope)
    assert endpoints[2]["user"] == reader_role(scope)
    assert len({endpoint["user"] for endpoint in endpoints}) == 3
    directory = Path(__file__).resolve().parent
    monkeypatch.syspath_prepend(str(directory.parent / "deployment/e6"))
    monkeypatch.syspath_prepend(str(directory.parent / "deployment/e8"))
    from provision_finance_reader import provision
    from seed_news_storage_admission import seed

    # This capture has no line endings to normalize. The fixture grant is not a production source decision.
    xml = (directory / "fixtures/cbr-official-20261205.xml").read_bytes()
    xml_sha256 = "536600dda1a4583ee3f6f3d879f211bd4d990b9c725162ea5404062702a90c6a"
    assert hashlib.sha256(xml).hexdigest() == xml_sha256
    rates = {"CNY/RUB": "12.4365", "EUR/RUB": "90.2736", "USD/RUB": "83.3782"}
    rights_sha256 = hashlib.sha256(b"E6 CBR synthetic fixture-only summary grant").hexdigest()
    source_policy = {
        "schema_version": "finance-source-policy-v1", "policy_id": "cbr-persisted-fixture",
        "revision": 1, "instance_id": scope, "state": "enabled",
        "sources": [{
            "source_id": SOURCE_ID, "publisher": PUBLISHER, "url_template": SOURCE_URL,
            "rights_evidence_sha256": rights_sha256, "metrics": [METRIC],
            "instruments": list(rates), "currencies": ["RUB"], "availabilities": ["historical"],
        }],
    }
    source_pin = policy_sha256(source_policy)
    captured_at = datetime.fromisoformat("2026-12-05T15:11:58.280940+00:00")
    review_at = datetime.fromisoformat("2026-12-06T00:00:00+00:00")
    batch = build_batch(
        xml, instance_id=scope, source_policy=source_policy, source_policy_sha256=source_pin,
        observed_at=captured_at, received_at=captured_at,
    )
    expected_ids = sorted(
        "cbr-" + hashlib.sha256(f"{SOURCE_ID}:2026-12-05:{instrument}:{rate}".encode()).hexdigest()
        for instrument, rate in rates.items()
    )
    assert sorted(row["fact_id"] for row in batch["facts"]) == expected_ids
    assert {row["instrument"]: row["value"] for row in batch["facts"]} == rates
    assert {row["market_time"] for row in batch["facts"]} == {"2026-12-05T00:00:00+03:00"}
    validated_batch = validate_batch(batch)

    with psycopg.connect(admin_dsn) as admin:
        assert admin.info.dbname == dbname
        assert admin.execute("SELECT to_regnamespace('editorial_finance') IS NULL").fetchone() == (True,)
        initialize(admin, instance_id=scope)
        provision_runtime_roles(admin, instance_id=scope)
        initialize_events(admin)
        provision(admin, scope, "events")

    batch_path = tmp_path / "cbr-batch.json"
    batch_path.write_text(json.dumps(batch, ensure_ascii=False), encoding="utf-8")
    policy_path = tmp_path / "source-policy.json"
    policy_path.write_bytes(canonical_policy_bytes(source_policy))
    reader_secret = tmp_path / "finance-reader"
    reader_secret.write_text(reader_dsn, encoding="utf-8")
    admission_dir = tmp_path / "admission"
    admission_dir.mkdir()
    seed(admission_dir, scope, profile="finance")
    view_env = {
        "EDITORIAL_INSTANCE_ID": scope,
        "EDITORIAL_FINANCE_SOURCE_POLICY_FILE": str(policy_path),
        "EDITORIAL_FINANCE_SOURCE_POLICY_SHA256": source_pin,
        "FINANCE_VIEW_EVENTS_DSN_FILE": str(reader_secret),
        "FINANCE_VIEW_FACTS_DSN_FILE": str(reader_secret),
        "FINANCE_VIEW_BATCH_FILE": str(batch_path),
    }
    for key, value in {
        **view_env, "EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
        "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(admission_dir), "E8_SYNTHETIC_TRANSPORT": "1",
    }.items():
        monkeypatch.setenv(key, value)
    first = run(batch_path, dsn=writer_dsn)
    assert first["counts"] == {"inserted": 3, "duplicate": 0, "conflict": 0}
    assert first["replayed"] is False
    assert run(batch_path, dsn=writer_dsn) == {**first, "replayed": True}

    with profile_view.readonly_connection(reader_secret, "editorial_finance.facts") as database:
        assert database.execute("SHOW transaction_read_only").fetchone() == ("on",)
        observed = database.execute("SELECT fact FROM editorial_finance.facts ORDER BY fact_id").fetchall()
        assert [row[0] for row in observed] == sorted(validated_batch["facts"], key=lambda value: value["fact_id"])
    with profile_view.readonly_connection(reader_secret, "editorial_finance.facts") as database:
        preview = build_persisted_preview(database, validated_batch, now=review_at)
    assert preview["evidence"]["input_batch_sha256"] == batch["batch_sha256"]
    assert preview["evidence"]["fact_ids"] == expected_ids
    assert preview["evidence"]["source_policy"]["policy_sha256"] == source_pin
    assert {
        (item["publisher"], item["url"], item["content_sha256"], item["rights_evidence_sha256"])
        for item in preview["evidence"]["source_evidence"]
    } == {(PUBLISHER, SOURCE_URL, xml_sha256, rights_sha256)}
    assert {row["instrument"]: row["value"] for row in preview["facts"]} == rates
    assert {row["market_time"] for row in preview["facts"]} == {"2026-12-04T21:00:00Z"}
    assert {row["period"] for row in preview["facts"]} == {"2026-12-05"}
    assert all(row["availability"] == "historical" and not row["current_claim_allowed"]
               for row in preview["facts"])
    assert preview["publishable"] is False and preview["review_required"] is True

    class FrozenReviewTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return review_at.astimezone(tz)

    monkeypatch.setattr(profile_view, "datetime", FrozenReviewTime)
    profile = json.loads((directory / "examples/finance.json").read_bytes())
    rights = {"status": "verified", "basis": "fixture-only", "allowed_uses": ["summary"],
              "evidence_hashes": [rights_sha256]}
    source = {"source_id": SOURCE_ID, "kind": "api", "url": SOURCE_URL, "enabled": False,
              "collector": {"max_items_per_run": 3, "language_hint": "ru", "full_text": False},
              "rights": rights}
    profile.update(instance_id=scope, sources=[source])
    view = profile_view.configured_finance_reader(view_env)
    digest = view({"config": profile, "revision": "fixture-approved"})
    assert digest["events"] == []
    assert digest["publishable"] is False and digest["facts_state"] == "historical_review"
    assert digest["facts"] == {"body": preview["body"], "evidence_sha256": preview["evidence_sha256"],
                               "fact_count": 3, "conflict_count": 0}
    revoked_source = {**source, "rights": {**rights, "evidence_hashes": ["0" * 64]}}
    revoked = view({"config": {**profile, "sources": [revoked_source]}, "revision": "fixture-revoked"})
    assert revoked["facts_state"] == "rights_review"
    assert revoked["facts"] is None and revoked["publishable"] is False
    assert revoked["profile_revision"] == "fixture-revoked"
    with profile_view.readonly_connection(reader_secret, "editorial_finance.facts") as database:
        assert database.execute("SELECT fact FROM editorial_finance.facts ORDER BY fact_id").fetchall() == observed
