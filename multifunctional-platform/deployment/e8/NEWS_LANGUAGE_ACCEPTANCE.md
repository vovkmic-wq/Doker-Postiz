# NEWS Russian language model acceptance

`check_news_russian_language.py` is a post-soak diagnostic for a synthetic NEWS
instance. It uses the `NewsModelEditor` already included in the exact 0.15.28
prepare image and calls Qwen35 and Ministral through the profile's native OpenCode
sidecar. It does not connect to PostgreSQL, read sources, create drafts, or access
Postiz/destination clients. It requires `translation_mode=none` and reports
`translate_calls=0` and `send_calls=0`.

Run only after the active D12 observation window is closed, on a fresh isolated
synthetic VM113 NEWS instance using the rebuilt pinned image. Verify its image ID,
profile settings, gateway policy/token and that the worker is not simultaneously
processing source intake. The helper appends native generation receipts to the
instance's OpenCode request volume; preserve those files with the private
acceptance evidence. Do not run it against a production profile or during a soak.

From inside the synthetic prepare container:

```sh
docker exec -e EDITORIAL_NEWS_TRANSLATION_MODE=none "$NEWS_WORKER_ID" \
  /opt/venv/bin/python /opt/news-prepare/check_news_russian_language.py
```

The report contains only synthetic case IDs, expected/returned labels, bounded
confidence, model aliases and receipt hashes/relative journal paths. It tests one
Russian, one English, one Ukrainian and one mixed-language case; both models must
agree with the expected label and return confidence >= 0.95. This is a small
acceptance sample, not a calibrated accuracy benchmark. A successful run does not
replace the full worker test: approved RU source → durable claim → draft →
independent editorial review, `translate` call count zero, and two synthetic
destination read-backs remain separate checks. A mismatch is a failure to
reconcile, not permission to lower the threshold or retry the same case.

## Full worker rehearsal for Russian NEWS (post-soak only)

The model runner accepts an explicit `news-russian` variant and omits both MADLAD
service/router Compose files. On a fresh isolated bundle, invoke
`run_news_model_fixture.sh setup BUNDLE MODELS news news-russian`, then invoke the
same command with `run` instead of `setup`. Run this only after the active D12 window
has closed. The seed creates the RU-only/no-translation NEWS profile and collects
synthetic Russian RSS using the pinned 0.15.28 collector. The run calls the durable
`news_prepare_runner` for the permit's exact observation ID, requires two independent
language decisions and uses a task recorder that blocks `translate` before any model
client call. Success requires a completed worker claim, a ready draft and independent
`soak_verify_news` replay. Synthetic MAX/Telegram dispatch/read-back are a separate
step. This local harness has not yet been run; setup or unit tests are not acceptance.

The `news-russian` model-runner creates a separate synthetic neighbor-profile token
and requires it to receive HTTP 401 from the NEWS gateway; the NEWS token must list
only its two allowed model aliases. The probe reports only observed HTTP outcomes.
The gateway unit test separately checks that rejected credentials and aliases create
no upstream calls. The runner continues after independent draft
replay by calling `soak_dispatch.py` with the exact draft revision/content hash. It
succeeds only when both synthetic inboxes report `synthetic_readback=true` and one attempt.
A failed/unknown fixture dispatch remains in the isolated database for reconciliation;
do not reset or rerun that same draft.

The same synthetic RSS fixture now includes English, mixed-language and too-short
items. Its database seed checks each exact persisted gate reason. The full runner
checks `no_candidate` from the ordinary worker, no corresponding Hub material, and no
additional model calls for those rejected items before it accepts the Russian draft.
It also inserts a distinct-GUID, same-canonical-URL Russian mirror from feed-01,
with an older publication time than primary feed-00. The registry's source order is
serial (`poll_concurrency=1`), so the seed verifies one `new_event` plus one linked
`duplicate`. After preparing the primary, the runner tries the mirror and primary
again and requires `no_candidate`; the mirror claim stays absent, the primary claim is
unchanged, primary-linked material/story/draft/revision counts stay fixed, and there
are no added generation runs or model calls. Unique ingestion accounting records the
duplicate separately and accepts only one row from each of `feed-00` and `feed-01`
for the exact mirror URL, with feed-00 at the current hour and feed-01 exactly 60
seconds earlier; a missing/mistimed mirror or any other repeated URL fails the target.
This coverage is local until the post-soak model run completes.
