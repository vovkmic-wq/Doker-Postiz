"""Focused checks for the contract-bound C03 service layer."""

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import state_store_service as service


CONTRACT_DIR = Path(__file__).parents[1] / "contracts/recipes-v1/specs/integration"


def test_contract_is_pinned_and_unfinished_operations_are_reported():
    handoffs, openapi, schemas = service._load_contract(CONTRACT_DIR)
    assert handoffs["contract_sha256"] == service.CONTRACT_SHA256
    service._SCHEMA_ROOT = schemas
    credentials = [{"token_sha256": hashlib.sha256(b"synthetic").hexdigest(),
                    "role": "S01", "subject": "test-editor"}]
    app = service.create_app(store=object(), credentials=credentials, contract_dir=CONTRACT_DIR)
    assert "state.write" in app.state.supported_operations
    assert "state.ack_outbox" in app.state.supported_operations
    assert "state.bind_claim" in app.state.supported_operations
    assert "state.inspect_binding" in app.state.supported_operations
    assert "state.renew_claim" in app.state.supported_operations
    assert "state.revoke_claim" in app.state.supported_operations
    assert "state.ack_outbox" not in app.state.missing_operations
    assert "state.bind_claim" not in app.state.missing_operations
    assert "state.begin_effect" not in app.state.missing_operations
    assert "state.inspect_effect" not in app.state.missing_operations
    assert "state.inspect_job_effects" not in app.state.missing_operations
    assert "state.use_effect" not in app.state.missing_operations
    assert set(app.state.missing_operations) == set()


def test_effect_permit_is_stable_and_view_never_exposes_it():
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    store = service.PostgresStateStore(lambda: None, permit_key=b"synthetic-permit-key-32-bytes-long")
    row = {"effect_id": "effect-test-1", "request_hash": "a" * 64,
           "grant_binding_id": "binding-test-1", "resource_fence": 2,
           "executor_role": "S23", "executor_identity": "max-browser-test"}
    token_a = store._permit_token(row)
    token_b = store._permit_token(row)
    assert token_a == token_b and len(token_a) == 43
    view = service._effect_view({"state": "prepared", **row, "kind": "publish_send",
                                 "operation_id": "send-step-1", "input_hash": "b" * 64,
                                 "job_id": "job-test-1", "step": "max_send", "step_index": 0,
                                 "resource_kind": "recipe", "resource_id": "recipe-test-1",
                                 "created_at": now, "permit_not_after": now})
    assert view["state"] == "prepared" and "permit_token" not in view


def test_s03_new_send_gate_requires_required_mode_and_valid_scoped_receipt(monkeypatch):
    store = service.PostgresStateStore(lambda: None, storage_admission_env={
        "EDITORIAL_STORAGE_ADMISSION_MODE": "required",
        "EDITORIAL_INSTANCE_ID": "news-channel", "EDITORIAL_PROFILE": "news",
    })
    expected = {
        "allowed": True, "state": "warning", "reason_code": "STORAGE_ADMISSION_WARNING",
        "policy_id": "policy-news", "policy_revision": 2, "policy_sha256": "c" * 64,
        "snapshot_sha256": "d" * 64, "operation": "new_send", "profile": "news",
        "instance_id": "news-channel",
    }
    calls = []
    monkeypatch.setattr("storage_admission.check_storage_admission",
                        lambda *args, **kwargs: calls.append((args, kwargs)) or expected)
    assert store._admit_new_send() == expected
    assert calls[0][0] == ("new_send",)
    assert calls[0][1]["instance_id"] == "news-channel"
    assert calls[0][1]["profile"] == "news"

    unconfigured = service.PostgresStateStore(lambda: None, storage_admission_env={})
    with pytest.raises(service.StateStoreError, match="STORAGE_ADMISSION_CONFIGURATION_REQUIRED"):
        unconfigured._admit_new_send()

    monkeypatch.setattr("storage_admission.check_storage_admission",
                        lambda *_args, **_kwargs: {**expected, "instance_id": "other-profile"})
    with pytest.raises(service.StateStoreError, match="STORAGE_ADMISSION_RECEIPT_INVALID"):
        store._admit_new_send()

    monkeypatch.setattr("storage_admission.check_storage_admission", lambda *_args, **_kwargs: {
        "allowed": False, "state": "blocked", "reason_code": "STORAGE_ADMISSION_HARD_FLOOR",
        "policy_id": None, "policy_revision": None,
    })
    with pytest.raises(service.StateStoreError, match="STORAGE_ADMISSION_HARD_FLOOR") as blocked:
        store._admit_new_send()
    assert blocked.value.status == 429


