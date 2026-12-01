"""Import recovery material into an ephemeral keyring for one verification."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile

from attest_encrypted_backup import main as attest
from portable_checkpoint_seal import _private_directory
from storage_snapshot_publish import _read_bytes


_PRIVATE = Path("/run/recovery/recovery-subkey.pgp")
_EPHEMERAL = Path("/run/ephemeral")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    fixed_options = {"--keyring", "--scratch", "--witness-key", "--signer-key"}
    if any(arg.split("=", 1)[0] in fixed_options for arg in args):
        print("STORAGE_BACKUP_OPENPGP_MOUNT_OVERRIDE_REFUSED", file=sys.stderr)
        return 2
    try:
        _private_directory(_EPHEMERAL)
        material = _read_bytes(_PRIVATE, 1024 * 1024, private=True)
        with tempfile.TemporaryDirectory(dir=_EPHEMERAL, prefix="verify-") as work:
            root = Path(work)
            keys, scratch = root / "keys", root / "scratch"
            keys.mkdir(mode=0o700)
            scratch.mkdir(mode=0o700)
            try:
                subprocess.run(
                    ["/usr/bin/gpg", "--no-options", "--homedir", str(keys), "--batch", "--no-tty", "--import"],
                    input=material, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=True,
                )
                del material
                return attest([
                    *args, "--keyring", str(keys), "--scratch", str(scratch),
                    "--witness-key=/run/trust/witness.pub.pem", "--signer-key=/run/trust/verifier.pem",
                ], ciphertext_root=Path("/run/objects"))
            finally:
                subprocess.run(
                    ["/usr/bin/gpgconf", "--homedir", str(keys), "--kill", "gpg-agent"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                )
    except (OSError, ValueError, subprocess.SubprocessError):
        print("STORAGE_BACKUP_OPENPGP_RUNTIME_FAILED", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
