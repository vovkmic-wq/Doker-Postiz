# E7 generation worker and C05/S06 byte QA

## Runtime boundary

`profiles/compose.media-generation.yaml` defines two isolated roles:

- `media-generation-worker` processes one explicit `EDITORIAL_INSTANCE_ID` and
  `MEDIA_REQUEST_ID` per invocation. It submits only a new durable claim,
  reconciles an already unknown claim without resubmitting, polls only its
  bound remote job ID, and persists a completed image through the existing
  S06/C05 contract.
- `media-qa-service` checks the exact bytes returned by C05 readback. It accepts
  only authenticated PNG/JPEG input with an exact finalized C05 record, runs the
  existing bounded Pillow byte check, and returns `media-byte-qa-v1`. It has no
  published port. Worker and QA service share only their private internal QA
  network; the worker has no Docker socket.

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
- `MEDIA_IMAGE_PIN_ROOT`: directory containing the approved
  `image-pin.json`;
- `COMFYUI_ROOT`: read-only ComfyUI root containing `models/checkpoints`,
  mounted with matching bytes into ComfyUI;
- `MEDIA_JOBS_DSN_SECRET_FILE`, `MEDIA_S06_TOKEN_SECRET_FILE`,
  `MEDIA_QA_TOKEN_SECRET_FILE`: ignored files with the respective secrets;
- `MEDIA_OUTPUT_VOLUME`: unique persistent output volume for that instance.

For a prepared generation job, the instance config must select the pinned
ComfyUI workflow, `COMFYUI_BASE_URL` must be the internal
`http://comfyui:8188` endpoint, and the mounted model artifact must match the
strict pin. `media-generation-worker` will fail closed when any binding is
missing or mismatched. A completed synthetic image job can exercise only the
durable-output → C05/S06 → isolated byte-QA path without loading a model.

Activate only after the above private dependencies and exact pins have been
verified:

The two component Dockerfiles preserve the pinned base entrypoint
`/opt/venv/bin/python -m platform_entry` and set `CMD` to the allowlisted
`media-generation` or `media-qa-service` role. Each image copies the current
`platform_entry.py` into its own module directory so the verified role map is
used even when the base image predates the E7 roles.

```powershell
docker compose -f multifunctional-platform/profiles/compose.media-generation.yaml `
  --profile media-generation up --build media-generation-worker
```

The worker is one-shot and has `restart: "no"`; an unresolved remote effect is
not converted into a retry. Review the worker's redacted JSON state before any
separate action. The successful local tests use synthetic PNG fixtures and a
synthetic HTTP QA service. VM Compose, isolated PostgreSQL and S06 runtime have
not yet been accepted. No approved production model/workflow is currently
available, so this does not establish A12 or real image/video inference. The
worker currently handles image generation only; the existing MP4 byte QA does
not make video generation an accepted path.
