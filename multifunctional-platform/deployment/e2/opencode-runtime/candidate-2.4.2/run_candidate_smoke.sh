#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# -ne 6 ]]; then
  echo 'usage: run_candidate_smoke.sh CONTEXT_DIR CANDIDATE_IMAGE_ID BUILD_RECEIPT EXPECTED_RECEIPT_SHA256 SCENARIO OUTPUT_DIR' >&2
  exit 2
fi

context=$(realpath -- "$1")
candidate_image=$2
[[ -f $3 && ! -L $3 ]]
build_receipt=$(realpath -- "$3")
expected_build_receipt_sha256=$4
scenario=$5
output=$(realpath -- "$6")
[[ $context != *,* && $output != *,* ]]
expected_volume_uuid=53669360-37ee-4259-a109-287c190cb355
base_image=sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
expected_agent=0.15.28
expected_npm_sha512=32bbd467c52d83f90aa6c20846eecdad2870db408b6e26f0e3cda5a6b307c09b532cb25fa11aababd9f5d9e5782c57bb893b43df91a403fab8a67e3fcc8a56cf
expected_config_sha256=4883e808322c84d5efe347c06280373b6be3900adcb88524eaf371b9859f25e7
expected_probe_sha256=94a5208ffcdce1684cae9da63bf74d70ebc2eb5a9fb842065248d39e3fc27b2c
expected_receipt_verifier_sha256=02a3815113a85acd88d220ad786696d2af0eab75d6e28a630d8c0472dcd8cb62
expected_candidate_tag=max-postiz-opencode-candidate:2.4.2-agent-0.15.28

[[ $candidate_image =~ ^sha256:[a-f0-9]{64}$ ]]
[[ $expected_build_receipt_sha256 =~ ^[a-f0-9]{64}$ ]]
[[ $scenario == success || $scenario == drop_response || $scenario == denied_tool ]]
[[ -d $output ]]
[[ -f $build_receipt && ! -L $build_receipt ]]
[[ $(findmnt -n -o UUID -T "$output") == "$expected_volume_uuid" ]]
[[ -f $context/probe_candidate.py && -f $context/candidate-opencode.json && -f $context/verify_build_receipt.py ]]
python3 - "$context" "$base_image" "$expected_npm_sha512" "$expected_config_sha256" "$expected_probe_sha256" "$expected_receipt_verifier_sha256" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

context = Path(sys.argv[1])
base_image, expected_npm_sha512, expected_config, expected_probe, expected_receipt_verifier = sys.argv[2:]
lock_path = context / "runtime.lock.json"
raw = lock_path.read_bytes()
lock = json.loads(raw)
if (
    lock.get("agent_version") != "0.15.28"
    or lock.get("opencode_version") != "2.4.2"
    or lock.get("base_image_id") != base_image
    or lock.get("npm_sha512") != expected_npm_sha512
    or lock.get("smoke_config_sha256") != expected_config
    or lock.get("smoke_probe_sha256") != expected_probe
    or lock.get("smoke_receipt_verifier_sha256") != expected_receipt_verifier
    or lock.get("candidate_only") is not True
    or lock.get("runtime_accepted") is not False
    or lock.get("production_eligible") is not False
):
    raise SystemExit("CANDIDATE_SMOKE_LOCK_POLICY_INVALID")
for name, key in (
    ("candidate-opencode.json", "smoke_config_sha256"),
    ("probe_candidate.py", "smoke_probe_sha256"),
    ("run_candidate_smoke.sh", "smoke_runner_sha256"),
    ("verify_build_receipt.py", "smoke_receipt_verifier_sha256"),
):
    path = context / name
    if path.is_symlink() or not path.is_file() or path.resolve().parent != context:
        raise SystemExit("CANDIDATE_SMOKE_ASSET_PATH_INVALID")
    if hashlib.sha256(path.read_bytes()).hexdigest() != lock.get(key):
        raise SystemExit("CANDIDATE_SMOKE_ASSET_HASH_MISMATCH")
PY

base_actual=$(docker image inspect --format '{{.Id}}' "$base_image")
[[ $base_actual == "$base_image" ]]
candidate_actual=$(docker image inspect --format '{{.Id}}' "$candidate_image")
[[ $candidate_actual == "$candidate_image" ]]
candidate_tag_actual=$(docker image inspect --format '{{.Id}}' "$expected_candidate_tag")
[[ $candidate_tag_actual == "$candidate_image" ]]
build_receipt_sha256=$(sha256sum "$build_receipt" | cut -d' ' -f1)
[[ $build_receipt_sha256 == "$expected_build_receipt_sha256" ]]
lock_sha256=$(sha256sum "$context/runtime.lock.json" | cut -d' ' -f1)
python3 "$context/verify_build_receipt.py" "$build_receipt" "$expected_build_receipt_sha256" \
  "$context/runtime.lock.json" "$candidate_image" "$expected_candidate_tag" "$base_image"

