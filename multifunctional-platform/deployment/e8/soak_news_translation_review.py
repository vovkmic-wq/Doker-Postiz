"""Run one pinned NEWS translation quality check without changing the native draft."""

from __future__ import annotations

import argparse
import json
from importlib.metadata import version
from pathlib import Path
import time

import psycopg
from cryptography.hazmat.primitives import serialization
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from max_postiz_agent.config import Settings
from max_postiz_agent.db import Database, DraftRevision, Material, serialize
from news_preview import preview_news_item
from news_translation_policy import (NewsTranslationPolicyError, PostgresNewsTranslationJournal,
                                     news_translation_role_name, open_news_article_quality,
                                     read_quality_evidence, review_news_translation,
                                     verify_c05_source_asset)
from recipe_rules_asset import C05RecipeRulesAdapter
from registry import get_current_profile
from soak_inbox import draft_pin
from soak_c05_reader import DeferredWriteVolumeAssetStore


def _dsn(path: Path) -> str:
    value = path.read_text(encoding="utf-8").strip()
    if not value or any(char in value for char in "\r\n"):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_DSN_INVALID")
    return value


def original_asset_refs(events, proof):
    """Resolve the raw inputs captured by the specific successful poll in the source proof."""
    refs = []
    for digest in proof["raw_sha256"]:
        rows = events.execute(
            "SELECT o.raw_asset_id FROM editorial_news.source_observations o "
            "JOIN editorial_news.source_poll_events p USING (instance_id,source_id,created_at) "
            "WHERE o.instance_id=%s AND o.source_id=%s AND p.poll_id=%s AND p.state_hash=%s "
            "AND p.outcome='success' AND o.raw_sha256=%s LIMIT 2",
            (proof["instance_id"], proof["source_id"], proof["poll_id"], proof["poll_state_sha256"], digest),
        ).fetchall()
        if len(rows) != 1:
            raise NewsTranslationPolicyError("NEWS_TRANSLATION_ORIGINAL_C05_REF_AMBIGUOUS")
        refs.append({"asset_id": rows[0][0], "revision": 1, "sha256": digest})
    if not refs:
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_ORIGINAL_C05_REF_MISSING")
    return refs


def _hub_snapshot(session) -> dict[str, int]:
    return {
        "drafts": session.execute(text("SELECT count(*) FROM drafts")).scalar_one(),
        "draft_revisions": session.execute(text("SELECT count(*) FROM draft_revisions")).scalar_one(),
        "approvals": session.execute(text("SELECT count(*) FROM approvals")).scalar_one(),
        "hub_approvals": session.execute(text("SELECT count(*) FROM hub_approvals")).scalar_one(),
        "dispatches": session.execute(text("SELECT count(*) FROM hub_dispatches")).scalar_one(),
    }


