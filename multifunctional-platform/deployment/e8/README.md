# E8 source bundle

## Последний подтверждённый live статус NEWS RU VM113 — 11 декабря 2026

Read-only worker/PostgreSQL read-back, успешный существующий RSS poll и
ограничения storage admission записываются в
[`VM113_NEWS_RU_PRODUCTION.md`](VM113_NEWS_RU_PRODUCTION.md). Он подтверждает
11 source cursors и одну свежую принятую запись 47news для ранее установленного
образа; он не доказывает прямой guest DNS к 47news, не включает локальную правку
NEWS RU фильтра и не снимает блокировку `new_preparation=bootstrap`.
Прямой guest DNS запрос к `47news.ru` завершался exit 6, тогда как HTTPS с
Proxmox к закреплённому IP прошёл HTTP/TLS-проверку. Исторический read-only
срез 9 декабря в runbook помечен superseded только для данных, которые
перепроверены 11 декабря; остальные значения остаются датированными.
Полная E8/A22-N и production acceptance не пройдены.

### Sequential final-capacity observation coordinator — 10 December 2026

`a22n_final_capacity_observation.py` is a synthetic, non-authorizing adapter
seam. It creates two distinct challenges sequentially, calls the observer
transport once per challenge, and durably consumes each receipt once before
starting the next round. The v3 verifier/replay ledger rejects wrong challenge
bindings, reused receipts/nonces and non-increasing sequence; the coordinator
also checks increasing observation time. Errors are not retried. The injected
consumer is not proof of trust: production must bind directly to the
owner-pinned trust preflight and durable replay ledger. It returns
`executable=false` and never invokes Docker. A failed monotonicity check after
consume may leave the receipt spent. This does not close the gap from final
measurement to create; observer provenance, replay anti-rollback/restore,
writer fencing, atomic Compose/socket handoff, Linux runtime/read-back and the
separate A22-N window remain outstanding.

### Canonical validation of the sequential observation coordinator — 10 December 2026

After the coordinator and its tests were added, `python scripts/check.py` ran
on the exact checkout snapshot `20261210T074850Z-58e9c7d9` and passed all nine
stages: installed wheel 4/4, pytest 8,526 passed / 230 skipped / 0 failed / 0
errors, lint, formatting, both JS checks, browser and diff. The skips cover
Linux/POSIX/cgroup and unavailable Windows symlink capabilities, plus
PostgreSQL tests because `TEST_DATABASE_URL` was not configured. This is a
Windows local check only; it is not PostgreSQL, Linux, VM113, Docker runtime,
observer provenance, or A22-N acceptance.

## Persistent SQLite anchor candidate — 10 December 2026

`PersistentSQLiteAnchor` is a separate, uninstalled candidate backend that
requires an owner-selected SQLite path whose filesystem device differs from
the supplied local-database path; only explicit test mode bypasses this check.
It stores a
singleton head, one pending reservation, and an append-only finalized chain.
Writes use `BEGIN IMMEDIATE`, `synchronous=EXTRA`, and DELETE journaling; reads
validate SQLite integrity, schema, the full chain, pending reservation, and
head consistency. Reservation and finalize replay are idempotent by request
ID and compare both sequence and prior head. Tests use disposable temporary
paths and reopen the database to simulate a process boundary.

No production path, service account, mount, installer, or executor integration
is defined. The local device check is not deployment acceptance and does not
prove Linux permissions, filesystem flush semantics,
OMV backup/restore, or power-loss behavior are correct. Those require a
separate operational acceptance before any production use.

## Synthetic anchor hash-chain hardening — 10 December 2026

Each local receipt now hashes sequence, stable request ID, payload digest, and
the previous chain head. The fake external anchor reserves and finalizes that
chain hash, and reconciliation recomputes every link before comparing the
external head. Sequence values reject booleans. Payload digests are not globally
unique: distinct request IDs may carry identical payloads; request ID and chain
uniqueness provide replay identity without treating equal content as a replay.
This remains a synthetic-only protocol model, not production anti-rollback.

## Synthetic external monotonic anchor protocol — 10 December 2026

`external_monotonic_anchor.py` is an isolated protocol model for reservation,
local durable receipt, then external head finalization. Its only anchor is an
in-memory synthetic test double; the module is not imported by the create
executor, authorization allowlist, or production entrypoints. Read-only
reconciliation uses the stable request ID after a lost acknowledgement and
never repairs or advances either side. Resuming the same request can finalize
an already durable local receipt idempotently. A local snapshot below the
external head, a gap, disagreement, unavailable/corrupt anchor, or local
corruption fails closed. This is protocol regression evidence only: there is
no real external service, anti-rollback deployment, signing, or production
authorization acceptance.

## Nonce-bound Docker network receipt v3 — 9 December 2026

The append-only `a22n_capacity_receipt_v3.py` contract and
`a22n-capacity-receipt-v3.schema.json` add an exact logical-network-name to
Docker network ID mapping under the signed Docker daemon identity. Network IDs
are lowercase 64-character Docker IDs; mappings are bounded to 32 entries and
must match the independently supplied owner-pinned mapping exactly. The v2
schema, signer, and verifier remain unchanged. The v3 helpers are pure: they do
not collect Docker state, authenticate pins, persist replay state, or authorize
or create containers. Focused synthetic tests cover round-trip verification,
missing/extra/drifted IDs, signature coverage, freshness, replays, unknown
fields, and input bounds. This does not close the observer transport or final
capacity/create gate.

## VM113 read-only refresh — 9 December 2026, 13:46 MSK

The current Proxmox node `10.20.30.142` accepted root SSH and QGA read-only
commands. The host reported `proxmox-ve: 9.2.0`; VM113 is running and VM112 is
stopped. VM113's PVE config name is `max-postiz-cas-clone`, while the guest
hostname is `max-postiz-editorial`; reconcile this identity before treating the
guest as the final production target. Configured resources are 2 CPU cores and
15 GiB RAM; QGA exec succeeded.

The guest reported 15,345,532 kB total RAM, 11,484,696 kB available, and
3,380,972 kB free swap of 4,194,300 kB. Memory PSI some/full `avg10/60/300`
was 0.00/0.00/0.00. The cumulative `/proc/vmstat` counters were `pswpin=224875`,
`pswpout=3519986`, and `oom_kill=3`; the cause and container identities for the
three OOM kills remain unresolved.

Read-only `df -B1` showed root `/` at 96% with 5,232,627,712 B available;
`/srv/editorial-containers` at 75% with 40,261,603,328 B available;
`/srv/max-postiz-e1` at 85% with 7,915,945,984 B available; and
`/srv/news-ru-checkpoint-archive` at 1% with 7,901,827,072 B available. These
are point-in-time filesystem readings, not a storage-admission receipt.
Inode use was 18% on `/`, 11% on `/srv/editorial-containers`, 5% on
`/srv/max-postiz-e1`, and 1% on `/srv/news-ru-checkpoint-archive`.

The existing Postiz/profile API/database containers remained running. A
read-only Docker-name filter found no `poll`, `prepare`, `opencode`, `llama`,
`model`, or `gateway` container, so this check does not show a live RSS poller,
NEWS preparation worker, or model gateway. No fresh RSS row was queried from
PostgreSQL. The Docker stacks were not changed, no build/start was performed,
and no external send occurred. A22-N is not accepted; the create executor still
fails closed without its trusted capacity-observer exchange adapter. The root
filesystem is nearly full, so any future staging/build must first establish
its actual target mount and available capacity.

## Pure nonce-bound receipt signer — 9 December 2026

`a22n_capacity_receipt_signer.py` builds a canonical Ed25519 receipt from a
bounded, immutable snapshot of an already-collected observation and a fresh
VM113 challenge. It validates challenge freshness and policy/plan/runtime
bindings, UTC observation time, VM/Docker/filesystem field shapes, per-field
and aggregate byte limits, and the final 64 KiB receipt ceiling before signing.
It accepts an explicit in-memory `Ed25519PrivateKey`; it does not load or
discover keys, collect or authenticate the sample, persist sequence/nonce/digest
replay state, provide transport, or authorize Docker.

Security review found and the implementation fixed mutable nested-path and
unbounded-list snapshot races before acceptance; regressions exercise list/map
growth, post-snapshot mutation, byte/count caps, and consumer replay checks.
Signer + challenge + replay tests passed 100 cases with one Windows-only skip;
Ruff check/format and `git diff --check` passed. The larger E8-focused suite also
passed 177 cases with four platform-specific skips. This helper is not wired to
`a22n_create_executor.py`: `CAPACITY_OBSERVER_EXCHANGE` remains unset, the
execution allowlist remains empty, and A22-N/create remain fail-closed. A trusted
external observer, owner-enrolled key, durable replay store, transport, Linux
durability and runtime acceptance are still required.

## Paired NEWS/control-plane Compose contract — 9 December 2026

`news_compose_topology.py` renders the current 0.15.28 profile-plan outputs
through `profiles/instance_plan.render_control_plane_compose` and
`render_instance_compose`, then validates the two project documents separately.
The checked-in
[`news-control-plane-compose-manifest.json`](news-control-plane-compose-manifest.json)
binds the source/profile hashes and deterministic UTF-8 output hashes. Reproduce
the files and manifest with:

```powershell
python multifunctional-platform/deployment/e8/news_compose_topology.py `
  --output-dir data/check-runs/e8-news-compose-topology
