"""Publish D11 support evidence from pinned recovery and scoped application facts."""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import stat
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from storage_admission import _input_directory, _parse_read_only_json_bytes, _read_only_json
from storage_coordinated_recovery import OwnerGenerationEvidence, verify_coordinated_recovery
from storage_governance import _ID, _SHA256
from storage_governance_runtime import _identity, _time, validate_runtime_policy
from storage_snapshot_producer import _verify, canonical_json
from storage_snapshot_publish import _read_bytes, _replace_document, _sync_directory
from storage_host_docker_metrics import validate_host_docker_receipt


_APPLICATION_FIELDS = {"schema", "instance_id", "profile", "policy_sha256", "observed_at",
                       "data_class_bytes", "critical_services"}
_PLAN_FIELDS = {"schema", "instance_id", "profile", "required_components", "policy_key_id", "support_key_id",
                "boundary_key_id", "expected_writers"}
_OWNER_PIN_FIELDS = {"authority_key_id", "authority_public_key_sha256", "owner_lock_sha256",
                     "deployment_sha256", "source_runtime_sha256", "restored_runtime_sha256", "sequence_floor"}
_CRITICAL_SERVICES = {"editorial_db", "job_api", "artifact_store", "durable_attempt_journal"}
_HOST_DOCKER_FIELDS = {"schema", "helper_config", "helper_config_sha256"}
_HOST_DOCKER_RECEIPT_NAME = re.compile(r"host-docker-[0-9a-f]{64}\.json\Z")


