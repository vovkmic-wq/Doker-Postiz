"""Seal or open a D10 archive using a separately provisioned OpenPGP recipient."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile

from checkpoint_destination_budget import FIXTURE_ARCHIVE_CAP, checkpoint_destination, load_destination_budget
from source_bundle import _rename_noreplace


_FINGERPRINT = re.compile(r"[A-F0-9]{40}")
_SHA = re.compile(r"[a-f0-9]{64}")


def _private_directory(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("STORAGE_SEAL_PRIVATE_DIRECTORY_REQUIRED")


def _identity(stream) -> tuple:
    info = os.fstat(stream.fileno())
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("STORAGE_SEAL_INPUT_INVALID")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _sha(stream) -> str:
    stream.seek(0)
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
    stream.seek(0)
    return digest


def transfer_archive(*, mode: str, source: Path, destination: Path, keyring: Path, recipient: str,
                     input_pin: str, plaintext_pin: str | None = None, timeout: int = 1800,
                     max_output_bytes: int | None = None, destination_budget: dict | None = None) -> dict:
    """Verify exact input and output pins before atomically exposing an archive."""
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_SEAL_LINUX_REQUIRED")
    if (mode not in {"seal", "open"} or not _FINGERPRINT.fullmatch(recipient) or not _SHA.fullmatch(input_pin)
            or type(timeout) is not int or timeout < 1
            or (mode == "open" and (plaintext_pin is None or not _SHA.fullmatch(plaintext_pin)))
            or (mode == "seal" and plaintext_pin is not None)):
        raise ValueError("STORAGE_SEAL_PINS_INVALID")
    if max_output_bytes is None:
        if destination_budget is not None:
            raise ValueError("STORAGE_SEAL_OUTPUT_LIMIT_REQUIRED")
        max_output_bytes = FIXTURE_ARCHIVE_CAP
    if type(max_output_bytes) is not int or max_output_bytes < 1:
        raise ValueError("STORAGE_SEAL_OUTPUT_LIMIT_INVALID")
    for path in (keyring, destination.parent):
        _private_directory(path)
    command = ["/usr/bin/gpg", "--no-options", "--batch", "--no-tty", "--no-auto-key-retrieve",
               "--homedir", str(keyring.resolve(strict=True)), "--pinentry-mode", "error", "--status-fd", "2"]
    if mode == "seal":
        keys = subprocess.run([*command, "--with-colons", "--list-secret-keys"], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=min(timeout, 30), check=False)
        if keys.returncode or any(line.startswith(b"sec:") for line in keys.stdout.splitlines()):
            raise ValueError("STORAGE_SEAL_PUBLIC_KEYRING_REQUIRED")
        command.extend(["--no-encrypt-to", "--trust-model", "always", "--compress-algo", "none",
                        "--cipher-algo", "AES256", "--recipient", recipient + "!", "--encrypt"])
    else:
        command.append("--decrypt")
    limited_command = ["/usr/bin/prlimit", "--core=0:0", f"--fsize={max_output_bytes}:{max_output_bytes}",
                       "--", *command]
    with checkpoint_destination(destination, destination_budget) as (output, check):
        temporary = None
        try:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
            with os.fdopen(os.open(source, flags), "rb") as incoming:
                identity = _identity(incoming)
                if max(identity[2], max_output_bytes) > FIXTURE_ARCHIVE_CAP and destination_budget is None:
                    raise ValueError("STORAGE_SEAL_DESTINATION_BUDGET_REQUIRED")
                if mode == "seal" and identity[2] >= max_output_bytes:
                    raise ValueError("STORAGE_SEAL_OUTPUT_LIMIT_EXCEEDED")
                check((max_output_bytes,))
                if identity[2] == 0 or _sha(incoming) != input_pin or _identity(incoming) != identity:
                    raise ValueError("STORAGE_SEAL_INPUT_PIN_MISMATCH")
                with tempfile.NamedTemporaryFile(mode="w+b", dir=output.parent,
                                                 prefix=".d10-seal-", delete=False) as outgoing:
                    temporary = Path(outgoing.name)
                    result = subprocess.run(limited_command, stdin=incoming, stdout=outgoing,
                                            stderr=subprocess.PIPE, timeout=timeout, check=False, restore_signals=False)
                    outgoing.flush()
                    size = _identity(outgoing)[2]
                    if (size > max_output_bytes or result.returncode == -signal.SIGXFSZ
                            or (size == max_output_bytes and (result.returncode or mode == "seal"))):
                        raise ValueError("STORAGE_SEAL_OUTPUT_LIMIT_EXCEEDED")
                    if result.returncode:
                        raise ValueError("STORAGE_SEAL_GPG_FAILED")
                    if _identity(incoming) != identity:
                        raise ValueError("STORAGE_SEAL_INPUT_CHANGED")
                    if mode == "open":
                        status = [line.split() for line in result.stderr.splitlines() if line.startswith(b"[GNUPG:] ")]
                        keys = [fields[2] for fields in status if len(fields) >= 3 and fields[1] == b"DECRYPTION_KEY"]
                        if keys != [recipient.encode()] or [b"[GNUPG:]", b"DECRYPTION_OKAY"] not in status:
                            raise ValueError("STORAGE_SEAL_RECIPIENT_MISMATCH")
                    digest = _sha(outgoing)
                    if mode == "open" and digest != plaintext_pin and size == max_output_bytes:
                        raise ValueError("STORAGE_SEAL_OUTPUT_UNVERIFIED_AT_LIMIT")
                    if size == 0 or (mode == "open" and digest != plaintext_pin):
                        raise ValueError("STORAGE_SEAL_OUTPUT_PIN_MISMATCH")
                    os.fsync(outgoing.fileno())
            check()
            _rename_noreplace(temporary, output)
            directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return {"recipient": recipient, "input_sha256": input_pin, "output_sha256": digest, "output_bytes": size}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seal", "open"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--keyring", type=Path, required=True)
    parser.add_argument("--recipient", required=True, help="exact OpenPGP encryption subkey fingerprint")
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--plaintext-sha256")
    parser.add_argument("--max-output-bytes", type=int)
    parser.add_argument("--destination-budget", type=Path)
    parser.add_argument("--destination-budget-sha256")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args(argv)
    try:
        if bool(args.destination_budget) != bool(args.destination_budget_sha256):
            raise ValueError("STORAGE_SEAL_DESTINATION_BUDGET_REQUIRED")
        budget = (load_destination_budget(args.destination_budget, args.destination_budget_sha256)
                  if args.destination_budget else None)
        result = transfer_archive(
            mode=args.mode, source=args.source, destination=args.destination, keyring=args.keyring,
            recipient=args.recipient, input_pin=args.input_sha256, plaintext_pin=args.plaintext_sha256,
            timeout=args.timeout, max_output_bytes=args.max_output_bytes, destination_budget=budget,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_(?:SEAL|ARCHIVE_DESTINATION|MOUNT)_[A-Z0-9_]+", message)
              else "STORAGE_SEAL_FAILED",
              file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
