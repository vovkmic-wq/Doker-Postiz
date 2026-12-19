#!/bin/sh
set -eu

read_secret() {
    file="$1"
    [ -r "$file" ] || { echo "required secret is unreadable: $file" >&2; exit 1; }
    cat "$file"
}

umask 077
s03_password="$(read_secret /run/secrets/s03_password)"
s04_password="$(read_secret /run/secrets/s04_password)"
sql_file="$(mktemp /tmp/editorial-roles.XXXXXX)"

new_tag() {
    printf 'recept_%s' "$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
}

s03_tag="$(new_tag)"
while :; do
    case "$s03_password" in *"\$$s03_tag\$"*) s03_tag="$(new_tag)" ;; *) break ;; esac
done
s04_tag="$(new_tag)"
while :; do
    case "$s04_password" in *"\$$s04_tag\$"*) s04_tag="$(new_tag)" ;; *) break ;; esac
done

printf 'CREATE ROLE s03_state_store LOGIN PASSWORD $%s$%s$%s$;\n' "$s03_tag" "$s03_password" "$s03_tag" >"$sql_file"
printf 'CREATE ROLE s04_job_api LOGIN PASSWORD $%s$%s$%s$;\n' "$s04_tag" "$s04_password" "$s04_tag" >>"$sql_file"
cat >>"$sql_file" <<'SQL'
CREATE SCHEMA s03 AUTHORIZATION s03_state_store;
CREATE SCHEMA s04 AUTHORIZATION s04_job_api;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE editorial FROM PUBLIC;
GRANT CONNECT ON DATABASE editorial TO editorial_admin, s03_state_store, s04_job_api;
GRANT USAGE, CREATE ON SCHEMA s03 TO s03_state_store;
GRANT USAGE, CREATE ON SCHEMA s04 TO s04_job_api;
SQL
if [ "$(id -u)" -eq 0 ]; then
    chown postgres:postgres "$sql_file"
fi
chmod 0400 "$sql_file"
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set ON_ERROR_STOP=1 --file="$sql_file"
rm -f "$sql_file"
unset s03_password s04_password
