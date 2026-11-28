"""Use the pinned 0.15.28 clients for drafting, independent review and translation."""
from contextlib import ExitStack
from contextvars import ContextVar
from importlib.metadata import version
from threading import Lock

from max_postiz_agent.adapters import OpenCode
from max_postiz_agent.config import AgentError, fingerprint
from max_postiz_agent.translation import MADLAD_MODEL, configured_translator, preflight_segments


def validate_classification(result):
    relevance = result.get("relevance")
    if (type(relevance) not in (int, float) or not 0 <= relevance <= 1
            or result.get("decision") not in ("accept", "reject", "review")
            or not isinstance(result.get("reason"), str) or not result["reason"].strip()):
        raise AgentError("NEWS_CLASSIFICATION_INVALID")


class NewsModelEditor:
    mode = "live"

    def __init__(self, settings, *, translation_mode="required"):
        options = settings.app["opencode"]
        if (version("max-postiz-agent") != "0.15.28" or options["adapter_mode"] != "live"
                or options["required_version"] != "2.0.17" or options.get("local_zero_cost") is not True
                or options.get("generate_transport") != "session" or options.get("max_format_repairs") != 0):
            raise AgentError("NEWS_MODEL_CONFIG_INVALID")
        # The 0.15.28 adapter stores the latest session receipt on the client.
        self._writer_lock, self._reviewer_lock = Lock(), Lock()
        self._active_model = ContextVar("news_model", default="proxmox/qwen35-9b")
        # Service.close delegates resource cleanup to editor.client.close().
        if translation_mode not in {"required", "none"}:
            raise AgentError("NEWS_TRANSLATION_MODE_INVALID")
        self.translation_mode = translation_mode
        with ExitStack() as resources:
            self.writer = OpenCode(settings)
            resources.callback(self.writer.client.close)
            self.reviewer = OpenCode(settings)
            resources.callback(self.reviewer.client.close)
            self.writer.model = "proxmox/qwen35-9b"
            self.reviewer.model = "proxmox/qwen25-coder-7b"
            for backend in (self.writer, self.reviewer):
                if backend.base_url != "http://127.0.0.1:4108":
                    raise AgentError("NEWS_OPENCODE_ENDPOINT_INVALID")
            self.translator = None
            if translation_mode == "required":
                self.translator = configured_translator(settings)
                if self.translator is None:
                    raise AgentError("NEWS_TRANSLATOR_REQUIRED")
                resources.callback(self.translator.client.close)
                if self.translator.model != MADLAD_MODEL or self.translator.url != "http://madlad:18099":
                    raise AgentError("NEWS_TRANSLATOR_PIN_MISMATCH")
            health = self.writer.probe()
            if health.get("reported_version") != "2.0.17":
                raise AgentError("NEWS_OPENCODE_VERSION_MISMATCH")
            self.client = resources.pop_all()

    @property
    def model(self):
        return self._active_model.get()

    def run(self, task_type, context):
        if task_type == "translate":
            if self.translation_mode != "required" or self.translator is None:
                raise AgentError("NEWS_TRANSLATION_DISABLED")
            self._active_model.set(self.translator.model)
            materials = context.get("materials")
            if (not isinstance(materials, list) or len(materials) != 1
                    or not isinstance(materials[0], dict) or materials[0].get("language") != "en"
                    or any(not isinstance(materials[0].get(key), str) or not materials[0][key].strip()
                           for key in ("title", "text"))):
                raise AgentError("NEWS_TRANSLATION_SOURCE_INVALID")
            source = materials[0]
            preflight_segments(source["title"], source["text"], limit=self.translator.segment_chars)
            translated, metrics = self.translator.translate(source["text"])
            result = {"text": translated}
            return result, {"model": self.model, "segments": metrics,
                            "context_sha256": fingerprint(context), "result_sha256": fingerprint(result)}
        if task_type not in ("classify", "draft", "verify", "cluster"):
            raise AgentError("NEWS_EDITOR_TASK_UNSUPPORTED")
        backend = self.reviewer if task_type == "verify" else self.writer
        self._active_model.set(backend.model)
        with self._reviewer_lock if task_type == "verify" else self._writer_lock:
            result, usage = backend.run(task_type, context)
            completion = backend.last_completed_generation
            if not completion or completion.get("contract") != "opencode-completed-generation-v1":
                raise AgentError("NEWS_MODEL_JOURNAL_REQUIRED")
            if task_type == "classify":
                validate_classification(result)
            evidence = {**usage, "native_completion": completion,
                        "context_sha256": fingerprint(context), "result_sha256": fingerprint(result)}
            if task_type == "verify":
                evidence["candidate_sha256"] = fingerprint(context["draft"])
            return result, evidence
