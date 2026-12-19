"""Tests for the inert E3 profile templates."""

import copy
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from validate_profiles import is_auxiliary_config, validate_directory, validate_profile
from instance_plan import (
    build_plan, render_compose_set, render_instance_compose,
    render_role_provision_compose, write_compose_set,
)
from profiles_api_entry import _database_environment, load_owner_credentials, validate_database_dsn
from legacy_collector_adapter import compile_collector_source


ROOT = Path(__file__).parent


def test_all_profile_templates_are_unique_and_inert():
    result = validate_directory(ROOT / "examples")
    assert {row["profile"] for row in result} == {
        "science", "news", "recipes", "finance", "trend-media"
    }
    assert len({row["instance_id"] for row in result}) == 6


def test_profile_directory_ignores_other_versioned_configuration_documents():
    result = validate_directory(ROOT / "examples")
    assert {
        "storage-policy-news-synthetic.json", "finance-source-policy.disabled.json",
    }.isdisjoint({row["file"] for row in result})


def test_profile_directory_rejects_malformed_profile_even_with_unknown_schema(tmp_path):
    for path in (ROOT / "examples").glob("*.json"):
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("instance_id") == "news-template":
            value.pop("schema_version")
            value["schema"] = "unknown-profile-schema"
        (tmp_path / path.name).write_text(json.dumps(value), encoding="utf-8")

    with pytest.raises(ValueError, match="profile does not match schema"):
        validate_directory(tmp_path)


def _configured_news(source_url="https://feeds.example.test/news.xml"):
    profile = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    profile["sources"] = [{
        "source_id": "synthetic-rss",
        "kind": "rss",
        "url": source_url,
        "article_url_policy": {"origin": "https://feeds.example.test", "path_prefixes": ["/materials/"]},
        "enabled": False,
        "collector": {"max_items_per_run": 50, "language_hint": "auto", "full_text": False},
        "rights": {"status": "unknown", "basis": "not yet reviewed", "evidence_hashes": [],
                    "allowed_uses": []},
    }]
    return profile


def test_paused_profile_can_store_disabled_source_with_rights_provenance():
    profile = _configured_news()
    validate_profile(profile)
    compiled = compile_collector_source(profile["sources"][0])
    assert compiled == {
        "id": "synthetic-rss", "type": "rss", "endpoint": "https://feeds.example.test/news.xml",
        "max_items_per_run": 50, "language_hint": "auto", "full_text": False,
        "article_url_policy": {"origin": "https://feeds.example.test", "path_prefixes": ["/materials/"]},
    }


def test_any_token_topic_matching_is_limited_to_ru_news_without_translation():
    profile = json.loads(
        (ROOT / "examples" / "news-ru-no-translation.json").read_text(encoding="utf-8")
    )
    validate_profile(profile)

    profile["topics"]["languages"] = ["ru", "en"]
    with pytest.raises(ValueError, match="only allowed for RU-only NEWS"):
        validate_profile(profile)

    profile["topics"]["languages"] = ["ru"]
    profile["pipeline"]["translation"] = "when_needed"
    with pytest.raises(ValueError, match="only allowed for RU-only NEWS"):
        validate_profile(profile)

    profile["pipeline"]["translation"] = "none"
    profile["profile"] = "finance"
    with pytest.raises(ValueError, match="only allowed for RU-only NEWS"):
        validate_profile(profile)


def test_starter_template_directory_still_requires_empty_sources(tmp_path):
    for path in (ROOT / "examples").glob("*.json"):
        profile = json.loads(path.read_text(encoding="utf-8"))
        if path.name == "news.json":
            profile = _configured_news()
        (tmp_path / path.name).write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="starter templates"):
        validate_directory(tmp_path)


def test_finance_policy_schema_version_does_not_hide_a_profile():
    profile = _configured_news()
    profile["schema_version"] = "finance-source-policy-v1"
    assert not is_auxiliary_config(profile)


@pytest.mark.parametrize("url", [
    "http://feeds.example.test/rss", "https://user:pass@feeds.example.test/rss",
    "https://localhost/rss", "https://127.0.0.1/rss", "https://feeds.example.test/rss#fragment",
])
def test_paused_profile_rejects_unsafe_or_ambiguous_source_url(url):
    profile = _configured_news(url)
    with pytest.raises(ValueError):
        validate_profile(profile)