```

The control project has exactly `platform-image-check`,
`profile-control-postgres`, and `profile-control-init`; it owns one
`internal: true` network. The paused NEWS base instance has exactly `postgres`,
`editorial-db-init`, and `profile-api`; it references the same named control
network as `external: true`, and only `profile-api` joins it. The validator
checks full service/network membership, network privacy, no published ports or
host networking, and no undeclared host paths. Its fixture image references are
synthetic immutable digests. It does not invoke Docker/Compose or create
resources.

The validator also requires the rendered service-field values, exact per-service
mount and secret inventories, exact tmpfs declarations, volume-driver options,
and network attachment objects. Host-root/Docker-socket binds, `volumes_from`,
host namespace modes, extra config/secret sources, build/runtime overrides,
aliases, and static addresses are rejected. Rendering occurs in a fresh
`sys.executable -I` subprocess from captured bytes copied into a private
temporary source tree. Imported renderer/validator modules and the profile
schema must resolve inside that tree. The parent verifies source/template
hashes against the captured bytes and independently recomputes artifact and
manifest hashes before returning a receipt. Python `-I`, the reduced child
environment and temporary tree constrain imports and inputs; they do not form
an OS or network sandbox. The child still runs with the caller's OS privileges,
so this offline renderer is for reviewed, pinned project source only.

All host binds in the generated pair use long syntax with
`bind.create_host_path: false`, including profile configuration and instance
data. The validator rejects mounts with `create_host_path: true` or omitted. Thus a
missing expected bind source fails closed instead of being silently created on
the host root filesystem. This offline assertion does not verify a live mount
identity or prove that the configured path is on the intended volume.

This is the generic paused profile/control-plane base topology produced by
`instance_plan`; it does not include NEWS poll/prepare, model services, sender,
external-owner identity, effective Docker endpoints, or production pins. It
replaces the old combined-file `external=true/internal=true` diagnostic with a
valid pair of separate documents; the old 18-service render remains a historical
single-project fixture only. Runtime ownership, egress, storage admission,
A22-N and production acceptance remain fail-closed and unverified.

The current targeted E8 regression suite passed **102 tests, 0 failed, 0 skipped**
in 13.16 s. Captured interval: 08:16:21.3340173–08:16:35.5935989 Europe/Moscow.
See `data/check-runs/e8-bind-mount-coverage-20261209/receipt.json`, `junit.xml`,
and `tests.log`. The tests cover all 11 generated host-bind slots, rejecting
`create_host_path: true`, absent bind options, and short configuration bind
syntax. Earlier summaries recorded 66 tests as both 10.61 s and 10.85 s; no
common receipt was located to establish whether those were separate executions,
so that historical discrepancy remains unresolved. The earlier full canonical
result cited in historical sections below predates this hardening. The later
full check of the hardened code is recorded in “Full canonical check of hardened
E8 code” below. No Docker resources or VM settings changed.

## Full canonical check of hardened E8 code — 9 December 2026

`python scripts/check.py --pytest-basetemp-root C:/Codex/check-pytest-temp-20261209-e8-bind-hardening-full2 --test-timeout 21600`
completed with exit code 0 on Python 3.12.0 and package 0.15.28. All nine
canonical stages passed, including installed-wheel checks (4/4), lint,
configured formatting, both JavaScript interfaces, isolated browser, pytest,
and `git diff --check`. Pytest collected 8,756 tests: **8,526 passed, 0 failed,
0 errors, 230 skipped**. Report: `data/check-runs/20261209T052102Z-c013b494/report.json`.

The skipped tests require PostgreSQL (`TEST_DATABASE_URL` was not configured),
Linux/POSIX behavior, or Windows symlink privileges unavailable to this test
token. This is a Windows local-code check only: it does not establish Linux
runtime, Docker/VM acceptance, live RSS collection/database read-back, external
services, delivery, storage admission, or A22-N. No VM, Docker runtime, or live
service was changed.

## Read-only Proxmox UI snapshot of VM113 — 9 December 2026, 01:34 Europe/Moscow

The authenticated PVE UI at `10.20.30.142:8006` displayed PVE 9.2.32 and VM113
`max-postiz-cas-clone` as running, with 15 GiB configured RAM, 2 vCPU, disks
120/160/50/8 GiB, and `net0` on `vmbr113`. VM112 appeared stopped. This is a
read-only hypervisor UI observation only; it does not report guest
`MemAvailable`/PSI/OOM, mounted filesystem identity/free bytes, Docker state,
guest routes/egress, source collection, or model workload capacity. It is not a
fresh capacity receipt, a network-policy approval, or A22-N acceptance. No VM,
network, Docker, service, or guest state was changed.

## NEWS RU на VM113 — проверки 6 декабря 2026

В отдельном синтетическом прогоне для Санкт-Петербурга и Ленинградской
области классификация, подготовка и независимое ревью завершились. У всех
четырёх утверждений подтверждены фрагменты черновика и точные цитаты, ссылка
на источник совпала, исходник целиком не перепечатан. Hard gate
`LENGTH_EXCEEDED` оставил ревизию 1 в `review_required`, поэтому сценарий
остановился до синтетической доставки. Временная сеть удалена, реальных
отправок не было. Редактирование этой ревизии и повтор её модельного запроса
не выполнялись. Квитанция в
`data/check-runs/news-ru-vm113-spb-long-source-live.json`.

Синтетический Hub для этого прогона использовал 360 символов на весь текст со
ссылкой. В боевом `instance-config/TOPIC.md` VM113 при проверке 6 декабря у
канала `main` зафиксировано 3500 символов. Значения проверяются от конфигурации
конкретного экземпляра. Результат прогона относится к синтетическому лимиту.

Изолированный образ подготовки v3 собран на VM113 без доступа сборщика к
сети из базового образа 0.15.28. В контейнере проверены версия пакета и SHA-256
компонентов редактора, повторной сверки и трёх версий промпта черновика.
Квитанция в `data/check-runs/news-ru-vm113-segments-v3-build-result.json`.
На этом образе начат отдельный синтетический прогон с новым материалом о
библиотеке Санкт-Петербурга. На момент записи подтверждён запуск обработчика.

На одноразовой PostgreSQL 16.15 прошёл 91 целевой тест текущего кода 0.15.28
без пропусков. Проверены обработчик, захват заданий, редактор и проекция
черновиков, включая v3. Кластер остановлен. Отчёт JUnit в
`data/check-runs/news-ru-segments-v3-postgres-20261206-disposable.xml`.

Полный локальный набор тестов каталога E8 на том же снимке завершился:
1038 passed, 37 skipped. Причины пропусков включают функции Linux, права на
создание символических ссылок в Windows и отдельные базы и сервисы.
Отчёт в `data/check-runs/news-draft-v3-e8.xml`.

Сквозной прогон v3 завершился `NEWS_RU_DRAFT_BUDGET_EXCEEDED` после
получения ответа редактора, до независимой проверки. Квитанция подтверждает
наличие ответа на этапе чтения журнала, но не содержит длин сегментов.
Ревизия для доставки не создана, синтетических и реальных отправок не было.
Статус в `data/check-runs/news-ru-vm113-spb-v3-live.json`.

V4 предлагает модели одну короткую фразу об основном факте. Предел фразы
вычисляется из общего лимита за вычетом точной ссылки и разделителя и
дополнительно ограничен 180 символами. При невозможности кратко передать
важное условие сценарий переводит материал на рассмотрение. Доказательство
формируется из той же фразы и точной цитаты. Независимое ревью и прежние
правила повторной сверки v1–v3 сохранены. 62 целевых теста и проверки
манифеста прошли локально. Сквозная доставка v4 ещё не подтверждена.

Изолированный образ v4 собран на VM113 из закреплённой базы 0.15.28.
В контейнере сверены хеши всех четырёх промптов подготовки, промпта ревью
и кода проекции. На новом образе начат отдельный прогон синтетического
материала о выставке в Санкт-Петербурге. Квитанции сборки и запуска:
`news-ru-vm113-segments-v4-build-result.json` и
`news-ru-vm113-spb-v4-job.json` в `data/check-runs`.

Сквозной прогон v4 завершился успешно. Региональный материал прошёл
классификацию, подготовку и независимое ревью. Точная ссылка и цитата для
единственного утверждения подтверждены. Ревизия 1
`2c9543a76d1ee0ca961a22c3624ab0b435cec68d3dd27ab2915aaed006907f3c`
дала по одной подтверждённой доставке в синтетические MAX и Telegram.
Оба чтения вернули одинаковый SHA тела, повтор не создал попыток.
Вызовов перевода и реальных отправок не было, тестовая сеть удалена.
Квитанция в `data/check-runs/news-ru-vm113-spb-v4-live.json`.

Общая проверка `scripts/check.py`, начатая 6 декабря в 08:24 МСК на
предыдущем снимке 0.15.28, завершилась успешно. Прошли 8471 тест,
216 пропущены по ограничениям Windows и отсутствию отдельных PostgreSQL.
Отчёт `data/check-runs/20261206T052425Z-586f2f1f/report.json` охватывает
только снимок той проверки. Поздние изменения NEWS RU и Postiz требуют
подтверждения на своих снимках.

Предпусковая сводка A22-N хранится в
`data/check-runs/news-ru-vm113-a22n-unsigned-evidence-index.json`.
Проверены 18 сервисов и 13 идентификаторов образов, приватная сеть управления,
повторяемость `compose config` и SHA-256 весов Qwen и Ministral. Три замера
часов через QGA уложились в 1 с с учётом задержки. На опубликованном коммите
`c073a19` прошли 38 предпусковых Linux-тестов на VM113. Контрольный
проект `a22n-vm113-news-audit` остаётся пустым.

Отдельный синтетический RPC-тест запустил точные образы OpenCode, шлюза,
маршрутизатора и клиента подготовки из кандидата. Старый сценарий теста
использовал разные пути сессии у клиента и сервера. После выравнивания
под `/srv/editorial/data/opencode-session` Qwen и Ministral независимо
вернули `RU_CONFIRMED` за 58,06 и 64,58 с. Временные контейнеры и сети
удалены, OOM не было, внешние порты закрыты. Квитанция в
`data/check-runs/news-ru-vm113-current-opencode-rpc-inference.json`.
Эта проверка завершилась до подготовки черновика и доставки.

В отдельном тесте со штатным таймаутом OpenCode 900 с модель подготовила
русский синтетический черновик с датой 6 декабря, а Ministral вернул
`verified=true` для того же хеша черновика. Повтор штатной детерминированной
проверки с точной ссылкой из подготовленного тестового источника вернул
`MISSING_SOURCE_LINK` и `CLAIM_NOT_IN_BODY`. В первоначальном запросе модели
не была задана эта ссылка. Результат сохранён в
`data/check-runs/news-ru-vm113-rpc-draft-quality-replay.json`, допуска
и доставки не было.

На новом синтетическом материале с точной ссылкой штатный редактор
0.15.28 подготовил черновик, а Ministral подтвердил тот же хеш текста.
`validate_draft` вернул пустой список причин отказа. Квитанция в
`data/check-runs/news-ru-vm113-current-rpc-source-bound-result.json`.
Этот черновик не сохранялся как ревизия Hub. Проверка не включала доставку
или 72-часовое окно.

Для NEWS RU добавлено отдельное writer guidance: каждый `claims[].text` должен
совпадать с точной непрерывной подстрокой `body`, а URL и ID должны относиться к
единственному материалу. Детерминированный `CLAIM_NOT_IN_BODY` не ослаблялся.
Локальные regressions прошли; VM113 candidate image собран с новым prompt
SHA-256 `fcfb5348…` и model-editor SHA-256 `3264eb60…`. Повторный синтетический
сквозной прогон ещё выполняется. E9 остаётся закрытым: требуется отдельно
одобрить immutable image/build receipt, связанный с exact prompt SHA; текущий
кандидатный manifest сам по себе такого разрешения не даёт.

### Follow-up: reprint guard — 6 декабря 2026

На синтетической NEWS RU ревизии новая проверка дословных утверждений прошла,
но независимый deterministic guard обнаружил `NEWS_SOURCE_REPRINTED` и оставил
материал в `review_required`. Guard сравнивает всю последовательность слов
источника с последовательностью слов в `body` после NFKC/casefold; он не
ослаблялся. Writer prompt уточнён: короткое самостоятельное резюме своими
словами, `claims[].text` остаётся точной подстрокой этого резюме, а `quote` —
короткое точное доказательство только в поле claim. Новый prompt SHA-256:
`013c76bfff09aaa8addbaafa7958d8ed21fa7c606e187aecf50c069b0cc25f78`.
Предыдущий candidate image содержал прежний prompt hash. Build receipt
`data/check-runs/news-ru-vm113-paraphrase-build-result.json` подтверждает
через QGA новый изолированный image на VM113 с агентом 0.15.28; одиночная
повторная синтетическая E2E ещё выполняется. Это не production acceptance и
не E9 authorization. Ни историческая ревизия, ни отправки не менялись.

После правки промпта отдельный локальный прогон полных модулей
`test_news_model_editor.py`, `test_news_prepare_runner.py` и
`test_news_full_merge_inventory.py` завершился с 74 passed и 1 skipped.
Единственный skip — claims PostgreSQL тест без изолированной тестовой БД.
Сквозной VM113 результат всё ещё ожидается; этот локальный прогон его не заменяет.

Перед запуском нужны утверждённые подписи допуска и хранилища и свежая
проба выделенного наблюдателя OMV. Последняя проба выделенного наблюдателя
завершилась `ssh_auth_denied`. Пробный журнал OMV относится к предыдущей
загрузке VM113. 72-часовое окно ещё не началось.

Восстановление из внехостового зашифрованного архива `89bc794b…`
проверено на отдельных контейнерах. Postiz 2.26.0 открыл профиль через HTTPS
с восстановленными control, NEWS, Postiz, Temporal, Elasticsearch, Redis
и uploads. После перезагрузки страницы совпала ревизия профиля. Профиль
оставался на паузе, адресатов и HTTP-изменений не было. Отдельный проход
из того же архива подтвердил пять PostgreSQL, подпись, права и сохранность
данных C05. Квитанции хранятся в
`data/check-runs/news-ru-vm113-a22n-full-offhost-browser.json` и
`data/check-runs/news-ru-vm113-a22n-joint-offhost-replay.json`.

Образ D11 `max-postiz-storage-governance:0.15.28-126fb6d` собран без сети
из опубликованных исходников. На VM113 он прочитал два тома только для
чтения. Одноразовая цепочка с тестовыми ключами опубликовала снимок после
проверки архива и отозвала готовность после его повреждения. Метрики
приложения и решение об утверждении политики в этой цепочке были
тестовыми. Квитанции находятся в
`data/check-runs/news-ru-vm113-d11-container-volume-usage.json` и
`data/check-runs/news-ru-vm113-d11-signed-fixture.json`.

Неподписанный Compose с 18 сервисами повторно сверялся после перезагрузки
с фактическим Docker socket, boot ID и контрольной сетью VM113. Контейнеры
A22‑N не созданы. Для запуска нужны независимые данные доверия владельца,
подписанные политика и актуальный снимок хранилища, проверенная привязка
внешнего наблюдателя и отдельная часовая репетиция на согласованном
стеке. Короткие синтетические сценарии и восстановление архива не входят
в непрерывное 72‑часовое окно. Реальных отправок не было.

## A22-N fixture source hash reconciliation — 5 December 2026

The ordered `fixture_compose_inputs_in_merge_order` records in
`a22n-canonical-input-manifest.json` are checked against the exact current source
bytes by `test_a22n_fixture_compose_input_hashes_match_current_sources`. A local
read-only audit found one stale hash for `compose.a22n-llama-router.yaml`; the
record now matches SHA-256
`822e181aa3d50dbf0f70fa644615d616ce4d11653e6b1d14adb36889efedefb6`. The three
historical `generated/*.yaml` hashes in the manifest identify generated snapshot
artifacts that are not checked into this source tree; they were not treated as
missing production source or regenerated. The manifest remains `incomplete`,
and this reconciliation does not establish image provenance, Compose runtime,
owner/network receipts, create/read-back, or A22-N acceptance.

## Sealed Compose descriptor probe on VM102 — 5 December 2026

### Docker socket descriptor rehearsal — 5 December 2026

On WSL, standalone Compose 5.5.1 ran `ls --format json` using
`DOCKER_HOST=unix:///proc/self/fd/N`. The process inherited a Linux
`O_PATH | O_NOFOLLOW` descriptor opened on a synthetic Unix socket. Before
launch the original pathname was replaced by a second listening socket.
The original listener received only `HEAD /_ping` and
`GET /v1.46/containers/json`; the replacement received no requests.
No live Docker daemon participated.

The probe also supports a single read-only Compose invocation with both
descriptors: `a22n_compose_fd_probe.py --compose-binary <pinned-cli>
--read-only-socket <unix-socket>`. This mode runs `ps --format json` on
the fixed empty synthetic project, using the sealed YAML as `--file`.
It rejects a non-socket and any non-empty project result. The synthetic
socket replacement check also passed for this combined invocation.

The combined probe now reads bounded `GET /info` and Linux peer credentials
through the held socket descriptor before handing that descriptor to Compose.
The receipt records daemon ID, socket device/inode and peer PID/UID/GID.
Descriptor numbers are temporary process-local values. A future signed
VM113 contract must bind the boot identity and observed socket identity,
signed Compose and CLI hashes, and daemon ID. The legacy v1 authorization
continues to target VM102 and must retain its original signature semantics.

The separate `a22n-vm113-runtime-binding-v1` verifier compares those fields
and peer credentials against a detached Ed25519 signature. It uses the
independently mounted owner key, policy and owner-lock pins. The signed
payload also sets an expiry. A match produces
`vm113_runtime_binding_matched_not_authorized`. An executor still needs to
supply observations from its own held descriptors and independently verify
the full VM113 create authorization before any effects.

The create executor still rejects the handoff. Its signed runtime contract
must bind the trusted VM and socket inode/peer to the daemon identity read
through the same held descriptor, and carry that descriptor together with
the sealed Compose input into one invocation. The synthetic read-only
rehearsal used no production Compose graph or create authorization.

The isolated Linux probe `a22n_compose_fd_probe.py` ran against the exact
Compose 5.5.1 standalone binary (SHA-256
`db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576`). It
rendered one synthetic service from a sealed memfd inherited by the child as
`/proc/self/fd/3`. The command was limited to `version` and `config --format
json`, with no Docker endpoint in the environment. VM102 had zero containers
before and after; temporary files were removed. Receipt:
`data/check-runs/a22n-compose-fd-probe-20261205/receipt.json`, SHA-256
`62dee3b38001c28940ffca19aa73e1edc6e181422579c4e71b155ac9d63e28ff`; probe
source SHA-256 `9c6313aeca049bc78d500fdda734404f58a4950444e7dcc2e42c49f8df76a5cd`.
The first launch was rejected before config because the SCP scratch binary lacked
execute mode; after setting mode on that temporary file, the pinned CLI probe
passed. The failure made no Docker call.

This proves only the Compose input-descriptor behavior on VM102. The Docker
socket identity and daemon endpoint remain unbound, so the create-only executor
still rejects before durable intent/authorization consume and A22-N stays
closed. No VM113 target workload or production acceptance was performed.

## VM102 dedicated-storage migration and capacity sample — 4 December 2026, 08:56 Europe/Moscow

Following the earlier read-only snapshot below, VM102 was updated as an isolated
test guest. The UUID `7d98e85c-89b0-427d-a602-e6918991106c` is now declared in
`/etc/fstab` for `/srv/max-postiz-e1` with `nofail`; the mount is currently active.
A root-owned pre-start guard verifies the exact mount point, UUID, ext4 type and
both data roots. `containerd.service` requires that mount and starts with the
explicit `--root=/srv/max-postiz-e1/containerd-root`; `docker.service` requires
both the mount and containerd and uses `/srv/max-postiz-e1/docker-root`.
At this 08:56 migration checkpoint reboot persistence was not yet tested; see the
11:37 follow-up below for the subsequent one-reboot persistence verification.

Both data trees were copied with numeric ownership, ACLs, xattrs and sparse-file
preservation. A checksum-enabled dry-run comparison had no differences before
services were started. The original `/var/lib/docker` and `/var/lib/containerd`
trees remain available for rollback. Docker and containerd are active on the
dedicated volume; there are zero containers. The nine pre-existing tagged image
IDs and image references, and the volume-name inventory, match the before
snapshot. A first comparison included untagged/intermediate images; the corrected
comparison uses the exact tagged inventory captured before the migration.

The exact `guest_capacity.py` helper SHA-256
`ff47e6c68594f70841ce3bcca5f7c140db331b16562ca9fda18d968d78c56808` passed its
guest-side hash check. Its read-only `--a22n` sample succeeded: device `8:16`,
`MemAvailable=32,434,167,808` B, zero swap and OOM kills, and the shared Docker /
containerd volume has 22,767,202,304 B and 2,919,962 inodes free. This is a
current baseline, not a full-stack capacity acceptance. No A22-N container,
one-hour cycle or 72-hour window was started. The execution gate remains closed
until trusted owner/network and observer evidence, complete pinned full-stack
inputs, accepted Docker create/read-back and the atomic execution handoff are
complete. VM113/D12 and working servers were not changed; VM112 was not enabled.

## VM102 mount persistence check after reboot — 4 December 2026, 11:37 Moscow

Before reboot, read-only SSH confirmed zero containers, active Docker/containerd,
the expected `/srv/max-postiz-e1` UUID `7d98e85c-89b0-427d-a602-e6918991106c`,
and NTP preflight success. PVE `qm reboot 102` was issued only after confirming
that the guest was a test VM with no containers. The guest returned with a new
boot ID (`3bc776ed-05e1-4cf1-ac2a-4bebb9ffcad3` to
`b980b48f-0796-4169-93a4-e74be8ae29a8`). Post-boot read-only checks confirmed
the same UUID-backed ext4 mount, Docker root `/srv/max-postiz-e1/docker-root`,
containerd root `/srv/max-postiz-e1/containerd-root`, both services active,
zero containers, nine Docker image refs preserved, and NTP preflight passed
with `ServerAddress=10.20.30.143`. Free bytes remained 22,767,202,304. This
proves this VM's mount/systemd persistence across one reboot only; it is not
full-stack capacity, Docker-create, NEWS, or A22-N acceptance. The ignored
read-only NTP/runtime receipt for the PVE `.69` and post-reboot VM102 checks is
`data/check-runs/20261204T083148Z-92fea96c/ntp-preflight-live.json`,
SHA-256 `142cb0db7902ad7797854dafb0f65df270c789f825f47c93c14d165c22fedf66`.

## Docker 29 image-ID correction — 4 December 2026

Read-only inspection of VM102 confirmed Docker 29.1.3, Compose 2.40.3, the `io.containerd.snapshotter.v1` image store and containerd namespace `moby`. For all five locked A22-N roles, `docker image inspect sha256:<target-descriptor-digest>` returned that same digest as `.Id`; querying the five config digests returned `No such image`. RepoDigests were empty. This matches the Moby containerd image-store behavior: the local Image ID is the target descriptor digest in this store.

Lock schema v2 names these separately: `target_descriptor_ids` are local inspect IDs and `config_ids` are archive config-byte integrity pins. The reader now supplies target IDs for Docker CLI operations. Postgres and editorial base use those local IDs directly with Docker CLI; the three Compose services use local aliases derived from the target ID, and the runner checks each alias resolves back to the exact ID before rendering Compose. No bare `sha256:` value is used as a Compose `image:` reference. `image_ref` fields in other provenance/owner contracts retain their existing registry-reference meaning. This is a local code/contract correction only: no Docker load/tag, Compose run, VM change, or production allowlist was performed.

## Live read-only VM102 and Inspur probe — 4 December 2026, 08:32 Europe/Moscow

An explicit-key SSH session from the workstation, bound to Wi-Fi source
`10.20.30.93` with strict `known_hosts`, reached `10.20.30.69`. The PVE
`pve-manager` package version was `9.3.1` at 08:32:41; the distinct
`proxmox-ve` package field printed by `pveversion --verbose` was `9.3.0`.
These are separate package fields, not a version conflict. VM102 is running
with 16 vCPU and 32 GiB assigned RAM. VM112 and VM113 have no configuration on
this Inspur node, so this check does not establish their state on another PVE
host.

Read-only QGA at 08:32:46 reports VM102 at 31,675,200 kB `MemAvailable`, zero
memory PSI, swap, and `oom_kill`. Docker 29.1.3 uses the containerd snapshotter;
`docker ps -a` is empty. `/dev/sda1` has 55,539,085,312 B available. The current
`/srv/max-postiz-e1` mount is `/dev/sdb`, UUID
`7d98e85c-89b0-427d-a602-e6918991106c`, with 38,554,636,288 B available and 1%
inode use. The current mount is visible to `findmnt`, but persistence across
reboot is unverified: `systemctl show srv-max\x2dpostiz\x2de1.mount` has an
empty `FragmentPath` and `SourcePath=/proc/self/mountinfo`; there is no UUID
match in `/etc`, no `/etc/fstab` entry, and no unit/drop-in file. This is a
separate A22 prerequisite; the read-only check did not change mount
configuration.

At this snapshot, `/var/lib/containerd` is 14,653,313,723 B and
`/var/lib/docker` is 88,173,607 B; both resolve to `/dev/sda1`, UUID
`59134bd0-a76f-4ea0-8e4a-770b2e1eafc2`. Copying only those measured trees once
would leave an estimated 23,813,148,958 B free on the 52,521,566,208-B volume,
about 10,682,757,406 B above its 25% reserve. This is a planning estimate, not
a capacity pass or migration approval: it excludes copy/backup overlap and
high-water growth for images/builds, database/WAL, logs, and restore. Docker's
`data-root` does not relocate containerd image-store data; Docker and
containerd storage locations require separate configuration and migration
planning ([Docker daemon data directory](https://docs.docker.com/engine/daemon/#daemon-data-directory),
[containerd image store](https://docs.docker.com/engine/storage/containerd/)).
Neither root has been migrated or approved for migration; no Docker or VM state
was changed.

## Re-inspected VM102 image archive — 4 December 2026

Read-only QGA inspection found the staged archive at
`/srv/max-postiz-e1/a22n-news-ru/images/r24-a22n-images.tar.gz`. Its size
and SHA-256 match the recorded bytes: 440,302,464 bytes and
`8ce5b25151c033d56c4661e2cb43ec7cb795e1b1d012f2c09755f8aacbd913b5`. The
archive verifier confirmed the pinned OCI descriptor chain, Linux/amd64 child,
config digests, service labels, all layer bytes and Docker-save manifest mapping.

The initial interpretation that these OCI digests were unusable as local Docker
IDs was incomplete. A separate read-only Docker 29.1.3/containerd-store check
confirmed that all five target descriptor digests are exactly the local IDs
returned by `docker image inspect`; the five config digests are archive integrity
values only and are not addressable images in this store. The runner now uses
target IDs for direct Docker CLI calls and creates digest-derived named local
aliases for Compose, with inspect read-back before config rendering. This local
correction does not authorize or perform `docker load`, tagging, startup, or
production allowlisting. The canonical input manifest records hashes for the
updated lock, schema, verifier, runner and Compose override.

## A22-N status before VM102 storage migration — 4 December 2026

The exact current Windows E8 suite after the OCI/config-ID mapping and layer
verification corrections passed **856 tests, skipped 33, failed 0**
with one existing Starlette/httpx deprecation warning. The earlier capacity,
observer, journal-summary, and executor target reported **138 passed / 6 skipped**;
current executor plus authorization tests report **70 passed**, and the new
reconciliation suite **41 passed**. Ruff, `py_compile`, and
`git diff --check` passed. Windows still cannot exercise the Linux containerd
process probe, root-owned helper tree, symlink/FIFO cases, or POSIX flock; the
PostgreSQL and service-fixture skips remain unaccepted.

At this checkpoint A22-N had **not** started. The storage and helper state in
this historical paragraph was superseded by the 08:56 update at the top of this
file. Independent security review found that the
candidate executor could not bind verified Compose bytes and Docker socket
identity atomically. It now fails closed with
`A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN` before intent,
consume, or runner; regression tests confirm no effect. This removes the
reachable TOCTOU path but does not implement a working atomic handoff, so the
executor and allowlist must remain closed. No VM, Docker, production service,
or destination was changed in that check.

An artifact-only create/read-back reconciler is now available in
`a22n_create_reconciliation.py`. It checks pinned canonical lock/Compose/source
bytes against supplied observation JSON, full normalized service `effective_config`,
images, exact labels, networks, mounts, and measured volume identities. It emits
`reconciled_candidate_only` with `authorization=false`; it does not collect or
authenticate Docker observations, bind them to a trusted VM/daemon observer, or
integrate with the create executor. Its offline suite passes 41 tests, and an
independent security review found no remaining code finding in this candidate.
Missing inspect fields and pre-start endpoint details still fail closed. No
create/read-back occurred on VM102; trust, capture completeness, and runtime adapter
remain release blockers.

The previously reviewed one-shot poison-marker pathname race is hardened. The
executor now holds the protected parent
directory descriptor on POSIX, opens the marker relative to it without following
links, and rechecks pathname identity after `fsync`; replacement poisons the
current marker and fails closed with `A22N_EXECUTOR_MARKER_PATH_CHANGED`.
Windows also performs the post-`fsync` identity check. The replacement-race
regression passes. The marker parent must still remain root-owned and non-writable
by group/others, and the independent Compose/socket binding guard remains closed.

Storage budget remains unapproved. A separate historical 4 December byte/inode inventory
(timestamp unknown in the retained record; not the 08:32:46 snapshot above)
measured
15,751,098,368 B in `/var/lib/containerd` and 71,315,456 B in `/var/lib/docker`.
The dedicated volume has 52,521,566,208 B total and 38,554,636,288 B free; its
staged files are Qwen GGUF 5,627,045,216 B, Ministral GGUF 5,198,387,680 B, and
image archive 440,302,464 B. Root and dedicated inode use is 11% and 1%.
Before migration, transferring those measured root trees was estimated to leave 22,732,222,464 B free, of
which 9,601,830,912 B (8.94 GiB) is above the 25% reserve. Docker reports 15.74
GB logical image usage; do not add it to the filesystem `du` totals. This
measured headroom is before exact pinned image/rebuild peaks, database/WAL, logs,
and backups. The complete pinned set and overlapping peak remain unknown; do not
start the full stack until a reviewed capacity plan fits it.

The two staged model weights were independently re-hashed inside VM102 with
QGA on 4 December. Qwen is 5,627,045,216 B with SHA-256
`19fadda28b2f4bd939fb4590db978acf8f0d6da274ac7ea8f7f2cdc92f1470a4`; Ministral
is 5,198,387,680 B with SHA-256
`be5068ea6a5f25a1ec62020d24eafff994b9e75cf893406c375dd1f151a49c3e`. Both
match `deployment/e2/models.lock.json`. Hy-MT is not present in this staging
inventory. Hashing was read-only; no inference or Docker action occurred.

## Local regression validation — 4 December 2026

The root `python scripts/check.py` run `20261204T024123Z-95936647` passed all
stages on Python 3.12 / package 0.15.28: installed wheel 4/4, lint, format,
both JavaScript checks, browser, pytest, and diff. Root pytest reported 8,470
passed, 216 skipped, 0 failed/errors; report:
`data/check-runs/20261204T024123Z-95936647/report.json`. Skips include Windows
limitations for Linux/POSIX capabilities and symlink privileges plus absent
`TEST_DATABASE_URL`; PostgreSQL and Linux guest-runtime acceptance remain open.
Live delivery was not checked.

## Local regression validation — 3 December 2026

On the current 0.15.28 worktree, root `scripts/check.py` run
`20261203T081906Z-a1a0827c` passed all stages: dependencies, installed wheel
(4/4), lint, format, JavaScript dashboard/app, browser, pytest, and diff check.
Root pytest reported **8,470 passed, 216 skipped, 0 failed/errors**. PostgreSQL
was not requested; skips include Windows/Linux capability gaps and missing
isolated PostgreSQL DSNs.

The separate platform command from the preceding section, with
`PYTHONPATH=multifunctional-platform/deployment/e8;multifunctional-platform/profiles`,
passed **2,045 tests, 97 skipped, 0 failed** with one existing
Starlette/httpx deprecation warning. The skips include unavailable PostgreSQL
DSNs and Windows/POSIX capabilities. The initial attempt without `PYTHONPATH`
failed at collection for four top-level imports; it made no project changes.

These are local Windows offline regressions. Neither run establishes isolated
PostgreSQL acceptance, Linux guest behavior, Docker runtime, VM102 capacity,
owner/observer trust, synthetic delivery, or the A22-N 72-hour window.

## VM102 live read-only snapshot — 3 December 2026, 04:54 Europe/Moscow

After the owner confirmed SSH reachability, the Inspur host `10.20.30.69` was
accessed with strict `known_hosts` verification. `pve-manager` reports 9.3.1;
`qm status 102` reports `running`. QGA identifies `multifunctional-test-102`
as Ubuntu 24.04.5, 16 vCPU, 32,768 MiB configured RAM, agent enabled, and
`10.20.30.128`. This was a read-only inspection; no guest, container, or host
state was changed.

Guest resource snapshot at 04:54:43 MSK: `MemAvailable=31,690,316 kB`
(about 30.2 GiB), no swap. Root `/dev/sda1` is 96 GiB with 53 GiB available.
The dedicated `/srv/max-postiz-e1` mount is `/dev/sdb`, 49 GiB with 36 GiB
available and 3,276,781 free inodes. Docker reports `/var/lib/docker` as its
data root; `stat` shows that path on the root filesystem (`/dev/sda1`), not on
the dedicated `/dev/sdb` mount.

Current guest state is not a full A22-N rehearsal: `docker ps -a` returned zero
containers; there are eight unique local image IDs, none matched the Postiz,
editorial, model, llama, or OpenCode image-name filter;
`/srv/max-postiz-e1/a22n` is absent. Thus the available RAM is only an idle
baseline, not proof of capacity under inference/full-stack load, and the 50 GiB
volume is not currently Docker's data root. No image rebuild, compose start,
synthetic delivery, or A22-N 72-hour window was performed.

The focused static prestart suite on this checkout passed **160 tests**, with
**10 Windows/POSIX-specific skips**. Direct execution-gate invocation returned
`A22N_CANDIDATE_PLAN_NOT_EXECUTABLE`; the lock remains deliberately closed.
The existing image/source receipt is for the 1 December snapshot and does not
match all current worker sources. Before rehearsal, the full 0.15.28 stack and
RPC image must be built and pinned from the current snapshot, the exact Compose
merge and owner-network receipt must be independently verified, Docker storage
placement must be addressed in the approved plan, and the external observer
must be deployed/read back.

A source review found that `a22n_external_observer.py` still targeted the other
Proxmox host (`10.20.30.142`). The observer now targets Inspur `10.20.30.69`
and pins the ED25519 fingerprint verified against the current local
`known_hosts` entry and live SSH handshake. Its dedicated identity-file SHA pin
remains empty, so trust preflight still fails closed; the external observer is
not deployed, and the guest helper remains absent. Its focused local suite passed
34 tests with 3 Windows/POSIX skips; this is not remote observer acceptance.

VMID 112 has no config on `inspur-pve`; it was not touched. This says nothing
about its state on another Proxmox node. VM113 D12, production services, and
external destinations were not touched.


## VM102 A22-N staging audit — 3 December 2026

The saved VM102 image-stage receipt is historical, not a current guest
read-back. It records five loaded image IDs, the two staged model hashes,
38.55 GB available on the dedicated ext4 volume after staging, zero started
containers, and `a22n_started=false`. The QGA memory/OOM sample predates image
staging and is not the final-load baseline.

The saved image-source comparison was `exact_pass` against the source snapshot
used on 1 December. Rehashing those embedded files against the current checkout
shows that the staged `news-prepare` image
`sha256:f6bb90dcfa495e8b034030603fd777db16031bbf2e0e5f3d23450f65dc4ca430`
is stale for these files:

| File | Staged SHA-256 | Current checkout SHA-256 |
| --- | --- | --- |
| `profiles/news_model_editor.py` | `340956ba1e49e0f1570e7f6dbf09511b747f0bcd05bc23478a3e6090955b213f` | `4a529f8a99158a2b8d0abdd14c1633406f23f7765991d8dda47ce3cc1021346f` |
| `profiles/news_opencode_native.py` | `5b5aa7958bf6df8f447d47e405bb0ca9e598e9b7226ed555552fc7fa35018a75` | `8ae86e80dd3a0fc1f2fb50b29bea4a6d711b2f573ba4e471c91002fb93c87dd5` |
| `profiles/news_prepare_runner.py` | `8cfa140c1d8f54ea1154d7fd418ff69a2b48842596078520ce24481ef8088702` | `372283750a844b3140cb6a99b80f7ba18fc372ac96eed895d6ee13351f18caaf` |

Do not use the historical `exact_pass` as evidence for the current source tree.
Rebuild the pinned `news-prepare` image from the exact 0.15.28 checkout, verify
the copied source files and build receipt, then update and transfer the
image archive and lock as one reviewed candidate. The existing six-service
Compose JSON is only the NEWS model fixture; it is not the full Postiz/API
acceptance stack. No current VM102 QGA baseline, full-stack create/inspect,
synthetic rehearsal, external-owner receipt, or A22-N 72-hour window is
established. The execution gate remains closed.

## A22-N NEWS RU prestart — candidate only

There is one intended full-stack static candidate path:
`a22n_canonical_prestart.py::build_candidate(compose, bindings, lock, manifest)`
uses `a22n-canonical-stack-lock.schema.json`. Its output is always
`plan_status=candidate_only`; source/build/image hashes are provenance, not
signatures, independent review, runtime inspection, or permission to execute.
It consumes already-rendered Compose JSON and performs no Docker, Compose,
network, model, or VM action. Its execution-gate call must continue to reject
the candidate while the executable status allowlist is empty.

## Signed create authorization consume — durable reservation only

`a22n_create_authorization.py::consume_authorization(raw_bytes, actual)` first
re-runs actual-evidence verification from raw envelope bytes, rechecks signer
pins and current expiry while holding `BEGIN IMMEDIATE`, then atomically reserves
unique authorization ID and nonce with SHA-256 of exact envelope bytes and the
canonical signed bindings. The journal requires SQLite `DELETE` mode and
`synchronous=EXTRA`, integrity/application/schema checks, and post-commit
read-back/fsync. It records `consumed_before_effect_no_executor`; it never runs
Compose or any other effect. The journal pins one canonical table definition and
the two expected unique indexes; triggers/views/extra schema objects are
rejected. The poison marker is reread after `BEGIN IMMEDIATE`, so a process that
waited for the writer lock cannot miss another process's poison. The A22
execution allowlist remains empty.

Production requires the signed target UUID to match the exact mounted ext4
device at `/srv/max-postiz-e1`. The private
`/srv/max-postiz-e1/a22n-consume` directory, `authorization.sqlite3` database,
`unknown-outcome.poison` marker, and `create-outcome-unknown.poison` one-shot
marker pre-provisioned with one NUL byte must be root:root with private
permissions. The candidate `_reserve_intent` helper takes an exclusive
inter-process lock on that marker through check, intent write, and `fsync`, then
writes its exact authorization hash; any prior data blocks later attempts. The
current `execute_create_only()` path rejects at the Compose/socket binding guard
before it reaches this helper, consumes authorization, or invokes a runner. The
marker is intentionally not cleared by the helper, including after a crash or
a Docker response. The code
opens the DB with SQLite URI `mode=rw`; it never
creates a missing mount, directory, database, or root-filesystem fallback. Any
ambiguous commit/fsync outcome poisons the journal; no reset, release, or
automatic reconciliation exists. A restored/rolled-back journal can erase
consumed rows; no anti-rollback witness is implemented, so restore requires a
separate hold/reconciliation decision before further consumes.

The private Windows unit seam exercises SQLite semantics only and reports
`synthetic_journal_consume_only_not_linux_mount_acceptance`. It does not test
Linux UUID/mount checks, filesystem durability, or production pins. Those
remain unaccepted; no consumer invocation in this work used the production
mount, VM, Docker, or effect executor.

`deployment/e8/a22n_create_executor.py` is an unaccepted candidate boundary, not
an activated deployer. Its executable-plan gate remains empty, so the production
path refuses before touching the marker or consuming an authorization. In a
future explicitly allowlisted path it can issue one exact create command, but
every subprocess result still remains unknown; this module does not perform
Docker read-back or mark containers accepted. It gets the payload only from
the Ed25519 verifier backed by the root-owned read-only trust-pins mount, then
requires actual artifact/runtime observations to match the signed bindings.
Caller-provided hash arguments are not an independent trust source. VM102 must
not be used to stage or start the full stack until the independent
owner/network/observer receipts, current image/source receipts, and dedicated
Docker data-root policy have been closed and reviewed.

A separate code blocker remains even if that plan gate is later reviewed: the
signed actual-evidence contract holds merged Compose bytes in memory but the
executor argv points Docker Compose back at a mutable pathname, and daemon
identity is only a string rather than an inode/FD-bound socket. The executor
therefore raises `A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN`
before durable intent, consume, or runner. Re-reading pathnames would only move
the race window; no create is permitted until an atomic Compose-byte and socket
handoff is designed and independently evidenced.
The executor obtains the signed payload from `verify_authorization`; the
`verify_actual_evidence` result contains only a match status and authorization
ID, not a payload. Do not rely on that result to supply authorization fields.

## VM102 live SSH/QGA read-only status — 3 December 2026, 23:39 Europe/Moscow

Strict-known-host SSH to `inspur-pve` (`10.20.30.69`) and direct SSH to guest
`10.20.30.128` both succeeded. Proxmox `pve-manager` is 9.3.1; VM102 is running
with 16 vCPU and 32,768 MiB configured RAM. Guest `MemAvailable` was 30,910 MiB;
the 49-GiB `/srv/max-postiz-e1` mount had 36 GiB free. Docker root remains on
`/dev/sda1`, not the dedicated `/dev/sdb` test mount. `docker ps -a` was empty;
no A22-N runner/observer process or container was present. This is an idle
read-only snapshot, not an inference-load capacity result or an A22-N start.

The candidate create executor and regression tests now exist in the working
tree; the execution allowlist is still empty. Unit tests exercise marker
reservation using POSIX `flock`/Windows `msvcrt` across the sentinel check,
durable intent write, and `fsync`; the current executor guard rejects before
that helper and no runtime marker/effect has been used. The current NEWS worker image
receipt still mismatches source, no trusted owner/network runtime receipts exist,
the observer identity SHA pin is empty and it is not deployed, and no create
read-back/rehearsal/72-hour window has been accepted. Keep the candidate gate
closed.

## VM102 pinned Docker-root guard — 4 December 2026, 00:02 Europe/Moscow

Streamed the exact current `guest_capacity.py` bytes to a root QGA `python3 -c`
process without creating a guest file. The A22-N sample read the dedicated
volume, queried Docker's actual `DockerRootDir`, and failed closed with
`CAPACITY_A22N_DOCKER_MOUNT_MISMATCH` because Docker still uses `/var/lib/docker`
on `/dev/sda1` instead of `/srv/max-postiz-e1` on `/dev/sdb`. No file, container,
daemon configuration, or Docker object was changed. This proves rejection on
the current Linux guest; it does not prove a migrated Docker root on the
dedicated mount, external observer acceptance, or A22-N readiness.

For host-filesystem checks, the builder resolves each bind source beneath its
pinned per-instance root, rejects symlink components and special files, and
computes `source_sha256` from actual bytes. A file digest is SHA-256 of its
contents. A directory digest is SHA-256 of canonical JSON entries sorted by
relative POSIX path, containing path, file/directory type, permission bits, and
the content SHA-256 for each regular file. Secret source files must be regular,
non-symlink files under `/srv/max-postiz-e1/<instance_id>/secrets`; the protected
instance/secrets directories, content digest, owner/group, and private mode are
checked without placing secret bytes in the candidate. A later create-only
inspection must still revalidate mutable source state. File hashing checks
device/inode, mode, size, mtime and ctime before/after reading and rejects a
changed file; this candidate is not an immutable execution authorization.

After hashing a bind root or secret file, production repeats the complete
POSIX no-follow descriptor walk from the configured filesystem root and compares
the final path's device/inode/mode/size/mtime/ctime with the originally opened
object. Rename-and-replace races for bind files, directory roots, and secret
files fail closed. Later create-only revalidation remains mandatory.

Only ordinary project-scoped named volumes are accepted: host-backed
`driver_opts`, external volumes, and non-local drivers fail closed. An explicit
Compose volume name must equal `<instance_id>_<logical_volume_key>` exactly;
unnamed volumes retain Compose project scoping. The protected
`/srv/max-postiz-e1` parent is required to be owned by root:root and not writable
by group/other. External networks fail closed because
this builder has no independent runtime inspection input to establish their
identity or privacy. Production remains blocked until such evidence and the
reviewed complete pins exist.

## Shared control network receipt contract v1 — verifier only

`a22n-external-network-policy.schema.json` pins the expected host and signer,
owner/NEWS Compose project names and service image IDs, Compose and canonical
lock hashes, the exact bridge name/options/IPAM, and receipt freshness limits.
The operator must distribute the exact policy bytes with an independently held
SHA-256 pin and a matching public key; the policy hash is not inferred from a
receipt. The receipt schema signs `schema_version`, stage, policy/pair identity,
project/service allowlists, instance and Compose/lock hashes, host identity/time,
network facts, and endpoint identities. Canonical JSON uses sorted keys and
compact UTF-8 encoding; duplicate JSON keys are rejected.

Each endpoint address must match exactly one IPAM subnet of its address family
and, when configured, its allocation range. A present IPv4/IPv6 address requires
a subnet for that family. Network/broadcast addresses, configured gateways and
auxiliary addresses are rejected; overlapping subnet matches are ambiguous and
fail closed. The verifier bounds JSON nesting before parsing and rejects
duplicate container names as well as duplicate IDs, IPs, and MACs. CLI evidence
inputs must be bounded regular files; symlinks/reparse points, directories,
devices, and FIFOs are rejected before reading. POSIX uses descriptor-relative
no-follow traversal and nonblocking open; Windows checks reparse attributes,
opens the final handle with `OPEN_REPARSE_POINT`, and compares path/handle
identity around the bounded read. If required platform primitives are
unavailable, verification fails closed. These checks protect input handling;
they do not authenticate the evidence collector or authorize runtime.

The pair has two distinct observations. `precreate` must show exactly the
allowlisted owner endpoint baseline and no NEWS candidate endpoint. `postcreate`
must retain the same Docker network ID/properties and field-for-field identical
owner endpoint identities, plus exactly the NEWS service/image set in the pinned
policy. Container, endpoint, IP, and MAC identifiers must be unique. Compose
ownership (`owner_external=false`, `news_external=true`) is recorded separately
from Docker's observed `internal=true` property.

The read-only CLI verifies policy pin, Ed25519 signatures, host and time scope,
hash bindings, network continuity, and endpoint sets. It never queries Docker,
creates a network/container, or changes the A22 execution gate. A valid signature
proves that the pinned signer signed these bytes; it does not prove that the
collector observed truthful Docker state. No production owner key, pinned policy,
collector, or signed receipts currently exist.

Offline verification command shape (paths and pins come from a separately
controlled evidence bundle):

```powershell
python deployment/e8/a22n_external_network_receipt.py verify `
  --policy <policy.json> --policy-sha256 <externally-pinned-policy-sha256> `
  --precreate <precreate.json> --postcreate <postcreate.json> `
  --public-key <trusted-owner-public-key.pem>
```

#### Offline NEWS RU source merge audit — 2 December 2026

`test_news_full_merge_inventory.py` renders the selected real source files and
the per-instance/control/role Compose output from `instance_plan.py`, using only
synthetic environment values and `docker compose config --format json`. It
excludes `compose.news-prepare-fixture.yaml` and creates no resources. The exact
default inventory is 18 services (plus the opt-in `profile-control-role-init`
when the `provision` profile is enabled); no ports are published. This one-project
render is a synthetic model/dependency fixture only, not the production stack or
an acceptance topology. Production must remain two Compose projects: the external
owner runs the control plane and creates its `internal=true` network; the NEWS
project references that network with `external=true` and contains only the
profile services `profile-api`, `news-poll-worker`, and `news-prepare`, without
Postiz, OpenCode, or a duplicate control database. Exact owner/network identity
and receipt are not established. Do not treat this merged render as evidence that
the cross-project boundary works. The intended order is owner project first,
then independent inspection of its internal network, then the NEWS project may
reference that network; this is architecture guidance, not runtime authorization.
The regression reads the actual generated `generated/control.yaml` and
`generated/instance.yaml` bytes from the captured snapshot, verifies their
recorded hashes, then checks the separate project names, service inventories,
and owner-created versus NEWS-external network definitions. In the generated
NEWS project, `profile-api` is the only service attached to `control`; PostgreSQL,
initializers, poll/prepare workers and Postiz services are excluded from that
network. The manifest's `external_networks` list and contradictory merged
`control` declaration are historical fixture diagnostics only. Generated-file
hashes are snapshot provenance, not production pins. The test does not establish
the external network's live identity or reachability. A separate eight-service E1 offline candidate is documented independently in
`deployment/e1/README.md`; its two Compose files are reused as inputs here, then
the E8 profile overlay removes the E1-only editorial API/database/worker and
volumes. The E1 count is not the selected E8 merge inventory.
Candidate-only network override puts `model-gateway` on the per-profile
`profile_model` and E2 `ai_internal` networks, adds a healthy dependency on
`llama-router`, and removes the `model_backend` external definition. The router
and gateway are the only services on `ai_internal`; the NEWS worker remains on
its required profile and DB/control networks. The 28 November observation that
the OpenCode sidecar shared the worker namespace is historical evidence for the
earlier render; the current RPC overlay gives worker and sidecar separate
namespaces joined only by `opencode_rpc`, while the sidecar also joins
`profile_model`. This resolves the rendered namespace graph only, not the live
network, gateway policy, or authorization evidence. A second candidate-only overlay removes the E1
`editorial-api`, `editorial-db`, generic `editorial-integration`, and unused
`editorial-state`/`editorial-db-data` volumes; the E3
generated `postgres` plus `editorial-db-init` are the sole editorial application
database path, while `postiz-db` remains separate. E3 `profile-api` uses the
generated per-instance DSN secret and serves both editorial and profile routes.
Postiz points to the source-verified BFF URL
`http://profile-api:18092/internal/editorial`, reads the matching internal key
from the E3 secret file, and joins the per-instance external `bff` network plus
its own `fixture` infrastructure network; it has no attachment to E3 `private`.
The ordered E8 overlay `compose.news-ru-e3-postiz-image.yaml` replaces the E1
2.25.1 test image with the immutable E3 2.26.0 image ID
`sha256:7d3c7ad67d9399845b8956621c0c5f56be777b8a6d82136cd83be0bc476f7082`.
The manifest hash-snapshots the E3 README evidence: VM100 test tag, package
commit, archive SHA, READY receipt SHA, and the previously recorded VM100
build/runtime read-back. The offline regression checks those text fields only;
it does not parse receipt bytes, verify an image attestation, or inspect a
currently present Docker image. Treat the Compose value as one exact isolated
test image ID, not as a verified production image receipt or approved production
image. The separate E1 eight-service candidate and its historical image record
are unchanged.
The E8 `news-prepare` and E5 `news-poll-worker` are the selected preparation and
ingestion owners. This corrects the earlier service-count and duplicate-owner
estimates for this selected source set, but does not establish a production
merge. Six networks remain external, including BFF and unresolved DB/control
routes. The E1 Postiz services still share a broad network named `fixture`, and
model-gateway policy/token contents and effective router target remain
unverified. Generated DB mounts also permit `create_host_path`; Postiz
infrastructure credentials remain environment substitutions. The exact
service/role and blocker inventory is in
`a22n-canonical-input-manifest.json::offline_full_merge_probe`. Keep the manifest
incomplete. Do not start the candidate until external DB/control/NEWS network
ownership, secrets and gateway policy, image receipts, generated mount behavior,
database recovery, and isolated UI/API browser read-back are verified.

The manifest's `network_membership_graph` records direct Compose attachments from
an offline render; it does not prove live network ownership or reachability. The
current candidate overlay gives `news-prepare` its required DB/control networks
plus internal `opencode_rpc`; `news-prepare-opencode` has only `opencode_rpc`
and `profile_model`, with a static private bind address and no published host
port. The 0.15.28 RPC wrapper writes the Basic-auth endpoint receipt to a
dedicated access volume; the model-token/config volume stays sidecar-only, the
request journal stays worker-only. The session workspace is a sidecar-only
tmpfs at `/srv/editorial/data/opencode-session`, owned by UID/GID 10001 with
mode 0700. The worker passes that exact path in the RPC session request and
has no mount for it. The wrapper validates the provider config from
`/runtime/data/opencode-runtime/opencode.json`, publishes identical bytes with
mode 0600 in the session workspace, and starts OpenCode there. It removes
inherited `OPENCODE_CONFIG*` selectors. VM113 diagnostics recorded HTTP 503
with the config outside the requested session workspace, then verified
independent Qwen and Ministral language results with the config in that
workspace. The diagnostic used an ephemeral fixture and is separate from
the canonical Compose acceptance.

The NEWS model gateway constrains the reviewer's `json_object` requests to
two fixed response shapes: a language decision or an editorial verdict. It
limits their output to 512 tokens while respecting any lower caller limit.
Caller-supplied JSON schemas remain rejected. The adapter still validates the
decision for the current task and binds it to the original input and receipt.
For NEWS RU without translation, the worker loads
`profiles/prompts/NEWS_RU_VERIFY.md` from its image. The prompt checks the
exact draft against the Russian source, including material IDs, claims, dates
and quotations. History, topic, rights and dispatch policies remain service
checks. The review journal retains the same task and context format.
The prior
`network_mode: service:news-prepare` graph is historical candidate evidence and
the canonical builder now rejects it. This is still only a rendered candidate:
runtime network identity, DNS/auth/readback, negative connectivity, session
workspace lifecycle, external DB/control ownership and the derived sidecar image
receipt are unverified. Keep the manifest incomplete and execution gate closed.
The shared control-plane network remains externally owned; do not duplicate its
database inside the profile.

## Latest local offline regression — 2 December 2026

On the exact package `0.15.28`, the current offline suite was run with
`PYTHONPATH=multifunctional-platform/deployment/e8;multifunctional-platform/profiles`:

```powershell
.venv\Scripts\python.exe -m pytest multifunctional-platform/deployment/e8 multifunctional-platform/profiles multifunctional-platform/deployment/e1/test_editorial_runtime_compose.py -q --tb=short
```

Result: **1,895 passed, 92 skipped, 0 failed**, with one existing
Starlette/httpx deprecation warning. Skips require POSIX/Linux ownership,
permissions, symlink, flock or descriptor behavior, or unavailable isolated
PostgreSQL/service fixtures. Root `scripts/check.py` run
`20261202T111032Z-93fe0442` separately passed with exact package `0.15.28`,
installed wheel 4/4 and **8,464 passed, 216 skipped, 0 failed/errors**; its
report is `data/check-runs/20261202T111032Z-93fe0442/report.json`. Root pytest
does not collect the platform tree. These local runs do not establish Linux
guest acceptance, native PostgreSQL, Docker runtime, external network ACLs,
image attestations, UI browser read-back, VM deployment, or live delivery.

The checked-in `a22n-canonical-input-manifest.json` is an incomplete inventory,
not a completed builder input: `status` is `incomplete`, production Compose order
is `not_established`, and production pins/security evidence are listed as missing.
Its offline probe now records ordered hashes for every Compose source and the
three generated files, the generator/recipe-validation closure, five copied
profile examples, mounted launcher and BFF evidence files, plus the Python lock
inputs. Generation and Compose consume one captured-byte snapshot; imports are
asserted to resolve from that snapshot. The regression pins the local Docker
Compose 5.5.1 executable hash and CPython 3.12.0 Windows AMD64 toolchain, strips
ambient Docker/context and Compose variables, rejects Compose `include` and
`extends`, and hashes canonical rendered JSON after replacing only the exact
temporary snapshot root. These hashes establish input consistency/provenance,
not signatures, approval, production image receipts, or runtime acceptance; the
manifest does not self-hash and remains `incomplete`.
The probe skips before snapshot creation unless the host is exactly CPython
3.12.0 on Windows AMD64; the existing receipt covers that toolchain only and
the skip is not Linux/macOS acceptance. On that supported host, a missing
standalone Compose executable or any version/SHA mismatch fails the test.
Do not flip the status or infer missing roles/pins from fixture data. The builder's
future complete manifest contract requires exact `agent_version=0.15.28`,
`status=complete`, empty `missing_production_services` and
`missing_production_pins`, `compose_inputs_in_merge_order`, and `service_roles`
matching the lock. A separate synthetic complete manifest/pin fixture is intended
for a positive builder regression, and the fixture/test are now defined in
`test_a22n_canonical_prestart.py`. On the exact 0.15.28 environment the focused
A22-N command was:

```powershell
.venv\Scripts\python.exe -m pytest multifunctional-platform/deployment/e8/test_a22n_plan.py multifunctional-platform/deployment/e8/test_a22n_runtime_negative_cases.py multifunctional-platform/deployment/e8/test_a22n_prestart_contract.py multifunctional-platform/deployment/e8/test_a22n_canonical_prestart.py -q --tb=short
```

Result: 135 passed, 4 skipped. The skips were two symlink-creation cases not
supported by this Windows environment and two cases requiring POSIX permission
bits. The remaining `deployment/e8` modules were run separately, excluding those
four modules, using absolute module paths and `PYTHONPATH` containing both
`multifunctional-platform/deployment/e8` and `multifunctional-platform/profiles`:
442 passed, 14 skipped, and one Starlette/httpx deprecation warning. The 14 skips
cover unavailable POSIX `flock`, disposable claims/feed PostgreSQL, missing
`NEWS_PREPARE_HUB_TEST_DSN`, Windows symlink/POSIX-mode limitations, finance DB
or fixture dependencies, source-bundle symlink privilege, unavailable C05
PostgreSQL, and volume-checkpoint symlink support. These are separate run scopes;
their counts are not added. Ruff, `py_compile`, five JSON Schema meta-validations,
and `git diff --check` passed.

The root `scripts/check.py` run `20261202T032555Z-acb50f11` completed separately:
environment/package checks and all 4 installed-wheel tests passed; dependencies,
lint, format, JavaScript dashboard/app, browser and diff stages passed. Its root
pytest scope reported 8,464 passed, 216 skipped, 0 failed/errors in 4,623.36 s.
`postgres_requested=false`; no PostgreSQL acceptance was run. Skips include
missing `TEST_DATABASE_URL`, Windows/Linux-only POSIX, symlink and cgroup
capabilities, and monitor PostgreSQL configuration. `scripts/check.py` includes
root pytest only; it does not include the two separate platform E8 test scopes
above, and their counts must not be added together. The report is local evidence,
not live-service, Docker/runtime, VM, delivery, PostgreSQL, or production
acceptance. The checked-in production inventory remains incomplete and the plan
remains `candidate_only`.

`a22n_plan.py` is a separate downstream candidate assembler/validator with its
own runtime-image lock and `full_stack_security` contract. Its candidate is not
authorized by the canonical prestart output; `a22n_execution_gate.py` remains
closed. The lock schemas, manifests, and plan artifacts are not interchangeable.

## Legacy narrow prestart helper

Static prestart inventory work is isolated in `a22n-prestart-lock.schema.json`
and `a22n_prestart_contract.py`. The builder consumes canonical merged Compose
JSON and exact role bindings without Docker/runtime, checks every service's
image ID and source/build receipt hashes plus its explicit security, mount,
network, port, and resource policy, and emits only `candidate_only`. The current
production inventory lacks reviewed UI/API/support pins, so this is not an
executable lock. Input artifact hashes provide provenance only; they are not
signatures, independent verification, or approval. The existing execution gate,
controller, shell runner, and observer continue to reject candidate plans.
The current narrow allowlist does not yet model the existing E2 Compose fields
`pull_policy`, `init`, `pids_limit`, `cpus`, `mem_limit`, `memswap_limit`,
`environment`, `tmpfs`, `healthcheck`, or network IPAM/subnet; these inputs and
host bind mounts (including the current E2 overlay's read-only artifact binds)
are refused until every effect has an exact reviewed lock representation.
Therefore this synthetic three-service contract has not accepted the actual
merged E2 Compose stack or its init-service inventory.

The Inspur A22-N test uses the separate `compose.a22n-llama-router.yaml`
override. Its five-image archive SHA-256 and exact image IDs are recorded in
`a22n-runtime-image.lock.json`; the override is selected only by the Russian
NEWS fixture runner. The existing E2 Compose image pin and VM113 historical
receipts remain unchanged.

On 1 December 2026 a prior report described archive verification on VM102 and
reported the selected router digest as an image ID. The digest is the OCI
manifest reference, not the Docker config ID; the current archive mapping gives
config ID `sha256:4c844adc1f64132c2b259e151266d2ffed23f25d3c4c1463e64cb3f44dc738d9`.
The earlier `--network none` binary check reported `/runtime/llama-server` at
30,840 bytes and SHA-256 `818dca8bacc7ca4958b54e03bd9e1969360b3567159e3e015318503e2b2cc616`;
`--version` reported llama.cpp b12649 commit `1f8baae28`, and `ldd` showed no
unresolved libraries. The editorial base, router, worker and gateway report
agent `0.15.28`; the fifth image is PostgreSQL. This validates
the archived runtime candidate, not an A22-N Compose start or the 72-hour
acceptance. VM102 has no running containers from this staging operation.
The NEWS RU `soak_controller.py --news-russian` execution-status allowlist is
currently empty. The controller rejects every NEWS RU plan before Docker,
observer, scheduler, or journal side effects; no candidate status is executable.
The legacy multi-profile path also refuses any plan containing `news` unless
the explicit `--news-russian` gate is selected. Canonical Compose network locks
and definitions accept only omitted/default or explicit `bridge` drivers;
plugin drivers fail closed even when a lock attempts to pin them.

The [D12 runbook](D12_EXTERNAL_MONITOR_WINDOW.md) records the first Windows
window's gaps, the OMV probe rehearsal and the replacement capacity window.
Correlate the closed capacity journal with hypervisor, application and actual
workload evidence before deciding A22.
Run `verify_soak_workload.py` against the closed controller JSONL and its
independently retained SHA-256 to check all 288 profile hours and their
576 synthetic route readbacks.

For NEWS RU on VM113, use `--news-russian` with
`--capacity-summary PATH --capacity-summary-sha256 SHA256`. Generate the summary
from the closed external journal with `summarize_capacity_window.py`, using
`--require-vm113-storage` and the approved capacity thresholds. Retain the
summary digest independently, alongside the workload digest. Start external
observation before the controller and keep it running through the controller's
final record. The verifier checks 72 hourly revisions, 144 synthetic readbacks,
and coverage of both workload timestamps. The overlap result is one input to
A22-N acceptance and carries no execution authority.

`a22n_plan.py` is a downstream artifact-only **candidate-plan builder**, not a
security acceptance gate or permission to start a soak. Its plan schema is
`a22n-plan.schema.json` with `$id` `a22n-plan-v2.json`, `schema_version=2`, and
`plan_status=candidate_only`. It is distinct from the canonical prestart lock
and does not authorize execution; the executable gate remains empty.

The v2 contract binds each image key to its fixed local alias prefix and
locked image ID; `llama_router` must use its direct SHA image ID. Compose,
lock, and runtime security must agree on `privileged=false` and the exact
`security_opt: [no-new-privileges:true]`. The full-stack lock extension binds
each service's image key/ref/ID, security properties, logical network mode, and
static network attachments. Each network definition is pinned across Compose,
lock and runtime: bridge driver, internal=true, external=false, name, allowed
options, IPAM driver/subnets/gateway/range, plus service attachments and fixed
addresses. Runtime evidence additionally records dynamic network/container/
endpoint IDs, MAC and assigned addresses; it is inspect evidence, not inferred
from the static lock. This v2 lock only represents project-owned internal
networks; it cannot yet accept the externally owned shared control-plane network
or the required independent owner/endpoint inspection receipt.

The earlier OpenCode namespace-sharing exception is historical candidate
evidence only; canonical builder and full-stack lock schema reject
`network_mode: service:news-prepare`. The new offline overlay models separate
worker/OpenCode network namespaces and exact `opencode_rpc` memberships. The
shared control-plane network/database remain owned by the separate control-plane
project; duplicating them in the profile is not a valid workaround. External
owner receipt, runtime endpoint graph, DNS/auth/readback and negative connectivity
probes remain missing, so production `--build`/`--validate` stay fail-closed
(`A22N_FULL_STACK_SECURITY_LOCK_REQUIRED`). Synthetic fixtures verify structure
only, not production inventory, host security or A22-N acceptance. The focused
canonical/network/RPC/merge/model-editor suite passed 182 tests with 6 Windows
capability skips; none exercised runtime inspection.

`source_bundle.py` builds a deterministic transfer archive from two approved
inputs: the tracked platform tree and its ten Postiz adapter changes at a clean Git commit,
and `data/platform-e0/source-snapshot.zip` whose SHA-256 is pinned in the reuse
manifest. The latter must report package version `0.15.28` in both `pyproject.toml`
and `src/max_postiz_agent/__init__.py`. Format v2 places the current native Postiz adapter and its build checks in
`deployment/postiz-max/`. Other root application files come from the pinned snapshot.
The original ZIP is retained at its pinned path so E3 instance preparation can verify it. The archive also places the pinned snapshot under
`data/platform-e0/build-source-20261125/` for existing offline tests that expect
that path.

Build from the repository root after committing the intended platform changes:

```powershell
$bundleCommit = git rev-parse HEAD
python multifunctional-platform/deployment/e8/source_bundle.py build `
  --repo . `
  --output "data/platform-e8/bundles/platform-$bundleCommit.tar.xz"
```

The tool refuses a dirty worktree, an existing output, a source archive whose
SHA differs, unsupported file types, forbidden paths and common private-key or
token markers. It stores tracked platform files, the explicit Postiz overlay and the validated 0.15.28
snapshot. The output directory is ignored by Git. The receipt includes the
commit, package version, archive size/SHA, file count and an exact per-file
manifest. No wheel, credentials, cookies, installers, Docker volumes, model
weights or runtime reports are included.
Archive, sidecar and pinned ZIP inputs must be regular files and are read with
size bounds before allocation. Verification parses the exact bytes it hashed and
rejects duplicate JSON object keys; the independently obtained archive SHA remains
the trust anchor rather than the unsigned sidecar.

The `vm113_source_bundle_probe` manifest record pins the Linux Compose
binary and exact archived versions of three files. The Postiz controller
uses Git line endings. The source ZIP carries the original 0.15.28
`pyproject.toml` and `requirements-dev.lock`, before the addition of
PyYAML 6.0.3 to the Windows test environment. All other declared inputs
retain their original hashes. The VM113 check runs only an offline render.

Verify on the receiving host using the commit and archive SHA obtained
independently from the builder output. Do not take the expected SHA from the
sidecar being verified:

```powershell
python multifunctional-platform/deployment/e8/source_bundle.py verify `
  --archive platform.tar.xz `
  --sidecar platform.tar.xz.manifest.json `
  --expected-commit <commit-from-builder> `
  --expected-sha256 <sha-from-builder>
```

The verifier checks the independent archive SHA, complete XZ stream integrity,
safe and unique TAR paths, exact file/directory sets, per-file hashes, exact
0.15.28 metadata and commit identity. Optional `--extract-to` requires a new
directory and extracts only verified regular files. Interrupted builds leave a
reservation lock; inspect the output directory before removing a stale lock.

The VM113 transfer check on 2026-11-27 used platform commit
`8b3fea35b7d2c852f7d1928a28729c185a53e8bb`. The 8,159,868-byte archive
had SHA-256 `9f2188ebf7a85da0f305d5189ac32a0a18d5443340e66fa98c139d240710019f`.
After verification and extraction, the source snapshot in the guest had SHA-256
`7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`.
Use a new commit and its own build receipt for subsequent transfers.

The archive regression suite covers dirty trees, integrity, unsafe paths, private
markers, baseline versions and concurrent output. After transfer, verify the
archive in the guest with the expected commit and SHA from the build receipt.

## Rehearsing VM113 database recovery

Run these commands on VM113 with the four synthetic E3 profiles installed.
Both scripts check fixture identifiers and use the database image already present
on the guest. Each temporary PostgreSQL server accepts only local Unix sockets.

```sh
sh check_e3_control_restore.sh
bash check_e3_instance_restore.sh
```

The first script restores the shared control schema and checks its nine tables
and four instance-scoped roles. The second dumps and restores the editorial,
Postiz and Temporal databases for each profile. The custom-format archives
retain object definitions and data. The second script checks a restored dump
against its source archive by comparing the complete sets of COPY rows, empty
tables and sequence values. Comparing against the archive allows Temporal to
continue writing while recovery is tested. Large-object or INSERT representations
require a separate verifier and cause this check to fail.

Both runs keep private mode-0700 directories on the fixture volume, including
their archives and checksums. The temporary servers are removed on exit.
Database rehearsal covers the named fixtures. The full migration rehearsal
also needs the remaining assets, paused application startup, unknown-outcome
reconciliation, rollback and the mixed 72-hour workload specified in the acceptance matrix.

### Redis recovery on VM113

Run `bash check_e3_redis_restore.sh` to export an RDB from each profile's pinned
Redis process. Each archive stays in a private directory on the fixture volume.
The script verifies its SHA-256 and Redis checksum, starts a fresh socket-only
clone and compares keys, serialized values and absolute expiration times across
all configured logical databases. A changed source fails the comparison. The
inventory is bounded to 4,096 keys per logical database and 32 MiB of used memory
per source instance for this VM113 rehearsal.

All four VM113 profiles restored with 16 logical databases each. They contained
no keys at the time of this check. A separate
`bash check_e3_redis_restore.sh --self-test` restored a string with a TTL and a
hash under the same key name in two distinct logical databases. This seed and its
clone run on isolated containers. These RDBs have their own capture times.

### NEWS file and Redis checkpoint callbacks

`news_checkpoint_capture.py` builds callable component handlers for the
existing `capture_checkpoint_components` contract. The orchestrator supplies
the exact component roster, canonical source paths, archive directory on a
separately mounted device, and a fresh Redis runtime pin (container/image IDs,
Compose project/service, network mode, volume name and host source path).
These are inputs from independently reviewed runtime evidence; the adapter
contains no VM113 paths or credentials.

File callbacks reuse `volume_checkpoint.inventory` and `make_archive`, compare
the complete source inventory before and after the archive, and publish with
no-overwrite semantics. The Redis callback uses `docker inspect` on the full
container ID, checks the exact `/data` named-volume binding and runtime pins,
requires a single connected client for its INFO probe, exports with
`redis-cli --rdb -`, and records the RDB header and SHA-256. It captures bytes;
logical Redis restore/read-back remains a separate recovery-verifier step.
Redis must remain available for the RDB command while the coordinator holds
the approved writer/quiescence window. Any missing identity, extra Redis
client, source change, reused artifact path or unavailable separate archive
mount fails closed. This adapter does not acquire the writer fence, stop or
restart services, prove that uncooperative writers were absent, or issue a
signed checkpoint boundary. Local tests use synthetic files and mocked Docker
responses; no live service is contacted.

### Temporal visibility snapshot

On VM113, run `python3 check_e3_search_restore.py /absolute/path/to/compose.search-storage.yaml`
when memory is available for one additional 600 MiB node. The rehearsal reads the
index mapping from the E3 news fixture and starts isolated source and target
projects. A synthetic workflow document is written only to the new source.
The checker verifies the document and mapping after recreating the source container
and again after restoring an Elasticsearch snapshot into the new target.
The target mounts the snapshot repository read-only. The source node is stopped
before starting the target. The checker tears down its containers and retains
the private receipt and volumes.

For the isolated A22-N NEWS RU rehearsal, add `--news-ru`. This reads the
visibility mapping from the pinned local Temporal image. The source and restore
Elasticsearch nodes have no network, and the restore node mounts the snapshot
repository read-only. A coordinated checkpoint requires separate evidence.

VM113 completed this test with Elasticsearch 7.17.27 and one restored document.
The E3 news mapping SHA-256 was
`a2d174aea9be2246e2fb04ab7a0d9ad5dc03f76f1847004280e3c3f052ac44c2`.
The test did not migrate the original E3 nodes or create a coordinated backup
across the search index, Postiz, Redis and PostgreSQL.

For the D10 rehearsal on VM100, the coordinator reused
`capture_visibility` and `restore_visibility` with the pinned E3
Elasticsearch 7.17.27 image. The target checks the native snapshot UUID
and index before starting the restore and mounts the repository read-only.
The [D10 storage report](../../docs/D10_D12_STORAGE_GOVERNANCE.md)
records the coordinated capture and off-host read-back evidence.

### Rollback after a synthetic external effect

On VM113, `test_soak_inbox.py` exercises the native encrypted Hub backup and restore
with the 0.15.28 test fixtures. The MAX inbox records a message, then the transport
returns an unknown result. Two paused backups are restored into separate empty
databases, one from before delivery, the other from after acknowledgement loss.
Each restored worker runs its ordinary due-dispatch command. The test checks both
target pauses, dispatch IDs and snapshot hashes, the retained unknown state, and
both independent inbox counts.

The default fixture uses SQLite. For PostgreSQL, use a disposable socket-only
PostgreSQL instance. Create the login `e8_a19` and three empty databases owned by
that role, named `e8_a19_source_fixture`, `e8_a19_queued_fixture`, and
`e8_a19_unknown_fixture`. Mount its socket directory read-only at `/run/e8-a19-pg`
in the test container. Run with the project test plugin from the verified source
archive and the project's installed 0.15.28 wheel:

```sh
E8_ROLLBACK_POSTGRES_SOCKET=/run/e8-a19-pg PYTHONPATH=/baseline/tests:/run/e8 python -m pytest -p conftest -p no:cacheprovider -q /run/e8/test_soak_inbox.py
```

Both the PostgreSQL and test containers ran with `--network=none`. On VM113 the
four tests passed with PostgreSQL 16.15. The rollback test used three databases
and the same two synthetic external inboxes throughout.

A separate VM102 run passed all four checks with PostgreSQL 17.11 over a
Unix socket. PostgreSQL used `--network=none` and pytest ran in a network
namespace containing only loopback. The run covered two independent inboxes,
the exact draft revision, once-only delivery and no repeat on recovery from
either paused backup. The database container and temporary socket directory
were removed. This covers the transport and rollback checks.

## Measuring the synthetic management route

On VM113, set `probe` to the path of `check_profile_latency.cjs` and change
to the E3 fixture directory containing the private `uistacks` directory. The
following Bash command starts one authenticated client for each local Postiz
instance. Each client warms one request, reads and validates 32 complete
paused profiles in sequence, and checks nearest-rank p95 against 2000 ms.

```bash
pids=()
for p in news recipes finance trend-media; do
  docker exec -i "e3ui-$p-postiz-1" node -e "$(cat "$probe")" <"uistacks/$p/login.json" &
  pids+=("$!")
done
result=0
for pid in "${pids[@]}"; do wait "$pid" || result=1; done
exit "$result"
```

Login and warm-up time are excluded. Errors, redirects, unexpected revisions and
timeouts fail the run. Only latency summaries are printed. This short measurement
covers the management read route during concurrent access. Replay traffic,
per-profile material preparation and mixed-workload soak are measured separately.

## Round trip through a private off-host copy

On VM113 run `bash check_editorial_files_restore.sh` after the two database
rehearsals. It archives the four writable editorial data directories of each
fixture and compares the same archive fingerprint against the restored tree and
the source. Use `bash bundle_checked_fixtures.sh CONTROL_DIR DATABASE_DIR FILES_DIR`
with the three exact rehearsal directory names under `/srv/max-postiz-e1`. It
verifies each selected archive against its restore receipt before bundling it.
The resulting digest should be retained independently from the encrypted copy.

On the private Windows backup host use PowerShell 7. Pipe the **binary** archive
from the verified transport into `Save-PrivateFixtureArchive.ps1 -ExpectedSha256 HASH
-Destination PATH`. This helper accepts up to 32 MiB for this rehearsal.
Windows DPAPI binds recovery to the receiving account; recovery after loss of
that Windows account or its keys requires a separately provisioned recovery key.
Existing output files are preserved. Use `Restore-PrivateFixtureArchive.ps1
-Source PATH -ExpectedSha256 HASH` to stream the verified archive straight
to the isolated guest over the authenticated connection. Its stdout is private
binary data and must not be printed in a terminal or captured in logs.

Extract only the authenticated bundle whose independently held SHA was verified,
in a new private VM113 directory matching `/srv/max-postiz-e1/e8-from-windows.*`.
Run `bash check_received_fixture.sh DIRECTORY POSTGRES_IMAGE_ID` with the fixture's
verified immutable PostgreSQL 16.15 image ID. The command restores the registry
and the twelve profile databases, opens each registry role in a separate
session and compares the restored files in sixteen directories. For every
database it also compares the restored COPY rows, empty tables and sequence
values with a logical data stream from that same authenticated dump. Unsupported
large-object or INSERT representations fail closed. No application process
connects to the clone. The rehearsal uses checkpoints taken separately for each
fixture. It does not establish a coordinated production recovery point, recovery
after loss of the Windows account, or recovery of publishing credentials.

### Read-only Temporal visibility inventory reconciliation

The separately received 17-member archive with outer SHA-256
`7130d38dfb0bd3b40e6aeab5ab57deb16bee3a1d60e75a7f48cf15ed8e9f1116` was
verified against its per-member manifest before comparison. A read-only query of
the four current Elasticsearch containers on VM113 matched the archived
`temporal_visibility_v1_dev` state: news and trend-media each retain the same
mapping and zero documents; recipes and finance have no such index in either
inventory. The comparison ignored Elasticsearch's short-lived internal log/ILM
indices, which were present in the archived catalog but absent from the live
catalog. No index, container, or VM was changed.

The twelve database dumps in the same archive were also restored into a fresh
PostgreSQL 16.15 scratch container with `--network=none`, no published ports and
tmpfs-only database storage. All twelve restored databases had their expected
application tables (40 editorial, 88 Postiz and 37 Temporal per profile); a
fingerprint of every COPY row, empty table and sequence value matched the source
dump. The scratch container was removed and the set of pre-existing running
container IDs was unchanged.

These checks cover the archived database payloads and target visibility indices.
The component snapshots do not form a coordinated recovery point, the restore
does not exercise application startup or external-state reconciliation, and this
evidence does not close A19/D10 or the full E8 restore matrix.

## E3 Postiz `/uploads` HTTP and volume recovery

See [the separate E3 uploads acceptance checkpoint](UPLOADS_ACCEPTANCE.md) for
the single synthetic native HTTP upload, per-profile volume backup/restore,
content/mode/scope verification, and paused UI startup gate. Its private E3
uploads archive is independent of the database/editorial fixture checkpoint
above. To repeat against fresh volumes on VM113, transfer
`e3_upload_volume_checkpoint.py` and `volume_checkpoint.py` into the E3 fixture
directory and use a new private output directory and unique eight-character
suffix. The script refuses reused checkpoint paths or restore volume names; it
does not start services or attach restored volumes.

### Задержка чтения профиля

Для короткого замера API на VM113 передайте скрипт на stdin процесса в контейнере
API каждого тестового профиля. Запускайте команду из каталога E8:

```sh
for profile in news recipes finance trend-media; do
    docker exec -i "e3-$profile-profile-api-1" /opt/venv/bin/python - < measure_profile_api.py || exit 1
done
```

Скрипт использует секреты, уже смонтированные в контейнере, и читает запись
своего экземпляра через HTTP. Первый запрос измеряется отдельно. p95 считается
по следующим 25 запросам со свежим TCP-соединением каждый раз. В измерение
входят API и PostgreSQL. Ответы должны принадлежать одной конфигурации.
Для 72-часовой приёмки нужны отдельные измерения при смешанной нагрузке,
включая очереди, подготовку, публикацию через синтетический транспорт и модели.

### Измерения на VM113 27 ноября 2026

Гость получил 12 ГиБ RAM и два vCPU. После восстановления четырёх интерфейсов Postiz
браузер открыл и перезагрузил каждый профиль. Все четыре показали `paused/manual`.
На момент завершения проверки в госте было доступно 3 079 428 КиБ памяти.
В отдельной выборке после прогрева четыре контейнера Postiz занимали 4 744 МиБ
анонимной памяти, четыре Elasticsearch — 1 405 МиБ, четыре Temporal — 510 МиБ.
Это значения `memory.stat:anon`, полученные последовательным чтением cgroup.

Для отдельного запуска классификатора остановили четыре тестовых UI и два
Elasticsearch. Перед запуском было доступно 9 764 484 КиБ при пороге теста
8 703 181 КиБ. Qwen обработал один материал, число OOM kill в трёх измеренных
cgroup осталось нулевым. После возврата служб проверены все четыре UI, их
прежние тома и образы. Критерий A22 остаётся открытым: для его приёмки нужны
одновременная работа четырёх профилей и модельной нагрузки в течение 72 часов.

### Наблюдение за RAM и томом данных извне

`guest_capacity.py <путь-к-смонтированному-тому>` читает счётчики Linux
для всей гостевой ОС и блочного устройства тома. На внешнем узле
`capacity_observer.py` вызывает выбранную команду наблюдения и пишет JSONL
в новый локальный файл. Используйте игнорируемый каталог с ограниченным доступом.
Для гостя с настроенным SSH и проверенным ключом пример команды такой:

```sh
python3 capacity_observer.py --output "$PRIVATE_DIR/capacity.jsonl" --count 4321 --period 60 --timeout 20 --   ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "$TEST_VM" python3 /opt/acceptance/guest_capacity.py /srv/max-postiz-e1
```

На VM113 при отсутствии сетевой карты тот же JSON получен через гостевой агент
Proxmox. Время наблюдения и признак потери связи записывает внешний процесс.
Журнал содержит доступную RAM, OOM kills, свободное место и иноды, накопленные
байты чтения и записи. Скорости считаются между последовательными показаниями
одной загрузки ОС и одного устройства. После перерыва или сброса счётчика
расчёт начинается заново. Смена состояния наблюдения выводится на stdout.
`probe_unavailable` означает потерю наблюдения; причину уточняют по гипервизору.
Данные этого журнала нужно сопоставить с реальной смешанной нагрузкой,
измерениями API и очередей за тот же период.

Срез VM113 от 28 ноября 2026: штатного helper по пути
`/opt/acceptance/guest_capacity.py` не было. Точный helper скопирован в отдельный
runtime-каталог на тестовом томе и проверен по SHA-256
`fe791352ad9caf40d772a4af5c7dab4d5dccdc8872ba77b13ca5ce9c6274245a`. Активный
QGA capacity observer и его короткий интервал описаны в
[`D12_EXTERNAL_MONITOR_WINDOW.md`](D12_EXTERNAL_MONITOR_WINDOW.md). Этот префикс
не заменяет 72-часовое измерение и не содержит app-watchdog результата.

Для новых журналов период между завершениями проб измеряется также на внешнем
узле. Если он превышает полтора периода при малом изменении uptime гостя,
наблюдатель сохраняет оба интервала и отмечает observation_gap. Скорость I/O
через такой разрыв не вычисляется. Reboot, counter_reset и observation_gap
также видны в stdout наблюдателя.

`summarize_capacity_window.py` проверяет минимальную длительность по UTC wall-time
меткам внешнего observer. Guest uptime отдельно остаётся монотонным и непрерывным;
он используется для проверки интервалов и расчёта скоростей. Незначительное
расхождение guest clock rate и host wall time не должно отвергать полный интервал,
но крупное отставание не может пройти capacity gate: для него обязателен
`minimum_guest_elapsed_fraction` из актуальной утверждённой policy, чтобы
отвергнуть полный wall-time span с приостановленным guest clock. Без этого
порога gate остаётся `not_assessed`. Это сводка capacity sample window, она не
закрывает D12.

Для A22-N guest helper дополнительно читает Linux PSI: `cpu.some`,
`memory.some/full`, `io.some/full`, для каждого `avg10/avg60/avg300` и
монотонный `total_us`. A22 observer переносит только полный валидированный
payload; общий D12 parser сохраняет прежний формат и отбрасывает PSI. Для
старых D12 журналов summary оставляет PSI необязательным. Для A22-N запуск
`--require-psi` одновременно требует отдельную пробу реального Docker `data-root`
filesystem: `--require-docker-storage` включается автоматически. В команде также
обязательны положительные `--minimum-docker-root-available-bytes` и
`--minimum-docker-root-available-inodes` из утверждённой capacity policy; без них
сводка остаётся `not_assessed`. Идентичность `data-root`, mountpoint и device
должна быть неизменной во всех пробах. Результат показывает минимум свободных
bytes/inodes отдельно для `/srv/max-postiz-e1` и Docker filesystem. Числовые
пределы PSI этим кодом не назначаются.

The dedicated VM102 A22 observer checks the mount UUID before accessing the
guest helper. It opens `guest_capacity.py` through a no-follow descriptor walk,
requires root:root ownership and non-group/world-writable protected parent
directories and a regular root:root helper file, checks SHA-256
`d31a88bb0537a6e38ffbe38928f2bde7996f79ca475b50832627fe604c7c67ee`, and
compares descriptor and pathname identity before and after executing those exact
verified bytes. It rechecks the mount UUID afterwards. Only stable safe failure
codes are returned; guest stderr and file contents are not logged. The checked
helper hash has a consistency regression. The current Windows test host skips
the POSIX executable guest-loader harness; this is not VM/runtime acceptance.

For `--a22n`, the helper requires DockerRootDir and the active systemd
containerd persistent root to resolve to the exact `/srv/max-postiz-e1` mount,
with the same device as the capacity sample, and checks `findmnt` target plus
UUID against the pinned A22-N volume. The containerd root is resolved from the
running service process and its supported root argument or compiled defaults;
unsupported process arguments or an unpinned on-disk config fail closed. Both
storage roots must share the measured filesystem, so free bytes/inodes are
counted once. Docker 29 may keep image layers under containerd even when
DockerRootDir itself is small. A root left on `/` or moved to another/replaced
mount fails closed. Legacy `read_sample()` and D12 sample fields remain
unchanged.

## VM102 containerd storage inspection and helper probe — 4 December 2026, 00:38–00:52 Europe/Moscow

Read-only QGA confirmed Docker Engine 29.1.3 uses
`io.containerd.snapshotter.v1`; `DockerRootDir=/var/lib/docker` resolves to the
root filesystem `/dev/sda1`, while the systemd `containerd` service is active
with the default `/usr/bin/containerd` process and persistent root
`/var/lib/containerd`, also on `/dev/sda1`. `du` measured 15 GiB at
`/var/lib/containerd`; Docker reports 19 images and zero containers. The
separate `/srv/max-postiz-e1` ext4 volume (UUID
`7d98e85c-89b0-427d-a602-e6918991106c`) has 36 GiB free and already contains
11 GiB under `a22n-news-ru`. No VM configuration, daemon, container or file was
changed. This exposed that checking DockerRootDir alone was insufficient for
this Docker image store. The updated guest helper now checks both storage roots
and records the containerd identity alongside the shared free-space sample. At
00:52 Moscow, the exact pinned current helper bytes were staged temporarily and
executed read-only through QGA on VM102. Its `containerd_storage_sample()`
returned the active root `/var/lib/containerd` on `/`, device `8:1`; the complete
A22-N sample then failed closed with `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH` for
`/var/lib/docker`. Both temporary guest files were removed. This exercises the
Linux helper's actual-containerd path and current fail-closed rejection, not a
storage migration, accepted dedicated-volume operation, or A22-N readiness.

The complete `deployment/e8` Windows pytest run completed 794 passed, 31 skipped
and one existing Starlette/httpx deprecation warning. Skips are Linux/POSIX
filesystem, permission, symlink, flock and guest-loader capabilities plus
unconfigured disposable PostgreSQL/service fixtures. Ruff, `py_compile` and
`git diff --check` passed for the changed capacity/observer modules. This is
local E8 evidence only, not Linux guest-helper or VM acceptance.

### Входная нагрузка смешанного прогона

`run_soak_feed.sh IMAGE_ID OFFLINE_ANCHOR_ID UTC_START` запускает в госте TLS-источник с агентом 0.15.28. Используйте отдельное сетевое пространство тестового экземпляра с `network=none` и адресом `93.184.216.34/32` на loopback, как в E4. Подключите к потребителю только публичный сертификат из вывода команды. Всем четырём потребителям задайте одинаковый UTC_START. Для проверки прогрева и паузы до первого часа выбирайте старт в будущем.

В каждом экземпляре регистрируются источники `feed-00` … `feed-99` по пути `https://93.184.216.34/<profile>/replay/NN`, где profile равен `news`, `recipes`, `finance` или `trend-media`. Источник публикует по десять новых синтетических элементов в начале каждого часа. Повторное чтение внутри часа сохраняет байты, ETag и время публикации. До начала и после 72 часов ленты пусты. Первую временную метку и сертификат сохраните в приватном каталоге прогона. При рестарте календарь должен использовать исходное значение UTC_START.

Для потребителей с журналом `editorial_news.observations` запускайте `soak_ingestion.py --dsn-file PATH --instance INSTANCE --profile PROFILE --start UTC_START --hour H --poll-seconds S` с учётной записью для чтения. Отчёт сверяет час, URL и источник каждой записи с 1 000 ожидаемыми элементами и показывает пропуски, дубли и p95 фактически обнаруженных записей. Для других форматов журналов требуется соответствующее чтение их фактических квитанций. Приёмка A22 дополнительно требует четыре готовых материала каждый час, восемь результатов проверки синтетических адресатов, наблюдение ресурсов, очередей, API и отказов за тот же непрерывный период.
### Управление 72-часовой нагрузкой

Сначала прогоните сбор локально. `rehearse_soak_collectors.py --database-map PATH --raw-root DIR` запускает четыре штатных процесса 0.15.28 параллельно. В JSON-файле перечислите `news`, `recipes`, `finance`, `trend-media`, для каждого задайте пути `control_dsn_file` и `events_dsn_file` к двум разным локальным тестовым PostgreSQL. Требуются восемь отдельных БД с окончанием `_fixture` или `_test`. Для короткой диагностики есть `--sources 1`; по умолчанию проверяются все 4 000 входов. Этот сценарий использует синтетический HTTP-транспорт и реальные сборщики, C05, права, PostgreSQL и CAS.

На VM113 `soak_controller.py --plan PATH --start UTC --journal JSONL` запускает четыре подготовки параллельно каждый час, начиная через `preparation_offset_seconds` после публикации свежей порции. Для короткой репетиции задайте `--hours 1`. Каждый полный час проходит по настоящим часам. Каждую минуту контроллер читает ресурсы гостя, API каждого экземпляра и очереди. Внешний `capacity_observer.py` продолжайте с другой машины на том же интервале. Журнал создаётся новым файлом, синхронно сохраняет начало каждой команды и результат. Таймаут команды с возможным побочным эффектом требует сверки; старый запуск не переисполняется. В случае пропуска часа последующая нагрузка сохраняет исходное расписание.

Свободное место на томе проверяется перед новой подготовкой и в минутных замерах. Порог в байтах задаёт `min_free_volume_bytes`, запас свободных инодов — `min_free_volume_inodes` (по умолчанию 128). При достижении значений ниже порога контроллер фиксирует причину.

Локальный план хранит `volume`, `min_free_volume_bytes`, `preparation_offset_seconds` и `profiles` с четырьмя объектами. Каждый объект задаёт `instance_id` (для проверки API — `e8-soak-<profile>`), `prepare_timeout` в секундах и шесть ролей ниже. Для каждой роли указываются точные 64-символьный `container_id` и `image_id` вида `sha256:…` работающего контейнера. Роли могут разделять контейнер внутри экземпляра; каждый профиль должен иметь собственные контейнеры. Контроллер проверяет wheel и сетевую изоляцию перед каждой командой. На Linux в остальных ролях поле `argv` — массив аргументов `docker exec` без оболочки. Отдельные элементы `{start}`, `{hour}`, `{profile}` подставляются контроллером.

| Роль | Команда и измерение |
| --- | --- |
| `ingestion` | `soak_ingestion.py` с `--report-only`, DSN, экземпляром, профилем, UTC старта, номером часа и poll-интервалом. |
| `prepare` | Штатная подготовка конкретного профиля сохраняет черновик в его Hub БД; после проверок возвращает JSON с `state=ready`, `draft_id`, `profile`, `instance_id`, `hour`, `evidence_sha256`. Закрепите в плане образ и команду этой интеграции. |
| `verify_prepare` | Отдельное чтение источника и Hub. Зафиксированный на диске `soak_verify_<profile>.py` должен совпасть по SHA с подключённым в контейнере. Поле `arguments` содержит только его аргументы. Для news передаются три файла DSN, `--settings-root`, `--instance`, `--profile-revision {profile_revision}`, `--observation-id {observation_id}`, `--draft-id {draft_id}`, `--start {start}` и `--hour {hour}`. |
| `dispatch` | Контроллер вызывает `/run/e8/soak_dispatch.py` по точному draft ID. Задайте `settings_root`, `inbox_dir`, `dsn_file` и `E8_SYNTHETIC_TRANSPORT=1` в среде контейнера. В настройки тестового Hub входят два тестовых адресата MAX/Telegram с идентификаторами из `soak_dispatch.py`. |
| `backlog` | Контроллер читает очереди в транзакции PostgreSQL REPEATABLE READ READ ONLY. `dsn_file` задаёт путь к приватному файлу роли наблюдения. Для прежних планов путь берётся из аргумента `--dsn-file`. Пороги задают `max_jobs` и `max_routes`. |
| `api` | Контроллер передаёт собственную копию `measure_profile_api.py` в проверенный контейнер профиля. Файлы ключа, владельца и организации читаются внутри контейнера. После прогрева выполняются 25 аутентифицированных чтений. Превышение p95 сохраняется в журнале и проваливает проверку. |

Для нативных ролей используйте раздельные БД/тома. `soak_seed.py` регистрирует только тестовые источники/политику опроса на выделенной новой паре БД, верхнеуровневый профиль остаётся paused/manual. Службы подготовки должны использовать их журналы, сохранять профильные доказательства прав и качества, а для медиа также C05/QA. Проверка штатного Hub publisher через независимые локальные inbox подтверждает ровно одну попытку и повторное чтение тела и медиа по идентификатору сообщения. Изолированная проверка транспортов не подтверждает готовый материал, пока подготовка не связана с этими конкретными источниками и квитанциями.

Для свежей БД Hub запустите `soak_hub_setup.py --source PINNED_SOURCE_TREE --app ISOLATED_APP_JSON --root NEW_SETTINGS_DIR --inbox-dir NEW_INBOX_DIR --dsn-file PRIVATE_HUB_DSN --profile PROFILE`. Команда требует отдельную пустую PostgreSQL с окончанием `_fixture` либо `_test`, создаёт в канале `main` 100 источников с теми же RSS endpoint и доказательствами прав, что у сборщика, и регистрирует два синтетических адресата. Файл `--app` определяет редактор и модели. Сохраните его хеш и соответствующую конфигурацию моделей как часть доказательств прогона.

`soak_dispatch.py` и `soak_inbox.py` должны быть смонтированы read-only в `/run/e8` контейнера публикации. `--dsn-file` содержит URL выделенной Hub БД. Роли подготовки требуется отдельный разрешающий режим тестовой подготовки, ограниченный экземпляром, версией, входами и выключенными внешними адресатами. Разрешение на опрос RSS имеет собственный журнал.

В ответе подготовительной команды передайте `material_id`, `story_id`, `draft_revision`, `draft_content_sha256` и поля для поиска профильного доказательства. Контроллер сравнивает эти значения и `evidence_sha256` с результатом независимого чтения. Для news проверяются фактические байты текста, метаданные и права входного материала, связи Story/Material, каноническое содержимое и сохранённая ревизия Draft. После этого dispatch сверяет повторно содержание и ревизию, а для обеих платформ — frozen snapshot и принятое сообщение. Отсутствие профильного валидатора блокирует запуск полного смешанного контроллера.

Короткая репетиция на VM113. `bash run_four_collectors.sh <news-worker-image-id>` поднимает четыре независимых сетевых пространства без маршрута наружу, ждёт общей публикации 4 000 новых RSS элементов и сохраняет квитанции из PostgreSQL; после проверки контейнеры останавливаются, данные сохраняются. Команда `bash run_soak_routes.sh <agent-image-id> <settings-source-0.15.28>` создаёт ещё одну пустую БД и проверяет один целиком синтетический русский транспортный материал через два независимых inbox. Этот второй запуск использует offline editor из app.example и измеряет именно обработку двух маршрутов.

### News preparation in the isolated E8 run

`soak_news_prepare.py` reads the news fixture's registered revision and its
hourly RSS observation, verifies the preview evidence, then invokes 0.15.28
`ingest` and `edit_story` in the profile's dedicated synthetic Hub. Invoke it
inside the isolated test namespace with these arguments:

```sh
python soak_news_prepare.py --root "$HUB_ROOT" --dsn-file "$HUB_DSN_FILE" \
  --inbox-dir "$INBOX_DIR" --control-dsn-file "$CONTROL_DSN_FILE" \
  --events-dsn-file "$EVENTS_DSN_FILE" --permit-file "$PREPARE_PERMIT" \
  --journal "$PRIVATE_JOURNAL" --start "$RUN_START_EPOCH" --hour "$HOUR"
```

Create the private journal directory and supply a fixture permit containing
`scope` (`synthetic-news-prepare`), `instance`, `revision`, `start` (UTC epoch
seconds) and `hours` (1–72). The same hour, source and evidence are recorded
before editing. An interrupted attempt or an already claimed hour requires
reconciliation. A successful preparation identifies the source observation,
native material, story and exact draft revision. The next stage independently
checks this evidence before any synthetic dispatch. With the offline editor,
an English item stops at `OFFLINE_TRANSLATION_UNAVAILABLE` and the edit job
retains the failure for inspection.

The pinned model runner's `news` setup phase additionally invokes
`seed_news_translation_review.py`. It appends a new paused/manual fixture
revision whose exact synthetic source terms permit `full_translation`, stores
and reads those terms through the instance C05 volume, and provisions a
dedicated PostgreSQL login limited by RLS to that instance's review claims.
The original fixture revision and rights remain intact. The run phase requires
native preparation to return `review_required` with
`TRANSLATION_EDITOR_REVIEW`; `soak_news_translation_review.py` then calls the
0.15.28 `ArticleQuality.check_candidate` against the exact title/body already
stored in the immutable native `DraftRevision`. It verifies byte-equivalent
candidate readback, source and terms assets, and C05 quality evidence. This
stage does not edit the draft, change native checks, approve, dispatch, or
publish. Rejection is terminal and unknown model outcomes require reconciliation.
The `translation-review-only.json` receipt records only redacted IDs, hashes,
review status, and zero external effects. Setup-only execution and local tests
do not imply a full model run.

### Независимая проверка синтетического медиа

Для заранее известного материала профиль может закрепить SHA-256 готовой
квитанции `synthetic-media-review-v1`. Для будущего результата генерации
профиль заранее закрепляет в `rights.evidence_hashes` две разные записи:
SHA-256 лицензионных условий и SHA-256 документа C05
`synthetic-media-review-authority-v1`. В документе хранится открытый ключ
Ed25519 независимого проверяющего и область его полномочий (экземпляр,
источник, вид медиа и хеш условий).

После генерации независимый проверяющий подписывает `synthetic-media-review-v2`
для точного задания, выбранной темы, редакционной ревизии, часа, готового файла
и текста. Подписываются UTF-8 байты JSON с сортировкой ключей,
`ensure_ascii=False` и разделителями `,` и `:` без пробелов. В C05 сохраняется
`synthetic-signed-media-review-v1` с подписанным объектом, ссылкой на
публичные полномочия и подписью в base64. Валидатор повторно читает байты
обеих записей и сверяет подпись со своей реконструкцией ожидаемых полей.
Закрытый ключ остаётся у независимого проверяющего. Выдача решения о правах,
визуальном качестве, соответствии теме и дублях требует проверки самого
материала.

### Trend-media: prepare-only native variants

`soak_trend_media_variants.py` is the prepare-only continuation after native
`soak_native_prepare.prepare_item` has returned a `ready` receipt for the exact
Hub draft. It reruns `soak_verify_trend_media.py` against the pinned profile
revision, selection, completed job, C05 asset, replayed byte QA, rights and
independent signed review. It then rereads and stages the content-addressed C05
bytes under the isolated Hub `media_dir`, calls native `make_variants`,
`check_media`, and `revise_variant` for exactly the synthetic MAX and Telegram
targets, and verifies both stored revisions against the original draft and
asset hash.

The local contract suite also invokes the complete `prepare_reviewed_variants`
orchestration with a synthetic Hub session and fake C05 reader. It checks exactly
two revisioned `review_pending` variants, exact read-back hashes, and zero approval,
dispatch or transport; read-back mismatch and failure on the second update remain
reconciliation stops and are not retried. These fakes verify orchestration shape,
not real C05 rights, PostgreSQL transactions or delivery.

The command requires `E8_SYNTHETIC_TRANSPORT=1`, the no-default-route fixture
namespace, the exact same `--root` and `--settings-root`, separate disposable
PostgreSQL DSNs, and a private `--prepared-file`. It writes only review-pending
variants: it does not approve, create dispatch rows, or call a publisher. An
existing variant, approval, dispatch, changed source revision, unsigned review,
or a partial variant update requires reconciliation; do not retry automatically.
No live trend-media acceptance is implied until the scoped rights and
independently reviewed C05 evidence are present for the exact topic and job.

After an interrupted two-target update, run the same command with
`--inspect-only` and the original pinned evidence/receipt. It requires the Hub
`state_dir` to exist already; a missing or symlinked directory is rejected
before the native Database constructor can create it. This mode declares the
Hub transaction read-only and classifies each target as `unchanged`,
`exactly_applied`, or `conflict` only when the current native snapshot and its
complete revision history match the expected `make_variants` and
`revise_variant` records. It reads and hashes the staged content-addressed
asset but does not create directories, stage bytes, call a Hub mutation, resume
preparation, approve, dispatch, or publish. Its receipt always has
`publishable=false` and `resume_authorized=false`. A conflict, missing staged
asset, approval, dispatch, changed evidence, or database error remains a
reconciliation stop; this inspection does not authorize a retry.

### Почасовые архивные котировки финансового стенда

При подготовке финансового стенда `seed_news_model_acceptance.py --profile finance --hours 72`
закрепляет хеш каждой синтетической партии в `permit.json` и записывает первую
котировку. Скрипту нужен временный `facts-admin.dsn` для локальной тестовой БД.
После выдачи ролей он удаляет этот файл. Для чтения подготовки и проверки
используется `facts.dsn`. Закрепите `finance_source_policy_sha256` из отчёта
подготовки в `EDITORIAL_FINANCE_SOURCE_POLICY_SHA256` и передайте путь
`finance-source-policy.json` через `EDITORIAL_FINANCE_SOURCE_POLICY_FILE`.

Для последующих часов укажите в секции finance плана контроллера `fact_writer`
с полями `container_id`, `image_id` и `state_dir`. Контейнеру нужны том
экземпляра, `facts-writer.dsn`, `EDITORIAL_INSTANCE_ID`,
`E8_SYNTHETIC_TRANSPORT=1` и скрипт `/run/e8/seed_historical_bulletin.py`.
Контроллер вызывает запись перед подготовкой материала. Квитанция допуска
фиксируется вместе с партией, повтор сохраняет единственный факт, а попытка
записать будущий или пропущенный час завершается до изменения хранилища.
Приёмка часа требует независимой проверки материала и квитанций двух
синтетических адресатов.

27 ноября 2026 года на VM113 проверен почасовой писатель из `60ec0e5`, SHA-256 архива `ca9f30e24060aa78a67228a935ff25655c217bf90f943ce891c892a80b21cd47`. В отдельной тестовой БД PostgreSQL два вызова для одного текущего интервала дали одну строку. Поля исходной котировки сверены с C05. Попытки записать предыдущий и следующий интервалы завершились до создания файлов. В этой функциональной проверке начало интервала было задано часом ранее. Длительность наблюдения не засчитывается в A22.

Перенос исходников коммита `5f7ab3e52fbecca920114ab43e979c0aefb8f70c` проверен на VM113. SHA-256 архива `b8b9ca2e5210154466bd245baec5fd0c12478c759edaa19dd7e5c31010089c61`, размер 8 238 368 байт. На приёме извлечены и проверены 2 363 файла, суммарно 33 980 565 байт. Из извлечённого дерева пять тестов `test_volume_checkpoint.py` прошли в Linux-контейнере агента 0.15.28 с отключённой сетью, включая отклонение символической ссылки.

### Проверка языка русского NEWS после D12 окна

Это post-soak model diagnostic; он не заменяет intake-gate. Для любого включённого
RSS/HTML/JSON-источника до сбора задайте проверенный
`article_url_policy` (`origin` и непустые `path_prefixes`). Старый включённый
web-source без политики требует явной миграции и может быть отклонён при загрузке
конфигурации до опроса; collector дополнительно fail-closed с
`SOURCE_ARTICLE_URL_POLICY_REQUIRED`. Статья вне точного HTTPS origin/path scope
получает `SOURCE_ARTICLE_URL_OUTSIDE_POLICY`. RU intake сохраняет
язык парсера и статический source hint отдельно; до dedup/material/preparation writes
неопределённые записи получают аудируемый `SOURCE_LANGUAGE_UNCERTAIN`, явный
нерусский язык или нерусская кириллица — `SOURCE_LANGUAGE_NOT_RU`. Title и body
оцениваются отдельно: title требует 6 букв, одного русского маркера и 80% кириллицы;
body — 30 букв, двух маркеров и 80% кириллицы. Preview использует
`NEWS_RU_TITLE_LANGUAGE_UNCERTAIN` или `NEWS_RU_TITLE_NOT_RUSSIAN` для заголовка.
Intake и preview используют общий classifier/script helper; audit entity ID хранится
как SHA-256 fingerprint, parser language — как короткий нормализованный base tag.
Отсутствующий, некорректный, `auto` или `und` parser tag означает отсутствие сигнала,
а не нерусский язык; достаточные независимые title/body признаки могут подтвердить
русский текст. Явный конфликт тега и текста остаётся неопределённым; неоднозначный
текст карантинируется.
Проверяйте эти
reason codes и наличие `source_language_quarantined` / `source_language_verified`
отдельно от результатов модельного harness.

Актуальное уточнение NEWS RU от 11 декабря 2026: body threshold в intake/preview
снижен до одного русскоязычного маркера через явный marker profile `news_ru`,
который также выбирает отдельные RU/BG словари. Общий helper для остальных вызовов
сохраняет прежние словари и порог два. Исторический диагностический абзац выше отражает прежний порог. Новый
порог — эвристика: один русский маркер при отсутствии известных foreign markers
не доказывает язык. Неучтённый кириллический язык может пройти; intake gate не
разрешает preparation или publication и не заменяет независимый language review.

Для четырёх синтетических языковых примеров подготовлен
[`NEWS_LANGUAGE_ACCEPTANCE.md`](NEWS_LANGUAGE_ACCEPTANCE.md). Harness использует
оба production model alias, но не касается БД, черновиков или адресатов. Запускайте
его только после текущего D12 окна на отдельном синтетическом NEWS профиле; это
диагностика языкового gate, а не полная приёмка потока или публикации.

### Проверка независимого редактора NEWS на VM113

27 ноября 2026 года Ministral через OpenCode 2.0.17 и агент 0.15.28 вернул JSON с отказом для обоих отдельных контрольных текстов. В первом варианте исходные двенадцать отремонтированных опор превратились в 120 заменённых. Во втором варианте сохранены количество, ремонт и отрицание замены. Для второго получены замечания `missing_evidence_for_claims`, `insufficient_originality` и `potential_duplication`. SHA-256 второго сохранённого ответа — `7bb1a54ce4edff249f5c96ef519279121b362dfe264a4658f3b7ea1fcfa501a3`. Контроль передавал заголовок, тело и идентификатор источника. Поле `claims` с цитатами в этом примере отсутствовало. Причинную связь между пропуском поля и ответом модели эксперимент не проверял. По двум отказам различение корректного и искажённого текста подтвердить не удалось.

На отдельном новом стенде NEWS применена редакция прав на тестовый перевод с сохранением условий в C05, создана ограниченная роль журнала PostgreSQL. Все пять TCP-правил гостевого кластера требуют SCRAM. Роль успешно вошла с выданным паролем, случайный неверный пароль был отвергнут, флаги superuser и bypassrls выключены. В момент проверки в журнале роли было ноль записей. Доступ к БД и вердикт модели проверялись раздельно.

## Container log retention

The generated instance and control-plane Compose files, profile API and Postiz fixture
set Docker's `json-file` rotation to three files of 4 MiB per container. These options
take effect when Docker creates a container. On VM113 `python3 check_log_rotation.py`
exercises the setting with synthetic stdout, a pinned agent image and no network.
The test checks that the oldest marker disappears and the last marker survives.
Editorial history, approvals, dispatch outcomes and hashes are stored separately in
PostgreSQL and the artifact store.

## Измерение памяти при смешанной нагрузке

Раз в минуту контроллер пишет `workload_memory` для контейнеров, указанных по полному
ID в ролях профилей. Роли одного контейнера объединяются в одну запись. Для отдельного
модельного контейнера в план профиля можно включить роль с его `container_id`.
Сохраняются время запуска, сумма RSS процессов, количество измеренных процессов,
анонимная память и файловый кеш cgroup, текущая и пиковая память и счётчик OOM.
Сумма RSS может учитывать общие страницы несколько раз. Пик cgroup относится ко всему
сроку жизни контейнера. Для оценки прогрева сопоставляйте последовательность измерений
с началом генерации и идентификатором запуска. Пропуск измерения отражается в результате
прогона. На VM113 применяется cgroup v2.

Запись дополнительно включает `memory_limit_bytes` для конечного `memory.max` либо
`memory_limit_unlimited: true` при буквальном `max`. Если ядро экспортирует счётчики,
добавляются `memory_events_max/high/oom`, `inactive_file_bytes`, `active_file_bytes`,
`shmem_bytes`, `workingset_refault_anon_events` и `workingset_refault_file_events`, а
также `memory_swap_current_bytes`. Отсутствующие необязательные cgroup-ключи и файлы
не записываются как нулевые значения. Refault — число событий, не байты. `inactive_file`
служит индикатором потенциально вытесняемого файлового кеша; сам по себе он не доказывает
доступный запас памяти. Оценивайте его вместе с гостевым `MemAvailable`, PSI, swap-in/out,
`memory.events` и рабочей нагрузкой. Существующие RSS/anon/file/current/peak/OOM-поля и
формат записей `workload_memory` не меняются.

## Штатный Linux-прогон 0.15.28

27 ноября 2026 года закреплённый исходный архив прошёл `scripts/check.py --postgres --test-timeout 21600`
в Linux-контейнере со штатной песочницей Chrome и изолированным PostgreSQL. Все этапы команды завершились
успешно. В JUnit XML 8 689 тестов, из них 8 668 прошли, 21 пропущен, ошибок и падений 0.
Условия пропусков включают PowerShell, делегированный cgroup v2 и отдельную конфигурацию Owned Monitor
PostgreSQL QA. SHA-256 сводного отчёта `a3fdc499cc5f81375b37be35001a73342f3cbcb0df31f0e78eea7bb9159dfa37`,
JUnit XML `75648784d6c1ca5670f9b0afa87721022d050eaab778163fb466da42935ce9f7`.
Этот прогон относится к исходнику агента с SHA-256 `7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`.

До запуска смешанной нагрузки контроллер читает конфигурацию отправителя и его БД.
Он сверяет 100 адресов источников, обе привязки MAX/Telegram и идентификатор работающей БД
(имя, OID и время запуска PostgreSQL). Наблюдатель очереди должен увидеть те же привязки
и БД даже при пустой очереди. После перезапуска PostgreSQL текущая проверка потребует
повторной сверки. Перед отправкой синтетического материала контроллер также передаёт
отправителю проверенный идентификатор БД. Черновик с прежней попыткой доставки
отклоняется до подготовки вариантов.

### Дополнительные проверки пропущенных тестов 0.15.28

На отдельном loopback-кластере PostgreSQL 17.11 с именем `codex-max-monitor-qa`
прошли все 12 тестов `test_monitor_configuration_postgres.py`. Использованы тот же образ
агента и порт 55449 в изолированном сетевом пространстве без внешнего подключения.
Хеш XML `2cf3f5e58df8a4fd9dd5b1a482bd5e995d4e6c4fd328dc46e934700bb191a817`.
На Windows дополнительно прошли три пропущенных Linux-прогоном теста PowerShell
(проверка установщика, маркера прежнего Postiz и mock-управления питанием).
Хеш XML `e46500601321af8d86967e5424260f466ba8cd4bc9c1656327215cd021b35328`.
Для шести тестов владения деревом процессов требуется отдельный Linux cgroup с делегированием.

The pinned model runner has a dedicated Russian no-translation variant:
`run_news_model_fixture.sh setup BUNDLE MODELS news news-russian`, followed after
setup by the same command with `run`. It composes the production NEWS worker,
OpenCode sidecar, and per-profile model gateway with an E8-only synthetic storage
overlay; MADLAD is removed. The RU RSS fixture contains exactly one eligible primary,
its older mirror, and three language-gate rejections, so the persistent worker can
claim only the authorized observation. The observer waits for the worker's durable
completed claim, independently rereads its exact draft/revision, and never calls
`prepare_one`. It also reads both durable `language_check` receipts and validates each
against its exact 0.15.28 OpenCode request/response files, model, context, result and
SHA-256 values. Observer transactions against the control and NEWS databases are
read-only. The worker tick is bounded at 300 seconds and the isolated container is
paused after read-back and inference-free mirror/primary replay before synthetic
dispatch. Do not run this variant during the current D12 observation window. It has
not yet been executed on PostgreSQL/models/VM113.
After the independently verified draft, the same runner performs the synthetic target
dispatch/read-back described below.

The read-back waits up to 3,600 seconds for the exact v9 claim in short read-only
PostgreSQL transactions. It exits immediately on a terminal refusal or a revision
mismatch. The NEWS RU fixture allows 900 seconds for each OpenCode request
within that overall wait limit. The observer never restarts the worker or
inference.

For the `news-russian` variant, the runner proceeds from the verified draft to the
native `soak_dispatch.py` path using its exact revision and hash, then verifies a single
read-back in each isolated MAX/Telegram inbox. A failed or unknown result stays in the
disposable fixture for reconciliation; do not retry the same draft. This does not
contact real destinations.

The `news-russian` variant routes OpenCode only to the production per-profile
`model-gateway` using `news_opencode_native.configure`, a unique synthetic token, and
a policy allowing only `qwen35-9b` plus `qwen25-coder-7b`. The worker/OpenCode network
namespace joins three dedicated internal DB networks plus the internal `profile_model`
network; the gateway alone also joins the private model-router backend network. The
database and worker have no route to `llama-router`, no gateway port is published, and
MADLAD is absent. The E8 overlay uses private per-run bind directories for writable
OpenCode state so the pinned UID 10001 can persist exact request evidence. Images are
built from the verified 0.15.28 editor image with build networking disabled. These are
harness safeguards; runtime network/token probes still require execution after D12.
Each setup gets a random E8 project ID stored in its fixture. Failed setup cleanup is
armed only after that invocation created the fixture directory; successful setup keeps
its resources for the following run. Run cleanup is armed only after the recorded DB
container ID, digest, name, owner label and network mode match the fixture; it runs
before Compose config/build and removes only resources under that unique project ID.

The NEWS RU runner uses the profiles Compose file first so offline builds resolve
their context to the checkout root. The router reads its entry point and lock from
the supplied model bundle. Setup creates the project-owned internal backend
before Compose attaches the router and gateway to it. The launcher checks the
local editor image ID before using its content-addressed tag in BuildKit.
The pinned OpenCode 2.0.17 client adds `store: false` to native streaming calls.
The gateway accepts and removes this exact value before forwarding the request.
Other values still fail request validation.
Successful SSE completions pass through as chunks arrive. The gateway holds the
profile's concurrency slot until the stream ends or disconnects. Transfer failure
or a response exceeding the byte limit aborts the stream before a successful
HTTP end. The NEWS claim preserves the resulting unknown outcome.

After the observer verifies a draft, the runner feeds the mirror/replay script
through stdin to the running worker. This works with a read-only container root.
The runner then pauses the worker before calling the synthetic dispatch check.
Before removing the disposable PostgreSQL container, cleanup exports
`news-attempts.csv` with counts by durable claim state, stable error code and
event type. It excludes prompts, model output and event payloads. A failed
query keeps its private error log and does not publish a completed CSV.

On VM100 the two-CPU run completed language checks, classification and draft
generation. The independent Ministral review did not return before the
0.15.28 client's 600-second limit. The durable attempt was blocked and the
database showed no draft or dispatch. For a fresh VM100 run with verified CPU
headroom, use `LLAMA_ROUTER_CPUS=4`. The two-CPU default remains available for
VM113 acceptance.

The four-CPU run completed the Ministral editorial call in 503 seconds of
prompt evaluation and generation. Ministral declined the draft. The independent
replay on a read-only PostgreSQL copy found that Hub had appended `checks`
after the model received its candidate. The worker now excludes that field
from the model evidence hash and includes it in the immutable draft hash.
Verified evidence for a held draft preserves `review_required`. The dispatch
observer still requires an accepted verdict and zero checks. The archived run
remained blocked with zero dispatches. Its read-only replay receipt is
`data/check-runs/news-ru-cpu-vm100-20261201/r9-rejected-review-receipt.json`
with SHA-256 `0b4427b8d399903448c4f9677560b026d9833c1ea37efa3f7c407abcb1a1a9f5`.

The fresh NEWS RU fixture uses a short source bulletin with attributable
statements. Its primary item and mirror share the same content. The synthetic
environment and source terms remain in the fixture metadata, and the English,
mixed-language and too-short controls still exercise the intake gates.

The next four-CPU run on VM100 produced a Qwen draft with
`CLAIM_NOT_IN_BODY` when checked with the native agent validator. The
Earlier NEWS RU fixtures appended `prompts/NEWS_MODEL_EVIDENCE.md` to their copy of
the pinned editor prompt. Each claim must quote the draft body verbatim
and cite a verbatim excerpt from the corresponding source. The fixture
records `editor_prompt_sha256` in `seed.json` and verifies it before
starting the model run. The acceptance check still requires an independent
accepted verdict and an empty list of deterministic checks.

On VM100 the next draft used four verbatim claims and one source. The native
validator returned `MISSING_SOURCE_LINK` because `body` contained no URL. The
fixture prompt now calls for a separate source line inside `body`, including
the exact scheme and path. The validator and independent review remain required.
The preceding VM100 attempt stored `blocked_unknown` with
`OPENCODE_GENERATION_FAILED` after 600.118 seconds from session binding, with
no completed review response, persisted draft, or dispatch.
The next four-CPU run reached the same unresolved state after 600.113
seconds. The 16-vCPU VM100 can rehearse six router threads with the matching
Docker quota. The journal and deadline remain unchanged. VM113 retains
its existing budget.

The six-CPU VM100 run verified the Docker quota and six llama.cpp threads
with one model slot and the same 7 GiB limit. It completed both language
checks, Qwen classification and draft, and Ministral review without
translation. The draft had a source URL and all exact citations, so the
deterministic editorial checks were clear. Its body copied all 30 words
of the source verbatim. Ministral declined the draft after 435.491
seconds. The worker saved one draft and `review_required` with zero dispatches.
The next prompt explicitly separates original attributed prose from verbatim
evidence fields and uses the collector's saved source snapshot for review.

An independent read-only PostgreSQL copy on VM100 matched the held draft's
first revision and SHA-256 against its durable claim. Native review journal
replay reproduced the rejection under the strict gate and read back
`review_required` with `EDITOR_REVIEW_REQUIRED`. Hub contained zero approvals
and dispatches. Replay made zero model calls. The copied PostgreSQL process
had a new database scope, so it was used only to inspect the historical draft.
The redacted receipt
`data/check-runs/news-ru-cpu-vm100-20261201/r12-6cpu-rejection-readback.json`
has SHA-256 `7a6b1702cbee6ee24dad2b2d7a782d109dfaf1c4fa170c13631360744c3e372e`.

NEWS replay verifies the native create and generate HTTP status codes, the
raw byte lengths and SHA-256 values, the shared request prompt and session
binding, and the final text receipt. It rereads journal files before
returning a verdict. Four synthetic mismatches are rejected even when the
outer file digest matches. The tightened verifier reproduced the same held
revision on the read-only VM100 copy, with zero new calls or dispatches.

The next six-CPU run produced an original draft with an exact source URL and
three supported claims. Ministral was still generating when the 600-second
OpenCode limit elapsed. The fixture saved `blocked_unknown` after 600.120
seconds with zero Hub drafts and dispatches. A new isolated NEWS RU fixture
uses the 900-second client limit. The gateway idle timeout, one-hour read-back
limit and durable unknown rules remain in force. A positive read-back on
both synthetic routes is still required.

The worker and E8 verifier hold a NEWS RU draft when the source's full word
sequence appears in its body. Unicode normalization, case, punctuation and
whitespace changes do not bypass that check. The worker records
`NEWS_SOURCE_REPRINTED` alongside native checks and keeps the original
draft and model receipt hashes. On the read-only VM100 clone, both paths
rejected the historical copy with zero approvals, dispatches or model calls.

The VM100 run with the 900-second setting passed the intake and both native
language checks. Ministral returned a refusal in 496.099 seconds for a
draft that still copied the entire source. PostgreSQL held one draft and
zero dispatches. The new synthetic bulletin provides more attributable
details than a short draft can reasonably cover. Its mirror preserves the
same text and URL. The draft prompt puts verbatim source quotes in evidence
fields and asks for a shorter original summary in the body.

The longer bulletin was also copied verbatim by Qwen. New NEWS RU fixtures
use the native channel limit of 360 characters, including the complete
source URL. The prompt asks for up to two supported claims in a two-sentence
summary. The native length gate and the separate full-reprint check both
apply. The scoped local regression passed 78 tests, with two skips for
disposable PostgreSQL. The preceding broader Windows run on `cef4259`
passed 1,635 tests across profiles, E8, and the E2 router, with 75 skips
for Linux features or separate databases and service fixtures.

VM100 R18 classified the dated fixture, wrote a draft and received a
`review_required` verdict. The draft omitted the press-office attribution
and repeated a source sentence. The reviewer also misread the numeric
`published_at` and reported that it could not verify the synthetic URL by
network access. The run saved both model responses and an exact draft.
PostgreSQL shows one material, one draft and zero dispatches. The generator
recorded zero translation calls. Both synthetic delivery read-backs remain open.

NEWS RU draft and review now receive `source_publication_time_utc` alongside
the original `published_at` epoch. Native journal replay checks the original
context hash, the exact model context hash and the deterministic UTC rendering.
Older receipts keep their original replay path. The collector verification covers
live access to the source. Independent model review checks facts and links against
the saved source snapshot. The next synthetic story gives explicit attribution.

VM100 R19 confirmed the exact UTC field in both model requests. The draft
repeated the whole source despite including the requested attribution and
URL. Ministral returned a refusal. The durable claim is `review_required`,
with one saved draft, zero translations and zero dispatches. Both synthetic
delivery read-backs remain open.

The next NEWS RU fixture uses the short profile-specific prompt as its complete
editor instruction. It illustrates how a public paraphrase and its exact
supporting quotation differ. The exact 0.15.28 OpenCode adapter, independent
review and deterministic full-reprint check continue to apply.

VM100 R20 produced an original summary and saved one draft. Ministral
flagged that a tactile plan prepared for the first group was presented
without that restriction. The durable decision remains `review_required`.
The run ended with zero translations and zero dispatches.

The VM101 full 0.15.28 PostgreSQL regression on `9e450a2` passed 8,682 tests
in 1:45:46. Six tests were skipped for unavailable delegated cgroup v2
and three for unavailable PowerShell. The passing report SHA-256 is
`afb725fba8ad7b6039977b0f692e799732684a5ac280f0fd26f84a41ba9e5048`.

The VM100 briefing run returned HTTP 200 with an incomplete JSON string
from Ministral. The llama.cpp trace recorded `n_ctx_slot = 4096` and
`truncated = 1`. The durable claim is `blocked_unknown` with
`INVALID_EDITOR_RESULT`; the run left zero drafts and dispatches. Peak
router cgroup memory was about 4.26 GB and no OOM kills were observed.
A fresh rehearsal can select the 6,144-token router context alongside
the shorter briefing. Its deadline and editorial gates still apply.

The first 6,144-token run stopped before drafting. Qwen replied with
`task_type` and an enclosed `result`, so the native classifier rejected
the response as `NEWS_CLASSIFICATION_INVALID`. The durable outcome is
`blocked_unknown`, with zero drafts or dispatches. The prompt now requires
the fields for one task at the root of the object. The classifier,
deadline and terminal-attempt gates remain in force.

The disposable runner provisions the synthetic Hub/control/NEWS databases
inside one PostgreSQL container. The Russian NEWS worker gets the existing
per-instance SELECT-only control role. Its administrative control DSN is used
only by separate synthetic setup and verification commands. The worker's Hub
DSN now uses a dedicated prepare login. A disposable PostgreSQL test exercised
the native ingest, edit claim, draft revision and job completion path. SQL
attempts to approve, dispatch, schedule a draft, queue a publication job or
change the destination were rejected. Compose/model acceptance remains open.

The worker and replay open the NEWS events connection in autocommit mode.
Each claim or receipt operation owns an explicit transaction, so the claim is
visible to another PostgreSQL session before language inference starts.
VM100 PostgreSQL 16.15 confirmed the claim remains `blocked_unknown` after
a simulated loss of the model response and a fresh worker connection skips it.
The continuous worker configures its scoped registry login with a read-only
session default and autocommit. Registry lookups release their relation locks
before inference, so they can coexist with PostgreSQL schema maintenance.
The leader check and the independent health probe interpret both halves of
the 64-bit advisory key as unsigned PostgreSQL OIDs. The worker rechecks
leadership at each cycle and before and after each model call. Loss of the
lock blocks further calls and prevents the completed response from advancing
the draft.

On 1 December 2026, the isolated VM100 NEWS RU setup ran against PostgreSQL
17.11 with the exact 0.15.28 wheel and verified E0 source archive. The collector
used the registry's existing per-instance poll login. Both leases ended in
`committed/success`. The Cyrillic topic shared by the Hub and collector
admitted one primary observation and its linked mirror, while the English,
mixed-language and too-short controls kept their rejection causes. The RU
OpenCode configuration asks both aliases for `json_object`. The Qwen profile
also pins `chat_template_kwargs.enable_thinking=false`, as used by the earlier
pinned E8 model fixture. The gateway accepts only that template option for Qwen.
The worker still validates the exact verdict. In the preceding live-model
rehearsal, the SSE request returned HTTP 200, but explanatory prose after the
JSON made the answer invalid. The claim stayed blocked and no draft was created.

Independent checks used both actual runtime DB credentials, confirmed
read-only control access and the guarded Hub login, and found no Hub material,
draft, approval or dispatch. The ignored receipt directory is
`data/check-runs/news-ru-vm100-gb6uWOGp/`; `seed.receipt.json` has SHA-256
`a3a8f1f0b39066c7a84343119500b127da8c6e09e12f22320c43503cf24cd038`.
The same setup passed against the pinned PostgreSQL 16.15 contents on VM100.
Its OCI manifest is
`sha256:f37f8e7c2d3307f9df4974b5b893b05339af34bcda97dd40e916fb9ea70abad1`.
The VM100 Docker image ID identifies that manifest. A save read-back matched
the exact pinned configuration bytes (`sha256:cadebe7c…`) and all ordered layer
digests. The PostgreSQL 16 receipt is under `pg16/` in the same ignored directory.
The DB and network were removed after each setup. Both runs made zero model
calls. The model-backed preparation and synthetic target read-back are post-D12 gates.

The private VM100 staging directory also contains the full Qwen and Ministral
GGUFs. VM100 verified both sizes and SHA-256 values against the E2 model lock.
The files were staged for the isolated rehearsal and were never opened by a
model server during this setup.

The VM100 transfer of commit `888b79849ef86a94e5d206bdea7c7a26a790eaea`
independently verified 2,599 files and archive SHA-256
`a00c562a4156388377a6f7f7375a3962e6a2592c14e9d59de3b24c341dd9edaa`.
The verifier extracts private files with mode `0600`. The two NEWS Dockerfiles
set root-owned source files to `0444` and import their modules during the build as
UID 10001. For files bind-mounted into a seed or observer container, give that
UID read and traversal access to a dedicated copy of the verified sources inside
the private fixture directory. Keep runtime secret files outside that copy.

In two internal VM100 networks the gateway returned 200 for the LIST and
completion operations of the owner, 401 for both operations using the neighbor
token and 422 for the unlisted alias. The profile client could not resolve the
backend. The simulated router received exactly one completion and no bearer
credential. Receipt SHA-256
`294c407e6560b94402cdd4aa9340260f918b940eafe7941df52fc7e975bda5ba`.
The smoke check made no actual model calls or external sends.

The RU setup records the Hub database identity digest in its permit and seed
receipt. The observer checks it while opening the fixture and in the transaction
that reads the verified draft. The runner compares the seed and read-back
digests before passing `--database-scope` to `soak_dispatch.py`.
The digest covers the database name, OID and PostgreSQL start instant.

On VM100 the native 0.15.28 dispatch path used a ready Russian draft from a
deterministic fixture editor. The pinned PostgreSQL 16.15 database and
independent MAX and Telegram inboxes showed one exact read-back per route.
After loss of a MAX response, a separate run kept one inbox entry and
`unknown` with one attempt. Recovery of the pending and unknown snapshots
into two paused databases preserved each snapshot and added no inbox entries.
The original scope rejected both restored copies. The synthetic editor made
zero model and translation calls. Receipt SHA-256
`5e939fa16d3d4987d4374b264b25d7b24b9166fa5b42de83da4975bde754d0aa`.

The RU synthetic RSS includes an English item, a mixed-language item, and a too-short
item alongside the permitted Russian candidate. The post-soak run checks their exact
stored language-gate reasons, requires the durable prepare worker to return
`no_candidate`, and confirms that no Hub material or extra model call was created for
them. Only the approved Russian item proceeds to two-model language review and draft
replay. These fixture cases test pre-draft rejection; they do not establish live-source
coverage or language-classifier accuracy.

Local exact-version validation: using the approved `max_postiz_agent-0.15.28` wheel
(SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`), the
combined NEWS RU core and E8 harness suite passed 106 tests; Ruff and Compose static
topology validation passed. One Starlette `TestClient` deprecation warning was reported.
No service/container, model inference or VM113 scenario was started.

## C05 synthetic archive and restore proof

`storage_c05_archive_fixture.py` is an isolated E8 helper that accepts one record
which `plan_retention()` classifies as `archive_candidate`. It freezes the source
C05 manifest, selects the exact unpinned asset, imports it into a separate
`VolumeAssetStore` through `import_begin`/`write_chunk`/`finalize`/`import_seal`,
then repeats manifest and full-content reads from the separate archive store. The proof
binds the retention policy revision, source checkpoint/hash, archive checkpoint,
stable asset ID/revision, byte count and SHA-256. Replaying the same operation is
idempotent; interruption after content finalization resumes through C05's stable
operation IDs. Same-device roots, new holds, missing pins evidence, incomplete
copy and corrupted read-back fail closed.

This E8 fixture only writes the archive copy and source checkpoint on synthetic
stores on distinct devices. It does not remove the hot source, call `/purge`,
authorize retention, operate on a live instance or replace a coordinated backup.
On VM113, run only after the active D12 window, with fresh disposable C05 roots
and synthetic policy/input. The C05 authorizer and purge remain separate gates; no
physical reclamation is demonstrated. Local tests are in
`test_storage_c05_archive_fixture.py` and are not VM113 acceptance.

On isolated VM100, a Linux rehearsal with agent 0.15.28 used ext4 for the
source and tmpfs for the archive. The real device check rejected a second
directory on ext4. The child process exited after C05 content finalization
and before archive seal. Reopening both stores and replaying the operation
retained one archived revision. A separate restore operation copied the
800,000-byte asset back to a fresh ext4 store and preserved its ID, revision,
and SHA-256. Corrupting the temporary archive then caused an exact read-back
failure while the original remained readable. The 12 fixture tests also passed.
The rehearsal exercised the Linux host and SQLite C05 stores. A persistent
archive, Docker maintenance, C05 purge, physical reclamation, and VM113
acceptance still require evidence. Local receipt
`data/check-runs/d10-c05-vm100-disjoint-20261201/receipt.json`,
SHA-256 `1f69bacef3ff6ae5042d1c5b9136205104a27cca4273554df188e5b27687d448`.

On VM102, an ext4 loopback archive was unmounted after sealing, then
mounted read-only in a new mount operation. A restore through C05 chunk
import and seal preserved the 8 MiB asset's ID, revision and SHA-256.
The source was still readable. The archive consumed 16,781,312 bytes
according to the filesystem counters. A read-only count found 8 MiB in
the final object and another 8 MiB in 32 finalized staging chunks.
The filesystems had different device IDs and used the same VM backing
disk. The receipt `data/check-runs/inspur-multivm-20261201/vm102-c05-persistent-receipt.json`
has SHA-256 `f14b82c7566cf6d48df661e2197a81945cc5e2f244e2b27f4611657c9e931fd7`.
This verifies remount persistence and separate accounting for staging.
Independent archive placement, C05 purge and physical reclamation remain
separate acceptance checks.

C05 maintenance readers can call `verify_import_checkpoint` with the exact
checkpoint, expected manifest SHA-256 and revision count. It opens SQLite
read-only and rechecks the sealed manifest, current records and object bytes.
An idempotent `import_seal` replay continues to return its historical receipt.
VM102 verified the same 8 MiB checkpoint from read-only ext4 and rejected
a wrong manifest. Tests reject same-size corrupted bytes and an absent object
even when the previous seal receipt is available.

The one-shot `profiles/compose.c05-staging-reclaim.yaml` accepts a single
marked synthetic store and a read-only job file with the instance, owner,
upload ID and exact asset reference. It runs without a network or HTTP
listener. The store verifies the finalized upload and live immutable
object under its SQLite writer lock. It verifies all remaining chunk
names and bytes before removal. Repeating the same job reports zero
remaining fragments and retains the original upload and finalization
receipt.

On a copy of the VM102 ext4 fixture, the operation removed 32 finalized
chunks. After sync the filesystem reported 8,392,704 more free bytes
and 33 more free inodes. The object SHA-256 and exact finalization
receipt survived. The separate Compose rehearsal removed 32 chunks
and removed zero on replay. The archived original fixture was preserved.
The role handles staging bytes. Hot-source retention and the C05 purge
authorizer remain separate acceptance checks.

On VM102, a NEWS v10 rehearsal restored a PostgreSQL 17.11 custom-format
dump into a second disposable PostgreSQL container and restored the matching
C05 volume archive into another directory. The read-only check matched the
original observation, schema digest, C05 revision, receipt ID and the 78,848-byte
object SHA-256. Replaying the same source candidate against the clone persisted
no duplicate. A `blocked_unknown` claim returned its original ID and kept
both historical events. Both temporary database containers were removed.
Receipt `data/check-runs/inspur-multivm-20261201/vm102-news-v10-restore-receipt.json`
has SHA-256 `dea7c8a68aace0fd3dc135a3ba0c68ea41995f97a828a325a60c32d1e1bcd2a9`.
This rehearsal covers the paired NEWS and C05 restore on one test VM.
D10–D12 retention authorization, archive placement and VM113 remain open.

C05 pin creation and staging of a revision or a rights reference now check
the referenced asset under the SQLite transaction that records the new link.
Retirement also checks the parent of staged and finalizing uploads.
The interleaving tests reproduced all three races before the change and
verified that each now retains the original object. This covers C05's own
writer lock. The cross-service PostgreSQL and C05 writer barrier still needs
acceptance.

The VM102 NEWS archive preflight ran as a one-shot 0.15.28 Compose role
with a private PostgreSQL network, a read-only archive and a separate
column-only login. The result was `news_source_retained` with one exact
link. Three overprivileged logins were rejected. The temporary PostgreSQL
container, preflight containers and test network were removed.

The command-line entrypoint requires `--fixture-root` with an exact
`.e8-c05-fixture-root.json` marker. Source and archive paths must be the exact
`stores/<instance_id>/{source,archive}` children, each with a role-bound
`.e8-c05-fixture-store.json` marker. It validates all markers before constructing
`VolumeAssetStore`, so an arbitrary path cannot trigger SQLite initialization.
The source principal has no write scopes; the archive uses a separate writer
principal. The input and markers remain synthetic caller assertions, so this is
still an offline fixture guard, not authentication for a maintenance service.

`validate_archive_restore_proof()` binds the proof digest and exact policy revision,
instance/profile, resource/asset revision/hash/size, archive reference, and declared
source/archive volume IDs. The digest is not a signature. `plan_retention()` accepts
proofs by resource ID and still returns `preserve` with
`PURGE_REQUIRES_C05_AUTHORIZER`; legacy read-back booleans alone do not establish a
proof. No purge path consumes this E8 evidence.


#### NEWS RU broader local regression — 28 ноября 2026

A follow-up run covered the 18 NEWS profile test modules and three NEWS E8 tests
with the pinned 0.15.28 wheel (SHA-256
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`): **226
passed, 7 skipped**. The skipped cases require a disposable PostgreSQL DSN. This run
used a local Python 3.12 venv whose test dependencies were resolved from the wheel
constraints, without a separate dependency lock. It validates local contract and mock
behavior only; it did not start models, Docker, VM113, or synthetic destinations. The
post-D12 A25 runtime checks remain required.


#### Full local profiles + E8 regression — 28 ноября 2026

Using the approved `max_postiz_agent-0.15.28` wheel in an isolated Python 3.12 venv,
the complete `profiles` + `deployment/e8` suite passed: **1028 passed, 31 skipped,
1 warning** in 39 seconds. Skips require disposable PostgreSQL DSNs/service fixtures;
the warning is the deprecated Starlette TestClient/httpx combination. The test
dependencies were resolved from wheel constraints without a separate lock. This run
did not start Docker, models, VM113, or external destinations.

#### NEWS RU focused preparation regression — 29 November 2026

Using the isolated environment whose installed `max-postiz-agent` metadata is
0.15.28, the focused Russian language, model editor, prepare runner/claims,
pipeline/filter, OpenCode adapter and NEWS RU E8 fixture tests passed: **119
passed**. This is local synthetic/mock coverage; it does not call models, start
Docker, prove the gateway network, or exercise VM113. A25 runtime acceptance
after D12 is still required.

### D12 read-only application-metrics envelope adapter

`application_metrics_observer.py` accepts exactly one probe command for one
`instance_id`, `profile` and explicit `window_id`; the probe must echo the instance
and profile in its JSON envelope. Identity mismatch, stale samples and invalid
metric shape fail closed. Stdout is consumed with a 256 KiB hard cap, stderr is
discarded, and only schema-approved aggregate values are written to an exclusive
JSONL stream. Pass the same protected `--lock-dir` from the trusted launcher for
all runs that could overlap; lock scope is independent of the JSONL output path.
The adapter cannot prove that a caller-selected lock directory is shared or trusted.
Completed windows retain a durable completion marker, preventing replay to a second
output path. Interrupted windows retain their in-progress marker and require
operator review; do not remove either marker automatically or resume the same
window under a new filename. Use a new window ID for each new measurement window.

The pinned output schema couples `state` and `coverage` to metric states and
encodes the current profile applicability matrix. `complete` cannot hide an
unavailable metric; `partial` must contain one; failed probes contain no observed
values. A `not_applicable` result is only accepted for a metric explicitly optional
for that profile. The adapter is a sanitizer/recorder, not a collector or trust
root: it does not query PostgreSQL, inspect mounts, authenticate a probe, enforce
read-only filesystem/network access for the supplied process, or verify
backup/restore. The launcher must execute only a pinned reviewed collector with
least-privilege credentials in an isolated read-only runtime. `source_key` shape
validation does not prove anonymity; collectors must derive stable tokens with a
per-instance secret HMAC, never a plain hash of a predictable URL/name. A receipt
SHA is an identifier, not proof. A future
profile collector must read its authoritative source and independently validate
backup/restore evidence before reporting those metrics. This local slice and its
synthetic tests do not provide deployed D12 telemetry or close D12/A22.

#### NEWS collector implementation — 29 November 2026

`probe_news_application_metrics.py` reads the current profile and activation from
the control DB, then aggregate `prepare_claims` and per-source `source_poll_state`
from the instance NEWS DB. Both reads use separate `REPEATABLE READ READ ONLY`
transactions; the combined envelope is therefore not an atomic cross-database
snapshot. The control login is the new `metrics_{instance}` role in registry schema
v5 and is distinct from the poll worker. NEWS uses a separate
`nmetrics_{instance}` login in the per-instance `{instance}_editorial` database.
The one-shot `news-metrics-role-init` creates that login from its dedicated
superuser secret for the isolated profile PostgreSQL cluster. PostgreSQL 16 gives
a non-superuser `CREATEROLE` creator an immutable ADMIN membership in the new role,
which violates the no-membership gate. The init container has no runtime loop or
publication access and the superuser secret is never mounted into runtime workers.
Because `news_db` is externally managed, this Compose file cannot prove its
isolation. Before role-init, verify the actual network has `Internal=true`, only
the intended per-instance NEWS database member, and routes to a dedicated
per-instance PostgreSQL cluster. Refuse provisioning if any part is unknown.
Use the superuser secret only for this one-shot operation, remove or rotate it
immediately afterward, and retain redacted lifecycle evidence.
`news_prepare_schema` grants only
`SELECT` to `prepare_claims` and `source_poll_state`, and rejects memberships,
object ownership, cross-database ACL dependencies, column-level reads from other
relations, and any other table privilege. The probe confirms both `session_user`
and `current_database()`.

`pending_count` is limited to active durable preparation claims
(`claimed`/`bound`/`model_started`); it is not the total eligible backlog.
`blocked_unknown` is reported separately. The `model_queue_*` fields describe a
durable bound-to-inference handoff backlog, not actual OpenCode/provider queue
depth. They use only `prepare_claims` in `bound` state; age is measured from
`updated_at` written by the `claimed → bound` CAS transition. `model_started` is
active inference and is excluded. One timestamp defines both queue age and sample
time. The collector checks oldest and newest bound timestamps, failing the whole
NEWS sample on any future-dated or malformed row; a valid empty queue reports 0.
An active source missing
a durable poll row also yields `unavailable`. Quarantine and verified
backup/restore remain unavailable until their distinct authoritative sources and
receipts are configured. Local exact 0.15.28 synthetic regressions are required; actual role
privileges, PostgreSQL RLS scoping, observer secret mounts, Docker and VM113 remain
unverified. No service, database, VM or external target was touched.

The NEWS logins are persistent-data read-only for the reviewed probe. PostgreSQL
normally grants `TEMP` on databases to `PUBLIC`; the credentials may therefore be
able to create temporary tables even though persistent DML/DDL is denied. The probe
itself executes only `SELECT` and read-only transaction setup and never creates temp
objects. Do not expose these credentials to arbitrary query execution; any decision
to revoke `TEMP` must account for all application roles in that dedicated database.
The real-PostgreSQL check is `profiles/test_news_metrics_postgres.py`; it is opt-in,
loopback-only and requires the explicit disposable marker and exact fixture database.
Its skip in ordinary suites is not PostgreSQL acceptance evidence.

The end-to-end control-role → NEWS-role → probe → observer integration is
`profiles/test_news_metrics_observer_e2e.py`. It remains skip-by-default and
requires a separately provisioned loopback-only disposable cluster. The test
requires two private administrator DSN files, exact `editorial_control` and
`news_metrics_fixture_editorial` bootstrap identities, superuser logins, and the
same explicit database comment marker on both databases:
`d12-news-metrics-e2e-disposable-v1`. The opt-in is the exact value
`I_UNDERSTAND_DISPOSABLE_LOOPBACK_POSTGRES` in
`EDITORIAL_D12_NEWS_METRICS_E2E_DISPOSABLE`. The test creates a random NEWS
database, runs both metrics-role provisioners, records one unique synthetic poll
state, invokes the real probe through `application_metrics_observer.observe`,
checks the sanitized observation, removes the exact poll-state row, drops only
the database whose marker/OID still match, and drops only roles whose random
creation marker/OID still match. It never fetches the configured `.invalid`
source. Registry profile/activation history is immutable and intentionally left
in the disposable control database; use a fresh disposable control database for
each run series. The generated NEWS database and its synthetic row are removed.

After the active D12 window, run from the repository root in a POSIX environment
with the exact 0.15.28 venv and freshly created local databases. The administrator
DSN files must be mode 0600, contain only direct `host=127.0.0.1 port=5432`
connection settings, and must not be printed or copied into logs. Before creating
temporary roles, the test disables and verifies PostgreSQL statement, duration,
error-statement and parameter logging on the exact superuser sessions. It also
requires empty `shared_preload_libraries`, `session_preload_libraries` and
`local_preload_libraries`; thus pgAudit, auto_explain and other preloads are
refused, rather than assumed safe:

```sh
export EDITORIAL_D12_NEWS_METRICS_E2E_DISPOSABLE=I_UNDERSTAND_DISPOSABLE_LOOPBACK_POSTGRES
export EDITORIAL_D12_METRICS_E2E_CONTROL_DSN_FILE=/secure/test/control-admin.dsn
export EDITORIAL_D12_METRICS_E2E_NEWS_DSN_FILE=/secure/test/news-admin.dsn
export EDITORIAL_D12_METRICS_E2E_CONTROL_SUPERUSER=editorial
export EDITORIAL_D12_METRICS_E2E_NEWS_SUPERUSER=editorial
./.venv/bin/python -c 'import max_postiz_agent; assert max_postiz_agent.__version__ == "0.15.28"'
./.venv/bin/python -m pytest -q multifunctional-platform/profiles/test_news_metrics_observer_e2e.py
```

Before setting the opt-in, confirm both databases belong to the disposable local
cluster and set their comments from an administrative session:

```sql
COMMENT ON DATABASE editorial_control IS 'd12-news-metrics-e2e-disposable-v1';
COMMENT ON DATABASE news_metrics_fixture_editorial IS 'd12-news-metrics-e2e-disposable-v1';
```

The test refuses unknown hosts, ports, database names, database comments,
non-superuser accounts, preexisting random identities, or non-POSIX private-file
semantics before setup. It is an isolated local integration test; a default skip
or a passing local run does not establish Docker, VM113, deployed telemetry, the
72-hour D12 window, backup/restore, or production readiness. Do not run it against
any shared or working database.

Exact Python 0.15.28 local regression: 41 passed; Ruff and `py_compile` passed.
No Docker daemon, VM, live database, or external publication was used.

#### Full local `profiles` + E8 regression — 29 November 2026

The exact 0.15.28 isolated environment completed the full `profiles` and
`deployment/e8` suites: **1,102 passed, 33 skipped, 1 warning**. Skips require
disposable PostgreSQL DSNs/service fixtures or Windows symlink capability; the
warning is the Starlette `TestClient`/httpx deprecation. The captured output is
in ignored `data/check-runs/profiles-e8-full-01528-20261129.txt`. This was a local
mock/synthetic code regression only: no model, Docker, VM113 or external target
was started. Runtime acceptance remains open.

#### Reproducing the platform regression on Linux

The default repository pytest selection builds the `tests` suite. Run
the platform and E8 suites explicitly in a disposable checkout. First verify
the approved 0.15.28 wheel and E0 source snapshot against their recorded
SHA-256 digests. The wheel supplies the agent package. Some platform tests
also require the approved prompts and metadata at
`data/platform-e0/build-source-20261125/`, extracted from that pinned source
snapshot. A Git archive alone does not provide these ignored fixture inputs.

From the disposable checkout, with the verified wheel installed or exposed
through `WHEEL_SITE` and the locked test dependencies available:

```sh
export PYTHONPATH="$WHEEL_SITE:$PWD/multifunctional-platform/profiles:$PWD/multifunctional-platform/deployment/e8"
python -m pytest -q -ra --junitxml="$REPORT_DIR/platform-e8.xml" \
  multifunctional-platform/profiles multifunctional-platform/deployment/e8
```

For PostgreSQL tests, provision fresh test-only databases and use only
the explicit disposable markers and DSNs specified by the individual
test fixtures. Retain the JUnit output with the exact source and wheel hashes.

On 1 December, VM100 passed **1,635** platform/E8 tests with the exact wheel.
The baseline skipped **40** tests that require explicit database or service
fixtures. A separate disposable PostgreSQL 17.11 run passed **76** tests
for profile state, NEWS storage and Hub prepare-role restrictions. Both
runs reported the existing Starlette TestClient deprecation warning.
Evidence and JUnit files are listed in
`data/check-runs/full-profiles-e8-vm100-20261201/receipt.json`.

The later Linux regression on VM102 used commit `210c7ae`, the verified E0
snapshot and the pinned 0.15.28 wheel. The profiles/E8 run passed 1,648 tests
and skipped 42 without the separate database or service fixtures. The focused
C05 run passed 39 tests. The copied JUnit reports match the VM102 SHA-256
digests in `data/check-runs/inspur-multivm-20261201/qa-c05-vm102-receipt.json`.

A separate VM102 run on the same commit used PostgreSQL 17.11 with three
new loopback test databases for the control registry, NEWS claims and Hub
prepare roles. It passed 106 tests covering the registry, profiles API, NEWS
store, prepare runner and Compose readback. The run removed its PostgreSQL
container. The exact JUnit SHA-256 is
`3360b52d41586db96b208cec822d564d13403097cd04e3c152cf30a56149d246`.

The additional PostgreSQL fixture matrix uses one isolated VM with
fresh databases. The NEWS metrics test requires PostgreSQL itself to
listen on loopback port 5432 and verifies both bootstrap DB comments.
The cloned NEWS database has its own marker and a committed schema
before the independent probe connects. Cleanup drops the marked clone
after verifying its identity.

The Finance archival fixture takes a disposable admin DSN in
`SOAK_FINANCE_FACTS_DSN_FILE`. It provisions separate fact-writer and
reader logins and supplies the normal importer with its scoped synthetic
admission receipt. Set `SOAK_FINANCE_BATCH_FACTS_DSN_FILE` for the
separate quote replay test. Run the latter in a fresh cluster so explicit
PUBLIC grants from other fixture databases cannot affect the finance ACL
audit.

#### D12 wall-time verifier regression — 29 November 2026

The local 72-hour journal validator now measures minimum window duration from
observer UTC wall-time. Guest uptime remains monotonic, must stay continuous and
continues to drive derived rates. This prevents small guest clock-rate drift from
rejecting an otherwise complete observation span. Regression: E8 verifier
**15 passed**; the full exact 0.15.28 `profiles` + `deployment/e8` suite passed
**1,142**, with 33 fixture/platform skips and one deprecation warning. A copied
current journal prefix (862 samples; 103,321.572 s wall, 103,314.035 s guest)
passed structural/window checks, but without approved resource floors and guest
uptime ratio its gate remains `not_assessed`; `full_d12_acceptance=false`. No
VM113 workload was added.

A negative companion test verifies that a window below the configured UTC span
still fails. After it was added, the exact 0.15.28 full `profiles` + `deployment/e8`
run completed with **1,143 passed, 33 skipped, 1 warning**; the capacity verifier
module passed **16/16**.

A code review identified that a complete wall-time span alone could hide a paused
guest clock. The verifier now requires caller-supplied
`minimum_guest_elapsed_fraction` for capacity pass; operators must verify it
against the approved policy because the CLI does not authenticate the threshold.
Omission leaves the gate `not_assessed`. Synthetic regression covers a half-speed guest failing the gate
and the absence of an accepted threshold. After this change, E8 verifier passed
**20 tests** and the full exact 0.15.28 `profiles` + E8 suite passed **1,147**,
with 33 skips and one warning. A fresh journal snapshot had ratio `0.999927065`
but, with no approved policy thresholds supplied, remains `not_assessed` and
`full_d12_acceptance=false`.
#### E8 schema/runtime ratio evidence follow-up — 29 November 2026

The signed `storage-policy-v2` measurement evidence schema and runtime validator
now require `minimum_guest_elapsed_fraction` and reject missing, non-finite,
out-of-range, boolean, and nonnumeric values. The schema regression also proves
that a policy missing this field is invalid. Exact Python 0.15.28: focused storage
governance + capacity verifier **42 passed**; full `profiles` + E8 **1,154 passed,
33 skipped, 1 warning**; Ruff, `py_compile`, and `git diff --check` passed. This
remains local synthetic evidence; it does not supply an approved threshold or
complete the D12 window, PostgreSQL/Docker/VM113 acceptance, or production policy.
The follow-up regression also checks a missing guest ratio through the runtime policy
validator, schema rejection of zero/above-one/boolean/string values, exact equality
at the configured capacity floor, and the CLI case where all resource floors are
present but the ratio floor is omitted. Focused suite: **49 passed**; full
`profiles + E8`: **1,161 passed, 33 skipped, 1 warning**. The skips still require
isolated PostgreSQL/service fixtures or Windows symlink capability.

#### NEWS RU R21: ложное замечание о дате — 1 декабря 2026

Точный запрос независимому Ministral содержал «Первого декабря» из
материала и «1 декабря» в теле черновика и его доказательстве. Поле
`source_publication_time_utc` отдельно содержало `2026-12-01T18:13:58Z`.
Модель сопоставила дату события со временем выхода источника, хотя
они были раздельно обозначены. Llama.cpp обработал 2339 входных токенов
в контексте 6144 и зафиксировал `truncated = 0`.

SHA-256 запроса — `d364d34f595b7be4d8ed95f3be78064d53a0ae0f9d31621a2cc0efee2793cdc2`.
SHA-256 кандидата — `35c943a402852c441c4dbf437ce0e97aa753726041cc9a1a3506410e7f1a2660`.
SHA-256 исходного ответа — `7d54e6be2d6d1bbc9536be64d5b3d78faedf93aa67cd836096665a364521350d`.
Ответ с четырьмя замечаниями сохраняется целиком. В базе R21 остались
`review_required`, один черновик и ноль отправок.

Новая инструкция требует сверять словесные и цифровые даты по смыслу
и привязывать каждое замечание к фрагменту черновика и источника.
Следующий стенд использует отдельный материал о журнале наблюдений
метеоров с датой события и существенным ограничением по площадке.
Решение и доказательства R21 сохраняются.

Целевые модули дали 44 успешных теста. Проверка, требующая PostgreSQL,
отдельно прошла на VM102 в контейнере без сети через Unix socket.
SHA-256 JUnit — `9a8a638f1d85019ea3423909b592dc59e9efdc5a42091eaa9a670b3a29619f58`.

В R22 Ministral подтвердил черновик о журнале метеоров без замечаний.
SHA-256 ответа — `ec1d0a21b5f4b8fd6f478e03145f71bbb876d7f9551f30a3fbbccf67074e0068`.
Отдельная проверка чисел агента обнаружила цифру `1` в черновике
при словесном «Первого декабря» в источнике. Read-only копия PostgreSQL
подтвердила `UNSUPPORTED_NUMBER`, состояние `review_required`, один
черновик и ноль согласований и отправок. Подтверждённая ревизия 1
имеет SHA-256 `412a42b619199c0926e74b342b45941466c6c626d12c94c84a51b1cfe3e4868e`.
Новая инструкция редактора сохраняет исходное написание дат и количеств.
R23 проверяет это на отдельной синтетической карте наблюдений затмения.

В R23 черновик сохранил «первого декабря» и ограничение по западной площадке.
Ministral вернул `verified: true`, но поместил в `issues` два совпадения
с исходником. SHA-256 ответа —
`587b1d446d9ae2bb8404f7f3251ff7177ac4e1b6ce610cc8f1cff324964f82c4`.
Штатная проверка не пропустила противоречивый ответ. Состояние
`blocked_unknown` и исходные артефакты сохранены, отправок ноль.
Уточнено, что список `issues` содержит только блокирующие расхождения
и при успешной проверке обязан быть пустым. R24 использует новый
синтетический каталог снимков Сатурна.

R24 на VM100 завершился кодом 0. Закреплённый агент 0.15.28 обработал
русский RSS штатным Compose worker. Qwen и Ministral подтвердили язык,
черновик прошёл независимую проверку. MADLAD выключен, вызовов перевода ноль.
Зеркало и повтор первичного наблюдения вернули `no_candidate` без вызовов
моделей. Три отрицательных примера не породили черновиков.

В двух раздельных синтетических inbox подтверждена ровно одна отправка
на цель для ревизии 1. SHA-256 текста обеих записей —
`cbe63da24bc6eec5b38fe48097047cc162bd4d0609086782757a40b15191f993`.
SHA-256 квитанций подготовки, повтора и отправки соответственно:

- `f234fc8e81ad8dbc762cc9196320c3e779a1fa75cddc78d1fd9c8882570d34ae`
- `a4980c1c0687ef55e8ec9c2108746553c3c7f407c7011c0aa6a18f794151e3cf`
- `3f4c87069202812557ae239497e4ebf35bf9c71419020bfbaa3593a9c08691a1`

Квитанции от 1 декабря 22:35:42–22:48:02 МСК. После завершения
контейнеры и сеть прогона удалены. Реальных отправок не было.
R24 подтверждает один синтетический цикл. A22-N, приёмка VM113 и E9 открыты.
# A22 canonical host-source checks

Production candidate construction requires POSIX directory-descriptor traversal
(`openat`/`dir_fd`, `O_DIRECTORY`, `O_NOFOLLOW`, and fd-based directory listing).
If the host lacks these primitives, the default builder fails closed with
`A22N_CANONICAL_SECURE_OPEN_UNAVAILABLE`; path-based traversal is available only
through the explicit synthetic-test filesystem seam. Bind and secret reads remain
anchored to opened descriptors during hashing. `instance_id` is a hyphen-only
slug so exact `<instance_id>_<logical_volume_key>` volume names have one
unambiguous namespace encoding. This remains a candidate-only source check; a
later create-only step must revalidate mutable sources.

#### Candidate control-network binding v1 — 2 December 2026

`a22n_control_network_binding.py` binds the unchanged policy-v1 bytes to exact
captured owner/NEWS rendered Compose bytes and the NEWS canonical lock. The NEWS
lock's additive `external_network_bindings.control` records the owner-lock SHA;
the independently supplied owner-lock SHA is a separate trust input. Owner
service image pins include distinct immutable Compose manifest refs, local
image IDs, image-config SHA, and source/build receipt SHA references. A manifest
digest is not interpreted as the local Docker config ID. This binder checks
receipt references but does not open or authenticate receipt contents. It also
compares full normalized service network attachments: network name, aliases,
IPv4, and IPv6. The owner edge is exactly `profile-control-init` plus
`profile-control-postgres`; the NEWS edge is `profile-api` alone. NEWS poll and
prepare workers are not attached to the shared external edge.

`a22n_candidate_binding.py` is the narrow composition layer for receipt-bound
NEWS candidates. It accepts raw policy/receipt/key/owner-lock/Compose bytes and
the out-of-band owner-lock SHA; it invokes both the signed-pair verifier and the
source/Compose binder itself. It rejects precomputed summaries, absent/mismatched
owner pins, invalid receipts, and any lock/network/service mismatch. A successful
candidate carries exact policy, precreate/postcreate, Compose and lock hashes,
the signed `network_id`, and a canonical digest of all postcreate endpoint
identities. Only the exact `control` binding to `profile-api` can pass this path;
the ordinary `a22n_canonical_prestart.build_candidate()` still refuses external
networks when called directly. The resulting plan explicitly has
`plan_status=candidate_only` and `executable=false`; the execution allowlist is
unchanged and remains empty.

Focused receipt, binder and canonical-prestart tests pass on synthetic artifacts.
The checked-in manifest has no trusted owner digest or real captured owner/NEWS
Compose and lock artifacts. No source/build receipt bytes, host network
inspection, cross-project reachability, or runtime isolation were verified. Do
not treat this candidate as production evidence or start either Compose project
from its output.

## Cross-platform Compose and D12 closeout — 4 December 2026

The synthetic full-merge Compose hash now normalizes path separators only after
replacing the exact temporary snapshot-root prefix. This keeps the hash stable
across Windows and Linux while preserving all non-path values. The existing
Windows fixture passed after this change. On Inspur VM102, the installed Docker
Compose `2.40.3+ds1-0ubuntu1~24.04.1` failed `config` with
`security_opt items at 0 and 1 are equal`. The official Docker Compose v5.5.1
Linux x86_64 release artifact was downloaded only to `/var/tmp`; its SHA-256
`db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576` matched the
GitHub release API asset digest. That candidate rendered 18 services, exit 0.
After exact temporary-root and separator normalization, its rendered structure
matched the Windows capture (0 differences), SHA-256
`0ff2f474866dc814d36050e510377aee18347d3774abf8ba66efb64f8f8233bd`. This is a
read-only `config` check, not an accepted production Compose pin or create test.

VM102 remained without containers; its only inspected A22 probe network is the
separate internal synthetic network ID
`be8fbfcae994ea09b7b1fde48dd4658f592f03a0f4f792bd07d52d65bc0b8767`. No network
ID or receipt is transferable to VM113. The ignored local receipt is
`data/check-runs/a22n-compose-capture-vm102-20261204/vm102-compose-runtime-probe.json`.
The canonical A22-N manifest remains incomplete and the execution gate remains
closed: trusted owner-lock, all immutable service images and runtime receipts,
actual owner-network evidence, deployed external observer identity, and reviewed
atomic executor are still missing.

## Separate Compose source/render replay harness — 4 December 2026

`a22n_compose_render_replay.py` adds an offline candidate-only renderer for two
separate projects: the control-network owner and NEWS. Its externally pinned
spec fixes the standalone Compose executable path, SHA-256 and version, project
names, ordered Compose files, source snapshot hashes, synthetic interpolation
allowlists/hashes, expected render hashes, and the exact `control` service
attachments. It runs only `version --short` and `config --format json`; it does
not invoke `docker.exe compose`, contact the daemon, or create/start resources.
The verified standalone executable is copied into a private temporary directory
and the copy is invoked, so a change to the original path after hashing cannot
change the renderer used for this replay.

The harness rejects `.env` discovery, service `env_file`, `include`, `extends`,
and `build` inputs. Both `$NAME` and `${NAME...}` interpolation forms are
examined; unpinned references and Windows host variables fail closed. Literal
credential-shaped and sensitive-key values are rejected. File-backed
config/secret sources are preflighted from the pinned YAML before any temporary
snapshot or renderer command is created, so a non-synthetic file is not copied
to the replay workspace. Config/secret files
must name an exact pinned regular file and contain only a bounded synthetic
placeholder. Bind mounts may name a pinned regular file or an explicitly
inventoried directory whose actual file set, nested/empty directory set and
hashes are checked before and after each render and before the receipt returns.
Within such trees, sensitive path names and credential-shaped file contents
require a synthetic placeholder; ordinary source files are allowed.
Secret-shaped interpolation values must use explicit synthetic placeholders or
pinned synthetic file paths. The returned receipt
contains hashes and variable names only; rendered JSON stays in memory for the
caller to compare against the owner and NEWS lock bytes. The two rendered
projects must reference the same exact control-network name, with the owner
network internal and non-external, and NEWS external. Execution remains false.

The focused tests use synthetic Compose fixtures and a mocked renderer to check
repeatable output, input/order/toolchain/project/env drift, interpolation
variants, literal secret rejection, file/directory closure, network separation,
private CLI copy under source mutation, and receipt redaction. They do not constitute a real source
snapshot render, Docker/runtime proof, trusted owner pin or A22-N acceptance.

### Actual local Compose CLI replay — 4 December 2026

The standalone local Compose executable was run by its exact pinned path and
SHA-256 `3164a73bb589bbd40b4b905338c2381429e0a96cc056e6c99c985d59ff235695`;
`version --short` returned `5.5.1`. Two temporary synthetic projects were
rendered separately and replayed from their hashed snapshots: `editorial-control-test`
and `news-ru-test`. Both renders used the same `editorial-control-news-synthetic`
network name; the owner render was `internal=true`/non-external and NEWS was
external. The direct render and replay hashes matched: owner
`f9335a4dcb6efc0397ac138bd4914a4b290d3ca30e199831d3e2ebc150635b46`, NEWS
`97a5074017982705ed1fa734933a7e274280b26a614a202e0378f9abad09b974`; spec SHA-256
`3edcb7a419d2c93c5de0495290b45bf886b471889b0ace6f2f1052d846a15f18`.
Only `version` and `config --format json` ran; no Docker daemon was contacted,
and the temporary synthetic files were removed. Receipt says
`daemon_contacted=false`, `executable=false`. This proves local CLI/harness
compatibility for synthetic inputs only; no checked-in owner/NEWS production
snapshot, trusted lock, network identity, container or A22-N runtime was tested.

### Owner decision on the completed D12 observation window

The owner accepted the OMV D12 window for **resource-observation duration only**
despite the measured `259199.137138 s`, which is `0.862862 s` below the strict
259200-second threshold. Owner-reported closeout: 2161/2161 successful probes,
2160 continuous intervals, and OOM=0. The original JSONL must remain byte-for-byte
unchanged at `/var/lib/d12-vm113-monitor/runs/d12-vm113-omv-20261201T043009Z/vm113-capacity.jsonl`.
Its current bytes and digest were not independently read back in this session.
This owner waiver counts the observation window only; it does not accept all
D12/A22 thresholds or substitute for the separate 72-hour A22-N workload window.

6 декабря журнал повторно прочитан напрямую с OMV. Подтверждены 2161 успешная
проба, 2160 непрерывных интервалов, OOM=0 и 259199,137138 секунды между первой
и последней пробами. SHA-256 исходных байтов
`62def0cd9f05d7771e862a4b113822e9abb50eab7a4a57119bb80e7c6cbdccb1`.
Локальная квитанция `data/check-runs/news-ru-vm113-d12-original-omv-verified.json`.

## Read-only Proxmox target recheck — 4 December 2026, 22:10 Europe/Moscow

SSH to Inspur `10.20.30.69` succeeded with strict host-key checking and the
connection bound to Wi-Fi `10.20.30.93`. PVE reports `pve-manager` 9.3.1 and VM102
is running; `qm config 113` reports that `nodes/inspur-pve/qemu-server/113.conf`
does not exist. A separate SSH attempt to Proxmox `10.20.30.142` was rejected at
password authentication, so the current VM113 state and its runtime were not
verified. Do not use VM102 as a substitute target for VM113 A22-N, do not infer
VM112 state from this check, and do not treat these management-plane results as
NEWS acceptance. No VM, host, network, Docker object, or service was changed.

## Read-only VM102 idle baseline — 4 December 2026, 22:18 Europe/Moscow

Via PVE QGA on Inspur, `free -b` reported 32,933,019,648 B available memory and
0 B swap; `/proc/pressure/memory` showed `avg10/avg60/avg300=0.00` for both
`some` and `full`. The UUID-backed `/srv/max-postiz-e1` mount had 22,767,202,304 B
available. Docker and containerd were active and `docker ps -aq` was empty. OOM
counters were not read in this sample. This is an idle Linux baseline, not a
full-stack capacity run, container test, or A22-N workload acceptance.
## Read-only NTP gates before D12/A22-N

`ntp_preflight.py` validates a host's current selection without editing config.
Its required `--target` selects an enforced policy: `omv-observer` accepts any
synchronized chrony upstream, while `pve-host` and `networked-host` require
`10.20.30.143`; the CLI offers no arbitrary source override. Chrony hosts require
an active `^*` source, a normal leap status, and a matching `Reference ID` from
numeric `chronyc -n` output; systemd VMs require
`NTPSynchronized=yes` and an exact resolved `ServerAddress` of `.143` (a missing
address or a matching `ServerName` alone fails closed). Before each
new D12/A22-N window, save separate JSON receipts from OMV, both Proxmox hosts,
and networked guest hosts. Block the start on any failed preflight. Docker
containers use the host kernel clock; do not configure an NTP client inside
them. The historical note that VM113 had no NIC conflicts with the later
read-only Proxmox screen showing `net0` on `vmbr113`. Neither establishes guest
identity, guest routes, or egress; a separate read-only guest identity/route
check is required. A PVE-host NTP pass alone does not prove guest clock accuracy.
The proposed isolated policy is PVE-host NTP plus QGA `sync-time-on-resume=1`, a
controlled resume before workload, and read-only external guest/host time-skew
samples during the window. It does not continuously discipline the guest; an
approved skew limit and owner approval are required before use. This remains a
proposal and the checker never sets time or changes network state.

### Current LAN NTP service — owner-reported 4 December 2026

OMV serves NTP at `10.20.30.143:123/UDP` from the Docker Compose project
`/opt/lan-ntp/compose.yaml` (`lan-ntp`). The reported service uses chrony 4.3
with `-x`, read-only root filesystem, no `CAP_SYS_TIME`, restart policy
`unless-stopped`, and permits clients from `10.20.30.0/24`. Configured upstreams
are `ntp1.vniiftri.ru`, `ntp2.vniiftri.ru`, and `ntp.ix.ru`; all three were
reported reachable. `ntp.yandex.ru` and `time.yandex.ru` did not respond from
OMV and are not configured. The service returned Stratum 2 / Leap Normal.

Both Proxmox hosts (`10.20.30.69` and `10.20.30.142`) selected `.143` as
`^*` through chrony sources drop-ins while retaining their previous upstreams
as fallback. VM100/101/102 and VM109 received valid replies from `.143` via
systemd-timesyncd and reported `NTPSynchronized=yes`. Docker containers use
their host kernel clock and require no per-container NTP client. These are
owner-reported configuration and probe results, not a fresh verification in
this session; rerun the read-only per-host preflight before each D12/A22-N
window. The preflight remains pinned to `.143` for PVE/networked hosts.

The historical claim that VM113 had no network interface and `.143` was
unreachable from the guest is not established by a current guest read-back. The
later read-only Proxmox screen shows `net0` on `vmbr113`, but guest identity and
routes have not been independently confirmed; do not infer egress. Do not add a
NIC or route to solve time synchronization. Its proposed PVE/QGA
resume-time method is still unapproved and unapplied; agree an allowed skew and
obtain explicit owner approval before changing QGA settings, resuming for a
workload, or adjusting guest time.


### Linux E8 regression and local full-check closeout — 5 December 2026

A bounded source bundle from commit `e0ea499ee21ed5996bdbffb2d6084bbb55af8bd3`
plus the current synthetic test-fixture override was transferred to test VM102.
The final archive SHA-256 is `9d8583748af0c4d24ed4865524c38a8e9a1fe35db4ae682625934ae9a5f24df7`;
the bundle SHA-256 is `5252ea8cc400e2ba602521a883f4ce84b0e2153d0014b5675516527092ca9a19`.
Under Linux root context with exact pinned 0.15.28 dev-lock dependency subset,
all eight focused E8 test modules passed: **259 passed, 0 failed, 0 skipped**.
The synthetic Compose check ran `version/config` only. No image build/pull, Docker
create/start, service, inference, or external send was performed. VM102 had no
containers before/after; only the disposable venv, source bundle, and test
reports under `/var/tmp/e8-linux-regression-20261204-0.15.28` were created.

The Linux run exposed two test-environment details: POSIX executor fixtures
require root-owned private directories, and the root-only helper path-swap test
had named a real guest path while using a synthetic root. The fixture now uses a
relative helper path and runs from its `tmp_path` root. Independent code review
confirmed it cannot reach the real `/srv`; the corrected root-context path-swap
test passed. Production helper/guard code was unchanged.

The canonical local `scripts/check.py` also passed on 5 December with Python
3.12.0 / package 0.15.28: **8,470 passed, 216 skipped, 0 failed** out of 8,686;
environment, dependencies, wheel, lint, formatting, both JS checks, browser,
pytest, and diff stages passed. Report:
`data/check-runs/20261204T195236Z-cf323950/report.json`. Skips include
Windows-vs-POSIX/Linux capabilities, symlink privilege, and unconfigured
`TEST_DATABASE_URL` / owned-monitor PostgreSQL QA. The PostgreSQL gate was not
run. These local and targeted Linux tests do not accept D12, A22-N, VM113, model
inference, backup/restore, or production readiness. VM112 and working servers
were not changed; no real delivery occurred.

## Локальный прогон всех платформенных тестов на Windows

Тесты в multifunctional-platform используют фикстуры основного пакета
и локальные модули profiles и E8. Запускайте из корня checkout с
PYTHONPATH=tests;multifunctional-platform/deployment/e8;multifunctional-platform/profiles
и аргументом pytest -p conftest. Для --basetemp заранее создайте каталог
с коротким абсолютным путём вне checkout. Это необходимо для вложенных
тестовых Git-репозиториев и git clone из локального источника на Windows.
Основная команда scripts/check.py остаётся отдельной проверкой пакета.

## Браузерное чтение приостановленного NEWS RU на VM113

Сценарий postiz_paused_browser_readback.py принимает news-ru-template
только с --loopback-certificate. Используйте тот же HTTPS origin, который
закреплён в образе Postiz. Имя должно разрешаться в 127.0.0.1 только в
изолированном сетевом пространстве, а сертификат должен быть передан
Playwright через NODE_EXTRA_CA_CERTS. Сценарий проверяет закрытую
регистрацию перед входом. Передайте отдельные ожидаемые SHA-256 строки
ревизии и канонической конфигурации. Проверка сверяет два настроенных
источника, пустой список активных источников, паузу, отсутствие
адресатов и точное чтение после reload. Отправитель и модели не нужны.

## Даты проверенного восстановления в метриках NEWS

Для подписанного storage-support-evidence-v2 передайте probe аргументы
--recovery-support-file, --recovery-public-key-file, --recovery-key-id,
--recovery-policy-sha256 и --recovery-boundary-sha256 вместе.
Файл ключа монтируется отдельно от каталога доказательств. При наличии
свежей подписи для точного экземпляра наблюдатель получит возраст
и SHA-256 каждой квитанции. Отсутствие действительного подтверждения
оставляет receipt_unverified. Неподписанный комплект копий не даёт
этих метрик.

### Контейнер наблюдателя приложения NEWS

Соберите Dockerfile.news-application-observer локально с --network none
и --pull=false. Для NEWS_POLL_BASE используйте локальный тег, предварительно
сверенный с закреплённым ID образа сборщика. В
compose.news-application-observer.yaml задайте полученный ID наблюдателя.
Две внешние сети Compose должны быть проверенными внутренними сетями
control и NEWS. В каталоге состояния UID 10001 заранее создайте locks
и используйте один защищённый каталог для всех конкурирующих запусков.
Передайте наблюдателю только два read-only DSN, ключ токенизации и открытый
ключ support через NEWS_OBSERVER_SECRETS_DIR. NEWS_OBSERVER_EVIDENCE_DIR
содержит support.json. Эта роль наблюдает приложение и дополняет внешний
монитор ресурсов OMV.

Запускайте Compose через `python3 run_news_application_observer.py`. Передайте
`NEWS_OBSERVER_PROJECT`, точные ID сетей в
`NEWS_OBSERVER_CONTROL_NETWORK_ID` и `NEWS_OBSERVER_NEWS_NETWORK_ID`, а также
ID контейнеров БД в `NEWS_OBSERVER_CONTROL_CONTAINER_ID` и
`NEWS_OBSERVER_NEWS_CONTAINER_ID`. Сценарий сверяет локальный образ, внутренние
сети и фактические точки подключения БД перед запуском. Проверку выполняют
при неизменной топологии Docker на время запуска.

### Проверка сетевых маршрутов боевого NEWS RU на VM113, 6 декабря 2026

Для VM113 добавлены два постоянных TLS-ретранслятора только через vmbr113:
198.19.64.9:443 → st.max.ru:443 и 198.19.64.10:443 → api.oneme.ru:443.
В конфигурации моста сохранены дополнительные адреса. Правило nftables
разрешает их только для VM113, остальной трафик сегмента по-прежнему
блокируется. На VM113 закреплены адреса пяти отдельных хостов MAX в
/etc/hosts. Маршрут по умолчанию отсутствует.

Свежий Chrome с временным профилем открыл веб-клиент и публичную карточку
SPB News 24/7. Карточка содержит точное имя канала. Стартовые ресурсы
веб-клиента прочитаны, TLS до обоих новых хостов проверен. Ответы 403/404
на корневой URL этих хостов подтверждают транспорт только. Вход отправителя,
его права и доступ из будущего контейнера публикации ещё проверяются.

Прямой Telegram TLS не проходит с Proxmox, OMV и рабочей станции.
Существующий loopback Happ на рабочей станции вернул 302 от Bot API с
проверкой TLS. Автоматическая проверка разрешений заблокировала временное
подключение этого прокси к VM113. Постоянный маршрут Telegram не применён,
публикаций не было. Боевой профиль и сборщик остались в паузе.

На новой синтетической записи исправленный промпт устранил CLAIM_NOT_IN_BODY
в итоговой проверке. Независимое ревью вернуло accept, но защита от перепечатки
вернула NEWS_SOURCE_REPRINTED. Ревизия 1 сохранена как review_required и не
допущена к отправке. Временная сеть удалена, внешних отправок нет. Предыдущий
отказ и оба черновика сохранены в исходных журналах.

### Реестр боевых адресатов NEWS RU на VM113, 6 декабря 2026
- На VM113 через штатный HTTPS API реестра закреплены два физических
  адресата SPB News 24/7 за `news-ru-production-vm113`: MAX
  `-82060464672925` и Telegram `-1005664639980`. Для обоих получен 201,
  повторное чтение подтвердило ровно эти ID. Ревизия, пауза профиля и сбора
  сохранены, активных отправок и новых dispatch нет.
- Права отправителей не подтверждены. API настройки транспорта вернул
  `POSTIZ_NOT_CONFIGURED` при регистрации выключенного Telegram-маршрута.
  В BFF нет загруженных транспортных целей и разрешённых MAX-каналов.
  Профильная схема 0.15.28 требует хранить физические привязки отдельно
  от настроек paused-профиля. Публикаций не было.

### Проверка прав отправителей NEWS RU, 6 декабря 2026
- Для SPB News 24/7 создан выделенный Telegram-бот
  @spb_news_24_7_postiz_bot. Секрет сохранён в приватном локальном файле.
  Bot API getMe, getChat и getChatMember подтвердили ID адресата,
  администратора и право публикации. Независимый флаг управления личными
  сообщениями снят. API оставляет обязательный для администратора
  can_manage_chat и разрешённый can_post_messages.
- В веб-сеансе MAX на рабочей станции виден редактор поста точного канала.
  Owner Browser у нового NEWS RU в VM113 вернул 404 после аутентификации.
  Действующий login unit относится к другому каталогу конфигурации.
  Postiz API-ключ в настройках экземпляра отсутствует. Маршрут Telegram
  из VM113 и права MAX-сессии самого экземпляра ещё не проверены.
  Транспортные цели остаются выключенными, публикаций не было.

### Linux-проверка дескрипторов и PostgreSQL на VM113, 6 декабря 2026

- На VM113 в изолированном Linux-контейнере 0.15.28 прошёл весь модуль
  create executor: 15 тестов. Новый тест проверил реальные запечатанные memfd,
  удерживаемый inode отдельного Unix-сокета и передачу трёх дескрипторов
  дочернему процессу. Тестовый CLI сверил SHA и выполнил GET по синтетическому
  сокету. Реальный Docker socket не подключался, проверка допуска выполнена
  отдельно. Штатный запуск VM113 остаётся закрытым.
- Отдельный изолированный PostgreSQL-прогон подготовщика 0.15.28 на VM113
  прошёл без пропусков: 32 теста, включая фиксацию попытки до модели
  и сохранение unknown. Временный контейнер удалён.
- В новой сквозной синтетике проверены хеши фактических промптов подготовки и
  ревью. Ревизия 1 вновь остановлена проверкой NEWS_SOURCE_REPRINTED.
  До синтетической доставки тест не дошёл, временная сеть удалена.

### Отклонение короткого RSS-черновика NEWS RU, 6 декабря 2026
- На VM113 новый короткий синтетический RSS прошёл сбор, подготовку 0.15.28
  и независимое ревью. Сравнение фактического запроса, сырого результата
  и итоговых проверок показало: 31 слово в источнике, 36 в исходном
  черновике, полного совпадения исходной последовательности нет.
  Все четыре цитаты найдены в источнике, но не все поля claims[].text
  дословно входят в черновик, отсутствует точный URL. Ревизия 1 сохранена
  в review_required с CLAIM_NOT_IN_BODY и MISSING_SOURCE_LINK.
- Временная сеть удалена, синтетической доставки и реальных отправок не
  было. Квитанция сохраняет хеши и счётчики без исходного текста:
  data/check-runs/news-ru-vm113-integrated-reprint-baseline-status.json.
  Снимок памяти получен после выхода задачи и не доказывает пиковый запас
  для inference или длительную приёмку.

### Замеры памяти router во время синтетического NEWS RU, 6 декабря 2026
- На VM113 во время синтетической генерации на 0.15.28 измерена память
  модельного router. Пик достиг ограничения 7 ГиБ. За 27 секунд счётчик
  memory.events:max вырос с 3436 до 5255 без OOM; при втором замере
  3,11 ГиБ приходилось на анонимную память и 3,87 ГиБ на файловые страницы.
  MemAvailable гостя в тот момент составлял 8,29 ГиБ.
- Снимки в data/check-runs/news-ru-vm113-integrated-few-shot-capacity-*.
  Нужны сравнение под одной и той же синтетической нагрузкой и непрерывные
  замеры с финальным составом стека. Ограничения контейнеров не менялись,
  длительная приёмка и реальные отправки не выполнялись.

### NEWS RU segments v2 — сквозной синтетический цикл VM113, 6 декабря 2026

- VM113, изолированный NEWS RU на агенте 0.15.28, образ sha256:35040ccf20dfad01f953331daf438119abcab85348179a28983ab91abc26557b. Новый синтетический RSS прошёл классификацию, черновик segments v2 и независимое ревью. Точная ссылка, 4 цитаты и числовая проверка подтверждены; полного копирования нет. Оба транспорта подтвердили по одной доставке через синтетическое чтение для ревизии 1; повтор отклонён, переводов и реальных отправок 0. Изолированная сеть удалена.
- Квитанция: data/check-runs/news-ru-vm113-integrated-segments-v2-status.json, SHA-256 c5994cf6ec696d882de17d6f3e742865220ef5a81917f039d818919a04b65320. Это один сквозной цикл. 72-часовой A22-N и production E9 не выполнялись.

### A22-N point-in-time capacity receipt contract — 6 декабря 2026

`a22n_capacity_receipt.py` defines a standalone validator for separately signed
capacity policy and measurement envelopes. It requires two fresh, signed samples
for the same pinned plan, policy, observer, VM113 boot ID, Docker daemon/data-root,
and each distinct filesystem identity. Each filesystem groups every observed path
on that mount and binds mountpoint, UUID, device, free bytes and free inodes to
policy-provided minimums. Policy age and reserve values are signed inputs; this
contract invents no operational floors.

The validator returns `capacity_preflight_matched_not_authorized` and the SHA-256
of the exact final receipt bytes. A future create authorization must include that
digest. It is not currently bound into create authorization or the executor:
there is no reviewed live VM113 measurement adapter or pinned trust-key interface
for it yet, and the executable plan status set remains empty. No test, VM, stack,
or sender was run for this change.

#### Independent plan inventory requirement — 6 December 2026

The caller must also supply `expected_filesystems`, derived independently from
the exact plan/Compose/storage inventory and carrying the same plan SHA-256. It
contains `filesystems` rows with `paths`, `mountpoint`, `mount_uuid`, and
`device`. The validator compares this complete inventory exactly with the
signed policy rows, requires `/` and the exact Docker `data_root`, and rejects
noncanonical or overlapping path mappings. Repeated paths or duplicate
mount UUID/device identities are refused instead of being counted twice. The
signed policy alone cannot define which filesystems must be present.

The JSON Schema checks envelope and field shape only. Cross-field policy versus
inventory equality, freshness, signature validity, byte/inode reserves, path
normalization, control-character rejection and overlap checks are enforced by
`a22n_capacity_receipt.py`; passing JSON Schema alone is not validation.

### VM113 create authorization capacity binding — 7 December 2026

VM113 uses the immutable `a22n-vm113-create-authorization-v3.schema.json`;
the prior VM113 contract is retained as `a22n-vm113-create-authorization-v2.schema.json`,
and VM102 continues to use the unchanged `a22n-create-authorization.schema.json` v1.
The verifier selects a static schema file and never mutates a historical schema in memory. The signed VM113 authorization binds the capacity policy hash and
exact final-observation hash. Its owner-signed runtime-binding v3 pins the
observer identity and Ed25519 public key, so executor callers cannot inject a
trusted key. The exact owner-bound mount-inventory artifact supplies the
filesystem mapping; preflight verifies `/`, Docker data root and all absolute
Compose bind sources are covered, then validates two sequential signed
observations against that inventory and the measured guest/Docker identity.
The executor repeats this validation inside the durable authorization-consume
callback immediately before consumption. Both checks currently reuse the same
signed observation bytes; they do not obtain a new measurement, so the age limit
does not close the capacity TOCTOU window. This code is not sufficient for an
executable A22-N plan. Missing or invalid proof stops before consume and before
any Docker create call.

This remains a non-authorizing integration: the validator status is
`capacity_preflight_matched_not_authorized`, and the A22-N executable status
allowlist is still empty. Keep it empty until a nonce-bound fresh observer receipt
is obtained during consume, its digest is durably stored, capacity is checked
again immediately before Docker create, and competing writers are bounded or
isolated. Targeted Windows synthetic checks passed 160 tests;
one Linux sealed-descriptor test is skipped on Windows. No live VM113 capacity
measurement, production observer key, Docker effect, or A22-N window has been
verified. A fresh signed measurement and independent Linux review remain needed.
### Полный Windows check текущей ветки, 6 декабря 2026

- `python scripts/check.py` завершился с кодом 0: 8 521 passed, 230 skipped, 0 failed/errors. Wheel, зависимости, lint, format, JavaScript, браузер и `git diff --check` прошли. Исполнитель Windows/Python 3.12, пакет 0.15.28.
- PostgreSQL gate не запускался, `TEST_DATABASE_URL` отсутствует. 230 skips включают Linux/POSIX/cgroup, symlink и PostgreSQL-only проверки. Docker daemon недоступен. Этот отчёт подтверждает локальный Windows checkout, не Linux/VM113 runtime, storage admission, A22-N, production или живую доставку.
- Отчёт: `data/check-runs/20261206T110657Z-e7fc7ad0/report.json`.

### Историческая read-only инвентаризация VM113 — 6 декабря 2026

Около 17:24 МСК через Proxmox UI (`10.20.30.142`, VE 9.2.32) наблюдалась `max-postiz-cas-clone` VM113 со статусом `running`. В аппаратной конфигурации UI указаны 2 vCPU, 15 GiB RAM, boot disk 120 GiB, второй диск 160 GiB, отдельный 50-GiB disk `MAXPOSTIZ-E0-113` и NIC `virtio=02:00:00:00:01:13` на `vmbr113`. Summary показывала 9.59/15 GiB RAM, 11.78% CPU и guest IP `198.19.64.2` и `198.18.26.33`.

VM112 отображалась без маркера running, VM109 — с маркером running; состояния не менялись. Это read-only снимок Proxmox UI, а не SSH и не гостевой shell. Около 17:27 МСК через PVE node shell отдельно выполнен read-only `qm agent 113 ping && qm agent 113 get-osinfo`: QGA доступен, гостевая ОС Ubuntu 24.04.5 LTS (Noble, x86_64), kernel `6.8.0-147-generic`. Проверены только QGA ping/get-osinfo; guest exec и Docker не проверялись. `qm help guest` не использовали для мутаций. Эти сведения заменяют только прежнее утверждение об отсутствии сетевого интерфейса для текущего отображения конфигурации. Фактические guest routes/egress, Docker-контейнеры и образы, NEWS/Postiz готовность, источники, модели, каналы, guest NTP и статус 72-часового A22-N не проверены. Никаких изменений VM/сети и реальных отправок не было.

### Исторический read-only QGA runtime/storage срез VM113 — 6 декабря 2026, около 17:40 МСК

Из Proxmox node shell через QGA выполнены `free`, `docker ps` и `df` для корня и двух известных точек хранения. В видимой части списка контейнеров присутствовали NEWS RU Postiz, Elasticsearch, Temporal, Redis, PostgreSQL и профильные API-образы NEWS/recipes/finance/trend-media версии агента `0.15.28`; это не полный инвентарь с ID/health всех контейнеров и не проверка пользовательского интерфейса или маршрутов.

Дисковое чтение: `/dev/sda1` `/` — 120,791,536 KiB всего, 115,504,224 KiB занято, 5,270,928 KiB свободно (96%); `/dev/sdc` `/srv/max-postiz-e1` — 51,290,592 KiB всего, 43,492,320 KiB занято, 7,781,888 KiB свободно (85%); `/dev/sdb` `/srv/editorial-containers` — 164,029,204 KiB всего, 116,280,252 KiB занято, 39,343,960 KiB свободно (75%). Root volume оставляет малый запас и блокирует безопасный старт длительной приёмки до контролируемого решения по хранилищу. Ничего не удалялось или перемещалось.

Срез не подтверждает readiness/паузы отправителя, backup/restore, NTP, фактическое состояние A22-N или E9. Команды были read-only; контейнеры, VM, сеть и рабочие серверы не менялись; реальных отправок не было.

`docker system df` в том же read-only окне сообщил: images 209 всего / 71 active, 69.17 GB / 24.04 GB reported reclaimable; containers 333 / 22, 740.1 MB / 737.3 MB; local volumes 167 / 122, 5.953 GB / 128.8 MB; build cache 2,004 / 0, 43.38 GB / 370 MB. Эти оценки Docker не определяют, какие образы/данные можно удалить, и не подтверждают фактическое освобождение на root FS. Никаких prune/remove операций не выполнялось.
Clock read-back from the same window: QGA `timedatectl` reported `System clock synchronized: yes`, NTP service active, timezone `Europe/Moscow`, and RTC not in local TZ. The selected peer and measured offset against PVE were not collected; this does not close the A22-N clock preflight.

### SPb/LO source catalog — inert candidates only

The imported 565-entry user catalog is documented at
[`profiles/source-candidates/README.md`](../../profiles/source-candidates/README.md).
Its source and generated-candidate hashes are pinned there. The catalog is not
an active source registry: no feed was fetched or enabled by the import, and
historical endpoint checks do not establish current access, rights, freshness,
or permission for collection/publication. Do not schedule RSS or messaging
polling from this catalog until each exact endpoint has a reviewed policy and
the production storage admission is present and valid.

### VM113 live poll read-back — 7 December 2026

The 05:52–06:20 MSK read-only Proxmox/QGA inspection and direct PostgreSQL
counts are recorded in
[`VM113_NEWS_RU_PRODUCTION.md`](VM113_NEWS_RU_PRODUCTION.md#read-only-qga-and-news-poll-status--7-december-2026-0552-0620-msk).
The control database says revision 4 is polling three approved RSS sources, but
the NEWS database has zero source cursors, poll-state rows, and observations,
and the poll-worker container is absent. Treat activation state alone as an
authorization record, not proof of collection. The canonical worker image tag
and signed runtime storage admission were not present/confirmed, so collection
remained fail-closed. No feed was fetched and no message was sent.

The local 0.15.28 regression on disposable PostgreSQL 16.15 passed all 22
`test_news_store.py` cases. It verified atomic observation/cursor updates,
durable revision-guarded poll history and rollback when the poll-state
write fails. The disposable container and volume were removed. The test
did not fetch a live feed or write to VM113. JUnit
`data/check-runs/news-ru-poll-postgres-atomicity.xml`, SHA-256
`d7b89d3bcdc0df637cd0ac88b923a757168005561830fd63dc40f8e80633d6d7`.

### Historical canonical Windows check — 7 December 2026, 02:35 UTC

`python scripts/check.py` completed for package 0.15.28 on Python 3.12.0: **8,521 passed, 230 skipped, 0 failed**. All nine reported stages passed: dependency locks, installed-wheel checks, Ruff, configured format paths, both JavaScript interfaces, isolated browser, pytest, and diff check. Report: [`data/check-runs/20261207T023355Z-7837377a/report.json`](../../../data/check-runs/20261207T023355Z-7837377a/report.json).

The 230 skips include Linux/POSIX-only filesystem, descriptor, process and cgroup semantics; unavailable Windows symlink privileges; and absent PostgreSQL test DSN (`TEST_DATABASE_URL` was not configured). `--postgres` was not requested. The report explicitly says live delivery was not checked; Docker build, Linux runtime, VM workload, PostgreSQL acceptance and A22-N are not established by this Windows run.

### Latest full Windows check — 7 December 2026, 08:02 UTC (11:02 MSK)

The latest `scripts/check.py` report confirms package 0.15.28 / Python 3.12.0:
8,521 passed, 230 skipped, 0 failed; all nine stages passed. Report:
[`data/check-runs/20261207T080227Z-245e88d7/report.json`](../../../data/check-runs/20261207T080227Z-245e88d7/report.json).
Skips include Linux/POSIX-only behavior, unavailable Windows symlink privileges,
and PostgreSQL tests without `TEST_DATABASE_URL`; `--postgres` was not requested.
This Windows check does not prove VM113 runtime, live RSS, DB acceptance, or
publication readiness. The earlier 06:51 MSK QGA read-back remains a separate,
older observation: it found no worker container, no exact
`max-postiz-news-poll-worker:0.15.28` tag, and zero production NEWS
cursor/poll-state/observation rows.

The later Windows `scripts/check.py --postgres` run passed all nine stages:
8,719 passed, 43 skipped, 0 failed. Remaining skips include Linux-only
checks, unavailable Windows symlink privileges, and owned-monitor PostgreSQL
QA without its separate configuration. The report
`data/check-runs/20261207T185516Z-557f7680/report.json` has SHA-256
`3af5432aebd96201f8c2b8bbc483c267d5c63c344e5f2d3862a136caa1284055`.

### VM113 candidate poll-worker build and sender permission status — 7 December 2026

The current 0.15.28 NEWS poll-worker was built on VM113 under a candidate-only
tag from a 30-file manifest-verified context (SHA-256
`218b3d4258ca71ea37d9302b7339ae72659314d6d8aa60ee25a1dd6e88e8ebe2`). The
candidate image is `sha256:ffe0cd15edd232956e3e0bd0366aeebace2b7efec2acb0d51e4db44bcef244d1`;
an isolated `--network none` smoke confirmed 0.15.28 imports. This is not a
running service. At 07:06 MSK, read-only QGA found no worker container or
canonical `max-postiz-news-poll-worker:0.15.28` tag. The production signed
storage admission (policy, observer snapshot and ready/publisher evidence) is
missing, so RSS collection and production DB writes remain blocked.

Space at that check: root 5.1 GiB free (96% used), Docker data-root 38 GiB free
(75%), project volume 7.5 GiB free (85%). Telegram Bot API, checked read-only
from the workstation, confirmed the SPB News bot is an administrator with
`can_post_messages=true`; VM113 network reachability and Postiz integration were
not proven. MAX CDP inspection timed out. No live RSS entry or new first-post
draft was produced, and no external message was sent.

The unsigned input-index status was independently checked against the four
listed local receipt files: every SHA-256 matches. The index records coordinated
restore verified, but no signed checkpoint boundary and no published runtime
snapshot. The approved bootstrap option permits starting measurement after a
valid snapshot; it does not bypass the production signature chain.

### Nonce-bound capacity verifier v1/v2 — local primitive only

`a22n_capacity_challenge.py` issues a VM113 challenge with a random 256-bit
nonce and a validity window capped at 30 seconds. It verifies a signed v2
receipt against a separately owner-pinned public key, observer/key identities,
strictly increasing sequence, exact policy/plan/runtime hashes, guest and
Docker identity, mount inventory, and byte/inode reserve floors. Replay state
is a mandatory explicit caller input, the receipt binds SHA-256 of exact
challenge bytes, and signature Base64 must be canonical. Challenge bytes must
be canonical, and the trusted caller must pass the exact bytes returned by the local generator
(the verifier cannot prove their origin). The receipt digest covers the
canonical signed envelope. Verification does not atomically consume or advance
replay state; the caller must serialize and durably commit it. The module has no network client,
observer signer, durable transaction, fresh remeasurement, or Docker create
authority. The executable allowlist stays empty; this local synthetic primitive
does not satisfy live capacity admission or A22-N acceptance.

### Atomic capacity replay state — local-only primitive

`a22n_capacity_replay.py::consume_capacity_receipt` uses its own
`a22n-capacity-replay-v1` SQLite schema. It atomically verifies and persists
nonce, canonical payload digest, canonical signed-envelope digest, raw envelope
digest, request ID, observer/key scope and sequence. The transaction is
serialized by SQLite and advances sequence only for the exact observer/key
pair. The replay DB is not the create-authorization consume ledger; no
automatic migration or downgrade is provided. Missing, corrupt, unavailable,
or wrong-version state fails closed. It returns the existing
`nonce_bound_capacity_receipt_verified_not_authorized` status and has no
observer, signer, Docker, authorization, or executor side effects. Local
synthetic cases cover reopen/replay, changed input, sequence scope,
rollback, lost commit acknowledgement followed by fresh-connection read-back,
corruption, concurrency, and invalid/stale/below-floor receipts leaving state
untouched. No VM, Linux private-volume setup, or live observer was used;
production provisioning and Linux durability review remain outstanding.
After any commit exception, the implementation reconciles the exact durable
row and sequence through a fresh connection. It reports a verified result only
when that read-back proves commit; an unresolved result is explicitly unknown
and has no downstream executor or sender to invoke.
The complete `sqlite_master` inventory must match the two tables and expected
automatic indexes exactly. Extra triggers, views, indexes, or objects fail
before consume; the post-commit read-back also requires a valid full inventory.
Parent/file device and inode are rechecked after open, before commit, after
read-back, and during reconciliation. An identity change detected at these
checks yields unknown. This is best-effort path validation, not race-free binding
of the SQLite connection to the exact inode; it assumes an immutable root-owned
`0700` directory with no concurrent privileged path writer.
There is no independent monotonic anti-rollback anchor: restoring an older valid
SQLite copy can rewind replay state. Do not use this ledger in production or
resume acceptance after restore until a trusted external checkpoint and explicit
reconciliation procedure are implemented and tested.

## Unified NEWS coordinated capture driver

`news_checkpoint_driver.py` joins the existing PostgreSQL artifact callback,
NEWS file/Redis callback builder, Temporal search snapshot callback, and
`checkpoint_capture_coordinator.capture_checkpoint_components`. It accepts a
declarative `news-coordinated-capture-plan-v1`; the plan must contain the full
Docker writer roster (`projects`, each exact `writers` list and matching
`expected_services`) and exactly these 14 component IDs:
`news-roles`, `news-0`, `control-roles`, `control-0`, `postiz-roles`,
`postiz-0`, `postiz-1`, `hourly-articles`, `logs`, `media`, `state`,
`uploads`, `redis`, and `elastic-repo`. Omissions, extra/mismatched component
IDs, duplicate JSON keys, incomplete service rosters, or unknown component
kinds fail before the coordinator changes writer state. Plans carry only
allowlisted target data; they cannot provide shell commands or import names.

The operator-facing Python entry is `capture_to_path(plan_path=...,
evidence_path=..., approved_plan_sha256=..., supervisor=..., read_boot_id=...,
check_quiescence=...)`. The caller must supply a locally constructed
`supervisor` implementing the exact API consumed by
`checkpoint_writer_fence`, and a separate callable `check_quiescence` which
returns literal `True` only while the independently pinned databases and other
writers remain quiescent. For PostgreSQL, reuse
`build_docker_exec_psql_quiescence_probe` with independently read-back
container aliases, full IDs, role/database and system-identifier pins. The
driver rechecks this callable before and after each component while the
coordinator holds its cooperative lock and writer fence. It returns and writes
only `captured_unsigned` evidence; the receipt explicitly states that boundary
signature and owner-generation evidence are absent. It does not sign, verify
restore, or authorize a production capture. The evidence destination must be a
new file in an existing private directory; capture outputs are no-overwrite.

Provide `approved_plan_sha256` through a separate trusted configuration after
independent review of the capture inventory. Review the exact container IDs,
database and repository names, volume sources, archive mount and writer
roster. Hash the complete plan as UTF-8 JSON with sorted object keys, compact
separators and no trailing newline. Preserve array order. The driver checks
this pin before consulting the supervisor or constructing capture callbacks.
The operator entry always constructs the built-in capture callbacks from the
verified plan. The caller cannot replace them through an entry point argument.
PostgreSQL, Redis and Search callbacks use the same local Docker binding as
the quiescence probe. The binding selects `unix:///var/run/docker.sock`
explicitly and rejects environment overrides for the Docker host, context or
TLS settings before a capture starts.

Example operator integration (runtime-specific supervisor and current
readbacks are injected, not loaded from an untrusted plan):

```python
from pathlib import Path
from news_checkpoint_driver import capture_to_path, load_plan
from postgres_quiescence_probe import build_docker_exec_psql_quiescence_probe
from checkpoint_capture_supervisor import PinnedCaptureSupervisor, read_linux_boot_id
import docker_supervisor as e2_docker_supervisor

plan = load_plan(Path("/etc/editorial/checkpoint-plan.json"))
supervisor = PinnedCaptureSupervisor(
    approved_projects=independently_read_back_full_writer_roster,
    backend=e2_docker_supervisor,
)
probe = build_docker_exec_psql_quiescence_probe(targets=independently_pinned_db_clusters)
evidence, evidence_sha256 = capture_to_path(
    plan_path=Path("/etc/editorial/checkpoint-plan.json"),
    evidence_path=Path("/mnt/checkpoint/checkpoint.receipt.json"),
    approved_plan_sha256=independently_approved_plan_sha256,
    supervisor=supervisor,
    read_boot_id=read_linux_boot_id,
    check_quiescence=probe,
)
```

The E2 backend delegates exact Docker Engine GET/readback and the cgroup/drained
proof to its existing functions. `PinnedCaptureSupervisor` restricts its
mutations to `stop --time 10` and `start` on independently approved full writer
IDs, rejects all other Docker methods, requires the backend's literal local
Unix-socket endpoint, and allows only GET of the exact approved Compose roster
filters. The module has no Docker `kill`, `exec`, create, remove, or engine
write permission. `approved_projects` must come from a fresh trusted runtime
readback and match the plan byte-for-field before any fence action; the plan
cannot grant itself authority. The code path has only synthetic local
integration coverage and is not a VM113 or production checkpoint receipt.
Run the operator module with both immutable code directories on `PYTHONPATH`
(`deployment/e8` and `deployment/e2`); hash-verify that bundle before import.

## PostgreSQL checkpoint quiescence callback

`postgres_quiescence_probe.PostgreSQLQuiescenceProbe` implements the existing
`check_quiescence()` callback contract used by
`capture_checkpoint_components`: it returns the literal `True` only if every
configured PostgreSQL target is still the exact independently pinned container,
the read-only probe session has its pinned database role/database/system
identifier and complete statistics visibility, and the cluster has zero other
client backends and zero prepared transactions. It checks container identity
before and after each read-only transaction. Connection factories must use a
bounded connect timeout and a dedicated observer role; failures are redacted
and fail closed.

The probe keeps only aggregate counts and reason codes in memory
(`observations`/`last_summary`); it never returns session addresses, PIDs,
application names, query text, credentials, or exception text. The coordinator
continues to require `check_quiescence() is True`, so the adapter does not alter
the capture-evidence-v2 contract. Supply fresh container IDs, PostgreSQL system
identifiers, and probe-role pins from independently checked readbacks. The
existing point-in-time `checkpoint-live-postgres-clients.json` is only an
aggregate by client container name and does not provide current client-session
addresses or application roles; the draft writer roster is not an approved
complete roster. Neither artifact alone is enough to authorize a live capture.
Only synthetic tests were run for this adapter; no VM or live database was
queried.

### Docker `psql` quiescence adapter

`build_docker_exec_psql_quiescence_probe` is the production-shaped transport
for the same coordinator callback. For each pinned PostgreSQL cluster it checks
the alias resolves to the exact pinned container ID, then runs one
`docker exec <exact-id> psql` command over the container's local Unix socket.
The command is a single explicit `BEGIN READ ONLY` / `COMMIT` transaction that
returns only the fixed identity fields and aggregate counts consumed by the
shared quiescence validator. It checks container identity again after the query.
The Docker CLI is forced to `/var/run/docker.sock`; non-empty
`DOCKER_HOST`, `DOCKER_CONTEXT`, `DOCKER_TLS_VERIFY` and `DOCKER_CERT_PATH`
environment overrides are rejected. `psql` is forced to the container's local
socket and uses `--no-password`. No shell, network connection, DSN, password,
or psycopg object is used. stderr is discarded and every command has a bounded
timeout.

Supply fresh independently pinned rows for alias, full container ID, probe
role, database, and PostgreSQL system identifier from
`checkpoint-live-pg-probe-identity.json`. The adapter uses the pinned role and
system identity in every result check; `pg_stat_activity` visibility must be
complete. The saved receipt is point-in-time evidence, not a durable runtime
admission or approval. Synthetic tests exercise the exact Docker argv and
read-only SQL shape with a fake subprocess runner; they do not execute Docker or
query VM113.

## VM113 read-only QGA/Docker refresh — 9 December 2026, 01:51–01:53 MSK

Through the existing root SSH session to Proxmox `10.20.30.142`, the host
reported VM113 `running`, 2 vCPU and 15 GiB configured RAM; QGA ping succeeded.
Guest hostname was `max-postiz-editorial`, while the PVE config name is
`max-postiz-cas-clone`. Reconcile this identity before treating the VM as the
intended production target.

Guest RAM was 15,345,532 kB total and 11,487,476 kB available; swap was
4,194,300 kB total and 3,380,716 kB free. Memory PSI some/full avg10/60/300
was 0.00. `/proc/vmstat` still reports `oom_kill=3`; read-only kernel journal
read-back shows three Python cgroup OOM kills on 8 December at 04:46, 04:49
and 07:52 MSK. Their container identities and cause remain unresolved. Low
current PSI does not clear these events.

`df -B1` reported root `/` 123,690,532,864 B total / 118,426,218,496 B used /
5,247,537,152 B available (96%); `/srv/editorial-containers` 167,965,904,896 B
total / 119,096,205,312 B used / 40,262,987,776 B available (75%);
`/srv/max-postiz-e1` 52,521,566,208 B total / 44,588,797,952 B used /
7,915,991,040 B available (85%); and
`/srv/news-ru-checkpoint-archive` 8,350,298,112 B total / 2,199,552 B used /
7,901,827,072 B available (1%). No files or volumes were changed.

The complete `docker ps` read-back showed the Postiz stack, profile APIs,
databases and artifact store running; several reported healthy. No running
container with a poll-worker, prepare-worker, OpenCode, llama, model-router or
model-gateway role appeared in the inventory. Postiz ports were container-only
in this output; host proxy and LAN reachability were not tested. No fresh RSS
row was read from the NEWS database. The last documented storage-admission
check (7 December, 07:06 MSK) lacked the signed production snapshot; this
read-only refresh did not revalidate or issue that admission. A22-N was not
started or accepted. No publication or other external send was made.

## Canonical local check after E8 capacity handoff — 9 December 2026

The current checkout passed `python scripts/check.py` on Python 3.12.0 and
package 0.15.28. All nine stages passed: environment, dependencies,
installed-wheel (4/4), lint, configured format, two JavaScript interfaces,
isolated browser, pytest, and diff. Pytest reported 8,526 passed, 0 failed,
0 errors, and 230 skipped. The exact JSON and logs are in
`data/check-runs/20261209T071312Z-1156b457/`; pytest took 4,394.203 seconds.

The skips include Linux/POSIX and symlink capabilities unavailable on this
Windows test token, plus `TEST_DATABASE_URL` not configured. PostgreSQL gates
were not run. This does not verify Linux durability, Docker/VM runtime, the
observer transport, storage admission, RSS database read-back, live channels,
or production acceptance. No VM or Docker resources were changed, and no
external sends occurred. The execution allowlist remains empty.

## Capacity replay and create authorization boundary — 9 December 2026

Capacity receipt replay remains an independent, schema-versioned SQLite ledger
(`a22n-capacity-replay-v1`). It is not part of, and must not extend or share a
transaction with, the create-authorization consume journal. Authorization
consume remains schema v1. The replay API returns only
`nonce_bound_capacity_receipt_verified_not_authorized` and does not authorize or
execute Docker work.

The VM113 create executor is deliberately fail-closed with
`A22N_EXECUTOR_FINAL_CAPACITY_GATE_UNAVAILABLE`. Supplied observations cannot
replace a fresh measurement immediately before create, and competing writers
are not yet bounded or isolated across that interval. No authorization is
consumed and no Docker create occurs through this entry point. The public
`consume_vm113_authorization()` API also refuses with
`A22N_AUTH_FINAL_CAPACITY_GATE_UNAVAILABLE` before opening or writing its
journal. This prevents a caller from consuming authorization through the old
observation-only path. The executable allowlist remains empty. Separate
replay-store Linux durability, restore and anti-rollback controls, live observer
transport, and runtime acceptance remain open; no VM/Docker action or external
send was performed.

The current `execute_vm113_create_only(*, plan)` accepts no authorization or
runtime evidence arguments and contains no descriptor handoff or effect path.
It first applies the executable-plan gate, then returns the stable refusal.

Focused local regression on 9 December 2026: capacity replay, create
authorization, executor, and journal-copy suites — 123 passed, 4 skipped.
Pytest temporary files were placed under
`D:\Codex\check-runs\e8-contract-repair-20261209-final3`. Skips cover
Windows-only open-file replacement/`/proc/self/fd` semantics and the
intentionally disabled create path. Targeted Ruff and `git diff --check` passed;
the full canonical check was not run after this correction.

### Direct-consume closure follow-up — 9 December 2026

After the public VM113 consume API was changed to refuse before journal access
and the dormant descriptor/consume/Docker block was removed from the create
entry point, the focused four-suite E8 run passed 123 tests with 3 platform
skips. The run used pytest temp directory
`D:\Codex\check-runs\e8-final-capacity-stub-20261209-final`; targeted Ruff and
`git diff --check` passed. Skips are Windows file/`/proc/self/fd` limitations.
The full canonical check and Linux/VM/Docker acceptance remain open.

## Offline consume-journal copy candidate — 9 December 2026

`a22n_consume_journal_migrate.py` is an unaccepted offline copy candidate and is
not imported by executor or production startup. It opens the schema-v1 source read-only,
requires the exact v1 header/schema, integrity check, complete valid rows, no
SQLite sidecars, and an unchanged poison marker containing exactly `0`. It
writes only the authorization rows into a separate schema-v1 path, verifies
count and read-back, hashes the source/marker/output, and atomically publishes
without replacement. It creates no capacity replay tables, changes no schema
version, and is not approved to replace an operational journal. The machine receipt status is
`migration_only_not_antirollback_proof`.

The importer never overwrites a destination. If output is published but receipt
creation or directory durability fails, it reports
`A22N_MIGRATION_OUTPUT_PUBLISHED_INCOMPLETE` (or a more specific published
outcome code), leaves the output in place, and the same destination cannot be
retried. Reconcile the output hash and row count manually, then choose a new
unique destination. Local Windows tests inject directory fsync because Windows
rejects opening a directory for `fsync`; they do not prove Linux durability.
This utility is not a schema upgrade, anti-rollback evidence, production
replacement authorization, or restore-fencing proof. Independent capacity
replay state remains in its own schema-v1 ledger.

### Serialization and output-path hardening — 9 December 2026

The importer now takes the same consume serialization `flock` on the checked source
inode before reading and holds it, together with the SQLite read transaction,
through the durable migration receipt. Source inode and poison marker are checked
again before publication. On POSIX, the output directory must be owned by the
current effective user and not writable by group/other; a pinned directory fd,
`O_NOFOLLOW`/`O_EXCL`, dirfd-relative temp creation and no-replace links anchor
output publication. The synthetic race test proves the injected serialization
contract: a concurrent writer remains blocked through receipt creation.

Windows tests use an injected lock seam and do not establish Linux `flock`,
`openat`/dirfd, ownership, or filesystem durability behavior. Same-UID processes
remain inside the trusted offline operator boundary. Linux acceptance and external
anti-rollback/restore fencing are still required; no production gate changed.

### Durable directory sync and exact source-inode reads — 9 December 2026

On POSIX, the injected directory callback is now supplementary: each publication
step always calls `fsync` on the already-pinned output directory fd first. SQLite
opens the source through `/proc/self/fd/<locked-fd>` and verifies the device/inode,
so changing the original parent pathname cannot redirect it to a different DB.
A regression replaces the source pathname while keeping the original fd open and
checks that SQLite reads the locked inode. That regression is POSIX-only and was
skipped on Windows; Linux flock/dirfd/fsync acceptance remains open.

### Test-only fsync seam and pinned poison marker — 9 December 2026

The production importer entry point no longer accepts a directory-fsync callback;
the callback is available only on the private synthetic test helper. On POSIX,
real fsync of the pinned directory fd always runs before any observer/fault seam.
The poison marker must share the source journal's private input directory. It is
opened once with `O_NOFOLLOW` and retained by descriptor; owner, mode, link count,
size, device/inode and path identity are checked before and after each read.

Regression tests cover the callback-free public API, marker directory mismatch,
and marker path replacement. Windows cannot replace an open marker and skips that
race test; Linux flock/dirfd/fsync acceptance and anti-rollback remain open.

## Final canonical local check — 9 December 2026

The current checkout passed `python scripts/check.py` on Python 3.12.0 and
package 0.15.28. All stages passed, including installed-wheel (4/4), lint,
configured format, JavaScript, isolated browser, pytest and diff. Pytest reported
8,526 passed, 0 failed, 0 errors, and 230 skipped. The report and logs are in
`data/check-runs/20261209T091728Z-f473eb11/`.

The skips include Linux/POSIX and symlink capabilities unavailable to this
Windows test token, and the PostgreSQL gate because `TEST_DATABASE_URL` is not
configured. Docker is unavailable on this host. This is not Linux, PostgreSQL,
Docker or VM113 acceptance. The E8 offline migration has input ceilings of
512 MiB and 1,000,000 rows, but materializes validated rows and read-back in
memory; a reviewer estimated a possible 1.8–2.2 GiB peak at those maxima. That
estimate is unmeasured, so do not run it on a constrained guest or under load
without an available-memory check. No VM/Docker resources changed and no
external sends occurred.

## Current A22-N receipt/authorization contracts — 9 December 2026

Capacity receipt v3 is a new schema/helper for nonce-bound signed observations
including exact Docker network IDs. Replay DB schema v1 remains separate from
the authorization DB and now recognizes v2/v3 receipts while returning only
`verified_not_authorized`. V2 is historical and cannot satisfy a VM113 create
gate.

Authorization v4 binds stable owner-approved plan/policy/runtime hashes and
exact network IDs, without prebinding the SHA of a future final receipt. Its
verification is non-executable, uses a 300-second maximum lifetime, and treats
`reported_networks` as an untrusted caller claim. It does not establish a live
Docker network readback. The receipt signer likewise only signs supplied data;
no authenticated observer transport is connected.

Still blocking create/A22-N: source trust inputs from the owner-signed binding;
require v3 (not v2) at the future VM113 create boundary; provision a durable
anti-rollback replay anchor and tested restore; implement a no-retry observer
challenge/response; prove the complete writer/lifecycle roster and hold its
fence across the fresh final measurement and one create; review the exact
create handoff on Linux; then verify stopped resources and run the separate
72-hour synthetic workload. The authorization consumer and executor remain
fail-closed. No live observer, VM, Docker runtime, or external send was used for
these contract changes.

The generic replay entry point intentionally retains v2 compatibility for
historical evidence. The future VM113 create path must use
`consume_vm113_capacity_receipt_v3`, which rejects v2 before replay-store access.
That adapter remains non-authorizing and is not connected to the executor.

The replay ledger stops at 100,000 receipts or 256 observer/key scopes and
returns `A22N_CAPACITY_REPLAY_LEDGER_CAPACITY`; it never prunes replay history.
Challenge and receipt expiry are exclusive, so equality with `expires` is
expired. These are bounded local helper checks only, not runtime acceptance.
Validation still scans the ledger and builds replay sets up to that cap. A
local warm-cache benchmark at 100,000 rows measured 1.215 s validation,
0.176 s replay snapshots, 26.7/29.4 MB peak Python allocations, and a 65.45 MB
database. This excludes SQLite native allocation and process RSS; Linux and
production storage/concurrency remain unmeasured.
The v2 verifier now checks the exclusive challenge interval before the future
timestamp condition, so `observed_at == expires` has a direct regression and is
rejected as outside the window. Challenge suite: 52 passed; this is local
synthetic evidence only.


### Owner-trusted VM113 receipt preflight — 9 December 2026

`a22n_capacity_trust_preflight.consume_vm113_capacity_receipt_with_owner_trust`
validates owner-pinned auth-v4 plus exact raw runtime-binding-v3 bytes/runtime
identity, obtains the observer key from the owner binding, checks the
observer-signed policy and mount inventory, binds the challenge, then performs
receipt-v3 ledger replay. Success remains `vm113_capacity_evidence_verified_not_authorized` (replay
status `verified_not_authorized`); this is not authorization consumption and
does not enable Docker or an executor.

Provenance of `measured_network_ids` and `runtime_identity` remains the calling
layer's responsibility. The helper does not prove live held-socket provenance
and does not start observer transport. Windows tests use a test-only SQLite
seam. Latest repeated local checks: 202 passed, 1 Windows-only skip; targeted
Ruff and `git diff --check` passed. No live VM/Linux/Docker/production-ledger
evidence is available.

### VM113 guest receipt sampling helper — 9 December 2026

### VM113 sampler public API boundary — 10 December 2026

`collect_vm113_guest_receipt_sample` now accepts only `network_names` and
`expected_filesystems`; it always uses the module's actual read-only capacity,
held Docker socket, daemon/network readers, and filesystem measurement helpers.
Filesystem measurement now runs before that same socket context closes, followed
by a fresh network-ID and daemon-identity read. Any change during measurement
fails closed instead of returning a sample assembled across runtime identities.
Fake callbacks are available only through the underscore-prefixed
`_collect_with_test_dependencies` used by synthetic unit tests. This narrows
the public collector API but does not establish policy provenance or connect
the sampler to the fixed QGA observer, owner-trust coordinator, signer, or
anti-rollback receipt ledger. End-to-end sample provenance remains open.

`a22n_vm113_guest_receipt_sample.py` is a read-only guest-side observation
helper. It binds a bounded filesystem policy projection to the guest boot ID,
the held Docker socket peer and daemon identity, a double read-back of named
Docker network IDs, and measured filesystem UUID/device/available-space facts.
It returns `runtime_authorized=false`; it does not authenticate the supplied
policy, sign a receipt, consume replay state, authorize a create, or mutate
Docker. The caller must establish the owner-signature provenance before passing
policy values to this helper.

Its 34 local tests use synthetic socket, mount and `findmnt` fixtures, including
checks that the socket remains held through filesystem sampling and that daemon
or network changes during measurement are rejected. The sampler limits input
policies to 4 networks, 4 filesystem rows, 4 paths per row, 8 total paths, and
8192 aggregate UTF-8 bytes for path and mountpoint strings. One 12-second
monotonic deadline is passed to every Docker HTTP exchange; a watchdog shuts
down a stalled or slow-dribble connection at that absolute deadline. The
remaining time is also passed to each `findmnt` subprocess. Expiry fails
closed. The capacity read and synchronous filesystem syscalls cannot be
preempted, so this is not a hard end-to-end wall-clock guarantee if those
operations block; the collector fails closed after they return. No Linux
guest, VM113 Docker runtime, signed policy verification or signer round-trip
was exercised. It is not wired to the external observer or the create executor.
Connect timeouts, broken HTTP responses, oversized responses and deeply nested
JSON produce stable fail-closed probe errors rather than an authorization result.
Each individual Docker API call also rejects a timeout or future deadline above
60 seconds before opening a socket.
Socket creation or timeout-setup errors are normalized too, with socket cleanup
verified when setup fails.

Policy paths and mountpoints must be canonical UTF-8 before their aggregate
byte budget is computed. Lone surrogate code points are rejected as invalid
policy input before callbacks or host reads.

### Legacy prestart bundle downgrade guard — 9 December 2026

The existing prestart bundle manifest is version 1 and its fixture contains a
version-2 authorization. The current VM113 signed-bundle verifier requires
authorization v3 plus signed runtime-binding-v3 and two signed capacity
observations. The loader now rejects the historical v2 authorization with
`A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED` before returning evidence. This
is fail-closed behavior, not a successful prestart-bundle path. A versioned
manifest that carries the required capacity evidence and its signer-to-observer
trust binding remains to be implemented; E8 create acceptance stays closed.

### Static prestart bundle file-count boundary — 9 December 2026

The preceding legacy downgrade note records the earlier v1 loader/fixture
state. The current candidate static loader uses schema v2 and can verify the
signed authorization-v4, runtime-binding-v3, capacity policy, challenge,
receipt-v3, and bounded artifact map. It verifies signatures and bytes only:
runtime identity remains unmeasured, replay state is not consumed, and no
execution is authorized.

The v2 static bundle verifier caps the complete bundle at 256 files, including
`bundle.json`; payload paths therefore may number at most 255. This is only an
input-validation boundary. It does not produce runtime-matched evidence,
authorize Docker effects, or enable execution.
Windows tests validate 255 payload paths plus the manifest at schema-validation
time and reject 256 payload paths before opening them. The Linux descriptor
path and VM113 runtime remain unverified.

### Receipt freshness and sequence bounds — 10 December 2026

Receipt v3 uses the stricter of signed-policy `max_receipt_age_seconds` and the
20-second verifier ceiling in both owner-trust preflight and static bundle
validation; a policy-age failure occurs before replay state is written or the
receipt is reported as verified. Receipt v2 and v3 sequences are bounded to
signed 64-bit SQLite values.
These are local verifier/replay rules only. They do not authenticate an observer
transport, prove sample provenance, authorize Docker, or establish Linux/VM113
acceptance.


### Replay ledger candidate lookup update — 10 December 2026

Candidate nonce and canonical receipt digest are queried by equality against their existing UNIQUE indexes; sequence is read by observer/key primary key. Latest sequence/request-ID consistency is compared in SQL per scope instead of building a Python dictionary from every receipt row. A synthetic SQLite `EXPLAIN QUERY PLAN` confirmed SEARCH via the nonce, digest and scope indexes on this host. Full SQLite integrity and row-count scans remain for fail-closed history/cap enforcement, so total validation and consume work is still O(n) up to configured caps. The focused replay suite passed 29 tests with one Windows SQLite rename skip; Ruff passed. This is not a current-hash Linux performance benchmark, does not remove anti-rollback/restore requirements, and does not authorize VM113 create.


### Capacity replay result validation — 10 December 2026

The owner-trust preflight accepts only the exact
`nonce_bound_capacity_receipt_v3_verified_not_authorized` replay result. A
synthetic test confirms an unexpected result string cannot pass by containing
the success suffix and leaves the replay ledger untouched. This is code-level
validation only; it does not establish live observer provenance or authorize
VM113 creation.

### VM113 read-only capacity snapshot — 10 December 2026

The latest Proxmox UI/QGA read-only view recorded VM113 as running with 15 GiB
configured RAM and 14.18 GiB used (94.5%). QGA filesystem inventory reported:
root `/` 123,673,755,648 B total / 118,462,717,952 B used / 5,211,037,696 B
free (95.8%); `/srv/max-postiz-e1` 52,504,788,992 B total /
44,588,843,008 B used / 7,915,945,984 B free (84.9%); and
`/srv/editorial-containers` 159,359,193,088 B total / 119,099,731,968 B used /
40,259,461,120 B free (74.7%). The checkpoint archive mount was effectively
empty at 2,199,552 B used of 7,904,026,624 B. Do not interpret mount usage as
Docker reclaimable space.

The guest summary displayed `198.19.64.2` and `198.18.26.33`, while the
documented isolated-network inventory names only `198.19.64.2/28`; the Proxmox
note also describes an older no-NIC VM112 clone. VM identity/routes therefore
remain to be reconciled before relying on this snapshot for deployment.
This observation did not include guest `MemAvailable`, PSI, swap/OOM, inode,
container/image/volume/build-cache, temp-file or active-process inventories.
No files, containers or VM settings were changed or removed. It is not an
A22-N workload run, cleanup authorization, or production acceptance.

### Persistent anchor candidate review limits — 10 December 2026

Independent review found a path replacement/TOCTOU risk: the candidate validates
the SQLite path and filesystem device at construction, then reopens the database
by pathname without revalidating its identity or enforcing parent-directory
ownership/ACLs. A process able to modify that directory could replace the file
with an older database. The separate `st_dev` check also does not establish a
separate trust domain or reliable SQLite locking/flush semantics. In addition,
the candidate verifies the complete integrity state and rehashes the full chain
on each operation, yielding O(n) per operation and O(n²) cumulative append work.

The candidate is not installed or connected to an executor and must not be used
as a production anti-rollback anchor. Production work needs a protected trust
boundary, filesystem/process crash acceptance and an incremental verification
design or an independently authenticated monotonic service. Current tests cover
local files, reopen and threaded CAS only; they do not prove Linux ACLs, process
replacement races, power-loss durability or OMV restore.

### Independent security review: anchor and capacity preflight — 10 December 2026

The uninstalled SQLite anchor cannot detect restoring a coherent older copy of
both the anchor database and matching local ledger: it has no independent
monotonic authority. It is not production anti-rollback protection. Its path is
reopened by pathname after constructor-time checks, with no protected-parent
owner/mode/ACL guarantee; replacement and hard-link cases remain untested.

`consume_vm113_capacity_receipt_with_owner_trust` verifies signed values and
compares the caller-supplied network-ID mapping, but cannot prove those values
came from a fresh held-Docker-socket double-read. The evidence-only result stays
`verified_not_authorized`; stale, forged, cross-daemon and changed-between-reads
cases must be tested by the actual caller before any executable gate is allowed.
No create authorization or executor wiring is enabled.

### Bounded Docker inventory reads — 11 December 2026

`a22n_compose_fd_probe.py` now applies an absolute monotonic deadline to each
Docker JSON read, bounded by the smaller of the per-read timeout and any caller
deadline. Project inventory shares a 300-second hard deadline across listing,
per-container inspect and final inventory recheck; each default per-read cap is 8
seconds. The cap bounds up to 256 sequential containers but has not been measured
on representative Linux/Docker load. Slow-dribble responses are interrupted;
deadline expiration returns `A22N_COMPOSE_FD_DAEMON_READ_DEADLINE_EXCEEDED`.
Watchdog cleanup is bounded. Focused tests cover explicit/default slow-dribble,
shared-budget expiry, peer propagation and cleanup. Local Windows evidence does
not establish Linux Docker behavior or runtime authorization; the create gate
remains closed.

### Refreshing the current A22 offline input manifest — 11 December 2026

`a22n_candidate_manifest_refresh.py` reads the exact declared current input
closure once per file into one temporary snapshot and emits a review-only
candidate. Each input is checked for regular-file identity before and after its
read; this is not a cross-file atomic transaction. It rejects path inventory
drift, missing or symlink/reparse inputs, and files whose identity changes
during capture. By default the candidate is written to stdout;
`--candidate-out` creates a new file and refuses to overwrite an existing path
or the checked-in manifest. It updates only current source-input hash records.
Generated Compose hashes, effective-config hash, historical VM113 source-bundle
alternate hashes, and the `incomplete`/not-established scope remain unchanged.
Review the candidate with the existing full-merge offline test before applying
it. This tool does not authorize or start runtime.

### Повтор RSS после импорта C05

Для восстановления из полного архива VM113 переносить вместе с объектами исходный manifest.sqlite3 из согласованной копии. Проверять повтор той же операции именно в восстановленном экземпляре.

При логическом переносе C05 записи объектов сохраняют свои ID, но новый журнал загрузок принадлежит импортёру. До возобновления сбора на изолированной копии после import_seal вызвать метод ниже с проверенным исходным хранилищем той же контрольной точки и полномочиями обслуживания.

```python
destination.restore_news_operations(
    maintenance, source=original, instance_id=instance_id,
    checkpoint_id=page["checkpoint_id"], manifest_sha256=page["manifest_sha256"],
    total_revisions=total,
)
```

Метод сверяет исходные завершённые операции и содержимое импорта, возвращает число перенесённых операций. Повтор возвращает ноль. Проверить совпадение ID, квитанции и SHA-256 при повторном put на копии. Если исходный журнал отсутствует или проверка завершилась ошибкой, сохранить паузу и восстановить согласованную копию. Автоматический вызов этого метода в штатном файловом восстановлении не требуется.
