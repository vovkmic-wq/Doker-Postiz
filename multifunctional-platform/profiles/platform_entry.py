"""Dispatch a small, explicit set of editorial roles from one shared image."""

from __future__ import annotations

import importlib
import importlib.metadata
import json
import sys
from collections.abc import Sequence


ROLE_MODULES = {
    "profile-api": "profiles_api_entry",
    "editorial-db-init": "profiles_app_db_init",
    "profile-control-init": "profiles_registry_init",
    "profile-control-role-init": "profiles_registry_role_init",
    "news-poll": "news_poll_runner",
    "news-poll-admission-issuer": "news_poll_admission_issuer",
    "news-prepare": "news_prepare_runner",
    "news-dispatch": "max_postiz_agent.news_dispatch_worker",
    "news-telegram-happ-relay": "telegram_happ_relay",
    "finance-ingest": "finance_ingest_runner",
    "recipe-normalizer": "recipe_normalizer_runner",
    "media-qa": "media_qa_runner",
    "media-qa-service": "media_qa_service",
    "media-generation": "media_generation_worker",
    "media-video-generation": "media_video_generation_worker",
    "max-bridge": "max_bridge_relay",
    "max-browser": "max_browser_entry",
    "artifact-store": "artifact_store_service",
    "state-store": "state_store_service",
}


def _base_version_is_exact() -> bool:
    """Require the inherited app module and installed distribution to be 0.15.28."""
    try:
        import max_postiz_agent

        return (max_postiz_agent.__version__ == "0.15.28"
                and importlib.metadata.version("max-postiz-agent") == "0.15.28")
    except (ImportError, importlib.metadata.PackageNotFoundError):
        return False


def dispatch(role: str, arguments: Sequence[str] = ()) -> int:
    """Run one allowlisted role; never accept an arbitrary module or command."""
    if not _base_version_is_exact():
        print("PLATFORM_BASE_VERSION_MISMATCH", file=sys.stderr)
        return 78
    if role == "version-check":
        print(json.dumps({"application_version": "0.15.28", "status": "ready"},
                         sort_keys=True))
        return 0

    module_name = ROLE_MODULES.get(role)
    if module_name is None:
        print("PLATFORM_ROLE_UNKNOWN", file=sys.stderr)
        return 64

    sys.argv = [f"platform:{role}", *arguments]
    module = importlib.import_module(module_name)
    if role == "news-poll":
        result = module.main(list(arguments))
    else:
        result = module.main()
    return result if isinstance(result, int) else 0


def main(argv: Sequence[str] | None = None) -> int:
    values = list(sys.argv[1:] if argv is None else argv)
    if not values:
        print("PLATFORM_ROLE_REQUIRED", file=sys.stderr)
        return 64
    return dispatch(values[0], values[1:])


if __name__ == "__main__":
    raise SystemExit(main())
