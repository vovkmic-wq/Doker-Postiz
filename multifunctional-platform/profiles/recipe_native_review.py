"""Fence native OpenCode session HTTP and the isolated Ministral provider independently."""

from datetime import datetime, timezone

import httpx
from max_postiz_agent.adapters import _session_json
from recipe_normalizer_worker import _canonical
from recipe_review_evidence import REVIEW_MODEL, REVIEW_WEIGHTS, checked_read
from recipe_openai_wire import SSE, expected_request, response_message
from recipe_reviewer_worker import review_step_hash


def checked_effect(request, permit, executor, step):
    inspected = executor.state.post(
        "state.inspect_effect", {k: permit[k] for k in ("effect_id", "operation_id")}
    )
    effect = inspected.get("effect", {})
    if (
        inspected.get("state") != "found"
        or effect.get("state") != "prepared"
        or effect.get("kind") != "inference"
        or effect.get("step") != step
        or effect.get("job_id") != request["job_id"]
        or any(
            effect.get(k) != permit[k]
            for k in (
                "effect_id",
                "operation_id",
                "executor_role",
                "executor_identity",
                "grant_binding_id",
                "resource_fence",
                "input_hash",
            )
        )
        or effect["executor_identity"] != executor.identity
        or effect["executor_role"] != executor.role
    ):
        raise ValueError("RECIPE_NATIVE_REVIEW_EFFECT_MISMATCH")
    entry = {
        k: effect[k]
        for k in (
            "effect_id",
            "kind",
            "step",
            "step_index",
            "operation_id",
            "input_hash",
            "executor_role",
            "executor_identity",
        )
    }
    if review_step_hash(request, entry) != entry["input_hash"]:
        raise ValueError("RECIPE_NATIVE_REVIEW_SEAL_MISMATCH")
    return entry


def capture_step(request, permit, executor, assets, step, invoke, *, preflight=None):
    entry = checked_effect(request, permit, executor, step)
    if preflight is not None:
        preflight()
    outcome = {}

    def run():
        raw_by_name, result = invoke()
        refs, pins = {}, []
        for name, raw in raw_by_name.items():
            if len(raw) > request["budget"]["max_raw_bytes"]:
                raise ValueError("RECIPE_NATIVE_REVIEW_CAPTURE_BUDGET")
            ref, pin = assets.save(entry["operation_id"], name, raw)
            refs[name] = ref
            pins.append(pin)
        manifest = {
            "contract": "recipe-review-capture-v1",
            "operation_id": entry["operation_id"],
            "step": step,
            "input_hash": entry["input_hash"],
            "captures": refs,
        }
        doc, pin = assets.save(entry["operation_id"], "manifest", _canonical(manifest))
        outcome.update(value=result, refs=refs)
        return {
            "outcome": {"state": "succeeded", "evidence": [doc, *refs.values()]},
            "asset_pin_receipts": [pin, *pins],
        }

    receipt = executor.run_once(
        permit=permit,
        plan_entry=entry,
        kind="inference",
        step=step,
        step_index=entry["step_index"],
        execute=run,
    )
    if receipt.get("state") != "applied" or receipt["effect"].get("outcome", {}).get("state") != "succeeded":
        raise ValueError("RECIPE_NATIVE_REVIEW_EFFECT_UNCONFIRMED")
    return outcome["value"], outcome["refs"]


def native_timeout(request, *, inference):
    deadline = datetime.fromisoformat(request["budget"]["deadline_at"].replace("Z", "+00:00"))
    time_left = (deadline - datetime.now(timezone.utc)).total_seconds()
    if time_left <= 0:
        raise ValueError("RECIPE_REVIEW_DEADLINE_EXPIRED")
    # C03 bounds this immutable S02 deadline to one hour. Reading a native generation
    # may take the remaining budget; establishing a connection/issuing a request stays short.
    control = min(10.0, time_left)
    return httpx.Timeout(control, read=min(3600.0, time_left) if inference else control)


