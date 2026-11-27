"""S12 journal and S13 OpenCode adapter. Reconciliation uses the same sealed C03 operation."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from max_postiz_agent.adapters import OpenCode, _session_json
from recipe_native_review import SessionTransport
from recipe_openai_wire import SSE, response_message
from recipe_normalizer_worker import _canonical, _sha
from recipe_review_evidence import REVIEW_MODEL, checked_read
from recipe_reviewer_worker import STEPS, capture_manifest, review_step_hash
from recipe_translator_worker import validated


def run_opencode(request, *, settings, executor, assets, local_transport=None):
    prompt = checked_read(assets.read, request["exact_prompt"]).decode("utf-8")
    transport = SessionTransport(
        request=request, executor=executor, assets=assets, prompt=prompt, local_transport=local_transport
    )
    native = OpenCode(settings, transport=transport)
    try:
        if (
            native.mode != "live"
            or native.options.get("generate_transport") != "session"
            or native.base_url != "http://127.0.0.1:4108"
            or native.probe().get("reported_version") != "2.0.17"
        ):
            raise ValueError("RECIPE_OPENCODE_RUNTIME_NOT_READY")
        native.model = REVIEW_MODEL
        text, _ = native.generate_text(prompt)
        journal = native.last_completed_generation
        if (
            not text
            or journal["contract"] != "opencode-completed-generation-v1"
            or journal["prompt_sha256"] != request["exact_prompt"]["sha256"]
        ):
            raise ValueError("RECIPE_OPENCODE_JOURNAL_INCOMPLETE")
        return journal
    finally:
        native.client.close()


class ReviewGateway:
    """Keep a private durable index of operation identity. Never store a bearer or permit."""

    def __init__(self, *, journal_path, client, assets, invoke_session):
        if client.role != "S12":
            raise ValueError("RECIPE_REVIEW_GATEWAY_ROLE_MISMATCH")
        self.path, self.client, self.assets, self.invoke_session = (
            Path(journal_path),
            client,
            assets,
            invoke_session,
        )
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS op(id TEXT PRIMARY KEY,input_hash TEXT NOT NULL,sealed BLOB NOT NULL,"
                "plan BLOB NOT NULL, native_journal BLOB)"
            )

    def infer(self, request):
        validated("PrepGatewayRequest", request)
        if request["role"] != "review":
            raise ValueError("RECIPE_REVIEW_ROLE_MISMATCH")
        keys = {key for _, _, key in STEPS}
        sealed = {k: v for k, v in request.items() if k not in keys}
        if _sha({k: v for k, v in sealed.items() if k != "input_hash"}) != sealed["input_hash"]:
            raise ValueError("RECIPE_GATEWAY_SEAL_MISMATCH")
        lookup = {k: sealed[k] for k in ("operation_id", "input_hash")}
        bindings = {(request[k]["grant_binding_id"], request[k]["resource_fence"]) for k in keys}
        if len(bindings) != 1:
            raise ValueError("RECIPE_GATEWAY_MULTIPLE_GRANTS")
        scoped = []
        for name, executor_role, key in STEPS:
            permit = request[key]
            found = self.client.post(
                "state.inspect_effect", {k: permit[k] for k in ("effect_id", "operation_id")}
            )
            effect = found.get("effect", {})
            if (
                found.get("state") != "found"
                or effect.get("job_id") != sealed["job_id"]
                or effect.get("step") != name
            ):
                raise ValueError("RECIPE_GATEWAY_STEP_MISSING")
            entry = {
                **{
                    k: permit[k]
                    for k in ("effect_id", "operation_id", "input_hash", "executor_role", "executor_identity")
                },
                **{k: effect[k] for k in ("step", "step_index", "kind")},
            }
            if (
                effect.get("input_hash") != entry["input_hash"]
                or permit["executor_role"] != executor_role
                or entry["input_hash"] != review_step_hash(sealed, entry)
                or (effect["grant_binding_id"], effect["resource_fence"]) not in bindings
                or (
                    effect["state"] == "prepared"
                    and effect["executor_identity"] != entry["executor_identity"]
                )
            ):
                raise ValueError("RECIPE_GATEWAY_STEP_MISMATCH")
            scoped.append(entry)
        state = {"effects": scoped, "binding": list(bindings.pop())}
        with closing(sqlite3.connect(self.path)) as db, db:
            inserted = db.execute(
                "INSERT OR IGNORE INTO op(id,input_hash,sealed,plan) VALUES(?,?,?,?)",
                (sealed["operation_id"], sealed["input_hash"], _canonical(sealed), _canonical(state)),
            ).rowcount
        if inserted:
            journal = self.invoke_session(request)
            with closing(sqlite3.connect(self.path)) as db, db:
                changed = db.execute(
                    "UPDATE op SET native_journal=? WHERE id=? AND input_hash=? AND native_journal IS NULL",
                    (_canonical(journal), sealed["operation_id"], sealed["input_hash"]),
                ).rowcount
                if changed != 1:
                    raise ValueError("RECIPE_GATEWAY_JOURNAL_CONFLICT")
        return self.status(lookup)

    def status(self, lookup):
        validated("PrepLookupRequest", lookup)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT input_hash,sealed,plan,native_journal FROM op WHERE id=?", (lookup["operation_id"],)
            ).fetchone()
        if not row or row[0] != lookup["input_hash"]:
            raise ValueError("RECIPE_GATEWAY_UNKNOWN_OR_CONFLICT")
        if not row[3]:
            raise ValueError("RECIPE_GATEWAY_OUTCOME_REQUIRES_RECONCILIATION")
        req, state, journal = (json.loads(v) for v in row[1:])
        captures = {}
        final_effect = None
        for entry in state["effects"]:
            inspected = self.client.post(
                "state.inspect_effect", {k: entry[k] for k in ("effect_id", "operation_id")}
            )
            effect = inspected.get("effect", {})
            if (
                inspected.get("state") != "found"
                or effect.get("state") != "recorded"
                or effect.get("outcome", {}).get("state") != "succeeded"
                or effect.get("step") != entry["step"]
                or effect.get("input_hash") != entry["input_hash"]
                or effect.get("job_id") != req["job_id"]
                or [effect.get("grant_binding_id"), effect.get("resource_fence")] != state["binding"]
            ):
                raise ValueError("RECIPE_GATEWAY_INCOMPLETE")
            captures.update(capture_manifest(entry, effect["outcome"]["evidence"], self.assets.read))
            if entry["step"] == "review_generate":
                final_effect = effect
        sid = _session_json(checked_read(self.assets.read, captures["session_create"]))["data"]["id"]
        policy = json.loads(checked_read(self.assets.read, captures["provider_policy"]))
        raw = response_message(
            checked_read(self.assets.read, captures["provider_output"]), streaming=policy.get("wire") == SSE
        )
        submitted = _session_json(checked_read(self.assets.read, captures["session_response"]))
        text = submitted.get("data", submitted)["text"]
        from hashlib import sha256

        if (
            journal["prompt_sha256"] != req["exact_prompt"]["sha256"]
            or journal["text_sha256"] != sha256(text.encode()).hexdigest()
            or journal["files"]["create.raw"] != captures["session_create"]["sha256"]
            or journal["files"]["response.raw"] != captures["session_response"]["sha256"]
            or raw["choices"][0]["message"]["content"] != text
        ):
            raise ValueError("RECIPE_GATEWAY_NATIVE_JOURNAL_MISMATCH")
        trace = {
            "operation_id": final_effect["operation_id"],
            "input_hash": final_effect["input_hash"],
            "native_request_id": raw["id"],
            "native_session_id": sid,
            "completed_at": final_effect["recorded_at"],
            "finish_reason": raw["choices"][0]["finish_reason"],
            "raw_sha256": captures["provider_output"]["sha256"],
        }
        execution = {
            "model": req["pin"],
            "trace": trace,
            "prompt": req["exact_prompt"],
            "exact_input": req["exact_input"],
            "raw": captures["provider_output"],
        }
        observed = {
            **lookup,
            "role": "review",
            "state": "succeeded",
            "journal": {
                "recorded_at": final_effect["recorded_at"],
                "native_request_id": raw["id"],
                "native_session_id": sid,
                "journal_record_hash": _sha(journal),
            },
            "execution": execution,
        }
        validated("PrepGatewayObservation", observed)
        return observed
