"""Verify an archived NEWS checkpoint in isolated, local restore targets."""

from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import io
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from check_e3_search_restore import INDEX, api
from checkpoint_docker_binding import build_local_docker_cli
from checkpoint_postgres_artifact import verify_postgres_logical_restore
from volume_checkpoint import inventory, restore_archive


FILES = ("hourly-articles", "logs", "media", "state", "uploads", "elastic-repo")
DATABASES = {"news": ("news-0",), "control": ("control-0",), "postiz": ("postiz-0", "postiz-1")}
COMPONENTS = frozenset((*FILES, "redis", *(f"{group}-roles" for group in DATABASES),
                        *(name for names in DATABASES.values() for name in names)))
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
_SHA = re.compile(r"[0-9a-f]{64}")
_PG_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")
_RESTRICT_KEY = "--restrict-key=VM113CheckpointFingerprintV1"


@dataclass(frozen=True)
class PostgresRestoreTarget:
    image: str
    admin: str
    databases: tuple[str, ...]


@dataclass(frozen=True)
class RestoreReceipts:
    archive: Path
    backup: bytes
    receipt: bytes


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _ready_for_restore():
    pressure = dict(
        (row.split()[0], float(row.split()[1].removeprefix("avg10=")))
        for row in Path("/proc/pressure/io").read_text().splitlines()
    )
    memory = next(int(row.split()[1]) for row in Path("/proc/meminfo").read_text().splitlines()
                  if row.startswith("MemAvailable:"))
    if pressure["some"] >= 30 or pressure["full"] >= 20 or memory <= 2 * 1024 * 1024:
        raise ValueError("STORAGE_RESTORE_RESOURCE_PRESSURE")


def _wait_for(check, *, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except subprocess.CalledProcessError:
            pass
        time.sleep(1)
    raise ValueError("STORAGE_RESTORE_TARGET_NOT_READY")


@contextmanager
def _container(docker, image, flags, command, *, memory):
    name = "news-checkpoint-restore-" + uuid4().hex
    label = "local.codex.news-checkpoint=" + name
    args = ["run", "--rm", "--pull", "never", "--network", "none", "--memory", memory,
            "--memory-swap", memory, "--security-opt", "no-new-privileges",
            "--name", name, "--label", label, "-d", *flags, image, *command]
    try:
        cid = docker(*args).decode().strip()
        if not _SHA.fullmatch(cid):
            raise ValueError("STORAGE_RESTORE_CONTAINER_ID_INVALID")
        yield cid
    finally:
        # A failed run can still leave a container. Remove only this labelled instance.
        bound = docker("ps", "-aq", "--no-trunc", "--filter", f"label={label}").decode().splitlines()
        if len(bound) > 1 or any(not _SHA.fullmatch(value) for value in bound):
            raise ValueError("STORAGE_RESTORE_CONTAINER_CLEANUP_UNVERIFIED")
        if bound:
            docker("rm", "-f", "-v", bound[0])


def _read_capture(archive, expected_sha, instance_id):
    receipt = archive / "capture.json"
    if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("STORAGE_RESTORE_CAPTURE_PIN_MISMATCH")
    raw = receipt.read_bytes()
    if sha256(raw).hexdigest() != expected_sha:
        raise ValueError("STORAGE_RESTORE_CAPTURE_PIN_MISMATCH")
    capture = json.loads(raw)
    if (capture["schema"] != "storage-checkpoint-capture-evidence-v2"
            or capture["state"] != "captured_unsigned" or capture["profile"] != "news"
            or capture["checkpoint_id"] != archive.name or capture["instance_id"] != instance_id):
        raise ValueError("STORAGE_RESTORE_CAPTURE_SCOPE_MISMATCH")
    rows = capture["captures"]
    facts = {row["component_id"]: row["facts"]["facts"] for row in rows}
    if set(facts) != COMPONENTS or len(rows) != len(COMPONENTS):
        raise ValueError("STORAGE_RESTORE_COMPONENT_SCOPE_MISMATCH")
    expected_checks = [
        {"component_id": row["component_id"], "phase": phase, "checked_at": row[key]}
        for row in rows
        for phase, key in (("before", "started_at"), ("after", "finished_at"))
    ]
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}", capture["fence_id"])
            or capture["quiescence_checks"] != expected_checks):
        raise ValueError("STORAGE_RESTORE_CAPTURE_FENCE_MISMATCH")
    paths = {}
    for component, detail in facts.items():
        name = detail["artifact"]
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,200}", name):
            raise ValueError("STORAGE_RESTORE_ARTIFACT_PATH_INVALID")
        path = archive / name
        if (path.is_symlink() or not path.is_file() or path in paths.values()
                or path.stat().st_size != detail["byte_length"]
                or _digest(path) != detail["artifact_sha256"]):
            raise ValueError("STORAGE_RESTORE_ARTIFACT_MISMATCH")
        paths[component] = path
    return capture, facts, paths


def _roles_content(raw):
    # pg_dumpall uses a fresh restrict key unless one was given to the capture tool.
    return tuple(line for line in raw.splitlines()
                 if not line.startswith((b"\\restrict ", b"\\unrestrict ")))


