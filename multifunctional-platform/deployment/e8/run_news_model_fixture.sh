#!/bin/bash
# Two phases allow the synthetic DBs and renderer inputs to be checked before loading the models.
set -euo pipefail
umask 077
phase=$1
profile=${4:-news}
variant=${5:-default}
roles=(control events hub)
prepare_args=()
case "$profile" in
    news) ;;
    finance) roles+=(facts); prepare_args+=(--facts-dsn-file /case/facts.dsn --batch-dir /case/batches);;
    *) exit 2 ;;
esac
if [[ "$variant" != default && "$variant" != news-russian ]]; then exit 2; fi
if [[ "$variant" == news-russian && "$profile" != news ]]; then exit 2; fi
if [[ "$variant" == news-russian ]]; then prepare_args+=(--russian-worker); fi
code=$(realpath "$(dirname "$0")/../..")
if [[ "$variant" == news-russian ]]; then
    python3 "$code/deployment/e8/a22n_execution_gate.py" --news-russian || exit $?
fi
hub_database=e8_${profile}_hub_fixture
bundle=$(realpath "$2")
models=$(realpath "$3")
out="$bundle/fixture"
# Keep the seeded state and model intent together. Use the code distributed with this runner.
dbimage=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
editor=sha256:dcf3154b865cebabada2be65f02307f6b71cc6eec79593cca22d1c338ef78cc1
if [[ "$variant" == news-russian ]]; then
    mapfile -t image_pins < <(python3 "$code/deployment/e8/a22n_runtime_image_pin.py" \
        "$code/deployment/e8/a22n-runtime-image.lock.json")
    [[ "${#image_pins[@]}" -eq 6 ]]
    dbimage=${image_pins[0]}
    editor=${image_pins[1]}
    export A22N_LLAMA_ROUTER_ID=${image_pins[2]}
    export A22N_NEWS_PREPARE_ID=${image_pins[3]}
    export A22N_MODEL_GATEWAY_ID=${image_pins[4]}
    expected_volume_uuid=${image_pins[5]}
    [[ "${E8_FIXTURE_VOLUME_UUID:-}" == "$expected_volume_uuid" ]]
    image_archive_verification=$(python3 "$code/deployment/e8/a22n_runtime_image_pin.py" --verify-archive \
        "$code/deployment/e8/a22n-runtime-image.lock.json" \
        /srv/max-postiz-e1/a22n-news-ru/images/r24-a22n-images.tar.gz)
else
    expected_volume_uuid=53669360-37ee-4259-a109-287c190cb355
fi
test "$(findmnt -n -o UUID -T "$bundle")" = "$expected_volume_uuid"
if [[ "$phase" == setup ]]; then
    project="e8-${profile}-$(openssl rand -hex 12)"
elif [[ "$phase" == run ]]; then
    project=$(cat "$out/project")
else
    exit 2
fi
[[ "$project" =~ ^e8-${profile}-[a-f0-9]{24}$ ]]
export QWEN_ASSETS=/srv/max-postiz-e1/e2-b12649-weights/qwen35-9b MINISTRAL_ASSETS=/srv/max-postiz-e1/e2-b12649-weights/ministral3-8b-abliterated-k2200
if [[ "$variant" == default ]]; then
    export MADLAD_ASSET_DIR=/srv/max-postiz-e1/integration/models/artifacts MADLAD_CONFIG=/srv/max-postiz-e1/integration/models/madlad.json
    export MADLAD_STATE_DIR="$out/madlad-state" EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
fi
: "${LLAMA_INTERNAL_SUBNET:?private test subnet required}"
network=${project}_ai_internal
profile_network=${project}_profile_model
db_network=${project}_db_internal
editorial_network=${project}_editorial_db
control_network=${project}_control_db
news_network=${project}_news_db
if [[ "$variant" == news-russian ]]; then
    compose_args=(-f "$code/profiles/compose.news-prepare.yaml"
        -f "$models/compose.llama-router.yaml"
        -f "$code/deployment/e8/compose.a22n-llama-router.yaml"
        -f "$code/profiles/compose.news-prepare-ru.yaml"
        -f "$code/deployment/e8/compose.news-prepare-fixture.yaml")
    export E8_MODELS_DIR="$models"
    # BuildKit FROM expects an image name. Give the immutable local ID a
    # content-addressed local tag so it does not interpret sha256:… as a repo.
    export EDITORIAL_BASE="max-postiz-e8-editorial-base:${editor#sha256:}"
    export A22N_NEWS_PREPARE_IMAGE="max-postiz-news-prepare-e8:${A22N_NEWS_PREPARE_ID#sha256:}"
    export A22N_MODEL_GATEWAY_IMAGE="max-postiz-news-model-gateway-e8:${A22N_MODEL_GATEWAY_ID#sha256:}"
    export A22N_LLAMA_ROUTER_IMAGE="max-postiz-a22n-llama-router-e8:${A22N_LLAMA_ROUTER_ID#sha256:}"
    export NEWS_PREPARE_IMAGE="$A22N_NEWS_PREPARE_IMAGE" MODEL_GATEWAY_IMAGE="$A22N_MODEL_GATEWAY_IMAGE"
    export MODEL_BACKEND_NETWORK="$network" MADLAD_RUNTIME_NETWORK="$network"
    export NEWS_PREPARE_EDITORIAL_DB_NETWORK="$editorial_network"
    export NEWS_PREPARE_CONTROL_DB_NETWORK="$control_network" NEWS_PREPARE_NEWS_DB_NETWORK="$news_network"
