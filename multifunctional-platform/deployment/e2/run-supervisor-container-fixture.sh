#!/bin/sh
# VM113 only. Builds and exercises the isolated controller against synthetic containers.
set -eu
mountpoint -q /srv/max-postiz-e1
cd "$(dirname "$0")"
project=maxpostiz-e2-supervisor
image=max-postiz-recovery-e2:0.15.28
network=maxpostiz-e2-controller-private
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
test -z "$(docker network ls -q --filter "name=^${network}$")"
cleanup() {
    for ident in "${controller:-}" "${proxy:-}" "${gateway:-}" "${worker:-}"; do
        if [ -n "$ident" ]; then
            docker rm -f "$ident" >/dev/null 2>&1 || true
        fi
    done
    docker network rm "$network" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

docker build --network none \
    --build-arg EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28 \
    -f Dockerfile.supervisor -t "$image" .
docker run --pull=never --rm --network none --read-only --tmpfs /tmp \
    --cap-drop ALL --security-opt no-new-privileges \
    -v "$PWD:/tests:ro" --entrypoint /opt/venv/bin/python "$image" \
    /tests/recovery_daemon_probe.py

docker network create --internal "$network" >/dev/null

worker=$(docker run -d --network "$network" --label "com.docker.compose.project=$project" \
    --health-cmd true --health-interval 1s --entrypoint /bin/sleep \
    max-postiz-editorial-e1:0.15.28 120)
gateway=$(docker run -d --network "$network" --label "com.docker.compose.project=$project" \
    --health-cmd true --health-interval 1s --entrypoint /bin/sleep \
    max-postiz-editorial-e1:0.15.28 120)

proxy=$(docker run --pull=never -d --name maxpostiz-e2-docker-api-proxy \
    --network "$network" --network-alias docker-api-proxy \
    --label "com.docker.compose.project=$project" --read-only --tmpfs /tmp \
    --cap-drop ALL --security-opt no-new-privileges \
    --health-cmd '/opt/venv/bin/python -c "import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:2375/health\",timeout=2).close()"' \
    --health-interval 1s --health-timeout 3s --health-retries 10 \
    -v /var/run/docker.sock:/var/run/docker.sock \
    -e E2_ALLOWED_CONTAINER_IDS="$worker,$gateway" \
    -e E2_DOCKER_PROJECT="$project" -e E2_DOCKER_NETWORK_NAME="$network" \
    -e E2_DOCKER_NETWORK_MODE="$network" \
    -e E2_DOCKER_RESTART_POLICY=no \
    --entrypoint /opt/venv/bin/python "$image" /opt/e2/docker_api_proxy.py)
attempt=0
until [ "$(docker inspect -f '{{.State.Health.Status}}' "$proxy")" = healthy ]; do
    attempt=$((attempt + 1))
    test "$attempt" -lt 20 || { docker logs "$proxy" >&2; exit 1; }
    sleep 0.2
done

docker run --pull=never --rm --network "$network" --pid host --cgroupns host \
    --read-only --tmpfs /tmp \
    --cap-drop ALL --security-opt no-new-privileges \
    -v /sys/fs/cgroup:/sys/fs/cgroup:ro \
    -e E2_DOCKER_HOST=tcp://docker-api-proxy:2375 \
    -e E2_DOCKER_PROJECT="$project" -e E2_DOCKER_NETWORK_NAME="$network" \
    -e E2_DOCKER_NETWORK_MODE="$network" \
    -e E2_DOCKER_RESTART_POLICY=no \
    --entrypoint /opt/venv/bin/python "$image" \
    /opt/e2/docker_supervisor.py "$worker" "$gateway"

test "$(docker inspect -f '{{.State.Running}}' "$worker")" = true
test "$(docker inspect -f '{{.State.Running}}' "$gateway")" = true
printf '%s\n' '{"controller":"isolated-container","docker_api":"allowlisted","synthetic_pair_restarted":true,"external_publications":0}'
