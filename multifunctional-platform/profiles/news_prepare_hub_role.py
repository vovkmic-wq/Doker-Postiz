"""Provision the prepare-only PostgreSQL login for a dedicated NEWS Hub database."""

from __future__ import annotations

import os
from pathlib import Path
import re

from psycopg import sql

from registry import RegistryError, validate_database_conninfo


_READ = ("alembic_version", "channels", "source_cursors", "stories", "materials",
         "jobs", "budget_ledger", "generation_runs", "drafts", "draft_revisions")
_INSERT = ("stories", "materials", "material_media", "jobs", "budget_ledger",
           "generation_runs", "drafts", "draft_revisions", "audit_events")
_UPDATE = {
    # PostgreSQL requires UPDATE for the native SELECT FOR UPDATE statements.
    # The trigger below denies actual changes to these rows by this login.
    "channels": ("id",),
    "materials": ("id",),
    "drafts": ("id",),
    "jobs": ("state", "attempts", "error", "owner", "lease_until"),
    "budget_ledger": ("state",),
    "source_cursors": ("last_success", "next_due", "status"),
}
_GUARDED = ("channels", "materials", "drafts", "draft_revisions", "jobs")
_GUARD_DDL = """
CREATE FUNCTION public.news_prepare_hub_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF current_user::text <> TG_ARGV[0] THEN
        RETURN NEW;
    END IF;
    IF TG_TABLE_NAME = 'materials' AND TG_OP = 'INSERT' THEN
        RETURN NEW;
    ELSIF TG_TABLE_NAME = 'drafts' AND TG_OP = 'INSERT' THEN
        IF NEW.channel_id = 'main' AND NEW.revision = 1
           AND NEW.state IN ('review_pending', 'rejected')
           AND NEW.scheduled_at IS NULL AND NEW.commercial IS FALSE THEN
            RETURN NEW;
        END IF;
    ELSIF TG_TABLE_NAME = 'draft_revisions' AND TG_OP = 'INSERT' THEN
        IF NEW.revision = 1 AND EXISTS (
            SELECT FROM public.drafts d WHERE d.id = NEW.draft_id
              AND d.revision = NEW.revision AND d.config_id = NEW.config_id
              AND d.channel_id = 'main' AND d.state IN ('review_pending', 'rejected')
              AND d.current::jsonb = NEW.payload::jsonb
        ) THEN
            RETURN NEW;
        END IF;
    ELSIF TG_TABLE_NAME = 'jobs' THEN
        IF NEW.kind = 'edit' AND NEW.key = 'edit:main:' || NEW.subject_id || ':' || NEW.config_id
           AND NEW.owner IS NULL AND NEW.lease_until = 0 THEN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state = 'queued' AND NEW.attempts = 0 AND NEW.error IS NULL THEN
                    RETURN NEW;
                END IF;
            ELSIF (OLD.state = 'queued' AND OLD.attempts = 0
                       AND NEW.state = 'blocked_unknown' AND NEW.attempts = 1)
               OR (OLD.state = 'blocked_unknown' AND OLD.attempts = 1
                       AND NEW.state IN ('blocked_unknown', 'succeeded') AND NEW.attempts = 1) THEN
                RETURN NEW;
            END IF;
        END IF;
    END IF;
    RAISE EXCEPTION 'NEWS_PREPARE_HUB_MUTATION_FORBIDDEN' USING ERRCODE = '42501';
END;
$$
"""


