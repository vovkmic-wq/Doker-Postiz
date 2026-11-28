"""Input and transition guards for the NEWS durable preparation claim API."""

import pytest
import json

from news_prepare_claims import begin_claim, read_claim, recover_active_claim, transition_claim
from news_store import NewsStoreError


def test_partial_model_receipt_is_valid_only_as_unknown_fence():
    from news_prepare_claims import _validate_language_checks

    receipt = {"language": "ru", "confidence": 0.98, "reason_code": "RU_CONFIRMED",
               "model": "proxmox/qwen35-9b", "context_sha256": "a" * 64,
               "result_sha256": "b" * 64,
               "native_completion": {"contract": "opencode-completed-generation-v1",
                                     "directory": "data/opencode-requests/00000000-0000-0000-0000-000000000001",
                                     "prompt_sha256": "c" * 64, "text_sha256": "d" * 64,
                                     "files": {name: "e" * 64 for name in (
                                         "intent.json", "session.json", "create.json", "create.raw",
                                         "response.json", "response.raw", "validated.json")}}
               }
    _validate_language_checks([receipt], allow_partial=True)
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_TRANSITION_INVALID"):
        _validate_language_checks([receipt])
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_TRANSITION_INVALID"):
        _validate_language_checks([receipt, receipt], allow_partial=True)


def test_claim_identity_is_validated_before_database_access():
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_CLAIM_INVALID"):
        begin_claim(None, instance_id="../other", observation_id="obs", profile_revision=1,
                    evidence_sha256="a" * 64)


def test_state_machine_rejects_retry_transition_and_raw_result_fields():
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_TRANSITION_INVALID"):
        transition_claim(None, instance_id="e3-news", observation_id="obs", claim_id="bad-id",
                         expected_state="blocked_unknown", state="claimed")

    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_TRANSITION_INVALID"):
        transition_claim(None, instance_id="e3-news", observation_id="obs",
                         claim_id="00000000-0000-0000-0000-000000000001",
                         expected_state="model_started", state="completed",
                         details={"result": {"state": "ready", "publishable": False,
                                              "draft_revision": 1, "draft_sha256": "a" * 64,
                                              "raw_model_response": "private"}})


def test_interrupted_terminal_claim_cannot_be_recovered_as_a_retry():
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_CLAIM_NOT_ACTIVE"):
        recover_active_claim(None, instance_id="e3-news", observation_id="obs",
                             claim_id="00000000-0000-0000-0000-000000000001", state="completed")


def test_read_claim_returns_exact_durable_identity():
    class Cursor:
        def __init__(self):
            self.query = None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            self.query = (query, params)

        def fetchone(self):
            return ("00000000-0000-0000-0000-000000000001", "review_required", 4, "a" * 64)

    class Connection:
        def __init__(self):
            self.value = Cursor()

        def cursor(self):
            return self.value

    connection = Connection()
    result = read_claim(connection, instance_id="e3-news", observation_id="observation-4")
    assert result == {"claim_id": "00000000-0000-0000-0000-000000000001",
                      "state": "review_required", "profile_revision": 4,
                      "evidence_sha256": "a" * 64}
    assert connection.value.query[1] == ("e3-news", "observation-4")


def test_begin_claim_persists_storage_admission_hashes_in_immutable_event():
    from contextlib import nullcontext

    class Cursor:
        def __init__(self):
            self.calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            self.calls.append((query, params))

        def fetchone(self):
            return ("00000000-0000-0000-0000-000000000001", "claimed")

    class Connection:
        def __init__(self):
            self.value = Cursor()

        def cursor(self):
            return self.value

        def transaction(self):
            return nullcontext()

    receipt = {"allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
               "policy_id": "policy-4", "policy_revision": 4,
               "policy_sha256": "d" * 64, "snapshot_sha256": "e" * 64,
               "operation": "new_preparation", "profile": "news", "instance_id": "e3-news"}
    connection = Connection()
    begin_claim(connection, instance_id="e3-news", observation_id="observation-4",
                profile_revision=4, evidence_sha256="a" * 64, admission_receipt=receipt)
    event_payload = json.loads(connection.value.calls[1][1][3])
    assert event_payload["storage_admission"] == receipt


def test_begin_claim_rejects_malformed_storage_admission_receipt_before_writing():
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_ADMISSION_RECEIPT_INVALID"):
        begin_claim(None, instance_id="e3-news", observation_id="observation-4",
                    profile_revision=4, evidence_sha256="a" * 64,
                    admission_receipt={"allowed": True})
