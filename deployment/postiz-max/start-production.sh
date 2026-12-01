#!/bin/sh
# Schema changes require a separate explicit owner operation.
set -eu
cd /app

manager_pid=

stop_process() {
  pid=$1
  kill -TERM "$pid" 2>/dev/null || return 0
  for _ in $(seq 1 50); do
    if ! kill -0 "$pid" 2>/dev/null; then
      wait "$pid" 2>/dev/null || :
      return 0
    fi
    sleep 0.1
  done
  kill -KILL "$pid" 2>/dev/null || :
  return 1
}

cleanup() {
  status=$?
  trap - EXIT INT TERM
  if [ -n "$manager_pid" ]; then
    stop_process "$manager_pid" || :
  fi
  node -e '
    const { spawn } = require("node:child_process");
    let child;
    try { child = spawn("nginx", ["-s", "quit"], { stdio: "ignore" }); }
    catch { process.exit(0); }
    const deadline = setTimeout(() => { child.kill("SIGKILL"); process.exit(1); }, 5000);
    child.once("error", () => { clearTimeout(deadline); process.exit(0); });
    child.once("close", () => { clearTimeout(deadline); process.exit(0); });
  ' || :
  exit "$status"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

nginx
pm2-runtime /adapter/production-processes.config.cjs &
manager_pid=$!
if wait "$manager_pid"; then
  manager_status=0
else
  manager_status=$?
fi
manager_pid=
exit "$manager_status"