def check_review_context(http, request):
    """Reserve the sealed output budget using the serving slot's own template and tokenizer."""
    origin = "http://ministral:8083"
    props = http.get(origin + "/props")
    props.raise_for_status()
    metadata = props.json()
    capacity = metadata.get("default_generation_settings", {}).get("n_ctx")
    if (
        metadata.get("model_alias") != request["model"]
        or metadata.get("total_slots") != 1
        or type(capacity) is not int
        or capacity <= 0
    ):
        raise ValueError("RECIPE_MINISTRAL_CONTEXT_UNVERIFIED")
    rendered = http.post(origin + "/apply-template", json=request)
    rendered.raise_for_status()
    prompt = rendered.json().get("prompt")
    if not isinstance(prompt, str) or not prompt:
        raise ValueError("RECIPE_MINISTRAL_TEMPLATE_UNVERIFIED")
    encoded = http.post(
        origin + "/tokenize",
        json={"content": prompt, "add_special": True, "parse_special": True},
    )
    encoded.raise_for_status()
    tokens = encoded.json().get("tokens")
    if not isinstance(tokens, list) or not tokens or any(type(t) is not int or t < 0 for t in tokens):
        raise ValueError("RECIPE_MINISTRAL_TOKEN_COUNT_UNVERIFIED")
    if len(tokens) + request["max_tokens"] > capacity:
        raise ValueError("RECIPE_MINISTRAL_CONTEXT_INSUFFICIENT")


class ReviewProvider:
    """An S15 operation bound to one S13 session prompt and one approved native profile."""

    def __init__(
        self, *, request, executor, assets, native_pin, prompt, provider_profile, native_transport=None
    ):
        from recipe_normalizer_worker import _sha

        if (
            executor.role != "S15"
            or request["pin"] != native_pin
            or native_pin["model_alias"] != REVIEW_MODEL
            or native_pin["weights_sha256"] != REVIEW_WEIGHTS
            or native_pin["native_profile"]["sha256"] != _sha(provider_profile)
            or provider_profile["model"] != REVIEW_MODEL.split("/", 1)[1]
        ):
            raise ValueError("RECIPE_MINISTRAL_PIN_MISMATCH")
        self.req, self.executor, self.assets, self.prompt = request, executor, assets, prompt
        self.profile, self.transport = provider_profile, native_transport

    def complete(self, raw_body):
        """Forward the original sealed OpenAI request once. This object owns no fallback target."""
        req = self.req
        value = _session_json(raw_body)
        sid = created = None
        streaming = self.profile.get("wire") == SSE
        if streaming:
            from recipe_advance_worker import entry
            from recipe_reviewer_worker import capture_manifest

            create = entry(req, 0, "review_session_create", "S13", self.profile["session_actor"])
            create["input_hash"] = review_step_hash(req, create)
            effect = self.executor.state.post(
                "state.inspect_effect", {k: create[k] for k in ("operation_id", "effect_id")}
            ).get("effect", {})
            if (
                effect.get("state") != "recorded"
                or effect.get("outcome", {}).get("state") != "succeeded"
                or effect.get("job_id") != req["job_id"]
                or effect.get("input_hash") != create["input_hash"]
                or any(
                    effect.get(k) != req["runtime_permit"][k] for k in ("resource_fence", "grant_binding_id")
                )
            ):
                raise ValueError("RECIPE_PROVIDER_SESSION_NOT_COMMITTED")
            refs = capture_manifest(create, effect["outcome"]["evidence"], self.assets.read)
            sid = _session_json(checked_read(self.assets.read, refs["session_create"]))["data"]["id"]
            created = effect["recorded_at"]
        expected = expected_request(self.profile, self.prompt, req["budget"], sid=sid, created=created)
        if value != expected or len(raw_body) > req["budget"]["max_input_bytes"]:
            raise ValueError("RECIPE_NATIVE_PROVIDER_INPUT_MISMATCH")

        def check_capacity():
            with httpx.Client(
                transport=self.transport,
                timeout=native_timeout(req, inference=False),
                trust_env=False,
                follow_redirects=False,
            ) as http:
                check_review_context(http, expected)

        def invoke():
            with httpx.Client(
                transport=self.transport,
                timeout=native_timeout(req, inference=True),
                trust_env=False,
                follow_redirects=False,
            ) as http:
                with http.stream(
                    "POST",
                    "http://ministral:8083/v1/chat/completions",
                    content=raw_body,
                    headers={"Content-Type": "application/json"},
                ) as response:
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if len(data) + len(chunk) > req["budget"]["max_raw_bytes"]:
                            raise ValueError("RECIPE_MINISTRAL_RAW_BUDGET")
                        data.extend(chunk)
                    # Retain the original bytes before parsing or interpreting an unsuccessful response.
                    raw = bytes(data)
                    self.assets.save(req["runtime_permit"]["operation_id"], "provider_output", raw)
                    response.raise_for_status()
                    if (
                        streaming
                        and response.headers.get("content-type", "").split(";")[0].strip()
                        != "text/event-stream"
                    ):
                        raise ValueError("RECIPE_MINISTRAL_SSE_MIME_INVALID")
            result = response_message(raw, streaming=streaming)
            if (
                result.get("model") != expected["model"]
                or not result.get("id")
                or len(result["choices"]) != 1
                or result["choices"][0]["finish_reason"] != "stop"
                or result["choices"][0]["message"]["role"] != "assistant"
            ):
                raise ValueError("RECIPE_MINISTRAL_RESPONSE_INVALID")
            return {
                "provider_input": raw_body,
                "provider_output": raw,
                "provider_policy": _canonical(self.profile),
            }, raw

        result, _ = capture_step(
            req, req["runtime_permit"], self.executor, self.assets, "review_generate", invoke, preflight=check_capacity
        )
        return result


