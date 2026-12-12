#!/bin/sh
set -eu

container=vm113-qwen-local-file-verified
expected_image=sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46
state=$(/usr/bin/docker inspect --type container \
    --format '{{.State.Running}} {{.State.Pid}} {{.HostConfig.NetworkMode}} {{.Image}}' "$container")
IFS=' ' read -r running pid network image <<EOF
$state
EOF
case "$pid" in ''|*[!0-9]*) exit 78 ;; esac
test "$running" = true
test "$pid" -gt 1
test "$network" = none
test "$image" = "$expected_image"
exec /usr/bin/nsenter --net="/proc/$pid/ns/net" -- \
    /usr/lib/systemd/systemd-socket-proxyd --exit-idle-time=15s 127.0.0.1:8083
