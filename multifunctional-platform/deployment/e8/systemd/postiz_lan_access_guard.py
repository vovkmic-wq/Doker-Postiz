"""Fail-closed semantic verifier for the VM113 Postiz LAN nftables ACL."""

from __future__ import annotations

import json
import subprocess
from typing import Any


NFT_COMMAND = ("/usr/sbin/nft", "-j", "list", "table", "inet", "postiz_lan_access")


def _match(left: dict[str, Any], right: Any) -> dict[str, Any]:
    return {"match": {"op": "==", "left": left, "right": right}}


def _rule_semantics_are_exact(
    rule: dict[str, Any], comment: str, expected: list[dict[str, Any]]
) -> bool:
    if set(rule) not in (
        {"family", "table", "chain", "comment", "expr"},
        {"family", "table", "chain", "handle", "comment", "expr"},
    ):
        return False
    if (
        rule.get("family") != "inet"
        or rule.get("table") != "postiz_lan_access"
        or rule.get("chain") != "input"
        or rule.get("comment") != comment
    ):
        return False
    if "handle" in rule and type(rule["handle"]) is not int:
        return False

    expressions = rule.get("expr")
    if not isinstance(expressions, list):
        return False
    counters = 0
    semantic_expressions: list[dict[str, Any]] = []
    for expression in expressions:
        if isinstance(expression, dict) and set(expression) == {"counter"}:
            counter = expression["counter"]
            if (
                not isinstance(counter, dict)
                or set(counter) != {"packets", "bytes"}
                or not all(
                    type(counter[field]) is int and counter[field] >= 0
                    for field in ("packets", "bytes")
                )
            ):
                return False
            counters += 1
        else:
            semantic_expressions.append(expression)
    return counters == 1 and semantic_expressions == expected


def validate_ruleset(document: Any) -> bool:
    """Return true only for the exact dedicated LAN ACL and ordered verdicts."""
    if not isinstance(document, dict) or set(document) != {"nftables"}:
        return False
    entries = document["nftables"]
    if not isinstance(entries, list):
        return False

    object_types: list[str] = []
    objects: list[dict[str, Any]] = []
    metainfo_count = 0
    for entry in entries:
        if not isinstance(entry, dict) or len(entry) != 1:
            return False
        kind, value = next(iter(entry.items()))
        if kind == "metainfo":
            if (
                not isinstance(value, dict)
                or set(value) != {"version", "release_name", "json_schema_version"}
                or not isinstance(value["version"], str)
                or not isinstance(value["release_name"], str)
                or value["json_schema_version"] != 1
            ):
                return False
            metainfo_count += 1
            continue
        if kind not in {"table", "chain", "rule"} or not isinstance(value, dict):
            return False
        object_types.append(kind)
        objects.append({kind: value})

    if metainfo_count > 1 or object_types != ["table", "chain", "rule", "rule"]:
        return False
    table, chain, allow_rule, deny_rule = (next(iter(item.values())) for item in objects)
    if set(table) not in ({"family", "name"}, {"family", "name", "handle"}):
        return False
    if table.get("family") != "inet" or table.get("name") != "postiz_lan_access":
        return False
    if "handle" in table and type(table["handle"]) is not int:
        return False

    if set(chain) not in (
        {"family", "table", "name", "type", "hook", "prio", "policy"},
        {"family", "table", "name", "handle", "type", "hook", "prio", "policy"},
    ):
        return False
    if "handle" in chain and type(chain["handle"]) is not int:
        return False
    if (
        chain.get("family") != "inet"
        or chain.get("table") != "postiz_lan_access"
        or chain.get("name") != "input"
        or chain.get("type") != "filter"
        or chain.get("hook") != "input"
        or chain.get("prio") != -110
        or chain.get("policy") != "accept"
    ):
        return False

    allow = [
        _match({"meta": {"key": "iifname"}}, "vmbr0"),
        _match({"payload": {"protocol": "ip", "field": "daddr"}}, "10.20.30.142"),
        _match(
            {"payload": {"protocol": "ip", "field": "saddr"}},
            {"prefix": {"addr": "10.20.30.0", "len": 24}},
        ),
        _match({"payload": {"protocol": "tcp", "field": "dport"}}, 443),
        {"accept": None},
    ]
    deny = [
        _match({"payload": {"protocol": "ip", "field": "daddr"}}, "10.20.30.142"),
        _match({"payload": {"protocol": "tcp", "field": "dport"}}, 443),
        {"drop": None},
    ]
    return _rule_semantics_are_exact(
        allow_rule, "Postiz HTTPS from LAN only", allow
    ) and _rule_semantics_are_exact(deny_rule, "Deny non-LAN Postiz HTTPS", deny)


def live_acl_is_valid() -> bool:
    """Query nftables and fail closed on missing tools, errors, or malformed JSON."""
    try:
        result = subprocess.run(
            NFT_COMMAND,
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if result.returncode != 0:
        return False
    try:
        document = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError):
        return False
    return validate_ruleset(document)


if __name__ == "__main__":
    raise SystemExit(0 if live_acl_is_valid() else 1)
