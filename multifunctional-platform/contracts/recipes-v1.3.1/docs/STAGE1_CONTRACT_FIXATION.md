# Этап 1. Фиксация пакета подключения v1

Дата: 2026-11-07, Europe/Moscow. Статус: пакет зафиксирован; контрактные испытания выполнены, этап 1 закрыт.

Документ фиксирует состояние пакета подключения v1 на момент передачи исполнителям: автономную проверку, агрегаты SHA и размещение в гостевой ВМ. Спецификации пакета не изменяются; см. [поэтапный план](../IMPLEMENTATION_PLAN.md), этап 1, и [README пакета](../specs/integration/README.md). Требования к ВМ — [GENERAL_TECHNICAL_SPEC.md#dev-vm-01](../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Автономная проверка

Запуск из корня `MAX postiz recept`:

```text
python specs/integration/check_package.py
```

Зависимость: `jsonschema` (Draft 2020-12). Проверка полностью автономна, сеть не требуется.

Результаты одинаковые локально (Windows, Python 3.12.0, jsonschema 4.26.0) и в ВМ 130 (Ubuntu 24.04, Python 3.12.3, jsonschema 4.10.3): exit 0.

| Счётчик | Значение |
| --- | --- |
| roles | 42 |
| schemas | 281 |
| http_operations | 68 |
| task_types | 15 |
| native_bindings | 12 |
| embedded_examples | 39 |
| schema_vectors | 14 |
| hash_vectors | 3 |
| verified_route_edges | 13 |

Производные файлы (`schemas.json`, `openapi.json`, `ROLE_HANDOFFS.json`) актуальны байт-в-байт. Вывод: пакет согласован и воспроизводим на обеих платформах без различий.

## Фиксация SHA

Агрегат пакета считается по алгоритму: имена файлов сортируются по ASCII-байтам, строки `имя:sha256` соединяются с LF, результат хешируется как UTF-8.

| Файл | SHA256 |
| --- | --- |
| CORE_SEMANTICS.md | 8c684a56ea60a3dea125eccd20c9aefa1ddb1f4db7c1ca547db11a9898c5ee03 |
| DELIVERY_SEMANTICS.md | f9e14e23629d1a0c36f28806e494e131033c46550a06dd337a0780118c0c112d |
| NATIVE_INTERFACES.md | b2b98ba7a016d1de0fbaa5873a7677cc67e8b7b0e1413bc0db8f45895c0100a9 |
| PIPELINE.md | 178fef1731eb182a080f105f9cc269ef26e131d5ead139a336a5b84b0931f000 |
| PREPARATION_SEMANTICS.md | 03a4a79c0668dacc30282a6e5a7e72c49a1c286c85259c41b0b9b3905db618e9 |
| README.md | 48ea0bc84d03c319925ec540e980be7bf0c21b6a2fbc988a0a9fd79fc5981047 |
| ROLE_HANDOFFS.json | 4e38ac6333fa7347a05343f7ef67de32675aa6b4f34a19ec7e6c26d915a619c1 |
| check_package.py | d4b0678ee3f5fb9c4bdeb99205f85c1c6405cff238747bcdc027534b9e93f834 |
| core.json | d9fe62678aca75428d0a7f3f8747b34416c38ffe26244e88612a056538913d34 |
| delivery.json | 727ede328a2f3d66cb638419dedeefde488bb270926d553d8b2fae058277ff59 |
| native.json | 154dcf44f9385b7bb29949f8eef7586a9433439b9c70d09a998528a4156a7d90 |
| openapi.json | 79c85838e8be1f3fe2beaffaaccc3e7e086d68967dc2e9f2c3d33d90f4fda859 |
| preparation.json | 915585bad296ac65217b56e7a618c1764ec551c1367bb4bd3a7ffa7c46ba3b43 |
| schemas.json | 50e46dcd3df1a53a322048007e4e23e66cfd4c5a8a310b0bd74864f537b3e291 |
| shared.json | acc5d5bf3186d115f3ddf2816b73c10e0da5d33fb695687e69ce9c55d2825820 |
| vectors.json | a1c0989296e2fe7b787e0fe1d0cad037cf0590e517b9591890e9200443c1bb0c |

- MANIFEST-ASCII: `6a93f8e3af732464e7a9e84ce9a1129120a0ad500e9324e19a288694aea3346f`
- RAWCONCAT-ASCII: `45e8af503a9c0caa82ddf00cee0c26b306240946e246fb799f0e2d47382910db`
- Встроенный `contract_sha256` пакета (поле в `ROLE_HANDOFFS.json`): `7d6970bef71eb45e9b5f8b237ec65cba5dbeb8083972a7e6ebed38626fb76266`. Это собственный заявленный хеш пакета, включая сам файл `ROLE_HANDOFFS.json`, поэтому он не совпадает с агрегатами выше. Используется как есть в заголовках `X-Recept-Contract-SHA256`.

## Размещение в гостевой ВМ

Полный каталог `specs` передан в ВМ 130 (recept-dev) как `/home/recept/contracts/integration-v1/specs/` — проверке нужны `CONTAINER_REGISTRY.json` и спеки S01–S42. `sha256sum` всех 16 файлов на ВМ совпал с локальными значениями из таблицы выше.

## Контрактные испытания (выполнено)

В ВМ 130 создан общий набор контрактных испытаний `/home/recept/contracts/tests/`:
`contract_suite.py`, `run_tests.sh`, `README.md` для исполнителей A и B; отчёты
в `reports/`. Набор только читает пакет `/home/recept/contracts/integration-v1/specs/`,
пакет не изменялся.

| Класс | Состав | Испытаний |
| --- | --- | --- |
| A | позитивные примеры, векторы, производные | 47 |
| B | негативные schema_vectors, hash_vectors, детекция подмены хеша, дубликаты JSON-ключей | 16 |
| C | полномочия (68 операций), route-edge, task_chain, права claim/complete, outbox, изоляция S27 от Send | 123 |
| D | обязательные заголовки `X-Recept-Contract: 1` и `X-Recept-Contract-SHA256` (digest `7d6970be...7266`) | 7 |
| E | ErrorBody, коды ошибок пакета, retry не является recovery, статусная модель, определения C01–C14, семантика исходов external-операций | 71 |

Полный прогон: 264/264 испытаний пройдено, 0 упавших — отчёт
`reports/20261107T200134.json`. Негативная верификация: на испорченной копии
пакета набор даёт `PACKAGE_BROKEN` (exit 2), ложного PASS нет. Набор обязателен
и неизменяем для реализаций A и B.

## Критерий завершения этапа 1

- Схемы и примеры согласованы — выполнено (автономная проверка, см. выше).
- Невалидные входы отклоняются — выполнено (класс B).
- Правила ошибок и идемпотентности однозначны — выполнено (класс E).
- Общий набор проверок A/B создан и выполнен — выполнено.

Итог: этап 1 закрыт.
