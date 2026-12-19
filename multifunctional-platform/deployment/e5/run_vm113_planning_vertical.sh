#!/bin/bash
# Disposable two-database acceptance for the scoped S19/S20 worker.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
profiles="$root/multifunctional-platform/profiles"
mountpoint -q /srv/max-postiz-e1
work=$(mktemp -d /srv/max-postiz-e1/e5-planning.XXXXXXXX)
run_id="e5-planning-${work##*.}"
run_id=${run_id,,}
base=max-postiz-editorial-e1:0.15.28
test "$(docker image inspect -f '{{.Id}}' "$base")" = sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
pg=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
for service in state-store job-api platform; do
    docker build --network none --pull=false --iidfile "$work/$service.id" \
       --build-arg "EDITORIAL_BASE=$base" -f "$profiles/Dockerfile.$service" "$root" >"$work/$service.log" 2>&1 || {
        tail -20 "$work/$service.log"; exit 1
    }
    echo "$service $(cat "$work/$service.id")"
done
browser_args=()
if [[ ${E5_SCHEDULE_BROWSER:-0} == 1 ]]; then
    ui=sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9
    adapter="$root/deployment/postiz-max"
    ui_inputs=()
    for file in editorial-manifest.json editorial.controller.ts profiles-panel.tsx; do
        ui_inputs+=(-v "$adapter/$file:/src/deployment/postiz-max/$file:ro")
    done
    docker run --rm --pull never --network none --read-only --tmpfs /tmp --cap-drop ALL \
        -e EDITORIAL_TOOLING=/app/node_modules "${ui_inputs[@]}" \
        -v "$here/build_schedule_browser_fixture.cjs:/src/multifunctional-platform/deployment/e5/build_schedule_browser_fixture.cjs:ro" \
        -v "$work:/out" --entrypoint node "$ui" /src/multifunctional-platform/deployment/e5/build_schedule_browser_fixture.cjs /out/browser
    browser_args=(-e E5_SCHEDULE_BROWSER_FIXTURE=/browser -v "$work/browser:/browser:ro"
                  -v "$here/schedule_browser_gateway.cjs:/probe/schedule_browser_gateway.cjs:ro")
fi
common=(--rm --pull never --network none --read-only --cap-drop ALL --tmpfs /tmp)
docker run "${common[@]}" --entrypoint /opt/venv/bin/python "$(cat "$work/state-store.id")" \
    -c 'from recipe_planning import _validator; import state_store_service; assert _validator("CoreReserveRecord")'
docker run "${common[@]}" --entrypoint /opt/venv/bin/python "$(cat "$work/job-api.id")" \
    -c 'from recipe_planning import _validator; import job_api_service; assert _validator("PrepPlanOutput")'

# Docker refuses overlapping subnets. Operators may select a different unused /28.
subnet=${E5_PLANNING_TEST_SUBNET:-198.18.45.0/28}
docker network create --internal --subnet "$subnet" "$run_id" >/dev/null
db="$run_id-pg"
cleanup(){
    docker rm -fv "$db" >/dev/null 2>&1 || true
    docker network rm "$run_id" >/dev/null
}
trap cleanup EXIT
docker run -d --pull never --name "$db" --network "$run_id" --network-alias plan-db \
   --mount type=volume,dst=/var/lib/postgresql/data -e POSTGRES_HOST_AUTH_METHOD=trust \
   -e POSTGRES_DB=plan_test "$pg" >/dev/null
for _ in {1..40}; do
    docker exec "$db" pg_isready -U postgres -d plan_test -h 127.0.0.1 >/dev/null && break
    sleep 1
done
docker exec "$db" createdb -U postgres unknown_test
image=$(cat "$work/platform.id")
for scenario in plan unknown; do
    docker run --rm --pull never --network "$run_id" --add-host state-store:127.0.0.1 --read-only --cap-drop ALL --tmpfs /tmp --shm-size=160m \
        -e HOME=/tmp "${browser_args[@]}" \
        -e EDITORIAL_CONTROL_TEST_DISPOSABLE=1 \
        -e "EDITORIAL_CONTROL_TEST_DSN=postgresql://postgres@plan-db:5432/${scenario}_test" \
        -v "$here/recipe_schedule_http_smoke.py:/probe/recipe_schedule_http_smoke.py:ro" \
        -v "$profiles/examples/recipes.json:/probe/recipes.json:ro" \
        -v "$here/planning_http_vertical.py:/probe/planning_http_vertical.py:ro" \
        -v "$here/../e8/seed_news_storage_admission.py:/probe/seed_news_storage_admission.py:ro" \
        -v "$here/normalizer_container_smoke.py:/probe/normalizer_container_smoke.py:ro" \
        -v "$profiles/state_store_schema.sql:/opt/editorial/profiles/state_store_schema.sql:ro" \
        -v "$profiles/job_api_schema.sql:/opt/editorial/profiles/job_api_schema.sql:ro" \
        --entrypoint /opt/venv/bin/python "$image" /probe/planning_http_vertical.py "--$scenario"
done
docker restart "$db" >/dev/null
for _ in {1..40}; do
    docker exec "$db" pg_isready -U postgres -d plan_test -h 127.0.0.1 >/dev/null && break
    sleep 1
done
sql="SELECT (SELECT count(*) FROM s03.command_receipt),(SELECT count(*) FROM s03.resource_head WHERE kind='slot'),(SELECT count(*) FROM s04.normalization_job WHERE state='succeeded')"
test "$(docker exec "$db" psql -At -U postgres -d plan_test -c "$sql")" = '2|2|2'
test "$(docker exec "$db" psql -At -U postgres -d unknown_test -c "$sql")" = '1|0|1'
echo E5_PLANNING_PG_RESTART_OK
