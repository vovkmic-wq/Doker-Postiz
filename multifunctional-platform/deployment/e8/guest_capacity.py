"""Read host-level resource counters on Linux for an external capacity observer."""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import time


_PRESSURE_SERIES = {
    "cpu": ("some",),
    "memory": ("some", "full"),
    "io": ("some", "full"),
}

# Keep these A22-N-only pins aligned with a22n_external_observer.py. Legacy D12
# samples do not inspect Docker placement or depend on these values.
A22N_MOUNT = "/srv/max-postiz-e1"
A22N_MOUNT_UUID = "7d98e85c-89b0-427d-a602-e6918991106c"
STABLE_GUEST_ERROR_CODES = frozenset({
    "CAPACITY_A22N_CONTAINERD_MOUNT_MISMATCH", "CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_INVALID",
    "CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_UNAVAILABLE", "CAPACITY_A22N_DOCKER_MOUNT_MISMATCH",
    "CAPACITY_A22N_DOCKER_MOUNT_UUID_MISMATCH", "CAPACITY_A22N_MOUNT_PIN_INVALID",
    "CAPACITY_CGROUP_V2_REQUIRED", "CAPACITY_CONTAINER_CGROUP_MISMATCH",
    "CAPACITY_CONTAINER_ID_INVALID", "CAPACITY_CONTAINER_SAMPLE_CHANGED",
    "CAPACITY_CONTAINER_MEMORY_MAX_INVALID", "CAPACITY_CONTAINER_SWAP_CURRENT_INVALID",
    "CAPACITY_CONTAINERD_CONFIG_INVALID", "CAPACITY_CONTAINERD_CONFIG_UNAVAILABLE",
    "CAPACITY_CONTAINERD_CONFIG_UNPINNED", "CAPACITY_CONTAINERD_PROCESS_ARGS_UNSUPPORTED",
    "CAPACITY_CONTAINERD_PROCESS_CHANGED", "CAPACITY_CONTAINERD_PROCESS_INVALID",
    "CAPACITY_CONTAINERD_ROOT_INVALID", "CAPACITY_CONTAINERD_UNAVAILABLE",
    "CAPACITY_DATA_VOLUME_NOT_MOUNTED", "CAPACITY_DOCKER_ROOT_CHANGED",
    "CAPACITY_DOCKER_ROOT_INVALID", "CAPACITY_DOCKER_ROOT_MOUNT_MISMATCH",
    "CAPACITY_DOCKER_ROOT_MOUNT_UNAVAILABLE", "CAPACITY_DOCKER_ROOT_UNAVAILABLE",
    "CAPACITY_PSI_INVALID",
})


def validate_pressure(value):
    """Return normalized complete Linux PSI data or raise a stable error."""
    if not isinstance(value, dict) or value.get("schema") != "linux-psi-v1":
        raise ValueError("CAPACITY_PSI_INVALID")
    normalized = {"schema": "linux-psi-v1"}
    try:
        for resource, series_names in _PRESSURE_SERIES.items():
            resource_data = value[resource]
            if not isinstance(resource_data, dict) or set(resource_data) != set(series_names):
                raise ValueError
            normalized[resource] = {}
            for series in series_names:
                fields = resource_data[series]
                if not isinstance(fields, dict) or set(fields) != {"avg10", "avg60", "avg300", "total_us"}:
                    raise ValueError
                averages = {}
                for key in ("avg10", "avg60", "avg300"):
                    number = fields[key]
                    if type(number) not in (int, float) or not math.isfinite(number) or not 0 <= number <= 100:
                        raise ValueError
                    averages[key] = float(number)
                total = fields["total_us"]
                if type(total) is not int or total < 0:
                    raise ValueError
                normalized[resource][series] = {**averages, "total_us": total}
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("CAPACITY_PSI_INVALID") from exc
    if set(value) != {"schema", *_PRESSURE_SERIES}:
        raise ValueError("CAPACITY_PSI_INVALID")
    return normalized


