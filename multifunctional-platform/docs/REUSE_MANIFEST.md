## E8 Docker sampler absolute API deadline — 10 December 2026

The 12-second monotonic deadline now reaches both daemon identity reads inside
the held Docker socket context and every sampler Docker API request. A watchdog
shuts down the HTTP connection at the absolute deadline, so periodic short
reads cannot extend the operation indefinitely. A regression streams a
response in small pieces and checks fail-closed completion near the deadline.
The collector also passes remaining time to each `findmnt` subprocess.
Synchronous capacity and filesystem syscalls are not preemptible, so the
deadline does not guarantee a hard end-to-end process wall time; if those
syscalls block, their result is rejected once they return past the deadline.
Sampler tests: 34 passed; combined sampler and Docker FD probe tests: 69 passed,
one platform-specific skip. No Linux runtime, VM113, Docker daemon, signer,
or provenance integration was checked.

## E8 sampler UTF-8 policy validation — 10 December 2026

Filesystem path and mountpoint policy rejects Unicode surrogate code points
before computing the UTF-8 byte budget. Invalid input receives the stable
policy error before any observation callback. The machine addendum pins source,
regression test and applicable runbooks.

## E8 exact capacity replay status — 10 December 2026

The owner-trust preflight now accepts only the exact v3 replay success status;
an unexpected status containing the expected suffix is rejected before the
result is returned. A synthetic regression asserts rejection and verifies the
replay ledger remains empty. This narrows result validation only; the preflight
still reports non-authorizing evidence and does not establish live provenance.
File hashes are recorded in the machine `implementation_addenda`.

## E8 VM113 sampler public API and resource bounds — 10 December 2026

The public sample collector accepts only `network_names` and
`expected_filesystems`, selecting concrete read-only sources internally.
Synthetic callbacks remain behind the private test seam. Filesystem sampling
runs while the Docker socket is held; network IDs and daemon identity are read
again before releasing it, and runtime drift fails closed.

Input is bounded to 4 networks, 4 filesystem rows, 4 paths per row, 8 total
paths, and 8192 aggregate UTF-8 bytes for path and mountpoint strings. One
12-second monotonic sample deadline, below the 20-second receipt-age cap, is
propagated as remaining time to Docker HTTP reads and each `findmnt` subprocess.
Targeted tests cover rejection before callbacks, shrinking child timeouts and
expiry. This is a code-level bound, not measured Linux performance. These
changes do not establish QGA caller/coordinator/signer/anti-rollback provenance
or production authorization.

## E8 persistent SQLite anchor candidate — 10 December 2026

An isolated candidate backend requires its SQLite path to report a different
filesystem device from the supplied local-database path (except explicit test
mode). It stores head, pending reservation and append-only chain, with full integrity/chain validation,
`BEGIN IMMEDIATE`, `synchronous=EXTRA`, and read-only status. Tests reopen a
temporary database to model a process boundary. It is not installed or wired
to the executor. Separate external filesystem placement, Linux ACLs, fsync
semantics, and OMV restore behavior remain unaccepted.

## E8 synthetic anchor hash-chain hardening — 10 December 2026

Every receipt event is bound to sequence, stable request ID, payload digest,
and prior chain head; the external synthetic anchor commits the resulting chain
head. Reconciliation recomputes the complete local chain and rejects changed
intermediate rows even when the final row is retained. Payload equality alone
is not treated as a duplicate across different request IDs.

## E8 synthetic monotonic anchor protocol — 10 December 2026

New project-authored test helper models reservation, a locally durable receipt,
and monotonic external head finalization. Its only anchor implementation is an
in-memory fake used by focused tests. It has no production/executor wiring and
does not establish an external service or production anti-rollback guarantee.
See `deployment/e8/external_monotonic_anchor.py` and its synthetic tests.

## E8 NEWS RU intake source guards and profile adapter — 9 December 2026

NEWS RU intake now applies exact HTTPS origin/path policy before material or model
work. The profile activation compiler requires that policy before issuing a durable
poll lease, and the 0.15.28 adapter carries it into the existing collector. Russian
language evidence remains a preliminary heuristic; it is not represented as a
calibrated classifier. Quarantines remain append-only observations so retention
and audit policy can measure their actual growth without collapsing history.

Local targeted coverage passed: 103 tests in 3.74 seconds for collector URL scope, language checks,
source activation, and poll-worker adapter behavior. The canonical `scripts/check.py`
is rerunning after the review found and fixed the adapter omission. PostgreSQL URL is
not configured; no VM/live source acceptance or external sends are claimed.

## E6 finance source policy v1 and batch v2 — 30 ноября 2026

Implemented a per-instance finance source policy contract with exact canonical
SHA-256 pinning, policy ID/revision binding in `finance-fact-batch-v2`, exact
HTTPS endpoint or period-bound path templates, rights evidence hash, and
metric/instrument/currency/availability allowlists. Import, preview and the
profile reader fail closed before opening either database when the policy is
missing, changed, disabled, or mismatched. Compose mounts the policy read-only;
the tracked template has an empty disabled registry. E6/E8 synthetic fixtures
were migrated to batch v2. Targeted regression: 107 passed, 3 skipped because
isolated PostgreSQL DSNs/disposable E8 databases are unavailable, one existing
Starlette warning; Ruff, py_compile and diff-check pass. This does not approve a
provider or rights terms and is not PostgreSQL, Docker, VM113 or live Finance
acceptance. D12 remains active; no server/runtime was changed.

## D12 future timestamp rejection — 29 November 2026

The storage evaluator rejects future capacity, verified-backup and restore-test
timestamps instead of clamping negative age to zero. Synthetic v1 and signed
runtime-v2 regression tests cover this rule. This is local source evidence only;
the active D12 soak, VM113, Docker, PostgreSQL runtime and external destinations
were not touched.

## E1 NEWS poll event revision binding, schema v8 — 29 November 2026

NEWS `source_poll_events` now records the exact `activation_revision` and
`profile_revision` from the durable control lease for each new poll outcome.
Migration v7→v8 uses the pinned v7 DDL digest, adds nullable columns without
backfill, and verifies the exact v8 schema digest. Worker success/304/failure and
legacy batch commits forward the same revisions; reconciliation compares them to
the control lease before closing it. Historical events with missing revisions
remain `hold_unknown`. Local synthetic coverage does not establish native
PostgreSQL or VM113 runtime acceptance; those checks remain after D12.

## E3 current Postiz 2.26.0 build input — 29 November 2026

Rebuilt the receipt-bound package from project HEAD
`b87ccb74231dbd9edaab2a17bcc1632ac65373d7` using pinned Postiz 2.26.0 upstream
commit `132859f32d854830ce44b509da87409c3ec10a77` and image digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The ignored archive `data/check-runs/postiz-e3-v2.26.0-vm113-b87ccb7/`
`postiz-e3-2.26.0-132859f32d85.tar.xz` is 25,133,212 bytes with SHA-256
`cbff6e629a6085dc3713887073dcb4f0a82b6b73ab38fa9304ccc3e2b38db5a8`;
READY binds receipt SHA-256
`a8a1855f5d0c5172d362f346854e95020fb9e0bf0130940e2029b22b92cb78ad`. Independent
verification checked 29 adapter hashes and the extracted builder checked 12
upstream, 2 editor and 7 adapter pins. It remains a test-only build input with
`runtime_eligible=false`; no image, VM runtime or browser acceptance was performed.
The D12 soak remains active.

## E3 receipt-bound disposable Postiz schema runner — 29 November 2026

Added `deployment/postiz-max/migrations/2.26.0/run_disposable_migration.py` and
its receipt schema to `package_postiz_candidate.py`'s support allowlist. The runner
verifies transfer receipt/READY/archive digest, extracted bundle manifest, exact
upstream commit/image and all adapter hashes, then permits only an explicitly
acknowledged `_test`/`_fixture` database on PostgreSQL 14+ in `public`. It verifies
base columns and any pre-existing indexes before DDL, uses autocommit for the
five concurrent index builds, executes the pinned read-only catalog verifier,
and emits a redacted receipt with `production_eligible=false`. Exact 0.15.28
synthetic runner/package tests: 10 passed; Ruff and `py_compile` passed. This is
not native PostgreSQL, isolated backup/restore, VM113, image build or browser
acceptance. No DB, container, VM or external effect was run.

## D12 capacity window summary verifier — 29 November 2026

Added `deployment/e8/summarize_capacity_window.py` for a local, read-only JSONL
analysis after the active observer naturally completes. The verifier checks the
expected sequence/count, UTC timestamps, boot/device continuity, recomputes
observer-derived counters/rates, and reports the input hash with resource minima,
CPU p95/peak, swap and I/O peaks. Capacity status requires all explicitly supplied
RAM, free-byte and inode thresholds; absent thresholds remain `not_assessed`.
The input hash is unkeyed, thresholds are caller-supplied and unauthenticated, and
the summary always declares that it does not prove full D12 or full-stack workload
acceptance. Exact 0.15.28 verifier tests: 14 passed; combined capacity observer and
verifier: 25 passed; full `profiles + E8`: 1,132 passed, 33 skipped, 1 warning;
Ruff passed. The active observation journal was not used as
an analyzer input or changed; no VM113 mutation occurred.

## Reproducible local E2 runner — 29 November 2026

Added `scripts/check-e2-local.ps1` to make the exact 0.15.28 offline test setup
repeatable. It verifies the pinned wheel SHA-256, import and distribution versions,
byte equality of all 205 package files against the wheel, and two pinned recovery
fixture hashes before running `deployment/e2` with the source snapshot `conftest`.
It clears DSN and Docker-control environment variables only for the run and
restores the caller's environment, verified with local sentinel values.
End-to-end result: 80 passed, 3 skipped for
the intentionally absent PostgreSQL DSN, 1 existing warning. This does not test
the DB-bound recovery scenarios, Docker daemon or VM113 runtime.

## E2 exact 0.15.28 recovery fixture collection — 29 November 2026

Restored local collection of the focused Docker recovery, supervisor, API proxy
and llama verifier suites by loading `tests/conftest.py` from the pinned
0.15.28 source snapshot. The wheel reports 0.15.28; `test_hourly_reserve_controller.py`
and `test_oom_quarantine.py` match the extracted 0.15.28 snapshot byte-for-byte.
Result: 33 passed, 3 skipped because no disposable `TEST_DATABASE_URL` is set.
This does not establish the skipped PostgreSQL recovery scenarios, Docker
runtime, VM113 acceptance or external delivery.

## D11 backup rotation dry-run — 1 December 2026

| Source from the 0.15.28 worktree | Git blob | Use in rotation |
|---|---|---|
| `profiles/storage_snapshot_producer.py` | `c390b478a641df0a549db063fbf44ef2b35aeb84` | reuse Ed25519 verification and canonical JSON |
| `profiles/storage_recovery_evidence.py` | `4dbff28a71279c72853ec9a04b25dc24b4e4eda6` | reuse pinned receipt reads and streaming object verification |
| `profiles/Dockerfile.storage-governance` | `66622119f3884d759053729fbacfcee39b99aa2b` | extend the existing non-root image with a one-shot read-only report |

The dependency graph is new because archive rotation needs to protect objects
referenced by any retained checkpoint, independently of hot-record retention.
VM100 tested the Compose role and 16 targeted Linux cases. The synthetic catalog
authority and metadata fixtures exercise planning, not the issuance of new
restore proofs or physical cleanup.

The initial catalog issuer reuses `deployment/e8/coordinated_archive_bundle.py`
(blob `2fd0516a90cd0f1647047f332ed83fa07ae8f8ea`) and
`profiles/storage_coordinated_recovery.py`
(blob `195513e1d27f49ecf4cdba50e76fb2eabf1fc2c1`). The issuer maps the
authenticated D10 tar and receipt pins into the rotation catalog and signs it
with a separate authority. VM100 verified this on the signed seven-component
NEWS archive. For later catalog issuance the same verifier preserves the
predecessor rows and attests the new checkpoint. The publisher reuses the
rotation store lock and the existing atomic document replacement. VM100
verified two signed synthetic checkpoints through Compose. Encrypted store
custody remains open.

The encrypted registration path reuses `deployment/e8/portable_checkpoint_seal.py`
for exact OpenPGP recipient and plaintext checks and the same D10 verifier for
the recovered tar. The catalog issuer sees the signed attestation and stored
ciphertext. VM100 used native GnuPG for read-back and the Compose issuer for
registration. The offline OpenPGP verifier image reuses the 0.15.28
governance image, native attestor and transfer wrapper. VM100 verified
the container with GnuPG 2.2.40 and six SHA-pinned Debian packages.
Production key custody remains open.

## D10–D12 non-executable retention review proposal — 29 November 2026

Added `profiles/retention_proposal.py` and
`profiles/retention-review-proposal.schema.json`. The read-only governance CLI can
emit one deterministic review artifact after a prior archive-candidate plan and a
caller-supplied row snapshot bound to the exact C05 read-back/restore proof and a
passing same-instance storage report bound to the same policy id/revision/digest.
The proposal binds policy, report,
row snapshot/revision, asset, checkpoint and volume hashes, lists live rechecks, and
labels the C05 proof as an unkeyed caller-supplied digest rather than authentication.
The CLI rejects report/record instance or report/policy mismatches. It lists the live
rechecks required before any future apply, and hard-codes `apply_allowed=false` and
`source_removal_allowed=false`. The storage-governance Dockerfile includes the
helper/schema; the role still has no DB/C05/sender access. The four-module exact
0.15.28 governance/runtime/registry/C05-fixture suite passed 72 tests, with Ruff
and `py_compile` clean. Storage tests inject every temporary/restore/log/backup-build
byte and inode reserve at its hard boundary. C05 fixture injects interruption after `import_begin`, an
accepted content chunk, and archive read-back; replay preserves one archive revision
and the original source. The full `profiles + E8` regression passed 1,118 tests,
with 33 fixture/platform skips and one existing deprecation warning. No production
archive/purge, database, Docker runtime or VM was used;
CAS-protected application and production retention acceptance remain open.

## E1 exact 0.15.28 wheel/source guard — 29 November 2026

The current repository-root `pyproject.toml` and `src/max_postiz_agent/__init__.py`
remain 0.15.18 and are explicitly excluded from the new platform's application
build path. E1 installs only the approved 0.15.28 wheel whose local SHA-256 is
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`. Extended
`test_wheel_pin.py` to enforce a fail-closed allowlist for all E1 Dockerfile
instructions and the sole `RUN` chain. Exact 0.15.28 environment: 7 tests passed,
including negative `ADD`, lowercase `copy`, BuildKit bind mount, pip-option,
install-source and Dockerfile frontend-directive fixtures. Active platform
Docker/Compose build-input scan found no stale 0.15.x pins. No image or runtime
was started.

## A06–A13 acceptance traceability — 29 November 2026

Added `docs/A06_A13_TRACEABILITY.md` to map each acceptance ID to its local
synthetic test modules, separately documented VM113 runtime evidence, and the
remaining full gate. The matrix distinguishes E4 synthetic throughput and A07
PostgreSQL slices, E5 numeric normalizer smoke, E7 Wan/A13 fixtures, and profile
unit tests from complete stage acceptance. All 32 referenced Python test module
names were checked to exist. A10 now records the limited historical synthetic
finance browser/API read-back from test-only Postiz 2.25.1, while keeping the
current shared-image, approved-provider/license and disposable-PostgreSQL gates
open. This is a documentation correction, not a re-run or upgrade of runtime
receipts; no model, Docker, VM, or external target was used.

## Полная локальная регрессия `profiles` + E8 — 29 ноября 2026

На isolated Python environment с установленным `max-postiz-agent` 0.15.28 полный
набор `multifunctional-platform/profiles` и `multifunctional-platform/deployment/e8`
завершился: **1,102 passed, 33 skipped, 1 warning**. Skips требуют disposable
PostgreSQL DSN/service fixtures или недоступный на Windows symlink capability;
warning — Starlette `TestClient`/httpx deprecation. Вывод сохранён в ignored
`data/check-runs/profiles-e8-full-01528-20261129.txt`. Проверка не стартовала
модели, Docker, VM113 или внешние назначения и не закрывает runtime acceptance.

## E8 NEWS RU focused preparation regression — 29 November 2026

The isolated environment under `data/platform-e0/venv-0.15.28` reports the
installed `max-postiz-agent` version as 0.15.28. Nine focused language, editor,
prepare runner/claim, pipeline/filter, OpenCode adapter and NEWS RU fixture
modules passed: 119 tests. The run used local synthetic/mock tests only; it made
no model calls and did not start Docker, VM113, or synthetic destinations. The
result does not close A25's gateway/model/zero-translation and two-target
read-back requirements, which remain post-D12 runtime gates.

## E3 Postiz 2.26.0 transfer bundle — 29 November 2026

Added `deployment/e3/package_postiz_candidate.py` to prepare a test-only VM113
build input. It accepts only the pinned upstream commit, clones the public
version tag into an isolated temporary checkout, and derives both the adapter
allowlist and its file bytes from the committed 0.15.28 `HEAD` (including its
Dockerfile). The receipt binds the archive byte count and
SHA-256; `READY` binds the receipt hash. Output is confined to ignored
`data/check-runs/`; existing destinations and symlink/junction/reparse components
are rejected. A directory reservation prevents ordinary concurrent invocations
from replacing one another. The output is not runtime eligible and contains no
private runtime files.

Local evidence: all 4 offline builder unit tests, `py_compile` and Ruff passed; the archive had 1,423 members with
safe relative paths, its receipt/READY/archive hashes matched, and the pinned
Postiz `--check` accepted 12 upstream, 2 editorial and 7 adapter source pins.
An existing destination remained unchanged after refusal, and a junction-backed
output root was rejected. Independent review found the ordinary publication race
closed. Residual filesystem boundary: an untrusted process able to replace the
reserved directory during path-based writes is outside this helper's protection;
keep the ignored output root private during packaging. No Docker build, native
PostgreSQL, VM113 runtime/browser acceptance, or external send was performed.

## E5/S07 addendum. JSON-LD image rights binding — 28 November 2026

A synthetic integration regression now joins the `recipe-jsonld-v2` candidate
preview to the existing item-specific rights reviewer and C05-compatible
exact-byte read path. It archives synthetic terms/proof bytes, binds them to
the parser-derived image URL and `observed_in_original` statement, and verifies
that changing URL, current terms digest, proof reference, or observation fails
closed; separate cases corrupt archived bytes while preserving their refs, and
the C05-compatible read-back rejects those digest mismatches. A valid result remains `publishable=false` and does not populate
`Recipe.media`. Exact 0.15.28 focused tests: 21 passed; full profiles + E8:
981 passed, 31 skipped. Ruff, `py_compile`, and `git diff --check` passed.
The in-memory C05-compatible fixture is not authenticated persistent receipt
verification or full S07 transaction acceptance; no Docker, VM113, or external
sends were involved.

## E4 NEWS poll reconciliation worker CLI — 28 November 2026

The pinned `news-poll-worker` entrypoint exposes a one-shot
`--reconcile-poll SOURCE_ID --poll-id UUID` mode and packages the reconciliation
module into its exact 0.15.28 image. It uses the worker's per-instance DSNs and a
distinct fresh control connection for the scoped finisher; no source fetch or
loop runs. Status-specific exits preserve `hold_unknown`, `conflict`, and
`finish_unknown`. Local tests cover DSN separation, CLI JSON/exit mapping, and
Dockerfile module inclusion. No Docker build, PostgreSQL role/grant check, VM,
or operator execution is claimed; run only against a disposable instance after
D12 has ended.

## E4 NEWS poll lease reconciliation — 28 November 2026

Added a bounded one-shot helper that reads one exact control lease and the NEWS
poll event by `instance_id/source_id/poll_id`. It validates the persisted poll
state schema and canonical SHA-256 before proposing/calling the existing scoped
lease finisher. Missing or incomplete reads remain `hold_unknown`; contradictory
snapshots return `conflict`; an unconfirmed finish response remains
`finish_unknown`. Finishing uses a distinct idle connection, requires a top-level
commit boundary, and reads the exact terminal row before returning `reconciled`;
the idempotent receipt does not establish which concurrent caller performed the
write. No HTTP source fetch, lease TTL, abort inference, or automatic retry is
introduced. The NEWS event schema does not carry profile/activation
revisions, so this cross-database join does not claim an independent revision
match. Exact 0.15.28 local tests cover all outcomes, missing/foreign/duplicate
events, hash mismatch, and finish uncertainty. PostgreSQL permissions and the
operator workflow remain unaccepted; no Docker/VM runtime or external send is
claimed.

## E4 NEWS durable poll lease hash reconciliation — 28 ноября 2026

Локальный полный запуск `profiles` + `deployment/e8` на точном окружении 0.15.28
сначала выявил один отказ в `test_legacy_collector_runtime`: matrix override для
E4-файлов отставал от текущего содержимого после выделения отдельной роли poll
worker и durable pause lease. Сверены и обновлены SHA-256 десяти файлов, имеющих
исторические source entries; исторические `components[].source` и закреплённая
база release не менялись. После обновления регрессионный тест RSS/C05 вместе с reuse matrix прошёл: 5 passed.
Полный набор `profiles` + `deployment/e8` на точном окружении 0.15.28 завершился:
968 passed, 31 skipped. Исторические `components[].source` и закреплённая база release
не менялись. Skips относятся к отсутствующим изолированным PostgreSQL DSN, сервисным
fixtures и symlink capability Windows; остался Starlette TestClient/httpx deprecation
warning. Это локальная проверка manifest, не live Postgres, Docker runtime или VM
acceptance.

# Этап E0. Исходная база и переиспользование

## E8 NEWS RU gateway isolation — 28 ноября 2026

`news-russian` fixture now reuses the existing 0.15.28 `model_gateway_service.py`
and `news_opencode_native.configure`. A fresh synthetic token/policy limits the
profile to Qwen35 and the Qwen25 reviewer. The disposable worker/OpenCode namespace
uses only its DB network and isolated `profile_model`; the gateway alone also joins
the private router backend. The added runtime probe is intended to check own-token
model listing, neighbor-token denial, and rejection of the MADLAD alias without a
model call; it has not been run.

This 28 November namespace statement is historical evidence for that fixture and
render only. The current offline E8 candidate separates worker and OpenCode:
worker uses required DB/control networks plus `opencode_rpc`; OpenCode uses only
`opencode_rpc` and `profile_model`. No runtime connectivity or gateway inference
acceptance is implied by the later Compose render.

Static verification passed: Python AST/compile, Ruff, Git Bash syntax, merged Compose
topology and `git diff --check`. In the isolated venv using the approved exact wheel
SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`, the
combined NEWS RU core and E8 fixture/gateway/reuse-matrix suite passed (106 tests).
One Starlette `TestClient` deprecation warning remains. Docker Desktop is unavailable.
The runtime probe, gateway inference and VM113 acceptance were not performed; D12
remains active.

