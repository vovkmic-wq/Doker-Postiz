"""Private PostgreSQL proof for an opt-in MAX browser worker fence.

This module does not authorize browser actions by itself.  It proves that the
current checked-out PostgreSQL session is still the exact holder of
``ServerState.WORKER_LOCK`` for one acquisition generation.
"""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
import re
from threading import RLock
import uuid

from sqlalchemy import text

from .config import AgentError
from .server_state import WORKER_LOCK


_APPLICATION_PREFIX = "mpa-max-fence-"
_APPLICATION_NAME = re.compile(r"^mpa-max-fence-[0-9a-f]{32}$")


@dataclass(frozen=True, slots=True)
class WorkerLockProof:
    database_oid: int
    postmaster_epoch: str
    pid: int
    backend_start_epoch: str
    login: str
    application_name: str


MAX_BROWSER_AUTHORITY_CONTRACT = "max-browser-worker-authority-v1"
_AUTHORITY_FIELDS = {
    "contract", "proof", "publisher_invocation_id", "dispatch_id", "dispatch_owner",
    "snapshot_hash", "target_id", "target_binding_hash", "config_hash",
}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_INVOCATION_ID = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True, slots=True)
class BrowserDispatchAuthority:
    """Transient authority context; never include this object in send journals."""

    proof: WorkerLockProof
    dispatch_id: str
    dispatch_owner: str
    snapshot_hash: str
    target_id: str
    target_binding_hash: str
    config_hash: str


def _validate_proof(proof):
    if (not isinstance(proof, WorkerLockProof)
            or type(proof.database_oid) is not int or proof.database_oid <= 0
            or type(proof.pid) is not int or proof.pid <= 0
            or not isinstance(proof.postmaster_epoch, str) or not 1 <= len(proof.postmaster_epoch) <= 64
            or not isinstance(proof.backend_start_epoch, str) or not 1 <= len(proof.backend_start_epoch) <= 64
            or not isinstance(proof.login, str) or not 1 <= len(proof.login) <= 128
            or not isinstance(proof.application_name, str)
            or not _APPLICATION_NAME.fullmatch(proof.application_name)):
        raise AgentError("MAX_BROWSER_AUTHORITY_PAYLOAD_INVALID", 409)
    return proof