def test_paused_profile_rejects_enabled_or_duplicate_sources():
    profile = _configured_news()
    source = profile["sources"][0]
    source["enabled"] = True
    with pytest.raises(ValueError):
        validate_profile(profile)
    source["enabled"] = False
    profile["sources"].append(copy.deepcopy(source))
    with pytest.raises(ValueError, match="unique"):
        validate_profile(profile)


def test_publisher_group_requires_linked_evidence_hash():
    profile = _configured_news()
    source = profile["sources"][0]
    source["publisher_group"] = "example-agency"
    with pytest.raises(ValueError, match="publisher group identity"):
        validate_profile(profile)
    source["publisher_group_evidence_hash"] = "b" * 64
    validate_profile(profile)


def test_json_api_source_compiles_only_bounded_mapping_and_rejects_enabled_source():
    source = _configured_news()["sources"][0]
    source.update(kind="api", collector={
        "max_items_per_run": 20, "language_hint": "en", "full_text": False,
        "api": {"items_path": "data.items", "next_path": "data.next",
                "cursor_param": "cursor", "max_pages": 3,
                "fields": {"id": "id", "text": "summary", "url": "url",
                           "published_at": "created_at"}},
    })
    profile = _configured_news()
    profile["sources"] = [source]
    validate_profile(profile)
    compiled = compile_collector_source(source)
    assert compiled["type"] == "json_api"
    assert compiled["api"]["max_pages"] == 3
    assert compiled["endpoint"] == source["url"]
    assert compiled["api"]["fields"]["published_at"] == "created_at"
    source["enabled"] = True
    with pytest.raises(ValueError, match="ACTIVATION_NOT_IMPLEMENTED"):
        compile_collector_source(source)


def test_json_api_missing_optional_fields_get_absent_paths():
    source = _configured_news()["sources"][0]
    source.update(kind="api", collector={
        "max_items_per_run": 20, "language_hint": "en", "full_text": False,
        "api": {"items_path": "data.items", "max_pages": 1,
                "fields": {"id": "id", "text": "summary", "url": "url"}},
    })
    compiled = compile_collector_source(source)
    assert compiled["api"]["fields"]["published_at"].startswith("__editorial_optional_")
    assert compiled["api"]["fields"]["title"].startswith("__editorial_optional_")
    assert "published_at" not in source["collector"]["api"]["fields"]


def test_source_polling_policy_rejects_backoff_max_below_base():
    profile = _configured_news()
    profile["sources"][0]["collector"]["polling"] = {
        "min_interval_seconds": 300, "backoff_base_seconds": 120,
        "backoff_max_seconds": 60,
    }
    with pytest.raises(ValueError, match="source polling policy is outside bounds"):
        validate_profile(profile)


def test_html_source_compiles_pinned_extraction_profile():
    profile = _configured_news()
    source = profile["sources"][0]
    source.update(kind="html", collector={
        "max_items_per_run": 1, "language_hint": "en", "full_text": True,
        "extraction_profile": "public_article_v1",
    })
    validate_profile(profile)
    compiled = compile_collector_source(source)
    assert compiled["type"] == "html"
    assert compiled["extraction_profile"] == "public_article_v1"
    assert compiled["full_text"] is True


def test_source_rights_require_evidence_for_verified_uses():
    profile = _configured_news()
    rights = profile["sources"][0]["rights"]
    rights["status"] = "verified"
    rights["allowed_uses"] = ["full_translation"]
    with pytest.raises(ValueError, match="evidence hashes"):
        validate_profile(profile)
    rights["evidence_hashes"] = ["a" * 64]
    validate_profile(profile)


def test_unknown_source_rights_cannot_authorize_summary_use():
    profile = _configured_news()
    rights = profile["sources"][0]["rights"]
    assert rights["status"] == "unknown"
    rights["allowed_uses"] = ["summary"]
    with pytest.raises(ValueError, match="source uses require verified rights evidence"):
        validate_profile(profile)


