#!/bin/sh
set -eu

IMAGE='max-postiz-recipe-normalizer-e5:0.15.28-6c101d6'
IMAGE_ID='sha256:e771a320e23aa72fb15340280556d78a89e3dd9e29efdb95b7278a86def81a5f'

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ACTUAL_IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$IMAGE")
test "$ACTUAL_IMAGE_ID" = "$IMAGE_ID" || {
    echo 'Pinned E5 smoke image ID mismatch' >&2
    exit 3
}

docker run \
    --rm \
    --pull=never \
    --network=none \
    --read-only \
    --cap-drop=ALL \
    --security-opt=no-new-privileges:true \
    --pids-limit=64 \
    --memory=768m \
    --cpus=1 \
    --user=10001:10001 \
    --tmpfs=/tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777,uid=10001,gid=10001 \
    --mount "type=bind,src=$SCRIPT_DIR/normalizer_container_smoke.py,dst=/tmp/normalizer_container_smoke.py,readonly" \
    --entrypoint=/opt/venv/bin/python \
    "$IMAGE" \
    /tmp/normalizer_container_smoke.py
