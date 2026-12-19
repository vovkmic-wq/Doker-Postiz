"""Evidence-only rendering of financial facts into a reviewable Russian bulletin."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from finance_facts import detect_conflicts, freshness_gate, validate_financial_fact


class FinanceBulletinError(ValueError):
    """Stable finance rendering error without embedding private source payloads."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _string_list(value: Any, *, code: str, maximum: int = 500) -> list[str]:
    if not isinstance(value, list) or len(value) > maximum:
        raise FinanceBulletinError(code)
    if any(not isinstance(item, str) or not item.strip() or len(item) > 256 for item in value):
        raise FinanceBulletinError(code)
    return sorted(set(value))


def build_finance_bulletin(
    facts: list[dict[str, Any]],
    *,
    now: datetime,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Render exact verified facts; conflicting/stale data is labeled, never guessed.

    The output is a prepared editorial artifact only. It performs no provider
    access, approval, Postiz mutation or publication.
    """
    if not isinstance(policy, dict) or set(policy) != {
        "version",
        "ttl_seconds",
        "max_facts",
        "instruments",
        "metrics",
    }:
        raise FinanceBulletinError("FINANCE_BULLETIN_POLICY_INVALID")
    if policy["version"] != "finance-bulletin-v1":
        raise FinanceBulletinError("FINANCE_BULLETIN_VERSION_UNSUPPORTED")
    if (
        type(policy["ttl_seconds"]) is not int
        or not 0 <= policy["ttl_seconds"] <= 604800
        or type(policy["max_facts"]) is not int
        or not 1 <= policy["max_facts"] <= 1000
    ):
        raise FinanceBulletinError("FINANCE_BULLETIN_POLICY_INVALID")
    instruments = _string_list(policy["instruments"], code="FINANCE_BULLETIN_POLICY_INVALID")
    metrics = _string_list(policy["metrics"], code="FINANCE_BULLETIN_POLICY_INVALID")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise FinanceBulletinError("FINANCE_CHECK_TIME_INVALID")
    if not isinstance(facts, list) or len(facts) > 10000:
        raise FinanceBulletinError("FINANCE_FACT_BATCH_INVALID")

    unique: dict[str, dict[str, Any]] = {}
    try:
        for raw in facts:
            checked = validate_financial_fact(raw)
            fingerprint = hashlib.sha256(_canonical(checked).encode("utf-8")).hexdigest()
            prior = unique.get(checked["fact_id"])
            if prior and prior["fingerprint"] != fingerprint:
                raise FinanceBulletinError("FINANCE_FACT_ID_CONFLICT")
            unique[checked["fact_id"]] = {"fact": checked, "fingerprint": fingerprint}
    except FinanceBulletinError:
        raise
    except ValueError:
        raise FinanceBulletinError("FINANCE_FACT_INVALID") from None

    matching = [
        entry["fact"]
        for entry in unique.values()
        if (not instruments or entry["fact"]["instrument"] in instruments)
        and (not metrics or entry["fact"]["metric"] in metrics)
    ]
    try:
        conflicts = detect_conflicts(matching)
    except ValueError:
        raise FinanceBulletinError("FINANCE_FACT_GATE_FAILED") from None
    conflict_by_fact: dict[str, str] = {}
    for conflict in conflicts:
        for fact_id in conflict["fact_ids"]:
            conflict_by_fact[fact_id] = conflict["semantic_key_sha256"]

    selected = matching
    if len(matching) > policy["max_facts"]:
        selected = sorted(
            matching,
            key=lambda fact: (
                fact["market_time"],
                fact["instrument"],
                fact["metric"],
                fact["fact_id"],
            ),
            reverse=True,
        )[: policy["max_facts"]]

    try:
        gates = {
            fact["fact_id"]: freshness_gate(fact, now=now, ttl_seconds=policy["ttl_seconds"])
            for fact in selected
        }
    except ValueError:
        raise FinanceBulletinError("FINANCE_FACT_GATE_FAILED") from None

    rows = []
    for fact in selected:
        gate = gates[fact["fact_id"]]
        conflict_id = conflict_by_fact.get(fact["fact_id"])
        state = "conflict" if conflict_id else gate["state"]
        current_claim = gate["supports_current_claim"] and not conflict_id
        line = _render_line(fact, state)
        rows.append(
            {
                "fact_id": fact["fact_id"],
                "metric": fact["metric"],
                "instrument": fact["instrument"],
                "value": fact["value"],
                "unit": fact["unit"],
                "currency": fact["currency"],
                "venue": fact["venue"],
                "period": fact["period"],
                "market_time": fact["market_time"],
                "availability": fact["availability"],
                "freshness": gate["state"],
                "age_seconds": gate["age_seconds"],
                "current_claim_allowed": current_claim,
                "conflict_id": conflict_id,
                "source": fact["source"],
                "line": line,
            }
        )
    rows.sort(
        key=lambda row: (row["market_time"], row["instrument"], row["metric"], row["fact_id"]),
        reverse=True,
    )
    publishable = bool(rows) and any(row["current_claim_allowed"] for row in rows)
    if not rows:
        state = "no_matching_facts"
        body = "Нет проверенных финансовых фактов для выбранных инструментов и показателей."
    else:
        state = "prepared" if publishable else "review_or_blocked"
        body = "\n".join(row["line"] for row in rows)
    evidence = {
        "policy": policy,
        "checked_at": now.isoformat(),
        "fact_ids": [row["fact_id"] for row in rows],
        "conflicts": conflicts,
        "current_claim_fact_ids": [row["fact_id"] for row in rows if row["current_claim_allowed"]],
    }
    return {
        "version": policy["version"],
        "state": state,
        "publishable": publishable,
        "body": body,
        "facts": rows,
        "conflicts": conflicts,
        "evidence": evidence,
        "evidence_sha256": hashlib.sha256(_canonical(evidence).encode("utf-8")).hexdigest(),
    }


def _render_line(fact: dict[str, Any], state: str) -> str:
    base = f"{fact['instrument']} — {fact['metric']}: {fact['value']} {fact['unit']}"
    if fact["currency"] != "XXX":
        base += f" ({fact['currency']})"
    if state == "conflict":
        label = "конфликт источников; значение не использовать как котировку"
    elif state == "fresh":
        label = "актуальные данные"
    elif state == "fresh_delayed":
        label = "данные с задержкой; не текущая котировка"
    elif state == "dated_close":
        label = "значение на закрытие; не текущая котировка"
    elif state == "stale_close":
        label = "устаревшее значение закрытия"
    elif state == "historical":
        label = "исторические данные"
    else:
        label = "устаревшие данные; не текущая котировка"
    return f"{base} — {label}; время рынка: {fact['market_time']}; источник: {fact['source']['publisher']} {fact['source']['url']}"
