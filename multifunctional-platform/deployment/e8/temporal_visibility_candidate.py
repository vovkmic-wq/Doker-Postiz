"""Rehearse Temporal Elasticsearch visibility recovery on an isolated VM113 candidate.

This runner restores one verified E3 temporal database dump into a new PostgreSQL
container, then lets the exact pinned Temporal auto-setup image initialize a new
Elasticsearch index. It never attaches to an existing E3 container or network.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import tempfile
import time
from typing import Sequence


ROOT = Path("/srv/max-postiz-e1")
DUMP_ROOT = ROOT / "e8-instance-databases.RjNCHRdM"
TEMPORAL_IMAGE = "sha256:2277dbccadde9f01a0ce2376661363e1a77056ee1b940a0be7e3f7c4dac05be1"
POSTGRES_IMAGE = "sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f"
ELASTICSEARCH_IMAGE = "sha256:59cf58dd31db94adca71c93829a25bdd1d031ee80d9816a53880849fa1b706b8"
EXPECTED_DUMP_SHA256 = {
    "recipes": "f1a69ad61deeaea995e7bb8124590c27eef28c88f1a3b74fa1ef0aea751ec287",
    "finance": "dd7a19e525e63e2a1aa0d6ad62a62fde0d3f2b329738df50072a5489260f7fd9",
}
EXPECTED_MAPPING_SHA256 = "a2d174aea9be2246e2fb04ab7a0d9ad5dc03f76f1847004280e3c3f052ac44c2"
VISIBILITY_INDEX = "temporal_visibility_v1_dev"
VISIBILITY_TEMPLATE = "temporal_visibility_v1_template"
MIN_AVAILABLE_KIB = 7 * 1024 * 1024
EXPECTED_DB_COUNTS = {
    "default": {"executions": 0, "current_executions": 0},
    "temporal-system": {"executions": 4, "current_executions": 2},
    "history_nodes": 20,
    "visibility_tasks": 0,
    "transfer_tasks": 0,
}


class CandidateFailure(RuntimeError):
    """Safe, non-sensitive failure class used in receipts."""


def memory_available_kib(meminfo: str) -> int:
    for line in meminfo.splitlines():
        if line.startswith("MemAvailable:"):
            fields = line.split()
            if len(fields) >= 2 and fields[1].isdigit():
                return int(fields[1])
    raise CandidateFailure("MEMAVAILABLE_NOT_FOUND")


def validate_dump(profile: str, dump_path: Path, expected_sha256: str | None = None) -> tuple[Path, str]:
    if profile not in EXPECTED_DUMP_SHA256:
        raise CandidateFailure("PROFILE_NOT_ALLOWED")
    expected_path = DUMP_ROOT / f"{profile}-temporal.dump"
    if dump_path.is_symlink():
        raise CandidateFailure("DUMP_FILE_MODE_INVALID")
    try:
        resolved = dump_path.resolve(strict=True)
    except OSError as exc:
        raise CandidateFailure("DUMP_NOT_FOUND") from exc
    if resolved != expected_path:
        raise CandidateFailure("DUMP_PATH_NOT_PINNED")
    st = resolved.stat()
    if (not resolved.is_file() or resolved.is_symlink()
            or (os.name == "posix" and st.st_mode & 0o077)):
        raise CandidateFailure("DUMP_FILE_MODE_INVALID")
    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    expected = expected_sha256 or EXPECTED_DUMP_SHA256[profile]
    if digest != expected:
        raise CandidateFailure("DUMP_SHA256_MISMATCH")
    return resolved, digest


def build_plan(profile: str, run_id: str, dump_sha256: str) -> dict[str, object]:
    if profile not in EXPECTED_DUMP_SHA256:
        raise CandidateFailure("PROFILE_NOT_ALLOWED")
    if not run_id.isalnum() or len(run_id) != 8:
        raise CandidateFailure("RUN_ID_INVALID")
    project = f"e8vis-{profile}-{run_id.lower()}"
    return {
        "profile": profile,
        "project": project,
        "network": project + "-internal",
        "containers": {
            "postgres": project + "-postgres",
            "elasticsearch": project + "-elasticsearch",
            "temporal": project + "-temporal",
        },
        "volumes": {"postgres": project + "-pgdata", "elasticsearch": project + "-esdata"},
        "images": {
            "postgres": POSTGRES_IMAGE,
            "elasticsearch": ELASTICSEARCH_IMAGE,
            "temporal": TEMPORAL_IMAGE,
        },
        "dump_sha256": dump_sha256,
        "network_internal": True,
        "host_ports": [],
        "connects_to_existing_e3": False,
    }


class Docker:
    def __init__(self, runner=subprocess.run) -> None:
        self.runner = runner

    def _invoke(self, args: Sequence[str], *, timeout: int):
        try:
            return self.runner(
                ["docker", *args], capture_output=True, text=True, timeout=timeout, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            raise CandidateFailure("DOCKER_COMMAND_FAILED") from None

    def run(self, args: Sequence[str], *, timeout: int = 120, check: bool = True) -> str:
        result = self._invoke(args, timeout=timeout)
        if check and result.returncode:
            raise CandidateFailure("DOCKER_COMMAND_FAILED")
        return result.stdout.strip()

    def cleanup(self, args: Sequence[str], *, timeout: int = 30) -> bool:
        """Return command success without suppressing timeout or nonzero status."""
        try:
            return self._invoke(args, timeout=timeout).returncode == 0
        except CandidateFailure:
            return False


def _cleanup_owned_resources(docker: Docker, plan: dict[str, object]) -> list[str]:
    """Remove only resources carrying this run's label, continuing after failures."""
    owner_label = "org.maxpostiz.e8-temporal-candidate-run"
    owner_value = str(plan["owner_value"])
    failures: list[str] = []

    def query(args: Sequence[str], code: str) -> str | None:
        try:
            return docker.run(args, timeout=30)
        except Exception:
            failures.append(code)
            return None

    def remove(args: Sequence[str], code: str) -> None:
        try:
            if not docker.cleanup(args, timeout=30):
                failures.append(code)
        except Exception:
            failures.append(code)

    containers = plan["containers"]
    images = plan["images"]
    owned_names = {name: key for key, name in containers.items()}
    container_ids = query(["ps", "--all", "--quiet", "--filter", f"label={owner_label}={owner_value}"],
                          "CANDIDATE_CONTAINER_INVENTORY_FAILED")
    if container_ids is not None:
        for container_id in container_ids.split():
            raw = query(["inspect", "--format",
                         f'{{{{.Name}}}}|{{{{.Config.Image}}}}|{{{{index .Config.Labels "{owner_label}"}}}}',
                         container_id], "CANDIDATE_CONTAINER_IDENTITY_FAILED")
            if raw is None:
                continue
            parts = raw.split("|")
            name = parts[0].lstrip("/") if len(parts) == 3 else ""
            key = owned_names.get(name)
            if (key is None or parts[1] != images[key] or parts[2] != owner_value):
                failures.append("CANDIDATE_CONTAINER_OWNERSHIP_MISMATCH")
                continue
            remove(["rm", "--force", "--volumes", container_id], "CANDIDATE_CONTAINER_REMOVE_FAILED")

    volumes = plan["volumes"]
    volume_names = query(["volume", "ls", "--quiet", "--filter", f"label={owner_label}={owner_value}"],
                         "CANDIDATE_VOLUME_INVENTORY_FAILED")
    if volume_names is not None:
        for volume in volume_names.split():
            raw = query(["volume", "inspect", "--format",
                         f'{{{{.Name}}}}|{{{{index .Labels "{owner_label}"}}}}', volume],
                        "CANDIDATE_VOLUME_IDENTITY_FAILED")
            if raw is None:
                continue
            parts = raw.split("|")
            if len(parts) != 2 or parts[0] not in volumes.values() or parts[1] != owner_value:
                failures.append("CANDIDATE_VOLUME_OWNERSHIP_MISMATCH")
                continue
            remove(["volume", "rm", volume], "CANDIDATE_VOLUME_REMOVE_FAILED")

    network = str(plan["network"])
    network_ids = query(["network", "ls", "--quiet", "--filter", f"label={owner_label}={owner_value}"],
                        "CANDIDATE_NETWORK_INVENTORY_FAILED")
    if network_ids is not None:
        for network_id in network_ids.split():
            raw = query(["network", "inspect", "--format",
                         f'{{{{.Name}}}}|{{{{index .Labels "{owner_label}"}}}}', network_id],
                        "CANDIDATE_NETWORK_IDENTITY_FAILED")
            if raw is None:
                continue
            parts = raw.split("|")
            if parts != [network, owner_value]:
                failures.append("CANDIDATE_NETWORK_OWNERSHIP_MISMATCH")
                continue
            remove(["network", "rm", network_id], "CANDIDATE_NETWORK_REMOVE_FAILED")
    return failures


