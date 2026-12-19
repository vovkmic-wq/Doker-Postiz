# D10–D12 storage governance — 29 ноября 2026

## Current implementation slice

The exact 0.15.28 based `storage_governance` module evaluates a caller-supplied
`storage-snapshot-v1` against a revisioned `storage-policy-v1`. It is pure and
read-only. `plan_retention` yields `archive_candidate` / `expire_candidate` or
`preserve`; it never changes a database, archive, filesystem, backup, WAL or C05
object and never calls the C05 authorizer.

The optional CLI flag `--retention-review <file>` accepts exactly one archived
caller-supplied record snapshot, its expected row revision and C05 proof; it emits a
deterministic `retention-review-proposal-v1` bound to policy, storage report, record,
asset and archive checkpoint digests. It re-evaluates archive eligibility from the
supplied snapshot and requires the C05 proof to match exact asset revision, hash,
size, instance, policy and separate volumes. The storage report must pass its
backup/restore gate and match the record instance. Neither report nor row snapshot
is independently signed by this CLI, and the C05 proof hash is unkeyed integrity
metadata rather than authentication.
The output is always `review_required`, `apply_allowed=false`,
`source_removal_allowed=false`, and `purge_authorization_required=true`. Before any
future execution, `preflight_retention_review_proposal` can rebuild the artifact from
caller-supplied current policy, row/revision, C05 proof and storage report; a changed
pin/hold or row revision makes the preflight fail. This remains an offline stale-input
check, not an authoritative DB read. A separate implementation must still reread the
current row, recheck holds/references/dedupe and invoke the existing C05 authorizer
under lock/CAS immediately before mutation. The proposal/preflight path itself has
no apply, SQL, filesystem deletion or C05 mutation path.
Proposal construction also checks the numeric age of the capacity sample, verified
backup and restore test against the pinned policy limits; a caller-supplied ready
boolean cannot override a stale or missing age value.
Proposal and preflight independently check the observation timestamp against
the current clock. Time elapsed after report evaluation also ages the backup
and restore evidence. A previously valid report can therefore expire between
review and preflight.

The synthetic policy sample is
[`profiles/examples/storage-policy-news-synthetic.json`](../profiles/examples/storage-policy-news-synthetic.json).
The contracts are
[`storage-policy.schema.json`](../profiles/storage-policy.schema.json) and
[`storage-snapshot.schema.json`](../profiles/storage-snapshot.schema.json).
Retention input rows follow
[`retention-record.schema.json`](../profiles/retention-record.schema.json): an
existing C05 archive reference requires a positive exact `asset_revision`; legacy
read-back/restore booleans are descriptive only and do not validate archive proof.
The C05 evidence envelope is described in
[`c05-archive-restore-proof.schema.json`](../profiles/c05-archive-restore-proof.schema.json).
The non-executable review artifact follows
[`retention-review-proposal.schema.json`](../profiles/retention-review-proposal.schema.json).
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
for non-TOAST user tables. Read cluster WAL once per snapshot and attach that
reading to each database in the cluster. In the output, use `postgres_clusters`
for one WAL total per cluster. The per-database WAL field remains a compatibility
view of that same reading. Different WAL readings for one cluster make its total
`null` and block admission and retention review as unsafe. A duplicate
cluster/database pair invalidates the snapshot. Shared
volume consumers must match the policy exactly. The hard floor is the larger of
the configured floor and 25% of the measured peak plus WAL/temp/restore/log/
backup-build byte and inode reserves.
The report exposes growth rate and projected hours to the hard floor when there
are at least two distinct observations.

## NEWS runtime admission preparation

`profiles/storage_admission.py` is a read-only adapter over the existing evaluator.
The NEWS poll overlay sets `EDITORIAL_STORAGE_ADMISSION_MODE=required` and mounts
the per-instance input directory read-only; the prepare overlay does the same.
Collection checks admission after due/activation reads but before durable poll
lease or fetch. Preparation checks a valid, read-only preview before creating a
new claim or calling a model/Hub ingestion. Existing active claims are recovered
before that check; read, preview, digest, terminal claim, and reconciliation paths
remain available. A deterministic preview-language rejection still records its
terminal claim so the same unsuitable item is not reconsidered every cycle.

An `allowed_with_warning` collection decision limits `run_cycle` to one concurrent
source; each due source then rechecks the snapshot immediately before its lease.
Each evaluated decision hashes the exact raw `policy.json` and `snapshot.json`
bytes. For an admitted poll, the compact receipt is committed with the immutable
poll event state and covered by its existing `state_hash`; for preparation it is
written with the initial immutable claim event before model/ingestion. The returned
warning remains bounded to the decision code and policy ID/revision; raw policy,
snapshot contents, and paths are never copied into application logs.

Unset mode remains a compatibility path for existing unit harnesses only; a
configured input directory without a mode and any unknown mode fail closed.
`synthetic_test` requires `E8_SYNTHETIC_TRANSPORT=1` and an explicitly synthetic
dry-run policy. `required` accepts runtime `storage-policy-v2` and `storage-policy-v3` and
`storage-snapshot-v2` with matching instance/profile/policy revision, full component
coverage and exact collector identity. The deployment must provide
`EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256` matching the exact policy bytes and
separately provision trusted Ed25519 public keys/key IDs for the policy authority
and observer through Compose secrets. Both signatures cover canonical UTF-8 JSON
with the `signature` member removed. Missing keys, signer mismatch or altered payload
blocks. V2 also requires a complete 72-hour measurement envelope, registry coverage,
per-volume measured peak evidence, backup/restore receipt hashes and an explicit
approval record. D12 evidence may be at most seven days old; a policy is valid for
no more than seven days. V1 remains unchanged and synthetic-only.

The measured envelope also records `minimum_guest_elapsed_fraction`, the observed
guest monotonic uptime divided by UTC wall duration. The E8 capacity summary requires
an explicit minimum ratio before it can report a capacity pass; a missing threshold
means `not_assessed`, and an observed ratio below it fails. The CLI accepts this
threshold from its caller and does not authenticate it. A production decision must
compare it with the current signed runtime policy and verify observer-signed evidence;
a synthetic regression threshold is not a production budget. This correlation
prevents a long host wall-time window from masking a stalled guest clock while
retaining monotonic guest time for rate calculations.

The v2 test fixtures are synthetic contract fixtures, not D12 observation, trusted
approval, backup/restore proof, or runtime policy. A SHA-256 pin detects content
drift; Ed25519 signatures authenticate the exact payload to deployment-provisioned
keys. Unit tests generate ephemeral private keys per process; no reusable test
private keys are stored in the repository. Before signing, the policy authority must
read and verify the exact report, complete registry, backup/restore receipts, and
approval record (authorized principal, policy ID/revision and scope); the observer
key must remain exclusive to the pinned collector. Hashes inside a signed policy do
not replace reading and checking their referenced artifacts when issuing that policy. No
production thresholds have been selected. Do not deploy test fixtures or relabel
synthetic thresholds as measured budgets.

## Runtime storage-policy-v3 continuity — 12 December 2026

The additive `storage-policy-v3` contract permits an absent policy lifetime only
for the exact tuple `continuity_mode=collection_only_until_revoked`,
`instance_id=news-ru-production-vm113`, `profile=news`, and the signed operation
list `[new_collection]`. An optional collection bootstrap is accepted only with
the existing exact VM113 bootstrap marker and `throughput_per_hour=null`. All
other v3 policies require the ordinary bounded `valid_from`/`valid_until` pair.
Unknown fields, other profiles/instances, wider operations, and malformed
bootstrap scopes fail closed. The v2 byte contract is unchanged.

Continuity does not make measurements or publication permanent. Every collection
still needs freshly verified policy and observer signatures, the deployment's
exact policy-byte SHA pin, a matching `snapshot.ready.json`, and the full current
capacity evaluation. Stale bytes/inodes, missing or changed mounts, incomplete
PostgreSQL/WAL/component coverage, stale backup/restore evidence, and hard-floor
conditions continue to block collection. Preparation, generation and sending
remain denied by this policy. `cycle-pins` retains its independent bounded
issued/expiry checks; this policy schema does not renew or bypass pin expiry.

This is a local contract/code change only. It has not been signed, deployed or
applied to VM113 and does not authorize a live poll. The current retention
planner and archive review remain non-applying/dry-run paths: choosing the oldest
eligible records can be reported as a plan, but production auto-purge is not
implemented. Any future automatic reclamation must select oldest explicitly
retention-authorized records, archive and verify required packages first, and
recheck holds/links/claims/dedup history under the existing C05 authorizer/CAS.
It must fail closed when archive evidence or the authorizer is unavailable; active,
unknown, quarantined, held, and hot dedup/history records remain protected.
NEWS collection/preparation and Trend Media image/video generation now use the
runtime admission adapter in production Compose `required` mode. Both generation
workers check immediately before
creating the durable submit claim and call to ComfyUI; a blocked decision leaves
the job prepared, and an admitted decision is persisted with the immutable claim
event. Existing submitting/unknown reconciliation, polling, read and QA paths do
not require a new admission receipt. The per-profile Compose services require the
runtime policy pin, trusted key IDs/public keys, and a read-only admission mount.
Every allowed/warning claim is serialized by a per-instance PostgreSQL transaction
advisory lock under explicitly set `READ COMMITTED`, so active-job visibility is
refreshed after any lock wait. Only `warning` counts active jobs and holds new work
while another job is `submitting`, `submit_unknown`,
`submitted` or `running`; an unknown outcome therefore continues to consume the
single-generation allowance until reconciliation.
The shared adapter still returns its legacy unset-mode compatibility result,
but both Trend Media runners reject it because it is not an admission receipt.
Tests inject an explicit synthetic receipt; unset mode is not a production option.
NEWS source polling uses a separate registry-v7 admission issuer. It reads and
verifies the live signed policy, snapshot and ready marker itself while holding
the snapshot lock, then asks PostgreSQL for one short-lived, per-instance
assertion. The poll worker cannot submit receipt JSON or call the issuer DB
function. The DB consumes the assertion atomically with the durable lease and
copies the exact receipt JSONB into an immutable lease event. The worker must
read that event back and validate its exact scope before fetching the source;
an absent or invalid receipt is `lease_unknown` with no network fetch. Issuer
RPC has no published port, uses a dedicated internal worker/issuer network and
a profile-specific bearer secret. Its HTTP concurrency and socket time are
bounded. Registry v6→v7 migration is explicit and leaves prior rows unchanged.
This implementation has local checks only; PostgreSQL migration/grants and
VM113 runtime acceptance remain open. No signed production snapshot is issued
by this change.
Recipe job claims now use the same runtime adapter at the S04 C04 boundary. A new
accepted Recipe job is checked after selection and before claim-request insertion,
state transition, or C03 bind. Admission receipt is stored on the durable
`claim_request`; replay of an existing request bypasses a new capacity check and
uses the stored receipt. A warning permits only one active Recipe claim across
S02/S08/S09/S10/S19/S20 per instance. Blocked work remains accepted and can be
claimed later; read/recovery paths remain available. The Recipe job-api Compose
requires the exact policy pin, trusted public keys, and a read-only input mount.
S04 rejects the shared adapter's legacy `disabled` decision; an unset or missing
mode cannot issue a Recipe claim.
Finance historical batch ingestion now checks `new_collection` after validating
the canonical batch digest/instance and after looking for an exact committed replay,
but before fact writes. Its schema-v4 append-only `ingest_batches` ledger stores the
receipt, digest, fact count and result counts atomically with imported facts. Replays
reuse the saved result and receipt. `finance-ingest` Compose requires the signed
read-only policy inputs; preview and schema migration remain read/administrative
paths. Schema migration accepts only the exact known v3 DDL digest and applies v4
additively. The profile does not fetch market data or send publications.
On VM100, the exact 0.15.28 initializer migrated a synthetic Finance v3
database to v4 in PostgreSQL 16.15. Only the historical SQL schema was used to
seed v3. Its digest matched the pinned value. An incorrect digest was rejected
before the batch table appeared. Independent reads confirmed that both old
facts and the conflict kept their exact values and timestamps. The append-only
trigger rejected an update. The scoped writer recorded one new batch with a
durable admission receipt, and replay left one new fact and one batch.
Receipt `data/check-runs/news-ru-cpu-vm100-20261201/finance-v3-migration-receipt.json`,
SHA-256 `dbec3275d0267f1327115b0a7e0d7e78032b6e68c2251d7de15c0498d2fea4c4`.
The isolated database container was removed. Finance profile acceptance with
models, market sources, and the reviewed production policy remains open.

## Dry-run policy

