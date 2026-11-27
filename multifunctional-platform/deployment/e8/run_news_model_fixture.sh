#!/bin/bash
# Two phases allow the synthetic DBs and renderer inputs to be checked before loading the models.
set -euo pipefail
umask 077
phase=$1
profile=${4:-news}
roles=(control events hub)
prepare_args=()
case "$profile" in
    news) ;;
    finance) roles+=(facts); prepare_args+=(--facts-dsn-file /case/facts.dsn --batch-dir /case/batches);;
    *) exit 2 ;;
esac
hub_database=e8_${profile}_hub_fixture
bundle=$(realpath "$2")
models=$(realpath "$3")
out="$bundle/fixture"
test "$(findmnt -n -o UUID -T "$bundle")" = 53669360-37ee-4259-a109-287c190cb355
# Keep the seeded state and model intent together. Use the code distributed with this runner.
code=$(realpath "$(dirname "$0")/../..")
dbimage=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
editor=sha256:dcf3154b865cebabada2be65f02307f6b71cc6eec79593cca22d1c338ef78cc1
export QWEN_ASSETS=/srv/max-postiz-e1/e2-b12649-weights/qwen35-9b MINISTRAL_ASSETS=/srv/max-postiz-e1/e2-b12649-weights/ministral3-8b-abliterated-k2200
export MADLAD_ASSET_DIR=/srv/max-postiz-e1/integration/models/artifacts MADLAD_CONFIG=/srv/max-postiz-e1/integration/models/madlad.json
export MADLAD_STATE_DIR="$out/madlad-state" EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
: "${LLAMA_INTERNAL_SUBNET:?private test subnet required}"
project=e8-${profile}-$(basename "$bundle" | sha256sum | cut -c1-12)
network=${project}_ai_internal
dc() { docker compose -p "$project" -f "$models/compose.models.yaml" -f "$models/compose.llama-router.yaml" -f "$models/compose.madlad-router.yaml" "$@"; }
if [[ "$phase" == setup ]]; then
    mkdir "$out" "$out/pg" "$out/state"
    mkdir "$MADLAD_STATE_DIR"
    chown 10001:10001 "$out/state" "$MADLAD_STATE_DIR"
    dc create --pull never --no-build >"$out/create.log" 2>&1
    test "$(docker network inspect -f '{{.Internal}}' "$network")" = true
    db=$(docker run -d --pull never --network "$network" --name "$project-db" --restart=no --memory 256m -e POSTGRES_HOST_AUTH_METHOD=trust --mount "type=bind,src=$out/pg,dst=/var/lib/postgresql/data" "$dbimage")
    echo "$db" >"$out/db.id"
    for i in $(seq 1 45); do
        if docker exec "$db" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres'; then break; fi
        sleep 1
    done
    for role in "${roles[@]}"; do
        name=e8_${profile}_${role}_fixture
        docker exec "$db" createdb -U postgres "$name"
        echo "postgresql://postgres@127.0.0.1/$name" >"$out/state/$role.dsn"
        chown 10001:10001 "$out/state/$role.dsn"
    done
    printf 'APP_AUTH_SECRET=%s\n' "$(openssl rand -hex 32)" >"$out/fixture.env"
elif [[ "$phase" == run ]]; then
    db=$(cat "$out/db.id")
    test "$(docker inspect -f '{{.Id}} {{.Image}} {{.HostConfig.NetworkMode}}' "$db")" = "$db $dbimage $network"
else
    exit 2
fi
opts=(--pull never --network "container:$db" --read-only --cap-drop ALL --security-opt no-new-privileges --user 10001:10001 --memory 768m --memory-swap 768m --tmpfs /tmp:rw,mode=1777,size=256m --env-file "$out/fixture.env"
    -e PYTHONPATH=/code/profiles:/code/deployment/e8 -e DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1/$hub_database -e E8_SYNTHETIC_TRANSPORT=1
    --mount "type=bind,src=$out/state,dst=/case" --mount "type=bind,src=$code,dst=/code,readonly" --mount "type=bind,src=$bundle/source,dst=/source,readonly")
if [[ "$phase" == setup ]]; then
    docker run --rm "${opts[@]}" --entrypoint /opt/venv/bin/python "$editor" /code/deployment/e8/seed_news_model_acceptance.py --source /source --state /case --settings-root /case/settings --profile "$profile" >"$out/seed.json" 2>"$out/seed-error.private"
    exit 0
fi
test -s "$out/seed.json"
test "$(awk '/MemAvailable:/ {print $2}' /proc/meminfo)" -ge 8703181
set -C
date -u >"$out/model-run.intent"
set +C
client=
cleanup() {
    set +e
    for id in "$client" $(dc ps -q); do
        [ -n "$id" ] || continue
        pid=$(docker inspect -f '{{.State.Pid}}' "$id")
        if [ "$pid" -gt 0 ]; then
            group=$(awk -F: '$1=="0"{print $3}' "/proc/$pid/cgroup")
            if [[ "$group" == *"$id"* ]]; then
                cat "/sys/fs/cgroup$group/memory.peak" >"$out/$id.peak"
                cat "/sys/fs/cgroup$group/memory.events" >"$out/$id.events"
            fi
        fi
    done
    [ -z "$client" ] || docker rm -f "$client" >/dev/null
    docker stop "$db" >/dev/null && docker rm "$db" >/dev/null
    dc logs --no-color >"$out/models.private.log"
    dc down
}
trap cleanup EXIT
dc start
for i in $(seq 1 120); do
    if docker exec "$(dc ps -q madlad)" /opt/venv/bin/python -c "import sys,httpx;sys.path.insert(0,'/opt/models'); from madlad_router_entry import peers_idle; c=httpx.Client(trust_env=False,timeout=3); assert peers_idle(c); c.get('http://127.0.0.1:18099/health').raise_for_status()" >/dev/null 2>&1; then break; fi
    sleep 2
done
test "$i" -lt 120
client=$(docker run -d --init "${opts[@]}" --entrypoint /opt/venv/bin/python "$editor" /opt/opencode/serve_opencode.py --root /case/settings --binary /usr/local/bin/opencode --port 4108)
for i in $(seq 1 75); do
    if docker exec "$client" test -s /case/settings/data/opencode-runtime/access.json; then break; fi
    sleep 1
done
test "$i" -lt 75
epoch=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["start"])' "$out/seed.json")
rc=0
docker exec "$client" /opt/venv/bin/python "/code/deployment/e8/soak_${profile}_prepare.py" "${prepare_args[@]}" --pinned-models --root /case/settings --dsn-file /case/hub.dsn --inbox-dir /case/inboxes --control-dsn-file /case/control.dsn --events-dsn-file /case/events.dsn --permit-file /case/permit.json --journal /case/journal --start "$epoch" --hour 0 >"$out/prepare.json" 2>"$out/prepare-error.private" || rc=$?
docker exec "$db" psql -XAt -U postgres -d "$hub_database" -c "SELECT task_type,model,state FROM generation_runs ORDER BY created_at" >"$out/generations.txt"
docker exec "$db" psql -XAt -U postgres -d "$hub_database" -c "SELECT (SELECT count(*) FROM materials),(SELECT count(*) FROM drafts),(SELECT count(*) FROM hub_dispatches)" >"$out/counts.txt"
exit "$rc"
