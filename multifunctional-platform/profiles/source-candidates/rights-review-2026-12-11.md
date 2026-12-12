# NEWS RU source-use review — 11 December 2026

This is a limited review of publicly posted terms for candidate sources. It is
not legal advice, does not create a license, and does not activate or admit any
source. RSS availability and a required attribution link do not by themselves
prove permission for a NEWS RU social-channel summary.

## Reviewed terms

| Source | Public terms reviewed | Result for NEWS RU `summary` |
| --- | --- | --- |
| 47news | <https://47news.ru/pages/14/> | Not confirmed. The terms describe text use for personal purposes, require a source link for electronic use, and prohibit processing except non-distorting shortening. They do not clearly grant an automated public-channel summary. Do not prepare or publish a summary from this source until a separate grant or source-specific approval is recorded. |
| Moika78 | <https://moika78.ru/rules/> | Not confirmed for `summary`. The page expressly permits citation of authored materials with source attribution and a hyperlink to the text. Treat only a precisely bounded `quote` as a candidate for further review; no source activation or quoting code change is made here. |
| MR7 | <https://mr-7.ru/regulation> | The published terms allow internet reproduction with a hyperlink and permit shortening without changing meaning. They do not clearly authorize a paraphrased or AI-generated summary; such a summary remains unconfirmed. A bounded excerpt/shortening is a candidate for format review. |
| ABN24 | <https://abnews.ru/page/terms> | The terms say use of materials is allowed with source attribution and require a hyperlink on websites. The exact scope for paraphrase, AI-generated summaries, third-party wire content, and downstream social posts is not specified; treat `summary` as a candidate pending exact-format confirmation and article-level rights checks. |
| Piter.TV | <https://piter.tv/pages/user_agreement/> | Not confirmed. The agreement generally requires written consent, narrows the no-consent exception to specified contexts, and prohibits processing of original text. Do not use for a public-channel summary without separate permission. |
| Online47 | <https://online47.ru/pages/rules2023> | Unknown. The page retrieved in this review covers recommendation technologies and refers to separate resource terms; it does not establish text-use permission. |
| Official SPb / Leningrad Region feeds | <https://www.gov.spb.ru/press/perechen-rss-lent-novostej/> and <https://lenobl.ru/> | Unknown from this review. A feed listing or footer requiring attribution is not a grant for automated collection and external summaries. Review the exact feed and current terms before admission. |

## Operational consequence

The 11 December VM113 read-only report documents 11 source cursors and one
accepted 47news observation. That proves a prior RSS-to-PostgreSQL path for the
then-installed image; it does not prove that `summary` is an allowed use. Keep
the observation and its audit history intact. Before any further preparation or
publication from 47news, reconcile the source's terms against the exact intended
use or obtain and record a separate permission. Do not count the 11 cursors as
11 rights-verified sources.

No live source registry, profile, database, network route, or publisher was
changed by this review. The 565-row catalog remains disabled and unverified.

## Supplemental candidate check — 178.ru, 11 December 2026, 20:15 MSK

The publisher's current [materials policy](https://178.ru/credits/) was read
from the workstation. Its rule for informational news/fact messages permits
use up to 30% of the original text, allows shortening/processing only without
distorting meaning, and requires the source name and a link to the original in
the body of the online publication. It excludes photos, video, and authorial
reports without permission; content attributed to another rights holder must
be evaluated under that holder's terms. The captured response was HTTP 200,
473,443 bytes, SHA-256
`f99fa65384be5b4693de61711878ab39503ad3e228fc3b6bbac73a33211a6b32`.

The site's linked RSS endpoint
`https://178.ru/rss-feeds/rss.xml` returned HTTP 200 and XML (113,127 bytes,
SHA-256 `428ea648a10f39ef7d8f08302312d27aab091d932090eb621e193f8538c965ad`).
It contained 100 items; 19 titles/descriptions contained a Petersburg or
Leningrad Oblast geographic term. The newest sample item was dated
2026-12-11 20:00 MSK. This was a workstation fetch, not VM113 access evidence.

Disposition: **conditional candidate for a short factual text summary only**,
limited to 178.ru-owned informational items, no more than 30% of the source
text, with a nondistorting edit and a source link in the post body. Exclude
third-party-attributed stories, photographs, video, authorial reports, and any
item whose rights or geographic relevance are unclear. Feed access and these
terms do not establish that the feed is reachable from VM113 or admit it to a
runtime profile. The source remains disabled pending exact article checks and
the normal source/storage admission gates; it counts as one conditional
candidate, not as one of ten production-approved sources.

## Supplemental candidate checks — 11 December 2026, 20:22 MSK

