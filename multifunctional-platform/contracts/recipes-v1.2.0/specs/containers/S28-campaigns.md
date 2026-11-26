# S28 — campaigns: рекламные кампании

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; рекламные публикации отключены до уточнений и приёмки.
Профиль: `advertising`. Первый этап: 10. Контракты: C01, C03, C04, C10, C13.
Зависимости: `state-store`, `job-api`.
Обязательны [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md) и [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Вести рекламодателя, кампанию, креативы, ссылки, сроки, точное согласование владельцем, обязательные поля размещения и отчётность.
- Реклама — отдельный publication type и отдельный счётчик: до четырёх сообщений в сутки по умолчанию дополнительно к 24 рецептам.
- Реклама не занимает recipe slot, не уменьшает 24 и не увеличивает квоту заказных `floor(0.10 × 24)=2`.
- Интервал >=3600 секунд относится к recipe deliveries; любое ad действие сохраняет единственную mutation lease адресата и unknown stop.
- Не продавать/размещать автоматически до определения семантики четырёх между MAX и Telegram и проверки применимых требований размещения.

## Переиспользование

- Основа сущностей: [db.py](../../../src/max_postiz_agent/db.py) с имеющимися Campaign/Budget; календарь — [calendar_schedule.py](../../../src/max_postiz_agent/calendar_schedule.py).
- Транспорт и exact revisions — [postiz.py](../../../src/max_postiz_agent/postiz.py), [hub_models.py](../../../src/max_postiz_agent/hub_models.py).
- Эти строительные блоки не являются готовым рекламным кабинетом; добавить advertiser/creative/version/approval/quota/reporting и C13.
- Научные policies и approvals не дают допуска рекламодателю, маркировке или новым адресатам кулинарной редакции.

## Контракт подключения

Для независимой разработки использовать запись S28 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Типы задач C04 для этой роли — evaluate-campaign.

Предоставляемые HTTP-операции — campaigns.inspect.

## Вход и выход

- C13 input: advertiser ID, campaign/creative revision, exact text/media hashes, links, start/end, destinations и evidence обязательных сведений.
- Owner approval привязан к точным креативу, адресату, дате, credit/правам и версии правил размещения.
- C10 proposal возвращает отдельные ad slots/reservations, выбранную quota policy/version и причины отказа без вытеснения рецептов.
- C03 записывает campaign/revision/approval/quota/outbox атомарно; C01/C04 задания используются через job-api без прямых таблиц.
- Output: campaign state, immutable creative snapshot, owner approval refs, plan refs, receipts по площадкам и placement report.
- Ошибки: `AD_QUOTA_UNDEFINED`, `ADVERTISING_DISABLED`, `OWNER_APPROVAL_MISSING`, `CREATIVE_CHANGED`, `PLACEMENT_REQUIREMENTS_INCOMPLETE`, `AD_QUOTA_EXCEEDED`.

## Состояние и доступ

- State-store владеет рекламными версиями, approval audit, counters, reservations и отчётами; Postiz служит панелью/исполнителем.
- Рекламодатель не получает роли владельца, редактора правил, SQL или произвольного transport вызова; поля доступа разделены по полномочиям.
- Creative rights/text/media evidence хранится как отдельная точная ревизия с asset refs; секреты, договорные и приватные данные только ignored local.
- Campaigns не имеет send credentials и не отправляет сам; разрешённая доставка идёт через единственный publisher/C11.

## Сбои и идемпотентность

- Один operation key/hash создаёт одну ревизию/резервацию; иной creative под прежним ключом получает конфликт.
- Правка текста, медиа, target, даты, links или обязательной маркировки сбрасывает допуск старого exact snapshot.
- Конкурентное занятие последнего рекламного места разрешается транзакцией state-store; локальный счётчик процесса недостаточен.
- Unknown рекламы удерживает соответствующий слот/квоту и блокирует новые внешние мутации адресата до независимой сверки.
- Отмена кампании не доказывает отсутствие старой доставки; receipts, approvals и unknown сохраняются, повтор не используется как диагностика.
- Отчёт доставки отличает queued/published_unverified/verified/unknown на каждой площадке; PUBLISHED не является итоговым readback.

## Конфигурация и эксплуатация

- Default `advertising_enabled=false`; quota limit default=4, но `quota_scope` между MAX/Telegram требует прямого решения и новой версии политики.
- До уточнения нельзя предполагать четыре на каждую площадку, четыре пары либо общий пул четырёх отдельных отправок.
- Проверка применимых требований для размещения в России — отдельный этап реализации с актуальными источниками; этот документ не даёт правового заключения.
- Health/readiness проверяют API и схемы, а operational readiness отдельно показывает незакрытые quota/approval/placement gates.
- Метрики: активные кампании, missing approval/marking, quota utilization, conflicts, unverified/unknown и delivery report lag.
- Раздельная пауза рекламы не должна останавливать независимое пополнение recipe reserve 48/24/72; общая destination safety блокировка действует на все типы.

## Приёмка

- Пока quota scope не определён, ни один ad dispatch не получает разрешение, даже с валидным owner approval и свободным временем.
- После отдельного решения модель суток сохраняет 24 разных рецепта и разрешённое число дополнительных рекламных сообщений.
- Проверить раздельные счётчики: реклама не уменьшает recipe plan, не меняет reader/day и не добавляет знаменатель заказа.
- Concurrent последний ad slot, повтор ключа, creative edit и stale approval не создают лишних или несогласованных доставок.
- Unknown ad блокирует новый recipe Send на том же адресате до сверки; recipe gap считается по actual recipe deliveries отдельно.
- Отчёт содержит точную версию и отдельные verified receipts MAX/Telegram; реальные рекламные функции принимаются живым пилотом отдельно.

## Замена A → B → A

- A — новая реализация на существующих Campaign/Budget основах; B — самостоятельный реальный C13 processor с адаптером плана C10.
- Сохранить advertiser/creative revisions, exact approvals, quotas, slots, receipts и history; PII/secrets переносить защищённым local способом.
- При иной схеме выполнить экспорт/импорт с неизменными внешними IDs и hashes; planner/publisher/Postiz остаются без правок.
- На B проверить disabled gate, counters, exact edit invalidation и unknown; вернуть A с учётом B reservations и внешних эффектов.
- Конкретный B и совместимость ещё не проверены; restart прежнего campaigns контейнера не подтверждает замену реализации.

## Результат поставки

- Контейнер C13, campaign/creative/approval schema, quota decision record, C10 adapter и раздельный placement report.
- Приёмка A/B и инструкции паузы/сверки; активация возможна только после закрытия quota и требований размещения.
- Документ не создаёт рекламных кампаний, не отправляет внешние сообщения и не включает рекламную функцию.
