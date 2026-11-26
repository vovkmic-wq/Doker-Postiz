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
    "news-poll": "news_poll_runner",
    "finance-ingest": "finance_ingest_runner",
    "recipe-normalizer": "recipe_normalizer_runner",
    "media-qa": "media_qa_runner",
    "max-bridge": "max_bridge_relay",
    "max-browser": "max_browser_entry",
    "artifact-store": "artifact_store_service",
    "state-store": "state_store_service",
}


def dispatch(role: str, arguments: Sequence[str] = ()) -> int:
    """Run one allowlisted role; never accept an arbitrary module or command."""
    if role == "version-check":
        import max_postiz_agent

        module_version = max_postiz_agent.__version__
        distribution_version = importlib.metadata.version("max-postiz-agent")
        if module_version != "0.15.28" or distribution_version != "0.15.28":
            print("PLATFORM_BASE_VERSION_MISMATCH", file=sys.stderr)
            return 78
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
