#!/bin/bash
# Verify the four paused fixture data trees against isolated restored copies.
set -euo pipefail
umask 077
mountpoint -q /srv/max-postiz-e1
work=$(mktemp -d /srv/max-postiz-e1/e8-editorial-files.XXXXXXXX)
trees=(hourly-articles logs media state)
snapshot() {
    tar --format=posix --pax-option='exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime' \
        --acls --xattrs --selinux --numeric-owner --sort=name -C "$1" -cf - "${trees[@]}"
}
for profile in news recipes finance trend-media; do
    project=e3-$profile
    container=$project-profile-api-1
    root="/srv/max-postiz-e1/e3-api-20261127/data/$project"
    test "$(realpath -e "$root")" = "$root"
    test "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$container")" = "$project"
    test "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.service"}}' "$container")" = profile-api
    # Every writable mount must be a scoped editorial data directory.
    actual=$(docker inspect -f '{{range .Mounts}}{{if .RW}}{{.Type}} {{.Source}} {{.Destination}}{{println}}{{end}}{{end}}' "$container" | sed '/^$/d' | sort)
    expected=$(for tree in "${trees[@]}"; do echo "bind $root/$tree /srv/editorial/data/$tree"; done | sort)
    test "$actual" = "$expected"
    for tree in "${trees[@]}"; do
        test "$(realpath -e "$root/$tree")" = "$root/$tree"
        test -z "$(find "$root/$tree" ! -type d ! -type f -print -quit)"
    done
    archive="$work/$profile.tar"
    snapshot "$root" > "$archive"
    hash=$(sha256sum "$archive" | cut -d' ' -f1)
    restore="$work/$profile-restored"
    mkdir "$restore"
    tar --acls --xattrs --selinux --numeric-owner --same-permissions -C "$restore" -xf "$archive"
    test "$(snapshot "$restore" | sha256sum | cut -d' ' -f1)" = "$hash"
    test "$(snapshot "$root" | sha256sum | cut -d' ' -f1)" = "$hash"
    files=$(find "$restore" -type f -printf x | wc -c)
    printf '%s %s files=%s trees=4\n' "$hash" "$profile" "$files" | tee -a "$work/restore.receipt"
done
echo E8_EDITORIAL_FILES_RESTORED=4
