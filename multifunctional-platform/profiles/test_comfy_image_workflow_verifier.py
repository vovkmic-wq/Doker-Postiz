"""Synthetic tests for exact Comfy image graph and model artifact pins."""

import hashlib

import pytest
from max_postiz_agent.config import fingerprint

from comfy_image_workflow_verifier import (
    ComfyImagePin,
    ComfyImagePinError,
    ComfyImageWorkflowVerifier,
    load_pin,
)


def _workflow():
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": "synthetic.safetensors"},
        },
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "synthetic"}},
        "3": {"class_type": "EmptyLatentImage", "inputs": {"width": 64, "height": 64}},
        "4": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["2", 0],
                "latent_image": ["3", 0],
            },
        },
        "5": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["4", 0], "vae": ["1", 2]},
        },
        "6": {"class_type": "SaveImage", "inputs": {"images": ["5", 0]}},
    }


def _make_pin(workflow, model_bytes=b"synthetic-model"):
    return ComfyImagePin.from_dict(
        {
            "workflow_sha256": fingerprint(workflow),
            "node_types": {node_id: node["class_type"] for node_id, node in workflow.items()},
            "model_id": "synthetic-model-v1",
            "model_sha256": hashlib.sha256(model_bytes).hexdigest(),
            "model_path": "models/checkpoints/synthetic.safetensors",
            "model_node_id": "1",
            "model_input": "ckpt_name",
            "model_value": "synthetic.safetensors",
        }
    )


def test_pin_verifies_exact_graph_checkpoint_selection_and_streamed_model_hash(tmp_path):
    model = tmp_path / "models" / "checkpoints" / "synthetic.safetensors"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"synthetic-model")
    workflow = _workflow()
    verifier = ComfyImageWorkflowVerifier(tmp_path, _make_pin(workflow))

    assert verifier.verify_image_workflow(workflow) is True
    assert verifier("synthetic-model-v1", hashlib.sha256(b"synthetic-model").hexdigest(), workflow)

    model.write_bytes(b"different-model")
    assert not verifier("synthetic-model-v1", hashlib.sha256(b"synthetic-model").hexdigest(), workflow)


def test_pin_rejects_workflow_edits_unknown_nodes_and_video_sinks(tmp_path):
    workflow = _workflow()
    verifier = ComfyImageWorkflowVerifier(tmp_path, _make_pin(workflow))

    edited = _workflow()
    edited["6"]["inputs"]["images"] = ["4", 0]
    assert not verifier.verify_image_workflow(edited)

    unknown_output = _workflow()
    unknown_output["7"] = {"class_type": "CustomVideoOutput", "inputs": {}}
    assert not verifier.verify_image_workflow(unknown_output)

    video = _workflow()
    video["7"] = {"class_type": "CreateVideo", "inputs": {}}
    assert not verifier.verify_image_workflow(video)


def test_pin_rejects_model_path_escape_and_duplicate_json_keys(tmp_path):
    workflow = _workflow()
    pin_data = {
        "workflow_sha256": fingerprint(workflow),
        "node_types": {node_id: node["class_type"] for node_id, node in workflow.items()},
        "model_id": "synthetic-model-v1",
        "model_sha256": hashlib.sha256(b"synthetic-model").hexdigest(),
        "model_path": "../outside.safetensors",
        "model_node_id": "1",
        "model_input": "ckpt_name",
        "model_value": "synthetic.safetensors",
    }
    with pytest.raises(ComfyImagePinError, match="COMFY_IMAGE_PIN_INVALID"):
        ComfyImagePin.from_dict(pin_data)

    pin_data["model_path"] = "models/checkpoints/synthetic.safetensors"
    pin_data["model_value"] = "other.safetensors"
    with pytest.raises(ComfyImagePinError, match="COMFY_IMAGE_PIN_INVALID"):
        ComfyImagePin.from_dict(pin_data)
    pin_data["model_value"] = "synthetic.safetensors"
    pin_data["model_input"] = "unrelated_input"
    with pytest.raises(ComfyImagePinError, match="COMFY_IMAGE_PIN_INVALID"):
        ComfyImagePin.from_dict(pin_data)
    pin_data["model_input"] = "ckpt_name"
    path = tmp_path / "duplicate.json"
    path.write_text('{"model_id":"one","model_id":"two"}', encoding="utf-8")
    with pytest.raises(ComfyImagePinError, match="COMFY_IMAGE_PIN_INVALID"):
        load_pin(path)
