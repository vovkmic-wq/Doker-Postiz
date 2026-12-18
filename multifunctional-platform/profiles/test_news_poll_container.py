"""Static safety checks for the poll-only worker packaging."""

from datetime import datetime, timezone
from pathlib import Path
import runpy
import shlex

import pytest
import yaml


ROOT = Path(__file__).parent


def test_image_rejects_same_version_without_sections_or_with_changed_bytes(monkeypatch, tmp_path):
    import max_postiz_agent.collectors as collectors

    lines = (ROOT / "Dockerfile.news-poll-worker").read_text(encoding="utf-8").splitlines()
    guard, = [line for line in lines if line.startswith("RUN ") and "excluded_sections" in line]
    command = shlex.split(guard)
    assert command[:4] == ["RUN", "/opt/venv/bin/python", "-IB", "-c"]
    guard_path = tmp_path / "guard.py"
    guard_path.write_text(command[4], encoding="utf-8")
    source = ROOT.parents[1] / "src/max_postiz_agent/collectors.py"
    module = tmp_path / "collectors.py"
    module.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
    monkeypatch.setattr(collectors, "__file__", str(module))
    runpy.run_path(str(guard_path))
    module.write_bytes(module.read_bytes() + b"\n")
    with pytest.raises(SystemExit, match="NEWS_COLLECTOR_DIGEST_MISMATCH"):
        runpy.run_path(str(guard_path))
    monkeypatch.setattr(collectors, "collect_web", lambda source, cursor, http, root: None)
    with pytest.raises(TypeError, match="excluded_sections"):
        runpy.run_path(str(guard_path))


def test_worker_image_copies_all_local_runtime_modules_and_pins_01528():
    dockerfile = (ROOT / "Dockerfile.news-poll-worker").read_text(encoding="utf-8")
    required = {
        "artifact_store.py", "artifact_raw_adapter.py", "legacy_collector_adapter.py",
        "news_public_channel.py",
        "news_events.py", "news_filter.py", "news_pipeline.py", "news_poll_snapshot.py",
        "news_source_recovery.py", "news_poll_worker.py", "news_poll_runner.py", "news_poll_admission_client.py",
        "news_poll_reconciliation.py", "news_store.py",
        "news_ru_language.py",
        "profile_activation.py", "registry.py", "rss_update_metadata.py",
        "source_observation.py", "source_polling.py", "validate_profiles.py",
        "profile.schema.json", "storage_admission.py", "storage_governance.py",
        "storage_governance_runtime.py", "storage_mount_identity.py",
    }
    copied = {line.split()[1].rsplit("/", 1)[-1]
              for line in dockerfile.splitlines()
              if line.startswith("COPY multifunctional-platform/profiles/")}
    assert required <= copied
    assert "ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28" in dockerfile
    assert "p.__version__ == '0.15.28'" in dockerfile
    assert "m.version('max-postiz-agent') == '0.15.28'" in dockerfile
    assert "USER 10001:10001" in dockerfile


def test_worker_compose_has_no_sender_ports_or_docker_socket():
    compose = (ROOT / "compose.news-poll-worker.yaml").read_text(encoding="utf-8")
    assert "read_only: true" in compose
    assert "cap_drop: [ALL]" in compose
    assert "no-new-privileges:true" in compose
    assert "EDITORIAL_POLL_WORKER_CONTROL_DSN_SECRET_FILE" in compose
    assert "EDITORIAL_NEWS_DSN_SECRET_FILE" in compose
    assert "news_raw_assets:/var/lib/news-raw" in compose
    assert "docker.sock" not in compose
    assert "ports:" not in compose


