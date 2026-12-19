# E7 G2 trend-media storage preflight

This is a read-only preparation path for one paused `trend_media` instance. The
preflight helper accepts the exact candidate bytes for `policy.json`,
`collector.json` and `readiness-plan.json`, checks their instance-scoped hashes,
signing key, runtime policy shape, full nine-component layout and PostgreSQL /
readiness bindings, then reports `candidate_only`. It never collects metrics,
creates or signs `policy.json`, `snapshot.json` or `snapshot.ready.json`, calls a
publisher, submits a model job, or authorizes execution. The ordinary
`storage_admission.check_storage_admission()` remains the runtime gate.

## Current destination evidence

The read-only VM113 preview at
`data/check-runs/vm113-e7-g2-destination-44b723ef500a-status.json` reports a
paused profile revision for instance `trend-synthetic-64bf71a32c09`,
`sha256:7d3b8821bad55cddcd1a8a283907efcc314a71293af59981697b34535b181d91`,
and disposable database `e7_wan_g2_64bf71a32c09_fixture`. It has one disabled
source and no media schema. This proves a paused profile/database destination,
not media storage admission, a backup/restore, C05 output, or model readiness.

The read-only filesystem receipt
`data/check-runs/vm113-e7-g2-storage-initial-volumes.json` identifies ext4
mounts `/` (`8:1`), `/srv/editorial-containers` (`8:16`) and
`/srv/max-postiz-e1` (`8:32`). Treat these as mount inventory only. Their free
space sample is not a storage budget, and no model weights or application bytes
may be attributed to an instance volume without an observed path and mount ID.
In particular, confirm the actual Docker volume location for the generation
output and the host path used by C05 before assigning either to a budget.

A separate VM113 restore receipt,
`data/check-runs/vm113-e7-g2-destination-backup-restore.json`, reports a
successful backup of the destination control database to a distinct
`/srv/max-postiz-e1` ext4 archive, then restore into a no-network PostgreSQL
16.15 scratch container with fresh anonymous PGDATA. It checked the exact
paused revision/config and restricted-role SELECT/RLS
behavior while preserving the no-delete-revisions rule. This is valid evidence
for that destination DB only. It does not cover a media schema, durable media
journal, C05/raw objects, the other required storage components, or D11 support
evidence; do not repeat this control-DB restore as though it covered those.

## Reusable code path

The new pure helper is `trend_storage_preflight.preflight_runtime_inputs()`.
It reuses the existing policy validator and signature verifier but takes bytes
and trust pins from its caller. A successful result explicitly has
`status=candidate_only`, `runtime_admission=not_assessed`, and
`model_authorized=false`, plus the live evidence still needed. It rejects
declared absent components: the current collector cannot attest their absence.
Tests construct ephemeral signed objects in memory only; they do not write a
bundle or install keys.

For eventual runtime use, reuse the existing v2 path without changing its gate:

1. Establish the exact per-instance mounts, database cluster/system identifier,
   database names, restricted observer role, media-journal relations, C05
   endpoint and service identities. Keep policy, support, boundary and observer
   key IDs separate for the instance; supply only their scoped public-key files
   to runtime readers. Do not reuse the E8 synthetic-test keys or seed output.
2. Keep the completed control-DB restore receipt scoped to the control DB.
   After the media schema and durable journal exist, separately record their
   real `postgres_database` and `postgres_wal` measurements. Make an
   independently verified backup of that DB, WAL dependencies and any
   finalized media/C05 objects to a separate archive location, then restore
   into a fresh disposable target and read back exact IDs and hashes. Issue
   media recovery receipts only from that completed round trip.
3. Measure finalized C05/media/raw bytes through the actual artifact store and
   record the matching host storage path/mount. A paused profile with no media
   schema has no generation output to measure; do not substitute empty
   directories or zero counters.
4. Build and approve a `storage-policy-v2` for `profile=trend_media` and the
   exact instance, with current complete D12 evidence and measured budgets.
   Bind the collector config SHA and observer image/config pins into the
   policy. Obtain independent boundary and backup/restore evidence, then signed
   support evidence.
5. Run the existing snapshot publisher only after the actual inputs are ready.
   It invalidates the prior ready marker first, publishes a signed snapshot,
   then writes `snapshot.ready.json` containing the snapshot SHA. Verify with
   the existing `required` admission path while the profile remains paused;
   do not submit a model job as part of this verification.