def _restore_postgres(docker, target, group, facts, paths, progress):
    flags = ["--tmpfs", "/var/lib/postgresql/data:rw,size=768m",
             "-e", "POSTGRES_DB=postgres", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
             "-e", f"POSTGRES_USER={target.admin}"]
    with _container(docker, target.image, flags, ["postgres", "-c", "listen_addresses="], memory="1024m") as cid:
        def ready():
            docker("exec", cid, "sh", "-ec",
                   'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U "$POSTGRES_USER" -d postgres')
            return True

        _wait_for(ready)
        roles = paths[f"{group}-roles"].read_bytes()
        create_admin = f"CREATE ROLE {target.admin};".encode()
        lines = roles.splitlines()
        if lines.count(create_admin) != 1:
            raise ValueError("STORAGE_RESTORE_ROLE_BOOTSTRAP_MISMATCH")
        bootstrap = b"\n".join(line for line in lines if line != create_admin) + b"\n"
        docker("exec", "-i", cid, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1",
               "-U", target.admin, "-d", "postgres", payload=bootstrap)
        actual = docker("exec", cid, "pg_dumpall", "--roles-only", "--no-role-passwords", "-U", target.admin)
        if _roles_content(actual) != _roles_content(roles):
            raise ValueError("STORAGE_RESTORE_POSTGRES_ROLES_MISMATCH")
        progress[f"{group}-roles"] = facts[f"{group}-roles"]["artifact_sha256"]
        for component, database in zip(DATABASES[group], target.databases, strict=True):
            with paths[component].open("rb") as archive:
                docker("exec", "-i", cid, "pg_restore", "--create", "--exit-on-error",
                       "-U", target.admin, "-d", "postgres", input_stream=archive)
                archive.seek(0)
                source_sql = docker("exec", "-i", cid, "pg_restore", "--create", _RESTRICT_KEY,
                                    "-f", "-", input_stream=archive)
            restored_sql = docker("exec", cid, "pg_dump", "--create", _RESTRICT_KEY,
                                  "-U", target.admin, "--", database)
            checked = verify_postgres_logical_restore(
                archive_sql=source_sql, restored_sql=restored_sql,
                source_fingerprint_sha256=facts[component]["source_fingerprint_sha256"],
            )
            progress[component] = checked["source_fingerprint_sha256"]


def _restore_redis(docker, image, artifact):
    flags = ["--read-only", "--tmpfs", "/data:rw,size=32m", "--entrypoint", "sh",
             "--mount", f"type=bind,src={artifact},dst=/in.rdb,readonly"]
    command = ["-ec", 'cp /in.rdb /data/dump.rdb && exec redis-server --dir /data --save "" '
                      '--appendonly no --bind 127.0.0.1']
    with _container(docker, image, flags, command, memory="128m") as cid:
        _wait_for(lambda: b"DB loaded from disk" in docker("logs", cid))
        if (docker("exec", cid, "redis-cli", "PING").strip() != b"PONG"
                or not docker("exec", cid, "redis-cli", "dbsize").strip().isdigit()):
            raise ValueError("STORAGE_RESTORE_REDIS_READBACK_FAILED")


def _restore_search(docker, cli, image, repo, detail):
    snapshot = detail["snapshot"]
    if not _ID.fullmatch(snapshot) or detail["index"] != INDEX:
        raise ValueError("STORAGE_RESTORE_SEARCH_SCOPE_MISMATCH")
    for entry in (repo, *repo.rglob("*")):
        entry.chmod(0o755 if entry.is_dir() else 0o644)
    flags = ["--cpus", "0.75", "-e", "discovery.type=single-node", "-e", "xpack.security.enabled=false",
             "-e", "ES_JAVA_OPTS=-Xms128m -Xmx256m", "-e", "path.repo=/snapshot",
             "--mount", f"type=bind,src={repo},dst=/snapshot,readonly"]
    with _container(docker, image, flags, [], memory="700m") as cid:
        def request(path, **kwargs):
            return api(cid, path, docker_cli=cli, **kwargs)

        _wait_for(lambda: request("_cluster/health?wait_for_status=yellow&timeout=2s")["status"]
                  in {"yellow", "green"}, timeout=90)
        if INDEX in request("_alias"):
            raise ValueError("STORAGE_RESTORE_SEARCH_TARGET_NOT_EMPTY")
        request("_snapshot/rehearsal", method="PUT",
                body={"type": "fs", "settings": {"location": "/snapshot", "readonly": True}})
        rows = request(f"_snapshot/rehearsal/{snapshot}")["snapshots"]
        if (len(rows) != 1 or rows[0]["uuid"] != detail["snapshot_uuid"]
                or rows[0]["state"] != "SUCCESS" or rows[0]["indices"] != [INDEX]
                or rows[0]["shards"]["successful"] != detail["successful_shards"]
                or rows[0]["shards"]["failed"] != 0):
            raise ValueError("STORAGE_RESTORE_SEARCH_SNAPSHOT_MISMATCH")
        restored = request(f"_snapshot/rehearsal/{snapshot}/_restore?wait_for_completion=true", method="POST",
                           body={"indices": INDEX, "include_global_state": False})["snapshot"]
        count = request(INDEX + "/_count")["count"]
        if (restored["indices"] != [INDEX] or restored["shards"]["failed"] != 0
                or restored["shards"]["successful"] != detail["successful_shards"]
                or type(count) is not int or count < 0):
            raise ValueError("STORAGE_RESTORE_SEARCH_READBACK_FAILED")


