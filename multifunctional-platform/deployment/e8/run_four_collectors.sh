#!/bin/bash
# Four isolated VM113 collector processes; PostgreSQL, C05 and source cursors retained per instance.
set -euo pipefail
umask 077
image=${1:?pinned news worker image ID}
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
mountpoint -q /srv/max-postiz-e1
pg=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
here=$(cd "$(dirname "$0")" && pwd)
profiles=$(cd "$here/../../profiles" && pwd)
out=$(mktemp -d /srv/max-postiz-e1/e8-four-collector.XXXXXXXX)
printf 'workspace=%s\n' "$out"
name="e8soak-${out##*.}"
py=/opt/venv/bin/python
cleanup() {
    if [ -f "$out/cids" ]; then
        while read -r cid; do
            [[ "$cid" =~ ^[a-f0-9]{64}$ ]] && docker stop -t 20 "$cid" >/dev/null 2>&1 || true
        done < <(tac "$out/cids")
    fi
}
trap cleanup EXIT
logdir="$out/log"; mkdir "$logdir"
ca=$(docker run --rm --network none --pull never --entrypoint "$py" "$image" -c 'import certifi;print(certifi.where())')
for f in news_events.py news_filter.py; do
    expected=$(sha256sum "$profiles/$f" | cut -d' ' -f1)
    actual=$(docker run --rm --network none --pull never --entrypoint sha256sum "$image" "/opt/news-poll-worker/$f" | cut -d' ' -f1)
    test "$expected" = "$actual"
done
for pr in news recipes finance trend-media; do
    base="$out/$pr"
    mkdir -p "$base/keys" "$base/raw" "$base/src" "$base/pg"
    db=$(docker run -d --pull never --name "$name-$pr-db" --network none --restart=no --memory 256m \
        --mount "type=bind,src=$base/pg,dst=/var/lib/postgresql/data" -e POSTGRES_HOST_AUTH_METHOD=trust "$pg")
    echo "$db" >> "$out/cids"
    echo "$db" > "$base/db.id"
    for ((i=0;i<45;i++)); do
        if docker exec "$db" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres'; then break; fi
        sleep 1
    done
    for role in control events; do
        docker exec "$db" createdb -U postgres "e8_${role}_fixture"
        printf 'postgresql://postgres@127.0.0.1/e8_%s_fixture' "$role" > "$base/keys/$role"
    done
    chown -R 10001:10001 "$base/keys" "$base/raw" "$base/src"
    chmod 700 "$base/keys" "$base/raw" "$base/src"
    pid=$(docker inspect -f '{{.State.Pid}}' "$db")
    test "$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$db")" = none
    nsenter -t "$pid" -n ip addr add 93.184.216.34/32 dev lo
    opts=(--rm --pull never --network "container:$db" --cap-drop ALL --security-opt no-new-privileges
          --memory 240m --read-only --user 10001:10001 --tmpfs /tmp
          --mount "type=bind,src=$here,dst=/run/e8,readonly"
          --mount "type=bind,src=$profiles/examples,dst=/run/templates,readonly"
          --mount "type=bind,src=$base/keys,dst=/run/secrets,readonly")
    docker run "${opts[@]}" --entrypoint "$py" "$image" /run/e8/soak_seed.py --template-dir /run/templates \
        --control-dsn-file /run/secrets/control --events-dsn-file /run/secrets/events \
        --instance "e8-soak-$pr" --profile "$pr" > "$logdir/seed-$pr.json"
done
# Bootstrap all DBs before establishing the shared first publication time.
start=$(date -u --date='+90 seconds' +%FT%TZ)
stamp=$(date -u --date="$start" +%s)
echo "$start" > "$out/start"
for pr in news recipes finance trend-media; do
    base="$out/$pr"; db=$(cat "$base/db.id")
    bash "$here/run_soak_feed.sh" "$image" "$db" "$start" > "$base/feed.info"
    cid=$(sed -n 's/^feed_id=//p' "$base/feed.info"); echo "$cid" >> "$out/cids"
    cert=$(sed -n 's/^public_certificate=//p' "$base/feed.info")
    test -f "$cert"
    opts=(--pull never --network "container:$db" --read-only --cap-drop ALL --security-opt no-new-privileges
          --memory 240m --pids-limit 64 --user 10001:10001 --tmpfs /tmp
          --mount "type=bind,src=$here,dst=/run/e8,readonly"
          --mount "type=bind,src=$base/keys,dst=/run/secrets,readonly"
          --mount "type=bind,src=$base/raw,dst=/var/lib/news-raw"
          --mount "type=bind,src=$base/src,dst=/etc/editorial,readonly"
          --mount "type=bind,src=$cert,dst=$ca,readonly"
          -e "EDITORIAL_INSTANCE_ID=e8-soak-$pr" -e EDITORIAL_CONTROL_DSN_FILE=/run/secrets/control
          -e EDITORIAL_NEWS_DSN_FILE=/run/secrets/events -e EDITORIAL_SOURCE_ROOT=/etc/editorial)
    worker=$(docker create --name "$name-$pr-worker" "${opts[@]}" --entrypoint "$py" "$image" -c \
        'import sys,time,news_poll_runner; time.sleep(max(0,int(sys.argv[1])-time.time())); sys.exit(news_poll_runner.main(["--once"]))' "$stamp")
    echo "$worker" >> "$out/cids"
    echo "$worker" > "$base/worker.id"
    docker start "$worker" >/dev/null
done
rc=0
for pr in news recipes finance trend-media; do
    base="$out/$pr"; db=$(cat "$base/db.id"); worker=$(cat "$base/worker.id")
    if ! code=$(timeout 1200 docker wait "$worker"); then rc=1; code=timeout; fi
    docker logs "$worker" > "$logdir/worker-$pr.jsonl" 2>&1
    test "$code" = 0 || rc=1
    docker run --rm --pull never --network "container:$db" --read-only --cap-drop ALL --security-opt no-new-privileges \
        --user 10001:10001 --memory 128m --mount "type=bind,src=$here,dst=/run/e8,readonly" \
        --mount "type=bind,src=$base/keys,dst=/run/secrets,readonly" --entrypoint "$py" "$image" \
        /run/e8/soak_ingestion.py --dsn-file /run/secrets/events --instance "e8-soak-$pr" --profile "$pr" \
        --start "$start" --hour 0 --poll-seconds 60 > "$logdir/$pr.json" || rc=1
    cat "$logdir/$pr.json"
done
exit "$rc"