The 565-source catalog includes the RSS feed
`https://www.dp.ru/news.rss`. A current workstation fetch returned HTTP 200,
100 XML items, and a newest item timestamp of 2026-12-11 20:07:19 MSK. The
captured feed body was 540,825 bytes (SHA-256
`d956c941cf94e89c7f7e1ed54147b0b066672f3116638695e0f0407126524fe1`). The
captured rules page `https://www.dp.ru/rules` returned HTTP 200, 530,084 bytes
(SHA-256 `d127c48f1296374611efa78381cbd2366b4156aff855c91b4bbf77e762d147ef`).
Those rules permit citation up to 30% of a source item, require an active,
indexable hyperlink to the source article formatted with the article headline,
prohibit distortion, and require written permission for photos/infographics.
The publisher describes no more than five items per day as a reasonable volume,
not as a strict technical cap. The rules do not explicitly resolve automated
editorial summaries to the public MAX/Telegram channels.
Disposition: **conditional, disabled candidate**; do not use until the exact
summary format and channel publication are confirmed.

Fontanka's current use rules were also reviewed at
`https://www.fontanka.ru/ispolzovanie-materialov/`. They require a direct link
in the first paragraph or immediately below the use, permit only nondistorting
shortening, and reserve photos/video/graphics for separate conditions. The
catalog entry does not contain a Fontanka RSS URL. No feed was inferred or
activated. This is not a qualifying RSS source for the ten-source target.

The independent review of Piter.TV, 47news, Moika78, official government
feeds, 178.ru, dp.ru, and Fontanka found **zero sources with an unambiguous
published grant for automated short factual summaries in the public channels**.
The conditional candidates remain disabled. No permission request was sent;
current feed probes were made from the workstation, not VM113.

## Bounded SafeHTTP feed probe — 11 December 2026, 20:28 MSK

Ten catalog/previously supplied RSS URLs were fetched sequentially from the
workstation using the project's 0.15.28 `SafeHTTP` (TLS verification enabled,
DNS-pinned destination, per-redirect validation, 5 MiB response cap, no proxy
environment). The freshness cutoff is the NEWS profile's 7,200-second
`max_publish_age_seconds`, measured at 20:28:39 MSK. The output is a
transport/XML/freshness screen, not source-rights approval, a VM113 probe or a
production registration.

| Source | Result | Current sample |
| --- | --- | --- |
| 47news | HTTP 200, valid RSS, 50 items | latest 20:10 MSK; 13 title/body geographic-token hits |
| dp.ru | `SOURCE_TRANSPORT_ERROR` in SafeHTTP | A separate direct workstation fetch returned HTTP 200 earlier; exact transport cause is unclassified |
| Moika78 | HTTP 403 | Not available through this collector probe |
| Piter.TV | HTTP 200, valid RSS, 74 items | latest 20:04 MSK; 22 title/body geographic-token hits |
| Online47 | HTTP 200, valid RSS, 30 items | latest 20:19 MSK; 5 title/body geographic-token hits |
| TV Санкт-Петербург | HTTP 200, valid RSS, 100 items | latest 20:02 MSK; 55 title/body geographic-token hits |
| ivbg.ru | HTTP 200, malformed XML (`unbound prefix`, line 30) | rejected by XML parsing |
| Lenizdat | HTTP 200, valid RSS, 50 items | latest 18:02 MSK; age 2:26:39, outside the 2-hour freshness window |
| Peterburg2 | HTTP 200, valid RSS, 300 items | newest 2026-09-03; outside the 2-hour freshness window |
| 178.ru | HTTP 200, valid RSS, 100 items | latest 20:15 MSK; age 00:13:39; 35 title/body geographic-token hits |

Seven feeds were well-formed RSS and five were within the 7,200-second
freshness window. These five are **technical candidates only**. All remain
disabled because this review found no unambiguous public-channel summary grant
for them. Geographic-token hits are only a rough screen and do not replace the
editorial/geographic gate. Full response sizes and SHA-256 values are retained
in the ignored local report
`data/check-runs/news-rss-source-probe-20261211T202839+0300.json`.

## Follow-up bounded SafeHTTP screen — 11 December 2026, 21:55 MSK

Repeated the same ten feed GETs after the paused NEWS RU template freshness
window was widened to 21,600 seconds. The 0.15.28 SafeHTTP transport retained
TLS verification, DNS pinning, redirect validation, `trust_env=False`, and the
5 MiB response cap. This is a workstation-only read; it did not change profile
sources, the VM113 registry, storage admission, or runtime.

