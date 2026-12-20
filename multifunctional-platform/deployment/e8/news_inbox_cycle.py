"""VM113: run the existing NEWS inbox importer only for active verified channels."""

import fcntl
import json
import subprocess
import sys
from pathlib import Path

import news_auto_cycle as release
import news_auto_policy as policy

HERE = Path(__file__).resolve().parent

IMAGE = "sha256:6c8f6df0e7a50bb6deaa45f58d4e82f914956598423af06461b184dfd2eaf6df"
GO_IMAGE = "sha256:9d59a4c009f11f296af623623273cee402646ea200f1a3e62d6c125563161728"
POLL = "news-ru-vm113-live-rss-news-poll-worker-1"
NETWORKS = {
    "news-ingest-vm113-private": "9ab33c9992044de40b79d4455397e18294bde7f6f884d91a36ef524c25540010",
    "news-ru-production-vm113_private": "d8e2a0bd0dab2b7ecb48aea33a074cc77ff979412a8fba8c487281e60cc18f45",
    "news-ru-vm113-control-private": "913a19a349992953f4e3be56c86e4680c767a23c0b71a9f5595bf36bacacc3cc",
    "poll-admission-news-ru-production-vm113": "b3941768648c4b5ead811b82c5fcd5286cda54d8994d0c0dbcde7154ed9bbd3e",
}
CONTROL = """
import os,json,psycopg
from news_poll_runner import _read_secret,_pinned_runtime
from news_poll_worker import load_poll_authorization
from news_ingest_reader import active_reader
_pinned_runtime()
with psycopg.connect(_read_secret("EDITORIAL_CONTROL_DSN_FILE")) as db:
    db.execute("SET TRANSACTION READ ONLY")
    record,activation=load_poll_authorization(db,os.environ["EDITORIAL_INSTANCE_ID"])
    result={}
    if activation["state"]=="polling":
        for r in record["config"]["sources"]:
            sid=r["source_id"]
            if r["kind"] in ("max","telegram") and sid in activation["source_ids"]:
                channel=active_reader(record,activation,sid)
                result[sid]=[channel["kind"],channel["url"],channel["external_chat_id"],
                    channel["inbox_reader"]["evidence_hash"],channel["rights"]["status"],
                    "summary" in channel["rights"]["allowed_uses"]]
    print(json.dumps(result))
"""
PROBE = """
import json,psycopg
from news_poll_runner import _read_secret,_pinned_runtime
from news_ingest_reader import READ_VERSIONS
_pinned_runtime()
with psycopg.connect(_read_secret("NEWS_INGEST_READ_DSN_FILE")) as db:
    assert db.execute("show transaction_read_only").fetchone()[0]=="on"
    assert db.execute("select current_user").fetchone()[0]=="news113_inbox_ro"
    assert not db.execute("select bool_or(has_any_column_privilege(current_user,oid,'INSERT,UPDATE') or has_table_privilege(current_user,oid,'DELETE,TRUNCATE')) from pg_class where relnamespace='news_ingest'::regnamespace and relkind='r'").fetchone()[0]
    db.execute("EXPLAIN "+READ_VERSIONS,("probe",0))
    print(json.dumps(dict(db.execute("SELECT platform,count(*) FROM news_ingest.sources WHERE enabled GROUP BY platform").fetchall())))
"""


def inspect(kind, *names):
    return json.loads(subprocess.check_output(["docker", kind, "inspect", *names], timeout=12))


def match(active, registry):
    for sid, binding in active.items():
        n = registry.get(sid)
        policy.require(
            n
            and policy.permitted(n)
            and n["type"] in ("telegram", "max")
            and binding
            == [
                n["type"],
                n["endpoint"],
                n["external_chat_id"],
                n["rights"]["evidence_ref"][7:],
                "verified",
                True,
            ],
            "INBOX_BINDING_CHANGED",
        )


