# E1. Проверка образа редакции

> **Scope and authorization:** this directory documents an isolated eight-service
> E1 candidate and historical VM113 test procedures. The runtime commands below,
> including `build`, `run`, `up`, and `down`, record prior tests only; they are
> not current authorization to execute them. The current NEWS RU offline merge is
> the separate 18-default-service E8 candidate in
> [E8 README](../e8/README.md) and
> [canonical manifest](../e8/a22n-canonical-input-manifest.json). Its manifest
> remains `incomplete`; only synthetic offline `docker compose config` checks are
> currently in scope.

## Isolated eight-service E1 offline candidate — not the selected E8 merge

`compose.postiz-runtime.yaml` plus `compose.editorial-runtime.yaml` are separate
offline E1 candidate inputs. Together they render eight services: two
per-instance PostgreSQL services, Redis, Elasticsearch, Temporal, Postiz,
`editorial-api`, and
`editorial-integration`. The API uses the checked 0.15.28 `editorial-agent
serve --api-only` entrypoint. The integration role runs the small
[`prepare_worker.py`](prepare_worker.py) adapter against the already installed
0.15.28 `ReserveServerCycle`; it performs preparation only and has no API,
dispatch, Postiz sender, or browser loop. It is not the test `integration.py`
runner and does not provide the separate `profile-api` endpoints.

The API and Postiz share only the project-scoped internal `fixture` bridge; the
API alias satisfies the existing fixed `host.docker.internal:8092/internal/editorial`
route. The UI/API/database/model ports are not published. Registration is
closed and the test-only `NOT_SECURED` setting is absent. Project data, both
databases, Elasticsearch data, and uploads use instance-scoped named volumes.
`editorial-db` is isolated from `postiz-db`. A reviewed one-shot schema
migration/bootstrap step is not yet part of this Compose pair; do not start the
API or worker until that step and restore policy are accepted. Never point either
database at `fixture-db`, reuse a shared profile DB, or use trust authentication.
Only the Postiz service image is fixed to the recorded 2.25.1 digest. That pin
does not pin the other seven service images or establish full-stack acceptance.
Other image variables are explicitly candidate placeholders: Compose does not
validate SHA digests or receipt approval. The offline-only
[`runtime_preflight.py`](runtime_preflight.py) verifies the exact eight-service
merged JSON, both source Compose hashes, independent root-owned read-only trust
pins, and signed per-image approval receipts before it can perform read-only
`docker image inspect` calls. It does not create, build, pull, or start
containers, and its result is informational rather than execution authority.
The fixed `/usr/bin/docker` executable must also match its independently pinned
SHA-256 before inspection; ambient Docker/Compose environment is not inherited.
The production pins and eight approved receipts are absent; placeholders and
missing evidence fail closed before any Docker call. This does not accept or
authorize the E1 candidate.

This module exposes a Python library function, `runtime_preflight(...)`; it
does not provide a CLI or a trusted artifact collector. The caller supplies
the exact source/rendered Compose bytes and per-service receipt bytes. A future
controlled acceptance driver must collect and bind those bytes to the selected
target before invoking the function. The informational result checks local
image IDs only and does not prove that caller-supplied bytes are the deployed
Compose or that the local Docker daemon is the intended target. No such driver
or production invocation is currently accepted.

Validate the merged Compose offline with synthetic environment values only:

```sh
docker compose --env-file <ignored-synthetic-env> \
  --project-name e1-offline-check \
  -f compose.postiz-runtime.yaml -f compose.editorial-runtime.yaml \
  config --format json
```

This command renders configuration only. It does not create containers. Current
offline tests confirm the eight-service inventory, private network, exact
Postiz-to-API route, no published ports, and exclusion of fixture services.
The checked-in A22 manifest remains incomplete: image pins/receipts for every
input, a fully reviewed service/security lock, separate `profile-api` integration,
database/backup policy, and live capacity/restore acceptance are still open.
No model gateway service or verified model route exists in these Compose files;
model inference is not accepted. Database passwords and internal keys currently
enter Compose through environment substitutions. The ignored env file and its
parent directory need restrictive host ACLs and must never enter logs; this is
not Docker secret-file delivery and blocks production use until `_FILE`
credentials or an equivalent reviewed secret mount is supported.

