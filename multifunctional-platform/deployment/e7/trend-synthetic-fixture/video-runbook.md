# Private video job preparation: synthetic glass gardens

This runbook prepares one separate video job from the existing synthetic trend
selection. It does not reuse the image job, PNG, prior Wan output, or prior
approval/evidence as a video result.

## Frozen inputs

- Agent and runtime: exact `max-postiz-agent==0.15.28`.
- Instance: `trend-synthetic-716c658aa79c`.
- Selection: `selection-54347ed84e43cec57b1bec7c5c6681050c7f5ed1`.
- Original text SHA-256: `b80e460b182da465ba488989baaa27b787dd5085d77ea1507ec2b686c86682e2`.
- Video-only supplemental terms: `video-generation-terms.md`; compute and bind
  SHA-256 `ec379247e3c730c19e42d5d50919f3af672c6ac176321067f9b91f09ec0e871a`.
  Bind this exact hash in the new job and profile revision. Do not replace the
  existing image terms or historical selection receipt.
- Wan fixture: `../wan-video-fixture/pin.json`, `workflow.json`, and
  `sources.lock.json`. Pinned model SHA-256 is
  `25fb3d10234aadd5143e3d23110953b20c94dd4a4dcd402c66236e30a71abdd3`; pinned
  graph SHA-256 is
  `83045a035d8aa2cc95dc5bc02afc372b0ee0b641f83cf32fa12688c8bab77076`.
- Model artifact license evidence is Apache-2.0, upstream license SHA-256
  `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4`, and
  repack card SHA-256 `5cbd5cc378f1842184fffe43e81fdeb68b8541e0ad9e31d27beb677e15e8b634`.

## Job and execution boundary

Use a new request ID derived from the selection and a fresh immutable snapshot
with `media_kind=video`, the exact selection/score/source hashes, the video
terms hash, model/workflow/backend hashes, prompt, seed, duration, deadline and
zero-RUB budget. Keep `rights_status=unknown`, `qa_status=pending`,
`publishable=false`. The only profile mutation permitted is a new paused/manual
revision enabling this private video test and recording the exact supplemental
terms hash. Sources remain disabled; publication targets and bindings remain
empty. Read back the revision through the restricted runtime role.

The selection journal keeps three synthetic publisher signals for one licensed
original. Video preparation requires exactly one disabled source in the
destination control profile. Its URL, publisher identity, publisher evidence,
original digest and terms evidence must match the frozen selection. Existing
three-source profiles and selection receipts are retained for readback. The
preparer refuses to alter their source inventory. The single-source check
grants no authority for a new selection or public use.
The restricted readback role checks eligibility before journal initialization
or role grants. The preparation command rechecks the same profile revision
after initialization and uses it as the expected revision for the profile
write. If the revision changed, reconcile the current state before any work.

The Wan job is heavy and must not be submitted until the owner allocates a VM113
resource window. At that time, verify memory headroom, model artifact hashes,
workflow hash, backend binding, no-send state, and absence of an existing job
with the request ID. Make one durable submit. A submit timeout or lost
acknowledgement stays unknown and is reconciled read-only; it is never resubmitted.
After completion, unload/stop Comfy before starting C05 and video QA. Verify the
exact MP4 byte hash and C05 readback, decode every frame, record an independent
visual review, and preserve the original selection and `review_only` status.

## Acceptance meaning

A passing result proves only that one explicitly permitted private synthetic
test ran with the pinned inputs, yielded intact bytes, and passed the recorded
technical and visual review. It does not establish external rights to the
generated output, publishability, or permission to publish to MAX, Telegram, or
another destination.

Current status: terms and cold runbook prepared; no video job has been submitted
from this selection, no new video bytes exist, and no new visual QA has run.