## D10–D12 storage governance addendum — 28 ноября 2026

New `storage_governance.py` is a project-authored pure evaluator over caller-supplied
snapshots and a revisioned synthetic-only policy. It emits per-volume byte/inode
floors, growth projection, separate PostgreSQL/WAL and component views, backup/
restore age gates and a dry-run retention plan. `storage_governance_cli.py` exposes
only the read-only calculation; the maintenance Compose service has no network,
database/C05/sender credentials, Docker socket or writeable input mount. Existing
source matrix and 0.15.28 package bundle are not changed. New files and operational
docs are pinned in the machine `implementation_addenda`.

Exact 0.15.28 validation: 23 synthetic tests, Ruff, `py_compile`, policy/snapshot
schema validation, Compose config rendering and `git diff --check` passed. This is
not a live collector, coordinated backup, archive/read-back/restore, C05 purge,
database migration, physical disk reclamation or VM acceptance. No production
retention policy or thresholds are enabled.

## NEWS RU pass-through addendum — 28 ноября 2026

Переиспользуется `NewsModelEditor` exact 0.15.28: добавлен явный `translation_mode`
со значениями `required` (прежний путь с MADLAD) и `none` (translator не создаётся,
а translate task запрещён). Worker допускает второй режим только при текущем
профиле NEWS с точным `languages=[ru]`, `translation=none` и обязательным
independent review. Static feed `language_hint` не считается сигналом конкретной записи: предварительный
gate использует parser signal, фактический title/body, длину и Unicode script.
До Hub ingestion/draft два независимых model-вызова (`proxmox/qwen35-9b` и
`proxmox/qwen25-coder-7b`) обязаны вернуть `ru`/`RU_CONFIRMED` с confidence >= 0.95.
В claim сохраняются обе native completion receipts и hashes контекста/ответа;
разногласие переводит запись в terminal `review_required`, сбой или неполное
доказательство — в `blocked_unknown`. Самооценка confidence не калибрована,
предварительный script gate не различает все кириллические языки.
`compose.news-prepare-ru.yaml` исключает
MADLAD network, не добавляя новый сервис или переводную модель. Новые source/test
SHA хранятся в machine `implementation_addenda`; baseline source matrix не
переписывается.

### Unicode script gate clarification — 28 ноября 2026

Последующая локальная hardening правка считает все Unicode-буквы в знаменателе и
кириллические Unicode-буквы в числителе отдельно для title и body. Любое поле ниже
80% блокируется до ingestion; ровно 80% проходит предварительный gate. Это не
заменяет два независимых model gates и не распознаёт все языки с кириллическим
письмом. Текущие hashes и проверки закреплены в отдельном машинном addendum.

Предыдущий Exact 0.15.28 NEWS набор: 95 poll/editor/language/worker/deployment unit tests,
Ruff, `py_compile`, Compose merge parse и RU example JSON Schema прошли. Это не
доказывает полный worker/PostgreSQL/Postiz сценарий, корректность языка для всех
текстов, durable quarantine, живые права источника, отсутствие MADLAD на VM,
backup/restore, destination read-back или production readiness. После добавления
двух model gates точечный editor/worker/claim/language набор: 47 passed; это mocked
OpenCode, а не inference или оценка точности.

## E8 synthetic C05 archive-copy proof — 28 ноября 2026

`deployment/e8/storage_c05_archive_fixture.py` reuses the existing C05
`VolumeAssetStore` export/import/seal operations for one synthetic dry-run
`archive_candidate`. It binds source/archive checkpoints, exact stable asset ID and
revision, manifest and a repeated full-content SHA-256 read from the separate archive
store, and resumes a lost import/seal response by stable operation IDs. The command
line requires a marked fixture root with instance/role-bound store markers before
opening SQLite. `validate_archive_restore_proof()` binds exact policy and asset
identity; a digest is not a signature, and dry-run retains the source. The fixture
never calls the purge authorizer. The guarded CLI and proof consumer passed eight
focused archive tests; the full profiles + E8 suite passed 1021 tests with 29
PostgreSQL/runtime skips on exact Python 0.15.28. This is not
coordinated backup/restore, live C05 authorization, retention apply or physical
reclamation. Per-file hashes and checks are in machine `implementation_addenda`.

The follow-up `retention-record-v1` schema makes `asset_revision` nullable before
archiving and mandatory with a positive integer when `archive_ref` is set. Legacy
verification booleans remain in the compatibility shape as untrusted hints; only
the separately matched C05 proof changes the dry-run reason, never the preserve
action. `c05-archive-restore-proof-v1` is separately described by a strict schema
that fixes the verified seal and preserved-source/no-purge fields; its envelope hash
is integrity metadata, not an authentication signature.

## Финальная матрица исходников E8 — 29 ноября 2026

`reuse-manifest.json` сохраняет `components[].source` как исторические доказательства
на момент соответствующих проверок. Эти значения не переписываются при последующих
правках. Отдельное поле `current_source_matrix` закрепляет чистый Git checkout
`744c6491f206a7e9a6d8bfba0fa03f01572b988f` и архив package source версии 0.15.28.
Для неизменившихся файлов итоговый SHA совпадает с единственным историческим
значением; `final_overrides` содержит различия и конфликтующие исторические SHA
именно относительно этого checkout. Новые проектные additions, которых нет в
исторической component map, фиксируются отдельно в `implementation_addenda` и не
подмешиваются в baseline checker.

Полная матрица проверяет 303 текущих файлов: 264 из чистого release checkout и 39
из закреплённого source bundle 0.15.28; для pinned checkout зафиксировано 169
final overrides. Пять путей на ignored `build-source` остаются ссылками на
исторические evidence; 13 не-файловых ключей явно отмечены как manifest metadata.

### Уточнение baseline — 30 ноября 2026

Абзац выше фиксирует состояние документа на 29 ноября. После повторной проверки
чистого источника исправленный `current_source_matrix.release_git_head` —
`51ef7aad1d481a8042aa9b93f7224e740fcee6b8`; прежнее значение `744c649…`
сохранено только как исторический снимок, а не как действующий pin. Актуальная
проверка и корректировка final overrides описаны ниже.
Три старых ключа `recipes-v1/` разрешаются через `path_aliases` в tracked contract
tree. Ни исторические файлы сборки, ни runtime отчёты не добавляются в release
archive.

Проверка выполняется на clean Git worktree закреплённого release commit и локальном
source bundle из ignored `data/`:

```powershell
python multifunctional-platform/deployment/e8/verify_reuse_source_matrix.py `
  --manifest multifunctional-platform/docs/reuse-manifest.json `
  --release-root <clean-worktree-at-pinned-release-commit> `
  --source-bundle <ignored-0.15.28-source-snapshot.zip>
```

Проверены 303 source files: 0 расхождений; test suite нового checker — 4 passed.
Проверка локальная и read-only, VM и БД не использовались. Commit pin обозначает
аудированный source release; он не является утверждением о live deployment.

## E3 control-plane hardening — 26 ноября 2026

`reuse-manifest.json` содержит текущие SHA-256 исходников `profile-control` для
schema-v3 RLS, ограниченных per-instance API-ролей, строгой проверки DSN,
миграции v2→v3 и генератора полного Compose-набора с закреплёнными platform и
PostgreSQL images. Provisioning выполняется отдельным per-instance overlay
вместе с центральным control-plane; обычный запуск не требует API DSN, admin DSN
не передаётся экземплярам, а совпадающие admin/API пароли отклоняются.
Исторические hashes проверенной базы 0.15.28 сохранены. Локально: 67 тестов
прошли; 5 PostgreSQL integration тестов пропущены, поскольку отдельный
disposable test DSN не настроен. Миграция БД, Docker runtime и VM113 acceptance
не подтверждены.

## E3. Postiz owner UI и BFF — 26 ноября 2026

Переиспользованы owner cookie/origin checks, internal identity forwarding и
прикреплённый к exact 0.15.28 `editorial_app` из существующих интеграционных
слоёв. Добавлены `/profiles` UI, строгие BFF-маршруты для registry, профильные
revision/activation guard и Docker overlay для API-only контейнера. UI может
создавать только paused/manual instance, менять exact revision, разрешать только
polling выбранных источников и закреплять адресат за одним instance; маршрутов
approval/send в этом интерфейсе нет. DSN передаётся secret-file, data copy
монтируется read-only, порт 18092 не публикуется на host и разрешён BFF только
для имени `profile-api` в изолированном профиле.

Проверены Node contract suite (101 passed), strict TypeScript checks для BFF и
React страниц и статическая Docker isolation проверка. Точный Postiz image не
пересобирался; PostgreSQL, Compose runtime, UI в браузере и network membership
не подтверждены. Оператор должен создать external network с `Internal=true` и
включить в неё только изолированные Postiz/API/DB компоненты. Hashes new source
files занесены в [machine reuse manifest](reuse-manifest.json).

## E4. A07 durable NEWS acceptance — 26 ноября 2026

Добавлен PostgreSQL rollback fixture для трёх разных источников одного события,
различения независимых publisher groups, связанного update по exact identity и
сохранения stale observation при отказе freshness gate. Также исправлено поле
language в NEWS PostgreSQL candidate fixture, иначе integration acceptance
отклонялся бы до проверки кластера. Pure offline tests уже покрывают cluster,
update, conflicting numeric facts, duplicate и multi-cluster ambiguity. Новый
DB-сценарий не запущен: `EDITORIAL_NEWS_TEST_DSN` отсутствует. Он не доказывает
реальный сбор/доставку; профили остаются paused/manual.

## E4. A08 NEWS rights evidence — 26 ноября 2026

Профиль NEWS может закрепить exact public HTTPS URL и SHA-256 условий лицензии;
0.15.28 SafeHTTP worker сохраняет ответ в C05 перед сбором и блокирует недоступные,
перенаправленные или изменившиеся terms без продвижения cursor. Gate оценивает
конкретный `requested_use` (link/summary/quote/full_translation/full_repost), так
что право на summary не разрешает полный перевод или репост. NEWS schema v5
сохраняет это решение для новых записей. Явная hash-guarded миграция v4→v5
оставляет прошлые use как NULL. Synthetic suite прошёл; rollback-only A08 DB
acceptance добавлен, но пропущен без `EDITORIAL_NEWS_TEST_DSN`. Live license,
PostgreSQL, Docker и VM113 не подтверждены; публикаций нет.

## Версионная сверка source manifest — 26 ноября 2026

После требования использовать только 0.15.28 девять компонентных ссылок на
исходники были сверены и восстановлены именно по ignored snapshot
`data/platform-e0/build-source-20261125/`, а не по корневому checkout 0.15.18.
Сейчас все 45 source references, присутствующих в pinned snapshot, и 75 hashes
каталога контрактов совпадают. Корневой package source не использован для новой
разработки или восстановления хешей.

### Повторный integrity audit exact 0.15.28

26 ноября 2026: прочитан только ignored snapshot и сохранённые release artifacts;
отдельное dirty source worktree не менялось. Все 873 source-файла совпали с
`data/platform-e0/baseline.json` (0 расхождений). `pyproject.toml` и модульная
версия согласованы на 0.15.28. Wheel metadata подтверждает 0.15.28; проверены
212 entries/RECORD, 0 ошибок размера или SHA-256. Синтетические runtime тесты
collector дали 26 passed.

Baseline также перечисляет шесть package UI-файлов, где source bytes не совпали
с установленным RECORD при проверке с LF: три `hub_static` и три `static` файла.
Во всех шести случаях сами установленные bytes совпадали с RECORD; дополнительных
установленных файлов нет. Эти UI-файлы не использовались для текущей разработки.
Поэтому source snapshot и wheel подтверждены как артефакты версии 0.15.28, но
source-to-installed идентичность этих шести файлов не заявляется.

## E6. Finance facts and store — 26 ноября 2026

`profiles/finance_facts.py` — новая pure implementation; 0.15.28 не содержал
нужного provenance/freshness/conflict API и копирование старого кода не подходит.
Строгие поля, content/rights hashes, ISO currency, три времени, freshness,
конфликты и Decimal-функции закрыты синтетическими тестами. Новый PostgreSQL
store использует schema/DDL hash, instance lock, exact dedupe, append-only
facts/conflicts и immutable triggers. Оба компонента зарегистрированы в JSON
manifest. Это не source-provider integration, live data, license review или
DB runtime acceptance; PostgreSQL test пропущен без отдельного DSN.

`finance_batch.py` — новый strict envelope validator, а `finance_ingest_runner.py`
переиспользует `finance_facts.py` и `finance_store.py`, не копируя persistence.
Одноразовый Docker importer принимает staged package с canonical SHA-256,
ограничивает scope/размер/count и пишет только в per-instance finance schema.
До появления проверенного provider adapter пропускает только historical facts,
не создавая новых текущих котировок.
Его образ наследуется от exact `0.15.28`; секрет DSN и batch передаются отдельно,
сеть только внутренняя PostgreSQL. Source-provider/license adapter намеренно не
добавлялся: digest не доказывает происхождение значений, а ЦБ требует отдельного
commercial/rights review. Synthetic validation passed; live DB, build и VM113
runtime acceptance остаются открытыми. Hashes внесены в machine manifest.

### E6. Runtime-role membership review — 28 ноября 2026

Повторное code review выявило неохваченное направление PostgreSQL role
membership: runtime login мог быть выдан другой роли, даже если сам не состоял
в роли. Provisioning проверяет обе стороны `pg_auth_members`, все PostgreSQL
ownership dependencies и явные ACL по базе; до выдачи grants отклоняются чужое
владение и права вне узкого allowlist для finance schema, двух таблиц, точной
сигнатуры binding-функции и CONNECT только к текущей БД. Аудит также проверяет
ambient grants `PUBLIC`, оставляя только CONNECT/TEMPORARY текущей БД и USAGE
схемы `public`, включая стандартный EXECUTE пользовательских функций; обе
finance-функции отзывают этот default до provisioning.
Периметр требует отдельного PostgreSQL endpoint/cluster на профиль и запрещает
общую БД-сеть. Регрессионный fake-catalog тест покрывает membership, role
attributes, ownership, чужой и PUBLIC ACL; полный локальный набор на
pinned 0.15.28 прошёл: 831 passed,
28 skipped. Finance PostgreSQL integration case пропущен без отдельных
admin/writer/reader fixture DSN; проверка на живой БД ещё нужна.

## E7. Media candidate and image byte gate — 26 ноября 2026

`media_candidate_gate.py` keeps metadata evidence explicitly review-only and
non-publishable. Its image byte verifier adapts the exact `inspect_image` behavior
from pinned 0.15.28 `media.py` SHA
`b305bf56e7bbfc2c4f9ef86dac57182e10e086e3a89477df2619e073015809ee`: JPEG/PNG,
10 MiB cap, 40-million-pixel cap, Pillow decode/verify and exact content hash. The
receipt binds the actual byte length, hash, MIME and dimensions to the candidate.
Synthetic tests verify mismatch/corruption rejection. `media_video_qa.py` adapts the
exact 0.15.28 `video_tools.py` SHA
`4e0393dd433dd94a83f1f963b5d025653f06536f2fa6dd162041191a4b7e58a8`: complete MP4
decode, black/freeze diagnostics, three sampled frame fingerprints and visual similarity.
Four synthetic video QA tests pass. Neither verifier establishes rights, trend truth or
editorial relevance; no generation backend is connected.

`media_qa_runner.py` wraps both verifiers in `Dockerfile.media-qa` and
`compose.media-qa.yaml`. It uses the exact 0.15.28 base, no network, bounded
read-only input and an exclusive output receipt that cannot be overwritten;
the receipt is never publishable. Receipt publication writes and fsyncs a same-
directory temporary file, then atomically hard-links it to the final name. An
interrupted write or failed publication leaves no partial final receipt and
does not replace an existing one. Failure-injection tests cover fsync, link,
cleanup errors and a successful retry. A failed temp unlink can leave a hidden
`.tmp` after either a failed write or a successful link; the final receipt is
still either absent or complete. FFmpeg-backed video runtime, image build, rights, licensed
collection and generation backend remain unaccepted. The machine manifest
records the source/test hashes.

## E7. C05-to-MediaAsset contract adapter — 27 ноября 2026

`profiles/media_asset_adapter.py` combines a finalized C05 receipt and the
exact `media-byte-qa-v1` receipt into the existing `MediaAsset/v1` contract.
It binds exact identity, content SHA, byte length, MIME, dimensions, bounded
video duration, QA field set/decode/fingerprint/flag consistency and receipt
lineage, then calls the injected pinned schema validator. Rights remain `unknown`,
QA remains `pending`, and output remains
`review_only`/`publishable=false`; source rights references are recorded only
as provenance hashes. Twenty-seven synthetic tests pass against the existing schema
in the exact 0.15.28 environment. The adapter is not packaged into a runtime
service and does not prove rights, trend relevance, image quality, generation,
or publication. The caller must authenticate the C05/QA receipt origins; a
self-hash alone does not authenticate a producer. DB cases remain skipped
without an isolated test DSN.

## E7. ComfyUI image-output adapter — 27 ноября 2026

`profiles/comfy_image_adapter.py` wraps the exact 0.15.28
`max_postiz_agent.comfy.ComfyUI` implementation (pinned source SHA
`05ad9f179909ffa0cb32d642d78db3cd50ac2b2b5fee9038981f3097ee2d0987`) instead of copying its workflow validator, submit
transport or job history reconciliation. It adapts the missing image-output
selection and bounded `/view` download; exact single-output semantics, safe
filename/subfolder validation, no-overwrite atomic file publication and
non-publishable rights/QA state are new because the legacy backend only returns
MP4 assets. Five synthetic tests pass in the exact 0.15.28 environment. The
adapter does not prove a live workflow/model, PostgreSQL job durability, source
license, quality or publication; a model-hash attestation and real image/video
runtime remain required for E7 acceptance. File hashes and test mapping are in
[`reuse-manifest.json`](reuse-manifest.json).

### E8 full canonical local verification — 9 December 2026

After the capacity-handoff changes, the full `python scripts/check.py` passed:
8,526 passed / 0 failed / 0 errors / 230 skipped; wheel 4/4 and all nine
reported stages passed. Exact report: `data/check-runs/20261209T071312Z-1156b457/report.json`.
PostgreSQL was not requested because `TEST_DATABASE_URL` was absent; Linux/POSIX
and symlink-only paths were skipped on Windows. This is local verification only;
the blockers above remain. No VM/Docker runtime was touched.

## E7. PostgreSQL media-generation journal — 27 ноября 2026

`profiles/media_generation_store.py` follows the schema-version/DDL-hash,
per-instance lock, immutable history and replay-safe identity patterns from the
new platform stores, while reusing the established ComfyUI request ID and
reconciliation contract from the exact pinned 0.15.28 application. It is new
because the inherited generator has no per-profile durable generation ledger,
budget/deadline gate, restart-safe submit claim or append-only provider-event
history. The input snapshot and event table have DB-enforced immutability;
replayed claims/events cannot authorize a second call. One rollback-only
PostgreSQL test passed on a dedicated local `_test` database. This module is not
yet wired to a runtime worker or ComfyUI, and declared model hashes are not
independently verified. Source/test hashes are recorded in
[`reuse-manifest.json`](reuse-manifest.json).
Code review added binding of the event replay to remote job ID and result hash,
bounded Decimal precision/exponent, and strict enum type validation. After these
changes, profiles + E8 passed 505 tests with 15 PostgreSQL DSN skips and one
warning; Ruff passes. PostgreSQL acceptance was not rerun because the local
PostgreSQL binary and Docker engine were unavailable.

## E7. One-shot generation runner — 27 ноября 2026

`profiles/media_generation_runner.py` composes the preceding journal with
`ComfyImageAdapter`; it adds no job schema. It requires model hash verification
and exact workflow/backend snapshot binding before a claim. The Comfy adapter
uses the pinned 0.15.28 backend's existing client/base URL and mirrors its
history/queue request-ID matching to retain a digest of bounded raw readback
bytes using an unambiguous instance-scoped provider correlation ID. The digest
is a fingerprint, not a provider signature. The runner permits only one newly
claimed submit and resumes interrupted `submitting` jobs through read-only
reconciliation. It rechecks provider request ID, state, workflow/backend hashes,
prompt hash, seed and non-publishability from the submit response; a mismatch is
kept unknown. Synthetic runner/adapter/store regression: 22 passed, 1 PostgreSQL
case skipped without its DSN; full profiles + E8 regression: 521 passed, 15
skipped, 1 warning. There is no worker/Compose wiring, live
generator call, or proof that the verifier is connected to an installed model
artifact. Component hashes and regression links are in
[`reuse-manifest.json`](reuse-manifest.json).
For this image-only runner, the pinned source has a technical `EmptyImage →
SaveImage` probe (no generative model) and a Wan `SaveVideo` example. Neither is
an approved production image workflow/model. The preflight requires a trusted
full-graph verifier and rejects before claiming if that proof is unavailable.

### E7. Poll, download and durable completion — 27 ноября 2026

The existing Comfy request/claim and PostgreSQL event journal are reused; this
increment adds no second submit path or new generation schema. Polling only
accepts a remote ID already bound to a `submitted`/`running` row. The adapter
reads at most 8 MiB of history and supplies a length-framed raw-byte SHA-256
fingerprint. Output subfolders are capped at 512 characters and 16 safe segments
and reject Unicode control characters before reaching the download query. The
runner accepts one safe image output, checks the staged file's actual
size/hash/type and atomically keeps it under a request-scoped asset ID.
After a lost DB ACK, it can complete the same known job only when a fresh
download exactly matches any existing file; a mismatch cannot overwrite it.
Completion records remote ID, source asset fields, history fingerprint, local
asset ID/hash/size/type and caller-measured usage. Rights remain unknown, QA is
pending, and `publishable` stays false. The fingerprint does not authenticate
ComfyUI. Targeted exact 0.15.28 tests: 48 passed; one PostgreSQL acceptance case
was skipped because its dedicated DSN is not configured. This runner is still
not connected to C05/S06 Asset Store, QA, worker/Compose, or a production-pinned
Comfy model/workflow. The full profiles + E8 suite passed 550 tests with 15 DB
skips and one existing warning. Source and test hashes are recorded in
[`reuse-manifest.json`](reuse-manifest.json).

### E7. C05 persistence, isolated byte-QA and durable QA event — 27 ноября 2026

`profiles/generated_media_c05_qa.py` adapts the existing C05/S06
`begin/write_chunk/finalize/head/read_chunk` contract for one immutable generated
image/video operation per `(instance_id, request_id)`. It validates the finalized
record and complete bounded read-back before invoking QA. Changed output for the
same request conflicts instead of creating another asset. PNG/JPEG and MP4 reuse
the existing `media_qa_runner.py`, `media_candidate_gate.py` and pinned 0.15.28
`media_video_qa.py`; no second decoder or QA logic was introduced.

`profiles/media_qa_docker.py` is a host-side runner for the already-built
`Dockerfile.media-qa` image. It requires an immutable image ID, verifies the
explicit local Docker default context is a Unix socket, strips Docker endpoint
overrides, runs without network/capabilities on a read-only root, binds candidate
bytes read-only, and limits QA output with a 1 MiB tmpfs. It copies only the
bounded receipt back to the host. A callable executor is mandatory: no code path
falls back to Pillow/FFmpeg on the host. No application container receives a
Docker socket.

`media_generation_store.record_media_qa` appends bounded C05 record, QA envelope
and adapted-evidence hash as a same-state `completed` event. It preserves the
original generation result, rejects a different QA record for the same job and
replays identical evidence idempotently. The evidence is explicitly
`caller_asserted_structure_validated`; this store validates shape and bindings,
but does not cryptographically authenticate the S06 service or Docker execution.
The result remains `review_only`, with unknown rights, pending QA and
`publishable=false`.

Exact 0.15.28 local regression: 22 focused tests and 572 profiles + E8 tests pass;
15 PostgreSQL acceptance cases are skipped without dedicated DSNs. Docker CLI was
exercised only through a fake subprocess; no live C05/S06, PostgreSQL, Docker,
Comfy job or VM113 acceptance is claimed. Failure injection covers lost finalize
ACK, corrupt read-back, invalid QA, same-request changed bytes, remote Docker
context, bounded output, and image/video receipt binding. File/test hashes are in
[`reuse-manifest.json`](reuse-manifest.json).

## E8. Reproducible source transfer bundle — 27 ноября 2026

`deployment/e8/source_bundle.py` builds a deterministic source artifact from a
clean Git commit's tracked multifunctional-platform files and the existing
0.15.28 `source-snapshot.zip`, pinned by its recorded SHA-256. It verifies both
package version fields before adding the pinned snapshot under the path expected
by existing offline profile tests. The verifier requires an independently
provided archive SHA and expected commit, checks the complete XZ stream, rejects
traversal, links, duplicate entries, forbidden private/runtime paths and content
markers, and validates the exact per-file inventory before optional extraction.
Twenty-four synthetic tests cover corrupt/truncated archives, wrong
commit/checksum, dirty source, forbidden paths, manifest duplication, malformed
version files, extraction rollback, output reservation and no-replace extraction
target publication. This is a
local handoff tool only; guest transfer/read-back, VM113 suite, runtime recovery,
backup/restore and soak evidence remain open.

## E1. Exact application wheel build guard — 26 ноября 2026

`deployment/e1/Dockerfile` now pins the SHA-256 of the only accepted application
wheel `max_postiz_agent-0.15.28-py3-none-any.whl` directly in the build. A local
`SHA256SUMS` file can no longer redefine which package bytes are installed; pip
remains offline/no-deps and the image asserts both imported module and installed
metadata version `0.15.28`. The test verifies this build contract. Local wheel
hash matches the pinned digest; Docker build and VM113 re-build remain pending.

## E7. Trend scoring — 26 ноября 2026

`profiles/trend_scoring.py` не найден в исходном 0.15.28: добавлен pure
`trend-score-v1` с источнико-локальными normalized signals, покрытием и
confidence. Хеши модуля и synthetic tests записаны отдельным component в
`reuse-manifest.json`. Проверки не подтверждают live popularity, права источников,
сбор изображений или генерацию.

## E4. NEWS candidate adapter — 26 ноября 2026

`legacy_collector_adapter.py` теперь маппит результат `Item` точного 0.15.28
в ограниченный NEWS candidate, переносит `updated_at`, если точный `Item` его
предоставляет, и отклоняет отсутствующую/неверную дату или необработанное медиа.
Для RSS/Atom, где pinned collector не отдаёт `updated_at`, C05-backed helper
повторно использует feedparser по тем же сохранённым байтам и добавляет дату
только при совпадении SHA/размера durable receipt; `304` очищает transient capture.
У существующего `commit_source_poll_batch()` есть атомарная
граница для raw receipt, candidates, cursor и poll journal. Добавленный
`news_poll_worker.py` исполняет один authorized poll: проверяет точную
activation/profile revision, берёт per-source advisory lock, зовёт collector
0.15.28 через SafeHTTP и C05, затем коммитит валидный batch со всеми bounded
pagination receipts. Parse failure сохраняет уже загруженные raw receipts и poll
event без изменения cursor revision; 304 изменяет только poll state и не
коммитится при изменившейся activation; 429 применяет Retry-After с bounded
backoff, redirect в private address блокируется до запроса, ошибка второй
страницы сохраняет обе квитанции без движения cursor. Synthetic worker и
fake-store tests проходят. Persistent runner и Dockerfile/Compose scaffold
добавлены; Docker build, PostgreSQL acceptance и VM113 runtime остаются открытыми.

## E7. Persistent trend observations — 26 ноября 2026

Для набора наблюдений по темам в 0.15.28 не найден общий append-only store;
добавлен отдельный `editorial_trend` schema v3 с точным DDL digest,
per-instance advisory lock, immutable observation/score/selection history и
bounded replay reads. Повтор evidence payload становится duplicate;
переписывание ID блокируется. Score receipt сохраняет точную policy, её hash,
input IDs/fingerprints, расчёт и time; replay сверяет исходные fingerprints и
результат. `trend_selection.py` отбирает только валидные и свежие receipts по
profile score/confidence, категории и cooldown. Selection store сериализует
операции per-instance, фиксирует topic history атомарно, а повтор operation ID
с тем же request hash возвращает прежний immutable receipt. Общий
`validate_trend_observation()` boundary блокирует unverified rights, malformed
evidence, URL, windows и counts. Synthetic/Fake PostgreSQL boundary tests
проходят; реальная PostgreSQL проверка требует isolated
`EDITORIAL_TREND_TEST_DSN` и пропущена. Live providers, licensed media jobs,
generation и QA ещё не реализованы.

24 ноября 2026, Europe/Moscow. Ветка `codex/multifunctional-platform-e0`.

VM112 отвечает `ready` и сообщает 0.15.28. На чтение сверены 220 записей с SHA
и размером из установленного RECORD, включая 205 файлов Python-пакета и его
ресурсов. Расхождений установленных файлов с RECORD нет. У 202 записей хеша
в RECORD нет, они не входят в этот результат.

Все 205 файлов пакета сопоставлены с локальным деревом на HEAD
`aed194d8e7521eb51bc77b5263b1fe294aa511c6` с его текущими изменениями.
Шесть файлов интерфейса совпадают в исходном CRLF. Остальные совпадают
при проверке с LF. В игнорируемом `data/platform-e0/` сохранены исходный
RECORD, бинарный Git diff и проверенный ZIP-снимок 873 файлов, включая
неотслеживаемые исходные изменения из этого дерева. Соседнее дерево не правилось.

- SHA-256 снимка: `7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`.
- SHA-256 patch и RECORD, исходные файлы модулей, контрольные суммы и тесты указаны в [reuse-manifest.json](reuse-manifest.json).
- Найден архив wheel с SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`, совпадающим с отчётом выпуска. ZIP-проверка прошла. Все 205 файлов пакета внутри архива совпали с установленным RECORD. Проверенный архив сохранён в игнорируемом `data/platform-e0/`; результат сборки из source snapshot зафиксирован ниже.

