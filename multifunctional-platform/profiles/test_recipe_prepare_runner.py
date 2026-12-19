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
                return {
                    "state": "active",
                    "envelope": env,
                    "proof": {"job_id": env["job_id"], "expected_revision": 3},
                    "grant": {"binding_id": "f", "not_after": "2026-01-01T00:00:00Z"},
                }
            if op == "jobs.heartbeat":
                return {
                    "job_id": env["job_id"],
                    "revision": 3,
                    "grant": {"binding_id": "f", "not_after": "2026-01-01T00:01:00Z"},
                    "lease_until": "2026-01-01T00:01:00Z",
                }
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

    def commit_then_disconnect(_, **kwargs):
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


def test_pending_renewal_reconciles_exact_id_and_lost_fence_blocks_work(tmp_path):
    from recipe_worker_heartbeat import WorkerHeartbeat
    from recept_http import ReceptOutcomeUnknown

    class Client:
        role = "S09"
        responses = []
        ids = []
        mutations = []

        def post(self, op, payload):
            if op != "jobs.heartbeat":
                self.mutations.append(op)
                return {}
            self.ids.append(payload["renewal_id"])
            reply = self.responses.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

    c = Client()
    claim = {
        "proof": {"job_id": "job", "expected_revision": 3},
        "grant": {"resource_fence": 1, "not_after": "old"},
    }
    ok = {
        "job_id": "job",
        "revision": 3,
        "grant": {"resource_fence": 1, "not_after": "new"},
        "lease_until": "new",
    }
    path = tmp_path / "lease.sqlite"
    c.responses = [ReceptOutcomeUnknown("heartbeat"), ReceptOutcomeUnknown("heartbeat")]
    with pytest.raises(ReceptOutcomeUnknown):
        WorkerHeartbeat(c, claim, path).pulse()
    c.responses = [ok]
    WorkerHeartbeat(c, claim, path).pulse()
    assert len(c.ids) == 3 and len(set(c.ids)) == 1
    c.responses = [ok, ValueError("fence lost")]
    with WorkerHeartbeat(c, claim, path, interval=0.01) as lease:
        lease.thread.join(2)
        with pytest.raises(ValueError, match="LEASE_UNCONFIRMED"):
            lease.post("state.write", {})
    assert not c.mutations
