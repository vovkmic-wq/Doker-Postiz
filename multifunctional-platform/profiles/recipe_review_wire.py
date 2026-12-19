"""Role-to-role model facades. The native provider sees only its single armed S15 operation."""

import base64
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3
from threading import Lock

from max_postiz_agent.adapters import _session_json
from recipe_model_worker import ModelAssets
from recipe_openai_wire import SSE, response_message
from recipe_native_review import ReviewProvider, checked_effect
from recipe_normalizer_worker import _canonical, _sha
from recipe_review_evidence import checked_read
from recipe_review_gateway import run_opencode
from recipe_review_policy import RUBRIC
from recipe_reviewer_worker import capture_manifest
from recipe_translator_worker import validated


FIELDS = (
    "operation_id",
    "job_id",
    "trace_id",
    "input_hash",
    "pin",
    "exact_prompt",
    "exact_input",
    "budget",
    "expected_format",
    "session_binding_key",
    "role",
)


def lookup(req):
    return {k: req[k] for k in ("operation_id", "input_hash")}


def native_observation(req, trace, raw, journal, *, mime="application/json"):
    return {
        **lookup(req),
        "role": "review",
        "state": "succeeded",
        "trace": trace,
        "actual_pin": req["pin"],
        "journal": journal,
        "raw": {
            "bytes_b64": base64.b64encode(raw).decode(),
            "bytes": len(raw),
            "mime": mime,
            "sha256": sha256(raw).hexdigest(),
        },
    }


class NativeJournal:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS native (id TEXT PRIMARY KEY, hash TEXT NOT NULL, effect TEXT NOT NULL, "
                "created TEXT NOT NULL, journal BLOB, observation BLOB)"
            )

    def begin(self, req, effect_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            created = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            inserted = db.execute(
                "INSERT OR IGNORE INTO native(id,hash,effect,created) VALUES(?,?,?,?)",
                (req["operation_id"], req["input_hash"], effect_id, created),
            ).rowcount
        if not inserted:
            self.read(req)
        return bool(inserted)

    def read(self, req):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT hash,effect,created,journal,observation FROM native WHERE id=?",
                (req["operation_id"],),
            ).fetchone()
        if not row or row[0] != req["input_hash"]:
            raise ValueError("RECIPE_WIRE_OPERATION_UNKNOWN_OR_CONFLICT")
        return row

    def finish(self, req, journal, observation):
        validated("PrepNativeObservation", observation)
        with closing(sqlite3.connect(self.path)) as db, db:
            count = db.execute(
                "UPDATE native SET journal=?, observation=? WHERE id=? AND hash=? AND observation IS NULL",
                (_canonical(journal), _canonical(observation), req["operation_id"], req["input_hash"]),
            ).rowcount
            if count != 1:
                raise ValueError("RECIPE_WIRE_JOURNAL_CONFLICT")

    def status(self, req):
        _, _, created, _, obs = self.read(req)
        if obs:
            return json.loads(obs)
        return {
            **lookup(req),
            "role": "review",
            "state": "unknown",
            "reason": "journal_incomplete",
            "journal": {"recorded_at": created, "journal_record_hash": _sha([lookup(req), created])},
            "error": {
                "code": "NATIVE_JOURNAL_INCOMPLETE",
                "category": "internal",
                "message": "The original operation needs reconciliation.",
                "recovery": "reconcile",
            },
        }


