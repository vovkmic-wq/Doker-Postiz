# E5: проверка S08 normalizer на VM113

Дата проверки: 26 ноября 2026, Europe/Moscow. Это изолированный build/smoke,
не запуск production и не завершение E5.

## Стенд и исходник

- Proxmox read-only status: VM112 `stopped`; VM113 `running`, 12 GiB RAM.
- Отдельный VM113 том 50 GiB смонтирован в `/srv/max-postiz-e1`; после подготовки
  исходника оставалось около 47 GiB. Docker data root —
  `/srv/editorial-containers/docker` на отдельном 160 GiB томе, около 98 GiB
  свободно. Корневая ФС VM занята на 96%, поэтому крупные данные туда не писались.
- VM113 не имеет гостевого LAN IPv4. Доступ шёл через Proxmox QEMU guest agent;
  сетевые интерфейсы и маршруты не изменялись.
- Проверенный исходник: ветка `codex/multifunctional-platform-e0`, commit
  `6c101d6`. На стенд переданы только 106 отслеживаемых файлов профилей и
  `recipes-v1` integration contracts. SHA-256 сжатого архива:
  `fda5a2b0a18c184a6379c1ee1f5cd7e5b56495d55330ba52938793bc272b8667`.
- Базовый образ `max-postiz-editorial-e1:0.15.28` проверен по image ID
  `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.

## Фактический прогон

`build_vm113_normalizer.sh` собирает из локального кэша с `--network=none` и
`--pull=false`. На VM113 image
`max-postiz-recipe-normalizer-e5:0.15.28-6c101d6` собран с ID
`sha256:e771a320e23aa72fb15340280556d78a89e3dd9e29efdb95b7278a86def81a5f`.

`run_vm113_normalizer_smoke.sh` сверяет этот ID и запускает одноразовый
контейнер без сети, с read-only root, без capabilities, с `no-new-privileges`,
лимитами 768 MiB RAM/1 CPU и UID 10001. Скрипт проверяет package/version
0.15.28, запускает C07 через C05 `VolumeAssetStore` на синтетическом рецепте,
проверяет четыре порции, удвоенное количество ингредиента, одну следующую
ревизию и точный numerator/denominator в conversion map. Временный C05 store
находится только в tmpfs.

Результат внутри контейнера:

```text
package=0.15.28 C07_C05=passed revision=2 servings=4 serving_map=exact
```

## Границы доказательства

Это доказывает build и изолированный запуск одного S08-образа на VM113 с базой
0.15.28. Оно не доказывает полный Compose, подключение к живым S03/S04/S06,
PostgreSQL claims/CAS, автоматическое восстановление, перевод или публикацию.
Проверка не использовала внешнюю сеть и не отправляла публикаций. Существующие
host-службы VM113 не перезапускались; VM112 и рабочие серверы не менялись.

## S05 — изолированная база для C03/C04

Добавлен `compose.editorial-postgres.yaml` с отдельным named volume, внутренней
Docker-сетью без опубликованных host-портов и параметром закреплённого локального
image ID PostgreSQL 16.15. `S05-init-roles.sh` создаёт раздельных владельцев
схем `s03` и `s04`; пароли поступают только из Compose secrets. Инициализация
предназначена для новой пустой базы, а не для подключения к рабочей БД.

На VM113 Compose config прошёл. Первая попытка запуска выявила, что
`cap_drop: ALL` блокировал штатный `chown/chmod`; контейнер остановлен, исходные
volume и логи сохранены. Вторая попытка шла в новом проекте/volume с capabilities
`CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `SETGID`, `SETUID` и image
`sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f`
(PostgreSQL 16.15-bookworm).

Результат второй попытки: `healthy`; схемы `s03` и `s04` принадлежат отдельным
ролям, обе роли не-superuser и не имеют USAGE к соседней схеме; Compose network
отмечена internal, опубликованных портов нет. Строка в `s03` сохранилась после
перезапуска контейнера, health вернулся в `healthy`. Тестовый контейнер остановлен;
оба набора тестовых volumes/logs сохранены на отдельном томе.

Это проверка базового S05 запуска, разделения схем и сохранения после штатного
restart. Она не доказывает crash/restore, миграции, backup, C03/C04 API,
CAS/fencing или контрактные транзакции. Роли не заменяют отсутствующую бизнес-логику.

### S05 role credential correction и S03 vertical slice

В ходе подключения S03 отдельная проверка установила, что первоначальный
bootstrap создавал роли без пригодного пароля. Секреты читались корректно, но
передача через env-подстановку в psql не задавала ожидаемый verifier. Инициализатор
исправлен: он формирует временный dollar-quoted SQL-файл в tmpfs с mode 0400;
healthcheck теперь требует `rolcanlogin` и непустой `rolpassword`. Старые тестовые
тома и отчёты сохранены. На новом проекте/volume p4 helper-контейнер отдельно
аутентифицировался как `s03_state_store`; секреты и тестовые учётные данные
остаются только в ignored runtime-файлах.

