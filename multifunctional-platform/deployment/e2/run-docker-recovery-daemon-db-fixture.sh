#!/bin/sh
# VM113 only: PostgreSQL-backed штатный recovery with synthetic Docker targets.
set -eu
mountpoint -q /srv/max-postiz-e1
root=/srv/max-postiz-e1/integration
e2_dir="$root/e2-recovery-daemon"
db_project=maxpostiz-e2-recovery-db
target_project=maxpostiz-e2-supervisor
test_project=maxpostiz-e2-recovery-loop-test
control_network=maxpostiz-e2-recovery-control
db_network=${db_project}_fixture
receipt_root=$(mktemp -d /run/maxpostiz-e2-receipts.XXXXXX)
chmod 0700 "$receipt_root"
dc() { docker compose -f "$root/compose.yaml" -p "$db_project" "$@"; }

for project in "$db_project" "$target_project" "$test_project"; do
    test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
done
! docker network inspect "$control_network" >/dev/null 2>&1

cleanup() {
    docker ps -aq --filter "label=com.docker.compose.project=$test_project" | xargs -r docker rm -f >/dev/null
    docker ps -aq --filter "label=com.docker.compose.project=$target_project" | xargs -r docker rm -f >/dev/null
    docker network rm "$control_network" >/dev/null 2>&1 || true
    dc down --remove-orphans >/dev/null 2>&1 || true
    case "$receipt_root" in
        /run/maxpostiz-e2-receipts.*) rm -rf -- "$receipt_root" ;;
        *) echo "refusing unexpected receipt path" >&2; exit 1 ;;
    esac
}
trap cleanup EXIT INT TERM

dc up --pull never -d --wait fixture-db
docker network create --internal "$control_network" >/dev/null
worker=$(docker run -d --network "$control_network" --label "com.docker.compose.project=$target_project" \
    --health-cmd true --health-interval 1s --restart no --entrypoint /bin/sleep \
    max-postiz-editorial-e1:0.15.28 600)
gateway=$(docker run -d --network "$control_network" --label "com.docker.compose.project=$target_project" \
    --health-cmd true --health-interval 1s --restart no --entrypoint /bin/sleep \
    max-postiz-editorial-e1:0.15.28 600)
proxy=$(docker run --pull=never -d --network "$control_network" --network-alias maxpostiz-e2-recovery-proxy --name maxpostiz-e2-recovery-proxy \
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

runner=$(docker run --pull=never -d --network "$db_network" --name maxpostiz-e2-recovery-loop-test \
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
docker network connect "$control_network" "$runner"
docker exec "$runner" /opt/venv/bin/python -m pytest -q -p no:cacheprovider -p conftest /e2/test_docker_recovery_daemon_full.py
printf '%s\n' '{"result":"passed","transport":"synthetic-timeout-only","publication_performed":false}'
