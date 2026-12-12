"""Generate dry-run namespace plans and isolated per-instance Compose manifests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys

from registry import (api_role_name, metrics_role_name,
                      poll_admission_issuer_role_name, poll_worker_role_name)
from validate_profiles import validate_directory


VOLUME_ROLES = ("postgres", "postiz", "assets", "raw", "receipts", "browser", "weights")
_IMAGE_PIN = re.compile(
    r"(?:sha256:[a-f0-9]{64}|"
    r"[a-z0-9][a-z0-9.-]*(?::[0-9]+)?"
    r"(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*"
    r"(?::[A-Za-z0-9_][A-Za-z0-9._-]{0,127})?"
    r"@sha256:[a-f0-9]{64})"
)


def validate_platform_image(platform_image: str) -> None:
    """Проверить, что образ платформы задан неизменяемым digest или image ID."""
    if not isinstance(platform_image, str) or not _IMAGE_PIN.fullmatch(platform_image):
        raise ValueError("EDITORIAL_PLATFORM_IMAGE_MUST_BE_IMMUTABLE_DIGEST")


def validate_postgres_image(postgres_image: str) -> None:
    """Проверить отдельную неизменяемую привязку digest образа PostgreSQL."""
    if not isinstance(postgres_image, str) or not _IMAGE_PIN.fullmatch(postgres_image):
        raise ValueError("EDITORIAL_POSTGRES_IMAGE_MUST_BE_IMMUTABLE_DIGEST")


def _validate_control_network_name(control_network_name: str) -> None:
    if not isinstance(control_network_name, str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9_.-]{0,62}", control_network_name,
    ):
        raise ValueError("EDITORIAL_CONTROL_NETWORK_NAME_INVALID")


def build_plan(directory: Path) -> dict:
    """Построить хешированный план изолированных приостановленных экземпляров.

    Ресурсы не создаются, секреты не читаются. Возвращаемый план содержит
    детерминированные имена/namespace и revision; ошибка валидации профиля или
    коллизия имён вызывает ``ValueError``.
    """
    entries = validate_directory(directory)
    rows = []
    all_names = set()
    for entry in entries:
        instance_id = entry["instance_id"]
        if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", instance_id):
            raise ValueError("instance id cannot be used as an isolated Compose project name")
        names = {role: f"{instance_id}_{role}" for role in VOLUME_ROLES}
        network = f"{instance_id}_default"
        if set(names.values()) & all_names or network in all_names:
            raise ValueError("namespace collision across profile instances")
        all_names.update(names.values())
        all_names.add(network)
        config_path = directory / entry["file"]
        config = json.loads(config_path.read_text(encoding="utf-8"))
        canonical = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        config_sha256 = hashlib.sha256(canonical).hexdigest()
        rows.append({
            "instance_id": instance_id,
            "profile": entry["profile"],
            "config_revision": f"sha256:{config_sha256}",
            "compose_project": instance_id,
            "network": network,
            "volumes": names,
            "database": {
                "service": "postgres",
                "name": f"{instance_id.replace('-', '_')}_editorial",
                "volume": names["postgres"],
            },
            "state": "paused",
            "target_bindings": [],
            "secret_source": "external-secret-files",
        })
    if len({row["compose_project"] for row in rows}) != len(rows):
        raise ValueError("duplicate Compose project name")
    plan = {"plan_version": 1, "resources_created": False, "instances": rows}
    plan_bytes = json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    plan["plan_revision"] = f"sha256:{hashlib.sha256(plan_bytes).hexdigest()}"
    return plan


def render_instance_compose(
    directory: Path, instance_id: str, platform_image: str, postgres_image: str,
    *, control_network_name: str | None = None,
) -> str:
    """Сформировать Compose-текст одного экземпляра и внешней БД управления.

    Проверяются digest обоих образов и уникальный профиль. Секреты описываются
    путями к файлам, но их содержимое не читается; функция не запускает Compose.
    """
    validate_platform_image(platform_image)
    validate_postgres_image(postgres_image)
    if control_network_name is not None:
        _validate_control_network_name(control_network_name)
    plan = build_plan(directory)
    matches = [row for row in plan["instances"] if row["instance_id"] == instance_id]
    if len(matches) != 1:
        raise ValueError("instance id must identify exactly one validated profile")
    row = matches[0]
    db_name = row["database"]["name"]
    control_network = (
        control_network_name if control_network_name is not None
        else "${EDITORIAL_CONTROL_NETWORK_NAME:?Start the separate profile control plane first}"
    )
    # These paths resolve on the operator's host. Secret contents are never read or emitted.
    return f'''name: {row["compose_project"]}
services:
  postgres:
    logging: &bounded_logs
      driver: json-file
      options:
        max-size: "4m"
        max-file: "3"
    image: {postgres_image}
    environment:
      POSTGRES_DB: {db_name}
      POSTGRES_USER: editorial
      POSTGRES_PASSWORD_FILE: /run/secrets/postgres_password
    secrets:
      - postgres_password
    volumes:
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/postgres
        target: /var/lib/postgresql/data
        bind:
          create_host_path: false
    networks:
      - private
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U editorial -d {db_name}"]
      interval: 10s
      timeout: 3s
      retries: 5
    restart: unless-stopped
  editorial-db-init:
    logging: *bounded_logs
    image: {platform_image}
    pull_policy: never
    command: ["editorial-db-init"]
    environment:
      EDITORIAL_ROOT: /srv/editorial
      EDITORIAL_INSTANCE_ID: {row["instance_id"]}
      EDITORIAL_DATABASE_URL_FILE: /run/secrets/editorial_database_url
      EDITORIAL_DATABASE_NAME: {db_name}
    secrets:
      - editorial_database_url
    volumes:
      - type: bind
        source: ${{EDITORIAL_ROOT_DIR:?Set an instance-local 0.15.28 configuration directory}}
        target: /srv/editorial
        read_only: true
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/state
        target: /srv/editorial/data/state
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/media
        target: /srv/editorial/data/media
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/logs
        target: /srv/editorial/data/logs
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/hourly-articles
        target: /srv/editorial/data/hourly-articles
        bind:
          create_host_path: false
    networks:
      - private
    depends_on:
      postgres:
        condition: service_healthy
    restart: "no"
    read_only: true
    tmpfs:
      - /tmp:uid=10001,gid=10001,mode=1777,size=16m
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
  profile-api:
    logging: *bounded_logs
    image: {platform_image}
    pull_policy: never
    command: ["profile-api"]
    environment:
      EDITORIAL_ROOT: /srv/editorial
      EDITORIAL_INSTANCE_ID: {row["instance_id"]}
      EDITORIAL_DATABASE_URL_FILE: /run/secrets/editorial_database_url
      EDITORIAL_DATABASE_NAME: {db_name}
      PROFILE_CONTROL_DATABASE_URL_FILE: /run/secrets/profile_control_dsn
      PROFILE_CONTROL_DATABASE_NAME: editorial_control
      PROFILE_CONTROL_DATABASE_HOST: profile-control-postgres
      PROFILE_CONTROL_DATABASE_USER: {api_role_name(row["instance_id"])}
      EDITORIAL_INTERNAL_KEY_FILE: /run/secrets/editorial_internal_key
      EDITORIAL_OWNER_USER_ID_FILE: /run/secrets/editorial_owner_user_id
      EDITORIAL_OWNER_ORGANIZATION_ID_FILE: /run/secrets/editorial_owner_organization_id
      PROFILE_API_HOST: 0.0.0.0
      PROFILE_API_PORT: "18092"
    secrets:
      - profile_control_dsn
      - editorial_database_url
      - editorial_internal_key
      - editorial_owner_user_id
      - editorial_owner_organization_id
    volumes:
      - type: bind
        source: ${{EDITORIAL_ROOT_DIR:?Set an instance-local 0.15.28 configuration directory}}
        target: /srv/editorial
        read_only: true
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/state
        target: /srv/editorial/data/state
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/media
        target: /srv/editorial/data/media
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/logs
        target: /srv/editorial/data/logs
        bind:
          create_host_path: false
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/hourly-articles
        target: /srv/editorial/data/hourly-articles
        bind:
          create_host_path: false
    networks:
      - private
      - control
      - bff
    depends_on:
      editorial-db-init:
        condition: service_completed_successfully
    expose:
      - "18092"
    restart: unless-stopped
    read_only: true
    tmpfs:
      - /tmp:uid=10001,gid=10001,mode=1777,size=16m
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
networks:
  private:
    internal: true
  control:
    external: true
    name: {control_network}
  bff:
    name: editorial-api-{row["instance_id"]}
    internal: true
secrets:
  postgres_password:
    file: ${{EDITORIAL_POSTGRES_PASSWORD_FILE:?Set an ignored local password file}}
  profile_control_dsn:
    file: ${{EDITORIAL_INSTANCE_SECRET_ROOT:?Set a private per-instance secret root}}/{row["instance_id"]}/profile_control_dsn
  editorial_database_url:
    file: ${{EDITORIAL_DATABASE_URL_FILE:?Set an ignored local application database DSN file}}
  editorial_internal_key:
    file: ${{EDITORIAL_INTERNAL_KEY_FILE:?Set an ignored local owner key file}}
  editorial_owner_user_id:
    file: ${{EDITORIAL_OWNER_USER_ID_FILE:?Set an ignored local owner ID file}}
  editorial_owner_organization_id:
    file: ${{EDITORIAL_OWNER_ORGANIZATION_ID_FILE:?Set an ignored local organization ID file}}
'''


def render_control_plane_compose(
    platform_image: str, postgres_image: str, *, control_network_name: str | None = None,
) -> str:
    """Подставить неизменяемые digest образов в шаблон отдельного control plane."""
    validate_platform_image(platform_image)
    validate_postgres_image(postgres_image)
    if control_network_name is not None:
        _validate_control_network_name(control_network_name)
    template = (Path(__file__).parent / "compose.control-plane.yaml").read_text(encoding="utf-8")
    placeholder = "RENDER_REQUIRED_EDITORIAL_PLATFORM_IMAGE"
    if template.count(placeholder) != 2:
        raise ValueError("CONTROL_PLANE_IMAGE_TEMPLATE_INVALID")
    rendered = template.replace(placeholder, platform_image)
    postgres_placeholder = "RENDER_REQUIRED_EDITORIAL_POSTGRES_IMAGE"
    if rendered.count(postgres_placeholder) != 1:
        raise ValueError("CONTROL_PLANE_POSTGRES_IMAGE_TEMPLATE_INVALID")
    rendered = rendered.replace(postgres_placeholder, postgres_image)
    if control_network_name is not None:
        rendered = rendered.replace(
            "${EDITORIAL_CONTROL_NETWORK_NAME:?Set a stable private network name}",
            control_network_name,
        )
    if "EDITORIAL_PLATFORM_IMAGE" in rendered or "EDITORIAL_POSTGRES_IMAGE" in rendered:
        raise ValueError("CONTROL_PLANE_IMAGE_TEMPLATE_INVALID")
    return rendered


def render_role_provision_compose(instance_id: str, platform_image: str) -> str:
    """Сформировать opt-in Compose для выдачи DB-роли ровно одному экземпляру.

    Имя экземпляра проверяется до рендеринга; администраторский DSN задаётся
    внешним secret-файлом и не читается этой функцией.
    """
    validate_platform_image(platform_image)
    api_role_name(instance_id)  # validates the explicit instance identifier
    poll_worker_role_name(instance_id)
    metrics_role_name(instance_id)
    poll_admission_issuer_role_name(instance_id)
    return f'''services:
  profile-control-role-init:
    logging: &bounded_logs
      driver: json-file
      options:
        max-size: "4m"
        max-file: "3"
    image: {platform_image}
    pull_policy: never
    profiles: ["provision"]
    command: ["profile-control-role-init", "--instance-id", "{instance_id}"]
    environment:
      PROFILE_CONTROL_ADMIN_DATABASE_URL_FILE: /run/secrets/profile_control_admin_dsn
      PROFILE_CONTROL_API_DATABASE_URL_FILE: /run/secrets/profile_control_api_dsn
      PROFILE_CONTROL_POLL_WORKER_DATABASE_URL_FILE: /run/secrets/profile_control_poll_worker_dsn
      PROFILE_CONTROL_METRICS_DATABASE_URL_FILE: /run/secrets/profile_control_metrics_dsn
      PROFILE_CONTROL_POLL_ADMISSION_ISSUER_DATABASE_URL_FILE: /run/secrets/profile_control_poll_admission_issuer_dsn
      PROFILE_CONTROL_DATABASE_NAME: editorial_control
      PROFILE_CONTROL_DATABASE_HOST: profile-control-postgres
    secrets:
      - profile_control_admin_dsn
      - profile_control_api_dsn
      - profile_control_poll_worker_dsn
      - profile_control_metrics_dsn
      - profile_control_poll_admission_issuer_dsn
    networks:
      - control
    depends_on:
      profile-control-init:
        condition: service_completed_successfully
    restart: "no"
    read_only: true
    tmpfs:
      - /tmp:uid=10001,gid=10001,mode=1777,size=8m
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
secrets:
  profile_control_admin_dsn:
    file: ${{EDITORIAL_PROFILE_CONTROL_DSN_FILE:?Set the central administrator DSN file}}
  profile_control_api_dsn:
    file: ${{EDITORIAL_INSTANCE_SECRET_ROOT:?Set a private per-instance secret root}}/{instance_id}/profile_control_dsn
  profile_control_poll_worker_dsn:
    file: ${{EDITORIAL_INSTANCE_SECRET_ROOT:?Set a private per-instance secret root}}/{instance_id}/poll_worker_control_dsn
  profile_control_metrics_dsn:
    file: ${{EDITORIAL_INSTANCE_SECRET_ROOT:?Set a private per-instance secret root}}/{instance_id}/metrics_control_dsn
  profile_control_poll_admission_issuer_dsn:
    file: ${{EDITORIAL_INSTANCE_SECRET_ROOT:?Set a private per-instance secret root}}/{instance_id}/poll_admission_issuer_control_dsn
'''


def render_poll_admission_overlay_manifest() -> str:
    """Pin the supported NEWS poll-worker Compose overlay inputs and invocation."""
    profile_root = Path(__file__).parent
    repository_root = profile_root.parent.parent
    inputs = (
        "multifunctional-platform/profiles/compose.news-poll-worker.yaml",
        "multifunctional-platform/profiles/compose.news-poll-admission-issuer.yaml",
        "multifunctional-platform/profiles/compose.news-poll-https-relay.yaml",
        "multifunctional-platform/profiles/compose.news-poll-spb-relay.yaml",
    )
    lenobl_overlay = "multifunctional-platform/profiles/compose.news-poll-lenobl-relay.yaml"
    hashes = {
        relative: hashlib.sha256((profile_root / Path(relative).name).read_bytes()).hexdigest()
        for relative in (*inputs, lenobl_overlay)
    }
    dockerfiles = (
        "multifunctional-platform/profiles/Dockerfile.news-poll-worker",
        "multifunctional-platform/profiles/Dockerfile.news-poll-admission-issuer",
    )
    image_build_inputs: dict[str, str] = {}
    for dockerfile in dockerfiles:
        dockerfile_path = repository_root / dockerfile
        dockerfile_bytes = dockerfile_path.read_bytes()
        image_build_inputs[dockerfile] = hashlib.sha256(dockerfile_bytes).hexdigest()
        for line in dockerfile_bytes.decode("utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "COPY":
                for source in parts[1:-1]:
                    if source.startswith("multifunctional-platform/"):
                        source_path = repository_root / source
                        image_build_inputs[source] = hashlib.sha256(source_path.read_bytes()).hexdigest()
    compose_prefix = 'docker compose --project-name "${EDITORIAL_INSTANCE_ID:?Set the validated unique profile instance ID}" '
    compose_inputs = " ".join(f"-f {relative}" for relative in inputs)
    manifest = {
        "format": "news-poll-admission-compose-v6",
        "compose_inputs": hashes,
        "image_build_inputs": image_build_inputs,
        "runtime_mount_identity": {
            "required_proc_paths": ["/proc/self/fdinfo/<descriptor>", "/proc/self/mountinfo"],
            "findmnt_binary_required": False,
            "unavailable_proc_metadata_fails_closed": True,
        },
        "invocation_template_from_repository_root": f"{compose_prefix}{compose_inputs} up -d",
        "lenobl_relay": {
            "overlay": lenobl_overlay,
            "socket_directory_env": "EDITORIAL_LENOBL_HTTPS_SOCKET_DIR",
            "mount_target": "/run/news-lenobl-source",
            "invocation_template_from_repository_root": f"{compose_prefix}{compose_inputs} -f {lenobl_overlay} up -d",
        },
        "required_instance_environment": "EDITORIAL_INSTANCE_ID",
        "required_external_networks": [
            "EDITORIAL_INTERNAL_NETWORK",
            "EDITORIAL_CONTROL_NETWORK_NAME",
        ],
        "required_launch_lock_pins": {
            "cpu_limit_env": "EDITORIAL_POLL_CPU_LIMIT",
            "memory_limit_env": "EDITORIAL_POLL_MEMORY_LIMIT",
            "pids_limit_env": "EDITORIAL_POLL_PIDS_LIMIT",
            "max_concurrency_env": "EDITORIAL_POLL_MAX_CONCURRENCY",
            "constraints": [
                "all four values are mandatory and have no production defaults",
                "values must match the owner-reviewed launch lock exactly",
                "profile poll_concurrency must be no greater than max_concurrency",
            ],
        },
        "regional_relay_requirements": {
            "compose_overlays_in_order": [inputs[2], inputs[3]],
            "effective_config_path": "/run/news-source-policy.json",
            "policy_file_mount_target": "/run/news-source-policy.json",
            "policy_file_source_env": "EDITORIAL_SOURCE_HTTPS_RELAY_POLICY",
            "required_env_pins": [
                "EDITORIAL_SOURCE_HTTPS_RELAY_POLICY",
                "EDITORIAL_SOURCE_HTTPS_RELAY_POLICY_SHA256",
                "EDITORIAL_SOURCE_HTTPS_SOCKET_DIR",
                "EDITORIAL_SPB_HTTPS_SOCKET_DIR",
            ],
            "required_launch_lock_fields": [
                "exact_registered_url_set",
                "per-route_public_ipv4_destination",
                "policy_file_sha256",
                "socket_directory_paths",
            ],
            "hashes_and_paths_must_match_owner_reviewed_launch_lock": True,
            "policy_routes_must_bind_exact_registered_urls_to_pinned_socket_and_global_ipv4": True,
            "network_receipt_required_before_create": True,
        },
        "external_network_receipt": {
            "required_before_create": True,
            "must_bind_owner_lock_sha256_and_exact_network_id": True,
            "assertions": [
                "Docker network inspect reports internal=true",
                "driver and subnet match the owner-reviewed launch lock",
                "endpoint set is exact and contains only authorized profile services",
            ],
            "filename_alone_is_not_evidence": True,
        },
        "isolated_network_name_template": "poll-admission-${EDITORIAL_INSTANCE_ID}",
        "issuer_alias_template": "poll-issuer-${EDITORIAL_INSTANCE_ID}",
        "required_admission_network_pins": {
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
        },
        "warning": "The invocation is a shell template, not argv. Require the exact owner-reviewed launch lock and network receipt before create; the external network name alone proves neither internal isolation nor attachment identity.",
    }
    return json.dumps(manifest, sort_keys=True, indent=2) + "\n"


def render_compose_set(directory: Path, platform_image: str, postgres_image: str) -> dict[str, str]:
    """Сформировать словарь Compose-файлов для control plane и всех профилей.

    Compose для сервисов использует переданные digest; дополнительно создаётся
    хешированный deployment-дескриптор NEWS poll overlay. Файлы только
    рендерятся и не применяются.
    """
    validate_platform_image(platform_image)
    validate_postgres_image(postgres_image)
    plan = build_plan(directory)
    result = {
        "control-plane.yaml": render_control_plane_compose(platform_image, postgres_image),
        "compose-overlays/news-poll-admission.json": render_poll_admission_overlay_manifest(),
    }
    for row in plan["instances"]:
        result[f"{row['instance_id']}/compose.yaml"] = render_instance_compose(
            directory, row["instance_id"], platform_image, postgres_image,
        )
        result[f"{row['instance_id']}/provision-role.yaml"] = render_role_provision_compose(
            row["instance_id"], platform_image,
        )
    return result


def write_compose_set(
    directory: Path, platform_image: str, postgres_image: str, output_dir: Path,
) -> dict[str, str]:
    """Записать новый secret-free набор Compose и plan hash в пустой каталог.

    Симлинк, непустой каталог или уже существующий целевой файл отклоняются.
    Возвращает метаданные плана; содержимое секретных файлов не читается.
    """
    files = render_compose_set(directory, platform_image, postgres_image)
    if output_dir.is_symlink():
        raise ValueError("OUTPUT_DIRECTORY_SYMLINK")
    if output_dir.exists() and (not output_dir.is_dir() or any(output_dir.iterdir())):
        raise ValueError("OUTPUT_DIRECTORY_NOT_EMPTY")
    output_dir.mkdir(parents=True, exist_ok=True)
    digests = {}
    for relative, content in files.items():
        target = output_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.exists():
            raise ValueError("OUTPUT_FILE_ALREADY_EXISTS")
        target.write_text(content, encoding="utf-8", newline="\n")
        digests[relative] = hashlib.sha256(content.encode("utf-8")).hexdigest()
    plan = {
        "plan_version": 2,
        "platform_image": platform_image,
        "postgres_image": postgres_image,
        "profile_plan_revision": build_plan(directory)["plan_revision"],
        "compose_sha256": digests,
    }
    plan_path = output_dir / "plan.json"
    plan_path.write_text(json.dumps(plan, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return plan


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "examples"
    if len(sys.argv) == 6 and sys.argv[2] == "--render-set":
        result = write_compose_set(root, sys.argv[3], sys.argv[4], Path(sys.argv[5]))
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    elif len(sys.argv) > 2:
        if len(sys.argv) != 5:
            raise SystemExit("usage: instance_plan.py PROFILE_DIR INSTANCE_ID PLATFORM_IMAGE_DIGEST POSTGRES_IMAGE_DIGEST")
        print(render_instance_compose(root, sys.argv[2], sys.argv[3], sys.argv[4]), end="")
    else:
        print(json.dumps(build_plan(root), ensure_ascii=False, sort_keys=True))
