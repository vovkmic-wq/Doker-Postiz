#!/bin/sh
# Restore the four paused VM113 profiles into a fresh PostgreSQL server with no TCP.
set -eu
umask 077
mountpoint -q /srv/max-postiz-e1
source_db=e3-control-profile-control-postgres-1
admin=profile_control
database=editorial_control
profiles="news recipes finance trend-media"
project=$(docker inspect -f '{{ index .Config.Labels "com.docker.compose.project" }}' "$source_db")
test "$project" = e3-control
image=$(docker inspect -f '{{.Image}}' "$source_db")
sql() {
    docker exec "$1" psql -X -v ON_ERROR_STOP=1 -At -U "$2" -d "$database" -c "$3"
}
count=$(sql "$source_db" "$admin" "SELECT count(*) FROM editorial_control.instances")
test "$count" = 4
work=$(mktemp -d /srv/max-postiz-e1/e8-e3-registry.XXXXXXXX)
restore="e8-registry-restore-${work##*.}"
archive="$work/control.dump"
summary() {
    for table in schema_meta api_role_instances instances profile_revisions commands target_bindings target_binding_commands profile_activation_state profile_activation_events; do
        sql "$1" "$admin" "SELECT '$table', count(*), md5(coalesce(jsonb_agg(to_jsonb(r) ORDER BY to_jsonb(r)::text)::text, '[]')) FROM editorial_control.$table r"
    done
}
summary "$source_db" > "$work/source.before"
docker exec "$source_db" pg_dump -U "$admin" --format=custom --schema=editorial_control "$database" > "$archive"
test -s "$archive"
(cd "$work" && sha256sum control.dump > control.sha256)
# Local trust is limited to the private Unix socket in this disposable container.
docker run --name "$restore" --rm --network none --memory 240m -d \
    --tmpfs /var/lib/postgresql/data:rw,size=140m \
    -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_USER="$admin" -e POSTGRES_DB="$database" \
    "$image" postgres -c listen_addresses='' >/dev/null
trap 'docker rm -f "$restore" >/dev/null 2>&1 || true' EXIT
# Wait for the final server; the temporary init server accepts local sockets too.
i=0
until docker exec "$restore" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"'; do
    i=$((i + 1))
    test "$i" -lt 60
    sleep 1
done
for profile in $profiles; do
    role="api_e3_$(printf %s "$profile" | tr - _)"
    sql "$restore" "$admin" "CREATE ROLE $role LOGIN NOSUPERUSER NOBYPASSRLS" >/dev/null
done
(cd "$work" && sha256sum -c control.sha256)
docker exec -i "$restore" pg_restore --exit-on-error -U "$admin" -d "$database" < "$archive"
summary "$source_db" > "$work/source.after"
summary "$restore" > "$work/restored"
cmp "$work/source.before" "$work/source.after"
cmp "$work/source.before" "$work/restored"
for profile in $profiles; do
    role="api_e3_$(printf %s "$profile" | tr - _)"
    id="e3-$profile"
    # The restricted role must see precisely its own current revision after restore.
    current=$(sql "$source_db" "$admin" "SELECT current_revision FROM editorial_control.instances WHERE instance_id='$id'")
    test -n "$current"
    visible=$(sql "$restore" "$role" "SELECT instance_id || ' ' || current_revision FROM editorial_control.instances")
    test "$visible" = "$id $current"
done
printf 'E8_E3_REGISTRY_RESTORED profiles=4 tables=9 restricted_roles=4 archive_sha256=%s\n' "$(cut -d' ' -f1 "$work/control.sha256")"
