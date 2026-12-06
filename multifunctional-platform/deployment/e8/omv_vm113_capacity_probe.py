"""Rehearse the VM113 split-storage journal from OMV without an A22-N workload."""

import argparse
import base64
import hashlib
from pathlib import Path

from guest_capacity import validate_pressure
from guest_capacity_vm113 import journal_sample
from omv_d12_capacity_observer import _parse_sample, collect, probe_once
from strict_json import loads as strict_json_loads


MODULE_SHA256 = {
    "guest_capacity": "cce02aca33fce119cef4f64aae3293451e2604a732785f88a3c0582245f888be",
    "guest_capacity_vm113": "1801a587a2e4d8be7a37e93e7bf9bcea6263f429c812b993f3343ea4b51bb800",
}


def _guest_argv():
    sources = {}
    for name, expected in MODULE_SHA256.items():
        path = Path(__file__).with_name(name + ".py")
        with path.open("rb") as stream:
            data = stream.read(65537).replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("MONITOR_VM113_SOURCE_HASH_MISMATCH")
        sources[name] = base64.b64encode(data).decode("ascii")
    code = f'''import base64, hashlib, json, sys, types
for name, encoded in {sources!r}.items():
    data = base64.b64decode(encoded)
    if hashlib.sha256(data).hexdigest() != {MODULE_SHA256!r}[name]:
        raise SystemExit(2)
    module = types.ModuleType(name)
    sys.modules[name] = module
    exec(compile(data, name + ".py", "exec"), module.__dict__)
from guest_capacity_vm113 import journal_sample, read_vm113_sample
print(json.dumps(journal_sample(read_vm113_sample()), separators=(",", ":"), allow_nan=False))
'''
    return ["python3", "-B", "-c", code]


def _parse_vm113_sample(raw):
    sample, error = _parse_sample(raw)
    if error:
        return None, error
    try:
        data = strict_json_loads(raw)
    except ValueError:
        return None, "guest_output_invalid_json"
    storage = data.get("vm113_storage")
    if not isinstance(storage, dict) or set(storage) != {"docker", "containerd", "news_mount_uuid"}:
        return None, "guest_vm113_storage_invalid"
    try:
        pressure = validate_pressure(data.get("pressure"))
        row = journal_sample({"schema": "linux-capacity-vm113-v1", "news": {**sample, "pressure": pressure}, **storage})
    except (TypeError, ValueError):
        return None, "guest_vm113_storage_invalid"
    return row, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--password-file", type=Path, required=True)
    parser.add_argument("--known-hosts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.count = 2
    args.period_seconds = 20
    args.timeout_seconds = 10
    guest_argv = _guest_argv()

    def probe(password_file, known_hosts, *, timeout_seconds):
        return probe_once(
            password_file, known_hosts, timeout_seconds=timeout_seconds,
            guest_argv=guest_argv, sample_parser=_parse_vm113_sample,
        )

    return collect(args, probe=probe)


if __name__ == "__main__":
    raise SystemExit(main())
