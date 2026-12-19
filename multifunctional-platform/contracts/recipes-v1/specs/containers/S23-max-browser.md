# S23 — max-browser: браузерный транспорт MAX

Дата: 2026-11-26, Europe/Moscow. Версия документа: 1.3.
Статус: contract-bound HTTP ingress и one-time effect adapter реализованы с synthetic callbacks; native browser session, S22 relay и Docker/VM runtime не подключены.
Профиль: `publishing`. Первый этап: 8. Контракты: C01, C03, C11, I04.
Зависимости: `state-store`, `artifact-store`.
Обязательны [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md) и [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Исполнить одну точную команду отправки в разрешённый MAX-адресат через управляемый браузер и вернуть receipt/evidence.
- Не назначать расписание, не выбирать материал, не давать approvals и не повторять unknown; владелец доставки — publisher.
- Первым элементом поста должно быть фото блюда; заголовок — настоящее жирное форматирование MAX, без буквальных Markdown-звёздочек.
- Оригинальное видео допустимо только при проверенных правах и отдельно подтверждённой возможности транспорта.
- Контроль непосредственно после Send дополняет receipt, но независимую финальную сверку выполняет max-verifier.

## Переиспользование

- Основа: [browser_publisher.py](../../../src/max_postiz_agent/browser_publisher.py), [browser_worker.py](../../../src/max_postiz_agent/browser_worker.py), [browser_runtime.py](../../../src/max_postiz_agent/browser_runtime.py), [browser_channels.py](../../../src/max_postiz_agent/browser_channels.py).
- Переиспользовать pre-click проверки, привязку канала, media upload и reload; контейнеризация и рецептурный формат предстоят.
- Существующие [test_browser_article_image.py](../../../tests/test_browser_article_image.py) и browser/preclick регрессии адаптируются, не подтверждают новый live путь.
- Текущие профили/сессии не копировать в исходный архив или новые адресаты без разрешённого подключения.

## Контракт подключения

Для независимой разработки использовать запись S23 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — max_browser.send.

## Текущая реализация source-level

`profiles/max_browser_service.py` реализует `/v1/max-browser/send` по закреплённому
recipes-v1 1.3.2: S22 credential hash authentication, контрактная валидация request и
receipt, ограничение тела, сверка dispatch/snapshot hash/target lease, C03
`inspect_effect → use_effect → callback → record_effect` и обязательный pre-click guard. Lease/permit expiry проверяются до C03 обращения и
повторно непосредственно перед native callback; если срок истекает после consume,
callback не запускается, а состояние остаётся unknown для reconcile.
Callback принимает точный request; любой неизвестный исход закрывает ответ как
reconcile, не повторяя native действие. Пока callback передаётся извне, он не связан
с `BrowserMax` из точного 0.15.28 source; ручной login, browser volume, image build,
S22 internal relay и UI/crash acceptance не выполнены.

Перед click guard повторно читает `state.inspect_binding` и `state.inspect_effect`:
binding обязана оставаться active с исходными resource/binding/job/epoch/operation/
input/fence, а effect — быть consumed для того же S23 executor. Любая ошибка чтения,
revocation, expiry или смена fence блокирует click. S23 получает только read-доступ
к `state.inspect_binding`; bind/revoke/renew остаются у S04.

## Вход и выход

- C01/C11 deliver: operation/dispatch IDs, destination, planned date, snapshot/hash, approval refs, claim/fencing и mutation lease.
- I04 задаёт browser command/status протокол, версии automation/browser, capability media/bold/video и привязку session к разрешённому account/channel.
- Snapshot содержит exact text, native formatting map, ordered media assets/SHA, rights/credit и publication type.
- Выход: remote ID/permalink при наличии, фактический receipt, pre-click/post-click/reload evidence IDs и точное состояние операции.
- До эффекта сверить текст, жирность заголовка, порядок фото, target и lease; после попытки сохранить наблюдения без подмены independent verdict.
- Ошибки: `LOGIN_REQUIRED`, `CHANNEL_MISMATCH`, `EDITOR_NOT_READY`, `NATIVE_BOLD_UNSUPPORTED`, `MEDIA_MISMATCH`, `LEASE_STALE`, `SEND_UNKNOWN`.

## Состояние и доступ

- Browser profile/cookies и native operation journal находятся в отдельных ignored local volumes; credentials не входят в image.
- Artifact-store владеет assets и screenshots/evidence; state-store — dispatch/lease; transport не использует внутренний SQL.
- Сеть разрешает только нужные MAX endpoints и внутренние APIs; remote debugging не публикуется в общую сеть.
- Никаких произвольных browser scripts, shell или URL из сообщения читателя/рецепта; команды ограничены типизированным I04.

## Сбои и идемпотентность

- Приём команды связывается с durable operation до работы UI; один key/hash не создаёт второй Send.
- Последнее доказанно безопасное состояние до нажатия отделено от sending; сбой после Send всегда требует сверки.
- Unknown, crash браузера и потеря соединения не разрешают повторить click; lease expiry и restart не освобождают адресат автоматически.
- При изменении target, текста, медиа или форматирования до Send остановиться с известной ошибкой, не «исправлять на месте» согласованный snapshot.
- Lease/claim повторно проверяется перед click; один активный mutator на адресат действует для recipe, ad и reply.
- Журнал и evidence сохраняются перед graceful shutdown; stale browser instance не может продолжать старую команду после fencing.

## Конфигурация и эксплуатация

- Закрепить browser/automation image digests, display/headless режим, sandbox, selectors version, шрифты и media limits; ресурсы измерить.
- Session account/target allowlist, таймауты отдельных UI стадий и bounded retries безопасных чтений задаются конфигурацией.
- Readiness показывает login, target, editor, native bold и media capability отдельно; успешный login не объявляется доставкой.
- Метрики: этапы UI, pre-click rejects, upload lag, sending/unknown, session expiry и browser crashes; private screenshots только ignored local.
- Рекламный режим остаётся disabled до уточнения квоты; recipe gap >=3600 на адресат подтверждается publisher и проверяется перед эффектом.

## Приёмка

- Проверить точное фото блюда первым, нативный bold до click и после reload, обычный основной текст и полный credit.
- Проверить ложный канал, разлогин, смену DOM, неподдержанное видео, hash mismatch и отозванную lease: Send не происходит.
- Обрыв сразу после click, crash и повтор команды оставляют один эффект и unknown до independent reconcile.
- Подтверждённая первая площадка не отправляется заново при ожидании Telegram; scientific profiles не изменяются.
- На тестовом UI принять I04; реальную доставку в выделенный канал и independent readback подтверждать отдельным разрешённым пилотом.

## Замена A → B → A

- A — контейнеризированная текущая browser automation; B — другой реальный automation adapter I04/C11 на том же MAX сценарии.
- До замены сохранить профиль, журнал, remote IDs и evidence; running/unknown изолировать, новую login session оформить явно.
- При несовместимости профиля выполнить документированный перенос/переподключение и сверку, не сбрасывая dispatch state.
- Соседние bridge/publisher/verifier остаются неизменны; на B проверить native formatting, media и один Send на тестовом приёмнике.
- Вернуть A с учётом B history и профиля; выбор B ещё открыт. Restart Chromium не является заменой транспортной реализации.

## Результат поставки

- Browser container, I04-адаптер, session/volume manifest, инструкции login/backup/restore и exact-version UI тесты.
- A/B evidence и отдельный отчёт живого MAX readback при разрешённом пилоте; секреты/профили только ignored local.
- Эта поставка документов не выполняет login, upload или Send и не выдаёт access check за успешную доставку.