def _psql(docker: Docker, postgres: str, sql: str) -> str:
    return docker.run([
        "exec", postgres, "sh", "-lc",
        "psql -X -A -t -F '|' -U \"$POSTGRES_USER\" -d temporal -c " + shlex.quote(sql),
    ], timeout=40)


def database_counts(docker: Docker, postgres: str) -> dict[str, object]:
    sql = (
        "SELECT n.name, "
        "(SELECT count(*) FROM executions e WHERE e.namespace_id=n.id), "
        "(SELECT count(*) FROM current_executions c WHERE c.namespace_id=n.id) "
        "FROM namespaces n WHERE n.name IN ('default','temporal-system') ORDER BY n.name;"
    )
    rows: dict[str, dict[str, int]] = {}
    for line in _psql(docker, postgres, sql).splitlines():
        parts = line.split("|")
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            rows[parts[0]] = {"executions": int(parts[1]), "current_executions": int(parts[2])}
    scalar = _psql(
        docker,
        postgres,
        "SELECT (SELECT count(*) FROM history_node),"
        "(SELECT count(*) FROM visibility_tasks),(SELECT count(*) FROM transfer_tasks);",
    ).split("|")
    if len(scalar) != 3 or not all(x.isdigit() for x in scalar):
        raise CandidateFailure("DATABASE_COUNTS_UNREADABLE")
    result: dict[str, object] = {
        **rows,
        "history_nodes": int(scalar[0]),
        "visibility_tasks": int(scalar[1]),
        "transfer_tasks": int(scalar[2]),
    }
    if result != EXPECTED_DB_COUNTS:
        raise CandidateFailure("DATABASE_COUNTS_DIFFER_FROM_PINNED_BACKUP")
    return result


