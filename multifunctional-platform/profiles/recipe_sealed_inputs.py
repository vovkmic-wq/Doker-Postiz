"""Transfer exact signed input refs across independently authenticated C05 owners."""

from hashlib import sha256
import json

from recipe_normalizer_worker import _canonical, _sha


class CapturedInputs:
    def __init__(self, assets):
        self.assets = assets
        self.refs = {}

    def read(self, ref):
        return self.assets.read(ref)

    def save(self, op, kind, raw):
        key = (op, kind)
        result = self.assets.save(op, kind, raw)
        if key in self.refs and self.refs[key] != result[0]:
            raise ValueError("RECIPE_SEALED_REF_CHANGED")
        self.refs[key] = result[0]
        return result

    def persist(self, task):
        doc = {
            "schema": "recipe-sealed-inputs-v1",
            "job_id": task["job_id"],
            "input_hash": task["input_hash"],
            "inputs": [
                {"operation_id": op, "kind": kind, "asset": ref}
                for (op, kind), ref in sorted(self.refs.items())
            ],
        }
        if not self.refs:
            raise ValueError("RECIPE_SEALED_INPUTS_MISSING")
        return self.assets.save(task["operation_id"], "sealed-inputs", _canonical(doc))[0]


class SealedInputs:
    def __init__(self, assets, task, workflow):
        self.assets = assets
        wf = workflow["record"]
        if (
            wf["stage"] != task["task_type"]
            or wf["snapshot_hash"] != task["input_hash"]
            or wf["state"] != "ready"
            or not wf["evidence"]
        ):
            raise ValueError("RECIPE_SEALED_WORKFLOW_CHANGED")
        ref = wf["evidence"][-1]
        raw = assets.read(ref)
        doc = json.loads(raw)
        if (
            _sha(doc) != ref["sha256"]
            or raw != _canonical(doc)
            or doc["schema"] != "recipe-sealed-inputs-v1"
            or doc["job_id"] != task["job_id"]
            or doc["input_hash"] != task["input_hash"]
        ):
            raise ValueError("RECIPE_SEALED_MANIFEST_MISMATCH")
        self.refs = {(x["operation_id"], x["kind"]): x["asset"] for x in doc["inputs"]}
        if len(self.refs) != len(doc["inputs"]):
            raise ValueError("RECIPE_SEALED_MANIFEST_DUPLICATE")

    def read(self, ref):
        return self.assets.read(ref)

    def save(self, op, kind, raw):
        if kind not in {"input", "review-prompt", "review-context", "lt-input"}:
            return self.assets.save(op, kind, raw)
        ref = self.refs.get((op, kind))
        if not ref or ref["sha256"] != sha256(raw).hexdigest() or self.assets.read(ref) != raw:
            raise ValueError("RECIPE_SEALED_INPUT_CHANGED")
        return ref, None
