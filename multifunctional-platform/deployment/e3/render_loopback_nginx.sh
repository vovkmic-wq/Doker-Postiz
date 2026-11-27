#!/bin/sh
# Render the private browser fixture from the same nginx configuration as Postiz.
set -eu
image=sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9
test "$(docker image inspect -f '{{.Id}}' "$image")" = "$image"
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --entrypoint cat "$image" /etc/nginx/nginx.conf > "$tmp"
printf '%s  %s\n' 3de8784ec0031427edd18b1e40cf7bcb8a6057441a7875ee94a2ac2a4264053a "$tmp" | sha256sum -c --status
sed '/^        listen 5000;$/a\        listen 127.0.0.1:14007;' "$tmp"