def restore_news_checkpoint(*, archive: Path, capture_sha256: str, scratch: Path, instance_id: str,
                            postgres: dict[str, PostgresRestoreTarget], redis_image: str, search_image: str,
                            paused: bool, clock=lambda: datetime.now(timezone.utc), run=None) -> RestoreReceipts:
    """Run on VM113 against an exact archive and independently pinned local image IDs."""
    if (paused is not True or not _ID.fullmatch(instance_id) or not _SHA.fullmatch(capture_sha256)
            or any(not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir()
                   or "," in str(path) for path in (archive, scratch))
            or not archive.parent.is_mount() or scratch.is_relative_to(archive)
            or not _ID.fullmatch(archive.name) or postgres.keys() != DATABASES.keys()):
        raise ValueError("STORAGE_RESTORE_SCOPE_INVALID")
    images = [redis_image, search_image]
    for group, target in postgres.items():
        if (not _PG_NAME.fullmatch(target.admin) or len(target.databases) != len(DATABASES[group])
                or len(set(target.databases)) != len(target.databases)
                or any(not _PG_NAME.fullmatch(name) or name in {"postgres", "template0", "template1"}
                       for name in target.databases)):
            raise ValueError("STORAGE_RESTORE_DATABASE_SCOPE_INVALID")
        images.append(target.image)
    if any(not re.fullmatch(r"sha256:[0-9a-f]{64}", image) for image in images):
        raise ValueError("STORAGE_RESTORE_IMAGE_PIN_INVALID")
    cli = build_local_docker_cli(run=run)

    def docker(*args, payload=None, input_stream=None):
        options = {"stdin": input_stream} if input_stream is not None else {"input": payload}
        result = cli(["docker", *args], capture_output=True, check=True, timeout=180, **options)
        return result.stdout + result.stderr if args[0] == "logs" else result.stdout

    _ready_for_restore()
    capture, facts, paths = _read_capture(archive, capture_sha256, instance_id)
    verified = {}
    for group, target in postgres.items():
        _ready_for_restore()
        _restore_postgres(docker, target, group, facts, paths, verified)
    _ready_for_restore()
    _restore_redis(docker, redis_image, paths["redis"])
    verified["redis"] = facts["redis"]["artifact_sha256"]
    for component in FILES:
        _ready_for_restore()
        with TemporaryDirectory(prefix="news-restore-", dir=scratch) as work:
            target = Path(work) / "volume"
            target.mkdir()
            with redirect_stdout(io.StringIO()):
                restore_archive(paths[component], target)
            observed = inventory(target)
            digest = sha256(_encoded(observed)).hexdigest()
            if (digest != facts[component]["source_inventory_sha256"]
                    or len(observed) != facts[component]["source_entry_count"]):
                raise ValueError("STORAGE_RESTORE_VOLUME_INVENTORY_MISMATCH")
            if component == "elastic-repo":
                _restore_search(docker, cli, search_image, target, facts[component])
            verified[component] = digest
    if _digest(archive / "capture.json") != capture_sha256 or any(
        _digest(paths[key]) != facts[key]["artifact_sha256"] for key in COMPONENTS
    ):
        raise ValueError("STORAGE_RESTORE_CAPTURE_CHANGED")
    closed_at = capture["capture_interval"]["closed_at"]
    closed = datetime.fromisoformat(closed_at.replace("Z", "+00:00"))
    restored_at = clock()
    if closed.utcoffset() is None or restored_at.utcoffset() is None or restored_at < closed:
        raise ValueError("STORAGE_RESTORE_TIMESTAMP_INVALID")
    scope = dict(instance_id=instance_id, profile="news", checkpoint_id=archive.name)
    backup = _encoded(dict(
        **scope, schema="storage-backup-receipt-v1", state="verified",
        verified_at=closed_at,
        components=[dict(component_id=key, artifact=paths[key].name, byte_length=facts[key]["byte_length"],
                         sha256=facts[key]["artifact_sha256"], source_fingerprint_sha256=verified[key])
                    for key in sorted(COMPONENTS)],
    ))
    receipt = _encoded(dict(
        **scope, schema="storage-restore-receipt-v1", state="passed", backup_receipt_sha256=sha256(backup).hexdigest(),
        isolated=True, paused=True, verified_at=restored_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        components=[dict(component_id=key, restored_fingerprint_sha256=verified[key]) for key in sorted(COMPONENTS)],
    ))
    return RestoreReceipts(archive=archive, backup=backup, receipt=receipt)
