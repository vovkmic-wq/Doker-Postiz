"""Durable, single-attempt claims for model preparation of source observations."""

from __future__ import annotations

import json
import math
import re
from typing import Any
from uuid import UUID, uuid4

from news_store import NewsStoreError


_TRANSITIONS = {
    "claimed": {"bound", "duplicate", "review_required", "blocked_unknown"},
    "bound": {"model_started", "duplicate", "review_required", "blocked_unknown"},
    "model_started": {"completed", "review_required", "blocked_unknown"},
    "completed": set(), "review_required": set(), "duplicate": set(), "blocked_unknown": set(),
}
_DETAIL_FIELDS = {"hub_job_id", "material_id", "story_id", "draft_id", "draft_revision",
                  "draft_sha256", "result", "error_code", "language_checks", "storage_admission"}
_LANGUAGE_CHECK_FIELDS = {"language", "confidence", "reason_code", "model", "context_sha256",
                          "result_sha256", "native_completion"}
_LANGUAGE_MODELS = {"proxmox/qwen35-9b", "proxmox/qwen25-coder-7b"}
_COMPLETION_FILES = {"intent.json", "session.json", "create.json", "create.raw", "response.json",
                     "response.raw", "validated.json"}


def _validate_language_checks(value: Any, *, allow_partial: bool = False) -> None:
    if (not isinstance(value, list) or not (1 <= len(value) <= 2)
            or (len(value) != 2 and not allow_partial)):
        raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
    models = set()
    for row in value:
        if (not isinstance(row, dict) or set(row) != _LANGUAGE_CHECK_FIELDS
                or row.get("language") not in {"ru", "non_ru", "mixed", "uncertain"}
                or type(row.get("confidence")) not in (int, float)
                or not math.isfinite(row["confidence"]) or not 0 <= row["confidence"] <= 1
                or row.get("reason_code") not in {"RU_CONFIRMED", "NON_RUSSIAN", "MIXED", "UNCERTAIN"}
                or row.get("model") not in _LANGUAGE_MODELS
                or not isinstance(row.get("context_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", row["context_sha256"])
                or not isinstance(row.get("result_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", row["result_sha256"])):
            raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
        expected_reason = {"ru": "RU_CONFIRMED", "non_ru": "NON_RUSSIAN",
                           "mixed": "MIXED", "uncertain": "UNCERTAIN"}[row["language"]]
        completion = row.get("native_completion")
        if (row["reason_code"] != expected_reason or not isinstance(completion, dict)
                or set(completion) != {"contract", "directory", "prompt_sha256", "text_sha256", "files"}
                or completion.get("contract") != "opencode-completed-generation-v1"
                or not isinstance(completion.get("directory"), str)
                or not re.fullmatch(r"data/opencode-requests/[0-9a-f-]{36}", completion["directory"])
                or any(not isinstance(completion.get(key), str)
                       or not re.fullmatch(r"[a-f0-9]{64}", completion[key])
                       for key in ("prompt_sha256", "text_sha256"))
                or not isinstance(completion.get("files"), dict)
                or set(completion["files"]) != _COMPLETION_FILES
                or any(not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                       for digest in completion["files"].values())):
            raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
        models.add(row["model"])
    if (len(models) != len(value) or (len(value) == 2 and models != _LANGUAGE_MODELS)):
        raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")


def _valid_identity(instance_id: str, observation_id: str, revision: int, evidence_sha256: str) -> None:
    if (not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id)
            or not isinstance(observation_id, str) or not observation_id or len(observation_id) > 128
            or type(revision) is not int or revision < 1
            or not isinstance(evidence_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", evidence_sha256)):
        raise NewsStoreError("NEWS_PREPARE_CLAIM_INVALID")


def begin_claim(connection, *, instance_id: str, observation_id: str, profile_revision: int,
                evidence_sha256: str,
                admission_receipt: dict[str, Any] | None = None) -> dict[str, Any]:
    """Commit a unique attempt before Hub ingestion can call the clustering model."""
    _valid_identity(instance_id, observation_id, profile_revision, evidence_sha256)
    if admission_receipt is not None:
        from storage_admission import valid_durable_admission_receipt

        if not valid_durable_admission_receipt(
                admission_receipt, operation="new_preparation", instance_id=instance_id, profile="news"):
            raise NewsStoreError("NEWS_PREPARE_ADMISSION_RECEIPT_INVALID")
    claim_id = str(uuid4())
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO editorial_news.prepare_claims(instance_id,observation_id,claim_id,profile_revision,"
            "evidence_sha256,state) VALUES (%s,%s,%s,%s,%s,'claimed') "
            "ON CONFLICT (instance_id,observation_id) DO NOTHING RETURNING claim_id,state",
            (instance_id, observation_id, claim_id, profile_revision, evidence_sha256),
        )
        created = cursor.fetchone()
        if created is None:
            cursor.execute(
                "SELECT claim_id,state,profile_revision,evidence_sha256 FROM editorial_news.prepare_claims "
                "WHERE instance_id=%s AND observation_id=%s",
                (instance_id, observation_id),
            )
            existing = cursor.fetchone()
            if existing is None:
                raise NewsStoreError("NEWS_PREPARE_CLAIM_RECONCILE")
            return {"created": False, "claim_id": str(existing[0]), "state": existing[1],
                    "profile_revision": existing[2], "evidence_sha256": existing[3]}
        cursor.execute(
            "INSERT INTO editorial_news.prepare_claim_events(instance_id,observation_id,claim_id,event_type,payload) "
            "VALUES (%s,%s,%s,'claimed',%s::jsonb)",
            (instance_id, observation_id, claim_id,
            json.dumps({"profile_revision": profile_revision, "evidence_sha256": evidence_sha256,
                        **({"storage_admission": admission_receipt} if admission_receipt is not None else {})},
                        sort_keys=True, separators=(",", ":"))),
        )
    return {"created": True, "claim_id": claim_id, "state": "claimed",
            "profile_revision": profile_revision, "evidence_sha256": evidence_sha256}


def read_claim(connection, *, instance_id: str, observation_id: str) -> dict[str, Any] | None:
    """Read the durable attempt before preview so terminal gate failures stay terminal."""
    if (not isinstance(instance_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id)
            or not isinstance(observation_id, str) or not observation_id or len(observation_id) > 128):
        raise NewsStoreError("NEWS_PREPARE_CLAIM_INVALID")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT claim_id,state,profile_revision,evidence_sha256 FROM editorial_news.prepare_claims "
            "WHERE instance_id=%s AND observation_id=%s",
            (instance_id, observation_id),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    return {"claim_id": str(row[0]), "state": row[1], "profile_revision": row[2],
            "evidence_sha256": row[3]}


def record_language_check(connection, *, instance_id: str, observation_id: str,
                          claim_id: str, receipt: dict[str, Any]) -> str:
    """Append one model receipt before ingestion; exact repeats are read-only idempotent."""
    _valid_identity(instance_id, observation_id, 1, "0" * 64)
    try:
        normalized_claim = str(UUID(claim_id))
    except (TypeError, ValueError, AttributeError):
        raise NewsStoreError("NEWS_PREPARE_CLAIM_INVALID") from None
    _validate_language_checks([receipt], allow_partial=True)
    payload = {"receipt": receipt}
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT state FROM editorial_news.prepare_claims "
            "WHERE instance_id=%s AND observation_id=%s AND claim_id=%s FOR UPDATE",
            (instance_id, observation_id, normalized_claim),
        )
        claim = cursor.fetchone()
        if claim is None or claim[0] != "claimed":
            raise NewsStoreError("NEWS_PREPARE_CLAIM_CHANGED")
        cursor.execute(
            "SELECT payload FROM editorial_news.prepare_claim_events "
            "WHERE instance_id=%s AND observation_id=%s AND claim_id=%s "
            "AND event_type='language_check' AND payload->'receipt'->>'model'=%s ORDER BY event_id",
            (instance_id, observation_id, normalized_claim, receipt["model"]),
        )
        existing = cursor.fetchall()
        if existing:
            if len(existing) == 1:
                stored = existing[0][0]
                if isinstance(stored, str):
                    try:
                        stored = json.loads(stored)
                    except json.JSONDecodeError:
                        stored = None
                if stored == payload:
                    return "already_recorded"
            raise NewsStoreError("NEWS_PREPARE_LANGUAGE_RECEIPT_CONFLICT")
        cursor.execute(
            "INSERT INTO editorial_news.prepare_claim_events "
            "(instance_id,observation_id,claim_id,event_type,payload) "
            "VALUES (%s,%s,%s,'language_check',%s::jsonb)",
            (instance_id, observation_id, normalized_claim,
             json.dumps(payload, sort_keys=True, separators=(",", ":"))),
        )
    return "recorded"


def transition_claim(connection, *, instance_id: str, observation_id: str, claim_id: str,
                     expected_state: str, state: str, details: dict[str, Any] | None = None) -> None:
    """CAS one allowed claim transition and append its redacted evidence event."""
    if (expected_state not in _TRANSITIONS or state not in _TRANSITIONS[expected_state]
            or not isinstance(details or {}, dict) or set(details or {}) - _DETAIL_FIELDS):
        raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
    try:
        normalized_claim = str(UUID(claim_id))
    except (TypeError, ValueError, AttributeError):
        raise NewsStoreError("NEWS_PREPARE_CLAIM_INVALID") from None
    _valid_identity(instance_id, observation_id, 1, "0" * 64)
    values = details or {}
    if "storage_admission" in values:
        from storage_admission import valid_durable_admission_receipt

        if not valid_durable_admission_receipt(
                values["storage_admission"], operation="new_preparation",
                instance_id=instance_id, profile="news"):
            raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
    if "language_checks" in values:
        if state not in {"review_required", "duplicate", "bound", "blocked_unknown"}:
            raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
        _validate_language_checks(values["language_checks"], allow_partial=state == "blocked_unknown")
    for key in ("hub_job_id", "material_id", "story_id", "draft_id", "draft_sha256", "error_code"):
        if key in values and (not isinstance(values[key], str) or not values[key] or len(values[key]) > 256):
            raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
    if "draft_revision" in values and (type(values["draft_revision"]) is not int or values["draft_revision"] < 1):
        raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
    if "draft_sha256" in values and not re.fullmatch(r"[a-f0-9]{64}", values["draft_sha256"]):
        raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
    result = values.get("result")
    if result is not None:
        if (not isinstance(result, dict)
                or set(result) - {"state", "draft_id", "draft_revision", "draft_sha256", "story_id",
                                  "material_id", "publishable", "quality_state", "checks"}
                or not isinstance(result.get("checks", []), list)
                or any(not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code)
                       for code in result.get("checks", []))):
            raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
        if (not isinstance(result.get("state"), str)
                or result.get("state") not in {"ready", "review_required"}
                or result.get("publishable") is not False
                or type(result.get("draft_revision")) is not int or result["draft_revision"] < 1
                or not isinstance(result.get("draft_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", result["draft_sha256"])):
            raise NewsStoreError("NEWS_PREPARE_TRANSITION_INVALID")
    allowed_payload = {key: value for key, value in values.items() if key != "result"}
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE editorial_news.prepare_claims SET state=%s,hub_job_id=COALESCE(%s,hub_job_id),"
            "material_id=COALESCE(%s,material_id),story_id=COALESCE(%s,story_id),draft_id=COALESCE(%s,draft_id),"
            "draft_revision=COALESCE(%s,draft_revision),draft_sha256=COALESCE(%s,draft_sha256),"
            "result=COALESCE(%s::jsonb,result),error_code=COALESCE(%s,error_code),updated_at=now() "
            "WHERE instance_id=%s AND observation_id=%s AND claim_id=%s AND state=%s",
            (state, values.get("hub_job_id"), values.get("material_id"), values.get("story_id"),
             values.get("draft_id"), values.get("draft_revision"), values.get("draft_sha256"),
             json.dumps(result, sort_keys=True, separators=(",", ":")) if result is not None else None,
             values.get("error_code"), instance_id, observation_id, normalized_claim, expected_state),
        )
        if cursor.rowcount != 1:
            raise NewsStoreError("NEWS_PREPARE_CLAIM_CHANGED")
        event_payload = {"from": expected_state, "to": state, **allowed_payload}
        cursor.execute(
            "INSERT INTO editorial_news.prepare_claim_events(instance_id,observation_id,claim_id,event_type,payload) "
            "VALUES (%s,%s,%s,%s,%s::jsonb)",
            (instance_id, observation_id, normalized_claim, state,
             json.dumps(event_payload, sort_keys=True, separators=(",", ":"))),
        )


def recover_active_claim(connection, *, instance_id: str, observation_id: str, claim_id: str,
                         state: str) -> None:
    """Fence any interrupted model claim as unknown; never make it eligible again."""
    if state not in {"claimed", "bound", "model_started"}:
        raise NewsStoreError("NEWS_PREPARE_CLAIM_NOT_ACTIVE")
    transition_claim(connection, instance_id=instance_id, observation_id=observation_id,
                     claim_id=claim_id, expected_state=state, state="blocked_unknown",
                     details={"error_code": "NEWS_PREPARE_INTERRUPTED_UNKNOWN"})
