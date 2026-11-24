#!/bin/sh
# VM113 only. Uses E1 fixtures, without a Docker socket inside the test container.
set -eu
mountpoint -q /srv/max-postiz-e1
cd /srv/max-postiz-e1/integration
project=maxpostiz-e2-supervisor
dc() { docker compose -f compose.yaml -p maxpostiz-e2-receipt "$@"; }
for name in "$project" maxpostiz-e2-receipt; do
    test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$name")"
done
clean() {
    dc down --remove-orphans
    docker ps -aq --filter "label=com.docker.compose.project=$project" | xargs -r docker rm -f >/dev/null
}
trap clean EXIT
dc up --pull never -d --wait fixture-db
worker=$(docker run -d --network none --label "com.docker.compose.project=$project" --entrypoint /bin/sleep max-postiz-editorial-e1:0.15.28 120)
gateway=$(docker run -d --network none --label "com.docker.compose.project=$project" --entrypoint /bin/sleep max-postiz-editorial-e1:0.15.28 120)
export E2_DOCKER_STOPPED_FIXTURE
E2_DOCKER_STOPPED_FIXTURE=$(PYTHONPATH="$PWD/inputs/science/libs" python3 -B - "$worker" "$gateway" <<'PY'
import json
from pathlib import Path
import sys

import docker_supervisor as sup

worker, gateway = sys.argv[1:]
boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
bindings = {}
for role, ident in (("worker", worker), ("gateway", gateway)):
    spec = sup.inspect(ident)
    bindings[role] = dict(id=ident, image=spec["Image"], group=str(sup.cgroup(spec)),
                          boot_id=boot, started_at=spec["State"]["StartedAt"])
sup.docker("kill", "--signal", "KILL", worker)
assert sup.docker("wait", worker) == "137"
sup.docker("stop", "--time", "3", gateway)
states = {}
for binding in bindings.values():
    ident = binding["id"]
    spec = sup.inspect(ident)
    sup.check_drained(spec, Path(binding["group"]))
    states[ident] = {"Image": spec["Image"], "State": spec["State"]}
print(json.dumps(dict(bindings=bindings, states=states)))
PY
)
dc run --rm --no-deps --pull never \
    -e E2_DOCKER_STOPPED_FIXTURE -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    -e PYTHONPATH=/inputs/science/libs:/inputs/science/project \
    -e TEST_DATABASE_URL=postgresql+psycopg://mobile_test@fixture-db:5432/editorial_mobile_fixture \
    -v "$PWD/inputs/science/project/migrations:/opt/venv/lib/python3.12/migrations:ro" \
    -v "$PWD/inputs/science/project/alembic.ini:/opt/venv/lib/python3.12/alembic.ini:ro" \
    --entrypoint /opt/venv/bin/python editorial-integration -m pytest -q -p no:cacheprovider \
    /inputs/science/project/tests/test_docker_quarantine.py
