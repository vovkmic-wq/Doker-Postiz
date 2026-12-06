"""Read A22-N capacity on VM113's three independently mounted filesystems."""

import json
from pathlib import Path
import re
import subprocess

from guest_capacity import (
    _containerd_process_start_ticks,
    _docker_mount_identity,
    docker_storage_sample,
    read_sample,
    validate_docker_storage,
    validate_pressure,
)


NEWS_MOUNT = "/srv/max-postiz-e1"
CONTAINERD_ROOT = Path("/var/lib/containerd")
CONTAINERD_METADATA = CONTAINERD_ROOT / "io.containerd.metadata.v1.bolt/meta.db"
VM113_FILESYSTEMS = {
    NEWS_MOUNT: "53669360-37ee-4259-a109-287c190cb355",
    "/srv/editorial-containers": "42256e95-6f80-4e38-ba0d-1ff8afda01b9",
    "/": "1bfefdfb-34c9-46c7-854f-399d0a1dea04",
}


def journal_sample(value):
    """Convert the guest envelope to a capacity journal sample."""
    if not isinstance(value, dict) or set(value) != {
        "schema", "news", "docker", "containerd", "news_mount_uuid"
    } or value["schema"] != "linux-capacity-vm113-v1":
        raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_INVALID")
    news = value["news"]
    if not isinstance(news, dict) or value["news_mount_uuid"] != VM113_FILESYSTEMS[NEWS_MOUNT]:
        raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_INVALID")
    for role, mount, root in (
        ("docker", "/srv/editorial-containers", "/srv/editorial-containers/docker"),
        ("containerd", "/", "/var/lib/containerd"),
    ):
        row = value[role]
        if not isinstance(row, dict) or (row.get("mount_uuid"), row.get("mountpoint"), row.get("data_root")) != (
            VM113_FILESYSTEMS[mount], mount, root,
        ):
            raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_INVALID")
        validate_docker_storage({key: field for key, field in row.items() if key != "mount_uuid"})
    if len({news.get("device"), value["docker"]["device"], value["containerd"]["device"]}) != 3:
        raise ValueError("CAPACITY_WINDOW_VM113_STORAGE_INVALID")
    return {
        **news,
        "vm113_storage": {key: value[key] for key in ("docker", "containerd", "news_mount_uuid")},
    }


def _containerd_pid():
    raw = subprocess.check_output(
        ["/usr/bin/systemctl", "show", "--property=MainPID", "--value", "containerd"],
        text=True,
        timeout=5,
    ).strip()
    if not re.fullmatch(r"[1-9][0-9]{0,8}", raw):
        raise ValueError("CAPACITY_VM113_CONTAINERD_IDENTITY_UNPROVEN")
    return Path("/proc") / raw


def _containerd_metadata_identity(process):
    if (process / "exe").resolve(strict=True) != Path("/usr/bin/containerd"):
        raise ValueError("CAPACITY_VM113_CONTAINERD_IDENTITY_UNPROVEN")
    if CONTAINERD_METADATA.resolve(strict=True) != CONTAINERD_METADATA:
        raise ValueError("CAPACITY_VM113_CONTAINERD_IDENTITY_UNPROVEN")
    identities = []
    for fd in (process / "fd").iterdir():
        try:
            if fd.readlink() == CONTAINERD_METADATA and fd.samefile(CONTAINERD_METADATA):
                identities.append(fd.stat())
        except FileNotFoundError:
            continue
    if not identities or len({(row.st_dev, row.st_ino) for row in identities}) != 1:
        raise ValueError("CAPACITY_VM113_CONTAINERD_IDENTITY_UNPROVEN")
    return _containerd_process_start_ticks(process), identities[0].st_dev, identities[0].st_ino


def _read_containerd():
    process = _containerd_pid()
    identity = _containerd_metadata_identity(process)
    sample = docker_storage_sample(root_path=CONTAINERD_ROOT)
    if _containerd_pid() != process or _containerd_metadata_identity(process) != identity:
        raise ValueError("CAPACITY_VM113_CONTAINERD_IDENTITY_UNPROVEN")
    return sample


def read_vm113_sample():
    """Report each filesystem once, with its current device and pinned UUID."""
    expected = {path: (path, uuid) for path, uuid in VM113_FILESYSTEMS.items()}
    if {path: _docker_mount_identity(path) for path in expected} != expected:
        raise ValueError("CAPACITY_VM113_FILESYSTEM_IDENTITY_MISMATCH")
    news = read_sample(NEWS_MOUNT)
    docker = docker_storage_sample()
    containerd = _read_containerd()
    if (
        docker["mountpoint"] != "/srv/editorial-containers"
        or docker["data_root"] != "/srv/editorial-containers/docker"
        or containerd["mountpoint"] != "/"
        or containerd["data_root"] != "/var/lib/containerd"
        or len({news["device"], docker["device"], containerd["device"]}) != 3
    ):
        raise ValueError("CAPACITY_VM113_STORAGE_LAYOUT_MISMATCH")
    if {path: _docker_mount_identity(path) for path in expected} != expected:
        raise ValueError("CAPACITY_VM113_FILESYSTEM_IDENTITY_MISMATCH")
    return {
        "schema": "linux-capacity-vm113-v1",
        "news": {**news, "pressure": validate_pressure(news.get("pressure"))},
        "docker": {**docker, "mount_uuid": VM113_FILESYSTEMS[docker["mountpoint"]]},
        "containerd": {**containerd, "mount_uuid": VM113_FILESYSTEMS[containerd["mountpoint"]]},
        "news_mount_uuid": VM113_FILESYSTEMS[NEWS_MOUNT],
    }


if __name__ == "__main__":
    print(json.dumps(read_vm113_sample(), allow_nan=False))
