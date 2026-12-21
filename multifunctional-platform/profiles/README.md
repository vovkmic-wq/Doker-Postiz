# E3 profile templates

Русскоязычная справка по маршрутам и контракту доступна в [API профилей](API.md).

## Отдельный импорт новостей из мессенджеров

Для передачи Telegram и MAX в редакцию предусмотрен отдельный одноразовый
процесс `news_ingest_runner`. Соберите `Dockerfile.news-inbox` из корня проекта
с аргументами `POLL_IMAGE` (образ опроса 0.15.28 той же ревизии) и
`READER_IMAGE` (news-ingest reader581). В образ попадают только четыре модуля
формирования событий читателя с проверкой SHA-256. Сессии мессенджеров не нужны.

Планировщик запускает процесс отдельно от RSS. До подключения нужны
активированные `inbox_reader` с точными ID каналов и политиками ссылок,
соответствующая конфигурация Go с подтверждёнными разрешениями `facts-v1`,
файл `NEWS_INGEST_READ_DSN_FILE` для роли только с SELECT на sources,
messages, message_revisions и fetch_runs схемы news_ingest. Используйте
ограниченные доступы опроса к control, NEWS, C05 и сервису допуска, включая
`EDITORIAL_RAW_ASSET_ROOT` на проверенном томе и штатный снимок хранилища.
Не подключайте сети, токены и профили отправителей.

За проход импортируются до 25 новых версий каждого канала. Последний опрос
перечитывается включительно. UUIDv8 для допуска и события получается из
первых 16 байт SHA-256 наблюдения с установленными битами версии и варианта.
Полный хеш страницы и исходника проверяется отдельно. При незавершённой
попытке сначала сверяются оба журнала. `eligible` отражает решение на входе,
готовность черновика проверяется в prepare_claims. Для отключения остановите
только расписание импортёра и дождитесь завершения активной операции.
Сохраните журналы и курсоры.

Для возврата к сохранённой конфигурации остановите новые опросы профиля и дождитесь
завершения текущих операций. Передайте прежнюю конфигурацию с новым UUID команды
и текущей `expected_revision`. Реестр сверяет каноническое содержимое и хеш,
сохраняет автора исходной ревизии и добавляет команду возврата в историю.
При `PROFILE_REVISION_CONTENT_MISMATCH` переключение отменяется. Перед возобновлением
опросов сверьте темы Hub и реестра, закреплённые версии и исходное состояние пауз.

## Shared 0.15.28 application image

`Dockerfile.platform` packages the existing role modules into one non-root
application image and dispatches only an explicit role allowlist through
`platform_entry.py`: profile API, news polling, finance import, recipe
normalization, media QA, MAX bridge/browser, artifact store, and state store.
The shared dispatcher also includes the one-shot profile-control schema
initializer and per-instance login provisioner. Every role checks both module
and installed distribution metadata before dispatch and refuses anything other
than 0.15.28.
The same image digest can therefore be run with different commands per role.
The build asserts both the imported `max-postiz-agent` module and distribution
metadata are exactly `0.15.28`; its Dockerfile-specific ignore file excludes
the checkout, tests, data, and private runtime artifacts. The one-shot Compose
check has no network, ports, volumes, or secrets:

```powershell
docker compose -f multifunctional-platform/profiles/compose.platform-image.yaml config --quiet
docker compose -f multifunctional-platform/profiles/compose.platform-image.yaml build
docker compose -f multifunctional-platform/profiles/compose.platform-image.yaml run --rm editorial-platform-image-check
```

Set `EDITORIAL_BASE` to a local image reference that resolves to the verified
0.15.28 E1 image, for example `max-postiz-editorial-e1:0.15.28`. Do not pass a
bare `sha256:…` image ID as a `FROM` reference: BuildKit can interpret it as a
registry image name. The
`version-check` command verifies module and distribution versions in the built
image. This adds the common image and role dispatcher. On 28 November 2026 the
shared image was built on isolated VM113 from a curated context whose 200 source
files matched their local SHA-256 values. The verified base was
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`; the
result was `sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`.
`docker build --pull=false --network=none`, Compose config rendering, and the
one-shot Compose `version-check` all passed. The image imported all 15 allowlisted
role modules, passed synthetic healthchecks for news polling and media image/video
workers, and passed the recipe-normalizer dispatcher healthcheck against a
loopback-only synthetic readiness endpoint. The worker ran as UID/GID 10001 with
read-only root, dropped capabilities, no-new-privileges, and no network.

This accepts the shared image build and isolated launcher smoke only. It does not
accept role-specific API/DB workflows, four running profile stacks,
cross-instance PostgreSQL tests, backup/recovery, or publication transport.
This status is separate from the E3 Postiz 2.25.1 UI image: its synthetic
four-profile browser/RLS read-back is recorded in the
[VM113 E3 acceptance report](../deployment/e3/VM113_ACCEPTANCE.md).

#### VM113 API role on the shared image

On 28 November 2026 the shared image ran all four existing E3 `profile-api`
roles on VM113: news, recipes, finance and trend-media. Each container uses
image `sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`,
passed a healthcheck requiring API version 0.15.28, and returned authenticated
HTTP 200 with its own paused profile and revision. The per-instance control and
editorial PostgreSQL databases and Postiz UI services were not recreated by
the API-only Compose commands.

A separate disposable API fixture with two PostgreSQL 16.15 databases tested
create/readback for `news-template` and rejected an active state with HTTP 422
without changing revision. A subsequent read-only check confirmed the paused
record. Its receipt is kept only in ignored
`data/check-runs/e3-common-api-vertical-vm113-20261128-8647d1b.json`.
The four-container readback and browser-probe outcome are recorded in ignored
`data/check-runs/e3-common-image-four-profile-api-vm113-20261128-8647d1b.json`.

The previous four-profile browser/RLS acceptance used the specialized 0.15.28
API image. A fresh browser probe against the shared image reached the Postiz
`/auth` page but timed out at its local authentication POST before a profile
was created; read-only API reconciliation confirmed no new profile. Thus the
common-image API roles are accepted, while Postiz/BFF browser readback on this
image and its full cross-instance RLS replay remain open.

Read-only follow-up found the synthetic `.invalid` owner, healthy Postgres with
no pending locks, Redis `PONG`, a running Temporal service and Chrome 157. The
Postiz container had no restart/OOM event. Historical `P1001` and
`ECONNREFUSED` lines predate the browser probe and are not treated as its cause.
The auth timeout remains unexplained; no further login/probe was attempted after
the timeout was confirmed.
Details are in the ignored
`data/check-runs/e3-common-image-postiz-auth-diagnostic-vm113-20261128-8647d1b.json`.

`instance_plan.py --render-set` also rendered a digest-pinned Compose set for
the control plane, five example profiles and five per-role provisioning
overlays; `docker compose config --quiet` passed on VM113. That render-only
check did not start those services. No external send was performed; VM112
stayed stopped.

`profile.schema.json` defines the version 1 configuration shape. The five JSON
files under `examples/` are inert templates: they contain no source URLs or
real publication targets, each instance is paused/manual, and generation is
disabled. They are examples for future separate copies, not runnable channel
configurations. A separately stored paused profile revision may contain
disabled source definitions with explicit rights state; starter-template
validation still requires an empty source list.

Validate the templates with:

```powershell
py multifunctional-platform/profiles/validate_profiles.py
py -m pytest multifunctional-platform/profiles/test_validate_profiles.py -q
py multifunctional-platform/profiles/instance_plan.py
```

The validator checks the full Draft 2020-12 schema before enforcing project
invariants: revisions remain paused/manual, sources remain disabled, target
bindings stay outside profile JSON, source URLs cannot contain embedded
credentials, fragments, local hostnames or non-public IPs, verified rights need
evidence hashes, schedules remain bounded, and secret-like keys are rejected.
The checked-in starter-template directory additionally requires empty source
lists. URL syntax checks do not replace the legacy SafeHTTP DNS/IP and redirect
guards at fetch time. Storing a source does not start a collector. It does not
configure Postiz or enable any sender. The authenticated profile API and
PostgreSQL revision/target-owner primitives now include a durable source-poll
activation journal and append-only command history. Owner GET/PUT routes bind
exact profile and activation revisions, actor, command ID, selected source hashes
and rights/content-use evidence. Editing a profile while polling is active is
rejected until it is explicitly paused. A Postiz owner page is now wired through
the existing cookie/origin-checked BFF: it creates paused/manual instances,
edits exact revisions, shows source-poll state, requests polling-only activation,
and binds each physical target once. It exposes no approval or send action.
The page is fixed to the deployment's server-side instance ID/profile and
cannot edit another copy. `deployment/postiz-max/Dockerfile.production` copies both profiles UI modules
into the pinned Postiz build; `compose.profiles-ui.yaml` supplies runtime
identity, owner session binding and a file-mounted internal key. Merge that
overlay with the matching Postiz stack, setting `EDITORIAL_API_NETWORK` to
`editorial-api-<instance_id>` from the generated instance manifest. The API's
network is internal and has no host port. On VM113 the native Postiz 2.25.1
build for origin `http://127.0.0.1:14007` produced image
`sha256:a52e0cb999bd9b6549f540fa5345adcb7385e33d7897e3aaf67f3308bdd94879`.
The separate profile API uses the verified 0.15.28 application image.
The E3 browser acceptance requires a synthetic owner session and a persistent
profile revision read back through the BFF.
`compose.profile-api.yaml` is an older standalone fragment retained for history;
use the shared-image `instance_plan.py` output for new instances.

#### NEWS prepare-only worker and per-profile model gateway (0.15.28)

`news-prepare` is a separate role over the pinned `HubService` and
`NewsModelEditor`. It reads only observations for its own currently polling
profile, records a unique PostgreSQL claim before native Hub ingestion can reach
the clustering model, binds the native Job before inference, and verifies the
exact draft revision plus the native generation evidence. Interrupted claims
become `blocked_unknown`; they are not retried. This role calls neither the
controller nor dispatch/publisher methods, and both publisher and Postiz clients
are replaced with a fail-closed no-effects adapter. It does not approve or send.
NEWS schema v9 stores the exact `sha256:…` registry revision in each new prepare
claim. Migrate from the exact v8 digest while the instance is paused. Existing
numeric values are preserved as `legacy_profile_revision`, with original events
and observation fences intact. Legacy claims cannot prove a current revision and
never authorize another attempt for the same observation.

