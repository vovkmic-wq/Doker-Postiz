#!/bin/bash
set -euo pipefail
umask 077
root=/srv/news-ru-checkpoint-archive
mountpoint -q "$root"
test "$(findmnt -no UUID -T "$root")" = 16a93131-6904-44bc-a2b7-482b7ba5ba01
test "$(stat -c %u "$root")" = 0
test "$(df -B1 --output=avail "$root" | tail -1)" -gt 3000000000
test "$(df --output=iavail "$root" | tail -1)" -gt 40000
test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -ge 1600000
exec 8>/run/news113-pg-drill/exclusive.lock
flock -n 8
cd /opt/news113-pg-drill
sha256sum --status -c tools.sha256
unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS DOCKER_TLS_VERIFY DOCKER_CERT_PATH
work=$(mktemp -d "$root/pg-online-$(date -u +%Y%m%dT%H%M%SZ).XXXXXXXX")
archive="$work"
restore="news-pg-drill-${work##*.}"
active=
cleanup() {
    if [[ -n "$active" ]]; then docker rm -f "$active" >/dev/null; fi
}
trap cleanup EXIT
fingerprint() {
    LC_ALL=C awk '
        /^COPY / && !copy {copy=$0; print "table", copy; next}
        copy && $0=="\\." {copy=""; next}
        copy {print copy "\t" $0; next}
        /^SELECT pg_catalog.setval\(/ {print}
        /^SELECT pg_catalog.lo_|^ALTER LARGE OBJECT|^INSERT INTO/ {exit 2}
        END {if (copy) exit 1}
    ' | LC_ALL=C sort -T "$work" | sha256sum | cut -d" " -f1
}
for spec in 'news:news-ru-production-vm113-postgres-1:news_ru_production_vm113_editorial' 'control:news-ru-vm113-control-profile-control-postgres-1:editorial_control' 'postiz:news-ru-vm113-postiz-postiz-db-1:postiz:temporal'; do
    IFS=: read -r -a fields <<<"$spec"
    kind=${fields[0]}
    image=$(docker inspect -f '{{.Image}}' "${fields[1]}")
    case "$kind" in news) admin=editorial;; control) admin=profile_control;; postiz) admin=postiz;; *) exit 2;; esac
    test "$image" = sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
    cid=$(docker inspect -f '{{.Id}}' "${fields[1]}")
    test "$(docker inspect -f '{{.Image}}' "$cid")" = "$image"
    docker exec "$cid" pg_dumpall --roles-only --no-role-passwords -w -U "$admin" >"$work/$kind-roles.sql"
    for ((j=2;j<${#fields[@]};j++)); do
        docker exec "$cid" pg_dump -w --lock-wait-timeout=2000 -Fc -U "$admin" -- "${fields[j]}" >"$work/$kind-$((j-2)).dump"
    done
    test "$(docker inspect -f '{{.Id}}' "${fields[1]}")" = "$cid"
    active=$(docker run --pull never --rm -d --network none --name "$restore" --memory 384m         --tmpfs /var/lib/postgresql/data:rw,size=256m         -e POSTGRES_DB=postgres -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_USER="$admin"         "$image" postgres -c listen_addresses='')
    ready=false
    for ((i=0;i<60;i++)); do
        if docker exec "$active" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U "$POSTGRES_USER" -d postgres'; then ready=true; break; fi
        sleep 1
    done
    "$ready"
    awk -v admin="$admin" '$0 == "CREATE ROLE " admin ";" { count++; next } { print } END { if (count != 1) exit 2 }' "$archive/$kind-roles.sql" >"$work/$kind-roles-bootstrap.sql"
    docker exec -i "$active" psql -X -q -v ON_ERROR_STOP=1 -U "$admin" -d postgres <"$work/$kind-roles-bootstrap.sql" >"$work/$kind-roles.log" 2>&1
    for ((i=2;i<${#fields[@]};i++)); do
        db=${fields[i]}
        dump="$archive/$kind-$((i-2)).dump"
        docker exec -i "$active" pg_restore --create --exit-on-error -U "$admin" -d postgres <"$dump" >"$work/$kind-$i.log" 2>&1
        expected=$(docker exec -i "$active" pg_restore --data-only -f - <"$dump" | fingerprint)
        actual=$(docker exec "$active" pg_dump --data-only -U "$admin" "$db" | fingerprint)
        test "$actual" = "$expected"
        docker exec -i "$active" pg_restore --create --restrict-key=VM113CheckpointFingerprintV1 -f - <"$dump" >"$work/archive.sql"
        docker exec "$active" pg_dump --create --restrict-key=VM113CheckpointFingerprintV1 -U "$admin" "$db" >"$work/restored.sql"
        python3 -I -B -c 'import hashlib,sys; from pathlib import Path; sys.path.insert(0,"/opt/news113-pg-drill"); from checkpoint_postgres_artifact import verify_postgres_logical_restore; w=Path(sys.argv[1]); data=(w/"archive.sql").read_bytes(); print(verify_postgres_logical_restore(archive_sql=data,restored_sql=(w/"restored.sql").read_bytes(),source_fingerprint_sha256=hashlib.sha256(data).hexdigest())["verified_content_sha256"])' "$work" >>"$work/schema.receipt"
        rm -- "$work/archive.sql" "$work/restored.sql"
        printf '%s %s %s\n' "$kind" "$db" "$actual" | tee -a "$work/postgres-restore.receipt"
    done
    docker rm -f "$active" >/dev/null
    active=
done
test "$(wc -l < "$work/postgres-restore.receipt")" -eq 4
cd "$work"
test "$(wc -l <schema.receipt)" -eq 4
sha256sum -- *.dump *-roles.sql postgres-restore.receipt schema.receipt >SHA256SUMS
sha256sum --status -c SHA256SUMS
date -u +%FT%TZ >verified.utc
sync -f .
echo NEWS_POSTGRES_RESTORED=4