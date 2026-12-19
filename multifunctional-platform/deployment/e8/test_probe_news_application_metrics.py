"""Synthetic regression for the read-only NEWS metrics probe."""

from __future__ import annotations

import base64
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone, tzinfo
import json
import os
import stat
from types import SimpleNamespace

import pytest

import probe_news_application_metrics as probe


INSTANCE = "news-metrics-fixture"
STAMP = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
TOKEN_KEY = b"k" * 32
SOURCE_ID = "fixture-source"
PROFILE_REVISION = "sha256:" + "a" * 64


@pytest.mark.parametrize("case", ["valid", "tampered", "wrong_boundary", "foreign", "stale"])
def test_recovery_metrics_require_fresh_signed_scope(tmp_path, monkeypatch, case):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from storage_snapshot_producer import canonical_json

    support_file = tmp_path / "input" / "support.json"
    key_file = tmp_path / "trust" / "support.pem"
    key = Ed25519PrivateKey.generate()
    def stamp(value):
        return value.isoformat().replace("+00:00", "Z")

    support = {
        "schema": "storage-support-evidence-v2", "instance_id": INSTANCE, "profile": "news",
        "policy_sha256": "1" * 64, "boundary_sha256": "2" * 64, "observed_at": stamp(STAMP),
        "data_class_bytes": {}, "critical_services": {},
        "backup_receipt_sha256": "3" * 64, "restore_receipt_sha256": "4" * 64,
        "backup_restore": {"last_verified_backup_at": stamp(STAMP - timedelta(minutes=5)),
                           "last_restore_test_at": stamp(STAMP - timedelta(minutes=2)),
                           "last_restore_test_state": "passed"},
    }
    support["signature"] = {"algorithm": "Ed25519", "key_id": "test-key",
                            "value": base64.b64encode(key.sign(canonical_json(support))).decode("ascii")}
    if case == "tampered":
        support["backup_receipt_sha256"] = "0" * 64
    data = {
        support_file: canonical_json(support),
        key_file: key.public_key().public_bytes(serialization.Encoding.PEM,
                                               serialization.PublicFormat.SubjectPublicKeyInfo),
    }
    monkeypatch.setattr(probe, "_read_regular_file", lambda path, **_: data[path])
    args = {
        "instance_id": "news-other" if case == "foreign" else INSTANCE,
        "support_file": support_file, "public_key_file": key_file, "key_id": "test-key",
        "policy_pin": "1" * 64, "boundary_pin": ("5" if case == "wrong_boundary" else "2") * 64,
        "now": STAMP + timedelta(seconds=91 if case == "stale" else 1),
    }
    if case != "valid":
        with pytest.raises(ValueError):
            probe.recovery_metrics(**args)
        return
    result = probe.recovery_metrics(**args)
    assert result["verified_backup"]["value"] == {"age_seconds": 300, "receipt_sha256": "3" * 64}
    assert result["verified_restore"]["value"] == {"age_seconds": 120, "receipt_sha256": "4" * 64}


def profile():
    value = {
        "schema_version": 1, "instance_id": INSTANCE, "profile": "news",
        "timezone": "Europe/Moscow", "state": "paused", "approval": {"mode": "manual"},
        "topics": {"include": ["fixture"], "exclude": [], "languages": ["ru"]},
        "sources": [{
            "source_id": SOURCE_ID, "kind": "rss", "url": "https://source.example.test/feed",
            "enabled": False,
            "collector": {"max_items_per_run": 10, "language_hint": "ru", "full_text": False},
            "rights": {"status": "verified", "basis": "fixture",
                       "evidence_hashes": ["b" * 64], "allowed_uses": ["summary"]},
        }],
        "pipeline": {"translation": "none", "independent_review": "required"},
        "freshness": {"poll_interval_seconds": 300, "max_publish_age_seconds": 7200},
        "publication": {"min_delivery_interval_seconds": 3600, "missed_slot_policy": "skip",
                        "route_mode": "independent", "targets": []},
        "media": {"mode": "none", "image_generation_enabled": False,
                  "video_generation_enabled": False},
        "budgets": {"max_parallel_preparations": 1, "max_repair_attempts": 2},
        "profile_options": {"event_clustering": True, "update_existing_event": True,
                            "max_source_lag_seconds": 900},
    }
    return value


