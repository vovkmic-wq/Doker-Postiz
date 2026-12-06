"""Prepare one source-backed NEWS observation per profile using the 0.15.28 Hub core."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from contextlib import nullcontext
from pathlib import Path
import re
import signal
import sys
import threading
import time
from typing import Any

from role_leadership import role_leadership


_STATUS_LOCK = threading.Lock()
_STATUS_PHASES = {"leader_acquired", "cycle_complete", "cycle_error", "configuration_blocked"}
_MODEL_TASKS = {"classify", "draft", "verify", "cluster", "translate", "language", "language_review"}
_OPENCODE_LOOPBACK_URL = "http://127.0.0.1:4108"
_OPENCODE_RPC_URL = "http://news-prepare-opencode:4108"
_OPENCODE_ACCESS_RELATIVE_PATH = "data/opencode-access/access.json"


def _expected_opencode_endpoint(options: dict[str, Any]) -> str:
    """Return the one endpoint allowed by the selected NEWS transport mode."""
    mode = os.environ.get("EDITORIAL_OPENCODE_TRANSPORT", "loopback")
    if mode == "loopback":
        return _OPENCODE_LOOPBACK_URL
    if mode == "service_dns":
        env_name = _safe_identifier(options.get("base_url_env"), code="NEWS_OPENCODE_ENDPOINT_INVALID")
        if env_name != "OPENCODE_BASE_URL" or os.environ.get(env_name) != _OPENCODE_RPC_URL:
            raise RuntimeError("NEWS_OPENCODE_ENDPOINT_INVALID")
        return _OPENCODE_RPC_URL
    raise RuntimeError("NEWS_OPENCODE_TRANSPORT_INVALID")


def _require_exact_base() -> None:
    import max_postiz_agent

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise RuntimeError("PLATFORM_BASE_VERSION_MISMATCH")


def _read_secret_file(env_name: str) -> str:
    file_name = os.environ.get(env_name)
    path = Path(file_name) if file_name else None
    if path is None or path.is_symlink() or not path.is_file():
        raise RuntimeError(f"{env_name}_INVALID")
    value = path.read_text(encoding="utf-8").strip()
    if not value or "\n" in value or "\r" in value:
        raise RuntimeError(f"{env_name}_INVALID")
    return value


def _safe_identifier(value: object, *, code: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,127}", value):
        raise RuntimeError(code)
    return value


def load_runtime_dsn(settings) -> None:
    """Set only the profile DB environment variable from the mounted secret file."""
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import ArgumentError

    env_name = _safe_identifier(settings.app.get("database_url_env"),
                                code="EDITORIAL_DATABASE_ENV_INVALID")
    try:
        url = make_url(_read_secret_file("EDITORIAL_HUB_DATABASE_URL_FILE"))
    except ArgumentError:
        raise RuntimeError("EDITORIAL_HUB_DATABASE_URL_INVALID") from None
    if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.database or not url.host:
        raise RuntimeError("EDITORIAL_HUB_DATABASE_URL_INVALID")
    os.environ[env_name] = url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


class _NoExternalEffects:
    """Injected delivery guard; accidental send/Postiz methods fail closed."""

    mode = "disabled"
    schedule_journal_enabled = False

    def close(self) -> None:
        pass

    def __getattr__(self, _name: str):
        def blocked(*_args, **_kwargs):
            from max_postiz_agent.config import AgentError

            raise AgentError("NEWS_PREPARE_EXTERNAL_EFFECT_FORBIDDEN", 403)
        return blocked


class _ProgressModelEditor:
    """Wrap the native editor with bounded progress receipts, not content logs."""

    def __init__(self, editor, check_leader):
        self._editor = editor
        self._check_leader = check_leader

    def run(self, task_type, context):
        if task_type not in _MODEL_TASKS:
            raise RuntimeError("NEWS_PREPARE_MODEL_TASK_INVALID")
        self._check_leader()
        _write_worker_status("model_call_started")
        try:
            result = self._editor.run(task_type, context)
            self._check_leader()
        except Exception:
            _write_worker_status("model_call_failed")
            raise
        _write_worker_status("model_call_completed")
        return result

    def __getattr__(self, name: str):
        return getattr(self._editor, name)


def build_core(root: Path):
    """Construct the shared HubService with NewsModelEditor and inert transports."""
    _require_exact_base()
    from max_postiz_agent.config import AgentError, Settings
    from max_postiz_agent.db import Database
    from max_postiz_agent.hub import HubService
    from max_postiz_agent.server_bootstrap import require_schema
    from news_model_editor import NewsModelEditor
    from news_prepare_hub_role import require_hub_prepare_role

    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise RuntimeError("EDITORIAL_SETTINGS_ROOT_INVALID")
    settings = Settings.load(root)
    load_runtime_dsn(settings)
    database = Database(settings)
    editor = None
    try:
        require_schema(database)
        require_hub_prepare_role(database, os.environ["EDITORIAL_INSTANCE_ID"])
        translation_mode = os.environ.get("EDITORIAL_NEWS_TRANSLATION_MODE", "required")
        editor = NewsModelEditor(settings, translation_mode=translation_mode)
        no_effects = _NoExternalEffects()
        core = HubService(settings, database, editor=editor, publisher=no_effects,
                          postiz=no_effects, bootstrap_targets=False)

        def check_leader():
            fence = getattr(core, "editorial_leader_check", None)
            if fence is None:
                raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409)
            fence()

        core.editor = _ProgressModelEditor(editor, check_leader)
        core.routes.injected.update({row["id"]: no_effects for row in core.publishing.get("targets", [])})
        return core
    except Exception:
        if editor is not None:
            editor.client.close()
        database.engine.dispose()
        raise


def _wait_for_opencode(root: Path, timeout_seconds: int) -> None:
    """Wait for authenticated OpenCode before creating any claim."""
    import httpx
    from max_postiz_agent.config import Settings, inside

    settings = Settings.load(root)
    options = settings.app["opencode"]
    expected_endpoint = _expected_opencode_endpoint(options)
    access_relative = (
        _OPENCODE_ACCESS_RELATIVE_PATH
        if os.environ.get("EDITORIAL_OPENCODE_TRANSPORT", "loopback") == "service_dns"
        else options.get("local_access_path", "data/opencode-runtime/access.json")
    )
    access = inside(root, access_relative)
    if access.is_symlink():
        raise RuntimeError("NEWS_OPENCODE_ACCESS_FILE_INVALID")
    if type(timeout_seconds) is not int or not 10 <= timeout_seconds <= 600:
        raise RuntimeError("NEWS_OPENCODE_STARTUP_TIMEOUT_INVALID")
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            value = json.loads(access.read_bytes())
            base_url = value.get("base_url")
            password = value.get("password")
            if (set(value) != {"base_url", "password"} or base_url != expected_endpoint
                    or not isinstance(password, str) or not password
                    or os.environ.get(options["base_url_env"], expected_endpoint) != expected_endpoint):
                raise RuntimeError("NEWS_OPENCODE_ENDPOINT_INVALID")
            with httpx.Client(trust_env=False, timeout=2.0, follow_redirects=False) as client:
                response = client.get(base_url + "/api/info", auth=("opencode", password))
            if response.is_redirect or response.history or str(response.url) != base_url + "/api/info":
                raise RuntimeError("NEWS_OPENCODE_REDIRECT_FORBIDDEN")
            if response.is_success and response.json().get("version") == "2.0.17":
                return
        except (FileNotFoundError, httpx.HTTPError, ValueError, json.JSONDecodeError):
            pass
        time.sleep(1)
    raise RuntimeError("NEWS_OPENCODE_STARTUP_TIMEOUT")


def _profile_source_binding(core, profile_record: dict, source_id: str) -> dict:
    from max_postiz_agent.config import AgentError

    profile = profile_record["config"]
    if (profile.get("profile") != "news" or not profile.get("instance_id")
            or profile_record.get("revision") is None):
        raise ValueError("NEWS_PREPARE_PROFILE_INVALID")
    binding = next((row for row in profile.get("sources", []) if row.get("source_id") == source_id), None)
    source = core.settings.source(source_id)
    hashes = {"sha256:" + digest for digest in binding.get("rights", {}).get("evidence_hashes", [])} if binding else set()
    evidence_ref = source.get("rights", {}).get("evidence_ref")
    if (binding is None or binding.get("url") != source.get("endpoint")
            or source.get("channel_ids") != ["main"] or evidence_ref not in hashes):
        raise ValueError("NEWS_PREPARE_SOURCE_BINDING_MISMATCH")
    channel = core.settings.channel("main")
    if (channel["include_topics"] != profile.get("topics", {}).get("include")
            or channel["exclude_topics"] != profile.get("topics", {}).get("exclude")
            or channel.get("publication", {}).get("mode") != "review"):
        raise AgentError("NEWS_PREPARE_PROFILE_BINDING_MISMATCH", 409)
    return source


def _mark_hub_job_attempt(core, *, story_id: str, source_id: str, item) -> dict[str, str]:
    """Persist the native Job claim before any editorial task call."""
    from sqlalchemy import select
    from max_postiz_agent.config import AgentError
    from max_postiz_agent.db import Draft, Job, Material

    with core.db.session.begin() as session:
        material = session.scalars(select(Material).where(
            Material.source_id == source_id, Material.external_id == item.external_id,
            Material.url == item.url, Material.title == item.title, Material.text == item.text,
        ).with_for_update()).one_or_none()
        if material is None or material.story_id != story_id:
            raise AgentError("NEWS_PREPARE_MATERIAL_RECONCILE", 409)
        material_ids = list(session.scalars(select(Material.id).where(Material.story_id == story_id)))
        if material_ids != [material.id]:
            return {"state": "review_required", "material_id": material.id, "story_id": story_id}
        existing = session.scalar(select(Draft).where(
            Draft.channel_id == "main", Draft.story_id == story_id).with_for_update())
        if existing is not None:
            return {"state": "review_required", "material_id": material.id, "story_id": story_id}
        key = f"edit:main:{story_id}:{core.settings.hash}"
        job = session.scalar(select(Job).where(Job.key == key).with_for_update())
        if job is None or job.state != "queued" or job.attempts != 0:
            return {"state": "blocked_unknown", "material_id": material.id, "story_id": story_id,
                    "job_id": job.id if job else "missing"}
        job.state = "blocked_unknown"
        job.attempts = 1
        return {"state": "claimed", "job_id": job.id, "material_id": material.id, "story_id": story_id}


def prepare_one(core, control, events, *, instance_id: str,
                observation_id: str | None = None) -> dict[str, Any]:
    """Prepare one current observation, optionally binding a fixture to its exact ID."""
    from psycopg.pq import TransactionStatus

    from news_preview import preview_news_item
    from news_prepare_claims import (
        begin_claim, read_claim, recover_active_claim, record_language_check, transition_claim,
    )
    from news_store import NewsStoreError, read_event_digest
    from registry import get_current_profile, get_source_polling_activation

    # Claim and receipt transactions must commit before crossing a model boundary.
    # Otherwise an implicit transaction turns them into savepoints.
    if not events.autocommit or events.info.transaction_status != TransactionStatus.IDLE:
        raise RuntimeError("NEWS_PREPARE_EVENTS_TRANSACTION_NOT_INDEPENDENT")

    profile_record = get_current_profile(control, instance_id)
    if profile_record is None:
        raise ValueError("NEWS_PREPARE_INSTANCE_UNKNOWN")
    if profile_record["config"].get("instance_id") != instance_id:
        raise ValueError("NEWS_PREPARE_INSTANCE_MISMATCH")
    config = profile_record["config"]
    mode_error = _translation_mode_block_reason(
        config, os.environ.get("EDITORIAL_NEWS_TRANSLATION_MODE", "required")
    )
    if mode_error:
        return {"state": "blocked_configuration", "error_code": mode_error,
                "instance_id": instance_id, "profile_revision": profile_record["revision"]}
    activation = get_source_polling_activation(control, instance_id)
    if (activation is None or activation.get("state") != "polling"
            or activation.get("profile_revision") != profile_record["revision"]):
        return {"state": "paused", "instance_id": instance_id,
                "profile_revision": profile_record["revision"]}
    digest = read_event_digest(events, profile_record)
    requested_observation_id = observation_id
    admission_warning = None
    for candidate in digest["events"]:
        observation_id = candidate["observation_id"]
        if requested_observation_id is not None and observation_id != requested_observation_id:
            continue
        existing_claim = read_claim(events, instance_id=instance_id, observation_id=observation_id)
        if existing_claim is not None:
            if existing_claim["state"] in {"claimed", "bound", "model_started"}:
                recover_active_claim(events, instance_id=instance_id, observation_id=observation_id,
                                     claim_id=existing_claim["claim_id"], state=existing_claim["state"])
                return {"state": "blocked_unknown", "observation_id": observation_id}
            continue
        if candidate.get("source_id") not in activation.get("source_ids", []):
            continue
        try:
            item, proof = preview_news_item(events, profile_record, profile_record["revision"], observation_id)
        except NewsStoreError as exc:
            if exc.code not in {
                "NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED", "NEWS_RU_MATERIAL_TOO_SHORT",
                "NEWS_RU_MATERIAL_MIXED_OR_NON_RUSSIAN", "NEWS_RU_LANGUAGE_TEXT_INVALID",
                "NEWS_RU_LANGUAGE_TEXT_UNCONFIRMED",
            }:
                raise
            # This deterministic, no-inference preview rejection must become a
            # terminal claim once, even during capacity pressure; otherwise the
            # same unsuitable observation would be re-evaluated every cycle.
            gate_receipt = json.dumps({"instance_id": instance_id, "observation_id": observation_id,
                                       "profile_revision": profile_record["revision"],
                                       "error_code": exc.code}, sort_keys=True, separators=(",", ":"))
            gate_claim = begin_claim(
                events, instance_id=instance_id, observation_id=observation_id,
                profile_revision=profile_record["revision"],
                evidence_sha256=hashlib.sha256(gate_receipt.encode()).hexdigest(),
            )
            if gate_claim["created"]:
                transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                                claim_id=gate_claim["claim_id"], expected_state="claimed",
                                state="review_required", details={"error_code": exc.code})
                return {"state": "review_required", "observation_id": observation_id,
                        "error_code": exc.code}
            if gate_claim["state"] in {"claimed", "bound", "model_started"}:
                recover_active_claim(events, instance_id=instance_id, observation_id=observation_id,
                                     claim_id=gate_claim["claim_id"], state=gate_claim["state"])
                return {"state": "blocked_unknown", "observation_id": observation_id}
            continue
        if proof["source_id"] not in activation.get("source_ids", []):
            continue
        _profile_source_binding(core, profile_record, proof["source_id"])
        admission = _check_new_prepare_admission(instance_id, config)
        if not admission["allowed"]:
            return {"state": "storage_blocked", "observation_id": observation_id,
                    "instance_id": instance_id, "profile_revision": profile_record["revision"],
                    "error_code": admission["reason_code"]}
        durable_admission = None
        if admission["state"] in {"allowed", "warning"}:
            from storage_admission import valid_durable_admission_receipt

            if not valid_durable_admission_receipt(
                    admission, operation="new_preparation", instance_id=instance_id, profile="news"):
                return {"state": "storage_blocked", "observation_id": observation_id,
                        "instance_id": instance_id, "profile_revision": profile_record["revision"],
                        "error_code": "STORAGE_ADMISSION_RECEIPT_INVALID"}
            durable_admission = admission
        elif admission["state"] != "disabled":
            return {"state": "storage_blocked", "observation_id": observation_id,
                    "instance_id": instance_id, "profile_revision": profile_record["revision"],
                    "error_code": "STORAGE_ADMISSION_DECISION_INVALID"}
        admission_warning = admission if admission["state"] == "warning" else None
        runtime_admission = durable_admission is not None and "ready_sha256" in durable_admission
        from storage_admission import SnapshotAdmissionLockError
        try:
            lock_context = _snapshot_admission_lock() if runtime_admission else nullcontext()
            with lock_context:
                if runtime_admission:
                    # The publisher takes this same inode exclusively. Hold a
                    # shared lock across the final byte-level recheck and claim
                    # commit so those inputs cannot be replaced in between.
                    current_admission = _check_new_prepare_admission(instance_id, config)
                    if not current_admission.get("allowed"):
                        return {"state": "storage_blocked", "observation_id": observation_id,
                                "instance_id": instance_id, "profile_revision": profile_record["revision"],
                                "error_code": current_admission.get(
                                    "reason_code", "STORAGE_ADMISSION_RECHECK_FAILED")}
                    if current_admission != durable_admission:
                        return {"state": "storage_blocked", "observation_id": observation_id,
                                "instance_id": instance_id, "profile_revision": profile_record["revision"],
                                "error_code": "STORAGE_ADMISSION_INPUT_CHANGED"}
                claim = begin_claim(events, instance_id=instance_id, observation_id=observation_id,
                                    profile_revision=profile_record["revision"],
                                    evidence_sha256=proof["evidence_sha256"],
                                    admission_receipt=durable_admission)
        except SnapshotAdmissionLockError as exc:
            return {"state": "storage_blocked", "observation_id": observation_id,
                    "instance_id": instance_id, "profile_revision": profile_record["revision"],
                    "error_code": exc.code}
        if not claim["created"]:
            if claim["state"] in {"claimed", "bound", "model_started"}:
                recover_active_claim(events, instance_id=instance_id, observation_id=observation_id,
                                     claim_id=claim["claim_id"], state=claim["state"])
                return {"state": "blocked_unknown", "observation_id": observation_id}
            continue

        claim_state = "claimed"
        job_id = None
        language_checks = []
        recorded_language_models = set()
        try:
            language_context = {"expected_language": "ru", "parser_signal": item.language,
                               "title": item.title, "text": item.text}
            qwen_result, qwen_usage = core.editor.run("language", language_context)
            language_checks.append(_language_check_receipt(
                qwen_result, qwen_usage, expected_model="proxmox/qwen35-9b", context=language_context))
            record_language_check(
                events, instance_id=instance_id, observation_id=observation_id,
                claim_id=claim["claim_id"], receipt=language_checks[-1],
            )
            recorded_language_models.add(language_checks[-1]["model"])
            ministral_result, ministral_usage = core.editor.run("language_review", language_context)
            language_checks.append(_language_check_receipt(
                ministral_result, ministral_usage, expected_model="proxmox/qwen25-coder-7b",
                context=language_context))
            record_language_check(
                events, instance_id=instance_id, observation_id=observation_id,
                claim_id=claim["claim_id"], receipt=language_checks[-1],
            )
            recorded_language_models.add(language_checks[-1]["model"])
            if (any(row["language"] != "ru" or row["confidence"] < 0.95
                    or row["reason_code"] != "RU_CONFIRMED" for row in language_checks)
                    or len({row["model"] for row in language_checks}) != 2):
                transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                                claim_id=claim["claim_id"], expected_state="claimed",
                                state="review_required",
                                details={"error_code": "NEWS_RU_MODEL_LANGUAGE_UNCONFIRMED"})
                return _with_admission_warning(
                    {"state": "review_required", "observation_id": observation_id,
                     "error_code": "NEWS_RU_MODEL_LANGUAGE_UNCONFIRMED"}, admission_warning,
                )
            accepted = core.ingest(proof["source_id"], [item])
            if accepted != 1:
                transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                                 claim_id=claim["claim_id"], expected_state="claimed", state="duplicate",
                                 details={"error_code": "NEWS_PREPARE_INGEST_DUPLICATE"})
                continue
            from sqlalchemy import select
            from max_postiz_agent.db import Material
            with core.db.session() as session:
                material = session.scalars(select(Material).where(
                    Material.source_id == proof["source_id"], Material.external_id == item.external_id,
                    Material.url == item.url, Material.title == item.title, Material.text == item.text,
                )).one()
                story_id = material.story_id
            job_info = _mark_hub_job_attempt(core, story_id=story_id, source_id=proof["source_id"], item=item)
            transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                             claim_id=claim["claim_id"], expected_state="claimed", state="bound",
                             details={"hub_job_id": job_info.get("job_id", "unavailable"),
                                      "material_id": job_info["material_id"], "story_id": story_id})
            claim_state = "bound"
            job_id = job_info.get("job_id")
            if job_info["state"] != "claimed":
                target_state = "review_required" if job_info["state"] == "review_required" else "blocked_unknown"
                transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                                 claim_id=claim["claim_id"], expected_state="bound", state=target_state,
                                 details={"error_code": "NEWS_PREPARE_EXISTING_HUB_STATE"})
                return _with_admission_warning({"state": target_state, "observation_id": observation_id},
                                               admission_warning)
            transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                             claim_id=claim["claim_id"], expected_state="bound", state="model_started")
            claim_state = "model_started"
            draft_id = core.edit_story("main", story_id)
            result = _verify_prepared_draft(
                core, draft_id, story_id, job_info["material_id"],
                russian_only=config["pipeline"]["translation"] == "none",
            )
            terminal = "completed" if result["state"] == "ready" else "review_required"
            _finish_hub_job(core, job_info["job_id"])
            transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                             claim_id=claim["claim_id"], expected_state="model_started", state=terminal,
                             details={"draft_id": draft_id, "draft_revision": result["draft_revision"],
                                      "draft_sha256": result["draft_sha256"], "result": result})
            claim_state = terminal
            return _with_admission_warning({"state": terminal, "observation_id": observation_id, **result},
                                           admission_warning)
        except Exception as exc:
            from news_prepare_claims import transition_claim
            try:
                # Keep both independent stores fenced; neither becomes retryable after an ambiguous call.
                with core.db.session.begin() as session:
                    from max_postiz_agent.db import Job
                    job = session.get(Job, job_id) if job_id else None
                    if job and job.state != "succeeded":
                        job.state = "blocked_unknown"
                blocked_details = {"error_code": _error_code(exc)}
                unrecorded_checks = [row for row in language_checks
                                     if row["model"] not in recorded_language_models]
                if unrecorded_checks:
                    blocked_details["language_checks"] = unrecorded_checks
                if claim_state == "claimed":
                    transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                                     claim_id=claim["claim_id"], expected_state="claimed",
                                     state="blocked_unknown", details=blocked_details)
                elif claim_state == "bound":
                    transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                                     claim_id=claim["claim_id"], expected_state="bound",
                                     state="blocked_unknown", details=blocked_details)
                elif claim_state == "model_started":
                    transition_claim(events, instance_id=instance_id, observation_id=observation_id,
                                     claim_id=claim["claim_id"], expected_state="model_started",
                                     state="blocked_unknown", details=blocked_details)
            except Exception:
                raise RuntimeError("NEWS_PREPARE_RECONCILIATION_FAILED") from None
            raise
    return _with_admission_warning(
        {"state": "no_candidate", "instance_id": instance_id, "profile_revision": profile_record["revision"]},
        admission_warning,
    )


def _check_new_prepare_admission(instance_id: str, profile: dict[str, Any]) -> dict[str, Any]:
    from storage_admission import check_storage_admission

    return check_storage_admission(
        "new_preparation", instance_id=instance_id, profile=profile.get("profile"),
    )


def _snapshot_admission_lock():
    from storage_admission import snapshot_admission_lock

    return snapshot_admission_lock()


def _with_admission_warning(result: dict[str, Any], decision: dict[str, Any] | None) -> dict[str, Any]:
    if decision is not None and decision.get("state") == "warning":
        result["storage_admission"] = {"state": "warning",
                                       "reason_code": decision["reason_code"],
                                       "policy_id": decision["policy_id"],
                                       "policy_revision": decision["policy_revision"]}
    return result


def _verify_prepared_draft(core, draft_id: str, story_id: str, material_id: str, *,
                           russian_only: bool = False) -> dict[str, Any]:
    from sqlalchemy import select
    from max_postiz_agent.config import fingerprint
    from max_postiz_agent.db import Draft, DraftRevision, Material
    from news_review_evidence import check_generation_rows, reprints_news_source

    with core.db.session() as session:
        draft = session.get(Draft, draft_id)
        if draft is None or draft.story_id != story_id or draft.config_id != core.settings.hash:
            raise ValueError("NEWS_PREPARE_DRAFT_SCOPE_INVALID")
        revision = session.scalars(select(DraftRevision).where(
            DraftRevision.draft_id == draft_id, DraftRevision.revision == draft.revision)).one()
        material = session.get(Material, material_id)
        if (revision.payload != draft.current or material is None or material.story_id != story_id
                or draft.current.get("source_ids") != [material_id]):
            raise ValueError("NEWS_PREPARE_DRAFT_HISTORY_INVALID")
        serialized = {column.name: getattr(material, column.name) for column in Material.__table__.columns}
        channel = core.settings.channel("main")
        checks = draft.current.get("checks", [])
        if russian_only and reprints_news_source(draft.current["body"], material.text):
            checks = [*checks, "NEWS_SOURCE_REPRINTED"]
        state = "ready" if (draft.state in {"review_pending", "approved"}
                            and draft.current.get("decision") == "accept"
                            and draft.current.get("checks") == [] and not checks) else "review_required"
        # Hub adds its checks after the model receives the candidate. Keep
        # those checks in the immutable draft hash, outside the model hash.
        candidate = {key: value for key, value in draft.current.items() if key != "checks"}
        check_generation_rows(session, core.settings, candidate, serialized, channel,
                              require_verified=state == "ready")
        return {"state": state, "draft_id": draft.id, "draft_revision": draft.revision,
                "draft_sha256": fingerprint(draft.current), "story_id": story_id,
                "material_id": material_id, "publishable": False,
                "quality_state": draft.current.get("decision"), "checks": checks}


def _finish_hub_job(core, job_id: str) -> None:
    from max_postiz_agent.db import Job

    with core.db.session.begin() as session:
        job = session.get(Job, job_id, with_for_update=True)
        if job is None or job.state != "blocked_unknown" or job.attempts != 1:
            raise ValueError("NEWS_PREPARE_HUB_CLAIM_CHANGED")
        job.state, job.error, job.owner, job.lease_until = "succeeded", None, None, 0


def _error_code(exc: Exception) -> str:
    value = getattr(exc, "code", None)
    if isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", value):
        return value
    return "NEWS_PREPARATION_INTERRUPTED_UNKNOWN"


def _report_worker_error(exc: Exception, *, phase: str, code: str | None = None) -> None:
    error = code or _error_code(exc)
    if error == "NEWS_PREPARATION_INTERRUPTED_UNKNOWN":
        trace = exc.__traceback__
        boundary_line = None
        while trace is not None:
            if trace.tb_frame.f_code.co_filename == __file__:
                boundary_line = trace.tb_lineno
            trace = trace.tb_next
        print(json.dumps({"phase": phase, "reason_code": error, "runner_line": boundary_line},
                         sort_keys=True), file=sys.stderr, flush=True)
    print(json.dumps({"state": "error", "code": error}, sort_keys=True), flush=True)


def _read_dsn(env_name: str) -> str:
    return _read_secret_file(env_name)


def _safe_result(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {"state": "unknown"}
    keys = ("state", "instance_id", "profile_revision", "observation_id", "draft_id",
            "draft_revision", "draft_sha256", "story_id", "material_id", "publishable",
            "quality_state", "checks", "error_code")
    result = {key: value[key] for key in keys if key in value}
    if (not isinstance(result.get("state"), str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", result["state"])):
        return {"state": "unknown"}
    if "error_code" in result and (not isinstance(result["error_code"], str)
                                   or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,127}", result["error_code"])):
        result.pop("error_code")
    return result


def _translation_mode_block_reason(profile: dict[str, Any], runtime_mode: str) -> str | None:
    """Fail closed when RU pass-through config and the worker image disagree."""
    pipeline = profile.get("pipeline", {})
    if runtime_mode == "none":
        if (profile.get("profile") != "news" or profile.get("topics", {}).get("languages") != ["ru"]
                or pipeline != {"translation": "none", "independent_review": "required"}):
            return "NEWS_RU_NO_TRANSLATION_PROFILE_REQUIRED"
    elif pipeline.get("translation") == "none":
        return "NEWS_RU_NO_TRANSLATION_RUNTIME_REQUIRED"
    return None


def _language_check_receipt(result: Any, usage: Any, *, expected_model: str,
                            context: dict[str, Any]) -> dict[str, Any]:
    """Validate and redact one independent model's language classification receipt."""
    from max_postiz_agent.config import fingerprint

    if (not isinstance(result, dict) or set(result) != {"language", "confidence", "reason_code"}
            or result.get("language") not in {"ru", "non_ru", "mixed", "uncertain"}
            or type(result.get("confidence")) not in (int, float)
            or not math.isfinite(result["confidence"]) or not 0 <= result["confidence"] <= 1):
        raise RuntimeError("NEWS_LANGUAGE_CLASSIFICATION_INVALID")
    reason_codes = {"ru": "RU_CONFIRMED", "non_ru": "NON_RUSSIAN",
                    "mixed": "MIXED", "uncertain": "UNCERTAIN"}
    if result.get("reason_code") != reason_codes[result["language"]]:
        raise RuntimeError("NEWS_LANGUAGE_CLASSIFICATION_INVALID")
    if (not isinstance(usage, dict) or usage.get("model") != expected_model
            or usage.get("context_sha256") != fingerprint(context)
            or usage.get("result_sha256") != fingerprint(result)):
        raise RuntimeError("NEWS_LANGUAGE_EVIDENCE_INVALID")
    completion = usage.get("native_completion")
    names = {"intent.json", "session.json", "create.json", "create.raw", "response.json",
             "response.raw", "validated.json"}
    if (not isinstance(completion, dict)
            or set(completion) != {"contract", "directory", "prompt_sha256", "text_sha256", "files"}
            or completion.get("contract") != "opencode-completed-generation-v1"
            or not isinstance(completion.get("directory"), str)
            or not re.fullmatch(r"data/opencode-requests/[0-9a-f-]{36}", completion["directory"])
            or any(not isinstance(completion.get(key), str)
                   or not re.fullmatch(r"[a-f0-9]{64}", completion[key])
                   for key in ("prompt_sha256", "text_sha256"))
            or not isinstance(completion.get("files"), dict) or set(completion["files"]) != names
            or any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value)
                   for value in completion["files"].values())):
        raise RuntimeError("NEWS_LANGUAGE_EVIDENCE_INVALID")
    return {"language": result["language"], "confidence": result["confidence"],
            "reason_code": result["reason_code"], "model": expected_model,
            "context_sha256": usage["context_sha256"], "result_sha256": usage["result_sha256"],
            "native_completion": completion}