25 ноября 2026, Europe/Moscow: проверка сборки из исходного snapshot завершена.
Archive содержит 873 безопасных по пути записи; исходные `pyproject.toml` и
`src/max_postiz_agent/__init__.py` согласованно сообщают 0.15.28. Снимок
распакован только в ignored `data/platform-e0/build-source-20261125/` и собран
командой `python -m build --wheel --no-isolation` с build 1.6.1, setuptools
84.2.1 и wheel 0.48.0. Состав обеих сборок — 212 wheel members, content SHA
каждого файла совпадает, RECORD в обеих сборках проверен без hash/size errors.
Хеши контейнеров wheel различаются (`95a6f0…` исходный, `88348a…` rebuilt),
поэтому подтверждено совпадение содержимого артефактов, а не byte-for-byte
воспроизводимость zip-пакета. Локальные исходники проекта/production не менялись.

| Граница | Что берём | Что меняем |
| --- | --- | --- |
| PostgreSQL, журнал, CAS | Существующие модели, claims, попытки и тесты | Схемы сверяются при восстановлении |
| Подготовка и расписание | Научные проверки, резерв и совместный слот | Отдельные команды запуска и профили |
| MAX и Telegram | Транспорты, журналы, сверка, защита unknown | Сети контейнеров и постоянный профиль браузера |
| Модели и медиа | MADLAD, клиенты моделей, ComfyUI и проверки видео | Подключение через внутренние адреса и очередь задач |
| API и эксплуатация | Postiz, gateway, мониторинг, backup и supervisor | Согласованные версии образов и управление жизненным циклом Docker |
| Новые профили | Сборщики, общий конвейер и кулинарные контракты | Кластеризация новостей, финансовая проверка, ранжирование трендов, нормализация рецептов |

Лицензия исходного дерева как единого продукта не подтверждена. Наличие
лицензии Playwright в deployment не определяет условия остального кода.
Перед распространением образов нужен перечень лицензий зависимостей,
образов, весов и моделей. Права на источники контента проверяются отдельно
при включении каждого профиля.

## E3. Управление конфигурацией: граница переиспользования 0.15.28

25 ноября 2026, Europe/Moscow. Хеши ниже рассчитаны по сохранённому source
snapshot 0.15.28, а не по старому checkout. Это read-only аудит кандидатов для
E3; приложение и VM113 не изменялись.

| Исходник 0.15.28 | SHA-256 | Переиспользуемое поведение | Действие E3 |
| --- | --- | --- | --- |
| `src/max_postiz_agent/server_state.py` | `3ca2b2b94fd94f1debdc496b804457a963ad62339c9078a8d8a88e493320c364` | CAS по ожидаемому revision, запрет менять настройки без паузы, actor audit и hash сохранённых настроек | Обернуть контрактом профиля; не менять существующий научный цикл |
| `src/max_postiz_agent/server_api.py` | `a180102dd95595c1257054b0aca8291e7ae22565d070dc104de195bb54ea49ed` | Owner-protected GET/PUT settings и versioned control request | Переиспользовать auth/request pattern; новые endpoints требуют собственного scope и revision |
| `src/max_postiz_agent/db.py` | `aa8eca30ba9cf7e32f695a311831157c50402edb56974ff025698afecb9266f8` | SQLAlchemy DB/session и аудит | Переиспользовать DB primitives через отдельные таблицы/миграцию |

Ограничение: `validate_settings()` в `server_state.py` строго принимает текущую
научную схему (`source`, interval, reserve, NASA/Reddit). Нельзя добавлять туда
поля news/recipes/finance/media или ослаблять этот validator. Универсальные
profile revisions, command IDs, receipts и RBAC scope должны храниться и
валидироваться отдельным versioned profile-registry adapter; точка интеграции
и миграция ещё не реализованы. Запись внесена в машиночитаемый
[`reuse-manifest.json`](reuse-manifest.json).

## E2. Модельный внутренний сетевой контракт

## E2/E1. Изолированный NEWS prepare и модельный шлюз — 28 ноября 2026

Переиспользованы точные `HubService`, `NewsModelEditor`, NEWS preview/store и
native OpenCode completion/reviewer journals из источника 0.15.28. Добавленные
адаптеры — `news_prepare_runner.py`, `news_prepare_claims.py`,
`news_prepare_schema.py` и `model_gateway_service.py`; Docker entrypoints —
`Dockerfile.news-prepare`, `Dockerfile.model-gateway` и
`compose.news-prepare.yaml`. Durable claim коммитится до `HubService.ingest`,
поскольку штатный cluster model может быть вызван во время ingestion. В той же
версии применяется отдельный prepare advisory lock. В worker намеренно нет
controller/dispatch flow; издательские клиенты fail closed.

Gateway аутентифицирует уникальным токеном конкретного экземпляра, берёт
instance/alias allowlist из серверного файла политики, не доверяет полям
профиля в HTTP-запросе и не имеет сетевого интерфейса к БД. Worker и OpenCode
имеют внутренний путь к шлюзу; только gateway подключён к внутренней router
сети. MADLAD остаётся отдельной закрытой translation network. Одноразовый
мигратор NEWS использует schema-owner DSN; постоянный worker использует отдельный
NEWS runtime login. Мигратор проверяет, что runtime-роль не владеет объектами,
не наследует elevated права и не получает запись в observation history. В ней
только чтение источников, column-scoped создание/переход claim и append к журналу.

Доказательства этого изменения ограничены Windows локальными тестами exact
0.15.28 (45 passed, 6 PostgreSQL cases skipped без disposable DSN), статическим
`docker compose config --quiet` на синтетических путях и `git diff --check`.
VM113 D12 capacity soak ещё активен. Миграция PostgreSQL, Docker image build и
runtime, проверка PostgreSQL grants, фактические модельные вызовы, соседний токен, restart recovery и
полный синтетический prepare на VM113 остаются обязательными следующими
проверками. Никаких отправок и изменений работающих серверов не было.


### Исправление границы source matrix — 30 ноября 2026

`current_source_matrix.release_git_head` остаётся неизменным базовым коммитом
`51ef7aad1d481a8042aa9b93f7224e740fcee6b8`. Его `final_overrides` должны
описывать только этот чистый checkout, поэтому шесть хешей NEWS/collector
возвращены к значениям из базового коммита, а четыре post-baseline файла
убраны из overrides: они относятся к `implementation_addenda`. Это исправляет
ошибочное смешение текущей реализации с историческим доказательством; коды
после baseline, включая NEWS schema и reconciliation, не считаются частью
исторической матрицы. Хеши `news_store.py` (`5211251a…`) и теста
(`13d78ea4…`), указанные в записи от 28 ноября ниже, являются отпечатками
реализационного шага в addenda, а не значениями `current_source_matrix`.
Для baseline matrix действуют `9225d976…` и `1fd4f356…` соответственно.
Повторная проверка выполняется против чистого checkout ровно на `51ef7aa` и
закреплённого source bundle 0.15.28.

### Traceability correction — 28 ноября 2026

Изменения NEWS schema v6 обновили закреплённый `news_store.py` и его migration
tests. Машинный source matrix теперь содержит итоговые normalized SHA-256:
`news_store.py` — `5211251ab1e1dc01f82633ff9a449cbc8ef95dd80b1db0a584a51897933afd65`;
`test_news_store.py` — `13d78ea49e5bd85502d35b37060e17028d57d4f048e6c47d88be29c3c6bc01ab`.
Полный локальный профильно-E8 набор на exact 0.15.28 прошёл: 820 passed,
28 skipped без отдельных тестовых БД; source-matrix и RSS/C05 replay — 5 passed.
Это локальная regression evidence, не runtime acceptance на VM113.

25 ноября 2026, VM113. MADLAD остаётся штатным шлюзом 0.15.28; Docker получает
только тонкий адаптер и внутреннюю DNS-сеть. Этот шаг не переносит модельные
веса в Git и не включает хостовый egress.

| Компонент | Режим | Исходник и SHA-256 | Целевая роль и контракт | Проверка |
| --- | --- | --- | --- | --- |
| MADLAD service | adapt | E0 `deployment/translation/madlad_service.py`: `0991d4cbfe69fa6fe516cc14e0dfc636c7bad52d6b7515385e68caeb03878c61` | MADLAD 0.15.28, тот же контракт/alias/artifact guard; peer DNS переопределяется только доверенным Docker entrypoint | 30 исходных тестов; один VM113 inference, `returned/complete=true`, утверждённые четыре SHA |
| Docker entrypoint | adapt | `deployment/e2/madlad_container_entry.py`: `eec6fe7e2b102293e8656e18eab425366fe6c2ae4af68325d8ab6be7429869eb` | MADLAD peers `qwen:8083`, `ministral:8083`; listener `0.0.0.0:18099` только в `ai_internal` | Локальные E2 adapter tests; VM113 inference с synthetic peers ранее прошёл |
| llama.cpp entrypoint | adapt | `deployment/e2/llama_entry.py`: `cf9e658d932467c10192211e13d667ec0423913c8b7f42a36b60400bb2596c6a` | Существующий бинарник и веса по двум SHA; OpenAI API `:8083/v1`, фиксированные alias, bind интерфейса контейнера | Полный E2 unit suite, статический Compose parse; короткие синтетические inference Qwen/Ministral/Hy-MT на VM113 прошли, но общий model router и Postiz-to-model остаются открыты |
| llama.cpp CPU runtime | adapt | `deployment/e2/llama-runtime-context/verify_runtime.py`: `2e5bf90b5b50e850bd512fd5483867eafe81394ec6d6c2bbcfd7c076ac7c96c6`; `runtime.lock.json`: `65f23ecfd7ee65c03ff2da301ba8d13e224e8a4978a05ecc70a7bb45b4c1d2b0`; Dockerfile: `662f8ed77791e2ee40c3f10592ebf1dd2bf04615df63374e7b36446b1b01f473`; Compose: `43169fd072ec9f949b22b9755b2de49f98a262acc2b003b2da0560d6653300c1` | `llama.cpp` b12649, signed source/tag commit `1f8baae28d096624bd47d33d2d179ec479d47720`, verified bundle SHA `619afdef397198af6f03aa5ed892e5d1cf6e156b2c4183a10ee38d0e04840fe1`; local base must resolve to exact 0.15.28 image ID | 37 local tests passed; VM113 offline build, Compose parse, no-model hash guard exit 78, `--version` и `ldd` прошли; три коротких synthetic completion прошли на полных pinned GGUF; совместная нагрузка/длинная редактура и live API не приняты |
| Network fixtures | new, test-only | `deployment/e2/model_peer_fixture.py`: `0bc91693c8afe8f89aac148756fdeee29e59d0d86c945fe768240487e926621d`; `model_network_probe.py`: `1c2bf4953c5c615570c1a6257f1ac3c6c1b6e469e8e4d0e6ce2dbbcf005a26ec`; `madlad_network_probe.py`: `19b1e9e7578ca001652dbb9cce80f7250b0f6dce337a2baade62b767d081caec` | Синтетические `/props` peers и offline inference probe; peer probe ограничивает host/port/path, отключает redirect/proxy, ограничивает ответы 64 KiB; не включаются в продуктовый образ | Redirect, unsafe URL и oversized-body tests; VM113 synthetic DNS/inference ранее прошли |
| Recovery supervisor | adapt | `deployment/e2/docker_recovery_daemon.py`: `44452d651c30d9dbcd50bf8d56114cc8cfe526a6b766103035db2cb06428ac6c`; `docker_recovery.py`: `8d85b0f01de3c8d55df3d57da0e66f4ff78eb98f1154db3468b5d292914c629d` | Постоянный signal-aware loop поверх штатного `docker_recovery.run_once`; durable binding checkpoint, bounded backoff, safe `AgentError.code` diagnostics | Локальный E2 suite ранее прошёл `57 passed/3 DB skipped`; на VM113 quarantine tests — 2 passed, полный PostgreSQL/Docker loop — 1 passed отдельно; cleanup и receipt проверены |
| Docker API proxy | new, narrow control plane | `deployment/e2/docker_api_proxy.py`: `5c3db81fe53991452635f2014138b863ec92dca8597042980287f699ab10bfd3` | Единственный процесс с Docker socket; exact two-ID allowlist, project/network/restart validation, internal network inspection, inspect/stop/start/kill/wait only | Static/unit tests и VM113 DB-bound recovery прошли; runner не имел Docker socket, только внутренний proxy с двумя synthetic IDs |

### E2. DB-bound recovery loop

| Компонент | Режим | Исходник и SHA-256 | Целевая роль и контракт | Проверка |
| --- | --- | --- | --- | --- |
| Recovery transaction | reuse | Установленная 0.15.28: `oom_recovery`, `oom_quarantine`, `oom_supervisor`; адаптер `deployment/e2/docker_recovery.py` | Сохранить штатные планы, fencing, карантин, durable phases и receipt; Docker остаётся lifecycle backend | PostgreSQL-backed VM113 fixture: dispatch unchanged, одна synthetic timeout, marker completed |
| Pytest image | new, test-only | `deployment/e2/Dockerfile.recovery-test`, `requirements.recovery-test.lock` | Offline test runner на закреплённом recovery image; hashes всех wheel обязательны | VM113 build без сети, image SHA `89e4c2a428cfc8d19866b79769b7ba3ac7a23903256f492ee02e2c20815a8f9f` |
| Full recovery fixture | adapt, test-only | `deployment/e2/run-docker-recovery-daemon-db-fixture.sh`, `test_docker_recovery_daemon_full.py` | Существующие PostgreSQL fixtures + loop; Docker socket только у proxy, receipts в root-owned временном каталоге | VM113 `test_docker_quarantine.py` — 2 passed и отдельный `test_docker_recovery_daemon_full.py` — 1 passed; обе роли healthy в новых generations, dispatch unchanged, `external_outcome=unknown`, `publication_performed=false` |

Остаток E2: короткие synthetic CPU inference Qwen/Ministral/Hy-MT приняты;
длинная редакционная генерация, совместная модельная нагрузка, общий router и
Postiz-to-model остаются открыты. Recovery после перезагрузки VM113 отложен,
поскольку на VM активны host-службы. DB-bound тест доказывает только synthetic
recovery: `external_outcome=unknown` не является подтверждением доставки.

## Данные и стенд

Карта опирается на [аудит](../PROJECT_AUDIT.md). Для переноса нужны активная
редакционная БД, отдельная БД Postiz, его uploads, assets/receipts, профиль
браузера и модельные тома. При включении мобильного режима дополнительно
проверить контур gateway и хранилище Keycloak. Исторический контейнер
`hub-postgres` не считать источником текущего журнала. При снепшоте сверить
привязки процессов и mounts, не извлекая учётные данные в репозиторий.

VM113 выбран для репетиции науки, поскольку на нём ранее проверяли установку
и откат 0.15.28. 24 ноября проверена конфигурация и запущена только VM113.
У неё нет сетевого адаптера и проброса GPU. Гостевой агент отвечает.
Docker 29.9.0 доступен, работающих контейнеров при замере не было.
VM130 сохраняется как отдельный рецептурный стенд.

| Показатель | Результат |
| --- | --- |
| VM113 CPU и RAM | 2 vCPU, 3915 MiB видит гость, 3136 MiB доступно до запуска стека |
| VM113 диск Docker и ОС | 5,4 GiB свободно, раздел заполнен на 96% |
| Proxmox после запуска VM113 | 3877 MiB доступной RAM, swap отсутствует |
| VM112 для сравнения | Только работающие контейнеры использовали около 2,8 GiB. В целом гость использовал 5220 MiB RAM и 1421 MiB swap |