def test_s03_compose_requires_signed_storage_inputs_and_bundles_evaluator():
    import yaml

    root = Path(__file__).parents[1]
    compose = yaml.safe_load((root / "profiles/compose.state-store.yaml").read_text())
    service_config = compose["services"]["state-store"]
    environment = service_config["environment"]
    assert environment["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
    assert environment["EDITORIAL_INSTANCE_ID"] == "${EDITORIAL_INSTANCE_ID:?Set the isolated editorial instance ID}"
    assert environment["EDITORIAL_PROFILE"] == "${EDITORIAL_PROFILE:?Set the isolated editorial profile}"
    assert environment["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"] == "/run/storage-admission"
    assert environment["EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE"] == "/run/secrets/s03_storage_policy_public_key"
    assert environment["EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE"] == "/run/secrets/s03_storage_snapshot_public_key"
    admission_mount = next(entry for entry in service_config["volumes"]
                           if isinstance(entry, dict) and entry.get("target") == "/run/storage-admission")
    assert admission_mount["type"] == "bind" and admission_mount["read_only"] is True
    assert admission_mount["bind"] == {"create_host_path": False}
    assert "s03_storage_policy_public_key" in service_config["secrets"]
    assert "s03_storage_snapshot_public_key" in service_config["secrets"]
    dockerfile = (root / "profiles/Dockerfile.state-store").read_text()
    for module in ("storage_admission.py", "storage_governance.py",
                   "storage_governance_runtime.py"):
        assert module in dockerfile


def test_effect_audit_redacts_capability_but_retains_exact_request_hash():
    request = {"permit": {"effect_id": "effect-test-2", "permit_token": "raw-capability"},
               "operation_id": "step-test-2", "input_hash": "a" * 64}
    reply = {"state": "prepared", "permit": {"effect_id": "effect-test-2",
             "permit_token": "reply-capability"}}

    class Cursor:
        args = None

        def execute(self, query, args):
            self.args = args

    cursor = Cursor()
    row = {"effect_id": "effect-test-2"}
    principal = {"role": "S23", "subject": "max-browser-test"}
    service.PostgresStateStore._record_effect_event(cursor, row, "consume", request, reply, principal)
    assert cursor.args[4] == service.digest(request)
    assert "raw-capability" not in str(cursor.args[5].obj)
    assert "reply-capability" not in str(cursor.args[6].obj)
    assert "permit_token_sha256" in str(cursor.args[6].obj["permit"])


@pytest.mark.parametrize(
    ("kind", "step", "admission_expected"),
    [
        ("publish_send", "max_send", True),
        ("publish_send", "telegram_send", True),
        ("model_call", "madlad_translate", False),
    ],
)
def test_send_admission_receipt_is_bound_to_consume_event_before_transport_attempt(
        monkeypatch, kind, step, admission_expected):
    now = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    binding_id = "binding-storage-send"
    effect_id = "effect-storage-send"
    operation_id = "operation-storage-send"
    input_hash = "b" * 64
    permit_row = {
        "effect_id": effect_id, "request_hash": "a" * 64, "grant_binding_id": binding_id,
        "resource_fence": 5, "executor_role": "S23", "executor_identity": "browser-test",
        "operation_id": operation_id, "input_hash": input_hash, "kind": kind,
        "step": step, "step_index": 0, "state": "prepared", "job_id": "job-send",
        "resource_kind": "recipe", "resource_id": "recipe-send", "permit_not_after": now + timedelta(minutes=1),
    }
    store = service.PostgresStateStore(lambda: None, permit_key=b"synthetic-permit-key-32-bytes-long")
    permit = service.PostgresStateStore._effect_permit(permit_row, store._permit_token(permit_row))
    permit_row["permit_token_hash"] = hashlib.sha256(permit["permit_token"].encode()).hexdigest()
    receipt = {
        "allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
        "policy_id": "policy-news", "policy_revision": 2, "policy_sha256": "c" * 64,
        "snapshot_sha256": "d" * 64, "operation": "new_send", "profile": "news",
        "instance_id": "news-channel",
    }
    admission_calls = []
    monkeypatch.setattr(store, "_admit_new_send", lambda: admission_calls.append(True) or receipt)
    statements = []
    event_args = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, args=None):
            statements.append(query)
            if query.startswith("INSERT INTO s03.effect_event"):
                event_args.append(args)

        def fetchone(self):
            query = statements[-1]
            if "claim_binding" in query:
                return {"state": "active", "not_after": now + timedelta(minutes=1),
                        "resource_fence": 5}
            if "resource_fence" in query:
                return {"fence": 5}
            if "clock_timestamp" in query:
                return {"now": now}
            if query.startswith("UPDATE s03.effect_allowance"):
                return {**permit_row, "state": "consumed", "consumed_at": now}
            return permit_row

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self, **_kwargs):
            return Cursor()

    store.connection_factory = Connection
    request = {"permit": permit, "kind": kind, "step": step, "step_index": 0,
               "operation_id": operation_id, "input_hash": input_hash}
    result = store.use_effect(request, {"role": "S23", "subject": "browser-test"})

    assert result["state"] == "granted_once"
    consume_query = next(index for index, query in enumerate(statements)
                         if query.startswith("UPDATE s03.effect_allowance"))
    assert event_args
    saved_request = event_args[0][5].obj
    assert ("storage_admission" in saved_request) is admission_expected
    assert admission_calls == ([True] if admission_expected else [])
    if admission_expected:
        assert saved_request["storage_admission"] == receipt
        assert service.digest({**request, "storage_admission": receipt}) == event_args[0][4]
    else:
        assert service.digest(request) == event_args[0][4]
    assert statements.index("SELECT clock_timestamp() AS now") < consume_query
    assert receipt["operation"] == "new_send"


