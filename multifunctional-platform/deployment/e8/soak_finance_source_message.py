"""Read a complete finance source message with the current poll and rights proof."""

from hashlib import sha256
import json

from news_preview import preview_news_item


def read_finance_source_message(events, record, observation_id):
    """Reuse the native NEWS preview gates for one exact finance observation."""
    config = record.get("config", {})
    if config.get("profile") != "finance" or not isinstance(observation_id, str):
        raise ValueError("SOAK_FINANCE_SOURCE_MESSAGE_SCOPE_INVALID")
    item, evidence = preview_news_item(
        events, record, record["revision"], observation_id, expected_profile="finance",
    )
    source = next((row for row in config.get("sources", []) if row.get("source_id") == evidence["source_id"]), None)
    rights = source.get("rights", {}) if source else {}
    current_rights = {key:rights.get(key) for key in
                      ("status", "basis", "license_url", "license_terms_sha256", "allowed_uses", "evidence_hashes")}
    if (not isinstance(item.external_id, str) or not item.external_id or not item.text
            or evidence["instance_id"] != config.get("instance_id")
            or evidence["profile_revision"] != record["revision"] or evidence["observation_id"] != observation_id
            or rights.get("status") != "verified" or "summary" not in rights.get("allowed_uses", [])
            or evidence["rights_hashes"] != sorted("sha256:" + value.removeprefix("sha256:")
                                                     for value in rights.get("evidence_hashes", []))):
        raise ValueError("SOAK_FINANCE_SOURCE_MESSAGE_PROOF_INVALID")
    proof = {key:value for key,value in evidence.items() if key != "evidence_sha256"}
    proof["current_rights"] = current_rights
    proof["evidence_sha256"] = sha256(
        json.dumps(proof, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    evidence = proof
    return item, evidence
