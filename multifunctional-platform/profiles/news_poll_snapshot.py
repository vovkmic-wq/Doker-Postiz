"""Read a consistent, bounded NEWS source cursor and poll-state snapshot.

This read adapter does not activate a source or contact its endpoint. It exposes
the revisions required by the existing compare-and-swap commit functions so a
future worker can plan from durable state instead of inventing an empty cursor.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from news_store import NewsStoreError
from validate_profiles import validate_profile


EMPTY_POLL_STATE = {
    "consecutive_failures": 0,
    "last_attempt_at": None,
    "last_success_at": None,
    "next_poll_at": 0,
    "last_error_code": None,
    "last_outcome": "success",
}


def _bounded_json(value: Any, *, limit: int, code: str) -> Any:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        raise NewsStoreError(code) from None
    if len(encoded) > limit:
        raise NewsStoreError(code)
    return value


def _finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _validate_poll_state(value: Any, *, instance_id: str | None = None,
                         profile: str | None = None) -> None:
    required = {"consecutive_failures", "last_attempt_at", "last_success_at",
                "next_poll_at", "last_error_code", "last_outcome"}
    if not isinstance(value, dict):
        raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    outcome = value.get("last_outcome")
    if not isinstance(outcome, str) or outcome not in {"success", "not_modified", "failure"}:
        raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    allowed = required | ({"backoff_seconds"} if outcome == "failure" else set()) | {"storage_admission"}
    if "item_rejected" in value:
        from legacy_collector_adapter import valid_item_rejections

        if profile != "news" or outcome != "success" or not valid_item_rejections(value["item_rejected"]):
            raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
        allowed.add("item_rejected")
    if frozenset(value) not in {frozenset(allowed), frozenset(allowed - {"storage_admission"})}:
        raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    if "storage_admission" in value:
        from storage_admission import valid_durable_admission_receipt

        if not valid_durable_admission_receipt(
                value["storage_admission"], operation="new_collection",
                instance_id=instance_id, profile=profile):
            raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    failures = value.get("consecutive_failures")
    if type(failures) is not int or not 0 <= failures <= 32:
        raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    for key in ("last_attempt_at", "next_poll_at"):
        if not _finite_number(value.get(key)):
            raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    last_success = value.get("last_success_at")
    if last_success is not None and not _finite_number(last_success):
        raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    error_code = value.get("last_error_code")
    if outcome == "failure":
        delay = value.get("backoff_seconds")
        if (failures < 1 or not isinstance(error_code, str)
                or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", error_code)
                or type(delay) is not int or not 1 <= delay <= 86400):
            raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
    elif failures != 0 or error_code is not None:
        raise NewsStoreError("SOURCE_POLL_STATE_INVALID")


def load_source_poll_snapshot(connection, *, profile: dict[str, Any], source_id: str) -> dict[str, Any]:
    """Load cursor/poll state under one SQL snapshot for a configured source.

    Missing rows are represented by revision zero. The profile is still
    validated in its existing paused/manual form; this function cannot enable it.
    """
    try:
        validate_profile(profile)
        if not any(row.get("source_id") == source_id for row in profile["sources"]):
            raise ValueError
        instance_id = profile["instance_id"]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise NewsStoreError("SOURCE_SNAPSHOT_SCOPE_INVALID") from None

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT c.cursor_state, c.cursor_revision, p.state, p.revision "
                "FROM (SELECT %s::text AS instance_id, %s::text AS source_id) scope "
                "LEFT JOIN editorial_news.source_cursors c USING (instance_id, source_id) "
                "LEFT JOIN editorial_news.source_poll_state p USING (instance_id, source_id)",
                (instance_id, source_id),
            )
            row = cursor.fetchone()
        if row is None:
            raise NewsStoreError("SOURCE_SNAPSHOT_MISSING")
        cursor_state, cursor_revision, poll_state, poll_revision = row
        cursor_revision = 0 if cursor_revision is None else cursor_revision
        poll_revision = 0 if poll_revision is None else poll_revision
        if (type(cursor_revision) is not int or cursor_revision < 0
                or type(poll_revision) is not int or poll_revision < 0):
            raise NewsStoreError("SOURCE_SNAPSHOT_REVISION_INVALID")
        if cursor_revision == 0:
            if cursor_state is not None:
                raise NewsStoreError("SOURCE_CURSOR_STATE_INVALID")
            cursor_state = None
        else:
            cursor_state = _bounded_json(cursor_state, limit=8192, code="SOURCE_CURSOR_STATE_INVALID")
        if poll_revision == 0:
            if poll_state is not None:
                raise NewsStoreError("SOURCE_POLL_STATE_INVALID")
            poll_state = dict(EMPTY_POLL_STATE)
        else:
            poll_state = _bounded_json(poll_state, limit=8192, code="SOURCE_POLL_STATE_INVALID")
            _validate_poll_state(poll_state, instance_id=instance_id, profile=profile["profile"])
        return {
            "instance_id": instance_id,
            "source_id": source_id,
            "cursor": cursor_state,
            "cursor_revision": cursor_revision,
            "poll_state": poll_state,
            "poll_revision": poll_revision,
        }
    except NewsStoreError:
        raise
    except Exception as exc:
        raise NewsStoreError("SOURCE_SNAPSHOT_READ_FAILED") from exc
