"""Collect and atomically publish one verified Linux D11 storage observation."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

import psycopg
from cryptography.hazmat.primitives import serialization

from storage_admission import SNAPSHOT_READY_FILE, SNAPSHOT_READY_SCHEMA, _input_directory, _read_only_json
from storage_component_metrics import collect_component_metrics
from storage_governance_runtime import _time
from storage_postgres_metrics import collect_postgres_metrics, connect_postgres_observer
from storage_snapshot_producer import _verify, canonical_json, produce_storage_snapshot
from storage_volume_metrics import collect_volume_metrics


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
_CONFIG_FIELDS = {"schema", "observer_id", "observer_version", "postgres", "components",
                  "max_entries", "budget_seconds", "policy_key_id", "support_key_id", "observer_key_id"}
_PG_FIELDS = {"cluster_id", "system_identifier", "role", "databases", "host", "port", "passfile"}


def _read_bytes(path: Path, maximum: int, *, private: bool = False) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum
                or private and (stat.S_IMODE(metadata.st_mode) & 0o077
                                or metadata.st_uid not in {0, os.geteuid()})):
            raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
        payload = stream.read(maximum + 1)
    if len(payload) > maximum:
        raise ValueError("STORAGE_PUBLISH_INPUT_INVALID")
    return payload


def _postgres_connector(target: dict, key_root: Path):
    if (not isinstance(target, dict) or set(target) != _PG_FIELDS
            or not isinstance(target["cluster_id"], str)
            or not isinstance(target["passfile"], str) or not _NAME.fullmatch(target["passfile"])):
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    passfile = key_root / target["passfile"]
    _read_bytes(passfile, 8192, private=True)
    return partial(connect_postgres_observer, host=target["host"], port=target["port"],
                   role=target["role"], passfile=str(passfile))


def _collect(config: dict, key_root: Path) -> dict:
    layout = config["components"]
    if not isinstance(layout, dict) or "volumes" not in layout:
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    volumes = collect_volume_metrics({"schema": "storage-volume-layout-v1", "volumes": layout["volumes"]})
    components = collect_component_metrics(layout, max_entries=config["max_entries"],
                                           budget_seconds=config["budget_seconds"])
    postgres = []
    seen = set()
    targets = config["postgres"]
    if not isinstance(targets, list) or not 1 <= len(targets) <= 64:
        raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
    for target in targets:
        connect = _postgres_connector(target, key_root)
        if target["cluster_id"] in seen:
            raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
        seen.add(target["cluster_id"])
        postgres.extend(collect_postgres_metrics(
            cluster_id=target["cluster_id"], system_identifier=target["system_identifier"],
            role=target["role"], databases=target["databases"], connect=connect,
        ))
    return {"volumes": volumes, "components": components, "postgres": postgres}


def _sync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _replace_document(directory: Path, filename: str, payload: bytes) -> None:
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".snapshot-", delete=False) as stream:
            path = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(path, directory / filename)
        _sync_directory(directory)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


@contextmanager
def _publication_lock(inputs: Path):
    import fcntl

    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    with os.fdopen(os.open(inputs / ".snapshot.lock", flags, 0o600), "rb+") as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ValueError("STORAGE_PUBLISH_LOCK_INVALID")
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("STORAGE_PUBLISH_BUSY") from None
        yield


def _suspend_publication(inputs: Path) -> None:
    with _publication_lock(inputs):
        (inputs / SNAPSHOT_READY_FILE).unlink(missing_ok=True)
        _sync_directory(inputs)


def publish_snapshot(*, inputs: Path, evidence: Path, keys: Path, policy_pin: str, image_digest: str,
                     boundary_pin: str, support_pin: str) -> str:
    with _publication_lock(inputs):
        # A crash or failure anywhere after this point leaves admission closed.
        (inputs / SNAPSHOT_READY_FILE).unlink(missing_ok=True)
        _sync_directory(inputs)
        config, config_sha = _read_only_json(evidence, "collector.json")
        if (not isinstance(config, dict) or set(config) != _CONFIG_FIELDS
                or config["schema"] != "storage-collector-config-v1"):
            raise ValueError("STORAGE_PUBLISH_CONFIG_INVALID")
        support, support_sha = _read_only_json(evidence, "support.json")
        if support_sha != support_pin:
            raise ValueError("STORAGE_PUBLISH_SUPPORT_PIN_MISMATCH")
        policy_bytes = _read_bytes(inputs / "policy.json", 2 * 1024 * 1024)
        observer_key = serialization.load_pem_private_key(_read_bytes(keys / "observer.pem", 4096, private=True), None)
        snapshot = produce_storage_snapshot(
            policy_bytes=policy_bytes, policy_pin=policy_pin, boundary_pin=boundary_pin, support=support,
            policy_key=serialization.load_pem_public_key(_read_bytes(keys / "policy.pub.pem", 4096)),
            policy_key_id=config["policy_key_id"],
            support_key=serialization.load_pem_public_key(_read_bytes(keys / "support.pub.pem", 4096)),
            support_key_id=config["support_key_id"], observer_key=observer_key, observer_key_id=config["observer_key_id"],
            collector={"observer_id": config["observer_id"], "observer_version": config["observer_version"],
                       "image_digest": image_digest, "config_sha256": config_sha},
            collect=lambda: _collect(config, keys),
        )
        try:
            previous, _ = _read_only_json(inputs, "snapshot.json")
        except ValueError:
            if os.path.lexists(inputs / "snapshot.json"):
                raise ValueError("STORAGE_PUBLISH_PREVIOUS_INVALID") from None
        else:
            _verify(previous, observer_key.public_key(), config["observer_key_id"], "STORAGE_PUBLISH_PREVIOUS_INVALID")
            if any(previous.get(key) != snapshot[key] for key in ("instance_id", "profile", "policy_id")):
                raise ValueError("STORAGE_PUBLISH_PREVIOUS_SCOPE_MISMATCH")
            if (_time(previous.get("observed_at"), "STORAGE_PUBLISH_PREVIOUS_INVALID")
                    > _time(snapshot["observed_at"], "STORAGE_PUBLISH_PREVIOUS_INVALID")
                    or previous["policy_revision"] > snapshot["policy_revision"]):
                raise ValueError("STORAGE_PUBLISH_OLDER_SNAPSHOT")
        if hashlib.sha256(_read_bytes(inputs / "policy.json", 2 * 1024 * 1024)).hexdigest() != policy_pin:
            raise ValueError("STORAGE_PUBLISH_POLICY_CHANGED")
        payload = canonical_json(snapshot)
        _replace_document(inputs, "snapshot.json", payload)
        _replace_document(inputs, SNAPSHOT_READY_FILE, canonical_json({
            "schema": SNAPSHOT_READY_SCHEMA, "snapshot_sha256": hashlib.sha256(payload).hexdigest(),
        }))
        return snapshot["snapshot_id"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True)
    parser.add_argument("--suspend", action="store_true")
    parser.add_argument("--evidence")
    parser.add_argument("--keys")
    parser.add_argument("--policy-pin")
    parser.add_argument("--image-digest")
    parser.add_argument("--boundary-pin")
    parser.add_argument("--support-pin")
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        print("STORAGE_PUBLISH_LINUX_REQUIRED", file=sys.stderr)
        return 2
    try:
        supplied = (args.evidence, args.keys, args.policy_pin, args.image_digest, args.boundary_pin, args.support_pin)
        if args.suspend:
            if any(supplied):
                raise ValueError("STORAGE_PUBLISH_SUSPEND_SCOPE_INVALID")
            inputs = _input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": args.inputs})
            _suspend_publication(inputs)
            print('{"suspended": true}')
            return 0
        if not all(supplied):
            raise ValueError("STORAGE_PUBLISH_ARGUMENTS_REQUIRED")
        inputs, evidence, keys = (
            _input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": path})
            for path in (args.inputs, args.evidence, args.keys)
        )
        if any(left.is_relative_to(right) for left, right in (
                (inputs, evidence), (evidence, inputs), (keys, inputs), (inputs, keys),
                (evidence, keys), (keys, evidence))):
            raise ValueError("STORAGE_PUBLISH_INPUT_SCOPE_INVALID")
        identifier = publish_snapshot(inputs=inputs, evidence=evidence, keys=keys, policy_pin=args.policy_pin,
                                      image_digest=args.image_digest, boundary_pin=args.boundary_pin,
                                      support_pin=args.support_pin)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, psycopg.Error) as exc:
        message = str(exc)
        code = message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_PUBLISH_FAILED"
        print(code, file=sys.stderr)
        return 2
    print(json.dumps({"snapshot_id": identifier, "published": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
