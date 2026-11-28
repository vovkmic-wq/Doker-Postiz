#!/bin/bash
# Exercise the durable normalization job on an internal VM113 network from a fresh fixture.
set -euo pipefail
umask 077
mountpoint -q /srv/max-postiz-e1
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d /srv/max-postiz-e1/e5-vertical.XXXXXXXX)
project="e5-vertical-${work##*.}"; project=${project,,}
: "${EDITORIAL_POSTGRES_IMAGE:?Set the verified disposable PostgreSQL image ID}"
: "${E5_S03_IMAGE_ID:?Set the verified 0.15.28 / recipes-v1 1.3.2 S03 image ID}"
: "${E5_S04_IMAGE_ID:?Set the verified 0.15.28 / recipes-v1 1.3.2 S04 image ID}"
: "${E5_S06_IMAGE_ID:?Set the verified 0.15.28 / recipes-v1 1.3.2 S06 image ID}"
: "${E5_S08_IMAGE_ID:?Set the verified 0.15.28 / recipes-v1 1.3.2 S08 image ID}"
s03="$E5_S03_IMAGE_ID"
s04="$E5_S04_IMAGE_ID"
s06="$E5_S06_IMAGE_ID"
s08="$E5_S08_IMAGE_ID"
for image in "$s03" "$s04" "$s06" "$s08" "$EDITORIAL_POSTGRES_IMAGE"; do docker image inspect "$image" >/dev/null; done
cd "$work"
mkdir postgres state jobs assets worker seed check journal store
for dir in postgres state jobs assets worker seed check; do chmod 0700 "$dir"; done
# Synthetic credentials are prepared per service. Nothing containing a private key or password is logged.
openssl genpkey -algorithm ed25519 -out assets/private
openssl pkey -in assets/private -pubout -out worker/public
python3 - <<'PY'
import hashlib,json,os,pathlib,secrets
def put(path,value):
    p=pathlib.Path(path);p.write_text(value)
def token():return secrets.token_urlsafe(40)
for n in ["admin","s03","s04"]:put("postgres/"+n,token())
def dsn(role,name):return f"postgresql://{role}:"+pathlib.Path("postgres/"+name).read_text()+"@editorial-postgres:5432/editorial"
put("state/dsn",dsn("s03_state_store","s03"));put("jobs/dsn",dsn("s04_job_api","s04"));put("seed/dsn",dsn("s03_state_store","s03"))
tokens={"S02":token(),"S04":token(),"S08":token()}
subjects={"S02":"relay-vertical","S04":"jobs-vertical","S08":"recipe-normalizer"}
creds={r:dict(role=r,subject=subjects[r],token_sha256=hashlib.sha256(t.encode()).hexdigest()) for r,t in tokens.items()}
for d,rs in [("state",tokens),("jobs",["S02","S08"])]:put(d+"/roles",json.dumps({"credentials":[creds[r] for r in rs]}))
put("assets/roles",json.dumps({"credentials":[{**creds["S08"],"read_scopes":["preparation"],"write_scopes":["preparation"]}]}))
for f in ["seed/worker","worker/token"]:put(f,tokens["S08"])
for f in ["seed/relay","check/relay"]:put(f,tokens["S02"])
put("jobs/token",tokens["S04"]);put("state/permit",token());put("jobs/key",token())
pub=pathlib.Path("worker/public").read_text();put("seed/public",pub)
for d in ["state","jobs"]:put(d+"/keys",json.dumps({"keys":{"e5-vertical":pub}}))
for d in ["postgres","state","jobs","assets","worker","seed","check","journal","store"]:
    uid=999 if d=="postgres" else 10001
    for p in pathlib.Path(d).iterdir():os.chown(p,uid,uid);p.chmod(0o400)
    os.chown(d,uid,uid);os.chmod(d,0o700 if d in ("store","journal") else 0o500)
