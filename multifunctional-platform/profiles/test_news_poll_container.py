"""Static safety checks for the poll-only worker packaging."""

from pathlib import Path


ROOT = Path(__file__).parent


def test_worker_image_copies_all_local_runtime_modules_and_pins_01528():
    dockerfile = (ROOT / "Dockerfile.news-poll-worker").read_text(encoding="utf-8")
    required = {
        "artifact_store.py", "artifact_raw_adapter.py", "legacy_collector_adapter.py",
        "news_events.py", "news_filter.py", "news_pipeline.py", "news_poll_snapshot.py",
        "news_poll_worker.py", "news_poll_runner.py", "news_store.py",
        "profile_activation.py", "registry.py", "rss_update_metadata.py",
        "source_observation.py", "source_polling.py", "validate_profiles.py",
        "profile.schema.json",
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
    assert "EDITORIAL_CONTROL_DSN_SECRET_FILE" in compose
    assert "EDITORIAL_NEWS_DSN_SECRET_FILE" in compose
    assert "news_raw_assets:/var/lib/news-raw" in compose
    assert "docker.sock" not in compose
    assert "ports:" not in compose
