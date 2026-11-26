# S12 model-gateway — Шлюз моделей

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `ai`. Первый этап: 5. Контракты: C01, C05, C08, C09; native I02.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Разделять модельные роли и адаптировать разрешённые native backend к C08/C09 без раскрытия протокола исполнителям.
- Штатно обслуживать reviewer/correction через OpenCode; C08-adapter capability может быть включена явно, не заменяет прямой translation-runtime автоматически.
- Проверяющий профиль — `proxmox/qwen25-coder-7b`, адресный корректор — `proxmox/qwen35-9b`; фактические manifests фиксируются в evidence.
- Модель не получает approval/Send/tools, shell, SQL и доступ к secrets; gateway не объявляет научную или кулинарную политику выполненной.
- Автономный контейнерный AI-профиль обязателен; общий API допустим как явно выбранный внешний adapter, не скрытая зависимость.

## Переиспользование

- Основа: `src/max_postiz_agent/opencode_journal.py`, `article_quality.py`, `translation.py`, `scripts/serve_opencode.py`.
- Сохранить journaling exact prompt/session/raw, provenance и запрет повтора неизвестной native операции.
- Извлечь routing/parser code в собственный образ; старые calls внутри монолита не считаются готовым gateway.
- Исходные endpoints `127.0.0.1:4108` и `http://10.20.30.95:8083/v1` — конфигурационные интеграции, не адреса loopback чужого контейнера.

## Контракт подключения

Для независимой разработки использовать запись S12 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — model.infer, model.status.

## Вход и выход

- C01: version/job/operation/recipe/trace/hash/policy/payload; C08/C09 добавляют role, exact prompt/input refs, backend profile, budget/deadline и claim.
- I02-профиль фиксирует OpenCode session/message lifecycle либо выбранный OpenAI-compatible request/response, status lookup, model identity и transport capabilities.
- Пути/поля native session/message/status закрепляются для конкретного image; gateway выдаёт собственный operation ID, native session/request ID и полный raw.
- C05 сохраняет exact input/native response до интерпретации; выход C08/C09 содержит state/result/evidence/error и model/worker/weights/tokenizer/config/prompt metadata.
- Ошибки `CONTRACT_VERSION_UNSUPPORTED`, `INPUT_CONFLICT`, `STALE_CLAIM`, `ROLE_ROUTE_FORBIDDEN`, `MODEL_CONTRACT_MISMATCH`, `BACKEND_PROTOCOL_INVALID`, `DEPENDENCY_UNAVAILABLE`, `TIMEOUT_UNKNOWN`; accepted/session created не completed inference.

## Состояние и доступ

- Operation registry/роль/hash/native bindings — state-store; canonical raw — artifact-store; native OpenCode session journal принадлежит S13.
- Сеть: state-store/artifact-store/opencode и явно разрешённый внешний AI endpoint при выбранном профиле; произвольный URL клиента запрещён.
- Route policy отделяет translator/reviewer/correction; модель/профиль из payload не может обойти allowlist или слить роли.
- Provider/service keys — mounted secrets; prompts содержат данные задачи, не cookies/учётные записи; evidence URL не включает credentials.
- Нет SQL/площадочных токенов/Docker socket; shared-model server не перенастраивается ради новой редакции.

## Сбои и идемпотентность

- До native запроса сохранить ID/hash/роль/profile/claim; одинаковый ключ возвращает состояние исходной операции, иной hash конфликтует.
- Потеря native ответа даёт unknown; запрещены transparent retries, fallback на другую модель и новая session как восстановление.
- Status/reconcile может только читать исходную native операцию и присоединять доказанный raw/receipt; не запускать новый inference.
- Потерянный claim блокирует новое решение; поздний ответ сохраняется с исходным operation для сверки.
- Полный malformed raw — доказанная protocol ошибка, а не passed; parser update не пересэмплирует прежний rejection.

## Конфигурация и эксплуатация

- Закрепить image/native versions, schemas, role routing, endpoint/TLS, prompt hashes, request limits и timeout policy.
- `/health/live` — процесс; `/health/ready` — C03/C05, native capabilities/model manifests и допустимая route map без inference.
- CPU/RAM, inflight и buffering измерить на целевой VM; GPU gateway не нужен, ресурсы моделей задаются отдельно.
- Canonical data у state/artifact владельцев; временный bounded buffer не содержит единственный raw; операция не successful до durable evidence.
- Метрики: latency/unknown по role/backend, route denied, protocol errors и missing evidence; SIGTERM прекращает intake и не повторяет native запросы.

## Приёмка

- Reviewer не маршрутизируется в correction role при unavailable; подмена model/endpoint/tool instruction отвергается.
- Обрыв после session/message acceptance сохраняет native ID/unknown; ни retry middleware, ни container restart не создают новый inference.
- Два запроса одного key дают одну native операцию; changed prompt/hash и stale claim отвергаются.
- Raw сохраняется до parsing, malformed/truncated responses не становятся содержательным passed.
- Проверить endpoint mapping внутри контейнеров, явно выбранный общий API и отсутствие доступа gateway к SQL/Send.

## Замена A → B → A

- A: выделенный Python gateway с OpenCode adapter; B: самостоятельный шлюз на другом HTTP stack с теми же C08/C09/I02 profiles и прежними моделями.
- Экспортировать native bindings/operations, сохранить raw и unknown; подключить B сменой image/endpoint без изменений клиентов.
- На B выполнить реальные вызовы каждой роли и status/reconcile старых операций; запрет второго inference остаётся.
- Вернуть A с актуальным operation registry, сверить hashes/roles/native IDs и неизменность соседей.
- B ещё не реализован; смена gateway доказывается отдельно от смены OpenCode/модели, mock или restart доказательства не дают.

## Результат поставки

- Образ, C08/C09 adapters, закреплённый I02 manifest, route/ACL policy, операции reconcile и реальные отчёты A/B/unknown.
- Сейчас — ТЗ; контейнерный gateway, native compatibility и работа моделей на новом стенде не подтверждены.

