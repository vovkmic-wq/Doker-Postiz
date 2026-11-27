#!/bin/bash
# Assemble previously rehearsed VM113 database and file snapshots for private transfer.
set -euo pipefail
umask 077
root=/srv/max-postiz-e1
mountpoint -q "$root"
cd "$root"
[[ $# == 3 ]]
control=$1; db=$2; files=$3
[[ $control =~ ^e8-e3-registry\.[A-Za-z0-9]+$ ]]
[[ $db =~ ^e8-instance-databases\.[A-Za-z0-9]+$ ]]
[[ $files =~ ^e8-editorial-files\.[A-Za-z0-9]+$ ]]
for dir in "$@"; do test "$(realpath -e "$dir")" = "$root/$dir"; done
(cd "$control" && sha256sum -c --status control.sha256)
cmp "$control/source.before" "$control/restored"
test "$(wc -l < "$db/restore.receipt")" = 12
test "$(wc -l < "$files/restore.receipt")" = 4
entries=("$control/control.dump" "$control/control.sha256" "$db/restore.receipt" "$files/restore.receipt")
for profile in news recipes finance trend-media; do
    for database in "e3_${profile//-/_}_editorial" postiz temporal; do
        dump="$db/$profile-$database.dump"
        expected=$(awk -v p="$profile" -v d="$database" '$1==p && $2==d {print $3}' "$db/restore.receipt")
        test "$(sha256sum "$dump" | cut -d' ' -f1)" = "$expected"
        entries+=("$dump")
    done
    expected=$(awk -v p="$profile" '$2==p {print $1}' "$files/restore.receipt")
    test "$(sha256sum "$files/$profile.tar" | cut -d' ' -f1)" = "$expected"
    entries+=("$files/$profile.tar")
done
out=$(mktemp -d "$root/e8-offhost.XXXXXXXX")
for file in "${entries[@]}"; do test "$(realpath -e "$file")" = "$root/$file" && test -f "$file" || exit 1; done
tar -czf "$out/fixture.tar.gz" "${entries[@]}"
test "$(tar tzf "$out/fixture.tar.gz" | wc -l)" = 20
sha256sum "$out/fixture.tar.gz"
