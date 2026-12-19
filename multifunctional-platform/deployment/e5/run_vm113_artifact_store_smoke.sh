#!/bin/sh
set -eu

: "${S06_CREDENTIALS_FILE:?Set test credentials hash file on VM113}"
: "${S06_PIN_PRIVATE_KEY_FILE:?Set test Ed25519 private key file on VM113}"
: "${S06_TOKEN_FILE:?Set matching test S08 token file on VM113}"
: "${S06_PIN_PUBLIC_KEY_FILE:?Set matching test Ed25519 public key file on VM113}"
: "${S06_PIN_KEY_ID:?Set test C05 pin key ID}"
: "${S06_IMAGE_ID:?Set the just-verified S06 image ID}"
: "${S08_IMAGE_ID:?Set the just-verified 0.15.28 / recipes-v1 1.3.2 S08 image ID}"

IMAGE='max-postiz-e5-artifact-store:0.15.28-recept-1.3.2-r1'
ACTUAL_IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$IMAGE")
test "$ACTUAL_IMAGE_ID" = "$S06_IMAGE_ID" || {
    echo 'Pinned S06 image ID mismatch' >&2
    exit 3
}
S08_IMAGE="$S08_IMAGE_ID"
NETWORK=${S06_TEST_NETWORK:-e5-s06-internal-recept-1-3-2}
VOLUME=${S06_TEST_VOLUME:-e5-s06-assets-recept-1-3-2}
CONTAINER=${S06_TEST_CONTAINER:-e5-s06-artifact-store-recept-1-3-2}
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

test "$(docker image inspect --format '{{.Id}}' max-postiz-editorial-e1:0.15.28)" = \
    sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
test "$(docker image inspect --format '{{.Id}}' "$S08_IMAGE")" = "$S08_IMAGE"

if docker network inspect "$NETWORK" >/dev/null 2>&1; then
    test "$(docker network inspect --format '{{.Internal}}' "$NETWORK")" = true || {
        echo 'Test network is not internal' >&2
        exit 4
    }
else
    docker network create --internal --driver bridge "$NETWORK" >/dev/null
fi
docker volume inspect "$VOLUME" >/dev/null 2>&1 || docker volume create "$VOLUME" >/dev/null
if docker container inspect "$CONTAINER" >/dev/null 2>&1; then
    echo 'Test container name already exists; inspect it before another run' >&2
    exit 5
fi

docker run -d \
    --name "$CONTAINER" \
    --pull=never \
    --network "$NETWORK" \
    --network-alias artifact-store \
    --read-only \
    --cap-drop=ALL \
    --security-opt=no-new-privileges:true \
    --pids-limit=96 \
    --memory=768m \
    --cpus=1 \
    --user=10001:10001 \
    --health-cmd='/opt/venv/bin/python -c "import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:18006/health/ready\", timeout=2).read()"' \
    --health-interval=2s \
    --health-timeout=3s \
    --health-retries=3 \
    --health-start-period=5s \
    --mount "type=volume,src=$VOLUME,dst=/var/lib/s06" \
    --mount "type=bind,src=$S06_CREDENTIALS_FILE,dst=/run/s06-credentials.json,readonly" \
    --mount "type=bind,src=$S06_PIN_PRIVATE_KEY_FILE,dst=/run/s06-pin-key.pem,readonly" \
    --tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777,uid=10001,gid=10001 \
    --env S06_CREDENTIALS_FILE=/run/s06-credentials.json \
    --env S06_PIN_PRIVATE_KEY_FILE=/run/s06-pin-key.pem \
    --env S06_PIN_KEY_ID="$S06_PIN_KEY_ID" \
    --env S06_STORE_ROOT=/var/lib/s06 \
    --env S06_HOST=0.0.0.0 \
    "$S06_IMAGE_ID"

cleanup() {
    docker stop --time 10 "$CONTAINER" >/dev/null 2>&1 || true
}
trap cleanup EXIT HUP INT TERM

ready=0
i=0
while [ "$i" -lt 40 ]; do
    state=$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "$CONTAINER")
    case "$state" in
        'running healthy') ready=1; break ;;
        exited*) docker logs "$CONTAINER"; exit 6 ;;
    esac
    i=$((i + 1))
    sleep 1
done
test "$ready" -eq 1 || { docker logs "$CONTAINER"; exit 7; }

docker run --rm \
    --pull=never \
    --network "$NETWORK" \
    --read-only \
    --cap-drop=ALL \
    --security-opt=no-new-privileges:true \
    --pids-limit=32 \
    --memory=384m \
    --cpus=0.5 \
    --user=10001:10001 \
    --entrypoint=/opt/venv/bin/python \
    "$S08_IMAGE" -c 'import urllib.request; print(urllib.request.urlopen("http://artifact-store:18006/health/ready", timeout=3).read().decode().strip())'

docker run --rm \
    --pull=never \
    --network "$NETWORK" \
    --read-only \
    --cap-drop=ALL \
    --security-opt=no-new-privileges:true \
    --pids-limit=64 \
    --memory=768m \
    --cpus=1 \
    --user=10001:10001 \
    --tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777,uid=10001,gid=10001 \
    --mount "type=bind,src=$SCRIPT_DIR/artifact_store_http_smoke.py,dst=/tmp/artifact_store_http_smoke.py,readonly" \
    --mount "type=bind,src=$S06_TOKEN_FILE,dst=/run/s06-token,readonly" \
    --mount "type=bind,src=$S06_PIN_PUBLIC_KEY_FILE,dst=/run/s06-pin-public.pem,readonly" \
    --env S06_CLIENT_TOKEN_FILE=/run/s06-token \
    --env S06_PIN_PUBLIC_KEY_FILE=/run/s06-pin-public.pem \
    --env S06_PIN_KEY_ID="$S06_PIN_KEY_ID" \
    --entrypoint=/opt/venv/bin/python \
    "$S08_IMAGE" /tmp/artifact_store_http_smoke.py

docker logs "$CONTAINER"
