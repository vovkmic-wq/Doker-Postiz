"""Prepare one durable, review-only image job from an exact synthetic selection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from max_postiz_agent.config import fingerprint

from comfy_image_workflow_verifier import ComfyImageWorkflowVerifier, load_pin
from media_generation_store import _canonical as _store_canonical
from media_generation_store import load_job, prepare_job
from registry import apply_profile_command, get_current_profile
from synthetic_trend_fixture import FIXTURE_ROOT, fixture_hashes
from trend_store import load_score_snapshot, load_selection_receipt, replay_score_snapshot, replay_selection


EXPECTED_TOPIC_ID = "topic-glass-gardens-v1"
EXPECTED_TOPIC_LABEL = "Fictional glass gardens"
EXPECTED_MODEL_ID = "sd15-emaonly-fixture"
EXPECTED_LICENSE_SHA256 = "be351ebe7ac01bcdbb018639aadcfd38f136b7dc3f2a3d4d3a24db51d1b210ef"
EXPECTED_MODEL_CARD_SHA256 = "2079161f9df7524bd9eca5e53ff5911271b8551e0f868b7b5a92b84776df28a3"
EXPECTED_MODEL_SHA256 = "6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _read_bounded(path: Path, limit: int = 65536) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("TREND_GENERATION_INPUT_INVALID")
    return path.read_bytes()


def _verify_local_terms(fixture_root: Path) -> dict[str, str]:
    original = _read_bounded(fixture_root / "original.md")
    terms = _read_bounded(fixture_root / "terms.md")
    generation_terms = _read_bounded(fixture_root / "generation-terms.md")
    expected = fixture_hashes()
    if (_sha(original) != expected["original.md"] or _sha(terms) != expected["terms.md"]
            or b"fictional" not in original.lower()
            or b"private local media qa" not in terms.lower()
            or b"may not be posted" not in terms.lower()
            or b"permits using that original as a text prompt" not in generation_terms.lower()
            or b"no output may be posted" not in generation_terms.lower()
            or b"publication stays disabled" not in generation_terms.lower()
            or expected["original.md"].encode("ascii") not in generation_terms):
        raise ValueError("TREND_GENERATION_TERMS_UNVERIFIED")
    return {"original_sha256": _sha(original), "terms_sha256": _sha(terms),
            "generation_terms_sha256": _sha(generation_terms),
            "rights_evidence_sha256": _sha(original + b"\0" + terms)}


def _verify_model_evidence(*, pin_path: Path, workflow_path: Path,
                           license_path: Path, model_card_path: Path) -> tuple[dict, dict, dict[str, str]]:
    pin = load_pin(pin_path)
    workflow = json.loads(_read_bounded(workflow_path, 256 * 1024))
    license_bytes = _read_bounded(license_path, 256 * 1024)
    model_card = _read_bounded(model_card_path, 256 * 1024)
    hashes = {"license_sha256": _sha(license_bytes), "model_card_sha256": _sha(model_card)}
    if (pin.model_id != EXPECTED_MODEL_ID or pin.model_sha256 != EXPECTED_MODEL_SHA256
            or fingerprint(workflow) != pin.workflow_sha256
            or hashes["license_sha256"] != EXPECTED_LICENSE_SHA256
            or hashes["model_card_sha256"] != EXPECTED_MODEL_CARD_SHA256
            or b"CreativeML Open RAIL-M" not in license_bytes
            or b"CreativeML OpenRAIL M" not in model_card):
        raise ValueError("TREND_GENERATION_MODEL_EVIDENCE_UNVERIFIED")
    verifier = ComfyImageWorkflowVerifier(Path("."), pin)
    if verifier.verify_image_workflow(workflow) is not True:
        raise ValueError("TREND_GENERATION_WORKFLOW_UNVERIFIED")
    return pin, workflow, hashes


def _verify_prepared_backend(editorial_root: Path, pin, expected_workflow: dict[str, Any]) -> str:
    import max_postiz_agent
    from max_postiz_agent.comfy import ComfyUI
    from max_postiz_agent.config import Settings

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise ValueError("TREND_GENERATION_PINNED_VERSION_REQUIRED")
    settings = Settings.load(editorial_root.resolve(strict=True))
    old_endpoint = os.environ.get("COMFYUI_BASE_URL")
    os.environ["COMFYUI_BASE_URL"] = "http://comfyui:8188"
    backend = ComfyUI(settings)
    try:
        actual = backend.configuration()
        if (backend.base_url != "http://comfyui:8188"
                or actual != expected_workflow
                or fingerprint(actual) != pin.workflow_sha256
                or settings.app.get("video", {}).get("workflow_sha256") != pin.workflow_sha256):
            raise ValueError("TREND_GENERATION_BACKEND_BINDING_INVALID")
        scene = {"prompt": "fictional private test", "negative_prompt": "", "duration_seconds": 1}
        prepared = backend.prepare(scene, 1)
        bindings = settings.app.get("video", {}).get("bindings")
        expected_bindings = {("2", "text", "positive"), ("3", "text", "negative"),
                             ("5", "seed", "seed")}
        if (not isinstance(bindings, list)
                or {(item.get("node"), item.get("input"), item.get("value"))
                    for item in bindings if isinstance(item, dict)} != expected_bindings
                or prepared["2"]["inputs"]["text"] != scene["prompt"]
                or prepared["3"]["inputs"]["text"] != scene["negative_prompt"]
                or prepared["5"]["inputs"]["seed"] != 1):
            raise ValueError("TREND_GENERATION_BACKEND_BINDING_INVALID")
        return backend.binding_hash
    finally:
        backend.client.close()
        if old_endpoint is None:
            os.environ.pop("COMFYUI_BASE_URL", None)
        else:
            os.environ["COMFYUI_BASE_URL"] = old_endpoint


def _selection_binding(connection, *, instance_id: str, selection_id: str,
                       fixture_root: Path) -> dict[str, Any]:
    fixture = _verify_local_terms(fixture_root)
    return _read_replayed_selection(connection, instance_id=instance_id, selection_id=selection_id,
                                    source=fixture, topic_id=EXPECTED_TOPIC_ID,
                                    topic_label=EXPECTED_TOPIC_LABEL)


def _read_replayed_selection(connection, *, instance_id: str, selection_id: str,
                             source: dict[str, str], topic_id: str, topic_label: str) -> dict[str, Any]:
    """Reproduce stored receipts using an explicitly verified source binding."""
    receipt = load_selection_receipt(connection, instance_id=instance_id,
                                     selection_id=selection_id)
    replay = replay_selection(connection, instance_id=instance_id,
                              selection_id=selection_id)
    selected = receipt.get("selection", {}).get("selected")
    if (not replay.get("matches_recorded") or not isinstance(selected, list) or len(selected) != 1
            or selected[0].get("topic_id") != topic_id
            or selected[0].get("topic_label") != topic_label):
        raise ValueError("TREND_GENERATION_SELECTION_UNVERIFIED")
    score_id = selected[0].get("snapshot_id")
    score = load_score_snapshot(connection, instance_id=instance_id, snapshot_id=score_id)
    score_replay = replay_score_snapshot(connection, instance_id=instance_id,
                                         snapshot_id=score_id)
    provenance = score.get("score", {}).get("provenance")
    observations = score.get("score", {}).get("observation_ids")
    if (not score_replay.get("matches_recorded") or not isinstance(provenance, list)
            or len(provenance) != 3 or not isinstance(observations, list) or len(observations) != 3
            or any(row.get("content_sha256") != source["original_sha256"]
                   or row.get("terms_sha256") != source["terms_sha256"]
                   or row.get("rights_evidence_sha256") != source["rights_evidence_sha256"]
                   or not row.get("source_url", "").endswith(".fixture.invalid/synthetic-only")
                   for row in provenance)):
        raise ValueError("TREND_GENERATION_SOURCE_BINDING_INVALID")
    profile_revision = score.get("policy", {}).get("profile_revision")
    if (not isinstance(profile_revision, str) or
            receipt.get("policy", {}).get("profile_revision") != profile_revision):
        raise ValueError("TREND_GENERATION_PROFILE_REVISION_INVALID")
    return {"receipt": receipt, "selection": selected[0], "score": score,
            "source": source, "profile_revision": profile_revision,
            "selection_receipt_sha256": _sha(_canonical(receipt)),
            "score_receipt_sha256": _sha(_canonical(score)),
            "observation_ids": observations,
            "publisher_evidence_sha256": sorted(row["publisher_group_evidence_sha256"]
                                                  for row in provenance)}


def _grant_isolated_media_role(admin_connection, runtime_connection) -> None:
    """Grant one nonprivileged fixture role the minimum journal operations."""
    from psycopg import sql

    role = runtime_connection.info.user
    if not role or role == admin_connection.info.user:
        raise ValueError("TREND_GENERATION_RUNTIME_ROLE_INVALID")
    with admin_connection.cursor() as cursor:
        cursor.execute("SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls "
                       "FROM pg_roles WHERE rolname=%s", (role,))
        flags = cursor.fetchone()
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r "
                       "ON r.oid=m.member WHERE r.rolname=%s)", (role,))
        inherited = cursor.fetchone()[0]
        if flags is None or any(flags) or inherited:
            raise ValueError("TREND_GENERATION_RUNTIME_ROLE_PRIVILEGED")
        cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA editorial_media TO {}")
                       .format(sql.Identifier(role)))
        cursor.execute(sql.SQL("GRANT SELECT ON editorial_media.schema_meta TO {}")
                       .format(sql.Identifier(role)))
        cursor.execute(sql.SQL("GRANT SELECT,INSERT ON editorial_media.generation_jobs TO {}")
                       .format(sql.Identifier(role)))
        cursor.execute(sql.SQL(
            "GRANT UPDATE(state,remote_job_id,result,revision,updated_at) "
            "ON editorial_media.generation_jobs TO {}"
        ).format(sql.Identifier(role)))
        cursor.execute(sql.SQL("GRANT SELECT,INSERT ON editorial_media.generation_events TO {}")
                       .format(sql.Identifier(role)))


def build_snapshot(*, instance_id: str, request_id: str, selection_binding: dict[str, Any],
                   pin, workflow: dict[str, Any], backend_binding_sha256: str,
                   model_evidence: dict[str, str], generation_profile_revision: str,
                   now: datetime) -> dict[str, Any]:
    """Create a bounded image request tied to the exact selection and private-only terms."""
    if (importlib.metadata.version("max-postiz-agent") != "0.15.28"
            or not isinstance(instance_id, str) or not instance_id.startswith("trend-synthetic-")
            or not request_id.startswith("trend-glass-")):
        raise ValueError("TREND_GENERATION_RUNTIME_OR_SCOPE_INVALID")
    if (fingerprint(workflow) != pin.workflow_sha256
            or not isinstance(backend_binding_sha256, str)
            or len(backend_binding_sha256) != 64
            or not isinstance(generation_profile_revision, str)
            or len(generation_profile_revision) != 71
            or not generation_profile_revision.startswith("sha256:")):
        raise ValueError("TREND_GENERATION_BACKEND_BINDING_INVALID")
    selection = selection_binding["selection"]
    parameters = {
        "binding_version": "synthetic-trend-generation-v1",
        "selection_id": selection_binding["receipt"]["selection_id"],
        "selection_receipt_sha256": selection_binding["selection_receipt_sha256"],
        "score_snapshot_id": selection["snapshot_id"],
        "score_receipt_sha256": selection_binding["score_receipt_sha256"],
        "selection_profile_revision": selection_binding["profile_revision"],
        "profile_revision": generation_profile_revision,
        "topic_id": selection["topic_id"], "topic_label": selection["topic_label"],
        "observation_ids": selection_binding["observation_ids"],
        "publisher_evidence_sha256": selection_binding["publisher_evidence_sha256"],
        "source_original_sha256": selection_binding["source"]["original_sha256"],
        "source_terms_sha256": selection_binding["source"]["terms_sha256"],
        "generation_terms_sha256": selection_binding["source"]["generation_terms_sha256"],
        "source_rights_evidence_sha256": selection_binding["source"]["rights_evidence_sha256"],
        "source_use": "private_local_generation_and_visual_qa_only",
        "source_external_distribution_authorized": False,
        "model_license_sha256": model_evidence["license_sha256"],
        "model_card_sha256": model_evidence["model_card_sha256"],
        "model_external_output_rights": "unknown",
        "publishable": False, "qa_status": "pending", "rights_status": "unknown",
    }
    seed_material = "\0".join((instance_id, request_id, parameters["selection_id"],
                               pin.workflow_sha256, pin.model_sha256)).encode("utf-8")
    seed = int(hashlib.sha256(seed_material).hexdigest()[:16], 16) & (2**63 - 1)
    now = now.astimezone(UTC)
    return {
        "prompt": ("Square editorial illustration of fictional glass gardens: delicate "
                   "translucent glass plants in an imagined greenhouse, softly lit, "
                   "botanical composition, clearly fantastical, no text or logos."),
        "negative_prompt": "text, letters, logo, watermark, labels, people, real-world claim",
        "workflow_sha256": pin.workflow_sha256,
        "backend_binding_sha256": backend_binding_sha256,
        "model_id": pin.model_id,
        "model_sha256": pin.model_sha256,
        "media_kind": "image",
        "seed": seed,
        "parameters": parameters,
        "deadline": now + timedelta(hours=12),
        "budget_limit": {"amount": "0", "currency": "RUB"},
        "estimated_cost": {"amount": "0", "currency": "RUB"},
    }


def prepare_selected_job(*, trend_connection, jobs_connection, jobs_admin_connection,
                         control_connection, instance_id: str, selection_id: str, request_id: str,
                         editorial_root: Path, pin_path: Path, workflow_path: Path,
                         license_path: Path, model_card_path: Path,
                         fixture_root: Path = FIXTURE_ROOT,
                         now: datetime | None = None) -> dict[str, Any]:
    """Verify exact inputs, initialize only an isolated job DB and append one prepared job."""
    if importlib.metadata.version("max-postiz-agent") != "0.15.28":
        raise ValueError("TREND_GENERATION_PINNED_VERSION_REQUIRED")
    for connection in (trend_connection, jobs_connection, jobs_admin_connection, control_connection):
        if not connection.info.dbname.endswith(("_fixture", "_test")):
            raise ValueError("TREND_GENERATION_DATABASE_NOT_DISPOSABLE")
    if (trend_connection.info.dbname == jobs_connection.info.dbname
            or jobs_admin_connection.info.dbname != jobs_connection.info.dbname
            or control_connection.info.dbname != jobs_connection.info.dbname):
        raise ValueError("TREND_GENERATION_DATABASE_SCOPE_INVALID")
    binding = _selection_binding(trend_connection, instance_id=instance_id,
                                 selection_id=selection_id, fixture_root=fixture_root)
    pin, workflow, evidence = _verify_model_evidence(
        pin_path=pin_path, workflow_path=workflow_path,
        license_path=license_path, model_card_path=model_card_path)
    backend_binding_sha256 = _verify_prepared_backend(editorial_root, pin, workflow)
    # Admin connection initializes only the journal schema in the disposable clone.
    from media_generation_store import initialize
    initialize(jobs_admin_connection)
    with jobs_admin_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM editorial_media.generation_jobs WHERE instance_id<>%s",
                       (instance_id,))
        if cursor.fetchone()[0]:
            raise ValueError("TREND_GENERATION_JOB_DATABASE_HAS_FOREIGN_ROWS")
    _grant_isolated_media_role(jobs_admin_connection, jobs_connection)
    generation_revision = enable_private_image_generation(
        jobs_admin_connection, readback_connection=control_connection, instance_id=instance_id,
        expected_source=binding["source"], selection_id=selection_id)
    snapshot = build_snapshot(instance_id=instance_id, request_id=request_id,
                              selection_binding=binding, pin=pin, workflow=workflow,
                              backend_binding_sha256=backend_binding_sha256,
                              model_evidence=evidence,
                              generation_profile_revision=generation_revision,
                              now=now or datetime.now(UTC))
    prepared_at = now or datetime.now(UTC)
    result = prepare_job(jobs_connection, instance_id=instance_id,
                         request_id=request_id, snapshot=snapshot, now=prepared_at)
    persisted = load_job(jobs_connection, instance_id=instance_id, request_id=request_id)
    expected_request_sha256 = hashlib.sha256(
        _store_canonical(persisted["snapshot"]).encode("utf-8")
    ).hexdigest() if persisted else None
    if (persisted is None or persisted["state"] != "prepared"
            or persisted["request_sha256"] != expected_request_sha256
            or persisted["snapshot"].get("parameters") != snapshot["parameters"]
            or persisted["snapshot"].get("workflow_sha256") != snapshot["workflow_sha256"]
            or persisted["snapshot"].get("backend_binding_sha256") != snapshot["backend_binding_sha256"]):
        raise ValueError("TREND_GENERATION_JOB_READBACK_MISMATCH")
    return {"schema": "synthetic-trend-generation-job/v1", "state": "prepared",
            "instance_id": instance_id, "request_id": request_id,
            "request_sha256": persisted["request_sha256"],
            "selection_id": selection_id,
            "score_snapshot_id": binding["selection"]["snapshot_id"],
            "profile_revision": binding["profile_revision"],
            "generation_profile_revision": generation_revision,
            "model_id": pin.model_id, "model_sha256": pin.model_sha256,
            "workflow_sha256": pin.workflow_sha256,
            "backend_binding_sha256": backend_binding_sha256,
            "source_hashes": binding["source"], "model_evidence_hashes": evidence,
            "persist_result": result["result"], "publishable": False,
            "external_sends": 0}


def enable_private_image_generation(admin_connection, *, readback_connection,
                                    instance_id: str,
                                    expected_source: dict[str, str],
                                    selection_id: str) -> str:
    """Apply the exact fixture revision with admin authority; verify it via runtime role."""
    current = get_current_profile(admin_connection, instance_id)
    if not current:
        raise ValueError("TREND_GENERATION_PROFILE_NOT_FOUND")
    config = json.loads(json.dumps(current["config"], ensure_ascii=False))
    options = config.get("profile_options", {})
    sources = config.get("sources")
    publisher_manifest = json.loads(_read_bounded(FIXTURE_ROOT / "publishers.json"))
    expected_sources = {item["source_id"]: item for item in publisher_manifest["publisher_records"]}
    expected_groups = {
        item["source_id"]: _sha(_read_bounded(FIXTURE_ROOT / item["record_file"]))
        for item in publisher_manifest["publisher_records"]
    }
    if (config.get("profile") != "trend-media" or config.get("state") != "paused"
            or config.get("approval") != {"mode": "manual"}
            or config.get("publication", {}).get("targets") != []
            or config.get("topics", {}).get("include") != [EXPECTED_TOPIC_LABEL]
            or options.get("synthetic_fixture_only") is not True
            or options.get("synthetic_fixture_original_sha256") != expected_source["original_sha256"]
            or options.get("synthetic_fixture_terms_sha256") != expected_source["terms_sha256"]
            or options.get("synthetic_generation_terms_sha256") not in {
                None, expected_source["generation_terms_sha256"]
            }
            or not isinstance(sources, list) or len(sources) != 3
            or {source.get("source_id") for source in sources} != set(expected_sources)
            or any(source.get("enabled") is not False
                   or source.get("rights", {}).get("status") != "verified"
                   or source.get("rights", {}).get("allowed_uses") != ["summary"]
                   or expected_source["terms_sha256"] not in source.get("rights", {}).get("evidence_hashes", [])
                   or expected_source["original_sha256"] not in source.get("rights", {}).get("evidence_hashes", [])
                   or source.get("publisher_group_evidence_hash") != expected_groups.get(source.get("source_id"))
                   or source.get("publisher_group_evidence_hash") not in source.get("rights", {}).get("evidence_hashes", [])
                   or not source.get("url", "").endswith(".fixture.invalid/synthetic-only")
                   for source in sources)
            or config.get("media", {}).get("video_generation_enabled") is not False
            or config.get("media", {}).get("mode") != "generated"):
        raise ValueError("TREND_GENERATION_PROFILE_SCOPE_INVALID")
    if config["media"].get("image_generation_enabled") is True:
        if (options.get("synthetic_generation_terms_sha256") != expected_source["generation_terms_sha256"]
                or any(expected_source["generation_terms_sha256"] not in source["rights"]["evidence_hashes"]
                       for source in sources)):
            raise ValueError("TREND_GENERATION_PROFILE_SCOPE_INVALID")
        runtime_profile = get_current_profile(readback_connection, instance_id)
        if not runtime_profile or runtime_profile["revision"] != current["revision"]:
            raise ValueError("TREND_GENERATION_PROFILE_READBACK_MISMATCH")
        return current["revision"]
    config["media"]["image_generation_enabled"] = True
    config["profile_options"]["synthetic_generation_terms_sha256"] = expected_source["generation_terms_sha256"]
    for source in config["sources"]:
        source["rights"]["evidence_hashes"] = sorted(set(source["rights"]["evidence_hashes"])
                                                        | {expected_source["generation_terms_sha256"]})
    command_id = str(uuid5(NAMESPACE_URL,
                           f"e7-synthetic-image:{instance_id}:{selection_id}"))
    result = apply_profile_command(
        admin_connection, command_id=command_id, actor="e7-synthetic-image-test",
        config=config, expected_revision=current["revision"])
    updated = get_current_profile(admin_connection, instance_id)
    if (not updated or updated["revision"] != result["revision"]
            or updated["config"] != config
            or updated["config"]["state"] != "paused"
            or updated["config"]["approval"] != {"mode": "manual"}
            or updated["config"]["publication"]["targets"] != []):
        raise ValueError("TREND_GENERATION_PROFILE_READBACK_MISMATCH")
    runtime_profile = get_current_profile(readback_connection, instance_id)
    if (not runtime_profile or runtime_profile["revision"] != updated["revision"]
            or runtime_profile["config"] != updated["config"]):
        raise ValueError("TREND_GENERATION_PROFILE_READBACK_MISMATCH")
    return updated["revision"]


def _dsn(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
        raise ValueError("TREND_GENERATION_DSN_FILE_INVALID")
    value = path.read_text(encoding="utf-8").strip()
    if not value or "\n" in value or "\r" in value:
        raise ValueError("TREND_GENERATION_DSN_FILE_INVALID")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance-id", required=True)
    parser.add_argument("--selection-id", required=True)
    parser.add_argument("--trend-dsn-file", type=Path, required=True)
    parser.add_argument("--control-dsn-file", type=Path, required=True)
    parser.add_argument("--jobs-dsn-file", type=Path, required=True)
    parser.add_argument("--jobs-admin-dsn-file", type=Path, required=True)
    parser.add_argument("--control-database", required=True)
    parser.add_argument("--trend-database", required=True)
    parser.add_argument("--editorial-root", type=Path, required=True)
    parser.add_argument("--pin", type=Path, required=True)
    parser.add_argument("--workflow", type=Path, required=True)
    parser.add_argument("--model-license", type=Path, required=True)
    parser.add_argument("--model-card", type=Path, required=True)
    args = parser.parse_args(argv)
    selection_suffix = args.selection_id.removeprefix("selection-")
    request_id = "trend-glass-" + selection_suffix
    try:
        import psycopg
        from psycopg.conninfo import make_conninfo

        if importlib.metadata.version("max-postiz-agent") != "0.15.28":
            raise ValueError("TREND_GENERATION_PINNED_VERSION_REQUIRED")
        control_dsn = make_conninfo(_dsn(args.control_dsn_file), dbname=args.control_database)
        trend_dsn = make_conninfo(_dsn(args.trend_dsn_file), dbname=args.trend_database)
        jobs_dsn = make_conninfo(_dsn(args.jobs_dsn_file), dbname=args.control_database)
        jobs_admin_dsn = make_conninfo(_dsn(args.jobs_admin_dsn_file), dbname=args.control_database)
        with (psycopg.connect(trend_dsn, autocommit=True) as trend,
              psycopg.connect(control_dsn, autocommit=True) as control,
              psycopg.connect(jobs_dsn, autocommit=True) as jobs,
              psycopg.connect(jobs_admin_dsn, autocommit=True) as jobs_admin):
            trend.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            trend.execute("SET statement_timeout='15000ms'")
            receipt = prepare_selected_job(
                trend_connection=trend, control_connection=control,
                jobs_connection=jobs, jobs_admin_connection=jobs_admin,
                instance_id=args.instance_id, selection_id=args.selection_id,
                request_id=request_id, editorial_root=args.editorial_root,
                pin_path=args.pin, workflow_path=args.workflow,
                license_path=args.model_license, model_card_path=args.model_card)
        print(json.dumps(receipt, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")), flush=True)
        return 0
    except Exception as exc:
        code = getattr(exc, "code", None)
        message = str(exc)
        if (not isinstance(code, str) or not code.isupper() or not code.replace("_", "").isalnum()):
            code = message if len(message) <= 64 and message.isupper() and message.replace("_", "").isalnum() else None
        if not isinstance(code, str):
            code = "TREND_GENERATION_PREPARE_FAILED"
        print(json.dumps({"state": "failed", "code": code}, separators=(",", ":")), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
