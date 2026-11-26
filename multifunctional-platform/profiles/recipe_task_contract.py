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