class SessionTransport(httpx.BaseTransport):
    """Place separate S13 C03 barriers around the original OpenCode client's create and generate requests."""

    def __init__(self, *, request, executor, assets, prompt, local_transport=None):
        if executor.role != "S13":
            raise ValueError("RECIPE_OPENCODE_EXECUTOR_MISMATCH")
        self.req, self.executor, self.assets, self.prompt = request, executor, assets, prompt
        self.local = local_transport or httpx.HTTPTransport(retries=0, trust_env=False)
        self.session_id, self.submitted = None, False

    def handle_request(self, request):
        if (
            request.url.host != "127.0.0.1"
            or request.url.port != 4108
            or request.url.scheme != "http"
            or request.url.query
        ):
            raise ValueError("RECIPE_OPENCODE_ORIGIN_MISMATCH")
        path = request.url.path
        if request.method == "GET" and path == "/api/info":
            return self.local.handle_request(request)
        if (
            self.submitted
            and self.session_id
            and (
                (request.method == "POST" and path == f"/api/session/{self.session_id}/interrupt")
                or (request.method == "DELETE" and path == f"/api/session/{self.session_id}")
            )
        ):
            return self.local.handle_request(request)
        body = _session_json(request.content)
        if request.method == "POST" and path == "/api/session" and self.session_id is None:
            if body.get("model") != {"providerID": "proxmox", "id": "qwen25-coder-7b"} or body.get(
                "permissions"
            ) != [{"action": "*", "resource": "*", "effect": "deny"}]:
                raise ValueError("RECIPE_OPENCODE_MODEL_OR_TOOLS_MISMATCH")
            name, key = "review_session_create", "session_create_permit"
        elif (
            request.method == "POST"
            and self.session_id
            and not self.submitted
            and path == f"/api/session/{self.session_id}/generate"
            and body == {"prompt": self.prompt}
        ):
            name, key = "review_message_submit", "message_submit_permit"
        else:
            raise ValueError("RECIPE_OPENCODE_CALL_NOT_BOUND")

        def invoke():
            request.extensions["timeout"] = native_timeout(
                self.req, inference=name == "review_message_submit"
            ).as_dict()
            response = self.local.handle_request(request)
            try:
                content = response.read()
            finally:
                response.close()
            operation = self.req[key]["operation_id"]
            capture = "session_create" if name == "review_session_create" else "session_response"
            self.assets.save(operation, capture, content)
            if response.status_code != 200:
                raise ValueError("RECIPE_OPENCODE_HTTP_FAILURE")
            fields = {capture: content}
            if name == "review_message_submit":
                fields["session_submission"] = _canonical(
                    {"session_id": self.session_id, "prompt": self.prompt}
                )
            return fields, (response.status_code, dict(response.headers), content)

        (status, headers, raw), _ = capture_step(
            self.req, self.req[key], self.executor, self.assets, name, invoke
        )
        if name == "review_session_create":
            self.session_id = _session_json(raw)["data"]["id"]
        else:
            self.submitted = True
        return httpx.Response(
            status,
            headers={
                k: v for k, v in headers.items() if k.lower() not in {"content-encoding", "content-length"}
            },
            content=raw,
        )

    def close(self):
        self.local.close()