def hub_prepare_role_name(instance_id: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
        raise RegistryError("INSTANCE_ID_INVALID")
    return "news_prep_" + instance_id.replace("-", "_")


def hub_prepare_grant_contract() -> tuple[dict, dict, dict]:
    """Return exact table, column, and sequence grants for the Hub login."""
    tables = {name: ({"SELECT"} if name in _READ else set()) | ({"INSERT"} if name in _INSERT else set())
              for name in set(_READ) | set(_INSERT)}
    columns = {name: {column: {"UPDATE"} for column in names} for name, names in _UPDATE.items()}
    return tables, columns, {}


def provision_hub_prepare_role(connection, *, instance_id: str, password: str) -> str:
    """Create one dedicated login and its grants atomically, on a migrated Hub DB."""
    role_name = hub_prepare_role_name(instance_id)
    if not isinstance(password, str) or len(password) < 32 or any(ch in password for ch in "\r\n"):
        raise RegistryError("NEWS_PREPARE_HUB_CREDENTIAL_INVALID")
    role = sql.Identifier(role_name)
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=%s)", (role_name,))
        if cursor.fetchone() != (False,):
            raise RegistryError("NEWS_PREPARE_HUB_ROLE_ALREADY_EXISTS")
        cursor.execute(sql.SQL(
            "CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER NOCREATEDB "
            "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        ).format(role, sql.Literal(password)))
        cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(connection.info.dbname), role))
        cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        for privilege, tables in (("SELECT", _READ), ("INSERT", _INSERT)):
            cursor.execute(sql.SQL("GRANT {} ON TABLE {} TO {}").format(
                sql.SQL(privilege),
                sql.SQL(", ").join(sql.Identifier("public", table) for table in tables), role))
        for table, columns in _UPDATE.items():
            cursor.execute(sql.SQL("GRANT UPDATE ({}) ON TABLE {} TO {}").format(
                sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier("public", table), role))
        cursor.execute(_GUARD_DDL)
        cursor.execute("REVOKE ALL ON FUNCTION public.news_prepare_hub_guard() FROM PUBLIC")
        for table in _GUARDED:
            cursor.execute(sql.SQL(
                "CREATE TRIGGER news_prepare_hub_guard BEFORE INSERT OR UPDATE ON {} "
                "FOR EACH ROW EXECUTE FUNCTION public.news_prepare_hub_guard({})"
            ).format(sql.Identifier("public", table), sql.Literal(role_name)))
        cursor.execute(
            "SELECT has_database_privilege(%s,current_database(),'CREATE'), "
            "has_schema_privilege(%s,'public','CREATE'), EXISTS ("
            "SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f') "
            "AND c.relname <> ALL(%s) AND has_any_column_privilege(%s,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')"
            "), EXISTS ("
            "SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f') "
            "AND has_table_privilege(%s,c.oid,'DELETE,TRUNCATE,TRIGGER'))",
            (role_name, role_name, sorted(set(_READ) | set(_INSERT)), role_name, role_name),
        )
        if cursor.fetchone() != (False, False, False, False):
            raise RegistryError("NEWS_PREPARE_HUB_ROLE_PRIVILEGE_INVALID")
    return role_name


def require_hub_prepare_role(database, instance_id: str) -> None:
    """Reject an administrator, a different login or missing mutation guards."""
    from sqlalchemy import text

    role = hub_prepare_role_name(instance_id)
    with database.engine.connect() as connection:
        row = connection.execute(text(
            "SELECT session_user=current_user, current_user::text, "
            "NOT (r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole "
            "OR r.rolreplication OR r.rolbypassrls), "
            "NOT EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid), "
            "(SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
            "JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND c.relname IN ('channels','materials','drafts','draft_revisions','jobs') "
            "AND t.tgname='news_prepare_hub_guard' AND t.tgtype=23 AND t.tgenabled IN ('O','A') "
            "AND t.tgfoid=to_regprocedure('public.news_prepare_hub_guard()') "
            "AND t.tgargs=convert_to(current_user::text,'UTF8') || decode('00','hex')) "
            "FROM pg_catalog.pg_roles r WHERE r.rolname=current_user"
        )).one_or_none()
        if row != (True, role, True, True, len(_GUARDED)):
            raise RegistryError("NEWS_PREPARE_HUB_ROLE_INVALID")


def main() -> int:
    import psycopg

    try:
        instance = os.environ["EDITORIAL_INSTANCE_ID"]
        expected = {"expected_db": os.environ["NEWS_PREPARE_HUB_DATABASE_NAME"],
                    "expected_host": os.environ["NEWS_PREPARE_HUB_DATABASE_HOST"]}
        admin_dsn = Path(os.environ["NEWS_PREPARE_HUB_ADMIN_DSN_FILE"]).read_text().strip()
        runtime_dsn = Path(os.environ["EDITORIAL_HUB_DATABASE_URL_FILE"]).read_text().strip()
        if not admin_dsn or not runtime_dsn or any(ch in admin_dsn + runtime_dsn for ch in "\r\n"):
            raise RegistryError("NEWS_PREPARE_HUB_CREDENTIAL_INVALID")
        admin = validate_database_conninfo(
            admin_dsn, **expected, expected_user=os.environ["NEWS_PREPARE_HUB_ADMIN_USER"])
        runtime = validate_database_conninfo(
            runtime_dsn, **expected, expected_user=hub_prepare_role_name(instance))
        if (not admin.get("password") or not runtime.get("password")
                or admin.get("password") == runtime.get("password")):
            raise RegistryError("NEWS_PREPARE_HUB_CREDENTIAL_INVALID")
        with psycopg.connect(admin_dsn, connect_timeout=5) as connection:
            role = provision_hub_prepare_role(connection, instance_id=instance, password=runtime["password"])
        print("NEWS_PREPARE_HUB_ROLE_READY:" + role)
        return 0
    except RegistryError as exc:
        print(exc.code)
    except (KeyError, OSError, ValueError, psycopg.Error):
        print("NEWS_PREPARE_HUB_ROLE_INIT_FAILED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
