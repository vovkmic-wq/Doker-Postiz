# S06 artifact-store — Сервис артефактов

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `core`. Первый этап: 2. Контракты: C01, C05.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Владеть bytes и метаданными полных оригиналов, условий прав, raw моделей, фото/оригинального видео и evidence публикации.
- Возвращать asset ID/version/SHA, независимые от backend и physical path; изменение bytes создаёт immutable новую версию.
- Подтверждать целостность/доступ, но не юридические права, соответствие фото блюду, редакционный допуск или verified доставки.
- Загрузка файла отделена от проверки его назначения; filename/EXIF/caption не доказывают качество и происхождение.
- Клиент не задаёт host paths и не читает чужой volume; контент передаётся только через C05.

## Переиспользование

- Основа: `src/max_postiz_agent/media.py`, `article_images.py`, `panel_files.py`, `portability.py`, `backup.py`.
- Перенести hashing, MIME/size проверки и подход к файлам; заменить локальные paths на stable asset refs.
- Старые helper-функции не являются AssetStore; API, ACL, metadata/retention и перенос backend создаются отдельно.
- Private traces научной редакции не копируются автоматически в новое хранилище.

## Контракт подключения

Для независимой разработки использовать запись S06 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — assets.begin, assets.export_manifest, assets.finalize, assets.head, assets.import_begin, assets.import_seal, assets.inspect_upload, assets.pin, assets.purge, assets.read_chunk, assets.write_chunk.

## Вход и выход

- C01 связывает operation/trace/hash/policy с действием; C05 upload принимает bytes, declared SHA/size/MIME, provenance и owner scope.
- Finalize возвращает `asset_id`, `asset_version`, `sha256`, `byte_length`, `media_type`, metadata revision и storage receipt.
- Предлагаемые операции begin/upload/finalize/stat/content/export/import; accepted upload не завершён до durable bytes и атомарного metadata commit.
- Metadata содержит source/credit/license refs и privacy class; content read даёт проверяемую длину/bytes. Signed URL ограничен TTL/ролью и не заменяет права на публикацию.
- Ошибки: `HASH_MISMATCH`, `INPUT_CONFLICT`, `ASSET_NOT_FOUND`, `ASSET_INCOMPLETE`, `CONTENT_TOO_LARGE`, `MEDIA_TYPE_REJECTED`, `ASSET_IMMUTABLE`, `STORAGE_FULL`. I12 возможен только внутри object-backend адаптера, клиенты используют C05.

## Состояние и доступ

- A-backend владеет bytes/metadata manifest в отдельном volume; staging выделен и ограничен размером.
- Связь recipe/approval принадлежит state-store; S06 не читает его таблицы, state-store не читает manifest S06 напрямую.
- Producer пишет свой scope; publisher/verifier читает разрешённый snapshot; общего публичного bucket нет.
- Backend/service secrets подключаются отдельно; raw/cookies доступны только соответствующей роли, credentials из source URL редактируются.
- Volume-backend не требует internet; object-backend допускает только выбранный endpoint. Referenced/retained evidence нельзя удалить обычной уборкой.

## Сбои и идемпотентность

- Finalize key/hash возвращает прежний asset; иной hash тем же ключом даёт INPUT_CONFLICT без перезаписи bytes.
- Прерванная загрузка остаётся incomplete и не становится пригодной для approval; частичные bytes не выдаются как завершённый asset.
- Потеря finalize-ответа разрешается stat по operation/upload ID; безопасное возобновление upload документируется отдельно.
- Disk full или metadata failure не дают receipt; восстановление сверяет orphan bytes/manifest с сохранением истории.
- SHA mismatch блокирует потребителя; похожая картинка/новый raw не подставляются под прежний ID, unknown модели/Send не повторяется.

## Конфигурация и эксплуатация

- Закрепить digest/C05 version, backend, named volumes, staging/max upload, MIME allowlist, ACL и retention.
- `/health/live` — процесс; `/health/ready` — backend/metadata и безопасный служебный write/read probe без Recipe.
- CPU/RAM, throughput/concurrency и staging capacity измерить на фото/видео/raw целевой VM; GPU S06 не нужен.
- Persistent volumes резервируются с manifest/checkpoint; tmpfs не содержит единственного evidence.
- Метрики: incomplete/SHA mismatch, latency, space/orphans, retention blockers и backup age; SIGTERM не превращает текущие части в complete.

## Приёмка

- Два конкурентных finalize дают один immutable asset; разные bytes с тем же ключом отвергаются.
- Убийство между bytes/metadata не создаёт после запуска успешный asset без содержимого.
- Проверить traversal, symlink escape, MIME spoof, oversized upload и запрещённое чтение raw другой ролью.
- Недозагруженное фото и SHA mismatch блокируют gate; просмотр asset не создаёт approval.
- Restore в пустой backend сохраняет IDs/versions/bytes/SHA/metadata/ACL и предметные refs; сверить manifest и реальные чтения.

## Замена A → B → A

- A: filesystem backend с атомарным finalize; B: реальный S3-compatible backend через адаптер внутри S06.
- Экспортировать bytes/metadata/ACL, импортировать B с прежними IDs, сверить SHA и переключить только backend/digest S06.
- Неизменные клиенты выполняют настоящие upload/read/refusal и concurrent finalize, включая новые записи B.
- Экспортировать добавления B, восстановить A и сверить refs; internal paths не должны появляться у потребителей.
- B требует настоящего object storage; mock S3, fixture или restart одного image не подтверждает перенос/альтернативу.

## Результат поставки

- Образ C05, schemas/ACL, manifest, export/import/retention инструменты, restore runbook и реальные A/B evidence.
- Сейчас — ТЗ; рабочее хранилище, восстановление и backend switch не реализованы.