`storage_application_evidence` must independently observe all four required
services: `editorial_db`, `job_api`, `artifact_store` and
`durable_attempt_journal`. The generic 0.15.28 Postiz-only API health response,
the actual C05 artifact-store health endpoint, the scoped DB readiness check and
the exact media-journal relation can satisfy these only if those services are
present and ready for this instance. The S04 recipe `job-api` is not a
substitute for the generic Postiz-only API. Missing or unready critical services
remain blocking.

## Reduced topology: current limit

Runtime policy still requires all nine component IDs: PostgreSQL database,
PostgreSQL WAL, C05 media/raw, Postiz, Temporal, search, backup/archive, Docker
and temporary storage. The snapshot schema has a `not_applicable` row state,
but `storage_component_metrics` currently emits only measured or unavailable
rows. An unavailable row blocks; omission also blocks. Do not call missing data
`not_applicable`, and do not synthesize zeroes.

If the exact paused G2 topology omits Postiz, Temporal or search, the smallest
safe future collector extension is an explicit applicability declaration in
the collector layout, whose full bytes are already hash-pinned by the signed
policy. The declaration would name each omitted component, the exact instance
and rendered project/source hash, and a separately verified runtime inventory
receipt proving the service is absent; the observer would then emit that
component row as `not_applicable` with null counters. The row set must still
contain all nine component IDs, and all four critical services must still be
`ready`. This extension is not implemented here. Until it has a versioned schema,
independent inventory verification and regression tests, reduced-topology
admission must fail closed.

No live backup/restore, policy approval/signing, snapshot publication, storage
admission or model submission is claimed by this offline preflight.

## Applicability evidence verifier (candidate only)

`trend_storage_applicability.verify_reduced_topology_applicability()` now verifies an offline, versioned pair of signed artifacts for a narrowly reduced topology. The signed declaration binds the exact signed policy SHA, policy-pinned collector SHA, source-manifest SHA, rendered Compose JSON SHA, instance/project, expected service inventory, absent component set, host and daemon identity. A distinct inventory signer binds a fresh, complete container inventory to that declaration and the same hashes/identities. Public-key hashes, source/Compose hashes, host ID, and daemon ID are explicit out-of-band trust inputs; synthetic test keys are not runtime trust.

Only `postiz`, `temporal`, and `search` can be declared absent, with fixed component-to-service mappings. The verifier rejects a matching Compose service, a matching inventory container, stale/incomplete inventory, unexpected services, changed hashes, duplicate container IDs, or mismatched host/daemon. Its `not_applicable` rows are candidate evidence only: `snapshot_rows_emitted=false`, `usable_by_snapshot_publisher=false`, `runtime_admission` is not changed, and the existing full-nine-component/full-four-critical-service requirement remains unchanged.

The verifier does not assess G2 job API or durable attempt-journal readiness. In particular, the generic S04 job API `/health/ready` response is not evidence that the video job route or durable attempts work. No trusted real declaration/inventory keys, source/Compose pins, or live observer receipt are installed; no runtime wiring or storage admission is enabled. Full media/C05 backup and restore support, all four critical-service evidence, D11 support, snapshot publication, and model-gate readback remain outstanding.

## Локальная проверка восстановления, 8 декабря 2026 года

В PostgreSQL 16.15 с агентом 0.15.28 создан синтетический журнал с
состоянием `submit_unknown`. После `pg_dump` и `pg_restore` в чистую базу
совпали запись задания и все три события. Повторный claim распознан как
дубликат, состояние журнала сохранилось, вызовов генератора не было.
Локальная квитанция находится в игнорируемом
`data/check-runs/e7-media-journal-restore/restore-readback.json`.

Тот же архив проверен по SHA-256 и восстановлен на VM113 в отдельной
PostgreSQL без сетевого доступа. Штатный контейнер генерации 0.15.28
подтвердил `submit_unknown` и три события. Повторный claim не изменил их.
Квитанция VM113 сохранена рядом с тестовым архивом. Временная база удалена.

Отдельно 44 теста C05 прошли в Linux-контейнере без сети. Проверены экспорт,
запечатывание восстановленного checkpoint и сохранение ID, метаданных и байтов.
Другие тесты проверили передачу байтов C05 на техническую проверку. Эти прогоны
покрывают отдельные механизмы. Общий снимок для точного экземпляра G2,
подписанный допуск и запуск генератора остаются открытыми.