def review_prepared_news(*, settings_root: Path, hub_dsn_file: Path, control_dsn_file: Path,
                         events_dsn_file: Path, claim_dsn_file: Path, prepare_receipt_file: Path,
                         translation_permit_file: Path, fixture_rights_file: Path) -> dict:
    """Review one already-prepared native DraftRevision; no write path to Hub exists."""
    if version("max-postiz-agent") != "0.15.28":
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_AGENT_VERSION_MISMATCH")
    receipt = json.loads(prepare_receipt_file.read_bytes())
    permit = json.loads(translation_permit_file.read_bytes())
    fixture_rights = json.loads(fixture_rights_file.read_bytes())
    if (receipt.get("state") != "review_required" or receipt.get("profile") != "news"
            or receipt.get("publishable") is not False
            or receipt.get("instance_id") != permit.get("instance")
            or receipt.get("profile_revision") != permit.get("revision")
            or not isinstance(receipt.get("draft_id"), str)
            or type(receipt.get("draft_revision")) is not int):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_PREPARE_RECEIPT_INVALID")
    instance_id, profile_revision = permit["instance"], permit["revision"]
    if (fixture_rights.get("instance_id") != instance_id
            or fixture_rights.get("profile_revision") != profile_revision
            or fixture_rights.get("requested_use") != "full_translation"):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_FIXTURE_RIGHTS_REVISION_MISMATCH")

    control_dsn, events_dsn = _dsn(control_dsn_file), _dsn(events_dsn_file)
    claim_dsn, hub_dsn = _dsn(claim_dsn_file), _dsn(hub_dsn_file)
    from psycopg.conninfo import conninfo_to_dict

    control_id = conninfo_to_dict(control_dsn)
    events_id = conninfo_to_dict(events_dsn)
    claim_id = conninfo_to_dict(claim_dsn)
    hub_url = make_url(hub_dsn)
    identities = {
        (control_id.get("host"), control_id.get("port", "5432"), control_id.get("dbname")),
        (events_id.get("host"), events_id.get("port", "5432"), events_id.get("dbname")),
        (hub_url.host, str(hub_url.port or 5432), hub_url.database),
    }
    if (len(identities) != 3 or any(not identity[2] or not identity[2].endswith(("_fixture", "_test"))
                                    for identity in identities)
            or (claim_id.get("host"), claim_id.get("port", "5432"), claim_id.get("dbname"))
            != (events_id.get("host"), events_id.get("port", "5432"), events_id.get("dbname"))
            or claim_id.get("user") != news_translation_role_name(instance_id)):
        raise NewsTranslationPolicyError("NEWS_TRANSLATION_DATABASE_ISOLATION_INVALID")

    settings = Settings.load(settings_root)
    hub_url = hub_url.set(drivername="postgresql+psycopg")
    hub = Database(settings, hub_url.render_as_string(hide_password=False))
    try:
        with (psycopg.connect(control_dsn, connect_timeout=5) as control,
              psycopg.connect(events_dsn, connect_timeout=5) as events):
            control.execute("SET TRANSACTION READ ONLY")
            events.execute("SET TRANSACTION READ ONLY")
            profile_record = get_current_profile(control, instance_id)
            if not profile_record or profile_record["revision"] != profile_revision:
                raise NewsTranslationPolicyError("NEWS_TRANSLATION_PROFILE_REVISION_MISMATCH")
            item, source_proof = preview_news_item(events, profile_record, profile_revision,
                                                   receipt.get("observation_id"))
            source_id = source_proof["source_id"]
            source = next((row for row in profile_record["config"]["sources"]
                           if row["source_id"] == source_id), None)
            asset_ref = fixture_rights.get("source_asset_ref")
            if (source_id != fixture_rights.get("source_id")
                    or not isinstance(asset_ref, dict)
                    or asset_ref.get("sha256") != source["rights"]["license_terms_sha256"]
                    or asset_ref.get("sha256") not in source["rights"]["evidence_hashes"]):
                raise NewsTranslationPolicyError("NEWS_TRANSLATION_TERMS_ASSET_BINDING_INVALID")
            raw_refs = original_asset_refs(events, source_proof)
            material_row_id = receipt.get("material_id")
            database_material = material_row_id
            with hub.session() as session:
                session.execute(text("SET TRANSACTION READ ONLY"))
                pin = draft_pin(session, receipt["draft_id"], config_id=settings.hash)
                history = session.scalars(select(DraftRevision).where(
                    DraftRevision.draft_id == pin["draft_id"],
                    DraftRevision.revision == pin["draft_revision"])).one()
                if (pin["draft_revision"] != receipt["draft_revision"]
                        or pin["draft_content_sha256"] != receipt.get("draft_content_sha256")
                        or pin["draft_state"] != "review_pending"
                        or pin["draft"].get("checks") != ["TRANSLATION_EDITOR_REVIEW"]
                        or pin["draft"].get("decision") != "accept"
                        or pin["draft"].get("source_ids") != [material_row_id]
                        or history.payload != pin["draft"]):
                    raise NewsTranslationPolicyError("NEWS_TRANSLATION_NATIVE_DRAFT_NOT_REVIEW_ONLY")
                material_row = session.get(Material, material_row_id)
                if material_row is None or material_row.story_id != pin["story_id"]:
                    raise NewsTranslationPolicyError("NEWS_TRANSLATION_MATERIAL_BINDING_INVALID")
                native_material = serialize(material_row)
                if (native_material["source_id"] != source_id or native_material["external_id"] != item.external_id
                        or native_material["title"] != item.title or native_material["text"] != item.text
                        or native_material["url"] != item.url or native_material["language"] != item.language
                        or native_material["published_at"] != item.published_at):
                    raise NewsTranslationPolicyError("NEWS_TRANSLATION_MATERIAL_SOURCE_MISMATCH")
                native_material.update(observation_id=receipt["observation_id"], updated_at=None)
                before = _hub_snapshot(session)

            def read_current_draft():
                with hub.session() as session:
                    session.execute(text("SET TRANSACTION READ ONLY"))
                    current_pin = draft_pin(session, receipt["draft_id"], config_id=settings.hash)
                    current_revision = session.scalars(select(DraftRevision).where(
                        DraftRevision.draft_id == current_pin["draft_id"],
                        DraftRevision.revision == current_pin["draft_revision"])).one()
                    return current_pin, current_revision.payload

            def read_current_material():
                current_profile = get_current_profile(control, instance_id)
                if not current_profile or current_profile["revision"] != profile_revision:
                    return {}
                current_item, current_proof = preview_news_item(
                    events, current_profile, profile_revision, receipt["observation_id"])
                if current_item != item or current_proof != source_proof:
                    return {}
                with hub.session() as session:
                    session.execute(text("SET TRANSACTION READ ONLY"))
                    row = session.get(Material, database_material)
                    if row is None:
                        return {}
                    value = serialize(row)
                    value.update(observation_id=receipt["observation_id"], updated_at=None)
                    return value

            key_path = Path(fixture_rights["c05_key_path"]).resolve()
            c05_root = Path(fixture_rights["c05_root"]).resolve()
            if (not key_path.is_file() or not c05_root.is_dir()
                    or key_path.parent != Path(fixture_rights_file).resolve().parent
                    or c05_root.name != instance_id):
                raise NewsTranslationPolicyError("NEWS_TRANSLATION_C05_FIXTURE_PATH_INVALID")
            private_key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
            principal = {"subject": instance_id, "read_scopes": ["source", "preparation"],
                         "write_scopes": ["preparation"]}
            c05_store = DeferredWriteVolumeAssetStore(c05_root)
            try:
                c05_adapter = C05RecipeRulesAdapter(
                    c05_store, principal=principal, signer=private_key.sign,
                    verifier=private_key.public_key().verify, key_id=fixture_rights["c05_key_id"])
                verify_c05_source_asset(c05_adapter, asset_ref, expected_sha256=fixture_rights["terms_sha256"],
                                        expected_kind="source_terms")
                for source_ref in raw_refs:
                    verify_c05_source_asset(c05_adapter, source_ref, expected_sha256=source_ref["sha256"],
                                            expected_kind="source_original")
                source_asset_refs = [asset_ref, *raw_refs]
                journal = PostgresNewsTranslationJournal(lambda: psycopg.connect(claim_dsn, connect_timeout=5))
                quality_factory = open_news_article_quality(settings, profile_record["config"])
                with quality_factory() as quality:
                    result = review_news_translation(
                        profile=profile_record["config"], profile_revision=profile_revision,
                        material=native_material, draft_pin=pin, revision_payload=history.payload,
                        source_asset_refs=source_asset_refs, quality=quality, journal=journal,
                        c05_adapter=c05_adapter, read_current_draft=read_current_draft,
                        read_current_material=read_current_material, now=time.time(),
                    )
                with hub.session() as session:
                    session.execute(text("SET TRANSACTION READ ONLY"))
                    after = _hub_snapshot(session)
                    final_pin = draft_pin(session, receipt["draft_id"], config_id=settings.hash)
                if before != after or final_pin != pin:
                    raise NewsTranslationPolicyError("NEWS_TRANSLATION_HUB_MUTATION_DETECTED")
                evidence = read_quality_evidence(c05_adapter, result["evidence"]["c05"],
                                                 expected_sha256=result["evidence"]["evidence_sha256"])
                return {"contract": "news-translation-review-e8/v1", "state": result["state"],
                        "instance_id": instance_id, "profile_revision": profile_revision,
                        "observation_id": receipt["observation_id"], "draft_id": receipt["draft_id"],
                        "draft_revision": receipt["draft_revision"],
                        "draft_content_sha256": receipt["draft_content_sha256"],
                        "native_checks_preserved": result["native_checks_preserved"],
                        "c05_evidence_sha256": result["evidence"]["evidence_sha256"],
                        "c05_readback_verified": evidence["publishable"] is False,
                        "publishable": False, "approval_created": False,
                        "dispatch_created": False, "external_sends": 0}
            finally:
                c05_store.close()
    finally:
        hub.engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("settings-root", "hub-dsn-file", "control-dsn-file", "events-dsn-file",
                 "claim-dsn-file", "prepare-receipt-file", "translation-permit-file", "fixture-rights-file"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        result = review_prepared_news(
            settings_root=args.settings_root, hub_dsn_file=args.hub_dsn_file,
            control_dsn_file=args.control_dsn_file, events_dsn_file=args.events_dsn_file,
            claim_dsn_file=args.claim_dsn_file, prepare_receipt_file=args.prepare_receipt_file,
            translation_permit_file=args.translation_permit_file,
            fixture_rights_file=args.fixture_rights_file,
        )
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0 if result["state"] in {"passed_review_only", "rejected"} else 2
    except Exception as exc:
        code = getattr(exc, "code", None)
        if not isinstance(code, str) or not code.isupper() or len(code) > 96:
            code = "NEWS_TRANSLATION_REVIEW_FAILED"
        print(json.dumps({"state": "failed", "code": code}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
