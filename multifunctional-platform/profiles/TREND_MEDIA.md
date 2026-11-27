# E7. Trend scoring groundwork

`trend_scoring.py` implements deterministic observation validation and scoring;
`trend_store.py` adds an append-only, per-instance PostgreSQL history and exact
score receipts containing the policy, input IDs/fingerprints, and result. Replay
reloads those exact observations and verifies the stored result fingerprint.
`trend_selection.py` applies a versioned profile policy for score age, minimum
score/confidence, category diversity and topic cooldown. `media_candidate_gate.py`
validates declared asset identity, media type/size/dimensions/duration, rights and
credit fields, trend/QA evidence hashes, and required QA assertions. For image
bytes, `verify_image_bytes()` uses Pillow to decode/verify JPEG/PNG bytes, apply the pinned 10 MiB and 40-million-pixel
limits, and bind actual byte length, SHA-256, MIME type and dimensions to the receipt. A passing result
is explicitly review-only and never publishable. `media_video_qa.py` verifies actual MP4
container/stream metadata, enforces size/duration/dimensions/time limits, decodes the full
clip with the pinned black/freeze filters, and returns three visual fingerprints; its
comparator reuses the pinned 0.15.28 Hamming/RGB-distance rule. Results remain
non-publishable and flagged footage requires review. `record_selection()`
serializes selection under an instance lock, persists immutable run/topic
receipts, and replays the same operation ID after an unknown database ACK.
These modules do not query trend platforms, collect images, or publish. A score
is evidence for editorial selection; it is not itself a claim that a topic is
popular.

`media_qa_runner.py` packages the existing image byte verifier and pinned video
QA into a one-shot container contract. It reads only `candidate.json` and
`asset.bin` from a read-only mount, enforces bounded regular-file reads, runs
without a network, and creates one exclusive `qa-receipt.json` in a separate
output mount. The receipt is marked `publishable=false`; no rights, visual
relevance, trend truth or approval is inferred. `Dockerfile.media-qa` asserts
the inherited application package is exactly 0.15.28. This is QA container
preparation, not media-generation or licensed-source acceptance.

`comfy_image_adapter.py` extends the exact 0.15.28 ComfyUI provider boundary to
collect a single PNG/JPEG/WebP output while reusing its approved workflow,
request ID, network client and history reconciliation. It refuses ambiguous
outputs and unsafe names, bounds the download, and atomically publishes the
file without replacement. A lost submit response stays unknown until the caller
reconciles the existing request ID; this adapter has no resubmit path. Submit
evidence records prompt/workflow/backend hashes and seed; download evidence
records the actual file hash. A caller must persistently bind both to the same
request because this adapter is not a durable job orchestrator. It does not
attest the installed model hash, rights, relevance or quality. Output is always
`publishable=false`, `rights=unknown`, `qa=pending` and must pass the
separate `media_qa_runner` before further review. Synthetic transport tests do
not prove a live ComfyUI workflow or model.

`media_generation_store.py` adds a versioned `editorial_media` PostgreSQL
journal for preparation, the one submission claim, provider acknowledgement or
unknown result, exact job reconciliation, polling, and completion. The immutable
snapshot carries prompt, workflow/backend/model hashes, seed, parameters,
deadline, media kind and Decimal budget/estimate. Deadline and estimated budget
are checked again before the `prepared → submitting` transition. Only a caller
receiving `result=transitioned` may perform the one network submit; replay of
that claim returns `result=duplicate`. A crash while `submitting` cannot create
a second claim. Unknown outcomes stay unknown until reconciliation binds one
remote ID; absent/ambiguous matches remain unknown. Completion requires actual
file hash/size/type and measured elapsed time/cost, and remains
`publishable=false`, `rights=unknown`, `qa=pending`.
Event replay includes the returned remote job ID and result hash, so a reused
event ID cannot mask a different result. Decimal inputs have bounded precision
and exponent. Invalid enum input types are rejected as contract errors.

The isolated PostgreSQL scenario was run against a disposable local cluster and
rolled back before the latest code-review fixes. After those fixes the scenario
was not rerun because a local PostgreSQL server is unavailable. It checks
budget/deadline gates, claim replay, unknown
reconciliation, event immutability, per-instance reads and both success/rejection
paths. This is a persistence contract only: no media worker currently wires the
store to ComfyUI, model-hash verifier, artifact store or QA container; no generator
was invoked and E7 runtime acceptance remains open.

