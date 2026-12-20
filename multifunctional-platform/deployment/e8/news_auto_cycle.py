"""Single VM113 scheduler. Reuse the two verified one-shot transports."""

import fcntl
import hashlib
import json
import runpy
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = Path("/usr/local/libexec")
CYCLE = Path("/srv/max-postiz-e1/news113-renewal-cycle-020986c95f9e/cycle.lock")
WORKER = "news-ru-vm113-live-prepare-news-prepare-1"
PREFLIGHT = "d4be28d4213b09f0daa991b58c7aec69d3c962344788ae7ba798d7b58167f8fb"
SCHEDULE = "053c2d891a989d6daceee97d9b509622625efba32d9496999c6b50f27a9fe6f8"
DISPATCH = "2e4c61edfbaf74b4d39526eb7f6c85e66aa62b19867d89f84e88600830f4d3eb"
IMAGE = "sha256:58af9e30aa55abbcf7eb317d4e932a51f09f6f278fe8a75147ce8f57e2bce011"


def pinned(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError("CHANGED_" + path.name)
    return data.decode()


def context():
    def library(name, digest, end):
        body = pinned(LIB / name, digest).split(end)[0]
        path = HERE / (name + ".py")
        # Installed root-only copies contain declarations, never the main loop.
        pinned(path, hashlib.sha256(body.encode()).hexdigest())
        return runpy.run_path(str(path))

    pre = library("news113-sender-preflight", PREFLIGHT, "ok=True")
    plan = library("news113-schedule", SCHEDULE, "with Path('/srv/")
    pinned(LIB / "news113-dispatch", DISPATCH)
    return pre, plan


def invoke(pre, mode, sources):
    cmd = pre["args"] + ["-i", IMAGE, "-IB", "-c", (HERE / "news_auto_policy.py").read_text(), mode]
    result = subprocess.run(
        cmd, input=json.dumps(sources).encode(), capture_output=True, timeout=60
    )
    if result.returncode:
        reason = result.stdout.decode().strip()
        raise RuntimeError(
            reason if reason.isidentifier() and len(reason) < 80 else "POLICY_FAILED"
        )
    return json.loads(result.stdout)


PROC = Path("/proc")
REGISTRY = "/srv/editorial/config/sources.json"


def worker_binding():
    fmt = "{{.Id}} {{.State.Running}} {{.State.Pid}} {{.State.StartedAt}} {{json .Mounts}}"
    raw = subprocess.check_output(
        ["docker", "inspect", "--type", "container", "--format", fmt, WORKER], timeout=10
    )
    identity, running, pid, started, mounts = raw.decode().split(maxsplit=4)
    policy.require(
        len(identity) == 64 and running == "true" and pid.isdecimal() and int(pid) > 1,
        "REGISTRY_WORKER_INVALID",
    )
    matches = [m for m in json.loads(mounts) if m["Destination"] == REGISTRY]
    policy.require(len(matches) == 1, "REGISTRY_MOUNT_INVALID")
    mount = matches[0]
    host = Path(mount["Source"])
    policy.require(
        mount["Type"] == "bind" and mount["RW"] is False and host.is_absolute(),
        "REGISTRY_MOUNT_INVALID",
    )
    return identity, started, pid, host


def sources():
    binding = worker_binding()
    _, _, pid, host = binding
    view = PROC / pid / "root" / REGISTRY.lstrip("/")
    # Atomic replacement on the host leaves a running single-file bind on the old inode.
    policy.require(view.samefile(host), "REGISTRY_VIEW_CHANGED")
    registry = json.loads(pinned(view, policy.SOURCES))
    policy.require(binding == worker_binding(), "REGISTRY_WORKER_CHANGED")
    policy.require(view.samefile(host), "REGISTRY_VIEW_CHANGED")
    rows = registry["sources"]
    result = {r["id"]: r for r in rows}
    # The SHA-256 pin already binds the full roster, including its length.
    policy.require(bool(rows) and len(result) == len(rows), "REGISTRY_CHANGED")
    return result


def launch(plan, jobs):
    # Existing owner-only scheduler remains unchanged. Only dispatch IDs just
    # returned by our committed transaction can reach these senders.
    folder = plan["folder"]
    policy.require(
        folder.resolve() == folder
        and not folder.stat().st_uid
        and not folder.stat().st_mode & 0o077,
        "DIRECTORY",
    )
    keys = []
    status = plan["submit"](jobs, policy.PINS, folder, keys.append)
    policy.require(status == ["submitted", "submitted"] and len(keys) == 2, "RECONCILE")
    plan["_sync_directory"](folder)
    due = jobs[0][4]
    time.sleep(max(0, due - time.time()))
    policy.require(due <= time.time() < due + 30, "MISSED_SLOT")
    units = ["news113-dispatch@" + key + ".service" for key in keys]
    # Both jobs are queued together. A failure never causes a second send.
    result = subprocess.run(["systemctl", "start", *units], timeout=330, check=False)
    delivered = plan["sql"](
        "select d.id from hub_dispatches d join hub_approvals a on d.approval_id=a.id "
        "where d.state='published' and d.verified and d.attempts=1 "
        "and a.actor='news_ru_auto_v1' and d.due_at>extract(epoch from now())-900"
    )
    confirmed = len(set(delivered.splitlines()) & {job[1] for job in jobs})
    print("verified", confirmed, "of 2", flush=True)
    policy.require(result.returncode == 0 and confirmed == 2, "RECONCILE")


def main(mode):
    policy.require(mode in ("inspect", "cycle", "recover"), "MODE")
    with CYCLE.open("rb") as guard:
        fcntl.flock(guard, fcntl.LOCK_SH | fcntl.LOCK_NB)
        active = subprocess.check_output(
            ["systemctl", "show", "news113-full-checkpoint", "-p", "ActiveState", "--value"],
            text=True,
            timeout=6,
        ).strip()
        policy.require(active == "inactive", "CHECKPOINT")
        pre, plan = context()
        if mode == "recover":
            if (
                plan["sql"](
                    "select count(*) from editorial_control where not paused "
                    "and updated_by='news_ru_auto_v1'"
                )
                == "1"
            ):
                invoke(pre, "close", {})
            return
        if (
            mode == "cycle"
            and plan["sql"](
                "select count(*) from editorial_news.prepare_claims "
                "where state='completed' and created_at>=to_timestamp(1797795178) "
                "and created_at>now()-interval '2 hours'"
            )
            == "0"
        ):
            print("waiting")
            return
        registry = sources()
        inspect = invoke(pre, "inspect", registry)
        print(
            inspect["status"],
            "eligible sources",
            sum(policy.permitted(r) for r in registry.values()),
            flush=True,
        )
        if mode != "cycle" or inspect["status"] != "eligible":
            return
        subprocess.run(
            ["python3", "-IB", str(LIB / "news113-sender-preflight")],
            check=True,
            timeout=135,
            stdout=subprocess.DEVNULL,
        )
        try:
            result = invoke(pre, "apply", sources())
            if result["status"] == "approved":
                launch(plan, result["jobs"])
        finally:
            invoke(pre, "close", {})


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    import news_auto_policy as policy

    try:
        main(sys.argv[1])
    except BlockingIOError:
        print("checkpoint active")
    except Exception as exc:
        print(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
        sys.exit(1)
