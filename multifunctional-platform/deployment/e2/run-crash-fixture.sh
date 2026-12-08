#!/bin/sh
# Run inside the isolated VM113 against the E1 synthetic inputs.
set -eu
mountpoint -q /srv/max-postiz-e1
cd /srv/max-postiz-e1/integration
mode=${1:-after-effect}
case "$mode" in
  after-effect) project=maxpostiz-e2-crash; crash_phase=crash; ready_marker=E2_READY_FOR_SIGKILL; recover_phase=recover ;;
  before-effect) project=maxpostiz-e2-crash-before; crash_phase=crash-before-effect; ready_marker=E2_READY_BEFORE_SYNTHETIC_EFFECT; recover_phase=recover-before-effect ;;
  *) echo "E2_CRASH_FIXTURE_MODE_INVALID" >&2; exit 2 ;;
esac
dc() {
    if [ -n "${E2_CRASH_NETWORK_OVERLAY:-}" ]; then
        docker compose -f compose.yaml -f "$E2_CRASH_NETWORK_OVERLAY" -p "$project" "$@"
    else
        docker compose -f compose.yaml -p "$project" "$@"
    fi
}
fixture=$(realpath -e "${E2_CRASH_FIXTURE_PATH:-$PWD/inputs/crash_fixture.py}")
test -f "$fixture"
run_worker() {
    dc run "$1" --pull never --no-deps -v "$fixture:/inputs/crash_fixture.py:ro" \
        --entrypoint /opt/venv/bin/python editorial-integration /inputs/crash_fixture.py "$2"
}
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
if [ "$mode" = before-effect ]; then
    test -z "$(docker volume ls -q --filter "label=com.docker.compose.project=$project")"
fi
trap 'dc down --remove-orphans' EXIT
dc up --pull never -d --wait fixture-db
container=$(run_worker -d "$crash_phase")
test "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$container")" = "$project"
for attempt in $(seq 1 25); do
    if docker logs "$container" 2>&1 | grep -q "^$ready_marker$"; then
        break
    fi
    if [ "$(docker inspect -f '{{.State.Running}}' "$container")" != true ]; then
        docker logs "$container"
        exit 1
    fi
    sleep 1
done
docker logs "$container" 2>&1 | grep -q "^$ready_marker$"
if [ "$mode" = before-effect ]; then
    run_worker --rm contend-before-effect
fi
docker kill --signal KILL "$container" >/dev/null
test "$(docker wait "$container")" = 137
echo E2_SIGKILL_EXIT_137
docker rm "$container" >/dev/null
run_worker --rm "$recover_phase"
