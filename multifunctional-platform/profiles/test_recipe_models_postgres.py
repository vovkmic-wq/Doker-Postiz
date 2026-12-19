"""Opt-in native S09 replay against two empty, isolated PostgreSQL fixture databases."""

import json
import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import httpx
from PIL import Image
import psycopg
from psycopg.types.json import Jsonb
import pytest
import socket
import threading
import time
from contextlib import ExitStack

import uvicorn

from artifact_store import VolumeAssetStore
from effect_executor import EffectExecutor
import job_api_service
from recipe_madlad_runtime import MadladRuntime
from recipe_model_worker import ModelAssets
from recipe_normalizer_worker import _sha
from recept_http import CONTRACT_DIR, ReceptHTTPClient
import state_store_service
from test_recipe_rules_asset import adapter_for, seed_source_asset
from test_recipe_translator_worker import make_fixture


def exercise_approved_planner(dsn, access, roles, journal, ready_input, expected, assets, evidence):
    """Submit and reconcile real reserve and calendar jobs for the reviewed recipe."""
    from recipe_advance_worker import task_hash
    from recipe_planning_worker import run_one
    from recipe_translator_worker import validated

    relay = access("S02")
    recipe_id = ready_input["recipe_revision"]["recipe_id"]
    policy = ready_input["policy"]
    targets = ready_input["ready_for"]
    now = datetime.now(timezone.utc).replace(microsecond=0)
    as_of = now.isoformat().replace("+00:00", "Z")
    holiday_policy = {"events": [], "preparation_lead_days": 14, "publication_lead_days": 7}
    reserve_key = expected["reserve_id"]
    calendar_id = "recipe-calendar"

    def submit(label, task_type, resource, payload):
        envelope = {
            "task_type": task_type, "contract_version": "1", "policy_version": policy["policy_id"],
            "recipe_id": recipe_id, "workflow_id": "workflow-" + label, "payload": payload,
            "job_id": "job-" + label, "operation_id": "op-" + label, "trace_id": "trace-" + label,
        }
        envelope["input_hash"] = task_hash(envelope)
        event = {
            "resource": resource, "envelope": envelope, "event_id": "event-" + label,
            "idempotency_key": "idem-" + label, "priority": 4, "available_at": as_of,
        }
        with psycopg.connect(dsn) as db:
            db.execute(
                "INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,"
                "envelope,available_at,priority) VALUES(%s,%s,%s,%s,%s,%s,4)",
                (event["event_id"], event["idempotency_key"], resource["kind"], resource["id"],
                 Jsonb(envelope), as_of),
            )
        relay.post("jobs.submit", event)
        relay.post("state.ack_outbox", {
            "event_id": event["event_id"], "idempotency_key": event["idempotency_key"],
            "job_id": envelope["job_id"], "input_hash": envelope["input_hash"],
        })

    def finish(role, request_id):
        client = access(role)
        acknowledgments = {}

        def capture(operation, body):
            reply = client.post(operation, body)
            if operation in ("state.write", "jobs.complete"):
                acknowledgments[operation] = body, reply
            return reply

        completed = run_one(SimpleNamespace(post=capture), role, roles[role], request_id, journal)
        assert completed["job"]["state"] == "succeeded"
        restarted = access(role)
        assert run_one(restarted, role, roles[role], request_id, journal)["job"] == completed["job"]
        for operation in ("state.write", "jobs.complete"):
            body, reply = acknowledgments[operation]
            assert restarted.post(operation, body) == reply
        assert run_one(restarted, role, roles[role], request_id + "-new", journal)["state"] == "empty"
        return completed["job"]["outcome"]["result"]

    refill = {
        "reserve_id": reserve_key, "expected_revision": 0, "as_of": as_of,
        "limits": {"policy": policy, "target": 48, "refill_at": 24, "maximum": 72,
                   "parallel_preparation_limit": 1, "cuisines": [], "categories": []},
        "ready": [ready_input], "holiday_policy": holiday_policy, "available_sources": [],
        "counts": dict.fromkeys(("ready", "assigned", "preparing", "rejected", "cancelled", "unknown"), 0),
    }
    plan = {
        "calendar_id": calendar_id, "expected_revision": 0,
        "plan_day": (now + timedelta(days=1)).date().isoformat(), "timezone": "UTC", "as_of": as_of,
        "policy": policy, "logical_recipe_plan": 24, "min_recipe_gap_seconds": 3600,
        "global_paused": False, "global_pause_revision": 0, "holiday_policy": holiday_policy,
        "ready_recipes": [ready_input], "target_windows": [
            {"target": target, "paused": False, "pause_revision": 0, "unknown_operations": []}
            for target in targets
        ],
        "reader_quota": {"per_reader_per_day": 1, "plan_percent": 10, "logical_limit": 2,
                         "reserved": 0, "completed": 0, "requests": []},
        "ad_policy": {"state": "disabled", "reason": "allocation_undefined"},
        "ad_candidates": [], "existing_reservations": [],
    }
    validated("PrepReserveInput", refill)
    validated("PrepPlanInput", plan)
    reserve_resource = {"kind": "reserve", "id": reserve_key}
    submit("native-reserve", "refill-reserve", reserve_resource, refill)
    finish("S19", "claim-native-reserve")
    assert access("S19").post("state.read", {"resource": reserve_resource})["entry"]["record"] == expected

    submit("native-plan", "plan", {"kind": "slot", "id": calendar_id}, plan)
    slots = finish("S20", "claim-native-plan")["slots"]
    assert len(slots) == 2 and len({slot["slot_id"] for slot in slots}) == 2
    assert len({slot["logical_id"] for slot in slots}) == 1
    assert {tuple(sorted(v["target"].items())) for v in slots} == {tuple(sorted(v.items())) for v in targets}
    planner = access("S20")
    reserved = planner.post("state.read", {"resource": reserve_resource})["entry"]["record"]
    assert reserved == {**expected, "state": "reserved"}
    for slot in slots:
        assert slot["recipe_revision"] == ready_input["recipe_revision"]
        assert slot["snapshot"] == ready_input["sealed_snapshot"]
        row = planner.post("state.read", {"resource": {"kind": "slot", "id": slot["slot_id"]}})["entry"]
        assert row["revision"] == 1
        assert row["record"] == {
            "slot_id": slot["slot_id"], "snapshot_hash": slot["snapshot"]["sha256"],
            "logical_id": slot["logical_id"], "publication_type": "recipe",
            "schedule_at": slot["schedule_at"], "timezone": slot["timezone"],
            "targets": [slot["target"]], "state": "reserved",
            "policy_hash": slot["policy"]["sha256"], "evidence": expected["evidence"],
        }
        snapshot_bytes = assets.read(slot["snapshot"])
        assert sha256(snapshot_bytes).hexdigest() == slot["snapshot"]["sha256"]
        assert json.loads(snapshot_bytes) == evidence
        assert sha256(assets.read(evidence["review_report"])).hexdigest() == evidence["review_report"]["sha256"]
        assert sha256(assets.read(evidence["opening_photo"])).hexdigest() == evidence["opening_photo"]["sha256"]
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT kind,count(*) FROM s03.resource_head WHERE kind IN ('reserve','slot') "
                          "GROUP BY kind ORDER BY kind").fetchall() == [("reserve", 1), ("slot", 2)]
        assert db.execute("SELECT principal_role,count(*) FROM s03.command_receipt "
                          "WHERE principal_role IN ('S19','S20') GROUP BY principal_role "
                          "ORDER BY principal_role").fetchall() == [("S19", 1), ("S20", 1)]
    return {
        "recipe_id": recipe_id,
        "recipe_revision": expected["recipe_revision"],
        "reserve_id": expected["reserve_id"],
        "slot_ids": sorted(slot["slot_id"] for slot in slots),
        "slot_targets": sorted(
            ({"slot_id": slot["slot_id"], **slot["target"]} for slot in slots),
            key=lambda item: item["slot_id"],
        ),
        "snapshot_sha256": ready_input["sealed_snapshot"]["sha256"],
        "seed_kind": "approved-s10-c05",
    }


