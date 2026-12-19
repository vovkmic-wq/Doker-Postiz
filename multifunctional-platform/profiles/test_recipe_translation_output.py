"""Replay full synthetic C08 observations through the actual 0.15.28 segmentation and numeric code."""

from copy import deepcopy
from hashlib import sha256
import json

import pytest
from max_postiz_agent.translation import MADLAD_ARTIFACT_SHA256, MADLAD_BACKEND_CONTRACT, MADLAD_MODEL
from recipe_normalizer import normalize_recipe
from recipe_translation_output import build_translation, translation_plan
from test_recipe_normalizer import request_fixture


def synthetic_captures(normalized):
    blobs = {}
    def save(raw):
        digest = sha256(raw).hexdigest()
        blobs[digest] = raw
        return {"asset_id":"a-"+digest[:28],"revision":1,"sha256":digest}
    route = {"version":"synthetic","sha256":"f"*64}
    model = {"role":"translation","route_profile":route,"native_profile":route,"model_alias":MADLAD_MODEL,
             "backend_contract":MADLAD_BACKEND_CONTRACT,"backend_sha256":"2"*64,"model_manifest_sha256":"1"*64,
             **{field:MADLAD_ARTIFACT_SHA256[key] for field,key in (("weights_sha256","model"),("worker_sha256","worker"),
                                                  ("tokenizer_sha256","tokenizer"),("config_sha256","config"))}}
    refs = []
    for _,parts in translation_plan(normalized)[0]:
        for text,needed in parts:
            if not needed:
                continue
            seq = len(refs)
            input_ref = save(json.dumps({"model":MADLAD_MODEL,"text":text,"source":"en","target":"ru"}).encode())
            response = {"model":MADLAD_MODEL,"complete":True,"text":"Синтетический перевод "+str(seq),
                        "metrics":{"backend_contract":MADLAD_BACKEND_CONTRACT,"artifact_sha256":MADLAD_ARTIFACT_SHA256,
                                   "request_id":f"native-{seq}"}}
            raw = save(json.dumps(response).encode())
            refs.append({"model":model,"trace":{"operation_id":f"piece-{seq}","input_hash":input_ref["sha256"],
                         "native_request_id":f"native-{seq}","completed_at":"2026-11-27T12:00:00Z",
                         "finish_reason":"stop","raw_sha256":raw["sha256"]},
                         "exact_input":input_ref,"raw":raw,"prompt":save(b"isolated fixture prompt")})
    return refs, blobs


def test_c08_rebuilds_recipe_from_each_exact_capture_and_rejects_substitutions():
    request, rule_ref = request_fixture()
    english = request["original"]
    normalized = normalize_recipe(request,conversion_evidence=rule_ref)["recipe"]
    refs, blobs = synthetic_captures(normalized)
    read = lambda ref: blobs[ref["sha256"]]
    value = build_translation(english,normalized,rule_ref,refs,read)
    assert value["candidate"]["language"] == "ru" and value["complete"]
    assert value["candidate"]["title"] == "Синтетический перевод 0"
    assert value["candidate"]["source"] == english["source"]
    assert value["candidate"]["ingredients"][0]["amount"] == normalized["ingredients"][0]["amount"]
    assert len(value["field_mapping"]) == len(refs)
    with pytest.raises(ValueError,match="SEGMENTS_INCOMPLETE"):
        build_translation(english,normalized,rule_ref,refs[:-1],read)
    with pytest.raises(ValueError,match="INPUT_MISMATCH"):
        build_translation(english,normalized,rule_ref,list(reversed(refs)),read)
    duplicates = deepcopy(refs)
    duplicates[1]["trace"]["operation_id"] = duplicates[0]["trace"]["operation_id"]
    with pytest.raises(ValueError,match="REQUEST_REUSED"):
        build_translation(english,normalized,rule_ref,duplicates,read)
    other = deepcopy(refs)
    other[0]["model"]["weights_sha256"] = "d"*64
    with pytest.raises(ValueError,match="PIN_MISMATCH"):
        build_translation(english,normalized,rule_ref,other,read)
    blobs[refs[0]["raw"]["sha256"]] = b'{"complete":false}'
    with pytest.raises(ValueError,match="CAPTURE_DIGEST_MISMATCH"):
        build_translation(english,normalized,rule_ref,refs,read)
