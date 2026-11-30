"""Pinned, instance-scoped allowlist for finance fact provenance."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from typing import Any
from urllib.parse import urlsplit


_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_SLUG = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_INSTANCE = re.compile(r"^[a-z][a-z0-9-]{2,47}$")
_POLICY_KEYS = {"schema_version", "policy_id", "revision", "instance_id", "state", "sources"}
_SOURCE_KEYS = {
    "source_id", "publisher", "url_template", "rights_evidence_sha256", "metrics",
    "instruments", "currencies", "availabilities",
}
_AVAILABILITIES = {"live", "delayed", "close", "historical"}


class FinanceSourcePolicyError(ValueError):
    """Stable policy validation error that never includes source payloads."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def canonical_policy_bytes(policy: dict[str, Any]) -> bytes:
    """Return the deterministic UTF-8 serialization used for policy pins."""
    try:
        return json.dumps(policy, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_INVALID") from None


def policy_sha256(policy: dict[str, Any]) -> str:
    """Hash a policy's canonical representation."""
    return hashlib.sha256(canonical_policy_bytes(policy)).hexdigest()


def _text(value: Any, *, code: str, limit: int = 256) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise FinanceSourcePolicyError(code)
    return value


def _url(value: Any) -> str:
    url = _text(value, code="FINANCE_SOURCE_POLICY_URL_INVALID", limit=2048)
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_URL_INVALID") from None
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment or port not in (None, 443)
            or parts.hostname != parts.hostname.lower() or "%" in parts.path
            or any(segment in {".", ".."} for segment in parts.path.split("/"))
            or url != f"https://{parts.hostname}{parts.path}"):
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_URL_INVALID")
    return url


def _url_template(value: Any) -> str:
    template = _text(value, code="FINANCE_SOURCE_POLICY_URL_INVALID", limit=2048)
    remainder = re.sub(r"\{period\}", "", template)
    if template.count("{period}") > 1 or "{" in remainder or "}" in remainder:
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_URL_INVALID")
    if "{period}" in template:
        try:
            template_path = urlsplit(template).path
        except ValueError:
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_URL_INVALID") from None
        if "{period}" not in template_path:
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_URL_INVALID")
        _url(template.replace("{period}", "2000-01-01"))
        return template
    return _url(template)


def _string_set(value: Any, *, code: str, pattern: re.Pattern[str] | None = None,
                max_items: int = 100) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= max_items:
        raise FinanceSourcePolicyError(code)
    result = []
    for item in value:
        text = _text(item, code=code)
        if pattern is not None and not pattern.fullmatch(text):
            raise FinanceSourcePolicyError(code)
        result.append(text)
    if len(set(result)) != len(result):
        raise FinanceSourcePolicyError(code)
    return result


def validate_source_policy(raw: Any, *, instance_id: str,
                           expected_sha256: str) -> dict[str, Any]:
    """Validate a pinned policy and return normalized immutable allowlist data."""
    if (not isinstance(raw, dict) or set(raw) != _POLICY_KEYS
            or raw.get("schema_version") != "finance-source-policy-v1"):
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_SHAPE_INVALID")
    if not isinstance(instance_id, str) or not _INSTANCE.fullmatch(instance_id):
        raise FinanceSourcePolicyError("FINANCE_INSTANCE_ID_INVALID")
    if raw["instance_id"] != instance_id:
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_INSTANCE_MISMATCH")
    if (not isinstance(expected_sha256, str) or not _SHA256.fullmatch(expected_sha256)
            or policy_sha256(raw) != expected_sha256):
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_PIN_MISMATCH")
    policy_id = _text(raw["policy_id"], code="FINANCE_SOURCE_POLICY_ID_INVALID", limit=64)
    if not _SLUG.fullmatch(policy_id):
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_ID_INVALID")
    revision = raw["revision"]
    if type(revision) is not int or revision < 1 or revision > 2**31 - 1:
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_REVISION_INVALID")
    state = raw["state"]
    sources = raw["sources"]
    if not isinstance(state, str) or state not in {"disabled", "enabled"} or not isinstance(sources, list):
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_STATE_INVALID")
    if ((state == "disabled" and sources) or (state == "enabled" and not sources)
            or len(sources) > 100):
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_STATE_INVALID")

    normalized_sources = []
    seen_ids: set[str] = set()
    for source in sources:
        if not isinstance(source, dict) or set(source) != _SOURCE_KEYS:
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_SOURCE_INVALID")
        source_id = _text(source["source_id"], code="FINANCE_SOURCE_POLICY_SOURCE_INVALID")
        publisher = _text(source["publisher"], code="FINANCE_SOURCE_POLICY_SOURCE_INVALID")
        if source_id in seen_ids:
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_SOURCE_DUPLICATE")
        seen_ids.add(source_id)
        rights_hash = source["rights_evidence_sha256"]
        if not isinstance(rights_hash, str) or not _SHA256.fullmatch(rights_hash):
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_RIGHTS_INVALID")
        availabilities = _string_set(source["availabilities"],
                                     code="FINANCE_SOURCE_POLICY_AVAILABILITY_INVALID")
        if not set(availabilities) <= _AVAILABILITIES:
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_AVAILABILITY_INVALID")
        currencies = _string_set(source["currencies"], code="FINANCE_SOURCE_POLICY_CURRENCY_INVALID",
                                 pattern=re.compile(r"^[A-Z]{3}$"))
        normalized_sources.append({
            "source_id": source_id,
            "publisher": publisher,
            "url_template": _url_template(source["url_template"]),
            "rights_evidence_sha256": rights_hash,
            "metrics": _string_set(source["metrics"],
                                    code="FINANCE_SOURCE_POLICY_METRIC_INVALID"),
            "instruments": _string_set(source["instruments"],
                                        code="FINANCE_SOURCE_POLICY_INSTRUMENT_INVALID"),
            "currencies": currencies,
            "availabilities": availabilities,
        })
    return {"schema_version": raw["schema_version"], "policy_id": policy_id,
            "revision": revision, "instance_id": instance_id, "state": state,
            "policy_sha256": expected_sha256, "sources": normalized_sources}


def validate_facts_against_policy(facts: list[dict[str, Any]],
                                 policy: dict[str, Any]) -> None:
    """Reject staged facts outside the exact approved source and data scope."""
    if policy.get("state") != "enabled":
        raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_DISABLED")
    sources = {source["source_id"]: source for source in policy["sources"]}
    for fact in facts:
        provenance = fact["source"]
        source = sources.get(provenance["source_id"])
        if source is None:
            raise FinanceSourcePolicyError("FINANCE_SOURCE_NOT_ALLOWLISTED")
        expected_url = source["url_template"]
        if "{period}" in expected_url:
            try:
                raw_period = fact["period"]
                period = date.fromisoformat(raw_period).isoformat()
            except (KeyError, TypeError, ValueError):
                raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_FACT_SCOPE_MISMATCH") from None
            if raw_period != period:
                raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_FACT_SCOPE_MISMATCH")
            expected_url = expected_url.replace("{period}", period)
        if (provenance["publisher"] != source["publisher"]
                or provenance["url"] != expected_url
                or provenance["rights_evidence_sha256"] != source["rights_evidence_sha256"]):
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_PROVENANCE_MISMATCH")
        if (fact["metric"] not in source["metrics"]
                or fact["instrument"] not in source["instruments"]
                or fact["currency"] not in source["currencies"]
                or fact["availability"] not in source["availabilities"]):
            raise FinanceSourcePolicyError("FINANCE_SOURCE_POLICY_FACT_SCOPE_MISMATCH")