VM113 в текущей конфигурации не проходит оценку вместимости. После базовых
контейнеров практически не останется RAM на редакцию, браузер и службы
проверки. Дисковый запас не покрывает развёртывание и откат с запасом 25%.
Локальный модельный стек потребует отдельных ресурсов, включая GPU для
медиапрофиля. Замеры сделаны без нагрузочного запуска. Они обосновывают
отказ от полного развёртывания на этой конфигурации, но не определяют
точный размер будущего стенда. VM113 оставлена запущенной и изолированной.
Шлюз E0 по ресурсам не пройден, E1 не начат.

После штатной остановки VM112 на Proxmox доступно 15 797 MiB RAM и около
92 GiB в local-zfs. VM113 сохранила прежнюю конфигурацию. Для повторного
замера добавлен [check-capacity.py](../scripts/check-capacity.py). Скрипт
сравнивает доступные ресурсы гостя с заданным бюджетом и запасом 25%.
Пробный бюджет взят из снимка VM112: 5220 MiB занятой RAM и 27 GiB данных.
Это ориентиры для репетиции с сопоставимым объёмом, без учёта пиков, новых
образов и весов моделей. Для синтетического набора бюджет диска считается отдельно.

На VM113 проверка вернула код 1: доступно 2967 MiB RAM при пороге 6525 MiB
и 5448 MiB на томе Docker при пороге 34 560 MiB. Для повторной проверки
предлагается временно выделить VM113 12 GiB RAM и отдельный тестовый том 50 GiB.
Размер выбран для контейнерного эквивалента редакции с отдельными модельными
узлами. Подтверждение вместимости требует повторного замера с новым томом
и проверки, что резерв RAM покрывает одновременный запуск VM112 при необходимости.

24 ноября VM113 получила 12 GiB RAM и отдельный 50 GiB том `scsi2`.
Новый том опознан по серийному номеру и смонтирован в `/srv/max-postiz-e1`.
Повторная проверка вернула код 0: 11 114 MiB доступной RAM при пороге
6525 MiB и 50 072 MiB места при пороге 34 560 MiB. Ресурсное условие E0
для начала E1 выполнено на бюджете редакции. Проверка под нагрузкой
и одновременный запуск VM112 в этот замер не входили. VM112 осталась выключенной.
Начат [E1](../deployment/e1/README.md).
Локальный Docker Desktop на момент E0 не отвечает. На VM112 ничего не
разворачивать. Тестовые данные E1 должны быть синтетическими или проверенной
копией со снятым правом отправки и запрещённым внешним трафиком.

Импортирован [рецептурный контракт v1](../contracts/recipes-v1/specs/integration/README.md)
с прежними ID, схемами, реестром S01–S42 и историческими документами.
Штатный проверяющий скрипт подтвердил 42 роли, 281 схему и 68 HTTP-операций.
Это проверка спецификации, работа контейнеров остаётся для следующего этапа.

## E5. Рецептурный нормализатор C07

26 ноября 2026, Europe/Moscow. Новая pure-функция реализует первую вычислительную
часть S08 по контракту C07; существующий научный конвейер не меняется.

| Компонент | Режим | Исходник и SHA-256 | Целевая роль и контракт | Проверка |
| --- | --- | --- | --- | --- |
| Recipe unit conversion | new | Контракт `S08-normalizer.md`: `c6cd821945b3e0fc479b5bbe61d8f8598449d42c69e6e6062cc75dfe3ac709e0`; source 0.15.28 `translation.py`: `d9dc64056ae09e0ca5eeeb66ec235c72e35524f629f0e27f9077dff97eebaa98`, `editorial.py`: `b33dcf63ceaafa6258661eb5c5dedec9448119dc40be46e6d79da2a8485fd10b` | C07 pure Decimal normalizer, exact F→C ratio. V1 rules preserved; v2 adds explicitly labeled U.S./imperial/metric measures with official snapshot SHA pins. C05 stores and signs/verifies retention pins for both rules and exact output/conversion-map assets, with source asset provenance. Generic cup/oz stay ambiguous. | 18 C07/C05 synthetic tests; output validates against `PrepNormalizeOutput`, rules/map receipts read back, replay returns the same map asset, and pin signature verifies. Density standards/corpus and VM acceptance remain open. |

Дополнительно добавлен `profiles/recipe_portion_scale.py` — pure
`RecipePortionScale/v1` над тем же pinned C02 Recipe schema. `Decimal` ratio
масштабирует servings и только структурированные количества; в conversion map
записываются numerator/denominator, округление и source asset. Единицы, шаги,
температуры, права и media остаются неизменны; при unstructured quantity whole
result блокируется. 12 synthetic tests прошли и модуль добавлен в exact 0.15.28
normalizer image. Пока это не отдельный C04 task type и worker не диспетчеризует
его; плотность/volume→mass, recipe corpus и VM acceptance не закрыты.

26 ноября добавлен `profiles/recipe_task_contract.py`: он проверяет SHA
закреплённого `schemas.json` и целиком валидирует C07-вход до первой C05-записи,
а вычисленный результат — до сохранения conversion map. Активный C04 claim
проверяется по схеме и cross-field связям job/operation/input hash/resource/
queue epoch/revision. Ошибки сводятся к стабильным кодам без утечки payload.
13 C07/C05 синтетических тестов прошли до worker wiring. Текущий S08 worker
проверяет claim, коммитит Recipe/workflow и continuation outbox одной C03
командой, затем завершает тот же C04 claim. При C03 lost ACK сверяется command
receipt, а C04 `finishing` только наблюдается. Runtime recovery журналирует
стабильный claim request ID. Десять orchestration tests используют fake C03/C04
clients; три static packaging tests проверяют состав image и настройки изоляции.
Пятьдесят focused C07/S08/Recept tests прошли, но не доказывают реальную
транзакцию, конкуренцию или взаимодействие сервисов.

Образный wrapper `profiles/Dockerfile.normalizer` переиспользует точную базу
`max-postiz-editorial-e1:0.15.28`; Compose подключает worker к заранее созданной
external network. Оператор обязан обеспечить, что эта сеть internal и содержит
только S03/S04/S06; Compose сам это не проверяет. Секреты подключаются только
файлами, claim journal — отдельным volume. В Compose добавлены healthcheck и
loopback-only health endpoints; локальные fake tests проверяют read-only C03/C04
readiness probe с fail-closed поведением. `docker compose config` и YAML
проверены. Сам образ не собран: локальный Docker daemon отсутствует,
VM113 недоступна. Не подтверждены digest образа, network isolation, readiness
на работающем контейнере (полные config hashes/self-check ещё не реализованы),
живые C03/C04/S06, concurrent claims, recipe corpus и A→B→A. Хеши всех новых
worker/runtime файлов и контрактных входов записаны в машинном
[`reuse-manifest.json`](reuse-manifest.json).

Пакет snapshots NIST HB44-2026, UK SI 1995/1804 и NSW Health metric-cup
сохранён только в игнорируемом `data/platform-e5/unit-sources/`. SHA каждого
снимка закреплён в `recipe_conversion_rules_v2.json` и `reuse-manifest.json`;
проверка локальных байтов совпала. Прежний URL Australian Bureau of Statistics
на дату проверки перенаправил на главную страницу и в v2 evidence не используется.

## E1/E5. Внутренний Recept HTTP transport

26 ноября 2026, Europe/Moscow. Добавлен `profiles/recept_http.py`: новый
контрактный клиент адаптирует HTTPX lifecycle из точного исходника 0.15.28
`src/max_postiz_agent/adapters.py` (SHA-256
`a88fee2cf5460317116dca09252db86dc31bf9d07e933d1190efe1e056baac68`). Слой
маршрутизирует операцию к service provider, ограничивает её одновременными
allowlist caller role и `ROLE_HANDOFFS`, валидирует request/response через
закреплённые JSON Schemas и сверяет SHA исходных contract artifacts. Credentials
передаются только через Bearer header; env proxy и redirects отключены.

При потере ответа, 3xx или невалидном 2xx после write клиент выдаёт
`REMOTE_WRITE_OUTCOME_UNKNOWN` и не повторяет POST. Это только транспортный
примитив с synthetic `httpx.MockTransport`; он не является реализацией серверов
C03/C04/C05 и не доказывает работу VM или доставку. `test_recept_http.py` проверяет
заголовки, provider route, role/schema rejection, pins, redaction error details
и отсутствие повторов.

### E5/C05. Адаптер к S06 Artifact Store

`profiles/recept_asset_store.py` реализует узкий интерфейс, который уже использует
`C05RecipeRulesAdapter`: begin, write-chunk, finalize, head, read-chunk и pin
переводятся в соответствующие S06 operations. Авторизация остаётся identity
service-token; локальные `principal`, signer и key ID не попадают в тело HTTP.
Подпись выпускает S06 и независимо проверяет прежний C05 adapter. Синтетический
S06-through-C05 прогон дважды прошёл загрузку и повторное закрепление; runtime
S06, Docker и VM acceptance остаются незакрытыми.

### E5. Recept contract 1.1.0

26 ноября обнаружено, что `advance-workflow` требует `workflow_id`, но прежний
`TaskEnvelope` его не передавал, а C03 workflow record не связывает ID с
Recipe. Вместо вывода ID по соглашению envelope `normalize` и `translate`
теперь требуют явный `workflow_id`; он входит в canonical `input_hash`, а
PIPELINE требует S02 сохранять его при продолжении. OpenAPI package version поднята до 1.1.0;
header major остаётся `1`, клиенты отвергают прежний digest. SHA обеих редакций
сохранены в [recipes-contract-revisions.json](recipes-contract-revisions.json).
Контрактный checker подтвердил прежний состав интерфейса (42 роли, 281 схему,
68 HTTP-операций); vectors и Recept client проверяют новый digest. Это изменение
ещё не развёрнуто на VM113 и не доказывает C03/C04 runtime.
E5/A09 дополнительно подключает закреплённый `RecipePortionScale/v1` к штатной
C07 `normalize` задаче через необязательный `target_servings`. Точная схема,
компоновка conversion map и проверки отдельно записаны в актуальной source-hash
таблице `reuse-manifest.json`; прежние политики и результаты не переоцениваются.

### E5/S08. VM113 image build and offline smoke

26 ноября 2026, Europe/Moscow. Из проверенной версии ветки собран отдельный
`max-postiz-recipe-normalizer-e5:0.15.28-6c101d6` поверх точного E1 image
0.15.28. Результат и база закреплены Docker image IDs; build повторён без сети,
ID остался прежним. Изолированный контейнер проверил версию пакета и синтетический
C07 через C05: точные порции, ratio map и одну следующую Recipe revision.
Команды, ресурсный снимок и границы доказательства: [deployment/e5/README.md](../deployment/e5/README.md).
Полный S03/S04/S06, PostgreSQL claims/CAS, translation/QA, readiness и Compose
ещё не подтверждены. VM112 остановлена; host-сервисы VM113 не менялись.

Read-only inventory VM113 через Proxmox/QGA после сборки подтвердил отсутствие
работающих контейнеров и локальных отдельных образов S03/S04/S06. На Docker
томе 98 GiB свободно, на системном разделе 5.3 GiB; PostgreSQL 16.15 image уже
есть. C03/C04/S06 runtime acceptance может начаться только после реализации и
сборки их настоящих entrypoints на exact 0.15.28 base. Состояние VM и контейнеров
не менялось.

### E5/C05. Запускаемый S06 HTTP service

`profiles/artifact_store_service.py` оборачивает готовые `VolumeAssetStore` и
`artifact_store_api.py`, не создавая второе хранилище. Входные операции
проверяются по закреплённым ROLE_HANDOFFS/OpenAPI/schema hashes, service role и
caller allowlist; токены хранятся только в виде SHA-256, права чтения/записи
ограничены известными C05 scopes. Pin выпускается отдельным Ed25519 signer.
Точный E1 image 0.15.28 закреплён в Dockerfile; Compose использует только
internal Recept network и private volumes/secrets. Unit HTTP auth, contract
datetime и прежние C05/S08-adapter regressions: 23 passed.

На VM113 предварительный service image прошёл health probe. Первая попытка C05
begin завершилась для клиента unknown; точный `inspect-upload` и SQLite read-only
показали одну staging запись с `next_offset=0`, asset count 0. Сохранены данные
и runtime report; отправки не было. Причиной стало отличие контрактного UTC `Z`
от прежнего store `+00:00`; формат исправлен в коде. Нужны rebuild и повторная
сквозная acceptance. Статический hash allowlist пока тестовый provisioner, не
C14 identity; object-store, retention authorization, restore и S03/S04 runtime
остаются открытыми.

### E5/C05. Post-fix S06 HTTP acceptance

