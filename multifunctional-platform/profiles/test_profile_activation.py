from __future__ import annotations

import json
import hashlib
from pathlib import Path
import uuid

import pytest

from profile_activation import compile_source_activation
from registry import canonical_config


EXAMPLES = Path(__file__).parent / "examples"


def profile_with_source():
    profile = json.loads((EXAMPLES / "news.json").read_text(encoding="utf-8"))
    profile["sources"] = [{
        "source_id": "source-one",
        "kind": "rss",
        "url": "https://example.org/feed.xml",
        "article_url_policy": {"origin": "https://example.org", "path_prefixes": ["/news"]},
        "enabled": False,
        "collector": {"max_items_per_run": 20, "language_hint": "auto", "full_text": True},
        "rights": {"status": "verified", "basis": "synthetic test evidence",
                   "evidence_hashes": ["a" * 64], "allowed_uses": ["summary"]},
    }]
    return profile


def request(profile, **overrides):
    _, revision = canonical_config(profile)
    value = {
        "profile_revision": revision,
        "expected_profile_revision": revision,
        "command_id": str(uuid.uuid4()),
        "actor": "test-owner",
        "state": "polling",
        "source_ids": ["source-one"],
    }
    value.update(overrides)
    return compile_source_activation(profile, **value)


def test_poll_activation_binds_exact_profile_source_and_fetch_only_capability():
    profile = profile_with_source()
    plan = request(profile)

    assert plan["schema"] == "SourcePollActivationPlan/v1"
    assert plan["profile_revision"] == canonical_config(profile)[1]
    assert plan["sources"] == [{
        "source_id": "source-one",
        "source_config_sha256": hashlib.sha256(json.dumps(
            profile["sources"][0], ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest(),
    }]
    assert plan["capabilities"] == ["fetch_sources"]
    assert plan["plan_sha256"]
    assert profile["state"] == "paused" and profile["sources"][0]["enabled"] is False


def test_finance_cbr_xml_rights_can_be_recorded_but_not_activated_for_generic_polling():
    profile = json.loads((EXAMPLES / "finance.json").read_text(encoding="utf-8"))
    source = profile_with_source()["sources"][0]
    source.pop("article_url_policy")
    source.update(kind="xml", url="https://www.cbr.ru/scripts/XML_daily.asp")
    profile["sources"] = [source]
    assert request(profile, state="paused", source_ids=[])["sources"] == []
    with pytest.raises(ValueError, match="ACTIVATION_SOURCE_REQUIRES_DEDICATED_IMPORTER"):
        request(profile)
    source["url"] = "https://example.org/arbitrary.xml"
    with pytest.raises(ValueError, match="dedicated Finance CBR importer"):
        canonical_config(profile)


def test_paused_plan_has_no_source_or_capability():
    profile = profile_with_source()
    plan = request(profile, state="paused", source_ids=[])
    assert plan["sources"] == [] and plan["capabilities"] == []


@pytest.mark.parametrize(("changes", "error"), [
    ({"expected_profile_revision": "sha256:" + "0" * 64}, "ACTIVATION_PROFILE_REVISION_CONFLICT"),
    ({"state": "active"}, "ACTIVATION_STATE_INVALID"),
    ({"source_ids": ["missing"]}, "ACTIVATION_SOURCE_UNKNOWN"),
    ({"source_ids": ["source-one", "source-one"]}, "ACTIVATION_SOURCES_DUPLICATED"),
    ({"state": "paused", "source_ids": ["source-one"]}, "PAUSED_ACTIVATION_HAS_SOURCES"),
    ({"state": "polling", "source_ids": []}, "POLLING_ACTIVATION_EMPTY"),
    ({"source_ids": [[]]}, "ACTIVATION_SOURCES_INVALID"),
    ({"state": []}, "ACTIVATION_STATE_INVALID"),
])
def test_invalid_activation_scope_fails_closed(changes, error):
    with pytest.raises(ValueError, match=error):
        request(profile_with_source(), **changes)


@pytest.mark.parametrize(("rights", "error"), [
    ({"status": "unknown", "basis": "x", "evidence_hashes": [], "allowed_uses": []},
     "ACTIVATION_SOURCE_RIGHTS_UNVERIFIED"),
    ({"status": "verified", "basis": "x", "evidence_hashes": ["a" * 64],
      "allowed_uses": ["link"]}, "ACTIVATION_SOURCE_TEXT_USE_NOT_ALLOWED"),
])
def test_source_rights_must_cover_content_use(rights, error):
    profile = profile_with_source()
    profile["sources"][0]["rights"] = rights
    with pytest.raises(ValueError, match=error):
        request(profile)


def test_source_poll_activation_requires_article_url_policy():
    profile = profile_with_source()
    profile["sources"][0].pop("article_url_policy")
    with pytest.raises(ValueError, match="ACTIVATION_SOURCE_URL_POLICY_REQUIRED"):
        request(profile)
