"""Compare item-specific C06 rights and archived C05 evidence to an approved profile."""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
from pathlib import Path

from recipe_task_contract import _validator
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient, ReceptReadFailed, ReceptRequestRejected
from validate_profiles import validate_profile


def evidence_statement(original, article_url, item_id, item_url, rights,
                       observed_in_original: bool | None = None):
    """Canonical bytes binding the exact decision to the article and one source item."""
    data = {"version": 1, "original": original, "article_url": article_url,
            "item_id": item_id, "item_url": item_url,
            "rights": {key: value for key, value in rights.items() if key != "proof"}}
    if item_id != "text":
        if not isinstance(observed_in_original, bool):
            raise ValueError("RECIPE_MEDIA_OBSERVATION_INVALID")
        data["observed_in_original"] = observed_in_original
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _archive_matches(store, ref, *, limit=1024 * 1024):
    try:
        head = store.head({}, {"asset": ref})
    except ReceptReadFailed:
        return None
    except (ReceptRequestRejected, ValueError, KeyError, TypeError):
        return False
    if not isinstance(head, dict):
        return False
    size = head.get("byte_length")
    if (head.get("asset") != ref or head.get("integrity") != "verified"
            or isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= limit):
        return False
    digest = hashlib.sha256()
    offset = 0
    while offset < size:
        length = min(262144, size - offset)
        try:
            chunk = store.read_chunk({}, {"asset": ref, "offset": offset, "max_bytes": length})
        except ReceptReadFailed:
            return None
        except (ReceptRequestRejected, ValueError, KeyError, TypeError):
            return False
        if not isinstance(chunk, dict):
            return False
        try:
            raw = base64.b64decode(chunk["data_base64"], validate=True)
        except (KeyError, TypeError, ValueError, binascii.Error):
            return False
        expected_eof = offset + length == size
        chunk_offset, byte_length, total_bytes = (chunk.get(key) for key in
                                                   ("offset", "byte_length", "total_bytes"))
        if (chunk.get("asset") != ref
                or isinstance(chunk_offset, bool) or not isinstance(chunk_offset, int)
                or chunk_offset != offset
                or isinstance(byte_length, bool) or not isinstance(byte_length, int)
                or byte_length != length
                or isinstance(total_bytes, bool) or not isinstance(total_bytes, int)
                or total_bytes != size
                or chunk.get("sha256") != hashlib.sha256(raw).hexdigest()
                or not isinstance(chunk.get("eof"), bool) or chunk["eof"] is not expected_eof
                or len(raw) != length):
            return False
        offset += len(raw)
        digest.update(raw)
    return digest.hexdigest() == ref["sha256"]


def review_source_rights(profile, candidate, current_terms, store):
    """Return independent preparation-only decisions; caller supplies fresh terms digests per item."""
    validate_profile(profile)
    if profile["profile"] != "recipes" or not _validator("PrepCollectedCandidate").is_valid(candidate):
        raise ValueError("RECIPE_SOURCE_CANDIDATE_INVALID")
    if (not isinstance(current_terms, dict)
            or any(not isinstance(key, str) or not isinstance(value, str)
                   or len(value) != 64 or any(char not in "0123456789abcdef" for char in value)
                   for key, value in current_terms.items())):
        raise ValueError("RECIPE_TERMS_OBSERVATION_INVALID")
    source = candidate["recipe"]["source"]
    policy = next((s["rights"] for s in profile["sources"] if s["source_id"] == source["source_id"]), {})
    if source["url"] != candidate["source_url"] or source["original"] != candidate["original"]:
        raise ValueError("RECIPE_PROVENANCE_MISMATCH")
    items = [("text", "text", source["url"], True, candidate["text_rights"])]
    items += [(m["media_id"], m["kind"], m["url"], m["observed_in_original"], m["rights"])
              for m in candidate["media"]]
    if len({i[0] for i in items}) != len(items):
        raise ValueError("RECIPE_ITEM_ID_COLLISION")
    result = {}
    for item_id, subject, url, observed, rights in items:
        use = {"text": "full_translation", "photo": "image", "video": "video"}[subject]
        scopes = {"reproduce", "translate"} if subject == "text" else {"reproduce"}
        reason = "evidence_checked"
        if not observed or rights["subject"] != subject:
            reason = "original_subject_mismatch"
        elif (policy.get("status") != "verified" or use not in policy.get("allowed_uses", [])
              or rights["decision"] != "verified" or rights["restrictions"]
              or not scopes <= set(rights["scope"])):
            reason = "use_requires_review"
        elif (not rights.get("license_url") or not current_terms.get(item_id)
              or current_terms[item_id] != rights["terms"]["sha256"]
              or (subject == "text" and policy.get("license_terms_sha256") and (
                  policy["license_terms_sha256"] != current_terms[item_id]
                  or policy["license_url"] != rights["license_url"]))):
            reason = "terms_unconfirmed"
        else:
            proof = rights["proof"]
            statement = evidence_statement(candidate["original"], source["url"], item_id, url, rights,
                                           observed_in_original=observed)
            if (hashlib.sha256(statement).hexdigest() != proof["sha256"]
                    or proof["sha256"] not in policy["evidence_hashes"]):
                reason = "evidence_mismatch"
            else:
                archive_results = (_archive_matches(store, rights["terms"]),
                                   _archive_matches(store, proof))
                if None in archive_results:
                    reason = "evidence_unavailable"
                elif not all(archive_results):
                    reason = "evidence_mismatch"
        result[item_id] = {"subject": subject, "decision": reason}
    return {"items": result, "publishable": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("profile", "candidate", "current_terms", "token_file"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    client = ReceptHTTPClient(role="S19", services={"artifact-store": "http://artifact-store:8000"},
                              tokens={"reserve-worker": args.token_file.read_text().strip()})
    try:
        values = [json.loads(getattr(args, n).read_bytes()) for n in ("profile", "candidate", "current_terms")]
        print(json.dumps(review_source_rights(*values, ReceptAssetStore(client)), ensure_ascii=False))
    finally:
        client.close()
