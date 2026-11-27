"""Stage native CPU ComfyUI artifacts from an exact lock, without executing them."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class DirectArtifacts(HTTPRedirectHandler):
    """The lock contains final CDN URLs; a redirect must be reviewed separately."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("UNEXPECTED_ARTIFACT_REDIRECT")


def matches(path, item):
    if not path.is_file() or path.stat().st_size != item["bytes"]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == item["sha256"]


def acquire(item, path, verify_only=False):
    if matches(path, item):
        return
    if verify_only:
        raise ValueError("MISSING_OR_INCORRECT_ARTIFACT " + item["file"])
    parsed = urlsplit(item["url"])
    if (
        parsed.scheme != "https"
        or parsed.hostname
        not in {
            "codeload.github.com",
            "files.pythonhosted.org",
            "download-r2.pytorch.org",
        }
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("INVALID_ARTIFACT_ORIGIN")
    opener = build_opener(DirectArtifacts())
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        pending = Path(temp.name)
    try:
        # Large CPU wheels can resume individual bounded ranges on a slow link.
        size = item["bytes"]
        if size < 32 * 1024**2:
            for attempt in range(3):
                try:
                    with opener.open(item["url"], timeout=150) as resp, pending.open("wb") as f:
                        left = size
                        while left:
                            chunk = resp.read(min(left, 1024**2))
                            if not chunk:
                                raise ValueError("TRUNCATED_ARTIFACT")
                            f.write(chunk)
                            left -= len(chunk)
                        if resp.read(1):
                            raise ValueError("OVERSIZED_ARTIFACT")
                    break
                except (OSError, ValueError):
                    if attempt == 2:
                        raise
        else:
            step = 4 * 1024**2
            with pending.open("wb") as f:
                f.truncate(size)

            def part(start):
                end = min(start + step, size) - 1
                for attempt in range(3):
                    try:
                        request = Request(item["url"], headers={"Range": f"bytes={start}-{end}"})  # noqa: S310 - validated HTTPS artifact origin
                        with opener.open(request, timeout=120) as resp, pending.open("r+b") as f:
                            if (
                                resp.status != 206
                                or resp.headers.get("Content-Range")
                                != f"bytes {start}-{end}/{size}"
                            ):
                                raise ValueError("INVALID_ARTIFACT_RANGE")
                            f.seek(start)
                            left = end + 1 - start
                            while left:
                                chunk = resp.read(min(left, 1024**2))
                                if not chunk:
                                    raise ValueError("TRUNCATED_ARTIFACT_RANGE")
                                f.write(chunk)
                                left -= len(chunk)
                        return
                    except (OSError, ValueError):
                        if attempt == 2:
                            raise

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(part, range(0, size, step)))
        if not matches(pending, item):
            raise ValueError("ARTIFACT_HASH_MISMATCH " + item["file"])
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def stage(root, verify_only=False):
    here = Path(__file__).resolve().parent
    lock = json.loads((here / "runtime.lock.json").read_text())
    wheel_dir = root / "wheelhouse"
    if not verify_only:
        wheel_dir.mkdir(parents=True, exist_ok=True)

    def file_for(item, directory):
        if Path(item["file"]).name != item["file"]:
            raise ValueError("INVALID_LOCK_PATH")
        acquire(item, directory / item["file"], verify_only)

    file_for(lock["source"], root)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(lambda item: file_for(item, wheel_dir), lock["wheels"]))
    names = {p.name for p in wheel_dir.iterdir()}
    if names != {item["file"] for item in lock["wheels"]}:
        raise ValueError("UNEXPECTED_WHEELHOUSE_FILE")
    requirements = "".join(
        f"{item['package']}=={item['version']} --hash=sha256:{item['sha256']}\n"
        for item in lock["wheels"]
    )
    if verify_only:
        if (root / "requirements.lock").read_text() != requirements:
            raise ValueError("REQUIREMENTS_MISMATCH")
        for file in ("Dockerfile", "runtime.lock.json"):
            if (root / file).read_bytes() != (here / file).read_bytes().replace(b"\r\n", b"\n"):
                raise ValueError("CONTEXT_MISMATCH")
    else:
        (root / "requirements.lock").write_bytes(requirements.encode())
        for file in ("Dockerfile", "runtime.lock.json"):
            (root / file).write_bytes((here / file).read_bytes().replace(b"\r\n", b"\n"))
    return {
        "source_sha256": lock["source"]["sha256"],
        "wheels": len(lock["wheels"]),
        "wheel_bytes": sum(item["bytes"] for item in lock["wheels"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("context", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    print(json.dumps(stage(args.context, args.verify_only)))
