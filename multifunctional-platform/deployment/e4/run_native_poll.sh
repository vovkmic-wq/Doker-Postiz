#!/bin/bash
# End-to-end poll against a synthetic TLS source in a single offline network namespace.
set -euo pipefail
umask 077
mountpoint -q /srv/max-postiz-e1
image=${1:?immutable news image required}
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
scenario=${2:-conditional}
profile=news
instance=e4-replay
case "$scenario" in
    conditional) seed=seed ;;
    multiple) seed=seed_multiple ;;
    replay) seed=seed; instance=e8-news-replay ;;
    finance-replay) seed=seed; profile=finance; instance=e8-finance-replay ;;
    finance) seed=seed; profile=finance; instance=finance-replay ;;
    *) exit 2 ;;
esac
pg=sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d /srv/max-postiz-e1/e4-native-poll.XXXXXXXX)
name="e4-poll-${root##*.}"
cleanup(){
    docker rm -f "$name-feed" "$name-db" >/dev/null 2>&1 || true
}
trap cleanup EXIT
cd "$root"; mkdir tls keys raw sources admission
PYTHONPATH="$here/../e8" python3 - "$root/admission" "$instance" "$profile" <<'PY'
from pathlib import Path
import sys
from seed_news_storage_admission import seed

seed(Path(sys.argv[1]), sys.argv[2], profile=sys.argv[3])
PY
docker run -d --rm --name "$name-db" --network none --memory 256m --tmpfs /var/lib/postgresql/data:rw,size=150m \
    -e POSTGRES_HOST_AUTH_METHOD=trust "$pg" >/dev/null
for ((i=0;i<45;i++)); do
    if docker exec "$name-db" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres'; then break; fi
    sleep 1
done
for n in control news; do
    docker exec "$name-db" createdb -U postgres "e4_${n}_fixture"
    echo "postgresql://postgres@127.0.0.1/e4_${n}_fixture" > "keys/$n"
done
worker_role="poll_${instance//-/_}"
echo "postgresql://${worker_role}@127.0.0.1/e4_control_fixture" > keys/poll-control
pid=$(docker inspect -f '{{.State.Pid}}' "$name-db")
test "$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$name-db")" = none
# The approved 0.15.28 HTTP resolver sees the fixture address only inside this namespace.
nsenter -t "$pid" -n ip addr add 93.184.216.34/32 dev lo
test -z "$(nsenter -t "$pid" -n ip route show default)"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -keyout tls/leaf.key -out tls/leaf.pem \
    -subj /CN=fixture -addext 'subjectAltName=IP:93.184.216.34' 2>/dev/null
chown -R 10001:10001 tls keys raw admission
mkdir -p sources/config/extraction
printf '%s' '{"title_selector":"h1","body_selector":"article","date_selector":"time"}' > sources/config/extraction/fixture.json
chmod 755 sources sources/config sources/config/extraction
chmod 444 sources/config/extraction/fixture.json
opts=(-e "FIXTURE_INSTANCE=$instance" --pull never --network "container:$name-db" --read-only --cap-drop ALL --security-opt no-new-privileges \
      --memory 240m --pids-limit 64 --user 10001:10001 --tmpfs /tmp:rw,nosuid,nodev,size=32m,mode=1777)
fixture=(--mount "type=bind,src=$here/native_poll_fixture.py,dst=/run/fixture/probe.py,readonly"
         --mount "type=bind,src=$here/../../profiles/examples/$profile.json,dst=/run/fixture/profile.json,readonly")
state=(-v "$root/keys:/run/secrets:ro" -v "$root/raw:/var/lib/news-raw" -v "$root/sources:/etc/editorial:ro")
py=/opt/venv/bin/python
docker run --rm "${opts[@]}" "${fixture[@]}" "${state[@]}" --entrypoint "$py" "$image" /run/fixture/probe.py "$seed"
docker run -d --name "$name-feed" "${opts[@]}" --cap-add NET_BIND_SERVICE "${fixture[@]}" \
    -v "$root/tls:/run/tls:ro" --entrypoint "$py" "$image" /run/fixture/probe.py serve >/dev/null
ca=$(docker run --rm --network none --entrypoint "$py" "$image" -c 'import certifi;print(certifi.where())')
for i in {1..20}; do
    if nsenter -t "$pid" -n ss -ln | grep -q '93.184.216.34:443'; then break; fi
    sleep 1
