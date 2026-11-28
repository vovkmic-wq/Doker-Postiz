# S07 JSON-LD parser boundary

This module is a subcomponent of [S07 Collector](../contracts/recipes-v1.2.0/specs/containers/S07-collector.md)
and only prepares content for the [C02 recipe contract](../contracts/recipes-v1.2.0/specs/CONTRACT_CATALOG.md).

`profiles/recipe_jsonld_parser.py` is a pure extraction step for already-fetched
HTML. `parse_recipe_jsonld(html: bytes, canonical_url: str)` performs no network
requests and returns `parsed_unverified` content plus the canonical/source URL,
author, and parser version. Current `recipe-jsonld-v2` also extracts up to 50
canonical HTTPS image references from Schema.org `image` values (string or
`ImageObject`). It never downloads or inspects those targets. Exact historical
`recipe-jsonld-v1` replay remains available and retains its previous result
shape without `source_media_urls`. Input is capped at 2 MB; JSON-LD is capped at 32
script blocks; ingredients, steps, and equipment have explicit item limits.

The parser requires one unambiguous complete `Recipe` object with a declared
`en` or `ru` language, title, cuisine, category, author, ingredients, and
instructions. Repeated identical graph nodes are collapsed. Distinct recipes,
conflicting canonical URLs, ambiguous cuisine/category/author/yield, missing
required content, malformed JSON-LD, and oversized or invalidly encoded HTML
fail with stable `RecipeParseError.code` values. Ingredient strings are
preserved as lexical amounts; unit conversion and quantity inference are not
performed. Servings are extracted only from a decimal or a single explicit
`serving(s)`/`portion(s)` count.

Type recognition accepts only exact `http(s)://schema.org/<Type>` IRIs, a short
type under the final resolved Schema.org vocabulary, or a compact type whose
prefix maps exactly to Schema.org. Contexts are never fetched; a later
conflicting `@vocab` overrides an earlier value and makes short names fail
closed. A path that merely ends with `/Recipe` is not recognized.

The parser result is deliberately not a C02 `Recipe` or `PrepCollectedCandidate`:
`candidate_ready`, `rights_assessed`, and `media_assessed` are false. In v2 the
preview places image references in top-level `PrepSourceMedia` records with
`observed_in_original=true` and `rights.decision=unverified`; `Recipe.media`
stays empty. Nothing downloads or stores these images. S07 must still persist the exact original/extraction bytes in C05, resolve source policy
and current terms, verify text/media rights, assign durable IDs and hashes, and
commit the C06 cursor only after durable candidate evidence. A parser result
does not authorize translation, publication, or media reuse.

`profiles/recipe_candidate_preview.py` is the next pure adapter boundary. It
accepts the parser result plus caller-supplied original, extraction, and terms
bytes/references; it checks byte/reference SHA binding and exact extraction JSON,
replays the exact supported parser over the original HTML, and requires that
result to match the extraction before returning a C02-shaped
`PrepCollectedCandidate` nested in
`candidate_unverified`. Original bytes are capped at 2,000,000 bytes, and both
serialized extraction and terms bytes at 8 MiB before hashing/JSON parsing. The
text-rights decision is always `unverified`; any source image references become
unverified candidate media refs, while rights evidence is empty and readiness/
C05 receipt/source-policy/cursor flags stay false. Local hash equality does not verify any asset-store receipt
or license, so callers must retain the wrapper gates and perform the full S07
durable checks before the candidate can enter the workflow.

The `test_jsonld_image_reference_is_bound_to_synthetic_c05_rights_evidence`
regression joins this preview output to the existing item-specific rights
reviewer and C05 byte-read interface using synthetic assets. The exact parser
URL, `observed_in_original` flag, current terms digest, evidence statement, and
archived proof/terms bytes are bound together; changed URL, digest, proof ref,
or observation fails closed. Separate negative cases preserve the original
asset refs while corrupting archived terms or proof bytes, proving that the C05
read-back digest check rejects the mismatched content. Even the successful `evidence_checked` result is
preparation-only: `publishable` stays false and `Recipe.media` remains empty.
This exercises the checker against an in-memory C05-compatible fixture, not
authenticated persistent C05 receipts or the full collector transaction.

Tests in `profiles/test_recipe_jsonld_parser.py` use synthetic HTML only. They
cover complete and incomplete JSON-LD, graph duplication/ambiguity, malformed
or oversized input, canonical URL mismatch, untrusted markup, conservative
amount/yield handling, bounded image string/ImageObject extraction, URL/control
rejection, and the unverified candidate media boundary. These checks do not establish a live source adapter,
source permissions, C05 persistence, or S07 delivery acceptance.

`profiles/recipe_cursor_planner.py` is a separate pure eligibility planner for
an already-collected page. It blocks stale/unknown claim observations, cursor
revision mismatch, changed terms, partial or unprocessed items, unresolved
outcomes, a mismatch between declared page item count and accounted outcomes,
and missing/mismatched receipt references. Stored items retain their
candidate identity; duplicates retain the existing recipe and dedup hash; skips
require an explicit C06 code and evidence-ref list (which may be empty under the
contract) and remain accounted source items. An eligible result is only
`planned_not_committed`: the supplied claim and receipt observations are not
authenticated here, `c05_receipts_authenticated`, `rights_verified`, and
`cursor_committed` remain false, and this module performs no C06 CAS or write.
Synthetic tests exercise the planner only; live C05/C06 and source acceptance
remain outstanding.
