"""Bounded validator for staged finance fact batches; performs no I/O."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any

from finance_facts import FinanceFactError, validate_financial_fact


_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_INSTANCE = re.compile(r"^[a-z][a-z0-9-]{2,47}$")
_FIELDS_V1 = {"version", "instance_id", "checked_at", "ttl_seconds", "facts", "batch_sha256"}
_FIELDS_V2 = _FIELDS_V1 | {"source_policy"}


class FinanceBatchError(ValueError):
    """Stable batch validation code safe for operator logs."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def batch_digest(batch: dict[str, Any]) -> str:
    """Hash every field except the digest itself."""
    if not isinstance(batch, dict):
        raise FinanceBatchError("FINANCE_BATCH_INVALID")
    payload = {key: value for key, value in batch.items() if key != "batch_sha256"}
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def validate_batch(raw: Any) -> dict[str, Any]:
    """Validate exact package shape, bounded size/count, provenance, and digest."""
    if not isinstance(raw, dict):
        raise FinanceBatchError("FINANCE_BATCH_SHAPE_INVALID")
    version = raw.get("version")
    expected_fields = {"finance-fact-batch-v1": _FIELDS_V1,
                       "finance-fact-batch-v2": _FIELDS_V2}.get(version)
    if expected_fields is None:
        raise FinanceBatchError("FINANCE_BATCH_VERSION_UNSUPPORTED")
    if set(raw) != expected_fields:
        raise FinanceBatchError("FINANCE_BATCH_SHAPE_INVALID")
    source_policy = None
    if version == "finance-fact-batch-v2":
        source_policy = raw["source_policy"]
        if (not isinstance(source_policy, dict)
                or set(source_policy) != {"policy_id", "revision", "policy_sha256"}
                or not isinstance(source_policy["policy_id"], str)
                or not re.fullmatch(r"^[a-z][a-z0-9-]{2,63}$", source_policy["policy_id"])
                or type(source_policy["revision"]) is not int or source_policy["revision"] < 1
                or not isinstance(source_policy["policy_sha256"], str)
                or not _SHA256.fullmatch(source_policy["policy_sha256"])):
            raise FinanceBatchError("FINANCE_BATCH_SOURCE_POLICY_INVALID")
    if not isinstance(raw["instance_id"], str) or not _INSTANCE.fullmatch(raw["instance_id"]):
        raise FinanceBatchError("FINANCE_INSTANCE_ID_INVALID")
    if type(raw["ttl_seconds"]) is not int or not 0 <= raw["ttl_seconds"] <= 604800:
        raise FinanceBatchError("FINANCE_BATCH_TTL_INVALID")
    try:
        checked_at = datetime.fromisoformat(raw["checked_at"].replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        raise FinanceBatchError("FINANCE_BATCH_TIME_INVALID") from None
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise FinanceBatchError("FINANCE_BATCH_TIME_INVALID")
    facts = raw["facts"]
    if not isinstance(facts, list) or not 1 <= len(facts) <= 1000:
        raise FinanceBatchError("FINANCE_BATCH_FACTS_INVALID")
    checked_facts = []
    fact_ids = set()
    try:
        for fact in facts:
            checked = validate_financial_fact(fact)
            if checked["availability"] != "historical":
                raise FinanceBatchError("FINANCE_BATCH_HISTORICAL_ONLY")
            if checked["fact_id"] in fact_ids:
                raise FinanceBatchError("FINANCE_BATCH_DUPLICATE_FACT_ID")
            fact_ids.add(checked["fact_id"])
            checked_facts.append(checked)
    except FinanceBatchError:
        raise
    except (FinanceFactError, TypeError, ValueError):
        raise FinanceBatchError("FINANCE_BATCH_FACT_INVALID") from None
    if not isinstance(raw["batch_sha256"], str) or not _SHA256.fullmatch(raw["batch_sha256"]):
        raise FinanceBatchError("FINANCE_BATCH_DIGEST_INVALID")
    if batch_digest(raw) != raw["batch_sha256"]:
        raise FinanceBatchError("FINANCE_BATCH_DIGEST_MISMATCH")
    return {
        "version": raw["version"],
        "instance_id": raw["instance_id"],
        "checked_at": checked_at,
        "ttl_seconds": raw["ttl_seconds"],
        "facts": checked_facts,
        "batch_sha256": raw["batch_sha256"],
        **({"source_policy": source_policy} if source_policy is not None else {}),
    }