Eight endpoints returned HTTP 200 and dated RSS items without feedparser's
`bozo` warning. ivbg.ru returned HTTP 200 with entries but `bozo=true`, so it
is not counted as a clean feed. Moika78 returned 403. Peterburg2 contained
future-dated items and had zero items within the freshness window. Among the
eight clean feeds, six had at least one item meeting the current title/body
Russian-language, geographic-token, and six-hour checks: 47news (2), dp.ru
(11), Piter.TV (4), Online47 (2), TV Санкт-Петербург (14), and 178.ru (1).
These are candidate item counts, not unique events; no cross-feed
deduplication was performed. Lenizdat had no item meeting all three checks.
The malformed-warning ivbg.ru response had six parser-recovered matches; they
are excluded from the six-clean-feed count.

The detailed response is in the ignored report
`data/check-runs/news-rss-source-probe-20261211T2154+0300-v2.json`, SHA-256
`19eb2965b5a0d2708b4be8474ef659d29fcd030c0e563210d1484ecf88c70dcc`. These
checks do not establish VM113 reachability, current source rights, production
admission, durable DB persistence, or publication permission. All candidates
remain disabled; the prior terms review found no unambiguous grant for the
intended automated public-channel summary use.

## Official city-feed screen — 11 December 2026, 22:02 MSK

A bounded SafeHTTP screen checked ten catalogued official city RSS endpoints:
the city/governor/agency feeds and seven committee feeds on `gov.spb.ru`. All
10 returned HTTP 200, stayed on the expected host, parsed as RSS with
`feedparser.bozo=false`, and contained 30 dated entries each (300 total).
The 21,600-second window had four fresh entries; two feeds had at least one
entry passing the current Russian text and geographic-token checks: the city
government feed (1) and governor feed (1). The agency feed had one fresh item
but none passing the combined language/geography test. Other seven feeds had
no fresh items at the observed time.

This is an aggregate workstation screen at 22:02:42 MSK, not source admission.
The report stores response hashes and aggregate counts, not item-level evidence;
RU/geographic intersections are not independently replayable from that report.
No cross-feed deduplication or VM113 access/DB read-back was checked. All ten
feeds belong to the same official site/domain, so they do not represent ten
independent publishers. The official feed directory and current rights review
do not establish permission for automated public-channel summaries; all feeds
remain disabled.

Receipt: ignored `data/check-runs/news-ru-official-rss-screen-20261211-v2.json`,
SHA-256 `9acc423eb7c219f4136355c617e2b616722ff4c1e630cde3de9d71c6d943e7c5`.

## Official city-feed item screen at 12 hours — 11 December 2026, 22:32 MSK

After widening the paused NEWS RU template to 43,200 seconds, the same ten
official `gov.spb.ru` feeds were screened again with SafeHTTP and the installed
0.15.28 collector. All ten returned HTTP 200 on the expected host and parsed
without an RSS parser warning. The item-level screen found 8 fresh entries
passing its Russian-text and geographic-token heuristics, representing 7
distinct canonical URLs and 7 exact title/text hash pairs. The city agency
and transport feeds repeated one identical item (same canonical URL, title
hash and text hash); it is one candidate, not two. The candidate screen does
not establish editorial relevance or source-use permission.

Receipt: ignored
`data/check-runs/news-ru-official-rss-screen-20261211-12h-items.json`,
SHA-256
`625e2194fcb2bce362d39ad92effdcdfc01212edca7c37d1c871e85898eed9f7`.
The agency feed response was independently replayed at 22:18:36 and 22:32:41
MSK with matching response SHA-256
`9847e1d506d7430e9c195bc35be88a222a3f908eea856b67e2583b2e4b30fc17`.
Two records crossed the rolling 12-hour cutoff: one passed RU+geography and
one failed the Russian-text screen, explaining the earlier 12/4 and later
10/3 aggregate counts exactly. Replay receipt:
`data/check-runs/news-ru-agency-cutoff-replay-20261211.json`, SHA-256
`dd960cb8802adb9c40793c38eea6beeb90a8f94676c8f0e8b92e41ceaebef39`.

This remains a workstation-only candidate screen. All ten endpoints are on
one official domain, all remain disabled, and the source-rights review found no
unambiguous published grant for automated public-channel summaries. No VM113
poll, database read-back, storage admission, or publication was performed.

## Full local verification — 11 December 2026, 23:23 MSK

The canonical `scripts/check.py` run completed with every stage passed on
Python 3.12 and package 0.15.28. The installed-wheel checks passed 4/4; pytest
reported 8,526 passed, 230 skipped, 0 failed, and one Starlette deprecation
warning for its test client's `httpx` integration. Skips include Linux-only
filesystem/process checks, unavailable Windows symlink privileges, and
PostgreSQL QA skipped because `TEST_DATABASE_URL` was not configured. This run
did not request PostgreSQL mode or check live delivery.

Report: ignored `data/check-runs/20261211T191102Z-341a9446/report.json`,
SHA-256
`ee90595279020aaad1d0eed20acb360f765d1e3d767fcf7e75958378f0af1dec`.
