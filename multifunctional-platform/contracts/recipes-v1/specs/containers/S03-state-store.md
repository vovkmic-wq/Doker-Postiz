# S03 state-store — Сервис предметного состояния

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `core`. Первый этап: 2. Контракты: C01, C02, C03.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Единственный прикладной владелец рецептов, revisions, provenance, policies, decisions, слотов, квот, аудита и outbox редакции.
- Предоставлять C03 с проверкой инвариантов при конкуренции API и workers; отдельное состояние доставки для каждой площадки.
- Не владеть очередью/claims job-api, bytes artifact-store, собственными схемами Postiz и Temporal.
- Не запускать inference, HTTP-сбор или Send внутри транзакции; произвольный SQL из команды запрещён.
- Зафиксировать допустимые переходы и права каждой роли, включая изменение exact approval и паузы.

## Переиспользование

- Основа: `src/max_postiz_agent/db.py`, `hub_models.py`, `server_state.py`, `server_models.py`, `migrations/`.
- Сохранить immutable revisions, аудит, hashes, дедупликацию и конкурентную защиту, выделив кулинарные сущности.
- Старые ORM-модели/миграции не считаются автоматически совместимыми с C02/C03; схема и API требуют адаптации.
- История научных articles и approvals не становится новым кулинарным разрешением; неизвестные данные не переписываются.

## Контракт подключения

Для независимой разработки использовать запись S03 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — state.ack_outbox, state.begin_effect, state.bind_claim, state.inspect_binding, state.inspect_command, state.inspect_effect, state.inspect_job_effects, state.inspect_outbox, state.list, state.read, state.read_audit, state.read_outbox, state.reconcile_effect, state.record_effect, state.renew_claim, state.revoke_claim, state.use_effect, state.write.

## Вход и выход

- C01 задаёт ID/trace/hash/версию; C02 — оригинал, рецепт, права и ссылки на immutable evidence.
- C03-команда: `command_id`, `entity_id`, `expected_revision`, тип, payload, роль и fencing/claim для защищённой операции.
- Предлагаемые операции: get_snapshot, compare_and_apply, read_audit, export/import_snapshot, read/ack_outbox; окончательные schemas — в каталоге.
- compare_and_apply атомарно сохраняет entity, audit, dedup result и outbox; ответ содержит revision/result/evidence/audit ID.
- bind_claim/revoke_claim/inspect_binding принимаются только от job-api: локальная grant projection связывает queue epoch, operation/input hash, worker, resource fence и not-after. Проверка binding и commit/begin_effect сериализуются в одной C03-транзакции; отдельный HTTP inspect перед записью не заменяет fencing.
- Ошибки: `INVALID_INPUT`, `INPUT_CONFLICT`, `HASH_MISMATCH`, `STALE_CLAIM`, `REVISION_CONFLICT`, `TRANSITION_FORBIDDEN`, `INVARIANT_VIOLATION`, `EXPORT_INCOMPLETE`. I01 только внутри SQL-адаптера, C03 не раскрывает таблицы.

## Состояние и доступ

- Выделенная область editorial-postgres и DML-роль S03; job-api имеет отдельную область/роль без общих ORM sessions и cross-schema joins.
- API/workers читают и меняют состояние через C03; backup/migrator имеют собственные ограниченные maintenance-роли.
- SQL secret и service credentials — mounted secrets; токенов площадок и browser sessions нет.
- Вход от разрешённых ролей, исходящий SQL только к editorial-postgres; публичный интернет не нужен.
- Bytes/raw/media принадлежат artifact-store; здесь хранятся только ID/version/SHA и предметные связи, не внутренние paths.
- Job-api остаётся владельцем queue/claim lifecycle; S03 владеет локальным authoritative grant для предметного эффекта. Новый active worker выдаётся только после C03-барьера, а завершённый revoke не оставляет старому worker окно для commit.

## Сбои и идемпотентность

- Уникальность command_id и результат проверяются одной транзакцией; прежний hash возвращает прежний commit.
- При неизвестном COMMIT выполняется чтение operation ID; новая команда с новым ключом не используется для восстановления.
- CAS/fencing отклоняют старого владельца; истечение lease не превращает неизвестную отправку в unsent.
- Outbox может доставляться повторно по прежнему ключу; ack не означает завершение целевого задания.
- Нет успешной записи в память при падении DB; неполный import не ready, restore сохраняет unknown, cancellations и историю отказов.

## Конфигурация и эксплуатация

- Закрепить digest, schema/C03 versions, isolation/locking policy, pool/statement/transaction limits и правила export checkpoint.
- `/health/live` — процесс; `/health/ready` — DB, schema, ACL и транзакционный no-op без бизнес-побочного эффекта.
- CPU/RAM, connections и CAS throughput измеряются на целевой VM с объёмом полной истории; GPU не используется.
- Постоянное состояние — volume БД; локальный слой S03 и кэш не являются источником истины или backup.
- Метрики: commit/rollback, deadlocks, revision/fencing conflicts, oldest outbox, export status; DDL выполняет migrator, не старт API.

## Приёмка

- Конкурентные изменения одной revision дают один допустимый переход; остальные получают конфликт без побочной записи.
- Параллельные старый commit и revoke/bind сериализуются на локальном resource fence: старый commit после барьера отклонён. Дубли bind, lost ACK и незавершённый handoff не создают два active grant; job-api не читает предметные таблицы.
- Потеря связи после COMMIT и повтор ключа возвращают прежний audit ID и одно логическое событие.
- Проверить rollback между entity/audit/outbox, запрет обхода unknown и approval изменённого snapshot.
- SQL-роль S03 не читает jobs; worker без SQL-доступа не обходит C03 и матрицу переходов.
- Restore в пустую БД сохраняет IDs, hashes, revisions, policies, approvals, квоты, leases и outbox; сверить manifest.

## Замена A → B → A

- A: SQLAlchemy-адаптер C03; B: независимый psycopg-адаптер со своей внутренней схемой и тем же C03.
- Экспортировать полный snapshot и восстановить B в отдельной области; сверить сущности/инварианты до переключения.
- Неизменные клиенты выполняют реальные CAS/outbox/unknown сценарии на B; перенос включает историю и новые записи.
- Обратно экспортировать B и импортировать A; возврат старого образа без новых данных не считается откатом.
- Это будущая проверка адаптера; другая СУБД требует отдельной миграции и подтверждения транзакций, не одной смены image.

## Результат поставки

- Образ, C03 schemas, DDL/migrations, ACL, export/import, матрица инвариантов и реальные отчёты restore/A/B.
- Текущая поставка — ТЗ; транзакционная изоляция, восстановление и альтернативный адаптер ещё не подтверждены.

## D11 storage admission для новой отправки

Для `state.use_effect` с `kind=publish_send` и шагом `max_send`/`telegram_send`
S03 сам проверяет подписанные scoped inputs `new_send` после permit/binding/fence
и до перехода allowance в `consumed`. Квитанция caller не является полномочием;
разрешённая bounded receipt сохраняется в immutable consume event до dispatch.
Отказ возвращает `ErrorBody` 429 с bounded `STORAGE_ADMISSION_*` code и оставляет
effect `prepared`. Временные sample/capacity/service причины — `policy/wait`;
configuration/signature/scope/coverage/unsafe metrics и неизвестные причины —
`dependency/operator`. S22/S23 сохраняют ответ и не вызывают transport. Replay
consumed/unknown/reconciliation не выполняет повторную admission. Production policy
пока не утверждена; это описание кода, не runtime acceptance.
