#!/bin/sh
# Render the private browser fixture from a verified immutable Postiz image.
set -eu
if [ "$#" -ne 1 ] || ! printf '%s\n' "$1" | grep -Eq '^sha256:[0-9a-f]{64}$'; then
    printf '%s\n' 'E3_NGINX_IMAGE_ID_REQUIRED' >&2
    exit 2
fi
image=$1
test "$(docker image inspect -f '{{.Id}}' "$image")" = "$image"
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --entrypoint cat "$image" /etc/nginx/nginx.conf > "$tmp"
printf '%s  %s\n' 3de8784ec0031427edd18b1e40cf7bcb8a6057441a7875ee94a2ac2a4264053a "$tmp" | sha256sum -c --status
test "$(grep -c '^        listen 5000;$' "$tmp")" = 1
sed '/^        listen 5000;$/a\        listen 127.0.0.1:14007;' "$tmp"
