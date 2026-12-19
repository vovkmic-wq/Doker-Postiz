"""Shared E7 trend-selection integration assertions for pytest and CLI runner."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import registry
from synthetic_trend_fixture import (G2_FIXTURE, GLASS_GARDENS_FIXTURE, build_observations, build_profile,
                                     fixture_hashes)
from trend_store import load_selection_receipt, record_observation


SELECTION_FIXTURES = (GLASS_GARDENS_FIXTURE, G2_FIXTURE)


class AcceptanceSkip(Exception):
    """The requested isolated disposable databases are not available."""


def _read_dsn_secret(env, key):
    path_text = env.get(key + "_DSN_FILE")
    if path_text:
        path = Path(path_text)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
            raise AssertionError(f"{key}_DSN_FILE must be a bounded regular secret file")
        value = path.read_text(encoding="utf-8").strip()
    else:
        value = env.get(key + "_DSN")
    if not value:
        raise AcceptanceSkip("admin and restricted runtime DSN files are required")
    return value


def _validate_seed_pair(admin_dsn, runtime_dsn, *, role, disposable_marker, standby=False):
    admin = conninfo_to_dict(admin_dsn)
    runtime = conninfo_to_dict(runtime_dsn)
    allowed = registry.SAFE_DATABASE_DSN_KEYS
    if set(admin) - allowed or set(runtime) - allowed:
        raise AssertionError("test DSN contains an unsupported routing option")
    if standby and any(
        not identity.get(field) for identity in (admin, runtime) for field in ("host", "port", "dbname", "user")
    ):
        raise AssertionError("standby DSNs require an explicit host, port, database and user")
    source = admin.get("dbname", "")
    expected_seed = {"control": "control", "trend": "trends"}.get(role)
    if disposable_marker != "1":
        raise AssertionError("isolated seed database marker is required")
    if not source or (not source.endswith(("_test", "_fixture")) and (standby or source != expected_seed)):
        raise AssertionError("seed database name is outside the explicit test seed allowlist")
    if runtime.get("dbname") != source:
        raise AssertionError("runtime DSN must point to the same disposable seed database")
    if runtime.get("user") == admin.get("user"):
        raise AssertionError("runtime DSN must use a restricted role distinct from the seed admin")
    for field in ("host", "port"):
        if admin.get(field, "5432") != runtime.get(field, "5432"):
            raise AssertionError("admin and runtime DSNs must use the same PostgreSQL endpoint")
    return admin, runtime


def _verify_standby_seed(admin_dsn, runtime_dsn, *, role, run_id, disposable_marker):
    _, runtime = _validate_seed_pair(
        admin_dsn, runtime_dsn, role=role, disposable_marker=disposable_marker, standby=True)
    target = f"e7_{role}_{run_id}_fixture"
    tables = {
        "control": ("instances", "profile_revisions", "commands", "target_bindings"),
        "trend": ("observations", "score_snapshots", "selection_runs", "selected_topics"),
    }
    with psycopg.connect(admin_dsn) as reader:
        reader.execute("SET TRANSACTION READ ONLY")
        if reader.execute("SELECT EXISTS (SELECT FROM pg_database WHERE datname=%s)", (target,)).fetchone()[0]:
            raise AssertionError("standby clone name already exists; preserve for readback")
        flags = reader.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, "
            "EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid) FROM pg_roles r WHERE rolname=%s",
            (runtime.get("user"),),
        ).fetchone()
        if flags is None or any(flags):
            raise AssertionError("standby runtime role must be restricted")
        if reader.execute("SELECT to_regnamespace('editorial_media') IS NOT NULL").fetchone()[0]:
            raise AssertionError("standby seed already contains a media journal schema")
        for table in tables[role]:
            schema = "editorial_" + role
            exists = reader.execute("SELECT to_regclass(%s) IS NOT NULL", (f"{schema}.{table}",)).fetchone()[0]
            if exists and reader.execute(sql.SQL("SELECT EXISTS (SELECT FROM {})").format(
                    sql.Identifier(schema, table))).fetchone()[0]:
                raise AssertionError("standby seed already contains instance data")


def _clone_database_pair(admin_dsn, runtime_dsn, *, role, run_id, disposable_marker, standby=False):
    """Clone a disposable seed DB to a fresh name and preserve its DB ACLs.

    The seed is never changed. Clones are intentionally left in place after
    failures so an interrupted/unknown run is not silently reset or reused.
    """
    admin, runtime = _validate_seed_pair(
        admin_dsn, runtime_dsn, role=role, disposable_marker=disposable_marker, standby=standby)
    source = admin["dbname"]

    target = f"e7_{role}_{run_id}_fixture"
    runtime_user = runtime.get("user")
    maintenance = make_conninfo(admin_dsn, dbname="postgres")
    with psycopg.connect(admin_dsn) as source_db:
        with source_db.cursor() as cursor:
            cursor.execute(
                "SELECT has_database_privilege(%s, current_database(), 'CONNECT'), "
                "has_database_privilege(%s, current_database(), 'CREATE'), "
                "has_database_privilege(%s, current_database(), 'TEMP')",
                (runtime_user, runtime_user, runtime_user),
            )
            source_privileges = tuple(cursor.fetchone())

    # CREATE DATABASE must run outside a transaction. No existing sessions are
    # terminated; PostgreSQL rejects the clone if the source is busy.
    with psycopg.connect(maintenance, autocommit=True) as admin_db:
        with admin_db.cursor() as cursor:
            cursor.execute(
                sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                    sql.Identifier(target), sql.Identifier(source)
                )
            )
            if standby:
                cursor.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(
                    sql.Identifier(target)))
            grants = [name for name, enabled in
                      zip(("CONNECT", "CREATE", "TEMP"), source_privileges, strict=True) if enabled]
            if grants:
                cursor.execute(
                    sql.SQL("GRANT {} ON DATABASE {} TO {}").format(
                        sql.SQL(", ").join(sql.SQL(name) for name in grants),
                        sql.Identifier(target), sql.Identifier(runtime_user),
                    )
                )

    admin_clone = make_conninfo(admin_dsn, dbname=target)
    runtime_clone = make_conninfo(runtime_dsn, dbname=target)
    with psycopg.connect(admin_clone) as clone_db:
        with clone_db.cursor() as cursor:
            cursor.execute(
                "SELECT has_database_privilege(%s, current_database(), 'CONNECT'), "
                "has_database_privilege(%s, current_database(), 'CREATE'), "
                "has_database_privilege(%s, current_database(), 'TEMP')",
                (runtime_user, runtime_user, runtime_user),
            )
            if tuple(cursor.fetchone()) != source_privileges:
                raise AssertionError("database clone privileges do not match the seed database")
    return target, admin_clone, runtime_clone


def run_registered_score_command_and_replay(tmp_path, *, fixture=GLASS_GARDENS_FIXTURE, standby_instance=None):
    agent_version = importlib.metadata.version("max-postiz-agent")
    if agent_version != "0.15.28":
        raise AssertionError("E7 selection acceptance requires max-postiz-agent 0.15.28")
    inputs = fixture_hashes(fixture)
    root = Path(__file__).resolve().parent
    env = os.environ.copy()
    standby = standby_instance is not None
    if standby and (fixture != G2_FIXTURE or re.fullmatch(r"trend-synthetic-[0-9a-f]{12}", standby_instance) is None):
        raise AssertionError("retained selection requires the G2 fixture and an exact synthetic instance ID")
    instance = standby_instance if standby else "trend-synthetic-" + uuid4().hex[:12]
    env["EDITORIAL_INSTANCE_ID"] = instance
    sources = {}
    runtime_sources = {}
    for role in ("control", "trend"):
        key = "EDITORIAL_" + role.upper()
        if standby and (not env.get(key + "_TEST_DSN_FILE") or not env.get(key + "_DSN_FILE")):
            raise AssertionError("retained selection requires explicit file-based fixture DSN pairs")
        admin_dsn = _read_dsn_secret(env, key + "_TEST")
        runtime_dsn = _read_dsn_secret(env, key)
        sources[role] = admin_dsn
        runtime_sources[role] = runtime_dsn
    source_names = {conninfo_to_dict(dsn).get("dbname") for dsn in sources.values()}
    if len(source_names) != 2:
        raise AssertionError("control and trend seed databases must be distinct")

    run_id = instance.removeprefix("trend-synthetic-") if standby else uuid4().hex[:12]
    disposable_marker = env.get("EDITORIAL_CONTROL_TEST_DISPOSABLE")
    if standby:
        for role in ("control", "trend"):
            _verify_standby_seed(sources[role], runtime_sources[role], role=role,
                                 run_id=run_id, disposable_marker=disposable_marker)
        print(json.dumps({"state": "standby_clone_creation_planned", "instance_id": instance,
                          "fixture_databases": {role: f"e7_{role}_{run_id}_fixture"
                                                for role in ("control", "trend")}}),
              file=sys.stderr, flush=True)
    databases = {}
    cloned_names = {}
    for role in ("control", "trend"):
        name, admin_clone, runtime_clone = _clone_database_pair(
            sources[role], runtime_sources[role], role=role, run_id=run_id,
            disposable_marker=disposable_marker, standby=standby,
        )
        cloned_names[role] = name
        databases[role] = admin_clone
        secret = tmp_path / (role + "-runtime-dsn")
        secret.write_text(runtime_clone, encoding="utf-8")
        env["EDITORIAL_" + role.upper() + "_DSN_FILE"] = str(secret)

    # The test role is shared by this disposable seed and must be scoped to
    # the newly generated instance in the control clone only. The source DB
    # and all live instance roles remain untouched.
    control_runtime_user = conninfo_to_dict(runtime_sources["control"]).get("user")
    with psycopg.connect(databases["control"]) as db:
        registry.initialize(db)
        with db.cursor() as cursor:
            cursor.execute(
                "INSERT INTO editorial_control.api_role_instances(role_name, instance_id) "
                "VALUES (%s, %s) ON CONFLICT (role_name) DO UPDATE "
                "SET instance_id=EXCLUDED.instance_id",
                (control_runtime_user, instance),
            )

    def run(*arguments, code=0):
        result = subprocess.run([sys.executable, "-m", "trend_score_runner", *arguments],
                                cwd=root, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == code, result.stderr
        return json.loads(result.stderr if code else result.stdout)

    assert run("init")["state"] == "ready"
    template = json.loads((root / "examples/trend-media.json").read_text(encoding="utf-8"))
    config = build_profile(instance_id=instance, source_template=template, fixture=fixture)
    with psycopg.connect(databases["control"]) as db:
        registry.initialize(db)
        revision = registry.apply_profile_command(db, config=config, command_id=str(uuid4()),
                                                  actor="fixture-owner", expected_revision=None)["revision"]
    now = datetime.now(timezone.utc)
    end = now - timedelta(seconds=5)
    topic_id, = config["profile_options"]["selection"]["topic_categories"]
    args = ("score", "--revision", revision, "--topic", topic_id, "--language", "en", "--cutoff")
    if not standby:
        assert run(*args, (now - timedelta(hours=1)).isoformat(), code=2)["code"] == "TREND_WINDOW_EXPIRED"
        assert run(*args, end.isoformat())["state"] == "insufficient_evidence"
    with psycopg.connect(databases["trend"]) as db:
        for row in build_observations(
            window_start=(end - timedelta(hours=1)).isoformat(),
            window_end=end.isoformat(), observed_at=end.isoformat(), fixture=fixture,
        ):
            record_observation(db, instance_id=instance, observation=row, now=now, window_seconds=3600,
                               ttl_seconds=300)
    scored = run(*args, end.isoformat())
    assert scored["state"] == "scored" and scored["publishable"] is False
    replay = run("replay", "--snapshot-id", scored["snapshot_id"])
    assert replay["matches_recorded"] and replay["score"]["policy_snapshot"]["profile_revision"] == revision
    selection_args = ("select", "--revision", revision, "--language", "en", "--cutoff", end.isoformat(),
                      "--snapshot-id", scored["snapshot_id"], "--operation")
    if standby:
        selected = run(*selection_args, "g2-wan-standby-selection-v1")
    else:
        assert run("score", "--revision", "sha256:" + "0" * 64, *args[3:], end.isoformat(),
                   code=2)["code"] == "TREND_PROFILE_REVISION_MISMATCH"
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, *selection_args, "operation-a") for _ in range(2)]
            selected, concurrent = sorted((f.result() for f in futures), key=lambda r: not r["persisted"])
        assert not concurrent["persisted"] and concurrent["selection_id"] == selected["selection_id"]
        repeated = run(*selection_args, "operation-a")
        assert repeated["selection_id"] == selected["selection_id"] and not repeated["persisted"]
        cooldown = run(*selection_args, "operation-b")
        assert not cooldown["selection"]["selected"]
        assert cooldown["selection"]["rejected"][0]["reason"] == "TOPIC_COOLDOWN"
    assert selected["persisted"] and not selected["publishable"]
    assert selected["selection"]["selected"][0]["topic_id"] == topic_id
    replayed = run("replay-selection", "--selection-id", selected["selection_id"])
    assert replayed["matches_recorded"] and replayed["publishable"] is False
    with psycopg.connect((tmp_path / "trend-runtime-dsn").read_text(encoding="utf-8")) as reader:
        reader.execute("SET TRANSACTION READ ONLY")
        selection_receipt = load_selection_receipt(
            reader, instance_id=instance, selection_id=selected["selection_id"])
    assert selection_receipt["selection"] == replayed["selection"]
    selection_receipt_sha256 = hashlib.sha256(
        json.dumps(selection_receipt, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    evidence = {
        "agent_version": agent_version,
        "instance_id": instance,
        "fixture_databases": cloned_names,
        "runtime_role_scoped_to_test_instance": True,
        "publishable": False,
        "synthetic_fixture_only": True,
        "real_popularity_claim": False,
        "profile_revision": revision,
        "score_snapshot_id": scored["snapshot_id"],
        "score": replay["score"]["score"],
        "score_input_observation_ids": replay["score"]["observation_ids"],
        "score_provenance": replay["score"]["provenance"],
        "selection_id": selected["selection_id"],
        "selected_topics": selected["selection"]["selected"],
        "fixture": fixture,
        "fixture_hashes": inputs,
        "selection_receipt_sha256": selection_receipt_sha256,
        "selection_recorded_at": selection_receipt["selection"]["selected_at"],
        "video_generation_authorized": False,
        "external_sends": 0,
    }
    if standby:
        with psycopg.connect(databases["control"]) as reader:
            reader.execute("SET TRANSACTION READ ONLY")
            if (reader.execute("SELECT count(*) FROM editorial_control.instances").fetchone()[0] != 1
                    or reader.execute("SELECT count(*) FROM editorial_control.profile_revisions").fetchone()[0] != 1
                    or reader.execute("SELECT to_regnamespace('editorial_media') IS NOT NULL").fetchone()[0]):
                raise AssertionError("standby control clone is outside the one-profile scope")
        with psycopg.connect(databases["trend"]) as reader:
            reader.execute("SET TRANSACTION READ ONLY")
            if (reader.execute("SELECT count(*) FROM editorial_trend.observations").fetchone()[0] != 3
                    or reader.execute("SELECT count(*) FROM editorial_trend.score_snapshots").fetchone()[0] != 1
                    or reader.execute("SELECT count(*) FROM editorial_trend.selection_runs").fetchone()[0] != 1):
                raise AssertionError("standby trend clone is outside the one-selection scope")
        return {"schema": "e7-standby-selection/v1", "state": "selection_retained", **evidence}

    foreign_instance = "trend-" + uuid4().hex[:12]
    foreign_config = json.loads(json.dumps(config))
    foreign_config["instance_id"] = foreign_instance
    with psycopg.connect(databases["control"]) as db:
        foreign_revision = registry.apply_profile_command(
            db, config=foreign_config, command_id=str(uuid4()),
            actor="fixture-owner", expected_revision=None
        )["revision"]
    env["EDITORIAL_INSTANCE_ID"] = foreign_instance
    foreign_replay = run("replay-selection", "--selection-id", selected["selection_id"], code=2)
    assert foreign_replay == {"state": "rejected", "code": "TREND_SELECTION_NOT_FOUND"}
    foreign_select = run("select", "--revision", foreign_revision, "--language", "en", "--cutoff",
                         end.isoformat(), "--operation", "operation-a", "--snapshot-id",
                         scored["snapshot_id"], code=2)
    assert foreign_select == {
        "state": "rejected", "code": "TREND_PROFILE_REVISION_MISMATCH"
    }

    with psycopg.connect(databases["trend"]) as db:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM editorial_trend.selection_runs "
                "WHERE instance_id=%s AND operation_id=%s",
                (foreign_instance, "operation-a"),
            )
            foreign_selection_rows = cursor.fetchone()[0]
    assert foreign_selection_rows == 0
    env["EDITORIAL_INSTANCE_ID"] = instance
    assert run("replay-selection", "--selection-id", selected["selection_id"])["matches_recorded"]

    with psycopg.connect(databases["trend"]) as db:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT instance_id, operation_id, selection_id "
                "FROM editorial_trend.selection_runs "
                "WHERE instance_id = ANY(%s) AND operation_id=%s",
                ([instance, foreign_instance], "operation-a"),
            )
            scoped_claims = {row[0]: (row[1], row[2]) for row in cursor.fetchall()}
    assert scoped_claims == {instance: ("operation-a", selected["selection_id"])}

    with psycopg.connect(databases["control"]) as db:
        config["profile_options"]["selection"]["min_score"] = "0.6"
        updated = registry.apply_profile_command(db, config=config, command_id=str(uuid4()),
                                                 actor="fixture-owner", expected_revision=revision)["revision"]
    conflict = run("select", "--revision", updated, *selection_args[3:], "operation-a", code=2)
    assert conflict == {"state": "rejected", "code": "TREND_SELECTION_OPERATION_CONFLICT"}
    assert run("select", "--revision", updated, *selection_args[3:], "new-policy", code=2)["code"] == "TREND_SCORE_SCOPE_MISMATCH"
    final_replay = run("replay-selection", "--selection-id", selected["selection_id"])
    assert final_replay["matches_recorded"] and final_replay["publishable"] is False
    env["EDITORIAL_INSTANCE_ID"] = foreign_instance
    assert run("replay", "--snapshot-id", scored["snapshot_id"], code=2)["state"] == "rejected"
    return {
        "schema": "trend-selection-integration/v1",
        "state": "passed",
        **evidence,
        "foreign_instance_id": foreign_instance,
        "same_operation_id": "operation-a",
        "instance_scoped_claims": len(scoped_claims),
        "concurrent_cas_single_persist": True,
        "idempotent_replay": True,
        "foreign_selection_replay_rejected": True,
        "foreign_snapshot_replay_rejected": True,
        "foreign_select_rejected_by_rls": True,
        "foreign_selection_rows": foreign_selection_rows,
        "changed_request_rejected": True,
    }
