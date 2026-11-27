#!/bin/sh
set -eu

cd /app
manager_pid=

cleanup() {
  status=$?
  trap - EXIT INT TERM
  if [ -n "$manager_pid" ]; then
    kill -TERM "$manager_pid" 2>/dev/null || :
    for _ in $(seq 1 50); do
      kill -0 "$manager_pid" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL "$manager_pid" 2>/dev/null || :
    wait "$manager_pid" 2>/dev/null || :
  fi
  nginx -s quit >/dev/null 2>&1 || :
  exit "$status"
}

trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

nginx
/app/node_modules/.bin/pm2-runtime /adapter/idle-candidate/pm2.idle.config.cjs &
manager_pid=$!
wait "$manager_pid"
