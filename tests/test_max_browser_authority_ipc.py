import json
from io import StringIO
from types import SimpleNamespace

import pytest

from max_postiz_agent.config import AgentError
from max_postiz_agent.browser_publisher import BrowserMax
from max_postiz_agent import browser_worker
from max_postiz_agent.hub import HubService
from max_postiz_agent.max_browser_authority import (
    WorkerLockProof,
    encode_browser_dispatch_authority,
    make_browser_dispatch_authority,
    parse_browser_dispatch_authority,
    validate_browser_dispatch_claim,
)


def _context():
    proof = WorkerLockProof(23, "1786000000", 345, "1786000012", "editorial",
                            "mpa-max-fence-" + "a" * 32)
    return make_browser_dispatch_authority(
        proof, dispatch_id="dispatch-1", dispatch_owner="worker-1",
        snapshot_hash="b" * 64, target_id="max-news", target_binding_hash="c" * 64,
        config_hash="d" * 64,
    )


def test_authority_ipc_payload_binds_exact_invocation_and_claim():
    context = _context()
    encoded = encode_browser_dispatch_authority(context, "e" * 32)
    parsed = parse_browser_dispatch_authority(
        encoded, publisher_invocation_id="e" * 32, dispatch_id="dispatch-1", config_hash="d" * 64)
    assert parsed == context
    validate_browser_dispatch_claim(
        parsed, dispatch_id="dispatch-1", dispatch_owner="worker-1", snapshot_hash="b" * 64,
        target_id="max-news", target_binding_hash="c" * 64, config_hash="d" * 64)


@pytest.mark.parametrize("change", [
    {"publisher_invocation_id": "f" * 32},
    {"dispatch_id": "dispatch-2"},
    {"config_hash": "a" * 64},
])
def test_authority_ipc_rejects_mismatched_invocation_or_request_identity(change):
    encoded = {**encode_browser_dispatch_authority(_context(), "e" * 32), **change}
    with pytest.raises(AgentError, match="MAX_BROWSER_AUTHORITY_PAYLOAD_INVALID"):
        parse_browser_dispatch_authority(
            encoded, publisher_invocation_id="e" * 32, dispatch_id="dispatch-1", config_hash="d" * 64)


@pytest.mark.parametrize("proof_change", [
    {"database_oid": True},
    {"pid": 0},
    {"application_name": "untrusted"},
])
def test_authority_ipc_rejects_malformed_lock_proof(proof_change):
    encoded = encode_browser_dispatch_authority(_context(), "e" * 32)
    encoded["proof"] = {**encoded["proof"], **proof_change}
    with pytest.raises(AgentError, match="MAX_BROWSER_AUTHORITY_PAYLOAD_INVALID"):
        parse_browser_dispatch_authority(
            encoded, publisher_invocation_id="e" * 32, dispatch_id="dispatch-1", config_hash="d" * 64)


@pytest.mark.parametrize("change", [
    {"dispatch_owner": "worker-2"},
    {"snapshot_hash": "a" * 64},
    {"target_id": "other"},
    {"target_binding_hash": "a" * 64},
])
def test_authority_ipc_rejects_valid_shape_with_claim_drift(change):
    encoded = {**encode_browser_dispatch_authority(_context(), "e" * 32), **change}
    parsed = parse_browser_dispatch_authority(
        encoded, publisher_invocation_id="e" * 32, dispatch_id="dispatch-1", config_hash="d" * 64)
    # A syntactically valid envelope is rejected when compared to the fresh DB claim.
    with pytest.raises(AgentError, match="BROWSER_DISPATCH_NOT_APPROVED"):
        validate_browser_dispatch_claim(parsed, **{
            "dispatch_id": "dispatch-1", "dispatch_owner": "worker-1", "snapshot_hash": "b" * 64,
            "target_id": "max-news", "target_binding_hash": "c" * 64, "config_hash": "d" * 64,
        })


def test_authority_claim_rejects_changed_live_owner_or_target():
    parsed = parse_browser_dispatch_authority(
        encode_browser_dispatch_authority(_context(), "e" * 32),
        publisher_invocation_id="e" * 32, dispatch_id="dispatch-1", config_hash="d" * 64)
    with pytest.raises(AgentError, match="BROWSER_DISPATCH_NOT_APPROVED"):
        validate_browser_dispatch_claim(
            parsed, dispatch_id="dispatch-1", dispatch_owner="changed", snapshot_hash="b" * 64,
            target_id="max-news", target_binding_hash="c" * 64, config_hash="d" * 64)


