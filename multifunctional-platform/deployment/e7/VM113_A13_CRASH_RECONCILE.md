# E7 A13 synthetic crash and reconciliation on VM113

## Purpose and boundary

This acceptance slice verifies the durable submit claim and restart recovery
through the exact 0.15.28 Comfy adapter, `MediaGenerationRunner`, PostgreSQL,
and a local HTTP fixture. It does not load a model, generate media, exercise
A12, or contact an external service. The HTTP fixture accepts one synthetic
request, records it in a test-only state file, and holds the response so the
worker can be killed after acceptance.

The test used the existing VM113 immutable platform image
`sha256:1ca44e7f493d724e5d2f2950ad3c2b133bf593cdf6a557ffadf5a21ef60cc1ce`
and PostgreSQL 16.15 image
`sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f`.
Its dedicated Docker network was internal, subnet `198.18.25.64/28`, with no
published ports. CPU, memory, PID, and tmpfs limits were set on the test
containers. VM112, E3/E5 containers, working servers, and publication routes
were not changed.

## Transaction boundary

The first run exposed that nested `connection.transaction()` calls can be
savepoints when a psycopg connection already has an implicit outer transaction.
That can leave the `submitting` claim invisible while the HTTP request is in
flight. `submit_once()` and `reconcile_unknown()` now fail closed unless given a
dedicated autocommit connection in `IDLE`. The test worker opens that connection
with `psycopg.connect(..., autocommit=True)`, so each store transaction commits
when its context exits. The runner unit tests also reject ordinary or already
active connections before claim or provider calls.

## Verified hard-crash run

For instance `e7-a13-synthetic-r9`, request `a13-crash-06`, the independent
PostgreSQL connection observed `submitting|none|2|2` while the single fixture
POST was accepted and the submit worker remained running. The worker then exited
with code 137 after SIGKILL. PostgreSQL still showed the same
`submitting|none|2|2` claim after the crash.

The recovery worker made one history GET and one queue GET. It found the exact
synthetic remote ID and persisted `submitted|synthetic-a13-job-6|4|4`. A replay
of `submit_once()` returned `not_submitted`; the fixture still showed exactly
one POST. The final event sequence was `prepared → submitting → submit_unknown
→ submitted`. This demonstrates recovery from a committed claim after process
loss without resubmission.

The redacted machine receipt is in ignored runtime data at
`data/platform-e3-runtime-20261127/e7-a13-r9/A13-crash-reconcile.json` and on
VM113 under `/srv/max-postiz-e1/e7-a13-20261127-r9/`.

## Harness notes and remaining limits

Preliminary synthetic runs exposed test harness issues: r6 lost its temporary
database after an acceptance-marker race; r7/r8 used a fixture body read that
could wait for an extra byte; r9's wrapper initially queried a nonexistent
PostgreSQL role. These runs were not repeated with their request IDs. The r7
and r8 synthetic accepts were reconciled once through history/queue GETs and
their replays did not submit again. The final r9 readback and recovery were
completed manually against the saved exact synthetic IDs after the wrapper's
role error. No live request was sent.

The selected model/workflow pins are test placeholders. There is no approved
production ComfyUI workflow or model inference in this result. A12, generated
media QA for a real model output, rights review, and production worker/Compose
wiring remain separate acceptance work. After QGA access returned, the resolved
r7–r9 test containers, internal networks, and temporary credentials were
removed. The r6 synthetic fixture state was retained because its temporary DB
had been lost by the early harness; no container or network for r6 remains.