@pytest.mark.parametrize(
    ("initial_state", "expected_error", "admission_expected"),
    [
        ("prepared", "STORAGE_ADMISSION_BLOCKED", True),
        ("consumed", "EFFECT_ALREADY_CONSUMED", False),
    ],
)
def test_new_send_gate_blocks_before_consume_and_skips_spent_replay(
        monkeypatch, initial_state, expected_error, admission_expected):
    now = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    row = {"effect_id": "effect-blocked", "request_hash": "a" * 64,
           "grant_binding_id": "binding-blocked", "resource_fence": 5,
           "executor_role": "S23", "executor_identity": "browser-test",
           "operation_id": "operation-blocked", "input_hash": "b" * 64,
           "kind": "publish_send", "step": "max_send", "step_index": 0,
           "state": initial_state, "job_id": "job-blocked", "resource_kind": "recipe",
           "resource_id": "recipe-blocked", "permit_not_after": now + timedelta(minutes=1)}
    store = service.PostgresStateStore(lambda: None, permit_key=b"synthetic-permit-key-32-bytes-long")
    permit = service.PostgresStateStore._effect_permit(row, store._permit_token(row))
    row["permit_token_hash"] = hashlib.sha256(permit["permit_token"].encode()).hexdigest()
    statements = []

    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def execute(self, query, _args=None): statements.append(query)
        def fetchone(self):
            query = statements[-1]
            if "claim_binding" in query:
                return {"state": "active", "not_after": now + timedelta(minutes=1), "resource_fence": 5}
            if "resource_fence" in query:
                return {"fence": 5}
            if "clock_timestamp" in query:
                return {"now": now}
            return row

    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def cursor(self, **_kwargs): return Cursor()

    store.connection_factory = Connection
    admission_calls = []
    def blocked():
        admission_calls.append(True)
        raise service.StateStoreError("STORAGE_ADMISSION_BLOCKED", 429)
    monkeypatch.setattr(store, "_admit_new_send", blocked)
    request = {"permit": permit, "kind": "publish_send", "step": "max_send", "step_index": 0,
               "operation_id": "operation-blocked", "input_hash": "b" * 64}
    with pytest.raises(service.StateStoreError, match=expected_error):
        store.use_effect(request, {"role": "S23", "subject": "browser-test"})
    assert admission_calls == ([True] if admission_expected else [])
    assert not any(query.startswith("UPDATE s03.effect_allowance") for query in statements)
    assert not any(query.startswith("INSERT INTO s03.effect_event") for query in statements)


