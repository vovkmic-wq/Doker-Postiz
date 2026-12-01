"""Prepare one explicitly authorized synthetic news item through the pinned Hub."""
import argparse
from importlib.metadata import version
import json
import os
import re
import sys
from pathlib import Path
import time

from soak_native_prepare import prepare_item, utc_start
from news_preview import preview_news_item
from registry import get_current_profile
from soak_feed import (HOURS, PER_SOURCE, RU_MIRROR_CASE, RU_REJECTION_CASES, SOURCES, SOURCE_ORIGIN,
                       TERMS_SHA256, identity)
from soak_inbox import FixtureMAX, FixtureTelegram


def prepare_news(hub, events, control, *, instance, revision, observation_id, expected_evidence, start, hour, journal,
                 russian_worker=False, russian_rejections=(), russian_duplicates=()):
    """A local fixture call authorizes this exact input only. Never send or approve."""
    if (type(hour) is not int or not 0 <= hour < HOURS or version("max-postiz-agent") != "0.15.28"
            or not isinstance(hub.publisher, FixtureMAX) or not isinstance(hub.routes.injected.get("telegram"), FixtureTelegram)
            or hub.settings.channel("main")["publication"]["mode"] != "review"):
        raise ValueError("SOAK_NEWS_ISOLATION_REQUIRED")
    for db in (control, events):
        if not db.info.dbname.endswith(("_test", "_fixture")):
            raise ValueError("SOAK_DATABASE_NOT_DISPOSABLE")
    hub_db = hub.db.engine.url.database
    if (hub.db.engine.dialect.name != "postgresql" or not hub_db.endswith(("_test", "_fixture"))
            or len({hub_db, control.info.dbname, events.info.dbname}) != 3):
        raise ValueError("SOAK_SEPARATE_DATABASES_REQUIRED")
    record = get_current_profile(control, instance)
    if russian_worker and (record["config"].get("topics", {}).get("languages") != ["ru"]
                           or record["config"].get("pipeline") !=
                           {"translation": "none", "independent_review": "required"}):
        raise ValueError("SOAK_NEWS_RUSSIAN_PROFILE_REQUIRED")
    item, proof = preview_news_item(events, record, revision, observation_id)
    topics = record["config"]["topics"]
    channel = hub.settings.channel("main")
    if channel["include_topics"] != topics["include"] or channel["exclude_topics"] != topics["exclude"]:
        raise ValueError("SOAK_NEWS_TOPIC_BINDING_MISMATCH")
    source_id = proof["source_id"]
    source = hub.settings.source(source_id)
    binding = next(s for s in record["config"]["sources"] if s["source_id"] == source_id)
    if (item.published_at != start + hour * 3600 or not item.external_id.startswith(f"soak-news-{hour:02}-") or proof["evidence_sha256"] != expected_evidence
            or proof["license_terms_sha256"] != TERMS_SHA256 or source.get("endpoint") != binding["url"]
            or not binding["url"].startswith(SOURCE_ORIGIN + "/news/replay/") or source["channel_ids"] != ["main"]
            or source["rights"]["evidence_ref"] != "sha256:" + TERMS_SHA256):
        raise ValueError("SOAK_NEWS_AUTHORIZATION_MISMATCH")
    if russian_worker:
        from sqlalchemy import text
        from news_prepare_runner import prepare_one
        from soak_verify_news import verify_news

        model_tasks = []
        delegate = hub.editor

        class _TaskRecorder:
            def run(self, task, context):
                model_tasks.append(task)
                if task == "translate":
                    raise ValueError("SOAK_NEWS_TRANSLATION_FORBIDDEN")
                return delegate.run(task, context)

            def __getattr__(self, name):
                return getattr(delegate, name)

        hub.editor = _TaskRecorder()
        result = prepare_one(hub, control, events, instance_id=instance, observation_id=observation_id)
        if "translate" in model_tasks:
            raise ValueError("SOAK_NEWS_TRANSLATION_FORBIDDEN")
        if result.get("state") == "ready":
            with hub.db.session() as session:
                session.execute(text("SET TRANSACTION READ ONLY"))
                verified = verify_news(control, events, session, hub.settings, instance=instance,
                                       profile_revision=revision, observation_id=observation_id,
                                       draft_id=result["draft_id"], epoch=start, hour=hour)
            for actual, recorded in (("draft_id", "draft_id"), ("draft_revision", "draft_revision"),
                                     ("draft_sha256", "draft_content_sha256"), ("story_id", "story_id"),
                                     ("material_id", "material_id"), ("evidence_sha256", "evidence_sha256"),
                                     ("profile_revision", "profile_revision"), ("observation_id", "observation_id")):
                if result.get(actual) != verified.get(recorded):
                    raise ValueError("SOAK_NEWS_PREPARATION_REPLAY_MISMATCH")
            negative_cases = verify_russian_rejections(
                hub, control, events, instance=instance, revision=revision,
                rejected_cases=russian_rejections, model_tasks=model_tasks,
            )
            duplicate_cases = verify_russian_duplicates(
                hub, control, events, instance=instance, revision=revision,
                duplicate_cases=russian_duplicates, primary_observation_id=observation_id,
                prepared=verified, model_tasks=model_tasks,
            )
            return {**result, "state": "ready", "worker_state": "completed", "verified": True,
                    "model_tasks": model_tasks, "translate_calls": 0, "madlad_enabled": False,
                    "russian_negative_cases": negative_cases,
                    "russian_duplicate_cases": duplicate_cases}
        return {**result, "model_tasks": model_tasks, "translate_calls": 0, "madlad_enabled": False}
    result = prepare_item(hub, item=item, source_id=source_id, profile="news", instance=instance,
                        revision=revision, observation_id=observation_id, expected_evidence=expected_evidence,
                        hour=hour, journal=journal)
    if result["state"] == "ready":
        from soak_verify_news import verify_news
        with hub.db.session() as session:
            verified = verify_news(control, events, session, hub.settings, instance=instance,
                                   profile_revision=revision, observation_id=observation_id,
                                   draft_id=result["draft_id"], epoch=start, hour=hour)
        if any(result.get(key) != value for key, value in verified.items()):
            raise ValueError("SOAK_NEWS_PREPARATION_REPLAY_MISMATCH")
    return result


