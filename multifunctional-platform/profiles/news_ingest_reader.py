"""Read the current text version and its exact successful news-ingest poll."""

import base64
from datetime import datetime
import re

from max_postiz_agent.db import Inbox
from news_inbox import inbox_candidate


# apply_result uses one UTC stamp for the message, revision and successful run.
# Do not match by nearest time or trust a later unchanged poll.
READ_VERSIONS = """
SELECT m.source_id,m.platform,s.connector,s.url AS base,m.channel_id,m.external_id,
       m.body,m.url,m.published_at,m.edited_at,m.content_hash,
       f.id AS run_id,f.finished_at,
       r.raw->>'id' AS raw_id, r.raw->>'chat_id' AS raw_chat,
       r.raw->'_news_ingest' AS provenance,
       CASE m.platform WHEN 'telegram' THEN r.raw->>'message' ELSE r.raw->>'text' END AS original,
       CASE m.platform WHEN 'telegram' THEN r.raw->>'date' ELSE r.raw->>'time' END AS original_time,
       count(*) OVER (PARTITION BY m.source_id,m.external_id) AS matches
FROM news_ingest.messages m
JOIN news_ingest.sources s ON s.id=m.source_id AND s.enabled AND s.platform=m.platform
JOIN news_ingest.message_revisions r USING(source_id,external_id,content_hash)
JOIN news_ingest.fetch_runs f ON f.source_id=m.source_id AND f.finished_at=r.observed_at
WHERE r.observed_at=m.updated_at AND f.outcome='success' AND f.started_at<=f.finished_at
  AND f.inserted+f.updated>0 AND trim(m.body)<>'' AND m.url IS NOT NULL
  AND coalesce(r.raw->>'truncated','false')='false'
  AND m.source_id=%s AND f.id>=%s
ORDER BY f.id,m.external_id
"""


def read_versions(connection, source, first_run):
    """Stream one snapshot inclusively. Never checkpoint an incompletely read run."""
    from psycopg.rows import dict_row
    from uuid import uuid4

    if type(first_run) is not int or first_run < 0:
        raise ValueError("NEWS_INBOX_RUN_INVALID")
    with connection.transaction(), connection.cursor(
        name="inbox_" + uuid4().hex, row_factory=dict_row
    ) as cursor:
        cursor.itersize = 50
        cursor.execute(READ_VERSIONS, (source["source_id"], first_run))
        for version in cursor:
            try:
                validate_version(version, source)
            except (TypeError, ValueError, OverflowError) as exc:
                reason = str(exc)
                if reason not in ("NEWS_INBOX_VERSION_MISMATCH", "NEWS_INBOX_ORIGINAL_MISMATCH",
                                  "NEWS_INBOX_LINK_MISMATCH"):
                    reason = "NEWS_INBOX_VERSION_INVALID"
                yield None, {"source_id": source["source_id"], "run_id": version["run_id"],
                             "external_id": version["external_id"], "error_code": reason}
                continue
            yield version, None


