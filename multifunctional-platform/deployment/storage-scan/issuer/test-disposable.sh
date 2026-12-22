#!/bin/bash
# Only a generated archive and an executable are bind-mounted. All signing
# material and the disposable SQLite ledger disappear with the container.
cd "$(dirname "$0")"
set -eu
umask 077
d=$(mktemp -d)
trap 'rm -f "$d/check" "$d/archive/db.dump";rmdir "$d/archive" "$d"' EXIT
mkdir "$d/archive"
printf original > "$d/archive/db.dump"
CGO_ENABLED=0 go test -c -trimpath -o "$d/check" . 2>&1
docker run --rm --pull=never --network none --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 32 --memory 256m --cpus 1 -e NEWS_DISPOSABLE_ISSUER=yes -v "$d/check:/check:ro" -v "$d/archive:/archive:ro" --tmpfs /scratch:rw,noexec,nosuid,nodev,size=16m --tmpfs /inputs:rw,noexec,nosuid,nodev,size=16m --tmpfs /issued:rw,noexec,nosuid,nodev,size=16m --tmpfs /previous:rw,noexec,nosuid,nodev,size=16m --tmpfs /out:rw,noexec,nosuid,nodev,size=16m --tmpfs /secrets:rw,noexec,nosuid,nodev,size=16m --tmpfs /ledger:rw,noexec,nosuid,nodev,size=16m --entrypoint /check python:3.12-slim-bookworm -test.run '^TestDisposableComplete$' -test.v 2>&1
