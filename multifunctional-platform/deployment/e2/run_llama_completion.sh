#!/bin/bash
# Run exactly one pinned model, reading a synthetic prompt inside its own network namespace.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
mountpoint -q /srv/max-postiz-e1
context=512
case "${1-}" in
    hy-mt2-7b-q8|qwen35-9b) alias=$1 ;;
    ministral3-8b-abliterated-k2200) alias=qwen25-coder-7b; context=1024 ;;
    *) exit 2 ;;
esac
root=/srv/max-postiz-e1/e2-b12649-weights
weight=$root/$1/model.gguf
image=sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46
test "$(docker image inspect "$image" -f '{{.Id}}')" = "$image"
read -r size sha < <(python3 -c 'import json,sys; m=json.load(open(sys.argv[1]))["artifacts"][sys.argv[2]];print(m["size_bytes"],m["sha256"])' "$here/models.lock.json" "$1")
test -f "$weight" && test "$(stat -c %s "$weight")" = "$size"
test "$(sha256sum "$weight" | cut -d' ' -f1)" = "$sha"
# Allow for runtime, model context and guest OS. A low-memory host fails before loading the model.
available=$(awk '/MemAvailable:/ {printf "%.0f", $2*1024}' /proc/meminfo)
budget=$((size + 1536*1024*1024))
if ((available < budget + 512*1024*1024)); then echo "MODEL_WINDOW_NEEDS_MEMORY available=$available budget=$budget" >&2; exit 75; fi
work=$(mktemp -d /srv/max-postiz-e1/e2-real-inference.XXXXXXXX)
printf 'context_size=%s\n' "$context" >"$work/context-size"
container="e2-real-$1-${work##*.}"
docker run --name "$container" -d --pull never --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --pids-limit=128 --memory="$budget" --memory-swap="$budget" --cpus=2 \
    --tmpfs /tmp:rw,nosuid,nodev,size=128m \
    --mount "type=bind,src=$weight,dst=/artifacts/model.gguf,readonly" \
    --mount "type=bind,src=$here/check_llama_completion.py,dst=/opt/probe/check_llama_completion.py,readonly" \
    --mount "type=bind,src=$here/model_network_probe.py,dst=/opt/probe/model_network_probe.py,readonly" \
    -e LLAMA_ALIAS="$alias" -e LLAMA_PORT=8083 -e LLAMA_THREADS=2 -e LLAMA_CONTEXT_SIZE="$context" \
    -e LLAMA_BINARY_SHA256=818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616 \
    -e LLAMA_WEIGHTS_SHA256="$sha" "$image" >/dev/null
cleanup() {
    # Sample the running model's cgroup before removal releases its counters.
    read -r cid pid < <(docker inspect -f '{{.Id}} {{.State.Pid}}' "$container") || true
    if [[ "${pid:-}" =~ ^[1-9][0-9]*$ && -r /proc/$pid/cgroup ]]; then
        group=$(awk -F: '$1=="0" {print $3}' "/proc/$pid/cgroup") || group=""
        if [[ "$group" == *"$cid"* && -r "/sys/fs/cgroup$group/memory.peak" ]]; then
            cat "/sys/fs/cgroup$group/memory.peak" >"$work/cgroup-memory-peak-bytes" || true
            cat "/sys/fs/cgroup$group/memory.events" >"$work/cgroup-memory-events" || true
            awk '/^(VmHWM|VmRSS):/ {print}' "/proc/$pid/status" >"$work/process-memory-kib" || true
        fi
    fi
    docker logs "$container" >"$work/runtime.log" 2>&1 || true
    docker inspect -f 'OOMKilled={{.State.OOMKilled}} exit_code={{.State.ExitCode}}' "$container" >"$work/container-state"
    docker rm -f "$container" >/dev/null
}
trap cleanup EXIT
for ((i=0;i<180;i++)); do
    test "$(docker inspect -f '{{.State.Running}}' "$container")" = true
    if docker exec "$container" /opt/venv/bin/python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8083/health',timeout=2)" >/dev/null 2>&1; then
        printf '%s %s %s\n' "$image" "$sha" "$alias" >"$work/request.intent"
        docker exec "$container" /opt/venv/bin/python /opt/probe/check_llama_completion.py "$alias" | tee "$work/completion.json"
        exit 0
    fi
    sleep 2
done
echo MODEL_READINESS_TIMEOUT >&2
exit 1
