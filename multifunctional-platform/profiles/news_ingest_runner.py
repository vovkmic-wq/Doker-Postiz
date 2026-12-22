"""One isolated news-ingest → NEWS pass. No messenger sessions or sender credentials."""

import json
import os
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from news_ingest_reader import (
    active_reader, commit_version, read_versions, verified_event, version_poll_id,
)
from news_poll_snapshot import load_source_poll_snapshot
from news_poll_worker import _poll_lock, load_poll_authorization
from news_store import NewsStoreError
from registry import begin_source_poll_lease, finish_source_poll_lease, source_polling_commit_fence
from storage_admission import snapshot_admission_lock


def import_source(*, upstream, news, control_connect, record, activation, source_id,
                  request, raw_store, limit=25):
    """Use a dedicated autocommit NEWS connection. Retry only committed readbacks."""
    profile = record["config"]
    instance = profile["instance_id"]
    source = active_reader(record, activation, source_id)
    scope = dict(instance_id=instance, source_id=source_id)
    if not news.autocommit or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("NEWS_INBOX_RUNTIME_INVALID")

    @contextmanager
    def fence():
        with control_connect() as db, source_polling_commit_fence(db, instance) as current:
            yield current

    if not _poll_lock(news, **scope, acquire=True):
        return {"status": "busy", "source_id": source_id}
    counts = dict(source_id=source_id, imported=0, eligible=0, replayed=0, invalid=0)
    try:
        # A previous commit may have lost its control-plane acknowledgement.
        # Reconcile the exact NEWS receipt before requesting another lease.
        with control_connect() as db:
            active = db.execute(
                "SELECT poll_id::text FROM editorial_control.source_poll_leases "
                "WHERE instance_id=%s AND source_id=%s AND state='active' LIMIT 2",
                (instance, source_id),
            ).fetchall()
            if active:
                from news_poll_reconciliation import reconcile_poll_lease

                if len(active) != 1:
                    raise NewsStoreError("NEWS_INBOX_LEASE_AMBIGUOUS")
                outcome = reconcile_poll_lease(
                    db, news, **scope, poll_id=active[0][0],
                    finish_connection_factory=control_connect,
                )
                return {**counts, "status": outcome["status"]}

        state = load_source_poll_snapshot(news, profile=profile, source_id=source_id)
        # Read inclusively. Several messages can share the last committed run.
        first = (state["cursor"] or {}).get("run_id", 0)
        for version, issue in read_versions(upstream, source, first):
            if issue:
                counts["invalid"] += 1
                counts["last_error"] = issue["error_code"]
                continue
            row = verified_event(version, source)
            uid = version_poll_id(instance, source, row)
            if news.execute(
                "SELECT 1 FROM editorial_news.source_poll_events "
                "WHERE instance_id=%s AND source_id=%s AND poll_id=%s AND outcome='success'",
                (instance, source_id, uid),
            ).fetchone():
                counts["replayed"] += 1
                continue
            with snapshot_admission_lock():
                assertion = request(**scope, activation=activation, request_id=uid, poll_id=uid)
                if assertion.get("status") != "issued":
                    return {**counts, "status": "storage_blocked"}
                with control_connect() as db:
                    lease = begin_source_poll_lease(
                        db, **scope, activation=activation, poll_id=uid,
                        assertion_id=assertion["assertion_id"],
                    )
            if lease.get("status") != "leased" or lease.get("poll_id") != uid:
                return {**counts, "status": "lease_unconfirmed"}
            page, result, poll = commit_version(
                news, version=version, profile_record=record, activation=activation,
                activation_fence=fence, admission=lease["admission_receipt"],
                raw_store=raw_store, expected_cursor_revision=state["cursor_revision"],
                expected_poll_revision=state["poll_revision"], lease_poll_id=uid,
            )
            if poll["poll_id"] != uid or poll.get("replayed"):
                raise NewsStoreError("NEWS_INBOX_POLL_MISMATCH")
            with control_connect() as db:
                closed = finish_source_poll_lease(db, instance_id=instance, poll_id=uid, outcome="success")
            if closed.get("status") != "committed":
                raise NewsStoreError("NEWS_INBOX_FINISH_UNCONFIRMED")
            state.update(cursor_revision=page["cursor_revision"], poll_revision=poll["revision"])
            counts["imported"] += 1
            counts["eligible"] += int(bool(result["eligible_for_preparation"]))
            if counts["imported"] >= limit:
                break
        return {**counts, "status": "partial" if counts["invalid"] else "ok"}
    finally:
        if not _poll_lock(news, **scope, acquire=False):
            raise NewsStoreError("NEWS_INBOX_UNLOCK_FAILED")


def main():
    """Invoked periodically in a separate process, independent of RSS."""
    import psycopg
    from artifact_raw_adapter import C05RawAssetAdapter
    from artifact_store import VolumeAssetStore
    from news_poll_admission_client import request_admission_assertion
    from news_poll_runner import _pinned_runtime, _read_secret, _validate_runtime

    _pinned_runtime()
    instance = os.environ["EDITORIAL_INSTANCE_ID"]
    _validate_runtime(instance, 30, 1)
    control = partial(psycopg.connect, _read_secret("EDITORIAL_CONTROL_DSN_FILE"))
    target = _read_secret("EDITORIAL_NEWS_DSN_FILE")
    reader = _read_secret("NEWS_INGEST_READ_DSN_FILE")
    request = partial(request_admission_assertion, os.environ["EDITORIAL_STORAGE_ADMISSION_ISSUER_URL"],
                      token_file=os.environ["EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE"])
    root = Path(os.environ["EDITORIAL_RAW_ASSET_ROOT"]).resolve(strict=True)
    store = C05RawAssetAdapter(VolumeAssetStore(root), principal={
        "subject": f"news-worker:{instance}", "write_scopes": ["source"], "read_scopes": ["source"],
    })
    with control() as db:
        record, activation = load_poll_authorization(db, instance)
    if activation["state"] != "polling":
        return 0
    channels = [r["source_id"] for r in record["config"]["sources"]
                if r["kind"] in ("telegram", "max") and r["source_id"] in activation["source_ids"]]
    if not channels:
        print('{"status":"no_active_readers"}')
        return 1
    failed = False
    for sid in channels:
        try:
            with psycopg.connect(reader) as upstream, psycopg.connect(target, autocommit=True) as news:
                upstream.execute("SET TRANSACTION READ ONLY")
                outcome = import_source(
                    upstream=upstream, news=news, control_connect=control, record=record,
                    activation=activation, source_id=sid, request=request, raw_store=store,
                )
        except Exception as exc:
            code = getattr(exc, "code", None)
            outcome = {"status": "error", "source_id": sid,
                       "code": code if isinstance(exc, NewsStoreError) else "NEWS_INBOX_IMPORT_FAILED"}
        print(json.dumps(outcome, sort_keys=True), flush=True)
        failed |= outcome["status"] not in ("ok", "busy", "reconciled", "already_reconciled")
    return int(failed)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        raise SystemExit("NEWS_INBOX_START_FAILED") from None