def _status_path() -> Path:
    return Path(os.environ.get("EDITORIAL_PREPARE_STATUS_FILE", "/tmp/news-prepare-status.json"))  # noqa: S108


def _write_worker_status(phase: str, *, core=None) -> None:
    valid_phases = _STATUS_PHASES | {"model_call_started", "model_call_completed", "model_call_failed"}
    if phase not in valid_phases:
        raise RuntimeError("EDITORIAL_PREPARE_STATUS_INVALID")
    path = _status_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise RuntimeError("EDITORIAL_PREPARE_STATUS_INVALID")
    with _STATUS_LOCK:
        if core is not None:
            backend_pid = getattr(core, "editorial_leader_backend_pid", None)
        else:
            try:
                current = json.loads(path.read_bytes())
                backend_pid = current.get("backend_pid")
                consecutive_errors = current.get("consecutive_errors", 0)
            except (OSError, ValueError, TypeError):
                raise RuntimeError("EDITORIAL_PREPARE_STATUS_INVALID") from None
        if core is not None:
            consecutive_errors = 0
        elif phase == "cycle_complete":
            consecutive_errors = 0
        elif phase in {"cycle_error", "configuration_blocked"}:
            consecutive_errors += 1
        if type(backend_pid) is not int or backend_pid <= 0:
            raise RuntimeError("EDITORIAL_PREPARE_STATUS_INVALID")
        if type(consecutive_errors) is not int or consecutive_errors < 0:
            raise RuntimeError("EDITORIAL_PREPARE_STATUS_INVALID")
        payload = json.dumps({"version": "0.15.28", "backend_pid": backend_pid,
                              "phase": phase, "timestamp": time.time(),
                              "consecutive_errors": consecutive_errors},
                             sort_keys=True, separators=(",", ":")).encode()
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())


