"""Crash boundaries in the isolated model preparation entrypoints."""

import json

import pytest
from recipe_normalizer_worker import _identity, _sha
from recipe_opencode_native import ALIAS, configure
from recipe_prepare_runner import PreparationWorker


def test_restart_observes_terminal_job_without_second_claim(tmp_path):
    env = {
        "job_id": "job-a",
        "workflow_id": "workflow-a",
        "operation_id": "op-a",
        "input_hash": "1" * 64,
        "task_type": "translate",
    }

    class Client:
        role = "S09"
        state = "running"
        claims = []

        def post(self, op, req):
            if op == "jobs.claim":
                self.claims.append(req["request_id"])
                return {"state": "active", "envelope": env}
            assert op == "jobs.inspect"
            return {
                "state": "found",
                "job": {**env, "state": self.state, "result_id": _identity("result-model-", env)},
            }

    client = Client()

    def worker():
        return PreparationWorker(
            client,
            None,
            identity="fixture",
            role="S09",
            policy={"scope": "synthetic-recipes-prepare"},
            policy_id="policy",
            root=tmp_path,
            evidence=tmp_path,
        )

    first = worker()

    def commit_then_disconnect(_):
        client.state = "succeeded"
        raise OSError("test disconnect")

    first.invoke = commit_then_disconnect
    with pytest.raises(OSError):
        first.once()
    assert worker().once() == 0
    assert len(client.claims) == 1


def test_private_opencode_config_refuses_different_existing_provider(tmp_path):
    native = {"parameters": {}, "prefix_messages": [], "model": ALIAS}
    policy = {
        "scope": "synthetic-recipes-prepare",
        "review": {
            "pin": {"native_profile": {"sha256": _sha(native)}},
            "budget": {"max_output_tokens": 2048},
        },
    }
    args = (tmp_path, policy, native, "private-fixture-token")
    configure(*args)
    configure(*args)
    path = tmp_path / "data/opencode-runtime/opencode.json"
    config = json.loads(path.read_bytes())
    provider = config["providers"]["proxmox"]
    assert provider["settings"]["baseURL"] == "http://review-runtime:8000/v1"
    assert provider["models"][ALIAS]["body"]["stream"] is False
    assert config["permissions"][0]["effect"] == "deny"
    provider["settings"]["baseURL"] = "http://example.invalid"
    path.write_text(json.dumps(config), "utf8")
    with pytest.raises(ValueError, match="EXISTING_CONFIG_CONFLICT"):
        configure(*args)
