"""Сохранить сгенерированные image/video bytes в C05 и проверять только read-back."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime
from typing import Any, Callable

from artifact_store import _sniff
from media_asset_adapter import adapt_c05_media_asset
import media_generation_store as generation_store


class GeneratedMediaC05QAError(ValueError):
    """Stable fail-closed error for generated media persistence and byte QA."""


def persist_and_inspect(
    store: Any,
    principal: dict[str, Any],
    content: bytes,
    *,
    instance_id: str,
    request_id: str,
    width: int,
    height: int,
    validate_contract,
    qa_executor: Callable[[dict[str, Any], bytes, int, int], dict[str, Any]],
    journal_connection=None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Финализировать bytes в C05, сверить read-back и выполнить byte QA.

    Поддерживаются PNG/JPEG до 10 MiB и MP4 в пределах общего лимита; ``width`` /
    ``height`` нужны обеим веткам; заявленная video duration не считается
    доверенным замером. Изолированный QA executor обязателен; runtime использует
    host-side Docker runner. Опциональный ``journal_connection`` вместе с ``now``
    добавляет evidence к generation job; эти аргументы передаются парой. Возврат
    остаётся review-only и не подтверждает права или разрешение на публикацию.

    Вызывающий код передаёт S06 scoped identity; нарушение контракта C05/read-back,
    QA или journal отклоняется через ``GeneratedMediaC05QAError``.
    """
    if (not isinstance(content, bytes) or not content or len(content) > 100 * 1024 * 1024
            or not isinstance(instance_id, str) or not instance_id
            or not isinstance(request_id, str) or not request_id
            or type(width) is not int or width < 1 or type(height) is not int or height < 1
            or width * height > 100_000_000):
        raise GeneratedMediaC05QAError("GENERATED_MEDIA_INPUT_INVALID")
    if ((journal_connection is None) != (now is None)
            or (journal_connection is not None and not isinstance(now, datetime))):
        raise GeneratedMediaC05QAError("MEDIA_JOURNAL_CONFIGURATION_INVALID")
    if not callable(qa_executor):
        raise GeneratedMediaC05QAError("MEDIA_QA_EXECUTOR_REQUIRED")
    digest = hashlib.sha256(content).hexdigest()
    media_type = _sniff(content[:8192])
    media_kind = "image" if media_type in {"image/png", "image/jpeg"} else (
        "video" if media_type == "video/mp4" else None
    )
    if media_kind is None or (media_kind == "image" and len(content) > 10 * 1024 * 1024):
        raise GeneratedMediaC05QAError("GENERATED_MEDIA_TYPE_REJECTED")
    if media_kind == "image" and width * height > 40_000_000:
        raise GeneratedMediaC05QAError("GENERATED_MEDIA_DIMENSIONS_INVALID")
    # One request has one immutable C05 operation: a changed output must conflict
    # instead of silently creating a second candidate under the same request.
    identity = hashlib.sha256(
        json.dumps([instance_id, request_id], separators=(",", ":")).encode()
    ).hexdigest()
    operation_id = "gen-" + identity[:48]
    trace_id = "gen-trace-" + identity[:32]
    principal_scope = principal if isinstance(principal, dict) else {}
    begin = store.begin(principal_scope, {
        "mode": "create", "operation_id": operation_id, "trace_id": trace_id,
        "spec": {"byte_length": len(content), "media_type": media_type,
                 "sha256": digest,
                 "metadata": {"kind": "photo" if media_kind == "image" else "video",
                              "scope": "preparation",
                              "privacy": "internal", "rights_evidence": []}},
    })
    if not isinstance(begin, dict) or begin.get("state") not in {"staging", "finalized"}:
        raise GeneratedMediaC05QAError("C05_BEGIN_RECEIPT_INVALID")
    if begin["state"] == "finalized":
        record = begin.get("record")
    else:
        upload = begin.get("upload")
        if not isinstance(upload, dict):
            raise GeneratedMediaC05QAError("C05_UPLOAD_INVALID")
        offset, limit, upload_id = upload.get("next_offset"), upload.get("chunk_limit"), upload.get("upload_id")
        if type(offset) is not int or not 0 <= offset <= len(content) or type(limit) is not int or limit < 1 or not isinstance(upload_id, str):
            raise GeneratedMediaC05QAError("C05_UPLOAD_INVALID")
        while offset < len(content):
            chunk = content[offset:offset + limit]
            receipt = store.write_chunk(principal_scope, {
                "upload_id": upload_id, "offset": offset, "byte_length": len(chunk),
                "sha256": hashlib.sha256(chunk).hexdigest(),
                "data_base64": base64.b64encode(chunk).decode("ascii"),
            })
            if receipt.get("next_offset") != offset + len(chunk):
                raise GeneratedMediaC05QAError("C05_CHUNK_RECEIPT_INVALID")
            offset += len(chunk)
        record = store.finalize(principal_scope, {"upload_id": upload_id, "operation_id": operation_id})
    if not isinstance(record, dict):
        raise GeneratedMediaC05QAError("C05_FINAL_RECEIPT_INVALID")
    asset = record.get("asset", {})
    ref = {key: asset.get(key) for key in ("asset_id", "revision", "sha256")}
    if (record.get("integrity") != "verified" or asset.get("sha256") != digest
            or record.get("byte_length") != len(content) or record.get("media_type") != media_type
            or not isinstance(asset.get("asset_id"), str) or type(asset.get("revision")) is not int):
        raise GeneratedMediaC05QAError("C05_FINAL_RECEIPT_INVALID")
    head = store.head(principal_scope, {"asset": ref})
    if head != record:
        raise GeneratedMediaC05QAError("C05_HEAD_MISMATCH")
    chunks, offset = [], 0
    while offset < len(content):
        response = store.read_chunk(principal_scope, {"asset": ref, "offset": offset, "max_bytes": min(1024 * 1024, len(content) - offset)})
        try:
            chunk = base64.b64decode(response["data_base64"], validate=True)
        except Exception:
            raise GeneratedMediaC05QAError("C05_READBACK_INVALID") from None
        if (not chunk or response.get("offset") != offset or response.get("byte_length") != len(chunk)
                or response.get("total_bytes") != len(content)
                or response.get("sha256") != hashlib.sha256(chunk).hexdigest()):
            raise GeneratedMediaC05QAError("C05_READBACK_INVALID")
        chunks.append(chunk)
        offset += len(chunk)
    readback = b"".join(chunks)
    if hashlib.sha256(readback).hexdigest() != digest or readback != content:
        raise GeneratedMediaC05QAError("C05_READBACK_MISMATCH")
    try:
        qa = qa_executor(record, readback, width, height)
    except Exception:
        raise GeneratedMediaC05QAError("MEDIA_QA_EXECUTION_FAILED") from None
    adapted = adapt_c05_media_asset(record, qa, validate_contract=validate_contract)
    if journal_connection is not None:
        generation_store.record_media_qa(
            journal_connection, instance_id=instance_id, request_id=request_id,
            c05_record=record, qa_result=qa, validate_contract=validate_contract, now=now,
        )
    return {"asset_ref": ref, "c05_record": record, "readback_sha256": digest,
            "qa_result": qa, "adapted": adapted}
