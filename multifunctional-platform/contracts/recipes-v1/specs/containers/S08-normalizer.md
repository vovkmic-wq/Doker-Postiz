# S08 normalizer — Нормализатор рецептов и единиц

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: локальная реализация C07/S08 на контракте 1.3.1 (историческая VM113 acceptance была на 1.2.0); проверки Docker build,
живых C03/C04/S06 и VM113 не завершены. Это не принятие контейнера или профиля.
Профиль: `preparation`. Первый этап: 4. Контракты: C01, C02, C07.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Преобразовывать структурированный оригинал в проверяемый Recipe с метрическими значениями г/кг/мл/л/°C и допустимыми штуками.
- Сохранять исходные единицы/числа, формулу, таблицу/стандарт, округление и привязку каждого значения к ингредиенту или шагу.
- Не угадывать массу из объёма: требуются версия стандарта cup/spoon и доказанная плотность конкретного продукта/состояния.
- Не менять количество порций, продукты, пропорции или порядок приготовления молча; неоднозначность передавать редактору.
- Нормализатор не переводчик, не проверяющий безопасности и не владелец approval; валидная арифметика не даёт ready.

## Переиспользование

- Основа использует только закреплённую базу/исходники 0.15.28. Контрактный
  HTTPX клиент и C05 adapter повторно используют уже имеющиеся profile-модули;
  точные file hashes зафиксированы в `docs/reuse-manifest.json`.
- C07 Decimal нормализатор, S08 claim orchestration и runtime entrypoint — новые
  слои: ни один существующий 0.15.28 модуль не реализует рецептурные unit rules,
  workflow binding и интеграцию C03/C04 по recipes-v1.
- Кулинарная схема, unit standards, density registry и conversion map требуют
  отдельной валидации; текущие правила не выводят плотность из объёма.
- Работник использует C03/C04 и C05 через закреплённые HTTP contracts; не читает
  таблицы другого сервиса и не обращается к сайтам, моделям или transports.

## Контракт подключения

Для независимой разработки использовать запись S08 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Типы задач C04 для этой роли — normalize.

## Вход и выход

- C01 задаёт IDs/hash/policy/claim; C07-вход: C02 Recipe EN, source unit standard, conversion registry version и rounding policy.
- Выход: новая immutable revision Recipe, `conversion_map`, замечания и статус ambiguity; исходные поля не перезаписываются.
- Запись map содержит field/ingredient ID, original value/unit, target value/unit, formula, factor/density evidence, precision и provenance.
- Например, 350 °F даёт метрическую температуру по сохранённой формуле; 1 cup flour без стандарта/плотности остаётся неоднозначным, не получает произвольные граммы.
- Ошибки: `INVALID_INPUT`, `HASH_MISMATCH`, `STALE_CLAIM`, `UNIT_AMBIGUOUS`, `DENSITY_UNVERIFIED`, `NUMBER_PARSE_FAILED`, `CONVERSION_OUT_OF_RANGE`; `accepted` не результат, unknown чужой операции не повторяется. Native Ixx нет.

## Состояние и доступ

- Recipe/revisions/map/registry versions — state-store; jobs/claims — job-api; deterministic worker не имеет своей предметной БД.
- Сеть — только state-store/job-api/artifact-store; HTTP к сайтам, AI inference
  и transports запрещены.
- Таблицы факторов/стандартов в образе или immutable конфигурации имеют hash; изменение требует новой версии и новых результатов.
- Service credential даёт read snapshot/write normalization result, без approval/Send/изменения source rights.
- Постоянные данные не находятся в writable image layer; временный расчётный кэш полностью восстанавливается из входа.

## Сбои и идемпотентность

- Чистое вычисление можно повторить по прежнему input/config hash после доказанного отсутствия внешнего эффекта; это исключение не распространяется на модели/Send.
- Результат фиксируется CAS с действующим claim; старый claim и изменившаяся Recipe revision блокируют commit.
- Прежний key/hash возвращает прежний result; новые таблицы факторов под старым ключом дают INPUT_CONFLICT.
- Невалидный диапазон, fraction/decimal ambiguity и неизвестный стандарт возвращают замечания без подстановки значения.
- Критичные исходные поля/конверсия не теряются при рестарте; новая версия registry не переоценивает автоматически исторический recipe.
- C03 command ID детерминирован от job/operation/input/workflow. Перед новой
  записью и после потерянного ACK worker проверяет `state.inspect_command`;
  при `applied` восстанавливает тот же C07 output из C05, не пересчитывая и не
  повторяя C03 write.