После фикса UTC `Z` post-fix S06 image собран на VM113 с exact base ID
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`;
image ID — `sha256:7e1268866a9f5f0916a618012a138438997515554eb2485813724f971bbec2de`.
Повторный offline build сохранил ID. Изолированный S08 client по internal Docker
network выполнил настоящий HTTP C05 upload/finalize/pin/readback; bytes SHA,
Ed25519 pin и idempotent repeat совпали. Это закрывает S06 HTTP vertical slice,
но не полный C04/C03 workflow и не S03/S04/PostgreSQL runtime.

### E5/S03. PostgreSQL state-store vertical slice

Реализация использует контрактные ROLE_HANDOFFS/OpenAPI/schemas `recipes-v1`
и runtime-библиотеки из закреплённого пакета 0.15.28 (FastAPI, psycopg,
jsonschema). PostgreSQL schema и HTTP service entrypoint новые; ORM/очереди
старого научного article pipeline не переносились, поскольку их модель данных и
эффекты не соответствуют рецептурному C03 контракту. На VM113 exact-base image
прошёл миграцию v1 и синтетический CAS/idempotency/read/audit smoke. Затем на
VM113 проверена S02 `state.ack_outbox`: exact repeat возвращает исходную квитанцию,
другой input конфликтует, S01 получает 403. Следом реализованы durable
bind/inspect/renew/revoke claims: fence monotonicity, resource/job-epoch
serialization, expiry, stale revoke barrier и claim event ledger прошли VM113
PostgreSQL acceptance в ранее зафиксированном runtime snapshot. В тот момент были
доступны 12/18 HTTP операций, readiness была `503 S03_INCOMPLETE`, а service writes
оставались fail closed. Это историческая runtime запись; она не описывает последующие
source changes. См. evidence и ограничения в `deployment/e5/README.md`.

### C03 effect ledger — current source status 26 ноября 2026

Source dispatcher теперь покрывает 18/18 C03 операций. Schema v4 содержит durable
effect allowance/event ledger; `begin/use/inspect`, HMAC одноразовый permit,
`inspect_job_effects` с scope-bound HMAC cursor, executor-bound `record_effect`,
late evidence без отката и `reconcile_effect` после прекращения исходного claim.
Контракт 1.3.0 закрепляет optional strict `effect_plan` в parent hash; неизменённый
1.2.0 сохранён в `contracts/recipes-v1.2.0/`. Профильный source/unit suite: 337 passed;
11 DB tests skipped без выделенных DSN. Machine manifest содержит текущие hashes и
идентификаторы контрактных ревизий. PostgreSQL v4 runtime/VM113 rollout и S02/S04
producer/relay/job-api wiring остаются открыты; runtime readiness не заявляется.

`profiles/effect_executor.py` разделяет principals: S21 `begin_planned_effect` выдаёт
permit из exact active claim/effect_plan; S23 executor через свой pinned
`ReceptHTTPClient` сверяет его с prepared `state.inspect_effect` и resource fence,
consume-ит, вызывает callback один раз и фиксирует результат. Spent/unknown
begin/use/inspect не запускают callback; ошибка/timeout становится `unknown`,
а неизвестная запись результата запрещает повтор. Синтетические contract tests
проверяют S21 begin и S23 inspect/use/record отдельно. Helper ещё не подключён к
S21→S22→S23 service relay,
поэтому внешние workers пока не исполняют этот путь автоматически.

Contract gap закрыт на уровне исходного интерфейса аддитивной версией `recipes-v1`
1.3.0: строгий `TaskEnvelope.effect_plan` закрепляет точный план и входит в parent
input hash. Исходный 1.2.0 пакет сохранён неизменным в `contracts/recipes-v1.2.0/`.
Сервисы сверяют новый digest и schema. Synthetic fixture пока не прошёл PostgreSQL
acceptance; producer/relay/job-api wiring и VM113 schema v4 rollout остаются открыты,
поэтому live workflow не подтверждён и внешние эффекты не разрешены.


## S23 HTTP executor ingress

Добавлен `profiles/max_browser_service.py`: контрактный FastAPI `/v1/max-browser/send`,
S22 service credential hash gate, schema validation, body limit, exact snapshot hash и
target lease binding. `EffectBoundMaxBrowserSend` использует C03 inspect/use/record и
обязательный pre-click guard до переданного native callback; expiry lease и permit проверяется
также повторно после consume. Synthetic tests проверяют валидацию входа/receipt,
hash/guard отказы и истечение срока между preflight и callback. Source/runtime
сборка ещё не подключает 0.15.28 `BrowserMax`, S22 relay или browser profile.

## S22 relay к S23 — source-only, 26 ноября 2026

Добавлены `profiles/max_bridge_relay.py`, `Dockerfile.max-bridge` и
`compose.max-bridge.yaml`. S22 проверяет токен по hash, точный caller/ingress,
Recept contract и schema, затем передаёт S23 только поля effect request. На
сетевую/протокольную неопределённость возвращает `unknown` с reconcile и не
повторяет POST. Переработка `recept_http.py` разрешает contract operation с
`x-effect=external` и относит его сетевые ошибки, некорректные успешные ответы,
5xx и redirect к неизвестному результату.

Синтетический relay/client suite: 12 passed; Ruff clean; Compose config
`--quiet` прошёл. Образ использует только base image с версией приложения
0.15.28 и не публикует порт на host. Docker build, VM113 runtime, реальные
Postiz/S23 связи и любые отправки не проверялись; network membership и локальные
secret files остаются эксплуатационными предусловиями. Hashes добавлены в
machine manifest.

Follow-up 26 ноября: сквозной синтетический вызов S21 caller→S22→S23 добавлен
в `test_max_bridge_relay.py`; он проходит S23 auth/schema, fake C03
inspect/use/record и делает ровно один fake native callback. Общий S22/Recept
suite теперь `13 passed`; full profiles + portable E2 `441 passed`, 11 DB skips.
Это подтверждение только mock transport path.

## S23 контейнерный runtime — source-only, 26 ноября 2026

`profiles/max_browser_entry.py` собирает установленный `BrowserNativeAdapter`
только через `from_installed_01528`, две отдельные роли contract client S23→S03
и S23→S06, C05 image/evidence bridge и `EffectBoundMaxBrowserSend`. Credentials
принимаются только в форме token hashes; outbound tokens читаются из отдельных
secret files. `Dockerfile.max-browser` и `compose.max-browser.yaml` закрепляют
приложение 0.15.28, запускают UID 10001, не публикуют host port, сохраняют
browser state в отдельном named volume и присоединяют сервис только к трём
заранее созданным сетям. Offline initializer с единственной `CHOWN` capability
подготавливает owner volume до старта UID 10001. Динамический внешний egress MAX
намеренно не разрешён.

Runtime wiring тестирует только health startup на синтетических secret files,
без вызова browser callback; startup/assets/effect/S23/S22 focused tests: 36 passed.
Profiles + portable E2 suite: 443 passed, 11 PostgreSQL skips; Ruff clean; Compose
`config --quiet` прошёл. Образ не собран и VM113 не обновлялась; для запуска всё
ещё нужны отдельные C03/C05 credentials, точный проектный config и последующий
сетевой/browser acceptance без реальной отправки.

## E0 повторная проверка exact 0.15.28 и VM inventory — 26 ноября 2026

Изолированный исходный snapshot `data/platform-e0/build-source-20261125` и
установленный wheel проверены полным `scripts/check.py`; пакет, импортируемый
модуль и wheel metadata закреплены на 0.15.28. Прогон завершился кодом 0:
8 462 passed, 216 skipped, 0 failed из 8 678 тестов; все стадии check.py, включая
installed-wheel, lint, format, JavaScript, browser и diff, прошли. В числе skip:
Linux-only/POSIX проверки на Windows, недоступные Windows symlink privileges и
PostgreSQL сценарии без `TEST_DATABASE_URL`. Это локальная проверка, не runtime
на VM113, Docker acceptance, БД acceptance или live интеграция.

Read-only Proxmox UI подтвердил VM113 `running` с 12 GiB RAM и VM112 `stopped`.
VM113 показывает только `172.18.0.1` и `172.19.0.1`; оба прямых SSH соединения
к порту 22 завершились timeout. В примечании клона указано отсутствие NIC.
QEMU Guest Agent включён, API read-only `agent/info` сообщает версию 8.2.2 и
поддержку `guest-exec`/`guest-exec-status`; команда внутрь гостя не передана,
поэтому версия приложения и состояние runtime внутри VM113 не подтверждены.
NIC, host routes/firewall, VM112 и рабочие серверы не изменялись; внешних
отправок не выполнялось. Docker daemon на Windows недоступен.

### QEMU Guest Agent command-path follow-up — 26 ноября 2026

Через Proxmox root shell read-only `qm agent 113 ping` и `get-osinfo` выполнены;
гость сообщил Ubuntu 24.04.5 LTS. `qm guest exec 113 -- /bin/echo QGA_OK`
вернул exit code 0. Проверка `/usr/bin/python3` на distribution/module
`max-postiz-agent` завершилась `ModuleNotFoundError: max_postiz_agent`; это
подтверждает только отсутствие приложения в системном Python, но не проверяет
отдельные venv/container runtime. Следовательно, гостевой канал QGA работает,
однако точный installed/source runtime 0.15.28 на VM113 ещё не установлен и
VM acceptance tests не запускались. SSH остаётся недоступен при отсутствии NIC.
Остановленная диагностическая инвентаризация завершилась до подтверждения нужной
версии; последующая проверка показала, что её PID уже отсутствовал. Файлы, пакеты,
NIC, host network и VM112 не менялись; внешних эффектов нет.

## Exact E1 image smoke на VM113 — 26 ноября 2026

Внутри VM113 проверен закреплённый образ `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`. `pip show`, импорт установленного модуля и `__version__` подтвердили `max-postiz-agent 0.15.28`; `docker image inspect` подтвердил штатный entrypoint `/opt/venv/bin/editorial-agent`, CMD `--help`, UID/GID `10001:10001`. Нативный `editorial-agent --help` завершился кодом 0.

Проверка контейнера выполнялась с `--pull=never`, `--network none`, `--read-only`, tmpfs только для `/tmp`, лимитами памяти/CPU/PID, `no-new-privileges` и без capabilities. Никакие команды сервиса, БД, миграции, восстановления или отправки не запускались. Это подтверждает только базовый E1 image/runtime smoke на VM113, не сборку/приёмку платформенных образов, Compose, БД, моделей или API. SSH остаётся недоступен; использовался QEMU Guest Agent. VM112 и рабочие серверы не менялись.

## NEWS update review — 27 November 2026

The E4 NEWS planner now builds a deterministic `news-update-review-v1` proposal
for exact-identity revisions. It binds the event, prior observation IDs and
hashes, current observation snapshot, changed fields, profile digest, and
freshness evidence. `updated_at` is validated and used for freshness when
present; older source versions and expired updates cannot be presented as fresh.
Conflicts and ambiguous identity remain blocked. The proposal requires editor
review and explanation and is never eligible for preparation or publication.
This extends project-authored NEWS logic; the existing 0.15.28 source adapters
and append-only store remain unchanged. Focused offline suite: 61 passed, 6
PostgreSQL cases skipped without `EDITORIAL_NEWS_TEST_DSN`; first full profiles
suite reported 423 passed, 14 skipped, 1 failed due to an outdated reuse-manifest
hash, which has been corrected; full rerun pending. Ruff and compileall passed.
No VM, DB, external transport, or publisher was used.

## NEWS review hardening follow-up — 27 November 2026

Review fixes now prevent first-seen old articles from using a recent `updated_at`
to enter preparation, including the default clock path used by the store. Update
watermarks use exact-identity history only; prior snapshots are recomputed and
checked against stored observation and text hashes. The cross-source fixture now
uses valid timestamps. TTL boundary tests cover exactly 7200 seconds as current
and 7201 seconds as retrospective-only. Exact 0.15.28 profiles suite: 430 passed,
14 PostgreSQL cases skipped, 1 existing Starlette/httpx deprecation warning;
focused NEWS suite: 67 passed, 6 PostgreSQL skips; Ruff and compileall passed.
The previous transient manifest-hash failure was resolved by updating the
current-source hashes. No database, VM, publisher, or external transport ran.

## NEWS three-source acceptance — 27 November 2026

Added a single offline A07 regression through the pure planner: three distinct
publisher observations share one event, an exact-source update links all prior
observations, and the same update after the 7,200-second TTL is retrospective
only and never eligible for preparation or fresh publication. No source fetch,
PostgreSQL, publisher, or transport is invoked. NEWS suite: 68 passed, 6
PostgreSQL skips; complete exact 0.15.28 profiles suite: 431 passed, 14 skipped,
1 existing deprecation warning. Ruff, compileall and the updated source-hash
check pass. Full E4 acceptance still requires PostgreSQL and isolated Compose
runtime evidence.

## E6 finance historical preview — 27 November 2026

Added a pure adapter over the existing `finance_batch` validator and
`finance_bulletin` renderer. It requires an exact batch digest and instance,
rejects non-historical facts and a preview clock earlier than batch receipt,
and binds batch, policy, fact IDs, conflicts, rights and source content hashes
into an evidence digest. It always returns `historical_review` with
`publishable=false`; it has no DB/provider/approval/transport dependency. Synthetic
coverage includes conflicting values, stale/non-current labels, provenance
mutation, policy mutation, reversed input order (render stable while exact batch
receipt changes), malformed digest, duplicate IDs, invalid scope/clock and
1024-fact overflow. Focused finance tests: 26 passed. Full-suite result recorded
in CHANGELOG after final exact-0.15.28 run. PostgreSQL/provider/runtime acceptance
for E6 remains open.

## NEWS docstring maintenance — 27 November 2026

Updated Russian documentation on NEWS canonicalization, candidate gates,
event clustering, exact update lineage and the no-preparation/no-publication
boundary. These are comments only; focused tests, Ruff, compileall and diff check
passed on the pinned 0.15.28 environment. No runtime or external state changed.

## E6 validation matrix follow-up — 27 November 2026

Clarified that an empty instrument/metric selector is the existing renderer's
intentional wildcard; the rejection test now explicitly names a policy with no
matching facts. Added malformed digest syntax cases and repeated verification:
focused finance suite: 28 passed; complete exact 0.15.28 profiles suite: 445
passed, 14 PostgreSQL skips and 1 existing warning. The preview remains limited
to synthetic historical facts and never publishable.

## E5 README reconciliation — 27 November 2026

Corrected the recipe profile README: the C04 `normalize` path does dispatch the
existing `RecipePortionScale/v1` through `C05RecipeRulesAdapter` when
`target_servings` is present, and the S08/C03 workflow retains the scale evidence
for review. The helper continues to reject unstructured quantities and never
infers density. Verification: `test_recipe_portion_scale.py`,
`test_recipe_rules_asset.py`, and the S08 portion-scale claim/commit scenario —
22 passed on exact 0.15.28. This reconciles docs to the already tested behavior;
it does not establish full C03/C04 database or Docker runtime acceptance.

## E6 batch time-order hardening — 27 November 2026

Historical preview now also requires every fact's normalized `received_at` to
be no later than the batch `checked_at`. The validator already guarantees both
values are timezone-aware; the comparison uses absolute instants and permits an
equal boundary. A regression case rejects a fact received 30 minutes after its
batch check time. Focused finance tests: 28 passed; full exact 0.15.28 profiles
suite: 445 passed, 14 PostgreSQL skips, 1 existing deprecation warning. Code
review found no issue; no database/provider/runtime or external transport ran.

## E0. Exact 0.15.28 baseline replay — 27 ноября 2026

The pinned source snapshot `data/platform-e0/build-source-20261125` was checked
with its isolated Python 3.12.0 virtual environment using the canonical
`scripts/check.py`. Environment/dependency checks, installed-wheel provenance,
lint, formatting, JavaScript, isolated Chromium startup, full pytest and diff
check all passed. Pytest: 8,462 passed, 216 skipped, 0 failed/errors, one warning.
Skips cover Linux/POSIX-only cases on Windows and PostgreSQL cases without an
explicit disposable DSN. This verifies the exact 0.15.28 baseline regression
suite, not platform Docker/VM, DB acceptance, or live services.

## E7 strict Comfy image pin verifier — 27 November 2026

Added a concrete verifier that binds the complete canonical workflow graph, one
connected image output, selected checkpoint, and streamed SHA-256 of the model
artifact. It rejects duplicate-key pin JSON, symlinks, and model paths outside
the configured root; checkpoint loader value must exactly resolve to the pinned
file below `models/checkpoints`. Reuse hashes for this role are recorded in
the manifest; only the loader's actual `ckpt_name` input is accepted.
The only imported upstream primitive is the exact 0.15.28
`config.fingerprint`. Ruff passed; focused verifier+runner tests: 14 passed;
profiles+E8: 524 passed, 15 PostgreSQL DSN skips, 1 warning. The verifier uses
synthetic pins only. No approved production model/workflow, runtime wiring, DB,
Docker, VM113, or live inference acceptance is established.

## E3 pinned native Postiz profiles build — 27 November 2026

The profiles route now uses the fresh upstream Postiz 2.25.1 image recipe and
the existing hash-pinned UI/BFF patch. The official tag source was fetched into
ignored local data and all 13 upstream pins matched after UTF-8 LF normalization.
The profile page/panel are explicit Docker build inputs; seven local BFF/UI
sources are pinned in `deployment/postiz-max/editorial-manifest.json`, and patch
application checks them before writing. Agent API/worker reuse remains exact
0.15.28. Production recipe suite: 23 passed; overlay/BFF contract and type suite:
104 passed. Docker daemon was unavailable, so image build, VM113 and browser
acceptance remain open.

## E3 disposable Postiz uploads volumes — 27 November 2026

| Component | Mode | Source and SHA-256 | Contract | Verification |
| --- | --- | --- | --- | --- |
| Per-profile uploads volume fixture | adapt, test-only | `deployment/e3/compose.uploads-fixture.yaml`: `be171cb8a52601308404dbfd5598e7302591f602c43d0068215f1247e69f1703`; `check_stack_isolation.py`: `8f91e5d38d598189b5625624e60107308300a5f1844b663d119b02ee469c5d25`; `test_stack_isolation.py`: `5915f9cf931c49b99f169dae035385a392da44bf28f94160315e2d6e7da23405` | The E3 test-only overlay replaces `/uploads` tmpfs with one explicitly named `nocopy` Docker volume per Postiz Compose project. Owner labels and volume identity are checked by A04. E1 disposable Compose remains unchanged. | Exact 0.15.28 local contract tests: 5 passed. VM113 recreated only four E3 Postiz services; synthetic markers survived recreate, 12 cross-profile marker reads were absent, profile revisions matched and A04 checked 28 services/13 internal networks. Upload volume backup/restore and HTTP browser upload are separate checks. |

## E4 NEWS poll concurrency adaptation — 28 November 2026

The existing VM113 synthetic replay used the exact 0.15.28 worker image and
recorded all 1,000 observations, but only 890 arrived within 120 seconds
(p95 163.985 seconds), below the 950-item target. `news_poll_runner.py` now
adapts the existing per-source worker into a bounded profile-level pool; each
task still uses its own HTTP client and DB connection, the source advisory lock,
activation reread and atomic PostgreSQL cursor/poll commit. The profile schema
allows optional `freshness.poll_concurrency` from 1 to 16; absent value remains
1. Only the isolated single-host replay fixture requests 8 workers. The exact
source hashes are in `reuse-manifest.json`. The first replay after parallelizing
the fixture completed in 16.16 seconds p95 but recorded 980/1,000 items: two
concurrent captures of identical license bytes exposed a C05 same-operation
finalization race. `C05RawAssetAdapter` now reconciles `ACCESS_DENIED` only when
the same owner, operation and exact spec are durably finalized; unfinished work
still fails. The fixture backlog is also sized above its eight workers. A
deterministic test covers peer finalization. Exact 0.15.28 local focused tests
pass (146 passed, six PostgreSQL checks skipped without a disposable DSN); a
1,200-call same-content concurrency stress passed after the adapter change. The
worker now includes `source_id` on failed poll receipts and exposes only the
exception class when no stable error code exists, never the exception message.
The corrected exact-0.15.28 VM113 image
`sha256:5499ae1e5bdff425b6062d665a4ed9b30ce2b1b2e8ff6553a57221faf5ab5e0e`
passed the replay: 100 sources/cursors, 1,000 received/distinct/accepted
observations, all 1,000 within 120 seconds, p95 20.062 seconds. This accepts
the synthetic throughput replay; mixed four-profile A22 and full E4 acceptance
remain open.

### E4 exact source URL guard — 28 November 2026

The 0.15.28 NEWS polling adapter records each requested/final URL pair, including
responses without a body. A redirect away from the registered source URL is
rejected as `SOURCE_URL_CHANGED`; 200 response bytes retain their C05 receipt as
unknown evidence, and neither candidates nor cursor are committed. A 304 reached
through such a redirect is rejected too. License redirects retain the specific
`SOURCE_LICENSE_URL_CHANGED` cause. Exact-wheel worker tests cover public source
redirects returning 200/304 and a 429 on page two after page one was captured.
The 17-test worker suite passed; the combined worker, raw-capture, source-matrix,
and exact collector checks passed (45 tests total). Ruff, `py_compile`, and
`git diff --check` passed, and current source/test hashes were synchronized in
the machine reuse manifest. PostgreSQL worker acceptance, Docker runtime and VM113 replay remain outstanding;
the active D12 window was not changed.

### E4 NEWS durable pause fence — 28 November 2026

The exact 0.15.28 runner now creates a durable control-plane poll lease before
fetch. It carries instance, source, profile/activation revisions and `poll_id`.
The runner closes the lease only after the enclosing NEWS connection context
commits; if that context reports an unknown outcome, the lease remains active.
Pause requests first record `pause_pending`, block new leases, and become `paused`
only in the same control transaction that closes the final lease. Lease and pause
events are append-only, active IDs are exposed for reconciliation, and no TTL
clears unknown work. A short advisory fence remains around the final activation
read/NEWS write, while network fetch and C05 capture remain outside it. The
explicit control schema migration is pinned v3→v4 and grants the new RLS-scoped
tables to already registered per-instance roles. Synthetic tests prove the runner
does not close a lease when NEWS connection commit is unknown and check pause
pending/lease transitions in an optional PostgreSQL integration test. The exact
0.15.28 focused suite passed (42 passed; 11 PostgreSQL tests skipped because test
DSNs are unavailable); Ruff and `py_compile` passed. Docker is not available in
this environment; VM113 remains reserved by D12, and no external sends occurred.

## E5/S07. Bounded recipe JSON-LD parser — 28 November 2026

Added `profiles/recipe_jsonld_parser.py` as a network-free extraction boundary
for HTML already fetched by a future source adapter. It reuses the repository's
existing BeautifulSoup dependency and keeps the exact C02 ingredient/step shape;
it does not claim a complete `Recipe` or `PrepCollectedCandidate`. Parsing is
bounded by byte/script/item/depth limits and accepts only exact Schema.org type
IRIs or short/compact types whose locally resolved context binds them to
Schema.org. Rights, terms, C05 original/extraction persistence, source identity,
cursor CAS, media permissions, and candidate readiness stay outside this
module. The 15 focused 0.15.28-environment tests exercise synthetic content and
validate emitted ingredient/step objects against the pinned recipes-v1.2.0 C02
schemas; they do not constitute live S07 acceptance or permit source collection.

## E5/S07 addendum. C02 candidate preview boundary — 28 November 2026

`profiles/recipe_candidate_preview.py` maps the parser's fixed
`parsed_unverified` result to the recipes-v1.2.0 `PrepCollectedCandidate` shape
only when the caller supplies original HTML, serialized extraction and terms
bytes with matching AssetRef hashes. It creates deterministic source/recipe/
content/dedup identities and sets text rights to `unverified`; source policy,
media and C05 receipt verification, workflow readiness and cursor commit remain
false. A local SHA match is not an artifact-store receipt or a license decision.
Synthetic candidate tests validate the assembled object against the pinned C02
schema; this adapter does not fetch, persist or make any candidate publishable.

Follow-up hardening replays the exact supported parser over the original bytes
and requires the reproduced extraction to match the supplied extraction JSON;
an arbitrary but correctly hashed original can no longer be paired with another
page's parsed content. The parser version is exact, not merely a syntactically
valid ID. Nested ingredient/step/equipment/servings/duration fields are bounded
and checked against the C02 shape before candidate construction. Synthetic
regressions cover original/extraction mismatch and altered nested fields.

The preview also caps original HTML at 2,000,000 bytes and extraction/terms
artifacts at 8 MiB before hashing or JSON decoding. Oversized values are rejected
with stable bounded-input errors; synthetic tests exercise each large artifact
path. These local bounds do not replace the source-specific C06 response budget.

## E5/S07 addendum. Cursor eligibility planner — 28 November 2026

`profiles/recipe_cursor_planner.py` is a project-authored, deterministic planner
over caller-supplied batch, cursor/claim, terms and receipt observations. It
checks page accounting and exact AssetRef coverage, preserves stored candidate
IDs and duplicate identity, requires a typed skip code/evidence list, and returns
only `planned_not_committed` or `blocked`. Declared page item count must equal
the accounted outcomes plus the explicit unprocessed count. Repeated stored
candidate IDs or hashes are rejected to keep the proposed C02 identity unique.
Its receipt/claim inputs are not authenticated; it does not persist C05, execute
C06 cursor CAS, resolve rights, or make a candidate ready. Synthetic planner
tests do not constitute source, C05, C06, Docker, or VM acceptance.

## E5 rights evidence hardening — 28 November 2026

Media evidence now binds `observed_in_original` to the pinned proof statement;
an assertion cannot be changed from false to true without invalidating that
proof. C05 read-back checks exact byte count, total size, offset, per-chunk SHA,
EOF, Base64 and whole-object SHA. Failed reads remain unavailable and do not
produce an `evidence_checked` decision. Current-terms input shape is checked
before item decisions. Exact 0.15.28 tests cover boolean tampering, malformed
chunk metadata/Base64 and unavailable transport. The current publication route
still rejects media; this only hardens the preparation-side rights evaluator.

## E8 NEWS RU rejected-language fixture — 28 ноября 2026

The exact 0.15.28 synthetic NEWS RU feed now includes a Russian candidate plus
English, mixed-language and too-short items. The focused suite passed 67 tests with
one optional PostgreSQL test skipped because no dedicated test server was available.
The post-soak runner records the negative observations' exact gate reasons, requires
the ordinary worker to return `no_candidate`, and checks for no Hub materials or extra
model calls. Python compilation, Ruff, Git Bash syntax and `git diff --check` passed.
This is local harness evidence only; D12 is active and no Docker, model or VM113 runtime
acceptance was performed. See the machine `implementation_addenda` for per-file hashes.

## E4 NEWS poll role separation — 28 ноября 2026

The v3→v4 control migration includes a separate RLS identity mapping for a
per-instance NEWS poll-worker login. The generated opt-in role-provision overlay
accepts distinct API and worker DSN files. The API role keeps profile and pause
commands but has no lease create/finish function grants; the worker role gets
scoped reads and only the two lease SECURITY DEFINER functions. It has no write
grant on profile, activation, lease or pause tables and cannot request a pause.
The NEWS poll Compose uses `EDITORIAL_POLL_WORKER_CONTROL_DSN_SECRET_FILE` and
retains its separate NEWS database DSN. Lease completion no longer attempts an
activation write from the worker. Once leases are terminal, the API must replay
the exact pending pause command to commit `paused`.

The exact 0.15.28 focused suite passed (92 passed; 8 optional PostgreSQL tests
skipped without a disposable DSN); reuse source-matrix tests passed (4). Ruff,
compile, Git Bash syntax and diff checks passed. Compose/YAML and fake-cursor checks do not
prove catalog grants, RLS behavior, live Docker startup, or VM113 acceptance.
The 72-hour D12 run remains active, VM112 remains off, and no external sends
occurred. Hashes for changed source/docs are pinned in the machine manifest's
`implementation_addenda`.


## E5/S07 addendum. Bounded source image references — 28 November 2026

`recipe-jsonld-v2` adds bounded extraction of up to 50 canonical HTTPS image
references from Schema.org `image` strings or `ImageObject` values. The parser
performs no network access. `recipe-jsonld-v1` remains available for exact
historical replay with its original output shape. Candidate preview maps v2 refs
to deterministic top-level `PrepSourceMedia` entries marked
`observed_in_original=true` and `rights.decision=unverified`; it leaves
`Recipe.media` empty. No rights, C05 media receipt, or readiness is inferred.
Synthetic tests cover accepted forms, deduplication, malformed/ambiguous/control URLs,
size bounds, preview schema shape, and continued rights review. No live source,
asset-store, Docker, VM113, or publication acceptance is implied.


## E8 NEWS RU mirror/replay fixture — 28 November 2026

The pinned 0.15.28 Russian NEWS acceptance seed now includes a distinct-GUID
feed-01 mirror with primary feed-00's canonical HTTPS URL and exact content,
published 60 seconds earlier. With serial polling (`poll_concurrency=1`) in the
registry's sorted source order, it asserts persisted `new_event`/`duplicate`
linkage and exact event, then replays mirror and primary through the ordinary
preparation worker. Both must be `no_candidate`; the mirror claim stays absent,
the primary claim unchanged, primary-linked material/story/draft/revision counts
fixed, and no extra generation run/model call occurs. The unique-ingestion metric
accepts exactly one correctly timed mirror row from each source and rejects a
missing/mistimed mirror or any unrelated duplicate. Three negative language cases and
zero translation calls remain in the same fixture. Local `profiles`+E8 checks
passed (980 passed, 31 skipped), plus Ruff and compilation. Disposable PostgreSQL,
actual pinned models, Compose, VM113, synthetic destinations/read-back, and full
A25 acceptance remain outstanding until the D12 window closes.

## D11 source-derived inventory — 28 November 2026

Added a versioned, synthetic-only source inventory for all five profiles with explicit evidence and blocking runtime gaps. The inventory is deliberately partial because Compose/DDL does not prove deployed tables, databases, mounts, ownership or actual capacity. The control plane is represented for each profile; S03/S04 and the SQLite C05 manifest store are scoped to the Recept deployment evidence, while legacy state is scoped to science_legacy. SQLite tables are explicitly distinct from PostgreSQL tables. All classes keep hot dedupe keys and protected states; unknown data is preserved and archive/expiry are disabled. The verified 0.15.28 wheel hash is recorded in the machine addendum. No VM or runtime services were touched.


## D11 source-table evidence regression — 28 November 2026

Added a regression requiring declared PostgreSQL and SQLite table names to appear in source evidence. The legacy 0.15.28 table list is explicitly treated as partial runtime coverage and backed by the pinned reuse manifest rather than local editable package code. Exact 0.15.28 wheel full `profiles + E8` suite: 1027 passed, 29 skipped, one existing deprecation warning. No VM/runtime services were touched.


## D11 exact source declaration mapping — 28 November 2026

Each PostgreSQL/SQLite table reference now names its own source file and verification status. The regression parses `CREATE TABLE` declarations in that exact file and matches the full PostgreSQL schema-qualified name or unqualified SQLite table. Legacy 0.15.28 table entries now point to a committed source-declaration index pinned to source commit `a9913ae6113a6e6a04e4348e26b3de98b7bb7d0f` and wheel SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`. The index records 39 exact declaration lines and source-file hashes; the local source snapshot was independently re-read and verified. `max_schedule_journal` was removed from the table inventory because it is an API capability, not a declared DB table. These remain source-declaration evidence only, not proof of deployed schema or runtime rows. Eight focused registry tests pass on the pinned 0.15.28 wheel. No VM/runtime services were touched.


## D11 Compose path and volume provenance — 28 November 2026

Volume entries now identify exact Compose source keys and container targets. The E3 Elasticsearch mounts use `/usr/share/elasticsearch/data` and `/mnt/search-repository`; recipe journal keys are represented as volume mounts, not path names. NEWS OpenCode volumes use the explicit instance-ID names; implicit Compose-project volume identities remain unresolved. Finance `/run/finance` is a separate immutable read-only staging input. The C05 registry is limited to verified Recept Compose evidence and an explicit gap blocks policy for other consumers. Exact 0.15.28 wheel profiles+E8: 1028 passed, 29 skipped, one existing warning.


## D11 Compose binding pair regression — 28 November 2026

