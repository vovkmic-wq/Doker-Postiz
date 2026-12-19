# S09 translator — Сервис перевода

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `preparation`. Первый этап: 5. Контракты: C01, C02, C05, C08.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Переводить структурированный полный Recipe EN на русский через отдельный translation-runtime с сохранением field/step mapping.
- Первая модель — исправленный MADLAD-400-3B Q4 с alias `madlad400-3b-q4k-causal-v2` после кулинарной оценки и проверки backend artifacts.
- Не заменять перевод кулинарным сочинением: ингредиенты, порции, отрицания, шаги и значения остаются связанными с оригиналом/картой пересчётов.
- Не выполнять независимую самопроверку, approval, назначение слота и Send; перевод является кандидатом для reviewer.
- Изменение модели действует на новые jobs и не снимает исторический отказ или unknown.

## Переиспользование

- Основа: `src/max_postiz_agent/translation.py`, `translation_chunks.py`, `deployment/translation/`.
- Сохранить preflight, сегментацию, полноту и provenance backend; numeric gate адаптировать к проверенной C07 conversion map.
- Alias/model details скрыть внутри адаптера C08, но сохранять их в evidence; старый erroneous backend запрещён.
- Наличие DedicatedTranslator не означает готовый сетевой сервис; новые Recipe mappings, API и ACL реализуются отдельно.

## Контракт подключения

Для независимой разработки использовать запись S09 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Типы задач C04 для этой роли — translate.

## Вход и выход

- C01: version/job/operation/recipe/trace/hash/policy/payload; C08-вход: immutable C02 EN, source/target language, conversion map refs, prompt/model profile и claim.
- До inference проверить весь объём, budget/segmentation plan и hashes всех частей; каждой native операции дать устойчивый parent/segment ID.
- C08-выход: Recipe RU, field/step alignment, completeness report, backend/model/worker/weights/tokenizer/config hashes и native receipts.
- C05 сохраняет exact prompts/EN/native raw/ошибки до интерпретации; результат ссылается на asset IDs/version/SHA, не paths.
- Различать accepted/running/succeeded/rejected/failed_known/unknown. Ошибки `HASH_MISMATCH`, `STALE_CLAIM`, `MODEL_CONTRACT_MISMATCH`, `OUTPUT_TRUNCATED`, `FIELD_ALIGNMENT_FAILED`, `TIMEOUT_UNKNOWN`; native I02 скрыт translation-runtime.

## Состояние и доступ

- Canonical revisions/provenance — state-store; job/segment claims — job-api; prompts/raw — artifact-store; веса — translation-runtime.
- Сеть: state-store/job-api/artifact-store/translation-runtime; переводчик не обращается к SQL, public models и transports.
- Service secrets ограничены read original/write translation/evidence; нет editor/approval роли и credentials площадок.
- Промпты хранятся в `prompts/` исходного проекта, версия/hash фиксируются; приватный пользовательский текст не становится инструкцией runtime.
- Writable tmpfs ограничен; canonical output не зависит от image layer, локального кэша и памяти worker.

## Сбои и идемпотентность

- До каждого inference фиксировать durable operation/claim/input hash; прежний key возвращает прежнее состояние, другой input конфликтует.
- Потеря ответа после начала модели даёт unknown; нельзя перевести заново, сменить модель или разбить часть под новыми ключами для обхода.
- Неполная/обрезанная часть не собирается как успех; остальные сегменты и исходные ответы сохраняются без подмены.
- Потерянный claim блокирует commit новой revision; поздний raw можно приложить к исходной операции для сверки, не автоматически принять.
- Содержательный отказ неизменённого кандидата не пересэмплируется; исправления выполняет другая роль с новым входом и новым review.

## Конфигурация и эксплуатация

- Закрепить digest, C08/schema, prompt hash, backend contract `madlad400-candle-causal-v2`, segmentation и полный model manifest.
- `/health/live` — процесс; `/health/ready` — C03/C04/C05, runtime capabilities/artifact hashes и совместимый budget без скрытого inference.
- CPU/RAM/concurrency самого адаптера и throughput всей цепочки измерить на целевой VM; GPU используется только явно выбранным runtime.
- Постоянные тексты/raw — внешние владельцы; tmpfs и временные upload buffers ограничены; образ/модель не получают SQL volume.
- Метрики: segments/completeness, native latency, truncation, unknown, stale claim; SIGTERM не повторяет отправленный модели запрос.

## Приёмка

- Кулинарный корпус покрывает длинные шаги, fractions, единицы, порции, температуры, время, отрицания и одинаковые продукты в разных местах.
- Пропущенный ингредиент/шаг, обрезанный raw, неверная field mapping и неподтверждённые hashes не дают succeeded полного перевода.
- Прервать связь после начала inference: одна native операция остаётся unknown, следующая модель/повтор не запускаются.
- Два workers одного job не создают два inference; stale claim и изменение input под прежним ключом отклоняются.
- Проверить durable raw до parsing и запрет переводчику создавать approval; passed review и delivery пока отсутствуют.

## Замена A → B → A

- A: C08-адаптер существующего DedicatedTranslator; B: самостоятельный schema-first адаптер полей Recipe к тому же реальному runtime.
- Сохранить сегментные operations, raw и unknown; выполнить новые настоящие переводы на B при неизменных C03/C04/C05/runtime.
- Проверить полноту, field mappings, числа/units и evidence; дословное совпадение разных сегментаций не подменяет независимую оценку качества.
- Вернуть A на новых заданиях, не пересчитывая результаты B и не повторяя unknown; соседи и их образы неизменны.
- B ещё не реализован; другая модель отдельно испытывается по S14, fixtures/restart не доказывают смену адаптера или модели.

## Результат поставки

- Образ C08, Recipe mappings, prompts/manifest, corpus и отчёты контрактов, кулинарного качества, отказов и настоящего A/B.
- Сейчас — ТЗ; новая кулинарная модельная цепочка и качество реального перевода не подтверждены.

