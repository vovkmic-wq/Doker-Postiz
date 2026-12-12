#!/usr/bin/env bash
# Read an already-seeded disposable native profile through its own Postiz.
set -euo pipefail
profile=${1:?recipes or finance}
[[ "$profile" = recipes || "$profile" = finance ]]
mode=${2:-initial}
[[ "$mode" = initial || ( "$mode" = withdrawn && "$profile" = finance ) ]]
here=$(cd "$(dirname "$0")" && pwd)
ui=${E56_UI_CONTAINER:?Set this disposable profile Postiz container name}
image=${E56_UI_IMAGE_ID:?Set the combined verified UI image ID}
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
test "$(docker inspect --format '{{.Image}}' "$ui")" = "$image"
project=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$ui")
tls=()
args=()
expected=()
if [[ "$profile" = recipes && -n ${E56_EXPECTED_SCHEDULE_FILE:-} ]]; then
    expected_file=$(realpath -e "$E56_EXPECTED_SCHEDULE_FILE")
    [[ -f "$expected_file" ]]
    expected=(-v "$expected_file:/opt/e56/data/native-schedule-expected.json:ro")
    args+=(--expected-schedule /opt/e56/data/native-schedule-expected.json)
fi
if [[ "$profile" = finance && -n ${E56_EXPECTED_FINANCE_FILE:-} ]]; then
    expected_file=$(realpath -e "$E56_EXPECTED_FINANCE_FILE")
    [[ -f "$expected_file" ]]
    expected=(-v "$expected_file:/opt/e56/data/native-finance-expected.json:ro")
    args+=(--expected-finance /opt/e56/data/native-finance-expected.json)
fi
if [[ -n ${E56_LOOPBACK_CERTIFICATE:-} ]]; then
    [[ ( "$profile" = recipes && "$project" = e56-ui-recipes-current ) ||
        ( "$profile" = finance && "$project" = e56-ui-finance-cbr && -n ${E56_EXPECTED_FINANCE_FILE:-} ) ]]
    certificate=$(realpath -e "$E56_LOOPBACK_CERTIFICATE")
    [[ -f "$certificate" ]]
    tls=(-v "$certificate:/opt/e56/data/fixture.crt:ro" -e NODE_EXTRA_CA_CERTS=/opt/e56/data/fixture.crt)
    args+=(--loopback-certificate /opt/e56/data/fixture.crt)
else
    [[ "$project" = "e56-ui-$profile" ||
        ( "$profile" = finance && "$project" = e56-ui-finance-cbr && -n ${E56_EXPECTED_FINANCE_FILE:-} ) ]]
fi
test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}}' "$ui")" = postiz
login=$(realpath -e "${E56_SYNTHETIC_LOGIN_FILE:?Set the ignored synthetic owner login file}")
test "$(stat -c %u:%a "$login")" = 10001:600
base=sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
[[ "$mode" != withdrawn ]] || args+=(--withdrawn)
docker run --rm --pull never --network "container:$ui" --read-only --cap-drop ALL --tmpfs /tmp \
    --shm-size=160m -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e E3_TEST_LOGIN_FILE=/opt/e56/data/login.json \
    "${tls[@]}" \
    -v "$login:/opt/e56/data/login.json:ro" \
    "${expected[@]}" \
    -v "$here/../e3/browser_probe.py:/opt/e56/multifunctional-platform/deployment/e3/browser_probe.py:ro" \
    -v "$here/native_profile_acceptance.py:/opt/e56/multifunctional-platform/deployment/e6/native_profile_acceptance.py:ro" \
    --entrypoint /opt/venv/bin/python "$base" /opt/e56/multifunctional-platform/deployment/e6/native_profile_acceptance.py "$profile" "${args[@]}"