def test_license_terms_url_and_pin_are_paired_and_evidence_backed():
    profile = _configured_news()
    rights = profile["sources"][0]["rights"]
    rights.update(license_url="https://licenses.example.test/terms",
                  license_terms_sha256="b" * 64)
    with pytest.raises(ValueError, match="included in immutable rights evidence"):
        validate_profile(profile)
    rights["evidence_hashes"].append("b" * 64)
    validate_profile(profile)
    rights.pop("license_terms_sha256")
    with pytest.raises(ValueError, match="configured together"):
        validate_profile(profile)


@pytest.mark.parametrize("url", [
    "http://licenses.example.test/terms",
    "https://localhost/terms",
    "https://127.0.0.1/terms",
    "https://user@licenses.example.test/terms",
    "https://licenses.example.test/terms#fragment",
])
def test_license_terms_url_must_be_public_https_without_credentials_or_fragment(url):
    profile = _configured_news()
    rights = profile["sources"][0]["rights"]
    rights.update(license_url=url, license_terms_sha256="b" * 64)
    rights["evidence_hashes"].append("b" * 64)
    with pytest.raises(ValueError, match="license URL"):
        validate_profile(profile)


def test_dry_run_instance_plan_is_namespace_isolated():
    plan = build_plan(ROOT / "examples")
    assert plan["resources_created"] is False
    assert plan["plan_revision"].startswith("sha256:")
    rows = plan["instances"]
    projects = [row["compose_project"] for row in rows]
    networks = [row["network"] for row in rows]
    volumes = [name for row in rows for name in row["volumes"].values()]
    databases = [row["database"]["name"] for row in rows]
    assert len(set(projects)) == len(projects) == 6
    assert len(set(networks)) == len(networks) == 6
    assert len(set(volumes)) == len(volumes) == 42
    assert len(set(databases)) == len(databases) == 6
    assert all(row["database"]["volume"] == row["volumes"]["postgres"] for row in rows)
    assert not (set(networks) & set(volumes))
    assert all(not row["target_bindings"] and row["state"] == "paused" for row in rows)
    assert all(row["config_revision"].startswith("sha256:") for row in rows)


def test_instance_plan_revision_tracks_config_and_is_deterministic(tmp_path):
    source = ROOT / "examples"
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    for path in source.glob("*.json"):
        content = path.read_bytes()
        (first_dir / path.name).write_bytes(content)
        (second_dir / path.name).write_bytes(content)

    first = build_plan(first_dir)
    same = build_plan(first_dir)
    assert first["plan_revision"] == same["plan_revision"]

    changed_path = second_dir / "news.json"
    changed = json.loads(changed_path.read_text(encoding="utf-8"))
    changed_path.write_text(json.dumps(changed, ensure_ascii=False, indent=2), encoding="utf-8")
    reformatted = build_plan(second_dir)
    assert first["plan_revision"] == reformatted["plan_revision"]

    changed["topics"]["include"].append("квантовые вычисления")
    changed_path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
    second = build_plan(second_dir)
    assert first["plan_revision"] != second["plan_revision"]
    first_news = next(row for row in first["instances"] if row["instance_id"] == "news-template")
    second_news = next(row for row in second["instances"] if row["instance_id"] == "news-template")
    assert first_news["config_revision"] != second_news["config_revision"]