NEWS schema v10 also records `raw_asset_revision` and `raw_receipt_id` for
new C05 observations, alongside the existing asset ID, SHA-256 and length.
Use the one-shot schema role to migrate a paused instance from the pinned v9
digest before starting a collector against the shared NEWS event schema.
Legacy observations retain their original fields. An unknown revision or
receipt ID stays NULL and cannot stand in for exact archive provenance.

Its healthcheck requires a fresh cycle/model progress receipt and confirms the
recorded PostgreSQL backend still holds the prepare advisory lock; long inference
refreshes progress around each exact editor operation, while a stalled call ages
out after the bounded grace period.

Set `EDITORIAL_CONTROL_DSN_SECRET_FILE` to the instance's `metrics_control_dsn`
from the existing control-plane role provisioning. The NEWS worker opens that
connection read-only and verifies both the login and the registry's resolved
instance before each processing cycle. A privileged or differently scoped
login blocks the worker. Keep the one-shot administrator DSN outside its
container.

Set `EDITORIAL_DATABASE_URL_SECRET_FILE` to a separate `postgresql://` URL
for `news_prep_<instance_id>` (hyphens become underscores). On the migrated,
dedicated NEWS Hub database, run `news-prepare-hub-role-init` once with
`compose.news-prepare-hub-provision.yaml` added to the NEWS Compose files and the
`provision` profile selected. Provide the exact DB name, hostname and admin
user as `NEWS_PREPARE_HUB_DATABASE_NAME`, `NEWS_PREPARE_HUB_DATABASE_HOST` and
`NEWS_PREPARE_HUB_ADMIN_USER`. The admin file is mounted only by that one-shot
role via `NEWS_PREPARE_HUB_ADMIN_DSN_SECRET_FILE`. Provisioning refuses an already
existing login. Keep credentials and owner migrations outside worker containers.
The worker checks the role identity and installed mutation guards on startup.
The database permits native draft preparation and edit-job bookkeeping. Approval,
dispatch, target changes, scheduled drafts and non-edit jobs are outside the
role's privileges.

`compose.news-prepare.yaml` is a per-instance overlay. For the separate Russian
pass-through variant, combine it with `compose.news-prepare-ru.yaml`; that overlay
sets `EDITORIAL_NEWS_TRANSLATION_MODE=none` and removes the worker's MADLAD network.
It requires Docker Compose v2.24.4 or later for `!override`/`!reset`. Pair it only
with the paused template `examples/news-ru-no-translation.json`; the worker checks
the active registry revision is NEWS, RU-only and `translation=none`. The legacy
`examples/news.json` remains the separate multilingual template. The NEWS RU
starter is intentionally source-free. Add a source only in a separate paused
profile revision after verifying its exact endpoint, rights and URL policy; a
starter example must not imply a source is approved. The RU mode still
requires source-rights evidence and independent review. Every enabled RSS/HTML/JSON
source must set `article_url_policy: {"origin":"https://host.example","path_prefixes":["/spb/news"]}`;
disabled candidates may omit it. The field is optional in the schemas to preserve
disabled candidates. A selected web source without it is rejected while compiling
the activation plan, before a durable poll lease or network fetch. The profile-to-0.15.28
adapter passes the exact policy to the collector; the collector also fails closed with
`SOURCE_ARTICLE_URL_POLICY_REQUIRED` if the policy is absent.
The origin is an exact HTTPS origin on default port 443, normalized to lowercase
hostname without a trailing dot plus effective port. Article paths are decoded once
and checked on a segment boundary. Missing/malformed policy fails closed; an
off-origin/off-prefix or ambiguous path,
including traversal, encoded separators/backslashes or double percent-encoding, uses
`SOURCE_ARTICLE_URL_OUTSIDE_POLICY`. `/` cannot act as a catch-all. Feed access and
article rights remain separate decisions.
The validated canonical article URL is preserved in the collected `Item` and
material; it is not replaced with the feed/page URL.

RU intake retains parser language, configured source hint, and title/body/combined
evidence separately. Intake and preview reuse the same language/script evidence
helper and distinctive non-Russian Cyrillic set, so tag normalization and script
classification stay aligned. It checks title and body independently; combined evidence is
audit-only and cannot override an uncertain/non-Russian field. A title needs at least
6 letters, one Russian marker and 80% Cyrillic; the body needs at least 30 letters,
one Russian marker and 80% Cyrillic for the NEWS RU intake path. The `news_ru`
marker profile selects its expanded RU/BG vocabularies; other consumers of the
shared helper retain the original vocabularies and two-marker default. Known Bulgarian marker vocabulary
still quarantines a body with one inserted Russian word. Distinctive non-Russian
Cyrillic letters do not pass. A short/ambiguous title or insufficient evidence is audited as
`source_language_quarantined` / `SOURCE_LANGUAGE_UNCERTAIN`; an explicit non-Russian
or mixed title/body uses `SOURCE_LANGUAGE_NOT_RU`. These checks precede dedup,
material and preparation-job writes. Accepted intake evidence is recorded as
`source_language_verified`. Audit entity IDs are stored as SHA-256 fingerprints of
the external item ID rather than raw IDs; parser-language evidence is normalized to
a bounded base tag before retention. Missing, invalid, `auto` and `und` parser tags
mean there is no parser signal; confident Russian title and body evidence may pass,
while ambiguous evidence remains quarantined. An explicit parser/text conflict is
rejected as uncertain. Independent `proxmox/qwen35-9b` and
`proxmox/qwen25-coder-7b` checks still apply before preparing a draft and must both
return RU_CONFIRMED with confidence >= 0.95. Each native completion receipt and its context/result hashes
are appended to the claim journal immediately after that response, before the next
model call or draft write. Schema v7 adds the `language_check` event and performs
an exact hash-guarded v6-to-v7 migration. Disagreement becomes terminal
`review_required`; call or evidence failure becomes `blocked_unknown`. The intake gate
is conservative, not a calibrated accuracy estimate; model confidence is also not
calibrated. Live model accuracy and VM113 end-to-end acceptance remain open.
For NEWS RU, one Russian body marker with >=80% Cyrillic and no recognized foreign
marker is accepted heuristically; absence of a known foreign marker does not prove
Russian. Unlisted Cyrillic languages can pass, and intake acceptance does not grant
preparation or publication authority.
Preview maps uncertain/short titles to `NEWS_RU_TITLE_LANGUAGE_UNCERTAIN` and explicit
non-Russian titles to `NEWS_RU_TITLE_NOT_RUSSIAN`; these do not overwrite the durable
intake audit.

In the instance-local settings tree for a fresh NEWS RU setup, use
`../prompts/NEWS_MODEL_EVIDENCE.md` as `prompts/EDITOR_AGENT_PROMPT.md`.
Record the exact SHA-256 with the configuration revision and retain the previous
prompt with its historical model receipts. The E8 fixture verifies the prompt
hash before starting the isolated worker.
If a previously accepted observation fails the current preview gate, a terminal
claim records its observation, profile revision and reason so later cycles skip it.
The post-soak E8 RU synthetic RSS also carries English, mixed-language and too-short
items; the full worker fixture verifies their stored rejection reason, `no_candidate`
result, and absence of Hub material or extra model calls. It also carries an older
feed-01 mirror with a distinct GUID but the same canonical URL/text as primary feed-00.
With `poll_concurrency=1`, registry source order ensures the primary is recorded first.
The fixture verifies linked `new_event`/`duplicate` history; mirror and primary replay
must return `no_candidate`, with the mirror claim absent, primary claim unchanged,
primary-linked material/story/draft/revision counts fixed and no extra generation run
or model call. Unique-ingestion accounting accepts only one row from each source for
the exact mirror URL, with feed-00 at window start and feed-01 exactly 60 seconds
earlier; it rejects a missing/mistimed mirror or any unrelated repeated URL. This
is synthetic coverage only until post-soak DB/model/Compose/VM113 acceptance passes.

`compose.storage-governance.yaml` is a one-shot, networkless, read-only report role
for synthetic D10–D12 inputs. See
[`docs/D10_D12_STORAGE_GOVERNANCE.md`](../docs/D10_D12_STORAGE_GOVERNANCE.md) for
the `storage-policy-v1`/`storage-snapshot-v1` contracts, reserved thresholds and
retention dry-run semantics. Caller inventory rows use
[`retention-record.schema.json`](retention-record.schema.json); an archived C05
reference requires the exact asset revision, while legacy verification booleans
are ignored in favor of a policy-bound proof described by
[`c05-archive-restore-proof.schema.json`](c05-archive-restore-proof.schema.json).
It has no DB/C05/Docker/sender access and cannot
collect live metrics, archive, restore or purge. Its policy sample is explicitly
`synthetic_only`; no real-instance policy is enabled.
An optional `--retention-review` input emits one deterministic
[`retention-review-proposal.schema.json`](retention-review-proposal.schema.json)
artifact only when a caller-supplied archived row snapshot and C05 proof pass the
dry-run gates and the storage report matches the same instance. Its input revision
and hashes are advisory, not an authoritative live read. The artifact is never
executable. `preflight_retention_review_proposal` rebuilds it from caller-supplied
current snapshots and rejects altered/stale inputs, including a changed hold or row
revision; it does not read the database. Source bytes remain untouched, and any
future mutation still requires an authoritative lock/CAS reread and C05 authorizer.
Proposal creation also rejects missing, malformed or over-age capacity, backup and
restore observations even if a supplied report claims its retention gate is open.

The NEWS preflight in `news_retention_references.py` rereads the exact asset
inside its sealed single-object C05 package and queries current v10 observations
with a PostgreSQL read-only transaction. Exact, unresolved legacy and conflicting
links for that instance keep the source. A result with no observation link still
requires the writer barrier, checks of the other reference owners and the
separate C05 authorization before any removal.

Run the one-shot `compose.news-retention-preflight.yaml` role for an
isolated NEWS fixture. Its input directory contains `preflight.json` with
`proposal`, `policy`, `record`, `archive_proof`, `storage_report`, and
`record_revision`. Set the instance, database and reader in the variables
declared by the Compose file. Attach the role to the instance PostgreSQL
internal network. Mount the archive and input directories read-only.
Container UID 10001 needs read permission on the archive manifest, its WAL
when present, the archived object and the separate DSN file.