Добавлен экспериментальный S03 PostgreSQL HTTP entrypoint поверх exact base
0.15.28. Реальная VM113 проверка выполнила явную schema v1 migration от роли
S03 и HTTP smoke: синтетическая команда, два конкурентных CAS writers (ровно
один победитель), idempotent replay, inspect/read/audit. Итог:
`S03_HTTP=passed concurrent_cas=one_winner idempotent_replay=passed audit=single`.
В базе было две изолированные синтетические команды/аудита с учётом предыдущего
smoke. S03 image ID:
`sha256:396124fe4188115e1100cab0415dc875ded57b2057ccf8cdb832a59a33516359`;
PostgreSQL image ID:
`sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f`.
Оба тестовых Compose проекта остановлены после проверки, данные сохранены.

Это пока только частичный S03. На первом срезе были доступны 7 из 18 операций;
после ack-outbox — 8, после claim lifecycle — 12. Readiness намеренно возвращает
503 `S03_INCOMPLETE`: остаются шесть effect lifecycle операций. Записи новых
service actors всё ещё fail closed: claim binding пока не проверяется и не
потребляется в той же транзакции, что `state.write`; отсутствуют полная transition
matrix, C14 identity, S04 job API, полный C04 receipt workflow и backup/restore.
Синтетический smoke не доказывает завершённый C03/C04 workflow.

### S03 ack_outbox acceptance на VM113

