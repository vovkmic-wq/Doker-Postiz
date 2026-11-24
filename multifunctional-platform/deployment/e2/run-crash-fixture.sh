#!/bin/sh
# Run inside the isolated VM113 against the E1 synthetic inputs.
set -eu
mountpoint -q /srv/max-postiz-e1
cd /srv/max-postiz-e1/integration
project=maxpostiz-e2-crash
dc() { docker compose -f compose.yaml -p "$project" "$@"; }
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
trap 'dc down --remove-orphans' EXIT
dc up --pull never -d --wait fixture-db
container=$(dc run -d --pull never --no-deps --entrypoint /opt/venv/bin/python \
    editorial-integration /inputs/crash_fixture.py crash)
test "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$container")" = "$project"
for attempt in $(seq 1 25); do
    if docker logs "$container" 2>&1 | grep -q '^E2_READY_FOR_SIGKILL$'; then
        break
    fi
    if [ "$(docker inspect -f '{{.State.Running}}' "$container")" != true ]; then
        docker logs "$container"
        exit 1
    fi
    sleep 1
done
docker logs "$container" 2>&1 | grep -q '^E2_READY_FOR_SIGKILL$'
docker kill --signal KILL "$container" >/dev/null
test "$(docker wait "$container")" = 137
echo E2_SIGKILL_EXIT_137
docker rm "$container" >/dev/null
dc run --rm --pull never --no-deps --entrypoint /opt/venv/bin/python \
    editorial-integration /inputs/crash_fixture.py recover
