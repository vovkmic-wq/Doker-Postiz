"""Exercise S19/S20 over HTTP against a new per-test PostgreSQL database."""

import hashlib
import json
import os
import secrets
import socket
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from cryptography.hazmat.primitives import serialization
from psycopg.types.json import Jsonb
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from artifact_store import VolumeAssetStore
import artifact_store_service
import job_api_service
import state_store_service
from normalizer_container_smoke import portion_request
from recipe_rules_asset import C05RecipeRulesAdapter
from recipe_planning import planning_command_id, reserve_key
from recipe_planning_worker import run_one
from recept_http import CONTRACT_DIR, ReceptHTTPClient
from registry import validate_disposable_test_database


@contextmanager
def http(app, port=0):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline and worker.is_alive() and not server.started:
                time.sleep(0.02)
            assert server.started
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(10)
            assert not worker.is_alive()


def smoke(*, test_unknown, retained=None):
    dsn = (Path("/run/secrets/setup_dsn").read_text().strip() if retained is not None
           else os.environ["EDITORIAL_CONTROL_TEST_DSN"])
    if retained is not None:
        if test_unknown or conninfo_to_dict(dsn).get("dbname") != "e56_recipes_test":
            raise ValueError("E56_TEST_DATABASE_REQUIRED")
        retained.mkdir(mode=0o700)
    passwords = {}
    validate_disposable_test_database(
        dsn, disposable_marker=os.environ["EDITORIAL_CONTROL_TEST_DISPOSABLE"]
    )
    with psycopg.connect(dsn) as admin:
        for name in ("s03", "s04"):
            # Both CREATEs fail closed on reused fixtures.
            if not admin.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (name + "_fixture",)
            ).fetchone():
                if retained is None:
                    admin.execute(f"CREATE ROLE {name}_fixture LOGIN")
                else:
                    passwords[name] = secrets.token_hex(32)
                    admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(name + "_fixture"), sql.Literal(passwords[name])))
            admin.execute(f"CREATE SCHEMA {name} AUTHORIZATION {name}_fixture")
    def role_dsn(name):
        options = {"password": passwords[name]} if retained is not None else {}
        return make_conninfo(dsn, user=name + "_fixture", **options)

    s03, s04 = role_dsn("s03"), role_dsn("s04")
    for url, sqlfile in [(s03, "state_store_schema.sql"), (s04, "job_api_schema.sql")]:
        with psycopg.connect(url) as db:
            db.execute((Path(state_store_service.__file__).parent / sqlfile).read_text())
    services = {}
    roles = {"S02": "orchestrator", "S04": "job-api", "S19": "reserve-worker", "S20": "planner"}
    roles["S01"] = "editorial-api"
    tokens = {role: secrets.token_hex(32) for role in roles}
    credentials = {
        r: {
            "role": r,
            "subject": name,
            "token_sha256": hashlib.sha256(tokens[r].encode()).hexdigest(),
        }
        for r, name in roles.items()
    }
    credentials["S01"]["access"] = "recipe-schedule-read"
    key = Ed25519PrivateKey.generate()
    pins = {"fixture": key.public_key()}
    with ExitStack() as stack:
        journal = (retained if retained is not None else Path(stack.enter_context(tempfile.TemporaryDirectory()))) / "claims.db"

        def client(role):
            c = ReceptHTTPClient(role=role, services=services, tokens={roles[role]: tokens[role]})
            stack.callback(c.close)
            return c

        store = VolumeAssetStore(retained / "assets" if retained is not None else Path(stack.enter_context(tempfile.TemporaryDirectory())))
        adapter = C05RecipeRulesAdapter(
            store,
            principal={
                "subject": "fixture",
                "read_scopes": ["preparation"],
                "write_scopes": ["preparation"],
            },
            signer=key.sign,
            verifier=key.public_key().verify,
            key_id="fixture",
        )

        def asset(name):
            return adapter._persist_asset(
                raw=name.encode(),
                operation_id="op-" + name,
                trace_id="trace-fixture",
                kind="source_original",
                media_type="text/plain",
                rights_evidence=[],
                pin_reference_id="ref-" + name,
            )[0]

        evidence = {
            key: asset(key)
            for key in ["original", "snapshot", "rights", "conversion", "review", "photo", "media"]
        }
        services["artifact-store"] = stack.enter_context(
            http(
                artifact_store_service.create_app(
                    store=store,
                    credentials=[
                        {
                            **credentials[r],
                            "read_scopes": ["preparation"],
                            "write_scopes": ["preparation"],
                        }
                        for r in ["S19", "S20"]
                    ],
                    signer=key,
                    key_id="fixture",
                )
            )
        )
        state = state_store_service.PostgresStateStore(lambda: psycopg.connect(s03), pin_keys=pins)
        services["state-store"] = stack.enter_context(
            http(
                state_store_service.create_app(
                    store=state, credentials=list(credentials.values()), contract_dir=CONTRACT_DIR
                ),
                port=18003,
            )
        )
        jobs = job_api_service.Jobs(s04, client("S04"), secrets.token_bytes(40), pins)
        services["job-api"] = stack.enter_context(
            http(job_api_service.create_app(jobs, [credentials[r] for r in ("S02", "S19", "S20")]))
        )
        relay, reserve, planner = client("S02"), client("S19"), client("S20")
        now = datetime.now(timezone.utc).replace(microsecond=0)

        def stamp(moment):
            return moment.isoformat().replace("+00:00", "Z")

        # Pick next day so the case also works within the last hour before midnight.
        as_of = now
        plan_day = (now + timedelta(days=1)).date().isoformat()
        policy = {"policy_id": "fixture", "version": "1", "sha256": "a" * 64}
        holidays = {"events": [], "preparation_lead_days": 14, "publication_lead_days": 7}
        dst = [
            {"platform": platform, "target_id": "synthetic-" + platform}
            for platform in ("max", "telegram")
        ]
        recipe = portion_request(evidence["original"])["original"]
        rh = state_store_service.digest(recipe)
        recipe_id = recipe["recipe_id"]
        snap = {
            "recipe_revision": {"recipe_id": recipe_id, "revision": 1, "sha256": rh},
            "policy": policy,
            "sealed_snapshot": evidence["snapshot"],
            "ready_for": dst,
            "cuisine": "fixture",
            "category": "fixture",
            "not_before": stamp(now - timedelta(hours=1)),
            "expires_at": stamp(now + timedelta(days=3)),
            "rights_evidence": [evidence["rights"]],
            "review_report": evidence["review"],
            "opening_photo": evidence["photo"],
            "conversion_evidence": evidence["conversion"],
            "media_evidence": [evidence["media"]],
        }
        with psycopg.connect(s03) as db:
            db.execute(
                "INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record) "
                "VALUES('recipe',%s,1,%s,%s)",
                (recipe_id, rh, Jsonb(recipe)),
            )

        def submit(label, task_type, resource, payload):
            ident = {
                "task_type": task_type,
                "payload": payload,
                "policy_version": "fixture",
                "contract_version": "1",
                "workflow_id": "workflow-" + label,
                "recipe_id": recipe_id,
            }
            env = {
                **ident,
                "job_id": "job-" + label,
                "operation_id": "op-" + label,
                "trace_id": "trace-" + label,
                "input_hash": state_store_service.digest(ident),
            }
            sub = {
                "resource": resource,
                "envelope": env,
                "event_id": "event-" + label,
                "idempotency_key": "idem-" + label,
                "priority": 4,
                "available_at": stamp(now),
            }
            with psycopg.connect(s03) as db:
                db.execute(
                    "INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,available_at,priority) "
                    "VALUES(%s,%s,%s,%s,%s,%s,4)",
                    (
                        sub["event_id"],
                        sub["idempotency_key"],
                        resource["kind"],
                        resource["id"],
                        Jsonb(env),
                        stamp(now),
                    ),
                )
            relay.post("jobs.submit", sub)
            relay.post(
                "state.ack_outbox",
                {k: sub[k] for k in ("event_id", "idempotency_key")}
                | {k: env[k] for k in ("job_id", "input_hash")},
            )
            return env

        rkey = reserve_key(recipe_id)
        refill = {
            "reserve_id": rkey,
            "expected_revision": 0,
            "as_of": stamp(as_of),
            "limits": {
                "policy": policy,
                "target": 48,
                "refill_at": 24,
                "maximum": 72,
                "parallel_preparation_limit": 1,
                "cuisines": [],
                "categories": [],
            },
            "ready": [snap],
            "holiday_policy": holidays,
            "available_sources": [],
            "counts": dict.fromkeys(
                ("ready", "assigned", "preparing", "rejected", "cancelled", "unknown"), 0
            ),
        }
        plan = {
            "calendar_id": "recipe-calendar",
            "expected_revision": 0,
            "plan_day": plan_day,
            "timezone": "UTC",
            "as_of": stamp(as_of),
            "policy": policy,
            "logical_recipe_plan": 24,
            "min_recipe_gap_seconds": 3600,
            "global_paused": False,
            "global_pause_revision": 0,
            "holiday_policy": holidays,
            "ready_recipes": [snap],
            "target_windows": [
                {"target": t, "paused": False, "pause_revision": 0, "unknown_operations": []}
                for t in dst
            ],
            "reader_quota": {
                "per_reader_per_day": 1,
                "plan_percent": 10,
                "logical_limit": 2,
                "reserved": 0,
                "completed": 0,
                "requests": [],
            },
            "ad_policy": {"state": "disabled", "reason": "allocation_undefined"},
            "ad_candidates": [],
            "existing_reservations": [],
        }
        reserve_env = submit("reserve", "refill-reserve", {"kind": "reserve", "id": rkey}, refill)
        assert run_one(planner, "S20", "planner", "claim-empty", journal)["state"] == "empty"
        assert (
            run_one(reserve, "S19", "reserve-worker", "claim-reserve", journal)["job"]["state"]
            == "succeeded"
        )
        assert (
            reserve.post("state.read", {"resource": {"kind": "reserve", "id": rkey}})["entry"][
                "record"
            ]["state"]
            == "ready"
        )
        if not test_unknown:
            submit("positive", "plan", {"kind": "slot", "id": "recipe-calendar"}, plan)
            logged = {}

            def checked_post(operation, body):
                reply = planner.post(operation, body)
                if operation in {"state.write", "jobs.complete"}:
                    logged[operation] = (body, reply)
                return reply

            from types import SimpleNamespace

            finished = run_one(
                SimpleNamespace(post=checked_post), "S20", "planner", "claim-positive", journal
            )
            assert finished["job"]["state"] == "succeeded"
            # Re-open the on-disk journal with a fresh worker client after terminal acknowledgment loss.
            resumed = run_one(client("S20"), "S20", "planner", "claim-positive", journal)
            assert resumed["job"] == finished["job"]
            slots = finished["job"]["outcome"]["result"]["slots"]
            assert len(slots) == 2 and len({s["slot_id"] for s in slots}) == 2
            assert len({s["logical_id"] for s in slots}) == 1
            for op in ("state.write", "jobs.complete"):
                body, reply = logged[op]
                assert planner.post(op, body) == reply
            with psycopg.connect(s03) as db:
                assert (
                    db.execute(
                        "SELECT count(*) FROM s03.resource_head WHERE kind='slot'"
                    ).fetchone()[0]
                    == 2
                )
                assert db.execute("SELECT count(*) FROM s03.command_receipt").fetchone()[0] == 2
            assert (
                planner.post("state.read", {"resource": {"kind": "reserve", "id": rkey}})["entry"][
                    "record"
                ]["state"]
                == "reserved"
            )
            from recipe_schedule_http_smoke import check_schedule_view

            config_file = Path(__file__).with_name("recipes.json")
            if not config_file.is_file():
                config_file = Path(__file__).parents[2] / "profiles/examples/recipes.json"
            profile = json.loads(config_file.read_bytes())
            if retained is not None:
                profile["instance_id"] = "e56-recipes"
                password = secrets.token_hex(32)
                with psycopg.connect(dsn) as admin:
                    admin.execute(sql.SQL("CREATE ROLE recipe_schedule_reader LOGIN PASSWORD {}").format(
                        sql.Literal(password)))
                    admin.execute("GRANT USAGE ON SCHEMA s03 TO recipe_schedule_reader")
                    admin.execute("GRANT SELECT ON s03.schema_version, s03.audit_event, "
                                  "s03.resource_revision TO recipe_schedule_reader")
                public = key.public_key().public_bytes(
                    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
                files = {
                    "profile.json": json.dumps(profile),
                    "s01-token": tokens["S01"],
                    "credentials.json": json.dumps({"credentials": [credentials["S01"]]}),
                    "pin-keys.json": json.dumps({"keys": {"fixture": public.decode("ascii")}}),
                    "permit-key": secrets.token_hex(32),
                    "reader-dsn": make_conninfo(dsn, user="recipe_schedule_reader", password=password),
                }
                for filename, value in files.items():
                    path = retained / filename
                    path.write_text(value)
                    path.chmod(0o400)
            check_schedule_view(
                dsn=dsn,
                endpoint=lambda app: stack.enter_context(http(app, 18092)),
                s01=client("S01"),
                recipe_id=recipe_id,
                profile=profile,
            )
            return {
                "reserve": "reserved",
                "logical_recipes": 1,
                "platform_slots": 2,
                "schedule_owner_readback": True,
                "exact_replays": 2,
            }
        blocked = submit("blocked", "plan", {"kind": "slot", "id": "recipe-calendar"}, plan)
        # A separate synthetic ledger contains an unresolved external operation which the
        # stale incoming planning snapshot omitted. The fixture is never cleared or retried.
        delivery = {
            "delivery_id": "delivery-unknown",
            "slot_id": "slot-unknown",
            "target": dst[0],
            "operation_id": "unknown",
            "snapshot_hash": "b" * 64,
            "state": "unknown",
            "evidence": [],
        }
        with psycopg.connect(s03) as db:
            db.execute(
                "INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record) "
                "VALUES('delivery','delivery-unknown',1,%s,%s)",
                (state_store_service.digest(delivery), Jsonb(delivery)),
            )
        from recept_http import ReceptRequestRejected

        try:
            run_one(planner, "S20", "planner", "claim-blocked", journal)
        except ReceptRequestRejected as e:
            assert e.status_code == 409 and e.body["code"] == "DELIVERY_UNKNOWN_OR_GAP", (
                e.status_code,
                e.body,
            )
        else:
            raise AssertionError("unknown delivery must block")
        with psycopg.connect(s03) as db:
            assert (
                db.execute("SELECT count(*) FROM s03.resource_head WHERE kind='slot'").fetchone()[0]
                == 0
            )
            assert (
                db.execute(
                    "SELECT count(*) FROM s03.command_receipt WHERE command_id=%s",
                    (planning_command_id(blocked),),
                ).fetchone()[0]
                == 0
            )
        assert (
            reserve.post("state.inspect_command", {"command_id": planning_command_id(reserve_env)})[
                "state"
            ]
            == "applied"
        )
        return {"reserve": "ready", "wrong_role_claim": "empty", "unknown_slot_writes": 0}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--unknown", action="store_true")
    modes.add_argument("--plan", action="store_true")
    modes.add_argument("--seed-e56", type=Path)
    args = parser.parse_args()
    print(json.dumps(smoke(test_unknown=args.unknown, retained=args.seed_e56), sort_keys=True))