def test_instance_compose_manifest_is_scoped_private_and_secret_safe():
    root = ROOT / "examples"
    image = "sha256:" + "a" * 64
    postgres = "docker.io/library/postgres:17@sha256:" + "d" * 64
    first = render_instance_compose(root, "news-template", image, postgres)
    second = render_instance_compose(root, "recipes-template", image, postgres)
    first_compose = yaml.safe_load(first)
    assert "name: news-template" in first and "name: recipes-template" in second
    assert f"image: {image}" in first
    assert "EDITORIAL_PLATFORM_IMAGE" not in first
    assert 'command: ["profile-api"]' in first
    assert first_compose["services"]["profile-api"]["environment"]["EDITORIAL_INSTANCE_ID"] == "news-template"
    assert "internal: true" in first
    assert "/news-template/postgres" in first
    assert "/news-template/state" in first
    assert "/news-template/media" in first
    assert "editorial_database_url" in first
    assert 'command: ["editorial-db-init"]' in first
    assert "condition: service_completed_successfully" in first
    assert "/news-template/hourly-articles" in first
    assert "/recipes-template/hourly-articles" in second
    assert "EDITORIAL_CONTROL_NETWORK_NAME" in first
    assert "name: editorial-api-news-template" in first
    assert "name: editorial-api-recipes-template" in second
    assert "profile-control-init" not in first
    assert "profile-control-role-init" not in first
    assert "profile_control_admin_dsn" not in first
    assert "PROFILE_CONTROL_DATABASE_USER: api_news_template" in first
    assert "profile_control_admin_dsn" not in first_compose["services"]["profile-api"]["secrets"]
    assert all("profile_control_admin_dsn" not in service.get("secrets", [])
               for service in first_compose["services"].values())
    assert "EDITORIAL_POSTGRES_PASSWORD_FILE" in first
    assert "EDITORIAL_DATABASE_NAME: news_template_editorial" in first
    assert "PROFILE_CONTROL_DATABASE_NAME: editorial_control" in first
    assert "PROFILE_CONTROL_DATABASE_HOST: profile-control-postgres" in first
    assert "EDITORIAL_POSTGRES_PASSWORD_FILE" in first
    assert "targets" not in first and 'command: ["profile-api"]' in first
    assert "news-template" not in second


@pytest.mark.parametrize("image", [
    "max-postiz-editorial-platform:0.15.28",
    "latest",
    "repo@sha256:ABCDEF",
    "repo@sha256:" + "g" * 64,
])
def test_instance_compose_rejects_mutable_or_invalid_platform_image(image):
    with pytest.raises(ValueError, match="IMMUTABLE_DIGEST"):
        render_instance_compose(
            ROOT / "examples", "news-template", image, "sha256:" + "d" * 64,
        )


def test_instance_compose_rejects_unknown_profile_id():
    with pytest.raises(ValueError, match="exactly one"):
        render_instance_compose(
            ROOT / "examples", "missing-template", "sha256:" + "a" * 64,
            "sha256:" + "d" * 64,
        )


@pytest.mark.parametrize("postgres", ["postgres:latest", "registry:5443/postgres:17", "postgres"])
def test_instance_compose_rejects_mutable_postgres_image(postgres):
    with pytest.raises(ValueError, match="POSTGRES_IMAGE_MUST_BE_IMMUTABLE_DIGEST"):
        render_instance_compose(
            ROOT / "examples", "news-template", "sha256:" + "a" * 64, postgres,
        )


def test_compose_set_uses_one_immutable_pin_for_every_service():
    pin = "registry.example:5443/editorial/platform:0.15.28@sha256:" + "b" * 64
    postgres = "docker.io/library/postgres:17@sha256:" + "d" * 64
    rendered = render_compose_set(ROOT / "examples", pin, postgres)
    assert len(rendered) == 14
    assert all(pin in content for name, content in rendered.items()
               if name != "compose-overlays/news-poll-admission.json")
    assert all("EDITORIAL_PLATFORM_IMAGE" not in content for content in rendered.values())
    assert all("RENDER_REQUIRED_" not in content for content in rendered.values())
    assert all(postgres in content for name, content in rendered.items()
               if name == "control-plane.yaml" or name.endswith("/compose.yaml"))
    control = yaml.safe_load(rendered["control-plane.yaml"])
    assert "pg_isready -h 127.0.0.1 " in control["services"]["profile-control-postgres"]["healthcheck"]["test"][1]
    assert control["services"]["platform-image-check"]["image"] == pin
    for name, content in rendered.items():
        if name in {"control-plane.yaml", "compose-overlays/news-poll-admission.json"}:
            continue
        compose = yaml.safe_load(content)
        if name.endswith("/provision-role.yaml"):
            role_init = compose["services"]["profile-control-role-init"]
            assert role_init["profiles"] == ["provision"]
            assert "profile_control_admin_dsn" in role_init["secrets"]
            assert "editorial-platform" not in compose
            continue
        assert "pg_isready -h 127.0.0.1 " in compose["services"]["postgres"]["healthcheck"]["test"][1]
        assert compose["services"]["profile-api"]["image"] == pin
        assert compose["services"]["editorial-db-init"]["image"] == pin


