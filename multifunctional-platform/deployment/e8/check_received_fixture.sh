#!/bin/bash
# Boot only PostgreSQL; restore solely from the received private fixture directory.
set -euo pipefail
umask 077
mountpoint -q /srv/max-postiz-e1
[[ "$1" =~ ^/srv/max-postiz-e1/e8-from-windows\.[a-zA-Z0-9]+$ && "$2" =~ ^sha256:[a-f0-9]{64}$ ]]
cd "$1"
db=(e8-instance-databases.*); files=(e8-editorial-files.*); control=(e8-e3-registry.*)
test "${#db[@]}:${#files[@]}:${#control[@]}" = 1:1:1
(cd "$control" && sha256sum -c --status control.sha256)
work=$(mktemp -d "$PWD/drill.XXXXXXXX")
server="e8-offhost-pg-${work##*.}"
start=$SECONDS
docker run -d --pull never --rm --network none --memory 320m --name "$server" \
    --tmpfs /var/lib/postgresql/data:rw,size=256m -e POSTGRES_HOST_AUTH_METHOD=trust \
    "$2" postgres -c listen_addresses='' >/dev/null
trap 'docker rm -f "$server" >/dev/null' EXIT
for ((i=0;i<60;i++)); do
    if docker exec "$server" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres'; then break; fi
    sleep 1
done
pg() { docker exec "$server" psql -X -At -U postgres -v ON_ERROR_STOP=1 -d "$1" -c "$2"; }
fingerprint() {
    LC_ALL=C awk '
        /^COPY / && !copy {copy=$0; print "table", copy; next}
        copy && $0=="\\." {copy=""; next}
        copy {print copy "\t" $0; next}
        /^SELECT pg_catalog.setval\(/ {print}
        /^SELECT pg_catalog.lo_|^ALTER LARGE OBJECT|^INSERT INTO/ {exit 2}
        END {if (copy) exit 1}
    ' | LC_ALL=C sort -T "$work" | sha256sum | cut -d' ' -f1
}
for role in editorial postiz profile_control api_e3_news api_e3_recipes api_e3_finance api_e3_trend_media; do
    pg postgres "CREATE ROLE $role LOGIN NOSUPERUSER NOBYPASSRLS" >/dev/null
done
pg postgres 'CREATE DATABASE editorial_control OWNER profile_control' >/dev/null
docker exec -i "$server" pg_restore --exit-on-error -U postgres -d editorial_control < "$control/control.dump"
for p in news recipes finance trend-media; do
    short=${p//-/_}
    scope=$(docker exec "$server" psql -X -At -v ON_ERROR_STOP=1 -U "api_e3_$short" -d editorial_control -c "SELECT instance_id FROM editorial_control.instances")
    test "$scope" = "e3-$p"
    for name in "e3_${short}_editorial" postiz temporal; do
        archive="$db/$p-$name.dump"
        expected=$(awk -v p="$p" -v n="$name" '$1==p && $2==n {print $3}' "$db/restore.receipt")
        test "$(sha256sum "$archive" | cut -d' ' -f1)" = "$expected"
        target="dr_${short}_$name"
        pg postgres "CREATE DATABASE $target" >/dev/null
        docker exec -i "$server" pg_restore --exit-on-error -U postgres -d "$target" < "$archive"
        count=$(pg "$target" "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')")
        test "$count" -gt 0
        expected_data=$(docker exec -i "$server" pg_restore --data-only --no-owner --no-privileges -f - < "$archive" | fingerprint)
        restored_data=$(docker exec "$server" pg_dump --data-only -U postgres "$target" | fingerprint)
        test "$restored_data" = "$expected_data"
    done
    expected=$(awk -v p="$p" '$2==p {print $1}' "$files/restore.receipt")
    test "$(sha256sum "$files/$p.tar" | cut -d' ' -f1)" = "$expected"
    mkdir "$work/$p"
    tar --acls --xattrs --selinux --numeric-owner --same-permissions -C "$work/$p" -xf "$files/$p.tar"
    tar --acls --xattrs --selinux --numeric-owner -C "$work/$p" -df "$files/$p.tar"
done
printf 'E8_OFFHOST_RESTORED databases=13 profiles=4 data_trees=16 restore_seconds=%s\n' "$((SECONDS-start))"
