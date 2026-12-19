# S07 collector — Сборщик готовых рецептов

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `preparation`. Первый этап: 4. Контракты: C01, C02, C05, C06.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Собирать готовые полные англоязычные рецепты через разрешённые RSS/API/страницы по кухням и рубрикам новой редакции.
- Извлекать оригинал/структуру/provenance/media refs, проверяя разрешения на перевод, переработку и коммерческое использование каждого типа.
- Доступный URL/RSS/JSON-LD не равен разрешению; научные лицензии прежнего проекта не наследуются.
- Не генерировать рецепт вместо отсутствующего оригинала, не обходить блокировку и не принимать страницу как служебную команду.
- Сборщик выдаёт кандидата, не ready/approval; права текста, фото и видео учитываются раздельно.

## Переиспользование

- Основа: `src/max_postiz_agent/collectors.py`, `network.py`, `json_source.py`; `article_sources.py` — пример evidence прав, не кулинарный allowlist.
- Сохранить cursors/URL normalization/network limits; Recipe/JSON-LD и адаптеры разрешённых источников добавить отдельно.
- Научные парсеры/статьи не становятся готовыми рецептами; рабочий набор кулинарных источников требует отдельной проверки.
- Общая библиотека входит в образ; сосед не импортирует функции collector вместо вызова C06.

## Контракт подключения

Для независимой разработки использовать запись S07 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Типы задач C04 для этой роли — collect.

## Вход и выход

- C01 содержит version/job/operation/recipe/trace/hash/policy/payload и действующий claim; C06 — source_id, query/filters, cursor, policy/hash, limits, parser version.
- Выход C06 — полный оригинал, C02-кандидаты, canonical/source URL, автор, время получения, новый cursor и reasons skips.
- C02 сохраняет ингредиенты/количества, порции, время, equipment и все шаги; кухня/категория не выдумываются из отсутствующих данных.
- C05 сохраняет original/terms/permission evidence и SHA; rights manifest фиксирует license URL/scope/credit/exceptions для текста/фото/видео, ссылки не заменяются host paths.
- `accepted` не завершение; succeeded требует durable результата и cursor CAS. Ошибки `RIGHTS_UNVERIFIED`, `RATE_LIMITED`, `STALE_CLAIM`, `TERMS_CHANGED`, `RECIPE_INCOMPLETE`, `PARSER_PROTOCOL_ERROR`, `SOURCE_BLOCKED`, `SOURCE_REDIRECT_FORBIDDEN`. Native Ixx нет.

## Состояние и доступ

- Source registry/cursor/история — state-store; jobs — job-api; originals/terms — artifact-store.
- Внутренние API этих трёх ролей без SQL и прав менять approval/verified.
- Egress только по source allowlist с проверкой redirects, DNS/private addresses, MIME/bytes/timeouts.
- Source-scoped API keys — mounted secrets; credentials не попадают в URL evidence, логи или prompts.
- Нет доступа к transports/панели/Docker socket; cursor коммитится после сохранения кандидатов/evidence, не после одного HTTP 200.

## Сбои и идемпотентность

- Прежний job key/hash возвращает прежние candidates/cursor; другой source policy/query тем же ключом отклоняется.
- Доказанно читающий HTTP GET допускает ограниченный retry/backoff; это правило не относится к inference/Send.
- Обрыв после сохранения кандидата сверяется по operation/source key; повтор fetch не создаёт новый рецепт.
- Частично разобранная лента не продвигает cursor за необработанные записи; skips/partial state фиксируются явно.
- Потерянный claim блокирует commit; дедупликация source/content/recipe охватывает всю историю включая cancelled, rename не создаёт новый материал.

## Конфигурация и эксплуатация

- Закрепить image/parser digests, allowlist, rate/page/bytes limits, deadlines и проверки полноты.
- `/health/live` — процесс; `/health/ready` — совместимые API и доступный source registry без обходного чтения блокировок.
- CPU/RAM/concurrency/network budgets измерить на целевой VM; GPU/model access этому процессу не нужен.
- Временные загрузки — ограниченный tmpfs; canonical originals/terms/raw только в artifact-store.
- Метрики: candidates/skips/terms changes/rate limits/incomplete/cursor lag/dedup; остановка не продвигает незафиксированный cursor.

## Приёмка

- Полный рецепт сохраняет каждый ингредиент/шаг/порцию/equipment; teaser или только картинка не проходят.
- Terms change, copyright exception и отсутствие commercial/media permission блокируют соответствующее использование.
- Проверить malicious redirect/SSRF, большой ответ, битый JSON-LD, prompt injection и поддельную license страницы.
- Два workers по source/cursor не создают два рецепта/продвижения; старый claim не коммитит.
- Обрыв между C05 upload и cursor CAS сохраняет evidence без пропуска и без обхода cancelled-дубликата.

## Замена A → B → A

- A: HTTP/JSON-LD extractor на BeautifulSoup; B: независимо реализованный source-specific parser на lxml для тех же разрешённых материалов.
- Сохранить originals/cursor/rejected/dedup, выполнить C06 на реальных разрешённых страницах через B без изменения соседей.
- Сравнить полноту C02, provenance, права/отказы и cursor, а не только JSON shape.
- Вернуть A, сохранив parser version каждого результата; занятый источник не загружается как новый рецепт.
- B и два настоящих сборщика ещё предстоит реализовать; fixture защищает regression, но не доказывает live источник или смену.

## Результат поставки

- Образ, C06 schema, source adapters/rights registry, corpus полноты, ACL/egress и отчёты контрактной/реальной A/B-проверки.
- Сейчас — ТЗ; разрешённый рабочий набор кулинарных источников и live сбор не подтверждены.

