"""Build and commit SourceObservation/v1 only after durable raw capture."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Callable, Protocol
from urllib.parse import urlsplit


class RawAssetStore(Protocol):
    def put(self, content: bytes, *, expected_sha256: str) -> dict[str, Any]: ...


class RawCaptureHTTP:
    """Persist each successful response before returning it to the parser."""

    MAX_CAPTURED_PAGES = 20
    MAX_CAPTURED_BYTES = 25 * 1024 * 1024

    def __init__(self, http, raw_store: RawAssetStore):
        self.http = http
        self.raw_store = raw_store
        self.receipts: list[dict[str, Any]] = []
        self.captures: list[dict[str, Any]] = []
        self.responses: list[dict[str, Any]] = []
        self.captured_bytes = 0
        self.last_capture: dict[str, Any] | None = None
        self.last_status: int | None = None

    def get(self, url: str, headers: dict[str, str] | None = None):
        self.last_capture = None
        self.last_status = None
        status, content, response_headers, final_url = self.http.get(url, headers)
        self.last_status = status
        self.responses.append({
            "requested_url": url,
            "final_url": final_url,
            "status": status,
        })
        if status == 200:
            if (len(self.captures) >= self.MAX_CAPTURED_PAGES
                    or self.captured_bytes + len(content) > self.MAX_CAPTURED_BYTES):
                raise ValueError("RAW_CAPTURE_LIMIT_EXCEEDED")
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
            self.captures.append({
                "requested_url": url,
                "final_url": final_url,
                "status": status,
                "content": content,
                "receipt": receipt,
            })
            self.captured_bytes += len(content)
            # Keep one transient response reference for adapters that extract
            # metadata omitted by the pinned parser. Raw remains durably stored
            # first, and the value is never returned in a public receipt.
            self.last_capture = self.captures[-1]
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


def _contract_rights(rights: dict[str, Any]) -> dict[str, Any]:
    if (
        not isinstance(rights, dict)
        or rights.get("status") not in {"verified", "restricted", "unknown", "rejected"}
        or not isinstance(rights.get("basis"), str)
        or not rights["basis"].strip()
        or len(rights["basis"]) > 512
    ):
        raise ValueError("OBSERVATION_RIGHTS_INVALID")
    evidence = rights.get("evidence_hashes")
    if not isinstance(evidence, list):
        raise ValueError("OBSERVATION_RIGHTS_INVALID")
    hashes = []
    for item in evidence:
        digest = item.removeprefix("sha256:") if isinstance(item, str) else ""
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("OBSERVATION_RIGHTS_INVALID")
        hashes.append(f"sha256:{digest}")
    if len(set(hashes)) != len(hashes):
        raise ValueError("OBSERVATION_RIGHTS_INVALID")
    result = {"status": rights["status"], "basis": rights["basis"], "evidence_hashes": hashes}
    if rights.get("license_url"):
        _validate_url(rights["license_url"])
        result["license_url"] = rights["license_url"]
    return result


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
    if (
        not isinstance(instance_id, str)
        or not isinstance(source_id, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", instance_id)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", source_id)
    ):
        raise ValueError("OBSERVATION_ID_INVALID")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 2048):
        raise ValueError("OBSERVATION_CURSOR_INVALID")
    _validate_url(url)
    if len(raw_sha256) != 64 or any(char not in "0123456789abcdef" for char in raw_sha256):
        raise ValueError("OBSERVATION_RAW_HASH_INVALID")
    if not isinstance(parser_version, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", parser_version
    ):
        raise ValueError("OBSERVATION_PARSER_VERSION_INVALID")
    contract_rights = _contract_rights(rights)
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
        "rights": contract_rights,
        "completeness": completeness,
    }
    if published_at is not None:
        result["published_at"] = _utc_timestamp(published_at)
    if updated_at is not None:
        result["updated_at"] = _utc_timestamp(updated_at)
    return result


def validate_source_observation(value: dict[str, Any]) -> None:
    """Reject envelopes that cannot be reproduced exactly by the v1 builder."""
    try:
        expected = build_source_observation(
            instance_id=value["instance_id"],
            source_id=value["source_id"],
            cursor=value["cursor"],
            url=value["url"],
            fetched_at=value["fetched_at"],
            raw_sha256=value["raw_hash"].removeprefix("sha256:"),
            parser_version=value["parser_version"],
            rights=value["rights"],
            completeness=value["completeness"],
            published_at=value.get("published_at"),
            updated_at=value.get("updated_at"),
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("SOURCE_OBSERVATION_INVALID") from None
    if expected != value:
        raise ValueError("SOURCE_OBSERVATION_INVALID")


def capture_and_commit(
    *,
    content: bytes,
    raw_store: RawAssetStore,
    observation: dict[str, Any],
    next_cursor: Any,
    expected_cursor_revision: int,
    commit_page: Callable[[dict[str, Any], dict[str, Any], str | None, int], dict[str, Any]],
) -> dict[str, Any]:
    """Persist raw bytes first; then atomically commit observation and cursor.

    ``commit_page`` must store the observation and perform cursor compare-and-swap
    in one database transaction. It receives the verified raw-store receipt and
    must return the committed cursor revision, cursor, and canonical observation
    hash. A failure before that call cannot advance the cursor.
    """
    if not isinstance(content, bytes):
        raise ValueError("RAW_CONTENT_MUST_BE_BYTES")
    if type(expected_cursor_revision) is not int or expected_cursor_revision < 0:
        raise ValueError("CURSOR_REVISION_INVALID")
    validate_source_observation(observation)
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
    result = commit_page(observation, receipt, next_cursor, expected_cursor_revision)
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