- S08 журналирует request ID перед `jobs.claim` в отдельном named volume.
  После неизвестного ответа повторяется только тот же C04 handshake; при
  `finishing` worker сверяет состояние через `jobs.inspect` и не повторяет
  `jobs.complete`.

## Конфигурация и эксплуатация

- Закрепить image digest, C07/schema versions, Decimal precision, unit/density registries/hashes и per-field tolerances.
- `/health/live` — процесс; текущий `/health/ready` делает read-only проверки C03/C04 через `state.inspect_command` и `jobs.inspect` и fail-closed при ошибке. Конфигурационные hashes и эталонный чистый self-check пока не реализованы, поэтому этот endpoint не является полной readiness-приёмкой.
- CPU/RAM, batch size и время расчёта измерить на целевой VM с большими рецептами; GPU не нужен.
- Нет собственной предметной БД. Отдельный volume содержит только стабильный
  C04 claim request ID; immutable rules/result assets принадлежат S06 и входят
  в его backup manifest. Расчётный кэш можно удалить.
- Метрики: normalized/ambiguous/out-of-range, missing density, revision conflict; SIGTERM не фиксирует частичный conversion map.
- `profiles/Dockerfile.normalizer` использует базовый tag 0.15.28; Compose
  требует задать `EDITORIAL_BASE`, но сам не проверяет его digest/ID. До сборки
  оператор обязан сверить точный локальный image ID с манифестом. Токен и доверенный C05 public key
  подключаются только как secret files. Отдельный claim volume сохраняет
  стабильный C04 request ID.
- Compose ожидает заранее созданную internal network только для S03/S04/S06.
  Текущая проверка `compose config` не доказывает сетевую изоляцию, image build,
  readiness endpoint или живой сервисный доступ. Docker daemon не запущен;
  VM113 SSH сейчас недоступен.

## Приёмка

- Эталоны включают fractions, decimal separators, °F/°C, ounces mass/fluid и разные стандарты чашек/ложек.
- Неизвестная плотность, диапазон температуры и неоднозначные units блокируют automatic eligibility без арифметических догадок.
- Проверить сохранность порций/пропорций и каждой quantity/step mapping с допусками округления, согласованными до реализации.
- Два workers одной revision дают один result; старый token и changed input отклоняются.
- Перезапуск/повтор чистого задания даёт эквивалентный map, не создаёт новый approval и не трогает unknown чужой операции.

## Замена A → B → A

- A: Decimal-реализация таблиц преобразования; B: независимая реализация на рациональных дробях с тем же C07 и registry semantics.
- На настоящем Recipe corpus сравнить численные допуски, provenance/formula и одинаковые отказы при неоднозначности.
- Переключить image normalizer без изменения соседей; на B обработать новые jobs, затем вернуть A.
- Сохранить implementation/registry version каждого map; старые результаты не переписывать и model jobs не перезапускать.
- B ещё не реализован; второй вызов одной функции или fixture без независимого вычислителя не доказывают замену.

## Результат поставки

- Готовы локальный C07 compute, C05 rules/result persistence, S08 C03 commit +
  outbox и C04 completion/recovery, runnable entrypoint, Dockerfile/Compose
  skeleton, локальный health endpoint и read-only C03/C04 readiness probe.
  Profiles suite: 159 passed, 6 PostgreSQL tests skipped without
  isolated DSNs; S08 contract package and Compose configuration validate locally.
- Ещё обязательны Docker image/runtime, доступ к живым C03/C04/S06 на
  изолированной VM, PostgreSQL/backup, полная readiness-проверка с hash/self-check, конкурентные claims,
  recipe corpus, плотности/права и A→B→A. Арифметическая корректность не делает
  рецепт готовым к допуску или публикации.