def read_pressure(proc=Path("/proc/pressure")):
    """Read all PSI series with avg10/60/300 percentages and monotonic totals."""
    pressure = {"schema": "linux-psi-v1"}
    for resource, series_names in _PRESSURE_SERIES.items():
        lines = (Path(proc) / resource).read_text(encoding="ascii").splitlines()
        parsed = {}
        for line in lines:
            parts = line.split()
            # Linux may expose a system-wide CPU full line, always zero.
            if resource == "cpu" and parts == ["full", "avg10=0.00", "avg60=0.00", "avg300=0.00", "total=0"]:
                continue
            if not parts or parts[0] not in series_names or parts[0] in parsed:
                raise ValueError("CAPACITY_PSI_INVALID")
            fields = {}
            for item in parts[1:]:
                pieces = item.split("=")
                if len(pieces) != 2 or not pieces[0] or not pieces[1] or pieces[0] in fields:
                    raise ValueError("CAPACITY_PSI_INVALID")
                fields[pieces[0]] = pieces[1]
            if set(fields) != {"avg10", "avg60", "avg300", "total"}:
                raise ValueError("CAPACITY_PSI_INVALID")
            try:
                parsed[parts[0]] = {
                    "avg10": float(fields["avg10"]), "avg60": float(fields["avg60"]),
                    "avg300": float(fields["avg300"]), "total_us": int(fields["total"]),
                }
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("CAPACITY_PSI_INVALID") from exc
        pressure[resource] = parsed
    return validate_pressure(pressure)


def optional_pressure():
    """Return PSI when the kernel exposes it; legacy D12 samples may omit it."""
    try:
        return read_pressure()
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def add_optional_pressure(sample):
    """Attach PSI when valid/available without discarding legacy counters."""
    pressure = optional_pressure()
    if pressure is not None:
        sample["pressure"] = pressure
    return sample


def read_sample(volume):
    volume = Path(volume)
    if not os.path.ismount(volume):
        raise ValueError("CAPACITY_DATA_VOLUME_NOT_MOUNTED")
    meminfo = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    vmstat = dict(line.split() for line in Path("/proc/vmstat").read_text().splitlines())
    device = volume.stat().st_dev
    device_id = f"{os.major(device)}:{os.minor(device)}"
    fields = Path("/sys/dev/block", device_id, "stat").read_text().split()
    fs = os.statvfs(volume)
    # guest and guest_nice are already included in user and nice on Linux.
    cpu = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    total_ticks = sum(cpu)
    idle_ticks = cpu[3] + cpu[4]
    page_bytes = os.sysconf("SC_PAGE_SIZE")
    return add_optional_pressure({
        "schema": "linux-capacity-v1",
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "uptime_seconds": time.clock_gettime(time.CLOCK_BOOTTIME),
        "device": device_id,
        "memory_available_bytes": int(meminfo["MemAvailable"].split()[0]) * 1024,
        "memory_total_bytes": int(meminfo["MemTotal"].split()[0]) * 1024,
        "swap_total_bytes": int(meminfo["SwapTotal"].split()[0]) * 1024,
        "swap_free_bytes": int(meminfo["SwapFree"].split()[0]) * 1024,
        "swap_in_bytes": int(vmstat["pswpin"]) * page_bytes,
        "swap_out_bytes": int(vmstat["pswpout"]) * page_bytes,
        "oom_kills": int(vmstat["oom_kill"]),
        "cpu_total_ticks": total_ticks,
        "cpu_idle_ticks": idle_ticks,
        # Linux block statistics count 512-byte sectors, including on 4 KiB media.
        "volume_read_bytes": int(fields[2]) * 512,
        "volume_written_bytes": int(fields[6]) * 512,
        "volume_available_bytes": fs.f_bavail * fs.f_frsize,
        "volume_available_inodes": fs.f_favail,
    })


