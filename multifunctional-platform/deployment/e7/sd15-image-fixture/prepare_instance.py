"""Prepare a new 0.15.28 instance for the pinned SD1.5 synthetic image scenario."""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from max_postiz_agent.comfy import ComfyUI
from max_postiz_agent.config import Settings

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "e3"))
from prepare_instance_root import prepare_instance_root  # noqa: E402


def prepare(output: Path) -> dict:
    """Publish the new root only after the installed backend renders the exact graph."""
    if output.exists() or output.is_symlink():
        raise ValueError("E7_INSTANCE_ALREADY_EXISTS")
    pin = json.loads((HERE / "pin.json").read_bytes())
    graph_bytes = (HERE / "workflow.json").read_bytes()
    graph = json.loads(graph_bytes)
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "instance"
        prepare_instance_root("trend-media-sd15", root)
        app_path = root / "config/app.json"
        app = json.loads(app_path.read_bytes())
        relative = "config/comfy/sd15-image.json"
        app["video"].update(
            backend="comfyui", base_url_env="COMFYUI_BASE_URL", workflow_path=relative,
            workflow_sha256=pin["workflow_sha256"],
            allowed_node_classes=sorted(set(pin["node_types"].values())),
            bindings=[
                {"node": "2", "input": "text", "value": "positive"},
                {"node": "3", "input": "text", "value": "negative"},
                {"node": "5", "input": "seed", "value": "seed"},
            ],
        )
        (root / relative).parent.mkdir(exist_ok=True)
        (root / relative).write_bytes(graph_bytes)
        app_path.write_text(json.dumps(app, ensure_ascii=False, indent=2), encoding="utf-8")
        backend = ComfyUI(Settings.load(root))
        try:
            if backend.base_url != "http://comfyui:8188":
                raise ValueError("E7_FIXTURE_ENDPOINT_INVALID")
            scene = {"prompt": graph["2"]["inputs"]["text"], "negative_prompt": graph["3"]["inputs"]["text"],
                     "duration_seconds": 1}
            if backend.prepare(scene, graph["5"]["inputs"]["seed"]) != graph:
                raise ValueError("E7_PREPARED_GRAPH_MISMATCH")
            binding = backend.binding_hash
        finally:
            backend.client.close()
        root.rename(output)
    return {"instance_id": "trend-media-sd15", "backend_binding_sha256": binding,
            "workflow_sha256": pin["workflow_sha256"], "model_sha256": pin["model_sha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.environ["COMFYUI_BASE_URL"] = "http://comfyui:8188"
    print(json.dumps(prepare(args.output), sort_keys=True))
