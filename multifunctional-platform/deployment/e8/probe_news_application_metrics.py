"""Read-only NEWS profile metrics probe for the D12 envelope observer.

The probe reads the current NEWS profile/activation from the isolated profile
control DB and aggregate poll/claim state from the NEWS DB. It never contacts
sources or writes records. Its DSNs must belong to dedicated per-instance
read-only database roles.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
from typing import Any, Callable

from news_poll_snapshot import _validate_poll_state
from news_prepare_schema import news_metrics_role_name
from registry import get_current_profile, get_source_polling_activation, metrics_role_name
from source_polling import poll_due
from validate_profiles import validate_profile


_MAX_SECRET_BYTES = 8192
_MAX_SOURCES = 500
_CLAIM_STATES = frozenset({
    "claimed", "bound", "model_started", "completed", "review_required",
    "duplicate", "blocked_unknown",
})
_ACTIVE_CLAIMS = frozenset({"claimed", "bound", "model_started"})
_INSTANCE = re.compile(r"^[a-z][a-z0-9-]{2,47}$")


def _require_session_scope(cursor, *, expected_user: str, expected_database: str) -> None:
    """Verify the authenticated login and isolated database inside its transaction."""
    cursor.execute("SELECT session_user,current_database()")
    row = cursor.fetchone()
    if row != (expected_user, expected_database):
        raise ValueError("NEWS_METRICS_DATABASE_ROLE_SCOPE_MISMATCH")


def _validate_secret_metadata(metadata, *, maximum: int) -> None:
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum:
        raise ValueError("NEWS_METRICS_SECRET_INVALID")
    if os.name != "posix":
        raise ValueError("NEWS_METRICS_SECRET_ACL_UNSUPPORTED")
    if (stat.S_IMODE(metadata.st_mode) & 0o077
            or metadata.st_uid not in {0, os.geteuid()}):
        raise ValueError("NEWS_METRICS_SECRET_PERMISSIONS_INVALID")


def _read_regular_file(path: Path, *, maximum: int) -> bytes:
    """Read a bounded regular file without following a symlink."""
    try:
        metadata = path.lstat()
        _validate_secret_metadata(metadata, maximum=maximum)
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            opened = os.fstat(descriptor)
            _validate_secret_metadata(opened, maximum=maximum)
            if (getattr(metadata, "st_dev", None), getattr(metadata, "st_ino", None)) != (
                    getattr(opened, "st_dev", None), getattr(opened, "st_ino", None)):
                raise ValueError("NEWS_METRICS_SECRET_CHANGED")
            data = bytearray()
            while len(data) <= maximum:
                chunk = os.read(descriptor, min(4096, maximum + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > maximum:
                raise ValueError("NEWS_METRICS_SECRET_INVALID")
            return bytes(data)
        finally:
            os.close(descriptor)
    except OSError:
        raise ValueError("NEWS_METRICS_SECRET_INVALID") from None


def _dsn(path: Path) -> str:
    raw = _read_regular_file(path, maximum=_MAX_SECRET_BYTES)
    try:
        value = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        raise ValueError("NEWS_METRICS_SECRET_INVALID") from None
    if not value or "\n" in value or "\r" in value:
        raise ValueError("NEWS_METRICS_SECRET_INVALID")
    return value


def _source_token(key: bytes, instance_id: str, source_id: str) -> str:
    """Return a stable, per-instance keyed token without exposing source identity."""
    message = b"editorial-news-source-v1\0" + instance_id.encode() + b"\0" + source_id.encode()
    digest = hmac.new(key, message, hashlib.sha256).hexdigest()[:16]
    return "src-" + digest


def _unavailable(reason: str) -> dict[str, dict[str, Any]]:
    return {
        "source_lag": {"state": "unavailable", "reason_code": reason},
        "reserve_ready_count": {"state": "not_applicable", "reason_code": "not_applicable"},
        "reserve_oldest_age_seconds": {"state": "not_applicable", "reason_code": "not_applicable"},
        "pending_count": {"state": "unavailable", "reason_code": reason},
        "unknown_count": {"state": "unavailable", "reason_code": reason},
        "quarantine_count": {"state": "unavailable", "reason_code": "not_configured"},
        "model_queue_count": {"state": "unavailable", "reason_code": reason},
        "model_queue_oldest_age_seconds": {"state": "unavailable", "reason_code": reason},
        "verified_backup": {"state": "unavailable", "reason_code": "receipt_unverified"},
        "verified_restore": {"state": "unavailable", "reason_code": "receipt_unverified"},
    }


def recovery_metrics(*, instance_id: str, support_file: Path, public_key_file: Path,
                     key_id: str, policy_pin: str, boundary_pin: str, now: datetime) -> dict:
    """Project two counters from a signed, fresh coordinated recovery receipt."""
    from cryptography.hazmat.primitives import serialization
    from storage_snapshot_producer import _unique_pairs, verify_storage_support_recovery

    if (not support_file.is_absolute() or not public_key_file.is_absolute()
            or public_key_file.resolve().is_relative_to(support_file.parent.resolve())):
        raise ValueError("NEWS_METRICS_RECOVERY_TRUST_INVALID")
    support = json.loads(_read_regular_file(support_file, maximum=1_048_576),
                         object_pairs_hook=_unique_pairs)
    key = serialization.load_pem_public_key(_read_regular_file(public_key_file, maximum=4096))
    measured, backup, restore, _host_docker_receipt = verify_storage_support_recovery(
        support, key, key_id, instance_id=instance_id, profile="news",
        policy_pin=policy_pin, boundary_pin=boundary_pin, now=now, max_age_seconds=90,
    )
    return {
        f"verified_{kind}": {
            "state": "observed", "measured_at": measured.isoformat().replace("+00:00", "Z"),
            "value": {"age_seconds": int((measured - stamp).total_seconds()),
                      "receipt_sha256": support[f"{kind}_receipt_sha256"]},
        }
        for kind, stamp in (("backup", backup), ("restore", restore))
    }


def _source_rows(connection, *, instance_id: str, profile: dict[str, Any],
                 activation: dict[str, Any], now_epoch: float,
                 token_key: bytes) -> list[dict[str, Any]] | None:
    configured = {row["source_id"]: row for row in profile["sources"]}
    source_ids = activation["source_ids"]
    if (not isinstance(source_ids, list) or len(source_ids) > _MAX_SOURCES
            or len(source_ids) != len(set(source_ids))
            or any(source_id not in configured for source_id in source_ids)):
        raise ValueError("NEWS_METRICS_ACTIVATION_INVALID")
    if activation["state"] == "paused":
        if source_ids:
            raise ValueError("NEWS_METRICS_ACTIVATION_INVALID")
        return None
    if activation["state"] != "polling" or not source_ids:
        raise ValueError("NEWS_METRICS_ACTIVATION_INVALID")

    results = []
    with connection.cursor() as cursor:
        for source_id in sorted(source_ids):
            cursor.execute(
                "SELECT state FROM editorial_news.source_poll_state "
                "WHERE instance_id=%s AND source_id=%s",
                (instance_id, source_id),
            )
            row = cursor.fetchone()
            # An active source with no durable poll row has unknown lag, not zero lag.
            if row is None:
                return None
            state = row[0]
            if isinstance(state, str):
                try:
                    state = json.loads(state)
                except json.JSONDecodeError:
                    raise ValueError("NEWS_METRICS_POLL_STATE_INVALID") from None
            _validate_poll_state(state, instance_id=instance_id, profile="news")
            # Reuse the canonical poll policy/due calculation; no endpoint is contacted.
            source_policy = configured[source_id]
            from source_polling import source_poll_policy

            source_poll_policy(profile, source_policy)
            due = poll_due(state, now=now_epoch)
            results.append({
                "source_key": _source_token(token_key, instance_id, source_id),
                "lag_seconds": due["lag_seconds"],
            })
    return results


def collect_news_metrics(
    *, instance_id: str, control_connection, news_connection,
    token_key: bytes, now: datetime | None = None,
) -> dict[str, Any]:
    """Collect the explicitly supported NEWS counters in read-only snapshots."""
    if not isinstance(instance_id, str) or not _INSTANCE.fullmatch(instance_id):
        raise ValueError("NEWS_METRICS_INSTANCE_INVALID")
    if not isinstance(token_key, bytes) or len(token_key) < 32:
        raise ValueError("NEWS_METRICS_TOKEN_KEY_INVALID")
    injected_clock = now is not None
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("NEWS_METRICS_TIME_INVALID")
    now = now.astimezone(timezone.utc)
    metrics = _unavailable("source_unavailable")

    try:
        with control_connection.transaction(), control_connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            _require_session_scope(
                cursor, expected_user=metrics_role_name(instance_id),
                expected_database="editorial_control",
            )
            current = get_current_profile(control_connection, instance_id)
            if current is None:
                raise ValueError("NEWS_METRICS_PROFILE_UNAVAILABLE")
            profile = current["config"]
            validate_profile(profile)
            if profile["instance_id"] != instance_id or profile["profile"] != "news":
                raise ValueError("NEWS_METRICS_PROFILE_SCOPE_MISMATCH")
            activation = get_source_polling_activation(control_connection, instance_id)
            if (activation is None or activation["profile_revision"] != current["revision"]
                    or activation["instance_id"] != instance_id):
                raise ValueError("NEWS_METRICS_ACTIVATION_SCOPE_MISMATCH")

        with news_connection.transaction(), news_connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            _require_session_scope(
                cursor, expected_user=news_metrics_role_name(instance_id),
                expected_database=instance_id.replace("-", "_") + "_editorial",
            )
            news_measured_at = now if injected_clock else datetime.now(timezone.utc)
            news_now_epoch = news_measured_at.timestamp()
            cursor.execute(
                "SELECT state, count(*) FROM editorial_news.prepare_claims "
                "WHERE instance_id=%s GROUP BY state",
                (instance_id,),
            )
            claim_rows = cursor.fetchall()
            counts: dict[str, int] = {}
            for state, count in claim_rows:
                if state not in _CLAIM_STATES or type(count) is not int or count < 0 or state in counts:
                    raise ValueError("NEWS_METRICS_CLAIM_STATE_INVALID")
                counts[state] = count
            cursor.execute(
                "SELECT count(*), min(updated_at), max(updated_at) FROM editorial_news.prepare_claims "
                "WHERE instance_id=%s AND state='bound'",
                (instance_id,),
            )
            queue_row = cursor.fetchone()
            if (not isinstance(queue_row, tuple) or len(queue_row) != 3
                    or type(queue_row[0]) is not int or queue_row[0] < 0):
                raise ValueError("NEWS_METRICS_MODEL_QUEUE_INVALID")
            model_queue_count, oldest_bound_at, newest_bound_at = queue_row
            if model_queue_count == 0:
                if oldest_bound_at is not None or newest_bound_at is not None:
                    raise ValueError("NEWS_METRICS_MODEL_QUEUE_INVALID")
                model_queue_age = 0.0
            else:
                bound_times = (oldest_bound_at, newest_bound_at)
                if any(not isinstance(value, datetime) or value.tzinfo is None
                       or value.utcoffset() is None for value in bound_times):
                    raise ValueError("NEWS_METRICS_MODEL_QUEUE_INVALID")
                oldest_bound_at, newest_bound_at = (
                    value.astimezone(timezone.utc) for value in bound_times
                )
                if newest_bound_at > news_measured_at:
                    raise ValueError("NEWS_METRICS_MODEL_QUEUE_CLOCK_SKEW")
                model_queue_age = (news_measured_at - oldest_bound_at).total_seconds()
                if model_queue_age < 0:
                    raise ValueError("NEWS_METRICS_MODEL_QUEUE_INVALID")
            source_lag = _source_rows(
                news_connection, instance_id=instance_id, profile=profile,
                activation=activation, now_epoch=news_now_epoch, token_key=token_key,
            )

        with control_connection.transaction(), control_connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            _require_session_scope(
                cursor, expected_user=metrics_role_name(instance_id),
                expected_database="editorial_control",
            )
            confirmed = get_current_profile(control_connection, instance_id)
            confirmed_activation = get_source_polling_activation(control_connection, instance_id)
            if (confirmed is None or confirmed_activation is None
                    or confirmed["revision"] != current["revision"]
                    or confirmed_activation["profile_revision"] != activation["profile_revision"]
                    or confirmed_activation["activation_revision"] != activation["activation_revision"]
                    or confirmed_activation["state"] != activation["state"]
                    or confirmed_activation["source_ids"] != activation["source_ids"]):
                raise ValueError("NEWS_METRICS_CONTROL_REVISION_CHANGED")

        metrics["source_lag"] = (
            {"state": "observed", "measured_at": news_measured_at.isoformat().replace("+00:00", "Z"),
             "value": source_lag}
            if source_lag is not None else {"state": "unavailable", "reason_code": "source_unavailable"}
        )
        metrics["pending_count"] = {
            "state": "observed", "measured_at": news_measured_at.isoformat().replace("+00:00", "Z"),
            "value": sum(counts.get(state, 0) for state in _ACTIVE_CLAIMS),
        }
        metrics["unknown_count"] = {
            "state": "observed", "measured_at": news_measured_at.isoformat().replace("+00:00", "Z"),
            "value": counts.get("blocked_unknown", 0),
        }
        metrics["model_queue_count"] = {
            "state": "observed", "measured_at": news_measured_at.isoformat().replace("+00:00", "Z"),
            "value": model_queue_count,
        }
        metrics["model_queue_oldest_age_seconds"] = {
            "state": "observed", "measured_at": news_measured_at.isoformat().replace("+00:00", "Z"),
            "value": model_queue_age,
        }
    except Exception:
        # Never expose a DSN, source row, SQL text, or driver exception in the probe payload.
        metrics = _unavailable("source_unavailable")

    snapshot_at = (now if injected_clock else datetime.now(timezone.utc)).isoformat().replace("+00:00", "Z")
    return {
        "schema": "editorial-application-probe-v2",
        "instance_id": instance_id,
        "profile": "news",
        "snapshot_at": snapshot_at,
        "metrics": metrics,
    }


def main(argv: list[str] | None = None, *, connect_factory: Callable[..., Any] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--control-dsn-file", type=Path, required=True)
    parser.add_argument("--news-metrics-dsn-file", type=Path, required=True)
    parser.add_argument("--source-token-key-file", type=Path, required=True)
    parser.add_argument("--recovery-support-file", type=Path)
    parser.add_argument("--recovery-public-key-file", type=Path)
    parser.add_argument("--recovery-key-id")
    parser.add_argument("--recovery-policy-sha256")
    parser.add_argument("--recovery-boundary-sha256")
    args = parser.parse_args(argv)
    if not _INSTANCE.fullmatch(args.instance):
        parser.error("invalid instance")
    recovery = (args.recovery_support_file, args.recovery_public_key_file, args.recovery_key_id,
                args.recovery_policy_sha256, args.recovery_boundary_sha256)
    if any(recovery) and not all(recovery):
        parser.error("all recovery support settings are required together")
    token_key = _read_regular_file(args.source_token_key_file, maximum=4096)
    if len(token_key) < 32:
        parser.error("source token key is too short")
    try:
        control_dsn = _dsn(args.control_dsn_file)
        news_dsn = _dsn(args.news_metrics_dsn_file)
    except ValueError:
        parser.error("invalid metrics secret file")
    if connect_factory is None:
        import psycopg

        connect_factory = psycopg.connect
    options = "-c default_transaction_read_only=on -c statement_timeout=5s -c lock_timeout=2s"
    try:
        with connect_factory(control_dsn, connect_timeout=5, options=options) as control_db, \
                connect_factory(news_dsn, connect_timeout=5, options=options) as news_db:
            payload = collect_news_metrics(
                instance_id=args.instance, control_connection=control_db,
                news_connection=news_db, token_key=token_key,
            )
    except Exception:
        payload = {
            "schema": "editorial-application-probe-v2",
            "instance_id": args.instance,
            "profile": "news",
            "snapshot_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "metrics": _unavailable("source_unavailable"),
        }
    if all(recovery):
        try:
            payload["metrics"].update(recovery_metrics(
                instance_id=args.instance, support_file=recovery[0], public_key_file=recovery[1],
                key_id=recovery[2], policy_pin=recovery[3], boundary_pin=recovery[4],
                now=datetime.now(timezone.utc),
            ))
        except (ValueError, OSError, TypeError):
            # Keep the default receipt_unverified fields; never expose evidence contents.
            pass
    print(json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