else
    compose_args=(-f "$models/compose.models.yaml" -f "$models/compose.llama-router.yaml" -f "$models/compose.madlad-router.yaml")
fi
dc() { docker compose -p "$project" "${compose_args[@]}" "$@"; }
client=
db=
setup_created_out=0
capture_db_result() {
    [[ -n "$db" ]] || return 0
    docker exec "$db" psql -XAt -U postgres -d "$hub_database" -c "SELECT task_type,model,state FROM generation_runs ORDER BY created_at" >"$out/generations.txt" || return 1
    docker exec "$db" psql -XAt -U postgres -d "$hub_database" -c "SELECT (SELECT count(*) FROM materials),(SELECT count(*) FROM drafts),(SELECT count(*) FROM hub_dispatches)" >"$out/counts.txt"
}
capture_news_attempts() {
    [[ "$variant" == news-russian && -n "$db" && -s "$out/seed.json" ]] || return 0
    local instance database
    instance=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["instance"])' "$out/seed.json") || return 1
    [[ "$instance" =~ ^e8-news-[a-f0-9]{8}$ ]] || return 1
    database=${instance//-/_}_editorial
    # Keep only durable states and stable codes. The database is dedicated to
    # this synthetic instance, and failed setup may not have created its schema.
    docker exec "$db" psql -X -v ON_ERROR_STOP=1 --csv -U postgres -d "$database" -c "
        SELECT 'claim:' || state AS entry,
               CASE WHEN error_code ~ '^[A-Z][A-Z0-9_]{0,63}$' THEN error_code END AS code,
               count(*) AS total
          FROM editorial_news.prepare_claims WHERE instance_id='$instance'
         GROUP BY 1, 2
        UNION ALL
        SELECT 'event:' || event_type, NULL, count(*)
          FROM editorial_news.prepare_claim_events WHERE instance_id='$instance'
         GROUP BY 1
         ORDER BY 1, 2" >"$out/news-attempts.csv.part" 2>"$out/news-attempts-error.private" || return 1
    mv -T "$out/news-attempts.csv.part" "$out/news-attempts.csv"
}
capture_container_metrics() {
    local container_id pid group
    for container_id in $(docker ps -aq --filter "label=com.docker.compose.project=$project"); do
        pid=$(docker inspect -f '{{.State.Pid}}' "$container_id" 2>/dev/null) || continue
        [[ "$pid" =~ ^[1-9][0-9]*$ ]] || continue
        group=$(awk -F: '$1=="0"{print $3}' "/proc/$pid/cgroup" 2>/dev/null)
        [[ "$group" == *"$container_id"* ]] || continue
        cat "/sys/fs/cgroup$group/memory.peak" >"$out/$container_id.peak" 2>/dev/null || true
        cat "/sys/fs/cgroup$group/memory.events" >"$out/$container_id.events" 2>/dev/null || true
    done
}
cleanup() {
    local result=0 container_id network_id containers
    set +e
    [[ -n "$db" ]] || { [[ -s "$out/db.id" ]] && db=$(cat "$out/db.id"); }
    [[ -n "$db" ]] || db=$(docker ps -aq --filter "label=com.max-postiz.e8.owner=$project" | head -n 1)
    capture_db_result || true
    capture_news_attempts || true
    capture_container_metrics
    dc logs --no-color >"$out/models.private.log" 2>&1 || true
    containers=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
    for container_id in $containers; do
        docker rm -f "$container_id" >/dev/null 2>&1 || result=1
    done
    [[ -z "$client" ]] || docker rm -f "$client" >/dev/null 2>&1 || result=1
    if [[ -n "$db" ]]; then docker rm -f "$db" >/dev/null 2>&1 || result=1; fi
    for network_id in $(docker network ls -q --filter "label=com.docker.compose.project=$project"); do
        docker network rm "$network_id" >/dev/null 2>&1 || result=1
    done
    if [[ "$variant" == news-russian ]]; then
        for network_id in "$news_network" "$control_network" "$editorial_network" "$db_network" "$network"; do
            if docker network inspect -f '{{ index .Labels "com.max-postiz.e8" }}' "$network_id" 2>/dev/null | grep -Fxq "$project"; then
                docker network rm "$network_id" >/dev/null 2>&1 || result=1
            fi
        done
    fi
    return "$result"
}
on_exit() {
    local status=$? cleanup_status=0
    trap - EXIT
    cleanup || cleanup_status=$?
    if [[ "$status" -ne 0 ]]; then exit "$status"; fi
    exit "$cleanup_status"
}
on_setup_exit() {
    local status=$?
    trap - EXIT
    if [[ "$status" -eq 0 ]]; then exit 0; fi
    if [[ "$setup_created_out" -eq 1 ]]; then
        cleanup || echo "E8_SETUP_CLEANUP_INCOMPLETE project=$project" >&2
    fi
    exit "$status"
}
if [[ "$phase" == setup ]]; then
    trap on_setup_exit EXIT
