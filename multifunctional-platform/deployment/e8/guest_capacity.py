"""Read host-level resource counters on Linux for an external capacity observer."""

import json
import os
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


if __name__ == "__main__":
    import sys

    print(json.dumps(read_sample(sys.argv[1]), allow_nan=False))
