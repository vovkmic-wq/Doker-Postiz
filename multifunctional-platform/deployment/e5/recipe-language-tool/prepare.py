"""Build a no-network Linux image context from the VM's pinned LanguageTool 6.6 and Ubuntu JRE."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import zipfile


ARCHIVE = "53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631"
SERVER = "f5279d946d901c90c0bb09cddaa6fdea8b26db9c548145d09041e8d1ac2d2b45"
JAVA = "635baf419576ec4ad4f785014283fb93f1be1103e6d02252f7a00517f0e2a245"
JAVA_VERSION = "21.0.12.1+1-1~24.04.4"
JAVA_MANIFEST = "e2f8c7ae3933a6b73db85cd29a197ba0f3f1444bfe4215f72e1d073ab624ff60"
HOME = Path("/usr/lib/jvm/java-21-openjdk-amd64")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(output, archive):
    package = "openjdk-21-jre-headless"
    installed = subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", package], text=True)
    md5 = Path("/var/lib/dpkg/info/openjdk-21-jre-headless:amd64.md5sums")
    if (
        installed != JAVA_VERSION
        or digest(md5) != JAVA_MANIFEST
        or digest(HOME / "bin/java") != JAVA
        or digest(archive) != ARCHIVE
    ):
        raise ValueError("LANGUAGE_TOOL_PIN_MISMATCH")
    subprocess.run(["md5sum", "--check", "--quiet", str(md5)], cwd="/", check=True)
    output.mkdir(mode=0o700, parents=False, exist_ok=False)
    root = output / "rootfs"

    def target(source):
        return root / source.relative_to("/")

    def copy(source):
        out = target(source)
        out.parent.mkdir(parents=True, exist_ok=True)
        if not out.exists():
            shutil.copy2(source, out)

    # Resolve symlinks inside the image so the service never reads guest files at runtime.
    for p in sorted(HOME.rglob("*")):
        if p.is_file():
            copy(p)
    # Java loads native libraries lazily. Include the loader and the transitive
    # shared objects for every native module from this verified headless package.
    libs = {HOME / "bin/java", *HOME.rglob("*.so")}
    for p in sorted(libs):
        if not p.is_file():
            continue
        proc = subprocess.run(["ldd", str(p)], capture_output=True, text=True)
        if proc.returncode:
            raise ValueError("LANGUAGE_TOOL_ELF_INVALID")
        for path in re.findall(r"(?:=>\s+|^\s*)(/\S+)\s+\(0x", proc.stdout, re.M):
            copy(Path(path))
    with zipfile.ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            name = PurePosixPath(entry.filename)
            if (
                name.is_absolute()
                or ".." in name.parts
                or not name.parts
                or name.parts[0] != "LanguageTool-6.6"
            ):
                raise ValueError("LANGUAGE_TOOL_ZIP_INVALID")
            path = root / "opt" / name
            if not entry.is_dir():
                path.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(entry) as src, path.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    if digest(root / "opt/LanguageTool-6.6/languagetool-server.jar") != SERVER:
        raise ValueError("LANGUAGE_TOOL_SERVER_MISMATCH")
    shutil.copyfile(Path(__file__).with_name("Dockerfile"), output / "Dockerfile")
    shutil.copyfile(Path(__file__).with_name("verify.py"), output / "verify.py")
    contents = {str(p.relative_to(root)): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}
    manifest = {"release": "6.6", "archive_sha256": ARCHIVE, "ubuntu_jre": JAVA_VERSION, "files": contents}
    (output / "language-tool.manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n", "utf8"
    )
    print(len(contents), digest(output / "language-tool.manifest.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--archive", type=Path, default=Path("/var/cache/editorial/LanguageTool-stable.zip"))
    args = parser.parse_args()
    prepare(args.output, args.archive)
