"""Synthetic, daemon-free tests for separate pinned Compose render replay."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator

import a22n_compose_render_replay as replay


NETWORK = "editorial-control-news-synthetic"
SENTINEL = "SYNTHETIC_SECRET_DO_NOT_LOG"


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize(
    ("yaml_source", "expected"),
    [
        (b"value: !reset null\n", {"value": None}),
        (b"value: !reset []\n", {"value": []}),
        (b"value: !override [one, two]\n", {"value": ["one", "two"]}),
        (b"value: !override {mode: safe}\n", {"value": {"mode": "safe"}}),
    ],
)
def test_known_compose_merge_tags_construct_underlying_yaml_values(yaml_source, expected):
    assert replay._load_compose_documents(yaml_source) == [expected]


@pytest.mark.parametrize(
    "filename",
    [
        "compose.news-ru-e3-profile-api.yaml",
        "compose.news-ru-opencode-rpc.yaml",
    ],
)
def test_declared_news_overlays_parse_with_compose_merge_tags(filename):
    source_path = Path(__file__).with_name(filename)
    assert replay._load_compose_documents(source_path.read_bytes())


def test_unknown_compose_tag_is_rejected():
    source = b"value: !arbitrary [unsafe]\n"
    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_COMPOSE_SOURCE_INVALID"):
        replay._validate_compose_source(source, set())


def test_known_merge_tag_does_not_bypass_sensitive_value_preflight():
    source = b"services:\n  api:\n    environment:\n      TOKEN: !override ghp_abcdefghijklmnopqrstuvwxyz\n"
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_LITERAL_CREDENTIAL_REJECTED"
    ):
        replay._validate_compose_source(source, set())
    reset_null = b"services:\n  api:\n    environment:\n      API_TOKEN: !reset null\n"
    replay._validate_compose_source(reset_null, set())
    runtime_file = (
        b"services:\n  api:\n    environment:\n      API_TOKEN_FILE: /run/secrets/api_token\n"
    )
    replay._validate_compose_source(runtime_file, set())
    unsafe_file = b"services:\n  api:\n    environment:\n      API_TOKEN_FILE: /tmp/api_token\n"
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_LITERAL_SENSITIVE_VALUE_REJECTED"
    ):
        replay._validate_compose_source(unsafe_file, set())


def render_value(key: str, project_name: str, project_dir: str) -> dict:
    if key == "owner":
        return {
            "name": project_name,
            "services": {
                "profile-control-init": {"networks": {"control": {}}},
                "profile-control-postgres": {"networks": {"control": {}}},
            },
            "networks": {"control": {"name": NETWORK, "internal": True, "external": False}},
            "project_directory": project_dir,
        }
    return {
        "name": project_name,
        "services": {"profile-api": {"networks": {"control": {}}}},
        "networks": {"control": {"name": NETWORK, "external": True}},
        "project_directory": project_dir,
    }


def normalized_expected(key: str, project_name: str) -> bytes:
    value = render_value(key, project_name, "${A22N_SNAPSHOT_ROOT}/generated")
    value["synthetic_credential_fixture"] = SENTINEL
    return replay._canonical(value)


def env_hash(values: dict[str, str]) -> str:
    content = replay._environment_bytes(sorted(values), values)
    return sha(replay._canonical({"values": content.decode("ascii")}))


@pytest.fixture
def render_fixture(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    cli = tmp_path / "compose-cli"
    cli.write_bytes(b"synthetic pinned compose cli executable")
    cli.chmod(0o700)
    source_files = {
        "generated/control.yaml": (
            b"services:\n  profile-control-init:\n    image: ${OWNER_IMAGE}\n"
            b"  profile-control-postgres:\n    image: ${OWNER_DB_IMAGE}\n"
            b"networks:\n  control:\n    name: ${CONTROL_NETWORK}\n    internal: true\n"
        ),
        "generated/news.yaml": (
            b"services:\n  profile-api:\n    image: ${NEWS_IMAGE}\n"
            b"networks:\n  control:\n    name: ${CONTROL_NETWORK}\n    external: true\n"
        ),
        "generated/control-overlay.yaml": b"services:\n  profile-control-init:\n    restart: 'no'\n",
        "generated/news-overlay.yaml": b"services:\n  profile-api:\n    restart: 'no'\n",
        "profiles/generated-lock.json": b'{"schema":"synthetic-only"}\n',
    }
    for relative, content in source_files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    env_values = {
        "owner": {
            "CONTROL_NETWORK": NETWORK,
            "OWNER_DB_IMAGE": "registry.invalid/postgres@sha256:" + "1" * 64,
            "OWNER_IMAGE": "registry.invalid/profile-init@sha256:" + "2" * 64,
            "OWNER_PASSWORD": SENTINEL,
        },
        "news": {
            "CONTROL_NETWORK": NETWORK,
            "NEWS_IMAGE": "registry.invalid/profile-api@sha256:" + "3" * 64,
            "NEWS_TOKEN": SENTINEL,
        },
    }
    owner_name, news_name = "editorial-control-test", "news-ru-test"
    spec = {
        "schema_version": "a22n-compose-render-spec-v1",
        "scope": "candidate_only_offline_replay",
        "control_network_name": NETWORK,
        "compose_cli": {
            "binary_path": str(cli.resolve()),
            "binary_sha256": sha(cli.read_bytes()),
            "version": "5.5.1",
        },
        "projects": [
            {
                "key": "owner",
                "project_name": owner_name,
                "compose_files": ["generated/control.yaml", "generated/control-overlay.yaml"],
                "snapshot_files": [
                    {"path": path, "sha256": sha(content)}
                    for path, content in sorted(source_files.items())
                    if path not in {"generated/news.yaml", "generated/news-overlay.yaml"}
                ],
                "snapshot_directories": [],
                "environment_allowlist": sorted(env_values["owner"]),
                "environment_sha256": env_hash(env_values["owner"]),
                "rendered_compose_sha256": sha(normalized_expected("owner", owner_name)),
                "control_network_services": ["profile-control-init", "profile-control-postgres"],
            },
            {
                "key": "news",
                "project_name": news_name,
                "compose_files": ["generated/news.yaml", "generated/news-overlay.yaml"],
                "snapshot_files": [
                    {"path": path, "sha256": sha(content)}
                    for path, content in sorted(source_files.items())
                    if path not in {"generated/control.yaml", "generated/control-overlay.yaml"}
                ],
                "snapshot_directories": [],
                "environment_allowlist": sorted(env_values["news"]),
                "environment_sha256": env_hash(env_values["news"]),
                "rendered_compose_sha256": sha(normalized_expected("news", news_name)),
                "control_network_services": ["profile-api"],
            },
        ],
    }
    spec_bytes = canonical(spec)
    expected_spec = sha(spec_bytes)
    calls = []

    def fake_runner(command, **kwargs):
        calls.append((list(command), kwargs))
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert "DOCKER_HOST" not in kwargs["env"]
        if command[1:] == ["version", "--short"]:
            return SimpleNamespace(returncode=0, stdout=b"v5.5.1\n", stderr=b"")
        assert command[-3:] == ["config", "--format", "json"]
        assert "up" not in command and "create" not in command and "start" not in command
        project_name = command[command.index("--project-name") + 1]
        key = "owner" if project_name == owner_name else "news"
        project_dir = command[command.index("--project-directory") + 1]
        output = render_value(key, project_name, project_dir)
        output["synthetic_credential_fixture"] = SENTINEL
        return SimpleNamespace(returncode=0, stdout=canonical(output), stderr=SENTINEL.encode())

    return root, spec, spec_bytes, expected_spec, env_values, fake_runner, calls


def test_replay_renders_two_separate_projects_with_shared_control_network_and_safe_receipt(
    render_fixture,
):
    root, spec, spec_bytes, expected_spec, env_values, runner, calls = render_fixture
    spec_schema = json.loads(
        Path(__file__).with_name("a22n-compose-render-spec.schema.json").read_bytes()
    )
    Draft202012Validator.check_schema(spec_schema)
    Draft202012Validator(spec_schema).validate(spec)
    result = replay.replay_compose_projects(
        root=root,
        spec_bytes=spec_bytes,
        expected_spec_sha256=expected_spec,
        environment_by_project=env_values,
        runner=runner,
    )
    repeated = replay.replay_compose_projects(
        root=root,
        spec_bytes=spec_bytes,
        expected_spec_sha256=expected_spec,
        environment_by_project=env_values,
        runner=runner,
    )
    assert repeated.receipt == result.receipt
    assert repeated.rendered_compose == result.rendered_compose

    assert result.receipt["executable"] is False
    assert result.receipt["daemon_contacted"] is False
    assert [row["key"] for row in result.receipt["projects"]] == ["news", "owner"]
    assert all(row["rendered_compose_sha256"] for row in result.receipt["projects"])
    assert NETWORK == spec["control_network_name"]
    assert all(
        "environment_allowlist" in row and "environment_values_sha256" in row
        for row in result.receipt["projects"]
    )
    assert SENTINEL not in json.dumps(result.receipt)
    assert SENTINEL not in repr(calls)
    owner_render = json.loads(result.rendered_compose["owner"])
    news_render = json.loads(result.rendered_compose["news"])
    assert owner_render["networks"]["control"] == {
        "external": False,
        "internal": True,
        "name": NETWORK,
    }
    assert news_render["networks"]["control"] == {"external": True, "name": NETWORK}
    assert len(calls) == 6
    assert calls[0][0][1:] == ["version", "--short"]
    config_commands = [call[0] for call in calls[1:3]]
    assert all(command[-3:] == ["config", "--format", "json"] for command in config_commands)
    for project_key, command in zip(("news", "owner"), config_commands, strict=True):
        project_spec = next(
            project for project in spec["projects"] if project["key"] == project_key
        )
        assert command[command.index("--project-name") + 1] == project_spec["project_name"]
        assert command[command.index("--env-file") + 1].endswith(f".{project_key}.synthetic.env")
        file_arguments = [
            command[index + 1] for index, item in enumerate(command[:-1]) if item == "--file"
        ]
        assert [Path(path).name for path in file_arguments] == [
            Path(path).name for path in project_spec["compose_files"]
        ]
    assert "SYNTHETIC_SECRET" not in calls[0][1]["env"]


def test_changed_input_order_fails_external_spec_pin(render_fixture):
    root, spec, _, expected_spec, env_values, runner, _ = render_fixture
    changed = copy.deepcopy(spec)
    changed["projects"][0]["compose_files"].append("profiles/generated-lock.json")
    changed["projects"][0]["snapshot_files"].append(
        {
            "path": "profiles/generated-lock.json",
            "sha256": sha((root / "profiles/generated-lock.json").read_bytes()),
        }
    )
    changed["projects"][0]["compose_files"].reverse()
    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_SPEC_PIN_MISMATCH"):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=canonical(changed),
            expected_spec_sha256=expected_spec,
            environment_by_project=env_values,
            runner=runner,
        )


def test_modified_generated_artifact_fails_its_pinned_source_hash(render_fixture):
    root, _, spec_bytes, expected_spec, env_values, runner, _ = render_fixture
    (root / "profiles/generated-lock.json").write_bytes(b'{"schema":"tampered"}\n')
    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_INPUT_HASH_MISMATCH"):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=spec_bytes,
            expected_spec_sha256=expected_spec,
            environment_by_project=env_values,
            runner=runner,
        )


def test_wrong_cli_version_and_binary_digest_fail_closed(render_fixture):
    root, spec, spec_bytes, expected_spec, env_values, runner, calls = render_fixture

    def wrong_version(command, **kwargs):
        return SimpleNamespace(
            returncode=0,
            stdout=b"v5.4.0\n" if command[1:] == ["version", "--short"] else b"{}",
            stderr=SENTINEL.encode(),
        )

    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_CLI_VERSION_MISMATCH"
    ) as exc:
        replay.replay_compose_projects(
            root=root,
            spec_bytes=spec_bytes,
            expected_spec_sha256=expected_spec,
            environment_by_project=env_values,
            runner=wrong_version,
        )
    assert SENTINEL not in str(exc.value)

    cli_path = Path(spec["compose_cli"]["binary_path"])
    original = cli_path.read_bytes()
    executed_paths = set()

    def mutating_runner(command, **kwargs):
        executed_path = Path(command[0])
        executed_paths.add(executed_path)
        assert executed_path != cli_path
        assert replay._stable_binary_sha256(executed_path) == spec["compose_cli"]["binary_sha256"]
        if command[1:] == ["version", "--short"]:
            cli_path.write_bytes(original + b"drift")
            return SimpleNamespace(returncode=0, stdout=b"v5.5.1\n", stderr=b"")
        name = command[command.index("--project-name") + 1]
        key = "owner" if name == "editorial-control-test" else "news"
        output = render_value(key, name, command[command.index("--project-directory") + 1])
        output["synthetic_credential_fixture"] = SENTINEL
        return SimpleNamespace(returncode=0, stdout=canonical(output), stderr=b"")

    copied = replay.replay_compose_projects(
        root=root,
        spec_bytes=spec_bytes,
        expected_spec_sha256=expected_spec,
        environment_by_project=env_values,
        runner=mutating_runner,
    )
    assert copied.receipt["compose_cli_binary_sha256"] == spec["compose_cli"]["binary_sha256"]
    assert len(executed_paths) == 1

    changed = copy.deepcopy(spec)
    changed["compose_cli"]["binary_sha256"] = "0" * 64
    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_CLI_HASH_MISMATCH"):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=canonical(changed),
            expected_spec_sha256=sha(canonical(changed)),
            environment_by_project=env_values,
            runner=runner,
        )


def test_pinned_cli_copy_is_verified_before_private_copy_can_be_invoked(tmp_path):
    source = tmp_path / "compose-plugin.exe"
    destination = tmp_path / "private" / source.name
    payload = b"synthetic pinned standalone compose binary"
    source.write_bytes(payload)
    expected = sha(payload)
    replay._copy_pinned_binary(source, destination, expected)
    assert destination.read_bytes() == payload
    assert replay._stable_binary_sha256(destination) == expected
    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_CLI_HASH_MISMATCH"):
        replay._copy_pinned_binary(source, tmp_path / "bad" / source.name, "0" * 64)


def test_project_name_or_environment_drift_does_not_match_pinned_render(render_fixture):
    root, spec, spec_bytes, expected_spec, env_values, runner, _ = render_fixture
    changed = copy.deepcopy(spec)
    changed["projects"][1]["project_name"] = "news-ru-changed"
    changed_bytes = canonical(changed)
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_PINNED_COMPOSE_MISMATCH"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed_bytes,
            expected_spec_sha256=sha(changed_bytes),
            environment_by_project=env_values,
            runner=runner,
        )

    wrong_env = copy.deepcopy(env_values)
    wrong_env["news"]["NEWS_TOKEN"] = "SYNTHETIC_" + "CHANGED_TOKEN"
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_ENV_HASH_MISMATCH"
    ) as exc:
        replay.replay_compose_projects(
            root=root,
            spec_bytes=spec_bytes,
            expected_spec_sha256=expected_spec,
            environment_by_project=wrong_env,
            runner=runner,
        )
    assert SENTINEL not in str(exc.value)


def test_changed_rendered_service_config_fails_pinned_output_digest(render_fixture):
    root, _, spec_bytes, expected_spec, env_values, runner, _ = render_fixture

    def changed_output(command, **kwargs):
        if command[1:] == ["version", "--short"]:
            return SimpleNamespace(returncode=0, stdout=b"v5.5.1\n", stderr=b"")
        name = command[command.index("--project-name") + 1]
        key = "owner" if name == "editorial-control-test" else "news"
        output = render_value(key, name, command[command.index("--project-directory") + 1])
        output["synthetic_credential_fixture"] = SENTINEL
        if key == "news":
            output["services"]["profile-api"]["labels"] = {"synthetic.drift": "yes"}
        return SimpleNamespace(returncode=0, stdout=canonical(output), stderr=SENTINEL.encode())

    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_PINNED_COMPOSE_MISMATCH"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=spec_bytes,
            expected_spec_sha256=expected_spec,
            environment_by_project=env_values,
            runner=changed_output,
        )


def test_wrong_shared_network_name_or_direction_is_rejected(render_fixture):
    root, _, spec_bytes, expected_spec, env_values, runner, _ = render_fixture

    def mismatched_network(command, **kwargs):
        if command[1:] == ["version", "--short"]:
            return SimpleNamespace(returncode=0, stdout=b"v5.5.1\n", stderr=b"")
        name = command[command.index("--project-name") + 1]
        key = "owner" if name == "editorial-control-test" else "news"
        project_dir = command[command.index("--project-directory") + 1]
        output = render_value(key, name, project_dir)
        output["synthetic_credential_fixture"] = SENTINEL
        if key == "owner":
            output["networks"]["control"]["internal"] = False
        return SimpleNamespace(returncode=0, stdout=canonical(output), stderr=b"")

    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_OWNER_CONTROL_NETWORK_POLICY_MISMATCH"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=spec_bytes,
            expected_spec_sha256=expected_spec,
            environment_by_project=env_values,
            runner=mismatched_network,
        )

    # Make the NEWS reference differ while still marked external; the exact
    # shared network name must match.
    def wrong_news_name(command, **kwargs):
        if command[1:] == ["version", "--short"]:
            return SimpleNamespace(returncode=0, stdout=b"v5.5.1\n", stderr=b"")
        name = command[command.index("--project-name") + 1]
        key = "owner" if name == "editorial-control-test" else "news"
        project_dir = command[command.index("--project-directory") + 1]
        output = render_value(key, name, project_dir)
        output["synthetic_credential_fixture"] = SENTINEL
        if key == "news":
            output["networks"]["control"]["name"] = "different-control-network"
        return SimpleNamespace(returncode=0, stdout=canonical(output), stderr=b"")

    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_CONTROL_NETWORK_NAME_MISMATCH"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=spec_bytes,
            expected_spec_sha256=expected_spec,
            environment_by_project=env_values,
            runner=wrong_news_name,
        )


@pytest.mark.parametrize(
    "bad_source",
    [
        b"services:\n  profile-api:\n    env_file: .env\n",
        b"services:\n  profile-api:\n    environment:\n      TOKEN: ${UNPINNED_TOKEN}\n",
    ],
)
def test_env_file_discovery_and_unpinned_interpolation_are_rejected(render_fixture, bad_source):
    root, spec, _, _, env_values, runner, _ = render_fixture
    changed = copy.deepcopy(spec)
    target_path = root / "generated/news.yaml"
    target_path.write_bytes(bad_source)
    digest = sha(bad_source)
    changed_news = changed["projects"][1]
    changed_news["snapshot_files"] = [
        {
            "path": row["path"],
            "sha256": digest if row["path"] == "generated/news.yaml" else row["sha256"],
        }
        for row in changed_news["snapshot_files"]
    ]
    changed_news["rendered_compose_sha256"] = "a" * 64
    changed_bytes = canonical(changed)
    expected_code = (
        "A22N_RENDER_ENV_FILE_REFERENCE_FORBIDDEN"
        if b"env_file:" in bad_source
        else "A22N_RENDER_ENV_REFERENCE_OUTSIDE_ALLOWLIST"
    )
    with pytest.raises(replay.ComposeRenderReplayError, match=expected_code):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed_bytes,
            expected_spec_sha256=sha(changed_bytes),
            environment_by_project=env_values,
            runner=runner,
        )


@pytest.mark.parametrize(
    ("source", "error"),
    [
        (
            b"services:\n  api:\n    environment:\n      LABEL: ghp_abcdefghijklmnopqrstuvwxyz\n",
            "A22N_RENDER_LITERAL_CREDENTIAL_REJECTED",
        ),
        (
            b"services:\n  api:\n    environment:\n      password: do-not-store-this\n",
            "A22N_RENDER_LITERAL_SENSITIVE_VALUE_REJECTED",
        ),
    ],
)
def test_secret_shaped_or_sensitive_literal_yaml_fails_before_renderer(
    render_fixture, source, error
):
    root, _, spec_bytes, expected_spec, env_values, runner, calls = render_fixture
    spec = json.loads(spec_bytes)
    target = root / "generated/news.yaml"
    target.write_bytes(source)
    news = next(project for project in spec["projects"] if project["key"] == "news")
    news["snapshot_files"] = [
        {**entry, "sha256": sha(source)} if entry["path"] == "generated/news.yaml" else entry
        for entry in news["snapshot_files"]
    ]
    updated = canonical(spec)
    with pytest.raises(replay.ComposeRenderReplayError, match=error):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=updated,
            expected_spec_sha256=sha(updated),
            environment_by_project=env_values,
            runner=runner,
        )
    assert not any(command[-3:] == ["config", "--format", "json"] for command, _ in calls)


@pytest.mark.parametrize(
    ("source", "allowlist", "expected"),
    [
        ("image: $NEWS_IMAGE", {"NEWS_IMAGE"}, {"NEWS_IMAGE"}),
        ("image: $WINDIR", {"WINDIR"}, "A22N_RENDER_RESERVED_ENV_REFERENCE"),
        (
            "image: ${UNPINNED-default}",
            set(),
            "A22N_RENDER_ENV_REFERENCE_OUTSIDE_ALLOWLIST",
        ),
        ("image: $UNPINNED", set(), "A22N_RENDER_ENV_REFERENCE_OUTSIDE_ALLOWLIST"),
        ("command: '$$HOME'", set(), set()),
        ('author: "Science team"', set(), set()),
        ('label: "compass"', set(), set()),
    ],
)
def test_compose_interpolation_forms_are_detected_or_rejected(source, allowlist, expected):
    payload = f"services:\n  api:\n    {source}\n".encode()
    if isinstance(expected, str):
        with pytest.raises(replay.ComposeRenderReplayError, match=expected):
            replay._validate_compose_source(payload, allowlist)
    else:
        replay._validate_compose_source(payload, allowlist)


@pytest.mark.parametrize(
    ("fragment", "error"),
    [
        ("include: ../extra.yaml\n", "A22N_RENDER_INCLUDE_REFERENCE_UNSUPPORTED"),
        (
            "services:\n  profile-api:\n    extends:\n      file: ../base.yaml\n",
            "A22N_RENDER_EXTENDS_REFERENCE_UNSUPPORTED",
        ),
        (
            "services:\n  profile-api:\n    build:\n      context: ../..\n",
            "A22N_RENDER_BUILD_CONTEXT_UNSUPPORTED",
        ),
    ],
)
def test_unpinned_compose_file_closures_fail_closed(render_fixture, fragment, error):
    root, _, spec_bytes, expected_spec, env_values, runner, _ = render_fixture
    source = f"services:\n  profile-api:\n    image: ${'{'}NEWS_IMAGE{'}'}\n{fragment}".encode()
    changed = json.loads(spec_bytes)
    (root / "generated/news.yaml").write_bytes(source)
    changed_news = next(project for project in changed["projects"] if project["key"] == "news")
    changed_news["snapshot_files"] = [
        {**row, "sha256": sha(source)} if row["path"] == "generated/news.yaml" else row
        for row in changed_news["snapshot_files"]
    ]
    changed_news["rendered_compose_sha256"] = "f" * 64
    changed_bytes = canonical(changed)
    with pytest.raises(replay.ComposeRenderReplayError, match=error):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed_bytes,
            expected_spec_sha256=sha(changed_bytes),
            environment_by_project=env_values,
            runner=runner,
        )


def test_external_file_references_must_be_in_the_exact_snapshot_inventory(tmp_path):
    captured = tmp_path / "captured.txt"
    captured.write_text("SYNTHETIC_ONLY", encoding="utf-8")
    inventory = {"captured.txt": sha(captured.read_bytes())}

    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_EXTERNAL_FILE_UNPINNED"):
        replay._require_captured_file(str(captured), inventory={}, temp_root=tmp_path)
    replay._require_captured_file(str(captured), inventory=inventory, temp_root=tmp_path)

    captured_directory = tmp_path / "captured-directory"
    captured_directory.mkdir()
    (captured_directory / "fixture.txt").write_text("SYNTHETIC_ONLY", encoding="utf-8")
    directory_inventory = {"captured-directory/fixture.txt": sha(b"SYNTHETIC_ONLY")}
    (captured_directory / "empty-subdir").mkdir()
    directory_map = {
        "captured-directory": replay._directory_inventory_sha256(
            "captured-directory", directory_inventory, ["captured-directory/empty-subdir"]
        ),
        "captured-directory/empty-subdir": replay._directory_inventory_sha256(
            "captured-directory/empty-subdir",
            directory_inventory,
            ["captured-directory/empty-subdir"],
        ),
    }
    directory_sha = directory_map["captured-directory"]
    replay._validate_directory_snapshot(
        tmp_path, "captured-directory", directory_inventory, directory_map, directory_sha
    )
    (captured_directory / "unlisted.txt").write_text("UNPINNED", encoding="utf-8")
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_DIRECTORY_TREE_MISMATCH"
    ):
        replay._validate_directory_snapshot(
            tmp_path, "captured-directory", directory_inventory, directory_map, directory_sha
        )
    (captured_directory / "unlisted.txt").unlink()
    (captured_directory / "new-empty-subdir").mkdir()
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_DIRECTORY_TREE_MISMATCH"
    ):
        replay._validate_directory_snapshot(
            tmp_path, "captured-directory", directory_inventory, directory_map, directory_sha
        )
    (captured_directory / "new-empty-subdir").rmdir()
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_EXTERNAL_DIRECTORY_UNPINNED"
    ):
        replay._require_captured_directory(
            str(captured_directory),
            directories={},
            temp_root=tmp_path,
        )
    replay._require_captured_directory(
        str(captured_directory),
        directories={"captured-directory": directory_sha},
        temp_root=tmp_path,
    )
    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_EXTERNAL_FILE_UNPINNED"):
        replay._require_captured_file(
            str(captured_directory),
            inventory=directory_inventory,
            temp_root=tmp_path,
        )

    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_EXTERNAL_FILE_UNPINNED"):
        replay._materialize_environment(
            {"NEWS_DSN_SECRET_FILE": "@SNAPSHOT_FILE:missing.txt"},
            inventory,
            {},
            tmp_path,
        )


def test_file_backed_secret_is_accepted_only_for_exact_synthetic_file(tmp_path):
    secret_source = b"secrets:\n  db_password:\n    file: captured.txt\n"
    replay._validate_compose_source(secret_source, set())
    file_path = tmp_path / "captured.txt"
    rendered = {"secrets": {"db_password": {"file": str(file_path)}}}
    inventory = {"captured.txt": sha(b"actual-sensitive-bytes")}
    captured = {"captured.txt": b"actual-sensitive-bytes"}
    file_path.write_bytes(captured["captured.txt"])
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED"
    ):
        replay._validate_render_file_closure(
            rendered,
            inventory=inventory,
            directories={},
            captured=captured,
            temp_root=tmp_path,
        )
    synthetic = b"SYNTHETIC_TEST_SECRET\n"
    file_path.write_bytes(synthetic)
    synthetic_inventory = {"captured.txt": sha(synthetic)}
    replay._validate_render_file_closure(
        rendered,
        inventory=synthetic_inventory,
        directories={},
        captured={"captured.txt": synthetic},
        temp_root=tmp_path,
    )


def test_non_synthetic_file_backed_secret_fails_before_temp_copy_or_renderer(
    render_fixture, monkeypatch
):
    root, _, spec_bytes, _, env_values, runner, calls = render_fixture
    spec = json.loads(spec_bytes)
    news = next(project for project in spec["projects"] if project["key"] == "news")
    compose = (
        b"services:\n  profile-api:\n    image: ${NEWS_IMAGE}\n"
        b"networks:\n  control:\n    name: ${CONTROL_NETWORK}\n    external: true\n"
        b"secrets:\n  db_password:\n    file: secret.txt\n"
    )
    secret = b"actual-sensitive-secret-bytes"
    (root / "generated/news.yaml").write_bytes(compose)
    (root / "generated/secret.txt").write_bytes(secret)
    news["snapshot_files"] = [
        *[
            {**entry, "sha256": sha(compose)} if entry["path"] == "generated/news.yaml" else entry
            for entry in news["snapshot_files"]
        ],
        {"path": "generated/secret.txt", "sha256": sha(secret)},
    ]
    changed = canonical(spec)

    def forbidden_temp_directory(*args, **kwargs):
        raise AssertionError("private replay directory must not be created before preflight")

    monkeypatch.setattr(replay.tempfile, "TemporaryDirectory", forbidden_temp_directory)
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed,
            expected_spec_sha256=sha(changed),
            environment_by_project=env_values,
            runner=runner,
        )
    assert calls == []


def test_external_config_without_pinned_file_fails_before_temp_copy_or_renderer(
    render_fixture, monkeypatch
):
    root, _, spec_bytes, _, env_values, runner, calls = render_fixture
    spec = json.loads(spec_bytes)
    news = next(project for project in spec["projects"] if project["key"] == "news")
    compose = (
        b"services:\n  profile-api:\n    image: ${NEWS_IMAGE}\n"
        b"networks:\n  control:\n    name: ${CONTROL_NETWORK}\n    external: true\n"
        b"configs:\n  public-settings:\n    external: true\n"
    )
    (root / "generated/news.yaml").write_bytes(compose)
    news["snapshot_files"] = [
        {**entry, "sha256": sha(compose)} if entry["path"] == "generated/news.yaml" else entry
        for entry in news["snapshot_files"]
    ]
    changed = canonical(spec)

    def forbidden_temp_directory(*args, **kwargs):
        raise AssertionError("private replay directory must not be created before preflight")

    monkeypatch.setattr(replay.tempfile, "TemporaryDirectory", forbidden_temp_directory)
    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_EXTERNAL_FILE_UNPINNED"):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed,
            expected_spec_sha256=sha(changed),
            environment_by_project=env_values,
            runner=runner,
        )
    assert calls == []


def test_sensitive_bind_directory_file_fails_preflight_before_temp_copy(
    render_fixture, monkeypatch
):
    root, _, spec_bytes, _, env_values, runner, calls = render_fixture
    spec = json.loads(spec_bytes)
    news = next(project for project in spec["projects"] if project["key"] == "news")
    sensitive_path = "generated/token.txt"
    sensitive_content = b"private-token-content"
    (root / sensitive_path).write_bytes(sensitive_content)
    news["snapshot_files"].append({"path": sensitive_path, "sha256": sha(sensitive_content)})
    inventory = {entry["path"]: entry["sha256"] for entry in news["snapshot_files"]}
    news["snapshot_directories"] = [
        {
            "path": "generated",
            "sha256": replay._directory_inventory_sha256("generated", inventory, ["generated"]),
        }
    ]
    changed = canonical(spec)

    def forbidden_temp_directory(*args, **kwargs):
        raise AssertionError("private replay directory must not be created before preflight")

    monkeypatch.setattr(replay.tempfile, "TemporaryDirectory", forbidden_temp_directory)
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed,
            expected_spec_sha256=sha(changed),
            environment_by_project=env_values,
            runner=runner,
        )
    assert calls == []


def test_credential_bytes_in_non_sensitive_bind_file_fail_preflight(render_fixture, monkeypatch):
    root, _, spec_bytes, _, env_values, runner, calls = render_fixture
    spec = json.loads(spec_bytes)
    news = next(project for project in spec["projects"] if project["key"] == "news")
    credential_path = "generated/notes.txt"
    credential_content = b"build note: ghp_abcdefghijklmnopqrstuvwxyz"
    (root / credential_path).write_bytes(credential_content)
    news["snapshot_files"].append({"path": credential_path, "sha256": sha(credential_content)})
    inventory = {entry["path"]: entry["sha256"] for entry in news["snapshot_files"]}
    news["snapshot_directories"] = [
        {
            "path": "generated",
            "sha256": replay._directory_inventory_sha256("generated", inventory),
        }
    ]
    changed = canonical(spec)

    def forbidden_temp_directory(*args, **kwargs):
        raise AssertionError("private replay directory must not be created before preflight")

    monkeypatch.setattr(replay.tempfile, "TemporaryDirectory", forbidden_temp_directory)
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_NON_SYNTHETIC_FILE_REJECTED"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed,
            expected_spec_sha256=sha(changed),
            environment_by_project=env_values,
            runner=runner,
        )
    assert calls == []


def test_directory_change_during_cli_config_fails_before_receipt(render_fixture):
    root, _, spec_bytes, _, env_values, _, _ = render_fixture
    spec = json.loads(spec_bytes)
    owner = next(project for project in spec["projects"] if project["key"] == "owner")
    news = next(project for project in spec["projects"] if project["key"] == "news")
    news["snapshot_files"] = sorted(
        [
            *news["snapshot_files"],
            *[entry for entry in owner["snapshot_files"] if entry["path"].startswith("generated/")],
        ],
        key=lambda entry: entry["path"],
    )
    inventory = {entry["path"]: entry["sha256"] for entry in news["snapshot_files"]}
    news["snapshot_directories"] = [
        {
            "path": "generated",
            "sha256": replay._directory_inventory_sha256("generated", inventory),
        }
    ]
    changed = canonical(spec)

    def mutating_runner(command, **kwargs):
        if command[1:] == ["version", "--short"]:
            return SimpleNamespace(returncode=0, stdout=b"v5.5.1\n", stderr=b"")
        name = command[command.index("--project-name") + 1]
        if name == "news-ru-test":
            (root / "generated/untracked-empty").mkdir()
        project_dir = command[command.index("--project-directory") + 1]
        key = "owner" if name == "editorial-control-test" else "news"
        output = render_value(key, name, project_dir)
        output["synthetic_credential_fixture"] = SENTINEL
        return SimpleNamespace(returncode=0, stdout=canonical(output), stderr=b"")

    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_DIRECTORY_TREE_MISMATCH"
    ):
        replay.replay_compose_projects(
            root=root,
            spec_bytes=changed,
            expected_spec_sha256=sha(changed),
            environment_by_project=env_values,
            runner=mutating_runner,
        )


def test_receipt_schema_has_no_place_for_render_bytes_or_environment_values(render_fixture):
    root, _, spec_bytes, expected_spec, env_values, runner, _ = render_fixture
    result = replay.replay_compose_projects(
        root=root,
        spec_bytes=spec_bytes,
        expected_spec_sha256=expected_spec,
        environment_by_project=env_values,
        runner=runner,
    )
    schema_path = Path(__file__).with_name("a22n-compose-render-receipt.schema.json")
    schema = json.loads(schema_path.read_bytes())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(result.receipt)
    forbidden = {"rendered_compose", "rendered_compose_bytes", "environment_values", "environment"}
    assert not (forbidden & set(result.receipt))
    assert SENTINEL not in json.dumps(result.receipt)


def test_failed_renderer_stderr_is_not_reflected_in_failure_code(render_fixture):
    root, _, spec_bytes, expected_spec, env_values, _, _ = render_fixture

    def failing_runner(command, **kwargs):
        return SimpleNamespace(returncode=1, stdout=b"", stderr=SENTINEL.encode())

    with pytest.raises(replay.ComposeRenderReplayError, match="A22N_RENDER_COMMAND_FAILED") as exc:
        replay.replay_compose_projects(
            root=root,
            spec_bytes=spec_bytes,
            expected_spec_sha256=expected_spec,
            environment_by_project=env_values,
            runner=failing_runner,
        )
    assert SENTINEL not in str(exc.value)


def test_secret_looking_environment_is_rejected_unless_marked_synthetic():
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_NON_SYNTHETIC_SECRET_REJECTED"
    ):
        replay._environment_bytes(["NEWS_TOKEN"], {"NEWS_TOKEN": "not-synthetic"})
    with pytest.raises(
        replay.ComposeRenderReplayError, match="A22N_RENDER_CREDENTIAL_SHAPED_VALUE_REJECTED"
    ):
        replay._environment_bytes(["SAFE_LABEL"], {"SAFE_LABEL": "ghp_abcdefghijklmnopqrstuvwxyz"})