def export_native_schedule_expectation(expectation):
    """Opt-in export for a later native readback; normal pytest runs write nothing."""
    destination = os.getenv("E5_NATIVE_SCHEDULE_EXPECTATION_FILE")
    if not destination:
        return
    output = Path(destination)
    if not output.parent.is_dir() or output.exists() or output.is_symlink():
        raise ValueError("NATIVE_SCHEDULE_EXPECTATION_OUTPUT_INVALID")
    document = {
        "schema": "E5NativeScheduleExpectation/v1",
        "instance_id": "e56-recipes",
        **expectation,
    }
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(output, flags, 0o400)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(document, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def test_native_schedule_expectation_export_is_opt_in_and_no_overwrite(tmp_path, monkeypatch):
    expectation = {
        "recipe_id": "recipe-s10-42", "recipe_revision": 3,
        "reserve_id": "reserve-s20-42", "slot_ids": ["slot-max-42", "slot-telegram-42"],
        "slot_targets": [
            {"slot_id": "slot-max-42", "platform": "max", "target_id": "synthetic-max"},
            {"slot_id": "slot-telegram-42", "platform": "telegram", "target_id": "synthetic-telegram"},
        ],
        "snapshot_sha256": "a" * 64, "seed_kind": "approved-s10-c05",
    }
    monkeypatch.delenv("E5_NATIVE_SCHEDULE_EXPECTATION_FILE", raising=False)
    export_native_schedule_expectation(expectation)
    output = tmp_path / "native-schedule-expected.json"
    monkeypatch.setenv("E5_NATIVE_SCHEDULE_EXPECTATION_FILE", str(output))
    export_native_schedule_expectation(expectation)
    assert json.loads(output.read_text("utf-8")) == {
        "schema": "E5NativeScheduleExpectation/v1", "instance_id": "e56-recipes", **expectation,
    }
    with pytest.raises(ValueError, match="NATIVE_SCHEDULE_EXPECTATION_OUTPUT_INVALID"):
        export_native_schedule_expectation(expectation)
    if os.name == "nt":
        pytest.skip("Windows does not preserve POSIX file permission bits")
    assert output.stat().st_mode & 0o777 == 0o400


@pytest.fixture
def serve_role():
    """Expose each service on its own ephemeral loopback port and close it after the case."""
    with ExitStack() as stack:

        def serve(app):
            sock = stack.enter_context(socket.socket())
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
            worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            worker.start()

            def stop():
                server.should_exit = True
                worker.join(10)
                assert not worker.is_alive()

            stack.callback(stop)
            deadline = time.monotonic() + 10
            while not server.started and worker.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
            return stack.enter_context(
                httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=45, trust_env=False)
            )

        yield serve