run_id="$(date -u +%Y%m%dT%H%M%SZ)-$$"
root="$output/opencode-2.4.2-$scenario-$run_id"
candidate_name="e2-opencode-candidate-$run_id"
client_name="e2-opencode-smoke-$run_id"
mkdir -m 0700 -- "$root"
runtime="$root/runtime"
candidate_runtime="$runtime/candidate"
client_runtime="$runtime/client"
install -d -o 10001 -g 10001 -m 0700 "$candidate_runtime/data/opencode-runtime"
install -d -o 10001 -g 10001 -m 0700 \
  "$client_runtime/data/opencode-runtime" "$client_runtime/data/opencode-requests"
install -o 10001 -g 10001 -m 0600 "$context/candidate-opencode.json" \
  "$candidate_runtime/data/opencode-runtime/opencode.json"

candidate_id=
client_id=
candidate_attempted=false
client_attempted=false
unresolved_cleanup=0
cleanup() {
  local code=$?
  set +e
  local state_temp="$root/container-state.cleanup.txt"
  : >"$state_temp"
  for spec in "$client_name|$client_id|$base_image|$client_attempted|client" \
              "$candidate_name|$candidate_id|$candidate_image|$candidate_attempted|candidate"; do
    IFS='|' read -r name known_id expected_image attempted expected_role <<<"$spec"
    inspected=$(docker inspect --format '{{.Id}} {{.Image}} {{index .Config.Labels "codex.e2.run"}} {{index .Config.Labels "codex.e2.role"}}' "$name" 2>/dev/null)
    inspect_rc=$?
    if [[ $inspect_rc -ne 0 ]]; then
      if [[ $attempted == true ]]; then unresolved_cleanup=1; fi
      continue
    fi
    read -r found_id found_image found_run found_role <<<"$inspected"
    if [[ -z $run_id || $found_run != "$run_id" || $found_role != "$expected_role" ||
          $found_image != "$expected_image" ||
          ( -n $known_id && $found_id != "$known_id" ) ]]; then
      unresolved_cleanup=1
      continue
    fi
    docker inspect --format '{{.Id}} {{.Image}} {{.State.OOMKilled}} {{.HostConfig.NetworkMode}}' \
      "$found_id" >>"$state_temp" || unresolved_cleanup=1
    docker rm -f "$found_id" >/dev/null || unresolved_cleanup=1
  done
  if [[ -f $root/container-state.txt ]]; then
    cmp -s "$state_temp" "$root/container-state.txt" || unresolved_cleanup=1
  else
    mv -- "$state_temp" "$root/container-state.txt" || unresolved_cleanup=1
  fi
  rm -f -- "$state_temp"
  if [[ $unresolved_cleanup -ne 0 ]]; then
    printf '{"contract":"opencode-candidate-cleanup-v1","outcome":"unresolved","run_id":"%s"}\n' \
      "$run_id" >"$root/cleanup-unresolved.json"
    code=70
  fi
  if [[ $code -eq 0 && $unresolved_cleanup -eq 0 ]]; then
    if ! python3 - "$root/receipt.json" "$root/container-state.txt" "$root/acceptance.json" \
      "$scenario" "$run_id" "$expected_volume_uuid" "$base_image" "$candidate_image" \
      "$build_receipt_sha256" "$expected_candidate_tag" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

receipt_path, state_path, output_path = map(Path, sys.argv[1:4])
scenario, run_id, volume_uuid, base_image, candidate_image, build_receipt_sha256, candidate_tag = sys.argv[4:]
states = [line.split() for line in state_path.read_text(encoding="utf-8").splitlines()]
if len(states) != 2 or any(len(state) != 4 or state[2] != "false" for state in states):
    raise SystemExit("CANDIDATE_SMOKE_CONTAINER_STATE_INVALID")
client, candidate = states
if candidate[1:] != [candidate_image, "false", "none"]:
    raise SystemExit("CANDIDATE_SMOKE_IMAGE_OR_NETWORK_INVALID")
if client[1:] != [base_image, "false", "container:" + candidate[0]]:
    raise SystemExit("CANDIDATE_SMOKE_CLIENT_NAMESPACE_INVALID")
receipt_raw = receipt_path.read_bytes()
record = {
    "contract": "opencode-candidate-smoke-run-v1",
    "run_id": run_id,
    "scenario": scenario,
    "agent_version": "0.15.28",
    "opencode_version": "2.4.2",
    "volume_uuid": volume_uuid,
    "candidate_container_id": candidate[0],
    "candidate_image_id": candidate_image,
    "candidate_tag": candidate_tag,
    "build_receipt_sha256": build_receipt_sha256,
    "candidate_network_mode": "none",
    "client_container_id": client[0],
    "client_image_id": base_image,
    "client_network_mode": "container:" + candidate[0],
    "oom_killed": False,
    "probe_receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
    "container_state_sha256": hashlib.sha256(state_path.read_bytes()).hexdigest(),
}
output_path.write_text(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
PY
    then
      code=70
    else
      if ! sha256sum "$root/receipt.json" >"$root/receipt.sha256" ||
         ! sha256sum "$root/acceptance.json" >"$root/acceptance.sha256"; then
        code=70
      fi
    fi
  fi
  if [[ $code -ne 0 || $unresolved_cleanup -ne 0 ]]; then
    rm -f -- "$root/acceptance.json" "$root/acceptance.sha256"
  fi
  if [[ $code -eq 0 && $unresolved_cleanup -eq 0 ]]; then
    echo "CANDIDATE_SMOKE_OK run_id=$run_id scenario=$scenario"
  fi
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

candidate_attempted=true
candidate_id=$(docker run --pull never --detach --name "$candidate_name" \
  --label "codex.e2.run=$run_id" --label "codex.e2.role=candidate" \
  --network none --user 10001:10001 --read-only --cap-drop ALL \
  --security-opt no-new-privileges --pids-limit 128 --memory 1536m --memory-swap 1536m \
  --cpus 2 --tmpfs /tmp:rw,mode=1777,size=128m \
  --mount "type=bind,src=$candidate_runtime,dst=/runtime,rw" "$candidate_image")
[[ $(docker inspect --format '{{.Image}} {{.HostConfig.NetworkMode}}' "$candidate_id") == "$candidate_image none" ]]

ready=false
for _ in $(seq 1 120); do
  [[ $(docker inspect --format '{{.State.Running}}' "$candidate_id") == true ]]
  if docker exec "$candidate_id" test -s /runtime/data/opencode-runtime/access.json; then
    ready=true
    break
  fi
  sleep 0.5
done
[[ $ready == true ]]
docker cp "$candidate_id:/runtime/data/opencode-runtime/access.json" \
  "$client_runtime/data/opencode-runtime/access.json"
[[ -f $client_runtime/data/opencode-runtime/access.json &&
   ! -L $client_runtime/data/opencode-runtime/access.json ]]
chown 10001:10001 "$client_runtime/data/opencode-runtime/access.json"
chmod 0600 "$client_runtime/data/opencode-runtime/access.json"

client_attempted=true
client_id=$(docker run --pull never --detach --name "$client_name" \
  --label "codex.e2.run=$run_id" --label "codex.e2.role=client" \
  --network "container:$candidate_id" --user 10001:10001 --read-only \
  --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 \
  --memory 768m --memory-swap 768m --cpus 1 \
  --tmpfs /tmp:rw,mode=1777,size=128m \
  --mount "type=bind,src=$client_runtime,dst=/runtime,rw" \
  --mount "type=bind,src=$context/probe_candidate.py,dst=/opt/probe_candidate.py,ro" \
  --entrypoint /opt/venv/bin/python "$base_image" \
  /opt/probe_candidate.py --scenario "$scenario")
[[ $(docker inspect --format '{{.HostConfig.NetworkMode}}' "$client_id") == "container:$candidate_id" ]]
client_status=$(docker wait "$client_id")
docker logs "$client_id" >"$root/receipt.json"
[[ $client_status == 0 ]]
python3 - "$root/receipt.json" "$scenario" "$expected_agent" <<'PY'
import json
import sys

receipt = json.loads(open(sys.argv[1], encoding="utf-8").read())
scenario, agent = sys.argv[2:]
expected_outcome = "unknown" if scenario == "drop_response" else "completed"
expected_provider_requests = 2 if scenario == "denied_tool" else 1
if (
    receipt.get("contract") != "opencode-candidate-smoke-v1"
    or receipt.get("agent_version") != agent
    or receipt.get("opencode_version") != "2.4.2"
    or receipt.get("scenario") != scenario
    or receipt.get("client_outcome") != expected_outcome
    or receipt.get("authenticated_info") is not True
    or receipt.get("native_adapter") is not True
    or receipt.get("deny_all_permissions") is not True
    or receipt.get("default_route_absent") is not True
    or receipt.get("provider_requests") != expected_provider_requests
):
    raise SystemExit("CANDIDATE_SMOKE_RECEIPT_INVALID")
if scenario == "denied_tool" and (
    receipt.get("tool_call_attempted") is not True
    or receipt.get("tool_denied") is not True
    or receipt.get("tool_side_effect_requests") != 0
    or receipt.get("tool_call_id") != "call-candidate-synthetic"
):
    raise SystemExit("CANDIDATE_SMOKE_TOOL_DENIAL_RECEIPT_INVALID")
PY
[[ $(docker inspect --format '{{.State.OOMKilled}}' "$candidate_id") == false ]]
[[ $(docker inspect --format '{{.State.OOMKilled}}' "$client_id") == false ]]
candidate_state=$(docker inspect --format '{{.Id}} {{.Image}} {{.State.OOMKilled}} {{.HostConfig.NetworkMode}}' "$candidate_id")
client_state=$(docker inspect --format '{{.Id}} {{.Image}} {{.State.OOMKilled}} {{.HostConfig.NetworkMode}}' "$client_id")
printf '%s\n%s\n' "$client_state" "$candidate_state" >"$root/container-state.txt"
