"""Synthetic integration coverage for NEWS prepare storage admission ordering."""

from copy import deepcopy
from contextlib import contextmanager, nullcontext
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus

import news_prepare_runner
from test_storage_governance_runtime import (
    NOW,
    POLICY_KEY_ID,
    POLICY_PRIVATE_KEY,
    SNAPSHOT_KEY_ID,
    SNAPSHOT_PRIVATE_KEY,
    public_key_pem,
    runtime_policy,
    runtime_snapshot,
    signed,
)


INSTANCE_ID = "e3-news"
OBSERVATION_ID = "synthetic-storage-observation"
PROFILE_REVISION = "sha256:" + "a" * 64
EVENTS = SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status=TransactionStatus.IDLE))


def _resign(document, *, key_id, private_key):
    document = deepcopy(document)
    document.pop("signature", None)
    return signed(document, key_id=key_id, private_key=private_key)


def _write_runtime_bundle(directory: Path, trusted: Path, *, snapshot_mutator=None):
    directory.mkdir()
    trusted.mkdir()
    policy = deepcopy(runtime_policy())
    policy["instance_id"] = INSTANCE_ID
    policy = _resign(policy, key_id=POLICY_KEY_ID, private_key=POLICY_PRIVATE_KEY)
    snapshot = deepcopy(runtime_snapshot())
    snapshot["instance_id"] = INSTANCE_ID
    snapshot["metrics"]["instance_id"] = INSTANCE_ID
    if snapshot_mutator is not None:
        snapshot_mutator(snapshot)
    snapshot = _resign(snapshot, key_id=SNAPSHOT_KEY_ID, private_key=SNAPSHOT_PRIVATE_KEY)
    policy_bytes = json.dumps(policy, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    snapshot_bytes = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    (directory / "policy.json").write_bytes(policy_bytes)
    (directory / "snapshot.json").write_bytes(snapshot_bytes)
    ready = {"schema": "storage-snapshot-ready-v1",
             "snapshot_sha256": hashlib.sha256(snapshot_bytes).hexdigest()}
    ready_bytes = json.dumps(ready, sort_keys=True, separators=(",", ":")).encode()
    (directory / "snapshot.ready.json").write_bytes(ready_bytes)
    policy_key = trusted / "policy-public.pem"
    snapshot_key = trusted / "snapshot-public.pem"
    policy_key.write_bytes(public_key_pem(POLICY_PRIVATE_KEY))
    snapshot_key.write_bytes(public_key_pem(SNAPSHOT_PRIVATE_KEY))
    env = {
        "EDITORIAL_STORAGE_ADMISSION_MODE": "required",
        "EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(directory),
        "STORAGE_ADMISSION_DEVICE": "8:1",
        "STORAGE_ADMISSION_MOUNT_ROOT": "/",
        "STORAGE_ADMISSION_DIRECTORY_INODE": "1",
        "EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256": hashlib.sha256(policy_bytes).hexdigest(),
        "EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID": POLICY_KEY_ID,
        "EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE": str(policy_key),
        "EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID": SNAPSHOT_KEY_ID,
        "EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE": str(snapshot_key),
    }
    return env, ready_bytes


def _install_prepare_fixture(monkeypatch, *, begin_claim):
    import news_prepare_claims
    import news_preview
    import news_store
    import registry
    import storage_admission

    # These integration cases validate signed admission ordering and bytes.
    # Linux mount identity has a separate descriptor-boundary suite.
    monkeypatch.setattr(storage_admission, "_read_directory_file",
                        lambda directory, filename, _env: (directory / filename).read_bytes())

    profile = {"instance_id": INSTANCE_ID, "profile": "news",
               "topics": {"languages": ["ru"]},
               "pipeline": {"translation": "none", "independent_review": "required"}}
    record = {"config": profile, "revision": PROFILE_REVISION}
    monkeypatch.setattr(registry, "get_current_profile", lambda *_: record)
    monkeypatch.setattr(registry, "get_source_polling_activation", lambda *_: {
        "state": "polling", "profile_revision": PROFILE_REVISION, "source_ids": ["source-a"],
    })
    monkeypatch.setattr(news_store, "read_event_digest", lambda *_, **_kwargs: {
        "events": [{"observation_id": OBSERVATION_ID, "source_id": "source-a"}],
    })
    item = SimpleNamespace(language="ru", title="Синтетическая новость",
                           text="Достаточно длинный русский текст для изолированной проверки.",
                           external_id="source-item-1", url="https://source.example.invalid/item")
    monkeypatch.setattr(news_preview, "preview_news_item", lambda *_: (item, {
        "source_id": "source-a", "evidence_sha256": "b" * 64,
    }))
    monkeypatch.setattr(news_prepare_runner, "_profile_source_binding", lambda *_: None)
    # Windows unit tests inject this seam; production's default helper remains
    # Linux-only and uses the publisher's real flock inode.
    monkeypatch.setattr(news_prepare_runner, "_snapshot_admission_lock", nullcontext)
    monkeypatch.setattr(news_prepare_claims, "read_claim", lambda *_a, **_k: None)
    monkeypatch.setattr(news_prepare_claims, "begin_claim", begin_claim)
    monkeypatch.setattr(news_prepare_claims, "transition_claim", lambda *_a, **_k: None)
    monkeypatch.setattr(news_prepare_claims, "record_language_check", lambda *_a, **_k: None)
    monkeypatch.setenv("EDITORIAL_NEWS_TRANSLATION_MODE", "none")
    return item


def _check_with_fixture_clock(env):
    from storage_admission import check_storage_admission

    return lambda instance_id, profile: check_storage_admission(
        "new_preparation", instance_id=instance_id, profile=profile["profile"], env=env, now=NOW,
    )


def _core(model_call, effect_calls):
    from contextlib import nullcontext

    return SimpleNamespace(
        editor=SimpleNamespace(run=model_call),
        db=SimpleNamespace(session=SimpleNamespace(begin=nullcontext)),
        ingest=lambda *_: effect_calls.append("ingest"),
        edit_story=lambda *_: effect_calls.append("edit_story"),
    )


def test_required_signed_admission_is_durable_before_first_model(monkeypatch, tmp_path):
    env, _ = _write_runtime_bundle(tmp_path / "inputs", tmp_path / "trust")
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", _check_with_fixture_clock(env))
    captured = []

    def claim(*_args, **kwargs):
        captured.append(kwargs["admission_receipt"])
        return {"created": True, "claim_id": "claim-synthetic", "state": "claimed"}

    _install_prepare_fixture(monkeypatch, begin_claim=claim)
    calls = []
    effects = []

    def stop_after_admission(task, _context):
        calls.append(task)
        raise RuntimeError("synthetic stop after claim")

    with pytest.raises(RuntimeError, match="synthetic stop"):
        news_prepare_runner.prepare_one(_core(stop_after_admission, effects), object(), EVENTS,
                                        instance_id=INSTANCE_ID, observation_id=OBSERVATION_ID)
    assert len(captured) == 1
    assert captured[0]["state"] == "allowed"
    assert captured[0]["ready_sha256"]
    assert calls == ["language"]
    assert effects == []


@pytest.mark.parametrize("changed_file", ["snapshot.json", "snapshot.ready.json"])
def test_required_admission_rechecks_exact_input_bytes_before_claim(
        monkeypatch, tmp_path, changed_file):
    input_dir = tmp_path / "inputs"
    env, ready_bytes = _write_runtime_bundle(input_dir, tmp_path / "trust")
    actual_check = _check_with_fixture_clock(env)
    checks = 0

    def mutate_after_first_admission(instance_id, profile):
        nonlocal checks
        result = actual_check(instance_id, profile)
        checks += 1
        if checks == 1:
            path = input_dir / changed_file
            if changed_file == "snapshot.json":
                path.write_bytes(path.read_bytes() + b" ")
            else:
                # The JSON remains semantically identical; the raw ready bytes
                # differ and must not be silently treated as the same receipt.
                path.write_bytes(ready_bytes + b" ")
        return result

    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", mutate_after_first_admission)
    claims = []
    _install_prepare_fixture(monkeypatch, begin_claim=lambda *_a, **_k: claims.append(True))
    model_calls = []
    effects = []
    result = news_prepare_runner.prepare_one(
        _core(lambda *args: model_calls.append(args), effects), object(), EVENTS,
        instance_id=INSTANCE_ID, observation_id=OBSERVATION_ID,
    )
    assert result["state"] == "storage_blocked"
    assert result["error_code"] in {
        "STORAGE_ADMISSION_SNAPSHOT_SIGNATURE_INVALID",
        "STORAGE_ADMISSION_PUBLICATION_UNAVAILABLE", "STORAGE_ADMISSION_INPUT_CHANGED",
    }
    assert checks == 2
    assert claims == [] and model_calls == [] and effects == []


@pytest.mark.parametrize(("mutation", "expected"), [
    (lambda snapshot: snapshot["metrics"]["volumes"][0].update(free_bytes=0),
     "STORAGE_ADMISSION_HARD_FLOOR"),
    (lambda snapshot: snapshot["metrics"]["volumes"][0].update(mounted=False),
     "STORAGE_ADMISSION_VOLUME_UNAVAILABLE"),
    (lambda snapshot: snapshot["metrics"]["volumes"][0].update(free_inodes=0),
     "STORAGE_ADMISSION_HARD_FLOOR"),
])
def test_required_admission_rejects_signed_floor_and_mount_failures(
        monkeypatch, tmp_path, mutation, expected):
    env, _ = _write_runtime_bundle(tmp_path / "inputs", tmp_path / "trust", snapshot_mutator=mutation)
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", _check_with_fixture_clock(env))
    claims = []
    _install_prepare_fixture(monkeypatch, begin_claim=lambda *_a, **_k: claims.append(True))
    calls = []
    result = news_prepare_runner.prepare_one(
        _core(lambda *args: calls.append(args), []), object(), EVENTS,
        instance_id=INSTANCE_ID, observation_id=OBSERVATION_ID,
    )
    assert result["state"] == "storage_blocked"
    assert result["error_code"] == expected
    assert claims == [] and calls == []


def test_durable_claim_write_failure_stops_before_model_and_external_effects(monkeypatch, tmp_path):
    env, _ = _write_runtime_bundle(tmp_path / "inputs", tmp_path / "trust")
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", _check_with_fixture_clock(env))
    _install_prepare_fixture(monkeypatch, begin_claim=lambda *_a, **_k: (_ for _ in ()).throw(
        RuntimeError("synthetic durable write failure")))
    model_calls = []
    effects = []
    with pytest.raises(RuntimeError, match="durable write failure"):
        news_prepare_runner.prepare_one(
            _core(lambda *args: model_calls.append(args), effects), object(), EVENTS,
            instance_id=INSTANCE_ID, observation_id=OBSERVATION_ID,
        )
    assert model_calls == [] and effects == []


@pytest.mark.parametrize("code", [
    "STORAGE_ADMISSION_PUBLICATION_BUSY",
    "STORAGE_ADMISSION_LOCK_MISSING",
    "STORAGE_ADMISSION_LOCK_UNSAFE",
])
def test_required_admission_fails_closed_when_shared_lock_is_unavailable(
        monkeypatch, tmp_path, code):
    from storage_admission import SnapshotAdmissionLockError

    env, _ = _write_runtime_bundle(tmp_path / "inputs", tmp_path / "trust")
    checks = []
    actual_check = _check_with_fixture_clock(env)

    def count_check(instance_id, profile):
        checks.append(True)
        return actual_check(instance_id, profile)

    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", count_check)
    claims = []
    _install_prepare_fixture(monkeypatch, begin_claim=lambda *_a, **_k: claims.append(True))

    def fail_lock():
        raise SnapshotAdmissionLockError(code)

    monkeypatch.setattr(news_prepare_runner, "_snapshot_admission_lock", fail_lock)
    model_calls = []
    effects = []
    result = news_prepare_runner.prepare_one(
        _core(lambda *args: model_calls.append(args), effects), object(), EVENTS,
        instance_id=INSTANCE_ID, observation_id=OBSERVATION_ID,
    )
    assert result["state"] == "storage_blocked" and result["error_code"] == code
    assert len(checks) == 1  # no final read occurs without holding the shared lock
    assert claims == [] and model_calls == [] and effects == []


def test_shared_lock_excludes_publisher_through_final_recheck_and_claim(monkeypatch, tmp_path):
    env, _ = _write_runtime_bundle(tmp_path / "inputs", tmp_path / "trust")
    locked = False
    checks = 0
    claims = []
    actual_check = _check_with_fixture_clock(env)

    @contextmanager
    def injected_shared_lock():
        nonlocal locked
        assert not locked
        locked = True
        try:
            yield
        finally:
            locked = False

    def check_while_locked(instance_id, profile):
        nonlocal checks
        checks += 1
        if checks == 2:
            assert locked
            # Equivalent to the publisher/replacer attempting its exclusive
            # lock at the last race boundary.
            publisher_can_replace = not locked
            assert publisher_can_replace is False
        return actual_check(instance_id, profile)

    def claim_while_locked(*_args, **kwargs):
        assert locked
        claims.append(kwargs["admission_receipt"])
        return {"created": True, "claim_id": "claim-synthetic", "state": "claimed"}

    _install_prepare_fixture(monkeypatch, begin_claim=claim_while_locked)
    # Install fakes after the common fixture has installed its default Windows seam.
    monkeypatch.setattr(news_prepare_runner, "_check_new_prepare_admission", check_while_locked)
    monkeypatch.setattr(news_prepare_runner, "_snapshot_admission_lock", injected_shared_lock)
    model_calls = []
    effects = []

    def stop_after_claim(task, _context):
        assert not locked  # lock is released immediately after durable commit
        model_calls.append(task)
        raise RuntimeError("synthetic stop after claim")

    with pytest.raises(RuntimeError, match="synthetic stop"):
        news_prepare_runner.prepare_one(_core(stop_after_claim, effects), object(), EVENTS,
                                        instance_id=INSTANCE_ID, observation_id=OBSERVATION_ID)
    assert checks == 2 and len(claims) == 1 and claims[0]["ready_sha256"]
    assert model_calls == ["language"] and effects == [] and not locked


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="requires Linux flock semantics")
def test_real_shared_lock_interoperates_with_publisher_exclusive_flock(tmp_path):
    import fcntl
    import os

    from storage_admission import SNAPSHOT_LOCK_FILE, snapshot_admission_lock

    (tmp_path / SNAPSHOT_LOCK_FILE).touch(mode=0o600)
    (tmp_path / SNAPSHOT_LOCK_FILE).chmod(0o600)
    publisher_fd = os.open(tmp_path / SNAPSHOT_LOCK_FILE, os.O_RDWR)
    env = {"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path)}
    try:
        with snapshot_admission_lock(env):
            with pytest.raises(BlockingIOError):
                fcntl.flock(publisher_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(publisher_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(publisher_fd)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="requires Linux flock semantics")
def test_real_shared_lock_fails_busy_during_publisher_exclusive_flock(tmp_path):
    import fcntl
    import os

    from storage_admission import (
        SNAPSHOT_LOCK_FILE,
        SnapshotAdmissionLockError,
        snapshot_admission_lock,
    )

    path = tmp_path / SNAPSHOT_LOCK_FILE
    path.touch(mode=0o600)
    path.chmod(0o600)
    publisher_fd = os.open(path, os.O_RDWR)
    fcntl.flock(publisher_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    env = {"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path)}
    try:
        with pytest.raises(SnapshotAdmissionLockError) as busy:
            with snapshot_admission_lock(env):
                pytest.fail("shared lock entered during publisher write")
        assert busy.value.code == "STORAGE_ADMISSION_PUBLICATION_BUSY"
    finally:
        os.close(publisher_fd)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="requires Linux flock semantics")
def test_real_shared_lock_refuses_missing_and_unsafe_files(tmp_path):
    from storage_admission import (
        SNAPSHOT_LOCK_FILE,
        SnapshotAdmissionLockError,
        snapshot_admission_lock,
    )

    env = {"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": str(tmp_path)}
    with pytest.raises(SnapshotAdmissionLockError) as missing:
        with snapshot_admission_lock(env):
            pytest.fail("missing lock was accepted")
    assert missing.value.code == "STORAGE_ADMISSION_LOCK_MISSING"

    path = tmp_path / SNAPSHOT_LOCK_FILE
    path.write_bytes(b"")
    path.chmod(0o644)
    with pytest.raises(SnapshotAdmissionLockError) as unsafe:
        with snapshot_admission_lock(env):
            pytest.fail("unsafe lock mode was accepted")
    assert unsafe.value.code == "STORAGE_ADMISSION_LOCK_UNSAFE"
