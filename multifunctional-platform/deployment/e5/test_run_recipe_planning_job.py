"""Contract tests for the mandatory S19/S20 network-before-launch wrapper."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

import run_recipe_planning_job as launch


INSTANCE = "recipe-test-a"
NETWORK = "recipe-recipe-test-a-recept"
BASE_IMAGE = launch.BASE_IMAGE_TAG
REPO_ROOT = launch._root()
WINDOWS_ACL_VALIDATOR = launch._windows_file_acl_is_private


@pytest.fixture(autouse=True)
def _synthetic_windows_acl(monkeypatch):
    if os.name == "nt":
        monkeypatch.setattr(launch, "_windows_file_acl_is_private", lambda _path: True)


def _service(role, instance_id=INSTANCE, root=None):
    token_source, journal = (("s19_token", "s19_planning_journal") if role == "S19"
                            else ("s20_token", "s20_planning_journal"))
    return {
        "image": launch.ROLE_IMAGE,
        "restart": "no",
        "read_only": True,
        "user": "10001:10001",
        "init": True,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "pull_policy": "never",
        "tmpfs": launch.EXPECTED_TMPFS,
        "ports": [],
        "entrypoint": None,
        "command": ["recipe_planning_worker", role, "worker", "request",
                    "/run/secrets/token", "/var/lib/recipe-role/claims.sqlite"],
        "networks": {"recept": {}},
        "volumes": [{"type": "volume", "source": f"{instance_id}_{journal}",
                     "target": "/var/lib/recipe-role"}],
        "secrets": [{"source": token_source, "target": "token"}],
        "build": {
            "context": str(root or REPO_ROOT),
            "dockerfile": "multifunctional-platform/profiles/Dockerfile.recipe-roles",
            "network": "none", "args": {"EDITORIAL_BASE": BASE_IMAGE},
        },
    }


def _config(*, network_name=NETWORK, root=None, secrets=None):
    root = root or launch._root()
    return {
        "name": INSTANCE,
        "services": {
            "recipe-reserve-worker": _service("S19", INSTANCE, root),
            "recipe-planner": _service("S20", INSTANCE, root),
        },
        "networks": {"recept": {"name": network_name, "external": True, "ipam": {}}},
        "volumes": {
            "s19_planning_journal": {"name": f"{INSTANCE}_s19_planning_journal"},
            "s20_planning_journal": {"name": f"{INSTANCE}_s20_planning_journal"},
        },
        "secrets": secrets or {
            "s19_token": {"file": str(root / "data" / "s19.token")},
            "s20_token": {"file": str(root / "data" / "s20.token")},
        },
    }


def _prepare_root(root):
    profiles = root / "multifunctional-platform" / "profiles"
    profiles.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "multifunctional-platform" / "profiles" / "compose.recipe-planning.yaml",
                 profiles / "compose.recipe-planning.yaml")
    shutil.copy2(REPO_ROOT / "multifunctional-platform" / "profiles" / "Dockerfile.recipe-roles",
                 profiles / "Dockerfile.recipe-roles")
    (root / ".gitignore").write_text("data/\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
    data = root / "data"
    data.mkdir()
    for name in ("private.env", "s19.token", "s20.token"):
        path = data / name
        path.write_text("synthetic-secret" if name.endswith("token") else
                        "EDITORIAL_BASE=" + BASE_IMAGE + "\n", encoding="utf-8")
        if os.name != "nt":
            path.chmod(0o600)
    return root


@pytest.mark.parametrize("network_name", ["shared-recept", "recipe-other-recept"])
def test_compose_config_rejects_wrong_or_shared_network(network_name, tmp_path):
    root = _prepare_root(tmp_path)
    with pytest.raises(ValueError, match="RECIPE_RECEPT_NETWORK_INSTANCE_MISMATCH"):
        launch.validate_compose_config(_config(network_name=network_name, root=root), INSTANCE,
                                       "recipe-planner", project_root=root)


@pytest.mark.parametrize("mutation,reason", [
    (lambda cfg: cfg["services"].pop("recipe-planner"), "RECIPE_COMPOSE_SERVICE_SET_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(image="latest"),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(command=["rm", "-rf", "/"]),
     "RECIPE_PLANNING_SERVICE_COMMAND_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(networks={"default": {}}),
     "RECIPE_PLANNING_SERVICE_NETWORK_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(cap_drop=[]),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"]["build"].update(network="default"),
     "RECIPE_PLANNING_BUILD_NETWORK_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"]["build"]["args"].update(
        EDITORIAL_BASE="max-postiz-editorial-e1:latest"), "RECIPE_EDITORIAL_BASE_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(entrypoint=["sh", "-c", "id"]),
     "RECIPE_PLANNING_SERVICE_COMMAND_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"]["build"].update(dockerfile="other.Dockerfile"),
     "RECIPE_PLANNING_BUILD_NETWORK_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"]["volumes"][0].update(
        source="shared-journal"), "RECIPE_PLANNING_VOLUME_SCOPE_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"]["secrets"][0].update(
        source="s19_token"), "RECIPE_PLANNING_SECRET_SCOPE_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(privileged=True),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(cap_add=["SYS_ADMIN"]),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(env_file=["other.env"]),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(volumes_from=["other"]),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(container_name="shared-worker"),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(
        tmpfs=["/" + "tmp", "/run/secrets"]), "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"].update(pull_policy="always"),
     "RECIPE_PLANNING_SERVICE_CONTRACT_INVALID"),
    (lambda cfg: cfg["services"]["recipe-planner"]["build"].update(args=[]),
     "RECIPE_EDITORIAL_BASE_INVALID"),
])
def test_compose_config_rejects_worker_contract_drift(mutation, reason, tmp_path):
    root = _prepare_root(tmp_path)
    candidate = _config(root=root)
    mutation(candidate)
    with pytest.raises(ValueError, match=reason):
        launch.validate_compose_config(candidate, INSTANCE, "recipe-planner", project_root=root)


def test_config_rejects_cross_instance_journal_and_shared_role_token_files(tmp_path):
    root = _prepare_root(tmp_path)
    candidate = _config(root=root)
    candidate["volumes"]["s20_planning_journal"]["name"] = "shared-journal"
    with pytest.raises(ValueError, match="RECIPE_PLANNING_VOLUME_SCOPE_INVALID"):
        launch.validate_compose_config(candidate, INSTANCE, "recipe-planner", project_root=root)

    candidate = _config(secrets={
        "s19_token": {"file": str(root / "data" / "s19.token")},
        "s20_token": {"file": str(root / "data" / "s19.token")},
    }, root=root)
    with pytest.raises(ValueError, match="RECIPE_PLANNING_SECRET_SOURCE_INVALID"):
        launch.validate_compose_config(candidate, INSTANCE, "recipe-planner", project_root=root)


def test_config_rejects_secret_file_outside_ignored_private_data(tmp_path):
    root = _prepare_root(tmp_path)
    public_file = root / "public-token.txt"
    public_file.write_text("synthetic", encoding="utf-8")
    candidate = _config(root=root, secrets={
        "s19_token": {"file": str(public_file)},
        "s20_token": {"file": str(root / "data" / "s20.token")},
    })

    with pytest.raises(ValueError, match="RECIPE_PLANNING_SECRET_SOURCE_INVALID"):
        launch.validate_compose_config(candidate, INSTANCE, "recipe-planner", project_root=root)


def test_windows_acl_policy_requires_owner_full_control_and_no_broad_principals():
    owner = "S-1-5-21-1000"
    allowed = {
        "owner_sid": owner,
        "current_user_sid": owner,
        "rules": [
            {"sid": owner, "access": "Allow", "rights": 0x1F01FF},
            {"sid": "S-1-5-18", "access": "Allow", "rights": 0x1F01FF},
            {"sid": "S-1-5-32-544", "access": "Allow", "rights": 0x1F01FF},
        ],
        "ancestors": [{"owner_sid": owner, "rules": [
            {"sid": owner, "access": "Allow", "rights": 0x1F01FF},
            {"sid": "S-1-5-18", "access": "Allow", "rights": 0x1F01FF},
        ]}],
    }
    assert launch._windows_acl_payload_is_private(allowed)
    allowed["rules"].append({"sid": "S-1-1-0", "access": "Allow", "rights": 0x1F01FF})
    assert not launch._windows_acl_payload_is_private(allowed)
    allowed["rules"].pop()
    allowed["rules"][0]["rights"] = 0x120089
    assert not launch._windows_acl_payload_is_private(allowed)


@pytest.mark.parametrize("broad_right", [0x40002, 0x40000000, 0x10000000])
def test_windows_acl_rejects_broadly_writable_parent_even_when_file_acl_is_private(broad_right):
    owner = "S-1-5-21-1000"
    payload = {
        "owner_sid": owner,
        "current_user_sid": owner,
        "rules": [{"sid": owner, "access": "Allow", "rights": 0x1F01FF}],
        "ancestors": [{"owner_sid": owner, "rules": [
            {"sid": owner, "access": "Allow", "rights": 0x1F01FF},
            {"sid": "S-1-1-0", "access": "Allow", "rights": broad_right},
        ]}],
    }
    assert not launch._windows_acl_payload_is_private(payload)
    payload["ancestors"][0]["rules"][1]["rights"] = 0x1
    assert launch._windows_acl_payload_is_private(payload)


def test_windows_acl_subprocess_output_is_parsed_end_to_end(tmp_path, monkeypatch):
    owner = "S-1-5-21-1000"
    payload = {
        "owner_sid": owner,
        "current_user_sid": owner,
        "rules": {"sid": owner, "access": "Allow", "rights": 0x1F01FF},
        "ancestors": {"owner_sid": owner, "rules": {
            "sid": owner, "access": "Allow", "rights": 0x1F01FF,
        }},
    }
    monkeypatch.setattr(launch.shutil, "which", lambda _name: "powershell.exe")
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(command=command, kwargs=kwargs)
        return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")

    monkeypatch.setattr(launch.subprocess, "run", fake_run)
    path = tmp_path / "private.env"
    assert WINDOWS_ACL_VALIDATOR(path)
    assert seen["command"][:3] == ["powershell.exe", "-NoProfile", "-NonInteractive"]
    assert seen["kwargs"]["env"]["RECIPE_PRIVATE_PATH"] == str(path)
    assert seen["kwargs"]["timeout"] == 10


@pytest.mark.parametrize("failure", ["returncode", "json", "timeout"])
def test_windows_acl_subprocess_failure_fails_closed(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(launch.shutil, "which", lambda _name: "powershell.exe")

    def fake_run(command, **_kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 10)
        if failure == "json":
            return subprocess.CompletedProcess(command, 0, "invalid json", "")
        return subprocess.CompletedProcess(command, 1, "", "private failure")

    monkeypatch.setattr(launch.subprocess, "run", fake_run)
    assert not WINDOWS_ACL_VALIDATOR(tmp_path / "private.env")


@pytest.mark.skipif(os.name == "nt", reason="POSIX private-mode bits are not available on Windows")
def test_private_file_rejects_group_or_world_readable_credentials(tmp_path):
    root = _prepare_root(tmp_path)
    path = root / "data" / "private.env"
    path.chmod(0o644)

    with pytest.raises(ValueError, match="RECIPE_PRIVATE_ENV_FILE_INVALID"):
        launch._private_local_file(str(path), root, reason="RECIPE_PRIVATE_ENV_FILE_INVALID")


@pytest.mark.skipif(os.name != "nt", reason="Windows launcher ACL gate")
def test_launcher_refuses_credentials_when_windows_acl_is_not_private(tmp_path, monkeypatch):
    calls = []
    _prepare_root(tmp_path)
    monkeypatch.setattr(launch, "_root", lambda: tmp_path)
    monkeypatch.setattr(launch, "_windows_file_acl_is_private", lambda _path: False)
    result = launch.main(["--instance-id", INSTANCE, "--env-file",
                          str(tmp_path / "data" / "private.env"), "recipe-planner"],
                         runner=lambda *args, **kwargs: calls.append((args, kwargs)))
    assert result == 2
    assert calls == []


@pytest.mark.skipif(os.name != "nt", reason="Windows secret ACL gate")
@pytest.mark.parametrize("secret_name", ["s19.token", "s20.token"])
def test_compose_validation_refuses_each_role_secret_with_bad_windows_acl(
    tmp_path, monkeypatch, secret_name,
):
    root = _prepare_root(tmp_path)
    bad_secret = root / "data" / secret_name
    monkeypatch.setattr(launch, "_windows_file_acl_is_private",
                        lambda path: path != bad_secret)
    with pytest.raises(ValueError, match="RECIPE_PLANNING_SECRET_SOURCE_INVALID"):
        launch.validate_compose_config(_config(root=root), INSTANCE,
                                       "recipe-planner", project_root=root)


def _invoke(tmp_path, monkeypatch, runner, service="recipe-planner"):
    _prepare_root(tmp_path)
    env_file = tmp_path / "data" / "private.env"
    monkeypatch.setattr(launch, "_root", lambda: tmp_path)
    return launch.main(["--instance-id", INSTANCE, "--env-file", str(env_file), service], runner=runner)


@pytest.mark.parametrize("service", tuple(launch.ROLE_BY_SERVICE))
def test_wrapper_runs_config_then_network_preflight_then_exact_compose_job(tmp_path, monkeypatch, service):
    calls = []

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        if "config" in command:
            return subprocess.CompletedProcess(command, 0, json.dumps(_config(root=tmp_path)), "")
        if command[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, launch.BASE_IMAGE_ID + "\n", "")
        if command[0] == launch.sys.executable:
            return subprocess.CompletedProcess(command, 0, "RECIPE_RECEPT_NETWORK_READY\n", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    assert _invoke(tmp_path, monkeypatch, runner, service=service) == 0
    assert len(calls) == 4
    base_command = ["docker", "compose", "--env-file", str(tmp_path / "data" / "private.env"),
                    "--project-name", INSTANCE, "-f",
                    str(tmp_path / "multifunctional-platform" / "profiles" / "compose.recipe-planning.yaml")]
    assert calls[0][0] == [*base_command, "config", "--format", "json"]
    assert calls[0][1]["cwd"] == tmp_path
    assert calls[0][1]["capture_output"] is True
    assert calls[0][1]["timeout"] == 30
    assert calls[1][0] == ["docker", "image", "inspect", "--format", "{{.Id}}", launch.BASE_IMAGE_TAG]
    assert calls[1][1]["timeout"] == 15
    assert calls[2][0] == [launch.sys.executable,
                           str(REPO_ROOT / "multifunctional-platform" / "deployment" / "e5"
                               / "ensure_recipe_recept_network.py"),
                           INSTANCE, "--require-api-peers"]
    assert calls[2][1]["env"]["RECEPT_NETWORK"] == NETWORK
    assert calls[2][1]["cwd"] == tmp_path
    assert calls[2][1]["capture_output"] is True
    assert calls[2][1]["text"] is True
    assert calls[2][1]["check"] is False
    assert calls[2][1]["timeout"] == 90
    assert calls[3][0] == [*base_command, "run", "--build", "--rm", "--no-deps", service]
    assert calls[3][1]["cwd"] == tmp_path
    assert calls[3][1]["check"] is False


@pytest.mark.parametrize("reason", [
    "RECIPE_RECEPT_NETWORK_SCOPE_INVALID",
    "RECIPE_RECEPT_API_ALIAS_INVALID",
    "RECIPE_RECEPT_API_NOT_HEALTHY",
])
def test_wrapper_never_runs_job_when_network_or_api_peer_preflight_fails(
    tmp_path, monkeypatch, reason,
):
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        if "config" in command:
            return subprocess.CompletedProcess(command, 0, json.dumps(_config(root=tmp_path)), "")
        if command[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, launch.BASE_IMAGE_ID + "\n", "")
        if command[0] == launch.sys.executable:
            return subprocess.CompletedProcess(command, 2, "", reason)
        pytest.fail("Compose job must not run after a failed network preflight")

    assert _invoke(tmp_path, monkeypatch, runner) == 2
    assert len(calls) == 3


def test_wrapper_rejects_bad_instance_before_any_command(tmp_path, monkeypatch):
    _prepare_root(tmp_path)
    env_file = tmp_path / "data" / "private.env"
    monkeypatch.setattr(launch, "_root", lambda: tmp_path)
    monkeypatch.setattr(launch.subprocess, "run", lambda *_args, **_kwargs: pytest.fail("unexpected call"))
    assert launch.main(["--instance-id", "../shared", "--env-file", str(env_file),
                        "recipe-planner"]) == 2


@pytest.mark.parametrize("inspection", ["mismatch", "nonzero", "timeout"])
def test_unverified_or_unavailable_base_image_stops_before_network_or_job(
    tmp_path, monkeypatch, inspection,
):
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        if "config" in command:
            return subprocess.CompletedProcess(command, 0, json.dumps(_config(root=tmp_path)), "")
        if inspection == "timeout":
            raise subprocess.TimeoutExpired(command, 15)
        if inspection == "nonzero":
            return subprocess.CompletedProcess(command, 1, "", "DOCKER_BASE_IMAGE_MISSING")
        return subprocess.CompletedProcess(command, 0, "sha256:" + "b" * 64 + "\n", "")

    assert _invoke(tmp_path, monkeypatch, runner) == 2
    assert len(calls) == 2


@pytest.mark.parametrize("outcome", ["bad-json", "missing-services", "nonzero", "timeout"])
def test_compose_config_failures_stop_before_guard_or_job(tmp_path, monkeypatch, outcome):
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(command, 30)
        if outcome == "nonzero":
            return subprocess.CompletedProcess(command, 1, "", "could contain private env text")
        if outcome == "bad-json":
            return subprocess.CompletedProcess(command, 0, "not json", "")
        return subprocess.CompletedProcess(command, 0, json.dumps({}), "")

    assert _invoke(tmp_path, monkeypatch, runner) == 2
    assert len(calls) == 1


@pytest.mark.parametrize("failure", ["exception", "timeout"])
def test_preflight_exception_or_timeout_blocks_compose_job(tmp_path, monkeypatch, failure):
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        if "config" in command:
            return subprocess.CompletedProcess(command, 0, json.dumps(_config(root=tmp_path)), "")
        if command[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, launch.BASE_IMAGE_ID + "\n", "")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 90)
        raise OSError("private details must not be printed")

    assert _invoke(tmp_path, monkeypatch, runner) == 2
    assert len(calls) == 3
    assert calls[2][0] == launch.sys.executable


@pytest.mark.parametrize("failure", ["nonzero", "exception", "timeout"])
def test_job_failure_is_returned_or_reported_without_retry(tmp_path, monkeypatch, failure):
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        if "config" in command:
            return subprocess.CompletedProcess(command, 0, json.dumps(_config(root=tmp_path)), "")
        if command[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(command, 0, launch.BASE_IMAGE_ID + "\n", "")
        if command[0] == launch.sys.executable:
            return subprocess.CompletedProcess(command, 0, "", "")
        if failure == "nonzero":
            return subprocess.CompletedProcess(command, 7, "", "")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 120)
        raise OSError("private details must not be printed")

    result = _invoke(tmp_path, monkeypatch, runner)
    assert result == (7 if failure == "nonzero" else 2)
    assert len(calls) == 4


def test_cli_rejects_missing_env_and_unknown_service_before_compose(tmp_path, monkeypatch):
    _prepare_root(tmp_path)
    monkeypatch.setattr(launch, "_root", lambda: tmp_path)
    calls = []
    monkeypatch.setattr(launch.subprocess, "run", lambda *args, **kwargs: calls.append(args))
    assert launch.main(["--instance-id", INSTANCE, "--env-file", str(tmp_path / "missing.env"),
                        "recipe-planner"]) == 2
    with pytest.raises(SystemExit):
        launch.main(["--instance-id", INSTANCE, "--env-file", str(tmp_path / "missing.env"),
                     "unknown-role"])
    assert calls == []


@pytest.mark.skipif(not shutil.which("docker"), reason="Docker CLI is unavailable")
def test_actual_compose_normalized_model_satisfies_both_planning_role_contracts(
    monkeypatch,
):
    """Exercise only `compose config`; this does not contact the daemon or run a job."""
    data_root = REPO_ROOT / "data"
    data_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="e5-compose-config-", dir=data_root) as temp_root:
        root = _prepare_root(Path(temp_root))
        env_file = root / "data" / "private.env"
        values = {
            "EDITORIAL_BASE": BASE_IMAGE,
            "RECIPE_INSTANCE_ID": INSTANCE,
            "S19_WORKER_ID": "fixture-s19-worker",
            "S19_REQUEST_ID": "fixture-s19-request-001",
            "S19_TOKEN_FILE": (root / "data" / "s19.token").as_posix(),
            "S20_WORKER_ID": "fixture-s20-worker",
            "S20_REQUEST_ID": "fixture-s20-request-001",
            "S20_TOKEN_FILE": (root / "data" / "s20.token").as_posix(),
        }
        env_file.write_text("".join(f"{key}={value}\n" for key, value in values.items()),
                            encoding="utf-8")
        assert (root / "data" / "s19.token").is_file()
        assert (root / "data" / "s20.token").is_file()
        compose_file = root / "multifunctional-platform" / "profiles" / "compose.recipe-planning.yaml"
        version = subprocess.run(
            ["docker", "compose", "version", "--short"], cwd=root,
            capture_output=True, text=True, encoding="utf-8", check=True, timeout=10,
        ).stdout.strip()
        resolved = subprocess.run(
            ["docker", "compose", "--env-file", str(env_file), "--project-name", INSTANCE,
             "-f", str(compose_file), "config", "--format", "json"],
            cwd=root, capture_output=True, text=True, encoding="utf-8", check=True, timeout=30,
        )
        config = json.loads(resolved.stdout)
        for secret in config["secrets"].values():
            secret_path = Path(secret["file"]).resolve()
            expected_path = (root / "data" / Path(secret["file"]).name).resolve()
            assert secret_path == expected_path
            assert secret_path.is_file()
            assert secret_path.is_relative_to(root.resolve())

        def redact_paths(value):
            if isinstance(value, str):
                root_text = str(root.resolve())
                return value.replace(root_text, "<PROJECT_ROOT>").replace(
                    root_text.replace("\\", "/"), "<PROJECT_ROOT>",
                )
            if isinstance(value, list):
                return [redact_paths(item) for item in value]
            if isinstance(value, dict):
                return {key: redact_paths(item) for key, item in value.items()}
            return value

        redacted_config = redact_paths(config)
        normalized_digest = hashlib.sha256(
            json.dumps(redacted_config, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False).encode()
        ).hexdigest()
        print(f"COMPOSE_MODEL version={version} sha256={normalized_digest}")

        expected_network = f"recipe-{INSTANCE}-recept"
        assert launch.validate_compose_config(
            config, INSTANCE, "recipe-reserve-worker", project_root=root,
        ) == expected_network
        assert launch.validate_compose_config(
            config, INSTANCE, "recipe-planner", project_root=root,
        ) == expected_network
        assert config["services"]["recipe-reserve-worker"]["command"] == [
            "recipe_planning_worker", "S19", "fixture-s19-worker", "fixture-s19-request-001",
            "/run/secrets/token", "/var/lib/recipe-role/claims.sqlite",
        ]
        assert config["services"]["recipe-planner"]["command"] == [
            "recipe_planning_worker", "S20", "fixture-s20-worker", "fixture-s20-request-001",
            "/run/secrets/token", "/var/lib/recipe-role/claims.sqlite",
        ]
        assert config["services"]["recipe-reserve-worker"]["secrets"] == [
            {"source": "s19_token", "target": "token"}
        ]
        assert config["services"]["recipe-planner"]["secrets"] == [
            {"source": "s20_token", "target": "token"}
        ]
        assert config["services"]["recipe-reserve-worker"]["volumes"] == [{
            "type": "volume", "source": "s19_planning_journal",
            "target": "/var/lib/recipe-role", "volume": {},
        }]
        assert config["services"]["recipe-planner"]["volumes"] == [{
            "type": "volume", "source": "s20_planning_journal",
            "target": "/var/lib/recipe-role", "volume": {},
        }]
        assert all(not service.get("ports") for service in config["services"].values())
        assert normalized_digest and version
