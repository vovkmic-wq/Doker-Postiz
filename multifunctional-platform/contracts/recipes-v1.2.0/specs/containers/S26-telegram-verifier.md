# S26 — telegram-verifier: независимая сверка доставки Telegram

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; способ независимого чтения Telegram ещё требует выбора и проверки.
Профиль: `publishing`. Первый этап: 8. Контракты: C01, C11.
Зависимости: `state-store`, `artifact-store`.
Обязательны [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md) и [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Подтвердить фактическое сообщение Telegram независимым чтением, отдельно от receipt отправителя.
- Сопоставить destination, message IDs/части, полный текст, native entities жирного заголовка, фото первым, credit и media evidence.
- Не отправлять, не редактировать и не удалять сообщения, не генерировать контрольный пост и не решать о новом расписании.
- Postiz PUBLISHED, успешный ответ send API и наличие permalink сами по себе не дают verified.
- Отсутствие доступного независимого метода оставляет функцию unverified/blocked; capability нельзя выдумывать из существования Bot API.

## Переиспользование

- Основа общих состояний/receipt: [postiz.py](../../../src/max_postiz_agent/postiz.py), [hub_models.py](../../../src/max_postiz_agent/hub_models.py), [adapters.py](../../../src/max_postiz_agent/adapters.py).
- Эти файлы дают переносимые модели доставки, но не готовый независимый Telegram readback.
- Способ чтения, доступ конкретного канала и разрешённость подключения фиксируются до реализации выбранного adapter.
- MAX readback переносится только как принцип exact сравнения; его browser selectors и channel assumptions к Telegram не применимы.

## Контракт подключения

Для независимой разработки использовать запись S26 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — telegram_verifier.readback.

## Вход и выход

- C01/C11 reconcile input: dispatch/operation IDs, destination, snapshot hash, message IDs/album group/parts, sender receipt и временное окно.
- Ожидаемая площадочная версия включает text/entity map, media order/fingerprints, права/credit и исходные asset hashes.
- Выход: verified либо unknown/доказанный mismatch, observed IDs, independent observation timestamp, method/version и evidence refs.
- Для multipart публикации подтверждать все запланированные части и порядок; одна найденная фотография не подтверждает полный рецепт.
- Отчёт разделяет actual bytes SHA и доступный fingerprint площадочной производной; неподтверждённые поля не обозначаются как совпавшие.
- Ошибки: `READBACK_CAPABILITY_UNAVAILABLE`, `CHANNEL_ACCESS_DENIED`, `MESSAGE_PART_MISSING`, `ENTITY_MISMATCH`, `MEDIA_MISMATCH`, `RECONCILE_UNKNOWN`.

## Состояние и доступ

- Pending/unknown и решение reconciliation принадлежат state-store; verifier добавляет immutable report по ограниченному API.
- Artifact-store хранит исходные observations, screenshots/response snapshots, hashes и method manifests.
- Read credentials отделены по роли от send transport; интерфейс не имеет Send/Edit/Delete методов даже при широких native правах.
- Сессии/токены и приватные channel IDs только ignored local; нет SQL, произвольных команд и чтения неизвестных адресатов.

## Сбои и идемпотентность

- Ограниченные read-only повторы допустимы с собственными наблюдательными IDs; итоговые raw отчёты всех попыток сохраняются.
- Повтор прежнего key/hash возвращает прежний отчёт; изменение ожидаемого snapshot под тем же ключом отклоняется.
- Timeout, пропуск update, задержка видимости или недоступный permalink не доказывают отсутствие публикации.
- Partial album/readback сохраняет unknown для полного dispatch и блокировку новых мутаций адресата до разбирательства.
- Verifier не освобождает слот/квоту самовольно; решение state-store требует полного достаточного evidence и защищённой expected revision.

## Конфигурация и эксплуатация

- Закрепить backend/method version, область прав, список каналов, media/entity capabilities, search/read bounds и timeouts.
- Readiness должна подтверждать выбранный разрешённый способ чтения и нужные поля, без тестовой отправки.
- Если backend не может прочитать историю/получить entity/media evidence, capability disabled и ограничение видно в панели.
- Метрики: backlog/age unverified, missing parts, mismatch, outage и capability gaps; публичные логи не содержат private message data.
- Native bold проверяется по entities/наблюдаемому оформлению, а не поиском Markdown-звёздочек в source string.

## Приёмка

- На стенде проверить точный текст/entities и media order, multipart success, missing part, изменённый credit и другой target.
- Send receipt без independent observation остаётся published_unverified; потеря доступа не превращается в failed-safe-to-retry.
- Проверить spoofed receipt, stale snapshot, отсутствующий remote ID, неоднозначный поиск и закрытый permalink.
- Проверить запрет любых мутаций и сохранение unknown после restart/смены backend.
- Отдельный разрешённый живой пилот должен доказать реальный readback Telegram, включая фото и supported видео; до этого функция не подтверждена.

## Замена A → B → A

- A — выбранный реальный readback backend; B — иной реальный обработчик/провайдер через C11, с миграцией native metadata внутри блока.
- Сначала подтвердить законный доступ и capabilities каждого; A/B не закрывается двумя mock receipt readers.
- Экспортировать pending cases, snapshots, message-part mappings, methods и evidence; sender/publisher и их образы неизменны.
- На B повторить полный и partial readback; потерю возможностей отразить как незакрытую строку, не как успешную замену.
- Вернуть A с сохранением B observations и unknown. Конкретные backend и их живой доступ ещё не выбраны/проверены.
- Restart адаптера подтверждает пересоздание, а не замену реализации.

## Результат поставки

- Независимый read-only контейнер C11, capability manifest выбранного метода, part/entity сравнение и protected evidence schema.
- Сценарии A/B, инструкции доступа и отдельный живой отчёт по каждому поддержанному полю.
- Документ не вызывает Telegram API, не создаёт учётные записи и не объявляет readback доступным заранее.