def make_browser_dispatch_authority(proof, *, dispatch_id, dispatch_owner, snapshot_hash,
                                    target_id, target_binding_hash, config_hash):
    """Build transient binding only from the caller's claimed dispatch/target values."""
    proof = _validate_proof(proof)
    if (not isinstance(dispatch_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", dispatch_id)
            or not isinstance(dispatch_owner, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", dispatch_owner)
            or not isinstance(target_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", target_id)
            or any(not isinstance(value, str) or not _SHA256.fullmatch(value)
                   for value in (snapshot_hash, target_binding_hash, config_hash))):
        raise AgentError("MAX_BROWSER_AUTHORITY_PAYLOAD_INVALID", 409)
    return BrowserDispatchAuthority(proof, dispatch_id, dispatch_owner, snapshot_hash,
                                    target_id, target_binding_hash, config_hash)


def encode_browser_dispatch_authority(context, publisher_invocation_id):
    """Serialize an exact, bounded JSON authority envelope for private stdin IPC."""
    if (not isinstance(context, BrowserDispatchAuthority)
            or not isinstance(publisher_invocation_id, str)
            or not _INVOCATION_ID.fullmatch(publisher_invocation_id)):
        raise AgentError("MAX_BROWSER_AUTHORITY_PAYLOAD_INVALID", 409)
    proof = _validate_proof(context.proof)
    return {
        "contract": MAX_BROWSER_AUTHORITY_CONTRACT,
        "proof": {
            "database_oid": proof.database_oid,
            "postmaster_epoch": proof.postmaster_epoch,
            "pid": proof.pid,
            "backend_start_epoch": proof.backend_start_epoch,
            "login": proof.login,
            "application_name": proof.application_name,
        },
        "publisher_invocation_id": publisher_invocation_id,
        "dispatch_id": context.dispatch_id,
        "dispatch_owner": context.dispatch_owner,
        "snapshot_hash": context.snapshot_hash,
        "target_id": context.target_id,
        "target_binding_hash": context.target_binding_hash,
        "config_hash": context.config_hash,
    }


def parse_browser_dispatch_authority(value, *, publisher_invocation_id, dispatch_id, config_hash):
    """Strictly parse IPC data and bind it to this exact publisher invocation."""
    if (not isinstance(value, dict) or set(value) != _AUTHORITY_FIELDS
            or value.get("contract") != MAX_BROWSER_AUTHORITY_CONTRACT
            or value.get("publisher_invocation_id") != publisher_invocation_id
            or value.get("dispatch_id") != dispatch_id or value.get("config_hash") != config_hash):
        raise AgentError("MAX_BROWSER_AUTHORITY_PAYLOAD_INVALID", 409)
    raw = value.get("proof")
    proof_fields = {"database_oid", "postmaster_epoch", "pid", "backend_start_epoch", "login", "application_name"}
    if not isinstance(raw, dict) or set(raw) != proof_fields:
        raise AgentError("MAX_BROWSER_AUTHORITY_PAYLOAD_INVALID", 409)
    proof = _validate_proof(WorkerLockProof(
        database_oid=raw["database_oid"], postmaster_epoch=raw["postmaster_epoch"],
        pid=raw["pid"], backend_start_epoch=raw["backend_start_epoch"],
        login=raw["login"], application_name=raw["application_name"],
    ))
    context = make_browser_dispatch_authority(
        proof, dispatch_id=value["dispatch_id"], dispatch_owner=value["dispatch_owner"],
        snapshot_hash=value["snapshot_hash"], target_id=value["target_id"],
        target_binding_hash=value["target_binding_hash"], config_hash=value["config_hash"],
    )
    return context


def validate_browser_dispatch_claim(context, *, dispatch_id, dispatch_owner, snapshot_hash,
                                    target_id, target_binding_hash, config_hash):
    """Match the transient binding against the freshly loaded PostgreSQL claim."""
    if (not isinstance(context, BrowserDispatchAuthority)
            or (context.dispatch_id, context.dispatch_owner, context.snapshot_hash,
                context.target_id, context.target_binding_hash, context.config_hash)
            != (dispatch_id, dispatch_owner, snapshot_hash, target_id, target_binding_hash, config_hash)):
        raise AgentError("BROWSER_DISPATCH_NOT_APPROVED", 409)


def new_application_name() -> str:
    """Return a per-acquisition marker within PostgreSQL's 63-byte limit."""
    return _APPLICATION_PREFIX + uuid.uuid4().hex


def _read_identity(connection) -> WorkerLockProof:
    row = connection.execute(text(
        "SELECT d.oid::bigint, extract(epoch FROM pg_postmaster_start_time())::text, "
        "a.pid, extract(epoch FROM a.backend_start)::text, a.usename, a.application_name "
        "FROM pg_database AS d "
        "JOIN pg_stat_activity AS a ON a.datid = d.oid AND a.pid = pg_backend_pid() "
        "WHERE d.datname = current_database()"
    )).one_or_none()
    if row is None:
        raise AgentError("MAX_BROWSER_AUTHORITY_IDENTITY_UNAVAILABLE", 409)
    proof = WorkerLockProof(
        database_oid=int(row[0]),
        postmaster_epoch=str(row[1]),
        pid=int(row[2]),
        backend_start_epoch=str(row[3]),
        login=str(row[4]),
        application_name=str(row[5]),
    )
    if (proof.database_oid <= 0 or proof.pid <= 0 or not proof.login
            or not _APPLICATION_NAME.fullmatch(proof.application_name)):
        raise AgentError("MAX_BROWSER_AUTHORITY_IDENTITY_INVALID", 409)
    return proof


def _holds_worker_lock(connection, proof: WorkerLockProof, *, channel=1) -> bool:
    return bool(connection.execute(text(
        "SELECT EXISTS (SELECT 1 FROM pg_locks AS l "
        "JOIN pg_stat_activity AS a ON a.pid = l.pid "
        "WHERE l.locktype = 'advisory' AND l.database = :database_oid "
        "AND l.pid = :pid AND l.classid = :high AND l.objid = :low "
        "AND l.objsubid = 1 AND l.granted AND (l.mode = 'ExclusiveLock' OR "
        "(l.mode = 'ShareLock' AND EXISTS (SELECT 1 FROM pg_locks c "
        "WHERE c.pid=l.pid AND c.database=l.database AND c.locktype='advisory' "
        "AND c.classid=:high AND c.objid=:channel AND c.objsubid=2 "
        "AND c.mode='ExclusiveLock' AND c.granted))) "
        "AND a.datid = :database_oid "
        "AND extract(epoch FROM a.backend_start)::text = :backend_start_epoch "
        "AND a.usename = :login AND a.application_name = :application_name)"
    ), {
        "database_oid": proof.database_oid,
        "pid": proof.pid,
        "high": WORKER_LOCK >> 32,
        "low": WORKER_LOCK & 0xFFFFFFFF,
        "channel": channel,
        "backend_start_epoch": proof.backend_start_epoch,
        "login": proof.login,
        "application_name": proof.application_name,
    }).scalar_one())


def capture_worker_lock_proof(connection, *, channel=1) -> WorkerLockProof:
    """Capture the exact current session only when it owns the existing lock."""
    proof = _read_identity(connection)
    if not _holds_worker_lock(connection, proof, channel=channel):
        raise AgentError("MAX_BROWSER_AUTHORITY_LOCK_NOT_HELD", 409)
    return proof


def check_worker_lock_proof(connection, expected: WorkerLockProof, *, channel=1) -> None:
    """Check from the same LOGIN, even on a separate connection in that database."""
    if not isinstance(expected, WorkerLockProof):
        raise AgentError("MAX_BROWSER_AUTHORITY_PROOF_INVALID", 409)
    if getattr(connection, "invalidated", False):
        raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409)
    try:
        cluster = connection.execute(text(
            "SELECT d.oid::bigint, extract(epoch FROM pg_postmaster_start_time())::text, session_user "
            "FROM pg_database AS d WHERE d.datname = current_database()"
        )).one_or_none()
        if (cluster is None or int(cluster[0]) != expected.database_oid
                or str(cluster[1]) != expected.postmaster_epoch or str(cluster[2]) != expected.login):
            raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409)
        current = connection.execute(text(
            "SELECT a.datid::bigint, extract(epoch FROM pg_postmaster_start_time())::text, "
            "a.pid, extract(epoch FROM a.backend_start)::text, a.usename, a.application_name "
            "FROM pg_stat_activity AS a WHERE a.pid = :pid AND a.datid = :database_oid"
        ), {"pid": expected.pid, "database_oid": expected.database_oid}).one_or_none()
        holder = (WorkerLockProof(int(current[0]), str(current[1]), int(current[2]), str(current[3]),
                                  str(current[4]), str(current[5])) if current is not None else None)
        if holder != expected or not _holds_worker_lock(connection, expected, channel=channel):
            raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409)
    except AgentError:
        raise
    except Exception:
        raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409) from None


