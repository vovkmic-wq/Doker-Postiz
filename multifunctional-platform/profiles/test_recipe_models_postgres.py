"""Opt-in native S09 replay against two empty, isolated PostgreSQL fixture databases."""

import json
import os
from hashlib import sha256
from pathlib import Path

import httpx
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
from test_recipe_rules_asset import adapter_for
from test_recipe_translator_worker import make_fixture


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
    from test_recipe_task_contract import active_claim
    from test_recipe_normalizer import update_recipe_revision

    recipe = task["payload"]["english"]
    settings = review_settings(recipe, assets, opts)
    lt_rules, source_profile, candidate, _, _, review_pin, _, template = settings
    recipe["source"]["rights_evidence"] = [candidate["text_rights"][k] for k in ("proof", "terms")]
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
