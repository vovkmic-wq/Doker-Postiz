#!/bin/bash
# Read the native service from a second container on its isolated Compose network.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
case "${1-}" in
    qwen) alias=qwen35-9b; directory=qwen35-9b ;;
    ministral) alias=qwen25-coder-7b; directory=ministral3-8b-abliterated-k2200 ;;
    legacy-translation) alias=hy-mt2-7b-q8; directory=hy-mt2-7b-q8 ;;
    *) exit 2 ;;
esac
mountpoint -q /srv/max-postiz-e1
root=/srv/max-postiz-e1/e2-b12649-weights
export QWEN_ASSETS="$root/qwen35-9b" MINISTRAL_ASSETS="$root/ministral3-8b-abliterated-k2200" HY_ASSETS="$root/hy-mt2-7b-q8"
export EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
expected=sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46
test "$(docker image inspect max-postiz-llama-runtime:b12649-1f8baae -f '{{.Id}}')" = "$expected"
size=$(stat -c %s "$root/$directory/model.gguf")
budget=$((size + 1536*1024*1024))
available=$(awk '/MemAvailable:/ {printf "%.0f", $2*1024}' /proc/meminfo)
((available >= budget + 512*1024*1024)) || { echo MODEL_WINDOW_NEEDS_MEMORY >&2; exit 75; }
work=$(mktemp -d /srv/max-postiz-e1/e2-compose-smoke.XXXXXXXX)
project="e2-smoke-${work##*.}"
project=${project,,}
cat >"$work/limits.yaml" <<EOF
networks:
  ai_internal:
    ipam:
      config:
        - subnet: 198.18.113.160/28
services:
  $1:
    mem_limit: $budget
    memswap_limit: $budget
    cpus: 2
EOF
compose=(docker compose -p "$project" -f "$here/compose.llama.yaml" -f "$work/limits.yaml")
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
test -z "$(docker network ls -q --filter "label=com.docker.compose.project=$project")"
cleanup() {
    "${compose[@]}" --profile legacy down >/dev/null
    test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
    test -z "$(docker network ls -q --filter "label=com.docker.compose.project=$project")"
}
trap cleanup EXIT
"${compose[@]}" up --no-build --pull never -d --wait --wait-timeout 320 "$1"
id=$("${compose[@]}" ps -q "$1")
test "$(docker inspect -f '{{.State.Health.Status}} {{.Image}}' "$id")" = "healthy $expected"
test "$(docker inspect -f '{{len .HostConfig.PortBindings}} {{.HostConfig.ReadonlyRootfs}}' "$id")" = "0 true"
network="${project}_ai_internal"
test "$(docker network inspect "$network" -f '{{.Internal}}')" = true
docker run --rm -i --pull never --read-only --cap-drop ALL --memory 128m --network "$network" \
    --entrypoint /opt/venv/bin/python "$EDITORIAL_BASE" - "$1" "$alias" <<'PY' | tee "$work/readback.json"
import json
import sys
import urllib.request

service, alias = sys.argv[1:]
base = f"http://{service}:8083"
client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with client.open(base + "/health", timeout=4) as response:
    health = json.load(response)["status"]
with client.open(base + "/v1/models", timeout=4) as response:
    aliases = [model["id"] for model in json.load(response)["data"]]
if health != "ok" or aliases != [alias]:
    raise SystemExit("MODEL_READBACK_MISMATCH")
print(json.dumps({"service": service, "health": health, "aliases": aliases}, sort_keys=True))
PY