fi
if [[ "$phase" == setup ]]; then
    mkdir "$out"
    setup_created_out=1
    if [[ "$variant" == news-russian ]]; then
        (set -o noclobber; printf '%s\n' "$image_archive_verification" >"$out/image-archive-verification.setup.log")
    fi
    printf '%s\n' "$project" >"$out/project"
    mkdir "$out/pg" "$out/state"
    if [[ "$variant" == default ]]; then
        mkdir "$MADLAD_STATE_DIR"
        chown 10001:10001 "$out/state" "$MADLAD_STATE_DIR"
    else
        chown 10001:10001 "$out/state"
    fi
    if [[ "$variant" == news-russian ]]; then
        docker network create --internal --subnet "$LLAMA_INTERNAL_SUBNET" \
            --label "com.max-postiz.e8=$project" "$network" >"$out/model-backend-network.id"
        docker network create --internal --label "com.max-postiz.e8=$project" "$db_network" >"$out/db-network.id"
        docker network create --internal --label "com.max-postiz.e8=$project" "$editorial_network" >"$out/editorial-network.id"
        docker network create --internal --label "com.max-postiz.e8=$project" "$control_network" >"$out/control-network.id"
        docker network create --internal --label "com.max-postiz.e8=$project" "$news_network" >"$out/news-network.id"
        token=$(openssl rand -hex 32)
        printf '%s' "$token" >"$out/state/gateway-token"
        token=$(openssl rand -hex 32)
        printf '%s' "$token" >"$out/state/neighbor-token"
        unset token
        cat >"$out/state/gateway-policy.json" <<'POLICY'
{"allowed_models":{"qwen25-coder-7b":4096,"qwen35-9b":4096},"instance_id":"e8-news","max_concurrency":1,"max_request_bytes":4194304,"max_response_bytes":8388608,"operations":["GET /v1/models","POST /v1/chat/completions"],"requests_per_minute":60,"schema":"news-model-gateway-policy-v1"}
POLICY
        chown 10001:10001 "$out/state/gateway-token" "$out/state/neighbor-token" "$out/state/gateway-policy.json"
        chmod 400 "$out/state/gateway-token" "$out/state/neighbor-token" "$out/state/gateway-policy.json"
    fi
    if [[ "$variant" != news-russian ]]; then
        dc create --pull never --no-build >"$out/create.log" 2>&1
        test "$(docker network inspect -f '{{.Internal}}' "$network")" = true
    fi
    admin_password=$(openssl rand -hex 32)
    printf 'POSTGRES_PASSWORD=%s\nPOSTGRES_HOST_AUTH_METHOD=scram-sha-256\nPOSTGRES_INITDB_ARGS=--auth-host=scram-sha-256\n' "$admin_password" >"$out/postgres.env"
    db_primary_network="$network"
    if [[ "$variant" == news-russian ]]; then db_primary_network="$db_network"; fi
    db=$(docker run -d --pull never --network "$db_primary_network" --network-alias "$project-db" --name "$project-db" --label "com.max-postiz.e8.owner=$project" --restart=no --memory 256m --env-file "$out/postgres.env" --mount "type=bind,src=$out/pg,dst=/var/lib/postgresql/data" "$dbimage")
    echo "$db" >"$out/db.id"
    for i in $(seq 1 45); do
        if docker exec "$db" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres'; then break; fi
        sleep 1
    done
    test "$(docker exec "$db" psql -XAt -v ON_ERROR_STOP=1 -U postgres -c         "SELECT bool_and(error IS NULL AND auth_method='scram-sha-256') FROM pg_hba_file_rules WHERE type LIKE 'host%' OR error IS NOT NULL")" = t
    if [[ "$variant" == news-russian ]]; then
        for dbnet in "$editorial_network" "$control_network" "$news_network"; do
            docker network connect --alias "$project-db" "$dbnet" "$db"
        done
    fi
    for role in "${roles[@]}"; do
        name=e8_${profile}_${role}_fixture
        docker exec "$db" createdb -U postgres "$name"
        if [[ "$profile" == finance ]]; then
            # Keep the fixture databases private when a provisioner adds explicit CONNECT grants.
            docker exec "$db" psql -Xq -v ON_ERROR_STOP=1 -U postgres \
                -c "REVOKE ALL ON DATABASE $name FROM PUBLIC"
        fi
        # The seeder writes the Hub endpoint exclusively from DATABASE_URL.
        if [[ "$role" == hub ]]; then continue; fi
        db_host=127.0.0.1
        if [[ "$variant" == news-russian ]]; then db_host="$project-db"; fi
        dsn_file="$out/state/$role.dsn"
        if [[ "$role" == facts ]]; then dsn_file="$out/state/facts-admin.dsn"; fi
        printf 'postgresql://postgres:%s@%s/%s\n' "$admin_password" "$db_host" "$name" >"$dsn_file"
        chown 10001:10001 "$dsn_file"
    done
    hub_host=127.0.0.1
    if [[ "$variant" == news-russian ]]; then hub_host="$project-db"; fi
    printf 'APP_AUTH_SECRET=%s\nDATABASE_URL=postgresql+psycopg://postgres:%s@%s/%s\n' \
        "$(openssl rand -hex 32)" "$admin_password" "$hub_host" "$hub_database" >"$out/fixture.env"
    unset admin_password