def command(networks, poll, check):
    args = [
        "docker",
        "run",
        "--name",
        "news113-inbox-once",
        "--rm",
        "--pull=never",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--log-driver=none",
        "--pids-limit=48",
        "--cpus=0.5",
        "--memory=256m",
        "--user=10001:10001",
    ]
    for row in networks:
        policy.require(row["Internal"] and NETWORKS[row["Name"]] == row["Id"], "INBOX_NETWORK")
        args.extend(["--network", row["Name"]])
    if check != "control":
        path = HERE / "private" / "read_dsn"
        policy.require(
            path.resolve() == path
            and path.is_file()
            and path.stat().st_uid == 10001
            and path.stat().st_mode & 0o777 == 0o400,
            "READER_SECRET",
        )
        args.extend(
            [
                "--mount",
                f"type=bind,src={path},dst=/run/read_dsn,readonly",
                "-e",
                "NEWS_INGEST_READ_DSN_FILE=/run/read_dsn",
            ]
        )
    if check != "probe":
        env = dict(e.split("=", 1) for e in poll["Config"]["Env"])
        policy.require(
            env["EDITORIAL_INSTANCE_ID"] == policy.INSTANCE
            and env["EDITORIAL_STORAGE_ADMISSION_MODE"] == "required",
            "INBOX_INSTANCE",
        )
        names = {"EDITORIAL_CONTROL_DSN_FILE", "EDITORIAL_INSTANCE_ID"}
        paths = {"/run/secrets/poll_worker_control_dsn"}
        if check == "import":
            names.update(
                k for k in env if k.startswith(("EDITORIAL_STORAGE_", "STORAGE_ADMISSION_"))
            )
            names.update(
                (
                    "EDITORIAL_RAW_ASSET_ROOT",
                    "EDITORIAL_POLL_ADMISSION_ISSUER_TOKEN_FILE",
                    "EDITORIAL_NEWS_DSN_FILE",
                )
            )
            paths.update(
                (
                    "/var/lib/news-raw",
                    "/run/storage-admission",
                    "/run/secrets/news_dsn",
                    "/run/secrets/poll_admission_issuer_token",
                    "/run/secrets/storage_policy_public_key",
                    "/run/secrets/storage_snapshot_public_key",
                )
            )
        for k in names:
            args.extend(["-e", k + "=" + env[k]])
        for dst in paths:
            (m,) = [m for m in poll["Mounts"] if m["Destination"] == dst]
            policy.require(
                m["Type"] == "bind" and m["RW"] == (dst == "/var/lib/news-raw"), "INBOX_MOUNT"
            )
            args.extend(
                [
                    "--mount",
                    f"type=bind,src={m['Source']},dst={dst}" + ("" if m["RW"] else ",readonly"),
                ]
            )
    if check == "import":
        return args + [IMAGE]
    return args + [
        "--entrypoint",
        "/opt/venv/bin/python",
        IMAGE,
        "-B",
        "-c",
        PROBE if check == "probe" else CONTROL,
    ]


def call(networks, poll, mode):
    result = subprocess.run(command(networks, poll, mode), capture_output=True, timeout=240)
    policy.require(result.returncode == 0, "INBOX_" + mode.upper() + "_FAILED")
    if mode == "import":
        return [json.loads(line) for line in result.stdout.splitlines()]
    return json.loads(result.stdout)


def main(mode):
    policy.require(mode in ("inspect", "cycle"), "MODE")
    release.policy = policy
    worker, poll = inspect("container", release.WORKER, POLL)
    policy.require(worker["State"]["Running"] and poll["State"]["Running"], "WORKER_STOPPED")
    networks = inspect("network", *NETWORKS)
    if mode == "inspect":
        print("read only", call(networks[:1], None, "probe"))
    active = call(
        [n for n in networks if n["Name"] == "news-ru-vm113-control-private"], poll, "control"
    )
    if not active:
        print("no_active_readers")
        return
    match(active, release.sources())
    policy.require(worker["Image"] == GO_IMAGE, "INBOX_GO_IMAGE")
    if mode == "cycle":
        outcomes = call(networks, poll, "import")
        print("active", len(active), "imported", sum(o.get("imported", 0) for o in outcomes))
    else:
        print("active", len(active))


if __name__ == "__main__":
    try:
        with release.CYCLE.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            if (
                subprocess.check_output(
                    [
                        "systemctl",
                        "show",
                        "news113-full-checkpoint",
                        "-p",
                        "ActiveState",
                        "--value",
                    ],
                    text=True,
                    timeout=6,
                ).strip()
                == "inactive"
            ):
                main(sys.argv[1])
            else:
                print("checkpoint active")
    except BlockingIOError:
        print("checkpoint active")
    except Exception as exc:
        print(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
        sys.exit(1)
