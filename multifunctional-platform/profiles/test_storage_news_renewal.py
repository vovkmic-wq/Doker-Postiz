"""Переход очередного срока без подписи владельца за каждый архив."""

from base64 import b64encode
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import PurePosixPath

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import storage_recovery_evidence as recovery
from storage_news_renewal import INSTANCE, next_checkpoint
from storage_snapshot_producer import canonical_json


def signed(doc, key, name):
    return {
        **doc,
        "signature": {
            "algorithm": "Ed25519",
            "key_id": "news-storage-" + name,
            "value": b64encode(key.sign(canonical_json(doc))).decode(),
        },
    }


@pytest.mark.parametrize(
    "case", ["ok", "archive", "stale", "replay", "rules", "wrong_key", "forged"]
)
def test_renewal(monkeypatch, case):
    owner, verifier = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    rules = {"backup_max_age_seconds": 86400, "restore_max_age_seconds": 86400}
    mandate = signed(
        {
            "schema": "news-storage-mandate-v1",
            "instance_id": INSTANCE,
            "rules": rules,
            "interval_seconds": 43200,
            "components": ["hub"],
            "verifier_sha256": sha256(verifier.public_key().public_bytes_raw()).hexdigest(),
        },
        owner,
        "owner",
    )
    scope = {"instance_id": INSTANCE, "profile": "news", "checkpoint_id": "checkpoint-2"}
    backup = canonical_json(
        {
            **scope,
            "schema": "storage-backup-receipt-v1",
            "state": "verified",
            "verified_at": "2026-12-16T18:00:00Z",
            "components": [
                {
                    "component_id": "hub",
                    "artifact": "hub.bin",
                    "byte_length": 1,
                    "sha256": "a" * 64,
                    "source_fingerprint_sha256": "b" * 64,
                }
            ],
        }
    )
    pin = sha256(backup).hexdigest()
    restore = canonical_json(
        {
            **scope,
            "schema": "storage-restore-receipt-v1",
            "state": "passed",
            "verified_at": "2026-12-16T18:01:00Z",
            "isolated": True,
            "paused": True,
            "backup_receipt_sha256": pin,
            "components": [{"component_id": "hub", "restored_fingerprint_sha256": "b" * 64}],
        }
    )
    evidence = signed(
        {
            "schema": "news-storage-renewal-v1",
            "sequence": 2,
            "previous_sha256": "c" * 64,
            "mandate_sha256": sha256(canonical_json(mandate)).hexdigest(),
            "backup_sha256": pin,
            "restore_sha256": sha256(restore).hexdigest(),
        },
        verifier,
        "verifier",
    )
    monkeypatch.setattr(recovery, "_open_directory", lambda path: nullcontext(path))

    def check_file(path, row):
        if case == "archive":
            raise OSError()

    monkeypatch.setattr(recovery, "_verify_artifact", check_file)
    if case == "forged":
        evidence["sequence"] = 3
    if case == "rules":
        rules = dict(rules, bypass=True)
    now = datetime(2026, 12, 17, 7, tzinfo=timezone.utc)
    with nullcontext() if case == "ok" else pytest.raises(ValueError):
        report = next_checkpoint(
            mandate,
            evidence,
            owner_key=owner.public_key(),
            verifier_key=(owner if case == "wrong_key" else verifier).public_key(),
            previous_sequence=2 if case == "replay" else 1,
            previous_digest="c" * 64,
            pinned_rules=rules,
            archive=PurePosixPath("/archive"),
            backup=backup,
            restore=restore,
            now=now + timedelta(days=case == "stale"),
        )
        assert report["backup_due"] and report["sequence"] == 2
    if case == "ok":
        from types import SimpleNamespace
        from unittest.mock import Mock
        from storage_news_renewal import run_scheduled_cycle

        backend = Mock()
        backend.control_connection.side_effect = lambda: nullcontext(SimpleNamespace())
        monkeypatch.setattr("registry.get_source_polling_activation", lambda *_: _paused())
        monkeypatch.setattr("registry.get_current_profile", lambda *_: {"revision": "p"})
        monkeypatch.setattr("registry.source_polling_commit_fence", lambda *_: nullcontext(_paused()))
        backend.owner_key = owner.public_key()
        backend.verifier_key = verifier.public_key()
        backend.exclusive_cycle.return_value = nullcontext()
        backend.read_verified_state.return_value = dict(
            last_backup=now - timedelta(hours=26),
            mandate=mandate,
            digest="c" * 64,
            sequence=1,
            rules=rules,
        )
        backend.capture_once.return_value = SimpleNamespace(
            archive=PurePosixPath("/archive")
        )
        backend.restore_isolated_once.return_value = SimpleNamespace(
            archive=PurePosixPath("/archive"), backup=backup, receipt=restore
        )
        backend.verify_and_attest.return_value = evidence
        backend.clock.return_value = now - timedelta(hours=12)
        assert run_scheduled_cycle(backend=backend, now=backend.clock()) == "updated"
        assert backend.restore_isolated_once.call_args.kwargs == {"paused": True}
        backend.publish_if_current.assert_called_once()
        backend.notify_owner.assert_not_called()


