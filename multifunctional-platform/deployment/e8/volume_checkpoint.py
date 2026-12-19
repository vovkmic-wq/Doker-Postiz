"""Create or restore one E3 uploads volume archive through a Docker mount."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import gzip
import hashlib
import json
import os
import stat
import tarfile
from pathlib import Path, PurePosixPath


def inventory(root: Path) -> list[dict]:
    root_info = root.lstat()
    rows = [{"path": ".", "kind": "dir", "size": 0,
             "mode": stat.S_IMODE(root_info.st_mode), "uid": root_info.st_uid,
             "gid": root_info.st_gid, "sha256": None}]
    for base, dirs, files in os.walk(root, topdown=True, followlinks=False):
        dirs.sort()
        files.sort()
        for name in [*dirs, *files]:
            path = Path(base) / name
            info = path.lstat()
            rel = path.relative_to(root).as_posix()
            if stat.S_ISDIR(info.st_mode):
                kind, size, digest = "dir", 0, None
            elif stat.S_ISREG(info.st_mode):
                kind, size = "file", info.st_size
                hasher = hashlib.sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        hasher.update(block)
                digest = hasher.hexdigest()
            else:
                raise ValueError("E8_UPLOAD_VOLUME_SPECIAL_FILE")
            rows.append({"path": rel, "kind": kind, "size": size,
                         "mode": stat.S_IMODE(info.st_mode), "uid": info.st_uid,
                         "gid": info.st_gid, "sha256": digest})
    return rows


def safe_members(archive: tarfile.TarFile) -> list[tarfile.TarInfo]:
    members = archive.getmembers()
    seen = set()
    for item in members:
        path = PurePosixPath(item.name)
        if (path.is_absolute() or (not path.parts and item.name != ".")
                or item.name == "." and not item.isdir() or ".." in path.parts
                or item.name in seen or not (item.isdir() or item.isreg())):
            raise ValueError("E8_UPLOAD_ARCHIVE_MEMBER_INVALID")
        seen.add(item.name)
    return members


def make_archive(source: Path, output: Path, *, compress: bool = False) -> None:
    rows = inventory(source)
    with ExitStack() as stack:
        stream = stack.enter_context(output.open("wb"))
        if compress:
            stream = stack.enter_context(gzip.GzipFile(
                filename="", fileobj=stream, mode="wb", compresslevel=1, mtime=0,
            ))
        archive = stack.enter_context(tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT))
        for row in rows:
            path = source / row["path"]
            archive.add(path, arcname=row["path"], recursive=False)
    print(json.dumps({"state": "archived", "inventory": rows}, sort_keys=True))


def restore_archive(archive_path: Path, destination: Path) -> None:
    if any(destination.iterdir()):
        raise ValueError("E8_RESTORE_VOLUME_NOT_EMPTY")
    with tarfile.open(archive_path, "r") as archive:
        members = safe_members(archive)
        for item in members:
            target = (destination if item.name == "."
                      else destination.joinpath(*PurePosixPath(item.name).parts))
            if item.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(item)
                if source is None:
                    raise ValueError("E8_UPLOAD_ARCHIVE_MEMBER_INVALID")
                with source, target.open("xb") as output:
                    while block := source.read(1024 * 1024):
                        output.write(block)
        for item in reversed(members):
            target = (destination if item.name == "."
                      else destination.joinpath(*PurePosixPath(item.name).parts))
            os.chmod(target, item.mode & 0o777)
            if hasattr(os, "chown"):
                os.chown(target, item.uid, item.gid)
    print(json.dumps({"state": "restored", "inventory": inventory(destination)}, sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("archive")
    make.add_argument("source", type=Path)
    make.add_argument("output", type=Path)
    scan = sub.add_parser("inventory")
    scan.add_argument("root", type=Path)
    restore = sub.add_parser("restore")
    restore.add_argument("archive", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "archive":
        make_archive(args.source, args.output)
    elif args.command == "inventory":
        print(json.dumps({"state": "inventoried", "inventory": inventory(args.root)}, sort_keys=True))
    else:
        restore_archive(args.archive, args.destination)


if __name__ == "__main__":
    main()