class ProviderFacade:
    """The S13-authenticated arm and the protected OpenAI route share one concurrency slot."""

    def __init__(self, *, journal, executor, assets, pin, provider_policy, native_transport=None):
        self.journal, self.executor, self.assets, self.pin, self.policy = (
            journal,
            executor,
            assets,
            pin,
            provider_policy,
        )
        self.transport = native_transport
        self.lock = Lock()
        with closing(sqlite3.connect(self.journal.path)) as db, db:
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS one_unresolved_provider ON native((1)) WHERE observation IS NULL"
            )
        self.slot = None

    def arm(self, req):
        validated("PrepReviewRuntimeRequest", req)
        ctx = json.loads(checked_read(self.assets.read, req["exact_input"]))
        parent = {
            **{k: req[k] for k in FIELDS},
            "english_revision": ctx["english_revision"],
            "russian_revision": ctx["russian_revision"],
            "rubric": RUBRIC,
            "conversion_map": ctx["conversion_map"],
        }
        if _sha({k: v for k, v in parent.items() if k != "input_hash"}) != parent["input_hash"] or req[
            "prompt_text"
        ].encode() != checked_read(self.assets.read, req["exact_prompt"]):
            raise ValueError("RECIPE_PROVIDER_PARENT_MISMATCH")
        parent["runtime_permit"] = req["execution_permit"]
        provider = ReviewProvider(
            request=parent,
            executor=self.executor,
            assets=ModelAssets(self.assets.adapter, req["trace_id"]),
            native_pin=self.pin,
            prompt=req["prompt_text"],
            provider_profile=self.policy,
            native_transport=self.transport,
        )
        entry = checked_effect(parent, req["execution_permit"], self.executor, "review_generate")
        with self.lock:
            if self.slot is not None:
                raise ValueError("RECIPE_PROVIDER_SLOT_BUSY")
            if not self.journal.begin(req, entry["effect_id"]):
                return self.journal.status(req)
            self.slot = (provider, req, entry)
        created = self.journal.read(req)[2]
        return {
            **lookup(req),
            "role": "review",
            "state": "accepted",
            "journal": {"recorded_at": created, "journal_record_hash": _sha([lookup(req), created])},
        }

    def complete(self, raw):
        with self.lock:
            if self.slot is None:
                raise ValueError("RECIPE_PROVIDER_NO_AUTHORIZED_SLOT")
            provider, req, entry = self.slot
            self.slot = None
        result = provider.complete(raw)
        effect = self.executor.state.post(
            "state.inspect_effect", {k: entry[k] for k in ("effect_id", "operation_id")}
        )["effect"]
        if effect.get("state") != "recorded" or effect["outcome"]["state"] != "succeeded":
            raise ValueError("RECIPE_PROVIDER_EFFECT_UNCONFIRMED")
        refs = capture_manifest(entry, effect["outcome"]["evidence"], self.assets.read)
        if checked_read(self.assets.read, refs["provider_output"]) != result:
            raise ValueError("RECIPE_PROVIDER_CAPTURE_CONFLICT")
        streaming = self.policy.get("wire") == SSE
        data = response_message(result, streaming=streaming)
        trace = {
            "operation_id": entry["operation_id"],
            "input_hash": entry["input_hash"],
            "native_request_id": data["id"],
            "completed_at": effect["recorded_at"],
            "finish_reason": data["choices"][0]["finish_reason"],
            "raw_sha256": refs["provider_output"]["sha256"],
        }
        journal = {
            "recorded_at": effect["recorded_at"],
            "native_request_id": data["id"],
            "journal_record_hash": _sha(refs),
        }
        self.journal.finish(
            req,
            refs,
            native_observation(
                req, trace, result, journal, mime="text/event-stream" if streaming else "application/json"
            ),
        )
        return result

    def status(self, req):
        return self.journal.status(req)