def test_worker_compose_preserves_isolated_poll_only_runtime_contract():
    compose = yaml.safe_load((ROOT / "compose.news-poll-worker.yaml").read_text(encoding="utf-8"))
    assert set(compose["services"]) == {"news-poll-worker"}
    worker = compose["services"]["news-poll-worker"]
    assert worker["image"] == "max-postiz-news-poll-worker:0.15.28"
    assert worker["build"]["network"] == "none"
    assert worker["build"]["args"]["EDITORIAL_BASE"] == (
        "${EDITORIAL_BASE:?Set the verified exact 0.15.28 image ID or digest}"
    )
    assert worker["environment"]["EDITORIAL_INSTANCE_ID"] == (
        "${EDITORIAL_INSTANCE_ID:?Set one isolated profile instance ID}"
    )
    assert worker["environment"]["EDITORIAL_POLL_MAX_CONCURRENCY"] == (
        "${EDITORIAL_POLL_MAX_CONCURRENCY:?Set the owner-reviewed launch-lock poll concurrency cap}"
    )
    for key in ("EDITORIAL_POLL_CPU_LIMIT", "EDITORIAL_POLL_MEMORY_LIMIT", "EDITORIAL_POLL_PIDS_LIMIT"):
        raw_compose = (ROOT / "compose.news-poll-worker.yaml").read_text(encoding="utf-8")
        assert f"${{{key}:?Set the owner-reviewed launch-lock" in raw_compose
        assert f"${{{key}:-" not in raw_compose
    assert worker["cpus"] == "${EDITORIAL_POLL_CPU_LIMIT:?Set the owner-reviewed launch-lock CPU limit}"
    assert worker["mem_limit"] == "${EDITORIAL_POLL_MEMORY_LIMIT:?Set the owner-reviewed launch-lock memory limit}"
    assert worker["pids_limit"] == "${EDITORIAL_POLL_PIDS_LIMIT:?Set the owner-reviewed launch-lock PID limit}"
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required"
    assert worker["environment"]["EDITORIAL_STORAGE_ADMISSION_INPUT_DIR"] == "/run/storage-admission"
    assert worker["environment"]["EDITORIAL_CONTROL_DSN_FILE"] == "/run/secrets/poll_worker_control_dsn"
    assert worker["environment"]["EDITORIAL_NEWS_DSN_FILE"] == "/run/secrets/news_dsn"
    assert worker["environment"]["EDITORIAL_SOURCE_ROOT"] == "/etc/editorial/source-config"
    assert worker["secrets"] == ["poll_worker_control_dsn", "news_dsn",
                                  "storage_policy_public_key", "storage_snapshot_public_key"]
    assert worker["environment"]["EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_FILE"] == (
        "/run/secrets/storage_policy_public_key"
    )
    assert worker["environment"]["EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_FILE"] == (
        "/run/secrets/storage_snapshot_public_key"
    )
    assert worker["volumes"][:2] == [
        "news_raw_assets:/var/lib/news-raw",
        "${EDITORIAL_SOURCE_CONFIG:?Set an immutable extraction-config directory}:/etc/editorial/source-config:ro",
    ]
    assert worker["volumes"][2] == {
        "type": "bind",
        "source": "${EDITORIAL_STORAGE_ADMISSION_HOST_DIR:?Set the per-instance storage policy and snapshot directory}",
        "target": "/run/storage-admission", "read_only": True,
        "bind": {"create_host_path": False},
    }
    assert worker["networks"] == ["editorial"]
    assert worker["restart"] == "unless-stopped"
    assert worker["read_only"] is True
    assert worker["cap_drop"] == ["ALL"]
    assert worker["security_opt"] == ["no-new-privileges:true"]
    assert worker["healthcheck"]["test"] == [
        "CMD", "/opt/venv/bin/python", "-m", "news_poll_runner", "--healthcheck",
    ]
    assert not ({"ports", "devices", "privileged", "container_name"} & set(worker))
    assert compose["networks"]["editorial"]["external"] is True
    assert compose["volumes"] == {"news_raw_assets": None}
    assert set(compose["secrets"]) == {"poll_worker_control_dsn", "news_dsn",
                                       "storage_policy_public_key", "storage_snapshot_public_key"}


def test_issuer_compose_healthcheck_uses_safe_scoped_cli():
    compose = yaml.safe_load((ROOT / "compose.news-poll-admission-issuer.yaml").read_text(encoding="utf-8"))
    issuer = compose["services"]["news-poll-admission-issuer"]
    assert issuer["healthcheck"]["test"] == [
        "CMD", "/opt/venv/bin/python", "-m", "platform_entry",
        "news-poll-admission-issuer", "--healthcheck",
    ]
    raw_compose = (ROOT / "compose.news-poll-admission-issuer.yaml").read_text(encoding="utf-8")
    assert "read_text" not in raw_compose and "urlopen" not in raw_compose


def test_spb_source_relay_overlay_mounts_only_its_dedicated_socket_read_only():
    base = yaml.safe_load((ROOT / "compose.news-poll-https-relay.yaml").read_text(encoding="utf-8"))
    compose = yaml.safe_load((ROOT / "compose.news-poll-spb-relay.yaml").read_text(encoding="utf-8"))
    assert set(compose["services"]) == {"news-poll-worker"}
    base_worker = base["services"]["news-poll-worker"]
    worker = compose["services"]["news-poll-worker"]
    assert "EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE" not in worker.get("environment", {})
    effective_environment = {**base_worker["environment"], **worker.get("environment", {})}
    assert effective_environment["EDITORIAL_SOURCE_HTTPS_RELAY_CONFIG_FILE"] == (
        "/run/news-source-policy.json"
    )
    assert effective_environment["EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256"] == (
        "${EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256:?Set the exact NEWS HTTPS relay policy SHA-256 pin}"
    )
    assert base_worker["volumes"][0] == {
        "type": "bind",
        "source": "${EDITORIAL_SOURCE_HTTPS_RELAY_POLICY:?Set the exact NEWS HTTPS relay policy file}",
        "target": "/run/news-source-policy.json",
        "read_only": True,
        "bind": {"create_host_path": False},
    }
    assert worker["volumes"] == [{
        "type": "bind",
        "source": "${EDITORIAL_SPB_HTTPS_SOCKET_DIR:?Set the dedicated St Petersburg NEWS socket directory}",
        "target": "/run/news-spb-source",
        "read_only": True,
        "bind": {"create_host_path": False},
    }]
    assert not ({"ports", "networks", "secrets", "privileged"} & set(worker))


