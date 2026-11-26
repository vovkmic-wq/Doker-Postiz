"""HTTP boundary for the C05 local artifact-store operations implemented so far."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import Depends, FastAPI, HTTPException

from artifact_store import AssetError, VolumeAssetStore


def attach_artifact_store_api(
    app: FastAPI,
    *,
    store: VolumeAssetStore,
    principal_dependency: Callable[..., Any],
    pin_signer: Callable[[bytes], bytes] | None = None,
    pin_key_id: str | None = None,
) -> None:
    """Mount upload/read routes; caller must provide authenticated scope claims."""

    def invoke(action):
        try:
            return action()
        except AssetError as error:
            code = error.code
            status = {
                "ACCESS_DENIED": 403,
                "ASSET_NOT_FOUND": 404,
                "ASSET_INCOMPLETE": 409,
                "ASSET_IMMUTABLE": 409,
                "INPUT_CONFLICT": 409,
                "CONTENT_TOO_LARGE": 413,
                "MEDIA_TYPE_REJECTED": 415,
                "HASH_MISMATCH": 422,
                "INPUT_INVALID": 422,
                "STORAGE_INVALID": 503,
            }.get(code, 422)
            raise HTTPException(status_code=status, detail={"code": code}) from None

    @app.post("/v1/artifact-store/begin")
    def begin(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.begin(principal, request))

    @app.post("/v1/artifact-store/write-chunk")
    def write_chunk(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.write_chunk(principal, request))

    @app.post("/v1/artifact-store/finalize")
    def finalize(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.finalize(principal, request))

    @app.post("/v1/artifact-store/inspect-upload")
    def inspect_upload(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        if set(request) != {"operation_id"}:
            raise HTTPException(status_code=422, detail={"code": "INPUT_INVALID"})
        return invoke(lambda: store.inspect_upload(principal, request["operation_id"]))

    @app.post("/v1/artifact-store/head")
    def head(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.head(principal, request))

    @app.post("/v1/artifact-store/read-chunk")
    def read_chunk(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.read_chunk(principal, request))

    @app.post("/v1/artifact-store/export-manifest")
    def export_manifest(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.export_manifest(principal, request))

    @app.post("/v1/artifact-store/import-begin")
    def import_begin(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.import_begin(principal, request))

    @app.post("/v1/artifact-store/import-seal")
    def import_seal(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        return invoke(lambda: store.import_seal(principal, request))

    @app.post("/v1/artifact-store/pin")
    def pin(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        if pin_signer is None or pin_key_id is None:
            raise HTTPException(status_code=503, detail={"code": "PIN_SIGNING_UNAVAILABLE"})
        return invoke(lambda: store.pin(principal, request, signer=pin_signer, key_id=pin_key_id))
