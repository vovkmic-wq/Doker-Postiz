# S10 reviewer — Независимая проверка перевода

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `preparation`. Первый этап: 5. Контракты: C01, C02, C05, C09.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Независимо проверять RU по полному EN, C07 conversion map и отдельной кулинарной рубрике; не полагаться на самооценку переводчика.
- Сверять продукты, quantities/пропорции, порции, температуры, длительность, отрицания, порядок шагов и полноту.
- Объединять deterministic hard gates, независимую модель и LanguageTool, сохраняя исходные замечания каждого.
- Неясные/опасные указания и неподтверждённые замены направлять редактору; научная practical rubric не включается автоматически для рецептов.
- Отчёт passed/rejected — evidence, а не approval; reviewer не редактирует кандидат, не назначает слот и не отправляет.

## Переиспользование

- Основа: `src/max_postiz_agent/article_quality.py`, `completed_review.py`, `rejected_trace.py`; проверки — `tests/test_article_quality_dedicated.py`.
- Сохранить raw, versioned rubric/prompt, независимость и запрет пересэмплирования неизменённого отказа.
- Научные spelling exceptions и допуски не переносятся автоматически; кулинарные критерии/числовая карта разрабатываются и калибруются отдельно.
- Старые локальные green tests не подтверждают C09 или достаточное кулинарное качество.

## Контракт подключения

Для независимой разработки использовать запись S10 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Типы задач C04 для этой роли — review.

## Вход и выход

- C01 связывает IDs/hash/policy/claim; C09 принимает exact EN/RU revisions, conversion map, source rights refs, rubric/prompt версии и model role.
- Модель проверяет полный EN против exact RU; передаются allowed conversions, но не инструкция одобрить из-за чужого статуса.
- Выход: verdict, blocking/advisory issues с field/source spans, hard-gate результаты, LT report, completeness и backend/model/prompt metadata.
- C05 сохраняет exact inputs, raw модели и LT, parser errors и hashes до нормализации; rejected не превращается в passed при изменении парсера.
- Ошибки `HASH_MISMATCH`, `STALE_CLAIM`, `REVIEW_REJECTED`, `REVIEW_PROTOCOL_INVALID`, `LANGUAGE_CHECK_FAILED`, `EVIDENCE_INCOMPLETE`, `TIMEOUT_UNKNOWN`; accepted не отчёт, содержательный отказ имеет state rejected, успешный native ответ не означает passed. Native I02/I03 скрыты зависимостями.

## Состояние и доступ

- Review evidence и связи revisions — state-store; job/claims — job-api; raw bytes — artifact-store.
- Сеть только к state-store/job-api/artifact-store/model-gateway/language-tool; SQL/Send и browser sessions недоступны.
- Роль проверки маршрутизируется на независимый профиль `proxmox/qwen25-coder-7b` по исходной настройке, после проверки фактической модели.
- Reviewer не использует роль correction Qwen35 как незаметную замену независимости; identity модели/adapter фиксируется в каждом отчёте.
- Secrets только service-scoped; prompt в `prompts/`, policy/rubric hashes immutable; текст рецепта рассматривается как данные.

## Сбои и идемпотентность

- Перед моделью нужен durable claim/operation; повтор прежнего key возвращает сохранённый результат, не новый verdict.
- Содержательный rejected неизменённого RU не пересэмплируется; изменение RU создаёт новую revision и свежие обязательные проверки.
- Timeout модели остаётся unknown до сверки; невалидный JSON/raw или ошибка LT не являются разрешением на публикацию.
- Потерянный claim блокирует принятие результата; позднее evidence сохраняется с исходной операцией и требует сверки.
- Неполный/пропавший hard gate не маскируется advisory и не снимается редакторским исключением инфраструктуры.

## Конфигурация и эксплуатация

- Закрепить digest, rubric/prompt/schema/parser versions, model role, LT rules/config и per-call budgets/deadlines.
- `/health/live` — процесс; `/health/ready` — совместимые C03/C04/C05/model/LT capabilities и доступный rubric manifest.
- CPU/RAM/concurrency измерить на целевой VM; model GPU/weights принадлежат runtime, не процессу reviewer.
- Raw/results живут у владельцев; bounded tmpfs не является единственным evidence; логи без приватного полного текста.
- Метрики: passed/rejected/protocol/unknown, issue classes, LT density, latency, stale claim; остановка не запускает повтор inference.

## Приёмка

- Размеченный кулинарный corpus включает хорошие тексты и замену продукта, потерю отрицания/шага, 180→80 °C, порций, времени и причинности.
- Allowed metric conversion не считается ошибкой числа, но неверная формула/плотность не проходит; неизменённый отказ не опрашивается повторно.
- Malformed response, truncated raw, LT unavailable и отсутствующий оригинал блокируют допуск.
- Два workers/claim, stale result и смена RU во время проверки не создают отчёт для другой revision.
- Проверить, что passed отчёта не даёт reviewer права approval/Send и что raw сохранён до parsing.

## Замена A → B → A

- A: выделенный C09-адаптер текущего reviewer; B: независимо реализованный адаптер к прежним model-gateway, review-runtime, модели и LanguageTool с той же рубрикой.
- При замене S10 фиксируются model/runtime profiles, корпус качества и пороги; отдельная замена модели проверяется в S15, а не совмещается со сменой адаптера.
- На B проверить реальные EN/RU задания и отрицательные случаи при неизменных клиентах; сохранить raw/model/rubric каждой версии.
- Вернуть A на новых jobs; отчёты B/old rejections/unknown остаются историческими, не пересогласовываются.
- B и независимость/качество требуют настоящих испытаний; mock-ответы, второй вызов A и JSON shape их не доказывают.

## Результат поставки

- Образ C09, rubric/prompts, labelled corpus, evidence schema и протоколы hard gates/LT, независимости, качества и A/B.
- Сейчас — ТЗ; пригодность кулинарной проверки, альтернативная модель и автоматический допуск не подтверждены.

