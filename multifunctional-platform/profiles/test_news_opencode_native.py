"""Contract tests for the 0.15.28 synthetic NEWS OpenCode bootstrap."""

import copy
import hashlib
import json
import secrets

import pytest

from news_opencode_native import PRODUCTION_SCOPE, configure, prepare_runtime_from_environment


@pytest.fixture
def native_profile():
    return {
        "base_url": "http://model-gateway:8083/v1",
        "models": {
            "qwen35-9b": {"parameters": {"temperature": 0.2, "seed": 42}},
            "qwen25-coder-7b": {"parameters": {"temperature": 0}},
        },
    }


def policy_for(native):
    digest = hashlib.sha256(json.dumps(native, sort_keys=True, ensure_ascii=False,
                                      separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {
        "scope": "synthetic-news-prepare",
        "native_profile_sha256": digest,
        "writer_model": "proxmox/qwen35-9b",
        "reviewer_model": "proxmox/qwen25-coder-7b",
        "max_output_tokens": 4096,
    }


def test_bootstrap_creates_exact_two_models_with_tools_denied(tmp_path, native_profile):
    native = copy.deepcopy(native_profile)
    native["models"]["qwen35-9b"].update(
        response_format={"type": "json_object"}, chat_template_kwargs={"enable_thinking": False},
    )
    native["models"]["qwen25-coder-7b"]["response_format"] = {"type": "json_object"}
    path = configure(tmp_path, policy_for(native), native, "synthetic-model-gateway-token")
    config = json.loads(path.read_bytes())

    assert path.relative_to(tmp_path).as_posix() == "data/opencode-runtime/opencode.json"
    assert config["model"] == "proxmox/qwen35-9b"
    provider = config["providers"]["proxmox"]
    assert provider["settings"] == {
        "baseURL": "http://model-gateway:8083/v1",
        "apiKey": "synthetic-model-gateway-token",
    }
    assert set(provider["models"]) == {"qwen35-9b", "qwen25-coder-7b"}
    assert all(model["capabilities"]["tools"] is False for model in provider["models"].values())
    assert config["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}]
    assert provider["models"]["qwen25-coder-7b"]["name"] == "Qwen 2.5 Coder 7B reviewer"
    assert provider["models"]["qwen25-coder-7b"]["body"]["response_format"] == {"type": "json_object"}
    assert provider["models"]["qwen35-9b"]["body"]["response_format"] == {"type": "json_object"}
    assert provider["models"]["qwen35-9b"]["body"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert "chat_template_kwargs" not in provider["models"]["qwen25-coder-7b"]["body"]


def test_bootstrap_is_idempotent_but_never_replaces_existing_config(tmp_path, native_profile):
    args = (tmp_path, policy_for(native_profile), native_profile, "synthetic-model-gateway-token")
    path = configure(*args)
    original = path.read_bytes()
    assert configure(*args) == path
    assert path.read_bytes() == original
    path.write_bytes(b"different runtime config")
    with pytest.raises(ValueError, match="NEWS_OPENCODE_EXISTING_CONFIG_CONFLICT"):
        configure(*args)
    assert path.read_bytes() == b"different runtime config"


@pytest.mark.parametrize("mutation", [
    lambda profile: profile.update(base_url="http://10.20.30.95:8083/v1"),
    lambda profile: profile["models"].update(ministral={"parameters": {}}),
    lambda profile: profile["models"]["qwen35-9b"]["parameters"].update(tools=True),
    lambda profile: profile["models"]["qwen35-9b"]["parameters"].update(temperature=float("nan")),
    lambda profile: profile["models"]["qwen35-9b"].update(chat_template_kwargs={"enable_thinking": True}),
    lambda profile: profile["models"]["qwen35-9b"].update(chat_template_kwargs={"enable_thinking": 0}),
    lambda profile: profile["models"]["qwen25-coder-7b"].update(chat_template_kwargs={"enable_thinking": False}),
])
def test_bootstrap_rejects_unpinned_or_unsafe_provider_profile(tmp_path, native_profile, mutation):
    native = copy.deepcopy(native_profile)
    mutation(native)
    with pytest.raises(ValueError):
        configure(tmp_path, policy_for(native), native, "synthetic-model-gateway-token")
    assert not (tmp_path / "data/opencode-runtime/opencode.json").exists()


def test_bootstrap_rejects_policy_mismatch_without_creating_runtime_config(tmp_path, native_profile):
    policy = policy_for(native_profile)
    policy["scope"] = "production"
    with pytest.raises(ValueError, match="NEWS_OPENCODE_PROVIDER_POLICY_MISMATCH"):
        configure(tmp_path, policy, native_profile, "synthetic-model-gateway-token")
    assert not (tmp_path / "data/opencode-runtime/opencode.json").exists()


def test_bootstrap_rejects_unrecognized_policy_fields(tmp_path, native_profile):
    policy = policy_for(native_profile)
    policy["allow_tools"] = True
    with pytest.raises(ValueError, match="NEWS_OPENCODE_PROVIDER_POLICY_MISMATCH"):
        configure(tmp_path, policy, native_profile, "synthetic-model-gateway-token")


def test_bootstrap_rejects_unrecognized_response_format(tmp_path, native_profile):
    native = copy.deepcopy(native_profile)
    native["models"]["qwen25-coder-7b"]["response_format"] = {"type": "json_schema", "schema": {}}
    with pytest.raises(ValueError, match="NEWS_OPENCODE_MODEL_PROFILE_INVALID"):
        configure(tmp_path, policy_for(native), native, "synthetic-model-gateway-token")


@pytest.fixture
def production_rpc(tmp_path, monkeypatch, native_profile):
    token = secrets.token_urlsafe(32)
    instance = "news-ru-production-vm113"
    policy = {
        **policy_for(native_profile), "scope": PRODUCTION_SCOPE, "instance_id": instance,
        "profile": "news", "translation_mode": "none",
        "gateway_token_sha256": hashlib.sha256(token.encode()).hexdigest(),
    }
    files = tmp_path / "input"
    files.mkdir()
    policy_file, profile_file, token_file = (files / name for name in ("policy.json", "profile.json", "token"))
    policy_file.write_text(json.dumps(policy), encoding="utf-8")
    profile_file.write_text(json.dumps(native_profile), encoding="utf-8")
    token_file.write_text(token + "\n", encoding="ascii")
    runtime = tmp_path / "runtime"
    for key, value in {
        "NEWS_MODEL_POLICY_FILE": str(policy_file),
        "NEWS_MODEL_PROFILE_FILE": str(profile_file),
        "NEWS_PRODUCTION_MODEL_GATEWAY_TOKEN_FILE": str(token_file),
        "NEWS_OPENCODE_RUNTIME_ROOT": str(runtime),
        "NEWS_OPENCODE_SCOPE": PRODUCTION_SCOPE,
        "EDITORIAL_OPENCODE_TRANSPORT": "service_dns",
        "EDITORIAL_INSTANCE_ID": instance,
        "EDITORIAL_PROFILE": "news",
        "EDITORIAL_NEWS_TRANSLATION_MODE": "none",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("NEWS_MODEL_GATEWAY_TOKEN_FILE", raising=False)
    return runtime, token, policy_file, token_file


def test_production_rpc_materializes_only_the_pinned_non_translating_pair(production_rpc):
    runtime, token, _, _ = production_rpc
    assert prepare_runtime_from_environment(rpc=True) == runtime
    config = json.loads((runtime / "data/opencode-runtime/opencode.json").read_bytes())
    provider = config["providers"]["proxmox"]
    assert provider["settings"] == {"baseURL": "http://model-gateway:8083/v1", "apiKey": token}
    assert set(provider["models"]) == {"qwen35-9b", "qwen25-coder-7b"}
    assert all(not model["capabilities"]["tools"] for model in provider["models"].values())
    assert config["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}]


@pytest.mark.parametrize(("key", "changed"), [
    ("NEWS_OPENCODE_SCOPE", "synthetic-news-prepare"),
    ("EDITORIAL_INSTANCE_ID", "another-news"),
    ("EDITORIAL_PROFILE", "finance"),
    ("EDITORIAL_NEWS_TRANSLATION_MODE", "required"),
    ("EDITORIAL_OPENCODE_TRANSPORT", "loopback"),
    ("NEWS_PRODUCTION_MODEL_GATEWAY_TOKEN_FILE", ""),
    ("NEWS_MODEL_GATEWAY_TOKEN_FILE", "/run/secrets/synthetic-token"),
])
def test_production_rpc_rejects_wrong_runtime_scope_or_token(production_rpc, monkeypatch, key, changed):
    runtime, _, _, _ = production_rpc
    monkeypatch.setenv(key, changed)
    with pytest.raises(ValueError):
        prepare_runtime_from_environment(rpc=True)
    assert not runtime.exists()


def test_production_bootstrap_rejects_legacy_entrypoint_and_token_substitution(production_rpc):
    runtime, _, _, token_file = production_rpc
    with pytest.raises(ValueError, match="NEWS_OPENCODE_PRODUCTION_SCOPE_INVALID"):
        prepare_runtime_from_environment()
    token_file.write_text("different-production-model-gateway-fixture-token", encoding="ascii")
    with pytest.raises(ValueError, match="NEWS_OPENCODE_PROVIDER_POLICY_MISMATCH"):
        prepare_runtime_from_environment(rpc=True)
    assert not runtime.exists()