done
poll() {
    local pass=$1
    docker run --rm "${opts[@]}" "${state[@]}" -v "$root/tls/leaf.pem:$ca:ro" \
        -v "$root/admission:/run/storage-admission:ro" \
        -e EDITORIAL_STORAGE_ADMISSION_MODE=synthetic_test -e E8_SYNTHETIC_TRANSPORT=1 \
        -e EDITORIAL_STORAGE_ADMISSION_INPUT_DIR=/run/storage-admission \
        -e EDITORIAL_INSTANCE_ID="$instance" -e EDITORIAL_CONTROL_DSN_FILE=/run/secrets/poll-control \
        -e EDITORIAL_NEWS_DSN_FILE=/run/secrets/news -e EDITORIAL_SOURCE_ROOT=/etc/editorial \
        "$image" --once | tee "$root/$pass.json"
}
poll first
if [[ "$scenario" == replay || "$scenario" == finance-replay ]]; then
    docker run --rm "${opts[@]}" "${fixture[@]}" "${state[@]}" --entrypoint "$py" "$image" \
        /run/fixture/probe.py verify_replay | tee "$root/replay-receipt.json"
    exit 0
fi
if [[ "$scenario" == finance ]]; then
    docker run --rm "${opts[@]}" "${fixture[@]}" "${state[@]}" --entrypoint "$py" "$image" /run/fixture/probe.py verify_finance
    digest() {
        docker run --rm "${opts[@]}" "${state[@]}" -e EDITORIAL_INSTANCE_ID="$instance" \
        -e EDITORIAL_CONTROL_DSN_FILE=/run/secrets/poll-control -e EDITORIAL_NEWS_DSN_FILE=/run/secrets/news \
        "$image" --event-digest
    }
    digest > "$root/finance-digest.json"
    python3 - "$root/finance-digest.json" <<'PY'
import json, sys
digest = json.load(open(sys.argv[1]))
assert not digest["publishable"] and digest["instance_id"] == "finance-replay"
[event] = digest["events"]
assert event["title"] == "Synthetic regulator calendar" and event["url"] == "https://93.184.216.34/first"
assert event["event_id"] and event["observation_id"]
print("E6_FINANCE_DIGEST_OK")
PY
    sleep 61
    poll rights_changed
    digest > "$root/finance-withdrawn.json"
    python3 - "$root" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
error = json.loads((root / "rights_changed.json").read_text())
assert error["error_code"] == "SOURCE_LICENSE_TERMS_CHANGED" and error["committed"]
assert json.loads((root / "finance-withdrawn.json").read_text())["events"] == []
print("E6_CHANGED_TERMS_WITHDREW_EVENT")
PY
    docker run --rm "${opts[@]}" "${fixture[@]}" "${state[@]}" --entrypoint "$py" "$image" /run/fixture/probe.py verify_finance
    exit 0
fi
poll second
if [[ "$scenario" == multiple ]]; then
    delay=$(python3 - "$root" <<'PY'
import json,sys,pathlib
root=pathlib.Path(sys.argv[1])
first=[json.loads(r) for r in (root/'first.json').read_text().splitlines()]
second=[json.loads(r) for r in (root/'second.json').read_text().splitlines()]
assert len(first)==len(second)==3, (first, second)
assert all(r["status"]=="success" and r["items_seen"]==r["candidates"]==1 for r in first), first
assert all(r["status"]=="not_due" for r in second), second
print(max(r["delay_seconds"] for r in second)+1)
PY
    )
    sleep "$delay"
    poll changed
    docker run --rm "${opts[@]}" "${fixture[@]}" "${state[@]}" --entrypoint "$py" "$image" /run/fixture/probe.py verify_multiple
    exit 0
fi
python3 - "$root" <<'PY'
import json,pathlib,sys
root=pathlib.Path(sys.argv[1])
first=json.loads((root/'first.json').read_text())
second=json.loads((root/'second.json').read_text())
assert first["status"]=="success" and first["items_seen"]==first["candidates"]==1, first
assert first["poll_lag_seconds"]==0, first
assert second["status"]=="not_due", second
PY
docker run --rm "${opts[@]}" "${fixture[@]}" "${state[@]}" --entrypoint "$py" "$image" /run/fixture/probe.py verify
# Advance using the actual durable schedule, retaining the original candidate and cursor.
sleep "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["delay_seconds"] + 1)' "$root/second.json")"
poll conditional
python3 -c 'import json,sys;assert json.load(open(sys.argv[1]))["status"]=="not_modified"' "$root/conditional.json"
poll not_due
sleep "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["delay_seconds"] + 1)' "$root/not_due.json")"
poll throttled
poll waiting
docker run --rm "${opts[@]}" "${fixture[@]}" "${state[@]}" --entrypoint "$py" "$image" /run/fixture/probe.py backoff
python3 - "$root" <<'PY'
import json,pathlib,sys
root=pathlib.Path(sys.argv[1])
wait=json.loads((root/'waiting.json').read_text())
assert wait["status"]=="not_due" and wait["delay_seconds"] > 60, wait
PY
echo E4_NATIVE_TLS_POLL_OK
