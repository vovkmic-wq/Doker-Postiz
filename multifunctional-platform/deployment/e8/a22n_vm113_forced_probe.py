"""OpenSSH forced command for the fixed, read-only VM113 capacity probe."""

import os
import re
import subprocess
import sys

from a22n_external_observer import MAX_TIMEOUT, VM113_PROBE_COMMAND, _remote_wrapper


def main() -> int:
    request = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    match = re.fullmatch(rf"{VM113_PROBE_COMMAND} ([1-9][0-9]?)", request)
    if not match or int(match[1]) > MAX_TIMEOUT:
        print("A22N_VM113_PROBE_COMMAND_DENIED", file=sys.stderr)
        return 2
    code = _remote_wrapper(int(match[1]), target_vm113=True)
    return subprocess.run(
        [sys.executable, "-B", "-c", code],
        stdin=subprocess.DEVNULL,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