The Compose inventory regression parses both short and long bind declarations and requires the exact source key/environment variable and container target to form one pair in a single declaration. `COMFYUI_ROOT` remains unresolved as a host path; the test checks only the fixed `/comfy` target. Path component records are checked against explicit code path fields or exact Compose targets, while legacy paths remain pinned-index-only. Exact 0.15.28 wheel profiles+E8: 1028 passed, 29 skipped, one existing warning.


## D11 volumes-section parser guard — 28 November 2026

The small Compose declaration reader now enters only `volumes:` sections before collecting short or long mount pairs. A regression places decoy source/target text in `environment` and confirms it is ignored. Unresolved host bind roots remain unresolved while fixed container targets are checked. Exact 0.15.28 wheel: 7 focused tests passed; full profiles+E8: 1029 passed, 29 skipped, one existing warning.

## NEWS RU local regression — 28 ноября 2026

Pinned wheel 0.15.28 установлен в отдельную локальную среду; профильные языковые
gates, claims, collector/polling, model adapters и NEWS E8 harness: 226 passed,
7 skipped из-за отсутствия disposable PostgreSQL DSN. Набор доказывает локальные
контракты и синтетические mock-поведения, но не реальный inference, Compose,
PostgreSQL роли/RLS, VM113 или synthetic MAX/Telegram read-back.


## NEWS RU broader local regression — 28 ноября 2026

Изолированная Python 3.12 среда установила точный wheel 0.15.28. Совместный запуск
18 NEWS profile tests и 3 NEWS E8 tests дал **226 passed, 7 skipped**; skips требуют
disposable PostgreSQL DSN. Зависимости тестового окружения не были зафиксированы
отдельным lock-файлом. Это mock/local contract validation; inference, Compose,
PostgreSQL/RLS, VM113 и synthetic destinations/read-back не запускались.

## Profiles + E8 local regression after D11 index — 28 ноября 2026

Exact wheel 0.15.28, isolated Python 3.12 venv: полный `profiles + deployment/e8`
набор — **1028 passed, 31 skipped, 1 warning** за 39 секунд. Skips требуют
disposable PostgreSQL DSN или service fixture; warning — устаревшее сочетание
Starlette TestClient/httpx. Вне среды остались PostgreSQL runtime, Docker, модели,
VM113 и synthetic read-back. Dependency versions этого локального venv не записаны
в lock-файл.

## E3 Postiz 2.25.1 build-path regression — 28 ноября 2026

Node 26.7.0 suite for pinned source/adapter verification, profile UI, origin security
and startup: **145 passed**. Structural build check confirmed 11 upstream source pins,
2 editorial sources and 7 adapter sources, but reported `upstream_source_checked=false`,
`image_built=false`, `runtime_verified=false`. This is a local build-recipe check only;
no Docker build or VM113 browser run occurred.

## D11 signed runtime storage contract — 28 ноября 2026

Добавлены `storage-policy-v2` и `storage-snapshot-v2`, не изменяя synthetic-only
v1. Required NEWS admission проверяет exact policy byte pin, Ed25519 signatures
policy/snapshot по отдельным Compose secrets и key IDs, полное scope/coverage,
не старше семи дней D12 evidence и срок policy не более семи дней. Policy signer
должен проверить оригинальные report, registry, backup/restore artifacts и
authorized approval точной policy/revision/scope прежде чем подписать. Синтетические unit fixtures проверяют формат/ветвления и никогда
не являются admission данными. Full local pinned-0.15.28 `profiles + E8` regression:
1068 passed, 33 skipped, one existing Starlette/httpx warning. Docker/PostgreSQL/
VM113 acceptance не выполнялись; D12 окно не затронуто, VM112 выключена, отправок нет.
Unit tests generate ephemeral private keys; no reusable fixture private key is
stored in the source tree.
Хеши файлов и точная команда сохранены в machine `implementation_addenda`.

## D11 Recipe S04 claim admission — 28 ноября 2026

S04 Recipe `jobs.claim` использует общий `storage_admission.check_storage_admission`
до новой durable claim/bind, не меняя replay и recovery существующего request ID.
Receipt хранится в `s04.claim_request.admission_receipt`; schema migration
идемпотентна. При warning один активный Recipe claim на экземпляр, enforced
transactionally under per-instance advisory lock and READ COMMITTED. Compose
поставляет exact policy pin, read-only signed v2 inputs и две trusted public keys.
Pinned 0.15.28: focused **7 passed**, full profiles + E8 **1080 passed, 33
skipped**, one existing warning. Compose YAML parse/structural assertions, Ruff,
py_compile and `git diff --check` passed. Нет runtime PostgreSQL/Docker/VM113
evidence, миграция еще не применялась на сервисной БД, D12 окно не затронуто,
policy не утверждена. Текущие хеши перечислены в новом machine addendum;
исторический Trend Media addendum сохранен как датированный снимок, поскольку
хеши нескольких его путей изменились после последующих append-only записей.

## D11 Finance historical batch admission — 28 ноября 2026

Finance importer now gates only new batches after canonical digest/instance and
exact committed replay lookup, but before fact writes. Facts and append-only
`editorial_finance.ingest_batches` (batch digest, bounded receipt, fact count and
result counts) commit in one transaction. A lost commit ACK is classified as
`FINANCE_COMMIT_UNKNOWN`; a later exact lookup reconciles the prior batch and does
not rerun writes or admission. Schema v4 adds instance RLS and immutable receipt
ledger, and accepts only the pinned exact schema-v3 DDL hash for additive migration.
`compose.finance-ingest.yaml` gives required signed read-only policy inputs only to
the writer service. Synthetic checks: finance batch/store/deployment/data-registry
tests **35 passed, 1 skipped**; full pinned `profiles + E8` regression **1087
passed, 33 skipped, 1 warning**; Ruff/py_compile passed. Disposable PostgreSQL RLS
and migration integration skipped because no fixture DSNs were configured. No
Docker or VM113 runtime was run; no live quotes/publications; VM112 remains off.
## D11 S03 durable new-send admission — 28 ноября 2026

S03 checks the signed per-instance storage decision for `publish_send` at
`state.use_effect`, after permit/binding/fence checks and before consuming the
durable allowance. The bounded receipt is written to the immutable C03 event
before S23 calls native transport. A blocked gate leaves the effect prepared and
returns a known policy response without a transport call or retry. Exact 0.15.28
focused tests: 96 passed, 2 skipped, 1 existing warning; Ruff, `py_compile`, and
synthetic `docker compose config --quiet` passed. No container was started. The
production policy is unapproved; PostgreSQL/image/VM113 acceptance is open, and
reason-specific operator versus wait diagnostics remain to be improved. See the
machine `implementation_addenda` entry `D11-s03-durable-new-send-admission-2026-11-28`.

### D11 S03 test expansion — 28 ноября 2026

Добавлены transaction-fake tests для обоих send steps (`max_send`, `telegram_send`),
безопасного model-step и consumed replay без повторной storage-admission оценки.
Focused regression: **99 passed, 2 skipped**; полный `profiles + deployment/e8`
на закреплённом 0.15.28 venv: **1097 passed, 33 skipped, 1 warning**. Ruff,
`py_compile` и Compose config render прошли. Нет PostgreSQL, Docker-image или VM113
runtime evidence.

### D11 S03 reason-specific recovery — 28 ноября 2026

Bounded `STORAGE_ADMISSION_*` codes are preserved from S03 through S23/S22. An
explicit allowlist of stale sample, hard floor, class budget and critical service
causes maps to `policy/wait`; configuration, signature, scope, coverage, unsafe or
invalid metrics and unknown causes map to `dependency/operator`. All are known 429
pre-effect denials; no native callback/retry runs. Focused exact 0.15.28 tests:
**102 passed, 2 skipped**; profiles + E8: **1100 passed, 33 skipped, 1 warning**.
Runtime PostgreSQL/Docker/VM113 remains unverified.

### recipes-v1 1.3.2 archive and send-admission semantics — 28 ноября 2026

`state.use_effect` теперь явно отражает S03 `new_send` gate для publish_send MAX/
Telegram до consume и reason-coded known 429. OpenAPI 429 описывает rate limit либо
policy gate rejection; ErrorBody и request/response schemas не изменились. Contract
1.3.1 сохранён как snapshot из 75 исходных файлов, сверенных с Git blobs, и одного
архивного `.gitattributes` с метаданными заморозки импорта. Обновлены generated handoffs/OpenAPI, contract revision ledger и
все live client/service pins. `check_package.py` и focused 0.15.28 contract/service
tests прошли: **66 passed, 1 warning**. Это не Docker/PostgreSQL/VM113 acceptance;
contract 1.3.2 пока не развёрнут.

### Postiz 2.25.1 source commit pin — 29 ноября 2026

Официальный release tag `v2.25.1` закреплён commit `91c91f633a0175fb3914dba64c932928c514b72a`. Для E3 source-root должен иметь точно такой Git HEAD и пройти 11 закреплённых source hashes. Scoped production/UI/startup tests: **145 passed**; `--check --source-root` подтвердил только источник, не image/runtime. Публичный release v2.25.3 сообщил о двух новых security fixes и рекомендует обновление; версия 2.25.1 остаётся test pin до принятия отдельного security решения.

### Postiz 2.25.1 test-only security gate — 29 ноября 2026

Vendor advisories/CVE records classify the pinned Postiz 2.25.1 as affected by CVE-2026-115931 (fixed 2.25.2) and CVE-2026-115932/115933 (fixed 2.25.3). The builder reports `production_eligible=false`, refuses normal builds and permits only an explicit test-only override with literal loopback origin, `-test-only` tag and OCI test-only labels. This constrains only that builder; manual retagging and direct Compose references bypass it, so the image must not be promoted or deployed. The 2.25.1→2.25.3 upstream tree changes 162 paths, seven overlapping current custom source pins; a version bump needs source/patch rework plus full E3 reacceptance. Node builder suite: **24 passed**. No Docker/VM runtime or exploitation test was run.

### NEWS/E2 local source regression — 29 ноября 2026

На закреплённой среде/source snapshot 0.15.28 NEWS suite завершился **226 passed,
7 skipped** (все пропуски требуют отдельные disposable PostgreSQL DSN). Полный
`deployment/e2/test_*.py` завершился **80 passed, 3 skipped, 1 existing warning**;
пропуски требуют `TEST_DATABASE_URL`. Эти source-level прогоны не являются Docker,
PostgreSQL или VM113 acceptance.

### Postiz 2.26.0 security-updated E3 candidate — 29 ноября 2026

The active source/base pin now targets upstream v2.26.0 amd64, commit
`132859f32d854830ce44b509da87409c3ec10a77`, GHCR digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The pinned tree includes the provider-method dashboard allowlist and the two
additional access-control fixes described in the official release. Source check
verified HEAD and 12 upstream hashes. The exact image and editorial adapters
applied to an isolated source fixture; TypeScript 5.5.4 transpiled 11 added UI/API
files, with the allowlist and local fonts preserved. Builder/UI/startup suite:
**147 passed**. No image was built, no Docker/VM runtime acceptance was performed,
and `production_eligible` remains false. Historical 2.25.1 E3 receipts are not
acceptance of this 2.26.0 candidate. The candidate also has Prisma index changes
and a new token-encryption Temporal workflow; schema/index operations and workflow
compatibility require separate review before runtime acceptance.

### Postiz 2.26.0 source-root provenance correction — 29 ноября 2026

Code review found that the candidate builder accepted `--build` without
`--source-root`, so the pinned source commit and dashboard method allowlist could
be skipped. The builder now requires the root for every build and verifies the
exact Git HEAD and all pins before Docker. A regression test covers omission;
scoped Node suite: **148 passed**. This is a build provenance gate, not a runtime
deployment guard; manual retag/direct Compose remain outside it.

### Postiz 2.26.0 additive schema plan — 29 ноября 2026

Prisma 6.5.0 `migrate diff` between the exact 2.25.1 and 2.26.0 schemas reports
one nullable `User.timezoneName` column and five B-tree indexes. The local
`deployment/postiz-max/migrations/2.26.0/` bundle contains concurrent,
idempotent index DDL and a read-only verifier for the exact column/index
definitions. The verifier checks canonical B-tree keys, valid/ready state, absence
of INCLUDE columns, and default key expression; independent code review found no
remaining static issue. A static comparison matched every generated index
definition. Apply/repeat/verify and synthetic row-preservation plus wrong-column
and wrong-index cases passed on ephemeral PGlite 0.6.1 / PostgreSQL-WASM 19.0.
This is not native PostgreSQL/VM113 evidence; E3 acceptance remains open. The new
`encryptTokensWorkflow` is operator-started and was neither run nor included in
the normal E3 startup path.

### Retention proposal offline preflight — 29 ноября 2026

The D10 review helper now verifies the proposal digest and rebuilds it using
caller-supplied current policy, record/revision, C05 proof, and storage report.
Changes to a protected hold or record revision fail closed. This is still an
offline stale-input check: it does not read the database, acquire a lock/CAS, or
authorize purge. Exact 0.15.28 E8 C05 synthetic fixture: **12 passed**; Ruff passed.
Proposal creation also validates numeric capacity, backup and restore ages against
the versioned policy rather than trusting only a caller-supplied ready flag.

### Postiz 2.26.0 E3 transfer bundle — 29 ноября 2026

Receipt-bound bundle staged under ignored `data/check-runs/` from project HEAD
`5acc572` and Postiz source commit `132859f32d854830ce44b509da87409c3ec10a77`.
The 25,127,504-byte archive SHA-256 is
`e1a641cba1d3e5b736c24657a117ba8f40c216ee3c13264e1b56088bd2993c83`; `READY`
binds receipt SHA-256
`5b94f58b72cdf160c2f627e87f5076ae8151e9c6ed2d188da26531360aefd28a`. Archive
contents, 26 adapter hashes, and the packaged builder `--check` passed. Local
tests: package helper **4 passed**, production builder gate **26 passed**. This
is only a transfer/build input; no Docker image, VM runtime or production eligibility
was established.

The current Postiz 2.26.0 candidate suites passed **148/148** across production
build, startup and editorial-contract tests. A root-level glob also selected retired
CAS/provider/schedule image fixtures tied to old local image generations; those
were excluded from current-candidate evidence. No Docker build or browser runtime
was established.


### D10 recipe journals inventory update — 29 November 2026

Source-derived additions: `recipe_prepare_runner.py` declares worker `claim`, `recipe_worker_heartbeat.py` declares `heartbeat`, and `recipe_prepare_relay.py` declares `sent`; `compose.recipe-roles.yaml` binds role journals to separate volumes. Coverage remains synthetic and partial; no production mount identity or cleanup policy is inferred.


### Recipe model journal coverage — 29 November 2026

S12/S13/S14/S15 model-server SQLite journals were matched to the server factory and role volumes in compose.recipe-roles.yaml. S19/S20 planner accepts a caller-selected journal path and no Compose binding was found; this remains an explicit inventory gap, not a resolved production placement.

### S19/S20 planner table — 29 November 2026

The planner's SQLite claims table is source-verified and inventoried with unresolved placement. No Compose journal mount was found, so production retention policy remains blocked for this area.

D10 inventory schema revision is now 2, reflecting the appended source declarations; partial/synthetic-only semantics are unchanged.

### S19/S20 Compose journal overlay — 29 November 2026

The 0.15.28 recipe-role image now includes
`recipe_planning_worker.py`. The one-shot planning overlay binds independent S19/S20 token files and instance-named journal volumes. Source contract tests passed; native Docker, VM volume identity, backup/restore and runtime acceptance remain open.

Registry revision 3 captures the S19/S20 Compose bindings; historical revision 2 evidence remains unchanged.


### E5 planner network isolation and D10 scope correction — 29 November 2026

Network name is derived from the recipe instance ID; the host helper verifies internal bridge and labels, then can verify unique instance-labeled healthy service aliases. S19/S20 claims is source-mapped to per-instance named journal volumes. Local synthetic tests do not prove Docker daemon behavior, API health, runtime persistence or VM113 acceptance.

### A06–A13 traceability current source cut — 29 November 2026

Updated the matrix header to tested code baseline `1c1e2a1` and the exact pinned
0.15.28 local regression recorded for that source snapshot: 1141 passed, 33 skipped,
one existing deprecation warning. The prior `bf30dac` E1-wheel-guard document is
preserved byte-for-byte at
`docs/history/A06_A13_TRACEABILITY-bf30dac.md` (SHA-256
`c2c5b2ed7290465d0a6293f2bd412566a5b5d74891b233f4cb5044b894f468b8`); matrix/reuse
tests: 28 passed. The E2 80/3 result remains tied to its named pinned source
snapshot. The matrix distinguishes local checks from PostgreSQL, Docker and VM113
runtime acceptance; no runtime state was changed.

### E1 NEWS RU runtime receipt ACL correction — 29 November 2026

Review found an ACL mismatch: `record_language_check` reads the immutable event
table to distinguish an exact replay from a conflicting receipt, but the runtime
role had INSERT without SELECT. The one-shot schema owner now derives its SELECT
grant and post-grant privilege audit from the same explicit table-privilege map:
`prepare_claims` and `prepare_claim_events` allow SELECT, while journal event
UPDATE/DELETE remain denied and INSERT remains column-scoped. This is limited to
the isolated NEWS database for the instance. A synthetic runner fault after the
first saved receipt confirms the second model timeout leaves that evidence intact,
fences `blocked_unknown`, and is not replayed. Exact 0.15.28 checks: focused 24
passed; full `profiles + deployment/e8` regression 1141 passed/33 skipped/one
existing warning; Ruff, `py_compile` and `git diff --check` passed. PostgreSQL
server ACL, Docker and VM113 acceptance remain unverified.

### E1 NEWS RU durable native receipts, schema v7 — 29 November 2026

Review found that native language-check receipts could remain only in process
memory until after Hub ingestion. The 0.15.28 implementation now appends each
validated model receipt as an immutable `language_check` claim event before the
next inference call and before ingestion. It reuses the existing claim journal
and CAS state machine; schema v7 expands the event constraint through an exact
v6-to-v7 migration. An exact duplicate receipt is read-only/idempotent and a
conflicting receipt fails closed. If ingestion is interrupted after durable
receipts, recovery retains the evidence, fences the claim as unknown, and does
not repeat inference. Local checks on the pinned 0.15.28 environment: focused
NEWS RU subset 233 passed/7 skipped; full `profiles` plus `deployment/e8`
regression 1139 passed/33 skipped/one deprecation warning; Ruff and `py_compile`
passed. PostgreSQL runtime migration, native Docker, VM113 and model-service
acceptance remain open; no external sends occurred.

### E3 native migration-runner check — 29 November 2026

The E3 runner uses the Psycopg 3 cursor API, hashes and executes the same SQL
bytes from an open descriptor, and requires an operator target identity plus a
separately supplied provisioning receipt whose SHA-256 must match. Identity is
matched against the live database name, address, port and OID. Local PostgreSQL 17.6
synthetic acceptance covered one initial additive apply, two idempotent re-runs
and preservation of a marker row. The migration receipt states
`operator_attested_only=true` and
`disposable_target_cryptographically_verified=false`. This is not acceptance on
a restored Postiz DB or VM113; the receipt remains `production_eligible=false`.

### E3 current target-identity receipt — 29 November 2026

Packaged runner at project HEAD `fbeb643` requires the provisioning-receipt file
and compares its SHA-256 with the operator identity, then matches database name,
address, port and OID to the live server. Two PostgreSQL 17.6 synthetic re-runs
verified all five indexes and preserved the marker row. Output explicitly marks
operator attestation only and no cryptographic disposable-target verification.
This is not a restored Postiz database or VM113 acceptance.
### E8 signed storage-policy guest uptime ratio — 29 November 2026

The capacity verifier requires an explicit `minimum_guest_elapsed_fraction` before
it can report a capacity pass. The same field is now required by the
`storage-policy-v2` JSON Schema and runtime validator, with invalid numeric types,
non-finite values, and values outside `(0, 1]` rejected. The schema test confirms
omission fails closed. Exact 0.15.28 checks: 42 focused storage/capacity tests and
the complete `profiles + deployment/e8` suite (1,154 passed, 33 skipped, 1 warning);
Ruff, `py_compile`, and `git diff --check` passed. This is local evidence only.
The CLI does not authenticate caller thresholds; no approved production threshold,
completed D12 window, database/Docker/VM113 acceptance, or production policy is
claimed.
### E8 ratio negative and CLI regressions — 29 November 2026

The follow-up adds runtime rejection of a missing signed-policy ratio, JSON Schema
negative cases for zero, above-one, boolean and string values, the exact threshold
boundary, and a CLI check where all resource floors are supplied but the ratio floor
is absent. The capacity gate remains `not_assessed` in that CLI case. Exact 0.15.28:
49 focused storage/capacity tests; full `profiles + deployment/e8`: 1,161 passed,
33 skipped, 1 warning. These are local tests; PostgreSQL/service fixtures and VM113
D12 runtime evidence remain separate requirements.
### E5 mandatory host-side planning launch gate — 29 November 2026

Added `run_recipe_planning_job.py` as the only supported S19/S20 Compose launch path.
It validates the resolved overlay and fixed service contracts, then requires the
internal per-instance network/API-peer guard to pass before invoking one service with
`--no-deps`. Contract tests verify the configured instance network, 0.15.28 role image,
SHA-256 base-image ID, worker role/command, no published ports, guard-before-launch
ordering, and refusal after unhealthy/missing/duplicate/incorrect API-peer proofs.
Exact 0.15.28 E5 suite: 21 passed; Ruff and `py_compile` passed. No Docker, VM113,
VM112, working server, or external target was started.
### E5 S19/S20 launch review remediation — 29 November 2026

After review, the launcher also pins the line-ending-normalized SHA-256 of the exact
Compose overlay and role Dockerfile; checks resolved build context, Dockerfile and
network-none build; enforces exact commands/entrypoints, per-instance journal mounts,
role-specific secret mapping, and the non-root/read-only/capability contract; and
rejects privileged mode, `network_mode`, capability additions and extra mounts. New
failure-path tests cover malformed/nonzero/timed-out Compose config, network preflight
exception/timeout, job exit/exception/timeout, unknown service and missing env, plus
both roles. Exact 0.15.28 E5 suite: 41 passed; Ruff, `py_compile`, and diff check
passed. No Docker or VM runtime was started.

### E5 launcher ACL and base-image review follow-up — 29 November 2026

The Compose-facing `EDITORIAL_BASE` is the exact E1 tag; the launcher resolves and
checks its pinned image ID before network preflight. Windows ACL evidence now includes
the env/secret file and every parent directory through the volume root, rejecting
untrusted ownership and write/delete-capable ACEs for other principals. Synthetic
PowerShell JSON/parser tests include malformed output, timeout, return code, and a
writable-parent denial. The network guard command is asserted exactly. Exact 0.15.28
E5 suite: 62 passed, 1 skipped; Ruff, `py_compile`, and `git diff --check` passed.
The current local ignored `data` directory has an Authenticated Users Modify ACE,
so the launcher correctly refuses credentials there. ACLs were not changed; no
Docker, VM113, VM112, working server, or external destination was used.

