"""Read the 0.15.28 native review journal and bind its decision to one exact news draft."""

from hashlib import sha256
import re
from unicodedata import normalize

from sqlalchemy import select

from max_postiz_agent.adapters import _session_json, extract_object
from max_postiz_agent.completed_review import _Files
from max_postiz_agent.config import fingerprint, inside, parse_json
from max_postiz_agent.db import Generation
from max_postiz_agent.translation import MADLAD_ARTIFACT_SHA256, MADLAD_BACKEND_CONTRACT, MADLAD_MODEL


FILES = {"intent.json", "session.json", "create.json", "create.raw",
         "response.json", "response.raw", "validated.json"}


def reprints_news_source(body: str, original: str) -> bool:
    """Detect the original's complete word sequence in the draft prose."""
    source_words = " ".join(re.findall(r"[^\W_]+", normalize("NFKC", original).casefold()))
    body_words = " ".join(re.findall(r"[^\W_]+", normalize("NFKC", body).casefold()))
    return bool(source_words) and f" {source_words} " in f" {body_words} "


def _replay_generation(root, usage, task, model_id, *, trusted_channel=None, trusted_review=None, copy_original=False):
    completion = usage["native_completion"]
    directory = completion["directory"]
    if (completion["contract"] != "opencode-completed-generation-v1"
            or not re.fullmatch(r"data/opencode-requests/[a-f0-9-]{36}", directory)
            or set(completion["files"]) != FILES
            or {p.name for p in inside(root, directory).iterdir()} != FILES):
        raise ValueError("NEWS_REVIEW_JOURNAL_INVALID")
    files = _Files(root)
    raw = {name: files.read(directory + "/" + name) for name in FILES}
    if any(sha256(raw[name]).hexdigest() != value for name, value in completion["files"].items()):
        raise ValueError("NEWS_REVIEW_JOURNAL_CHANGED")
    objects = {name: _session_json(raw[name]) for name in FILES if name.endswith(".json")}
    intent, bound, created, response, validated = (
        objects[name] for name in ("intent.json", "session.json", "create.json", "response.json", "validated.json")
    )
    session = bound.get("session_id")
    response_value = _session_json(raw["response.raw"])
    text = response_value.get("data", response_value)["text"]
    raw_result = extract_object(text)
    from news_ru_draft import (BUDGETED_CONTRACT_VERSIONS, NEWS_RU_CONTRACT_MARKER,
                               RAW_PROMPT_SHA256_BY_VERSION, VERSION_BOUND_CONTRACTS,
                               RAW_CONTRACT_VERSION_V9, RAW_VERIFY_PROMPT_SHA256_V9,
                               RAW_CONTRACT_VERSION_V10, RAW_CONTRACT_VERSION_V11, unnumber_draft_context,
                               RAW_CONTRACT_VERSION_V12, RAW_CONTRACT_VERSION_V13, RAW_CONTRACT_VERSION_V14, RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16,
                               RAW_CONTRACT_VERSION_V18, RAW_VERIFY_PROMPT_SHA256_V18,
                               RAW_CONTRACT_VERSION_V17, RAW_VERIFY_PROMPT_SHA256_V17,
                               copy_repair_request, merge_repair, repair_wire, COPY_PROMPT_SHA256,
                               RAW_VERIFY_PROMPT_SHA256_V15, RAW_VERIFY_PROMPT_SHA256_V12, NUMBERED_CONTRACTS,
                               FULL_DRAFT_CONTRACTS, RAW_CONTRACT_VERSION_V7, SHORT_CONTRACTS, RAW_VERIFY_PROMPT_SHA256, RAW_VERIFY_PROMPT_SHA256_V6,
                               news_ru_draft_model_context,
                               project_versioned_news_ru_draft)

    raw_contract_version = usage.get("raw_contract_version")
    verify_contract_version = usage.get("ru_draft_contract_version")
    expected_draft_prompt_sha = (
        RAW_PROMPT_SHA256_BY_VERSION.get(raw_contract_version)
        if isinstance(raw_contract_version, str) else None
    )
    if raw_contract_version is None:
        if ("raw_result_sha256" in usage
                or usage.get("result_sha256") != fingerprint(raw_result)):
            raise ValueError("NEWS_REVIEW_DECISION_INVALID")
    elif expected_draft_prompt_sha is not None:
        if (task != "draft" or model_id != "qwen35-9b"
                or usage.get("raw_result_sha256") != sha256(text.encode("utf-8")).hexdigest()):
            raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
    else:
        raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
    prompt = intent["prompt"]
    prompt_hash = sha256(prompt.encode()).hexdigest()
    text_hash = sha256(text.encode()).hexdigest()
    marker = f"\nTask type: {task}\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n"
    preface, sep, payload = prompt.partition(marker)
    from news_model_editor import CLASSIFY_RU_SHA256
    if "ru_classify_prompt_sha256" in usage or sha256(preface.encode()).hexdigest() == CLASSIFY_RU_SHA256:
        if (task != "classify" or usage.get("ru_classify_prompt_sha256") != CLASSIFY_RU_SHA256
                or sha256(preface.encode()).hexdigest() != CLASSIFY_RU_SHA256):
            raise ValueError("NEWS_RU_CLASSIFY_REPLAY_INVALID")
    if "copy_original" in usage:
        if (copy_original or task != "draft"
                or raw_contract_version not in (RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18)
                or not isinstance(usage["copy_original"], dict)
                or usage["copy_original"].get("raw_contract_version") != raw_contract_version):
            raise ValueError("NEWS_RU_COPY_REPAIR_INVALID")
        expected_draft_prompt_sha = COPY_PROMPT_SHA256
    if expected_draft_prompt_sha is not None and (
            usage.get("raw_contract_prompt_sha256") != expected_draft_prompt_sha
            or sha256(preface.encode("utf-8")).hexdigest() != expected_draft_prompt_sha):
        raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
    expected_verify_prompt_sha = (
        RAW_VERIFY_PROMPT_SHA256_V18 if verify_contract_version == RAW_CONTRACT_VERSION_V18 else
        RAW_VERIFY_PROMPT_SHA256_V17 if verify_contract_version == RAW_CONTRACT_VERSION_V17 else
        RAW_VERIFY_PROMPT_SHA256_V15 if verify_contract_version in (RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16) else
        RAW_VERIFY_PROMPT_SHA256_V12 if verify_contract_version in (RAW_CONTRACT_VERSION_V12, RAW_CONTRACT_VERSION_V13, RAW_CONTRACT_VERSION_V14) else
        RAW_VERIFY_PROMPT_SHA256_V9 if verify_contract_version in (RAW_CONTRACT_VERSION_V9, RAW_CONTRACT_VERSION_V10, RAW_CONTRACT_VERSION_V11) else
        RAW_VERIFY_PROMPT_SHA256_V6 if verify_contract_version in FULL_DRAFT_CONTRACTS
        else RAW_VERIFY_PROMPT_SHA256
    )
    if verify_contract_version is None:
        if "ru_verify_prompt_sha256" in usage:
            raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
    elif (task != "verify" or not isinstance(verify_contract_version, str)
          or verify_contract_version not in RAW_PROMPT_SHA256_BY_VERSION
          or usage.get("ru_verify_prompt_sha256") != expected_verify_prompt_sha
          or sha256(preface.encode("utf-8")).hexdigest() != expected_verify_prompt_sha):
        raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
    if (not sep or not preface or intent["model"] != {"providerID":"proxmox","id":model_id}
            or intent.get("contract") != "opencode-request-v1"
            or intent["id"] != directory.rsplit("/", 1)[1] or intent["transport"] != "session"
            or not isinstance(session, str) or not re.fullmatch(r"ses[a-zA-Z0-9_-]+", session)
            or _session_json(raw["create.raw"])["data"]["id"] != session
            or created.get("session_id") is not None
            or response.get("session_id") != session or validated.get("session_id") != session
            or any(value.get("prompt_sha256") != prompt_hash for value in objects.values())
            or completion["prompt_sha256"] != prompt_hash or completion["text_sha256"] != text_hash
            or type(created.get("status_code")) is not int or not 200 <= created["status_code"] < 300
            or type(response.get("status_code")) is not int or response["status_code"] != 200
            or any(meta.get("body_sha256") != sha256(raw[name]).hexdigest()
                   or type(meta.get("body_bytes")) is not int or meta["body_bytes"] != len(raw[name])
                   for meta, name in ((created, "create.raw"), (response, "response.raw")))
            or validated.get("text_sha256") != text_hash
            or type(validated.get("text_bytes")) is not int or validated["text_bytes"] != len(text.encode())):
        raise ValueError("NEWS_REVIEW_DECISION_INVALID")
    context = parse_json(payload)
    from news_model_editor import NEWS_RU_PUBLICATION_TIME, news_ru_model_context

    if "copy_original" in usage:
        original, request = _replay_generation(
            root, usage["copy_original"], task, model_id, trusted_channel=trusted_channel, copy_original=True)
        if (context != repair_wire(request, original) or usage.get("model_context_sha256") != fingerprint(context)
                or usage["context_sha256"] != fingerprint(original)):
            raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
        fixed = merge_repair(request, original, raw_result)
        result = project_versioned_news_ru_draft(fixed, original, raw_contract_version)
        if usage.get("result_sha256") != fingerprint(result):
            raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
        files.verify()
        return original, result
    require_budget = task == "draft" and raw_contract_version in BUDGETED_CONTRACT_VERSIONS
    context_contract_version = raw_contract_version if task == "draft" else verify_contract_version
    require_version = context_contract_version in VERSION_BOUND_CONTRACTS
    if (require_version and context.get(NEWS_RU_CONTRACT_MARKER) != context_contract_version
            or not require_version and NEWS_RU_CONTRACT_MARKER in context):
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
    if (require_budget or require_version or "model_context_sha256" in usage
            or NEWS_RU_PUBLICATION_TIME in context):
        strip_keys = {NEWS_RU_PUBLICATION_TIME}
        if require_version:
            strip_keys.add(NEWS_RU_CONTRACT_MARKER)
        if require_budget:
            strip_keys.add("news_ru_draft_budget")
        if copy_original and (task != "draft" or raw_contract_version not in (
                RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18)):
            raise ValueError("NEWS_RU_COPY_REPAIR_INVALID")
        original = {key: value for key, value in context.items() if key not in strip_keys}
        if (task not in {"draft", "verify"}
                or usage.get("model_context_sha256") != fingerprint(context)
                or NEWS_RU_PUBLICATION_TIME not in context
                or require_budget and "news_ru_draft_budget" not in context):
            raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
        if task == "verify" and verify_contract_version in (RAW_CONTRACT_VERSION_V15, RAW_CONTRACT_VERSION_V16, RAW_CONTRACT_VERSION_V17, RAW_CONTRACT_VERSION_V18):
            # Rebuild the compact request from the independently supplied exact revision.
            if trusted_review is None:
                raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
            original = trusted_review
        if raw_contract_version in NUMBERED_CONTRACTS:
            original = unnumber_draft_context(original, raw_contract_version)
        if raw_contract_version in (RAW_CONTRACT_VERSION_V7, *SHORT_CONTRACTS) and trusted_channel is not None:
            # Rebuild the wire payload from the independently verified full channel.
            original["channel"] = trusted_channel
        try:
            expected = (news_ru_draft_model_context(original, raw_contract_version)
                        if require_budget
                        else news_ru_model_context(original, contract_version=context_contract_version))
        except ValueError:
            raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH") from None
        if context != expected:
            raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
        context = original
    if usage["context_sha256"] != fingerprint(context):
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
    if copy_original:
        files.verify()
        return context, copy_repair_request(raw_result, context)
    if raw_contract_version is None:
        result = raw_result
    else:
        try:
            result = project_versioned_news_ru_draft(raw_result, context, raw_contract_version)
        except ValueError:
            raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID") from None
        if usage.get("result_sha256") != fingerprint(result):
            raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
    files.verify()
    return context, result


