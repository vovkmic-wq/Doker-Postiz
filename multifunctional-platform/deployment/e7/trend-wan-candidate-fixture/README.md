# E7 Wan candidate source

`original.md` is a new wholly fictional source for the topic
`topic-paper-moon-lanterns-v2`. Its source SHA-256 is
`28e4abe5aa301a561d35b2d2ec16ef0d2fbc593d4421a5bb61d3fc0fba4c189c`.
This directory supplies pinned selection evidence. `terms.md` covers the new
original and three fictional publisher signals for local selection only.
The separate `video-generation-terms.md` covers one private video use for
the exact retained VM113 G2 selection. The glass-gardens generation
preparers recognize only their own original.

Run `python multifunctional-platform/deployment/e7/run_trend_selection_acceptance.py
--fixture paper-moon-lanterns-v2` from the repository root with its isolated
control and trend test DSN pairs and `EDITORIAL_CONTROL_TEST_DISPOSABLE=1`.
Use the restricted runtime roles for readback. The runner clones the
disposable seeds and keeps the originals unchanged. The output binds the
new selection ID, selection receipt SHA-256, policy revision, cutoff, source,
terms and publisher evidence hashes. Keep it in ignored local test storage.
This command verifies selection only. Its receipt always records
`video_generation_authorized=false` and `publishable=false`.
The isolated acceptance Compose uses the glass-gardens fixture by default.
Set `TREND_SELECTION_TEST_FIXTURE=paper-moon-lanterns-v2` to select G2. Both
fixture directories and the fixture module are mounted read-only.

### Retain one selection for a later Wan window

Use the same CLI on a persistent **disposable** PostgreSQL test project with
`--retain-selection-for trend-synthetic-<12 lowercase hex digits>`. Choose
that identifier once and reserve it for this test. The mode requires G2,
four explicit file-based admin/runtime DSNs with host, port, user and
database, and
`EDITORIAL_CONTROL_TEST_DISPOSABLE=1`. Seed names must end in `_test` or
`_fixture`, with no instance or media data. Use the existing restricted
runtime roles and keep seed and clone access on the private test network.

The CLI predicts the control and trend clone names from the instance ID
and logs them to stderr before cloning. It refuses already occupied names.
It retains one paused profile revision, three signals, one score and one
selection; it creates no media journal. The donor PostgreSQL must stay
running until the separate window. Temporary credential files used by the
runner expire on exit. To read back later, use the same restricted role
secret with only its database field set to the exact reported clone name.
Keep the receipt and database names in ignored test storage.

If work stops partway through, inspect the logged clones read-only.
The runner does not clean up or retry a partial result. Preserve the partial
state. The retained control profile describes the three selection signals.
Review and bind a separate one-source destination before any future Wan write.

### Exact G2 private preview

The local source grant is pinned to instance `trend-synthetic-64bf71a32c09`,
selection `selection-127771d0f26452da119f657b603effcded5b2a6a`, and the
full selection receipt SHA-256
`55d38fba4071d97d2afd563cd24596f329440d5f6a66097536945fc31ed35944`.
The terms SHA-256 is
`9e998d6c38af7e48cea4cbb45ee78577a40229ffecaa30ecc451cbada451286b`.
The fixed expiry is 2026-12-06 14:43:08.762951 UTC.
The sole canonical source is the disabled `fixture-g2-us` row, with the
exact frozen URL, publisher group and evidence hashes.

The separate `profiles/synthetic_trend_video_g2.py` entrypoint accepts
`--trend-dsn-file` for `trend-pg:5432/e7_trend_64bf71a32c09_fixture` and
`--destination-dsn-file` for
`wan-control-pg:5432/e7_wan_g2_64bf71a32c09_fixture`. Both credentials are
restricted. The command checks both roles in read-only transactions and
rejects the original three-signal control clone. The new one-source
destination must be provisioned separately within an approved fixture window
with media generation disabled. The preview returns exact request/source/
model pins and `runtime_authorized=false`. It does not initialize media,
write a job, change a profile, verify mounted model weights or contact Comfy.

### Held preparation preflight