26 ноября 2026. Source archive SHA-256:
`bdf856b13ca5bd7e8de3b54b8cc0729608e013532f47190a05d04ff253efa894`.
Образ `max-postiz-state-store-e5:0.15.28-s03-ack-e4e9bc4-v2` собран на VM113
офлайн (`--network=none --pull=false --no-cache`) поверх exact base
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`;
image ID — `sha256:9ae6f457e3f9e26cfe685a1a4b7a6eca19f22640298e72bbee7abd2a3ff80863`.
Build gate подтвердил оба значения wheel/package `0.15.28`.

Контейнер запущен на внутренней сети `e5s05-validation4_editorial_storage`,
без host ports, как UID/GID 10001, read-only root, без capabilities,
с `no-new-privileges`, лимитами 768 MiB/1 CPU/128 PIDs. После synthetic S01
`state.write` с outbox событием S02 подтвердил ack; точный повтор вернул ту же
квитанцию, другой input hash дал 409, запрос S01 получил 403. Совместный прогон
также повторил concurrent CAS и audit:

```text
S03_HTTP=passed concurrent_cas=one_winner idempotent_replay=passed audit=single S02_ack=passed exact_replay=passed mismatch=409 wrong_role=403 run=279d717d5369467a
health_live=200
health_ready=503 S03_INCOMPLETE
```

503 readiness ожидаем: доступны 8 из 18 операций; claims/fencing, effect ledger,
полная transition matrix, C14 identity, S04/C04 workflow и backup/restore
остаются открыты. Первый runtime smoke обнаружил, что file-backed секреты
`0400 root:root` недоступны UID 10001; запуск остановился до API-тестов. Повтор
использовал отдельные ignored копии с владельцем 10001 и mode 0400. Будущие
secret-файлы должны принадлежать UID 10001 с ограниченными правами. Итоговые S03
и PostgreSQL контейнеры остановлены; test volumes и отчёты сохранены. VM112
`stopped`, VM113 host-службы active, реальные отправки не выполнялись.

### S03 claim lifecycle acceptance на VM113

26 ноября 2026, schema migration v3. Source archive SHA-256:
`b3e6726ada862c4fe8eb451c30b002226f7f5f36e887bcd791ad4c74c1907468`.
Image `max-postiz-state-store-e5:0.15.28-s03-claims-v5` собран офлайн на exact
base `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`;
wheel/package gate прошёл на `0.15.28`. Image ID:
`sha256:4e2b12d8a755ed7f7689ccda4a81d824f85532f70c11f0205aebd4c30c228be8`.
v3 migration дважды выполнялась на тестовой p4 DB, обе завершились с exit 0.

S04 synthetic credential прошёл через API на внутренней сети. PostgreSQL-backed
smoke проверил: один winner из двух параллельных bind на ресурс; повтор bind и
renew; монотонный fence при revoke; запрет stale revoke менять successor;
глобальную уникальность `(job_id, queue_epoch)` для разных ресурсов; expiry,
отказ renewal после expiry и новый fence для successor. Append-only claim_event
содержит ровно пять bind, один renew и четыре revoke для прогона; идемпотентные
replay не добавили лишних событий:

```text
S03_CLAIMS=passed concurrent_bind=one_winner epoch_reuse=blocked bind_replay=stable renew_replay=stable revoke_barrier=advanced stale_revoke=blocked expiry_no_resurrection=passed event_ledger=10 run=1dc1d078ce3446
health_ready=503 S03_INCOMPLETE missing=state.begin_effect,state.inspect_effect,state.inspect_job_effects,state.reconcile_effect,state.record_effect,state.use_effect
```

После применения v3 повторная acceptance на одном v5 container прошла обеими
частями: S01/S02 outbox и затем claims под S04 synthetic identity:

```text
S03_HTTP=passed concurrent_cas=one_winner idempotent_replay=passed audit=single S02_ack=passed exact_replay=passed mismatch=409 wrong_role=403 run=9982ae39a0434ca0
S03_CLAIMS=passed concurrent_bind=one_winner epoch_reuse=blocked bind_replay=stable renew_replay=stable revoke_barrier=advanced stale_revoke=blocked expiry_no_resurrection=passed event_ledger=10 run=b28450c4a84145
```

Контейнер использовал UID/GID 10001, read-only root, `cap_drop: ALL`,
`no-new-privileges`, лимиты 768 MiB/1 CPU/128 PIDs и внутреннюю сеть без host
ports. После acceptance контейнеры остановлены, DB volumes и следы прогонов
сохранены. Ранее v3 smoke выявил отсутствовавший fence в claim event; исправление
проверено на v5. Все пять VM113 host-служб остались active, VM112 — stopped.
Этот slice не выполнял внешних эффектов, публикаций или обращений к адресатам.

Полный `scripts/check.py` намеренно не запускался: исходники текущего checkout
имеют версию 0.15.18, а запуск нарушил бы ограничение использовать только
0.15.28. Здесь зафиксированы focused проверки S03 и runtime acceptance на
закреплённом Docker base 0.15.28. Общая suite на соответствующем source checkout
остаётся непроверенной; старые версии продукта для неё не использовались.

### C03 effect lifecycle: source-side slice, runtime ещё не выполнялся

В ветке добавлены schema v4 (`effect_allowance`, `effect_event`) и HTTP paths для
`begin_effect`, `use_effect`, `inspect_effect`. Permit выдаётся как HMAC от
закреплённого secret-file, хранится только его hash; использование атомарно
сериализуется с claim revoke на том же resource lock. События аудита сохраняют
точный request hash, но очищают capability. Для точных повторов подготовленный
permit детерминированно воспроизводится; consumed permit возвращает `spent`,
повторный `use_effect` получает конфликт. Claim и effect event ledgers защищены
PostgreSQL triggers от UPDATE/DELETE.

Локально: 9 S03 unit tests, Ruff, py_compile, Compose YAML и contract package
check прошли. Это не PostgreSQL acceptance: Docker Desktop недоступен, новый
образ и migration v4 на VM113 не собирались/не запускались.
Синтетический `S03_PERMIT_KEY_SECRET_FILE` должен быть отдельным ignored-файлом,
доступным UID 10001 с режимом 0400; production ключ не копируется в тестовый контур.

#### D11 S03 new-send capacity gate

`compose.state-store.yaml` now requires the exact instance/profile, pinned signed
policy and snapshot directory, and separate policy-authority/observer public-key
secrets. In `state.use_effect`, only a prepared `publish_send` step (`max_send` or
`telegram_send`) evaluates `new_send`; the check occurs after binding/fence/permit
validation but before the atomic consumed transition. The immutable C03 consume
event stores the exact bounded admission receipt in its request and hash before
the external callback can run. A hard block leaves the prepared allowance
unconsumed and returns a bounded `STORAGE_ADMISSION_*` 429 through S23/S22. Only
transient sample/capacity/service causes use `policy/wait`; malformed configuration,
signature, scope, coverage/accounting and unknown causes use `dependency/operator`.
Both paths are known pre-effect rejections without native callback or retry. Replayed,
consumed, unknown and reconciliation paths do not re-evaluate the gate. This is
local source/test evidence only; no production storage policy is approved and the
Docker/PostgreSQL/VM113 acceptance remains open.

Активный контракт `recipes-v1` 1.3.0 допускает необязательный строгий `effect_plan`
в `TaskEnvelope`; план включается в parent hash. Точная версия 1.2.0 сохранена
неизменной в `contracts/recipes-v1.2.0/`. Service валидирует сохранённый envelope
по активной схеме перед выдачей permit. Test-only HTTP fixture строит synthetic
snapshot в disposable DB; PostgreSQL acceptance для v4 ещё не выполнена. Остаются
S02/S04 producer/relay wiring и VM113 schema v4 rollout. Рабочие службы и
внешние адресаты не менялись.

## Повторная read-only инвентаризация VM113

26 ноября 2026, Europe/Moscow: через Proxmox/QGA повторно сверены `qm list`,
`docker ps -a`, `docker image ls` и свободное место. VM112 `stopped`, VM113
`running` с 12 GiB RAM; контейнеров сейчас в состоянии `Up` нет. Среди локальных
образов есть проверенные E1, S08, E3 profile API, E2 recovery/model images и
PostgreSQL 16.15, но отдельных S03/S04/S06 Recept service images нет. Docker
data root имеет 98 GiB свободно; системный root раздел VM — 5.3 GiB свободно.
Поэтому следующий integration acceptance требует сначала собрать/подключить
реальные C03/C04/S06 service entrypoints на разрешённой базе 0.15.28; запускать
его на mocks нельзя. Эта инвентаризация read-only и не меняла контейнеры,
системные службы, сети, VM или данные.

## S06 HTTP acceptance attempt

Предварительный image `max-postiz-artifact-store-e5:0.15.28-df02dd0` собран
на VM113 с exact base ID выше. Health/readiness внутри контейнера проходили;
тестовая сеть была Docker `internal`, наружные порты не публиковались. S08
client контейнер подключался только к этому S06 и выполнил read-only readiness.

Первая write-цепочка C05 `begin` вернула S08 `REMOTE_WRITE_OUTCOME_UNKNOWN`.
Повтора begin, chunk, finalize или pin не делали. Сверка S06 `inspect-upload`
для exact deterministic operation показала `state=staging`, `next_offset=0`;
отдельное чтение SQLite только в `mode=ro&immutable=1` подтвердило `assets=0`.
Staging row, test volume, завершённые контейнеры и отчёты сохранены.
Причина контракта найдена в timestamp: backend выдавал `+00:00`, pinned schema
требует UTC `Z`. Код исправлен и контрактные локальные тесты проходят. Этот
предварительный image не является принятым S06; требуется rebuild исправленного
источника и новая сквозная проверка с новым изолированным volume/operation.
VM112 всё время оставалась `stopped`; внешних отправок не было.

## S06 post-fix acceptance

После исправления UTC timestamp образ был пересобран на том же exact E1 base
и из исходного архива SHA-256
`6a0c1f1ae59c534da9335a65faf37a783c50e8011d5980c1b337074e2047374e`:

- S06 image ID:
  `sha256:7e1268866a9f5f0916a618012a138438997515554eb2485813724f971bbec2de`
- Повторная сборка без сети сохранила этот image ID.
- Только на Docker `internal` network S08 `ReceptHTTPClient`/`C05RecipeRulesAdapter`
  загрузили rules bundle через S06 begin/chunk/finalize, закрепили подписанный
  pin, затем прочитали bytes назад и сверили SHA. Повтор вернул тот же asset и
  pin.

Результат:

```json
{"C05":"passed","S06_HTTP":"passed","asset_sha256":"e462c970409ecc3f36832eb03d6205f3e9eff1f132e4446b1d55b9b44cdb534a","bytes":2629,"pin":"verified","repeat":"same_asset_same_pin"}
```

Это подтверждает реальную Docker HTTP границу S08→S06/C05 на VM113 для synthetic
asset, выполненную на контракте 1.2.0 до аддитивного выпуска 1.3.0. Это не полный S08 job из C04 и не C03/S04/PostgreSQL
workflow. S06 test container остановлен после smoke; VM113 не имеет активных
тестовых контейнеров. Все пять ранее работающих host-служб остаются active,
VM112 — `stopped`; тестовые volumes и prior staging reconciliation сохранены.

### Source status 2026-11-26 — C03 operation surface

Исходный S03 service dispatcher теперь реализует все 18 из 18 операций C03:
claim lifecycle, outbox acknowledgement и полный effect lifecycle. Добавлены
signed bounded scan cursors, exact executor result receipt, pin verification,
late-evidence event и reconciliation gate. Локально: 29 focused tests и оба
контрактных package checker прошли. Это не подтверждает PostgreSQL v4 runtime:
Docker daemon в рабочей среде недоступен. Уточнение сетевой инвентаризации:
10.20.30.45 — VM112, поэтому SSH probe этого адреса не является проверкой VM113.
VM113 не имеет гостевого LAN IPv4; TCP к Proxmox 10.20.30.142/143 доступен по Wi-Fi,
но credential-backed read-only QGA запрос в этой сессии не выполнен: shell guard
отклонил передачу локального password-file. Последнее положительное VM113 evidence
в этой ветке — schema v3/12 из 18 операций. Не запускать образ v4 до отдельного
успешного migration/smoke прогона в изолированной БД.

## VM113, 27 ноября 2026 — Recept 1.3.1 и агент 0.15.28

Сборка использовала тот же образ агента `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971` и штатные Dockerfile. Внутри контейнера проверены обе версии пакета, импортированная и установленная. Образы получены с отключённой сетью сборки.

| Компонент | Проверенный image ID на VM113 |
| --- | --- |
| S08 normalizer | `sha256:82dfd87cb903c6eee9dbf263873385ef6c4f80444d5251b862342605eaabfec4` |
| S06 artifact store | `sha256:94542d792094d2f02bd96dc256b79b206d1f86671a86b8a6efa50e32297f7202` |
| S03 state store | `sha256:d1f89dde2cb88201f809711f75ed96a37e0e7dcdc5bee59527e3cd9f4652b7d6` |

1. Штатный normalizer smoke выполнил C07/C05 на синтетическом рецепте. Итог — четыре порции, ревизия 2, точный коэффициент пересчёта. Контрактный checker проверил 42 роли, 68 HTTP-операций, 282 схемы и 15 переходов. Семь файлов `test_recipe*.py` дали 63 успешных теста в контейнере без сети. Среди них пересчёт °F, неоднозначные cup, поля шагов и восстановление работника с тестовыми зависимостями.
2. Штатный S08→S06 HTTP smoke на внутренней сети с отдельным томом проверил подписанный pin и побайтовое чтение 2629 байт. SHA-256 — `e462c970409ecc3f36832eb03d6205f3e9eff1f132e4446b1d55b9b44cdb534a`. Повтор вернул тот же объект и pin.
3. В отдельной S05 PostgreSQL 16.15 штатная миграция S03 установила схему 4. Три скрипта `state_store_*http_smoke.py` проверили конкурентный CAS и однократный audit, точный повтор outbox ack, HTTP 409 при подмене хеша и 403 для чужой роли. При конкурирующих claims победил один клиент, истёкшая аренда сохранила запрет повторного использования, журнал содержал 10 событий. Право на внешний эффект смог потребить один клиент, повтор сохранил результат, token отсутствовал в audit. Исполнитель внешнего действия в этом тесте не вызывался.

Проверки использовали новые тестовые БД, внутренние сети, синтетические полномочия и отдельные контейнеры. После тестов S03, S05 и S06 остановлены. Для приёмки всей редакции остаётся прогон реального задания S04→S08→S03/S06, включая перевод, независимую проверку рецепта и прав на конкретные текст и медиа, а также проверку настроек плана и резерва RECIPE-04. Цифры этой проверки относятся к C07/C05 и указанной поверхности C03.

## Реальное задание нормализации на VM113, 27 ноября 2026

S04 хранит исходный C01 envelope, запросы claim, состояние задания, результат, барьер и журнал переходов в схеме PostgreSQL `s04`. Успешный путь реализует четыре C04-операции — `jobs.submit`, `jobs.claim`, `jobs.inspect`, `jobs.complete`. S02 передаёт событие из outbox, S04 независимо читает его у S03. S08 получает grant на конкретный рецепт и подписывает ссылки C05 для конкретного результата. После записи результата S04 проверяет барьер, отсутствие внешних эффектов и точную запись `advance-workflow`, которую S03 создал в одной транзакции с изменениями рецепта и workflow.

Для отдельного запуска S04 параметры и секреты задаёт `profiles/compose.job-api.yaml`. Роли `s04_job_api` требуется собственная схема на свежей S05. Один раз выполните `docker compose -f compose.job-api.yaml run --rm --no-deps job-api --migrate` из каталога `profiles`, затем `docker compose -f compose.job-api.yaml up -d job-api`. Для комплекта S08 используйте общую внутреннюю сеть и DNS-имена `state-store`, `job-api`, `artifact-store` на порту 8000. Образ S04 и ключ claim сохраняются при перезапуске. Secrets для входящих клиентов содержат хеши и роли, а отдельный токен представляет S04 перед S03.

Текущий Recipe Compose также требует `EDITORIAL_INSTANCE_ID`,
`EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256`, ключи ID и public-key secrets для
подписи policy/observer, а также отдельный каталог с `policy.json` и
`snapshot.json` в `S04_STORAGE_ADMISSION_INPUT_DIR`. В runtime каталоге файлы
монтируются read-only; хеш policy должен совпасть с утверждённой ревизией. Без
валидных подписанных v2 входов `required` fail-closed блокирует новые claims.
Синтетические fixtures для запуска S04 не использовать как runtime policy.

На VM113 из синтетического checkpoint реальное задание перешло в `succeeded`: рецепт и workflow получили ревизию 2, количество порций изменилось с двух до четырёх, ингредиенты — со 100/200 до 200/400. S04 `sha256:f2f9a17f8abb441eccef7019a2f675e09d224e39d83978281af1b64badee526c`, S08 `sha256:4d8f85b67f8c63eaf1e78938ac052d8fe1761a9722ff42ed797944060dad1ac2`. В отдельном одноразовом контейнере прошли 65 тестов C07/S08/S04. В том числе проверены отказ при подмене результата, подписи, адреса pin и идентификатора commit.

Проверка охватывает успешную операцию normalize. Для отклонённого C07 результата отсутствует событие продолжения, по которому S04 доказывает commit. Такой результат не получает `succeeded`. Общий набор C04, включая heartbeat, handoff, возврат истёкшей аренды и отдельную обработку unknown, остаётся в плане. Получение рецепта, перевод, права на конкретный текст и иллюстрацию и планирование редакции требуют отдельных приёмочных сценариев.

### Проверка нормализации через очередь и перезапуск на VM113

`bash run_vm113_normalizer_vertical.sh` требует явные verified image IDs в
`E5_S03_IMAGE_ID`, `E5_S04_IMAGE_ID`, `E5_S06_IMAGE_ID`, `E5_S08_IMAGE_ID` и
`EDITORIAL_POSTGRES_IMAGE`; подставлять ID из historical recipes-v1 1.3.1
receipt запрещено. Запускайте команду из каталога этого стенда на VM113.
Сценарий создаёт отдельный проект Compose, внутреннюю сеть, БД, ключи и
файлы учётных данных только для участвующих сервисов. Внешних портов нет.
После завершения временные контейнеры и сеть удаляются, том БД, файлы
хранилища и закрытые диагностические журналы остаются для разбора.

Точкой входа служит синтетический рецепт после сбора. Подготовитель стенда
сохраняет оригинал через HTTP S06, затем в пустой БД создаёт исходные ревизии
рецепта и workflow и одно входное событие outbox. Далее S02-клиент отправляет
событие в реальный S04 и подтверждает его в S03. Штатный S08 сам получает
задание, пересчитывает рецепт, сохраняет подписанные артефакты, фиксирует
изменения и продолжение в S03 и завершает задание через S04. Только подготовитель
и диагностическая проверка имеют тестовый DSN S03. Рабочий S08 видит свой токен
и открытый ключ.

На VM113 получены ревизии 2 рецепта и workflow, четыре порции, 200 г риса и
400 мл воды. После остановки worker, S03, S04 и PostgreSQL запускаются только
БД и API. Повторное чтение возвращает тот же успешный job и обе ревизии.
Для завершённой задачи найдено одно продолжение, связанное с сохранённой
командой. Отдельная запись с отозванным grant получила HTTP 409 `STALE_CLAIM`;
квитанция для неё не появилась. Права источников, перевод, медиаподбор и
завершение отклонённых заданий учитываются в других проверках E5.

### Настройки плана рецептурного экземпляра

Редактор меняет `profile_options.editorial_plan` через обычную запись профиля.
В примере `profiles/examples/recipes.json` указаны 24 рецепта в сутки, готовый
резерв 48, порог пополнения 24, максимум 72, начало подготовки праздника за
14 дней и окно публикации за 7. Поле `holidays.events` принимает события
`PrepCalendarEvent` с источником даты. Включённые читательские заказы имеют
общую для площадок плановую квоту `floor(daily_recipes / 10)`. Старый профиль
без настроек получает значения по умолчанию при расчёте и сохраняет свою
исходную ревизию в БД.

В контейнере профилей команда `python -m recipe_editorial_plan PROFILE.json COUNTS.json`
принимает счётчики `PrepReserveCounts` и выдаёт доступную ёмкость для подготовки.
Учитываются занятые, готовящиеся и неизвестные записи. Оператор получает оценку
по переданным счётчикам. Для рабочего планирования требуется получить их из
реестра, выбрать пригодные по срокам рецепты и атомарно занять слоты.

### Проверка прав на отдельные элементы исходника

`python -m recipe_source_rights PROFILE.json CANDIDATE.json CURRENT_TERMS.json TOKEN_FILE`
читает решение отдельно для перевода текста, исходного фото и исходного видео.
Входной кандидат соответствует `PrepCollectedCandidate`. Файл текущих условий
сопоставляет `text` и отдельные `media_id` с SHA-256 независимо полученных
условий. Каждый одобренный для профиля SHA доказательства привязывает источник,
точный оригинал, URL элемента, вид использования, условия, атрибуцию и правообладателя.
Байты доказательства формирует `evidence_statement`. Роль S19 через S06 читает
архивированные условия и доказательство; оба SHA перепроверяются по байтам.
Для фото/видео proof связывает также точный `observed_in_original` boolean.
C05 read-back сверяет точную длину, `total_bytes`, digest каждого chunk, offset
и EOF, а затем общий hash. Отсутствующий transport возвращает
`evidence_unavailable`; повреждённые metadata/base64 блокируют как
`evidence_mismatch`. Некорректный root `CURRENT_TERMS.json` отклоняется.
Для иных форматов доказательства нужна отдельная проверка редактором. Значение
`evidence_checked` относится к указанному использованию на этапе подготовки.
Для генерации иллюстраций, коммерческого использования, редакторской приёмки
блюда и публикации действуют отдельные проверки. Автоматическое обновление
условий источника и запуск этой проверки из очереди сбора остаются открыты.

### Сохранение готового рецепта и назначение обычного слота

`python -m recipe_planning_worker ROLE WORKER_ID REQUEST_ID TOKEN_FILE JOURNAL`
обрабатывает одну команду через C04, C03 и C05. Контейнеру нужен постоянный
том для файла журнала и токен только его роли. S19 (`reserve-worker`)
принимает `refill-reserve` для одного уже проверенного снимка. S20 (`planner`)
принимает `plan` для того же рецепта и календаря `recipe-calendar` своей БД.
Обе роли используют зафиксированный `REQUEST_ID` для повторного чтения после
обрыва связи. Удаление журнала или подмена ID нарушает эту связь.

S19 сохраняет новую запись резерва с точной ревизией рецепта и доказательствами
из C05. S20 одной командой переводит её из `ready` в `reserved` и сохраняет
отдельные слоты для площадок. C03 проверяет в транзакции grant, время, ревизию
календаря, заполнение дня, текущие паузы, неизвестные доставки и интервал.
Ревизия календаря — число различных принятых команд изменения слотов в этой
экземплярной БД. Обе операции создают только внутреннее продолжение
`advance-workflow`. Реальные адресаты и задания публикации в проверке отсутствуют.

Штатная одноразовая Compose-обвязка находится в
`profiles/compose.recipe-planning.yaml`. Она переиспользует образ recipe roles
0.15.28, выделяет отдельные тома S19/S20 и монтирует только секрет соответствующей
роли. Задайте уникальный `RECIPE_INSTANCE_ID`, локальный verified
`EDITORIAL_BASE`, worker IDs, стабильные request IDs и пути к secret-файлам в
приватном ignored env-file. Единственное допустимое имя сети —
`recipe-${RECIPE_INSTANCE_ID}-recept`. Установите `RECEPT_NETWORK` в это же
значение для state-store/job-api/artifact-store; Compose recipe roles вычисляет
его из instance ID.

До запуска Recept API вызовите
`python multifunctional-platform/deployment/e5/ensure_recipe_recept_network.py
"$RECIPE_INSTANCE_ID"`; helper создаёт только labeled internal bridge network и
отказывается переиспользовать сеть с неверным instance/driver/isolation label.
После запуска и health-check API запускайте планировщик только штатной host-side
обёрткой:

```sh
python multifunctional-platform/deployment/e5/run_recipe_planning_job.py \
  --instance-id "$RECIPE_INSTANCE_ID" \
  --env-file <private-env> recipe-reserve-worker