def validate_version(version, source):
    v = version
    platform = v["platform"]
    proof = v["provenance"]
    published = v["published_at"]
    if (type(v["matches"]) is not int or v["matches"] != 1
            or type(v["run_id"]) is not int or v["run_id"] <= 0
            or not isinstance(proof, dict) or platform not in ("telegram", "max")
            or v["source_id"] != source["source_id"] or platform != source["kind"]
            or v["base"] != source["url"] or v["channel_id"] != source["external_chat_id"]
            or v["raw_id"] != v["external_id"] or v["original"] != v["body"]
            or not v["body"].strip() or not re.fullmatch("[a-f0-9]{64}", v["content_hash"])
            or not isinstance(published, datetime) or published.utcoffset() is None
            or not isinstance(v["finished_at"], datetime) or v["finished_at"].utcoffset() is None
            or published > v["finished_at"] or (v["edited_at"] is not None
                and not published <= v["edited_at"] <= v["finished_at"])):
        raise ValueError("NEWS_INBOX_VERSION_MISMATCH")
    link = v.get("url")
    if (not isinstance(link, str)
            or not re.fullmatch(re.escape(v["base"]) + r"/[A-Za-z0-9_.-]+", link)
            or link.rsplit("/", 1)[-1] in (".", "..")
            or (platform == "telegram" and (
                not re.fullmatch(r"[1-9][0-9]*", v["external_id"])
                or link != v["base"] + "/" + v["external_id"]
            ))):
        raise ValueError("NEWS_INBOX_LINK_MISMATCH")
    if platform == "max":
        # Match Go inboxPage: a canonical unpadded big-endian uint64.
        mid = v["external_id"]
        if not isinstance(mid, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", mid) or int(mid) >= 2**64:
            raise ValueError("NEWS_INBOX_LINK_MISMATCH")
        slug = base64.urlsafe_b64encode(int(mid).to_bytes(8, "big")).rstrip(b"=").decode("ascii")
        if link != v["base"] + "/" + slug:
            raise ValueError("NEWS_INBOX_LINK_MISMATCH")
    handle = v["base"].rsplit("/", 1)[-1]
    if platform == "telegram":
        stamp = datetime.fromisoformat(v["original_time"] or "")
        valid = (v["connector"] == "telegram_user" and stamp == published
                 and str(proof.get("channel_id")) == v["channel_id"] and proof.get("username") == handle)
    else:
        valid = (v["connector"] == "max_user_pymax"
                 and v["raw_chat"] in (None, v["channel_id"])
                 and proof.get("canonical") == v["url"]
                 and proof.get("chat_id") == v["channel_id"]
                 and proof.get("connector") == v["connector"]
                 and str(round(published.timestamp() * 1000)) == v["original_time"])
    if not valid:
        raise ValueError("NEWS_INBOX_ORIGINAL_MISMATCH")


def verified_event(version, source):
    """Build the existing reader payload only after validating the original."""
    from news_ingest.compat import build_inbox_event
    from news_ingest.models import Source, CollectedMessage

    validate_version(version, source)
    v = version
    platform, proof, published = v["platform"], v["provenance"], v["published_at"]
    handle = v["base"].rsplit("/", 1)[-1]
    src = Source(v["source_id"], platform, v["connector"], v["channel_id"], v["base"])
    msg = CollectedMessage(v["external_id"], v["body"], "", v["url"], published,
                           v["edited_at"], v["content_hash"], {"_news_ingest": proof},
                           v["channel_id"], handle)
    event = build_inbox_event(src, msg, "edited" if msg.edited_at else "created")
    if not event:
        raise ValueError("NEWS_INBOX_PAYLOAD_INVALID")
    payload = {**event[1], "_reader_version": {
        "run_id": v["run_id"], "finished_at": v["finished_at"].isoformat(),
        "content_hash": v["content_hash"], "connector": v["connector"],
    }}
    row = Inbox(platform=platform, event_key=event[0], payload=payload, processed=False)
    candidate = inbox_candidate(row, source)
    if candidate["url"] != v["url"] or candidate["text"] != v["body"]:
        raise ValueError("NEWS_INBOX_CONTENT_MISMATCH")
    return row


def active_reader(profile_record, activation, source_id):
    """Resolve a reader only from the pinned active plan, never the incoming row."""
    from news_poll_worker import _plan_for_activation

    plan = _plan_for_activation(profile_record, activation)
    if (type(activation.get("activation_revision")) is not int or activation["activation_revision"] < 1
            or source_id not in {entry["source_id"] for entry in plan["sources"]}):
        raise ValueError("NEWS_INBOX_NOT_ACTIVATED")
    profile = profile_record["config"]
    source = next(s for s in profile["sources"] if s["source_id"] == source_id)
    if (profile["profile"] != "news" or source["kind"] not in ("telegram", "max")
            or source.get("inbox_reader", {}).get("contract") != "news-ingest-v1"):
        raise ValueError("NEWS_INBOX_SOURCE_INVALID")
    return source


def version_poll_id(instance_id, source, row):
    """Same durable UUID for the storage lease, NEWS outcome and reconciliation."""
    from datetime import timezone
    from hashlib import sha256
    import json
    from news_inbox_capture import capture_bytes, capture_page

    fingerprint = sha256(capture_bytes(row, source)).hexdigest()
    stamp = datetime.fromisoformat(row.payload["_reader_version"]["finished_at"])
    _, page = capture_page(row, source, instance_id, stamp.astimezone(timezone.utc).isoformat(),
                           fingerprint, True)
    encoded = json.dumps(page, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return _page_uuid(sha256(encoded).hexdigest())


def _page_uuid(observation_hash):
    """UUIDv8 built from the same observation digest verified by Go inboxPage."""
    from uuid import UUID

    data = bytearray.fromhex(observation_hash[:32])
    data[6] = 0x80 | (data[6] & 15)
    data[8] = 0x80 | (data[8] & 63)
    return str(UUID(bytes=bytes(data)))


def commit_version(connection, *, version, profile_record, activation, activation_fence,
                   admission, raw_store, expected_cursor_revision, expected_poll_revision,
                   lease_poll_id=None):
    """Caller holds a storage lease. Keep the activation fenced through the DB commit."""
    from news_poll_worker import _same_activation, poll_lock_key
    from news_store import NewsStoreError
    from psycopg.pq import TransactionStatus
    from storage_admission import valid_durable_admission_receipt

    if connection.info.transaction_status != TransactionStatus.IDLE:
        raise ValueError("NEWS_INBOX_OUTER_TRANSACTION")
    profile = profile_record["config"]
    source = active_reader(profile_record, activation, version["source_id"])
    if not valid_durable_admission_receipt(admission, operation="new_collection",
                                           instance_id=profile["instance_id"], profile="news"):
        raise ValueError("NEWS_INBOX_ADMISSION_INVALID")
    row = verified_event(version, source)
    if lease_poll_id is not None and lease_poll_id != version_poll_id(profile["instance_id"], source, row):
        raise ValueError("NEWS_INBOX_LEASE_MISMATCH")
    with activation_fence() as current:
        if not _same_activation(activation, current):
            raise ValueError("NEWS_INBOX_PROFILE_CHANGED")
        with connection.transaction():
            key = poll_lock_key(profile["instance_id"], source["source_id"])
            if not connection.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (key,)
            ).fetchone()[0]:
                raise NewsStoreError("NEWS_INBOX_SOURCE_BUSY")
            return _journal_event(
                connection, row=row, source=source, finished_at=version["finished_at"],
                run_id=version["run_id"], profile=profile, activation_revision=current["activation_revision"],
                verified_text=True, profile_revision=current["profile_revision"],
                admission=admission, raw_store=raw_store, expected_cursor_revision=expected_cursor_revision,
                expected_poll_revision=expected_poll_revision, lease_poll_id=lease_poll_id,
            )


def _journal_event(connection, *, row, source, finished_at, run_id, profile,
                   activation_revision, profile_revision, admission, raw_store,
                   expected_cursor_revision, expected_poll_revision, verified_text=False,
                   lease_poll_id=None):
    from datetime import timezone
    from news_inbox_capture import commit_capture
    from news_store import commit_source_poll_outcome, NewsStoreError
    from source_polling import record_poll_outcome, source_poll_policy

    # One upstream run can yield multiple messages. Each import has its own
    # receipt; count distinct run IDs for upstream poll metrics.
    with connection.transaction():
        page, result = commit_capture(
            connection, profile=profile, source_id=source["source_id"], row=row,
            fetched_at=finished_at.astimezone(timezone.utc).isoformat(),
            raw_store=raw_store, expected_cursor_revision=expected_cursor_revision,
            verified_text=verified_text,
        )
        if lease_poll_id is not None and lease_poll_id != _page_uuid(page["observation_hash"]):
            raise NewsStoreError("NEWS_INBOX_LEASE_MISMATCH")
        poll_id = lease_poll_id or f"inbox:{run_id}:{page['observation_hash']}"
        if page["cursor_revision"] == expected_cursor_revision:
            found = connection.execute(
                "SELECT state_hash FROM editorial_news.source_poll_events "
                "WHERE instance_id=%s AND source_id=%s AND poll_id=%s AND outcome='success'",
                (profile["instance_id"], source["source_id"], poll_id),
            ).fetchone()
            if not found:
                raise NewsStoreError("NEWS_INBOX_JOURNAL_MISSING")
            return page, result, {"poll_id": poll_id, "state_hash": found[0], "replayed": True}
        state = record_poll_outcome(source_poll_policy(profile, source), {},
                                    outcome="success", now=finished_at.timestamp())
        state["storage_admission"] = admission
        poll = commit_source_poll_outcome(
            connection, profile=profile, source_id=source["source_id"], poll_id=poll_id,
            state=state, expected_revision=expected_poll_revision,
            activation_revision=activation_revision, profile_revision=profile_revision,
        )
        return page, result, poll
