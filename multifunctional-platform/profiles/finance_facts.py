"""Pure, provenance-first finance fact checks for the E6 profile."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from decimal import Context, Decimal, InvalidOperation, localcontext
from typing import Any
from urllib.parse import urlsplit


_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_AVAILABILITY = {"live", "delayed", "close", "historical"}
_FACT_KEYS = {
    "fact_id",
    "metric",
    "instrument",
    "unit",
    "currency",
    "venue",
    "period",
    "value",
    "market_time",
    "observed_at",
    "received_at",
    "availability",
    "source",
}


class FinanceFactError(ValueError):
    """Stable validation or arithmetic error without leaking source payloads."""


def _timestamp(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise FinanceFactError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise FinanceFactError(code) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise FinanceFactError(code)
    return parsed.astimezone(timezone.utc)


def _fixed_decimal(value: Decimal) -> str:
    if not value:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _decimal(value: Any, code: str = "FINANCE_VALUE_INVALID") -> Decimal:
    if not isinstance(value, str) or not value or len(value) > 360 or value.strip() != value:
        raise FinanceFactError(code)
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise FinanceFactError(code) from None
    if not result.is_finite() or (result and abs(result.adjusted()) > 100):
        raise FinanceFactError(code)
    # Fixed-point rendering can expand a valid 256-character scientific lexeme.
    # Accept that canonical form when a fact is revalidated after persistence.
    if len(value) > 256 and (len(result.as_tuple().digits) > 256 or value != _fixed_decimal(result)):
        raise FinanceFactError(code)
    return result


def _text(value: Any, code: str, *, limit: int = 256) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(unicodedata.category(char) == "Cc" or char in "\u0085\u2028\u2029"
                   for char in value)):
        raise FinanceFactError(code)
    return value


def _validate_source(source: Any) -> dict[str, str]:
    keys = {
        "publisher",
        "source_id",
        "url",
        "content_sha256",
        "rights_status",
        "rights_evidence_sha256",
    }
    if not isinstance(source, dict) or set(source) != keys:
        raise FinanceFactError("FINANCE_SOURCE_INVALID")
    publisher = _text(source["publisher"], "FINANCE_SOURCE_INVALID")
    source_id = _text(source["source_id"], "FINANCE_SOURCE_INVALID")
    url = _text(source["url"], "FINANCE_SOURCE_INVALID", limit=2048)
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise FinanceFactError("FINANCE_SOURCE_INVALID")
    if not isinstance(source["content_sha256"], str) or not _SHA256.fullmatch(
        source["content_sha256"]
    ):
        raise FinanceFactError("FINANCE_SOURCE_INVALID")
    if source["rights_status"] != "verified":
        raise FinanceFactError("FINANCE_RIGHTS_UNVERIFIED")
    if not isinstance(source["rights_evidence_sha256"], str) or not _SHA256.fullmatch(
        source["rights_evidence_sha256"]
    ):
        raise FinanceFactError("FINANCE_RIGHTS_EVIDENCE_INVALID")
    return {
        "publisher": publisher,
        "source_id": source_id,
        "url": url,
        "content_sha256": source["content_sha256"],
        "rights_status": "verified",
        "rights_evidence_sha256": source["rights_evidence_sha256"],
    }


def validate_financial_fact(raw: Any) -> dict[str, Any]:
    """Validate exact fact fields, explicit time basis, currency and rights evidence."""
    if not isinstance(raw, dict) or set(raw) != _FACT_KEYS:
        raise FinanceFactError("FINANCE_FACT_SHAPE_INVALID")
    if not isinstance(raw["availability"], str) or raw["availability"] not in _AVAILABILITY:
        raise FinanceFactError("FINANCE_AVAILABILITY_INVALID")
    currency = raw["currency"]
    if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
        raise FinanceFactError("FINANCE_CURRENCY_INVALID")
    value = _decimal(raw["value"])
    market_time = _timestamp(raw["market_time"], "FINANCE_MARKET_TIME_INVALID")
    observed_at = _timestamp(raw["observed_at"], "FINANCE_OBSERVED_TIME_INVALID")
    received_at = _timestamp(raw["received_at"], "FINANCE_RECEIVED_TIME_INVALID")
    if observed_at < market_time or received_at < observed_at:
        raise FinanceFactError("FINANCE_TIME_ORDER_INVALID")
    source = _validate_source(raw["source"])
    return {
        "fact_id": _text(raw["fact_id"], "FINANCE_FACT_ID_INVALID"),
        "metric": _text(raw["metric"], "FINANCE_METRIC_INVALID"),
        "instrument": _text(raw["instrument"], "FINANCE_INSTRUMENT_INVALID"),
        "unit": _text(raw["unit"], "FINANCE_UNIT_INVALID"),
        "currency": currency,
        "venue": _text(raw["venue"], "FINANCE_VENUE_INVALID"),
        "period": _text(raw["period"], "FINANCE_PERIOD_INVALID"),
        "value": _fixed_decimal(value),
        "market_time": market_time.isoformat().replace("+00:00", "Z"),
        "observed_at": observed_at.isoformat().replace("+00:00", "Z"),
        "received_at": received_at.isoformat().replace("+00:00", "Z"),
        "availability": raw["availability"],
        "source": source,
    }


def freshness_gate(fact: dict[str, Any], *, now: datetime, ttl_seconds: int) -> dict[str, Any]:
    """Return explicit age/state; market close is dated and never labelled current."""
    checked = validate_financial_fact(fact)
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise FinanceFactError("FINANCE_CHECK_TIME_INVALID")
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or ttl_seconds < 0:
        raise FinanceFactError("FINANCE_TTL_INVALID")
    age = int(
        (
            now.astimezone(timezone.utc)
            - _timestamp(checked["market_time"], "FINANCE_MARKET_TIME_INVALID")
        ).total_seconds()
    )
    if age < 0:
        raise FinanceFactError("FINANCE_MARKET_TIME_IN_FUTURE")
    if now.astimezone(timezone.utc) < _timestamp(
        checked["received_at"], "FINANCE_RECEIVED_TIME_INVALID"
    ):
        raise FinanceFactError("FINANCE_RECEIPT_TIME_IN_FUTURE")
    availability = checked["availability"]
    if availability == "close":
        state = "dated_close" if age <= ttl_seconds else "stale_close"
    elif availability == "delayed":
        state = "fresh_delayed" if age <= ttl_seconds else "stale"
    elif availability == "historical":
        state = "historical"
    else:
        state = "fresh" if age <= ttl_seconds else "stale"
    return {
        "fact_id": checked["fact_id"],
        "state": state,
        "age_seconds": age,
        "market_time": checked["market_time"],
        "supports_current_claim": state == "fresh" and availability == "live",
    }


def detect_conflicts(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Preserve differing values for the same semantic market fact; never pick one."""
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for raw in facts:
        fact = validate_financial_fact(raw)
        key = tuple(
            fact[field]
            for field in (
                "metric",
                "instrument",
                "unit",
                "currency",
                "venue",
                "period",
                "market_time",
            )
        )
        groups.setdefault(key, []).append(fact)
    conflicts = []
    for key, group in groups.items():
        values = {_decimal(fact["value"]) for fact in group}
        if len(values) > 1:
            conflicts.append(
                {
                    "semantic_key_sha256": hashlib.sha256(
                        "\0".join(key).encode("utf-8")
                    ).hexdigest(),
                    "fact_ids": sorted(fact["fact_id"] for fact in group),
                    "source_ids": sorted({fact["source"]["source_id"] for fact in group}),
                    "state": "conflict",
                }
            )
    return conflicts


def percent_change(previous: str, current: str) -> Decimal:
    """Calculate relative change in percent; a zero baseline is a hard error."""
    before = _decimal(previous, "FINANCE_BASELINE_INVALID")
    after = _decimal(current, "FINANCE_CURRENT_INVALID")
    if before == 0:
        raise FinanceFactError("FINANCE_BASELINE_ZERO")
    if before < 0:
        raise FinanceFactError("FINANCE_BASELINE_SIGN_AMBIGUOUS")
    # Align the full supported exponent range before rounding the final ratio.
    with localcontext(Context(prec=512)) as context:
        numerator = (after - before) * 100
        context.prec = 28
        return numerator / before


def percentage_point_delta(previous_percent: str, current_percent: str) -> Decimal:
    """Calculate percentage-point movement, distinct from relative percent change."""
    with localcontext(Context(prec=512)):
        return _decimal(current_percent, "FINANCE_CURRENT_INVALID") - _decimal(
            previous_percent, "FINANCE_BASELINE_INVALID"
        )