class Cursor:
    def __init__(self, *, claim_rows=None, queue_row=None, poll_state=None,
                 session_user=None, database_name=None):
        self.claim_rows = claim_rows if claim_rows is not None else []
        self.queue_row = queue_row if queue_row is not None else (
            1, STAMP - timedelta(minutes=1), STAMP - timedelta(minutes=1),
        )
        self.poll_state = poll_state
        self.session_user = session_user
        self.database_name = database_name or (
            session_user.removeprefix("nmetrics_") + "_editorial"
            if isinstance(session_user, str) and session_user.startswith("nmetrics_")
            else "editorial_control"
        )
        self.query = None
        self.params = None
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        self.query, self.params = query, params
        self.queries.append((query, params))

    def fetchall(self):
        return self.claim_rows

    def fetchone(self):
        if self.query == "SELECT session_user,current_database()":
            return (self.session_user, self.database_name)
        if self.query and "SELECT count(*), min(updated_at), max(updated_at)" in self.query:
            return self.queue_row
        return self.poll_state


class Connection:
    def __init__(self, cursors, user):
        self._cursors = list(cursors)
        self.statements = []
        self.info = SimpleNamespace(user=user)

    def transaction(self):
        return nullcontext()

    def cursor(self):
        cursor = self._cursors.pop(0)
        self.statements.append(cursor)
        return cursor


def activation(*, state="polling", source_ids=None):
    return {
        "instance_id": INSTANCE, "profile_revision": PROFILE_REVISION,
        "activation_revision": 3, "state": state,
        "source_ids": [SOURCE_ID] if source_ids is None else source_ids,
    }


def _state(next_poll_at):
    return {"consecutive_failures": 0, "last_attempt_at": next_poll_at - 300,
            "last_success_at": next_poll_at - 300, "next_poll_at": next_poll_at,
            "last_error_code": None, "last_outcome": "success"}


def collect(monkeypatch, *, claims=None, poll_state=None, active=None,
            queue_row=None, control_identity=None, news_identity=None):
    cfg = profile()
    monkeypatch.setattr(probe, "get_current_profile", lambda _db, _instance: {
        "config": cfg, "revision": PROFILE_REVISION,
    })
    monkeypatch.setattr(probe, "get_source_polling_activation",
                        lambda _db, _instance: active or activation())
    control_role = probe.metrics_role_name(INSTANCE)
    news_role = probe.news_metrics_role_name(INSTANCE)
    control_identity = control_identity or {}
    news_identity = news_identity or {}
    control_db = Connection([
        Cursor(session_user=control_identity.get("user", control_role),
               database_name=control_identity.get("database", "editorial_control")),
        Cursor(session_user=control_role, database_name="editorial_control"),
    ],
                           control_role)
    news_db = Connection([
        Cursor(claim_rows=claims if claims is not None else [
            ("claimed", 2), ("blocked_unknown", 1), ("review_required", 3),
        ], queue_row=queue_row if queue_row is not None else (
            1, STAMP - timedelta(minutes=1), STAMP - timedelta(minutes=1),
        ),
               session_user=news_identity.get("user", news_role),
               database_name=news_identity.get("database", INSTANCE.replace("-", "_") + "_editorial")),
        Cursor(poll_state=(poll_state,) if poll_state is not None else None),
    ], news_role)
    payload = probe.collect_news_metrics(
        instance_id=INSTANCE, control_connection=control_db, news_connection=news_db,
        token_key=TOKEN_KEY, now=STAMP,
    )
    return payload, control_db, news_db


def test_collects_only_supported_claims_and_hmac_poll_lag(monkeypatch):
    payload, control_db, news_db = collect(
        monkeypatch, poll_state=_state(STAMP.timestamp() - 45),
    )
    metrics = payload["metrics"]
    expected_token = probe._source_token(TOKEN_KEY, INSTANCE, SOURCE_ID)
    assert payload["schema"] == "editorial-application-probe-v2"
    assert payload["instance_id"] == INSTANCE and payload["profile"] == "news"
    assert metrics["source_lag"]["value"] == [{"source_key": expected_token, "lag_seconds": 45}]
    assert metrics["pending_count"]["value"] == 2
    assert metrics["unknown_count"]["value"] == 1
    assert metrics["model_queue_count"]["value"] == 1
    assert metrics["model_queue_oldest_age_seconds"]["value"] == 60
    assert metrics["quarantine_count"] == {"state": "unavailable", "reason_code": "not_configured"}
    assert metrics["verified_restore"]["reason_code"] == "receipt_unverified"
    assert SOURCE_ID not in json.dumps(payload)
    assert "source.example.test" not in json.dumps(payload)
    assert control_db.statements[0].queries[0][0] == (
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
    )
    assert news_db.statements[0].queries[0][0] == (
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
    )
    assert news_db.statements[1].params == (INSTANCE, SOURCE_ID)


