"""Keep the A22-N-only llama runtime bound to its verified image archive."""

import json
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import uuid

import pytest

import a22n_runtime_image_pin as image_pin
from a22n_runtime_image_pin import load_pins


ROOT = Path(__file__).parent
IMAGE_ID = "sha256:fa7f1062c06e46dba2c0346cb22cdecb08757072d54eb7722f7e51874d4a6256"
CONFIG_ID = "sha256:4c844adc1f64132c2b259e151266d2ffed23f25d3c4c1463e64cb3f44dc738d9"


def test_a22n_runtime_lock_binds_archive_images_and_approved_binary():
    lock_path = ROOT / "a22n-runtime-image.lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))

    assert lock["schema_version"] == 2
    assert lock["scope"] == "a22n-news-ru-inspur-test-only"
    assert lock["agent_version"] == "0.15.28"
    assert lock["test_volume_uuid"] == "7d98e85c-89b0-427d-a602-e6918991106c"
    assert re.fullmatch(r"[0-9a-f]{64}", lock["image_archive_sha256"])
    assert set(lock["target_descriptor_ids"]) == {
        "postgres", "opencode_editorial_base", "llama_router", "news_prepare", "model_gateway",
    }
    assert set(lock["config_ids"]) == set(lock["target_descriptor_ids"])
    assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", image) for image in lock["target_descriptor_ids"].values())
    assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", image) for image in lock["config_ids"].values())
    assert lock["target_descriptor_ids"]["llama_router"] == IMAGE_ID
    assert lock["config_ids"]["llama_router"] == CONFIG_ID
    assert lock["target_descriptor_ids"]["llama_router"] != CONFIG_ID
    assert lock["llama_cpp"] == {
        "release_tag": "b12649",
        "source_commit": "1f8baae28d096624bd47d33d2d179ec479d47720",
        "binary_path": "/runtime/llama-server",
        "binary_size_bytes": 30840,
        "binary_sha256": "818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616",
    }
    assert load_pins(lock_path) == (
        lock["target_descriptor_ids"]["postgres"], lock["target_descriptor_ids"]["opencode_editorial_base"],
        lock["target_descriptor_ids"]["llama_router"], lock["target_descriptor_ids"]["news_prepare"],
        lock["target_descriptor_ids"]["model_gateway"], lock["test_volume_uuid"],
    )
    schema = json.loads((ROOT / "a22n-runtime-image.lock.schema.json").read_text(encoding="utf-8"))
    assert schema["properties"]["schema_version"] == {"const": 2}
    assert schema["properties"]["target_descriptor_ids"]["description"].startswith("OCI target descriptor")
    assert schema["properties"]["config_ids"]["description"].startswith("Independent OCI/Docker config")


def test_docker29_compose_references_are_named_aliases_bound_to_target_ids():
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    runner = (ROOT / "run_news_model_fixture.sh").read_text(encoding="utf-8")
    compose = (ROOT / "compose.a22n-llama-router.yaml").read_text(encoding="utf-8")
    for role, alias_prefix, id_variable in (
        ("llama_router", "max-postiz-a22n-llama-router-e8", "A22N_LLAMA_ROUTER_ID"),
        ("news_prepare", "max-postiz-news-prepare-e8", "A22N_NEWS_PREPARE_ID"),
        ("model_gateway", "max-postiz-news-model-gateway-e8", "A22N_MODEL_GATEWAY_ID"),
    ):
        target = lock["target_descriptor_ids"][role]
        assert alias_prefix in runner or alias_prefix in compose
        assert f"{id_variable}#sha256:" in runner
        assert target not in lock["config_ids"].values() or target == lock["config_ids"][role]
    assert "A22N_LLAMA_ROUTER_IMAGE" in compose
    assert "docker image tag \"$A22N_LLAMA_ROUTER_ID\" \"$A22N_LLAMA_ROUTER_IMAGE\"" in runner
    assert 'docker image inspect -f \'{{.Id}}\' "$A22N_LLAMA_ROUTER_IMAGE"' in runner