def verify_language_receipts(root, events, *, instance, observation_id, claim_id, item):
    """Replay both durable RU classifications against their native OpenCode traces."""
    from news_prepare_claims import _validate_language_checks
    from news_model_editor import _language_prompt
    from max_postiz_agent.adapters import _session_json, extract_object
    from max_postiz_agent.completed_review import _Files
    from max_postiz_agent.config import fingerprint, inside
    from hashlib import sha256
    import re

    with events.cursor() as cursor:
        cursor.execute(
            "SELECT payload FROM editorial_news.prepare_claim_events "
            "WHERE instance_id=%s AND observation_id=%s AND claim_id=%s "
            "AND event_type='language_check' ORDER BY event_id",
            (instance, observation_id, claim_id),
        )
        rows = cursor.fetchall()
    receipts = []
    for (payload,) in rows:
        if isinstance(payload, str):
            payload = json.loads(payload)
        if not isinstance(payload, dict) or set(payload) != {"receipt"}:
            raise ValueError("SOAK_NEWS_LANGUAGE_RECEIPT_INVALID")
        receipts.append(payload["receipt"])
    try:
        _validate_language_checks(receipts)
    except Exception:
        raise ValueError("SOAK_NEWS_LANGUAGE_RECEIPT_INVALID") from None

    context_expected = {"expected_language": "ru", "parser_signal": item.language,
                        "title": item.title, "text": item.text}
    task_by_model = {
        "proxmox/qwen35-9b": ("language", "qwen35-9b"),
        "proxmox/qwen25-coder-7b": ("language_review", "qwen25-coder-7b"),
    }
    tasks = []
    for receipt in receipts:
        task, model_id = task_by_model[receipt["model"]]
        try:
            completion = receipt["native_completion"]
            directory = completion["directory"]
            if (completion["contract"] != "opencode-completed-generation-v1"
                    or not re.fullmatch(r"data/opencode-requests/[a-f0-9-]{36}", directory)):
                raise ValueError
            request_dir = inside(root, directory)
            names = {"intent.json", "session.json", "create.json", "create.raw",
                     "response.json", "response.raw", "validated.json"}
            if request_dir != root / directory or not request_dir.is_dir() or request_dir.is_symlink() \
                    or {path.name for path in request_dir.iterdir()} != names:
                raise ValueError
            files = _Files(root)
            raw = {name: files.read(directory + "/" + name) for name in names}
            if any(sha256(raw[name]).hexdigest() != completion["files"][name] for name in names):
                raise ValueError
            objects = {name: _session_json(raw[name]) for name in names if name.endswith(".json")}
            intent, session, created, response, validated = (
                objects[name] for name in ("intent.json", "session.json", "create.json",
                                            "response.json", "validated.json"))
            prompt = _language_prompt(context_expected)
            model = {"providerID": "proxmox", "id": model_id}
            session_id = session.get("session_id")
            if (intent.get("contract") != "opencode-request-v1" or intent.get("id") != directory.rsplit("/", 1)[1]
                    or intent.get("transport") != "session" or intent.get("model") != model
                    or intent.get("prompt") != prompt or completion["prompt_sha256"] != sha256(prompt.encode()).hexdigest()
                    or any(objects[name].get("prompt_sha256") != completion["prompt_sha256"]
                           for name in ("intent.json", "session.json", "create.json",
                                        "response.json", "validated.json"))
                    or session_id != _session_json(raw["create.raw"]).get("data", {}).get("id")
                    or response.get("session_id") != session_id or validated.get("session_id") != session_id
                    or created.get("status_code", 0) not in range(200, 300)
                    or response.get("status_code") != 200
                    or created.get("body_sha256") != sha256(raw["create.raw"]).hexdigest()
                    or created.get("body_bytes") != len(raw["create.raw"])
                    or response.get("body_sha256") != sha256(raw["response.raw"]).hexdigest()
                    or response.get("body_bytes") != len(raw["response.raw"])):
                raise ValueError
            response_value = _session_json(raw["response.raw"])
            text_value = response_value.get("data", response_value).get("text")
            if (not isinstance(text_value, str) or completion["text_sha256"] != sha256(text_value.encode()).hexdigest()
                    or validated.get("text_sha256") != completion["text_sha256"]
                    or validated.get("text_bytes") != len(text_value.encode())):
                raise ValueError
            result = extract_object(text_value)
            files.verify()
            context = context_expected
        except Exception:
            raise ValueError("SOAK_NEWS_LANGUAGE_TRACE_INVALID") from None
        expected_result = {key: receipt[key] for key in ("language", "confidence", "reason_code")}
        if (context != context_expected or result != expected_result or result["language"] != "ru"
                or result["reason_code"] != "RU_CONFIRMED" or result["confidence"] < 0.95
                or receipt["context_sha256"] != fingerprint(context_expected)
                or receipt["result_sha256"] != fingerprint(result)):
            raise ValueError("SOAK_NEWS_LANGUAGE_DECISION_INVALID")
        tasks.append(task)
    return tasks


