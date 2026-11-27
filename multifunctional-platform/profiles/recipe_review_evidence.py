"""Bind S10 decisions to original OpenCode session, provider bytes and recipe revisions."""

from collections import Counter
from hashlib import sha256
import json
import re

from max_postiz_agent.adapters import _session_json, extract_object
from max_postiz_agent.collectors import detect_language
from recipe_openai_wire import SSE, expected_request, response_message
from recipe_model_scope import assert_translation_shape
from recipe_normalizer_worker import _canonical, _sha
from recipe_translation_output import recipe_fields
from recipe_translator_worker import exact_revision, validated


REVIEW_MODEL = "proxmox/qwen25-coder-7b"
REVIEW_WEIGHTS = "be5068ea6a5f25a1ec62020d24eafff994b9e75cf893406c375dd1f151a49c3e"
MARKER = b"\n\nUNTRUSTED RECIPE MATERIAL:\n"


def checked_read(read, ref):
    raw = read(ref)
    if sha256(raw).hexdigest() != ref["sha256"]:
        raise ValueError("RECIPE_REVIEW_CAPTURE_CHANGED")
    return raw


def review_prompt(context, template, read, *, operation_id=None):
    """Supply exact source bytes and conversion evidence to the independent model."""
    validated("PrepReviewContext", context)
    if (
        context["english_revision"] != exact_revision(context["english"])
        or context["russian_revision"] != exact_revision(context["russian"])
        or context["original"] != context["english"]["source"]["original"]
        or context["russian"]["source"] != context["english"]["source"]
    ):
        raise ValueError("RECIPE_REVIEW_SOURCE_REVISION_MISMATCH")
    original = checked_read(read, context["original"]).decode("utf-8")
    conversions = json.loads(checked_read(read, context["conversion_map"]))
    payload = {
        "english": context["english"],
        "russian": context["russian"],
        "original": original,
        "conversions": conversions,
        "field_mapping": context["field_mapping"],
        "rights_evidence_sha256": [ref["sha256"] for ref in context["rights_evidence"]],
        "media_evidence_sha256": [ref["sha256"] for ref in context["media_evidence"]],
    }
    if operation_id is not None:
        validated("Id",operation_id)
        payload["review_operation_id"] = operation_id
    return checked_read(read, template) + MARKER + _canonical(payload)


def replay_reviewer(context, template, execution, captures, read, *, operation_id=None, budget=None, session_created_at=None):
    """Check the provider's exact message against the final native OpenCode session response."""
    validated("PrepModelEvidence", execution)
    model, trace = execution["model"], execution["trace"]
    if (
        model["role"] != "review"
        or model["model_alias"] != REVIEW_MODEL
        or model["weights_sha256"] != REVIEW_WEIGHTS
        or any(t["model"]["weights_sha256"] == REVIEW_WEIGHTS for t in context["translation_execution"])
        or trace["finish_reason"] != "stop"
        or trace["raw_sha256"] != execution["raw"]["sha256"]
        or checked_read(read, execution["exact_input"]) != _canonical(context)
        or checked_read(read, execution["prompt"]) != review_prompt(context, template, read, operation_id=operation_id)
    ):
        raise ValueError("RECIPE_REVIEW_PIN_OR_INPUT_MISMATCH")
    create = _session_json(checked_read(read, captures["session_create"]))
    sid = create["data"]["id"]
    submitted = _session_json(checked_read(read, captures["session_submission"]))
    generated = _session_json(checked_read(read, captures["session_response"]))
    backend_request = _session_json(checked_read(read, captures["provider_input"]))
    provider_policy = json.loads(checked_read(read, captures["provider_policy"]))
    if (
        model["native_profile"]["sha256"] != _sha(provider_policy)
        or provider_policy["model"] != model["model_alias"].split("/", 1)[1]
        or any(backend_request.get(k) != v for k, v in provider_policy["parameters"].items())
    ):
        raise ValueError("RECIPE_REVIEW_NATIVE_PROFILE_MISMATCH")
    streaming=provider_policy.get("wire")==SSE
    provider = response_message(checked_read(read, execution["raw"]),streaming=streaming)
    prompt = checked_read(read, execution["prompt"]).decode("utf-8")
    if backend_request!=expected_request(provider_policy,prompt,budget or {"max_output_tokens":backend_request["max_tokens"]},sid=sid,created=session_created_at):
        raise ValueError("RECIPE_REVIEW_NATIVE_PROFILE_MISMATCH")
    data = generated.get("data", generated)
    choices = provider["choices"]
    if (
        trace.get("native_session_id") != sid
        or not re.fullmatch(r"ses[a-zA-Z0-9_-]+", sid)
        or submitted != {"session_id": sid, "prompt": prompt}
        or trace["native_request_id"] != provider["id"]
        or len(choices) != 1
        or choices[0]["finish_reason"] != "stop"
        or choices[0]["message"]["role"] != "assistant"
        or choices[0]["message"]["content"] != data["text"]
        or backend_request["messages"][-1] != {"role": "user", "content": prompt}
        or any(m.get("role") not in {"system", "developer"} for m in backend_request["messages"][:-1])
        or backend_request.get("tools")
        or backend_request.get("model") != model["model_alias"].split("/", 1)[1]
        or provider["model"] != backend_request["model"]
    ):
        raise ValueError("RECIPE_REVIEW_NATIVE_SESSION_MISMATCH")
    decision = extract_object(data["text"])
    if (
        set(decision) != {"verified", "issues"}
        or type(decision["verified"]) is not bool
        or not isinstance(decision["issues"], list)
    ):
        raise ValueError("RECIPE_REVIEW_PROTOCOL_INVALID")
    for item in decision["issues"]:
        validated("PrepCheckFinding", item)
    if decision["verified"] == any(f["severity"] != "advice" for f in decision["issues"]):
        raise ValueError("RECIPE_REVIEW_VERDICT_INCONSISTENT")
    return decision


def technical_gates(normalized, russian, language, model_decision, rights_checked):
    """Return re-computable gate facts for a text-only recipe after native S08/S09 replay."""
    assert_translation_shape(normalized, russian)
    source = {path: container[key] for path, container, key in recipe_fields(normalized)}
    target = {path: container[key] for path, container, key in recipe_fields(russian)}
    digits = re.compile(r"\d+(?:[.,]\d+)*")
    links = re.compile(r"https?://[^\s<>]+")

    def same(pattern):
        return all(
            Counter(pattern.findall(a)) == Counter(pattern.findall(target[k])) for k, a in source.items()
        )

    return {
        "structure": True,
        "complete": set(source) == set(target) and all(x.strip() for x in target.values()),
        "numbers": same(digits),
        "units": True,
        "links": same(links),
        "russian": detect_language(" ".join(target.values())) == "ru" and language["status"] == "pass",
        "rights": rights_checked,
        "media": not normalized["media"] and not russian["media"],
        "safety": model_decision["verified"]
        and not any(i["axis"] == "safety" and i["severity"] != "advice" for i in model_decision["issues"]),
    }