def docker_storage_sample(
    *,
    docker_info=subprocess.run,
    root_path: Path | None = None,
    open_directory=None,
    fstat_fd=None,
    statvfs_path=None,
    close_fd=None,
):
    """Measure free bytes/inodes on the local Docker daemon's actual data-root filesystem."""
    if root_path is None:
        try:
            result = docker_info(
                ["docker", "--host", "unix:///var/run/docker.sock", "info", "--format", "{{.DockerRootDir}}"],
                capture_output=True,
                env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"},
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("CAPACITY_DOCKER_ROOT_UNAVAILABLE") from exc
        if result.returncode != 0 or len(result.stdout) > 4096:
            raise ValueError("CAPACITY_DOCKER_ROOT_UNAVAILABLE")
        try:
            lines = result.stdout.decode("utf-8", errors="strict").splitlines()
        except UnicodeDecodeError as exc:
            raise ValueError("CAPACITY_DOCKER_ROOT_INVALID") from exc
        if len(lines) != 1:
            raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
        root_path = Path(lines[0])

    if not isinstance(root_path, Path) or not root_path.is_absolute() or root_path.is_symlink():
        raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
    open_directory = os.open if open_directory is None else open_directory
    fstat_fd = os.fstat if fstat_fd is None else fstat_fd
    statvfs_path = getattr(os, "statvfs", None) if statvfs_path is None else statvfs_path
    close_fd = os.close if close_fd is None else close_fd
    if statvfs_path is None:
        raise ValueError("CAPACITY_DOCKER_ROOT_UNAVAILABLE")
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = None
    try:
        resolved = root_path.resolve(strict=True)
        if resolved != root_path or not resolved.is_dir():
            raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
        descriptor = open_directory(resolved, flags)
        root_stat = fstat_fd(descriptor)
        named_stat = resolved.stat()
        if (root_stat.st_dev, root_stat.st_ino) != (named_stat.st_dev, named_stat.st_ino):
            raise ValueError("CAPACITY_DOCKER_ROOT_CHANGED")
        current = resolved
        while current != current.parent and not os.path.ismount(current):
            current = current.parent
        if not os.path.ismount(current):
            raise ValueError("CAPACITY_DOCKER_ROOT_MOUNT_UNAVAILABLE")
        mount_stat = current.stat()
        if root_stat.st_dev != mount_stat.st_dev:
            raise ValueError("CAPACITY_DOCKER_ROOT_MOUNT_MISMATCH")
        fs = statvfs_path(f"/proc/self/fd/{descriptor}")
        root_after = fstat_fd(descriptor)
        named_after = resolved.stat()
        if ((root_after.st_dev, root_after.st_ino) != (root_stat.st_dev, root_stat.st_ino)
                or (named_after.st_dev, named_after.st_ino) != (root_stat.st_dev, root_stat.st_ino)):
            raise ValueError("CAPACITY_DOCKER_ROOT_CHANGED")
    except ValueError:
        raise
    except OSError as exc:
        raise ValueError("CAPACITY_DOCKER_ROOT_UNAVAILABLE") from exc
    finally:
        if descriptor is not None:
            try:
                close_fd(descriptor)
            except OSError:
                pass

    device = root_stat.st_dev
    result = {
        "data_root": resolved.as_posix(),
        "mountpoint": current.as_posix(),
        "device": f"{os.major(device)}:{os.minor(device)}",
        "available_bytes": fs.f_bavail * fs.f_frsize,
        "available_inodes": fs.f_favail,
    }
    return validate_docker_storage(result)


def containerd_storage_sample(*, command_run=None, proc_root=Path("/proc"), which=shutil.which):
    """Resolve the active systemd containerd root and measure its filesystem."""
    command_run = subprocess.run if command_run is None else command_run
    try:
        active = command_run(
            ["systemctl", "is-active", "containerd"], capture_output=True,
            env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"},
            timeout=5, check=False,
        )
        pid_result = command_run(
            ["systemctl", "show", "--property=MainPID", "--value", "containerd"],
            capture_output=True,
            env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"},
            timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("CAPACITY_CONTAINERD_UNAVAILABLE") from exc
    if active.returncode != 0 or active.stdout.strip() != b"active" or pid_result.returncode != 0:
        raise ValueError("CAPACITY_CONTAINERD_UNAVAILABLE")
    try:
        pid_text = pid_result.stdout.decode("ascii", errors="strict").strip()
        if not re.fullmatch(r"[1-9][0-9]{0,8}", pid_text):
            raise ValueError
        pid = int(pid_text)
        process_dir = Path(proc_root) / str(pid)
        executable = Path(os.readlink(process_dir / "exe")).resolve(strict=True)
        process_start_ticks = _containerd_process_start_ticks(process_dir)
        cmdline = (process_dir / "cmdline").read_bytes()
        argv = [item.decode("utf-8", errors="strict") for item in cmdline.rstrip(b"\0").split(b"\0")]
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("CAPACITY_CONTAINERD_PROCESS_INVALID") from exc
    binary = which("containerd")
    if not binary or Path(binary).resolve(strict=True) != executable or not argv or Path(argv[0]).resolve() != executable:
        raise ValueError("CAPACITY_CONTAINERD_PROCESS_INVALID")
    root_override = _containerd_root_argument(argv, executable)
    if root_override is None:
        config_path = Path("/etc/containerd/config.toml")
        include_dir = Path("/etc/containerd/conf.d")
        try:
            config_present = config_path.exists()
            config_parent_state = _containerd_directory_state(config_path.parent)
            include_state = _containerd_include_state(include_dir)
        except OSError as exc:
            raise ValueError("CAPACITY_CONTAINERD_CONFIG_UNAVAILABLE") from exc
        if config_present or include_state["files"]:
            # A disk config may have changed after the running daemon loaded it.
            # Only the compiled defaults are trustworthy without a runtime pin.
            raise ValueError("CAPACITY_CONTAINERD_CONFIG_UNPINNED")
        try:
            dumped = command_run(
                [str(executable), "config", "dump"], capture_output=True,
                env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"},
                timeout=5, check=False,
            )
            if dumped.returncode != 0 or len(dumped.stdout) > 65_536:
                raise ValueError("CAPACITY_CONTAINERD_CONFIG_INVALID")
            root_override = _containerd_config_root(dumped.stdout.decode("utf-8", errors="strict"))
        except ValueError:
            raise
        except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError) as exc:
            raise ValueError("CAPACITY_CONTAINERD_CONFIG_INVALID") from exc
        try:
            if (config_path.exists()
                    or _containerd_directory_state(config_path.parent) != config_parent_state
                    or _containerd_include_state(include_dir) != include_state):
                raise ValueError("CAPACITY_CONTAINERD_CONFIG_UNPINNED")
        except OSError as exc:
            raise ValueError("CAPACITY_CONTAINERD_CONFIG_UNAVAILABLE") from exc
    if (not isinstance(root_override, str) or not root_override.startswith("/")
            or str(PurePosixPath(root_override)) != root_override):
        raise ValueError("CAPACITY_CONTAINERD_ROOT_INVALID")
    _assert_containerd_process_unchanged(
        command_run=command_run, proc_root=proc_root, pid=pid,
        cmdline=cmdline, executable=executable, process_start_ticks=process_start_ticks,
    )
    storage = docker_storage_sample(root_path=Path(root_override))
    _assert_containerd_process_unchanged(
        command_run=command_run, proc_root=proc_root, pid=pid,
        cmdline=cmdline, executable=executable, process_start_ticks=process_start_ticks,
    )
    return storage


def _containerd_process_start_ticks(process_dir):
    """Return Linux /proc starttime ticks for one process identity."""
    try:
        raw = (process_dir / "stat").read_text(encoding="ascii")
        closing = raw.rfind(")")
        fields = raw[closing + 2:].split()
        if closing < 0 or len(fields) < 20:
            raise ValueError
        ticks = int(fields[19])
        if ticks <= 0:
            raise ValueError
        return ticks
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("CAPACITY_CONTAINERD_PROCESS_INVALID") from exc


def _assert_containerd_process_unchanged(
    *, command_run, proc_root, pid, cmdline, executable, process_start_ticks,
):
    """Require the same active systemd daemon before and after capacity sampling."""
    env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"}
    try:
        active = command_run(
            ["systemctl", "is-active", "containerd"], capture_output=True,
            env=env, timeout=5, check=False,
        )
        pid_after = command_run(
            ["systemctl", "show", "--property=MainPID", "--value", "containerd"],
            capture_output=True, env=env, timeout=5, check=False,
        )
        process_dir = Path(proc_root) / str(pid)
        argv_after = (process_dir / "cmdline").read_bytes()
        executable_after = Path(os.readlink(process_dir / "exe")).resolve(strict=True)
        start_ticks_after = _containerd_process_start_ticks(process_dir)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise ValueError("CAPACITY_CONTAINERD_PROCESS_CHANGED") from exc
    if (active.returncode != 0 or active.stdout.strip() != b"active"
            or pid_after.returncode != 0 or pid_after.stdout.strip() != str(pid).encode("ascii")
            or argv_after != cmdline or executable_after != executable
            or start_ticks_after != process_start_ticks):
        raise ValueError("CAPACITY_CONTAINERD_PROCESS_CHANGED")


def _containerd_root_argument(argv, executable):
    """Return a supported live --root override, or None for default config."""
    if not isinstance(argv, list) or not argv or Path(argv[0]).resolve() != executable:
        raise ValueError("CAPACITY_CONTAINERD_PROCESS_INVALID")
    if len(argv) == 1:
        return None
    if len(argv) == 3 and argv[1] == "--root":
        return argv[2]
    if len(argv) == 2 and argv[1].startswith("--root="):
        return argv[1].partition("=")[2]
    raise ValueError("CAPACITY_CONTAINERD_PROCESS_ARGS_UNSUPPORTED")


def _containerd_include_state(directory):
    """Return a stable bounded identity for the supported default import directory."""
    if not directory.exists():
        return {"exists": False, "files": (), "stat": None}
    info = _containerd_directory_state(directory)
    files = sorted(path.name for path in directory.glob("*.toml"))
    if len(files) > 256 or any(Path(name).name != name for name in files):
        raise ValueError("CAPACITY_CONTAINERD_CONFIG_UNPINNED")
    return {
        "exists": True,
        "files": tuple(files),
        "stat": info,
    }


def _containerd_directory_state(directory):
    """Return a no-symlink directory identity used for config-race checks."""
    if not directory.exists():
        return None
    info = directory.stat()
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("CAPACITY_CONTAINERD_CONFIG_UNPINNED")
    return (info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns, info.st_ctime_ns)


def _containerd_config_root(raw):
    """Parse the effective containerd dump and require one canonical root path."""
    import tomllib

    try:
        value = tomllib.loads(raw).get("root")
    except (TypeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError("CAPACITY_CONTAINERD_CONFIG_INVALID") from exc
    if (not isinstance(value, str) or not value.startswith("/")
            or str(PurePosixPath(value)) != value):
        raise ValueError("CAPACITY_CONTAINERD_ROOT_INVALID")
    return value


def validate_docker_storage(value):
    """Validate the bounded identity and free-space counters for Docker storage."""
    if not isinstance(value, dict) or set(value) != {
        "data_root", "mountpoint", "device", "available_bytes", "available_inodes"
    }:
        raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
    data_root, mountpoint, device = value["data_root"], value["mountpoint"], value["device"]
    if (not isinstance(data_root, str) or not isinstance(mountpoint, str)
            or not data_root.startswith("/") or not mountpoint.startswith("/")
            or str(PurePosixPath(data_root)) != data_root
            or str(PurePosixPath(mountpoint)) != mountpoint
            or ".." in PurePosixPath(data_root).parts or ".." in PurePosixPath(mountpoint).parts
            or not (data_root == mountpoint or data_root.startswith(mountpoint.rstrip("/") + "/"))
            or not isinstance(device, str) or not re.fullmatch(r"[0-9]+:[0-9]+", device)
            or type(value["available_bytes"]) is not int or value["available_bytes"] < 0
            or type(value["available_inodes"]) is not int or value["available_inodes"] < 0):
        raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
    return dict(value)


def validate_a22n_container_storage(value):
    """Require Docker and containerd roots to share the same measured filesystem."""
    if not isinstance(value, dict) or set(value) != {
        "data_root", "mountpoint", "device", "available_bytes", "available_inodes", "containerd"
    }:
        raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
    containerd = value["containerd"]
    if not isinstance(containerd, dict) or set(containerd) != {"data_root", "mountpoint", "device"}:
        raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
    generic = {key: value[key] for key in (
        "data_root", "mountpoint", "device", "available_bytes", "available_inodes"
    )}
    validate_docker_storage(generic)
    containerd_root, containerd_mount, containerd_device = (
        containerd.get("data_root"), containerd.get("mountpoint"), containerd.get("device")
    )
    if (not isinstance(containerd_root, str) or not isinstance(containerd_mount, str)
            or not containerd_root.startswith("/") or not containerd_mount.startswith("/")
            or str(PurePosixPath(containerd_root)) != containerd_root
            or str(PurePosixPath(containerd_mount)) != containerd_mount
            or ".." in PurePosixPath(containerd_root).parts
            or ".." in PurePosixPath(containerd_mount).parts
            or not (containerd_root == containerd_mount
                    or containerd_root.startswith(containerd_mount.rstrip("/") + "/"))
            or containerd_mount != value["mountpoint"] or containerd_device != value["device"]):
        raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
    return dict(value)


def _docker_mount_identity(mountpoint, *, timeout=5):
    """Read exact target and UUID for one fixed mount using findmnt."""
    if type(timeout) not in (int, float) or timeout <= 0:
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_TIMEOUT_INVALID")
    try:
        result = subprocess.run(
            ["findmnt", "--noheadings", "--raw", "--output", "TARGET,UUID", "--target", mountpoint],
            capture_output=True,
            env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"},
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_UNAVAILABLE") from exc
    if result.returncode != 0 or len(result.stdout) > 1024:
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_UNAVAILABLE")
    try:
        lines = result.stdout.decode("utf-8", errors="strict").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_INVALID") from exc
    if len(lines) != 1:
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_INVALID")
    fields = lines[0].split()
    if (len(fields) != 2 or not fields[0].startswith("/")
            or str(PurePosixPath(fields[0])) != fields[0]
            or ".." in PurePosixPath(fields[0]).parts
            or not re.fullmatch(r"[0-9a-fA-F-]{36}", fields[1])):
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_IDENTITY_INVALID")
    return fields[0], fields[1]


def read_a22n_sample(volume, *, expected_mount=A22N_MOUNT, expected_uuid=A22N_MOUNT_UUID):
    """Add only Docker-root storage proven on the exact pinned A22-N volume."""
    volume = Path(volume)
    if (expected_mount != A22N_MOUNT or expected_uuid != A22N_MOUNT_UUID
            or volume.as_posix() != A22N_MOUNT):
        raise ValueError("CAPACITY_A22N_MOUNT_PIN_INVALID")
    sample = read_sample(volume)
    storage = docker_storage_sample()
    containerd = containerd_storage_sample()
    if (storage["mountpoint"] != expected_mount or storage["device"] != sample["device"]):
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_MISMATCH")
    if (containerd["mountpoint"] != expected_mount
            or containerd["device"] != sample["device"]):
        raise ValueError("CAPACITY_A22N_CONTAINERD_MOUNT_MISMATCH")
    target, actual_uuid = _docker_mount_identity(storage["mountpoint"])
    if target != expected_mount:
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_MISMATCH")
    if actual_uuid != expected_uuid:
        raise ValueError("CAPACITY_A22N_DOCKER_MOUNT_UUID_MISMATCH")
    storage["containerd"] = {
        "data_root": containerd["data_root"],
        "mountpoint": containerd["mountpoint"],
        "device": containerd["device"],
    }
    sample["docker_storage"] = validate_a22n_container_storage(storage)
    return sample


def container_memory(cid, pid, *, proc=Path("/proc"), cgroups=Path("/sys/fs/cgroup")):
    """Read cgroup v2 counters and summed process RSS for one exact Docker container."""
    if not re.fullmatch("[0-9a-f]{64}", cid) or not isinstance(pid, int) or pid <= 0:
        raise ValueError("CAPACITY_CONTAINER_ID_INVALID")
    lines = (proc / str(pid) / "cgroup").read_text().splitlines()
    paths = [line[3:] for line in lines if line.startswith("0::/")]
    if len(paths) != 1:
        raise ValueError("CAPACITY_CGROUP_V2_REQUIRED")
    path = Path(paths[0])
    if ".." in path.parts or path.name not in {cid, "docker-" + cid + ".scope"}:
        raise ValueError("CAPACITY_CONTAINER_CGROUP_MISMATCH")
    directory = cgroups / path.relative_to("/")
    stats = dict(line.split() for line in (directory / "memory.stat").read_text().splitlines())
    events = dict(line.split() for line in (directory / "memory.events").read_text().splitlines())
    rss_kib = counted = 0
    for member in (directory / "cgroup.procs").read_text().splitlines():
        try:
            status = (proc / member / "status").read_text()
            if (proc / member / "cgroup").read_text().splitlines() != lines:
                continue
        except FileNotFoundError:
            continue  # A child may exit while the main process is still serving.
        match = re.search(r"^VmRSS:\s+(\d+) kB$", status, re.MULTILINE)
        if match:
            rss_kib += int(match.group(1))
            counted += 1
    if not counted or (proc / str(pid) / "cgroup").read_text().splitlines() != lines:
        raise ValueError("CAPACITY_CONTAINER_SAMPLE_CHANGED")
    result = {
        "rss_sum_bytes": rss_kib * 1024, "rss_processes": counted,
        "anonymous_bytes": int(stats["anon"]), "file_bytes": int(stats["file"]),
        "memory_current_bytes": int((directory / "memory.current").read_text()),
        "memory_peak_bytes": int((directory / "memory.peak").read_text()),
        "oom_kills": int(events["oom_kill"]),
    }
    # Keep optional kernel counters absent when the running kernel does not
    # expose them. In particular, do not turn an unavailable counter into 0.
    try:
        memory_max = (directory / "memory.max").read_text().strip()
    except FileNotFoundError:
        pass
    else:
        if memory_max == "max":
            result["memory_limit_unlimited"] = True
        elif memory_max.isdecimal():
            result["memory_limit_bytes"] = int(memory_max)
        else:
            raise ValueError("CAPACITY_CONTAINER_MEMORY_MAX_INVALID")

    for source, target in (
        ("max", "memory_events_max"),
        ("high", "memory_events_high"),
        ("oom", "memory_events_oom"),
    ):
        if source in events:
            result[target] = int(events[source])
    for source, target in (
        ("inactive_file", "inactive_file_bytes"),
        ("active_file", "active_file_bytes"),
        ("shmem", "shmem_bytes"),
        ("workingset_refault_anon", "workingset_refault_anon_events"),
        ("workingset_refault_file", "workingset_refault_file_events"),
    ):
        if source in stats:
            result[target] = int(stats[source])
    try:
        swap_current = (directory / "memory.swap.current").read_text().strip()
    except FileNotFoundError:
        pass
    else:
        if not swap_current.isdecimal():
            raise ValueError("CAPACITY_CONTAINER_SWAP_CURRENT_INVALID")
        result["memory_swap_current_bytes"] = int(swap_current)
    return result


if __name__ == "__main__":
    import sys

    args = sys.argv[1:]
    try:
        if len(args) == 1:
            sample = read_sample(args[0])
        elif len(args) == 2 and args[0] == "--a22n":
            sample = read_a22n_sample(args[1])
        else:
            raise SystemExit("usage: guest_capacity.py [--a22n] <mounted-data-volume>")
        print(json.dumps(sample, allow_nan=False))
    except ValueError as exc:
        code = str(exc)
        if code not in STABLE_GUEST_ERROR_CODES:
            raise
        print(json.dumps({"error_code": code}, separators=(",", ":")))
        sys.exit(0)
