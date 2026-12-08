#!/bin/sh
# VM113 only: PostgreSQL-backed штатный recovery with synthetic Docker targets.
set -eu
mountpoint -q /srv/max-postiz-e1
mode=${1:-default}
root=${E2_A17_ROOT:-/srv/max-postiz-e1/integration}
e2_dir=${E2_A17_E2_DIR:-$root/e2-recovery-daemon}
if [ "$mode" = a17-oom ]; then
    : "${E2_A17_ROOT:?Point to the separate staged read-only E2 fixture copy}"
    : "${E2_A17_CONTROL_SUBNET:?Set a dedicated non-overlapping IPv4 subnet for this test network}"
    : "${E2_A17_DB_SUBNET:?Set a dedicated non-overlapping IPv4 subnet for the disposable database network}"
    run_id=$(date -u +%Y%m%d%H%M%S)-$$
    db_project="maxpostiz-a17-db-$run_id"
    target_project="maxpostiz-a17-target-$run_id"
    test_project="maxpostiz-a17-runner-$run_id"
    control_network="maxpostiz-a17-net-$run_id"
else
    [ "$mode" = default ] || { echo "E2_RECOVERY_FIXTURE_MODE_INVALID" >&2; exit 2; }
    db_project=maxpostiz-e2-recovery-db
    target_project=maxpostiz-e2-supervisor
    test_project=maxpostiz-e2-recovery-loop-test
    control_network=maxpostiz-e2-recovery-control
fi
db_network=${db_project}_fixture
receipt_root=
oom_trigger_root=
a17_overlay=
dc() {
    if [ -n "$a17_overlay" ]; then
        docker compose -f "$root/compose.yaml" -f "$a17_overlay" -p "$db_project" "$@"
    else
        docker compose -f "$root/compose.yaml" -p "$db_project" "$@"
    fi
}
test -r "$root/compose.yaml"
if [ "$mode" = a17-oom ]; then
    test -r "$e2_dir/a17_oom_worker.py"
fi

for project in "$db_project" "$target_project" "$test_project"; do
    test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
done
! docker network inspect "$control_network" >/dev/null 2>&1
receipt_root=$(mktemp -d /run/maxpostiz-e2-receipts.XXXXXX)
chmod 0700 "$receipt_root"
if [ "$mode" = a17-oom ]; then
    oom_trigger_root=$(mktemp -d /run/maxpostiz-e2-a17-trigger.XXXXXX)
    chmod 0700 "$oom_trigger_root"
fi

cleanup() {
    docker ps -aq --filter "label=com.docker.compose.project=$test_project" | xargs -r docker rm -f >/dev/null
    docker ps -aq --filter "label=com.docker.compose.project=$target_project" | xargs -r docker rm -f >/dev/null
    docker network rm "$control_network" >/dev/null 2>&1 || true
    if [ "$mode" = a17-oom ]; then
        dc down --remove-orphans --volumes >/dev/null 2>&1 || true
    else
        dc down --remove-orphans >/dev/null 2>&1 || true
    fi
    case "$receipt_root" in
        /run/maxpostiz-e2-receipts.*) rm -rf -- "$receipt_root" ;;
        *) echo "refusing unexpected receipt path" >&2; exit 1 ;;
    esac
    if [ -n "$oom_trigger_root" ]; then
        case "$oom_trigger_root" in
            /run/maxpostiz-e2-a17-trigger.*) rm -rf -- "$oom_trigger_root" ;;
            *) echo "refusing unexpected trigger path" >&2; exit 1 ;;
        esac
    fi
    if [ -n "$a17_overlay" ]; then
        case "$a17_overlay" in
            /run/maxpostiz-e2-a17-compose.*) rm -f -- "$a17_overlay" ;;
            *) echo "refusing unexpected overlay path" >&2; exit 1 ;;
        esac
    fi
}
trap cleanup EXIT INT TERM

if [ "$mode" = a17-oom ]; then
    a17_overlay=$(mktemp /run/maxpostiz-e2-a17-compose.XXXXXX)
    export E2_A17_DB_NETWORK="$db_network"
    python3 - "$E2_A17_DB_SUBNET" "$E2_A17_CONTROL_SUBNET" "$a17_overlay" <<'PY'
import ipaddress
import json
import subprocess
import sys

db = ipaddress.ip_network(sys.argv[1], strict=True)
control = ipaddress.ip_network(sys.argv[2], strict=True)
if db.version != 4 or control.version != 4 or db.overlaps(control):
    raise SystemExit("E2_A17_NETWORK_SUBNET_INVALID")
