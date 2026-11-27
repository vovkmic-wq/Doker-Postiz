#!/bin/bash
set -eu -o pipefail
umask 077
context=$1
alias=$2
test "$(findmnt -n -o UUID -T "$context")" = 53669360-37ee-4259-a109-287c190cb355
case "$alias" in
 qwen35-9b) folder=$alias; sha=19fadda28b2f4bd939fb4590db978acf8f0d6da274ac7ea8f7f2cdc92f1470a4;;
 qwen25-coder-7b) folder=ministral3-8b-abliterated-k2200; sha=be5068ea6a5f25a1ec62020d24eafff994b9e75cf893406c375dd1f151a49c3e;;
 *) exit 2;;
esac
weight=/srv/max-postiz-e1/e2-b12649-weights/$folder/model.gguf
test "$(sha256sum "$weight" | cut -d' ' -f1)" = "$sha"
budget=$(( $(stat -c %s "$weight") + 1536*1024*1024 ))
available=$(awk '/MemAvailable/ {printf "%.0f", $2*1024}' /proc/meminfo)
if ((available <= budget + 1280*1024*1024)); then
 echo "MODEL_WINDOW_NEEDS_MEMORY available=$available budget=$budget" >&2
 exit 75
fi
base=sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46
test "$(docker image inspect -f '{{.Id}}' "$base")" = "$base"
opencode=$(cat "$context/image-id")
test "$(docker image inspect -f '{{.Id}}' "$opencode")" = "$opencode"
root="$context/native-$alias"
mkdir "$root"
install -d -o 10001 -g 10001 -m 0700 "$root/runtime" "$root/runtime/data" "$root/runtime/data/opencode-runtime"
install -o 10001 -g 10001 -m 0600 "$context/model-config-$alias.json" "$root/runtime/data/opencode-runtime/opencode.json"
model= client=
cleanup() {
 for id in "$client" "$model"; do
  if [ -n "$id" ]; then
   docker inspect -f '{{.Image}} {{.State.OOMKilled}} {{.HostConfig.NetworkMode}}' "$id" >>"$root/runtime-state.txt"
   docker rm -f "$id" >/dev/null
  fi
 done
}
trap cleanup EXIT
model=$(docker run --pull never -d --network none --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit=128 --memory="$budget" --memory-swap="$budget" --cpus=2 --tmpfs /tmp:size=128m --mount "type=bind,src=$weight,dst=/artifacts/model.gguf,readonly" -e LLAMA_ALIAS="$alias" -e LLAMA_THREADS=2 -e LLAMA_PORT=8083 -e LLAMA_CONTEXT_SIZE=4096 -e LLAMA_BINARY_SHA256=818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616 -e LLAMA_WEIGHTS_SHA256="$sha" "$base")
for ((i=0;i<180;i++)); do
 test "$(docker inspect -f '{{.State.Running}}' "$model")" = true
 if docker exec "$model" /opt/venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8083/health',timeout=2).close()" >/dev/null 2>&1; then break; fi
 sleep 2
done
test "$i" -lt 180
client=$(docker run --pull never -d --init --read-only --network "container:$model" --cap-drop ALL --security-opt no-new-privileges --cpus=1 --memory=768m --memory-swap=768m --tmpfs /tmp:rw,mode=1777,size=256m -v "$root/runtime:/runtime:rw" -v "$context/probe_opencode.py:/opt/probe.py:ro" -v "$context/check_generation.py:/opt/check_generation.py:ro" "$opencode")
docker exec "$client" /opt/venv/bin/python /opt/probe.py >"$root/health.json"
docker exec "$client" /opt/venv/bin/python /opt/check_generation.py "$alias" >"$root/generation.json" 2>"$root/private-generation-error.log"