def issue_storage_support(
    *, inputs: Path, keys: Path, archive: Path, policy_pin: str, plan_pin: str,
    application_pin: str, backup_pin: str, restore_pin: str, boundary_pin: str,
    collector_config_pin: str | None = None, image_digest: str | None = None,
    docker_receipt_name: str | None = None, docker_receipt_pin: str | None = None,
    docker_receipt_nonce: str | None = None,
    clock=lambda: datetime.now(timezone.utc),
) -> dict:
    """Verify all inputs before signing the support envelope used by the snapshot producer."""
    plan, plan_sha = _read_only_json(inputs, "recovery-plan.json")
    if plan_sha != plan_pin:
        raise ValueError("STORAGE_SUPPORT_PLAN_PIN_MISMATCH")
    if not isinstance(plan, dict) or (
        (plan.get("schema"), set(plan))
        not in (("storage-recovery-plan-v2", _PLAN_FIELDS),
                ("storage-recovery-plan-v3", _PLAN_FIELDS | {"owner_generation"}))
    ):
        raise ValueError("STORAGE_SUPPORT_PLAN_INVALID")
    for field in ("required_components", "expected_writers"):
        ids = plan[field]
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 64
                or any(not isinstance(item, str) or not _ID.fullmatch(item) for item in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("STORAGE_SUPPORT_PLAN_INVALID")
    policy, policy_sha = _read_only_json(inputs, "policy.json")
    if policy_sha != policy_pin:
        raise ValueError("STORAGE_SUPPORT_POLICY_PIN_MISMATCH")
    policy_key = serialization.load_pem_public_key(_read_bytes(keys / "policy.pub.pem", 4096))
    _verify(policy, policy_key, plan["policy_key_id"], "STORAGE_SUPPORT_POLICY_SIGNATURE_INVALID")
    now = clock()
    validate_runtime_policy(policy, now=now)
    if (plan["instance_id"], plan["profile"]) != (policy["instance_id"], policy["profile"]):
        raise ValueError("STORAGE_SUPPORT_PLAN_SCOPE_MISMATCH")

    host_docker_enabled = all(value is not None for value in (
        collector_config_pin, image_digest, docker_receipt_name, docker_receipt_pin, docker_receipt_nonce,
    ))
    if any(value is not None for value in (
            collector_config_pin, image_digest, docker_receipt_name, docker_receipt_pin, docker_receipt_nonce
    )) != host_docker_enabled:
        raise ValueError("STORAGE_SUPPORT_DOCKER_ARGUMENTS_INVALID")
    if not host_docker_enabled:
        collector_path = inputs / "collector.json"
        if collector_path.exists():
            try:
                staged_collector, _ = _read_only_json(inputs, "collector.json")
            except (OSError, ValueError):
                raise ValueError("STORAGE_SUPPORT_DOCKER_CONFIG_INVALID") from None
            if (isinstance(staged_collector, dict)
                    and (staged_collector.get("schema") == "storage-collector-config-v2"
                         or "host_docker_receipt" in staged_collector)):
                raise ValueError("STORAGE_SUPPORT_DOCKER_RECEIPT_REQUIRED")
    host_docker_config = None
    helper_config_sha256 = None
    receipt = None
    receipt_sha256 = None
    if host_docker_enabled:
        if (policy["profile"] != "news" or policy["instance_id"] != "news-ru-production-vm113"
                or not isinstance(collector_config_pin, str) or not _SHA256.fullmatch(collector_config_pin)
                or not isinstance(image_digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_digest)
                or not isinstance(docker_receipt_name, str) or not _HOST_DOCKER_RECEIPT_NAME.fullmatch(docker_receipt_name)
                or not isinstance(docker_receipt_pin, str) or not _SHA256.fullmatch(docker_receipt_pin)
                or not isinstance(docker_receipt_nonce, str) or not _SHA256.fullmatch(docker_receipt_nonce)):
            raise ValueError("STORAGE_SUPPORT_DOCKER_ARGUMENTS_INVALID")
        collector_config, collector_sha = _read_only_json(inputs, "collector.json")
        if (collector_sha != collector_config_pin
                or collector_sha != policy["measurement_evidence"]["observer_config_sha256"]
                or not isinstance(collector_config, dict)
                or set(collector_config) != {"schema", "observer_id", "observer_version", "postgres", "components",
                                             "max_entries", "budget_seconds", "policy_key_id", "support_key_id",
                                             "observer_key_id", "host_docker_receipt", "volume_aliases"}
                or collector_config["schema"] != "storage-collector-config-v2"
                or collector_config["policy_key_id"] != plan["policy_key_id"]
                or collector_config["support_key_id"] != plan["support_key_id"]):
            raise ValueError("STORAGE_SUPPORT_DOCKER_CONFIG_PIN_MISMATCH")
        aliases = collector_config["volume_aliases"]
        volume_layout = collector_config["components"].get("volumes") if isinstance(collector_config["components"], dict) else None
        if (not isinstance(aliases, list) or not isinstance(volume_layout, list) or not aliases
                or any(not isinstance(item, dict) for item in volume_layout)
                or {item.get("volume_id") for item in aliases if isinstance(item, dict)}
                != {item.get("volume_id") for item in volume_layout if isinstance(item, dict)}):
            raise ValueError("STORAGE_SUPPORT_VOLUME_ALIASES_INVALID")
        policy_volumes = policy.get("volumes")
        if not isinstance(policy_volumes, list):
            raise ValueError("STORAGE_SUPPORT_VOLUME_ALIASES_INVALID")
        policy_paths = {item["volume_id"]: item["mount_path"] for item in policy_volumes}
        alias_ids, alias_paths = set(), set()
        for alias in aliases:
            observer = alias.get("observer") if isinstance(alias, dict) else None
            if (not isinstance(alias, dict) or set(alias) != {"volume_id", "filesystem_uuid", "policy_mount_path", "observer"}
                    or not isinstance(alias["volume_id"], str) or not _ID.fullmatch(alias["volume_id"])
                    or not isinstance(alias["filesystem_uuid"], str)
                    or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", alias["filesystem_uuid"])
                    or not isinstance(alias["policy_mount_path"], str) or not alias["policy_mount_path"].startswith("/")
                    or ".." in alias["policy_mount_path"].split("/")
                    or not isinstance(observer, dict) or set(observer) != {"mount_path", "mount_root", "device", "consumers"}
                    or alias["volume_id"] in alias_ids or alias["policy_mount_path"] in alias_paths):
                raise ValueError("STORAGE_SUPPORT_VOLUME_ALIASES_INVALID")
            layout_target = next((row for row in volume_layout if row["volume_id"] == alias["volume_id"]), None)
            if (layout_target is None
                    or layout_target != {"volume_id": alias["volume_id"], **observer}
                    or policy_paths.get(alias["volume_id"]) != alias["policy_mount_path"]):
                raise ValueError("STORAGE_SUPPORT_VOLUME_ALIAS_MISMATCH")
            alias_ids.add(alias["volume_id"])
            alias_paths.add(alias["policy_mount_path"])
        host_block = collector_config["host_docker_receipt"]
        if (not isinstance(host_block, dict) or set(host_block) != _HOST_DOCKER_FIELDS
                or host_block["schema"] != "storage-host-docker-observer-config-v1"
                or not isinstance(host_block["helper_config"], dict)
                or host_block["helper_config"].get("schema") not in {
                    "storage-host-docker-config-v1", "storage-host-docker-config-v2"}
                or not isinstance(host_block["helper_config_sha256"], str)
                or not _SHA256.fullmatch(host_block["helper_config_sha256"])
                or hashlib.sha256(canonical_json(host_block["helper_config"])).hexdigest()
                != host_block["helper_config_sha256"]):
            raise ValueError("STORAGE_SUPPORT_DOCKER_CONFIG_INVALID")
        host_docker_config = host_block["helper_config"]
        helper_config_sha256 = host_block["helper_config_sha256"]
        if (not isinstance(policy.get("volumes"), list)
                or sum(1 for volume in policy["volumes"] if isinstance(volume, dict)
                       and volume.get("volume_id") == host_docker_config.get("volume_id")
                       and volume.get("mount_path") == "/srv/editorial-containers") != 1):
            raise ValueError("STORAGE_SUPPORT_DOCKER_VOLUME_MISMATCH")
        receipt_raw = _read_bytes(inputs / docker_receipt_name, 65_536)
        receipt, receipt_sha256 = _parse_read_only_json_bytes(receipt_raw)
        expected_receipt_schema = (
            "storage-host-docker-receipt-v2"
            if host_docker_config["schema"] == "storage-host-docker-config-v2"
            else "storage-host-docker-receipt-v1"
        )
        if (receipt_sha256 != docker_receipt_pin or canonical_json(receipt) != receipt_raw
                or not isinstance(receipt, dict) or receipt.get("schema") != expected_receipt_schema):
            raise ValueError("STORAGE_SUPPORT_DOCKER_RECEIPT_PIN_MISMATCH")
        if image_digest != policy["measurement_evidence"]["observer_image_digest"]:
            raise ValueError("STORAGE_SUPPORT_DOCKER_IMAGE_MISMATCH")

    facts, facts_sha = _read_only_json(inputs, "application.json")
    if facts_sha != application_pin:
        raise ValueError("STORAGE_SUPPORT_APPLICATION_PIN_MISMATCH")
    if (not isinstance(facts, dict) or set(facts) != _APPLICATION_FIELDS
            or facts["schema"] != "storage-application-evidence-v1"
            or (facts["instance_id"], facts["profile"], facts["policy_sha256"])
            != (policy["instance_id"], policy["profile"], policy_pin)):
        raise ValueError("STORAGE_SUPPORT_APPLICATION_SCOPE_MISMATCH")
    observed = _time(facts["observed_at"], "STORAGE_SUPPORT_APPLICATION_TIME_INVALID")
    if not 0 <= (now - observed).total_seconds() <= policy["metric_max_age_seconds"]:
        raise ValueError("STORAGE_SUPPORT_APPLICATION_TIME_INVALID")
    classes, critical = facts["data_class_bytes"], facts["critical_services"]
    if (not isinstance(classes, dict) or set(classes) != {item["class_id"] for item in policy["data_classes"]}
            or any(type(value) is not int or value < 0 for value in classes.values())
            or not isinstance(critical, dict) or set(critical) != _CRITICAL_SERVICES
            or any(value not in ("ready", "not_ready") for value in critical.values())):
        raise ValueError("STORAGE_SUPPORT_APPLICATION_METRICS_INVALID")

    boundary = _read_bytes(inputs / "boundary.json", 1_048_576)
    if hashlib.sha256(boundary).hexdigest() != boundary_pin:
        raise ValueError("STORAGE_SUPPORT_BOUNDARY_PIN_MISMATCH")
    boundary_key = serialization.load_pem_public_key(_read_bytes(keys / "boundary.pub.pem", 4096))
    if not isinstance(boundary_key, Ed25519PublicKey) or boundary_key.public_bytes_raw() == policy_key.public_bytes_raw():
        raise ValueError("STORAGE_SUPPORT_BOUNDARY_KEY_INVALID")
    boundary_key_id = _identity(plan["boundary_key_id"], "STORAGE_SUPPORT_BOUNDARY_KEY_INVALID")
    owner_evidence = None
    if plan["schema"] == "storage-recovery-plan-v3":
        pins = plan["owner_generation"]
        if (not isinstance(pins, dict) or set(pins) != _OWNER_PIN_FIELDS
                or not isinstance(pins["authority_key_id"], str) or not _ID.fullmatch(pins["authority_key_id"])
                or any(not isinstance(pins[field], str) or not _SHA256.fullmatch(pins[field])
                       for field in _OWNER_PIN_FIELDS - {"authority_key_id", "sequence_floor"})
                or type(pins["sequence_floor"]) is not int or pins["sequence_floor"] < 1):
            raise ValueError("STORAGE_SUPPORT_OWNER_PINS_INVALID")
        if pins["authority_public_key_sha256"] == hashlib.sha256(policy_key.public_bytes_raw()).hexdigest():
            raise ValueError("STORAGE_SUPPORT_OWNER_KEY_NOT_INDEPENDENT")
        owner_evidence = OwnerGenerationEvidence(
            source_receipt_bytes=_read_bytes(inputs / "owner-source.json", 256 * 1024),
            restored_receipt_bytes=_read_bytes(inputs / "owner-restored.json", 256 * 1024),
            authority_public_key_bytes=_read_bytes(keys / "owner-generation.pub.pem", 4096),
            **pins,
        )
    recovery = verify_coordinated_recovery(
        boundary_bytes=boundary, boundary_key=boundary_key, boundary_key_id=boundary_key_id,
        expected_writers=set(plan["expected_writers"]),
        backup_bytes=_read_bytes(inputs / "backup.json", 1_048_576),
        restore_bytes=_read_bytes(inputs / "restore.json", 1_048_576),
        instance_id=policy["instance_id"], profile=policy["profile"],
        required_components=set(plan["required_components"]), archive=archive, now=observed,
        owner_generation_evidence=owner_evidence,
    )
    if (recovery["backup_receipt_sha256"], recovery["restore_receipt_sha256"]) != (backup_pin, restore_pin):
        raise ValueError("STORAGE_SUPPORT_RECOVERY_PIN_MISMATCH")
    finished = clock()
    validate_runtime_policy(policy, now=finished)
    if finished < now or (finished - observed).total_seconds() > policy["metric_max_age_seconds"]:
        raise ValueError("STORAGE_SUPPORT_APPLICATION_TIME_INVALID")
    for field, limit in (("last_verified_backup_at", "backup_max_age_seconds"),
                         ("last_restore_test_at", "restore_max_age_seconds")):
        verified = _time(recovery["backup_restore"][field], "STORAGE_SUPPORT_RECOVERY_TIME_INVALID")
        if not 0 <= (finished - verified).total_seconds() <= policy[limit]:
            raise ValueError("STORAGE_SUPPORT_RECOVERY_TIME_INVALID")

    if host_docker_enabled:
        validate_host_docker_receipt(
            receipt, expected_config=host_docker_config, instance_id=policy["instance_id"],
            profile=policy["profile"], helper_config_sha256=helper_config_sha256,
            policy_sha256=policy_pin, collector_config_sha256=collector_config_pin,
            image_digest=image_digest, nonce=docker_receipt_nonce, now=finished,
            max_age_seconds=host_docker_config["max_age_seconds"],
        )
        receipt_observed = _time(receipt["observed_at"], "STORAGE_SUPPORT_DOCKER_RECEIPT_TIME_INVALID")
        if receipt_observed > observed:
            raise ValueError("STORAGE_SUPPORT_DOCKER_RECEIPT_ORDER_INVALID")

    signer_id = _identity(plan["support_key_id"], "STORAGE_SUPPORT_SIGNER_INVALID")
    signer = serialization.load_pem_private_key(_read_bytes(keys / "support.pem", 4096, private=True), None)
    if (not isinstance(signer, Ed25519PrivateKey) or signer.public_key().public_bytes_raw() in
            {policy_key.public_bytes_raw(), boundary_key.public_bytes_raw()}):
        raise ValueError("STORAGE_SUPPORT_SIGNER_INVALID")
    if (owner_evidence is not None
            and hashlib.sha256(signer.public_key().public_bytes_raw()).hexdigest()
            == owner_evidence.authority_public_key_sha256):
        raise ValueError("STORAGE_SUPPORT_OWNER_KEY_NOT_INDEPENDENT")
    evidence = {field: recovery[field] for field in
                ("backup_restore", "backup_receipt_sha256", "restore_receipt_sha256", "boundary_sha256")}
    payload = {**facts, **evidence, "schema": "storage-support-evidence-v2"}
    if host_docker_enabled:
        payload.update({
            "schema": "storage-support-evidence-v3",
            "host_docker": {
                "receipt_sha256": receipt_sha256,
                "helper_config_sha256": helper_config_sha256,
                "receipt": receipt,
            },
        })
    return {**payload, "signature": {"algorithm": "Ed25519", "key_id": signer_id,
                                    "value": base64.b64encode(signer.sign(canonical_json(payload))).decode("ascii")}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "keys", "archive", "output", "policy-pin", "plan-pin",
                 "application-pin", "backup-pin", "restore-pin", "boundary-pin"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--collector-config-pin")
    parser.add_argument("--image-digest")
    parser.add_argument("--docker-receipt-name")
    parser.add_argument("--docker-receipt-pin")
    parser.add_argument("--docker-receipt-nonce")
    args = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        print("STORAGE_SUPPORT_LINUX_REQUIRED", file=sys.stderr)
        return 2
    import fcntl

    try:
        paths = tuple(_input_directory({"EDITORIAL_STORAGE_ADMISSION_INPUT_DIR": item})
                      for item in (args.inputs, args.keys, args.archive, args.output))
        if any(left.is_relative_to(right) for i, left in enumerate(paths)
               for j, right in enumerate(paths) if i != j):
            raise ValueError("STORAGE_SUPPORT_INPUT_SCOPE_INVALID")
        inputs, keys, archive, output = paths
        flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(output / ".support.lock", flags, 0o600), "rb+") as lock:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ValueError("STORAGE_SUPPORT_LOCK_INVALID")
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("STORAGE_SUPPORT_BUSY") from None
            (output / "support.json").unlink(missing_ok=True)
            _sync_directory(output)
            signed = issue_storage_support(
                inputs=inputs, keys=keys, archive=archive,
                policy_pin=args.policy_pin, plan_pin=args.plan_pin, application_pin=args.application_pin,
                backup_pin=args.backup_pin, restore_pin=args.restore_pin, boundary_pin=args.boundary_pin,
                collector_config_pin=args.collector_config_pin, image_digest=args.image_digest,
                docker_receipt_name=args.docker_receipt_name, docker_receipt_pin=args.docker_receipt_pin,
                docker_receipt_nonce=args.docker_receipt_nonce,
            )
            payload = canonical_json(signed)
            _replace_document(output, "support.json", payload)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        message = str(exc)
        print(message if re.fullmatch(r"STORAGE_[A-Z0-9_]+", message) else "STORAGE_SUPPORT_FAILED", file=sys.stderr)
        return 2
    print(hashlib.sha256(payload).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
