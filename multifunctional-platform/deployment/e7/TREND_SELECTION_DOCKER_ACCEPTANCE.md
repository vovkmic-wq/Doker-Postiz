# E7 trend selection Docker acceptance

This acceptance slice exercises the exact trend selection/replay-selection
implementation from commit `63bd88a2ba58855506b5651e849a9ca33df77c8d` in a
Docker image based on the pinned E1 0.15.28 image. It uses two pre-existing,
isolated disposable PostgreSQL seed databases: one control registry and one
trend observation store. Each run creates uniquely named `_fixture` databases
with `CREATE DATABASE ... TEMPLATE ...`; it never resets, drops, or terminates
sessions on the seed or cloned databases. Failed clones are retained for
investigation and never reused.

The tests cover selection CAS/idempotency, replay, conflict after a profile
revision change, instance-scoped operation IDs, RLS rejection of a foreign
profile selection, absence of a foreign selection row, foreign snapshot/selection
replay rejection, and `publishable=false`. The test DSNs are seed/admin credentials;
the subprocess under test uses separately supplied restricted runtime DSN
files, rewritten in a temporary directory to target the fresh copies. Runtime
roles must differ from seed admin roles. The runner copies and verifies the
effective database-level `CONNECT`, `CREATE`, and `TEMP` privileges from each
seed. No DSN content is printed or copied into the repo. The test image
intentionally does not need pytest: a small standard-library runner
invokes the shared integration function; pytest remains a thin wrapper over
that same function for local test runs.

## Prepare and build

Run from the repository root with the exact 0.15.28 Python environment:

```powershell
python multifunctional-platform/deployment/e7/trend_selection_acceptance.py build
```

The command extracts a clean git archive of the pinned commit under ignored
`data/platform-e7/trend-selection-acceptance-v3/`, builds with `--network=none`,
and checks that the image contains `max-postiz-agent==0.15.28` and psycopg. The
image is tagged `max-postiz-trend-score:0.15.28-selection-63bd88a2ba58`.
It refuses to replace a changed context or overwrite its manifest.

## Run against saved fixtures

Run only after the separate soak test has completed and the VM resource window
has been explicitly opened. Set paths to four ignored local secret files:

* control test DSN: disposable control DB, used only for setup/assertions;
* trend test DSN: disposable trend DB, used only for setup/assertions;
* control runtime DSN: restricted role used by the agent CLI;
* trend runtime DSN: restricted role used by the agent CLI.

The DSN files must be regular files of at most 4096 bytes. Supply their paths
and the names of the two existing Docker networks; never pass DSN values on the
command line:

```powershell
python multifunctional-platform/deployment/e7/trend_selection_acceptance.py run `
  --context data/platform-e7/trend-selection-acceptance-v3/source-63bd88a2ba58 `
  --control-network <private-control-db-network> `
  --trend-network <private-trend-db-network> `
  --editorial-control-test-dsn-secret-file <ignored-control-test-dsn-file> `
  --editorial-trend-test-dsn-secret-file <ignored-trend-test-dsn-file> `
  --editorial-control-dsn-secret-file <ignored-control-runtime-dsn-file> `
  --editorial-trend-dsn-secret-file <ignored-trend-runtime-dsn-file>
```

Before starting the one-shot test container, the runner requires distinct
existing Docker networks with `Internal=true`, validates the rendered Compose
contains only the non-published test service, and executes with
`--no-deps --rm`. The overlay inherits the private DB attachments from the
existing trend-score Compose and adds only the read-only test inputs and secret
files. It neither starts nor modifies the saved PostgreSQL containers.

The first VM run failed at `init`: the cloned trend database lacked the source
database's `CREATE` privilege for restricted role `score_writer`. The harness
now copies and verifies effective database privileges before invoking the
application. The clone-and-grant path passed on a temporary loopback-only
PostgreSQL 17.6 cluster with separate control/runtime roles. The full selection
integration was then rerun on VM113 with two new marked `_fixture` databases
and agent 0.15.28. It added three observations and one score to the trend
clone and produced one selection for the tested instance. The run verified
compare-and-set, idempotent replay, rejection
of a foreign instance by RLS and unchanged seed counts. The failed
earlier clone pair was kept separately.

The private receipt is in the ignored
`data/platform-e7/trend-selection-acceptance-v6-20261127/` directory.
The runner output SHA-256 is
`4acb4b5ecbbdcd18986a1dc25fb305785021f0a802bdd64a36a5aab5fddef5e2`.
This accepts synthetic trend selection. The result was `publishable=false`
and the run produced zero external sends. Generation and visual QA have
their own acceptance evidence.