def test_job_effect_scan_uses_fixed_watermark_and_parent_scope():
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    base = {"state": "prepared", "kind": "publish_send", "operation_id": "step-op",
            "input_hash": "b" * 64, "executor_role": "S23", "executor_identity": "browser-test",
            "job_id": "job-effects", "step": "max_send", "resource_kind": "recipe",
            "resource_id": "recipe-effects", "grant_binding_id": "binding-effects",
            "resource_fence": 3, "created_at": now, "permit_not_after": now,
            "step_index": 0}
    first = {**base, "effect_id": "effect-1", "begin_sequence": 4}
    second = {**base, "effect_id": "effect-2", "begin_sequence": 7}

    class Cursor:
        def __init__(self, rows):
            self.rows = rows
            self.query = ""
            self.args = None

        def execute(self, query, args):
            self.query, self.args = query, args

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def fetchone(self):
            return {"watermark": 8}

        def fetchall(self):
            return self.rows

    class Connection:
        def __init__(self, rows):
            self.rows = rows

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def cursor(self, **_):
            cursor = Cursor(self.rows)
            cursors.append(cursor)
            return cursor

    cursors = []
    batches = [[], [first, second], [second]]
    key = b"synthetic-permit-key-32-bytes-long"
    store = service.PostgresStateStore(lambda: Connection(batches.pop(0)), permit_key=key)
    request = {"job_id": "job-effects", "operation_id": "parent-op", "input_hash": "a" * 64,
               "limit": 1}
    page1 = store.inspect_job_effects(request)
    assert [item["effect_id"] for item in page1["effects"]] == ["effect-1"]
    cursor = service._decode_signed_cursor(page1["next_cursor"], key,
                                           kind="job-effects", namespace="job-effects-v1")
    assert cursor == {"kind": "job-effects", "job_id": "job-effects", "operation_id": "parent-op",
                      "input_hash": "a" * 64, "watermark": 8, "after": 4}
    page2 = store.inspect_job_effects({**request, "cursor": page1["next_cursor"]})
    assert [item["effect_id"] for item in page2["effects"]] == ["effect-2"]
    assert cursors[0].args == ("job-effects", "parent-op", "a" * 64)
    assert cursors[1].args == ("job-effects", "parent-op", "a" * 64, 8, 0, 2)
    assert cursors[2].args == ("job-effects", "parent-op", "a" * 64, 8, 4, 2)
    with pytest.raises(service.StateStoreError, match="INVALID_INPUT"):
        store.inspect_job_effects({**request, "cursor": service._encode_signed_cursor({
            "kind": "job-effects", "job_id": "other-job", "operation_id": "parent-op",
            "input_hash": "a" * 64, "watermark": 8, "after": 4}, key,
            namespace="job-effects-v1")})
    tampered = page1["next_cursor"][:-1] + ("A" if page1["next_cursor"][-1] != "A" else "B")
    with pytest.raises(service.StateStoreError, match="INVALID_INPUT"):
        store.inspect_job_effects({**request, "cursor": tampered})