```

Для S20 укажите `recipe-planner`. Wrapper сначала проверяет разрешённую Compose
конфигурацию: точный instance network, role image `0.15.28`, build argument
`EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28`, отдельную роль/команду и отсутствие
опубликованных портов. До network preflight wrapper выполняет read-only
`docker image inspect` и сверяет фактический base image ID с закреплённым
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.
Он также закрепляет read-only rootfs, non-root user `10001:10001`, `cap_drop: ALL`,
`no-new-privileges`, init и `build.network=none` для обеих ролей.
Затем вызывает network guard с `--require-api-peers` для проверки сети, точных
уникальных API aliases, Compose service identity, instance labels и healthy status.
Только после успешного preflight он выполняет `docker compose run --build --rm
--no-deps` для одной выбранной службы. `--no-deps` не перезапускает API-сервисы;
worker не получает Docker socket. На Windows wrapper дополнительно fail-closed
проверяет ACL env/secret файлов: полный доступ допускается только владельцу,
SYSTEM и локальным администраторам. Прямой запуск Compose не является
поддерживаемым путём: он обходит обязательную проверку.

Для сверки после
неопределённого результата повторно используйте тот же request ID и том; не
создавайте новый ID и не очищайте журнал до reconciliation. Overlay не включает
расписание, не публикует порты и не подтверждает native Docker/VM113 acceptance.

Для воспроизведения на VM113 запустить `bash deployment/e5/run_vm113_planning_vertical.sh`
из каталога подпроекта. Сценарий собирает образы из закреплённой базы 0.15.28,
создаёт внутреннюю сеть и отдельный PostgreSQL, в двух новых БД запускает HTTP
провайдеры на loopback и проверяет сохранённые ledger после перезапуска PostgreSQL.
Сценарий завершает только свои контейнеры. При занятой подсети указать свободную
/28 в `E5_PLANNING_TEST_SUBNET`.

#### S19/S20 base-image and Windows credential follow-up — 29 November 2026

Compose passes the pinned `EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28` tag;
the launcher resolves it with read-only `docker image inspect` and compares the
result to `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`
before network preflight. On Windows, the launcher fails closed unless env and
secret file ACLs limit access to the owning user, SYSTEM and local Administrators;
it also checks each parent directory through the volume root, rejecting untrusted
owners and write/delete-capable ACEs for other principals. Exact 0.15.28 E5 suite:
62 passed, 1 skipped (POSIX permission-bit test on Windows); Ruff and `py_compile`
passed. ACL policy and PowerShell output parsing are covered with synthetic SID
payloads; no Docker daemon, VM113, VM112, working server, or external target was
used. Actual operator data-directory ACL has not been accepted and must pass this
launcher gate before use.

Это путь для одного обычного снимка, полученного от предыдущего этапа.
Автономный выбор источников, праздничные и заказные квоты, реклама, массовое
пополнение, завершение отклонённых заданий и независимая редакторская оценка
снимков остаются отдельными задачами. До решения причины `unknown` прежнее
задание сохраняется, освободившиеся на вид слоты не назначаются повторно.

### Просмотр резерва и слотов из Postiz

В сохранённом рецептурном профиле на странице `/profiles` кнопки «Показать
слоты» и «Показать резерв» читают принятые C03 ревизии. Слоты упорядочены по
времени назначения, резерв — по окончанию пригодности. Даты показаны в UTC.
Следующая страница продолжает тот же снимок журнала. Повторное нажатие первой
кнопки перечитывает актуальное состояние. Назначенный слот и неизвестная
доставка имеют разные состояния.

Для подключения к Compose экземпляра добавить
`deployment/e5/compose.recipe-schedule.yaml` после определений профильного API
и state-store. Обеим службам добавляется отдельная внутренняя сеть. В список
`S03_CREDENTIALS_FILE` этого экземпляра включить учётную запись с полями
`role=S01`, `subject=schedule-reader`, `access=recipe-schedule-read` и
`token_sha256`. В `RECIPE_SCHEDULE_TOKEN_SOURCE` передать путь к
игнорируемому файлу с соответствующим отдельным токеном этого экземпляра.
Этот токен допускает только `state.list` по видам `slot` и `reserve`.
Устаревший образ или отсутствующий токен видны как ошибка чтения.

`E5_SCHEDULE_BROWSER=1 bash deployment/e5/run_vm113_planning_vertical.sh`
дополнительно запускает Chromium с исходным компонентом и BFF, собранными для
проверки с TypeScript и React из закреплённого образа Postiz. Тестовый
loopback gateway предоставляет синтетическую сессию владельца. Запросы к
профильному API и C03 проходят по HTTP к новой PostgreSQL. Проверка сверяет
две площадочные записи и резерв после обновления страницы. Она не выполняет
полный запуск Postiz или вход через его middleware.
#### S19/S20 launch preflight hardening follow-up — 29 November 2026

The wrapper now verifies LF-normalized SHA-256 pins for the exact Compose overlay
and role Dockerfile before using the resolved Compose model. It also enforces the
repository build context and Dockerfile, `network: none`, exact command and absent
entrypoint, each instance-named journal mount, each role's own secret source, no
additional mounts, no published ports, and the non-root/read-only/capability policy.
It rejects privileged/network-mode/capability additions. The exact 0.15.28 E5 suite
passed **41 tests**; Ruff and `py_compile` passed. Tests use synthetic command
responses; Docker, API containers and VM113 were not started.

#### S19/S20 normalized Compose model — 29 November 2026

`deployment/e5/test_run_recipe_planning_job.py` validates the real normalized
S19/S20 model using only `docker compose version` and `docker compose config`.
Its pinned 0.15.28 E5 suite passed 63 tests with one Windows-only POSIX-mode
skip. The full `profiles` + E8 suite passed 1,373, with 41 explicit PostgreSQL/
service-fixture or Windows-symlink skips and one existing Starlette/httpx warning.
Compose CLI 5.5.1 produced redacted model SHA-256
`fe39519a80b2bc84487f0668e72444c3deb51efcae7c4dabb9eb15e2f09fb304` for a
synthetic instance. Receipt: ignored
`data/check-runs/e5-compose-model-20261129/receipt.json`. The runner decodes
Compose output as UTF-8 and confirms both synthetic secret paths resolve to files
inside the temporary root. No daemon, image build, container, PostgreSQL or VM
was used; native runtime acceptance remains open.

### Квитанция допуска S04

Квитанция хранения сохраняется в `s04.claim_request.admission_receipt`
вместе с claim. Штатный ответ S04 остаётся в закреплённой версии
контракта. Повтор того же запроса находит уже сохранённое решение.

#### S19/S20 на VM113, 5 декабря 2026

Изолированный сценарий с PostgreSQL и Chromium завершился кодом 0.
S04 сохранил синтетическую квитанцию допуска. S19 обработал резерв,
S20 подготовил два слота для одного рецепта. Два точных повтора
и перезапуск PostgreSQL сохранили ожидаемые записи. Chromium подтвердил
резерв и слоты после reload через loopback GET. В сценарии с неизвестным
исходом записей слотов не появилось, чужая роль получила empty.
Временная сеть удалена. SHA-256 журнала
3e617bb2e8ed9db67aa8160e0cc9e23d573558454f7e6567ad6c139adf3385db.
Этот сценарий проверяет браузерную сборку панели и HTTP-роли.
Приёмка полного нативного экземпляра Postiz остаётся открытой.
