"""Synthetic, provenance-preserving E6 finance bulletin tests."""

from datetime import datetime, timezone

import pytest

from finance_bulletin import FinanceBulletinError, build_finance_bulletin


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def policy(**changes):
    value = {
        "version": "finance-bulletin-v1",
        "ttl_seconds": 120,
        "max_facts": 20,
        "instruments": [],
        "metrics": [],
    }
    value.update(changes)
    return value


def fact(fact_id="fact-a", value="100.25", source_id="provider-a", **changes):
    row = {
        "fact_id": fact_id,
        "metric": "share_price",
        "instrument": "SYNTH",
        "unit": "currency_per_share",
        "currency": "USD",
        "venue": "XNAS",
        "period": "intraday",
        "value": value,
        "market_time": "2026-11-26T11:59:00Z",
        "observed_at": "2026-11-26T11:59:10Z",
        "received_at": "2026-11-26T11:59:20Z",
        "availability": "live",
        "source": {
            "publisher": "Synthetic Provider",
            "source_id": source_id,
            "url": f"https://{source_id}.example.test/quote",
            "content_sha256": "a" * 64,
            "rights_status": "verified",
            "rights_evidence_sha256": "b" * 64,
        },
    }
    row.update(changes)
    return row


def test_current_bulletin_uses_exact_decimal_and_retains_source_provenance():
    result = build_finance_bulletin([fact()], now=NOW, policy=policy())

    assert result["state"] == "prepared"
    assert result["publishable"] is True
    assert result["facts"][0]["value"] == "100.25"
    assert result["facts"][0]["current_claim_allowed"] is True
    assert result["facts"][0]["source"]["content_sha256"] == "a" * 64
    assert "100.25 currency_per_share (USD)" in result["body"]
    assert "https://provider-a.example.test/quote" in result["body"]


def test_delayed_stale_and_close_values_never_become_current_quotes():
    rows = [
        fact("live"),
        fact("delayed", availability="delayed"),
        fact(
            "old",
            market_time="2026-11-26T10:00:00Z",
            observed_at="2026-11-26T10:00:10Z",
            received_at="2026-11-26T10:00:20Z",
        ),
        fact("close", availability="close"),
    ]
    result = build_finance_bulletin(rows, now=NOW, policy=policy())
    states = {item["fact_id"]: item for item in result["facts"]}

    assert result["publishable"] is True
    assert states["live"]["current_claim_allowed"] is True
    assert states["delayed"]["current_claim_allowed"] is False
    assert states["old"]["freshness"] == "stale"
    assert states["close"]["freshness"] == "dated_close"
    assert "данные с задержкой; не текущая котировка" in states["delayed"]["line"]
    assert "значение на закрытие; не текущая котировка" in states["close"]["line"]


def test_conflicts_are_labeled_and_block_current_claim_for_all_sources():
    rows = [fact("fact-a", "100", "provider-a"), fact("fact-b", "101", "provider-b")]
    result = build_finance_bulletin(rows, now=NOW, policy=policy())

    assert result["state"] == "review_or_blocked"
    assert result["publishable"] is False
    assert len(result["conflicts"]) == 1
    assert all(not item["current_claim_allowed"] for item in result["facts"])
    assert all("конфликт источников" in item["line"] for item in result["facts"])


def test_conflict_partner_outside_display_limit_still_blocks_selected_fact():
    rows = [fact("fact-a", "100", "provider-a"), fact("fact-b", "101", "provider-b")]
    result = build_finance_bulletin(rows, now=NOW, policy=policy(max_facts=1))

    assert len(result["facts"]) == 1
    assert result["facts"][0]["current_claim_allowed"] is False
    assert result["facts"][0]["conflict_id"] is not None
    assert set(result["conflicts"][0]["fact_ids"]) == {"fact-a", "fact-b"}


def test_unverified_rights_duplicate_id_rewrite_and_invalid_time_fail_closed():
    with pytest.raises(FinanceBulletinError, match="FINANCE_FACT_INVALID"):
        build_finance_bulletin(
            [fact(source={"rights_status": "unknown"})], now=NOW, policy=policy()
        )
    with pytest.raises(FinanceBulletinError, match="FINANCE_FACT_ID_CONFLICT"):
        build_finance_bulletin(
            [fact("same", "100"), fact("same", "101", "provider-b")],
            now=NOW,
            policy=policy(),
        )
    with pytest.raises(FinanceBulletinError, match="FINANCE_FACT_GATE_FAILED"):
        build_finance_bulletin(
            [
                fact(
                    market_time="2026-11-26T12:01:00Z",
                    observed_at="2026-11-26T12:01:10Z",
                    received_at="2026-11-26T12:01:20Z",
                )
            ],
            now=NOW,
            policy=policy(),
        )


def test_empty_scope_does_not_create_publishable_placeholder():
    result = build_finance_bulletin([fact()], now=NOW, policy=policy(instruments=["OTHER"]))
    assert result["state"] == "no_matching_facts"
    assert result["publishable"] is False
    assert result["facts"] == []