def wait_for_worker_claim(events, *, instance, revision, observation_id, wait_seconds):
    """Wait for the exact durable claim using a fresh read-only snapshot per poll."""
    from news_prepare_claims import read_claim

    deadline = time.monotonic() + wait_seconds
    while True:
        with events.transaction():
            events.execute("SET LOCAL statement_timeout = '10s'")
            claim = read_claim(events, instance_id=instance, observation_id=observation_id)
        if claim is not None:
            if claim["profile_revision"] != revision:
                raise ValueError("SOAK_NEWS_RU_PROFILE_REVISION_CHANGED")
            state = claim["state"]
            if state == "completed":
                return
            if state in {"blocked_unknown", "duplicate", "review_required"}:
                raise ValueError("SOAK_NEWS_COMPOSE_WORKER_" + state.upper())
            if state not in {"claimed", "bound", "model_started"}:
                raise ValueError("SOAK_NEWS_COMPOSE_WORKER_CLAIM_INVALID")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("SOAK_NEWS_COMPOSE_WORKER_CLAIM_NOT_COMPLETED")
        time.sleep(min(2, remaining))


def read_worker_result(hub, events, control, *, instance, revision, observation_id, start, hour, item,
                       russian_rejections, russian_duplicates, hub_database_scope):
    """Read and independently verify the durable result produced by Compose worker."""
    from sqlalchemy import select, text
    from max_postiz_agent.db import Material
    from news_prepare_claims import read_claim
    from registry import get_current_profile
    from soak_backlog import DATABASE_IDENTITY_SQL, database_scope
    from soak_verify_news import verify_news

    profile_record = get_current_profile(control, instance)
    if (profile_record is None or profile_record.get("revision") != revision
            or profile_record["config"].get("topics", {}).get("languages") != ["ru"]
            or profile_record["config"].get("pipeline") !=
            {"translation": "none", "independent_review": "required"}):
        raise ValueError("SOAK_NEWS_RU_PROFILE_REVISION_CHANGED")
    claim = read_claim(events, instance_id=instance, observation_id=observation_id)
    if claim is None or claim.get("state") != "completed" or claim.get("profile_revision") != revision:
        raise ValueError("SOAK_NEWS_COMPOSE_WORKER_CLAIM_NOT_COMPLETED")
    language_tasks = verify_language_receipts(
        hub.settings.root, events, instance=instance, observation_id=observation_id,
        claim_id=claim["claim_id"], item=item,
    )
    with events.cursor() as cursor:
        cursor.execute(
            "SELECT evidence_sha256,draft_id,draft_revision,draft_sha256,result "
            "FROM editorial_news.prepare_claims WHERE instance_id=%s AND observation_id=%s",
            (instance, observation_id),
        )
        stored = cursor.fetchone()
    if stored is None or not isinstance(stored[4], dict) or stored[4].get("state") != "ready":
        raise ValueError("SOAK_NEWS_COMPOSE_WORKER_RESULT_MISSING")
    evidence_sha256, draft_id, draft_revision, draft_sha256, result = stored
    if (not draft_id or type(draft_revision) is not int or not draft_sha256
            or any(result.get(key) != value for key, value in (
                ("draft_id", draft_id), ("draft_revision", draft_revision),
                ("draft_sha256", draft_sha256)))):
        raise ValueError("SOAK_NEWS_COMPOSE_WORKER_RESULT_MISMATCH")
    with hub.db.session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        if database_scope(session.execute(text(DATABASE_IDENTITY_SQL)).one()) != hub_database_scope:
            raise ValueError("SOAK_FOREIGN_HUB_DATABASE")
        verified = verify_news(control, events, session, hub.settings, instance=instance,
                               profile_revision=revision, observation_id=observation_id,
                               draft_id=draft_id, epoch=start, hour=hour)
        generation_tasks = [row[0] for row in session.execute(
            text("SELECT task_type FROM generation_runs ORDER BY created_at"),
        ).all()]
        mirror_external_ids = [identity("news", hour, 1, int(row["item_index"]))
                               for row in russian_duplicates]
        rejected_external_ids = [identity("news", hour, 1, index) for index in RU_REJECTION_CASES]
        forbidden_ids = mirror_external_ids + rejected_external_ids
        forbidden_materials = session.scalars(select(Material).where(
            Material.source_id == "feed-01", Material.external_id.in_(forbidden_ids),
        )).all()
    if (verified.get("draft_content_sha256") != draft_sha256
            or verified.get("evidence_sha256") != evidence_sha256
            or not generation_tasks or "translate" in generation_tasks or forbidden_materials):
        raise ValueError("SOAK_NEWS_COMPOSE_WORKER_READBACK_INVALID")
    if len(russian_rejections) != len(RU_REJECTION_CASES) or len(russian_duplicates) != 1:
        raise ValueError("SOAK_NEWS_RU_NEGATIVE_SET_INVALID")
    negative_cases = []
    for row in russian_rejections:
        index = row.get("item_index")
        if index not in RU_REJECTION_CASES or row.get("reason_code") != RU_REJECTION_CASES[index]:
            raise ValueError("SOAK_NEWS_RU_REJECTION_CASE_INVALID")
        external_id = identity("news", hour, 1, index)
        with events.cursor() as cursor:
            cursor.execute(
                "SELECT observation_id,gate_accepted,gate_reason_codes FROM editorial_news.observations "
                "WHERE instance_id=%s AND source_id='feed-01' AND external_id=%s",
                (instance, external_id),
            )
            observed = cursor.fetchone()
            cursor.execute("SELECT 1 FROM editorial_news.prepare_claims "
                           "WHERE instance_id=%s AND observation_id=%s", (instance, row["observation_id"]))
            claimed = cursor.fetchone()
        if (observed is None or observed[0] != row["observation_id"] or observed[1] is not False
                or row["reason_code"] not in observed[2] or claimed is not None):
            raise ValueError("SOAK_NEWS_RU_REJECTION_READBACK_INVALID")
        negative_cases.append({"item_index": index, "reason_code": row["reason_code"],
                               "prepare_state": "no_candidate", "material_created": False,
                               "model_called": False})
    duplicate = russian_duplicates[0]
    with events.cursor() as cursor:
        if (duplicate.get("source_index") != RU_MIRROR_CASE["source_index"]
                or duplicate.get("item_index") != RU_MIRROR_CASE["item_index"]
                or duplicate.get("primary_observation_id") != observation_id
                or duplicate.get("reason_code") != RU_MIRROR_CASE["reason_code"]):
            raise ValueError("SOAK_NEWS_RU_MIRROR_SET_INVALID")
        cursor.execute(
            "SELECT observation_id,source_id,canonical_url,text_hash,event_id,decision,gate_accepted "
            "FROM editorial_news.observations WHERE instance_id=%s AND observation_id=ANY(%s)",
            (instance, [observation_id, duplicate["observation_id"]]),
        )
        mirror_rows = {row[0]: row for row in cursor.fetchall()}
        cursor.execute("SELECT 1 FROM editorial_news.prepare_claims "
                       "WHERE instance_id=%s AND observation_id=%s", (instance, duplicate["observation_id"]))
        duplicate_claim = cursor.fetchone()
    primary, mirror = mirror_rows.get(duplicate["primary_observation_id"]), mirror_rows.get(duplicate["observation_id"])
    if (len(mirror_rows) != 2 or primary is None or mirror is None
            or primary[1] != "feed-00" or mirror[1] != "feed-01"
            or primary[2] != mirror[2] or primary[3] != mirror[3]
            or not primary[4] or primary[4] != mirror[4]
            or primary[5] != "new_event" or mirror[5] != "duplicate"
            or primary[6] is not True or mirror[6] is not True or duplicate_claim is not None):
        raise ValueError("SOAK_NEWS_RU_DUPLICATE_READBACK_INVALID")
    return {**verified, "state": "ready", "worker_state": "completed", "verified": True,
            "draft_id": draft_id, "draft_revision": draft_revision, "draft_sha256": draft_sha256,
            "model_tasks": generation_tasks, "language_tasks": language_tasks,
            "translate_calls": 0, "madlad_enabled": False,
            "russian_negative_cases": negative_cases,
            "russian_duplicate_cases": [{"observation_id": duplicate["observation_id"],
                                         "event_id": mirror[4], "additional_model_calls": 0,
                                         "additional_materials": 0, "additional_drafts": 0}]}