ids = subprocess.run(["docker", "network", "ls", "-q"], check=True, capture_output=True,
                     text=True).stdout.split()
if ids:
    networks = json.loads(subprocess.run(["docker", "network", "inspect", *ids], check=True,
                                         capture_output=True, text=True).stdout)
    for network in networks:
        for config in (network.get("IPAM", {}).get("Config") or []):
            subnet = config.get("Subnet")
            if not subnet:
                continue
            existing = ipaddress.ip_network(subnet, strict=False)
            if db.overlaps(existing) or control.overlaps(existing):
                raise SystemExit("E2_A17_NETWORK_SUBNET_OVERLAPS_EXISTING_NETWORK")
with open(sys.argv[3], "w", encoding="utf-8") as stream:
    stream.write("networks:\n  fixture:\n    name: ")
    stream.write(json.dumps(__import__("os").environ["E2_A17_DB_NETWORK"]))
    stream.write("\n    ipam:\n      config:\n        - subnet: ")
    stream.write(json.dumps(str(db)))
    stream.write("\n")
PY
fi

dc up --pull never -d --wait fixture-db
if [ "$mode" = a17-oom ]; then
    docker network create --internal --subnet "$E2_A17_CONTROL_SUBNET" "$control_network" >/dev/null
    oom_memory=67108864
    worker=$(docker run -d --network "$control_network" --label "com.docker.compose.project=$target_project" \
        --health-cmd true --health-interval 1s --restart no --read-only --tmpfs /tmp:rw,noexec,nosuid,size=16m \
        --cap-drop ALL --security-opt no-new-privileges --pids-limit 32 --user 0:0 \
        --memory "$oom_memory" --memory-swap "$oom_memory" \
        --mount type=bind,src="$e2_dir",dst=/e2,readonly \
        --mount type=bind,src="$oom_trigger_root",dst=/oom-trigger \
        --entrypoint /opt/venv/bin/python max-postiz-editorial-e1:0.15.28 /e2/a17_oom_worker.py)
    gateway=$(docker run -d --network "$control_network" --label "com.docker.compose.project=$target_project" \
        --health-cmd true --health-interval 1s --restart no --read-only --tmpfs /tmp:rw,noexec,nosuid,size=16m \
        --cap-drop ALL --security-opt no-new-privileges --pids-limit 32 \
        --memory "$oom_memory" --memory-swap "$oom_memory" --entrypoint /bin/sleep \
        max-postiz-editorial-e1:0.15.28 600)
else
    docker network create --internal "$control_network" >/dev/null
    worker=$(docker run -d --network "$control_network" --label "com.docker.compose.project=$target_project" \
        --health-cmd true --health-interval 1s --restart no --entrypoint /bin/sleep \
        max-postiz-editorial-e1:0.15.28 600)
    gateway=$(docker run -d --network "$control_network" --label "com.docker.compose.project=$target_project" \
        --health-cmd true --health-interval 1s --restart no --entrypoint /bin/sleep \
        max-postiz-editorial-e1:0.15.28 600)
fi
proxy=$(docker run --pull=never -d --network "$control_network" --network-alias maxpostiz-e2-recovery-proxy --name "$target_project-proxy" \
    --label "com.docker.compose.project=$target_project" \
    --mount type=bind,src=/var/run/docker.sock,dst=/var/run/docker.sock \
    -e E2_ALLOWED_CONTAINER_IDS="$worker,$gateway" -e E2_DOCKER_PROJECT="$target_project" \
    -e E2_DOCKER_NETWORK_MODE="$control_network" -e E2_DOCKER_NETWORK_NAME="$control_network" \
    -e E2_DOCKER_RESTART_POLICY=no --health-cmd '/opt/venv/bin/python -c "import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:2375/health\",timeout=2).close()"' \
    --health-interval 1s --health-timeout 3s --health-retries 10 \
    --entrypoint /opt/venv/bin/python max-postiz-recovery-e2:0.15.28 /opt/e2/docker_api_proxy.py)
for _ in $(seq 1 30); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$proxy")" = healthy ] && break
    sleep 1
done
[ "$(docker inspect -f '{{.State.Health.Status}}' "$proxy")" = healthy ]

