#!/bin/sh
# VM113 only. Real pinned MADLAD artifacts, synthetic sleeping peers, no egress.
set -eu
mountpoint -q /srv/max-postiz-e1
cd /srv/max-postiz-e1/integration
image=max-postiz-editorial-e1:0.15.28
madlad_image=max-postiz-madlad-e2:0.15.28-internal-8083
network=maxpostiz-e2-madlad-internal-8083
label='multifunctional-platform.e2-fixture=maxpostiz-e2-madlad-internal-8083'
context=/srv/max-postiz-e1/integration/e2-madlad-network-context-8083
state=/srv/max-postiz-e1/integration/models/state-e2-network-8083
artifacts=/srv/max-postiz-e1/integration/models/artifacts
config=/srv/max-postiz-e1/integration/models/madlad.json
qwen=maxpostiz-e2-net-qwen
ministral=maxpostiz-e2-net-ministral
madlad=maxpostiz-e2-net-madlad
for path in "$context" "$state"; do
    test ! -e "$path"
done
test -d "$artifacts"
test -f "$config"
test -f inputs/science/libs/model_peer_fixture.py
test -f inputs/science/libs/madlad_network_probe.py
test -z "$(docker ps -aq --filter "label=$label")"
for name in "$qwen" "$ministral" "$madlad"; do
    if docker container inspect "$name" >/dev/null 2>&1; then
        echo 'E2_CONTAINER_NAME_ALREADY_EXISTS' >&2
        exit 1
    fi
done
if docker network inspect "$network" >/dev/null 2>&1; then
    echo 'E2_AI_NETWORK_ALREADY_EXISTS' >&2
    exit 1
fi
if docker image inspect "$madlad_image" >/dev/null 2>&1; then
    echo 'E2_IMAGE_TAG_ALREADY_EXISTS' >&2
    exit 1
fi
docker image inspect "$image" >/dev/null
mkdir -m 0755 "$context"
mkdir -m 0700 "$state"
chown 10001:10001 "$state"
cp /srv/max-postiz-e1/integration/models/madlad_service.py "$context/madlad_service.py"
cp /srv/max-postiz-e1/integration/inputs/science/libs/madlad_container_entry.py "$context/madlad_container_entry.py"
cp /srv/max-postiz-e1/integration/inputs/science/libs/Dockerfile.madlad "$context/Dockerfile.madlad"
cp /srv/max-postiz-e1/integration/inputs/science/libs/Dockerfile.madlad.dockerignore "$context/Dockerfile.madlad.dockerignore"
echo '0991d4cbfe69fa6fe516cc14e0dfc636c7bad52d6b7515385e68caeb03878c61  '"$context/madlad_service.py" | sha256sum -c -
trap 'docker ps -aq --filter label=multifunctional-platform.e2-fixture=maxpostiz-e2-madlad-internal-8083 | xargs -r docker rm -f >/dev/null; docker network rm maxpostiz-e2-madlad-internal-8083 >/dev/null 2>&1 || true' EXIT HUP INT TERM
docker build --network none --build-arg EDITORIAL_BASE="$image" \
    -f "$context/Dockerfile.madlad" -t "$madlad_image" "$context"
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
docker run -d --name "$madlad" --label "$label" --network "$network" \
    --network-alias madlad --init --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --pids-limit 128 --memory 8g \
    --tmpfs /tmp:rw,noexec,nosuid,size=64m \
    -v "$artifacts:/artifacts:ro" -v "$config:/config/madlad.json:ro" \
    -v "$state:/data/runtime:rw" "$madlad_image" >/dev/null
docker run --rm --network "$network" --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --pids-limit 64 --memory 256m \
    -v "$PWD/inputs/science/libs/madlad_network_probe.py:/probe.py:ro" \
    --entrypoint /opt/venv/bin/python "$image" /probe.py