def verify_russian_rejections(hub, control, events, *, instance, revision, rejected_cases, model_tasks):
    """Prove the mixed synthetic feed never materialized rejected items as drafts."""
    from sqlalchemy import select
    from max_postiz_agent.db import Material
    from news_prepare_claims import read_claim
    from news_prepare_runner import prepare_one
    from registry import get_current_profile

    profile_record = get_current_profile(control, instance)
    if profile_record is None or profile_record.get("revision") != revision:
        raise ValueError("SOAK_NEWS_RU_PROFILE_REVISION_CHANGED")
    if (not isinstance(rejected_cases, list) or len(rejected_cases) != len(RU_REJECTION_CASES)
            or not all(isinstance(row, dict) for row in rejected_cases)
            or [row.get("item_index") for row in rejected_cases if isinstance(row, dict)]
            != list(RU_REJECTION_CASES)):
        raise ValueError("SOAK_NEWS_RU_REJECTION_SET_INVALID")
    external_ids = [identity("news", 0, 1, index) for index in RU_REJECTION_CASES]
    with events.cursor() as cursor:
        cursor.execute(
            "SELECT observation_id, external_id, gate_accepted, gate_reason_codes "
            "FROM editorial_news.observations WHERE instance_id=%s AND source_id=%s "
            "AND external_id=ANY(%s)",
            (instance, "feed-01", external_ids),
        )
        rows = {row[1]: row for row in cursor.fetchall()}
    if len(rows) != len(RU_REJECTION_CASES):
        raise ValueError("SOAK_NEWS_RU_REJECTION_OBSERVATION_MISSING")
    before_model_tasks = len(model_tasks)
    checked = []
    for case in rejected_cases:
        index, expected_reason, observation_id = (
            case.get("item_index"), case.get("reason_code"), case.get("observation_id")
        )
        if index not in RU_REJECTION_CASES or expected_reason != RU_REJECTION_CASES[index]:
            raise ValueError("SOAK_NEWS_RU_REJECTION_CASE_INVALID")
        external_id = identity("news", 0, 1, index)
        stored = rows[external_id]
        if (stored[0] != observation_id or stored[2] is not False
                or expected_reason not in stored[3]):
            raise ValueError("SOAK_NEWS_RU_REJECTION_EVIDENCE_MISMATCH")
        result = prepare_one(hub, control, events, instance_id=instance,
                             observation_id=observation_id)
        if result.get("state") != "no_candidate":
            raise ValueError("SOAK_NEWS_RU_REJECTION_ENTERED_PREPARE")
        if read_claim(events, instance_id=instance, observation_id=observation_id) is not None:
            raise ValueError("SOAK_NEWS_RU_REJECTION_CREATED_CLAIM")
        checked.append({"item_index": index, "reason_code": expected_reason,
                        "prepare_state": result["state"]})
    with hub.db.session() as session:
        materials = session.scalars(select(Material).where(
            Material.source_id == "feed-01", Material.external_id.in_(external_ids),
        )).all()
    if materials or len(model_tasks) != before_model_tasks:
        raise ValueError("SOAK_NEWS_RU_REJECTION_CREATED_MATERIAL_OR_MODEL_CALL")
    for row in checked:
        row["material_created"] = False
        row["model_called"] = False
    return checked


