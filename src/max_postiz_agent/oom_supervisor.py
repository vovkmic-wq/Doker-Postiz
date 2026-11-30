"""Root controller: stop both local transports and retain a new drain proof.

This is not a delivery receipt. The caller must hold a durable database fence
which prevents new sends and must commit quarantine before restarting either
transport. This module never starts a service, sends a post, or clears a lease.
Run it outside the editorial service/container being drained.
"""

import hashlib
import json
import math
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path

from .config import AgentError, fingerprint, parse_json

UNIT = "max-postiz-editorial.service"
CONTRACT = "transport-pair-drained-v1"
PLAN_CONTRACT = "publication-pair-quarantine-plan-v1"
_HASH = re.compile(r"[a-f0-9]{64}")
_IDENT = re.compile(r"[A-Za-z0-9_-]{1,128}")
_BOOT = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
_MAX_BYTES = 128 * 1024


def _require(value, code="OOM_DRAIN_PROOF_INVALID"):
    if not value:
        raise AgentError(code, 409)


def _require_root():
    _require(os.name == "posix" and os.geteuid() == 0, "OOM_DRAIN_ROOT_REQUIRED")


def _plain(path):
    path = Path(path)
    _require(path.is_absolute() and path.resolve() == path, "OOM_DRAIN_PATH_INVALID")
    for current in (path, *path.parents):
        _require(not current.is_symlink(), "OOM_DRAIN_PATH_INVALID")
    return path


def _trusted(path, directory=False):
    """An editorial-writable parent cannot be the trust root for a receipt."""
    path = _plain(path)
    for current in (path, *path.parents):
        info = current.lstat()
        _require(info.st_uid == 0 and not info.st_mode & 0o022, "OOM_DRAIN_UNTRUSTED_PROOF")
        _require(stat.S_ISDIR(info.st_mode) if current != path or directory
                 else stat.S_ISREG(info.st_mode), "OOM_DRAIN_UNTRUSTED_PROOF")


def _read(path):
    _trusted(path)
    with path.open("rb") as stream:
        raw = stream.read(_MAX_BYTES + 1)
    _require(len(raw) <= _MAX_BYTES, "OOM_DRAIN_PROOF_INVALID")
    try:
        value = parse_json(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as error:
        raise AgentError("OOM_DRAIN_PROOF_INVALID", 409) from error
    _require(isinstance(value, dict))
    return {"receipt": value, "sha256": hashlib.sha256(raw).hexdigest()}


def _write(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True) + "\n").encode()
    _write_bytes(path, raw)


def _write_bytes(path, raw):
    _require(len(raw) <= _MAX_BYTES)
    descriptor, temporary = tempfile.mkstemp(prefix=".drain-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
        if os.name == "posix":
            directory = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _archive(path):
    """Keep exact previous-generation bytes before replacing the current pointer."""
    prior = _read(path)
    raw = path.read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == prior["sha256"])
    archived = path.with_name(path.name + "." + prior["sha256"] + ".history")
    if archived.exists():
        _require(_read(archived)["sha256"] == prior["sha256"])
    else:
        _write_bytes(archived, raw)
    return prior["sha256"]


def _lock_controller(path):
    """The kernel releases this lock on controller death; never unlink its inode."""
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        _trusted(path)
        if os.name == "posix":
            import fcntl
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:  # Local Windows tests exercise the same crash-released file lock.
            import msvcrt
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"0")
            os.lseek(descriptor, 0, os.SEEK_SET)
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        return descriptor
    except OSError:
        os.close(descriptor)
        raise AgentError("OOM_DRAIN_CONTROLLER_BUSY", 409) from None
    except BaseException:
        os.close(descriptor)
        raise


