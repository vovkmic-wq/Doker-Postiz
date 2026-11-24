# S22 — max-bridge: мост Postiz к MAX

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; мост новой редакции не активирован.
Профиль: `publishing`. Первый этап: 8. Контракты: C01, C11.
Зависимости: `state-store`, `max-browser`.
Обязательны [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md) и [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Адаптировать контролируемую доставку Postiz к browser transport MAX с сохранением exact snapshot и истории операции.
- Publisher остаётся единственным владельцем отправки; bridge не выбирает новые рецепты, даты или повторы и не содержит второго scheduler.
- Идентифицировать заявку Postiz по внутреннему dispatch, operation key, destination и snapshot hash, а не только по remote post ID.
- Не превращать pending, access confirmation, owner_attested или статус PUBLISHED в verified delivery.
- Reconcile возвращает доказательства отдельной сверки; bridge не запускает Send для выяснения результата.

## Переиспользование

- Основа: [max_bridge.py](../../../src/max_postiz_agent/max_bridge.py), [postiz.py](../../../src/max_postiz_agent/postiz.py), [max-browser.provider.ts](../../../deployment/postiz-max/max-browser.provider.ts), [max-browser.guard.ts](../../../deployment/postiz-max/max-browser.guard.ts).
- Сохранить CAS, сверку exact текста/даты/адресата, mutation lease и журнал receipts, выделив их в C11.
- Исходные интеграции привязаны к текущей редакции; новые recipe snapshots и отдельные адресаты требуют реализации и тестов.
- Не наследовать cookies, активные очереди и политику отправки научного проекта при переносе исходников.

## Контракт подключения

Для независимой разработки использовать запись S22 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — max.dispatch.

## Вход и выход

- C01/C11 deliver: dispatch/operation IDs, input hash, target ID, Postiz reference, exact version/date и fencing/lease token.
- Snapshot содержит native title formatting, текст, фото/оригинальное видео assets/SHA, права/credit, policy/quality/approval refs и тип публикации.
- Bridge получает актуальный допуск через ограниченный state-store API, проверяет совместимость provider и вызывает max-browser один раз.
- Выход: состояние draft/queued/sending/published_unverified/verified/failed_known/unknown/cancelled, browser receipt, remote ID и evidence refs.
- C11 reconcile принимает известный dispatch/remote receipt и возвращает состояние чтения max-verifier, не новую публикацию.
- Ошибки: `BRIDGE_VERSION_CONFLICT`, `SNAPSHOT_MISMATCH`, `MUTATION_BUSY`, `LEASE_STALE`, `MAX_NOT_READY`, `DELIVERY_UNKNOWN`.

## Состояние и доступ

- Связи Postiz ↔ dispatch ↔ remote ID, версии и попытки принадлежат state-store; bridge не читает таблицы Postiz или editorial DB.
- Права входа ограничены provider/publisher ролью; произвольный URL/target и payload без exact approval запрещены.
- Browser session и cookies находятся только у max-browser в ignored local volume; bridge не публикует их в логах/ответах.
- Запросы сверки имеют read-only полномочия и отделяются от send-capability.

## Сбои и идемпотентность

- Повтор callback/provider request с прежним operation key возвращает прежний результат и исходный browser receipt.
- Иной hash под прежним ключом отклоняется; изменение Postiz draft не изменяет уже допущенный snapshot молча.
- Обрыв между browser Send и ответом означает unknown; новый callback и retry Postiz не дают новую отправку.
- Любой unknown удерживает блокировку адресата до сверки; истечение lease не доказывает отсутствие эффекта.
- Перед внешним эффектом проверить текущие fencing/claim, паузу и recipe interval; ad/reply мутация подчиняется общей destination lease.
- Stale worker не записывает результат; receipt сохраняется аудируемо с исходными данными для дальнейшей сверки.

## Конфигурация и эксплуатация

- Закрепить bridge/provider contract versions, image digest, endpoint browser/state-store и allowlist кулинарных destinations.
- Порты и сервисные имена задаются config; адреса старой редакции и host-specific paths не являются обязательной зависимостью.
- Readiness проверяет API versions и browser capabilities, отдельно отображая login/channel/editor readiness без объявления live delivery.
- Метрики: provider retries, CAS conflicts, lease errors, bridge-to-browser latency, unknown и unverified по адресатам.
- Реклама отключена до уточнения межплощадочной квоты; bridge не делает собственного допущения о четырёх рекламных постах.

## Приёмка

- Двойной provider callback и конкурентные bridge workers дают единственную browser operation с прежним ключом.
- Изменение даты, текста, title style, media SHA или target после approval блокирует bridge до Send.
- Проверить обрыв до вызова, после начала Send и после receipt; различать failed_known и unknown без повторов.
- Проверить запрет обычного callback в режиме reconcile, старого fencing и неизвестного destination.
- На стенде подтвердить перенос native formatting/credit; живой readback MAX проходит отдельный max-verifier.

## Замена A → B → A

- A — выделенный существующий bridge; B — независимый C11/provider adapter с тем же внешним протоколом.
- Экспортировать mapping, receipts, hashes, durable keys и unknown через state-store; browser и Postiz оставить неизменными.
- При различии внутреннего mapping формата миграция находится внутри bridge; Postiz не получает новое право retry.
- На B повторить CAS, дубли callback и обрыв после эффекта, затем вернуть A без потери связей и внешних ID.
- Конкретный B и совместимость пока не подтверждены; рестарт или новый образ прежнего bridge не закрывает заменяемость.

## Результат поставки

- Контейнерный bridge, provider compatibility manifest, C11 adapters и ограниченный state API для проверок.
- Сценарии A/B, диагностика unknown и описание mapping/restore; приватные receipts только ignored local.
- Эта спецификация не меняет работающий provider, не вызывает Postiz API и не отправляет сообщений.
