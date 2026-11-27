"""Add a new rights-pinned revision for one owned synthetic NEWS review fixture."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

import psycopg
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from max_postiz_agent.article_links import REFERENCE_CONTRACT
from max_postiz_agent.article_quality import HOURLY_PRACTICAL_REVIEW_RUBRIC
from max_postiz_agent.translation import MADLAD_MODEL
from news_translation_policy import persist_source_terms_asset
from registry import (apply_profile_command, get_current_profile, get_source_polling_activation,
                      set_source_polling_activation)
from soak_feed import TERMS, TERMS_SHA256


REVIEWER_MODEL = "proxmox/qwen25-coder-7b"


def seed_review_revision(*, state: Path, control_dsn_file: Path, c05_root: Path) -> dict:
    """Persist the fixture's real terms in C05, then append a new profile revision."""
    permit_path = state / "permit.json"
    permit = json.loads(permit_path.read_bytes())
    if (permit.get("scope") != "synthetic-news-prepare" or permit.get("source_index") != 1
            or permit.get("item_index") != 0 or not isinstance(permit.get("instance"), str)):
        raise ValueError("NEWS_TRANSLATION_FIXTURE_PERMIT_INVALID")
    instance = permit["instance"]
    if (permit.get("revision") is None or not state.is_dir() or not c05_root.is_dir()
            or c05_root.resolve() != (state / instance).resolve()):
        raise ValueError("NEWS_TRANSLATION_FIXTURE_ROOT_INVALID")
    key_path = state / "news-translation-c05-ed25519.pem"
    if key_path.exists():
        raise ValueError("NEWS_TRANSLATION_FIXTURE_KEY_ALREADY_EXISTS")
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(private)
        stream.flush()
        os.fsync(stream.fileno())
    principal = {"subject": instance, "read_scopes": ["source", "preparation"],
                 "write_scopes": ["source", "preparation"]}
    from artifact_store import VolumeAssetStore

    store = VolumeAssetStore(c05_root)
    source_terms = persist_source_terms_asset(store, principal=principal, terms=TERMS,
                                              signer=key.sign, verifier=key.public_key().verify,
                                              key_id="e8-news-terms-fixture")
    if source_terms["sha256"] != TERMS_SHA256:
        raise ValueError("NEWS_TRANSLATION_FIXTURE_TERMS_HASH_MISMATCH")
    rights_path = state / "news-translation-rights.json"
    permit_out = state / "translation-permit.json"
    if rights_path.exists() or permit_out.exists():
        raise ValueError("NEWS_TRANSLATION_FIXTURE_RECEIPT_EXISTS")

    with psycopg.connect(control_dsn_file.read_text(encoding="utf-8").strip()) as control:
        record = get_current_profile(control, instance)
        if record is None or record["revision"] != permit["revision"]:
            raise ValueError("NEWS_TRANSLATION_FIXTURE_REVISION_CHANGED")
        activation = get_source_polling_activation(control, instance)
        if not activation or activation["state"] not in {"polling", "paused"}:
            raise ValueError("NEWS_TRANSLATION_FIXTURE_ACTIVATION_INVALID")
        if activation["state"] == "polling":
            set_source_polling_activation(
                control, instance_id=instance, expected_profile_revision=record["revision"],
                expected_activation_revision=activation["activation_revision"], state="paused",
                source_ids=[], actor="e8-news-translation-fixture", command_id=str(uuid4()),
            )
        config = record["config"]
        source_id = "feed-01"
        source = next((row for row in config["sources"] if row["source_id"] == source_id), None)
        if source is None or source["rights"].get("license_terms_sha256") != TERMS_SHA256:
            raise ValueError("NEWS_TRANSLATION_FIXTURE_SOURCE_TERMS_MISMATCH")
        source["rights"]["evidence_hashes"] = [TERMS_SHA256]
        source["rights"]["allowed_uses"] = sorted(
            set(source["rights"]["allowed_uses"]) | {"full_translation"})
        config["profile_options"]["translation_policy"] = {
            "contract": "news-translation-review-v1", "mode": "review_only",
            "requested_use": "full_translation", "review_rubric": HOURLY_PRACTICAL_REVIEW_RUBRIC,
            "reference_contract": REFERENCE_CONTRACT, "translation_model": MADLAD_MODEL,
            "reviewer_model": REVIEWER_MODEL,
        }
        result = apply_profile_command(control, actor="e8-news-translation-fixture",
                                       command_id=str(uuid4()), config=config,
                                       expected_revision=record["revision"])
    next_permit = {**permit, "revision": result["revision"]}
    receipt = {"contract": "news-translation-fixture-rights/v1", "instance_id": instance,
               "profile_revision": result["revision"], "source_id": source_id,
               "requested_use": "full_translation", "terms_sha256": TERMS_SHA256,
               "source_asset_ref": source_terms, "c05_root": str(c05_root.resolve()),
               "c05_key_path": str(key_path.resolve()), "c05_key_id": "e8-news-terms-fixture"}
    for path, value in ((rights_path, receipt), (permit_out, next_permit)):
        with path.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
    return {"instance_id": instance, "profile_revision": result["revision"],
            "source_id": source_id, "terms_sha256": TERMS_SHA256,
            "rights_asset_sha256": source_terms["sha256"], "activation": "paused"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--control-dsn-file", type=Path, required=True)
    parser.add_argument("--c05-root", type=Path, required=True)
    args = parser.parse_args()
    result = seed_review_revision(state=args.state, control_dsn_file=args.control_dsn_file,
                                  c05_root=args.c05_root)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