def test_scheduled_failure_alert_is_redacted():
    from unittest.mock import Mock
    from storage_news_renewal import run_scheduled_cycle

    backend = Mock()
    backend.exclusive_cycle.return_value = nullcontext()
    backend.read_verified_state.side_effect = RuntimeError("private data")
    with pytest.raises(RuntimeError):
        run_scheduled_cycle(backend=backend, now=datetime.now(timezone.utc))
    backend.notify_owner.assert_called_once()
    assert backend.notify_owner.call_args.args[1] == "STORAGE_RENEWAL_FAILED"
    backend.publish_if_current.assert_not_called()


def _paused():
    return dict(
        instance_id=INSTANCE,
        activation_revision=62,
        profile_revision="p",
        pause_pending=False,
        state="paused",
        source_ids=[],
        in_flight_polls=0,
    )


@pytest.mark.parametrize(
    "case", ["drain", "timeout_resume", "completed_resume", "manual", "concurrent", "profile_changed"],
)
def test_backup_barrier(monkeypatch, case):
    from storage_news_renewal import rss_barrier

    row = _paused()
    if case not in {"manual", "profile_changed"}:
        row.update(
            activation_revision=61, state="polling", source_ids=["spb-lo-010"], in_flight_polls=1
        )
    calls = []

    def change(conn, **args):
        assert row["activation_revision"] == args["expected_activation_revision"]
        calls.append(args["state"])
        if row["in_flight_polls"]:
            row.update(
                pause_pending=True,
                pending_pause={k: args[k] for k in (
                    "command_id", "actor", "expected_activation_revision", "expected_profile_revision",
                )},
            )
        else:
            row.update(
                activation_revision=row["activation_revision"] + 1,
                state=args["state"],
                command_id=args["command_id"],
                actor=args["actor"],
                source_ids=args["source_ids"],
                pause_pending=False,
                pending_pause=None,
            )

    def drain(_):
        assert not fenced
        assert row["pause_pending"]
        row.update(in_flight_polls=0)

    fenced = False

    @contextmanager
    def fence(conn, _):
        nonlocal fenced
        assert conn.autocommit
        fenced = True
        try:
            yield row.copy()
        finally:
            fenced = False
            if case == "concurrent":
                row.update(activation_revision=64)

    def history(_sql, params):
        assert params == (INSTANCE, 61, "p")

    cursor = SimpleNamespace(execute=history, fetchone=lambda: (["spb-lo-010"],))
    def control():
        return nullcontext(SimpleNamespace(cursor=lambda: nullcontext(cursor)))
    monkeypatch.setattr("registry.get_source_polling_activation", lambda *_: row.copy())
    monkeypatch.setattr(
        "registry.get_current_profile", lambda *_: {"revision": "q" if case == "profile_changed" else "p"},
    )
    monkeypatch.setattr("registry.set_source_polling_activation", change)
    monkeypatch.setattr("registry.source_polling_commit_fence", fence)
    if case in {"timeout_resume", "completed_resume"}:
        with pytest.raises(ValueError, match="NOT_DRAINED"):
            with rss_barrier(control, "cycle", timeout=0):
                pytest.fail("active lease")
        assert calls == ["paused"]
        if case == "completed_resume":
            pending = row["pending_pause"]
            row.update(activation_revision=62, state="paused", source_ids=[], pause_pending=False,
                       pending_pause=None, in_flight_polls=0, command_id=pending["command_id"],
                       actor=pending["actor"])
    with (
        pytest.raises(ValueError, match="PAUSE_CHANGED")
        if case in {"concurrent", "profile_changed"} else nullcontext()
    ):
        with rss_barrier(control, "cycle", sleep=drain):
            assert fenced and case != "profile_changed"
            assert row["state"] == "paused" and row["in_flight_polls"] == 0
    if case in {"drain", "timeout_resume"}:
        assert calls == ["paused", "paused", "polling"]
        assert row["source_ids"] == ["spb-lo-010"]
    elif case == "completed_resume":
        assert calls == ["paused", "polling"]
        assert row["source_ids"] == ["spb-lo-010"]
    else:
        assert "polling" not in calls


def test_not_due_keeps_pause_and_does_not_capture():
    from unittest.mock import Mock
    from storage_news_renewal import run_scheduled_cycle

    backend = Mock()
    backend.exclusive_cycle.return_value = nullcontext()
    now = datetime.now(timezone.utc)
    backend.read_verified_state.return_value = {
        "last_backup": now,
        "mandate": {"interval_seconds": 43200},
    }
    assert run_scheduled_cycle(backend=backend, now=now) == "waiting"
    backend.capture_once.assert_not_called()
    backend.publish_if_current.assert_not_called()