The worker calls the real `ReserveServerCycle.prepare_once()` entrypoint only.
It must not call `run_once()`, `_schedule()` or `HourlyArticleCycle.publish()`.
An offline regression instruments the real class and fails if any of those
publication-path methods run; this is source-level isolation, not live
acceptance.
These Compose files are not an executable production acceptance record. Existing
`compose.yaml`, `compose.integration.yaml`, `compose.postiz.yaml` and the historic
integration instructions below remain the wheel-check/test path.

Первый шаг E1 устанавливает только проверенный wheel приложения 0.15.28 поверх
уже проверенного immutable runtime image. Compose запускает только справку штатного
CLI. Для проверки используется контейнер без сети, с файловой системой только для
чтения и UID 10001. Исходники приложения из более ранних версий не используются.

На VM113 контекст сборки размещён в `/srv/max-postiz-e1/wheel-check`.
Том смонтирован вручную. После перезапуска сначала подтвердить монтирование
через `findmnt`, чтобы случайно не писать на корневой диск.

Для воспроизведения поместить только wheel
`max_postiz_agent-0.15.28-py3-none-any.whl` в каталог `wheel/` рядом с Dockerfile.
Dockerfile проверяет встроенный SHA-256
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`, затем
устанавливает wheel без сети и повторно проверяет package metadata. Использовать
только ранее проверенный
runtime image с exact package 0.15.28:
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.
Перед запуском сверить его наличие через `docker image inspect`; если digest
отсутствует, остановиться и восстановить утверждённый 0.15.28 runtime image,
без fallback к более старому тегу или исходникам.

```sh
mountpoint -q /srv/max-postiz-e1 || exit 1
docker image inspect sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971 >/dev/null
export EDITORIAL_BASE=sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
docker compose -p maxpostiz-e1 config --quiet
docker compose -p maxpostiz-e1 build
docker compose -p maxpostiz-e1 run --rm --no-deps editorial-wheel-check
```

24 ноября Compose собрал и запустил образ
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.
Проверены хеш wheel, `pip check`, версия 0.15.28, UID 10001 и наличие
`serve --api-only`.

## Интеграционная проверка — historical runbook, no current authorization

На VM113 сценарий размещён в `/srv/max-postiz-e1/integration`.
Файл `compose.yaml` в этом каталоге соответствует
[compose.integration.yaml](compose.integration.yaml). В `inputs/` помещены
[integration.py](integration.py), существующий `scripts/mobile_test_stand.py`
и `deployment/monitor/chromium-seccomp.json`. В `inputs/project/` лежат
`alembic.ini`, `TOPIC.md`, `migrations/`, `schemas/`, `prompts/` и примеры
`app` и `sources` под рабочими именами из проверенного снимка 0.15.28.

```sh
mountpoint -q /srv/max-postiz-e1 || exit 1
cd /srv/max-postiz-e1/integration || exit 1
docker compose -p maxpostiz-e1-integration config --quiet || exit 1
docker compose -p maxpostiz-e1-integration up --pull never -d fixture-db || exit 1
trap 'docker compose -p maxpostiz-e1-integration down' EXIT
docker compose -p maxpostiz-e1-integration run --rm --pull never editorial-integration
```

PostgreSQL использует одноразовое хранилище в tmpfs, внутреннюю сеть и не
публикует порт. Сценарий использует штатное ASGI-приложение через TestClient.
Проверены версия, отказ без авторизации и чтение настроек из тестовой БД.
Реальный `publish_due` проверяет согласование, оформляет попытку и сохраняет
квитанцию. Тест подменяет проверку качества синтетического текста и внешний
транспорт. Chrome с включённым sandbox кликает по локальной странице в
режиме offline. Подтверждено: одна попытка, ноль повторов, сохранение
`unknown`, ноль внешних отправок. Тестовые контейнеры и сеть удалены.

## Раздельный API, обработчик и Postiz — historical runbook, no current authorization

Для этого сценария добавить [compose.postiz.yaml](compose.postiz.yaml) под
именем `postiz.yaml`. В `inputs/max-browser.html` используется неизменённая
HTML-фикстура `browser_page` из `tests/test_browser_publishing.py` в снимке
0.15.28. Для `postiz.env` с правами 0600 сгенерировать отдельные случайные
hex-значения `E1_POSTIZ_DB_PASSWORD`, `E1_POSTIZ_JWT_SECRET`,
`E1_INTERNAL_KEY` и `E1_POSTIZ_OWNER_SECRET`. На стенде переиспользованы
локальные образы Redis `711ce61d9706`, Temporal `2277dbccadde` и
Elasticsearch `59cf58dd31db`. Их локальные теги задать через
`E1_REDIS_IMAGE`, `E1_TEMPORAL_IMAGE` и `E1_ES_IMAGE`.
Для новых запусков закреплён локальный образ нативного Postiz 2.25.1 с адаптером
агента 0.15.28 (`sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9`).
Postiz запускается после двух успешных чтений Temporal в namespace `default`. Первое проверяет сам namespace, второе запрашивает список процессов с лимитом в одну запись. Пустой список допустим. Ошибка чтения индекса блокирует готовность.

```sh
set -eu
mountpoint -q /srv/max-postiz-e1
cd /srv/max-postiz-e1/integration
dc() { docker compose --env-file postiz.env -f compose.yaml -f postiz.yaml -p maxpostiz-e1-native "$@"; }
trap 'dc down --remove-orphans' EXIT
dc config --quiet
dc up --pull never -d --wait postiz-db editorial-api
dc run --rm --no-deps --pull never --entrypoint pnpm postiz exec prisma db push --skip-generate --schema ./libraries/nestjs-libraries/src/database/prisma/schema.prisma
dc up --pull never -d postiz
dc run --rm --no-deps --pull never editorial-integration identity > identity.json
python3 -c 'import json; from pathlib import Path; x=json.loads(Path("identity.json").read_text()); print("E1_OWNER_ID="+x["owner"]); print("E1_ORG_ID="+x["organization"])' >> postiz.env
dc up --pull never -d --force-recreate --no-deps --wait editorial-api postiz
dc run --rm --no-deps --pull never editorial-integration worker
```

На VM113 штатный редакционный ASGI API работал через Uvicorn в отдельном
контейнере. Одноразовый обработчик прошёл HTTP-проверку API, подключился
к настоящему Postiz 0.11.3-schedule-journal и штатным клиентом прочитал пустые
списки интеграций и постов. Для Postiz потребовались явное создание Prisma
схемы и Elasticsearch для Temporal. Тестовый cookie передан только
фиксированному внутреннему хосту Postiz, поскольку образ задаёт домен
из настроек сборки.

Внутри синтетического транспорта вызван штатный `browser_worker.publish` с
текстом точного снимка из очереди. Навигация MAX перехвачена локальной HTML
фикстурой. После reload подтверждена одна запись, повтор того же идентификатора
не создал дубль. Очередь сохранила одну попытку и прежний `unknown`.
Внешних отправок — ноль. Результат браузера записан как тестовая квитанция
без признака живой доставки.

Контроллер Postiz использует разрешённое штатным кодом имя
`host.docker.internal`. В тесте это DNS-псевдоним контейнера API внутри
изолированной сети, без привязки к IP хоста. Команда «Пауза» с cookie
синтетического владельца увеличила ревизию редакции. Повтор команды со
старой ревизией получил 409. Сценарий проверяет управляющий мост Postiz.
Публикационный переход из Postiz в реальный канал в этот сценарий не входит.

## Постоянный цикл и научная подготовка

[test_continuous_fixture.py](test_continuous_fixture.py) использует тест
резерва из снимка 0.15.28, установленный wheel и настоящую PostgreSQL.
Тест подставляет источник, ответы переводчика, независимой проверки,
LanguageTool и Postiz. Штатная точка запуска `server_cli.main serve`
запускает обе фоновые петли через ASGI lifespan. Проверены как минимум
три прохода планировщика, одна подготовка материала, одна запись pending
без попытки отправки и остановка петли при завершении lifespan.
Uvicorn в этой проверке заменён TestClient. Отдельный HTTP API проверен
в предыдущем сценарии в реальном процессе Uvicorn.

Для повторения поместить исходные `tests/`, `scripts/`, конфигурации,
схемы, миграции и промпты из снимка в `inputs/science/project/`, а новый
тест в его `tests/test_e1_continuous_fixture.py`. В `inputs/science/libs/`
поместить тестовые зависимости из зафиксированного окружения. Сценарий
на VM113 использовал pytest 9.1.1. Путь Alembic для установленного wheel
явно подключается из снимка. Из подготовленного изолированного проекта:

```sh
dc run --rm --no-deps --pull never \
  -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  -e PYTHONPATH=/inputs/science/libs:/inputs/science/project \
  -e TEST_DATABASE_URL=postgresql+psycopg://mobile_test@fixture-db:5432/editorial_mobile_fixture \
  -v "$PWD/inputs/science/project/migrations:/opt/venv/lib/python3.12/migrations:ro" \
  -v "$PWD/inputs/science/project/alembic.ini:/opt/venv/lib/python3.12/alembic.ini:ro" \
  --entrypoint /opt/venv/bin/python editorial-integration -m pytest -q -p no:cacheprovider \
  /inputs/science/project/tests/test_e1_continuous_fixture.py \
  /inputs/science/project/tests/test_hourly_reserve_controller.py::test_postgres_inflight_models_and_dispatch_use_independent_claims \
  /inputs/science/project/tests/test_hourly_reserve_controller.py::test_postgres_idle_cycles_do_not_load_full_history
