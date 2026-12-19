"""C05 Artifact Store adapter reusing the existing recipe asset-store interface."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from recept_http import ReceptHTTPClient


class ReceptAssetStore:
    """Bridge the existing C05 adapter to the contract-bound S06 HTTP API.

    Authorization is derived from the authenticated service token at S06. The
    legacy local-store ``principal`` argument is accepted for interface
    compatibility and is deliberately never forwarded in the request body.
    Signing is owned by S06; callers still verify its receipt independently.
    """

    def __init__(self, client: ReceptHTTPClient):
        self.client = client

    def begin(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        del principal
        return self.client.post("assets.begin", request)

    def write_chunk(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        del principal
        return self.client.post("assets.write_chunk", request)

    def finalize(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        del principal
        return self.client.post("assets.finalize", request)

    def head(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        del principal
        return self.client.post("assets.head", request)

    def read_chunk(self, principal: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        del principal
        return self.client.post("assets.read_chunk", request)

    def pin(
        self,
        principal: dict[str, Any],
        request: dict[str, Any],
        *,
        signer: Callable[[bytes], bytes],
        key_id: str,
    ) -> dict[str, Any]:
        del principal, signer, key_id
        return self.client.post("assets.pin", request)
