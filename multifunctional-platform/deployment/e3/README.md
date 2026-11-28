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

`deployment/postiz-max/Dockerfile.production` starts from the digest-pinned
Postiz 2.25.1 OCI image and rebuilds the native backend, orchestrator and
frontend. The source manifest pins upstream commit
`91c91f633a0175fb3914dba64c932928c514b72a`; `--source-root` requires that exact
Git `HEAD` and verifies all 11 pinned source files before a build is allowed.
The current local checkout is kept under ignored `data/postiz-2.25.1-source/`.

```sh
node deployment/postiz-max/build-production-image.cjs --check \
  --source-root data/postiz-2.25.1-source
node deployment/postiz-max/build-production-image.cjs --build \
  --test-only-vulnerable-upstream \
  --source-root data/postiz-2.25.1-source \
  --origin http://127.0.0.1:14007 \
  --tag max-postiz-linux:0.15.28-e3-test-only
```

The build command is still **not runtime acceptance**: it requires an available
local Docker daemon, a fresh unused image tag and approved real origin. No
Postiz image has been built or started in this checkout. Upstream v2.25.1 is
known vulnerable to three critical issues: [CVE-2026-115931](https://gadvisory.org/advisories/PSA-2026-JNXM56) (fixed in 2.25.2),
CVE-2026-115932 and CVE-2026-115933 (fixed in 2.25.3). The official 2.25.3 release
announces those latter two fixes and recommends upgrading ([release notes](https://github.com/gitroomhq/postiz-app/releases/tag/v2.25.3));
the vendor-assigned CVE records describe [arbitrary file read via media](https://www.cve.org/CVERecord?id=CVE-2026-115932)
and [forged signed tokens](https://www.cve.org/CVERecord?id=CVE-2026-115933). The
builder therefore rejects ordinary builds of the 2.25.1 pin. Its explicit
test-only escape hatch requires literal loopback origin and a `-test-only` tag;
production requires a patched pin and a full E3 reacceptance. The build CLI
enforces this restriction only when that CLI is used; the image has no runtime
guard against manual retagging or a direct Compose reference. Do not promote or
deploy the 2.25.1 image. A future deployment path must verify the immutable image
identity against a security-approved release manifest, not trust a mutable tag
or caller-supplied label.

The E3 Postiz image runs the upstream nginx service on port 5000. The browser
probe opens its compiled loopback origin on port 14007 inside the fixture
network namespace. Render the additional loopback listener from the exact
image and mount the result using `compose.browser-fixture.yaml`. Each instance
gets its own configuration file. For example, from the instance directory:

```sh
sh "$project/multifunctional-platform/deployment/e3/render_loopback_nginx.sh" > loopback.conf
export E3_FIXTURE_NGINX_CONFIG="$PWD/loopback.conf"
docker compose -f compose.json -f "$project/multifunctional-platform/deployment/e3/compose.browser-fixture.yaml" config --quiet
```

Here `project` is the repository root. Supply the same Compose files and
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
