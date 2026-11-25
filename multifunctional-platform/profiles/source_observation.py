"""Build and commit SourceObservation/v1 only after durable raw capture."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Callable, Protocol
from urllib.parse import urlsplit


class RawAssetStore(Protocol):
    def put(self, content: bytes, *, expected_sha256: str) -> dict[str, Any]: ...


class RawCaptureHTTP:
    """Persist each successful response before returning it to the parser."""

    def __init__(self, http, raw_store: RawAssetStore):
        self.http = http
        self.raw_store = raw_store
        self.receipts: list[dict[str, Any]] = []

    def get(self, url: str, headers: dict[str, str] | None = None):
        status, content, response_headers, final_url = self.http.get(url, headers)
        if status == 200:
            digest = hashlib.sha256(content).hexdigest()
            receipt = self.raw_store.put(content, expected_sha256=digest)
            if (
                not isinstance(receipt, dict)
                or receipt.get("sha256") != digest
                or receipt.get("size_bytes") != len(content)
                or not receipt.get("asset_id")
            ):
                raise ValueError("RAW_STORE_RECEIPT_INVALID")
            self.receipts.append(receipt)
        return status, content, response_headers, final_url


def _utc_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError("OBSERVATION_TIME_MUST_BE_UTC")
    return parsed.isoformat().replace("+00:00", "Z")


def _validate_url(url: str) -> None:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError("OBSERVATION_URL_INVALID")


def build_source_observation(
    *,
    instance_id: str,
    source_id: str,
    cursor: str | None,
    url: str,
    fetched_at: str,
    raw_sha256: str,
    parser_version: str,
    rights: dict[str, Any],
    completeness: str,
    published_at: str | None = None,
    updated_at: str | None = None,
) -> dict[str, Any]:
    """Construct the platform-v1 envelope and validate its local invariants."""
    if not instance_id or not source_id or len(instance_id) > 128 or len(source_id) > 128:
        raise ValueError("OBSERVATION_ID_INVALID")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 2048):
        raise ValueError("OBSERVATION_CURSOR_INVALID")
    _validate_url(url)
    if len(raw_sha256) != 64 or any(char not in "0123456789abcdef" for char in raw_sha256):
        raise ValueError("OBSERVATION_RAW_HASH_INVALID")
    if not parser_version or len(parser_version) > 64:
        raise ValueError("OBSERVATION_PARSER_VERSION_INVALID")
    if not isinstance(rights, dict) or rights.get("status") not in {
        "verified",
        "restricted",
        "unknown",
        "rejected",
    }:
        raise ValueError("OBSERVATION_RIGHTS_INVALID")
    if completeness not in {"complete", "partial", "truncated", "unknown"}:
        raise ValueError("OBSERVATION_COMPLETENESS_INVALID")
    result = {
        "contract": "SourceObservation/v1",
        "instance_id": instance_id,
        "source_id": source_id,
        "cursor": cursor,
        "url": url,
        "fetched_at": _utc_timestamp(fetched_at),
        "raw_hash": f"sha256:{raw_sha256}",
        "parser_version": parser_version,
        "rights": rights,
        "completeness": completeness,
    }
    if published_at is not None:
        result["published_at"] = _utc_timestamp(published_at)
    if updated_at is not None:
        result["updated_at"] = _utc_timestamp(updated_at)
    return result


def capture_and_commit(
    *,
    content: bytes,
    raw_store: RawAssetStore,
    observation: dict[str, Any],
    next_cursor: str | None,
    expected_cursor_revision: int,
    commit_page: Callable[[dict[str, Any], str | None, int], dict[str, Any]],
) -> dict[str, Any]:
    """Persist raw bytes first; then atomically commit observation and cursor.

    ``commit_page`` must store the observation and perform cursor compare-and-swap
    in one database transaction. It must return the committed cursor revision and
    cursor. A failure before that call cannot advance the cursor.
    """
    if not isinstance(content, bytes):
        raise ValueError("RAW_CONTENT_MUST_BE_BYTES")
    if not isinstance(expected_cursor_revision, int) or expected_cursor_revision < 0:
        raise ValueError("CURSOR_REVISION_INVALID")
    digest = hashlib.sha256(content).hexdigest()
    if observation.get("raw_hash") != f"sha256:{digest}":
        raise ValueError("RAW_HASH_MISMATCH")
    receipt = raw_store.put(content, expected_sha256=digest)
    if (
        not isinstance(receipt, dict)
        or receipt.get("sha256") != digest
        or receipt.get("size_bytes") != len(content)
        or not receipt.get("asset_id")
    ):
        raise ValueError("RAW_STORE_RECEIPT_INVALID")
    result = commit_page(observation, next_cursor, expected_cursor_revision)
    if (
        not isinstance(result, dict)
        or result.get("cursor_revision") != expected_cursor_revision + 1
        or result.get("cursor") != next_cursor
        or result.get("observation_hash") != hashlib.sha256(_canonical(observation)).hexdigest()
    ):
        raise ValueError("SOURCE_PAGE_COMMIT_UNVERIFIED")
    return {
        "observation": observation,
        "raw_asset": receipt,
        "cursor": next_cursor,
        "cursor_revision": expected_cursor_revision + 1,
        "observation_hash": result["observation_hash"],
    }


def _canonical(value: dict[str, Any]) -> bytes:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
