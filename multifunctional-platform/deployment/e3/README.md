# E3 synthetic instance root

`prepare_instance_root.py` creates the minimal read-only application root needed
to start an isolated E3 test instance. It accepts no source path. The helper
loads `data/platform-e0/source-snapshot.zip` from the repository, applies the E8
SHA-256 pin (`7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`),
checks the reuse manifest, and requires both installed package and module version
`0.15.28`. A legacy checkout under `C:/script` is rejected as an output path.

The output contains the startup inputs confirmed by the E3 test Compose:

- `config/app.json`, based on the pinned example with fake adapters and video
  generation disabled;
- `config/sources.json` with an empty source list;
- `config/publishing.json` with empty Postiz settings, targets and tasks;
- a disabled synthetic channel in `TOPIC.md`;
- the complete pinned `schemas/` and `migrations/` trees, plus `alembic.ini`;
- empty `data/state`, `data/media`, `data/logs` and `data/hourly-articles` mount
  directories.

It does not copy `.env`, credentials, target bindings, enabled sources, media,
state databases, runtime logs, prompts or application code. Before writing, the
target must be absent or empty. On Linux, the default target `/srv/editorial`
must already be a mount point; this prevents silently writing to the guest root
filesystem. The helper validates the rendered tree with the exact 0.15.28
`Settings.load` and schema validators before publishing it into the target.

Run on Windows using the preserved exact-version environment:

```powershell
data/platform-e0/venv-0.15.28/Scripts/python.exe `
  multifunctional-platform/deployment/e3/prepare_instance_root.py `
  --instance-id e3-synthetic
```

This writes only to the ignored `data/platform-e3/instance-roots/e3-synthetic/`
directory (creating its ignored parent if needed). On the guest, run the helper from a checkout containing the pinned
archive and E8 helper, with the exact 0.15.28 runtime active:

```sh
python multifunctional-platform/deployment/e3/prepare_instance_root.py \
  --instance-id e3-synthetic
```

The command writes `/srv/editorial` only after validating the completed staged
tree. It prints one redacted `e3-instance-root/v1` JSON receipt with the
instance ID, pin, file counts and safe empty-source/target counts. It does not
start Docker, initialize PostgreSQL, enable collection, or publish anything.

Offline contract check (exact 0.15.28 environment):

```powershell
data/platform-e0/venv-0.15.28/Scripts/python.exe -m pytest -q `
  multifunctional-platform/deployment/e3/test_prepare_instance_root.py
```

## Browser fixture on VM113

### Fresh pinned Postiz UI build

`deployment/postiz-max/Dockerfile.production` now targets the digest-pinned
Postiz 2.26.0 amd64 image (`sha256:2ddef321…`) and rebuilds the native backend,
orchestrator and frontend. The source manifest pins upstream commit
`132859f32d854830ce44b509da87409c3ec10a77`; `--source-root` requires that exact
Git `HEAD` and verifies 12 upstream source files, including the dashboard method
allowlist route, before a build is allowed. GitHub marks the release commit as
verified; this host's local Git keyring could not independently verify it. The
current local checkout is kept under ignored `data/postiz-v2.26.0-source/`.

```sh
node deployment/postiz-max/build-production-image.cjs --check \
  --source-root data/postiz-v2.26.0-source
node deployment/postiz-max/build-production-image.cjs --build \
  --test-only-upstream-candidate \
  --source-root data/postiz-v2.26.0-source \
  --origin http://127.0.0.1:14007 \
  --tag max-postiz-linux:0.15.28-postiz2.26.0-e3-test-only
```

The 2.25.1 VM113 UI acceptance is historical and does not transfer to this new
candidate. Postiz 2.25.1 had three critical findings; v2.26.0 is the current
upstream release and includes the preceding fixes plus two additional access
control fixes for billing routes and cross-organization post saves. The official
amd64 image digest and source commit are pinned. The v2.26.0 release also changes
Prisma indexes and adds a workflow; inspect those changes against our no-implicit-
migration startup before runtime acceptance.

The schema diff adds `User.timezoneName` as well as five indexes. The upstream
release diff contains no checked-in database migration for these additions, and
this image only runs `prisma generate`; startup deliberately does not apply a
schema change. Therefore the candidate is not accepted against an existing
database until the additive migration is reviewed and exercised on a disposable
copy. The proposed SQL is in `deployment/postiz-max/migrations/2.26.0/`; its DDL
was compared against Prisma 6.5.0 `migrate diff` output and matches the nullable
column and all five index definitions. It was then applied to synthetic tables
in an ephemeral PGlite 0.6.1 PostgreSQL-WASM engine (server version 19.0): apply,
verification, repeat application, row preservation, wrong index shape, and wrong
timezone-column cases all behaved as expected. This is not native PostgreSQL/
VM113 acceptance. Run `verify_timezone_and_indexes.sql` after applying it. It checks the canonical
`USING btree (columns)` clause, valid/ready status, and key/total column counts,
rejecting nondefault opclasses/collations/order and `INCLUDE`; `IF NOT EXISTS`
alone does not prove that an existing index with the same name has the right definition.
If a concurrent index build fails, inspect the catalog and resolve any invalid
index before rerunning. Do not use an unreviewed `prisma db push` against retained data.
The new `encryptTokensWorkflow` is exported for an operator-started Temporal run;
do not start it as part of this E3 test, because token encryption needs its own
explicit environment and data-recovery review.

The receipt-bound package also contains
`adapter/migrations/2.26.0/run_disposable_migration.py` and its receipt schema.
After verifying `bundle-receipt.json`/`READY`, extracting into a new isolated
directory and passing the bundled builder `--check`, run the migration runner
only against a disposable PostgreSQL database whose name ends in `_test` or
`_fixture`:

```sh
python3 "$package_root/adapter/migrations/2.26.0/run_disposable_migration.py" \
  --receipt-dir "$transfer_dir" \
  --package-root "$package_root" \
  --dsn-file /run/secrets/postiz_e3_disposable_dsn \
  --target-identity-file /run/secrets/postiz_e3_disposable_target_identity \
  --provisioning-receipt-file /run/secrets/postiz_e3_disposable_provisioning_receipt \
  --allow-disposable-target