`media_generation_runner.py` now composes the durable claim, image adapter, and
job journal for submit, unknown recovery, polling, and local output retention.
A caller provides the model-hash verifier that binds the verified artifact hash
to the checkpoint selected in the workflow; workflow/backend hashes are checked
before the first claim. Only a new claim in `submitting` may call the submit
adapter. A restarted `submitting` job is treated as unknown and reconciled
against a deterministic instance-scoped provider correlation ID; it is never
submitted again. Polling accepts only the already-bound `remote_job_id` for a
`submitted`/`running` job. It hashes bounded raw Comfy history bytes with a
length prefix, so the state receipt identifies the exact bytes read but is not a
signature or proof of provider authenticity. Poll transport failures preserve
the current job state. History is capped at 8 MiB; output subfolders are capped
at 512 characters and 16 safe path segments before use in the download query.
A completed job must report one safe output and
`publishable=false`; the runner stages the bounded download under the configured
output volume, checks the actual file size/hash/type, then hard-links one
request-scoped file without replacement. A retry after a lost database ACK
re-downloads the same provider output and accepts an existing file only when its
hash and size match; different bytes are retained as a collision error. The
append-only event records remote job ID, provider asset metadata, raw readback
hash, output hash/size/type and caller-measured usage. Completion remains
`publishable=false`, `rights=unknown`, and `qa=pending`.

Synthetic runner/adapter/store tests pass on Python 3.12 with the exact
`max-postiz-agent` package/import version `0.15.28` (48 passed; one PostgreSQL
case skipped). The full profiles + E8 suite passed 550 with 15 DB skips and one
existing Starlette warning. The isolated
PostgreSQL scenario was skipped because `EDITORIAL_MEDIA_JOBS_TEST_DSN` is not
configured; its prior run predates recent review fixes. The runner is not wired
into a worker or Compose service, local output retention is not yet routed
through C05/S06 Artifact Store, and no separate byte QA, approved production
workflow/model, Docker, VM113, or real ComfyUI inference is established.

The runner rejects an image job unless its Comfy graph has one connected
`SaveImage` node, contains no known video sink, and passes a trusted verifier of
the complete graph. The pinned source has an `EmptyImage → SaveImage` technical
probe without a generative model and a Wan `SaveVideo` example; neither is an
approved production image workflow/model. The guard prevents spending a durable
image attempt on an unverified graph.
After this guard, focused runner/adapter/store tests passed 22 with one
PostgreSQL skip; full profiles+E8 passed 521 with 15 PostgreSQL-DSN skips and
one warning.

`comfy_image_workflow_verifier.py` supplies a concrete strict pin: canonical
workflow fingerprint, exact node IDs/classes, checkpoint selection, and model
artifact SHA-256. It streams the model hash and refuses symlinks or paths outside
the configured model root. Synthetic tests cover graph mutation, model mismatch,
path escape, and duplicate JSON keys. There is still no approved production pin,
so this code does not enable a real generator or close E7 runtime acceptance.

`generated_media_c05_qa.py` adds a synthetic composition boundary that reuses
the S06 asset-store interface: it uploads generated image bytes with an
instance-scoped operation identity, verifies the finalized record and `head`,
reads the immutable asset back in bounded chunks, and invokes byte QA only on
those read-back bytes. The QA executor can call host-side `media_qa_docker.py`,
which launches the already-built image by immutable image ID with no network,
read-only root filesystem/input, dropped capabilities, resource limits, and no
Docker socket in application code. The receipt is bound to the C05 record
through `adapt_c05_media_asset`; rights remain `unknown`, QA remains `pending`,
and the result is never publishable. The coordinator can append the full
bounded C05 record, QA envelope and adapted-evidence hash as a new same-state
event on an already completed generation job. The original completion event
and result stay unchanged; identical evidence replays idempotently and changed
evidence conflicts. Synthetic subprocess and fake journal tests validate the
invocation, receipt binding and append-only event path. Journal evidence is
explicitly `caller_asserted_structure_validated`: the store checks structure
and bindings but does not cryptographically authenticate S06 or Docker
execution. The result remains review-only and cannot authorize publication.
Real Docker execution, PostgreSQL journal acceptance, S06 and VM113 runtime
acceptance remain unverified.