def _status_is_fresh(payload: object, *, now: float, max_age: int) -> bool:
    valid_phases = _STATUS_PHASES | {"model_call_started", "model_call_completed", "model_call_failed"}
    if (not isinstance(payload, dict)
            or set(payload) != {"version", "backend_pid", "phase", "timestamp", "consecutive_errors"}
            or payload.get("version") != "0.15.28"
            or type(payload.get("backend_pid")) is not int or payload["backend_pid"] <= 0
            or payload.get("phase") not in valid_phases
            or type(payload.get("consecutive_errors")) is not int or payload["consecutive_errors"] < 0
            or type(payload.get("timestamp")) not in (int, float)
            or not math.isfinite(payload["timestamp"])):
        return False
    age = now - payload["timestamp"]
    return 0 <= age <= max_age


def _status_is_healthy(payload: object, *, max_consecutive_errors: int = 3) -> bool:
    return (isinstance(payload, dict)
            and payload.get("phase") != "configuration_blocked"
            and type(payload.get("consecutive_errors")) is int
            and 0 <= payload["consecutive_errors"] < max_consecutive_errors)


def _healthcheck(root: Path) -> bool:
    path = _status_path()
    try:
        if path.is_symlink() or not path.is_file():
            return False
        payload = json.loads(path.read_bytes())
        try:
            max_age = int(os.environ.get("EDITORIAL_PREPARE_PROGRESS_MAX_AGE_SECONDS", "1200"))
        except ValueError:
            return False
        if not 120 <= max_age <= 3600 or not _status_is_fresh(payload, now=time.time(), max_age=max_age):
            return False
        try:
            max_consecutive_errors = int(os.environ.get("EDITORIAL_PREPARE_MAX_CONSECUTIVE_ERRORS", "3"))
        except ValueError:
            return False
        if not 1 <= max_consecutive_errors <= 10 or not _status_is_healthy(
                payload, max_consecutive_errors=max_consecutive_errors):
            return False
        pid = payload["backend_pid"]
        from max_postiz_agent.config import Settings
        from sqlalchemy.engine import make_url
        import psycopg

        settings = Settings.load(root)
        _safe_identifier(settings.app.get("database_url_env"), code="EDITORIAL_DATABASE_ENV_INVALID")
        database_url = make_url(_read_secret_file("EDITORIAL_HUB_DATABASE_URL_FILE"))
        dsn = database_url.set(drivername="postgresql").render_as_string(hide_password=False)
        lock_name = "max-postiz:news-prepare-leader:v1"
        with psycopg.connect(dsn, connect_timeout=3) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory' AND pid=%s "
                "AND database=(SELECT oid FROM pg_database WHERE datname=current_database()) "
                "AND classid=((hashtextextended(%s,0) >> 32) & 4294967295)::oid "
                "AND objid=(hashtextextended(%s,0) & 4294967295)::oid "
                "AND objsubid=1 AND granted)", (pid, lock_name, lock_name))
            return cursor.fetchone() == (True,)
    except Exception:
        return False