def test_storage_admission_image_import_closure_is_lightweight_and_version_pinned():
    import ast
    import hashlib
    import json
    from instance_plan import render_poll_admission_overlay_manifest

    expected_runtime_files = {
        "storage_admission.py", "storage_governance.py", "storage_governance_runtime.py",
        "storage_mount_identity.py",
    }
    expected_image_inputs = set()
    for dockerfile_name in (
        "Dockerfile.news-poll-worker", "Dockerfile.news-poll-admission-issuer",
    ):
        dockerfile_relative = f"multifunctional-platform/profiles/{dockerfile_name}"
        expected_image_inputs.add(dockerfile_relative)
        dockerfile = (ROOT / dockerfile_name).read_text(encoding="utf-8")
        for line in dockerfile.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "COPY":
                expected_image_inputs.update(
                    source for source in parts[1:-1]
                    if source.startswith("multifunctional-platform/")
                )
        copied = {
            source.rsplit("/", 1)[-1]
            for line in dockerfile.splitlines() if line.startswith("COPY ")
            for source in line.split()[1:-1]
            if source.startswith("multifunctional-platform/profiles/")
        }
        assert expected_runtime_files <= copied
        assert "ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28" in dockerfile
        assert "p.__version__ == '0.15.28'" in dockerfile
        assert "m.version('max-postiz-agent') == '0.15.28'" in dockerfile

    admission_source = (ROOT / "storage_admission.py").read_text(encoding="utf-8")
    imported_modules = {
        node.module for node in ast.walk(ast.parse(admission_source))
        if isinstance(node, ast.ImportFrom)
    }
    assert "storage_mount_identity" in imported_modules
    assert not ({"storage_volume_metrics", "storage_governance_cli", "retention_proposal"}
                & imported_modules)
    mount_source = (ROOT / "storage_mount_identity.py").read_text(encoding="utf-8")
    assert "/proc/self/fdinfo/" in mount_source and "/proc/self/mountinfo" in mount_source
    mount_imports = {
        alias.name for node in ast.walk(ast.parse(mount_source))
        if isinstance(node, ast.Import) for alias in node.names
    }
    assert "subprocess" not in mount_imports

    manifest = json.loads(render_poll_admission_overlay_manifest())
    assert set(manifest["image_build_inputs"]) == expected_image_inputs
    assert manifest["runtime_mount_identity"] == {
        "required_proc_paths": ["/proc/self/fdinfo/<descriptor>", "/proc/self/mountinfo"],
        "findmnt_binary_required": False,
        "unavailable_proc_metadata_fails_closed": True,
    }
    for relative in expected_image_inputs:
        source = ROOT.parent.parent / relative
        assert manifest["image_build_inputs"][relative] == hashlib.sha256(source.read_bytes()).hexdigest()


def test_poll_overlay_manifest_requires_exact_merged_relay_and_network_receipt():
    import json
    from instance_plan import render_poll_admission_overlay_manifest

    manifest = json.loads(render_poll_admission_overlay_manifest())
    assert manifest["format"] == "news-poll-admission-compose-v6"
    command = manifest["invocation_template_from_repository_root"]
    for overlay in ("compose.news-poll-https-relay.yaml", "compose.news-poll-spb-relay.yaml"):
        assert command.count(overlay) == 1
    assert command.index("compose.news-poll-https-relay.yaml") < command.index("compose.news-poll-spb-relay.yaml")
    lenobl = manifest["lenobl_relay"]
    assert lenobl["overlay"] in manifest["compose_inputs"]
    assert lenobl["overlay"] not in command
    assert lenobl["invocation_template_from_repository_root"].endswith(f" -f {lenobl['overlay']} up -d")
    assert lenobl["socket_directory_env"] == "EDITORIAL_LENOBL_HTTPS_SOCKET_DIR"
    assert lenobl["mount_target"] == "/run/news-lenobl-source"
    assert manifest["regional_relay_requirements"]["network_receipt_required_before_create"] is True
    assert manifest["regional_relay_requirements"]["effective_config_path"] == (
        "/run/news-source-policy.json"
    )
    assert manifest["regional_relay_requirements"]["policy_file_mount_target"] == (
        "/run/news-source-policy.json"
    )
    assert manifest["external_network_receipt"]["required_before_create"] is True
    assert manifest["external_network_receipt"]["filename_alone_is_not_evidence"] is True
    assert "Docker network inspect reports internal=true" in manifest["external_network_receipt"]["assertions"]
    pins = manifest["required_launch_lock_pins"]
    assert {pins[k] for k in ("cpu_limit_env", "memory_limit_env", "pids_limit_env", "max_concurrency_env")} == {
        "EDITORIAL_POLL_CPU_LIMIT", "EDITORIAL_POLL_MEMORY_LIMIT",
        "EDITORIAL_POLL_PIDS_LIMIT", "EDITORIAL_POLL_MAX_CONCURRENCY",
    }


