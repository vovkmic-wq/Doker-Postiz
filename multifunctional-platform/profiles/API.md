# API профилей

Справка описывает только маршруты, которые `profiles/profiles_api.py` добавляет к
внутреннему Postiz API. Она не является общим каталогом HTTP API платформы;
другие внутренние сервисы перечислены в [индексе сервисных API](SERVICE_API_INDEX.md).
Код приложения и его адаптер закреплены за версией
агента **0.15.28**. API использует platform-v1 из
[`contracts/platform-v1/manifest.json`](../contracts/platform-v1/manifest.json).

Это внутренний owner API, не публичный интерфейс. Каждый запрос требует штатную
authentication dependency существующего Postiz API и оба заголовка контракта:

```http
X-Editorial-Contract-Version: 1
X-Editorial-Contract-Digest: sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61
```

Несовпадение версии или digest даёт `400 CONTRACT_VERSION_UNSUPPORTED`.
Экземплярный API ограничивает работу серверным `scope_instance_id`; чужой ID
скрывается ответом `404 INSTANCE_UNKNOWN`. Не помещайте секреты в профиль или URL.

## Маршруты

Пути относительны внутреннему Postiz API. Доступность извне зависит от overlay и
сетевой конфигурации deployment.

| Метод и путь | Назначение | Ответ при успехе |
| --- | --- | --- |
| `GET /internal/editorial/profile-instances` | Список экземпляров в разрешённой области | Массив `{instance_id, profile, revision, profile_state, polling_state, activation_revision, enabled_sources, in_flight_polls}` |
| `GET /internal/editorial/profile-instances/{instance_id}` | Текущая конфигурация и revision | `{instance_id, config, revision}` |
| `PUT /internal/editorial/profile-instances/{instance_id}` | Создание или обновление paused/manual ревизии через CAS | `{instance_id, revision, result}` |
| `GET /internal/editorial/profile-instances/{instance_id}/activation` | Текущее разрешение опроса и состояние паузы | `{instance_id, profile_revision, activation_revision, state, source_ids, plan_sha256, actor, command_id, pause_pending, pending_pause, in_flight_polls, active_poll_leases}` |
| `PUT /internal/editorial/profile-instances/{instance_id}/activation` | Смена polling-only разрешения через CAS | План `SourcePollActivationPlan/v1`, `activation_revision`, `result`; пауза может вернуть `pause_pending` |
| `GET /internal/editorial/profile-target-bindings` | Список закреплённых адресатов | Массив `{platform, target_id, instance_id, bound_at}` |
| `POST /internal/editorial/profile-target-bindings` | Закрепить MAX/Telegram target за экземпляром | `{platform, target_id, instance_id, result}` |
| `GET /internal/editorial/profile-instances/{instance_id}/recipe-schedule/{kind}` | Read-only страница резерва или слотов | `RecipeSchedule/v1` |
| `GET /internal/editorial/profile-instances/{instance_id}/finance-digest` | Read-only финансовая сводка, если настроена | `FinanceDigest/v1`, всегда `publishable: false` |

Для `recipe-schedule` и `finance-digest` требуется экземплярный API с заданным
`scope_instance_id`; без него эти маршруты возвращают `404`.

## Создание или изменение профиля

Тело `PUT .../profile-instances/{instance_id}`:

```json
{
  "command_id": "8f3523b7-74f6-4e33-9d61-e9ad59a0236d",
  "expected_revision": null,
  "config": { "...": "полная конфигурация по profile.schema.json" }
}
```

`command_id` — UUID команды для идемпотентности. Для создания `expected_revision`
должен быть `null`; для обновления передаётся текущий `sha256:<64 lowercase hex>`.
Конфигурация должна соответствовать [`profile.schema.json`](profile.schema.json)
и дополнительным инвариантам `registry.canonical_config`. Неизвестные поля тела
команды запрещены. `config.instance_id` обязан совпадать с ID в URL. Начальный
профиль — `paused`, с `approval.mode=manual`; смена типа существующего экземпляра
запрещена. Возможные `result`: `created`, `updated`, `unchanged`, `idempotent`.

## Привязка адресата

Тело `POST /internal/editorial/profile-target-bindings`:

```json
{
  "command_id": "8f3523b7-74f6-4e33-9d61-e9ad59a0236d",
  "platform": "max",
  "target_id": "synthetic-target",
  "instance_id": "news-demo"
}
```

Поддерживаются `platform=max` и `platform=telegram`. Адресат, принадлежащий
другому экземпляру, нельзя переназначить этим API. Успешный `result`: `bound`,
`already_owned` или `idempotent`. Привязка не включает профиль и не отправляет
сообщения.

## Разрешение опроса источников

Тело `PUT .../{instance_id}/activation`:

```json
{
  "schema": "SourcePollActivationCommand/v1",
  "command_id": "8f3523b7-74f6-4e33-9d61-e9ad59a0236d",
  "expected_profile_revision": "sha256:<64 lowercase hex>",
  "expected_activation_revision": 0,
  "state": "paused",
  "source_ids": []
}
```

