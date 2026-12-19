#!/bin/bash
# Run current NEWS A07 persistence code against socket-isolated PostgreSQL.
set -euo pipefail
umask 077
image=${1:?exact 0.15.28 profile API image ID required}
source=${2:?multifunctional-platform source root required}
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
test -f "$source/profiles/news_store.py"
test -f "$source/profiles/news_events.py"
test -f "$source/deployment/e4/a07_postgres_probe.py"
mountpoint -q /srv/max-postiz-e1

pg=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
expected_image=sha256:0cda862f6394659a78564b50cf5688c0e2c6c9bc16bb11ebb434d04797510dd0
test "$image" = "$expected_image"
test "$(docker image inspect "$pg" -f '{{.Id}}')" = "$pg"
test "$(docker run --rm --pull never --network none --entrypoint /opt/venv/bin/python "$image" -c 'import importlib.metadata as m; print(m.version("max-postiz-agent"))')" = 0.15.28

suffix=$(python3 -c 'import secrets; print(secrets.token_hex(6))')
db="e4-a07-db-$suffix"
trap 'docker rm -f "$db" >/dev/null 2>&1 || true' EXIT
docker run -d --rm --name "$db" --pull never --network none --memory 256m \
  --tmpfs /var/lib/postgresql/data:rw,nosuid,nodev,size=180m \
  -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_USER=postgres \
  -e POSTGRES_DB=e4_news_a07_fixture_test "$pg" >/dev/null
ready=0
for ((i=0;i<45;i++)); do
  if docker exec "$db" pg_isready -q -U postgres -d e4_news_a07_fixture_test; then ready=1; break; fi
  sleep 1
done
test "$ready" = 1

docker run --rm --pull never --network "container:$db" --read-only \
  --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 \
  --memory 384m --cpus 1 --user 10001:10001 \
  --tmpfs /tmp:rw,nosuid,nodev,size=32m \
  -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/run/profiles:/opt/editorial/profiles \
  -e EDITORIAL_NEWS_TEST_DSN=postgresql://postgres@127.0.0.1/e4_news_a07_fixture_test \
  --mount "type=bind,src=$source/profiles,dst=/run/profiles,readonly" \
  --mount "type=bind,src=$source/deployment/e4/a07_postgres_probe.py,dst=/run/a07_postgres_probe.py,readonly" \
  --entrypoint /opt/venv/bin/python "$image" /run/a07_postgres_probe.py
