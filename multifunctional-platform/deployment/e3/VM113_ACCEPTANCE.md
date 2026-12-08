# VM113 E3 acceptance

**Дата:** 27 ноября 2026, Europe/Moscow  
**Ветка:** `codex/multifunctional-platform-e0`  
**Пакет:** строго `0.15.28`

## Область проверки

На VM113 развернуты четыре отдельные синтетические копии `news`, `recipes`, `finance` и `trend-media`: отдельная PostgreSQL, роль control registry, API, BFF и disposable Postiz owner. Каждый профиль создавался через нативный `/profiles` UI. Все профили остались `paused`, с `approval=manual`, пустыми sources, targets и bindings. Активация опроса — `paused`.

Внешних отправок не было. Browser context блокировал до сети все внешние запросы; в квитанциях `external_actions=0` и `unexpected_external_request_count=0`. Заблокированные попытки Stripe, flag-icons и локальный copilot prefetch считаются фоновыми запросами интерфейса, а не успешными сетевыми обращениями. VM112 и рабочие серверы не менялись.

## Закреплённые артефакты

| Компонент | Проверенное значение |
| --- | --- |
| Установленный wheel | `max-postiz-agent==0.15.28`; SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446` |
| Пакетное содержимое | 205 файлов из wheel сверены с установленным `RECORD` в [REUSE_MANIFEST.md](../../docs/REUSE_MANIFEST.md) |
| Registry patch | SHA-256 `aed999b7b6271eed5f419fc2693ee990e2b5a9ffa4173c7efbcbffd4130bb0d4` |
| Базовый image API | `sha256:b194237a2792dfd29042aca0247a09c22b95d7583a2a810a0e3279b0bd4112d1` |
| Итоговый image API | `sha256:0cda862f6394659a78564b50cf5688c0e2c6c9bc16bb11ebb434d04797510dd0` |
| Postiz UI/BFF | `sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9` |
| PostgreSQL | `postgres:16.15-bookworm`, `sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f` |

`max-postiz-platform-e3:0.15.28-dsn` на VM113 разрешался в точный base digest `b194…`. Изолированный overlay собран без сети:

```sh
docker build --network none \
  --build-arg EDITORIAL_BASE=max-postiz-platform-e3:0.15.28-dsn \
  -t max-postiz-profile-api-e3:0.15.28-registry-aed999b7 \
  /srv/max-postiz-e1/e3-api-20261127/build-profile-api-aed999b7
```

Image smoke подтвердил `max_postiz_agent.__version__ == importlib.metadata.version("max-postiz-agent") == "0.15.28"` и установленный `/opt/editorial/profiles/registry.py` с закреплённым SHA выше.

## Проверенные команды и результаты

Для каждого ID `e3-news`, `e3-recipes`, `e3-finance`, `e3-trend-media`:

1. Подготовлен отдельный instance root из зафиксированного source snapshot; на каждую synthetic DB выполнен штатный `editorial-db-init`. Для finance и trend-media результат запуска: `EDITORIAL_INSTANCE_DATABASE_READY`.
2. Только сервис `profile-api` пересоздан с overlay image. `postgres`, UI/BFF и другие сервисы не перезапускались этой командой:

   ```sh
   docker compose \
     --project-directory /srv/max-postiz-e1/e3-api-20261127/compose-set-b194/<id> \
     --env-file /srv/max-postiz-e1/e3-api-20261127/compose-set/<id>/.env \
     -p <id> \
     -f /srv/max-postiz-e1/e3-api-20261127/compose-set-b194/<id>/compose.yaml \
     -f /srv/max-postiz-e1/e3-api-20261127/profile-api-overrides-aed999b7/<id>.yaml \
     up -d --no-deps --force-recreate profile-api
   ```

   `.env`, owner IDs, DSN, keys and login files остаются в ignored VM runtime. Их значения не входят в команды, отчёт или Git.

3. Каждый API вернул `GET http://127.0.0.1:18092/health` → HTTP 200, `ready`, version `0.15.28`, `worker_mode=api_only`.
4. Для каждого Postiz namespace запущен `deployment/e3/browser_probe.py` в `max-postiz-profile-api-e3:0.15.28-registry-aed999b7`, с `--network container:e3ui-<slug>-postiz-1`, отдельным `.invalid` owner login-файлом только для чтения, `service_workers=block`, loopback origin `http://127.0.0.1:14007` и `/usr/bin/google-chrome`.
5. Четыре RWR результата: один штатный `PUT` создания собственного paused/manual профиля; после reload API и видимый textbox совпали, в каждом доступен один textbox в region `Редакция профиля`. У всех четыре `page_errors=0`, непустых role-alert — 0, sources/targets/bindings — 0, активация — paused, неожиданных внешних запросов и внешних действий — 0.

