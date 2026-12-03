"""Bind signed external control-network receipts into an offline NEWS candidate.

This module verifies artifacts only. It never calls Docker, Compose, a VM, or a
network service, and its result is always non-executable candidate evidence.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

import a22n_canonical_prestart as canonical
import a22n_control_network_binding as control_binding
import a22n_external_network_receipt as receipt
from a22n_execution_gate import ExecutionGateError, require_news_russian_executable_plan
from strict_json import loads as strict_json_loads


_SHA256 = re.compile(r"[a-f0-9]{64}\Z")
_EVIDENCE_KEYS = {
    "policy_bytes", "policy_sha256", "precreate_receipt_bytes",
    "postcreate_receipt_bytes", "public_key_pem", "trusted_owner_lock_sha256",
    "owner_lock_bytes", "owner_source_bytes", "owner_compose_bytes",
    "news_source_bytes",
}


class CandidateBindingError(ValueError):
    """Stable safe error code for receipt-bound candidate construction."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _fail(code: str) -> None:
    raise CandidateBindingError(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _parse_object(raw: bytes, code: str) -> dict[str, Any]:
    try:
        value = strict_json_loads(raw)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise CandidateBindingError(code) from exc
    if not isinstance(value, dict):
        _fail(code)
    return value


def _endpoint_identity_sha256(postcreate_bytes: bytes) -> str:
    receipt_value = _parse_object(postcreate_bytes, "A22N_CANDIDATE_RECEIPT_INVALID")
    rows = receipt_value.get("endpoints")
    if not isinstance(rows, list):
        _fail("A22N_CANDIDATE_RECEIPT_INVALID")
    fields = (
        "compose_project", "service", "container_id", "container_name", "image_id",
        "endpoint_id", "mac_address", "ipv4_address", "ipv6_address",
    )
    identities = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(fields):
            _fail("A22N_CANDIDATE_RECEIPT_INVALID")
        identities.append({key: row[key] for key in fields})
    identities.sort(key=lambda row: (row["compose_project"], row["service"]))
    raw = json.dumps(
        identities, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return _sha(raw)


def _ipam_subnets(policy: dict[str, Any]) -> list[str]:
    try:
        entries = policy["network"]["ipam"]["config"]
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            _fail("A22N_CANDIDATE_NETWORK_IPAM_INVALID")
        subnets = [entry["subnet"] for entry in entries if isinstance(entry.get("subnet"), str)]
        if not subnets or len(subnets) != len(entries):
            _fail("A22N_CANDIDATE_NETWORK_IPAM_INVALID")
        networks = [ipaddress.ip_network(item, strict=True) for item in subnets]
    except (KeyError, TypeError, ValueError) as exc:
        raise CandidateBindingError("A22N_CANDIDATE_NETWORK_IPAM_INVALID") from exc
    if len(set(map(str, networks))) != len(networks):
        _fail("A22N_CANDIDATE_NETWORK_IPAM_INVALID")
    return sorted(map(str, networks))


def build_candidate_with_external_control(
    *, news_compose_bytes: bytes,
    bindings: dict[str, Any],
    news_lock_bytes: bytes,
    manifest: dict[str, Any],
    evidence: dict[str, Any],
    now: datetime | None = None,
    filesystem_root: Path = Path("/"),
    test_filesystem: bool = False,
) -> dict[str, Any]:
    """Build a candidate from exact NEWS and signed owner-network artifacts.

    `evidence` contains source bytes, not precomputed verifier/binder summaries.
    Receipt signatures, policy hashes, owner-lock pinning, and Compose-to-lock
    relationships are rechecked here on every call.
    """
    if not isinstance(evidence, dict) or set(evidence) != _EVIDENCE_KEYS:
        _fail("A22N_CANDIDATE_EVIDENCE_INCOMPLETE")
    trusted_owner_sha = evidence["trusted_owner_lock_sha256"]
    if not isinstance(trusted_owner_sha, str) or not _SHA256.fullmatch(trusted_owner_sha):
        _fail("A22N_CANDIDATE_OWNER_PIN_REQUIRED")
    byte_keys = (
        "policy_bytes", "precreate_receipt_bytes", "postcreate_receipt_bytes",
        "public_key_pem", "owner_lock_bytes", "owner_compose_bytes",
    )
    if any(not isinstance(evidence[key], bytes) for key in byte_keys):
        _fail("A22N_CANDIDATE_EVIDENCE_INVALID")
    if (not isinstance(evidence["owner_source_bytes"], Mapping)
            or not isinstance(evidence["news_source_bytes"], Mapping)
            or not isinstance(news_compose_bytes, bytes)
            or not isinstance(news_lock_bytes, bytes)):
        _fail("A22N_CANDIDATE_EVIDENCE_INVALID")
    if (not isinstance(evidence["policy_sha256"], str)
            or not _SHA256.fullmatch(evidence["policy_sha256"])):
        _fail("A22N_CANDIDATE_POLICY_PIN_INVALID")

    compose = _parse_object(news_compose_bytes, "A22N_CANDIDATE_NEWS_COMPOSE_INVALID")
    lock = _parse_object(news_lock_bytes, "A22N_CANDIDATE_NEWS_LOCK_INVALID")
    policy = _parse_object(evidence["policy_bytes"], "A22N_CANDIDATE_POLICY_INVALID")
    if evidence["policy_sha256"] != _sha(evidence["policy_bytes"]):
        _fail("A22N_CANDIDATE_POLICY_PIN_MISMATCH")

    try:
        verified = receipt.verify_receipt_pair(
            policy_bytes=evidence["policy_bytes"],
            policy_sha256=evidence["policy_sha256"],
            precreate_bytes=evidence["precreate_receipt_bytes"],
            postcreate_bytes=evidence["postcreate_receipt_bytes"],
            public_key_pem=evidence["public_key_pem"], now=now,
        )
    except receipt.ExternalNetworkReceiptError as exc:
        raise CandidateBindingError(exc.code) from exc
    if verified.get("status") != "signed_receipt_pair_consistent":
        _fail("A22N_CANDIDATE_RECEIPT_PAIR_INVALID")

    try:
        bound = control_binding.bind_control_network_candidate(
            policy_bytes=evidence["policy_bytes"],
            owner_lock_bytes=evidence["owner_lock_bytes"],
            trusted_owner_lock_sha256=trusted_owner_sha,
            owner_source_bytes=evidence["owner_source_bytes"],
            owner_compose_bytes=evidence["owner_compose_bytes"],
            news_source_bytes=evidence["news_source_bytes"],
            news_compose_bytes=news_compose_bytes,
            news_lock_bytes=news_lock_bytes,
            policy_sha256=evidence["policy_sha256"], now=now,
        )
    except control_binding.ControlNetworkBindingError as exc:
        raise CandidateBindingError(exc.code) from exc
    if (bound.get("binding_status") != "bound_candidate_only"
            or bound.get("owner_lock_pin_matched") is not True
            or bound.get("executable") is not False):
        _fail("A22N_CANDIDATE_EXTERNAL_BINDING_INCOMPLETE")

    owner_lock = _parse_object(evidence["owner_lock_bytes"], "A22N_CANDIDATE_OWNER_LOCK_INVALID")
    if (verified.get("policy_sha256") != bound.get("policy_sha256")
            or verified.get("network_id") is None
            or verified.get("precreate_receipt_sha256") is None
            or verified.get("postcreate_receipt_sha256") is None
            or bound.get("owner_lock_sha256") != trusted_owner_sha
            or bound.get("news_compose_sha256") != _sha(news_compose_bytes)
            or bound.get("news_lock_sha256") != _sha(news_lock_bytes)
            or bound.get("network_name") != owner_lock.get("control_network", {}).get("name")):
        _fail("A22N_CANDIDATE_EVIDENCE_BINDING_MISMATCH")

    proof = {
        "binding_status": "bound_candidate_only",
        "executable": False,
        "plan_status": "candidate_only",
        "owner_lock_sha256": bound["owner_lock_sha256"],
        "owner_project": bound["owner_project"],
        "news_project": bound["news_project"],
        "news_compose_sha256": canonical._sha(compose),
        "news_lock_sha256": bound["news_lock_sha256"],
        "news_lock_canonical_sha256": canonical._sha(lock),
        "network_name": bound["network_name"],
        "network_id": verified["network_id"],
        "policy_sha256": verified["policy_sha256"],
        "precreate_receipt_sha256": verified["precreate_receipt_sha256"],
        "postcreate_receipt_sha256": verified["postcreate_receipt_sha256"],
        "endpoint_identity_sha256": _endpoint_identity_sha256(evidence["postcreate_receipt_bytes"]),
        "network": {
            "name": policy["network"]["name"],
            "driver": policy["network"]["driver"],
            "internal": policy["network"]["docker_internal"],
            "options": policy["network"]["options"],
            "ipam_subnets": _ipam_subnets(policy),
        },
    }
    if (compose.get("name") != lock.get("project_name")
            or lock.get("external_network_bindings", {}).get("control", {}).get("owner_lock_sha256")
            != trusted_owner_sha):
        _fail("A22N_CANDIDATE_EXTERNAL_BINDING_MISMATCH")
    try:
        candidate = canonical._build_candidate_impl(
            compose, bindings, lock, manifest, filesystem_root=filesystem_root,
            test_filesystem=test_filesystem, external_network_proof=proof,
        )
    except canonical.CanonicalPrestartError as exc:
        code = str(exc)
        raise CandidateBindingError(
            code if code.startswith("A22N_") else "A22N_CANDIDATE_CANONICAL_BUILD_FAILED"
        ) from exc
    candidate["executable"] = False
    candidate["external_network_binding_evidence"] = {
        "binding_status": bound["binding_status"],
        "owner_lock_sha256": bound["owner_lock_sha256"],
        "owner_compose_sha256": bound["owner_compose_sha256"],
        "news_compose_sha256": bound["news_compose_sha256"],
        "news_lock_sha256": bound["news_lock_sha256"],
        "policy_sha256": verified["policy_sha256"],
        "precreate_receipt_sha256": verified["precreate_receipt_sha256"],
        "postcreate_receipt_sha256": verified["postcreate_receipt_sha256"],
        "network_id": verified["network_id"],
        "network_name": bound["network_name"],
        "endpoint_identity_sha256": proof["endpoint_identity_sha256"],
    }
    try:
        require_news_russian_executable_plan(candidate)
    except ExecutionGateError:
        return candidate
    _fail("A22N_CANDIDATE_EXECUTION_GATE_NOT_CLOSED")
