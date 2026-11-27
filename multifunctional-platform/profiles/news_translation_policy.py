"""One-shot, review-only machine quality for licensed English NEWS material.

This module deliberately does not mutate Hub Drafts, approve records, or call a
publisher. The native 0.15.28 ``TRANSLATION_EDITOR_REVIEW`` check remains on the
Draft; this path stores a separate immutable machine-quality result.
"""

from __future__ import annotations

import base64
import hashlib
import json
from importlib.metadata import version
from typing import Any

from news_filter import evaluate_news_candidate


POLICY_CONTRACT = "news-translation-review-v1"
POLICY_MODE = "review_only"
EXPECTED_NATIVE_CHECK = "TRANSLATION_EDITOR_REVIEW"
MAX_EVIDENCE_BYTES = 2 * 1024 * 1024
READ_CHUNK_BYTES = 262_144
TERMINAL_STATES = {"passed_review_only", "rejected", "unknown"}


class NewsTranslationPolicyError(ValueError):
    """Stable error code for the NEWS translation review-only boundary."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_EVIDENCE_INVALID") from None


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def validate_news_translation_scope(profile: dict[str, Any], profile_revision: str,
                                    material: dict[str, Any], *, now: float) -> dict[str, Any]:
    """Require a paused/manual profile revision with explicit full-translation rights."""
    from validate_profiles import validate_profile

    try:
        validate_profile(profile)
    except Exception:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_PROFILE_INVALID") from None
    if (not (isinstance(profile_revision, str) and profile_revision
            or type(profile_revision) is int and profile_revision >= 1)
            or profile["profile"] != "news" or profile["state"] != "paused"
            or profile["approval"] != {"mode": "manual"}
            or profile["publication"]["targets"] != []
            or profile["pipeline"] != {"translation": "required", "independent_review": "required"}):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_PROFILE_NOT_REVIEW_ONLY")
    policy = profile["profile_options"].get("translation_policy")
    required = {"contract", "mode", "requested_use", "review_rubric", "reference_contract",
                "translation_model", "reviewer_model"}
    if (not isinstance(policy, dict) or set(policy) != required
            or policy.get("contract") != POLICY_CONTRACT or policy.get("mode") != POLICY_MODE
            or policy.get("requested_use") != "full_translation"):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_POLICY_INVALID")
    if version("max-postiz-agent") != "0.15.28":
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_AGENT_VERSION_MISMATCH")
    from max_postiz_agent.article_quality import AUTOMATIC_REVIEW_RUBRICS
    from max_postiz_agent.article_links import REFERENCE_CONTRACT
    from max_postiz_agent.translation import MADLAD_MODEL

    if (policy["review_rubric"] not in AUTOMATIC_REVIEW_RUBRICS
            or policy["translation_model"] != MADLAD_MODEL
            or policy["reviewer_model"] != "proxmox/qwen25-coder-7b"
            or policy["reference_contract"] != REFERENCE_CONTRACT):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_POLICY_PIN_MISMATCH")
    if not isinstance(material, dict) or material.get("language") != "en":
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_SOURCE_LANGUAGE_INVALID")
    source_id = material.get("source_id")
    source = next((row for row in profile["sources"] if row["source_id"] == source_id), None)
    rights = source.get("rights", {}) if source else {}
    if (source is None or rights.get("status") != "verified"
            or "full_translation" not in rights.get("allowed_uses", [])
            or not rights.get("evidence_hashes")):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_RIGHTS_NOT_GRANTED")
    candidate = {key: material.get(key) for key in (
        "source_id", "title", "text", "language", "published_at", "updated_at", "authors")
    }
    candidate["requested_use"] = "full_translation"
    gate = evaluate_news_candidate(profile, candidate, now=now)
    if not gate["accepted"]:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_NEWS_GATE_REJECTED")
    return {"policy": policy, "policy_sha256": _sha(_canonical(policy)),
            "gate": gate, "candidate": candidate}


def bind_native_draft(material: dict[str, Any], draft_pin: dict[str, Any],
                      revision_payload: dict[str, Any]) -> dict[str, Any]:
    """Bind review to one immutable native DraftRevision without editing it."""
    draft = draft_pin.get("draft") if isinstance(draft_pin, dict) else None
    checks = draft.get("checks") if isinstance(draft, dict) else None
    source_ids = draft.get("source_ids") if isinstance(draft, dict) else None
    material_id = material.get("id")
    if (not isinstance(draft, dict) or not isinstance(revision_payload, dict)
            or revision_payload != draft
            or draft_pin.get("draft_state") != "review_pending"
            or not isinstance(draft_pin.get("draft_id"), str)
            or type(draft_pin.get("draft_revision")) is not int or draft_pin["draft_revision"] < 1
            or not isinstance(checks, list) or EXPECTED_NATIVE_CHECK not in checks
            or not isinstance(source_ids, list) or source_ids != [material_id]
            or not isinstance(material_id, str) or not material_id):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_DRAFT_BINDING_INVALID")
    # Check digest against the complete exact Draft payload; preserve all checks verbatim.
    from max_postiz_agent.config import fingerprint
    payload_sha = fingerprint(draft)
    if draft_pin.get("draft_content_sha256") != fingerprint(draft):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_DRAFT_DIGEST_MISMATCH")
    return {"draft_id": draft_pin["draft_id"], "draft_revision": draft_pin["draft_revision"],
            "draft_content_sha256": payload_sha, "native_checks": list(checks),
            "native_decision": draft.get("decision"), "draft_state": draft_pin["draft_state"]}


def _material_snapshot(material: dict[str, Any]) -> dict[str, Any]:
    return {key: material.get(key) for key in (
        "id", "observation_id", "source_id", "external_id", "url", "title", "text",
        "published_at", "updated_at", "language")}


def _read_c05_exact(adapter, asset: dict[str, Any], expected_raw: bytes) -> dict[str, Any]:
    """Read back and hash every bounded byte range from the immutable C05 asset."""
    ref = {key: asset.get(key) for key in ("asset_id", "revision", "sha256")}
    if (not isinstance(ref["asset_id"], str) or not ref["asset_id"]
            or type(ref["revision"]) is not int or ref["revision"] < 1
            or ref["sha256"] != _sha(expected_raw)):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_REF_INVALID")
    head = adapter.store.head(adapter.principal, {"asset": ref})
    if (head.get("integrity") != "verified" or head.get("asset") != ref
            or head.get("byte_length") != len(expected_raw)
            or head.get("metadata", {}).get("kind") != "quality_evidence"):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_HEAD_MISMATCH")
    chunks, offset = [], 0
    while offset < len(expected_raw):
        limit = min(READ_CHUNK_BYTES, len(expected_raw) - offset)
        chunk = adapter.store.read_chunk(adapter.principal,
                                         {"asset": ref, "offset": offset, "max_bytes": limit})
        if (chunk.get("asset") != ref or chunk.get("offset") != offset
                or chunk.get("total_bytes") != len(expected_raw)
                or not isinstance(chunk.get("byte_length"), int)
                or not 1 <= chunk["byte_length"] <= limit):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_INVALID")
        try:
            raw = base64.b64decode(chunk["data_base64"], validate=True)
        except (KeyError, ValueError, TypeError):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_INVALID") from None
        if len(raw) != chunk["byte_length"] or _sha(raw) != chunk.get("sha256"):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_INVALID")
        chunks.append(raw)
        offset += len(raw)
    readback = b"".join(chunks)
    if readback != expected_raw or _sha(readback) != ref["sha256"]:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_MISMATCH")
    return ref


def read_quality_evidence(adapter, c05_record: dict[str, Any], *, expected_sha256: str) -> dict[str, Any]:
    """Read a prior C05 receipt without creating assets or pins."""
    ref = c05_record.get("asset") if isinstance(c05_record, dict) else None
    if not isinstance(ref, dict):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_REF_INVALID")
    head = adapter.store.head(adapter.principal, {"asset": ref})
    size = head.get("byte_length")
    if (head.get("integrity") != "verified" or head.get("asset") != ref
            or head.get("metadata", {}).get("kind") != "quality_evidence"
            or type(size) is not int or not 1 <= size <= MAX_EVIDENCE_BYTES):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_HEAD_MISMATCH")
    chunks, offset = [], 0
    while offset < size:
        limit = min(READ_CHUNK_BYTES, size - offset)
        part = adapter.store.read_chunk(adapter.principal,
                                        {"asset": ref, "offset": offset, "max_bytes": limit})
        try:
            raw = base64.b64decode(part["data_base64"], validate=True)
        except (KeyError, ValueError, TypeError):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_INVALID") from None
        if (part.get("asset") != ref or part.get("offset") != offset
                or part.get("total_bytes") != size or len(raw) != part.get("byte_length")
                or not raw or len(raw) > limit or _sha(raw) != part.get("sha256")):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_INVALID")
        chunks.append(raw)
        offset += len(raw)
    raw = b"".join(chunks)
    if _sha(raw) != expected_sha256 or _sha(raw) != ref.get("sha256"):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_MISMATCH")
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_INVALID") from None
    if not isinstance(value, dict) or _canonical(value) + b"\n" != raw:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_READBACK_INVALID")
    return value


def persist_quality_evidence(adapter, evidence: dict[str, Any], *, operation_id: str,
                             trace_id: str, source_asset_refs: list[dict[str, Any]]) -> dict[str, Any]:
    """Reuse the signed C05 writer, then independently read back the complete bytes."""
    raw = _canonical(evidence) + b"\n"
    if not 0 < len(raw) <= MAX_EVIDENCE_BYTES:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_EVIDENCE_SIZE_INVALID")
    if (not isinstance(source_asset_refs, list) or not source_asset_refs
            or any(not isinstance(ref, dict) or set(ref) != {"asset_id", "revision", "sha256"}
                   for ref in source_asset_refs)):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_SOURCE_C05_REFS_REQUIRED")
    try:
        asset, pin = adapter._persist_asset(
            raw=raw, operation_id=operation_id, trace_id=trace_id,
            kind="quality_evidence", media_type="text/plain",
            rights_evidence=source_asset_refs, pin_reference_id=operation_id,
        )
        ref = _read_c05_exact(adapter, asset, raw)
        pin_sha = _sha(_canonical(pin))
    except NewsTranslationPolicyError:
        raise
    except Exception:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_OUTCOME_UNKNOWN") from None
    return {"asset": ref, "pin_sha256": pin_sha, "evidence_sha256": _sha(raw),
            "byte_length": len(raw), "readback_verified": True}


def open_news_article_quality(settings, profile: dict[str, Any]):
    """Build the exact 0.15.28 ArticleQuality dependencies for the pinned policy."""
    from contextlib import contextmanager
    from max_postiz_agent.adapters import OpenCode
    from max_postiz_agent.article_quality import ArticleQuality
    from max_postiz_agent.article_links import REFERENCE_CONTRACT
    from max_postiz_agent.translation import DedicatedTranslator, configured_translator

    policy = profile.get("profile_options", {}).get("translation_policy", {})
    translator = configured_translator(settings)
    if (not isinstance(translator, DedicatedTranslator)
            or translator.model != policy.get("translation_model")
            or translator.url != "http://madlad:18099"):
        if translator is not None:
            translator.client.close()
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_TRANSLATOR_PIN_MISMATCH")
    try:
        reviewer = OpenCode(settings)
    except Exception:
        translator.client.close()
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_REVIEWER_INIT_FAILED") from None
    try:
        reviewer.model = policy.get("reviewer_model")
        if reviewer.base_url != "http://127.0.0.1:4108":
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_REVIEWER_ENDPOINT_INVALID")
        health = reviewer.probe()
        if health.get("reported_version") != "2.0.17":
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_REVIEWER_VERSION_INVALID")
    except Exception:
        translator.client.close()
        reviewer.client.close()
        raise

    @contextmanager
    def session(trace=None):
        try:
            quality = ArticleQuality(translator, reviewer, prompt_dir=settings.root / "prompts",
                                     trace=trace, review_rubric=policy["review_rubric"],
                                     reference_contract=REFERENCE_CONTRACT)
            yield quality
        finally:
            if "quality" in locals():
                quality.spelling.close()
            translator.client.close()
            reviewer.client.close()

    return session


class PostgresNewsTranslationJournal:
    """One-shot PostgreSQL claim and terminal evidence pointer for a NEWS review."""

    DDL = """
    CREATE SCHEMA IF NOT EXISTS editorial_news;
    CREATE TABLE IF NOT EXISTS editorial_news.translation_review_claims (
        instance_id text NOT NULL,
        profile_revision text NOT NULL,
        observation_id text NOT NULL,
        draft_id text NOT NULL,
        draft_revision integer NOT NULL CHECK (draft_revision >= 1),
        input_sha256 text NOT NULL CHECK (input_sha256 ~ '^[a-f0-9]{64}$'),
        policy_sha256 text NOT NULL CHECK (policy_sha256 ~ '^[a-f0-9]{64}$'),
        claim_id text NOT NULL UNIQUE,
        state text NOT NULL CHECK (state IN ('claimed','passed_review_only','rejected','unknown')),
        evidence jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (instance_id, profile_revision, observation_id, draft_id, draft_revision),
        CHECK ((state='claimed' AND evidence IS NULL) OR (state<>'claimed' AND evidence IS NOT NULL))
    );
    CREATE OR REPLACE FUNCTION editorial_news.guard_translation_review_claim()
    RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP='DELETE' THEN
            RAISE EXCEPTION 'NEWS_TRANSLATION_REVIEW_IMMUTABLE';
        END IF;
        IF OLD.state <> 'claimed' OR NEW.state NOT IN ('passed_review_only','rejected','unknown')
           OR NEW.instance_id IS DISTINCT FROM OLD.instance_id
           OR NEW.profile_revision IS DISTINCT FROM OLD.profile_revision
           OR NEW.observation_id IS DISTINCT FROM OLD.observation_id
           OR NEW.draft_id IS DISTINCT FROM OLD.draft_id
           OR NEW.draft_revision IS DISTINCT FROM OLD.draft_revision
           OR NEW.input_sha256 IS DISTINCT FROM OLD.input_sha256
           OR NEW.policy_sha256 IS DISTINCT FROM OLD.policy_sha256
           OR NEW.claim_id IS DISTINCT FROM OLD.claim_id
           OR NEW.evidence IS NULL THEN
            RAISE EXCEPTION 'NEWS_TRANSLATION_REVIEW_IMMUTABLE';
        END IF;
        RETURN NEW;
    END;
    $$;
    DROP TRIGGER IF EXISTS translation_review_claim_immutable ON editorial_news.translation_review_claims;
    CREATE TRIGGER translation_review_claim_immutable
        BEFORE UPDATE OR DELETE ON editorial_news.translation_review_claims
        FOR EACH ROW EXECUTE FUNCTION editorial_news.guard_translation_review_claim();
    """

    def __init__(self, connect):
        self.connect = connect

    def initialize(self):
        with self.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(self.DDL)

    def claim(self, identity: dict[str, Any]) -> dict[str, Any]:
        identity_bytes = _canonical(identity)
        claim_id = "news-translation-" + _sha(identity_bytes)[:40]
        key = (identity["instance_id"], identity["profile_revision"], identity["observation_id"],
               identity["draft_id"], identity["draft_revision"])
        with self.connect() as connection:
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO editorial_news.translation_review_claims "
                        "(instance_id,profile_revision,observation_id,draft_id,draft_revision,input_sha256,"
                        "policy_sha256,claim_id,state) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'claimed') "
                        "ON CONFLICT DO NOTHING RETURNING claim_id",
                        (*key, identity["input_sha256"], identity["policy_sha256"], claim_id),
                    )
                    inserted = cursor.fetchone()
                    if inserted:
                        return {"state": "claimed", "claim_id": claim_id, "new": True}
                    cursor.execute(
                        "SELECT input_sha256,policy_sha256,claim_id,state,evidence "
                        "FROM editorial_news.translation_review_claims WHERE instance_id=%s "
                        "AND profile_revision=%s AND observation_id=%s AND draft_id=%s "
                        "AND draft_revision=%s FOR UPDATE", key,
                    )
                    row = cursor.fetchone()
                    if (not row or row[0] != identity["input_sha256"] or row[1] != identity["policy_sha256"]):
                        raise NewsTranslationPolicyError("NEWS_TRANSLATION_IDENTITY_CONFLICT")
                    if row[3] in {"passed_review_only", "rejected"}:
                        return {"state": row[3], "claim_id": row[2], "evidence": row[4], "new": False}
                    raise NewsTranslationPolicyError("NEWS_TRANSLATION_RECONCILIATION_REQUIRED")

    def finish(self, claim_id: str, state: str, evidence: dict[str, Any]) -> dict[str, Any]:
        if state not in TERMINAL_STATES:
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_TERMINAL_STATE_INVALID")
        with self.connect() as connection:
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE editorial_news.translation_review_claims SET state=%s,evidence=%s::jsonb,updated_at=now() "
                        "WHERE claim_id=%s AND state='claimed' RETURNING state,evidence",
                        (state, json.dumps(evidence, ensure_ascii=False, sort_keys=True), claim_id),
                    )
                    row = cursor.fetchone()
                    if not row:
                        raise NewsTranslationPolicyError("NEWS_TRANSLATION_CLAIM_STATE_UNKNOWN")
                    return {"state": row[0], "evidence": row[1]}

    def read(self, identity: dict[str, Any]) -> dict[str, Any] | None:
        key = (identity["instance_id"], identity["profile_revision"], identity["observation_id"],
               identity["draft_id"], identity["draft_revision"])
        with self.connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT input_sha256,policy_sha256,claim_id,state,evidence "
                    "FROM editorial_news.translation_review_claims WHERE instance_id=%s "
                    "AND profile_revision=%s AND observation_id=%s AND draft_id=%s "
                    "AND draft_revision=%s", key,
                )
                row = cursor.fetchone()
        if not row:
            return None
        if (row[0] != identity["input_sha256"] or row[1] != identity["policy_sha256"]
                or row[3] not in TERMINAL_STATES):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_READBACK_INVALID")
        return {"claim_id": row[2], "state": row[3], "evidence": row[4]}


def review_news_translation(*, profile: dict[str, Any], profile_revision: str,
                            material: dict[str, Any], draft_pin: dict[str, Any],
                            revision_payload: dict[str, Any], source_asset_refs: list[dict[str, Any]],
                            quality: Any, journal: PostgresNewsTranslationJournal, c05_adapter: Any,
                            read_current_draft: Any, read_current_material: Any,
                            now: float) -> dict[str, Any]:
    """Run 0.15.28 ArticleQuality once; persist result and return review-only status.

    ``quality`` is an ArticleQuality configured for the exact profile rubric. Its
    trace callback must retain each phase, including raw responses and failures.
    ``journal`` must be PostgreSQL-backed and ``c05_adapter`` must be the signed
    C05 writer. The native Draft is read-only throughout.
    """
    if version("max-postiz-agent") != "0.15.28":
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_AGENT_VERSION_MISMATCH")
    scope = validate_news_translation_scope(profile, profile_revision, material, now=now)
    draft = bind_native_draft(material, draft_pin, revision_payload)
    from max_postiz_agent.article_quality import ArticleQuality
    policy = scope["policy"]
    if (not callable(read_current_draft) or not callable(read_current_material)
            or not isinstance(quality, ArticleQuality)
            or getattr(quality, "trace", None) is not None
            or quality.review_rubric != policy["review_rubric"]
            or getattr(quality.translator, "model", None) != policy["translation_model"]
            or getattr(quality.reviewer, "model", None) != policy["reviewer_model"]
            or quality.allow_human_rejection):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_QUALITY_BINDING_INVALID")
    material_snapshot = _material_snapshot(material)
    try:
        if _material_snapshot(read_current_material()) != material_snapshot:
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_SOURCE_READBACK_MISMATCH")
    except NewsTranslationPolicyError:
        raise
    except Exception:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_SOURCE_READBACK_FAILED") from None
    source = next(row for row in profile["sources"] if row["source_id"] == material["source_id"])
    rights_hashes = set(source["rights"]["evidence_hashes"])
    if not rights_hashes.issubset({ref.get("sha256") for ref in source_asset_refs if isinstance(ref, dict)}):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_SOURCE_C05_RIGHTS_BINDING_MISMATCH")
    input_sha = _sha(_canonical({"material": material_snapshot, "draft": draft}))
    identity = {"instance_id": profile["instance_id"], "profile_revision": str(profile_revision),
                "observation_id": material.get("observation_id"), "draft_id": draft["draft_id"],
                "draft_revision": draft["draft_revision"], "input_sha256": input_sha,
                "policy_sha256": scope["policy_sha256"]}
    if not all(isinstance(identity[key], str) and identity[key] for key in
               ("instance_id", "profile_revision", "observation_id", "draft_id")):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_IDENTITY_INVALID")
    claim = journal.claim(identity)
    if not claim["new"]:
        # Exact durable replay; never rerun model calls or C05 writes.
        evidence_ref = claim["evidence"]
        c05_record = evidence_ref.get("c05") if isinstance(evidence_ref, dict) else None
        saved = read_quality_evidence(c05_adapter, c05_record,
                                      expected_sha256=evidence_ref.get("evidence_sha256", ""))
        if (saved.get("input_sha256") != input_sha or saved.get("policy_sha256") != scope["policy_sha256"]
                or saved.get("draft_content_sha256") != draft["draft_content_sha256"]
                or saved.get("state") != claim["state"] or saved.get("publishable") is not False):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_REPLAY_BINDING_MISMATCH")
        return {"state": claim["state"], "claim_id": claim["claim_id"],
                "evidence": claim["evidence"], "publishable": False, "external_sends": 0,
                "native_checks_preserved": True, "replayed": True}

    trace: list[dict[str, Any]] = []
    # Bind the trace only after the durable claim; every subsequent result or
    # refusal is therefore recoverable from C05 without changing Hub history.
    quality.trace = trace.append
    state, result = "unknown", None
    try:
        prepared = quality.prepare(material["title"], material["text"], material["url"])
        expected_original = material["title"] + "\n\n" + material["text"]
        if (prepared.get("original") != expected_original or prepared.get("url") != material["url"]
                or prepared.get("translation") is None
                or not isinstance(prepared.get("machine_review_evidence"), dict)):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_QUALITY_EVIDENCE_INVALID")
        state = "passed_review_only"
        result = {"translation": prepared["translation"], "translated_title": prepared["title"],
                  "topic": prepared["topic"], "machine_review_evidence": prepared["machine_review_evidence"]}
    except Exception as exc:
        code = getattr(exc, "code", None)
        if code == "ARTICLE_QUALITY_REJECTED":
            state = "rejected"
            result = {"code": code}
        else:
            state = "unknown"
            result = {"code": code if isinstance(code, str) else "NEWS_TRANSLATION_OUTCOME_UNKNOWN"}

    try:
        current_material = read_current_material()
        if _material_snapshot(current_material) != material_snapshot:
            state = "unknown"
            result = {"code": "NEWS_TRANSLATION_SOURCE_CHANGED_DURING_REVIEW"}
        current_pin, current_payload = read_current_draft()
        current_binding = bind_native_draft(material, current_pin, current_payload)
        if current_binding != draft:
            state = "unknown"
            result = {"code": "NEWS_TRANSLATION_DRAFT_CHANGED_DURING_REVIEW"}
    except Exception:
        state = "unknown"
        result = {"code": "NEWS_TRANSLATION_DRAFT_READBACK_FAILED"}

    evidence = {"contract": POLICY_CONTRACT, "state": state, "publishable": False,
                "approval_created": False, "dispatch_created": False, "external_sends": 0,
                "instance_id": identity["instance_id"], "profile_revision": profile_revision,
                "observation_id": identity["observation_id"], "draft_id": draft["draft_id"],
                "draft_revision": draft["draft_revision"], "draft_content_sha256": draft["draft_content_sha256"],
                "native_checks": draft["native_checks"], "native_check_preserved": True,
                "material_sha256": _sha(_canonical(material_snapshot)),
                "input_sha256": input_sha, "policy_sha256": scope["policy_sha256"],
                "requested_use": "full_translation", "gate": scope["gate"],
                "result": result, "trace": trace}
    operation_hash = _sha(_canonical({"claim_id": claim["claim_id"], "evidence": evidence}))
    try:
        c05 = persist_quality_evidence(c05_adapter, evidence,
            operation_id="news-translation-" + operation_hash[:40],
            trace_id="news-translation-trace-" + operation_hash[:32],
            source_asset_refs=source_asset_refs)
        evidence_ref = {"c05": c05, "evidence_sha256": c05["evidence_sha256"]}
    except Exception as exc:
        state = "unknown"
        evidence_ref = {"code": getattr(exc, "code", "NEWS_TRANSLATION_C05_OUTCOME_UNKNOWN")}
    try:
        terminal = journal.finish(claim["claim_id"], state, evidence_ref)
        reread = journal.read(identity)
        if (terminal.get("state") != state or not reread or reread["state"] != state
                or reread["evidence"] != evidence_ref):
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_POSTGRES_READBACK_MISMATCH")
    except Exception:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_OUTCOME_UNKNOWN") from None
    return {"state": state, "claim_id": claim["claim_id"], "evidence": evidence_ref,
            "publishable": False, "external_sends": 0, "native_checks_preserved": True,
            "replayed": False}
