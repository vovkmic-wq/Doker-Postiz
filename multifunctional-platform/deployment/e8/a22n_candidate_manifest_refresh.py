"""Build a review-only refreshed copy of the current A22 offline input manifest."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import tempfile


class RefreshError(ValueError):
    """Stable fail-closed candidate refresh error."""


COMPOSE_SOURCE_PATHS = (
    "deployment/e1/compose.postiz-runtime.yaml",
    "deployment/e1/compose.editorial-runtime.yaml",
    "profiles/compose.news-poll-worker.yaml",
    "profiles/compose.news-prepare.yaml",
    "deployment/e2/compose.llama-router.yaml",
    "deployment/e8/compose.a22n-llama-router.yaml",
    "profiles/compose.news-prepare-ru.yaml",
    "deployment/e8/compose.news-ru-private-model-peer.yaml",
    "deployment/e8/compose.news-ru-e3-profile-api.yaml",
    "deployment/e8/compose.news-ru-e3-postiz-image.yaml",
    "deployment/e8/compose.news-ru-opencode-rpc.yaml",
)
V6_RUNTIME_ADDITIONS = (
    "profiles/prompts/NEWS_RU_DRAFT_V6.md",
    "profiles/prompts/NEWS_RU_VERIFY_V6.md",
)
HASH_GROUPS = {
    "generator_inputs": (
        "profiles/instance_plan.py", "profiles/compose.control-plane.yaml",
        "profiles/registry.py", "profiles/validate_profiles.py",
        "profiles/profile.schema.json", "profiles/recipe_editorial_plan.py",
        "profiles/recipe_task_contract.py", "profiles/recept_http.py",
    ),
    "contract_artifacts": (
        "contracts/recipes-v1/specs/integration/schemas.json",
        "contracts/recipes-v1/specs/integration/openapi.json",
        "contracts/recipes-v1/specs/integration/ROLE_HANDOFFS.json",
    ),
    "profile_examples": (
        "profiles/examples/finance.json", "profiles/examples/news-ru-no-translation.json",
        "profiles/examples/recipes.json", "profiles/examples/science.json",
        "profiles/examples/trend-media.json",
    ),
    "runtime_file_inputs": (
        "deployment/e8/a22n-runtime-image.lock.schema.json",
        "deployment/e8/a22n-runtime-image.lock.json", "deployment/e8/a22n_runtime_image_pin.py",
        "deployment/e8/run_news_model_fixture.sh", "deployment/e8/compose.a22n-llama-router.yaml",
        "deployment/e1/prepare_worker.py", "deployment/e8/Dockerfile.news-opencode-rpc",
        "deployment/e8/serve_news_opencode.py", "profiles/news_model_editor.py",
        "profiles/prompts/NEWS_RU_VERIFY.md", "profiles/prompts/NEWS_RU_DRAFT.md",
        "profiles/prompts/NEWS_RU_DRAFT_V2.md", "profiles/prompts/NEWS_RU_DRAFT_V3.md",
        "profiles/prompts/NEWS_RU_DRAFT_V4.md", "profiles/Dockerfile.news-prepare",
        "profiles/model_gateway_service.py", "profiles/news_opencode_native.py",
        "profiles/news_opencode_native_rpc.py", "profiles/news_prepare_runner.py",
        "profiles/news_ru_draft.py", "profiles/news_review_evidence.py",
        *V6_RUNTIME_ADDITIONS,
        "profiles/prompts/NEWS_RU_DRAFT_V7.md",
    ),
    "source_contract_inputs": (
        "deployment/postiz-max/editorial.controller.ts",
        "deployment/postiz-max/compose.profiles-ui.yaml",
    ),
    "image_evidence_inputs": ("deployment/e3/README.md",),
    "environment_inputs": ("pyproject.toml", "requirements.lock", "requirements-dev.lock"),
}
CURRENT_RUNTIME_FILE_INPUTS = HASH_GROUPS["runtime_file_inputs"]
V6_RUNTIME_FILE_INPUTS = CURRENT_RUNTIME_FILE_INPUTS[:-1]
HISTORICAL_RUNTIME_FILE_INPUTS = V6_RUNTIME_FILE_INPUTS[:-len(V6_RUNTIME_ADDITIONS)]
ROOT_RELATIVE_GROUPS = {"source_contract_inputs", "environment_inputs"}
MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise RefreshError("MANIFEST_JSON_DUPLICATE_KEY")
        result[key] = value
    return result


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_reparse(info: os.stat_result) -> bool:
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(getattr(info, "st_file_attributes", 0) & flag)


def _identity(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev, info.st_ino, info.st_mode, info.st_size,
        info.st_mtime_ns, info.st_ctime_ns,
    )


def _handle_identity(info: os.stat_result) -> tuple[int, ...]:
    # Windows path-stat and handle-stat creation times can use different clocks;
    # path snapshots compare ctime to path snapshots, and handle snapshots to handles.
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns


def _check_path_chain(root: Path, relative: str) -> tuple[tuple[str, tuple[int, ...]], ...]:
    rel = PurePosixPath(relative)
    if rel.is_absolute() or not rel.parts or any(part in {"", ".", ".."} for part in rel.parts):
        raise RefreshError("INPUT_PATH_INVALID")
    current = root
    rows = []
    for index, part in enumerate(rel.parts):
        current = current / part
        try:
            info = current.lstat()
        except OSError as exc:
            raise RefreshError("INPUT_MISSING") from exc
        if stat.S_ISLNK(info.st_mode) or _is_reparse(info):
            raise RefreshError("INPUT_SYMLINK_FORBIDDEN")
        is_last = index == len(rel.parts) - 1
        if (is_last and not stat.S_ISREG(info.st_mode)) or (
            not is_last and not stat.S_ISDIR(info.st_mode)
        ):
            raise RefreshError("INPUT_NOT_REGULAR")
        rows.append((str(current), _identity(info)))
    return tuple(rows)


def _read_stable(root: Path, relative: str, *, after_read=None) -> bytes:
    before_chain = _check_path_chain(root, relative)
    path = root.joinpath(*PurePosixPath(relative).parts)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise RefreshError("INPUT_OPEN_FAILED") from exc
    try:
        handle_before = os.fstat(fd)
        if not stat.S_ISREG(handle_before.st_mode) or _handle_identity(handle_before) != (
            before_chain[-1][1][0], before_chain[-1][1][1], before_chain[-1][1][2],
            before_chain[-1][1][3], before_chain[-1][1][4],
        ):
            raise RefreshError("INPUT_IDENTITY_CHANGED")
        chunks = []
        total = 0
        while True:
            part = os.read(fd, min(1024 * 1024, MAX_INPUT_BYTES + 1 - total))
            if not part:
                break
            total += len(part)
            if total > MAX_INPUT_BYTES:
                raise RefreshError("INPUT_TOO_LARGE")
            chunks.append(part)
        content = b"".join(chunks)
        handle_after = os.fstat(fd)
    finally:
        os.close(fd)
    if _identity(handle_before) != _identity(handle_after) or len(content) != handle_after.st_size:
        raise RefreshError("INPUT_CHANGED_DURING_READ")
    if after_read is not None:
        after_read(path, content)
    after_chain = _check_path_chain(root, relative)
    if before_chain != after_chain:
        raise RefreshError("INPUT_CHANGED_DURING_CAPTURE")
    if _handle_identity(handle_after) != after_chain[-1][1][:5]:
        raise RefreshError("INPUT_IDENTITY_CHANGED")
    return content


def _expected_paths() -> dict[str, tuple[str, ...]]:
    return {**HASH_GROUPS, "compose_sources": COMPOSE_SOURCE_PATHS}


def _verify_declared_inventory(provenance: dict, probe: dict) -> None:
    for name, paths in HASH_GROUPS.items():
        records = provenance.get(name)
        if (
            not isinstance(records, list)
            or any(not isinstance(row, dict) for row in records)
            or (tuple(row.get("path") for row in records) != paths
                and not (name == "runtime_file_inputs" and paths == CURRENT_RUNTIME_FILE_INPUTS
                         and tuple(row.get("path") for row in records) in (HISTORICAL_RUNTIME_FILE_INPUTS, V6_RUNTIME_FILE_INPUTS)))
        ):
            raise RefreshError(f"INPUT_INVENTORY_MISMATCH:{name}")
    runtime = probe.get("runtime_file_inputs")
    if (
        not isinstance(runtime, list)
        or any(not isinstance(row, dict) for row in runtime)
        or [row.get("path") for row in runtime] != [row["path"] for row in provenance["runtime_file_inputs"]]
    ):
        raise RefreshError("INPUT_INVENTORY_MISMATCH:offline_runtime_file_inputs")
    compose = provenance.get("compose_inputs_in_order")
    if (
        not isinstance(compose, list)
        or any(not isinstance(row, dict) for row in compose)
        or len(compose) != len(COMPOSE_SOURCE_PATHS) + 3
    ):
        raise RefreshError("INPUT_INVENTORY_MISMATCH:compose_inputs_in_order")
    if [row.get("id") for row in compose[:3]] != ["control", "instance", "role"]:
        raise RefreshError("GENERATED_ARTIFACT_INVENTORY_MISMATCH")
    if any(row.get("kind") != "generated" for row in compose[:3]):
        raise RefreshError("GENERATED_ARTIFACT_INVENTORY_MISMATCH")
    sources = compose[3:]
    if any(row.get("kind") != "source" for row in sources) or [
        row.get("path") for row in sources
    ] != list(COMPOSE_SOURCE_PATHS):
        raise RefreshError("INPUT_INVENTORY_MISMATCH:compose_sources")
    generated = provenance.get("generated_compose_artifacts")
    generated_paths = ["generated/control.yaml", "generated/instance.yaml", "generated/role.yaml"]
    if (
        not isinstance(generated, list)
        or any(not isinstance(row, dict) for row in generated)
        or [row.get("id") for row in generated] != ["control", "instance", "role"]
        or [row.get("path") for row in generated] != generated_paths
    ):
        raise RefreshError("GENERATED_ARTIFACT_INVENTORY_MISMATCH")


def _capture(root: Path, snapshot: Path, paths: set[str], *, after_read=None) -> dict[str, bytes]:
    root = root.absolute()
    try:
        root_info = root.lstat()
    except OSError as exc:
        raise RefreshError("REPOSITORY_ROOT_UNAVAILABLE") from exc
    if not stat.S_ISDIR(root_info.st_mode) or stat.S_ISLNK(root_info.st_mode) or _is_reparse(root_info):
        raise RefreshError("REPOSITORY_ROOT_UNSAFE")
    contents: dict[str, bytes] = {}
    total = 0
    for relative in sorted(paths):
        root_relative = any(
            relative in HASH_GROUPS[group] for group in ROOT_RELATIVE_GROUPS
        )
        read_path = relative if root_relative else f"multifunctional-platform/{relative}"
        captured = _read_stable(root, read_path, after_read=after_read)
        total += len(captured)
        if total > MAX_TOTAL_BYTES:
            raise RefreshError("INPUT_SET_TOO_LARGE")
        contents[relative] = captured
        target = snapshot / read_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(captured)
        if target.read_bytes() != captured:
            raise RefreshError("SNAPSHOT_COPY_MISMATCH")
    expected_snapshot_paths = {
        str((Path(".") / relative).as_posix()) if any(
            relative in HASH_GROUPS[group] for group in ROOT_RELATIVE_GROUPS
        ) else str((Path("multifunctional-platform") / relative).as_posix())
        for relative in paths
    }
    actual_snapshot_paths = {
        p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file()
    }
    if actual_snapshot_paths != expected_snapshot_paths:
        raise RefreshError("SNAPSHOT_INVENTORY_MISMATCH")
    return contents


def _validate_status(manifest: dict) -> dict:
    probe = manifest.get("offline_full_merge_probe")
    acceptance = manifest.get("production_acceptance_compose_inputs")
    if (
        manifest.get("status") != "incomplete"
        or not isinstance(acceptance, dict)
        or acceptance.get("status") != "not_established"
        or not isinstance(probe, dict)
        or probe.get("status") != "rendered_candidate_only_not_production_acceptance"
    ):
        raise RefreshError("MANIFEST_SCOPE_NOT_CANDIDATE")
    return probe


def build_candidate(manifest_bytes: bytes, repository_root: Path, *, after_read=None) -> dict:
    try:
        manifest = json.loads(manifest_bytes, object_pairs_hook=_unique_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RefreshError("MANIFEST_JSON_INVALID") from exc
    if not isinstance(manifest, dict):
        raise RefreshError("MANIFEST_ROOT_INVALID")
    probe = _validate_status(manifest)
    provenance = probe.get("provenance")
    if not isinstance(provenance, dict):
        raise RefreshError("PROVENANCE_INVALID")
    _verify_declared_inventory(provenance, probe)
    paths = {path for group in _expected_paths().values() for path in group}
    with tempfile.TemporaryDirectory(prefix="a22n-candidate-refresh-") as temp_dir:
        captured = _capture(Path(repository_root), Path(temp_dir), paths, after_read=after_read)
    candidate = copy.deepcopy(manifest)
    out_probe = candidate["offline_full_merge_probe"]
    out_provenance = out_probe["provenance"]
    for group, group_paths in HASH_GROUPS.items():
        if group == "runtime_file_inputs":
            out_provenance[group] = [
                {"path": path, "sha256": _sha(captured[path])} for path in group_paths
            ]
            out_probe[group] = copy.deepcopy(out_provenance[group])
            continue
        for row in out_provenance[group]:
            row["sha256"] = _sha(captured[row["path"]])
    for row in out_provenance["compose_inputs_in_order"][3:]:
        row["sha256"] = _sha(captured[row["path"]])
    # All generated/render/effective hashes and the historical VM113 alternate
    # source bundle are preserved verbatim from the input manifest.
    for field in ("generated_compose_artifacts", "effective_config_sha256"):
        if out_provenance[field] != provenance[field]:
            raise RefreshError("GENERATED_HASH_CHANGED")
    if candidate["vm113_source_bundle_probe"] != manifest["vm113_source_bundle_probe"]:
        raise RefreshError("HISTORICAL_VM113_BUNDLE_CHANGED")
    return candidate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--repository-root", type=Path, default=Path.cwd())
    parser.add_argument("--candidate-out", type=Path)
    args = parser.parse_args(argv)
    manifest_path = args.manifest.absolute()
    try:
        manifest_bytes = _read_stable(manifest_path.parent, manifest_path.name)
        candidate = build_candidate(manifest_bytes, args.repository_root)
        encoded = (json.dumps(candidate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if args.candidate_out is None:
            print(encoded.decode("utf-8"), end="")
        else:
            out = args.candidate_out.absolute()
            if out == manifest_path:
                raise RefreshError("CANDIDATE_OVERWRITE_FORBIDDEN")
            out.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
    except RefreshError as exc:
        parser.error(exc.args[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
