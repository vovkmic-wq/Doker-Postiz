# D10–D12 storage governance — 28 ноября 2026

## Current implementation slice

The exact 0.15.28 based `storage_governance` module evaluates a caller-supplied
`storage-snapshot-v1` against a revisioned `storage-policy-v1`. It is pure and
read-only. `plan_retention` yields `archive_candidate` / `expire_candidate` or
`preserve`; it never changes a database, archive, filesystem, backup, WAL or C05
object and never calls the C05 authorizer.

The synthetic policy sample is
[`profiles/examples/storage-policy-news-synthetic.json`](../profiles/examples/storage-policy-news-synthetic.json).
The contracts are
[`storage-policy.schema.json`](../profiles/storage-policy.schema.json) and
[`storage-snapshot.schema.json`](../profiles/storage-snapshot.schema.json).
The optional one-shot Compose service is
[`compose.storage-governance.yaml`](../profiles/compose.storage-governance.yaml).
It has no network, database credentials, C05 credentials, sender credentials,
Docker socket or writable host path. It reads JSON inputs from one read-only bind
mount and writes its report to stdout; redirect output only to a private ignored
runtime path.

Volume free bytes and inode are the authoritative capacity view. PostgreSQL
database/relation/WAL counters and named component paths (C05/media/raw, Postiz,
Temporal, search, backup/archive, Docker and temporary files) are separate views
and must not be added to volume usage. `pg_total_relation_size` is accepted only
for non-TOAST user tables; WAL is recorded separately at cluster scope. Shared
volume consumers must match the policy exactly. Reserve calculation includes the
measured peak plus WAL/temp/restore/log/backup-build bytes and inode reserves.
The report exposes growth rate and projected hours to the hard floor when there
are at least two distinct observations.

## Dry-run policy

Missing metrics, policy classes and mounts fail closed. Missing policy classes
are reported as `unbudgeted_preserve`; no expiry is inferred from absence of a
policy. Soft thresholds return warning gates; hard thresholds, stale metrics,
missing mounts, unavailable components and unsafe relation accounting block new
collection/preparation/generation. Send remains subject to existing policy and
durable attempt behavior, and blocks when the durable journal or its database
is unavailable or capacity evidence is unsafe. Stale backup/restore blocks
retention planning/apply, not read-only reconciliation.

Retention records preserve active references/holds, unknown, sending, quarantine,
dispute, claims, approvals, dispatch, receipts, pins, used/cancelled items without
the exact hot dedupe key, and all classes without explicit policy. An existing
archive reference remains preserved until read-back/restore is proven and C05
purge is authorized through its existing path. A dry-run candidate is never an
instruction to delete.

## Not yet accepted

This slice does not collect live metrics, query PostgreSQL, reconcile bind mounts,
produce a coordinated cross-service checkpoint, create or restore an archive,
authorize C05 purge, perform VACUUM, rotate backup dependencies, or demonstrate
physical disk reclamation. It does not yet prove the complete per-table/path data
registry for each profile. Its policy is `synthetic_only=true`; no production
threshold or retention period has been selected. VM113 validation is postponed
until the active 72-hour D12 window ends. VM112 and working services remain
untouched.