@pytest.mark.parametrize(
    ("error_code", "expected_category", "expected_recovery"),
    [
        (None, None, None),
        ("STORAGE_ADMISSION_HARD_FLOOR", "policy", "wait"),
        ("STORAGE_ADMISSION_POLICY_SIGNATURE_INVALID", "dependency", "operator"),
    ],
)
def test_begin_and_use_effect_routes_validate_contract_and_role(
        error_code, expected_category, expected_recovery):
    from fastapi.testclient import TestClient

    class EffectStore:
        def __init__(self):
            self.error_code = error_code

        def begin_effect(self, request, principal):
            assert principal["role"] == "S21"
            return {"state": "prepared", "permit": {
                "effect_id": request["effect_id"], "operation_id": request["operation_id"],
                "input_hash": request["input_hash"], "grant_binding_id": request["grant"]["binding_id"],
                "resource_fence": request["grant"]["resource_fence"], "executor_role": "S23",
                "executor_identity": "max-browser-test", "permit_token": "A" * 43,
                "not_after": "2026-11-26T12:00:30Z"}}

        def use_effect(self, request, principal):
            assert principal == {"role": "S23", "subject": "max-browser-test"}
            if self.error_code:
                raise service.StateStoreError(self.error_code, 429)
            return {"state": "granted_once", "effect_id": request["permit"]["effect_id"],
                    "consumed_at": "2026-11-26T12:00:01Z"}

    tokens = {"publisher": "synthetic-publisher", "browser": "synthetic-browser"}
    credentials = [
        {"token_sha256": hashlib.sha256(tokens["publisher"].encode()).hexdigest(),
         "role": "S21", "subject": "publisher-test"},
        {"token_sha256": hashlib.sha256(tokens["browser"].encode()).hexdigest(),
         "role": "S23", "subject": "max-browser-test"},
    ]
    app = service.create_app(store=EffectStore(), credentials=credentials, contract_dir=CONTRACT_DIR)
    common = {"X-Recept-Contract": service.CONTRACT_VERSION,
              "X-Recept-Contract-SHA256": service.CONTRACT_SHA256}
    proof = {"resource": {"kind": "recipe", "id": "recipe-effect-route"},
             "binding_id": "binding-effect-route", "job_id": "job-effect-route", "queue_epoch": 1,
             "operation_id": "parent-operation-route", "input_hash": "a" * 64, "resource_fence": 1}
    begin = {"effect_id": "effect-route", "kind": "publish_send", "step": "max_send", "step_index": 0,
             "operation_id": "step-operation-route", "input_hash": "b" * 64, "trace_id": "trace-route",
             "grant": proof, "executor_role": "S23", "executor_identity": "max-browser-test"}
    permit = {"effect_id": "effect-route", "operation_id": "step-operation-route", "input_hash": "b" * 64,
              "grant_binding_id": "binding-effect-route", "resource_fence": 1, "executor_role": "S23",
              "executor_identity": "max-browser-test", "permit_token": "A" * 43,
              "not_after": "2026-11-26T12:00:30Z"}
    use = {"permit": permit, "kind": "publish_send", "step": "max_send", "step_index": 0,
           "operation_id": "step-operation-route", "input_hash": "b" * 64}
    with TestClient(app) as client:
        prepared = client.post("/v1/state-store/begin-effect", headers={**common,
                              "Authorization": "Bearer " + tokens["publisher"]}, json=begin)
        assert prepared.status_code == 200 and prepared.json()["state"] == "prepared"
        consumed = client.post("/v1/state-store/use-effect", headers={**common,
                               "Authorization": "Bearer " + tokens["browser"]}, json=use)
        if error_code is None:
            assert consumed.status_code == 200 and consumed.json()["state"] == "granted_once"
        else:
            assert consumed.status_code == 429
            assert consumed.json()["code"] == error_code
            assert consumed.json()["category"] == expected_category
            assert consumed.json()["recovery"] == expected_recovery


def test_s23_can_inspect_active_binding_read_only_and_s21_is_denied():
    from fastapi.testclient import TestClient

    active = {"state": "active", "grant": {
        "resource": {"kind": "recipe", "id": "recipe-binding"},
        "binding_id": "binding-active", "job_id": "job-active", "queue_epoch": 2,
        "operation_id": "operation-active", "input_hash": "a" * 64,
        "worker_id": "max-browser-test", "resource_fence": 3,
        "not_after": "2026-11-26T12:00:20Z",
    }}

    class BindingStore:
        def inspect_binding(self, resource, binding_id):
            assert resource == active["grant"]["resource"]
            assert binding_id == active["grant"]["binding_id"]
            return active

    tokens = {"browser": "synthetic-browser-lookup", "publisher": "synthetic-publisher-lookup"}
    credentials = [
        {"token_sha256": hashlib.sha256(tokens["browser"].encode()).hexdigest(),
         "role": "S23", "subject": "max-browser-test"},
        {"token_sha256": hashlib.sha256(tokens["publisher"].encode()).hexdigest(),
         "role": "S21", "subject": "publisher-test"},
    ]
    app = service.create_app(store=BindingStore(), credentials=credentials,
                             contract_dir=CONTRACT_DIR)
    common = {"X-Recept-Contract": service.CONTRACT_VERSION,
              "X-Recept-Contract-SHA256": service.CONTRACT_SHA256}
    payload = {"resource": active["grant"]["resource"],
               "binding_id": active["grant"]["binding_id"]}
    with TestClient(app) as client:
        accepted = client.post("/v1/state-store/inspect-binding",
                               headers={**common, "Authorization": "Bearer " + tokens["browser"]},
                               json=payload)
        denied = client.post("/v1/state-store/inspect-binding",
                             headers={**common, "Authorization": "Bearer " + tokens["publisher"]},
                             json=payload)
    assert accepted.status_code == 200 and accepted.json() == active
    assert denied.status_code == 403


