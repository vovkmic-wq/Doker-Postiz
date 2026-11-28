# S34 — Индекс видимости Temporal

Дата: 2026-11-06, Europe/Moscow. Версия ТЗ: 1.2.
Статус: требования к будущей реализации; индекс не создаётся и не перестраивается.
Сервис: `temporal-elasticsearch`; профиль: `panel`; первый этап: 3; тип: `service`.
Контракт: I08. Штатные зависимости отсутствуют; потребитель — visibility adapter `temporal`.
Основания: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [контракты](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Обеспечить поиск workflow и visibility, необходимые выбранной конфигурации Temporal/Postiz.
- Индекс — производное представление; authoritative history остаётся в Temporal PostgreSQL.
- Отсутствие workflow в поиске не доказывает отсутствие выполнения или внешней отправки.
- Search backend не определяет редакционный approval и не снимает unknown либо claim.

## Переиспользование

- Исходный Compose: `elasticsearch:7.17.27`, single-node, persistent volume и native cluster health.
- Текущие отключённая xpack security и heap 256 MB не являются обоснованными defaults новой редакции.
- Повторно использовать совместимость ES v7 клиента Temporal, проверяя конкретные запросы и mappings.
- Отдельно спроектировать resources, storage, roles и безопасную доступность новой редакции.

## Контракт подключения

Для независимой разработки использовать запись S34 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- I08: нативные HTTP bulk/index/search и mappings/settings, используемые visibility adapter Temporal.
- Входы включают namespace, workflow/run ID, timestamps, execution status и типизированные search attributes.
- Выходы: index acknowledgements, hits/cursors, версии и ошибки с явной eventual consistency семантикой.
- Зафиксировать DSL subset, sort/pagination, refresh, attribute types и совместимые индексные версии.
- JSON здесь относится к native ES API; общей C01-оболочки для search protocol не требуется.

## Состояние и доступ

- Persistent indices, mappings и templates имеют отдельный volume и snapshot/экспортный manifest.
- Temporal получает минимальные права индексации/поиска; UI получает результаты через Temporal, без прямого admin ES.
- Credential и snapshots с payload/атрибутами — зашифрованно и с ACL только в ignored local.
- Сохранять workflow/run IDs и correlations к operation/hash/claim/unknown; перестройка не меняет эти связи.

## Сбои и идемпотентность

- Повтор индексации использует устойчивый document ID и version fence; старое событие не перетирает новый статус.
- Lag/timeout возвращаются как деградация visibility; нельзя автоматически объявлять истории отсутствующими.
- Reindex допускается из достоверного источника с документированной полнотой, не из обрезанного списка UI.
- Ошибка mapping или flood-stage не исправляется удалением индекса без проверенного плана восстановления.

## Конфигурация и эксплуатация

- Закрепить digest, JVM/resources, shards/replicas, refresh/retention и watermarks по измеренной нагрузке.
- HTTP-порт только во внутренней сети; внешний proxy не маршрутизирует ES напрямую.
- Readiness учитывает доступность нужного индекса и mappings, не только `yellow`/`green` кластера.
- Метрики: visibility lag, bulk failures, rejected requests, disk, heap и расхождение выборки с history.
- Retention согласовать с Temporal; удаление visibility не удаляет мастер-историю и не разрешает повтор задач.

## Приёмка

- Настоящий Temporal клиент создаёт workflow и ищет его по ID, статусу, времени и search attribute.
- Обновление статуса и пагинация возвращают полную выборку без потери/дублирования workflow.
- При остановке индекса history читается через Temporal, а UI явно показывает деградацию поиска.
- Snapshot/restore в пустую изолированную копию сохраняет mappings/IDs; результаты сверяются с histories.
- Проверить unknown activity: отсутствие/устаревание search hit не запускает повтор внешнего действия.

## Замена A → B → A

1. На A сохранить mapping/settings/snapshot и watermark Temporal histories плюс контрольную клиентскую выборку.
2. B — реальный ES-совместимый поисковый backend; candidate требует теста I08 и Temporal adapter, не обещания по названию.
3. Перенести/reindex данные без изменения Temporal клиента; сверить IDs, атрибуты, pagination и lag.
4. Вернуть A через snapshot/reindex с учётом событий B; claims/hashes/unknown редакции сохраняются.
5. Несовместимый DSL требует адаптера внутри visibility блока; простой другой image не доказывает заменяемость.

## Результат поставки

- I08 query/mapping matrix, manifest индекса и контейнерная конфигурация с минимальными правами.
- Snapshot/reindex/restore инструкции с проверкой полноты и согласованным watermark.
- Отчёт настоящего Temporal клиента A/B/A; отсутствие проверенной альтернативы остаётся явным ограничением.
