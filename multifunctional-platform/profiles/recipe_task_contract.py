"""Strict C07 task-boundary validation against the pinned platform schemas."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from recept_http import CONTRACT_ARTIFACT_SHA256, ReceptClientError


CONTRACT_DIR = Path(__file__).parents[1] / "contracts" / "recipes-v1" / "specs" / "integration"


@lru_cache(maxsize=2)
def _validator(name: str) -> Draft202012Validator:
    """Load one schema only after verifying the exact pinned contract package."""
    try:
        raw = (CONTRACT_DIR / "schemas.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != CONTRACT_ARTIFACT_SHA256["schemas.json"]:
            raise ValueError("schema digest mismatch")
        document = json.loads(raw)
        definition = document["$defs"][name]
        schema = {
            "$schema": document["$schema"],
            "$defs": document["$defs"],
            "$ref": f"#/$defs/{name}",
        }
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        # Force schema checking here so a malformed local contract cannot be
        # mistaken for a payload rejection later.
        Draft202012Validator.check_schema(definition)
        return validator
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise ReceptClientError("CONTRACT_SCHEMA_INVALID") from None


def validate_c07_task(payload: Any) -> dict[str, Any]:
    """Validate a normalize task payload before any compute or asset writes."""
    if next(_validator("PrepNormalizeInput").iter_errors(payload), None) is not None:
        raise ReceptClientError("NORMALIZE_TASK_INVALID")
    return payload


def validate_c07_result(result: Any) -> dict[str, Any]:
    """Reject a normalizer result that does not satisfy PrepNormalizeOutput."""
    if next(_validator("PrepNormalizeOutput").iter_errors(result), None) is not None:
        raise ReceptClientError("NORMALIZE_RESULT_INVALID")
    return result


def validate_c07_active_claim(claim: Any) -> dict[str, Any]:
    """Validate C04's active proof and cross-bind it to the exact C07 envelope."""
    if next(_validator("CoreActiveClaim").iter_errors(claim), None) is not None:
        raise ReceptClientError("NORMALIZE_CLAIM_INVALID")
    envelope = claim["envelope"]
    proof = claim["proof"]
    grant = claim["grant"]
    if envelope["task_type"] != "normalize":
        raise ReceptClientError("NORMALIZE_CLAIM_TASK_MISMATCH")
    validate_c07_task(envelope["payload"])
    recipe_id = envelope.get("recipe_id")
    if (
        not isinstance(recipe_id, str)
        or grant["resource"] != {"kind": "recipe", "id": recipe_id}
        or grant["job_id"] != envelope["job_id"]
        or proof["job_id"] != envelope["job_id"]
        or grant["operation_id"] != envelope["operation_id"]
        or grant["input_hash"] != envelope["input_hash"]
        or proof["queue_epoch"] != grant["queue_epoch"]
        or envelope["payload"]["original"]["recipe_id"] != recipe_id
        or envelope["payload"]["original_revision"]["recipe_id"] != recipe_id
        or proof["expected_revision"] != envelope["payload"]["original_revision"]["revision"]
    ):
        raise ReceptClientError("NORMALIZE_CLAIM_BINDING_MISMATCH")
    identity = {
        "contract_version": envelope["contract_version"],
        "task_type": envelope["task_type"],
        "policy_version": envelope["policy_version"],
        "payload": envelope["payload"],
        "recipe_id": recipe_id,
        "workflow_id": envelope["workflow_id"],
    }
    if "effect_plan" in envelope:
        identity["effect_plan"] = envelope["effect_plan"]
    try:
        canonical = json.dumps(
            identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise ReceptClientError("NORMALIZE_CLAIM_INPUT_HASH_INVALID") from None
    if hashlib.sha256(canonical).hexdigest() != envelope["input_hash"]:
        raise ReceptClientError("NORMALIZE_CLAIM_INPUT_HASH_MISMATCH")
    return claim
