"""Read host-level resource counters on Linux for an external capacity observer."""

import json
import os
import re
from pathlib import Path
import time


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
    return {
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
    }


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

    print(json.dumps(read_sample(sys.argv[1]), allow_nan=False))