Provision a noninheriting login scoped to that database. Grant schema usage
and column-level SELECT on `instance_id`, `raw_asset_id`,
`raw_asset_revision`, `raw_sha256`, `raw_size_bytes` and `raw_receipt_id`
in `editorial_news.source_observations`. The process checks the actual login,
database and grants before querying. Its result has `apply_allowed=false`.
On VM102 it retained the source and rejected a superuser, a column writer,
and a reader with access to the preparation claims table.

NEWS collection and preparation overlays require
`EDITORIAL_STORAGE_ADMISSION_MODE=required` and a per-instance directory mounted
read-only at `/run/storage-admission`. The directory must contain bounded
`policy.json` and `snapshot.json` inputs; do not put credentials or mutable runtime
state there. `required` accepts only a v2 runtime policy and v2 snapshot bound to
the exact instance, profile, policy revision, complete metrics coverage and pinned
collector. Compose requires `EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256` for the exact
policy bytes and separately provisioned policy-authority/observer Ed25519 public-key
secrets with pinned key IDs. Both signatures cover canonical JSON without the
signature member. Missing key, mismatch or altered payload blocks work. V2 unit
fixtures are synthetic contract tests only and are not deployable evidence. The
policy authority must validate exact D12/registry/backup/restore artifacts and the
authorized approval record for this policy/revision/scope before signing. D12
evidence expires after seven days; policy validity is at most
seven days. The `synthetic_test` mode is for
isolated tests only and requires `E8_SYNTHETIC_TRANSPORT=1`; it is not runtime or
capacity acceptance. A hard block prevents a new poll lease or accepted-candidate
prepare claim, while recovery, deterministic terminal rejection and read-only
preview/reconciliation remain available. A warning caps poll concurrency at one
and is returned as a bounded warning receipt. Trend Media image/video generation,
Recipe claims and Finance historical batch imports are also wired. S03 evaluates
`new_send` immediately before a prepared MAX/Telegram `publish_send` effect is
durably consumed, then appends the exact allowed/warning receipt to the immutable
C03 consume event before S23 can invoke the transport. A blocked decision leaves
the effect prepared and returns a bounded `STORAGE_ADMISSION_*`/429 reason. Only
transient sample/capacity/service reasons map to `policy/wait`; configuration,
signature, scope, unsafe/missing metrics and unknown codes map to
`dependency/operator`. S22/S23 preserve that known pre-effect result without a
transport call or retry. Inspect and reconciliation of already-consumed/unknown
effects do not evaluate a new-send gate. State-store Compose requires an instance-scoped signed
policy/snapshot directory and separate trusted public keys. No production policy
is approved, so sends remain fail-closed in required mode.

`compose.news-prepare.yaml` is a per-instance overlay. The NEWS schema migration
uses a separate one-shot schema-owner DSN and a different NEWS runtime DSN; the
initializer refuses a shared, owner, elevated or overly privileged runtime role
and grants observation reads plus read access to the immutable claim journal in
that per-instance database, with column-scoped claim/journal writes and no update
or delete permission on journal events. It
must match v4/v5/v6 digests or current v7; it does not guess or skip versions. The
worker can join only dedicated internal networks for its editorial/control/NEWS
databases, its model gateway, and the pinned MADLAD translation runtime. The
gateway has no database network: it joins the profile-only model network and the
internal router backend. The worker and OpenCode sidecar use separate network
namespaces joined by the internal `opencode_rpc` network; the sidecar also joins
`profile_model` and listens on its private RPC address at port 4108. There are no
published ports, Docker socket, sender credentials, or profile-selected
authorization inputs. Operators must create the external DB, MADLAD, and router
networks as internal networks and attach only the named database/model services.

Each instance supplies its own gateway policy and random token through ignored
secret files. The gateway authorizes from that server-side policy, permits only
`qwen35-9b` and `qwen25-coder-7b`, limits request/response sizes, concurrency and
requests per minute, and refuses tools or unknown request fields. A profile
token is not valid at another instance's gateway. MADLAD stays on its existing
direct translation endpoint; the OpenCode gateway only fronts the two pinned
OpenCode model aliases.

At this change, the isolated 0.15.28 suite passed 45 tests; six PostgreSQL NEWS
integration cases were skipped because no disposable test DSN was configured.
Compose config rendered successfully with synthetic paths. These are local
checks only: schema migration, container build/runtime, full synthetic inference,
cross-profile rejection on VM113, and interruption recovery are not yet accepted.
VM113 remains reserved by the D12 capacity run; VM112 stays off, working servers
were not modified, and no external requests or sends were made.

`profile_activation.py` is the pure policy used by the PostgreSQL activation
journal. Polling requires verified rights evidence and at least one allowed
content use (`summary`, `full_translation` or `full_repost`). The plan grants
only `fetch_sources`; it does not mutate the immutable paused profile, fetch a
URL, prepare content, bind a target or publish. Control registry migrations are
explicit and digest-pinned. A v3 registry must run
`profiles_registry_init.py --migrate-v3-to-v4` before this worker/API version;
the normal initializer never upgrades an existing database implicitly. Schema v4
adds durable per-source poll leases, immutable lease/pause events and durable pause
requests. A pause with active polls returns `pause_pending` and blocks new leases.
The NEWS runner closes its lease only after the NEWS connection context commits.
Once all leases are terminal, the API must retry the same exact pause command to
commit the paused activation; the poll worker cannot finish a pause or call the
activation API.
Unknown commits, process loss or a failed lease-close keep the lease active; there
is no TTL cleanup or automatic replay. The activation read exposes active poll IDs
and the exact pending pause command/revisions for reconciliation and safe replay with
the original command ID; a new pause command ID is rejected. Local migration tests use a fake DB cursor;
PostgreSQL migration/API acceptance still requires the isolated test DSN.

The role-provision overlay reads four private files: the central administrator
DSN (migration/provision only), `{instance}/profile_control_dsn` (profile API),
`{instance}/poll_worker_control_dsn` (NEWS poll worker), and
`{instance}/metrics_control_dsn` (external D12 reader). The metrics role is a
separate SELECT-only RLS identity and receives no poll lease functions. Do not
reuse API/admin/poll credentials for metrics or mount the administrator DSN in a
runtime container. Provisioning runs only after explicit schema migration and
before starting matching 0.15.28 services.

For a dedicated v3 control registry, apply the explicit migration before starting
the v4 API and NEWS poll worker:

```sh
docker compose -f compose.control-plane.yaml run --rm profile-control-init --migrate-v3-to-v4
```

The migration adds lease/pause tables, a separate poll-worker role mapping and RLS
policies. API roles retain pause/activation operations but cannot create or finish
poll leases. The poll-worker login has a separate DSN and only scoped reads plus
the two lease functions; it cannot change profile/activation state or request
pauses. Back up and verify
the control database through the normal D12 procedure before applying it; never
run this migration against a shared registry during the synthetic acceptance
window.

Registry schema v5 adds an isolated metrics-role mapping. For a verified v4
registry, take and verify the control DB backup, then explicitly apply:

```sh
docker compose -f compose.control-plane.yaml run --rm profile-control-init --migrate-v4-to-v5
```

The normal initializer refuses v4 rather than migrating implicitly. Run the
instance-scoped role-provision overlay after migration. The NEWS compose overlay
first runs a one-shot `news-metrics-role-init` with a separate superuser DSN for
that isolated PostgreSQL cluster to create `nmetrics_{instance}` as a NOINHERIT,
nonprivileged login. PostgreSQL 16 automatically grants a non-superuser
`CREATEROLE` creator an immutable ADMIN membership in the new role, which violates
the metrics no-membership contract. The one-shot secret therefore requires
superuser and is never mounted into runtime workers. The schema
step grants only reads to `prepare_claims` and `source_poll_state`, and fails
closed on memberships, object ownership, cross-database ACL dependencies,
column-level reads from other relations or other table privileges. Provisioning
is prohibited until the external `news_db` network is verified as internal,
contains only the intended instance database service, and reaches a dedicated
per-instance PostgreSQL cluster; Compose cannot prove this because the network is
externally managed. Remove or rotate the one-shot superuser secret after
provisioning and retain redacted evidence of that lifecycle. Actual
PostgreSQL privilege/RLS checks remain pending disposable DB acceptance; these
manifests do not represent a completed live setup.

#### NEWS poll admission issuer, registry v7

The poll worker never sends a caller-built storage receipt to a lease function.
The separate `news-poll-admission-issuer` service reads the current signed and
pinned policy/snapshot/ready files, evaluates `new_collection` under the
snapshot publication lock, and persists one short-lived assertion through its
own per-instance DB login. The worker has no issuer DB DSN and receives only a
per-instance bearer token for the assertion RPC. The RPC is available only on
the internal `poll_admission` network joined by that worker and issuer; the
issuer has no published port and bounds concurrent requests and socket time.
The token is a Docker secret and must never be copied into an environment file,
logs, or tracked configuration.

Registry v7 is additive and explicit. For an existing v6 control registry,
back up and verify the DB, then run:

```sh
docker compose -f compose.control-plane.yaml run --rm profile-control-init --migrate-v6-to-v7
```

If the database is v5, first run the explicit v5-to-v6 migration, then v6-to-v7.
The normal initializer refuses to guess or skip versions. Provision the
separate `{instance}/poll_admission_issuer_control_dsn` alongside the API,
poll-worker and metrics DSNs; it can execute only the scoped assertion function
and has no direct table access. The poll-worker role can consume that assertion
atomically with its durable lease but cannot issue one or mutate activation.
The exact JSONB receipt is copied to an immutable lease event and read back
before any source request; missing or invalid read-back leaves the lease
unknown and performs no fetch. A repeated request uses the same poll ID; an
expired assertion can be reissued only after DB proof that no lease exists.
Historical v6 lease rows retain their existing NULL admission evidence and are
not backfilled.

#### Registry v8 migration for PostgreSQL 16

Registry v8 replaces the invalid `jsonb_object_length(jsonb)` calls and
parenthesizes `CASE` expressions in the admission functions. The old v5/v6/v7
DDL snapshots and their hashes remain immutable. On PostgreSQL 16, use the
explicit direct migration from the database's exact pinned version; do not run
the historical v5-to-v6 or v6-to-v7 DDL first:

```sh
docker compose -f compose.control-plane.yaml run --rm profile-control-init --migrate-v5-to-v8
docker compose -f compose.control-plane.yaml run --rm profile-control-init --migrate-v6-to-v8
docker compose -f compose.control-plane.yaml run --rm profile-control-init --migrate-v7-to-v8
```

Run only the command matching the verified `schema_meta` version and hash,
after a verified backup. Each route is transactional and refuses a mismatched
source. It preserves lease/assertion rows, reapplies the v8 functions, restores
the exact mapped worker/issuer grants, and fails closed if direct or effective
function execution is visible to an unmapped non-owner role. The normal
initializer remains non-upgrading and reports the current schema version.

For a verified 0.15.28 worker image, include both Compose files. The worker
joins its profile's `editorial` network for source access, the internal
`poll_admission` network for the issuer RPC, and the external `control`
network for its profile-scoped activation/lease database connection. The issuer
joins only `poll_admission` and `control`. The control network must be the same
pre-created network used by `compose.control-plane.yaml`; the admission network
is internal and dedicated to this worker/issuer pair. Pin both its IPv4 CIDR
and issuer address with `EDITORIAL_ADMISSION_SUBNET` and
`EDITORIAL_ADMISSION_ISSUER_IPV4`; Compose assigns that address only to the
issuer on `poll_admission`, and the listener binds only to it. Its healthcheck
also probes that address. The issuer has no listener on the shared control
interface. Neither service publishes ports.

The supported start command is run from the repository root, after the
control-plane and profile networks exist and the exact per-instance secrets and
signed admission files are staged:

```sh
docker compose \
  --project-name "${EDITORIAL_INSTANCE_ID:?Set the validated unique profile instance ID}" \
  -f multifunctional-platform/profiles/compose.news-poll-worker.yaml \
  -f multifunctional-platform/profiles/compose.news-poll-admission-issuer.yaml \
  up -d
```

Set `EDITORIAL_INSTANCE_ID` to the validated profile instance ID and use it as
the Compose project name exactly as shown. This gives the worker's named
`news_raw_assets` volume a per-instance namespace, preventing profile stacks
from sharing it. The isolated admission network name is derived as
`poll-admission-${EDITORIAL_INSTANCE_ID}` (at most 63 characters for the
validated 48-character ID limit); no operator-supplied network name can
accidentally make two profile pairs share this RPC segment. Set
`EDITORIAL_CONTROL_NETWORK_NAME` to the same value used when starting the
control plane. The poll worker itself must have its
profile-scoped control DSN secret; the issuer has a separate, narrower issuer
DSN secret. The worker's issuer URL and the issuer's `poll-issuer-${EDITORIAL_INSTANCE_ID}`
DNS alias are bound to that same instance ID, and the alias exists only on the
derived internal admission network; clients reject the shared Compose service
name and another instance's alias before sending the bearer token. The render-set command emits
`compose-overlays/news-poll-admission.json`, which hashes the worker, issuer,
HTTPS relay, and SPB regional relay Compose inputs and records their exact merge
order. The supported launch requires all four resource pins from the
owner-reviewed launch lock (`EDITORIAL_POLL_CPU_LIMIT`,
`EDITORIAL_POLL_MEMORY_LIMIT`, `EDITORIAL_POLL_PIDS_LIMIT`, and
`EDITORIAL_POLL_MAX_CONCURRENCY`); none has a production default. The profile's
`poll_concurrency` may not exceed that launch cap. Before creating the stack,
retain an owner receipt bound to the lock hash and exact external network ID,
showing `internal=true`, the expected driver/subnet, and the exact authorized
endpoint set. A Compose filename or external network name alone is not proof
of isolation. Do not start the SPB socket overlay without the HTTPS relay
policy/socket overlay in the manifest's prescribed merge order.
The field `invocation_template_from_repository_root` is not a JSON argv vector:
expand its required `EDITORIAL_INSTANCE_ID` variable in a shell using the
validated instance ID, as in the command above. The descriptor is covered by
`plan.json`'s `compose_sha256` map. Verify the source hashes against the current
files before deployment.

Before `up -d`, inventory all existing Docker network subnets on the target
host and the host's route tables, choose an `EDITORIAL_ADMISSION_SUBNET` wholly
inside one RFC1918 range with no overlap, and pin a usable host address from
that subnet as `EDITORIAL_ADMISSION_ISSUER_IPV4`:

```sh
docker network inspect $(docker network ls -q) \
  --format '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'
ip route show table all
```

Compare every listed Docker subnet and host route with the selected CIDR and
stop on any overlap, including VPN routes.
Compose config validation confirms the configured IPAM subnet and static
address only; it cannot inspect all live Docker networks or prove runtime
binding/isolation. That requires read-only inventory on the target Docker host
and a separate runtime acceptance check.

The `docker compose ... config -q` form validates the merged configuration
only. `up -d` starts the two services, but does not migrate a database, validate
signed production inputs or prove an RSS readback.
The actual required-mode stack remains fail-closed until a current signed
storage snapshot and its pins are independently verified. No VM113 runtime
acceptance has been performed for registry v7.

“Read-only” here means no persistent application-data writes by the probe. PostgreSQL
normally grants database `TEMP` to `PUBLIC`, so a login may still create temporary
tables unless that database ACL is explicitly changed. Do not treat these credentials
as a general arbitrary-SQL sandbox or expose them to other workers. The pinned probe
issues only `SELECT` and `SET TRANSACTION ... READ ONLY`; it creates no temporary
objects. Changing `TEMP` grants must be evaluated against the application roles of the
dedicated database first.

Native grant/transaction acceptance is in `test_news_metrics_postgres.py`. It is
skipped by default and requires `EDITORIAL_NEWS_METRICS_TEST_DISPOSABLE=1` plus a
superuser DSN file named by `EDITORIAL_NEWS_METRICS_TEST_SUPERUSER_DSN_FILE` for the
exact loopback database `news_metrics_fixture_editorial`; the expected role name is
set by `EDITORIAL_NEWS_METRICS_TEST_SUPERUSER_USER`.
The test provisions and removes only its fixed synthetic roles and migrates that
dedicated fixture database; never point it at a working or shared database.

`legacy_collector_adapter.py` maps the paused profile's RSS, HTML or JSON API
definition to the input field names consumed by the exact 0.15.28
`collect_web` implementation (`rss`, `html`, `json_api`). JSON API mappings
retain bounded pagination options. It also supplies safe absent-field paths for
omitted optional title/publication-date mappings, working around the pinned
collector's empty-path behavior. The adapter is deliberately pure and refuses
enabled sources. Synthetic transport tests load only the exact 0.15.28 snapshot,
verify its pinned source hashes, and exercise RSS, HTML and paginated JSON
parsing with raw capture; they do not use the network. Cursors are not persisted
by the new profile registry, and source rights are not evaluated at runtime.
`candidate_from_legacy_item()` maps only the exact 0.15.28 Item fields into a NEWS
candidate, preserving a valid optional `updated_at` when a supplied Item exposes
it; invalid dates and unhandled media are rejected before a caller can advance
the cursor. `commit_legacy_poll_batch()` validates the full candidate
batch before delegating to `commit_source_poll_batch()`, so the durable raw
receipt, candidate/event rows, cursor CAS and poll event use the existing single
transaction boundary. This is an opt-in callable adapter, not an active worker:
it does not fetch, enable sources, verify source rights, prepare drafts or publish.
PostgreSQL acceptance remains unverified without the isolated NEWS test DSN.

The user-provided 565-entry Saint Petersburg/Leningrad Oblast catalog is stored
as an inert import in [`source-candidates/README.md`](source-candidates/README.md).
It is a discovery/reference catalog only: no endpoint is admitted, enabled, or
polled by the runtime registry. Its historical checks do not prove current
access, collection/publication rights, freshness, or editorial uniqueness.
Telegram/MAX/VK entries are channel references and do not provide collectors.
Production polling still requires a separately reviewed source policy and
current signed storage admission.

For RSS/Atom, `rss_update_metadata.py` reuses feedparser on the same captured
bytes after `RawCaptureHTTP` has verified and persisted the C05 receipt. It adds
`updated_at` only when the receipt hash/size match; it never substitutes fetch
time or publication time. The transient capture is cleared on each new response,
including 304, and is not part of returned public receipts.

`news_poll_snapshot.py` reads the durable cursor and poll state together for one
configured source, returning their current CAS revisions (zero for absent rows).
It validates stored-state size, shape, finite timestamps, failure counts,
backoff bounds and stable error codes, and refuses unknown sources. It does not
change the paused profile, activate a collector or perform network I/O. This is
the persistence read boundary used by the poll worker; it does not itself
activate sources or perform network I/O.

`news_poll_worker.py` now supplies a one-shot execution boundary for an
already persisted polling activation. It rebuilds and verifies the exact
activation plan against the pinned profile revision/hash, serializes one
instance/source with a PostgreSQL advisory lock, checks durable due/backoff
state, invokes the exact 0.15.28 collector adapter through `SafeHTTP`, and
persists all bounded response pages through C05 before the existing atomic NEWS
candidate/cursor/poll transaction. Parse/fetch failures retain every captured raw
receipt and write a bounded failure event without advancing the cursor. A 304
updates only poll state and is ignored if activation changed. This worker does
not prepare content or publish. Synthetic tests cover success, invalid source
data, due/lock gates and 304. `news_poll_runner.py` adds a persistent cycle
process that remains idle for paused instances and re-reads activation between
source calls. Before fetch, the worker durably records an in-flight poll lease.
The runner closes it only after the enclosing NEWS connection context has
committed. Before success/failure/304 is committed, it holds a short
shared control-plane advisory fence over the final activation read and NEWS
transaction; activation pause/profile writers use the matching exclusive key.
The durable lease prevents a control-session loss from making the pause appear
complete before an independent NEWS commit. HTTP fetch and C05 writes happen
outside the advisory fence. A lease is not expired by time: unknown outcomes keep
the instance in `pause_pending` until exact poll-ID reconciliation. Synthetic
operator reconciliation uses `news_poll_reconciliation.reconcile_poll_lease` to
read the exact control lease and NEWS event by instance/source/poll ID, validate
the persisted poll-state hash, and call the existing scoped finisher using a new
idle control connection only when the NEWS outcome is complete and unambiguous.
It requires a top-level commit boundary and confirms the terminal lease by read-back.
Missing/failed reads stay
`hold_unknown`; mismatches stay `conflict`; a lost finish reply is
`finish_unknown`. The helper does not refetch, expire leases or infer `aborted`.
This code has unit coverage only; its runtime DB grants and operator workflow are
not yet accepted. The worker exposes a one-shot CLI for an exact source/poll ID;
exercise it only against a separate disposable instance after the active D12
window, never against a working server or an in-flight soak:

```sh
docker compose -f compose.news-poll-worker.yaml run --rm news-poll-worker \
  --reconcile-poll "$SOURCE_ID" --poll-id "$POLL_ID"
```

Exit 0 means terminal state was read back as reconciled/already reconciled; 2 is
`hold_unknown`, 3 is `conflict`, 4 is `finish_unknown`, and 5 is an unexpected
status. The CLI performs no source fetch. No Docker/PostgreSQL operator runtime
acceptance has been performed. Synthetic
worker coverage includes activation changing before
commit, 429 Retry-After, private
redirect rejection and malformed JSON on page two. If a source pins both
`rights.license_url` and an exact `rights.license_terms_sha256` (also listed in
immutable `evidence_hashes`), the worker fetches that URL through the pinned
SSRF-protected transport and stores a C05 receipt before collecting the feed.
Non-200 responses, URL changes and hash mismatches fail closed and retain the
raw receipt without advancing the source cursor. This is opt-in for reviewed
terms snapshots; live license, PostgreSQL acceptance and VM113 runtime remain
unverified. The runner is packaged
and emits bounded `poll_lag_seconds` with each source outcome for operator logs;
on the exact pinned base by `Dockerfile.news-poll-worker` and
`compose.news-poll-worker.yaml`; these scaffolds have only static and synthetic
checks and have not been built or started. The Compose raw volume uses the local C05-compatible
`VolumeAssetStore`; it is not a remote S06 endpoint. The image/Compose have only
static and synthetic checks so far, and the external network must be proven
internal at deployment.

`news_filter.py` is the deterministic first NEWS gate: it returns matched
include/exclude terms, topic mode, age and stable rejection reasons for an
already fetched candidate. Missing/future publication timestamps, stale items,
unknown language, unconfigured sources and excluded terms reject. It has no
network or persistence dependency; `news_pipeline.plan_news_candidate()` composes
it with event clustering and lifecycle gates, and `news_store.record_candidate()`
persists the decision and exact requested use.
The NEWS RU example opts into `topic_match_mode=any_token`: a candidate can pass
the topic gate when any configured whole word appears in its title or text. Its
sample include list spells out common Petersburg and Leningrad Oblast forms
(`петербурге`, `петербуржцы`, `питер`, `спб`, `ленобласти`), because matching
does not stem Russian words. This broadens candidate collection only; source
rights, confirmed Russian language, freshness, excluded topics, deduplication
and human approval remain required. Other profiles retain the default
whole-phrase `any` behavior.
The NEWS RU template allows candidates published up to twelve hours ago to improve
coverage when local feeds update unevenly. This changes neither source polling
nor delivery cadence; older candidates remain stale, and deduplication and all
other gates still apply.
It also blocks use when source rights are not verified or the exact requested
operation is not listed in source rights. `requested_use` defaults to `summary`
and must be one of `link`, `summary`, `quote`, `full_translation` or
`full_repost`; permission for a summary cannot authorize a full translation.
The exact requested operation and gate verdict are persisted alongside the event decision;
a rejected candidate remains in history for deduplication/audit but is not
eligible for preparation. Preparation eligibility also requires an active
profile, an enabled source and a new unreviewed event; current revisions are
paused/manual, so the store reports these lifecycle blockers and never starts
preparation.

`news_events.py` creates an event decision plan from a bounded persisted history:
stable URL/identity/content comparisons, configured publisher groups, possible
updates and numeric conflicts. It refuses ambiguous matches across multiple
event IDs and never overwrites a prior observation. `news_store.record_candidate()`
persists each accepted or rejected observation and its event link in append-only
tables. Publisher-group independence is used only when the profile carries a
paired evidence hash; this is a configuration reference, not independent
verification of the evidence artifact. Editorial review UI and correction
publication remain open.

`news_pipeline.py` combines the rights/topic/freshness verdict, event decision
and lifecycle gates without database, network or publisher side effects. The
same function is called by `news_store.py`; offline tests exercise the combined
flow, including paused-profile/source-disabled blockers.

`news_store.py` adds a versioned PostgreSQL schema for per-instance events and
append-only observations. `initialize()` refuses unknown/unversioned DDL;
`record_candidate()` serializes per-instance planning under a transaction
advisory lock and deduplicates stable observation IDs. Database triggers reject
UPDATE/DELETE on event and observation history. Ambiguous plans retain an
observation without an event foreign key. The opt-in integration tests require
`EDITORIAL_NEWS_TEST_DSN` whose database name ends in `_test` or `_fixture`, and
roll their transactions back. They were skipped locally because no DSN is
configured. The exact 0.15.28 NEWS poll worker calls this store in bounded
synthetic integration tests; VM/Docker runtime has not been accepted.

Schema version 5 adds per-instance/per-source cursor revisions, source-page
receipts, a latest poll-state row and append-only poll-event journal.
It also records the exact requested text use with each new observation; records
from schema v4 migrate with `NULL` because their historical use is unknown.
`migrate_v4_to_v5()` is an explicit hash-guarded migration; initialization will
not upgrade a database implicitly.
`commit_source_page()` records an observation and advances its cursor in one
PostgreSQL transaction with advisory lock and revision CAS. It requires the
exact source in the paused profile and a raw receipt whose SHA/size was checked
by `capture_and_commit()` first. `commit_source_poll_outcome()` stores the
planner state and poll event atomically with a separate poll-state CAS. Its
rollback-only PostgreSQL acceptance tests require an isolated
`EDITORIAL_NEWS_TEST_DSN` and are skipped locally without it. Schema versions
below 5 require an explicit migration; initialization refuses implicit upgrades.

NEWS schema v8 adds nullable `activation_revision` and `profile_revision` columns
to immutable `source_poll_events`; new commits require both values from the exact
durable control lease, including success, not-modified and failure outcomes.
`migrate_v7_to_v8()` is hash guarded and does not backfill old rows. Repeated exact
v8 migration verifies both nullable columns; an unknown schema digest is refused.
Reconciliation compares event revisions with the lease before closing it. Legacy
events with missing revisions remain `hold_unknown`; no revision is inferred from
the current profile. Native PostgreSQL upgrade and worker acceptance remain open
pending the post-D12 VM113 window.

The pure `source_polling.py` planner applies per-source minimum intervals,
capped exponential backoff, numeric/HTTP-date Retry-After and visible due lag;
profile configuration can override interval, base and maximum within bounds.
The persistent `news_poll_runner.py` calls the one-shot
`news_poll_worker.poll_source()` loop; activation, due-state, durable backoff and
cursor revisions are re-read for each source. The worker is packaged in an
exact-0.15.28 Dockerfile/Compose scaffold. Persistent execution and isolated
PostgreSQL/runtime acceptance on VM113 remain open.

`source_observation.py` builds and validates the platform `SourceObservation/v1`
envelope, normalizing source-rights hashes to the platform contract format. Its
raw-first boundary checks bytes and durable raw-store receipt before calling the
atomic observation-plus-cursor CAS transaction in `news_store.py`. The raw
adapter rereads the exact C05 asset and verifies its current byte length and
SHA-256 before issuing a capture receipt. A retired, missing or corrupted
asset blocks collection through this path. Its historical upload receipt
remains available for reconciliation.

The raw object store is represented by the local C05-compatible asset store; the poll
worker persists captured pages with synthetic transport coverage. Live source
fetch, remote S06 integration, Docker and VM113 acceptance remain open.

`instance_plan.py` emits a dry-run namespace map for Compose project names,
private network names, and PostgreSQL/Postiz/assets/raw/receipts/browser/weights
volumes. It also assigns each instance a distinct logical PostgreSQL database
name backed by that instance's PostgreSQL volume; the central profile-control
database remains a separate service boundary. Each profile gets a canonical
SHA-256 `config_revision`; the complete
plan gets a `plan_revision`. Formatting-only JSON changes do not change these
IDs, while a configuration change does. `resources_created` remains false.
This is not a deployment command and does not prove runtime isolation; Postiz
UI configuration is a separate owner-only layer described below.

`py multifunctional-platform/profiles/instance_plan.py multifunctional-platform/profiles/examples --render-set sha256:<platform-image-id> docker.io/library/postgres:17@sha256:<64-lowercase-hex> <empty-output-dir>`
prints a deterministic, secret-free Compose set for the control plane and all
five instances plus a JSON hash record. Both platform and PostgreSQL references
must be immutable image IDs or digest references; mutable tags are rejected.
Generated platform images must already exist locally and use `pull_policy: never`.
The source `compose.control-plane.yaml` contains fail-closed render-required image
markers and is not directly runnable. Rendered `compose.control-plane.yaml` defines the one
shared profile-registry database and its private internal network. Start and
initialize that control plane once before generating instance manifests. Each
instance manifest bind-mounts its PostgreSQL data, app state, assets, logs and
article queue from a dedicated `{EDITORIAL_INSTANCE_DATA_ROOT}/<instance_id>/`
directory; only its API joins the control plane and the separate internal BFF
network `editorial-api-<instance_id>`. Directory names
derive from the validated immutable instance ID, preventing two different IDs
from sharing a host path. The instance
application DSN must target its own `postgres` service/database. The control
database has a bootstrap administrator DSN mounted only into one-shot schema
and central role-init containers. Per-instance application stacks never receive
the shared administrator DSN. The control-plane host registers each API login
with its separate API DSN through the generated `provision-role.yaml`, which
selects the instance ID and secret file at render time. Use that overlay alongside
`control-plane.yaml` with `--profile provision run --rm profile-control-role-init`;
this generated file is stored with the control-plane deployment artifacts, not
included in the instance stack command. Do not set selector environment variables
on the base control-plane Compose: the generated overlay already pins both selectors.
The API receives only a dedicated
`api_<instance_id>` login and its separate DSN. PostgreSQL RLS binds each login to one instance by
`session_user`, so changing request parameters cannot widen its data scope. The
API role password must differ from the administrator password. The control schema
v2→v3 migration is explicit and digest-gated.