Missing metrics, policy classes and mounts fail closed. Missing policy classes
are reported as `unbudgeted_preserve`; no expiry is inferred from absence of a
policy. Soft thresholds return warning gates; hard thresholds, stale metrics,
missing mounts, unavailable components and unsafe relation accounting mark the
new collection/preparation/generation gates blocked in the report. NEWS consumes
collection/preparation, Recipe S04 consumes `new_preparation` for durable job
claims, and Trend Media consumes `new_generation` for image/video submissions.
Finance historical batch ingestion consumes `new_collection`; sender code does not
use capacity admission.
Send remains subject to the existing policy and durable-attempt behavior;
the report marks it blocked when the durable journal or database is unavailable
or capacity evidence is unsafe. The report's `retention_apply` gate requires
fresh backup and restore, complete safe accounting and the hard byte and inode
reserves. A per-class budget overrun can still lead to review of a concrete
archive package when those checks pass. `plan_retention` may emit dry-run candidates;
neither operation mutates data. Read-only reconciliation remains available.

On isolated VM100, the exact 0.15.28 storage-report image ran without network
access on a 2 MiB tmpfs with 1,024 inodes. The kernel returned `ENOSPC` for
bytes and inodes independently. The CLI warned at the soft floors, blocked
collection, preparation, generation, send admission and retention review
at the hard floors, and returned to allowed once the test data was removed.
It also blocked a missing mount, stale capacity, unsafe PostgreSQL accounting
and an oversized configured WAL reserve. Only filesystem counters were read
from the live test container. PostgreSQL, backup and other component data
were synthetic inputs. See
`data/check-runs/d11-docker-capacity-vm100-20261201/receipt.json`,
SHA-256 `23eabaa9e3e2a4b2e8e208cf2d2a8e54663f81cbfe7421397326aa6245feed37`.

The separate VM100 PostgreSQL 16.15 rehearsal measured real database and WAL
sizes. It used the pinned image and separate Docker tmpfs mounts for PGDATA
and WAL. The network was disabled. The controller used
`pg_database_size`, `pg_total_relation_size`, and `pg_ls_waldir`, with free
space read from each mount independently. A synthetic replication slot
retained WAL generated by test writes. The WAL mount held 24 MiB. The
0.15.28 storage-report CLI warned at the 7 MiB soft threshold and blocked
collection, preparation, generation, send admission and retention review
at 4 MiB free. The baseline row remained readable at that point. A separate
unguarded synthetic workload exhausted the WAL mount, and PostgreSQL logged
`No space left on device` for `pg_wal`. The rehearsal container was removed.
Backup timestamps and non-PostgreSQL components were synthetic. No sender
ran, and this did not exercise crash recovery or the production collector.
Receipt `data/check-runs/d11-postgres-wal-vm100-20261201/receipt.json`,
SHA-256 `6bb59ee813fddb816eb75d3eb334aee80f07ae0a053f6d2eff7e501c11791224`.

A second isolated VM100 run measured two PostgreSQL 16.15 databases in one
cluster. The storage CLI returned two database rows and a single cluster WAL
total of 10 MiB. A one-byte discrepancy injected into the second database's
WAL view blocked all five gates. Non-PostgreSQL counters remained synthetic.
Receipt `data/check-runs/d11-wal-clusters-vm100-20261201/receipt.json`,
SHA-256 `507061f0aff5db170fb766f68eacb585cb6314c696ee1152a0c805b6d4eb0191`.

### PostgreSQL snapshot collector

The same storage image includes `storage_postgres_metrics`. Run it against a
single configured primary, with a mount containing the dedicated observer's
libpq passfile. Inside the image:

```sh
/opt/venv/bin/python -m storage_postgres_metrics \
  --cluster-id "$CLUSTER_ID" --system-identifier "$SYSTEM_IDENTIFIER" \
  --host "$POSTGRES_HOST" --port "$POSTGRES_PORT" --role "$OBSERVER_ROLE" \
  --passfile /run/secrets/storage_pgpass \
  --database "$WAL_OBSERVER_DATABASE" --database "$SECOND_DATABASE"
```

Give the login CONNECT and EXECUTE on `pg_catalog.pg_control_system()` in the
listed databases. It also needs EXECUTE on `pg_catalog.pg_ls_waldir()` in the
first database only. Use a dedicated login without role memberships and without
access to application tables. The CLI refuses replicas, wrong system
identifiers, unexpected users and privileged or member roles. The transport
must be the declared internal endpoint. The passfile is a private read-only
mount readable by the collector UID and acceptable to libpq.

