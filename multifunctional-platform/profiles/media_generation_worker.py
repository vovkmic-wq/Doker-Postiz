"""One-job E7 worker: durable Comfy state, S06 persistence and isolated byte QA."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import psycopg
from jsonschema import Draft202012Validator, FormatChecker

import media_generation_store as generation_store
from generated_media_c05_qa import GeneratedMediaC05QAError, persist_and_inspect
from media_generation_runner import MediaGenerationRunner, MediaGenerationRunnerError
from media_qa_http_client import MediaQAHTTPError, client_from_environment
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient


_ID = re.compile(r"^[a-z][a-z0-9-]{2,47}$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_IMAGE_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg"}
_PRINCIPAL = {"subject": "media-generation-worker", "read_scopes": ["preparation"],
              "write_scopes": ["preparation"]}


def _read_secret(env_name: str) -> str:
    value = os.environ.get(env_name)
    if not value:
        raise ValueError("MEDIA_WORKER_SECRET_INVALID")
    path = Path(value)
    if path.is_symlink() or not path.is_file():
        raise ValueError("MEDIA_WORKER_SECRET_INVALID")
    secret = path.read_text(encoding="utf-8").strip()
    if not secret or any(char.isspace() for char in secret):
        raise ValueError("MEDIA_WORKER_SECRET_INVALID")
    return secret


def _read_output(output_dir: Path, result: dict[str, Any]) -> tuple[bytes, int, int]:
    media_type = result.get("media_type")
    extension = _IMAGE_EXTENSIONS.get(media_type)
    if extension is None:
        raise ValueError("MEDIA_WORKER_MEDIA_KIND_UNSUPPORTED")
    asset_id = result.get("asset_id")
    if not isinstance(asset_id, str) or not _REQUEST_ID.fullmatch(asset_id):
        raise ValueError("MEDIA_WORKER_ASSET_ID_INVALID")
    path = output_dir / (asset_id + extension)
    try:
        import io

        if not output_dir.is_absolute() or any(parent.is_symlink() for parent in (output_dir, *output_dir.parents)):
            raise ValueError
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_size != result.get("byte_length")
                    or not 1 <= info.st_size <= 10 * 1024 * 1024):
                raise ValueError
            content = stream.read(10 * 1024 * 1024 + 1)
        if len(content) != info.st_size or hashlib.sha256(content).hexdigest() != result.get("sha256"):
            raise ValueError
        from PIL import Image

        with Image.open(io.BytesIO(content)) as image:
            if Image.MIME.get(image.format) != media_type:
                raise ValueError
            width, height = image.size
            if not 1 <= width * height <= 40_000_000:
                raise ValueError
            image.verify()
        return content, width, height
    except Exception:
        raise ValueError("MEDIA_WORKER_OUTPUT_INVALID") from None


def process_completed_job(
    *, connection,
    instance_id: str,
    request_id: str,
    output_dir: Path,
    c05_store,
    qa_executor: Callable[[dict[str, Any], bytes, int, int], dict[str, Any]],
    validate_contract: Callable[[dict[str, Any]], None],
    now: datetime,
) -> dict[str, Any]:
    """Persist a durable completed image and append review-only C05/QA evidence."""
    job = generation_store.load_job(connection, instance_id=instance_id, request_id=request_id)
    if job is None:
        raise ValueError("MEDIA_JOB_NOT_FOUND")
    if job.get("state") != "completed" or not isinstance(job.get("result"), dict):
        return {"state": job.get("state"), "result": "not_ready", "request_id": request_id}
    if any(isinstance(event.get("payload"), dict)
           and "media_qa" in event["payload"]
           for event in generation_store.load_events(
               connection, instance_id=instance_id, request_id=request_id)):
        return {"state": "completed", "result": "media_qa_already_recorded",
                "request_id": request_id, "publishable": False}
    result = job["result"]
    if result.get("publishable") is not False or result.get("rights_status") != "unknown" or result.get("qa_status") != "pending":
        raise ValueError("MEDIA_WORKER_RESULT_NOT_REVIEW_ONLY")
    content, width, height = _read_output(output_dir, result)
    receipt = persist_and_inspect(
        c05_store, _PRINCIPAL, content, instance_id=instance_id, request_id=request_id,
        width=width, height=height, validate_contract=validate_contract,
        qa_executor=qa_executor,
    )
    event = generation_store.record_media_qa(
        connection, instance_id=instance_id, request_id=request_id,
        c05_record=receipt["c05_record"], qa_result=receipt["qa_result"],
        validate_contract=validate_contract, now=now,
    )
    adapted = receipt["adapted"]
    return {"state": event["state"], "result": "media_qa_recorded",
            "request_id": request_id, "revision": event["revision"],
            "asset_ref": receipt["asset_ref"],
            "evidence_sha256": adapted["evidence_sha256"],
            "publishable": False, "rights": "unknown", "qa": "pending"}


def _validate_media_asset(value: dict[str, Any]) -> None:
    root = Path(os.environ.get("PLATFORM_CONTRACT_ROOT", "/opt/contracts/platform-v1"))
    schema_document = json.loads((root / "schemas.json").read_text(encoding="utf-8"))
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    canonical = json.dumps(schema_document, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False).encode("utf-8")
    if hashlib.sha256(canonical).hexdigest() != manifest.get("schema_sha256_canonical"):
        raise ValueError("PLATFORM_CONTRACT_HASH_MISMATCH")
    schema = {"$ref": "#/$defs/media_asset", "$defs": schema_document["$defs"]}
    errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(value))
    if errors:
        raise ValueError("PLATFORM_MEDIA_ASSET_INVALID")


def build_runtime():
    """Build runtime exclusively from exact 0.15.28 image, config and pinned pin file."""
    import max_postiz_agent
    from max_postiz_agent.comfy import ComfyUI
    from max_postiz_agent.config import Settings
    from comfy_image_workflow_verifier import ComfyImageWorkflowVerifier, load_pin
    from comfy_image_adapter import ComfyImageAdapter

    if (max_postiz_agent.__version__ != "0.15.28"
            or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
        raise ValueError("PINNED_COLLECTOR_VERSION_MISMATCH")
    config_root = Path(os.environ["EDITORIAL_ROOT"]).resolve(strict=True)
    settings = Settings.load(config_root)
    video_options = settings.app.get("video", {})
    endpoint = urlsplit(os.environ.get("COMFYUI_BASE_URL", ""))
    if (video_options.get("base_url_env", "COMFYUI_BASE_URL") != "COMFYUI_BASE_URL"
            or endpoint.scheme != "http" or endpoint.hostname != "comfyui"
            or endpoint.port != 8188 or endpoint.path not in {"", "/"}
            or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment):
        raise ValueError("MEDIA_COMFY_ENDPOINT_INVALID")
    pin = load_pin(Path(os.environ["MEDIA_IMAGE_PIN_FILE"]))
    model_root = Path(os.environ["COMFY_MODEL_ROOT"]).resolve(strict=True)
    verifier = ComfyImageWorkflowVerifier(model_root, pin)
    backend = ComfyUI(settings)
    adapter = ComfyImageAdapter(backend)
    runner = MediaGenerationRunner(
        adapter, verify_image_workflow=verifier.verify_image_workflow,
        verify_model_binding=verifier,
    )
    return runner, backend


def _run_one(instance_id: str, request_id: str) -> dict[str, Any]:
    dsn = _read_secret("MEDIA_JOBS_DSN_FILE")
    output_dir = Path(os.environ.get("MEDIA_OUTPUT_DIR", "/var/lib/media-output"))
    now = datetime.now(UTC)
    backend = client = qa = None
    try:
        with psycopg.connect(dsn, autocommit=True) as connection:
            job = generation_store.load_job(connection, instance_id=instance_id,
                                             request_id=request_id)
            if job is None:
                raise ValueError("MEDIA_JOB_NOT_FOUND")
            token = _read_secret("MEDIA_S06_TOKEN_FILE")
            client = ReceptHTTPClient(
                role="S08", services={"artifact-store": "http://artifact-store:18006"},
                tokens={"normalizer": token},
            )
            qa = client_from_environment()
            if job["state"] != "completed":
                runner, backend = build_runtime()
            if job["state"] == "prepared":
                result = runner.submit_once(connection, instance_id=instance_id,
                                            request_id=request_id, now=now)
                return {"state": result["state"], "result": result.get("result", "transitioned"),
                        "reason_code": result.get("reason_code"),
                        "request_id": request_id, "publishable": False}
            if job["state"] in {"submitting", "submit_unknown"}:
                result = runner.reconcile_unknown(connection, instance_id=instance_id,
                                                  request_id=request_id, now=now)
                return {"state": result["state"], "result": result.get("result", "reconciled"),
                        "request_id": request_id, "publishable": False}
            if job["state"] in {"submitted", "running"}:
                outcome = runner.poll_once(
                    connection, instance_id=instance_id, request_id=request_id,
                    output_dir=output_dir, now=now,
                    actual_usage=lambda: generation_store.measured_usage(
                        connection, instance_id=instance_id, request_id=request_id,
                        cost=os.environ.get("MEDIA_ACTUAL_COST", "0"),
                        resource_ref=os.environ.get("MEDIA_RESOURCE_REF", "local-worker"),
                    ),
                )
                if outcome.get("state") != "completed":
                    return {"state": outcome.get("state"), "result": outcome.get("result"),
                            "request_id": request_id, "publishable": False}
            outcome = process_completed_job(
                connection=connection, instance_id=instance_id, request_id=request_id,
                output_dir=output_dir, c05_store=ReceptAssetStore(client),
                qa_executor=qa, validate_contract=_validate_media_asset, now=now,
            )
            return outcome
    finally:
        if qa is not None:
            qa.close()
        if client is not None:
            client.close()
        if backend is not None:
            backend.client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance-id", default=os.environ.get("EDITORIAL_INSTANCE_ID"))
    parser.add_argument("--request-id", default=os.environ.get("MEDIA_REQUEST_ID"))
    parser.add_argument("--healthcheck", action="store_true")
    args = parser.parse_args(argv)
    try:
        import max_postiz_agent

        if (max_postiz_agent.__version__ != "0.15.28"
                or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
            raise ValueError("PINNED_COLLECTOR_VERSION_MISMATCH")
        if args.healthcheck:
            return 0
        if (not isinstance(args.instance_id, str) or not _ID.fullmatch(args.instance_id)
                or not isinstance(args.request_id, str) or not _REQUEST_ID.fullmatch(args.request_id)):
            raise ValueError("MEDIA_WORKER_ID_INVALID")
        print(json.dumps(_run_one(args.instance_id, args.request_id), sort_keys=True,
                         separators=(",", ":")), flush=True)
        return 0
    except (ValueError, OSError, psycopg.Error, MediaGenerationRunnerError,
            GeneratedMediaC05QAError, MediaQAHTTPError) as exc:
        code = getattr(exc, "code", None)
        if not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code):
            code = "MEDIA_WORKER_FAILED"
        print(json.dumps({"state": "failed", "code": code}, separators=(",", ":")),
              flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
