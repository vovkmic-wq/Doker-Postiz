"""Read one source-backed news item for preview under the current profile revision."""

from hashlib import sha256
import json
import re

from max_postiz_agent.collectors import Item, detect_language
from news_filter import evaluate_news_candidate, input_language_diagnostic
from news_store import language_recheck_sql, NewsStoreError, _require_terms_receipt_identity
from source_observation import validate_source_observation


def preview_news_item(events, profile_record, revision, observation_id, *, expected_profile="news",
                      recheck_title=False, expected_source_id=None, auto_title_recheck=False):
    """Return a native input and reproducible provenance. This function only reads."""
    if not profile_record or profile_record["revision"] != revision:
        raise NewsStoreError("NEWS_PROFILE_REVISION_MISMATCH")
    profile = profile_record["config"]
    instance = profile["instance_id"]
    if expected_profile not in {"news", "finance"} or profile["profile"] != expected_profile:
        raise NewsStoreError("NEWS_PREVIEW_PROFILE_INVALID")
    if (type(recheck_title) is not bool or type(auto_title_recheck) is not bool
            or auto_title_recheck and not recheck_title):
        raise NewsStoreError("NEWS_PREVIEW_PROFILE_INVALID")
    if recheck_title:
        if (expected_profile != "news" or profile.get("pipeline", {}).get("translation") != "none"
                or profile.get("topics", {}).get("languages") != ["ru"]):
            raise NewsStoreError("NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED")
        # A pinned language-only refusal may be reconsidered once. Do not
        # change the intake verdict or supersede any other event member.
    recheck_condition, language_params = language_recheck_sql(profile)
    with events.cursor() as cursor:
        cursor.execute(
            "SELECT source_id, external_id, canonical_url, title, body, published_at, updated_at, "  # noqa: S608 - fixed SQL fragments, all values bound
            "event_id, received_at, extract(epoch FROM clock_timestamp()) "
            "FROM editorial_news.observations o WHERE instance_id=%s AND observation_id=%s "
            "AND CASE WHEN %s THEN " + recheck_condition + " ELSE gate_accepted END "
            "AND (%s::text IS NULL OR source_id=%s) "
            "AND gate_requested_use='summary' AND decision='new_event' "
            "AND NOT EXISTS (SELECT 1 FROM editorial_news.observations later "
            "WHERE later.instance_id=o.instance_id AND later.event_id=o.event_id "
            "AND later.decision IN ('possible_update','conflict_review') AND later.received_at>=o.received_at) "
            "AND NOT EXISTS (SELECT 1 FROM editorial_news.source_poll_events p "
            "WHERE p.instance_id=o.instance_id AND p.source_id=o.source_id AND p.created_at>=o.received_at "
            "AND p.error_code IN ('SOURCE_LICENSE_TERMS_CHANGED','SOURCE_LICENSE_URL_CHANGED'))",
            (instance, observation_id, recheck_title, *language_params, expected_source_id, expected_source_id),
        )
        row = cursor.fetchone()
        if not row:
            raise NewsStoreError("NEWS_PREVIEW_OBSERVATION_UNAVAILABLE")
        source_id, external_id, url, title, body, published, updated, event_id, received, now = row
        source = next((s for s in profile["sources"] if s["source_id"] == source_id), None)
        if not source or not source["rights"]["evidence_hashes"]:
            raise NewsStoreError("NEWS_PREVIEW_SOURCE_UNAVAILABLE")
        cursor.execute(
            "SELECT poll_id,state_hash,outcome FROM editorial_news.source_poll_events "
            "WHERE instance_id=%s AND source_id=%s AND created_at=%s LIMIT 2", (instance, source_id, received),
        )
        attempts = cursor.fetchall()
        if len(attempts) != 1 or attempts[0][2] != "success":
            raise NewsStoreError("NEWS_PREVIEW_POLL_AMBIGUOUS")
        poll_id, state_hash, _ = attempts[0]
        terms_format = source["rights"].get("license_terms_format")
        if terms_format == "mchs-regional-cc-by-v1" and not re.fullmatch(
                re.escape(source["rights"]["license_url"]) + r"/[0-9]+/?", url):
            raise NewsStoreError("NEWS_PREVIEW_PROVENANCE_CHANGED")
        if terms_format:
            cursor.execute(
                "SELECT raw_sha256, observation, raw_asset_id, raw_size_bytes, raw_asset_revision, raw_receipt_id "
                "FROM editorial_news.source_observations "
                "WHERE instance_id=%s AND source_id=%s AND created_at=%s ORDER BY observation_hash LIMIT 22",
                (instance, source_id, received),
            )
        else:
            cursor.execute(
                "SELECT raw_sha256, observation FROM editorial_news.source_observations "
                "WHERE instance_id=%s AND source_id=%s AND created_at=%s ORDER BY observation_hash LIMIT 22",
                (instance, source_id, received),
            )
        pages = cursor.fetchall()
    rights = source["rights"]
    hashes = {"sha256:" + h for h in rights["evidence_hashes"]}
    source_hashes = []
    source_verified = False
    terms_verified = not rights.get("license_url")
    terms_pages = 0
    terms_raw_sha256 = None
    if len(pages) > 20:
        raise NewsStoreError("NEWS_PREVIEW_RAW_AMBIGUOUS")
    for digest, page, *receipt_fields in pages:
        validate_source_observation(page)
        stored = page["rights"]
        if (page["completeness"] != "complete" or page["raw_hash"] != "sha256:" + digest
                or stored["status"] != "verified" or stored["basis"] != rights["basis"]
                or stored.get("license_url") != rights.get("license_url")
                or set(stored["evidence_hashes"]) != hashes):
            raise NewsStoreError("NEWS_PREVIEW_PROVENANCE_CHANGED")
        if page["url"] == rights.get("license_url"):
            if terms_format is None:
                terms_verified = digest == rights["license_terms_sha256"]
            else:
                terms_pages += 1
                try:
                    asset_id, size, asset_revision, receipt_id = receipt_fields
                    _require_terms_receipt_identity({
                        "asset_id": asset_id, "size_bytes": size, "revision": asset_revision, "receipt_id": receipt_id,
                    })
                except ValueError:
                    raise NewsStoreError("NEWS_PREVIEW_RAW_UNAVAILABLE") from None
                terms_raw_sha256 = digest
                terms_verified = terms_pages == 1 and page.get("license_terms") == {
                    "format": terms_format, "sha256": rights["license_terms_sha256"],
                }
        else:
            source_hashes.append(digest)
            source_verified = source_verified or page["url"] == source["url"]
    if not source_verified or not terms_verified:
        raise NewsStoreError("NEWS_PREVIEW_RAW_UNAVAILABLE")
    diagnosis = None
    language = source["collector"]["language_hint"]
    if profile.get("pipeline", {}).get("translation") == "none":
        # The pinned RSS collector copies language_hint from the feed itself;
        # use the actual candidate text to derive a per-item signal instead.
        language = detect_language(title + " " + body)
    elif language == "auto":
        language = detect_language(body)
    if profile.get("pipeline", {}).get("translation") == "none":
        from news_ru_language import validate_russian_material

        if profile.get("profile") != "news" or profile.get("topics", {}).get("languages") != ["ru"]:
            raise NewsStoreError("NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED")
        # Сохраняем исходную оценку даже при диагностическом режиме VM113.
        language_gate = validate_russian_material(title, body, language, allow_uncertain_title=recheck_title,
                                                  strict_uncertain_title=auto_title_recheck)
        if input_language_diagnostic(profile) and language_gate.get("reason_code") != "NEWS_RU_LANGUAGE_TEXT_INVALID":
            diagnosis = {"parser_signal": language, "check": language_gate}
        elif not language_gate["accepted"]:
            raise NewsStoreError(str(language_gate["reason_code"]))
        language = "ru"
    candidate = dict(source_id=source_id, title=title, text=body, language=language,
                     published_at=published, updated_at=updated, requested_use="summary")
    gate = evaluate_news_candidate(profile, candidate, now=float(now))
    if not gate["accepted"] or float(now) - published > profile["freshness"]["max_publish_age_seconds"]:
        raise NewsStoreError("NEWS_PREVIEW_CURRENT_GATE_REJECTED")
    evidence = dict(instance_id=instance, profile_revision=revision, source_id=source_id,
                    observation_id=observation_id, event_id=event_id, source_url=url,
                    poll_id=poll_id, poll_state_sha256=state_hash,
                    raw_sha256=source_hashes, rights_hashes=sorted(hashes),
                    body_sha256=sha256(body.encode()).hexdigest(), title_sha256=sha256(title.encode()).hexdigest(),
                    license_terms_sha256=rights.get("license_terms_sha256"), requested_use="summary")
    if diagnosis is not None:
        evidence["input_language_diagnostic"] = diagnosis
        if recheck_title:
            evidence["recheck"] = "news-ru-language-diagnostic-v1"
    elif recheck_title:
        evidence["recheck"] = ("news-ru-title-uncertain-auto-v1" if auto_title_recheck
                               else "news-ru-title-uncertain-v1")
    if terms_format is not None:
        evidence.update(license_terms_format=terms_format, license_terms_raw_sha256=terms_raw_sha256)
    fingerprint = sha256(json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return Item(external_id, title, body, url, published, language), dict(evidence, evidence_sha256=fingerprint)
