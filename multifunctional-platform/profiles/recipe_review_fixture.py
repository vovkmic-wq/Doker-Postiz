"""Private role-separated native protocol fixtures for the PostgreSQL recipe review test."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import sys

import httpx
import psycopg
from psycopg.types.json import Jsonb
import pytest

from effect_executor import EffectExecutor
from recipe_language_review import language_input, policy_version, sealed_language
from recipe_model_worker import execute_claim
from recipe_native_review import ReviewProvider
from recipe_normalizer_worker import _canonical, _sha
from recipe_review_evidence import REVIEW_MODEL, REVIEW_WEIGHTS
from recipe_review_policy import FORMAT, RUBRIC, GATES
from recipe_review_gateway import ReviewGateway, run_opencode
from recipe_reviewer_worker import STEPS, gateway_input, review_claim, review_step_hash
from recipe_source_rights import evidence_statement


def exercise_review(tmp_path, dsn, peers, access, roles, parent, assets, translated, options, verdict):
    base = Path(__file__).resolve().parents[1]

    def save(key, raw):
        return assets.save(key, "review-fixture", raw)[0]

    english = parent["payload"]["english"]
    source = english["source"]
    policy = {"version": "fixture-lt-v1", "advisory_rule_ids": ["FIXTURE_STYLE"]}
    terms = save("fixture-terms", b"Fixture permission to translate")
    rights = {
        "subject": "text",
        "decision": "verified",
        "scope": ["reproduce", "translate"],
        "rights_holder": "Fixture",
        "attribution": "Fixture",
        "terms": terms,
        "license_url": "https://example.test/terms",
        "restrictions": [],
    }
    rights["proof"] = save(
        "fixture-proof", evidence_statement(source["original"], source["url"], "text", source["url"], rights)
    )
    profile = json.loads((base / "profiles/examples/recipes.json").read_bytes())
    profile["sources"] = [
        {
            "source_id": source["source_id"],
            "kind": "rss",
            "enabled": False,
            "url": "https://example.test/rss",
            "rights": {
                "status": "verified",
                "basis": "fixture",
                "evidence_hashes": [rights["proof"]["sha256"]],
                "allowed_uses": ["full_translation"],
            },
            "collector": {"max_items_per_run": 10, "language_hint": "en", "full_text": True},
        }
    ]
    candidate = {
        "recipe": english,
        "canonical_url": source["url"],
        "source_url": source["url"],
        "author": "Fixture",
        "fetched_at": source["fetched_at"],
        "original": source["original"],
        "media": [],
        "text_rights": rights,
        "extraction": source["original"],
        **{k: "0" * 64 for k in ("source_identity_hash", "content_hash", "recipe_dedup_hash")},
    }
    template = save("fixture-template", (base / "prompts/RECIPE_TRANSLATION_REVIEW.txt").read_bytes())
    fmt = FORMAT
    native_profile = {"model": "qwen25-coder-7b", "parameters": {}, "prefix_messages": []}
    pin = {
        **options["pin"],
        "role": "review",
        "model_alias": REVIEW_MODEL,
        "weights_sha256": REVIEW_WEIGHTS,
        "backend_contract": "llama-b12649",
        "native_profile": {"version": "fixture-provider", "sha256": _sha(native_profile)},
    }
    exact_terms = {"text": terms["sha256"]}
    ctx = {
        "english": english,
        "english_revision": translated["english_revision"],
        "russian": translated["candidate"],
        "russian_revision": translated["candidate_revision"],
        "original": source["original"],
        "conversion_map": translated["conversion_map"],
        "field_mapping": translated["field_mapping"],
        "rights_evidence": [rights["proof"], terms],
        "media_evidence": [],
        "translation_execution": translated["executions"],
    }
    payload = {
        "context": ctx,
        "review_prompt": template,
        "review_profile": pin,
        "budget": {**options["budget"], "max_input_bytes": 200000, "max_raw_bytes": 200000},
        "rubric": RUBRIC,
        "language_tool_profile": policy_version(policy),
        "hard_gates_profile": GATES,
    }
    task = {
        **parent,
        "job_id": "review-job-fixture",
        "operation_id": "parent-review-fixture",
        "workflow_id": "workflow-review-fixture",
        "task_type": "review",
        "payload": payload,
        "effect_plan": [],
    }
    request = gateway_input(task, template, assets, fmt)
    entries = [(s, r) for s, r, _ in STEPS] + [("language_check", "S10")]
    for i, (step, role) in enumerate(entries):
        e = {
            "kind": "inference",
            "step": step,
            "effect_id": "effect-review-" + str(i),
            "operation_id": "op-review-" + str(i),
            "step_index": i,
            "executor_role": role,
            "executor_identity": roles[role],
        }
        if step == "language_check":
            input_ref, _ = assets.save(
                e["operation_id"], "lt-input", _canonical(language_input(ctx["russian"]))
            )
            e["input_hash"] = _sha(sealed_language(e, task, input_ref))
        else:
            e["input_hash"] = review_step_hash(request, e)
        task["effect_plan"].append(e)
    task["input_hash"] = _sha(
        {
            k: task[k]
            for k in (
                "contract_version",
                "task_type",
                "policy_version",
                "payload",
                "recipe_id",
                "workflow_id",
                "effect_plan",
            )
        }
    )
    event = {
        "event_id": "review-event",
        "idempotency_key": "review-idem",
        "resource": {"kind": "recipe", "id": task["recipe_id"]},
        "envelope": task,
        "available_at": "2026-01-01T00:00:00Z",
        "priority": 5,
    }
    with psycopg.connect(dsn[0]) as db:
        workflow = {
            "stage": "review",
            "state": "ready",
            "snapshot_hash": "1" * 64,
            "policy_hash": "2" * 64,
            "evidence": [],
            "blockers": [],
        }
        db.execute(
            "INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record) VALUES('workflow',%s,1,%s,%s)",
            (task["workflow_id"], _sha(workflow), Jsonb(workflow)),
        )
        db.execute(
            "INSERT INTO s03.resource_revision(kind,resource_id,revision,record_hash,record,command_id,audit_id) "
            "VALUES('workflow',%s,1,%s,%s,'review-fixture','review-fixture')",
            (task["workflow_id"], _sha(workflow), Jsonb(workflow)),
        )
        db.execute(
            "INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,available_at,priority) "
            "VALUES(%s,%s,'recipe',%s,%s,%s,5)",
            (
                event["event_id"],
                event["idempotency_key"],
                task["recipe_id"],
                Jsonb(task),
                event["available_at"],
            ),
        )

    def gate(role):
        return EffectExecutor(state_client=access(role), executor_role=role, executor_identity=roles[role])

    calls = []
    issues = (
        []
        if verdict == "approved"
        else [
            {
                "field": "/steps/step-1/text",
                "axis": "negation",
                "severity": "block",
                "code": "NEGATION_CHANGED",
                "message": "Original says cook the rice in water; translation prohibits water.",
            }
        ]
    )
    decision = _canonical({"verified": not issues, "issues": issues}).decode()

    def llama(http):
        calls.append("llama")
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-fixture",
                "model": "qwen25-coder-7b",
                "choices": [{"message": {"role": "assistant", "content": decision}, "finish_reason": "stop"}],
            },
        )

    private = tmp_path / "opencode"
    private.mkdir()
    (private / "access.json").write_text(
        '{"base_url":"http://127.0.0.1:4108","password":"synthetic"}', encoding="utf8"
    )
    settings = SimpleNamespace(
        root=private,
        app={
            "opencode": {
                "adapter_mode": "live",
                "base_url_env": "RECIPE_TEST_BASE",
                "auth_secret_env": "RECIPE_TEST_PASSWORD",
                "model_id_env": "RECIPE_TEST_MODEL",
                "local_access_path": "access.json",
                "task_timeout_seconds": 45,
                "runtime_dir": "runtime",
                "generate_transport": "session",
                "required_version": "2.0.17",
            }
        },
    )

    def session(req):
        prompt = assets.read(req["exact_prompt"]).decode()
        provider = ReviewProvider(
            request=req,
            executor=gate("S15"),
            assets=assets,
            native_pin=pin,
            prompt=prompt,
            provider_profile=native_profile,
            native_transport=httpx.MockTransport(llama),
        )

        def opencode(http):
            path = http.url.path
            if path == "/api/info":
                return httpx.Response(200, json={"version": "2.0.17"})
            if path == "/api/session":
                calls.append("session")
                return httpx.Response(200, json={"data": {"id": "sesFixture"}})
            if path == "/api/session/sesFixture/generate":
                calls.append("submit")
                body = {
                    "model": native_profile["model"],
                    "messages": [{"role": "user", "content": json.loads(http.content)["prompt"]}],
                    "stream": False,
                    "max_tokens": payload["budget"]["max_output_tokens"],
                }
                result = json.loads(provider.complete(_canonical(body)))
                return httpx.Response(
                    200, json={"data": {"text": result["choices"][0]["message"]["content"]}}
                )
            return httpx.Response(200, json={})

        return run_opencode(
            req,
            settings=settings,
            executor=gate("S13"),
            assets=assets,
            local_transport=httpx.MockTransport(opencode),
        )

    peers["gateway"] = ReviewGateway(
        journal_path=tmp_path / "gateway.sqlite", client=access("S12"), assets=assets, invoke_session=session
    )

    class RightStore:
        def head(self, _, request):
            return assets.adapter.store.head(assets.adapter.principal, request)

        def read_chunk(self, _, request):
            return assets.adapter.store.read_chunk(assets.adapter.principal, request)

    def lt(http):
        calls.append("lt")
        return httpx.Response(
            200,
            json={
                "matches": [
                    {
                        "rule": {"id": "FIXTURE_STYLE", "category": {"id": "STYLE"}},
                        "offset": 0,
                        "length": 3,
                        "message": "Synthetic advice.",
                        "replacements": [],
                    }
                ]
            },
        )

    c, relay = access("S10"), access("S02")
    relay.post("jobs.submit", event)
    relay.post(
        "state.ack_outbox",
        {
            **{k: event[k] for k in ("event_id", "idempotency_key")},
            "job_id": task["job_id"],
            "input_hash": task["input_hash"],
        },
    )
    claim = c.post(
        "jobs.claim", {"request_id": "review-fixture-claim", "task_types": ["review"], "lease_seconds": 300}
    )

    def run():
        return execute_claim(
            claim,
            client=c,
            assets=assets,
            role="S10",
            worker=roles["S10"],
            invoke=lambda: review_claim(
                claim,
                client=c,
                worker=roles["S10"],
                assets=assets,
                executor=gate("S10"),
                expected_format=fmt,
                language_policy=policy,
                language_url="http://lt.invalid/v2/check",
                normalized=parent["payload"]["normalized_english"],
                profile=profile,
                candidate=candidate,
                current_terms=exact_terms,
                store=RightStore(),
                transport=httpx.MockTransport(lt),
            ),
        )

    first = run()
    assert first["completion"]["state"] == "final" and first["result"]["verdict"] == verdict
    assert first["result"]["findings"] == issues
    assert first["result"]["language"]["findings"][0]["rule_id"] == "FIXTURE_STYLE"
    assert calls == ["session", "submit", "llama", "lt"]
    assert run()["completion"]["state"] == "reconciled"
    assert calls == ["session", "submit", "llama", "lt"]
    sys.path.insert(0, str(base / "deployment/e8"))
    from soak_recipe_review import verify_committed_review

    args = (parent["payload"]["normalized_english"], first["result"], profile, candidate, exact_terms)
    with psycopg.connect(dsn[0]) as db:
        verify_committed_review(db, assets.read, RightStore(), task["workflow_id"], translated, *args)
        altered = deepcopy(first["result"])
        altered["language"]["findings"] = [{"rule_id": "forged"}]
        with pytest.raises(ValueError, match="REPLAY_MISMATCH"):
            verify_committed_review(
                db, assets.read, RightStore(), task["workflow_id"], translated, args[0], altered, *args[2:]
            )
