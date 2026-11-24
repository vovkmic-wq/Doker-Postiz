# S33 — База истории Temporal

Дата: 2026-11-06, Europe/Moscow. Версия ТЗ: 1.2.
Статус: требования к будущей реализации; миграция или запуск БД не выполняются.
Сервис: `temporal-postgresql`; профиль: `panel`; первый этап: 3; тип: `service`.
Контракты: I01, I07. Штатные зависимости отсутствуют; клиент-владелец схемы — `temporal`.
Основания: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [контракты](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Хранить durable workflow histories, namespaces, task state и необходимые служебные данные Temporal.
- Обеспечить ожидаемые сервером транзакции, locks и устойчивость commit при конкурентных tasks.
- Не использовать таблицы Temporal для редакционных команд, согласований или ручного исправления внешнего статуса.
- Elasticsearch visibility не является заменой полной workflow history этой БД.

## Переиспользование

- Текущий Compose содержит `postgres:16`, volume `temporal-postgres-data` и отдельную роль `temporal`.
- Сохранить отделение от Postiz PostgreSQL и от PostgreSQL предметного состояния редакции.
- Настройка Temporal `DB=postgres12` рассматривается как имя его драйвера, не как требование смены PG16 на PG12.
- Проверить реальные схемы и инструмент schema migration выбранного Temporal на изолированной копии.

## Контракт подключения

Для независимой разработки использовать запись S33 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- I01: PostgreSQL wire protocol, SQL, транзакции, SQLSTATE и backup/restore для собственного persistence клиента.
- I07: семантика хранения namespace/workflow/run/event IDs и durable task state, читаемая через Temporal API.
- Зафиксировать extensions, isolation, encoding, collation, schema versions и поведение failover/locks.
- Выход: durable commit либо явный rollback; диагностические SQL не заменяют клиентскую проверку истории.
- Обязательный экспорт содержит schema metadata и все необходимые базы; HTTP/JSON от БД не требуется.

## Состояние и доступ

- PGDATA/WAL, namespaces и последовательности размещать в отдельном volume и включать в согласованный backup.
- SQL доступ получают только Temporal и ограниченные schema/backup/test роли; workers не читают таблицы напрямую.
- Секреты, history payload и резервные копии с приватными данными — зашифрованно в ignored local.
- Manifest связывает native IDs с Postiz ID и редакционными hashes/claims/unknown без переписывания мастер-состояния.

## Сбои и идемпотентность

- Обрыв COMMIT разбирает persistence клиент Temporal; ручной insert/delete для восстановления tasks запрещён.
- Рестарт не очищает history и не делает failed/unknown активность повторяемой автоматически.
- Missing schema, повреждение или нехватка диска блокируют сервер; создание пустой истории не скрывает ошибку.
- Конкурирующие изменения проверяются настоящими транзакциями, а не последовательным fake-хранилищем.

## Конфигурация и эксплуатация

- Закрепить image/digest, PG major, schema version, pool limits, WAL/retention и ресурсы по измерению.
- Не публиковать SQL-порт наружу; отделить сеть persistence от внешнего доступа к панели.
- Native readiness: соединение и нужная схема/права; liveness не изменяет history.
- Метрики: locks/deadlocks, WAL/storage, connections, transaction latency и возраст проверенной копии.
- Backup согласовывается с Temporal и visibility; schema migration не запускается без backup и единственного владельца.

## Приёмка

- Настоящий Temporal клиент создаёт workflow, timer/signal и завершённую activity, затем читает полную history.
- Рестарт БД при pending timer сохраняет namespace/workflow/run/event IDs и позволяет продолжить workflow.
- Обрыв около commit проверяется сервером Temporal без потери событий или двойного внешнего эффекта.
- Restore в пустую среду без интернета/Send сохраняет историю и pending/unknown; поиск сверяется отдельно.
- Проверить несовместимую схему и конкуренцию: readiness блокируется явно, schema/history не пересоздаются.

## Замена A → B → A

1. На A зафиксировать PG/schema/LSN и общий watermark histories, visibility, Postiz mappings и редакционных claims.
2. B — реальный совместимый PostgreSQL backend иной закреплённой сборки, восстановленный из проверенной копии.
3. Настоящий неизменённый Temporal продолжает прежние histories; сверяются event IDs, hashes и неизвестные активности.
4. Вернуть A через проверенный обратный перенос; старый binary не запускается на несовместимом PGDATA.
5. Для иной СУБД нужен persistence adapter и миграция; смена образа не доказывает такую замену.

## Результат поставки

- I01/I07 compatibility matrix, manifest схем/volumes, минимальные роли и контейнерные проверки.
- Backup/restore и schema rollback инструкции с сохранением history и точек согласованности.
- Отчёт реального Temporal клиента и A/B/A; незакрытый другой persistence backend отмечается отдельно.
