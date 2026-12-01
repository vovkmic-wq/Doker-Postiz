"""Seal or open a D10 archive using a separately provisioned OpenPGP recipient."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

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
                     input_pin: str, plaintext_pin: str | None = None, timeout: int = 1800) -> dict:
    """Verify exact input and output pins before atomically exposing an archive."""
    if not sys.platform.startswith("linux"):
        raise ValueError("STORAGE_SEAL_LINUX_REQUIRED")
    if (mode not in {"seal", "open"} or not _FINGERPRINT.fullmatch(recipient) or not _SHA.fullmatch(input_pin)
            or type(timeout) is not int or timeout < 1
            or (mode == "open" and (plaintext_pin is None or not _SHA.fullmatch(plaintext_pin)))
            or (mode == "seal" and plaintext_pin is not None)):
        raise ValueError("STORAGE_SEAL_PINS_INVALID")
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
    temporary = None
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(source, flags), "rb") as incoming:
            identity = _identity(incoming)
            if identity[2] == 0 or _sha(incoming) != input_pin or _identity(incoming) != identity:
                raise ValueError("STORAGE_SEAL_INPUT_PIN_MISMATCH")
            with tempfile.NamedTemporaryFile(mode="w+b", dir=destination.parent,
                                             prefix=".d10-seal-", delete=False) as outgoing:
                temporary = Path(outgoing.name)
                result = subprocess.run(command, stdin=incoming, stdout=outgoing, stderr=subprocess.PIPE,
                                        timeout=timeout, check=False)
                if result.returncode:
                    raise ValueError("STORAGE_SEAL_GPG_FAILED")
                if _identity(incoming) != identity:
                    raise ValueError("STORAGE_SEAL_INPUT_CHANGED")
                status = [line.split() for line in result.stderr.splitlines() if line.startswith(b"[GNUPG:] ")]
                if mode == "open":
                    keys = [fields[2] for fields in status if fields[1] == b"DECRYPTION_KEY" and len(fields) >= 3]
                    if keys != [recipient.encode()] or [b"[GNUPG:]", b"DECRYPTION_OKAY"] not in status:
                        raise ValueError("STORAGE_SEAL_RECIPIENT_MISMATCH")
                outgoing.flush()
                size = _identity(outgoing)[2]
                digest = _sha(outgoing)
                if size == 0 or (mode == "open" and digest != plaintext_pin):
                    raise ValueError("STORAGE_SEAL_OUTPUT_PIN_MISMATCH")
                os.fsync(outgoing.fileno())
        _rename_noreplace(temporary, destination)
        directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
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
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args(argv)
    try:
        result = transfer_archive(
            mode=args.mode, source=args.source, destination=args.destination, keyring=args.keyring,
            recipient=args.recipient, input_pin=args.input_sha256, plaintext_pin=args.plaintext_sha256,
            timeout=args.timeout,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_SEAL_[A-Z0-9_]+", message) else "STORAGE_SEAL_FAILED",
              file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
