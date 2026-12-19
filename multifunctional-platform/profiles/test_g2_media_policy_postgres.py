"""Opt-in proof against a fresh, throwaway PostgreSQL 16.15 cluster."""

from datetime import timedelta, timezone
import hashlib
import os
import secrets

import pytest

import media_generation_store as media


def _launch_inputs():
    dsn = os.getenv("EDITORIAL_G2_MEDIA_RLS_TEST_DSN")
    if not dsn:
        pytest.skip("explicit disposable G2 media PostgreSQL DSN not configured")
    if os.getenv("EDITORIAL_G2_MEDIA_RLS_TEST_DISPOSABLE") != "1":
        pytest.fail("G2 media PostgreSQL needs an explicit disposable marker")

    from psycopg.conninfo import conninfo_to_dict

    values = conninfo_to_dict(dsn)
    if (set(values) - {"host", "port", "dbname", "user", "password"}
            or values.get("host") != "127.0.0.1"
            or not values.get("port", "").isdecimal()
            or not 1024 <= int(values["port"]) <= 65535
            or int(values["port"]) == 5432
            or values.get("dbname") != media.G2_MEDIA_DATABASE or values.get("user") != "postgres"):
        pytest.fail("G2 media proof requires a fresh exact local fixture on a non-default port")
    return dsn


def _install_fixture_policy(admin, approved_hash, passwords):
    from psycopg import sql

    roles = sql.SQL(", ").join(map(sql.Identifier, passwords))
    writer = sql.Identifier(media.G2_MEDIA_PREPARER_ROLE)
    scope = sql.SQL("instance_id={} AND request_id={}").format(
        sql.Literal(media.G2_VIDEO_INSTANCE_ID), sql.Literal(media.G2_VIDEO_REQUEST_ID))
    with admin.transaction():
        existing = admin.execute(
            "SELECT current_user, current_setting('server_version_num'), "
            "inet_server_addr()='127.0.0.1'::inet AND inet_server_port()=%s, "
            "to_regnamespace('editorial_media') IS NOT NULL, "
            "EXISTS (SELECT FROM pg_roles WHERE rolname::text=ANY(%s))",
            (admin.info.port, list(passwords)),
        ).fetchone()
        if existing != ("postgres", "160015", True, False, False):
            pytest.fail("G2 media proof requires an empty PostgreSQL 16.15 fixture and absent test roles")
        media.initialize(admin)
        admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(media.G2_MEDIA_DATABASE)))
        for role, password in passwords.items():
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOINHERIT NOSUPERUSER "
                                  "NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS").format(
                                      sql.Identifier(role), sql.Literal(password)))
        admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(media.G2_MEDIA_DATABASE), roles))
        admin.execute(sql.SQL("GRANT USAGE ON SCHEMA editorial_media TO {}").format(roles))
        admin.execute(sql.SQL("GRANT SELECT ON editorial_media.schema_meta TO {}").format(roles))
        for table in ("generation_jobs", "generation_events"):
            relation = sql.Identifier("editorial_media", table)
            admin.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(relation))
            admin.execute(sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(relation))
            admin.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(relation, roles))
            admin.execute(sql.SQL("CREATE POLICY {} ON {} FOR SELECT TO {} USING ({})").format(
                sql.Identifier(table + "_select_exact"), relation, roles, scope))
        admin.execute(sql.SQL("GRANT INSERT(instance_id,request_id,request_sha256,state,snapshot) "
                              "ON editorial_media.generation_jobs TO {}").format(writer))
        admin.execute(sql.SQL("GRANT INSERT(instance_id,request_id,revision,event_id,state,payload) "
                              "ON editorial_media.generation_events TO {}").format(writer))
        admin.execute(sql.SQL("CREATE POLICY g2_insert_job ON editorial_media.generation_jobs FOR INSERT TO {} "
                              "WITH CHECK ({} AND request_sha256={} AND state='prepared' AND revision=1 "
                              "AND remote_job_id IS NULL AND result IS NULL)").format(writer, scope, sql.Literal(approved_hash)))
        admin.execute(sql.SQL("CREATE POLICY g2_insert_event ON editorial_media.generation_events FOR INSERT TO {} "
                              "WITH CHECK ({} AND revision=1 AND event_id='prepared' AND state='prepared' "
                              "AND payload->>'request_sha256'={})").format(writer, scope, sql.Literal(approved_hash)))