def validate_plan(plan):
    _require(isinstance(plan, dict) and plan.get("contract") == PLAN_CONTRACT)
    _require(isinstance(plan.get("operation_id"), str) and _IDENT.fullmatch(plan["operation_id"]))
    _require(type(plan.get("control_revision")) is int and plan["control_revision"] >= 0)
    for name in ("record_id", "slot_id", "primary_dispatch_id"):
        _require(isinstance(plan.get(name), str) and _IDENT.fullmatch(plan[name]))
    rows = plan.get("dispatches")
    _require(isinstance(rows, list) and 1 <= len(rows) <= 2)
    _require(all(isinstance(row, dict) for row in rows))
    _require(len({r.get("dispatch_id") for r in rows if isinstance(r, dict)}) == len(rows))
    _require([r.get("scope") for r in rows].count("max_browser") == 1)
    _require(len({r.get("scope") for r in rows}) == len(rows))
    for row in rows:
        _require(isinstance(row, dict) and row.get("scope") in {"max_browser", "telegram_api"})
        for name in ("dispatch_id", "variant_id", "target_id"):
            _require(isinstance(row.get(name), str) and _IDENT.fullmatch(row[name]))
        _require(isinstance(row.get("snapshot_hash"), str) and _HASH.fullmatch(row["snapshot_hash"]))
        absent = row.get("journal_absent")
        _require(type(absent) is bool)
        _require(row.get("journal_sha256") is None if absent else
                 isinstance(row.get("journal_sha256"), str) and _HASH.fullmatch(row["journal_sha256"]))
        if row["scope"] == "max_browser":
            _require(row["dispatch_id"] == plan["primary_dispatch_id"])
    return fingerprint(plan)


def _journal_hashes(root, plan):
    root = _plain(root)
    result = {}
    for row in plan["dispatches"]:
        ident = row["dispatch_id"]
        relative = (Path("data/browser-publications") / (ident + ".json") if row["scope"] == "max_browser"
                    else Path("data/telegram-deliveries") / ident / "journal.json")
        path = _plain(root / relative)
        if not path.exists():
            _require(row["journal_absent"], "OOM_DRAIN_JOURNAL_CHANGED")
            result[ident] = None
            continue
        _require(not row["journal_absent"] and path.is_file(), "OOM_DRAIN_JOURNAL_CHANGED")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        _require(digest == row["journal_sha256"], "OOM_DRAIN_JOURNAL_CHANGED")
        result[ident] = digest
    return result


def _gateway_binding(value):
    _require(isinstance(value, dict))
    _require(isinstance(value.get("id"), str) and _HASH.fullmatch(value["id"]))
    _require(isinstance(value.get("image_id"), str)
             and re.fullmatch(r"sha256:[a-f0-9]{64}", value["image_id"]))
    _require(isinstance(value.get("name"), str)
             and re.fullmatch(r"max-postiz-[a-z0-9-]*gateway[a-z0-9-]*", value["name"]))
    return {name: value[name] for name in ("id", "image_id", "name")}


def _container_matches(state, binding):
    _require(all(state.get(k) == v for k, v in binding.items()), "OOM_DRAIN_TRANSPORT_CHANGED")


