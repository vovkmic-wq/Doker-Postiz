"""Fail-closed PostgreSQL leader lock for one adapted 0.15.28 worker role."""

from __future__ import annotations

from contextlib import contextmanager
import importlib.metadata
import threading

from sqlalchemy import text

from max_postiz_agent.config import AgentError


_LOCK_NAMES = {"news-prepare": "max-postiz:news-prepare-leader:v1"}


def _require_exact_base() -> None:
    import max_postiz_agent

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise AgentError("PLATFORM_BASE_VERSION_MISMATCH", 78)


@contextmanager
def role_leadership(core, role: str):
    """Hold a role-specific PG advisory lock and fence work to its live session."""
    _require_exact_base()
    lock_name = _LOCK_NAMES.get(role)
    if lock_name is None:
        raise AgentError("EDITORIAL_ROLE_LOCK_UNSUPPORTED", 422)
    if core.db.engine.dialect.name != "postgresql":
        raise AgentError("EDITORIAL_POSTGRES_REQUIRED", 409)
    if getattr(core, "editorial_leader_check", None) is not None:
        raise AgentError("EDITORIAL_LEADERSHIP_ALREADY_BOUND", 409)

    with core.db.engine.connect() as connection:
        try:
            acquired = bool(connection.scalar(text(
                "SELECT pg_try_advisory_lock(hashtextextended(:name, 0))"), {"name": lock_name}))
            connection.commit()
        except Exception:
            raise AgentError("EDITORIAL_ROLE_LOCK_UNAVAILABLE", 503) from None
        if not acquired:
            yield False
            return

        try:
            backend_pid = connection.scalar(text("SELECT pg_backend_pid()"))
            connection.commit()
            if type(backend_pid) is not int or backend_pid <= 0:
                raise AgentError("EDITORIAL_ROLE_LOCK_UNAVAILABLE", 503)
            core.editorial_leader_backend_pid = backend_pid
        except Exception:
            try:
                connection.execute(text("SELECT pg_advisory_unlock(hashtextextended(:name, 0))"),
                                   {"name": lock_name})
                connection.commit()
            except Exception:  # noqa: S110 - connection exit releases the advisory lock
                pass
            raise AgentError("EDITORIAL_ROLE_LOCK_UNAVAILABLE", 503) from None

        mutex = threading.RLock()

        def check_owner() -> None:
            with mutex:
                try:
                    if connection.invalidated:
                        raise RuntimeError
                    current_pid = connection.scalar(text("SELECT pg_backend_pid()"))
                    connection.commit()
                    # pg_locks exposes both halves as unsigned OIDs, even
                    # when the original 64-bit advisory key is negative.
                    held = connection.scalar(text(
                        "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory' "
                        "AND pid=pg_backend_pid() "
                        "AND classid=((hashtextextended(:name, 0) >> 32) & 4294967295)::oid "
                        "AND objid=(hashtextextended(:name, 0) & 4294967295)::oid "
                        "AND objsubid=1 AND granted)"), {"name": lock_name})
                    connection.commit()
                    if current_pid != backend_pid or held is not True:
                        raise RuntimeError
                except Exception:
                    raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409) from None

        core.editorial_leader_check = check_owner
        try:
            yield True
        finally:
            def revoked() -> None:
                raise AgentError("EDITORIAL_LEADERSHIP_LOST", 409)

            core.editorial_leader_check = revoked
            core.editorial_leader_backend_pid = None
            try:
                connection.execute(text("SELECT pg_advisory_unlock(hashtextextended(:name, 0))"),
                                   {"name": lock_name})
                connection.commit()
            except Exception:  # noqa: S110 - connection exit releases the advisory lock
                # Closing the owning connection releases session advisory locks.
                pass