class SessionFacade:
    def __init__(self, *, journal, client, executor, assets, settings, local_transport=None):
        self.journal, self.client, self.executor, self.assets, self.settings = (
            journal,
            client,
            executor,
            assets,
            settings,
        )
        self.transport = local_transport

    def infer(self, req):
        validated("PrepOpenCodeRequest", req)
        if (
            self.client.role != "S13"
            or req["role"] != "review"
            or req["prompt_text"].encode() != checked_read(self.assets.read, req["exact_prompt"])
        ):
            raise ValueError("RECIPE_SESSION_REQUEST_UNCONFIRMED")
        entry = checked_effect(req, req["message_submit_permit"], self.executor, "review_message_submit")
        if not self.journal.begin(req, entry["effect_id"]):
            return self.status(req)
        arm = {
            **{k: req[k] for k in FIELDS},
            "prompt_text": req["prompt_text"],
            "execution_permit": req["runtime_permit"],
        }
        armed = self.client.post("review-runtime.infer", arm)
        if armed["state"] != "accepted" or any(armed[k] != v for k, v in lookup(req).items()):
            raise ValueError("RECIPE_PROVIDER_ARM_UNCONFIRMED")
        native = run_opencode(
            req,
            settings=self.settings,
            executor=self.executor,
            assets=self.assets,
            local_transport=self.transport,
        )
        complete = self.client.post("review-runtime.status", lookup(req))
        effect = self.client.post(
            "state.inspect_effect", {k: entry[k] for k in ("effect_id", "operation_id")}
        )["effect"]
        if (
            complete["state"] != "succeeded"
            or effect["state"] != "recorded"
            or effect["outcome"]["state"] != "succeeded"
        ):
            raise ValueError("RECIPE_PROVIDER_RESULT_UNCONFIRMED")
        refs = capture_manifest(entry, effect["outcome"]["evidence"], self.assets.read)
        response = checked_read(self.assets.read, refs["session_response"])
        sid = json.loads(checked_read(self.assets.read, refs["session_submission"]))["session_id"]
        if native["files"]["response.raw"] != sha256(response).hexdigest():
            raise ValueError("RECIPE_SESSION_RAW_MISMATCH")
        trace = {
            **complete["trace"],
            "operation_id": entry["operation_id"],
            "input_hash": entry["input_hash"],
            "native_session_id": sid,
            "raw_sha256": sha256(response).hexdigest(),
        }
        journal = {
            "native_session_id": sid,
            "native_request_id": trace["native_request_id"],
            "recorded_at": effect["recorded_at"],
            "journal_record_hash": _sha(native),
        }
        self.journal.finish(req, native, native_observation(req, trace, response, journal))
        return self.status(req)

    def status(self, req):
        return self.journal.status(req)


def forward_session(req, client, assets):
    """Adapt the S13 native wire receipt to the S12 replayable completion fields."""
    request = {
        **{k: req[k] for k in FIELDS},
        "prompt_text": checked_read(assets.read, req["exact_prompt"]).decode(),
        **{k: req[k] for k in ("session_create_permit", "message_submit_permit", "runtime_permit")},
    }
    obs = client.post("opencode.infer", request)
    if (
        obs["state"] != "succeeded"
        or obs["input_hash"] != req["input_hash"]
        or obs["actual_pin"] != req["pin"]
        or obs["operation_id"] != req["operation_id"]
        or obs["trace"]["native_session_id"] != obs["journal"]["native_session_id"]
    ):
        raise ValueError("RECIPE_OPENCODE_WIRE_UNCONFIRMED")
    permit = req["session_create_permit"]
    effect = client.post("state.inspect_effect", {k: permit[k] for k in ("effect_id", "operation_id")})[
        "effect"
    ]
    if effect["state"] != "recorded" or effect["outcome"]["state"] != "succeeded":
        raise ValueError("RECIPE_OPENCODE_CREATE_UNCONFIRMED")
    captures = capture_manifest(effect, effect["outcome"]["evidence"], assets.read)
    raw = base64.b64decode(obs["raw"]["bytes_b64"], validate=True)
    if (
        len(raw) != obs["raw"]["bytes"]
        or sha256(raw).hexdigest() != obs["raw"]["sha256"]
        or obs["trace"]["raw_sha256"] != obs["raw"]["sha256"]
    ):
        raise ValueError("RECIPE_OPENCODE_WIRE_CAPTURE_MISMATCH")
    data = _session_json(raw)
    text = data.get("data", data)["text"]
    return {
        "native_journal_sha256": obs["journal"]["journal_record_hash"],
        "prompt_sha256": req["exact_prompt"]["sha256"],
        "text_sha256": sha256(text.encode()).hexdigest(),
        "files": {"create.raw": captures["session_create"]["sha256"], "response.raw": obs["raw"]["sha256"]},
    }
