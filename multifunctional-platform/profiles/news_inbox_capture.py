"""Bind a normalized Inbox capture to the trusted C05 receipt before planning."""

import hashlib
import json
from datetime import datetime, timezone

from news_inbox import inbox_candidate
from source_observation import build_source_observation


def capture_bytes(row, source):
    """Serialize only the reader envelope, never a transport session or credential."""
    inbox_candidate(row, source)
    return json.dumps(
        {"platform": row.platform, "event_key": row.event_key,
         "source_id": source["source_id"], "payload": row.payload},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def bind_capture(row, source, *, instance_id, fetched_at, receipt, verified_text=False):
    """Caller obtains the receipt from trusted storage, never from the message."""
    raw = capture_bytes(row, source)
    digest = hashlib.sha256(raw).hexdigest()
    if (not isinstance(receipt, dict) or receipt.get("sha256") != digest
            or type(receipt.get("size_bytes")) is not int or receipt["size_bytes"] != len(raw)
            or type(receipt.get("revision")) is not int or receipt["revision"] < 1
            or any(not isinstance(receipt.get(k), str) or not receipt[k].strip()
                   for k in ("receipt_id", "asset_id"))):
        raise ValueError("NEWS_INBOX_RECEIPT_MISMATCH")
    return capture_page(row, source, instance_id, fetched_at, digest, verified_text)


def capture_page(row, source, instance_id, fetched_at, digest, verified_text):
    """Plan a page identity without writing raw bytes or claiming a receipt."""
    item = inbox_candidate(row, source)

    def utc(epoch):
        return datetime.fromtimestamp(epoch, timezone.utc).isoformat()

    observation = build_source_observation(
        instance_id=instance_id, source_id=source["source_id"], cursor=row.event_key,
        url=item["url"], fetched_at=fetched_at, raw_sha256=digest,
        parser_version="news-ingest-inbox-v1", rights=source["rights"],
        completeness="complete" if verified_text is True else "partial",
        published_at=utc(item["published_at"]),
        updated_at=utc(item["updated_at"]) if "updated_at" in item else None,
    )
    return item, observation


def persist_capture(row, source, *, instance_id, fetched_at, raw_store, verified_text=False):
    """Persist an authorized reader envelope before committing the editorial cursor."""
    raw = capture_bytes(row, source)
    if len(raw) > 25 * 1024 * 1024:
        raise ValueError("RAW_CAPTURE_LIMIT_EXCEEDED")
    receipt = raw_store.put(raw, expected_sha256=hashlib.sha256(raw).hexdigest())
    item, observation = bind_capture(
        row, source, instance_id=instance_id, fetched_at=fetched_at, receipt=receipt,
        verified_text=verified_text,
    )
    return item, observation, receipt


def commit_capture(connection, *, profile, source_id, row, fetched_at, raw_store,
                   expected_cursor_revision, verified_text=False):
    """Caller fences collection and storage admission. Acknowledge only after commit."""
    from news_store import NewsStoreError, commit_source_page, record_candidate
    from validate_profiles import validate_profile

    validate_profile(profile)
    source = next((s for s in profile["sources"] if s["source_id"] == source_id), None)
    if source is None or source["kind"] not in ("telegram", "max"):
        raise ValueError("NEWS_INBOX_SOURCE_INVALID")
    instance = profile["instance_id"]
    if type(expected_cursor_revision) is not int or expected_cursor_revision < 0:
        raise NewsStoreError("SOURCE_CURSOR_REVISION_CONFLICT")
    raw_hash = hashlib.sha256(capture_bytes(row, source)).hexdigest()
    with connection.transaction():
        # Serialize the replay lookup with the same fence as commit_source_page.
        connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                           (f"editorial_news:cursor:{instance}:{source_id}",))
        current = connection.execute(
            "SELECT cursor_revision,cursor_state FROM editorial_news.source_cursors "
            "WHERE instance_id=%s AND source_id=%s FOR UPDATE", (instance, source_id)
        ).fetchone()
        if (current[0] if current else 0) != expected_cursor_revision:
            raise NewsStoreError("SOURCE_CURSOR_REVISION_CONFLICT")
        previous = connection.execute(
            "SELECT observation_hash,raw_sha256 FROM editorial_news.source_observations "
            "WHERE instance_id=%s AND source_id=%s AND observation->>'cursor'=%s "
            "AND observation->>'parser_version'='news-ingest-inbox-v1' LIMIT 2",
            (instance, source_id, row.event_key),
        ).fetchall()
        if previous:
            if not current or len(previous) != 1 or previous[0][1] != raw_hash:
                raise NewsStoreError("NEWS_INBOX_EVENT_CONFLICT")
            return ({"instance_id": instance, "source_id": source_id,
                     "cursor_revision": current[0], "cursor": current[1],
                     "observation_hash": previous[0][0]},
                    {"decision": "duplicate", "persisted": False,
                     "eligible_for_preparation": False})
        item, observation, receipt = persist_capture(
            row, source, instance_id=instance, fetched_at=fetched_at, raw_store=raw_store,
            verified_text=verified_text,
        )
        cursor = {"event_key": row.event_key}
        if verified_text and "_reader_version" in row.payload:
            cursor["run_id"] = row.payload["_reader_version"]["run_id"]
        page = commit_source_page(
            connection, profile=profile, observation=observation, raw_receipt=receipt,
            next_cursor=cursor,
            expected_cursor_revision=expected_cursor_revision,
        )
        result = record_candidate(connection, profile=profile, candidate=item)
    return page, result
