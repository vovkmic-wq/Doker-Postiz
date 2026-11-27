"""Prepare a new 0.15.28 instance for the pinned synthetic SD1.5 image or Wan video scenario."""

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


def prepare(output: Path, *, video: bool = False) -> dict:
    """Publish the new root only after the installed backend renders the exact graph."""
    if output.exists() or output.is_symlink():
        raise ValueError("E7_INSTANCE_ALREADY_EXISTS")
    fixture = HERE.parent / "wan-video-fixture" if video else HERE
    instance = "trend-media-wan" if video else "trend-media-sd15"
    positive, negative, sampler = ("6", "7", "3") if video else ("2", "3", "5")
    pin = json.loads((fixture / "pin.json").read_bytes())
    graph_bytes = (fixture / "workflow.json").read_bytes()
    graph = json.loads(graph_bytes)
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "instance"
        prepare_instance_root(instance, root)
        app_path = root / "config/app.json"
        app = json.loads(app_path.read_bytes())
        relative = "config/comfy/wan-video.json" if video else "config/comfy/sd15-image.json"
        app["video"].update(
            backend="comfyui", base_url_env="COMFYUI_BASE_URL", workflow_path=relative,
            workflow_sha256=pin["workflow_sha256"],
            allowed_node_classes=sorted(set(pin["node_types"].values())),
            bindings=[
                {"node": positive, "input": "text", "value": "positive"},
                {"node": negative, "input": "text", "value": "negative"},
                {"node": sampler, "input": "seed", "value": "seed"},
            ],
        )
        (root / relative).parent.mkdir(exist_ok=True)
        (root / relative).write_bytes(graph_bytes)
        app_path.write_text(json.dumps(app, ensure_ascii=False, indent=2), encoding="utf-8")
        backend = ComfyUI(Settings.load(root))
        try:
            if backend.base_url != "http://comfyui:8188":
                raise ValueError("E7_FIXTURE_ENDPOINT_INVALID")
            scene = {"prompt": graph[positive]["inputs"]["text"], "negative_prompt": graph[negative]["inputs"]["text"],
                     "duration_seconds": 1}
            if backend.prepare(scene, graph[sampler]["inputs"]["seed"]) != graph:
                raise ValueError("E7_PREPARED_GRAPH_MISMATCH")
            binding = backend.binding_hash
        finally:
            backend.client.close()
        root.rename(output)
    return {"instance_id": instance, "backend_binding_sha256": binding,
            "workflow_sha256": pin["workflow_sha256"], "model_sha256": pin["model_sha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wan", action="store_true", help="Use the pinned Wan video fixture")
    args = parser.parse_args()
    os.environ["COMFYUI_BASE_URL"] = "http://comfyui:8188"
    print(json.dumps(prepare(args.output, video=args.wan), sort_keys=True))
