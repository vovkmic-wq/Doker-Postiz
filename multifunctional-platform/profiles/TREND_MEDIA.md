# E7. Trend scoring groundwork

`trend_scoring.py` implements the deterministic observation-to-score step only.
It does not query trend platforms, collect images, generate media, or publish.
The score is evidence for editorial selection; it is not itself a claim that a
topic is popular.

## Required observation

An observation binds one topic ID and label to a source, publisher group, region,
language, explicit start/end window, and observation time. It records the raw
current/previous count, the source-specific normalization maximum, and a
relevance value in `[0,1]`. Rights status must be `verified`, with hashes for
rights evidence, source terms, raw observation content, and publisher-group
independence evidence. The module checks field shape/hash format; it does not
independently verify rights, license terms, or publisher-group relationships.

## `trend-score-v1`

Policy supplies the exact topic/region/language/window/TTL, minimum independent
publisher groups and regions, and four Decimal weights summing to one. Formula:

- level = `min(current_count / source_max_count, 1)`;
- growth = `(current - previous) / previous`, clamped to `[-1,1]` and mapped to
  `[0,1]`; previous count zero means growth is missing;
- freshness = `max(0, 1 - age_seconds / ttl_seconds)`;
- relevance is the source observation's verified `[0,1]` signal.

Repeated rows from a source use the newest observation. Independent source
confirmation counts publisher groups, not URLs. Signals missing from all inputs
are omitted from the weighted score and lower signal coverage; they are never
silently filled with zero. Confidence is the product of signal coverage,
independent-source coverage, global region coverage when requested, and mean
freshness. Stale latest observations are excluded from score aggregation and
listed with source/content evidence. Result retains exact policy weights,
aggregate signal values, selected observation IDs and provenance. Conflicts in
topic labels or time windows fail closed. Decimal results are canonical strings,
so the exact result can be serialized to JSON without float conversion.

## Acceptance boundary

`test_trend_scoring.py` uses synthetic fixtures and checks deterministic replay,
regional scope, source independence, missing signals, stale data, rights gates,
and invalid windows/weights. There are no approved live trend providers, no DB
event store, no popularity threshold/selection policy, no licensed image
collector, and no generation backend or media QA. Never label synthetic scores
as current popularity.