def test_compose_set_writer_records_hashes_and_refuses_existing_content(tmp_path):
    output = tmp_path / "generated"
    pin = "sha256:" + "c" * 64
    postgres = "sha256:" + "d" * 64
    record = write_compose_set(ROOT / "examples", pin, postgres, output)
    assert record["platform_image"] == pin
    assert record["postgres_image"] == postgres
    plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
    assert plan == record
    assert len(record["compose_sha256"]) == 14
    overlay_path = "compose-overlays/news-poll-admission.json"
    overlay_manifest = json.loads((output / overlay_path).read_text(encoding="utf-8"))
    assert overlay_manifest["format"] == "news-poll-admission-compose-v6"
    assert record["compose_sha256"][overlay_path]
    assert overlay_manifest["invocation_template_from_repository_root"] == (
        'docker compose --project-name "${EDITORIAL_INSTANCE_ID:?Set the validated unique profile instance ID}" '
        "-f multifunctional-platform/profiles/compose.news-poll-worker.yaml "
        "-f multifunctional-platform/profiles/compose.news-poll-admission-issuer.yaml "
        "-f multifunctional-platform/profiles/compose.news-poll-https-relay.yaml "
        "-f multifunctional-platform/profiles/compose.news-poll-spb-relay.yaml up -d"
    )
    assert "shell template, not argv" in overlay_manifest["warning"]
    assert overlay_manifest["required_instance_environment"] == "EDITORIAL_INSTANCE_ID"
    assert "EDITORIAL_CONTROL_NETWORK_NAME" in overlay_manifest["required_external_networks"]
    assert overlay_manifest["isolated_network_name_template"] == "poll-admission-${EDITORIAL_INSTANCE_ID}"
    assert overlay_manifest["issuer_alias_template"] == "poll-issuer-${EDITORIAL_INSTANCE_ID}"
    assert overlay_manifest["required_admission_network_pins"] == {
        "subnet_env": "EDITORIAL_ADMISSION_SUBNET",
        "issuer_ipv4_env": "EDITORIAL_ADMISSION_ISSUER_IPV4",
        "constraints": [
            "strict IPv4 CIDR wholly contained in RFC1918 space",
            "issuer IPv4 is a usable host inside that CIDR",
            "compare CIDR against Docker network subnets and all host routes before up; reject any overlap",
        ],
        "read_only_preflight_commands": [
            "docker network inspect $(docker network ls -q) --format '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'",
            "ip route show table all",
        ],
    }
    for relative, digest in overlay_manifest["compose_inputs"].items():
        source = ROOT / Path(relative).name
        assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    base = yaml.safe_load((ROOT / "compose.news-poll-worker.yaml").read_text())
    overlay = yaml.safe_load((ROOT / "compose.news-poll-admission-issuer.yaml").read_text())
    worker_networks = set(base["services"]["news-poll-worker"]["networks"])
    worker_networks.update(overlay["services"]["news-poll-worker"]["networks"])
    issuer_networks = set(overlay["services"]["news-poll-admission-issuer"]["networks"])
    assert worker_networks == {"editorial", "control", "poll_admission"}
    assert issuer_networks == {"control", "poll_admission"}
    expected_host = "poll-issuer-${EDITORIAL_INSTANCE_ID:?Set one isolated profile instance ID}"
    assert overlay["services"]["news-poll-worker"]["environment"][
        "EDITORIAL_STORAGE_ADMISSION_ISSUER_URL"
    ] == f"http://{expected_host}:8091/v1/assertions"
    issuer_poll_network = overlay["services"]["news-poll-admission-issuer"]["networks"]["poll_admission"]
    assert issuer_poll_network["aliases"] == [expected_host]
    assert "aliases" not in overlay["services"]["news-poll-admission-issuer"]["networks"]["control"]
    assert overlay["networks"]["poll_admission"] == {
        "internal": True,
        "name": "poll-admission-${EDITORIAL_INSTANCE_ID:?Set one validated isolated profile instance ID}",
        "ipam": {
            "config": [{
                "subnet": "${EDITORIAL_ADMISSION_SUBNET:?Set the pinned private subnet for this poller/issuer pair}",
            }],
        },
    }
    issuer_poll_network = overlay["services"]["news-poll-admission-issuer"]["networks"]["poll_admission"]
    assert issuer_poll_network["ipv4_address"] == (
        "${EDITORIAL_ADMISSION_ISSUER_IPV4:?Set the pinned issuer IPv4 inside the admission subnet}"
    )
    assert overlay["services"]["news-poll-admission-issuer"]["environment"][
        "EDITORIAL_POLL_ADMISSION_ISSUER_BIND"
    ] == issuer_poll_network["ipv4_address"]
    assert "ipv4_address" not in overlay["services"]["news-poll-admission-issuer"]["networks"]["control"]
    ipam_subnet = overlay["networks"]["poll_admission"]["ipam"]["config"][0]["subnet"]
    assert ipam_subnet == "${EDITORIAL_ADMISSION_SUBNET:?Set the pinned private subnet for this poller/issuer pair}"
    healthcheck = " ".join(overlay["services"]["news-poll-admission-issuer"]["healthcheck"]["test"])
    assert healthcheck.endswith("news-poll-admission-issuer --healthcheck")
    assert "EDITORIAL_POLL_ADMISSION_ISSUER_BIND" not in healthcheck
    assert "127.0.0.1" not in healthcheck
    assert len("poll-admission-" + "x" * 48) == 63
    assert len("poll-issuer-" + "x" * 48) == 60
    assert "news-poll-admission-issuer" not in overlay["services"]["news-poll-worker"][
        "environment"]["EDITORIAL_STORAGE_ADMISSION_ISSUER_URL"]
    assert overlay["services"]["news-poll-worker"]["depends_on"] == {
        "news-poll-admission-issuer": {"condition": "service_healthy"},
    }
    for service in (*base["services"].values(), *overlay["services"].values()):
        assert "ports" not in service
    with pytest.raises(ValueError, match="NOT_EMPTY"):
        write_compose_set(ROOT / "examples", pin, postgres, output)


