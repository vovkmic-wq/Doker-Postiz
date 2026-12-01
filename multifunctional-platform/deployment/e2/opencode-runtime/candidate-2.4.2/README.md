# Isolated OpenCode 2.4.2 candidate

This is a non-production candidate for the exact `max-postiz-agent` 0.15.28
base. The accepted OpenCode 2.0.17 image and every existing runtime pin remain
unchanged. The candidate is not runtime-accepted or production-eligible.

The baseline archive SHA-512 is bound to the verified npm SLSA subject. Its
Sigstore/GitHub provenance was checked offline with `gh attestation verify`
against `anomalyco/opencode/.github/workflows/release.yml`, source ref
`refs/heads/dev`, commit `55b3550c77dcfbd4e5d63dad932d7e0c3f3b714a`, and a
GitHub-hosted runner. The exact attestation bundle hash and artifact pins are in
`runtime.lock.json`. The binary has not been run on this Windows host.

Create the build context from the already approved 0.15.28 source snapshot and
the verified archive, then transfer it to an isolated Linux Docker host:

```powershell
python prepare_context.py `
  --source "$SOURCE_01528_ZIP" `
  --package "$BASELINE_TGZ" `
  --output "$CANDIDATE_CONTEXT"
```

```powershell
powershell -File ./build_candidate.ps1 `
  -ContextPath "$CANDIDATE_CONTEXT"
```

The helper verifies E1 image ID `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`,
creates or verifies the locked local tag `max-postiz-e1-01528:locked`, builds
with no network, verifies the locked Dockerfile and `.dockerignore` hashes, and
confirms the candidate's root filesystem starts with the verified E1 layer
sequence. A conflicting locked tag or existing candidate tag fails closed.
BuildKit resolves the named local tag; the bare image ID is not used as a
Dockerfile `FROM` reference.

The context builder checks that `package/package.json` names the locked Linux
x64 package at version 2.4.2 and that npm's `sha512-...` integrity value encodes
the same SHA-512 pinned for the archive. The build helper also rejects a lock
that does not explicitly say `candidate_only=true` and
`runtime_accepted=false`. The image build checks the 0.15.28 module and
distribution, the archive SHA-512, the extracted binary SHA-256, and the
binary's reported 2.4.2 version. Do not move this tag into the normal Compose
overlay. Runtime A/B acceptance still needs
authenticated `/api/info`, the exact 0.15.28 native adapter, synthetic
generation against a closed fake provider, a forced `webfetch` denial before a
loopback sentinel receives any request, no egress or redirects,
per-profile token isolation, and lost-response `unknown` handling. Recipe
compatibility and the model-backed NEWS RU pass are separate gates after the
active D12 window; neither can be inferred from building this image.

Run the `denied_tool` scenario to have the fake provider return a `webfetch`
tool call to a loopback sentinel. The candidate must return a permission-denied
tool result to the provider, complete the synthetic generation, and leave the
sentinel request count at zero; the sentinel counts every syntactically valid
HTTP request regardless of method. The receipt binds the provider's exact input,
model, tool-call id/name/URL and matching denial result. The probe admits the
exact pinned `webfetch` schema: required string `url` without URL constraints,
optional `format` enum `text`/`markdown`/`html` with the `markdown` default,
and optional numeric `timeout` with `exclusiveMinimum: 0` and `maximum: 120`.
It accepts only the tool-item keys `type`/`function` and function keys
`name`/`description`/`parameters`; it rejects `strict` and other extra fields.
It also rejects `additionalProperties` and other constraint keywords;
descriptive titles/descriptions are allowed. Negative cases cover extra tool
and function fields, URL constraints, altered format/default, timeout
bounds/constraints, boolean bounds and explicit `additionalProperties`. This exercises the
deny-all permission policy through the native adapter; it does not exercise redirect handling. Redirect
behavior, profile-token isolation, Docker cleanup interruption, NEWS RU without
MADLAD, and recipe compatibility remain separate VM113 runtime gates.

The PowerShell build helper has a fake-Docker regression that checks its
networkless build arguments, existing-tag refusal, nonzero build propagation
and image-layer-prefix validation without contacting a Docker daemon.


## Build receipt and synthetic smoke

Choose a new receipt path inside ignored local evidence storage and create its parent first. The builder refuses an existing destination:

```powershell
powershell -File ./build_candidate.ps1 `
  -ContextPath "$CANDIDATE_CONTEXT" `
  -ReceiptPath "$BUILD_RECEIPT"
```

Save `receipt_sha256` from the builder's JSON output separately, then transfer both that value and the receipt with the candidate image to the isolated VM113 workspace. `run_candidate_smoke.sh` requires the independently supplied digest and checks it against the receipt before checking the binding to the exact candidate tag/image, locked runtime inputs, base image, and verified layer prefix. Its output manifest records the receipt digest. The receipt is an unsigned local build record; retaining the separately reported digest makes the handoff auditable but does not provide a cryptographic builder identity. A unique label/name reconciliation handles interrupted `docker run`; unresolved ownership produces a failure receipt and nonzero exit. The lost-response scenario requires connected, bounded 0.15.28 journal evidence. These are candidate smoke checks only and do not change the accepted 2.0.17 pin.
