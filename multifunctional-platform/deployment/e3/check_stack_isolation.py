"""Check the synthetic E3 Compose stacks on VM113 without reading service environments."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import PurePosixPath

PROFILES = ("news", "recipes", "finance", "trend-media")
UI_SERVICES = ("postiz", "postiz-db", "redis", "temporal", "elasticsearch")
DATA = "/var/lib/postgresql/data"
SECRETS_DIR = "/run/secrets/"
# Whitelist the Docker inspect fields. Config.Env contains database credentials.
VIEW = """{"image":{{json .Image}},"running":{{json .State.Running}},
"networks":{{json .NetworkSettings.Networks}},"mounts":{{json .Mounts}},
"ports":{{json .NetworkSettings.Ports}},"port_bindings":{{json .HostConfig.PortBindings}},
"publish_all":{{json .HostConfig.PublishAllPorts}},
"project":{{json (index .Config.Labels "com.docker.compose.project")}},
"service":{{json (index .Config.Labels "com.docker.compose.service")}}}"""


def inspect(kind, name, template):
    output = subprocess.check_output(
        ["docker", "inspect", "--type", kind, "--format", template, name], text=True
    )
    return json.loads(output)


def validate_upload_volume(profile, ui_project, mounts, labels):
    expected_volume = f"{ui_project}-postiz-uploads"
    mount = mounts.get("/uploads")
    if (not mount or mount.get("Type") != "volume" or mount.get("Name") != expected_volume
            or mount.get("RW") is not True):
        raise ValueError(f"E3_UPLOADS_VOLUME_INVALID {profile}")
    if labels.get("org.maxpostiz.e3.instance") != f"e3-{profile}":
        raise ValueError(f"E3_UPLOADS_VOLUME_OWNER_INVALID {profile}")
    return expected_volume


def validate_no_published_ports(row, profile, service):
    ports = row["ports"] or {}
    bindings = row["port_bindings"] or {}
    if row["publish_all"] or any(ports.values()) or any(bindings.values()):
        raise ValueError(f"E3_PUBLISHED_PORT {profile} {service}")


def check(profiles, api_image, ui_image):
    if not profiles or len(set(profiles)) != len(profiles) or not set(profiles) <= set(PROFILES):
        raise ValueError("E3_PROFILE_SET_INVALID")
    for digest in (api_image, ui_image):
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError("E3_IMAGE_PIN_INVALID")
    owners = {}
    networks = set()
    uploads = []
    for profile in profiles:
        project = f"e3-{profile}"
        ui_project = f"e3ui-{profile}"
        private, bff, fixture = f"{project}_private", f"editorial-api-{project}", f"{ui_project}_fixture"
        services = [
            (project, "profile-api", {private, bff, "e3-profile-control"}),
            (project, "postgres", {private}),
            *((ui_project, service, {fixture, bff} if service == "postiz" else {fixture})
              for service in UI_SERVICES),
        ]
        keys = {}
        for stack, service, expected in services:
            row = inspect("container", f"{stack}-{service}-1", VIEW)
            if (not row["running"] or (row["project"], row["service"]) != (stack, service)
                    or set(row["networks"]) != expected):
                raise ValueError(f"E3_CONTAINER_ISOLATION_FAILED {profile} {service}")
            validate_no_published_ports(row, profile, service)
            pin = {"profile-api": api_image, "postiz": ui_image}.get(service)
            if pin and row["image"] != pin:
                raise ValueError(f"E3_IMAGE_MISMATCH {profile} {service}")
            networks.update(expected)
            mounts = {mount["Destination"]: mount for mount in row["mounts"]}
            if service == "postiz":
                expected_volume = f"{ui_project}-postiz-uploads"
                labels = inspect("volume", expected_volume, "{{json .Labels}}")
                uploads.append(validate_upload_volume(profile, ui_project, mounts, labels))
            if service in {"postgres", "postiz-db"} and (DATA not in mounts or not mounts[DATA]["RW"]):
                raise ValueError(f"E3_DATABASE_VOLUME_MISSING {profile} {service}")
            required_secrets = {
                "profile-api": {"profile_control_dsn", "editorial_database_url", "editorial_internal_key",
                                "editorial_owner_user_id", "editorial_owner_organization_id"},
                "postiz": {"editorial_internal_key"},
                "postgres": {"postgres_password"},
            }.get(service, set())
            if required_secrets != {dest.removeprefix(SECRETS_DIR) for dest in mounts if dest.startswith(SECRETS_DIR)}:
                raise ValueError(f"E3_SECRET_MOUNTS_INVALID {profile} {service}")
            if service in {"profile-api", "postiz"}:
                keys[service] = mounts[SECRETS_DIR + "editorial_internal_key"]["Source"]
            for dest, mount in mounts.items():
                if dest.startswith(SECRETS_DIR) and mount["RW"]:
                    raise ValueError(f"E3_WRITABLE_SECRET {profile} {service}")
                if mount["Type"] not in {"bind", "volume"}:
                    continue
                path = PurePosixPath(mount["Source"])
                for other, owner in owners.items():
                    if owner != profile and (path.is_relative_to(other) or other.is_relative_to(path)):
                        raise ValueError(f"E3_MOUNT_OVERLAP {profile} {owner} {service}")
                owners[path] = profile
        if keys["postiz"] != keys["profile-api"]:
            raise ValueError(f"E3_BFF_KEY_MOUNT_MISMATCH {profile}")
    for network in sorted(networks):
        if inspect("network", network, "{{json .Internal}}") is not True:
            raise ValueError("E3_EXTERNAL_NETWORK")
    return {"profiles": list(profiles), "services_checked": 7 * len(profiles),
            "private_networks": len(networks), "cross_profile_mount_overlap": False,
            "uploads_volumes": uploads,
            "api_image": api_image, "ui_image": ui_image}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, action="append")
    parser.add_argument("--api-image", required=True)
    parser.add_argument("--ui-image", required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.profile or PROFILES, args.api_image, args.ui_image)))