def test_instance_database_dsn_must_stay_in_its_compose_boundary():
    validate_database_dsn("host=postgres dbname=news_template_editorial user=editorial",
                           expected_db="news_template_editorial", expected_host="postgres")
    with pytest.raises(ValueError, match="DATABASE_NAME_MISMATCH"):
        validate_database_dsn("host=postgres dbname=recipes_template_editorial user=editorial",
                               expected_db="news_template_editorial", expected_host="postgres")
    with pytest.raises(ValueError, match="DATABASE_HOST_MISMATCH"):
        validate_database_dsn("host=other-db dbname=news_template_editorial user=editorial",
                              expected_db="news_template_editorial", expected_host="postgres")
    with pytest.raises(ValueError, match="DATABASE_USER_MISMATCH"):
        validate_database_dsn("host=postgres dbname=news_template_editorial user=profile_control",
                              expected_db="news_template_editorial", expected_host="postgres")
    validate_database_dsn(
        "host=profile-control-postgres dbname=editorial_control user=api_news_template",
        expected_db="editorial_control", expected_host="profile-control-postgres",
        expected_user="api_news_template",
    )
    for route_override in (
        "hostaddr=10.20.30.95", "service=production", "target_session_attrs=read-write",
        "port=6432",
    ):
        with pytest.raises(ValueError):
            validate_database_dsn(
                f"host=profile-control-postgres dbname=editorial_control user=api_news_template {route_override}",
                expected_db="editorial_control", expected_host="profile-control-postgres",
                expected_user="api_news_template",
            )


def test_instance_core_database_environment_is_validated(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "app.json").write_text(json.dumps({
        "database_url_env": "DATABASE_URL", "state_dir": "data/state",
        "media_dir": "data/media", "logs_dir": "data/logs",
    }), encoding="utf-8")
    assert _database_environment(tmp_path) == "DATABASE_URL"
    invalid = {"database_url_env": "DATABASE_URL", "state_dir": "elsewhere",
               "media_dir": "data/media", "logs_dir": "data/logs"}
    (config / "app.json").write_text(json.dumps(invalid), encoding="utf-8")
    with pytest.raises(ValueError, match="INSTANCE_LAYOUT_UNSUPPORTED"):
        _database_environment(tmp_path)


