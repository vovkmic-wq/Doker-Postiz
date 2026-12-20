#!/bin/sh
set -eu
cd "$(dirname "$0")"
image=$(docker image inspect postgres:16.15-bookworm --format '{{.Id}}')
testbin=$(mktemp ./pg.XXXXXXXX)
trap 'rm -f -- "$testbin"' EXIT
CGO_ENABLED=0 go test -c -o "$testbin" .
cid=$(docker run --network none --cpus=1 --memory=512m --tmpfs /var/lib/postgresql/data:rw,size=192m --no-healthcheck -e POSTGRES_DB=test_prepare_go -e POSTGRES_HOST_AUTH_METHOD=trust -d "$image" -c listen_addresses=)
trap 'docker rm -fv "$cid" >/dev/null; rm -f -- "$testbin"' EXIT
docker cp "$testbin" "$cid:/tmp/test-pg"
docker exec "$cid" mkdir -p /profiles/prompts
for name in NEWS_RU_CLASSIFY_V12.md NEWS_RU_DRAFT_V18.md NEWS_RU_VERIFY_V18.md; do
 docker cp "../../profiles/prompts/$name" "$cid:/profiles/prompts/$name"
done
i=0
until docker exec "$cid" sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -d test_prepare_go -U postgres'; do
 i=$((i+1)); test "$i" -lt 40; sleep 1
done
docker exec -w /tmp -u postgres -e NEWS_PREPARE_ISOLATED_PG=1 "$cid" /tmp/test-pg -test.v -test.run '^TestDisposablePG$'
