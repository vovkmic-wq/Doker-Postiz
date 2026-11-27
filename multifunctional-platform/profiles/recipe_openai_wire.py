"""Verify a bounded OpenAI Chat response and reproduce the final assistant text from exact SSE bytes."""

import json
import re
from datetime import datetime, timezone
from hashlib import sha256

from max_postiz_agent.adapters import _session_json


SSE = "opencode-2.0.17-openai-sse-v1"


TEMPLATE_SHA256 = "7f94eb785e85fdc2d760a70b27e8072134c226372019f333a8bf0cfea5ae9086"


def system_prefix(profile, sid, created):
    template = profile["system_template"]
    if (
        sha256(template.encode()).hexdigest() != TEMPLATE_SHA256
        or not re.fullmatch(r"ses[a-zA-Z0-9_-]+", sid)
        or template.count("<SESSION>") != 1
        or template.count("<DATE>") != 1
    ):
        raise ValueError("RECIPE_PROVIDER_TEMPLATE_UNCONFIRMED")
    moment = datetime.fromisoformat(created.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError("RECIPE_PROVIDER_SESSION_CLOCK_INVALID")
    moment = moment.astimezone(timezone.utc)
    day = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[moment.weekday()]
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[moment.month - 1]
    date = f"{day} {month} {moment.day:02d} {moment.year}"
    return [{"role": "system", "content": template.replace("<SESSION>", sid).replace("<DATE>", date)}]


def expected_request(profile, prompt, budget, *, sid=None, created=None):
    stream = profile.get("wire") == SSE
    if set(profile) != (
        {"model", "system_template", "session_actor", "parameters", "wire", "options"}
        if stream
        else {"model", "prefix_messages", "parameters"}
    ):
        raise ValueError("RECIPE_PROVIDER_WIRE_PROFILE_INVALID")
    parameters = profile["parameters"]
    if set(parameters) - {"seed", "temperature", "top_p", "top_k"} or any(
        parameters.get(k) != v for k, v in budget.items() if k in {"temperature", "seed"}
    ):
        raise ValueError("RECIPE_PROVIDER_PARAMETERS_INVALID")
    prefix = system_prefix(profile, sid, created) if stream else profile["prefix_messages"]
    if any(
        set(m) != {"role", "content"}
        or m["role"] not in {"system", "developer"}
        or not isinstance(m["content"], str)
        for m in prefix
    ):
        raise ValueError("RECIPE_PROVIDER_PREFIX_INVALID")
    options = profile.get("options", {})
    if stream and (not prefix or options != {"store": False, "stream_options": {"include_usage": True}}):
        raise ValueError("RECIPE_PROVIDER_STREAM_OPTIONS_INVALID")
    return {
        **options,
        **parameters,
        "model": profile["model"],
        "messages": [*prefix, {"role": "user", "content": prompt}],
        "max_tokens": budget["max_output_tokens"],
        "stream": stream,
    }


def response_message(raw, *, streaming):
    if not streaming:
        return _session_json(raw)
    body = raw.decode("utf8").replace("\r\n", "\n")
    if "\r" in body:
        raise ValueError("RECIPE_PROVIDER_SSE_ENCODING")
    identifier = model = None
    parts = []
    stopped = done = role_seen = usage_seen = False
    for event in body.split("\n\n"):
        if not event.strip():
            continue
        if done:
            raise ValueError("RECIPE_PROVIDER_SSE_AFTER_DONE")
        fields = []
        for line in event.splitlines():
            if line.startswith(":"):
                continue
            if not line.startswith("data:"):
                raise ValueError("RECIPE_PROVIDER_SSE_FIELD")
            fields.append(line[5:].lstrip(" "))
        if not fields:
            continue
        data = "\n".join(fields)
        if data == "[DONE]":
            if not stopped:
                raise ValueError("RECIPE_PROVIDER_SSE_PREMATURE_DONE")
            done = True
            continue
        obj = json.loads(data)
        if (
            obj.get("object") != "chat.completion.chunk"
            or not isinstance(obj.get("id"), str)
            or not obj["id"]
            or not isinstance(obj.get("model"), str)
        ):
            raise ValueError("RECIPE_PROVIDER_SSE_CHUNK")
        if identifier is None:
            identifier, model = obj["id"], obj["model"]
        if (identifier, model) != (obj["id"], obj["model"]):
            raise ValueError("RECIPE_PROVIDER_SSE_ID_CHANGED")
        choices = obj.get("choices")
        if choices == [] and stopped and not usage_seen and isinstance(obj.get("usage"), dict):
            usage_seen = True
            continue
        if stopped or not isinstance(choices, list) or len(choices) != 1 or choices[0].get("index") != 0:
            raise ValueError("RECIPE_PROVIDER_SSE_CHOICES")
        choice = choices[0]
        delta = choice["delta"]
        if not isinstance(delta, dict) or set(delta) - {"content", "role", "reasoning_content"}:
            raise ValueError("RECIPE_PROVIDER_SSE_DELTA_INVALID")
        if "role" in delta:
            if role_seen or delta["role"] != "assistant":
                raise ValueError("RECIPE_PROVIDER_SSE_ROLE")
            role_seen = True
        if "content" in delta and delta["content"] is not None:
            if not isinstance(delta["content"], str):
                raise ValueError("RECIPE_PROVIDER_SSE_CONTENT")
            parts.append(delta["content"])
        if choice.get("finish_reason") is not None:
            if choice["finish_reason"] != "stop":
                raise ValueError("RECIPE_PROVIDER_SSE_INCOMPLETE")
            stopped = True
    text = "".join(parts)
    if not done or not stopped or not role_seen or not text.strip():
        raise ValueError("RECIPE_PROVIDER_SSE_INCOMPLETE")
    return {
        "id": identifier,
        "model": model,
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
    }
