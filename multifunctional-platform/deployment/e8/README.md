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

Acceptance is currently offline and synthetic: `test_source_bundle.py` tests
build/extract, dirty-tree refusal, independent checksum and commit mismatch,
truncated XZ, private markers, unsafe paths, TAR links/duplicates, duplicate
manifest rows, malformed/missing pinned version files, extraction rollback and
concurrent-output/target-race protection (24 tests). This does not establish secure
transfer or VM113 execution, a database backup/restore, service recovery, or
the E8 soak criteria. Transfer must be followed by an independently read-back
SHA and file count on the guest before guest-side tests are reported.
