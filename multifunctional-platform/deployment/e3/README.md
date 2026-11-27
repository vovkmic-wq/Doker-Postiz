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
