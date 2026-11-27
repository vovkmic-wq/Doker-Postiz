#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

readonly ROOT=/srv/max-postiz-e1
readonly FIXTURE="$ROOT/integration"
readonly STATE="$ROOT/a20-prep-20261127"
readonly RECEIPTS="$STATE/receipts"
readonly RUN_DIR=/run/max-postiz-a20
readonly EDITORIAL_IMAGE=max-postiz-editorial-e1:0.15.28
readonly EDITORIAL_IMAGE_ID=sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
readonly POSTIZ_IMAGE=sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9
readonly POSTGRES_IMAGE=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
readonly REDIS_IMAGE=sha256:711ce61d970663b9dc4b0c4dcd2dee6d3d72c900f1a31b9599703dde61bf730a
readonly TEMPORAL_IMAGE=sha256:2277dbccadde9f01a0ce2376661363e1a77056ee1b940a0be7e3f7c4dac05be1
readonly ELASTIC_IMAGE=sha256:59cf58dd31db94adca71c93829a25bdd1d031ee80d9816a53880849fa1b706b8
readonly SUBNET=198.18.25.0/27
readonly MIN_MEMORY_KIB=$((6 * 1024 * 1024))
readonly MIN_ROOT_FREE_KIB=$((4 * 1024 * 1024))
readonly MIN_DATA_FREE_KIB=$((8 * 1024 * 1024))
readonly MIN_DOCKER_FREE_KIB=$((8 * 1024 * 1024))

phase=initial
project=
env_file=
compose_overlay=
receipt=
passed=0
failure_code=

fail() {
    failure_code=$1
    printf 'A20 blocked: %s\n' "$1" >&2
    exit 78
}

compose() {
    docker compose --project-name "$project" --env-file "$env_file" \
        --file "$FIXTURE/compose.yaml" \
        --file "$FIXTURE/postiz.yaml" \
        --file "$compose_overlay" "$@"
}

cleanup() {
    local exit_status=$?
    trap - EXIT INT TERM
    set +e
    if [[ -n "$project" && -n "$env_file" && -n "$compose_overlay" \
          && -f "$env_file" && -f "$compose_overlay" ]]; then
        compose down --remove-orphans >/dev/null 2>&1
    fi
    if [[ -n "$env_file" ]]; then rm -f -- "$env_file"; fi
    if [[ -n "$compose_overlay" ]]; then rm -f -- "$compose_overlay"; fi
    if (( passed == 0 )) && [[ -n "$receipt" ]]; then
        mkdir -p "$RECEIPTS"
        chmod 0700 "$RECEIPTS"
        printf '{"schema":"a20-synthetic-acceptance/v1","state":"failed","boot_id":"%s","phase":"%s","code":"%s","exit_code":%d,"external_publications":0}\n' \
            "${boot_id:-unknown}" "${phase:-unknown}" "${failure_code:-UNEXPECTED_EXIT}" \
            "$exit_status" >"$receipt.tmp"
        chmod 0600 "$receipt.tmp"
        mv -f -- "$receipt.tmp" "$receipt"
    fi
    exit "$exit_status"
}

need_image() {
    local reference=$1 expected=$2 actual
    actual=$(docker image inspect --format '{{.Id}}' "$reference" 2>/dev/null) \
        || fail "PINNED_IMAGE_MISSING"
    [[ "$actual" == "$expected" ]] || fail "PINNED_IMAGE_MISMATCH"
}

