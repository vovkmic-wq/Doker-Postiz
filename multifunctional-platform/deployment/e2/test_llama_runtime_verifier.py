"""Safety gates for the pinned llama.cpp runtime image builder."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "llama-runtime-context"))
from verify_runtime import install, load_approved_lock  # noqa: E402


def test_unapproved_candidate_is_rejected_before_asset_access(tmp_path):
    lock = tmp_path / "runtime.lock.json"
    lock.write_text(json.dumps({"approved_for_execution": False}), encoding="utf-8")

    with pytest.raises(ValueError, match="not approved for execution"):
        install(tmp_path / "not-present.tar.gz", tmp_path / "not-present.deb", lock,
                tmp_path / "runtime")


@pytest.mark.parametrize("value", [None, 0, "true", "approved"])
def test_missing_or_non_boolean_approval_is_rejected(tmp_path, value):
    lock = tmp_path / "runtime.lock.json"
    lock.write_text(json.dumps({"approved_for_execution": value}), encoding="utf-8")

    with pytest.raises(ValueError, match="not approved for execution"):
        install(tmp_path / "not-present.tar.gz", tmp_path / "not-present.deb", lock,
                tmp_path / "runtime")


def test_provenance_mismatch_is_rejected_even_if_approval_flag_is_true(tmp_path):
    lock = tmp_path / "runtime.lock.json"
    lock.write_text(json.dumps({
        "approved_for_execution": True,
        "attestation_verified": True,
        "release_tag_matches_attestation_source": False,
        "release_tag_commit": "a" * 40,
        "attestation_source_commit": "b" * 40,
    }), encoding="utf-8")

    with pytest.raises(ValueError, match="provenance is not approved"):
        load_approved_lock(lock)


def test_runtime_dockerfile_checks_lock_before_copying_unapproved_archive():
    dockerfile = Path(__file__).with_name("llama-runtime-context") / "Dockerfile"
    text = dockerfile.read_text(encoding="utf-8")
    assert text.index("--check-lock") < text.index("COPY llama-b12649-bin-ubuntu-x64.tar.gz")


def test_approved_runtime_lock_pins_attested_b12649_source_and_cpu_asset():
    lock_path = Path(__file__).with_name("llama-runtime-context") / "runtime.lock.json"
    lock = load_approved_lock(lock_path)
    source = "1f8baae28d096624bd47d33d2d179ec479d47720"
    binary = "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616"
    assert lock["repository"] == "ggml-org/llama.cpp"
    assert lock["release_tag"] == "b12649"
    assert lock["source_commit"] == source
    assert lock["release_tag_commit"] == lock["attestation_source_commit"] == source
    assert lock["release_tag_matches_attestation_source"] is True
    assert lock["attestation_verified"] is True
    assert lock["approved_for_execution"] is True
    assert lock["artifact"] == "llama-b12649-bin-ubuntu-x64.tar.gz"
    assert lock["artifact_sha256"] == "619afdef397198af6f03aa5ed892e5d1cf6e156b2c4183a10ee38d0e04840fe1"
    assert lock["llama_server_sha256"] == binary
    assert lock["runtime_files_sha256"]["llama-server"] == binary
    assert lock["libgomp_deb_sha256"] == "48fec46bda7f5b1638b9e959889bfbc20491247d402d120bb152687eb48143d7"


def test_llama_compose_is_internal_read_only_and_uses_pinned_runtime():
    compose = Path(__file__).with_name("compose.llama.yaml").read_text(encoding="utf-8")
    assert compose.count("image: max-postiz-llama-runtime:b12649-1f8baae") == 1
    assert compose.count("target: /artifacts/model.gguf") == 3
    assert compose.count("create_host_path: false") == 3
    assert "healthcheck:" in compose
    locks = json.loads(Path(__file__).with_name("models.lock.json").read_text())
    for artifact in locks["artifacts"].values():
        assert f'LLAMA_WEIGHTS_SHA256: {artifact["sha256"]}' in compose
    assert "internal: true" in compose
    assert "read_only: true" in compose
    assert "cap_drop: [ALL]" in compose
    assert "security_opt: [no-new-privileges:true]" in compose
    assert "ports:" not in compose
    assert "network_mode:" not in compose


def test_ministral_default_context_fits_measured_template_and_output_budget():
    import yaml

    config = yaml.safe_load(Path(__file__).with_name("compose.llama.yaml").read_bytes())
    context = config["services"]["ministral"]["environment"]["LLAMA_CONTEXT_SIZE"]
    default_tokens = int(context.removeprefix("${LLAMA_CONTEXT_SIZE:-").removesuffix("}"))
    # The pinned chat template consumed 550 tokens for the synthetic lemon question.
    assert default_tokens >= 550 + 64


@pytest.mark.parametrize("dockerfile", [
    "Dockerfile.madlad", "Dockerfile.supervisor", "Dockerfile.recovery-test",
    "llama-runtime-context/Dockerfile",
])
def test_every_e2_image_rejects_non_01528_base_before_adding_payload(dockerfile):
    path = Path(__file__).parent / dockerfile
    text = path.read_text(encoding="utf-8")
    guard = ("importlib.metadata as m, max_postiz_agent as p; "
             "assert p.__version__ == '0.15.28'; "
             "assert m.version('max-postiz-agent') == '0.15.28'")
    assert guard in text
    assert text.index(guard) < text.index("COPY ")
