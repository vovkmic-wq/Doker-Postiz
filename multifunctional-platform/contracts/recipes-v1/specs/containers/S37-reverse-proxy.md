# S37 — Единая точка HTTP-доступа

Дата: 2026-11-06, Europe/Moscow. Версия ТЗ: 1.2.
Статус: требования к будущей реализации; адреса и сертификаты работающей системы не меняются.
Сервис: `reverse-proxy`; профиль: `edge`; первый этап: 3; тип: `service`.
Контракты: C14, I09. Зависимости: `editorial-api`, `postiz`.
Основания: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [контракты](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Предоставлять одну защищённую точку входа к Postiz и редакционному API новой редакции.
- Выполнять TLS termination, маршрутизацию, ограничения запросов и проверенную auth-интеграцию.
- Предметное право на команду и точное согласование проверяет editorial-api, а не заголовок proxy.
- Не открывать PostgreSQL, Redis, Elasticsearch, Temporal admin или browser transport общедоступным маршрутом.

## Переиспользование

- Исходный Compose публикует Postiz на loopback; внешнее TLS/auth требует отдельной реализации.
- Сохранить самостоятельные адреса новой редакции и внутренние DNS-имена сервисов.
- Переиспользовать проверенные URL панели и API только после исключения ссылок на научную редакцию.
- Выбрать закреплённую реализацию proxy и хранить declarative routes отдельно от секретов.

## Контракт подключения

Для независимой разработки использовать запись S37 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- I09: HTTPS/HTTP, routing, TLS, trusted forwarding headers, auth callbacks и при необходимости WebSocket/SSE.
- C14 проходит без изменения operation ID, input/snapshot hash, actor context и ожидаемой ревизии.
- Выход: ответ upstream либо явный auth/rate-limit/timeout отказ с trace ID и безопасной ошибкой.
- Зафиксировать максимальные body/media sizes, streaming, timeouts, redirect/cookie и CSRF semantics.
- Не добавлять generic SQL/Redis/gRPC REST gateway; infrastructure остаётся в собственных внутренних сетях.

## Состояние и доступ

- Routes, auth policy и certificates имеют версии; приватные ключи/сессии только в ignored local с ACL/шифрованием.
- Доступные operator endpoints отделены от читательской формы; UI/tools можно полностью выключить.
- Proxy удаляет входящие spoofed actor/forwarded headers и формирует только доверенный контекст.
- Session store, если нужен, включается в backup manifest; предметные IDs/hashes/claims/unknown не принадлежат proxy.

## Сбои и идемпотентность

- Нельзя автоматически retry mutating POST/Send при timeout upstream; ответ может быть потерян после commit.
- Повтор клиента с прежним ключом обрабатывает владелец C14; proxy не генерирует новый operation ID.
- Недоступный upstream возвращает явную деградацию, не другой сервис/окружение по fallback.
- Перезагрузка routes не снимает auth и не сбрасывает сессии бесконтрольно; malformed config отклоняется до применения.

## Конфигурация и эксплуатация

- Закрепить digest, domains/base paths, TLS policy, allowed origins и trusted upstream list.
- Readiness проверяет загруженную конфигурацию/сертификат; недоступность upstream отображается отдельно.
- Metrics: latency, auth failures, 4xx/5xx, body limits, certificate expiry и upstream health без payload.
- Rate limits не подменяют квоты рецептов/рекламы; маршрутизация не назначает или догоняет слоты.
- ACME/обновление certificate при выборе имеет отдельного владельца; выход в интернет минимально разрешён.

## Приёмка

- Настоящий браузер входит в Postiz, открывает календарь и выполняет C14 с корректным actor/trace.
- Прямой неавторизованный запрос, spoofed header и CSRF получают отказ, внутренние порты недоступны извне.
- Проверить медиа upload/streaming и ровно один upstream request при обрыве mutating ответа.
- При остановке editorial-api пользователь видит отказ; proxy не отправляет команду научной редакции.
- Перезапуск сохраняет route/session policy, а неизвестная команда сверяется по прежним IDs/hashes/claims.

## Замена A → B → A

1. На A сохранить routes/auth/certificate manifest, сессии и эталонные HTTP/browser трассы без секретов.
2. B — реальный другой proxy, например Nginx/Caddy после I09 matrix; конкретная совместимость требует проверки.
3. Подключить B по прежнему адресу; неизменённые Postiz/editorial-api проходят auth, upload и timeout сценарии.
4. Вернуть A с сохранением действительных сессий либо управляемой повторной авторизацией; claims/unknown не меняются.
5. Сверить отсутствие двойных requests, смены actor и потери operation/hash; смена только image tag недостаточна.

## Результат поставки

- Контейнерная конфигурация I09, карта routes/ролей и безопасный пример TLS/auth без ключей.
- Runbooks reload, certificate backup/restore и перехода A/B/A с клиентскими проверками.
- Отчёт browser/HTTP приёмки; публикационные полномочия из доступности edge не следуют.