### D10 S19/S20 journal source-map contract — 29 November 2026

The storage registry contract test parses the Compose YAML and exact-checks both
role/command-to-journal mappings, stable instance volume-name templates, claim DB
path/mount target and registry references/scopes. Synthetic mutation cases reject
swapped/shared/host-bound/extra/external mounts, duplicate class/location and registry
drift. PyYAML 6.0.3 is
included in dev dependencies so this source check is runnable from the development
install. `CODE_CHECKS.md` identifies both dev and deployment lock roles. Exact 0.15.28
`profiles + deployment/e8`: 1,170 passed, 33 skipped, 1 warning;
skips require isolated DB/service fixtures or Windows symlink support. This does not
establish physical volume identity, byte/inode use, backup/restore, Docker/VM113 or
D12 runtime acceptance.
## E5 S19/S20 planning claim replay — 29 ноября 2026

Последний implementation addendum закрепляет source/test SHA-256 для planning
worker: pinned active-claim and payload validation, cross-binding до durable pins,
повтор `activating` с тем же request ID и bounded fail-closed завершение. Python
0.15.28: 33 worker tests и полный `profiles + E8` (1,203 passed, 33 skipped)
прошли; Ruff/py_compile passed. Указаны synthetic/local ограничения; Docker,
PostgreSQL, VM113 и durable-volume restore не проверялись.
## E5 normalized Compose launch model — 29 ноября 2026

Для S19/S20 запускается только `docker compose version --short` и
`docker compose config --format json` на disposable synthetic tree. Реальная
модель Compose v5.5.1 сверяется с валидатором для обеих ролей. Проверка обнаружила
и закрыла allowlist-различия `x-planner` и normalized instance-scoped secret names.
E5 launcher/Compose suite exact Python 0.15.28: 57 passed, 1 Windows ACL skip;
Ruff passed. Redacted normalized-model SHA-256:
`fdd2eb01f7fde308fcdde6242922a47ebf385c034ed47de2aa20ca64358385cb`. No Docker
daemon/build/run/up, VM113 or runtime-volume acceptance.
Source/test hashes and evidence boundary are recorded in the machine manifest.

## NEWS metrics acceptance and current source pin — 29 November 2026

The loopback-only NEWS metrics PostgreSQL acceptance test is explicitly opt-in;
it was not run against PostgreSQL in this checkpoint. The current-source matrix
is pinned to clean platform commit `65438c22b6aa2550ab957fd3cf0fa90ff142539e`
and was independently verified against the exact 0.15.28 source bundle
(`7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`). The
verifier matched 264 release-checkout files, 39 package-bundle files and 169
overrides. This establishes source correspondence only; PostgreSQL privilege,
Docker and VM113 runtime acceptance remain outstanding. The unified local
`python scripts/check.py` run on Windows completed with 8,327 passed, 145
platform/configuration skips, and zero failures or errors; its report is retained
under the ignored `data/check-runs/20261129T075715Z-a6b92896/` directory.

### Verification correction and NEWS metrics superuser boundary — 29 November 2026

Correction to the preceding evidence: the checkout used by the root
`python scripts/check.py` run had package version 0.15.18. Its 8,327-test result
must not be treated as verification for the required 0.15.28 source. The exact
0.15.28 virtual environment's `profiles + deployment/e8` suite completed with
1,295 passed, 37 skipped, and one warning; focused NEWS metrics provisioning
tests completed with 21 passed and 2 skipped. Ruff, `py_compile`, and
`git diff --check` passed. The explicit disposable PostgreSQL acceptance remained
skipped because no fixture DSN/marker was configured. A native gated test now
covers CREATEROLE-only denial, no memberships, and refusal to mutate a pre-existing
fixed role including its explicit CONNECT ACL; those native assertions remain
unexecuted until the isolated fixture is available. Marker-only fixture teardown
does not establish production recovery from a lost provisioning COMMIT response.
The external `news_db` network and one-shot superuser secret lifecycle also require
deployment evidence. Docker and VM113 acceptance are still outstanding.

### NEWS metrics role hardening source pin — 29 November 2026

The clean E8 source matrix now pins release commit
`7b3f0cda811331d0ea1bfb2e60b7eecbae3116f9` with the exact source bundle SHA
`7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`. Independent
verification matched 264 release-checkout files, 39 package-bundle files and 169
overrides; the matrix regression suite passed 4 tests. This verifies source
correspondence only, not native PostgreSQL role grants, external Docker-network
isolation, secret removal/rotation, Docker runtime, or VM113 acceptance.

The gated NEWS metrics PostgreSQL fixture now replays the role initializer after
creation and checks that the exact OID, least-privilege flags, no-membership rule,
and CONNECT ACL converge. The 0.15.28 `profiles + deployment/e8` suite passed
1,295 tests (37 skipped, one warning); role tests passed 21 (2 skipped). No local
Docker daemon or PostgreSQL service was available. The fixture does not inject an
actual lost COMMIT acknowledgement and remains unexecuted without its explicit
disposable PostgreSQL DSN/marker.

The current-source pin was refreshed to clean release commit
`06a3e69e5e48a7034b4675acd9126830647c32ab`; independent verification again matched
264 checkout files, 39 package-bundle files and 169 overrides with the exact
0.15.28 bundle hash. The replay regression is present in the pinned source set.

### Control metrics mapping collision and test-role cleanup — 29 November 2026

The control metrics provisioner now supports an explicit create-only mode that
rejects an existing deterministic role before mutation. Disposable PostgreSQL
acceptance adds a random marker to generated fixture roles and requires marker/OID
identity before deleting registry mappings, grants or roles. A cross-instance API
mapping collision must make `current_instance_id()` return NULL, hide all profile
rows under RLS, and make role provisioning refuse without changing the role. A
separate case verifies that create-only refusal preserves the existing role's OID,
password verifier, attributes, comment and CONNECT ACL. Exact 0.15.28
`profiles + deployment/e8`: 1,295 passed, 38 skipped, 1 warning; registry tests:
12 passed, 10 skipped. PostgreSQL-backed cases skipped without the explicit
disposable superuser DSN; Docker/VM113 acceptance remains outstanding.

The current-source matrix is pinned to clean release commit
`0e6a3ac04dc7d9e68b9d7dc35df56f990e4009d6`. Independent verification matched
264 release-checkout files, 39 package-bundle files and 169 overrides against the
exact 0.15.28 source bundle; the matrix regression suite passed 4 tests.

### NEWS D12 model-queue metric — 29 November 2026

NEWS application telemetry now measures model queue count and oldest age from
durable `prepare_claims` rows in `bound` state. The persisted `updated_at` from
the `claimed → bound` transition is the queue start; `model_started` is active
inference and is excluded. Missing, malformed or future-dated queue data fails
closed. Quarantine and backup/restore stay unavailable until authoritative
sources and independently verified evidence are configured. The source matrix
is pinned to code commit `99164300fa6f9bef382a44806869913f33dae2d2`; verification
against the clean 0.15.28 source bundle matched 264 checkout files, 39 package
files and 169 overrides. PostgreSQL privileges, Docker and VM113 acceptance remain
unverified.

### NEWS D12 queue-sample fail-closed follow-up — 29 November 2026

Commit `51ef7aad1d481a8042aa9b93f7224e740fcee6b8` checks both minimum and
maximum `bound.updated_at`, records queue age against the same sample timestamp,
and reports a verified empty handoff queue as zero. It explicitly labels the
metric as a bound-to-inference handoff backlog proxy rather than OpenCode/provider
queue depth. Exact Python 0.15.28 regression: 39 probe tests passed, 1 Windows
symlink skip; `profiles + deployment/e8`: 1,310 passed, 38 skipped, 1 warning.
The current-source matrix points to the clean commit above and verified 264
checkout files, 39 package files and 169 overrides. Native PostgreSQL, Docker and
VM113 acceptance remain open.

#### Current-worktree E3 Postiz 2.26.0 bundle — 29 November 2026

Staged a fresh, receipt-bound build package from current project HEAD
`cf203f301f311f0756d0955ef15a69edd4b33b8e`, using Postiz v2.26.0 source commit
`132859f32d854830ce44b509da87409c3ec10a77` and pinned amd64 image digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The ignored archive is 25,134,408 bytes, SHA-256
`92afcafb8e87954be75d55de6398adcd7bbda06f9168982cb464cb1d47d7ae47`; READY
matches receipt SHA-256
`ac97f95c88204bdb062a565f7e44cfafef4024813ed572634702d5326433ee63`. Read-back
verified every adapter hash (29/29), then the extracted builder `--check` accepted
12 upstream, 2 editor and 7 adapter pins. Exact 0.15.28 local regressions in this
worktree: NEWS RU/gateway 112 passed; storage/retention/capacity 150 passed, 2
Windows symlink skips; E3 packaging and instance-root tests 8 passed. One existing
Starlette/httpx deprecation warning appeared in NEWS tests. No Docker build,
container, database service or VM runtime was started. The package declares
`runtime_eligible=false`; D12 is still active and post-soak VM113 acceptance is
required.


#### E3 current Postiz 2.26.0 candidate suite — 29 November 2026

On branch `codex/multifunctional-platform-e3-receipt`, Node.js v26.7.0 ran the
three current candidate suites against the pinned Postiz 2.26.0 checkout:
`test-production-build.cjs`, `test-production-startup.cjs`, and
`test-editorial-contract.cjs`: **148 passed, 0 failed, 0 skipped**. The UI suite
used TypeScript 5.5.4 and React/react-dom 19.2.4 with `@types/react` 19.1.8,
selected through the read-only `EDITORIAL_TOOLING` path. No image, container,
PostgreSQL service, VM or external destination was started. This is local candidate
regression evidence only.

#### E2 worktree-local exact-wheel regression — 29 November 2026

