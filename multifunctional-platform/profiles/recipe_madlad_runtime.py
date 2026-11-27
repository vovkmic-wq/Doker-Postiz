"""S14 one-shot wrapper over the native 0.15.28 MADLAD client and C03 effect fence."""

import base64
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3

from max_postiz_agent.translation import DedicatedTranslator
from recipe_normalizer_worker import _canonical, _sha
from recipe_translator_worker import validated


class MadladRuntime:
    """Own one journal in the S14 volume. Status reads the original observation only."""

    def __init__(self, *, journal_path, config, pin, executor, read_asset, save_native, transport=None):
        self.path = journal_path
        self.config, self.pin, self.executor = config, pin, executor
        self.read_asset, self.save_native, self.transport = read_asset, save_native, transport
        validated("PrepModelPin", pin)
        if executor.role != "S14" or config.get("model") != pin["model_alias"]:
            raise ValueError("MADLAD_RUNTIME_IDENTITY_MISMATCH")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS operation (id TEXT PRIMARY KEY, input_hash TEXT NOT NULL, "
                "start TEXT NOT NULL, observation BLOB, effect_id TEXT)"
            )
            if "effect_id" not in {row[1] for row in db.execute("PRAGMA table_info(operation)")}:
                db.execute("ALTER TABLE operation ADD COLUMN effect_id TEXT")

    def status(self, lookup):
        validated("PrepLookupRequest", lookup)
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT input_hash,start,observation,effect_id FROM operation WHERE id=?",
                (lookup["operation_id"],),
            ).fetchone()
        if row is None or row[0] != lookup["input_hash"]:
            raise ValueError("MADLAD_OPERATION_UNKNOWN_OR_CONFLICT")
        if row[2] is not None and row[3]:
            observation = json.loads(row[2])
            result = self.executor.state.post(
                "state.inspect_effect", {"effect_id": row[3], "operation_id": lookup["operation_id"]}
            )
            effect = result.get("effect", {})
            if (
                result.get("state") == "found"
                and effect.get("state") == "recorded"
                and effect.get("input_hash") == lookup["input_hash"]
                and effect.get("outcome", {}).get("state") == "succeeded"
                and any(
                    ref.get("sha256") == observation["raw"]["sha256"] for ref in effect["outcome"]["evidence"]
                )
            ):
                return observation
        return {
            **lookup,
            "role": "translation",
            "state": "unknown",
            "reason": "journal_incomplete",
            "journal": {"recorded_at": row[1], "journal_record_hash": _sha([lookup, row[1]])},
            "error": {
                "code": "NATIVE_JOURNAL_INCOMPLETE",
                "category": "internal",
                "message": "The original operation has no completed receipt.",
                "recovery": "reconcile",
            },
        }

    def infer(self, req):
        validated("PrepTranslationRuntimeRequest", req)
        sealed = {k: v for k, v in req.items() if k not in {"input_hash", "execution_permit"}}
        lookup = {k: req[k] for k in ("operation_id", "input_hash")}
        permit = req["execution_permit"]
        if (
            _sha(sealed) != req["input_hash"]
            or req["pin"] != self.pin
            or permit["input_hash"] != req["input_hash"]
            or permit["operation_id"] != req["operation_id"]
            or permit["executor_identity"] != self.executor.identity
        ):
            raise ValueError("MADLAD_RUNTIME_SEAL_MISMATCH")
        exact = self.read_asset(req["exact_input"])
        prompt = self.read_asset(req["exact_prompt"])
        if (
            not prompt
            or sha256(prompt).hexdigest() != req["exact_prompt"]["sha256"]
            or sha256(exact).hexdigest() != req["exact_input"]["sha256"]
            or len(exact) > req["budget"]["max_input_bytes"]
            or json.loads(exact)
            != {"model": self.pin["model_alias"], "source": "en", "target": "ru", "text": req["text"]}
        ):
            raise ValueError("MADLAD_RUNTIME_INPUT_MISMATCH")
        inspected = self.executor.state.post(
            "state.inspect_effect", {"effect_id": permit["effect_id"], "operation_id": req["operation_id"]}
        )
        effect = inspected.get("effect", {})
        if (
            inspected.get("state") != "found"
            or effect.get("step") != "translate_generate"
            or effect.get("kind") != "inference"
            or effect.get("step_index") != req["segment_index"]
            or effect.get("job_id") != req["job_id"]
            or any(
                effect.get(k) != permit[k]
                for k in (
                    "operation_id",
                    "input_hash",
                    "effect_id",
                    "executor_role",
                    "executor_identity",
                    "grant_binding_id",
                    "resource_fence",
                )
            )
        ):
            raise ValueError("MADLAD_RUNTIME_EFFECT_MISMATCH")
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with closing(sqlite3.connect(self.path)) as db, db:
            inserted = db.execute(
                "INSERT OR IGNORE INTO operation(id,input_hash,start,effect_id) VALUES(?,?,?,?)",
                (req["operation_id"], req["input_hash"], now, permit["effect_id"]),
            ).rowcount
        if not inserted:
            return self.status(lookup)
        plan = {
            k: effect[k]
            for k in (
                "effect_id",
                "kind",
                "step",
                "step_index",
                "operation_id",
                "input_hash",
                "executor_role",
                "executor_identity",
            )
        }

        def invoke():
            return self._native(req, exact, lookup, now)

        receipt = self.executor.run_once(
            permit=permit,
            plan_entry=plan,
            kind="inference",
            step="translate_generate",
            step_index=req["segment_index"],
            execute=invoke,
        )
        if (
            receipt.get("state") != "applied"
            or receipt.get("effect", {}).get("outcome", {}).get("state") != "succeeded"
        ):
            raise ValueError("MADLAD_EFFECT_RESULT_UNCONFIRMED")
        return self.status(lookup)

    def _native(self, req, exact, lookup, start):
        timeout = (
            datetime.fromisoformat(req["budget"]["deadline_at"].replace("Z", "+00:00"))
            - datetime.now(timezone.utc)
        ).total_seconds()
        if timeout <= 0:
            raise ValueError("MADLAD_DEADLINE_EXPIRED")
        client = DedicatedTranslator(self.config, transport=self.transport)
        captures = []
        expected_body = json.loads(exact)

        def check_request(request):
            if captures or request.method != "POST" or json.loads(request.content) != expected_body:
                raise ValueError("MADLAD_NATIVE_INPUT_CHANGED")
            request.extensions["timeout"] = {
                k: min(timeout, 600) for k in ("connect", "read", "write", "pool")
            }

        def capture(response):
            content = response.read()
            if len(content) > req["budget"]["max_raw_bytes"]:
                raise ValueError("MADLAD_RESPONSE_TOO_LARGE")
            asset, receipt = self.save_native(req["operation_id"], content)
            if asset["sha256"] != sha256(content).hexdigest():
                raise ValueError("MADLAD_NATIVE_CAPTURE_HASH_MISMATCH")
            captures.append((content, asset, receipt))

        client.client.event_hooks = {"request": [check_request], "response": [capture]}
        try:
            _, metrics = client.translate(req["text"])
        finally:
            client.client.close()
        if len(captures) != 1 or len(metrics) != 1 or not metrics[0].get("request_id"):
            raise ValueError("MADLAD_NATIVE_RECEIPT_INCOMPLETE")
        raw, asset, receipt = captures[0]
        request_id = metrics[0]["request_id"]
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        trace = {
            **lookup,
            "native_request_id": request_id,
            "completed_at": now,
            "finish_reason": "stop",
            "raw_sha256": asset["sha256"],
        }
        journal = {
            "native_request_id": request_id,
            "recorded_at": now,
            "journal_record_hash": _sha({"lookup": lookup, "started": start, "trace": trace, "asset": asset}),
        }
        obs = {
            **lookup,
            "role": "translation",
            "state": "succeeded",
            "journal": journal,
            "trace": trace,
            "actual_pin": self.pin,
            "raw": {
                "bytes_b64": base64.b64encode(raw).decode(),
                "sha256": asset["sha256"],
                "bytes": len(raw),
                "mime": "application/json",
            },
        }
        validated("PrepNativeObservation", obs)
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute(
                "UPDATE operation SET observation=? WHERE id=? AND input_hash=? AND observation IS NULL",
                (_canonical(obs), req["operation_id"], req["input_hash"]),
            ).rowcount
            if changed != 1:
                raise ValueError("MADLAD_OBSERVATION_CONFLICT")
        return {"outcome": {"state": "succeeded", "evidence": [asset]}, "asset_pin_receipts": [receipt]}