Первый `news` probe получил успешный PUT, но завершился `E3_PROFILE_RELOAD_FAILED`: `get_by_label(..., exact=True)` не находил реальный textbox. Повторного create не было. Read-only reconciliation подтвердил сохранённый профиль и его ревизию; в новой read-only browser сессии fresh reload показал доступный textbox, и его JSON точно совпал с API config. Диагностика показала: точный `get_by_label` count 0, а region `Редакция профиля` и вложенный textbox count 1. Locator исправлен в `bbc0d79`; затем recipes, finance и trend-media прошли полные RWR по исправленному probe.

## Изоляция профилей

Read-only BFF матрица выполнена после четырёх созданий. Из каждой owner-сессии собственный профиль читался с HTTP 200 и список содержал только собственный ID. Все 12 запросов к трём уже существующим чужим ID завершились HTTP 404 `INSTANCE_UNKNOWN` (3 × 4). Не было неразрешённых мутаций, непустых alert или page errors.

После A04, когда только synthetic news Postiz был остановлен и восстановлен штатным nginx, выполнена одна отрицательная cross-write попытка: news owner направил корректную paused/manual пустую конфигурацию на `e3-recipes`, `expected_revision` был актуальной recipes revision, `topics.include=["synthetic-cross-isolation"]`, UUID команды был новым. News BFF вернул HTTP 404 `INSTANCE_UNKNOWN`; повторов не было. Read-after-write GET остался 404.

Ревизии до/после:

- `e3-news`: `sha256:7763819f27c0b7add26ddb9f88430140672ec8102c362adfb1d419958de5ec` → тот же hash.
- `e3-recipes`: `sha256:2fde953ac25058df9948e1bcdaaf0a95ef24f9aa694c719c179815a60f83cd2e` → тот же hash.

Через DSN каждой test-only роли выполнен только `SELECT count(*) FROM editorial_control.commands`; identity scope также совпал с ролью:

| Роль / область RLS | До cross-write | После |
| --- | ---: | ---: |
| `api_e3_news` / `e3-news` | 1 | 1 |
| `api_e3_recipes` / `e3-recipes` | 1 | 1 |

Это подтверждает, что единственная чужая команда не создала command/revision и не затронула данные обеих областей. Отдельная read-only сверка dump/ACL выполнялась root.

## Persistent E3 uploads

**Дата:** 27 ноября 2026, Europe/Moscow. Перед изменением проверено, что у всех
четырёх Postiz контейнеров `/uploads` смонтирован как пустой `tmpfs`, а целевые
named volumes отсутствовали. Таким образом, переносить существующие uploads
перед переключением было нечего. Для E1 disposable Compose конфигурация не
менялась; VM112 и рабочие сервисы не трогались.

В Compose 5.6.0 для каждого UI project последовательно применён отдельный
test-only `compose.uploads-fixture.yaml`. Overlay удаляет `/uploads` из `tmpfs`,
монтирует writable volume с `nocopy: true` и маркирует его своим instance ID:

