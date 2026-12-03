"""Synthetic offline tests for the canonical candidate-only prestart validator."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import a22n_canonical_prestart as canonical

SYNTHETIC_SECRET = b"synthetic-model-gateway-token"

EXPECTED_RUNTIME_SERVICES = {
    "postiz-db", "redis", "elasticsearch", "temporal", "postiz", "editorial-api",
    "editorial-integration", "profile-api", "news-poll-worker", "news-metrics-role-init",
    "news-prepare-schema", "news-prepare", "news-prepare-opencode", "model-gateway",
    "llama-router",
}
SYNTHETIC_SERVICE_ROLES = {
    "postiz-db": "postiz_database", "redis": "postiz_cache", "elasticsearch": "search",
    "temporal": "workflow", "postiz": "postiz_ui", "editorial-api": "editorial_api",
    "editorial-integration": "editorial_integration", "profile-api": "profile_api",
    "news-poll-worker": "ingestion", "news-metrics-role-init": "metrics_role_initializer",
    "news-prepare-schema": "schema_initializer", "news-prepare": "prepare_worker",
    "news-prepare-opencode": "opencode_service_sidecar", "model-gateway": "per_profile_model_gateway",
    "llama-router": "model_router",
}


def _sha(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def canonical_fixture():
    image_digest = "a" * 64
    image_ref = f"registry.invalid/news/prepare@sha256:{image_digest}"
    compose = {
        "name": "news-synthetic",
        "services": {
            "news-prepare": {
                "image": image_ref,
                "pull_policy": "never",
                "read_only": True,
                "user": "10001:10001",
                "cap_drop": ["ALL"],
                "cap_add": [],
                "devices": [],
                "security_opt": ["no-new-privileges:true"],
                "ports": [],
                "networks": {"news-internal": {}},
                "volumes": [
                    {"type": "bind", "source": "/srv/max-postiz-e1/news-synthetic/settings",
                     "target": "/srv/editorial/settings", "read_only": True,
                     "bind": {"create_host_path": False}},
                    {"type": "volume", "source": "news-runtime",
                     "target": "/srv/editorial/data/opencode-runtime", "read_only": False,
                     "volume": {"nocopy": True}},
                ],
                "tmpfs": ["/tmp:rw,noexec,nosuid,nodev,size=32m,mode=755"],  # noqa: S108 - synthetic container tmpfs contract
                "deploy": {"resources": {"limits": {
                    "cpus": "1.0", "memory": "1G", "memory_swap": "1G", "pids": 128,
                }}},
                "environment": {
                    "EDITORIAL_NEWS_TRANSLATION_MODE": "none",
                    "MODEL_GATEWAY_TOKEN_FILE": "/run/secrets/model_gateway_token",
                },
                "secrets": [{"source": "model_gateway_token", "target": "/run/secrets/model_gateway_token"}],
                "restart": "unless-stopped",
                "init": True,
                "stop_grace_period": "10s",
                "depends_on": {"model-gateway": {"condition": "service_healthy"}},
                "healthcheck": {"test": ["CMD", "true"], "interval": "30s",
                                "timeout": "5s", "retries": 3, "start_period": "15s"},
                "entrypoint": [],
                "command": [],
            }
        },
        "networks": {
            "news-internal": {"internal": True, "external": False,
                              "ipam": {"config": [{"subnet": "172.30.10.0/28"}]}},
            "opencode_rpc": {"driver": "bridge", "internal": True, "external": False,
                             "ipam": {"config": [{"subnet": "172.30.11.0/28"}]}},
            "profile_model": {"driver": "bridge", "internal": True, "external": False,
                              "ipam": {"config": [{"subnet": "172.30.12.0/28"}]}},
        },
        "volumes": {"news-runtime": {}},
        "secrets": {"model_gateway_token": {
            "file": "/srv/max-postiz-e1/news-synthetic/secrets/model_gateway_token.fixture",
        }},
    }
    effective_config = {
        "entrypoint": [], "command": [], "user": "10001:10001",
        "working_dir": None, "hostname": None, "domainname": None, "platform": None,
        "environment": {
            "EDITORIAL_NEWS_TRANSLATION_MODE": "none",
            "MODEL_GATEWAY_TOKEN_FILE": "/run/secrets/model_gateway_token",
        },
        "secrets": [{"source": "model_gateway_token", "target": "/run/secrets/model_gateway_token",
                     "uid": "0", "gid": "0", "mode": 0o444,
                     "file_ref_sha256": hashlib.sha256(SYNTHETIC_SECRET).hexdigest()}],
        "depends_on": {"model-gateway": {"condition": "service_healthy",
                                           "restart": False, "required": True}},
        "lifecycle": {"init": True, "pull_policy": "never", "restart": "unless-stopped",
                      "stop_grace_period_ms": 10000},
        "healthcheck": {"test": ["CMD", "true"], "interval_ms": 30000,
                        "timeout_ms": 5000, "retries": 3, "start_period_ms": 15000,
                        "start_interval_ms": None, "disable": False},
        "resources": {"cpu_millis": 1000, "memory_bytes": 1024**3,
                      "memory_swap_bytes": 1024**3, "pids_limit": 128},
        "security": {"read_only": True, "user": "10001:10001", "privileged": False,
                     "cap_drop": ["ALL"], "cap_add": [], "devices": [],
                     "security_opt": ["no-new-privileges:true"], "pid_mode": "private",
                     "ipc_mode": "private", "uts_mode": "private", "cgroup_mode": "private"},
        "mounts": [
            {"type": "volume", "source": "news-runtime",
             "target": "/srv/editorial/data/opencode-runtime", "read_only": False, "nocopy": True},
            {"type": "bind", "source": "/srv/max-postiz-e1/news-synthetic/settings",
             "target": "/srv/editorial/settings", "read_only": True,
             "create_host_path": False, "propagation": "rprivate", "source_sha256": "f" * 64},
            {"type": "tmpfs", "target": "/tmp", "size_bytes": 32 * 1024**2,  # noqa: S108 - synthetic container tmpfs contract
             "mode": 0o755, "uid": 0, "gid": 0, "read_only": False},
        ], "networks": [{"name": "news-internal", "aliases": [],
                                      "ipv4_address": None, "ipv6_address": None}],
        "network_mode": None, "ports": [], "expose": [],
        "labels": {}, "logging": None, "sysctls": {}, "group_add": [], "runtime": None,
        "ulimits": {}, "oom_kill_disable": None, "oom_score_adj": None, "shm_size_bytes": None,
    }
    inputs = [{"path": "fixture.invalid/compose.yaml", "sha256": "b" * 64}]
    roles = deepcopy(SYNTHETIC_SERVICE_ROLES)
    manifest = {
        "schema_version": 1, "manifest_id": "synthetic-complete-fixture", "status": "complete",
        "agent_version": "0.15.28", "compose_inputs_in_merge_order": inputs,
        "service_roles": roles, "missing_production_services": [], "missing_production_pins": [],
    }
    services = {}
    lock_services = {}
    for index, name in enumerate(sorted(EXPECTED_RUNTIME_SERVICES), start=1):
        digest = f"{index:064x}"
        service = deepcopy(compose["services"]["news-prepare"])
        service["image"] = f"registry.invalid/news/{name}@sha256:{digest}"
        service["networks"] = {"news-internal": {}}
        effective = deepcopy(effective_config)
        allowlist = ["EDITORIAL_NEWS_TRANSLATION_MODE", "MODEL_GATEWAY_TOKEN_FILE"] if name == "news-prepare" else []
        if name != "news-prepare":
            service["volumes"] = []
            service["tmpfs"] = []
            service["environment"] = {}
            service["secrets"] = []
            service.pop("stop_grace_period")
            service.pop("depends_on")
            service.pop("healthcheck")
            effective["mounts"] = []
            effective["environment"] = {}
            effective["secrets"] = []
            effective["depends_on"] = {}
            effective["lifecycle"]["stop_grace_period_ms"] = None
            effective["healthcheck"] = None
        if name == "news-prepare":
            service["networks"]["opencode_rpc"] = {"ipv4_address": "172.30.11.2"}
            effective["networks"] = [
                {"name": "news-internal", "aliases": [], "ipv4_address": None, "ipv6_address": None},
                {"name": "opencode_rpc", "aliases": [], "ipv4_address": "172.30.11.2", "ipv6_address": None},
            ]
        elif name == "news-prepare-opencode":
            service["networks"] = {
                "opencode_rpc": {"ipv4_address": "172.30.11.3"},
                "profile_model": {},
            }
            effective["networks"] = [
                {"name": "opencode_rpc", "aliases": [], "ipv4_address": "172.30.11.3", "ipv6_address": None},
                {"name": "profile_model", "aliases": [], "ipv4_address": None, "ipv6_address": None},
            ]
        else:
            effective["networks"] = [{"name": "news-internal", "aliases": [],
                                       "ipv4_address": None, "ipv6_address": None}]
        services[name] = service
        lock_services[name] = {
            "role": roles[name], "image_ref": service["image"], "image_id": f"sha256:{index + 1000:064x}",
            "image_config_sha256": f"{index + 200:064x}",
            "source_receipt_sha256": f"{index + 300:064x}",
            "build_receipt_sha256": f"{index + 400:064x}",
            "environment_allowlist": allowlist, "effective_config": effective,
        }
    compose["services"] = services
    lock = {
        "schema_version": 1, "scope": "a22n-canonical-news-ru-candidate-only",
        "instance_id": "news-synthetic", "agent_version": "0.15.28",
        "project_name": "news-synthetic", "compose_cli_version": "v2.40.3",
        "manifest_sha256": _sha(manifest), "canonical_compose_sha256": _sha(compose),
        "compose_inputs": inputs, "roles": roles,
        "services": lock_services,
        "networks": {
            "news-internal": {
                "driver": None, "internal": True, "external": False, "name": None,
                "ipam_subnets": ["172.30.10.0/28"], "external_expected_internal": None,
            },
            "opencode_rpc": {
                "driver": "bridge", "internal": True, "external": False, "name": None,
                "ipam_subnets": ["172.30.11.0/28"], "external_expected_internal": None,
            },
            "profile_model": {
                "driver": "bridge", "internal": True, "external": False, "name": None,
                "ipam_subnets": ["172.30.12.0/28"], "external_expected_internal": None,
            },
        },
        "volumes": {"news-runtime": {"name": None, "driver": None,
                                       "external": False, "options": {}}},
        "secret_file_refs": {"model_gateway_token": hashlib.sha256(SYNTHETIC_SECRET).hexdigest()},
        "secret_file_policy": {"model_gateway_token": {"uid": 10001, "gid": 10001, "mode": 0o400}},
        "protected_root_policy": {"uid": 0, "gid": 0},
        "allowed_bind_roots": ["/srv/max-postiz-e1/news-synthetic"], "resource_policy": {
            "minimum_free_bytes": 1024, "minimum_free_inodes": 100,
        },
    }
    bindings = {"schema_version": 1, "instance_id": "news-synthetic", "services": roles}
    # Hashes bind the synthetic stack and manifest; they are not production receipts.
    lock["canonical_compose_sha256"] = _sha(compose)
    return compose, bindings, lock, manifest


def _synthetic_file_metadata(info, path=None):
    if path is not None and Path(path).name == "max-postiz-e1":
        return 0, 0, 0o700 if os.name == "nt" else stat.S_IMODE(info.st_mode)
    if os.name == "nt":
        mode = 0o700 if stat.S_ISDIR(info.st_mode) else 0o400
        return 10001, 10001, mode
    return canonical._file_metadata(info, path)


def _build_candidate(compose, bindings, lock, manifest, *, filesystem_root=None,
                     secret_payload=SYNTHETIC_SECRET, mutate_filesystem=None,
                     pin_secret_metadata=True, protected_root_identity=(0, 0)):
    """Build with isolated synthetic host paths; no Docker or runtime is used."""
    temp = tempfile.TemporaryDirectory() if filesystem_root is None else None
    root = Path(temp.name) if temp is not None else Path(filesystem_root)
    root.mkdir(parents=True, exist_ok=True)
    instance_root = root / "srv" / "max-postiz-e1" / lock["instance_id"]
    settings = instance_root / "settings"
    secrets = instance_root / "secrets"
    settings.mkdir(parents=True, exist_ok=True)
    secrets.mkdir(parents=True, exist_ok=True)
    (settings / "source.json").write_bytes(b'{"fixture":"stable"}\n')
    secret_file = secrets / "model_gateway_token.fixture"
    secret_file.write_bytes(secret_payload)
    if os.name != "nt":
        os.chmod(instance_root.parent, 0o755)  # noqa: S103 - synthetic directory fixture
        os.chmod(instance_root, 0o700)
        os.chmod(secrets, 0o700)
        os.chmod(secret_file, 0o400)
    if isinstance(compose, dict) and isinstance(compose.get("services"), dict):
        for service_name, service in compose["services"].items():
            if not isinstance(service, dict):
                continue
            for mount in service.get("volumes", []):
                if not isinstance(mount, dict) or mount.get("type") != "bind":
                    continue
                digest = canonical._bind_source_digest(mount["source"], root, test_filesystem=True)
                pin = lock["services"][service_name]["effective_config"]["mounts"]
                for expected in pin:
                    if expected.get("type") == "bind" and (
                        expected.get("source"), expected.get("target")
                    ) == (mount["source"], mount["target"]):
                        expected["source_sha256"] = digest
    if mutate_filesystem is not None:
        mutate_filesystem(root, settings, secrets, secret_file)
    info = secret_file.stat()
    metadata = _synthetic_file_metadata(info, secret_file)
    if pin_secret_metadata and stat.S_ISREG(info.st_mode):
        lock["secret_file_policy"]["model_gateway_token"] = {
            "uid": metadata[0], "gid": metadata[1], "mode": metadata[2]
        }
    try:
        def metadata_for_host(info, path=None):
            uid, gid, mode = _synthetic_file_metadata(info, path)
            if path is not None and Path(path).name == "max-postiz-e1":
                uid, gid = protected_root_identity
            return uid, gid, mode

        with patch.object(canonical, "_file_metadata", side_effect=metadata_for_host):
            return canonical.build_candidate(
                compose, bindings, lock, manifest, filesystem_root=root,
                test_filesystem=True,
            )
    finally:
        if temp is not None:
            temp.cleanup()


def test_synthetic_complete_pins_build_candidate_only_and_execution_stays_closed():
    compose, bindings, lock, manifest = canonical_fixture()
    result = _build_candidate(compose, bindings, lock, manifest)
    assert result["plan_status"] == "candidate_only"
    assert result["agent_version"] == "0.15.28"
    assert set(result["services"]) == EXPECTED_RUNTIME_SERVICES
    assert result["services"]["postiz"]["role"] == "postiz_ui"
    assert result["services"]["news-prepare-opencode"]["security_policy"]["pid_mode"] == "private"
    assert result["services"]["news-prepare-opencode"]["effective_config_sha256"]
    assert result["networks"]["news-internal"]["ipam_subnets"] == ["172.30.10.0/28"]
    assert result["services"]["news-prepare"]["security_policy"]["pid_mode"] == "private"
    with pytest.raises(canonical.ExecutionGateError):
        canonical.require_news_russian_executable_plan(result)


@pytest.mark.parametrize("bad_user", ["00:10001", "0000:10001", "0:10001", "10001:001"])
def test_canonical_candidate_rejects_noncanonical_or_root_uid_gid(bad_user):
    compose, bindings, lock, manifest = canonical_fixture()
    compose["services"]["news-prepare"]["user"] = bad_user
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_HARDENING_REQUIRED"):
        _build_candidate(compose, bindings, lock, manifest)


def test_canonical_builder_fails_closed_for_wrong_agent_version_and_image_pin():
    compose, bindings, lock, manifest = canonical_fixture()
    wrong_version = deepcopy(manifest)
    wrong_version["agent_version"] = "0.15.27"
    wrong_version_lock = deepcopy(lock)
    wrong_version_lock["manifest_sha256"] = _sha(wrong_version)
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_MANIFEST_INCOMPLETE"):
        _build_candidate(compose, bindings, wrong_version_lock, wrong_version)

    compose, bindings, lock, manifest = canonical_fixture()
    compose["services"]["news-prepare"]["image"] = "registry.invalid/news/prepare:latest"
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_IMAGE_PIN_MISMATCH"):
        _build_candidate(compose, bindings, lock, manifest)


def test_canonical_image_manifest_ref_and_local_image_id_are_distinct_pins():
    compose, bindings, lock, manifest = canonical_fixture()
    image = lock["services"]["news-prepare"]
    assert image["image_ref"].rsplit(":", 1)[1] != image["image_id"].split(":", 1)[1]
    plan = _build_candidate(compose, bindings, lock, manifest)
    assert plan["plan_status"] == "candidate_only"

    compose, bindings, lock, manifest = canonical_fixture()
    compose["services"]["news-prepare"]["image"] = (
        "registry.invalid/replaced@sha256:" + "e" * 64
    )
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_IMAGE_PIN_MISMATCH"):
        _build_candidate(compose, bindings, lock, manifest)

    compose, bindings, lock, manifest = canonical_fixture()
    lock["services"]["news-prepare"]["image_id"] = "not-a-docker-image-id"
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_LOCK_SCHEMA_INVALID"):
        _build_candidate(compose, bindings, lock, manifest)


@pytest.mark.parametrize("security_opt", [
    ["no-new-privileges:true", "seccomp=unconfined"],
    ["no-new-privileges:true", "apparmor=unconfined"],
    ["no-new-privileges:true", "unreviewed-option"],
])
def test_canonical_builder_rejects_extra_or_unconfined_security_options(security_opt):
    compose, bindings, lock, manifest = canonical_fixture()
    compose["services"]["news-prepare"]["security_opt"] = security_opt
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_SECURITY_OPT_UNSAFE"):
        _build_candidate(compose, bindings, lock, manifest)


def test_canonical_lock_schema_requires_exact_security_option():
    _compose, _bindings, lock, _manifest = canonical_fixture()
    lock["services"]["news-prepare"]["effective_config"]["security"]["security_opt"].append(
        "seccomp=unconfined",
    )
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_LOCK_SCHEMA_INVALID"):
        canonical._validate_lock(lock)


def test_canonical_builder_rejects_manifest_hash_and_unknown_fields():
    compose, bindings, lock, manifest = canonical_fixture()
    lock["manifest_sha256"] = "f" * 64
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_MANIFEST_HASH_MISMATCH"):
        _build_candidate(compose, bindings, lock, manifest)

    compose, bindings, lock, manifest = canonical_fixture()
    lock["unreviewed"] = True
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_LOCK_SCHEMA_INVALID"):
        _build_candidate(compose, bindings, lock, manifest)


def test_canonical_schema_accepts_hyphenated_service_keys_and_rejects_invalid_role_keys():
    compose, bindings, lock, manifest = canonical_fixture()
    assert "news-prepare" in lock["roles"]
    assert _build_candidate(compose, bindings, lock, manifest)["plan_status"] == "candidate_only"

    compose, bindings, lock, manifest = canonical_fixture()
    lock["roles"]["Invalid-Service"] = lock["roles"].pop("news-prepare")
    lock["services"]["Invalid-Service"] = lock["services"].pop("news-prepare")
    compose["services"]["Invalid-Service"] = compose["services"].pop("news-prepare")
    lock["manifest_sha256"] = _sha({**manifest, "service_roles": lock["roles"]})
    manifest["service_roles"] = lock["roles"]
    lock["canonical_compose_sha256"] = _sha(compose)
    bindings["services"] = lock["roles"]
    with pytest.raises(canonical.CanonicalPrestartError, match="A22N_CANONICAL_LOCK_SCHEMA_INVALID"):
        _build_candidate(compose, bindings, lock, manifest)


def test_canonical_lock_rejects_ambiguous_underscore_instance_id():
    _compose, _bindings, lock, _manifest = canonical_fixture()
    lock["instance_id"] = "tenant_a"
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_INSTANCE_ID_INVALID|A22N_CANONICAL_LOCK_SCHEMA_INVALID"):
        canonical._validate_lock(lock)


def test_canonical_network_accepts_only_default_bridge_driver():
    compose, bindings, lock, manifest = canonical_fixture()
    compose["networks"]["news-internal"]["driver"] = "macvlan"
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_NETWORK_DRIVER_FORBIDDEN"):
        _build_candidate(compose, bindings, lock, manifest)

    _compose, _bindings, plugin_lock, _manifest = canonical_fixture()
    plugin_lock["networks"]["news-internal"]["driver"] = "macvlan"
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_LOCK_SCHEMA_INVALID"):
        canonical._validate_lock(plugin_lock)


def test_named_volume_rejects_host_backed_driver_options():
    compose, bindings, lock, manifest = canonical_fixture()
    compose["volumes"]["news-runtime"] = {
        "driver": "local",
        "driver_opts": {"type": "none", "o": "bind", "device": "/srv/host-data"},
    }
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_HOST_BACKED_VOLUME_FORBIDDEN"):
        _build_candidate(compose, bindings, lock, manifest)


def test_explicit_named_volume_must_be_instance_scoped():
    compose, bindings, lock, manifest = canonical_fixture()
    compose["volumes"]["news-runtime"]["name"] = "other-instance_news_opencode_runtime"
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_VOLUME_NAME_NOT_INSTANCE_SCOPED"):
        _build_candidate(compose, bindings, lock, manifest)


def test_explicit_named_volume_accepts_exact_instance_prefix():
    compose, bindings, lock, manifest = canonical_fixture()
    scoped_name = "news-synthetic_news-runtime"
    compose["volumes"]["news-runtime"]["name"] = scoped_name
    lock["volumes"]["news-runtime"]["name"] = scoped_name
    lock["canonical_compose_sha256"] = _sha(compose)
    assert _build_candidate(compose, bindings, lock, manifest)["plan_status"] == "candidate_only"


def test_volume_name_exact_match_prevents_overlapping_instance_prefix_collision():
    raw = {"volume": {"name": "abc_def_volume", "driver": None,
                       "external": False, "driver_opts": {}}}
    lock = {"volume": {"name": "abc_def_volume", "driver": None,
                       "external": False, "options": {}}}
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_VOLUME_NAME_NOT_INSTANCE_SCOPED"):
        canonical._volume_definitions(raw, lock, "abc")
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_INSTANCE_ID_INVALID"):
        canonical._volume_definitions(raw, lock, "abc_def")


def test_bind_source_rejects_symlink_component(tmp_path):
    compose, bindings, lock, manifest = canonical_fixture()

    def install_symlink(_root, settings, _secrets, _secret_file):
        outside = settings.parent / "outside"
        outside.mkdir()
        (settings / "source.json").unlink()
        settings.rmdir()
        try:
            settings.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"Windows symlink creation unavailable: {exc}")

    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_BIND_SOURCE_UNSAFE"):
        _build_candidate(compose, bindings, lock, manifest,
                         filesystem_root=tmp_path, mutate_filesystem=install_symlink)


def test_bind_tree_digest_detects_tampered_file():
    compose, bindings, lock, manifest = canonical_fixture()

    def tamper_tree(_root, settings, _secrets, _secret_file):
        (settings / "source.json").write_bytes(b'{"fixture":"changed"}\n')

    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_BIND_CONTENT_HASH_MISMATCH"):
        _build_candidate(compose, bindings, lock, manifest,
                         mutate_filesystem=tamper_tree)


def test_bind_file_digest_tracks_bytes_and_mode(tmp_path):
    root = tmp_path
    bind_file = root / "srv" / "max-postiz-e1" / "news-synthetic" / "settings" / "one.txt"
    bind_file.parent.mkdir(parents=True)
    bind_file.write_bytes(b"first")
    first = canonical._bind_source_digest(
        "/srv/max-postiz-e1/news-synthetic/settings/one.txt", root, test_filesystem=True
    )
    assert first == canonical._bind_source_digest(
        "/srv/max-postiz-e1/news-synthetic/settings/one.txt", root, test_filesystem=True
    )
    bind_file.write_bytes(b"second")
    second = canonical._bind_source_digest(
        "/srv/max-postiz-e1/news-synthetic/settings/one.txt", root, test_filesystem=True
    )
    assert first != second
    if os.name != "nt":
        bind_file.chmod(0o600)
        mode_changed = canonical._bind_source_digest(
            "/srv/max-postiz-e1/news-synthetic/settings/one.txt", root, test_filesystem=True
        )
        assert second != mode_changed


def test_production_candidate_fails_closed_when_secure_openat_is_unavailable(monkeypatch):
    compose, bindings, lock, manifest = canonical_fixture()
    monkeypatch.setattr(canonical, "_supports_dirfd_nofollow", lambda: False)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECURE_OPEN_UNAVAILABLE"):
        canonical.build_candidate(compose, bindings, lock, manifest)


@pytest.mark.skipif(os.name != "posix", reason="path-swap guarantee uses POSIX openat semantics")
def test_bind_descriptor_walk_rejects_component_replaced_with_symlink_before_open(tmp_path, monkeypatch):
    root = tmp_path
    source = root / "srv" / "max-postiz-e1" / "tenant-x" / "settings"
    source.mkdir(parents=True)
    (source / "config.json").write_text("{}", encoding="utf-8")
    outside = root / "outside"
    outside.mkdir()
    (outside / "config.json").write_text("{\"outside\":true}", encoding="utf-8")
    real_open = os.open
    swapped = False

    def swap_then_open(path, flags, *args, **kwargs):
        nonlocal swapped
        if (not swapped and path == "settings" and kwargs.get("dir_fd") is not None):
            swapped = True
            source.rename(root / "detached-settings")
            source.symlink_to(outside, target_is_directory=True)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(canonical.os, "open", swap_then_open)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_BIND_SOURCE_UNSAFE"):
        canonical._bind_source_digest(
            "/srv/max-postiz-e1/tenant-x/settings", root
        )
    assert swapped


@pytest.mark.parametrize("kind", ["bind_file", "bind_directory", "secret_file"])
def test_hashing_rejects_path_renamed_and_replaced_after_read(tmp_path, monkeypatch, kind):
    original = tmp_path / "srv" / "max-postiz-e1" / "tenant-x" / "settings"
    original.mkdir(parents=True)
    target = original / ("secret.txt" if kind == "secret_file" else "data.txt")
    target.write_bytes(b"first bytes")
    path = "/srv/max-postiz-e1/tenant-x/settings" if kind == "bind_directory" else str(
        target.relative_to(tmp_path).as_posix()
    )
    if kind != "bind_directory":
        path = "/" + path

    swapped = False
    def replace_target():
        nonlocal swapped
        if kind == "bind_directory":
            original.rename(original.with_name("settings-old"))
            original.mkdir()
            (original / "data.txt").write_bytes(b"replacement")
        else:
            target.rename(target.with_name(target.name + ".old"))
            target.write_bytes(b"replacement")
        swapped = True

    if canonical._supports_dirfd_nofollow():
        real_open = canonical._open_host_path
        open_count = 0

        def replace_before_revalidation(value, filesystem_root, code, **kwargs):
            nonlocal open_count
            open_count += 1
            if open_count == 2:
                replace_target()
            return real_open(value, filesystem_root, code, **kwargs)

        monkeypatch.setattr(canonical, "_open_host_path", replace_before_revalidation)
        test_filesystem = False
    elif kind == "bind_directory":
        real_scandir = os.scandir
        root_scans = 0

        def replace_before_final_root_stat(path_arg):
            nonlocal root_scans
            if Path(path_arg) == original:
                root_scans += 1
                if root_scans == 2:
                    replace_target()
            return real_scandir(path_arg)

        monkeypatch.setattr(canonical.os, "scandir", replace_before_final_root_stat)
        test_filesystem = True
    else:
        real_read = canonical._read_regular_digest_test

        def replace_after_file_read(path_arg, code):
            result = real_read(path_arg, code)
            replace_target()
            return result

        monkeypatch.setattr(canonical, "_read_regular_digest_test", replace_after_file_read)
        test_filesystem = True
    error_code = (
        "A22N_CANONICAL_SECRET_FILE_UNSAFE"
        if kind == "secret_file"
        else "A22N_CANONICAL_BIND_SOURCE_UNSAFE"
    )
    with pytest.raises(canonical.CanonicalPrestartError, match=error_code):
        if kind == "secret_file":
            canonical._read_secret_digest(path, tmp_path, test_filesystem=test_filesystem)
        else:
            canonical._bind_source_digest(path, tmp_path, test_filesystem=test_filesystem)
    assert swapped


def test_regular_file_digest_rejects_metadata_change_during_read(tmp_path, monkeypatch):
    path = tmp_path / "mutable.bin"
    path.write_bytes(b"same-size payload")
    real_fstat = os.fstat
    call_count = 0

    def racing_fstat(fd):
        nonlocal call_count
        info = real_fstat(fd)
        call_count += 1
        if call_count == 2:
            return SimpleNamespace(
                st_dev=info.st_dev, st_ino=info.st_ino, st_mode=info.st_mode,
                st_size=info.st_size, st_mtime_ns=info.st_mtime_ns + 1,
                st_ctime_ns=info.st_ctime_ns,
            )
        return info

    monkeypatch.setattr(canonical.os, "fstat", racing_fstat)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_BIND_SOURCE_UNSAFE"):
        canonical._read_regular_digest_test(path, "A22N_CANONICAL_BIND_SOURCE_UNSAFE")


def test_bind_tree_rejects_nested_symlink(tmp_path):
    compose, bindings, lock, manifest = canonical_fixture()

    def install_nested_symlink(_root, settings, _secrets, _secret_file):
        external = settings.parent / "outside.txt"
        external.write_text("outside", encoding="utf-8")
        link = settings / "link.txt"
        try:
            link.symlink_to(external)
        except OSError as exc:
            pytest.skip(f"Windows symlink creation unavailable: {exc}")

    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_BIND_SOURCE_UNSAFE"):
        _build_candidate(compose, bindings, lock, manifest,
                         filesystem_root=tmp_path, mutate_filesystem=install_nested_symlink)


def test_bind_source_rejects_symlinked_ancestor(tmp_path):
    compose, bindings, lock, manifest = canonical_fixture()

    def install_symlink(root, _settings, _secrets, _secret_file):
        mount_root = root / "srv" / "max-postiz-e1"
        instance_root = mount_root / "news-synthetic"
        outside = root / "srv" / "outside-instance"
        instance_root.rename(outside)
        try:
            instance_root.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"Windows symlink creation unavailable: {exc}")

    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_BIND_SOURCE_UNSAFE"):
        _build_candidate(compose, bindings, lock, manifest,
                         filesystem_root=tmp_path, mutate_filesystem=install_symlink)


def test_secret_content_digest_and_owner_mode_are_verified_without_disclosure():
    compose, bindings, lock, manifest = canonical_fixture()
    lock["canonical_compose_sha256"] = _sha(compose)
    candidate = _build_candidate(compose, bindings, lock, manifest)
    serialized = json.dumps(candidate)
    assert SYNTHETIC_SECRET.decode() not in serialized
    assert hashlib.sha256(SYNTHETIC_SECRET).hexdigest() not in serialized

    compose, bindings, lock, manifest = canonical_fixture()
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECRET_CONTENT_HASH_MISMATCH"):
        _build_candidate(compose, bindings, lock, manifest,
                         secret_payload=b"tampered-secret")

    compose, bindings, lock, manifest = canonical_fixture()
    lock["canonical_compose_sha256"] = _sha(compose)

    lock["secret_file_policy"]["model_gateway_token"]["mode"] = 0o600
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECRET_FILE_POLICY_MISMATCH"):
        _build_candidate(compose, bindings, lock, manifest,
                         pin_secret_metadata=False)


def test_secret_source_rejects_symlinked_file(tmp_path):
    compose, bindings, lock, manifest = canonical_fixture()

    def install_symlink(_root, _settings, secrets, secret_file):
        outside = secrets.parent / "outside-secret"
        outside.write_bytes(SYNTHETIC_SECRET)
        secret_file.unlink()
        try:
            secret_file.symlink_to(outside)
        except OSError as exc:
            pytest.skip(f"Windows symlink creation unavailable: {exc}")

    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECRET_FILE_UNSAFE"):
        _build_candidate(compose, bindings, lock, manifest,
                         filesystem_root=tmp_path, mutate_filesystem=install_symlink)


def test_secret_source_must_be_a_regular_file():
    compose, bindings, lock, manifest = canonical_fixture()

    def replace_with_directory(_root, _settings, _secrets, secret_file):
        secret_file.unlink()
        secret_file.mkdir()

    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECRET_FILE_UNSAFE"):
        _build_candidate(compose, bindings, lock, manifest,
                         mutate_filesystem=replace_with_directory)


def test_secret_per_instance_root_must_be_private(tmp_path):
    if os.name == "nt":
        pytest.skip("Windows does not expose POSIX permission bits for this check")
    compose, bindings, lock, manifest = canonical_fixture()

    def loosen_instance_root(_root, _settings, _secrets, _secret_file):
        os.chmod(tmp_path / "srv" / "max-postiz-e1" / "news-synthetic", 0o755)  # noqa: S103 - unsafe fixture

    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECRET_ROOT_UNPROTECTED"):
        _build_candidate(compose, bindings, lock, manifest,
                         filesystem_root=tmp_path, mutate_filesystem=loosen_instance_root)


def test_protected_parent_owner_must_match_root_policy():
    compose, bindings, lock, manifest = canonical_fixture()
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECRET_ROOT_UNPROTECTED"):
        _build_candidate(compose, bindings, lock, manifest,
                         protected_root_identity=(1000, 0))


def test_lock_cannot_pin_host_backed_volume_driver_options():
    compose, bindings, lock, manifest = canonical_fixture()
    lock["volumes"]["news-runtime"]["options"] = {
        "type": "none", "o": "bind", "device": "/srv/host-data"
    }
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_LOCK_SCHEMA_INVALID"):
        _build_candidate(compose, bindings, lock, manifest)


def test_secret_file_must_be_under_protected_instance_secret_root():
    compose, bindings, lock, manifest = canonical_fixture()
    compose["secrets"]["model_gateway_token"]["file"] = (
        "/srv/max-postiz-e1/other-instance/secrets/model_gateway_token.fixture"
    )
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_SECRET_FILE_UNSAFE"):
        _build_candidate(compose, bindings, lock, manifest)


def test_external_network_requires_independent_runtime_inspection():
    compose, bindings, lock, manifest = canonical_fixture()
    compose["networks"]["news-internal"]["external"] = True
    lock["canonical_compose_sha256"] = _sha(compose)
    with pytest.raises(canonical.CanonicalPrestartError,
                       match="A22N_CANONICAL_EXTERNAL_NETWORK_INSPECTION_REQUIRED"):
        _build_candidate(compose, bindings, lock, manifest)
