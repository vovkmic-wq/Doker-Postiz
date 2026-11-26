"""Adapter from C11 delivery snapshots to the exact 0.15.28 browser worker API."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


_PRESENTATION_V2 = "article-illustrated-v2"
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_MAX_IMAGE_BYTES = 32 * 1024 * 1024


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


class S03PreclickGuard:
    """Re-read the consumed effect and its original active binding before Send."""

    def __init__(self, state_client, *, clock: Callable[[], datetime] | None = None):
        self.state_client = state_client
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def __call__(self, request: dict[str, Any]) -> bool:
        try:
            now = self.clock()
            if now.tzinfo is None:
                return False
            for expiry in (request["lease"]["not_after"], request["permit"]["not_after"]):
                until = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
                if until.tzinfo is None or now.astimezone(timezone.utc) >= until.astimezone(timezone.utc):
                    return False

            grant = request["grant"]
            binding = self.state_client.post("state.inspect_binding", {
                "resource": grant["resource"], "binding_id": grant["binding_id"],
            })
            current = binding.get("grant") if isinstance(binding, dict) else None
            if not isinstance(current, dict) or binding.get("state") != "active":
                return False
            binding_fields = ("resource", "binding_id", "job_id", "queue_epoch",
                              "operation_id", "input_hash", "resource_fence")
            if any(current.get(key) != grant.get(key) for key in binding_fields):
                return False
            current_until = datetime.fromisoformat(current["not_after"].replace("Z", "+00:00"))
            if (current_until.tzinfo is None
                    or now.astimezone(timezone.utc) >= current_until.astimezone(timezone.utc)):
                return False

            permit = request["permit"]
            inspected = self.state_client.post("state.inspect_effect", {
                "effect_id": permit["effect_id"], "operation_id": permit["operation_id"],
            })
            effect = inspected.get("effect") if isinstance(inspected, dict) else None
            if not isinstance(effect, dict) or inspected.get("state") != "found":
                return False
            expected = {
                "state": "consumed", "effect_id": permit["effect_id"],
                "operation_id": permit["operation_id"], "input_hash": permit["input_hash"],
                "executor_role": "S23", "executor_identity": permit["executor_identity"],
                "grant_binding_id": grant["binding_id"],
                "resource_fence": grant["resource_fence"], "resource": grant["resource"],
            }
            return all(effect.get(key) == value for key, value in expected.items())
        except Exception:
            # Any failed read or malformed proof blocks the click.
            return False


class BrowserNativeAdapter:
    """Use browser_worker.publish with a C03/C11 pre-click guard.

    `asset_reader` must return the exact bytes and MIME type for a pinned S06
    asset. `evidence_writer` must persist and pin the bounded receipt evidence in
    S06, returning `(AssetRef, pin_receipt)`. No browser call is retried here.
    """

    def __init__(
        self,
        *,
        settings,
        browser_publish: Callable[..., dict[str, Any]],
        read_preclick_failure: Callable[..., dict[str, Any]],
        image_dimensions: Callable[[Path], list[int]],
        fingerprint: Callable[[Any], str],
        illustrated_presentation: Callable[[Any], bool],
        asset_reader: Callable[[dict[str, Any]], tuple[bytes, str]] | None = None,
        evidence_writer: Callable[[dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]] | None = None,
        asset_bridge=None,
        preclick_guard: Callable[[dict[str, Any]], bool],
        clock: Callable[[], datetime] | None = None,
        max_image_bytes: int = _MAX_IMAGE_BYTES,
    ):
        self.settings = settings
        self.browser_publish = browser_publish
        self.read_preclick_failure = read_preclick_failure
        self.image_dimensions = image_dimensions
        self.fingerprint = fingerprint
        self.illustrated_presentation = illustrated_presentation
        if asset_bridge is not None:
            asset_reader = asset_reader or asset_bridge.read_image
            evidence_writer = evidence_writer or asset_bridge.write_evidence
        if not callable(asset_reader) or not callable(evidence_writer):
            raise ValueError("S23_C05_ASSET_BRIDGE_REQUIRED")
        self.asset_reader = asset_reader
        self.evidence_writer = evidence_writer
        self.preclick_guard = preclick_guard
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_image_bytes = max_image_bytes
        # The 0.15.28 worker owns a persistent Playwright profile. Keep a single
        # adapter instance per profile and serialize all writes through it.
        self._profile_lock = threading.Lock()

    @classmethod
    def from_installed_01528(cls, *, root: Path, **dependencies):
        """Bind only to the installed, verified 0.15.28 package APIs."""
        import importlib.metadata

        import max_postiz_agent
        from max_postiz_agent.article_attribution import illustrated_presentation
        from max_postiz_agent.browser_worker import (
            _image_dimensions, publish, read_preclick_failure,
        )
        from max_postiz_agent.config import Settings, fingerprint

        if (max_postiz_agent.__version__ != "0.15.28"
                or importlib.metadata.version("max-postiz-agent") != "0.15.28"):
            raise RuntimeError("MAX_POSTIZ_BASE_VERSION_MISMATCH")
        state_client = dependencies.pop("state_client", None)
        if state_client is None or "preclick_guard" in dependencies:
            raise RuntimeError("S23_PRECLICK_GUARD_BINDING_REQUIRED")
        guard = S03PreclickGuard(state_client, clock=dependencies.get("clock"))
        settings = Settings.load(root)
        if settings.app.get("max", {}).get("adapter_mode") != "browser":
            raise RuntimeError("BROWSER_MODE_NOT_ENABLED")
        return cls(
            settings=settings, browser_publish=publish,
            read_preclick_failure=read_preclick_failure,
            image_dimensions=_image_dimensions, fingerprint=fingerprint,
            illustrated_presentation=illustrated_presentation,
            preclick_guard=guard, **dependencies,
        )

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        body = request["snapshot"]["body"]
        render = body["render"]
        if body["route"] != "postiz_max" or body["publication_type"] != "recipe":
            raise ValueError("MAX_BROWSER_ROUTE_UNSUPPORTED")
        text = render["text"]
        title = render.get("title")
        if (not isinstance(text, str) or hashlib.sha256(text.encode("utf-8")).hexdigest()
                != render.get("text_sha256") or not isinstance(title, str)
                or not text.startswith(title + "\n")):
            raise ValueError("MAX_BROWSER_TEXT_SNAPSHOT_INVALID")
        # BrowserWorker supports a native bold title and unbold body, but not an
        # arbitrary entity map. Reject unsupported formatting instead of flattening it.
        entities = render["entities"]
        if (len(entities) != 1 or entities[0].get("kind") != "bold"
                or entities[0].get("offset") != 0
                or entities[0].get("length") != len(title)
                or len(title.encode("utf-16-le")) // 2 != len(title)):
            raise ValueError("MAX_BROWSER_FORMATTING_UNSUPPORTED")
        media = render["media"]
        if len(media) != 1 or media[0].get("kind") != "opening_photo":
            raise ValueError("MAX_BROWSER_OPENING_IMAGE_REQUIRED")

        image_ref = media[0]["asset"]
        if (not isinstance(image_ref, dict)
                or set(image_ref) != {"asset_id", "revision", "sha256"}
                or not isinstance(image_ref.get("asset_id"), str)
                or not image_ref["asset_id"]
                or type(image_ref.get("revision")) is not int
                or image_ref["revision"] < 1
                or not isinstance(image_ref.get("sha256"), str)
                or not _SHA256.fullmatch(image_ref["sha256"])):
            raise ValueError("MAX_BROWSER_IMAGE_ASSET_INVALID")
        image_bytes, media_type = self.asset_reader(image_ref)
        if (not isinstance(image_bytes, bytes) or not 0 < len(image_bytes) <= self.max_image_bytes
                or hashlib.sha256(image_bytes).hexdigest() != image_ref["sha256"]
                or media_type not in {"image/jpeg", "image/png"}):
            raise ValueError("MAX_BROWSER_IMAGE_ASSET_INVALID")
        extension = ".jpg" if media_type == "image/jpeg" else ".png"
        relative_path = "data/s23-media/" + image_ref["sha256"] + extension
        root = Path(self.settings.root).resolve()
        staged = (root / relative_path).resolve()
        if not staged.is_relative_to(root):
            raise ValueError("MAX_BROWSER_ASSET_PATH_INVALID")
        staged.parent.mkdir(parents=True, exist_ok=True)
        if staged.exists():
            if hashlib.sha256(staged.read_bytes()).hexdigest() != image_ref["sha256"]:
                raise ValueError("MAX_BROWSER_STAGED_ASSET_CONFLICT")
        else:
            try:
                with staged.open("xb") as stream:
                    stream.write(image_bytes)
                    stream.flush()
                    os.fsync(stream.fileno())
            except FileExistsError:
                if hashlib.sha256(staged.read_bytes()).hexdigest() != image_ref["sha256"]:
                    raise ValueError("MAX_BROWSER_STAGED_ASSET_CONFLICT") from None
        dimensions = self.image_dimensions(staged)
        if (not isinstance(dimensions, list) or len(dimensions) != 2
                or any(type(value) is not int or value <= 0 for value in dimensions)
                or max(dimensions) < 1600 or min(dimensions) < 800):
            raise ValueError("MAX_BROWSER_IMAGE_QUALITY_INVALID")
        presentation = {"contract": _PRESENTATION_V2,
                        "width": dimensions[0], "height": dimensions[1]}
        if not self.illustrated_presentation(_PRESENTATION_V2):
            raise RuntimeError("MAX_BROWSER_PRESENTATION_CONTRACT_UNSUPPORTED")
        illustration_proof_hash = self.fingerprint(presentation)
        request_id = body["dispatch_id"]
        attachment = {"type": "browser-image", "payload": {
            "path": relative_path, "sha256": image_ref["sha256"]}}
        worker_payload = {
            "request_id": request_id,
            "chat_id": body["target"]["target_id"],
            "text": text,
            "attachment": attachment,
            "presentation_contract": _PRESENTATION_V2,
            "illustration_proof_hash": illustration_proof_hash,
            "illustration_dimensions": dimensions,
            "title_text": title,
            "title_format": "bold",
        }
        with self._profile_lock:
            worker_result = self.browser_publish(
                self.settings,
                worker_payload,
                authorize_before_click=lambda: self._authorize_before_click(request),
                publisher_invocation_id=uuid.uuid4().hex,
            )
        outcome_state, receipt_state, failure, remote = self._classify_result(
            worker_result, request, worker_payload
        )
        evidence_payload = {
            "dispatch": request["dispatch"],
            "effect": {key: request["permit"][key]
                       for key in ("effect_id", "operation_id", "input_hash")},
            "target": body["target"], "browser_result": worker_result,
            "state": receipt_state,
        }
        evidence, pin_receipt = self.evidence_writer(evidence_payload)
        receipt = {
            "dispatch": request["dispatch"],
            "effect": evidence_payload["effect"],
            "target": body["target"], "transport_role": "S23",
            "receipt_id": "receipt-" + hashlib.sha256(
                request["permit"]["effect_id"].encode()).hexdigest()[:40],
            "recorded_at": self._now_text(), "state": receipt_state,
            "evidence": [evidence],
        }
        outcome = {"state": outcome_state, "evidence": [evidence]}
        native = {"outcome": outcome, "receipt": receipt,
                  "asset_pin_receipts": [pin_receipt]}
        if remote:
            native["outcome"]["remote_ref"] = remote["remote_id"]
            receipt["native_result"] = evidence
            receipt["native_remote"] = {
                "platform": "max", "target_id": body["target"]["target_id"],
                "remote_ids": [remote["remote_id"]],
            }
            if remote.get("permalink"):
                receipt["native_remote"]["permalink"] = remote["permalink"]
        if failure:
            native["outcome"]["error"] = failure
            receipt["failure"] = failure
            if outcome_state == "failed_known":
                receipt["absence_evidence"] = [evidence]
        return native

    def _authorize_before_click(self, request: dict[str, Any]) -> None:
        if self.preclick_guard(request) is not True:
            raise RuntimeError("MAX_PRECLICK_GUARD_REJECTED")
        now = self.clock()
        if now.tzinfo is None:
            raise RuntimeError("S23_CLOCK_MUST_BE_TIMEZONE_AWARE")
        for expiry in (request["lease"]["not_after"], request["permit"]["not_after"]):
            limit = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
            if limit.tzinfo is None or now.astimezone(timezone.utc) >= limit.astimezone(timezone.utc):
                raise RuntimeError("DELIVERY_EFFECT_EXPIRED")

    def _classify_result(self, result: Any, request: dict[str, Any], payload: dict[str, Any]):
        if isinstance(result, dict) and result.get("state") in {"confirmed", "published"}:
            remote_id = result.get("external_id") or result.get("remote_id")
            if isinstance(remote_id, str) and remote_id:
                return "succeeded", "published_unverified", None, {
                    "remote_id": remote_id, "permalink": result.get("permalink")}
        if isinstance(result, dict) and result.get("state") == "preclick_failed":
            proof = {}
            try:
                proof = self.read_preclick_failure(
                    self.settings, payload["request_id"],
                    chat_id=payload["chat_id"], text=payload["text"],
                    attachment=payload["attachment"],
                )
            except Exception:
                proof = {}
            if isinstance(proof, dict) and result.get("proof_sha256") == proof.get("sha256"):
                failure = {"code": "BROWSER_PRECLICK_FAILED", "category": "validation",
                           "message": "The browser worker proved the failure occurred before Send.",
                           "recovery": "operator"}
                return "failed_known", "failed_known", failure, None
        failure = {"code": "BROWSER_OUTCOME_UNKNOWN", "category": "dependency",
                   "message": "The MAX browser transport did not confirm its result.",
                   "recovery": "reconcile"}
        return "unknown", "unknown", failure, None

    def _now_text(self) -> str:
        value = self.clock()
        if value.tzinfo is None:
            raise RuntimeError("S23_CLOCK_MUST_BE_TIMEZONE_AWARE")
        return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
