"""Сводка NEWS по штатным таблицам. Не выдаёт разрешений на сбор или публикацию."""

from collections import Counter
from urllib.parse import urlsplit

from source_polling import source_poll_policy


def read_poll_metrics(connection, instance_id, activation_revision, profile_revision):
    """За один снимок БД получить опросы текущей активации и историю экземпляра."""
    with connection.cursor() as cursor:
        cursor.execute("""
            WITH last_poll AS (
                SELECT DISTINCT ON (source_id) source_id, state, outcome,
                       max(outcome_at) FILTER (WHERE outcome IN ('success','not_modified'))
                           OVER (PARTITION BY source_id) AS success_at
                FROM editorial_news.source_poll_events
                WHERE instance_id = %s AND activation_revision = %s AND profile_revision = %s
                ORDER BY source_id, state_revision DESC
            ), articles AS (
                SELECT source_id, count(*) AS received, max(published_at) AS latest,
                       count(*) FILTER (WHERE received_at >= now() - interval '1 hour') AS hour_count,
                       count(*) FILTER (WHERE received_at >= now() - interval '1 day') AS day_count
                FROM editorial_news.observations WHERE instance_id = %s GROUP BY source_id
            )
            SELECT source_id, outcome, success_at, state->>'last_error_code',
                   (state->>'consecutive_failures')::int, (state->>'next_poll_at')::float8,
                   coalesce(received,0), latest, coalesce(hour_count,0), coalesce(day_count,0), coalesce((state->>'backoff_seconds')::int,0)
            FROM last_poll FULL JOIN articles USING (source_id)
        """, (instance_id, activation_revision, profile_revision, instance_id))
        keys = ("outcome", "last_success_at", "error", "consecutive_failures", "next_poll_at",
                "received", "last_publication_at", "received_hour", "received_day", "backoff_seconds")
        return {key: dict(zip(keys, row, strict=True)) for key, *row in cursor.fetchall()}


def runtime_rows(connection, profile_record, activation, *, excluded, now):
    """Вызывать после штатной авторизации экземпляра и проверки его активации."""
    profile = profile_record["config"]
    instance = profile["instance_id"]
    if (activation["instance_id"] != instance or activation["profile_revision"] != profile_record["revision"]
            or profile["profile"] != "news"):
        raise ValueError("NEWS_CATALOG_SCOPE_MISMATCH")
    metrics = read_poll_metrics(connection, instance, activation["activation_revision"], profile_record["revision"])
    active = set(activation["source_ids"])
    rows = []
    for source in profile["sources"]:
        sid = source["source_id"]
        stats = metrics.get(sid, {})
        interval = source_poll_policy(profile, source)["min_interval_seconds"]
        rights = source["rights"]
        if activation["state"] != "polling" or activation.get("pause_pending") or sid not in active:
            state, reason = "disabled", "POLL_INACTIVE"
        elif stats.get("outcome") == "failure":
            from news_source_recovery import parked

            blocked = parked({"last_outcome": "failure", "last_error_code": stats["error"],
                              "backoff_seconds": stats.get("backoff_seconds", 0),
                              "consecutive_failures": stats.get("consecutive_failures", 0)})
            state, reason = ("parked" if blocked else "limited"), stats["error"] or "POLL_FAILED"
        elif stats.get("last_success_at") is None:
            state, reason = "candidate", "NO_SUCCESS_IN_ACTIVATION"
        elif now > stats["next_poll_at"] + interval:
            state, reason = "limited", "POLL_OVERDUE"
        elif sid in excluded or rights["status"] != "verified" or "summary" not in rights["allowed_uses"]:
            state, reason = "collect_only", "PREPARATION_EXCLUDED" if sid in excluded else "SUMMARY_NOT_VERIFIED"
        else:
            state, reason = "active", None
        rows.append(dict(source_id=sid, kind=source["kind"], url=source["url"], status=state,
                         reason=reason, interval_seconds=interval, allowed_uses=rights["allowed_uses"],
                         rights_status=rights["status"], terms=rights.get("license_url"), **stats))
    return rows


def catalog_report(candidates, runtime, *, relay_urls=None):
    """Сопоставить строго по площадке и адресу. Ссылки-доказательства не считаются маршрутами."""
    fields = {"rss": "rss", "website": "html", "forum": "forum", "telegram": "telegram",
              "max": "max", "vk": "vk", "alternate_vk": "vk", "alternate_max": "max"}
    runtime_index = {(r["kind"], r["url"]): r for r in runtime}
    if len(runtime_index) != len(runtime):
        raise ValueError("NEWS_CATALOG_AMBIGUOUS_RUNTIME")
    hosts = {urlsplit(u).hostname for u in relay_urls or ()}
    rows, matched = [], set()
    for candidate in candidates:
        routes, primary = [], None
        for endpoint in candidate["endpoints"]:
            field, url = endpoint["field"], endpoint["url"]
            if field == "primary_url":
                primary = url
            if field not in fields:
                continue
            key = fields[field], url
            if key in runtime_index:
                if key in matched:
                    raise ValueError("NEWS_CATALOG_AMBIGUOUS_OWNER")
                matched.add(key)
                routes.append(runtime_index[key])
                continue
            state, reason = "rights_pending", "TERMS_NOT_REVIEWED"
            if field in {"telegram", "max", "vk", "alternate_max", "alternate_vk"}:
                state, reason = "candidate", "READ_ACCESS_UNVERIFIED"
            elif urlsplit(url).scheme != "https":
                state, reason = "unavailable", "HTTPS_REQUIRED"
            elif field == "rss" and relay_urls is not None and url not in relay_urls:
                state = "unavailable"
                reason = "EXACT_PATH_NOT_ALLOWLISTED" if urlsplit(url).hostname in hosts else "HOST_NOT_ALLOWLISTED"
            routes.append(dict(kind=key[0], url=url, status=state, reason=reason, allowed_uses=[]))
        priority = ("active", "collect_only", "limited", "parked", "disabled", "rights_pending", "candidate", "unavailable")
        connected = [r for r in routes if "source_id" in r]
        best = min(connected or routes, key=lambda r: priority.index(r["status"]), default=None)
        rows.append(dict(candidate_id=candidate["candidate_id"], catalog_id=candidate["original_row_id"],
                         metadata=candidate["catalog_metadata"], primary_url=primary, routes=routes,
                         status=best["status"] if best else "candidate",
                         reason=best["reason"] if best else "NO_SUPPORTED_ROUTE"))
    return {"rows": rows, "by_status": dict(Counter(r["status"] for r in rows)),
            "outside_catalog": [v for k, v in runtime_index.items() if k not in matched]}
