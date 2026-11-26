# S14 translation-runtime — Runtime модели перевода

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `ai`. Первый этап: 5. Контракты: C08 через адаптер; native I02.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Исполнять перевод выделенной моделью в контейнере и возвращать exact результат/metadata translator без редакционных решений.
- Исходный кандидат реализации — исправленный MADLAD-400-3B Q4, alias `madlad400-3b-q4k-causal-v2`, contract `madlad400-candle-causal-v2`.
- Проверять worker/weights/tokenizer/config hashes и segmentation/budget compatibility; прежний erroneous backend запрещён.
- Runtime не нормализует рецептурные количества молча, не согласует свой результат, не запускает review/LT и не имеет Send.
- Качество перевода на кулинарном корпусе и совместимость native API оцениваются отдельно; работа научного backend не доказывает готовность новой редакции.

## Переиспользование

- Основа: `deployment/translation/madlad_service.py`, `candle_t5_worker.rs`, `candle-t5-causal-position.patch`, `models.lock.json`.
- Сведения о текущем adapter/preflight — `src/max_postiz_agent/translation.py`, `translation_chunks.py`; container boundary ещё требуется реализовать.
- Systemd/SSH-stdio launcher не считается контейнерной поставкой; загрузка весов, build/entrypoint и health оформляются заново.
- Артефакты модели проверяются по manifest, не только alias; замена alias без worker/weight evidence недопустима.

## Контракт подключения

Для независимой разработки использовать запись S14 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — translation.infer, translation.status.

## Вход и выход

- I02-профиль фиксирует native HTTP либо внутренний worker/stdio протокол выбранного image; адаптер переводит его в C08 без раскрытия backend соседям.
- Вход: operation/segment ID, exact text/prompt hash, source/target language, model profile и budget; runtime не доверяет пользовательскому пути модели.
- Выход: native request ID, raw translation, completion marker/finish reason, model/backend/worker/weights/tokenizer/config и параметры выполнения.
- Full raw/ошибки возвращаются translator, который сохраняет canonical C05 evidence до интерпретации; registration/accepted не completed.
- Native ошибки unsupported model/language/budget/protocol/OOM передаются без подмены; C08-адаптер использует `MODEL_CONTRACT_MISMATCH`, `OUTPUT_TRUNCATED`, `DEPENDENCY_UNAVAILABLE`, `TIMEOUT_UNKNOWN`.

## Состояние и доступ

Обёртка использует C03 для одноразового допуска к нативному шагу и C05 для неизменяемого raw evidence. Сетевые полномочия указаны в карте роли.

- Read-only model weights/tokenizer/config — отдельный named volume или проверяемый immutable image layer; provenance включает SHA и источник.
- Native in-flight journal при необходимости — persistent volume с export/backup, не эфемерная память; canonical recipe/raw принадлежат вызывающему сервису.
- Вход только translator; исходящий интернет в штатном inference запрещён, model download выполняется отдельной контролируемой подготовкой.
- Нет SQL/service-role approval, MAX/Telegram tokens, browser cookies, исходных checkout/volumes других редакций и Docker socket.
- Временный cache ограничен; pin weights и runtime отдельно, лицензия/доступ модели фиксируются до комплектования образа.

## Сбои и идемпотентность

- Translator фиксирует durable claim до submission; runtime сохраняет доступный native ID и не маскирует повторную операцию как старый результат.
- Если native API не имеет доказанной idempotency/status, обрыв после начала остаётся unknown; повтор inference не разрешается.
- OOM/worker exit после принятия отличать от доказанной ошибки до запуска; новые segment IDs не обходят неизвестный исход.
- Потерянный claim на стороне translator блокирует принятие позднего результата; runtime не присваивает новый business ownership.
- Рестарт/image switch не очищают journal и не возвращают running в pending; late completion сверяется по исходной операции.

## Конфигурация и эксплуатация

- Закрепить image digest, compiler/worker build hash, weights/tokenizer/config SHA, alias/native contract, concurrency, threads и token/segment budgets.
- Native health — живой worker; ready — загруженная модель, manifest match и совместимые capabilities, а не просто открытый порт.
- CPU/RAM/GPU/VRAM, время cold load и throughput измерить на целевом оборудовании; GPU выбирается явно, CPU-вариант также документируется.
- Volumes weights/cache/journal именуются отдельно; SIGTERM прекращает intake и сохраняет in-flight status без автоматического повтора.
- Метрики: load time, tokens/segments latency, memory/OOM, native failures/unknown, manifest mismatch; приватный полный текст не печатается в обычный log.

## Приёмка

- Неверный worker/weights/tokenizer/config hash, старый backend contract и неподдерживаемый alias делают ready false.
- Реальные переводы кулинарного корпуса сохраняют полный вывод/finish reason; обрезка и повреждение протокола обнаруживаются.
- Убить worker или оборвать связь после начала: операция остаётся unknown, translator не вызывает запасную модель.
- Одновременные запросы проверяют isolation/budget и native IDs; повтор ключа не считается idempotent без доказанной поддержки.
- Проверить чистый запуск с read-only weights и отсутствием internet/SQL/Send; benchmark/model quality фиксируются отдельно от API совместимости.

## Замена A → B → A

- A: исправленный Candle/MADLAD; B: настоящий runtime Hy-MT2-7B с адаптером I02/C08 внутри заменяемого блока.
- До выбора B закрепить собственные weights/tokenizer/config и проверить кулинарное качество по прежней рубрике; качества прежнего научного Hy недостаточно.
- Изолировать unknown A, переключить только translation-runtime image/config, выполнить реальные новые переводы через неизменный translator.
- Вернуть A на новых jobs, сохранив raw/model metadata всех B результатов; unknown и старые отказы не пересчитываются.
- B/обратимость ещё требуют реализации и ресурсной оценки; fixture, restart MADLAD или смена одного alias не доказывают реальную модель B.

## Результат поставки

- Собираемый pinned image, model/build manifest, native protocol adapter, volumes/health, ресурсный benchmark, кулинарная оценка и реальные A/B evidence.
- Сейчас — ТЗ; контейнерный MADLAD/Hy, их ресурсы и качество в новом конвейере не подтверждены.

