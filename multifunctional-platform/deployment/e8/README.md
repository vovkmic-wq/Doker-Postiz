# E8 source bundle

`source_bundle.py` builds a deterministic transfer archive from two approved
inputs: the tracked platform tree and its ten Postiz adapter changes at a clean Git commit,
and `data/platform-e0/source-snapshot.zip` whose SHA-256 is pinned in the reuse
manifest. The latter must report package version `0.15.28` in both `pyproject.toml`
and `src/max_postiz_agent/__init__.py`. Format v2 places the current native Postiz adapter and its build checks in
`deployment/postiz-max/`. Other root application files come from the pinned snapshot.
The original ZIP is retained at its pinned path so E3 instance preparation can verify it. The archive also places the pinned snapshot under
`data/platform-e0/build-source-20261125/` for existing offline tests that expect
that path.

Build from the repository root after committing the intended platform changes:

```powershell
$bundleCommit = git rev-parse HEAD
python multifunctional-platform/deployment/e8/source_bundle.py build `
  --repo . `
  --output "data/platform-e8/bundles/platform-$bundleCommit.tar.xz"
```

The tool refuses a dirty worktree, an existing output, a source archive whose
SHA differs, unsupported file types, forbidden paths and common private-key or
token markers. It stores tracked platform files, the explicit Postiz overlay and the validated 0.15.28
snapshot. The output directory is ignored by Git. The receipt includes the
commit, package version, archive size/SHA, file count and an exact per-file
manifest. No wheel, credentials, cookies, installers, Docker volumes, model
weights or runtime reports are included.

Verify on the receiving host using the commit and archive SHA obtained
independently from the builder output. Do not take the expected SHA from the
sidecar being verified:

```powershell
python multifunctional-platform/deployment/e8/source_bundle.py verify `
  --archive platform.tar.xz `
  --sidecar platform.tar.xz.manifest.json `
  --expected-commit <commit-from-builder> `
  --expected-sha256 <sha-from-builder>
```

The verifier checks the independent archive SHA, complete XZ stream integrity,
safe and unique TAR paths, exact file/directory sets, per-file hashes, exact
0.15.28 metadata and commit identity. Optional `--extract-to` requires a new
directory and extracts only verified regular files. Interrupted builds leave a
reservation lock; inspect the output directory before removing a stale lock.

The archive regression suite covers dirty trees, integrity, unsafe paths, private
markers, baseline versions and concurrent output. After transfer, verify the
archive in the guest with the expected commit and SHA from the build receipt.

## Rehearsing VM113 database recovery

Run these commands on VM113 with the four synthetic E3 profiles installed.
Both scripts check fixture identifiers and use the database image already present
on the guest. Each temporary PostgreSQL server accepts only local Unix sockets.

```sh
sh check_e3_control_restore.sh
bash check_e3_instance_restore.sh
```

The first script restores the shared control schema and checks its nine tables
and four instance-scoped roles. The second dumps and restores the editorial,
Postiz and Temporal databases for each profile. The custom-format archives
retain object definitions and data. The second script checks a restored dump
against its source archive by comparing the complete sets of COPY rows, empty
tables and sequence values. Comparing against the archive allows Temporal to
continue writing while recovery is tested. Large-object or INSERT representations
require a separate verifier and cause this check to fail.

Both runs keep private mode-0700 directories on the fixture volume, including
their archives and checksums. The temporary servers are removed on exit.
Database rehearsal covers the named fixtures. The full migration rehearsal
also needs the remaining assets, paused application startup, unknown-outcome
reconciliation, rollback and the mixed 72-hour workload specified in the acceptance matrix.

## Measuring the synthetic management route

On VM113, set `probe` to the path of `check_profile_latency.cjs` and change
to the E3 fixture directory containing the private `uistacks` directory. The
following Bash command starts one authenticated client for each local Postiz
instance. Each client warms one request, reads and validates 32 complete
paused profiles in sequence, and checks nearest-rank p95 against 2000 ms.

```bash
pids=()
for p in news recipes finance trend-media; do
  docker exec -i "e3ui-$p-postiz-1" node -e "$(cat "$probe")" <"uistacks/$p/login.json" &
  pids+=("$!")
done
result=0
for pid in "${pids[@]}"; do wait "$pid" || result=1; done
exit "$result"
```

Login and warm-up time are excluded. Errors, redirects, unexpected revisions and
timeouts fail the run. Only latency summaries are printed. This short measurement
covers the management read route during concurrent access. Replay traffic,
per-profile material preparation and mixed-workload soak are measured separately.