class SystemSupervisor:
    """Bounded argv-only commands; no arbitrary unit/container or raw inspect."""

    def __init__(self, runner=None):
        _require_root()
        self.runner = runner or subprocess.run
        own = self._membership(os.getpid())
        _require(own != "/system.slice/" + UNIT and not own.startswith("/system.slice/" + UNIT + "/"),
                 "OOM_DRAIN_SELF_STOP_FORBIDDEN")

    def _run(self, argv, timeout=15):
        try:
            result = self.runner(argv, capture_output=True, text=True, encoding="utf-8",
                                 errors="strict", timeout=timeout, check=False,
                                 stdin=subprocess.DEVNULL, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            raise AgentError("OOM_DRAIN_COMMAND_UNCONFIRMED", 503) from None
        _require(result.returncode == 0 and len(result.stdout) <= _MAX_BYTES,
                 "OOM_DRAIN_COMMAND_UNCONFIRMED")
        return result.stdout

    def boot_id(self):
        value = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        _require(_BOOT.fullmatch(value))
        return value

    @staticmethod
    def _membership(pid):
        _require(type(pid) is int and pid > 0)
        rows = [line[3:] for line in Path(f"/proc/{pid}/cgroup").read_text().splitlines()
                if line.startswith("0::")]
        _require(len(rows) == 1 and rows[0].startswith("/") and ".." not in rows[0].split("/"),
                 "OOM_DRAIN_CGROUP_UNAVAILABLE")
        return rows[0]

    def unit(self):
        fields = ["Id", "ActiveState", "SubState", "MainPID", "ControlGroup", "InvocationID", "KillMode", "SendSIGKILL"]
        output = self._run(["/usr/bin/systemctl", "show", UNIT, *["--property=" + field for field in fields]])
        rows = [line.split("=", 1) for line in output.splitlines() if "=" in line]
        _require(len(rows) == len(fields) and {key for key, _ in rows} == set(fields))
        return dict(rows)

    def container(self, ident):
        _require(isinstance(ident, str) and _HASH.fullmatch(ident))
        template = ('{"id":{{json .Id}},"name":{{json .Name}},"image_id":{{json .Image}},'
                    '"running":{{json .State.Running}},"restarting":{{json .State.Restarting}},'
                    '"paused":{{json .State.Paused}},"pid":{{json .State.Pid}},'
                    '"status":{{json .State.Status}},"finished_at":{{json .State.FinishedAt}}}')
        try:
            value = parse_json(self._run(["/usr/bin/docker", "container", "inspect", "--format", template, ident]))
        except (ValueError, TypeError):
            raise AgentError("OOM_DRAIN_PROOF_INVALID", 409) from None
        _require(isinstance(value, dict) and isinstance(value.get("name"), str))
        value["name"] = value["name"].lstrip("/")
        return value

    def container_group(self, state):
        if state.get("running") is not True:
            _require(state.get("pid") == 0 and state.get("restarting") is False)
            return None
        path = self._membership(state["pid"])
        _require(state["id"] in path and path != "/", "OOM_DRAIN_CGROUP_UNAVAILABLE")
        return path

    def group_empty(self, path):
        _require(isinstance(path, str) and path.startswith("/") and path != "/"
                 and ".." not in path.split("/"), "OOM_DRAIN_CGROUP_UNAVAILABLE")
        group = _plain(Path("/sys/fs/cgroup") / path.lstrip("/"))
        if not group.exists():
            return True  # A kernel cgroup cannot be removed while it is populated.
        events = dict(line.split() for line in (group / "cgroup.events").read_text().splitlines())
        return events.get("populated") == "0"

    def stop_gateway(self, ident):
        _require(isinstance(ident, str) and _HASH.fullmatch(ident))
        self._run(["/usr/bin/docker", "container", "stop", "--time", "20", ident], timeout=45)

    def stop_unit(self):
        self._run(["/usr/bin/systemctl", "stop", UNIT], timeout=75)


def _unit_valid(value):
    _require(value.get("Id") == UNIT and value.get("KillMode") == "control-group"
             and value.get("SendSIGKILL") == "yes", "OOM_DRAIN_UNIT_UNSAFE")


def _unit_ended(value):
    # systemd retains failed/failed after a bounded stop kills a stubborn child.
    # This terminal state is useful only with the separate empty-cgroup proof.
    return ((value.get("ActiveState"), value.get("SubState")) in {
        ("inactive", "dead"), ("failed", "failed")} and value.get("MainPID") == "0")


def _stopped(backend, checkpoint):
    _require(backend.boot_id() == checkpoint["boot_id"], "OOM_DRAIN_BOOT_CHANGED")
    unit, container = backend.unit(), backend.container(checkpoint["gateway"]["id"])
    _unit_valid(unit)
    _container_matches(container, checkpoint["gateway"])
    _require(_unit_ended(unit), "OOM_DRAIN_NOT_STOPPED")
    _require(container.get("running") is False and container.get("restarting") is False
             and container.get("paused") is False and container.get("pid") == 0
             and container.get("status") == "exited"
             and isinstance(container.get("finished_at"), str)
             and not container["finished_at"].startswith("0001-"), "OOM_DRAIN_NOT_STOPPED")
    for group in checkpoint["cgroups"]:
        _require(backend.group_empty(group), "OOM_DRAIN_DESCENDANTS_REMAIN")
    return {"systemd": unit, "docker": container, "cgroups_unpopulated": checkpoint["cgroups"]}


def _checkpoint(backend, binding, plan, plan_hash, clock, *, previous=None):
    unit, container = backend.unit(), backend.container(binding["id"])
    _unit_valid(unit)
    _container_matches(container, binding)
    group = backend.container_group(container)
    unit_group = unit.get("ControlGroup") or "/system.slice/" + UNIT
    _require(unit_group == "/system.slice/" + UNIT, "OOM_DRAIN_UNIT_UNSAFE")
    initiated = clock()
    _require(type(initiated) in {int, float} and math.isfinite(initiated) and initiated > 0)
    return {"plan_hash": plan_hash, "plan": plan, "gateway": binding,
            "boot_id": backend.boot_id(), "unit_before": unit, "container_before": container,
            "initiated_at": initiated, "cgroups": [unit_group, *([group] if group else [])],
            "generation": 0 if previous is None else previous["generation"] + 1,
            "previous_checkpoint_sha256": None if previous is None else previous["checkpoint_sha256"],
            "previous_receipt_sha256": None if previous is None else previous["receipt_sha256"]}


def verify_receipt(receipt_dir, plan):
    """Read a root-owned immutable receipt; does not claim external delivery."""
    expected = validate_plan(plan)
    directory = _plain(receipt_dir)
    _trusted(directory, directory=True)
    result = _read(directory / (plan["operation_id"] + ".json"))
    value = result["receipt"]
    saved = _read(directory / (plan["operation_id"] + ".plan.json"))
    checkpoint = saved["receipt"]
    _require(checkpoint.get("plan_hash") == expected and checkpoint.get("plan") == plan
             and value.get("checkpoint_sha256") == saved["sha256"]
             and type(value.get("drain_generation")) is int and value["drain_generation"] >= 0
             and value["drain_generation"] == checkpoint.get("generation")
             and value.get("boot_id") == checkpoint.get("boot_id"))
    _require(value.get("contract") == CONTRACT and value.get("operation_id") == plan["operation_id"]
             and value.get("plan_hash") == expected and value.get("local_execution_ended") is True
             and value.get("external_outcome") == "unknown" and value.get("publication_performed") is False)
    _require(type(value.get("completed_at")) in {int, float} and math.isfinite(value["completed_at"])
             and value["completed_at"] > 0)
    _require(isinstance(value.get("boot_id"), str) and _BOOT.fullmatch(value["boot_id"]))
    entries = value.get("transports")
    _require(isinstance(entries, list) and len(entries) == len(plan["dispatches"]))
    _require(all(isinstance(entry, dict) for entry in entries))
    _require({entry.get("scope") for entry in entries} == {row["scope"] for row in plan["dispatches"]})
    _require(value.get("journal_hashes") == {row["dispatch_id"]: row["journal_sha256"]
                                            for row in plan["dispatches"]})
    groups = value.get("cgroups_unpopulated")
    _require(isinstance(groups, list) and "/system.slice/" + UNIT in groups
             and all(isinstance(group, str) and group.startswith("/") and group != "/"
                     and ".." not in group.split("/") for group in groups))
    for entry in entries:
        unit = entry.get("systemd", {})
        _unit_valid(unit)
        _require(_unit_ended(unit))
        if entry["scope"] == "max_browser":
            container = entry.get("docker", {})
            _gateway_binding(container)
            _require(container.get("running") is False and container.get("restarting") is False
                     and container.get("pid") == 0 and container.get("status") == "exited")
    return result


def drain(plan, *, receipt_dir, gateway, assert_fenced, root=Path("/opt/max-postiz"),
          supervisor=None, runner=None, clock=time.time):
    """Idempotent new cessation proof under the caller's durable no-send fence.

    An existing completed generation never stops transports a second time on
    the same boot. After reboot, an uncommitted operation must obtain a fresh
    positive drain proof and archive its previous generation. A committed
    quarantine is resumed by the caller without replaying this operation.
    """
    _require_root()
    plan_hash = validate_plan(plan)
    binding = _gateway_binding(gateway)
    _require(callable(assert_fenced), "OOM_DRAIN_FENCE_REQUIRED")
    directory = _plain(receipt_dir)
    directory.mkdir(mode=0o755, parents=True, exist_ok=True)
    _trusted(directory, directory=True)
    backend = supervisor or SystemSupervisor(runner=runner)
    path = directory / (plan["operation_id"] + ".json")
    checkpoint_path = directory / (plan["operation_id"] + ".plan.json")
    lock = directory / (plan["operation_id"] + ".lock")
    descriptor = _lock_controller(lock)
    try:
        assert_fenced()
        _journal_hashes(root, plan)
        if checkpoint_path.exists():
            checkpoint = _read(checkpoint_path)["receipt"]
            _require(checkpoint.get("plan_hash") == plan_hash and checkpoint.get("gateway") == binding,
                     "OOM_DRAIN_PLAN_CHANGED")
            if backend.boot_id() != checkpoint["boot_id"]:
                assert_fenced()
                previous = {"generation": checkpoint["generation"],
                            "checkpoint_sha256": _archive(checkpoint_path),
                            "receipt_sha256": _archive(path) if path.exists() else None}
                checkpoint = _checkpoint(backend, binding, plan, plan_hash, clock, previous=previous)
                _write(checkpoint_path, checkpoint)
        else:
            checkpoint = _checkpoint(backend, binding, plan, plan_hash, clock)
            _write(checkpoint_path, checkpoint)
        checkpoint_sha256 = _read(checkpoint_path)["sha256"]
        if path.exists():
            previous_receipt = _read(path)
            if previous_receipt["receipt"].get("checkpoint_sha256") == checkpoint_sha256:
                result = verify_receipt(directory, plan)
                _stopped(backend, checkpoint)
                assert_fenced()
                return result
            _require(previous_receipt["sha256"] == checkpoint.get("previous_receipt_sha256"))
        assert_fenced()
        backend.stop_gateway(binding["id"])
        assert_fenced()
        backend.stop_unit()
        _stopped(backend, checkpoint)
        assert_fenced()
        journals = _journal_hashes(root, plan)
        proof = _stopped(backend, checkpoint)
        completed = clock()
        _require(type(completed) in {int, float} and math.isfinite(completed)
                 and completed >= checkpoint["initiated_at"])
        transports = [{"scope": row["scope"], "systemd": proof["systemd"],
                       **({"docker": proof["docker"]} if row["scope"] == "max_browser" else {})}
                      for row in plan["dispatches"]]
        receipt = {"contract": CONTRACT, "operation_id": plan["operation_id"], "plan_hash": plan_hash,
                   "completed_at": completed, "boot_id": checkpoint["boot_id"], "transports": transports,
                   "drain_generation": checkpoint["generation"], "checkpoint_sha256": checkpoint_sha256,
                   "local_execution_ended": True, "external_outcome": "unknown", "publication_performed": False,
                   "cgroups_unpopulated": proof["cgroups_unpopulated"], "journal_hashes": journals,
                   "before": {"systemd": checkpoint["unit_before"], "docker": checkpoint["container_before"]}}
        _write(path, receipt)
        return verify_receipt(directory, plan)
    finally:
        os.close(descriptor)