def test_record_effect_route_is_executor_scoped_and_contract_validated():
    from fastapi.testclient import TestClient

    class RecordStore:
        def record_effect(self, request, principal):
            assert principal == {"role": "S23", "subject": "max-browser-test"}
            assert request["outcome"]["state"] == "unknown"
            return {"state": "late_evidence", "effect_id": request["effect_id"],
                    "audit_id": "audit-effect-route"}

    bearer = "synthetic-browser-record"
    credentials = [{"token_sha256": hashlib.sha256(bearer.encode()).hexdigest(),
                    "role": "S23", "subject": "max-browser-test"}]
    app = service.create_app(store=RecordStore(), credentials=credentials, contract_dir=CONTRACT_DIR)
    headers = {"X-Recept-Contract": service.CONTRACT_VERSION,
               "X-Recept-Contract-SHA256": service.CONTRACT_SHA256,
               "Authorization": "Bearer " + bearer}
    request = {"effect_id": "effect-record-route", "operation_id": "step-record-route",
               "input_hash": "b" * 64, "result_id": "result-record-route",
               "outcome": {"state": "unknown", "evidence": [], "error": {
                   "code": "HTTP_TIMEOUT", "category": "timeout",
                   "message": "No response was observed.", "recovery": "reconcile"}}}
    with TestClient(app) as client:
        accepted = client.post("/v1/state-store/record-effect", headers=headers, json=request)
        assert accepted.status_code == 200 and accepted.json()["state"] == "late_evidence"
        wrong_role = client.post("/v1/state-store/record-effect", headers={**headers,
                                      "Authorization": "Bearer " + bearer + "-wrong"}, json=request)
        assert wrong_role.status_code == 403
        invalid = client.post("/v1/state-store/record-effect", headers=headers,
                              json={**request, "unexpected": True})
        assert invalid.status_code == 400


def test_reconcile_effect_route_validates_request_and_dispatches_authorized_owner():
    from fastapi.testclient import TestClient

    class ReconcileStore:
        def reconcile_effect(self, request, principal):
            assert principal == {"role": "S21", "subject": "publisher-test"}
            assert request["decision"] == "proven_absent"
            effect = {"state": "reconciled", "effect_id": request["effect_id"],
                      "kind": "publish_send", "operation_id": request["operation_id"],
                      "input_hash": request["input_hash"], "decision": "proven_absent",
                      "evidence": request["evidence"], "audit_id": "audit-reconcile-route",
                      "job_id": "job-reconcile-route", "step": "max_send", "step_index": 0,
                      "resource": {"kind": "recipe", "id": "recipe-reconcile-route"},
                      "grant_binding_id": "binding-reconcile-route", "resource_fence": 7}
            return {"effect": effect, "audit_id": "audit-reconcile-route"}

    bearer = "synthetic-publisher-reconcile"
    credentials = [{"token_sha256": hashlib.sha256(bearer.encode()).hexdigest(),
                    "role": "S21", "subject": "publisher-test"}]
    app = service.create_app(store=ReconcileStore(), credentials=credentials, contract_dir=CONTRACT_DIR)
    headers = {"X-Recept-Contract": service.CONTRACT_VERSION,
               "X-Recept-Contract-SHA256": service.CONTRACT_SHA256,
               "Authorization": "Bearer " + bearer}
    request = {"effect_id": "effect-reconcile-route", "operation_id": "step-reconcile-route",
               "input_hash": "c" * 64, "decision_id": "decision-reconcile-route",
               "decision": "proven_absent", "evidence": [{"asset_id": "asset-reconcile-route",
                   "revision": 1, "sha256": "d" * 64}], "reason": "Readback proves no publication."}
    with TestClient(app) as client:
        accepted = client.post("/v1/state-store/reconcile-effect", headers=headers, json=request)
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["effect"]["decision"] == "proven_absent"
        invalid = client.post("/v1/state-store/reconcile-effect", headers=headers,
                              json={**request, "decision": "retry"})
        assert invalid.status_code == 400


