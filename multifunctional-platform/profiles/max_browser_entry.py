"""Build the contract-bound S23 process from local secret files only."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import uvicorn

from max_browser_assets import C05BrowserAssets
from max_browser_native_adapter import BrowserNativeAdapter
from max_browser_service import EffectBoundMaxBrowserSend, create_app
from recept_asset_store import ReceptAssetStore
from recept_http import ReceptHTTPClient


STATE_URL = "http://state-store:18003"
ASSET_URL = "http://artifact-store:18006"
_IDENTITY = re.compile(r"^[a-z][a-z0-9._:-]{0,127}$")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _read_secret(env_name: str, *, maximum: int = 1024 * 1024) -> bytes:
    path = os.environ.get(env_name)
    if not path:
        raise RuntimeError("S23_RUNTIME_CONFIGURATION_INVALID")
    try:
        with Path(path).open("rb") as stream:
            value = stream.read(maximum + 1)
    except OSError:
        raise RuntimeError("S23_RUNTIME_CONFIGURATION_INVALID") from None
    if not value or len(value) > maximum:
        raise RuntimeError("S23_RUNTIME_CONFIGURATION_INVALID")
    return value


def _read_credentials() -> list[dict[str, str]]:
    try:
        value = json.loads(
            _read_secret("S23_INGRESS_CREDENTIALS_FILE"),
            object_pairs_hook=_unique_object,
        )
    except (ValueError, UnicodeError):
        raise RuntimeError("S23_CREDENTIALS_INVALID") from None
    if not isinstance(value, list) or not value:
        raise RuntimeError("S23_CREDENTIALS_INVALID")
    return value


def _read_token(env_name: str) -> str:
    try:
        token = _read_secret(env_name, maximum=4096).decode("utf-8").strip()
    except UnicodeError:
        raise RuntimeError("S23_RUNTIME_CONFIGURATION_INVALID") from None
    if not token or any(char.isspace() for char in token):
        raise RuntimeError("S23_RUNTIME_CONFIGURATION_INVALID")
    return token


def build_runtime_app():
    """Construct S23 with separate role tokens for C03 and C05 peers."""
    root = os.environ.get("S23_PROJECT_ROOT")
    identity = os.environ.get("S23_EXECUTOR_IDENTITY")
    if not root or not identity or not _IDENTITY.fullmatch(identity):
        raise RuntimeError("S23_RUNTIME_CONFIGURATION_INVALID")
    credentials = _read_credentials()

    state_client = ReceptHTTPClient(
        role="S23",
        services={"state-store": STATE_URL},
        tokens={"max-browser": _read_token("S23_STATE_TOKEN_FILE")},
    )
    asset_client = None
    try:
        asset_client = ReceptHTTPClient(
            role="S23",
            services={"artifact-store": ASSET_URL},
            tokens={"max-browser": _read_token("S23_ASSET_TOKEN_FILE")},
        )
        assets = C05BrowserAssets(
            ReceptAssetStore(asset_client),
            principal={"subject": "s23-browser"},
        )
        native_send = BrowserNativeAdapter.from_installed_01528(
            root=Path(root), state_client=state_client, asset_bridge=assets
        )
        handler = EffectBoundMaxBrowserSend(
            state_client=state_client,
            executor_identity=identity,
            native_send=native_send,
            preclick_guard=native_send.preclick_guard,
            schemas=state_client.schemas,
        )
        app = create_app(handler=handler, credentials=credentials)
    except Exception:
        state_client.close()
        if asset_client is not None:
            asset_client.close()
        raise
    app.router.add_event_handler("shutdown", state_client.close)
    app.router.add_event_handler("shutdown", asset_client.close)
    return app


def main() -> None:
    uvicorn.run(build_runtime_app(), host="0.0.0.0", port=18023, access_log=False)  # noqa: S104


if __name__ == "__main__":
    main()
