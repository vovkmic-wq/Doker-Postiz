"""Rebuild a complete C08 recipe from the exact MADLAD requests and responses in C05."""

from copy import deepcopy
from hashlib import sha256
import json

from max_postiz_agent.translation import MADLAD_ARTIFACT_SHA256, MADLAD_BACKEND_CONTRACT, MADLAD_MODEL
from max_postiz_agent.translation import restore_numeric_spelling, segments
from recipe_normalizer_worker import _sha
from recipe_task_contract import _validator


def recipe_fields(recipe):
    """Yield stable contract paths and mutable leaf references, keeping amounts, units and IDs intact."""
    yield "/title", recipe, "title"
    for row in recipe["ingredients"]:
        for field in ("name", "note"):
            if field in row:
                yield "/ingredients/" + row["ingredient_id"] + "/" + field, row, field
    for row in recipe["steps"]:
        yield "/steps/" + row["step_id"] + "/text", row, "text"
    for index in range(len(recipe["equipment"])):
        yield "/equipment/" + str(index), recipe["equipment"], index


def translation_plan(recipe):
    if not _validator("Recipe").is_valid(recipe) or recipe["language"] != "en":
        raise ValueError("RECIPE_ENGLISH_REVISION_INVALID")
    rows = [(field, segments(container[key])) for field,container,key in recipe_fields(recipe)]
    if len({field for field,_ in rows}) != len(rows):
        raise ValueError("RECIPE_FIELD_ID_NOT_UNIQUE")
    total = sum(needs_translation for _,parts in rows for _,needs_translation in parts)
    if not 0 < total <= 256:
        raise ValueError("RECIPE_TRANSLATION_BUDGET_EXCEEDED")
    return rows, total


def read_segment(text, execution, read_ref):
    if not _validator("PrepModelEvidence").is_valid(execution):
        raise ValueError("RECIPE_MODEL_EVIDENCE_INVALID")
    pin = execution["model"]
    trace = execution["trace"]
    if (pin["role"] != "translation" or pin["model_alias"] != MADLAD_MODEL
            or pin["backend_contract"] != MADLAD_BACKEND_CONTRACT
            or any(pin[key] != MADLAD_ARTIFACT_SHA256[k] for key,k in (
                ("worker_sha256","worker"),("weights_sha256","model"),("tokenizer_sha256","tokenizer"),("config_sha256","config")))
            or trace["finish_reason"] != "stop" or trace["raw_sha256"] != execution["raw"]["sha256"]):
        raise ValueError("RECIPE_MADLAD_PIN_MISMATCH")
    raw = read_ref(execution["raw"])
    exact = read_ref(execution["exact_input"])
    prompt = read_ref(execution["prompt"])
    if (not prompt or any(sha256(data).hexdigest() != execution[key]["sha256"]
                          for key,data in (("raw",raw),("exact_input",exact),("prompt",prompt)))):
        raise ValueError("RECIPE_MODEL_CAPTURE_DIGEST_MISMATCH")
    if json.loads(exact) != {"model":MADLAD_MODEL,"text":text,"source":"en","target":"ru"}:
        raise ValueError("RECIPE_MODEL_INPUT_MISMATCH")
    response = json.loads(raw)
    metrics = response.get("metrics", {})
    if (response.get("model") != MADLAD_MODEL or response.get("complete") is not True
            or not isinstance(response.get("text"),str) or not response["text"].strip()
            or metrics.get("backend_contract") != MADLAD_BACKEND_CONTRACT
            or metrics.get("artifact_sha256") != MADLAD_ARTIFACT_SHA256
            or metrics.get("request_id") != trace["native_request_id"]):
        raise ValueError("RECIPE_MADLAD_RESPONSE_MISMATCH")
    return restore_numeric_spelling(text,response["text"].strip())[0]


def build_translation(original, normalized, conversion_map, executions, read_ref):
    """Assemble a candidate only after every planned input has a complete pinned capture."""
    if (not _validator("Recipe").is_valid(original) or original["language"] != "en"
            or original["recipe_id"] != normalized["recipe_id"] or original["source"] != normalized["source"]
            or normalized["revision"] <= original["revision"]):
        raise ValueError("RECIPE_TRANSLATION_SOURCE_MISMATCH")
    planned, count = translation_plan(normalized)
    if not isinstance(executions,list) or len(executions) != count:
        raise ValueError("RECIPE_TRANSLATION_SEGMENTS_INCOMPLETE")
    target = deepcopy(normalized)
    target.update(language="ru",revision=normalized["revision"]+1)
    index = 0
    mapping = []
    request_ids = set()
    operation_ids = set()
    for (expected_field,parts),(field,container,key) in zip(planned,recipe_fields(target),strict=True):
        if field != expected_field:
            raise ValueError("RECIPE_TRANSLATION_FIELD_MISMATCH")
        output = []
        for piece,needs_translation in parts:
            if not needs_translation:
                output.append(piece)
                continue
            execution = executions[index]
            translated = read_segment(piece,execution,read_ref)
            trace = execution["trace"]
            if trace["native_request_id"] in request_ids or trace["operation_id"] in operation_ids:
                raise ValueError("RECIPE_MADLAD_REQUEST_REUSED")
            request_ids.add(trace["native_request_id"])
            operation_ids.add(trace["operation_id"])
            mapping.append({"source":field,"target":field,"segment_id":trace["operation_id"],
                            "source_sha256":sha256(piece.encode()).hexdigest(),
                            "target_sha256":sha256(translated.encode()).hexdigest()})
            output.append(translated)
            index += 1
        container[key] = "".join(output)
    def revision(value):
        return {"recipe_id":value["recipe_id"],"revision":value["revision"],"sha256":_sha(value)}
    value = {"candidate":target,"candidate_revision":revision(target),"english_revision":revision(original),
             "conversion_map":conversion_map,"complete":True,"field_mapping":mapping,"executions":executions}
    if not _validator("PrepTranslateOutput").is_valid(value):
        raise ValueError("RECIPE_TRANSLATION_OUTPUT_INVALID")
    return value