Repaired `scripts/check-e2-local.ps1` to use the checkout-owned `.venv` and load
the 0.15.28 source snapshot from `src` with its fixture plugin from `tests`. The
runner verified wheel SHA-256
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`, installed
package metadata/import version 0.15.28, 205 package-file bytes and two pinned
recovery fixtures. Current isolated run: **80 passed, 3 skipped, 1 warning**. The
skips require disposable PostgreSQL/Docker fixtures; no container, PostgreSQL
service, VM113, model inference or external destination was used.

#### E2 Windows PowerShell verifier regression — 29 November 2026

The exact 0.15.28 wheel check now executes from a temporary Python file using
safe-path mode (`-P`): this avoids Windows PowerShell stripping quotes from
multiline `python -c` and prevents import shadowing from shared temp. An isolated
harness clears ambient Python path variables, proves the decoy `zipfile.py`
imports without safe-path and the standard-library `zipfile` loads with `-P` from
the exact runner temp root, exercises pytest exit 23 and verifier exit 1, and
checks sanitized and initially absent environment variables, pinned
snapshot `PYTHONPATH`, full caller environment/location restoration and temp-script
cleanup on both failure paths.
The harness passed; canonical E2 tests passed **80**, with three
PostgreSQL/Docker-fixture skips and one existing warning. No container, database
service, VM or external destination was used. Machine-recorded file hashes are
appended in `reuse-manifest.json`.

#### E3 refreshed Postiz 2.26.0 transfer bundle — 29 November 2026

Rebuilt the receipt-bound tracked-source bundle after project commit
`27d0da3249faed6eb60e97c93bfb65be9e4b1b26`, from exact upstream commit
`132859f32d854830ce44b509da87409c3ec10a77`. Archive SHA-256:
`23ba567ba8d2dc56abaa15cdad0117296e90aec89e9d0e3c6760a73c14aacf9a`; READY binds
receipt SHA-256 `e1b96e0cc31eaed2a29d2767bc05c3d3ce80e70f23373f6c4252faa820724883`.
Independent validation matched the manifest and all 29 adapter hashes. Packaged
builder `--check`: 12 upstream, 2 editor, 7 adapter pins. The bundle is ignored
build input with `runtime_eligible=false`; no Docker, database service, VM or
external destination was used. Runtime/browser acceptance remains pending after
D12.

#### E2 OpenCode 2.4.2 isolated candidate — 29 November 2026

The exact 0.15.28 source snapshot wrapper and npm Linux x64 baseline are packaged
as a separate candidate. E1 base ID/tag, Dockerfile and `.dockerignore` hashes
are pinned in the lock and checked before build. Registry signatures were verified; the baseline
tarball SHA-512 and extracted binary SHA-256 match the lock. Offline
`gh attestation verify` accepted the Sigstore SLSA bundle for the exact
`anomalyco/opencode` release workflow, `refs/heads/dev`, source commit and
GitHub-hosted runner. The context was assembled and independently read back.
Docker build/runtime and native A/B remain unverified because the local Linux
Docker daemon is unavailable. Existing 2.0.17 pins and historical contracts
were not modified; the candidate remains ineligible for production.

#### E2 candidate context read-back and exact 0.15.28 runner — 29 November 2026

The ignored context was assembled from the approved E0 source snapshot and the
locked npm baseline; source, wrapper, Dockerfile, `.dockerignore` and archive
hashes independently matched. The exact-wheel E2 runner passed **86**, with 3
disposable PostgreSQL/Docker fixture skips and 1 existing Starlette/httpx warning.
Docker daemon/runtime and VM113 gates remain open; the accepted 2.0.17 pin is
unchanged. Machine-readable hashes for this evidence delta are in
`docs/reuse-manifest.json`.

#### E2 OpenCode artifact byte and ELF architecture read-back — 29 November 2026

The locked `package/bin/opencode` member was streamed from the verified npm
tarball without execution. Its 275,282,096 bytes match the locked binary SHA-256
and identify as ELF64 little-endian x86_64. This does not establish process
startup or runtime compatibility; the artifact evidence and documentation hashes
are recorded in `docs/reuse-manifest.json`.

#### E2 candidate builder trust and publication hardening — 29 November 2026

The build helper verifies the runtime lock against an independent SHA pin before
reading it. Context is staged away from its destination under an exclusive lock,
then published by atomic no-replace rename; interruption and destination
collisions leave no partial context. Tests cover lock+Dockerfile tampering,
malformed/missing/duplicate binary members, hash/ELF mismatch, symlink capability
and publication reservation. Exact 0.15.28: 17 focused passed, 1 host symlink
skip; canonical E2 runner: 97 passed, 4 skips, 1 warning. Pinned real context
assembled; binary, Docker image and VM runtime were not executed. Current file
hashes are stored in the machine manifest.
An OS kill can leave the reservation/staging path; cleanup is manual only after
checking the builder is no longer active, and stale locks are not auto-removed.

#### E8 NEWS RU ordering and Compose regressions — 29 November 2026

Local tests now inspect the actual Compose `!override`/`!reset` tags to ensure
the RU profile uses pass-through translation and removes the MADLAD network.
The successful preparation path asserts that the first model's durable
language receipt exists before the independent reviewer is called. Boundary
coverage confirms 0.95 passes and 0.949 is held before ingestion. The pinned
0.15.28 suite passed 37 tests; Ruff and diff checks passed. This is synthetic
local evidence only and does not accept PostgreSQL, Docker or VM113 runtime.

#### E8 NEWS RU preview and native receipt validation — 29 November 2026

Added database-free cursor fixtures that exercise the real preview function
through current source rights, raw observation provenance, topic/freshness gates
and actual text language checks. Valid Russian text passes; short, mixed and
English content is rejected before preparation. Native classification receipts
are tested against model identity, context/result fingerprints and required
OpenCode completion files. The combined exact 0.15.28 NEWS RU test set passed
48; Ruff and diff checks passed. Runtime and database acceptance remain open.

#### E3 full-schema synthetic migration rehearsal — 29 November 2026

The exact 2.26.0 schema was copied into ignored fixtures and its six forward
additions removed for a synthetic baseline. Prisma 6.5.0 created 88 tables on an
isolated PostgreSQL 17.6 cluster; a synthetic marker row was dumped and restored
into a new empty disposable database. Exact receipt-bound migration first applied
with zero existing target indexes, then repeated with all five exact indexes
accepted. Both receipts validated; read-back preserved the row and confirmed the
nullable column and five valid/ready definitions. Wrong OID, READY digest and
pre-existing index shape were rejected without altering protected state. The
cluster was stopped. This does not authenticate a production backup or establish
VM113/browser/runtime acceptance. Detailed redacted evidence is in ignored
`data/check-runs/e3-postiz2260-fullschema-27d0da3/fullschema-acceptance.json`.
## E3 Postiz direct-start candidate — 29 November 2026

The 2.26.0 adapter maps each pinned package `start` command to direct PM2-managed
entrypoints and hashes the startup/config bytes. Source checks passed against the
exact pinned upstream checkout. Local candidate suite: 146 passed; no Docker or
VM runtime was used, so resource and boot behavior are still open.
## E3 Postiz 2.26.0 direct-start receipt — 29 November 2026

Commit `b28c6efd` was packaged as an ignored, receipt-bound VM113 build input.
Independent read-back verified READY, receipt/archive hashes, safe archive members,
30 adapter files and packaged source pins 12/2/7. The package is not runtime
eligible; no Docker image or VM was started.

## E8 NEWS RU preview and native receipt tests — 29 November 2026

Pinned 0.15.28 synthetic tests exercise native language receipt validation and
the production preview function. The fake cursor checks exact instance,
observation, source and received-time SQL parameters. Russian, short, mixed and
non-Russian cases cover the existing profile language gate. 48 tests passed;
Ruff and diff checks passed. PostgreSQL, Docker and VM113 were not used.

The active technical specification and implementation prompt explicitly require
fake-cursor tests to assert exact SQL bind parameters and preserve the production
provenance/language gates. These tests remain local synthetic evidence.

The subsequent full pinned `profiles` + E8 suite passed 1,373 tests, with 41
explicit PostgreSQL/service-fixture or Windows-symlink skips and one existing
Starlette/httpx deprecation warning. JUnit is retained in ignored check-runs.

### E8 NEWS RU false static language hint regression — 29 November 2026

Added a direct production-preview case where an English title/body comes from a
feed configured with the misleading static `language_hint="ru"`. The preview
must derive the per-item parser signal from actual text and reject before
preparation. The focused preview file passed 5 tests and the combined pinned
0.15.28 NEWS RU subset passed 82; Ruff and `git diff --check` passed. This is
synthetic/local evidence only: PostgreSQL, Docker, model runtime, Postiz and VM113
acceptance remain open. Source SHA-256 values for the exact delta are appended in
`reuse-manifest.json`. The full pinned `profiles` + E8 suite passed 1,374 with 41
explicit PostgreSQL/service-fixture and Windows symlink skips and one existing
Starlette/httpx deprecation warning.

#### E5 normalized S19/S20 Compose model — 29 November 2026

Added an actual Docker Compose CLI `config --format json` regression for both
planning roles. The exact 0.15.28 focused module passed four tests; the complete
`profiles` + E8 suite passed 1,374 tests, 41 skips and one existing warning.
Compose CLI 5.5.1 model SHA-256:
`89cf1e3efbd6910023a093fdfe9c60f2e5badc20301f5bbd6ba69a73fab4049a`.
Receipt is ignored under `data/check-runs/e5-compose-model-20261129/`. No Docker
daemon or containers were used.

### E7 full trend-media prepare orchestration regression — 29 November 2026

The synthetic test now invokes the complete native prepare-only orchestration
with a fake Hub session/C05 reader. The success case verifies exactly two scoped
review-pending variants and exact read-back with zero approval/dispatch/transport.
Injected read-back mismatch and second-target partial update both fail closed
without an automatic retry. Exact 0.15.28: the focused file passed 10 tests and
the full `profiles` + E8 suite passed 1,377 with 41 explicit fixture/symlink skips
and one existing warning; Ruff and `git diff --check` passed. This does not establish
real C05 rights, PostgreSQL, Docker, model/backend, or VM113 acceptance. Exact file
hashes for this delta are in `reuse-manifest.json`.

#### E2 OpenCode context preflight and package baseline 0.15.28 — 30 November 2026

The 205 package files match the approved 0.15.28 snapshot. All 245 snapshot test
files are present; the two browser fixture files have a local Windows reserved-port
retry hardening. Module metadata, related HTTP/readback/check helpers match the
approved baseline. E2 candidate builder hardening remains separately recorded above.
Canonical Windows check passed
8,463, skipped 216, with no failures/errors and one existing warning. Skip reasons
and the run report are recorded in the technical spec and ignored
`data/check-runs/20261129T230755Z-97a5954b/`. PostgreSQL, Docker Linux runtime and
VM113 were not exercised.

#### E5 normalized Compose Windows UTF-8 correction — 29 November 2026

The real normalized-model regression is the existing host-wrapper test in
`deployment/e5/test_run_recipe_planning_job.py`; a duplicate profile-level test
was removed. Explicit UTF-8 decoding preserves Cyrillic temporary-root paths and
the test confirms both secret source files exist inside that root. Exact 0.15.28
E5 suite: 63 passed, 1 Windows POSIX-mode skip. Full `profiles` + E8: 1,373
passed, 41 skips and one existing warning. Docker Compose 5.5.1 redacted model
SHA-256 `fe39519a80b2bc84487f0668e72444c3deb51efcae7c4dabb9eb15e2f09fb304`;
receipt is in ignored check-runs. No daemon or containers were used.

#### E3 Postiz 2.26.0 bundle refreshed from `1ad1c75` — 30 November 2026

The receipt-bound package at
`data/check-runs/postiz-e3-v2.26.0-vm113-1ad1c75/` was generated from tracked
HEAD `1ad1c75cf784fb1ca51ecdf788d073ded452ea09` and pinned upstream commit
`132859f32d854830ce44b509da87409c3ec10a77`. Archive size/hash:
25,134,128 bytes / `b44d4926ad1dde25433f2aa7f613315f079c18af27ad842b7811ae6ca5a3ab2c`;
READY receipt hash `81d35f37265c10eeda02ef2d3beca63614796d1f09468ea246f0f895e1674f02`.
Read-back verified 1,427 safe members and all 30 adapter hashes; the extracted
builder verified 12 upstream, 2 editor and 7 adapter source pins. Packaging tests
passed 4/4 and scoped Postiz suites passed 146/146. The receipt still reports
`image_built=false`, `runtime_verified=false`, `runtime_eligible=false`. The
active D12 soak prevents transfer/build on VM113 until its terminal receipt is
verified. No Docker, VM, database, production endpoint or external destination
was used. Per-file documentation/changelog hashes are in the final JSON addendum.
#### Current checkout local E2 and profile/E8 regression — 30 November 2026

At project HEAD `b347e4de376960cb427e4fb0404f9ec003d0c68f`, the exact 0.15.28 E2
runner verified the approved wheel and 205 source files, then passed **97 tests**;
four were skipped (three require disposable PostgreSQL/Docker fixtures, one
requires symlink support). The full `profiles + deployment/e8` regression passed
**1,377 tests**, with 41 skips for absent dedicated PostgreSQL/service fixtures
or Windows symlink capability, plus one existing Starlette/httpx deprecation
warning. Both runs are local synthetic checks. Neither proves native PostgreSQL,
Docker runtime, model inference through the application, VM113 acceptance or
external delivery. D12 remains active and was not disturbed.

## E8. Внешний адаптер наблюдения OMV — 1 декабря 2026

| Решение | Исходник | Применение |
|---|---|---|
| reuse | `deployment/e8/capacity_observer.py`, SHA-256 `e864e36c70d7a0d42ac5d6367d78978b3137a4789c6da51d132bdaf82323f254` | Общий расчёт интервалов, непрерывности и скоростей для существующего формата журнала |
| adapt | `deployment/e8/omv_d12_capacity_observer.py`, SHA-256 `f8e1bafbf045e8fdf71428089606f3e006bfdb56d525e2160d8c93afcaa7ac78` | Чтение VM113 через QGA с OMV, коды причин и тайминги этапов |

Точечная регрессия адаптера, исходного наблюдателя и разбора окна — 47 passed.
Сведения о коротком запуске на OMV и границы приёмки описаны в
[инструкции D12](../deployment/e8/D12_EXTERNAL_MONITOR_WINDOW.md).

Версия адаптера для следующего окна закреплена SHA-256
`bd64fd8a78ad72cbfaff4d3fbef9ca402c37f3b6de276a46bdd0017447a17328`.
Она отсчитывает интервалы от завершения первой пробы. Локальная регрессия
адаптера и проверки журнала — 48 passed. SHA выше в таблице относится
к уже развёрнутому на OMV экземпляру.

## E8. Точная ревизия подготовки NEWS v9 — 1 декабря 2026

Сохранены атомарный claim, переходы состояния и неизменяемые события NEWS
0.15.28. Новые записи используют SHA-256 ревизии из реестра. Явная миграция
оставляет прежние числовые ревизии, состояния и события. Текущие хеши
связанных исходников и тестов находятся в дополнении
`E8-news-claim-revision-v9-01528-2026-12-01` файла `reuse-manifest.json`.
Исторический снимок E4 сохранён.

## E8. Точная квитанция сырого наблюдения NEWS v10 — 1 декабря 2026

Миграция переиспользует C05 `asset_id`, `revision`, SHA-256 и `receipt_id`
из уже полученной квитанции. Сохранены атомарная транзакция сборщика и
проверка ревизии курсора. Для прежних данных новые поля остаются NULL.
Исходники и тесты закреплены в дополнении
`E8-news-raw-receipt-v10-01528-2026-12-01`. Исторические хеши v9 сохранены.

## E8. Блокировка ссылок C05 — 1 декабря 2026

Проверки действующего объекта используют одну транзакцию SQLite с записью
pin, ссылки на права или новой ревизии. При удалении учитывается
родительскую ревизию незавершённой загрузки. Точные исходники и тесты
закреплены в дополнении `E8-c05-reference-writer-barrier-01528-2026-12-01`.

### E8 hardened-code full canonical Windows check — 9 December 2026

The exact 0.15.28 checkout passed all nine stages of `python scripts/check.py`
on Python 3.12.0: installed wheel 4/4, lint, configured format, both JavaScript
interfaces, isolated browser, pytest, and diff check. Pytest collected 8,756
cases: 8,526 passed, 0 failed, 0 errors, and 230 skipped. Report:
`data/check-runs/20261209T052102Z-c013b494/report.json`.

This Windows run skipped PostgreSQL tests because `TEST_DATABASE_URL` was not
configured, Linux/POSIX tests because the host is Windows, and symlink tests
because the Windows test token lacks that privilege. The run did not exercise
Docker/VM runtime, RSS database read-back, live integrations, storage admission,
or A22-N; no VM or live service was changed.

### E8 VM113 current runtime observation — 9 December 2026

Read-only Proxmox/QGA evidence now records current guest memory and PSI,
filesystem free bytes, running Docker inventory and three unresolved Python
cgroup OOM kills. PVE configuration name `max-postiz-cas-clone` differs from
guest hostname `max-postiz-editorial`; reconcile before production identity is
accepted. The current inventory has no NEWS poll/prepare or model worker, and
the NEWS DB was not queried for a fresh observation. This is a runtime status
receipt, not a reuse claim or E8 acceptance. Exact document hashes are recorded
in the `E8-vm113-readonly-runtime-refresh-2026-12-09` addendum of
`reuse-manifest.json`.

### E8 VM113 storage-trust reconciliation — 9 December 2026

The exact owner-lock candidate hash and initial ledger head match the values
provided in the owner handoff. The local checkpoint-boundary and owner-generation
public PEM fingerprints match the supplied abbreviated fingerprints. The
owner-lock intake remains `candidate`; the cycle-pins signature verifies, but
its key remains a local candidate, not an independent trust anchor. The staged
pin approval expires at `2026-12-08T23:13:30Z`. The current trust preflight still
reports `admission_authority=false`, pending policy/boundary/owner-generation/
observer/support trust, and missing fresh signed boundary/cycle-pins approval
fresh coordinated capture with matching isolated restore, and complete current
collector evidence. No storage admission was issued or consumed.
The owner-generation receipt is `verified_not_authorized` with
`rollback_protection=not_provided` and `runtime_admission=not_performed`; the
owner's RSS launch confirmation remains a local audit record requiring runtime
revalidation. The `pin-approval` fingerprint hashes raw public-key bytes while
preflight hashes the PEM encoding of that same key; this encoding difference
does not establish an independent trust anchor. See the dated production
runbook read-back for evidence scope and limits.

### E8 separate NEWS/control-plane Compose pair — 9 December 2026

Added the offline `news_compose_topology.py` validator and deterministic
`news-control-plane-compose-manifest.json`. They reuse the current 0.15.28
`instance_plan` renderers and bind exact service inventories, network membership,
privacy and UTF-8 output hashes for two separate project documents. Control owns
the single internal shared network; the NEWS base project references it by the
same exact name as external and only `profile-api` joins it. The paired output
does not include poll/prepare/model overlays or prove external owner identity or
runtime state. No Docker resources are created; runtime and A22-N stay
fail-closed. Current file hashes are in the dated implementation addendum of
[`reuse-manifest.json`](reuse-manifest.json).

### E8 topology validator hardening — 9 December 2026

The follow-up review pinned exact service-field values, mount/volume/tmpfs,
secret and network options, and requires exact platform/PostgreSQL image refs.
Rendering executes in an isolated `python -I` subprocess from a private copy of
the captured dependency closure and profile bytes. The parent checks imported
paths, validates the returned service documents again, and recomputes artifact
and canonical manifest hashes before returning. Negative tests cover host
mounts/namespaces, environment/command drift, source-module shadowing, captured
byte hash binding, and forged child receipts. This remains an offline validator;
it creates no Docker resources and grants no runtime authorization. Hashes and
the exact test report are recorded in the hardening addendum in
[`reuse-manifest.json`](reuse-manifest.json).
The `python -I` subprocess, reduced environment and copied tree are not an OS or
network sandbox and retain the caller's privileges; use only with reviewed,
hash-pinned source, never as a boundary for untrusted code.

The follow-up bind-path regression changes every generated instance host bind to
long syntax with `bind.create_host_path: false`, including the read-only config
tree; the topology validator rejects autocreate-enabled and incomplete mounts.
The A22 offline source and generated artifact pins were refreshed by rendering
the captured source tree with the pinned Compose 5.5.1 binary and recording its
normalized effective config hash. The current targeted E8 run passed **69/69**
with no skips at 08:02:29–08:02:42 Europe/Moscow. Its receipt, JUnit and log are
under `data/check-runs/e8-bind-mount-final2-20261209/`. Earlier summaries differ
between 10.61 s and 10.85 s and no common receipt was located; the new run is the
current verified result. Runtime mount identity and the final full check remain
unverified.

### E8 bind-path negative test coverage — 9 December 2026

Added regression cases for each of the 11 generated host binds: PostgreSQL data,
profile configuration, and state/media/logs/hourly-article mounts across the
`editorial-db-init` and `profile-api` services. The tests reject
`create_host_path: true`, a missing `bind` object, and a missing
`create_host_path` value. Both configuration mounts also reject short syntax.
The focused suite passed 102/102 with no skips at 08:16:21.334–08:16:35.594
Europe/Moscow; exact receipt/JUnit/log are in
`data/check-runs/e8-bind-mount-coverage-20261209/`. This remains offline
contract-test evidence only; no Docker or VM runtime was started.

### E8 VM113 atomic capacity handoff v2 — 9 December 2026

The VM113 create authorization journal schema v2 stores authorization consumption,
nonce-bound observer receipts, and observer sequence in one SQLite transaction.
A fresh challenge is created after the one-shot intent and the observer receipt is
verified against owner-pinned trust, plan/policy/runtime binding, guest boot,
Docker daemon/data-root, mount identity and reserve floors immediately before
commit. Capacity replay lookups use indexed membership; retained ledger size is
bounded at 100,000 receipts and 256 observer/key scopes. The legacy production
split-ledger consume API refuses, and the production observer exchange adapter
is absent, so create fails closed before reserving intent.

Focused challenge/replay/receipt, authorization and executor tests passed
231 cases with 2 platform skips on Windows; Ruff and `git diff --check` passed.
No VM or Docker action occurred. Anti-rollback/restore fencing, schema-v1 journal
migration and Linux durability remain unresolved production blockers; the
executable plan allowlist remains empty. The full canonical run predates this
code change. Exact file hashes are in the next append-only entry of
[`reuse-manifest.json`](reuse-manifest.json).

### E8 offline consume journal v1→v2 migration — 9 December 2026

Added the explicit, non-production `a22n_consume_journal_migrate.py` importer.
It opens only the exact v1 schema read-only, checks the header/integrity/all rows,
sidecars and poison marker, and copies history into a new schema-v2 SQLite file.
It verifies every row and source/output SHA-256, then creates a no-replace machine
receipt with count and `migration_only_not_antirollback_proof` status. If the DB
was published but the receipt cannot be made durable, the importer leaves it in
place, fails with an incomplete/unknown outcome, and forbids retrying the same
path; manual hash/count reconciliation and a new unique destination are required.

Synthetic importer tests: 11 passed. Ruff and `git diff --check` passed. Windows
tests inject directory-fsync because this environment rejects opening directories
for fsync; no Linux durability claim follows. Migration does not provide external
anti-rollback/restore fencing. No executor/production startup integration, VM, or
Docker action occurred. File hashes are in the next append-only JSON addendum.

### E8 importer hash refresh — 9 December 2026

The append-only refresh addendum records final hashes after subsequent documentation
updates and the combined focused test result (242 passed, two platform skips).
The earlier importer addendum remains unchanged as historical evidence.

### E8 importer serialization and dirfd hardening — 9 December 2026

A new machine addendum pins the source-lock implementation, pinned output-directory
handling, synthetic writer-race regression, current documentation, and targeted
243-pass/2-skip result. The prior hash addenda remain unchanged.

### E8 mandatory dirfd fsync and source-inode binding — 9 December 2026

The newest append-only implementation addendum pins the POSIX mandatory-fsync
behavior and SQLite exact-inode open regression. Windows skips that require
`/proc/self/fd`; Linux runtime acceptance remains open.

### E8 callback boundary and poison-marker pin — 9 December 2026

A new append-only addendum pins the callback-free public API, private synthetic
fsync seam, and same-directory poison-marker descriptor checks. Windows skips the
open-file replacement and `/proc/self/fd` tests; Linux acceptance remains open.

### E8 final canonical check — 9 December 2026

The current 0.15.28 checkout passed the canonical Windows check: 8,526 passed,
230 skipped, no failures or errors. Targeted E8 handoff tests passed 246 with
four platform skips. The run did not exercise PostgreSQL, Linux durability,
Docker/VM runtime, or A22-N. The migration's estimated 1.8–2.2 GiB worst-case
memory use at configured maximum caps is unmeasured and recorded in the E8 README.

### E8 pure nonce-bound receipt signer — 9 December 2026

Added `a22n_capacity_receipt_signer.py` as a pure Ed25519 receipt builder for a
fresh VM113 challenge and a normalized observation. Bounded immutable snapshots
and pre-sign envelope sizing protect against caller mutation and oversized input.
The helper does not gather facts, load keys, persist replay state, contact an
observer, or authorize Docker; production executor wiring remains disabled.
Signer/challenge/replay tests passed 100 with one Windows-only skip, and the
independent security and code reviews found no unresolved signer issue. Exact
hashes and the local-only scope are recorded in the next JSON addendum.

### E8 capacity replay contract repair — 9 December 2026

This append-only record supersedes the temporary combined-journal candidate
described in the preceding historical addendum. The current implementation
keeps `a22n-capacity-replay-v1` separate from authorization consume schema v1.
The VM113 authorization consumer and create entry point fail closed until a
fresh capacity measurement is obtained immediately before create and competing
writers are bounded or isolated. The offline authorization-journal copy helper
is only an unaccepted candidate; it is not a schema migration or operational
replacement. Exact file hashes and focused verification are pinned in the
corresponding JSON addendum.

### E8 nonce-bound capacity receipt v3 network identity — 9 December 2026

Added a separate schema and pure signer/verifier for receipt v3. It signs exact
Docker network IDs together with the daemon ID and requires an exact match to
the independently supplied expected mapping. V2 files and APIs remain intact.
The contract does not collect observations, establish trust, consume durable
replay state, or authorize Docker. Focused combined v2/v3 tests passed 96 cases;
hashes are recorded in the corresponding append-only JSON addendum.

### E8 handoff contract correction — 9 December 2026

The earlier “VM113 atomic capacity handoff v2” entry records a candidate design;
it is not implemented or accepted. The current code retains two separate
schema-v1 SQLite ledgers: authorization consume and capacity replay. Capacity
receipt v3 replay is evidence-only and does not authorize creation. VM113 owner
authorization v4 binds stable plan, policy, runtime and exact network IDs but
not a future receipt hash. Its network map input is a caller claim and its
helper returns a non-executable status. A v2 capacity receipt must not pass a
future VM113 create gate. Anti-rollback, observer transport, final-measurement
fencing and Docker execution remain unimplemented; create stays fail-closed.
The earlier entry and machine hash addenda remain unchanged historical records.

### E8 VM113 receipt downgrade guard — 9 December 2026

The generic replay API remains v2/v3-compatible for evidence-only historical
verification. New VM113 create integration must use the dedicated
`consume_vm113_capacity_receipt_v3` adapter, which rejects v2 before database
access. It remains non-authorizing and its caller-provided verifier arguments
must be derived from validated owner-signed bindings before any create use.
Anti-rollback, observer transport, exact final measurement and writer fencing
remain open. Exact source/doc hashes and focused checks are in the next
append-only JSON entry.

### E8 replay bounds and expiry — 9 December 2026

The v1 evidence replay ledger refuses new entries at 100,000 receipts or 256
observer/key scopes. It never removes replay history automatically. Challenge
and receipt expiry are exclusive. A warm-cache synthetic 100,000-row SQLite
benchmark measured 1.215 s validation and 0.176 s snapshot creation. Python
allocation was measured, but SQLite native memory, process RSS, Linux and
production storage/concurrency were not. This does not solve the separate
anti-rollback or restore problem.
### E8 v2 exact expiry regression — 9 December 2026

The v2 verifier checks the exclusive challenge interval before future-time
classification; equality at expiry is explicitly tested. Focused challenge
suite passed 52 tests. The appended JSON reuse entry contains exact file hashes.

### E8 replay implementation performance boundary — 10 December 2026

The 0.15.28 replay path now checks only the candidate challenge nonce and
canonical receipt digest through their existing SQLite UNIQUE indexes. Its
latest-sequence/request consistency check returns one latest row per observer/key
from a SQL aggregate join rather than materializing the full receipt history in
Python. Full `PRAGMA integrity_check` and row counts remain intentional for
fail-closed integrity and hard-cap enforcement, so total validation/consumption
work remains O(n) up to the configured cap. The earlier 100,000-row warm-cache
measurements are historical synthetic results, not an A/B benchmark of the
current code hash. No current-hash Linux RSS, production-I/O or concurrency
benchmark was run. Preserve replay bounds and evidence; any further indexing
change needs separate correctness and performance checks.

### E8 reuse-hash coverage rule — 10 December 2026

Implementation addenda hash source, test and applicable contract/documentation
files. They do not hash either append-only `CHANGELOG.md`: adding the required
verification record would invalidate a hash of the changelog itself. Historical
addenda retain their original file sets; later verification records use a new
addendum and regression-test that current snapshot instead.

### E8 indexed replay candidate checks — 10 December 2026

### E8 replay optimization canonical check — 10 December 2026

After the indexed candidate lookup change, `python scripts/check.py` passed on Windows Python 3.12.0 with package 0.15.28: all nine stages passed and pytest reported 8,526 passed, 230 skipped, 0 failed/errors, plus one Starlette/httpx deprecation warning. Report: `data/check-runs/20261209T233431Z-38a704bd/report.json`. This local run did not request PostgreSQL and does not establish Linux, VM113, Docker runtime, external observer, or A22-N acceptance.

The 0.15.28 replay verifier now queries the current challenge nonce and canonical envelope digest through existing SQLite UNIQUE indexes. Latest sequence/request-ID agreement is computed with a grouped SQL join and compared to the bounded per-scope sequence table; full receipt history is no longer materialized in Python. The 100,000-row cap, 256-scope cap, `PRAGMA integrity_check`, row counts, transaction, replay history and fail-closed statuses are unchanged. SQLite `EXPLAIN QUERY PLAN` showed indexed SEARCH for the three exact lookups on this host. Targeted replay suite: 29 passed / 1 Windows-only skip. Total work remains O(n) because full integrity and exact cap counts remain. No current-hash Linux RSS/storage/concurrency benchmark, anti-rollback/restore test, live observer transport or VM113 acceptance was performed.

### VM113 read-only capacity snapshot — 10 December 2026

The latest Proxmox UI/QGA view records 15 GiB configured guest RAM with 14.18 GiB
reported used, root filesystem at 95.8%, the 50-GiB application mount at 84.9%,
and the 150-GiB container mount at 74.7%. A second displayed guest IP and an
older VM note conflict with the expected isolated-network identity. Docker
objects, inode usage, guest PSI/swap/OOM and current active processes were not
inventoried. No cleanup or VM change was performed. See the E8 runbook for byte
counts and the explicit limits of this point-in-time read.

### Persistent SQLite anchor review limits — 10 December 2026

Independent review identified path-replacement/TOCTOU and cumulative O(n²)
append-cost risks in the uninstalled SQLite candidate. A different filesystem
device is not a separate trust domain, and path validation at construction does
not protect subsequent pathname reopen. The candidate is not production-ready;
Linux ACL/process-crash/power-loss and restore checks remain open. Details and
the bounded test claims are recorded in the E8 runbook.

### E8 independent security review — 10 December 2026

The candidate SQLite anchor has no trust source outside its rollbackable files,
so restoring matching old snapshots can evade its chain check. Constructor-time
path checks do not prove later pathname-open identity or parent ACLs. The
owner-trust preflight compares caller-supplied network IDs but does not itself
prove fresh held-socket provenance. It remains evidence-only and non-authorizing;
production acceptance requires an external high-water trust source and a live
caller proven against stale, forged, cross-daemon and mutation-between-read cases.

### E8 Docker timeout input ceiling — 10 December 2026

The Docker HTTP helper rejects non-finite, overflow-sized, expired and more
than 60-second timeout/deadline values before creating a socket or timer. The
latest JSON addendum captures the code, tests and runbook without changing
prior evidence hashes.

### E8 Docker socket setup error normalization — 10 December 2026

Socket creation and timeout-setup failures now map to a stable non-authorizing
probe error. The socket setup regression confirms resource cleanup when
`settimeout` fails; the latest JSON addendum pins the implementation, tests and
runbook while retaining earlier snapshots unchanged.

### E8 Docker sampler timeout error normalization — 10 December 2026

Docker API connect timeouts and malformed, oversized or excessively nested JSON
map to stable fail-closed probe errors. Non-finite timeout/deadline values are
rejected before opening a socket. The watchdog cleanup is followed by a final
deadline check. The new JSON reuse addendum records hashes for the source,
regression tests and E8 runbook; the historical evidence entries above remain
unchanged.
### E8 sequential final capacity observations — 10 December 2026

Adds a two-round, non-authorizing coordinator that creates a distinct fresh
challenge for each observation, performs exactly one observer exchange and one
durable verified consume per round, and requires strictly increasing sequence
and observation time. Synthetic tests reject challenge/receipt/sequence replay
and confirm that exchange errors are not retried. The transport is still an
injected seam, so this does not prove live observer provenance or authorize
Docker create.

### E8 sequential final capacity observations — canonical run — 10 December 2026

The exact 0.15.28 checkout passed all nine stages of `python scripts/check.py`
in run `20261210T074850Z-58e9c7d9`: 8,526 passed, 230 skipped, zero failures
or errors; installed wheel 4/4. The JSON addendum pins the helper, focused
tests, canonical reuse-hash regression and documentation. Skips are Linux/
POSIX/cgroup and Windows symlink limits plus absent PostgreSQL DSN. No VM,
Docker daemon, live observer, network, or external send was used.

### E8 current README evidence — 11 December 2026

The Dec 10 implementation addenda remain immutable historical snapshots,
including their original README and other documentation hashes. Tests continue
to verify unchanged implementation and auxiliary-test files; the regression
files that exercise these records retain and assert their original recorded
hashes. Markdown hashes are treated as historical. The first Dec 11 current-
README addendum is retained as its own snapshot; the newest README-only addendum
in the machine manifest pins the current bytes. This documentation hash does
not assert runtime, deployment or A22-N acceptance.

### E8 candidate provenance refresh utility — 11 December 2026

The current A22 input refresh utility captures the declared current input paths
once each into a temporary snapshot, rejects missing/extra records, symlink or
reparse inputs, and per-file identity changes. This is not a cross-file atomic
filesystem transaction. It emits a candidate without modifying the checked-in
manifest by default. The candidate-path full-merge test validates all refreshed
input hashes against the exact render snapshot and confirms generated Compose
and effective-config hashes remain unchanged. VM113 alternate source-bundle
hashes and the incomplete/not-established status are preserved. The machine
reuse manifest records the utility and tests, plus a separate newest README-only
hash entry.
