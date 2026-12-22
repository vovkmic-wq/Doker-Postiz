"""Execute one authorized NEWS source poll using the pinned 0.15.28 collector.

The worker is one-shot and never prepares, approves, schedules or publishes
content. A scheduler may invoke it only after it reads the durable owner
activation. Source, cursor and poll outcome remain scoped to one instance.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from legacy_collector_adapter import commit_legacy_poll_batch, compile_collector_source
from news_poll_snapshot import load_source_poll_snapshot
from news_store import NewsStoreError, commit_source_poll_outcome
from profile_activation import compile_source_activation
from rss_update_metadata import MCHS_FEEDS, attach_rss_updated_at
from source_observation import (
    TERMS_47NEWS_FORMAT, TERMS_47NEWS_URL, RawCaptureHTTP,
    TERMS_VOLHOV_FORMAT, TERMS_VOLHOV_URL, canonical_volhov_terms,
    TERMS_MCHS_FORMAT, TERMS_MCHS_URLS, canonical_mchs_terms,
    build_source_observation, canonical_47news_terms,
)
from news_source_recovery import parked, recover_article, schedule_recheck
from source_polling import poll_due, record_poll_outcome, source_poll_policy
from storage_admission import SnapshotAdmissionLockError, snapshot_admission_lock


def load_poll_authorization(connection, instance_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read one exact current profile revision and its durable activation state."""
    from registry import get_current_profile, get_source_polling_activation

    profile = get_current_profile(connection, instance_id)
    activation = get_source_polling_activation(connection, instance_id)
    if profile is None or activation is None:
        raise NewsStoreError("POLL_INSTANCE_UNKNOWN")
    return profile, activation


def _plan_for_activation(profile_record: dict[str, Any], activation: dict[str, Any]) -> dict[str, Any]:
    profile, revision = profile_record.get("config"), profile_record.get("revision")
    if not isinstance(profile, dict) or activation.get("state") != "polling":
        raise NewsStoreError("POLL_ACTIVATION_INACTIVE")
    if activation.get("profile_revision") != revision:
        raise NewsStoreError("POLL_PROFILE_REVISION_STALE")
    try:
        plan = compile_source_activation(
            profile,
            profile_revision=revision,
            expected_profile_revision=revision,
            command_id=activation["command_id"],
            actor=activation["actor"],
            state="polling",
            source_ids=activation["source_ids"],
        )
    except (KeyError, TypeError, ValueError):
        raise NewsStoreError("POLL_ACTIVATION_INVALID") from None
    if plan["plan_sha256"] != activation.get("plan_sha256"):
        raise NewsStoreError("POLL_ACTIVATION_HASH_MISMATCH")
    return plan


def _same_activation(left: dict[str, Any], right: dict[str, Any]) -> bool:
    fields = ("activation_revision", "profile_revision", "state", "source_ids", "plan_sha256",
              "command_id", "actor")
    return all(left.get(field) == right.get(field) for field in fields)


def poll_lock_key(instance_id: str, source_id: str) -> str:
    return f"editorial_news:worker:{instance_id}:{source_id}"


def _poll_lock(connection, *, instance_id: str, source_id: str, acquire: bool) -> bool:
    action = "pg_try_advisory_lock" if acquire else "pg_advisory_unlock"
    key = poll_lock_key(instance_id, source_id)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {action}(hashtextextended(%s, 0))", (key,))
        row = cursor.fetchone()
    return bool(row and row[0])


def _utc_iso(now: float) -> str:
    if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
        raise NewsStoreError("POLL_CLOCK_INVALID")
    try:
        return datetime.fromtimestamp(now, tz=UTC).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        raise NewsStoreError("POLL_CLOCK_INVALID") from None


def _safe_error(exc: Exception) -> tuple[str, str | None]:
    candidate = getattr(exc, "code", None)
    if not isinstance(candidate, str):
        candidate = str(exc)
    code = candidate if re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", candidate) else "COLLECTOR_FAILED"
    retry_after = getattr(exc, "retry_after", None)
    return code, retry_after if isinstance(retry_after, str) else None


def _cursor_marker(cursor: Any) -> str | None:
    if cursor is None:
        return None
    try:
        marker = json.dumps(cursor, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, OverflowError):
        raise NewsStoreError("POLL_CURSOR_INVALID") from None
    if len(marker) > 2048:
        raise NewsStoreError("POLL_CURSOR_INVALID")
    return marker