def _wait(docker: Docker, args: Sequence[str], *, attempts: int, delay: float, code: str) -> None:
    for _ in range(attempts):
        result = docker.run(args, timeout=15, check=False)
        if result == "__OK__":
            return
        time.sleep(delay)
    raise CandidateFailure(code)


def _run_visibility_query(docker: Docker, temporal: str, namespace: str) -> int:
    raw = docker.run([
        "exec", temporal, "temporal", "workflow", "list",
        "--address", "temporal:7233", "--namespace", namespace,
        "--limit", "10", "--command-timeout", "15s", "--output", "json",
    ], timeout=25)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CandidateFailure("VISIBILITY_READ_NOT_JSON") from exc
    if not isinstance(parsed, list):
        raise CandidateFailure("VISIBILITY_READ_NOT_LIST")
    return len(parsed)


def terminated_workflow_fingerprint(
    docker: Docker, temporal: str, *, namespace: str, workflow_id: str, run_id: str,
) -> dict[str, str]:
    """Verify one pinned synthetic execution through both native Temporal read paths."""
    if (not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", workflow_id)
            or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", run_id)):
        raise CandidateFailure("WORKFLOW_RECOVERY_IDENTITY_INVALID")
    endpoint = [
        "--address", "temporal:7233", "--namespace", namespace,
        "--command-timeout", "15s", "--output", "json",
    ]
    history = docker.run([
        "exec", temporal, "temporal", "workflow", "show",
        "--workflow-id", workflow_id, "--run-id", run_id, *endpoint,
    ], timeout=25)
    visibility = docker.run([
        "exec", temporal, "temporal", "workflow", "list",
        "--query", f'WorkflowId = "{workflow_id}" AND RunId = "{run_id}"', "--limit", "2", *endpoint,
    ], timeout=25)
    try:
        history_record, visibility_records = json.loads(history), json.loads(visibility)
        events = history_record["events"]
        record, = visibility_records
        execution = record["execution"]
        if (not isinstance(events, list) or len(events) < 2
                or events[0]["eventType"] != "EVENT_TYPE_WORKFLOW_EXECUTION_STARTED"
                or events[-1]["eventType"] != "EVENT_TYPE_WORKFLOW_EXECUTION_TERMINATED"
                or execution["workflowId"] != workflow_id or execution["runId"] != run_id
                or record["status"] != "WORKFLOW_EXECUTION_STATUS_TERMINATED"):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise CandidateFailure("WORKFLOW_RECOVERY_READBACK_MISMATCH") from None
    return {
        key: hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        for key, value in (("history_sha256", history_record), ("visibility_sha256", visibility_records))
    }


def _sha_mapping(docker: Docker, elasticsearch: str) -> tuple[str, bool]:
    raw = docker.run([
        "exec", elasticsearch, "curl", "--fail", "--silent", "--show-error",
        "http://127.0.0.1:9200/" + VISIBILITY_INDEX + "/_mapping",
    ], timeout=30)
    value = json.loads(raw)
    index = value.get(VISIBILITY_INDEX)
    if not isinstance(index, dict) or not isinstance(index.get("mappings"), dict):
        raise CandidateFailure("VISIBILITY_MAPPING_MISSING")
    mapping_sha = hashlib.sha256(
        json.dumps(index["mappings"], sort_keys=True).encode("utf-8")
    ).hexdigest()
    template_raw = docker.run([
        "exec", elasticsearch, "curl", "--fail", "--silent", "--show-error",
        "http://127.0.0.1:9200/_template/" + VISIBILITY_TEMPLATE,
    ], timeout=30)
    template = json.loads(template_raw)
    return mapping_sha, isinstance(template.get(VISIBILITY_TEMPLATE), dict)


def _write_receipt(path: Path, receipt: dict[str, object]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    os.chmod(temp, 0o600)
    temp.replace(path)
    os.chmod(path, 0o600)


def run_candidate(profile: str, *, root: Path = ROOT, docker: Docker | None = None,
                  available_kib: int | None = None, run_id: str | None = None,
                  expected_dump_sha256: str | None = None) -> dict[str, object]:
    if profile not in EXPECTED_DUMP_SHA256:
        raise CandidateFailure("PROFILE_NOT_ALLOWED")
    if root.resolve() != ROOT:
        raise CandidateFailure("CANDIDATE_ROOT_NOT_PINNED")
    if not os.path.ismount(root):
        raise CandidateFailure("DATA_VOLUME_NOT_MOUNTED")
    free = available_kib if available_kib is not None else memory_available_kib(Path("/proc/meminfo").read_text())
    if free < MIN_AVAILABLE_KIB:
        raise CandidateFailure("MEMORY_GUARD")
    dump, dump_sha = validate_dump(profile, DUMP_ROOT / f"{profile}-temporal.dump", expected_dump_sha256)
    run_id = run_id or secrets.token_hex(4)
    plan = build_plan(profile, run_id, dump_sha)
    # The fixed run_id determines readable Docker names. A fresh owner value
    # prevents a failed/ambiguous create from claiming an earlier same-name run.
    plan["owner_value"] = f"{plan['project']}-{secrets.token_hex(16)}"
    d = docker or Docker()
    for image in plan["images"].values():
        d.run(["image", "inspect", image], timeout=30)

    work = Path(tempfile.mkdtemp(prefix=plan["project"] + "-", dir=root))
    os.chmod(work, 0o700)
    secret = secrets.token_hex(32)
    env_path = work / "candidate.env"
    network = str(plan["network"])
    names = plan["containers"]
    volumes = plan["volumes"]
    owner_label = "org.maxpostiz.e8-temporal-candidate-run"
    result: dict[str, object] = {
        "schema": "e8-temporal-visibility-candidate/v1",
        "state": "failed",
        "profile": profile,
        "plan": plan,
        "stage": "preflight",
    }
    try:
        env_path.write_text(
            "POSTGRES_USER=postiz\n"
            f"POSTGRES_PASSWORD={secret}\n"
            "POSTGRES_DB=temporal\n"
            "POSTGRES_PWD=" + secret + "\n"
            "DB=postgres12\n"
            "DB_PORT=5432\n"
            "POSTGRES_SEEDS=postiz-db\n"
            "ENABLE_ES=true\n"
            "ES_SEEDS=elasticsearch\n"
            "ES_VERSION=v7\n"
            "SKIP_DB_CREATE=true\n"
            "SKIP_SCHEMA_SETUP=false\n",
            encoding="ascii",
        )
        os.chmod(env_path, 0o600)
        d.run(["network", "create", "--internal", "--label", "org.maxpostiz.e8-temporal-candidate=true",
               "--label", f"{owner_label}={plan['owner_value']}", network])
        network_identity = d.run(["network", "inspect", "--format",
                                  f'{{{{.Name}}}}|{{{{index .Labels "{owner_label}"}}}}', network])
        if network_identity != f"{network}|{plan['owner_value']}":
            raise CandidateFailure("CANDIDATE_NETWORK_OWNERSHIP_MISMATCH")
        for volume in volumes.values():
            d.run(["volume", "create", "--label", "org.maxpostiz.e8-temporal-candidate=true",
                   "--label", f"{owner_label}={plan['owner_value']}", volume])
            volume_identity = d.run(["volume", "inspect", "--format",
                                     f'{{{{.Name}}}}|{{{{index .Labels "{owner_label}"}}}}', volume])
            if volume_identity != f"{volume}|{plan['owner_value']}":
                raise CandidateFailure("CANDIDATE_VOLUME_OWNERSHIP_MISMATCH")

        d.run([
            "run", "--detach", "--pull=never", "--name", names["postgres"], "--network", network,
            "--network-alias", "postiz-db", "--memory=384m", "--cpus=0.50",
            "--env-file", str(env_path),
            "--mount", f"type=volume,src={volumes['postgres']},dst=/var/lib/postgresql/data",
            "--mount", f"type=bind,src={dump},dst=/var/lib/postgresql/temporal.dump,readonly",
            "--label", "org.maxpostiz.e8-temporal-candidate=true",
            "--label", f"{owner_label}={plan['owner_value']}", POSTGRES_IMAGE,
        ])
        _wait(d, ["exec", names["postgres"], "sh", "-lc", "pg_isready -U postiz -d temporal >/dev/null 2>&1 && echo __OK__"], attempts=60, delay=2, code="POSTGRES_NOT_READY")

        archive_list = d.run(["exec", names["postgres"], "pg_restore", "--list", "/var/lib/postgresql/temporal.dump"], timeout=30)
        if not archive_list.startswith(";") or "TABLE DATA" not in archive_list:
            raise CandidateFailure("DUMP_ARCHIVE_FORMAT_INVALID")
        d.run([
            "exec", names["postgres"], "pg_restore", "--exit-on-error", "--no-owner", "--no-privileges",
            "--role=postiz", "--username=postiz", "--dbname=temporal", "/var/lib/postgresql/temporal.dump",
        ], timeout=180)
        before_counts = database_counts(d, names["postgres"])

        d.run([
            "run", "--detach", "--pull=never", "--name", names["elasticsearch"], "--network", network,
            "--network-alias", "elasticsearch", "--memory=600m", "--cpus=0.75",
            "-e", "discovery.type=single-node", "-e", "xpack.security.enabled=false",
            "-e", "ES_JAVA_OPTS=-Xms128m -Xmx256m",
            "--mount", f"type=volume,src={volumes['elasticsearch']},dst=/usr/share/elasticsearch/data",
            "--label", "org.maxpostiz.e8-temporal-candidate=true",
            "--label", f"{owner_label}={plan['owner_value']}", ELASTICSEARCH_IMAGE,
        ])
        _wait(d, ["exec", names["elasticsearch"], "sh", "-lc", "curl --fail --silent --max-time 2 http://127.0.0.1:9200/ >/dev/null && echo __OK__"], attempts=90, delay=2, code="ELASTICSEARCH_NOT_READY")

        d.run([
            "run", "--detach", "--pull=never", "--name", names["temporal"], "--network", network,
            "--network-alias", "temporal", "--memory=768m", "--cpus=0.75", "--env-file", str(env_path),
            "--label", "org.maxpostiz.e8-temporal-candidate=true",
            "--label", f"{owner_label}={plan['owner_value']}", TEMPORAL_IMAGE, "autosetup",
        ])
        _wait(d, ["exec", names["temporal"], "sh", "-lc",
                  "temporal operator namespace describe --address temporal:7233 --namespace default >/dev/null 2>&1 && echo __OK__"],
              attempts=120, delay=3, code="TEMPORAL_DEFAULT_NAMESPACE_NOT_READY")

        after_counts = database_counts(d, names["postgres"])
        if after_counts != before_counts:
            raise CandidateFailure("DATABASE_COUNTS_CHANGED_DURING_AUTOSSETUP")
        mapping_sha, template_present = _sha_mapping(d, names["elasticsearch"])
        if mapping_sha != EXPECTED_MAPPING_SHA256 or not template_present:
            raise CandidateFailure("PINNED_TEMPORAL_SCHEMA_MISMATCH")
        default_visible = _run_visibility_query(d, names["temporal"], "default")
        system_visible = _run_visibility_query(d, names["temporal"], "temporal-system")
        result.update({
            "state": "candidate_verified",
            "stage": "complete",
            "source_dump_sha256": dump_sha,
            "db_counts_before_autosetup": before_counts,
            "db_counts_after_autosetup": after_counts,
            "es": {"index": VISIBILITY_INDEX, "mapping_sha256": mapping_sha,
                   "template": VISIBILITY_TEMPLATE, "template_present": template_present},
            "application_reads": {
                "default": {"ok": True, "visible_executions": default_visible},
                "temporal-system": {"ok": True, "visible_executions": system_visible},
            },
            "system_visibility_matches_database": system_visible == EXPECTED_DB_COUNTS["temporal-system"]["executions"],
            "original_profiles_touched": False,
            "external_network": False,
            "host_ports": [],
        })
        return result
    except CandidateFailure as exc:
        result["state"] = "candidate_failed"
        result["failure_code"] = str(exc)
        raise
    finally:
        cleanup_failures = _cleanup_owned_resources(d, plan)
        try:
            env_path.unlink(missing_ok=True)
        except OSError:
            cleanup_failures.append("CANDIDATE_SECRET_FILE_CLEANUP_FAILED")
        try:
            work.rmdir()
        except OSError:
            cleanup_failures.append("CANDIDATE_WORKDIR_CLEANUP_FAILED")
        if cleanup_failures:
            raise CandidateFailure("CANDIDATE_CLEANUP_INCOMPLETE")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=tuple(EXPECTED_DUMP_SHA256))
    parser.add_argument("--plan-only", action="store_true", help="print a pinned plan without creating containers")
    parser.add_argument("--confirm-isolated-candidate", action="store_true",
                        help="required to create only the isolated candidate stack")
    args = parser.parse_args(argv)
    try:
        dump, digest = validate_dump(args.profile, DUMP_ROOT / f"{args.profile}-temporal.dump")
        if args.plan_only:
            print(json.dumps(build_plan(args.profile, "00000000", digest), sort_keys=True))
            return 0
        if not args.confirm_isolated_candidate:
            raise CandidateFailure("ISOLATED_CANDIDATE_CONFIRMATION_REQUIRED")
        run_id = secrets.token_hex(4)
        receipt = run_candidate(args.profile, run_id=run_id)
        receipt_path = ROOT / "e8-visibility-candidates" / f"{receipt['plan']['project']}.json"
        _write_receipt(receipt_path, receipt)
        receipt["receipt_path"] = str(receipt_path)
        print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
        return 0 if receipt["state"] == "candidate_verified" else 1
    except CandidateFailure as exc:
        print(json.dumps({"state": "blocked", "code": str(exc)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
