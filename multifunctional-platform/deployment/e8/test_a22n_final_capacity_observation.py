"""Synthetic tests for the sequential final-observation coordinator."""

from __future__ import annotations

from datetime import timedelta
import sqlite3

import pytest

import a22n_capacity_replay as replay
import test_a22n_capacity_receipt_v3 as fixtures
from a22n_final_capacity_observation import (
    FinalCapacityObservationError,
    collect_two_final_capacity_observations,
)
from a22n_capacity_receipt_v3 import sign_capacity_receipt_v3


def _args(now):
    return {
        "pinned_observer_public_key": fixtures.PUBLIC_KEY,
        "expected_observer_id": fixtures.OBSERVER_ID,
        "expected_observer_key_id": fixtures.KEY_ID,
        "expected_policy_sha256": fixtures.POLICY_SHA,
        "expected_plan_sha256": fixtures.PLAN_SHA,
        "expected_runtime_binding_sha256": fixtures.RUNTIME_SHA,
        "expected_guest_boot_id": fixtures.BOOT_ID,
        "expected_docker_daemon_id": fixtures.DOCKER_ID,
        "expected_docker_data_root": fixtures.DOCKER_ROOT,
        "expected_docker_network_ids": fixtures.NETWORK_IDS,
        "expected_filesystems": fixtures.FILESYSTEMS,
        "now": now,
    }


def _receipt(challenge, sequence, observed_at, now):
    return sign_capacity_receipt_v3(
        challenge,
        sample=fixtures._sample(),
        network_ids=fixtures.NETWORK_IDS,
        observed_at=observed_at,
        sequence=sequence,
        observer_id=fixtures.OBSERVER_ID,
        key_id=fixtures.KEY_ID,
        signing_key=fixtures.PRIVATE_KEY,
        expected_policy_sha256=fixtures.POLICY_SHA,
        expected_plan_sha256=fixtures.PLAN_SHA,
        expected_runtime_binding_sha256=fixtures.RUNTIME_SHA,
        now=now,
    )


def _run(tmp_path, *, sequence_values=(41, 42), exchange=None, clock_values=None):
    ledger = tmp_path / "capacity-replay-v1" / "receipts.sqlite3"
    replay._initialize_test_ledger(ledger)
    call = 0
    timeline = iter(
        clock_values
        or [
            fixtures.NOW,
            fixtures.NOW + timedelta(seconds=1),
            fixtures.NOW + timedelta(seconds=2),
            fixtures.NOW + timedelta(seconds=3),
        ]
    )

    def clock():
        return next(timeline)

    def observer(challenge):
        nonlocal call
        current = call
        call += 1
        if exchange is not None:
            return exchange(challenge, current)
        observed_at = fixtures.NOW + timedelta(seconds=2 * current)
        return _receipt(
            challenge, sequence_values[current], observed_at, observed_at + timedelta(seconds=1)
        )

    def consume(challenge, receipt, now):
        return replay._consume_for_test(
            challenge,
            receipt,
            replay_path=ledger,
            verifier_args=_args(now),
        )

    result = collect_two_final_capacity_observations(
        policy_sha256=fixtures.POLICY_SHA,
        plan_sha256=fixtures.PLAN_SHA,
        runtime_binding_sha256=fixtures.RUNTIME_SHA,
        observer_exchange=observer,
        consume_verified_receipt=consume,
        clock=clock,
    )
    return result, call, ledger


def test_two_fresh_observations_are_sequential_durable_and_non_authorizing(tmp_path):
    result, calls, ledger = _run(tmp_path)
    assert calls == 2
    assert result["status"] == "two_sequential_capacity_observations_verified_not_authorized"
    assert result["executable"] is False
    assert [row["sequence"] for row in result["observations"]] == [41, 42]
    assert (
        result["observations"][0]["challenge_sha256"]
        != result["observations"][1]["challenge_sha256"]
    )
    assert result["observations"][0]["observed_at"] < result["observations"][1]["observed_at"]
    with sqlite3.connect(ledger) as connection:
        assert connection.execute("SELECT count(*) FROM consumed_capacity_receipts").fetchone() == (
            2,
        )


def test_reused_first_receipt_is_rejected_without_retry(tmp_path):
    first_receipt = None

    def exchange(challenge, index):
        nonlocal first_receipt
        if index == 1:
            return first_receipt
        first_receipt = _receipt(
            challenge,
            41,
            fixtures.NOW,
            fixtures.NOW + timedelta(seconds=1),
        )
        return first_receipt

    with pytest.raises(ValueError, match="A22N_CHALLENGE_RECEIPT_REPLAY"):
        _run(tmp_path, exchange=exchange)


def test_reused_sequence_is_rejected_by_durable_replay_consumer(tmp_path):
    with pytest.raises(ValueError, match="A22N_CHALLENGE_SEQUENCE_REPLAY"):
        _run(tmp_path, sequence_values=(41, 41))


def test_duplicate_challenge_is_rejected_before_second_exchange(tmp_path):
    calls = 0
    challenge = None

    def repeated_exchange(raw, index):
        nonlocal calls, challenge
        calls += 1
        if index == 1:
            raise AssertionError("duplicate challenge must be rejected before exchange")
        challenge = raw
        return _receipt(raw, 41, fixtures.NOW, fixtures.NOW + timedelta(seconds=1))

    # Force the random challenge constructor to return the same canonical bytes.
    import a22n_final_capacity_observation as coordinator

    original = coordinator.create_capacity_challenge
    try:
        coordinator.create_capacity_challenge = lambda **_kwargs: (
            challenge
            or original(
                policy_sha256=fixtures.POLICY_SHA,
                plan_sha256=fixtures.PLAN_SHA,
                runtime_binding_sha256=fixtures.RUNTIME_SHA,
                now=fixtures.NOW,
            )
        )
        # The first exchange records the emitted challenge; the second challenge
        # factory call then returns the same bytes and is rejected before exchange.
        with pytest.raises(
            FinalCapacityObservationError, match="A22N_FINAL_OBSERVATION_CHALLENGE_REPLAY"
        ):
            _run(tmp_path, exchange=repeated_exchange)
    finally:
        coordinator.create_capacity_challenge = original
    assert calls == 1


def test_observer_failure_is_not_retried(tmp_path):
    calls = 0

    def fail_once(_challenge, _index):
        nonlocal calls
        calls += 1
        raise TimeoutError("synthetic lost response")

    with pytest.raises(TimeoutError):
        _run(tmp_path, exchange=fail_once)
    assert calls == 1