def _failure_state(policy, previous, *, now: float, error_code: str, retry_after: str | None):
    try:
        return record_poll_outcome(policy, previous, outcome="failure", now=now,
                                   error_code=error_code, retry_after=retry_after)
    except (KeyError, TypeError, ValueError):
        raise NewsStoreError("POLL_FAILURE_STATE_INVALID") from None


def _source_observation(*, profile, source, capture, cursor, now: float,
                        completeness: str) -> dict[str, Any]:
    receipt = capture.get("receipt") if isinstance(capture, dict) else None
    if (not isinstance(receipt, dict) or not isinstance(receipt.get("sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", receipt["sha256"])):
        raise NewsStoreError("POLL_RAW_RECEIPT_MISSING")
    parser = "max-postiz-agent-0.15.28.collect_web-v1"
    if source["kind"] == "html" and source["collector"].get("extraction_profile") in (
            "telegram_public_v1", "max_public_v1"):
        parser = "max-postiz-agent-0.15.28." + source["collector"]["extraction_profile"]
    if (source["kind"] == "rss" and source["collector"]["full_text"] is True
            and source["url"] in MCHS_FEEDS and capture["final_url"] == source["url"]):
        parser += "+mchs-v1"
    if source["kind"] == "html" and capture.get("css_rule"):
        parser += "+" + capture["css_rule"]
    return build_source_observation(
        instance_id=profile["instance_id"],
        source_id=source["source_id"],
        cursor=_cursor_marker(cursor),
        url=capture["final_url"],
        fetched_at=_utc_iso(now),
        raw_sha256=receipt["sha256"],
        parser_version=parser,
        rights=source["rights"],
        completeness=completeness,
        license_terms=capture.get("license_terms"),
    )


def _raw_observation_pages(*, profile, source, captures, cursor, now: float,
                           completeness: str) -> list[dict[str, Any]]:
    return [{
        "observation": _source_observation(
            profile=profile, source=source, capture=capture, cursor=cursor,
            now=now, completeness=completeness,
        ),
        "receipt": capture["receipt"],
    } for capture in captures]


def _registered_urls_only(captures: list[dict[str, Any]]) -> None:
    """Reject any response reached after an unregistered source URL redirect."""
    if any(capture.get("requested_url") != capture.get("final_url") for capture in captures):
        raise NewsStoreError("SOURCE_URL_CHANGED")


def _commit_failure(connection, *, profile, source, raw_pages, snapshot, policy,
                    poll_id: str, now: float, error_code: str, retry_after: str | None,
                    poll_lag_seconds: int, activation_revision: int, profile_revision: str,
                    failure_type: str | None = None,
                    admission_receipt: dict[str, Any] | None = None):
    state = _failure_state(policy, snapshot["poll_state"], now=now,
                           error_code=error_code, retry_after=retry_after)
    if profile["profile"] == "news" and source["kind"] in {"html", "rss"}:
        state = schedule_recheck(state, snapshot["poll_state"])
    if admission_receipt is not None:
        state["storage_admission"] = admission_receipt
    # A failed parse retains its raw receipt/history but does not increment the
    # source cursor revision. The next poll must re-read the same page.
    result = commit_source_poll_outcome(
        connection, profile=profile, source_id=source["source_id"], poll_id=poll_id,
        state=state, expected_revision=snapshot["poll_revision"],
        activation_revision=activation_revision, profile_revision=profile_revision,
        raw_pages=raw_pages,
    )
    outcome = {"status": "failed", "source_id": source["source_id"],
               "error_code": error_code, "poll_id": poll_id,
               "next_poll_at": state["next_poll_at"], "committed": True,
               "revision": result["revision"],
               "cursor_revision": snapshot["cursor_revision"],
               "poll_lag_seconds": poll_lag_seconds}
    if isinstance(failure_type, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", failure_type):
        outcome["failure_type"] = failure_type
    return outcome


def _default_collector():
    import importlib.metadata
    import max_postiz_agent
    from max_postiz_agent.collectors import collect_web

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise NewsStoreError("PINNED_COLLECTOR_VERSION_MISMATCH")
    return collect_web


def poll_activated_source(
    *,
    profile_record: dict[str, Any],
    activation: dict[str, Any],
    source_id: str,
    activation_reader: Callable[[], dict[str, Any]],
    poll_lease_begin: Callable[..., dict[str, Any]] | None = None,
    poll_admission_request: Callable[..., dict[str, Any]] | None = None,
    connection,
    http,
    raw_store,
    root: Path,
    activation_fence: Callable[[], Any] | None = None,
    collector: Callable[..., tuple[list[Any], Any]] | None = None,
    now: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Fetch, parse and durably record one source poll, with no publish side effects."""
    plan = _plan_for_activation(profile_record, activation)
    activation_revision = activation.get("activation_revision")
    profile_revision = activation.get("profile_revision")
    if (type(activation_revision) is not int or activation_revision < 1
            or not isinstance(profile_revision, str)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", profile_revision)):
        raise NewsStoreError("POLL_ACTIVATION_INVALID")
    if source_id not in {source["source_id"] for source in plan["sources"]}:
        raise NewsStoreError("POLL_SOURCE_NOT_ACTIVATED")
    profile = profile_record["config"]
    source = next(row for row in profile["sources"] if row["source_id"] == source_id)
    if source["kind"] in {"telegram", "max"}:
        raise NewsStoreError("POLL_INBOX_REQUIRES_DEDICATED_IMPORTER")
    policy = source_poll_policy(profile, source)
    if not callable(activation_fence):
        raise NewsStoreError("POLL_COMMIT_FENCE_REQUIRED")
    if not callable(poll_lease_begin):
        raise NewsStoreError("POLL_DURABLE_LEASE_REQUIRED")
    if not _poll_lock(connection, instance_id=profile["instance_id"], source_id=source_id, acquire=True):
        return {"status": "busy", "source_id": source_id}

    capture_http = RawCaptureHTTP(http, raw_store)
    try:
        snapshot = load_source_poll_snapshot(connection, profile=profile, source_id=source_id)
        checked_at = now()
        try:
            due = poll_due(snapshot["poll_state"], now=checked_at)
        except (TypeError, ValueError):
            raise NewsStoreError("POLL_STATE_INVALID") from None
        if not due["due"]:
            return {"status": "not_due", "source_id": source_id,
                    "next_poll_at": due["next_poll_at"], "delay_seconds": due["delay_seconds"],
                    "poll_lag_seconds": due["lag_seconds"]}

        # A retry after a lost issuer/lease response must address the same
        # durable request. A successful poll advances poll_revision, producing
        # a new key for the next due cycle.
        poll_key = ":".join((profile["instance_id"], source_id,
                              str(activation_revision), profile_revision,
                              str(snapshot["poll_revision"]),
                              str(snapshot["cursor_revision"])))
        poll_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "max-postiz-news-poll:" + poll_key))

        active = activation_reader()
        if not _same_activation(activation, active):
            return {"status": "activation_changed", "source_id": source_id,
                    "poll_lag_seconds": due["lag_seconds"]}
        if not callable(poll_admission_request):
            return {"status": "storage_blocked", "source_id": source_id,
                    "error_code": "POLL_ADMISSION_ISSUER_UNAVAILABLE",
                    "poll_lag_seconds": due["lag_seconds"]}
        def request_and_begin_lease():
            """Keep the shared snapshot lock until the durable poll claim commits."""
            try:
                assertion = poll_admission_request(
                    request_id=poll_id, poll_id=poll_id, source_id=source_id,
                    activation=activation,
                )
            except Exception:
                # The issuer may have committed before its response was lost. Keep
                # this deterministic request key; the next cycle performs strict
                # same-ID readback and cannot fetch without a confirmed lease.
                return {"status": "storage_admission_unknown", "source_id": source_id,
                        "error_code": "POLL_ADMISSION_ISSUER_UNKNOWN",
                        "poll_lag_seconds": due["lag_seconds"]}
            if not isinstance(assertion, dict) or assertion.get("status") != "issued":
                status = assertion.get("status") if isinstance(assertion, dict) else None
                if status == "lease_unknown":
                    reason_code = assertion.get("reason_code")
                    error_code = (reason_code if isinstance(reason_code, str)
                                  and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", reason_code)
                                  else "POLL_ADMISSION_LEASE_UNKNOWN")
                    return {"status": "lease_unknown", "source_id": source_id,
                            "error_code": error_code, "poll_id": poll_id,
                            "poll_lag_seconds": due["lag_seconds"]}
                return {"status": "storage_blocked", "source_id": source_id,
                        "error_code": status if isinstance(status, str)
                        else "POLL_ADMISSION_ASSERTION_INVALID",
                        "poll_lag_seconds": due["lag_seconds"]}
            assertion_id = assertion.get("assertion_id")
            try:
                uuid.UUID(assertion_id)
            except (TypeError, ValueError, AttributeError):
                return {"status": "storage_admission_unknown", "source_id": source_id,
                        "error_code": "POLL_ADMISSION_ASSERTION_UNKNOWN",
                        "poll_lag_seconds": due["lag_seconds"]}
            try:
                lease = poll_lease_begin(
                    instance_id=profile["instance_id"], activation=activation,
                    source_id=source_id, poll_id=poll_id, assertion_id=assertion_id,
                )
            except Exception:
                return {"status": "lease_unknown", "source_id": source_id,
                        "error_code": "POLL_LEASE_RESULT_UNKNOWN", "poll_id": poll_id,
                        "poll_lag_seconds": due["lag_seconds"]}
            return assertion, lease

        try:
            with snapshot_admission_lock():
                admission_result = request_and_begin_lease()
        except SnapshotAdmissionLockError as exc:
            return {"status": "storage_blocked", "source_id": source_id,
                    "error_code": exc.code, "poll_lag_seconds": due["lag_seconds"]}
        if isinstance(admission_result, dict):
            return admission_result
        assertion, lease = admission_result

        def with_admission_warning(result: dict[str, Any]) -> dict[str, Any]:
            if assertion.get("admission_state") == "warning":
                result["storage_admission"] = {
                    "state": "warning", "reason_code": assertion.get("reason_code"),
                }
            return result

        if lease.get("status") != "leased":
            lease_status = lease.get("status", "lease_rejected")
            return with_admission_warning({"status": lease_status,
                                           "error_code": lease.get("error_code"),
                                           "source_id": source_id,
                                           "poll_id": lease.get("poll_id") or poll_id,
                                           "poll_lag_seconds": due["lag_seconds"]})

        durable_admission = lease.get("admission_receipt")
        from storage_admission import valid_durable_admission_receipt

        if not valid_durable_admission_receipt(
                durable_admission, operation="new_collection",
                instance_id=profile["instance_id"], profile="news"):
            # The DB lease is durable, but its exact receipt could not be read
            # back. Keep the lease unresolved and do not fetch or advance state.
            return {"status": "lease_unknown", "source_id": source_id,
                    "error_code": "POLL_ADMISSION_RECEIPT_READBACK_INVALID",
                    "poll_id": poll_id, "poll_lag_seconds": due["lag_seconds"]}

        def with_admission_warning(result: dict[str, Any]) -> dict[str, Any]:
            if durable_admission["state"] == "warning":
                result["storage_admission"] = {
                    "state": "warning", "reason_code": durable_admission["reason_code"],
                }
            return result

        def complete(outcome: str, result: dict[str, Any]) -> dict[str, Any]:
            return {**with_admission_warning(result),
                    "_lease_outcome": outcome, "_lease_poll_id": poll_id}

        feed_response_start = 0
        feed_started = False
        not_modified = False
        try:
            parse = collector or _default_collector()
            rights = source["rights"]
            license_url = rights.get("license_url")
            if license_url:
                expected_terms = rights.get("license_terms_sha256")
                if (not isinstance(expected_terms, str)
                        or not re.fullmatch(r"[a-f0-9]{64}", expected_terms)):
                    raise NewsStoreError("SOURCE_LICENSE_PIN_INVALID")
                status, terms, _headers, final_url = capture_http.get(license_url)
                if status != 200:
                    raise NewsStoreError("SOURCE_LICENSE_TERMS_UNAVAILABLE")
                if final_url != license_url:
                    raise NewsStoreError("SOURCE_LICENSE_URL_CHANGED")
                terms_format = rights.get("license_terms_format")
                if terms_format is not None:
                    if (terms_format, license_url) == (TERMS_47NEWS_FORMAT, TERMS_47NEWS_URL):
                        license_bytes = canonical_47news_terms(terms)
                    elif (terms_format, license_url) == (TERMS_VOLHOV_FORMAT, TERMS_VOLHOV_URL):
                        license_bytes = canonical_volhov_terms(terms)
                    elif (terms_format == TERMS_MCHS_FORMAT and license_url in TERMS_MCHS_URLS
                          and source["url"] == license_url + "/rss"):
                        license_bytes = canonical_mchs_terms(terms)
                    else:
                        raise NewsStoreError("SOURCE_LICENSE_PIN_INVALID")
                else:
                    license_bytes = terms
                observed_terms = hashlib.sha256(license_bytes).hexdigest()
                if observed_terms != expected_terms:
                    raise NewsStoreError("SOURCE_LICENSE_TERMS_CHANGED")
                if terms_format is not None:
                    capture_http.last_capture["license_terms"] = {"format": terms_format, "sha256": observed_terms}
            # A license GET has its own receipt. It cannot stand in for a response from the feed.
            license_pages = len(capture_http.captures)
            feed_response_start = len(capture_http.responses)
            feed_started = True
            compiled = compile_collector_source(source)
            regional_rss = (profile["profile"] == "news" and source["kind"] == "rss"
                            and profile["pipeline"].get("translation") == "none"
                            and profile["topics"]["languages"] == ["ru"])
            excluded_sections = []
            options = {"excluded_sections": excluded_sections} if regional_rss and collector is None else {}
            recovering = (profile["profile"] == "news" and source["kind"] in {"html", "rss"}
                          and parked(snapshot["poll_state"]))
            try:
                if compiled.get("extraction_profile") in ("telegram_public_v1", "max_public_v1"):
                    from news_public_channel import collect_public_channel

                    if profile["profile"] != "news":
                        raise ValueError("PREVIEW_SCOPE_INVALID")
                    items, next_cursor = collect_public_channel(
                        source, capture_http, cursor=snapshot["cursor"], now=now()
                    )
                else:
                    items, next_cursor = parse(
                        compiled, {} if recovering else snapshot["cursor"] or {}, capture_http, root, **options
                    )
            except Exception as exc:
                if (getattr(exc, "code", None) != "ARTICLE_SELECTOR_NO_MATCH"
                        or profile["profile"] != "news" or source["kind"] != "html"
                        or source["rights"]["status"] != "verified"
                        or len(capture_http.captures) != license_pages + 1):
                    raise
                items = [recover_article(compiled, capture_http.last_capture)]
                next_cursor = {}
            if recovering and not items:
                raise ValueError("PARKED_SOURCE_NO_VALID_ITEM")
            capture = capture_http.last_capture
            if compiled.get("extraction_profile") == "max_public_v1" and items:
                # A trailing 404 clears last_capture. Each returned post must
                # still have its own detail receipt in this poll, after terms.
                pages = capture_http.captures[license_pages:]
                details = {page["final_url"]: page for page in pages[1:]}
                if any(item.url not in details for item in items):
                    raise NewsStoreError("POLL_RAW_CAPTURE_MISSING")
                capture = details[items[-1].url]
            _registered_urls_only(capture_http.responses[feed_response_start:])
            if len(capture_http.captures) == license_pages:
                # A 304 response has no body or new raw asset; other empty reads
                # are not accepted as success without the collector's 304 marker.
                if capture_http.last_status == 304:
                    not_modified = True
                else:
                    raise NewsStoreError("POLL_RAW_CAPTURE_MISSING")
            else:
                if source["kind"] == "rss" and capture is not None:
                    for page_capture in capture_http.captures[license_pages:]:
                        attach_rss_updated_at(items, page_capture, full_text=source["collector"]["full_text"])
                from legacy_collector_adapter import candidates_from_legacy_items, partition_rss_items
                items_seen = len(items) if isinstance(items, list) else 0
                rejected = {}
                if regional_rss:
                    items, rejected = partition_rss_items(source_id, items)
                    if excluded_sections:
                        # Сохраняем исходную нумерацию и для последующих ошибок записи в БД.
                        items_seen += len(excluded_sections)
                        excluded = set(excluded_sections)
                        positions = [i for i in range(1, items_seen + 1) if i not in excluded]
                        rejected = {key: [positions[i - 1] for i in group]
                                    for key, group in rejected.items()}
                        rejected["SOURCE_ARTICLE_URL_OUTSIDE_POLICY"] = excluded_sections
                else:
                    candidates_from_legacy_items(source_id, items)
        except Exception as exc:
            code, retry_after = _safe_error(exc)
            captures = capture_http.captures
            if feed_started and any(
                    response.get("requested_url") != response.get("final_url")
                    for response in capture_http.responses[feed_response_start:]):
                code, retry_after = "SOURCE_URL_CHANGED", None
            with activation_fence() as current:
                if not _same_activation(activation, current):
                    return complete("aborted", {"status": "activation_changed", "source_id": source_id,
                            "raw_receipts_retained": len(captures),
                            "poll_lag_seconds": due["lag_seconds"]})
                raw_pages = _raw_observation_pages(
                    profile=profile, source=source, captures=captures,
                    cursor=snapshot["cursor"], now=now(), completeness="unknown",
                )
                result = _commit_failure(
                    connection, profile=profile, source=source, raw_pages=raw_pages,
                    snapshot=snapshot, policy=policy, poll_id=poll_id, now=now(),
                    error_code=code, retry_after=retry_after,
                    poll_lag_seconds=due["lag_seconds"],
                    failure_type=type(exc).__name__ if code == "COLLECTOR_FAILED" else None,
                    activation_revision=activation_revision,
                    profile_revision=profile_revision,
                    admission_receipt=durable_admission,
                )
                return complete("failure", result)

        if not_modified:
            with activation_fence() as current:
                if not _same_activation(activation, current):
                    return complete("aborted", {"status": "activation_changed", "source_id": source_id,
                            "poll_lag_seconds": due["lag_seconds"]})
                state = record_poll_outcome(policy, snapshot["poll_state"],
                                            outcome="not_modified", now=now())
                if durable_admission is not None:
                    state["storage_admission"] = durable_admission
                result = commit_source_poll_outcome(
                    connection, profile=profile, source_id=source_id, poll_id=poll_id,
                    state=state, expected_revision=snapshot["poll_revision"],
                    activation_revision=activation_revision,
                    profile_revision=profile_revision,
                    raw_pages=_raw_observation_pages(profile=profile, source=source,
                        captures=capture_http.captures, cursor=snapshot["cursor"],
                        now=state["last_attempt_at"], completeness="complete"),
                )
                return complete("not_modified", {"status": "not_modified", "source_id": source_id,
                        "poll_id": poll_id, "revision": result["revision"],
                        "poll_lag_seconds": due["lag_seconds"]})

        if capture is None:
            raise NewsStoreError("POLL_RAW_CAPTURE_MISSING")
        with activation_fence() as current:
            if not _same_activation(activation, current):
                return complete("aborted", {"status": "activation_changed", "source_id": source_id,
                        "raw_receipts_retained": len(capture_http.captures),
                        "poll_lag_seconds": due["lag_seconds"]})
            completed_at = now()
            state = record_poll_outcome(policy, snapshot["poll_state"], outcome="success", now=completed_at)
            if durable_admission is not None:
                state["storage_admission"] = durable_admission
            raw_pages = _raw_observation_pages(
                profile=profile, source=source, captures=capture_http.captures,
                cursor=snapshot["cursor"], now=completed_at, completeness="complete",
            )
            observation = raw_pages[-1]["observation"]
            receipt = raw_pages[-1]["receipt"]
            if rejected:
                state["item_rejected"] = rejected
            result = commit_legacy_poll_batch(
                connection, source_id=source_id, items=items, profile=profile,
                source_observation=observation, raw_receipt=receipt,
                next_cursor=next_cursor, expected_cursor_revision=snapshot["cursor_revision"],
                poll_id=poll_id, poll_state=state,
                expected_poll_revision=snapshot["poll_revision"], raw_pages=raw_pages,
                activation_revision=activation_revision,
                profile_revision=profile_revision,
            )
            rejected = result.get("item_rejected", rejected)
            return complete("success", {"status": "success", "source_id": source_id, "poll_id": poll_id,
                    "items_seen": items_seen, **({"item_rejected": rejected} if rejected else {}), "candidates": len(result["candidates"]),
                    "cursor_revision": result["page"]["cursor_revision"],
                    "poll_revision": result["poll"]["revision"],
                    "poll_lag_seconds": due["lag_seconds"]})
    finally:
        if not _poll_lock(connection, instance_id=profile["instance_id"],
                          source_id=source_id, acquire=False):
            raise NewsStoreError("POLL_LOCK_RELEASE_FAILED")
