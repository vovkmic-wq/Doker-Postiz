# S05 editorial-postgres — База данных кулинарной редакции

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `core`. Первый этап: 2. Контракты: C03/C04 через владельцев; native I01.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Предоставлять устойчивые транзакции для разделённых областей предметного состояния и очереди новой редакции.
- Сохранять entities, revisions, audits, outbox, jobs, claims, hashes и неизвестные исходы после crash/restore.
- Не быть API рецептов: C03/C04 реализуют state-store/job-api, PostgreSQL предоставляет родной I01.
- Иметь отдельные данные от научной редакции, Postiz и Temporal; их volumes/users/databases не подключать.
- Durability, uniqueness, CAS и fencing проверяются поведением SQL/DDL владельцев; наличие запущенного контейнера их не доказывает.

## Переиспользование

- Основа: `src/max_postiz_agent/db.py`, `migrations/`, `deployment/linux/compose.yaml`, `scripts/local_postgres.py`.
- Подход к backup/restore: `scripts/verify_postgres_backup.py`, `deployment/linux/restore-databases.sh`, `src/max_postiz_agent/backup.py`.
- Старые volumes не используются; отдельные имена, SQL-роли и миграции новой редакции создаются с выключенной публикацией.
- Исходная конфигурация — материал для адаптации, а не подтверждение восстановления или совместимости новой схемы.

## Контракт подключения

Для независимой разработки использовать запись S05 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- I01: PostgreSQL wire protocol, аутентифицированные SQL sessions, BEGIN/COMMIT/ROLLBACK и закреплённые совместимые server/client versions; HTTP/JSON СУБД не навязывается.
- Клиенты — state-store, job-api, migrator, backup с разными правами; encoding UTF-8, UTC хранения, precision и collation фиксируются до миграций.
- Row locks, uniqueness и isolation policy должны поддерживать CAS, claims и atomic entity/audit/outbox; клиенты не получают общий cross-schema доступ.
- SQLSTATE различает uniqueness, serialization/deadlock, denied и unavailable; владельцы переводят их в C03/C04. Потеря ответа COMMIT требует сверки operation ID.
- Backup manifest содержит server/schema version, checkpoint, время, counts/hashes и роли. Ready DB не означает готовность прикладных миграций и не подтверждает внешнюю доставку.

## Состояние и доступ

- S05 владеет physical storage; владельцы предметных областей — S03/S04 с отдельными DML-ролями без чтения соседних таблиц.
- Отдельный named volume данных; размещение WAL и резервных копий выбирается явно, backup не хранится только в основном volume.
- Migrator имеет ограниченный DDL, backup — минимальные права резервирования; обычным workers SQL недоступен.
- Host port по умолчанию отсутствует; storage network допускает только штатные SQL/maintenance-роли.
- Пароли/certificates — mounted secrets; dumps и приватные volumes остаются игнорируемыми локальными данными с ограниченным доступом.

## Сбои и идемпотентность

- После аварии выполнить WAL recovery и проверки; очистка volume или удаление конфликтующих строк не являются восстановлением.
- Потерянный COMMIT сверяется по прежнему ключу; reconnect сам по себе не разрешает повторить модель/отправку.
- Serialization/deadlock retry допускается для ограниченной транзакции без уже совершённого внешнего эффекта.
- Crash/restore не сбрасывает unknown, leases, approvals и delivery receipts в pending; ограничения остаются активными.
- Disk full/read-only делает запись недоступной; запрещён failover на пустую БД с потерянной историей.

## Конфигурация и эксплуатация

- Закрепить major/minor image digest, locale, WAL/fsync/durability, connections и storage limits; `latest` запрещён.
- CPU/RAM/IOPS, shared buffers и connection budgets измерить на целевой VM с реальной историей и конкурентными claims; GPU не используется.
- Native health проверяет соединение; ready — доступ каждой штатной роли и отсутствие recovery/schema blocker, прикладные схемы проверяют владельцы.
- Метрики: storage/WAL, locks/deadlocks, connections, commit latency и возраст завершённого backup/restore evidence.
- Документировать штатный SIGTERM и timeout, отдельный crash-тест; запуск backup-процесса без завершения/проверки не считается backup.

## Приёмка

- Через настоящие S03/S04 проверить конкурентные uniqueness/CAS/fencing и atomic entity/audit/outbox.
- Роль job-api не читает Recipe/outbox, роль state-store — jobs; прикладной worker не входит в SQL.
- Прервать процесс возле COMMIT и восстановить: подтверждённые данные сохранены, unknown не получает новое право повтора.
- Проверить disk full, неверный пароль, schema mismatch и обрыв связи без пересоздания БД.
- Завершить backup, проверить integrity и restore в пустую изолированную БД; сверить counts/hashes/IDs/квоты/claims/историю.

## Замена A → B → A

- A: закреплённый официальный PostgreSQL image; B: реальный image того же major, собранный из другого поддерживаемого набора PostgreSQL-пакетов.
- Зафиксировать оба digest/capabilities, остановить запись, завершить backup и logical restore в отдельный volume B.
- Неизменные S03/S04 выполняют реальные транзакции на B; новые данные затем экспортируются и восстанавливаются в новый volume A.
- Тест доказывает совместимость конкретных сборок PostgreSQL, а не альтернативный движок или произвольную СУБД.
- Другой движок требует адаптера хранения, миграции и повторной проверки транзакций; restart/смена image без переноса и клиентов не доказательство.

## Результат поставки

- Закреплённый образ/Compose, SQL-роли/ACL, storage manifest, backup/restore runbook и реальные crash/restore/A/B отчёты.
- Сейчас — ТЗ; новая БД, завершённый backup/restore и альтернативная сборка не проверялись.

