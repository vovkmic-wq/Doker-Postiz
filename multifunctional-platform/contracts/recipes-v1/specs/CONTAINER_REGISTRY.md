# Реестр Docker-контейнеров MAX postiz recept

Дата: 2026-11-06, Europe/Moscow. Редакция: 1.2.

Разработка ведётся внутри гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. Допустима одновременная работа в гостевых ВМ на обоих хостах. [Требование DEV-VM-01](../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

Реестр описывает 42 целевые контейнерные роли и связывает каждую с отдельным техническим заданием. Это полный набор спецификаций, а не требование одновременно держать 42 процесса и не готовая Compose-конфигурация. Служебные и диагностические роли запускаются по требованию; ресурсы и состав минимального запуска уточняются при реализации без исключения ролей из приёмки.

Обязательны [общие требования](CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](CONTRACT_CATALOG.md) и [общее ТЗ](../GENERAL_TECHNICAL_SPEC.md). Машинный список: [CONTAINER_REGISTRY.json](CONTAINER_REGISTRY.json). Его зависимости обозначают штатные логические связи; реальные Docker Compose profiles, depends_on, сети и readiness будут проверены отдельной конфигурацией.

| ID | Сервис | Группа | Первый этап | Контракты | Документ |
| --- | --- | --- | --- | --- | --- |
| S01 | `editorial-api` | core | 3 | C01, C14 | [ТЗ S01](containers/S01-editorial-api.md) |
| S02 | `orchestrator` | core | 3 | C01, C02, C03, C04, C14 | [ТЗ S02](containers/S02-orchestrator.md) |
| S03 | `state-store` | core | 2 | C01, C02, C03 | [ТЗ S03](containers/S03-state-store.md) |
| S04 | `job-api` | core | 2 | C01, C03, C04 | [ТЗ S04](containers/S04-job-api.md) |
| S05 | `editorial-postgres` | core | 2 | C03, C04, I01 | [ТЗ S05](containers/S05-editorial-postgres.md) |
| S06 | `artifact-store` | core | 2 | C01, C05 | [ТЗ S06](containers/S06-artifact-store.md) |
| S07 | `collector` | preparation | 4 | C01, C02, C05, C06 | [ТЗ S07](containers/S07-collector.md) |
| S08 | `normalizer` | preparation | 4 | C01, C02, C07 | [ТЗ S08](containers/S08-normalizer.md) |
| S09 | `translator` | preparation | 5 | C01, C02, C08, C05 | [ТЗ S09](containers/S09-translator.md) |
| S10 | `reviewer` | preparation | 5 | C01, C02, C09, C05 | [ТЗ S10](containers/S10-reviewer.md) |
| S11 | `correction-editor` | preparation | 5 | C01, C02, C09, C05 | [ТЗ S11](containers/S11-correction-editor.md) |
| S12 | `model-gateway` | ai | 5 | C01, C08, C09, I02, C05 | [ТЗ S12](containers/S12-model-gateway.md) |
| S13 | `opencode` | ai | 5 | I02 | [ТЗ S13](containers/S13-opencode.md) |
| S14 | `translation-runtime` | ai | 5 | C08, I02 | [ТЗ S14](containers/S14-translation-runtime.md) |
| S15 | `review-runtime` | ai | 5 | C09, I02 | [ТЗ S15](containers/S15-review-runtime.md) |
| S16 | `correction-runtime` | ai | 5 | C09, I02 | [ТЗ S16](containers/S16-correction-runtime.md) |
| S17 | `language-tool` | ai | 5 | C09, I03 | [ТЗ S17](containers/S17-language-tool.md) |
| S18 | `media-worker` | preparation | 6 | C01, C02, C05 | [ТЗ S18](containers/S18-media-worker.md) |
| S19 | `reserve-worker` | core | 7 | C01, C02, C03, C04, C10 | [ТЗ S19](containers/S19-reserve-worker.md) |
| S20 | `planner` | core | 7 | C01, C02, C03, C10 | [ТЗ S20](containers/S20-planner.md) |
| S21 | `publisher` | publishing | 8 | C01, C03, C04, C11 | [ТЗ S21](containers/S21-publisher.md) |
| S22 | `max-bridge` | publishing | 8 | C01, C11 | [ТЗ S22](containers/S22-max-bridge.md) |
| S23 | `max-browser` | publishing | 8 | C01, C03, C11, I04 | [ТЗ S23](containers/S23-max-browser.md) |
| S24 | `telegram-adapter` | publishing | 8 | C01, C11 | [ТЗ S24](containers/S24-telegram-adapter.md) |
| S25 | `max-verifier` | publishing | 8 | C01, C11 | [ТЗ S25](containers/S25-max-verifier.md) |
| S26 | `telegram-verifier` | publishing | 8 | C01, C11 | [ТЗ S26](containers/S26-telegram-verifier.md) |
| S27 | `feedback` | feedback | 9 | C01, C03, C04, C12 | [ТЗ S27](containers/S27-feedback.md) |
| S28 | `campaigns` | advertising | 10 | C01, C03, C04, C10, C13 | [ТЗ S28](containers/S28-campaigns.md) |
| S29 | `postiz` | panel | 3 | C11, C14, I05 | [ТЗ S29](containers/S29-postiz.md) |
| S30 | `postiz-postgres` | panel | 3 | I01 | [ТЗ S30](containers/S30-postiz-postgres.md) |
| S31 | `postiz-redis` | panel | 3 | I06 | [ТЗ S31](containers/S31-postiz-redis.md) |
| S32 | `temporal` | panel | 3 | I07 | [ТЗ S32](containers/S32-temporal.md) |
| S33 | `temporal-postgresql` | panel | 3 | I01, I07 | [ТЗ S33](containers/S33-temporal-postgresql.md) |
| S34 | `temporal-elasticsearch` | panel | 3 | I08 | [ТЗ S34](containers/S34-temporal-elasticsearch.md) |
| S35 | `temporal-ui` | tools | 3 | I07 | [ТЗ S35](containers/S35-temporal-ui.md) |
| S36 | `temporal-admin-tools` | tools | 3 | I07 | [ТЗ S36](containers/S36-temporal-admin-tools.md) |
| S37 | `reverse-proxy` | edge | 3 | C14, I09 | [ТЗ S37](containers/S37-reverse-proxy.md) |
| S38 | `monitoring` | operations | 3 | C01, C14, I10 | [ТЗ S38](containers/S38-monitoring.md) |
| S39 | `backup` | maintenance | 2 | C03, C04, C05, I01, I11 | [ТЗ S39](containers/S39-backup.md) |
| S40 | `migrator` | maintenance | 2 | C03, C04, I01, I11 | [ТЗ S40](containers/S40-migrator.md) |
| S41 | `test-runner` | test | 1 | C01, C14, I11 | [ТЗ S41](containers/S41-test-runner.md) |
| S42 | `object-store` | storage-optional | 6 | C05, I12 | [ТЗ S42](containers/S42-object-store.md) |

## Режимы запуска

Для фактических стыков пользоваться [картой ролей](integration/ROLE_HANDOFFS.json). Поле dependencies исходного реестра описывает базовые зависимости. Карта отдельно содержит допустимые операции и нативные вызовы, включая связи, требуемые только для конкретной операции.

Поле development_environment машинного реестра распространяется на все роли. На этапе 0 выбранные роли привязываются к гостевым ВМ и стендам. В двухгостевой схеме запись размещения также фиксирует межгостевые зависимости и владельцев состояния.

- core — состояние, очередь, API, оркестрация, резерв и планирование; на ранних этапах запускается реализованная часть.
- preparation и ai — сбор, нормализация, перевод, проверка и медиа. Модели имеют отдельные ресурсные профили; параллельная загрузка всех весов не предполагается без измерения оборудования.
- publishing — отправка и сверка. Функция выключена до подключения точных адресатов и отдельного допуска пилота; тестовый получатель не является каналом.
- panel — первоначальный Postiz и его зависимости; по умолчанию исключается самостоятельная фоновая отправка вне редакционного контура.
- feedback и advertising — включаются после приёмки соответствующих контрактов; реклама не уменьшает 24 рецепта.
- edge и operations — контролируемый доступ и наблюдаемость. S38 — компактный watchdog/сборщик health и метрик, а не неявный набор дополнительных Grafana/Loki-контейнеров.
- tools — Temporal UI/admin, только диагностический/административный доступ.
- maintenance — backup по расписанию/по запросу, migrator как одноразовое задание; их удаление после завершения не должно уничтожать состояние или отчёт.
- test — изолированный test-runner с синтетическими/разрешёнными fixtures; production-секреты не подключаются.
- storage-optional — S3-совместимый object-store для альтернативного backend; начальный ArtifactStore может использовать собственный volume. Оба варианта проходят миграционную проверку.

## Полнота и изменения

Новый сервис сначала получает ID, владельца данных, протокол, индивидуальное ТЗ и сценарий замены; затем добавляется в Compose. Если выбранный backend требует дополнительного контейнера, для него также создаётся отдельное ТЗ. Удаление необязательного сервиса из выбранного профиля отмечается как «не включён», а не как доказанная замена.

Смена образа с совместимым протоколом, смена реализации A/B и смена технологии с адаптером/миграцией учитываются раздельно. Для основных сервисов и инфраструктуры нет исключения из этого требования. Работники не переносят бизнес-решения в Postiz, Redis или модельный runtime.

Для S09–S12 exact raw и evidence сохраняются через AssetStore. Runtime S14–S16 и OpenCode возвращают исходный ответ вызывающему адаптеру; он сохраняет raw до интерпретации. Native журналы незавершённых операций, если они нужны, явно включаются в состояние и backup.