@pytest.mark.parametrize("pin_map", ["target_descriptor_ids", "config_ids"])
@pytest.mark.parametrize("field", ["postgres", "opencode_editorial_base", "llama_router", "news_prepare", "model_gateway"])
def test_a22n_pin_reader_rejects_changed_or_unexpected_image_ids(tmp_path, pin_map, field):
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    lock[pin_map][field] = "sha256:" + "0" * 64
    path = tmp_path / "lock.json"
    path.write_text(json.dumps(lock), encoding="utf-8")

    with pytest.raises(ValueError, match="A22N_RUNTIME_IMAGE_LOCK_INVALID"):
        load_pins(path)


def _write_archive(path: Path, *, wrong_platform=False, unsafe_member=False, corrupt_layer=False):
    roles = ("postgres", "opencode_editorial_base", "llama_router", "news_prepare", "model_gateway")
    blobs = {}
    image_refs = {}
    config_ids = {}
    docker_manifest = []
    root_descriptors = []
    for role in roles:
        service = {"news_prepare": "news-prepare", "model_gateway": "model-gateway"}.get(role)
        labels = {"com.docker.compose.service": service} if service else {}
        layer_raw = f"synthetic layer for {role}".encode()
        layer_digest = hashlib.sha256(layer_raw).hexdigest()
        layer_path = "blobs/sha256/" + layer_digest
        blobs[layer_path] = (b"X" * len(layer_raw)
                             if corrupt_layer and role == "llama_router" else layer_raw)
        config_raw = json.dumps({
            "architecture": "arm64" if wrong_platform and role == "llama_router" else "amd64",
            "os": "linux",
            "author": role,
            "config": {"Labels": labels},
            "rootfs": {"type": "layers", "diff_ids": []},
        }, sort_keys=True, separators=(",", ":")).encode()
        config_digest = hashlib.sha256(config_raw).hexdigest()
        config_ref = "sha256:" + config_digest
        config_ids[role] = config_ref
        blobs["blobs/sha256/" + config_digest] = config_raw

        image_manifest = {
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {"mediaType": "application/vnd.oci.image.config.v1+json",
                       "digest": config_ref, "size": len(config_raw)},
            "layers": [{
                "mediaType": "application/vnd.oci.image.layer.v1.tar",
                "digest": "sha256:" + layer_digest,
                "size": len(layer_raw),
            }],
        }
        manifest_raw = json.dumps(image_manifest, sort_keys=True, separators=(",", ":")).encode()
        manifest_digest = hashlib.sha256(manifest_raw).hexdigest()
        manifest_ref = "sha256:" + manifest_digest
        blobs["blobs/sha256/" + manifest_digest] = manifest_raw

        if role in {"news_prepare", "model_gateway"}:
            attestation_raw = b'{"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json"}'
            attestation_digest = hashlib.sha256(attestation_raw).hexdigest()
            blobs["blobs/sha256/" + attestation_digest] = attestation_raw
            child = {
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "digest": manifest_ref,
                "size": len(manifest_raw),
                "platform": {"architecture": "amd64", "os": "linux"},
            }
            attestation = {
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "digest": "sha256:" + attestation_digest,
                "size": len(attestation_raw),
                "annotations": {
                    "vnd.docker.reference.digest": manifest_ref,
                    "vnd.docker.reference.type": "attestation-manifest",
                },
                "platform": {"architecture": "unknown", "os": "unknown"},
            }
            index_raw = json.dumps({
                "schemaVersion": 2,
                "mediaType": "application/vnd.oci.image.index.v1+json",
                "manifests": [child, attestation],
            }, sort_keys=True, separators=(",", ":")).encode()
            index_digest = hashlib.sha256(index_raw).hexdigest()
            image_ref = "sha256:" + index_digest
            blobs["blobs/sha256/" + index_digest] = index_raw
            media_type = "application/vnd.oci.image.index.v1+json"
        else:
            image_ref = manifest_ref
            media_type = "application/vnd.oci.image.manifest.v1+json"

        image_refs[role] = image_ref
        root_descriptors.append({
            "mediaType": media_type,
            "digest": image_ref,
            "size": len(blobs["blobs/sha256/" + image_ref[7:]]),
        })
        docker_manifest.append({"Config": "blobs/sha256/" + config_digest,
                                "RepoTags": None, "Layers": [layer_path]})

    root_index = {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
                  "manifests": root_descriptors}
    root_files = {
        "index.json": json.dumps(root_index, sort_keys=True, separators=(",", ":")).encode(),
        "manifest.json": json.dumps(docker_manifest, sort_keys=True, separators=(",", ":")).encode(),
        "oci-layout": b'{"imageLayoutVersion":"1.0.0"}',
    }
    with tarfile.open(path, "w:gz") as archive:
        for directory in ("blobs", "blobs/sha256"):
            info = tarfile.TarInfo(directory)
            info.type = tarfile.DIRTYPE
            archive.addfile(info)
        for name, raw in sorted({**blobs, **root_files}.items()):
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            archive.addfile(info, io.BytesIO(raw))
        if unsafe_member:
            info = tarfile.TarInfo("outside")
            info.type = tarfile.SYMTYPE
            info.linkname = "../../outside"
            archive.addfile(info)
    return image_refs, config_ids