A one-shot `editorial-db-init` uses the existing 0.15.28 schema, paused state
and article-ledger initialization path, without invoking the server migration
path that can inspect remote Postiz queue state. `profile-control-role-init`
creates or rotates the instance-scoped non-superuser login before the API starts;
the administrator secret is not mounted into the long-lived API. The control
schema is initialized once by the separate control-plane Compose, whose own
offline image-check must pass before schema changes. Both manifests require the
same verified 0.15.28 image ID/digest and an approved PostgreSQL image digest.
Set `EDITORIAL_CONTROL_NETWORK_NAME` to the
same stable private network in both Compose environments, `EDITORIAL_ROOT_DIR`
to the instance's 0.15.28 config directory, `EDITORIAL_INSTANCE_DATA_ROOT` to a
persistent local data root, and provide ignored local files for
the administrator DSN, per-instance control API DSN, local app DB DSN and
passwords, internal API key, owner ID and organization ID.
For migration, stage the audited source data into these per-instance paths
before bringing the Compose project up; a new empty instance gets empty paths.
The manifests publish no ports and configure
no external targets, collectors, or send command. Rendering creates no Docker
resources; runtime isolation still needs acceptance with separate databases
and clients.

`registry.py` adds a separate PostgreSQL control-schema primitive for validated
inactive revisions. It stores canonical JSON revisions, immutable command
records and the current revision pointer; command IDs are idempotent and updates
require the caller's expected revision. The existing validator remains strict:
all records stay paused/manual and contain no sources, external targets or
secrets. `bind_target` adds a unique central ownership record for a physical MAX
or Telegram destination; the binding API has no release/transfer operation.
The registry module does not activate profiles, allocate Docker resources, or
connect ownership to Postiz credentials. Its disposable PostgreSQL acceptance
check is `check_registry_postgres.py`; the pytest integration case runs only
when `EDITORIAL_CONTROL_TEST_DSN` is set. HTTP access is provided separately by
the API adapter below.

`profiles_api.py` adds authenticated profile list/read/update and target
bind/list routes to a FastAPI app. `profiles_api_entry.py` reuses the owner dependency
already mounted by the exact 0.15.28 `server_api.editorial_app`; it builds the
core through the non-activating, no-migration `server_cli.build` path and starts
an API-only app. It does not start editorial or publisher workers. The separate
control DB URL is supplied at runtime and never stored in this tree. The
included [Dockerfile](Dockerfile) builds the adapter over the pinned 0.15.28
image. Routes list, read and update paused profile revisions, list target
ownership and claim a MAX or Telegram target for one instance. Updates use command ID idempotency and
expected-revision CAS. Every route requires `X-Editorial-Contract-Version` and
`X-Editorial-Contract-Digest` matching the platform-v1 manifest; unsupported
contracts fail before database access. A Postiz owner page is wired through a
fixed-path BFF for profile revisions, poll-only activation and unique target
bindings. The API image has a Compose definition, but is not rebuilt or running;
credentials, source rights review and Docker resource provisioning are not part
of the page. A separate PostgreSQL schema must be initialized before serving requests. The image also
contains the explicit one-shot `python -m profiles_registry_init` command;
it creates schema version 1 and records the DDL digest. Re-running the same
initializer is idempotent. A changed or unknown schema version stops with
`SCHEMA_MIGRATION_REQUIRED`; unversioned existing business tables also require
an explicit migration, and API startup never migrates the database implicitly.

`recipe_normalizer.py` is the first pure E5/C07 compute slice. It verifies the
input Recipe revision SHA, pinned conversion-rules bundle and C05 evidence ref;
uses `Decimal`; preserves servings, source lexemes and step text; and returns
either an immutable next Recipe revision plus conversion map or
`editor_required` issues. V1 remains immutable; v2 adds explicitly labeled
avoirdupois ounce, U.S. measuring cup/fluid ounce, imperial fluid ounce and
250 ml metric cup alongside metric base units and Fahrenheit-to-Celsius.
Generic `cup`, `oz` and `fl_oz` remain ambiguous. The `recipe_rules_asset.py` adapter stores the pinned rules bundle
through the existing C05 volume store, verifies its receipt, pins it with the
injected signing key, verifies the signed payload with the configured trusted
public key and feeds that exact asset ref to the pure C07 function.
The same adapter can use `ReceptAssetStore`, a narrow S08→S06 bridge over the
contract HTTP client, while retaining `VolumeAssetStore` for local tests.
Synthetic acceptance drove S06 begin/chunk/finalize/pin twice and verified the
same receipt; it did not start the S06 service or prove Docker/VM runtime.
`normalize_and_persist()` writes the exact canonical C07 output as C05
`quality_evidence` and, for normalized results, the conversion map as a separate
`conversion_map` asset. Both carry the source Recipe as rights evidence and
receive signed retention pins. Idempotency keys bind the complete request hash
plus normalizer/adapter source hashes. The S08 worker consumes only an already
active, cross-bound C04 claim, verifies the exact current Recipe revision, then
commits the next Recipe revision (or an editorial rejection) and continuation
outbox atomically through C03 before completing the same C04 job. If the process
crashes after C03, it inspects the deterministic command, verifies the commit,
reloads the exact C07 output from pinned C05 evidence and only then completes
C04; it never recomputes or repeats the C03 write. Before completion it inspects
C04: an exact terminal result is reconciled, an unchanged active lease may
continue, and `finishing` or any conflicting state is held for reconciliation
without another completion call. Synthetic fake-client tests cover normalized,
editor-required, commit-before-completion recovery and repeated terminal reads.
This is not live C03/C04 or VM/Docker acceptance. `fraction_locale` must match the contract enum; the normalizer preserves
fraction/decimal source lexemes but never parses a missing structured quantity
from free text. The signing key is supplied by runtime and is never stored in
source.

`recipe_portion_scale.py` provides a pure `RecipePortionScale/v1` operation over
the pinned C02 Recipe schema. It scales servings and structured ingredient
quantities using exact Decimal numerator/denominator evidence, preserves units
and cooking steps, and blocks the whole result when any supplied quantity is not
structured. It does not convert volume to mass or infer density. The C04
`normalize` path dispatches this operation through `C05RecipeRulesAdapter` when
the exact task payload includes `target_servings`; the changed recipe and scale
evidence are committed through the existing S08/C03 workflow. S08 requires
editor review for the scale result and does not approve or publish it.

`recipe_task_contract.py` checks the exact pinned contract schema digest before
accepting a full `PrepNormalizeInput`; it validates that input before rules or
map assets are written and validates `PrepNormalizeOutput` before persistence.
It also validates the active C04 claim and cross-binds job, operation, input
hash, recipe resource, workflow, queue epoch and expected revision across claim
envelope, grant, proof and task. Contract errors use stable codes and omit
instance values. S08 orchestration now has a synthetic C03/C04 acceptance path;
live service, container and VM acceptance remain open.

The pinned recipes contract is now 1.3.2; the exact 1.3.1 package is archived at `contracts/recipes-v1.3.1/`, and 1.2.0 at `contracts/recipes-v1.2.0/` (major HTTP contract header remains
`1`). `TaskEnvelope.workflow_id` is mandatory for `normalize` and `translate`,
participates in the task input hash, and is retained by S02 continuation. This
supplies S08 the exact identity needed by `advance-workflow`; clients pinned to
the prior digest reject the changed schema before making calls.

`Dockerfile.normalizer` packages S08 on the exact `max-postiz-editorial-e1:0.15.28`
base. `compose.normalizer.yaml` expects an internal Recept network containing
only S03/S04/S06, authenticated endpoints and ignored local secret files for
the service token and trusted C05 Ed25519 public key. The worker has no
publication transport, database, browser, writable image layer or Docker
socket. Before `jobs.claim`, it fsyncs the stable request ID into a dedicated
volume; after an unknown claim ACK, restart replays that same request ID, as
required by C04. An empty/finally handled claim clears the journal. Active jobs
remain fenced by C03/C04; `finishing` is observed without another completion.
The S08 image was built on VM113 from the exact 0.15.28 E1 base with
`--network=none`; a bounded, offline C07/C05 smoke verified the package version,
portion result, exact ratio map and one next revision. See
[`deployment/e5/README.md`](../deployment/e5/README.md). Full S03/S04/S06 HTTP,
PostgreSQL claims/CAS, translation and complete Compose acceptance remain open.

`artifact_store_service.py` now exposes the existing volume-backed C05 store as
S06 HTTP. It checks the pinned Recept contract digest and provider/caller role
for every operation, maps a SHA-256 token allowlist to bounded storage scopes,
and signs pins with a separately mounted Ed25519 key. Its Dockerfile is pinned
to the exact E1 `0.15.28` image; Compose has no published port and requires the
operator's internal Recept network. The synthetic service test and existing
artifact-store/adapter regressions pass. VM113 exposed a UTC timestamp format
drift in the first cross-container call; code now emits contract-valid `Z` and
contract-schema tests pass. The corrected S06 image was built and repeated on
VM113; an isolated S08 HTTP client uploaded/finalized/pinned/read the exact
rules bundle and verified idempotent repeat. This was not a full C04 job or
C03/S04 workflow. This slice does not issue C14 identities; the local hashed
token file is a development provisioner. S3 backend, retention authorization,
backup/restore, and S03/S04 runtime are still absent.

## Finance profile (E6 groundwork)

[`FINANCE.md`](FINANCE.md) records the provenance, Decimal, freshness, and
conflict gates in `finance_facts.py` and the versioned PostgreSQL store contract
in `finance_store.py`. The tests are offline/synthetic; live database acceptance,
licensed providers, collector, and publication route remain unconnected.

## Trend media (E7 groundwork)