| Профиль | Compose project | Docker volume | Synthetic marker SHA-256 |
| --- | --- | --- | --- |
| news | `e3ui-news` | `e3ui-news-postiz-uploads` | `90ce1cb5ff3fcea04e225668a0df6ef96d9673ce7a1eed5f866e91ca6bb6183a` |
| recipes | `e3ui-recipes` | `e3ui-recipes-postiz-uploads` | `5a376a83d8b16b8956dba53bd9c3989b0b1ede53319bd696b80e6a85fe0cbf67` |
| finance | `e3ui-finance` | `e3ui-finance-postiz-uploads` | `01dd4f851d4e96fe18667294828b58dc51f6401442af3b8611b7d25b22d1a6e4` |
| trend-media | `e3ui-trend-media` | `e3ui-trend-media-postiz-uploads` | `1c36a5036b7b43ffeb6c88a6a0b1792676afb0ec14a7ba8c98b4fc9c5ac154e1` |

Each service was recreated once to move from empty tmpfs to its volume, then
recreated again after writing its marker. All four marker hashes remained
unchanged. Twelve cross-profile checks confirmed no profile could see another
profile's marker. `check_stack_isolation.py` A04/readback passed for 28 services
and 13 internal networks; it confirmed all four exact volume names and owner
labels, no cross-profile mount overlap, and the pinned API/UI images.

Registry revisions matched before and after for all profiles:

- `e3-news`: `sha256:7763819f27c0b7add26ddb9f88430140672ec8102c362adfb0d1b419958de5ec`
- `e3-recipes`: `sha256:2fde953ac25058df9948e1bcdaaf0a95ef24f9aa694c719c179815a60f83cd2e`
- `e3-finance`: `sha256:1f4181298f15117b5f161757b993b5d6d9f58dedcedfe83bea983f745a38c472`
- `e3-trend-media`: `sha256:3d0fc00a3704b4ed704967bf96d05170b4c0021c748f1deb1f34011ddea4c3b7`

The 16 sibling non-Postiz UI service container IDs also matched before and after. This
acceptance uses direct synthetic files under `/uploads`; it is not an HTTP
browser upload test. It does not establish Docker-volume backup/restore, which
is tracked separately, or change the E1 disposable storage policy. No source
polling, generation, scheduling or external sends occurred. Redacted receipts
remain on the VM in `/srv/max-postiz-e1/e3-uploads-acceptance.srBeLmeO/`.

## Сохранённые локальные отчёты

8 декабря 2026 года на VM113 отдельно проверены TCP-маршруты к PostgreSQL
из контейнеров четырёх тестовых редакций. Каждая редакция подключилась к
своей БД, все 12 перекрёстных подключений отклонены. Четыре сети внутренние
и разные, опубликованных портов PostgreSQL нет. SQL-запросы в этой проверке
не выполнялись. Результат подтверждает сетевую изоляцию и дополняет прежние
проверки API, BFF и ролей PostgreSQL. Отчёт сохранён локально в игнорируемом
`data/check-runs/vm113-storage-observer-draft/e3-four-live-network-matrix.json`.

Подробные JSON receipts и файлы синтетических login/config лежат только в ignored VM path `/srv/max-postiz-e1/e3-browser/data/`. Они не добавлены в Git. Итоговые receipts: `e3-{news,recipes,finance,trend-media}-browser-rwr-*`, `e3-{news,recipes,finance,trend-media}-cross-profile-readonly-v2.json` и `e3-news-to-recipes-crosswrite-v1.json`.

## Ограничения

Это изолированная VM113 acceptance для API, BFF/UI, browser reload и registry isolation. MAX/Telegram не подключались, материалы не собирались, публикации, опрос источников и внешние отправки не запускались. A04 проверил восстановление тестового Postiz UI после остановки контейнера; он не заменяет полную проверку восстановления всего стека, backup/restore или migration recovery.
