#!/usr/bin/env python3
"""Compare Linux guest capacity with an explicitly supplied deployment budget."""

import argparse
import json
from pathlib import Path
import shutil


def positive(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--peak-ram-mib", required=True, type=positive)
    parser.add_argument("--extra-disk-mib", required=True, type=positive)
    parser.add_argument("--storage", required=True, type=Path)
    args = parser.parse_args()

    mib = 1024**2
    memory = {}
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            memory[key] = int(value.split()[0]) * 1024

    # Round up to a whole MiB and require 25% beyond the supplied budget.
    ram_required = (args.peak_ram_mib * 5 + 3) // 4
    disk_required = (args.extra_disk_mib * 5 + 3) // 4
    ram_available = memory["MemAvailable"] // mib
    disk_free = shutil.disk_usage(args.storage).free // mib
    ram_ok = ram_available >= ram_required
    disk_ok = disk_free >= disk_required
    print(json.dumps({
        "storage": str(args.storage.resolve()),
        "ram_total_mib": memory["MemTotal"] // mib,
        "ram_available_mib": ram_available,
        "ram_required_mib": ram_required,
        "disk_free_mib": disk_free,
        "disk_required_mib": disk_required,
        "ram_ok": ram_ok,
        "disk_ok": disk_ok,
    }))
    return 0 if ram_ok and disk_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