def test_storage_admission_blocks_new_poll_before_durable_lease_or_fetch(monkeypatch, tmp_path):
    from contextlib import nullcontext
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker

    monkeypatch.setattr(worker, "snapshot_admission_lock", nullcontext)
    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    fixture, http = fixtures.make_http()
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: fixtures.snapshot())
    leases = []
    result = worker.poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
        poll_admission_request=lambda **request: {
            "status": "STORAGE_ADMISSION_INPUT_UNAVAILABLE", "assertion_id": None,
            "request_id": request["request_id"], "admission_state": None,
            "reason_code": "STORAGE_ADMISSION_INPUT_UNAVAILABLE",
        },
        poll_lease_begin=lambda **kwargs: leases.append(kwargs) or {"status": "leased"},
        activation_fence=lambda: None, connection=fixtures.LockConnection(), http=http,
        raw_store=object(), root=fixtures.ROOT, collector=fixtures.collectors.collect_web,
        now=lambda: fixtures.NOW,
    )
    http.close()
    assert result["status"] == "storage_blocked"
    assert result["error_code"] == "STORAGE_ADMISSION_INPUT_UNAVAILABLE"
    assert leases == [] and fixture.requests == []


def test_capacity_recovery_does_not_override_a_news_poll_pause(monkeypatch, tmp_path):
    from contextlib import nullcontext
    import news_poll_worker as worker
    import test_news_poll_worker as fixtures
    from test_storage_admission import inputs
    from test_storage_governance import policy, snapshot

    monkeypatch.setattr(worker, "snapshot_admission_lock", nullcontext)
    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    paused = {**activation, "activation_revision": 2, "state": "paused", "source_ids": []}
    current_activation = activation
    sample = snapshot()
    stamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    sample.update(instance_id=record["config"]["instance_id"], observed_at=stamp)
    sample["backup_restore"].update(last_verified_backup_at=stamp, last_restore_test_at=stamp)
    sample["volumes"][0]["free_bytes"] = 100
    limits = policy()
    for key, value in inputs(tmp_path, policy=limits, snapshot=sample).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: fixtures.snapshot())
    fixture, http = fixtures.make_http()
    leases = []

    def poll():
        return worker.poll_activated_source(
            profile_record=record, activation=activation, source_id="feed-one",
            activation_reader=lambda: current_activation,
            poll_admission_request=lambda **request: ({
                "status": "STORAGE_ADMISSION_HARD_FLOOR", "assertion_id": None,
                "request_id": request["request_id"], "admission_state": None,
                "reason_code": "STORAGE_ADMISSION_HARD_FLOOR",
            } if sample["volumes"][0]["free_bytes"] < 5000 else {
                "status": "issued", "assertion_id": request["request_id"],
                "request_id": request["request_id"], "admission_state": "allowed",
                "reason_code": "STORAGE_ADMISSION_ALLOWED",
            }),
            poll_lease_begin=lambda **kwargs: leases.append(kwargs) or {"status": "lease_rejected"},
            activation_fence=lambda: None, connection=fixtures.LockConnection(), http=http,
            raw_store=object(), root=fixtures.ROOT, collector=fixtures.collectors.collect_web,
            now=lambda: fixtures.NOW,
        )

    try:
        blocked = poll()
        assert blocked["status"] == "storage_blocked"
        assert blocked["error_code"] == "STORAGE_ADMISSION_HARD_FLOOR"
        assert leases == [] and fixture.requests == []

        sample["volumes"][0]["free_bytes"] = 5000
        inputs(tmp_path, policy=limits, snapshot=sample)
        current_activation = paused
        assert poll()["status"] == "activation_changed"
        assert leases == [] and fixture.requests == []

        current_activation = activation
        assert poll()["status"] == "lease_rejected"
        assert len(leases) == 1 and fixture.requests == []
    finally:
        http.close()
