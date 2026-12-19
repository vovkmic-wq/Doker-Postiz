"""Synthetic regression tests for atomic nonce-bound capacity replay consume."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import base64
import hashlib
import json
import sqlite3
import sys

import pytest

import a22n_capacity_replay as replay
import test_a22n_capacity_challenge as fixtures
import test_a22n_capacity_receipt_v3 as fixtures_v3
from a22n_capacity_challenge import CapacityChallengeError
from a22n_create_authorization import canonical_bytes


def _ledger(tmp_path):
    path = tmp_path / "capacity-replay-v1" / "receipts.sqlite3"
    replay._initialize_test_ledger(path)
    return path


def _issue(*, observer=fixtures.OBSERVER_ID, key_id=fixtures.OBSERVER_ID, sequence=12):
    request = fixtures._challenge()
    payload = fixtures._receipt_payload(request, observer_id=observer, sequence=sequence)
    return request, fixtures._sign(payload, key_id=key_id)


def _args(*, observer=fixtures.OBSERVER_ID, key_id=fixtures.OBSERVER_ID, now=fixtures.NOW):
    values = fixtures._verify_kwargs(expected_observer_id=observer, expected_observer_key_id=key_id)
    values.pop("last_sequence")
    values.pop("used_nonces")
    values.pop("used_receipt_sha256")
    values["now"] = now
    return values


def _consume(path, request, receipt, *, observer=fixtures.OBSERVER_ID, key_id=fixtures.OBSERVER_ID,
             before_commit=None, now=fixtures.NOW):
    return replay._consume_for_test(
        request, receipt, replay_path=path,
        verifier_args=_args(observer=observer, key_id=key_id, now=now),
        before_commit=before_commit,
    )


def _rows(path):
    with sqlite3.connect(path) as connection:
        return connection.execute(
            "SELECT nonce, semantic_receipt_sha256, canonical_envelope_sha256, "
            "raw_envelope_sha256, request_id, observer_id, key_id, sequence "
            "FROM consumed_capacity_receipts ORDER BY observer_id, key_id, sequence",
        ).fetchall()


def _args_v3(**changes):
    values = {
        "pinned_observer_public_key": fixtures_v3.PUBLIC_KEY,
        "expected_observer_id": fixtures_v3.OBSERVER_ID,
        "expected_observer_key_id": fixtures_v3.KEY_ID,
        "expected_policy_sha256": fixtures_v3.POLICY_SHA,
        "expected_plan_sha256": fixtures_v3.PLAN_SHA,
        "expected_runtime_binding_sha256": fixtures_v3.RUNTIME_SHA,
        "expected_guest_boot_id": fixtures_v3.BOOT_ID,
        "expected_docker_daemon_id": fixtures_v3.DOCKER_ID,
        "expected_docker_data_root": fixtures_v3.DOCKER_ROOT,
        "expected_docker_network_ids": fixtures_v3.NETWORK_IDS,
        "expected_filesystems": fixtures_v3.FILESYSTEMS,
        "now": fixtures_v3.NOW,
    }
    values.update(changes)
    return values


def _consume_v3(path, challenge, receipt, **changes):
    before_commit = changes.pop("before_commit", None)
    commit = changes.pop("commit", None)
    args = _args_v3(**changes)
    return replay._consume_for_test(
        challenge, receipt, replay_path=path, verifier_args=args,
        before_commit=before_commit, commit=commit,
    )


def test_consume_is_durable_across_reopen_and_keeps_non_authorizing_status(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    result = _consume(path, request, receipt)
    assert result["status"] == "nonce_bound_capacity_receipt_verified_not_authorized"
    assert result["receipt_sha256"] == hashlib.sha256(canonical_bytes(json.loads(receipt))).hexdigest()
    with sqlite3.connect(path) as connection:
        row = connection.execute(
            "SELECT nonce, semantic_receipt_sha256, canonical_envelope_sha256, "
            "raw_envelope_sha256, request_id, observer_id, key_id, sequence "
            "FROM consumed_capacity_receipts",
        ).fetchone()
        sequence = connection.execute(
            "SELECT last_sequence FROM observer_key_sequences WHERE observer_id=? AND key_id=?",
            (fixtures.OBSERVER_ID, fixtures.OBSERVER_ID),
        ).fetchone()
    envelope = json.loads(receipt)
    assert row == (
        envelope["payload"]["nonce"],
        hashlib.sha256(canonical_bytes(envelope["payload"])).hexdigest(),
        hashlib.sha256(canonical_bytes(envelope)).hexdigest(),
        hashlib.sha256(receipt).hexdigest(),
        envelope["payload"]["request_id"], fixtures.OBSERVER_ID, fixtures.OBSERVER_ID, 12,
    )
    assert sequence == (12,)
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _consume(path, request, receipt)


def test_replay_snapshot_queries_only_exact_candidate_nonce_and_envelope_digest(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    _consume(path, request, receipt)
    envelope = json.loads(receipt)
    existing_nonce = envelope["payload"]["nonce"]
    existing_digest = hashlib.sha256(canonical_bytes(envelope)).hexdigest()
    missing_nonce = "f" * 64
    missing_digest = "e" * 64
    statements = []

    class RecordingConnection:
        def execute(self, sql, parameters=()):
            statements.append((sql, parameters))
            return connection.execute(sql, parameters)

    with sqlite3.connect(path) as connection:
        for nonce, digest, expected_nonces, expected_digests in (
            (existing_nonce, existing_digest, frozenset({existing_nonce}), frozenset({existing_digest})),
            (missing_nonce, missing_digest, frozenset(), frozenset()),
            (existing_nonce, missing_digest, frozenset({existing_nonce}), frozenset()),
            (missing_nonce, existing_digest, frozenset(), frozenset({existing_digest})),
        ):
            statements.clear()
            sequence, used_nonces, used_digests = replay._replay_snapshots(
                RecordingConnection(), fixtures.OBSERVER_ID, fixtures.OBSERVER_ID, nonce, digest,
            )
            assert sequence == 12
            assert used_nonces == expected_nonces
            assert used_digests == expected_digests
            assert statements == [
                (
                    "SELECT last_sequence FROM observer_key_sequences WHERE observer_id=? AND key_id=?",
                    (fixtures.OBSERVER_ID, fixtures.OBSERVER_ID),
                ),
                ("SELECT 1 FROM consumed_capacity_receipts WHERE nonce=?", (nonce,)),
                (
                    "SELECT 1 FROM consumed_capacity_receipts WHERE canonical_envelope_sha256=?",
                    (digest,),
                ),
            ]


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("last_sequence", 12),
        ("request_id", "00000000-0000-0000-0000-000000000099"),
    ],
)
def test_replay_database_validation_detects_latest_scope_sequence_or_request_mismatch(
    tmp_path, column, value,
):
    path = _ledger(tmp_path)
    _consume(path, *_issue(sequence=12))
    _consume(path, *_issue(sequence=13))
    with sqlite3.connect(path) as connection:
        if column == "last_sequence":
            connection.execute(
                "UPDATE observer_key_sequences SET last_sequence=? WHERE observer_id=? AND key_id=?",
                (value, fixtures.OBSERVER_ID, fixtures.OBSERVER_ID),
            )
        else:
            connection.execute(
                "UPDATE observer_key_sequences SET request_id=? WHERE observer_id=? AND key_id=?",
                (value, fixtures.OBSERVER_ID, fixtures.OBSERVER_ID),
            )

    with sqlite3.connect(path) as connection:
        with pytest.raises(
            replay.CapacityReplayUnavailable,
            match="A22N_CAPACITY_REPLAY_CORRUPT",
        ):
            replay._validate_database(connection)


def test_v3_consume_persists_exact_network_bound_receipt_without_authorizing(tmp_path):
    path = _ledger(tmp_path)
    challenge = fixtures_v3._challenge()
    receipt = fixtures_v3._sign(challenge)
    result = _consume_v3(path, challenge, receipt)
    assert result["status"] == "nonce_bound_capacity_receipt_v3_verified_not_authorized"
    assert result["docker_network_ids"] == fixtures_v3.NETWORK_IDS
    assert result["receipt_sha256"] == hashlib.sha256(
        canonical_bytes(json.loads(receipt)),
    ).hexdigest()
    assert len(_rows(path)) == 1
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (replay.REPLAY_SCHEMA_VERSION,)
        assert connection.execute(
            "SELECT last_sequence FROM observer_key_sequences WHERE observer_id=? AND key_id=?",
            (fixtures_v3.OBSERVER_ID, fixtures_v3.KEY_ID),
        ).fetchone() == (12,)


def test_v3_nonce_and_sequence_replays_are_rejected_without_authorization(tmp_path):
    path = _ledger(tmp_path)
    challenge = fixtures_v3._challenge()
    receipt = fixtures_v3._sign(challenge)
    result = _consume_v3(path, challenge, receipt)
    assert result["status"].endswith("verified_not_authorized")
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _consume_v3(path, challenge, receipt)

    second_challenge = fixtures_v3._challenge()
    second_receipt = fixtures_v3._sign(second_challenge)
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_SEQUENCE_REPLAY"):
        _consume_v3(path, second_challenge, second_receipt)
    assert len(_rows(path)) == 1


def test_replay_receipt_capacity_fails_closed_without_deleting_history(tmp_path, monkeypatch):
    path = _ledger(tmp_path)
    _consume(path, *_issue(sequence=12))
    monkeypatch.setattr(replay, "MAX_REPLAY_RECEIPTS", 1)

    with pytest.raises(replay.CapacityReplayUnavailable,
                       match="A22N_CAPACITY_REPLAY_LEDGER_CAPACITY"):
        _consume(path, *_issue(sequence=13))

    assert len(_rows(path)) == 1


def test_replay_scope_capacity_fails_closed_without_deleting_history(tmp_path, monkeypatch):
    path = _ledger(tmp_path)
    _consume(path, *_issue())
    monkeypatch.setattr(replay, "MAX_REPLAY_SCOPES", 1)

    with pytest.raises(replay.CapacityReplayUnavailable,
                       match="A22N_CAPACITY_REPLAY_LEDGER_CAPACITY"):
        _consume(path, *_issue(observer="observer-b", key_id="key-b"),
                 observer="observer-b", key_id="key-b")

    assert len(_rows(path)) == 1


def test_vm113_create_adapter_rejects_v2_receipt_before_touching_replay_store(monkeypatch):
    request, receipt = _issue(sequence=900)
    called = False

    def forbidden(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("generic historical verifier must not be called")

    monkeypatch.setattr(replay, "consume_capacity_receipt", forbidden)
    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_VM113_V3_REQUIRED"):
        replay.consume_vm113_capacity_receipt_v3(request, receipt, **_args())
    assert not called


def test_vm113_create_adapter_dispatches_only_v3_but_remains_non_authorizing(monkeypatch):
    challenge = fixtures_v3._challenge()
    receipt = fixtures_v3._sign(challenge)
    expected = {"status": "nonce_bound_capacity_receipt_v3_verified_not_authorized"}
    captured = {}

    def accept_v3(raw_challenge, raw_receipt, **kwargs):
        captured.update(challenge=raw_challenge, receipt=raw_receipt, verifier_args=kwargs)
        return expected

    monkeypatch.setattr(replay, "consume_capacity_receipt", accept_v3)
    result = replay.consume_vm113_capacity_receipt_v3(
        challenge, receipt, expected_observer_id=fixtures_v3.OBSERVER_ID,
    )
    assert result == expected
    assert captured == {
        "challenge": challenge,
        "receipt": receipt,
        "verifier_args": {"expected_observer_id": fixtures_v3.OBSERVER_ID},
    }


def test_v3_network_id_mismatch_does_not_consume_replay_state(tmp_path):
    path = _ledger(tmp_path)
    challenge = fixtures_v3._challenge()
    receipt = fixtures_v3._sign(challenge)
    wrong = dict(fixtures_v3.NETWORK_IDS)
    wrong["news-profile-default"] = "f" * 64
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_DOCKER_NETWORK_IDENTITY_CHANGED"):
        _consume_v3(path, challenge, receipt, expected_docker_network_ids=wrong)
    assert _rows(path) == []


def test_v3_lost_commit_ack_is_reconciled_without_authorizing(tmp_path):
    path = _ledger(tmp_path)
    challenge = fixtures_v3._challenge()
    receipt = fixtures_v3._sign(challenge)

    def commit_then_lose_ack(connection):
        connection.commit()
        raise sqlite3.OperationalError("synthetic lost v3 commit acknowledgement")

    result = _consume_v3(path, challenge, receipt, commit=commit_then_lose_ack)
    assert result["status"] == "nonce_bound_capacity_receipt_v3_verified_not_authorized"
    assert result["docker_network_ids"] == fixtures_v3.NETWORK_IDS
    assert len(_rows(path)) == 1


def test_altered_raw_envelope_is_not_a_second_semantic_receipt(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    _consume(path, request, receipt)
    reformatted = json.dumps(json.loads(receipt), indent=2).encode()
    assert reformatted != receipt
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _consume(path, request, reformatted)
    assert len(_rows(path)) == 1


def test_altered_nonce_or_signed_payload_fails_without_reserving_state(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    envelope = json.loads(receipt)
    envelope["payload"]["nonce"] = "f" * 64
    altered = fixtures._sign(envelope["payload"])
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_RECEIPT_BINDING_MISMATCH"):
        _consume(path, request, altered)
    assert _rows(path) == []


def test_sequence_is_monotonic_and_scoped_by_observer_and_key(tmp_path):
    path = _ledger(tmp_path)
    first = _issue(sequence=12)
    _consume(path, *first)
    lower = _issue(sequence=12)
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_SEQUENCE_REPLAY"):
        _consume(path, *lower)
    other_scope = _issue(observer="observer-b", key_id="key-b", sequence=1)
    result = _consume(path, *other_scope, observer="observer-b", key_id="key-b")
    assert result["observer_id"] == "observer-b"
    assert len(_rows(path)) == 2


def test_scope_mismatch_and_duplicate_nonce_across_scopes_fail_closed(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    _consume(path, request, receipt)
    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_SCOPE_MISMATCH"):
        _consume(path, request, receipt, observer="observer-b", key_id="key-b")
    payload = json.loads(receipt)["payload"]
    payload["observer_id"] = "observer-b"
    payload["sequence"] = 1
    # Keep the challenge nonce; a validly signed cross-scope reuse is rejected by global nonce uniqueness.
    cross_scope_receipt = fixtures._sign(payload, key_id="key-b")
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _consume(path, request, cross_scope_receipt, observer="observer-b", key_id="key-b")


def test_failure_before_commit_rolls_back_both_receipt_and_sequence(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()

    def fail_commit():
        raise sqlite3.OperationalError("synthetic commit interruption")

    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_UNAVAILABLE"):
        _consume(path, request, receipt, before_commit=fail_commit)
    assert _rows(path) == []
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT count(*) FROM observer_key_sequences").fetchone() == (0,)
    assert _consume(path, request, receipt)["status"].endswith("verified_not_authorized")


def test_lost_commit_ack_is_reconciled_from_reopened_database(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()

    def commit_then_lose_ack(connection):
        connection.commit()
        raise sqlite3.OperationalError("synthetic lost commit acknowledgement")

    result = replay._consume_for_test(
        request, receipt, replay_path=path, verifier_args=_args(), commit=commit_then_lose_ack,
    )
    assert result["status"] == "nonce_bound_capacity_receipt_verified_not_authorized"
    assert len(_rows(path)) == 1
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _consume(path, request, receipt)


def test_identity_change_at_reconciliation_return_boundary_is_unknown(tmp_path, monkeypatch):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    original_require_identity = replay._require_path_identity
    checks = 0

    def reject_identity_change(path_arg, expected):
        nonlocal checks
        checks += 1
        if checks == 3:
            raise replay.CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_PATH_REPLACED")
        original_require_identity(path_arg, expected)

    monkeypatch.setattr(replay, "_require_path_identity", reject_identity_change)

    def commit_then_lose_ack(connection):
        connection.commit()
        raise sqlite3.OperationalError("synthetic lost commit acknowledgement")

    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN"):
        replay._consume_for_test(
            request, receipt, replay_path=path, verifier_args=_args(), commit=commit_then_lose_ack,
        )
    assert checks == 3
    assert len(_rows(path)) == 1
    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_NONCE_REPLAY"):
        _consume(path, request, receipt)


def test_post_commit_validation_error_reconciles_only_after_valid_fresh_readback(tmp_path, monkeypatch):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    original_validate = replay._validate_database
    calls = 0

    def fail_post_commit_once(connection):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise replay.CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_CORRUPT")
        original_validate(connection)

    monkeypatch.setattr(replay, "_validate_database", fail_post_commit_once)
    result = _consume(path, request, receipt)
    assert calls == 3
    assert result["status"] == "nonce_bound_capacity_receipt_verified_not_authorized"
    assert len(_rows(path)) == 1


def test_post_commit_validation_error_with_invalid_ledger_is_unknown_and_blocks_replay(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()

    def commit_then_add_history_deleting_trigger(connection):
        connection.commit()
        with sqlite3.connect(path) as external:
            external.execute(
                "CREATE TRIGGER erase_capacity_history AFTER INSERT ON consumed_capacity_receipts "
                "BEGIN DELETE FROM consumed_capacity_receipts; END",
            )
        raise replay.CapacityReplayUnavailable("A22N_CAPACITY_REPLAY_CORRUPT")

    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN"):
        replay._consume_for_test(
            request, receipt, replay_path=path, verifier_args=_args(),
            commit=commit_then_add_history_deleting_trigger,
        )
    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_CORRUPT"):
        _consume(path, request, receipt)


def test_extra_trigger_that_deletes_history_is_rejected_before_consume(tmp_path):
    path = _ledger(tmp_path)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TRIGGER erase_capacity_history AFTER INSERT ON consumed_capacity_receipts "
            "BEGIN DELETE FROM consumed_capacity_receipts; END",
        )
    request, receipt = _issue()
    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_CORRUPT"):
        _consume(path, request, receipt)
    assert _rows(path) == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows denies renaming an open SQLite database")
def test_path_replacement_during_commit_is_unknown_not_a_success(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    original = path.stat()

    def commit_then_replace_path(connection):
        connection.commit()
        committed = path.with_suffix(".committed.sqlite3")
        path.replace(committed)
        replay._initialize_test_ledger(path)
        replacement = path.stat()
        assert (replacement.st_dev, replacement.st_ino) != (original.st_dev, original.st_ino)

    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN"):
        replay._consume_for_test(
            request, receipt, replay_path=path, verifier_args=_args(), commit=commit_then_replace_path,
        )
    assert _rows(path) == []
    assert len(_rows(path.with_suffix(".committed.sqlite3"))) == 1


@pytest.mark.parametrize("defect", ["invalid_signature", "stale", "below_floor"])
def test_rejected_receipts_never_consume_nonce_or_advance_sequence(tmp_path, defect):
    path = _ledger(tmp_path)
    if defect == "stale":
        request = fixtures._challenge(created_at="2026-12-07T11:59:20Z", expires_at="2026-12-07T11:59:50Z")
        receipt = fixtures._sign(fixtures._receipt_payload(request, observed_at="2026-12-07T11:59:28Z"))
        expected = "A22N_CHALLENGE_RECEIPT_STALE"
    else:
        request, receipt = _issue()
        payload = fixtures._receipt_payload(request)
        if defect == "below_floor":
            payload["filesystems"][1]["available_bytes"] = 1
            expected = "A22N_CHALLENGE_BELOW_RESERVE"
            receipt = fixtures._sign(payload)
        else:
            envelope = json.loads(receipt)
            envelope["signature"]["value"] = base64.b64encode(bytes(64)).decode("ascii")
            receipt = json.dumps(envelope, separators=(",", ":")).encode()
            expected = "A22N_CHALLENGE_SIGNATURE_INVALID"
    verification_time = (
        {"now": fixtures.datetime(2026, 12, 7, 11, 59, 49,
                                   tzinfo=fixtures.timezone.utc)}
        if defect == "stale" else {}
    )
    with pytest.raises(CapacityChallengeError, match=expected):
        _consume(path, request, receipt, **verification_time)
    assert _rows(path) == []
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT count(*) FROM observer_key_sequences").fetchone() == (0,)


def test_corrupt_and_unavailable_replay_state_fail_closed(tmp_path):
    missing = tmp_path / "absent" / "receipts.sqlite3"
    request, receipt = _issue()
    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_UNAVAILABLE"):
        _consume(missing, request, receipt)
    corrupt = tmp_path / "corrupt" / "receipts.sqlite3"
    corrupt.parent.mkdir()
    corrupt.write_bytes(b"not a sqlite database")
    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_CORRUPT"):
        _consume(corrupt, request, receipt)


def test_concurrent_same_sequence_has_exactly_one_durable_winner(tmp_path):
    path = _ledger(tmp_path)
    first = _issue(sequence=12)
    second = _issue(sequence=12)

    def run(candidate):
        try:
            _consume(path, *candidate)
            return "accepted"
        except (replay.CapacityReplayUnavailable, CapacityChallengeError):
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(run, (first, second)))
    assert sorted(outcomes) == ["accepted", "rejected"]
    assert len(_rows(path)) == 1
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT last_sequence FROM observer_key_sequences").fetchall() == [(12,)]


def test_signed_v2_sequence_above_sqlite_integer_range_fails_before_replay_bind(tmp_path):
    path = _ledger(tmp_path)
    request, receipt = _issue()
    envelope = json.loads(receipt)
    envelope["payload"]["sequence"] = 1 << 63
    envelope["signature"]["value"] = base64.b64encode(
        fixtures.PRIVATE_KEY.sign(canonical_bytes(envelope["payload"]))
    ).decode("ascii")
    signed_out_of_range_receipt = canonical_bytes(envelope)

    with pytest.raises(CapacityChallengeError, match="A22N_CHALLENGE_SCHEMA_INVALID"):
        _consume(path, request, signed_out_of_range_receipt)

    assert _rows(path) == []
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT count(*) FROM observer_key_sequences").fetchone() == (0,)


def test_wrong_replay_schema_is_not_auto_migrated(tmp_path):
    path = tmp_path / "old-v1" / "receipts.sqlite3"
    path.parent.mkdir()
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE old_authorization_ledger(id TEXT PRIMARY KEY)")
    connection.commit()
    connection.close()
    request, receipt = _issue()
    with pytest.raises(replay.CapacityReplayUnavailable, match="A22N_CAPACITY_REPLAY_CORRUPT"):
        _consume(path, request, receipt)
