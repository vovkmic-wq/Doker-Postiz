"""Independent tests for the two-project E8 NEWS control-network boundary."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import types

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[3]
PROFILES = ROOT / "multifunctional-platform" / "profiles"
INSTANCE_ID = "news-template"
PLATFORM_IMAGE = "sha256:" + "a" * 64
POSTGRES_IMAGE = "sha256:" + "b" * 64
CONTROL_NETWORK = "editorial-profile-control"
CANONICAL_TEMPLATES = (
    "finance.json",
    "news.json",
    "recipes.json",
    "science.json",
    "trend-media.json",
)
HOST_BIND_CASES = tuple(
    (service, target)
    for service in ("editorial-db-init", "profile-api")
    for target in (
        "/srv/editorial",
        "/srv/editorial/data/state",
        "/srv/editorial/data/media",
        "/srv/editorial/data/logs",
        "/srv/editorial/data/hourly-articles",
    )
) + (("postgres", "/var/lib/postgresql/data"),)


@pytest.fixture(autouse=True)
def add_profiles_to_import_path(monkeypatch):
    monkeypatch.syspath_prepend(str(PROFILES))


def _copy_canonical_templates(tmp_path: Path) -> Path:
    directory = tmp_path / "profiles"
    directory.mkdir()
    for name in CANONICAL_TEMPLATES:
        shutil.copyfile(PROFILES / "examples" / name, directory / name)
    return directory


def _render_valid_pair(profile_directory: Path):
    from instance_plan import render_control_plane_compose, render_instance_compose

    control = render_control_plane_compose(
        PLATFORM_IMAGE,
        POSTGRES_IMAGE,
        control_network_name=CONTROL_NETWORK,
    )
    news = render_instance_compose(
        profile_directory,
        INSTANCE_ID,
        PLATFORM_IMAGE,
        POSTGRES_IMAGE,
        control_network_name=CONTROL_NETWORK,
    )
    return control, news


def _yaml_changed(document: str, mutation) -> str:
    value = yaml.safe_load(document)
    mutation(value)
    return yaml.safe_dump(value, sort_keys=False)


def _assert_rejected(control: str, news: str) -> None:
    from news_compose_topology import TopologyValidationError, validate_pair

    with pytest.raises(TopologyValidationError) as error:
        validate_pair(
            control,
            news,
            instance_id=INSTANCE_ID,
            control_network_name=CONTROL_NETWORK,
            platform_image=PLATFORM_IMAGE,
            postgres_image=POSTGRES_IMAGE,
        )
    assert isinstance(error.value.code, str) and error.value.code


def test_render_pair_is_deterministic_and_manifest_binds_both_compose_hashes(tmp_path):
    from news_compose_topology import render_and_validate_pair

    profile_directory = _copy_canonical_templates(tmp_path)
    arguments = (profile_directory, INSTANCE_ID, PLATFORM_IMAGE, POSTGRES_IMAGE, CONTROL_NETWORK)
    artifacts_a, manifest_a = render_and_validate_pair(*arguments)
    artifacts_b, manifest_b = render_and_validate_pair(*arguments)
    assert set(artifacts_a) == {"control", "news"}
    assert artifacts_a == artifacts_b
    assert manifest_a == manifest_b
    rendered = {item["id"]: item["sha256"] for item in manifest_a["rendered_artifacts"]}
    for project in ("control", "news"):
        digest = hashlib.sha256(artifacts_a[project].encode("utf-8")).hexdigest()
        assert rendered[project] == digest
    unsigned_manifest = {
        key: value for key, value in manifest_a.items() if key != "manifest_sha256"
    }
    canonical = json.dumps(
        unsigned_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    assert manifest_a["manifest_sha256"] == hashlib.sha256(canonical).hexdigest()
    assert manifest_a["source_sha256"]
    assert manifest_a["validation"]["runtime_authorized"] is False


def test_validate_pair_accepts_the_renderer_pair_and_keeps_shared_network_private(tmp_path):
    from news_compose_topology import validate_pair

    control, news = _render_valid_pair(_copy_canonical_templates(tmp_path))
    result = validate_pair(
        control,
        news,
        instance_id=INSTANCE_ID,
        control_network_name=CONTROL_NETWORK,
        platform_image=PLATFORM_IMAGE,
        postgres_image=POSTGRES_IMAGE,
    )
    assert result["status"] == "offline_topology_validated_runtime_unverified"
    assert result["runtime_authorized"] is False
    assert result["projects"]["news"]["external_control_members"] == ["profile-api"]


def test_rendered_instance_binds_never_create_missing_host_paths(tmp_path):
    control, news = _render_valid_pair(_copy_canonical_templates(tmp_path))
    document = yaml.safe_load(news)

    binds = [
        mount
        for service in document["services"].values()
        for mount in service.get("volumes", [])
        if isinstance(mount, dict) and mount.get("type") == "bind"
    ]
    assert binds
    assert all(mount.get("bind") == {"create_host_path": False} for mount in binds)
    config_mounts = [mount for mount in binds if mount.get("target") == "/srv/editorial"]
    assert len(config_mounts) == 2
    assert all(mount.get("read_only") is True for mount in config_mounts)


@pytest.mark.parametrize(
    "drift",
    [
        "control_name_mismatch",
        "control_extra_service",
        "news_extra_control_member",
        "control_internal_false",
        "news_external_false",
        "news_external_privacy_metadata",
        "news_private_network_not_internal",
        "control_published_port",
        "news_published_port",
        "news_non_internal_egress_network",
        "news_host_network_mode",
        "news_host_root_mount",
        "news_docker_socket_mount",
        "control_data_bind_driver",
        "news_volumes_from",
        "news_pid_host",
        "news_ipc_host",
        "news_uts_host",
        "news_userns_host",
        "news_extra_tmpfs",
        "news_unexpected_secret",
        "news_changed_secret_source",
        "news_unexpected_config",
        "news_network_alias",
        "news_static_network_address",
        "news_build_context",
        "news_changed_image",
        "news_extends",
        "news_include",
        "news_runtime",
        "news_cgroup_host",
        "news_device_rule",
        "news_changed_api_command",
        "news_changed_control_db_host",
        "news_changed_api_port",
        "news_changed_depends_on",
        "news_changed_healthcheck",
    ],
)
def test_validate_pair_rejects_topology_drift(tmp_path, drift):
    control, news = _render_valid_pair(_copy_canonical_templates(tmp_path))

    if drift == "control_name_mismatch":
        control = _yaml_changed(
            control, lambda doc: doc["networks"]["control"].update(name="other-control")
        )
    elif drift == "control_extra_service":
        control = _yaml_changed(
            control, lambda doc: doc["services"].update({"unexpected": {"network_mode": "none"}})
        )
    elif drift == "news_extra_control_member":
        news = _yaml_changed(
            news, lambda doc: doc["services"].update({"unexpected": {"networks": ["control"]}})
        )
    elif drift == "control_internal_false":
        control = _yaml_changed(
            control, lambda doc: doc["networks"]["control"].update(internal=False)
        )
    elif drift == "news_external_false":
        news = _yaml_changed(news, lambda doc: doc["networks"]["control"].update(external=False))
    elif drift == "news_external_privacy_metadata":
        news = _yaml_changed(news, lambda doc: doc["networks"]["control"].update(internal=True))
    elif drift == "news_private_network_not_internal":
        news = _yaml_changed(news, lambda doc: doc["networks"]["private"].update(internal=False))
    elif drift == "control_published_port":
        control = _yaml_changed(
            control,
            lambda doc: doc["services"]["profile-control-postgres"].update(ports=["5432:5432"]),
        )
    elif drift == "news_published_port":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"].update(ports=["18092:18092"])
        )
    elif drift == "news_non_internal_egress_network":

        def add_egress(doc):
            doc["networks"]["egress"] = {"internal": False}
            doc["services"]["profile-api"]["networks"].append("egress")

        news = _yaml_changed(news, add_egress)
    elif drift == "news_host_network_mode":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"].update(network_mode="host")
        )
    elif drift == "news_host_root_mount":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"]["volumes"].append("/:/host:ro")
        )
    elif drift == "news_docker_socket_mount":
        news = _yaml_changed(
            news,
            lambda doc: doc["services"]["profile-api"]["volumes"].append(
                "/var/run/docker.sock:/var/run/docker.sock"
            ),
        )
    elif drift == "control_data_bind_driver":
        control = _yaml_changed(
            control,
            lambda doc: doc["volumes"].update(
                {
                    "control_data": {
                        "driver": "local",
                        "driver_opts": {"type": "none", "o": "bind", "device": "/"},
                    }
                }
            ),
        )
    elif drift == "news_volumes_from":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"].update(volumes_from=["other:ro"])
        )
    elif drift in {"news_pid_host", "news_ipc_host", "news_uts_host", "news_userns_host"}:
        key = drift.removeprefix("news_").removesuffix("_host")
        news = _yaml_changed(news, lambda doc: doc["services"]["profile-api"].update({key: "host"}))
    elif drift == "news_extra_tmpfs":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"]["tmpfs"].append("/etc:rw")
        )
    elif drift == "news_unexpected_secret":
        news = _yaml_changed(
            news,
            lambda doc: doc["secrets"].update(
                {"unexpected": {"file": str(tmp_path / "unexpected-secret")}}
            ),
        )
    elif drift == "news_changed_secret_source":
        news = _yaml_changed(
            news, lambda doc: doc["secrets"]["postgres_password"].update(file="/etc/shadow")
        )
    elif drift == "news_unexpected_config":
        news = _yaml_changed(
            news, lambda doc: doc.update(configs={"unexpected": {"file": "/etc/shadow"}})
        )
    elif drift == "news_network_alias":

        def add_alias(doc):
            current = doc["services"]["profile-api"]["networks"]
            doc["services"]["profile-api"]["networks"] = {
                name: ({"aliases": ["outside-alias"]} if name == "private" else {})
                for name in current
            }

        news = _yaml_changed(news, add_alias)
    elif drift == "news_static_network_address":

        def add_static_address(doc):
            current = doc["services"]["profile-api"]["networks"]
            doc["services"]["profile-api"]["networks"] = {
                name: ({"ipv4_address": "10.20.30.99"} if name == "private" else {})
                for name in current
            }

        news = _yaml_changed(news, add_static_address)
    elif drift == "news_build_context":
        news = _yaml_changed(
            news,
            lambda doc: doc["services"]["profile-api"].update(build={"context": str(tmp_path)}),
        )
    elif drift == "news_changed_image":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"].update(image="sha256:" + "c" * 64)
        )
    elif drift == "news_extends":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"].update(extends={"service": "postgres"})
        )
    elif drift == "news_include":
        news = _yaml_changed(news, lambda doc: doc.update(include=[str(tmp_path / "compose.yaml")]))
    elif drift == "news_runtime":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"].update(runtime="runc")
        )
    elif drift == "news_cgroup_host":
        news = _yaml_changed(news, lambda doc: doc["services"]["profile-api"].update(cgroup="host"))
    elif drift == "news_device_rule":
        news = _yaml_changed(
            news,
            lambda doc: doc["services"]["profile-api"].update(device_cgroup_rules=["c 1:3 rwm"]),
        )
    elif drift == "news_changed_api_command":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["profile-api"].update(command=["unapproved-command"])
        )
    elif drift == "news_changed_control_db_host":
        news = _yaml_changed(
            news,
            lambda doc: doc["services"]["profile-api"]["environment"].update(
                PROFILE_CONTROL_DATABASE_HOST="attacker-db"
            ),
        )
    elif drift == "news_changed_api_port":
        news = _yaml_changed(
            news,
            lambda doc: doc["services"]["profile-api"]["environment"].update(
                PROFILE_API_PORT="18093"
            ),
        )
    elif drift == "news_changed_depends_on":
        news = _yaml_changed(
            news,
            lambda doc: doc["services"]["profile-api"]["depends_on"]["editorial-db-init"].update(
                condition="service_started"
            ),
        )
    elif drift == "news_changed_healthcheck":
        news = _yaml_changed(
            news, lambda doc: doc["services"]["postgres"]["healthcheck"].update(timeout="30s")
        )
    _assert_rejected(control, news)


@pytest.mark.parametrize("service_name,target", HOST_BIND_CASES)
@pytest.mark.parametrize("drift", ("autocreate_true", "bind_missing", "create_host_path_missing"))
def test_validate_pair_rejects_unsafe_host_bind_options(tmp_path, service_name, target, drift):
    control, news = _render_valid_pair(_copy_canonical_templates(tmp_path))

    def mutate(document):
        mounts = document["services"][service_name]["volumes"]
        mount = next(
            item for item in mounts if isinstance(item, dict) and item.get("target") == target
        )
        if drift == "autocreate_true":
            mount.setdefault("bind", {})["create_host_path"] = True
        elif drift == "bind_missing":
            mount.pop("bind")
        else:
            mount["bind"].pop("create_host_path")

    news = _yaml_changed(news, mutate)
    _assert_rejected(control, news)


@pytest.mark.parametrize("service_name", ("editorial-db-init", "profile-api"))
def test_validate_pair_rejects_short_configuration_bind_syntax(tmp_path, service_name):
    control, news = _render_valid_pair(_copy_canonical_templates(tmp_path))

    def use_short_syntax(document):
        mounts = document["services"][service_name]["volumes"]
        index = next(
            index
            for index, item in enumerate(mounts)
            if isinstance(item, dict) and item.get("target") == "/srv/editorial"
        )
        mounts[index] = (
            "${EDITORIAL_ROOT_DIR:?Set an instance-local 0.15.28 configuration directory}"
            ":/srv/editorial:ro"
        )

    news = _yaml_changed(news, use_short_syntax)
    _assert_rejected(control, news)


def test_validate_pair_rejects_instance_and_network_identity_mismatch(tmp_path):
    from news_compose_topology import TopologyValidationError, validate_pair

    control, news = _render_valid_pair(_copy_canonical_templates(tmp_path))
    with pytest.raises(TopologyValidationError):
        validate_pair(
            control, news, instance_id="recipes-template", control_network_name=CONTROL_NETWORK
        )
    with pytest.raises(TopologyValidationError):
        validate_pair(
            control, news, instance_id=INSTANCE_ID, control_network_name="different-control"
        )


def test_validate_pair_rejects_duplicate_yaml_mapping_keys(tmp_path):
    from news_compose_topology import TopologyValidationError, validate_pair

    control, news = _render_valid_pair(_copy_canonical_templates(tmp_path))
    duplicate = control + "\nnetworks:\n  control: {name: other, internal: true}\n"
    with pytest.raises(TopologyValidationError) as error:
        validate_pair(
            duplicate, news, instance_id=INSTANCE_ID, control_network_name=CONTROL_NETWORK
        )
    assert error.value.code == "DUPLICATE_YAML_MAPPING_KEY"


def test_cli_writes_reproducible_compose_artifacts_and_manifest(tmp_path):
    script = ROOT / "multifunctional-platform" / "deployment" / "e8" / "news_compose_topology.py"
    output = tmp_path / "rendered"
    result = subprocess.run(
        [sys.executable, str(script), "--output-dir", str(output)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    for row in manifest["rendered_artifacts"]:
        assert hashlib.sha256((output / row["path"]).read_bytes()).hexdigest() == row["sha256"]
    assert json.loads(result.stdout) == manifest


def test_committed_manifest_matches_exact_current_sources_and_render(tmp_path):
    from news_compose_topology import render_and_validate_pair

    profile_directory = _copy_canonical_templates(tmp_path)
    artifacts, manifest = render_and_validate_pair(
        profile_directory,
        INSTANCE_ID,
        PLATFORM_IMAGE,
        POSTGRES_IMAGE,
        CONTROL_NETWORK,
    )
    committed = json.loads(
        (
            ROOT
            / "multifunctional-platform"
            / "deployment"
            / "e8"
            / "news-control-plane-compose-manifest.json"
        ).read_text(encoding="utf-8"),
    )
    assert committed == manifest
    assert committed["rendered_artifacts"] == [
        {
            "id": name,
            "path": f"{name}.yaml",
            "encoding": "utf-8",
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }
        for name, content in sorted(artifacts.items())
    ]


def test_render_is_independent_of_polluted_instance_plan_module_cache(tmp_path, monkeypatch):
    from news_compose_topology import render_and_validate_pair

    poisoned = types.ModuleType("instance_plan")
    poisoned.__file__ = str(tmp_path / "attacker-instance-plan.py")
    poisoned.render_control_plane_compose = lambda *_args, **_kwargs: "malicious"
    monkeypatch.setitem(sys.modules, "instance_plan", poisoned)
    artifacts, manifest = render_and_validate_pair(
        _copy_canonical_templates(tmp_path),
        INSTANCE_ID,
        PLATFORM_IMAGE,
        POSTGRES_IMAGE,
        CONTROL_NETWORK,
    )
    assert manifest["validation"]["runtime_authorized"] is False
    assert "profile-api:" in artifacts["news"]
    assert artifacts["control"] != "malicious"


def test_renderer_ignores_shadow_modules_from_pythonpath(tmp_path, monkeypatch):
    from news_compose_topology import render_and_validate_pair

    shadow = tmp_path / "shadow"
    shadow.mkdir()
    (shadow / "instance_plan.py").write_text("raise RuntimeError('shadow')\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(shadow))
    artifacts, manifest = render_and_validate_pair(
        _copy_canonical_templates(tmp_path),
        INSTANCE_ID,
        PLATFORM_IMAGE,
        POSTGRES_IMAGE,
        CONTROL_NETWORK,
    )
    assert "profile-api:" in artifacts["news"]
    assert manifest["source_sha256"]


def test_render_manifest_hashes_exact_snapshot_bytes_when_source_changes_after_snapshot(
    tmp_path,
    monkeypatch,
):
    import news_compose_topology as topology

    source_root = topology.PLATFORM_ROOT
    checkout = tmp_path / "snapshot-source"
    project = checkout / "multifunctional-platform"
    for relative in topology.SOURCE_PATHS:
        source = source_root / relative
        target = project / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    for relative in topology.AGENT_PATHS:
        source = source_root.parent / relative
        target = checkout / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    profile_directory = project / "profiles" / "examples"
    profile_directory.mkdir(parents=True, exist_ok=True)
    for name in CANONICAL_TEMPLATES:
        shutil.copyfile(PROFILES / "examples" / name, profile_directory / name)
    monkeypatch.setattr(topology, "PLATFORM_ROOT", project)
    monkeypatch.setattr(topology, "REPO_ROOT", checkout)
    monkeypatch.setattr(topology, "PROFILES_ROOT", project / "profiles")
    exact_profile_bytes = (profile_directory / "news.json").read_bytes()
    exact_plan_bytes = (project / "profiles" / "instance_plan.py").read_bytes()
    real_run = subprocess.run

    def mutate_after_snapshot(*args, **kwargs):
        (profile_directory / "news.json").write_text("{}\n", encoding="utf-8")
        (project / "profiles" / "instance_plan.py").write_text(
            "raise RuntimeError('source changed after snapshot')\n",
            encoding="utf-8",
        )
        return real_run(*args, **kwargs)

    monkeypatch.setattr(topology.subprocess, "run", mutate_after_snapshot)
    artifacts, manifest = topology.render_and_validate_pair(
        profile_directory,
        INSTANCE_ID,
        PLATFORM_IMAGE,
        POSTGRES_IMAGE,
        CONTROL_NETWORK,
    )
    assert (
        manifest["profile_template_sha256"]["news.json"]
        == hashlib.sha256(
            exact_profile_bytes,
        ).hexdigest()
    )
    assert (
        manifest["source_sha256"]["profiles/instance_plan.py"]
        == hashlib.sha256(
            exact_plan_bytes,
        ).hexdigest()
    )
    assert "profile-api:" in artifacts["news"]


@pytest.mark.parametrize("failure", ["timeout", "nonzero", "malformed_output"])
def test_renderer_fails_closed_on_snapshot_subprocess_failure(tmp_path, monkeypatch, failure):
    import news_compose_topology as topology
    from news_compose_topology import TopologyValidationError

    def fail_closed(*_args, **_kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired("isolated renderer", 10)
        if failure == "nonzero":
            return subprocess.CompletedProcess(
                args=["renderer"], returncode=4, stdout="", stderr="bad"
            )
        return subprocess.CompletedProcess(args=["renderer"], returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(topology.subprocess, "run", fail_closed)
    with pytest.raises(TopologyValidationError):
        topology.render_and_validate_pair(
            _copy_canonical_templates(tmp_path),
            INSTANCE_ID,
            PLATFORM_IMAGE,
            POSTGRES_IMAGE,
            CONTROL_NETWORK,
        )


def _canonical_manifest_sha256(manifest):
    unsigned = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    encoded = json.dumps(
        unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


@pytest.mark.parametrize(
    "tamper",
    [
        "artifact_sha256",
        "manifest_sha256",
        "instance_id",
        "image_ref",
        "status",
        "validation_claim",
    ],
)
def test_renderer_rejects_well_formed_but_untrusted_snapshot_response(
    tmp_path,
    monkeypatch,
    tamper,
):
    import news_compose_topology as topology
    from news_compose_topology import TopologyValidationError

    profile_directory = _copy_canonical_templates(tmp_path)
    artifacts, trusted_manifest = topology.render_and_validate_pair(
        profile_directory,
        INSTANCE_ID,
        PLATFORM_IMAGE,
        POSTGRES_IMAGE,
        CONTROL_NETWORK,
    )
    returned_artifacts = dict(artifacts)
    returned_manifest = json.loads(json.dumps(trusted_manifest))
    if tamper == "artifact_sha256":
        returned_manifest["rendered_artifacts"][0]["sha256"] = "0" * 64
        returned_manifest["manifest_sha256"] = _canonical_manifest_sha256(returned_manifest)
    elif tamper == "manifest_sha256":
        returned_manifest["manifest_sha256"] = "0" * 64
    elif tamper == "instance_id":
        returned_manifest["instance_id"] = "recipes-template"
        returned_manifest["manifest_sha256"] = _canonical_manifest_sha256(returned_manifest)
    elif tamper == "image_ref":
        returned_manifest["synthetic_image_refs"]["platform"] = "sha256:" + "c" * 64
        returned_manifest["manifest_sha256"] = _canonical_manifest_sha256(returned_manifest)
    elif tamper == "status":
        returned_manifest["validation"]["status"] = "runtime_verified"
        returned_manifest["manifest_sha256"] = _canonical_manifest_sha256(returned_manifest)
    elif tamper == "validation_claim":
        returned_manifest["validation"]["runtime_authorized"] = True
        returned_manifest["manifest_sha256"] = _canonical_manifest_sha256(returned_manifest)

    response = json.dumps({"artifacts": returned_artifacts, "manifest": returned_manifest})
    monkeypatch.setattr(
        topology.subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            args=["snapshot-child"],
            returncode=0,
            stdout=response,
            stderr="",
        ),
    )
    with pytest.raises(TopologyValidationError):
        topology.render_and_validate_pair(
            profile_directory,
            INSTANCE_ID,
            PLATFORM_IMAGE,
            POSTGRES_IMAGE,
            CONTROL_NETWORK,
        )


def test_reuse_addendum_hashes_match_tracked_files():
    reuse = json.loads(
        (ROOT / "multifunctional-platform/docs/reuse-manifest.json").read_text(encoding="utf-8")
    )
    row = next(
        item
        for item in reuse["implementation_addenda"]
        if item["id"]
        == "E8-vm113-sequential-final-capacity-observations-canonical-01528-2026-12-10"
    )
    assert "CHANGELOG.md" not in row["files"]
    assert "multifunctional-platform/CHANGELOG.md" not in row["files"]
    self_path = Path(__file__).resolve().relative_to(ROOT).as_posix()
    assert row["files"][self_path] == (
        "78294259e1830af683e79501849fb6a03e32cfd97bef998a4721a23265cf10b1"
    )
    historical_doc_hashes = {
        "multifunctional-platform/deployment/e8/README.md":
            "08f2e0903974b2c9f4e52424896db553222acbc6d83235a24a4b8ff63b9c25ed",
        "multifunctional-platform/TECHNICAL_SPEC.md":
            "cf0f2c5cb5bbaf77dd6a13974bd5e60e87387523895652580c7f71dadf9d3e03",
        "multifunctional-platform/prompts/IMPLEMENTATION_PROMPT.md":
            "c291e3b20a99543403eb8a773e01a3f6ff210be40459b608651541ded1699102",
        "multifunctional-platform/agent.md":
            "f8e660f8acefffc0a3ccad9f50a382d4a94315b5cea147e3cd697709443524a3",
    }
    for relative, expected in historical_doc_hashes.items():
        assert row["files"][relative] == expected
    for relative, expected in row["files"].items():
        # Keep Dec 10 prose hashes as historical evidence. Current README is
        # validated by the separate Dec 11 README-only addendum.
        if relative.lower().endswith(".md") or relative == self_path:
            continue
        payload = (ROOT / relative).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(payload).hexdigest() == expected, relative
    readme_path = "multifunctional-platform/deployment/e8/README.md"
    current_readme = next(
        item
        for item in reversed(reuse["implementation_addenda"])
        if item["id"].startswith("E8-current-readme-01528-2026-12-11")
        and set(item["files"]) == {readme_path}
    )
    assert set(current_readme["files"]) == {readme_path}
    payload = (ROOT / readme_path).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(payload).hexdigest() == current_readme["files"][readme_path]
