#!/bin/bash
# Provision new private test data stores for the native E5/E6 browser checkpoints.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
source=$(cd "$here/../.." && pwd)
mountpoint -q /srv/max-postiz-e1
case "${1-}" in
  finance|finance-cbr|finance-observe|finance-withdraw)
    kind=finance; alias=digest-db; subnet=198.18.47.0/28
    image=sha256:1cf40158e618059e2c60e000616421b2cf92c7250135b805c9797161f5fb2bfe ;;
  recipes)
    kind=recipes; alias=plan-db; subnet=198.18.48.0/28
    image=sha256:e39041502f90d4e07d7acf65328541e6f83de0c88d1a261f9009d150e48be0c6 ;;
  *) exit 2 ;;
esac
net=e56-$kind-seed
if [[ $1 == finance-cbr ]]; then
    net=e56-finance-cbr-seed
    subnet=198.18.47.16/28
fi
db=$net-db
database=e56_${kind}_test
work=/srv/max-postiz-e1/$net
pg=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
if [[ $1 == finance-observe || $1 == finance-withdraw ]]; then
    mode=--observe-e56
    if [[ $1 == finance-withdraw ]]; then mode=--withdraw-e56; fi
    docker run --rm --pull never --network "$net" --read-only --user 10001:10001 --cap-drop ALL \
        --memory 192m --tmpfs /tmp -e HOME=/tmp -e PYTHONPATH=/src/profiles:/probe \
        -v "$work/output/view/profile.json:/view/profile.json:ro" \
        -v "$work/setup/setup-dsn:/run/secrets/setup_dsn:ro" -v "$source/profiles:/src/profiles:ro" \
        -v "$source/deployment/e5/recipe_schedule_http_smoke.py:/probe/recipe_schedule_http_smoke.py:ro" \
        -v "$here/provision_finance_reader.py:/probe/provision_finance_reader.py:ro" \
        -v "$source/deployment/e8/seed_news_storage_admission.py:/probe/seed_news_storage_admission.py:ro" \
        -v "$here/finance_digest_http_smoke.py:/probe/finance_digest_http_smoke.py:ro" \
        --entrypoint /opt/venv/bin/python "$image" /probe/finance_digest_http_smoke.py "$mode" /view
    exit 0
fi
test ! -e "$work"
test -z "$(docker ps -aq --filter name=^/$db$)"
test -z "$(docker network ls -q --filter name=^$net$)"
if docker volume inspect "$net-data" >/dev/null 2>&1; then exit 2; fi
docker image inspect "$image" "$pg" >/dev/null
if [[ "$kind" == recipes ]]; then
    state=sha256:b5024816ebb56500ba425701fa4e1597a511df9559c731178aed54933990d7e0
    docker image inspect "$state" >/dev/null
    test -z "$(docker ps -aq --filter name=^/e56-recipe-s03$)"
    test -z "$(docker network ls -q --filter name=^e56-recipe-schedule$)"
fi
mkdir "$work"
install -d -m 700 "$work/setup" "$work/output"
chown 10001:10001 "$work/output"
python3 - "$work/setup" "$alias" "$database" <<'PY'
from pathlib import Path
import secrets
import sys

folder = Path(sys.argv[1])
password = secrets.token_hex(32)
(folder / "pgpass").write_text(password)
(folder / "setup-dsn").write_text(f"postgresql://postgres:{password}@{sys.argv[2]}/{sys.argv[3]}")
PY
chmod 400 "$work/setup/"*
chown 999:999 "$work/setup/pgpass"
chown 10001:10001 "$work/setup/setup-dsn"
docker network create --internal --subnet "$subnet" "$net" >/dev/null
docker run -d --name "$db" --network "$net" --network-alias "$alias" --memory 320m --cpus 1 --pull never \
    -e POSTGRES_PASSWORD_FILE=/run/secrets/pgpass -e "POSTGRES_DB=$database" \
    -v "$work/setup/pgpass:/run/secrets/pgpass:ro" -v "$net-data:/var/lib/postgresql/data" "$pg" >/dev/null
for i in {1..30}; do
    docker exec "$db" pg_isready -U postgres -h 127.0.0.1 >/dev/null && break
    sleep 1
done
docker exec "$db" pg_isready -U postgres -h 127.0.0.1 >/dev/null
common=(--rm --pull never --network "$net" --user 10001:10001 --cap-drop ALL --read-only --memory 384m --tmpfs /tmp -e HOME=/tmp
  -v "$work/output:/out" -v "$work/setup/setup-dsn:/run/secrets/setup_dsn:ro"
  -v "$source/deployment/e5/recipe_schedule_http_smoke.py:/probe/recipe_schedule_http_smoke.py:ro"
  --entrypoint /opt/venv/bin/python)
if [[ "$kind" == finance ]]; then
    mode=--seed-e56
    if [[ $1 == finance-cbr ]]; then mode=--seed-e56-cbr; fi
    docker run "${common[@]}" -e PYTHONPATH=/src/profiles:/probe \
        -v "$source/profiles:/src/profiles:ro" -v "$source/profiles/examples/finance.json:/probe/finance.json:ro" \
        -v "$here/provision_finance_reader.py:/probe/provision_finance_reader.py:ro" \
        -v "$source/deployment/e8/seed_news_storage_admission.py:/probe/seed_news_storage_admission.py:ro" \
        -v "$here/finance_digest_http_smoke.py:/probe/finance_digest_http_smoke.py:ro" \
        "$image" /probe/finance_digest_http_smoke.py "$mode" /out/view
    exit 0
fi
docker run "${common[@]}" --add-host state-store:127.0.0.1 -e EDITORIAL_CONTROL_TEST_DISPOSABLE=1 \
    -v "$source/profiles/examples/recipes.json:/probe/recipes.json:ro" \
    -v "$source/deployment/e5/normalizer_container_smoke.py:/probe/normalizer_container_smoke.py:ro" \
    -v "$source/deployment/e5/planning_http_vertical.py:/probe/planning_http_vertical.py:ro" \
    -v "$source/deployment/e8/seed_news_storage_admission.py:/probe/seed_news_storage_admission.py:ro" \
    -v "$source/profiles/state_store_schema.sql:/opt/editorial/profiles/state_store_schema.sql:ro" \
    -v "$source/profiles/job_api_schema.sql:/opt/editorial/profiles/job_api_schema.sql:ro" \
    "$image" /probe/planning_http_vertical.py --seed-e56 /out/view
view="$work/output/view"
docker network create --internal --subnet 198.18.48.16/28 e56-recipe-schedule >/dev/null
docker run -d --name e56-recipe-s03 --network "$net" --pull never --user 10001:10001 \
  --read-only --tmpfs /tmp --cap-drop ALL --memory 256m --cpus 1 -e HOME=/tmp \
  -e S03_HOST=0.0.0.0 -e S03_PORT=18003 -e S03_DATABASE_DSN_FILE=/run/secrets/reader-dsn \
  -e S03_CREDENTIALS_FILE=/run/secrets/credentials.json -e S03_PIN_KEYS_FILE=/run/secrets/pin-keys.json \
  -e S03_PERMIT_KEY_FILE=/run/secrets/permit-key -v "$view/reader-dsn:/run/secrets/reader-dsn:ro" \
  -v "$view/credentials.json:/run/secrets/credentials.json:ro" -v "$view/pin-keys.json:/run/secrets/pin-keys.json:ro" \
  -v "$view/permit-key:/run/secrets/permit-key:ro" "$state" >/dev/null
docker network connect --alias state-store e56-recipe-schedule e56-recipe-s03