elif [[ "$phase" == run ]]; then
    if [[ "$variant" == news-russian ]]; then
        (set -o noclobber; printf '%s\n' "$image_archive_verification" >"$out/image-archive-verification.run.log")
    fi
    db=$(cat "$out/db.id")
    db_network_mode="$network"
    if [[ "$variant" == news-russian ]]; then db_network_mode="$db_network"; fi
    test "$(docker inspect -f '{{.Id}} {{.Image}} {{.HostConfig.NetworkMode}} {{.Name}} {{index .Config.Labels "com.max-postiz.e8.owner"}}' "$db")" = "$db $dbimage $db_network_mode /$project-db $project"
    trap on_exit EXIT
    if [[ "$variant" == news-russian ]]; then
        instance=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["instance"])' "$out/seed.json")
        news_database=${instance//-/_}_editorial
        export EDITORIAL_INSTANCE_ID="$instance" EDITORIAL_DATABASE_NAME="$news_database"
        export EDITORIAL_DATABASE_HOST="$project-db" EDITORIAL_NEWS_METRICS_SUPERUSER_USER=postgres
        export E8_FIXTURE_DATABASE_HOST="$project-db"
        export EDITORIAL_SETTINGS_ROOT="$out/state/settings"
        export EDITORIAL_STORAGE_ADMISSION_HOST_DIR="$out/state/storage-admission"
        export E8_NEWS_OPENCODE_RUNTIME_HOST_DIR="$out/state/settings/data/opencode-runtime"
        export E8_NEWS_OPENCODE_REQUESTS_HOST_DIR="$out/state/settings/data/opencode-requests"
        export EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_HOST_FILE="$out/state/storage-policy.pub"
        export EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_HOST_FILE="$out/state/storage-snapshot.pub"
        export EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256=$(printf '0%.0s' {1..64})
        export EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID=e8-synthetic-unused
        export EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID=e8-synthetic-unused
        export EDITORIAL_DATABASE_URL_SECRET_FILE="$out/state/hub-prepare.dsn"
        export EDITORIAL_CONTROL_DSN_SECRET_FILE="$out/state/control-reader.dsn"
        export EDITORIAL_NEWS_RUNTIME_DSN_SECRET_FILE="$out/state/news-runtime.dsn"
        export EDITORIAL_NEWS_MIGRATION_DSN_SECRET_FILE="$out/state/news-migration.dsn"
        export EDITORIAL_NEWS_METRICS_DSN_SECRET_FILE="$out/state/news-metrics.dsn"
        export EDITORIAL_NEWS_METRICS_SUPERUSER_DSN_SECRET_FILE="$out/state/news-metrics-superuser.dsn"
        export MODEL_GATEWAY_POLICY_SECRET_FILE="$out/state/gateway-policy.json"
        export MODEL_GATEWAY_TOKEN_SECRET_FILE="$out/state/gateway-token"
        export NEWS_MODEL_POLICY_SECRET_FILE="$out/state/news-model-policy.json"
        export NEWS_MODEL_PROFILE_SECRET_FILE="$out/state/news-model-profile.json"
        export EDITORIAL_PREPARE_TICK_SECONDS=300
    fi
else
    exit 2
fi
client_network_args=(--network "container:$db")
if [[ "$variant" == news-russian ]]; then client_network_args=(--network "$db_network"); fi
opts=(--pull never "${client_network_args[@]}" --read-only --cap-drop ALL --security-opt no-new-privileges --user 10001:10001 --memory 768m --memory-swap 768m --tmpfs /tmp:rw,mode=1777,size=256m --env-file "$out/fixture.env"
    -e PYTHONPATH=/code/profiles:/code/deployment/e8 -e E8_SYNTHETIC_TRANSPORT=1
    --mount "type=bind,src=$out/state,dst=/case" --mount "type=bind,src=$code,dst=/code,readonly" --mount "type=bind,src=$bundle/source,dst=/source,readonly")
if [[ "$variant" == default ]]; then opts+=(-e E8_DATABASE_LOOPBACK_FIXTURE=1); fi
if [[ "$phase" == run && "$profile" == finance ]]; then
    finance_policy_sha=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["finance_source_policy_sha256"])' "$out/seed.json")
    [[ "$finance_policy_sha" =~ ^[0-9a-f]{64}$ ]]
    opts+=(-e EDITORIAL_FINANCE_SOURCE_POLICY_FILE=/case/finance-source-policy.json
        -e "EDITORIAL_FINANCE_SOURCE_POLICY_SHA256=$finance_policy_sha")