def verify_russian_duplicates(hub, control, events, *, instance, revision, duplicate_cases,
                              primary_observation_id, prepared, model_tasks):
    """Prove a cross-source mirror and a primary replay cannot create a second draft."""
    from sqlalchemy import func, select
    from max_postiz_agent.db import Draft, DraftRevision, Generation, Material, Story
    from news_prepare_claims import read_claim
    from news_prepare_runner import prepare_one
    from registry import get_current_profile

    profile_record = get_current_profile(control, instance)
    if profile_record is None or profile_record.get("revision") != revision:
        raise ValueError("SOAK_NEWS_RU_PROFILE_REVISION_CHANGED")
    if (not isinstance(duplicate_cases, list) or len(duplicate_cases) != 1
            or not isinstance(duplicate_cases[0], dict)
            or set(duplicate_cases[0]) != {"observation_id", "primary_observation_id", "source_index",
                                           "item_index", "reason_code"}):
        raise ValueError("SOAK_NEWS_RU_MIRROR_SET_INVALID")
    case = duplicate_cases[0]
    if (case["primary_observation_id"] != primary_observation_id
            or (case["source_index"], case["item_index"]) !=
            (RU_MIRROR_CASE["source_index"], RU_MIRROR_CASE["item_index"])
            or case["reason_code"] != RU_MIRROR_CASE["reason_code"]):
        raise ValueError("SOAK_NEWS_RU_MIRROR_CASE_INVALID")
    with events.cursor() as cursor:
        cursor.execute(
            "SELECT observation_id, source_id, canonical_url, text_hash, event_id, decision, gate_accepted "
            "FROM editorial_news.observations WHERE instance_id=%s AND observation_id=ANY(%s)",
            (instance, [primary_observation_id, case["observation_id"]]),
        )
        rows = {row[0]: row for row in cursor.fetchall()}
    primary, mirror = rows.get(primary_observation_id), rows.get(case["observation_id"])
    if (len(rows) != 2 or primary is None or mirror is None
            or primary[1] != "feed-00" or mirror[1] != "feed-01" or primary[4] is None
            or primary[4] != mirror[4] or primary[2] != mirror[2] or primary[3] != mirror[3]
            or primary[5] != "new_event" or mirror[5] != "duplicate"
            or primary[6] is not True or mirror[6] is not True):
        raise ValueError("SOAK_NEWS_RU_MIRROR_EVIDENCE_MISMATCH")
    if read_claim(events, instance_id=instance, observation_id=case["observation_id"]) is not None:
        raise ValueError("SOAK_NEWS_RU_MIRROR_ALREADY_CLAIMED")
    primary_claim_before = read_claim(events, instance_id=instance, observation_id=primary_observation_id)
    if primary_claim_before is None or primary_claim_before.get("state") != "completed":
        raise ValueError("SOAK_NEWS_RU_PRIMARY_CLAIM_NOT_TERMINAL")

    def counts():
        with hub.db.session() as session:
            return {
                "primary_materials": session.scalar(select(func.count()).select_from(Material).where(
                    Material.source_id == "feed-00", Material.external_id == identity("news", 0, 0, 0))),
                "mirror_materials": session.scalar(select(func.count()).select_from(Material).where(
                    Material.source_id == "feed-01", Material.external_id == identity("news", 0, 1, 0))),
                "stories": session.scalar(select(func.count()).select_from(Story).where(Story.id == prepared["story_id"])),
                "drafts": session.scalar(select(func.count()).select_from(Draft).where(Draft.id == prepared["draft_id"])),
                "revisions": session.scalar(select(func.count()).select_from(DraftRevision).where(
                    DraftRevision.draft_id == prepared["draft_id"])),
                "generation_runs": session.scalar(select(func.count()).select_from(Generation)),
            }

    before = counts()
    if before != {"primary_materials": 1, "mirror_materials": 0, "stories": 1,
                  "drafts": 1, "revisions": 1, "generation_runs": before["generation_runs"]}:
        raise ValueError("SOAK_NEWS_RU_MIRROR_BASELINE_INVALID")
    task_count = len(model_tasks)
    mirror_result = prepare_one(hub, control, events, instance_id=instance,
                                observation_id=case["observation_id"])
    replay_result = prepare_one(hub, control, events, instance_id=instance,
                                observation_id=primary_observation_id)
    after = counts()
    mirror_claim_after = read_claim(events, instance_id=instance, observation_id=case["observation_id"])
    primary_claim_after = read_claim(events, instance_id=instance, observation_id=primary_observation_id)
    if (mirror_result.get("state") != "no_candidate" or replay_result.get("state") != "no_candidate"
            or mirror_claim_after is not None or primary_claim_after != primary_claim_before
            or len(model_tasks) != task_count or after != before):
        raise ValueError("SOAK_NEWS_RU_MIRROR_CREATED_EFFECT")
    return {"event_id": primary[4], "mirror_observation_id": case["observation_id"],
            "primary_observation_id": primary_observation_id,
            "mirror_prepare_state": mirror_result["state"], "replay_prepare_state": replay_result["state"],
            "additional_model_calls": 0, "additional_materials": 0, "additional_drafts": 0}