def test_control_plane_compose_has_one_internal_shared_database():
    compose = yaml.safe_load((ROOT / "compose.control-plane.yaml").read_text(encoding="utf-8"))
    db = compose["services"]["profile-control-postgres"]
    initializer = compose["services"]["profile-control-init"]
    assert db["environment"]["POSTGRES_DB"] == "editorial_control"
    assert db["environment"]["POSTGRES_USER"] == "profile_control"
    secret_mount = "/run/secrets/" + db["secrets"][0]
    assert db["environment"]["POSTGRES_PASSWORD_FILE"] == secret_mount
    assert "ports" not in db
    assert initializer["depends_on"]["profile-control-postgres"]["condition"] == "service_healthy"
    assert compose["networks"]["control"]["internal"] is True
    assert "control_data" in compose["volumes"]
    assert "profile_control_admin_dsn" in compose["secrets"]
    assert "profile_control_dsn" not in compose["secrets"]
    assert "profile_control_admin_dsn" in initializer["secrets"]
    assert "profile-control-role-init" not in compose["services"]
    assert "profile_control_api_dsn" not in compose["secrets"]


def test_role_provision_compose_is_separate_scoped_and_opt_in():
    image = "sha256:" + "e" * 64
    rendered = render_role_provision_compose("news-template", image)
    compose = yaml.safe_load(rendered)
    service = compose["services"]["profile-control-role-init"]
    assert service["image"] == image
    assert service["profiles"] == ["provision"]
    assert service["command"] == ["profile-control-role-init", "--instance-id", "news-template"]
    assert service["depends_on"]["profile-control-init"]["condition"] == "service_completed_successfully"
    assert set(service["secrets"]) == {
        "profile_control_admin_dsn", "profile_control_api_dsn", "profile_control_poll_worker_dsn",
        "profile_control_metrics_dsn", "profile_control_poll_admission_issuer_dsn",
    }
    assert "news-template/profile_control_dsn" in compose["secrets"]["profile_control_api_dsn"]["file"]
    assert "news-template/poll_worker_control_dsn" in compose["secrets"]["profile_control_poll_worker_dsn"]["file"]
    assert "news-template/metrics_control_dsn" in compose["secrets"]["profile_control_metrics_dsn"]["file"]


def test_owner_credentials_are_loaded_from_files_without_disclosing_values(tmp_path):
    environment = {}
    cases = {
        "EDITORIAL_INTERNAL_KEY": ("k" * 40, "EDITORIAL_INTERNAL_KEY_FILE"),
        "EDITORIAL_OWNER_USER_ID": ("owner-1", "EDITORIAL_OWNER_USER_ID_FILE"),
        "EDITORIAL_OWNER_ORGANIZATION_ID": ("org-1", "EDITORIAL_OWNER_ORGANIZATION_ID_FILE"),
    }
    for value, path_key in cases.values():
        secret = tmp_path / path_key
        secret.write_text(value, encoding="utf-8")
        environment[path_key] = str(secret)
    load_owner_credentials(environment)
    assert {name: environment[name] for name in cases} == {
        name: value for name, (value, _) in cases.items()
    }


def _add_secret_like_option(profile):
    profile["profile_options"]["api_" + "token"] = "synthetic-test-value"


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(state="active"),
    lambda p: p["approval"].update(mode="automatic"),
    lambda p: p["publication"].update(targets=[{"platform": "telegram", "target_id": "real-channel"}]),
    lambda p: p.update(sources=[{"url": "https://example.test"}]),
    lambda p: p["publication"].update(min_delivery_interval_seconds=59),
    lambda p: p["pipeline"].update(review_mode="bypass"),
    lambda p: p["media"].update(video_generation_enabled="yes"),
    lambda p: p["budgets"].update(max_repair_attempts=3),
    lambda p: p["freshness"].update(poll_concurrency=0),
    lambda p: p["freshness"].update(poll_concurrency=17),
    lambda p: p["freshness"].update(poll_concurrency=True),
    _add_secret_like_option,
    lambda p: p.update(timezone="Not/AZone"),
])
def test_unsafe_template_changes_are_rejected(mutate):
    profile = json.loads((ROOT / "examples" / "news.json").read_text(encoding="utf-8"))
    candidate = copy.deepcopy(profile)
    mutate(candidate)
    with pytest.raises(ValueError):
        validate_profile(candidate)

