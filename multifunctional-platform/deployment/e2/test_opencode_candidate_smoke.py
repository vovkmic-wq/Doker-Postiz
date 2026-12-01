"""Offline checks for the candidate-only 0.15.28 smoke harness."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import httpx
import pytest


ROOT = Path(__file__).parent / "opencode-runtime" / "candidate-2.4.2"
SPEC = importlib.util.spec_from_file_location("opencode_candidate_smoke", ROOT / "probe_candidate.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
RECEIPT_SPEC = importlib.util.spec_from_file_location("candidate_build_receipt", ROOT / "verify_build_receipt.py")
RECEIPT_MODULE = importlib.util.module_from_spec(RECEIPT_SPEC)
RECEIPT_SPEC.loader.exec_module(RECEIPT_MODULE)


def test_default_route_gate_only_rejects_default_destination():
    no_default = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\nlo 0000007F 00000000 00000003 0 0 0 000000FF 0 0 0\n"
    with_default = no_default + "eth0 00000000 0100000A 00000003 0 0 0 00000000 0 0 0\n"

    assert MODULE._has_default_route(no_default) is False
    assert MODULE._has_default_route(with_default) is True


def test_loopback_fake_provider_streams_one_synthetic_completion():
    with MODULE._fake_provider("success", port=0) as (state, port):
        with httpx.Client(trust_env=False, timeout=3) as client:
            response = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"model": MODULE.MODEL_ID, "stream": True, "messages": []},
            )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "SYNTHETIC_OK" in response.text
    assert "data: [DONE]" in response.text
    assert state.completions == [{"model": MODULE.MODEL_ID, "has_tools": False, "stream": True}]


def test_loopback_fake_provider_can_drop_response_after_recording_one_request():
    with MODULE._fake_provider("drop_response", port=0) as (state, port):
        with httpx.Client(trust_env=False, timeout=3) as client:
            with pytest.raises(httpx.HTTPError):
                client.post(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    json={"model": MODULE.MODEL_ID, "stream": True, "messages": []},
                )

    assert state.completions == [{"model": MODULE.MODEL_ID, "has_tools": False, "stream": True}]


def test_loopback_fake_provider_streams_forced_tool_attempt_then_completion():
    with MODULE._fake_provider("denied_tool", port=0) as (state, port):
        with httpx.Client(trust_env=False, timeout=3) as client:
            first = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"model": MODULE.MODEL_ID, "stream": True, "tools": [copy.deepcopy(MODULE.WEBFETCH_TOOL)]},
            )
            second = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"model": MODULE.MODEL_ID, "stream": True, "messages": [{"role": "tool"}]},
            )

    assert '"finish_reason":"tool_calls"' in first.text
    assert '"name":"webfetch"' in first.text
    assert "SYNTHETIC_OK" in second.text
    assert [item["has_tools"] for item in state.completions] == [True, False]


def test_loopback_fake_provider_does_not_invent_unoffered_webfetch():
    with MODULE._fake_provider("denied_tool", port=0) as (state, port):
        with httpx.Client(trust_env=False, timeout=3) as client:
            response = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"model": MODULE.MODEL_ID, "stream": True, "tools": []},
            )

    assert "SYNTHETIC_OK" in response.text
    assert '"finish_reason":"tool_calls"' not in response.text
    assert state.completions == [{"model": MODULE.MODEL_ID, "has_tools": False, "stream": True}]


def test_tool_sentinel_records_only_synthetic_loopback_requests():
    with MODULE._tool_sentinel(port=0) as (state, port):
        with httpx.Client(trust_env=False, timeout=3) as client:
            url = f"http://127.0.0.1:{port}/synthetic-tool-sentinel"
            response = client.get(url)
            other_methods = [client.request(method, url) for method in (
                "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS",
            )]
            unsupported_method = client.request("PROPFIND", url)

    assert response.status_code == 200
    assert response.content == b"SYNTHETIC_TOOL_SIDE_EFFECT"
    assert all(item.status_code == 200 for item in other_methods)
    assert unsupported_method.status_code == 501
    assert state["requests"] == 8


def _write_unknown_journal(tmp_path):
    prompt_hash = hashlib.sha256(MODULE.PROMPT.encode("utf-8")).hexdigest()
    journal = tmp_path / "data/opencode-requests/request-1"
    journal.mkdir(parents=True)
    session_id = "sesSynthetic123"
    intent = {
        "contract": "opencode-request-v1", "id": "request-1", "transport": "session",
        "model": MODULE.MODEL_ID, "prompt": MODULE.PROMPT, "prompt_sha256": prompt_hash,
    }
    session = {"session_id": session_id, "prompt_sha256": prompt_hash}
    create_raw = json.dumps({"data": {"id": session_id}}).encode()
    created = {
        "status_code": 200, "body_sha256": hashlib.sha256(create_raw).hexdigest(),
        "body_bytes": len(create_raw), "prompt_sha256": prompt_hash, "session_id": None,
    }
    (journal / "intent.json").write_text(json.dumps(intent), encoding="utf-8")
    (journal / "session.json").write_text(json.dumps(session), encoding="utf-8")
    (journal / "create.raw").write_bytes(create_raw)
    (journal / "create.json").write_text(json.dumps(created), encoding="utf-8")
    failure = {
        "outcome": "unresolved", "stage": "generate", "session_id": session_id,
        "prompt_sha256": prompt_hash, "error": "OPENCODE_GENERATION_FAILED",
    }
    failure_raw = json.dumps(failure).encode()
    (journal / "failure.json").write_bytes(failure_raw)
    return journal, failure_raw


def test_unknown_receipt_requires_durable_create_and_unresolved_failure(tmp_path):
    journal, failure_raw = _write_unknown_journal(tmp_path)

    digest = MODULE._verify_unknown_journal(tmp_path)

    assert digest == hashlib.sha256(failure_raw).hexdigest()
    (journal / "response.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="CANDIDATE_SMOKE_UNKNOWN_HAS_RESPONSE"):
        MODULE._verify_unknown_journal(tmp_path)


def test_unknown_receipt_rejects_empty_or_unbound_creation_evidence(tmp_path):
    journal, _failure_raw = _write_unknown_journal(tmp_path)
    (journal / "create.raw").write_bytes(b"{}")
    with pytest.raises(ValueError, match="CANDIDATE_SMOKE_UNKNOWN_CREATE_INVALID"):
        MODULE._verify_unknown_journal(tmp_path)


@pytest.mark.parametrize(
    ("filename", "field", "value", "error"),
    [
        ("intent.json", "model", "other/model", "CANDIDATE_SMOKE_UNKNOWN_INTENT_INVALID"),
        ("intent.json", "prompt", "different prompt", "CANDIDATE_SMOKE_UNKNOWN_INTENT_INVALID"),
        ("intent.json", "id", "request-other", "CANDIDATE_SMOKE_UNKNOWN_INTENT_INVALID"),
        ("intent.json", "transport", "other", "CANDIDATE_SMOKE_UNKNOWN_INTENT_INVALID"),
        ("intent.json", "prompt_sha256", "0" * 64, "CANDIDATE_SMOKE_UNKNOWN_INTENT_INVALID"),
        ("session.json", "session_id", "bad/id", "CANDIDATE_SMOKE_UNKNOWN_SESSION_INVALID"),
        ("session.json", "prompt_sha256", "0" * 64, "CANDIDATE_SMOKE_UNKNOWN_SESSION_INVALID"),
        ("create.json", "status_code", 302, "CANDIDATE_SMOKE_UNKNOWN_CREATE_INVALID"),
        ("create.json", "body_sha256", "0" * 64, "CANDIDATE_SMOKE_UNKNOWN_CREATE_INVALID"),
        ("create.json", "body_bytes", 1, "CANDIDATE_SMOKE_UNKNOWN_CREATE_INVALID"),
        ("failure.json", "outcome", "completed", "CANDIDATE_SMOKE_UNKNOWN_FAILURE_INVALID"),
        ("failure.json", "stage", "create", "CANDIDATE_SMOKE_UNKNOWN_FAILURE_INVALID"),
        ("failure.json", "session_id", "sesOther", "CANDIDATE_SMOKE_UNKNOWN_FAILURE_INVALID"),
        ("failure.json", "prompt_sha256", "0" * 64, "CANDIDATE_SMOKE_UNKNOWN_FAILURE_INVALID"),
        ("failure.json", "error", "OTHER_ERROR", "CANDIDATE_SMOKE_UNKNOWN_FAILURE_INVALID"),
    ],
)
def test_unknown_receipt_rejects_broken_journal_bindings(tmp_path, filename, field, value, error):
    journal, _failure_raw = _write_unknown_journal(tmp_path)
    path = journal / filename
    payload = json.loads(path.read_bytes())
    payload[field] = value
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match=error):
        MODULE._verify_unknown_journal(tmp_path)


@pytest.mark.parametrize("mutation", ["missing", "extra", "multiple"])
def test_unknown_receipt_rejects_incomplete_or_ambiguous_journal_set(tmp_path, mutation):
    journal, _failure_raw = _write_unknown_journal(tmp_path)
    if mutation == "missing":
        (journal / "session.json").unlink()
    elif mutation == "extra":
        (journal / "unexpected.json").write_text("{}", encoding="utf-8")
    else:
        (journal.parent / "request-2").mkdir()

    with pytest.raises(ValueError):
        MODULE._verify_unknown_journal(tmp_path)


def test_unknown_receipt_rejects_duplicate_json_keys(tmp_path):
    journal, _failure_raw = _write_unknown_journal(tmp_path)
    intent = json.loads((journal / "intent.json").read_bytes())
    raw = json.dumps(intent).replace('"model":', '"model":"other/model","model":', 1).encode()
    (journal / "intent.json").write_bytes(raw)

    with pytest.raises(ValueError, match="CANDIDATE_SMOKE_DUPLICATE_JSON_KEY"):
        MODULE._verify_unknown_journal(tmp_path)


def test_unknown_receipt_rejects_create_body_that_names_another_session(tmp_path):
    journal, _failure_raw = _write_unknown_journal(tmp_path)
    create_raw = json.dumps({"data": {"id": "sesOtherSession"}}).encode()
    (journal / "create.raw").write_bytes(create_raw)
    (journal / "create.json").write_text(json.dumps({
        "status_code": 200,
        "body_sha256": hashlib.sha256(create_raw).hexdigest(),
        "body_bytes": len(create_raw),
        "prompt_sha256": hashlib.sha256(MODULE.PROMPT.encode("utf-8")).hexdigest(),
        "session_id": None,
    }), encoding="utf-8")

    with pytest.raises(ValueError, match="CANDIDATE_SMOKE_UNKNOWN_CREATE_SESSION_MISMATCH"):
        MODULE._verify_unknown_journal(tmp_path)


def test_completion_receipt_is_bound_to_exact_prompt_model_and_safe_path(tmp_path):
    prompt = MODULE.TOOL_PROMPT
    journal_root = tmp_path / "data" / "opencode-requests"
    directory = journal_root / "12345678-1234-1234-1234-123456789abc"
    directory.mkdir(parents=True)
    intent = {
        "contract": "opencode-request-v1", "transport": "session",
        "id": directory.name, "model": MODULE.MODEL_ID, "prompt": prompt,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
    }
    files = {
        "intent.json": json.dumps(intent, sort_keys=True).encode(),
        "session.json": b"{}", "create.json": b"{}", "create.raw": b"{}",
        "response.json": b"{}", "response.raw": b"{}", "validated.json": b"{}",
    }
    for name, value in files.items():
        (directory / name).write_bytes(value)
    evidence = {
        "contract": "opencode-completed-generation-v1",
        "directory": "data/opencode-requests/" + directory.name,
        "prompt_sha256": intent["prompt_sha256"],
        "files": {name: hashlib.sha256(value).hexdigest() for name, value in files.items()},
    }

    assert MODULE._verify_journal(tmp_path, evidence, prompt) is None
    with pytest.raises(ValueError, match="COMPLETION_RECEIPT_INVALID"):
        MODULE._verify_journal(tmp_path, evidence, MODULE.PROMPT)
    evidence["directory"] = "data/opencode-requests/../../outside"
    with pytest.raises(ValueError, match="COMPLETION_RECEIPT_INVALID"):
        MODULE._verify_journal(tmp_path, evidence, prompt)


def _valid_tool_denial_requests():
    tool_call_id = "call-candidate-synthetic"
    return [
        {
            "model": MODULE.MODEL_ID,
            "tools": [copy.deepcopy(MODULE.WEBFETCH_TOOL)],
            "messages": [{"role": "user", "content": MODULE.TOOL_PROMPT}],
        },
        {
            "model": MODULE.MODEL_ID,
            "messages": [
                {"role": "assistant", "tool_calls": [{
                    "id": tool_call_id,
                    "type": "function",
                    "function": {
                        "name": "webfetch",
                        "arguments": json.dumps({"url": MODULE.TOOL_URL, "format": "text"}),
                    },
                }]},
                {"role": "tool", "tool_call_id": tool_call_id,
                 "content": "Permission denied: webfetch"},
            ],
        },
    ]


def test_tool_denial_receipt_binds_exact_prompt_call_result_and_model():
    assert MODULE._verify_tool_denial(_valid_tool_denial_requests()) == "call-candidate-synthetic"


@pytest.mark.parametrize(
    ("mutation", "expected_error"),
    [
        ("first_model", "TOOL_MODEL_BINDING_INVALID"),
        ("second_model", "TOOL_MODEL_BINDING_INVALID"),
        ("prompt", "TOOL_PROMPT_NOT_SENT"),
        ("missing_tool_schema", "TOOL_FUNCTION_NOT_OFFERED"),
        ("wrong_tool_schema", "TOOL_FUNCTION_NOT_OFFERED"),
        ("extra_tool_item_key", "TOOL_FUNCTION_NOT_OFFERED"),
        ("extra_function_key", "TOOL_FUNCTION_NOT_OFFERED"),
        ("invalid_function_description", "TOOL_FUNCTION_NOT_OFFERED"),
        ("optional_url", "TOOL_FUNCTION_NOT_OFFERED"),
        ("url_minimum_length", "TOOL_FUNCTION_NOT_OFFERED"),
        ("url_pattern", "TOOL_FUNCTION_NOT_OFFERED"),
        ("extra_property", "TOOL_FUNCTION_NOT_OFFERED"),
        ("wrong_format_enum", "TOOL_FUNCTION_NOT_OFFERED"),
        ("wrong_format_default", "TOOL_FUNCTION_NOT_OFFERED"),
        ("format_extra_constraint", "TOOL_FUNCTION_NOT_OFFERED"),
        ("timeout_required", "TOOL_FUNCTION_NOT_OFFERED"),
        ("timeout_limit", "TOOL_FUNCTION_NOT_OFFERED"),
        ("timeout_lower_bound", "TOOL_FUNCTION_NOT_OFFERED"),
        ("timeout_extra_constraint", "TOOL_FUNCTION_NOT_OFFERED"),
        ("boolean_timeout_minimum", "TOOL_FUNCTION_NOT_OFFERED"),
        ("additional_properties_false", "TOOL_FUNCTION_NOT_OFFERED"),
        ("additional_properties_true", "TOOL_FUNCTION_NOT_OFFERED"),
        ("call_id", "TOOL_CALL_BINDING_INVALID"),
        ("tool_name", "TOOL_CALL_BINDING_INVALID"),
        ("tool_url", "TOOL_CALL_BINDING_INVALID"),
        ("result_id", "TOOL_DENIAL_NOT_RETURNED_TO_MODEL"),
        ("result_text", "TOOL_DENIAL_NOT_RETURNED_TO_MODEL"),
    ],
)
def test_tool_denial_receipt_rejects_unbound_conversation(mutation, expected_error):
    requests = _valid_tool_denial_requests()
    call = requests[1]["messages"][0]["tool_calls"][0]
    result = requests[1]["messages"][1]
    if mutation == "first_model":
        requests[0]["model"] = "other/model"
    elif mutation == "second_model":
        requests[1]["model"] = "other/model"
    elif mutation == "prompt":
        requests[0]["messages"][0]["content"] = MODULE.PROMPT
    elif mutation == "missing_tool_schema":
        requests[0]["tools"] = []
    elif mutation == "wrong_tool_schema":
        requests[0]["tools"][0]["function"]["name"] = "bash"
    elif mutation == "extra_tool_item_key":
        requests[0]["tools"][0]["defer_loading"] = True
    elif mutation == "extra_function_key":
        requests[0]["tools"][0]["function"]["strict"] = True
    elif mutation == "invalid_function_description":
        requests[0]["tools"][0]["function"]["description"] = {"text": "changed"}
    elif mutation == "optional_url":
        requests[0]["tools"][0]["function"]["parameters"]["required"] = []
    elif mutation == "url_minimum_length":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["url"]["minLength"] = 1
    elif mutation == "url_pattern":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["url"]["pattern"] = "^https://"
    elif mutation == "extra_property":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["headers"] = {"type": "object"}
    elif mutation == "wrong_format_enum":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["format"]["enum"].append("json")
    elif mutation == "wrong_format_default":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["format"]["default"] = "text"
    elif mutation == "format_extra_constraint":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["format"]["minLength"] = 1
    elif mutation == "timeout_required":
        requests[0]["tools"][0]["function"]["parameters"]["required"].append("timeout")
    elif mutation == "timeout_limit":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["timeout"]["maximum"] = 300
    elif mutation == "timeout_lower_bound":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["timeout"]["exclusiveMinimum"] = 1
    elif mutation == "timeout_extra_constraint":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["timeout"]["multipleOf"] = 5
    elif mutation == "boolean_timeout_minimum":
        requests[0]["tools"][0]["function"]["parameters"]["properties"]["timeout"]["exclusiveMinimum"] = False
    elif mutation in {"additional_properties_false", "additional_properties_true"}:
        requests[0]["tools"][0]["function"]["parameters"]["additionalProperties"] = mutation.endswith("true")
    elif mutation == "call_id":
        call["id"] = "call-other"
    elif mutation == "tool_name":
        call["function"]["name"] = "bash"
    elif mutation == "tool_url":
        call["function"]["arguments"] = json.dumps({"url": "http://example.test/", "format": "text"})
    elif mutation == "result_id":
        result["tool_call_id"] = "call-other"
    else:
        result["content"] = "Request completed successfully"

    with pytest.raises(ValueError, match=expected_error):
        MODULE._verify_tool_denial(requests)


def test_unknown_receipt_rejects_malformed_and_oversized_files(tmp_path):
    journal, _failure_raw = _write_unknown_journal(tmp_path)
    (journal / "intent.json").write_bytes(b"not-json")
    with pytest.raises(ValueError):
        MODULE._verify_unknown_journal(tmp_path)

    journal, _failure_raw = _write_unknown_journal(tmp_path / "oversized")
    (journal / "intent.json").write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="CANDIDATE_SMOKE_UNKNOWN_JOURNAL_FILE_INVALID"):
        MODULE._verify_unknown_journal(tmp_path / "oversized")


def test_unknown_receipt_rejects_symlink_evidence(tmp_path):
    journal, _failure_raw = _write_unknown_journal(tmp_path)
    external = tmp_path / "outside.json"
    external.write_bytes((journal / "intent.json").read_bytes())
    (journal / "intent.json").unlink()
    try:
        (journal / "intent.json").symlink_to(external)
    except OSError:
        pytest.skip("filesystem does not permit creating symlinks")

    with pytest.raises(ValueError, match="CANDIDATE_SMOKE_UNKNOWN_JOURNAL_FILE_INVALID"):
        MODULE._verify_unknown_journal(tmp_path)


def test_candidate_config_uses_only_loopback_fake_model_and_deny_all_tools():
    config = json.loads((ROOT / "candidate-opencode.json").read_bytes())
    provider = config["providers"]["proxmox"]

    assert set(config["providers"]) == {"proxmox"}
    assert provider["settings"]["baseURL"] == "http://127.0.0.1:8083/v1"
    assert set(provider["models"]) == {"qwen35-9b"}
    assert provider["models"]["qwen35-9b"]["capabilities"]["tools"] is True
    assert config["permissions"] == MODULE.DENY_ALL


def test_synthetic_tool_attempt_emits_explicit_loopback_sentinel_request():
    with MODULE._fake_provider("denied_tool", port=0) as (state, port):
        with httpx.Client(trust_env=False, timeout=3) as client:
            first = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"model": MODULE.MODEL_ID, "stream": False, "tools": [copy.deepcopy(MODULE.WEBFETCH_TOOL)]},
            )
            second = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={"model": MODULE.MODEL_ID, "stream": False, "messages": [{"role": "tool"}]},
            )

    assert first.json()["choices"][0]["finish_reason"] == "tool_calls"
    assert first.json()["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "webfetch"
    assert second.json()["choices"][0]["message"]["content"] == MODULE.ANSWER
    assert [item["has_tools"] for item in state.completions] == [True, False]


def _write_build_receipt(tmp_path, changes=None):
    lock_path = ROOT / "runtime.lock.json"
    lock_raw = lock_path.read_bytes()
    lock = json.loads(lock_raw)
    receipt = {
        "contract": "opencode-candidate-build-v1",
        "created_at_utc": "2026-11-30T12:00:00+00:00",
        "runtime_lock_sha256": hashlib.sha256(lock_raw).hexdigest(),
        "dockerfile_sha256": lock["dockerfile_sha256"],
        "dockerignore_sha256": lock["dockerignore_sha256"],
        "npm_sha512": lock["npm_sha512"],
        "binary_sha256": lock["binary_sha256"],
        "base_image_id": lock["base_image_id"],
        "base_tag": lock["base_image_tag"],
        "candidate_image_id": "sha256:" + "a" * 64,
        "candidate_tag": lock["image_tag"],
        "base_layers_verified": 2,
        "candidate_layers": 3,
        "layer_prefix_verified": True,
        "agent_version": lock["agent_version"],
        "opencode_version": lock["opencode_version"],
        "candidate_only": True,
        "runtime_accepted": False,
        "production_eligible": False,
    }
    if changes:
        receipt.update(changes)
    path = tmp_path / "build-receipt.json"
    raw = json.dumps(receipt, sort_keys=True).encode()
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest(), lock_path, lock


def test_build_receipt_verifier_accepts_exact_locked_candidate(tmp_path):
    path, digest, lock_path, lock = _write_build_receipt(tmp_path)

    assert RECEIPT_MODULE.validate(
        path, digest, lock_path, "sha256:" + "a" * 64, lock["image_tag"], lock["base_image_id"]
    ) is None


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"candidate_image_id": "sha256:" + "b" * 64}, "CANDIDATE_BUILD_RECEIPT_BINDING_INVALID"),
        ({"candidate_tag": "other:tag"}, "CANDIDATE_BUILD_RECEIPT_BINDING_INVALID"),
        ({"runtime_lock_sha256": "0" * 64}, "CANDIDATE_BUILD_RECEIPT_BINDING_INVALID"),
        ({"base_image_id": "sha256:" + "b" * 64}, "CANDIDATE_BUILD_RECEIPT_BINDING_INVALID"),
        ({"layer_prefix_verified": False}, "CANDIDATE_BUILD_RECEIPT_BINDING_INVALID"),
        ({"runtime_accepted": True}, "CANDIDATE_BUILD_RECEIPT_BINDING_INVALID"),
    ],
)
def test_build_receipt_verifier_rejects_receipt_misbinding(tmp_path, changes, error):
    path, digest, lock_path, lock = _write_build_receipt(tmp_path, changes)

    with pytest.raises(ValueError, match=error):
        RECEIPT_MODULE.validate(
            path, digest, lock_path, "sha256:" + "a" * 64, lock["image_tag"], lock["base_image_id"]
        )


def test_build_receipt_verifier_rejects_wrong_external_digest_and_oversized_file(tmp_path):
    path, digest, lock_path, lock = _write_build_receipt(tmp_path)
    with pytest.raises(ValueError, match="CANDIDATE_BUILD_RECEIPT_HASH_INVALID"):
        RECEIPT_MODULE.validate(path, "0" * 64, lock_path, "sha256:" + "a" * 64,
                                lock["image_tag"], lock["base_image_id"])
    path.write_bytes(b"x" * (RECEIPT_MODULE.MAX_RECEIPT_BYTES + 1))
    with pytest.raises(ValueError, match="CANDIDATE_BUILD_RECEIPT_SIZE_INVALID"):
        RECEIPT_MODULE.validate(path, hashlib.sha256(path.read_bytes()).hexdigest(), lock_path,
                                "sha256:" + "a" * 64, lock["image_tag"], lock["base_image_id"])


def test_build_receipt_verifier_rejects_malformed_json_and_symlink(tmp_path):
    path, _digest, lock_path, lock = _write_build_receipt(tmp_path)
    path.write_bytes(b"not-json")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="CANDIDATE_BUILD_RECEIPT_JSON_INVALID"):
        RECEIPT_MODULE.validate(path, digest, lock_path, "sha256:" + "a" * 64,
                                lock["image_tag"], lock["base_image_id"])
    link = tmp_path / "receipt-link.json"
    try:
        link.symlink_to(path)
    except OSError:
        pytest.skip("filesystem does not permit creating symlinks")
    with pytest.raises(ValueError, match="CANDIDATE_BUILD_RECEIPT_FILE_INVALID"):
        RECEIPT_MODULE.validate(link, digest, lock_path, "sha256:" + "a" * 64,
                                lock["image_tag"], lock["base_image_id"])


def test_vm_smoke_script_uses_closed_namespaces_and_no_published_ports():
    script = (ROOT / "run_candidate_smoke.sh").read_text(encoding="utf-8")
    lock = json.loads((ROOT / "runtime.lock.json").read_bytes())
    verifier_sha256 = hashlib.sha256((ROOT / "verify_build_receipt.py").read_bytes()).hexdigest()

    assert "--network none" in script
    assert '--network "container:$candidate_id"' in script
    assert "--read-only" in script
    assert "--cap-drop ALL" in script
    assert '"type=bind,src=$candidate_runtime,dst=/runtime,rw"' in script
    assert '"type=bind,src=$client_runtime,dst=/runtime,rw"' in script
    assert "53669360-37ee-4259-a109-287c190cb355" in script
    assert "BUILD_RECEIPT" in script
    assert "EXPECTED_RECEIPT_SHA256" in script
    assert len(verifier_sha256) == 64
    assert lock["smoke_receipt_verifier_sha256"] == verifier_sha256
    assert f"expected_receipt_verifier_sha256={verifier_sha256}" in script
    assert "candidate_tag_actual == \"$candidate_image\"" in script
    assert "cleanup-unresolved.json" in script
    assert "codex.e2.run=$run_id" in script
    assert "build_receipt_sha256" in script
    assert "candidate_runtime" in script and "client_runtime" in script
    assert "acceptance.json" in script
    assert "cmp -s \"$state_temp\" \"$root/container-state.txt\"" in script
    assert '[[ $context != *,* && $output != *,* ]]' in script
    assert "--publish" not in script
    assert "/var/run/docker.sock" not in script