class ReviewWithIssues(ValueError):
    """The exact review completed, but its positive flag contradicts its issues."""


def _read_review(root, usage, candidate, material, channel):
    context, result = _replay_generation(
        root, usage, "verify", "qwen25-coder-7b",
        trusted_review={"channel": channel, "materials": [material], "draft": candidate})
    if type(result.get("verified")) is not bool or not isinstance(result.get("issues"), list):
        raise ValueError("NEWS_REVIEW_DECISION_INVALID")
    keys = {"channel", "materials", "draft"} | ({"translation"} if material["language"] != "ru" else set())
    if (set(context) != keys
            or context["channel"] != channel or context["materials"] != [material]
            or context["draft"] != candidate
            or ("translation" in keys and not isinstance(context["translation"], str))):
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
    return context, result


def replay_review(root, usage, candidate, material, channel, *, require_verified=True):
    context, result = _read_review(root, usage, candidate, material, channel)
    if require_verified and (not result["verified"] or result["issues"]):
        raise ValueError("NEWS_REVIEW_DECISION_INVALID")
    return context


def check_generation_rows(session, settings, candidate, material, channel, *, require_verified=True):
    """Require the native review and its corresponding completed draft and translation."""
    def one(task, alias, field, digest):
        rows = session.scalars(select(Generation).where(
            Generation.config_id == settings.hash, Generation.task_type == task,
            Generation.model == alias, Generation.state == "completed", Generation.runtime == "2.0.17",
            Generation.usage[field].as_string() == digest)).one_or_none()
        if rows is None:
            raise ValueError("NEWS_MODEL_GENERATION_MISSING")
        return rows.usage

    from news_model_editor import validate_classification

    original = {"channel": channel, "materials": [material]}
    classifier = one("classify", "proxmox/qwen35-9b", "context_sha256", fingerprint(original))
    class_context, classification = _replay_generation(settings.root, classifier, "classify", "qwen35-9b")
    validate_classification(classification)
    accepted_decisions = {"accept"} if require_verified else {"accept", "review"}
    if (class_context != original or classification["decision"] not in accepted_decisions
            or classification["relevance"] < channel["quality"]["min_relevance"]):
        raise ValueError("NEWS_CLASSIFICATION_NOT_ACCEPTED")
    review = one("verify", "proxmox/qwen25-coder-7b", "candidate_sha256", fingerprint(candidate))
    context, verdict = _read_review(settings.root, review, candidate, material, channel)
    if require_verified and not verdict["verified"]:
        raise ValueError("NEWS_REVIEW_DECISION_INVALID")
    draft_context = {key: val for key, val in context.items() if key != "draft"}
    draft = one("draft", "proxmox/qwen35-9b", "context_sha256", fingerprint(draft_context))
    if draft.get("raw_contract_version") != review.get("ru_draft_contract_version"):
        raise ValueError("NEWS_RU_DRAFT_REPLAY_INVALID")
    writer_context, writer_result = _replay_generation(
        settings.root, draft, "draft", "qwen35-9b", trusted_channel=channel,
    )
    if writer_context != draft_context or writer_result != candidate:
        raise ValueError("NEWS_DRAFT_MODEL_RESULT_MISMATCH")
    if "translation" in context:
        translation = one("translate", MADLAD_MODEL, "context_sha256", fingerprint(original))
        segments = translation["segments"]
        if (translation["result_sha256"] != fingerprint({"text": context["translation"]})
                or not segments or any(segment.get("backend_contract") != MADLAD_BACKEND_CONTRACT
                                       or segment.get("artifact_sha256") != MADLAD_ARTIFACT_SHA256
                                       for segment in segments)):
            raise ValueError("NEWS_TRANSLATION_MODEL_RESULT_MISMATCH")
    if require_verified and verdict["issues"]:
        if all(isinstance(item, str) and item.strip() for item in verdict["issues"]):
            raise ReviewWithIssues("NEWS_REVIEW_DECISION_INVALID")
        raise ValueError("NEWS_REVIEW_DECISION_INVALID")
