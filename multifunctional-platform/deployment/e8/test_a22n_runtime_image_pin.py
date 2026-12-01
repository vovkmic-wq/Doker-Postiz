"""Keep the A22-N-only llama runtime bound to its verified image archive."""

import json
from pathlib import Path
import re


ROOT = Path(__file__).parent
IMAGE_ID = "sha256:fa7f1062c06e46dba2c0346cb22cdecb08757072d54eb7722f7e51874d4a6256"


def test_a22n_runtime_lock_binds_archive_images_and_approved_binary():
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))

    assert lock["schema_version"] == 1
    assert lock["scope"] == "a22n-news-ru-inspur-test-only"
    assert lock["agent_version"] == "0.15.28"
    assert re.fullmatch(r"[0-9a-f]{64}", lock["image_archive_sha256"])
    assert set(lock["images"]) == {
        "postgres", "opencode_editorial_base", "llama_router", "news_prepare", "model_gateway",
    }
    assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", image) for image in lock["images"].values())
    assert lock["images"]["llama_router"] == IMAGE_ID
    assert lock["llama_cpp"] == {
        "release_tag": "b12649",
        "source_commit": "1f8baae28d096624bd47d33d2d179ec479d47720",
        "binary_path": "/runtime/llama-server",
        "binary_size_bytes": 30840,
        "binary_sha256": "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616",
    }


def test_a22n_compose_override_is_test_only_and_keeps_default_vm113_pin():
    override = (ROOT / "compose.a22n-llama-router.yaml").read_text(encoding="utf-8")
    default = (ROOT.parent / "e2" / "compose.llama-router.yaml").read_text(encoding="utf-8")

    assert "image: " + IMAGE_ID in override
    assert "pull_policy: never" in override
    assert "ports:" not in override
    assert "networks:" not in override
    assert "sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46" in default


def test_russian_fixture_selects_the_test_only_runtime_override():
    runner = (ROOT / "run_news_model_fixture.sh").read_text(encoding="utf-8")
    selection = runner[runner.index('if [[ "$variant" == news-russian ]]; then'):]

    assert '"$code/deployment/e8/compose.a22n-llama-router.yaml"' in selection
    assert selection.index('"$models/compose.llama-router.yaml"') < selection.index(
        '"$code/deployment/e8/compose.a22n-llama-router.yaml"',
    )
