from __future__ import annotations

import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pytest

from check_contracts import EXPECTED, check


ROOT = Path(__file__).parent
HASH = "sha256:" + "a" * 64
TIME = "2026-11-26T12:00:00Z"
RIGHTS = {"status": "unknown", "basis": "not evaluated", "evidence_hashes": []}
EXAMPLES = {
    "content_item": {"contract": "ContentItem/v1", "instance_id": "news-demo", "item_id": "item-1",
                      "kind": "news", "source_refs": ["source-1"], "origin_hash": HASH, "revision": 1,
                      "language": "ru", "created_at": TIME, "updated_at": TIME, "payload": {},
                      "rights": RIGHTS, "media_refs": []},
    "source_observation": {"contract": "SourceObservation/v1", "instance_id": "news-demo",
                            "source_id": "source-1", "cursor": None, "url": "https://example.test/news",
                            "fetched_at": TIME, "raw_hash": HASH, "parser_version": "rss-v1",
                            "rights": RIGHTS, "completeness": "complete"},
    "job": {"contract": "Job/v1", "job_id": "job-1", "operation_id": "op-1", "trace_id": "trace-1",
            "instance_id": "news-demo", "stage": "prepare", "stage_version": "1", "input_hash": HASH,
            "policy_hash": HASH, "attempt": 1, "deadline": TIME, "state": "unknown"},
    "quality_evidence": {"contract": "QualityEvidence/v1", "instance_id": "news-demo", "item_id": "item-1",
                         "input_hash": HASH, "output_hash": HASH, "reviewer": "min-review", "reviewer_version": "1",
                         "prompt_hash": HASH, "checks": [], "findings": [], "verdict": "inconclusive", "reasons": []},
    "media_asset": {"contract": "MediaAsset/v1", "sha256": HASH, "mime_type": "image/png", "size_bytes": 1,
                    "width": 1, "height": 1, "lineage": [], "rights": RIGHTS, "qa": "unknown"},
    "publication_snapshot": {"contract": "PublicationSnapshot/v1", "instance_id": "news-demo", "item_id": "item-1",
                              "item_revision": HASH, "rendered_text": "", "parts": [{"part_id": "part-1", "text_hash": HASH}],
                              "assets": [], "platform": "max", "destination_id": "synthetic-target", "scheduled_at": TIME,
                              "policy_hash": HASH, "evidence_hashes": [], "binding_hash": HASH},
    "delivery_receipt": {"contract": "DeliveryReceipt/v1", "instance_id": "news-demo", "dispatch_id": "dispatch-1",
                          "attempt_id": "attempt-1", "part_id": "part-1", "snapshot_hash": HASH,
                          "transport": "synthetic", "outcome": "unknown", "created_at": TIME},
    "recovery_receipt": {"contract": "RecoveryReceipt/v1", "instance_id": "news-demo", "policy_hash": HASH,
                         "scope": "publisher", "plan_hash": HASH, "generation": 1, "boot_id": "boot-1",
                         "containers": [], "stop_proof_hashes": [], "journal_hashes": [], "fence": 0,
                         "result": "unknown"},
}


@pytest.fixture(scope="module")
def validator():
    return json.loads((ROOT / "schemas.json").read_text(encoding="utf-8"))


def test_schema_digest_manifest_and_contract_inventory():
    result = check()
    assert result["contracts"] == len(EXPECTED) == 8


@pytest.mark.parametrize("name,example", EXAMPLES.items())
def test_each_platform_contract_accepts_valid_example(validator, name, example):
    contract_validator = Draft202012Validator(
        {"$ref": f"#/$defs/{name}", "$defs": validator["$defs"]},
        format_checker=FormatChecker(),
    )
    assert list(contract_validator.iter_errors(example)) == []


def test_contracts_reject_unknown_fields_wrong_identity_and_non_utc_time(validator):
    bad = copy.deepcopy(EXAMPLES["job"])
    bad["instance_id"] = "news demo"
    bad["private_extra"] = "not allowed"
    bad["deadline"] = "2026-11-26T12:00:00+03:00"
    contract_validator = Draft202012Validator(
        {"$ref": "#/$defs/job", "$defs": validator["$defs"]}, format_checker=FormatChecker())
    errors = list(contract_validator.iter_errors(bad))
    assert {error.validator for error in errors} >= {"pattern", "additionalProperties"}