@contextmanager
def worker_lock_with_proof(core, *, news_channel=None):
    """Opt-in acquisition of the existing worker lock with a proof generation."""
    if core.db.engine.dialect.name != "postgresql":
        raise AgentError("MAX_BROWSER_AUTHORITY_POSTGRES_REQUIRED", 409)

    # Exact NEWS jobs share the legacy fence and serialize within one transport.
    # The two-int advisory namespace is distinct from the original bigint key.
    channel = {None: 1, "max": 1, "telegram": 2}[news_channel]
    with core.db.engine.connect() as connection:
        previous_application_name = connection.scalar(text("SELECT current_setting('application_name')"))
        marker = new_application_name()
        marker_may_be_set = False
        acquired = False
        proof_installed = False

        def cleanup():
            if proof_installed:
                def revoked():
                    raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409)

                core.editorial_leader_check = revoked
                core.editorial_leader_proof = None
            if connection.invalidated:
                return
            if news_channel is not None:
                # Discard this dedicated session even after partial acquisition.
                connection.invalidate()
                return
            try:
                if acquired:
                    unlocked = bool(connection.scalar(
                        text("SELECT pg_advisory_unlock(:key)"), {"key": WORKER_LOCK}))
                    connection.commit()
                    if not unlocked:
                        raise RuntimeError("worker advisory lock was no longer held")
                if marker_may_be_set:
                    connection.execute(text("SELECT set_config('application_name', :name, false)"),
                                       {"name": previous_application_name})
                    connection.commit()
            except Exception:
                connection.invalidate()
                raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409) from None

        try:
            marker_may_be_set = True
            connection.execute(text("SELECT set_config('application_name', :marker, false)"), {"marker": marker})
            connection.commit()
            if news_channel is None:
                acquired = bool(connection.scalar(
                    text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK}))
            else:
                acquired = bool(connection.scalar(
                    text("SELECT pg_try_advisory_lock_shared(:key)"), {"key": WORKER_LOCK})
                    and connection.scalar(text("SELECT pg_try_advisory_lock(:namespace,:channel)"),
                                          {"namespace": WORKER_LOCK >> 32, "channel": channel}))
            connection.commit()
            if acquired:
                proof = capture_worker_lock_proof(connection, channel=channel)
                connection.commit()
                mutex = RLock()
                core.editorial_leader_proof = proof if channel == 1 else None

                def check_owner():
                    with mutex:
                        check_worker_lock_proof(connection, proof, channel=channel)
                        connection.commit()

                core.editorial_leader_check = check_owner
                proof_installed = True
        except BaseException:
            try:
                cleanup()
            except AgentError:
                pass
            raise

        try:
            yield acquired
        finally:
            cleanup()
