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
    retention_authorizer: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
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
                "CHECKPOINT_NOT_FOUND": 404,
                "ASSET_RETIRED": 410,
                "ASSET_INCOMPLETE": 409,
                "ASSET_IMMUTABLE": 409,
                "INPUT_CONFLICT": 409,
                "CHECKPOINT_STALE": 409,
                "RETENTION_BLOCKED": 409,
                "RETENTION_NOT_AUTHORIZED": 403,
                "RETENTION_OPERATION_IN_PROGRESS": 409,
                "RETENTION_AUTHORIZATION_UNAVAILABLE": 503,
                "RETENTION_AUTHORIZER_UNAVAILABLE": 503,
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

    @app.post("/v1/artifact-store/purge")
    def purge(request: dict[str, Any], principal=Depends(principal_dependency)):  # noqa: B008
        if retention_authorizer is None:
            raise HTTPException(
                status_code=503, detail={"code": "RETENTION_AUTHORIZER_UNAVAILABLE"}
            )
        return invoke(
            lambda: store.purge(principal, request, retention_authorizer=retention_authorizer)
        )
