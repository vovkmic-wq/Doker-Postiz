"""Synthetic tests for finance source allowlist and policy pin failures."""

from copy import deepcopy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from finance_source_policy import (
    FinanceSourcePolicyError,
    policy_sha256,
    validate_facts_against_policy,
    validate_source_policy,
)


ROOT = Path(__file__).parent


def policy():
    return {
        "schema_version": "finance-source-policy-v1",
        "policy_id": "finance-synthetic-policy",
        "revision": 1,
        "instance_id": "finance-test",
        "state": "enabled",
        "sources": [{
            "source_id": "fixture-fx",
            "publisher": "Synthetic fixture",
            "url_template": "https://example.invalid/fixture",
            "rights_evidence_sha256": "b" * 64,
            "metrics": ["official_reference_rate"],
            "instruments": ["SYNTH/USD"],
            "currencies": ["SYN"],
            "availabilities": ["historical"],
        }],
    }


def fact():
    return {
        "fact_id": "fx-one", "metric": "official_reference_rate",
        "instrument": "SYNTH/USD", "currency": "SYN", "availability": "historical",
        "source": {
            "source_id": "fixture-fx", "publisher": "Synthetic fixture",
            "url": "https://example.invalid/fixture", "rights_evidence_sha256": "b" * 64,
        },
    }


def test_exact_source_policy_allows_only_its_fixture_scope():
    raw = policy()
    validated = validate_source_policy(raw, instance_id="finance-test",
                                       expected_sha256=policy_sha256(raw))
    validate_facts_against_policy([fact()], validated)
    assert validated["policy_id"] == "finance-synthetic-policy"
    assert validated["revision"] == 1


def test_json_schema_accepts_disabled_template_and_synthetic_policy():
    schema = json.loads((ROOT / "finance-source-policy.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    disabled = json.loads(
        (ROOT / "examples" / "finance-source-policy.disabled.json").read_text(encoding="utf-8")
    )
    assert not list(validator.iter_errors(disabled))
    assert not list(validator.iter_errors(policy()))


def test_disabled_empty_registry_fails_closed():
    raw = policy()
    raw.update(state="disabled", sources=[])
    validated = validate_source_policy(raw, instance_id="finance-test",
                                       expected_sha256=policy_sha256(raw))
    with pytest.raises(FinanceSourcePolicyError, match="FINANCE_SOURCE_POLICY_DISABLED"):
        validate_facts_against_policy([fact()], validated)


@pytest.mark.parametrize("mutation,expected", [
    (lambda item: item.update(revision=2), "FINANCE_SOURCE_POLICY_PIN_MISMATCH"),
    (lambda item: item.update(instance_id="finance-other"),
     "FINANCE_SOURCE_POLICY_INSTANCE_MISMATCH"),
])
def test_changed_policy_revision_or_instance_is_rejected(mutation, expected):
    raw = policy()
    pinned = policy_sha256(raw)
    mutation(raw)
    with pytest.raises(FinanceSourcePolicyError, match=expected):
        validate_source_policy(raw, instance_id="finance-test", expected_sha256=pinned)


@pytest.mark.parametrize("field,value", [
    ("source_id", "unlisted"),
    ("publisher", "Other publisher"),
    ("url", "https://example.invalid/other"),
    ("rights_evidence_sha256", "c" * 64),
])
def test_unknown_source_and_provenance_changes_are_rejected(field, value):
    raw = policy()
    validated = validate_source_policy(raw, instance_id="finance-test",
                                       expected_sha256=policy_sha256(raw))
    changed = fact()
    changed["source"][field] = value
    with pytest.raises(FinanceSourcePolicyError, match=(
        "FINANCE_SOURCE_NOT_ALLOWLISTED" if field == "source_id"
        else "FINANCE_SOURCE_POLICY_PROVENANCE_MISMATCH"
    )):
        validate_facts_against_policy([changed], validated)


@pytest.mark.parametrize("field,value", [
    ("metric", "unapproved_metric"),
    ("instrument", "UNAPPROVED"),
    ("currency", "USD"),
    ("availability", "live"),
])
def test_unapproved_fact_scope_is_rejected(field, value):
    raw = policy()
    validated = validate_source_policy(raw, instance_id="finance-test",
                                       expected_sha256=policy_sha256(raw))
    changed = fact()
    changed[field] = value
    with pytest.raises(FinanceSourcePolicyError,
                       match="FINANCE_SOURCE_POLICY_FACT_SCOPE_MISMATCH"):
        validate_facts_against_policy([changed], validated)


@pytest.mark.parametrize("url", [
    "http://example.invalid/fixture", "https://example.invalid/fixture?x=1",
    "https://example.invalid/fixture#fragment", "https://user@example.invalid/fixture",
    "https://example.invalid/a/../fixture", "https://example.invalid/path}",
])
def test_policy_rejects_ambiguous_or_unpinned_urls(url):
    raw = policy()
    raw["sources"][0]["url_template"] = url
    with pytest.raises(FinanceSourcePolicyError, match="FINANCE_SOURCE_POLICY_URL_INVALID"):
        validate_source_policy(raw, instance_id="finance-test",
                               expected_sha256=policy_sha256(raw))


def test_period_template_expands_only_from_valid_fact_period():
    raw = policy()
    raw["sources"][0]["url_template"] = "https://example.invalid/archive/{period}"
    validated = validate_source_policy(raw, instance_id="finance-test",
                                       expected_sha256=policy_sha256(raw))
    row = fact()
    row["period"] = "2026-11-30"
    row["source"]["url"] = "https://example.invalid/archive/2026-11-30"
    validate_facts_against_policy([row], validated)

    row["source"]["url"] = "https://example.invalid/archive/2026-12-01"
    with pytest.raises(FinanceSourcePolicyError,
                       match="FINANCE_SOURCE_POLICY_PROVENANCE_MISMATCH"):
        validate_facts_against_policy([row], validated)


def test_policy_rejects_duplicate_source_ids_and_extra_fields():
    raw = policy()
    raw["sources"].append(deepcopy(raw["sources"][0]))
    with pytest.raises(FinanceSourcePolicyError,
                       match="FINANCE_SOURCE_POLICY_SOURCE_DUPLICATE"):
        validate_source_policy(raw, instance_id="finance-test",
                               expected_sha256=policy_sha256(raw))

    raw = policy()
    raw["unexpected"] = True
    with pytest.raises(FinanceSourcePolicyError,
                       match="FINANCE_SOURCE_POLICY_SHAPE_INVALID"):
        validate_source_policy(raw, instance_id="finance-test",
                               expected_sha256=policy_sha256(raw))


def test_policy_pin_must_be_a_valid_exact_sha256():
    with pytest.raises(FinanceSourcePolicyError,
                       match="FINANCE_SOURCE_POLICY_PIN_MISMATCH"):
        validate_source_policy(policy(), instance_id="finance-test", expected_sha256="0" * 64)