check_subnet_free() {
    local id cidrs
    if ip route show | grep -Fq '198.18.25.'; then
        fail "A20_SUBNET_ROUTE_CONFLICT"
    fi
    while IFS= read -r id; do
        [[ -n "$id" ]] || continue
        cidrs=$(docker network inspect --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' "$id")
        if [[ " $cidrs " == *" $SUBNET "* ]]; then
            fail "A20_SUBNET_IN_USE"
        fi
    done < <(docker network ls --quiet)
}

preflight() {
    local data_mount docker_root docker_mount memory_kib root_free data_free docker_free state
    mountpoint --quiet "$ROOT" || fail "EDITORIAL_VOLUME_NOT_MOUNTED"
    mountpoint --quiet /srv/editorial-containers || fail "DOCKER_VOLUME_NOT_MOUNTED"
    [[ -f "$FIXTURE/compose.yaml" && -f "$FIXTURE/postiz.yaml" \
       && -f "$FIXTURE/inputs/integration.py" \
       && -f "$FIXTURE/inputs/science/project/tests/test_e1_continuous_fixture.py" ]] \
       || fail "E1_FIXTURE_INCOMPLETE"

    docker_root=$(docker info --format '{{.DockerRootDir}}')
    [[ "$docker_root" == /srv/editorial-containers/docker ]] || fail "DOCKER_ROOT_PATH_MISMATCH"
    data_mount=$(findmnt --noheadings --output TARGET --target "$ROOT")
    docker_mount=$(findmnt --noheadings --output TARGET --target "$docker_root")
    [[ "$data_mount" == "$ROOT" && "$docker_mount" == /srv/editorial-containers ]] \
        || fail "DATA_OR_DOCKER_ROOT_NOT_ON_EXPECTED_VOLUME"

    root_free=$(df --output=avail --block-size=1K / | tail -n 1 | tr -d ' ')
    data_free=$(df --output=avail --block-size=1K "$ROOT" | tail -n 1 | tr -d ' ')
    docker_free=$(df --output=avail --block-size=1K "$docker_root" | tail -n 1 | tr -d ' ')
    (( root_free >= MIN_ROOT_FREE_KIB )) || fail "ROOT_DISK_GUARD"
    (( data_free >= MIN_DATA_FREE_KIB )) || fail "EDITORIAL_DISK_GUARD"
    (( docker_free >= MIN_DOCKER_FREE_KIB )) || fail "DOCKER_DISK_GUARD"
    memory_kib=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
    (( memory_kib >= MIN_MEMORY_KIB )) || fail "MEMORY_GUARD"

    need_image "$EDITORIAL_IMAGE" "$EDITORIAL_IMAGE_ID"
    need_image "$POSTIZ_IMAGE" "$POSTIZ_IMAGE"
    need_image "$POSTGRES_IMAGE" "$POSTGRES_IMAGE"
    need_image "$REDIS_IMAGE" "$REDIS_IMAGE"
    need_image "$TEMPORAL_IMAGE" "$TEMPORAL_IMAGE"
    need_image "$ELASTIC_IMAGE" "$ELASTIC_IMAGE"

    state=$(systemctl is-enabled max-postiz-editorial.service 2>/dev/null || true)
    [[ "$state" == disabled ]] || fail "LEGACY_HOST_WORKER_NOT_DISABLED"
    state=$(systemctl is-active max-postiz-editorial.service 2>/dev/null || true)
    [[ "$state" == inactive ]] || fail "LEGACY_HOST_WORKER_ACTIVE"
    state=$(systemctl is-enabled max-postiz-editorial-restart.path 2>/dev/null || true)
    [[ "$state" == disabled ]] || fail "LEGACY_RESTART_WATCHER_NOT_DISABLED"
    state=$(systemctl is-active max-postiz-editorial-restart.path 2>/dev/null || true)
    [[ "$state" == inactive ]] || fail "LEGACY_RESTART_WATCHER_ACTIVE"
    if ss --listening --tcp --numeric --no-header | grep -Eq ':(8092|8090|8000)[[:space:]]'; then
        fail "LEGACY_EDITORIAL_PORT_ACTIVE"
    fi
    check_subnet_free

    printf 'A20 preflight ok: agent=0.15.28 data_and_docker_volumes=yes internal_subnet=%s memory_available_kib=%s root_free_kib=%s data_free_kib=%s docker_free_kib=%s\n' \
        "$SUBNET" "$memory_kib" "$root_free" "$data_free" "$docker_free"
}

write_env() {
    local destination=$1
    {
        printf 'E1_POSTIZ_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)"
        printf 'E1_POSTIZ_JWT_SECRET=%s\n' "$(openssl rand -hex 32)"
        printf 'E1_INTERNAL_KEY=%s\n' "$(openssl rand -hex 32)"
        printf 'E1_POSTIZ_OWNER_SECRET=%s\n' "$(openssl rand -hex 32)"
        printf 'E1_REDIS_IMAGE=%s\n' "$REDIS_IMAGE"
        printf 'E1_TEMPORAL_IMAGE=%s\n' "$TEMPORAL_IMAGE"
        printf 'E1_ES_IMAGE=%s\n' "$ELASTIC_IMAGE"
    } >"$destination"
    chmod 0600 "$destination"
}

run_once() {
    local result worker_hash network_internal identity owner organization

    mkdir -p "$RECEIPTS" "$RUN_DIR"
    chmod 0700 "$STATE" "$RECEIPTS" "$RUN_DIR"
    printf '%s\n' "$project" >"$RUN_DIR/project"
    chmod 0600 "$RUN_DIR/project"
    env_file="$RUN_DIR/postiz.env"
    compose_overlay="$RUN_DIR/compose.network.yaml"
    printf '%s\n' \
        'services:' \
        '  fixture-db:' \
        '    mem_limit: 512m' \
        '    cpus: "0.5"' \
        '  editorial-integration:' \
        '    mem_limit: 1g' \
        '    cpus: "1.0"' \
        '  postiz-db:' \
        '    mem_limit: 512m' \
        '    cpus: "0.5"' \
        '  redis:' \
        '    mem_limit: 256m' \
        '    cpus: "0.25"' \
        '  elasticsearch:' \
        '    mem_limit: 768m' \
        '    cpus: "0.5"' \
        '  temporal:' \
        '    mem_limit: 512m' \
        '    cpus: "0.5"' \
        '  postiz:' \
        '    mem_limit: 1536m' \
        '    cpus: "1.5"' \
        '  editorial-api:' \
        '    mem_limit: 512m' \
        '    cpus: "0.5"' \
        'networks:' \
        '  fixture:' \
        '    ipam:' \
        '      config:' \
        "        - subnet: $SUBNET" >"$compose_overlay"
    chmod 0600 "$compose_overlay"
    write_env "$env_file"
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    phase=compose_preflight
    check_subnet_free
    compose config --quiet
    if compose config --format json | grep -Eq '"ports"[[:space:]]*:'; then
        fail "PUBLISHED_PORT_FORBIDDEN"
    fi

    phase=continuous_fixture
    compose up --pull never --detach --wait fixture-db
    network_internal=$(docker network inspect --format '{{.Internal}}' "${project}_fixture")
    [[ "$network_internal" == true ]] || fail "FIXTURE_NETWORK_NOT_INTERNAL"
    if ! compose run --pull never --no-deps \
        --env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
        --env PYTHONPATH=/inputs/science/libs:/inputs/science/project \
        --env TEST_DATABASE_URL=postgresql+psycopg://mobile_test@fixture-db:5432/editorial_mobile_fixture \
        --volume "$FIXTURE/inputs/science/project/migrations:/opt/venv/lib/python3.12/migrations:ro" \
        --volume "$FIXTURE/inputs/science/project/alembic.ini:/opt/venv/lib/python3.12/alembic.ini:ro" \
        --entrypoint /opt/venv/bin/python editorial-integration \
        -m pytest -q -p no:cacheprovider \
        /inputs/science/project/tests/test_e1_continuous_fixture.py \
        /inputs/science/project/tests/test_hourly_reserve_controller.py::test_postgres_inflight_models_and_dispatch_use_independent_claims \
        /inputs/science/project/tests/test_hourly_reserve_controller.py::test_postgres_idle_cycles_do_not_load_full_history \
        >"$RUN_DIR/continuous.log" 2>&1; then
        fail "CONTINUOUS_FIXTURE_FAILED"
    fi
    grep -Eq '3 passed' "$RUN_DIR/continuous.log" || fail "CONTINUOUS_FIXTURE_RESULT_INVALID"

    phase=native_postiz_fixture
    compose up --pull never --detach --wait postiz-db redis elasticsearch temporal
    compose run --pull never --no-deps --entrypoint pnpm postiz \
        exec prisma db push --skip-generate \
        --schema ./libraries/nestjs-libraries/src/database/prisma/schema.prisma \
        >"$RUN_DIR/postiz-schema.log" 2>&1 || fail "POSTIZ_SCHEMA_SETUP_FAILED"
    compose up --pull never --detach --wait postiz
    identity=$(compose run --pull never --no-deps editorial-integration identity)
    local owner_re='"owner"[[:space:]]*:[[:space:]]*"([A-Za-z0-9_-]{1,128})"'
    local organization_re='"organization"[[:space:]]*:[[:space:]]*"([A-Za-z0-9_-]{1,128})"'
    if [[ "$identity" =~ $owner_re ]]; then
        owner=${BASH_REMATCH[1]}
    else
        fail "SYNTHETIC_OWNER_ID_INVALID"
    fi
    if [[ "$identity" =~ $organization_re ]]; then
        organization=${BASH_REMATCH[1]}
    else
        fail "SYNTHETIC_ORGANIZATION_ID_INVALID"
    fi
    printf 'E1_OWNER_ID=%s\nE1_ORG_ID=%s\n' "$owner" "$organization" >>"$env_file"
    compose up --pull never --detach --wait --force-recreate editorial-api postiz
    if ! result=$(compose run --pull never --no-deps editorial-integration worker); then
        fail "NATIVE_POSTIZ_FIXTURE_FAILED"
    fi
    for expected in \
        '"postgresql"[[:space:]]*:[[:space:]]*"passed"' \
        '"editorial_api"[[:space:]]*:[[:space:]]*"passed"' \
        '"browser_sandbox"[[:space:]]*:[[:space:]]*"passed"' \
        '"synthetic_dispatches"[[:space:]]*:[[:space:]]*1' \
        '"repeated_dispatches"[[:space:]]*:[[:space:]]*0' \
        '"external_publications"[[:space:]]*:[[:space:]]*0' \
        '"native_max_fixture"[[:space:]]*:[[:space:]]*true' \
        '"postiz_http"[[:space:]]*:[[:space:]]*true' \
        '"postiz_bridge_pause"[[:space:]]*:[[:space:]]*true'; do
        [[ "$result" =~ $expected ]] || fail "NATIVE_POSTIZ_RESULT_INVALID"
    done
    worker_hash=$(printf '%s' "$result" | sha256sum | awk '{print $1}')
    [[ "$worker_hash" =~ ^[a-f0-9]{64}$ ]] || fail "WORKER_RECEIPT_HASH_INVALID"

    phase=cleanup
    compose down --remove-orphans >/dev/null || fail "COMPOSE_CLEANUP_FAILED"
    [[ -z "$(docker ps --all --quiet --filter "label=com.docker.compose.project=$project")" ]] \
        || fail "COMPOSE_CONTAINERS_REMAIN"
    if docker network inspect "${project}_fixture" >/dev/null 2>&1; then
        fail "COMPOSE_NETWORK_REMAINS"
    fi

    phase=receipt
    receipt_tmp="$receipt.tmp"
    printf '{"schema":"a20-synthetic-acceptance/v1","state":"passed","boot_id":"%s","agent_version":"0.15.28","e1_image_id":"%s","postiz_image_id":"%s","continuous_fixture_tests":3,"native_postiz":"passed","synthetic_dispatches":1,"repeated_dispatches":0,"external_publications":0,"network_internal":true,"network_subnet":"%s","worker_result_sha256":"%s","legacy_host_worker":"disabled_inactive"}\n' \
        "$boot_id" "$EDITORIAL_IMAGE_ID" "$POSTIZ_IMAGE" "$SUBNET" "$worker_hash" \
        >"$receipt_tmp"
    chmod 0600 "$receipt_tmp"
    mv -- "$receipt_tmp" "$receipt"
    passed=1
    printf 'A20 result=passed version=0.15.28 synthetic_dispatches=1 repeats=0 external_publications=0 receipt_sha256=%s\n' \
        "$(sha256sum "$receipt" | awk '{print $1}')"
}

cleanup_only() {
    local saved_project
    [[ -d "$RUN_DIR" ]] || return 0
    [[ -f "$RUN_DIR/project" && -f "$RUN_DIR/postiz.env" \
       && -f "$RUN_DIR/compose.network.yaml" ]] || return 0
    saved_project=$(cat "$RUN_DIR/project")
    [[ "$saved_project" =~ ^a20e1_[a-f0-9]{12}$ ]] || return 0
    project=$saved_project
    env_file="$RUN_DIR/postiz.env"
    compose_overlay="$RUN_DIR/compose.network.yaml"
    compose down --remove-orphans >/dev/null 2>&1 || true
}

prepare_run_identity() {
    local boot_short
    boot_id=$(cat /proc/sys/kernel/random/boot_id | tr -d '-')
    [[ "$boot_id" =~ ^[a-f0-9]{32}$ ]] || fail "BOOT_ID_INVALID"
    boot_short=${boot_id:0:12}
    project="a20e1_${boot_short}"
    receipt="$RECEIPTS/${boot_id}.json"
    [[ ! -e "$receipt" ]] || fail "A20_ALREADY_RAN_THIS_BOOT"
    mkdir -p "$RECEIPTS"
    chmod 0700 "$STATE" "$RECEIPTS"
}

case "${1:-run}" in
    preflight) preflight ;;
    run)
        prepare_run_identity
        trap cleanup EXIT
        trap 'exit 130' INT
        trap 'exit 143' TERM
        preflight
        run_once
        ;;
    cleanup) cleanup_only ;;
    *) printf 'Usage: %s [preflight|run|cleanup]\n' "$0" >&2; exit 64 ;;
esac
