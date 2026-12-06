"""Freeze VM113 candidate bind options before exact-byte lock generation."""

import json
from pathlib import PurePosixPath

from strict_json import loads


MODEL_MOUNTS = {
    "/models/qwen35-9b.gguf": ("qwen_assets.fixture", "qwen35-9b"),
    "/models/qwen25-coder-7b.gguf": ("ministral_assets.fixture", "ministral3-8b-abliterated-k2200"),
}
MODEL_ROOT = PurePosixPath("/srv/max-postiz-e1/e2-b12649-weights")


def freeze_bind_layout(raw: bytes, root: str) -> bytes:
    """Keep the rendered mount graph but require every host path to exist."""
    base = PurePosixPath(root)
    if str(base) != root or base.parent != PurePosixPath("/srv/max-postiz-e1") or not base.name.startswith("a22n-vm113-"):
        raise ValueError("A22N_VM113_BIND_ROOT_INVALID")
    compose = loads(raw)
    for service_name, service in compose["services"].items():
        for mount in service.get("volumes", []):
            if mount["type"] != "bind":
                continue
            source = PurePosixPath(mount["source"])
            model = MODEL_MOUNTS.get(mount["target"]) if service_name == "llama-router" else None
            approved_model = (
                compose.get("name") == "a22n-vm113-news-audit"
                and model is not None
                and mount.get("read_only") is True
                and source == MODEL_ROOT / model[1] / "model.gguf"
            )
            if (
                str(source) != mount["source"]
                or ".." in source.parts
                or (base not in source.parents and not approved_model)
            ):
                raise ValueError("A22N_VM113_BIND_SOURCE_OUTSIDE_ROOT")
            options = mount.setdefault("bind", {})
            if set(options) - {"create_host_path", "propagation"} or options.get("propagation", "rprivate") != "rprivate":
                raise ValueError("A22N_VM113_BIND_OPTIONS_UNSAFE")
            options["create_host_path"] = False
    for secret in compose.get("secrets", {}).values():
        source = PurePosixPath(secret["file"])
        if str(source) != secret["file"] or base not in source.parents or ".." in source.parts:
            raise ValueError("A22N_VM113_SECRET_SOURCE_OUTSIDE_ROOT")
    return json.dumps(compose, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def bind_vm113_models(raw: bytes, root: str) -> bytes:
    """Replace only the two inert router placeholders with fixed read-only files."""
    compose = loads(freeze_bind_layout(raw, root))
    if compose["name"] != "a22n-vm113-news-audit":
        raise ValueError("A22N_VM113_MODEL_PROJECT_INVALID")
    mounts = [
        mount for mount in compose["services"]["llama-router"]["volumes"]
        if mount["target"].startswith("/models/")
    ]
    if len(mounts) != len(MODEL_MOUNTS) or {mount["target"] for mount in mounts} != MODEL_MOUNTS.keys():
        raise ValueError("A22N_VM113_MODEL_LAYOUT_INVALID")
    for mount in mounts:
        fixture, artifact = MODEL_MOUNTS[mount["target"]]
        pinned_source = str(MODEL_ROOT / artifact / "model.gguf")
        if (
            mount["type"] != "bind"
            or mount["source"] not in {str(PurePosixPath(root) / fixture / "model.gguf"), pinned_source}
            or mount.get("read_only") is not True
        ):
            raise ValueError("A22N_VM113_MODEL_LAYOUT_INVALID")
        mount["source"] = pinned_source
    return json.dumps(compose, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
