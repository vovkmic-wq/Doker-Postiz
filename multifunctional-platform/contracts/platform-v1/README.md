# Platform contracts v1

This package defines the versioned cross-profile envelopes from section 8 of
the platform technical specification. It contains `ContentItem`,
`SourceObservation`, `Job`, `QualityEvidence`, `MediaAsset`,
`PublicationSnapshot`, `DeliveryReceipt`, and `RecoveryReceipt` using JSON Schema
Draft 2020-12. Canonical schema SHA-256 is pinned in `manifest.json`; changes to
the schema require an explicit contract version/digest update.

The recipe integration package remains the source for recipe-specific C01–C14,
I01–I12 payloads and their existing semantics. These envelopes wrap those
payloads; this package does not fork the recipe domain model or rewrite legacy
database entities. Decimal values are serialized as strings in domain payloads.
Timestamps in this envelope are UTC. References to raw model output or binary
assets use immutable hashes/URIs, not inline private data.

The schemas are contracts only. They do not establish rights, approve a
publication, prove delivery, activate an instance, or authorize a worker.
`unknown` remains an explicit delivery/job/recovery state and does not imply a
retry is safe.

Check the schema and its examples from the project environment:

```powershell
.venv/Scripts/python.exe -m pytest multifunctional-platform/contracts/platform-v1/test_contracts.py -q
.venv/Scripts/python.exe multifunctional-platform/contracts/platform-v1/check_contracts.py
```