fi
if [[ "$phase" == setup ]]; then
    seed_args=()
    seed_gateway_args=()
    if [[ "$variant" == news-russian ]]; then seed_args+=(--news-russian); fi
    if [[ "$variant" == news-russian ]]; then seed_gateway_args+=(--gateway-token-file /case/gateway-token); fi
    docker run --rm "${opts[@]}" --entrypoint /opt/venv/bin/python "$editor" /code/deployment/e8/seed_news_model_acceptance.py --source /source --state /case --settings-root /case/settings --profile "$profile" "${seed_args[@]}" "${seed_gateway_args[@]}" >"$out/seed.json" 2>"$out/seed-error.private"
    if [[ "$variant" == news-russian ]]; then
        instance=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["instance"])' "$out/seed.json")
        [[ "$instance" =~ ^e8-news-[a-f0-9]{8}$ ]]
        news_database=${instance//-/_}_editorial
        runtime_role="nrt_${instance//-/_}"
        metrics_role="nmetrics_${instance//-/_}"
        admin_password=$(sed -n 's/^POSTGRES_PASSWORD=//p' "$out/postgres.env")
        runtime_password=$(openssl rand -hex 32)
        metrics_password=$(openssl rand -hex 32)
        docker exec "$db" createdb -U postgres --template=e8_news_events_fixture "$news_database"
        docker exec -i "$db" psql -X -q -v ON_ERROR_STOP=1 -U postgres -d postgres <<SQL
CREATE ROLE "$runtime_role" LOGIN PASSWORD '$runtime_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
SQL
        printf 'postgresql://postgres:%s@%s/%s\n' "$admin_password" "$project-db" "$news_database" >"$out/state/news-migration.dsn"
        printf 'postgresql://%s:%s@%s/%s\n' "$runtime_role" "$runtime_password" "$project-db" "$news_database" >"$out/state/news-runtime.dsn"
        printf 'postgresql://postgres:%s@%s/%s\n' "$admin_password" "$project-db" "$news_database" >"$out/state/news-metrics-superuser.dsn"
        printf 'postgresql://%s:%s@%s/%s\n' "$metrics_role" "$metrics_password" "$project-db" "$news_database" >"$out/state/news-metrics.dsn"
        printf 'not-used-in-synthetic-mode\n' >"$out/state/storage-policy.pub"
        printf 'not-used-in-synthetic-mode\n' >"$out/state/storage-snapshot.pub"
        mkdir "$out/state/storage-admission"
        chmod 700 "$out/state/storage-admission"
        python3 "$code/deployment/e8/seed_news_storage_admission.py" \
            --directory "$out/state/storage-admission" --instance-id "$instance" >"$out/storage-seed.json"
        chown 10001:10001 "$out/state/storage-admission" "$out/state/storage-admission"/*.json
        chmod 400 "$out/state/storage-admission"/*.json
        mkdir -p "$out/state/settings/data/opencode-requests"
        chown 10001:10001 "$out/state/settings/data/opencode-runtime" \
            "$out/state/settings/data/opencode-runtime/opencode.json" \
            "$out/state/settings/data/opencode-requests"
        python3 - "$out/state/gateway-policy.json" "$instance" <<'PY'
import json,os,sys,tempfile
path,instance=sys.argv[1:]
value=json.load(open(path,encoding="utf-8"))
assert set(value)=={"allowed_models","instance_id","max_concurrency","max_request_bytes",
                    "max_response_bytes","operations","requests_per_minute","schema"}
value["instance_id"]=instance
fd,tmp=tempfile.mkstemp(dir=os.path.dirname(path))
try:
    with os.fdopen(fd,"w",encoding="utf-8") as stream:
        json.dump(value,stream,sort_keys=True,separators=(",",":")); stream.flush(); os.fsync(stream.fileno())
    os.chmod(tmp,0o400); os.replace(tmp,path)
finally:
    if os.path.exists(tmp): os.unlink(tmp)
PY
        printf 'postgresql://postgres:%s@%s/%s\n' "$admin_password" "$project-db" "$news_database" >"$out/state/events.dsn"
        chown 10001:10001 "$out/state"/*.dsn "$out/state"/*.pub "$out/state/gateway-policy.json"
        chmod 400 "$out/state"/*.dsn "$out/state"/*.pub "$out/state/gateway-policy.json"
        unset admin_password runtime_password metrics_password
    fi
    if [[ "$profile" == news && "$variant" == default ]]; then
        instance=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["instance"])' "$out/seed.json")
        docker run --rm "${opts[@]}" --entrypoint /opt/venv/bin/python "$editor" /code/deployment/e8/seed_news_translation_review.py --state /case --control-dsn-file /case/control.dsn --c05-root "/case/$instance" >"$out/translation-rights-seed.json" 2>"$out/translation-rights-seed-error.private"
        api_role="news_review_${instance//-/_}"
        api_password=$(openssl rand -hex 32)
        printf 'host=127.0.0.1 dbname=e8_news_events_fixture user=%s password=%s\n' "$api_role" "$api_password" >"$out/state/news-translation-api.dsn"
        chmod 600 "$out/state/news-translation-api.dsn"
        chown 10001:10001 "$out/state/news-translation-api.dsn"
        docker run --rm "${opts[@]}" --env NEWS_TRANSLATION_ADMIN_DSN_FILE=/case/events.dsn \
            --env NEWS_TRANSLATION_API_DSN_FILE=/case/news-translation-api.dsn \
            --env NEWS_TRANSLATION_DATABASE_NAME=e8_news_events_fixture \
            --env NEWS_TRANSLATION_DATABASE_HOST=127.0.0.1 \
            --env NEWS_TRANSLATION_ADMIN_DATABASE_USER=postgres \
            --entrypoint /opt/venv/bin/python "$editor" /code/profiles/news_translation_role_init.py \
            --instance-id "$instance" >"$out/translation-role.private" 2>"$out/translation-role-error.private"
    fi
    exit 0
fi
test -s "$out/seed.json"
if [[ "$variant" == news-russian ]]; then
    expected_prompt_sha=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["editor_prompt_sha256"])' "$out/seed.json")
    [[ "$expected_prompt_sha" =~ ^[0-9a-f]{64}$ ]]
    printf '%s  %s\n' "$expected_prompt_sha" "$out/state/settings/prompts/EDITOR_AGENT_PROMPT.md" |
        sha256sum --check --status
fi
test "$(awk '/MemAvailable:/ {print $2}' /proc/meminfo)" -ge 8703181
set -C
date -u >"$out/model-run.intent"
set +C
if [[ "$variant" == news-russian ]]; then
    test "$(docker image inspect -f '{{.Id}}' "$editor")" = "$editor"
    if ! docker image inspect "$EDITORIAL_BASE" >/dev/null 2>&1; then
        docker image tag "$editor" "$EDITORIAL_BASE"
    fi
    test "$(docker image inspect -f '{{.Id}}' "$EDITORIAL_BASE")" = "$editor"
    for pair in "$A22N_NEWS_PREPARE_ID=$A22N_NEWS_PREPARE_IMAGE" \
                "$A22N_MODEL_GATEWAY_ID=$A22N_MODEL_GATEWAY_IMAGE"; do
        image_id=${pair%%=*}
        image_tag=${pair#*=}
        if ! docker image inspect "$image_tag" >/dev/null 2>&1; then
            docker image tag "$image_id" "$image_tag"
        fi
        test "$(docker image inspect -f '{{.Id}}' "$image_tag")" = "$image_id"
    done
    if ! docker image inspect "$A22N_LLAMA_ROUTER_IMAGE" >/dev/null 2>&1; then
        docker image tag "$A22N_LLAMA_ROUTER_ID" "$A22N_LLAMA_ROUTER_IMAGE"
    fi
    test "$(docker image inspect -f '{{.Id}}' "$A22N_LLAMA_ROUTER_IMAGE")" = "$A22N_LLAMA_ROUTER_ID"
    test "$(docker image inspect -f '{{.Id}}' "$dbimage")" = "$dbimage"
    test "$(docker image inspect -f '{{.Id}}' "$editor")" = "$editor"
    test "$(docker image inspect -f '{{.Id}}' "$NEWS_PREPARE_IMAGE")" = "$A22N_NEWS_PREPARE_ID"
    test "$(docker image inspect -f '{{.Id}}' "$MODEL_GATEWAY_IMAGE")" = "$A22N_MODEL_GATEWAY_ID"
    dc config --quiet >"$out/compose-config.log" 2>&1
fi
if [[ "$variant" == news-russian ]]; then dc up -d --no-build; else dc start; fi
if [[ "$variant" == news-russian ]]; then
    for i in $(seq 1 120); do
        gateway_id=$(dc ps -q model-gateway)
        if [[ "$(docker inspect -f '{{.State.Health.Status}}' "$(dc ps -q llama-router)")" == healthy \
                && "$(docker inspect -f '{{.State.Health.Status}}' "$gateway_id")" == healthy ]]; then break; fi
        sleep 2
    done
    test "$i" -lt 120
else
    for i in $(seq 1 120); do
        if docker exec "$(dc ps -q madlad)" /opt/venv/bin/python -c "import sys,httpx;sys.path.insert(0,'/opt/models'); from madlad_router_entry import peers_idle; c=httpx.Client(trust_env=False,timeout=3); assert peers_idle(c); c.get('http://127.0.0.1:18099/health').raise_for_status()" >/dev/null 2>&1; then break; fi
        sleep 2
    done
    test "$i" -lt 120
fi
if [[ "$variant" == news-russian ]]; then
    client=$(docker run -d --init "${opts[@]}" --entrypoint /opt/venv/bin/python "$editor" -c 'import time; time.sleep(86400)')
else
    client=$(docker run -d --init "${opts[@]}" --entrypoint /opt/venv/bin/python "$editor" /opt/opencode/serve_opencode.py --root /case/settings --binary /usr/local/bin/opencode --port 4108)
fi
if [[ "$variant" == news-russian ]]; then
    docker network connect "$profile_network" "$client"
    python3 - "$client" "$db_network" "$profile_network" "$network" \
        "$(dc ps -q model-gateway)" "$(dc ps -q news-prepare)" "$editorial_network" "$control_network" "$news_network" <<'PY'
import json,subprocess,sys
client,db,profile,backend,gateway,worker,editorial,control,news=sys.argv[1:]
def networks(container):
    value=json.loads(subprocess.check_output(["docker","inspect","-f","{{json .NetworkSettings.Networks}}",container],text=True))
    return set(value)
assert networks(client)=={db,profile}
assert networks(gateway)=={profile,backend}
assert networks(worker)=={editorial,control,news,profile}
PY
    docker exec "$client" /opt/venv/bin/python /code/deployment/e8/verify_news_gateway_fixture.py \
        --token-file /case/gateway-token --neighbor-token-file /case/neighbor-token \
        >"$out/gateway-check.json" 2>"$out/gateway-check-error.private"
fi
if [[ "$variant" == news-russian ]]; then
    worker=$(dc ps -q news-prepare)
    for i in $(seq 1 180); do
        if docker exec "$worker" /opt/venv/bin/python -c 'import json,httpx; p="/srv/editorial/data/opencode-runtime/access.json"; d=json.load(open(p)); r=httpx.get(d["base_url"]+"/api/info",auth=("opencode",d["password"]),trust_env=False,timeout=2); assert r.is_success and r.json().get("version")=="2.0.17"' >/dev/null 2>&1; then break; fi
        sleep 1
    done
    test "$i" -lt 180
else
    for i in $(seq 1 75); do
        if docker exec "$client" test -s /case/settings/data/opencode-runtime/access.json; then break; fi
        sleep 1
    done
    test "$i" -lt 75
fi
epoch=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["start"])' "$out/seed.json")
permit_file=/case/permit.json
if [[ "$profile" == news && "$variant" == default ]]; then permit_file=/case/translation-permit.json; fi
rc=0
if [[ "$variant" == news-russian ]]; then
    docker exec "$client" /opt/venv/bin/python /code/deployment/e8/soak_news_prepare.py \
        --russian-worker --worker-readback --worker-wait-seconds 3600 --pinned-models --root /case/settings \
        --dsn-file /case/hub.dsn --inbox-dir /case/inboxes --control-dsn-file /case/control.dsn \
        --events-dsn-file /case/events.dsn --permit-file "$permit_file" --journal /case/journal \
        --start "$epoch" --hour 0 >"$out/prepare.json" 2>"$out/prepare-error.private" || exit $?
    if [[ "$variant" == news-russian ]]; then
        # Only replay after the Compose worker durably completed primary preparation.
        worker=$(dc ps -q news-prepare)
        instance=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["instance"])' "$out/seed.json")
        primary_observation=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["russian_duplicates"][0]["primary_observation_id"])' "$out/seed.json")
        mirror_observation=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["russian_duplicates"][0]["observation_id"])' "$out/seed.json")
        docker exec -i "$worker" /opt/venv/bin/python - \
            --instance "$instance" --primary-observation-id "$primary_observation" \
            --mirror-observation-id "$mirror_observation" \
            <"$code/deployment/e8/soak_news_worker_replay.py" >"$out/worker-replay.json" \
            2>"$out/worker-replay-error.private"
        docker pause "$worker" >"$out/worker-paused-after-replay.id"
        python3 - "$out/worker-replay.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1],encoding="utf-8"))
assert r.get("primary_state")=="no_candidate" and r.get("mirror_state")=="no_candidate"
assert r.get("model_calls")==0 and r.get("hub_counts_before")==r.get("hub_counts_after")
assert r.get("claim_count_before")==r.get("claim_count_after")
PY
    fi
else
    docker exec "$client" /opt/venv/bin/python "/code/deployment/e8/soak_${profile}_prepare.py" \
        "${prepare_args[@]}" --pinned-models --root /case/settings --dsn-file /case/hub.dsn \
        --inbox-dir /case/inboxes --control-dsn-file /case/control.dsn --events-dsn-file /case/events.dsn \
        --permit-file "$permit_file" --journal /case/journal --start "$epoch" --hour 0 \
        >"$out/prepare.json" 2>"$out/prepare-error.private" || rc=$?
fi
if [[ "$profile" == news ]]; then
    if [[ "$variant" == news-russian ]]; then
        if [[ "$rc" -ne 0 ]]; then exit "$rc"; fi
        test -s "$out/prepare.json"
        python3 - "$out/prepare.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1],encoding="utf-8"))
assert r.get("state")=="ready" and r.get("worker_state")=="completed" and r.get("verified") is True
assert r.get("translate_calls")==0 and r.get("madlad_enabled") is False
assert "translate" not in r.get("model_tasks",[])
assert set(r.get("language_tasks",[]))=={"language","language_review"}
negative=r.get("russian_negative_cases",[])
assert len(negative)==3
assert [row.get("item_index") for row in negative]==[1,2,3]
assert all(row.get("prepare_state")=="no_candidate" for row in negative)
assert all(row.get("material_created") is False and row.get("model_called") is False for row in negative)
PY
        draft_id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["draft_id"])' "$out/prepare.json")
        draft_revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["draft_revision"])' "$out/prepare.json")
        draft_sha256=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["draft_sha256"])' "$out/prepare.json")
        hub_database_scope=$(python3 -c 'import json,sys; a,b=(json.load(open(name))["hub_database_scope"] for name in sys.argv[1:]); assert a==b; print(a)' "$out/prepare.json" "$out/seed.json")
        [[ "$hub_database_scope" =~ ^[a-f0-9]{64}$ ]]
        docker exec "$client" /opt/venv/bin/python /code/deployment/e8/soak_dispatch.py \
            --profile news --database-scope "$hub_database_scope" --draft-id "$draft_id" --draft-revision "$draft_revision" \
            --draft-sha256 "$draft_sha256" --root /case/settings --inbox-dir /case/inboxes \
            --dsn-file /case/hub.dsn >"$out/dispatch.json" 2>"$out/dispatch-error.private"
        python3 - "$out/dispatch.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1],encoding="utf-8"))
routes=r.get("routes",{})
assert set(routes)=={"max","telegram"}
assert all(x.get("synthetic_readback") is True and x.get("attempts")==1 for x in routes.values())
PY
        exit 0
    fi
    if [[ "$rc" -ne 0 && "$rc" -ne 2 ]]; then exit "$rc"; fi
    test -s "$out/prepare.json" || exit 2
    state=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("state",""))' "$out/prepare.json")
    if [[ "$state" != review_required || "$rc" -ne 2 ]]; then exit 3; fi
    # The separate reviewer runs as UID 10001. A host redirect would make its input root:0600.
    docker exec -i "$client" /bin/sh -ec 'umask 077; set -C; cat > /case/prepare.json' <"$out/prepare.json"
    review_rc=0
    docker exec "$client" /opt/venv/bin/python /code/deployment/e8/soak_news_translation_review.py \
        --settings-root /case/settings --hub-dsn-file /case/hub.dsn --control-dsn-file /case/control.dsn \
        --events-dsn-file /case/events.dsn --claim-dsn-file /case/news-translation-api.dsn \
        --prepare-receipt-file /case/prepare.json --translation-permit-file /case/translation-permit.json \
        --fixture-rights-file /case/news-translation-rights.json >"$out/translation-review-only.json" \
        2>"$out/translation-review-only-error.private" || review_rc=$?
    rc=$review_rc
fi
exit "$rc"
