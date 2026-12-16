"""Проверка очередной резервной копии NEWS RU без ручного подтверждения её SHA.

Результат служит входом наблюдателя, сам по себе не разрешает запись или отправку.
"""

import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from storage_governance_runtime import _time
from storage_recovery_evidence import verify_storage_recovery
from storage_snapshot_producer import _verify, canonical_json

INSTANCE = "news-ru-production-vm113"
_PAUSE_ACTOR = "news-storage-maintenance"


@contextmanager
def rss_barrier(control, identity, *, timeout=120, clock=time.monotonic, sleep=time.sleep):
    """Дождаться штатной паузы. Не удерживать транзакцию во время ожидания."""
    from registry import (
        get_current_profile,
        get_source_polling_activation,
        set_source_polling_activation,
        source_polling_commit_fence,
    )

    def read():
        with control() as conn:
            row = get_source_polling_activation(conn, INSTANCE)
        if not row or row.get("instance_id") != INSTANCE:
            raise ValueError("STORAGE_RSS_SCOPE")
        return row

    old = read()
    revision = old["activation_revision"]
    profile = old["profile_revision"]
    if old["state"] not in ("polling", "paused"):
        raise ValueError("STORAGE_RSS_PAUSE_CONFLICT")

    def command_id(expected, action):
        return str(uuid5(NAMESPACE_URL, f"{INSTANCE}:{identity}:{expected}:{action}"))

    original_sources = old["source_ids"]
    recovered = (
        revision > 0
        and old["state"] == "paused"
        and old.get("actor") == _PAUSE_ACTOR
        and old.get("command_id") == command_id(revision - 1, "pause")
    )
    if recovered:
        revision -= 1
        with control() as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT ARRAY(SELECT item->>'source_id' "
                "FROM jsonb_array_elements(plan->'sources') AS item ORDER BY item->>'source_id') "
                "FROM editorial_control.profile_activation_events "
                "WHERE instance_id=%s AND resulting_activation_revision=%s "
                "AND profile_revision=%s AND state='polling'",
                (INSTANCE, revision, profile),
            )
            previous = cursor.fetchone()
        if not previous or not previous[0]:
            raise ValueError("STORAGE_RSS_PAUSE_HISTORY_MISSING")
        original_sources = previous[0]
    owned = recovered or old["state"] == "polling"
    pause_id = command_id(revision, "pause")
    resume_id = command_id(revision, "resume")

    def owns_pending(row):
        pending = row.get("pending_pause") or {}
        return (
            owned
            and row["activation_revision"] == revision
            and pending.get("command_id") == pause_id
            and pending.get("actor") == _PAUSE_ACTOR
            and pending.get("expected_activation_revision") == revision
            and pending.get("expected_profile_revision") == profile
        )

    def change(command, expected, state, sources):
        with control() as conn:
            return set_source_polling_activation(
                conn,
                command_id=command,
                actor=_PAUSE_ACTOR,
                instance_id=INSTANCE,
                expected_profile_revision=profile,
                expected_activation_revision=expected,
                state=state,
                source_ids=sources,
            )

    if old["pause_pending"] and not owns_pending(old):
        raise ValueError("STORAGE_RSS_PAUSE_CONFLICT")
    if owned and not recovered and not old["pause_pending"]:
        change(pause_id, revision, "paused", [])
    deadline = clock() + timeout
    while True:
        row = read()
        if row["profile_revision"] != profile:
            raise ValueError("STORAGE_RSS_PROFILE_CHANGED")
        if row["pause_pending"]:
            if not owns_pending(row):
                raise ValueError("STORAGE_RSS_PAUSE_CONFLICT")
            if row["in_flight_polls"] == 0:
                change(pause_id, revision, "paused", [])
                row = read()
        if (
            row["state"] == "paused"
            and row["pause_pending"] is False
            and row["in_flight_polls"] == 0
            and row["source_ids"] == []
            and row["profile_revision"] == profile
            and row["activation_revision"] == revision + int(owned)
            and (not owned or (row["command_id"] == pause_id and row["actor"] == _PAUSE_ACTOR))
        ):
            break
        if not row["pause_pending"] or clock() >= deadline:
            raise ValueError("STORAGE_RSS_NOT_DRAINED")
        sleep(1)
    capturing = False
    try:
        with ExitStack() as fence:
            conn = fence.enter_context(control())
            conn.autocommit = True
            current = fence.enter_context(source_polling_commit_fence(conn, INSTANCE))
            configured = get_current_profile(conn, INSTANCE)
            if current != row or not configured or configured["revision"] != profile:
                raise ValueError("STORAGE_RSS_PAUSE_CHANGED")
            capturing = True
            # After all pinned writers stop, close our own session before
            # the strict zero-client probe. The persisted pause remains.
            yield fence.close
    finally:
        if owned and capturing:
            current = read()
            if current != row:
                raise ValueError("STORAGE_RSS_PAUSE_CHANGED")
            change(resume_id, revision + 1, "polling", original_sources)
            actual = read()
            if (
                actual["command_id"] != resume_id
                or actual["state"] != "polling"
                or actual["activation_revision"] != revision + 2
                or actual["profile_revision"] != profile
                or actual["pause_pending"]
                or actual["source_ids"] != original_sources
            ):
                raise ValueError("STORAGE_RSS_RESUME_NOT_VERIFIED")


