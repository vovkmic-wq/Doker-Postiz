# E1. Проверка образа редакции

Первый шаг E1 переиспользует Python-окружение и браузерные зависимости образа
мобильного шлюза. Compose запускает только справку штатного CLI. Для проверки
используется контейнер без сети, с файловой системой только для чтения и UID 10001.

На VM113 контекст сборки размещён в `/srv/max-postiz-e1/wheel-check`.
Том смонтирован вручную. После перезапуска сначала подтвердить монтирование
через `findmnt`, чтобы случайно не писать на корневой диск.

Для воспроизведения поместить проверенный wheel и `SHA256SUMS` в каталог
`wheel/` рядом с Dockerfile. Проверить хеш wheel по
[отчёту E0](../../docs/REUSE_MANIFEST.md). Перед сборкой проверить ID локального
образа `max-postiz-mobile:0.15.22-vm113`. На стенде ожидается
`sha256:2685311ba7675fe275d2608d1bf9a6182c5e9ae15a3d0639d94f54c6aa470de3`.
Затем задать `EDITORIAL_BASE=max-postiz-mobile:0.15.22-vm113` и выполнить:

```sh
mountpoint -q /srv/max-postiz-e1 || exit 1
docker compose -p maxpostiz-e1 config --quiet
docker compose -p maxpostiz-e1 build
docker compose -p maxpostiz-e1 run --rm --no-deps editorial-wheel-check
```

24 ноября Compose собрал и запустил образ
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.
Проверены хеш wheel, `pip check`, версия 0.15.28, UID 10001 и наличие
`serve --api-only`.

## Интеграционная проверка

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

## Раздельный API, обработчик и Postiz

Для этого сценария добавить [compose.postiz.yaml](compose.postiz.yaml) под
именем `postiz.yaml`. В `inputs/max-browser.html` используется неизменённая
HTML-фикстура `browser_page` из `tests/test_browser_publishing.py` в снимке
0.15.28. Для `postiz.env` с правами 0600 сгенерировать отдельные случайные
hex-значения `E1_POSTIZ_DB_PASSWORD`, `E1_POSTIZ_JWT_SECRET`,
`E1_INTERNAL_KEY` и `E1_POSTIZ_OWNER_SECRET`. На стенде переиспользованы
локальные образы Redis `711ce61d9706`, Temporal `2277dbccadde` и
Elasticsearch `59cf58dd31db`. Их локальные теги задать через
`E1_REDIS_IMAGE`, `E1_TEMPORAL_IMAGE` и `E1_ES_IMAGE`.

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
dc run --rm --no-deps --pull never editorial-integration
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

Сценарий проверяет раздельные процессы и чтение Postiz. Подготовка научного
материала, постоянный цикл обработчика и сквозной переход команды из Postiz
через production bridge остаются открытыми пунктами E1.
