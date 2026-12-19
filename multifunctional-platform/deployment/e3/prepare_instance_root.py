"""Prepare a synthetic 0.15.28 instance root from the E8-pinned source ZIP."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = REPO_ROOT / "multifunctional-platform/docs/reuse-manifest.json"
E8_SOURCE_BUNDLE = REPO_ROOT / "multifunctional-platform/deployment/e8/source_bundle.py"
INSTANCE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9-]{2,47}$")
OLD_PROJECT_ROOT = "c:/script"
EXPECTED_ROOT_FILES = {"alembic.ini", "TOPIC.md"}
EXPECTED_CONFIG_FILES = {
    "config/app.json", "config/sources.json", "config/publishing.json",
}
EXPECTED_DATA_DIRS = {
    "data/state", "data/media", "data/logs", "data/hourly-articles",
}


class PrepareError(ValueError):
    """Stable failure without source content, credentials or filesystem details."""


def _load_e8_source_bundle():
    spec = importlib.util.spec_from_file_location("e3_e8_source_bundle", E8_SOURCE_BUNDLE)
    if spec is None or spec.loader is None:
        raise PrepareError("E3_E8_PIN_HELPER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        raise PrepareError("E3_E8_PIN_HELPER_UNAVAILABLE") from None
    return module


def _check_runtime_version() -> None:
    try:
        import max_postiz_agent

        distribution = importlib.metadata.version("max-postiz-agent")
    except Exception:
        raise PrepareError("E3_EXACT_01528_RUNTIME_REQUIRED") from None
    if distribution != "0.15.28" or getattr(max_postiz_agent, "__version__", None) != "0.15.28":
        raise PrepareError("E3_EXACT_01528_RUNTIME_REQUIRED")


def _check_manifest(source_bundle: Any) -> None:
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        pinned = manifest["verified_base"]["source_archive_sha256"]
        version = manifest["verified_base"]["package_version"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        raise PrepareError("E3_REUSE_PIN_INVALID") from None
    if pinned != source_bundle.PINNED_SOURCE_SHA256 or version != "0.15.28":
        raise PrepareError("E3_REUSE_PIN_INVALID")


def _is_old_project_path(path_text: str) -> bool:
    normalized = path_text.replace("\\", "/").casefold().rstrip("/")
    return normalized == OLD_PROJECT_ROOT or normalized.startswith(OLD_PROJECT_ROOT + "/")


def _check_target(target: Path, instance_id: str) -> Path:
    if not INSTANCE_ID_PATTERN.fullmatch(instance_id):
        raise PrepareError("E3_INSTANCE_ID_INVALID")
    raw = str(target)
    if _is_old_project_path(raw):
        raise PrepareError("E3_LEGACY_PROJECT_PATH_FORBIDDEN")
    try:
        absolute = target.expanduser().absolute()
        current = absolute
        while current != current.parent:
            if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
                raise PrepareError("E3_OUTPUT_PATH_INVALID")
            current = current.parent
        resolved = absolute.resolve(strict=False)
        if _is_old_project_path(str(resolved)):
            raise PrepareError("E3_LEGACY_PROJECT_PATH_FORBIDDEN")
        if resolved == REPO_ROOT or resolved == Path(resolved.anchor):
            raise PrepareError("E3_OUTPUT_PATH_FORBIDDEN")
        if resolved.exists() and (resolved.is_symlink() or not resolved.is_dir()):
            raise PrepareError("E3_OUTPUT_PATH_INVALID")
        if resolved.exists() and any(resolved.iterdir()):
            raise PrepareError("E3_OUTPUT_NOT_EMPTY")
        if not resolved.exists() and not resolved.parent.exists():
            raise PrepareError("E3_OUTPUT_PARENT_MISSING")
    except OSError:
        raise PrepareError("E3_OUTPUT_PATH_INVALID") from None
    if os.name != "nt" and resolved == Path("/srv/editorial") and not os.path.ismount(resolved):
        raise PrepareError("E3_EDITORIAL_MOUNT_REQUIRED")
    return resolved


def _json_template(files: dict[str, bytes], name: str) -> dict[str, Any]:
    try:
        value = json.loads(files[name].decode("utf-8-sig"))
    except (KeyError, UnicodeError, json.JSONDecodeError):
        raise PrepareError("E3_PINNED_TEMPLATE_INVALID") from None
    if not isinstance(value, dict):
        raise PrepareError("E3_PINNED_TEMPLATE_INVALID")
    return value


def _topic_template(files: dict[str, bytes], instance_id: str) -> bytes:
    temporary: Path | None = None
    try:
        from max_postiz_agent.config import read_topic

        temporary = Path(tempfile.mkdtemp(prefix="e3-topic-check-"))
        (temporary / "schemas").mkdir()
        (temporary / "TOPIC.md").write_bytes(files["TOPIC.md"])
        (temporary / "schemas/topic.schema.json").write_bytes(files["schemas/topic.schema.json"])
        topic = read_topic(temporary)
    except Exception:
        raise PrepareError("E3_PINNED_TOPIC_INVALID") from None
    finally:
        if temporary is not None:
            shutil.rmtree(temporary, ignore_errors=True)
    channels = topic.get("channels") if isinstance(topic, dict) else None
    if not isinstance(channels, list) or not channels or not isinstance(channels[0], dict):
        raise PrepareError("E3_PINNED_TOPIC_INVALID")
    channel = channels[0]
    channel.update({
        "id": instance_id,
        "enabled": False,
        "name": "Синтетический изолированный экземпляр",
        "theme": "Только проверка запуска на синтетических данных.",
        "audience": "Тестовый владелец; внешняя аудитория отсутствует.",
        "include_topics": ["синтетическая проверка"],
        "exclude_topics": ["внешняя публикация"],
        "geography": ["тестовая среда"],
        "input_languages": ["ru"],
        "output_language": "ru",
        "tone": "нейтральный тестовый текст",
        "content_pillars": ["синтетический сценарий"],
        "freshness_hours": 24,
        "publication": {
            "mode": "dry_run", "timezone": "Europe/Moscow", "slots": ["00:00"],
            "max_posts_per_day": 1, "min_gap_minutes": 1440, "max_chars": 3500,
        },
        "quality": {
            "min_relevance": 1.0, "require_source_links": True,
            "allow_full_reposts": False, "review_disputed_facts": True,
        },
        "budget": {"currency": "RUB", "daily_llm_limit": 0, "monthly_growth_limit": 0},
        "growth": {"mode": "plan_only", "allowed_destination_ids": [], "experiments_per_week": 0},
        "monetization": {
            "enabled": False, "models": [], "max_ad_share": 0,
            "require_editor_approval": True,
        },
    })
    topic["schema_version"] = "1.0"
    topic["revision"] = 1
    topic["channels"] = [channel]
    encoded = json.dumps(topic, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    return ("# Синтетический E3 instance-root\n\n"
            "<!-- TOPIC_CONFIG_BEGIN -->\n```json\n").encode() + encoded + (
                "\n```\n<!-- TOPIC_CONFIG_END -->\n").encode()


def _select_and_render(files: dict[str, bytes], instance_id: str) -> dict[str, bytes]:
    selected: dict[str, bytes] = {}
    for name in files:
        if name in {"alembic.ini", "TOPIC.md"}:
            selected[name] = files[name]
        elif name.startswith("migrations/") or name.startswith("schemas/"):
            selected[name] = files[name]
    required = EXPECTED_ROOT_FILES | {
        "migrations/env.py", "schemas/topic.schema.json",
        "schemas/sources.schema.json", "schemas/publishing.schema.json",
    }
    if not required.issubset(selected):
        raise PrepareError("E3_PINNED_RUNTIME_FILES_MISSING")

    app = _json_template(files, "config/app.example.json")
    app["profile"] = "development"
    app["topic_path"] = "TOPIC.md"
    app["sources_path"] = "config/sources.json"
    app["state_dir"] = "data/state"
    app["media_dir"] = "data/media"
    app["logs_dir"] = "data/logs"
    app["opencode"]["adapter_mode"] = "fake"
    app["max"]["adapter_mode"] = "fake"
    app["max"]["webhook_enabled"] = False
    app["video"]["backend"] = "disabled"
    sources = {"schema_version": "1.0", "revision": 1, "sources": []}
    publishing = {"schema_version": "1.0", "postiz": {}, "targets": [], "tasks": []}
    selected.update({
        "config/app.json": json.dumps(app, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"),
        "config/sources.json": json.dumps(sources, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"),
        "config/publishing.json": json.dumps(publishing, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"),
        "TOPIC.md": _topic_template(files, instance_id),
    })
    if any(name.endswith("__pycache__") or "/__pycache__/" in name for name in selected):
        raise PrepareError("E3_RUNTIME_CACHE_FORBIDDEN")
    return selected


def _write_tree(stage: Path, selected: dict[str, bytes]) -> None:
    for relative, content in sorted(selected.items()):
        destination = stage.joinpath(*PurePosixPath(relative).parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(content)
    for relative in sorted(EXPECTED_DATA_DIRS):
        (stage / relative).mkdir(parents=True, exist_ok=False)


def _validate_root(root: Path, instance_id: str, selected: dict[str, bytes]) -> dict[str, Any]:
    _check_runtime_version()
    try:
        from max_postiz_agent.config import Settings, validate_schema

        settings = Settings.load(root)
        publishing = json.loads((root / "config/publishing.json").read_text(encoding="utf-8"))
        validate_schema(root, "publishing.schema.json", publishing)
    except Exception:
        raise PrepareError("E3_01528_ROOT_VALIDATION_FAILED") from None
    if (len(settings.topic["channels"]) != 1
            or settings.topic["channels"][0]["id"] != instance_id
            or settings.topic["channels"][0]["enabled"] is not False
            or settings.sources.get("sources") != []
            or publishing.get("postiz") != {} or publishing.get("targets") != []
            or publishing.get("tasks") != []
            or settings.app["max"].get("adapter_mode") != "fake"
            or settings.app["opencode"].get("adapter_mode") != "fake"):
        raise PrepareError("E3_SAFE_TEMPLATE_INVARIANT_FAILED")
    expected_paths = set(selected)
    actual_paths = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*") if path.is_file()
    }
    if actual_paths != expected_paths:
        raise PrepareError("E3_OUTPUT_FILE_SET_MISMATCH")
    actual_dirs = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*") if path.is_dir()
    }
    expected_dirs = set(EXPECTED_DATA_DIRS) | {
        "config", "data", "migrations", "migrations/versions", "schemas",
    }
    if actual_dirs != expected_dirs:
        raise PrepareError("E3_OUTPUT_DIRECTORY_SET_MISMATCH")
    return {
        "instance_id": instance_id,
        "package_version": "0.15.28",
        "file_count": len(actual_paths),
        "schema_file_count": sum(path.startswith("schemas/") for path in actual_paths),
        "migration_file_count": sum(path.startswith("migrations/") for path in actual_paths),
        "target_count": len(publishing["targets"]),
        "source_count": len(settings.sources["sources"]),
        "state": "verified",
    }


def _publish_stage(stage: Path, output: Path, output_preexisted: bool) -> None:
    if not output_preexisted:
        os.rename(stage, output)
        return
    moved: list[Path] = []
    try:
        if any(child != stage for child in output.iterdir()):
            raise PrepareError("E3_OUTPUT_NOT_EMPTY")
        for child in sorted(stage.iterdir(), key=lambda item: item.name):
            destination = output / child.name
            os.rename(child, destination)
            moved.append(destination)
        stage.rmdir()
    except Exception:
        for path in reversed(moved):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                try:
                    path.unlink()
                except OSError:
                    pass
        raise


def prepare_instance_root(instance_id: str, target: Path) -> dict[str, Any]:
    source_bundle = _load_e8_source_bundle()
    _check_runtime_version()
    _check_manifest(source_bundle)
    output = _check_target(Path(target), instance_id)
    source_archive = REPO_ROOT / source_bundle.PINNED_SOURCE_RELATIVE
    try:
        files, archive_sha = source_bundle._zip_source(source_archive)
    except Exception:
        raise PrepareError("E3_PINNED_SOURCE_REJECTED") from None
    if archive_sha != source_bundle.PINNED_SOURCE_SHA256:
        raise PrepareError("E3_PINNED_SOURCE_HASH_MISMATCH")
    selected = _select_and_render(files, instance_id)
    parent = output.parent
    target_was_empty = output.exists()
    stage_parent = output if target_was_empty else parent
    temporary = Path(tempfile.mkdtemp(prefix=f".{output.name}.e3-{instance_id}-", dir=stage_parent))
    try:
        _write_tree(temporary, selected)
        receipt = _validate_root(temporary, instance_id, selected)
        receipt["source_archive_sha256"] = archive_sha
        _publish_stage(temporary, output, target_was_empty)
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        if isinstance(sys.exc_info()[1], PrepareError):
            raise
        raise PrepareError("E3_INSTANCE_ROOT_PREPARATION_FAILED") from None
    receipt["root"] = str(output)
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance-id", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output is None:
        if os.name == "nt":
            parent = REPO_ROOT / "data/platform-e3/instance-roots"
            try:
                parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                print(json.dumps({"schema": "e3-instance-root/v1", "state": "failed",
                                  "code": "E3_OUTPUT_PARENT_CREATE_FAILED"},
                                 sort_keys=True, separators=(",", ":")))
                return 1
            output = parent / args.instance_id
        else:
            output = Path("/srv/editorial")
    else:
        output = args.output
    try:
        result = prepare_instance_root(args.instance_id, output)
    except PrepareError as exc:
        print(json.dumps({"schema": "e3-instance-root/v1", "state": "failed", "code": str(exc)},
                         sort_keys=True, separators=(",", ":")))
        return 1
    print(json.dumps({"schema": "e3-instance-root/v1", **result}, sort_keys=True,
                     separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
