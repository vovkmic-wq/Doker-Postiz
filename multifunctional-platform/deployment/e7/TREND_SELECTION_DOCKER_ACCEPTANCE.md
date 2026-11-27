# E7 trend selection Docker acceptance

This acceptance slice exercises the exact trend selection/replay-selection
implementation from commit `63bd88a2ba58855506b5651e849a9ca33df77c8d` in a
Docker image based on the pinned E1 0.15.28 image. It uses two pre-existing,
isolated disposable PostgreSQL fixtures: one control registry and one trend
observation store. It does not create, reset, or stop database services.

The tests cover selection CAS/idempotency, replay, conflict after a profile
revision change, instance-scoped operation IDs, foreign score/selection
rejection, and `publishable=false`. The test DSNs are seed/admin credentials;
the subprocess under test continues to use the separately supplied restricted
runtime DSN files. No DSN content is printed or copied into the repo. The test
image intentionally does not need pytest: a small standard-library runner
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

The local check performed while preparing this harness was limited to Python
syntax/help and the focused pytest entry point. It skipped because disposable
DSN files were not available. The first VM run reached the one-shot container
but exited before the test function because the pinned E1 image has no pytest.
No test logic ran and no profile or selection rows were written; the two saved
source databases remain unchanged. The harness now calls the shared
`trend_score_integration.py` function directly through the standard-library
runner. A rerun requires a new explicit resource window and fresh `_fixture`
database clones; the failed setup is not reused as an ambiguous run.
