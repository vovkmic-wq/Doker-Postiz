"""Stage reviewed C05 media on two native 0.15.28 variants without dispatch."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from max_postiz_agent.config import inside
from max_postiz_agent.db import Draft, Material
from max_postiz_agent.hub_models import Dispatch, Target, TargetApproval, Variant, VariantRevision
from sqlalchemy import select, text

from soak_c05_reader import open_store, read_asset
from soak_inbox import FixtureMAX, FixtureTelegram, draft_pin, require_editorial_readiness
from soak_verify_trend_media import verify
from soak_profile_evidence import parser_for


MIME_SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "video/mp4": ".mp4"}


def validate_prepared(prepared, proof, args):
    """Require the native draft to be exactly the one independently verified."""
    if (prepared.get("state") != "ready" or prepared.get("publishable") is not False
            or prepared.get("profile") != "trend-media" or proof.get("profile") != "trend-media"
            or prepared.get("instance_id") != args.instance or proof.get("instance_id") != args.instance
            or prepared.get("profile_revision") != args.profile_revision
            or proof.get("profile_revision") != args.profile_revision
            or prepared.get("draft_id") != args.draft_id
            or proof.get("draft_id") != args.draft_id
            or prepared.get("story_id") != proof.get("story_id")
            or prepared.get("material_id") != proof.get("material_id")
            or prepared.get("draft_revision") != proof.get("draft_revision")
            or prepared.get("draft_content_sha256") != proof.get("draft_content_sha256")
            or prepared.get("hour") != args.hour or proof.get("hour") != args.hour
            or not isinstance(prepared.get("observation_id"), str) or not prepared["observation_id"]
            or not isinstance(prepared.get("evidence_sha256"), str)
            or len(prepared["evidence_sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in prepared["evidence_sha256"])
            or not isinstance(proof.get("evidence_sha256"), str) or len(proof["evidence_sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in proof["evidence_sha256"])):
        raise ValueError("SOAK_TREND_PREPARED_DRAFT_MISMATCH")
    media = proof.get("media_sha256")
    asset = proof.get("media_asset_ref")
    if (not isinstance(media, list) or len(media) != 1 or not isinstance(media[0], str)
            or not isinstance(asset, dict) or asset.get("sha256") != media[0]):
        raise ValueError("SOAK_TREND_VERIFIED_ASSET_REQUIRED")
    return asset


def _media_descriptor(root, media_dir, ref, mime):
    suffix = MIME_SUFFIX.get(mime)
    digest = ref.get("sha256")
    if (not suffix or not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)):
        raise ValueError("SOAK_TREND_ASSET_BYTES_INVALID")
    root = Path(root).resolve()
    folder_part = Path(media_dir)
    if folder_part.is_absolute() or ".." in folder_part.parts:
        raise ValueError("SOAK_TREND_ASSET_PATH_INVALID")
    relative = (folder_part / (digest + suffix)).as_posix()
    lexical_folder = root / folder_part
    lexical_target = lexical_folder / (digest + suffix)
    cursor = root
    for part in (*folder_part.parts, digest + suffix):
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("SOAK_TREND_ASSET_PATH_INVALID")
    target = inside(root, relative)
    folder = inside(root, media_dir)
    if target.parent != folder or lexical_target.parent != lexical_folder:
        raise ValueError("SOAK_TREND_ASSET_PATH_INVALID")
    if any((root / Path(*folder_part.parts[:index])).is_symlink()
           for index in range(1, len(folder_part.parts) + 1)):
        raise ValueError("SOAK_TREND_ASSET_PATH_INVALID")
    return {"path": relative, "sha256": digest, "mime": mime}, target, folder


def _stage_bytes(root, media_dir, ref, head, raw):
    mime = head.get("media_type")
    if hashlib.sha256(raw).hexdigest() != ref.get("sha256"):
        raise ValueError("SOAK_TREND_ASSET_BYTES_INVALID")
    staged, target, folder = _media_descriptor(root, media_dir, ref, mime)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except FileExistsError:
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != ref["sha256"]:
            raise ValueError("SOAK_TREND_ASSET_STAGE_CONFLICT") from None
    else:
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            if os.name == "posix":
                dir_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
        except Exception:
            try:
                target.unlink()
            except OSError:
                pass
            raise
    return staged


def classify_variant_history(current, history, base_snapshot, applied_snapshot):
    """Classify one variant from exact native snapshots without permitting writes."""
    if current is None:
        return "unchanged" if not history else "conflict"
    if (not isinstance(history, list) or not history
            or any(not isinstance(row, dict) for row in history)):
        return "conflict"
    ordered = sorted(history, key=lambda row: row.get("revision", -1))
    if len(ordered) == 1:
        row = ordered[0]
        if (row.get("revision") == 1 and row.get("actor") == "editorial_core"
                and row.get("payload") == base_snapshot and current == base_snapshot):
            return "unchanged"
        return "conflict"
    if len(ordered) == 2:
        first, second = ordered
        if (first.get("revision") == 1 and first.get("actor") == "editorial_core"
                and first.get("payload") == base_snapshot
                and second.get("revision") == 2
                and second.get("actor") == "synthetic-trend-media-prepare"
                and second.get("payload") == applied_snapshot
                and current == applied_snapshot):
            return "exactly_applied"
    return "conflict"


def inspect_variant_recovery(hub, prepared, args):
    """Read-only inspection of the two-target variant mutation boundary.

    This reports exact persisted states only. It never stages files, calls native
    mutation methods, or authorizes resuming a partially completed operation.
    """
    _require_native_fixture(hub)
    proof = verify(args)
    ref = validate_prepared(prepared, proof, args)
    settings = hub.settings
    with hub.db.session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        pin = draft_pin(session, args.draft_id, config_id=settings.hash)
        require_editorial_readiness(pin)
        if (pin["draft_revision"] != proof["draft_revision"]
                or pin["draft_content_sha256"] != proof["draft_content_sha256"]):
            raise ValueError("SOAK_TREND_DRAFT_CHANGED_AFTER_REVIEW")
        draft = session.get(Draft, args.draft_id)
        materials = list(session.scalars(select(Material).where(
            Material.id.in_(pin["draft"].get("source_ids", [])))))
        sources = [{"id": item.id, "url": item.url, "source_id": item.source_id} for item in materials]
        if (not draft or len(sources) != 1
                or {item["id"] for item in sources} != set(pin["draft"].get("source_ids", []))):
            raise ValueError("SOAK_TREND_SOURCE_SCOPE_INVALID")
        targets = list(session.scalars(select(Target).where(
            Target.profile_id == draft.channel_id, Target.enabled.is_(True))))
        target_by_id = {target.id: target for target in targets}
        if set(target_by_id) != {"max", "telegram"}:
            raise ValueError("SOAK_TREND_TARGET_SCOPE_INVALID")
        for target in target_by_id.values():
            expected_destination = {"max": "-123", "telegram": "-1001234567890"}[target.id]
            if (target.platform != target.id or target.destination != expected_destination
                    or (target.id == "max" and target.route not in {"max_browser", "max_api"})
                    or (target.id == "telegram" and target.route != "telegram_api")):
                raise ValueError("SOAK_TREND_TARGET_SCOPE_INVALID")
        if (session.scalar(select(Dispatch.id).limit(1))
                or session.scalar(select(TargetApproval.variant_id).limit(1))):
            raise ValueError("SOAK_TREND_VARIANT_REQUIRES_RECONCILIATION")
        variants = list(session.scalars(select(Variant).where(Variant.draft_id == args.draft_id)))
        if any(item.target_id not in target_by_id for item in variants):
            raise ValueError("SOAK_TREND_VARIANT_REQUIRES_RECONCILIATION")
        histories = {}
        current_snapshots = {}
        if variants:
            rows = session.scalars(select(VariantRevision).where(
                VariantRevision.variant_id.in_([item.id for item in variants]))).all()
            histories = {item.id: [{"revision": row.revision, "actor": row.actor, "payload": row.payload}
                                   for row in rows if row.variant_id == item.id]
                        for item in variants}
            current_snapshots = {
                item.target_id: hub.snapshot(item, target_by_id[item.target_id]) for item in variants
            }
        existing = {item.target_id: item for item in variants}
        targets = target_by_id
        base_by_target = {}
        for target_id, target in targets.items():
            base_by_target[target_id] = {
                "variant_id": existing[target_id].id if target_id in existing else None,
                "revision": 1, "title": pin["draft"].get("title", ""),
                "body": pin["draft"]["body"], "metadata": {}, "media": [], "sources": sources,
                "source_revision": proof["draft_revision"], "config_hash": draft.config_id,
                "binding_hash": target.binding_hash, "target_id": target.id, "platform": target.platform,
                "route": target.route, "destination": target.destination,
            }

    with open_store(args.token_file) as store:
        head, raw = read_asset(store, ref, 104_857_600)
    if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
        raise ValueError("SOAK_TREND_ASSET_BYTES_INVALID")
    media_dir = settings.app["media_dir"]
    staged, media_path, _folder = _media_descriptor(settings.root, media_dir, ref, head.get("media_type"))
    if not media_path.is_file() or hashlib.sha256(media_path.read_bytes()).hexdigest() != ref["sha256"]:
        raise ValueError("SOAK_TREND_STAGED_MEDIA_MISSING")
    result = []
    for target_id in targets:
        base = base_by_target[target_id]
        ident = existing[target_id].id if target_id in existing else None
        if ident is not None:
            base["variant_id"] = ident
        applied = {**base, "revision": 2, "media": [staged], "source_revision": proof["draft_revision"],
                   "config_hash": settings.hash}
        if ident is None:
            current, history = None, []
        else:
            current = current_snapshots.get(target_id)
            history = histories.get(ident, [])
        state = classify_variant_history(current, history, base, applied)
        result.append({"target": target_id, "variant_id": ident, "state": state})
    return {"state": "inspection_only", "profile": "trend-media", "instance_id": args.instance,
            "profile_revision": args.profile_revision, "draft_id": args.draft_id,
            "draft_revision": proof["draft_revision"], "media_sha256": ref["sha256"],
            "variants": result, "approvals": 0, "dispatches": 0, "publishable": False,
            "resume_authorized": False}


def _require_native_fixture(hub):
    from importlib.metadata import version

    if (version("max-postiz-agent") != "0.15.28"
            or not isinstance(hub.publisher, FixtureMAX)
            or not isinstance(hub.routes.injected.get("telegram"), FixtureTelegram)
            or hub.settings.channel("main")["publication"]["mode"] != "review"):
        raise ValueError("SOAK_TREND_NATIVE_FIXTURE_REQUIRED")


def prepare_reviewed_variants(hub, prepared, args):
    """Verify scoped evidence, then create exactly two review-only native variants.

    This function never approves a variant, invokes a transport, or creates a
    dispatch. If a partial variant update occurs, callers must reconcile it;
    they must not retry this operation automatically.
    """
    _require_native_fixture(hub)
    proof = verify(args)
    ref = validate_prepared(prepared, proof, args)
    with hub.db.session() as session:
        pin = draft_pin(session, args.draft_id)
        require_editorial_readiness(pin)
        if (pin["draft_revision"] != proof["draft_revision"]
                or pin["draft_content_sha256"] != proof["draft_content_sha256"]):
            raise ValueError("SOAK_TREND_DRAFT_CHANGED_AFTER_REVIEW")
        draft = session.get(Draft, args.draft_id)
        materials = list(session.scalars(select(Material).where(
            Material.id.in_(pin["draft"].get("source_ids", [])))))
        expected_sources = [{"id": material.id, "url": material.url, "source_id": material.source_id}
                            for material in materials]
        if (not draft or len(expected_sources) != 1
                or {item["id"] for item in expected_sources} != set(pin["draft"].get("source_ids", []))):
            raise ValueError("SOAK_TREND_SOURCE_SCOPE_INVALID")
        prior = session.scalar(select(Variant.id).where(Variant.draft_id == args.draft_id).limit(1))
        any_dispatch = session.scalar(select(Dispatch.id).limit(1))
        any_approval = session.scalar(select(TargetApproval.variant_id).limit(1))
        targets = list(session.scalars(select(Target).where(
            Target.profile_id == draft.channel_id, Target.enabled.is_(True))))
        if prior or any_dispatch or any_approval:
            raise ValueError("SOAK_TREND_VARIANT_REQUIRES_RECONCILIATION")
        target_by_id = {target.id: target for target in targets}
        if set(target_by_id) != {"max", "telegram"}:
            raise ValueError("SOAK_TREND_TARGET_SCOPE_INVALID")
        for target in target_by_id.values():
            expected_destination = {"max": "-123", "telegram": "-1001234567890"}[target.id]
            if (target.platform != target.id or target.destination != expected_destination
                    or (target.id == "max" and target.route not in {"max_browser", "max_api"})
                    or (target.id == "telegram" and target.route != "telegram_api")):
                raise ValueError("SOAK_TREND_TARGET_SCOPE_INVALID")

    with open_store(args.token_file) as store:
        head, raw = read_asset(store, ref, 104_857_600)
    media_dir = hub.settings.app["media_dir"]
    staged = _stage_bytes(hub.settings.root, media_dir, ref, head, raw)
    variants = hub.make_variants(args.draft_id)
    if len(variants) != 2 or len(set(variants)) != 2:
        raise ValueError("SOAK_TREND_VARIANT_COUNT_INVALID")
    result = []
    for ident in variants:
        with hub.db.session() as session:
            variant = session.get(Variant, ident)
            target = session.get(Target, variant.target_id) if variant else None
            if (not variant or not target or target.id not in target_by_id
                    or variant.source_revision != proof["draft_revision"]
                    or variant.title != pin["draft"].get("title", "")
                    or variant.body != pin["draft"]["body"]
                    or variant.sources != expected_sources):
                raise ValueError("SOAK_TREND_VARIANT_SCOPE_INVALID")
            checked = hub.check_media([staged], target)
            if checked != [staged]:
                raise ValueError("SOAK_TREND_MEDIA_CHECK_MISMATCH")
            expected_revision = variant.revision
            target_id = target.id
        updated = hub.revise_variant(ident, expected_revision, pin["draft"]["body"],
                                     title=pin["draft"].get("title", ""), media=[staged],
                                     actor="synthetic-trend-media-prepare")
        if (updated.get("revision") != expected_revision + 1 or updated.get("media") != [staged]
                or updated.get("state") != "review_pending"):
            raise ValueError("SOAK_TREND_VARIANT_REVISION_INVALID")
        result.append({"target": target_id, "variant_id": ident, "revision": updated["revision"],
                       "media_sha256": ref["sha256"], "state": updated["state"]})

    with hub.db.session() as session:
        if (session.scalar(select(Dispatch.id).limit(1))
                or session.scalar(select(TargetApproval.variant_id).limit(1))):
            raise ValueError("SOAK_TREND_UNEXPECTED_DISPATCH_OR_APPROVAL")
        for item in result:
            current = session.get(Variant, item["variant_id"])
            target = session.get(Target, current.target_id) if current else None
            history = hub.snapshot(current, target) if current and target else None
            if (not history or current.state != "review_pending" or current.revision != item["revision"]
                    or history["source_revision"] != proof["draft_revision"]
                    or history["title"] != pin["draft"].get("title", "")
                    or history["body"] != pin["draft"]["body"]
                    or history["sources"] != expected_sources
                    or history["config_hash"] != hub.settings.hash
                    or history["binding_hash"] != target.binding_hash
                    or history["target_id"] != item["target"]
                    or [m["sha256"] for m in history["media"]] != [ref["sha256"]]):
                raise ValueError("SOAK_TREND_VARIANT_READBACK_FAILED")
    return {"state": "review_pending", "profile": "trend-media", "instance_id": args.instance,
            "profile_revision": args.profile_revision, "selection_id": args.selection_id,
            "job_id": args.job_id, "draft_id": args.draft_id, "draft_revision": proof["draft_revision"],
            "draft_content_sha256": proof["draft_content_sha256"], "evidence_sha256": proof["evidence_sha256"],
            "media_sha256": ref["sha256"], "variants": result, "approvals": 0, "dispatches": 0,
            "publishable": False}


def main():
    parser = parser_for("trend-media", ("selection-id", "job-id"),
                       ("trend-dsn-file", "jobs-dsn-file", "token-file", "review-ref-file"))
    parser.add_argument("--root", required=True, type=Path,
                        help="The exact isolated Hub settings root; must match --settings-root.")
    parser.add_argument("--inbox-dir", required=True, type=Path)
    parser.add_argument("--prepared-file", required=True, type=Path,
                        help="Private JSON receipt returned by native prepare_item.")
    parser.add_argument("--inspect-only", action="store_true",
                        help="Classify existing native revisions read-only; never resume preparation.")
    args = parser.parse_args()
    try:
        path = args.prepared_file
        if path.is_symlink() or not path.is_file():
            raise ValueError("SOAK_TREND_PREPARED_RECEIPT_REQUIRED")
        if os.name == "posix" and path.stat().st_mode & 0o077:
            raise ValueError("SOAK_TREND_PREPARED_RECEIPT_PERMISSIONS_INVALID")
        if args.root.resolve() != args.settings_root.resolve():
            raise ValueError("SOAK_TREND_SETTINGS_ROOT_MISMATCH")
        prepared = json.loads(path.read_bytes())
        from soak_dispatch import open_fixture_hub

        with open_fixture_hub(args.root, args.hub_dsn_file, args.inbox_dir, profile="trend-media",
                              read_only=args.inspect_only) as (hub, _inboxes):
            operation = inspect_variant_recovery if args.inspect_only else prepare_reviewed_variants
            receipt = operation(hub, prepared, args)
        print(json.dumps(receipt, sort_keys=True, allow_nan=False))
        return 0
    except Exception as error:
        code = getattr(error, "code", None)
        if (not isinstance(code, str) and isinstance(error, ValueError)
                and str(error).startswith("SOAK_")):
            code = str(error)
        if (not isinstance(code, str) or not code.replace("_", "").isalnum()
                or not code.isupper() or len(code) > 96):
            code = "SOAK_TREND_VARIANT_PREPARATION_FAILED"
        print(json.dumps({"state": "failed", "code": code}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
