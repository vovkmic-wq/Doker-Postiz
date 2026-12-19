"""Synthetic, offline acceptance for the E6 finance fact gates."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from finance_facts import (
    FinanceFactError,
    detect_conflicts,
    freshness_gate,
    percent_change,
    percentage_point_delta,
    validate_financial_fact,
)


NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def fact(**overrides):
    item = {
        "fact_id": "fact-a",
        "metric": "share_price",
        "instrument": "SYNTH",
        "unit": "currency_per_share",
        "currency": "USD",
        "venue": "XNAS",
        "period": "intraday",
        "value": "125.50",
        "market_time": "2026-11-26T11:59:00Z",
        "observed_at": "2026-11-26T11:59:10Z",
        "received_at": "2026-11-26T11:59:20Z",
        "availability": "live",
        "source": {
            "publisher": "Synthetic fixture",
            "source_id": "fixture-a",
            "url": "https://example.invalid/synthetic/1",
            "content_sha256": "a" * 64,
            "rights_status": "verified",
            "rights_evidence_sha256": "b" * 64,
        },
    }
    item.update(overrides)
    return item


def test_fact_requires_exact_shape_currency_time_and_rights_provenance():
    validated = validate_financial_fact(fact())
    assert validated["value"] == "125.5"
    assert validated["currency"] == "USD"
    assert validated["source"]["content_sha256"] == "a" * 64

    with pytest.raises(FinanceFactError, match="FINANCE_FACT_SHAPE_INVALID"):
        validate_financial_fact({**fact(), "extra": "ignored"})
    with pytest.raises(FinanceFactError, match="FINANCE_CURRENCY_INVALID"):
        validate_financial_fact(fact(currency="usd"))
    with pytest.raises(FinanceFactError, match="FINANCE_TIME_ORDER_INVALID"):
        validate_financial_fact(fact(received_at="2026-11-26T11:58:00Z"))
    with pytest.raises(FinanceFactError, match="FINANCE_RIGHTS_UNVERIFIED"):
        validate_financial_fact(fact(source={**fact()["source"], "rights_status": "unknown"}))
    with pytest.raises(FinanceFactError, match="FINANCE_SOURCE_INVALID"):
        validate_financial_fact(
            fact(
                source={
                    **fact()["source"],
                    "url": "https://data.example.test/feed?tracking=synthetic",
                }
            )
        )


def test_fact_rejects_naive_timestamps_and_non_finite_decimals():
    with pytest.raises(FinanceFactError, match="FINANCE_MARKET_TIME_INVALID"):
        validate_financial_fact(fact(market_time="2026-11-26T11:59:00"))
    with pytest.raises(FinanceFactError, match="FINANCE_VALUE_INVALID"):
        validate_financial_fact(fact(value="NaN"))


@pytest.mark.parametrize(
    ("field", "replacement", "code"),
    [
        ("instrument", "USD\nCentral bank changed rates", "FINANCE_INSTRUMENT_INVALID"),
        ("metric", "price\u2028unrelated claim", "FINANCE_METRIC_INVALID"),
        ("venue", "XNAS\tforged", "FINANCE_VENUE_INVALID"),
        ("source", {"publisher": "Issuer\r\nnew claim"}, "FINANCE_SOURCE_INVALID"),
    ],
)
def test_display_text_rejects_line_and_control_injection(field, replacement, code):
    sample = fact()
    if field == "source":
        sample["source"] = {**sample["source"], **replacement}
    else:
        sample[field] = replacement
    with pytest.raises(FinanceFactError, match=code):
        validate_financial_fact(sample)


@pytest.mark.parametrize(
    ("availability", "age", "expected_state", "supports_current"),
    [
        ("live", 60, "fresh", True),
        ("delayed", 60, "fresh_delayed", False),
        ("live", 600, "stale", False),
        ("close", 60, "dated_close", False),
        ("close", 600, "stale_close", False),
    ],
)
def test_freshness_is_explicit_and_close_never_claims_current(
    availability, age, expected_state, supports_current
):
    sample = fact(
        availability=availability,
        market_time="2026-11-26T11:59:00Z" if age < 600 else "2026-11-26T11:50:00Z",
    )
    result = freshness_gate(sample, now=NOW, ttl_seconds=120)
    assert result["state"] == expected_state
    assert result["supports_current_claim"] is supports_current


def test_freshness_rejects_future_market_time_and_naive_check_clock():
    with pytest.raises(FinanceFactError, match="FINANCE_MARKET_TIME_IN_FUTURE"):
        freshness_gate(
            fact(
                market_time="2026-11-26T12:01:00Z",
                observed_at="2026-11-26T12:01:00Z",
                received_at="2026-11-26T12:01:00Z",
            ),
            now=NOW,
            ttl_seconds=120,
        )
    with pytest.raises(FinanceFactError, match="FINANCE_CHECK_TIME_INVALID"):
        freshness_gate(fact(), now=datetime(2026, 11, 26, 12), ttl_seconds=120)
    with pytest.raises(FinanceFactError, match="FINANCE_RECEIPT_TIME_IN_FUTURE"):
        freshness_gate(fact(received_at="2026-11-26T12:01:00Z"), now=NOW, ttl_seconds=120)


def test_conflicting_values_are_preserved_and_never_resolved_by_source_order():
    first = fact()
    second = fact(
        fact_id="fact-b",
        value="126",
        source={**fact()["source"], "source_id": "fixture-b"},
    )
    conflict = detect_conflicts([first, second])
    assert len(conflict) == 1
    assert conflict[0]["fact_ids"] == ["fact-a", "fact-b"]
    assert conflict[0]["source_ids"] == ["fixture-a", "fixture-b"]
    assert conflict[0]["state"] == "conflict"
    assert first["value"] == "125.50" and second["value"] == "126"


def test_decimal_relative_change_and_percentage_point_delta_are_distinct():
    assert percent_change("100", "110") == Decimal("10")
    assert percentage_point_delta("4.50", "5.25") == Decimal("0.75")
    with pytest.raises(FinanceFactError, match="FINANCE_BASELINE_ZERO"):
        percent_change("0", "1")
    with pytest.raises(FinanceFactError, match="FINANCE_BASELINE_SIGN_AMBIGUOUS"):
        percent_change("-1", "1")


def test_equivalent_decimal_lexemes_do_not_create_false_conflict():
    assert detect_conflicts([fact(value="1.00"), fact(fact_id="fact-b", value="1")]) == []

def test_exact_low_digits_remain_distinct_after_validation_and_conflict_detection():
    from decimal import localcontext

    values = ["12.123456789012345678901234567891", "12.123456789012345678901234567892"]
    with localcontext() as context:
        context.prec = 3
        rows = [validate_financial_fact(fact(fact_id=f"fx-{i}", value=v)) for i, v in enumerate(values)]
        assert [row["value"] for row in rows] == values
        assert len(detect_conflicts(rows)) == 1
        assert percentage_point_delta(*values) == Decimal("1e-30")
        assert percent_change("1", "1.000001") == Decimal("0.0001")


def test_small_scientific_value_round_trips_through_persisted_fixed_point():
    value = "1." + "7" * 245 + "e-99"
    row = validate_financial_fact(fact(value=value))
    assert len(row["value"]) > 256
    assert Decimal(row["value"]) == Decimal(value)
    assert validate_financial_fact(row) == row
