"""Read host-level resource counters on Linux for an external capacity observer."""

import json
import math
import os
import re
from pathlib import Path, PurePosixPath
import subprocess
import time


_PRESSURE_SERIES = {
    "cpu": ("some",),
    "memory": ("some", "full"),
    "io": ("some", "full"),
}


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
            or not (data_root == mountpoint or data_root.startswith(mountpoint.rstrip("/") + "/"))
            or not isinstance(device, str) or not re.fullmatch(r"[0-9]+:[0-9]+", device)
            or type(value["available_bytes"]) is not int or value["available_bytes"] < 0
            or type(value["available_inodes"]) is not int or value["available_inodes"] < 0):
        raise ValueError("CAPACITY_DOCKER_ROOT_INVALID")
    return dict(value)


def read_a22n_sample(volume):
    """Add Docker-root storage to the A22-N sample without changing legacy D12 bytes."""
    sample = read_sample(volume)
    sample["docker_storage"] = docker_storage_sample()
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
    return {
        "rss_sum_bytes": rss_kib * 1024, "rss_processes": counted,
        "anonymous_bytes": int(stats["anon"]), "file_bytes": int(stats["file"]),
        "memory_current_bytes": int((directory / "memory.current").read_text()),
        "memory_peak_bytes": int((directory / "memory.peak").read_text()),
        "oom_kills": int(events["oom_kill"]),
    }


if __name__ == "__main__":
    import sys

    args = sys.argv[1:]
    if len(args) == 1:
        sample = read_sample(args[0])
    elif len(args) == 2 and args[0] == "--a22n":
        sample = read_a22n_sample(args[1])
    else:
        raise SystemExit("usage: guest_capacity.py [--a22n] <mounted-data-volume>")
    print(json.dumps(sample, allow_nan=False))
