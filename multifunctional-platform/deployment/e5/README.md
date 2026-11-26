# E5: проверка S08 normalizer на VM113

Дата проверки: 26 ноября 2026, Europe/Moscow. Это изолированный build/smoke,
не запуск production и не завершение E5.

## Стенд и исходник

- Proxmox read-only status: VM112 `stopped`; VM113 `running`, 12 GiB RAM.
- Отдельный VM113 том 50 GiB смонтирован в `/srv/max-postiz-e1`; после подготовки
  исходника оставалось около 47 GiB. Docker data root —
  `/srv/editorial-containers/docker` на отдельном 160 GiB томе, около 98 GiB
  свободно. Корневая ФС VM занята на 96%, поэтому крупные данные туда не писались.
- VM113 не имеет гостевого LAN IPv4. Доступ шёл через Proxmox QEMU guest agent;
  сетевые интерфейсы и маршруты не изменялись.
- Проверенный исходник: ветка `codex/multifunctional-platform-e0`, commit
  `6c101d6`. На стенд переданы только 106 отслеживаемых файлов профилей и
  `recipes-v1` integration contracts. SHA-256 сжатого архива:
  `fda5a2b0a18c184a6379c1ee1f5cd7e5b56495d55330ba52938793bc272b8667`.
- Базовый образ `max-postiz-editorial-e1:0.15.28` проверен по image ID
  `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.

## Фактический прогон

`build_vm113_normalizer.sh` собирает из локального кэша с `--network=none` и
`--pull=false`. На VM113 image
`max-postiz-recipe-normalizer-e5:0.15.28-6c101d6` собран с ID
`sha256:e771a320e23aa72fb15340280556d78a89e3dd9e29efdb95b7278a86def81a5f`.

`run_vm113_normalizer_smoke.sh` сверяет этот ID и запускает одноразовый
контейнер без сети, с read-only root, без capabilities, с `no-new-privileges`,
лимитами 768 MiB RAM/1 CPU и UID 10001. Скрипт проверяет package/version
0.15.28, запускает C07 через C05 `VolumeAssetStore` на синтетическом рецепте,
проверяет четыре порции, удвоенное количество ингредиента, одну следующую
ревизию и точный numerator/denominator в conversion map. Временный C05 store
находится только в tmpfs.

Результат внутри контейнера:

```text
package=0.15.28 C07_C05=passed revision=2 servings=4 serving_map=exact
```

## Границы доказательства

Это доказывает build и изолированный запуск одного S08-образа на VM113 с базой
0.15.28. Оно не доказывает полный Compose, подключение к живым S03/S04/S06,
PostgreSQL claims/CAS, автоматическое восстановление, перевод или публикацию.
Проверка не использовала внешнюю сеть и не отправляла публикаций. Существующие
host-службы VM113 не перезапускались; VM112 и рабочие серверы не менялись.

## Повторная read-only инвентаризация VM113

26 ноября 2026, Europe/Moscow: через Proxmox/QGA повторно сверены `qm list`,
`docker ps -a`, `docker image ls` и свободное место. VM112 `stopped`, VM113
`running` с 12 GiB RAM; контейнеров сейчас в состоянии `Up` нет. Среди локальных
образов есть проверенные E1, S08, E3 profile API, E2 recovery/model images и
PostgreSQL 16.15, но отдельных S03/S04/S06 Recept service images нет. Docker
data root имеет 98 GiB свободно; системный root раздел VM — 5.3 GiB свободно.
Поэтому следующий integration acceptance требует сначала собрать/подключить
реальные C03/C04/S06 service entrypoints на разрешённой базе 0.15.28; запускать
его на mocks нельзя. Эта инвентаризация read-only и не меняла контейнеры,
системные службы, сети, VM или данные.

## S06 HTTP acceptance attempt

Предварительный image `max-postiz-artifact-store-e5:0.15.28-df02dd0` собран
на VM113 с exact base ID выше. Health/readiness внутри контейнера проходили;
тестовая сеть была Docker `internal`, наружные порты не публиковались. S08
client контейнер подключался только к этому S06 и выполнил read-only readiness.

Первая write-цепочка C05 `begin` вернула S08 `REMOTE_WRITE_OUTCOME_UNKNOWN`.
Повтора begin, chunk, finalize или pin не делали. Сверка S06 `inspect-upload`
для exact deterministic operation показала `state=staging`, `next_offset=0`;
отдельное чтение SQLite только в `mode=ro&immutable=1` подтвердило `assets=0`.
Staging row, test volume, завершённые контейнеры и отчёты сохранены.
Причина контракта найдена в timestamp: backend выдавал `+00:00`, pinned schema
требует UTC `Z`. Код исправлен и контрактные локальные тесты проходят. Этот
предварительный image не является принятым S06; требуется rebuild исправленного
источника и новая сквозная проверка с новым изолированным volume/operation.
VM112 всё время оставалась `stopped`; внешних отправок не было.
