#!/bin/sh
# Offline PostgreSQL restore probe using the existing E1 fixture.
set -eu
mountpoint -q /srv/max-postiz-e1
cd /srv/max-postiz-e1/integration
project=maxpostiz-e2-backup
dc() { docker compose -f compose.yaml -p "$project" "$@"; }
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
umask 077
dump=$(mktemp "$PWD/backup-fixture.XXXXXX")
cleanup() {
    dc down --remove-orphans
    rm -f -- "$dump"
}
trap cleanup EXIT
dc up --pull never -d --wait fixture-db
dc run --rm --no-deps --pull never editorial-integration
dc exec -T fixture-db pg_dump -U mobile_test -Fc editorial_mobile_fixture >"$dump"
dc exec -T fixture-db createdb -U mobile_test editorial_mobile_fixture_restore
dc exec -T fixture-db pg_restore -U mobile_test --exit-on-error -d editorial_mobile_fixture_restore <"$dump"
snapshot() {
    dc exec -T fixture-db psql -v ON_ERROR_STOP=1 -U mobile_test -d "$1" -Atc \
      "SELECT md5(jsonb_agg(to_jsonb(d) ORDER BY d.id)::text) FROM hub_dispatches d"
}
original=$(snapshot editorial_mobile_fixture)
restored=$(snapshot editorial_mobile_fixture_restore)
test -n "$original"
test "$original" = "$restored"
dc exec -T fixture-db psql -v ON_ERROR_STOP=1 -U mobile_test -d editorial_mobile_fixture_restore -Atc \
    "SELECT count(*) FROM hub_dispatches WHERE state='unknown' AND attempts=1" | grep -qx 1
echo "E2_BACKUP_RESTORE_OK"