The command returns `{"postgres": [...]}` only when every database is checked.
It reads WAL once and ranks the ten largest physical user relations per database
with indexes and TOAST included in their owning table. PostgreSQL's native
catalog APIs provide these measurements. The fragment still needs the mounted
volume and component metrics and the signing path before runtime admission.
[PostgreSQL 16 administration functions](https://www.postgresql.org/docs/16/functions-admin.html)

On VM100, the exact 0.15.28 image used a dedicated SCRAM login through a private
Unix socket to read two PostgreSQL 16.15 databases. Direct table reads were denied.
The reported table size including index and TOAST agreed with an independent
query. The collector rejected a foreign system identifier and a login that
was then granted `pg_monitor`. The transient database container was removed.
Receipt `data/check-runs/d11-postgres-collector-vm100-20261201/receipt.json`,
SHA-256 `c74c4ee4f4014a9557a503846e513e9571e6f4710b3ac39bb158bc38dbc71e79`.

### Linux mount snapshot collector

The storage image includes `storage_volume_metrics`. Run
`/opt/venv/bin/python -m storage_volume_metrics --layout /run/inputs/volumes.json`
in the mount namespace that has access to the intended volumes. Provide an
operator-verified read-only layout for that namespace. Example shape with
illustrative device and directory values:

```json
{
  "schema": "storage-volume-layout-v1",
  "volumes": [
    {
      "volume_id": "news-data",
      "mount_path": "/srv/editorial",
      "mount_root": "/editorial",
      "device": "8:32",
      "consumers": ["postgres", "c05"]
    }
  ]
}
```

`mount_root` is the directory within the backing filesystem. It is usually
`/` for a whole filesystem and can differ for a bind mount. Pin it and
`device` from the reviewed deployment mapping. Device numbers can change
after a reboot or reprovisioning. Resolve and verify the new mapping before
updating the layout. Never infer the pin from whichever directory currently
occupies the expected path.

The collector opens the path without following symlinks and ties its mount
ID to the exact mount point, device and root in Linux `/proc`. It reads byte
and inode counters from that descriptor and reopens the path to detect a
replacement during measurement. Missing mounts, identity mismatches and
aliases of the same device prevent any output. Declare one volume with
multiple consumers for shared capacity. The output `{"volumes": [...]}` is a
fragment. The full runtime snapshot still needs component usage, verified
backup and restore evidence, and signing.
[Linux proc filesystem documentation](https://docs.kernel.org/filesystems/proc.html)

On VM100, the exact 0.15.28 storage image measured a 2 MiB tmpfs with 1,024
inodes and a separate read-only ext4 bind mount. Writing one 8 KiB file
decreased both counters by the expected amount and removal restored them.
The collector refused a regular subdirectory, a symlink, a wrong device,
a wrong bind root and duplicate device aliases. Receipt
`data/check-runs/d11-volume-collector-vm100-20261201/receipt.json`,
SHA-256 `8793d0e6320eee38313a4bd21de69a7d40f1ff03df27e0bbf30b6dd647c03b84`.

### Linux component usage collector

On VM113, the ext4 UUIDs stayed stable across the 6 December reboot, but
Linux changed the device numbers of the root and Docker mounts. Refresh the
boot-specific layout after matching the expected mount path, filesystem UUID
and filesystem root. Keep the collector's exact device check enabled. An older
layout was rejected with `STORAGE_MOUNT_IDENTITY_MISMATCH`; the refreshed
layout measured all three mounts and the available synthetic NEWS WAL, Postiz
uploads and Elasticsearch paths. These observations cover those paths only.

To prepare the layout, use `storage_volume_metrics --layout <uuid-layout>
--resolve-pinned-ext4-layout`. The input uses schema
`storage-volume-ext4-uuid-layout-v1` and the usual `volumes` fields with
`uuid` in place of `device`. Supply the ext4 UUIDs from independently
verified deployment records. The command emits a `storage-volume-layout-v1`
document for the current boot after validating the exact mount. When the
layout becomes part of a signed collector configuration, regenerate and
approve the configuration and its policy pin before deploying it.

Run `/opt/venv/bin/python -m storage_component_metrics --layout /run/inputs/components.json`
from the same read-only filesystem view. The layout uses
`schema: storage-component-layout-v1`, the same pinned `volumes` list, and
`components` entries with `component_id`, `volume_id` and absolute `path`.
Each component path must be a directory on its declared mount. Give the
observer only the list and traversal rights required by these paths.

The collector reads allocation metadata (512-byte `st_blocks` units) and
counts each inode once in a component view. It counts symlink and FIFO
metadata without accessing their contents and refuses nested mounts. Directory
changes, access failures or an exceeded scan budget result in
`state=unavailable` with both counters null. Configure
`--max-entries` per component and `--budget-seconds` for the whole run.
This is a live metadata scan. Overlapping views, shared extents and open-but-deleted
files can make their totals differ from the actual mounted-volume counters.
Use mounted-volume free space as authoritative for admission. The collector
produces only the `components` fragment.

For a component bind that exposes a path on an already-counted shared volume,
`storage-component-layout-v2` may add an optional `scan_mount` object to that
component: exact `mount_path`, `mount_root` and `device` pins. The component
path must be within that scan mount, and its device must exactly equal the
declared owning `volume_id` device. The collector verifies the bind mount
through `storage_mount_identity`; it does not add a second capacity-volume row,
and it omits `scan_mount` from the storage snapshot component row. Version v1
keeps its original exact fields and same-mount behavior; it rejects the v2
metadata. The signed collector config still binds the exact layout bytes, so
any v2 adoption needs a newly reviewed config pin.

This v2 bind metadata is currently supported by `storage_component_metrics`
only. `storage_class_metrics` still scans policy paths through the owning
volume mount, and the G2 `trend_storage_preflight` validator still accepts only
layout v1. Do not use v2 for class-budget collection or a preflight path that
has not been separately updated and tested; those consumers must add their own
versioned bind validation before deployment.
[Python 3.12 filesystem interfaces](https://docs.python.org/3.12/library/os.html)

On VM100, the exact 0.15.28 storage image measured 8 KiB and five unique inodes
in a synthetic directory containing a hard link, a sparse file, a symlink
and a FIFO. A nested mount and an artificially low scan limit each yielded
unavailable counters. The normal evaluator blocked all five gates when
the nested Postiz component was unavailable.
Receipt `data/check-runs/d11-component-collector-vm100-20261201/receipt.json`,
SHA-256 `b453d800cc7142afc0030eff4fd778ecb36c3bbe7a176795989664a9425ec550`.

### Signed snapshot assembly

`storage_snapshot_producer.produce_storage_snapshot` verifies the exact
deployment policy pin and authority signature before collecting. It verifies
the signature of a separate support authority and binds its application
counters and recovery timestamps to the exact policy and instance.
`storage-support-evidence-v2` carries the digests of the verified backup,
its matched successful restore and the signed checkpoint boundary. The
producer checks the boundary digest against the current cycle pin before
collecting. A signed v1 attestation cannot publish new readiness.
The publisher also checks the SHA-256 of the exact `support.json` bytes
against the digest returned by that cycle's issuer. An otherwise valid
attestation for the same boundary cannot replace those bytes.

The producer calls trusted readers for PostgreSQL, volumes and components.
It validates the combined v2 envelope before signing, rejects incomplete
or unsafe evidence, and retains measured hard-floor refusals in a signed
snapshot. The snapshot time uses the older support observation so a slow run
cannot refresh stale evidence. The snapshot ID binds the exact support
attestation and metrics. The policy, support and observer keys must differ.
Tests used ephemeral keys and passed the result through ordinary required-mode
admission.

The Linux entrypoint `storage_snapshot_publish` invokes the three collectors
directly and publishes one observation. In the storage image run:

```sh
/opt/venv/bin/python -m storage_snapshot_publish \
  --inputs /run/admission --evidence /run/evidence --keys /run/keys \
  --policy-pin "$POLICY_SHA256" --image-digest "$VERIFIED_COLLECTOR_IMAGE_DIGEST" \
  --boundary-pin "$BOUNDARY_PIN" --support-pin "$CURRENT_ISSUER_OUTPUT_SHA256"
```

Mount separate directories. The observer alone can write the admission
directory, and consumers mount it read-only. Its `policy.json` is managed
by deployment. The observer writes `snapshot.json` with private permissions,
so run the consumers with the matching UID. Mount the evidence and key
directories read-only. The keys directory contains `policy.pub.pem`,
`support.pub.pem`, `observer.pem`, and the declared libpq passfiles.
Provision the observer key and passfiles as private files.

The evidence directory contains `support.json` and `collector.json`.
The signed policy pins the exact bytes of `collector.json`. Its
`storage-collector-config-v1` fields are `observer_id`, `observer_version`,
`policy_key_id`, `support_key_id`, `observer_key_id`, `max_entries`,
`budget_seconds`, `postgres`, and `components`. The latter contains
the component layout above. Each PostgreSQL target specifies `cluster_id`,
`system_identifier`, `role`, `databases`, `host`, `port` and a private
`passfile` basename. Verify the running image outside the container before
passing its digest. Only attach the database routes and filesystem paths that
are required by this observer. Do not mount the Docker socket or sender secrets.

The publisher locks the destination briefly to capture the policy and ready
generation. It then verifies evidence, collects metrics and signs outside the
lock. The final lock covers the generation and policy checks, rejection of older
observations and ordered atomic replacements of `snapshot.json` and
`snapshot.ready.json` with fsync. Required-mode admission verifies the ready
file's exact snapshot SHA-256, signatures, scope and freshness. A known
temporary measurement error can leave the prior generation usable within its
original signed lifetime. An integrity or critical error atomically replaces
only that generation's ready file with a non-ready marker. A concurrent update
or explicit suspension cannot be overwritten by the older cycle. Existing
reconciliation and manual profile pauses are independent. If the publisher
never starts or loses access to the directory, freshness and policy expiry
still apply to consumers.

The lock is `.snapshot.lock`, created by the publisher as a regular mode-0600
file. NEWS consumers mount the admission directory read-only and use a shared
Linux flock on that same inode from final policy/snapshot/ready-byte recheck
through durable claim commit. The storage observer runs as UID/GID
`10001:10001`, matching NEWS prepare and poll workers, so they can open the
publisher-owned lock. Consumers never create the lock; a missing, busy,
wrong-owner, wrong-mode, symlink, or non-regular lock blocks new work. This
coordinates publisher-protocol writers only; direct host edits bypass advisory
flock and remain outside the guarantee.

**Required P2 path-privacy gate:** the shared admission directory must be a
dedicated real directory on its declared storage mount, owned by the exact
publisher/consumer service UID and mode `0700`. Before either process opens or
creates `.snapshot.lock`, it must fail closed unless the complete path from the
configured trusted boundary has been checked for symlink traversal, untrusted
ownership/write access, and identity drift. Pin the trusted boundary and the
admission directory identity (including its storage/device identity); compare
the opened directory identity with that pin before the lock operation. Check
the directory and parent chain before any lock side effect. A valid `0600`
lock inode does not compensate for an unsafe directory or ancestor.

Every production Compose consumer using `required` mode must receive three
deployment-provisioned pins: `STORAGE_ADMISSION_DEVICE` as canonical
`major:minor`, `STORAGE_ADMISSION_MOUNT_ROOT` as the exact decoded mountinfo
root, and `STORAGE_ADMISSION_DIRECTORY_INODE` as the admission directory inode.
The reader checks them before reading policy, snapshot or readiness bytes and
again after acquiring the lock. The directory, lock and data files must have
the same current mount ID; that dynamic ID is not a reboot-stable pin. Any
device/root/inode change requires explicit operator review and repinning.
Compose bind declarations use `create_host_path: false`; a missing host path
must fail before Docker can create it. This contract does not protect against a
privileged host remount after the final check.

Record the admission-directory path, mount/device identity, owner/mode, trusted
boundary and writer roster in the D10/D11 storage-window inventory. This is
separate from the data/component inventory: it does not replace the required
C05 database/checkpoint entry, its pin, or its writer in the coordinated
checkpoint. Treat this paragraph as a required contract until implementation
and matching runtime evidence exist; it is not acceptance of current publisher
behavior.

The VM100 Docker rehearsal used two actual PostgreSQL 16.15 databases and
nine measured synthetic component directories. Required-mode admission
verified the published snapshot. An older support sample, concurrent writer
and missing component all failed without changing the saved bytes. Policy,
backup/restore and other support attestations were test fixtures.
Receipt `data/check-runs/d11-publish-vm100-20261201/receipt.json`,
SHA-256 `6b346a3916971414bcc77069ca0d17544b99e4bf988c01b113a5889205066373`.

A second VM100 Docker run verified the readiness behavior. Required-mode
admission rejected all four new operation types after a missing component
while the previous signed sample was still fresh and byte-identical.
Restoring the component and completing a collection reopened admission.
An older attempt left readiness closed, and a competing invocation that
could not take the lock left the holder's state intact. The policy and
support attestations remained synthetic.
Receipt `data/check-runs/d11-admission-fence-vm100-20261201/receipt.json`,
SHA-256 `6987f7b4427f92fd1745fb3941284b4a360a29ed3f3d63487d235b124e026da2`.

### Recovery receipt verification

`storage_recovery_evidence` derives the recovery fields for a support
attestation. Its caller supplies two receipt digests obtained independently
from the trusted backup and restore run, the expected instance and profile
and the complete required component set. For one instance run:

```sh
/opt/venv/bin/python -m storage_recovery_evidence \
  --archive /run/archive --backup /run/receipts/backup.json --backup-sha256 "$BACKUP_PIN" \
  --restore /run/receipts/restore.json --restore-sha256 "$RESTORE_PIN" \
  --instance "$INSTANCE_ID" --profile "$PROFILE" --component hub --component uploads
```

Both receipts carry `instance_id`, `profile`, `checkpoint_id`,
`verified_at` and `components`. `storage-backup-receipt-v1` has
`state=verified`. Each component supplies its ID, artifact basename,
byte length, SHA-256 and source fingerprint. `storage-restore-receipt-v1`
has `state=passed`, `isolated=true`, `paused=true` and the SHA-256 of
the exact backup receipt. Its rows carry the same component IDs and the
restored fingerprints produced by independent read-back. The verifier
re-reads each named archive artifact from the read-only mount and checks its
length and SHA-256. It rejects missing required components, a foreign
checkpoint, mismatched restored fingerprints or changed archive bytes.
Use the reviewed full profile inventory in production. The command above
names the two components used in the rehearsal.

On VM100, PostgreSQL 16.15 was dumped and restored into a separate networkless
container. The synthetic rows and sequence matched. The existing volume
checkpoint helper restored an uploads archive and matched its complete file
inventory. The verifier emitted support fields for the resulting receipts
and rejected a one-byte change that preserved the tar's length. This proves
the two artifact checks. A coordinated checkpoint for all services and the
operational source of receipt pins remain open.
Receipt `data/check-runs/d11-recovery-receipts-vm100-20261201/receipt.json`,
SHA-256 `5ad12721550853638ac3179a2b9fc3aa0052992620e3017bda36d9ff756010e8`.

### Coordinated recovery boundary

`storage_coordinated_recovery.verify_coordinated_recovery` validates an
independently signed `storage-checkpoint-boundary-v1` against the approved
writer and component sets of the instance. The boundary binds
`instance_id`, `profile`, `checkpoint_id`, `fence_id`, both receipt digests,
the source and restored owner generations, UTC `opened_at` and `closed_at`,
the `writers` list, and a start and finish timestamp for every capture.
The verifier requires a new owner generation, every capture inside the
same signed interval, the same checkpoint in the backup receipt, and
byte-verified archives plus matching isolated restore fingerprints. The
checkpoint authority must actually hold and observe the writer fence when
issuing this boundary. The verifier itself has no authority over live writers.

On VM100, a disposable fixture captured PostgreSQL 16.15, Redis RDB and
uploads in one test window. The PostgreSQL source rejected a write after
the fixture set read-only by default. The other sources had no connected
application writers. Restoring to fresh networkless destinations preserved
the synthetic unknown record, dedupe key, Redis values and file inventory.
The archive was on a separate temporary tmpfs. Docker verification rejected
a signed capture outside the boundary. The witness and owner generations
were fixtures. A production writer-fence coordinator, a durable archive
and complete Postiz/Temporal/search recovery still require acceptance.
Receipt `data/check-runs/d10-coordinated-recovery-vm100-20261201/receipt.json`,
SHA-256 `d64c694d7867c1a2bfdc3903d765129eabe2127855376d11362e39ec4bb72b50`.

The host-side `checkpoint_writer_fence.hold_checkpoint_writers` reuses the
E2 supervisor's exact-ID inspect/stop operations and cgroup drain check.
The administrative coordinator must own the per-instance maintenance lock,
provide a complete approved writer roster and isolate other lifecycle
controllers and unregistered writers. Bind each writer to a Compose
project/service, full container and image IDs and the expected network mode.
The helper verifies all bindings before its first stop. It checks the fixed
roster, host boot ID, cgroup drain and unchanged stopped generations before
and after captures. It leaves stopped writers offline. The coordinator must
invalidate the checkpoint on any failed check and resume only through the
ordinary ownership and reconciliation procedure.

`checkpoint_capture_coordinator.hold_cooperative_checkpoint_capture` now
acquires a persistent Linux `flock` on a verified per-instance lock path and
holds it around `hold_checkpoint_writers_multi`. Kernel process exit releases
the lock; the lock file is never unlinked. It rechecks parent/file inode
identity around the capture and causes a second caller using the same path to
fail before Docker inspection or mutation. This is only a cooperative local
lock: lifecycle controllers that do not use that same lock path are outside
its guarantee. It does not expose a signed fence ID or owner-generation
evidence. The lock in `run_storage_observation_cycle.py` still serializes only
observer cycles, and `storage_snapshot_publish._publication_lock` protects
storage-admission publication; neither is an authoritative lifecycle lock.

The local WSL Docker rehearsal stopped a networkless PostgreSQL 16.15
fixture using its normal `SIGINT`. The process exited with code 0,
the coordinator resumed the exact container, and `pg_isready` succeeded
after restart. The fixture and volume were removed. A separate shell fixture
required its own `SIGTERM` because the PostgreSQL image's default `SIGINT`
caused the shell to exit with code 130 and the fence rejected that state.
The three NEWS RU PostgreSQL containers on VM113 declare `SIGINT`.
Their lifecycle was inspected through QGA without stopping them.

A separate WSL Docker rehearsal used a synthetic writer and two networkless
PostgreSQL 16.15 containers. Under the cooperative lock, the coordinator
verified the writer's stopped state around `pg_dump` on 7 December 2026,
23:34:01.286069–23:34:01.832578 MSK. The 1,941-byte dump had SHA-256
`29936004fd3ae322884b977d18185c01fa8cb1c738f1c50760b68b975ec4e00a`.
The original writer resumed. `pg_restore` on the separate instance returned
the exact fixture row. All three containers and their volumes were removed.
This exercised one database component without issuing a signed boundary.

The `capture_checkpoint_components` entry checked the same fence before
and after each of two database dumps in a second local WSL Docker run,
23:39:26.868253–23:39:28.004446 MSK. The receipt recorded the exact synthetic
Control and NEWS component set as `captured_unsigned`. Both restores passed
SQL read-back in a separate PostgreSQL 16.15 instance. The original writer
resumed and all fixture containers and volumes were removed. The 21-test
Linux suite also passed, including rejection of decreasing timestamps and
capture or writer-recovery errors.

On VM113, the same coordinator captured a synthetic PostgreSQL component at
23:42:36.869380–23:42:36.970802 MSK on 7 December 2026 using disposable
networkless containers. The original fixture writer resumed. A separate
PostgreSQL container returned the expected row after restore, and the
fixture containers and volumes were removed. The resulting capture state
was `captured_unsigned`. No production writer or archive was used.

**Production capture interface remains incomplete.** The D10 orchestrator
must be wired to the authoritative per-instance maintenance lock and the
approved, hash-pinned complete writer roster; it must suspend competing
lifecycle controllers and collect the helper's exact writer/container/image/
network and host-boot observations for the whole capture interval. It must
obtain source and restored owner generations from authoritative ownership and
recovery receipts, never infer or mint them. The orchestrator then binds the
actual UTC open/close times, fence identity, approved roster, component capture
intervals and matching backup/restore receipt digests into the boundary input.
An independent checkpoint authority may sign only after verifying that
assembled evidence; the existing coordinated-recovery verifier remains the
acceptance check for the linked recovery pair. The new helper and its synthetic
tests do not establish this authority integration or production deployment.
Current archived VM113 receipts therefore do not prove a fresh writer-fenced
capture or authorize a signed checkpoint boundary.

On VM100 this guard stopped three active fixture writer containers. Their
files remained unchanged across capture of PostgreSQL, Redis and uploads,
and the storage verifier accepted the resulting signed interval. An
incorrect writer image failed before any container was stopped. An intentional
start/stop of a bound fixture writer invalidated a second interval.
The restored clone stayed isolated. Production rollout still needs its
approved roster, maintenance ownership, all service captures and a durable
archive. Receipt `data/check-runs/d10-writer-fence-vm100-20261201/receipt.json`,
SHA-256 `4fcf2170a3ef5683bb733cf354940859be8a3b313f820eece7d8086abb0db993`.

The synthetic off-host rehearsal packs the exact artifacts and signed
receipts with `deployment/e8/coordinated_archive_bundle.py`. Use the source
manifest and a witness key stored outside the archive. Pin the bundle and
boundary SHA-256 values independently. Restore checks those pins, the
signature, the expected writer and component sets, and each archived digest
before publishing a fresh destination. The default 32 MiB cap matches the
DPAPI fixture transport. Larger checkpoints use the portable route and
an explicit cap tied to the storage budget.

On VM100, the 40,960-byte bundle was sealed on a separate Windows host with
the existing DPAPI helper. After removal of the source containers and archive,
the sealed bytes were decrypted, checked and restored on fresh networkless
VM100 containers. PostgreSQL retained the exact history and unknown state,
its unique constraint rejected a duplicate, and Redis and uploads matched
their source inventories. The encrypted copy persists on that host and
requires the receiving Windows account's DPAPI profile. Production-scale
off-host storage, retention, recovery key handling and the full service
roster still require acceptance. Receipt
`data/check-runs/d10-offhost-20261201/receipt.json`, SHA-256
`2fec6c49ba00fefbb1345687bcdcc654ffffbd6a713b31b1a3e3a7a229e23271`.

The next VM100 rehearsal included the Elasticsearch 7.17.27 visibility
index in the same signed window as PostgreSQL, Redis and uploads. The
coordinator packed a native filesystem snapshot repository. After sealing the
81,920-byte bundle on the Windows host, the test removed the original archive
and restored all four artifacts from the saved copy. An isolated Elasticsearch
node with a read-only repository reproduced the mapping, document and count.
A mismatched snapshot UUID was rejected before restore. The fixture used a
synthetic visibility document. Temporal workflow persistence, Postiz's database
and the full-stack API read-back remain open.
Receipt `data/check-runs/d10-search-vm100-20261201/receipt.json`, SHA-256
`b6b5f7413ddfdbc65b730a633106fa898c735623531fc9294fc166cbe8c2e2fc`.

The VM100 Temporal component rehearsal used the pinned E3 PostgreSQL,
Elasticsearch and Temporal images. The fixture started and terminated a
workflow without a worker, waited for visibility, then stopped the source
Temporal process before capturing its PostgreSQL database and native
visibility snapshot. A fresh PostgreSQL cluster and a fresh internal
network received the restore. The same pinned execution had matching
history and visibility SHA-256 values through the Temporal API before and
after recovery. The temporary snapshots, containers and networks were
removed. This rehearsal covered Temporal persistence with its visibility
index. A common capture with the Postiz and editorial databases and the
rest of the full service roster still requires acceptance.
Receipt `data/check-runs/d10-temporal-vm100-20261201/receipt.json`, SHA-256
`fc4bac0e82207658a88783d2835c063c492df0eb265105f024dd1f670369ed0f`.

The VM100 Postiz component rehearsal used the pinned 2.26.0 E3 image and
the 0.15.28 public API client. It created a synthetic organization and
one draft on an internal network. After the Postiz writer stopped, the
test dumped its database and restored it into a fresh PostgreSQL cluster.
In the new Postiz instance the same fixture owner authenticated and read
back the exact draft through the public API. The organization, draft
record, integration and draft state matched.
Receipt `data/check-runs/d10-postiz-vm100-20261201/receipt.json`, SHA-256
`3e33df422c72bb0b6823c06eff52b89e86cc0f587e8012e2ca34333fc4495e8b`.

The combined VM100 rehearsal drained the pinned Postiz and Temporal
containers under the same Docker writer fence. It captured both PostgreSQL
databases and the native visibility snapshot while that fence remained
valid. After installing the captures in a fresh stack, the Postiz API
returned the same draft digest and the Temporal API returned the same
history and visibility digests. Both source and clone used isolated
Compose networks. The fixture did not persist its temporary archives.
Adding the remaining storage components to the same capture and restoring
from a durable full-stack copy are still required.
Receipt `data/check-runs/d10-postiz-vm100-20261201/combined-receipt.json`,
SHA-256 `95b98880edbdf61bb7e5f18bb75a2c170967f0907d15a981e50ba321efe02a30`.

The six-component VM100 NEWS rehearsal used one signed boundary for the
Postiz, Temporal and synthetic editorial PostgreSQL databases, the native
Elasticsearch visibility snapshot, Redis RDB and the Postiz uploads
volume. Both application writers were drained before the captures. The
389,120-byte bundle was sealed on a separate Windows host using the
existing DPAPI helper. The source stack, first clone and plaintext source
archive were removed before the saved copy was returned. The receiving
stack loaded uploads before starting Postiz and loaded the read-only RDB
under Redis's native unprivileged user. The fresh stack returned the exact
Postiz draft and linked image bytes through HTTP, the same Temporal
history and visibility, and the same Redis data. The restored synthetic
editorial database retained `unknown` and rejected a duplicate key.
Both archive and boundary digests were verified before restoring.

The pilot used a synthetic editorial table and an account-bound DPAPI
archive. Full editorial-schema and C05 evidence coverage, production key
custody and retention, and VM113 acceptance remain open. Receipt
`data/check-runs/d10-full-vm100-20261201/receipt.json`, SHA-256
`8a31d588360d7247fd22ef1c4b5f1eb96c0b7684c9cc74c0202fe69bea983834`.

The VM100 C05 component rehearsal stopped a bound artifact writer, then
archived its complete store volume on a separate temporary device.
The isolated restored store returned the original signed pin, revision,
content bytes and linked rights evidence. The read-back probe holds only
the public key and refuses to sign a replacement. A purge request in the
restored fixture returned `RETENTION_BLOCKED` before the authorizer ran.
C05 manifest transfer carries logical pins. The full-volume method also
preserves the original signed receipts in the store database.
The rehearsal covers the C05 component. Including it in the common
off-host checkpoint and VM113 acceptance remain open.
Receipt `data/check-runs/d10-c05-pin-vm100-20261201/receipt.json`, SHA-256
`999e417bd5b171ba1d7c43527f5b118b467fa15b7bf58cf2874a147aa0df8fcc`.

The seven-component VM100 NEWS rehearsal added the C05 store to the
same signed checkpoint as the three PostgreSQL databases, the native
visibility index, Redis and uploads. The fence drained the C05, Postiz
and Temporal writers. The 522,240-byte archive was sealed on the separate
Windows host. The C05 public key and reference hashes were retained
outside the encrypted archive. After removing the source and first clone,
the returned archive rebuilt the services and the C05 store in isolation.
The exact signed pin, linked rights evidence, protected revision, Postiz
draft and upload, Temporal history, Redis data and synthetic editorial
`unknown` matched. The pin blocked the retirement probe, and the editorial
fixture rejected the duplicate key. The editorial database still used a
synthetic table, and VM113 and production key custody remain open.
Receipt `data/check-runs/d10-c05-common-vm100-20261201/receipt.json`, SHA-256
`86bfc4a15b02c41d4616b1965bd34e217270d0baa19fae61750b9f4814721de4`.

The next seven-component VM100 checkpoint used the native 0.15.28
editorial PostgreSQL schema initialized by Alembic. The fixture seeded
the normal Hub material, draft, variant and approval path. A synthetic
inbox recorded one MAX effect and deliberately lost its acknowledgment.
The host closed the editorial writer and set the source database to
read-only before the common capture. A fresh clone restored from the
593,920-byte off-host bundle reported all 40 editorial tables and the
same fingerprint for the verified editorial records and relationships.
The restored paused Hub kept the original `unknown` and its single attempt,
refused a new dispatch on that draft, and deduplicated the same input.
The synthetic inbox counts were unchanged after restore. The fixture
also read the restored Postiz draft, Temporal history, Redis, uploads
and C05 pin. Configuration and trust material were provisioned separately.
Production archive key custody and VM113 acceptance remain open.
Receipt `data/check-runs/d10-editorial-common-vm100-20261201/receipt.json`,
SHA-256 `1eb9d645c24afcb937becabb3d052610012ea7c66bab5e6d7fb6ba745082f1c2`.

### Portable checkpoint encryption

`deployment/e8/portable_checkpoint_seal.py` streams a checkpoint through
GnuPG. Run it on Linux with `/usr/bin/gpg` and `/usr/bin/prlimit` available.
Give the sealing role a private directory containing a public-only
keyring and the independently provisioned encryption subkey fingerprint.
The recovery role holds the secret key in its separate keyring. It checks
the ciphertext SHA-256, the actual decryption subkey and the plaintext
SHA-256 before making a verified file available. Both roles use private
output directories and atomic no-replace writes. Unlock a passphrase-
protected recovery key separately before running the unattended command.

```sh
python3 portable_checkpoint_seal.py seal "$PLAIN_ARCHIVE" "$SEALED_PATH" \
  --keyring "$PUBLIC_KEYRING" --recipient "$ENCRYPTION_SUBKEY_FPR" \
  --input-sha256 "$PLAIN_SHA256" --max-output-bytes "$SEALED_CAP_BYTES" \
  --destination-budget "$SEAL_BUDGET" --destination-budget-sha256 "$SEAL_BUDGET_SHA256"
python3 portable_checkpoint_seal.py open "$SEALED_PATH" "$VERIFY_SCRATCH/returned.tar" \
  --keyring "$RECOVERY_KEYRING" --recipient "$ENCRYPTION_SUBKEY_FPR" \
  --input-sha256 "$SEALED_SHA256" --plaintext-sha256 "$PLAIN_SHA256" \
  --max-output-bytes "$PLAIN_BYTES" \
  --destination-budget "$OPEN_BUDGET" --destination-budget-sha256 "$OPEN_BUDGET_SHA256"
```

Verify the opened bundle with `coordinated_archive_bundle.py` and the
independently pinned D10 witness. Keep the approved old recovery keys for
the lifetime of archives that use them. The VM100 rehearsal used GnuPG
2.4.4, two isolated synthetic recovery keys and ciphertext storage on
Windows. Linux opened the returned ciphertext and verified the signed
seven-component bundle. Public-only and wrong keys, mismatched recipient
or content pins, and overwrite attempts were rejected. A separate 64 MiB
round trip checked the encryption stream. The synthetic keys and their
portable copies were removed after the rehearsal. The existing DPAPI
fixture was retained. Production authority provisioning and a fresh
service restore from a portable copy on VM113 are open.
Receipt `data/check-runs/d10-portable-seal-vm100-20261201/receipt.json`,
SHA-256 `9eead29c0180848a5bb10635b5b040cf222594985653fe877b189696f2d14f6b`.

For the portable route, pass the same `--max-archive-bytes` to both
`coordinated_archive_bundle.py pack` and `restore`. Budget space for
the complete transport archive and the staged restored files. Packing
checks each artifact against the receipt while streaming. Restore pins
the outer archive before parsing, limits metadata and derived file sizes,
then verifies the signed boundary and every restored artifact before
publishing the directory. These checks do not replace the per-instance
capacity and inode budget.

An archive cap above 32 MiB requires `--destination-budget` and
`--destination-budget-sha256` for both commands. The pinned JSON object
has schema `storage-checkpoint-destination-budget-v1`, one `volume` entry
in the existing D11 volume-layout format, and non-negative
`reserve_free_bytes` and `reserve_free_inodes`. Derive the reserves from
the instance's approved volume policy and pin the document independently.
The helper checks the exact Linux mount and its current counters before
creating staged output. It counts rounded file blocks and staging
directories and checks the reserve again before publishing. Use the
maintenance procedure to coordinate other writers sharing that mount.

On VM100 a 192 MiB synthetic component completed signed pack, OpenPGP
seal, decrypt and restore with a 128 MiB per-process address-space limit.
The default cap refused the package and left no output. The new reader
also verified and extracted the earlier signed seven-component NEWS
archive. The large fixture was removed after testing. Production-size
captures and VM113 remain open.
Receipt `data/check-runs/d10-stream-bundle-vm100-20261201/receipt.json`,
SHA-256 `f93ac69a4f0865a860a552c83d81f4f119fa6894daa8e59d0a86cbf83fd86201`.

The VM100 capacity rehearsal used disposable Linux mounts with too few
bytes or too few inodes. Both refused staging. Missing and nested mounts
and a bad budget pin were also refused. The valid mount retained its
declared reserves after packing and restoring the signed NEWS bundle.
The 192 MiB OpenPGP test was repeated using the new destination guard
under the same 128 MiB address-space cap. Receipts
`data/check-runs/d10-volume-budget-vm100-20261201/receipt.json` and
`data/check-runs/d10-stream-budget-vm100-20261201/receipt.json`.

Apply the pinned mount budget to both `portable_checkpoint_seal.py seal`
and `open` too. Pass `--destination-budget`, `--destination-budget-sha256`
and `--max-output-bytes` for each output. The default 32 MiB cap is for
small fixtures. A larger input or output cap requires a pinned budget.
Allow for OpenPGP overhead when sealing. When opening, use the known
plaintext size as the cap and pin its SHA-256 independently. The Linux
process file-size limit bounds each staging file. A file at the seal cap
is discarded. An open at the cap is accepted only with the verified
plaintext digest, including when GnuPG reports success.

On VM100 low reserves and low output limits blocked the portable route
without exposing a partial result. The signed NEWS bundle opened under
the approved budget. A separate 192 MiB fixture completed pack, seal,
open and verification with a 128 MiB address-space limit and the mount
budget enabled at every stage. Receipts
`data/check-runs/d10-openpgp-budget-vm100-20261201/receipt.json` and
`data/check-runs/d10-openpgp-stream-budget-vm100-20261201/receipt.json`.

The full VM100 NEWS rehearsal completed the portable path through
service startup. It drained Postiz, Temporal and C05, captured all seven
components including the native 40-table editorial schema, and verified
a first isolated restore. The public-only OpenPGP role sealed that
checkpoint. The Windows host received and checked the ciphertext, then
returned it after VM100 removed the source, first clone and temporary
plaintext. Only the Linux fixture keyring was used to open the returned
copy. The new isolated stack matched the editorial and D10 fingerprints,
kept `unknown` and dedupe protection, and read the original Postiz draft,
upload, Temporal history, Redis data and signed C05 pin. No real effects
occurred. Temporary test keys and ciphertext were removed, while the
prior DPAPI fixture and the rehearsal receipts were retained. Production
keys, a full-size workload and VM113 remain open.
Receipt `data/check-runs/d10-portable-news-restore-vm100-20261201/receipt.json`,
SHA-256 `9f7f52399b33a20a4217d699462562a75d6578268fec38e8130a63c8907d989e`.

The E1 runtime Compose mounts Redis `/data` on the instance-scoped
`<instance>_redis` volume. Before applying this change to an existing
deployment, identify the previous mount with Docker inspect, capture its
RDB while writers are stopped, and verify restoration into the new volume
on an isolated copy. Apply the refreshed runtime pins only after that
verification. Keep the previous mount available for rollback.

### Backup rotation report

Run the one-shot role on an exclusive synthetic archive store. It mounts a
catalog directory, trust directory and archive object directory read-only.
With a verified storage-governance image based on agent 0.15.28, set
`STORAGE_GOVERNANCE_IMAGE`, `STORAGE_ROTATION_{INSTANCE,PROFILE,STORE}`,
`STORAGE_ROTATION_{CATALOG,TRUST,OBJECTS}_DIR`, `STORAGE_ROTATION_KEY_ID`
and `STORAGE_ROTATION_CATALOG_SHA256` in the operator shell. Run:

```sh
docker compose -f multifunctional-platform/profiles/compose.backup-rotation.yaml \
  run --rm storage-backup-rotation
```

The trust directory contains `rotation.pub.pem`, the catalog authority's
public Ed25519 key. Obtain the catalog hash independently. The authority
signs `catalog.json` using the existing D11 signature envelope and canonical
JSON. `storage-backup-catalog-v1` binds `instance_id`, `profile`, `store_id`,
`revision`, a validity interval `issued_at`–`expires_at`,
`synthetic_only=true`, `retention_seconds` and the complete `objects` list.
Each object records `sha256`, `byte_length`, `created_at`, `hold`,
`depends_on` and nullable `checkpoint_id` and `restore`. Dependencies are
object SHA-256 values. The object directory is flat, with each file named by
its SHA-256. A restore attestation records `verified_at` and the exact D10
`backup_receipt_sha256`, `restore_receipt_sha256` and `boundary_sha256` as
dependencies. The signer issues this attestation only after D10 verification.
The planner checks byte identity and receipt linkage, using the catalog
signature as the authority for the prior restore result.

The report keeps the newest successfully restored checkpoint, all checkpoints
with the same newest capture time, unexpired objects, holds and their full
dependency closure. It lists only expired unreferenced roots as candidates.
An expired dependency can become a candidate after its last reference is
removed and a successor catalog is signed. Missing or extra files, changed
bytes, foreign scope, invalid signatures and unresolved or cyclic dependencies
block the report. Candidate sizes are logical byte counts. This synthetic
report role has no deletion authority. Retain recovery keys independently for
the lifetime of all archives that need them.

For the first synthetic catalog, `compose.backup-rotation-issuer.yaml`
uses the original D10 archive verifier. Stage the plaintext checkpoint tar
and its three original receipts as four SHA-named files in the objects
directory. Provide the D10 witness public key as `witness.pub.pem` and the
separate catalog private key as `rotation.pem` in the issuer trust directory.
The object files must be readable by the archive maintenance UID 10001.
The catalog key file must be readable by UID 10001, with owner-only
permissions. Only the issuer needs the private key. Set
`STORAGE_ROTATION_SCRATCH_DIR` to an isolated writable directory for UID 10001.

Run the issuer with independently pinned `--archive-sha256` and
`--boundary-sha256`, exact `--witness-id`, `--signer-id`, `--instance`,
`--profile`, `--store`, the complete repeated `--writer` and `--component`
options, `--retention-seconds` and UTC `--expires-at`:

```sh
docker compose -f multifunctional-platform/profiles/compose.backup-rotation-issuer.yaml \
  run --rm -T storage-backup-rotation-issuer "${ISSUER_ARGS[@]}" > catalog.partial
```

Check success, record the digest, and give the report role only the finished
catalog and public key. The issuer verifies the exact tar and witness-signed
boundary, the paused isolated restore receipts and every D10 artifact in
scratch. The published initial catalog keeps the verified checkpoint and
all three dependencies. Any mismatch blocks issuance. Archives above 32 MiB
require `--max-archive-bytes`, `--scratch-budget` and the independently
pinned `--scratch-budget-sha256` for the verifier's scratch mount.
This bootstrap path accepts synthetic plaintext archives. The encrypted
route below keeps the plaintext out of the object store.
On VM100 this role issued a catalog for the signed seven-component NEWS
archive. The report kept the archive and all three receipts. Receipt
`data/check-runs/d11-backup-rotation-issuer-vm100-20261201/receipt.json`.

### Registering an encrypted checkpoint

Use the public-only OpenPGP archival role to seal the D10 tar. Store the
result by the ciphertext SHA-256. A separate recovery verifier runs
`deployment/e8/attest_encrypted_backup.py` on Linux with GnuPG and prlimit.
Supply `--ciphertext`, the ciphertext `--archive-sha256`, the independent
`--plaintext-sha256` and `--boundary-sha256`, the exact OpenPGP
`--recipient` subkey, the private recovery `--keyring`, and private
`--scratch`. Supply the D10 verification scope, witness public key
and a separate Ed25519 attestation `--signer-key` and `--signer-id`.
Use an isolated temporary filesystem for the opened bytes. Verify scratch
after an abnormal exit. For large archives use the pinned scratch budget
and explicit cap for opening and extraction.

The verifier decrypts to private scratch, checks the exact plaintext SHA
and replays D10 archive verification. It emits a signed evidence document
after cleaning the temporary plaintext. Stage that document and the three
original D10 receipts as SHA-named objects with the ciphertext. Give the
Compose catalog issuer the ciphertext as `--archive-sha256`, plus
`--encrypted-proof-sha256`, `--recipient`, `--verifier-id` and
`--verifier-key` pointing to the verification public key in its trust mount.
Use the original D10 witness and exact writer/component scope. The issuer
authenticates the evidence, binds it to the ciphertext and catalog scope,
and verifies the complete stored inventory. The signed catalog protects
the ciphertext and all four dependencies. The catalog signer has its own
private key and does not receive the OpenPGP recovery key or the attestor
private key. Keep recovery keys separately for the lifetime of copies that
reference their subkey fingerprints.

VM100 verified the seven-component NEWS artifact through GnuPG and the
isolated Compose issuer. The suite also checked a wrong plaintext digest
and a foreign attestation authority. Receipt
`data/check-runs/d11-backup-rotation-encrypted-vm100-20261201/receipt.json`.
#### Offline recovery verifier image

Build `deployment/e8/Dockerfile.openpgp-verifier` from the exact agent
0.15.28 storage-governance image. Use a disposable build context containing
only the Dockerfile and its tracked inputs plus `approved-debs/`. Acquire
the six Debian Bookworm amd64 packages named by
`deployment/e8/gnupg-runtime-debs.sha256` through APT with the official
Debian keyring and authenticated indexes. The Dockerfile checks every
package hash, rejects extra packages and installs offline.

```sh
docker build --network=none --pull=false \
  -f "$CONTEXT/multifunctional-platform/deployment/e8/Dockerfile.openpgp-verifier" \
  --build-arg "GOVERNANCE_BASE=$VERIFIED_STORAGE_GOVERNANCE_IMAGE" \
  -t "$STORAGE_OPENPGP_VERIFIER_IMAGE" "$CONTEXT"
```

For `profiles/compose.backup-openpgp-verifier.yaml`, set the verified image
and `STORAGE_ROTATION_OBJECTS_DIR`, `STORAGE_OPENPGP_RECOVERY_DIR` and
`STORAGE_OPENPGP_VERIFIER_TRUST_DIR`. The recovery mount contains only the
approved OpenPGP encryption subkey export `recovery-subkey.pgp`, owned by
UID 10001 with owner-only permissions. The independent trust mount
contains `witness.pub.pem` and `verifier.pem`. Supply the exact ciphertext,
hashes, recipient, signer and D10 scope from the Linux command above, with
`--ciphertext` pointing inside `/run/objects`. The container supplies the
keyring, scratch and two key paths itself. Capture the signed attestation
from stdout and check the exit code before registering it.

```sh
docker compose -f multifunctional-platform/profiles/compose.backup-openpgp-verifier.yaml \
  run --rm -T storage-backup-openpgp-verifier "${VERIFY_ARGS[@]}" > evidence.partial
```

The container has no network and only read-only archive and key mounts.
Its temporary keyring and decrypted files live in a private tmpfs.
The default size is 128 MiB for synthetic fixtures. For larger transfers,
size the tmpfs and pin its scratch budget using the existing output limits.
The VM100 rehearsal used an ephemeral subkey export. Production custody
and non-interactive unlock of protected recovery keys require separate
validation.

VM100 rebuilt GnuPG 2.2.40 from the six pinned packages with network disabled.
The container opened and verified the signed seven-component NEWS artifact.
The separate issuer registered the ciphertext and four dependencies.
A changed package, wrong plaintext SHA and scratch override were refused.
Receipt `data/check-runs/d11-openpgp-container-vm100-20261201/receipt.json`.
Production key custody and VM113 verification remain open.

To register another verified checkpoint, stage its exact tar and receipts
in the same isolated store under the archive root lock. Give the issuer the
read-only predecessor as `--previous` and pin it independently with
`--previous-sha256`. Issuance preserves every signed predecessor row and
the retention policy. The issuer may use an expired predecessor as history
to append a new verified checkpoint. Expired catalogs still block rotation.
The ordinary report and apply commands refuse an unregistered staged object
until the successor is published.

Put the predecessor and the approved successor in the publication input
directory as `previous.json` and `successor.json`. Set the independently
approved `STORAGE_ROTATION_PREVIOUS_SHA256` and
`STORAGE_ROTATION_SUCCESSOR_SHA256`. Reuse the scope, input directory and
archive root variables from the apply role. Mount only the public catalog key
in the publisher trust directory. Run:

```sh
docker compose -f multifunctional-platform/profiles/compose.backup-rotation-publish.yaml \
  run --rm storage-backup-rotation-publish
```

The publisher shares the apply role's archive lock and checks the current
catalog digest before replacing it atomically. It refuses any pending
rotation, stale successor, unexpected objects, scope changes or rewrites
of an old row or hold. All old and staged object bytes remain intact. An
identical replay while that successor is current returns the same receipt.
VM100 Compose published two signed synthetic checkpoints with all eight
objects unchanged. Receipt
`data/check-runs/d11-backup-rotation-append-vm100-20261201/receipt.json`.

The separate apply role takes one approved object and only a synthetic
exclusive store. Provision the archive root for UID 10001, with `catalog.json`,
`objects/` on the same mount and `rotation-store.json` containing schema
`storage-backup-rotation-store-v1`, the exact `instance_id`, `profile` and
`store_id`, plus `synthetic_only: true`. All writers to this store must use
the same exclusive advisory lock on the archive root. The root must be
accessible only to the maintenance account and the trusted operator.

Put `approval.json` and `successor.json` in the separate read-only approval
directory. The approval uses schema `storage-backup-rotation-approval-v1`,
the same scope and four exact pins `report_sha256`, `object_sha256`,
`catalog_sha256` and `successor_sha256`. Obtain
`STORAGE_ROTATION_APPROVAL_SHA256` independently from the approval authority.
The signed successor advances the catalog revision by one and drops only
the approved object's row. The catalog authority may update issuance and
expiry. It preserves all surviving rows and retention policy.

Reuse the image, trust and scope variables from the report. Set
`STORAGE_ROTATION_ROOT` and `STORAGE_ROTATION_APPROVAL_DIR` and run:

```sh
docker compose -f multifunctional-platform/profiles/compose.backup-rotation-apply.yaml \
  run --rm storage-backup-rotation-apply
```

Apply rereads the source report and successor under the lock, writes a
durable intent, then publishes the successor before removing any bytes.
A process interruption after publication leaves the exact pending object
available. Restart with the identical approval while its successor is valid
to verify all surviving bytes and finish. The durable receipt is reusable
after a successful retry. If the catalog is expired or has diverged, preserve
the files and intent for manual reconciliation. The pending state blocks
different approval packages. The receipt gives the exact object and logical
bytes removed. Measure physical space independently on the archive mount.
On VM100 the synthetic process was killed after the durable catalog update.
The approved archive object remained present. The normal Compose role then
finished, verified all surviving bytes and emitted the same receipt on replay.
A 32 MiB fixture on tmpfs increased available blocks by 33,546,240 bytes.
Receipt `data/check-runs/d11-backup-rotation-apply-vm100-20261201/receipt.json`.
Production catalog issuance, broader maintenance integration and VM113
verification remain open.

### Support attestation issuer

The separate Linux role runs `storage_support_issue`:

```sh
/opt/venv/bin/python -m storage_support_issue \
  --inputs /run/issuer-inputs --keys /run/issuer-keys --archive /run/archive \
  --output /run/output --policy-pin "$POLICY_SHA256" --plan-pin "$PLAN_SHA256" \
  --application-pin "$APPLICATION_SHA256" --backup-pin "$BACKUP_PIN" \
  --restore-pin "$RESTORE_PIN" --boundary-pin "$BOUNDARY_PIN"
```

Mount inputs, keys and archive read-only. The issuer alone can write the
support evidence directory. Provision `policy.pub.pem`, the distinct
checkpoint authority's `boundary.pub.pem`, and private `support.pem`
in its key directory. The observer separately holds the
support public key. Provide these input files and independently provisioned
pins from the approved authorities:

- `policy.json` contains the exact signed runtime policy.
- `recovery-plan.json` uses `storage-recovery-plan-v2` with expected
  `instance_id`, `profile`, `required_components`, `policy_key_id` and
  `support_key_id`, plus `expected_writers` and `boundary_key_id`.
- `storage-recovery-plan-v3` adds `owner_generation` with
  `authority_key_id`, `authority_public_key_sha256`, `owner_lock_sha256`,
  `deployment_sha256`, `source_runtime_sha256`, `restored_runtime_sha256`
  and `sequence_floor`. The inputs directory supplies `owner-source.json`
  and `owner-restored.json`. The keys directory supplies
  `owner-generation.pub.pem`, independently pinned by the SHA-256 of the
  raw Ed25519 public key. Both receipts must match the signed boundary and
  exact restore receipt. Use a separate authority from policy, boundary and
  support signing. The pinned plan records the independently established
  sequence floor. The verifier alone provides no anti-rollback state.
- `application.json` uses `storage-application-evidence-v1` with
  `instance_id`, `profile`, `policy_sha256`, `observed_at`,
  `data_class_bytes` and `critical_services`. The app receiver must publish
  exact current counters and readiness. Supply its pin through a verified
  channel.
- `backup.json` and `restore.json` follow the recovery receipt contract.
- `boundary.json` is the separately signed D10 boundary. Its writer set
  and capture set must match the pinned plan. Its receipt digests must
  match the independently supplied backup and restore pins.

The issuer re-reads archive bytes before signing. It removes an old
`support.json` under lock and only exposes a new document after successful
verification and atomic write. The Compose cycle invokes the publisher only
after the issuer succeeds. Known temporary failures leave the preceding ready
generation usable within its original expiry. Critical errors suspend only
the matching generation, including when publication is invoked directly.
Configure cadence so the application observation remains fresh while archives
are being verified.

On VM100 this path signed a support document from the restored PostgreSQL
dump and uploads archive and published a snapshot checked by required-mode
admission. Corrupting the archive removed support on the next issuer attempt.
The next publisher attempt closed readiness while retaining snapshot bytes.
Application facts and policy approvals were fixtures in this rehearsal.
Production pin delivery, application facts collection, coordinated backup and
VM113 acceptance remain open.
Receipt `data/check-runs/d11-support-issuer-vm100-20261201/receipt.json`,
SHA-256 `95e384cff17a599c5932b34f5fc0d0f792bf4ae8e79dde7f9dc4d15ab4885dea`.

The v2 Compose cycle on VM100 checked the same six-component archive
previously recovered from Windows storage. It published readiness with
the exact signed boundary and both receipt pins. Changing one byte of
the boundary closed readiness and preserved the snapshot. A correctly
signed legacy bundle also closed readiness. A valid v2 successor restored
admission. The rehearsal recorded zero durable attempts and external effects.
Receipt `data/check-runs/d11-coordinated-boundary-vm100-20261201/receipt.json`,
SHA-256 `f023a41bc70363c8d7f0ae2132e012422117db24541964beef1a39f2245749b5`.

In a second VM100 Compose rehearsal, a synthetic fault replaced
`support.json` after the issuer returned its digest and before publication.
The replacement had a valid support signature and the same D10 boundary.
Publication failed on the exact-byte pin. Admission stayed suspended,
the previous snapshot was preserved, and a fresh cycle reopened access.
The durable attempt table was empty. Receipt
`data/check-runs/d11-support-handoff-vm100-20261201/receipt.json`, SHA-256
`4ce273ea2f1a0a3c9399f2bd302a84347b702eb6e6bcf2daf4ef149037db5f10`.

On VM100 the same D11 cycle accepted the seven-component boundary from
the off-host archive. An independently pinned plan that omitted C05
disagreed with the signed boundary and closed admission. The prior
snapshot was preserved, the full plan reopened admission, and the
durable attempt table remained empty.
Receipt `data/check-runs/d11-c05-cohort-vm100-20261201/receipt.json`, SHA-256
`92c1971d5e1d65dcfa735e66344c924b07b956ee200c716a8e9fd312d86666ce`.

### Measuring per-class budgets

`storage_class_metrics` measures every location of every class in the
verified runtime policy. It reuses the publisher's pinned
`collector.json` for the PostgreSQL logins and mounted-volume identities.
Provide `class-tables.json` with `schema: storage-class-tables-v1` and a
`tables` list. Each entry binds a policy `reference` such as
`editorial_news.observations` to an exact `cluster_id` and `database`
already declared in the collector config. Supply the table mapping pin
through deployment independently of the input file.

```sh
/opt/venv/bin/python -m storage_class_metrics \
  --inputs /run/class-inputs --keys /run/keys --policy-pin "$POLICY_SHA256" \
  --policy-key-id "$POLICY_KEY_ID" --tables-pin "$TABLE_MAPPING_SHA256"
```

Table sizing uses only PostgreSQL catalog metadata through the scoped
read-only login. It accepts physical user tables and materialized views.
Directories are measured against the longest matching pinned mount, with
hard-link deduplication across directories within a class. Use separate
locations for table sizes and filesystem data. A filesystem location
covering PostgreSQL's own files would overlap the relation accounting.
Partition trees and individual file locations still require their own
measurement semantics. Missing tables, unbound paths, mount changes and
scan failures prevent any output. The result is a scoped, timestamped
`data_class_bytes` fragment for the application facts producer. Readiness
still has a separate source.

On VM100, the exact 0.15.28 storage image measured 49,152 PostgreSQL bytes
and 28,672 allocated filesystem bytes for a single synthetic class.
The filesystem result counted a hard-linked file once across two
directories. The exact 77,824-byte total reached the signed snapshot.
A table mapping to a foreign database was rejected. The readiness input
was a test fixture.
Receipt `data/check-runs/d11-class-metrics-vm100-20261201/receipt.json`,
SHA-256 `1210434e6cd84d3951f804549d2fb05b2d59c0c83e345340715c42a6a07ac26a`.

### Application facts and readiness

`storage_application_evidence` combines the pinned output of
`storage_class_metrics` with current read-only observations. Configure
`readiness-plan.json` with `schema: storage-readiness-plan-v1`, the policy's
`instance_id` and `profile`, scoped PostgreSQL `cluster_id` and `database`,
the actual `journal_role`, `journal_relations`, and the two internal health
URLs `job_api` and `artifact_store`. The catalog probe verifies the primary
and observer identity and checks permanent journal relations, the named
writer's INSERT privilege and `fsync`. It performs no journal writes. The
send path still has to record its own durable attempt successfully.

```sh
/opt/venv/bin/python -m storage_application_evidence \
  --inputs /run/application-inputs --keys /run/observer-keys \
  --policy-pin "$POLICY_SHA256" --policy-key-id "$POLICY_KEY_ID" \
  --classes-pin "$CLASS_SAMPLE_SHA256" --readiness-plan-pin "$READINESS_SHA256"
```

Inputs include `policy.json`, `collector.json`, `class-metrics.json` and
`readiness-plan.json`. Send output to the trusted issuer as `application.json`
with its independently delivered pin. The health probe uses GET, bounds
responses, and refuses redirects. The recipes contract uses S04
`/health/ready`; other profiles use the 0.15.28 API-only `/health`.
C05 uses S06 `/health/ready`. Bind the observer to the intended internal
routes. A failed service probe is reflected by `not_ready`. The output
retains the original class timestamp.

On VM100, Docker tested the actual 0.15.28 API health route and C05 health
route with PostgreSQL 16.15. Revoking the test writer's INSERT right changed
the journal signal to `not_ready` and blocked `new_send` after the next
signed publication. The probe wrote zero journal rows. The journal and
deployment approval were isolated fixtures. VM113 rollout, scheduling and
receipt pin delivery remain open.
Receipt `data/check-runs/d11-application-evidence-vm100-20261201/receipt.json`,
SHA-256 `76caaf729cbf87d8fd499cc5c9ae97b84fb4215e683f6842e389afe9488f8163`.

### One-shot Docker Compose observation cycle

Run `python3 multifunctional-platform/deployment/e8/run_storage_observation_cycle.py`
on the isolated Linux Docker host with the per-instance deployment environment.
It uses `profiles/compose.storage-observer.yaml` and an exact
`STORAGE_OBSERVER_IMAGE=sha256:…`. Supply `STORAGE_OBSERVATION_PROJECT`,
`STORAGE_OBSERVER_UID_GID` matching the non-root scheduler account and the
fixed `STORAGE_OBSERVATION_INSTANCE` and `STORAGE_OBSERVATION_PROFILE`.
Provide `STORAGE_PINS_DIR/cycle-pins.json`, the independently provisioned
`STORAGE_PINS_TRUST_DIR/pins.pub.pem`, and the expected `STORAGE_PINS_KEY_ID`.
The runner stages the class and application bytes atomically and supplies
their SHA-256 values directly to the next role. It passes the issuer's
output digest as `--support-pin` to the publisher. Any mismatch leaves
admission suspended and preserves the prior snapshot for reconciliation.

`storage-cycle-pins-v2` contains `project`, `instance_id`, `profile`,
`image_digest`, positive `sequence`, UTC `issued_at` and `expires_at`,
`policy_key_id`, and seven SHA-256 values in `pins` under `policy`, `tables`,
`readiness`, `plan`, `backup`, `restore` and `boundary`. Sign the canonical JSON
with the separate pin authority, excluding the `signature` field. Supply
the Ed25519 `algorithm`, `key_id` and base64 signature in that field.
Publish the file atomically as one input bundle. The verifier role mounts
only trusted inputs and public keys, and checks the exact policy bytes
and their instance/profile. The host stores the last observed sequence
and file digest in `cycle-pins-state.json` in the admission directory.
Keep that file with the instance's state. An equal sequence is reusable
only with the same bytes. An older sequence or conflict closes the cycle.
Restoring an old admission directory also rolls back this local sequence
record. Reconcile it against the trusted pin issuer before resuming.
Suspend admission before replacing an older observer and provision the
v2 plan and a successor v2 pin bundle. Previously signed v1 documents
remain historical receipts. The new cycle rejects a v1 bundle.

#### Offline v2 pin issuance

Use `profiles/storage_cycle_pins_issue.py` only after a separate approval
channel has provided the SHA-256 of an exact
`storage-cycle-pins-approval-v1` document. That document fixes the project,
instance, profile, image digest, sequence, UTC validity window, policy key ID,
pin-authority key ID/public-key fingerprint, and raw SHA-256 values for exactly
seven files: `policy.json`, `tables.json`, `readiness.json`, `plan.json`,
`backup.json`, `restore.json`, and `boundary.json`. Keep those files alone in
the inputs directory. The supplied `pins.pub.pem` and private key must be a
separate Ed25519 pin-authority identity; pass its expected key ID and
fingerprint explicitly. The command no-follow reads bounded inputs, matches
every digest and scope field, signs canonical JSON, verifies the result with
the trusted public key and existing v2 verifier, then atomically creates a new
`cycle-pins.json` without replacing an existing file. It never generates keys.
Do not invoke it with deployment/staged keys unless the separately approved
issuance itself has been authorized.

Example invocation (all paths and expected values come from the approved
offline issuance record):

```sh
python3 multifunctional-platform/profiles/storage_cycle_pins_issue.py \
  --documents-dir /secure/approved-documents \
  --approval-file /secure/approval/pins-approval.json \
  --approval-sha256 <out-of-band-approved-sha256> \
  --private-key /secure/pin-authority/pins.key.pem \
  --trust-dir /secure/pin-authority-trust \
  --key-id <approved-key-id> \
  --public-fingerprint-sha256 <approved-raw-ed25519-key-sha256> \
  --output-dir /secure/pins-output \
  --project <project> --instance <instance> --profile <profile> \
  --image sha256:<64-hex-digest> --sequence <positive-sequence> \
  --issued-at <approved-utc-time> --expires-at <approved-utc-expiry> \
  --policy-key-id <approved-policy-key-id>
```

Use distinct absolute directories for `STORAGE_ADMISSION_DIR`,
`STORAGE_MEASUREMENT_INPUTS`, `STORAGE_MEASUREMENT_KEYS`,
`STORAGE_ISSUER_INPUTS`, `STORAGE_ISSUER_KEYS`, `STORAGE_ISSUER_ARCHIVE`,
`STORAGE_EVIDENCE_DIR`, `STORAGE_PUBLISHER_KEYS`, `STORAGE_PINS_DIR`,
`STORAGE_PINS_TRUST_DIR` and `STORAGE_DATA_VIEW`.
The last is mounted read-only at `STORAGE_DATA_VIEW_TARGET` on both
measurement and publication. Mount declarations must match the pinned
layout. Deployments with additional volume views must declare them for
the corresponding roles. Provision separate private keys for the issuer
and snapshot writer, and supply two independently verified internal
bridge networks via `STORAGE_POSTGRES_NETWORK` and `STORAGE_HEALTH_NETWORK`.
The issuer and suspension roles have no network. No container gets access
to the Docker socket or sender secrets.

The host cycle lock serializes observation cycles. The separate publication
lock guards generation capture and commit. The pin verifier runs before
measurement and again before publication. With the VM113 host scanner, an
offline service runs the publisher's `--preflight-volumes` mode with read-only
binds of the pinned measurement `collector.json` and policy public key.
It checks actual volume identity, free
bytes and free inodes against the signed hard floors. A critical result skips
the host scan and closes the matching generation. Classes, application
readiness, support and publication then run in order. The publisher checks
the same floors before collecting components and databases and again after
that collection. It signs only the final volume rows. A failed final
identity or hard-floor check suspends the matching ready generation without
publishing any part of the candidate. The earlier supporting observation
still bounds the signed snapshot's freshness.

After an allowlisted temporary failure on the VM113 host scan path, the runner
checks the pinned volumes once more before retaining the previous ready
generation. The confirmation does not repeat the long scan. The host scanner
and its one read-only retry on a changed directory share a single 120-second
monotonic deadline. A temporary confirmation failure such as lock contention
can leave the exact previous snapshot usable only within its original signed
expiry. The poll issuer, preparation worker and senders still recheck policy
validity, snapshot age and the exact ready hash at durable admission. Integrity
failures, observed hard floors and unclassified outcomes trigger a
generation-checked suspension. The fast checks sample free space and mount
identity at those instants. Capacity can change between samples. The existing
freshness limit also applies if the cycle cannot run or is terminated before
confirmation.

On a role execution timeout the runner only attempts cleanup of the exact
one-shot container after checking its Compose ownership. Treat an unknown
outcome as a read-back requirement. The process does not change manual profile
pauses.

In the earlier VM100 rehearsal, the Compose path used isolated PostgreSQL, actual API/C05
health handlers, and restored test artifacts. A second run with a corrupted
archive left the signed snapshot byte-identical and readiness absent.
The transient Compose containers were removed. Receipt
`data/check-runs/d11-compose-cycle-vm100-20261201/receipt.json`,
SHA-256 `da69572ff00fe4faf36ea93afbd3950aa9ec7850dc2ee0a1a4079d9e33b4453d`.

A second VM100 Compose rehearsal used the signed bundle path. A valid
successor and an identical retry opened admission. A changed pin, expired
bundle, foreign instance and older signed sequence left readiness closed
and preserved the previous snapshot. The issuer key was ephemeral.
Receipt `data/check-runs/d11-signed-pins-vm100-20261201/receipt.json`,
SHA-256 `7a6774c65ec3504113aa8450e6d6cb82997cbe9e522073b382d99bab829063ed`.

### Systemd schedule

The user service and timer templates are in
`deployment/e8/systemd/max-postiz-storage-observer@.{service,timer}`.
Install the templates only for the assigned non-root Docker scheduler
account. Provide `~/.config/max-postiz/storage-observer/<instance>.env`
with the deployment settings above and the absolute `D11_RUNNER` path to
`run_storage_observation_cycle.py` from the verified checkout.
The environment contains configuration, paths and identity. The actual
keys stay in their separate private bind mounts.

The service is one-shot. The timer measures the repeat interval from the
end of the preceding invocation. The host lock also serializes manual
runs. Use a timer override for the interval validated against the instance
policy's metric age and measured cycle duration. The checked-in two-minute
interval is a test starting point. Verify that the user manager continues
to run when the scheduler account logs out before relying on this timer.
[systemd.timer reference](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html)

Use the per-instance `systemctl --user status` and `journalctl --user-unit`
views to verify invocations and examine bounded failure codes. Check the
snapshot and readiness digests separately. A stopped timer does not pause
the editorial profile. For an immediate storage admission hold, use the
storage suspension role, with the timer stopped. The normal policy TTL
still applies when scheduling is interrupted.

After isolated acceptance and provisioning, use
`systemctl --user enable --now max-postiz-storage-observer@<instance>.timer`
under the designated scheduler account. Stop that exact timer to disable
new scheduled cycles. Check any active service invocation separately before
changing its inputs or enabling it again.

On VM100, `systemd-analyze --user verify` accepted both checked-in templates.
A transient user timer tested the same service type and scheduling semantics
with a five-second repeat interval. Two timed runs published snapshots.
An expired pin bundle kept readiness closed and preserved the last snapshot.
Replacing it with a valid successor caused the timer to publish again.
The transient unit was stopped afterwards. The two-minute template cadence
and installation on VM113 are still subject to deployment acceptance.
Receipt `data/check-runs/d11-systemd-cycle-vm100-20261201/receipt.json`,
SHA-256 `3582acad422805fa951bf085aabf887c9e3506bd4e424ca990a841ae16662d36`.

Retention records preserve active references/holds, unknown, sending, quarantine,
dispute, claims, approvals, dispatch, receipts, pins, used/cancelled items without
the exact hot dedupe key, and all classes without explicit policy. An existing
archive reference remains preserved until read-back/restore is proven and C05
purge is authorized through its existing path. A dry-run candidate is never an
instruction to delete.

## Not yet accepted

The `storage_governance` role still does not collect live metrics, query
PostgreSQL, reconcile bind mounts, produce a coordinated cross-service checkpoint,
perform archive apply, authorize C05 purge, run VACUUM, rotate backup dependencies,
or demonstrate physical disk reclamation. A separate E8 synthetic fixture now
copies one exact `archive_candidate` through C05 export/import/seal between two
different devices, then verifies manifest identity and full byte read-back. Its
CLI requires marker-bound disposable paths before opening SQLite. It retains the
hot source and does not call the purge authorizer; it is not a runtime
maintenance service or a production retention proof. The pure proof validator binds
current policy revision, exact resource/asset, manifest, bytes, and volume IDs; the
exact C05 revision is copied in the retention record. The caller-supplied SHA is
not a signature. Dry-run can report verified archive evidence,
but it still preserves the row and requires the existing C05 authorizer to purge.
The complete per-table/path
registry for each profile is also unproven. All policy examples remain
`synthetic_only=true`; no production threshold or retention period has been
selected. Runtime-v2 currently has only local synthetic contract tests. VM113
validation is postponed until the active 72-hour D12 window ends.
VM112 and working services remain untouched.

### C05 dual-filesystem rehearsal on VM100 — 1 December 2026

The [E8 rehearsal](../deployment/e8/README.md#c05-synthetic-archive-and-restore-proof)
exercised the C05 archive copy across real ext4 and tmpfs devices and reopened
both stores after a process exit between copy and seal. It verified a separate
restore to a fresh store and rejection of corrupt archive bytes. The archive was
temporary. A durable off-host archive, the maintenance role and dependency
retention, authorized hot-data reclamation, and the complete A26 cycle remain open.

## Source-derived profile inventory — 28 November 2026

[`profiles/storage-data-registry.synthetic.json`](../profiles/storage-data-registry.synthetic.json)
and its schema are a conservative source-derived inventory for `science_legacy`,
`news`, `recipes`, `finance` and `trend_media`. It groups known tables and path/
volume declarations by owner and lists source evidence. `coverage_status=partial` is
intentional: Compose/DDL declarations do not prove which services, tables, external
databases or mounts are present in a running instance. Postiz/Temporal/search
internal schemas and host-specific WAL, backup, Docker, model and temporary paths
still need runtime evidence.

Every class keeps exact dedupe keys hot, protects sending/unknown, quarantine and
disputed states, and has no numeric budget, expiry or archive permission. Unknown
paths/classes default to preserve. All gaps block production retention policy. Eight focused local
contract tests validate profile/storage scope, exact CREATE TABLE declarations per
source file (including PostgreSQL schema names and SQLite kind), Compose mount pairs,
and path provenance. The exact source-declaration index binds indexed strings to
source hashes; legacy 0.15.28 entries remain `pinned-index-only` where editable DDL
is absent, so the index does not prove installed schema. These checks do not replace
D12 runtime inventory or approve cleanup.

## Path and volume provenance — 28 November 2026

Known mount entries now pair the Compose volume/source key with the exact container target in the same `volumes` section declaration and point to the declaring Compose file; decoy mappings in other sections are ignored. An environment-based host path marked unresolved is checked only for its fixed target, not claimed as a resolved host location. Recept recipe journals are volume mappings, not filesystem paths. NEWS OpenCode volumes carry the explicit instance-ID naming from Compose; the raw NEWS volume remains unresolved because its actual project-scoped name is not proven. Postiz/Temporal/Search volume identity remains unresolved; the E3 search targets are `/usr/share/elasticsearch/data` and `/mnt/search-repository`. Finance `/run/finance` is a separate immutable, read-only staging input, not durable facts storage. Backup, WAL/temp, Docker and host-log placeholders remain gaps, not measured paths.

## D11 durable send admission — 28 November 2026

S03 evaluates `new_send` for a prepared `publish_send` (`max_send` or
`telegram_send`) inside `state.use_effect`, after permit/binding/fence checks and
before the atomic consume. It independently reads the pinned read-only policy and
snapshot, verifies their Ed25519 signatures and exact instance/profile scope, and
does not trust a receipt supplied by S23. An allowed/warning receipt is included
in the immutable C03 consume event before the executor can invoke the external
transport. A blocked decision leaves the effect prepared and returns a known
policy response; it creates no consumed attempt and calls no transport. Already
consumed, unknown and reconciliation paths do not repeat capacity evaluation.
Compose mounts two trusted public keys and the signed per-instance inputs read-only.
The local tests prove decision ordering, receipt binding, and S22/S23 no-retry
handling. 429 responses preserve a bounded `STORAGE_ADMISSION_*` reason: only
explicit transient sample/capacity/service causes map to `policy/wait`; configuration,
signature, scope, coverage/accounting and unknown causes map to `dependency/operator`.
No approved production policy exists; Docker, PostgreSQL and VM113 acceptance remain
open, and the current D12 window was not changed.


### Recipe role SQLite journals — 29 November 2026

The source-derived registry now includes `claim` and `heartbeat` SQLite tables created by the 0.15.28 S02/S09/S10 runner in `worker.sqlite`, plus S02 relay's `sent` table in `relay.sqlite`. Compose provides separate journal volumes for those role services. Host paths, actual project-prefixed volume identities and deployed contents remain unresolved; this addition does not change the partial/synthetic-only status or permit retention cleanup.


### Recipe model journals and planning worker gap — 29 November 2026

The inventory also records S14 operation (madlad.sqlite), S12 op (gateway.sqlite), and S13/S15
Native (session.sqlite/provider.sqlite) journals in their declared role volumes. S19/S20 planning worker's claims SQLite journal takes a caller-supplied CLI path and has no Compose volume binding in the source tree; its placement is explicitly a production-blocking inventory gap.

### Planner claims table declaration — 29 November 2026

The source-declared SQLite claims table is now listed with scope=unresolved. The schema name is known from 0.15.28 code, while its durable volume mapping is not; the production-blocking placement gap remains.

D10 inventory schema revision is now 2, reflecting the appended source declarations; partial/synthetic-only semantics are unchanged.

#### Compose binding follow-up — 29 November 2026

profiles/compose.recipe-planning.yaml now binds S19 and S20 to separate instance-named journal volumes and mounts only each role's token. The source-level binding is verified; the actual VM volume/device identity, backup/restore mapping, usage and inode measurements are unresolved and block production retention.

The registry revision is 3 after adding the source-verified S19/S20 Compose journal mount declarations; historical revision records remain unchanged.

### Protected-state contract closure — 29 November 2026

The synthetic registry schema now requires every D10 retention-protected state:
active, sending, unknown, quarantine, disputed, claim, approval, dispatch, receipt,
pinned, used and cancelled. A focused negative test removes each state in turn and
requires schema rejection. This closes a contract-validation gap only; it does not
establish complete runtime inventory, permit cleanup or change the partial and
synthetic-only status.

### Declaration-source reverse coverage — 29 November 2026

A reverse source audit found `editorial_control.metrics_role_instances` declared
in `profiles/registry.py` but absent from the registry. The table is now recorded
with unresolved runtime scope, and registry revision is 8. A regression test compares
all `CREATE TABLE` declarations across an independently pinned set of 16 source files
(PostgreSQL and SQLite) with the indexed locations, and mutations verify that dropping
a whole file or one C05 SQLite table is caught. This strengthens source coverage only;
it does not resolve runtime placement or production inventory gaps.


### Recipe planner network and journal scope correction — 29 November 2026

The earlier note that S19/S20 claims had unresolved source placement is superseded: Compose now binds the table's SQLite file to separate S19/S20 per-instance named journals, and registry scope is per_instance. The remaining gap is actual host/device mapping, backup/restore coverage and measured usage. The planner network is now deterministic per instance and guarded as an internal bridge with instance/purpose labels; a second host check requires unique healthy API Compose aliases before a job may run. No helper has been run against a server.

### Linux regression on VM113 — 5 December 2026

32 synthetic tests passed on VM113 in a disposable virtual environment with
the hash-verified 0.15.28 wheel. The four test modules cover backup catalog
rotation and interruption recovery, volume metrics, and component metrics.
The environment was removed after the run. The report is stored locally in
data/check-runs/news-ru-vm113-retention-linux-tests.txt. Docker/PostgreSQL
acceptance, repeated ingestion and retention, and physical space reclamation
remain open.

### PostgreSQL accounting on VM113 — 5 December 2026

The stock collector, run with the pinned 0.15.28 image and a restricted
observer, measured two disposable databases in one pinned PostgreSQL
container. The exact table totals were 442,368 and 819,200 bytes, including
primary-key indexes and TOAST. WAL was sampled once at 16,777,216 bytes
and carried as a shared cluster value. The observer could not write, and a
different system identifier was rejected. Both containers used a shared
loopback with no external network and were removed. Receipt:
data/check-runs/news-ru-vm113-d10-postgres-fixture.json. Production coverage,
WAL pressure, repeated archive cycles and physical reclamation remain open.

### WAL pressure on VM113 — 5 December 2026

A disposable PostgreSQL container used a dedicated 96 MiB WAL tmpfs.
The 0.15.28 collector recorded WAL at 16, 32 and 48 MiB with respectively
80, 64 and 48 MiB of free space. The synthetic D11 evaluator transitioned
from ready to warning to blocked and denied new collection and new send
while 48 MiB remained. This exercised reading and evaluation only.
The containers were removed. Receipt:
data/check-runs/news-ru-vm113-d11-wal-pressure.json.

### C05 rehearsal on VM113 — 5 December 2026

The existing fixture ran with the hash-verified 0.15.28 wheel and disposable
paths on devices 8:32 and 8:0. It rejected a same-device target, resumed
from a child exit after content finalization and before seal, and restored
one 800,000-byte asset with its original ID, revision and SHA-256. A corrupted
archive failed read-back, and the unchanged source remained readable. The
fixture paths were removed and no C05 purge was invoked. Receipt:
data/check-runs/news-ru-vm113-c05-archive-rehearsal.json.

### Staging reclamation on VM113 — 5 December 2026

The stock C05 staging reclaim Compose role ran with a verified 0.15.28 base
and no network. In each of three disposable cycles it removed 32 finalized
fragments, and the filesystem reported 8,392,704 more free bytes and 33 more
free inodes. Replay removed zero. The exact finalization receipt and SHA-256
of each 8 MiB final object survived. The observed reclamation applies to staging
only. Hot-source purge and full retention throughput remain open. Receipt:
data/check-runs/news-ru-vm113-c05-staging-reclaim.json.

NEWS reference preflight rejects counts when PostgreSQL row-level security
filters the observation table for the reader. A disposable VM113 PostgreSQL
fixture confirmed that a hidden link fails closed and remains present once
read visibility is restored. This read-only check does not authorize purge.

The complete C05 archive/NEWS preflight test module subsequently passed on
VM113 (15 passed, zero skips), with an exact 0.15.28 wheel and disposable
PostgreSQL over a Unix socket. It exercised exact, legacy and conflicting
NEWS links, excluded foreign-instance observations, checked read-only scope,
and rejected unavailable archive bytes while preserving the original.
The database container and fixture directory were removed. Receipt:
data/check-runs/news-ru-vm113-c05-preflight-postgres.log.

### Linux-регрессия D10–D11 на VM113, 6 декабря 2026
- На VM113 в изолированном Linux-контейнере 0.15.28 прошли 53 теста
  D10–D11: формирование и публикация подписанного снимка, допуск по данным
  о хранилище, ротация резервных копий и восстановление пакета. Включены все
  10 случаев, которые Windows пропускает из-за symlink и файловых блокировок.
  Для NEWS poll fixture использован закреплённый снимок исходников 0.15.28.
  Квитанция в data/check-runs/news-ru-vm113-d10-d11-isolated-5e0ced2e309c.json.
- Тесты работали без сети на синтетических файловых данных. Политика и тома
  рабочего стека не затронуты. Приёмка длительной нагрузки и измерение
  физического освобождения места на рабочем томе остаются отдельными проверками.

### Подготовка совместного восстановления на VM113

На VM113 в одноразовой PostgreSQL без внешней сети и опубликованных портов
создана схема из закреплённого образа Postiz 2.26.0. Снята выгрузка только
структуры: 88 таблиц, ноль организаций, 127007 байт. SHA-256 схемы
`6c21b5fa179e3cc00479616b2a6bcaa20c2a2755f65187dc7250a7c542524baf`
совпал после переноса. Тестовый контейнер удалён. Рабочие БД не читались
для создания выгрузки.

Схема включена в кандидатный пакет совместного восстановления с ведомостью
SHA-256. Квитанция в
`data/check-runs/d10-vm113-combined-adaptation/vm113-clean-postiz-schema-receipt.json`.
Совместный прогон ещё не запущен. Ему требуется отдельное Python-окружение
0.15.28, изолированный набор образов и внехостовый возврат зашифрованного
архива. Действующее окружение на VM113 сохраняется.

Отдельное окружение восстановления создано на выделенном томе VM113.
Точный wheel 0.15.28 установлен без сети поверх зависимостей из
закреплённого Linux-образа. Подтверждены ABI Python 3.12 и импорты
HTTPX, psycopg, Alembic, cryptography и pytest. Квитанция в
`data/check-runs/d10-vm113-combined-adaptation/vm113-private-runtime-receipt.json`.
Рабочее окружение не переустанавливалось. Совместное восстановление
ещё не запускалось.

Пакет перенесён на VM113 и проверен по ведомости SHA-256. Первый запуск
остановился при импорте отсутствующего `checkpoint_destination_budget`,
до создания контейнеров. Пакет дополнен, повторная проверка импортов прошла.
Пул адресов Docker по умолчанию исчерпан, поэтому для исходника и двух
восстановлений проверены отдельные непересекающиеся внутренние /28.
Конфигурация Docker не менялась. Исправленный сценарий совместного
восстановления запущен. Квитанция
`data/check-runs/d10-vm113-combined-adaptation/vm113-combined-job-r2.json`.

### Результат совместного восстановления на VM113

На изолированном стенде 0.15.28 зашифрованный архив размером 614 636 байт
прочитан вне VM113. Контрольная сумма SHA-256 совпала с квитанцией создания.
Проверенные байты возвращены в гостя, исходная копия удалена до
восстановления. Финальная квитанция имеет состояние `passed`.

Сошлись черновик Postiz и его адресат, история Temporal, поисковая
видимость, Redis, SHA загруженного файла, данные редакционной БД и
закреплённый объект C05 с доказательством прав. Очистка закреплённого
объекта отклонена. Защита от дублей сработала, исход `unknown` сохранился,
внешних эффектов ноль. Временные контейнеры тестового проекта и сети удалены.

Финальная квитанция и квитанция возврата находятся в
`data/check-runs/d10-vm113-combined-adaptation/`. Восстановлены
синтетические данные. Для постоянного боевого сбора требуется отдельный
актуальный подписанный снимок состояния хранилища этого экземпляра.

## NEWS RU VM113 RSS

1. Сверить текущую политику, подпись, доступность тома, резерв места и inode, состояние резервной копии и изолированного восстановления. При отсутствии разрешения на обслуживание временных фрагментов ограничиться чтением. Зафиксировать состояние пауз, операций и очереди.
2. Раздельно измерить objects, staging, manifest.sqlite3 и данные PostgreSQL. Для прогноза учитывать один исходник на уникальный объект. При расхождении хешей сохранить все файлы для сверки.
3. Только при наличии разрешения запускать отдельную роль обслуживания. Модуль news_staging_maintenance формирует ограниченный план для уже открытого доверенного хранилища. Сам модуль не проверяет допуск, не выдаёт полномочия и не запускает расписание. Не использовать тестовый маркер C05 для рабочих данных.
4. Зафиксировать план до применения, результаты по каждой операции и фактическую разницу свободных блоков и inode. Отдельно проверить исходные байты, квитанцию, повтор и сохранность незавершённых загрузок. После сбоя сверить результат ранее начатой партии.
5. Дождаться нового подписанного снимка и штатного разрешения операций. Проверить новый опрос в source_poll_events, чтение материала и отсутствие дублей. Не снимать ручные паузы. После изменения наблюдателя собрать контрольные данные на текущем образе и конфигурации. Интервал без успешного опроса для этой проверки не подходит.
