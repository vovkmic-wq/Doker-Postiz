"""Input and transition guards for the NEWS durable preparation claim API."""

import pytest

from news_prepare_claims import begin_claim, recover_active_claim, transition_claim
from news_store import NewsStoreError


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
