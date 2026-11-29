"""Generate dry-run namespace plans and isolated per-instance Compose manifests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys

from registry import api_role_name, metrics_role_name, poll_worker_role_name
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
) -> str:
    """Сформировать Compose-текст одного экземпляра и внешней БД управления.

    Проверяются digest обоих образов и уникальный профиль. Секреты описываются
    путями к файлам, но их содержимое не читается; функция не запускает Compose.
    """
    validate_platform_image(platform_image)
    validate_postgres_image(postgres_image)
    plan = build_plan(directory)
    matches = [row for row in plan["instances"] if row["instance_id"] == instance_id]
    if len(matches) != 1:
        raise ValueError("instance id must identify exactly one validated profile")
    row = matches[0]
    db_name = row["database"]["name"]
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
          create_host_path: true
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
      - ${{EDITORIAL_ROOT_DIR:?Set an instance-local 0.15.28 configuration directory}}:/srv/editorial:ro
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/state
        target: /srv/editorial/data/state
        bind:
          create_host_path: true
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/media
        target: /srv/editorial/data/media
        bind:
          create_host_path: true
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/logs
        target: /srv/editorial/data/logs
        bind:
          create_host_path: true
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/hourly-articles
        target: /srv/editorial/data/hourly-articles
        bind:
          create_host_path: true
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
      - ${{EDITORIAL_ROOT_DIR:?Set an instance-local 0.15.28 configuration directory}}:/srv/editorial:ro
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/state
        target: /srv/editorial/data/state
        bind:
          create_host_path: true
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/media
        target: /srv/editorial/data/media
        bind:
          create_host_path: true
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/logs
        target: /srv/editorial/data/logs
        bind:
          create_host_path: true
      - type: bind
        source: ${{EDITORIAL_INSTANCE_DATA_ROOT:?Set a persistent per-instance data root}}/{row["instance_id"]}/hourly-articles
        target: /srv/editorial/data/hourly-articles
        bind:
          create_host_path: true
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
    name: ${{EDITORIAL_CONTROL_NETWORK_NAME:?Start the separate profile control plane first}}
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


def render_control_plane_compose(platform_image: str, postgres_image: str) -> str:
    """Подставить неизменяемые digest образов в шаблон отдельного control plane."""
    validate_platform_image(platform_image)
    validate_postgres_image(postgres_image)
    template = (Path(__file__).parent / "compose.control-plane.yaml").read_text(encoding="utf-8")
    placeholder = "RENDER_REQUIRED_EDITORIAL_PLATFORM_IMAGE"
    if template.count(placeholder) != 2:
        raise ValueError("CONTROL_PLANE_IMAGE_TEMPLATE_INVALID")
    rendered = template.replace(placeholder, platform_image)
    postgres_placeholder = "RENDER_REQUIRED_EDITORIAL_POSTGRES_IMAGE"
    if rendered.count(postgres_placeholder) != 1:
        raise ValueError("CONTROL_PLANE_POSTGRES_IMAGE_TEMPLATE_INVALID")
    rendered = rendered.replace(postgres_placeholder, postgres_image)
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
      PROFILE_CONTROL_DATABASE_NAME: editorial_control
      PROFILE_CONTROL_DATABASE_HOST: profile-control-postgres
    secrets:
      - profile_control_admin_dsn
      - profile_control_api_dsn
      - profile_control_poll_worker_dsn
      - profile_control_metrics_dsn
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
'''


def render_compose_set(directory: Path, platform_image: str, postgres_image: str) -> dict[str, str]:
    """Сформировать словарь Compose-файлов для control plane и всех профилей.

    Все сервисы используют переданные digest; профили остаются приостановленными,
    файлы только рендерятся и не применяются.
    """
    validate_platform_image(platform_image)
    validate_postgres_image(postgres_image)
    plan = build_plan(directory)
    result = {"control-plane.yaml": render_control_plane_compose(platform_image, postgres_image)}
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
        "plan_version": 1,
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