def _require_scoped_control_reader(connection, instance_id: str) -> None:
    """Bind the registry reader to the isolated profile before looking up candidates."""
    from registry import RegistryError, metrics_role_name

    connection.read_only = True
    with connection.cursor() as cursor:
        if connection.autocommit:
            cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        cursor.execute(
            "SELECT session_user=current_user, current_user::text, "
            "editorial_control.current_instance_id(), "
            "NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls) "
            "FROM pg_catalog.pg_roles WHERE rolname=current_user"
        )
        if cursor.fetchone() != (True, metrics_role_name(instance_id), instance_id, True):
            raise RegistryError("NEWS_PREPARE_CONTROL_READER_INVALID")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path,
                        default=Path(os.environ.get("EDITORIAL_SETTINGS_ROOT", "/etc/editorial")))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--healthcheck", action="store_true")
    parser.add_argument("--tick-seconds", type=int,
                        default=int(os.environ.get("EDITORIAL_PREPARE_TICK_SECONDS", "5")))
    args = parser.parse_args(argv)
    try:
        _require_exact_base()
        if args.healthcheck:
            healthy = _healthcheck(args.root)
            print(json.dumps({"state": "ready" if healthy else "not_ready", "version": "0.15.28"},
                             sort_keys=True))
            return 0 if healthy else 1
        instance_id = os.environ.get("EDITORIAL_INSTANCE_ID", "")
        if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
            raise RuntimeError("EDITORIAL_INSTANCE_ID_INVALID")
        if type(args.tick_seconds) is not int or not 5 <= args.tick_seconds <= 300:
            raise RuntimeError("EDITORIAL_PREPARE_TICK_INVALID")
        control_dsn = _read_dsn("EDITORIAL_CONTROL_DSN_FILE")
        news_dsn = _read_dsn("EDITORIAL_NEWS_DSN_FILE")
        import psycopg
        with psycopg.connect(control_dsn, connect_timeout=5) as control:
            _require_scoped_control_reader(control, instance_id)
        _wait_for_opencode(args.root, int(os.environ.get("EDITORIAL_OPENCODE_STARTUP_TIMEOUT_SECONDS", "180")))
        core = build_core(args.root)
    except Exception as exc:
        if "core" in locals():
            core.close()
        _report_worker_error(exc, phase="startup")
        return 1

    stop = threading.Event()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        signal.signal(signal.SIGINT, lambda *_: stop.set())
    code = 0
    try:
        with role_leadership(core, "news-prepare") as acquired:
            if not acquired:
                print(json.dumps({"state": "blocked", "code": "EDITORIAL_PREPARE_LEADER_EXISTS"}), flush=True)
                return 75
            _write_worker_status("leader_acquired", core=core)
            while not stop.is_set():
                try:
                    core.editorial_leader_check()
                    # The registry reads run before inference. Close each
                    # statement transaction so DDL and maintenance are not held up.
                    with psycopg.connect(control_dsn, connect_timeout=5, autocommit=True) as control, psycopg.connect(
                            news_dsn, connect_timeout=5, autocommit=True) as events:
                        if len({control.info.dbname, events.info.dbname, core.db.engine.url.database}) != 3:
                            raise RuntimeError("NEWS_PREPARE_DATABASES_NOT_ISOLATED")
                        _require_scoped_control_reader(control, instance_id)
                        result = prepare_one(core, control, events, instance_id=instance_id)
                    if result.get("state") == "blocked_configuration":
                        _write_worker_status("configuration_blocked")
                        print(json.dumps({"state": "error", **_safe_result(result)}, sort_keys=True,
                                         separators=(",", ":")), flush=True)
                        return 78
                    _write_worker_status("cycle_complete")
                    print(json.dumps({"state": "ok", **_safe_result(result)}, sort_keys=True,
                                     separators=(",", ":")), flush=True)
                except Exception as exc:
                    error = _error_code(exc)
                    try:
                        _write_worker_status("cycle_error")
                    except Exception:
                        error = "NEWS_PREPARE_STATUS_WRITE_FAILED"
                    _report_worker_error(exc, phase="cycle", code=error)
                    code = 1
                if args.once:
                    return code
                stop.wait(args.tick_seconds)
    except Exception as exc:
        _report_worker_error(exc, phase="leadership")
        code = 1
    finally:
        core.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
