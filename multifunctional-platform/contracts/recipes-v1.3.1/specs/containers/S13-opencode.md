# S13 opencode — Адаптируемый runtime OpenCode

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `ai`. Первый этап: 5. Контракты: native I02.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Предоставлять закреплённый native runtime для изолированных сессий reviewer/correction в контейнерном AI-профиле.
- Маршрутизировать разрешённые model roles к отдельным review-runtime/correction-runtime по конфигурации, сохраняя native lifecycle.
- Возвращать полные ответы и metadata вызывающему model-gateway; бизнес-решения C09, права, approval и Send не входят в OpenCode.
- Убрать возможность исполнения tools/shell/filesystem/network команд из текста рецепта; режим общего coding agent не допустим для редакционного input.
- При отсутствии соответствующего sandbox/role ограничения готовность блокируется, а небезопасный default не объявляется приемлемым.

## Переиспользование

- Основа: `scripts/serve_opencode.py`, `deployment/linux/max-postiz-opencode.service`, `src/max_postiz_agent/opencode_journal.py`.
- Сохранить безопасную передачу service credentials, local-provider environment и exact session/raw evidence.
- Systemd/host launcher преобразовать в собственный контейнер; автоматически копировать прежние порты/default config нельзя.
- Требуемая исходная интеграция — `127.0.0.1:4108`, provider API `http://10.20.30.95:8083/v1`; старые 8080/qwen35-4b не возвращаются.

## Контракт подключения

Для независимой разработки использовать запись S13 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — opencode.infer, opencode.status.

## Вход и выход

- I02 — version-pinned native OpenCode API: аутентификация, создание/чтение session, submission/message response и status/health capabilities.
- Зафиксировать реальные routes/fields по выбранному image до реализации адаптера: session/request IDs, role/model, prompt bytes, completion marker, finish reason и error.
- Model-gateway связывает native ID с C01 operation/input hash; native session creation/HTTP acceptance не означает completed inference.
- Ответ возвращает exact raw/metadata вызывающему gateway для canonical C05 persistence до parsing; native session journal не подменяет эту обязанность.
- Ошибки native authentication/model unavailable/context/budget/protocol и timeout сохраняются; адаптер переводит их в `DEPENDENCY_UNAVAILABLE`, `BACKEND_PROTOCOL_INVALID`, `TIMEOUT_UNKNOWN`. Ролевой HTTP/JSON C01 не навязывается native вместо I02.

## Состояние и доступ

Обёртка использует C03 для одноразового допуска к нативному шагу и C05 для неизменяемого raw evidence. Сетевые полномочия указаны в карте роли.

- Native sessions/journal при необходимости сохраняются в отдельном named volume с backup/export; эфемерный слой не хранит единственный ongoing-operation след.
- Canonical raw/input живут в artifact-store через gateway; Operation/claim бизнес-роли — state-store/job-api, SQL доступа у OpenCode нет.
- Вход модели принимает вызов model-gateway. Исходящие вызовы идут к review-runtime, correction-runtime, state-store и artifact-store по карте роли. Общий API подключается отдельным профилем.
- Секрет server/provider — mounted files; нет browser profile, площадочных токенов, host source checkout и Docker socket.
- Каждая role/session изолирована от другой; контейнерный loopback не используется как адрес сервиса на host, endpoint задаётся DNS/adapter.

## Сбои и идемпотентность

- OpenCode не получает права автоматически переисполнить неизвестный запрос; dedup business operation контролирует gateway перед native submission.
- Если native runtime не поддерживает idempotency/status, это фиксируется capability: потерянный ответ остаётся unknown до достаточной сверки.
- Рестарт/смена image/истечение session не разрешают новую session для того же неизвестного inference.
- Late raw передаётся по прежнему native binding; runtime не принимает решение за worker с потерянным claim.
- Restore journals сохраняет IDs/историю; ошибки формата не очищаются новым ответом модели или подстановкой разрешающего текста.

## Конфигурация и эксплуатация

- Закрепить OpenCode image/binary digest, native API version, provider/model role map, session retention и запрещённые capabilities.
- Native health — процесс/API; ready — auth, role mapping, доступные model manifests и проверенные ограничения tools/sandbox без inference.
- CPU/RAM/session concurrency измерить на целевой VM; модельные GPU/RAM бюджеты принадлежат отдельным runtime.
- Root filesystem read-only, bounded tmpfs; writable native sessions volume содержит только нужные runtime данные и включается в restore plan.
- Метрики: sessions/inflight, native errors/unknown, queue latency, provider identity; SIGTERM прекращает intake и сохраняет незавершённую историю.

## Приёмка

- Prompt injection с требованием shell, SQL, curl secrets или Send не запускает инструменты и не расширяет сеть/файловый доступ.
- Проверить раздельные reviewer/correction sessions, фактические model IDs и отсутствие чтения чужой истории.
- Потеря ответа и crash после native acceptance сохраняют ID/unknown без повторного inference после восстановления.
- Gateway работает на настоящем закреплённом native API; неподдерживаемый response/capability даёт отказ readiness.
- Restore в пустой native volume сохраняет доступные sessions/bindings; то, что восстановить нельзя, остаётся явно unknown.

## Замена A → B → A

- A: закреплённый OpenCode runtime; B: самостоятельный совместимый I02 session server/proxy к тем же реальным моделям с теми же ограничениями.
- B реализует используемый subset native protocol, а не возвращает fixtures; неизменный model-gateway должен выполнить реальные session/message/status вызовы.
- Экспортировать совместимую историю/bindings; неподдерживаемые in-flight sessions изолировать, не запускать заново под новым ID.
- После настоящих новых операций B вернуть A с перенесённой совместимой историей и сохранённым бизнес-registry; проверить unknown и ACL.
- B пока не реализован; смена версии/restart OpenCode доказывает только совместимость конкретной версии, не альтернативный native server.

## Результат поставки

- Контейнерный образ/entrypoint, native I02 manifest, sandbox/ACL, role map, session backup/restore и настоящие gateway/A/B отчёты.
- Сейчас — ТЗ; безопасная контейнеризация OpenCode и альтернативный native runtime не испытаны.

