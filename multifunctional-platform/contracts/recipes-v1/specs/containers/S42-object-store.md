# S42 — Подключаемое объектное хранилище

Дата: 2026-11-06, Europe/Moscow. Версия ТЗ: 1.2.
Статус: требования к будущей реализации; bucket/backend не создаются.
Сервис: `object-store`; профиль: `storage-optional`; первый этап: 6; тип: `service`.
Контракты: C05, I12. Штатные зависимости отсутствуют; единственный прикладной клиент — `artifact-store`.
Основания: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [контракты](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Предоставлять дополнительный backend bytes для оригиналов/производных фото, оригинального видео и evidence.
- Хранилище необязательно: базовая реализация C05 может работать на отдельном volume без S42.
- Объектный backend не определяет права публикации, готовность рецепта или approval медиа.
- Все работники используют asset ID через artifact-store; bucket/key и credentials им не выдаются.

## Переиспользование

- Сохранить текущие проверки SHA/MIME/размеров и файловые артефакты, вынеся backend за адаптер AssetStore.
- Переносить оригинал и все используемые версии без подмены bytes при прежнем asset ID/SHA.
- Текущий `STORAGE_PROVIDER=local` Postiz не переключается на S42 автоматически; uploads имеют отдельного владельца.
- Выбрать реальную S3-совместимую реализацию и лицензию до поставки; сам профиль не требует внешнего облака.

## Контракт подключения

Для независимой разработки использовать запись S42 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- I12: native S3-compatible object protocol через adapter artifact-store: PUT/GET/HEAD и нужные multipart операции.
- Зафиксировать signing, region/path-style, version IDs, range reads, metadata, errors и consistency semantics.
- C05 сохраняет стабильные asset ID/version/SHA и export/import вне зависимости от bucket/key backend.
- Выходы: durable object/version receipt и проверяемые bytes; native ETag не считается SHA-256 содержимого.
- LIST/DELETE/abort multipart доступны только требуемой maintenance роли; временная ссылка имеет срок и scope.

## Состояние и доступ

- Objects, versions и backend config имеют отдельное persistent storage; asset mapping принадлежит artifact-store.
- Сохранять provenance, rights/credit и связи media revision → object version → bytes/SHA при экспорте.
- Private buckets по умолчанию, отдельные least-privilege роли read/write/backup; публичные ACL запрещены.
- Ключи, signed URLs и приватные копии — encrypted ignored local с ACL; ciphertext тоже имеет inventory/hashes.

## Сбои и идемпотентность

- Повтор PUT с прежними operation/hash сверяет object/version/SHA; иной input под прежним asset ID отклоняется.
- Timeout после multipart complete требует HEAD/GET/integrity сверки, не нового логического asset или удаления.
- Несогласованный объект остаётся quarantined/uncommitted; snapshot не допускается к публикации до проверки bytes.
- Garbage collection учитывает references/retention/tombstones и backup watermark; unknown не удаляется для cleanup.

## Конфигурация и эксплуатация

- Профиль `storage-optional` включается явно; endpoint/bucket, signing и digest задаются без привязки клиентов к путям.
- S3 endpoint только во внутренней сети либо через отдельную утверждённую защищённую связь.
- Readiness проверяет нужные capabilities и isolated probe prefix; liveness не изменяет реальные assets.
- Метрики: storage/quota, latency, multipart age, checksum failures, orphan candidates и backup inventory lag.
- Lifecycle не удаляет referenced versions; encryption/retention и resources выбираются по правам и объёму медиа.

## Приёмка

- Настоящий artifact-store клиент записывает фото/оригинальное видео, читает full/range bytes и сверяет SHA.
- Проверить повреждённый объект, access denied, неверную подпись, повтор операции и потерю ответа после complete.
- Publisher через C05 получает те же bytes по asset ID, без S3 credentials и знания bucket/key.
- Restore в пустой изолированный backend сохраняет asset IDs/versions/SHA, rights и связи с exact snapshot.
- Unknown доставки, claims и hashes редакции остаются прежними после переноса; чтение объекта не подтверждает Send.

## Замена A → B → A

1. На A сохранить object inventory/version IDs, mapping manifest, SHA и согласованный backup watermark.
2. B — другой реальный S3-compatible backend; также проверить volume↔object-store переключение через C05 adapter.
3. Импортировать bytes/metadata с сохранением asset IDs и SHA; повторить настоящие C05/S3 клиентские сценарии.
4. Вернуть A обратным переносом и сверкой новых objects/versions B, оставляя соседний код и config неизменными.
5. Backend version IDs могут отображаться в mapping; канонические IDs/hashes/claims/unknown не переименовываются.

## Результат поставки

- Необязательный контейнер/backend adapter, I12 capability matrix и C05 mapping/export manifest.
- Private access policy, backup/restore/lifecycle runbooks и проверенный перенос volume/object backend.
- Отчёт реальных клиентов A/B/A; доступность объекта не равна правам, качеству медиа или живой доставке.
