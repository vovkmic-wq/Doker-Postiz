#!/bin/sh
set -eu
cd "$(dirname "$0")"
: "${TGZ:?Path to pinned 2.0.17 tgz}"
export GOTOOLCHAIN=local GOPROXY=off CGO_ENABLED=0
scratch=$(mktemp -d "$PWD/.bench.XXXXXXXX")
trap 'rm -f "$scratch/model-gateway"; rmdir "$scratch"' EXIT
go build -trimpath -o "$scratch/model-gateway" .
docker run --rm --pull=never --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges --cpus=2 --memory=1g --tmpfs /tmp:exec,size=500m,mode=1777 --tmpfs /run/model-upstream:uid=10001,gid=10001,mode=700 -e HOME=/tmp -v "$TGZ:/cli.tgz:ro" -v "$scratch/model-gateway:/go-gateway:ro" -v "$PWD/../../profiles/model_gateway_service.py:/gateway.py:ro" -v "$PWD/../../profiles/prompts/NEWS_RU_DRAFT_V17.md:/prompt:ro" -v "$PWD/benchmark.py:/bench.py:ro" --entrypoint /opt/venv/bin/python sha256:c923f8149af6b6831fb43ac1387b469c6c6ac2020ccba0f642f0ff7813796996 -IBu /bench.py