def test_legacy_47news_terms_profile_preserves_its_content_revision():
    from registry import canonical_config

    config = _configured_news("https://47news.ru/rss/")
    source = config["sources"][0]
    source["rights"].update(
        status="verified", evidence_hashes=["b" * 64], allowed_uses=["summary"],
        license_url="https://47news.ru/pages/14/", license_terms_sha256="b" * 64,
        license_terms_format="47news-terms-html-v1",
    )
    before = copy.deepcopy(config)
    expected = json.dumps(before, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
    raw, revision = canonical_config(config)
    assert raw == expected
    assert revision == "sha256:" + hashlib.sha256(expected).hexdigest()
    assert config == before

    for key, value in (("url", "https://47news.ru/rss"), ("kind", "html")):
        wrong_source = copy.deepcopy(before)
        wrong_source["sources"][0][key] = value
        if key == "kind":
            wrong_source["sources"][0]["collector"]["extraction_profile"] = "synthetic"
        with pytest.raises(ValueError, match="exact verified 47news source"):
            validate_profile(wrong_source)
    wrong_profile = {**before, "profile": "finance"}
    with pytest.raises(ValueError, match="exact verified 47news source"):
        validate_profile(wrong_profile)
    for field, value, message in (
        ("license_url", "https://47news.ru/pages/15/", "exact verified 47news source"),
        ("status", "unknown", "exact verified 47news source"),
        ("license_terms_format", "any-other-format", "enum"),
        ("unknown_rights_extension", True, "additionalProperties"),
        ("evidence_hashes", ["c" * 64], "included in immutable rights evidence"),
    ):
        changed = copy.deepcopy(before)
        changed["sources"][0]["rights"][field] = value
        with pytest.raises(ValueError, match=message):
            validate_profile(changed)
    del config["sources"][0]["rights"]["license_terms_sha256"]
    with pytest.raises(ValueError, match="configured together"):
        validate_profile(config)


@pytest.mark.parametrize("key, value", [
    ("license_url", "https://47.mchs.gov.ru/deyatelnost/press-centr/novosti"),
    ("allowed_uses", ["summary", "full_repost"]),
    ("allowed_uses", ["summary", "image"]),
    ("status", "unknown"),
])
def test_mchs_rejects_mismatched_region_and_extended_rights(key, value):
    page = "https://78.mchs.gov.ru/deyatelnost/press-centr/novosti"
    config = _configured_news(page + "/rss")
    rights = config["sources"][0]["rights"]
    rights.update(status="verified", evidence_hashes=["b" * 64], allowed_uses=["link", "summary"],
                  license_url=page, license_terms_sha256="b" * 64, license_terms_format="mchs-regional-cc-by-v1")
    validate_profile(config)
    rights[key] = value
    with pytest.raises(ValueError, match="exact verified regional MCHS"):
        validate_profile(config)


def test_volhov_terms_require_exact_origin_and_verified_rights():
    config = _configured_news("https://pro-volhov.ru/feed/")
    source = config["sources"][0]
    source["rights"].update(
        status="verified", evidence_hashes=["b" * 64], allowed_uses=["summary"],
        license_url="https://pro-volhov.ru/privacy-policy/", license_terms_sha256="b" * 64,
        license_terms_format="pro-volhov-terms-html-v1",
    )
    validate_profile(config)
    for key, value in (
        ("url", "https://pro-volhov.ru/feed/other"),
        ("license_url", "https://pro-volhov.ru/privacy-policy/?other"),
        ("status", "unknown"),
        ("license_terms_format", "47news-terms-html-v1"),
    ):
        changed = copy.deepcopy(config)
        item = changed["sources"][0]
        target = item if key == "url" else item["rights"]
        target[key] = value
        with pytest.raises(ValueError, match="exact verified"):
            validate_profile(changed)