`profiles/synthetic_trend_video_g2_preparation.py` has an internal, read-only
inspection function. It recomputes the exact preview digest from the displayed
receipt under the registry's per-instance advisory lock. The prompt itself
is rederived from the pinned original. It then verifies signed runtime v2
`new_preparation` for the exact `trend_media` instance and verifies the
local, pinned Wan graph and backend configuration without connecting to
Comfy. A stale, denied or warning storage receipt does not produce a candidate.

The media probe uses a separate `e7_media_g2_64bf71a32c09_fixture` database
and restricted `e7_media_g2_audit` role. It checks the existing schema
version and DDL digest and scopes the read to the exact request. Any planned
or unknown existing request remains available for reconciliation and stops
new preparation. The returned candidate is in-memory and non-executable.
This module provides no command line, role grants, job writes or provider
calls.

The current media DDL has immutable snapshots and event history, with no row
policies on either journal table. A separate exact per-instance policy on
both tables and a constrained writer must be reviewed before enabling job
writes. The runtime must demonstrate the scoped role cannot access or insert
another instance's rows and cannot bypass the policies. A successful status
probe alone does not establish that contract. Keep the candidate off any
media worker database and leave the destination profile paused.

The explicit lower-level `media_generation_store.prepare_held_g2_job`
primitive has no CLI or runtime caller. A disposable PostgreSQL proof used
the dedicated `e7_media_g2_preparer` role with SELECT and column INSERT only,
forced RLS on both journal tables, and an exact approved snapshot-hash pin in
the database policy. The primitive derives that hash from the two supported
owner-installed INSERT policies, with exact scoped SELECT policies and no
additional policies. The caller does not supply the approval hash. The
database, schema and three journal tables must belong to `postgres`; the
preparer and audit role have exact effective column permissions, no schema
CREATE privilege and no access to bypass RLS. If a policy changes shape,
the primitive stops before writing. The role needs no UPDATE grant. The prepare path keeps
the existing per-request advisory lock and unique key, reads with plain
SELECT, and refuses every existing exact request under reconciliation.
The event writer has SELECT on `recorded_at`. An explicit write to that column
is denied, so PostgreSQL records the time with its default. The opt-in
`profiles/test_g2_media_policy_postgres.py` proves that boundary on a fresh
local PostgreSQL 16.15 cluster. It requires the exact disposable fixture DSN
in `EDITORIAL_G2_MEDIA_RLS_TEST_DSN` and explicit
`EDITORIAL_G2_MEDIA_RLS_TEST_DISPOSABLE=1`. The test leaves no application
runtime role or provider connection.
The general store entrypoint refuses the reserved G2 identity. Convert
the candidate deadline with `typed_held_snapshot` for the store's datetime
input. This conversion and the fixture proof supply no authority for a live
write. Review the actual policy predicates and immutable approval input before
connecting the primitive to a runtime entrypoint.

The current worker and runner hold the exact G2 instance and request before
model or transport access, regardless of snapshot marker. Another instance
or request continues through its own existing safeguards. Review and approve
a separate exact runtime authorization
contract before accepting a durable job for this request. A held candidate
must not be inserted as a workaround. Runtime additionally requires the
pinned model mount, a fresh generation admission and the one-shot submission
policy. The acknowledged absence of another request does not reserve the ID.

Before any mutating preparation, the isolated runtime must establish:

1. A fresh exact selection readback on the intended isolated acceptance
   instance. Compare its original and three publisher hashes with the pinned
   files. A separate local rehearsal receipt does not identify that instance.
2. The exact terms and unexpired deadline of the pinned selection. Never
   transfer authority to another selection or retry an unknown claim.
3. One disabled source in the separate destination profile, tied to the
   frozen selection and its rights evidence. Keep the profile paused/manual
   and publication targets empty. A new validator scope must check the
   G2 pins before initializing the media journal or writing a profile.
4. The approved E7 model/workflow/endpoint pins, VM113 capacity window and
   signed runtime storage admission for the new instance. Preserve one
   durable submission and verify C05 bytes and separate visual review.

Neither the spent glass-gardens image terms nor the historical Wan terms
apply to this source. The candidate stays private and unpublished.
