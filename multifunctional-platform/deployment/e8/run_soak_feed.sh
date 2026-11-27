#!/bin/bash
# Start an E8 RSS fixture only in an isolated test container's offline namespace.
set -euo pipefail
umask 077
image=${1:?immutable agent image ID}
anchor=${2:?E8 fixture namespace container ID}
start=${3:?common UTC start timestamp}
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ && "$anchor" =~ ^[a-f0-9]{64}$ ]]
mountpoint -q /srv/max-postiz-e1
test "$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$anchor")" = none
test "$(docker inspect -f '{{.State.Running}}' "$anchor")" = true
pid=$(docker inspect -f '{{.State.Pid}}' "$anchor")
test -z "$(nsenter -t "$pid" -n ip route show default)"
nsenter -t "$pid" -n ip -o addr show dev lo | grep -q '93\.184\.216\.34/32'
docker run --rm --pull never --network none --cap-drop ALL --entrypoint /opt/venv/bin/python \
    "$image" -c 'import sys, importlib.metadata as m, max_postiz_agent as p; from datetime import datetime, timedelta; d=datetime.fromisoformat(sys.argv[1].replace("Z","+00:00")); assert d.utcoffset()==timedelta(0) and d.microsecond==0; assert m.version("max-postiz-agent")==p.__version__=="0.15.28"' "$start"
here=$(cd "$(dirname "$0")" && pwd)
run=$(mktemp -d /srv/max-postiz-e1/e8-soak-feed.XXXXXXXX)
mkdir "$run/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 5 -keyout "$run/tls/leaf.key" -out "$run/tls/leaf.pem" \
    -subj /CN=e8-fixture -addext 'subjectAltName=IP:93.184.216.34' 2>/dev/null
chown -R 10001:10001 "$run/tls"
chmod 400 "$run/tls/leaf.key"
docker run -d --pull never --name "e8-soak-feed-${run##*.}" --user 10001:10001 --read-only \
    --cap-drop ALL --cap-add NET_BIND_SERVICE --security-opt no-new-privileges --memory 128m --cpus 0.5 \
    --network "container:$anchor" --restart=no --mount "type=bind,src=$here/soak_feed.py,dst=/fixture.py,readonly" \
    --mount "type=bind,src=$run/tls,dst=/run/tls,readonly" --entrypoint /opt/venv/bin/python \
    "$image" /fixture.py --start "$start" --cert /run/tls/leaf.pem --key /run/tls/leaf.key > "$run/feed.id"
feed=$(cat "$run/feed.id")
for ((i=0;i<20;i++)); do
    if docker exec "$feed" /opt/venv/bin/python -c \
        'import ssl,urllib.request,hashlib; r=urllib.request.urlopen("https://93.184.216.34/terms",context=ssl.create_default_context(cafile="/run/tls/leaf.pem"),timeout=2); assert hashlib.sha256(r.read()).hexdigest()==__import__("runpy").run_path("/fixture.py")["TERMS_SHA256"]' >/dev/null 2>&1; then
        printf 'feed_id=%s\npublic_certificate=%s\nstart=%s\n' "$feed" "$run/tls/leaf.pem" "$start"
        exit 0
    fi
    sleep 1
done
printf 'Feed readiness failed; inspect container %s\n' "$feed" >&2
exit 1