```

The target identity file follows
`disposable-target-identity.schema.json` and records the exact database name,
server address/port, database OID and SHA-256 link to the separately retained
provisioning/restore receipt. Pass that receipt separately; the runner checks
its exact SHA-256 against the identity file, then compares target name, address,
port and OID with the connected server before any DDL. Both files remain
operator-supplied: the runner does not authenticate the signer or prove restore
isolation. Its result explicitly records `operator_attested_only=true` and
`disposable_target_cryptographically_verified=false`. A missing or mismatched
receipt or identity blocks the migration.

The runner verifies the transfer receipt and archive SHA, extracted manifest,
adapter file pins, source commit/image, migration SQL and verifier hashes before
connecting. It requires PostgreSQL 14+, `public` schema, the target tables and
base columns, nonconflicting `timezoneName`, and any pre-existing indexes to
match the exact pinned definition. SQL is hashed and executed from the same open
file bytes to avoid a path replacement between verification and execution. It
uses autocommit so `CREATE INDEX
CONCURRENTLY` is never wrapped in a transaction, then runs the catalog verifier
and emits a redacted JSON receipt conforming to
`disposable-migration-receipt.schema.json`. The database suffix and explicit
flag are additional safety gates, not proof the host is disposable; review the
clone, restore receipt and DSN source before invocation. A partial index failure is not auto-retried:
inspect PostgreSQL catalog state before another run. The receipt always says
`production_eligible=false`; native PostgreSQL/backup/restore/browser acceptance
remains required.

The build command is **not runtime acceptance**: no v2.26.0 image has been built
or started in this checkout. The CLI only permits an explicit test-candidate
build with a required exact `--source-root`, literal loopback origin and a
`-test-only` tag; it still returns
`production_eligible=false`. This is a builder gate, not a runtime guard against
manual retagging or direct Compose references. Keep the image out of production;
release eligibility requires a reviewed immutable image manifest and full E3
reacceptance.

#### Transfer package for the post-soak VM113 check

To avoid hand-picking files after D12 completes, create a receipt-bound package
from the clean, pinned upstream checkout. The helper clones the exact tag into a
fresh temporary directory, copies only the adapter files named by the Dockerfile
and required support list from the current Git `HEAD`, and writes outputs only
under ignored `data/check-runs/`:

```powershell
.\.venv\Scripts\python.exe multifunctional-platform/deployment/e3/package_postiz_candidate.py `
  --source-root data/postiz-v2.26.0-source `
  --output data/check-runs/postiz-e3-v2.26.0-vm113