@pytest.mark.parametrize("verdict", ["approved", "rejected"])
def test_real_postgres_recipe_models_with_native_clients_and_captured_synthetic_http(
    tmp_path, verdict, serve_role, monkeypatch
):
    dsn = [
        os.getenv("RECIPE_MODEL_TEST_" + role + "_DSN" + ("_REJECTED" if verdict == "rejected" else ""))
        for role in ("STATE", "JOBS")
    ]
    if not all(dsn):
        pytest.skip("requires two fresh explicit loopback PostgreSQL recipe_model_*_fixture databases")
    assert dsn[0] != dsn[1]
    for name, uri, filename in zip(
        ("s03", "s04"), dsn, ("state_store_schema.sql", "job_api_schema.sql"), strict=True
    ):
        with psycopg.connect(uri) as db:
            assert (
                db.info.host == "127.0.0.1"
                and db.info.dbname.startswith("recipe_model_")
                and db.info.dbname.endswith("_fixture")
            )
            assert not db.execute(
                "SELECT EXISTS(SELECT 1 FROM pg_namespace WHERE nspname=%s)", (name,)
            ).fetchone()[0]
            db.execute("CREATE SCHEMA " + name)
            db.execute(Path(__file__).with_name(filename).read_text("utf8"))
    signed, key = adapter_for(VolumeAssetStore(tmp_path / "c05"))
    assets = ModelAssets(signed, "trace-normalize-1")

    def save(op, raw):
        return assets.save(op or sha256(raw).hexdigest(), "input", raw)[0]

    seed, opts, _ = make_fixture(save, assets.read)
    task = seed["envelope"]
    default = json.loads((CONTRACT_DIR / "ROLE_HANDOFFS.json").read_bytes())["roles"]
    role_ids = {
        "S02": "relay",
        "S04": "job-api",
        "S09": "translator",
        "S08": "normalizer",
        "S14": "isolated-s14",
        "S10": "reviewer",
        "S12": "review-gateway",
        "S13": "session-agent",
        "S15": "ministral-worker",
        "S19": "reserve-worker",
        "S20": "planner",
    }
    tokens = {r: "fixture-token-" + r for r in role_ids}
    creds = [
        {"token_sha256": sha256(tokens[r].encode()).hexdigest(), "role": r, "subject": n}
        for r, n in role_ids.items()
    ]
    pkeys = {signed.key_id: key.public_key()}
    state = state_store_service.PostgresStateStore(lambda: psycopg.connect(dsn[0]), pkeys, b"f" * 32)
    state_app = serve_role(
        state_store_service.create_app(store=state, credentials=creds, contract_dir=CONTRACT_DIR)
    )
    peers = {"state-store": state_app}
    services = {
        n: "http://" + n + ":8000"
        for n in (
            "state-store",
            "job-api",
            "artifact-store",
            "translation-runtime",
            "model-gateway",
            "opencode",
            "review-runtime",
        )
    }

    def access(role):
        def dispatch(request):
            response = peers[request.url.host].post(
                request.url.path, content=request.content, headers=dict(request.headers)
            )
            assert response.is_success, (request.url.path, response.status_code, response.json().get("code"))
            return response

        return ReceptHTTPClient(
            role=role,
            services=services,
            tokens={default[role]["service"]: tokens[role]},
            client=httpx.Client(transport=httpx.MockTransport(dispatch)),
        )

    import artifact_store_service
    from recept_asset_store import ReceptAssetStore
    from recipe_rules_asset import C05RecipeRulesAdapter
    from recipe_normalizer_runner import _reject_local_signing

    peers["artifact-store"] = serve_role(
        artifact_store_service.create_app(
            store=signed.store,
            signer=key,
            key_id=signed.key_id,
            credentials=[
                {**credential, "read_scopes": ["preparation"], "write_scopes": ["preparation"]}
                for credential in creds
                if credential["role"] != "S04"
            ],
        )
    )

    def role_assets(role):
        remote = C05RecipeRulesAdapter(
            ReceptAssetStore(access(role)),
            principal={"subject": role_ids[role]},
            signer=_reject_local_signing,
            verifier=key.public_key().verify,
            key_id=signed.key_id,
        )
        return ModelAssets(remote, task["trace_id"])

    assets = role_assets("S02")
    m14 = role_assets("S14")
    instance_id = "recipes-model-fixture"
    admission_env = {"EDITORIAL_INSTANCE_ID": instance_id,
                     "EDITORIAL_STORAGE_ADMISSION_MODE": "synthetic_test",
                     "E8_SYNTHETIC_TRANSPORT": "1"}
    monkeypatch.setattr(job_api_service, "check_storage_admission",
                        lambda operation, *, instance_id, profile, env: {
                            "allowed": True, "state": "allowed", "reason_code": "STORAGE_ADMISSION_ALLOWED",
                            "policy_id": "synthetic-recipe-policy", "policy_revision": 1,
                            "policy_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
                            "operation": operation, "profile": profile, "instance_id": instance_id,
                        })
    jobs = job_api_service.Jobs(dsn[1], access("S04"), b"j" * 32, pkeys,
                                admission_env=admission_env)
    peers["job-api"] = serve_role(job_api_service.create_app(jobs, creds))
    actual_calls = []

    def native(request):
        from max_postiz_agent.translation import MADLAD_ARTIFACT_SHA256, MADLAD_BACKEND_CONTRACT, MADLAD_MODEL

        actual_calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": MADLAD_MODEL,
                "complete": True,
                "text": {
                    "Rice": "Рис",
                    "Water": "Вода",
                    "Cook the rice in water.": (
                        "Не добавляйте воду." if verdict == "rejected" else "Сварите рис в воде."
                    ),
                    "pan": "Кастрюля",
                }[actual_calls[-1]["text"]],
                "metrics": {
                    "artifact_sha256": MADLAD_ARTIFACT_SHA256,
                    "backend_contract": MADLAD_BACKEND_CONTRACT,
                    "request_id": "native-" + str(len(actual_calls)),
                },
            },
        )

    runtime = MadladRuntime(
        journal_path=tmp_path / "s14.sqlite",
        config={"model": opts["pin"]["model_alias"], "base_url": "http://model.invalid"},
        pin=opts["pin"],
        executor=EffectExecutor(
            state_client=access("S14"), executor_role="S14", executor_identity=role_ids["S14"]
        ),
        read_asset=m14.read,
        save_native=lambda op, b: m14.save(op, "runtime", b),
        transport=httpx.MockTransport(native),
    )
    from recipe_model_http import create_model_app

    peers["translation-runtime"] = serve_role(create_model_app("S14", runtime, creds))
    from recipe_review_fixture import review_settings
    from recipe_language_review import policy_version
    from recipe_advance_worker import advance, task_hash
    from recipe_normalizer_worker import RecipeNormalizerWorker, _canonical
    from recipe_source_rights import _archive_matches, evidence_statement, review_source_rights
    from test_recipe_task_contract import active_claim
    from test_recipe_normalizer import update_recipe_revision

    recipe = task["payload"]["english"]
    source = recipe["source"]
    image = BytesIO()
    Image.new("RGB", (12, 8), (40, 100, 30)).save(image, format="PNG")
    photo_bytes = image.getvalue()
    photo_url = f"{source['url']}/images/{sha256(photo_bytes).hexdigest()}.png"
    original_bytes = assets.read(source["original"]) + f"\nOpening photo: {photo_url}\n".encode()
    source["original"] = seed_source_asset(signed.store, original_bytes)
    settings = review_settings(recipe, assets, opts)
    lt_rules, source_profile, candidate, _, _, review_pin, current_terms, template = settings
    recipe["source"]["rights_evidence"] = [candidate["text_rights"][k] for k in ("proof", "terms")]

    # S10's review remains text-only. C06 verifies the separate media item on the same archived original.
    photo_terms = seed_source_asset(signed.store, b"Fixture permission to reproduce the photo", kind="source_terms")
    photo_rights = {"subject": "photo", "decision": "verified", "scope": ["reproduce"],
                    "rights_holder": "Fixture", "attribution": "Fixture", "terms": photo_terms,
                    "license_url": candidate["text_rights"]["license_url"], "restrictions": []}
    photo_rights["proof"] = seed_source_asset(
        signed.store, evidence_statement(source["original"], source["url"], "opening-photo", photo_url,
                                        photo_rights, observed_in_original=True),
        kind="license_evidence",
    )
    photo_refs = [photo_rights["proof"], photo_terms]
    photo = seed_source_asset(signed.store, photo_bytes, media_type="image/png", kind="photo",
                              rights_evidence=photo_refs)
    photo_candidate = {**candidate, "media": [{"media_id": "opening-photo", "kind": "photo",
                                               "url": photo_url, "observed_in_original": True,
                                               "rights": photo_rights}]}
    source_grant = source_profile["sources"][0]["rights"]
    media_profile = {**source_profile, "sources": [{**source_profile["sources"][0], "rights": {
        **source_grant, "allowed_uses": [*source_grant["allowed_uses"], "image"],
        "evidence_hashes": [*source_grant["evidence_hashes"], photo_rights["proof"]["sha256"]],
    }}]}
    media_terms = {**current_terms, "opening-photo": photo_terms["sha256"]}
    archived = assets.adapter.store
    assert _archive_matches(archived, photo) is True
    photo_head = archived.head({}, {"asset": photo})
    assert photo_head["media_type"] == "image/png"
    assert photo_head["metadata"]["rights_evidence"] == photo_refs
    assert assets.read(photo) == photo_bytes
    assert assets.read(photo_candidate["original"]) == original_bytes
    assert photo_url.encode() in original_bytes
    rights = review_source_rights(media_profile, photo_candidate, media_terms, archived)
    assert rights["publishable"] is False
    assert {item: evidence["decision"] for item, evidence in rights["items"].items()} == {
        "text": "evidence_checked", "opening-photo": "evidence_checked",
    }
    changed = review_source_rights(
        media_profile, photo_candidate, {**media_terms, "opening-photo": "1" * 64}, archived,
    )
    assert changed["items"]["text"]["decision"] == "evidence_checked"
    assert changed["items"]["opening-photo"]["decision"] == "terms_unconfirmed"
    base_budget = {k: v for k, v in opts["budget"].items() if k != "deadline_at"}
    policy = {
        "scope": "synthetic-recipes-prepare",
        "stages": ["translate", "review"],
        "source_ids": [recipe["source"]["source_id"]],
        "translate": {
            "timeout_seconds": 600,
            "budget": base_budget,
            "pin": opts["pin"],
            "format": opts["expected_format"],
            "profile": task["payload"]["profile"],
            "executor": role_ids["S14"],
        },
        "review": {
            "timeout_seconds": 600,
            "budget": {**base_budget, "max_input_bytes": 200000, "max_raw_bytes": 200000},
            "pin": review_pin,
            "prompt": template,
            "language": policy_version(lt_rules),
            "actors": {r: role_ids[r] for r in ("S10", "S13", "S15")},
        },
    }
    policy["source_grants"] = {
        recipe["source"]["source_id"]: {
            **source_profile["sources"][0]["rights"],
            "license_url": candidate["text_rights"]["license_url"],
            "license_terms_sha256": candidate["text_rights"]["terms"]["sha256"],
        }
    }
    definition = assets.save("test-policy", "definition", _canonical(policy))[0]
    state.model_policies = {_sha(policy): policy}
    task = active_claim()["envelope"]
    task["payload"]["original"] = recipe
    task["payload"]["original_asset"] = recipe["source"]["original"]
    update_recipe_revision(task["payload"])
    task["input_hash"] = task_hash(task)
    policy_record = {
        "policy_id": task["policy_version"],
        "policy_hash": _sha(policy),
        "state": "enabled",
        "definition": definition,
    }
    workflow = {
        "stage": "normalize",
        "state": "ready",
        "snapshot_hash": "1" * 64,
        "policy_hash": _sha(policy),
        "evidence": [],
        "blockers": [],
    }
    event = {
        "resource": {"kind": "recipe", "id": recipe["recipe_id"]},
        "envelope": task,
        "event_id": "fixture-model-queue",
        "idempotency_key": "fixture-model-job",
        "priority": 5,
        "available_at": "2026-01-01T00:00:00Z",
    }
    with psycopg.connect(dsn[0]) as db:
        for kind, id_, record, rev in (
            ("recipe", recipe["recipe_id"], recipe, recipe["revision"]),
            ("workflow", task["workflow_id"], workflow, 1),
            ("policy", task["policy_version"], policy_record, 1),
        ):
            vals = (kind, id_, rev, _sha(record), Jsonb(record))
            db.execute(
                "INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record) VALUES(%s,%s,%s,%s,%s)",
                vals,
            )
            db.execute(
                "INSERT INTO s03.resource_revision(kind,resource_id,revision,record_hash,record,command_id,audit_id) "
                "VALUES(%s,%s,%s,%s,%s,'fixture','fixture')",
                vals,
            )
        db.execute(
            "INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,available_at,priority) "
            "VALUES(%s,%s,'recipe',%s,%s,%s,5)",
            (
                event["event_id"],
                event["idempotency_key"],
                recipe["recipe_id"],
                Jsonb(task),
                event["available_at"],
            ),
        )
    relay, client = access("S02"), access("S09")
    relay.post("jobs.submit", event)
    relay.post(
        "state.ack_outbox",
        {
            **{k: event[k] for k in ("event_id", "idempotency_key")},
            "job_id": task["job_id"],
            "input_hash": task["input_hash"],
        },
    )
    s08 = access("S08")
    norm_claim = s08.post(
        "jobs.claim", {"request_id": "normalize-claim", "task_types": ["normalize"], "lease_seconds": 300}
    )
    assert "storage_admission" not in norm_claim
    with psycopg.connect(dsn[1]) as db:
        stored_admission, = db.execute(
            "SELECT admission_receipt FROM s04.claim_request WHERE request_id=%s", ("normalize-claim",),
        ).fetchone()
    assert stored_admission["operation"] == "new_preparation"
    assert stored_admission["profile"] == "recipes"
    norm = RecipeNormalizerWorker(
        state_jobs_client=s08, rules_adapter=role_assets("S08").adapter, worker_id=role_ids["S08"]
    ).execute_active_claim(norm_claim)
    assert norm["completion"]["state"] == "final"

    from recipe_prepare_relay import PreparationRelay

    bridge = PreparationRelay(
        relay, tmp_path / "relay.sqlite", policy_id=task["policy_version"], policy_hash=_sha(policy)
    )

    def next_event(receipt):
        (ev_id,) = receipt["outbox_event_ids"]
        origin = relay.post("state.inspect_outbox", {"event_id": ev_id})["entry"]["job"]
        env = origin["envelope"]
        assert bridge.scan() == 1 and bridge.scan() == 0
        advance_claim = relay.post(
            "jobs.claim",
            {
                "request_id": "claim-" + env["job_id"],
                "task_types": ["advance-workflow"],
                "lease_seconds": 300,
            },
        )
        prior_policies = state.model_policies
        try:
            state.model_policies = {}
            with pytest.raises(AssertionError, match="ADVANCE_POLICY_UNAVAILABLE"):
                advance(advance_claim, client=relay, assets=assets, worker=role_ids["S02"])
        finally:
            state.model_policies = prior_policies
        event = advance(advance_claim, client=relay, assets=assets, worker=role_ids["S02"])
        assert advance(advance_claim, client=relay, assets=assets, worker=role_ids["S02"]) == event
        return event

    event = next_event(norm["commit"])
    task = event["envelope"]
    assert bridge.scan() == 1 and bridge.scan() == 0
    opts["budget"] = {**base_budget, "deadline_at": task["payload"]["deadline_at"]}
    claim = client.post(
        "jobs.claim", {"request_id": "fixture-model-claim", "task_types": ["translate"], "lease_seconds": 300}
    )
    # Drop the response after C03 commits, before C04 can update its cached grant.
    from recept_http import ReceptOutcomeUnknown

    renewal = {"proof": claim["proof"], "lease_seconds": 300, "renewal_id": "fixture-model-lease"}
    original_post = jobs.client.post

    def lose_ack(op, payload):
        response = original_post(op, payload)
        if op == "state.renew_claim":
            raise ReceptOutcomeUnknown(op)
        return response

    jobs.client.post = lose_ack
    try:
        with pytest.raises(AssertionError, match="DEPENDENCY_UNAVAILABLE"):
            client.post("jobs.heartbeat", renewal)
    finally:
        jobs.client.post = original_post
    renewed = client.post("jobs.heartbeat", renewal)
    assert renewed == client.post("jobs.heartbeat", renewal)
    assert (
        renewed["revision"] == claim["proof"]["expected_revision"]
        and renewed["grant"]["resource_fence"] == claim["grant"]["resource_fence"]
    )
    with psycopg.connect(dsn[0]) as db:
        assert db.execute(
            "SELECT count(*) FROM s03.claim_renewal WHERE renewal_id=%s", (renewal["renewal_id"],)
        ).fetchone() == (1,)
    with pytest.raises(AssertionError, match="STALE_CLAIM"):
        access("S10").post("jobs.heartbeat", renewal)
    opts.update(worker=role_ids["S09"], save_raw=lambda op, b: assets.save(op, "translated-raw", b)[0])

    from recipe_prepare_runner import PreparationWorker

    def worker(role):
        return PreparationWorker(
            access(role),
            role_assets(role).adapter,
            identity=role_ids[role],
            role=role,
            policy=policy,
            policy_id=task["policy_version"],
            root=tmp_path,
            evidence=tmp_path,
        )

    translator = worker("S09")

    def run():
        return translator.invoke(claim)

    first = run()
    assert first["completion"]["state"] == "final" and first["result"]["complete"]
    assert len(actual_calls) == len(task["effect_plan"])
    with pytest.raises(AssertionError, match="STALE_CLAIM"):
        client.post("jobs.heartbeat", renewal)
    repeated = run()
    assert repeated["completion"]["state"] == "reconciled" and repeated["result"] == first["result"]
    assert len(actual_calls) == len(task["effect_plan"])

    from recipe_review_fixture import exercise_review

    exercise_review(
        tmp_path,
        dsn,
        peers,
        access,
        role_ids,
        task,
        assets,
        first["result"],
        opts,
        verdict,
        next_event(first["commit"]),
        settings,
        creds,
        serve_role,
        bridge,
        policy,
        role_assets,
    )
    assert bridge.scan() == 0

    # Read the planner inputs from the committed S10 result, after the independent replay above.
    from recipe_translator_worker import exact_revision, validated

    with psycopg.connect(dsn[0]) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        ((review_workflow, review_workflow_hash),) = db.execute(
            "SELECT r.record,r.record_hash FROM s03.resource_revision r "
            "JOIN s03.command_receipt c USING(command_id) WHERE r.kind='workflow' AND r.resource_id=%s "
            "AND r.record->>'stage'='review' AND c.principal_role='S10'",
            (task["workflow_id"],),
        ).fetchall()
        assert _sha(review_workflow) == review_workflow_hash
        assert review_workflow["state"] == ("succeeded" if verdict == "approved" else "rejected")
        (review_output_ref,) = review_workflow["evidence"]
        assert review_output_ref["sha256"] == review_workflow["snapshot_hash"]
        output_raw = assets.read(review_output_ref)
        assert sha256(output_raw).hexdigest() == review_output_ref["sha256"]
        review_output = json.loads(output_raw)
        validated("PrepReviewOutput", review_output)
        assert review_output["verdict"] == verdict

        translation_output = first["result"]
        reviewed_recipe = translation_output["candidate"]
        reviewed_revision = exact_revision(reviewed_recipe)
        assert reviewed_revision == review_output["russian_revision"] == translation_output["candidate_revision"]
        assert reviewed_recipe["language"] == "ru"
        assert reviewed_recipe["source"]["original"] == candidate["original"] == photo_candidate["original"]
        assert reviewed_recipe["media"] == candidate["media"] == []
        assert db.execute(
            "SELECT record,record_hash,revision FROM s03.resource_head WHERE kind='recipe' AND resource_id=%s",
            (reviewed_revision["recipe_id"],),
        ).fetchone() == (reviewed_recipe, reviewed_revision["sha256"], reviewed_revision["revision"])

        report_ref = review_output["report"]
        report_raw = assets.read(report_ref)
        assert sha256(report_raw).hexdigest() == report_ref["sha256"]
        report = json.loads(report_raw)
        assert report_raw == _canonical(report)
        assert report["contract"] == "recipe-review-result-v1"
        assert report["target"] == reviewed_revision and report["verdict"] == verdict

        conversion_ref = translation_output["conversion_map"]
        conversion_raw = _canonical(norm["result"]["conversion_map"]) + b"\n"
        assert conversion_ref == task["payload"]["conversion_map"]
        rules_ref = norm["result"]["conversion_evidence"]
        assert rules_ref != conversion_ref
        assert sha256(assets.read(rules_ref)).hexdigest() == rules_ref["sha256"]
        assert assets.read(conversion_ref) == conversion_raw
        assert sha256(conversion_raw).hexdigest() == conversion_ref["sha256"]

        if verdict == "approved":
            assert review_output["language"]["status"] == "pass"
            assert all(gate["status"] == "pass" for gate in review_output["hard_gates"])
            from recipe_planning import ready_record

            planning_policy = {"policy_id": "fixture", "version": "1", "sha256": _sha(policy)}
            targets = [{"platform": name, "target_id": "synthetic-" + name}
                       for name in ("max", "telegram")]
            snapshot_evidence = {
                "scope": "synthetic-planner-readback",
                "recipe_revision": reviewed_revision,
                "original": photo_candidate["original"],
                "policy": planning_policy,
                "ready_for": targets,
                "review_output": review_output_ref,
                "review_report": report_ref,
                "rights_evidence": recipe["source"]["rights_evidence"],
                "opening_photo": photo,
                "media_evidence": photo_refs,
                "conversion_evidence": conversion_ref,
            }
            sealed_bytes = _canonical(snapshot_evidence)
            sealed = assets.save("approved-planner-snapshot", "snapshot", sealed_bytes)[0]
            assert assets.read(sealed) == sealed_bytes
            now = datetime.now(timezone.utc).replace(microsecond=0)
            ready_input = {
                **{k: v for k, v in snapshot_evidence.items() if k not in ("scope", "original", "review_output")},
                "sealed_snapshot": sealed,
                "cuisine": "fixture",
                "category": "fixture",
                "not_before": (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                "expires_at": (now + timedelta(days=3)).isoformat().replace("+00:00", "Z"),
            }
            validated("PrepReadySnapshot", ready_input)
            ready = ready_record(ready_input)
            assert ready["recipe_revision"] == report["target"]["revision"]
            assert ready["snapshot_hash"] == sealed["sha256"]
            assert ready["evidence"] == [
                sealed, *ready_input["rights_evidence"], conversion_ref, report_ref, photo, *photo_refs,
            ]
            pins = assets.pins(ready_input, "approved-planner-evidence")
            assert [pin["pin"]["asset"] for pin in pins if pin["pin"]["asset"] == photo] == [photo]
            assert {pin["pin"]["reference_id"] for pin in pins} == {"approved-planner-evidence"}
        else:
            assert review_workflow["blockers"]
            assert db.execute(
                "SELECT count(*) FROM s03.resource_head WHERE kind IN ('reserve','slot')"
            ).fetchone() == (0,)
    if verdict == "approved":
        expectation = exercise_approved_planner(
            dsn[0], access, role_ids, tmp_path / "planning.sqlite", ready_input, ready, assets, snapshot_evidence,
        )
        export_native_schedule_expectation(expectation)
