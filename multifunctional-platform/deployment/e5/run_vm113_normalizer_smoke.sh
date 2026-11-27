#!/bin/sh
set -eu

IMAGE='max-postiz-e5-normalizer:0.15.28-recept-1.3.1-r1'
IMAGE_ID='sha256:82dfd87cb903c6eee9dbf263873385ef6c4f80444d5251b862342605eaabfec4'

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
    "$IMAGE_ID" \
    /tmp/normalizer_container_smoke.py