```

Transfer the resulting `.tar.xz`, `bundle-receipt.json`, and `READY` together.
The receipt pins the archive SHA-256 and byte count; `READY` contains the SHA-256
of the receipt. Recompute and compare both digests on VM113, then extract to a
new isolated directory and run the packaged builder's `--check` against its
source directory. A missing marker, hash mismatch, or existing output directory
means stop and inspect; do not overwrite or repair the package in place. The
bundle is only build input: it says `runtime_eligible=false`, contains no private
runtime files, and neither builds nor starts Docker. Keep `data/check-runs/`
non-writable by untrusted concurrent processes during packaging; path-based
filesystem operations cannot protect against an actor able to replace the
reserved directory while the package is being written.

The helper passed four offline unit tests, `py_compile`/Ruff, archive traversal and digest checks,
the pinned Postiz builder `--check` (12 upstream, 2 editor source and 7 adapter
source pins), refusal of a pre-existing destination without changing its
sentinel, and rejection of a junction-backed output root. These checks did not
build an image or establish VM113/native PostgreSQL/browser acceptance. Do not
run the VM build until the D12 window ends.

The actual candidate bundle was staged under ignored
`data/check-runs/postiz-e3-v2.26.0-vm113/` from project HEAD `5acc572` and the
verified v2.26.0 source commit. Archive SHA-256 is
`e1a641cba1d3e5b736c24657a117ba8f40c216ee3c13264e1b56088bd2993c83` (25,127,504
bytes); `READY` binds receipt SHA-256
`5b94f58b72cdf160c2f627e87f5076ae8151e9c6ed2d188da26531360aefd28a`. All 26
adapter file hashes were checked against archive contents. The extracted bundled
builder reported 12 upstream, 2 editor and 7 adapter source pins verified, with
`image_built=false`, `runtime_verified=false`, and `production_eligible=false`.
The packaging unit suite passed 4/4 and the builder contract suite passed 26/26.
No Docker command, VM transfer or runtime was run; transfer and build remain after
the current D12 soak.

The current Postiz 2.26.0 candidate suites passed **148/148**:
`test-production-build.cjs`, `test-production-startup.cjs`, and
`test-editorial-contract.cjs`. A broader root-level glob was not accepted as E3
evidence because it also selected retired CAS/provider/schedule image fixtures
bound to old local image generations; their build simulations and setup assumptions
are outside the current bundle. No old image was built or started. The scoped tests
did not build a Docker image or establish browser/runtime acceptance.

#### Current receipt-bound package — 29 November 2026

The latest package was rebuilt from project HEAD `b87ccb74231dbd9edaab2a17bcc1632ac65373d7`
under ignored `data/check-runs/postiz-e3-v2.26.0-vm113-b87ccb7/`. Its archive is
`postiz-e3-2.26.0-132859f32d85.tar.xz`, 25,133,212 bytes, SHA-256
`cbff6e629a6085dc3713887073dcb4f0a82b6b73ab38fa9304ccc3e2b38db5a8`; READY binds
receipt SHA-256 `a8a1855f5d0c5172d362f346854e95020fb9e0bf0130940e2029b22b92cb78ad`.
Independent read-back verified archive size/hash, receipt/READY binding and all
29 adapter files. Safe extraction to a fresh ignored directory followed by the
bundled builder `--check` confirmed 12 upstream, 2 editor and 7 adapter pins. The
check reports `image_built=false`, `runtime_verified=false` and
`production_eligible=false`. No Docker build or VM transfer occurred; the package
is not runtime acceptance and must be transferred only after the D12 window.

The E3 Postiz image runs the upstream nginx service on port 5000. The browser
probe opens its compiled loopback origin on port 14007 inside the fixture
network namespace. Render the additional loopback listener from the exact
image and mount the result using `compose.browser-fixture.yaml`. Each instance
gets its own configuration file. For example, from the instance directory:

```sh
sh "$project/multifunctional-platform/deployment/e3/render_loopback_nginx.sh" "$POSTIZ_IMAGE_ID" > loopback.conf
export E3_FIXTURE_NGINX_CONFIG="$PWD/loopback.conf"
docker compose -f compose.json -f "$project/multifunctional-platform/deployment/e3/compose.browser-fixture.yaml" config --quiet
```

Here `project` is the repository root and `POSTIZ_IMAGE_ID` is the complete
immutable image ID from the build receipt. Supply the same Compose files and
project name on subsequent starts. Both ports then terminate at the same nginx
server. The loopback listener is available again when the Postiz container
restarts.

The acceptance probe signs in through Postiz's `/auth/login` page using the
browser's same-origin fetch. Its route guard permits exactly one POST to
`/api/auth/login`, and only when method, origin, JSON body, `.invalid` owner,
`provider=LOCAL`, and empty `providerToken` match; query strings and fragments are
rejected for login and profile creation. A separate Playwright WebSocket route
blocks every WebSocket before page creation because HTTP route interception does
not cover WebSocket handshakes. An attempted WebSocket is recorded with only
scheme and host, then fails acceptance; URL path, query and userinfo are never
retained. The login timeout result distinguishes page/form timeout, an
unobserved or rejected login request, and an observed request with no response.
The probe never reads or logs cookie values. A timeout remains a failed
acceptance; the harness does not retry login or infer success from a later API
request.

## Persistent uploads for the disposable E3 stacks

`compose.uploads-fixture.yaml` replaces the default `/uploads` tmpfs with a
named Docker volume for E3 UI acceptance only. Supply an explicit volume name
and matching instance label per Compose project; the volume overlay disables
copy-up so the empty image directory cannot populate it implicitly. Before
recreation, verify the existing tmpfs is empty or stop and preserve its files
explicitly. Never point two projects at one volume name. This fixture does not
change the separate E1 disposable stack.

For one E3 project, with the main `compose.json` in its profile directory:

```sh
export E3_UPLOAD_VOLUME=e3ui-news-postiz-uploads
export E3_UPLOAD_INSTANCE=e3-news
docker compose -p e3ui-news -f compose.json \
  -f "$project/multifunctional-platform/deployment/e3/compose.uploads-fixture.yaml" \
  config --quiet
docker compose -p e3ui-news -f compose.json \
  -f "$project/multifunctional-platform/deployment/e3/compose.uploads-fixture.yaml" \
  up -d --no-deps --force-recreate postiz
