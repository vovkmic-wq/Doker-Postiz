#!/bin/sh
# VM113 only. Uses disposable HTTP peers on an unpublished internal bridge.
set -eu
mountpoint -q /srv/max-postiz-e1
cd /srv/max-postiz-e1/integration
image=max-postiz-editorial-e1:0.15.28
network=maxpostiz-e2-ai-internal
label='multifunctional-platform.e2-fixture=maxpostiz-e2-ai-internal'
qwen=maxpostiz-e2-ai-qwen
ministral=maxpostiz-e2-ai-ministral
test -f inputs/science/libs/model_peer_fixture.py
test -f inputs/science/libs/model_network_probe.py
test -z "$(docker ps -aq --filter "label=$label")"
if docker network inspect "$network" >/dev/null 2>&1; then
    echo 'E2_AI_NETWORK_ALREADY_EXISTS' >&2
    exit 1
fi
cleanup() {
    docker ps -aq --filter "label=$label" | xargs -r docker rm -f >/dev/null
    docker network rm "$network" >/dev/null 2>&1 || true
}
trap cleanup EXIT HUP INT TERM
docker network create --internal "$network" >/dev/null
peer() {
    name=$1
    alias=$2
    port=$3
    model_alias=$4
    docker run -d --name "$name" --label "$label" --network "$network" \
        --network-alias "$alias" --read-only --cap-drop ALL \
        --security-opt no-new-privileges:true --pids-limit 64 --memory 128m \
        -v "$PWD/inputs/science/libs/model_peer_fixture.py:/peer.py:ro" \
        --entrypoint /opt/venv/bin/python "$image" /peer.py "$port" "$model_alias" >/dev/null
}
peer "$qwen" qwen 8083 qwen35-9b
peer "$ministral" ministral 8083 qwen25-coder-7b
docker run --rm --network "$network" --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --pids-limit 64 --memory 128m \
    -v "$PWD/inputs/science/libs/model_network_probe.py:/probe.py:ro" \
    --entrypoint /opt/venv/bin/python "$image" /probe.py
