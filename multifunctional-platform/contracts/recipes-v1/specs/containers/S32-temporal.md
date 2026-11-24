# S32 — Движок workflow Postiz

Дата: 2026-11-06, Europe/Moscow. Версия ТЗ: 1.2.
Статус: требования к будущей реализации; workflow этим документом не запускаются.
Сервис: `temporal`; профиль: `panel`; первый этап: 3; тип: `service`.
Контракт: I07. Зависимости: `temporal-postgresql`, `temporal-elasticsearch`.
Основания: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [контракты](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Обслуживать необходимые внутренние workflow Postiz через нативный Temporal API.
- Не заменять редакционный оркестратор, JobBus, согласование и владельца внешней доставки.
- Активности, способные отправлять сообщения, выключены по умолчанию вместе с соответствующими workers.
- Если их разрешат новой политикой, каждой активности назначается один владелец и durable operation ID.

## Переиспользование

- В исходном Compose используется `temporalio/auto-setup:1.28.1`, PostgreSQL, Elasticsearch и namespace `default`.
- Повторно использовать проверенную связку клиентов Postiz; новой редакции выделить отдельные данные/namespace.
- Dynamic config переносить по manifest; auto-setup не означает безопасную миграцию существующей истории.
- Открытый локальный порт исходной системы не наследуется новой редакцией автоматически.

## Контракт подключения

Для независимой разработки использовать запись S32 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- I07: gRPC workflow/activity/task APIs, history, namespace и ограниченный admin API.
- Входы включают namespace, workflow/run ID, task queue, request ID, signal/update и payload metadata.
- Выходы: run/event IDs, task tokens, история, результаты/ошибки и состояния workflow без потери исходных причин.
- Зафиксировать SDK/server compatibility, codecs, search attributes, retry policies и retention.
- HTTP/JSON не является обязательным транспортом Temporal; диагностика не подменяет историю успешным healthcheck.

## Состояние и доступ

- Durable history/task state принадлежит Temporal PostgreSQL, visibility — Elasticsearch; конфиг версионируется отдельно.
- Сохранять namespace/workflow/run/event IDs и связь с Postiz ID, operation ID, input hash и claim редакции.
- Native task token/lease не заменяет редакционный claim; unknown внешнего действия остаётся в мастер-истории.
- Admin/UI/test роли отделить от workers; секреты и payload evidence резервировать зашифрованно в ignored local.

## Сбои и идемпотентность

- Workflow replay не должен повторять внешний эффект; activities используют прежний ключ и проверяют владельца claim.
- Timeout/heartbeat loss активности Send означает необходимость сверки, а не разрешение Temporal retry отправки.
- Перезапуск сервера сохраняет running/waiting history; не выполнять silent reset, terminate или новый workflow взамен unknown.
- При несовместимых payload/version histories readiness блокирует worker, а не обрезает старую историю.

## Конфигурация и эксплуатация

- Закрепить digest, namespace, retention, task queues, payload limits и schema migration порядок.
- Сеть открывает gRPC только Postiz, утверждённым UI/admin/test; PostgreSQL/ES доступны серверу по отдельным ролям.
- Health использует native cluster health; readiness дополнительно проверяет namespace и совместимость persistence.
- Метрики: failed/stuck tasks, schedule-to-start, replay errors, history size, visibility lag и неизвестные активности.
- Пауза отправителя сохраняется при recovery; восстановление сервера не включает публикационные workers.

## Приёмка

- Настоящий клиент Postiz выполняет разрешённый workflow с timer, signal и activity на изолированном получателе.
- Рестарт при ожидании timer сохраняет workflow/run IDs и продолжает прежнюю историю без второй activity.
- Обрыв после внешнего эффекта оставляет unknown и блокирует retry Send до независимой сверки.
- Native history до/после restore имеет те же event IDs; visibility отдельно сопоставляется с историей.
- Старые версии payload и запрет админского reset проверяются настоящими SDK/CLI, без подмены mock-сервером.

## Замена A → B → A

1. На A остановить выдачу новых эффектов, сохранить persistence/visibility/config по общему watermark и IDs/hashes/claims.
2. B — реальная отдельно развёрнутая совместимая сборка Temporal; схема и SDK матрица проверяются до подключения.
3. Восстановить незавершённые workflow и повторить сценарии прежним Postiz без изменения соседей.
4. Вернуть A по проверенной совместимости схем либо restore плюс сверка новых событий; image rollback недостаточен.
5. Иной движок требует I07-адаптера и миграции history; независимая альтернатива остаётся открытой до реального испытания.

## Результат поставки

- Контейнерный manifest, I07 SDK/persistence matrix и перечень разрешённых task queues/activities.
- Процедуры pause, history export/restore и unknown reconciliation без reset/retry внешнего эффекта.
- Отчёт клиента и A/B/A с разделением обновления версии, замены реализации и живой функции.