def test_browser_publisher_uses_separate_opt_in_envelope(monkeypatch, tmp_path):
    settings = SimpleNamespace(
        root=tmp_path, hash="d" * 64,
        app={"max": {"adapter_mode": "browser", "browser": {"worker_lock_proof_required": True}}},
    )
    captured = {}

    def run(command, **kwargs):
        captured["input"] = json.loads(kwargs["input"])
        return SimpleNamespace(stdout='{"state":"unknown"}', returncode=0)

    monkeypatch.setattr("max_postiz_agent.browser_publisher.subprocess.run", run)
    authority = make_browser_dispatch_authority(
        _context().proof, dispatch_id="request-1", dispatch_owner="worker-1",
        snapshot_hash="b" * 64, target_id="max-news", target_binding_hash="c" * 64,
        config_hash="d" * 64,
    )
    # Unknown delivery is returned as-is; this test never opens a browser.
    result = BrowserMax(settings).publish(
        "-1001", "synthetic body", request_id="request-1", _worker_authority=authority)
    assert result.state == "unknown"
    envelope = captured["input"]
    assert set(envelope) == {"contract", "request", "authority"}
    assert envelope["contract"] == "max-browser-publisher-ipc-v1"
    assert envelope["authority"]["dispatch_owner"] == "worker-1"
    assert envelope["request"]["request_id"] == "request-1"
    assert "authority" not in envelope["request"]


def test_worker_authority_is_required_only_by_explicit_boolean_setting(monkeypatch, tmp_path):
    settings = SimpleNamespace(
        root=tmp_path, hash="d" * 64,
        app={"max": {"adapter_mode": "browser", "browser": {"worker_lock_proof_required": True}}},
    )
    result = BrowserMax(settings).publish("-1001", "synthetic body", request_id="request-1")
    assert result.state == "unknown"

    settings.app["max"]["browser"]["worker_lock_proof_required"] = False
    captured = {}

    def run(command, **kwargs):
        captured["input"] = json.loads(kwargs["input"])
        return SimpleNamespace(stdout='{"state":"unknown"}', returncode=0)

    monkeypatch.setattr("max_postiz_agent.browser_publisher.subprocess.run", run)
    BrowserMax(settings).call("publish", chat_id="-1001", text="legacy", request_id="legacy-1")
    assert "request" not in captured["input"]
    assert "authority" not in captured["input"]


def test_worker_unwraps_authority_before_authorize_payload(monkeypatch, tmp_path, capsys):
    settings = SimpleNamespace(
        root=tmp_path, hash="d" * 64,
        app={"max": {"adapter_mode": "browser", "browser": {"worker_lock_proof_required": True}}},
    )
    authority = encode_browser_dispatch_authority(_context(), "e" * 32)
    request = {
        "action": "publish", "config_hash": "d" * 64, "request_id": "dispatch-1",
        "chat_id": "-1001", "text": "synthetic body", "attachment": None,
        "publisher_invocation_id": "e" * 32,
    }
    wire = {"contract": "max-browser-publisher-ipc-v1", "request": request,
            "authority": authority}
    monkeypatch.setattr(browser_worker.Settings, "load", lambda _root: settings)
    monkeypatch.setattr(browser_worker.sys, "argv", ["browser_worker", "--root", str(tmp_path)])
    monkeypatch.setattr(browser_worker.sys, "stdin", StringIO(json.dumps(wire)))
    seen = {}

    def authorize(_settings, payload, *, worker_authority=None):
        seen["payload"] = dict(payload)
        seen["authority"] = worker_authority

    monkeypatch.setattr(browser_worker, "authorize", authorize)
    monkeypatch.setattr(browser_worker, "publish", lambda *_args, **_kwargs: {"state": "unknown"})
    browser_worker.main()
    assert json.loads(capsys.readouterr().out) == {"state": "unknown"}
    assert "authority" not in seen["payload"]
    assert "publisher_invocation_id" not in seen["payload"]
    assert seen["authority"].dispatch_owner == "worker-1"


