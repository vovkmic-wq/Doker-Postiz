"""Opt-in native S09 replay against two empty, isolated PostgreSQL fixture databases."""

import json
import os
from hashlib import sha256
from pathlib import Path

import httpx
import psycopg
from psycopg.types.json import Jsonb
import pytest
from fastapi.testclient import TestClient

from artifact_store import VolumeAssetStore
from effect_executor import EffectExecutor
import job_api_service
from recipe_madlad_runtime import MadladRuntime
from recipe_model_worker import ModelAssets, execute_claim
from recipe_normalizer_worker import _sha
from recipe_translator_worker import translate_claim
from recept_http import CONTRACT_DIR, ReceptHTTPClient
import state_store_service
from test_recipe_rules_asset import adapter_for
from test_recipe_translator_worker import make_fixture


@pytest.mark.parametrize("verdict", ["approved", "rejected"])
def test_real_postgres_recipe_models_with_native_clients_and_captured_synthetic_http(tmp_path, verdict):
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
    state_app = TestClient(
        state_store_service.create_app(store=state, credentials=creds, contract_dir=CONTRACT_DIR)
    )
    peers = {"state-store": state_app}
    services = {
        n: "http://" + n + ":8000" for n in ("state-store", "job-api", "translation-runtime", "model-gateway")
    }

    def access(role):
        def dispatch(request):
            if request.url.host == "model-gateway":
                assert role == "S10"
                routine = (
                    peers["gateway"].status
                    if request.url.path.endswith("/status")
                    else peers["gateway"].infer
                )
                return httpx.Response(200, json=routine(json.loads(request.content)))
            if request.url.host == "translation-runtime":
                assert role == "S09"
                routine = runtime.status if request.url.path.endswith("/status") else runtime.infer
                return httpx.Response(200, json=routine(json.loads(request.content)))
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

    jobs = job_api_service.Jobs(dsn[1], access("S04"), b"j" * 32, pkeys)
    peers["job-api"] = TestClient(job_api_service.create_app(jobs, creds))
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
        read_asset=assets.read,
        save_native=lambda op, b: assets.save(op, "runtime", b),
        transport=httpx.MockTransport(native),
    )
    recipe = task["payload"]["normalized_english"]
    workflow = {
        "stage": "translate",
        "state": "ready",
        "snapshot_hash": "1" * 64,
        "policy_hash": "2" * 64,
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
    claim = client.post(
        "jobs.claim", {"request_id": "fixture-model-claim", "task_types": ["translate"], "lease_seconds": 300}
    )
    opts.update(worker=role_ids["S09"], save_raw=lambda op, b: assets.save(op, "translated-raw", b)[0])

    def run():
        return execute_claim(
            claim,
            client=client,
            assets=assets,
            role="S09",
            worker=role_ids["S09"],
            invoke=lambda: translate_claim(claim, client=client, **opts),
        )

    first = run()
    assert first["completion"]["state"] == "final" and first["result"]["complete"]
    assert len(actual_calls) == len(task["effect_plan"])
    repeated = run()
    assert repeated["completion"]["state"] == "reconciled" and repeated["result"] == first["result"]
    assert len(actual_calls) == len(task["effect_plan"])

    from recipe_review_fixture import exercise_review

    exercise_review(tmp_path, dsn, peers, access, role_ids, task, assets, first["result"], opts, verdict)
