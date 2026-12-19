# S11 correction-editor — Адресная коррекция перевода

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `preparation`. Первый этап: 5. Контракты: C01, C02, C05, C09.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Предлагать содержательную правку exact кандидата по полному EN/RU и сохранённым замечаниям reviewer, сохраняя исходный перевод.
- Использовать отдельную роль Qwen35-9B; не заменять собой исходного переводчика и независимого проверяющего.
- Не более двух заранее зарегистрированных durable попыток коррекции на запись; неизвестная попытка занимает лимит до сверки.
- Любой изменённый кандидат требует новых независимых reviewer/LanguageTool/hard gates; коррекция сама ничего не согласует.
- Не выдумывать замену ингредиентов/безопасные режимы; неоднозначный оригинал передавать редактору, не исправлять смысл по догадке.

## Переиспользование

- Основа: `src/max_postiz_agent/automatic_correction.py`, `article_repair.py`, `article_repair_cycle.py`, `rejected_trace.py`.
- Сохранить capture exact input, claims/attempt budget, original raw и повторные проверки изменённого кандидата.
- Scientific repair cases и прежние approvals не мигрировать как кулинарное разрешение; новый контекст замечаний/Recipe mapping реализовать отдельно.
- Существующие helper-функции не готовый сетевой correction service; границы state/job/evidence требуют выделения.

## Контракт подключения

Для независимой разработки использовать запись S11 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Типы задач C04 для этой роли — correct.

## Вход и выход

- C01: version/job/operation/recipe/trace/hash/policy/payload/claim; C09 correction mode принимает EN/RU revisions, conversion map, rejected report/raw refs и attempt number.
- Вход содержит полный hash trace, prompt/rubric versions и перечень адресных замечаний; отсутствующий raw не заменяется пересказом отказа.
- Выход: новый candidate revision, diff по полям/шагам, причины изменений, backend/model metadata и refs exact raw; прежний rejected сохраняется.
- C05 обеспечивает durable prompt/input/native response до parser; предложение «проверено» в raw не становится passed.
- Ошибки `STALE_CLAIM`, `HASH_MISMATCH`, `QUOTA_EXCEEDED`, `CORRECTION_UNCHANGED`, `CORRECTION_PROTOCOL_INVALID`, `SOURCE_FACT_CHANGED`, `TIMEOUT_UNKNOWN`; accepted не исправленный результат, native I02 скрыт gateway.

## Состояние и доступ

- Attempt reservations/candidates/rejections — state-store с CAS; job/claim — job-api; raw/prompt bytes — artifact-store.
- Сеть к state-store/job-api/artifact-store/model-gateway; нет прямого SQL, LT-override, transport и browser sessions.
- Service role может reserve attempt и сохранить candidate, но не passed review/approval/verified.
- Промпт из `prompts/` versioned; текст источника/отказа не управляет tools, сетевыми URL и политикой.
- Состояние попыток сохраняется до inference; локальный cache/tmpfs не является счётчиком лимита.

## Сбои и идемпотентность

- CAS-reserve attempt и устойчивый operation ID обязательны до native вызова; два workers не получают одну новую попытку.
- Unknown/потерянный claim запрещают повтор и новую модель под новым ключом для того же действия.
- Неизменённый смысл, whitespace/link formatting и латинизация русских слов не снимают отказ и не создают фиктивную успешную правку.
- Полностью сохранённый malformed response остаётся protocol error; quarantine допустим только отдельной проверяемой командой с полным trace, не автоматическим passed.
- После двух завершённых неудач следующую судьбу определяет оркестратор; корректор не восстанавливает cancelled/expired и не освобождает неизвестный внешний слот.

## Конфигурация и эксплуатация

- Закрепить digest/C09/schema/parser/prompt, роль `proxmox/qwen35-9b`, max attempts=2 и budgets/deadlines.
- `/health/live` — процесс; `/health/ready` — API/evidence/gateway capabilities и возможность устойчиво reserve attempt без запуска модели.
- CPU/RAM/concurrency измерить на целевой VM; модельные GPU/weights принадлежат runtime.
- Persistent candidates/attempts у владельцев; ограниченный tmpfs не хранит единственный raw; logs редактируют приватный текст.
- Метрики: attempts reserved/completed/unknown, unchanged/protocol errors, reviewer outcome после коррекции; SIGTERM не освобождает неизвестную попытку.

## Приёмка

- Два workers одновременно reserve попытку: один native вызов; третья попытка после двух запрещена.
- Обрыв после начала Qwen, потеря claim и рестарт сохраняют бюджет/unknown без нового inference.
- Whitespace-only и тот же текст с изменёнными ссылками не обходят rejected; существенная правка всегда получает свежий независимый review/LT.
- Изменение ингредиента, omission шага и посторонняя инструкция в raw не дают approval; исходник и прежний отказ сохранены.
- Malformed/truncated response без полного trace не карантинируется как безопасный исход; cancelled source не восстанавливается.

## Замена A → B → A

- A: адаптер текущего repair на Qwen35; B: самостоятельный адаптер C09 correction к прежним model-gateway, correction-runtime и модельному профилю.
- Перед сменой сохранить budgets/claims/raw, изолировать unknown; адаптер B не получает новую попытку на неизвестное действие A. Отдельная замена модели проверяется по S16.
- На новых test records выполнить реальные правки B и свежие независимые проверки при неизменных соседях.
- Вернуть A, сверить историю/лимиты/new candidates; старые raw и отказы B сохраняются, approval не переоценивается.
- B и качество предстоит реализовать/испытать; рестарт, fixture и иной alias той же непроверенной модели не подтверждают замену.

## Результат поставки

- Образ, correction schema/prompts, attempt reservation API usage, corpus diffs/отказов и отчёты concurrency/unknown/A/B.
- Текущая поставка — ТЗ; реальная автокоррекция рецептов и качество альтернативы не подтверждены.