PY
export EDITORIAL_ADMIN_PASSWORD_FILE=$work/postgres/admin S03_PASSWORD_FILE=$work/postgres/s03 S04_PASSWORD_FILE=$work/postgres/s04
# Each Docker default pool allocates a /16. Pick one unused /28 for this internal fixture.
subnet=$(python3 - <<'PYNET'
import ipaddress,json,subprocess
def run(*args):
    return subprocess.check_output(args,text=True)
ids=run("docker","network","ls","-q").split()
nets=json.loads(run("docker","network","inspect",*ids))
used=[ipaddress.ip_network(c["Subnet"],strict=False) for n in nets for c in (n["IPAM"]["Config"] or []) if c.get("Subnet")]
for r in json.loads(run("ip","-j","-4","route","show","table","all")):
    if r.get("dst") and r["dst"]!="default":
        used.append(ipaddress.ip_network(r["dst"],strict=False))
for candidate in ipaddress.ip_network("198.18.24.0/24").subnets(new_prefix=28):
    if not any(n.version==4 and candidate.overlaps(n) for n in used):
        print(candidate)
        break
else:raise RuntimeError("No available subnet for normalization fixture")
PYNET
)
printf 'networks:\n  editorial_storage:\n    ipam:\n      config:\n        - subnet: %s\n' "$subnet" > "$work/network.yaml"
dc() { docker compose -p "$project" -f "$here/compose.editorial-postgres.yaml" -f "$work/network.yaml" "$@"; }
cleanup() {
    for s in worker jobs assets state; do
        docker stop -t 3 "$project-$s" >/dev/null 2>&1 || true
    done
    # Keep private logs, journals, assets, credentials and the named PostgreSQL volume for inspection.
    for s in worker jobs assets state; do
        if docker container inspect "$project-$s" >/dev/null 2>&1; then
            docker logs "$project-$s" >"$work/$s.log" 2>&1 || true
            docker rm "$project-$s" >/dev/null || true
        fi
    done
    dc down >/dev/null
}
trap cleanup EXIT
dc up -d --pull never --wait
common=(--pull never --network "${project}_editorial_storage" --read-only --cap-drop ALL --security-opt no-new-privileges
        --pids-limit 96 --memory 420m --cpus 1 --user 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,size=64m,mode=1777)
state=(-v "$work/state:/run/secrets:ro" -e S03_DATABASE_DSN_FILE=/run/secrets/dsn -e S03_CREDENTIALS_FILE=/run/secrets/roles
       -e S03_PERMIT_KEY_FILE=/run/secrets/permit -e S03_PIN_KEYS_FILE=/run/secrets/keys -e S03_HOST=0.0.0.0 -e S03_PORT=8000)
jobs=(-v "$work/jobs:/run/secrets:ro" -e S04_DATABASE_DSN_FILE=/run/secrets/dsn -e S04_CREDENTIALS_FILE=/run/secrets/roles
      -e S04_STATE_TOKEN_FILE=/run/secrets/token -e S04_PIN_KEYS_FILE=/run/secrets/keys -e S04_CLAIM_KEY_FILE=/run/secrets/key
      -e S04_STATE_URL=http://state-store:8000 -e S04_HOST=0.0.0.0 -e S04_PORT=8000)
docker run --rm "${common[@]}" "${state[@]}" --entrypoint /opt/venv/bin/python "$s03" -m state_store_migrate
docker run --rm "${common[@]}" "${jobs[@]}" --entrypoint /opt/venv/bin/python "$s04" -m job_api_service --migrate
docker run -d --name "$project-state" --network-alias state-store "${common[@]}" "${state[@]}" "$s03" >/dev/null
docker run -d --name "$project-jobs" --network-alias job-api "${common[@]}" "${jobs[@]}" "$s04" >/dev/null
docker run -d --name "$project-assets" --network-alias artifact-store "${common[@]}" -v "$work/assets:/run/secrets:ro" \
    -v "$work/store:/var/lib/s06" -e S06_CREDENTIALS_FILE=/run/secrets/roles -e S06_PIN_PRIVATE_KEY_FILE=/run/secrets/private \
    -e S06_PIN_KEY_ID=e5-vertical -e S06_STORE_ROOT=/var/lib/s06 -e S06_HOST=0.0.0.0 -e S06_PORT=8000 "$s06" >/dev/null
wait_peers() {
for s in "$@"; do
    ready=false
    for ((i=0;i<45;i++)); do
        if docker exec "$project-$s" /opt/venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready',timeout=2)" >/dev/null 2>&1; then ready=true; break; fi
        sleep 1
    done
    "$ready" || { echo "$s readiness failed" >&2; exit 1; }
done
}
wait_peers state jobs assets
probe() {
    docker run --rm "${common[@]}" -v "$work/$1:/run/secrets:ro" \
        -v "$here/normalizer_container_smoke.py:/tmp/normalizer_container_smoke.py:ro" \
        -v "$here/normalizer_http_vertical.py:/tmp/vertical.py:ro" \
        --entrypoint /opt/venv/bin/python "$s08" /tmp/vertical.py "$2"
}
probe seed seed
docker run -d --name "$project-worker" "${common[@]}" -v "$work/worker:/run/secrets:ro" -v "$work/journal:/var/lib/s08" \
    -e RECEPT_TOKEN_FILE=/run/secrets/token -e C05_PIN_PUBLIC_KEY_FILE=/run/secrets/public -e C05_PIN_KEY_ID=e5-vertical \
    -e S08_WORKER_ID=recipe-normalizer "$s08" >/dev/null
probe check verify

docker stop -t 3 "$project-worker" "$project-jobs" "$project-state" >/dev/null
dc stop >/dev/null
dc up -d --pull never --wait
docker start "$project-state" "$project-jobs" >/dev/null
wait_peers state jobs
probe check verify
probe seed barrier
echo E5_POST_RESTART_READBACK_OK
