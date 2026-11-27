# Temporal visibility candidate rehearsal

`temporal_visibility_candidate.py` checks the supported recovery path without
changing any E3 service. It restores one pinned `recipes` or `finance` temporal
PostgreSQL archive into a new scratch database, then starts Elasticsearch and
the exact pinned Temporal auto-setup image on a new Docker `--internal` network.
No host ports are published and no original E3 containers or networks are used.

Run it on VM113 only after the separate memory window is released and the
`/srv/max-postiz-e1` mount is available:

```sh
python3 multifunctional-platform/deployment/e8/temporal_visibility_candidate.py \
  recipes --confirm-isolated-candidate
```

Repeat with `finance` only after the first candidate has cleaned up. The runner
requires at least 7 GiB `MemAvailable`, checks both archive hashes against their
pins, and rejects any dump path outside the private E8 archive directory. It
uses the pinned PostgreSQL 16, Elasticsearch 7.17.27 and Temporal auto-setup
images already present on VM113. The auto-setup container creates the
visibility index and template using its bundled v7 schema.

The JSON result contains database row counts, index/mapping identity and
application `workflow list` read results; it never includes workflow IDs,
payloads, credentials, or raw Postgres output. A `candidate_verified` result
means the schema and list operation work on the clone. The separate
`system_visibility_matches_database` flag is required to determine whether the
new index also exposes the four retained system executions. Creating an empty
index is not a backfill and must not be reported as restoring historical
visibility when that flag is false.

The runner removes its exact candidate containers, private network, and scratch
volumes in `finally`. It leaves the original profile databases, indexes,
volumes, container IDs and Compose definitions untouched. A failed candidate
does not authorize running the setup command against either original profile.
