# Isolated Postiz idle-process candidate

This directory defines a test-only image derived from the exact E3 Postiz
2.25.1 image paired with the pinned 0.15.28 agent. It does not change the
existing image tag, E3 Compose files, profiles, or runtime containers.

The pinned E3 wrapper starts nginx and then launches each package through
`pnpm --filter ... run pm2`. Each package's `pm2` script in turn starts pnpm as
the managed process. Its package `start` command is:

- backend: `dotenv -e ../../.env -- node --experimental-require-module ./dist/apps/backend/src/main.js`;
- orchestrator: `dotenv -e ../../.env -- node --experimental-require-module ./dist/apps/orchestrator/src/main.js`;
- frontend: `dotenv -e ../../.env -- next start -p 4200`.

The candidate keeps nginx and PM2 supervision, loads the same `/app/.env` with
`dotenv` 16.6.1 from the pinned image, and gives PM2 the production Node/Next
entrypoints directly. It deliberately omits the upstream `prisma-db-push`
startup step; schema changes remain a separately authorized operation.

Build only after the exact base image is present and its image ID matches the
guard in `build_candidate.py`:

```sh
python3 build_candidate.py
```

The build is offline and writes only the new
`max-postiz-linux:0.15.28-e3-idle-candidate` tag. Do not point an existing E3
Compose project at it. Runtime acceptance requires a separate disposable
profile clone with its own Postgres, Redis, Temporal, Elasticsearch, and
profile API state. Measure the baseline and candidate with the same warmed
health checks and process/cgroup samplers; verify each panel and paused/no-send
state before comparing memory. The reported ~47 MiB pnpm processes indicate a
possible saving, not a measured reduction for this candidate.

Local static test:

```powershell
python -m pytest -q multifunctional-platform/deployment/e3/idle-candidate/test_idle_candidate.py
```

Passing this test confirms only that the candidate retains the specified
commands and isolation pins. It does not establish lower memory use or
co-residency with a model.
