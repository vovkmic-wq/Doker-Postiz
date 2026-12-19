# Связи ТЗ описания проекта промптов и контейнеров

Дата: 2026-11-06, Europe/Moscow. Редакция: 1.2. Статус: матрица требований и будущей приёмки, не отчёт о выполнении.

Разработка ведётся внутри гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. Допустима одновременная работа в гостевых ВМ на обоих хостах. [Требование DEV-VM-01](GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

Документ связывает [общее ТЗ](GENERAL_TECHNICAL_SPEC.md), [подробное описание](PROJECT_DESCRIPTION.md), [концепцию](CONCEPT.md), [архитектуру](TECHNICAL_ARCHITECTURE.md), [этапы](IMPLEMENTATION_PLAN.md), [контракты](specs/CONTRACT_CATALOG.md) и [42 отдельных ТЗ](specs/CONTAINER_REGISTRY.md). Промпты используют эту матрицу как обязательный вход: [общий](prompts/MASTER_IMPLEMENTATION_PROMPT.md), [контейнерный](prompts/CONTAINER_IMPLEMENTATION_PROMPT.md), [аудиторский](prompts/TRACEABILITY_REVIEW_PROMPT.md).

## Как читать и применять

R01–R30 — требования общего ТЗ и одноимённые пункты концепции. N01–N12 — нефункциональные требования. D01–D12 — разделы подробного описания. C01–C14 и I01–I12 — бизнес- и native-интерфейсы. S01–S42 — реестр сервисов. T01–T24 — приёмочные сценарии ниже; это проектные ID проверок, а не уже существующие/пройденные тесты.

Основной промпт получает R/N и этап, контейнерный — выбранный S и его C/I/K, аудиторский — весь граф. Работая над сервисом, исполнитель показывает какие строки он закрывает и на каком уровне доказательств. Смена одного контейнера не должна требовать скрытой правки остальных, переоценки старых решений или изменения численных ограничений.

## Функциональные связи

| Требование | Раздел описания | Этап | Контракты | Сервисы и их ТЗ | Приёмка |
| --- | --- | --- | --- | --- | --- |
| R01 | D01, D12 | 0–3, 11–12 | C03/C04/C05/C14 | [S01](specs/containers/S01-editorial-api.md), [S02](specs/containers/S02-orchestrator.md), [S03](specs/containers/S03-state-store.md), [S04](specs/containers/S04-job-api.md), [S05](specs/containers/S05-editorial-postgres.md), [S06](specs/containers/S06-artifact-store.md), [S29](specs/containers/S29-postiz.md), [S30](specs/containers/S30-postiz-postgres.md), [S31](specs/containers/S31-postiz-redis.md), [S32](specs/containers/S32-temporal.md), [S33](specs/containers/S33-temporal-postgresql.md), [S34](specs/containers/S34-temporal-elasticsearch.md), [S39](specs/containers/S39-backup.md), [S40](specs/containers/S40-migrator.md) | T01, T20, T22 |
| R02 | D06, D08 | 7–8, 12 | C10/C11 | [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S22](specs/containers/S22-max-bridge.md), [S23](specs/containers/S23-max-browser.md), [S24](specs/containers/S24-telegram-adapter.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md), [S29](specs/containers/S29-postiz.md) | T13, T14, T15 |
| R03 | D06 | 7–8, 11–12 | C10/C11 | [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md) | T13, T21 |
| R04 | D01, D04 | 3, 5, 7–8 | C01/C09/C14 | [S01](specs/containers/S01-editorial-api.md), [S02](specs/containers/S02-orchestrator.md), [S03](specs/containers/S03-state-store.md), [S10](specs/containers/S10-reviewer.md), [S11](specs/containers/S11-correction-editor.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S29](specs/containers/S29-postiz.md) | T09, T19 |
| R05 | D02 | 4, 7 | C02/C06/C10 | [S01](specs/containers/S01-editorial-api.md), [S07](specs/containers/S07-collector.md), [S08](specs/containers/S08-normalizer.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md) | T06, T11 |
| R06 | D02 | 4 | C02/C05/C06 | [S06](specs/containers/S06-artifact-store.md), [S07](specs/containers/S07-collector.md) | T06 |
| R07 | D02, D05 | 4–6, 8 | C02/C05/C06/C09/C11 | [S02](specs/containers/S02-orchestrator.md), [S03](specs/containers/S03-state-store.md), [S06](specs/containers/S06-artifact-store.md), [S07](specs/containers/S07-collector.md), [S10](specs/containers/S10-reviewer.md), [S18](specs/containers/S18-media-worker.md), [S21](specs/containers/S21-publisher.md) | T06, T09, T10 |
| R08 | D02–D05, D08 | 2, 4–8 | C01/C02/C03/C05 | [S03](specs/containers/S03-state-store.md), [S06](specs/containers/S06-artifact-store.md), [S07](specs/containers/S07-collector.md), [S09](specs/containers/S09-translator.md), [S10](specs/containers/S10-reviewer.md), [S11](specs/containers/S11-correction-editor.md), [S12](specs/containers/S12-model-gateway.md), [S18](specs/containers/S18-media-worker.md), [S21](specs/containers/S21-publisher.md), [S39](specs/containers/S39-backup.md) | T03, T05, T08, T14 |
| R09 | D03 | 1, 4–5 | C02/C06/C07/C08/C09 | [S07](specs/containers/S07-collector.md), [S08](specs/containers/S08-normalizer.md), [S09](specs/containers/S09-translator.md), [S10](specs/containers/S10-reviewer.md) | T02, T06, T07, T09 |
| R10 | D03 | 4–5 | C02/C07/C08/C09 | [S08](specs/containers/S08-normalizer.md), [S09](specs/containers/S09-translator.md), [S10](specs/containers/S10-reviewer.md) | T07, T09 |
| R11 | D03 | 4–5 | C07/C09 | [S08](specs/containers/S08-normalizer.md), [S10](specs/containers/S10-reviewer.md) | T07, T09 |
| R12 | D04 | 5, 11 | C08/C09/I02/I03 | [S09](specs/containers/S09-translator.md), [S10](specs/containers/S10-reviewer.md), [S11](specs/containers/S11-correction-editor.md), [S12](specs/containers/S12-model-gateway.md), [S13](specs/containers/S13-opencode.md), [S14](specs/containers/S14-translation-runtime.md), [S15](specs/containers/S15-review-runtime.md), [S16](specs/containers/S16-correction-runtime.md), [S17](specs/containers/S17-language-tool.md) | T08, T09, T20, T21 |
| R13 | D04 | 5 | C03/C04/C07/C09 | [S02](specs/containers/S02-orchestrator.md), [S03](specs/containers/S03-state-store.md), [S04](specs/containers/S04-job-api.md), [S08](specs/containers/S08-normalizer.md), [S10](specs/containers/S10-reviewer.md), [S11](specs/containers/S11-correction-editor.md), [S15](specs/containers/S15-review-runtime.md), [S16](specs/containers/S16-correction-runtime.md), [S17](specs/containers/S17-language-tool.md) | T04, T07, T09 |
| R14 | D05, D08 | 6, 8 | C02/C05/C11/I04 | [S06](specs/containers/S06-artifact-store.md), [S18](specs/containers/S18-media-worker.md), [S21](specs/containers/S21-publisher.md), [S22](specs/containers/S22-max-bridge.md), [S23](specs/containers/S23-max-browser.md), [S24](specs/containers/S24-telegram-adapter.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md) | T10, T14, T15 |
| R15 | D05, D08 | 6, 8, 12 | C02/C05/C11/I04 | [S06](specs/containers/S06-artifact-store.md), [S07](specs/containers/S07-collector.md), [S18](specs/containers/S18-media-worker.md), [S21](specs/containers/S21-publisher.md), [S23](specs/containers/S23-max-browser.md), [S24](specs/containers/S24-telegram-adapter.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md) | T10, T14, T15 |
| R16 | D06 | 7, 11 | C02/C03/C10 | [S03](specs/containers/S03-state-store.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md), [S38](specs/containers/S38-monitoring.md) | T11, T21 |
| R17 | D06 | 2–3, 7–8, 11 | C03/C04/C10/C11 | [S02](specs/containers/S02-orchestrator.md), [S03](specs/containers/S03-state-store.md), [S04](specs/containers/S04-job-api.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md) | T03, T04, T11, T21 |
| R18 | D06, D08 | 2, 4, 7–8, 11 | C02/C03/C04/C11 | [S03](specs/containers/S03-state-store.md), [S04](specs/containers/S04-job-api.md), [S07](specs/containers/S07-collector.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md) | T03, T06, T14, T20 |
| R19 | D07 | 7 | C02/C10/C14 | [S01](specs/containers/S01-editorial-api.md), [S03](specs/containers/S03-state-store.md), [S20](specs/containers/S20-planner.md), [S29](specs/containers/S29-postiz.md) | T12, T19 |
| R20 | D07 | 7 | C03/C10 | [S03](specs/containers/S03-state-store.md), [S07](specs/containers/S07-collector.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md) | T11, T12, T13 |
| R21 | D01, D08, D11 | 3, 7–8, 11 | C03/C10/C11/C14 | [S01](specs/containers/S01-editorial-api.md), [S02](specs/containers/S02-orchestrator.md), [S03](specs/containers/S03-state-store.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S29](specs/containers/S29-postiz.md) | T13, T14, T19, T20 |
| R22 | D08 | 8, 11–12 | C03/C04/C11/I04/I05 | [S03](specs/containers/S03-state-store.md), [S04](specs/containers/S04-job-api.md), [S21](specs/containers/S21-publisher.md), [S22](specs/containers/S22-max-bridge.md), [S23](specs/containers/S23-max-browser.md), [S24](specs/containers/S24-telegram-adapter.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md), [S29](specs/containers/S29-postiz.md), [S32](specs/containers/S32-temporal.md) | T04, T14, T15, T20 |
| R23 | D09 | 9 | C03/C04/C12/C14 | [S01](specs/containers/S01-editorial-api.md), [S03](specs/containers/S03-state-store.md), [S04](specs/containers/S04-job-api.md), [S21](specs/containers/S21-publisher.md), [S27](specs/containers/S27-feedback.md), [S37](specs/containers/S37-reverse-proxy.md) | T16, T17 |
| R24 | D09 | 9 | C11/C12 | [S01](specs/containers/S01-editorial-api.md), [S21](specs/containers/S21-publisher.md), [S27](specs/containers/S27-feedback.md) | T16, T22 |
| R25 | D09 | 7–9 | C02/C03/C04/C10/C11/C12 | [S02](specs/containers/S02-orchestrator.md), [S03](specs/containers/S03-state-store.md), [S04](specs/containers/S04-job-api.md), [S07](specs/containers/S07-collector.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md), [S27](specs/containers/S27-feedback.md) | T14, T16, T17 |
| R26 | D09 | 7, 9–11 | C03/C10/C12/C13 | [S03](specs/containers/S03-state-store.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md), [S27](specs/containers/S27-feedback.md), [S28](specs/containers/S28-campaigns.md) | T13, T17, T18 |
| R27 | D09 | 9 | C03/C12/C14 | [S01](specs/containers/S01-editorial-api.md), [S03](specs/containers/S03-state-store.md), [S27](specs/containers/S27-feedback.md) | T17, T22 |
| R28 | D10 | 7–8, 10–12 | C03/C10/C11/C13 | [S03](specs/containers/S03-state-store.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md), [S28](specs/containers/S28-campaigns.md) | T13, T18 |
| R29 | D01, D10 | 10 | C03/C05/C10/C11/C13/C14 | [S01](specs/containers/S01-editorial-api.md), [S03](specs/containers/S03-state-store.md), [S06](specs/containers/S06-artifact-store.md), [S18](specs/containers/S18-media-worker.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S28](specs/containers/S28-campaigns.md), [S29](specs/containers/S29-postiz.md) | T18, T19 |
| R30 | D11 | 3, 7–12 | C03/C10/C11/C12/C13/C14/I10 | [S01](specs/containers/S01-editorial-api.md), [S03](specs/containers/S03-state-store.md), [S19](specs/containers/S19-reserve-worker.md), [S20](specs/containers/S20-planner.md), [S21](specs/containers/S21-publisher.md), [S25](specs/containers/S25-max-verifier.md), [S26](specs/containers/S26-telegram-verifier.md), [S27](specs/containers/S27-feedback.md), [S28](specs/containers/S28-campaigns.md), [S29](specs/containers/S29-postiz.md), [S35](specs/containers/S35-temporal-ui.md), [S38](specs/containers/S38-monitoring.md) | T19, T23 |

## Нефункциональные связи

| Требование | Раздел описания | Этап | Контракты | Охват сервисов | Приёмка |
| --- | --- | --- | --- | --- | --- |
| N01 | D12 | 0–3, 11 | Все C/I | Все S01–S42 | T20, T24 |
| N02 | D12 | 1–3, 11 | Все C/I | Все S01–S42 | T02, T20, T24 |
| N03 | D06, D08, D11 | 2–3, 11 | C03–C05, I01/I06/I07/I08/I12 | S03–S06, S30–S34, S39, S40, S42 | T03, T04, T05, T20 |
| N04 | D08 | 2–3, 8–11 | C01/C03/C04/C11, I04/I05/I07 | S02–S04, S21–S26, S29, S32 | T04, T14, T15, T20 |
| N05 | D01, D09, D11 | 0–12 | Все C/I | Все S01–S42 | T01, T16, T17, T19, T22 |
| N06 | D04, D06, D12 | 0, 2–6, 11 | C08/C09, I02/I03/I10 | Все S01–S42; AI S09–S17 отдельно | T08, T09, T20, T21 |
| N07 | D08, D12 | 1–12 | C01/C09/C11 | Все S01–S42 | T08, T09, T14, T15, T20, T24 |
| N08 | D11, D12 | 2, 11–12 | C03–C05, I01/I06/I07/I08/I11/I12 | Все stateful роли; S39/S40 обязательны | T03, T04, T05, T20, T22 |
| N09 | D11 | 2–12 | C01/C14, I10/I11 | Все роли; S38–S41 собирают и проверяют | T19, T22, T23 |
| N10 | D12 и DEV-VM-01 | 0–3, 5, 8, 11 | Все C/I | Все S01–S42 | T01, T20, T21, T22, T24 |
| N11 | D12 | 0–12 | Все C/I | Все роли и исходная библиотека | T01, T24 |
| N12 | D12 | 0–12 | Все C/I | Все S01–S42 | T24 |

Общие K01–K14 применяются к каждому сервису, включая optional, одноразовые и инфраструктурные. Реестр раскрывает полные native-контракты и ссылки S35–S42; отсутствие прямой строки R у административной утилиты не освобождает её от N01/N05/N08/N12 и проверки настоящего клиента.

## Приёмочные сценарии

Проверяемый пакет [OpenAPI и схем](specs/integration/README.md) уточняет T02 и T24. [Карта переходов](specs/integration/PIPELINE.md) связывает T03/T04/T14 и последующую проверку интеграции T20. Офлайн-проверка пакета фиксируется отдельно от реального испытания сервиса.

| ID | Проверка и ожидаемая граница |
| --- | --- |
| T01 | Подтверждение размещения DEV-VM-01, доступ и ресурсы гостевых ВМ, изоляция новой редакции, перенос только исходников/примеров, отдельные networks/volumes/адресаты и сохранение правил/истории. |
| T02 | Валидный и невалидный вход, неизвестная версия, несовместимый payload, hash и контрактные ошибки реальным клиентом. |
| T03 | Предметная транзакция/outbox, duplicate event, конфликт revision, crash до/после commit и отсутствие потери состояния. |
| T04 | Гонки claim, activating→C03 bind→active, lost ACK и crash handoff; локальный fence сериализует revoke/старый commit, истечение lease и перенос running/unknown не разрешают повтор эффекта. |
| T05 | Перенос артефактов между backend, asset ID/revision/SHA/rights, целостность, controlled deletion и восстановление. |
| T06 | Полный англоязычный рецепт, cursor/provenance, все семь кухонь, неполный RSS, источник/условия с изменениями и права. |
| T07 | Метрические единицы, карта преобразований, округление, неопределённая чашка и объём→масса без основания. |
| T08 | Реальные модели A/B: контракт, полнота, worker/веса/tokenizer/config, raw и отдельная кулинарная оценка. |
| T09 | Независимые semantic/language/hard gates, существенные ошибки, инфраструктурный сбой, две durable правки и сохранение отказов. |
| T10 | Соответствие фото блюду, права/credit, native bold, оригинальное видео, версия медиа и readback каждого маршрута. |
| T11 | Резерв 48/24/72, доступность слотов, вариативность кухонь и независимость подготовки от отправки. |
| T12 | Два направления праздников, подтверждённые даты, 14/7 leads, пересечения, перенос события и отсутствие лишних публикаций. |
| T13 | 24 логических рецепта, два варианта, фактические интервалы рецептов >=3600, сутки/пауза и отсутствие догоняющих пачек. |
| T14 | Обрыв до/после Send, queued/PUBLISHED/verified, точный snapshot, повторное чтение и сверка unknown без повторной отправки. |
| T15 | Независимые MAX/Telegram receipts: успех одной и сбой другой, фото/видео/форматирование; подтверждённая копия не повторяется. |
| T16 | Дубли входящих событий, 30–40 шаблонов, контекст, неизвестный intent, malicious текст и эскалация редактору. |
| T17 | Атомарная квота один reader/day и floor10%=2/24, граница суток, pending/unknown, доказанная identity link и минимальные данные. |
| T18 | 24 рецепта плюс до четырёх ad, утверждённый режим межплощадочной квоты, exact owner approval, сброс при правке и отчёт receipts. |
| T19 | Роли панели/API, настройки/пауза/календарь, exact решение, запрет system→human impersonation и смена UI через C14. |
| T20 | Запись хостов и гостевых ВМ, A→B→A каждого контейнера и его настоящих клиентов, миграция/backup/restore, unchanged neighbours, все важные состояния. |
| T21 | Целевая мощность и отдельный 48-часовой прогон: >=24 принятых рецепта/сутки, пополнение резерва, отказ модели и ресурсные пределы. |
| T22 | Секреты/сессии/образы/логи, сети и права, изолированное восстановление с отключённой отправкой, защита production и границы обслуживания. Для распределённого стенда проверить разрыв межгостевой связи, остановку защищённых операций и сверку claims, fence и unknown после восстановления. |
| T23 | Health/ready/metrics/trace, обнаружение нехватки резерва и unknown, безопасные уведомления без автоматического reset. |
| T24 | Все R/N/K/C/I/S, согласованность DEV-VM-01 в ТЗ, промптах и JSON-реестре, относительные ссылки, реестр/индивидуальные ТЗ/промпты/этапы; отсутствие ложной готовности и неописанного контейнера. |

К каждому T добавляются положительный, отрицательный, конкурентный и восстановительный варианты, если они применимы. В реализации T связывается с конкретными файлами тестов, командой/окружением, digest/version и evidence. Существующие regression tests из плана используются как база, а не как автоматически закрытые T.

## Связь с промптами

| Документ | Что получает | Что должен выдать |
| --- | --- | --- |
| Основной промпт | Общее ТЗ, D/R/N, архитектура, этап, реестр/контракты | Реализация этапа с картой переиспользования, затронутыми S/C, проверками T, evidence/ограничениями и changelog |
| Контейнерный промпт | SERVICE_ID, его отдельное ТЗ, R/N/K/C/I, зависимости и этап | Изолированная роль, образ/config/tests/runbook, перенос состояния и доказательство A/B без переписывания соседей |
| Промпт связности | Все документы, реестр, промпты и результаты реализации | Пробелы, противоречия, непокрытые требования/сервисы и корректный уровень доказательств; правки только в рамках поручения |

Если поручение только документальное, промпты сохраняются как артефакты и не исполняются. Текст промпта не может предоставить больше полномочий, чем текущее прямое поручение и применимая политика.

## Решения и зависимости до активации

| Вопрос | Где влияет | Правило до решения |
| --- | --- | --- |
| Конкретные страны СНГ/региональные праздники и источники дат | R19/R20, S20, C10 | Настраивать только подтверждённые события; общий механизм календаря можно реализовать независимо |
| Межплатформенная связка читателя | R26/R27, S27, C12 | Гарантия по известному платформенному ID; не объединять неподтверждённые аккаунты |
| Рекламная квота между двумя площадками | R28/R29, S20/S28, C10/C13 | Реклама выключена до выбора режима; рецептурное расписание остаётся независимым |
| Реальные источники/права/медиа и доступ API | R06/R07/R14/R15/R23 | Не выдавать тестовые данные или доступ за разрешение и живой результат |
| Подходящие версии образов и альтернативы каждого backend | N01/N02/N06/N08, весь реестр | Закрепить после проверки; не объявлять другую технологию совместимой по названию протокола |
| Ресурсы и скорость локальных моделей | R12/R16/R17, N06, S09–S17 | Измерять, применять admission control; не держать все веса в памяти по умолчанию и не ослаблять качество |

## Правила сопровождения

Изменение требования сначала фиксируется по действующему решению владельца, затем синхронизируются описание, контракт, отдельное ТЗ, этап и промпт. Прежние raw/политики/approvals и история версий сохраняются. При новом контейнере обновляются машинный/читаемый реестры, индивидуальное ТЗ, соответствующие строки R/N/T и проверки полноты.

Отчёт использует отдельные уровни: спроектировано, реализовано, контракт проверен, стенд, замена A/B, живая функция. Ни одна строка этой матрицы сама по себе не закрывает уровень реализации. Незакрытая альтернатива или неподдержанная функция видна явно; документальная полнота не является эксплуатационной готовностью.

