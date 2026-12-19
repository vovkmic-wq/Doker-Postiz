#!/bin/bash
# Isolated financial digest acceptance. The only application network is internal.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
mountpoint -q /srv/max-postiz-e1
work=$(mktemp -d /srv/max-postiz-e1/e6-view.XXXXXXXX)
id="e6-view-${work##*.}"
id=${id,,}
base=max-postiz-editorial-e1:0.15.28
test "$(docker image inspect -f '{{.Id}}' "$base")" = sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
pg=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
ui=sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9
docker build --network none --pull=false --iidfile "$work/api.id" --build-arg "EDITORIAL_BASE=$base" -f "$root/multifunctional-platform/profiles/Dockerfile" "$root" >"$work/build.log" 2>&1 || { tail -30 "$work/build.log"; exit 1; }
echo "profile-api $(cat "$work/api.id")"
docker run --rm --pull never --network none --read-only --tmpfs /tmp --cap-drop ALL -e EDITORIAL_TOOLING=/app/node_modules \
    -v "$root/deployment/postiz-max:/src/deployment/postiz-max:ro" -v "$here/../e5:/src/multifunctional-platform/deployment/e5:ro" \
    -v "$work:/out" --entrypoint node "$ui" /src/multifunctional-platform/deployment/e5/build_schedule_browser_fixture.cjs /out/browser finance
docker network create --internal --subnet "${E6_VIEW_TEST_SUBNET:-198.18.46.0/28}" "$id" >/dev/null
cleanup(){
    docker rm -fv "$id-db" >/dev/null 2>&1 || true
    docker network rm "$id" >/dev/null
}
trap cleanup EXIT
docker run -d --pull never --network "$id" --name "$id-db" --network-alias digest-db -e POSTGRES_HOST_AUTH_METHOD=trust \
    -e POSTGRES_DB=finance_view_test "$pg" >/dev/null
for _ in {1..50}; do
    docker exec "$id-db" pg_isready -h 127.0.0.1 -U postgres -d finance_view_test >/dev/null && break
    sleep 1
done
docker run --rm --pull never --network "$id" --read-only --tmpfs /tmp --shm-size=160m --cap-drop ALL -e HOME=/tmp \
    -v "$work/browser:/browser:ro" -v "$here/../e5/schedule_browser_gateway.cjs:/probe/schedule_browser_gateway.cjs:ro" \
    -v "$here/../e5/recipe_schedule_http_smoke.py:/probe/recipe_schedule_http_smoke.py:ro" \
    -v "$here/provision_finance_reader.py:/probe/provision_finance_reader.py:ro" \
    -v "$here/../e8/seed_news_storage_admission.py:/probe/seed_news_storage_admission.py:ro" \
    -v "$here/finance_digest_http_smoke.py:/probe/finance_digest_http_smoke.py:ro" \
    -v "$root/multifunctional-platform/profiles/examples/finance.json:/probe/finance.json:ro" \
    --entrypoint /opt/venv/bin/python "$(cat "$work/api.id")" /probe/finance_digest_http_smoke.py
