"""Native LanguageTool observation and immutable C09 replay for a single Russian recipe."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from urllib.parse import parse_qs

import httpx
from effect_executor import EffectExecutionError, begin_planned_effect
from max_postiz_agent.article_quality import ArticleQuality
from recipe_normalizer_worker import _canonical, _sha
from recipe_translation_output import recipe_fields
from recipe_translator_worker import exact_revision, validate_claim, validated


def language_input(recipe):
    if recipe["language"] != "ru":
        raise ValueError("RECIPE_RUSSIAN_TEXT_REQUIRED")
    return {
        "language": "ru-RU",
        "text": "\n".join(container[key] for _, container, key in recipe_fields(recipe)),
    }


def language_result(recipe, policy, input_ref, raw_ref, read):
    """Rebuild all LT matches, including UTF-16 offsets and every native suggestion."""
    exact = read(input_ref)
    raw = read(raw_ref)
    if (
        sha256(exact).hexdigest() != input_ref["sha256"]
        or sha256(raw).hexdigest() != raw_ref["sha256"]
        or json.loads(exact) != language_input(recipe)
    ):
        raise ValueError("RECIPE_LT_CAPTURE_MISMATCH")
    result = json.loads(raw)
    findings = []
    text_size = len(language_input(recipe)["text"].encode("utf-16-le")) // 2
    if not isinstance(result.get("matches"), list):
        raise ValueError("RECIPE_LT_MATCHES_UNAVAILABLE")
    for item in result["matches"]:
        found = {
            "rule_id": item["rule"]["id"],
            "category_id": item["rule"]["category"]["id"],
            "offset_utf16": item["offset"],
            "length_utf16": item["length"],
            "message": item["message"],
            "replacements": [rep["value"] for rep in item["replacements"]],
        }
        validated("PrepLanguageFinding", found)
        if found["offset_utf16"] + found["length_utf16"] > text_size:
            raise ValueError("RECIPE_LT_MATCH_RANGE_INVALID")
        findings.append(found)
    blocked = any(f["rule_id"] not in policy["advisory_rule_ids"] for f in findings)
    evidence = {
        "profile": policy_version(policy),
        "language": "ru-RU",
        "input": input_ref,
        "raw": raw_ref,
        "findings": findings,
        "status": "fail" if blocked else "pass",
    }
    validated("PrepLanguageEvidence", evidence)
    return evidence


def policy_version(policy):
    if (
        set(policy) != {"version", "advisory_rule_ids"}
        or not isinstance(policy["advisory_rule_ids"], list)
        or not all(isinstance(v, str) and v for v in policy["advisory_rule_ids"])
    ):
        raise ValueError("RECIPE_LANGUAGE_PROFILE_INVALID")
    return {"version": policy["version"], "sha256": _sha(policy)}


def sealed_language(step, task, input_ref):
    payload = task["payload"]
    return {
        "operation_id": step["operation_id"],
        "job_id": task["job_id"],
        "trace_id": task["trace_id"],
        "step": "language_check",
        "role": "S10",
        "exact_input": input_ref,
        "profile": payload["language_tool_profile"],
        "russian_revision": payload["context"]["russian_revision"],
        "budget": payload["budget"],
    }


class NativeLanguageTool(ArticleQuality):
    """Reuse the pinned ArticleQuality LanguageTool HTTP operation with raw response capture."""

    def __init__(self, url, client):
        self.spelling_url, self.spelling = url, client


def check_language(claim, *, worker, client, executor, assets, policy, url, transport=None):
    task = validate_claim(claim, "S10", worker)
    p = task["payload"]
    validated("PrepReviewInput", p)
    context = p["context"]
    if (
        client.role != "S10"
        or executor.role != "S10"
        or executor.identity != worker
        or policy_version(policy) != p["language_tool_profile"]
        or exact_revision(context["russian"]) != context["russian_revision"]
    ):
        raise ValueError("RECIPE_LT_SCOPE_MISMATCH")
    steps = [s for s in task["effect_plan"] if s["step"] == "language_check" and s["executor_role"] == "S10"]
    if len(steps) != 1 or steps[0]["executor_identity"] != worker:
        raise ValueError("RECIPE_LT_EFFECT_PLAN_INVALID")
    step = steps[0]
    exact = language_input(context["russian"])
    exact_bytes = _canonical(exact)
    if len(exact_bytes) > p["budget"]["max_input_bytes"]:
        raise ValueError("RECIPE_LT_INPUT_BUDGET")
    ref, _ = assets.save(step["operation_id"], "lt-input", exact_bytes)
    if _sha(sealed_language(step, task, ref)) != step["input_hash"]:
        raise ValueError("RECIPE_LT_SEALED_INPUT_MISMATCH")

    def invoke():
        deadline = datetime.fromisoformat(p["budget"]["deadline_at"].replace("Z", "+00:00"))
        timeout = (deadline - datetime.now(timezone.utc)).total_seconds()
        if timeout <= 0:
            raise ValueError("RECIPE_LT_DEADLINE_EXPIRED")
        captured = []

        def preflight(request):
            if (
                request.method != "POST"
                or request.url != httpx.URL(url)
                or parse_qs(request.content.decode()) != {k: [v] for k, v in exact.items()}
            ):
                raise ValueError("RECIPE_LT_NATIVE_INPUT_CHANGED")

        def save(response):
            content = response.read()
            if len(content) > p["budget"]["max_raw_bytes"]:
                raise ValueError("RECIPE_LT_RAW_BUDGET")
            captured.append(assets.save(step["operation_id"], "lt-response", content))

        with httpx.Client(
            timeout=min(600, timeout),
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            event_hooks={"request": [preflight], "response": [save]},
        ) as http:
            NativeLanguageTool(url, http)._spelling_matches(exact["text"])
        ((raw_ref, pin),) = captured
        language_result(context["russian"], policy, ref, raw_ref, assets.read)
        return {"outcome": {"state": "succeeded", "evidence": [raw_ref]}, "asset_pin_receipts": [pin]}

    try:
        permit, entry = begin_planned_effect(
            state_client=client, issuer_role="S10", claim=claim, effect_id=step["effect_id"]
        )
    except EffectExecutionError as exc:
        if exc.code != "EFFECT_ALREADY_SPENT":
            raise
    else:
        if (
            permit["grant_binding_id"] != claim["grant"]["binding_id"]
            or permit["resource_fence"] != claim["grant"]["resource_fence"]
        ):
            raise ValueError("RECIPE_LT_GRANT_MISMATCH")
        executor.run_once(
            permit=permit,
            plan_entry=entry,
            kind="inference",
            step="language_check",
            step_index=step["step_index"],
            execute=invoke,
        )
    inspected = client.post("state.inspect_effect", {k: step[k] for k in ("effect_id", "operation_id")})
    effect = inspected.get("effect", {})
    if (
        inspected.get("state") != "found"
        or effect.get("state") != "recorded"
        or effect.get("step") != "language_check"
        or effect.get("job_id") != task["job_id"]
        or effect.get("input_hash") != step["input_hash"]
        or effect.get("resource") != claim["grant"]["resource"]
        or effect.get("grant_binding_id") != claim["grant"]["binding_id"]
        or effect.get("resource_fence") != claim["grant"]["resource_fence"]
        or effect.get("outcome", {}).get("state") != "succeeded"
        or len(effect["outcome"]["evidence"]) != 1
    ):
        raise ValueError("RECIPE_LANGUAGE_CHECK_UNCONFIRMED")
    return language_result(context["russian"], policy, ref, effect["outcome"]["evidence"][0], assets.read)
