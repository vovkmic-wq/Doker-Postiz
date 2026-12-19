#!/bin/bash
# Back up a bounded Redis dataset and replay it on an isolated socket-only clone.
set -euo pipefail
umask 077
root=/srv/max-postiz-e1
mountpoint -q "$root"
if [[ $# == 1 && $1 == --vm113-news-paused ]]; then
    [[ "$(findmnt -rn -o UUID --mountpoint "$root")" == 53669360-37ee-4259-a109-287c190cb355 ]]
fi
work=$(mktemp -d "$root/e8-redis.XXXXXXXX")
image=sha256:711ce61d970663b9dc4b0c4dcd2dee6d3d72c900f1a31b9599703dde61bf730a
clone=
cleanup() {
    if [[ -n "$clone" ]]; then docker rm -vf "$clone" >/dev/null; fi
}
trap cleanup EXIT

# Each database is snapshotted atomically for comparison. Keep keys, values and ACLs out of logs.
digest_lua='
local n = redis.call("DBSIZE")
if n > 4096 then return redis.error_reply("E8_REDIS_INVENTORY_LIMIT") end
local keys = redis.call("KEYS","*")
table.sort(keys)
local hashes = {}
for _, k in ipairs(keys) do
    table.insert(hashes,redis.sha1hex(k)..redis.sha1hex(redis.call("DUMP",k))..":"..redis.call("PEXPIRETIME",k))
end
return redis.sha1hex(table.concat(hashes,";"))'
inventory() {
    local container=$1 profile=$2 side=$3 db hash
    local conn=()
    if [[ "$side" == restored ]]; then conn=(-s /tmp/redis.sock); fi
    for ((db=0;db<databases;db++)); do
        hash=$(docker exec "$container" redis-cli "${conn[@]}" --raw -n "$db" EVAL_RO "$digest_lua" 0)
        [[ "$hash" =~ ^[0-9a-f]{40}$ ]] || return 1
        printf '%d %s\n' "$db" "$hash"
    done >"$work/$profile.$side"
}
backup_redis() {
    local profile=$1 source=$2 databases memory archive ready
    databases=$(docker exec "$source" redis-cli --raw CONFIG GET databases | tail -1 | tr -d '\r')
    [[ "$databases" =~ ^[0-9]+$ && "$databases" -ge 1 && "$databases" -le 64 ]]
    memory=$(docker exec "$source" redis-cli INFO memory | sed -n 's/^used_memory:\([0-9]*\)\r$/\1/p')
    [[ "$memory" =~ ^[0-9]+$ && "$memory" -le 33554432 ]]
    inventory "$source" "$profile" before
    archive="$work/$profile.rdb"
    docker exec "$source" redis-cli --rdb - >"$archive" 2>"$work/$profile.transfer"
    sha256sum "$archive" >"$archive.sha256"
    sha256sum -c --status "$archive.sha256"
    clone=$(docker run --pull=never --network none --read-only --memory=128m --cpus=0.25 \
        --tmpfs /data:rw,size=64m --tmpfs /tmp:rw,size=2m,mode=1777 \
        --mount "type=bind,src=$archive,dst=/checkpoint.rdb,readonly" --entrypoint sh -d "$image" -ec '
            redis-check-rdb /checkpoint.rdb >/dev/null
            cp /checkpoint.rdb /data/dump.rdb && chown redis:redis /data/dump.rdb
            exec docker-entrypoint.sh redis-server --dir /data --databases "$1" --save "" --appendonly no \
                --port 0 --unixsocket /tmp/redis.sock' sh "$databases")
    ready=false
    for ((i=0;i<40;i++)); do
        if [[ "$(docker exec "$clone" redis-cli -s /tmp/redis.sock PING 2>/dev/null)" == PONG ]]; then ready=true; break; fi
        sleep 1
    done
    "$ready"
    inventory "$clone" "$profile" restored
    inventory "$source" "$profile" after
    cmp -s "$work/$profile.before" "$work/$profile.after"
    cmp -s "$work/$profile.before" "$work/$profile.restored"
    printf '%s %s %s\n' "$profile" "$databases" "$(cut -d' ' -f1 "$archive.sha256")" | tee -a "$work/restore.receipt"
    cleanup
    clone=
}

if [[ $# == 1 && $1 == --self-test ]]; then
    seed=$(docker run -d --pull=never --network none --memory=128m --cpus=0.25 --read-only \
        --tmpfs /data:rw,size=64m --tmpfs /tmp:rw,size=2m,mode=1777 "$image" redis-server --save "" --appendonly no)
    trap 'cleanup; docker rm -vf "$seed" >/dev/null' EXIT
    for ((i=0;i<40;i++)); do
        if [[ "$(docker exec "$seed" redis-cli PING 2>/dev/null)" == PONG ]]; then break; fi
        sleep 1
    done
    [[ "$(docker exec "$seed" redis-cli SET topic synthetic-news EX 1800)" == OK ]]
    [[ "$(docker exec "$seed" redis-cli -n 1 HSET topic edition synthetic-finance)" == 1 ]]
    backup_redis fixture "$seed"
    echo E8_REDIS_NONEMPTY_FIXTURE_RESTORED=1
    exit 0
fi
check_redis_project() {
    local profile=$1 project=$2 source expected
    source=$project-redis-1
    expected="$project redis $image true"
    [[ "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}} {{.Image}} {{.State.Running}}' "$source")" == "$expected" ]]
    backup_redis "$profile" "$source"
}

if [[ $# == 1 && $1 == --vm113-news-paused ]]; then
    check_redis_project news-ru-vm113 news-ru-vm113-postiz
    printf 'E8_REDIS_RESTORED=1 directory=%s\n' "${work##*/}"
    exit 0
fi

[[ $# == 0 ]]
for profile in news recipes finance trend-media; do
    check_redis_project "$profile" "e3ui-$profile"
done
printf 'E8_REDIS_RESTORED=4 directory=%s\n' "${work##*/}"