```

Apply one project at a time. The A04 checker now requires the `/uploads` mount
to be that project's writable named volume with the matching instance label,
and checks mount-source separation across profiles. Synthetic persistence and
cross-profile absence must be checked before accepting the change.

On VM113 the overlay was composed and applied separately to each of the four
paused test-only UI projects. Prior to recreation, each `/uploads` tmpfs was
empty and the target named volume was absent. The test wrote one synthetic
marker per profile, recreated each Postiz service, checked the marker SHA after
recreation, and verified that the other three profiles could not see that
marker. The read-only registry snapshot and all non-Postiz container IDs were
unchanged. See the [VM113 acceptance receipt](VM113_ACCEPTANCE.md#persistent-e3-uploads).

The separate native HTTP upload and full volume backup/restore checkpoint is
documented in [E8 uploads acceptance](../e8/UPLOADS_ACCEPTANCE.md). The E3
Compose overlay uses `restart: "no"` so Postiz stays stopped after a host reboot
until its paused profile state has been read back and checked.


### Persistent Temporal search index

For a new UI project include `compose.search-storage.yaml` when creating the
stack. It gives Elasticsearch a data volume and a separate filesystem snapshot
repository. Docker Compose scopes both names to the project. The one-shot init
container only changes ownership of the two mount roots. On VM113 the four E3
Compose configurations resolved to eight distinct volumes.

The initial VM113 fixture used tmpfs for the index. Recreating or stopping that
node can discard its visibility data. Applying the new overlay to an existing
project provisions new volumes. First preserve or migrate the existing index and
verify a restore on another node. The ordinary rollout must not overwrite a
nonempty index. Configure the repository via Elasticsearch's native API; a copy
of its live data directory is not a supported backup.

See the [Elasticsearch filesystem repository documentation](https://www.elastic.co/docs/deploy-manage/tools/snapshot-and-restore/shared-file-system-repository).

Run `python3 check_temporal_visibility.py` on VM113 after a stack restart or storage migration.
It checks each profile through Temporal's workflow list API, checks the index through Elasticsearch
and verifies the two project-scoped Docker mounts. A nonzero exit code or a missing profile
means the storage and visibility check is incomplete. The report contains only the profile and
four booleans. An empty, readable workflow list passes the API check.


### Local PostgreSQL acceptance of the disposable migration runner — 29 November 2026

A fresh receipt-bound bundle for project HEAD
`a20e33c99f4886680022a17093865de87d59f559` and pinned Postiz source commit
`132859f32d854830ce44b509da87409c3ec10a77` is staged under ignored
`data/check-runs/postiz-e3-v2.26.0-vm113-migration-runner-a20e33c/`. Its archive
is 25,132,796 bytes with SHA-256
`e72416962d48ab3893c8f5ca0a405ffbbaad84c1bf2f681b27b9adfd8598420d`; `READY`
matches receipt SHA-256
`4df76e0905c229c304caf0c1638a32ece271e4640f732c3c516b1ad4fd16c6e3`. It contains
29 pinned adapter files and states `runtime_eligible=false` and
`private_runtime_files_included=false`.

The packaged runner was exercised on a newly initialized local PostgreSQL 17.6
cluster bound only to `127.0.0.1:55472`, with minimal synthetic Postiz tables and
one marker row. An earlier first-apply run verified the nullable `timezoneName`
column and all five valid/ready indexes with zero pre-existing indexes. The fresh
`a20e33c` package then completed two consecutive exact re-runs, each reporting
five matching pre-existing indexes and five verified indexes; the synthetic row
remained present. The disposable cluster was stopped afterward and its ignored
report/logs were retained. This exercises Psycopg 3 against native PostgreSQL,
but uses a minimal synthetic schema rather than a restored production copy. No
Docker image or VM113/browser runtime was started; production eligibility remains
false.


#### Current operator-attested receipt contract — 29 November 2026

The latest committed bundle is project HEAD
`fbeb6430a51b857a5827e797c20e6504a186089f`, staged at
`data/check-runs/postiz-e3-v2.26.0-vm113-migration-runner-fbeb643/`. Archive
SHA-256 is `01e8dd2ca0459c580da33f4ee7f31452c2de4ae354ba5badfab345ff7fe3d5a4`;
READY/receipt SHA-256 is
`1494bbf825c4f23dc79de34d808c41647e211eacb2b15ac08ae55854a6b467da`.
The packaged runner requires both target identity and provisioning-receipt files,
checks that receipt bytes match the identity SHA, and matches database name,
address, port and OID against the live connection. Against the retained synthetic
PostgreSQL 17.6 fixture, two packaged re-runs passed with five exact indexes; the
marker row remained. Both receipts state `operator_attested_only=true`,
`disposable_target_cryptographically_verified=false` and
`production_eligible=false`. The receipt signer is not authenticated by this
runner. No Docker/VM113 runtime acceptance was performed.

#### Current-worktree Postiz 2.26.0 bundle — 29 November 2026

The current D12 verification worktree staged a fresh bundle from project HEAD
`cf203f301f311f0756d0955ef15a69edd4b33b8e` at
`data/check-runs/postiz-e3-v2.26.0-vm113-cf203f3/`. It uses the pinned Postiz
source commit `132859f32d854830ce44b509da87409c3ec10a77` and amd64 image digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The archive is 25,134,408 bytes with SHA-256
`92afcafb8e87954be75d55de6398adcd7bbda06f9168982cb464cb1d47d7ae47`; READY
binds receipt SHA-256
`ac97f95c88204bdb062a565f7e44cfafef4024813ed572634702d5326433ee63`.
Independent read-back verified the receipt, marker, archive, manifest and all 29
adapter hashes. The extracted packaged builder `--check` verified 12 upstream,
2 editor and 7 adapter pins. The bundle explicitly has
`runtime_eligible=false` and `private_runtime_files_included=false`. It is the
build input for post-soak VM113 work only; image build, transfer, native migration,
browser/runtime acceptance and production eligibility remain open.


#### Current Postiz 2.26.0 candidate regression — 29 November 2026

The three scoped candidate suites passed **148/148** on the current branch:
`test-production-build.cjs`, `test-production-startup.cjs`, and
`test-editorial-contract.cjs`. The UI contract suite used the pinned source
`typescript@5.5.4`, `react@19.2.4`, `react-dom@19.2.4`, and
`@types/react@19.1.8` through `EDITORIAL_TOOLING`. This run exercises local source
contracts only; it does not build or start Docker, run PostgreSQL, or establish
VM113 browser/runtime acceptance.

#### Current-checkout E3 candidate regression read-back — 29 November 2026

A fresh exact-file rerun on tracked project commit `43ae787` with the documented
tooling versions and `@types/node@18.16.9` produced **146/146** tests: production
build 26, startup 11, UI/API contract 109. The earlier 148 count is retained above
as historical evidence but was not reproduced on this checkout; use the explicit
per-file result here for current local status until that difference is reconciled.
No Docker, database, VM or network service was used. This remains source-contract
evidence and does not change the open E3 runtime gates.

#### Post-E2-runner Postiz VM113 bundle — 29 November 2026

After commit `27d0da3249faed6eb60e97c93bfb65be9e4b1b26`, a fresh tracked-source
bundle was staged under ignored
`data/check-runs/postiz-e3-v2.26.0-vm113-27d0da3/`. It pins Postiz source
`132859f32d854830ce44b509da87409c3ec10a77` and amd64 image digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The archive is 25,134,360 bytes with SHA-256
`23ba567ba8d2dc56abaa15cdad0117296e90aec89e9d0e3c6760a73c14aacf9a`; READY
binds receipt SHA-256
`e1b96e0cc31eaed2a29d2767bc05c3d3ce80e70f23373f6c4252faa820724883`.
Independent archive/receipt read-back verified the manifest and all 29 adapter
hashes. The packaged builder `--check` verified 12 upstream, 2 editor and 7
adapter pins. `image_built=false`, `runtime_verified=false`,
`runtime_eligible=false`; this refreshes post-soak build input only. No Docker
image/container, VM, database service or external destination was used. D12
remains active, so VM113 transfer/build/runtime acceptance is pending.

#### Full-schema synthetic migration rehearsal — 29 November 2026

The 0.15.28 packaged 2.26.0 migration runner was additionally exercised against a
full Postiz Prisma-schema fixture on local PostgreSQL 17.6. Only the six pinned
forward changes were removed from a copy of the exact 2.26.0 schema to form the
synthetic baseline; Prisma 6.5.0 created 88 tables. A synthetic marker row was
dumped and restored to a new empty disposable database before applying the
receipt-bound migration. First apply and idempotent repeat passed, preserving the
row and validating nullable TEXT plus all five exact indexes. The receipts passed
their schema. Wrong OID, bundle READY digest and index-shape negative controls
were rejected; the bad index was preserved for inspection. The DSN parser's
rejection of Prisma's `?schema=public` occurred before DB connection and caused no
change; the corrected libpq DSN passed. Evidence is retained in ignored
`data/check-runs/e3-postiz2260-fullschema-27d0da3/fullschema-acceptance.json`.
This synthetic source-derived dump/restore is not production backup proof. The
isolated local cluster is stopped; Docker image, VM113 runtime/browser and
production eligibility remain open.

#### NEWS lease revision E3 bundle snapshot — 29 November 2026

After project commit `e69f97871bd549182592830cf40851fb56893ec9`, a fresh
receipt-bound package is staged under ignored
`data/check-runs/postiz-e3-v2.26.0-vm113-e69f978/`. It pins Postiz source
`132859f32d854830ce44b509da87409c3ec10a77` and amd64 image digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The archive is 25,133,764 bytes with SHA-256
`76b210b11f0b7faba8a97876e8b0c485e8820e2b3a0165cf46f561fa87358416`; READY
binds receipt SHA-256
`07b3f653542bd7e818b5cbdbca176afa1a72c4ba705bcb220c7d09cbb59c81c9`.
Independent read-back checked archive/receipt/READY, safe members, embedded
manifest and all 29 adapter hashes. Extracted packaged builder `--check`
verified 12 upstream, 2 editor and 7 adapter pins. `image_built=false`,
`runtime_verified=false`, and `runtime_eligible=false`. This package was not
transferred to VM113; no Docker image/container, DB service or destination was
started.
#### Postiz 2.26.0 direct-start candidate — 29 November 2026

The local production adapter now pins one PM2 config that runs the exact upstream
backend, orchestrator and frontend entrypoints directly, preserving `.env` load,
restart supervision and nginx. The source guard checks all three package `start`
scripts from the pinned 2.26.0 checkout and rejects changed process config or shell
bytes. Signal shutdown is bounded. Candidate tests: 146 passed; packaged builder
`--check` verified 12 upstream, 2 editor and 7 adapter pins. No image/container,
database service or VM was started. This does not establish memory savings, boot,
health, browser acceptance or VM113 runtime; those remain post-D12 checks.
The Windows host has no native shell parser available; shell syntax is covered only
by source assertions until the isolated Linux VM run.

#### Receipt-bound build input refreshed from `1ad1c75` — 30 November 2026

The latest ignored transfer package is
`data/check-runs/postiz-e3-v2.26.0-vm113-1ad1c75/`, generated from project HEAD
`1ad1c75cf784fb1ca51ecdf788d073ded452ea09` and the pinned Postiz source commit
`132859f32d854830ce44b509da87409c3ec10a77`. The archive is 25,134,128 bytes,
SHA-256 `b44d4926ad1dde25433f2aa7f613315f079c18af27ad842b7811ae6ca5a3ab2c`;
READY binds receipt SHA-256
`81d35f37265c10eeda02ef2d3beca63614796d1f09468ea246f0f895e1674f02`.

Independent read-back verified receipt/READY binding, archive bytes/hash, 1,427
safe members, and all 30 adapter pins. The extracted builder `--check` verified 12
upstream, 2 editor and 7 adapter source pins. Packaging tests passed 4/4 and the
three scoped Postiz candidate suites passed 146/146. The candidate reports
`image_built=false`, `runtime_verified=false`, and `runtime_eligible=false`.
The D12 72-hour soak process is still active: do not transfer this package or run
Docker/VM113 acceptance until that window has ended and its final receipt is
verified. This is build-input preparation only; no image/container, VM, database,
or external destination was used.
#### Direct-start Postiz 2.26.0 receipt — 29 November 2026

Packaged project commit `b28c6efd5e8d5138db01e0e1779441cceb5bb88f` with pinned
upstream commit `132859f32d854830ce44b509da87409c3ec10a77` and amd64 image digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The ignored archive at
`data/check-runs/postiz-e3-v2.26.0-vm113-direct-b28c6ef/` is 25,135,224 bytes,
SHA-256 `8bbefe13b0a0be3c820399d54e6f17294f9a50cab8393457339816b116a5c30e`;
READY binds receipt SHA-256
`83565f3ccaabc81bae5a8bd2ce2a272b8355c3f3f84638d9316f6420b1095b99`.
Independent read-back verified receipt, manifest, safe member paths, all 30
adapter hashes and the packaged builder (`12` upstream, `2` editor, `7` adapter;
`startup_source_checked=true`). Image/runtime/VM acceptance remain false and
pending after D12.

#### Refreshed direct-start package — 29 November 2026

A new ignored transfer package was generated from tracked project commit
`c1e62468ca7e29b5b66b29329c610b015501d120`, with the same pinned Postiz 2.26.0
source commit and amd64 image digest. The archive is 25,133,356 bytes with SHA-256
`aa60380c61232eb1b9c67f591f068fc6ad22ea0330d9a4033f76d62aa0317757`; READY binds
receipt SHA-256 `e468981aee5891fe9f4ece11480a6c0fd598ec79d6d5bea251ad88d50c713ede`.
Independent read-back verified receipt/archive/READY, 1,427 safe archive members
and all 30 adapter hashes. The extracted builder `--check` verified 12 upstream,
2 editor and 7 adapter pins, while returning `image_built=false`,
`runtime_verified=false`, and `production_eligible=false`. This is local build input
only; it was not transferred or executed. Refresh from the final tracked source
again before post-D12 VM113 execution.

#### Current-branch Postiz 2.26.0 source regression — 30 November 2026

On the current tracked branch after the E2 candidate hardening commit, the three
scoped Node suites passed **146/146** on Node.js v26.7.0: production build,
startup and editorial UI/API contracts. No Docker daemon, database, VM or network
service was used. The Postiz build input should still be refreshed from the final
tracked source before VM113 transfer; image build, health, browser read-back and
runtime acceptance remain open.

#### Verified build input from 3e73eac — 1 December 2026

The ignored directory `data/check-runs/postiz-e3-v2.26.0-vm113-3e73eac/`
contains the Postiz 2.26.0 build input from tracked project commit
`3e73eac7076cc95acc0c925c729090506a2467f2`. The archive contains 1,427 members
and is 25,139,452 bytes. Its SHA-256 is
`7bcef3c7cef35f2a78fa398e971b8fa41e07a5b2a5855b8fd3ef9b0c18a5ec8d`.
`READY` binds receipt SHA-256
`84ee3178c4b298d08c5e73a3459574fc88b1d01a3c92e34116f224f14e6d0e7d`.
Read-back matched all 30 adapter files to exact Git bytes and checked the
receipt, manifest and archive paths. The extracted builder `--check` passed
12 upstream, 2 editor and 7 adapter pins. The three Node suites passed 146/146.
Rebuild from the intended tracked commit if it advances before transfer.
Image build, migration and browser read-back on the isolated VM remain pending.

The packager now resolves the project commit once and reads the Dockerfile and
every adapter file by that commit. The same commit is recorded in the manifest
and receipt. A local Git regression changes `HEAD` after the first read and
checks the exact archived bytes and manifest.

The rebuilt package is in
`data/check-runs/postiz-e3-v2.26.0-vm113-pinned-3e73eac/`. Its archive
SHA-256 is `1ce0d8e2011b1e38b748e607ae018e48169f26abb220d9df2ee92405d33666bf`.
`READY` binds receipt SHA-256
`7a3c0f3c49b08c4a1bd262545b91ae16bbee75722ba41abaec6c35217ba4aea0`.
All 1,427 members and 30 adapter hashes were checked against the package
receipt and the previous manifest. The extracted builder passed `--check`.

#### Build rehearsal on VM100 — 1 December 2026

The pinned package was transferred to the isolated Inspur VM100 directory
`/home/codex/qa/20261201/vm100/e3-postiz-OyhQLL/`. VM100 independently checked
the archive, receipt, READY, all 30 adapter digests and the extracted builder.
Buildx 0.30.1 was verified against the Ubuntu package index and extracted into
the run's private Docker config. The test job uses a local Docker socket,
the pinned Postiz base digest, a loopback origin and the tag
`max-postiz-linux:0.15.28-postiz2.26.0-e3-vm100-oyhqll-test-only`.
The base image is fetched before the builder runs with `--network none`.
See `base-pull.log`, `build.log` and `build.exit` in the run directory.
The successful source check alone does not verify the image or runtime.

The same package's migration runner passed separately on VM100 against
PostgreSQL 17.11, with the verified full-schema synthetic dump restored into
a fresh database. The fixture had 88 public tables and one marker row.
The first application verified the nullable timezone column and five indexes.
The repeat found all five indexes already present. The marker was preserved.
The temporary database container was removed. Redacted receipts are retained
in ignored `data/check-runs/e3-vm100-migration-lWEZtx/` and identify the
operator-attested fixture. Browser verification still requires a built image.

The VM100 browser rehearsal dependencies are staged in
`e3-postiz-OyhQLL/runtime-fixture-uUGAFS/`. The internal Docker network has
no published ports. PostgreSQL contains the restored synthetic baseline with
the pinned migration and the intact marker. Redis answered PING,
Elasticsearch became ready, and Temporal passed namespace and visibility reads.
These are test services for the next Postiz boot. The Postiz image has yet to
be verified against them.

The original full build exported image
`sha256:ffc30987cea45c28513c9000a20d5d41195655f99aec9bf4667dd212a3fec44a`.
Its first boot returned HTTP 502. Image inspection showed PM2 treated
`production-processes.cjs` as one script, and the frontend had no local
`.bin/next`. The repaired configuration uses the recognized `.config.cjs`
suffix and the actual Next CLI in `/app/node_modules/next/dist/bin/next`.

A startup-only test layer
`sha256:28982a76bdc29c6511204cd8900381eea7e3147fb641b8b695d26a57bec12af5`
was built without networking. Its parent layer prefix matched the original
image. On VM100, backend, orchestrator and frontend were online, the login
page returned 200, and the editorial endpoint rejected an anonymous request
with 401. Chrome also obtained 200 for a synthetic owner login and read
the expected identity through `/api/user/self`. No profile data was verified.
Build and transfer a fresh full candidate from the final source before
releasing it to the four-profile browser exercise.

The corrected full candidate was rebuilt on VM100 from the receipt-bound
package at `a0d19d2c5e048fd5ebc763c724904184ef1768f4` from
`codex/multifunctional-platform-e3-receipt`.
The VM100 build dir is `/home/codex/qa/20261201/vm100/e3-postiz-a0d19d2-lu0KIB/`.
The archive SHA-256 is `4938e6c7abe44591fb0fe459e87330ace69a34697287c76c5950d6aec101bace`.
READY pins receipt SHA-256 `74ec72cec23a2b93525177607777ad76ec5ea0f25a05c4287396022f5b3f76f3`.
The full image ID is
`sha256:7d3c7ad67d9399845b8956621c0c5f56be777b8a6d82136cd83be0bc476f7082`.
The isolated runtime confirmed all three PM2 processes, anonymous 401,
login page 200, synthetic login 200 and a read of the exact synthetic owner.
The full image login probe was HTTP; Chrome was exercised on the startup-layer
candidate above. Profile BFF read-back and VM113 acceptance remain pending.

#### One profile through BFF on VM100 — 1 December 2026

The full Postiz image with synthetic owner auth was connected to the existing
platform API role built from the pinned 0.15.28 wheel and locked Python
dependencies. This is a separate VM100 test image. Its profile database and
control database are separate from Postiz. The control login is scoped to
`e3-vm100-news`. Chrome logged in with the native form, created one paused
NEWS profile and read back the same revision after page reload. A cross-profile
read was denied. An independent PostgreSQL read matched the revision, found one
command and confirmed zero sources, targets, bindings and poll leases.

The login probe matches the exact email, password and submit fields in the
upstream form. The literal Google Fonts stylesheet is intercepted and blocked.
The receipt reports zero external actions. Local receipt
`data/check-runs/e3-vm100-browser-news-acceptance.json` has SHA-256
`57a816033ad9b17262fda3d91474cfd764451da5e28199454acc6a83b6fc8e41`.
This records the initial single-profile rehearsal.

#### Four isolated profile stacks on VM100 — 1 December 2026

The four profile API and Postiz Compose stacks used the same pinned test
images. Each Postiz database was restored from the verified synthetic dump and
passed the 2.26.0 migration verifier before application startup. Each profile
API returned HTTP 200 on health and reported installed package version
`0.15.28`. The control registry used a separate PostgreSQL login for each API.
The isolation check covered 28 services, 13 private networks and four distinct
upload volumes. It found no cross-profile mount overlap or published ports.

Chrome created one paused/manual profile per native owner and verified the
exact revision after page reload in NEWS, recipes, finance and trend-media.
Once all four records existed, independent authenticated BFF reads returned
HTTP 200 for each owner's record and HTTP 404 for each of the 12 foreign
records. The same owners attempted 12 cross-profile writes using the exact
current revisions and unchanged paused configurations. All returned HTTP 404.
The control registry independently matched all four revisions and
showed four commands, zero sources, targets, bindings, activation events and
poll leases. The registry audit was byte-identical before and after the
attempted writes. The browser guards reported zero external actions.

The archive `data/check-runs/e3-vm100-four-profiles-c9DCQQ/acceptance-final.tar.gz`
contains four browser receipts, both HTTP matrices and the isolation and
registry results. Its SHA-256 matched on VM100 and locally:
`1a8cad11f2c65855e008c40cbfcd0d1ad17999127986155f8fd1ce268d070f68`.
Acceptance of this image on VM113 follows the active D12 window.

#### Portable image archive for VM113 — 1 December 2026

The VM100 four-profile rehearsal's Postiz, profile API, Temporal,
PostgreSQL, Redis and Elasticsearch images were exported by immutable
ID. The local archive `e3-images.tar.gz` is 3,102,973,143 bytes and its
SHA-256 matches the export on VM100:
`8e805475e9d55def62b6482f2542575aea620de53f2414dc5ca5168dc856f89d`.
`images.identity.json` records six image IDs and ordered root filesystem
diff IDs. Offline validation checked the six OCI descriptor IDs, their
Linux amd64 manifests, the expected layer order and the hashes of all
123 content blobs. The archive contains only images. The fixture
databases, runtime secrets and volumes are separate.

After D12, confirm space on the actual Docker and transfer volumes before
import. Compare both SHA-256 values with `sha256sums.txt`. After import,
inspect each approved ID and compare its architecture and ordered layer
digests with `images.identity.json`. Use the IDs for a fresh synthetic
deployment and generate distinct profile credentials at provisioning.
This is transfer evidence. Docker import and browser acceptance on VM113
remain pending.

The same archive passed a Docker import on isolated VM102. All six
immutable image IDs, architectures and ordered layer digests matched the
VM100 inventory. A read-only profile API container with networking disabled
reported package and module version `0.15.28`. The stage's
`vm102-import-receipt.json` has SHA-256
`16b0c01e6a07eb1d611af62f6910c7c95798544be90a3707cebae649a9baa875`.
The receipt covers image import and package identity. The VM113 run still
requires fresh profile state and a four-profile browser exercise.

The four VM100 Postiz databases had the same schema with ownership and ACL
statements omitted. A schema-only archive, `postiz-2260-schema.dump`, carries
no users, posts or persistent rows. Its SHA-256 is
`1bc7c2caf0bd811991561a95254df3752f00e2ce77cb4ce2c753fe30f58e2291`.
VM102 restored it into an empty PostgreSQL 17.11 container from the same
image set. It matched the source schema hash, verified the timezone column
and five 2.26.0 indexes, and confirmed all 88 public tables were empty.
The SHA-256 of `vm102-postiz-schema-restore.json` is
`38771372916176a843541286d9f19daba4423aa86c30f1a75376fc42d7da30a4`.

A second disposable VM102 stack used that same schema. Redis,
Elasticsearch and Temporal became ready on a private internal network.
Postiz returned HTTP 200 for a new synthetic owner registration, login and
authenticated identity. PostgreSQL then had one owner and zero posts. All
temporary containers and the network were removed. The fresh-data rehearsal
covers Postiz startup and native auth. BFF and the four-profile browser
exercise remain in the VM113 acceptance.

### Локальная регрессия E3, 6 декабря 2026
- На рабочем дереве 0.15.28 прошли 75 тестов E3 с одноразовой PostgreSQL
  16.15, без пропусков. Проверены полномочия владельца API, CAS ревизий,
  владение целями, изоляция профилей, проверки браузерного чтения и
  восстановления поиска. Временный кластер остановлен.
- JUnit data/check-runs/e3-profile-postiz-postgres-20261206.xml подтверждает
  75/75. Обёртка Windows завершилась ошибкой кодировки при выводе
  предупреждения Starlette после сохранения отчёта. Исправлен вывод
  повторно используемой локальной команды. Это регрессия контрактов и
  фикстур, без нового запуска боевого Postiz или отправок.

### Postiz 2.26.0 на VM113, 6 декабря 2026

Шесть образов из архива E3 импортированы без тегов. Для Docker overlay2 их
идентификаторы конфигурации сопоставлены с закреплёнными OCI-дескрипторами.
Совпали архитектура, ОС и порядок слоёв всех шести образов. Действующие
теги сохранены. Квитанция в `data/check-runs/e3-vm113-import-verified-20261206.json`.
Локальный config ID Postiz на VM113 начинается с `c564ad59`, OCI-дескриптор
того же образа в архиве — с `7d3c7ad6`. Метка
`org.opencontainers.image.version` в импортированном образе равна `2.26.0`.

На одноразовой PostgreSQL восстановлена схема Postiz 2.26.0. Хеш схемы совпал,
все 88 таблиц остались пустыми. Затем в отдельной внутренней сети регистрация,
вход и чтение синтетического владельца вернули HTTP 200. После проверки в базе
была одна учётная запись и ноль публикаций. Сеть и контейнеры теста удалены.
Квитанции в `data/check-runs/e3-vm113-postiz2260-schema-restore.json` и
`data/check-runs/e3-vm113-postiz2260-fresh-owner.json`.

Локально пройдены 136 тестов контрактов BFF и сборки Postiz. На VM113
подтверждены отдельный браузерный образ 0.15.28, собранная страница
`/profiles` и исходный nginx pin для loopback.

В четырёх отдельных одноразовых прогонах Chrome вошёл в Postiz, отправил
ровно один запрос создания через BFF и подтвердил ту же ревизию после
перезагрузки. В каждом реестре остались одна запись и одна команда, профиль
на паузе с ручным согласованием, источников, целей и внешних эффектов ноль.
Контейнеры и сети после каждого прогона удалены.

| Профиль | Начало подтверждённой ревизии |
| --- | --- |
| news | `64a46b2d2a12` |
| recipes | `f02987fb9ffe` |
| finance | `004492bd7f2f` |
| trend-media | `0efacc07b8d6` |

Точные ревизии и хеши квитанций в
`data/check-runs/e3-vm113-four-separate-browser-runs.json`.
В следующем одноразовом прогоне на VM113 все четыре профиля созданы в общем
реестре. Каждый владелец прочитал свой профиль, все 12 чужих чтений через BFF
вернули HTTP 404. В более раннем прогоне того же стенда чужая команда
NEWS → recipes также вернула HTTP 404. Ревизии, конфигурации и число команд
NEWS и recipes совпали до и после запроса. В итоговом реестре четыре записи,
четыре команды и ноль отправок. Подтверждён код завершения 0, временные
контейнеры, сети и файлы тестовых секретов удалены.

Квитанции: `data/check-runs/e3-vm113-live-matrix-readback.json`,
`data/check-runs/e3-vm113-live-matrix-cross-write-receipt.json` и
`data/check-runs/e3-vm113-live-matrix-cleanup.json`. Совместный тест выполнен
через Docker. Для отдельного Compose-пакета на VM113 подтверждена генерация
всех 17 конфигураций, совместный запуск этим пакетом остаётся открытым.

### Совместный прогон Docker Compose на VM113, 6 декабря 2026

На изолированном стенде с агентом 0.15.28 и Postiz 2.26.0 через Compose
запущены четыре профиля и общий реестр PostgreSQL v5. Браузер создал по
одной ревизии для NEWS, рецептов, финансов и тренд-медиа. После перезагрузки
каждая ревизия осталась на паузе, с ручным согласованием, без источников и
адресатов. В финальной конфигурации закрыта регистрация, отключено
унаследованное ослабление cookie и проверены флаги Secure и HttpOnly.

Проверка Docker подтвердила 13 внутренних сетей без опубликованных портов.
В общем реестре четыре профиля, четыре ревизии, четыре команды, ноль
привязок. Четыре собственных чтения вернули HTTP 200, 12 чужих — HTTP 404.
Условная запись NEWS в рецепты с их действительной ревизией получила
HTTP 404 INSTANCE_UNKNOWN. Хеш строк четырёх таблиц до и после совпал.
Реальных отправок не было. Тестовые контейнеры оставлены для сверки
квитанций перед снятием стенда.

Квитанции в data/check-runs: e3-vm113-news-compose-browser-final.txt,
e3-vm113-compose-other-browser.txt, e3-vm113-compose-live-graph.txt,
e3-vm113-compose-read-isolation.txt и e3-vm113-compose-cross-write.txt.

После независимой сверки топологии и хеша реестра остановлены все 29
контейнеров тестового стенда. Данные и квитанции сохранены. Список
запущенных контейнеров вне стенда совпал до и после. VM112 выключена.
Квитанция в data/check-runs/e3-vm113-compose-stand-stop.txt.

### Проверка реестра на отдельной PostgreSQL 16.15, 7 декабря 2026

Тест `test_existing_postiz_auth_cas_history_and_target_ownership` на коде
0.15.28 прошёл на временной PostgreSQL 16.15. В предыдущем локальном прогоне
он пропускался без тестовой DSN. Тест проверил авторизацию владельца,
историю и конфликт устаревшей ревизии, отказ при обращении к чужому
профилю и уникальность владельца адресата. Временная БД удалена.
Этот локальный прогон не проверял Postiz или Docker-сети на VM113.

JUnit `data/check-runs/e3-current-registry-postgres-readback.xml`,
SHA-256 `bdf7d6e2a194f063b5dd872b79e3be8777cbae02282084966567ba0dd67cf070`.
