#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'if [[ -n ${cid:-} ]]; then docker rm -f -v "$cid" >/dev/null; fi; rm -f "$tmp/control.test" "$tmp/init.sql"; rmdir "$tmp"' EXIT
CGO_ENABLED=0 go test -c -o "$tmp/control.test" .
python3 - <<'PY' > "$tmp/init.sql"
import pathlib,ast
src=pathlib.Path("../../../profiles/registry.py").read_text()
ddl={a.targets[0].id:a.value.value for a in ast.parse(src).body if isinstance(a,ast.Assign) and isinstance(a.targets[0],ast.Name) and isinstance(a.value,ast.Constant)}
print("CREATE SCHEMA editorial_control;")
for key in ["DDL","INSTANCE_RLS_DDL","POLL_LEASE_DDL","POLL_LEASE_RLS_DDL"]:print(ddl[key])
PY
cid=$(docker run --network none --pull never --rm -d -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=test_control postgres:16.15-bookworm -c listen_addresses='')
for i in {1..60};do
 if docker exec "$cid" sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres -d test_control' >/dev/null;then break;fi
 sleep 1
done
docker exec -i "$cid" psql -U postgres -d test_control -Xq -v ON_ERROR_STOP=1 <"$tmp/init.sql"
docker cp "$tmp/control.test" "$cid:/tmp/control.test"
docker exec -u postgres -e NEWS_CONTROL_DISPOSABLE=1 "$cid" /tmp/control.test -test.run '^TestDisposablePG$' -test.v -test.timeout=50s