def test_archive_verification_streams_and_matches_locked_digest(tmp_path, monkeypatch):
    archive = tmp_path / "images.tar.gz"
    image_refs, config_ids = _write_archive(archive)
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    lock["target_descriptor_ids"] = image_refs
    lock["config_ids"] = config_ids
    lock["image_archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(image_pin, "EXPECTED", lock)
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")

    assert image_pin.verify_archive(lock_path, archive) == (
        archive.stat().st_size, hashlib.sha256(archive.read_bytes()).hexdigest(),
    )
    archive.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="A22N_IMAGE_ARCHIVE_DIGEST_MISMATCH"):
        image_pin.verify_archive(lock_path, archive)


def test_archive_verification_rejects_config_set_mismatch(tmp_path, monkeypatch):
    archive = tmp_path / "images.tar.gz"
    image_refs, config_ids = _write_archive(archive)
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    lock["target_descriptor_ids"] = image_refs
    lock["config_ids"] = config_ids
    lock["config_ids"]["llama_router"] = "sha256:" + "0" * 64
    lock["image_archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(image_pin, "EXPECTED", lock)
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")

    with pytest.raises(ValueError, match="A22N_IMAGE_ARCHIVE_SERVICE_MAP_MISMATCH"):
        image_pin.verify_archive(lock_path, archive)


def test_archive_verification_rejects_non_regular_members(tmp_path, monkeypatch):
    archive = tmp_path / "images.tar.gz"
    image_refs, config_ids = _write_archive(archive, unsafe_member=True)
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    lock["target_descriptor_ids"] = image_refs
    lock["config_ids"] = config_ids
    lock["image_archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(image_pin, "EXPECTED", lock)
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")

    with pytest.raises(ValueError, match="A22N_IMAGE_ARCHIVE_MANIFEST_INVALID"):
        image_pin.verify_archive(lock_path, archive)


def test_archive_verification_rejects_wrong_platform_config(tmp_path, monkeypatch):
    archive = tmp_path / "images.tar.gz"
    image_refs, config_ids = _write_archive(archive, wrong_platform=True)
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    lock["target_descriptor_ids"] = image_refs
    lock["config_ids"] = config_ids
    lock["image_archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(image_pin, "EXPECTED", lock)
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")

    with pytest.raises(ValueError, match="A22N_IMAGE_ARCHIVE_PLATFORM_MISMATCH"):
        image_pin.verify_archive(lock_path, archive)


def test_archive_verification_hashes_layer_bytes_even_when_archive_sha_matches(tmp_path, monkeypatch):
    archive = tmp_path / "images.tar.gz"
    image_refs, config_ids = _write_archive(archive, corrupt_layer=True)
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    lock["target_descriptor_ids"] = image_refs
    lock["config_ids"] = config_ids
    lock["image_archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(image_pin, "EXPECTED", lock)
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")

    with pytest.raises(ValueError, match="A22N_IMAGE_ARCHIVE_LAYER_DIGEST_MISMATCH"):
        image_pin.verify_archive(lock_path, archive)


def test_archive_parser_receives_the_hashed_open_file_descriptor(tmp_path, monkeypatch):
    archive = tmp_path / "images.tar.gz"
    image_refs, config_ids = _write_archive(archive)
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    lock["target_descriptor_ids"] = image_refs
    lock["config_ids"] = config_ids
    lock["image_archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(image_pin, "EXPECTED", lock)
    lock_path = tmp_path / "lock.json"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")
    parser = image_pin._archive_config_ids
    observed_streams = []

    def record_stream(stream):
        observed_streams.append((hasattr(stream, "fileno"), stream.closed, stream.fileno() >= 0))
        return parser(stream)

    monkeypatch.setattr(image_pin, "_archive_config_ids", record_stream)
    image_pin.verify_archive(lock_path, archive)

    assert observed_streams == [(True, False, True)]


def test_a22n_compose_override_is_test_only_and_keeps_default_vm113_pin():
    override = (ROOT / "compose.a22n-llama-router.yaml").read_text(encoding="utf-8")
    default = (ROOT.parent / "e2" / "compose.llama-router.yaml").read_text(encoding="utf-8")
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))

    assert lock["target_descriptor_ids"]["llama_router"] == IMAGE_ID
    assert "image: ${A22N_LLAMA_ROUTER_IMAGE:?" in override
    assert "pull_policy: never" in override
    for service in ("news-prepare", "news-prepare-schema", "news-metrics-role-init",
                    "news-prepare-opencode", "model-gateway"):
        match = re.search(rf"(?ms)^  {re.escape(service)}:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)", override)
        assert match is not None
        service_block = match.group(1)
        assert "build: !reset null" in service_block
        assert "image:" in service_block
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
    assert 'export A22N_LLAMA_ROUTER_ID=${image_pins[2]}' in runner
    assert 'export A22N_NEWS_PREPARE_ID=${image_pins[3]}' in runner
    assert 'export A22N_MODEL_GATEWAY_ID=${image_pins[4]}' in runner
    assert 'export A22N_LLAMA_ROUTER_IMAGE="max-postiz-a22n-llama-router-e8:${A22N_LLAMA_ROUTER_ID#sha256:}"' in runner
    assert 'expected_volume_uuid=${image_pins[5]}' in runner
    assert 'dc build --pull=false model-gateway news-prepare' not in runner
    assert 'a22n_runtime_image_pin.py" --verify-archive' in runner
    assert '"${E8_FIXTURE_VOLUME_UUID:-}" == "$expected_volume_uuid"' in runner
    assert 'test "$(findmnt -n -o UUID -T "$bundle")" = "$expected_volume_uuid"' in runner


def test_actual_compose_merge_removes_build_and_public_ports(tmp_path):
    docker = shutil.which("docker.exe") or shutil.which("docker")
    if not docker:
        pytest.skip("Docker Compose CLI is unavailable")
    version = subprocess.run([docker, "compose", "version"], capture_output=True,
                             text=True, timeout=10, check=False)
    if version.returncode:
        pytest.skip("Docker Compose plugin is unavailable")

    project_root = ROOT.parents[2]
    compose_files = [
        project_root / "multifunctional-platform/profiles/compose.news-prepare.yaml",
        project_root / "multifunctional-platform/deployment/e2/compose.llama-router.yaml",
        ROOT / "compose.a22n-llama-router.yaml",
        project_root / "multifunctional-platform/profiles/compose.news-prepare-ru.yaml",
        ROOT / "compose.news-prepare-fixture.yaml",
    ]
    variables = set()
    for path in compose_files:
        variables.update(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", path.read_text(encoding="utf-8")))
    lock = json.loads((ROOT / "a22n-runtime-image.lock.json").read_text(encoding="utf-8"))
    image_tags = {
        "EDITORIAL_BASE": "max-postiz-editorial-base:verified",
        "NEWS_PREPARE_IMAGE": "max-postiz-news-prepare-e8:" + lock["target_descriptor_ids"]["news_prepare"][7:],
        "MODEL_GATEWAY_IMAGE": "max-postiz-news-model-gateway-e8:" + lock["target_descriptor_ids"]["model_gateway"][7:],
        "A22N_NEWS_PREPARE_IMAGE": "max-postiz-news-prepare-e8:" + lock["target_descriptor_ids"]["news_prepare"][7:],
        "A22N_MODEL_GATEWAY_IMAGE": "max-postiz-news-model-gateway-e8:" + lock["target_descriptor_ids"]["model_gateway"][7:],
        "A22N_LLAMA_ROUTER_IMAGE": "max-postiz-a22n-llama-router-e8:" + lock["target_descriptor_ids"]["llama_router"][7:],
    }
    secret_root = tmp_path / "secrets"
    secret_root.mkdir()
    env_values = {}
    for name in sorted(variables):
        if name in image_tags:
            value = image_tags[name]
        elif name.endswith(("_SECRET_FILE", "_HOST_FILE")):
            secret = secret_root / name.lower()
            secret.write_text("synthetic-placeholder\n", encoding="utf-8")
            value = secret.as_posix()
        elif name.endswith(("_HOST_DIR", "_ASSETS", "_DIR", "_ROOT")) or name == "E8_MODELS_DIR":
            directory = tmp_path / name.lower()
            directory.mkdir(exist_ok=True)
            value = directory.as_posix()
        elif name.endswith("_SUBNET"):
            value = "10.246.0.0/24"
        elif name.endswith("_NETWORK"):
            value = "a22n-test-" + name.lower().replace("_network", "")
        elif "SHA256" in name:
            value = "a" * 64
        elif name == "EDITORIAL_INSTANCE_ID":
            value = "e8-news-a22n-config"
        elif name.endswith("_DATABASE_NAME"):
            value = "e8_news_a22n_config"
        elif name.endswith("_USER"):
            value = "a22n_test"
        elif name == "E8_FIXTURE_DATABASE_HOST":
            value = "a22n-fixture-postgres"
        elif name.endswith("_CPUS"):
            value = "2"
        elif name.endswith("_TOKENS"):
            value = "4096"
        else:
            value = "300"
        env_values[name] = value
    env_file = tmp_path / "compose.env"
    env_file.write_text("".join(f"{name}={value}\n" for name, value in env_values.items()),
                        encoding="utf-8")

    argv = [docker, "compose", "-p", "a22n-config-" + uuid.uuid4().hex[:12],
            "--env-file", str(env_file)]
    for compose in compose_files:
        argv.extend(("-f", str(compose)))
    argv.extend(("config", "--format", "json"))
    keep_env = ("PATH", "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                "TEMP", "TMP", "COMSPEC", "PATHEXT")
    clean_env = {key: os.environ[key] for key in keep_env if key in os.environ}
    result = subprocess.run(argv, cwd=project_root, capture_output=True, timeout=30,
                            check=False, env=clean_env)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")[:2000]
    merged = json.loads(result.stdout)
    services = merged["services"]
    expected_services = ("news-prepare", "news-prepare-schema", "news-metrics-role-init",
                         "news-prepare-opencode", "model-gateway", "llama-router")
    assert all(name in services for name in expected_services)
    assert all("build" not in services[name] for name in expected_services[:-1])
    assert all("ports" not in services[name] for name in expected_services)
    assert services["llama-router"]["image"] == image_tags["A22N_LLAMA_ROUTER_IMAGE"]
    assert services["model-gateway"]["image"] == image_tags["MODEL_GATEWAY_IMAGE"]
    for name in expected_services[:4]:
        assert services[name]["image"] == image_tags["NEWS_PREPARE_IMAGE"]
