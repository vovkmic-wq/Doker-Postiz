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
