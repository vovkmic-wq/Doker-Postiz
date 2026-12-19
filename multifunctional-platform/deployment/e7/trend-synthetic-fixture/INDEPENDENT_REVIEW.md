# Pending independent media review handoff

This file is a procedure, not a review receipt. It contains no approval,
signature, or readiness assertion. The synthetic trend source only supports
private isolated tests; it does not provide external-use rights for generated
assets.

After a future authorized generation run, create a reviewer packet from the
actual immutable records. The packet must bind all of the following by exact
hash or identifier:

1. The selected trend snapshot and selection receipt, including this fixture's
   original and terms hashes.
2. The durable generation job ID, pinned model/workflow identity, and all
   request/input hashes.
3. The exact generated image/video bytes and SHA-256, plus the full C05/S06
   evidence and independent byte-QA result.
4. The applicable model license evidence and fixture terms. Do not infer
   permission to distribute the generated output from either one.

An independent reviewer must inspect the actual bytes, confirm that they
match only the fictional “glass gardens” topic and contain no unexpected
content, and record a decision against the exact packet hashes. A reviewer
signature must be produced by a separately provisioned authority whose scope
matches the instance, source, use, and terms. Use the existing strict
`deployment/e8/soak_verify_trend_media.py` verifier; do not synthesize or
pre-fill its signature, key, result, or readiness fields. Until that later
review occurs, quality remains pending and rights for external use remain
unknown. No API target or send is enabled by this fixture.
