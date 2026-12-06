"""Static safety checks for the poll-only worker packaging."""

from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).parent


def test_worker_image_copies_all_local_runtime_modules_and_pins_01528():
    dockerfile = (ROOT / "Dockerfile.news-poll-worker").read_text(encoding="utf-8")
    required = {
        "artifact_store.py", "artifact_raw_adapter.py", "legacy_collector_adapter.py",
        "news_events.py", "news_filter.py", "news_pipeline.py", "news_poll_snapshot.py",
        "news_poll_worker.py", "news_poll_runner.py", "news_poll_reconciliation.py", "news_store.py",
        "news_ru_language.py",
        "profile_activation.py", "registry.py", "rss_update_metadata.py",
        "source_observation.py", "source_polling.py", "validate_profiles.py",
        "profile.schema.json", "storage_admission.py", "storage_governance.py",
        "storage_governance_runtime.py",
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
    assert worker["volumes"] == [
        "news_raw_assets:/var/lib/news-raw",
        "${EDITORIAL_SOURCE_CONFIG:?Set an immutable extraction-config directory}:/etc/editorial/source-config:ro",
        "${EDITORIAL_STORAGE_ADMISSION_HOST_DIR:?Set the per-instance storage policy and snapshot directory}:/run/storage-admission:ro",
    ]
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


def test_storage_admission_blocks_new_poll_before_durable_lease_or_fetch(monkeypatch, tmp_path):
    import test_news_poll_worker as fixtures
    import news_poll_worker as worker

    record = fixtures.profile_record()
    activation = fixtures.activation_for(record)
    fixture, http = fixtures.make_http()
    monkeypatch.setattr(worker, "load_source_poll_snapshot", lambda *_a, **_kw: fixtures.snapshot())
    monkeypatch.setattr("storage_admission.check_storage_admission", lambda *_a, **_kw: {
        "allowed": False, "state": "blocked", "reason_code": "STORAGE_ADMISSION_INPUT_UNAVAILABLE",
        "policy_id": None, "policy_revision": None,
    })
    leases = []
    result = worker.poll_activated_source(
        profile_record=record, activation=activation, source_id="feed-one",
        activation_reader=lambda: activation,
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
    import news_poll_worker as worker
    import test_news_poll_worker as fixtures
    from test_storage_admission import inputs
    from test_storage_governance import policy, snapshot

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
