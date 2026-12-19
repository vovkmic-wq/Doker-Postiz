# S24 — telegram-adapter: адаптер доставки Telegram

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; Telegram маршрут новой редакции не подтверждён.
Профиль: `publishing`. Первый этап: 8. Контракты: C01, C11.
Зависимости: `state-store`, `artifact-store`.
Обязательны [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md) и [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Исполнить точную авторизованную доставку Telegram с immutable snapshot и возвратить площадочный receipt.
- Владельцем расписания и решения Send остаётся publisher; transport не создаёт своих hourly jobs или повторных публикаций.
- Пост открывает фото соответствующего блюда; заголовок использует native Telegram entities/поддержанное форматирование.
- Оригинальное видео принимается только с отдельными правами и подтверждёнными transport capabilities; fallback без обязательного фото запрещён.
- Ответы читателям и реклама проходят тот же контролируемый выход со своими типами и допусками.

## Переиспользование

- Основа общих правил: [postiz.py](../../../src/max_postiz_agent/postiz.py), [adapters.py](../../../src/max_postiz_agent/adapters.py), [hub_models.py](../../../src/max_postiz_agent/hub_models.py).
- Использовать общие delivery receipts, версии и проверки; готового независимого Telegram transport в этой спецификации не предполагается.
- Первоначально можно адаптировать проверенный Telegram provider Postiz; конкретный backend, доступ и медиа требуют отдельного исследования при реализации.
- Научный MAX transport и статус Postiz PUBLISHED не доказывают отправку или readback Telegram.

## Контракт подключения

Для независимой разработки использовать запись S24 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — telegram.send.

## Вход и выход

- C01/C11 deliver: operation/dispatch IDs, destination platform/chat/channel ID, snapshot hash, timestamp, approval и claim/fencing/lease.
- Payload: exact text, native entity map, ordered media IDs/SHA, caption policy, rights/credit, тип recipe/advertisement/reply.
- Artifact-store отдаёт проверенные bytes; adapter сверяет SHA и capabilities до внешнего вызова.
- Выход: raw receipt, message/remote IDs, фактическое наблюдаемое время, permalink при наличии и published_unverified/failed_known/unknown.
- Reconcile передаёт известные IDs независимому verifier; adapter не создаёт тестовый пост для проверки уже неизвестного исхода.
- Ошибки: `TELEGRAM_ACCESS_DENIED`, `TARGET_MISMATCH`, `MEDIA_UNSUPPORTED`, `FORMAT_UNSUPPORTED`, `RATE_LIMITED`, `LEASE_STALE`, `DELIVERY_UNKNOWN`.

## Состояние и доступ

- Токен/сессия Telegram передаются как ignored local secret; ограничить права конкретными каналами/чатами и допустимыми действиями.
- Dispatch/lease и attempt history принадлежат state-store; native mapping/receipt журнал явно сохраняется через API или собственный volume.
- Нет SQL-доступа, администраторских команд из payload и выбора произвольного target URL; destination берётся из авторизованного реестра.
- Учётная запись отправителя отделяется от независимого verifier по правам и execution path; нельзя подтверждать отправку собственным ответом API.

## Сбои и идемпотентность

- До API mutation durable key/hash/claim сохранён; повтор транспортной команды возвращает состояние прежней операции.
- Если площадка не предоставляет сквозную идемпотентность, локальный журнал не создаёт ложного exactly-once: потеря ответа означает unknown.
- Rate limit разрешает планирование только после доказанного отказа до эффекта; не любой 429/timeout автоматически считается safe retry.
- Unknown любой отправки блокирует дальнейшую мутацию на адресате; новая дата, новая операция или смена backend не обходят сверку.
- Проверить recipe actual gap >=3600 и fencing непосредственно перед эффектом; реклама имеет отдельный счётчик, но общую lease.
- Разбиение текста/альбома на несколько запросов проектируется заранее с ID частей и частичными receipt; частичный успех требует reconcile.

## Конфигурация и эксплуатация

- Закрепить adapter image/version, Telegram backend/API version, allowlist targets, media limits, entity/caption strategy и bounded timeouts.
- Подключение Postiz provider допускается только как исполнитель C11; внутренние автоматические retry не должны обходить publisher ownership.
- Readiness проверяет credentials/access/capabilities без тестовой публикации; каждую видео/альбомную функцию принимать отдельно.
- Метрики: request lag, rate limits, message part states, unknown, media rejects; raw receipts и приватные IDs только ignored local.
- Реклама disabled до определения межплощадочной квоты и согласований; отсутствие решения не трактуется как четыре на каждую площадку.

## Приёмка

- Проверить photo-first, native bold без звёздочек, кредит/ссылки, emoji entities и ограничения подписи на реальном выбранном backend.
- Проверить отказ доступа, неверный target, старый approval, media SHA mismatch и fencing; запрещённый Send не выполняется.
- Два одинаковых вызова и обрыв после эффекта дают одну известную попытку; unknown не возобновляется после рестарта.
- Проверить частично доставленный альбом/текст, отдельные actual gaps и запрет resend Telegram при уже verified результате.
- Стендовый receipt не объявлять независимым readback; живая доставка и возможности verifier принимаются отдельно.

## Замена A → B → A

- A — выбранный первоначальный backend; B — иной реальный Telegram adapter через C11, например другой provider со своим внутренним адаптером.
- До переключения перенести mapping message parts, receipts, keys, claims и unknown; credentials подключить явно без исходного архива.
- Не менять publisher, planner или verifier; B обязан сохранить native formatting, media semantics и fencing.
- На тестовом приёмнике проверить единичный эффект и частичный успех; отдельный живой пилот не подменяется fixture.
- Возврат A учитывает B remote IDs и внешние эффекты; миграция журнала входит в границу блока. Конкретные A/B ещё не приняты.
- Restart одного provider не доказывает независимую замену реализации.

## Результат поставки

- Telegram adapter C11, backend compatibility manifest, entity/media схемы, receipts journal и runbook unknown.
- Контрактные/стендовые A/B evidence и раздельная живая приёмка media/readback; секреты и приватные отчёты только ignored local.
- Документ не создаёт бота, не вызывает Telegram API и не публикует тестовых сообщений.
