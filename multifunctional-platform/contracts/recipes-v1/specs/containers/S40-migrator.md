# S40 — Одноразовые миграции

Дата: 2026-11-06, Europe/Moscow. Версия ТЗ: 1.2.
Статус: требования к будущей реализации; миграции работающих данных не выполняются.
Сервис: `migrator`; профиль: `maintenance`; первый этап: 2; тип: `scheduled-or-oneshot`.
Контракты: C03, C04, I01, I11. Зависимость: `editorial-postgres`; исполнение только oneshot.
Основания: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [контракты](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Выполнять версионированные миграции собственной предметной схемы и сохраняемых заданий редакции.
- Обеспечить совместимость C03/C04 и доказанный перенос ID, ревизий, hashes, history, claims и unknown.
- Не обрабатывать рецепты, не вызывать модели, не пересогласовывать материалы и не выполнять внешнюю доставку.
- Схемы Postiz/Temporal изменяются их собственными версионированными механизмами в общем maintenance плане.

## Переиспользование

- Основа: существующие `migrations/`, `db.py`, модели и подход к versioned schema upgrades.
- Разделить миграции state-store и job-api без превращения их таблиц в API работников.
- Старые научные записи/рубрики не мигрируются в кулинарную политику по умолчанию.
- Прежние отказы и cancellations сохранять; миграция структуры не восстанавливает истёкшее задание.

## Контракт подключения

Для независимой разработки использовать запись S40 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- I11: plan/check/apply/verify invocation с run ID, source/target version, migration checksum и exact scope.
- I01: контролируемый native SQL/DDL, транзакции и advisory lock в своей БД через migration роль.
- C03/C04: pre/post schema capabilities и проверяемые invariants состояния/очереди; при проверке — реальные клиенты.
- Выход: exit code, migration journal, actual schema version, counts/hashes и условия rollback/reconciliation.
- Plan показывает destructive/backfill операции заранее; не выполнять внешние действия из migration payload.

## Состояние и доступ

- Journal хранит migration ID/checksum, actor, source/target, start/end, result и backup watermark.
- До apply нужна завершённая и восстановленная на копии резервная копия всех затрагиваемых связей.
- Migration роль доступна только oneshot, имеет scope нужных схем; публикационные токены не монтируются.
- SQL dumps, credentials и приватные отчёты — encrypted ignored local с ACL; audit не содержит секретов.

## Сбои и идемпотентность

- Повтор завершённого migration ID с прежним checksum возвращает applied; другой checksum — конфликт.
- Единственный schema lock предотвращает два apply; потерявший владение процесс не продолжает шаги.
- При обрыве COMMIT сверять journal/schema/postconditions до продолжения; нельзя слепо повторять DDL/backfill.
- Не транзакционный шаг имеет checkpoint и явную сверку; failure не отмечается applied и не запускает Send.

## Конфигурация и эксплуатация

- Профиль `maintenance`, фиксированные digest/migration files и команда oneshot с ненулевым exit при failure.
- Задать statement/lock timeout, batch limits, disk budget и допустимые schema versions до старта.
- Для несовместимой миграции остановить новых writers через штатный maintenance режим, сохранив неизвестные операции.
- Readiness заменена preflight: backup, schema, lock, права и совместимые клиентские versions.
- Метрики/отчёт: шаг, прогресс batch, locks, длительность, rows/hashes; после завершения контейнер не остаётся daemon.

## Приёмка

- На пустой изолированной БД последовательно применить цепочку; второй apply не меняет данные и IDs.
- На заполненной копии сохранить ready/assigned/rejected/cancelled/running/unknown/verified, outbox и quota states.
- Настоящие state-store/job-api после migration выполняют CAS, claim/fence и идемпотентные enqueue без потерь.
- Проверить конкурирующие migrators, неверный checksum/version, обрыв до/после commit и восстановление backup.
- Unknown не превращается в pending/verified; точные approvals и исходные отказы остаются привязаны к старым hashes.

## Замена A → B → A

1. A создаёт plan/journal и проверяет migration на копии; зафиксировать schema/data hashes и watermark.
2. B — другой реальный migration executor тех же версионированных шагов, понимающий прежний journal/checksums.
3. На отдельной одинаковой копии повторить apply/verify настоящими C03/C04 клиентами, не меняя соседей.
4. Вернуть A: прочесть journal B, выполнить следующий безопасный шаг либо проверенный down/restore по плану.
5. Необратимая миграция требует restore и сверки последующих операций; возврат image не является rollback данных.

## Результат поставки

- Oneshot image, versioned migration files, journal schema и команды plan/apply/verify с exit codes.
- Backup/maintenance/rollback runbooks и ограничения обратимости для каждой миграции.
- Отчёт заполненной копии и A/B/A с сохранением IDs/hashes/claims/unknown; production запуск отдельно не разрешён.