def test_probe_query_set_is_select_and_readonly_transaction_only(monkeypatch):
    _payload, control_db, news_db = collect(
        monkeypatch, poll_state=_state(STAMP.timestamp() - 10),
    )
    executed = [query for connection in (control_db, news_db)
                for cursor in connection.statements for query, _params in cursor.queries]
    assert executed
    assert all(query.startswith(("SELECT ", "SET TRANSACTION ")) for query in executed)


def test_model_queue_uses_only_durable_bound_claims(monkeypatch):
    payload, _control_db, news_db = collect(
        monkeypatch, claims=[("claimed", 5), ("bound", 2), ("model_started", 7),
                             ("blocked_unknown", 1)],
        queue_row=(2, STAMP - timedelta(minutes=3), STAMP - timedelta(minutes=2)),
        poll_state=_state(STAMP.timestamp()),
    )
    metrics = payload["metrics"]
    assert metrics["pending_count"]["value"] == 14
    assert metrics["model_queue_count"]["value"] == 2
    assert metrics["model_queue_oldest_age_seconds"]["value"] == 180
    query = next(query for query, _ in news_db.statements[0].queries
                 if "SELECT count(*), min(updated_at), max(updated_at)" in query)
    assert "state='bound'" in query


def test_empty_model_queue_is_observed_as_zero(monkeypatch):
    payload, _control_db, _news_db = collect(
        monkeypatch, queue_row=(0, None, None), poll_state=_state(STAMP.timestamp()),
    )
    assert payload["metrics"]["model_queue_count"]["value"] == 0
    assert payload["metrics"]["model_queue_oldest_age_seconds"]["value"] == 0.0


class _NoOffset(tzinfo):
    def utcoffset(self, _dt):
        return None


@pytest.mark.parametrize("queue_row", [
    (None, None, None), (True, None, None), (-1, None, None), (1.0, None, None),
    ("1", None, None), [1, STAMP, STAMP], (1,), (0, STAMP, None), (1, None, STAMP),
    (1, datetime(2026, 11, 29, 11, 59), datetime(2026, 11, 29, 11, 59)),
    (1, "2026-11-29T11:59:00Z", "2026-11-29T11:59:00Z"),
    (1, datetime(2026, 11, 29, 11, 59, tzinfo=_NoOffset()),
     datetime(2026, 11, 29, 11, 59, tzinfo=_NoOffset())),
    (2, STAMP - timedelta(minutes=1), STAMP + timedelta(minutes=1)),
])
def test_invalid_or_future_model_queue_sample_fails_closed(monkeypatch, queue_row):
    payload, _control_db, _news_db = collect(
        monkeypatch, queue_row=queue_row, poll_state=_state(STAMP.timestamp()),
    )
    assert payload["metrics"]["model_queue_count"]["state"] == "unavailable"
    assert payload["metrics"]["model_queue_oldest_age_seconds"]["state"] == "unavailable"
    assert payload["metrics"]["pending_count"]["state"] == "unavailable"


def test_hmac_source_token_is_stable_and_instance_keyed():
    token = probe._source_token(TOKEN_KEY, INSTANCE, SOURCE_ID)
    assert token == probe._source_token(TOKEN_KEY, INSTANCE, SOURCE_ID)
    assert token != probe._source_token(b"z" * 32, INSTANCE, SOURCE_ID)
    assert token != probe._source_token(TOKEN_KEY, "news-other-fixture", SOURCE_ID)
    assert len(token) == 20 and token.startswith("src-")


@pytest.mark.parametrize("state", ["not-pinned", "quarantined", "sending"])
def test_unknown_claim_state_fails_closed_without_partial_counts(monkeypatch, state):
    payload, _, _ = collect(monkeypatch, claims=[(state, 9)], poll_state=_state(STAMP.timestamp()))
    assert payload["metrics"]["pending_count"]["state"] == "unavailable"
    assert payload["metrics"]["unknown_count"]["state"] == "unavailable"
    assert payload["metrics"]["source_lag"]["state"] == "unavailable"


def test_event_type_is_not_accepted_as_a_claim_state(monkeypatch):
    payload, _, _ = collect(monkeypatch, claims=[("language_check", 1)],
                            poll_state=_state(STAMP.timestamp()))
    assert payload["metrics"]["pending_count"]["state"] == "unavailable"
    assert payload["metrics"]["unknown_count"]["state"] == "unavailable"