def main():
    import psycopg
    from soak_dispatch import open_fixture_hub

    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "dsn-file", "inbox-dir", "control-dsn-file", "events-dsn-file", "permit-file", "journal"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--hour", type=int, required=True)
    parser.add_argument("--start", type=utc_start, required=True)
    parser.add_argument("--pinned-models", action="store_true",
                        help="Run Qwen/MADLAD/Ministral on the configured private test model services")
    parser.add_argument("--russian-worker", action="store_true",
                        help="Run the durable 0.15.28 RU-only prepare worker with translation disabled")
    parser.add_argument("--worker-readback", action="store_true",
                        help="Verify an already completed Compose worker claim without running prepare logic")
    parser.add_argument("--worker-wait-seconds", type=int, default=0,
                        help="Wait for the exact durable Compose claim before read-back (0 to 3600)")
    args = parser.parse_args()
    try:
        if not 0 <= args.worker_wait_seconds <= 3600 or (args.worker_wait_seconds and not args.worker_readback):
            raise ValueError("SOAK_NEWS_COMPOSE_WAIT_INVALID")
        permit = json.loads(args.permit_file.read_bytes())
        fields = {"scope", "instance", "revision", "start", "hours"}
        source, item = permit.get("source_index", 0), permit.get("item_index", 0)
        allowed_permit_shapes = {frozenset(fields), frozenset(fields | {"source_index", "item_index"})}
        if args.russian_worker:
            allowed_permit_shapes.add(frozenset(fields | {"source_index", "item_index", "russian_rejections",
                                                       "russian_duplicates"}))
            allowed_permit_shapes.add(frozenset(fields | {"source_index", "item_index", "russian_rejections",
                                                       "russian_duplicates", "hub_database_scope"}))
        hub_scope = permit.get("hub_database_scope")
        if args.worker_readback and (not isinstance(hub_scope, str) or not re.fullmatch(r"[a-f0-9]{64}", hub_scope)):
            raise ValueError("SOAK_NEWS_HUB_DATABASE_SCOPE_REQUIRED")
        if (frozenset(permit) not in allowed_permit_shapes
                or type(source) is not int or not 0 <= source < SOURCES
                or type(item) is not int or not 0 <= item < PER_SOURCE
                or permit["scope"] != "synthetic-news-prepare" or type(permit["hours"]) is not int
                or permit["start"] != args.start or not 0 <= args.hour < permit["hours"] <= HOURS):
            raise ValueError("SOAK_NEWS_PERMIT_INVALID")
        russian_rejections = permit.get("russian_rejections", [])
        if args.russian_worker and (not isinstance(russian_rejections, list)
                or len(russian_rejections) != len(RU_REJECTION_CASES)
                or not all(isinstance(row, dict) for row in russian_rejections)
                or [row.get("item_index") for row in russian_rejections if isinstance(row, dict)]
                != list(RU_REJECTION_CASES)):
            raise ValueError("SOAK_NEWS_RU_REJECTION_SET_INVALID")
        russian_duplicates = permit.get("russian_duplicates", [])
        if args.russian_worker and (not isinstance(russian_duplicates, list) or len(russian_duplicates) != 1):
            raise ValueError("SOAK_NEWS_RU_MIRROR_SET_INVALID")
        instance, revision = permit["instance"], permit["revision"]
        if args.russian_worker and not args.pinned_models:
            raise ValueError("SOAK_NEWS_RUSSIAN_MODELS_REQUIRED")
        if args.worker_readback and not args.russian_worker:
            raise ValueError("SOAK_NEWS_COMPOSE_READBACK_NEEDS_RUSSIAN_WORKER")
        if args.russian_worker:
            os.environ["EDITORIAL_NEWS_TRANSLATION_MODE"] = "none"
        with psycopg.connect(args.events_dsn_file.read_text().strip(),
                             autocommit=not args.worker_readback) as events, psycopg.connect(
                args.control_dsn_file.read_text().strip()) as control:
            if args.worker_readback:
                events.read_only = True
                control.read_only = True
            with events.cursor() as cursor:
                cursor.execute("SELECT observation_id FROM editorial_news.observations WHERE instance_id=%s "
                               "AND source_id=%s AND external_id=%s AND published_at=%s AND gate_accepted "
                               "AND decision='new_event'", (instance, f"feed-{source:02}",
                                                            identity("news", args.hour, source, item),
                                                            args.start + args.hour * 3600))
                rows = cursor.fetchall()
            if len(rows) != 1:
                raise ValueError("SOAK_NEWS_EXACT_INPUT_REQUIRED")
            ident, = rows[0]
            item, proof = preview_news_item(events, get_current_profile(control, instance), revision, ident)
            from news_model_editor import NewsModelEditor
            editor_factory = ((lambda settings: NewsModelEditor(settings, translation_mode="none"))
                              if args.russian_worker else (NewsModelEditor if args.pinned_models else None))
            with open_fixture_hub(args.root, args.dsn_file, args.inbox_dir, profile="news",
                                  editor_factory=None if args.worker_readback else editor_factory,
                                  expected_database=hub_scope if args.worker_readback else None,
                                  read_only=args.worker_readback) as (hub, _):
                if args.worker_readback:
                    events.commit()
                    control.commit()
                    wait_for_worker_claim(events, instance=instance, revision=revision,
                                          observation_id=ident, wait_seconds=args.worker_wait_seconds)
                    result = read_worker_result(
                        hub, events, control, instance=instance, revision=revision,
                        observation_id=ident, start=args.start, hour=args.hour, item=item,
                        russian_rejections=russian_rejections, russian_duplicates=russian_duplicates,
                        hub_database_scope=hub_scope,
                    )
                    result["hub_database_scope"] = hub_scope
                else:
                    result = prepare_news(hub, events, control, instance=instance, revision=revision,
                                          observation_id=ident,
                                          expected_evidence=proof["evidence_sha256"], start=args.start,
                                          hour=args.hour, journal=args.journal,
                                          russian_worker=args.russian_worker,
                                          russian_rejections=russian_rejections,
                                          russian_duplicates=russian_duplicates)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["state"] == "ready" else 2
    except Exception as exc:
        # The transport, model and database errors may contain sensitive context.
        code = getattr(exc, "code", None)
        if not isinstance(code, str) and isinstance(exc, ValueError) and str(exc).startswith("SOAK_"):
            code = str(exc)
        if not isinstance(code, str) or not code.replace("_", "").isalnum() or not code.isupper() or len(code) > 96:
            code = "SOAK_NEWS_PREPARE_FAILED"
        print(json.dumps({"state": "failed", "code": code}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
