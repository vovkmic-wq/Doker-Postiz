# SPb/LO source catalog import

This directory is a provenance-preserving, inert import of the user-provided
catalog dated 2026-12-06. `565_istochnikov_SPb_LO_2026-12-06.json` is the input
copied byte-for-byte; `catalog-provenance.json` records its SHA-256, byte count,
row count, and the per-row hash method. `565_candidates.disabled.json` is the
deterministic generated candidate artifact.

The importer accepts only the reviewed input SHA-256 below. A changed catalog
must be reviewed and its digest deliberately updated in `catalog_import.py`;
the generator also rejects malformed endpoint and evidence URL fields instead
of silently omitting them.

Pinned file hashes:

- Input catalog: `07024a88637b469cdbe2454a05e56ff6c21648e6d4c48cade810786d41349fb4`
- Disabled candidate artifact: `b896f1e1b3282bdf5cdd1cfb501999597e3fdae36854d26bcefa8bdbe566e29a`

Every row is marked `disabled_unverified_candidate`. Every endpoint, including
HTTPS endpoints, has `runtime_eligible=false`; HTTP endpoints are explicitly
marked `non_https_http_endpoint=true` and are never rewritten. Website, RSS,
forum, primary-reference, and messaging-platform URLs retain their original
field and exact string, including query parameters. Scalar fields and list-valued
`alternate_vk`, `alternate_max`, and `regional_pages` preserve source order and
record list indexes. Regional pages are reference-only. Telegram, MAX, and VK
rows are references only; this import does not provide generic messaging
crawlers.

All rights, collection, translation, external-publication, media, activation,
admission, and polling flags are false. The historical `checked_on` field is
metadata from the source catalog, not a current check. Import validation does
not establish access, rights, freshness, editorial uniqueness, redirect safety,
or permission to collect or publish. No source was fetched, admitted, activated,
or added to an active profile or `schemas/sources.json`.

This import is a disabled candidate catalog, not an enabled web-source registry;
its rows therefore need not carry `article_url_policy`. Before enabling or polling
any RSS/HTML/JSON source, add and review its exact HTTPS origin and non-root article
path prefixes. A feed's own URL does not grant scope over every article it links to.

Regenerate locally with:

```powershell
python multifunctional-platform/profiles/source-candidates/catalog_import.py
```

The generator only reads the bundled JSON and writes deterministic JSON files;
it has no network client. Source admission remains a separate reviewed process.

## Technical RSS screening

The read-only screen verifies the pinned disabled catalog and reports exact
HTTPS endpoint availability, RSS/Atom parsing, dated items, and unique same-origin
links published in the previous two hours. It rejects redirects and never
activates a source. The report stores body hashes without retaining feed text.

```powershell
python multifunctional-platform/profiles/source-candidates/catalog_probe.py --catalog multifunctional-platform/profiles/source-candidates/565_candidates.disabled.json --output data/news-rss-screen.json
```

Pass `--id <catalog_id>` more than once to limit a run. Keep the report in local
ignored storage. Before admission, prove access from the deployed collector and
review exact source rights, article scope, and region. Telegram, MAX, and VK
references require their own authorized source connectors. The RSS check does
not call those APIs or establish those permissions.
