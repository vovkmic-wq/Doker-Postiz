#!/bin/sh
set -eu

case "${1:-}" in
    postiz)
        DATABASE_URL=$(cat /run/secrets/postiz_database_url)
        JWT_SECRET=$(cat /run/secrets/postiz_jwt)
        EDITORIAL_OWNER_USER_ID=$(cat /run/secrets/editorial_owner_user_id)
        EDITORIAL_OWNER_ORGANIZATION_ID=$(cat /run/secrets/editorial_owner_organization_id)
        : "${DATABASE_URL:?}" "${JWT_SECRET:?}" "${EDITORIAL_OWNER_USER_ID:?}" "${EDITORIAL_OWNER_ORGANIZATION_ID:?}"
        export DATABASE_URL JWT_SECRET EDITORIAL_OWNER_USER_ID EDITORIAL_OWNER_ORGANIZATION_ID
        exec /bin/sh /adapter/start-production.sh
        ;;
    temporal)
        POSTGRES_PWD=$(cat /run/secrets/temporal_postgres_password)
        : "${POSTGRES_PWD:?}"
        export POSTGRES_PWD
        exec /etc/temporal/entrypoint.sh autosetup
        ;;
    *) exit 64 ;;
esac