## Required observation

An observation binds one topic ID and label to a source, publisher group, region,
language, explicit start/end window, and observation time. It records the raw
current/previous count, the source-specific normalization maximum, and a
relevance value in `[0,1]`. Rights status must be `verified`, with hashes for
rights evidence, source terms, raw observation content, and publisher-group
independence evidence. The module checks field shape/hash format; it does not
independently verify rights, license terms, or publisher-group relationships.

## `trend-score-v1`

Policy supplies the exact topic/region/language/window/TTL, minimum independent
publisher groups and regions, and four Decimal weights summing to one. Formula:

- level = `min(current_count / source_max_count, 1)`;
- growth = `(current - previous) / previous`, clamped to `[-1,1]` and mapped to
  `[0,1]`; previous count zero means growth is missing;
- freshness = `max(0, 1 - age_seconds / ttl_seconds)`;
- relevance is the source observation's verified `[0,1]` signal.

Repeated rows from a source use the newest observation. Independent source
confirmation counts publisher groups, not URLs. Signals missing from all inputs
are omitted from the weighted score and lower signal coverage; they are never
silently filled with zero. Confidence is the product of signal coverage,
independent-source coverage, global region coverage when requested, and mean
freshness. Stale latest observations are excluded from score aggregation and
listed with source/content evidence. Result retains exact policy weights,
aggregate signal values, selected observation IDs and provenance. Conflicts in
topic labels or time windows fail closed. Decimal results are canonical strings,
so the exact result can be serialized to JSON without float conversion.

## Acceptance boundary

`test_trend_scoring.py` and `test_trend_store.py` use synthetic fixtures and
check deterministic replay, regional scope, source independence, missing
signals, stale data, rights gates, immutable persistence, exact-window reads,
score receipt replay, tamper detection, topic cooldown, category diversity and
idempotent selection operations.
The PostgreSQL acceptance case requires `EDITORIAL_TREND_TEST_DSN` ending in
`_test` or `_fixture`; it is skipped when that isolated database is absent.
The database schema is version 3; a version mismatch fails closed and requires
an explicit migration. There are no approved live trend providers, licensed image
collector or generation backend. Metadata checks do not prove rights, verify a trend
receipt or perform visual relevance review. The technical image/video tests use only
synthetic files; video decode, black/freeze flags and fingerprints do not establish
rights or editorial suitability. Never label synthetic scores as current popularity.

`media_asset_adapter.py` binds one finalized C05 record and the exact
`media-byte-qa-v1` receipt into the existing pinned `MediaAsset/v1` schema.
It checks C05 metadata enums/identifiers, exact image/video receipt field sets,
byte hash/length/MIME/identity, dimensions, video decode state, frame
fingerprints, flags and bounded duration; it records deterministic lineage and
invokes the pinned contract validator supplied by its caller. It always returns `review_only`,
`publishable=false`, `rights.status=unknown`, and `qa=pending`. C05 rights
references are hashed as provenance; they do not establish rights. Video QA
flags remain explicit blockers. The adapter does not read asset bytes, establish
license provenance, judge visual relevance, query trends, or connect to a
publisher. Twenty-seven synthetic tests pass against the existing `MediaAsset/v1`
schema; this is a contract adapter only, not a runtime or end-to-end acceptance.
The caller must authenticate the C05 and QA receipt origins; their self-hashes
alone do not authenticate their producers.


## Calendar-day and rolling-hour evidence

A caller scoring the current editorial day passes `version=trend-score-v2`,
`window_kind=today` and the profile's IANA `timezone` in place of
`window_seconds`. For an hourly report use `window_kind=rolling_hour`.
Provide the common measurement cutoff in `window_end` and the evaluation time in
`now`. Observations may arrive after the cutoff within the TTL. Each matching
observation must cover exactly the requested period, from local midnight or
one hour before the cutoff. The snapshot retains the timezone, mode and exact
UTC bounds. Source counts, coverage, rights evidence, TTL and independence use
the existing scoring rules. Historical v1 receipts replay under their original
policy. Synthetic acceptance uses three source groups; it does not measure
current public popularity.