def test_g2_explicit_event_timestamp_denied_and_default_chronology_survives():
    dsn = _launch_inputs()
    import psycopg
    from psycopg.conninfo import make_conninfo

    passwords = {role: secrets.token_hex(24) for role in (media.G2_MEDIA_PREPARER_ROLE, media.G2_MEDIA_AUDIT_ROLE)}
    scope = {"instance_id": media.G2_VIDEO_INSTANCE_ID, "request_id": media.G2_VIDEO_REQUEST_ID}
    with psycopg.connect(dsn, autocommit=True) as admin:
        wall = admin.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
        app_now = wall - timedelta(minutes=5)
        expires = wall + timedelta(minutes=5)
        snapshot = {
            "prompt": "Synthetic recorded-at ACL proof only", "negative_prompt": "",
            "workflow_sha256": "1" * 64, "backend_binding_sha256": "2" * 64,
            "model_id": "offline-fixture", "model_sha256": "3" * 64, "media_kind": "video", "seed": 42,
            "parameters": {"binding_version": media.G2_HELD_BINDING_VERSION, "runtime_authorized": False,
                           "duration_seconds": 1.125},
            "deadline": expires.isoformat(),
            "budget_limit": {"amount": "0", "currency": "RUB"},
            "estimated_cost": {"amount": "0", "currency": "RUB"},
        }
        approved_hash = hashlib.sha256(media._canonical(snapshot).encode()).hexdigest()
        _install_fixture_policy(admin, approved_hash, passwords)
        writer_dsn = make_conninfo(dsn, user=media.G2_MEDIA_PREPARER_ROLE,
                                   password=passwords[media.G2_MEDIA_PREPARER_ROLE])
        audit_dsn = make_conninfo(dsn, user=media.G2_MEDIA_AUDIT_ROLE, password=passwords[media.G2_MEDIA_AUDIT_ROLE])
        with (psycopg.connect(writer_dsn, autocommit=True) as writer,
              psycopg.connect(audit_dsn, autocommit=True) as audit):
            assert writer.execute(
                "SELECT has_column_privilege('editorial_media.generation_events','recorded_at','INSERT'), "
                "has_column_privilege('editorial_media.generation_events','recorded_at','SELECT')"
            ).fetchone() == (False, True)
            with pytest.raises(psycopg.errors.InsufficientPrivilege, match="permission denied"):
                writer.execute(
                    "INSERT INTO editorial_media.generation_events "
                    "(instance_id,request_id,revision,event_id,state,payload,recorded_at) "
                    "VALUES(%s,%s,1,'prepared','prepared',jsonb_build_object('request_sha256',%s::text),%s)",
                    (scope["instance_id"], scope["request_id"], approved_hash, app_now),
                )
            assert media.load_events(audit, **scope) == []
            started = admin.execute("SELECT clock_timestamp()").fetchone()[0]
            row = media.prepare_held_g2_job(writer, snapshot={**snapshot, "deadline": expires}, now=app_now)
            ended = admin.execute("SELECT clock_timestamp()").fetchone()[0]
            assert row["request_sha256"] == approved_hash
            job = media.load_job(audit, **scope)
            event, = media.load_events(audit, **scope)
            assert event["recorded_at"] == job["created_at"]
            assert app_now < started <= event["recorded_at"] <= ended
            assert event["payload"]["prepared_at"] == app_now.isoformat()
