#!/bin/bash
# One exact synthetic MAX/Telegram delivery each using ordinary Hub quality and due processing.
set -euo pipefail
umask 077
image=${1:?pinned agent image ID}
source=${2:?approved 0.15.28 settings source tree}
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ && -f "$source/pyproject.toml" ]]
mountpoint -q /srv/max-postiz-e1
here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d /srv/max-postiz-e1/e8-hub-routes.XXXXXXXX)
echo "workspace=$out"
mkdir "$out/pg" "$out/fixture"
chown 10001:10001 "$out/fixture"
db=$(docker run -d --pull never --network none --name "e8-hub-${out##*.}" --restart=no --memory 256m \
    --mount "type=bind,src=$out/pg,dst=/var/lib/postgresql/data" -e POSTGRES_HOST_AUTH_METHOD=trust \
    sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f)
trap 'docker stop "$db" >/dev/null' EXIT
echo "$db" > "$out/db.id"
for ((i=0;i<45;i++)); do
    if docker exec "$db" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres'; then break; fi
    sleep 1
done
docker exec "$db" createdb -U postgres e8_routes_fixture
printf '%s\n' 'postgresql://postgres@127.0.0.1/e8_routes_fixture' > "$out/fixture/hub-dsn"
chown 10001:10001 "$out/fixture/hub-dsn"
printf 'APP_AUTH_SECRET=%s\n' "$(openssl rand -hex 32)" > "$out/fixture.env"
opts=(--rm --pull never --network "container:$db" --read-only --user 10001:10001 --cap-drop ALL
    --security-opt no-new-privileges --tmpfs /tmp --memory 384m --env-file "$out/fixture.env"
    -e DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1/e8_routes_fixture -e E8_SYNTHETIC_TRANSPORT=1
    --mount "type=bind,src=$out/fixture,dst=/fixture"
    --mount "type=bind,src=$here,dst=/run/e8,readonly"
    --mount "type=bind,src=$source,dst=/source,readonly" --entrypoint /opt/venv/bin/python)
docker run "${opts[@]}" "$image" /run/e8/soak_hub_setup.py --source /source --app /source/config/app.example.json \
    --root /fixture/settings --inbox-dir /fixture/inboxes --dsn-file /fixture/hub-dsn --profile news > "$out/setup.json"
docker run "${opts[@]}" "$image" /run/e8/soak_transport_probe.py --root /fixture/settings > "$out/draft.json"
draft=$(python3 -c 'import json,sys,uuid; print(str(uuid.UUID(json.load(open(sys.argv[1]))["draft_id"])))' "$out/draft.json")
docker run "${opts[@]}" "$image" /run/e8/soak_dispatch.py --draft-id "$draft" --root /fixture/settings \
    --inbox-dir /fixture/inboxes --dsn-file /fixture/hub-dsn > "$out/dispatch.json"
docker run "${opts[@]}" "$image" /run/e8/soak_backlog.py --dsn-file /fixture/hub-dsn > "$out/backlog.json"
cat "$out/dispatch.json" "$out/backlog.json"
