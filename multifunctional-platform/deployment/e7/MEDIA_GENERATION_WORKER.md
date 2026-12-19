# E7 generation worker and C05/S06 byte QA

## Runtime boundary

`profiles/compose.media-generation.yaml` defines image and video workers plus an
isolated QA role:

- `media-generation-worker` processes one explicit `EDITORIAL_INSTANCE_ID` and
  `MEDIA_REQUEST_ID` per invocation. It submits only a new durable claim,
  reconciles an already unknown claim without resubmitting, polls only its
  bound remote job ID, and persists a completed image through the existing
  S06/C05 contract.
- `media-qa-service` checks the exact bytes returned by C05 readback. It accepts
  authenticated PNG/JPEG or MP4 input with an exact finalized C05 record. It runs
  the bounded Pillow image check or pinned FFmpeg video decode/fingerprint check,
  and returns `media-byte-qa-v1`. It has no published port. Workers and QA
  service share only their private internal QA network; workers have no Docker
  socket.
- `media-video-generation-worker` uses the exact 0.15.28 `ComfyUI` provider,
  `media_generation_store`, and a separate three-artifact Wan pin. Before its
  sole submit it checks the workflow fingerprint, exact node map, one `SaveVideo`
  output, each loader-to-artifact binding and measured size/SHA of all three
  model files. A durable `submitting` claim is committed before the HTTP request.
  Unknown outcomes are reconciled through history and queue and never resubmitted.
  Completed MP4 bytes go through the same C05/S06 readback path and video QA.

The completed job is bound to its durable local output by exact media type,
size, SHA-256 and decoded dimensions before C05 is called. C05 begin/finalize,
head and bounded readback run through the existing `ReceptAssetStore` and
contract-bound `ReceptHTTPClient` as S08. The resulting MediaAsset and journal
event remain `review_only`, `publishable=false`, `rights=unknown`, `qa=pending`.
No action in this path approves rights, confirms trend relevance, schedules,
publishes, or sends content.

## Compose inputs

The Compose file requires these non-secret values through environment or an
ignored local `.env` file:

- `EDITORIAL_BASE`: local image repository/tag whose `docker image inspect`
  `.Id` has been checked against the approved 0.15.28 image ID. A bare Docker
  image ID is not a valid `FROM` reference for this build argument;
- `EDITORIAL_INSTANCE_ID`, `MEDIA_REQUEST_ID`: one existing durable job;
- `EDITORIAL_INTERNAL_NETWORK`, `RECEPT_NETWORK`: already provisioned private
  networks for that instance's database and S06 service;
- `MEDIA_QA_NETWORK`: unique worker-to-QA internal network;
- `MEDIA_EDITORIAL_ROOT`: read-only verified instance root;
- `COMFYUI_BASE_URL`: internal `http://comfyui:8188` endpoint;
- `MEDIA_IMAGE_PIN_ROOT` for the image worker and `MEDIA_VIDEO_PIN_ROOT` for the
  video worker: read-only directories containing their respective approved pin;
- `COMFYUI_ROOT`: read-only ComfyUI root containing the model directories required
  by the selected pin, mounted with matching bytes into the provider;
- `MEDIA_JOBS_DSN_SECRET_FILE`, `MEDIA_S06_TOKEN_SECRET_FILE`,
  `MEDIA_QA_TOKEN_SECRET_FILE`: ignored files with the respective secrets;
- `MEDIA_OUTPUT_VOLUME`: unique persistent output volume for that instance.

Current Compose enables required storage admission. Set
`EDITORIAL_STORAGE_ADMISSION_HOST_DIR` to the isolated read-only instance
bundle with `policy.json`, `snapshot.json`, and `snapshot.ready.json`. Set
`EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256` to the reviewed runtime
storage-policy-v2 SHA-256. Configure both signing key IDs through
`EDITORIAL_STORAGE_POLICY_SIGNING_KEY_ID` and
`EDITORIAL_STORAGE_SNAPSHOT_SIGNING_KEY_ID`, and mount the matching trusted
public-key files through `EDITORIAL_STORAGE_POLICY_PUBLIC_KEY_HOST_FILE` and
`EDITORIAL_STORAGE_SNAPSHOT_PUBLIC_KEY_HOST_FILE`. The policy and snapshot must
match the exact profile, instance and storage scope. The required path rejects
synthetic dry-run policy, stale samples, missing mounts and unverified
signatures.

For a prepared generation job, the instance config must select the pinned
ComfyUI workflow, `COMFYUI_BASE_URL` must be the internal
`http://comfyui:8188` endpoint, and the mounted model artifact must match the
strict pin. Both workers fail closed when a binding is missing or mismatched. A
completed synthetic image or video job can exercise durable-output → C05/S06 →
isolated byte-QA without loading a model.

Activate only after the above private dependencies and exact pins have been
verified:

The component Dockerfiles preserve the pinned base entrypoint
`/opt/venv/bin/python -m platform_entry` and set `CMD` to the allowlisted
`media-generation`, `media-video-generation` or `media-qa-service` role. Each image copies the current
`platform_entry.py` into its own module directory so the verified role map is
used even when the base image predates the E7 roles.

```powershell
docker compose -f multifunctional-platform/profiles/compose.media-generation.yaml `
  --profile media-generation up --build media-generation-worker
```

For the CPU Wan fixture, add the `deployment/e7/comfy-cpu/compose.comfy-cpu.yaml`
overlay. It connects the video worker to internal network `comfy_test`, sets
`COMFYUI_BASE_URL=http://comfyui:8188`, and reads `/run/pins/pin.json`. Set
`MEDIA_VIDEO_PIN_ROOT` to the ignored directory containing that pin; `COMFYUI_ROOT`
must contain all three exact model artifact paths from it.

Workers are one-shot and use `restart: "no"`; an unresolved remote effect is not
converted into a retry. Review redacted job state before any separate action.
Local exact 0.15.28 tests use synthetic model bytes, graph and MP4; they do not
exercise the multi-gigabyte Wan weights. VM video inference and A12 acceptance
remain separate evidence. QA results are review-only and do not establish rights
or permit publication.