def test_no_polling_activation_does_not_invent_zero_lag(monkeypatch):
    payload, _, _ = collect(monkeypatch, active=activation(state="paused", source_ids=[]))
    assert payload["metrics"]["source_lag"] == {
        "state": "unavailable", "reason_code": "source_unavailable",
    }
    assert payload["metrics"]["pending_count"]["value"] == 2


def test_active_source_without_durable_poll_state_has_unknown_lag(monkeypatch):
    payload, _, _ = collect(monkeypatch, poll_state=None)
    assert payload["metrics"]["source_lag"] == {
        "state": "unavailable", "reason_code": "source_unavailable",
    }
    assert payload["metrics"]["pending_count"]["state"] == "observed"


def test_foreign_activation_source_fails_closed(monkeypatch):
    payload, _, _ = collect(monkeypatch, active=activation(source_ids=["foreign-source"]))
    assert all(metric["state"] != "observed" for metric in payload["metrics"].values())


def test_non_news_profile_fails_closed(monkeypatch):
    cfg = profile()
    cfg["profile"] = "recipes"
    monkeypatch.setattr(probe, "get_current_profile", lambda *_: {
        "config": cfg, "revision": PROFILE_REVISION,
    })
    monkeypatch.setattr(probe, "get_source_polling_activation", lambda *_: activation())
    payload = probe.collect_news_metrics(
        instance_id=INSTANCE,
        control_connection=Connection([Cursor(session_user=probe.metrics_role_name(INSTANCE)),
                                       Cursor(session_user=probe.metrics_role_name(INSTANCE))],
                                      probe.metrics_role_name(INSTANCE)),
        news_connection=Connection([Cursor(session_user=probe.news_metrics_role_name(INSTANCE)),
                                   Cursor()], probe.news_metrics_role_name(INSTANCE)),
        token_key=TOKEN_KEY, now=STAMP,
    )
    assert all(metric["state"] != "observed" for metric in payload["metrics"].values())


def test_bad_database_input_never_leaks_driver_details(monkeypatch):
    cfg = profile()
    monkeypatch.setattr(probe, "get_current_profile", lambda *_: {
        "config": cfg, "revision": PROFILE_REVISION,
    })
    monkeypatch.setattr(probe, "get_source_polling_activation", lambda *_: activation())

    class BrokenCursor(Cursor):
        def execute(self, query, params=None):
            if query.startswith("SET TRANSACTION"):
                return
            raise RuntimeError("dsn=private://url secret source.example.test article text")

    payload = probe.collect_news_metrics(
        instance_id=INSTANCE,
        control_connection=Connection([Cursor(session_user=probe.metrics_role_name(INSTANCE)),
                                       Cursor(session_user=probe.metrics_role_name(INSTANCE))],
                                      probe.metrics_role_name(INSTANCE)),
        news_connection=Connection([BrokenCursor(session_user=probe.news_metrics_role_name(INSTANCE)),
                                   Cursor()], probe.news_metrics_role_name(INSTANCE)),
        token_key=TOKEN_KEY, now=STAMP,
    )
    serialized = json.dumps(payload)
    assert "private://" not in serialized and "article text" not in serialized
    assert all(metric["state"] != "observed" for metric in payload["metrics"].values())


def test_secret_file_reader_rejects_symlink(tmp_path):
    target = tmp_path / "target"
    target.write_bytes(b"private")
    link = tmp_path / "linked-secret"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlink creation is unavailable")
    with pytest.raises(ValueError, match="NEWS_METRICS_SECRET_INVALID"):
        probe._read_regular_file(link, maximum=128)


def test_secret_file_private_mode_is_required():
    metadata = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_size=10, st_uid=0)
    if os.name == "posix":
        with pytest.raises(ValueError, match="NEWS_METRICS_SECRET_PERMISSIONS_INVALID"):
            probe._validate_secret_metadata(metadata, maximum=128)
    else:
        with pytest.raises(ValueError, match="NEWS_METRICS_SECRET_ACL_UNSUPPORTED"):
            probe._validate_secret_metadata(metadata, maximum=128)


def test_news_database_login_must_bind_to_requested_instance(monkeypatch):
    cfg = profile()
    monkeypatch.setattr(probe, "get_current_profile", lambda *_: {
        "config": cfg, "revision": PROFILE_REVISION,
    })
    monkeypatch.setattr(probe, "get_source_polling_activation", lambda *_: activation())
    payload = probe.collect_news_metrics(
        instance_id=INSTANCE,
        control_connection=Connection([Cursor(session_user=probe.metrics_role_name(INSTANCE)),
                                       Cursor(session_user=probe.metrics_role_name(INSTANCE))],
                                      probe.metrics_role_name(INSTANCE)),
        news_connection=Connection([Cursor(session_user=probe.news_metrics_role_name("news-other-fixture"))],
                                   probe.news_metrics_role_name("news-other-fixture")),
        token_key=TOKEN_KEY, now=STAMP,
    )
    assert all(metric["state"] != "observed" for metric in payload["metrics"].values())