def next_checkpoint(
    mandate: dict,
    evidence: dict,
    *,
    owner_key,
    verifier_key,
    pinned_rules: dict,
    previous_sequence: int,
    previous_digest: str,
    archive: Path,
    backup: bytes,
    restore: bytes,
    now: datetime,
) -> dict:
    """Проверить цепочку, подписи и восстановленные файлы до смены поколения."""
    _verify(mandate, owner_key, "news-storage-owner", "STORAGE_MANDATE_SIGNATURE")
    _verify(evidence, verifier_key, "news-storage-verifier", "STORAGE_EVIDENCE_SIGNATURE")
    if (
        set(mandate)
        != {
            "schema",
            "instance_id",
            "rules",
            "components",
            "interval_seconds",
            "verifier_sha256",
            "signature",
        }
        or mandate["schema"] != "news-storage-mandate-v1"
        or mandate["instance_id"] != INSTANCE
        or not pinned_rules
        or canonical_json(mandate["rules"]) != canonical_json(pinned_rules)
        or owner_key.public_bytes_raw() == verifier_key.public_bytes_raw()
        or mandate["verifier_sha256"] != sha256(verifier_key.public_bytes_raw()).hexdigest()
    ):
        raise ValueError("STORAGE_MANDATE_SCOPE")
    interval = mandate["interval_seconds"]
    ages = [pinned_rules[k] for k in ("backup_max_age_seconds", "restore_max_age_seconds")]
    components = mandate["components"]
    if (
        type(interval) is not int
        or any(type(age) is not int or not 0 < interval < age for age in ages)
        or not isinstance(components, list)
        or not components
        or len(set(components)) != len(components)
    ):
        raise ValueError("STORAGE_MANDATE_SCHEDULE")
    if (
        set(evidence)
        != {
            "schema",
            "sequence",
            "previous_sha256",
            "mandate_sha256",
            "backup_sha256",
            "restore_sha256",
            "signature",
        }
        or evidence["schema"] != "news-storage-renewal-v1"
        or evidence["mandate_sha256"] != sha256(canonical_json(mandate)).hexdigest()
        or type(evidence["sequence"]) is not int
        or evidence["sequence"] != previous_sequence + 1
        or evidence["previous_sha256"] != previous_digest
    ):
        raise ValueError("STORAGE_EVIDENCE_CHAIN")
    proof = verify_storage_recovery(
        backup_bytes=backup,
        backup_pin=evidence["backup_sha256"],
        restore_bytes=restore,
        restore_pin=evidence["restore_sha256"],
        instance_id=INSTANCE,
        profile="news",
        required_components=set(components),
        archive=archive,
        now=now,
    )
    times = [
        _time(proof["backup_restore"][key], "STORAGE_EVIDENCE_DATE")
        for key in ("last_verified_backup_at", "last_restore_test_at")
    ]
    if any(
        not 0 <= (now - stamp).total_seconds() < age for stamp, age in zip(times, ages, strict=True)
    ):
        raise ValueError("STORAGE_EVIDENCE_STALE")
    return {
        **proof,
        "sequence": evidence["sequence"],
        "digest": sha256(canonical_json(evidence)).hexdigest(),
        "backup_due": now >= times[0] + timedelta(seconds=interval),
    }


def run_scheduled_cycle(*, backend, now: datetime) -> str:
    """Один проход внешнего планировщика. Все записи выполняет штатный издатель.

    backend предоставляет эксклюзивный lock, доверенные ключи и чтение состояния.
    Новые квитанции выпускает независимый проверяющий после изолированного restore.
    Повтор использует сохранённый результат операции с тем же идентификатором.
    """
    try:
        with backend.exclusive_cycle():
            state = backend.read_verified_state(now)
            due = state["last_backup"] + timedelta(seconds=state["mandate"]["interval_seconds"])
            if now < due:
                return "waiting"
            identity = sha256(
                canonical_json(
                    {
                        "instance_id": INSTANCE,
                        "previous": state["digest"],
                        "mandate": sha256(canonical_json(state["mandate"])).hexdigest(),
                    }
                )
            ).hexdigest()
            with rss_barrier(backend.control_connection, identity) as release_fence:
                captured = backend.capture_once(identity, release_fence=release_fence)
            restored = backend.restore_isolated_once(identity, captured, paused=True)
            if restored.archive != captured.archive:
                raise ValueError("STORAGE_RESTORE_ARCHIVE_CHANGED")
            signed = backend.verify_and_attest(identity, captured, restored)
            proof = next_checkpoint(
                state["mandate"],
                signed,
                owner_key=backend.owner_key,
                verifier_key=backend.verifier_key,
                pinned_rules=state["rules"],
                previous_sequence=state["sequence"],
                previous_digest=state["digest"],
                archive=captured.archive,
                backup=restored.backup,
                restore=restored.receipt,
                now=backend.clock(),
            )
            verified_at = _time(
                proof["backup_restore"]["last_verified_backup_at"], "STORAGE_EVIDENCE_DATE"
            )
            if verified_at <= state["last_backup"] or proof["backup_due"]:
                raise ValueError("STORAGE_CHECKPOINT_NOT_ADVANCED")
            backend.publish_if_current(state["digest"], signed, proof)
            return "updated"
    except Exception as exc:
        # Не передавать владельцу произвольный stderr с путями и секретами.
        import re

        code = str(exc)
        if not re.fullmatch(r"STORAGE_[A-Z0-9_]{1,90}", code):
            code = "STORAGE_RENEWAL_FAILED"
        backend.notify_owner(
            INSTANCE, code, "Проверьте журнал цикла, том и последнюю проверку восстановления."
        )
        raise