def test_worker_missing_opt_in_authority_fails_before_authorize(monkeypatch, tmp_path, capsys):
    settings = SimpleNamespace(
        root=tmp_path, hash="d" * 64,
        app={"max": {"adapter_mode": "browser", "browser": {"worker_lock_proof_required": True}}},
    )
    request = {"action": "publish", "config_hash": "d" * 64, "request_id": "dispatch-1",
               "chat_id": "-1001", "text": "synthetic body", "attachment": None,
               "publisher_invocation_id": "e" * 32}
    monkeypatch.setattr(browser_worker.Settings, "load", lambda _root: settings)
    monkeypatch.setattr(browser_worker.sys, "argv", ["browser_worker", "--root", str(tmp_path)])
    monkeypatch.setattr(browser_worker.sys, "stdin", StringIO(json.dumps(request)))
    monkeypatch.setattr(browser_worker, "authorize", lambda *_args, **_kwargs: pytest.fail("must fail preflight"))
    browser_worker.main()
    assert json.loads(capsys.readouterr().out) == {"code": "MAX_BROWSER_AUTHORITY_REQUIRED"}


def test_hub_send_binds_authority_from_live_dispatch_and_target(monkeypatch):
    monkeypatch.setattr("max_postiz_agent.server_state.require_running", lambda _core: None)
    captured = {}
    proof = _context().proof

    class Publisher:
        def publish(self, *args, **kwargs):
            captured["args"], captured["kwargs"] = args, kwargs
            return "queued-to-worker"

    core = SimpleNamespace(
        settings=SimpleNamespace(hash="d" * 64, app={"max": {"browser": {
            "worker_lock_proof_required": True,
        }}}),
        editorial_leader_proof=proof,
        editorial_leader_check=lambda: captured.setdefault("leader_checked", True),
        bridge=SimpleNamespace(guard_send=lambda *_args: None),
        publisher=Publisher(),
    )
    dispatch = SimpleNamespace(
        id="dispatch-1", owner="worker-1", snapshot_hash="b" * 64,
        snapshot={"body": "synthetic", "media": []},
    )
    target = SimpleNamespace(
        route="max_browser", destination="-1001", id="max-news", binding_hash="c" * 64,
    )

    assert HubService._send(core, dispatch, target) == "queued-to-worker"
    assert captured["leader_checked"] is True
    assert captured["kwargs"]["request_id"] == "dispatch-1"
    authority = captured["kwargs"]["_worker_authority"]
    assert authority.dispatch_owner == "worker-1"
    assert authority.snapshot_hash == "b" * 64
    assert authority.target_id == "max-news"
    assert authority.target_binding_hash == "c" * 64


def test_hub_send_keeps_legacy_max_invocation_arguments(monkeypatch):
    monkeypatch.setattr("max_postiz_agent.server_state.require_running", lambda _core: None)
    captured = {}

    class Publisher:
        def publish(self, *args, **kwargs):
            captured["args"], captured["kwargs"] = args, kwargs
            return "legacy"

    core = SimpleNamespace(
        settings=SimpleNamespace(hash="d" * 64, app={"max": {"browser": {}}}),
        bridge=SimpleNamespace(guard_send=lambda *_args: None), publisher=Publisher(),
    )
    dispatch = SimpleNamespace(id="dispatch-1", snapshot={"body": "legacy", "media": []})
    target = SimpleNamespace(route="max_browser", destination="-1001")
    assert HubService._send(core, dispatch, target) == "legacy"
    assert captured["args"] == ("-1001", "legacy", None)
    assert captured["kwargs"] == {"request_id": "dispatch-1"}


def test_hub_send_opt_in_without_current_holder_proof_fails_before_publisher(monkeypatch):
    monkeypatch.setattr("max_postiz_agent.server_state.require_running", lambda _core: None)
    core = SimpleNamespace(
        settings=SimpleNamespace(hash="d" * 64, app={"max": {"browser": {
            "worker_lock_proof_required": True,
        }}}),
        bridge=SimpleNamespace(guard_send=lambda *_args: None),
        publisher=SimpleNamespace(publish=lambda *_args, **_kwargs: pytest.fail("must fail closed")),
    )
    dispatch = SimpleNamespace(id="dispatch-1", snapshot={"body": "body", "media": []})
    target = SimpleNamespace(route="max_browser", destination="-1001", id="max-news",
                             binding_hash="c" * 64)
    with pytest.raises(AgentError, match="MAX_BROWSER_AUTHORITY_REQUIRED"):
        HubService._send(core, dispatch, target)
