# NEWS Russian language model acceptance

This post-soak model diagnostic is separate from the pre-ingestion source gate.
Every enabled RSS/HTML/JSON source must have a reviewed
`article_url_policy: {"origin":"https://host.example","path_prefixes":["/spb/news"]}`.
Disabled candidates may omit it; active legacy sources without a policy require a
reviewed migration and may be rejected at configuration load before collection.
The collector also fails closed for a missing policy
(`SOURCE_ARTICLE_URL_POLICY_REQUIRED`); article URLs outside its normalized HTTPS origin/path scope use
`SOURCE_ARTICLE_URL_OUTSIDE_POLICY`.
The validated canonical article URL is retained in the collected item/material.

Before a NEWS RU item can reach deduplication, material or preparation-job writes,
the collector retains parser language and source `language_hint` separately from
actual-title/body evidence and classifies title/body separately. A title needs at
least six letters, one Russian marker and 80% Cyrillic; the body needs at least 30
letters, one Russian marker and 80% Cyrillic. The one-marker body threshold is scoped
to the explicit `news_ru` marker profile; other shared-helper callers retain the
original RU/BG marker vocabularies and the default two markers.
Known Bulgarian marker vocabulary quarantines a body even when one Russian word is
inserted. Ambiguous words shared by Russian and Bulgarian are not treated as Bulgarian
markers. The compact classifier is still heuristic, not a general-purpose language
model. A body with one Russian marker, at least 80% Cyrillic, and no recognized
non-Russian marker is accepted by this heuristic; absence of a known foreign marker
does not prove that the language is Russian. Unlisted Cyrillic languages can therefore
pass, and this gate grants no preparation or publication authority.
An uncertain/short title is audited as
`source_language_quarantined` / `SOURCE_LANGUAGE_UNCERTAIN`; explicit non-Russian
or mixed title/body, including non-Russian Cyrillic script, is audited as
`source_language_quarantined` / `SOURCE_LANGUAGE_NOT_RU`. Accepted intake evidence
is retained as `source_language_verified`. These records are distinct from the
model receipts exercised by the diagnostic below.
Audit entity IDs use a SHA-256 fingerprint rather than the raw external ID, and
parser-language evidence is normalized to a bounded base tag. Intake and preview
share the same classifier/script evidence helper. Missing, invalid, `auto` and `und`
tags mean parser language is unknown, not that the item is non-Russian. In that case
confident independent title/body text evidence may pass. An explicit tag that
conflicts with the material remains uncertain and is rejected; ambiguous text stays
quarantined.

If the same persisted item is evaluated by preview, an uncertain/short title returns
`NEWS_RU_TITLE_LANGUAGE_UNCERTAIN` and an explicitly non-Russian title returns
`NEWS_RU_TITLE_NOT_RUSSIAN`. The durable intake reasons remain unchanged.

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

## Расширение русского словаря для новости 47news

Локальный regression `test_preview_accepts_exact_47news_296955_with_lenoblast_topic_and_place`
проверяет полный preview-путь для сохранённых заголовка и текста 47news:
русский языковой gate, точный RSS/article URL, разрешённый summary и совпадение
темы и Ленинградской области. Для распознавания добавлены русские словоформы
из этого материала; доля кириллицы и отдельные проверки языка не ослаблены.
Дополнительный тест подтверждает отказ для болгарского текста, содержащего
общие слова «комитет» и «металлолом».

Это синтетическая проверка preview, а не переобработка сохранённого production
observation и не переключение работающего poller. Кандидат и его хеши ещё должны
пройти штатное закрепление образа перед применением; точные gate, права источника,
свежесть и storage admission остаются обязательными.