Для `state="polling"` нужен непустой список уникальных `source_ids` (до 100).
Каждый ID должен присутствовать в точной ревизии профиля; права источника должны
иметь `status=verified`, непустые `evidence_hashes` и хотя бы одно разрешённое
текстовое использование: `summary`, `full_translation` или `full_repost`. Для
`paused` список должен быть пуст. План содержит ревизию профиля, выбранные
источники с hashes и capability `fetch_sources`.

**Polling activation разрешает только опрос выбранных источников.** Она не
включает профиль, не создаёт Docker-ресурсы, не готовит материалы, не назначает
адресата, не согласует и не публикует контент. В этой группе маршрутов нет маршрута публикации или отправки.

Источник Finance с `kind=xml` закрепляет права для официального XML Банка России.
Его данные принимает отдельный файловый импортёр. Общий polling возвращает
`ACTIVATION_SOURCE_REQUIRES_DEDICATED_IMPORTER` при попытке включить такой источник.

До сетевого запроса NEWS worker создаёт durable lease с точными `poll_id`,
источником и ревизиями. API-login и poll-worker-login — разные per-instance
роли и разные secret-файлы. API может менять activation и запрашивать pause,
но не может создавать/закрывать lease. Worker имеет только scoped SELECT и
исполнение двух lease-функций; он не может изменять профиль, activation,
запросы паузы или адресаты. `pause_pending=true` запрещает новые leases.
`pending_pause` хранит исходный `command_id`, actor и expected revisions, чтобы
после перезапуска клиента можно было повторить только ту же команду.
`active_poll_leases` содержит точные `poll_id`; неизвестные исходы и потеря
процесса не очищаются по TTL. После сверки закрытых lease повторяется тот же
pause command с тем же `command_id` и ожидаемыми ревизиями, чтобы зафиксировать
`paused`. Само состояние `pause_pending` не разрешает повторять fetch.

`news_poll_reconciliation.reconcile_poll_lease` — внутренний one-shot helper, не
HTTP endpoint. Он читает одну запись control lease и события NEWS по точным
`instance_id/source_id/poll_id`. При активном lease и единственном допустимом
NEWS outcome с совпавшим state hash и activation/profile revisions он вызывает существующую scoped функцию
закрытия lease на отдельном новом idle control-соединении, затем читает обратно
зафиксированные terminal state/outcome. Отсутствующий/неполный snapshot остаётся `hold_unknown`; terminal
mismatch или повреждённое событие — `conflict`; потерянный ответ закрытия —
`finish_unknown`. Helper не делает fetch, не освобождает lease по времени и не
выводит `aborted` из отсутствия NEWS event. Schema v8 сохраняет обе lease revisions
в новых событиях; исторические v7 rows с NULL остаются `hold_unknown`. `reconciled` означает, что terminal
row подтверждён read-back; поскольку scoped finisher идемпотентен, поле
`mutation_performed` остаётся `null` и не утверждает, что именно этот вызов
изменил строку. Повторный poll требует отдельного
разрешённого прохода после reconciliation.

## Специализированные чтения

`recipe-schedule/{kind}` принимает `kind=reserve` или `kind=slot` и необязательный
`cursor` длиной 16–512 символов из `[A-Za-z0-9_-]`. За страницу возвращается не
более 25 записей: `{schema, instance_id, kind, entries, next_cursor}`. Reserve
поля: `reserve_id`, `recipe_id`, `recipe_revision`, `ready_at`, `expires_at`,
`state`. Slot поля: `slot_id`, `logical_id`, `schedule_at`, `timezone`, `targets`,
`state`.

`finance-digest` возвращает `events`, `facts_state` (`no_batch`, `rights_review`
или `historical_review`), nullable `facts` с `body`, `evidence_sha256`,
`fact_count`, `conflict_count` и `publishable: false`. Факты отображаются только
при разрешённом `summary` и совпадающих evidence. Это read-only preview, не
финансовая публикация.

## Ошибки

Формат зависит от типа обработчика. `AgentError` из штатного API Postiz
возвращается как `{"code":"..."}`; в частности, отказ owner-аутентификации
имеет HTTP `403` и body `{"code":"EDITORIAL_ACCESS_DENIED"}`. Ошибки
валидации входа FastAPI/Pydantic возвращаются как HTTP `422` и
`{"code":"INPUT_INVALID"}` без отражения присланных значений. Ошибки
`HTTPException` маршрутов профиля и Registry преобразуются в
`{"detail":{"code":"..."}}`.

