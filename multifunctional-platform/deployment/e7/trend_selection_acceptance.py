"""Build and run the isolated Docker acceptance slice for trend selection.

The application image is built from a clean git archive of 63bd88a (or an
explicitly supplied commit). PostgreSQL DSNs are read only by Compose from
secret files; this utility never reads or prints their contents.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile


DEFAULT_COMMIT = "63bd88a2ba58855506b5651e849a9ca33df77c8d"
DEFAULT_BASE = "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971"
DSN_ENV = {
    "EDITORIAL_CONTROL_TEST_DSN_SECRET_FILE": "control_test_dsn",
    "EDITORIAL_TREND_TEST_DSN_SECRET_FILE": "trend_test_dsn",
    "EDITORIAL_CONTROL_DSN_SECRET_FILE": "control_runtime_dsn",
    "EDITORIAL_TREND_DSN_SECRET_FILE": "trend_runtime_dsn",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, text=True, capture_output=True, check=check)


def resolve_root(value: str | None) -> Path:
    root = Path(value).resolve() if value else Path(__file__).resolve().parents[3]
    if not (root / ".git").exists():
        raise SystemExit("repository root not found")
    return root


def validate_secret(path_text: str, label: str) -> str:
    original = Path(path_text)
    if original.is_symlink():
        raise SystemExit(f"{label} must not be a symbolic link")
    path = original.resolve(strict=True)
    if not path.is_file() or path.stat().st_size > 4096:
        raise SystemExit(f"{label} must be a regular file no larger than 4096 bytes")
    return str(path)


def prepare(root: Path, commit: str, base: str, out: Path) -> dict[str, str]:
    resolved = git(root, "rev-parse", f"{commit}^{{commit}}").stdout.strip()
    if resolved != commit and not resolved.startswith(commit):
        raise SystemExit("requested commit did not resolve exactly")
    out.mkdir(parents=True, exist_ok=True)
    context = out / f"source-{resolved[:12]}"
    dockerfile_relative = Path("multifunctional-platform/profiles/Dockerfile.trend-score")
    test_paths = (
        Path("multifunctional-platform/profiles/trend_score_integration.py"),
        Path("multifunctional-platform/profiles/trend_score_fixtures.py"),
        Path("multifunctional-platform/profiles/examples/trend-media.json"),
        Path("multifunctional-platform/deployment/e7/run_trend_selection_acceptance.py"),
    )
    if not context.exists():
        context.mkdir()
        archive = subprocess.run(["git", "archive", "--format=tar", resolved], cwd=root,
                                 capture_output=True, check=True).stdout
        with tarfile.open(fileobj=__import__("io").BytesIO(archive), mode="r:") as tar:
            for member in tar.getmembers():
                target = (context / member.name).resolve()
                if context.resolve() not in target.parents and target != context.resolve():
                    raise SystemExit("git archive contains an unsafe path")
            tar.extractall(context)
    dockerfile = context / dockerfile_relative
    if not dockerfile.is_file():
        raise SystemExit("pinned commit does not contain the trend-score Dockerfile")
    image = f"max-postiz-trend-score:0.15.28-selection-{resolved[:12]}"
    metadata = {
        "schema": "trend-selection-docker-acceptance-build/v1",
        "commit": resolved,
        "base_image": base,
        "image": image,
        "dockerfile_sha256": sha256_file(dockerfile),
        "trend_selection_sha256": sha256_file(context / "multifunctional-platform/profiles/trend_selection.py"),
        "trend_store_sha256": sha256_file(context / "multifunctional-platform/profiles/trend_store.py"),
        "trend_score_runner_sha256": sha256_file(context / "multifunctional-platform/profiles/trend_score_runner.py"),
        "acceptance_inputs": {str(path): sha256_file(root / path) for path in test_paths},
        "context": str(context),
    }
    manifest = context / "acceptance-build.json"
    serialized = json.dumps(metadata, sort_keys=True, indent=2) + "\n"
    if manifest.exists() and manifest.read_text(encoding="utf-8") != serialized:
        raise SystemExit("existing build context manifest differs; use a new --output directory")
    if not manifest.exists():
        manifest.write_text(serialized, encoding="utf-8")
    return metadata


def run_checked(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    subprocess.run(command, cwd=cwd, env=env, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "build", "run"))
    parser.add_argument("--root")
    parser.add_argument("--commit", default=DEFAULT_COMMIT)
    parser.add_argument("--base-image", default=DEFAULT_BASE)
    parser.add_argument("--output", default="data/platform-e7/trend-selection-acceptance-v3")
    parser.add_argument("--context")
    parser.add_argument("--compose-project", default="e7-trend-selection-acceptance")
    parser.add_argument("--control-network")
    parser.add_argument("--trend-network")
    for name in DSN_ENV:
        parser.add_argument("--" + name.lower().replace("_", "-"))
    args = parser.parse_args()
    root = resolve_root(args.root)
    output = (root / args.output).resolve()
    output.relative_to(root)

    if args.action in ("prepare", "build"):
        metadata = prepare(root, args.commit, args.base_image, output)
        if args.action == "build":
            command = ["docker", "build", "--network=none", "--pull=false",
                       "--build-arg", f"EDITORIAL_BASE={args.base_image}",
                       "--tag", metadata["image"], "--file",
                       str(Path(metadata["context"]) / "multifunctional-platform/profiles/Dockerfile.trend-score"),
                       metadata["context"]]
            run_checked(command, cwd=root)
            run_checked(["docker", "run", "--rm", "--network", "none", "--entrypoint",
                         "/opt/venv/bin/python", metadata["image"], "-c",
                         "import importlib.metadata as m, psycopg, max_postiz_agent as p; assert p.__version__ == m.version('max-postiz-agent') == '0.15.28'; print('agent=0.15.28 psycopg='+psycopg.__version__)"], cwd=root)
        print(json.dumps({k: v for k, v in metadata.items() if k != "context"}, sort_keys=True))
        return 0

    if not args.context:
        raise SystemExit("--context is required for run")
    context = Path(args.context).resolve(strict=True)
    context.relative_to(root)
    metadata_path = context / "acceptance-build.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if metadata.get("commit") != git(root, "rev-parse", f"{args.commit}^{{commit}}").stdout.strip():
        raise SystemExit("build context commit does not match requested commit")
    for relative, expected in metadata["acceptance_inputs"].items():
        if sha256_file(root / relative) != expected:
            raise SystemExit(f"acceptance input changed since build preparation: {relative}")

    env = os.environ.copy()
    env["TREND_SCORE_TEST_IMAGE"] = metadata["image"]
    env["EDITORIAL_CONTROL_NETWORK"] = args.control_network or env.get("EDITORIAL_CONTROL_NETWORK", "")
    env["EDITORIAL_TREND_NETWORK"] = args.trend_network or env.get("EDITORIAL_TREND_NETWORK", "")
    for option, env_name in DSN_ENV.items():
        supplied = getattr(args, option.lower()) or env.get(option)
        if not supplied:
            raise SystemExit(f"required secret path is missing: {option}")
        env[option] = validate_secret(supplied, option)
    if not env["EDITORIAL_CONTROL_NETWORK"] or not env["EDITORIAL_TREND_NETWORK"]:
        raise SystemExit("both private database network names are required")
    if env["EDITORIAL_CONTROL_NETWORK"] == env["EDITORIAL_TREND_NETWORK"]:
        raise SystemExit("control and trend fixtures must use distinct networks")
    for network_var in ("EDITORIAL_CONTROL_NETWORK", "EDITORIAL_TREND_NETWORK"):
        inspected = subprocess.run(
            ["docker", "network", "inspect", "--format", "{{.Internal}}", env[network_var]],
            cwd=root, env=env, text=True, capture_output=True,
        )
        if inspected.returncode != 0 or inspected.stdout.strip().lower() != "true":
            raise SystemExit(f"{network_var} must name an existing internal Docker network")
    compose_base = root / "multifunctional-platform/profiles/compose.trend-score.yaml"
    compose_overlay = root / "multifunctional-platform/profiles/compose.trend-selection-acceptance.yaml"
    project = args.compose_project
    common = ["docker", "compose", "--project-name", project, "-f", str(compose_base),
              "-f", str(compose_overlay)]
    config = subprocess.run(common + ["config", "--format", "json"], cwd=root, env=env,
                            text=True, capture_output=True, check=True)
    resolved = json.loads(config.stdout)
    services = resolved.get("services", {})
    service = services.get("trend-score", {})
    if set(services) != {"trend-score"} or service.get("ports") or service.get("network_mode"):
        raise SystemExit("acceptance Compose must contain only a non-published trend-score service")
    if service.get("privileged") or service.get("restart") != "no":
        raise SystemExit("unsafe privilege or restart policy in acceptance Compose")
    if set(service.get("networks", {})) != {env["EDITORIAL_CONTROL_NETWORK"], env["EDITORIAL_TREND_NETWORK"]}:
        # Compose network keys can be logical aliases while external names live under `name`.
        networks = resolved.get("networks", {})
        actual = {net.get("name") for net in networks.values()}
        if actual != {env["EDITORIAL_CONTROL_NETWORK"], env["EDITORIAL_TREND_NETWORK"]}:
            raise SystemExit("acceptance service is not isolated to the two configured private DB networks")
    run_checked(common + ["run", "--rm", "--no-deps", "trend-score"], cwd=root, env=env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