def test_claim_reply_preserves_revocation_barrier_and_marks_expiry():
    now = datetime.now(timezone.utc)
    row = {"state": "active", "kind": "recipe", "resource_id": "recipe-claim-test",
           "binding_id": "binding-claim-test", "job_id": "job-claim-test", "queue_epoch": 1,
           "operation_id": "op-claim-test", "input_hash": "a" * 64, "worker_id": "worker-test",
           "resource_fence": 7, "not_after": now - timedelta(seconds=1), "barrier": None}
    expired = service._binding_reply(row, now)
    assert expired["state"] == "expired" and expired["grant"]["resource_fence"] == 7
    row["state"] = "revoked"
    row["barrier"] = {"resource": {"kind": "recipe", "id": "recipe-claim-test"},
                      "binding_id": "binding-claim-test", "resource_fence": 8,
                      "blocked_at": service.utc_text(now)}
    assert service._binding_reply(row, now) == {"state": "revoked", "barrier": row["barrier"]}


def test_outbox_ack_is_contract_gated_to_s02_and_returns_correlated_receipt():
    from fastapi.testclient import TestClient

    class AckStore:
        def __init__(self):
            self.request = None

        def ack_outbox(self, request):
            self.request = request
            return {"event_id": request["event_id"], "job_id": request["job_id"],
                    "acked_at": "2026-11-26T12:00:00Z"}

    raw_tokens = {"relay": "synthetic-relay-token", "editor": "synthetic-editor-token"}
    credentials = [
        {"token_sha256": hashlib.sha256(token.encode()).hexdigest(), "role": role,
         "subject": f"test-{role.lower()}"}
        for role, token in (("S02", raw_tokens["relay"]), ("S01", raw_tokens["editor"]))
    ]
    store = AckStore()
    app = service.create_app(store=store, credentials=credentials, contract_dir=CONTRACT_DIR)
    headers = {"X-Recept-Contract": service.CONTRACT_VERSION,
               "X-Recept-Contract-SHA256": service.CONTRACT_SHA256,
               "Authorization": f"Bearer {raw_tokens['relay']}"}
    payload = {"event_id": "event-ack-test-1", "idempotency_key": "outbox-ack-test-1",
               "job_id": "job-ack-test-1", "input_hash": "a" * 64}
    with TestClient(app) as client:
        accepted = client.post("/v1/state-store/ack-outbox", json=payload, headers=headers)
        assert accepted.status_code == 200
        assert accepted.json() == {"event_id": payload["event_id"], "job_id": payload["job_id"],
                                   "acked_at": "2026-11-26T12:00:00Z"}
        assert store.request == payload
        denied = client.post("/v1/state-store/ack-outbox", json=payload,
                             headers={**headers, "Authorization": f"Bearer {raw_tokens['editor']}"})
        assert denied.status_code == 403


def test_state_write_hash_excludes_signature_but_not_pin_identity():
    base = {"command_id": "cmd-test-1", "command_hash": "0" * 64,
            "asset_pin_receipts": [{"pin": {"reference_id": "ref-1"}, "signature": "one"}]}
    first = service._command_hash(base)
    base["asset_pin_receipts"][0]["signature"] = "two"
    assert service._command_hash(base) == first
    base["asset_pin_receipts"][0]["pin"]["reference_id"] = "ref-2"
    assert service._command_hash(base) != first


def test_pin_receipt_requires_trusted_ed25519_signature():
    _, _, schemas = service._load_contract(CONTRACT_DIR)
    service._SCHEMA_ROOT = schemas
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    signed = {
        "pin": {"asset": {"asset_id": "asset-test-1", "revision": 1,
                           "sha256": "a" * 64},
                "reference_id": "recipe-test-1", "scope": "preparation"},
        "pinned_at": "2026-11-26T10:00:00Z", "issuer": "artifact-store",
        "key_id": "test-pin-key",
    }
    import base64
    receipt = {**signed, "signature": base64.urlsafe_b64encode(
        private.sign(service.canonical(signed))).decode("ascii").rstrip("=")}
    refs = service._verify_pin_receipts([receipt], {"test-pin-key": public})
    assert refs == {("asset-test-1", 1, "a" * 64)}
    receipt["signature"] = "A" * 86
    with pytest.raises(service.StateStoreError, match="ASSET_PIN_INVALID"):
        service._verify_pin_receipts([receipt], {"test-pin-key": public})


def test_person_role_write_scopes_are_separate():
    assert service.PERSON_KINDS["viewer"] == set()
    assert service.PERSON_KINDS["operator"] == {"pause"}
    assert "settings" not in service.PERSON_KINDS["editor"]
    assert "pause" not in service.PERSON_KINDS["editor"]
