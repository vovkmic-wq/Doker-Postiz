#!/bin/sh
set -eu

read_secret() {
    file="$1"
    [ -r "$file" ] || { echo "required secret is unreadable: $file" >&2; exit 1; }
    cat "$file"
}

export S03_PASSWORD="$(read_secret /run/secrets/s03_password)"
export S04_PASSWORD="$(read_secret /run/secrets/s04_password)"

psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set ON_ERROR_STOP=1 <<'SQL'
\getenv s03_password S03_PASSWORD
\getenv s04_password S04_PASSWORD
CREATE ROLE s03_state_store LOGIN PASSWORD :'s03_password';
CREATE ROLE s04_job_api LOGIN PASSWORD :'s04_password';
CREATE SCHEMA s03 AUTHORIZATION s03_state_store;
CREATE SCHEMA s04 AUTHORIZATION s04_job_api;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE editorial FROM PUBLIC;
GRANT CONNECT ON DATABASE editorial TO editorial_admin, s03_state_store, s04_job_api;
GRANT USAGE, CREATE ON SCHEMA s03 TO s03_state_store;
GRANT USAGE, CREATE ON SCHEMA s04 TO s04_job_api;
SQL

unset S03_PASSWORD S04_PASSWORD