runner_name=$test_project
if [ "$mode" = a17-oom ]; then
    runner=$(docker run --pull=never -d --network "$db_network" --name "$runner_name" \
        --label "com.docker.compose.project=$test_project" --pid host --cgroupns host --user 0:0 \
        --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop ALL --security-opt no-new-privileges \
        --mount type=bind,src=/sys/fs/cgroup,dst=/sys/fs/cgroup,readonly \
        --mount type=bind,src="$root/inputs",dst=/inputs,readonly \
        --mount type=bind,src="$e2_dir",dst=/e2,readonly \
        --mount type=bind,src="$receipt_root",dst=/e2-receipts \
        --mount type=bind,src="$oom_trigger_root",dst=/oom-trigger \
        --mount type=bind,src="$root/inputs/science/project/migrations",dst=/opt/venv/lib/python3.12/migrations,readonly \
        --mount type=bind,src="$root/inputs/science/project/alembic.ini",dst=/opt/venv/lib/python3.12/alembic.ini,readonly \
        -e PYTHONPATH=/e2:/inputs/science/libs:/inputs/science/project/tests:/inputs/science/project \
        -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 -e TEST_DATABASE_URL=postgresql+psycopg://mobile_test@fixture-db:5432/editorial_mobile_fixture \
        -e E2_DOCKER_HOST=tcp://maxpostiz-e2-recovery-proxy:2375 \
        -e E2_DOCKER_PROJECT="$target_project" -e E2_DOCKER_NETWORK_MODE="$control_network" \
        -e E2_DOCKER_NETWORK_NAME="$control_network" -e E2_DOCKER_RESTART_POLICY=no \
        -e E2_RECOVERY_WORKER_ID="$worker" -e E2_RECOVERY_GATEWAY_ID="$gateway" \
        -e E2_RECOVERY_RECEIPT_ROOT=/e2-receipts -e E2_A17_OOM_MODE=1 \
        -e E2_A17_OOM_TRIGGER=/oom-trigger/go -e "E2_A17_OOM_MEMORY_BYTES=$oom_memory" \
        --entrypoint /bin/sleep max-postiz-recovery-e2-test:1.0.15 600)
else
    runner=$(docker run --pull=never -d --network "$db_network" --name "$runner_name" \
        --label "com.docker.compose.project=$test_project" --pid host --cgroupns host --user 0:0 \
        --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop ALL --security-opt no-new-privileges \
        --mount type=bind,src=/sys/fs/cgroup,dst=/sys/fs/cgroup,readonly \
        --mount type=bind,src="$root/inputs",dst=/inputs,readonly \
        --mount type=bind,src="$e2_dir",dst=/e2,readonly \
        --mount type=bind,src="$receipt_root",dst=/e2-receipts \
        --mount type=bind,src="$root/inputs/science/project/migrations",dst=/opt/venv/lib/python3.12/migrations,readonly \
        --mount type=bind,src="$root/inputs/science/project/alembic.ini",dst=/opt/venv/lib/python3.12/alembic.ini,readonly \
        -e PYTHONPATH=/e2:/inputs/science/libs:/inputs/science/project/tests:/inputs/science/project \
        -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 -e TEST_DATABASE_URL=postgresql+psycopg://mobile_test@fixture-db:5432/editorial_mobile_fixture \
        -e E2_DOCKER_HOST=tcp://maxpostiz-e2-recovery-proxy:2375 \
        -e E2_DOCKER_PROJECT="$target_project" -e E2_DOCKER_NETWORK_MODE="$control_network" \
        -e E2_DOCKER_NETWORK_NAME="$control_network" -e E2_DOCKER_RESTART_POLICY=no \
        -e E2_RECOVERY_WORKER_ID="$worker" -e E2_RECOVERY_GATEWAY_ID="$gateway" \
        -e E2_RECOVERY_RECEIPT_ROOT=/e2-receipts \
        --entrypoint /bin/sleep max-postiz-recovery-e2-test:1.0.15 600)
fi
docker network connect "$control_network" "$runner"
if [ "$mode" = a17-oom ]; then
    docker exec "$runner" /opt/venv/bin/python -m pytest -q -s -p no:cacheprovider -p conftest /e2/test_docker_recovery_daemon_full.py
    printf '%s\n' '{"result":"passed","fixture":"synthetic-disposable-pair","oom":"cgroup-v2-hard-memory-and-swap","transport":"synthetic-timeout-only","publication_performed":false}'
else
    docker exec "$runner" /opt/venv/bin/python -m pytest -q -p no:cacheprovider -p conftest /e2/test_docker_recovery_daemon_full.py
    printf '%s\n' '{"result":"passed","transport":"synthetic-timeout-only","publication_performed":false}'
fi