| HTTP | Типичные коды | Значение и формат |
| --- | --- | --- |
| `400` | `CONTRACT_VERSION_UNSUPPORTED` | Не совпала версия или digest контракта; `detail.code` |
| `403` | `EDITORIAL_ACCESS_DENIED` | Owner-аутентификация отклонила запрос; `code` |
| `404` | `INSTANCE_UNKNOWN` | Экземпляр отсутствует, скрыт областью или не подходит для специализированного чтения; `detail.code` |
| `409` | `REVISION_CONFLICT`, `COMMAND_ID_REUSED`, `TARGET_ALREADY_OWNED`, `PROFILE_IMMUTABLE`, `PROFILE_POLLING_ACTIVE`, `ACTIVATION_REVISION_CONFLICT`, `ACTIVATION_COMMAND_ID_REUSED`, `ACTIVATION_PROFILE_REVISION_CONFLICT`, `POLL_PAUSE_PENDING`, `PAUSE_ALREADY_PENDING` | CAS-конфликт, повторное использование ID с другим телом, занятый адресат, активная ревизия или несовпадающая pending-пауза; `detail.code` |
| `422` | `INPUT_INVALID`, `PROFILE_INVALID`, `INSTANCE_ID_MISMATCH`, `COMMAND_ID_INVALID`, `ACTOR_INVALID`, `PLATFORM_INVALID`, `TARGET_ID_INVALID`, `INSTANCE_ID_INVALID`, `ACTIVATION_COMMAND_ID_INVALID`, `ACTIVATION_REQUEST_INVALID`, `ACTIVATION_STATE_INVALID`, `ACTIVATION_SOURCES_INVALID`, `ACTIVATION_SOURCES_DUPLICATED`, `PAUSED_ACTIVATION_HAS_SOURCES`, `POLLING_ACTIVATION_EMPTY`, `ACTIVATION_SOURCE_UNKNOWN`, `ACTIVATION_SOURCE_RIGHTS_UNVERIFIED`, `ACTIVATION_SOURCE_TEXT_USE_NOT_ALLOWED`, `ACTIVATION_ACTOR_INVALID`, `RECIPE_SCHEDULE_CURSOR_INVALID` | Ошибка входной схемы (`code`) либо команда/профиль/ID/cursor (как правило, `detail.code`) |
| `500` | `ACTIVATION_COMMIT_UNKNOWN`, `ACTIVATION_EVENT_CORRUPT` | Результат фиксации неизвестен или журнал повреждён; `detail.code`, сначала требуется сверка |
| `503` | `FINANCE_DIGEST_UNAVAILABLE`, `RECIPE_SCHEDULE_UNAVAILABLE` | Опциональный источник данных не настроен или недоступен; `detail.code` |

Список типичный, а не исчерпывающий: Registry и профильные обработчики могут
возвращать дополнительные предметные ошибки. Ошибки активации опроса относятся
к конкретным полям состояния и источников; их полный набор и условия возврата
описаны в `profile_activation.py`. Для точного списка сверяйтесь с
`profiles_api.py`, `registry.py` и обработчиками API версии `0.15.28`.

При `409`, `500` или сетевом timeout сначала сверьте текущее состояние и
неизменяемую историю команд/событий. Идемпотентность применима только к точному
повтору той же команды с тем же ID; она не подтверждает неизвестный внешний эффект.

## Граница проверки

`profiles/test_profiles_api.py` и PostgreSQL checker покрывают синтетическую
authentication, заголовки контракта, CAS, историю ревизий, область экземпляра и
владение адресатами. Эти проверки не доказывают доставку. Browser read-back и
полная четырёхпрофильная приёмка должны подтверждаться отдельными receipts;
production cutover не заявлен.

На VM113 в изолированной сети дополнительно проверен контейнерный vertical
fixture `profile-api` на общем image
`sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`
(агент 0.15.28) с отдельными synthetic control и instance PostgreSQL. API
ответил `GET /health` и чтением профиля `news-template`; созданный профиль
остался `paused`, а попытка перевести его в `active` получила HTTP 422 без
изменения revision. Повторный read-only запрос подтвердил health 200, version
0.15.28 и одну сохранённую paused-запись. Redacted квитанция хранится только в
ignored `data/check-runs/e3-common-api-vertical-vm113-20261128-8647d1b.json`
(SHA-256 `4563f120c8141372c5da11ddee1df233a010426f985b6780b85cd5c5f2e2aeec`). Fixture archive SHA-256:
`42db02b1b26eec100e8c437b43c160993c4e0956407f2fe11820a4b57c6774ee`.

Это принимает один synthetic экземпляр profile API с отдельными БД control
plane и instance. Затем все четыре текущих синтетических API (`e3-news`,
`e3-recipes`, `e3-finance`, `e3-trend-media`) перешли на общий image; каждый
healthy, его собственный list/readback вернул HTTP 200, paused state, revision
и версию 0.15.28. Browser/RLS отчёт от 27 ноября относится к предыдущему
специализированному image 0.15.28. Повторный browser probe на общем image
завершился `TimeoutError` на loopback auth POST до создания профиля; read-only
reconciliation подтвердил, что новая запись не появилась. Полный
cross-instance RLS, browser readback на общем image, миграция/восстановление и
production readiness остаются отдельными проверками. `instance_plan.py --render-set` отдельно прошёл
`docker compose config --quiet` для control plane, пяти профильных шаблонов и
пяти role-provision overlays; сервисы этим шагом не запускались. Это проверка
конфигураций, а не запуск четырёх стеков.

Для следующей изолированной browser-проверки harness использует штатную страницу
`/auth/login` вместо прямого APIRequestContext POST. Guard пропускает только один
точный synthetic owner login; остальные мутации остаются запрещены. Изменённый
путь ещё не проверялся на общем image, поэтому timeout и E3 acceptance остаются
открытыми.