[`TREND_MEDIA.md`](TREND_MEDIA.md) documents the deterministic, versioned
`trend_scoring.py` calculation and append-only `trend_store.py` persistence.
Synthetic tests cover coverage/confidence, regional/source scope, instance
separation, idempotency, immutable history, exact-policy score receipts and
replay integrity. `trend_selection.py` filters verified score receipts by
profile limits, diversity and cooldown; `record_selection()` saves selection
history with operation-ID idempotency so repeated commands reconcile to the
same receipt. PostgreSQL acceptance requires an isolated trend test DSN and
remains unrun; approved providers, live observations, licensed image collection,
generation and media QA are still open.

### E6 historical batch preview

`finance_preview.build_finance_historical_preview` accepts a digest-validated
`finance-fact-batch-v2` for one exact instance and reuses the finance Decimal
renderer. It permits only `availability=historical`, binds exact batch/policy
and source rights/content evidence into a review receipt, and always returns
`publishable=false`. It creates no DB row, provider request, approval, Postiz
mutation or transport action. This is an offline preview slice, not E6 runtime
acceptance; live source/licensing and PostgreSQL store acceptance remain pending.

The v2 batch commits its per-instance source-policy ID/revision/SHA into its own
canonical digest. Both importer and preview load the exact pinned
`finance-source-policy-v1` (`finance-source-policy.schema.json`) from a separate read-only directory, verify its
canonical SHA and match each fact's exact URL (or period-bound path template),
publisher, rights-evidence hash, metric, instrument, currency and availability
before database access.
The checked-in `examples/finance-source-policy.disabled.json` is intentionally
empty; until a provider and its terms are separately approved, it rejects all
facts. Legacy v1 batches remain parseable for offline compatibility but cannot
enter the runtime importer or preview because they do not bind a source policy.

The finance deployment keeps schema migration, import and preview identities
separate. Create the per-instance internal DB network first and attach only that
instance's dedicated PostgreSQL endpoint/cluster; do not share the DB network or
cluster across profiles. Its database must be dedicated to the
`EDITORIAL_INSTANCE_ID`. Apply schema v4 explicitly
with the owner-only migration secret, then import using the writer DSN. Preview
uses a distinct SELECT-only login:

```sh
docker compose -f compose.finance-ingest.yaml build finance-schema finance-ingest
docker compose -f compose.finance-ingest.yaml run --rm finance-schema
docker compose -f compose.finance-ingest.yaml run --rm finance-ingest
docker compose -f compose.finance-ingest.yaml run --rm finance-preview
```

The schema command creates a single immutable instance binding and restrictive
RLS on facts, conflicts and the append-only batch receipt ledger. It migrates only
an exact recognized schema v3 DDL digest additively; unknown DDL and v1/v2 stop
without mutation. The writer login is instance-specific and has
SELECT/INSERT only; the preview login has SELECT only. Neither runtime service
receives the migration DSN. The importer checks database binding and `session_user`
before processing. Existing v1 databases are rejected rather than upgraded
implicitly; prepare and review an explicit migration before using them.
The DB administrator must pre-provision the two LOGIN roles using the exact
slug-derived names (`finance_ingest_<instance>` and `finance_view_<instance>`,
with hyphens replaced by underscores), with no role membership, ownership,
superuser, `CREATEROLE`, `CREATEDB`, replication or `BYPASSRLS` privileges.
The schema command rejects ownership anywhere in PostgreSQL and explicit ACLs
outside the narrow allowlist before granting table access; the allowlist is
checked again on later provisioning runs. It also checks privileges inherited
from PUBLIC, allowing only CONNECT/TEMPORARY on the current database and USAGE
on the default `public` schema, and includes implicit PUBLIC EXECUTE defaults
for user functions; both finance functions revoke that default. The binding-function grant is limited to the exact
`bound_instance_id()` signature.

Only the `finance-ingest` service gets D11 runtime admission secrets and a
read-only signed policy/snapshot directory. Both importer and preview receive a
separate read-only finance source-policy mount and exact
`EDITORIAL_FINANCE_SOURCE_POLICY_SHA256` deployment pin. Each new batch verifies
its canonical digest, instance and source-policy binding, checks for an exact
committed replay, then evaluates
`new_collection` before any fact write. The bounded receipt, batch digest, fact
count and result counts commit atomically with the facts in schema-v4
`editorial_finance.ingest_batches`. A repeat returns the saved outcome without
rerunning admission or appending facts. `finance-preview` remains read-only and
does not require capacity admission. Unset/disabled decisions and malformed saved
receipts fail closed. Synthetic fixtures are local test inputs only, never runtime
budgets.

The JSON result includes the input batch hash and source evidence for all committed
observations of the same financial quantities in this instance. Conflicting values
from later imports appear together in the review. An uncommitted or changed input
fact prevents rendering. The reader checks up to 1,000 related facts in one
PostgreSQL snapshot and rejects larger groups. Store redirected review output in
an ignored local file.

Для новостей финансовой редакции используется тот же контейнер сбора, что и
для новостного профиля. Укажите собственные instance ID, БД и том исходников.
После сбора эта команда возвращает редакционную сводку до 20 свежих событий:

```sh
docker compose -f compose.news-poll-worker.yaml run --rm news-poll-worker --event-digest
```

Срок свежести берётся из настроек профиля. Для каждого события выводится одна
ссылка на наблюдение, которое прошло проверку права на сводку и относится к
по-прежнему разрешённому источнику. Числовые факты и конфликты между значениями
проверяются отдельной командой `finance-preview` с read-only DSN.

### Оценка тренда по зарегистрированному профилю

Контейнер `trend-score` читает активную ревизию конфигурации из реестра и наблюдения
из отдельной БД экземпляра. Подключите приватные сети обеих БД, передайте пути к
файлам DSN через Compose и выдайте пользователю реестра только чтение строк
этого экземпляра. Для сборки укажите проверенный образ агента 0.15.28 в
`EDITORIAL_BASE`. Пример параметров для `profile_options`:

```json
{
  "trend_score_version": "2",
  "trend_window_kind": "rolling_hour",
  "region": "global",
  "ttl_seconds": 300,
  "min_independent_sources": 3,
  "min_regions": 2,
  "weights": {"level": "0.35", "growth": "0.35", "freshness": "0.15", "relevance": "0.15"}
}
```

Из каталога `profiles/` создайте журнал в выделенной БД, рассчитайте оценку по
точной ревизии и воспроизведите её по идентификатору из ответа:

```sh
docker compose -f compose.trend-score.yaml run --rm trend-score init
docker compose -f compose.trend-score.yaml run --rm trend-score score --revision "$REVISION" --topic "$TOPIC_ID" --language en --cutoff "$WINDOW_END"
docker compose -f compose.trend-score.yaml run --rm trend-score replay --snapshot-id "$SNAPSHOT_ID"
```

`WINDOW_END` — момент с часовым поясом, общий для всех измерений. Значение
`rolling_hour` охватывает предыдущие 60 минут, а `today` — часть текущего
дня с полуночи в часовом поясе профиля. При пустом окне команда возвращает
`insufficient_evidence`. При более чем 10 000 наблюдений в окне расчёт
останавливается, чтобы выборка не исказила оценку. Сохранённая квитанция
связывает версию профиля, измерения и параметры расчёта. Публикация и
генерация медиа запускаются отдельными службами.

Параметры автоматического отбора тем задаются в той же ревизии профиля,
в `profile_options.selection`. Например:

```json
{"max_topics": 2, "max_score_age_seconds": 300, "cooldown_seconds": 3600,
 "min_score": "0.5", "min_confidence": "0.6", "max_per_category": 1,
 "topic_categories": {"topic-ai": "science", "topic-film": "culture"}}
```

Передайте оценки сравниваемых тем из одного окна. Повторяйте `--snapshot-id` для
каждой оценки. Идентификатор операции должен сохраняться при потере ответа.
Одновременные вызовы с тем же идентификатором и теми же входами возвращают одну
квитанцию. Время первого отбора фиксирует PostgreSQL. Для просмотра исторического
результата после изменения профиля используйте `replay-selection`.

```sh
docker compose -f compose.trend-score.yaml run --rm trend-score select --revision "$REVISION" --language en --cutoff "$WINDOW_END" --operation "$OPERATION_ID" --snapshot-id "$SNAPSHOT_ID"
docker compose -f compose.trend-score.yaml run --rm trend-score replay-selection --selection-id "$SELECTION_ID"
```

В квитанции перечислены выбранные темы и причины отсева остальных кандидатов.
Переход на новый календарный день или истечение срока окна исключает оценку
из нового отбора, даже если сам расчёт выполнен недавно.

Для сбора лент экземпляром trend-media используйте существующий
`compose.news-poll-worker.yaml` с его собственной БД наблюдений и томом сырых
ответов. Зарегистрируйте источники в профиле и отдельно активируйте опрос
нужных source ID. Работник проверяет право на использование, язык, свежесть и
фильтры темы, сохраняет исходные байты и продвигает курсор. Запись статьи в
журнал ленты сама по себе не является измерением популярности.

Тот же сборщик поддерживает ленты рецептов. Их записи с сохранённым исходником
передаются на отдельную проверку прав на перевод и нормализацию рецепта C03.
В S07 текущий `recipe-jsonld-v2` также извлекает до 50 HTTPS-ссылок из Schema.org
`image` без сетевого запроса. C02 preview отражает их в `candidate.media` как
неподтверждённые `PrepSourceMedia`; `Recipe.media` остаётся пустым, права и готовность не
подтверждаются. Старые извлечения можно точно воспроизвести через v1 parser.
Для каждого экземпляра задаются собственные БД наблюдений, том C05 и активация опроса.

Новостная редакция может открыть предварительный просмотр конкретной записи
по ID из `--event-digest` и текущей ревизии профиля:

```sh
docker compose -f compose.news-poll-worker.yaml run --rm news-poll-worker --preview-observation "$OBSERVATION_ID" --revision "$REVISION"
```

Команда возвращает заголовок, ссылку и сведения о происхождении материала.
Проверяются результат единственного успешного опроса, хеши сырых страниц,
актуальные права на сводку, тема и свежесть. Для источника с закреплённой
лицензией требуется снимок её условий в том же опросе. Данные старой записи
без однозначного подтверждения опроса либо событие с ожидающим обновлением
не подходят для предварительного просмотра. Команда доступна в режиме
`paused` и оставляет очереди подготовки и доставки без новых заданий.

