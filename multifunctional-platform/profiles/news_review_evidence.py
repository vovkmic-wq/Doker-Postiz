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


def _replay_generation(root, usage, task, model_id):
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
    result = extract_object(text)
    prompt = intent["prompt"]
    prompt_hash = sha256(prompt.encode()).hexdigest()
    text_hash = sha256(text.encode()).hexdigest()
    marker = f"\nTask type: {task}\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n"
    preface, sep, payload = prompt.partition(marker)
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
            or type(validated.get("text_bytes")) is not int or validated["text_bytes"] != len(text.encode())
            or usage["result_sha256"] != fingerprint(result)):
        raise ValueError("NEWS_REVIEW_DECISION_INVALID")
    context = parse_json(payload)
    from news_model_editor import NEWS_RU_PUBLICATION_TIME, news_ru_model_context

    if "model_context_sha256" in usage or NEWS_RU_PUBLICATION_TIME in context:
        original = {key: value for key, value in context.items() if key != NEWS_RU_PUBLICATION_TIME}
        if (task not in {"draft", "verify"}
                or usage.get("model_context_sha256") != fingerprint(context)
                or NEWS_RU_PUBLICATION_TIME not in context):
            raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
        try:
            expected = news_ru_model_context(original)
        except ValueError:
            raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH") from None
        if context != expected:
            raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
        context = original
    if usage["context_sha256"] != fingerprint(context):
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
    files.verify()
    return context, result


def replay_review(root, usage, candidate, material, channel, *, require_verified=True):
    context, result = _replay_generation(root, usage, "verify", "qwen25-coder-7b")
    if (type(result.get("verified")) is not bool or not isinstance(result.get("issues"), list)
            or require_verified and (result["verified"] is not True or result["issues"])):
        raise ValueError("NEWS_REVIEW_DECISION_INVALID")
    keys = {"channel", "materials", "draft"} | ({"translation"} if material["language"] != "ru" else set())
    if (set(context) != keys
            or context["channel"] != channel or context["materials"] != [material]
            or context["draft"] != candidate
            or ("translation" in keys and not isinstance(context["translation"], str))):
        raise ValueError("NEWS_REVIEW_CONTEXT_MISMATCH")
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
    context = replay_review(settings.root, review, candidate, material, channel,
                            require_verified=require_verified)
    draft_context = {key: val for key, val in context.items() if key != "draft"}
    draft = one("draft", "proxmox/qwen35-9b", "context_sha256", fingerprint(draft_context))
    writer_context, writer_result = _replay_generation(settings.root, draft, "draft", "qwen35-9b")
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
