#!/bin/bash
# Rehearse restoring the private VM113 fixture data without connecting clones to the stacks.
set -euo pipefail
umask 077
mountpoint -q /srv/max-postiz-e1
work=$(mktemp -d /srv/max-postiz-e1/e8-instance-databases.XXXXXXXX)
restore="e8-instance-restore-${work##*.}"
active=false
cleanup() {
    if "$active"; then docker rm -f "$restore" >/dev/null; fi
}
trap cleanup EXIT
# Canonicalize COPY rows and sequence state without logging table contents. Include empty tables.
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
for profile in news recipes finance trend-media; do
    for kind in editorial postiz; do
        if [[ "$kind" == editorial ]]; then
            project="e3-$profile"; service=postgres
            databases=("e3_${profile//-/_}_editorial")
        else
            project="e3ui-$profile"; service=postiz-db
            databases=(postiz temporal)
        fi
        source_db="$project-$service-1"
        test "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$source_db")" = "$project"
        test "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.service"}}' "$source_db")" = "$service"
        image=$(docker inspect -f '{{.Image}}' "$source_db")
        admin=$(docker exec "$source_db" printenv POSTGRES_USER)
        docker run --rm -d --network none --name "$restore" --memory 280m \
            --tmpfs /var/lib/postgresql/data:rw,size=200m \
            -e POSTGRES_DB=postgres -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_USER="$admin" \
            "$image" postgres -c listen_addresses='' >/dev/null
        active=true
        ready=false
        for ((i=0;i<60;i++)); do
            if docker exec "$restore" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U "$POSTGRES_USER" -d postgres'; then ready=true; break; fi
            sleep 1
        done
        "$ready"
        for db in "${databases[@]}"; do
            archive="$work/$profile-$db.dump"
            docker exec "$source_db" pg_dump -Fc -U "$admin" "$db" >"$archive"
            sha256sum "$archive" >"$archive.sha256"
            sha256sum -c --status "$archive.sha256"
            docker exec "$restore" createdb -U "$admin" "$db"
            docker exec -i "$restore" pg_restore --exit-on-error -U "$admin" -d "$db" <"$archive"
            expected=$(docker exec -i "$restore" pg_restore --data-only -f - <"$archive" | fingerprint)
            actual=$(docker exec "$restore" pg_dump --data-only -U "$admin" "$db" | fingerprint)
            test "$actual" = "$expected"
            printf '%s %s %s %s\n' "$profile" "$db" "$(cut -d' ' -f1 "$archive.sha256")" "$actual" | tee -a "$work/restore.receipt"
        done
        docker rm -f "$restore" >/dev/null
        active=false
    done
done
test "$(wc -l < "$work/restore.receipt")" -eq 12
echo E8_INSTANCE_DATABASES_RESTORED=12
