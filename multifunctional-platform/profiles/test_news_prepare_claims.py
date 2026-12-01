"""Input and transition guards for the NEWS durable preparation claim API."""

import pytest
import json
from contextlib import nullcontext

from news_prepare_claims import (begin_claim, read_claim, record_language_check,
                                 recover_active_claim, transition_claim)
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


def _language_receipt(model="proxmox/qwen35-9b", *, result_hash="b"):
    return {"language": "ru", "confidence": 0.98, "reason_code": "RU_CONFIRMED",
            "model": model, "context_sha256": "a" * 64,
            "result_sha256": result_hash * 64,
            "native_completion": {"contract": "opencode-completed-generation-v1",
                                  "directory": "data/opencode-requests/00000000-0000-0000-0000-000000000001",
                                  "prompt_sha256": "c" * 64, "text_sha256": "d" * 64,
                                  "files": {name: "e" * 64 for name in (
                                      "intent.json", "session.json", "create.json", "create.raw",
                                      "response.json", "response.raw", "validated.json")}}
            }


class LanguageReceiptCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.connection.queries.append((query, params))
        if query.startswith("SELECT state FROM editorial_news.prepare_claims"):
            self.result = (self.connection.claim_state,) if self.connection.claim_state else None
        elif query.startswith("SELECT payload FROM editorial_news.prepare_claim_events"):
            model = params[-1]
            self.result = [(payload,) for payload in self.connection.events
                           if payload.get("receipt", {}).get("model") == model]
        elif query.startswith("INSERT INTO editorial_news.prepare_claim_events"):
            self.connection.events.append(json.loads(params[3]))

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.result or []


class LanguageReceiptConnection:
    def __init__(self, claim_state="claimed"):
        self.claim_state = claim_state
        self.events = []
        self.queries = []

    def transaction(self):
        return nullcontext()

    def cursor(self):
        return LanguageReceiptCursor(self)


def test_language_receipt_is_appended_before_ingestion_and_exact_replay_is_read_only():
    connection = LanguageReceiptConnection()
    receipt = _language_receipt()
    assert record_language_check(connection, instance_id="e3-news", observation_id="obs",
                                 claim_id="00000000-0000-0000-0000-000000000001",
                                 receipt=receipt) == "recorded"
    assert connection.events == [{"receipt": receipt}]
    assert "language_check" in connection.queries[-1][0]
    query_count = len(connection.queries)
    assert record_language_check(connection, instance_id="e3-news", observation_id="obs",
                                 claim_id="00000000-0000-0000-0000-000000000001",
                                 receipt=receipt) == "already_recorded"
    assert len(connection.queries) == query_count + 2
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_LANGUAGE_RECEIPT_CONFLICT"):
        record_language_check(connection, instance_id="e3-news", observation_id="obs",
                              claim_id="00000000-0000-0000-0000-000000000001",
                              receipt=_language_receipt(result_hash="f"))


def test_language_receipt_cannot_be_written_after_claim_leaves_claimed_state():
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_CLAIM_CHANGED"):
        record_language_check(LanguageReceiptConnection(claim_state="blocked_unknown"),
                              instance_id="e3-news", observation_id="obs",
                              claim_id="00000000-0000-0000-0000-000000000001",
                              receipt=_language_receipt())


def test_claim_identity_is_validated_before_database_access():
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_CLAIM_INVALID"):
        begin_claim(None, instance_id="../other", observation_id="obs", profile_revision="sha256:" + "b" * 64,
                    evidence_sha256="a" * 64)
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_CLAIM_INVALID"):
        begin_claim(None, instance_id="e3-news", observation_id="obs", profile_revision=1,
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
                profile_revision="sha256:" + "b" * 64, evidence_sha256="a" * 64, admission_receipt=receipt)
    event_payload = json.loads(connection.value.calls[1][1][3])
    assert event_payload["storage_admission"] == receipt
    assert event_payload["profile_revision"] == "sha256:" + "b" * 64


def test_begin_claim_rejects_malformed_storage_admission_receipt_before_writing():
    with pytest.raises(NewsStoreError, match="NEWS_PREPARE_ADMISSION_RECEIPT_INVALID"):
        begin_claim(None, instance_id="e3-news", observation_id="observation-4",
                    profile_revision="sha256:" + "b" * 64, evidence_sha256="a" * 64,
                    admission_receipt={"allowed": True})