```

Итог прогона на VM113: 3 passed. Подтверждены автономные петли, научная
подготовка и независимость claims подготовки и отправки на PostgreSQL.
Starlette выдала предупреждение об устаревающем TestClient с httpx.

Дополнительно прошли четыре существующих сценария 0.15.28: сохранение источника
и прав без постановки, единственная синтетическая доставка из резерва,
удержание слота при unknown и отсчёт интервала от фактической доставки.
Это покрывает научный сценарий A03 для синтетического E1. Аварийные проверки
SIGKILL и восстановления из A14–A15 остаются для E2. Контейнеры, сеть и
временные учётные данные стенда удалены. VM112 подтвердила статус stopped.
### Локальная проверка E1 на exact 0.15.28 — 26 ноября 2026

В изолированном Windows venv выполнены E1 tests с закреплённым source snapshot
0.15.28 и repository `conftest`: `1 passed, 1 skipped`. Проверка wheel pin прошла.

### Повторная проверка строгого wheel gate — 29 ноября 2026

В изолированном environment 0.15.28 `test_wheel_pin.py` завершился: **7 passed**.
Он закрепляет SHA wheel, проверку module/metadata 0.15.28 и fail-closed allowlist
всех Dockerfile-инструкций и единственной `RUN`-цепочки. Негативные случаи
проверяют `ADD`, lowercase `copy`, BuildKit bind mount, дополнительные параметры
pip, подмену wheel на legacy source и Dockerfile frontend directive. Локальный
wheel совпал с digest
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`. Это
статическая проверка; образ в этом прогоне не собирался.
Непрерывный PostgreSQL fixture пропущен, поскольку `TEST_DATABASE_URL` не задан.
Compose YAML отдельно разобран; Docker Desktop Engine недоступен, поэтому в этом
локальном прогоне build/runtime не запускались. Приведённые выше результаты VM113
остаются историческими и не являются новой проверкой развёртывания.
