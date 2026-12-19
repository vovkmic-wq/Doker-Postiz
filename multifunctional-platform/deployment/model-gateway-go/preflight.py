"""Fail closed unless the only Compose diff is the verified gateway swap."""

import copy
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def command(*args):
    return subprocess.check_output(args, stderr=subprocess.PIPE, timeout=30)


def check(before, after, go_id):
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", go_id), "IMAGE_ID")
    old = before["services"]["model-gateway"]
    require(
        re.fullmatch(r"sha256:[a-f0-9]{64}", old["image"]) and old["image"] != go_id, "ROLLBACK_ID"
    )
    require(
        old["read_only"] is True
        and old["cap_drop"] == ["ALL"]
        and "no-new-privileges:true" in old["security_opt"]
        and old["pull_policy"] == "never"
        and not old.get("privileged"),
        "BOUNDARY",
    )
    require(
        not any(
            old.get(k)
            for k in (
                "ports",
                "network_mode",
                "cap_add",
                "devices",
                "build",
                "pid",
                "ipc",
                "volumes_from",
                "use_api_socket",
            )
        ),
        "EXPOSURE",
    )
    require(
        list(old["networks"]) == ["profile_model"]
        and before["networks"]["profile_model"]["internal"] is True,
        "NETWORK",
    )
    env = old["environment"]
    secrets = {"model_gateway_token", "model_gateway_policy"}
    require(
        {s["source"] for s in old["secrets"]} == secrets and len(old["secrets"]) == 2, "SECRETS"
    )
    for item in old["secrets"]:
        key = item["source"]
        require(
            item.get("target", key) in (key, "/run/secrets/" + key)
            and env[key.upper() + "_FILE"] == "/run/secrets/" + key,
            "SECRET_TARGET",
        )
        require(stat.S_ISREG(os.lstat(before["secrets"][key]["file"]).st_mode), "SECRET_FILE")
    mounts = {"/run/model-upstream": ("MODEL_GATEWAY_UPSTREAM_SOCKET", "llama-router.sock")}
    if "MODEL_GATEWAY_LOCAL_QWEN_SOCKET" in env:
        mounts["/run/local-qwen"] = ("MODEL_GATEWAY_LOCAL_QWEN_SOCKET", "qwen.sock")
    require(
        set(env)
        == {
            "MODEL_GATEWAY_POLICY_FILE",
            "MODEL_GATEWAY_TOKEN_FILE",
            *(item[0] for item in mounts.values()),
        },
        "ENVIRONMENT",
    )
    require(
        len(old["volumes"]) == len(mounts) and {v["target"] for v in old["volumes"]} == set(mounts),
        "BIND_COUNT",
    )
    for row in old["volumes"]:
        target = row["target"]
        key, sock = mounts[target]
        require(
            row["type"] == "bind"
            and row["read_only"] is True
            and row["bind"]["create_host_path"] is False
            and env[key] == target + "/" + sock
            and stat.S_ISSOCK(os.lstat(Path(row["source"]) / sock).st_mode),
            "SOCKET",
        )
    expected = copy.deepcopy(before)
    service = expected["services"]["model-gateway"]
    service.update(image=go_id, entrypoint=["/model-gateway"], command=[], user="10001:10001")
    service["environment"]["NEWS_AGENT_VERSION"] = "0.15.28"
    service["healthcheck"].update(test=["CMD", "/model-gateway", "healthcheck"], timeout="10s")
    require(expected == after, "UNEXPECTED_COMPOSE_DIFF")


def preflight(compose):
    require(compose[:2] == ["docker", "compose"] and len(compose) % 2 == 0, "COMPOSE_ARGS")
    for option, value in zip(compose[2::2], compose[3::2], strict=True):
        require(
            option
            in ("--profile", "-p", "-f", "--env-file", "--project-directory", "--project-name")
            and value
            and not value.startswith("-"),
            "COMPOSE_ARGS",
        )
    go_id = os.environ["NEWS_GO_GATEWAY_ID"]
    overlay = ["-f", str(Path(__file__).with_name("compose.go.yaml").resolve())]

    def render(extra):
        return json.loads(command(*compose, *extra, "config", "--format", "json"))

    original = render([])
    check(original, render(overlay), go_id)
    rollback = original["services"]["model-gateway"]["image"]
    for image in (rollback, go_id):
        info = json.loads(command("docker", "image", "inspect", image))[0]
        require(info["Id"] == image and info["Config"]["User"] == "10001:10001", "IMAGE_CONFIG")
    require(info["Config"]["Entrypoint"] == ["/model-gateway"], "ENTRYPOINT")
    network = original["networks"]["profile_model"]["name"]
    net = json.loads(command("docker", "network", "inspect", network))[0]
    require(net["Internal"] and net["Driver"] == "bridge", "LIVE_NETWORK")
    cid = command(*compose, "ps", "-q", "model-gateway").decode().strip()
    require(re.fullmatch("[a-f0-9]{64}", cid), "SINGLE_GATEWAY")
    live = json.loads(command("docker", "inspect", cid))[0]
    require(
        live["Image"] == rollback
        and live["State"]["Health"]["Status"] == "healthy"
        and not live["HostConfig"]["PortBindings"]
        and list(live["NetworkSettings"]["Networks"]) == [network]
        and live["NetworkSettings"]["Networks"][network]["NetworkID"] == net["Id"],
        "LIVE_BINDING",
    )
    cfg = original["services"]["model-gateway"]
    expected = {v["target"]: v["source"] for v in cfg["volumes"]}
    for item in cfg["secrets"]:
        key = item["source"]
        expected["/run/secrets/" + key] = original["secrets"][key]["file"]
    actual = {}
    for mount in live["Mounts"]:
        if mount["Type"] == "tmpfs" and mount["Destination"] == "/tmp":
            continue
        require(mount["Type"] == "bind" and not mount["RW"], "WRITABLE_MOUNT")
        actual[mount["Destination"]] = mount["Source"]
    require(expected == actual, "MOUNT_DRIFT")
    runtime_env = dict(entry.split("=", 1) for entry in live["Config"]["Env"])
    require(
        {k: v for k, v in runtime_env.items() if k.startswith("MODEL_GATEWAY_")}
        == cfg["environment"],
        "ENV_DRIFT",
    )
    require(
        live["HostConfig"]["ReadonlyRootfs"]
        and not live["HostConfig"]["Privileged"]
        and live["HostConfig"]["CapDrop"] == ["ALL"],
        "LIVE_PRIVILEGES",
    )
    command(
        "docker",
        "exec",
        cid,
        "/opt/venv/bin/python",
        "-IB",
        "-c",
        "import max_postiz_agent as a,importlib.metadata as m;assert a.__version__==m.version('max-postiz-agent')=='0.15.28'",
    )
    return {"rollback": rollback, "candidate": go_id, "network": net["Id"]}


if __name__ == "__main__":
    try:
        print(
            json.dumps(
                preflight(
                    ["docker", "compose", "--profile", "news-production-prepare", *sys.argv[1:]]
                )
            )
        )
    except ValueError as exc:
        sys.exit(str(exc) if str(exc).isupper() else "PREFLIGHT_INVALID")
    except Exception:
        sys.exit("PREFLIGHT_FAILED")
