#!/bin/sh
set -eu

BASE_IMAGE='max-postiz-editorial-e1:0.15.28'
BASE_IMAGE_ID='sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971'
OUTPUT_IMAGE='max-postiz-e5-artifact-store:0.15.28-recept-1.3.1-r1'

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SOURCE_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../../.." && pwd)

mountpoint -q /srv/max-postiz-e1 || {
    echo 'E5 test volume is not mounted' >&2
    exit 2
}
ACTUAL_BASE_ID=$(docker image inspect --format '{{.Id}}' "$BASE_IMAGE")
test "$ACTUAL_BASE_ID" = "$BASE_IMAGE_ID" || {
    echo 'Pinned 0.15.28 base image ID mismatch' >&2
    exit 3
}

docker build \
    --network=none \
    --pull=false \
    --build-arg "EDITORIAL_BASE=$BASE_IMAGE" \
    --file "$SOURCE_ROOT/multifunctional-platform/profiles/Dockerfile.artifact-store" \
    --tag "$OUTPUT_IMAGE" \
    "$SOURCE_ROOT"

docker image inspect --format '{{.Id}} {{.Size}}' "$OUTPUT_IMAGE"