def test_control_database_login_must_be_distinct_from_poll_worker(monkeypatch):
    cfg = profile()
    monkeypatch.setattr(probe, "get_current_profile", lambda *_: {
        "config": cfg, "revision": PROFILE_REVISION,
    })
    monkeypatch.setattr(probe, "get_source_polling_activation", lambda *_: activation())
    wrong_role = "poll_" + INSTANCE.replace("-", "_")
    payload = probe.collect_news_metrics(
        instance_id=INSTANCE,
        control_connection=Connection([Cursor(session_user=wrong_role), Cursor(session_user=wrong_role)],
                                      wrong_role),
        news_connection=Connection([
            Cursor(session_user=probe.news_metrics_role_name(INSTANCE)), Cursor(),
        ], probe.news_metrics_role_name(INSTANCE)),
        token_key=TOKEN_KEY, now=STAMP,
    )
    assert all(metric["state"] != "observed" for metric in payload["metrics"].values())


@pytest.mark.parametrize(("database", "identity"), [
    ("control", {"user": "poll_news_metrics_fixture", "database": "editorial_control"}),
    ("control", {"user": "metrics_news_metrics_fixture", "database": "foreign_control"}),
    ("news", {"user": "nmetrics_news_other_fixture", "database": "news_metrics_fixture_editorial"}),
    ("news", {"user": "nmetrics_news_metrics_fixture", "database": "foreign_editorial"}),
])
def test_server_session_identity_is_checked_not_driver_connection_metadata(
    monkeypatch, database, identity,
):
    args = {f"{database}_identity": identity}
    payload, control_db, news_db = collect(monkeypatch, **args)
    assert control_db.info.user == probe.metrics_role_name(INSTANCE)
    assert news_db.info.user == probe.news_metrics_role_name(INSTANCE)
    assert all(metric["state"] != "observed" for metric in payload["metrics"].values())


@pytest.mark.parametrize("changed", ["profile", "activation_revision", "state", "source_ids"])
def test_control_revision_fence_rejects_changes_during_news_snapshot(monkeypatch, changed):
    cfg = profile()
    original = {"config": cfg, "revision": PROFILE_REVISION}
    revised = {"config": cfg, "revision": PROFILE_REVISION}
    first_activation = activation()
    final_activation = activation()
    if changed == "profile":
        revised["revision"] = "sha256:" + "c" * 64
    elif changed == "activation_revision":
        final_activation["activation_revision"] += 1
    elif changed == "state":
        final_activation.update(state="paused", source_ids=[])
    else:
        final_activation.update(source_ids=[])
    profile_calls = iter((original, revised))
    activation_calls = iter((first_activation, final_activation))
    monkeypatch.setattr(probe, "get_current_profile", lambda *_: next(profile_calls))
    monkeypatch.setattr(probe, "get_source_polling_activation", lambda *_: next(activation_calls))
    control_role = probe.metrics_role_name(INSTANCE)
    news_role = probe.news_metrics_role_name(INSTANCE)
    payload = probe.collect_news_metrics(
        instance_id=INSTANCE,
        control_connection=Connection([
            Cursor(session_user=control_role), Cursor(session_user=control_role),
        ], control_role),
        news_connection=Connection([
            Cursor(claim_rows=[("claimed", 1)], session_user=news_role),
            Cursor(poll_state=(_state(STAMP.timestamp()),), session_user=news_role),
        ], news_role),
        token_key=TOKEN_KEY, now=STAMP,
    )
    assert all(metric["state"] != "observed" for metric in payload["metrics"].values())


def test_instance_control_metrics_role_is_distinct_and_deterministic():
    assert probe.metrics_role_name(INSTANCE) == "metrics_news_metrics_fixture"
    assert probe.metrics_role_name(INSTANCE) != "poll_" + INSTANCE.replace("-", "_")
    assert probe.news_metrics_role_name(INSTANCE) != probe.metrics_role_name(INSTANCE)
    with pytest.raises(ValueError, match="INSTANCE_ID_INVALID"):
        probe.metrics_role_name("Invalid/Scope")