Пяти-профильный source inventory:
[`storage-data-registry.synthetic.json`](storage-data-registry.synthetic.json),
контракт: [`storage-data-registry.schema.json`](storage-data-registry.schema.json).
Он намеренно частичный: исходные декларации не доказывают runtime presence. Во
всех классах сохраняются ключи дедупликации и защищённые состояния; архив,
истечение, byte/time budgets не включены. Пробелы блокируют production retention
policy до read-only замеров каждого экземпляра и shared volume.

Registry records exact Compose source/volume keys and container targets. A Compose
project prefix alone does not prove physical per-instance or shared-volume identity.
Finance batch input is tracked separately from durable facts; unresolved volume IDs
and host paths remain production-policy blockers.

The storage registry separates read-only E2 weights/configuration, writable MADLAD
runtime state, and the optional E7 Comfy model root and output volume. Both E7
entries are `fixture_only` for one isolated image test, not a production Trend Media
store or proof of shared consumers. The writable output has no implicit cleanup
policy. Compose bindings do not prove host paths, device separation, runtime file
hashes, bytes or inode use. Model mount entries record and test exact read-only/
read-write mode and case-sensitive paths; duplicate locations are rejected by schema.


#### E3 fresh Postiz UI build check (historical 2.25.1) — 28 November 2026

The local fresh-build path pins upstream Postiz 2.25.1 by immutable image digest,
checks source and adapter manifests, rebuilds native backend/orchestrator/frontend,
and does not reuse an older compiled Postiz image. The profile page is included in
the native frontend build. The local Node build/UI/startup suite passed 145 tests.
`build-production-image.cjs --check` returned `image_built=false`,
`upstream_source_checked=false`, and `runtime_verified=false`; no Docker image or VM
was started. Full VM113 profile create/edit/read-back in the browser remains open.
This source pin was superseded for new builds by the security-updated 2.26.0
candidate documented in `deployment/e3/README.md`; the historical 2.25.1 runtime
receipt is not its acceptance.

#### D11 runtime storage admission for Trend Media

The shared admission directory is a separate, real directory on its pinned
storage mount, owned by the exact publisher/consumer service UID with mode
`0700`. Before any `.snapshot.lock` open/create, both publisher and consumer
must verify the full path from the configured trusted boundary, reject symlink
traversal or untrusted-writable parents, and compare the directory and
mount/device identity with the deployment pin. A failed or changed check blocks
before lock side effects. The lock itself remains a regular `0600` file owned by
that UID. This is a required contract, not evidence that the present runtime
implements or passes it. The directory/path entry is separate from the storage
component inventory and never replaces the required C05 checkpoint component.

Every Compose consumer with `EDITORIAL_STORAGE_ADMISSION_MODE=required` also
requires deployment-provisioned `STORAGE_ADMISSION_DEVICE` (`major:minor`),
`STORAGE_ADMISSION_MOUNT_ROOT` (decoded mountinfo root), and
`STORAGE_ADMISSION_DIRECTORY_INODE` pins. The checks run before input reads and
after flock. Admission directory, lock, and policy/snapshot/readiness files
must resolve to the same current mount ID; the mount ID itself is dynamic and
is not reused as a reboot-stable pin. Pin drift requires explicit operator
review and repinning. All admission bind mounts use `create_host_path: false`.

The production Compose image and video workers require runtime storage admission
before their durable ComfyUI submit claim. Compose sets
`EDITORIAL_STORAGE_ADMISSION_MODE=required`,
pins the exact policy bytes, provisions separate trusted policy/observer public
keys, and mounts each instance's policy/snapshot directory read-only. A blocked
decision leaves the job in `prepared`; an allowed or warning receipt is attached
to the immutable submit-claim event before ComfyUI is called. Unknown-result
reconciliation and polling remain available. All admitted claims use an
instance-scoped PostgreSQL transaction lock under `READ COMMITTED`. Only `warning`
limits active generation to one; `submitting`, `submit_unknown`, `submitted` and
`running` consume the allowance until reconciliation/completion. Local synthetic
tests cover both
workers; Docker/PostgreSQL runtime acceptance is still pending and no D12 evidence
or production policy is supplied by these fixtures. The shared adapter's unset-mode
compatibility result is rejected by both generation runners; tests inject a bounded
synthetic receipt, and unset mode must not be used in production.

#### D11 runtime storage admission for Recipe claims

The S04 `job-api` Compose deployment runs in `required` mode and mounts the signed
policy/snapshot inputs read-only with the exact policy hash pin and two trusted
public verification keys. New Recipe jobs are admitted after queue selection but
before `claim_request`, `accepted → activating`, and S03 bind. The receipt is stored
with the durable request and returned unchanged during claim replay. A blocked job
stays accepted. Under `warning`, S04 serializes claims per instance and allows no
new claim while any Recipe job is active; the check and durable reservation share
the database transaction. Existing claims and reads bypass the capacity gate.
Unit tests cover blocked, warning-cap, unset-mode rejection, and replay behavior.
PostgreSQL migration, Docker Compose, and VM113 runtime acceptance remain open; no
runtime policy is approved by synthetic fixtures. S04 rejects an unset/legacy
`disabled` adapter decision, so running the service outside its required Compose
configuration cannot create a claim without a valid receipt.

#### NEWS D12 metrics observer end-to-end fixture

`test_news_metrics_observer_e2e.py` is an opt-in loopback PostgreSQL integration
that provisions the control `metrics_{instance}` role and NEWS `nmetrics_{instance}`
role, runs the real read-only NEWS probe, and passes its output through
`application_metrics_observer.observe`. It is skipped by default. Run only on a
dedicated disposable POSIX PostgreSQL cluster after the active D12 window, with
the two exact database markers, loopback superuser DSN files, and explicit
`EDITORIAL_D12_NEWS_METRICS_E2E_DISPOSABLE` opt-in documented in
[`deployment/e8/README.md`](../deployment/e8/README.md). The test writes one
synthetic poll-state row and removes it by exact instance/source key; it drops
only random-marker/OID-matched roles and its marked synthetic NEWS database.
Immutable synthetic profile and activation audit entries stay in the disposable
control DB. It verifies that statement/password-bearing SQL cannot be logged by
the configured PostgreSQL statement/error/parameter settings and refuses any
shared/session/local preload libraries before role provisioning. Neither skip nor
local success is VM113 or production acceptance.

#### D11 class metrics through read-only scan binds

For `storage-component-layout-v2`, a class path may be mapped through a
component's `scan_mount` only when that bind includes an exact `policy_root`
and `read_only: true`. `policy_root` is the original absolute path named by
the signed storage policy; a reference at or below it maps by the same relative
suffix under the component scan path. The collector config hash in the signed
policy pins these aliases. The bind and owning `volume_id` are independently
verified, must use the same device, and the kernel mount options must include
`ro`. Missing, ambiguous, or mismatched mappings fail before PostgreSQL or
directory metrics are queried. Inode dedup remains within each class. Layout
v1 retains its existing direct-volume path behavior. The owner capacity volume
is measured once in the normal volume collector; scan aliases do not add a
capacity-volume record. These checks do not claim class-metric acceptance on
VM113 or production deployment.

#### Offline owner-generation pair issuer

`storage_owner_generation_issuer.py` accepts a separately pinned request through
`reserve_owner_generation_pair`, durably reserving its exact source/restored
payloads and both sequence slots before a signer can run. The caller must retain
the returned ledger-head digest outside this SQLite file before calling
`commit_reserved_owner_generation_pair`. Commit signs only the reserved canonical
payloads, derives the restored receipt's source link from the signed source,
verifies the pair with `storage_owner_generation.verify_owner_generation_pair`,
and stores the exact byte-stable result. Reusing the request ID with changed
inputs, sequences, or pins fails; exact retries return the stored result. The
ledger permits only one outstanding reservation globally; a different request
is rejected in the same writer transaction until the exact pending ID is
committed and its head is retained. This avoids advancing the ledger past a
pending signing request.
high-water scope is global to `(authority_key_id, instance_id, profile)`, across
fence/checkpoint changes. The fixed ledger directory must be pre-provisioned
outside VM113 and restore payloads with root-only permissions. SQLite and the
head digest are rollbackable if their independent off-host pin is lost; this
issuer does not authenticate pin provenance, prove isolated restore, or admit
runtime. Returned status remains `verified_not_authorized`.

Public head reads and structural checks use one SQLite read snapshot. The
global pending reservation must still match the recomputed head before replay
or signing. Issued results retain their byte-stable replay behavior.

#### Offline checkpoint boundary issuer

`storage_checkpoint_boundary_issue.py` issues the existing signed
`storage-checkpoint-boundary-v1` plus a separately signed
`storage-checkpoint-boundary-issuance-v1` companion. Before signing, it checks
the exact pinned capture-evidence-v2 bytes, caller-pinned writer-roster bytes,
component-set digest, instance/profile/checkpoint/fence, per-component
quiescence rows, complete backup/restore receipts and archive artifacts, and
the independently keyed source/restored owner-generation pair. The companion
binds the raw hashes of the boundary, capture evidence, roster, recovery
receipts, and owner generations, along with their sequence numbers. The
boundary-v1 payload itself remains unchanged for existing verifiers.

The caller must source all expected hashes, IDs, roster, component set, and
fence confirmation from independent trusted inputs. The issuer reports
`trusted_pin_provenance=caller_supplied_unverified` and
`external_writer_exclusion=not_proven`: a cooperative fence ID and capture
checks do not establish that uncooperative writers were absent. This offline
tool does not sign owner-generation receipts, authorize a runtime, deploy, or
establish production readiness. Windows synthetic tests stub the POSIX archive
verifier; the actual artifact read-back integration test is POSIX-only.

## Сверка сводок разных площадок

До создания второго задания NEWS RU проверять короткие сводки RSS и Telegram либо MAX о пожаре в подвале с пострадавшим мужчиной в одном районе в пределах 30 минут. Если первое событие прошло входной отбор, но данных для точного сопоставления недостаточно, сохранить второе наблюдение с решением ambiguous_cluster_review и причиной POSSIBLE_CROSS_PLATFORM_INCIDENT, без нового event_id. Не менять подтверждённые совпадения и историю. Идентификаторы связанных записей возвращаются в плане, отдельная таблица связей не создаётся.
