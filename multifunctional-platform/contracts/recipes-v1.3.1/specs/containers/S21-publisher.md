# S21 — publisher: единственный владелец доставки

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; новый издатель не запущен.
Профиль: `publishing`. Первый этап: 8. Контракты: C01, C03, C04, C11.
Зависимости: `state-store`, `job-api`, `postiz`; площадочные адаптеры вызываются по C11 через выбранный маршрут.
Обязательны [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md) и [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Владеть решением о единственной внешней отправке точной версии, адресата и даты по допущенному snapshot.
- Postiz, Temporal, max-bridge и telegram-adapter являются исполнителями этого решения, не вторыми scheduler или владельцами повторов.
- Планировать recipe cadence отдельно от рекламы; 24 разных рецепта/сутки и recipe gap >=3600 секунд на каждом адресате.
- Любая внешняя отправка использует одну активную mutation lease на адресат независимо от типа: рецепт, реклама или ответ.
- Фактическое подтверждение выполняется отдельным verifier; принятие запроса и PUBLISHED не означают verified.

## Переиспользование

- Основа: [postiz.py](../../../src/max_postiz_agent/postiz.py), [max_bridge.py](../../../src/max_postiz_agent/max_bridge.py), [server_cycle.py](../../../src/max_postiz_agent/server_cycle.py), [hub_models.py](../../../src/max_postiz_agent/hub_models.py).
- Сохранить exact-version approvals, dispatch attempts, CAS/mutation guards, claims и unknown stop; выделить ownership за C11.
- Старый транспорт MAX допускает перенос поведения; Telegram, кулинарные политики и единый владелец требуют новой отдельной приёмки.
- Существующие тесты bridge/reserve atomic служат регрессиями исходного поведения, не доказательством новой живой доставки.

## Контракт подключения

Для независимой разработки использовать запись S21 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Типы задач C04 для этой роли — project-delivery, publish, reconcile-delivery.

## Вход и выход

- C01/C11 deliver input: operation/idempotency key, dispatch/slot IDs, destination, publication type, planned timestamp и immutable snapshot/hash.
- Snapshot включает текст, native formatting, media IDs/SHA, credit/rights, quality/policy versions, exact approval и допуск кампании/ответа при их типе.
- C03/C04 обеспечивают claim, ожидаемую revision, mutation lease, переход состояния и outbox до внешнего вызова.
- Результат: `draft/queued/sending/published_unverified/verified/failed_known/unknown/cancelled`, remote ID, receipt и evidence refs.
- Reconcile — отдельная read-only операция C11: receipt, target и snapshot → доказанная сверка либо unknown без Send.
- Ошибки: `APPROVAL_STALE`, `DESTINATION_PAUSED`, `MUTATION_BUSY`, `RECIPE_GAP_TOO_SHORT`, `EXTERNAL_UNKNOWN`, `CLAIM_LOST`, `AD_DISABLED`.

## Состояние и доступ

- Предметные dispatch/approval/actual delivery и lease принадлежат state-store, claim — job-api; прямой SQL и внутренняя БД Postiz исключены.
- У publisher нет cookie человека/editor; решение кулинарной автоматической политики фиксируется своей ролью и exact evidence.
- Площадочные credentials доступны только уполномоченному transport; publisher имеет ограниченный C11 доступ, не общий shell.
- Пауза и права проверяются по актуальному состоянию; уже подтверждённая площадочная копия никогда не отправляется заново из-за второй.

## Сбои и идемпотентность

- До внешнего эффекта durable claim и snapshot hash фиксируются атомарно; тот же ключ возвращает прежний dispatch, иной hash — конфликт.
- После начала Send таймаут, обрыв, restart и истечение lease означают unknown до сверки, а не failed-safe-to-retry.
- Unknown любой отправки запрещает заменяющую/повторную мутацию на адресате; перенос слота и новая попытка не обходят блокировку.
- Потерявший claim владелец не отправляет и не записывает результат; transport проверяет fencing/lease перед своим эффектом.
- Actual recipe gap проверяется до Postiz mutation и непосредственно перед Send; реклама не меняет счётчик recipe actuals.
- Outbox повторяется с прежним ключом; инфраструктурный retry Postiz/Temporal не может создать второй внешний Send.

## Конфигурация и эксплуатация

- Настроить единственную активную ownership policy, destinations/routes, contract versions, timeouts и pause defaults; новые адресаты выключены.
- Реклама disabled до определения квоты между площадками и остальных допусков; максимум четыре дополнительно не превращается в готовую политику.
- Readiness проверяет C03/C04/C11, доступность exact snapshot и reconciler; liveness не снимает publication блокировки.
- Метрики: lag по типу/адресату, mutation busy, published_unverified, unknown, stale approvals и actual gaps; private evidence только ignored local.
- Graceful shutdown прекращает новый приём и сохраняет sending; возвращать max_test научной редакции на работу этот сервис не вправе.

## Приёмка

- Проверить exact-version rejection при смене текста, даты, фото, credit или адресата; native bold и фото первым входят в проверку.
- Два publisher и двойной Postiz callback дают один Send; просроченный lease и старый fencing token не проходят.
- Обрыв после реального тестового эффекта оставляет unknown и блокирует новую recipe/advertisement/reply мутацию до reconcile.
- Сутки моделируют 24 рецепта, >=3600 по каждой площадке, раздельную паузу и отсутствие catch-up; реклама не сокращает 24.
- Доставка Telegram и MAX подтверждается отдельно, PUBLISHED без readback остаётся unverified; живой пилот требует отдельного разрешения.

## Замена A → B → A

- A — текущая dispatch-логика за C11; B — самостоятельный владелец доставки через те же API и transports, без смены соседей.
- Перед переключением остановить выдачу новых claims, сохранить approvals/leases/attempts/remote IDs и изолировать sending/unknown.
- Перенести ownership fencing и журнал, подтвердить единственного владельца; B не «подбирает» unknown как свободную задачу.
- На настоящем тестовом приёмнике доказать один эффект, unknown stop и откат; живой MAX/Telegram тест отделяется от стенда.
- Вернуть A с учётом B dispatches и миграций; повторная отправка для восстановления не допускается. Конкретный B ещё не принят.
- Restart publisher или Postiz не считается доказательством альтернативной реализации.

## Результат поставки

- Контейнерный владелец C11, ownership/fencing протокол, exact snapshot проверки, reconciliation runbook и приёмочный стенд.
- Матрица A/B с защищённой историей и отчёт по каждой площадке; секреты и raw runtime traces только ignored local.
- Документ не запускает отправки, не активирует рекламу и не объявляет существующий сервер перенесённым.
