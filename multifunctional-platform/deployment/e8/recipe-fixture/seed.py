"""Seed one synthetic recipe and its preparation policy; all model effects start in real workers."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb
from cryptography.hazmat.primitives import serialization

from max_postiz_agent.translation import (
    MADLAD_ARTIFACT_SHA256,
    MADLAD_BACKEND_CONTRACT,
    MADLAD_MODEL,
)
from normalizer_container_smoke import portion_request
from recipe_advance_worker import task_hash
from recipe_language_review import policy_version
from recipe_model_worker import ModelAssets
from recipe_normalizer_runner import _reject_local_signing
from recipe_openai_wire import SSE, TEMPLATE_SHA256
from recipe_normalizer_worker import _canonical, _sha
from recipe_review_evidence import REVIEW_MODEL, REVIEW_WEIGHTS
from recipe_rules_asset import C05RecipeRulesAdapter
from recipe_source_rights import evidence_statement
from recipe_translator_worker import exact_revision, validated
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient


DIR = Path("/staging")
SECRETS = Path("/run/recipe")
ARTIFACTS = Path("/inputs")


SOURCE_TEXT = {
    "rice-v2": b"Rice. Serves two. Ingredients: 100 g rice, 200 ml water. Cook the rice.",
    "baked-apples-v4": b"Baked apples. Serves two. Ingredients: 250 g apples and 2 g cinnamon. Slice the apples, sprinkle with cinnamon and bake until soft.",
    "cucumber-v3": b"Cucumber salad. Serves two. Ingredients: 150 g cucumber and 1 g salt. Slice the cucumber and add the salt.",
}


def portion_input(original, case, suffix):
    data = portion_request(original)
    recipe = data["original"]
    recipe["recipe_id"] = "recipe-vm113-synthetic-" + suffix
    if case == "cucumber-v3":
        recipe["title"] = "Cucumber salad"
        recipe["category"] = "salad"
        recipe["ingredients"] = [
            {
                "ingredient_id": "cucumber",
                "name": "cucumber",
                "amount": {"quantity": "150", "unit": "g", "lexeme": "150 g"},
            },
            {
                "ingredient_id": "salt",
                "name": "salt",
                "amount": {"quantity": "1", "unit": "g", "lexeme": "1 g"},
            },
        ]
        recipe["steps"] = [
            {"step_id": "slice", "position": 1, "text": "Slice the cucumber and add the salt."}
        ]
        recipe["source"].update(
            source_id="cucumber-fixture", url="https://example.invalid/recipes/cucumber-salad"
        )
    elif case == "baked-apples-v4":
        recipe.update(
            title="Baked apples",
            category="dessert",
            ingredients=[
                {
                    "ingredient_id": name,
                    "name": name,
                    "amount": {"quantity": grams, "unit": "g", "lexeme": grams + " g"},
                }
                for name, grams in (("apples", "250"), ("cinnamon", "2"))
            ],
            steps=[{
                "step_id": "bake",
                "position": 1,
                "text": "Slice the apples, sprinkle with cinnamon and bake until soft.",
            }],
        )
        recipe["source"].update(
            source_id="baked-apples-fixture", url="https://example.invalid/recipes/baked-apples"
        )
    return data


def seed(case):
    suffix = {"rice-v2": "2", "cucumber-v3": "3", "baked-apples-v4": "4"}[case]
    policy_id = "vm113-recipe-preparation-" + suffix
    trace_id = "trace-vm113-recipe-" + suffix
    client = ReceptHTTPClient(
        role="S02",
        services={"artifact-store": "http://artifact-store:8000"},
        tokens={"orchestrator": (SECRETS / "token").read_text().strip()},
    )
    public = serialization.load_pem_public_key((SECRETS / "public.pem").read_bytes())
    adapter = C05RecipeRulesAdapter(
        ReceptAssetStore(client),
        principal={"subject": "recipe-s02"},
        signer=_reject_local_signing,
        verifier=public.verify,
        key_id="recipe-test-key",
    )
    assets = ModelAssets(adapter, trace_id)

    def save(kind, data):
        return assets.save("recipe-seed-" + suffix, kind, data)[0]

    original = save("original", SOURCE_TEXT[case])
    data = portion_input(original, case, suffix)
    recipe = data["original"]
    source = recipe["source"]
    terms = save(
        "license",
        b"The author of this synthetic fixture permits translation and internal reproduction for this isolated test.",
    )
    rights = {
        "subject": "text",
        "decision": "verified",
        "scope": ["reproduce", "translate"],
        "rights_holder": "VM113 fixture",
        "attribution": "VM113 fixture",
        "terms": terms,
        "license_url": "https://example.invalid/terms",
        "restrictions": [],
    }
    rights["proof"] = save(
        "proof", evidence_statement(original, source["url"], "text", source["url"], rights)
    )
    source["rights_evidence"] = [rights["proof"], terms]
    grant = {
        "status": "verified",
        "basis": "Synthetic fixture owner's permission",
        "evidence_hashes": [rights["proof"]["sha256"]],
        "allowed_uses": ["full_translation"],
    }
    profile = json.loads((ARTIFACTS / "recipes.json").read_bytes())
    profile["sources"] = [
        {
            "source_id": source["source_id"],
            "kind": "rss",
            "enabled": False,
            "url": "https://example.invalid/rss",
            "rights": grant,
            "collector": {"max_items_per_run": 1, "language_hint": "en", "full_text": True},
        }
    ]
    candidate = {
        "recipe": recipe,
        "canonical_url": source["url"],
        "source_url": source["url"],
        "author": "VM113 fixture",
        "fetched_at": source["fetched_at"],
        "original": original,
        "media": [],
        "text_rights": rights,
        "extraction": original,
        "source_identity_hash": _sha([source["source_id"], source["url"]]),
        "content_hash": original["sha256"],
        "recipe_dedup_hash": _sha([recipe["ingredients"], recipe["steps"]]),
    }
    validated("PrepCollectedCandidate", candidate)
    language = {"version": "recipe-vm113-lt6.6-strict-v1", "advisory_rule_ids": []}
    dossier = {
        "profile": profile,
        "candidate": candidate,
        "current_terms": {"text": terms["sha256"]},
        "language_policy": language,
    }
    prompt = save(
        "madlad-prompt",
        b"Translate the exact English segment into Russian with the pinned MADLAD worker.",
    )
    prompt_version = {"version": "recipe-en-ru-v1", "sha256": prompt["sha256"]}
    route = {
        "version": "recipe-s14-v1",
        "sha256": _sha(["translation-runtime", MADLAD_MODEL, MADLAD_BACKEND_CONTRACT]),
    }
    pin = {
        "role": "translation",
        "route_profile": route,
        "model_alias": MADLAD_MODEL,
        "native_profile": route,
        "model_manifest_sha256": _sha(MADLAD_ARTIFACT_SHA256),
        "backend_contract": MADLAD_BACKEND_CONTRACT,
        "backend_sha256": MADLAD_ARTIFACT_SHA256["worker"],
        **{
            field: MADLAD_ARTIFACT_SHA256[key]
            for field, key in (
                ("weights_sha256", "model"),
                ("worker_sha256", "worker"),
                ("tokenizer_sha256", "tokenizer"),
                ("config_sha256", "config"),
            )
        },
    }
    template = (ARTIFACTS / "prefix-template.txt").read_bytes()
    if sha256(template).hexdigest() != TEMPLATE_SHA256:
        raise ValueError("RECIPE_SEED_OPENCODE_PREFIX_MISMATCH")
    native = {
        "model": "qwen25-coder-7b",
        "parameters": {"seed": 17, "temperature": 0, "top_p": 0.95, "top_k": 40},
        "wire": SSE,
        "system_template": template.decode("utf8"),
        "session_actor": "recipe-s13",
        "options": {"store": False, "stream_options": {"include_usage": True}},
    }
    weights = json.loads((ARTIFACTS / "models.lock.json").read_bytes())["artifacts"][
        "ministral3-8b-abliterated-k2200"
    ]
    record = json.loads((ARTIFACTS / "runtime.lock.json").read_bytes())
    worker = "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616"
    if weights["sha256"] != REVIEW_WEIGHTS or worker not in _canonical(record).decode():
        raise ValueError("RECIPE_SEED_MODEL_LOCK_CONFLICT")
    # The single GGUF embeds the tokenizer/config. The backend executable has its own verified hash.
    reviewer = {
        "role": "review",
        "route_profile": {
            "version": "recipe-s13-s15-v1",
            "sha256": _sha(["opencode", "review-runtime", REVIEW_MODEL]),
        },
        "model_alias": REVIEW_MODEL,
        "native_profile": {"version": "recipe-openai-v1", "sha256": _sha(native)},
        "model_manifest_sha256": sha256((ARTIFACTS / "models.lock.json").read_bytes()).hexdigest(),
        "backend_contract": "llama-b12649",
        "backend_sha256": worker,
        "worker_sha256": worker,
        "weights_sha256": REVIEW_WEIGHTS,
        "tokenizer_sha256": REVIEW_WEIGHTS,
        "config_sha256": REVIEW_WEIGHTS,
    }
    for model in (reviewer, pin):
        validated("PrepModelPin", model)
    budget = {"max_input_bytes": 200000, "max_output_tokens": 1024, "max_raw_bytes": 200000}
    policy = {
        "scope": "synthetic-recipes-prepare",
        "stages": ["translate", "review"],
        "source_ids": [source["source_id"]],
        "source_grants": {
            source["source_id"]: {
                **grant,
                "license_url": rights["license_url"],
                "license_terms_sha256": terms["sha256"],
            }
        },
        "translate": {
            "timeout_seconds": 3600,
            "budget": budget,
            "pin": pin,
            "format": prompt_version,
            "executor": "recipe-s14",
            "profile": {
                "role": "translation",
                "route_profile": route,
                "model_alias": MADLAD_MODEL,
                "task_version": "recipe-en-ru-v1",
                "prompt": prompt_version,
                "prompt_asset": prompt,
                "segmentation": prompt_version,
            },
        },
        "review": {
            "timeout_seconds": 3600,
            "budget": {**budget, "temperature": 0, "seed": 17, "max_raw_bytes": 1000000},
            "pin": reviewer,
            "prompt": save("review-prompt", (ARTIFACTS / "review.txt").read_bytes()),
            "language": policy_version(language),
            "actors": {r: "recipe-" + r.lower() for r in ("S10", "S13", "S15")},
        },
    }
    policy_ref = save("policy", _canonical(policy))
    data["original_revision"] = exact_revision(recipe)
    t = {
        "contract_version": "1",
        "job_id": "job-recipe-vm113-normalize-" + suffix,
        "operation_id": "op-recipe-vm113-normalize-" + suffix,
        "trace_id": trace_id,
        "task_type": "normalize",
        "workflow_id": "workflow-recipe-vm113-" + suffix,
        "recipe_id": recipe["recipe_id"],
        "policy_version": policy_id,
        "payload": data,
    }
    t["input_hash"] = task_hash(t)
    validated("TaskEnvelope", t)
    workflow = {
        "stage": "normalize",
        "state": "ready",
        "snapshot_hash": t["input_hash"],
        "policy_hash": _sha(policy),
        "evidence": [],
        "blockers": [],
    }
    pol = {
        "policy_id": policy_id,
        "policy_hash": _sha(policy),
        "state": "enabled",
        "definition": policy_ref,
    }
    event = {
        "event_id": "event-recipe-vm113-normalize-" + suffix,
        "idempotency_key": "idem-recipe-vm113-normalize-" + suffix,
        "resource": {"kind": "recipe", "id": recipe["recipe_id"]},
        "envelope": t,
        "available_at": source["fetched_at"],
        "priority": 5,
    }
    with psycopg.connect((SECRETS / "dsn").read_text().strip()) as db:
        if db.info.dbname != "recipe_s03" or db.info.host != "recipe-db":
            raise ValueError("RECIPE_SEED_DATABASE_INVALID")
        for kind, key, revision, record in (
            ("recipe", recipe["recipe_id"], recipe["revision"], recipe),
            ("workflow", t["workflow_id"], 1, workflow),
            ("policy", policy_id, 1, pol),
        ):
            db.execute(
                "INSERT INTO s03.resource_head(kind,resource_id,revision,record_hash,record) VALUES(%s,%s,%s,%s,%s)",
                (kind, key, revision, _sha(record), Jsonb(record)),
            )
            db.execute(
                "INSERT INTO s03.resource_revision(kind,resource_id,revision,record_hash,record,command_id,audit_id) VALUES(%s,%s,%s,%s,%s,'fixture-seed','fixture-seed')",
                (kind, key, revision, _sha(record), Jsonb(record)),
            )
        db.execute(
            "INSERT INTO s03.outbox_event(event_id,idempotency_key,kind,resource_id,envelope,available_at,priority) VALUES(%s,%s,'recipe',%s,%s,%s,%s)",
            (
                event["event_id"],
                event["idempotency_key"],
                recipe["recipe_id"],
                Jsonb(t),
                event["available_at"],
                event["priority"],
            ),
        )
        for name, record in (
            ("policy.json", policy),
            ("provider.json", native),
            (original["sha256"] + ".json", dossier),
            ("event.json", event),
        ):
            path = DIR / name
            raw = _canonical(record)
            if path.exists():
                if path.read_bytes() != raw:
                    raise ValueError("RECIPE_SEED_FILE_CONFLICT")
            else:
                with path.open("xb") as stream:
                    stream.write(raw)
    client.close()
    print(
        json.dumps(
            {"job_id": t["job_id"], "original": original["sha256"], "policy_sha256": _sha(policy)}
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=tuple(SOURCE_TEXT), default="rice-v2")
    seed(parser.parse_args().case)
