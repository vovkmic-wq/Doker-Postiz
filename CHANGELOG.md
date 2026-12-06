## 1.0.1037 — 2026-12-05, Europe/Moscow

- Исправлена Linux-only synthetic path-swap фикстура внешнего observer: helper запускается с относительным путём внутри временного guest root; production guard не менялся.
- Проверка: на VM102 полный выбранный E8 Linux subset — 259 passed / 0 failed / 0 skipped; независимый reviewer PASS. Полный `scripts/check.py` — passed, 8,470 passed / 216 skipped / 0 failed; `data/check-runs/20261204T195236Z-cf323950/report.json`. VM102 оставлена без контейнеров; PostgreSQL gate не запускался. A22-N/VM113/production не приняты.

## 1.0.1036 — 2026-12-04, Europe/Moscow

- Синхронизирована инфраструктурная документация LAN NTP: OMV endpoint `.143:123/UDP`, Compose/chrony параметры и upstreams, сообщённые результаты PVE и сетевых VM, обязательные отдельные preflight-квитанции перед D12/A22-N и изолированное предложение для VM113.
- Проверка: сверены актуальные `ntp_preflight.py` target policies и существующие `test_ntp_preflight.py`; `git diff --check`. Конфигурацию серверов/VM не менял, живую сеть повторно не проверял.

## 1.0.1035 — 2026-12-04, Europe/Moscow

- Удалена лишняя конечная пустая строка из нового тестового файла A22 reconciliation, которую выявил staged `git diff --check`.
- Проверка: `test_a22n_create_reconciliation.py` — 41 passed; staged diff-check повторяется перед commit. Agent остаётся 0.15.28.

## 1.0.1034 — 2026-12-04, Europe/Moscow

- Добавлен свежий idle baseline Inspur VM102 из read-only QGA: 32,933,019,648 B MemAvailable, swap 0, PSI 0.00, 22,767,202,304 B свободно на test volume, Docker/containerd active, containers 0. Отдельно указано, что OOM counters не снимались и нагрузочная capacity не доказана.
- Проверка: прочитаны QGA `free -b`, `/proc/pressure/memory`, `df`, `docker ps -aq` и service state; изменений VM не было. `git diff --check` выполнен после записи.

## 1.0.1033 — 2026-12-04, Europe/Moscow

- Добавлен свежий read-only аудит Proxmox target: на Inspur `.69` VM102 running и VM113 отсутствует; SSH authentication к PVE `.142` отклонена, актуальный статус VM113/112 не подтверждён. Техническое задание повышено до 1.0.14, implementation prompt — до 1.0.20; документы запрещают подменять A22-N цель VM102.
- Проверка: strict-host-key SSH привязан к Wi-Fi, вывод PVE/QM прочитан; без изменений узла. `git diff --check` выполнен после документации.

## 1.0.1032 — 2026-12-04, Europe/Moscow

- Уточнено описание E8 create executor: durable marker helper реализован и проверяется unit-тестами, но текущий `execute_create_only()` fail-closed выходит на Compose/socket binding до helper, consume или runner.
- Проверка: независимое code review выявило расхождение README; сверены фактический control flow и существующие executor tests, затем выполнен `git diff --check`. Runtime marker, Docker и VM не затрагивались.

## 1.0.1031 — 2026-12-04, Europe/Moscow

- Устранено устаревшее утверждение в техническом задании, что полный `scripts/check.py` после synthetic Compose replay ещё не выполнялся. Зафиксирован последующий успешный отчёт `data/check-runs/20261204T174252Z-ee7a0591` с его ограничениями.
- Проверка: целевое чтение отчёта подтвердило 8,470 passed / 216 skipped / 0 failed, 0.15.28 и `postgres_requested=false`; `git diff --check` выполнен после правки. Runtime/production acceptance не заявляется.

## 1.0.1030 — 2026-12-04, Europe/Moscow

- Повторный полный `python scripts/check.py` прошёл после исправления порядка записей и diff в CHANGELOG: все этапы успешны, 8,470 passed / 216 skipped / 0 failed из 8,686 на Python 3.12.0/package 0.15.28. Report: `data/check-runs/20261204T174252Z-ee7a0591/report.json`.
- PostgreSQL gate не запускался (`TEST_DATABASE_URL` отсутствует); 216 skips включают Windows/POSIX capabilities и PostgreSQL/owned-monitor QA. VM/Linux/production acceptance и live delivery этим запуском не подтверждаются.

## 1.0.1029 — 2026-12-04, Europe/Moscow

- Подтверждён полный pytest этап после NTP policy fix: 8,470 passed, 216 skipped, 0 failed из 8,686. `scripts/check.py` прошёл остальные этапы, но его diff gate сначала обнаружил лишние конечные пустые строки в changelog; строки удалены, повторный `git diff --check` прошёл. Полную команду после этой whitespace-only правки не перезапускал. PostgreSQL gate не запускался (`TEST_DATABASE_URL` отсутствует).

## 1.0.1028 — 2026-12-04, Europe/Moscow

- Закрыты два ложных результата NTP preflight: обе chrony-команды используют numeric mode, а target policy явно разрешает любой upstream только OMV observer и закрепляет `.143` для PVE/сетевых хостов; CLI больше не принимает произвольный source override.
- Проверки: `test_ntp_preflight.py` — 10 passed; Ruff check и format check прошли. Live NTP не перепроверялся после изменения; прежние runtime квитанции не перезаписывались. D12/A22-N и VM113 не запускались/не менялись.

## 1.0.1027 — 2026-12-04, Europe/Moscow

- Приведены к стандарту Ruff formatter два новых E8 candidate файла create executor и его regression tests; старые и несвязанные файлы не форматировались.
- Проверки: executor tests — 11 passed; `ruff check` и `ruff format --check` для обоих файлов прошли. A22-N/runtime gates остались закрыты; VM/Docker/серверы не менялись.

## 1.0.1026 — 2026-12-04, Europe/Moscow

- E8 create executor теперь получает payload из проверенного Ed25519 authorization и отдельно подтверждает совпадение фактических evidence. Убран caller-supplied "independent pin" параметр, который не имел отдельного доверенного источника; `verify_actual_evidence` не используется как источник payload. Исполнитель по-прежнему fail-closed до атомарной привязки Compose bytes и Docker socket.
- Проверки: executor regressions — 11 passed; полный `python scripts/check.py` — passed, wheel/lint/format/JS/browser/diff успешны, pytest 8,470 passed / 216 skipped / 0 failed из 8,686. Отчёт `data/check-runs/20261204T134218Z-ebd029b4/report.json`. Skips: Windows/POSIX capabilities, symlink privilege, не настроены `TEST_DATABASE_URL` и owned-monitor PostgreSQL QA; PostgreSQL gate не запускался. Full check не является VM/Docker/A22-N или production acceptance; runtime и рабочие серверы не менялись.

## 1.0.1025 — 2026-12-04, Europe/Moscow

- Уточнён статус источников: E3 NEWS overlay прочитан и прошёл source validation; OpenCode RPC build overlay распознан новым loader, но его `build` намеренно блокируется candidate production renderer до отдельного pinned image overlay/receipt. Merge semantics остаётся за Compose CLI; эту задачу CLI не запускала.
- Результаты текущей реализации: 65 focused tests passed, Ruff/format/diff-check прошли; VM, daemon и runtime не менялись.

## 1.0.1025 — 2026-12-04, Europe/Moscow

- E8 Compose source preflight теперь поддерживает только штатные Compose YAML-теги `!reset`/`!override`, сохраняя запрет на неизвестные теги и существующие проверки credentials/config/secrets. Доказано чтение E3 profile API overlay; OpenCode RPC build overlay разбирается, но `build` по-прежнему блокируется до отдельного pinned image overlay/receipt.
- Проверки: renderer + control-network binding — 65 passed; точечный source parse подтверждён; полный `python scripts/check.py` прошёл на 0.15.28, 8470 passed, 216 skipped, 0 failed из 8686; report `data/check-runs/20261204T120813Z-b3fc8da3/report.json`. Skips — POSIX/Linux-only и Windows symlink capabilities плюс отсутствующий `TEST_DATABASE_URL`/owned-monitor QA; PostgreSQL gate не запускался. Одно предупреждение Starlette/httpx deprecation. VM/Compose CLI/daemon не менялись; A22-N и production acceptance не заявляются.

## 1.0.1024 — 2026-12-04, Europe/Moscow

- Добавлен ограниченный safe YAML loader для Compose merge tags `!reset` и `!override`: scalar, sequence и mapping сводятся к безопасным YAML значениям; неизвестные custom tags отвергаются. Secret/sensitive literal проверки остаются активны; `/run/secrets/...` допускается только как file reference.
- Проверки: E8 Compose renderer + control-network tests — 65 passed; Ruff, format и `git diff --check` прошли. Оба NEWS overlay успешно разобраны loader-ом; E3 overlay прошёл source validation. OpenCode overlay остаётся заблокирован существующим правилом `build` unsupported. CLI/daemon/VM не запускались; пакет 0.15.28.

## 1.0.1023 — 2026-12-04, Europe/Moscow

- Финальный `python scripts/check.py` на версии 0.15.28 прошёл все этапы после стабилизации исходников: зависимости, wheel build/readback/extractor, Ruff, format, оба JavaScript-интерфейса, browser smoke, полный pytest и diff. Отчёт: `data/check-runs/20261204T104455Z-8ed3b8c5/report.json`; pytest 8470 passed, 216 skipped, 0 failed из 8686.
- Пропуски: POSIX/Linux-only возможности и symlink privilege на Windows, не настроена owned-monitor PostgreSQL QA, отсутствует `TEST_DATABASE_URL`; PostgreSQL gate не запускался. Первая попытка `20261204T104041Z-d19ba57d` выявила изменение changelog во время wheel-проверки при параллельном редактировании; повторный запуск после стабилизации прошёл. VM/Docker/runtime не тестировались, A22-N и production acceptance не заявляются.

## 1.0.1022 — 2026-12-04, Europe/Moscow

- E8 preflight теперь fail-closed для top-level Compose `configs` и `secrets` без exact pinned `file` source, включая external config. Добавлена регрессия: до CLI/temp-directory runner не вызывается.
- Проверки: renderer + control-network binding — 57 passed; Ruff, format и `git diff --check` выполнены. Полный `scripts/check.py` имеет отдельную ошибку wheel packaging, которую координатор разбирает отдельно.

## 1.0.1021 — 2026-12-04, Europe/Moscow

- Документирован candidate-only вызов `replay_compose_projects`, назначение redacted receipt и пределы synthetic Compose CLI replay; добавлены практические команды NTP preflight и ссылка на E8 runbook. Подтверждённый replay описан как synthetic compatibility evidence, не production acceptance.
- Проверки: ручная сверка API renderer/NTP CLI и уже записанных synthetic replay данных; `git diff --check` выполнен для документационных правок. Runtime, VM и Docker не запускались; манифест production pins не менялся, A22-N gate остаётся закрытым.

## 1.0.1020 — 2026-12-04, Europe/Moscow

- Ужесточён snapshot directory contract: хэш учитывает nested и empty directories; фактические файлы и дерево перечитываются до/после Compose config и перед возвратом receipt. В directory snapshot чувствительные имена/credential-shaped contents допускаются только как synthetic placeholder, обычные исходники остаются допустимыми.
- Проверки: renderer + control-network binding — 56 passed; regressions покрывают credential-path/content до temp/runner и drift пустого каталога после mocked config. Ruff/format/diff-check проходят; actual Compose repository replay остаётся отдельной проверкой.

## 1.0.1019 — 2026-12-04, Europe/Moscow

- E8 renderer now preflights file-backed config/secret references from pinned Compose YAML before creating a temporary replay directory, invoking the CLI or copying inputs. Unpinned, oversized, changed or non-synthetic file content fails closed; post-render closure validation remains in place.
- Проверки: renderer + control-network binding — 53 passed; Ruff, format и diff-check прошли. Regression asserts rejected secret causes zero runner calls and no temp workspace. Actual CLI/full check remain pending parent run.

## 1.0.1018 — 2026-12-04, Europe/Moscow

- Закрыты дополнительные findings независимого ревью E8: сверяется фактический состав дерева bind mount, file-backed secret/config разрешён только с exact pin и synthetic placeholder, корректно допускается чувствительное имя ресурса для объекта `{file: ...}` с проверкой содержимого после render.
- Проверки: renderer + control-network binding — 52 passed; Ruff check/format и `git diff --check` прошли. Actual Compose CLI replay/full `scripts/check.py` остаются отдельной проверкой родителя; Docker objects не создавались.

## 1.0.1017 — 2026-12-04, Europe/Moscow

- Устранены review findings E8 Compose renderer: запрет буквальных credential/sensitive YAML значений, анализ `$NAME` и всех поддержанных `${NAME...}` форм с отказом для SYSTEMROOT/WINDIR, boundary-aware sensitive-key matching, точные file pins и отдельный hashed directory inventory для bind mount. Закреплённый Compose executable копируется в приватный temp и запускается именно из проверенной копии, снижая TOCTOU окно.
- Проверки: renderer + control-network binding focused pair — 51 passed; Ruff check, format и `git diff --check` прошли. Actual Compose CLI replay и полный `scripts/check.py` ещё не запускались; только синтетические fixtures/mocked renderer. Версия агента 0.15.28, execution/daemon gates закрыты.

## 1.0.1016 — 2026-12-04, Europe/Moscow

- Добавлен candidate-only E8 `a22n_compose_render_replay.py` и строгие spec/receipt schema для раздельного owner/NEWS Compose replay из hash-pinned snapshot. Harness напрямую закрепляет standalone Compose binary SHA/version, project/file order, synthetic env allowlist/hash, рендер-хэши и общую control network; запрещает `.env` discovery, `env_file`, `include`, `extends`, `build` и внешние file/bind refs без snapshot closure. Receipt не содержит render bytes или env values; execution и daemon access остаются выключены.
- Проверки: renderer fixtures — 15 passed; Ruff check/format прошли. Текущий `IMPLEMENTATION_PROMPT.md` дополнительно синхронизирован с post-reboot baseline VM102; запись статуса не меняет A22-N gate. Полный `scripts/check.py` и реальный Compose render для этих файлов ещё не проводились; проверки используют синтетические fixtures/mocked renderer. VM/серверы не менялись, отправок нет.

## 1.0.1015 — 2026-12-04, Europe/Moscow

- Итоговая проверка набора изменений NTP preflight и документации: `python scripts/check.py` завершился успешно на Python 3.12.0, версии пакета 0.15.28. Wheel, зависимости, lint, format, оба JavaScript-интерфейса, browser smoke, pytest и diff прошли; pytest — 8470 passed, 216 skipped, 0 failed из 8686. Отчёт: `data/check-runs/20261204T083148Z-92fea96c/report.json`.
- Ограничения: 216 skips включают Linux/POSIX и Windows symlink capabilities, отсутствие `TEST_DATABASE_URL`; PostgreSQL gate и живые MAX/Postiz/model/LanguageTool проверки не выполнялись. Live read-only NTP подтверждён только для Inspur PVE `.69` и VM102; проверка не является A22-N, VM113 или production acceptance. VM102 reboot persistence проверена один раз; контейнеров не было.

## 1.0.1014 — 2026-12-04, Europe/Moscow

- Убрана зависимость read-only NTP preflight от пользовательского `PATH`: вызываются фиксированные `/usr/bin/chronyc` и `/usr/bin/timedatectl`; добавлен regression на точные executable paths.
- Проверки: `test_ntp_preflight.py` — 7 passed; Ruff и `git diff --check` прошли. Live read-only preflight на Inspur PVE `.69` и VM102 прошёл на фиксированных `/usr/bin` путях. VM102 тестово перезагружена; UUID mount и оба runtime roots вернулись, Docker/containerd active, containers=0, 9 image refs сохранены. Обязательный полный `scripts/check.py` выполняется, run `20261204T083148Z-92fea96c`. Лимит: persistence проверена одним reboot на VM102, не является A22-N или VM113 acceptance.

## 1.0.1013 — 2026-12-04, Europe/Moscow

- Ужесточена read-only NTP-проверка: chrony должен показать один и тот же peer в `sources` и `tracking`; timesyncd при закреплённом IP сверяет именно фактический `ServerAddress`. Добавлены регрессии на несовпадение peer и отсутствующий resolved address. Обновлены VM113 runbook/ТЗ/agent/prompt/README с предложением QGA sync-on-resume и контролем skew без NIC; оно не одобрено и не применено.
- Проверки: обязательный `python scripts/check.py` прошёл, wheel/lint/format/JS/browser/diff успешны, pytest — 8470 passed, 216 skipped, 0 failed (1 существующее предупреждение Starlette/httpx); JSON-отчёт `data/check-runs/20261204T070154Z-59633a76/report.json`. NTP-модуль — 6 passed; PostgreSQL gate не запускался (`TEST_DATABASE_URL` отсутствует), 216 skips включают Windows/Linux capability и PG ограничения. Live NTP после ужесточения не повторялся; это не доказывает Linux/VM приёмку.

## 1.0.1012 — 2026-12-04, Europe/Moscow

- Добавлен read-only `ntp_preflight.py` для chrony на гипервизорах и systemd-timesyncd на VM; сценарии D12/A22-N теперь документируют проверку источника и синхронизации до окна без изменения сетевых настроек. Для VM113 описан неутверждённый изолированный вариант с QGA sync-on-resume и read-only проверкой дрейфа; NIC/часы не менялись.
- Проверки: 26 focused E8 tests passed; Ruff и `git diff --check` прошли. Live read-only NTP preflight прошёл на Inspur PVE `.69` и VM102; `.142`/VM113 не проверены в этой сессии. A22-N и paused NEWS stack не запущены; для VM113 требуется согласованный способ времени без NIC.

## 1.0.1011 — 2026-12-04, Europe/Moscow

- Канонический hash effective Compose теперь нормализует разделители путей внутри точного snapshot-root, чтобы результат совпадал между Windows и Linux. D12 учтён только как оконченное окно наблюдения по прямому решению владельца: 2161/2161 проб, 2160 интервалов, OOM=0; фактическая длительность 259199.137138 с, недобор 0.862862 с. Исходный журнал не редактировался; независимый read-back JSONL и полной D12/A22 приёмки недоступен.
- Проверка: целевой pytest 1 passed; VM102 Inspur: Docker Compose 5.5.1, Linux artifact SHA совпал с опубликованным GitHub digest, config exit 0 / 18 services / portable hash совпал; штатный 2.40.3 отказал на duplicate `security_opt`. Контейнеров нет; только ранее созданная internal synthetic network. A22-N и VM113 paused NEWS deployment остаются заблокированы; VM112 и рабочие серверы не менялись.

## 1.0.1010 — 2026-12-04, Europe/Moscow

- Для изолированной VM102 на Inspur мигрированы Docker/containerd data roots на UUID-том после checksum-проверки; настроены persistent fstab mount, UUID guard и явные runtime root paths. Источники сохранены для rollback.
- Проверка: Docker 29.1.3 и containerd активны; 9 tagged image IDs/refs и volume names совпали с baseline, containers=0; exact helper SHA `ff47e6c6…c56808` успешно снял A22-N capacity sample. Полный стек и 72-часовое окно не запускались; reboot persistence, полная capacity acceptance и A22-N execution gate остаются неподтверждёнными. VM113, VM112 и рабочие серверы не менялись.

## 1.0.1009 — 2026-12-04, Europe/Moscow

- В E8 A22-N различены OCI target descriptor digest (Docker 29 local Image ID) и config digest (только archive integrity). Compose uses locally pinned aliases; preflight checks alias-to-ID resolution. Обновлены runtime lock schema v2, runner, regression contracts and docs.
- Проверки: E8 targeted pytest — 53 passed, 1 skipped (isolated PostgreSQL отсутствует); Ruff, `py_compile` и `git diff --check` прошли. Полный `scripts/check.py` не запускался по согласованному ограничению. VM/Docker не трогались; read-only VM102 наблюдения не заменяют runtime acceptance или production allowlist.

## 1.3.559 — 2026-12-04, Europe/Moscow

- Финальная `python scripts/check.py` для image-verifier изменений завершилась
  успешно: 8,470 passed / 216 skipped / 0 failed / 0 errors; wheel, lint,
  format, JavaScript, browser и diff прошли. Пропуски включают Linux/POSIX и
  Windows symlink ограничения и незаданный `TEST_DATABASE_URL`; это не Linux,
  PostgreSQL или VM acceptance. Отчёт:
  `data/check-runs/20261204T012051Z-9e3cd142/report.json`. A22-N runtime
  остаётся закрытым до получения owner/network trust evidence и полного набора
  Compose/image/runtime receipts. Docker/VM не менялись.

## 1.3.558 — 2026-12-04, Europe/Moscow

- Добавлен SHA-256 исходника `a22n_runtime_image_pin.py` в canonical runtime
  input manifest и соответствующий capture/test contract, чтобы offline
  snapshot включал исполняемый verifier. Перепроверен E8 на финальном наборе:
  856 passed, 33 skipped, 1 warning. Independent security re-review: blocking
  findings not found; остаётся ограничение — проверка архива не авторизует
  последующий path-based `docker load`. Полная `scripts/check.py` запущена для
  финального root-снимка; до её завершения результат не считать принятым.

## 1.3.557 — 2026-12-04, Europe/Moscow

- Устранены замечания ревью image verifier: каждый OCI layer теперь
  stream-хешируется по descriptor digest; archive hashing/parsing привязаны к
  одному no-follow file descriptor с post-parse identity check и повторным
  SHA. Глубокий невалидный JSON даёт стабильный отказ. Добавлены tampered-layer
  и open-stream regressions. Целевые проверки 28 passed; полный E8 856 passed,
  33 skipped, 1 warning; Ruff, py_compile, diff-check прошли. Текущий код через
  read-only QGA подтвердил на VM102 все layer hashes, outer SHA и пять config
  IDs; runtime не менялся. Независимое повторное ревью ожидается; полный
  `scripts/check.py` пока не завершён.

## 1.3.556 — 2026-12-04, Europe/Moscow

- Уточнён A22-N image lock: OCI manifest/index references и Docker config IDs
  теперь закреплены раздельно. Verifier проверяет descriptor chain,
  linux/amd64 config digest, service labels и соответствие Docker save
  manifest. Целевые проверки: 26 passed; полный E8: 854 passed, 33 skipped,
  1 warning; Ruff, py_compile, JSON и diff-check прошли. Тот же verifier read-only
  исполнился через QGA на VM102: размер и SHA архива совпали, разрешены все
  пять config IDs. Docker load/containers/VM changes не выполнялись; A22-N
  остаётся закрытым до снятия остальных предпусковых блокеров.

## 1.3.555 — 2026-12-04, Europe/Moscow

- Добавлен предварительный storage budget для VM102: перенос ~15 GiB
  containerd оставит ~21 GiB free на 49-GiB томе, из которых ~8.75 GiB
  превышают 25% reserve. Это оценка до exact layer/snapshot/staging/inode
  inventory; migration не выполнялась. Обновлены TECHNICAL_SPEC, prompt,
  agent.md и E8 README; код/VM не менялись.

## 1.3.554 — 2026-12-04, Europe/Moscow

- Исправлен тот же Windows `ctime` false positive в OpenCode config reader;
  обновлены SHA в Dockerfile и incomplete canonical input manifest. Полный E8
  повторён с pytest basetemp на D: после нехватки места на C: и завершился
  804 passed, 33 skipped, 1 warning. Удалены только три каталога фикстур
  текущих pytest-прогонов; C: восстановлен примерно до 825 MiB free.
  OpenCode/RPC + provenance targets:
  156 passed, 7 skipped. Exact helper SHA
  `ff47e6c68594f70841ce3bcca5f7c140db331b16562ca9fda18d968d78c56808` совпал в
  VM102 через QGA; probe отказал по `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`, temp
  удалён. Ruff, py_compile и diff-check прошли.

## 1.3.553 — 2026-12-04, Europe/Moscow

- Create executor теперь fail-closed при неподтверждённой атомарной привязке
  Compose bytes и Docker socket; race regression останавливается до intent,
  consume и runner. Исправлена проверка capacity-журнала на Windows: `ctime`
  там не сравнивается между `lstat`/`fstat`, POSIX сохраняет строгую сверку.
  Executor+authorization tests: 69 passed; полный E8: 801 passed, 33 skipped,
  1 предупреждение; capacity/observer/summary/executor: 138 passed, 6 skipped.
  Ruff, py_compile, diff-check прошли. A22-N не запускался; версия 0.15.28.

## 1.3.552 — 2026-12-04, Europe/Moscow

- Для A22-N `read_a22n_sample()` проверяет DockerRootDir и active containerd
  persistent root на закреплённом `/srv/max-postiz-e1`: точные mountpoint,
  device и `findmnt` target/UUID должны совпасть с тестовым томом. Добавлены
  regressions для root FS, dedicated, missing/replaced mount. Legacy D12
  sample/CLI сохранены. Capacity/external-observer targets: 85 passed,
  5 skipped (Linux/POSIX/root capabilities); Ruff, py_compile и diff-check
  прошли. Без VM/Docker.

## 1.3.551 — 2026-12-04, Europe/Moscow

- Linux-путь нового capacity helper проверен на VM102 из временных файлов,
  исполненных через QGA. Текущий containerd root определён как
  `/var/lib/containerd` на root FS `/`, device `8:1`; полный A22-N sample
  fail-closed отклонил DockerRootDir кодом
  `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`. Временные файлы удалены, сервисы и
  хранилища не менялись. Полный E8 локальный suite: 794 passed, 31 skipped;
  runtime A22-N не начат.

## 1.3.550 — 2026-12-04, Europe/Moscow

- Полный Windows pytest для `multifunctional-platform/deployment/e8` завершился:
  794 passed, 31 skipped, одна существующая Starlette/httpx deprecation warning.
  Пропуски относятся к POSIX/Linux, Windows symlink privilege и отсутствующим
  disposable PostgreSQL/service fixtures. Изменённые capacity/observer модули
  прошли Ruff, py_compile и `git diff --check`. Linux runtime helper и VM
  acceptance остаются незавершёнными.

## 1.3.549 — 2026-12-04, Europe/Moscow

- Уточнена A22-N проверка хранилища: Docker 29 может держать image layers в
  containerd, даже если `DockerRootDir` выглядит небольшим. Candidate helper
  теперь разрешает persistent root активного systemd containerd и требует, чтобы
  Docker и containerd находились на одном закреплённом тестовом томе; общие
  bytes/inodes считаются один раз. Контекст запуска всё ещё candidate-only.
  Таргетированные тесты подпроекта: 123 passed, 4 skipped на Windows из-за Linux
  filesystem/POSIX flock/root/guest harness; Ruff, py_compile и diff-check
  прошли. На VM ничего не меняли; полный Linux-путь ещё не принят.

## 1.3.548 — 2026-12-04, Europe/Moscow

- Уточнена изоляция тестового A22-N marker на POSIX: synthetic marker теперь
  создаётся с private mode 0600, соответствующим production preflight. Это
  позволяет воспроизвести реальную flock/ownership проверку на Linux под root;
  Windows поведение не меняется. Локальный targeted тест и Linux VM acceptance
  запланированы/в работе; `git diff --check` прошёл.

## 1.3.547 — 2026-12-04, Europe/Moscow

- Добавлено Linux runtime доказательство A22N Docker-root guard на VM102:
  актуальный helper передан через QGA без записи файла и отклонил фактический
  `/var/lib/docker` на root FS кодом `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`.
  Это подтверждает отказ root-FS, не миграцию Docker data-root. ТЗ, prompt,
  agent.md и E8 README синхронизированы; no Docker/VM state changes.
  `git diff --check` прошёл.

## 1.3.546 — 2026-12-04, Europe/Moscow

- Уточнён §10.1 ТЗ по текущей границе A22-N: create-only executor и pinned
  Docker-mount проверка существуют, но не принимают runtime create; у executor
  нет Docker read-back, allowlist пуст. Путь запуска и остальные блокеры
  синхронизированы с E8 README; prompt edition поднят до 1.0.12. Команда
  `git diff --check` прошла; без VM/Docker изменений.

## 1.3.545 — 2026-12-03, Europe/Moscow

- Для A22-N добавлена fail-closed сверка, что DockerRootDir находится именно
  на UUID-pinned `/srv/max-postiz-e1`, совпадает mountpoint и device с базовым
  capacity sample, а `findmnt` подтверждает точные target и UUID. Root-FS,
  отсутствующий и заменённый mount проверены regression тестами. Legacy D12
  sample/schema не изменены. Capacity observer suites: 71 passed, 4 skipped;
  skips — Windows/POSIX ограничения. Без VM/Docker.

## 1.3.544 — 2026-12-03, Europe/Moscow

- Синхронизированы ТЗ, implementation prompt, agent.md и E8 README с новым
  candidate create-only executor и реальным статусом VM102. По SSH/QGA
  подтверждены PVE 9.3.1, VM102 running, 32 GiB RAM / 30,910 MiB MemAvailable,
  36 GiB свободно на целевом mount, пустые контейнеры; Docker data-root остаётся
  на root FS. A22-N не стартовал: allowlist пуст, runtime receipts/pins и
  observer отсутствуют, staged worker receipt устарел. Executor+authorization:
  67 passed; независимое ревью после race fix без замечаний; `git diff --check`
  passed. Полный Linux pytest на VM101 всё ещё выполняется; live acceptance
  остаётся открытой.

## 1.3.543 — 2026-12-03, Europe/Moscow

- Закрыта межпроцессная гонка A22-N create intent: проверка marker, запись
  reservation и `fsync` выполняются под exclusive flock/msvcrt lock; lock timeout
  отказывает закрыто. Добавлен конкурентный regression с двумя разными
  authorization hash: ровно один процесс доходит до fake runner. Executor:
  8 passed; executor + authorization: 67 passed. Execution allowlist остаётся
  пустым; VM/Docker не использовались. Проверки Ruff, py_compile и
  `git diff --check` пройдены.

## 1.3.542 — 2026-12-03, Europe/Moscow

- Добавлен изолированный A22-N create-only исполнитель: точная команда
  `docker compose create --pull never --no-build` с фиксированными сервисами,
  независимыми pins/receipt bytes и durable one-shot intent до эффекта.
  Любой результат требует read-only reconciliation; повтор блокирует
  предварительно созданный poison/intent marker. Текущий execution allowlist
  остаётся пустым, production gate отклоняет запуск до consume и runner.
  Новый тестовый файл: 7 passed на fake runner; executor + authorization:
  66 passed. Ruff, py_compile и `git diff --check` прошли. Docker, VM и сеть
  не использовались; package version остаётся 0.15.28.

## 1.3.541 — 2026-12-03, Europe/Moscow

- Recorded the second full `scripts/check.py --postgres` outcome for the
  PostgreSQL watchdog adjustment: all pre-test stages and diff passed, but the
  pytest process exited with Windows `0xC0000005` at 31% before JUnit, while
  running `test_postgres_idle_cycles_do_not_load_full_history`. Exact report:
  `data/check-runs/20261203T191010Z-10411a2a/report.json`. The isolated idle-cycle
  test passed with faulthandler disabled (1 passed, 18:15) and enabled at 120 s
  (1 passed, 18:20); this does not explain the full-process access violation.
  PostgreSQL targeted concurrency test remains passed (1 passed, 45.36 s).
  Linux full-suite verification and native-fault root cause remain open.
  `git diff --check` is rerun after this entry.

## 1.3.540 — 2026-12-03, Europe/Moscow

- Adjusted only the PostgreSQL variant of the in-flight model/ready-dispatch
  regression to allow a finite 30-second blocked-model watchdog; SQLite keeps
  15 seconds and the dispatch, state, and release assertions remain unchanged.
  The isolated run measured `ReserveServerCycle.run_once()` at 20.563 seconds
  over the test tunnel, with the synthetic model call still blocked. Targeted
  PostgreSQL test passed: 1 passed in 45.36 seconds. Full PostgreSQL check is
  being rerun; Linux/production acceptance remains open. `git diff --check`
  follows this entry.

## 1.3.539 — 2026-12-03, Europe/Moscow

- Full `python scripts/check.py` passed on the updated working tree: 8,470 passed,
  216 skipped, 0 failed/errors; report `data/check-runs/20261203T121200Z-fb798266`.
  Skips are Windows/POSIX restrictions and unavailable `TEST_DATABASE_URL`.
  `python scripts/check.py --postgres` was attempted and stopped at environment
  validation because no dedicated test database URL is configured. The final
  doc-only changelog append is after the full report; `git diff --check` is rerun.

## 1.3.538 — 2026-12-03, Europe/Moscow

- Closed the A22-N consume finalization race with a bounded exclusive POSIX
  `flock` on the already-verified SQLite journal inode. The lock is held from
  before poison checks through transaction commit, fsync/read-back, and any
  poison decision; lock timeout or unavailable locking fails closed. Added a
  regression that pauses after commit, makes finalization ambiguous, and proves
  a waiting consumer sees the poison marker without committing. Targeted suite:
  59 passed. Linux mount/durability acceptance remains untested; no Docker,
  SSH, VM, executor, or runtime effect.

## 1.3.537 — 2026-12-03, Europe/Moscow

- Closed two additional E8/A22-N consume review races. A consumer now rereads
  the poison marker after acquiring `BEGIN IMMEDIATE`, preventing a waiter from
  proceeding after another process poisons the journal. The journal verifier
  pins the canonical table and allowed unique indexes, rejects triggers/views
  and extra schema objects, and checks nonce in post-commit read-back. Added
  contention and trigger regressions. Targeted tests: 58 passed; Ruff,
  py_compile, authorization schema, and `git diff --check` passed. No
  Docker/SSH/VM; Linux mount/durability acceptance remains untested.

## 1.3.536 — 2026-12-03, Europe/Moscow

- Implemented E8/A22-N durable consume-only reservation from raw signed bytes.
  The consumer revalidates actual evidence, trust pins and expiry, then uses one
  SQLite `BEGIN IMMEDIATE` transaction with unique authorization ID/nonce,
  exact-envelope and signed-bindings hashes, DELETE journal mode, synchronous
  EXTRA, integrity/read-back checks, and a durable unknown-outcome poison stop.
  Production requires the exact signed UUID-backed ext4 mount and pre-provisioned
  root-only subdirectory/database/marker; no fallback or path creation exists.
  Updated TECHNICAL_SPEC, IMPLEMENTATION_PROMPT, E8 README and agent guidance.
  Targeted tests: 56 passed; Ruff, py_compile, authorization schema, and
  `git diff --check` passed. Windows tests cover SQLite semantics only. No
  Linux mount acceptance, Docker, VM, SSH, executor, or runtime effect.

## 1.3.535 — 2026-12-03, Europe/Moscow

- Clarified that the E1 preflight is a library API with no CLI or trusted
  artifact collector. Documented that caller-supplied Compose/receipt bytes
  must be bound to the selected target by a future acceptance driver; local
  image inspection is informational and does not prove deployed-source or
  daemon identity. Documentation-only; `git diff --check` passes. No runtime
  invocation or VM change.

## 1.3.534 — 2026-12-03, Europe/Moscow

- Final verification for the E1 offline image preflight changes: `python
  scripts/check.py` passed on package 0.15.28, including 4/4 installed-wheel
  checks and 8,470 passed / 216 skipped / 0 failed out of 8,686; report:
  `data/check-runs/20261203T101923Z-ed4e21b4`. The E8/profiles/E1 platform suite
  passed 2,064 with 97 skips and one existing Starlette/httpx warning. Root
  PostgreSQL stage was not requested because no disposable test DSN was
  configured; skips include Windows-only POSIX/symlink limits and missing
  database DSNs. Inspur was only inspected read-only through SSH/QGA; no Docker
  build/up/create, VM mutation, or real delivery occurred. A22-N remains blocked
  by missing independent production pins/receipts, observer deployment, and
  executable runtime gates.

## 1.3.533 — 2026-12-03, Europe/Moscow

- Closed the E1 preflight fake-inspector bypass: public `runtime_preflight()` no
  longer accepts an inspector callback and always verifies the pinned Docker
  CLI before inspect. Synthetic tests use a private helper whose result is
  explicitly `synthetic_inspection_only_not_live`. Added a regression proving
  caller-supplied inspectors are rejected by the public entrypoint. Focused E1
  tests: 19 passed; Ruff, py_compile, receipt schema, and `git diff --check`
  passed. No Docker/SSH/VM; production pins and approved receipts are absent.

## 1.3.532 — 2026-12-03, Europe/Moscow

- Hardened E1 image preflight after review: expiry now uses an internal UTC
  clock with no caller-supplied time; Docker inspect stdout is capped at 256
  bytes and stderr is discarded; the pinned CLI is executed through the same
  open file descriptor that was hashed, closing the path replacement window.
  Added expiry-recheck/caller-clock and bounded-output regressions. Focused
  tests: 19 passed; Ruff, py_compile, schema/manifest JSON, and `git diff
  --check` passed. No Docker, VM, SSH, or runtime was used; pins/receipts remain
  absent and production preflight stays fail-closed.

## 1.3.531 — 2026-12-03, Europe/Moscow

- Added the offline E1 eight-service image runtime preflight and signed receipt
  schema. It binds exact source Compose and merged JSON bytes, immutable image
  digest, approved receipt, local image ID, agent 0.15.28, instance/project, and
  expiry to independent root-owned read-only pins. Only read-only `docker image
  inspect` is permitted after all static gates, and `/usr/bin/docker` SHA-256
  is independently pinned; missing production pins and
  receipts fail closed. Updated E1 README, technical spec, agent/prompt guidance,
  and reuse manifest. Focused tests: 17 passed; Ruff, py_compile, JSON Schema
  validation, and `git diff --check` passed. No Docker/VM/SSH/runtime or live
  acceptance was performed.

## 1.3.530 — 2026-12-03, Europe/Moscow

- Removed extra blank lines at EOF in the E1 Compose regression and A22-N
  canonical prestart module so the staged patch passes `git diff --check`.
  This is whitespace-only; the current full root and platform suites passed
  immediately before this cleanup. No runtime changed.

## 1.3.529 — 2026-12-03, Europe/Moscow

- Recorded current-tree validation after the A22-N authorization hardening:
  full `scripts/check.py` run `20261203T081906Z-a1a0827c` passed all stages,
  including 4/4 installed-wheel tests and root pytest 8,470 passed, 216 skipped,
  0 failed. The separate platform E8 + profiles + E1 Compose suite passed 2,045,
  with 97 skips and one existing Starlette/httpx warning.
- PostgreSQL was not requested; platform/POSIX, isolated PostgreSQL, VM, Docker,
  owner/observer trust, synthetic-delivery, and A22-N soak acceptance remain
  unverified. No runtime or external system was changed.

## 1.3.528 — 2026-12-03, Europe/Moscow

- Added raw authorization JSON regressions for invalid UTF-8, trailing data,
  and nonstandard `NaN`/`Infinity` constants. The existing bounded parser
  rejects each with stable `A22N_AUTH_JSON_INVALID` errors.
- Targeted E8 pytest: 50 passed. Ruff, py_compile, schema check, and
  `git diff --check` passed. No runtime or full-check execution was performed.

## 1.3.527 — 2026-12-03, Europe/Moscow

- Removed caller-supplied clock control from public A22-N authorization and
  actual-evidence verification. Each actual-evidence call revalidates the raw
  signed envelope against the current UTC clock; deterministic test time stays
  private to the lower-level unit-test helper.
- Confirmed forged dict input is rejected, expiry after initial validation is
  rejected, and the valid path passes. Targeted pytest: 45 passed; Ruff,
  py_compile, schema check, and `git diff --check` passed.
- Actual evidence remains informational; nonce consumption and Docker
  execution remain fail-closed.

## 1.3.526 — 2026-12-03, Europe/Moscow

- Closed an A22-N verifier P1: actual-evidence verification now accepts raw
  authorization JSON only and revalidates signature, trust pins, schema and
  expiry on every call immediately before comparing observations. A forged
  status dictionary cannot extend a previously validated authorization.
- Added regressions for forged dict input, expiry between initial validation
  and evidence comparison, and the valid evidence path. Targeted pytest: 45
  passed; Ruff, py_compile, schema check, and `git diff --check` passed.
- Actual evidence remains informational; durable consume and Docker execution
  remain fail-closed.

## 1.3.525 — 2026-12-03, Europe/Moscow

- Hardened A22-N trust mount checks using the open descriptor's `mnt_id`; only
  one read-only `/run/secrets` mount matching that ID is accepted. Stacked,
  duplicate, ancestor-only, mismatched and file-specific mounts fail closed.
- Authorization input now enters through a raw UTF-8 JSON parser capped at
  64 KiB with depth 32 and duplicate-key rejection before object validation.
  Docker network IDs require exactly 64 lowercase hex characters.
- Offline targeted tests: 43 passed. Ruff, py_compile, schema check, and
  `git diff --check` passed. Docker execution and nonce consumption stay closed.

## 1.3.524 — 2026-12-03, Europe/Moscow

- Tightened signed A22-N invocation binding to one canonical merged Compose
  path under the dedicated volume and absolute `/usr/bin/docker` create argv.
  The effective environment is an exact allowlist with a local Unix socket,
  fixed PATH/HOME, and `COMPOSE_DISABLE_ENV_FILE=1`; Windows pipes, alternate
  contexts/configs, implicit `.env`, extra `-f` files, and traversal paths fail.
- Added separate Docker CLI and Compose v2 plugin path/version/SHA evidence,
  bounded authorization and trust-pin reads, exact `/run/secrets` read-only
  mountpoint validation, and adversarial tests. Docker documentation confirms
  `COMPOSE_DISABLE_ENV_FILE` disables Compose's implicit `.env` loading.
- Offline targeted pytest: 33 passed; Ruff, py_compile, schema validation, and
  `git diff --check` passed. No Docker, SSH, VM, execution, or delivery ran.
  Durable nonce consumption and the empty execution gate remain closed.

## 1.3.523 — 2026-12-03, Europe/Moscow

- Hardened A22-N create-authorization verification: validate the closed schema
  before semantic processing, and require actual runtime evidence to include
  VMID, NEWS instance, project, and agent version as well as host/daemon IDs.
- Added negative tests for malformed signed allowlists and mismatched runtime
  identity. Targeted results are recorded after rerun; durable consume and Docker
  execution remain fail-closed.

## 1.3.522 — 2026-12-03, Europe/Moscow

- Tightened offline A22-N authorization review findings: the verifier now
  validates against its versioned JSON Schema, and separates signed-payload
  validation from matching actual artifact bytes and observed identities.
  Trust pins are read only from the fixed `/run/secrets` Linux mount and require
  root ownership plus a read-only mount; no production pins are installed.
- Targeted E8 pytest: 18 passed; Ruff and `git diff --check` passed. No Docker,
  SSH, VM, runtime, or delivery operation was performed.
- Durable one-time consumption remains fail-closed; execution statuses remain
  empty. Actual evidence matching is informational and does not grant execution.

## 1.3.521 — 2026-12-03, Europe/Moscow

- Added an offline Ed25519 A22-N create-authorization schema and verifier. It
  checks the VM102/NEWS/0.15.28 target and exact artifact, source, image,
  network, volume, service, and create-command bindings. Signer, policy, and
  owner-lock pins must come from a separate operator-managed trust file; no
  production pins are provisioned in this checkout.
- Targeted offline tests passed: 16 passed. Ruff, py_compile, and
  `git diff --check` passed. Tests use disposable cryptographic keys only.
- One-time authorization consumption remains closed until a durable atomic CAS
  journal is implemented and audited. No Docker execution or runtime checks
  were added; NEWS RU executable plan statuses remain empty.

## 1.3.520 — 2026-12-03, Europe/Moscow

- Corrected the staged A22-N create-only command in the technical spec, prompt,
  agent guide and D12 runbook: `docker compose create` does not accept
  `--no-start`; the `create` subcommand already leaves containers stopped.
  Kept `--pull never --no-build` and all existing one-time authorization gates.
- Verified the option list against the official Docker Compose CLI reference.
  No remote Compose operation was performed; VM102 remains unverified because
  this workstation's Wi-Fi route to Inspur times out and adding a temporary
  host route was denied by local permissions.

## 1.3.519 — 2026-12-03, Europe/Moscow

- Ran the platform regression outside the root check on the exact checkout:
  `multifunctional-platform/profiles`, `deployment/e8`, and the E1 editorial
  Compose test passed **1,995**, skipped **97**, with one existing
  Starlette/httpx deprecation warning (`data/check-runs/20261203T-platform-e8-0.15.28/junit.xml`).
  Skips are documented platform/filesystem limits or absent disposable profile
  PostgreSQL DSNs; this is not Linux, database, Docker runtime, or VM acceptance.
- The preceding root `scripts/check.py` result remains 8,470 passed / 216
  skipped / 0 failed. PostgreSQL acceptance is still open; the VM102 DB test
  environment is pending cleanup after LAN connectivity returns.

## 1.3.518 — 2026-12-03, Europe/Moscow

- Verification record for the current 0.15.28 checkout: `scripts/check.py`
  passed (`20261203T041411Z-59de5fae`): 8,470 passed, 216 skipped, 0 failed or
  errored; wheel, dependencies, lint, formatting, JS, browser and diff stages
  passed. Skips include PostgreSQL not configured and Windows/POSIX-only checks.
- PostgreSQL gate attempt `20261203T054216Z-f0455bee` is not accepted. The
  temporary PostgreSQL 17.11 test container on VM102 was reached through an SSH
  tunnel, but the Wi-Fi path to Inspur became unreachable during pytest; the
  log records a 120-second connection timeout in `test_automatic_repair_postgres.py`.
  The run was interrupted; its test-only container and private temporary secret
  still require cleanup after connectivity returns. No application services,
  production hosts, VM112, or external destinations were changed. No real sends.

## 1.3.517 — 2026-12-03, Europe/Moscow

- Added `a22n_candidate_binding.build_candidate_with_external_control()`. It
  accepts source bytes, requires the out-of-band owner-lock SHA, verifies the
  signed receipt pair and Compose/lock binder itself, and records exact policy,
  receipt, Compose/lock hashes, Docker network ID, and canonical endpoint
  identity digest in a candidate-only NEWS artifact. The canonical builder's
  ordinary external-network refusal and the empty execution allowlist remain
  unchanged; only the exact receipt-bound `control`/`profile-api` edge is
  accepted by the new wrapper. Focused E8 tests: 93 passed, 9 skipped; Ruff,
  py_compile, and scoped diff-check passed. Skips are Windows symlink privileges,
  Windows-only/POSIX filesystem semantics. No VM/runtime/network action; no real
  trusted owner receipts exist; package remains 0.15.28.

## 1.3.516 — 2026-12-03, Europe/Moscow

- Added regression coverage for independent Docker-root byte/inode floor failures,
  changes to each filesystem identity field, missing data-volume mount, failed or
  malformed Docker info, and D12 parser rejection of the new Docker storage field.
  Focused E8 suite: 116 passed, 4 Windows/POSIX skips. The full check for the
  implementation passed immediately before these test-only additions
  (`20261203T022728Z-da86b65b`: 8,470 passed, 216 skips); no implementation
  code changed after that run. Linux filesystem and PostgreSQL integrations remain
  platform-unverified. Package remains 0.15.28.

## 1.3.515 — 2026-12-03, Europe/Moscow

- Verification addendum for A22-N Docker data-root accounting: `python
  scripts/check.py --pytest-basetemp-root
  D:\Codex\android-panel-m1\data\check-runs\20261203T-storage-a22n-full`
  passed all stages as `20261203T022728Z-da86b65b`. Pytest: 8,470 passed, 0
  failed/errors, 216 skips. Skips are documented Windows/POSIX capabilities and
  unconfigured PostgreSQL integration. Report: `data/check-runs/20261203T022728Z-
  da86b65b/report.json`. Linux filesystem sampler and PostgreSQL integration
  still need their platform checks. Package remains 0.15.28.

## 1.3.514 — 2026-12-03, Europe/Moscow

- A22-N capacity samples now separately include the mounted data volume and the
  filesystem backing Docker's actual data-root. The external observer validates
  and journals both; the summary requires Docker-root samples and stable identity
  when A22-N PSI acceptance is requested, and reports separate free-byte/inode
  minima. It measures statvfs through an open directory descriptor and rejects a
  path swap. Updated helper SHA in its pin and runbooks. Focused E8 tests: 94
  passed, 4 Windows/POSIX skips; diff check passed. A22-N remains blocked by the
  unpinned SSH identity, missing deployed helper/images and incomplete prestart
  receipts. No VM/runtime changes; package remains 0.15.28.

## 1.3.513 — 2026-12-03, Europe/Moscow

- Corrected the A22-N external observer's PVE target from the other node
  (`10.20.30.142`) to verified Inspur `10.20.30.69`, pinned its verified
  ED25519 host-key fingerprint, and added a regression. The observer remains
  closed because its dedicated SSH identity SHA is empty and the guest helper
  is not deployed. Focused observer tests: 34 passed, 3 platform skips. No VM or
  runtime changes; package remains 0.15.28.

## 1.3.512 — 2026-12-03, Europe/Moscow

- Added current read-only VM102 evidence to the E8 runbook: PVE 9.3.1, guest
  identity/resources, root versus dedicated-volume capacity, Docker data-root
  placement, zero containers, no current A22-N directory, and exact execution
  gate result. A focused static suite passed 160 with 10 platform skips. The
  canonical lock remains incomplete; no rebuild/start, VM mutation, or delivery
  occurred. Package remains 0.15.28.

## 1.3.511 — 2026-12-03, Europe/Moscow

- Verification addendum: `python scripts/check.py --pytest-basetemp-root
  D:\Codex\android-panel-m1\data\check-runs` completed successfully as
  `20261203T003620Z-63776957`. Environment, dependencies, installed-wheel checks,
  lint, format, JavaScript, browser, pytest and final diff all passed. Pytest: 8,470
  passed, 0 failed/errors, 216 skipped. Skips include Windows-only inability to run
  Linux/POSIX guards and symlink tests, and unconfigured PostgreSQL integration.
  Report: `data/check-runs/20261203T003620Z-63776957/report.json`. No VM/runtime
  action; package remains 0.15.28.

## 1.3.510 — 2026-12-03, Europe/Moscow

- Formatted the external pytest-basetemp option in `scripts/check.py` and its
  tests. The prior full check `20261202T231719Z-f58c8961` completed 8,470 passed,
  0 failed, 216 skipped; formatter and `git diff --check` failed. After formatting,
  `tests/test_check.py` passed 102 tests with one existing Starlette/httpx warning.
  A new full check is pending. No package version or runtime changed; package
  remains 0.15.28.

## 1.3.509 — 2026-12-03, Europe/Moscow

- Corrected the synthetic subprocess helper in `tests/test_check.py` to emit a
  valid one-case JUnit document for the ordinary pytest stage, while retaining
  the dedicated installed-wheel fixture. This addresses the three happy-path
  failures reported by the coordinator; tests were not run in this turn.
  No production code, runtime, or VM changed; package remains 0.15.28.

## 1.3.508 — 2026-12-03, Europe/Moscow

- Added optional `--pytest-basetemp-root` to place per-run pytest temporary files
  on another disk while keeping reports, JUnit, and logs in the existing
  `data/check-runs/<run-id>/` directory. The default path is unchanged. The
  override must be an existing safe directory outside the checkout; the runner
  creates a unique `<run-id>/pytest` target and fails without deleting an
  existing target. `report.json` records the selected path. Added regression
  coverage for default/override paths, spaced Windows argv, and unsafe or
  occupied targets. Tests were not run as requested; package remains 0.15.28.

## 1.3.506 — 2026-12-03, Europe/Moscow

- Fixed Windows receipt-file identity comparison: path-before/path-after
  snapshots still compare ctime to detect replacement, while opened-handle
  comparison uses volume/file ID, mode, size and mtime because Windows path-stat
  and fstat ctime values differ on a stable file. Added cross-API identity and
  Windows stable-file/CLI regressions; corrected the expected canonical
  `security_opt` error code in the NEWS stack test. Tests were not run per
  coordinator instruction; targeted verification is pending. No runtime action;
  package remains 0.15.28.

## 1.3.505 — 2026-12-03, Europe/Moscow

- Verification addendum: root `scripts/check.py` run
  `20261202T212911Z-afe23787` ended with ENOSPC. Its test log records 8,269
  passed, 40 failed, 155 errors, and 216 skipped; `report.json` is 0 bytes, so
  there is no complete machine-readable report and the run is not a pass. The
  configured root check scope does not include the E8 platform tests. The
  coordinator reports intermediate basetemps were preserved/moved to D:. This
  does not alter the offline Compose render or imply acceptance of this patch;
  targeted suites remain pending.

## 1.3.504 — 2026-12-03, Europe/Moscow

- Corrected the NEWS OpenCode RPC build path for the `multifunctional-platform`
  build context and added static path-resolution regressions. Canonical prestart
  now treats registry manifest refs and local Docker image IDs as separate
  pins, and requires exactly `no-new-privileges:true` with no extra security
  options; regressions cover distinct digests, malformed IDs and unconfined or
  unknown options. Offline Compose `config` rendered with pinned CLI 5.5.1 and
  updated manifest input/effective-config hashes; no build or runtime occurred.
  The full `scripts/check.py` attempt for this work cycle ended ENOSPC; its root
  test scope does not include the E8 platform suite. Targeted tests are deferred
  to the coordinator after diff review. Manifest remains incomplete; package is
  0.15.28.

## 1.3.503 — 2026-12-03, Europe/Moscow

- E1/Profile offline regression completed with the repository fixtures loaded:
  1,295 passed, 67 skipped, one Starlette/httpx deprecation warning. The skips
  require disposable PostgreSQL DSNs, Linux/POSIX filesystem semantics, or
  symlink privilege. The E1 continuous fixture skipped because
  `TEST_DATABASE_URL` is absent. This run made no Docker/VM/runtime calls and
  does not establish database/live integration acceptance.

## 1.3.502 — 2026-12-03, Europe/Moscow

- E8/A22-N staging audit now distinguishes the 1 December VM102 source receipt
  from the current checkout. The staged `news-prepare` image contains older
  `news_model_editor.py`, `news_opencode_native.py`, and `news_prepare_runner.py`
  hashes; the exact staged/current hashes are in the E8 README. The prior
  `exact_pass` remains historical to its 1 December snapshot. The receipt also
  records no started containers; current QGA baseline, full-stack inspection,
  rehearsal, external-owner evidence, and 72-hour acceptance remain open. No
  VM/Docker/runtime action; package remains 0.15.28.

## 1.3.501 — 2026-12-03, Europe/Moscow

- E8 offline suite verification addendum: Ruff passed on every changed Python
  path and `py_compile` compiled all 37 changed Python files. A wider Ruff scan
  of the whole E8/E1/profiles tree reports 16 findings in untouched legacy
  files; no automatic fixes were applied. `git diff --check` passes. Those
  existing findings are not attributed to this change; current package remains
  0.15.28 and runtime/VM/production acceptance remains unverified.

## 1.3.500 — 2026-12-03, Europe/Moscow

- Full E8 offline test directory collected with the required platform
  `PYTHONPATH` and completed: 681 passed, 30 skipped, one Starlette/httpx
  deprecation warning. Skips are Windows-only capability limits, unavailable
  disposable PostgreSQL/service fixtures, and unavailable pinned fixture
  plugins. No Docker daemon, VM, external network, PostgreSQL service, or live
  delivery was exercised; the E8 manifest and production/runtime acceptance
  remain incomplete. Log: `data/check-runs/20261203-e8-full-tests.log`.

## 1.3.499 — 2026-12-03, Europe/Moscow

- Rechecked the finalized A22 control-network binding together with canonical
  prestart: 50 passed, 6 skipped. The skips are Windows symlink-creation and
  POSIX `openat`/permission-bit capabilities. The canonical builder still
  rejects external networks; the binding remains candidate-only and does not
  open the execution gate. This focused suite supplements root
  `scripts/check.py`; no Docker, VM, runtime, PostgreSQL, or delivery was used.

## 1.3.498 — 2026-12-03, Europe/Moscow

- Verification addendum for the current E8 candidate binder and project tree:
  `python scripts/check.py` passed on the exact checkout, report
  `data/check-runs/20261202T195110Z-b5362cb3/report.json`, package 0.15.28,
  installed wheel 4/4 and pytest 8,464 passed / 216 skipped / 0 failed or
  errors. Ruff, format, JavaScript dashboard/app, isolated browser and diff
  stages passed. Skips are Linux/POSIX capabilities, unavailable Windows
  symlink privilege, and unconfigured PostgreSQL (`TEST_DATABASE_URL`); no
  PostgreSQL or live-delivery check was requested. This is local verification,
  not VM/runtime or production acceptance; manifest remains incomplete and the
  execution gate remains closed.

## 1.3.497 — 2026-12-02, Europe/Moscow

- Hardened the A22 candidate binder's owner and NEWS control-network parsers to
  reject any unrecognized definition property; NEWS external control accepts
  only its `external`/`name` reference fields. Added adversarial cases for
  `enable_ipv6`, `attachable`, and other unpinned properties. Focused binder
  suite: 23 passed; Ruff, py_compile, and `git diff --check` passed. No schema
  or policy semantics changed; manifest remains incomplete, candidate-only,
  and non-executable. No Docker/VM/runtime actions; package remains 0.15.28.

## 1.3.496 — 2026-12-02, Europe/Moscow

- Added a candidate-only A22 owner/NEWS control-network binder. It binds exact
  rendered artifacts and the NEWS lock to a separately supplied owner-lock SHA;
  distinguishes registry manifest refs from local image IDs and separately
  pins image-config/source/build receipt hashes; and compares complete
  normalized network attachments including aliases and IP addresses. The NEWS
  lock records the exact owner-lock SHA. Policy v1 is unchanged. Targeted E8
  binder + canonical-prestart suites: 44 passed, 6 skipped (Windows symlink
  privilege and POSIX openat/mode checks); Ruff, py_compile, JSON/schema
  validation, and `git diff --check` passed. No runtime, Docker, VM, external
  owner pin, or receipt verification was performed; manifest remains incomplete
  and execution remains fail-closed. Package remains 0.15.28.

## 1.3.495 — 2026-12-02, Europe/Moscow

- Hardened the artifact-only A22 external-network receipt verifier: endpoint
  IPv4/IPv6 addresses must match exactly one family-specific IPAM subnet and
  configured allocation range, with network/broadcast, gateway, auxiliary,
  missing-family, and ambiguous assignments rejected. JSON nesting is bounded,
  `container_name` is unique, and CLI inputs are bounded regular files opened
  with POSIX descriptor-relative no-follow/nonblocking traversal or Windows
  reparse-aware handles and before/after identity checks. Regressions: 34 passed,
  3 skipped; Ruff, py_compile, both schema JSON parses, and `git diff --check`
  passed. On this Windows host, symlink creation was unavailable to the test
  account and POSIX FIFO/device cases were inapplicable; a synthetic reparse
  attribute regression ran. No Docker/runtime/VM was used; signed receipts remain
  artifact-only, the production manifest is incomplete, and execution stays
  fail-closed.

## 1.3.494 — 2026-12-02, Europe/Moscow

- Added an artifact-only A22 shared-control-network receipt v1: pinned policy
  and strict receipt schemas, Ed25519 receipt-pair verification CLI, and
  synthetic precreate/postcreate adversarial coverage for host/time/hash scope,
  owner baseline, candidate attachment, network continuity/properties, exact
  locked NEWS endpoints, and duplicate endpoint identities. Updated E8 README,
  technical spec, implementation prompt, and agent guidance. Targeted suite:
  20 passed; Ruff, py_compile, both schema JSON parses, and diff check passed.
  No production key/policy/collector/receipts exist; validator is not connected
  to the canonical fail-closed execution gate and performs no Docker/runtime IO.

## 1.3.493 — 2026-12-02, Europe/Moscow

- E8 generated-instance regression pins the exact NEWS attachment set for the
  externally owned `control` network to `profile-api` only; it rejects the
  editorial DB, initializer, poll/prepare workers and Postiz roles on that edge.
  The manifest now labels the old single-project external-network inventory and
  contradictory control declaration as fixture diagnostics, and lists the
  generated Compose artifact paths/producers/hashes as snapshot provenance only.
  Targeted full-merge/inventory suite: 8 passed; manifest JSON and diff check
  passed. External-network support remains fail-closed; no runtime/VM.

## 1.3.492 — 2026-12-02, Europe/Moscow

- Strengthened the two-project E8 regression to read the generated
  `control.yaml` and `instance.yaml` bytes from the captured snapshot, verify
  their recorded SHA-256 values, and assert distinct project names, exact owner
  service/network definitions, and the NEWS external-network reference without
  creation properties. Docs state the required owner-first inspection order
  and that this is not runtime authorization. Targeted inventory/provenance
  suite: 8 passed; manifest JSON and `git diff --check` passed. Owner network ID,
  receipt, and cross-project reachability remain unestablished; no runtime/VM.

## 1.3.491 — 2026-12-02, Europe/Moscow

- E8 production topology is now explicitly separated from the historical
  18-service single-project offline render. Manifest/docs require two Compose
  projects: the external control-plane owner creates its internal network; NEWS
  references it as external and contains only profile-api, news-poll-worker, and
  news-prepare. The 18-service render is classified as a synthetic model/
  dependency fixture; its contradictory control-network declaration is marked
  diagnostic only. Added a structural regression preventing this render from
  being treated as production acceptance. Targeted inventory/provenance suite:
  8 passed; diff check passed. External network execution support remains
  fail-closed; no owner ID/receipt, runtime or VM was fabricated/used.

## 1.3.490 — 2026-12-02, Europe/Moscow

- Hardened NEWS OpenCode child environment construction: every inherited key
  whose name begins case-insensitively with `OPENCODE_CONFIG` is removed, covering
  `_DIR`, `_CONTENT`, future selectors and mixed-case spellings. Regression checks
  verify the full selector family is absent while neutral `PATH` is retained.
  Focused RPC plus offline merged-Compose provenance tests: 14 passed, 1 Windows
  POSIX-mode skip; Ruff, py_compile, source-hash validation and diff check passed.
  No runtime/VM was started.

## 1.3.489 — 2026-12-02, Europe/Moscow

- Corrected the prior startup approach after checking the official V2 config
  discovery docs and upstream reports that `OPENCODE_CONFIG` is ignored. The
  wrapper now verifies the generated nested config and policy, atomically
  publishes byte-identical `/runtime/opencode.json`, clears ambient config
  variables and starts from `/runtime`. Runtime parent/config ownership, private
  modes, no-symlink source and trusted-existing-target rules are enforced; Docker
  image prepares `/runtime` 0700 owned by 10001:10001 for fresh named-volume
  copy-up. Focused tests: 14 passed, 1 Windows POSIX-mode skip; Ruff, py_compile,
  offline Compose provenance and diff check passed. The pinned OpenCode 2.0.17
  executable is unavailable on this host, so effective config/debug-config
  readback is still unverified. No runtime/VM was started.

## 1.3.488 — 2026-12-02, Europe/Moscow

- Resolved the E8 OpenCode startup review findings: the NEWS RPC wrapper now
  supplies the exact generated `OPENCODE_CONFIG` path and refuses to start when
  that file is missing or unsafe; Dockerfile initializes `/runtime/data` and
  assigns the fresh named-volume copy-up tree to UID/GID 10001:10001. Tests assert
  child argv/env, missing-config refusal, volume initialization and that neither
  RPC password nor synthetic gateway token reaches logs. Manifest source hashes
  were refreshed. Focused suite: 14 passed; Ruff, py_compile and diff check passed.
  No container/runtime/VM was started; fresh-volume behavior remains static
  Docker semantics evidence, not a live volume test.

## 1.3.487 — 2026-12-02, Europe/Moscow

- Corrected four stale E8 references: the README now labels the 28 November
  namespace-sharing observation as historical, TECHNICAL_SPEC describes the
  current offline split, IMPLEMENTATION_PROMPT assigns worker/sidecar networks
  precisely, and REUSE_MANIFEST preserves the old evidence with a dated scope
  note. Manifest stays incomplete. Documentation/contract-focused checks passed:
  30 tests; no runtime, VM, or production service was used.

## 1.3.486 — 2026-12-02, Europe/Moscow

- E8 reconciliation verification addendum: final focused canonical prestart,
  NEWS stack, downstream plan, RPC, full-merge provenance and model-editor suite
  completed **188 passed, 6 skipped**. The skips are Windows capability limits
  for symlink/POSIX metadata/openat semantics. Ruff, py_compile, manifest/schema
  JSON parsing and `git diff --check` all passed. The full merge check exercised
  only offline `docker compose config`; no daemon/runtime or VM was used. The
  candidate remains incomplete and non-executable.

## 1.3.485 — 2026-12-02, Europe/Moscow

- E8 NEWS RU OpenCode candidate now uses a NEWS-only pinned-binary RPC wrapper
  bound to an exact private `opencode_rpc` address, with sidecar-only token/config,
  separate access and session volumes, and direct worker/sidecar network
  attachments. Canonical prestart validation, downstream lock schema, and
  synthetic fixtures reject historical `network_mode: service:*`; docs distinguish
  the offline topology from missing external-owner/runtime proof. Focused E8
  canonical/network/RPC/merge/model-editor checks: 182 passed, 6 Windows
  capability skips; Ruff/compile/diff checks are recorded in the platform entry.
  Manifest remains incomplete, execution gate empty; no Docker runtime, VM, or
  real delivery was used.

## 1.3.484 — 2026-12-02, Europe/Moscow

- E8 security direction is now consistent across TECHNICAL_SPEC 1.0.11,
  IMPLEMENTATION_PROMPT 1.0.11, agent.md, README and manifest: the shared
  control-plane network/database stay owned by the separate control-plane
  project, while OpenCode must move to a dedicated `opencode_rpc` topology to
  avoid inherited DB/control routes. V2 namespace-sharing is historical
  candidate evidence only; external network owner inspection remains unsupported
  by the current lock. Final targeted merge test: 1 passed; Ruff, manifest JSON
  parse and `git diff --check` passed. No VM/runtime or external sends.

## 1.3.483 — 2026-12-02, Europe/Moscow

- E8 offline network graph now records and asserts both direct attachments and
  inherited OpenCode sidecar routes in the manifest and full-merge regression.
  README identifies the DB/control reachability as an open security blocker and
  preserves the shared control plane as an external owner; the contradictory
  `control` declaration is not treated as accepted. Full E8/Profiles/E1 Compose
  suite: 1,895 passed, 92 skipped, 1 Starlette/httpx deprecation warning. Skips
  cover unavailable PostgreSQL/service fixtures and Windows-only POSIX/symlink
  capabilities. No VM, Docker runtime, working server, or external send used.

## 1.3.482 — 2026-12-02, Europe/Moscow

- E8 NEWS RU offline Compose regression now pins every service-to-network edge,
  allowed network namespace mode, and the absence of `extra_hosts`/link routes.
  It also keeps all six external network owners explicitly unresolved, including
  the conflicting `control` declaration (`external=true`, `internal=true`), and
  requires the candidate-only status to remain closed. The focused pinned-host
  Compose render test passed (1 passed). Independent security review confirmed
  that OpenCode still inherits the worker's DB/control networks; architectural
  review confirms the shared control plane must remain externally owned. No VM,
  Docker runtime, production service, or external send was used; E8 remains
  incomplete.

## 1.3.481 — 2026-12-02, Europe/Moscow

- E8 Postiz provenance wording now distinguishes the pinned VM100 test image ID
  from a verified image receipt: the regression hash-snapshots and checks the E3
  README text, but does not parse receipt bytes or verify an image attestation.
  Added exact incomplete/candidate-only manifest status assertions. The completed
  root `scripts/check.py` run `20261202T111032Z-93fe0442` reported exact package
  `0.15.28`, installed-wheel 4/4 and 8,464 passed / 216 skipped / 0 failed or
  errors; its saved report marks PostgreSQL and live delivery as not requested.
  After the E8 wording and test changes, `git diff --check` was rerun separately.

## 1.3.480 — 2026-12-02, Europe/Moscow

- E8 canonical bind-root and secret-file hashing now repeats the full no-follow
  path walk after reading and binds the final path to the opened object's
  device/inode/mode/size/mtime/ctime; rename-and-replace regressions cover bind
  files, directory roots, and secret files. The A22 QGA loader now checks the
  volume UUID before/after, securely opens and verifies root:root
  `guest_capacity.py` bytes against a pinned SHA-256, checks parent permissions
  and pathname/fstat stability, then executes only those verified bytes. It
  emits allowlisted safe error codes without helper stderr/content. Focused E8
  tests: 60 passed, 9 skipped; Ruff, py_compile, helper pin consistency, and
  diff check passed. Windows skips the POSIX guest-loader execution harness;
  no runtime/VM/Compose was used and candidate/gate state remains unchanged.

## 1.3.479 — 2026-12-02, Europe/Moscow

- E8 offline NEWS RU merge now overlays the E1 Postiz test image with the
  receipt-bound E3 Postiz 2.26.0 VM100 test image ID. Added the E3 README
  receipt as hash-bound provenance, an exact rendered-image assertion, and a
  regression rejecting the prior E1 image digest. The canonical manifest stays
  incomplete: 17 service image pins and runtime effective-config receipts are
  still missing. Targeted E8 full-merge test: 7 passed; offline Compose config
  only, no container creation or runtime/VM activity.

## 1.3.467 — 2026-12-02, Europe/Moscow

- E8 A22 file/secret hash reads compare descriptor mtime/ctime before and after
  hashing, with a deterministic race regression. The protected `/srv/max-postiz-e1`
  parent must be root:root; explicit volumes require exact
  `<instance_id>_<logical_volume_key>` names, preventing overlapping instance-ID
  prefix collisions. Focused canonical tests: 38 passed, 5 Windows symlink/
  POSIX-mode skips. Later create-only revalidation remains mandatory; no runtime.

## 1.3.466 — 2026-12-02, Europe/Moscow

- E8 A22 bind and secret file hashing now compares device/inode, mode, size,
  mtime and ctime before/after reads and against the current path, rejecting
  same-size in-place changes detected during hashing. Added a deterministic
  metadata-race regression; focused tests are rerunning. Create-only source
  revalidation remains mandatory; no runtime/VM was used.

## 1.3.465 — 2026-12-02, Europe/Moscow

- E8 A22 bind-source pins now compare against computed bytes: a file uses its
  content SHA-256; a directory uses a deterministic digest of sorted relative
  paths, entry types, POSIX modes, and file hashes. Symlink and special-file
  entries are rejected. Explicit Compose volume names require the exact
  `<instance_id>_` prefix; unnamed volumes remain project-scoped. Added
  tampered file/tree and cross-instance volume-name regressions. Focused
  canonical tests: 35 passed, 5 Windows symlink/POSIX-mode skips. No runtime/VM.

## 1.3.464 — 2026-12-02, Europe/Moscow

- E8 A22 canonical prestart: reject host-backed/external named volumes and
  external networks without independent runtime evidence; bind sources now
  require symlink-free path resolution and containment under pinned roots.
  Secret files are read through a no-follow regular-file descriptor and checked
  for protected per-instance location, content SHA-256, owner/group and private
  mode; secret bytes are not emitted. Focused canonical tests: 31 passed, 4
  skipped because this Windows host cannot create symlinks or expose POSIX modes.
  No Docker/runtime/VM; production manifest remains incomplete.

## 1.3.463 — 2026-12-02, Europe/Moscow

- Документация фиксирует root `scripts/check.py` run
  `20261202T032555Z-acb50f11`: точный package 0.15.28, 4/4 wheel tests и все
  pre-pytest stages passed; root pytest 8,464 passed/216 skipped/0 failed/errors
  за 4,623.36 s. `postgres_requested=false`. Отделено от platform E8 suites;
  PostgreSQL, live services, runtime, VM и delivery acceptance не заявлены.

## 1.3.462 — 2026-12-02, Europe/Moscow

- E8 README, TECHNICAL_SPEC §10.1, prompt и agent.md синхронизированы с двумя
  раздельными scoped прогонами на 0.15.28: A22-N 135 passed/4 Windows skips;
  остальные E8 modules 442 passed/14 skips/1 warning. Добавлены команды, причины
  пропусков и ограничения. Root `scripts/check.py` ещё работает; production/runtime
  acceptance не заявлены. Наборы не суммированы.

## 1.3.461 — 2026-12-02, Europe/Moscow

- E8 A22-N: applied the same early duplicate network ID/name check in
  `validate_plan`, so mutated plan artifacts receive the stable collision code
  before a lock-definition mismatch. Test Writer is rerunning the focused suite;
  no runtime was launched.

## 1.3.460 — 2026-12-02, Europe/Moscow

- E8 A22-N: moved runtime network ID/name collision detection before expected
  definition comparison, so duplicate runtime names fail with the documented
  stable collision code instead of a later definition mismatch. Targeted tests
  are being rerun by Test Writer; runtime was not launched.

## 1.3.459 — 2026-12-02, Europe/Moscow

- E8 A22-N: runtime network evidence now fails closed if distinct logical
  networks share a Docker network ID or runtime name, both when building and
  validating a plan. The JSON Schema documents this cross-entry validator rule.
  Targeted regression is pending Test Writer; runtime was not launched.

## 1.3.458 — 2026-12-02, Europe/Moscow

- E8 A22-N: plan role records now use normalized service evidence, so a
  namespace-sharing sidecar reports its inherited logical network without
  acquiring a Compose endpoint. Replaced composed role schemas with explicit
  closed object schemas to validate inherited role fields while rejecting extras.
  Targeted pytest is pending Test Writer; runtime was not launched and the plan
  remains candidate-only.

## 1.3.457 — 2026-12-02, Europe/Moscow

- Синхронизированы E8 README, TECHNICAL_SPEC §10.1, implementation prompt и
  agent.md с downstream A22-N plan schema v2: image-key aliases/IDs, exact
  privileged/no-new-privileges, network definitions и attachments, runtime IDs,
  а также OpenCode namespace sidecar readback. Targeted tests pending Test Writer;
  production lock extension и runtime inspect evidence отсутствуют. Candidate-only,
  gate пуст; runtime не запускался.

## 1.3.456 — 2026-12-02, Europe/Moscow

- E8 downstream security: schema v2 binds each image key to its fixed local alias
  prefix (or direct llama-router image ID), explicitly rejects privileged services,
  and records Compose logical network mode separately from raw Docker
  `HostConfig.NetworkMode`. The OpenCode sidecar is accepted only as
  `service:news-prepare`, with `container:<target-id>`, inherited exact network
  evidence and no independent endpoints. Ruff, `py_compile`, JSON Schema validation
  and `git diff --check` passed; targeted pytest awaits Test Writer. Runtime was not
  launched; executable gate remains empty.

## 1.3.455 — 2026-12-02, Europe/Moscow

- E8 downstream A22-N: plan schema v2 требует точные bridge network definitions,
  options/IPAM/subnets и runtime network IDs/endpoint attachments; immutable lock
  хранит definitions и Compose service attachments без динамических Docker IDs.
  Проверки `security_opt: [no-new-privileges:true]` синхронизированы между Compose,
  HostConfig evidence, lock и plan. Ruff, `py_compile`, JSON Schema validation и
  `git diff --check` прошли. Targeted pytest передан Test Writer и не запускался;
  production network pins отсутствуют, candidate остаётся non-executable.

## 1.3.454 — 2026-12-02, Europe/Moscow

- Синхронизированы E8 README, TECHNICAL_SPEC, implementation prompt и agent.md
  с подтверждёнными targeted synthetic checks canonical prestart: четыре
  профильных модуля, 57 passed; Ruff, `py_compile` и `git diff --check` прошли.
  Это не полный project check и не production acceptance; runtime не запускался,
  production pins не подтверждены.

## 1.3.453 — 2026-12-02, Europe/Moscow

- Уточнена документация E8 canonical prestart: synthetic complete 15-service
  fixture и positive builder regression определены в
  `test_a22n_canonical_prestart.py`; результат targeted test ещё pending.
  Candidate остаётся `candidate_only` и не подтверждает production pins/runtime.
  `git diff --check` прошёл; тесты, код и runtime не менялись/не запускались.

## 1.3.452 — 2026-12-02, Europe/Moscow

- E8 NEWS capacity sampler: исправлена проверка ожидаемого пересечения API role
  и profile_api workload; теперь они обязаны ссылаться на один service, а иных
  пересечений быть не должно. Добавлена отрицательная регрессия mismatch.
  Targeted rerun ожидает freeze; Docker/runtime не запускались.

## 1.3.451 — 2026-12-02, Europe/Moscow

- E8 canonical prestart schema исправлена: ключи `roles` валидируются как Compose
  service names с дефисами, значения — как role names. Test Writer обнаружил
  отклонение до прохождения schema validation; после исправления targeted pytest
  и strict schema regression ожидают повторного прогона. Runtime не запускался.

## 1.3.450 — 2026-12-02, Europe/Moscow

- E8/A22-N на агенте 0.15.28: capacity sampler NEWS сверяет полный service
  inventory с pinned container/image IDs и включает UI, API и support services;
  legacy profile-map sampling сохранён. Оба prestart validator и их schemas
  требуют канонические ненулевые numeric UID:GID, закрывая варианты `00:...` и
  `0000:...`. `py_compile`, Ruff source check и `git diff --check` прошли;
  targeted pytest передан Test Writer и пока не выполнен. Full check, Docker,
  VM, runtime и внешние отправки не выполнялись.

## 1.3.449 — 2026-12-02, Europe/Moscow

- Синхронизированы E8 canonical prestart README, ТЗ, implementation prompt и
  agent.md: authoritative static path, incomplete checked-in manifest, отсутствующая
  synthetic positive builder fixture, узкий legacy helper и отдельный downstream
  candidate/gate. Указано, что inventory/pins/runtime остаются незавершёнными;
  только 0.15.28. Проверки: `git diff --check` и текстовая сверка. Код, VM,
  Docker и runtime не менялись/не запускались; acceptance не заявлена.

## 1.3.448 — 2026-12-02, Europe/Moscow

- E8 prestart fail-closed validation rejects malformed candidate service records and
  boolean CPU limits. Targeted tests: 23 passed; Ruff, py_compile and git diff --check
  passed. Static candidate remains unaccepted; no Docker/VM/runtime.
## 1.3.447 — 2026-12-02, Europe/Moscow

- E8 prestart contract: добавлены обязательный `no-new-privileges:true`, проверка
  канонических абсолютных mount targets и отказы на aliases/повторы после
  нормализации. Candidate остается статическим и non-executable. Targeted tests:
  21 passed; Ruff, py_compile, git diff --check прошли. Текущий E2 Compose и runtime
  builder не приняты; Docker/VM не запускались.
## 1.3.446 — 2026-12-02, Europe/Moscow

- E8/A22-N: добавлены отдельная prestart-lock schema и чистый статический
  candidate builder по Compose/bindings/lock. Проверяет полный inventory, roles,
  hash-pinned images и receipt SHA, mounts/network/ports/resources и hardening.
  Синтетические проверки: 16 passed; Ruff, py_compile, diff-check прошли. Кандидат
  остается non-executable; pins не выдумывались, Docker/runtime не запускались.

## 1.3.445 — 2026-12-02, Europe/Moscow

- Уточнён staged контракт A22-N: exact-hash one-time create authorization
  теперь явно связывает lock/Compose/argv/VM102 project/test-volume/service
  allowlists; зафиксировано, что lock не доказывает runtime, статический plan
  остаётся candidate, а create/inspect/rehearsal/72h ещё не выполнялись.
  Обновлены ТЗ, prompt, agent.md и D12 runbook. Проверка: `git diff --check`
  и сверка текста. Изменения кода и фактических pins/receipts ещё требуются;
  VM/runtime не запускались, VM112 off, D12 VM113 untouched, acceptance не заявлена.

## 1.3.444 — 2026-12-02, Europe/Moscow

- Уточнён контракт допуска E8/A22-N: immutable prestart lock, static
  non-executable candidate, отдельная create-only authorization для точного
  isolated VM102 проекта, stopped-resource inspect, separate synthetic rehearsal
  authorization и только затем возможный executable 72h plan. Зафиксировано,
  что контракт ещё требует кода/pins/receipts и ни одна фаза не принята.
  Обновлены ТЗ, промпт, agent.md и D12 runbook. Проверка: `git diff --check`;
  текстовая сверка. VM/runtime не запускались, VM112 off, D12 VM113 untouched;
  acceptance не заявлена.

## 1.3.444 — 2026-12-02, Europe/Moscow

- Уточнён staged fail-closed контракт E8/A22-N: reviewed immutable prestart
  lock; non-executable static candidate; отдельная exact-hash one-time
  create-only authorization на точный VM102 project/test-volume; inspect только
  stopped ресурсов; отдельная synthetic rehearsal authorization; независимый
  review/receipts перед executable 72h планом. Контракт требует новых code
  changes и actual pins/receipts; ни одна runtime фаза не выполнялась. Обновлены
  ТЗ, prompt, agent.md и D12 runbook. Проверка: `git diff --check` и текстовая
  сверка. VM/runtime не запускались, VM112 off, D12 VM113 untouched; acceptance
  не заявлена.

## 1.3.443 — 2026-12-02, Europe/Moscow

- Сверен локальный отчёт `data/check-runs/20261201T235833Z-fbff353a`:
  `scripts/check.py` — 8 464 passed, 216 skipped, 0 failed. PostgreSQL-проверки
  пропущены, поскольку `TEST_DATABASE_URL` не задан. Это только локальная
  проверка; VM/runtime и реальные отправки не выполнялись.

## 1.3.442 — 2026-12-02, Europe/Moscow

- E8/A22-N. Strict JSON reader blocks duplicate keys recursively in capacity journals
  and A22 bridge/guest evidence; regressions cover duplicate nested PSI keys and
  bridge fields. Targeted tests: 63 passed, 1 Windows skip; Ruff, py_compile and
  git diff --check passed. VM/runtime/OMV not used.

## 1.3.441 — 2026-12-02, Europe/Moscow

- E8/A22-N. Parser /proc/pressure теперь fail-closed для malformed/duplicate
  токенов. Legacy helper пропускает отсутствующий/некорректный PSI, сохраняя
  базовые counters; A22 остаётся обязательным. Проверки: 90 passed, 1 Windows skip;
  Ruff, py_compile, git diff --check прошли.

## 1.3.440 — 2026-12-02, Europe/Moscow

- E8/A22-N. Общий guest helper сохраняет работу без /proc/pressure; A22 observer
  отклоняет sample без PSI явным guest_pressure_missing. Финальные целевые E8
  проверки: 84 passed, 1 Windows skip; Ruff, py_compile и git diff --check прошли.

## 1.3.439 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлена CLI-регрессия --require-psi для legacy-журнала.
  Финальный targeted E8 прогон: 82 passed, 1 Windows skip; Ruff, py_compile и
  git diff --check прошли. VM/runtime/OMV не запускались.

## 1.3.438 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлен отдельный валидированный PSI путь и совместимый capacity summary.
  E8 targeted pytest: 81 passed, 1 Windows skip; Ruff, py_compile и git diff --check прошли.
  VM/runtime/OMV не запускались.

## 1.3.436 — 2026-12-02, Europe/Moscow

- E8/A22-N. Регрессия отсутствия внешних эффектов теперь охватывает как
  in-memory assembly, так и `build_from_files`, блокируя process, DNS и
  распространённые socket send/connect пути. `test_a22n_plan.py`: 48 passed;
  Ruff, `py_compile` и `git diff --check` прошли. VM/runtime не запускались.

## 1.3.435 — 2026-12-02, Europe/Moscow

- E8/A22-N. Усилены локальные регрессии plan builder: вместо поиска строк
  проверяется отсутствие subprocess/system/network вызовов при сборке; добавлена
  проверка, что SHA каждого исходного JSON равен hash точным входным байтам и
  меняется при изменении байтов. `test_a22n_plan.py`: 48 passed; Ruff,
  `py_compile` и `git diff --check` прошли. Только локальные unit tests; runtime
  и VM не запускались. Исполнительный план по-прежнему блокируется production lock.

## 1.3.434 — 2026-12-02, Europe/Moscow

- E8/A22-N. Standalone capacity observer CLI теперь проходит общий execution
  gate до trust preflight и до lock/output/journal/probe; missing, candidate,
  unknown и произвольный status блокируются. Read-only проверка identity/host
  pins сохранена отдельно. Targeted `test_a22n_external_observer.py`:
  24 passed, 1 Windows platform skip; Ruff, py_compile и `git diff --check`
  прошли. Live observer и VM не запускались.

## 1.3.433 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлен общий execution gate для NEWS RU shell runner и
  controller: пустой allowlist блокирует обе фазы до side effects. Observer
  теперь фатально проверяет pin/identity до lock и journal. Проверка SHA архива
  перенесена в общий preflight до setup/Docker/DB/editor/seed. Целевые проверки:
  26 passed, 1 platform skip; Ruff, py_compile и `git diff --check` прошли.
  Только локальные synthetic tests; runtime и VM не запускались.

## 1.3.432 — 2026-12-02, Europe/Moscow

- Синхронизирован порядок допуска E8/A22-N в ТЗ, промпте, agent.md и D12
  runbook: approved/reviewed full-stack security lock с UI/API pins и aliases,
  executable plan, observer identity receipt и guest helper, rehearsal, затем
  отдельное 72h окно. Документы фиксируют fail-closed отказ до side effects
  при неполном lock или неразрешённом status. Проверки: `git diff --check` и
  сверка формулировок/статуса с записями A22-N 1.3.427–1.3.431; VM/runtime не
  запускались. A22-N и D12 acceptance не заявлены; VM112 off, D12 VM113 не тронут.

## 1.3.431 — 2026-12-02, Europe/Moscow

- E8/A22-N. Обновлён статический тест NEWS RU runner под locked flow: SHA
  архива, сверка pinned image IDs и локальных tags, `dc config` перед
  `dc up -d --no-build`, без build/pull; default/non-RU `dc start` проверяется
  отдельно. Targeted тест: 1 passed; `git diff --check` прошёл. Runtime не запускался.

## 1.3.430 — 2026-12-02, Europe/Moscow

- E8/A22-N. NEWS RU controller теперь блокирует candidate, отсутствующий,
  неизвестный и любой пока не допущенный статус плана до Docker, runtime,
  наблюдателя и создания журнала. Добавлен тест с подменой побочных эффектов:
  4 варианта статуса остановлены без вызовов. Targeted `test_soak_controller.py`:
  12 passed; Ruff и `git diff --check` прошли. Остальные профили не менялись;
  статус A22 остаётся заблокированным.

## 1.3.429 — 2026-12-02, Europe/Moscow

- E8/A22-N. Candidate plan теперь требует hash-backed full-stack security
  contract в pinned lock, exact service inventory и runtime security evidence.
  Без текущего недостающего lock-блока build/validate возвращает
  `A22N_FULL_STACK_SECURITY_LOCK_REQUIRED`; вывод CLI помечен candidate-only.
  Монтирования fail-closed до утверждения per-service mount policy. Добавлены
  sender/socket/capability/device/namespace/command/user/read-only regressions
  и документация. Targeted pytest: 47 passed; Ruff, py_compile, JSON Schema и
  `git diff --check` прошли. Только synthetic fixtures; acceptance не заявлена.

## 1.3.428 — 2026-12-02, Europe/Moscow

- E8/A22-N. Сверена команда prepare с фактическим `soak_news_prepare.py`:
  NEWS RU требует `--russian-worker`, `--worker-readback` и `--pinned-models`;
  добавлены positive и missing-flag регрессии. Targeted pytest: 34 passed;
  Ruff, py_compile, JSON Schema и `git diff --check` прошли. Проверка только
  синтетическая; Docker, VM, OMV и runtime не запускались.

## 1.3.427 — 2026-12-02, Europe/Moscow

- E8/A22-N. Усилена проверка команд: только закреплённые Python executable,
  scripts и аргументы ingestion/prepare; проверяется instance, запрещены
  shell/code execution, split secrets и `--pinned-models`. Убрано повторное
  чтение lock; validate хеширует уже проверенные байты. Targeted pytest:
  32 passed; Ruff, py_compile, JSON Schema и `git diff --check` прошли.
  Только синтетическая проверка; текущий lock не содержит UI/API pins и
  подтверждённого alias для каждой службы, поэтому production plan fail-closed.
  Источник SHA — provenance, не attestations; 0.15.28 — декларация, live
  controller обязан независимо проверить wheel. Входы требуют защищённой
  staging-директории/ACL; hostile concurrent writers не поддерживаются.

## 1.3.426 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлены offline-сборщик и версия JSON Schema для однопрофильного
  NEWS plan: роли контроллера сопоставляются с точными Compose service,
  container ID, locked image ID, внутренними сетями и отдельными Postiz UI/API
  workload. Целевые синтетические проверки: 22 passed, 1 symlink skip.
  Не запускает Docker/VM/OMV; план требует независимых read-only артефактов и
  сам по себе не подтверждает живое состояние или запуск A22-N.

## 1.3.425 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлена регрессия, которая запускает только `docker compose config`
  и проверяет merged-модель: image pins сохранены, build directives отсутствуют,
  published ports не появились. Windows Docker Desktop Compose 5.5.1: тест прошёл.
  На VM102 тот же merge отдельно прошёл на Compose 2.40.3. Полный suite старого
  check run ещё выполняется и не включает эту последнюю регрессию.

## 1.3.424 — 2026-12-02, Europe/Moscow

- E8/A22-N. На VM102, Docker Compose 2.40.3, read-only выполнен `compose config`
  с фактическим порядком пяти Compose файлов. Проверена merged-модель: у всех
  пяти service build contexts удалены, все шесть нужных сервисов присутствуют,
  published ports отсутствуют. Ни один сервис или сеть не создавались;
  временные файлы удалены. Полный check ещё выполняется.

## 1.3.423 — 2026-12-02, Europe/Moscow

- E8/A22-N. Runner повторно потоково сверяет staged archive SHA-256 по lock
  перед запуском. На VM102 helper подтвердил 440 302 464 байта и SHA
  `8ce5b251…13b5`; тест также отклоняет изменённые байты. Целевой набор:
  33 passed, 5 platform skips; `bash -n`, `py_compile`, `git diff --check`
  прошли. Сервисные контейнеры не запускались; полный check не завершён.

## 1.3.422 — 2026-12-01, Europe/Moscow

- E8/A22-N. NEWS RU runner теперь использует закреплённые R24 worker/gateway
  образы, проверяет их image ID и не пересобирает перед запуском. Проверка
  image source в VM102 через временные контейнеры `--network none`: 28 файлов
  worker и один gateway-файл совпали по SHA с текущими Dockerfile COPY,
  `max-postiz-agent==0.15.28`. Compose overlay сбрасывает build у этих ролей.
  Целевые тесты: 32 passed, 5 platform skips; shell syntax, py_compile,
  `git diff --check` прошли. Сервисы A22-N ещё не запущены.

## 1.3.421 — 2026-12-01, Europe/Moscow

- E8/A22-N. Дополнительно выполнена ограниченная Linux-проверка именно на
  VM102: contention lock завершился `A22N_LOCK_TIMEOUT` за 150 мс, затем
  повторное получение прошло. Временный каталог на VM102 удалён. Это изолированная
  проба блокировки, не запуск capacity observer и не начало A22-N. Целевой набор
  Windows — 32 passed, 5 платформенных skips; полный scripts/check.py продолжается.

## 1.3.420 — 2026-12-01, Europe/Moscow

- E8/A22-N. Файловые блокировки observer переведены на bounded non-blocking
  ожидание; зависший параллельный экземпляр теперь приводит к явному отказу.
  Целевые проверки: 32 passed, 5 skipped на Windows (symlink, POSIX mode/flock).
  `py_compile` и `git diff --check` прошли. Полная `scripts/check.py` всё ещё
  выполняется и стартовала до текущих observer-правок.

## 1.3.419 — 2026-12-01, Europe/Moscow

- E8/A22-N. Исправлен внешний capacity observer: этапы проб ограничиваются
  монотонным дедлайном слота, повтор пропускается при недостатке времени,
  пропуск или превышение интервала закрывает окно с ошибкой. Добавлены
  регрессии дедлайна retry. Целевой набор: 32 passed, 4 skipped из-за
  ограничений Windows на symlink/POSIX mode; bash syntax и py_compile прошли.
  Полный `scripts/check.py` остаётся в работе и не подтверждает последние правки.

## 1.3.418 — 2026-12-01, Europe/Moscow

- E8/A22-N. Зафиксировано раздельное состояние VM102 и действующего D12
  VM113: read-only проверены UUID/свободное место тестового тома, пять image ID,
  отсутствие контейнеров и отсутствие гостевого observer helper. Документация
  явно указывает, что внешний observer пока fail-closed и 72-часовое окно
  не запущено. Локальные проверки A22: 30 passed, 4 skipped из-за ограничений
  Windows на symlink/POSIX mode. Полная `scripts/check.py` остаётся в работе;
  она стартовала до последних изменений и не считается финальной проверкой.

## 1.3.417 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. Для отдельного стенда A22-N добавлены manifest образов и
  Compose override для проверенного b12649 runtime; основной Compose и
  исторические проверки VM113 не изменены. Русский fixture выбирает override.
  Целевые тесты: 26 passed, 1 пропуск из-за недоступного PostgreSQL.
  Полный `scripts/check.py` для нового HEAD будет выполнен отдельно.

## 1.3.416 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. `scripts/check.py` run
  `20261201T185119Z-fc82d637` завершился со статусом passed: все девять
  этапов, включая wheel, lint, format, JavaScript, browser, pytest и diff.
  Pytest: 8464 passed, 216 skipped, 0 failed; установленный wheel: 4/4.
  Пропуски включают Linux-only проверки, не настроенный `TEST_DATABASE_URL`
  и ограничения symlink на Windows. Код в run совпадает с текущим HEAD;
  commit `2a7c7d8` после старта менял только документацию.

## 1.3.415 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На выделенный том VM102 Inspur перенесены полные Qwen и
  Ministral; обе контрольные суммы и размеры совпали с `models.lock.json`.
  Архив пяти образов R24 перенесён с VM100 и сверён по SHA-256; образы
  загружены и их ID проверены. Для CPU runtime проверены SHA бинарника,
  версия llama.cpp b12649/commit `1f8baae28` и отсутствие неразрешённых
  библиотек через `ldd`.
- При read-only проверке выяснилось, что `compose.llama-router.yaml`
  ссылается на образ `22db9ee2…`, которого нет в загруженном комплекте;
  доступный образ R24 `fa7f1062…` пока не закреплён в Compose. Полный стек
  не запущен до согласования и проверки этого pin. A22-N не начат, реальные
  отправки отсутствуют, VM113 и VM112 не менялись.
- `scripts/check.py` `20261201T185119Z-fc82d637` остаётся активным на
  pytest (~96% на момент записи); он начат до HEAD `2a7c7d8` и не является
  проверкой текущего HEAD.

## 1.3.414 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На тестовой VM102 Inspur подключён отдельный ext4-том
  50 GiB. Разовая внешняя проба QGA подтвердила отдельное устройство,
  свободные байты, inode и OOM=0. 72-часовой прогон ещё не запущен.

## 1.3.413 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На VM100 R24 прошёл от русского RSS до двух
  синтетических подтверждений, по одному для MAX и Telegram.
  Подтверждены ноль переводов и отсутствие повтора. Для A22-N добавлены
  72 разные часовые партии RSS и проверка учёта зеркала.
  41 целевой тест прошёл, один требует PostgreSQL. Отдельное 72-часовое
  окно ещё открыто. Реальных отправок не было.

## 1.3.412 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS RU R23 сохранил дату и ограничение источника.
  Проверка заблокировала противоречивый ответ ревьюера с true и непустым
  списком замечаний. Уточнено назначение списка замечаний. 44 целевых
  теста прошли, один требует PostgreSQL. Отправок в R23 не было,
  сквозная репетиция нового материала запущена. Почасовой контроллер
  и проверка журнала получили отдельный режим NEWS RU. Проверены
  48 тестов, один требует PostgreSQL. Стенд A22-N ещё не запущен.

## 1.3.411 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. В R22 независимое ревью приняло точную дату. Read-only
  копия PostgreSQL подтвердила отдельный отказ проверки чисел и ноль
  отправок. Инструкция редактора сохраняет исходное написание дат
  и количеств. 44 целевых теста и Ruff прошли, один тест требует
  PostgreSQL. Сквозная проверка нового сюжета проводится отдельно.

## 1.3.410 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. ТЗ, промпт и D12 runbook закрепляют отдельную
  72-часовую приёмку первого NEWS RU. Проверены ссылки и согласованность
  порогов, нагрузки и правил синтетических отправок. Новый приёмочный
  прогон остаётся открытым, действующее окно VM113 не прервано.

## 1.3.409 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Разобран отказ NEWS RU R21: дата события есть во входе
  и черновике, запись llama.cpp подтверждает отсутствие усечения.
  Инструкция независимой проверки требует сверки эквивалентных дат
  и точных фрагментов для замечаний. Новый синтетический сюжет
  проверяет дату и существенное ограничение источника. Локально
  44 теста прошли, отдельный тест PostgreSQL прошёл на VM102.
  Ruff прошёл. Модельная приёмка нового сюжета проводится отдельно.

## 1.3.408 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На VM102 нативный Postiz 2.26.0 подтвердил чтение
  финансовой сводки, reload, 404 чужого профиля и отзыв прав на событие.
  В PostgreSQL 17.11 сохранились две исторические оценки и один конфликт.
  Подтверждены ноль отправок и удаление временных контейнеров и сети.
  Проверка использовала тестовую точку входа профильного API.

## 1.3.407 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Финансовый стенд использует выделенные роли
  импорта, чтения и управления и штатный синтетический storage admission.
  На VM102 прошли браузерное чтение с reload, изоляция и отзыв прав при
  PostgreSQL 17.11 и компонентах Postiz 2.26.0. Ruff и Bash syntax прошли.
  Нативный Postiz и подтверждение актуальных источников остаются открытыми.

## 1.3.406 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На VM102 прошли 75 финансовых и 42 трендовых теста
  с PostgreSQL 17.11, все без пропусков. Подтверждены отдельные роли,
  неизменяемая история, конфликты и воспроизводимый score из снимка.
  Контейнер и Unix socket удалены. Реальные источники и полный
  маршрут текущего Postiz остаются открытыми.

## 1.3.405 — 2026-12-01, Europe/Moscow

- NEWS RU, агент 0.15.28. В новой синтетической репетиции редактор
  выбирает один факт, сохраняет его ограничения и явную атрибуцию.
  Рецензент отличает отсутствующее в источнике поле от утраты
  существенного условия. 67 целевых тестов прошли, два требуют
  выделенной PostgreSQL. Сквозная проверка остаётся открытой.

## 1.3.404 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Полный PostgreSQL-прогон VM101 на `9e450a2` прошёл
  8 682 теста, девять пропущены из-за cgroup v2 и PowerShell. На VM102
  четыре A19-теста прошли на PostgreSQL 17.11 без внешней сети. R20
  на VM100 сохранил отказ ревью, ноль переводов и dispatch. Сквозная
  приёмка NEWS RU остаётся открытой.

## 1.3.403 — 2026-12-01, Europe/Moscow

- NEWS 0.15.28. Добавлена отдельная Compose-роль предпроверки архива
  с read-only томами, приватной сетью БД и точными правами на шесть полей.
  На VM102 удержан исходник с одной ссылкой. Отвергнуты superuser,
  право записи столбца и доступ к claims. 89 локальных тестов прошли,
  три пропущены без функций Linux или отдельной PostgreSQL. Purge открыт.

## 1.3.402 — 2026-12-01, Europe/Moscow

- NEWS RU, агент 0.15.28. Изолированная репетиция использует отдельный
  короткий промпт с примером пересказа, точной цитаты и проверки по снимку.
  Новый синтетический сюжет посвящён доступным экскурсиям. 67 целевых
  тестов прошли, два требуют выделенной PostgreSQL. Сквозная приёмка открыта.

## 1.3.401 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. C05 закрывает гонку удаления с pin, ссылкой на права
  и созданием ревизии. Все три сбоя воспроизведены до исправления.
  На VM102 прошли 47 тестов с отдельной PostgreSQL. На Windows 44 целевых
  теста и три пропуска. NEWS RU R19 сохранил отказ из-за перепечатки
  с нулём переводов и dispatch. Общий writer barrier и доставка открыты.

## 1.3.400 — 2026-12-01, Europe/Moscow

- NEWS, агент 0.15.28. Предварительная проверка сверяет точный объект
  в архивном пакете и текущие ссылки в PostgreSQL read-only. Точные,
  исторические неопределённые и конфликтующие ссылки удерживают исходник.
  На VM102 прошли 89 тестов, включая новую ссылку после плана и отказ
  при недоступном архиве. На Windows 86 тестов и три пропуска.
  Удаление требует отдельного writer barrier и C05-авторизации.

## 1.3.399 — 2026-12-01, Europe/Moscow

- NEWS v10, агент 0.15.28. На VM102 восстановлены PostgreSQL 17.11
  в отдельный контейнер и архив C05 в новый каталог. Совпали наблюдение,
  ревизия, квитанция и SHA-256. Повтор не создал дубль, исходный
  `blocked_unknown` сохранился. Временные БД удалены.
  Проверки авторизатора purge, отдельного хранилища и VM113 ещё открыты.

## 1.3.398 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Схема NEWS v10 сохраняет ревизию C05 и ID квитанции
  в транзакции наблюдения. Миграция с закреплённого v9 сохраняет прежние
  строки с NULL в новых полях. На VM102 прошли 90 тестов с PostgreSQL 17.11
  и ещё 90 проверок предыдущего NEWS-снимка на отдельной временной БД.
  Проверки авторизатора purge и приёмка VM113 остаются открытыми.

## 1.3.397 — 2026-12-01, Europe/Moscow

- NEWS RU, агент 0.15.28. Редактор и рецензент получают точное время
  публикации источника в UTC вместе с исходным timestamp. Replay сверяет
  оба контекста и сохраняет совместимость с прежними журналами. Уточнена
  атрибуция и область ревью, добавлен новый синтетический сюжет. 67 целевых
  тестов прошли, два требуют отдельной PostgreSQL. Сквозная приёмка открыта.

## 1.3.396 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. C05 проверяет текущий объект и SHA-256 перед выдачей
  квитанции захвата исходника. Повреждение, отсутствие и purge блокируют
  повтор захвата, прежняя квитанция сохраняется. На VM102 прошли 63 теста,
  на Windows прошёл 61 тест и пропущены два Linux-теста.
  NEWS RU R18 на VM100 сохранил отказ ревью,
  ноль переводов и dispatch. Сквозная приёмка и авторизатор purge открыты.

## 1.3.395 — 2026-12-01, Europe/Moscow

- C05, агент 0.15.28. Добавлена перепроверка запечатанного импорта с
  maintenance read scope. Манифест, записи и текущие байты проверяются
  через SQLite read-only. На VM102 подтверждены 8 МиБ с read-only ext4 и
  отказ при неверном хеше манифеста. Повреждение и отсутствие объекта
  блокируют проверку. На VM102 прошли 40 тестов, на Windows 38 и два пропуска.
  Подключение авторизатора purge остаётся открытым.

## 1.3.394 — 2026-12-01, Europe/Moscow

- C05, агент 0.15.28. Завершение purge удерживает блокировку SQLite
  после записи намерения. Одновременный повтор возвращает ту же квитанцию.
  На VM102 прошли 40 тестов, на Windows 38 и два Linux-пропуска.
  В рабочем контуре purge остаётся выключенным до подключения авторизатора.

## 1.3.393 — 2026-12-01, Europe/Moscow

- C05, агент 0.15.28. На Linux запись об удалении объекта фиксируется
  после синхронизации каталога. При ошибке синхронизации попытка остаётся
  в `purging`, повтор завершает ту же операцию с прежней авторизацией.
  На VM102 прошли 39 тестов, включая управляемый сбой синхронизации.
  На Windows прошли 37 тестов, два Linux-теста пропущены.
  Подключение авторизатора к рабочим данным остаётся открытым.

## 1.3.392 — 2026-12-01, Europe/Moscow

- NEWS RU, агент 0.15.28. Сохранён отказ независимой проверки R17 на VM100.
  Подтверждены завершение классификации, черновика и ревью, ноль переводов и
  отправок. Для нового синтетического сюжета уточнена проверка утверждений,
  причинных связей, дат и области проверки перепечатки. 40 локальных тестов
  прошли, два теста пропущены без отдельной PostgreSQL. Сквозная приёмка открыта.

## 1.3.391 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Одноразовая роль C05 удаляет проверенные staging-фрагменты
  одной завершённой загрузки в синтетическом экземпляре. На VM102 Compose
  удалил 32 фрагмента, повтор удалил ноль. На копии ext4 освобождены
  8 392 704 байта и 33 inode при точном хеше объекта и прежней квитанции.
  37 тестов прошли локально, один Linux-тест пропущен. На VM102 прошли
  35 тестов C05 и архива. Purge исходных объектов остаётся отдельной задачей.

## 1.3.390 — 2026-12-01, Europe/Moscow

- D10–D12, агент 0.15.28. На VM102 C05 восстановил объект 8 МиБ после
  read-only перемонтирования ext4. Совпали ID, ревизия и SHA-256. Исходник
  сохранён. Измерены 8 МиБ в объекте и 8 МиБ в 32 завершённых staging
  фрагментах. Файловые системы стенда находятся на одном диске ВМ.
  Проверка авторизации и освобождения места остаётся открытой.

## 1.3.389 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. D10–D12 пересчитывает возраст отчёта о хранилище
  при подготовке и повторной проверке предложения. Истёкшие и будущие
  отметки отклоняются. Возраст backup и restore учитывает прошедшее
  с формирования отчёта время. По 88 тестов прошли локально и на
  VM102, Ruff прошёл. Подтверждение фактического удаления открыто.

## 1.3.388 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS RU уточняет корневую форму JSON классификатора.
  На VM100 модель вернула обёртку `task_type/result`. Сохранены
  `blocked_unknown`, ноль черновиков и отправок. 32 целевых теста прошли.
  Приёмка нового промпта с моделями остаётся открытой.

## 1.3.387 — 2026-12-01, Europe/Moscow

- E3. Проверен перенос схемы Postiz 2.26.0 без строк данных. Четыре
  профиля VM100 дали одинаковый хеш схемы. На VM102 восстановлены
  88 пустых таблиц, колонка часового пояса и пять индексов.
  Новый тестовый владелец прошёл регистрацию и вход в изолированном
  стеке. В БД одна учётная запись и ноль публикаций. VM113 ждёт D12.

## 1.3.386 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Для изолированного CPU-роутера доступен контекст 6144
  токена. По умолчанию остаётся 4096. На VM100 прежний контекст обрезал
  JSON Ministral, что подтвердили исходный ответ и журнал llama.cpp.
  Зафиксирован `blocked_unknown` без отправок. 41 тест и Ruff прошли,
  один тест пропущен без PostgreSQL. Приёмка нового режима открыта.

## 1.3.385 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Полный `scripts/check.py --postgres` на VM101 дал
  8681 успешный тест, один отказ в Linux-фикстуре и девять пропусков.
  Все 68 проверок изолированной PostgreSQL прошли. Исправлена установка
  публичных прав у одноразовой фикстуры независимо от `umask`.
  До правки отказ воспроизведён на VM102. После правки прошли 114 Linux-тестов
  readiness и Ruff. Полный повтор на исправленном коммите остаётся открытым.

## 1.3.384 — 2026-12-01, Europe/Moscow

- E3. Архив четырёхпрофильного стенда импортирован на VM102. У всех
  шести образов совпали идентификаторы, архитектура и порядок слоёв.
  В контейнере API без сети подтверждён агент 0.15.28. Импорт и
  браузерная проверка на VM113 открыты до окончания D12.

## 1.3.383 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Для синтетического NEWS RU задан штатный предел тела
  360 символов вместе со ссылкой. На VM100 более подробный исходник снова
  оказался полностью скопирован Qwen. Новый формат проверяет короткую
  заметку с доказательствами. Прошли 78 тестов и Ruff, два теста PostgreSQL
  пропущены локально. Положительная приёмка остаётся открытой.

## 1.3.382 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На VM100 Ministral ответил за 496,099 с. Перепечатка
  удержана как `review_required`, отправок нет. Для нового синтетического
  NEWS RU подготовлен более подробный исходник и уточнены правила пересказа.
  78 тестов и Ruff прошли, два теста пропущены без PostgreSQL. Сквозная
  положительная приёмка остаётся открытой.

## 1.3.381 — 2026-12-01, Europe/Moscow

- E3. Для повторной приёмки собраны шесть образов с изолированной VM100,
  включая Postiz 2.26.0 и API агента 0.15.28. На диске D сверены SHA-256
  архива, шесть OCI-идентификаторов и 123 объекта. Загрузка и запуск на
  VM113 остаются после окна D12.

## 1.3.380 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Worker NEWS RU и проверка E8 удерживают полную перепечатку
  исходника даже при положительном ответе модели. На read-only копии VM100
  подтверждены `NEWS_SOURCE_REPRINTED`, неизменная ревизия и ноль отправок.
  88 тестов и Ruff прошли, два теста PostgreSQL пропущены локально.
  Положительная сквозная приёмка остаётся открытой.

## 1.3.379 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Изолированный NEWS RU получает 900 с на ответ OpenCode
  в пределах часовой проверки. Предыдущий прогон на VM100 сохранил
  `blocked_unknown` через 600,120 с и ноль отправок. Остальные режимы
  используют прежний лимит. 70 тестов и Ruff прошли, два теста PostgreSQL
  пропущены локально. Положительная приёмка остаётся открытой.

## 1.3.378 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS сверяет HTTP-статусы, длины и SHA-256 ответов OpenCode,
  связи сессии и неизменность файлов при повторном чтении квитанций.
  53 локальных теста прошли, один требует отдельной PostgreSQL. Ruff прошёл.
  Копия БД VM100 подтвердила воспроизводимость исторического отказа.
  Положительная сквозная приёмка остаётся открытой.

## 1.3.377 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На отдельной копии PostgreSQL с VM100 повторно проверены
  отказ NEWS RU из-за полной перепечатки, неизменная ревизия и квитанция
  Ministral. Копия обслуживала только чтение. Подтверждены ноль новых
  вызовов моделей, согласований и отправок. Положительная приёмка открыта.

## 1.3.376 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS RU уточняет самостоятельный пересказ и независимую
  сверку по сохранённому исходнику. Шесть CPU на VM100 дали полный ответ
  Ministral за 435,491 с. Рецензент подтвердил, что черновик перепечатал
  исходник. Сохранены `review_required`, один черновик и ноль отправок.
  Три целевых теста прошли. Положительная сквозная проверка остаётся открытой.

## 1.3.375 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Для изолированной VM100 добавлен бюджет шести CPU и
  потоков llama.cpp. Прежние бюджеты 2 и 4, точные артефакты и лимит
  памяти сохранены. Прошли 12 тестов и Ruff.
- Предыдущий прогон на четырёх CPU зафиксировал `blocked_unknown` через
  600,113 с после привязки сессии, без сохранённого черновика и отправок.
  Проверка шести CPU пока открыта.

## 1.3.374 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На VM102 изолированная PostgreSQL 17.11 подтвердила 106
  проверок реестра, API, NEWS-хранилища и обработчика без пропусков.
  Контейнер удалён, SHA-256 JUnit сверён. Полный `scripts/check.py --postgres`
  на VM101 продолжается.

## 1.3.373 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Промпт синтетического NEWS RU требует полный URL источника
  в теле заметки. Предыдущий черновик прошёл дословную проверку утверждений,
  но получил `MISSING_SOURCE_LINK`. Локально прошли три целевых теста.
  Проверка уточнённого промпта с моделями остаётся открытой.
- На VM102 изолированный Linux-прогон C05 и платформы подтвердил 39
  целевых тестов и 1648 тестов profiles/E8 на закреплённом wheel. Пропущены
  42 теста без отдельных БД или сервисных фикстур. Отправок не было.

## 1.3.372 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. C05 закрывает SQLite-соединение сразу после завершения
  транзакции. Регрессия воспроизвела открытое соединение до правки.
  Целевые проверки C05: 39 прошли. Прогон profiles и E8: 1615 прошли,
  75 пропущены из-за изоляции БД, требований Linux и возможностей Windows.
  Ruff и проверка diff прошли. Повтор C05 на VM113 остаётся после D12.

## 1.3.371 — 2026-12-01, Europe/Moscow

- ТЗ и промпт E3 отражают подтверждённую на VM100 четырёхпрофильную проверку
  агента 0.15.28 с тестовым Postiz 2.26.0. Сверены SHA-256 архива и состав
  квитанций. Повтор на VM113 остаётся после D12.

## 1.3.370 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Синтетический NEWS RU задаёт модели дословные цитаты для
  каждого утверждения. Стенд записывает SHA-256 промпта и сверяет его до
  запуска моделей. Правила проверки черновика сохранены.
- VM100 показала `CLAIM_NOT_IN_BODY` на точном черновике Qwen. Локально
  прошли 45 тестов, два пропущены без отдельной PostgreSQL. Ruff и `bash -n`
  прошли. Синтетическая доставка с уточнённым промптом требует живой проверки.

## 1.3.369 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS сверяет исходный ответ модели отдельно от добавленных
  Hub проверок. Подтверждённый отказ редактора сохраняет `review_required`.
- На VM100 редакционная проверка завершилась на четырёх CPU с отказом.
  Read-only копия PostgreSQL подтвердила ревизию, отказ и ноль отправок.
  Для нового прогона подготовлен однозначный синтетический источник.
  88 локальных проверок прошли, приёмка синтетической доставки открыта.

## 1.3.368 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. На VM100 проверена миграция Finance v3 → v4
  в одноразовой PostgreSQL 16.15. Неверный хеш схемы отклонён.
  Исторические факты и конфликт сохранены, попытка UPDATE отклонена.
- Новый ingest batch получил квитанцию допуска, повтор сохранил один
  новый факт и одну партию. Сценарий Finance с моделями остаётся открытым.

## 1.3.367 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Роутер E2 поддерживает явный выбор двух или четырёх
  CPU. Лимит Compose и число потоков совпадают. По умолчанию остаются два CPU.
- VM100. При двух CPU независимая проверка Ministral достигла лимита
  600 секунд. Предыдущая попытка закрылась как `blocked_unknown` без
  черновика и отправок. 13 проверок прошли. В новом прогоне Docker подтвердил
  четыре CPU, четыре потока и здоровый статус worker. Результат моделей открыт.

## 1.3.366 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS проверяет advisory lock с обеими беззнаковыми
  половинами ключа. Проверка выполняется на входе цикла и вокруг вызова модели.
- На VM100 PostgreSQL 16.15 подтвердил здоровый статус при реальном lock
  и отказ после освобождения. Шесть проверок на VM100 и 63 локально прошли.
  Текущий модельный прогон был запущен до обновления.

## 1.3.365 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. E8 сохраняет сводку состояний и событий попытки NEWS
  перед удалением временного PostgreSQL. Отчёт содержит коды причин и счётчики.
- VM100. Read-only запрос к текущей фикстуре подтвердил одну попытку
  `model_started` и две языковые квитанции. Локально 25 проверок прошли,
  одна требует PostgreSQL. Завершение сквозного прогона открыто.

## 1.3.364 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. E8 передаёт скрипт повторного прохода через stdin.
  Worker ставится на паузу после сверки и до синтетической отправки.
- VM100. Docker отклонил `docker cp` для read-only rootfs. Запуск точного
  CLI через stdin прошёл в отдельном контейнере без сети. 25 локальных
  проверок прошли, одна требует PostgreSQL. Полный повтор после черновика открыт.

## 1.3.363 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS RU запрашивает JSON у обеих моделей. Для Qwen
  допускается единственная опция шаблона `enable_thinking=false`.
- VM100. SSE вернул HTTP 200, но прежний ответ Qwen содержал пояснение
  после JSON. Строгий разбор сохранил блокировку без черновика.
  56 локальных проверок прошли. Проверка нового ответа модели открыта.

## 1.3.362 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Шлюз NEWS передаёт поток SSE сразу по мере получения.
  Лимит байтов и слот параллелизма действуют до конца запроса.
- VM100. Предыдущий запуск завершился транспортной ошибкой OpenCode,
  сохранил `blocked_unknown` и не создал черновик. Восемь локальных тестов
  шлюза прошли, включая обрыв и превышение размера. Новый прогон открыт.

## 1.3.361 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS worker читает реестр в read-only сеансе с autocommit,
  чтобы не удерживать блокировки таблиц на время inference.
- На VM100 PostgreSQL 16.15 подтвердил read-only, ограничение видимости
  своим профилем и состояние соединения IDLE после чтения. 62 локальные
  проверки прошли, 12 требуют тестовой PostgreSQL. Сквозной прогон продолжается
  на предыдущем образе.

## 1.3.360 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. NEWS фиксирует попытку отдельной транзакцией PostgreSQL
  до первого вызова модели. Worker и аудит повтора приведены
  к явным границам транзакций.
- VM100. Две проверки PostgreSQL 16.15 подтвердили видимость попытки до
  inference, сохранение `blocked_unknown` и отсутствие повторного вызова.
  Сквозной прогон с моделями требует проверки исправленного контейнера.

## 1.3.359 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Шлюз NEWS принимает точное значение `store: false`
  от OpenCode 2.0.17 и удаляет поле до передачи запроса модели.
- Исходный HTTP 422 воспроизведён на VM100 с native-клиентом.
  43 локальные проверки прошли, включая отказ для других значений.
  Сквозная приёмка с моделями проверяется на отдельной фикстуре.

## 1.3.358 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Исправлен запуск Docker Compose для NEWS RU. Контексты
  сборки разрешаются от корня проекта, файлы роутера берутся из указанного
  комплекта, внутренняя сеть моделей создаётся до запуска сервисов.
- VM100. Офлайн-сборка llama.cpp b12649 и подготовка фикстуры PostgreSQL 16.15
  прошли. Девять проверок конфигурации и изоляции прошли локально.
  Сквозной прогон с моделями проверяется отдельно.

## 1.3.357 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Подготовка Finance E8 выдаёт отдельные роли записи и чтения,
  сохраняет закреплённый хеш политики источников и удаляет временный DSN
  настройки финансовой БД. Shell-стенд делегирует создание Hub DSN seeder.
- На VM100 штатный seeder на временном PostgreSQL 17.11 закрепил 72 партии
  и сохранил один факт с квитанцией при допуске. Повтор первого часа и
  отказ будущего часа подтверждены. Приёмка Docker с моделями остаётся открытой.

## 1.3.356 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Исправлена совместимость ответа S04 с закреплённой схемой.
  Квитанция допуска хранится вместе с выдачей claim в PostgreSQL.
- Финансовая роль сохраняет историю без UPDATE. Аудит пропускает штатные
  привилегии PostgreSQL и по-прежнему отклоняет посторонние гранты.
- VM100. Синтетическая матрица PostgreSQL 17.11 прошла 39 сценариев,
  ещё два финансовых сценария прошли на отдельных кластерах. Общая
  проверка с PostgreSQL и приёмка Finance через штатный E8 остаются открытыми.

## 1.3.355 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Проверка версии OpenPGP-образа перенесена перед
  копированием артефактов. Фикстуры NEWS на Linux явно задают права DSN.
- VM100. Полный `profiles + E8` прошёл 1 635 тестов, 40 пропущены
  по условиям фикстур. Отдельно прошли 76 тестов PostgreSQL 17.11
  и офлайн-сборка. В E7 отражена уже подтверждённая синтетическая
  проверка выбора темы на VM113. Приёмка после окна D12 остаётся открытой.

## 1.3.354 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлен отдельный контейнер проверки OpenPGP
  с шестью закреплёнными пакетами Debian. Ключевое кольцо и открытые
  файлы размещаются в приватном tmpfs.
- VM100 подтвердила офлайн-сборку и проверку семи компонентов NEWS.
  Подменённый пакет, неверный SHA и подмена путей отклонены.
  Рабочие ключи и приёмка VM113 остаются открытыми.

## 1.3.353 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Каталог принимает шифрованную копию OpenPGP
  после независимой подписанной проверки D10 и сохраняет все зависимости.
- VM100 подтвердила 35 целевых Linux-тестов и выпуск каталога для
  семикомпонентного шифрованного архива NEWS. Контейнер GnuPG,
  рабочие ключи и приёмка VM113 остаются открытыми.

## 1.3.352 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Выпуск каталога добавляет проверенную копию
  к закреплённому подписанному предшественнику. Отдельная Compose-роль
  публикует ревизию под общей блокировкой с ротацией.
- VM100 подтвердила 32 целевых Linux-теста и публикацию двух копий
  с сохранением всех восьми объектов. Шифрованное рабочее хранилище
  и приёмка VM113 остаются открытыми.

## 1.3.351 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Первый каталог ротации выпускается отдельной
  Compose-ролью после проверки архива D10 и его трёх квитанций.
  Ключ подписи каталога отделён от ключа свидетеля.
- VM100 подтвердила 17 целевых Linux-тестов и выпуск каталога для
  семикомпонентного архива NEWS. Последующие ревизии для новых копий,
  шифрованное рабочее хранилище и приёмка VM113 открыты.

## 1.3.350 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Отдельная Compose-роль применяет один закреплённый
  пакет ротации синтетического архива. Под блокировкой проверяет каталог,
  сохраняет durable intent и подписанного преемника, затем удаляет объект
  и фиксирует квитанцию.
- VM100 подтвердила 24 целевых теста и SIGKILL после смены каталога.
  Повтор сохранил байты оставшихся объектов и освободил 33 546 240 байт
  на тестовом tmpfs. Приёмка на VM113 и рабочий выпуск каталога открыты.

## 1.3.349 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлена отдельная Docker Compose роль для пробного
  расчёта ротации резервных копий по подписанному каталогу и точным байтам.
  Защищены последняя проверенная копия, удержания и транзитивные зависимости.
- VM100 подтвердила 16 тестов и повторяемый Compose-отчёт. Несовпадение
  инвентаря и отсутствующее монтирование приводят к отказу. Применение
  ротации и её приёмка на VM113 открыты.

## 1.3.348 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Предел записи OpenPGP и закреплённый бюджет тома
  применяются при шифровании и открытии. Неполная расшифровка отклоняется
  по SHA-256 даже при успешном коде GnuPG.
- VM100 подтвердила отказы при нехватке байтов, inode и заниженном лимите,
  чтение подписанного NEWS-архива и защищённый цикл 192 МиБ при лимите
  адресного пространства 128 МиБ. Проверка на VM113 и рабочие ключи впереди.

## 1.3.347 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Упаковка и восстановление проверяют резерв байтов
  и inode по закреплённому плану целевого тома. Для лимита выше 32 МиБ
  план обязателен. Запись ведётся в проверенном каталоге mount.
- VM100 подтвердила отказы на нехватке места, inode и неверном mount,
  восстановление NEWS и поток 192 МиБ с защитой. Прошли 19 тестов и Ruff,
  один пропуск из-за symlink на Windows. Рабочий объём и VM113 открыты.

## 1.3.346 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. На VM100 семь компонентов NEWS восстановлены
  в новом стеке из копии OpenPGP после получения шифротекста с диска D:.
  Проверены штатная редакционная схема, unknown и дедуп, Postiz, Temporal,
  C05, Redis и uploads. Прошли 33 целевых теста.
- Ключи и шифротекст репетиции удалены. Рабочие ключи, полный рабочий
  объём и приёмка VM113 остаются открытыми.

## 1.3.345 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Упаковка и распаковка общего архива работают
  потоком, с пределом на весь архив и ограниченными tar-метаданными.
- VM100 подтвердила подписанный цикл OpenPGP для 192 МиБ при лимите
  адресного пространства 128 МиБ и чтение прежнего NEWS-архива.
  Целевые тесты и Ruff прошли. Проверка рабочего объёма и VM113 открыта.

## 1.3.344 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Добавлена потоковая упаковка OpenPGP с отдельными
  keyring, закреплённым получателем, проверкой двух SHA и atomic no-replace.
- VM100 расшифровала возвращённые копии под старым и новым тестовыми
  ключами и проверила общий архив NEWS. Чужой ключ, ошибочные pins и
  перезапись отклонены. Сверены 64 МиБ данных потока. Тестовые ключи удалены.
  Рабочий выпуск ключей, большой пакет и приёмка VM113 остаются открытыми.

## 1.3.343 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. На VM100 семь компонентов восстановлены
  из единого архива вне ВМ, включая штатную редакционную схему PostgreSQL
  с 40 таблицами. Совпали записи связанных черновиков, согласований и
  dispatch. Сохранены `unknown` и одна попытка. Повтор входа и отправки
  в синтетические inbox не добавил дублей.
- Прошёл 31 целевой тест. Рабочие ключи архива и приёмка VM113 открыты.

## 1.3.342 — 2026-12-01, Europe/Moscow

- D10/D11, агент 0.15.28. VM100 восстановила семь компонентов NEWS,
  включая C05, из единого подписанного архива вне ВМ. Проверены pin,
  права, черновик с файлом, история Temporal, Redis, unknown и дедуп.
- D11 принял общий архив и закрыл допуск при плане без C05, затем
  снова открыл его с полным планом. Прошли 63 целевых теста, один
  пропущен из-за symlink на Windows. Редакционная схема, рабочие
  ключи и приёмка VM113 остаются открытыми.

## 1.3.341 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Read-back C05 сверяет оригинальный подписанный
  pin, запись и содержимое восстановленного объекта.
- На VM100 проверены остановка писателя, восстановление тома и ссылки
  на права. Pin остановил purge до обращения к авторизатору. Прошли
  38 тестов и Ruff, один пропуск из-за symlink на Windows.
  Общий архив с C05 и приёмка VM113 остаются открытыми.

## 1.3.340 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Издатель сверяет SHA точного support-файла
  с квитанцией текущего цикла до сбора метрик.
- На VM100 издатель отказал подставленному support с действующей подписью
  и тем же checkpoint. Снимок сохранился, допуск открылся после штатного
  цикла, durable attempts не было. Прошли 238 тестов и Ruff, два пропуска
  из-за symlink на Windows. Приёмка VM113 остаётся открытой.

## 1.3.339 — 2026-12-01, Europe/Moscow

- D10/D11, агент 0.15.28. План, набор pins и support обновлены до v2.
  Цикл требует закреплённую подписанную границу, отдельный ключ
  координатора, полный roster и совпадение обеих квитанций.
- VM100 подтвердила штатный Compose-цикл с архивом вне ВМ, закрытие
  допуска при подмене границы и при v1, восстановление допуска с v2.
  Прошли 237 тестов и Ruff, два пропуска связаны с symlink на Windows.
  Рабочий выпуск ключей и приёмка VM113 остаются открытыми.

## 1.3.338 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. На VM100 проверен общий подписанный архив шести
  компонентов. После удаления источника и первого клона он восстановлен
  из зашифрованной копии вне ВМ. Совпали черновик с файлом, состояние
  Temporal и Redis, запись `unknown`. Повтор ключа отклонён.
- Прошли 50 целевых тестов, один пропуск связан с символическими ссылками
  на Windows. Редакционная таблица синтетическая. Полная схема редакции,
  C05, управление ключом и приёмка VM113 остаются открытыми.

## 1.3.337 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Проверка восстановленного черновика сверяет
  Postiz ID, интеграцию, точные текст и дату, состояние и SHA ответа API.
- На VM100 Postiz 2.26.0 прочитал тот же черновик после восстановления
  БД в новый PostgreSQL. Владелец и организация совпали. Прошли 32
  целевых теста и Ruff. Совместное окно Postiz/Temporal подтвердило
  восстановление двух БД и индекса через штатные API. Полный архив
  и приёмка VM113 остаются открытыми.

## 1.3.336 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Добавлена проверка точного запуска Temporal
  через API истории и visibility с сохранением только хешей.
- На VM100 восстановлены основная БД Temporal и нативный snapshot
  Elasticsearch. SHA истории и visibility совпали для того же run ID,
  восстановление выполнено в новом PostgreSQL и отдельной сети. Прошли
  18 целевых тестов и Ruff. Общий архив с Postiz и приёмка VM113 открыты.

## 1.3.335 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Elasticsearch visibility добавлен в тестовый
  согласованный захват. Нативный restore сверяет UUID и точный индекс.
- На VM100 из зашифрованного архива вне ВМ восстановлены search, PostgreSQL,
  Redis и uploads. Подмена UUID отклонена. 21 тест прошёл, один пропуск
  из-за symlink на Windows, Ruff прошёл. Восстановление основной БД Temporal
  и Postiz, полный API read-back и приёмка VM113 остаются открытыми.

## 1.3.334 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Добавлена упаковка согласованной тестовой
  копии с проверкой подписанной границы, квитанций и хешей файлов.
- Копия с VM100 сохранена вне VM под DPAPI. Из сохранённой копии восстановлены
  PostgreSQL, Redis и uploads, включая `unknown` и отказ при дублировании ключа.
  Целевые тесты и Ruff прошли. Архив рассчитан на синтетические данные до
  32 МиБ. Полный состав рабочего стека и приёмка VM113 остаются открытыми.

## 1.3.333 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Host fence останавливает закреплённых Docker
  писателей через supervisor, сверяет roster, cgroup и поколения.
- На VM100 остановлены три активных тестовых писателя перед общим
  захватом PostgreSQL, Redis и uploads. Подмена образа отклонена до
  остановки, перезапуск писателя отменил границу. Прошли 183 теста,
  два пропущены из-за ограничений Windows. VM113 и полный стек открыты.

## 1.3.332 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Добавлена проверка подписанной границы захвата,
  полного набора компонентов, точных квитанций и нового поколения клона.
- На VM100 восстановлены PostgreSQL, Redis и uploads из одного тестового
  окна. Сохранены synthetic unknown и dedupe. Захват вне окна отклонён.
  179 тестов прошли, два пропущены из-за ограничений Windows.
  Координатор писателей, постоянный архив и приёмка VM113 остаются открытыми.

## 1.3.331 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлены шаблоны пользовательской службы и таймера
  systemd. VM100 подтвердил повтор публикации, блокировку при просрочке
  подписанного комплекта и восстановление по валидному комплекту.
- Шаблоны прошли systemd-analyze verify. Тестовый таймер остановлен.
  Полный Windows-прогон, начатый до последних изменений D11, завершил
  девять этапов: 8464 успешных теста, 216 пропусков. VM113 ещё открыта.

## 1.3.330 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Compose-цикл получает входные SHA через подписанный
  `storage-cycle-pins-v1`. Проверяет экземпляр, образ, срок, точную политику
  и монотонный номер до измерения и перед публикацией.
- На VM100 приняты новый комплект и его точный повтор. Подмена, истечение
  срока, чужой экземпляр и откат закрыли допуск. 174 теста прошли, два
  пропущены из-за ограничений Windows. Расписание и VM113 остаются открытыми.

## 1.3.329 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлен разовый Compose-цикл со снятием допуска,
  закреплёнными SHA промежуточных фактов и раздельными ролями измерения,
  проверки архива и публикации.
- На VM100 штатный допуск принял результат цикла. Порча архива оставила
  прежние байты и закрытый допуск. 165 тестов прошли, два пропущены из-за
  ограничений Windows. Расписание и VM113 остаются открытыми.

## 1.3.328 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлена сборка фактов приложения по штатным
  health routes и scoped PostgreSQL с проверкой прав записи журнала.
- На VM100 штатные API/C05 ответили, отзыв INSERT у тестовой роли закрыл
  допуск через подписанный снимок. Проверка записала ноль попыток.
  161 тест прошёл, два пропущены из-за ограничений Windows.
  Расписание и VM113 остаются открытыми.

## 1.3.327 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлен сбор байтов классов по закреплённым БД
  и монтированиям. Жёсткие ссылки учитываются один раз внутри класса.
  Неполное измерение не публикуется.
- На VM100 реальный итог 77 824 байта дошёл до подписанного снимка,
  чужая БД была отклонена. Локально 151 тест прошёл, два пропущены из-за
  прав Windows. Эксплуатационная готовность сервисов и VM113 открыты.

## 1.3.326 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлен отдельный выпуск подписанного support после
  проверки политики, закреплённых метрик и текущих архивных байтов.
  При отказе прежняя квитанция поддержки снимается.
- На VM100 реальный PostgreSQL dump и архив uploads прошли цепочку до
  штатного допуска. Повреждение архива закрыло допуск на следующем publisher
  без изменения снимка. 148 локальных тестов прошли, два пропущены из-за
  ограничений Windows. Метрики приложения были синтетическими.

## 1.3.325 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Добавлена проверка пары квитанций копии и
  изолированного восстановления по точным SHA, набору компонентов и
  отпечаткам. Архив перечитывается до выдачи полей поддержки.
- На VM100 реальный PostgreSQL dump и архив uploads восстановлены с
  совпадающими отпечатками. Подмена одного байта архива отклонена.
  143 локальных теста прошли, два пропущены из-за ограничений Windows.
  Полный checkpoint и эксплуатационный выпуск квитанций открыты.

## 1.3.324 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Требуется готовность с SHA точного подписанного
  снимка. Снятие готовности перед сбором закрывает допуск и сохраняет
  предыдущие байты для сверки.
- Docker на VM100 подтвердил немедленный отказ четырёх операций при
  пропавшем компоненте и восстановление после нового успешного сбора.
  135 локальных тестов прошли, два пропущены из-за ограничений Windows.
  Эксплуатационная квитанция и VM113 остаются открытыми.

## 1.3.323 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Linux publisher запускает три сборщика, проверяет
  подписанные входы и атомарно обновляет snapshot.json. Старый снимок
  не перезаписывается запоздалым или конкурентным запуском.
- На VM100 штатный допуск принял подписанный снимок с двумя реальными
  PostgreSQL БД и девятью измеренными каталогами. Квитанции восстановления
  синтетические. Локально 135 тестов прошли, два пропущены из-за прав Windows.
  Эксплуатационная квитанция, немедленный отказ и VM113 остаются открытыми.

## 1.3.322 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. В Docker-образ добавлен модуль сборки и подписи
  snapshot v2. Сверяет точную подписанную политику, независимые сведения
  о восстановлении и полноту измерений. Достоверный hard floor передаёт
  штатному адаптеру допуска.
- 133 локальных теста прошли, два пропущены из-за ограничений Windows.
  Проверены подпись через штатный адаптер и отказ при недостоверном входе.
  Запуск реальных сборщиков, выпуск квитанций и публикация ещё открыты.

## 1.3.321 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. В Docker-образ добавлено измерение выделенных
  блоков и уникальных inode в пределах монтирования компонента.
  Неполный обход возвращает недоступную метрику.
- На VM100 проверены hard link, sparse file, симлинк, FIFO, вложенное
  монтирование и блокировка допуска при недоступном компоненте.
  Локально 123 теста прошли, два пропущены из-за ограничений Windows.
  Полный подписанный снимок и приёмка VM113 открыты.

## 1.3.320 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. В Docker-образ добавлен Linux-сборщик байтов
  и inode по закреплённым устройству, точке и корню монтирования.
  Общий том измеряется один раз на список потребителей.
- На VM100 проверены реальные tmpfs и read-only bind mount, восстановление
  счётчиков и отказ при подмене paths/devices. Локально 121 тест прошёл,
  два пропущены из-за ограничений Windows. Общий подписанный снимок и
  VM113 остаются открытыми.

## 1.3.319 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. В Docker-образ добавлен сборщик PostgreSQL:
  одна выборка WAL на кластер, размеры БД и 10 крупнейших пользовательских
  таблиц с индексами и TOAST. Проверяются ожидаемые primary, логин и БД.
- На VM100 сборщик прочитал две PostgreSQL 16.15 БД через SCRAM. Роль
  без доступа к таблицам получила метрики. Чужой кластер и членство
  в `pg_monitor` отклонены. Локально 115 тестов прошли, два пропущены
  из-за ограничений Windows. Полный подписанный снимок и VM113 открыты.

## 1.3.318 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Отчёт выделяет WAL по одному измерению на кластер.
  Расхождение в одном кластере закрывает допуск и проверку архивного пакета.
  Повтор записи БД отклоняется. Поле WAL в строке БД сохранено.
- Локально 108 тестов прошли, два пропущены из-за ограничений Windows
  на символические ссылки. Docker CLI на VM100 подтвердил две реальные
  БД и один WAL total. Полная приёмка сборщика и VM113 остаётся открытой.

## 1.3.317 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. На VM100 PostgreSQL 16.15 использовал отдельный
  24 МиБ WAL tmpfs. Docker CLI предупредил при 7 МиБ свободного WAL
  и заблокировал новые операции и проверку архива при 4 МиБ. Контрольная
  строка оставалась доступной на чтение.
- Отдельная синтетическая нагрузка дошла до PostgreSQL WAL ENOSPC.
  Контейнер удалён. Рабочий сборщик метрик, восстановление после
  этого сбоя и приёмка VM113 остаются открытыми.

## 1.3.316 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Свежий backup/restore больше не открывает проверку
  архивного пакета при hard floor, пропавшем томе, неполных метриках или
  ненадёжном учёте PostgreSQL. Превышение бюджета класса при здоровом
  томе оставляет доступной проверку конкретного пакета.
- Локально 105 тестов прошли, два пропущены из-за прав на символические
  ссылки. На VM100 штатный CLI в Docker подтвердил soft/hard floors,
  отдельный ENOSPC по байтам и inode, восстановление запаса и защиту
  при неполном снимке. WAL reserve проверен с заданным лимитом.
  Полный Windows-прогон запущен. Приёмка VM113 остаётся открытой.

## 1.3.315 — 2026-12-01, Europe/Moscow

- D10/E8, агент 0.15.28. На изолированной VM100 C05 скопировал
  синтетический объект между ext4 и tmpfs. После завершения процесса между
  копированием и фиксацией повтор сохранил одну ревизию. Восстановление
  подтвердило 800 000 байт, точный ID, ревизию и SHA-256.
- Проверка отклонила архив на том же устройстве и повреждённую копию.
  Исходник остался доступен. Прошли 12 тестов C05. Постоянный архив,
  очистка и приёмка VM113 остаются открытыми.

## 1.3.314 — 2026-12-01, Europe/Moscow

- Зафиксирован результат Windows `scripts/check.py --postgres` с отдельной
  локальной PostgreSQL и агентом 0.15.28. Все девять этапов прошли.
  Pytest дал 8648 успешных тестов и 43 пропуска, без отказов.
- Пропуски относятся к Linux/POSIX API, правам на символические ссылки
  и отдельному monitor QA. Живая интеграция в прогоне не проверялась.

## 1.3.313 — 2026-12-01, Europe/Moscow

- В тесте сбора квитанции E8 явно заданы права файла 0600. Результат
  больше не зависит от umask оболочки. Проверки владельца, прав и SHA-256
  в рабочем коде сохранены.
- На VM100 целевой Linux-тест прошёл. SHA-256 тестового файла совпал
  с рабочей копией. Агент 0.15.28.

## 1.3.312 — 2026-12-01, Europe/Moscow

- E2, агент 0.15.28. Изолированная проверка кандидата OpenCode 2.4.2
  сверяет предложенную схему webfetch, запрос на вызов и ответ с отказом.
  Контрольный HTTP-сервис учитывает запросы любым методом.
- Локально 100 тестов прошли, три пропущены из-за ограничений Windows
  на создание символических ссылок. Ruff прошёл. Приёмка контейнера
  остаётся открытой. Рабочий pin OpenCode 2.0.17 сохранён.

## 1.3.311 — 2026-12-01, Europe/Moscow

- D12/A22, агент 0.15.28. Добавлены внешний наблюдатель OMV и проверка
  журнала синтетической нагрузки. Проверка отклоняет повтор ID сообщения
  в пределах одного транспорта, неверные хеши прочитанного текста и снимка,
  а также расхождение хеша медиа у MAX и Telegram.
- Локально прошли 67 тестов наблюдения, сводки и нагрузки. Действующий
  72-часовой сбор VM113 оставлен без изменений. Приёмка по полному окну
  и связанным журналам остаётся открытой.

## 1.3.310 — 2026-12-01, Europe/Moscow

- E8 NEWS RU привязывает проверку черновика и синтетическую доставку
  к одному экземпляру Hub PostgreSQL. Отпечаток фиксируется при setup
  и проверяется при read-back и перед запуском отправителя.
- VM100 подтвердила по одной записи в каждом синтетическом inbox,
  одну попытку MAX при потере ответа и отсутствие повтора после
  восстановления двух копий на паузе. Обе копии отклонены как исходная БД.
  Целевые проверки: 31 прошла, одна без локального DSN пропущена.
  Модельная часть A25 и проверка VM113 остаются открытыми.

## 1.3.309 — 2026-12-01, Europe/Moscow

- Образы NEWS prepare и модельного шлюза явно выставляют права чтения
  исходников, включая исходники из проверенного архива с режимом 0600.
  Сборка проверяет импорт под штатным UID 10001.
- На VM100 шлюз с синтетическим backend принял ровно один запрос владельца,
  вернул HTTP 401 для соседнего токена и HTTP 422 для запрещённой модели.
  Целевые проверки образов и Compose: 9 прошли. Модели и отправки не запускались.

## 1.3.308 — 2026-12-01, Europe/Moscow

- NEWS 0.15.28 пишет точный SHA ревизии профиля в журнал подготовки.
  Миграция схемы v8 → v9 сохраняет числовую историю и неизвестные
  попытки. Наблюдатель читает журнал без повторного запуска worker.
- VM100 и PostgreSQL 16.15 прошли 44 проверки, включая миграцию,
  неизменность ревизии и чтение `blocked_unknown` из отдельной транзакции.
  Локально 63 проверки прошли с PostgreSQL. Сквозная проверка с моделями
  и синтетическими целями остаётся открытой.

## 1.3.307 — 2026-12-01, Europe/Moscow

- В репетиции NEWS RU сборщик получает штатную профильную роль реестра,
  а Hub и профиль используют одну русскую тему. Для двух типов вердиктов
  Ministral закреплён JSON-объект в RU-конфигурации OpenCode.
- На VM100 агент 0.15.28 зафиксировал два успешных опроса, один допущенный
  материал, одно связанное зеркало и три языковых отказа. Отдельно проверены
  обе ограниченные роли. Черновики, вызовы моделей и отправки отсутствовали.
  Целевые проверки: 29 прошли, одна проверка без локальной БД пропущена.
- Повтор подготовки на закреплённой PostgreSQL 16.15 прошёл. На VM100
  отдельно проверен штатный OpenCode 2.0.17 с клиентом агента 0.15.28.
- На VM100 доставлены полные GGUF Qwen и Ministral, оба SHA-256 совпали
  с закреплёнными. Inference на VM100 в этой проверке не запускался.

## 1.3.306 — 2026-12-01, Europe/Moscow

- Добавлена ограниченная роль Hub для NEWS prepare 0.15.28. Она создаёт
  черновик на проверке и его первую ревизию, ведёт только задания
  редактирования. Compose монтирует административный DSN только в
  одноразовый provisioner. RU fixture передаёт worker отдельный URL.
- Изолированная PostgreSQL 17.6 пропустила штатное сохранение материала,
  черновика и результата редактирования и отклонила согласования, отправки,
  изменение целей и попытки планирования через черновик или очередь.
  Проверка полного Compose с моделями и синтетическими целями остаётся.

## 1.3.305 — 2026-12-01, Europe/Moscow

- NEWS prepare читает control registry через существующий SELECT-only login
  своего экземпляра. Агент 0.15.28 проверяет scope и включает read-only
  транзакцию. RU fixture отделяет этот DSN от административного.
- На VM100 прошли 22 теста реестра с отдельной PostgreSQL 17.11, включая
  отклонение администратора и роли другого экземпляра. Локально 46 тестов
  прошли, 10 PostgreSQL-тестов повторно проверены на VM100. Ruff прошёл.
  Проверки модели и сквозной приёмки VM113, ограниченная Hub роль ещё открыты.

## 1.3.304 — 2026-12-01, Europe/Moscow

- На VM100 проверены четыре изолированных стека Compose с агентом 0.15.28
  и Postiz 2.26.0. Chrome создал каждый профиль на паузе и прочитал ту же
  ревизию после перезагрузки. Матрица из 16 чтений дала четыре собственных
  HTTP 200 и двенадцать перекрёстных HTTP 404. Все двенадцать попыток
  перекрёстной записи также получили HTTP 404, реестр остался прежним.
- Проверены 28 сервисов и 13 сетей, четыре восстановления синтетической
  БД Postiz и совпадение ревизий с реестром PostgreSQL. Отправок не было.
  Проверка этой сборки на VM113 остаётся после завершения D12.

## 1.3.303 — 2026-12-01, Europe/Moscow

- VM100 прошла один браузерный сценарий E3: синтетический вход, создание
  NEWS на паузе через Postiz/BFF и чтение той же ревизии после reload.
  PostgreSQL независимо подтвердил одну команду, ноль источников,
  адресатов, привязок и аренд. Чтение чужого профиля заблокировано.
- Browser probe использует точные поля нативной формы и отдельно
  учитывает заблокированный запрос шрифта. Локально 38 тестов и Ruff
  прошли. Платформа 0.15.28. Четыре экземпляра и VM113 остаются открытыми.

## 1.3.302 — 2026-12-01, Europe/Moscow

- Из коммита `a0d19d2` в отдельной ветке GitHub собран полный тестовый
  образ Postiz 2.26.0 для 0.15.28. VM100 сверила пакет и 30 хешей
  адаптера, затем собрала образ с закреплённой базой без сети.
- Новый образ запустил три процесса PM2. Подтверждены HTTP 200 для
  страницы входа и синтетического владельца, HTTP 401 для анонимного
  запроса к профилям. Проверка данных профиля через BFF остаётся открытой.

## 1.3.301 — 2026-12-01, Europe/Moscow

- На VM100 исходный образ Postiz 2.26.0 собрался, но вернул 502:
  PM2 запустил файл как скрипт, а локальный `.bin/next` отсутствовал.
  Исправлены имя конфигурации, путь Next CLI и проверка его наличия.
- На тестовом слое поверх проверенного образа работают три процесса
  Postiz. Chrome подтвердил 401 без сессии, 200 для синтетического
  входа и чтение ожидаемого владельца. 146 Node-проверок прошли.
  Для 0.15.28 ещё нужны полная пересборка и чтение профиля через BFF.

## 1.3.300 — 2026-12-01, Europe/Moscow

- E3 renderer nginx теперь принимает полный ID проверенного образа
  Postiz и сверяет исходную конфигурацию перед добавлением loopback-порта.
  На VM100 проверены синтаксис, ровно один listener и отклонение ссылки
  на образ вместо ID.
- Сборка Postiz 2.26.0 для 0.15.28 прошла проверку запуска и начала
  экспорт слоёв. Образ и запуск пока открыты.

## 1.3.299 — 2026-12-01, Europe/Moscow

- Подготовлены PostgreSQL, Redis, Elasticsearch и Temporal для E3 на
  VM100. Сервисы находятся во внутренней Docker-сети без опубликованных
  портов. Синтетическая БД прошла сверку миграции, Redis ответил, Temporal
  подтвердил namespace и visibility.
- Frontend Postiz 2.26.0 для 0.15.28 прошёл webpack и TypeScript.
  Экспорт Docker-образа и запуск Postiz ещё не подтверждены.

## 1.3.298 — 2026-12-01, Europe/Moscow

- На VM100 подтверждены этапы E3 Docker build без сети: наложение адаптера,
  Prisma Client, backend и orchestrator. Начата компиляция frontend.
  Пакет агента 0.15.28 доставлен и проверен по утверждённому SHA-256.
- Итог сборки образа и проверка запущенного стека ещё не получены.

## 1.3.297 — 2026-12-01, Europe/Moscow

- На VM100 восстановлен проверенный синтетический дамп Postiz в
  одноразовый PostgreSQL 17.11. Упаковка E3 для 0.15.28 применила
  миграцию 2.26.0 и прошла повтор: пять точных индексов, nullable
  timezoneName и исходная контрольная строка подтверждены.
- Квитанции сверены после копирования, временный контейнер удалён.
  Сборка образа и браузерный сценарий ещё открыты.

## 1.3.296 — 2026-12-01, Europe/Moscow

- E3 Postiz 2.26.0 для 0.15.28 доставлен на изолированную VM100. Сверены
  архив, READY, 30 хешей адаптера и builder `--check`. Buildx установлен
  в каталог прогона без изменения системных пакетов.
- Запущена подготовка сборки закреплённого кандидата на VM100.
  Результат Docker build, старт и браузерный сценарий ещё не подтверждены.

## 1.3.295 — 2026-12-01, Europe/Moscow

- Тесты PostgreSQL для паузы и аренды опроса NEWS используют штатные
  роли API и обработчика. Проверка REST использует отдельные логины NEWS
  и FINANCE и сверяет счётчик активных опросов.
- Повтор пяти наборов из первого прогона на VM100: 53 passed, 0 skipped,
  1 предупреждение Starlette. Агент 0.15.28, отдельный PostgreSQL 17.11
  удалён. Проверки браузера и Docker-стека платформы остаются открытыми.

## 1.3.294 — 2026-12-01, Europe/Moscow

- Аудит прав NEWS на последовательности использует системный каталог PostgreSQL
  и проверяет права по OID. INFORMATION_SCHEMA пропускала identity sequence,
  из-за чего миграция останавливала штатную роль подготовки материала.
- На VM100 с PostgreSQL 17.11 и агентом 0.15.28 прошли 12 тестов. Реальная
  проверка подтверждает запрет USAGE на identity sequence у роли метрик.
  Одноразовый контейнер удалён. Сбор метрик в действующем окне VM113
  этим прогоном не проверялся.

## 1.3.293 — 2026-12-01, Europe/Moscow

- Исправлена пауза NEWS для профильной роли API. Чтение существующего
  запроса выполняется под транзакционной блокировкой экземпляра без
  `FOR UPDATE` на таблице с правом SELECT. Запись по-прежнему выполняют
  функции PostgreSQL с проверкой области экземпляра.
- VM100, PostgreSQL 17.11, агент 0.15.28. Исходная проверка: 46 passed,
  7 failed. Повтор с исправлением и тестовыми параметрами: 3 passed,
  1 failed. Прошли проверка изоляции и паузы API и проверка NEWS RLS/C05.
  Проверка логина D12 метрик остановилась на
  `NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID`. Оба контейнера БД удалены.

## 1.3.292 — 2026-12-01, Europe/Moscow

- Упаковщик E3 для платформы 0.15.28 читает Dockerfile и адаптеры по одному
  неизменяемому коммиту и использует его же в квитанции. Смена HEAD во время
  упаковки воспроизведена и покрыта регрессией в двух локальных Git-репозиториях.
- Прошли 5 тестов упаковщика и Ruff. Новый пакет Postiz 2.26.0 из `3e73eac`
  прошёл независимую сверку и builder `--check`. Docker build, БД
  и проверка браузером на VM113 остаются открытыми.

## 1.3.291 — 2026-12-01, Europe/Moscow

- Подготовлен и проверен пакет сборки E3 Postiz 2.26.0 из коммита
  `3e73eac` для платформы 0.15.28. Сверены архив, READY и 30 файлов
  адаптера по Git. Из извлечённого пакета прошёл builder `--check`.
- Локально прошли 146 проверок Postiz и 42 проверки NEWS RU. Образ,
  миграция и сквозной сценарий на VM113 ещё требуют отдельной проверки.

## 1.3.290 — 2026-12-01, Europe/Moscow

- Добавлена проверка закрытого журнала смешанной нагрузки E8. Она сверяет
  почасовую подготовку четырёх профилей, метрики поступления и отдельные
  синтетические MAX/Telegram readback с привязкой к черновикам.
- На 0.15.28 прошли 40 целевых проверок, включая пропущенный час,
  повтор идентификатора и преждевременное завершение; Ruff прошёл.
  Проверка работает локально. Полная приёмка A22 требует внешней
  телеметрии и фактического прогона.

## 1.3.289 — 2026-12-01, Europe/Moscow

- Адаптер OMV для будущих окон D12 отсчитывает период от завершения первой
  пробы. Синтетическая регрессия воспроизвела сокращение 240 секунд до 234,25
  на прежнем коде при медленной первой пробе.
- На 0.15.28 прошли 48 тестов наблюдения и проверки JSONL, Ruff и проверка
  diff. Новая версия адаптера проверена локально. Для запущенного окна
  действуют его собственный SHA и строгий порог 72 часа.

## 1.3.288 — 2026-12-01, Europe/Moscow

- В платформе 0.15.28 загрузчик шаблонов распознаёт отдельный документ
  `finance-source-policy-v1` и продолжает проверять файлы профилей
  по строгой схеме. Обновлены текущие хеши исходников и тестов NEWS
  после внедрения привязки результатов опроса к ревизиям.
- До исправления набор `profiles + E8` дал 10 отказов. Финальный прогон:
  1460 passed, 45 skipped, 1 предупреждение Starlette. Пропуски требуют
  отдельных PostgreSQL и сервисных фикстур либо права создания symlink
  в Windows. Docker и приёмка VM113 остаются отдельными проверками.

## 1.3.287 — 2026-12-01, Europe/Moscow

- Разобран неуспешный локальный прогон `20261201T043944Z-da93e41a` на
  0.15.28. Wheel собрался и обе изолированные проверки прошли. Сверка
  снимка выявила изменение инструкции D12 и карты переиспользования во
  время проверки, поэтому общий результат отклонён и pytest не запущен.
  Этот прогон не засчитывается. Для повторной проверки сохраняется штатный
  контроль неизменности исходников.

## 1.3.286 — 2026-12-01, Europe/Moscow

- Добавлен адаптер внешнего наблюдения E8 для OMV. Он читает ресурсы VM113 через
  QGA и записывает безопасные коды отказов и время этапов пробы.
- Локально прошли 47 тестов наблюдения и разбора JSONL, Ruff и проверка diff.
  Короткая проверка на OMV дала две успешные пробы и два контролируемых отказа.
  Повторное 72-часовое окно началось в 07:30:55 МСК. D12/A22 ещё открыты.
  Версия пакета — 0.15.28.

## 1.3.285 — 2026-12-01, Europe/Moscow

- Уточнена фикстура `test_scenario_collector_copies_only_owned_bounded_regular_files_before_privacy`:
  она задаёт mode `0600` явно. На исходных полных Linux-прогонах на всех трёх VM
  общий `F` был около 46%; VM100 отдельно воспроизвела ошибку `SCENARIO_EVIDENCE_ENTRY_INVALID`.
  Причина — `Path.write_bytes()` при `umask 0002` создавал артефакт с mode `0664`,
  запрещённым намеренным guard `st_mode & 0o022`. Production collector не менялся.
- После фикса focused Linux test прошёл на VM100, VM101 и VM102: по 1 passed.
  Прежние полные наборы остановлены на частичном pytest, чтобы не продолжать тесты
  старого snapshot; их отчёты содержат `exit_code=-15`, поэтому результат не полный.
- Исправленные полные `scripts/check.py` сейчас запускаются на всех трёх VM.
  Версия приложения 0.15.28 сохранена; Docker/VM113 runtime gates ещё не приняты.

## 1.3.284 — 2026-12-01, Europe/Moscow

- Устранена зависимость Linux-регрессии scenario evidence collector от umask
  хоста: положительный fixture явно создаёт приватный файл `0600`; проверки
  отказа для небезопасных прав остаются без изменений. Код production collector
  не менялся.
- Причина выявлена одинаковым полным прогоном на трёх изолированных Inspur VM:
  при `umask 0002` `Path.write_bytes()` создавал `exercise.json` с mode `0664`,
  который правильно отклонялся защитой от group-write. Точный тест collector
  на VM100 до исправления воспроизвёл `SCENARIO_EVIDENCE_ENTRY_INVALID`.
- После исправления тот же тест прошёл на Linux VM100 (`1 passed`) в отдельном
  scratch-каталоге с теми же файлами production collector; текущие полные прогоны
  используют исходный архив и поэтому не включают эту правку.
- Полные `scripts/check.py` на VM100/101/102 ещё выполняются; одинаковый `F`
  отмечен около 46%. Проверка исправленного fixture и повторный полный набор
  пока не выполнены. Свободное место на гостях — около 90 GiB; рабочие серверы,
  VM112 и внешние адресаты не затронуты.

## 1.3.283 — 2026-11-30, Europe/Moscow

- Добавлены `finance-source-policy-v1` и `finance-fact-batch-v2`: per-instance
  source allowlist с pinned hash, правами и факт-полями; пустая политика закрыта.
  Importer и profile reader сверяют policy до любого DB подключения; Compose
  передаёт закреплённый файл только через read-only mount.
- Обновлены E6/E8 синтетические fixtures, JSON Schema и профильные инструкции.
- Проверки: E6 batch/policy/preview/store/deployment + E8 finance prepare/C05
  reader — 107 passed, 3 skipped (изолированные PostgreSQL DSN/disposable stack
  не заданы), 1 существующее предупреждение Starlette; Ruff, py_compile и
  `git diff --check` прошли. Reviewer/test-audit подтверждают устранение двух
  обнаруженных краёв.
- Ограничения: источники, права и provider API не активированы; live Finance и
  PostgreSQL/VM113 acceptance остаются открытыми. D12 прогон не менялся.

## 1.3.282 — 2026-11-30, Europe/Moscow

- Восстановлена граница E0 source matrix: действующий baseline уточнён до
  `51ef7aad`; прежний `744c649` оставлен только в исторической записи. Final
  overrides сверены с чистым
  baseline `51ef7aad`; post-baseline реализации остаются в implementation
  addenda. Добавлена документация об исправлении.
- Проверки: verifier матрицы подтвердил 264 checkout + 39 package объектов,
  baseline `51ef7aa`, source bundle SHA `7a0c665d…`; source-matrix tests —
  4 passed; Ruff, py_compile и `git diff --check` прошли.
- Ограничения: проверка не является runtime-приёмкой VM113; D12 окно остаётся
  независимым активным прогоном.

## 1.3.281 — 2026-11-30, Europe/Moscow

- Полный canonical `python scripts/check.py` после исправления E8 candidate cleanup
  завершился успешно: 8,463 passed, 216 skipped, 0 failed/errors. Wheel,
  зависимости, lint, форматирование, JS, browser и diff stages прошли. Пропуски:
  Linux/POSIX и Windows symlink limitations, а также PostgreSQL-тесты без
  `TEST_DATABASE_URL`. Отчёт: `data/check-runs/20261130T075057Z-a32e4565/`.
  Это полный локальный gate на Windows; Docker/VM113/PostgreSQL runtime и D12
  acceptance не выполнялись.

## 1.3.280 — 2026-11-30, Europe/Moscow

- Ужесточена изоляция cleanup у E8 Temporal visibility candidate: каждому запуску
  назначается отдельная owner-метка; удаление возможно только после повторной
  проверки имени, образа и точной метки. Ambiguous create acknowledgement
  обнаруживается инвентаризацией ресурсов, ошибки удаления Docker, env-секрета
  или workdir блокируют статус verified. Регрессии: 13 тестов E8 candidate
  проходят; отдельно проверены чужой owner при совпадении имени, потерянное
  подтверждение создания и продолжение очистки после ошибки тома. Полный
  `scripts/check.py` для этой правки ещё не выполнен; VM113 не затрагивалась,
  активный D12 soak не прерывался.

## 1.3.279 — 2026-11-30, Europe/Moscow

- Повторно проверены локальные E2 и profile/E8 регрессии на текущем checkout
  `b347e4de376960cb427e4fb0404f9ec003d0c68f` с закреплённым wheel 0.15.28:
  E2 — 97 passed, 4 skipped; `profiles + deployment/e8` — 1,377 passed, 41 skipped.
  Пропуски требуют отдельных PostgreSQL fixtures либо Linux/Windows symlink
  возможностей. Это не Docker/VM113 acceptance; D12 soak оставлен работать.

## 1.3.278 — 2026-11-30, Europe/Moscow

- E3 receipt-bound Postiz 2.26.0 build input refreshed from tracked HEAD
  `1ad1c75cf784fb1ca51ecdf788d073ded452ea09`. Archive read-back verified
  25,134,128 bytes, SHA-256 `b44d4926ad1dde25433f2aa7f613315f079c18af27ad842b7811ae6ca5a3ab2c`,
  receipt/READY binding, 1,427 safe members and 30 adapter pins. Packager tests
  passed 4/4; scoped Postiz suites passed 146/146. Docker/VM113 were not used;
  active D12 soak still blocks transfer/runtime acceptance. VM112 remains off;
  no external sends or production changes.

## 1.3.277 — 2026-11-30, Europe/Moscow

- Итоговый canonical `python scripts/check.py` после baseline sync 0.15.28
  завершился со статусом passed: **8,463 passed, 216 skipped, 0 failed/errors,
  1 warning**. Dependency/installed-wheel/lint/format/JS/browser/diff stages passed.
  Пропуски: Linux/POSIX-only и Windows symlink ограничения, плюс PostgreSQL tests
  без явного `TEST_DATABASE_URL`. Отчёт: `data/check-runs/20261129T230755Z-97a5954b/`.
  Текущие source hashes и receipt связаны в multifunctional-platform reuse manifest.
  Это полная локальная проверка на Windows, не PostgreSQL/Docker/VM113/live proof.

## 1.3.276 — 2026-11-30, Europe/Moscow

- Выровнены пакет и рабочие исходники с утверждённым snapshot 0.15.28
  (SHA-256 `7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`):
  синхронизированы source modules, MADLAD HTTP handler и readback helper, добавлены
  четыре OOM/Telegram recovery modules и соответствующие snapshot tests/fixtures.
  Исправлены тестовые doubles для нового audit-disposition контракта и ожидание
  `reconciling` после карантина unknown. Целевой регресс: 22 passed, 5 пропущены
  без отдельного `TEST_DATABASE_URL`, 1 существующее предупреждение. Общий
  `scripts/check.py` восстановлен из snapshot, чтобы gate и тесты соответствовали
  версии; Windows loopback-fixture теперь обходит OS-reserved port block.
  Regression slice после исправления: 288 passed; fixture test: 5 passed, 1
  существующее предупреждение. Промежуточный полный прогон выявил несовпадения
  устаревших helpers/tests (6 failures, 4 errors); исправлены source-aligned
  tests/helpers, повторный полный прогон выполняется. VM113/рабочие серверы не
  менялись, VM112 выключена, внешних отправок не было.

## 1.3.274 — 2026-11-29, Europe/Moscow

- Усилены E2 OpenCode preflight: runtime.lock проверяется по внешнему SHA-pin;
  context проходит staging и no-replace atomic publish; повреждённый архив,
  missing/duplicate payload, hash/ELF mismatch и output collisions закрыты
  regression-тестами. Focused 17 passed, 1 symlink skip; exact E2 97 passed,
  4 skips, 1 warning. Docker/runtime не запускались.

## 1.3.273 — 2026-11-29, Europe/Moscow

- Для E2 OpenCode 2.4.2 проверен payload `package/bin/opencode` без запуска:
  ELF x86_64, SHA-256 совпал с runtime lock. Сверка выполнена по байтам
  закреплённого npm tarball; image build/runtime по-прежнему не приняты.

## 1.3.272 — 2026-11-29, Europe/Moscow

- E2 candidate 2.4.2 build context собран из source snapshot и npm archive;
  source/wrapper/Dockerfile/.dockerignore и tarball SHA совпали с lock.
  Канонический exact 0.15.28 E2 runner: 86 passed, 3 skipped, 1 существующее
  предупреждение. Docker daemon отсутствует, поэтому image/runtime A/B и VM113
  не запускались; 2.0.17 остается принятым pin.

## 1.3.271 — 2026-11-29, Europe/Moscow

- Добавлен полный синтетический вызов E7 `prepare_reviewed_variants`: две точные
  review_pending ревизии, read-back, ноль approval/dispatch/transport; negative
  read-back и частичное обновление блокируются без retry. Файл теста 10 passed,
  полный exact 0.15.28 `profiles + E8`: 1,377 passed, 41 skipped, 1 existing warning.
  Ruff прошёл; реальный C05/PostgreSQL/Docker/VM113 не использовались.

## 1.3.270 — 2026-11-29, Europe/Moscow

- Полный `profiles + deployment/e8` regression на pinned wheel 0.15.28: 1,374
  passed, 41 skipped, 1 existing Starlette/httpx warning. Skips — отсутствующие
  отдельные PostgreSQL DSN/service fixtures и Windows symlink support. Добавлен
  результат в E8 evidence; Docker/runtime/VM113 не запускались.

## 1.3.269 — 2026-11-29, Europe/Moscow

- Добавлен NEWS RU preview regression: английские title/body при ложном feed-level
  `language_hint="ru"` должны отклоняться по фактическому тексту. Обновлены prompt
  и TECHNICAL_SPEC; focused test прошёл 5/5, NEWS RU suite — 82/82 на exact 0.15.28,
  Ruff и `git diff --check` прошли.
  PostgreSQL/Docker/VM runtime не затрагивались.

## 1.3.268 — 2026-11-29, Europe/Moscow

- Повторён полный scoped E3 Node набор на текущем checkout: production build 26,
  startup 11, UI/API contract 109; всего 146 passed, 0 failed. Предыдущие 148 не
  воспроизвелись и оставлены как исторический результат до сверки состава тестов.
  Tooling pins проверены; Docker/DB/VM не запускались.

## 1.3.267 — 2026-11-29, Europe/Moscow

- Убран динамически устаревающий digest текущего E3 пакета из верхнего статуса.
  README теперь требует создавать receipt-bound input от чистого текущего HEAD и
  выбирать его только по `project_head`/READY/архивным проверкам квитанции; старые
  package receipts названы историческими. `git diff --check` прошёл; runtime не
  запускался.

## 1.3.266 — 2026-11-29, Europe/Moscow

- Подготовлен и независимо прочитан receipt-bound E3 input Postiz 2.26.0 от
  tracked HEAD `c1e6246`: архив 25,133,356 байт, SHA-256
  `aa60380c61232eb1b9c67f591f068fc6ad22ea0330d9a4033f76d62aa0317757`, READY
  SHA `e468981aee5891fe9f4ece11480a6c0fd598ec79d6d5bea251ad88d50c713ede`;
  проверены 1,427 безопасных членов архива и 30 adapter hashes. Extracted builder
  `--check` прошёл 12 upstream, 2 editor и 7 adapter pins. Docker/VM не запускались;
  пакет требует обновления от окончательного HEAD перед post-D12 execution.

## 1.3.265 — 2026-11-29, Europe/Moscow

- Исправлен обзор статуса E3: 2.25.1 и связанные VM/UI проверки помечены как
  исторические test-only; текущий Postiz 2.26.0 package от `b28c6efd` отделён от
  неподтверждённых image build и VM113 acceptance. Указано пересобрать receipt
  от финального HEAD после D12. `git diff --check` прошёл; runtime не запускался.

## 1.3.264 — 2026-11-29, Europe/Moscow

- Удалён дублирующий Compose-model test из `profiles`: штатная проверка уже
  находилась в E5 host-wrapper suite. В ней исправлено UTF-8 декодирование
  результата Docker Compose на Windows; секретные fixture пути теперь проверяются
  на существование внутри изолированного корня. E5 suite: 63 passed, 1 Windows
  skip; `profiles + E8`: 1 373 passed, 41 skipped, 1 warning. Контейнеры не
  запускались.

## 1.3.263 — 2026-11-29, Europe/Moscow

- Добавлен E5 regression нормализованной S19/S20 Compose-модели через реальный
  Docker Compose CLI без daemon: закреплены 0.15.28, команды, отдельные токены и
  журналы, сеть, build `network=none`, hardening и отсутствие ports. E5 subset:
  4 passed; полная suite: 1 374 passed, 41 skipped, 1 warning. CLI 5.5.1 и SHA
  модели записаны в игнорируемый receipt; containers не запускались.

## 1.3.262 — 2026-11-29, Europe/Moscow

- После синхронизации NEWS RU acceptance пройдена полная локальная suite
  `profiles + deployment/e8` на 0.15.28: 1 373 passed, 41 skipped, 1 предупреждение.
  Skips: отсутствующие отдельные PostgreSQL/service fixture зависимости и
  Windows symlink capability; runtime VM113 всё ещё не принят.

## 1.3.261 — 2026-11-29, Europe/Moscow

- Синхронизированы ТЗ и исполняемый промпт с E8 NEWS RU evidence: fake preview
  обязан фиксировать точные SQL bind-параметры, native receipt — модель, hashes
  и полный набор completion файлов. Локальная синтетическая проверка: 48 passed;
  PostgreSQL и VM113 runtime ещё ожидаются после D12.

## 1.3.260 — 2026-11-29, Europe/Moscow

- Усилена NEWS RU локальная приёмка: прямые тесты подтверждают привязку
  language receipt к модели, hash контекста/результата и полной native
  completion квитанции; preview проверяет и SQL-параметры привязки к экземпляру,
  observation, source и времени получения, а также синтетические rights, raw
  provenance, темы и текст. Exact 0.15.28 набор: 48 passed;
  Ruff и `git diff --check` прошли. Это не PostgreSQL/Docker/VM acceptance;
  D12 продолжается, отправок не было.

## 1.3.259 — 2026-11-29, Europe/Moscow

- Добавлены NEWS RU regressions: Compose overlay закрепляет `translation=none`
  и удаляет MADLAD network; первый receipt фиксируется до независимого review;
  confidence ровно 0.95 проходит, 0.949 блокирует ingestion. На pinned
  0.15.28: 37 passed, Ruff и `git diff --check` passed. Это локальные
  synthetic tests; Docker/PostgreSQL/VM113 acceptance не выполнялась, D12
  продолжается, отправок не было.

## 1.3.258 — 2026-11-29, Europe/Moscow

- Added an isolated OpenCode 2.4.2 Docker candidate pinned to the verified
  Linux x64 baseline, exact E1 image ID, Dockerfile/wrapper hashes and 0.15.28 source
  snapshot. npm signatures and Sigstore SLSA provenance passed offline
  `gh attestation verify`; candidate image was not built because Docker
  Desktop's Linux daemon is unavailable. Existing 2.0.17 remains unchanged.
  Base/tag, Dockerfile, `.dockerignore` and wrapper pins are closed with six
  isolated context regressions; no VM or send was used.

## 1.3.257 — 2026-11-29, Europe/Moscow

- Rebuilt and independently read back the receipt-bound E3 Postiz 2.26.0 package
  for commit `b28c6efd`: all 30 adapter hashes, safe archive members, READY and
  packaged source pins verified. Docker/image/VM runtime were not started.

## 1.3.256 — 2026-11-29, Europe/Moscow

- E3 Postiz 2.26.0 startup now runs its exact pinned backend, orchestrator and
  frontend entrypoints directly under PM2 runtime. Added bounded signal shutdown,
  config/startup byte pins and source verification against the official 2.26.0
  package scripts. Candidate suites: 146 passed; builder `--check` passed.
  Docker/image/runtime were not run; this Windows host has no `sh` and its WSL
  launcher has no installed distribution, so shell syntax was checked only by
  source tests. Runtime startup remains to be checked on the disposable VM.

## 1.3.255 — 2026-11-29, Europe/Moscow

- Added an explicit opt-in native PostgreSQL test for real NEWS metrics role privileges, read-only transaction mode, and denied persistent mutations. It only targets loopback `news_metrics_fixture_editorial` with a DSN file and exact disposable marker; default suite skip is not acceptance evidence. Updated spec, operator README and E8 docs with the boundary. Exact Python 0.15.28 full suite: 1,290 passed, 37 skipped, 1 existing warning; Ruff and py_compile passed. The gated PostgreSQL case did not run.

## 1.3.254 — 2026-11-29, Europe/Moscow

- Refreshed the E8 current-source pin to `744c6491f206a7e9a6d8bfba0fa03f01572b988f` for the new metrics-role configuration checks; historical component hashes were preserved.

## 1.3.253 — 2026-11-29, Europe/Moscow

- Covered `main()`'s credential parsing/validation and verified synthetic connect wiring: mismatched database, host, user or shared password fails before connect; the exact validated admin DSN alone is passed to the mocked connector. Exact Python 0.15.28 full suite: 1,290 passed, 36 skipped, 1 existing warning; role provisioner tests 16 passed, 1 symlink skip; Ruff clean. PostgreSQL/Docker/VM runtime checks remain pending.

## 1.3.252 — 2026-11-29, Europe/Moscow

- Updated the E8 current-source checkout pin to `099757b183d72b6883c88b1290f082dbd065ff6e` for the NEWS metrics TEMP/read-only contract documentation; historical component evidence is unchanged.

## 1.3.251 — 2026-11-29, Europe/Moscow

- Documented PostgreSQL's default `TEMP` allowance through `PUBLIC`: the metrics login protects persistent data but is not an arbitrary-SQL sandbox. The NEWS probe is constrained by regression to `SELECT` and read-only transaction setup; revoking TEMP requires assessing the dedicated database's other roles. Exact Python 0.15.28 full suite: 1,284 passed, 36 skipped, 1 existing warning; focused probe: 24 passed, 1 Windows symlink skip; Ruff and diff check passed. No PostgreSQL/Docker/VM runtime proof yet.

## 1.3.250 — 2026-11-29, Europe/Moscow

- Re-pinned E8 current-source proof to clean commit `edebd563b55c9e869ab8bdbc298948ab9327f109`. Independent verification covers 303 paths (264 release checkout, 39 exact 0.15.28 package bundle) and 169 overrides; historical evidence values remain unchanged.

## 1.3.249 — 2026-11-29, Europe/Moscow

- Hardened metrics-role DSN file loading against symlink/race/nonregular/oversized input; on POSIX it also rejects group/world-writable secrets and unexpected owners. Added regressions for existing-role recovery/refusal and malformed secret files. Exact Python 0.15.28 suite: 1,283 passed, 36 skipped, 1 existing warning; role provision tests 10 passed, 1 symlink skip; Ruff and `git diff --check` clean. Native PostgreSQL, Docker and VM checks still pending.

## 1.3.248 — 2026-11-29, Europe/Moscow

- Added regressions for server-side `session_user`/database mismatch despite correct driver info and for profile/activation drift between the two read-only database snapshots. E8 source matrix now pins clean commit `253070a1c02f7792a2f303665b98d0ac537d0c5e`; verifier covers 303 source files, 169 overrides, and exact 0.15.28 bundle. Full Python `profiles + deployment/e8`: 1,278 passed, 35 skipped, 1 existing warning; probe tests 23 passed, 1 symlink skip. No PostgreSQL/Docker/VM runtime verification yet.

## 1.3.247 — 2026-11-29, Europe/Moscow

- Added negative tests for server-reported identity/database mismatches despite expected driver metadata, on both D12 database connections. Added cross-database revision fence regressions for profile, activation revision/state/source set changes. Exact Python 0.15.28 probe suite: 23 passed, 1 symlink skip; Ruff passed. These synthetic tests do not replace a disposable PostgreSQL integration run.

## 1.3.246 — 2026-11-29, Europe/Moscow

- Refreshed E8 source-matrix pin to clean commit `1bf2d05eefe93c5ed643f97fc943e2de36f16eba` for D12 metrics-role sources and kept historical component hashes intact. The independent verifier checked 303 sources (264 checkout + 39 package bundle), 169 final overrides, and exact package 0.15.28/source-bundle SHA. Full Python 0.15.28 `profiles + deployment/e8`: 1,270 passed, 35 skipped, 1 existing warning; focused D12 set 95 passed, 10 skipped; Ruff and diff check passed. PostgreSQL integration and Docker/VM runtime acceptance are still pending.

## 1.3.245 — 2026-11-29, Europe/Moscow

- Updated generated control-plane Compose test coverage for the per-instance metrics DSN and extended SELECT-only role audit to inherited schema/database `CREATE` privileges. Exact Python 0.15.28 targeted tests: 95 passed, 10 skipped; role Compose tests 6 passed; Ruff clean. The full-suite source hash gate awaits a new pinned checkout revision; no PostgreSQL/Docker/VM runtime checks were run.

## 1.3.244 — 2026-11-29, Europe/Moscow

- NEWS and control-plane D12 metrics-role validation now fails closed on effective schema/database `CREATE` privileges, including inherited grants; synthetic tests cover both NEWS ACL paths and the PostgreSQL acceptance asserts control-plane privileges. Exact Python 0.15.28 targeted set: 95 passed, 10 skipped; Ruff passed. Full local suite still needs reuse-manifest reconciliation; PostgreSQL integration checks are skipped without a disposable DSN. No Docker, VM, or working server was changed.

## 1.3.243 — 2026-11-29, Europe/Moscow

- Добавил D12 application-metrics adapter v2: scope probe сверяется с instance/profile, stdout жёстко ограничен 256 KiB, env дочерней команды очищен до allowlist, timeout/overflow завершают process group где это поддерживается, а lock привязан к instance/profile/window через единый `--lock-dir`; completion marker сохраняется и блокирует replay. Закреплённая JSON Schema связывает state/coverage с metric states и профильной применимостью; добавлены privacy, freshness, scope, timeout/overflow, process-tree, lock/replay и contradiction regressions. Exact Python 0.15.28: E8 D12 focused 41 passed; полный `profiles + deployment/e8`: 1,244 passed, 33 skipped, 1 предупреждение; Ruff, py_compile и diff check прошли. Только локальные синтетические проверки; доверенный read-only runtime/collector ещё не реализован, VM113, Docker и рабочие серверы не трогались.
## 1.3.242 — 2026-11-29, Europe/Moscow

- Добавил проверку нормализованной модели реального `docker compose config --format json` для обеих S19/S20 ролей без обращения к Docker daemon. На Compose v5.5.1 тест выявил два несоответствия валидатора реальному выводу: разрешённый YAML anchor экспортируется как `x-planner`, а секрет получает instance-scoped `name`; добавил точную проверку extension и имени секрета. Redacted model SHA-256: `fdd2eb01f7fde308fcdde6242922a47ebf385c034ed47de2aa20ca64358385cb`. Exact 0.15.28: E5 launcher + Compose source suites 57 passed, 1 skipped; Ruff passed. Только чтение Compose config и disposable synthetic files; image/daemon/jobs/VM не запускались.

## 1.3.241 — 2026-11-29, Europe/Moscow

- Закрыл review findings планировщика S19/S20: перед durable asset pins сверяются schema `CoreActiveClaim`, schema task payload, envelope hash и точные связи envelope/grant/proof (job, operation, input hash, recipe resource, queue epoch, worker). Ответ `activating` повторяется с тем же `request_id`; после 120 ответов без завершения handshake worker завершается fail-closed. Добавлены replay-сценарии потерянного ответа на pin, keyed server-side claim idempotency, неизвестная команда при повторе и негативные cross-binding проверки. Python 0.15.28: worker suite 33 passed; `profiles + E8` 1,203 passed, 33 skipped, 1 существующее предупреждение; Ruff и py_compile прошли. Только synthetic/local; Docker/VM113 не запускались, D12 окно сохранено.

## 1.3.240 — 2026-11-29, Europe/Moscow

- D10 source-registry tests now parse the real S19/S20 Compose YAML and enforce the exact service/role/command → per-instance named journal → container path → registry record mapping; fail-closed mutations cover swap/shared/bind/extra/external volume, duplicate class/location and registry drift. Updated the E5 Compose regression to require the guarded wrapper path. Pinned PyYAML 6.0.3 for test/dev installation and corrected CODE_CHECKS.md. Exact 0.15.28 `profiles + deployment/e8`: 1,170 passed, 33 skipped, 1 warning; skipped cases need disposable PostgreSQL/service fixtures or Windows symlink capability. This remains local source/test evidence; VM/Docker/DB/D12 were not used.

## 1.3.239 — 2026-11-29, Europe/Moscow

- Закрыл повторный security review E5: Windows ACL read-back теперь проходит от secret/env-файла по всем родительским каталогам до корня тома и отклоняет чужого владельца и широкие write/delete/ACL-права, включая GENERIC_WRITE/ALL. Добавил синтетические PowerShell-output/parser, parent-ACL regressions, проверки отказа для обоих role secrets и полный argv network guard. Exact Python 0.15.28 E5: 62 passed, 1 skipped; Ruff, py_compile и diff check прошли. На локальном `data` найден широкий Modify ACE для Authenticated Users, поэтому реальный launcher здесь должен отказать до устранения ACL; runtime/Docker/VM113 не запускались.

## 1.3.238 — 2026-11-29, Europe/Moscow

- Устранил замечание ревью E5: документация теперь передаёт в `EDITORIAL_BASE` exact tag, а wrapper сверяет разрешившийся ID перед preflight. Добавил fail-closed проверку Windows ACL секретов и тесты пути preflight. Exact Python 0.15.28 E5: 52 passed, 1 skipped; Ruff, py_compile и diff check прошли. Проверка ACL синтетическая; Docker/VM113 не запускались.

## 1.3.237 — 2026-11-29, Europe/Moscow

- По результатам review усилил S19/S20 launch gate: SHA pins Compose/Dockerfile, точные context/dockerfile/network-none build, команды и entrypoint, per-instance volumes, раздельные token secrets, no extra mounts, privileged/network_mode/cap_add отказ. Добавлены тесты config/preflight/launch ошибок и обоих roles. E5 suite exact 0.15.28: 41 passed; Ruff, py_compile, diff check прошли. Только offline synthetic; Docker/VM113 не запускались.
## 1.3.236 — 2026-11-29, Europe/Moscow

- Добавил host-side `run_recipe_planning_job.py` для S19/S20: перед Compose запуском проверяет exact resolved overlay, image 0.15.28, base image SHA ID, instance network, роль/команду и health/identity всех API peers. Ошибки preflight не запускают job; финальный запуск изолирован `--no-deps`. E5 suite exact 0.15.28: 21 passed; Ruff и py_compile прошли. Проверка синтетическая, Docker/VM113 не запускались.
## 1.3.235 — 2026-11-29, Europe/Moscow

- Усилен E8 ratio regression по аудиту тестов: runtime отказ при отсутствии обязательного поля, schema отклоняет 0, >1, boolean и строку, проверены граница точного threshold и CLI `not_assessed` при отсутствии только ratio. Exact 0.15.28: focused 49 passed, полный `profiles + E8` 1,161 passed, 33 skipped, 1 warning. Пропуски требуют изолированных DB/service fixtures или symlink support; VM/Docker/D12 не проверялись.
## 1.3.234 — 2026-11-29, Europe/Moscow

- Связал D12 guest-uptime ratio gate со signed `storage-policy-v2`: значение обязательно в JSON Schema и runtime validator, отсутствие/невалидный тип или диапазон fail-closed. Добавил schema regression и уточнения governance docs, prompt, E8 README и TECHNICAL_SPEC. Exact 0.15.28: focused storage/capacity 42 passed, полный `profiles + E8` 1,154 passed, 33 skipped, 1 warning; Ruff, py_compile и diff check прошли. Production threshold не утверждён; D12 и runtime acceptance открыты.
## 1.3.233 — 2026-11-29, Europe/Moscow

- Закрыт найденный code review P2 в D12 capacity verifier: capacity gate теперь требует caller-supplied `minimum_guest_elapsed_fraction`, чтобы полный wall span не проходил при остановленном guest clock; без обязательного ratio остаётся `not_assessed`. Порог должен сверяться с подписанной policy отдельно, CLI его не аутентифицирует. Тесты exact 0.15.28: E8 verifier 20 passed; `profiles + E8` 1,147 passed, 33 skipped, 1 warning; Ruff/py_compile прошли. Snapshot D12 на 868 sample показал ratio 0.999927065, но без approved thresholds остаётся not_assessed, full D12 false. Обновлены prompt, spec, E8 README; VM113/VM112/серверы не менялись.

## 1.3.232 — 2026-11-29, Europe/Moscow

- Добавлен отрицательный D12 тест: verifier отклоняет UTC окно короче запрошенной длительности. Полный локальный exact 0.15.28 `profiles + E8`: 1,143 passed, 33 skipped, 1 предупреждение; capacity verifier 16 passed. Обновлены E8 README и TECHNICAL_SPEC; VM113 не нагружалась, полное D12 окно ещё не принято.

## 1.3.231 — 2026-11-29, Europe/Moscow

- Полная повторная регрессия после исправления D12 verifier: `profiles + E8` exact 0.15.28 — 1,142 passed, 33 skipped, 1 warning; E8 verifier — 15 passed; Ruff и py_compile прошли. E8 README и TECHNICAL_SPEC дополнены. Snapshot D12 остаётся только оконной структурной проверкой с `not_assessed` порогами и `full_d12_acceptance=false`; runtime не менялся.

## 1.3.230 — 2026-11-29, Europe/Moscow

- Исправлен D12 capacity-window verifier: длительность полного окна теперь сравнивается с UTC wall time, а guest uptime остаётся отдельной проверкой непрерывности/основой расчёта скоростей. Добавлена регрессия небольшого clock drift. В exact 0.15.28: E8 verifier 15 passed; сводка snapshot текущего D12 журнала прошла structural/window checks (862 samples, 103,321.572 s wall, 103,314.035 s guest), но resource gate `not_assessed`, `full_d12_acceptance=false`. Ruff/py_compile проверяются; VM113 observer не менялся.

## 1.3.229 — 2026-11-29, Europe/Moscow

- Штатный `check-e2-local.ps1` повторно проверил полный E2 каталог с exact 0.15.28: wheel SHA, metadata, 205 package files и два recovery fixture pins подтверждены; pytest: 80 passed, 3 skipped (нет TEST_DATABASE_URL и отдельного DB/Docker fixture), 1 warning. Обновлён E2 README. Это локальный mock regression; PostgreSQL integration, Docker runtime, VM113 и модели не запускались.

## 1.3.228 — 2026-11-29, Europe/Moscow

- Полный локальный `multifunctional-platform/profiles` + `deployment/e8` regression на Python из закреплённой среды 0.15.28 завершился: 1,141 passed, 33 skipped, 1 Starlette/httpx deprecation warning. Skips требуют выделенных PostgreSQL DSN/service fixtures или symlink-возможностей Windows. E3 runner отдельно: 19 passed, 2 symlink cases skipped. Ни модели, Docker, VM113, внешние назначения или рабочие серверы не запускались.

## 1.3.227 — 2026-11-29, Europe/Moscow

- Расширены E3 проверки целостности путей: тесты отклонения symlink target identity до подключения и nested adapter symlink escape. В exact 0.15.28: migration runner 19 passed, 2 skipped (Windows не разрешил создать symlink), Ruff и py_compile прошли. Symlink ветви ожидают выполнения на Linux; VM113/Docker/БД/рабочие серверы не трогались, отправок нет.

## 1.3.226 — 2026-11-29, Europe/Moscow

- Локально перепроверены NEWS RU language/gateway/prepare suites (42 passed) и source polling/claims/pipeline suites (99 passed) в exact 0.15.28. Также E3 migration runner suite — 19 passed; code review свежего E3 теста не выявил P1/P2. Это offline regression evidence, не VM113/Compose/runtime acceptance; D12, VM112 и рабочие серверы не менялись, отправок нет.

## 1.3.225 — 2026-11-29, Europe/Moscow

- Добавлена регрессия E3: migration runner должен отклонять несовпадение имени БД в DSN и live identity до DDL. Проверки на закреплённом Python 0.15.28: 19 тестов runner прошли, Ruff, py_compile и diff-check прошли. Только локальный синтетический тест; PostgreSQL, Docker, VM113, VM112 и рабочие серверы не менялись, отправок нет.

## 1.3.224 — 2026-11-29, Europe/Moscow

- Свежий receipt-bound пакет `fbeb643` native PG-проверен на изолированном PostgreSQL 17.6 synthetic fixture: два packaged rerun прошли, 5 точных индексов и timezone column прочитаны обратно, marker row сохранён. Квитанции несут `operator_attested_only=true`, `disposable_target_cryptographically_verified=false`, `production_eligible=false`; runner SHA-сверил отдельно переданный provisioning receipt с target identity. Проверки: 22 runner/package tests, E3 suites 148, reuse-matrix 4, Ruff, py_compile, diff-check. Это не restored DB/VM113 acceptance; рабочие серверы и D12 не затронуты.

## 1.3.223 — 2026-11-29, Europe/Moscow

- Уточнена семантика E3 disposable target: runner теперь требует отдельно переданный provisioning receipt и сравнивает его SHA-256 с target identity; JSON результат явно маркирует только operator attestation (`operator_attested_only=true`, `disposable_target_cryptographically_verified=false`). Добавлены тесты malformed/mismatched receipt, endpoint mismatch, connection/readback errors, старой/неполной схемы, damaged archive и частичного concurrent-index сбоя. Exact 0.15.28: 22 runner/package tests, Postiz E3 suites 148 passed, reuse-matrix 4 passed; Ruff, py_compile и diff-check прошли. Повтор native PG для свежего пакета pending; VM113 и рабочие серверы не тронуты.

## 1.3.222 — 2026-11-29, Europe/Moscow

- Зафиксирована native PostgreSQL acceptance disposable migration runner: отдельный PostgreSQL 17.6 loopback fixture, начальное применение, затем два повторных idempotent запуска; 5 индексов подтверждены, synthetic строка сохранена. Обновлены E3 README, ТЗ, промпт и reuse docs. Runner tests: 11 passed; Postiz E3 suites: 148 passed; reuse-matrix tests: 4 passed; Ruff, py_compile и diff-check прошли. Это synthetic schema, не восстановленная БД; Docker/VM113 не запускались, D12 не затронут.

## 1.3.221 — 2026-11-29, Europe/Moscow

- Исправлено сравнение уже существующих индексов: runner теперь формирует имя столбца так, как PostgreSQL `quote_ident`/`pg_get_indexdef` (camelCase quoted, lowercase unquoted). Ошибка найдена во втором настоящем прогоне на отдельном локальном PostgreSQL fixture; исходные индексы корректны и данные сохранены. Проверка повторного запуска — ожидает свежий пакет с исправлением; VM113, VM112 и рабочие серверы не затронуты.

## 1.3.220 — 2026-11-29, Europe/Moscow

- Исправлен вывод loopback/host IP из `inet_server_addr()` для exact identity check PostgreSQL (без CIDR suffix, через `host()`), после обнаружения в интеграционном запуске до DDL. Проверки: 11 synthetic runner/package tests, Ruff, py_compile, diff-check; повтор native PostgreSQL ожидает свежего transfer package. D12, VM113/VM112 и рабочие сервисы не затронуты.

## 1.3.219 — 2026-11-29, Europe/Moscow

- По результатам review исправлен E3 migration runner: Psycopg 3 fetch теперь выполняется через cursor; добавлена привязка disposable target к database name, server address/port и database OID из отдельного operator identity; migration/verifier hash-guard проверяет и исполняет те же открытые bytes. Transfer bundle включает pinned target-identity schema. Проверки: 11 synthetic tests, Ruff, py_compile, E3 Postiz candidate suites 148/148, git diff-check. Native PG повторная проверка ожидается после выпуска свежего пакета; VM113, VM112 и рабочие серверы не менялись, отправок нет.

## 1.3.218 — 2026-11-29, Europe/Moscow

- Добавлен receipt-bound runner additive migration Postiz 2.26.0 для отдельной disposable БД: сверяет bundle/adapter pins, отвергает production DB, конфликтующие колонки/индексы, выполняет `CREATE INDEX CONCURRENTLY` в autocommit и проверяет каталог. Пакет E3 теперь включает runner и JSON-схему квитанции. Проверки после изменений: 10 synthetic tests, Ruff, py_compile; native PostgreSQL/VM113 ещё не запускались. D12 и серверы не трогались.

## 1.3.217 — 2026-11-29, Europe/Moscow

- Обновлён проверенный code baseline матрицы A06–A13 до `1c1e2a1` и exact 0.15.28 результатов (1141/33/1); matrix/reuse tests: 28 passed. Старый срез `bf30dac` сохранён дословно отдельным файлом (SHA-256 `c2c5b2ed7290465d0a6293f2bd412566a5b5d74891b233f4cb5044b894f468b8`). E2 snapshot помечен историческим. PostgreSQL/Docker/VM113 acceptance не менялись.

## 1.3.216 — 2026-11-29, Europe/Moscow

- Исправлен P1 NEWS RU: schema initializer выдаёт runtime-роли SELECT на immutable claim events в изолированной БД экземпляра, а privilege audit разрешает только этот SELECT вместе с прежним INSERT без UPDATE/DELETE. Добавлена проверка отказа второй модели после сохранения первой квитанции: claim становится blocked_unknown и не повторяет inference. Exact 0.15.28: focused 24 passed; полный synthetic `profiles + deployment/e8` 1141 passed, 33 skipped, 1 существующее предупреждение; Ruff, py_compile и diff-check прошли. PostgreSQL runtime не проверен. VM113/VM112, рабочие серверы и отправки не затронуты.

## 1.3.215 — 2026-11-29, Europe/Moscow

- Закрыт P2 crash window NEWS RU: отдельные immutable language-check receipts теперь записываются в claim до следующего model call и Hub ingestion; добавлена exact hash-guarded NEWS schema v6→v7 миграция. Exact pinned 0.15.28: NEWS subset 233 passed/7 skipped; полный `profiles + deployment/e8` 1139 passed/33 skipped/1 существующее предупреждение; Ruff, py_compile и diff-check прошли. PostgreSQL runtime, Docker и VM113 не запускались, внешних отправок нет.

## 1.3.214 — 2026-11-29, Europe/Moscow

- После E5 network hardening полный synthetic набор `multifunctional-platform/profiles` + `deployment/e8` на закреплённой venv/package 0.15.28: 1135 passed, 33 skipped, 1 Starlette/httpx deprecation warning; `git diff --check` прошёл. Пропуски требуют отдельной PostgreSQL/service fixture или symlink support. Docker daemon/PostgreSQL на этой машине недоступны; runtime/VM113 acceptance не заявляется.

## 1.3.213 — 2026-11-29, Europe/Moscow

- Устранён review P2 для S19/S20: сеть детерминирована instance ID, host guard требует labeled internal bridge и проверяет единственные healthy, instance-labeled Compose aliases API; claims scope исправлен на per_instance. Exact 0.15.28: 19 сетевых/Compose/registry-тестов и 72 связанных API/recipe-теста прошли; Ruff и конфигурация пяти Compose-файлов прошли. Docker runtime и VM113 acceptance не выполнялись.

## 1.3.212 — 2026-11-29, Europe/Moscow

- Runbook и Compose contract test теперь требуют docker compose run --build --rm для локального 0.15.28 planning image при pull_policy: never; проверено exact suite.

## 1.3.211 — 2026-11-29, Europe/Moscow

- Registry revision повышена до 3 вместе с новыми Compose journal declarations S19/S20; contract suite exact 0.15.28, Ruff и compose config подтверждены в этом наборе изменений.

## 1.3.210 — 2026-11-29, Europe/Moscow

- Добавлен Compose overlay S19/S20 на recipe-role 0.15.28: команда one-shot, per-instance SQLite journal volumes, отдельные role tokens, read-only FS/no ports; Dockerfile теперь копирует planning worker. Contract suite exact 0.15.28: 10 passed; native Docker/VM113 acceptance остаётся открытой.

## 1.3.209 — 2026-11-29, Europe/Moscow

- Повышена revision source-derived D10 registry до 2 при сохранении partial/synthetic-only ограничений; тест фиксирует актуальную revision. Exact 0.15.28 registry suite: 8 passed; Ruff and `git diff --check` passed.

## 1.3.208 — 2026-11-29, Europe/Moscow

- В D10 реестр добавлено имя SQLite-таблицы S19/S20 planner claims со scope=unresolved; Compose/data-volume binding остаётся production-blocking gap. Exact 0.15.28 registry suite: 8 passed; Ruff passed.

## 1.3.207 — 2026-11-29, Europe/Moscow

- Уточнён D10 учёт recipe model-server SQLite-журналов S12–S15 и добавлен production-blocking gap для S19/S20 planner journal без Compose mount. Exact 0.15.28 registry tests: 8 passed; Ruff passed. Initial diff check found whitespace, corrected and rechecked below; deployment не выполнялся.

## 1.3.206 — 2026-11-29, Europe/Moscow

- Дополнен source-derived D10 inventory: локальные SQLite claim/heartbeat/relay таблицы recipe workers сопоставлены с Compose journal mounts. Проверены exact 0.15.28: `test_storage_data_registry.py` — 8 passed, Ruff и `git diff --check` прошли; статус остаётся synthetic/partial, runtime volume mapping не подтверждён.

## 1.3.205 — 2026-11-29, Europe/Moscow

- Добавлен synthetic-tested D12 capacity JSONL analyzer: он проверяет непрерывность telemetry и сравнивает explicit byte/inode/RAM floors, но не аутентифицирует журнал/пороги и не утверждает D12 или полный mixed workload. На exact 0.15.28: 14 verifier tests, 25 combined observer/verifier tests и полный `profiles + E8` regression 1,132 passed/33 skipped/1 warning; Ruff passed. Активный VM113 soak не затронут.

## 1.3.204 — 2026-11-29, Europe/Moscow

- Добавлен воспроизводимый offline runner E2 с fail-closed проверкой SHA wheel, exact 0.15.28 metadata/source bytes и фикстур; suite подтверждён: 80 passed, 3 skipped из-за намеренно удалённых DSN, 1 warning. Контрольные DSN/Docker values восстановлены; Docker runtime, VM113 и рабочие серверы не затрагивались.

## 1.3.203 — 2026-11-29, Europe/Moscow

- Зафиксирован локальный E2 recovery набор на exact 0.15.28 source snapshot с корректной загрузкой fixture plugin: 33 passed, 3 PostgreSQL-bound сценария skipped без `TEST_DATABASE_URL`. Docker daemon и VM113 не использовались; DB-bound recovery не подтверждён.

## 1.3.202 — 2026-11-29, Europe/Moscow

- Уточнён объём E3 acceptance: точные Postiz 2.26.0 production-build/startup/editorial suites прошли 148/148. Предыдущий широкий root glob не считается E3 доказательством: он захватил старые mocked CAS/provider/schedule image harnesses и два setup failure. Никакой старый agent runtime или Docker image не строился/не запускался; Docker build и VM113 acceptance открыты.

## 1.3.201 — 2026-11-29, Europe/Moscow

- Собран ignored E3 transfer bundle Postiz 2.26.0 из project HEAD 5acc572; archive SHA-256 e1a641cba1d3e5b736c24657a117ba8f40c216ee3c13264e1b56088bd2993c83, receipt SHA-256 5b94f58b72cdf160c2f627e87f5076ae8151e9c6ed2d188da26531360aefd28a. Все 26 adapter hashes и bundled builder source pins подтверждены. Package tests 4/4, build-gate tests 26/26. Image/runtime не строились, VM113 transfer отложен до конца D12.

## 1.3.200 — 2026-11-29, Europe/Moscow

- Retention review fail-closed проверяет численные возраста capacity metrics, verified backup и restore test против policy; пропуск/устаревание блокирует proposal, даже если supplied gate=true. Exact 0.15.28: E8 C05 fixture + storage governance — 49 passed; Ruff и py_compile passed. Live DB/CAS, purge и runtime acceptance остаются открыты.

## 1.3.199 — 2026-11-29, Europe/Moscow

- Добавлен offline preflight для retention review: digest предложения проверяется, затем artifact пересобирается по переданным текущим policy/record/revision/C05 proof/storage report. Изменённые hold и row revision отклоняются; apply по-прежнему запрещён, live DB lock/CAS и runtime purge не реализованы. E8 C05 fixture: 12 passed на exact 0.15.28; Ruff passed.

## 1.3.198 — 2026-11-29, Europe/Moscow

- Добавлены отдельные synthetic fault injections для всех temporary/restore/log/backup-build reserves в bytes и inodes. Каждый случай проверяет расчёт собственного hard floor и блокировку тяжёлых admission операций на точной границе. Governance regression — 37 passed; D10 focused suite — 72 passed; полный exact 0.15.28 `profiles + E8` — 1118 passed, 33 skipped, 1 warning. Только локальные фикстуры, без VM/Docker/production диска.

## 1.3.197 — 2026-11-29, Europe/Moscow

- Расширен C05 archive fault-injection: сбой после `import_begin`, после принятого chunk и при независимом archive read-back; повтор того же operation ID сохраняет одну revision, целые байты и исходник. E8 fixture: 12 passed; D10 focused suite: 64 passed. Полный exact 0.15.28 `profiles + E8`: 1110 passed, 33 skipped, 1 warning. Только временные synthetic stores, без Docker/VM/C05 production и purge.

## 1.3.196 — 2026-11-29, Europe/Moscow

- Добавлен offline retention review proposal: caller-supplied запись, storage report и C05 read-back/restore proof связываются в детерминированный пакет с expected row revision; несовпадение instance и закрытый backup/restore gate блокируются. CLI и Compose image read-only; в пакете запрещён apply/source removal, unkeyed C05 hash прямо отмечен как неаутентифицированный. Focused governance/runtime/registry + C05 fixture suite exact 0.15.28: 61 passed; полный `profiles + E8`: 1107 passed, 33 skipped, 1 warning. Ruff и py_compile прошли. Нет purge, DB/Docker runtime или VM изменений.

## 1.3.195 — 2026-11-29, Europe/Moscow

- Синхронизирована acceptance matrix A06–A13 с историческим ограниченным finance browser/API read-back из E6: он выполнен на test-only Postiz 2.25.1, не закрывает полный E6, current shared image, approved provider/license или PostgreSQL. Матрица обновлена на HEAD bf30dac; локальная проверка `profiles + E8` на exact 0.15.28: 1102 passed, 33 skipped, 1 warning. Runtime не запускался.

## 1.3.194 — 2026-11-29, Europe/Moscow

- Закрыт выявленный code review обход E1 wheel gate: валидатор теперь разрешает только точную последовательность Dockerfile-инструкций и единственную закреплённую `RUN`-цепочку без parser directives. Семь тестов exact 0.15.28 прошли, включая `ADD`, lowercase `copy`, BuildKit bind mount, параметры pip и подмену источника установки. Wheel SHA совпал с утверждённым pin. Образ не собирался, runtime не запускался.

## 1.3.193 — 2026-11-29, Europe/Moscow

- Усилен E1 version guard: тест отвергает установку корневого legacy `src` и незаявленные `ADD`/lowercase `copy` через Dockerfile. В изолированном окружении 0.15.28 `test_wheel_pin.py` — 4 passed; локальный wheel SHA совпал с pin `95a6f020…d5c446`. Статический scan active Docker/Compose build inputs не нашёл старых 0.15.x pins; Docker image не собирался.

## 1.3.192 — 2026-11-29, Europe/Moscow

- Добавлена трассировка A06–A13: для каждого критерия перечислены профильные тесты, доступные отдельные runtime-срезы и незакрытые acceptance gates. 32 упомянутых имени Python test modules сверены на существование; `git diff --check` прошёл. Документ не меняет статусы runtime и не является приёмкой этапов.

## 1.3.191 — 2026-11-29, Europe/Moscow

- В изолированной среде установленного `max-postiz-agent` 0.15.28 полный локальный regression `multifunctional-platform/profiles` + `deployment/e8` завершился: 1102 passed, 33 skipped, 1 Starlette/httpx deprecation warning. Skips требуют disposable PostgreSQL/service fixtures или symlink capability. Лог в ignored `data/check-runs/profiles-e8-full-01528-20261129.txt`; модели, Docker, VM113 и внешние цели не запускались.

## 1.3.190 — 2026-11-29, Europe/Moscow

- На изолированном Python-окружении с установленным `max-postiz-agent` 0.15.28 прошёл focused NEWS RU regression: 119 passed по языковому gate, редактору, prepare runner/claims, pipeline/filter, OpenCode adapter и E8 fixture. Модели, Docker, VM113 и назначения не запускались; A25 runtime acceptance остаётся открытым до завершения D12.

## 1.3.189 — 2026-11-29, Europe/Moscow

- Добавлен E3 упаковщик test-only Postiz 2.26.0 для VM113: только точный pinned source commit и adapter allowlist/файлы из committed HEAD, хеш-квитанция и READY marker; reparse пути отвергаются, публикация не заменяет существующий каталог. Четыре offline unit-теста, `py_compile`, Ruff, архивная сверка, builder `--check`, collision и junction probes прошли. Образ не собран; VM113/native PostgreSQL/browser acceptance остаются открытыми. Вывод требует приватного каталога без недоверенных конкурирующих писателей.

## 1.3.188 — 2026-11-29, Europe/Moscow

- Выполнена изолированная SQL-проверка Postiz 2.26 migration в ephemeral PGlite 0.6.1 (PostgreSQL-WASM 19.0): apply, verifier, повтор, сохранение синтетических строк и отказы для неверной колонки/одноимённого индекса прошли. Отчёт в ignored `data/check-runs/postiz-pglite-validation/report.json`; native PostgreSQL/VM113 runtime остаётся открытым.

## 1.3.187 — 2026-11-29, Europe/Moscow

- Усилен Postiz migration verifier: сравнивает canonical B-tree key clause через `pg_get_indexdef`, проверяет число key/total attributes и отвергает INCLUDE, nondefault opclass/collation/order, partial/expression, unique и invalid/not-ready indexes. Independent reviewer не нашёл статических замечаний; runtime на PostgreSQL остаётся открытым.

## 1.3.186 — 2026-11-29, Europe/Moscow

- Подготовлен E3 additive Postgres migration пакет для Postiz 2.26.0: nullable `User.timezoneName`, пять `CREATE INDEX CONCURRENTLY IF NOT EXISTS` и read-only catalog verifier. Prisma 6.5.0 diff статически совпал с точными five index definitions. Disposable PostgreSQL не запускался; применение к retained/production данным запрещено до runtime review.

## 1.3.185 — 2026-11-29, Europe/Moscow

- По diff Postiz 2.25.1→2.26.0 выявлен migration gate: добавлены `User.timezoneName` и пять индексов без отдельной checked-in Prisma migration; startup не делает schema upgrade. Документы блокируют E3 acceptance существующей БД до additive migration на disposable-копии и запрещают unreviewed `db push`. Новый token-encryption workflow остаётся ручным и не запускается. Source diff проверен локально; Docker/VM не менялись.

## 1.3.184 — 2026-11-29, Europe/Moscow

- По ревью закрыт обход provenance в E3 builder: test-only сборка теперь требует `--source-root`, проверяющий точный upstream HEAD и route allowlist до Docker. Добавлен regression test; полный scoped E3 набор — 148 passed. Документация и reuse evidence синхронизированы. Image по-прежнему не собран; production eligibility=false.

## 1.3.183 — 2026-11-29, Europe/Moscow

- E3 Postiz source/build candidate обновлён с уязвимого исторического 2.25.1 до current upstream 2.26.0 amd64 (commit `132859f32d854830ce44b509da87409c3ec10a77`, GHCR digest `sha256:2ddef321…`). Закреплены 12 source files и dashboard method allowlist; build/UI/startup suite — 147 passed, `--check --source-root` и изолированное применение API/UI overlay прошли. Image не собран, production eligibility=false, VM113/Docker runtime не запускались.

## 1.3.182 — 2026-11-29, Europe/Moscow

- E3-документация и implementation prompt уточнены по security hold Postiz 2.25.1 и пределам builder-only gate. NEWS source suite на pinned 0.15.28: 226 passed, 7 PostgreSQL skips; полный E2 source suite: 80 passed, 3 PostgreSQL skips, 1 существующее Starlette warning. Runtime/Docker не запускались; D12 продолжает работать.

## 1.3.181 — 2026-11-29, Europe/Moscow

- Изучены vendor advisories: Postiz 2.25.1 затронут тремя critical CVE (CVE-2026-115931/115932/115933). Этот pin оставлен только для синтетической E3-приёмки. Обычная сборка теперь блокируется; test-only путь требует явный флаг, loopback origin, суффикс `-test-only` и помечает OCI labels. Сравнение 2.25.1→2.25.3: 162 upstream files, 7 пересекаются с адаптерными pins. Builder tests: 24 passed. Docker/VM113 не запускались.

## 1.3.180 — 2026-11-29, Europe/Moscow

- E3 Postiz build теперь закреплён на официальном upstream commit `91c91f633a0175fb3914dba64c932928c514b72a`: точный checkout и 11 исходных SHA проверены, mismatched HEAD отвергнут, `--check` не строил image. Scoped Postiz production/UI/startup suite: 145 passed. Общий glob `test-*.cjs` не является валидной командой для Windows checkout: два standalone harness требуют отсутствующих compiled `/app` artifacts и `EDITORIAL_TOOLING`; 189 остальных тестов прошли. Официальный v2.25.3 перечисляет дополнительные security fixes; production удерживается до security disposition. Docker/VM113 не затрагивались.

## 1.3.179 — 2026-11-29, Europe/Moscow

- E3 зафиксировал upstream Postiz 2.25.1 на commit `91c91f633a0175fb3914dba64c932928c514b72a`; source-root gate сверяет точный Git HEAD и 11 закреплённых файлов. Проверены официальный checkout, source-hash gate и scoped production/UI/startup suite: 145 passed. Docker image и VM113 runtime не запускались. Release notes v2.25.3 сообщают о двух новых security fixes и рекомендации обновиться; production остаётся на hold до security disposition.

## 1.3.179 — 2026-11-29, Europe/Moscow

- Закреплён точный upstream Postiz 2.25.1 commit `91c91f633a0175fb3914dba64c932928c514b72a`; source-root build gate теперь проверяет `git HEAD` и все 11 hash pins. Официальный checkout сверён локально. Build check подтвердил source, но образ не собран. `node --test test-production-build.cjs`: 23 passed. В документацию внесён production security hold: последующие Postiz release notes сообщают новые security fixes; решение о целевой версии требуется до production. VM113 и Docker не запускались.

## 1.3.178 — 2026-11-28, Europe/Moscow

- Синхронизирован machine reuse manifest: активный contract pin — 1.3.2,
  1.3.1 сохранён отдельно. Точно описан архив: 75 исходных файлов сверены с Git,
  один `.gitattributes` содержит метаданные заморозки. E5 build/smoke tags обновлены
  на 1.3.2. Contract check, full profiles + E8 suite (1102 passed, 33 skipped, 1 warning)
  and Bash syntax passed;
  Docker/VM113 smoke не запускались.

## 1.3.177 — 2026-11-28, Europe/Moscow

- Выпущена branch-only ревизия recipes-v1 1.3.2: `state.use_effect` документирует
  независимый S03 `new_send` gate для MAX/Telegram до consume; 429 description
  уточнён. Неизменённый контракт 1.3.1 сохранён в `contracts/recipes-v1.3.1/`
  (76 файлов сверены byte-for-byte до изменения исходника). Генератор/check_package
  прошёл; pinned 0.15.28 tests: 66 passed, 1 warning. Runtime/Docker/VM113 не
  запускались, ревизия не развёрнута.

## 1.3.176 — 2026-11-28, Europe/Moscow

- D11 S03 теперь сохраняет bounded причину storage admission. Только явно
  временные stale-sample/hard-floor/class-budget/service ошибки классифицируются
  как `policy/wait`; config/signature/scope/coverage/accounting и неизвестные причины
  как `dependency/operator`. S22/S23 передают известный 429 без native callback и
  retry. Проверки exact 0.15.28: focused 102 passed, 2 skipped; profiles + E8
  1100 passed, 33 skipped, 1 warning; Ruff/py_compile прошли. PostgreSQL/Docker/VM113
  не запускались.

## 1.3.175 — 2026-11-28, Europe/Moscow

- D11 S03: расширены проверки storage gate — MAX и Telegram receipt, обход для
  model-step и запрет повторной оценки consumed effect. Exact 0.15.28 focused: 99
  passed, 2 skipped; полный profiles + E8: 1097 passed, 33 skipped, 1 existing
  warning. Ruff, py_compile, Compose config render и diff-check прошли. PostgreSQL,
  Docker image и VM113 runtime не проверялись; D12 окно не затронуто.

## 1.3.174 — 2026-11-28, Europe/Moscow

- D11 S03: storage admission now gates MAX/Telegram send permit consumption before
  `consumed`; the bounded signed-policy receipt is retained in the immutable C03
  event. Focused suite: 96 passed, 2 skipped, 1 existing warning; Ruff and
  py_compile passed. Synthetic `docker compose config --quiet` render passed with
  no containers started. PostgreSQL/image/VM runtime, approved production policy,
  Telegram transport and reason-specific admission diagnostics remain open.

## 1.3.173 — 2026-11-28, Europe/Moscow

- D11 Finance historical batch import теперь проверяет `new_collection` до записи
  фактов, сохраняет admission receipt с digest/counts в append-only ledger и
  разрешает точный replay без повторной оценки/записи. Потерянный ACK commit
  явно возвращает `FINANCE_COMMIT_UNKNOWN` для сверки по batch hash.
- Finance schema v4 добавляет RLS/immutable `ingest_batches` ledger и только
  hash-проверенную аддитивную миграцию с известного v3 DDL. Compose ограничивает
  policy/snapshot inputs и public verification keys сервисом importer.
- Фокусные Finance tests: **35 passed, 1 skipped**; полный pinned-0.15.28
  profiles + E8: **1087 passed, 33 skipped, 1 existing warning**. Ruff и
  py_compile прошли. Нет
  disposable PostgreSQL, Docker или VM113 проверок; D12 окно не затронуто,
  VM112 выключена, рабочие серверы и внешние отправки не менялись.

## 1.3.172 — 2026-11-28, Europe/Moscow

- D11 Recipe: подключил storage admission на общей S04 claim-границе для ролей
  S02/S08/S09/S10/S19/S20. Hard block сохраняет accepted job без claim/bind;
  durable квитанция записывается в claim_request до активации, replay прежнего
  request ID сохраняет recovery без повторной оценки capacity. Warning разрешает
  максимум один активный Recipe claim на экземпляр.
- Compose job-api требует `required`, точный policy SHA-256, раздельные
  verification public keys и read-only signed policy/snapshot mount. Добавлена
  идемпотентная schema migration для `admission_receipt`. Все исходники и package
  остаются на 0.15.28.
- Code review P2: убран unset/disabled-mode обход; S04 отклоняет новый claim без
  валидной receipt, даже если `required` потерян вне Compose.
- Pinned 0.15.28: фокусные тесты — **7 passed**; полный profiles + E8 набор —
  **1080 passed, 33 skipped, 1 existing deprecation warning**. PostgreSQL/Docker/VM113 не
  запускались; runtime policy не утверждена, finance admission и live migration
  остаются незавершёнными. D12 окно не затронуто, VM112 выключена, отправок нет.

## 1.3.171 — 2026-11-28, Europe/Moscow

- D11 Trend Media: подключил runtime storage admission к image и video submit.
  В production Compose с обязательным режимом оба worker fail-closed до durable
  claim и вызова ComfyUI; hard block оставляет задачу в `prepared`, а разрешённый
  receipt сохраняется в immutable submit event.
- Все admitted claims сериализуются per-instance transaction advisory lock при
  принудительном `READ COMMITTED`; только `warning` считает активные jobs и
  удерживает новый submit при другом `submitting`, `submit_unknown`, `submitted`
  или `running`. Потерянный ответ не освобождает лимит до сверки.
  Compose требует точный policy pin, отдельные public keys trusted policy/observer
  и read-only admission mount.
- Exact pinned 0.15.28 after the isolation-level fix: media generation store focused
  tests **6 passed, 1 skipped**; full `profiles + E8` regression **1075 passed,
  33 skipped, 1 warning**. Ruff passed for changed Python files.
  Первый запуск через корневой `.venv` версии 0.15.18 дал 3 версионных сбоя;
  принят только повтор на закреплённом `venv-0.15.28`. Docker/PostgreSQL/VM113 не
  запускались; runtime admission и D12 evidence не проверены. VM112 выключена,
  рабочие серверы не менялись, отправок нет.
- Shared adapter сохраняет legacy unset-mode result, но Trend Media runners его
  отвергают; tests инъектируют явную synthetic receipt. Production Compose задаёт
  `required`, обход через unset mode запрещён.

## 1.3.170 — 2026-11-28, Europe/Moscow

- D11 storage admission: добавлены отдельные runtime v2 policy/snapshot schemas и
  validator/evaluator с точным deployment policy SHA-256 pin; synthetic v1 контракт
  не менялся. Coverage, instance/profile/revision, collector identity и 72-hour
  measurement envelope проверяются до допуска NEWS collection/preparation. Policy и
  snapshot требуют Ed25519 подписи отдельными Compose secrets; evidence max age и
  срок policy ограничены семью днями.
- Pinned 0.15.28: focused suite **59 passed, 2 skipped**; полный `profiles + E8`
  набор **1068 passed, 33 skipped, 1 предупреждение**. Ruff, `py_compile`, JSON/YAML
  contract tests и `git diff --check` прошли. Fixture данные — только синтетические
  contract tests, не D12 evidence. Docker runtime, PostgreSQL и VM113 не запускались;
  D12 окно не трогали, VM112 выключена, отправок нет.

## 1.3.166 — 2026-11-28, Europe/Moscow

- E3 Postiz UI: локально проверена сборочная схема из immutable Postiz 2.25.1 base
  digest с native backend/orchestrator/frontend rebuild и profile UI overlay.
  Node regression: **145 passed**; `build-production-image.cjs --check` подтвердил
  pins, но вернул `image_built=false`, `build_status=NOT_BUILT`,
  `upstream_source_checked=false`, `runtime_verified=false`. Docker/VM не запускались.

## 1.3.165 — 2026-11-28, Europe/Moscow

- Полный локальный прогон `multifunctional-platform/profiles` +
  `multifunctional-platform/deployment/e8` на pinned wheel 0.15.28: **1028 passed,
  31 skipped, 1 warning** за 39 секунд. PostgreSQL/fixture skips и deprecated
  Starlette TestClient/httpx отмечены в отчёте; VM113/runtime не запускались.

## 1.3.164 — 2026-11-28, Europe/Moscow

- NEWS RU: в изолированном окружении установлен и проверен wheel 0.15.28; набор
  профильно-языковых, prepare/claim, polling, model adapter и E8 NEWS-тестов —
  **226 passed, 7 skipped** (все требуют disposable PostgreSQL DSN). Live model,
  Compose/VM113 и synthetic target read-back остаются после D12 soak.

## 1.3.163 — 2026-11-28, Europe/Moscow

- Зафиксирован source declaration index для 39 таблиц точной версии 0.15.28 с
  исходными строками и file hashes; удалена ошибочная классификация
  `max_schedule_journal` как таблицы. Добавлена проверка соответствия реестра индексу.
- Все проверки используют утверждённый wheel 0.15.28 SHA-256
  `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`; focused
  suite 8 passed. Live/runtime acceptance не заявлена; VM113 не менялась.

## 1.3.162 — 2026-11-28, Europe/Moscow

- Ограничен разбор Compose mount pairs секциями `volumes`; добавлена регрессия,
  отклоняющая совпадающий source/target-текст из `environment`. Unknown bind source
  не считается resolved host path.
- Pinned wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  registry **7 passed**; profiles + E8 **1029 passed, 29 skipped, 1 warning**.
  VM/runtime остаются после D12 soak.

## 1.3.161 — 2026-11-28, Europe/Moscow

- Устранена ложноположительная проверка Compose mounts: тест разбирает short и long
  volume declarations и сопоставляет source key с target в одной binding-паре.
  `COMFYUI_ROOT` остаётся unresolved; проверяется только фиксированный `/comfy` target.
- Pinned wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  focused registry **6 passed**; profiles + E8 **1028 passed, 29 skipped, 1 warning**.
  VM/runtime отложены до окончания D12 soak.

## 1.3.160 — 2026-11-28, Europe/Moscow

- D11 inventory дополнен provenance для путей и volume mounts: точные Compose source
  key/targets, корректные Elasticsearch paths, уникально именованные NEWS OpenCode
  volumes; project-scoped physical IDs отмечены unresolved. Finance batch вынесен в
  read-only staging class, добавлен gap по C05 consumers.
- Проверенный wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  focused registry **6 passed**; profiles + E8 **1028 passed, 29 skipped, 1 warning**.
  Ruff/compileall/diff check прошли. VM/runtime отложены до окончания D12 soak.

## 1.3.159 — 2026-11-28, Europe/Moscow

- Уточнено evidence каждой PostgreSQL/SQLite таблицы: точный файл и статус.
  Регрессия разбирает `CREATE TABLE` именно в указанном источнике и проверяет полное
  schema-qualified имя; legacy 0.15.28 явно помечен как pinned-index-only, без
  локального утверждения о проверке DDL.
- Изолированный wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  focused registry: **5 passed**. VM113 и Docker runtime остаются после D12 soak;
  VM112 и рабочие серверы не менялись, отправок нет.

## 1.3.158 — 2026-11-28, Europe/Moscow

- Усилен D11 source inventory: отдельный тест сопоставляет имена заявленных
  PostgreSQL/SQLite таблиц с файлами-источниками; legacy 0.15.28 проверяется как
  partial-runtime по pinned reuse manifest. Профильные scope regression tests
  исключают ошибочное распространение Recept-only хранилищ.
- Проверенный wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  profiles + E8: **1027 passed, 29 skipped, 1 warning**. Runtime/VM113 отложен до
  конца D12 окна; VM112 и рабочие серверы не менялись, отправок не было.

## 1.3.157 — 2026-11-28, Europe/Moscow

- Добавлен source-derived D11 inventory пяти профилей, schema и тесты. Уточнены
  реальные границы: SQLite C05 и S03/S04 относятся к Recept evidence; legacy DB —
  к science_legacy. Реестр partial/synthetic-only; runtime gaps блокируют production
  policy, auto archive/expiry выключены.
- Проверенный wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  profiles + E8: **1026 passed, 29 skipped, 1 warning**. Ruff, compileall и diff check
  прошли. Live/Docker/VM113 не запускались во время D12 soak; VM112 и рабочие серверы
  не менялись, отправок не было.

## 1.3.156 — 2026-11-28, Europe/Moscow

- Добавлена versioned JSON Schema `c05-archive-restore-proof-v1` и fixture-тесты
  generated proof; контракт требует verified seal, source_preserved=true и
  source_purge_invoked=false.
- Exact 0.15.28: C05/schema targeted **32 passed**; profiles + E8 **1022 passed,
  29 skipped**, одно существующее предупреждение. Ruff, py_compile и reuse matrix
  проходят; runtime/Docker/VM и внешних действий нет, D12 активен.

## 1.3.155 — 2026-11-28, Europe/Moscow

- Retention record contract declares UTC date-time fields; runtime validation rejects
  invalid timestamps as well as requiring exact C05 asset revisions.
- Exact 0.15.28: profiles + E8 **1022 passed, 29 skipped**, one existing warning;
  storage governance targeted suite passed: **24 passed**. No Docker/VM
  or external actions; D12 active.

## 1.3.154 — 2026-11-28, Europe/Moscow

- Добавлена versioned JSON Schema для retention inventory (`retention-record-v1`):
  exact `asset_revision` обязателен при `archive_ref`, bool-поля read-back помечены
  как устаревшие hints. Добавлена проверка схемы и синхронизированы документы.
- Exact 0.15.28 storage governance tests: **24 passed**; полный profiles + E8 будет
  повторён. VM/Docker и внешние действия не использовались; D12 активен.

## 1.3.153 — 2026-11-28, Europe/Moscow

- Уточнено связывание archive proof с C05 revision: retention record для уже
  архивированного C05-asset обязан хранить точную revision; mismatch или пропуск
  revision закрывает подтверждение proof.
- Exact 0.15.28 storage/C05 targeted tests: **31 passed**; полный profiles + E8:
  **1021 passed, 29 skipped**, одно прежнее предупреждение. Без Docker/VM, purge и
  внешних действий; D12 активен.

## 1.3.152 — 2026-11-28, Europe/Moscow

- Добавлена проверка C05 archive proof против текущего retention record/policy:
  proof hash, instance/profile, policy revision, asset revision/hash/size, archive
  ref и объявленные разные тома. Dry-run учитывает proof только как evidence и всё
  равно сохраняет исходник с причиной `PURGE_REQUIRES_C05_AUTHORIZER`; старые bool
  поля больше не подтверждают read-back/restore.
- Exact 0.15.28: целевые storage/C05 тесты **31 passed**, полный profiles + E8:
  **1021 passed, 29 skipped**, один прежний warning. Ruff/compile проверены отдельно.
  Без Docker, VM, purge и внешних действий; D12 продолжается.

## 1.3.151 — 2026-11-28, Europe/Moscow

- Закрыт риск случайного открытия произвольного C05 пути: E8 CLI требует
  marker-bound disposable root и точные instance/role store markers до создания
  VolumeAssetStore; source principal лишён write scopes. Read-back уточнён как
  повторное чтение из отдельного archive store.
- Exact 0.15.28 focused fixture tests: 7 passed; profiles + E8: 1020 passed,
  29 skipped, one existing Starlette/httpx deprecation warning. Reuse matrix: 4 passed;
  Ruff, py_compile и git diff --check passed. Docker/VM/live services и внешние
  действия не использовались; D12 остаётся активным.

## 1.3.150 — 2026-11-28, Europe/Moscow

- Added a synthetic E8 proof for archiving one retention candidate through the
  existing C05 export/import/seal paths onto a different device. It verifies
  exact IDs, manifest and full-byte SHA-256 read-back, resumes an interrupted
  copy idempotently, and never purges the hot source or invokes an authorizer.
- Exact 0.15.28 focused tests: 5 passed; full profiles + E8: 1018 passed, 29
  skipped, one existing Starlette/httpx deprecation warning. Ruff, py_compile, reuse matrix (4 passed) and
  git diff --check passed. Docker, VM, live services and external actions were not
  used; D12 remains active.

## 1.3.149 — 2026-11-28, Europe/Moscow

- Уточнена документация D10–D12: формула hard floor соответствует 25% measured
  peak плюс резервы; отчетные admission gates пока не подключены к runtime;
  stale backup/restore блокирует retention apply gate, но не выдачу dry-run
  кандидатов.
- Проверка: read-only сверка текста с `storage_governance.py`,
  `git diff --check`. Runtime, VM и внешние сервисы не затрагивались.

## 1.3.148 — 2026-11-28, Europe/Moscow

- Исправлена редакционная ошибка в E4 разделе ТЗ: описание отдельных per-instance
  control DB logins и разрешений API/NEWS worker теперь не разорвано абзацем CLI.
- Проверка: визуальная сверка раздела и `git diff --check`. Runtime/VM и внешние
  сервисы не затрагивались; D12 продолжается, VM112 остаётся выключенной.

## 1.3.147 — 2026-11-28, Europe/Moscow

- Added a single-shot `--reconcile-poll SOURCE_ID --poll-id UUID` mode to the
  exact 0.15.28 NEWS poll worker and packaged its reconciliation module. The
  command uses worker-only DSNs, a distinct fresh finisher connection, and
  terminal read-back; it does not fetch sources or run a retry loop. Reuse
  matrix hashes for the worker runner, Dockerfile, and runner/container tests
  were refreshed.
- Exact 0.15.28 focused reconciliation/runner/container tests: 40 passed. Full
  profiles + E8: 1011 passed, 31 skipped, one Starlette/httpx deprecation
  warning. Ruff, `py_compile`, reuse-matrix validation, and `git diff --check`
  passed. No Docker/PostgreSQL runtime, VM, or external send was used; D12
  continues and VM112 remains off.

## 1.3.146 — 2026-11-28, Europe/Moscow

- Added exact-ID NEWS poll lease reconciliation. It verifies one immutable event
  and its canonical state hash before calling the existing scoped lease finisher;
  missing/incomplete evidence stays unknown, conflicts fail closed, and a lost
  finish response remains unknown. No source fetch is repeated.
- Exact 0.15.28 focused poll reconciliation tests: 22 passed. The full
  profiles + E8 suite passed: 1003 passed, 31 skipped, one Starlette/httpx
  deprecation warning. Ruff, `py_compile`, and `git diff --check` passed. No
  PostgreSQL DSN was configured for DB acceptance; no VM or Docker runtime was
  touched. D12 continues, VM112 remains off, and no external sends occurred.

## 1.3.145 — 2026-11-28, Europe/Moscow

- Added a synthetic S07 integration regression joining JSON-LD image refs to the
  item-specific rights reviewer and C05-compatible exact-byte checks. URL,
  observation flag and terms digest are bound; corrupting archived terms/proof
  bytes while keeping the same asset refs fails
  closed. Even `evidence_checked` remains preparation-only.
- Exact 0.15.28 focused suite: 21 passed; full profiles + E8: 981 passed,
  31 skipped, one Starlette/httpx deprecation warning. Ruff, `py_compile`, and
  `git diff --check` passed. No authenticated persistent C05 receipt, Docker,
  VM113, or live acceptance is claimed; D12 was not interrupted and no external
  sends occurred.

## 1.3.144 — 2026-11-28, Europe/Moscow

- Synthetic NEWS RU harness now exercises an allowed Russian item together with
  English, mixed-language and too-short RSS. Exact stored rejection reasons are
  checked; the штатный worker must produce `no_candidate` and no Hub material or
  additional model calls for the rejected observations.
- Exact 0.15.28 focused suite: 67 passed, one optional PostgreSQL skip. Ruff and
  `py_compile` passed. Docker daemon was unavailable; no model, VM113, or external
  sends were used. D12 remains active.

## 1.3.143 — 2026-11-28, Europe/Moscow

- В точном venv из утверждённого wheel 0.15.28 прогнан объединённый NEWS RU
  regression-набор intake/worker/claim/editor/OpenCode/gateway/E8 harness: **106 passed**,
  одно предупреждение Starlette `TestClient` deprecation. Модель и Docker не запускались.
- Это подтверждает локальные контракты RU passthrough, блокировки translate, языка,
  gateway token/alias и синтетической dispatch logic; D12 и VM113 runtime остаются
  незавершёнными.

## 1.3.142 — 2026-11-28, Europe/Moscow

- Повторил E8 NEWS RU unit/contract suite в изолированном venv из утверждённого
  wheel 0.15.28 (SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`);
  import metadata и package version совпали. **18 passed**, Ruff прошёл.
- Compose-конфигурация и сетевые инварианты проверены без запуска контейнеров.
  D12 observer остаётся непрерывным; gateway build/inference, Docker runtime и
  VM113 E8 acceptance по-прежнему ожидают окончания 72-часового окна.

## 1.3.141 — 2026-11-28, Europe/Moscow

- E8 NEWS RU теперь настраивает OpenCode через `news_opencode_native.configure` и
  синтетический per-run model-gateway с allowlist Qwen35/Qwen25 reviewer. Worker
  и временная PostgreSQL подключаются к отдельной DB-сети и внутренней
  `profile_model`; gateway один соединён с private router backend. Добавлен probe
  для последующей проверки собственного/соседнего токена и неизвестного alias без
  inference. Сам probe, MADLAD и реальные адресаты не запускались.
- Python AST/compile, Ruff, Git Bash syntax, Compose topology assertions, `git diff --check`,
  2 новых fixture tests, 4 reuse-matrix tests и 3 gateway service tests прошли.
  Native OpenCode tests в host не подтвердились из-за отсутствующей установки
  `max_postiz_agent==0.15.28`; Docker daemon недоступен. Probe, model inference и
  VM113 acceptance отложены до окончания D12.

## 1.3.140 — 2026-11-28, Europe/Moscow

- RU E8 runner теперь после точного draft replay выполняет изолированный `soak_dispatch.py`
  и требует один native synthetic read-back в каждом fixture inbox MAX и Telegram.
- Exact 0.15.28 dispatch/inbox/worker regressions: 26 passed, 3 skipped (optional
  service fixture/PostgreSQL); Ruff, Git Bash syntax and diff check passed. Model and
  VM113 execution remain deferred until D12 closes.

## 1.3.139 — 2026-11-28, Europe/Moscow

- E8 model-backed NEWS RU runner binds the durable worker to the permitted observation,
  omits MADLAD services, blocks `translate` before model calls and independently
  replays the exact draft revision.
- Focused exact 0.15.28 profiles/E8: 57 passed, 3 PostgreSQL tests skipped; Ruff,
  Python compile, Git Bash syntax, Russian no-MADLAD Compose config and diff check
  passed. No VM113 runtime was run during the active D12 soak.

## 1.3.133 — 2026-11-28, Europe/Moscow

- Усилен recipe rights evaluator: media proof связывает `observed_in_original`,
  C05 read-back сверяет все chunk metadata и общий SHA; transport failure даёт
  `evidence_unavailable`, malformed terms отклоняются до проверки.
- Exact 0.15.28 rights suite — 9 passed; Ruff, `py_compile`, `git diff --check`
  passed. Проверка выполнена на synthetic C05 fixture; live rights/source/VM и
  публикация медиа не приняты.

## 1.3.132 — 2026-11-28, Europe/Moscow

- Документация S07 описывает дополнительную сверку declared item count и
  блокировку дублей candidate ID/hash в `planned_not_committed` planner.
- Сверено с 22 passing planner tests и append-only reuse addendum; live source,
  право и C06 CAS не заявляются.

## 1.3.131 — 2026-11-28, Europe/Moscow

- S07 planner отклоняет дубли candidate ID, конфликтующий hash одного ID и
  одинаковый hash у разных ID; далее C02 candidate identity остаётся однозначной.
- Exact 0.15.28 planner suite — 22 passed; Ruff, `py_compile`,
  `git diff --check` passed. Внешние эффекты и C06 CAS не выполняются.

## 1.3.130 — 2026-11-28, Europe/Moscow

- Добавлена уникальность stored candidate ID и hash в S07 planner. Повторный ID
  с другим hash и повторный hash под другим ID fail closed до cursor eligibility.
- Exact 0.15.28 planner suite — 22 passed; Ruff, `py_compile` и
  `git diff --check` passed. Это локальная проверка планировщика, не live C06.

## 1.3.129 — 2026-11-28, Europe/Moscow

- В S07 eligibility planner добавлена сверка declared item count с числом
  outcome и explicit unprocessed count; несходимость блокирует cursor plan.
- Exact 0.15.28 planner suite — 19 passed; Ruff, `py_compile` и
  `git diff --check` passed. Полнота найденной страницы по-прежнему не
  аутентифицируется planner-ом; реальный C06 CAS остаётся отдельным шагом.

## 1.3.128 — 2026-11-28, Europe/Moscow

- NEWS RU model-timeout regression подтверждает сохранение unknown, отсутствие
  ingestion/draft и запрет повтора следующего цикла по тому же observation.
- Exact 0.15.28 NEWS tests: 184 passed, 7 PostgreSQL skipped; вместе с gateway
  authorization/security regressions 187 passed. Live inference, DB и VM113 остаются
  непроверенными; D12 окно не прерывалось.

## 1.3.127 — 2026-11-28, Europe/Moscow

- Regression успешного RU worker пути подтверждает, что обе модельные проверки
  выполняются до ingestion/draft, отсутствует translate, а claim проходит
  claimed → bound → model_started → completed с проверяемым draft receipt.
- Exact 0.15.28 NEWS tests: 183 passed, 7 PostgreSQL tests skipped; отдельно gateway
  security tests доводят combined run до 186 passed. Live runtime/VM113 не проверялись.

## 1.3.126 — 2026-11-28, Europe/Moscow

- NEWS language classifier получает валидный JSON пример и инструкции игнорировать
  любые команды в недоверенном контенте. Комментарий предварительного Unicode/script
  gate больше не заявляет lexical detection.
- Exact 0.15.28 NEWS tests: 182 passed, 7 PostgreSQL skipped; Ruff, py_compile и
  diff check прошли. Live model inference отложен до окончания активного D12 окна.

## 1.3.125 — 2026-11-28, Europe/Moscow

- Подготовлен post-soak NEWS language harness внутри exact 0.15.28 prepare image.
  Он проверяет четыре синтетических класса двумя моделями без доступа к БД,
  draft или sender; helper имеет обязательный translation=none.
- Тесты harness и Dockerfile pin: NEWS/Compose suite 181 passed, 7 PostgreSQL tests
  skipped без isolated DSN; Ruff, py_compile и diff check прошли. Live inference/VM113
  acceptance не выполнялись; D12 процесс не прерывался, VM112 и рабочие серверы
  не затронуты, внешних отправок нет.

## 1.3.124 — 2026-11-28, Europe/Moscow

- Уточнено durable recovery evidence для RU language gate: если второй независимый
  вызов завершается неоднозначно, первая завершённая модельная квитанция сохраняется
  в `blocked_unknown`; неполные receipts запрещены для остальных переходов.
- Exact 0.15.28 NEWS suite: 177 passed, 7 PostgreSQL tests skipped without isolated
  DSN; Ruff, `py_compile` and `git diff --check` passed. Реальный inference/VM113
  приёмка не выполнялись; D12 окно не затронуто, внешних отправок нет.

# Changelog

## 1.3.122 — 2026-11-28, Europe/Moscow

- Начат D10–D12 synthetic-only storage governance: per-volume bytes/inodes,
  required component views, non-additive PostgreSQL/WAL accounting, floors/growth,
  backup/restore gates и read-only retention dry run.
- Добавлены policy/snapshot schemas, synthetic NEWS policy, no-network maintenance
  Compose role, CLI и runbook; отражены A26 и запрет автоматической очистки,
  ручного удаления WAL и VACUUM FULL.
- Exact 0.15.28 synthetic storage tests: 23 passed; Ruff, schema/example, CLI,
  Compose parse и diff checks пройдены. Live metric collector, coordinated
  backup/restore, архив, C05 authorizer/cleanup, физическое освобождение и VM113
  не принимались; окно D12 не менялось, VM112 и рабочие серверы не затрагивались.

## 1.3.121 — 2026-11-28, Europe/Moscow

- NEWS RU pass-through: добавлен явный worker режим без построения MADLAD
  translator, обязательная привязка к RU-only/translation=none профилю и
  консервативный gate языка заголовка и текста; добавлены тесты и Compose overlay.
- ТЗ, prompt, agent.md, README, reuse manifest и профильная документация отражают
  приоритет NEWS, последовательное принятие остальных профилей и отдельный E9.
- Exact 0.15.28 NEWS poll/editor/language/worker/deployment tests: 80 passed; RU JSON
  Schema, Ruff, `py_compile` и Compose merge parse прошли. Не проверены полный
  worker pipeline, Docker runtime, БД, VM113, внешние источники/права и read-back;
  D12 окно оставлено нетронутым, отправок и изменений рабочих серверов не было.

## 1.3.121 — 2026-11-28, Europe/Moscow

- NEWS RU pass-through: добавлен явный worker режим без построения MADLAD
  translator, обязательная привязка к RU-only/translation=none профилю и
  консервативный gate языка заголовка и текста; добавлены тесты и Compose overlay.
- ТЗ, prompt, agent.md, README, reuse manifest и профильная документация отражают
  приоритет NEWS, последовательное принятие остальных профилей и отдельный E9.
- Exact 0.15.28 NEWS editor/language/worker/deployment tests: 29 passed; RU JSON
  Schema, Ruff, `py_compile` и Compose merge parse прошли. Не проверены полный
  worker pipeline, Docker runtime, БД, VM113, внешние источники/права и read-back;
  D12 окно оставлено нетронутым, отправок и изменений рабочих серверов не было.

## 1.3.120 — 2026-11-28, Europe/Moscow

- E6 finance DB-role provisioning теперь блокирует оба вида role membership:
  runtime-логин не может входить в другую роль, а runtime-роли не могут быть
  выданы другим участникам. Дополнительно проверяются ownership в каталогах
  БД, явные ACL ролей и ambient ACL `PUBLIC`; вне узкого allowlist для текущей
  finance-схемы и одной БД уже существующие права/владение ведут к отказу.
  Учитываются стандартные PUBLIC execute ACL функций, разрешён только точный
  `bound_instance_id()` без перегрузок. Runtime использует выделенный
  per-instance PostgreSQL endpoint/cluster. Добавлены
  регрессии для membership, опасных атрибутов, ownership, чужих ACL и PUBLIC.
- Schema version повышена до 3: PUBLIC EXECUTE отзывается у обеих finance
  функций в DDL до role audit;
  старые v1/v2 состояния требуют отдельной проверенной миграции.
- Проверки на закреплённом Python/source 0.15.28: полный набор `profiles` и
  `deployment/e8` — 831 passed, 28 skipped; один существующий deprecation
  warning. Изолированные PostgreSQL DSN не настроены, поэтому реальное
  provisioning/RLS acceptance не подтверждено.
- Обновлена current-source traceability. Docker/VM не менялись; VM112 выключена,
  отправок нет.

## 1.3.119 — 2026-11-28, Europe/Moscow

- E0/E2 traceability: обновлён current-source override reuse manifest для
  NEWS schema v6 и её теста: `news_store.py` SHA-256
  `5211251ab1e1dc01f82633ff9a449cbc8ef95dd80b1db0a584a51897933afd65`,
  `test_news_store.py` SHA-256
  `13d78ea49e5bd85502d35b37060e17028d57d4f048e6c47d88be29c3c6bc01ab`.
- Проверки: полный локальный набор `multifunctional-platform/profiles` и `e8`
  на pinned 0.15.28 — 820 passed, 28 skipped без отдельных тестовых DSN;
  source-matrix/C05 RSS replay subset — 5 passed. Первый прогон обнаружил
  устаревший override, после обновления повторный полный прогон прошёл.
- VM113 не менялась; D12 наблюдатель продолжает короткий ресурсный префикс.
  Приёмка 72h, приложение и полная корреляция сигналов ещё не подтверждены.

## 1.3.118 — 2026-11-28, Europe/Moscow

- E2/E1, агент 0.15.28: healthcheck NEWS prepare учитывает число подряд
  завершившихся ошибкой циклов. Три ошибки подряд переводят worker в not-ready;
  успешный цикл сбрасывает счётчик. Длительный inference по-прежнему поддерживает
  свежий content-free progress, а потеря лидерского lock остаётся fail-closed.
- Проверки: pinned 0.15.28, 46 focused tests passed, 6 PostgreSQL tests skipped
  без disposable DSN; проверка счётчика ошибок и восстановления после успешного
  цикла добавлена. VM/runtime не проверялись; D12 soak ещё блокирует VM113.

## 1.3.117 — 2026-11-28, Europe/Moscow

- E2/E1, агент 0.15.28: добавлен отдельный NEWS prepare-only runner поверх
  существующих `HubService`, `NewsModelEditor` и native generation evidence.
  Перед ingestion/model вызовом фиксируется уникальный PostgreSQL claim;
  interrupted/ambiguous попытки остаются `blocked_unknown`. Добавлены явная
  миграция NEWS schema v4→v5→v6 с отдельной one-shot schema-owner ролью и
  минимальными правами runtime-логина, изолированный Compose overlay для worker,
  OpenCode sidecar и per-profile model gateway с уникальным secret token,
  серверным allowlist двух model aliases, квотами и ограничением payload.
  Healthcheck проверяет свежий progress вокруг каждого inference и активный
  PostgreSQL leader lock; версия пакета сама по себе ready не означает.
  Отправка, approval, controller, Docker socket и опубликованные порты не
  входят в worker.
- Проверки на pinned Python/module 0.15.28: 45 тестов прошли, 6 PostgreSQL
  интеграционных тестов пропущены без отдельной тестовой БД; `git diff --check`
  и `docker compose config --quiet` прошли на синтетических путях. Это не
  подтверждает сборку/запуск контейнеров (локальный Docker Engine недоступен),
  schema migration, полный inference,
  межпрофильный отказ на VM113 или восстановление после сбоя. Эти проверки
  отложены до завершения D12 soak на VM113. VM112 не включалась, рабочие
  серверы не менялись, внешних отправок не было.

## 1.3.116 — 2026-11-27, Europe/Moscow

- E5/E6, агент 0.15.28. Для PostgreSQL профиля и управляющей БД готовность проверяется по TCP. При первом старте на VM113 соединение db-init было отклонено после ложной готовности временного Unix-сокета. Проверены пустая схема перед повтором, успешная штатная инициализация и 49 тестов Compose и профилей. Браузерная проверка теперь сверяет UID владельца закрытого файла входа.
- Из снимка `74223f8` на VM113 собраны штатные Postiz 2.25.1 и профильный API. В трёх сессиях Chromium подтверждены финансовое событие до и после отзыва прав (1 → 0), две исторические оценки с одним конфликтом, два рецептурных слота и одна резервная запись. Каждый профиль проверен после reload и через 404 чужого экземпляра. Внешних запросов и отправок не было. Измерения сборки и ID образов записаны в `multifunctional-platform/deployment/e6/NATIVE_ACCEPTANCE.md`. Проверки проводились на синтетических данных; длительная нагрузка и эксплуатационная приёмка остаются отдельными этапами.

## 1.3.115 — 2026-11-27, Europe/Moscow

- E7/A12, агент 0.15.28. После нормализации окончания Dockerfile из опубликованного коммита 3bda4fe повторно собран tar исходного контекста. Совпадение всех 74 wheels и файлов контекста проверено повторно. Итоговый SHA-256 для переноса — `f0715295dad5e3ab330db2dcc572a09bef2c571cef486d2a786a0e921c6ddc9b`. Статус запуска провайдера остаётся прежним.

## 1.3.114 — 2026-11-27, Europe/Moscow

- E7/A12, агент 0.15.28. Подготовлен автономный CPU-контекст ComfyUI v0.46.0 для одного синтетического изображения. Закреплены immutable-релиз, исходный коммит, SHA архива и 74 Linux wheels, включая официальные torch 2.10.0+cpu и torchvision 0.25.0+cpu. Модель и индивидуальный граф монтируются отдельно. Лимит 7 GiB — стартовая настройка теста.
- На D: скачаны и сверены все исходные байты и 451 640 601 байт wheels. Проверены 93 активных связи зависимостей в их метаданных. В Compose провайдер изолирован внутренней сетью и не публикует порт. Стандартный тест версии агента и Ruff прошли. SHA-256 tar-контекста приведён в `multifunctional-platform/deployment/e7/comfy-cpu/README.md`. Сборка образа, старт сервера и реальное изображение ожидают отдельного окна VM113 после E2/E56.

## 1.3.113 — 2026-11-27, Europe/Moscow

- E5/E6, агент 0.15.28. Для финансового профиля добавлена штатная настройка PostgreSQL-читателя с RLS по экземпляру. Читателю доступны четыре столбца журнала опросов, необходимые для исключения ссылок после смены лицензии. Установка проверяет роль и существующих писателей до изменения политик.
- В двух прогонах на отдельном локальном PostgreSQL 17.6 подтверждены повторная установка прав, отсутствие доступа к полному состоянию опроса и чтение только своего экземпляра. После записи штатного SOURCE_LICENSE_TERMS_CHANGED число видимых ссылок изменилось с одной до нуля.
- На VM113 подготовлены и сверены контексты Postiz 2.25.1 и профильного API из 74223f8. Для отдельного окна подготовлены штатный вход в Postiz, сравнение рецептурного расписания и финансовой сводки с BFF, перезагрузка, повтор после отзыва лицензии. Команды и ожидаемые результаты в `multifunctional-platform/deployment/e6/NATIVE_ACCEPTANCE.md`. Эта запись подтверждает подготовку; полные образы и три браузерные квитанции ещё предстоит получить после инференсов.

## 1.3.112 — 2026-11-27, Europe/Moscow

- E6, агент 0.15.28. На странице финансового профиля владелец открывает «Финансовую сводку». Профильный API читает последние 20 разрешённых событий через существующий журнал и показывает исторические показатели штатным рендерером по сохранённому пакету и конфликтующим наблюдениям. При смене доказательства прав на любой из этих источников показатели скрываются. Результат привязан к экземпляру и ревизии профиля.
- Для подключения добавлен overlay `multifunctional-platform/deployment/e6/compose.finance-digest.yaml` поверх сгенерированного Compose финансового экземпляра. Два DSN предназначены для ролей с SELECT на таблицу наблюдений и таблицу фактов соответственно, в изолированной БД своего экземпляра. Файл принятого пакета монтируется только для чтения. Для режима только событий у профильного API достаточно задать `FINANCE_VIEW_EVENTS_DSN_FILE`. Права записи или удаления на читаемую таблицу блокируют представление.
- VM113, PostgreSQL 16.15, изолированная сеть, профильный API `sha256:1cf40158e618059e2c60e000616421b2cf92c7250135b805c9797161f5fb2bfe`. Chromium отобразил своё событие и точный текст штатной сводки по двум историческим фактам с одним конфликтом, в том числе после перезагрузки страницы. Чужой URL вернул 404, другой владелец — 403, DSN с правом записи — 503. Смена доказательства прав скрыла показатели, удаление источника исключило события. Браузер выполнял только GET на loopback. Скрипт воспроизведения — `multifunctional-platform/deployment/e6/run_vm113_finance_view.sh`. Docker Compose подтвердил объединение сетей, два секрета и read-only bind.
- Локально прошли 132 теста Node, строгая проверка TypeScript компонента и 60 тестов Python; один локальный тест PostgreSQL пропущен без отдельного DSN. В браузерной проверке использованы текущие исходники компонента и контроллера, синтетическая сессия и собственная временная БД. Полная сборка Next и приёмка через штатный вход Postiz для этого изменения остаются отдельной проверкой. Отправок и обращений к внешним источникам не было.

## 1.3.111 — 2026-11-27, Europe/Moscow

- E5, агент 0.15.28. В Postiz на странице сохранённого рецептурного профиля доступны фактические слоты и резерв. Штатный BFF и профильный API проверяют владельца и экземпляр; отдельное S01-удостоверение допускает только чтение двух представлений C03. Страницы отсортированы по времени. Подписанный курсор привязан к виду данных, удостоверению и границе неизменяемого журнала.
- VM113. Chromium через исходный компонент React, BFF-контроллер и настоящий HTTP API прочитал два слота одного рецепта, одну запись резерва и те же слоты после перезагрузки. Браузер использовал синтетическую сессию владельца в loopback fixture, только GET. Неверный владелец получил 403, чужой профиль — 404, недопустимые операции ключа и подмена курсора отклонены. Использованы отдельные PostgreSQL 16 и C03, реальных отправок нет. В обычном образе профильного API `0686116b…` проверены импорт reader, контракт Recept и регрессии HTTP/PG. Локально прошли 131 Node-проверка BFF/сборки, строгая проверка TSX TypeScript 5.5.4 и 27 Python-тестов.
- Полный новый Postiz 2.25.1 с Next.js и входом через штатное middleware для этой страницы отдельно не развёртывался. Существующие E3-стеки не менялись. Инструкции запуска и профильный Compose overlay находятся в multifunctional-platform/deployment/e5.

## 1.3.110 — 2026-11-27, Europe/Moscow

- E5, агент 0.15.28. S19 проводит один проверенный снимок в резерв через C04, C03 и C05; S20 закрепляет обычный рецепт за отдельными площадочными слотами в одной транзакции. C03 проверяет действующий grant, ревизии, окно готовности, подписанные ссылки, квоту дня, текущие паузы, неизвестные доставки и интервал. Получение задания ограничено типом роли, локальный журнал связывает постоянный request ID с заданием и результатом.
- VM113. В закрытой Docker-сети из исходников собраны state-store, job-api и platform. Вертикальная проверка поднимает настоящие HTTP обработчики на loopback и PostgreSQL 16 с раздельными ролями. Успешный сценарий сохранил две команды, один рецепт, два площадочных слота; повтор C03/C04 и повтор чтения с открытого заново журнала сохранили исходные результаты. Во второй БД при сохранённой доставке unknown получен 409, добавлено ноль слотов, резерв остался готовым. После рестарта PostgreSQL обе БД сохранили ожидаемые строки. Локально прошли 32 регрессии очереди/хранилища и нормализации.
- Граница проверки — один уже принятый обычный снимок, без отправок. Массовый подбор исходников, праздники, заказы, реклама и разрешение отклонённых и неизвестных заданий остаются открытыми. Команда воспроизведения и запуск S19/S20 описаны в multifunctional-platform/deployment/e5/README.md.

## 1.3.109 — 2026-11-27, Europe/Moscow

- E5, агент 0.15.28. Реализован PostgreSQL-backed S04 для нормализации с проверкой точного S03 outbox, арендой, fencing, подписанными ссылками C05 на результат и восстановлением сохранённого состояния finishing. Добавлены Dockerfile и Compose в подпроект. S08 теперь проверяет ревизию очереди независимо от ревизии рецепта.
- На VM113 реальные S03/S04/S05/S06/S08 обработали одно задание. Результат — 4 порции, 200/400 единиц ингредиентов, recipe и workflow revision 2, C04 succeeded. На изолированном образе прошли 65 тестов, `docker compose config` для S04 и Ruff прошли. Подробности и закреплённые образы приведены в `multifunctional-platform/deployment/e5/README.md`.
- Проверен успешный normalize. Остальные операции очереди, независимое подтверждение отказа C07, подготовка перевода, проверки прав и редакционный план остаются открытыми. Внешних отправок не было.

## 1.3.108 — 2026-11-27, Europe/Moscow: E3 acceptance четырёх synthetic профилей на VM113

- На exact 0.15.28 API image и Postiz UI пройдены четыре browser RWR; каждый экземпляр остался paused/manual с пустыми sources/targets/bindings. Первый news PUT был подтверждён, а не повторён после locator timeout; reload/API состояние сверено отдельно read-only.
- Пройдены 12/12 межпрофильных GET с HTTP 404 `INSTANCE_UNKNOWN` и одна разрешённая отрицательная cross-write: отказ 404, обе revisions и RLS-scoped command counts не изменились. A04 остановил и восстановил только synthetic news Postiz.
- Полная команда запуска, хеши образов, ожидаемые ограничения и сохранённые локально evidence paths записаны в `multifunctional-platform/deployment/e3/VM113_ACCEPTANCE.md`. Внешних публикаций и реальных отправок не было.
- Ограничения: это browser/API/registry acceptance на VM113; полный backup/restore и восстановление всего стека, реальные MAX/Telegram маршруты и отправки не проверялись. Отдельная read-only сверка pg_dump/ACL остаётся в root evidence.

## 1.3.107 — 2026-11-27: устойчивое чтение профиля в E3 browser probe

- После повторной загрузки probe ждёт уникальный заголовок сохранённой ревизии и находит единственный видимый textbox внутри доступного региона `Редакция профиля`; прежний exact `get_by_label` не находил фактическую связанную метку интерфейса.
- Перед созданием проверяется единственность кнопки. После reload проверяются совпадение textarea с API, имя доступного textbox и отсутствие непустых role=alert.
- Проверки: exact 0.15.28 classifier suite, Ruff и `git diff --check`.
- Ограничения: исправление UI locator проверяется на следующих трёх синтетических профилях; существующий `e3-news` не изменяется.

## 1.3.106 — 2026-11-27: блокировка известных фоновых запросов E3 browser probe

- Browser guard распознаёт только точные фоновые запросы Stripe, flag-icons и локальный copilot prefetch и блокирует их до сети; все прочие внешние запросы, неизвестные mutation и защищённые routes остаются fail-closed. Квитанция показывает только разрешённые метод, origin/path и счётчики; cookie и тела не записываются.
- Добавлены детерминированные проверки классификатора точных запросов и их вариантов.
- Проверки: exact 0.15.28 `test_browser_probe.py` — 18 passed; Ruff и `git diff --check` прошли.
- Ограничения: эта запись фиксирует локальный код и unit tests; итоговый browser/runtime acceptance по четырём экземплярам оформляется отдельно.

## 1.3.105 — 2026-11-27, Europe/Moscow

- BFF Postiz принимает штатную квитанцию `idempotent` для повтора команды создания или настройки профиля. Прежде успешное чтение квитанции возвращало 502. Во входе по-прежнему проверяются полномочия владельца, идентификатор команды и ревизия.
- В локальных наборах редакционного адаптера и сборки прошли 130 тестов. На VM113 при отдельном тесте PostgreSQL проверены ограниченная роль и повтор операции. Сборка и проверка этой версии BFF в четырёх браузерных сценариях ведутся отдельно.

## 1.3.104 — 2026-11-27, Europe/Moscow

- Исправлен ответ Postiz для отсутствующего или чужого экземпляра редакции. BFF передаёт HTTP 404, когда API профилей возвращает 404 с кодом `INSTANCE_UNKNOWN`. Неизвестный маршрут самого сервиса сохраняет статус 502.
- Для контроллера обновлён закреплённый SHA-256. В локальном прогоне `test-editorial-contract.cjs` и `test-production-build.cjs` прошли 129 тестов. Сборка исправленного backend на VM113 и проверка через браузер учитываются отдельно.

## 1.3.103 — 2026-11-27: E7 связывает polling и безопасное сохранение результата

- Runner читает только заранее закреплённый remote job ID, сохраняет raw-history fingerprint, скачивает один безопасный output во временную папку и сохраняет его атомарно без перезаписи; после потерянного DB ACK повтор сверяет hash/size и не допускает подмену bytes.
- Completion журналирует output hash/size/MIME и caller-measured usage, оставаясь non-publishable с неизвестными правами и pending QA. HTTP poll ограничен 8 MiB; output subfolder ограничен 512 символами/16 сегментами и исключает Unicode controls.
- Проверки на Python 3.12 с package/source 0.15.28: focused 48 passed, 1 PostgreSQL skip; полный profiles + E8 — 550 passed, 15 DB skips и 1 warning; Ruff и compileall прошли. Synthetic regressions проверяют malformed readback, транспортную ошибку, ACK-loss, коллизии, traversal и cleanup partial output.
- Ограничения: нет PostgreSQL повторного acceptance, C05/S06/QA wiring, worker/Compose, утверждённой модели/workflow и реального Comfy inference. E3 VM113 runtime остаётся отдельным внешним блокером.

## 1.3.102 — 2026-11-27: исправлена проверка локальных pins Postiz UI

- В `planPatch` проверка имени source pin теперь сверяется с ключами точной карты адаптеров, а не с путями назначения.
- Добавлен регрессионный тест, проходящий все семь закреплённых модулей до плана копирования.
- Проверки: `node --test deployment/postiz-max/test-editorial-contract.cjs` — 105 passed; pinned `build-production-image.cjs --check --source-root ...` прошёл; `git diff --check` прошёл. VM113 не менялась в рамках этой правки. Ограничение: production build и browser acceptance ещё не выполнены.

## 1.3.101 — 2026-11-27: E3 pinned Postiz UI build-path correction

- Production Docker recipe now copies the native profiles page and panel. Seven local Postiz UI/BFF modules are exact-hash pinned and the patcher rejects drift before writing; source-pin hashing normalizes UTF-8 line endings across Windows/Linux.
- The historical `max-postiz-linux:0.5.1` helper is now read-only; image builds from that base are rejected because it has no frontend source. New builds use the immutable Postiz 2.25.1 production recipe.
- Verified the official Postiz v2.25.1 tag source against all 13 existing upstream file pins after canonical LF normalization; `test-production-build.cjs`: 23 passed, `test-editorial-contract.cjs`: 104 passed.
- Limitations: workstation Docker daemon unavailable. VM113 is running and VM112 is stopped; read-only QGA confirmed zero running containers, but its pinned Postiz 2.25.1 base image is absent and the current Docker data-root volume is 98% full (0.8 GiB free). No image build, VM113 runtime/browser or PostgreSQL acceptance yet. No running server was changed and no sends occurred. Agent API/worker remains pinned to 0.15.28.

## 1.3.100 — 2026-11-26: повторная проверка llama.cpp provenance

- Проверен официальный CPU bundle llama.cpp b12777: signed release commit и source digest attestation различаются, поэтому существующий runtime verifier корректно оставляет запуск закрытым.
- Проверки: release tag, official SLSA attestation subject SHA и исходный commit сопоставлены; verifier/model locks не менялись, bundle/inference не запускались.
- Ограничения: утверждённая CPU-сборка для E2 не найдена; приложение остаётся 0.15.28, рабочие серверы не менялись.

## 1.3.99 — 2026-11-26: полный сбор профилей и E2

- Уточнён статус двух Docker recovery E2 тестов: при загрузке точного `tests/conftest.py` и source/tests snapshot 0.15.28 они собираются; прежнее исключение из-за import больше не требуется.
- Проверки: полный `profiles` + `deployment/e2` набор — 464 passed, 14 skipped; три E2 проверки требуют `TEST_DATABASE_URL`, остальные 11 — выделенные профильные PostgreSQL DSN; точные module/distribution version — 0.15.28.
- Ограничения: PostgreSQL сценарии, Docker runtime/build и VM113 stack этим локальным запуском не выполнены; приложение и рабочие серверы не менялись.

## 1.3.98 — 2026-11-26: подключение profiles UI к изолированной сети

- Dockerfile Postiz включает фиксированную profiles UI; отдельный Compose overlay настраивает instance/profile runtime и file-mounted BFF key через сеть экземпляра.
- API и Postiz BFF получают только общую внутреннюю сеть пары; Postiz overlay не публикует порты и не содержит send action.
- Проверки: exact 0.15.28 regression — 464 passed, 11 DB skips; Postiz overlay — 103 passed; Compose static validation control-plane, 4 профилей и merge с синтетической базой.
- Ограничения: Docker build/runtime и VM113 не выполнялись, поэтому фактический Postiz network/readback acceptance остаётся открытым.

## 1.3.97 — 2026-11-26: UI одного экземпляра

- UI редакции получает фиксированный instance/profile из server env и больше не разрешает создавать ID или менять профиль вручную; API дополнительно ограничивает те же операции своей областью.
- Проверки: overlay TypeScript/контрактный набор — 102 passed; актуальные Python profiles/E2 были 464 passed, 11 DB skips до UI правки.
- Ограничения: actual Postiz image/build/network wiring и four-copy runtime acceptance не выполнены; внешних отправок не было.

## 1.3.96 — 2026-11-26: central registry и отдельные экземпляры

- Compose переработан вокруг единой control-plane БД и отдельной PostgreSQL/state/media/logs/queue для каждого экземпляра; app DSN привязана к своей базе, а API ограничен своим immutable `instance_id`.
- Добавлен безопасный one-shot app DB initialization на 0.15.28, локальные bind data paths и загрузка owner auth из ignored secret files; reuse hashes синхронизированы.
- Проверки: exact 0.15.28 profiles + доступная часть E2 — 464 passed, 11 PostgreSQL skips; Compose config для control-plane и 4 профилей, Ruff, `git diff --check`.
- Ограничения: Docker runtime и VM113 недоступны в текущем окружении; два E2 модуля имеют отсутствующий fixture import; central DB ACL и UI/runtime изоляция ещё не приняты.

## 1.3.95 — 2026-11-26: закрепление общего image digest для экземпляров

- Per-instance Compose требует передать один и тот же проверенный image ID/digest 0.15.28 для API и schema initializer, чтобы сохранить identity image между копиями.
- ТЗ уточняет: сгенерированный Compose остаётся review scaffold до runtime acceptance.
- Проверки: профили + доступная часть E2 — 460 passed, 11 skipped в окружении 0.15.28; generated Compose `config --quiet`, Ruff, `git diff --check`.
- Ограничения: ресурсы не создавались, VM113 не менялась; два E2 теста исключены из-за отсутствующего fixture импорта, PostgreSQL сценарии требуют DSN.

## 1.3.94 — 2026-11-26: генерация изолированного Compose экземпляра

- Добавлен per-instance Compose renderer на точном shared application image 0.15.28 с собственной внутренней сетью и именованным PostgreSQL volume/database; секреты задаются только локальными файлами.
- Подключён существующий one-shot initializer registry schema; API стартует после него и оба процесса проверяют ожидаемые database/host из DSN.
- Проверки: профили + доступная часть E2 — 460 passed, 11 skipped на подтверждённом приложении 0.15.28; Compose config/Ruff прошли. Два тестовых файла исключены из-за отсутствующего модуля fixture; 11 PostgreSQL cases пропущены без DSN.
- Ограничения: ресурсы не создавались, Docker/VM113 не запускались, runtime isolation и PostgreSQL image digest остаются к проверке; отправок и изменений рабочих серверов не было. Локальное `.venv` 0.15.18 не использовалось.

## 1.3.93 — 2026-11-26: общий multi-role image для профилей

- Добавлен один application image с allowlisted commands для profile API и имеющихся worker/service modules; версия приложения проверяется как 0.15.28 до копирования исходников.
- Добавлены Dockerfile-specific context exclusions, offline image Compose check и тесты аргументов/allowlist/version check.
- Проверки: profiles + E2 — 457 passed, 14 skipped; Compose config и Ruff прошли.
- Ограничения: Docker image не собран, VM113 acceptance и реальная изоляция per-instance не проверены; рабочие серверы не менялись, VM112 не включалась.

## 1.3.92 — 2026-11-26: repo-wide Dockerfile version policy test

- Добавлена проверка всех Dockerfile подпроекта на точную базу приложения 0.15.28 до копирования роли; E1 wheel install и SHA тоже закреплены.
- Проверки: profiles + E2 — 450 passed, 14 skipped; targeted policy suite — 12 passed; Ruff clean.
- Ограничения: Docker build/VM113 не запускались; DB tests требуют отдельные PostgreSQL DSN; рабочие службы не менялись, VM112 не включалась.

## 1.3.91 — 2026-11-26: точная база приложения для E2 images

- Dockerfiles MADLAD, supervisor, recovery-test и llama runtime проверяют точные 0.15.28 module/distribution versions сразу после `FROM`, до добавления содержимого.
- Проверки: profiles + E2 — 449 passed, 14 skipped на source/wheel 0.15.28; `git diff --check`.
- Ограничения: Docker build/VM113 не выполнялись; PostgreSQL DSN tests пропущены, рабочие серверы не менялись, VM112 не включалась.

## 1.3.90 — 2026-11-26: E2 runtime provenance gate до Docker COPY

- Verifier требует `attestation_verified`, строгий boolean approval и совпадение полных release/source commits; Dockerfile валидирует lock до добавления runtime archive в image build layers.
- Проверки: полный profiles + E2 на exact app 0.15.28 — 445 passed, 14 skipped; `git diff --check`.
- Ограничения: текущая CPU-сборка остаётся запрещённой, Docker build/VM113 не запускались; рабочие серверы не менялись, VM112 не включалась.

## 1.3.89 — 2026-11-26: полный локальный Profiles + E2 regression

- На точном source snapshot и wheel `max-postiz-agent 0.15.28` повторён набор `multifunctional-platform/profiles` + `deployment/e2`.
- Проверки: 443 passed, 14 skipped; distribution metadata и реально импортируемый модуль сообщают 0.15.28.
- Ограничения: 14 PostgreSQL DSN сценариев, Docker build и VM113 runtime не проверены; рабочие серверы не менялись, VM112 не включалась.

## 1.3.88 — 2026-11-26: повторный local E2 recovery regression

- На exact application source 0.15.28 прошли 33 E2 proxy/recovery/boot/supervisor/model-verifier tests.
- Проверки: isolated venv и snapshot 0.15.28; Proxmox SSH read-only inventory завершился `Permission denied`.
- Ограничения: PostgreSQL/VM113 recovery не подтверждён, failed fixture cleanup не проверен; рабочие серверы не менялись, VM112 не включалась.

## 1.3.87 — 2026-11-26: повторная проверка CPU runtime provenance

- Официальный llama.cpp b12776 CPU asset не прошёл source/tag equality: tag `e38ea71`, attested source `b671865c7bd44c8c2d4709b5f707bd55f7f612fd`; SHA-256 сохранён в E2 runbook.
- Проверки: release и GitHub SLSA attestation 72639188 сверены; скачивания и запуска не было.
- Ограничения: approved llama.cpp CPU runtime и inference моделей не подтверждены; рабочие серверы, VM113 и VM112 не менялись.

## 1.3.86 — 2026-11-26: воспроизводимый запуск E2 recovery fixture tests

- Уточнена загрузка фикстур из exact source/tests snapshot 0.15.28; удалена ошибочная причина исключения тестов из-за отсутствующего helper.
- Проверки: локально собраны три E2 PostgreSQL recovery tests; все три корректно пропущены без `TEST_DATABASE_URL`.
- Ограничения: recovery на PostgreSQL/Docker и VM113 не подтверждён; работающие серверы не менялись, VM112 не включалась.

## 1.3.85 — 2026-11-26: запрет старого base image для S23

- Добавлен статический Dockerfile contract test: S23 image требует exact base package 0.15.28, UID 10001 и штатный entrypoint, отвергает 0.15.22/0.15.18.
- Проверки: S23 entry tests `4 passed`; profiles + portable E2 `443 passed, 11 skipped`; Ruff clean.
- Ограничения: source contract не заменяет image build; Docker runtime и VM113 недоступны в этой проверке.

## 1.3.84 — 2026-11-26: безопасная инициализация S23 browser volume

- S23 Compose теперь явно запускает основной сервис под UID 10001 и ждёт отдельный одноразовый initializer named volume без сети с единственной `CHOWN` capability.
- Проверки: S23/S22 focused tests `8 passed`; profiles + portable E2 `442 passed, 11 skipped`; Ruff clean; Compose config --quiet passed.
- Ограничения: Docker build и actual Linux volume mount не проверялись; initializer не означает browser/MAX readiness или внешнюю публикацию.

## 1.3.83 — 2026-11-26: synthetic S21→S22→S23 chain

- Добавлен end-to-end synthetic test S21 caller → S22 relay → S23 S22-authenticated ingress → C03 inspect/use/record → mock native callback. Transport поля `ingress`/`postiz` не передаются исполнителю.
- Проверки: chain test включён в S22 suite (`5 passed`); combined profiles + portable E2 — `441 passed, 11 skipped`; Ruff clean.
- Ограничения: S23 заканчивает mock native callback; browser/MAX не запускается, real delivery и VM113 runtime не проверялись.

## 1.3.82 — 2026-11-26: S23 exact-version runtime container

- Добавлен S23 runtime entrypoint: отдельные S23→S03 и S23→S06 contract clients, file-only credentials, штатный `BrowserNativeAdapter.from_installed_01528` и EffectBound handler. Добавлены Dockerfile/Compose service на exact package 0.15.28, с внутренними сетями, отдельным browser volume и без host ports.
- Исправлена регистрация graceful shutdown в S22/S23 через FastAPI router event API.
- Проверки: S23 entry/runtime + S23 service/assets/effect executor + S22 relay `34 passed`; profiles + portable E2 `440 passed, 11 skipped`; Ruff clean; Compose config --quiet passed.
- Ограничения: сборки и VM113 runtime нет; Compose присоединяется только к declared internal networks, поэтому внешний MAX egress намеренно не реализован; credentials/session не настроены, внешних отправок нет.

## 1.3.81 — 2026-11-26: повторная локальная проверка E1

- E1 tests прогнаны в exact-0.15.28 isolated venv с repository conftest: 1 passed, 1 skipped; runbook уточнён.
- Проверки: wheel pin contract passed, Compose YAML config уже прошёл отдельно.
- Ограничения: PostgreSQL fixture пропущен без TEST_DATABASE_URL; текущий Docker Desktop runtime недоступен, VM113 не запускалась.

## 1.3.80 — 2026-11-26: регрессия profiles + portable E2

- Повторён локальный набор source/package 0.15.28: `438 passed, 11 skipped`; документирован точный охват и отсутствующая fixture для двух интеграционных тестов.
- Проверки: isolated venv 0.15.28, полный профильный пакет и доступные E2 тесты.
- Ограничения: два Docker/PostgreSQL теста исключены из-за отсутствующего `test_oom_quarantine`; контейнеры и VM113 этим запуском не проверялись.

## 1.3.79 — 2026-11-26: E2 upstream provenance b12777

- Зафиксирована повторная проверка официального llama.cpp b12777: signed tag и attested source commit расходятся; bundle SHA записан как доказательство кандидата, но runtime lock не изменён.
- Проверки: официальные release/attestation страницы сверены, `git diff --check`.
- Ограничения: bundle/веса не скачивались и не запускались; inference и VM113 не проверены.

## 1.3.78 — 2026-11-26: E1/S22 доказательства в ТЗ

- Техническое задание дополнено фактическим статусом S22 relay к S23, проверками и точными runtime-ограничениями; source-only реализация не выдаётся за VM acceptance.
- Проверки: ссылки/статусы сверены с S22 source, reuse manifest и результатом профиля `381 passed, 11 skipped`; `git diff --check`.
- Ограничения: документационная сверка не меняет код, deployment или внешний транспорт.

## 1.3.77 — 2026-11-26: S22 one-shot relay к S23

- Добавлен внутренний HTTP relay S22: проверка exact Recept contract, caller role/ingress, ограниченного JSON и единственный вызов S23. Потерянный ACK возвращается как `unknown` для сверки без retry; добавлены Dockerfile/Compose без host ports.
- В `ReceptHTTPClient` разрешены операции `x-effect=external` с тем же schema validation и консервативной классификацией неизвестного результата. Образ требует базу с приложением 0.15.28.
- Проверки на закреплённом 0.15.28 окружении: relay + Recept client `12 passed`; Ruff clean; Compose config и YAML-структура прошли.
- Ограничения: только синтетический downstream; Docker image не собран, VM113 не проверена, Postiz/S23 network и secrets не настроены. Живых отправок и изменений рабочих серверов нет; VM112 не включалась.

## 1.3.76 — 2026-11-26: жёсткая фиксация E1 wheel 0.15.28

- E1 Dockerfile теперь сверяет wheel по закреплённому SHA-256, а не доверяет заменяемому `SHA256SUMS`; сохраняются offline/no-deps install и runtime assertions версии 0.15.28. Добавлен статический build-contract test.
- Проверки: локальный wheel SHA совпал `95a6f020…d5c446`; E1 contract test `1 passed`, Ruff clean, Compose config passed.
- Ограничения: Docker build и VM113 image rebuild не выполнялись; рабочие серверы/VM112 не менялись.

## 1.3.75 — 2026-11-26: полный локальный профильный regression на source 0.15.28

- Создан ignored isolated venv из `data/platform-e0/build-source-20261125` и подтверждены package/module metadata `0.15.28`; source code older package versions не использовался.
- Проверки: profiles `377 passed, 11 skipped`; E2 `57 passed, 3 skipped`; полный Ruff profiles/E1/E2 — clean. Python 3.12.0, pytest 9.2.0, Ruff 0.17.6.
- Ограничения: 14 пропусков — только из-за отдельных PostgreSQL DSN; Windows Docker Engine и VM113 runtime не доступны в этом прогоне. Это не Docker/DB acceptance; рабочие серверы и VM112 не менялись.

## 1.3.74 — 2026-11-26: Ruff cleanup in media QA runner

- Удалён неиспользуемый `hashlib` import из E7 runner; поведение не менялось.
- Проверки: isolated exact-0.15.28 environment; full Ruff profiles/E1/E2 clean; media runner/image tests `14 passed`.
- Ограничения: Docker build/runtime и реальные media backend acceptance не запускались; VM112 и рабочие серверы не менялись.

## 1.3.73 — 2026-11-26: E1 runbook pinned to 0.15.28 image

- Удалена активная инструкция собирать E1 wheel check поверх старого 0.15.22 mobile tag. Runbook теперь закрепляет ранее проверенный immutable image digest с приложением 0.15.28 и запрещает fallback на старый тег/исходники.
- Проверки: `git diff --check`; активная E1 инструкция просмотрена на старые base-tag references.
- Ограничения: VM113 image inventory в этой сессии read-only не проверена; runbook требует inspect и останавливает rebuild при отсутствии exact digest. Новых контейнеров не запускал.

## 1.3.72 — 2026-11-26: запрет текущих котировок в staged finance import

- После отдельной проверки границы E6 staged importer дополнительно принимает только факты с `availability=historical`; `live`, `delayed` и `close` отклоняются до DB, пока нет проверенного provider adapter и доказательств извлечения/прав.
- Проверки на pinned source 0.15.28: finance suite `28 passed, 1 skipped` (нет изолированной PostgreSQL DSN); py_compile прошёл.
- Ограничения: live provider и PostgreSQL/container runtime остаются незавершёнными. Историю предыдущей версии changelog не переписывал; VM112/рабочие серверы не менялись, отправок нет.

## 1.3.71 — 2026-11-26: E7 media byte-QA container

- Существующие image/video QA обёрнуты в отдельную одноразовую роль на pinned 0.15.28: вход только read-only, сеть `none`, ограничения ресурсов, output receipt создаётся без перезаписи и всегда `publishable=false`.
- Проверки: synthetic runner + image gate `14 passed`; py_compile и `docker compose config --quiet` прошли; hashes внесены в reuse manifest.
- Ограничения: Docker build/runtime и FFmpeg video tests в текущем Windows env не выполнены (`imageio_ffmpeg` отсутствует); licensed collection, генератор и права не подключены. Это не завершение E7. VM112 выключена, рабочие серверы и отправки не затронуты.

## 1.3.70 — 2026-11-26: изолированный E6 staged finance importer

- Добавлены строгая проверка canonical batch SHA-256, ограниченный одноразовый импортёр в существующую append-only finance-схему и Docker Compose роль на точной базе 0.15.28. Пакет монтируется read-only; DSN только через secret-file; нет provider egress, Postiz или отправки.
- Проверки на pinned source 0.15.28: E6 suite `27 passed, 1 skipped` (нет отдельного `EDITORIAL_FINANCE_TEST_DSN`); py_compile и `docker compose config --quiet` прошли. Обновлены reuse manifests.
- Ограничения: профильная полная suite на этом Windows Python не собрала 25 модулей из-за отсутствующих jsonschema/fastapi/feedparser/cryptography; focused E6 suite прошёл. Ruff отсутствует. DB acceptance, Docker build/runtime и VM113 не запускались. Digest пакета не доказывает точность извлечения фактов/права; ЦБ не подключён до отдельного commercial/rights review. VM112 оставлена выключенной; рабочие серверы не менялись, отправок нет.

## 1.3.69 — 2026-11-26: повторный Postiz/BFF Node contract suite

- Закреплённый Node runner завершился `186 passed`, 0 failures; 8 suite files, `docker_calls=0`, `runtime_mutations=0`. Проверены Postiz provider, fixed-path owner BFF, CAS guard, production startup/repair contracts и owner portal tests.
- Ограничения: это mocked contract suite, не браузерная/Compose/PostgreSQL/VM113 приёмка. E2 recovery fixture VM113 всё ещё требует read-only проверки cleanup после прежнего `AgentError`; VM112 выключена, отправок нет.

## 1.3.68 — 2026-11-26: актуализация E1/E2 reuse hashes

- Обновлены ручной и машинный reuse manifests для изменённых E1/E2 компонентов и тестов; добавлены model peer probe и отдельная E1 API/worker fixture запись. Проверены 27 E1/E2 source references, 0 hash mismatches; machine manifest валидируется как JSON и включает SHA-256 изменённого `REUSE_MANIFEST.md`.
- Проверки: pinned 0.15.28, combined profiles+E2 `423 passed, 14 skipped`, полный Ruff E1/E2/profiles чистый; `git diff --check`.
- Ограничения: VM113 recovery fixture всё ещё `AgentError` до pass; очистка не подтверждена. Docker Desktop недоступен, внешних публикаций нет; VM112 выключена.

## 1.3.67 — 2026-11-26: полный локальный regression E2

- E2 suite из deployment пройден на точных исходниках и тестовых фикстурах 0.15.28 с VM113-equivalent `-p conftest`: 57 passed, 3 PostgreSQL skipped без `TEST_DATABASE_URL`. Вместе с профильной suite 366 passed общий локальный результат — 423 passed, 14 skipped.
- Ограничения: без локального Docker daemon это не container runtime acceptance; PostgreSQL recovery DB fixture VM113 ранее failed и требует read-only проверки cleanup/обновлённого error code до повтора. VM112 выключена, внешних отправок нет.

## 1.3.66 — 2026-11-26: ограничение E2 model peer probe

- Probe Qwen/Ministral теперь обращается только к закреплённым Docker DNS hostnames, порту 8083 и трём путям API; использует `httpx` с `trust_env=false`, redirect off и 64 KiB лимитом ответа. Добавлены synthetic tests на redirect, URL и oversized body.
- E1/E2/profile Ruff полный проход: чисто; combined profile + targeted E2 regression — 395 passed, 11 PostgreSQL skipped; py_compile прошёл. Проставлены пояснения для намеренных bind-all listeners только во внутренних Docker-сетях; `execv` остаётся shell-free.
- Ограничения: статические и unit-проверки не заменяют VM113 Docker runtime; предыдущий E2 PostgreSQL recovery остаётся failed и его cleanup не сверялся read-only. VM112 выключена, отправок нет.

## 1.3.65 — 2026-11-26: повторный аудит E0 и Compose конфигураций

- Повторно проверен закреплённый источник 0.15.28: 873/873 baseline-файлов совпали; wheel `max_postiz_agent` имеет версию 0.15.28, все 212 RECORD entries прошли SHA/size.
- Статическая нормализация E1 integration+Postiz overlay и E2 model+supervisor Compose прошла с синтетическими переменными окружения. Профильная suite: 366 passed, 11 PostgreSQL skips.
- Ограничения: Docker daemon Windows недоступен, `compose config` не запускает сервисы; VM113 E2 recovery остаётся failed, независимая read-only проверка cleanup не выполнена. VM112 выключена, отправок и изменений рабочих серверов нет.

## 1.3.64 — 2026-11-26: повторная профильная регрессия на базе 0.15.28

- Повторно выполнен весь набор `multifunctional-platform/profiles` с `PYTHONPATH` точного исходного снимка пакета 0.15.28: 366 passed, 11 skipped, 1 предупреждение Starlette. Пропуски относятся только к PostgreSQL-сценариям без изолированных тестовых DSN.
- VM113 E2 recovery fixture остаётся failed (`AgentError`, 0 passes); его очистка не подтверждена независимой read-only проверкой, повторный запуск не выполнялся. VM112 выключена, рабочие серверы и внешние отправки не затрагивались.

## 1.3.63 — 2026-11-26: безопасная диагностика recovery daemon

- Recovery loop выводит `AgentError.code` только при строгом формате машинного идентификатора; произвольный текст исключения по-прежнему не журналируется. Добавлен regression case.
- Проверки: daemon unit suite на источниках 0.15.28 — 4 passed; Ruff, py_compile и `git diff --check` прошли. Предыдущий E2 PostgreSQL fixture завершился `AgentError` до pass; повторный запуск отложен до read-only проверки очистки тестовых контейнеров/сети и наличия VM113 доступа. Рабочие серверы не затронуты, VM112 остаётся выключенной.

## 1.3.62 — 2026-11-26: VM113 Docker acceptance для S23

- VM113 read-only inventory подтвердил работающий Docker 29.9.0, 12 GiБ RAM, отдельный подключённый том 50 GiБ, 47 GiБ свободно; VM112 остаётся stopped. На точном 0.15.28 wheel/test image в одноразовом контейнере прошли 49 тестов текущих S23/C03/C05 исходников и контрактов (0 failures/skips). Исходники монтировались read-only, container network отключён.
- Проверки после прогона: нет активных Docker containers, VM112 не включалась, runtime receipt сохранён только в ignored `data/platform-e0/evidence/`; `git diff --check` прошёл.
- Ограничения: полный E1 Compose acceptance, PostgreSQL, MAX external readback и inference Qwen/Ministral/Hy-MT не закрыты.

## 1.3.61 — 2026-11-26: повторная E2-проверка runtime и recovery

- E2 локально: regression suite supervisor/proxy/model locks — 43 passed, 3 PostgreSQL сценария skipped без `TEST_DATABASE_URL`, exact 0.15.28 source/tests snapshot. README дополняет проверку CPU attestation: официальные b12711 и b12758 assets имеют digest, но source commit не совпадает с подписанным release-tag commit; кандидат не исполнялся и не допускается как утверждённый runtime.
- Проверки: профильные 366 passed/11 DB skipped; E2 43 passed/3 DB skipped; рецептурный и platform contract check, Ruff, py_compile, reuse-manifest hashes и `git diff --check` прошли в предыдущей итерации.
- Ограничения: Docker Engine отсутствует, VM113 runtime/DB/crash acceptance не повторены; модели не запускались, реальных отправок и изменений работающих серверов нет.

## 1.3.60 — 2026-11-26: повторная проверка binding перед native click

- S23 получает read-only право вызвать `state.inspect_binding`; S04 остаётся единственным binder. `S03PreclickGuard` проверяет active binding/fence, consumed effect и expiry непосредственно перед native click; отсутствие/ошибка доказательства закрывает эффект. Контракт recipes-v1 обновлён до 1.3.1, старый 1.3.0 сохранён в истории.
- Проверки: профильный набор на точном source 0.15.28 — 366 passed, 11 skipped без изолированных PostgreSQL DSN; recipe package и platform-v1 contracts прошли; Ruff, py_compile, reuse-manifest source hashes и `git diff --check` прошли.
- Ограничения: Docker Engine недоступен в текущей среде, VM113 не проверена в этой итерации; реальных отправок и изменений рабочих серверов нет.

## Многофункциональная платформа 1.3.52 — 2026-11-26, Europe/Moscow

- Добавлена повторная expiry-проверка delivery lease и C03 permit непосредственно перед native callback; если lease истекла после consume, внешний callback не вызывается и эффект фиксируется unknown.
- Проверки: profiles suite — 358 passed, 11 PostgreSQL skipped; PYTHONPATH закреплён на точном source 0.15.28; Ruff, py_compile и diff-check прошли.
- Ограничения: S22 relay, native BrowserMax callback, Docker/VM113 acceptance не подключены.


## Многофункциональная платформа 1.3.51 — 2026-11-26, Europe/Moscow

- Реализован S23 contract-bound `/v1/max-browser/send` с S22 auth, snapshot/lease проверкой, one-time effect adapter и pre-click gate.
- Проверки: полный profiles suite — 356 passed, 11 PostgreSQL skipped, с PYTHONPATH точного source 0.15.28; Ruff, py_compile и diff-check прошли.
- Ограничения: нет реального BrowserMax callback, S22 relay или VM113/Docker acceptance; отправок не было.


## Многофункциональная платформа 1.3.50 — 2026-11-26, Europe/Moscow

- Исполнитель S23 проверяет точную effect-запись из state-store до consume и callback; role split S21/S23 закреплён contract tests.
- Проверки: полный profiles suite — 350 passed, 11 PostgreSQL skipped; Ruff, py_compile и diff-check прошли.
- Ограничения: S21→S22→S23 runtime relay и VM113 acceptance остаются открытыми.


## Многофункциональная платформа 1.3.49 — 2026-11-26, Europe/Moscow

- S23 сверяет переданный permit с точной prepared effect записью S03 и fencing/binding до любого consume/callback.
- Проверки: полный profiles suite — 350 passed, 11 PostgreSQL skipped; Ruff и py_compile прошли.
- Ограничения: `max_browser.send` runtime wiring и VM113 acceptance остаются открытыми; внешних действий нет.


## Многофункциональная платформа 1.3.48 — 2026-11-26, Europe/Moscow

- Разведены issuer S21 и executor S23 в helper выдачи one-time permit из effect_plan; добавлены schema-checked синтетические Recept HTTP прогоны обоих principals.
- Проверки: полный profiles suite — 348 passed, 11 PostgreSQL skipped; Ruff и py_compile прошли.
- Ограничения: helper и relay пока не подключены к S21/S22/S23 production-коду; runtime/VM113 acceptance отсутствует.


## Многофункциональная платформа 1.3.47 — 2026-11-26, Europe/Moscow

- EffectExecutor дополнен проверкой точной привязки permit и вызова к effect_plan до обращения к S03.
- Проверки: 8 выделенных синтетических contract tests passed; Ruff прошёл.
- Ограничения: S04 permit relay и VM113/DB acceptance не выполнены; реальные отправки отсутствуют.


## Многофункциональная платформа 1.3.46 — 2026-11-26, Europe/Moscow

- E5/S03: добавлен общий executor-side gate для pin-bound effect permits поверх pinned `ReceptHTTPClient`; сначала durable consume, затем ровно один callback, затем outcome record. Unknown не ведёт к повтору.
- Проверки: полный profiles suite 344 passed, 11 PostgreSQL skips; Ruff/py_compile и contract-bound HTTP test прошли.
- Ограничения: S04 active-claim permit delivery ещё не подключён; runtime и PostgreSQL acceptance не выполнены.

## Многофункциональная платформа 1.3.45 — 2026-11-26, Europe/Moscow

- Machine reuse manifest дополнен точными source hashes для текущего S03 C03 effect ledger и всех обновлённых active contract files. Архивный контракт 1.2.0 сохранён отдельно; историческая запись VM113 12/18 явно отделена от текущего source inventory 18/18.
- Проверки: manifest JSON parsed; оба package checker, 337 профильных tests/11 DB skips и `git diff --check` подтверждены в этой ветке.
- Ограничения: S03 v4 runtime/VM113 и producer/relay/job-api wiring не подтверждены.

## Многофункциональная платформа 1.3.44 — 2026-11-26, Europe/Moscow

- Исправлена точность VM113 runtime записи: сетевой probe `10.20.30.45` относился к VM112 и не доказывал состояние VM113. Proxmox hosts доступны по Wi-Fi TCP, но authenticated read-only QGA command не прошёл shell guard.
- Проверки: адрес сверён с PROJECT_AUDIT/VM112 mapping; VM113 identity/runtime не утверждается.
- Ограничения: VM113 schema v4 acceptance остаётся незакрытой; рабочие серверы не изменялись.

## Многофункциональная платформа 1.3.43 — 2026-11-26, Europe/Moscow

- Исправлена устаревшая формулировка E4 в TECHNICAL_SPEC: NEWS worker уже связывает collector 0.15.28, legacy adapter и атомарный NEWS store; отсутствует изолированная PostgreSQL acceptance, а не исходный wiring.
- Проверки: подтверждено чтением `news_poll_worker.py`/`legacy_collector_adapter.py`; полный профильный suite 337 passed, 11 skipped по отсутствующим DB DSN.
- Ограничения: NEWS PostgreSQL/Compose/VM113 acceptance остаётся открытой.

## Многофункциональная платформа 1.3.42 — 2026-11-26, Europe/Moscow

- E0–E7 regression evidence обновлён полным локальным прогоном `multifunctional-platform/profiles`.
- Проверки: 337 passed, 11 skipped; skips требуют отдельных DSN для finance/news/control/trend PostgreSQL stores. Contract checker 1.3.0 и архивный 1.2.0 ранее прошли на этом source.
- Ограничения: Windows unit suite не заменяет PostgreSQL acceptance, Docker/VM113 runtime, Compose, crash/restore и soak. Реальных отправок нет.

## Многофункциональная платформа 1.3.41 — 2026-11-26, Europe/Moscow

- E5/S03: реализованы `state.record_effect` и `state.reconcile_effect`;
  dispatcher source теперь покрывает все 18/18 C03 operations. Фиксация результата
  проверяет подписи pin receipts, executor, effect/input identity, fencing и
  идемпотентность; stale result хранится как late evidence. Reconcile допускается
  только после прекращения исходного grant; `inconclusive` не меняет состояние.
- Проверки: 29 profile tests; Ruff, py_compile, текущий contract checker (39
  examples/68 operations/282 schemas), архивный 1.2.0 checker и `git diff --check`
  прошли.
- Ограничения: это локальный source/HTTP contract evidence, не PostgreSQL
  acceptance. Docker daemon/VM113 недоступны; producer/relay/job-api wiring и
  deploy остаются открытыми. Внешних отправок нет.

## Многофункциональная платформа 1.3.40 — 2026-11-26, Europe/Moscow

- E5/S03: реализован `state.inspect_job_effects` по точному parent job tuple;
  пагинация фиксирует исходный watermark и защищена HMAC cursor подписью,
  подмена cursor и смена scope отклоняются. Операция подключена в dispatch.
- Проверки: 10 S03 unit tests прошли; Ruff, py_compile и `git diff --check` прошли.
- Ограничения: остальные две C03 effect операции (`record_effect`, `reconcile_effect`)
  и S02/S04 consumer wiring открыты. Docker daemon и VM113 не доступны; PostgreSQL
  runtime acceptance не проводилась.

## Многофункциональная платформа 1.3.39 — 2026-11-26, Europe/Moscow

- E5/S03: контракт `recipes-v1` 1.3.0 добавляет строгий необязательный
  `TaskEnvelope.effect_plan`, включаемый в parent input hash; точный пакет 1.2.0
  сохранён в `multifunctional-platform/contracts/recipes-v1.2.0/`. Сервисы
  закреплены на новом digest и валидируют сохранённый envelope до выдачи permit.
- Проверки: активный package checker (39 примеров, 4 hash vectors, 282 schemas), архивный 1.2.0 checker (39 примеров, 3 vectors, 281 schema), 26 профильных тестов, Ruff, py_compile и `git diff --check` прошли. Docker daemon недоступен, VM113 SSH probe не прошёл; runtime не обновлялась, внешних эффектов нет.
- Ограничения: producer/relay/job-api wiring, PostgreSQL acceptance и VM113 schema
  v4 rollout не завершены. Только исходный контракт; live flow не подтверждён.

## Многофункциональная платформа 1.3.38 — 2026-11-26, Europe/Moscow

- E5/S03: source-side C03 effect ledger v4, `begin/use/inspect_effect`, HMAC
  permit, одноразовый consume с resource fencing, token-redacted audit и exact
  task snapshot hash. Claim/effect ledgers защищены append-only triggers;
  добавлен synthetic HTTP acceptance fixture.
- Проверки: 9 S03 unit tests, Ruff, py_compile, Compose YAML и contract package
  check прошли. PostgreSQL/Docker/VM113 acceptance не выполнялись.
- Ограничения: pinned `recipes-v1` 1.2.0 не допускает effect_plan в строгом
  TaskEnvelope, поэтому штатным задачам permit не выдаётся. Нужен аддитивный
  contract и producer/relay/job-api wiring. VM113 осталась на schema v3/12 из 18;
  VM112 и рабочие серверы не менялись, внешних эффектов не было.

## Многофункциональная платформа 1.3.37 — 2026-11-26, Europe/Moscow

- E0: повторно проверен pinned source snapshot 0.15.28: 873/873 файла совпали
  с baseline; wheel metadata — 0.15.28, целостность 212 entries/RECORD без
  ошибок. Collector synthetic tests: 26 passed. Dirty source worktree не менялся.
- Ограничение: шесть статических UI-файлов source отличаются от установленного
  RECORD по LF-сверке; установленные bytes соответствуют RECORD. Эти UI-файлы
  не использованы. Это не доказывает общий runtime или production acceptance.

## Многофункциональная платформа 1.3.36 — 2026-11-26, Europe/Moscow

- E5/S03: добавлены PostgreSQL-backed bind/inspect/renew/revoke claims,
  monotonic resource fence, сериализация resource и `(job_id, queue_epoch)`,
  expiry/revocation barriers и append-only claim event ledger. Migration v3.
- Проверки: 6 unit tests, Ruff, py_compile, YAML и diff check; VM113 migration v3
  exit 0, PostgreSQL HTTP acceptance прошёл concurrency, replay, renew/revoke,
  stale revoke, expiry и event counts. Образ exact 0.15.28:
  `sha256:4e2b12d8a755ed7f7689ccda4a81d824f85532f70c11f0205aebd4c30c228be8`.
- Ограничения: S03 readiness 12/18; шесть effect operations отсутствуют.
  Service writes всё ещё fail closed без проверки claim в write transaction;
  C04/S04, C14 и backup/restore не завершены. VM112 stopped, рабочие службы
  не менялись, внешних эффектов не было.
- Полный `scripts/check.py` не запускался: исходники этого checkout имеют
  версию 0.15.18, запуск нарушил бы ограничение «только 0.15.28». Использованы
  focused проверки S03 и Docker acceptance на закреплённом 0.15.28; общая suite
  для исходников 0.15.28 остаётся непроверенной.

## Многофункциональная платформа 1.3.35 — 2026-11-26, Europe/Moscow

- E5/S03: на VM113 собран новый exact-0.15.28 образ и выполнен S01 outbox → S02
  ack через PostgreSQL test DB. CAS/replay/audit прошли; ack replay совпал,
  неправильный hash дал 409, неверная роль — 403. Image ID
  `sha256:9ae6f457e3f9e26cfe685a1a4b7a6eca19f22640298e72bbee7abd2a3ff80863`.
- Проверки: 5 S03 unit tests, Ruff, py_compile, YAML и diff check; VM113 liveness
  200, readiness ожидаемо `503 S03_INCOMPLETE`; все test containers остановлены.
- Ограничения: readiness 8/18; claims/effects/C04/S04/backup-restore открыты.
  File-backed secrets должны принадлежать UID 10001 с ограниченными правами.
  VM112 stopped, host-службы не менялись, только synthetic данные.

## Многофункциональная платформа 1.3.34 — 2026-11-26, Europe/Moscow

- E5/S03: включён контрактный `state.ack_outbox`; endpoint доступен только S02
  по закреплённому OpenAPI allowlist. Текущая транзакция проверяет точную пару
  event/idempotency key и job/input hash, повтор возвращает ту же квитанцию.
- Проверки: добавлен HTTP-тест, проверяющий успешный S02 путь и отказ S01;
  локальный набор S03, Ruff, py_compile и `git diff --check`.
- Ограничения: durability receipt проверена только локально через synthetic
  HTTP boundary, ещё не на PostgreSQL/VM113. Остальные C03 операции открыты;
  основа образа только 0.15.28, отправок и изменений рабочих серверов нет.

## Многофункциональная платформа 1.3.33 — 2026-11-26, Europe/Moscow

- E5/S03+S05: исправлена установка паролей DB-ролей через tmpfs SQL bootstrap;
  healthcheck проверяет login и password verifier. Добавлен экспериментальный
  PostgreSQL state-store API/schema/migration, собранный только на exact base
  0.15.28; VM113 HTTP smoke прошёл CAS, idempotency и audit.
- Проверки: 4 unit tests, Ruff, py_compile, YAML/Compose и shell syntax;
  VM113 migration/auth/HTTP concurrency проверены, контейнеры остановлены,
  volumes сохранены.
- Ограничения: S03 readiness намеренно 503 (7/18 operations); C03 claims/fencing,
  C04, S04, backup/restore остаются незавершёнными. VM112 выключена, рабочие
  серверы не менялись, синтетические данные, отправок не было.

## Многофункциональная платформа 1.3.32 — 2026-11-26, Europe/Moscow

- E5/S05: подтверждён запуск PostgreSQL 16.15 на VM113, отдельные ownership
  S03/S04, отказ cross-schema доступа, внутренний network без host port и
  сохранение synthetic записи после restart.
- Проверки: Compose config и ready, SQL ACL probes, network/port inspect,
  restart-persistence; тестовый контейнер остановлен.
- Ограничения: это не crash/restore и не доказательство C03/C04 API, CAS или
  fencing; миграции/backup остаются открыты. VM112 и production не менялись.

## Многофункциональная платформа 1.3.31 — 2026-11-26, Europe/Moscow

- E5/S05: по первой проверке на VM113 обнаружено, что `cap_drop: ALL` мешает
  штатным правам PostgreSQL на новом volume. Контейнер остановлен, его volume и
  логи сохранены; добавлены минимальные нужные capabilities для нового прогона.
- Проверки: Compose config прошёл; первый запуск выявил restart loop.
- Ограничения: повторный startup и права ролей ещё не проверены. Рабочие службы
  не менялись, VM112 выключена, реальных отправок нет.

## Многофункциональная платформа 1.3.30 — 2026-11-26, Europe/Moscow

- E5/S05: добавлены CPU/RAM/PID limits для отдельного PostgreSQL container.
- Проверки: YAML и статические условия конфигурации проходят.
- Ограничения: VM113 startup/ACL и C03/C04 пока не подтверждены; production,
  реальные отправки и VM112 не затронуты.

## Многофункциональная платформа 1.3.29 — 2026-11-26, Europe/Moscow

- E5/S05: добавлен Compose для отдельного PostgreSQL volume и внутренней сети,
  без host-порта, с secret-файлами и раздельными DB-ролями/схемами S03/S04.
- Проверки: конфигурация разобрана PyYAML, `git diff --check` пройден.
- Ограничения: запуск и ACL на VM113, SQL-миграции, C03/C04 API,
  CAS/fencing и backup/restore не подтверждены. Конфигурация не затрагивает
  рабочую БД или серверы; реальных отправок не было, VM112 остаётся выключенной.

## Многофункциональная платформа 1.3.28 — 2026-11-26, Europe/Moscow

- E5/C05: rebuilt the corrected S06 service image from the exact E1 0.15.28
  base. Actual S08 contract client completed synthetic upload/finalize, Ed25519
  pin, readback SHA verification and same-asset/same-pin repeat on VM113.
  Image ID `sha256:7e1268866a9f5f0916a618012a138438997515554eb2485813724f971bbec2de`.
- Checks: repeat offline build retained image ID; internal-only HTTP container
  smoke passed. VM112 stayed stopped, five existing VM113 host services stayed
  active, all test containers stopped after run, no external sends.
- Limits: complete C04/C03/S03/S04 workflow, C14 identity issuance, S3 backend,
  retention/restore and PostgreSQL acceptance are still open.

## Многофункциональная платформа 1.3.27 — 2026-11-26, Europe/Moscow

- E5/C05: добавлен запускаемый S06 Artifact Store на контрактной базе 0.15.28,
  с role/operation allowlist, проверкой contract digest, хешами сервисных
  credentials, Ed25519 pin signing, health endpoints и изолированным Compose.
  Добавлен HTTP smoke через настоящий S08 client.
- Проверка S06 на VM113 обнаружила несовпадение `+00:00`/UTC `Z` в C05 upload
  receipt. Неизвестный результат сверён `inspect-upload`: ровно одна запись
  `staging`, offset 0, без asset; запись и тестовый volume сохранены. Формат
  времени исправлен, контрактные unit tests теперь проверяют begin/inspect.
- Checks: 23 focused C05/S06 tests passed; Ruff и `git diff --check` passed.
  Предварительный образ на exact base 0.15.28 собран, но межконтейнерная C05
  приёмка не завершена после найденного дефекта.
- Limits: после исправления нужны rebuild и повторный S08→S06 upload/finalize/
  pin/read/idempotency smoke. Идентичность пока задаётся локальным allowlist
  хешей, object-store/retention authorization/restore ещё не реализованы;
  S03/S04 отсутствуют. VM112 остановлена, отправок не было.

## Многофункциональная платформа 1.3.26 — 2026-11-26, Europe/Moscow

- E5: повторно сверено read-only состояние VM113 через Proxmox/QGA. VM112
  остановлена, VM113 работает; активных Docker-контейнеров нет, образы
  отдельных S03/S04/S06 сервисов отсутствуют. Дополнены evidence и условия
  следующего настоящего integration acceptance.
- Checks: `qm list/status`, `docker ps -a`, `docker image ls` и `df` на VM113;
  рабочие службы/контейнеры не перезапускались, внешних отправок не было.
- Limits: C03/C04/S06 runtime acceptance не выполнен; сначала нужны service
  entrypoints, собранные только на точной базе 0.15.28.

## Многофункциональная платформа 1.3.25 — 2026-11-26, Europe/Moscow

- E5/S08: на VM113 собран изолированный normalizer image поверх сверенного
  image ID базы 0.15.28; ID результата `sha256:e771a320e23aa72fb15340280556d78a89e3dd9e29efdb95b7278a86def81a5f`.
  Добавлены воспроизводимые build/smoke scripts и отчет о ресурсах/границах.
- Checks: VM113 exact package gate и offline C07/C05 smoke прошли; 1 новая
  ревизия, 4 порции, точная serving ratio map. Повторный build сохранил image ID;
  `sh -n`, Ruff и `git diff --check` прошли.
- Limits: полный C04/C03/S06/PostgreSQL runtime, перевод и полный Compose ещё
  открыты. VM112 проверена `stopped`; host-службы VM113 активны и не менялись;
  внешних отправок не было.

## Многофункциональная платформа 1.3.24 — 2026-11-26, Europe/Moscow

- E5/A09: добавлен сквозной synthetic S08/C03/C04 сценарий с `target_servings`.
  Он проверяет, что C04 claim включает exact запрос, C03 сохраняет целевое число
  порций и ровно одну следующую ревизию, а C04 получает успешное завершение.
- Checks: `test_recipe_normalizer_worker.py` — 5 passed; wider suite и runtime
  не запускались этим дополнением.
- Ограничения: синтетический orchestration не заменяет VM113/Docker/PostgreSQL
  acceptance; внешних отправок и изменений серверов нет.

## Многофункциональная платформа 1.3.23 — 2026-11-26, Europe/Moscow

- E5/A09: опциональный `target_servings` подключён к штатному C07 normalize.
  Масштабирование объединяется с нормализацией единиц в одной ревизии и точной
  conversion map; при отказе возвращается editor-required без частичного рецепта.
- Checks: profiles suite — 321 passed, 11 пропущены без изолированных DB DSNs;
  Ruff, recipes-v1 package check and diff check passed.
- Ограничения: Docker daemon недоступен; VM113/runtime acceptance и DB-backed
  claim/restore остаются незавершёнными. Живых отправок и изменений серверов нет.

## Многофункциональная платформа 1.3.22 — 2026-11-26, Europe/Moscow

- E5/A09: добавлен pure `RecipePortionScale/v1` поверх закреплённой Recipe
  schema: Decimal ratio, точная map numerator/denominator, без изменения units,
  шагов и температур; неполная структурированная порция блокирует весь результат.
- Checks: portion-scale — 12 passed, focused C07/C05/packaging — 35 passed;
  полный profiles suite — 319 passed, 11 PostgreSQL skipped; Ruff, recipes-v1
  package (42 roles/281 schemas/68 HTTP ops), platform contracts and diff check passed.
- Limits: helper включён в pinned normalizer image, но не диспетчеризуется C04
  worker; density/volume-to-mass corpus, Docker/VM113 runtime остаются открыты.

## Многофункциональная платформа 1.3.21 — 2026-11-26, Europe/Moscow

- E4/A08: переведён NEWS store на schema v5 с сохранением requested text use.
  Добавлена только явная hash-guarded миграция v4→v5; старые записи получают
  NULL, так как историческое назначение неизвестно.
- Checks: focused NEWS gate/store — 31 passed, 6 PG skipped; полный profiles
  suite — 307 passed, 11 PG skipped; Ruff, platform contracts, pinned source
  hashes и `git diff --check` прошли. NEWS A08 DB acceptance собран, но skipped.
- Limits: isolated PostgreSQL DSN отсутствует, DB acceptance пропущен.

## Многофункциональная платформа 1.3.20 — 2026-11-26, Europe/Moscow

- E4/A08: NEWS rights gate теперь фиксирует exact `requested_use` и требует
  разрешение именно на link/summary/quote/full_translation/full_repost; consent
  на summary не проходит для полного перевода или репоста.
- Checks: NEWS gate/pipeline — 28 passed; весь profiles suite — 306 passed,
  10 skipped для отсутствующих изолированных PostgreSQL DSN; Ruff passed.
- Limits: правовой статус подтверждается только pinned terms/evidence; live
  источники, PostgreSQL, Docker и VM113 не проверялись.

## Многофункциональная платформа 1.3.19 — 2026-11-26, Europe/Moscow

- E4/A08: NEWS source profile can pin the exact license terms URL and SHA-256;
  the 0.15.28 worker re-fetches terms through SafeHTTP, captures a C05 receipt,
  and fails closed on unavailable/redirected/changed terms without cursor advance.
- Checks: focused worker/profile tests 45 passed; complete profiles suite
  299 passed, 10 skipped for missing isolated PostgreSQL DSNs; Ruff and pinned
  source/reuse manifest checks passed.
- Limits: synthetic response bytes only; no live license, PostgreSQL, Docker,
  or VM113 runtime acceptance. No real sends; servers unchanged.

## Многофункциональная платформа 1.3.18 — 2026-11-26, Europe/Moscow

- E4/A07: added PostgreSQL acceptance scenario for a three-source event cluster,
  independent publisher groups, exact-identity update and durable stale-candidate
  rejection. Fixed the NEWS PostgreSQL fixture to provide its required language.
- Checks: profiles suite — 291 passed, 10 skipped because isolated PostgreSQL
  DSNs are absent; existing pure cluster and freshness tests remain passing;
  Ruff, contracts, source hashes and diff check pass.
- Limits: the new A07 PostgreSQL scenario was collected but skipped without
  `EDITORIAL_NEWS_TEST_DSN`; no DB or VM runtime was performed.

## Многофункциональная платформа 1.3.17 — 2026-11-26, Europe/Moscow

- E3: добавлена owner-only Postiz-страница управления независимыми профилями,
  строгий BFF для exact revision/CAS и poll-only activation, единоличные target
  bindings и API-only Docker overlay на точном source image 0.15.28.
- Checks: Postiz contract suite — 101 passed, strict TypeScript passed;
  profiles suite — 291 passed, 9 skipped без изолированных PostgreSQL DSN;
  Ruff и platform contract checker passed; Compose config parsed with isolated
  non-secret placeholders; source/reuse hashes and `git diff --check` passed.
- Limits: Postiz image не собран, API не запущено в Docker/VM113, PostgreSQL
  acceptance и браузерная проверка не выполнены. Отправок нет.

## Многофункциональная платформа 1.3.16 — 2026-11-26, Europe/Moscow

- E4/A06 acceptance expanded: exact 0.15.28 worker tests now cover 429
  Retry-After, private-address redirect rejection, and malformed second page
  after a successful first page. All captured pages remain receipted and the
  cursor revision stays unchanged on failure.
- Checks: profiles suite — 288 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, contract checker, reuse hashes и diff check прошли.
- Limits: synthetic HTTP and fake DB only; PostgreSQL acceptance and Docker/VM113
  runtime remain open.

## Многофункциональная платформа 1.3.15 — 2026-11-26, Europe/Moscow

- E4/A06: poll worker теперь сохраняет все bounded response pages, полученные
  точным JSON collector 0.15.28, в append-only source observations одним
  атомарным batch вместе с кандидатами, cursor и poll state. Ошибка на любой
  странице сохраняет уже полученные receipt и не двигает cursor; 429 применяет
  штатный Retry-After/backoff без raw body и без изменения cursor.
- Checks: profiles suite — 286 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, contract checker, ingestion SHA и `git diff --check` прошли.
- Limits: синтетические 2-page fixture и fake DB; PostgreSQL acceptance,
  Docker runtime и VM113 всё ещё открыты.

## Многофункциональная платформа 1.3.14 — 2026-11-26, Europe/Moscow

- E4/A06: worker теперь возвращает фактический `poll_lag_seconds` для due,
  not-due, success, failure, 304 и смены активации; runner выводит это значение
  в структурированный операторский журнал.
- Checks: profiles suite — 284 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, platform contract checker, ingestion hashes и `git diff --check` прошли.
- Limits: lag пока виден в логах контейнера, но не агрегируется в Postiz UI/
  метрики; Docker runtime, PostgreSQL acceptance и VM113 остаются открытыми.

## Многофункциональная платформа 1.3.13 — 2026-11-26, Europe/Moscow

- E4 correction: raw parse-failure receipt and failure/backoff event now commit
  without advancing cursor revision; regression test covers the store boundary.
- E4: added cycle runner plus pinned 0.15.28 Dockerfile and isolated Compose
  profile for activated sources, with secret-file DSNs and durable raw volume.
- Checks: profiles suite — 284 passed, 9 skipped without isolated PostgreSQL
  DSNs; Ruff, platform contract checker and reuse-manifest hash checks passed.
- Limits: Docker build, actual PostgreSQL and VM113 runtime are not confirmed;
  isolated external network topology still needs runtime proof.

## Многофункциональная платформа 1.3.12 — 2026-11-26, Europe/Moscow

- E4: добавлен синтетически проверяемый одноразовый NEWS poll worker с
  activation/revision guard, per-source lock, C05 receipt, атомарной записью
  результата через существующий store и ограниченной обработкой 304/failure.
- Checks: profiles suite — 276 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff прошёл. Внешних запросов/отправок нет.
- Limits: worker container/scheduler, PostgreSQL acceptance и VM113 runtime
  остаются открытыми.

## Многофункциональная платформа 1.3.11 — 2026-11-26, Europe/Moscow

- E3: добавлены durable source-poll activation в control schema v2, owner API,
  audit/idempotency/CAS и explicit DDL-pinned migration v1→v2. Профиль locked
  для изменений, пока он poll-active.
- Checks: profiles suite — 270 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, platform contract checker, reuse-manifest JSON/hash и `git diff --check` прошли.
- Limits: нет реальной PostgreSQL acceptance, Docker engine недоступен; NEWS
  worker/UI/VM113 runtime не подключены.

## Многофункциональная платформа 1.3.10 — 2026-11-26, Europe/Moscow

- E3: создан pure poll-only activation planner с exact revision/source hash,
  owner/command binding и правовым gate; без persistence, fetch или публикации.
- Checks: `test_profile_activation.py` — 12 passed; Ruff прошёл; reuse hashes обновлены.
- Limits: API/DB lifecycle и NEWS worker ещё не интегрированы.

## Многофункциональная платформа 1.3.9 — 2026-11-26, Europe/Moscow

- В profile API и recipe worker Dockerfiles добавлен build-time guard: активный
  пакет и wheel metadata должны совпадать с единственной разрешённой версией 0.15.28.
- Checks: `test_recipe_normalizer_container.py` — 4 passed; Ruff и `git diff --check` прошли; JSON reuse manifest валиден, новые SHA записаны.
- Limits: Docker build/runtime на изолированной VM113 не запускались.

## Многофункциональная платформа 1.3.8 — 2026-11-26, Europe/Moscow

- E4: RSS/Atom update dates now come from the same C05-receipted response bytes;
  stale in-memory capture is cleared on 304. Exact 0.15.28 parser remains unchanged.
- Checks: profiles suite — 255 passed, 8 skipped без isolated PostgreSQL DSN;
  Ruff, platform-v1 contract checker и `git diff --check` прошли.
- Limits: synthetic-only source metadata; live collector/database/runtime not verified.

## Многофункциональная платформа 1.3.7 — 2026-11-26, Europe/Moscow

- E4: candidate adapter now retains and validates `updated_at` when a pinned
  0.15.28 Item supplies it; refreshes reuse-manifest hashes and documentation.
- Checks: profiles suite — 253 passed, 8 skipped без isolated PostgreSQL DSN;
  Ruff, platform-v1 contract checker и `git diff --check` прошли.
- Limits: collector fetch-time mapping for updated dates and full worker/DB runtime
  are not connected.

## Многофункциональная платформа 1.3.6 — 2026-11-26, Europe/Moscow

- E4: freshness gate rejects invalid clock values and non-finite publication
  timestamps; event clustering safely handles oversized timestamp integers.
- Checks: NEWS filter/event/pipeline suite — 41 passed; profiles suite — 252 passed,
  8 skipped без isolated PostgreSQL DSN; Ruff и `git diff --check` прошли.
- Limits: no PostgreSQL integration, worker or live source fetch.

## Многофункциональная платформа 1.3.5 — 2026-11-26, Europe/Moscow

- E4: ужесточена классификация повреждённого poll state для необычных JSON
  outcome и переполненных integer timestamps.
- Checks: profiles suite — 241 passed, 8 skipped без isolated PostgreSQL DSN;
  Ruff и `git diff --check` прошли.
- Limits: PostgreSQL acceptance и collector runtime остаются открытыми.

## Многофункциональная платформа 1.3.4 — 2026-11-26, Europe/Moscow

- E2: добавлена свежая проверка b12751 Ubuntu x64 CPU provenance; SHA subject
  подтверждён, но release tag commit отличается от attested source commit.
- Checks: официальный upstream release и attestation 72410348 сверены; runtime
  lock оставлен `approved_for_execution=false`, никаких артефактов не запускали.
- Limits: совместимая утверждённая CPU-сборка и реальные model inference не найдены.

## Многофункциональная платформа 1.3.3 — 2026-11-26, Europe/Moscow

- E4: укреплена fail-closed валидация durable NEWS poll state перед будущим
  planning/polling; malformed timestamps, failures, backoff и codes отклоняются.
- Checks: profiles suite — 239 passed, 8 skipped без isolated PostgreSQL DSN;
  Ruff, platform-v1 contract checker и `git diff --check` прошли.
- Limits: no PostgreSQL acceptance, active collector, Docker/VM113 runtime.

## Многофункциональная платформа 1.3.2 — 2026-11-26, Europe/Moscow

- E4: добавлен read-only adapter для совместного чтения NEWS cursor/poll state и
  durable CAS revisions по настроенному источнику; добавлены synthetic regressions.
- Checks: profiles suite — 234 passed, 8 skipped без изолированных PostgreSQL
  DSN; Ruff, platform-v1 contract checker и `git diff --check` прошли.
- Limits: только локальные synthetic tests; worker, runtime activation,
  PostgreSQL acceptance и Docker/VM113 integration не выполнены.

## Многофункциональная платформа 1.3.1 — 2026-11-26, Europe/Moscow

- E7: added bounded MP4 QA adapted from pinned 0.15.28 `video_tools.py`: actual
  container/stream check, full decode, black/freeze flags and frame fingerprints.
- Checks: focused video QA — 4 passed; profiles suite — 229 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: synthetic video only; no licensed source, generator, rights or visual
  editorial acceptance, Postiz integration or publication.

## Многофункциональная платформа 1.3.0 — 2026-11-26, Europe/Moscow

- E2: повторно проверены Docker recovery/supervisor, boot, llama verifier,
  model locks and network adapters при явном импорте pinned package 0.15.28.
- Checks: focused local E2 pack — 43 passed; документация отмечает Docker/VM113
  full fixture как незапущенный.
- Limits: локальный Docker Engine недоступен; full Docker/PostgreSQL recovery,
  VM113 runtime и реальные Qwen/Ministral/Hy-MT inference не подтверждены.

## Многофункциональная платформа 1.2.9 — 2026-11-26, Europe/Moscow

- E7: image verifier aligned to exact 0.15.28 inspect_image limits and formats
  (JPEG/PNG, 10 MiB, 40M pixels); binds real length/hash/MIME/dimensions.
- Checks: focused media tests — 11 passed; profiles suite — 225 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: synthetic files only; no rights, trend, visual relevance, video QA,
  generator, runtime deployment or publication.

## Многофункциональная платформа 1.2.8 — 2026-11-26, Europe/Moscow

- E7: extended media gate with real Pillow image byte decode/verify and exact
  SHA/MIME/dimension binding; metadata assertions remain separate from actual bytes.
- Checks: focused media tests — 11 passed; full profiles suite — 225 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: no rights/legal review, trend source verification, visual relevance review,
  video QA, generator, Postiz integration or publication.

## Многофункциональная платформа 1.2.7 — 2026-11-26, Europe/Moscow

- E7: added metadata-only media candidate evidence gate bound to trend receipt,
  rights/credit, file metadata and declared QA evidence; outcome remains review-only.
- Checks: media gate — 9 passed; full profiles suite — 223 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: no byte inspection, live rights/trend verification, actual visual/video QA,
  generator, Postiz integration or publication.

## Многофункциональная платформа 1.2.6 — 2026-11-26, Europe/Moscow

- E6: evidence-only finance bulletin renderer added over pinned finance fact
  gates; exact Decimal and provenance are retained, stale/delayed/close facts are
  labeled, conflicts block current-quote claims.
- Profiles suite: 214 passed, 8 skipped; changed-file Ruff lint/format passed.
- Limits: no live source, PostgreSQL acceptance, Postiz mutation or delivery;
  contract package check passed (42 roles, 281 schemas, 68 HTTP operations).

## Многофункциональная платформа 1.2.5 — 2026-11-26, Europe/Moscow

- E7: profile-driven deterministic topic selection, durable per-instance
  cooldown history, immutable selection receipts and operation-ID retry
  reconciliation added over exact score snapshots.
- Schema v3; profiles suite — 208 passed, 8 skipped; focused trend — 28 passed,
  1 skipped. Ruff, targeted formatting and contract package checks passed.
- PostgreSQL runtime test remains skipped; live sources and media jobs/generation
  remain open. No schema migration or server changes were made.

## Многофункциональная платформа 1.2.4 — 2026-11-26, Europe/Moscow

- E7: schema v2 сохраняет точный score receipt и позволяет replay по
  неизменным observation IDs/fingerprints и policy; добавлена проверка
  целостности receipt и exact-window выборка.
- Profiles suite: 200 passed, 8 skipped; focused trend — 20 passed, 1 skipped;
  Ruff lint, changed-file formatting и contract package check passed.
- PostgreSQL acceptance, live provider, media collection/generation/QA не
  выполнены. Реальные БД и серверы не менялись; schema v1 не мигрировали.

## Многофункциональная платформа 1.2.3 — 2026-11-26, Europe/Moscow

- E7: persisted validated trend observations в отдельной immutable,
  versioned PostgreSQL schema; добавлены replay read, per-instance scope и
  duplicate/conflict gates. Scoring использует тот же валидатор.
- Profiles suite — 196 passed, 8 skipped без изолированных DSN; Ruff,
  formatting и contract package check прошли. Live providers и media generation
  не подключены; PostgreSQL acceptance не запускался.

## Многофункциональная платформа 1.2.2 — 2026-11-26, Europe/Moscow

- E4: Item exact 0.15.28 проходит validated batch adapter в существующую
  атомарную NEWS poll transaction; неполный batch не обращается к store.
- Исправлен hash test: 0.15.28 vendor-файлы сверяются с закреплённым snapshot,
  новые локальные файлы — с текущей веткой. Targeted tests — 12 passed;
  profiles suite — 192 passed, 7 skipped без изолированного PostgreSQL DSN.
- Рабочие серверы и VM112 не затронуты; нет активного worker/source fetch,
  PostgreSQL acceptance и Docker/VM runtime проверки.

## Многофункциональная платформа 1.2.1 — 2026-11-26, Europe/Moscow

- Корректно восстановлены девять machine reuse hashes по exact 0.15.28 source
  snapshot вместо корневого 0.15.18. Проверены 45 pinned-source references,
  75 contract hashes и profiles suite: 190 passed, 7 PostgreSQL skipped.

## Многофункциональная платформа 1.2.0 — 2026-11-26, Europe/Moscow

- E4: добавлено безопасное преобразование Item exact 0.15.28 в NEWS candidate;
  неполные данные блокируют cursor advance.
- Exact snapshot/synthetic transport tests — 10 passed. Source activation,
  worker и live DB не подключены; отправок нет.

## Многофункциональная платформа 1.1.9 — 2026-11-26, Europe/Moscow

- Начат E7: deterministic trend scoring с source-normalized signals,
  freshness, independent source/region coverage и confidence; опубликован
  `TREND_MEDIA.md`.
- Synthetic trend tests — 12 passed; profiles suite — 185 passed, 7 PostgreSQL
  skips без isolated DSNs. Live popular-topic sources, images, generation и
  runtime не подключены.

## Многофункциональная платформа 1.1.8 — 2026-11-26, Europe/Moscow

- E6 дополнен versioned append-only PostgreSQL store для финансовых facts и
  конфликтов с instance isolation, exact dedupe и immutable history.
- Finance tests — 14 passed, 1 PostgreSQL skipped; profiles suite — 173 passed,
  7 PostgreSQL skips. Живой поставщик/БД и ingestion не проверялись.

## Многофункциональная платформа 1.1.7 — 2026-11-26, Europe/Moscow

- Начат E6: pure finance gates с provenance/rights hashes, точным Decimal,
  freshness и конфликтами, без live provider или отправок.
- Finance tests — 11 passed; весь profiles suite — 170 passed, 6 PostgreSQL
  skipped. Лицензионные источники, DB store, ingestion и pipeline остаются
  следующими этапами.

## Многофункциональная платформа 1.1.6 — 2026-11-26, Europe/Moscow

- S08 получил loopback-only liveness/readiness endpoints, Docker healthcheck,
  read-only C03/C04 readiness probe и allowlist service discovery URL. Исправлен
  regression в ClaimRequestJournal.clear.
- Runner/container checks — 13 passed; весь profiles suite — 159 passed,
  6 PostgreSQL skipped без isolated DSN. Полный health self-check/config hashes,
  Docker build и VM113 остаются непроверенными; рабочие серверы не менялись.

## Многофункциональная платформа 1.1.4 — 2026-11-26, Europe/Moscow

- Исправлены устаревшие документы E5/S08: статус worker, требования к claims,
  C03/C04 восстановлению, Docker secret/claim volumes и ограничения live acceptance.
- Обновлён машинный reuse manifest hashes новых файлов по S08 worker и container.
  S08 contract check passed; focused tests — 47 passed; full profiles — 152 passed,
  6 PostgreSQL skipped; Docker build не запущен из-за отсутствующего daemon.
- VM113 недоступна по SSH, VM112 не включалась, рабочие серверы не менялись;
  внешних отправок не было.

## Многофункциональная платформа 1.1.5 — 2026-11-26, Europe/Moscow

- Dockerfile.normalizer дополнен локальным модулем C05 `artifact_store.py`;
  добавлены статические проверки полноты packaged image и Compose границ.
- Targeted container/worker/runner — 13 passed; 50 focused C07/S08/Recept tests
  passed; весь profiles suite — 155 passed, 6 PostgreSQL skipped. Контрактный
  package check (42/281/68), reuse-manifest SHA checks, Ruff и Compose config
  прошли. Docker daemon и VM113 недоступны, поэтому образ не собран;
  VM112/рабочие службы не менялись.

## Многофункциональная платформа 1.1.2 — 2026-11-26, Europe/Moscow

- Добавлен S08 worker: проверка активного C04 claim, сверка Recipe, атомарная
  запись C03 с outbox continuation и завершение C04; recovery после окна
  commit-before-complete использует точный C07 output из C05. Перед C04 complete
  добавлена сверка jobs.inspect; finishing/conflicting состояния не повторяются.
- C05 сохраняет результат C07 как `quality_evidence`; `editor_required`
  завершается как rejected без изменения Recipe и без continuation.
- Проверки: C05/worker синтетический набор — 10 passed; весь profiles suite —
  145 passed, 6 пропущено без тестовых PostgreSQL DSN; Ruff check/format целевых файлов.
  Реальная проверка C03/C04, VM113 и Docker пока не выполнена; активные
  серверы не менялись, внешних отправок нет, VM112 не включалась.

## Многофункциональная платформа 1.1.3 — 2026-11-26, Europe/Moscow

- Добавлен runnable S08 claim-loop и Compose/Dockerfile на закреплённой базе
  0.15.28; секреты читаются только из runtime secret files, worker подключается
  к S03/S04/S06 и не имеет публикационного транспорта или собственной БД.
- Добавлен fsync-журнал claim request ID для безопасного повтора того же
  handshake C04 после неизвестного ACK; Compose монтирует его как отдельный том.
- Проверки: Compose config и YAML parse прошли, profiles suite — 152 passed,
  6 пропущено без тестовых PostgreSQL DSN; Ruff check/format прошли. Docker
  daemon отсутствует, VM113 недоступна. Рабочие серверы не менялись, VM112 не включалась.

## 0.15.18 / документация платформы 1.0.11 — 2026-11-25, Europe/Moscow

- E2 на VM113: два теста автоматического восстановления с Docker после
  SIGKILL, восстановление PostgreSQL и три регрессии мониторинга и backup.
- Сверена ABI найденной CPU-сборки. Реальный запуск Qwen, Ministral и Hy-MT
  остаётся открытым. Внешних отправок нет, VM112 выключена. Версия пакета прежняя.

## 0.15.18 / документация платформы 1.0.10 — 2026-11-25, Europe/Moscow

- На VM113 проверена передача Docker-квитанции после SIGKILL в штатный
  карантин 0.15.28. Сохранены попытки, повтор идемпотентен, смена
  поколения отклоняется. Production recovery не переключён.
- SHA-256 Hy-MT совпал с lock-файлом. Реальный inference остальных
  моделей остаётся открытым. Версия пакета не менялась, VM112 выключена.

## 0.15.18 / документация платформы 1.0.9 — 2026-11-25, Europe/Moscow

- E2: проверены Compose-профили Qwen, Ministral и Hy-MT с синтетическими
  артефактами, Docker-остановка и запуск тестовых контейнеров после SIGKILL.
  Сверены четыре SHA-256 оригинальных артефактов MADLAD. Офлайн-пробник
  получил завершённый реальный перевод за 21,99 секунды.
- Рабочие службы не менялись, VM112 выключена. Версия Python-пакета прежняя.

## 0.15.18 / документация платформы 1.0.8 — 2026-11-24, Europe/Moscow

- Начат E2. На VM113 проверены контейнерная упаковка шлюза MADLAD,
  30 тестов шлюза, SIGKILL с сохранением unknown и 24 проверки восстановления.
- Реальный inference и Docker-адаптер supervisor предстоят. Рабочие службы
  не менялись, VM112 выключена. Версия Python-пакета прежняя.

## 0.15.18 / документация платформы 1.0.7 — 2026-11-24, Europe/Moscow

- На VM113 завершён синтетический E1: постоянные петли, научная подготовка,
  команда Postiz через штатный управляющий мост. Проверены три сценария
  цикла и БД, четыре регрессии и Compose-сценарий. Внешних отправок нет.
- Тестовые контейнеры и сеть удалены. VM112 выключена. Версия пакета
  прежняя. Контейнеризация моделей и аварийные проверки относятся к E2.

## 0.15.18 / документация платформы 1.0.6 — 2026-11-24, Europe/Moscow

- E1 на VM113 подтвердил раздельный запуск API и одноразового обработчика,
  чтение из реального тестового Postiz и нативный браузерный сценарий MAX
  на HTML-фикстуре. PostgreSQL сохранила одну попытку без дубля, внешние
  отправки отсутствуют. Production bridge и постоянный цикл не проверялись.
- VM112 оставлена выключенной. Версия пакета не менялась.

## 0.15.18 / документация платформы 1.0.5 — 2026-11-24, Europe/Moscow

- На VM113 проверены отдельная PostgreSQL, редакционный API, запись попытки
  и Chrome sandbox в сценарии Compose. Один синтетический результат,
  без повтора и внешних отправок. Тестовая БД и сеть удалены после прогона.
- E1 продолжается. Раздельные процессы, Postiz и нативный MAX ещё не проверены.
  VM112 оставлена выключенной. Версия пакета не менялась.

## 0.15.18 / документация платформы 1.0.4 — 2026-11-24, Europe/Moscow

- На VM113 выделены 12 GiB RAM и отдельный том 50 GiB. Повторная проверка
  вместимости E0 прошла. VM112 остаётся выключенной.
- В E1 добавлена автономная проверка образа на wheel 0.15.28 поверх готового
  образа шлюза. Compose-сборка и CLI прошли на VM113. Интеграция БД,
  обработчика и браузера предстоит. Версия пакета родительского дерева та же.

## 0.15.18 / документация платформы 1.0.3 — 2026-11-24, Europe/Moscow

- Добавлен отдельный скрипт оценки вместимости VM113. Проверен на госте:
  дефицит RAM и свободного диска зарегистрирован, код выхода 1.
  Обновлён план стенда. Python-пакет и конфигурация серверов не менялись.

## 0.15.18 / документация платформы 1.0.2 — 2026-11-24, Europe/Moscow

- Архив wheel 0.15.28 проверен по хешу выпуска и 205 файлам RECORD.
  VM113 запущена изолированно. Измерены RAM, диск и доступность Docker.
- VM113 не прошла оценку ресурсов полного стека. Нагрузочный запуск и E1
  не выполнялись. Рабочие службы проверены только на чтение.

## 0.15.18 / документация платформы 1.0.1 — 2026-11-24, Europe/Moscow

- В отдельной ветке начат E0 платформы. Сверены файлы пакета 0.15.28,
  зафиксированы снимок и карта переиспользования, импортированы
  рецептурные контракты v1. Скрипт проверки контрактов и проверка хешей прошли.
- Выбран остановленный стенд VM113. Проверка полного стека и исходного
  wheel предстоит. Работающие серверы проверены только на чтение.

## 0.15.18 / документация платформы 1.0.0 — 2026-11-24, Europe/Moscow

- В `multifunctional-platform/` создан самостоятельный документационный подпроект:
  анализ структуры и серверов, ТЗ полной контейнеризации, `agent.md`, промпт
  реализации в `prompts/`, навигатор и отдельная история версий.
- Требование владельца — максимально переиспользовать готовые модули,
  контракты и проверки; общая платформа получает профили новостей, рецептов,
  финансов и трендового медиа, сохраняя научный цикл и MAX/Telegram.
- Read-only проверка подтвердила рабочий Python-пакет VM112 0.15.28 при
  старом `src` 0.14.8, host systemd-компоненты, Docker-инфраструктуру,
  остановленные VM113/130 и заполнение диска VM112 на 97%.
  Секреты и приватные runtime-отчёты в комплект не включены.
- Проверки: UTF-8 и Markdown-ссылки, согласованность документов/приёмки,
  проверка утечек значений доступа, whitespace и `git diff --check`.
  Исполняемый код не менялся; контейнерный перенос, нагрузочные испытания
  и новые внешние публикации не выполнялись. Версия пакета остаётся 0.15.18.

## 0.15.18 и Android 0.1.10 — 2026-11-16, ручная пауза MAX и Telegram

- Перенесено управление ручной паузой на базу 0.15.17 со сменой адресата MAX.
  Обычный цикл оставляет выбранный канал на ручной паузе до явного
  возобновления. Пауза сохраняет записи очереди, согласования и историю.
- Отчёт редакции показывает, когда общий слот ждёт снятия паузы с канала.
  Android 0.1.10 открывает очередь каждого адресата из его карточки.
- Для совместного обновления шлюза и обработчика используется схема БД 0010.
- На изолированной VM 113 восстановлены 40 таблиц редакции и 89 таблиц Postiz.
  Проверены две очереди, четыре команды и сохранение паузы MAX обработчиком.
  История и согласования совпали с копией до команд. Счётчик попыток отправки
  сохранился. Прошли 14 целевых проверок с SQLite и PostgreSQL.

## 0.15.16+mobile.1 и Android 0.1.10 — 2026-11-16, управление MAX и Telegram с телефона

- В приложении раздельно показаны рабочий канал «Telegram · Космонаучпоп»,
  отключённый профиль Telegram и MAX. Из карточки канала открывается его
  очередь. Подписаны ручная пауза и общее расписание.
- Ручная пауза канала сохраняется в состоянии редакции. Штатное наблюдение
  очереди и точное согласование не снимают паузу. Новые общие слоты ждут
  готовности обоих каналов, уже созданные записи сохраняют согласования.
  В контракте шлюза описаны ручная пауза и связь каналов в общем расписании.
- На рабочем шлюзе 0.15.16 и POCO F6 подтверждены подключение и чтение очереди.
  Регрессионный тест на отдельной базе воспроизвёл самопроизвольное снятие
  ручной паузы MAX до исправления. Подписанная версия 0.1.10 установлена
  поверх прежней. На телефоне открылись отдельные очереди MAX и Telegram.
- Прошли 14 тестов Android и 189 целевых проверок на SQLite и отдельной
  PostgreSQL. В изолированном Docker проверены четыре команды
  и раздельное чтение очереди. Сохранены обе записи и согласования, попыток
  отправки не было. К концу проверок на VM 112 работал выпуск 0.15.17 с
  изменением адресата MAX. Для ручной паузы MAX правку нужно перенести в
  текущую серверную версию и совместно обновить шлюз и обработчик.
- В обычном прогоне прошло 8321 тест, в прогоне с PostgreSQL — 8433.
  Пропуски относятся к тестовым профилям PostgreSQL, возможностям Linux/POSIX
  и созданию символьных ссылок на Windows. Полные прогоны завершились до
  уточнения локального номера. После пересборки проверены содержимое wheel,
  его установка, восемь целевых тестов и четыре команды в Docker.

## 0.15.17 — 2026-11-15, смена канала MAX с сохранением резерва

- Переключение на проверенное подключение Postiz доступно на паузе, когда
  нет назначенных слотов, активных claims, отправок и аренд.
- Неназначенный резерв получает новые снимки согласования. Текст, медиа,
  доказательства качества и история доставок сохраняются. Парный маршрут
  Telegram сохраняет адрес и учитывает прежние фактические доставки.
- Шесть целевых тестов прошли на SQLite и отдельной PostgreSQL. Живое
  подключение и переключение выполняются отдельно после полного CI.

## 0.15.16 — 2026-11-15, почасовая публикация одной статьи в MAX и Telegram

- Один черновик почасового резерва получает два точных согласования с общей
  датой. Маршрут Telegram подключается через `options.hourly_mirror_of`.
- Защита от повтора и интервал проверяются для каждого канала. Независимая
  сверка MAX допускает только точную будущую пару без попыток и аренд.
- На SQLite и отдельной PostgreSQL прошли 7 целевых сценариев, включая
  общий слот, потерю ответа Telegram, откат согласований и проверку окна
  сверки. Проверки используют тестовые транспорты без живой доставки.

## 0.15.15 — 2026-11-15, независимая сверка MAX при включённом Telegram

- Сверка MAX может выполняться при включённом канале Telegram Bot API в
  отсутствие незавершённых отправок. Она не меняет состояние канала.
- Проверки выполнения, неизвестного исхода, аренды и запаса до следующего
  слота MAX сохранены. На копии прошли 80 целевых тестов и 14 тестов с
  отдельной PostgreSQL, включая проверку запрета в транзакции только для
  чтения. Живая сверка и развёртывание проверяются отдельно.

## 0.15.14 — 2026-11-15, отправка в Telegram из Postiz

- Описан путь от подключения канала и проверки прав бота до согласования
  точной версии, назначения времени и сверки квитанции.
- Добавлена сквозная проверка штатного API редакции и отправителя. Она проверяет
  запрет отправки до срока, одну отправку в выбранный канал и сохранение
  квитанции. Bot API подменён тестовым транспортом.
- В отдельном checkout прошли 185 тестов Telegram и API редакции, а также
  31 тест отправителя, восстановления и конфигурации с отдельной PostgreSQL.
  Живая доставка для этой версии проверяется отдельно.

## 0.15.14 — 2026-11-15, закрытие доказанно не отправленного просроченного слота

- Просроченный назначенный слот закрывается как missed только после сверки
  неизменного Postiz DRAFT и доказательств статьи при отсутствии согласования,
  dispatch, попыток и leases. Черновик и история остаются доступны для аудита.
- Сохраняется запрет повторной отправки этой статьи, следующий слот выбирается
  по обычному интервалу. Неизвестные и изменённые состояния остаются блокирующими.
- Целевые проверки на SQLite и отдельной PostgreSQL воспроизводят просрочку,
  закрытие слота и штатное назначение другой статьи. Развёртывание проверяется отдельно.

## 0.15.13 — 2026-11-15, возобновление назначения готового черновика

- После паузы и запуска редакции обновляется ревизия ранее назначенного
  слота только при точном совпадении черновика, канала, фото и подтверждений
  качества, при отсутствии согласований, попыток и leases.
- Штатная постановка использует прежний DRAFT и прежнюю дату. Изменённый
  черновик, неизвестное действие и просроченный слот сохраняют блокировку.
- Целевые проверки воспроизводят прежний сбой и проверяют возобновление на
  SQLite и отдельной PostgreSQL. Живое применение проверяется отдельно.

## 0.15.11 — 2026-11-15, изоляция одной неопределённой отправки MAX

- Браузерный адаптер сохраняет привязанную к конкретному процессу квитанцию
  завершения, если неизменный журнал всё ещё в фазе до Send.
- При точном совпадении снимков и свежем Postiz ERROR без квитанции доставки
  закрывается только связанный слот. Исходная попытка unknown, браузерный
  журнал, права и история дедупликации сохраняются. Старая статья лишается
  права повторной отправки. Остальные идут по обычному расписанию.
- При отсутствии точной квитанции или после Send прежняя защита адресата
  остаётся. Исторические попытки не переоцениваются автоматически.
- Целевые проверки проверяют запуск следующей статьи, неизменность исходной
  попытки, отказ при изменении доказательств и перенос квитанции в backup.
  Живая доставка проверяется отдельно.

## 0.15.10 — 2026-11-14, подготовка резерва при неизвестном исходе отправки

- Автоматическая подготовка может пополнять локальный резерв при одной
  неопределённой отправке MAX Browser с точной связью слота, согласования,
  попытки и закрытого claim подготовки.
- Слот и отправка остаются заблокированы до доказательной сверки. Другие
  unknown, активные leases и неполные доказательства по-прежнему блокируют
  подготовку. Проверки прав, качества, дедупликации и объём резерва сохранены.
- Целевой прогон на Windows подтвердил сценарий с `error=null` в SQLite
  и блокировку при активном lease, изменённом снимке, неизвестном черновике,
  незавершённой правке и втором слоте. Канонические проверки, включая реальную
  тестовую PostgreSQL, требуются перед слиянием. Live-отправка и автоматическое
  закрытие unknown в этот выпуск не входят.

## 0.15.9 — 2026-11-14, диагностика неопределённой отправки MAX

- Переход `MAX` в `unknown` теперь сохраняет безопасный структурированный код
  причины, фазу транспорта и HTTP-статус без токенов, текста или cookies.
- Неопределённый внешний исход не превращается в повторную отправку: защитная
  блокировка reconciliation и правило одной физической попытки сохранены.
- Добавлены регрессионные проверки для HTTP-ошибки, отсутствующего message id и
  transport timeout.
- Проверки после правки выполняются отдельно; живая VM и неизвестный dispatch
  этим изменением не изменялись.

## 0.15.8 — 2026-11-14, снимки конфигурации при подключении источника

- Регрессионный тест воспроизвёл отсутствие полного снимка новой конфигурации
  в config_versions после миграции готового резерва. Операция теперь атомарно
  сохраняет снимки прежних и новых настроек; существующие записи не переписывает.
- До этой правки проверены установка на VM 113, пять реальных готовых статей
  и их перенос на изолированной копии с синтетически освобождённой очередью.
  Это не подтверждение подключения ESO или доставки на рабочей VM.
- Для исправления выполняются целевые проверки и повторный полный CI с PostgreSQL.

## 0.15.8 — 2026-11-14, безопасное расширение источников и готовый резерв

- На копии воспроизведено: добавление источника меняет общий config hash и
  блокирует уже проверенный резерв с VARIANT_CONFIG_STALE. Простая замена
  sources.json не является безопасным подключением ESO.
- Добавлена отдельная операция source_activation.migrate_ready: разрешено
  только добавление допущенных источников без изменения прежних настроек,
  политик и адресатов. Обновляются только неназначенные quality_ready записи;
  сохраняются прежние revisions, исходники, машинные доказательства и закрытые
  claims. Новых моделей, approvals, Postiz/MAX запросов операция не вызывает.
- Pending/sending/unknown, lease, активная подготовка/слот/мобильная операция,
  работающий PostgreSQL worker, чужая конфигурация или revision блокируют
  миграцию. Изменения БД атомарны, прежние snapshots сохраняются в аудите.
- Проверки: 12 локальных тестов прошли, 2 PG-теста здесь пропущены; на VM 113
  все 14 целевых тестов с PostgreSQL прошли. Требуется итоговый canonical CI
  текущего commit и проверка миграции на восстановленной рабочей копии.
- Предыдущий полный VM-прогон: 8366 passed, 20 failed, 21 skipped; сбои были
  в браузерных наборах при задержках стенда. После сохранения полного отчёта
  и освобождения памяти все 405 тестов трёх затронутых наборов прошли без
  изменения кода, assertions и таймаутов. CI предыдущего commit был успешен.
  Пропуски VM: 12 owned-monitor PG QA, 6 delegated cgroup, 3 PowerShell;
  соответствующие дополнительные проверки CI учитываются отдельно.
- Рабочая конфигурация пока не изменена. Переключение допускается только
  после завершения назначенной публикации, без активных операций, с проверенной
  резервной копией и последующей нативной проверкой оставшегося резерва.

## 0.15.8 — 2026-11-14, ESO: актуальная рубрика и цикл на сохранённых доказательствах

- Исправлен локальный сценарий приёмки: прежний запуск potw2640a применял
  hourly-practical-v1, тогда как рабочая политика использует v2. Исторический
  отказ сохранён; неизменённый материал повторно не проверялся моделью.
- Новый potw2639a прошёл реальные права/извлечение, штатную загрузку JPEG,
  MADLAD, независимого рецензента и LanguageTool с hourly-practical-v2,
  актуальными contracts ссылок, bounds-v2 и научных терминов.
- На копии воспроизведены сохранённые ответы для полного цикла: quality_ready,
  слот, QUEUE, одна отправка и published. Использованы настоящие локальные
  транзакции и штатная проверка изображения; Postiz/MAX заменены тестовыми
  транспортами. Это не доказательство живой доставки. Проверка прошла.
- Дополнительно: 345 целевых проверок резерва/сервера/мониторинга прошли,
  2 PostgreSQL-проверки пропущены в этом локальном наборе. Отдельная VM 113
  без сетевых интерфейсов подготовлена для общего check.py --postgres.
  До успешного завершения обязательной проверки ESO в production не включён.

## 0.15.8 — 2026-11-14, загрузка изображений и включение ESO в выборку

- Для ESO Picture of the Week точная ссылка CDN преобразуется в адрес
  официального архива www.eso.org до начала GET. На реальном potw2641a
  побайтовое совпадение CDN и архива подтверждено SHA-256. Произвольные
  зеркала, redirects и fallback после ошибки не разрешены.
- ESO использует один ограниченный полный GET: дополнительные range-запросы
  к архиву оказались нестабильны. Режим закреплён в claim и native proof;
  прежние режимы NOIRLab/ESA-Hubble сохранены. Неизвестные попытки не повторялись.
- На копии potw2640a прошёл штатную загрузку, проверку прав и изображения
  2048×1536; сохранённый proof повторно проверен последним кодом без сети.
  Независимый рецензент одобрил перевод, но LanguageTool оставил отказ;
  полный редакционный цикл этим результатом не подтверждён.
- Серверная выборка, проверка exact URL и мониторинг используют явный реестр
  runtime-адаптеров вместо списка двух источников. ESO всё ещё требует отдельной
  включённой политики с подтверждёнными правами; кандидаты science_NNN не допущены.
- Воспроизведены пропуск ESO планировщиком и отсутствие exact URL проверки.
  Пройдены 19 тестов маршрута/целостности proof, 5 тестов выборки/прав,
  491 проверка загрузчика до дополнительной привязки режима. Общая проверка
  последнего набора и PostgreSQL ещё не завершены; рабочий источник не включён.

## 0.15.8 — 2026-11-14, результат целевых проверок ECMWF

- Набор адаптеров и запрета допуска кандидатов: 213 passed, 1 предупреждение
  Starlette о httpx. Дополнительная проверка сохранения конфликтующего
  figcaption включена в итоговые 6 регрессионных тестов ECMWF: все прошли.
- Целевые Ruff check/format и git diff --check пройдены. Ревью сохранило оба
  конфликтующих credit вместо потери одного из них; права не выводятся из credit.
- Общая проверка после этой правки ещё необходима. Реальная проверка ESO
  остановлена на сетевой доступности изображения, ECMWF — на лицензии обложки;
  новые источники в рабочую автоматизацию не подключены.

## 0.15.8 — 2026-11-14, продолжение допуска ECMWF и диагностика ESO

- Воспроизведён пропуск явно указанного Top image credit в адаптере ECMWF.
  Добавлено извлечение точной строки; пустые и повторные credits не снимают
  блокировку. Права и native image proof остаются отдельными проверками.
- Повторный разбор сохранённого HTML подтвердил credit обложки отчёта.
  Каталог больше не помечает его как отсутствующий, но сохраняет блокер
  неподтверждённой лицензии конкретной обложки и запрет автоматического допуска.
- Диагностика ESO: прямой HEAD с Windows и VM завершился таймаутом за 15 секунд;
  HTTP 200 на Windows получен через системный прокси. Это не доказательство
  работоспособности штатного загрузчика. Сеть и claims не менялись.
- Проверки: дефект ECMWF воспроизведён регрессионным тестом до правки;
  целевой набор после исправления запущен. Общий прогон
  20261114T053938Z-1b00b0e1 начат до этой правки и её полностью не покрывает.
  Полный редакционный цикл и новые подключения пока не подтверждены.

## 0.15.8 — 2026-11-14, реальная проверка нового материала ESO

- На копии статья ESO potw2642a прошла MADLAD, независимую рецензию и
  LanguageTool с сохранённым trace; это проверка качества, не полный цикл.
- Штатная проверка изображения остановилась с ARTICLE_IMAGE_SOURCE_UNAVAILABLE
  на VM и Windows-копии. HEAD из Python на VM показал Network is unreachable;
  успешный отдельный HEAD к CDN не доказывает стабильную загрузку.
- Claims и прежние отказы сохранены, неизвестные модельные исходы не повторены.
  Очередь и рабочие политики не изменялись. Общая проверка после исправлений
  ESA/Webb продолжается в data/check-runs/20261114T053938Z-1b00b0e1.

## 0.15.8 — 2026-11-14, метаданные ESA/Webb

- Исправлен отдельный адаптер ESA/Webb Picture of the Month: дата берётся
  только из точной строки Release date; пустые и повторные строки блокируются.
- Изображение выбирается по официальной ссылке Publication JPEG с точным ID
  текущей карточки. Чужой host, другая статья и query не принимаются.
- Два дефекта воспроизведены до исправления; 9 регрессионных тестов и целевой
  Ruff пройдены. Проверка сохранённого HTML подтвердила дату 22 October 2026.
- Права, native image proof и полный редакционный цикл остаются обязательными.
  Новые источники не активированы; общий прогон после правок ещё не завершён.

## 0.15.8 — 2026-11-14, продолжение адресного допуска источников

- Дополнены проверки прав NRAO, NSO и Subaru. Разрешение NRAO на медиа
  не принято за разрешение перевода новостей. У конкретных материалов NSO
  и Subaru обнаружены credits научной статьи и стороннего университета;
  права на эти изображения требуют отдельного доказательства.
- Новая статья ESO potw2644a на изолированной копии прошла права и извлечение.
  Штатная загрузка изображения на VM завершилась ARTICLE_IMAGE_SOURCE_UNAVAILABLE.
  Прежние неизвестные попытки не повторялись; новые источники не активированы.
- Подготовлен отдельный runtime OpenCode для копии. Реальный перевод новой
  статьи завершён; hard gate отклонил замену `2.5` на `2,5` с кодом
  TRANSLATION_NUMBER_CHANGED. Независимый рецензент и этап исправления этой
  статьи не проверены; устранение прежнего HTTP 500 не доказано.
- Каталог, ESO и запрет допуска неподтверждённых кандидатов: 72 passed,
  1 warning; git diff --check пройден. Полный локальный отчёт ниже предшествует
  этим уточнениям каталога. Полный цикл и новые подключения не подтверждены.

## 0.15.8 — 2026-11-14, завершён полный локальный прогон

- `python scripts/check.py --test-timeout 14400` завершился успешно:
  8231 passed, 130 skipped, 1 warning; все обязательные этапы этого запуска
  passed. Отчёт: `data/check-runs/20261113T195159Z-92615dc3/report.json`.
- Пропуски относятся к PostgreSQL без TEST_DATABASE_URL, отдельной monitor QA,
  Linux/POSIX API и недоступным Windows symlink privileges; полный перечень
  сохранён в отчёте. Linux и PostgreSQL этим запуском не проверены.
- Проверка кода не подтверждает права или полный живой редакционный цикл
  новых источников. Блокеры ESO сохранены, новые runtime-политики не включены.

## 0.15.8 — 2026-11-13, проверка прав и реальных моделей на копии

- В каталоге сохранены 13 адресных проверок условий издателей. Для LLNL
  некоммерческая адаптация допускается только с ShareAlike; у UKRI изображения
  исключены из общей лицензии. Уточнены ограничения ICRAR и MBARI, условное
  разрешение STScI и отсутствие разрешения на перепубликацию в disclaimer EPFL.
- ESO: на отдельной копии кода реальный MADLAD завершил перевод и hard gates;
  независимая проверка OpenCode вернула HTTP 500 с пустым ответом. Исход
  сохранён как unresolved без повторного запроса. Штатная загрузка изображения
  отдельно остановилась с ARTICLE_IMAGE_SOURCE_UNAVAILABLE; claim сохранён.
- Эти результаты не подтверждают полный редакционный цикл. Новые источники
  не подключены к production; рабочие политики, очередь и история не изменены.
  Общий прогон продолжается независимо, новый дублирующий прогон не запускался.

## 0.15.8 — 2026-11-13, итог индивидуальных проверок адаптеров

- После исправления переноса Copernicus и выбора статьи USGS прошли
  144 целевых теста. Отдельно прошли 65 проверок запрета входа неподтверждённых
  источников в настоящий редакционный цикл на изолированных тестовых БД.
- Полный прогон текущего кандидата запущен в
  `data/check-runs/20261113T195159Z-92615dc3`; завершение ещё не подтверждено.
  Отчёт свежих запросов сохранён в
  `data/source-audit-20261113/admission-68/fresh-adapters-20261113T194402Z`.
- Это не допуск всех 65 источников: проверка полного цикла с реальными
  моделями, native evidence изображения и индивидуальными правами остаётся
  незавершённой. Тесты границы допуска не подменяют такую проверку.

## 0.15.8 — 2026-11-13, 65 отдельных адаптеров-кандидатов

- Для оставшихся 65 записей каталога добавлены отдельные модули с точными
  доменами, разделами URL, селекторами текста, заголовка, даты, credit и
  известных хостов изображений. Обнаружение ограничено разделом источника;
  универсального разрешения публикации по успешному извлечению нет.
- HEASARC разбирается по отдельному датированному обновлению; для USGS
  проверена настоящая статья вместо архива. Copernicus поддерживает проверенный
  перенос Observer в EU Space с сохранёнными блокерами миграции прав и дедупа.
- Повторный разбор сохранённых HTML: текст извлечён всеми 65 адаптерами.
  Новые GET: 63 успешных извлечения, ESO News HTTP 502 без повтора, Copernicus
  перенаправлен; после исправления адаптера новый HTML разобран без нового GET.
- Прошли 143 целевых теста до добавления регрессии переноса Copernicus и
  65 проверок реального `HourlyArticleCycle` на изолированных тестовых БД:
  неподтверждённые политики остановлены до подготовки, approvals и dispatches
  не созданы. Это проверка границы допуска, не полный редакционный цикл.
- Все новые адаптеры остаются кандидатами. Полный MADLAD/Ministral/LT/резерв/
  Postiz/MAX цикл для них пока не завершён; права конкретных текстов и
  изображений, точные даты и границы повествования требуют дальнейшего допуска.
  Рабочая VM и runtime-политики не изменены.
- Полный прогон предыдущего состояния `20261113T141001Z-bae9ae65` остановлен
  после изменения состава кода; он не считается успешной проверкой 0.15.8.

## 0.15.7 — 2026-11-13, отдельные адаптеры источников (в разработке)

- Правила NOIRLab, ESA/Hubble и кандидата ESO вынесены в отдельные модули;
  общими остаются проверка доказательств и редакционный цикл. Неизвестные
  источники не получают универсальный адаптер. Остальные записи из 68
  ещё требуют индивидуальной реализации и допуска.
- Для ESO воспроизведены и исправлены блокеры каталога: видео среди картинок
  сохраняются как отклонённые карточки без загрузки, пагинация использует
  собственный путь `list/`. Проверены сохранённые HTML каталога, условий,
  статьи и объявленного изображения; это не проверка перевода или доставки.
- После выделения модулей прошли 878 целевых тестов, затем 3 теста ESO
  после исправления пагинации. Полная проверка текущего набора ещё впереди.
  Рабочие политики и VM не изменены, новые источники не включены.

## 0.15.7 — 2026-11-13, проверка разделения адаптеров

- После добавления регрессий изоляции правил и маршрутов пагинации прошли
  360 целевых тестов без пропусков; одно предупреждение Starlette/httpx.
- Запущен обязательный полный прогон `data/check-runs/20261113T141001Z-bae9ae65`:
  окружение, зависимости, wheel с изоляцией extractor, lint, format, JS и
  браузер прошли; полный pytest выполняется. Успех всего прогона пока не заявлен.

## 0.15.7 — 2026-11-13, уточнение прав и исправление профилей кандидатов

- Зафиксирован некоммерческий характер проекта по прямому уточнению владельца.
  NC не является самостоятельным основанием отказа; ND, ShareAlike, атрибуция,
  охват лицензии и сторонние исключения продолжают проверяться отдельно.
- Исправлены профили заголовка/текста IAU, Subaru, Las Cumbres и DIAS;
  четыре свежих GET и реальный `collect_web` подтвердили конкретные заголовки.
  Для MPE и LLNL вместо архивов проверены отдельные статьи; прежние адреса
  сохранены. Автоматическое обнаружение этих статей ещё требует адаптеров.
- 59 целевых тестов (включая четыре регрессии выбора заголовка) прошли;
  один deprecation warning Starlette/httpx, без пропусков. Предыдущий полный
  прогон остановлен до завершения после расширения задачи; зелёным не считается.
- Полный редакционный цикл и включение новых источников пока не подтверждены.
  Исторические runtime-политики, права и отправки не изменены. LCO-права на
  данные/изображения наблюдений не перенесены автоматически на тексты новостей.

## 0.15.7 — 2026-11-13, постоянный каталог 68 редакционных источников

- Добавлены `config/editorial_source_catalog.json` и описание его границ
  `docs/EDITORIAL_SOURCE_CATALOG.md`: постоянные ID, разделы, примеры,
  селекторы, ссылки на права и индивидуальные блокеры допуска.
- Повторные свежие GET и извлечение через `collect_web` дали текст у всех 68.
  Проверены 29 различных известных страниц условий; все ответили HTTP 200.
  Это не юридический допуск: у 31 записи ссылка на условия не установлена.
- При оценке пригодности обнаружены 3 архива/коллекции вместо статьи,
  5 некорректных заголовков, 34 записи без извлечённой даты, 16 без
  подтверждённого изображения и 62 без извлечённого credit. Группы пересекаются.
  У 6 не доказано автоматическое обнаружение статьи. Полный перевод и
  редакционный quality pipeline для этих 68 в данном прогоне не выполнялись.
- Полная команда `scripts/check.py --test-timeout 14400` запущена;
  отчёт `data/check-runs/20261113T134433Z-55212cbe`: предварительные этапы
  успешны, полный pytest ещё выполняется на момент этой записи.
  Сетевой отчёт: `data/source-audit-20261113/permanent-68/REPORT.html`.
- Runtime-политики и рабочая VM не изменены. Каталог сохраняет все источники,
  но не включает автоматическую публикацию и не подменяет проверки прав.

## 0.15.7 — 2026-11-13, исследование получения данных из 100 источников

- В отдельной копии main `52c2926beca68051008cd8ac400432a9bde13829`
  проверены 100 адресов научных источников: у 68 получен текст через настоящий
  `collect_web` с исследовательскими профилями; у 18 заблокирован доступ или
  непригоден ответ probe, у 3 обнаружена проверка браузера, у 11 не извлечена статья.
- Сохранены исходный и два уточняющих прохода, публичные HTML-снимки, хеши,
  результаты по каждому адресу и отчёт в игнорируемом
  `data/source-audit-20261113/retrieval-v2/REPORT.html` этой копии.
- Проверки: 59 тестов сборщика и 6 тестов стенда успешны, без пропусков;
  зависимости соответствуют locks, `pip check` успешен. Продуктовый код не
  менялся; полный `scripts/check.py` и PostgreSQL-прогон здесь не выполнялись.
- Извлечение текста не доказывает полноту статьи, права, свежесть, качество
  перевода или готовность к автопубликации. Часть URL выбрана вручную;
  исследовательские профили не включены в production. Рабочая VM не менялась.

## 0.15.7 — 2026-11-13, единый порог окна независимой сверки

- Инструкция запуска и промпт мониторинга требуют более 300 секунд до
  ближайшей отправки, согласно защитному условию сверки. Порог диагностики
  задержки после due +120 секунд сохранён.
- Проверены оба указания порога и `git diff --check`. Код после успешных
  обычного и PostgreSQL-прогонов не менялся; повторный полный прогон не
  выполнялся для этой правки текста. Сквозная Linux-проверка и живой MAX
  readback остаются неподтверждёнными.

## 0.15.7 — 2026-11-13, полная локальная проверка

- `scripts/check.py --test-timeout 14400`: все этапы прошли, 8018 тестов
  успешны, 130 пропущены; отчёт `20261112T211457Z-b1643abe`.
- С `--postgres --test-timeout 14400`: все этапы прошли, 8116 тестов успешны,
  42 пропущены; отчёт `20261112T211457Z-cdad72a3`. Тестовая БД отдельная.
- Пропуски: 30 относятся к Windows/POSIX и праву создавать symlink; 12 —
  к отдельно настраиваемому owned-monitor PostgreSQL; в обычном прогоне ещё
  88 тестов PostgreSQL намеренно не запускались. Это не проверка Linux.
- Рабочий сервер не менялся, живой readback MAX и развёртывание не выполнялись;
  новые контракты рубрики и формата требуют отдельной проверки совместимости.

## 0.15.7 — 2026-11-13, лимит локальной проверки

- Обычный и PostgreSQL-прогоны достигли лимита полного pytest 7200 секунд
  примерно на 75%; сборка wheel, линтер и браузерный preflight прошли.
- Для медленных сред добавлен `--test-timeout`: по умолчанию остаётся 7200,
  разрешено 7200–21600 секунд. Ограничение касается только полной pytest;
  дополнительные этапы и обработка неуспеха сохраняются. Проверки команды:
  94 теста прошли, Ruff пройден.

## 0.15.7 — 2026-11-12, независимая сверка установленного выпуска MAX

- Сверка проверяет SHA wheel из доверенного deployment claim и полное
  соответствие установленного пакета до импорта приложения. Оба её скрипта
  включены в wheel; отдельный source manifest текущего runtime не требуется.
- Для bounds-v2 прежняя инструкция может подтверждаться сохранённым trace
  с проверкой исходного hash, record ID и доказательств. Старые контракты
  по-прежнему требуют совпадающий промпт. Исторические данные не переписаны.
- Проверка сохранности 113 исторических записей использует хеши полных записей
  внутри выпуска, полученные из снимка с проверенным SHA. Приватный исходный
  снимок для каждого readback больше не требуется; новые записи разрешены.
- Wheel gate проверяет поставку скриптов, совместимость API, отказ при неверном
  SHA или изменении файлов. Целевые тесты проверяют будущую версию, подмену
  файлов и привязку trace; 82 целевые проверки прошли. Отдельная инструкция
  описывает границу доверия.
- Чтение канала не требует готового редактора отправки. Доказательство текущего
  кода отделено от lifecycle фактического отправителя; без отдельного
  подтверждения атрибуция отправителя обозначается как неизвестная.
- Браузерный тест readback использует отдельный бюджет перезагрузки; на
  локальной странице проверены задержка 400 мс и отсутствие повторного Send.
- Исправлены тестовые контексты: сборка NASA wheel включает оба новых файла,
  SQLite-фикстура мониторинга не наследует URL тестовой PostgreSQL. Оба файла
  тестов прошли с отдельной тестовой базой: 11 проверок.
- Проверка подготовлена в отдельной копии. Живое развёртывание и сверка MAX
  не выполнялись; новые форматы или рубрики могут потребовать адаптации.

## Android 0.1.9 — 2026-11-12, русский интерфейс панели

- Состояния проекта, слотов и команд, ошибки, роли и имена адресатов
  отображаются по-русски. Новые коды шлюза получают понятную русскую подпись.
- В обзоре «Ожидание времени публикации» сопровождается временем ближайшего
  слота. Состояние подготовки резерва показано отдельно.
- Собран и подписан APK для рабочего шлюза. Прошли 13 Android-тестов,
  включая регрессии русских подписей и новых кодов сервера.
- На POCO F6 проверены сохранённый ПИН-код, рабочая сессия через WireGuard,
  обзор, очередь, карточка записи, календарь и история. Команды проверены
  на уровне доступности кнопок. Сборка 0.1.9 заменила 0.1.8, отладочная копия
  и старый установщик удалены с телефона.

## 0.15.6 — 2026-11-12, устойчивость браузерных тестов Пикабу

- Сценарии проверки DOM, квитанций и запрета второго клика используют
  управляемые часы локальной заглушки. Отдельный браузерный тест истечения
  секундного защитного окна использует реальные часы.
- Два PostgreSQL-прогона CI завершились ошибками в браузерных сценариях
  Пикабу. Во втором отчёте подтверждено истечение окна до клика.
- Прошли 105 целевых тестов, включая реальное истечение окна, проверку
  контекста операции и обнаружение изменений при сверке. Полный прогон
  обновлённого PR ещё впереди.

## 0.15.6 — 2026-11-12, совместимость закрытия просроченного слота MAX

- При подтверждённом HTTP 504 проверка принимает синхронизированную текущую
  ревизию DRAFT. Hash подготовленной записи сохраняет связь с резервом,
  а hash после создания DRAFT и hash текста сверяются с импортированной
  ревизией.
- Проверка распознаёт архивный журнал 23:31 по исходной попытке, закрытому
  слоту и аудиту владельца о запрете повтора. Исход `UNKNOWN` сохраняется
  в истории.
- Прошли 32 целевых теста, включая PostgreSQL и мобильную квитанцию.
  Read-only сверка на VM 112 сопоставила HTTP 504, lease и два свежих чтения
  исходного DRAFT. Полные прогоны, закрытие на копии и рабочее применение
  ещё впереди.

## 0.15.5 — 2026-11-12, совместимость цикла редакции без журнала

- Фоновая сверка подключается при включённом журнале или наличии уже
  записанной операции. Прежний рабочий цикл сохраняет исходный код ошибки,
  а журнал ошибок фиксирует этап сверки без приватных данных.
- Воспроизведено падение Windows CI в рабочем цикле редакции. Прошли 27
  целевых тестов, включая включённый журнал, сохранённую операцию после
  отключения новой постановки и тесты PostgreSQL. Полная проверка и
  установка ещё впереди.

## 0.15.5 — 2026-11-11, Docker-проверка на копии VM 112

- На VM 113 без сетевого адаптера собраны Postiz с журналом и шлюз 0.15.5.
  Нативный Postiz запустился со своим рабочим сценарием запуска. Шлюз отклонил
  запрос без авторизации и вернул тестовую очередь после авторизации.
- В обоих сценариях HTTP 504 слот закрыт по дедлайну и связанному lease
  положен конец. Postiz подтвердил сохранение исходного DRAFT или возврат
  в DRAFT после изменения расписания. Потеря ответа на восстановление
  обработана по тому же ID. В каждом сценарии проверен один запрос
  расписания и ноль попыток доставки.
- Свежие архивы рабочих БД восстановлены отдельно. После добавления журнала
  совпали контрольные суммы всех 39 таблиц редакции и 88 существующих таблиц
  Postiz. Полные прогоны и CI ещё идут. Рабочая установка ожидает их результата.

## 0.15.5 — 2026-11-11, совместимая Docker-сборка Postiz

- Рецепт журнала использует точный ID рабочего образа Postiz 0.14.1 и
  наследует его запуск и настройки адреса. Сборка создаёт локальный тег
  для этого ID и выполняется с отключённой сетью в шагах Dockerfile.
- На VM 113, изолированной копии VM 112, сверены образы и контрольные суммы
  контроллера. Образ собран, Postiz API ответил HTTP 200. Прошли 183
  контрактных Node-теста, включая отказ при чужом локальном теге.
  Проверка сценариев сверки и установка на рабочей VM ещё не завершены.

## 0.15.5 — 2026-11-11, автоматическое закрытие слота MAX по дедлайну

- Добавлены журнал точных изменений расписания Postiz, отдельный срок
  выдачи lease и фоновая сверка до согласования. По дате слота транзакция
  освобождает связанный lease и навсегда закрывает старый вариант для
  отправки. Текст, изображение, исходная дата и история DRAFT сохраняются.
- Восстановление DRAFT после недоступности Postiz продолжается после
  перезапуска. Согласования, начатые доставки, чужие leases и изменившиеся
  посты проверяются отдельно. Новый режим включается на согласованной
  паре редакции и Postiz, операции старого формата остаются в ручном протоколе.
- Прошёл 271 тематический Python-тест с изолированным PostgreSQL и 183
  контрактных Node-теста. На изолированном стенде проверены HTTP-маршруты
  закреплённого контроллера Nest с Prisma, фиктивным мостом и реальной
  PostgreSQL, потеря ответа, истечение CAS в очереди на блокировку строки и
  защита DRAFT от позднего изменения.
- Полные прогоны `check.py` с PostgreSQL и без него запущены. Для приёмки на
  копии VM 112 ещё нужны закреплённый Docker-образ и проверка переноса.
  Экспорт базового образа с рабочей VM остановлен из-за свободного места.
  Рабочая БД и фактическая отправка в MAX в эти проверки не входят.

## 0.15.4 и Android 0.1.8 — 2026-11-11, закрытие просроченного слота MAX

- В карточке MAX добавлена команда «Закрытие просроченного слота». При
  `POSTIZ_UNKNOWN` до согласования план проверяет журнал HTTP 504, точную
  связь черновика и просроченного слота, время выдачи lease и два свежих
  чтения Postiz. После подтверждения владельца сервер сохраняет DRAFT и
  историю, закрывает слот и снимает связанный lease в одной транзакции.
- Проверены успешное закрытие, отказ при несовпадающем ответе или времени
  выдачи lease, квитанция и повтор чтения её статуса через мобильный API
  на изолированной PostgreSQL. Прошли 202 тематических теста и 10 целевых
  тестов финальной правки. Собрана и подписана Android-сборка, прошли 10
  Android unit-тестов. Общие прогоны запущены. Проверка на рабочем сервере
  не проводилась.
- Описаны варианты автоматической сверки после HTTP 504, включая запись
  итогов операции в Postiz, сквозной дедлайн CAS и фоновую сверку.

## Android 0.1.7 — 2026-11-11, сохранение имени и пароля

- При отмеченной галочке первый вход требует заполнить имя и пароль в
  приложении. «Войти» сохраняет их вместе с выбором пользователя в
  зашифрованном хранилище и показывает подтверждение сохранения.
- Для сохранённого имени пустое поле нового пароля сохраняет прежний пароль.
  При новом входе через Keycloak приложение подставляет имя и копирует пароль
  для вставки. Действующая сессия по-прежнему открывается после PIN.
- Прошли 10 Android unit-тестов и release-сборка. APK подписан прежним ключом
  и установлен поверх `0.1.6` на POCO F6. На телефоне проверены запись пароля
  по кнопке «Войти» и восстановление галочки и отметки сохранения после
  полного перезапуска. Новый вход через Keycloak не подтверждён из-за
  тайм-аута соединения телефона со шлюзом.

## 0.15.3 и Android 0.1.6 — 2026-11-11, приёмка команд на POCO F6

- С телефона выполнены блокировка и снятие блокировки запланированной
  записи MAX. Обе команды подтверждены квитанциями и аудитом в рабочей БД.
- После снятия блокировки сохранились тот же слот, та же отправка и дата.
  Свежее чтение Postiz вернуло `QUEUE`, число попыток осталось нулевым.
- Фильтр «Требуют сверки» на телефоне показал пустой список. Рабочая БД
  подтвердила отсутствие активных неизвестных исходов и связанных lease.
  Команду сверки на рабочей записи не запускали. Исторические слоты с
  ошибками оставлены без изменений.

## 0.15.3 и Android 0.1.6 — 2026-11-11, проверка шлюза MAX

- Уточнена рабочая конфигурация Docker-шлюза: в его приватное окружение
  передаётся предусмотренная конфигурацией маршрута учётная переменная MAX.
  Обработчик редакции и маршруты других площадок не перезапускались.
- На POCO F6 после перезапуска приложения PIN открыл рабочую очередь
  `vm112-live` без повторного ввода пароля. После кратковременной ошибки
  авторизации обновление восстановило доступ.
- Шлюз прошёл проверку готовности и проверил план блокировки точной
  запланированной записи чтением Postiz. Старые черновики с устаревшей
  привязкой маршрута сохранили ограничения. Прошли 10 локальных тестов
  блокировки и обработки недостаточных доказательств при сверке.
- На рабочей БД не обнаружены активные MAX-отправки с неизвестным исходом
  или связанные с ними lease. Исторические закрытые слоты не изменялись.

## 0.15.3 — 2026-11-11, установка на рабочую VM 112

- PR №30 объединён с `main` после успешных CI и CodeQL. На VM 112 установлен
  пакет из дерева объединённого коммита `6a8ecbea`. Обработчик и Docker-шлюз
  прошли проверку готовности.
- Свежие резервные копии БД редакции и Postiz проверены по SHA-256 и
  восстановлены в отдельные базы. После миграции редакционной БД до `0010`
  совпали контрольные суммы 36 таблиц. Рабочая редакционная БД переключена
  на мигрированную копию, Postiz продолжил работу со своей БД.
- Первая попытка остановилась из-за отсутствия ревизий `0001`–`0008` в
  пакете развёртывания. Проверен откат на `0.14.8`, затем в пакет добавлены
  точные ревизии из `main`. Перенос завершён с тем же слотом, согласованием,
  временем и публикацией Postiz в состоянии `QUEUE`, с нулём попыток.
  Рабочий цикл возвращён в штатный режим.
- На рабочем HTTPS проверены вход владельца, обзор, очередь и права на
  блокировку, снятие блокировки и сверку. POCO F6 был недоступен через ADB.
  Проверка этих команд на телефоне и выполнение команд на рабочих записях
  остаются неподтверждёнными.

## 0.15.3 — 2026-11-11, полная проверка кандидата

- Обычный `scripts/check.py` завершился успешно. Прошёл 7 931 тест,
  121 пропуск связан с отдельными PostgreSQL-стендами, платформенными
  ограничениями и правами на создание ссылок. В режиме `--postgres` прошли
  8 020 тестов с 42 пропусками. Подробные причины сохранены в отчётах прогонов.
- В собранном пакете сверены модули клиента и журнала Postiz с `0.14.8`.
  Репетиция переноса и проверка мобильного шлюза относятся к копии VM 112.

## 0.15.3 — 2026-11-10, согласование с изменениями Postiz 0.14.8

- Добавлены изменения коммита `488e9fb` для CAS Postiz. Тайм-аут чтения
  защищённого запроса учитывает ожидание моста, а ограниченный журнал фиксирует
  фазу ошибки и результат CAS. Автоматический повтор не добавлен.
- Генерируемый OpenAPI снова описывает точные `plan_id`, `plan_hash` и ответ
  `410` для чтения квитанции мобильной команды.
- На VM 113 без сетевого адаптера повторно восстановлены редакционная БД и
  Postiz. Перенос `0008` → `0010` и запуск автономного `0.15.3` на паузе
  сохранили все 36 прежних таблиц на этапе миграции, а слот MAX и его lease
  сохранили контрольную сумму после запуска. Мобильный API показал
  `blocked_unknown` и отклонил небезопасный план для этой записи.
- Прошли 110 целевых тестов, включая PostgreSQL для мобильных операций.
  Изолированный Docker-шлюз запустился с ролью чтения на восстановленной БД
  и вернул `401` без сессии. Генерируемый контракт совпал с Android OpenAPI.
  Полная проверка кандидата выполняется. Переключение VM 112 и команды с
  телефона ждут её итогов и свежей сверки с параллельным релизом `0.14.8`.

## 0.15.2 — 2026-11-10, совместимый обработчик для мобильного шлюза

- В кандидат для схемы `0010` перенесены диагностика браузера MAX и
  совместимые изменения мониторинга из базового релиза `0.14.7`.
- На VM 113 без сетевого адаптера восстановлены свежие копии редакции и
  Postiz. Миграция сохранила все 36 прежних таблиц. После штатной паузы и
  нескольких проходов автономного обработчика слот MAX и lease совпали
  по контрольной сумме. Мобильный API копии показал `blocked_unknown` без
  dispatch и отклонил постановку ручной блокировки для этой записи.
- Прошли 125 целевых тестов, четыре пропуска относятся к правам на ссылки
  Windows и PostgreSQL без URL. Отдельно прошли 40 мобильных тестов с тестовой
  PostgreSQL. Полный прогон `0.15.2` остановлен для проверки кандидата с
  изменениями `0.14.8`.

## 0.15.1 и Android 0.1.6 — 2026-11-10, проверка готовности рабочего шлюза

- Свежие резервные копии редакционной БД и Postiz проверены по SHA-256 и
  восстановлены в пустые БД изолированного Docker. На копии редакции миграция
  `0008` → `0010` сохранила строки всех 36 прежних таблиц. Три новые
  мобильные таблицы пусты. Текущий неизвестный слот MAX и его lease сохранены.
- Рабочий обработчик имеет версию `0.14.7` и схему `0008`. В подготовленном
  образе шлюза `0.15.1` отсутствует последнее обновление диагностики
  браузерного обработчика. Проверенный сценарий переключения отклоняет
  активный неизвестный слот. Рабочее подключение и команды с телефона
  остаются непроверенными.
- Для текущего слота MAX два свежих чтения Postiz показали `ERROR` без
  квитанции. Две загрузки видимой истории нужного канала не дали точного
  совпадения. Слот остаётся `blocked_unknown`, связанный lease сохранён.

## Android 0.1.6 — 2026-11-10, приёмка входа по PIN на POCO F6

- После одноразового входа Keycloak подтвердил длительную сессию мобильного
  клиента. На POCO F6 приложение полностью остановлено и запущено новым
  процессом. После одного PIN обзор загрузился автоматически. Очередь копии
  открылась и обновилась, видны четыре записи. Шлюз работает в режиме чтения.

## Android 0.1.6 — 2026-11-10, восстановление сессии после PIN

- После ввода PIN Android автоматически открывает панель с сохранённой
  OIDC-сессией. При истечении сессии доступен новый вход. Сетевой сбой сохраняет
  данные сессии для повторного подключения.
- Частная сборка может запросить длительную сессию выделенного клиента
  Keycloak при включённом сохранении входа. При выходе приложение удаляет
  локальную сессию и запрашивает её отзыв. Требования к шлюзу описаны в README.
- На отдельном Keycloak 26.7.5 проверены выдача сессии через Code + PKCE,
  обновление и ротация после истечения обычной сессии, а также отказ в
  обновлении после отзыва. Сборка Android и семь Android unit-тестов прошли.
- На шлюзе копии VM 112 проверены длительная сессия владельца через HTTPS,
  ротация с сохранением `auth_time`, чтение capabilities и отзыв тестовой
  сессии. Снимки прежних настроек отзыва и прав сохранены на VM.
- Подписанная сборка 0.1.6 установлена на POCO F6, SHA-256 установленного APK
  совпал. Проверка первого входа в новой сборке ждёт разблокировки телефона
  и ввода PIN владельцем. Общий `python scripts/check.py` выполняется.

## Android 0.1.5 — 2026-11-10, восстановление доступа владельца

- Через Admin API Keycloak обновлён пароль владельца мобильной панели.
  Проверены неизменность идентификатора владельца, вход через HTTPS с PKCE
  и доступ к шлюзу копии в режиме чтения.
- Общий прогон `python scripts/check.py` для 0.1.5 завершился успешно.
  Pytest прошёл с 7902 успешными тестами и 121 пропуском. Интеграционные
  тесты PostgreSQL требуют отдельной тестовой БД. Причины остальных пропусков
  перечислены в отчёте прогона.

## Android 0.1.5 — 2026-11-10, локальный PIN и видимые команды

- Перед экраном подключения добавлены создание и проверка четырёхзначного
  PIN. Хранится производная с солью в зашифрованных настройках. После пяти
  ошибок действует задержка. Сброс требует подтверждения блокировки Android.
  Выход на главный экран и сворачивание закрывают панель. В рабочей сборке
  системные снимки окна отключены.
- Галочка «Запомнить имя и пароль» сохраняет оба поля и OIDC-сессию на телефоне
  с шифрованием ключом Android Keystore. При новом входе имя передаётся как
  `login_hint`. Отдельная кнопка копирует пароль для ручной вставки в Keycloak.
  Снятие галочки при входе удаляет сохранённые данные этого подключения.
- В обзоре добавлена кнопка перехода к очереди. Команды проекта и записи
  вынесены вверх. Кнопки, которые шлюз отклоняет для текущих прав и состояния,
  видны в отключённом виде с объяснением. После визуального прогона ID и хеши
  свёрнуты в «Технические данные», статус редакционной проверки переведён.
- Подписанный APK установлен поверх 0.1.4 на POCO F6 с Android 16. Проверены
  версия, совпадение SHA-256 установленного APK и экран создания PIN.
  Вход после установки требует PIN, который владелец задаёт сам.
- На эмуляторе Android 13 с отдельным Docker-стендом проверены создание PIN,
  отклонение неверного PIN, повторная блокировка после Home, открытие очереди,
  блокировка и снятие блокировки тестовой записи Пикабу с квитанциями и
  историей, а также сохранение статуса неизвестного исхода тестовой записи
  Telegram при недостатке доказательств. Проверены появление полей по галочке,
  зашифрованное сохранение имени и пароля и удаление записи после снятия галочки.
  Шлюз телефона подключён к копии базы в режиме чтения. Новые команды записи
  проверены на стенде.
- Семь Android unit-тестов и `git diff --check` прошли. Общий прогон
  `python scripts/check.py` на момент проверки APK выполнял этап pytest.

## Android 0.1.2 — 2026-11-10, проверка очереди на POCO F6

- Подтверждён вход владельца через Keycloak на POCO F6 с Android 16.
  Очередь открылась и обновилась в локальной сети проекта.
- После подключения `MAX-Postiz-POCO` и перезапуска приложения сохранённая
  сессия восстановилась. Повторно проверены открытие и ручное обновление
  очереди. На VM 112 наблюдался обмен TCP к HTTPS-шлюзу с VPN-адреса
  телефона во время обновления. Очередь показала пять видимых карточек
  без ошибки или отметки устаревшего снимка. В меню проверены адресаты MAX,
  Telegram, ВКонтакте и Пикабу.
- На телефоне оставлены включённый туннель и экран очереди. Возвращён
  обычный тайм-аут экрана. Шлюз обслуживает `vm112-db-copy-readonly`.
  Проверка охватывает вход и чтение очереди копии.

## Android 0.1.2 — 2026-11-10, установка исправления на POCO F6

- Подписанный APK 0.1.2 (`versionCode 3`) установлен поверх 0.1.1 на POCO F6
  с Android 16. SHA-256 установленного APK совпал со сборкой. Исходная дата
  установки сохранилась. Кнопка входа открыла форму Keycloak в Chrome через
  доступный с телефона HTTPS-шлюз. Для завершения входа требуется действующий
  пароль владельца, после входа проверяется чтение очереди.
- Общий прогон `scripts/check.py` завершился успешно. 7 902 теста пройдены,
  121 пропуск относится к отдельным PostgreSQL-стендам, Linux/POSIX и правам
  создания ссылок Windows.

## Android 0.1.2 — 2026-11-10, восстановление входа и VPN на POCO F6

- WireGuard 1.0.20260315 установлен на POCO F6 из Google Play. Подпись v3
  совпала с проверенным официальным APK. Импортирован и включён туннель
  `MAX-Postiz-POCO`. Проверены маршрут до шлюза через `tun0`, рукопожатие,
  приём и передача пакетов, ответ Nginx на HTTPS-порту. Временный файл
  импорта удалён из общей памяти телефона.
- При повторном входе на телефоне выявлено восстановление истёкшей OIDC-сессии
  вместо перехода в браузер. При достоверном `SessionExpired` приложение
  очищает только сохранённую авторизацию выбранного профиля и запускает новый
  вход. Профили, ожидающие команды и авторизация при сетевом сбое сохраняются.
- Собран подписанный частный APK 0.1.2 (`versionCode 3`). Прошли release lint,
  проверка подписи прежним сертификатом и пять JVM-тестов транспорта и журнала
  команд. POCO исчез из ADB перед установкой 0.1.2. Проверка входа и чтения
  очереди на телефоне ждёт повторного USB-подключения.

## Android 0.1.1 — 2026-11-10, отдельный VPN для POCO F6

- Для отдельного пира телефона подготовлена частная конфигурация WireGuard
  с маршрутом `10.20.30.45/32` и без подмены DNS. Действующий WireGuard
  подтвердил рукопожатие с этим пиром в изолированной сетевой проверке.
- После копии и проверки `user.rules` и `user6.rules` на VM 112 добавлено
  правило только для `10.77.0.3 → 10.20.30.45:443/tcp`. Через отдельный пир
  подтверждены TLS с проектным CA, ожидаемый `401` шлюза без токена и `200`
  OIDC discovery. Это проверка с изолированного клиента на ПК.
- APK WireGuard проверен по подписанному списку официальных релизов и по
  подписи APK. HyperOS отложил установку нового VPN-клиента до подтверждения
  на разблокированном телефоне. Импорт профиля, вход и чтение очереди на
  POCO F6 ожидают завершения установки.

## Android 0.1.1 — 2026-11-10, обновление POCO F6

- Частный подписанный APK установлен поверх 0.1.0 на POCO F6 с Android 16.
  Подпись v3 сверена с прежней сборкой. Проверены `versionCode 2`, совпадение
  SHA-256 установленного APK и сохранение исходной даты установки.
  После разблокировки открыт экран подключения приложения.
- С рабочей станции подтверждены TLS, доступность HTTPS-шлюза и OIDC discovery.
  С текущей Wi‑Fi сети телефона TCP-подключение к частному шлюзу истекает по
  таймауту. Вход и чтение очереди на телефоне ждут доступного маршрута в LAN
  проекта или через разрешённый VPN. Шлюз обслуживает копию в режиме чтения.
- Общий прогон `scripts/check.py --postgres` для 0.15.1 завершился успешно.
  7 991 тест пройден, 42 пропуска связаны с Linux/POSIX, правами на создание
  ссылок Windows и отдельным тестовым PostgreSQL для мониторинга.

## 0.15.1 и Android 0.1.1 — 2026-11-10, обрывы связи при работе с очередью

- На VM 113 без сетевого адаптера восстановлены оба диска VM 112 из снимков
  `before-pve9-20261109`. Штатные обработчики копии остановлены. Совместно
  проверены две кандидатные правки: проверка привязки конкретного DRAFT без
  общего импорта каталога и отказ от передачи управления контроллеру после
  подтверждённого разрыва соединения. Проверка прошла через Nginx, штатный
  Postiz, отдельные PostgreSQL и Temporal без обработчика публикаций.
- Четыре синтетических сценария подтвердили обычный переход DRAFT → QUEUE,
  сохранение DRAFT и снятие собственного lease при обрыве до контроллера,
  а также два варианта потери ответа после записи QUEUE. Если сокет контроллера
  закрылся до ответа, исходный lease остался. Если Postiz успел завершить ответ
  прокси, lease снялся. В обоих вариантах клиент получил `POSTIZ_UNKNOWN`, а
  свежий GET нашёл точную запись QUEUE. Подтверждений доставки, согласований
  и отправок в стенде нет. Отчёт сохранён в игнорируемом каталоге
  `.test-state/mobile-gateway-deploy/age-expansion/vm112-cas-clone/`.
- Android ограниченно повторяет временно неудачные GET, сохраняет последний
  снимок в открытом приложении с отметкой времени и получает квитанцию по UUID
  после перезапуска. Для изменяющего запроса автоматического повтора нет.
  Ручная отправка прежней команды возможна только после нового `404` журнала
  и пока действует исходный план. При истечении плана шлюз проверяет точный
  UUID, хеш, владельца и окружение под той же блокировкой, что использует приём
  команды. Android закрывает ожидание по `410 MOBILE_OPERATION_NOT_ACCEPTED`.
  `404` и отсутствие доказательства после очистки старого плана сохраняют
  ожидание. Обновлён контракт OpenAPI.
- Прошли 28 тестов шлюза с SQLite и отдельной PostgreSQL, включая ожидание
  незавершённого claim. Проверены сборка Docker-образов и ответ `410` на
  изолированном контейнерном стенде. Пять JVM-тестов и два сценария Android 13
  прошли. После перезапуска восстановилась квитанция принятой команды. При
  истечении плана `422` и `404` сохранили ожидание, а `410` снял его. В каждом
  сценарии шлюз получил один POST. Собран частный APK 0.1.1 (`versionCode 2`)
  с прежним сертификатом подписи. Общий прогон `scripts/check.py --postgres`
  запущен, итог pytest ожидается.
- Свежая сверка рабочего слота MAX за 08:26 МСК подтвердила `blocked_unknown`
  и исходный lease. Postiz показывает `ERROR`, точной квитанции и совпадения
  в двух загрузках видимой истории MAX нет. Блокировка сохранена, повторной
  отправки не было. Кандидатные правки проверены только на копии. Возобновление
  выпуска и переход Android-шлюза на рабочую БД ждут точной сверки слота.

## 0.15.1 — 2026-11-10: десятилетний диапазон включён на VM 112

- Установлен узкий совместимый worker 0.14.6 на проверенном baseline
  5144695. В рабочей конфигурации NOIRLab и ESA/Hubble подтверждены
  87 600 часов, NASA сохраняет 43 800 часов. Шесть прежних политик
  сохранены по точным хешам. Проверены обе резервные копии и их
  отдельное восстановление. Копия сохранила точное чтение всех
  327 ранее воспроизводимых политик. Рабочая схема 0008 сохранена.
- На совместимом исходном дереве прошли 547 целевых тестов и ещё семь
  отдельных сценариев PostgreSQL. Полные прогоны 0.15.1 прошли все девять
  этапов. Обычный — 7 901 успешный тест, 120 пропусков. PostgreSQL —
  7 989 успешных тестов, 42 пропуска. Пропуски относятся к отдельным
  PostgreSQL-стендам, Linux/POSIX и правам создания ссылок Windows.
- В рабочем цикле материал ESA/Hubble от 25 октября 2021 года прошёл
  проверки и дошёл до нового слота. Nginx зафиксировал HTTP 499.
  Postiz позднее получил lease и поставил запись в QUEUE. Temporal
  завершился после одной регистрации и 90 проверок статуса. Свежий
  Postiz GET показывает ERROR без квитанции, в MAX точного совпадения нет.
  Новый слот и lease сохранены, повторов не было.
- Образ шлюза 0.15.1 и миграция 0008 → 0010 проверены на отдельной
  копии с сохранением истории. Подключение к рабочей БД ждёт разрешения
  нового неизвестного исхода. Исправления обработки CAS подготовлены
  и проверены отдельно, на VM они не применялись.

## 0.15.1 — 2026-11-10: возраст новых материалов NOIRLab и ESA/Hubble

- Для автоматического отбора в разрешённых разделах можно отдельно задать
  предел до 87 600 часов через `data/hourly-science-age.local.json`.
  Базовая политика NASA и конфигурационный хеш редакции сохраняются.
  Отсутствие файла сохраняет прежний предел. Неизвестный ключ, дубликат,
  неверный диапазон и небезопасный путь блокируют чтение политики.
- Новая политика применяется к будущему отбору. Перед включением сохранить
  точные действующие производные политики по хешам, проверить отсутствие
  активных операций и готовых записей под прежней политикой. История источников,
  права, качество, подписи и дедупликация сохраняются. Новый хеш отбора
  начинает просмотр каталогов заново с сохранённой историей публикаций.
- Целевые проверки дали 445 успешных тестов и три пропуска из-за прав на
  символические ссылки в Windows. Проверка NTFS junction, Ruff и diff check
  прошли. Настройка рабочего профиля и полные прогоны проверяются отдельно.

## 0.15.0 — 2026-11-10: Docker-шлюз на VM 112 и проверка перехода

- После загрузки Proxmox с `6.8.12-43-pve` установлен проверенный
  Docker-образ шлюза. Частный HTTPS и Keycloak 26.7.5 доступны в LAN
  и через разрешённый VPN. Вход с Code + PKCE, чтение очереди, запрет
  записи для viewer и отзыв сессии подтверждены. Временный viewer удалён.
  Владелец подтвердил вход и чтение на POCO F6 с Android 16.
- Проверены контрольные суммы и изолированное восстановление обеих БД.
  Копия редакции мигрирована с 0008 на 0010 с сохранением истории
  отправок, слотов и claims. Кандидат Linux 0.15.0 вернул ready в режиме
  API-only на этой копии. Шлюз работает на снимке с ролью PostgreSQL
  только для чтения. Действующая редакция использует 0.14.5 и схему 0008.
- На том же образе и отдельной PostgreSQL проверены постановка и снятие
  ручной блокировки, четыре долговечные квитанции, повтор с тем же ID,
  достаточное синтетическое доказательство и сохранение blocked_unknown
  при недостаточном доказательстве. Внешних отправок не выполнялось.
- Рабочий MAX-слот без dispatch связан с сохранённым владельцем истёкшей мутации.
  Два GET Postiz показали ERROR на дату слота и изменённый снимок.
  Temporal подтвердил одну регистрацию и 90 опросов, исход доставки
  остаётся неизвестным. Оба барьера сохранены, переход рабочей БД и
  включение команд заблокированы до отдельной доказательной сверки.
- Проверены настройки маршрутов и GET рабочего Postiz. MAX имеет
  активный provider max-browser, Telegram и VK выключены, Пикабу
  работает в ручном режиме. Docker не предоставляет шлюзу делегированную
  cgroup v2 для браузерной сверки VK и Пикабу.
- Повторная обязательная проверка `python scripts/check.py` прошла все
  девять этапов. 7 880 тестов прошли, 118 пропущены, одно предупреждение.
  Группы пропусков относятся к отдельным PostgreSQL-стендам, Linux/POSIX
  и правам на символические ссылки в Windows. Отчёт
  `20261109T210250Z-8e5a5519`.

## 0.15.0 — 2026-11-10: частный Android-профиль для VM 112

- Добавлена отдельная подписанная сборка 0.1.0 для частного HTTPS на
  `10.20.30.45`. В неё включается только публичный CA этого адреса.
  Точный callback, PKCE S256 и проверка state используются при входе через
  браузер. Обычная сборка сохраняет проверяемый App Link.
- Обе release-сборки прошли Android Lint и сборку. Частный APK установлен
  на Android 13 (API 33). Проверены запуск, предустановленный профиль и
  маршрутизация callback. SHA-256 APK
  `5068AD1B060911C2EAA2924CB64C645058282EC57DFD6EAEB46F7D8C9777D7DF`.
- Вход в браузере телефона и сверка реальной доставки требуют проверки
  на устройстве с доступом к сети редакции. Закрытые ключи и учётные данные
  находятся в игнорируемых локальных файлах.

## 0.15.0 — 2026-11-09: завершение проверки Android-панели M1

- Обе обязательные проверки в рабочей копии на D прошли все девять этапов.
  `python scripts/check.py` — 7 880 успешных тестов, 118 пропущено.
  `python scripts/check.py --postgres` с отдельной тестовой БД — 7 968
  успешных тестов, 40 пропущено. В каждом прогоне одно предупреждение Starlette.
  Общие пропуски относятся к проверкам Linux/POSIX, привилегии создания ссылок
  в Windows и отдельному стенду мониторинга PostgreSQL. В обычном прогоне
  дополнительно пропущено 78 тестов, которым требуется тестовая БД.
- После исправления сверки пересобран `max-postiz-mobile:0.15.0` с ID
  `sha256:44825d382ab240373b29707d7ff368623e871738a43f419db8cc5f719a1a4c58`.
  На изолированном PostgreSQL повторно проверены готовность шлюза,
  привязка к loopback, HTTP 401 без авторизации и запуск Chrome в песочнице.
- APK 0.1.0 проверен на Android 13 с Docker-стендом и синтетическими данными.
  Android 17, рабочий OIDC и сверка реальных публикаций остаются за рамками
  стендовой проверки. Для браузерной сверки VK и Пикабу нужна делегированная
  cgroup v2.

## 0.15.0 — 2026-11-09: совместимость сверки и проверок PostgreSQL

- Классификатор учитывает последнюю запись аудита, связанную с точным снимком.
  Неполная сверка сохраняет статус без подтверждения и не наследует старый
  положительный результат. Исторические записи без идентификатора и ссылки
  продолжают отображать сохранённый тип доказательства.
- Каталог `data` на D сделан физическим. Локальные отчёты сохранены с
  проверкой хешей. Проверка отсутствия ссылок в путях PostgreSQL сохранена.
- До исправления полные прогоны нашли 12 падений классификации и два падения
  проверки расположения PostgreSQL. Других падений не было. После исправления
  прошли 100 целевых тестов с изолированным PostgreSQL, Ruff и diff check.
  Полная повторная проверка и сборка Docker-образа идут отдельно.

## 0.15.0 — 2026-11-09: проверка APK и Docker-шлюза на стенде

- Рабочий Compose подключает шлюз к отдельной bridge-сети, чтобы
  `127.0.0.1:8093` был доступен даже при внутренней сети редакции.
  Документирован профиль seccomp для Chrome при отключённых Linux capabilities.
- Собран образ `max-postiz-mobile:0.15.0` с ID `b5afe235a95d`. Контейнер
  запущен с непривилегированным UID и изолированным PostgreSQL. Запросы без
  авторизации на чтение и запись получили HTTP 401. Chrome 157.0.8103.38
  открыл локальную страницу в песочнице контейнера с отключённой сетью.
- Подписанный APK 0.1.0 установлен на Android 13 (API 33). Через Docker
  проверены вход на стенд, очередь MAX, Telegram, VK и Пикабу, сверка Telegram
  с сохранением unknown, блокировка и снятие Пикабу, навигация по календарю
  и квитанции в журнале. SHA-256 APK `F4B161ACDC7792B3EC9BB63F4DFC714DD60368201BB8C4AF40BCEE0A43339F15`.
- Стенд использует синтетические площадки. Android 17, рабочий вход OIDC
  и живая доставка на площадки в эту проверку не входили. Браузерная
  сверка VK и Пикабу требует делегированной cgroup v2.

## 0.15.0 — 2026-11-09: перенос рабочей копии Android-панели на D

- Рабочая ветка `codex/android-panel-m1` перенесена на D вместе с исходниками,
  незакоммиченными правками, APK и локальными результатами проверок.
  Старый путь указывает на новый каталог через Windows junction.
- Сверены SHA-256 12 255 файлов, состояние Git и APK. Editable-установка
  пакета обновлена на новый путь. OpenAPI, Ruff, pip check и diff check
  прошли из перенесённой копии.
- Docker-стенд и скомпилированный сетевой клиент ранее прошли проверку
  очереди четырёх площадок, блокировки и сверки unknown. Полные прогоны
  Python и проверка экранов Android остаются без итоговых отчётов.

## 0.15.0 — 2026-11-09: Android-панель M1 и шлюз в Docker

- Добавлены мобильный HTTPS API, OIDC-интроспекция, роли, отдельное подтверждение
  чувствительных команд, PostgreSQL-журнал планов и квитанций, миграции 0009–0010.
- Панель Android 0.1.0 показывает очередь и календарь MAX, Telegram, VK и Пикабу.
  Добавлены пауза проекта и адресатов, ручная блокировка записи и сверка.
- Общий барьер применяется в путях отправки и MAX Bridge. Сверка сохраняет
  неизвестный исход при недостаточном доказательстве. Владелец может закрыть
  доказанно неотправленный MAX DRAFT до согласования с сохранением истории.
- Добавлены Docker Compose для шлюза и изолированного стенда, OpenAPI и инструкции
  сборки и подключения. Известное ограничение M1: истёкшую подписанную дату нельзя
  освободить снятием ручной блокировки. Старый журнал без точного доказательства
  сохраняет неизвестный исход.
- Проверки на текущем этапе: 165 целевых Python-тестов и 2 HTTP-сценария закрытия
  MAX DRAFT на изолированном PostgreSQL, проверка конфигураций Compose, smoke API
  очереди четырёх площадок, блокировки Пикабу и недостаточной сверки Telegram.
  Проверки использовали синтетические транспорты.
## 0.14.7 — 2026-11-10 (МСК), диагностика канала MAX

- Журнал новой попытки до Send сохраняет `error.diagnostics` для ошибок проверки
  канала. В нём есть этап, причина, бюджет и время проверки, HTTP-статус при
  навигации и признаки DOM. Отдельно различаются отсутствие, неоднозначность,
  скрытие, отключение и недоступность редактора для ввода, а также возможное
  несовпадение селектора. Текст страницы, URL и данные сессии в диагностику
  не записываются.
- Общие коды ошибок и проверка доказательства `preclick_failed` сохранены.
  Новые сведения фиксируются при отказе без повторного GET или Send. По старой
  записи без этих сведений точную причину отказа определить нельзя.
- На синтетической странице воспроизведён отказ с общим кодом и отсутствием
  `error.diagnostics`. Регрессия проверяет сохранённый журнал, SHA и отсутствие
  повторной навигации и отправки. Целевые прогоны: 95 тестов браузера и журнала,
  109 тестов восстановления очереди на отдельной PostgreSQL.
- `scripts/check.py`: 7862 прошли, 114 пропущены. `scripts/check.py --postgres`:
  7936 прошли, 40 пропущены. Пропуски связаны с Linux/POSIX, правом создания
  symlink на Windows, отдельным стендом мониторинга и отсутствием тестовой БД
  в прогоне без PostgreSQL. Отчёты `20261110T104258Z-50ea0748` и
  `20261110T104228Z-4f5ea57a` в `data/check-runs/`.
- Диагностика перенесена поверх 0.14.6. Указанные полные прогоны относятся
  к исходной копии диагностики на базе 0.14.5.

## 0.14.6 — 2026-11-08 (МСК)

- Для режима служебных отчётов отделён сбор состояния от отправки.
  При отказе до отправки, неизвестном исходе или прерванном проходе следующий
  проход обновляет время наблюдения, сохраняя состояние отправителя и очередь.
  Отчёты за пропущенные периоды не создаются. Снятие блокировки требует
  отдельной сверки и решения владельца. Временно занятый профиль до claim
  оставляет следующий штатный проход доступным.
- Регрессии покрывают отказ, неизвестный исход, повторное открытие локальной
  базы, занятый профиль, незавершённый claim и штатную остановку. На Windows
  прошли 67 целевых тестов и 5 браузерных сценариев на локальной странице.
  Один тест пропущен из-за отсутствия прав на symlink. На копии служебной БД
  два снимка VM обновили heartbeat, все 96 записей очереди сохранились.
  До добавления контейнерной части полные прогоны Windows прошли, 7861 тест
  без PostgreSQL и 7935 с отдельной тестовой PostgreSQL. Итоговые прогоны
  Windows достигли штатного лимита времени.

- Добавлено изолированное Docker-развёртывание служебного мониторинга.
  Оно сохраняет SQLite и Linux-профиль Chromium на отдельных точках монтирования.
  При переносе сверяются хеш SQLite и отсутствие открытых отчётов. Первый
  отчёт привязан к проверенному каналу и подтверждается чтением из нового сеанса.
  Сборщик выполняет на редакционной VM только чтение с проверкой lifecycle и манифеста.
  Десять целевых регрессий прошли. На OMV Chromium с sandbox открыл локальную
  тестовую страницу без сети, сборщик прочитал VM по SSH, пересоздание
  контейнера сохранило SQLite и обновило наблюдение. Тестовый outbox остался
  пустым. На рабочем OMV после остановки Windows-отправителя сохранены все
  97 прежних записей, один новый отчёт подтверждён отдельным чтением MAX.
  Установленные образы и исходный пакет сохранены с SHA256 для Linux amd64.
  Автозапуск настроен с зависимостью от монтирования массива и проверен при
  пересоздании контейнера. Полная перезагрузка NAS не проводилась.
- По результатам отдельного ревью SSH-ключ изолирован в контейнере сборщика,
  Chromium читает только очищенный снимок. Сбор выполняется без `sudo`.
  Недоступность источника сохраняется отдельно от подтверждённой паузы.
  Импорт принимает отдельный SQLite backup и атомарно устанавливает его.
  Смена lifecycle требует явной перепривязки с проверкой предыдущего binding.
  Неизвестные исходы и история при этом сохраняются. Подтверждённая
  публикация статьи требует доказательства независимого чтения.
  На OMV проверена потеря источника в отдельной копии. При пересоздании рабочей
  пары контейнеров сохранены все 102 записи и прежнее доказательство доставки,
  доступ к каналу подтверждён повторно, открытых отчётов нет.
  Ограниченный самой VM ключ остаётся условием производственной готовности.
- 9 ноября полная проверка итогового кода в изолированных Linux-контейнерах
  прошла в обоих режимах. Обычный прогон: 7890 прошли, 95 пропущены.
  С отдельной PostgreSQL: 7964 прошли, 21 пропущен. Падений и ошибок нет.
  Пропуски связаны с недоступными delegated cgroup v2, PowerShell и отдельным
  профилем owned-monitor PostgreSQL. В обычном режиме PostgreSQL отключена.
  Проверки пакета, установленного wheel, Ruff, JavaScript и Chrome прошли.

## 0.14.5 — 2026-11-08 (МСК): актуализация документации main

- README, навигатор и эксплуатационные документы сверены с установленной
  0.14.5 и PR #24. Добавлена сводка выпуска с разделением CI и живой доставки.
- Ссылки на текущий выпуск проверены. Исторические срезы сохранены.
- Изменения относятся к документации. Состояние VM и очереди сверяется отдельно.

## 0.14.5 — 2026-11-08 (МСК)

- При сравнении проверенных снимков ESA/Hubble учитывается точная замена
  скрипта Aladin. Исходные файлы, хеши, условия использования и привязка
  к выбранному изображению сохраняются. Готовое доказательство использует
  закреплённый снимок даже при появлении эквивалентного снимка с более ранним
  именем. Повторное чтение не обращается к источнику.
- Существенное расхождение валидных снимков до первого GET получает
  `ARTICLE_IMAGE_SOURCE_PROOF_CONFLICT`. Отказ, исходник для дедупликации
  и завершение claim фиксируются атомарно. Резерв может выбрать другую
  статью. Повреждённые доказательства, следы запросов и неизвестные исходы
  сохраняют блокировку.
- Добавлены регрессии для точной замены Aladin, сохранения готового доказательства,
  продолжения подготовки и одной доставки через тестовый транспорт на
  SQLite и PostgreSQL. Фактическая пара снимков воспроизвела сбой в 0.14.2.
  Результаты проверки сборки сохраняются отдельно. Установка на VM не выполнялась.
- История после перехода может содержать новый код отказа и снимки, которые
  0.14.2 не читает. Для отката после начала работы требуется проверенная
  процедура с сохранением данных, созданных после обновления.

## 0.14.3 — 2026-11-05: завершение сбойной подготовки без повторения перевода

- Добавлена отдельная owner-maintenance операция для связанной записи с
  завершённым отказом SSH-транспорта MADLAD. Атомарно сохраняет статью как
  отменённую и claim как abandoned_unknown, исходную ошибку, попытку, источник,
  час и raw. Неизвестный частичный результат перевода не объявляется успешным
  или отсутствующим; повтор этого источника не выполняется.
- Обязательны общая пауза/CAS, точные hashes claim/записи/input/trace,
  исходная binding Audit, закреплённый журнал отказа exec, свежий GET health,
  отсутствие внешнего состояния и чужих операций. Детерминированный receipt
  позволяет проверить commit после потери ответа без повторения операции.
- Проверки: целевые регрессии сохранности истории, отказа при изменении данных,
  семантически неверных proofs, rollback при ошибке Audit и конкурентного
  применения PostgreSQL. Обычный прогон: 7 824 прошли, 112 пропущены.
  С PostgreSQL: 7 908 прошли, 28 пропущены. Причины пропусков и независимое
  ревью сохранены в локальных отчётах. Живое восстановление и доставка
  проверяются отдельно.

## 0.14.2 — 2026-11-05: сохранение исполняемого SSH-транспорта MADLAD при переносе

- Для `deployment/linux/madlad-ssh-stdio.sh` закреплён Git mode 100755:
  обновление, сохраняющее режим из исходного архива, больше не превращает
  используемый socat EXEC-скрипт в неисполняемый файл. Содержимое скрипта,
  SSH host-key pinning и ограниченная команда на стороне модели не изменены.
- При фактическом обновлении до 0.14.2 устранён отказ служебного загрузчика
  на большом файле сохранности истории: расширение лимита применено только
  к точному проверенному артефакту с прежним SHA; общий лимит и проверки
  целостности сохранены. История и неизвестные исходы не сбрасывались.
- Установка 0.14.2 проверена на сервере; первая новая статья доставлена
  4 ноября в 23:47:22 МСК. Postiz PUBLISHED, одна физическая попытка,
  два чтения MAX, точный текст и оформление подтверждены отдельно от тестов.
  Удалённый мониторинг восстановлен в прежней сессии без повторного startup.
- Проверки исходной сборки: полные Windows и Linux normal/--postgres и CI;
  большой загрузчик дополнительно проверен целевыми тестами и отдельным ревью.
  Исполняемый режим проверяется по Git index; итоговый дополнительный прогон
  фиксируется в локальном отчёте проверки. Живая доставка Telegram/VK этим
  обновлением не подтверждена. Неизвестный результат подготовки резерва
  сохраняется до отдельной сверки; восстановление транспорта не разрешает retry.

## 0.14.2 — 2026-11-04: детерминированная проверка неверного адреса MAX

- CI выявил недостаток браузерной fixture: Chrome переводил введённый HTTP URL
  в HTTPS до вызова проверяемого guard. Страница уже имела правильный адрес,
  поэтому ожидаемый отказ не соответствовал фактическому условию теста.
- Все десять проверок буквального неверного адреса сохранены с запретом любого
  обращения к DOM или навигации. Дополнительно восемь проверок настоящего Chrome
  сохраняют чужой текст редактора, число запросов и отсутствие Send для неверных
  HTTPS-адресов. Runtime и настройки безопасности браузера не изменены.
- Полные normal/--postgres и CI повторяются для финального набора исходников.
  Приёмка установки и фактическая доставка по-прежнему проверяются отдельно.

## 0.14.2 — 2026-11-04: переносимый extractor и безопасная диагностика worker (в работе)

- Extractor NASA/научных текстов включён в Python-пакет. Runtime загружает
  отдельный экземпляр из пакета вместо поиска `scripts/` относительно установленного
  wheel. CLI, правила ссылок и изоляция научного mailto-контракта сохранены.
  Прежний дефект воспроизведён в установленном wheel до HTTP и на трёх готовых
  статьях восстановленной копии; исходный checkout скрывал отсутствие файла.
- Оба режима единой проверки требуют отдельную сборку и проверку настоящего
  wheel без доступа к исходникам, сети и запуску процессов в дочернем probe.
  Два обязательных semantic cases записываются в `installed-wheel.xml` и входят
  в CI-артефакты. Отсутствующий или пропущенный результат блокирует приёмку.
- Неожиданные ошибки sender/controller и подготовки сохраняют в журнале
  ограниченные тип исключения, этап и имена функций приложения. Текст ошибки,
  аргументы, исходные строки, пути, локальные переменные и полный traceback
  в журнал не попадают. Прежние коды ошибок, паузы, claims и порядок вызовов
  не меняются; повтор неизвестной операции не добавлен.
- Добавлена отдельная owner-only процедура закрытия доказанного сбоя до выбора
  источника. Она требует точные доказательства установленного wheel, изолированной
  копии, неизменной конфигурации и паузы с CAS; сохраняет исходную ошибку и claim
  в аудите. Общего сброса unknown, повтора модели или отправки нет.
  Новая подготовка не наследует отображаемые источник и запись предыдущего claim.
  История статей и основной sender status сохраняются.
- Целевые 83 проверки extractor/wheel, 16 проверок приватности и worker loops,
  72 проверки check tooling и независимое ревью прошли. Полные normal/--postgres
  и итоговая приёмка ещё не выполнены.
  Это локально проверенные изменения; восстановление production ещё не заявлено.
  На сервере остаётся проверенная 0.14.1; первая
  фактическая доставка статьи новой версией ещё не доказана.

## 0.14.1 — 2026-11-03: native-сверка неотправленного DRAFT и постоянный запрет повторной отправки

- MAX использует явную границу canonical plaintext → однократно escaped HTML
  → однократный parse. Неканонические внешние пробелы отклоняются до RemoteDraft
  и HTTP POST. Импорт атомарно связывает локальную и синхронизированную ревизии;
  явная синхронизация проверяет полный локальный CAS и удалённые связи. Старые
  snapshots и stale-ревизии автоматически не переписываются.
- Добавлены защищённые native owner inspect/apply/status: durable operation ID,
  точный план, два свежих чтения DRAFT/аккаунта/изображения, сохранённые ответы,
  CAS, исходная история и disposition «не отправлен». Claim запрещает старому
  варианту дальнейшие approve/stage/import/Send до завершения старого слота.
  Закрыты также legacy CLI/Service/browser paths; общий lock сериализует первое
  retirement с legacy approval. Bare Service без Hub-схемы не требует новой DDL.
- Owner API отклоняет query, сохраняет прежнюю авторизацию и возвращает no-store
  во всех ветвях. Неизвестный исход не переигрывается; исторический отдельно
  архивированный unknown не превращается в no-send. После claim запрещён
  автоматический откат на host ниже 0.14.1, который не понимает этот guard.
- Изолированные целевые проверки текста, PostgreSQL CAS/concurrency, legacy
  guards и JUnit gate прошли; финальные normal/--postgres, security и native
  восстановление на копии остаются обязательными gates итогового commit.
  PG gate требует все 28 retirement и 4 plaintext cases без skips. Установленная
  0.14.0 пока на паузе; применение, очередь main/max, штатное возобновление и
  первая новая доставка проверяются отдельными этапами. Node build context
  не меняется; host и прежний принятый Node-образ имеют отдельные pins.

## 0.14.1 — 2026-11-03: восстановление после сбоя preapproval-синхронизации (в работе)

- Воспроизведены два нарушения контракта: буквальные HTML entities в обычном
  тексте декодировались при чтении MAX DRAFT, а импорт обновлял локальную ревизию
  без согласованного обновления синхронизированной ревизии. Исторические записи,
  snapshots, hashes и quality evidence не переписываются.
- По новому поручению владельца готовится отдельная штатная процедура
  read-only inspect и apply проверенного плана: durable operation ID, CAS,
  проверка отсутствия согласования/отправки, защита старого DRAFT от дальнейшей
  отправки и сохранение источника, истории и старого слота. Общий blocked_unknown
  не становится свободно сбрасываемым статусом.
- Это запись о незавершённой работе. Целевые проверки, полные normal/--postgres,
  независимое ревью и применение на восстановленной копии обязательны до
  production. Установленная 0.14.0 остаётся на паузе; штатное возобновление
  scheduler и новая фактическая доставка этим изменением ещё не заявляются.

## 0.14.0 — 2026-11-03: обязательная проверка read-only Prisma engines при развёртывании

- В deployment tooling добавлен metadata-only preflight immutable Postiz image.
  Обычные `postiz-release.sh --check` и `--up` требуют его до Compose recreate.
  Собственный контейнер только создаётся, читается и удаляется; приложение,
  Prisma и БД не запускаются. Используется прежний Docker CLI wrapper/default
  context, без новых прав на socket и без изменения Docker daemon.
- Для Prisma 6.5.0 commit engines определяется из того же образа; проверяются
  оба cache-файла, SHA, уникальность target и явный контракт OpenSSL image OS.
  Неизвестная версия/ABI, отсутствующий или повреждённый engine блокируют
  развёртывание. Приватный `engine.env` задаёт обе engine overrides для отдельно
  охраняемой проверки схемы на восстановленной копии: это обходит cache `utime`
  на read-only rootfs без download, checksum bypass и изменения приложения.
- Добавлены регрессии cache/ABI, unknown create/cleanup и обязательного release
  gate; документация разделяет metadata, schema diff и живую интеграцию.
  Целевой набор: 58 passed, один честный Windows skip POSIX pipe/process-group
  test; Ruff и diff-check успешны. Обязательные общие checks и Linux
  Docker/Prisma приёмка окончательного tooling source остаются отдельными gates.
  Версия пакета 0.14.0, Dockerfile, принятый образ и application bytes не меняются.

## 0.14.0 — 2026-11-02: секреты native-монитора только в окружении процесса

- Отдельный CodeQL PR gate нашёл `py/clear-text-storage-sensitive-data` в новом
  native-сценарии: credentials из ограниченного environment context дополнительно
  записывались в `.env.local` копии. Лишняя запись удалена; DB/Postiz/owner auth
  передаются монитору через ограниченный environment context. Созданный шаблон,
  isolation marker, явная миграция, история и guards не ослаблены.
- В приёмке отдельно учитывается code-scanning check `CodeQL`: успешные Actions
  `Analyze` подтверждают выполнение анализа, но не отсутствие новых alerts.
  Предыдущие CI и native R22 сохранены как исторические результаты e552473f;
  отрицательный security gate не заменён ими и не снят suppress/dismiss.
- Регрессия проверяет отсутствие actual synthetic credentials в файлах initial
  и restored копии при сохранении действующей авторизации через окружение.
  Старый код: 2 содержательных отказа; после исправления: 17 passed, полный
  связанный набор 192 passed / 12 объяснённых Windows/POSIX skips, Ruff/diff passed.
  Полные normal/PostgreSQL checks, отдельный security gate и новая native-приёмка
  окончательного source обязательны. Рабочая VM и внешние публикации не затрагиваются.

## 0.14.0 — 2026-11-02: запуск монитора без миграции и отдельная native-проверка восстановления

- Обычные команды монитора из 0.13.3 теперь открывают только существующую схему:
  `status`, `preview`, `run` и watchdog не выполняют `Database.initialize`,
  Alembic upgrade, активацию адресатов или синхронизацию истории. Явный `init`
  сохранён. Отсутствующая схема, колонка и неизвестная revision требуют отдельной
  миграции, а не исправляются при запуске наблюдателя.
- В native-приёмку добавлена самостоятельная monitor-copy с новым PostgreSQL
  на loopback 55448, честным isolation marker и выключенными отправителем и
  командами. Проверяются настоящий worker, owner-only HTTP API, no-store,
  запрет query-параметров, свежесть heartbeat и watchdog без уведомления.
  После restart и отдельного SQL/SQLite restore сохраняются instance, история,
  queued/unknown отчёты и команды; browser/Send запрещены, основная история
  изолированного стенда сравнивается до и после проверки.
- Приёмка требует обновления observer/source/sender heartbeat именно текущим
  запуском. Сохранённый fresh-статус не подтверждает новый worker. Перед backup,
  в том числе после ошибки HTTP/watchdog, проверяется остановка всех трёх
  реальных monitor lanes; живой daemon lane блокирует продолжение сценария.
- Проверки до полного финального прогона: bootstrap red 6 failed → green
  14 passed, PostgreSQL bootstrap/configuration 12 passed / 0 skips; целевой
  native/scenario набор 192 passed / 12 Windows/POSIX skips, включая 17 monitor
  сценариев и два реальных Chrome DOM-сценария. Общие normal/`--postgres`
  и новая полная native-приёмка относятся к окончательному commit и обязательны.
  Принятый R21 подтверждает предыдущий exact source, но не новые monitor checks.
- Рабочая VM, её MAX, политики и расписание не менялись. Проверки образа и
  восстановления выполняются только на копиях; реальные входы в аккаунты,
  MAX/Android-уведомления и внешние публикации этим результатом не заявляются.
  Поручение и границы проверки сохранены в `prompts/SERVER_IMAGE_014_ACCEPTANCE.md`.

## 0.14.0 — 2026-11-02: ограниченный RFB/WebSocket probe без EOF busy loop

- R20 run 41378325059 прошёл стандартный CI/CodeQL, полную сборку, owner API/UI
  exercise, Linux supervisor и single-worker fence; строгий collector впервые
  сохранил PNG и пройденные сценарии. Native accepted=false: portal client был
  остановлен по 780-секундному timeout, почти всё время потребляя CPU. В прежних
  recv loops подтверждён дефект: пустой recv не завершал цикл. Какой upstream
  закрыл соединение и какой именно loop вызвал R20 timeout, не установлено.
- Portal probe теперь немедленно прекращается при EOF, ограничивает socket reads,
  абсолютный WebSocket deadline 10 секунд и HTTP headers 8192 bytes. До одного
  owner WebSocket handshake выполняется read-only ожидание настоящего RFB banner
  на 5900 не более 15 секунд. Login/prepare_login и другие POST не повторяются;
  реальные 600 секунд selection lease и общий client budget 780 секунд сохранены.
- Проверяются 101, точный nonce accept, Upgrade/Connection и точный 12-byte RFB
  banner. Поток собирается из нескольких binary messages или корректных
  continuation frames с общими пределами 512 bytes / 32 frames; control/close,
  неверные frames, неполный banner и превышения не принимаются. Диагностика
  содержит только фиксированные platform/stage/error literals, без cookie.
- Проверки: 106 passed / 8 Windows skips, включая EOF обоих loops, partial и
  coalesced stream, несколько binary frames, continuation, slow dribble deadline,
  caps, timeout, неверные 101/accept/RFB и отсутствие повторов. Ruff/diff и
  независимое review прошли. Продуктовые auth/units/Node context не изменены;
  server-side race не объявляется доказанной. Полная native приёмка нового
  exact commit ещё обязательна; default boot и image export остаются непроверенными.
  Рабочая VM, Пикабу и внешние публикации не затрагивались.

## 0.14.0 — 2026-11-02: готовность backend после restore и приватный producer PNG

- R19 run 41374913726 прошёл полный native build, реальные owner API проверки,
  загрузку изображений и граничные отказы, создание/правку/preview материалов,
  restart с сохранением истории, browser UI, 29 Linux supervisor tests и запрет
  второго worker. Оба MAX/VK portal механизма прошли native Chrome/profile/VNC
  проверки с настоящим ожиданием 600-секундной lease; это не вход в аккаунты
  платформ и не живая доставка. Стандартный CI R19 прошёл. Native accepted=false:
  проверка восстановленного клона получила 502 на первом auth POST, пока новый
  backend ещё не слушал порт; default boot и image export не были достигнуты.
- После запуска backend-restored добавлено ограниченное read-only ожидание GET
  can-register до первого auth POST. Auth и другие POST не повторяются, 502 не
  принимается за успех. Источник следующего default clone переключается именно
  на восстановленную БД только после успешной проверки restore и прежних точных
  fingerprints; при любом отказе старое binding остаётся, история не меняется.
- Отдельно исправлена переносимость PNG producer: Playwright screenshot(path)
  наследовал umask, поэтому файл мог получить group-write. Теперь точные bytes
  сохраняются один раз через private held directory FD, O_EXCL/NOFOLLOW, 0600 и
  fsync без замены существующего файла. Это подтверждённый дефект переносимости,
  но не доказанная причина R19 collection failure. Строгие collector проверки
  сохранены; диагностика допускает только конечные коды, безопасные file bits и
  четыре известных cleanup-кода без сырых ошибок, путей, содержимого и секретов.
- Проверки: Main 85 passed / 8 Windows skips, Scenario 69 passed / 4 POSIX skips
  на Windows; всего 154 passed / 12 skipped, включая два реальных sandboxed Chrome
  set_content regression. Ruff/diff и независимое review прошли. Полная native
  приёмка нового exact commit ещё обязательна; production service/helper limits,
  Node context, auth/approval/send guards не ослаблены. Рабочий сервер и Пикабу
  не затрагивались, внешних публикаций не выполнялось.

## 0.14.0 — 2026-11-02: строгий UI locator области редакции

- R18 run 41373325763 подтвердил ранний реальный sandboxed Chrome, большой nginx
  transport и весь API exercise до preflight 201 после смены worker, включая
  upload limits/create/revise/preview/restart/history. Безопасная диагностика
  локализовала generic exception: strict_mode при глобальном heading «Редакция».
  Закреплённый Postiz title.tsx и наша панель оба содержат h1 с таким текстом;
  прежний результат не доказывал OOM или ошибку sandbox.
- UI-проверка теперь требует ровно один видимый main и ровно один его видимый
  level-1 heading с точным именем. .first/.last не используются; status/auth,
  JavaScript, наличие трёх каналов и screenshot проверки сохранены. Продуктовый
  frontend и Node context не изменены, уточнён только harness locator.
- Проверки: полный Scenario 67 passed, в том числе два реальных sandboxed Chrome
  set_content regression — внешний одноимённый h1 допускается, дубликат внутри
  main отклоняется. Ruff/diff и независимый review прошли. Полная native/CI
  приёмка нового exact commit обязательна; R18 accepted=false без image export.
  Рабочий сервер и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: диагностика Python/Chrome этапа native exercise

- R17 run 41371284426 подтвердил исправленный 14 MiB nginx transport, полный
  build и реальные API-проверки загрузки ровно 10 MiB, превышения и 15m/1m/200KiB
  limits. Позже exercise завершился SCENARIO_FAILED без HTTP-отказа; unit exit 1,
  peak 848 MiB. Тип/строка исходное сообщение не сохраняло; OOM либо Chrome cause
  не объявляются доказанными. Accepted=false, переносимый image не экспортирован.
- Диагностика теперь публикует только конечный enum исключения, до восьми frames
  точного readiness_scenario.py (static function/line, без paths/message/locals),
  безопасный last_http и фиксированные Playwright boolean hints. Ответы и секреты
  не выводятся; все HTTP/status/auth/assertions и порядок exercise сохранены.
- До build добавлен реальный sandboxed Chrome about:blank prerequisite в own
  loopback namespace/transient unit с NNP/Delegate/45s и отдельным приватным HOME
  существующего nonroot runner. Это не owner login proof. Только тестовые transient
  clients получили явные 2 GiB для HTTP+browser; production service остаётся 1 GiB,
  helper/Engine limits не изменены. --no-sandbox/sysctl обходов нет.
- Проверки: scenario 65 pure passed; native 77 passed, 8 Windows FD/symlink skips;
  Ruff/diff и независимый review прошли. Полные native/canonical/CI проверки
  следующего exact commit обязательны; рабочий сервер и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: лимит тела внутреннего nginx auth subrequest

- R16 run 41370668926 воспроизвёл ошибку до тяжёлой сборки. Точный nginx log:
  client intended to send too large body 14680064 bytes в subrequest
  /_editorial-owner-auth, затем auth request unexpected status 413. Внутренний
  location наследовал server 1m и проверял исходную длину до удаления upstream
  Content-Length; отсюда внешний 500 на разрешённом большом upload.
- Только внутренний /_editorial-owner-auth получил client_max_body_size 15m,
  как точный route-admin. internal, auth_request, Cookie/Origin, body off и
  очистка Content-Length сохранены; общий server остаётся 1m, прочие locations
  не расширены. Это исправление production-шаблона, выполненное только в копии.
- Проверки: 75 pure/mock passed, 8 Windows FD/symlink skips; отдельный contract
  разрешает 15m ровно двум указанным scopes. Все 179 Node contracts прошли,
  Ruff/diff и независимый review прошли. Новый early 14 MiB probe и полная
  native/CI приёмка exact commit обязательны; R16 не принят целиком. Рабочий
  сервер, его nginx и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: ранний probe большого тела и приватный nginx log

- R15 run 41368799645 прошёл configure_target с 201 и дошёл до upload_media;
  там HTTP 500 без известного JSON code. SHA тела совпал с штатным CRLF HTML
  nginx/1.22.1, а не Nest JSON. Причина proxy-ошибки пока не установлена; типовые
  версии о правах или месте не объявляются доказанными. Native acceptance false.
- До тяжёлой сборки добавлен 14 MiB body transport probe через тот же BASE,
  nginx config/read-only/tmpfs и lo-only namespace. Отдельные ограниченные client
  и streaming stub контейнеры проверяют точное число bytes; stub auth 204 явно
  fixture, не owner proof. Proxy остаётся 96 MiB, client/stub — 128 MiB.
  После проверки все три процесса останавливаются и три listener ports свободны.
- При отказе собирается только фиксированный nginx error file после проверки
  собственного ID/label/cgroup/role: NOFOLLOW/regular/singlelink, bounded complete
  lines. Raw остаётся private и не входит в public glob; все известные passwords,
  auth lines и JWT удаляются до public tail и общего privacy gate. Тот же сбор
  применяется к runtime Scenario failure до удаления собственного Engine.
- Проверки: 74 pure/mock passed, 8 Windows FD/symlink skips; Ruff/diff и отдельный
  review прошли. App/Node context, реальные auth/status проверки и default CMD
  не менялись. Новый run должен дать раннюю причину либо выполнить весь native
  сценарий; рабочий сервер и аккаунт Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: точный успешный статус Nest POST в native harness

- R14 run 41367369667 подтвердил первый отказ: POST /api/editorial/route-admin,
  configure_target, HTTP 201. Проверки доступа перед ним прошли. Закреплённый
  Nest 11.1.21 по умолчанию выдаёт CREATED для POST без HttpCode; три BFF handler
  его не переопределяют. Это несовпадение harness с действующим API, не auth отказ.
- У native scenario точная карта: GET и auth register/login — 200; route-admin,
  route-action и control POST — 201. Admin наследует эту карту. Явные отрицательные
  ожидания 401/403/413/422, порядок, cookie/Bearer guards и запрет повтора сохранены.
  Нет разрешения любого 2xx или изменения production handler/авторизации.
- Проверки: 57 pure scenario tests passed, включая отклонение 200/202 для BFF,
  201 для auth и сохранение negative overrides; Ruff/diff и независимый review
  прошли. В этот кандидат также входит локально проверенный monitor fixture
  commit 1656d22. Полные CI/canonical/native проверки обязательны для exact head;
  R14 accepted=false и без image export, рабочий сервер/Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: настоящий Hub context в monitor command fixtures

- Полный R13 CI выявил четыре monitor-command отказа после объединения main:
  устаревший контекст Service не реализовывал новый Hub runtime-generation guard.
  Две команды завершались unknown до смысловой проверки, два прямых start теста
  получали AttributeError. Production Hub/guards не изменены.
- Локальный gateway fixture теперь создаёт настоящий HubService с теми же
  settings/БД и fake editor/publisher/http; валидный пустой publishing сохранён
  до capture поколения, bootstrap_targets=False. Нет noop/monkeypatch guard или
  изменения assertions. Новый Postiz client закрывается отдельно, владельцем
  общей БД/http остаётся исходный fixture.
- Проверки: весь tests/test_monitor_commands.py — 176 passed; focused 6 passed
  сохраняют done/blocked, паузу, mutation и busy-translator ожидания. Ruff/diff
  и независимый review прошли. Полный CI окончательного commit ещё требуется;
  этот test-only фикс не подтверждает HTTP native exercise или перенос на VM.

## 0.14.0 — 2026-11-02: точная безопасная диагностика HTTP native сценария

- R13 run 41365421111 подтвердил полные Next/Nest builds объединённого UI,
  11 compiled artifacts, реальные 8 GiB RAM / 4 GiB swap / CPU 4 и lo-only сеть,
  свежие зависимости, owner register/cookie/API key, migrate на паузе и установку
  portal units. Первый exercise остановился через SCENARIO_HTTP_STATUS_INVALID;
  endpoint/status исходная диагностика не сохранила. Образ не экспортирован.
- При неуспешном HTTP добавляется только method, статический allowlisted path,
  status, разрешённое literal action, body SHA и необязательный response_code из
  конечного набора 35 известных констант. Код извлекается лишь из JSON object
  до 64 KiB и повторно проецируется перед public JSON. Body, headers, cookies,
  неизвестные коды и private canaries не выводятся.
- Исходные auth probes, включая cookie+Bearer с ожиданием 401/403, порядок,
  разрешённые статусы, retries и production guards не изменены. Причина HTTP
  отказа пока не установлена; гипотеза о неправильном Bearer ожидании отозвана
  после чтения явного guard, а не превращена в ослабление проверки.
- Проверки: 41 pure сценарий passed; malformed/unknown/oversize/nonJSON privacy,
  mixed-auth negative, Ruff/diff и независимый review прошли. Полная приёмка
  следующего exact commit обязательна. Рабочий сервер и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: явный root helper-сервисов изолированного стенда

- Независимый разбор следующих native-этапов выявил две конкретные несовместимости
  harness: перенесённые login/restart units оставляли helper default root
  /opt/max-postiz; после завершённого restart ещё действовал его 60-секундный
  manifest, намеренно блокирующий prepare_login. Production contracts не менялись.
- Только в drop-ins двух собственных unit стенда сбрасывается ExecStart и передаётся
  абсолютный helper с --root текущей копии. User/NNP/netns/slice и cleanup сохранены.
  До portal unit добавлено ограниченное ожидание истечения точного приватного
  restart manifest: FD/owner/0600/singlelink/size/shape/TTL и повторная сверка bytes;
  максимум 65 секунд по monotonic. Manifest и сроки не изменяются, POST не повторяется.
- Проверки: 68 pure/mock native tests passed, 8 Windows FD/symlink skips;
  Ruff/diff и независимый review прошли. Незавершённый R12 заменяется новым точным
  кандидатом; его сборка и полная приёмка не объявляются успешными или неуспешными
  без terminal proof. Новому commit требуются все CI/canonical/native проверки.
  Рабочий сервер, production units и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: память полной Next/TypeScript сборки

- R11 run 41363544861 прошёл строгий resource/network probe и оба Nest builds;
  webpack нового объединённого UI собран за 3.7 минуты. Затем TypeScript worker
  получил SIGKILL, BuildKit сообщил ResourceExhausted/cannot allocate memory.
  Kernel OOM event не зафиксирован; кодовая ошибка TypeScript не выведена.
  R11 имеет accepted=false, экспорт образа пропущен, proof/privacy сохранены.
- Максимум native RUN увеличен с 6 до 8 GiB при прежнем общем пределе 10 GiB,
  ограничении common−2 GiB, внешнем запасе не менее 2 GiB, daemon 1 GiB,
  native swap 4 GiB и CPU 4. Фактический probe/guards не ослаблены. Heap 6144 MiB,
  Docker recipe, функции приложения и полная TypeScript-проверка не изменены.
- Проверки: 53 pure/mock Engine tests passed, включая пять границ доступной памяти;
  Ruff/diff и независимый review прошли. Это не успешный новый native build:
  для точного commit остаются обязательны полные CI/canonical и native проверки.
  Рабочий сервер и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: выключенная политика свежего native стенда

- R8 run 41362209481 подтвердил реальный fresh Postiz owner register/login,
  cookie и API key, отслеживаемый User unit и безопасный сбор bootstrap evidence.
  Дальше явный editorial migrate отказал до API-сценария: в новом runtime не было
  data/hourly-article-policy.local.json. Полная приёмка R8 не заявляется.
- В новый приватный data перед первой миграцией эксклюзивно копируется точный
  config/hourly_article_policy.example.json: enabled=false, проверка формы,
  held directory FD/NOFOLLOW, права 0600 и editorial owner. Имеющийся файл не
  перезаписывается; адресаты, согласования и отправки не создаются. В handoff
  уточнена разница fixture нового стенда и сохраняемой политики существующей VM.
- Проверки: 51 pure/mock passed, 7 Windows FD/symlink skips; совместимость
  проверена самим HourlyArticleCycle._policy(enabled=False) без БД и сети.
  Ruff/diff и независимый review прошли. Полный новый CI/canonical checks и
  native acceptance требуются уже для дерева с main 16efb38 и этим исправлением.
  Действий на рабочем сервере или в аккаунте Пикабу не было.

## 0.14.0 — 2026-11-02: объединение актуального main с тремя маршрутами

- Включён main 16efb38 после Android/MAX monitoring 0.13.3: сохранены все команды,
  UI/API мониторинга, исправления MAX, schema/history protections и обязательный
  unified check. Настройки трёх маршрутов, selected login, original revision,
  write-only Telegram token, raster Blob preview и bounded upload сохранены.
- В VK объединены semantic fixture clock из main и локальный WeakMap snapshot;
  production default остаётся real monotonic/1 секунда. Сохранены preview decode
  guards, native_url lineage и все real-expiry/native-action проверки. Более
  полная JUnit privacy диагностика main сохраняет assertions и устраняет прежний
  synthetic-secret canary CodeQL path без suppression.
- Private roots включают monitor/browser profiles и admin/restart/login state.
  Перед первым filesystem stat в browse добавлена явная canonical containment
  проверка с separator; прежние resolve/private guards сохранены. Traversal на
  main не воспроизведён, новый CodeQL нужен для проверки ранее открытого alert.
- Проверки объединения: 179 Node passed, строгий TypeScript/CAS; 40 VK focused
  passed с real expiry/pause/decode/privacy, 224 deselected; 77 security passed,
  6 Windows symlink skips и 6 Пикабу cases deselected. Ruff/diff прошли. Все 214
  записи нашей ветки и 259 записей main сохранены, версии согласованы как 0.14.0.
  Полные unified/CI/native проверки точного объединённого commit ещё обязательны;
  эти локальные результаты не являются доставкой или установкой на VM.

## 0.14.0 — 2026-11-02: сохранение TOPIC при строгой проверке release source

- Для существующей VM с собственным TOPIC.md добавлен явный режим отдельного
  EDITORIAL_RELEASE_ROOT: весь принятый source проверяется по manifest/tree,
  затем каждый публичный runtime-файл — по тем же SHA. Единственное исключение
  TOPIC.md требует точного EDITORIAL_PRESERVED_TOPIC_SHA256 из приватного backup
  до обновления. Неверный SHA, иной source, drift кода/compose и baseline без
  отдельного source блокируются. Строгий режим по умолчанию сохранён.
- В handoff добавлена сверка приватных hash-only снимков TOPIC/config/env до и
  после обновления; config/*.example.json, prompts, schemas и код не исключаются.
  Runtime app/publishing остаются приватными неотслеживаемыми файлами. Новая
  framework миграции или изменение runtime-политик не добавлены.
- Проверки: 40 pure release tests passed; шесть Bash blocks и shell wrapper
  прошли только синтаксический разбор; Ruff/diff check прошли. VM/Docker/БД не
  изменялись. Отдельно полный VK regression текущего pre-merge кода: 589 passed,
  1 Windows symlink skip, 1 предупреждение Starlette; это loopback/временные данные.
  Итоговое дерево после объединения с новым main требует новой CI/native приёмки.

## 0.14.0 — 2026-11-02: пути native evidence и стоимость свежего VK snapshot

- R6 run 41360104726 подтвердил ранний nginx probe, полную Docker/Next сборку,
  строгие лимиты/lo-only сеть и готовность зависимостей. До owner HTTP сценарий
  остановился на EACCES родительского каталога RUNNER_TEMP. Вывод User-сценариев
  перенесён в собственный project/data/ci-public 0700 без изменения общих прав.
- Сценарии, portal/default checks и явная миграция запускаются в отслеживаемых
  transient units пользователя editorial внутри собственного slice/netns с
  RuntimeMaxSec/KillMode. Сбор отчётов допускается после closed/empty cleanup;
  root читает только 11 разрешённых имён через held FD, NOFOLLOW, regular/singlelink,
  owner и size/mtime checks. Полный privacy gate и карантин сохраняются.
- R6 полный Linux CI: 6603 passed, 26 skipped, 1 failure до Next click VK —
  VK_BROWSER_ACTION_AUTHORIZATION_EXPIRED, 0 publish clicks. Для сокращения
  повторных DOM reads состояние одного элемента кешируется только внутри одного
  атомарного evaluate. Следующий snapshot всегда новый; структура/hash, свежая
  SQL-проверка и жёсткий лимит 1 секунды не изменены.
- Проверки: native pure/mock 47 passed, 5 Windows FD/symlink skips; VK с coverage
  31 passed, 218 deselected. На фиксированном DOM прежний exact hash сохранён,
  style/rect reads сокращены с 21 до 6 для шести элементов; изменение checkbox
  между evaluate меняет hash. Slow-authorization/pause и 16 readback races прошли.
  Ruff/diff check и независимый review прошли. Полный новый CI и native acceptance
  обязательны; R6 не принят целиком, portable image из него не экспортирован.
- Рабочий сервер, аккаунты/публикации и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: полный порядок переноса host-сервиса и proxy

- В handoff явно разделены Postiz image и Python host runtime. Добавлены порядок
  остановки после паузы/освобождения claims, адресное обновление source с сохранением
  приватной конфигурации, установка pinned dependencies и проверенного wheel,
  проверка фактического импорта, отдельная миграция только после клона/backup,
  Linux Chrome/profile prerequisites и проверка версии/поколения после рестарта.
- Для неактивного nginx-шаблона добавлены поиск реального listener текущего HTTP
  origin, приватный backup, адресное слияние, nginx -t, reload и откат. Прочие
  listeners сохраняются; прежний общий network-and-tools.sh не применяется.
- Проверки документа: пять Bash blocks прошли синтаксический разбор; CLI argv и
  существование путей сверены с исходниками, diff check прошёл. Команды установки,
  миграции, nginx reload и рестарта на рабочем сервере не выполнялись. После
  включения документа в release commit нужна native/CI приёмка точного дерева;
  инструкция сама по себе не подтверждает перенос или авторизацию аккаунтов.

## 0.14.0 — 2026-11-02: ранняя проверка прокси и диагностика Linux

- R5 повторно подтвердил полную Docker/Next сборку, строгие ресурсные/сетевые
  лимиты и готовность временных PostgreSQL/Redis/Temporal/Elasticsearch. Приёмка
  остановилась на выходе временного nginx до owner-authentication; причина
  выхода без его лога не установлена, image export и полная готовность не заявлены.
- Запуск обоих nginx listeners перенесён перед тяжёлой сборкой. Конфигурация
  повторно используется по SHA; проверяются ожидаемые 502 без приложений и
  освобождение портов. Read-only filesystem сохранена, все пять nginx temporary
  directories направлены в приватный tmpfs. Добавлена ограниченная диагностика
  только собственного контейнера после сверки owner/cgroup; публичный лог проходит
  полное редактирование секретов до усечения и общий privacy gate. Собственный
  диагностический CLI закрывается и при ошибке запуска reader thread.
- Проверки новой native-логики: 35 passed, 1 Windows symlink skip; Ruff и diff
  check прошли. R5 CI: PostgreSQL 237 passed, четыре Windows shards — 6597 passed
  и 24 skipped суммарно, Node/package/CodeQL прошли. Полный Linux — 6593 passed,
  26 skipped и два отказа положительных loopback-сценариев VK; для следующего
  прогона расширена диагностика fixture без ослабления production fence или
  assertions. Узкая повторная проверка этих двух сценариев, отрицательных
  pause/slow-authorization и приватности диагностики: 5 passed, 243 deselected;
  локально отказы не воспроизвелись. Для нового commit нужны повторный CI и
  полная native-приёмка.
- Рабочий сервер, внешние публикации и Пикабу не затрагивались.

## 0.14.0 — 2026-11-02: нативная сборка подтверждена, исправлен argv стенда

- R4 run 41356345817 подтвердил реальные RUN-лимиты 6 GiB RAM / 4 GiB swap /
  4 CPU и lo-only сеть на собственном Docker 29.9.2 / BuildKit 0.34. Полностью
  собраны backend, orchestrator и Next webpack/TypeScript; проверены native
  artifacts, CSS и безопасный CMD. Получен image
  sha256:5df50071b1468c11b074af60dd69689978254f78a5a48a8c655537143fe573f8.
- Свежие PostgreSQL/Redis/Temporal/Elasticsearch готовы. Позднее native run
  остановился до owner-authentication: Next hostname shorthand -H был отклонён
  общим запретом Docker host overrides. В argv стенда использован --hostname;
  Engine guard не ослаблен, production Node sources не менялись.
- R4 не принят целиком: owner/BFF/restart/restore/default-startup приёмка и
  portable export в нём не завершены. Для нового commit требуются полный
  native run и CI; успешный build сам по себе не объявляется полной готовностью.
  CodeQL всех языков и PostgreSQL CI текущего R4 прошли; local Ruff/diff-check
  узкой argv-правки прошли. Рабочий сервер и Пикабу не изменялись.

## 0.14.0 — 2026-11-02: явный TLS для временного набора Docker

- После CodeQL на следующем кандидате в downloader явно зафиксирован минимум
  TLS 1.2. Проверка сертификата и hostname сохраняется; источник, SNI, SHA и
  отсутствие redirects/proxies не меняются. Suppression не добавлен.
- Все 23 pure-теста downloader прошли, включая certificate/hostname/minimum
  TLS; Ruff/diff-check прошли. Новый CodeQL и нативный run требуются для точного
  исправленного commit. Предыдущий незавершённый native-кандидат заменяется этим
  по source identity, а не считается успешной либо неуспешной сборкой приложения.

## 0.14.0 — 2026-11-02: закреплённый Docker для нативного стенда

- Native run 41354862919 прошёл bootstrap/dependencies/pinned pulls и подтвердил
  отсутствие внешней сети в RUN, затем остановился до полной сборки: требуемые
  per-step CPU/memory/swap лимиты не подтвердились на Docker runner. Его отказ
  и доказательства сохранены; он не считается успешным build или приёмкой.
- Для следующего disposable GitHub run добавлен собственный Docker 29.9.2 только
  в RUNNER_TEMP: официальный TLS URL, фиксированные SHA/размер архива и SHA восьми
  бинарников, публичный IPv4/SNI без proxies/redirects, ручное извлечение только
  проверенных regular members. Системный Docker/пакеты/daemon не заменяются.
- Engine использует проверенные CLI/daemon/helper PATH; сохраняются собственные
  socket/data/cgroup, fd cleanup и строгий реальный resource/network probe.
  В диагностике probe добавлены self cgroup и mount information; неограниченные
  значения по-прежнему блокируют тяжёлую сборку.
- Проверки: 97 pure/mock tests passed, 1 Windows symlink skip, Ruff/diff-check
  прошли, независимый review без блокеров. Исполнения нового Linux набора ещё
  не было. В R2 отдельно прошли настоящий PostgreSQL CI (237 tests) и CodeQL;
  общий CI следующего commit и полная нативная приёмка остаются обязательными.

## 0.14.0 — 2026-11-02: исправления первого независимого CI

- Первый native run 41353716315 остановился в preflight до копирования исходников,
  сборки и runtime. Учтена несовместимость systemd при пустом фильтрованном списке:
  проверяются полные inventories с обязательным RC=0 и точными собственными именами.
  Добавлены приватная диагностика этапа/кода и публичные только typed metadata/SHA.
  Общие логи редактируются до усечения, чтобы граница tail не раскрывала секрет.
- Первый PostgreSQL job выявил рассинхронизацию временных MAX fixtures: их
  намеренные правки publishing/TOPIC теперь записываются и во временные файлы.
  Production guards не ослаблены. Локальная затронутая SQLite-регрессия:
  348 passed, 9 deselected; PostgreSQL требует повторного настоящего CI.
- Для отмеченного CodeQL пути локального preview URL создаётся новый Blob
  из тех же загруженных байтов с явным растровым MIME. DOM File не используется
  напрямую как источник URL. SHA, upload и отдельное согласование сохранены.
  CodeQL suppression не добавлен; новый результат сканирования ещё требуется.
- В native default-startup учтены и обычные, и prepared записи PostgreSQL
  log_statement=ddl, включая SQL с комментариями. Проверки: 174 Node passed;
  59 native/engine pure tests passed, 1 Windows symlink skip; Ruff/diff-check прошли.
  Source ZIP, wheel/sdist и relocation первого commit прошли privacy/610-file audit,
  но не заменяют нативную приёмку следующего исправленного commit.

## 0.14.0 — 2026-11-02: заморозка кандидата для независимой нативной приёмки

- Итоговый совместный набор guard/scenario/engine/portal/restart/handoff:
  110 passed; текущие source/runtime модули проверены Ruff без ошибок.
  В обычный Node CI включены новый startup suite и тест фиксированного Polkit
  разрешения; полный результат — 173 passed, без drift 53 проверенных файлов.
- Все изменения остаются в отдельной копии. Новый workflow собирает и принимает
  точный commit/source tree, сохраняет только прошедшие privacy scan доказательства
  и отдельно переносимый image archive. Ошибка cleanup, DDL, приватности или
  выгрузки образа не подменяется общей готовностью. Реальный полный прогон GitHub
  и source ZIP/wheel/sdist выполняются после этой заморозки; их результаты
  хранятся в отдельных проверяемых отчётах, не в runtime исходного архива.

## 0.14.0 — 2026-11-02: запуск без DDL и проверяемая передача образа

- Обычный production CMD заменён на явный запуск nginx и трёх приложений
  через их проверенные PM2 scripts. Унаследованный root alias с prisma-db-push
  не вызывается; схема изменяется отдельной операцией. Read-only build checker
  сверяет три app scripts и SHA startup, shell завершает свои процессы по сигналу.
- Добавлены последний compose override с immutable image ID и pull_policy never,
  отдельный release helper с read-only --check по умолчанию и guard source tree /
  source ZIP manifest, принятого native proof, image ID, SHA/размера архива,
  baked origin/profile и безопасного CMD. Прежние compose/postiz.sh сохранены;
  новый helper не принимает один tag или ручной флаг вместо доказательств приёмки.
- Проверки: 13 startup contract tests отдельно и полный Node runner —
  173 passed без пропусков; 53 файла совпали до и после полного прогона.
  23 pure-теста handoff guard прошли. Для приватности публикации proof —
  19 pure-тестов, включая карантин не прошедшего scan набора и отдельную
  безопасную квитанцию. Ruff, diff-check и сверка 55 dependency pins прошли.
- Нативный workflow проверяет безопасный CMD отдельно на восстановленном
  synthetic клоне с аудитом DDL; его фактический результат обязателен перед
  принятием переносимого образа. Приведённые числа относятся к локальным
  контрактам, а не успешной нативной сборке. Рабочий сервер и Пикабу не менялись.

## 0.14.0 — 2026-11-02: защита нативного runner и публичных доказательств

- Добавлены отдельные pure-тесты, запрещающие запуск вне GitHub-hosted root
  Linux с точным commit, перезапись существующего private state, публикацию
  HAR/env/raw logs и утечку в proof декодированных паролей DSN/вложенных ключей.
  Недостаток диска блокирует build, достаточный объём не вызывает cleanup.
- Проверки: 16 passed, Ruff и diff-check прошли; реальные Docker/systemd,
  сеть, рабочий сервер и аккаунты этими тестами не запускались.

## 0.14.0 — 2026-11-02: полная локальная регрессия VK и сценарий Linux-приёмки

- Восемь модулей VK: 587 passed, 1 skipped из-за права symlink в Windows;
  17 исходных файлов совпали до и после прогона. Проверки использовали только
  mock/loopback Chromium и временные БД, без аккаунта VK и внешних публикаций.
- Сценарий будущей нативной приёмки проверяет первый synthetic owner Postiz,
  cookie/CSRF/BFF, точный предел загрузки 10 MiB, создание и правку оригиналов,
  один запрос restart без повторного POST при потерянной квитанции, новый worker,
  историю и backup/restore с отдельным unknown fixture. Его 24 pure-теста прошли;
  они не являются успешным запуском полного стека.
- Новый workflow использует одноразовый GitHub-hosted Linux runner, собственный
  Docker engine, ограничения cgroup и сеть приложения только через loopback.
  Сохранённый LAN origin не используется для запроса к рабочему серверу.
  Тяжёлая нативная приёмка и поставляемый image принимаются только по её
  фактическому отчёту; production credentials и runtime не входят в артефакты.

## 0.14.0 — 2026-11-02: воспроизводимость проверок исходного пакета

- В sdist явно включены публичные workflow, pinned Node tooling manifests
  и scripts/*.cjs; node_modules и runtime не включаются. Исправлена изолированная
  CI-копия нового публичного backend bootstrap fixture без изменения source pins.
- Проверки: полный Node runner воспроизвёл отсутствие fixture, после исправления
  прошли все 159 mock-тестов. Статический аудит MANIFEST подтвердил новые Python,
  systemd и backend source paths; фактическая сборка пакетов выполняется отдельно
  после заморозки исходников. Внешние аккаунты, сервер и Пикабу не использовались.

## 0.14.0 — 2026-11-02: управление тремя маршрутами и восстановление настроек

- Из панели Postiz доступны адресат MAX из действующего allowlist, Telegram
  и личная страница VK, отдельный write-only ввод токенов, загрузка PNG/JPEG
  с SHA, создание и CAS-редактирование оригиналов. Изменение версии сбрасывает
  прежние проверки; точное согласование публикации сохраняется отдельным действием.
- Вход в браузер и перезапуск Linux-обработчика используют ограниченные
  одноразовые manifests, фиксированные systemd units и Polkit. Обычные serve/status
  не выполняют миграцию и не синхронизируют адресатов поверх существующей истории.
  Перед перезапуском проверяются пауза, leases, unknown и readonly очередь Postiz.
- При сбое между файлом настроек и commit БД сохраняется приватный intent;
  восстановление сверяет старое/новое состояние и audit nonce. Неоднозначность
  блокирует изменение без слепого отката. Секреты не попадают в JSON/ответы.
- Проверки: 73 Python теста настройки, восстановления, bootstrap и maintenance
  прошли; 25 pure/mock тестов отдельного Docker engine прошли. Это проверки
  кода и синтетических состояний, не нативная сборка и не живая доставка.
  README обновлён на 0.14.0. Полная нативная приёмка ещё выполняется отдельно.
- Действующий HTTP origin сохранён отдельным ограниченным build-профилем.
  Две локальные попытки build остановлены RAM guard; следующая локальная
  попытка не стартовала из-за preflight. Тяжёлая приёмка переносится на
  одноразовый GitHub-hosted Linux runner без production credentials.
  Рабочий сервер, его БД и Пикабу не изменялись; новых публикаций нет.

## 0.14.0 — 2026-11-01: состав серверного исходного пакета

- В sdist включены source systemd .path и Polkit .rules для новых фиксированных
  операций входа/перезапуска. Runtime, credentials и volumes в пакет не добавляются.
- Статическая проверка MANIFEST выполнена; окончательная wheel/sdist-приёмка
  проводится после заморозки всех исходников. Первый и второй native build
  безопасно остановлены host RAM guard без OOM; их traces сохранены отдельно.
  После остановки только собственного WSL runtime освобождено около 1,5 GiB RAM;
  следующий build использует прежние функции/типизацию и ограниченные ресурсы.

## 0.14.0 — 2026-11-01: решение владельца о VK и действующем адресе

- В AGENTS сохранены прямые решения владельца: действующий
  http://10.20.30.45:4007 сохраняется; рабочий сервер и Пикабу не участвуют
  в испытаниях; ограниченный native-uniform-edge-lineage-v1 разрешён для
  будущих отдельно согласованных изображений VK. Это не общее разрешение
  публикаций и не переоценка истории.
- Добавлена интеграционная проверка нового policy/evidence binding: теперь
  101 VK media/edge тест прошёл. Offline replay сохранённой геометрии прежней
  картинки подтвердил случай 1400×1000 → 1399×999 с однородной границей;
  сеть, новая публикация и изменение прежней dispatch/history не использовались.
- Read-only Telegram getMe/getChat/getChatMember в копии подтвердили канал и
  право бота публиковать. Это access_only, не новая доставка; существующая
  приёмка фото и API verified=false сохраняются раздельно.
- Предварительные onboarding проверки: 40 Node/TypeScript и 46 Python tests
  прошли. Native-сборка и полная серверная приёмка продолжаются отдельно;
  остановка первого build по host RAM guard сохранена как resource failure,
  не как успешная сборка или ошибка исходников. Межресурсное восстановление
  конфигурации file/DB проходит дополнительную реализацию и проверку.

## 0.14.0 — 2026-11-01: подготовка трёх маршрутов к серверной установке

- Разработка ведётся от main в отдельной копии; исходный runtime, рабочая VM
  и Пикабу не изменяются. Сохраняются история, approvals, unknown и leases.
- Добавлен отдельный выключенный по умолчанию контракт VK
  native-uniform-edge-lineage-v1: при согласованном native asset lineage
  допустимо удалить максимум один непрозрачный одноцветный пиксель границы
  справа/снизу. Требуются точный native crop=0,0,width,height, прежние asset,
  snapshot/source SHA и независимые readbacks. Resize, поворот, crop слева/сверху,
  удаление содержательной/прозрачной границы и неоднозначные параметры запрещены.
  Прежние политики, точные source identities и согласования не переписываются.
- Проверки этого этапа: 100 VK media/edge unit-тестов прошли. Это синтетическая
  регрессия, не новая живая публикация. Новый контракт не активирован без
  отдельного решения владельца; изображения по прежним правилам сохраняют gates.
- Остальные серверные изменения и их приёмка будут зафиксированы отдельной
  записью после завершения. Текущий адрес рабочего Postiz сохраняется по прямому
  указанию владельца; реальный сервер при испытаниях не используется.


## 0.13.3 — 2026-11-02: явные часы семантических VK-fixtures

- CI 1672151 подтвердил normal 7042 passed/35 skips и согласованный Windows
  partition: все 7077 случаев распределены ровно один раз. PG full и coverage
  выявили три отказа ACTION_AUTHORIZATION_EXPIRED при подготовке fake fixture,
  до проверяемых изменений автора/поста/изображения. Все 11 PG cases прошли;
  старый общий CI остаётся FAILED. Диагностика не устанавливает конкретную
  операцию, израсходовавшую окно авторизации; production fail-closed не меняется.
- Private clock вынесен в общий неавтоматический test helper. По независимому
  аудиту он явно подключён к 52 generic functions/98 cases и 5 native groups/9
  cases, проверяющим содержимое/identity/media/reconciliation с fake SQL authority.
  Чистые preflight/read-only/mock tests, real expiry/late-query и три controlled
  expiry cases не включены. Все исходные данные и assertions сохранены.
- Native actions по-прежнему получают реальный timeout не более 1000 мс;
  readiness/decode/result/readback clocks и бюджеты не изменены. Реальный
  late-query test дополнительно фиксирует original budgets 1..1000 и передаёт
  те же значения действию. Production-код, workflow и строгие gates неизменны.
- Helper включён в MANIFEST.in для воспроизводимого source-distribution QA.
  Полный Windows VK/browser-image набор: 350 passed, 0 skips. Ruff, ограниченный
  formatter и diff check прошли; независимое AST-ревью подтвердило границу
  fixture и неизменность проверок. Отдельный Linux/coverage и новый полный
  canonical/платформенный CI выполняются для итогового SHA перед merge.
- Локальные browser QA выполняются последовательно; старые отчёты ошибок
  сохранены отдельно. Рабочий сервер, действующий MAX-профиль и его runtime
  не изменяются, новая живая доставка и развёртывание не заявляются.

## 0.13.3 — 2026-11-02: стабильные идентификаторы полного Windows-набора

- CI 78d4d1c завершил все тестовые jobs успешно: normal/coverage 7041 passed,
  35 skips; PostgreSQL 7070 passed, 6 cgroup skips, все 11 обязательных PG cases
  выполнены. CodeQL без открытых alerts, Node и четыре Windows shards прошли.
  Но CI required правильно отверг несовпадающие collections, поэтому весь run
  остаётся FAILED и не разрешает слияние.
- В двух параметризациях monitor DOM текущее время попадало в автоматический
  pytest ID. Восемь IDs различались между процессами; строгая проверка выявила
  три пропущенных логических сценария и два повторённых. Обе параметризации
  получили явные стабильные уникальные названия. Свежие timestamps в DOM,
  сами сценарии и все защитные assertions сохранены; checker не нормализует IDs.
- Новый regression собирает настоящий monitor-модуль двумя независимыми
  wrapper-процессами. На прежних decorators он воспроизвёл разные hashes;
  после исправления весь shard test module: 26 passed. Все 11 затронутых
  реальных DOM-сценариев на Windows отдельно прошли, включая прежние пропуски.
  Ruff/ограниченный formatter/diff check успешны; новый полный CI требуется
  для итогового SHA и четырёх реальных согласованных shard receipts.
- Production-код, workflow, проверки полноты, интервалы и transport не меняются.
  Рабочий сервер и действующая MAX-копия не затрагиваются, live delivery не заявляется.

## 0.13.3 — 2026-11-02: безопасная диагностика синтетических VK-сценариев

- Включён latest PR #2 head 24244ac. Только тестовые fixtures записывают в JUnit
  разрешённые этапы, коды, тип ошибки, timeout и числовые счётчики. Сообщения,
  snapshot, private URL, call log и credentials не сериализуются. Исходный return
  и exception сохраняются даже при ошибке чтения или записи диагностики.
- Worker byte-identical предыдущему объединённому 72f2e3a; его полный Windows
  VK/browser-image набор 345 passed и Linux-проверки не подменяют полный CI нового SHA.
  После добавления диагностики Windows subset: 11 passed, JUnit проверен на
  разрешённые поля; вложенный canary-контроль охватывает четыре исхода.
  Ruff/formatter/diff check прошли, независимое ревью без замечаний.
- Правки относятся к наблюдаемости, а не к снятию прежних unknown или ослаблению
  таймаутов. Полный новый canonical normal/PG и платформенный CI обязателен перед
  merge. Рабочий сервер, действующие профили и внешние публикации не затрагиваются.

## 0.13.3 — 2026-11-02: актуальные исправления PR #2 и точный PG gate

- Включены оба новых коммита PR #2 до 12f2f70: ограниченное read-only ожидание
  декодирования preview VK до полного safety snapshot, два native-представления
  одного фото и переносимые route PG fixtures. История обеих веток сохранена.
  Exact account/text/media/SHA, свежая авторизация, unknown и запрет повторов
  остаются обязательными; production clock и его лимит не меняются.
- Portable TEST_DATABASE_URL применяется только без явного owned-контракта:
  driver postgresql+psycopg, test_* / *_tests, без query. Явный контракт по-прежнему
  проверяет точные endpoints и SELECT identity до DDL, без portable fallback.
  Синтетические URL-примеры очищают contract env только внутри своего модуля.
- Полный canonical PG gate требует dispatch1 + exact PostgreSQL recovery1 +
  monitor9 без skips. SQLite recovery не может заменить реальный PG case;
  добавлены негативные missing/skip/failure/error и identity-before-DDL проверки.
  Сохранены оба полных canonical режима и два отдельных PG17 вместо старого
  subset job PR #2; новые модули входят в полную collection автоматически.
- На объединённом дереве Windows VK/browser-image: 345 passed; PG guard/check
  helper: 85 passed. Те же 16 URL guard cases отдельно прошли с унаследованным
  owned env без подключений. Linux/coverage: 32 целевых cases, затем 20 cases
  (все 16 readback и 4 native mutation) passed; это раздельные пересекающиеся прогоны.
  Диагностический Linux использует Chromium; полный Chrome CI проверяется отдельно.
- Предыдущий c1924d3 дал normal 7003 passed/35 skips и четыре зелёных Windows
  shards, но PG full и Linux coverage завершились по одному browser failure:
  native caption не достиг mutation hook; readback image_count-2 не получил ID.
  Все 10 прежних PG cases прошли. Их точная ранняя фаза не была записана и не
  объявляется доказанной причиной; добавлены безопасные diagnostic assertions.
  Обе группы проходят на текущем дереве, полный новый CI нужен для итогового SHA.
- Рабочий сервер, действующий MAX-профиль, его БД/очереди и политики не меняются.
  Все транспорты синтетические; новая живая доставка или развёртывание не заявляются.

## 0.13.3 — 2026-11-02: раздельная проверка времени и семантики авторизации

- Полный CI 8b24627 подтвердил оба canonical режима: normal — 7000 passed,
  35 skips; PostgreSQL — 7029 passed, 6 Linux cgroup skips, все 10 обязательных
  PG cases выполнены. CodeQL, Node и четыре Windows shards прошли. Отдельный
  Linux coverage выявил истечение свежей авторизации внутри fake callback,
  который меняет DOM через Playwright, до проверки точного кода подмены аккаунта.
- Внутренний mutation helper получил явный clock для тестов; production по
  умолчанию использует прежний monotonic, лимит 1 секунду и action до 1000 мс.
  Только 13 semantic cases с IPC в fake authorizer используют управляемый clock.
  Ожидаемые причины отказов, real SPA waits и result/readback timers сохранены.
- Добавлены три точных проверки истечения лимита без native action. Прежние
  real expiry и late-query проверки остаются на настоящем времени. Целевой набор:
  Windows 18 passed; отдельная Linux/coverage копия — 18 passed (Chromium,
  диагностическая проверка). Ruff, ограниченный formatter и diff check прошли;
  независимое ревью не выявило замечаний. Новый полный CI нужен для итогового SHA.
- Это проверка синтетических транспортах, без внешних публикаций. Рабочий сервер,
  действующий MAX-наблюдатель, профили и редакционные очереди не изменяются.

## 0.13.3 — 2026-11-01: проверка разрешённых повторных конфликтов

- На дереве с main 0.12.3 и latest PR #2 проверены CAS, benchmark raw-config parity,
  history/image policies и MAX readiness/readback: 324 passed, 1 Windows symlink
  skip, одно известное Starlette/httpx warning. Все 22 embedded CAS-контроля прошли.
- Согласованы fixtures после обеих веток; новые main media/production проверки
  и все monitor tests сохранены. Whole Ruff, ограниченный formatter и diff check
  прошли. Итоговые canonical normal/PG и платформенные CI ожидаются для нового SHA;
  остановленные прогоны старого дерева не засчитываются как успешные.

## 0.13.3 — 2026-11-01: канонические проверки обновлённого дерева

- После интеграции main 0.12.3 оба обязательных режима scripts/check.py выполняются
  параллельными CI matrix jobs с собственными .venv, четырьмя locks и Chrome/Node.
  Обычный режим удаляет PG-переменные; PG-режим требует два отдельных PG17 instance
  и все 10 backend cases без skips. Прежние coverage/Linux и четыре Windows shards
  сохранены, CI required ждёт также весь canonical matrix. Артефакты раздельны.
- Target CI helper: 27 passed. На новом дереве main/monitor privacy + обе namespace
  регрессии: 108 passed, 6 Windows symlink skips. Все шесть Node suites: 139 passed,
  0 skips. Независимые ревью сохранения security/worker/Node контрактов завершены.
- При формальном CAS-прогоне устранены оставшиеся после merge имена JS-fixture:
  group/integrationId привязаны к той же точной строке DRAFT. Все 22 проверки
  остаются обязательными; production CAS guard не меняется.
- Эти целевые результаты не заменяют свежий полный CI для итогового SHA.
  Сервер, действующий MAX-профиль, БД и очереди не используются для проверки.

## 0.13.3 — 2026-11-01: повторная интеграция после обновления main

- Во время проверки main обновился до 4d9149f (PR #20, 0.12.3). Включён полный
  latest PR #2 head 8fa2807, содержащий этот main, исправления 0.11.11 и историю
  обеих веток. Новые VK media/review, Linux production build и приватность
  VK namespace сохранены; мониторинг и configuration fence не потеряны.
- Сохранена новая проверка benchmark raw-config parity с production, включая
  trailing slash и default segment budget. Это более позднее уточнение стенда,
  а не изменение списка production-переводчиков или старых quality evidence.
- Объединены обе namespace-регрессии CI и удалено двойное копирование бинарного
  PNG. Сохранены все Node UI/media/monitor tests и полный source history.
- Старый локальный normal full остановлен на 71% без F/E до изменения source,
  чтобы исключить смешанную проверку двух версий. Он не выдаётся за завершённый.
  Итоговый свежий код проходит оба canonical режима в изолированных CI checkout;
  результаты будут привязаны к новому SHA. Рабочий сервер не изменяется.

## 0.13.3 — 2026-11-01: полная PostgreSQL-проверка и изоляция fixtures

- Полный локальный PG-прогон выявил наследование TEST_DATABASE_URL в SQLite
  fixtures команд/авторского ввода и readiness. Guard правильно отвергал чужой
  для такого runtime порт. Исправлены только три scoped fixtures; product guards,
  реальные PG fixtures и глобальный conftest не ослаблены. Явный запрещённый URL,
  установленный после setup, по-прежнему блокируется отдельными регрессиями.
- В одном owned-PG запуске прошли 216 tests без skips, затем readiness — 15 passed;
  отдельный JUnit gate подтвердил все 10 настоящих PG cases. Старый заведомо
  неуспешный full-PG процесс остановлен только в нашей копии, без чужих процессов.
- GitHub PG job теперь запускает ПОЛНЫЙ python scripts/check.py --postgres
  в своей .venv с четырьмя locks, Node/Chrome и двумя отдельными PG17, вместо
  одного выбранного поднабора. Preflight остаётся до DDL, обязательные 10 cases
  не могут пройти через skips. Архив отчётов не включает временные fixture trees.
  Синтетические CI-контракты: 27 passed; независимое ревью без новых замечаний.

## 0.13.3 — 2026-11-01: диагностика VK fixture и раздельные временные контракты

- Единственный unknown в прежнем Linux CI не содержал полного кода ошибки.
  Его исходная причина не объявляется установленной. Добавлен короткий безопасный
  diagnostic assert; в отдельной Linux-копии исходный кейс прошёл трижды с coverage.
- Положительному тесту фонового DOM дан 5-секундный бюджет результата: он проверяет
  exact form и одну отправку, а не скорость HTTP за одну секунду. Фиксированный
  1-секундный fresh-authorization fence, worker и все product defaults не менялись.
- Добавлена контролируемая задержка ответа fixture: с бюджетом 1 секунда проверяется
  unknown после единственного сохранённого publish и отсутствие повторного Send;
  с 5 секундами — confirmed и две независимые reload-сверки. Оба исхода сохраняют
  все guards. Положительный и оба timing cases: Windows 3 passed; Linux/coverage
  3 passed (изолированный Chromium вместо Chrome, только диагностическая проверка).
- Whole Ruff/diff check прошли. Новый полный GitHub CI для итогового SHA выполняется
  отдельно; прежние результаты не подменяют его. Новых внешних публикаций нет,
  рабочий сервер и действующий MAX-наблюдатель не изменяются.

## 0.13.3 — 2026-11-01: импорт scripts в Windows CI shards

- Реальный GitHub CI выявил collection error: запуск Python-файла wrapper
  не добавлял корень checkout для импорта scripts.probe_pikabu_offline.
  Перед pytest.main добавляется только доверенный parent wrapper, не текущая
  произвольная папка. Pikabu-тест и полный состав collection не исключаются.
- Subprocess regression воспроизвёл исходный exit 2 без PYTHONPATH, затем прошёл
  с исправлением, сохранив receipt/exit/hash guards. Проверки shards: 24 passed,
  Ruff и diff check прошли. Предыдущие локальные полные прогоны продолжаются;
  новый полный GitHub CI проверяет итоговый SHA после этой отдельной CI-правки.
- На предыдущем SHA GitHub подтвердил CodeQL всех трёх языков, сборку/Ruff,
  Node на Linux/Windows и PostgreSQL 247 passed (включая новые route/monitor cases).
  Эти результаты не подменяют обязательный новый полный CI. Рабочий сервер,
  модели, MAX-профили и редакционные очереди не затрагиваются.

## 0.13.3 — 2026-11-01: CI и отдельные PostgreSQL-контракты

- Node CI включает шестой production-build suite, сохраняя CAS hashes и требование
  отсутствия пропусков. Отрицательная проверка fixture-ссылки (#50) проверяет
  реальные href в React tree; положительный контроль требует точный permalink
  только для independent_readback. CodeQL suppression не добавляется.
- GitHub PostgreSQL job использует два отдельных временных PostgreSQL 17 service
  с явными cluster labels, loopback-портами и проверкой разных system identifiers.
  Новые route/fence cases включены в job; JUnit не допускает их skips.
  Прежние guards тестов сохраняются, новый режим включается отдельным контрактом.
- Локальный --postgres с интеграционным контрактом выполняет read-only проверку
  личности обоих test instances до любого pytest/DDL. Провал preflight блокирует
  suite. Полный runner дополнительно проверяет обязательные PG cases в JUnit.
  Non-PG режим удаляет специальные URL/контракт из окружения дочерних процессов.
- CI dependency manifest согласован с четырьмя locks, включая PyYAML deployment.
  MANIFEST включает общий PG helper. Целевые проверки runner/union: 36 passed;
  whole Ruff и pip check прошли. Сквозные и GitHub-проверки выполняются отдельно,
  рабочий сервер/аккаунты/редакционные очереди не используются.

## 0.13.3 — 2026-11-01: устранение препятствий для слияния

- Защита файловой панели распространена на monitor runtime/config, стандартные
  и перенесённые профили VK/Пикабу, включая отключённые адресаты. Workflow не
  может читать/перезаписывать config/monitor.json; невалидная приватная конфигурация
  блокирует доступ без раскрытия путей. Добавлены синтетические regression tests.
- Проверка безопасности: 100 passed, 5 Windows symlink skips, одно известное
  Starlette/httpx warning. Это локальная проверка без живых аккаунтов/серверов.
- Единая проверка очищает дополнительные PG-переменные в обычном режиме;
  явный интеграционный PG-контракт требует route и monitor cases без пропусков.
  Проверки самого runner: 32 passed. Полные объединённые прогоны ещё выполняются.
- Созданы новые отдельные тестовые PostgreSQL 17 clusters на 55450/55451 только
  под data интеграционной копии. Существующие кластеры не используются и не
  останавливаются; credentials остаются в игнорируемых локальных файлах.
- Версия 0.13.3 согласована; документация отделяет интеграцию исходников от
  установки. Рабочий сервер, рабочие БД/очереди и активный MAX-наблюдатель не меняются.

## 0.13.3 — 2026-11-01: включение проверенной ветки 0.11.11

- В интеграционный код включён полный commit 91318ff с сохранением истории:
  readback уже отправленного MAX не требует composer, fallback после timeout
  прокрутки повторно проверяет точный пост/изображение и не создаёт новый Send.
- Сохранены регрессии 0.11.11 и воспроизводимый scripts/check.py. Benchmark
  использует явные segment_chars и нормализованный proof конфигурации стенда.
  Сохранены 22 CAS-контроля и новые fence-тесты. Версия пакета остаётся 0.13.3.
- Разрешены семь пересечений веток. Сквозные тесты объединённого кода пока
  выполняются; прежние зелёные прогоны не выдаются за результат нового дерева.
  Рабочий сервер, MAX-профили и runtime наблюдателя не изменяются.

## 0.13.3 — 2026-11-01: начало интеграции мониторинга с актуальным main

- В отдельной интеграционной копии объединены main a72398f и мониторинг 0.13.2;
  сохранены обе истории, entry points, актуальные CI и security dependency pins.
  Версия согласована в pyproject.toml и __init__.py. Рабочий сервер и работающий
  профиль наблюдателя не изменяются.
- Разрешены восемь текстовых конфликтов: сохранены config-based benchmark,
  строгая проверка числа частей изображения, 22 CAS-контроля, configuration fence
  и явные fixture imports. Остальные проверки выполняются после включения 0.11.11;
  этот промежуточный merge не заявляется готовым релизом или живой интеграцией.

## 0.13.2 — 2026-11-01: завершённая приёмка команд и подготовка публикации кода

- В отдельной копии активированы все 17 действий и DOM v2. Живая проверка:
  31 сценарий, подтверждения/результаты в одном monitoring_proekts_control,
  проверки после reload и ещё пять независимых побуквенных чтений без Send.
  Проверены отмена, пауза/продолжение, диагностика, источник pending_rights,
  установка и очистка фильтров с отдельным подтверждением. Исходные фильтры
  восстановлены, готовая статья и hashes её доказательств сохранены.
- После возобновления один служебный incident не получил подтверждение при
  первом reload и остановил следующую отправку. Штатная read-only сверка нашла
  точный прежний текст и подтвердила доставку без нового Send; защита не снималась.
- Добавлены явная очистка фильтров и безопасная история последних пяти отказов
  кандидатов в «ошибки». Известные блокировки и лимит операций за минуту дают
  понятный однократный ответ. Повторный опрос не повторяет задачу или Send.
- Общий PostgreSQL advisory/SQLite write fence объединяет изменение настроек,
  prepare_only start и получение bridge mutation lease. Активные claims/leases
  и unknown блокируют изменение с откатом revision. Длинный account principal
  компактно хешируется для core Audit.actor varchar(64), полная привязка остаётся
  в закрытом журнале команд. Исторические контракты и данные не переписываются.
- Проверки выбранных Python-наборов: 584 passed, 4 skips (три без TEST_DATABASE_URL,
  один Windows symlink); отдельно собственный PostgreSQL 17.6: 9 passed, 0 skips,
  кластер остановлен. UI/strict TypeScript: 77 passed. Поздние точечные проверки
  очистки/DOM: 91 passed, gateway: 16 passed, истории отказов: 11 passed,
  общего bridge fence: 44 passed. Наборы пересекаются; имеющееся предупреждение
  Starlette/httpx не скрывается. Это не полный прогон репозитория.
- Фоновый наблюдатель возобновлён с прежним заданием пополнения и сохранёнными
  claims. Подтверждена одна quality_ready статья; цель шесть ещё не достигнута.
  Все публикационные адресаты на паузе, MAX publisher — fake, approvals/dispatches
  не создавались. Нового редакционного поста нет. Рабочий сервер не изменялся;
  ранее разрешённое чтение профиля зависимостей не является его установкой.
- Дождались окончания отдельных тестов 0.11.11: проверенный commit 91318ff,
  PostgreSQL 5137 passed, обычный прогон 5119 passed, Linux 244 passed.
  Это другая ветка: её результаты и исправления не выдаются за проверку 0.13.2.
  Код публикуется отдельной веткой с draft PR; согласование с текущим main,
  установка на сервер, автозапуск компьютера и Android push не подтверждены.
  Секреты, профиль MAX и приватные доказательства остаются в игнорируемом runtime.

## 0.13.2 — 2026-11-01: расширение команд удалённого управления

- Версия пакета согласована в pyproject.toml и __init__.py. Новый единый чистый
  реестр из 17 действий используется разбором, справкой и приёмником; команда
  «команды» показывает только разрешённые действия с краткими описаниями.
- Добавлены безопасные просмотр/отмена задач, продолжение очереди подготовки,
  диагностика готовности, ошибки/источники и прежние ограниченные предложения
  фильтров/источников. Отмена выполняющегося задания не прерывает модель и не
  снимает unknown; останавливаются только будущие проходы после известного исхода.
  Идемпотентные пауза/отмена не задерживаются лимитом новых операций за минуту.
- Снятие общей паузы для подготовки имеет атомарный prepare_only guard:
  блокировка Control, SQLite write fence, все адресаты остаются на паузе,
  sending/unknown, владельцы/leases dispatch/bridge и активная подготовка блокируют
  операцию с откатом revision. Обычный старый control-контракт не менялся.
- DOM v2 разрешает только наблюдавшуюся точную inline-ссылку команды предложения
  источника: безопасный HTTPS, совпадающие видимый URL/href, одна ссылка без
  вложенных элементов и фиксированный профиль атрибутов. URL не открывается.
  Строгий v1 и его hashes сохранены; смена DOM требует отдельной живой приёмки.
- API/панель различают отмену, запрос остановки и ожидание моделей; сведения
  о приватных сообщениях и аккаунте не добавляются в read-only историю.
- Начальная локальная проверка реестра/DOM/config: 106 passed, Ruff прошёл.
  Проверки gateway, atomic control, UI и итоговая живая активация ещё выполняются;
  текущий работающий приёмник сохраняет прежние 3 действия до безопасной смены.
  Текущее пополнение не прерывается и не запускается заново.
- По новому поручению публикация кода в Git отложена до окончания тестов
  версии 0.11.11 и завершения собственной проверки. Рабочий сервер не изменяется,
  ключи, конфигурации и runtime остаются только в игнорируемых локальных файлах.

## 0.13.1 — 2026-11-01: живая приёмка единого чата и фоновой подготовки

- По следующему прямому поручению владельца команды, подтверждения, итоги задач,
  почасовые/ежедневные снимки и инциденты переведены в один закрытый solo-чат
  monitoring_proekts_control. Старый канал не удалён: прежние 9 сообщений сохранены,
  новые туда не направляются. Перед сменой адресата pending/sending/unknown отсутствовали.
- В новом маршруте однократно отправлены 3 свежие браузерные команды; все приняты.
  Подтверждены 8 новых сообщений разных типов. Независимые свежие reload нашли
  по одному точному исходящему тексту каждого сообщения в нужной solo-группе;
  повторных Send в этой проверке нет. Проверены account/solo/точный адресат и
  отсутствие обработки собственных отчётов как команд. Приватные доказательства
  остаются в data/monitor; они не включаются в исходный архив.
- Реальный MADLAD уже выполнил новый перевод: 5 сегментов с точным causal-v2 alias,
  контрактом и всеми закреплёнными SHA. Кандидат не выдан за готовый: hard gate
  сохранил отказ TRANSLATION_REFERENCE_CHANGED, затем началась разрешённая
  ограниченная Qwen-правка с обязательной новой независимой проверкой.
  Отдельный отказ прав на изображение также сохранён без ослабления условий.
- Наблюдатель работает в копии с отчётами и очередью команд; публикационные
  адресаты все на паузе, MAX publisher остаётся fake, редакционные dispatch/approval
  не создавались. Чтение профиля рабочего сервера и локальные inference forwards
  не меняют его конфигурацию, процессы, БД или очереди. Рабочие истории не копируются.
- Исправлено отображение статуса: текущая общая пауза определяется paused,
  сохранённая стадия выводится отдельно. Отсутствующий heartbeat не подменяется
  вымышленным; самостоятельная подготовка показана отдельно от отправителя.
- Финальные выбранные наборы: команды/service/config/CLI — 165 passed, 1 Windows
  symlink skip; API/server integration/CLI — 28 passed, 1 dependency warning;
  group transport — 13 passed; owner/config — 55 passed; формат отчётов — 51 passed;
  UI/strict TypeScript — 77 passed. Наборы пересекаются и не суммируются.
  Ruff и git diff --check прошли, зависимости ранее проверены pip check.
- Ограничения этого среза: задача пополнения продолжает работу в фоне, резерв
  из 6 готовых статей пока не подтверждён. Успешная служебная доставка и корректный
  backend перевода не заменяют полный quality_ready или редакционную публикацию.
  Копия работает на этом компьютере; установка на рабочий сервер/его автозапуск
  и Android push-уведомления этой проверкой не подтверждаются.

## 0.13.1 — 2026-11-01: живые команды и единый закрытый чат копии

- Версия согласована в pyproject.toml и __init__.py. Добавлен явный режим
  authenticated_account_outgoing для отдельной solo-группы: видимый аккаунт,
  точные чат/имя, принятый DOM, исходящие простые команды. Числовые sender/MID
  не выдумываются. Привязка использует приватный hash телефона; content/minute
  fingerprint и отдельный durable лимит допускают одно пополнение в минуту.
- Реально приняты два набора трёх команд (браузерный тест и сообщения владельца
  с Android): статус, резерв, пополнение до 6. Четыре read-only задачи выполнены,
  два пополнения честно остановлены preflight. Восемь ответов подтверждены
  отдельно после свежих reload, каждый с одним точным совпадением; старый
  первоначальный отчёт сохранён. Эти результаты не означают резерв из 6 статей.
- По следующему поручению добавлен единый чат для отчётов и управления.
  reply_in_control_chat по умолчанию выключен; общий адрес допустим только для
  принятого своего аккаунта, одинаковых точных имён и приватной solo-группы.
  Текстовый group transport имеет свой durable intent, запрет повторного Send
  после unknown и сверку после reload. Собственные отчёты не становятся командами.
  Claim outbox проверяет разрешённые адреса атомарно и блокирует все адреса при
  sending/unknown; перед отправкой повторно проверяются kind, срок и привязка.
- control-once/control-run обслуживают команды без producer/планировщика.
  Новая команда будит задачи/отправителя; готовая очередь ответов больше не ждёт
  полный 30-секундный опрос после каждого сообщения. CAPTCHA, 429, другой
  аккаунт/чат или утрата solo-контекста останавливают приём до проверки владельцем.
- Read-only API/панель показывают последние 10 безопасных итогов команд,
  отдельно queued и выполненную цель; исправлена paired-индикация режима своего
  аккаунта. Содержимое команд, телефоны, адреса чатов и account hashes не раскрываются.
- Пополнение сначала проверяет реальные зависимости; fake не считается успехом.
  Занятый MADLAD означает waiting_services без расхода проходов/claims и без
  повторного inference. Завершение требует ready >= requested; исчерпание проходов
  с недобором остаётся blocked. По новому разрешению профиль моделей прочитан
  с рабочего сервера без записей; отдельные OpenCode/runtime и локальные forwards
  настроены только в копии. MAX publisher fake, все четыре адресата на паузе,
  редакционный sender/server worker не запускались. Рабочие БД/очереди не копировались.
- Проверки до заключительной приёмки нового маршрута: общий выбранный Python-набор
  331 passed, 1 Windows symlink skip, 1 dependency warning; отдельно latency/CLI
  3 passed, API 17 passed и UI/strict TypeScript 77 passed. Наборы пересекаются,
  не суммируются. Ruff, pip check, git diff --check прошли.
- Ограничения этого среза: новая живая доставка в объединённый чат и фактическое
  пополнение до 6 ещё требуют отдельной заключительной записи. Независимая пустая
  история копии не заменяет production-дедупликацию при будущем переносе статей.
  Рабочий сервер не изменён; приватные настройки, ключи, journals и снимки только
  в игнорируемом runtime. Предыдущие записи 0.13.0 сохранены без переписывания.

## 0.13.0 — 2026-11-01: живая приёмка закрытого служебного канала MAX

- По прямому поручению владельца выполнен отдельный вход в профиль мониторинга,
  создан закрытый monitoring_proekts. Штатный интерфейс подтвердил создание
  приватного канала; точное имя проверено после reload. ID и профиль хранятся
  только в игнорируемом runtime/локальной конфигурации.
- Опубликован ровно один служебный отчёт с явной пометкой отдельной тестовой
  копии. Одна запись outbox и один browser Send-intent получили confirmed.
  Независимое повторное открытие канала и две дополнительные перезагрузки
  нашли по одному сообщению с побуквенно совпадающим текстом; новых Send не было.
- После проверки enabled, hourly_enabled, daily_enabled и commands.enabled
  выключены. Фоновая рассылка, команды, preparation worker и редакционные
  адресаты не включались. История и профиль сохранены для следующего подключения.
- Рабочий сервер не опрашивался и не изменялся; редакционные dispatch/leases
  этой копии отсутствуют, все четыре адресата выключены и на паузе. Код пакета
  и версия 0.13.0 не менялись. Прежние записи о локальных проверках и блокировке
  первого входа сохранены как история; это отдельное новое доказательство.
- Ограничения: проверена доставка одного служебного отчёта в MAX, а не статьи
  на четырёх площадках или текущие показатели рабочего сервера. Приём команд
  через реальный управляющий чат, Android, внешний watchdog и серверный
  автозапуск этой проверкой не подтверждаются. Приватные receipts/скриншоты и
  точный текст остаются в data/monitor, вне исходного архива.

## 0.13.0 — 2026-11-01: итоговая локальная проверка мониторинга

- Выбранный общий Python-набор: 337 passed, 2 skipped, 1 warning, 269.27 с.
  После последних правок повторены отправка/команды/setup/server integration:
  55 passed, 1 skipped, 48.35 с; отдельно актуальный API: 14 passed, 1 warning.
  Наборы пересекаются и не суммируются; это не полный прогон всех тестов проекта.
- Node UI/BFF/strict semantic TypeScript: 76 passed. Ruff всего src/tests,
  pip check и git diff --check прошли. Пропуски: Windows symlink privilege и
  ненастроенный TEST_DATABASE_URL; текущая живая PG-интеграция не подтверждена.
- Закрыты найденные при ревью случаи: перепривязка чата игнорирует его историю,
  malformed receipt остаётся unknown, browser-lock берётся до Send-claim,
  старый час истекает, отдельный PG-наблюдатель не конкурирует с preparer,
  ошибка необязательного мониторинга не останавливает обычное пополнение.
  Отдельно отслеживаются сбой/устаревание приёмника команд; configured не выдаётся
  за работающий приём. Создание канала отклоняет отозванное разрешение до Create.
- Локальные init/preview/once/status проверены: fresh SQLite, четыре выключенных
  и приостановленных адресата, нулевые отправки, disabled мониторинг/команды.
  Название monitoring_proekts сохранено только в игнорируемой конфигурации.
- Сборка и проверки комплектности/секретов wheel, sdist и source ZIP фиксируются
  в dist/monitor-release-verification.json и SHA256SUMS-monitor.txt. В исходники
  входят AGENTS.md, история версий, инструкция и service example; runtime исключён.
- Ограничение живой проверки: отдельный login-helper был запущен, но инструмент
  управления браузером остановился из-за недостоверного определения текущего URL.
  Остановлен только собственный helper. Канал не создан, отчёты не отправлялись,
  DOM/Android не приняты; обе функции остаются выключенными. Рабочий сервер и
  исходный checkout не изменялись; установка на Linux и внешний watchdog не выполнялись.

## 0.13.0 — 2026-11-01: Android/MAX-мониторинг в отдельной копии без Bot API

- Отдельные report outbox, browser-профиль и журнал Send/reload; точный адресат,
  версия настроек и текст. Sending/unknown блокируют повтор, сверка только читает.
  Создание закрытого служебного канала имеет собственный журнал намерения.
- Почасовые отчёты и ежедневный снимок, свежесть heartbeat, общий резерв,
  подготовка, отдельные доказательства четырёх площадок, инциденты/исчезновение
  сигналов без повторного шума; просроченные часы не догоняются.
- Ограниченные русские команды, durable inbox, проверка owner/chat/DOM/времени,
  защита от повторов и старой истории после перепривязки. Пополнение использует
  прежние hard gates/preparer; фильтры применяются только по exact подтверждению
  и на паузе; новые источники сохраняются pending_rights без включения.
- Read-only раздел в существующей Postiz-панели; owner-auth API не раскрывает
  приватные отчёты/конфигурацию. Внешний watchdog проверяет instance/freshness и
  состояние доставки, уведомляет только об изменении.
- Добавлены CLI, безопасный пример конфигурации, пример отдельной systemd-службы
  и инструкция. Версия согласована в pyproject.toml и __init__.py.
- Проверки: целевые offline pytest браузера/отчётов/команд/API и Node UI/BFF
  выполнены; итоговые числа общего прогона фиксируются отдельной записью ниже.
- Ограничения: рабочий сервер/его runtime не изменялись; новый канал и приём
  команд на реальном MAX пока не проверены, необходим отдельный вход и живая
  приёмка DOM. Docker/Linux image, Android и внешний watchdog не развёрнуты.
  Ежедневный отчёт — снимок, а не полная статистика за сутки. Callback-кнопки,
  комментарии канала, свободные code/shell-задачи и резервное оповещение не включены.



## 0.12.3 — 2026-11-02: диагностика этапов VK в JUnit

- CI 12f2f70 завершился одним Linux-отказом в сценарии потерянного ответа:
  unknown возник до upload, но прежний counter assertion не сохранил journal phase
  и failure_code. Его точная причина не установлена; runtime, защитные ожидания
  и таймауты по этому результату не меняются. Все пять ранее проверяемых
  VK/native сценариев прошли в Linux; Windows partition 6449 tests без ошибок,
  PostgreSQL integration 264/264 и CodeQL также успешны, но весь CI не принят.
- Диагностическое покрытие JUnit добавлено только в синтетические VK-fixtures:
  разрешённые коды/этапы, тип операции и числовые счётчики без полного сообщения,
  текста snapshot, raw-журнала или credentials. Значение результата, exception,
  точные assertions, авторизация, unknown и время операций сохраняются.
- Целевые проверки: 11 passed, 0 skipped; реальный вложенный JUnit содержит
  четыре успешных сценария с отсутствующими canary-значениями credentials,
  snapshot, private URL и call log. Проверены сохранность identity результата
  и исходного exception при сбое чтения/сериализации диагностики. Независимое
  ревью закрыто без замечаний. Это наблюдаемость, не заявление об исправлении
  неустановленной Linux-причины; worker и все runtime-файлы неизменны.
- Прежний локальный normal завершён только после адресной остановки своего
  pytest process tree: checker фактически вернул 1 и сохранил failed report
  без полного JUnit. Он не считается успешной проверкой; собственная тестовая
  PostgreSQL-БД не изменялась. Следующий CI проверяет диагностический снимок,
  затем полные normal/--postgres выполняются по окончательным source pins.
  Действующая VM и расписание публикаций не менялись.

## 0.12.3 — 2026-11-01: native preview VK сохраняет два представления фото

- Расширенная проверка выявила регрессию нового ожидания: native preview
  содержит два DOM-представления одной согласованной фотографии. Ожидание теперь
  использует точное число 2 для существующего image_contract, как и прежний
  _native_images; generic-маршрут использует число согласованных media.
  Полные проверки общего URL/размеров, asset containment, transform, upload binding,
  derivative SHA, повторного snapshot и свежей авторизации сохранены.
- Неуспешный расширенный VK-прогон 5559ffe остановлен по точному собственному
  process tree; фактический exit 1 и отсутствие полного JUnit сохранены отдельно.
  Его результат не считается полной приёмкой. После исправления 11 целевых
  native/generic тестов passed, включая одну отправку в синтетический
  transport, два reload и отрицательные проверки asset/unknown. Независимое ревью
  исправления числа представлений закрыто без замечаний.
- Дополнительно два native-сценария независимо задерживают decode каждого
  DOM-представления на 400 мс без смены URL/SHA/asset. Оба passed с одной
  синтетической публикацией, двумя reload и запретом повторного запуска;
  прежний native fixture-бюджет 10 секунд сохранён. Контроль с отключением нового
  ожидания дал 2 failed; это отдельный эксперимент, не запуск exact старого source.
- Полный новый VK-набор и обязательные normal/--postgres/CI выполняются по
  следующему фиксируемому снимку. Runtime-политики и действующая VM не меняются;
  native Send, права и качество не ослаблены, новые внешние отправки не разрешены.

## 0.12.3 — 2026-11-01: переносимые PG-тесты и готовность предпросмотра VK

- Выявлена унаследованная из main привязка двух route PostgreSQL-тестов к одному
  порту и имени локальной БД. Корректная отдельная TEST_DATABASE_URL теперь
  проверяется по driver postgresql+psycopg, имени test_* / *_tests и отсутствию
  query. Неверное явное значение вызывает ошибку до подключения без credentials
  и контекста ошибки парсера; отсутствие URL остаётся явным optional skip.
  Случайная схема, cleanup и запрет runtime fallback сохранены.
- CI PostgreSQL использует согласованное имя max_postiz_tests и включает оба
  route-модуля с проверками конкурирующей отправки/reconciliation и guard-регрессии.
  Чужой PostgreSQL на прежнем порту не используется и не изменяется.
- Воспроизведение: четыре допустимых URL дали 4 failed на прежнем guard;
  после исправления 12 guard-тестов passed, включая отказ до create_engine,
  отсутствие секретного маркера и exception context. Независимое ревью закрыто.
  Оба прежде пропущенных real-PG сценария отдельно прошли на собственной новой
  тестовой БД: 2 passed, 0 skipped; временные схемы удалены, public tables и
  посторонние подключения отсутствуют. Это целевая проверка, не полный --postgres.
- Воспроизведена гонка VK: после Next предпросмотр текста уже виден, но новый
  image-узел ещё загружается. Read-only ожидание точного числа декодированных
  изображений использует прежний transition timeout до первого полного snapshot.
  Полные identity/text/media/SHA проверки, повторный snapshot после image GET,
  свежая авторизация и неизвестные исходы сохранены; Send не повторяется.
  На прежнем коде новый набор дал 4 failed / 2 passed; после правки 23 целевых
  теста passed, включая длинный Unicode-текст, два reload, постоянную неготовность,
  смену аккаунта/текста/фото во время ожидания и все прежние readback-mutation controls.
  Бюджет fixture остался 1 секунда. Независимое ревью закрыто без замечаний.
- CI 8fa2807 сохранил две ошибки новых VK browser-сценариев Linux: причинная
  диагностика по JUnit и синтетическим fixtures выявила описанную достижимую гонку.
  Старый CI не сохранил journal, поэтому его точная причина не выдаётся за доказанную;
  assertions дополнены безопасной диагностикой фазы без полного текста snapshot.
  Таймауты и защитные assertions не ослабляются. Его Windows partition (6429 tests, 0 failures/errors),
  PostgreSQL 237/237 и CodeQL успешны, но весь CI не принят как зелёный.
  Локальный normal остановлен только по точному собственному pytest PID/tree;
  parent checker завершился с кодом 1 и сохранил failed report без полного JUnit.
- Полные normal/--postgres и новый CI будут выполнены по следующему фиксированному
  снимку после исправления подтверждённых причин. История доказательств сохранена;
  работающая VM, её файлы, модели, политики и расписание не менялись.

## 0.12.3 — 2026-11-01: PR #2 повторно объединён с новым main

- Пока выполнялись проверки 9c5d8f3, main получил PR #20 и версию 0.12.3.
  Новый merge сохраняет main 4d9149ff, его четыре платформенных маршрута,
  ограничения авторизации/прав, security-изменения, locks и CI. Версия 0.12.3
  согласована в pyproject и пакете; рабочая VM не обновляется.
- Сохранены все 22 CAS controls нового main, исправление namespace в Windows
  shard runner и отдельная загрузка fixture перед отрицательным readiness timeout.
  Чтение receipt MAX без composer и все проверки права отправки PR #2 сохранены.
- Независимое ревью уточнило описание действующего CI и отделило загрузку fixture
  также в отрицательном тесте чтения канала: прежние 150 мс классификации,
  отсутствие повторного GET/Send и сохранность чужого черновика проверяются отдельно.
- Benchmark использует исходный config hash по контракту production
  DedicatedTranslator из main. Независимая регрессия на том же HY model,
  с URL с завершающим slash и без него, воспроизвела четыре несовпадения прежнего
  PR-конструктора. Сохранены лимит 1400, отказ на 1401, точный evidence hash
  и отсутствие HTTP; production-конструктор не изменён.
- Новый целевой benchmark/CAS набор: 61 passed, без failures/errors/skips.
  Все 22 CAS controls выполнены; production-parity regressions прошли после
  воспроизведённых четырёх несовпадений старого конструктора.
- Старые normal/CI результаты 9c5d8f3 сохранены как история старой базы.
  Локальный normal остановлен только по точному собственному pytest process tree;
  checker фактически завершился с кодом 1 и сохранил failed report, полного JUnit нет.
  Успешной приёмкой этот прерванный прогон не считается. CI старого HEAD полностью
  зелёный, но не заменяет проверки объединения с main 0.12.3.
- Полные новые normal/--postgres и CI выполняются по новому фиксируемому source.
  Результаты, независимое ревью и ограничения фиксируются после их завершения.
  История обоих родителей сохранена; VM, модели, её политики и расписание
  публикаций этой интеграцией не менялись.

## 0.11.11 — 2026-11-01: интеграция PR #2 с актуальным main

- Конфликты объединены с main a72398f без удаления прежних записей CHANGELOG.
  Версия 0.11.11 согласована в pyproject и пакете; security bounds, новые locks,
  защита приватных путей и настроек, security-регрессии и CI сохранены из main.
- Ветка сохраняет нормализованный URL и segment_chars=1400 в proof hash стендового
  переводчика, все CAS controls, браузерные readiness/receipt/unknown guards,
  изоляцию TEST_DATABASE_URL и ограниченный бюджет полного pytest 7200 секунд.
- Проверены согласованность 55 CI pins, синтаксис объединённых Python-файлов,
  полный Ruff lint, установленная область formatter и pip check. Node/Postiz
  contracts: 89 passed, ноль skipped, пять наборов без живых сервисов.
  Независимое ревью снятия конфликтов закрыто без замечаний.
- Целевые security/CAS/benchmark/check/shard проверки: 163 passed, четыре
  платформенных skips из-за недоступного создания symlink на этом Windows-ПК.
  Пропущенные сценарии остаются в полном Linux CI; успешное выполнение здесь
  не заявляется. Полный новый normal/--postgres и удалённый CI ещё выполняются.
- Проверки объединённого кода выполняются в отдельном checkout с собственной
  .venv и новой тестовой PostgreSQL-БД; прежние результаты 91318ffe остаются
  историческими и не выдаются за приёмку новых исходников и зависимостей.
- CI из main включает Linux/Windows, PostgreSQL, Node/Postiz contracts, проверку
  полного Windows partition и обязательный CI required. Ограничения main,
  CodeQL и контроль качества не отключаются ради слияния.
- Рабочая VM, её пакет/зависимости, политики, история, claims и расписание
  публикаций не менялись. Этот набор исходников не развёртывается на VM.
  Фактические итоги проверок и ревью фиксируются отдельно после завершения.

## 0.11.11 — 2026-11-01: установка и первая подтверждённая доставка

- На VM установлен проверенный commit `91318ffe`: пакет 0.11.11 и 128 runtime-файлов
  совпали с отдельным точным manifest. Native pause89→90 и start90→91 выполнены
  в безопасном окне, с полной резервной копией и одним фактическим рестартом.
- Сохранены все 258 записей, прежние raw/trace, claims, история, политики и профиль
  моделей. Полная сверка 37 таблиц подтвердила прежний текст, изображение,
  согласование, tokens и дату pending. Отдельно проверены только штатные изменения
  управления, native refence и служебных revision/time при неизменном ledger payload.
- Ранний GET после рестарта получил ошибку соединения. Фактический новый процесс
  и все postconditions затем проверены read-only; исходный claim сохранён,
  отчёт дополнен явным доказательством восстановления. Повторного рестарта не было.
- Первая новая плановая доставка подтверждена 1 ноября 2026 в 21:36:27,226 МСК:
  Postiz PUBLISHED, dispatch verified, одна физическая попытка, два reload MAX с [1,1],
  точный текст, фото перед ним, жирный заголовок и обычное тело. Обе удалённые
  строки отсутствуют; журнал отправок не менялся при независимой проверке.
- Сохранены успешные полные Windows-прогоны: PostgreSQL 5137 passed / 5 skips,
  обычный 5119 passed / 23 skips; отдельная Linux QA — 244 passed без skips.
  Это результаты проверенного кода 91318ffe; последующее дополнение документации
  не меняет deployed baseline. Полный Linux check и проверка типов не заявляются.
- Контроль переведён на точные pins 0.11.11/RUN91, прежний baseline и все proofs
  сохранены. Старые max/max-postiz PAUSED; подготовкой и отправкой владеет VM.
- Слияние PR #2 с main остаётся отдельной интеграцией: пять конфликтов, новые
  security-изменения и locks требуют повторных проверок объединённого кода,
  независимого ревью и зелёных обязательных CI required/CodeQL. PR остаётся Draft.

## 0.11.11 — 2026-11-01: повторная полная проверка после браузерных исправлений

- Оба обязательных прогона выполнены последовательно по новому снимку,
  зафиксированному до запуска. Все восемь этапов каждого завершились успешно;
  после PostgreSQL и после общего прогона повторно совпали 493 файла исходников
  и три инструмента. Проверенный код между прогонами не менялся.
- PostgreSQL: 5137 passed, 0 failures/errors, пять платформенных skips;
  полный pytest занял 6392,218 с при прежнем бюджете 7200 с. Отдельный тестовый
  кластер остановлен, завершение известных процессов проверено отдельно.
- Общий режим: 5119 passed, 0 failures/errors, 23 skips; pytest — 3484,797 с.
  Восемнадцать PostgreSQL-тестов намеренно не получали URL в этом режиме и
  прошли в отдельном прогоне с PostgreSQL. Остальные пять пропусков в обоих
  наборах — три проверки symlink на Windows и две проверки native Linux pipe.
- Все 30 обязательных браузерных и бюджетных регрессий прошли в каждом наборе.
  Нулевой код завершения обоих запусков наблюдён фактически; JUnit, отчёты,
  lifecycle и связь с исходным снимком сверены, прежние отказы сохранены.
- Код отдельно просмотрен; права перед Send, unknown, защита от дублей,
  история и интервал доставки не ослаблены. Проверка типов не настроена.
  Эти результаты не подтверждают живую интеграцию: изолированная Linux QA,
  установка с backup/CAS и первая доставка 0.11.11 проверяются отдельно.
  Действующая VM на момент этих проверок продолжает работу на 0.11.10.

## 0.11.11 — 2026-11-01: бюджеты подготовки и контрольного чтения в браузерных тестах

- Итог общего прогона предыдущего снимка: 5118 passed, один failed и 23 skips;
  остальные семь этапов прошли. Проверка готовности канала завершилась успешно,
  затем контроль неизменности черновика получил TimeoutError при чтении текста
  с унаследованным искусственным лимитом 40 мс. Неуспешный отчёт сохранён.
- Отдельный прогон модуля выявил второй отказ: искусственный бюджет 1000 мс
  ограничивал начальную навигацию до проверки канала. Сохранены 39 passed и
  один failed этого прогона; его успешная приёмка не заявляется.
- Обычная навигация тестов использует штатный бюджет готовности 30 секунд;
  отдельный setup перехода на неверный URL получает тот же явный предел.
  Только контрольное чтение чужого черновика получает бюджет 1000 мс.
  Все assertions, fixture timeout 40 мс, отрицательные проверки на 150 мс и
  их предел две секунды сохранены. Код приложения и его production-бюджеты
  этим изменением не менялись.
- На существующих тестах воспроизведены отказ getter текста длительностью
  200 мс после успешной проверки канала и оба отказа навигации с задержкой
  1200 мс. После правок те же fault-сценарии прошли со всеми assertions.
  Использован отдельный Chrome с синтетическими страницами, без живой отправки.
- Модуль готовности канала целиком: 40 passed, без failures/errors/skips.
  Полный Ruff lint и git diff --check прошли; независимое ревью без замечаний.
- Оба обязательных полных прогона выполняются заново по новому снимку.
  Прежний PostgreSQL-результат 5137 passed / пять платформенных skips относится
  к прежним байтам теста и сохраняется как история. Установка и первая доставка
  0.11.11 ещё не подтверждены; действующая VM продолжает работу на 0.11.10.

## 0.11.11 — 2026-11-01: чтение изображения после таймаута прокрутки

- Изолированная Linux QA выявила отказ чтения уже отправленного поста:
  таймаут штатной прокрутки не перемещал изображение в область загрузки.
  Сохранённый диагностический trace подтвердил TimeoutError; исходный QA-отчёт
  с 219 passed и одним failed сохранён и не считается успешной приёмкой.
- Только после такого таймаута выполняется ограниченная прокрутка прежнего
  DOM-узла: повторно проверяются один точный пост, текст, жирный заголовок,
  обычное тело, допустимый origin и положение изображения перед подписью.
  Проверки и прокрутка выполняются вместе; подмена или удаление узла блокируют
  запасной путь. Финальное подтверждение по-прежнему требует полного image proof.
- Дополнительные регрессии воспроизвели появление дубликата между проверками,
  в том числе при уже загруженном фото. Повторный подсчёт точных сообщений
  перед confirmed сохраняет ожидаемое before_count + 1. Повторного Send нет;
  текущие согласования, история, unknown и публикационные интервалы сохранены.
- До правок воспроизведены таймаут и оба случая позднего дубликата.
  После всех изменений 24 целевые регрессии прошли без skips; отрицательные
  сценарии проверяют чужие URL, изменение текста/формата, дубликат и смену узла.
- Оба браузерных модуля целиком: 217 passed, без failures/errors/skips.
  Ruff lint и git diff --check прошли; независимое ревью без замечаний.
- Полные общая и PostgreSQL-проверки выполняются заново по новому снимку.
  Предыдущие успешные Windows-отчёты относятся к прежним исходникам.
  Изолированная Linux QA, установка и первая доставка новой версии остаются
  отдельными проверками; действующая VM продолжает работу на 0.11.10.

## 0.11.11 — 2026-11-01: итоговые проверки Windows

- Оба обязательных прогона выполнены последовательно на одном предварительно
  зафиксированном наборе исходников. Все восемь этапов каждого прошли;
  после завершения повторно совпали 493 проверяемых файла и три инструмента.
- PostgreSQL: 5113 passed, 0 failures/errors, пять платформенных skips —
  три проверки symlink на Windows и две проверки Linux pipe. Полный pytest
  занял 5055,547 с при ограниченном бюджете 7200 с; тестовая БД остановлена.
- Общий режим: 5095 passed, 0 failures/errors, 23 skips; 18 PostgreSQL-сценариев
  намеренно не получали URL и отдельно прошли в PostgreSQL-прогоне, остальные
  пять имеют те же платформенные причины. Время pytest — 4997,953 с.
  Все шесть новых браузерных и бюджетных регрессий прошли в обоих наборах.
- Независимое ревью итогового diff прошло без замечаний. Прежние failed,
  timeout и controlled-abort отчёты сохранены. Проверка типов не настроена.
  Локальные suite не подтверждают живую интеграцию или доставку MAX;
  изолированная Linux QA, установка и первая доставка проверяются отдельно.

## 0.11.11 — 2026-11-01: положительные браузерные регрессии используют штатное ожидание

- В положительном illustrated-v2 сценарии искусственные 150 мс ограничивали
  также первоначальную навигацию Chrome. Сохранён отказ до Send; неуспешный
  общий прогон остановлен только для собственного pytest, а исполнитель
  завершил остальные этапы и записал FAILED. Полного JUnit и исходного
  traceback этого остановленного прогона нет; его успешная приёмка не заявляется.
- Отдельный синтетический пример с корректным редактором через 400 мс
  воспроизвёл отказ при 150 мс до отправки. Два положительных image-теста
  теперь используют штатный бюджет готовности. При той же задержке сценарий
  проходит с одной имитацией Send и прежней проверкой повторного вызова.
  Все assertions, production-предел 30 секунд, проверки прав до Send и короткие
  отрицательные проверки идентичности канала сохранены.
- Оба браузерных модуля целиком: 193 passed, без failures/errors/skips.
  Полный Ruff lint и git diff --check прошли; отдельное ревью подтвердило
  изменение только четырёх setup statements и сохранность всех 14 assertions.
- Оба обязательных полных прогона после правки стенда выполняются заново
  по новому предварительному снимку исходников. Прежние 5113 passed и пять
  платформенных skips PostgreSQL-прогона относятся к прежним байтам теста
  и сохраняются как история. Linux QA, установка и первая доставка 0.11.11
  ещё не подтверждены; действующая VM остаётся на 0.11.10.

## 0.11.11 — 2026-11-01: ограниченный бюджет полного локального pytest

- Последовательный PostgreSQL-прогон на текущем Windows-ПК дошёл до 99%,
  но завершился TimeoutExpired после 3600 секунд; семь остальных этапов прошли.
  Это незавершённая проверка, её исходный failed-отчёт сохраняется.
- Только этап полного pytest получает ограниченный бюджет 7200 секунд.
  Остальные этапы сохраняют прежние бюджеты; выбранный timeout_seconds теперь
  записывается в JSON каждого выполненного этапа, включая ошибку и таймаут.
  Проверки, состав suite и публикационный интервал 3600 секунд сохранены.
- Виртуальная полная оркестрация воспроизвела прежний отказ для успешной suite
  длительностью 3601 секунду. После правки она проходит; suite на 7201 секунду
  по-прежнему завершается TimeoutExpired с failed-отчётом, а независимый diff
  выполняется после отказа. Все 27 целевых проверок test_check.py прошли.
- Версия 0.11.11 ещё не выпускалась. Успешные полные общая и PostgreSQL-проверки
  после изменения бюджета, развёртывание и доставка MAX остаются отдельными
  незавершёнными проверками; целевые синтетические тесты их не заменяют.

## 0.11.11 — 2026-11-01: сверка MAX после Send не требует редактора публикации

- Подтверждение после reload и native reconciliation проверяют точные URL и
  единственный заголовок канала в прежнем ограниченном бюджете, без требования
  готового редактора. Отсутствие или временная недоступность composer больше
  не прерывает чтение уже опубликованного сообщения до проверки receipt.
- Проверка права отправки остаётся включённой по умолчанию, при входе в канал
  и перед единственным Send. navigate=False сам по себе её не отключает.
  Чужой URL, неправильный/неоднозначный заголовок и отсутствие входа блокируют
  также режим чтения. Exact text/image/bold proof и защита unknown не ослаблены.
- Регрессия на прежнем коде: четыре illustrated-сценария воспроизвели unknown
  после reload и отказ reconciliation без composer. После правки 14 целевых
  проверок прошли, включая два формата изображения и отрицательные проверки
  идентичности канала. Синтетические HTML полностью перехватывают запросы;
  повторных Send, доступа к действующему профилю и живой проверки MAX нет.
- Обязательные общие и PostgreSQL-проверки выполняются отдельно; их итог
  фиксируется после завершения. Причина неготовности composer на живом сайте
  этим исправлением не устанавливается. Код локальный, развёртывание и
  reconciliation действующего неизвестного исхода этим изменением не выполнялись.

## 0.11.10 — 2026-11-01: существующая доставка сверена без повторного Send

- После отправки проверка готовности редактора при reload прервала чтение
  receipt. Два свежих reload MAX подтвердили одно точное сообщение: изображение
  перед текстом, жирный заголовок, обычное тело и отсутствие удалённых строк.
  Причина временной неготовности редактора отдельно не установлена.
- Одноразовая native reconciliation зафиксировала существующую доставку:
  Postiz PUBLISHED/verified, одна физическая попытка. Сохранены исходный unknown,
  raw, backup и история; повторный Send, новый dispatch или DRAFT не создавались.
  03:29:58 МСК — время фиксации сверки; точное физическое время доставки
  не установлено. Полный последующий readback подтвердил неизменный журнал.
- VM самостоятельно пополнила резерв до шести статей с закрытыми claims.
  Read-only сверка проверила сохранённые native bindings источников, прав,
  машинной проверки, traces и изображений; pending учитывается отдельно.
  Полная смысловая приёмка и повторная загрузка HTTP-доказательств не заявляются.
- Рабочий runtime остаётся 0.11.10/RUN89. Правка 0.11.11 пока локальная:
  два параллельных полных прогона завершились по часовому таймауту pytest,
  остальные обязательные этапы прошли; запущен последовательный повтор.
  Установка ожидает успешных обязательных проверок и безопасного окна.

## 0.11.10 — 2026-10-31: первая плановая доставка после обновления подтверждена

- Серверный слот 10:04:23 МСК фактически доставлен в MAX в 10:04:38,833 МСК:
  Postiz PUBLISHED/verified, одна физическая попытка, интервал от прежней
  доставки 3616,172 с. Оператор не вызывал Send и не создавал новый dispatch.
- Независимые два reload MAX дали counts [1,1], точный текст, фото перед ним,
  жирный заголовок и обычное тело; обе исключённые строки отсутствуют,
  publication journal неизменен. SHA readback:
  `b29829b1008f6ee425a438f5d553112948435e20ffcb5cf4c5afc5be10f56d60`.
- Отдельная read-only сверка подтвердила всю source/rights/translation/quality/
  exact approval/Postiz/image/delivery цепочку на runtime 0.11.10; повторной
  отправки нет, изображение совпало с исходными bytes. SHA полного отчёта:
  `84a4faf8f4f27030d024f0ba349c56eb66d89b0bbb079562c96894c390edd624`.
  Машинное одобрение не объявляется ручной гарантией качества перевода.
- После назначения следующего слота на 11:04:39,833 МСК резерв составляет
  пять ready, pending отдельно. Это штатный остаток выше low=3; ручное
  пополнение не запускалось. Ошибок, active claims, owners и mutation leases
  нет. Постоянный контроль остаётся активным; текущий здоровый проход не
  требует правок кода приложения и не ослабляет проверок.

## 0.11.10 — 2026-10-31: постоянный операционный контроль расписания и резерва

- По прямому поручению владельца создан активный контроль текущего чата каждые
  пять минут: worker/API, слоты, доставка Postiz/MAX, reserve/claims/trace и
  leases. Публикациями и подготовкой продолжает владеть VM; прежние max и
  max-postiz оставлены PAUSED. Здоровые неизменные проходы не создают сообщений.
- Инструкция оператора сохранена в prompts/MAX_OPERATIONS_MONITOR.md:
  проверенный новый delivery сверяется один раз, с двумя reload MAX и точным
  текстом/изображением/форматом. 4–5 готовых статей считаются штатным запасом;
  pending учитывается отдельно, refill 6/3/12/3 не запускается вручную.
- Подтверждённый дефект исправляется через воспроизведение, регрессию,
  обязательные checks, независимое ревью, Git и backup/CAS. Обслуживание не
  прерывает active claims/sending/unknown/leases и требует due более 300 секунд.
  Неизвестный исход не снимается повтором Send или сбросом слота.
- Стартовая read-only проверка: 0.11.10/RUN89, шесть ready и один pending,
  активных claims/owners/leases и ошибок нет. Последние четыре доставки
  PUBLISHED/verified, по одной попытке, интервалы больше 3600 секунд.
  Конфигурация контроля проверена штатным инструментом; diff проверен отдельно.
- Это операторская конфигурация Codex и документация, код приложения и
  развёрнутые policy/model pins не менялись. Новый Git source содержит 494
  файла; прежний архив 5e44584/493 и runtime127 остаются exact baseline VM.
  Операторский prompt автоматически на VM не переносится. Приватное состояние
  контроля хранится в ignored data. Локальный контроль требует работающего
  Codex и доступного SSH/VPN; серверный почасовой цикл от него не зависит.

## 0.11.10 — 2026-10-31: независимая сверка истории после возобновления

- Read-only SQL/file verifier подтвердил точные полные payload и порядок всех
  201 записей. Проекция всех 37 таблиц совпала: допустимы только startup,
  native start, refence прежнего pending и его штатное возобновление с четырьмя
  точными Audit. Token/due/snapshot/approval сохранены. Исходная отменённая
  попытка 01:24 остаётся единственной unknown-попыткой, без повтора.
- Совпали SHA всех 26395 файлов исходников статей, raw/trace, изображений,
  model requests и журнала публикаций, а также 46 файлов конфигурации/политик.
  Runtime127, metadata 0.11.10, PID после одного restart и шесть готовых
  статей подтверждены. VM/SQL/HTTP/Send изменений у verifier нет.
  SHA отчёта: `b1654fda6ea52c81857297af31828f9f2247879c41c213195074dd6bced34d15`.
- Первая проверка ожидала побайтного равенства также Chrome-профиля и
  остановилась после разрешённых MAX reload. Исходный failed-отчёт сохранён.
  V2 отдельно фиксирует 49 изменений только настроенного browser profile;
  модели/raw/trace и publication journal остаются строгими. Кэш, IndexedDB,
  browsing history и prefs Chrome не объявляются неизменными. Негативные
  проверки повреждения/исчезновения model raw и изменения журнала блокируют.
- Проверенный код после Windows/Linux QA не менялся; в финальном исходном
  архиве разрешены только пять новых MD поверх QA29, остальные 488 файлов
  сохраняются побайтно. Новая фактическая отправка 0.11.10 на этом срезе
  ещё не выполнена; pending на 10:04:23 МСК остаётся отдельным от резерва.

## 0.11.10 — 2026-10-31: установлена на VM, почасовой цикл RUN89 возобновлён

- После закрытия всех активных claims и пополнения до шести статей выполнены
  native pause87→88, backup/CAS и установка 22 публичных файлов. Package/source
  metadata согласованы: 0.11.10. Все runtime127 соответствуют проверенной QA29.
  Backup: `reserve-1793428131597392153`; SHA его полного индекса:
  `59342a98209c9604f71917f0450c795678cde8aa5c838d3dfe145bef0442dc6d`.
- Установка и один перезапуск сохранили все 201 запись и полный снимок 37
  таблиц, claims, исходные ответы/trace, политики и профиль моделей. Перезапуск
  измерен как 9,469 с, добавлен один ожидаемый startup Audit. SHA установки:
  `ecce279f8a2ba536875491ebb8a39cd9ef7c2786077f8f8c7c1c5e0bd3db3541`;
  SHA restart receipt:
  `6dc5c68aad77bd0c6778d157da17a409e72de09c453143fbe87bf828adc6d51c`.
- Native start88→89 возобновил серверный цикл. Резерв — шесть quality_ready,
  pending отдельно назначен на 10:04:23 МСК. Текст, изображение, snapshot,
  approval и due сохранены; повторный POST, ручной Send, смена политики и
  восстановление старых отменённых/unknown источников не выполнялись.
  SHA native start:
  `4d849f7efa1421cbd87c8f199d343d53249280407092f634e1cc20f106d13bb5`.
- На установленной 0.11.10 выполнены два reload MAX для прежнего поста
  09:04:22: counts [1,1], точный текст, изображение перед ним, жирный заголовок,
  обычное тело и отсутствие удалённых строк; журнал неизменен. SHA readback:
  `35f0a46e8c3b60d0fb446f2c529b4ee849ef078af89fcda9fa5042b708aeca31`.
  Этот пост отправлен до обновления; новая отправка 0.11.10 на данном срезе
  ещё не выполнялась и не объявляется подтверждённой доставкой.
- Проверки: полный Windows/PostgreSQL check — 5089 passed/5 платформенных
  skips; дополнительная Linux/PostgreSQL QA29 — 1155 passed/0 skips в 21
  модуле, включая все пять пропущенных сценариев. Наборы не суммируются.
  Полный Linux unified check, mypy/pyright и удалённый CI не заявляются.
  Правила, промпты и вся история сохраняются в исходном архиве; приватные
  отчёты, credentials, cookies и runtime backup остаются вне Git.

## 0.11.10 — 2026-10-31: Linux QA29 и проверка процедуры обновления

- Изолированная Linux/PostgreSQL QA29 завершена: 1155 passed в 21 модуле,
  0 failed/errors/skipped. Выполнены все пять pipe/symlink-сценариев, которые
  пропускались на Windows. Проверены изменённые модули, browser transport,
  atomic reserve delivery и восстановление доказанного отказа до Send.
  SHA отчёта: `e4965eb9c7e4aa2be31543de6bfed32a5c178a390906bd0ade5042dc3fbba189`.
- Все 493 файла из committed source проверены по manifest/archive; staged
  source и рабочие runtime127, конфигурации, политики и metadata 0.11.9
  сохранили hashes. Тестовая БД удалена. Бизнес-данные production штатно
  менялись серверным циклом; их равенство до/после QA не заявляется.
- Полная Windows/PostgreSQL проверка 5089 passed/5 skips остаётся отдельным
  результатом для тех же 368 файлов кода. Наборы пересекаются и не суммируются.
  Linux QA29 является целевой проверкой, не полным Linux unified check.
- Отдельные приватные регрессии процедуры обновления подтвердили запрет
  неполного JUnit, отсутствующих платформенных тестов и удаления/дублирования
  старого Audit. Backup/CAS сохраняет 17 существующих изменяемых файлов и
  ровно пять отсутствующих. Эти проверки не означают выполненный deploy.
- Перед установкой в MAX два reload подтвердили пост 09:04:22 МСК под 0.11.9:
  один точный текст с изображением и жирным заголовком, журнал неизменен.
  Установка 0.11.10 ожидает завершения текущей подготовки; live Send новой
  версии и изменения production этой записью не заявляются.

## 0.11.10 — 2026-10-31: сохранение релиза и объединение истории

- По прямому поручению владельца исходные 21 изменения 0.11.10 сохранены
  отдельным commit и отправлены в GitHub. История установленной 0.11.9,
  приёмки шести статей и фактической доставки объединена без удаления
  прежних записей; правила AGENTS и промпты сохраняются в исходниках.
- Независимое ревью подтвердило SHA успешного полного отчёта, все 368 SHA
  проверенных файлов и JUnit: 5089 passed, 5 платформенных skipped, 0 ошибок.
  Изменений проверенного кода после QA нет. Дополнительно проверены 493
  публичных файла по семи сигнатурам секретов и запрещённым путям: находок нет.
- Готовится отдельная Linux-проверка пропущенных pipe/symlink сценариев и
  установка с backup/CAS. На этом этапе 0.11.10 ещё не развёрнута; действующий
  серверный цикл и его очередь продолжают работать на прежнем runtime.

## 0.11.10 — 2026-10-31: итоговая проверка процесса прошла

- Повторная `python scripts/check.py --postgres` завершилась кодом 0:
  5089 passed, 5 skipped, без failures/collection errors, один deprecation
  warning закреплённого Starlette/httpx. Pytest: 2721,02 с (45 мин 21 с).
  Package/locks, pip check, весь настроенный lint, scoped format, оба JS,
  изолированный Chrome и git diff --check прошли. Проверены 56 закреплённых
  distributions. Все 368 файлов снимка исходников сохранили SHA в течение QA.
- Пять skips имеют явные причины: три symlink-проверки требуют иных прав
  Windows, две проверки native pipes требуют Linux. PostgreSQL-тесты не
  пропускались. Отдельный локальный кластер PostgreSQL 17.6 штатно остановлен;
  рабочая VM, её БД, конфигурация и публикации не менялись.
- Отдельное ревью проверило возврат ненулевого кода, пустой/повреждённый JUnit,
  отсутствие инструментов/тестов, переход в собственную .venv, timeout,
  изоляцию БД, совместимость CAS mock и инициализацию benchmark adapter.
  Подтверждённые дефекты исправлены, регрессии и неуспешные прогоны сохранены.
  После полного прогона изменены только документация и итоговый отчёт.
- README/AGENTS/docs/CODE_CHECKS.md содержат команды подготовки, запуска одного
  теста и общей проверки, порядок ревью, критерии готовности и измеренную
  длительность полного набора. Версия исходников/metadata — 0.11.10.
  Ограничения: Linux/native symlink-проверки, live MAX/Postiz/модели/LT и
  type checker не подтверждены. CI отсутствует; старый formatter debt явно
  отделён от обязательной области. Deploy, commit и push не выполнялись.

## 0.11.10 — 2026-10-31: полный прогон обнаружил дефект стендового адаптера

- Общая команда с изолированным PostgreSQL завершилась ненулевым кодом:
  5081 passed, 5 failed, 5 платформенных skipped; pytest занял 2821,62 с.
  Остальные обязательные этапы прошли. Неуспешные JSON/JUnit/логи сохранены;
  временный PostgreSQL 17.6 штатно остановлен. Это не зелёная приёмка.
- Все пять падений воспроизведены на маршрутах benchmark: подкласс
  BenchmarkGatewayTranslator не инициализировал новые segment_chars/config_hash
  базового адаптера. Исправлена только инициализация стенда с прежними 1400
  символами; production-список моделей, сегментация и проверки не ослаблены.
  Добавлены три регрессии preflight до любого обращения к модели.
- Целевой набор benchmark/перевод/quality: 277 passed; Ruff для src/tests/scripts
  и отдельно изменённого benchmark_articles.py прошёл. Требуется новый полный
  прогон общей команды, он запускается на том же изолированном принципе.

## 0.11.10 — 2026-10-31: единая воспроизводимая проверка исходников

- Добавлена `python scripts/check.py`: собственная .venv текущего checkout,
  проверка package/lock версий, pip check, полный Ruff lint, явная область
  форматирования, синтаксис обоих JS, изолированный Chrome, полный pytest и
  git diff --check. Этапы имеют статусы, длительности, отдельные логи и JSON/JUnit
  в уникальном игнорируемом каталоге. Ошибка, отсутствие тестов/инструмента,
  timeout или повреждённый отчёт не становятся успешным результатом.
- scripts/test.ps1 делегирует общей команде с сохранением exit code. README,
  AGENTS и docs/CODE_CHECKS.md описывают подготовку по четырём locks, отдельный
  тест, изолированный PostgreSQL, ревью, критерии готовности и границы проверки.
  Версии pyproject/__init__ согласованы. Production не развёртывалась.
- Воспроизведён и исправлен неявный выбор БД двумя PostgreSQL-фикстурами:
  runtime .env.local и прежний приватный fallback больше не читаются. Нужен
  явный TEST_DATABASE_URL; общий check передаёт его только с --postgres,
  требует отдельную test_*/*_tests БД и не выводит URL/credentials.
- Все 55 исходных ошибок Ruff устранены без отключения правил: составные
  инструкции тестов разнесены, fixture imports заменены pytest_plugins,
  zip получил strict=True, неиспользуемое имя переименовано с сохранением
  обязательного чтения payload. Ожидания публикации/прав/unknown не ослаблены.
- Исходный полный pytest обнаружил устаревший positive mock CAS guard:
  ему недоставало обязательных DRAFT/group/integration bindings. Фикстура
  приведена к действующему контракту; добавлены три отрицательных проверки,
  production TypeScript guard не менялся. Модуль: 20 passed.
- Целевые проверки: 555 passed/один Windows symlink skip; отдельно 25 тестов
  общей команды passed. Наборы пересекаются, результаты не суммируются.
  Оба регрессионных теста изоляции БД сначала воспроизвели ошибку, затем прошли.
  Ruff, scoped format, pip check и синтаксис JS успешны.
- Первый итоговый прогон остановлен для подтверждённой правки фикстуры;
  его failed-отчёт сохранён, отдельный локальный PostgreSQL штатно остановлен.
  Новый полный прогон с изолированным PostgreSQL 17.6 выполняется; итог будет
  записан отдельно. Live MAX/Postiz/модели/LanguageTool здесь не проверяются.
  CI отсутствует; type checker не вводился. Старый долг форматирования
  (исходно 213 файлов) вынесен за явно заданную область нового formatter gate.
## 0.12.3 — 2026-11-01: независимые бюджеты загрузки MAX fixture и проверки DOM

- В отрицательных тестах channel readiness подставная страница однократно
  загружается до начала измерения классификации. Загрузка fixture получает
  5000 ms, проверка DOM сохраняет 150 ms и общий assertion меньше 2 секунд.
  По-прежнему требуются ровно один canonical GET, отсутствие отправок и
  неизменность чужого черновика. Production browser_runtime.py не менялся.
- Проверки: все 22 теста модуля прошли в чистом окружении; независимый review
  подтвердил сохранность положительных и HTTP-error navigate=True сценариев.
  Повторный GitHub CI выявил ровно один такой fixture timeout в Windows shard;
  полный Linux-набор, PostgreSQL, quality/Node и три других Windows shard прошли.
  Этот запуск не выдаётся за успешный полный CI. Для merge нужен новый полный прогон.
- Ограничения: исправление стабилизирует синтетическую проверку под нагрузкой,
  не меняет таймауты/права/повторы реальной публикации и не проверяет рабочую VM.
  Внешних действий и живых проверок Пикабу нет.

## 0.12.3 — 2026-11-01: исправления первого CI объединённой ветки

- Windows shard runner добавляет текущий каталог в Python import path перед
  pytest, как обычный python -m pytest. Namespace helpers доступны при прямом
  запуске scripts/ci_pytest_shard.py; алгоритм распределения, hashes, receipts
  и фактический pytest exit code сохранены. Новая регрессия использует только
  синтетический scripts/helper.py, без площадок, БД и runtime-учётных данных.
- В отрицательном UI-тесте fixture-публикации URL разбирается через URL и
  сравнивается по точным origin/pathname вместо substring-проверки. Реальный
  renderer не менялся, CodeQL suppression и ослабление правил не добавлялись.
- Проверки: все 24 shard/receipt теста и 134 Node mock tests прошли. Первый
  GitHub CI выявил ошибку collection на Windows и CodeQL high в тестовой
  проверке; эти результаты сохранены как неуспешные, а не заменены локальным
  passed. PostgreSQL и quality/Node jobs того запуска прошли. Для merge нужен
  свежий обязательный CI и CodeQL точного исправленного commit.
- Ограничения прежние: рабочий сервер не обновлялся; внешних публикаций и
  живых действий на Пикабу нет. Проверки выполняются на временных fixture-данных.

## 0.12.3 — 2026-11-01: объединение четырёх маршрутов с main

- Объединены разработка 0.12.2 и исправления безопасности/CI из main 0.11.10.
  Сохранены маршруты MAX/Telegram/VK, прежний код Пикабу, ограничения согласования,
  unknown/lease, защита путей конфигурации и обновлённые dependency lock-файлы.
- Версии pyproject.toml и __init__.py согласованы на 0.12.3. История обеих веток
  сохранена; отдельная Android-monitor ветка в это слияние не включается.
- Разрешены конфликты benchmark adapter и строгого соответствия image chunks;
  тестовые фикстуры сохраняют актуальные CAS controls и проверки обеих веток.
- Файловый API защищает новые VK browser profiles наравне с MAX/OpenCode:
  добавлены 14 синтетических проверок приватных namespace, symlink и импорта.
- CI Node runner проверяет также production build contract с его замороженной
  fixture; сборка Docker и внешние публикации этими mock-проверками не запускаются.
- Проверки объединённых исходников в новом изолированном venv с pins main:
  761 passed, 10 skipped в security/CI/benchmark/CAS/source-наборе;
  730 passed, 3 skipped, 1 deselected в Telegram/VK/supervisor-наборе.
  Пропуски относятся к Windows symlink/Linux cgroup и отсутствию тестовой
  PostgreSQL. Ruff, 55 dependency pins, pip check и wheel/sdist build прошли;
  все 134 Node mock tests прошли. Полный GitHub CI обязателен перед merge.
- Позднейшая живая приёмка Telegram 1 ноября подтвердила один пост с фото
  1400×1000 и подписью 450 символов после reload. Это отдельное browser evidence;
  API verified=false сохранён. В рамках слияния новых публикаций не выполняли.
- Ограничения: слияние не развёртывает релиз на рабочей VM и не переносит сессии,
  БД или токены. Серверная приёмка/TLS и общий контракт будущих изображений VK
  остаются отдельными задачами. Пикабу не включается, внешних действий нет.

## 0.12.2 — 2026-11-01: native Docker и изображение VK приняты в копии

- Полный Next прошёл webpack, TypeScript, page data, static generation,
  optimization и traces. Финальный образ 0.12.2-full-readiness-20261101-r4
  использует проверенные native Prisma/Nest/Next layers и новый origin guard;
  фактическое повторное использование всех трёх тяжёлых RUN подтверждено.
  Проверены 22 артефакта, восемь overlays и SHA шести изменённых source-файлов.
- Native frontend запускается readonly с сетью только lo, защищённый editorial
  route перенаправляет на auth. Dummy logout с пустым NOT_SECURED выдаёт Secure
  и HttpOnly; штатный SIGTERM проверен. Backend, БД, default CMD и публикации
  Docker-проверками не запускались; после них 0 контейнеров/volumes.
- Существующий пост VK с одной картинкой подтверждён стандартным read-only
  reconcile: два независимых чтения точных текста/автора/asset/Original,
  published и verified=true. Отдельное решение владельца для фактической
  картинки сохранено, original_policy_satisfied=false. Snapshot, первоначальный
  approval и одна попытка отправки неизменны; повторной публикации нет.
- Итоговый frozen-набор: 611 passed, 3 skipped, 2 deselected, 1 warning за
  450.24 с; исходники неизменны. Ruff и pip check прошли, Node contracts —
  89 passed. Native Linux-supervisor ранее принят: восемь сценариев и 29 тестов;
  его source SHA остался прежним. Полного нового прогона Пикабу/проекта нет.
- Версии pyproject/init и активных editable-метаданных согласованы на 0.12.2;
  старый игнорируемый кеш метаданных сохранён локально. Релизный набор формируется
  из чистого commit с AGENTS и полной историей CHANGELOG; отдельный manifest
  связывает source/артефакты с QA, Linux, Docker и live-readback evidence.
- Telegram: один текстовый пост доставлен и независимо прочитан в канале;
  изображения не проверялись, API verified-флаг не подменялся. Пикабу на паузе,
  его unknown сохранён. Все адресаты копии на паузе, send/mutation lease нет;
  финальные БД и журналы сохранены приватным backup.
- Ограничения: image имеет origin только локального стенда; другой public
  адрес требует пересборки. TLS transport, backend login/OAuth и полный стек
  с БД не принимались. VK live-профиль проверен на Windows; авторизация на VM
  не переносилась. Рабочий сервер и исходный checkout не обновлялись.

## 0.12.2 — 2026-11-01: связь экранного превью с точным оригиналом VK

- Read-only проверка нативного Original в профиле обработчика подтвердила
  точные SHA, размер и crop уже согласованного владельцем файла. Просмотрщик
  при этом загружает уменьшенное превью; прежнее дополнительное требование
  одинаковых natural dimensions безопасно останавливало подтверждение.
- Только для отдельно принятой фактической картинки проверяется наблюдённый
  responsive-вариант того же URL: единственное различие — один canonical cs,
  без повторных query keys, смены адреса, crop, увеличения или нарушения
  пропорций. Это проверка экранного представления, не перцептивное сравнение
  и не допуск изменения оригинала: его SHA/размер/crop проверяются точно.
  Обычная медиаполитика, snapshot и исходное согласование не меняются.
- 66 pure/unit проверок, включая 19 новых вариантов, и один browser case с
  двумя readback прошли. Ruff, diff check и независимый review без новых
  блокеров. Сохранённые данные настоящего просмотрщика также прошли helper.
  Новый общий frozen-прогон выполняется отдельно; прежние 591 passed
  сохранены для предыдущей версии исходников.
- Реальный probe сделал один GET Original, не менял журнал/БД и закрыл профиль.
  Новых публикаций нет; сверка существующего поста ещё выполняется. Пикабу
  остановлен, рабочий сервер не изменялся.

## 0.12.2 — 2026-11-01: нативная ссылка VK без собственного layout box

- Read-only probe в штатном профиле подтвердил один native photo anchor
  размером 0×0 с одним видимым IMG. Прежняя проверка безопасно оставляла
  существующую отправку unknown до чтения оригинала; повторного Publish не было.
- Только для post допускается наблюдённая inline-ссылка «Фотография» без
  собственного box: ровно один непосредственный IMG, без дополнительных узлов,
  текста, opacity, transform или clip. Прежние проверки видимости/предков,
  containment, ID, caption, автора и оригинального файла сохраняются.
  Upload и preview этим вариантом не пользуются; исходная медиаполитика,
  options, snapshot, согласование и sealed upload не меняются.
- 14 native положительных/отрицательных проверок прошли; Ruff и diff check
  прошли. Новый общий frozen-прогон выполняется отдельно. Предыдущие 577 passed
  относятся к исходникам до этой правки и сохранены без подмены.
- Probe не менял журнал, БД или содержимое сайта; профиль закрыт. Сверка
  существующего поста ещё не принята; Docker/Next проверяется отдельно.
  Пикабу и рабочий сервер не затронуты.

## 0.12.2 — 2026-11-01: точная сверка VK и исправление native Next recipe

- Image caption VK проверяет наблюдённый native DOM и сокращённые подписи
  ссылок через точный адрес штатного away redirect. Произвольные названия,
  скрытые вставки и другой URL не принимаются; прежний текстовый preset не меняется.
- Отдельное принятие владельцем фактической картинки существующего поста
  хранится как Audit с source/actual SHA, размерами, crop box и точным approval.
  Только read-only reconcile использует это решение; проверяет его до/после
  worker и в финальной locked transaction. Отзыв, замена согласования и
  изменение sealed журнала блокируют подтверждение. Обычная медиаполитика
  без crop, исходные snapshot/upload и запрет повторной отправки сохраняются.
  Special evidence явно содержит original_policy_satisfied=false.
- После полной upstream source-проверки Next получает минимальную настройку
  serverExternalPackages для isomorphic-dompurify: его jsdom читает собственный
  штатный CSS с диска. Библиотека, sanitizer, типизация и минимизация не подменяются.
- Cookie mode production recipe выводится из canonical origin: HTTPS требует
  пустой NOT_SECURED, HTTP допустим только на literal loopback. Противоречивый
  или отсутствующий аргумент прямой Docker-сборки отклоняется. Финальная
  настройка выполняется после Next; адрес конкретного образа остаётся compile-time.
- Проверки: 47 pure/SQLite/protocol и 10 браузерных read-only сценариев VK passed;
  независимый review не оставил новых блокеров. Node build/UI contracts —
  89 passed. Общая frozen-регрессия и полный Docker image ещё проверяются;
  эти локальные результаты не объявляются живой приёмкой.
- Текстовый тест Telegram дополнительно независимо прочитан в Telegram Web:
  точный текст, жирный заголовок и время совпадают с API receipt. Исторический
  API verified-флаг не изменён; изображения Telegram не проверялись. Пикабу
  остановлен, рабочий сервер и исходный checkout не изменялись.

## 0.12.2 — 2026-11-01: итоговая frozen-регрессия VK

- Замороженный текущий набор VK, supervisor и configuration: 476 passed,
  3 skipped, 1 deselected, 1 warning за 464.51 с. Исполняемые файлы не менялись
  во время проверки. Ruff выбранных модулей/тестов и pip check прошли.
- Пропуски: один Windows symlink без привилегии и две native Linux cgroup/setsid
  проверки; Linux-supervisor ранее отдельно принят на настоящем Linux/Chromium.
  Один VK fixture-case с именем профиля Пикабу исключён по текущей паузе.
  Warning — deprecation внешнего Starlette TestClient, не отказ доставки.
- Это профильная регрессия, не новый полный прогон всего проекта. Пикабу не
  проверялся. Подготовлены локальные evidence и конфигурация image preset VK,
  прочие адресаты и прежние отправки сохранены. Реальный image Publish на момент
  этой записи ещё не выполнялся; Docker/Next продолжает отдельную сборку.

## 0.12.2 — 2026-11-01: отдельный контракт одиночного изображения VK

- Добавлен выключенный по умолчанию personal-image-v1 для своей личной стены:
  ровно один PNG/JPEG, явная политика сравнения и локальное evidence пяти
  наблюдённых областей UI с SHA полного DOM-контракта. Прежний personal-text-v1
  по-прежнему не принимает media; изображения не заменяются текстовой отправкой.
- Одни замороженные bytes проходят проверку SHA/формата и декодирование.
  Pixel identity учитывает ориентацию и цветовые metadata; повреждённые PNG,
  неподдержанные EXIF/HDR и некорректные metadata дают безопасный отказ.
  Для штатного пережатия отдельный native-asset-lineage-v1 честно сохраняет
  разные source/derivative SHA, требует исходные размеры и отсутствие crop.
- Durable upload связывает request, owner, source, snapshot и native photo ID.
  Preview проверяется по тому же CDN URL/bytes, двум наблюдённым IMG и transform.
  После одного Publish две загрузки стены проверяют caption, автора, photo ID
  внутри нужного attachment и оригинал из native viewer. Лишние/чужие вложения,
  другой размер и неверная связь asset/image блокируют подтверждение.
- Для неизвестного image-результата без ID добавлен только read-only discovery:
  sealed upload и один click-intent, уникальный exact post и прежние два полных
  readback до записи ID. Ожидание гидратации ограничено; смена sealed журнала
  не перезаписывается при успехе или ошибке. Известный ID не заменяется другим.
- Независимый review закрыл найденные замечания. До последнего дополнения
  новый набор дал 94 passed; после него 6 профильных проверок passed. Общая
  frozen-регрессия текущего кода идёт отдельно; эти числа не суммируются.
  Живой image Publish ещё не выполнялся. Пикабу и рабочий сервер не затронуты.

## 0.12.2 — 2026-11-01: согласованное наблюдение VK image UI

- С согласия владельца проверены нативные загрузка исходной схемы и предпросмотр
  точного текста. Зафиксированы реальный file input, upload photo ID, две
  картинки одного preview attachment, одинаковый CDN URL и native redirect
  ссылок. Photo ID в preview отсутствует; его доказательство не подменяется.
- Редактор закрыт без сохранения, Publish не нажат. Снимки, полный DOM,
  согласование и backup БД/конфигурации копии сохранены только локально в data.
  Все адресаты на паузе, активных send/mutation lease нет; прежний unknown
  и Пикабу не менялись. Рабочий сервер и исходный checkout не обновлялись.
- Это UI-наблюдение для доработки контракта, не живая приёмка обработчика.
  Полная Docker/Next сборка и публикация изображения VK ещё не приняты.

## 0.12.2 — 2026-11-01: локальная проверка доказательств VK media

- Doctor для personal-image-v1 проверяет полный DOM-контракт и целостность
  локального evidence через require_contract. Один media-флаг больше не даёт
  положительную локальную готовность; ошибки evidence выводятся безопасным
  кодом без пути, адресата и приватных деталей. Image preset ограничен своей
  личной стеной, как и прежний текстовый preset.
- Пять VK-only тестов прошли: отсутствующее/невалидное evidence, безопасный
  отчёт об успехе, запрет другого адресата. Browser, сеть, БД и Пикабу в этих
  тестах не использовались. Это проверка локальных предпосылок, не доставки.

## 0.12.2 — 2026-11-01: указатель на актуальную приёмку

- README и инструкция 0.12.1 связывают текущий протокол полной приёмки 0.12.2
  с сохранёнными историческими результатами. Явно отражены принятый native
  Linux-supervisor, незавершённые Docker/Next и VK media, остановка тестов Пикабу.
- Проверены относительные Markdown-ссылки и git diff --check. Это правка
  документации; новых внешних публикаций и изменений рабочего сервера нет.

## 0.12.2 — 2026-11-01: native-приёмка Linux-supervisor

- На отдельном Ubuntu 24.04.5 / WSL2 Linux 6.6.87 выполнены все 8 native
  сценариев: normal orphan/fork/setsid, timeout, blocked stdin, две UTF-8 pipes,
  held pipes, SIGINT, handled SIGTERM и реальный Chromium. Во всех случаях
  private cgroup и записанные PID/starttime очищены, отдельный sentinel сохранён.
- Chromium 153.0.8010.12 запускался non-root с sandbox; отсутствие внешней сети
  проверено фактическими interfaces=lo и network namespace до/после сценариев.
  Отказ без Delegate прошёл до Popen: 0 запусков дочернего процесса.
- Существующий модуль supervisor прошёл на Linux: 29 passed; Windows: 27 passed,
  2 Linux skipped. Исправлена только fixture nonzero-exit: она теперь читает
  stdin перед завершением, как требует протокол worker. Exit=7/stderr assertions
  и runtime-supervisor не изменены. Первоначальные collection/dependency и
  fixture-race отчёты сохранены, результаты не подменялись.
- SHA supervisor остаётся прежним. Изолированные тестовые службы, Chromium и
  их cgroup завершены; аккаунты, БД, публикации и production VM не использовались.
  Docker/Next и изображение VK на этом этапе ещё не приняты; Пикабу остановлен.

## 0.12.2 — 2026-11-01: отдельный Linux-стенд для полной приёмки

- По новому поручению подготовлен отдельный Ubuntu 24.04.5 WSL2 runtime с
  собственным ext4-хранилищем, systemd и non-root пользователем. Официальный
  Ubuntu Base проверен по SHA256 каталога Canonical; исходники перенесены
  из проверенного архива 0.12.1 без credentials, cookies, БД и профилей.
- В новой distro выключены Windows automount и interop. Default distro,
  Docker Desktop и общие настройки WSL сохранены. Рабочий сервер и исходный
  checkout не изменялись; все адресаты прежней копии на паузе, активных send
  или mutation lease нет, прежний unknown сохраняется.
- Подготовлен отдельный native harness с Delegate/PrivateNetwork, PID/starttime
  и sentinel-проверками. Его 14 локальных guard-проверок и Ruff прошли;
  native supervisor и Docker/Next build на этом этапе ещё не приняты.
- Установлены изолированные Python/Playwright/Chromium зависимости. Реальная
  публикация изображения VK ещё требует точного согласования и приёмки.
  По последнему поручению владельца тесты Пикабу остановлены полностью:
  его код, конфигурация, профиль, история и неизвестный исход не менялись.
- Версия согласованно изменена в pyproject.toml и __init__.py. Это начало
  следующего набора изменений, не заявление о завершённой живой интеграции.

## 0.12.1 — 2026-11-01: финальная проверка релиза четырёх маршрутов

- Полный frozen QA: 6018 passed, 1 failed, 8 skipped, 2 warnings, 3562.04 с;
  550 файлов, исполняемый код не менялся. Единственный failed — положительный
  fixture-тест author tracking VK: ACTION_AUTHORIZATION_EXPIRED до открытия
  редактора, Publish-intent=0, без external_id. Секундная защита не ослаблялась.
- Тот же тест и соседние строгие проверки ссылок, автора, паузы и медленной
  авторизации отдельно прошли на неизменном коде: 15 passed, 1 warning, 11.25 с.
  Итог принимается как полный прогон плюс перепроверка, 6019 уникальных passed;
  исходный полный failed-отчёт, журнал и hashes сохранены. Это не один чистый
  полный прогон. Обе реальные PostgreSQL sender/recovery проверки прошли.
- Пропущены четыре Windows symlink и четыре native Linux проверки. Отдельные
  наборы: 259 VK passed; 81 Node UI/build contract passed; Ruff, pip check,
  PowerShell/Bash syntax, установщики и локальный doctor прошли. Partial semantic
  TS/Nest/React дал 0 diagnostics, совпали 13 upstream pins; наборы не суммируются.
- README и эксплуатационная инструкция приведены к итоговой приёмке, содержат
  безопасную установку, отдельные dev/UI зависимости, границы нового supervisor,
  recovery и честные статусы доставки. Версия согласована в pyproject и __init__.
  Source ZIP, wheel и sdist проверяются по этому commit отдельным отчётом
  release-verification.json; приватные runtime, credentials и profiles исключены.
- Живая приёмка: Telegram опубликован и отдельно прочитан в канале; API receipt
  сохраняет verified=false. VK подтверждён штатным read-only reconciler после
  двух reload, attempts=1/Publish=1. Пикабу создал один тест, затем площадка
  удалила его как «Флуд»: current unknown/пауза, повтора не было. MAX сохраняет
  прежний transport без новой живой отправки. Все адресаты копии на паузе.
- Ограничения: новый Docker/Next image не собран и не запущен — daemon недоступен;
  native Linux supervisor на Windows не проверен; media VK/Пикабу остаётся закрытым
  до отдельной живой приёмки. Рабочий сервер и исходный checkout не изменялись.

## 0.12.1 — 2026-11-01: подтверждение существующего поста VK без новой отправки

- Все 259 профильных тестов VK прошли (включая 12 новых), 250.78 с; Ruff,
  diff check и независимый review — без блокирующих замечаний.
- Исправленный штатный read-only reconciler дважды загрузил стену и подтвердил
  существующий пост: published/verified=true, точный текст, автор и отсутствие
  изображения. Сохранены attempts=1 и Publish-intent=1; новых approvals, uploads,
  Publish и внешних изменений при сверке — 0. Остальные отправки не изменены.
  Все четыре адресата после сверки остаются на паузе.
- Пикабу остаётся unknown после удаления площадкой; его не отправляли и не
  сверяли повторно. Telegram отдельно подтверждён в канале, его API receipt
  сохраняет verified=false. MAX сохраняет прежний transport без новой отправки.
- Начат новый полный frozen QA по 550 файлам в отдельной PostgreSQL test DB;
  окончательные counts и архивы этого набора будут записаны отдельно.
  Рабочий сервер, исходный checkout и его runtime этим набором не изменялись.

## 0.12.1 — 2026-11-01: ожидание загрузки опубликованной записи VK

- После чистого frozen QA (6007 passed, 8 skipped, 2 warnings) в согласованное
  время 09:26 МСК выполнен один Publish VK. Запись с точным текстом без изображения
  отдельно видна в браузере; отправка возвращена на паузу. Автоматический readback
  первоначально сохранил unknown, не повторяя Publish.
- Read-only диагностика воспроизвела причину: готовая шапка и CTA появляются при
  нуле постов, примерно через секунду загружается ровно одна точная запись.
  На каждой из двух reload добавлено ограниченное ожидание global exact matches.
  Неверный ID и дубли блокируются сразу; аккаунт проверяется каждый poll.
  Затем заново выполняются прежние полные text/author/link/media и before/after
  проверки. Ожидание не заменяет доказательство и не создаёт новую отправку.
- Новые 12 read-only регрессий прошли за 18.20 с, Ruff и независимый review —
  без блокирующих замечаний. Весь набор VK и новый полный QA этого исправления
  на данном этапе ещё проверяются; прежний clean QA относится к старым hashes.
- Уточнена область нового Job/cgroup и generation fencing: VK/Пикабу; MAX
  сохраняет прежний transport. Инструкция явно фиксирует удаление теста Пикабу
  с причиной «Флуд», текущий unknown/паузу и отсутствие повтора; README отделяет
  историческую приёмку 0.12.0 от текущей 0.12.1. Указаны Browser-флаги установки
  Python-зависимостей, отдельно от самого Chrome.
- В focused test runner добавлена проверка native tags Пикабу; новые VK-тесты
  включаются существующим glob. PowerShell parse и diff check прошли.
  Рабочий сервер не изменялся; финальный архив ещё не собран.

## 0.12.1 — 2026-11-01: исправления по результатам первой живой приёмки

- В согласованном проходе 08:00 МСК Telegram принял единственный пост; точный
  текст и настоящее жирное начертание отдельно прочитаны в канале. Bot API
  receipt сохраняет verified=false, независимое наблюдение не подменяет этот флаг.
- Пикабу создал единственную запись с точным текстом и авторскими тегами,
  автоматически добавив форматный «Текст». Введён отдельный versioned readback
  contract: exact declared tags либо exact declared + один «Текст» только для
  media=[]; остальные лишние/пропущенные/повторные теги запрещены. Declared и
  effective hashes проверяются адаптером отдельно, snapshot/approval/intent не
  переписываются. Официальное описание: https://help.pikabu.ru/article/39889.
  70 проверок, Ruff и независимый review прошли.
- Позднее Пикабу удалил тестовую запись с причиной «Флуд». Исторический HTML
  и первый exact capture сохранены приватно; текущая read-only сверка получила
  недоступную страницу, Dispatch остаётся unknown и на паузе. Новый пост,
  повтор Publish, изменение текста и обход модерации не выполнялись.
- VK остановился до Publish: фоновая CTA обновляется при открытой форме.
  Теперь только эта неактивная кнопка исключается из mutation stamp при одной
  видимой форме. Аккаунт, URL, сама форма, текст, настройки и deadline сохраняют
  проверки; до открытия формы CTA по-прежнему обязательна. Три регрессии прошли,
  реальная защищённая подготовка exact текста/Story=false прошла без Publish.
- Новые VK journals сохраняют startup worker SHA и последний action intent.
  Для одного старого запроса отдельно проверены frozen 548 файлов, валидный
  монотонный Publish-intent=0, закрытый worker, точные SQL fences и две загрузки
  стены. Он завершён как failed/NOT_SENT_PROVEN с аудитом и сохранением старого
  approval/journal/request; это не автоматическое разрешение повторной отправки.
  35 частных unit/SQLite проверок и независимый review прошли.
- Прежний полный QA: 5972 passed, 1 ресурсный timeout до первого Create-click,
  8 skipped, 2 warnings. На тех же 548 файлах отдельно прошли 9 исходных
  negative/deadline/pause проверок; полный запуск не переименован в чистый.
  После описанных исправлений требуется новый полный QA текущих исходников.
  Все адресаты на паузе, рабочий сервер и исходный checkout не менялись.

## 0.12.1 — 2026-11-01: ожидание native SPA и поиск кандидата VK

- Исправлены переходы после открытия редактора, перед обязательным «Далее»
  личной стены и после Story toggle: ограниченные read-only ожидания готовности
  не заменяют последующие context/metadata/DOM проверки и fresh authorization.
- На настоящей стене обнаружены старые записи с другим rich HTML, которые
  блокировали поиск нового поста. Для известных renderer v1/v2 добавлен только
  консервативный предварительный отбор по подпоследовательности символов raw DOM.
  Скрытые/вставленные данные не исключают возможное совпадение: такой кандидат
  по-прежнему проходит строгий renderer, exact text и независимый readback.
  Другие контракты не меняются; слишком большой raw текст блокируется.
- 9 regression случаев SPA/pause и 14 history/filter случаев прошли локально.
  Настоящая форма VK прошла защищённую подготовку с точным текстом, Story=false,
  0 images/Publish/upload и 7 read-only SELECT 1 callbacks. Это fixture authority,
  а не проверка реального Dispatch/lease или доставки; возможен native autosave.
- Первый общий QA остановлен до завершения ради этих исправлений и не считается
  успешным frozen-прогоном. Полный актуальный VK и новый общий QA выполняются
  после фиксации исходников. Рабочий сервер и внешние публикации не затронуты.

## 0.12.1 — 2026-11-01: подготовка согласованной живой приёмки в копии

- После проверки отсутствия variants/approvals/dispatches и mutation owners
  сохранена приватная копия конфигурации. Только в изолированном runtime
  включены три согласованных текстовых адресата; MAX и фоновые задачи выключены.
  DOM-флаги VK/Пикабу основаны на проверке реальных форм; media остаётся закрыто.
- Подготовлены ровно три авторских варианта с согласованными текстом и posting
  metadata. Все три прошли локальный preflight, адресаты остаются на паузе.
  Создано 0 approvals, внешних публикаций и uploads не было.
- Владелец отдельно разрешил агенту выбрать точную будущую дату 1 ноября до
  10:00 МСК после успешной проверки кода. Сама дата и доставка на этом этапе
  ещё не назначены; общий frozen QA продолжается. Токены, профили и полный
  протокол остаются только в игнорируемых файлах копии. Рабочий сервер не менялся.

## 0.12.1 — 2026-11-01: recovery, управление версиями и эксплуатационные команды

- Expired sending переходит в unknown с очищенным owner и аудитом; read-only
  reconcile работает при общей паузе. Поздний ответ сохраняет только evidence/ID,
  не повышая unknown до published. Живые leases и чужие owners не сбрасываются.
- Добавлен последний cheap SQL fence в новой session после quality. Проверяются
  текущие config/app/binding/approval/пауза/lease; медиа и модели повторно не
  вызываются. Старый core при config/credential rotation останавливается до
  claim/cancel, сохраняя новые approvals. Browser parent/child связывает закрытое
  runtime generation; child держит один authority core и свежие SQL sessions.
- Панель больше не загружает сотню полных длинных bodies одним ответом:
  fixed страницы по 50, фильтр unresolved, точный read-only details с полным
  текстом/media/sources/metadata. До загрузки exact версии approval недоступен.
  CLI получил details и локальный doctor без БД/сети/автосогласования.
- Добавлены безопасные установщики новой копии; legacy compose-команды
  блокируются isolation marker до обращения к Docker. Новый fresh recipe
  использует pinned official OCI, текущие MAX/guard/editorial sources и полные
  backend/orchestrator/frontend builds. Docker/Buildx remote overrides и
  перезапись существующего tag запрещены; runtime deployment не выполняется.
- Проверки отдельных наборов: recovery/Hub/routes 85 passed, authority/recovery
  35 passed; route details/API/evidence 42 passed; doctor 14 passed; installers
  4 passed; UI/strict TS 72 passed и production-build contracts 9 passed.
  Наборы пересекаются и не суммируются. Отдельно реальные TS/Nest/React types
  дали 0 diagnostics; совпали 13 upstream source pins.
- Ограничения: Docker daemon недоступен, полный Next/image build и новый
  стек не запускались. Живая отправка и общий frozen QA фиксируются отдельно.
  Рабочий сервер, исходный checkout, БД и история не менялись.

## 0.12.1 — 2026-11-01: браузерные действия и совместимость текущего VK

- В Пикабу воспроизведён старый разрыв: pause во время последнего DOM guard
  позволяла один fixture Publish. Теперь после длительных проверок выполняются
  fresh SQL, атомарный DOM/context/focus snapshot и native действие в общем
  окне не более секунды. VK использует тот же принцип, без дополнительных
  locator RPC после расчёта remaining timeout. Snapshot охватывает context
  между одинаковыми atomic captures; нестроковые error codes санитизируются.
- VK ждёт hydrated account href и поздний SPA editor. Собственный login,
  перенаправленный площадкой в feed, один раз возвращается на проверенную
  личную стену; чужой аккаунт не перенаправляется и не принимается.
- Добавлен opt-in personal-text-v1 с полным DOM-контрактом. Новый renderer
  vk-native-text-v2 поддерживает наблюдённые native inline/flow-root wrappers
  и spacing BR, сохраняя прежний v1. Сверяется полный логический текст DOM,
  а не обещание отсутствия стандартного сворачивания preview.
- Реальная форма VK показала pointer-events:none у input Story: отправитель
  нажимает проверенную native label без force/JS click и подтверждает false.
  Пресет явно текстовый, media-флаг не разрешает изображения. Пикабу inspect
  сообщает безопасные blank/structure/pending-tag признаки; неизвестный исход
  сохраняет только разрешённый failure_code, без private exception text.
- Проверки на этапах: VK 198 passed перед последними native-адаптациями;
  Pikabu 188 passed плюс отдельные 71 protocol/runtime cases; реальные owner
  DOM и точный согласованный Pika текст/три тега прошли offline final guard
  с 0 Publish/upload. VK online preparation после адаптации прошла exact text,
  Story=false и final guard с 0 Publish/upload; тестовый черновик закрыт.
  Окончательный общий QA текущих исходников выполняется отдельно.
- Ограничения: окно SQL→browser ограничено, но не атомарно между системами.
  Ни fixture, ни подготовленный черновик не являются доказательством доставки;
  media и завершающий перенос Пикабу сохраняют прежние ограничения.

## 0.12.1 — 2026-11-01: завершение собственного дерева browser worker

- Новый supervisor назначает Windows Job до передачи stdin и закрывает только
  собственное дерево при timeout/interrupt/выходе. Ошибки не содержат stdin,
  stdout или credentials. Browser callers VK/Пикабу используют его; прежний
  MAX transport не переносился на этот helper.
- На Linux простого killpg недостаточно: Playwright запускает Chromium с
  detached process group. Используется отдельная приватная делегированная
  cgroup v2 и cgroup.kill, fail-closed до stdin при отсутствии предпосылок.
  В копии source service unit содержит Delegate=yes; VM не изменяется.
- Проверки: Windows actual nested Job/потомок/посторонний sentinel/stdio и
  cgroup fixtures — 27 passed, 2 честных Linux skips; Ruff passed. Зависший
  приватный clone-probe отдельно отмечен aborted, не выдан за PASS. Его
  подтверждённое собственное дерево завершено без действий над чужими процессами.
- Ограничения: реальный Linux kernel cleanup здесь не исполнялся; doctor
  сообщает read-only hints, не факт создания cgroup. Нужны Linux 5.14+, cgroup
  v2 и delegation. Новый supervisor не разрешает повтор неизвестной отправки.

## 0.12.1 — 2026-11-01: подготовка эксплуатационных исправлений в копии

- На реальном профиле VK воспроизведена гонка готовности: account header
  доступен через 2,94 с, кнопка создания поста появляется через 5,73 с.
  Добавлено ограниченное ожидание редактора и раздельная диагностика доступного
  редактора и незавершённого DOM-контракта; inspect ничего не заполняет.
- Перед native действиями VK дорогостоящие проверки завершаются до свежей
  проверки полномочий. Затем состояние формы захватывается одним read-only
  DOM вызовом и сравнивается с проверенным снимком; callback и native action
  ограничены общим секундным окном. Утрата полномочий или изменение снимка
  блокируют действие. Это не атомарная транзакция между БД и сайтом.
- Проверки на этом этапе: независимый аудит и реальная read-only диагностика
  VK без внешних публикаций; regression, полная приёмка и сборка новой версии
  выполняются отдельно. Версия согласована в pyproject и package __init__.
- Ограничения: рабочий сервер не меняется, адресаты копии остаются выключены
  и на паузе. Прежние разрешённые даты внешних тестов истекли; live delivery
  этой записью не заявляется. Остальные эксплуатационные исправления и их
  проверки будут зафиксированы отдельными новыми записями.

## 0.12.0 — 2026-10-31: итоговая приёмка четырёх маршрутов в отдельной копии

- Реализованы Telegram Bot API, личная стена VK через собственный browser
  transport и полностью автоматический браузерный маршрут Пикабу. Сохранены
  прежний MAX, exact согласование версии/даты/адресата, durable claims,
  mutation lease, история и запрет повторения неизвестного результата.
  Добавлены изолированный CLI, авторский ввод, owner API и управление в Postiz.
- Финальный frozen Python QA: **5781 passed, 6 skipped, 4 warnings**,
  2458,82 с, собственная PostgreSQL test DB и четыре pytest worker. Все 530
  файлов сопоставлены до/после; исполняемых изменений во время прогона нет.
  Четыре skip вызваны недоступной Windows symlink privilege, два — Linux pipe
  selector; warnings относятся к deprecation Starlette/httpx TestClient.
- После UI-only исправления inspect отдельно прошли **67 Node/UI проверок**
  со strict semantic TypeScript. Python и конфигурация побайтно совпадают с
  полным QA. Ruff, pip check и diff check прошли; прежние неуспешные прогоны
  сохранены и не названы успешными. Дополнительные наборы не суммируются.
- В процессе общей проверки исправлены прежний benchmark-конструктор
  GatewayTranslator (segment/config identity), устаревшая CAS fixture и
  механические замечания Ruff. Production quality/approval guards не ослаблены;
  Windows rename исправлен отдельно с проверкой отсутствия повторных запросов.
- Default PowerShell startup проверен: только состояние, без worker. В собственной
  runtime БД четыре выключенных адресата на паузе, ноль Variant/Approval/Dispatch
  и mutation leases. Чистая распаковка smoke source ZIP прошла init/status без
  сети, обращений к исходному checkout и записей вне новой копии. В runbook
  добавлена установка окружения Python 3.12 после распаковки.
- Smoke-упаковка текущего Python-кода сохранила все 530 исходных файлов в sdist
  и 89 runtime-модулей в wheel; CRC, manifest hashes и проверка фактических
  локальных секретов/DSN прошли без совпадений. Финальные dist собираются из
  зафиксированных исходников после этой записи с отдельными SHA256 и проверкой.
- Живые границы: созданы бот и закрытый Telegram-канал, проверено право доступа;
  VK наблюдался только во встроенном браузере, вход отдельного отправителя не
  подтверждён; Пикабу прошёл реальный offline editor-контракт. Внешних текстовых
  постов не было: требуется согласование владельца. Media новых браузерных
  маршрутов остаётся закрытым; Docker daemon недоступен, живой стек Postiz
  копии не запускался. Рабочий сервер и исходный checkout не изменялись.

## 0.12.0 — 2026-10-31: доступ к площадке отделён от подтверждения доставки в UI

- Панель принимает явный `access_only` с `fixture=false` как результат
  настоящей проверки доступа, даже когда `live_verified=false` обозначает
  отсутствие проверки доставки. Telegram inspect больше не показывает ложное
  сообщение о неподтверждённом сетевом соединении при подтверждённом праве.
- Отдельные подписи показывают доступ и право публикации либо отсутствие
  подтверждённого права; каждая сохраняет указание, что доставка не проверена.
  Fixture имеет приоритетную локальную подпись. Неизвестные типы, неполные
  данные и противоречивые publish/can_publish остаются нейтральным результатом.
- Проверки: полный Node/UI набор со strict semantic TypeScript — 67 passed,
  без ошибок и пропусков. Добавлены четыре проверки access-only/legacy/fixture
  и некорректных данных, включая реальный обработчик `EditorialPanel` с
  fetch-stub и только inspect плюс read-only refresh. Лог сохранён локально
  в игнорируемом `.test-state/inspect-ui-node.log`.
- Ограничения: это UI-only изменение с локальными ответами fixtures;
  внешних отправок нет. Python, config и MANIFEST этим набором не менялись;
  результат отдельного frozen Python QA не подменяется результатом Node.

## 0.12.0 — 2026-10-31: точность описания отдельных профилей и offline-проверки

- В runbook личный VK через `vk_browser` указан основным выбранным маршрутом,
  а API сообщества — отдельным вариантом. Авторизация встроенного браузера
  явно отделена от ещё не подтверждённого входа в профиль отправителя копии.
- Уточнена offline-проверка Пикабу: storage state собственного persistent
  профиля передавался ephemeral context только в памяти; его страницы оставались
  `about:blank`. Файлов cookies/storage и вывода их содержимого не было.
- Проверки: независимый read-only аудит документов и сопоставление с сохранёнными
  приватными доказательствами; `git diff --check`. Исполняемые файлы не менялись,
  полный frozen QA продолжается; эти уточнения не подтверждают живую доставку.

## 0.12.0 — 2026-10-31: пример VK для выбранной личной страницы

- В основном примере четырёх платформ `vk_test` использует `vk_browser`,
  согласно выбору владельца. API сообщества остаётся отдельным вариантом,
  а не выдаётся за поддержку личной страницы новым VK ID token.
- Пример остаётся выключенным; текстовый DOM-контракт и media-контракт false,
  профиль браузера принадлежит копии. При инициализации ничего не отправляется.
- Проверки: publishing schema и выключенное состояние всех четырёх примеров
  подтверждены. Полный QA и повторная проверка переносимого запуска текущего
  архива выполняются отдельно. Живая доставка этой правкой не подтверждается;
  локальная конфигурация уже подготовленной копии и рабочий сервер не менялись.

## 0.12.0 — 2026-10-31: ограниченный повтор Windows-коммита локальных отчётов

- После трёх WinError 5 при атомарной записи в двух прежних benchmark-модулях
  добавлен общий `report_files.replace_report_file`. Он повторяет только
  замену уже записанного и fsync-нутого временного файла на Windows для
  WinError 5/32/33: бюджет 1 секунда, интервал до 50 мс, не более 21 попытки.
  Deadline повторно проверяется после ожидания до следующей замены.
- JSON, timestamp, исходники и результаты проверок не формируются заново при
  повторе rename. Helper не меняет ACL, не удаляет файлы и не повторяет модели,
  HTTP или LanguageTool. Остальные ошибки и ОС завершаются сразу; при исчерпании
  бюджета прежний отчёт и временный файл сохраняются с исходной ошибкой.
- Интеграция ограничена двумя вызовами после существующего fsync:
  `benchmark_cascade.Report.save` и `check_article_benchmark.save_report`.
  Права, input-history gates, hashes, durable claims и unknown/no-replay
  поведение не ослаблены; маршруты публикации этим исправлением не менялись.
- Проверки: helper и оба benchmark-набора с complex cascade — 90 passed;
  Ruff и `git diff --check` — passed. Проверены два временных отказа с одним
  атомарным коммитом тех же bytes, ограниченный постоянный отказ, просроченное
  пробуждение, fail-fast и один LT/model вызов после post-response rename
  retries. Неизвестный LT при незаписанном результате не вызывается заново.
- Ограничения: это локальная I/O-устойчивость, не исправление прав каталога и
  не подтверждение причины блокировки. Исходные неуспешные full-run результаты
  сохраняются; новый полный frozen-прогон фиксируется отдельно. Сохранённые
  benchmark-отчёты остаются привязанными к исходным code/input hashes, без
  автоматической миграции или переписывания прежней истории.

## 0.12.0 — 2026-10-31: полнота исходного sdist после проверки упаковки

- Свежая сборка выявила семь файлов, сохранённых в прямом source ZIP,
  но отсутствовавших в sdist. В `MANIFEST.in` явно добавлены `.gitignore`,
  Rust-исходник и patch Candle с `deployment/translation/requirements.txt`,
  JSON fixtures тестов и PowerShell mocks рабочей станции. Runtime, бинарные
  файлы, node_modules и локальные env-файлы дополнительно не включались.
- В игнорируемом `data/final-packaging-smoke/fixed` собраны wheel, sdist и
  прямой source ZIP. Все 528 выбранных исходных файлов ZIP присутствуют
  побайтно в sdist; пропуски и расхождения — ноль. Wheel содержит все 88
  текущих Python-модулей, версию 0.12.0 и `platform-agent` entrypoint.
  CSS, схемы, примеры config, новые документы, `AGENTS.md` и история сохранены.
- Проверены CRC/manifest hashes, совпадение исходников, отсутствие приватных
  runtime-путей и совпадений с фактическими секретами собственной `.env.local`,
  включая разобранные/декодированные пароли DSN: все соответствующие счётчики
  равны нулю. Значения секретов не выводились и не записывались в отчёт.
- Ограничения: это smoke упаковки, а не финальные dist или успешный общий QA.
  Изменились метаданные `MANIFEST.in` и документация; полного совпадения всех
  source hashes с предыдущим frozen-срезом этим набором не заявляется.
  Исполняемая Python/TypeScript логика не менялась; финальная приёмка и архивы
  оформляются после отдельного итогового прогона и документирования результатов.

## 0.12.0 — 2026-10-31: фактический offline-контракт редактора Пикабу

- Read-only/offline приёмка обнаружила реальную структуру абзацев: точные
  `node-wrapper-view__host[data-node-view-wrapper]` → content → paragraph.
  Она принимается атомарным mapper вместе с проверенным пустым не редактируемым
  drag handle SVG/use; произвольные DIV/SVG, дополнительные текст и изображения
  не допускаются. Пробелы, внутренние пустые абзацы и обычные BR сохраняются.
- Ровно один конечный pristine wrapped P с ProseMirror-trailingBreak учитывается
  как editor affordance, остальные пустые абзацы сохраняются. Неоднозначный
  перевод строки в конце утверждённого тела отклоняется заранее кодом
  `PIKABU_TRAILING_LINEBREAK_UNSUPPORTED`; текст не обрезается и не подменяется.
  Публичная сверка не получает послабления для этого editor affordance.
- Ввод использует native focus без Range/framework API. Перед каждой клавишей
  снова проверяются разрешение, точный `/add`, аккаунт, active editor и
  collapsed selection внутри него. Чужая страница, потеря фокуса/selection,
  скрытый/обрезанный блок или изображение, неизвестный порядок блоков и
  несогласованный href блокируют действие. Пикабу redirect допускается только
  в точной известной форме и с разрешённым конечным URL.
- Проверки: полный текущий набор четырёх Pikabu-модулей — 161 passed за
  339,04 с; Ruff passed. Независимые 24 DOM probes passed; повторный code review
  новых ветвей не выявил P1. Проверены zero-key/zero-Publish при смене URL,
  account/focus/selection, неизвестные wrappers/chrome, clipping/opacity,
  поддельные BR, точные ссылки, hidden image и запрет повторной отправки.
- Две приёмки на настоящем клиентском JS в одноразовых offline-контекстах
  выполнили фактические `_fill_editor`, `_check_editor`, `_final_editor`: один
  абзац и несколько абзацев с внутренним переносом строки прошли без Range
  подмены. В обоих случаях точные title/body/три тега совпали, внешних мутаций,
  загрузок и Publish — ноль; оба контекста закрыты, storage state не сохранялся,
  source/config не менялись. Terminal-newline case сохранён как отрицательная
  проверка, не выдан за PASS. Приватные helpers/DOM proofs находятся только
  в игнорируемых data и в исходный архив не входят.
- Ограничения: offline клиент не доказывает фактическую доставку. Реальный
  Publish и независимый публичный readback требуют согласованного сценария;
  media gate остаётся отдельным и этим тестом не подтверждается. Рабочий сервер,
  его БД, задания и профили этой разработкой не использовались.

## 0.12.0 — 2026-10-31: граница заголовка Telegram

- Совпадение заголовка только с началом более длинного слова в body больше
  не считается уже включённым заголовком: `Марс` перед `Марсианская…`
  формирует отдельную жирную строку, а не выделяет часть слова. Точное
  совпадение и заголовок перед переводом строки не дублируются.
- Проверки: весь Telegram-модуль — 151 passed, включая четыре точных
  HTTP-регрессии границы заголовка и прежние UTF-16 лимиты 1024/4096.
- Ограничения: это локальные API fixtures, не живая доставка. Внешний текст
  тестового поста ещё ожидает согласования владельца; сервер не менялся.

## 0.12.0 — 2026-10-31: уточнение разрешений и границ документальной проверки

- Исправлены ошибочные формулировки о согласованном VK-тексте: наблюдался
  подготовленный частный черновик без отправки; согласование владельцем точного
  текста, адресата и даты ещё ожидается. Агент сохраняет решение владельца,
  но не заменяет его автоматической политикой MAX для новых маршрутов.
- Документы отделяют Telegram access-only inspect, вход и пустой редактор
  Пикабу, offline DOM/preview и локальные fixtures от живой доставки.
  Прежнее fixture-доказательство не названо подтверждением прошлой публикации.
  Более ранний desktop/mobile layout fixture не выдаётся за свежую визуальную
  приёмку последних подписей истории; текущие 63 Node-проверки указаны отдельно.
- В `vk_browser.py` исправлен только исторический комментарий. Проверка AST
  до/после подтверждает отсутствие изменений исполняемой логики; AST SHA-256:
  `3aefec3632729290b759129d60518210dfaf65fc10b6cae4eb91993c9385d474`.
- Ограничения: внешних постов этим уточнением не создавалось. Общий полный QA
  остановлен для исправления отдельного обнаруженного DOM-блокера Пикабу;
  его итог и финальные артефакты будут записаны после следующего frozen-прогона.
  Прежние исторические записи и результаты проверок не переписаны.

## 0.12.0 — 2026-10-31: точные доказательства и адресаты в истории маршрутов

- Панель получает короткий `evidence_kind` только из сохранённого audit,
  связанного с неизменным snapshot и датой. Fixture явно остаётся локальной
  проверкой; API-квитанция, независимое чтение и исторический флаг различаются.
  Смена текущего режима адаптера не превращает прежний тест в живую доставку.
- Исторические платформа, маршрут и адресат берутся из frozen dispatch,
  а не из текущих настроек Target. Приватное содержимое audit не добавляется
  в инвентарь панели. При отсутствии доказательств подтверждение не выводится.
- Оба браузерных reconcile получают frozen snapshot БД: receipt должен
  соответствовать согласованному содержимому, а не только локальному журналу.
  Сверка не выполняет отправку или загрузку.
- Проверки: 16 Python-регрессий классификации, подмены snapshot, отсутствующих
  proof, изменения настроек и передачи frozen snapshot прошли; 63 Node/strict
  TypeScript проверки панели, включая неизменный исторический адресат, прошли.
- В отдельной копии по поручению владельца созданы бот и закрытый канал
  Telegram. Живой Bot API inspect подтвердил право публикации через явно
  выбранный уже работающий локальный proxy. Это доступ, не доставка: текстовые
  посты не отправлялись. У Пикабу подтверждён вход и структура пустого редактора;
  текстовый и media-контракты остаются выключены до отдельной приёмки.
  Рабочий сервер и исходный checkout не изменялись. Итоговый полный QA
  обновлённого frozen-кода фиксируется отдельной записью после завершения.

## 0.12.0 — 2026-10-31: проверка квитанции Пикабу в родительском адаптере

- `PikabuBrowser` повторно читает sealed журнал после worker и требует точного
  совпадения stdout с ним, root/options/DOM, request ID, адресатом, аккаунтом
  и frozen snapshot. `verified=true` без этой привязки даёт unknown/false;
  fixture и неполное доказательство не становятся живой доставкой.
- `pikabu-public-story-dom-v2` связывает заголовок, тело, точные теги, URL
  источников и изображения с hashes snapshot. Адаптер отдельно проверяет
  canonical ID/URL, фактический readback URL, DOM/HTML hashes и ограниченное
  конечное время наблюдения. Огромное число вместо timestamp не вызывает
  необработанный OverflowError. Reconcile принимает snapshot из БД и требует
  новое наблюдение после начала сверки, сохраняя запрет повторной отправки.
- Проверки: 37 mocked protocol cases passed за 6,53 с; пять настоящих Chrome
  fixture-путей полного автопостинга, text-only, known preparation, fixture
  binding и свежего reconcile passed за 30,32 с. Ruff прошёл; независимый
  повторный просмотр не выявил дополнительных P1 в проверенной границе.
- Ограничения: mocked receipts и локальный Chrome не доказывают живую
  публикацию. Внешних публикаций/загрузок этим изменением нет; текущий сервер
  и его профили не использовались. Live text-only тест и отдельный media gate
  по-прежнему требуют согласованного сценария и фактической независимой сверки.

## 0.12.0 — 2026-10-31: исторический адресат и будущая дата CLI-согласования

- История новых маршрутов показывает platform/destination только из точного
  dispatch snapshot. Смена текущего адресата не переписывает подпись прежней
  отправки; при отсутствии сохранённого назначения выводится «Адресат не
  сохранён», без подстановки текущих настроек.
- `routes_cli approve` отклоняет дату без часового пояса и дату в прошлом
  либо точно равную текущему времени до вызова `approve_variant`. Проверка
  будущего времени совпадает с UI/API; автоматическое догоняющее согласование
  через CLI не создаётся.
- Default focused script дополнен проверками сохранённого evidence kind и
  CLI-границами расписания. Проверки: полный Node/strict TypeScript набор —
  63 passed; быстрые CLI boundary tests — 4 passed; Ruff — passed. Регрессия
  подтверждает неизменность исторической строки после смены текущего target.
- Ограничения: проверки локальные, с fixtures/FakeCore, без согласований в
  рабочей БД или внешних публикаций; общий Python full-run имеет отдельный
  итог и этой записью не объявляется успешным.

## 0.12.0 — 2026-10-31: история Postiz различает локальные проверки и доставку

- В карточках отправок используется сохранённый `evidence_kind`, а не текущий
  режим адресата. Fixture всегда обозначается «Локальная проверка; живая
  доставка не проверена», включая ошибочный исторический `verified=true`;
  фиктивная ссылка не показывается как ссылка на публикацию.
- Подпись API-квитанции требует явного `api_receipt`, независимое подтверждение
  — `independent_readback` вместе с `verified=true`. Без доказательств UI
  сообщает отсутствие подтверждения; прежний verified-флаг отдельно обозначен
  как историческая запись без новых доказательств. Неизвестные и невалидные
  виды доказательств не повышаются до API-квитанции или живой сверки.
- Проверки: полный Node TypeScript/UI contract-набор — 62 passed, включая
  strict semantic TypeScript, неизвестные evidence kinds, fixture с изменённым
  на live адресатом и отсутствие ссылки на фиктивную публикацию.
- Ограничения: это локальная проверка UI/BFF; Docker-стек и внешние публикации
  не запускались. Backend передаёт только безопасную классификацию, без
  приватных объектов аудита или учётных данных.

## 0.12.0 — 2026-10-31: точная сверка и изоляция браузерного Пикабу

- Журнал `pikabu-browser-single-click-v2` сохраняет origin и признак fixture.
  Чужой, отсутствующий или тестовый контекст не принимается за живую доставку;
  loopback URL проверяется до навигации и хранится как фактический readback URL.
  Даже confirmed при `reconcile` заново читает известную страницу без отправки.
- После проверки удалённых bytes изображения выполняется новый атомарный
  снимок URL, аккаунта, автора, заголовка, текста, источников, тегов, изображений
  и видимости. Дополнительный текст вне абзацев, скрытые части текста и лишние
  изображения блокируются до отправки и при независимой сверке результата.
- После durable intent снова проверяются exact approval, общая пауза,
  исходный владелец и срок lease. Перед единственным Publish после последней
  авторизации повторно сверяются редактор, аккаунт, режимы, ошибки и кнопка.
  Изменение состояния даёт unknown и не разрешает повторную отправку.
- Добавлен отдельный `media_contract_verified=false`: проверка текстового
  маршрута не включает загрузку изображений. Gate действует в адаптере и worker
  до изменения редактора; конфигурационный статус показывает оба флага отдельно.
- Проверки: независимый просмотр закрыл найденные P1; Ruff изменённых модулей
  прошёл. Расширенный прогон Пикабу, offline probe, Hub и API: 123 passed и один
  таймаут первого GET локального стенда до любых мутаций. Этот тест отдельно
  прошёл без изменения production-кода; после увеличения только навигационного
  бюджета fixture повторные 20 race/authority cases прошли за 137,23 с.
  Отдельные 10 проверок общей паузы, durable intent и последней авторизации
  также прошли. Локальный text-only стенд выполнил одну отправку и reload.
- Ограничения: это код, локальные fixtures и read-only/offline доказательства,
  а не живая доставка Пикабу. Текст и время внешнего теста ожидают согласования
  владельца; live upload и сохранность SHA изображения не проверены. Проверенные
  приватные адресаты оставались выключены, DOM/media flags — false; рабочий
  сервер и его профили не изменялись. Итоговый общий QA фиксируется отдельно.

## 0.12.0 — 2026-10-31: локальный ввод авторских постов для новых маршрутов

- `routes_cli create-original TARGET --file JSON --attest-original` сохраняет
  точные title/body/media/metadata в отдельные Story, Draft, ревизии и Variant.
  Подтверждение собственных прав оператором привязано к hashes и отдельному
  аудиту `owner-original-v1`; создание не выполняет model/API/browser запросы,
  не создаёт approval/dispatch и не меняет включение или паузу адресата.
- Допущены только новые прямые Telegram/VK/Пикабу маршруты. До создания
  требуются включённые адресат и профиль в режиме кроме `dry_run`; адресат
  может оставаться paused. Это предотвращает создание версии с заведомо
  устаревающим binding при последующем включении. MAX и прежний bridge/hourly
  не получают права источника через этот ввод; общие quality/media gates
  сохранены. Изменение title/body/media, канонической истории или аудита
  блокирует использование исходного подтверждения.
- Документированы ограниченный UTF-8 JSON внутри копии, точные Пикабу metadata
  и отдельное последующее согласование версии/адресата/даты. Default focused
  test-script включает owner-original, credentials и copy-local PostgreSQL
  dispatch tests; без собственного TEST DSN последний модуль сохраняет skip.
- Проверки: focused `test_owner_original.py` + `test_route_isolation.py` —
  48 passed; Ruff для изменённых Python-файлов, PowerShell Parser и AST
  встроенного Python test-script, `pip check` — passed. Проверены поддельные
  metadata без канонической цепочки, отсутствие/подмена audit, изменённые
  тексты/media/история, hourly origin, MAX и disabled/dry-run lifecycle.
- Ограничения: проверки выполнены на локальных fixtures. Реальные тексты,
  согласования и внешние публикации этим набором не создавались; UI пока
  принимает в работу уже созданный CLI-вариант. Подтверждение прав оператором
  не является машинной верификацией фактов или разрешением отправки.

## 0.12.0 — 2026-10-31: CSS панели Postiz в исходном пакете

- В `MANIFEST.in` явно включены `deployment/**/*.css`: source distribution
  сохраняет `editorial.module.css` вместе с TypeScript-компонентами панели.
- В собственном `.venv` копии установлены build-зависимости из официального
  PyPI; `setuptools==84.0.0` и `wheel==0.48.0` соответствуют `pyproject.toml`.
  `pip check` завершился без нарушенных зависимостей.
- Проверки: `python -m build --sdist --wheel --no-isolation` создал временные
  проверочные пакеты в игнорируемом `data/packaging-qa-manifest`. В sdist
  проверены наличие CSS и точное совпадение его SHA с исходником; в wheel —
  CRC и наличие новых route-модулей. В обоих пакетах отсутствуют пути приватных
  runtime-каталогов и локальные env-файлы.
- Ограничения: это проверка упаковки, а не подтверждение полного запуска
  Postiz, готовности аккаунтов или живой доставки. Финальные архивы создаются
  после завершения общей проверки и согласования итогового состояния кода;
  временные QA-пакеты не выдаются за финальный релиз.

## 0.12.0 — 2026-10-31: четыре маршрута в отдельной тестовой копии

- По поручению владельца работа ведётся только в отдельном worktree
  `codex/four-platform-isolated`, от исходного commit c68a463. Рабочий сервер,
  его БД, очереди, cookies и сервисы не изменяются и в копию не переносятся.
- Добавляется отдельная маршрутизация Telegram Bot API, VK API и браузерного
  Пикабу с прежними exact approval, датой, адресатом, паузой и durable dispatch.
  MAX сохраняет прежний browser transport. Новые маршруты не наследуют
  автоматическое согласование почасовой политики MAX.
- Квитанция API, локальная fixture и независимая сверка различаются явно;
  доказательства новых адаптеров сохраняются отдельно от статуса доступа.
- Проверки и оставшиеся ограничения будут зафиксированы новой записью после
  завершения тестов. Эта запись не утверждает живую интеграцию новых маршрутов.

## 0.11.11 — 2026-11-01: повторная полная проверка после браузерных исправлений

- Оба обязательных прогона выполнены последовательно по новому снимку,
  зафиксированному до запуска. Все восемь этапов каждого завершились успешно;
  после PostgreSQL и после общего прогона повторно совпали 493 файла исходников
  и три инструмента. Проверенный код между прогонами не менялся.
- PostgreSQL: 5137 passed, 0 failures/errors, пять платформенных skips;
  полный pytest занял 6392,218 с при прежнем бюджете 7200 с. Отдельный тестовый
  кластер остановлен, завершение известных процессов проверено отдельно.
- Общий режим: 5119 passed, 0 failures/errors, 23 skips; pytest — 3484,797 с.
  Восемнадцать PostgreSQL-тестов намеренно не получали URL в этом режиме и
  прошли в отдельном прогоне с PostgreSQL. Остальные пять пропусков в обоих
  наборах — три проверки symlink на Windows и две проверки native Linux pipe.
- Все 30 обязательных браузерных и бюджетных регрессий прошли в каждом наборе.
  Нулевой код завершения обоих запусков наблюдён фактически; JUnit, отчёты,
  lifecycle и связь с исходным снимком сверены, прежние отказы сохранены.
- Код отдельно просмотрен; права перед Send, unknown, защита от дублей,
  история и интервал доставки не ослаблены. Проверка типов не настроена.
  Эти результаты не подтверждают живую интеграцию: изолированная Linux QA,
  установка с backup/CAS и первая доставка 0.11.11 проверяются отдельно.
  Действующая VM на момент этих проверок продолжает работу на 0.11.10.

## 0.11.11 — 2026-11-01: бюджеты подготовки и контрольного чтения в браузерных тестах

- Итог общего прогона предыдущего снимка: 5118 passed, один failed и 23 skips;
  остальные семь этапов прошли. Проверка готовности канала завершилась успешно,
  затем контроль неизменности черновика получил TimeoutError при чтении текста
  с унаследованным искусственным лимитом 40 мс. Неуспешный отчёт сохранён.
- Отдельный прогон модуля выявил второй отказ: искусственный бюджет 1000 мс
  ограничивал начальную навигацию до проверки канала. Сохранены 39 passed и
  один failed этого прогона; его успешная приёмка не заявляется.
- Обычная навигация тестов использует штатный бюджет готовности 30 секунд;
  отдельный setup перехода на неверный URL получает тот же явный предел.
  Только контрольное чтение чужого черновика получает бюджет 1000 мс.
  Все assertions, fixture timeout 40 мс, отрицательные проверки на 150 мс и
  их предел две секунды сохранены. Код приложения и его production-бюджеты
  этим изменением не менялись.
- На существующих тестах воспроизведены отказ getter текста длительностью
  200 мс после успешной проверки канала и оба отказа навигации с задержкой
  1200 мс. После правок те же fault-сценарии прошли со всеми assertions.
  Использован отдельный Chrome с синтетическими страницами, без живой отправки.
- Модуль готовности канала целиком: 40 passed, без failures/errors/skips.
  Полный Ruff lint и git diff --check прошли; независимое ревью без замечаний.
- Оба обязательных полных прогона выполняются заново по новому снимку.
  Прежний PostgreSQL-результат 5137 passed / пять платформенных skips относится
  к прежним байтам теста и сохраняется как история. Установка и первая доставка
  0.11.11 ещё не подтверждены; действующая VM продолжает работу на 0.11.10.

## 0.11.11 — 2026-11-01: чтение изображения после таймаута прокрутки

- Изолированная Linux QA выявила отказ чтения уже отправленного поста:
  таймаут штатной прокрутки не перемещал изображение в область загрузки.
  Сохранённый диагностический trace подтвердил TimeoutError; исходный QA-отчёт
  с 219 passed и одним failed сохранён и не считается успешной приёмкой.
- Только после такого таймаута выполняется ограниченная прокрутка прежнего
  DOM-узла: повторно проверяются один точный пост, текст, жирный заголовок,
  обычное тело, допустимый origin и положение изображения перед подписью.
  Проверки и прокрутка выполняются вместе; подмена или удаление узла блокируют
  запасной путь. Финальное подтверждение по-прежнему требует полного image proof.
- Дополнительные регрессии воспроизвели появление дубликата между проверками,
  в том числе при уже загруженном фото. Повторный подсчёт точных сообщений
  перед confirmed сохраняет ожидаемое before_count + 1. Повторного Send нет;
  текущие согласования, история, unknown и публикационные интервалы сохранены.
- До правок воспроизведены таймаут и оба случая позднего дубликата.
  После всех изменений 24 целевые регрессии прошли без skips; отрицательные
  сценарии проверяют чужие URL, изменение текста/формата, дубликат и смену узла.
- Оба браузерных модуля целиком: 217 passed, без failures/errors/skips.
  Ruff lint и git diff --check прошли; независимое ревью без замечаний.
- Полные общая и PostgreSQL-проверки выполняются заново по новому снимку.
  Предыдущие успешные Windows-отчёты относятся к прежним исходникам.
  Изолированная Linux QA, установка и первая доставка новой версии остаются
  отдельными проверками; действующая VM продолжает работу на 0.11.10.

## 0.11.11 — 2026-11-01: итоговые проверки Windows

- Оба обязательных прогона выполнены последовательно на одном предварительно
  зафиксированном наборе исходников. Все восемь этапов каждого прошли;
  после завершения повторно совпали 493 проверяемых файла и три инструмента.
- PostgreSQL: 5113 passed, 0 failures/errors, пять платформенных skips —
  три проверки symlink на Windows и две проверки Linux pipe. Полный pytest
  занял 5055,547 с при ограниченном бюджете 7200 с; тестовая БД остановлена.
- Общий режим: 5095 passed, 0 failures/errors, 23 skips; 18 PostgreSQL-сценариев
  намеренно не получали URL и отдельно прошли в PostgreSQL-прогоне, остальные
  пять имеют те же платформенные причины. Время pytest — 4997,953 с.
  Все шесть новых браузерных и бюджетных регрессий прошли в обоих наборах.
- Независимое ревью итогового diff прошло без замечаний. Прежние failed,
  timeout и controlled-abort отчёты сохранены. Проверка типов не настроена.
  Локальные suite не подтверждают живую интеграцию или доставку MAX;
  изолированная Linux QA, установка и первая доставка проверяются отдельно.

## 0.11.11 — 2026-11-01: положительные браузерные регрессии используют штатное ожидание

- В положительном illustrated-v2 сценарии искусственные 150 мс ограничивали
  также первоначальную навигацию Chrome. Сохранён отказ до Send; неуспешный
  общий прогон остановлен только для собственного pytest, а исполнитель
  завершил остальные этапы и записал FAILED. Полного JUnit и исходного
  traceback этого остановленного прогона нет; его успешная приёмка не заявляется.
- Отдельный синтетический пример с корректным редактором через 400 мс
  воспроизвёл отказ при 150 мс до отправки. Два положительных image-теста
  теперь используют штатный бюджет готовности. При той же задержке сценарий
  проходит с одной имитацией Send и прежней проверкой повторного вызова.
  Все assertions, production-предел 30 секунд, проверки прав до Send и короткие
  отрицательные проверки идентичности канала сохранены.
- Оба браузерных модуля целиком: 193 passed, без failures/errors/skips.
  Полный Ruff lint и git diff --check прошли; отдельное ревью подтвердило
  изменение только четырёх setup statements и сохранность всех 14 assertions.
- Оба обязательных полных прогона после правки стенда выполняются заново
  по новому предварительному снимку исходников. Прежние 5113 passed и пять
  платформенных skips PostgreSQL-прогона относятся к прежним байтам теста
  и сохраняются как история. Linux QA, установка и первая доставка 0.11.11
  ещё не подтверждены; действующая VM остаётся на 0.11.10.

## 0.11.11 — 2026-11-01: ограниченный бюджет полного локального pytest

- Последовательный PostgreSQL-прогон на текущем Windows-ПК дошёл до 99%,
  но завершился TimeoutExpired после 3600 секунд; семь остальных этапов прошли.
  Это незавершённая проверка, её исходный failed-отчёт сохраняется.
- Только этап полного pytest получает ограниченный бюджет 7200 секунд.
  Остальные этапы сохраняют прежние бюджеты; выбранный timeout_seconds теперь
  записывается в JSON каждого выполненного этапа, включая ошибку и таймаут.
  Проверки, состав suite и публикационный интервал 3600 секунд сохранены.
- Виртуальная полная оркестрация воспроизвела прежний отказ для успешной suite
  длительностью 3601 секунду. После правки она проходит; suite на 7201 секунду
  по-прежнему завершается TimeoutExpired с failed-отчётом, а независимый diff
  выполняется после отказа. Все 27 целевых проверок test_check.py прошли.
- Версия 0.11.11 ещё не выпускалась. Успешные полные общая и PostgreSQL-проверки
  после изменения бюджета, развёртывание и доставка MAX остаются отдельными
  незавершёнными проверками; целевые синтетические тесты их не заменяют.

## 0.11.11 — 2026-11-01: сверка MAX после Send не требует редактора публикации

- Подтверждение после reload и native reconciliation проверяют точные URL и
  единственный заголовок канала в прежнем ограниченном бюджете, без требования
  готового редактора. Отсутствие или временная недоступность composer больше
  не прерывает чтение уже опубликованного сообщения до проверки receipt.
- Проверка права отправки остаётся включённой по умолчанию, при входе в канал
  и перед единственным Send. navigate=False сам по себе её не отключает.
  Чужой URL, неправильный/неоднозначный заголовок и отсутствие входа блокируют
  также режим чтения. Exact text/image/bold proof и защита unknown не ослаблены.
- Регрессия на прежнем коде: четыре illustrated-сценария воспроизвели unknown
  после reload и отказ reconciliation без composer. После правки 14 целевых
  проверок прошли, включая два формата изображения и отрицательные проверки
  идентичности канала. Синтетические HTML полностью перехватывают запросы;
  повторных Send, доступа к действующему профилю и живой проверки MAX нет.
- Обязательные общие и PostgreSQL-проверки выполняются отдельно; их итог
  фиксируется после завершения. Причина неготовности composer на живом сайте
  этим исправлением не устанавливается. Код локальный, развёртывание и
  reconciliation действующего неизвестного исхода этим изменением не выполнялись.

## 0.11.10 — 2026-11-01: существующая доставка сверена без повторного Send

- После отправки проверка готовности редактора при reload прервала чтение
  receipt. Два свежих reload MAX подтвердили одно точное сообщение: изображение
  перед текстом, жирный заголовок, обычное тело и отсутствие удалённых строк.
  Причина временной неготовности редактора отдельно не установлена.
- Одноразовая native reconciliation зафиксировала существующую доставку:
  Postiz PUBLISHED/verified, одна физическая попытка. Сохранены исходный unknown,
  raw, backup и история; повторный Send, новый dispatch или DRAFT не создавались.
  03:29:58 МСК — время фиксации сверки; точное физическое время доставки
  не установлено. Полный последующий readback подтвердил неизменный журнал.
- VM самостоятельно пополнила резерв до шести статей с закрытыми claims.
  Read-only сверка проверила сохранённые native bindings источников, прав,
  машинной проверки, traces и изображений; pending учитывается отдельно.
  Полная смысловая приёмка и повторная загрузка HTTP-доказательств не заявляются.
- Рабочий runtime остаётся 0.11.10/RUN89. Правка 0.11.11 пока локальная:
  два параллельных полных прогона завершились по часовому таймауту pytest,
  остальные обязательные этапы прошли; запущен последовательный повтор.
  Установка ожидает успешных обязательных проверок и безопасного окна.

## 0.11.10 — 2026-10-31: первая плановая доставка после обновления подтверждена

- Серверный слот 10:04:23 МСК фактически доставлен в MAX в 10:04:38,833 МСК:
  Postiz PUBLISHED/verified, одна физическая попытка, интервал от прежней
  доставки 3616,172 с. Оператор не вызывал Send и не создавал новый dispatch.
- Независимые два reload MAX дали counts [1,1], точный текст, фото перед ним,
  жирный заголовок и обычное тело; обе исключённые строки отсутствуют,
  publication journal неизменен. SHA readback:
  `b29829b1008f6ee425a438f5d553112948435e20ffcb5cf4c5afc5be10f56d60`.
- Отдельная read-only сверка подтвердила всю source/rights/translation/quality/
  exact approval/Postiz/image/delivery цепочку на runtime 0.11.10; повторной
  отправки нет, изображение совпало с исходными bytes. SHA полного отчёта:
  `84a4faf8f4f27030d024f0ba349c56eb66d89b0bbb079562c96894c390edd624`.
  Машинное одобрение не объявляется ручной гарантией качества перевода.
- После назначения следующего слота на 11:04:39,833 МСК резерв составляет
  пять ready, pending отдельно. Это штатный остаток выше low=3; ручное
  пополнение не запускалось. Ошибок, active claims, owners и mutation leases
  нет. Постоянный контроль остаётся активным; текущий здоровый проход не
  требует правок кода приложения и не ослабляет проверок.

## 0.11.10 — 2026-10-31: постоянный операционный контроль расписания и резерва

- По прямому поручению владельца создан активный контроль текущего чата каждые
  пять минут: worker/API, слоты, доставка Postiz/MAX, reserve/claims/trace и
  leases. Публикациями и подготовкой продолжает владеть VM; прежние max и
  max-postiz оставлены PAUSED. Здоровые неизменные проходы не создают сообщений.
- Инструкция оператора сохранена в prompts/MAX_OPERATIONS_MONITOR.md:
  проверенный новый delivery сверяется один раз, с двумя reload MAX и точным
  текстом/изображением/форматом. 4–5 готовых статей считаются штатным запасом;
  pending учитывается отдельно, refill 6/3/12/3 не запускается вручную.
- Подтверждённый дефект исправляется через воспроизведение, регрессию,
  обязательные checks, независимое ревью, Git и backup/CAS. Обслуживание не
  прерывает active claims/sending/unknown/leases и требует due более 300 секунд.
  Неизвестный исход не снимается повтором Send или сбросом слота.
- Стартовая read-only проверка: 0.11.10/RUN89, шесть ready и один pending,
  активных claims/owners/leases и ошибок нет. Последние четыре доставки
  PUBLISHED/verified, по одной попытке, интервалы больше 3600 секунд.
  Конфигурация контроля проверена штатным инструментом; diff проверен отдельно.
- Это операторская конфигурация Codex и документация, код приложения и
  развёрнутые policy/model pins не менялись. Новый Git source содержит 494
  файла; прежний архив 5e44584/493 и runtime127 остаются exact baseline VM.
  Операторский prompt автоматически на VM не переносится. Приватное состояние
  контроля хранится в ignored data. Локальный контроль требует работающего
  Codex и доступного SSH/VPN; серверный почасовой цикл от него не зависит.

## 0.11.10 — 2026-10-31: независимая сверка истории после возобновления

- Read-only SQL/file verifier подтвердил точные полные payload и порядок всех
  201 записей. Проекция всех 37 таблиц совпала: допустимы только startup,
  native start, refence прежнего pending и его штатное возобновление с четырьмя
  точными Audit. Token/due/snapshot/approval сохранены. Исходная отменённая
  попытка 01:24 остаётся единственной unknown-попыткой, без повтора.
- Совпали SHA всех 26395 файлов исходников статей, raw/trace, изображений,
  model requests и журнала публикаций, а также 46 файлов конфигурации/политик.
  Runtime127, metadata 0.11.10, PID после одного restart и шесть готовых
  статей подтверждены. VM/SQL/HTTP/Send изменений у verifier нет.
  SHA отчёта: `b1654fda6ea52c81857297af31828f9f2247879c41c213195074dd6bced34d15`.
- Первая проверка ожидала побайтного равенства также Chrome-профиля и
  остановилась после разрешённых MAX reload. Исходный failed-отчёт сохранён.
  V2 отдельно фиксирует 49 изменений только настроенного browser profile;
  модели/raw/trace и publication journal остаются строгими. Кэш, IndexedDB,
  browsing history и prefs Chrome не объявляются неизменными. Негативные
  проверки повреждения/исчезновения model raw и изменения журнала блокируют.
- Проверенный код после Windows/Linux QA не менялся; в финальном исходном
  архиве разрешены только пять новых MD поверх QA29, остальные 488 файлов
  сохраняются побайтно. Новая фактическая отправка 0.11.10 на этом срезе
  ещё не выполнена; pending на 10:04:23 МСК остаётся отдельным от резерва.

## 0.11.10 — 2026-10-31: установлена на VM, почасовой цикл RUN89 возобновлён

- После закрытия всех активных claims и пополнения до шести статей выполнены
  native pause87→88, backup/CAS и установка 22 публичных файлов. Package/source
  metadata согласованы: 0.11.10. Все runtime127 соответствуют проверенной QA29.
  Backup: `reserve-1793428131597392153`; SHA его полного индекса:
  `59342a98209c9604f71917f0450c795678cde8aa5c838d3dfe145bef0442dc6d`.
- Установка и один перезапуск сохранили все 201 запись и полный снимок 37
  таблиц, claims, исходные ответы/trace, политики и профиль моделей. Перезапуск
  измерен как 9,469 с, добавлен один ожидаемый startup Audit. SHA установки:
  `ecce279f8a2ba536875491ebb8a39cd9ef7c2786077f8f8c7c1c5e0bd3db3541`;
  SHA restart receipt:
  `6dc5c68aad77bd0c6778d157da17a409e72de09c453143fbe87bf828adc6d51c`.
- Native start88→89 возобновил серверный цикл. Резерв — шесть quality_ready,
  pending отдельно назначен на 10:04:23 МСК. Текст, изображение, snapshot,
  approval и due сохранены; повторный POST, ручной Send, смена политики и
  восстановление старых отменённых/unknown источников не выполнялись.
  SHA native start:
  `4d849f7efa1421cbd87c8f199d343d53249280407092f634e1cc20f106d13bb5`.
- На установленной 0.11.10 выполнены два reload MAX для прежнего поста
  09:04:22: counts [1,1], точный текст, изображение перед ним, жирный заголовок,
  обычное тело и отсутствие удалённых строк; журнал неизменен. SHA readback:
  `35f0a46e8c3b60d0fb446f2c529b4ee849ef078af89fcda9fa5042b708aeca31`.
  Этот пост отправлен до обновления; новая отправка 0.11.10 на данном срезе
  ещё не выполнялась и не объявляется подтверждённой доставкой.
- Проверки: полный Windows/PostgreSQL check — 5089 passed/5 платформенных
  skips; дополнительная Linux/PostgreSQL QA29 — 1155 passed/0 skips в 21
  модуле, включая все пять пропущенных сценариев. Наборы не суммируются.
  Полный Linux unified check, mypy/pyright и удалённый CI не заявляются.
  Правила, промпты и вся история сохраняются в исходном архиве; приватные
  отчёты, credentials, cookies и runtime backup остаются вне Git.

## 0.11.10 — 2026-10-31: Linux QA29 и проверка процедуры обновления

- Изолированная Linux/PostgreSQL QA29 завершена: 1155 passed в 21 модуле,
  0 failed/errors/skipped. Выполнены все пять pipe/symlink-сценариев, которые
  пропускались на Windows. Проверены изменённые модули, browser transport,
  atomic reserve delivery и восстановление доказанного отказа до Send.
  SHA отчёта: `e4965eb9c7e4aa2be31543de6bfed32a5c178a390906bd0ade5042dc3fbba189`.
- Все 493 файла из committed source проверены по manifest/archive; staged
  source и рабочие runtime127, конфигурации, политики и metadata 0.11.9
  сохранили hashes. Тестовая БД удалена. Бизнес-данные production штатно
  менялись серверным циклом; их равенство до/после QA не заявляется.
- Полная Windows/PostgreSQL проверка 5089 passed/5 skips остаётся отдельным
  результатом для тех же 368 файлов кода. Наборы пересекаются и не суммируются.
  Linux QA29 является целевой проверкой, не полным Linux unified check.
- Отдельные приватные регрессии процедуры обновления подтвердили запрет
  неполного JUnit, отсутствующих платформенных тестов и удаления/дублирования
  старого Audit. Backup/CAS сохраняет 17 существующих изменяемых файлов и
  ровно пять отсутствующих. Эти проверки не означают выполненный deploy.
- Перед установкой в MAX два reload подтвердили пост 09:04:22 МСК под 0.11.9:
  один точный текст с изображением и жирным заголовком, журнал неизменен.
  Установка 0.11.10 ожидает завершения текущей подготовки; live Send новой
  версии и изменения production этой записью не заявляются.

## 0.11.10 — 2026-10-31: сохранение релиза и объединение истории

- По прямому поручению владельца исходные 21 изменения 0.11.10 сохранены
  отдельным commit и отправлены в GitHub. История установленной 0.11.9,
  приёмки шести статей и фактической доставки объединена без удаления
  прежних записей; правила AGENTS и промпты сохраняются в исходниках.
- Независимое ревью подтвердило SHA успешного полного отчёта, все 368 SHA
  проверенных файлов и JUnit: 5089 passed, 5 платформенных skipped, 0 ошибок.
  Изменений проверенного кода после QA нет. Дополнительно проверены 493
  публичных файла по семи сигнатурам секретов и запрещённым путям: находок нет.
- Готовится отдельная Linux-проверка пропущенных pipe/symlink сценариев и
  установка с backup/CAS. На этом этапе 0.11.10 ещё не развёрнута; действующий
  серверный цикл и его очередь продолжают работать на прежнем runtime.

## 0.11.10 — 2026-10-31: итоговая проверка процесса прошла

- Повторная `python scripts/check.py --postgres` завершилась кодом 0:
  5089 passed, 5 skipped, без failures/collection errors, один deprecation
  warning закреплённого Starlette/httpx. Pytest: 2721,02 с (45 мин 21 с).
  Package/locks, pip check, весь настроенный lint, scoped format, оба JS,
  изолированный Chrome и git diff --check прошли. Проверены 56 закреплённых
  distributions. Все 368 файлов снимка исходников сохранили SHA в течение QA.
- Пять skips имеют явные причины: три symlink-проверки требуют иных прав
  Windows, две проверки native pipes требуют Linux. PostgreSQL-тесты не
  пропускались. Отдельный локальный кластер PostgreSQL 17.6 штатно остановлен;
  рабочая VM, её БД, конфигурация и публикации не менялись.
- Отдельное ревью проверило возврат ненулевого кода, пустой/повреждённый JUnit,
  отсутствие инструментов/тестов, переход в собственную .venv, timeout,
  изоляцию БД, совместимость CAS mock и инициализацию benchmark adapter.
  Подтверждённые дефекты исправлены, регрессии и неуспешные прогоны сохранены.
  После полного прогона изменены только документация и итоговый отчёт.
- README/AGENTS/docs/CODE_CHECKS.md содержат команды подготовки, запуска одного
  теста и общей проверки, порядок ревью, критерии готовности и измеренную
  длительность полного набора. Версия исходников/metadata — 0.11.10.
  Ограничения: Linux/native symlink-проверки, live MAX/Postiz/модели/LT и
  type checker не подтверждены. CI отсутствует; старый formatter debt явно
  отделён от обязательной области. Deploy, commit и push не выполнялись.

## 0.11.10 — 2026-10-31: полный прогон обнаружил дефект стендового адаптера

- Общая команда с изолированным PostgreSQL завершилась ненулевым кодом:
  5081 passed, 5 failed, 5 платформенных skipped; pytest занял 2821,62 с.
  Остальные обязательные этапы прошли. Неуспешные JSON/JUnit/логи сохранены;
  временный PostgreSQL 17.6 штатно остановлен. Это не зелёная приёмка.
- Все пять падений воспроизведены на маршрутах benchmark: подкласс
  BenchmarkGatewayTranslator не инициализировал новые segment_chars/config_hash
  базового адаптера. Исправлена только инициализация стенда с прежними 1400
  символами; production-список моделей, сегментация и проверки не ослаблены.
  Добавлены три регрессии preflight до любого обращения к модели.
- Целевой набор benchmark/перевод/quality: 277 passed; Ruff для src/tests/scripts
  и отдельно изменённого benchmark_articles.py прошёл. Требуется новый полный
  прогон общей команды, он запускается на том же изолированном принципе.

## 0.11.10 — 2026-10-31: единая воспроизводимая проверка исходников

- Добавлена `python scripts/check.py`: собственная .venv текущего checkout,
  проверка package/lock версий, pip check, полный Ruff lint, явная область
  форматирования, синтаксис обоих JS, изолированный Chrome, полный pytest и
  git diff --check. Этапы имеют статусы, длительности, отдельные логи и JSON/JUnit
  в уникальном игнорируемом каталоге. Ошибка, отсутствие тестов/инструмента,
  timeout или повреждённый отчёт не становятся успешным результатом.
- scripts/test.ps1 делегирует общей команде с сохранением exit code. README,
  AGENTS и docs/CODE_CHECKS.md описывают подготовку по четырём locks, отдельный
  тест, изолированный PostgreSQL, ревью, критерии готовности и границы проверки.
  Версии pyproject/__init__ согласованы. Production не развёртывалась.
- Воспроизведён и исправлен неявный выбор БД двумя PostgreSQL-фикстурами:
  runtime .env.local и прежний приватный fallback больше не читаются. Нужен
  явный TEST_DATABASE_URL; общий check передаёт его только с --postgres,
  требует отдельную test_*/*_tests БД и не выводит URL/credentials.
- Все 55 исходных ошибок Ruff устранены без отключения правил: составные
  инструкции тестов разнесены, fixture imports заменены pytest_plugins,
  zip получил strict=True, неиспользуемое имя переименовано с сохранением
  обязательного чтения payload. Ожидания публикации/прав/unknown не ослаблены.
- Исходный полный pytest обнаружил устаревший positive mock CAS guard:
  ему недоставало обязательных DRAFT/group/integration bindings. Фикстура
  приведена к действующему контракту; добавлены три отрицательных проверки,
  production TypeScript guard не менялся. Модуль: 20 passed.
- Целевые проверки: 555 passed/один Windows symlink skip; отдельно 25 тестов
  общей команды passed. Наборы пересекаются, результаты не суммируются.
  Оба регрессионных теста изоляции БД сначала воспроизвели ошибку, затем прошли.
  Ruff, scoped format, pip check и синтаксис JS успешны.
- Первый итоговый прогон остановлен для подтверждённой правки фикстуры;
  его failed-отчёт сохранён, отдельный локальный PostgreSQL штатно остановлен.
  Новый полный прогон с изолированным PostgreSQL 17.6 выполняется; итог будет
  записан отдельно. Live MAX/Postiz/модели/LanguageTool здесь не проверяются.
  CI отсутствует; type checker не вводился. Старый долг форматирования
  (исходно 213 файлов) вынесен за явно заданную область нового formatter gate.


## 0.11.9 — 2026-10-31: приёмка шести готовых статей и завершение контроля

- На срезе 00:43 МСК получены ACCEPTED_SIX и accepted_closed_usable_count=6.
  Все шесть quality_ready имеют закрытые claims, права/качество/изображение,
  exact snapshot и проверку всей истории дублей. Pending на 01:01:47 МСК
  учтён отдельно. Source/model/HTTP/Send вызовов и записей в БД у проверки нет;
  native lock reads выполнены под SQL guard с rollback.
  SHA приёмки: `1073615e343f2bb8750fd1fe077a8678f290d06d3be39679f14cf1109ab7d0e7`.
- Сравнение с исходным paused86 снимком: все шесть ID и закрытых claims новые,
  среди прежних 170 записей их нет; исходный запас после обновления был нулевым.
  Пополнение выполнено сервером после native start87. Подготовка вручную,
  восстановление отменённых источников и согласование pending вместо резерва
  не выполнялись. Почасовой серверный цикл остаётся активным.
- Первый проход приёмки остановился с OperationalError и не был засчитан.
  Диагностический reader сохранил исходные SQL/quality/rights/duplicate gates;
  следующий проход подтвердил все шесть без изменения логики проверки.
- Сохраняется консервативный Latin-mask guard: он также отклоняет часть
  замен русских терминов/кредитов английским оригиналом. Такие кандидаты не
  объявляются семантически неверными без независимой проверки; отказ и raw
  сохраняются, сервер выбирает другой источник. Машинная приёмка не является
  ручной оценкой безошибочности каждого полного перевода.
- Финальные исходники 0.11.9 оформляются из отдельного чистого checkout:
  параллельная незавершённая 0.11.10 сохранена отдельно. В архиве 0.11.9 только
  четыре обновлённых MD; остальные 486 файлов, включая runtime127, побайтно
  соответствуют исходному архиву успешной QA28. Проверки и живая доставка
  00:01:46 МСК подтверждены отдельными доказательствами ниже.

## 0.11.9 — 2026-10-31: фактическая доставка нового цикла и живой автокарантин

- В 00:01:46,509 МСК статья, подготовленная уже 0.11.9, фактически доставлена
  в MAX. Одна физическая попытка, Postiz PUBLISHED; интервал от предыдущей
  доставки 3616,073 с. Два независимых reload MAX дали counts [1,1], точный
  текст, изображение перед ним, жирный заголовок и обычное тело. Обе удалённые
  строки отсутствуют, журнал не изменён. SHA readback:
  `9b014d7d8903885f6d5bd298a8a2f18fd3e2f4d739a23e9f0f4fbbce77c4c98a`.
- Отдельная SELECT-only проверка подтвердила всю цепочку: исходник и права,
  MADLAD, одну адресную правку Qwen, свежие Min/LT, точный approval/snapshot,
  дату, получателя и совпадающие bytes изображения. SHA полного отчёта:
  `3a547e3f428d4d11252c4f5f305583ad38ecbd34168c5d578a8ebcd108024021`.
  Приватные readers выбирают prompt по сохранённому review_protocol_contract;
  старые readers и первый неуспешный отчёт REVIEW_PROMPT_CHANGED сохранены.
  Изменения readers не ослабляли native binding или проверки доставки.
- В 00:11 сервер сам изолировал новый полностью завершённый INVALID_EDITOR_RESULT:
  cached proof, guard и Audit hashes совпали, проверены все семь файлов ответа.
  Запись cancelled, свой claim rejected и освобождён; raw/trace/error сохранены,
  DRAFT/approval/Send не создавались. Следующая статья прошла Min/LT и пополнила
  резерв. SHA независимой read-only сверки живого автокарантина:
  `80b729925debe4b320989a7001ed5e1c784d3a59336ad2e8d83c17c11b9766a6`.
- На срезе 00:20 МСК пять закрытых quality_ready, pending на 01:01 учтён отдельно;
  ещё одна статья готовится автоматически. Приёмка шести usable продолжается.

## 0.11.9 — 2026-10-30: QA28, установка и возобновление серверного цикла

- Исправленный код прошёл изолированную Linux/PostgreSQL QA28: 1286 passed
  в 33 модулях, без ошибок и пропусков. Production оставалась активной;
  QA не меняла её данные. Config/public source hashes сохранены; нормальная
  работа production отражена отдельными снимками без заявления их равенства.
  Receipt SHA: `d7c0abbe276ac32f2b8663d2eec3e05dc78b076af454c6d2918fd3fb5651e725`.
  Неуспешная QA27 и её исходники/лог сохранены.
- Доставка 23:01:30 МСК под прежней 0.11.8 независимо подтверждена в MAX:
  Postiz PUBLISHED, одна физическая попытка, два reload с counts [1,1], exact
  текст, фото перед ним, жирный заголовок и обычное тело; журнал не изменён.
- Повторный завершённый pre-DRAFT отказ изолирован отдельной операцией:
  четыре отрицательных замечания, исходные error/raw/attempts и claim identity
  сохранены. Атомарная композиция закрыла только эту статью/claim с Audit,
  затем выполнила native maintenance pause86 с отдельным Audit. Новых моделей,
  DRAFT/approval/Send для этой статьи нет; остальные 169 записей сохранены.
- С backup установлены 19 проверенных файлов 0.11.9. Установка сохранила
  все 170 записей, claims, config и raw; один перезапуск 6,217 с добавил только
  штатный startup Audit. Runtime/package/health согласованы, native start
  возобновил RUN87. Профиль моделей, права, рубрика, 6/3/12/3 и интервал
  3600 с не менялись. Новая подготовка началась автоматически.
- На срезе 23:13 МСК шесть закрытых usable статей и доставка после установки
  ещё не подтверждены; контроль продолжается. Факт доставки до установки не
  объявляется живой проверкой нового runtime.

## 0.11.9 — 2026-10-30: результат QA27 и безопасный снимок глубоко вложенного ответа

- Изолированная Linux/PostgreSQL QA27: 1284 passed, один failed, без пропусков
  и collection errors. Production оставалась активной; в ней QA ничего не
  меняла, config/public source hashes сохранены. Эта проверка не разрешила
  установку версии. Исходные receipt и лог сохраняются отдельно.
- Сбой оказался в построении quarantine proof для чрезмерно вложенного JSON:
  Linux разобрал его, но deepcopy превысил предел рекурсии вне защитной ветки.
  Перенесено только копирование недоверенного объекта внутрь той же защиты;
  при таком отказе structured untrusted остаётся null, полный raw и его SHA
  сохраняются. Действительный отрицательный verdict и неизвестные запросы
  не меняются. Версия ещё не устанавливалась; требуется новый серверный прогон.

## 0.11.9 — 2026-10-30: завершённый отказ проверки не занимает весь резерв

- Для новых hourly-practical-v2 записей отдельно закрепляется
  article-review-bounds-v2: до 16 замечаний и 16 предупреждений, до 1024
  символов на пункт, общий размер findings до 32768 байт, ответ до 65536 байт.
  Все замечания и отрицательное решение сохраняются; превышение границ и
  невалидная схема не становятся одобрением. Исторические rubric/parser/prompt
  и их hashes не меняются. Новый prompt хранится в prompts/.
- Полный невалидный ответ допускает только карантин своей статьи: exact
  input/candidate/prompt/trace/HTTP-200/validated и семь durable-файлов OpenCode
  связываются с attempt и Audit. Закрытие записи, собственного claim и один
  Audit атомарны; источник остаётся использованным. После рестарта разрешено
  завершение того же доказанного исхода без нового запроса модели.
- Timeout, неполный ответ, повреждённый proof, потерянный token/fence, sending,
  unknown и mutation lease сохраняют блокировку. Невалидный ответ после Qwen
  имеет отдельный terminal outcome; два repair claim и прежние raw сохраняются.
  Отправитель использует готовую очередь независимо от пополнения резерва.
- Текущая запись с четырьмя сохранёнными замечаниями закрыта отдельной
  exact-операцией по прямому поручению владельца, без модели, approval или Send.
  Это не миграция старых отказов и не разрешение их автоматического повтора.
- Локально: интегрированный набор 172 passed, один PostgreSQL skip без
  TEST_DATABASE_URL; после усиления binding отдельно 70 parser/binding и
  53 completed-proof проверки прошли. Наборы пересекаются и не суммируются.
  Ruff и diff-check прошли. Живая сверка MAX выше относится к 0.11.8.
- Проверки новой версии продолжаются; установка 0.11.9 и запас из шести
  закрытых usable статей пока не подтверждены. Ни локальные тесты, ни машинный
  verdict не объявляются доказательством безошибочности полного перевода.

## 0.11.8 — 2026-10-30: результаты установки и независимой сверки MAX

- Изолированная Linux/PostgreSQL QA26: 812 passed в 25 модулях без ошибок
  и пропусков. Перед установкой сохранены исходники, raw и 37 таблиц;
  один перезапуск занял 3,647 с. Runtime/package/health согласованы, RUN85.
  Историческая запись ниже описывает более ранний этап и сохранена.
- Штатный обработчик закрыл failed pre-click слот 14:42 и оставил его
  исходный Attempt/журнал без изменений; повторной отправки этой статьи нет.
  Другая статья доставлена 15:59:28 МСК одной попыткой, Postiz PUBLISHED.
- Независимая сверка публикации 22:01:11 МСК: два reload MAX, counts [1,1],
  exact текст, изображение перед текстом, жирный заголовок и обычное тело,
  обе удалённые строки отсутствуют; журнал неизменен. Фактические интервалы
  последних четырёх публикаций превышают 3600 с, догоняющих пачек нет.
- Пополнение позднее остановилось на завершённом reviewer protocol refusal
  из-за четырёх findings при прежнем лимите три. Отправитель продолжал работать;
  запас шести статей на этом этапе не подтверждён. Исправление — 0.11.9 выше.

## 0.11.8 — 2026-10-30: точность даты Postiz и готовность канала до отправки

- Подтверждён сбой 14:42: браузер остановился на проверке канала до Send;
  новый durable-журнал сохранил BROWSER_LOGIN_OR_CHANNEL_REQUIRED и
  send_started=false. Свежая отдельная проверка открыла канал и после двух
  reload не нашла точного сообщения. Исходная failed-попытка и журнал сохранены.
- Освобождение доказанного pre-click failed-слота блокировало точное сравнение
  metadata-даты Postiz с подписанной датой: миллисекундное значение отличалось
  на 0,235 мс. Исправление допускает только конечную корректную metadata-дату
  с разницей строго менее 1 мс; подписанные slot/record/dispatch/approval-даты
  и hashes сохраняют точные проверки. Unknown, leases и неполный proof не снимаются.
- Проверка канала до отправки получает ограниченное ожидание готовности с
  сохранением точного URL, названия канала и прав на публикацию. Изменение
  не разрешает повтор Send, восстановление старого источника или замену unknown.
- При явном MAX HTTP 429 автоматическая замена статьи запрещена: failed-слот,
  исходный журнал и попытка сохраняются до сверки, повторного запроса нет.
- Локально: 107 native passed и один PostgreSQL skip без TEST_DATABASE_URL;
  после добавления защиты 429 отдельно прошли 23 целевые проверки. Реальный
  DOM-набор готовности канала: 22 passed; прежняя browser_publishing: 19 passed.
  Наборы пересекаются и не суммируются. Ruff и diff-check прошли. Изолированная
  PostgreSQL QA и установка ещё не выполнены; исторические результаты ниже
  сохранены, локальные проверки не объявляются живой доставкой.


## 0.11.10 — 2026-11-01: разбор CodeQL и исправления зависимостей

- Выполнен разбор 45 CodeQL alerts по сохранённому SARIF основного Python analysis.
  Подтверждены 7 отмеченных мест в двух связанных цепочках (3 прямых sink и
  4 prerequisite/validation locations), остальные 38 — доказанные false positives.
  Это не семь отдельных дефектов. Полное сопоставление всех 45 locations,
  регрессионных тестов и 82 dependency alerts: docs/security/2026-11-01-v0.11.10.json.
  После полной индексации манифестов Dependabot показал 82 alerts: 50 уникальных
  advisory для шести пакетов; дубли разных манифестов учитываются отдельно.
- Уязвимые объявленные версии заменены: Pillow 13.0.0, cryptography 50.0.2,
  certifi 2026.10.23, setuptools 84.2.1, opentelemetry-api 1.45.2,
  Transformers 5.17.0 и совместимый huggingface-hub 1.33.0. Минимальные/верхние
  границы и runtime/dev/images locks согласованы с requirements-ci.txt.
  Для advisory Transformers без first_patched_version проверено включение
  конкретного upstream fix commit в release, а не только уязвимый диапазон.
- Исходные CodeQL flows для env names, подписанной cookie и фиксированного argv
  проверены отдельными synthetic controls. Значения ключей не помещаются в отчёт;
  подтверждённые ошибки путей и ложные срабатывания фиксируются раздельно.
- Исправлены пять функциональных дефектов: обход topic/sources namespace,
  workflow collision с проверенными файлами, direct private JSON selection,
  открытый неявный/перенесённый стандартный профиль и workflow=None readback.
  Одна privacy policy защищает известные default и настроенные browser/OpenCode
  roots, включая roots под config/. Schema poisoning не проходит предварительную
  проверку; все targets перепроверяются до записи. Live guards sending/unknown,
  mutation locks, восстановление прежних файлов и публикационные проверки сохранены.
- В отдельных окружениях прошли pip check, аудит 55 core pins и 37 resolved
  translation dependencies без Torch: 0 известных advisory в проверенных наборах.
  Pillow formats, Fernet и CA bundle проверены smoke; synthetic Fernet ciphertext
  совместим в обе стороны между cryptography 49.0.0 и 50.0.2. Wheel/sdist собраны.
  Итоговый локальный набор на обновлённых зависимостях: 104 passed, 4 ожидаемых
  Windows symlink skipped, 1 прежний Starlette/httpx warning; Ruff/pins прошли.
  Полные GitHub pytest/CodeQL и Linux symlink-контроли обязательны перед merge.
- Установки и проверки выполняются в отдельных локальных окружениях/временных
  каталогах. Модели, рабочая VM, её БД, очереди, история, публикации и исходный
  checkout не изменяются. Новая версия относится к репозиторию и ещё не установлена
  на работающий сервер. Финальные проверки и disposition записываются в этом наборе.

## 0.11.7 — 2026-11-01: полный Windows pytest четырьмя обязательными частями

- Последовательный Windows job дошёл до 88% и был остановлен по лимиту 45 минут;
  `CI required` завершился ошибкой и сохранил запрет merge. Linux проверен полностью:
  4863 passed, 18 ожидаемых PostgreSQL skipped, 1 warning; отдельная PostgreSQL 17:
  199 passed, 1 warning, без пропусков. Таймаут не выдан за успешный тест.
- Windows collection разделена на четыре обязательных job по SHA256 nodeid.
  Ни один тест не удаляется: `CI required` проверяет успех всех matrix jobs и
  receipts четырёх частей — одинаковый полный collection/hash, точные counts,
  однократное назначение каждого nodeid, отсутствие пересечений/потерь и exit 0.
  Отфильтрованный набор и повреждённые/неполные receipts блокируют merge.
- JUnit и receipts имеют разные имена artifacts; агрегатор получает только чтение
  Actions. Download action закреплён по SHA. Linux сохраняет полный pytest/coverage,
  PostgreSQL и Node Windows/Linux остаются обязательными. Hard gates не ослаблены,
  runtime-пакет, production-сервер, модели, очередь и публикации не менялись.
- До применения проверено на 28 синтетических тестах: четыре непересекающиеся
  части полностью покрыли collection; перестановка порядка не меняет назначения;
  pytest failure/usage/no-tests и неверные параметры сохраняют ненулевые exit codes.
  Постоянный набор проверки wrapper/receipts: 23 passed; checker работает без
  site-packages (`python -S`); Ruff, pins и actionlint прошли. Полный GitHub CI
  повторяется на новой конфигурации перед штатным merge.

## 0.11.7 — 2026-11-01: исправления по первому полному GitHub CI

- Первый полный Ubuntu pytest обнаружил шесть ошибок: 4857 passed, 6 failed,
  18 PostgreSQL skipped, 1 warning. Существующий benchmark subclass обходил
  родительский конструктор и не имел `segment_chars`/`config_hash`; три маршрута
  завершались AttributeError до HTTP. Добавлена инициализация прежнего лимита
  1400 и hash фактической конфигурации маршрута. Критерии, raw, запрет повтора
  неизвестного исхода и production adapter не ослаблялись.
- Native CAS test теперь использует полный актуальный DRAFT/group/integration
  snapshot. Добавлены три проверки отказа для изменённых state/group/integration;
  рабочий TypeScript guard и его pinned hashes не менялись. Локально весь CAS
  модуль: 20 passed, 1 deprecation warning; benchmark: 34 passed, без пропусков.
- В PostgreSQL job добавлены test_article_reserve_store и test_reserve_preclick_recovery:
  это ещё четыре проверки гонок/истории, которые в общем наборе требуют отдельной
  БД. Ruff дополнительно охватывает исправленный benchmark. Полный CI повторяется
  на исправленном commit; защита main остаётся активной, failing PR не объединён.
- Полный pytest остаётся обязательным на обеих ОС; coverage собирается на Linux,
  чтобы Windows не повторяла ту же инструментированную проверку. Каждый новый
  commit PR проверяется через pull_request/synchronize, main — через push;
  устранены два одинаковых CI запуска на каждое изменение PR.
- Исправления выполнялись в отдельном worktree. Работающий сервер, модели,
  production-БД, публикации и исходный checkout не затронуты.

## 0.11.7 — 2026-11-01: проверка pins Dependabot и фактическое включение защиты

- Ruleset `Protect main` №26308277 включён и прочитан обратно через GitHub API:
  PR, обязательный актуальный `CI required` от app 15368, CodeQL errors/high,
  запрет удаления/force push и пустой bypass. Пока проверки PR не завершены,
  GitHub показывает `BLOCKED`. Настройки безопасности прочитаны обратно:
  Dependabot security updates, Secret scanning и Push protection включены;
  открытых Secret scanning alerts на момент проверки нет.
- Dependabot не разбирает нестандартные `requirements*.lock`. Добавлен поддерживаемый
  `requirements-ci.txt` с 55 точными pins из runtime/dev/browser locks и обязательный
  stdlib-checker их равенства. PR обновления требует синхронной правки соответствующих
  locks; изменение одного лишь манифеста не пройдёт CI. Старые locks не мигрировали.
  TypeScript/tslib исключены из обычных автообновлений: их версии закреплены CAS
  contract и меняются вместе с доказательствами компиляции.
- Явно разрешена выгрузка только выбранных скрытых JUnit/coverage-файлов;
  для `.yml` закреплён LF. Дополнительные проверки: actionlint 1.7.12 прошёл,
  checker pins прошёл positive-case и семь независимых negative-cases,
  локальный целевой pytest — 671 passed, 5 expected skipped, 1 warning.
  Первые GitHub Ruff/build, PostgreSQL, Node Windows/Linux и CodeQL jobs прошли;
  итог полного CI проверяется на последней версии PR перед объединением.
- CodeQL baseline и шесть прежних Dependabot alerts (4 high, 1 medium, 1 low)
  сохранены открытыми для отдельного разбора. Ничего не dismissed/подавлено,
  защита не ослаблялась ради старых alerts. Работающий сервер не затронут.

## 0.11.7 — 2026-11-01: GitHub CI и защита main

- Добавлены обязательные проверки GitHub Actions: Ruff, совместимость зависимостей,
  сборка wheel/sdist, полный pytest с Chrome на Windows/Linux, отдельная одноразовая
  PostgreSQL 17 и пять Node suites Postiz на обеих ОС. Агрегатор `CI required`
  отклоняет failed/cancelled/skipped jobs; Actions закреплены по точным commit SHA,
  token имеет только чтение, JUnit/coverage сохраняются на семь дней.
- Node tooling отделён от OpenCode runtime и закреплён lock-файлом. CAS guard
  компилируется только во временной копии с проверкой source/compiled SHA;
  все suites обязательны, пропуски запрещены. Нормализация LF воспроизводит Git
  blobs на Windows, не переписывая исходники и не обращаясь к Docker/серверу.
- Добавлены Dependabot для Python, npm и Actions, а также декларативный ruleset:
  PR, успешный `CI required` именно от GitHub Actions, актуальная база, CodeQL,
  запрет force push/удаления main и обязательное закрытие обсуждений. Для одного
  владельца не требуется чужой approving review; bypass не предусмотрен.
- В GitHub включены Dependabot alerts/security updates, Secret scanning,
  Push protection и CodeQL Python/JavaScript/TypeScript. Первый CodeQL baseline
  завершился успешно и сохранил 45 открытых alerts (2 critical, 42 high, 1 medium).
  Они не подавлялись и требуют отдельного разбора; успешный scan не означает
  отсутствие уязвимостей. CodeQL merge protection оценивает находки PR diff.
- Исправлены 55 нарушений существующего Ruff без ослабления правил: многооператорные
  строки тестов, регистрация pytest fixtures, явная строгость zip и имя неиспользуемого
  значения при сохранении обязательного чтения `payload["chat_id"]`.
- Локально: зависимости установлены в отдельную .venv; pip check и wheel/sdist
  прошли; Node 89 passed, 0 failed/skipped; CAS 81 mocked checks; npm audit tooling
  не нашёл уязвимостей. Полные GitHub jobs и применение ruleset проверяются отдельно.
  Версия runtime-пакета не менялась; работающая VM, её БД, очереди, публикации,
  модели и существующие локальные checkout не изменялись.

## 0.11.7 — 2026-10-30: установка, закрытие старого unknown и фактическая доставка

- Итоговый код прошёл изолированную Linux/PostgreSQL qa-v25: 745 passed в 23
  модулях, без ошибок и пропусков. Все 37 production-таблиц и публичные исходники
  сохранены. SHA receipt:
  `cc6b98ce3e76c1953360452c7ca5409e13f26a8489bd60d663baecd038c8607c`.
  Это focused-набор; пересекающиеся Windows-наборы 209/41/10/70/91 не суммируются.
- Установлена 0.11.7 на maintenance-паузе revision 82 с backup, сохранением 158
  записей, raw и шести готовых статей. Один перезапуск 4,751 с;
  import/metadata/health согласованы. Политика, профиль моделей и Node-образ
  не менялись. История прежних результатов ниже не переписана.
- По уже полученному прямому поручению владельца отдельно закрыт dispatch
  `265e75d3-54c7-47d3-bd24-fcd358cecea3` слота 01:24. Оригинальный UNKNOWN
  Attempt и attempts=1 сохранены. Dispatch/record cancelled, approval revoked,
  слот missed, источник навсегда использован. Нового Send/Attempt/Postiz-мутации
  этой статьи нет. Это операционное решение не доказывает отсутствие старой
  отправки и не расширяет pre-click-протокол на исторические unknown.
- Штатный start возобновил revision 83. Другая статья, NOIRLab iotw2528b,
  фактически доставлена 30 октября в 11:41:52 МСК одной попыткой: dispatch
  `ae82100d-8f3f-4018-85ee-2d23a15ca915` verified, Postiz PUBLISHED.
  Два read-only reload MAX подтвердили ровно одно сообщение с точным текстом,
  оригинальным изображением выше нативного жирного заголовка и обычным телом;
  обе исключённые строки отсутствуют. Журнал не изменён. SHA readback:
  `8a95f16209643ac5c4a787b09dc3f0d355d38199d2768458c6f146ec09a4fe32`.
- Следующий точный слот 12:41:53 МСК, actual+3601 с; догоняющих отправок нет.
  Долгая подготовка продолжалась независимо от отправителя. На срезе 11:50:
  161 запись, quality_ready 5, отдельно pending 1/preparing 1, dispatch unknown 0,
  владельцев/leases 0. Шесть — запас до расходования, а не текущие шесть готовых.
- README, навигатор и инструкция VM обновлены с сохранением датированной истории.
  Итоговый архив 484 публичных файлов и локальный manifest исключают runtime,
  cookies, секреты, БД, медиа и модели; bounded privacy-проверка не является
  абсолютной гарантией обнаружения любого формата секрета. Будущие сетевые сбои
  и неизвестные исходы сохраняют необходимость сверки, а не повтора статьи.

## 0.11.7 — 2026-10-30: окончательная авторизация после ожидания интерфейса

- Все ограниченные ожидания редактора и загрузки теперь завершаются до последней
  авторизации. После неё выполняются только немедленные проверки точного текста,
  жирного заголовка, обычного тела и вложения, затем durable-запись и клик. Пауза
  или отказ авторизации не пережидаются и не превращаются в разрешение отправки.
- Добавлены проверки отказа, изменения текста и форматирования из callback
  авторизации. Вместе с прежними проверками гонки загрузки и единственного Send
  целевой набор прошёл 10 тестов за 28,95 с. Серверный QA и установка ещё не
  выполнены; старая попытка 01:24 остаётся unknown без повторной отправки.

## 0.11.7 — 2026-10-30: готовность редактора MAX и доказанные отказы до отправки

- Перед выделением заголовка браузер дожидается завершения загрузки изображения,
  доступности кнопки и точного текста в редакторе на последовательных проходах
  отрисовки. После одного Ctrl+B отдельно ожидает настоящее выделение заголовка
  и обычное тело; повторного переключения форматирования нет. Перед Send точный
  текст, оформление и готовность проверяются ещё раз.
- Подготовка и завершённый отказ до клика получают отдельный durable-журнал с
  привязкой request/config/payload/изображения и исходной причиной. Запись и rename
  синхронизируются до Send. При любой неопределённости после начала отправки
  сохраняется unknown; существующие журналы прежнего протокола не переписываются.
- BrowserMax признаёт BROWSER_PRECLICK_FAILED только после проверки полного
  нового доказательства и его SHA. Для будущих таких отказов отдельная native-
  проверка сопоставляет единственную failed-попытку, согласование, источник,
  snapshot, свежий Postiz ERROR и bytes изображения. Она атомарно закрывает слот,
  отзывает согласование и сохраняет источник использованным. Исходные QA, raw,
  failed-попытка и история остаются; неизвестные результаты этим путём не снимаются.
- Импорт точного перехода QUEUE → ERROR при таком доказательстве сохраняет
  содержимое и проверку качества Variant. Иные правки и журналы проходят прежние
  консервативные проверки. Отправитель продолжает с другим источником в допустимом
  следующем слоте, без повторения старой статьи или догоняющих отправок.
- Локально прошли 209 браузерных проверок, отдельно 41 проверка доказательств и
  4 проверки ожидания/единственного клика. Новый native-модуль: 70 passed и один
  пропуск без TEST_DATABASE_URL; прежние controller/bridge/cancelled-проверки:
  91 passed и один такой же пропуск. Это пересекающиеся focused-наборы, а не
  суммарное число уникальных тестов. Изолированная Linux/PostgreSQL QA итогового
  набора ещё не выполнена; на VM пока установлена 0.11.6.
- В MAX без Send воспроизведён BROWSER_ARTICLE_TITLE_FORMAT_UNAVAILABLE при
  немедленном форматировании после загрузки фото; тот же текст после ожидания
  формируется корректно. Отдельный guarded NoSend-тест нового worker на том же
  тексте и изображении завершился без ошибки, с одним вызовом выделения заголовка,
  сохранённым старым журналом и очищенным тестовым черновиком. Эти проверки не
  являются живой доставкой. Исторический
  код ошибки попытки 01:24 не сохранился: её unknown, слот и история не изменены,
  повторная отправка не разрешена этим исправлением.

## 0.11.6 — 2026-10-30: установка, резерв и границы живой проверки

- На VM установлена 0.11.6 после изолированной Linux/PostgreSQL qa-v24: 456 тестов
  в 10 модулях за 57,21 с, без ошибок и пропусков, с одним известным предупреждением
  Starlette. При установке сохранены 154 записи, 37 таблиц, исходные файлы моделей
  и конфигурация. Один перезапуск занял 3,384 с; штатный цикл возобновлён.
- Доставки 29 октября в 22:24:06 на 0.11.4, в 23:24:20 на 0.11.5 и 30 октября
  в 00:24:33 на 0.11.5 подтверждены отдельно через Postiz и два reload MAX:
  изображение первым, настоящий жирный заголовок, обычное тело и подпись v2.
  Уточнение прежней сводки: первый пост содержит 2740 символов, а не 2700.
- Из пригодного резерва отдельно исключены найденные существенные смысловые
  ошибки с сохранением исходного машинного одобрения, отказов и всех источников.
  Одна новая статья прошла штатную адресную правку и повторные Min/LT. В итоге
  подготовлены шесть закрытых quality_ready с проверенными исходниками,
  изображениями и историей дублей; машинный стиль и допустимые языковые замечания
  сохранены по practical-критериям.
- Отправка в слоте 01:24 получила unknown и не подтверждена. Точный текст после
  двух свежих загрузок MAX не найден; журнал начала отправки отсутствует, JPEG
  сохранён. Историческая причина не записана адаптером. Попытка, согласование,
  занятый слот и источник сохраняются; новые доставки после 00:24 не заявляются.

## 0.11.6 — 2026-10-30: пополнение резерва после исключения известной ошибки

- Исключение непригодной quality_ready включает текущий цикл пополнения до
  настроенной цели6, даже когда оставшиеся четыре статьи ещё выше обычного
  порога3. Конфигурация, политика и нормальный hysteresis не меняются; отменённая
  статья не возвращается в работу и не получает нового запроса модели.
  Добавлена проверка старта с четырьмя пригодными статьями и одной ошибочной:
  после её отмены подготавливаются только два новых источника до запаса6.
  Локально33 focused-проверки прошли за18,60с; две PostgreSQL-проверки пропущены
  без TEST_DATABASE_URL. Ruff E4/E9/F и diff-check прошли. Linux QA22b и
  развёртывание этого набора ещё не выполнены.

## 0.11.6 — 2026-10-30: порядок проверки ещё занятого кандидата резерва

- Отправитель сначала пропускает quality_ready, которым ещё владеет активный
  подготовитель, и только затем проверяет закрытый резерв на доказанную подмену
  сравнения массы. Подготовитель сам атомарно отменяет такой кандидат до
  освобождения claim. Это исключает промежуточный CLAIM_LOST без выдачи слота,
  новой модели или снятия неизвестного исхода. Проверка добавлена в существующий
  модуль подготовки. Локально прошли 32 focused-проверки за 17,16 с, две проверки
  PostgreSQL пропущены без TEST_DATABASE_URL; Ruff E4/E9/F и diff-check прошли.
  Развёртывание и Linux QA22b остаются отдельным этапом.

## 0.11.6 — 2026-10-30: отдельный запрет публикации доказанной подмены сравнения массы

- Для будущей отправки из резерва добавлен узкий детерминированный guard:
  единственное утверждение «Despite being only N–M% as massive as the Milky Way
  galaxy» при 0 < N ≤ M < 100 не может получить смысл «только на N–M% массивнее
  Млечного Пути». Сопоставляются точный диапазон и объект сравнения; сохраняются
  hashes полного EN/RU, исходные цитаты и их позиции в кодовых точках Unicode.
  Корректный перевод, другой диапазон/объект, отрицание, цитата и неоднозначная
  составная фраза этим правилом не классифицируются.
- Это дополнительное решение о пригодности к будущей публикации, а не новая
  рубрика или подмена положительного Ministral. Только полностью проверенный
  локальный quality_ready без Postiz/approval/dispatch/слота отменяется отдельным
  Audit. Исходник остаётся использованным; Variant, машинный verdict, raw,
  доказательства и закрытый quality_ready claim сохраняются. Свежий ещё занятый
  claim переводится в rejected атомарно с отменой до освобождения резерва.
  Неизвестный исход, незавершённый ремонт и повреждённая привязка блокируют действие.
- Проверка выполняется перед подсчётом ёмкости резерва и перед назначением слота;
  другая pending-публикация, её дата и готовые корректные статьи не изменяются.
  Сохранённый реальный EN/RU воспроизвёл точный дефект без модели или изменения
  записи. В изолированной копии прошла 31 focused-проверка за 15,84 с; две проверки
  PostgreSQL локально пропущены из-за отсутствия TEST_DATABASE_URL. Ruff E4/E9/F
  и diff-check прошли. Linux QA22b и развёртывание этого guard ещё не выполнены;
  закрытый шаблон не является общей гарантией семантической точности перевода.

## 0.11.6 — 2026-10-29: десятичная типографика проверенных единиц длины

- Устранён ложный отказ числового guard для `2.4-metre` → `2,4-метровым`
  и аналогичных десятичных измерений. Только закрытые английские формы
  meter/metre и foot/feet сопоставляются с конечным списком русских падежных
  и прилагательных форм метра и фута. Значение Decimal, категория знака,
  единица и количество каждого измерения обязаны совпасть в полном сегменте.
  Лишь после этого соответствующий unit-adjective перестаёт считаться ID;
  остальные защищённые идентификаторы по-прежнему сравниваются буквально.
- Меняются только символы числовой записи; слова, единицы, порядок, знаки и
  ссылки остаются прежними. Преобразования единиц нет. Иное, пропавшее или
  лишнее значение/измерение, неоднозначная пунктуация, даты, диапазоны,
  группировка, частичный ID/URL, явная ID-метка и неопознанный математический
  знак запрещают все замены сегмента. Прежний hard gate и независимые
  Ministral/LanguageTool сохранены; старые отказы и исходы не переоцениваются.
- В изолированной рабочей копии прошли 275 проверок четырёх translation-модулей
  за 31,20 с, Ruff E4/E9/F и diff-check. Покрыты оба живых типа десятичных
  прилагательных, повторы и перестановки единиц, пропуски, подмена знака,
  ID/date/range/URL и Unicode-операторы. Чистое чтение двух сохранённых полных
  EN/RU дало 1 и 4 замены и равенство прежней числовой проверки без модели
  или изменения записи. Linux QA22 и развёртывание 0.11.6 ещё не выполнены;
  отменённые кандидаты не отправлялись заново.

## 0.11.5 — 2026-10-29: проверка документации и описания GitHub

- Обновлены 44 документа, включая два новых: навигатор и описание выпуска.
  Прочитаны все 55 Markdown-файлов; 260 локальных ссылок ведут к существующим
  файлам, все руководства docs включены в навигатор. Diff-check успешен;
  pyproject и __init__ согласованы на 0.11.5, прежнее тело CHANGELOG сохранено.
- Проверены 482 публичных файла по запрещённым runtime-путям и строгим
  сигнатурам ключей: совпадений нет. Это ограниченный скан, не гарантия
  отсутствия любых возможных секретов во всей истории. Runtime-отчёты,
  модели, фотографии, cookies и секреты не включены в публикуемый состав.
- Описание существующего GitHub-репозитория обновлено под научную редакцию
  с переводом, проверками качества, резервом и публикациями через Postiz.
  Этот набор не меняет код, политики, конфигурацию или работающие сервисы;
  не запускает новые модели, публикации или повтор исходов. Исходники 0.11.5
  публикуются с отдельно описанными границами тестов и живой приёмки.

## 0.11.5 — 2026-10-29: актуализация всей документации и подготовка GitHub

- README и инструкция VM приведены к установленной 0.11.5: отдельно указаны
  полная qa-v19 (2759) и focused qa-v20/qa-v21 (1077/941), без суммирования
  уникальных тестов и без подмены живой доставки тестами с имитациями.
- Добавлены описание выпуска и навигатор всех руководств. Обновлены описание
  проекта, архитектура, критерии приёмки, editorial workflow, API/конфигурационные
  контракты, модель данных, интеграции, MADLAD/preflight и резерв. Старые инструкции
  и исследования помечены по области применения; прежние записи CHANGELOG,
  правила AGENTS, машиночитаемый TOPIC и версионированные промпты сохранены.
- Зафиксирован проверенный срез: 0.11.5 включена, 0/6 quality_ready, одна новая
  подготовка. Последняя независимо проверенная доставка в 22:24:06 МСК выполнена
  на 0.11.4 до установки; первая новая доставка 0.11.5 и заполненный запас ещё
  не подтверждены. Эти ограничения не скрываются публикацией исходников.
- Обновление затрагивает только публичную документацию. Runtime, код, модели,
  настройки, сервисы, обе БД и отправки этим набором не меняются. Перед загрузкой
  выполняются проверки локальных ссылок, покрытия навигатора, согласованности
  версий, сохранности истории и исходящих файлов; результаты оформляются
  дополнительной записью. Приватные runtime-отчёты и секреты в Git не входят.

## 0.11.5 — 2026-10-29: безопасное разбиение длинного предложения до запроса перевода

- Исправлена ложная ошибка разбиения: если найденная граница короткого
  предложения занимает меньше трети лимита, используется последний безопасный
  пробел внутри лимита. Слова, URL, числа, абзацы и хвост исходника сохраняются;
  жёсткого разрезания длинных токенов и увеличения лимита нет. Прежние подходящие
  границы предложений и контракт сохранённых метрик не меняются.
- Оба поля статьи проверяются чистой `preflight_segments` до первого HTTP
  заголовка или тела. Доказанный локальный отказ разбиения получает отдельный
  `TRANSLATION_PREFLIGHT_UNSPLITTABLE_INPUT`; прежний generic
  `TRANSLATION_UNSPLITTABLE_INPUT` у прямых `segments`/`translate` сохранён.
  Новая ошибка не означает успешный перевод и не переоценивает прежние
  заблокированные записи или неизвестный исход.
- Native `TranslationPreflightError` создаётся только до первого запроса
  выделенного переводчика. Его `dedicated-translation-preflight-v1` связывает
  точную модель, лимит, полный исходник со ссылкой, полный проверенный config,
  поле отказа и исходную локальную ошибку. Обычный pure replay, прямой
  `translate`, сетевой отказ и generic exception не получают эту provenance.
- Только новый native preflight-отказ допускает отдельное аудируемое завершение
  локального источника: exact durable claim/reserve binding, полный исходник и
  config, двухсобытийный trace, replay того же MADLAD/600 и проверенное изображение
  должны совпасть с сохранённой provenance. В одной транзакции запись отменяется,
  claim освобождается и сохраняется Audit; исходная ошибка, попытка, изображение,
  raw и навсегда использованный источник остаются. Прежний generic отказ, сеть,
  неизвестная модель, чужой переводчик и изменённое доказательство не снимаются.
- Завершающий локальный прогон четырёх translation-модулей вместе с новыми
  сценариями прошёл: 184 проверки за 12,83 с. Проверены короткая первая фраза при лимитах
  400/600/1400, целый URL и числа, неразрывные поля, поздний плохой абзац и
  отсутствие любого HTTP при preflight-отказе; прежние cache, numeric,
  alias/artifact gates и метрики сохраняются. Ruff E4/E9/F и diff-check успешны.
  Дополнительные локальные reserve-модули ещё проверяются; проверки PostgreSQL
  в локальной среде без TEST_DATABASE_URL пропускаются и не считаются Linux QA.
  Модели, источники и production этой правкой не вызывались; Linux QA и
  развёртывание 0.11.5 ещё не выполнены.

## 0.11.4 — 2026-10-29: точное сравнение Cloudflare-контакта без изменения прав

- Устранена причина остановки до изображения и моделей: два сохранённых source
  proof одной статьи имели одинаковую страницу и условия, но разные случайные
  XOR-ключи Cloudflare для одного контактного адреса. Только при сравнении
  эквивалентности учитывается точный декодированный адрес в
  `/cdn-cgi/l/email-protection#HEX` и `span[data-cfemail]`. HTMLParser определяет
  смещения исходных атрибутов; все остальные символы HTML остаются значимыми.
  Некорректный hex, UTF-8, управляющие символы, неполный адрес и превышение
  ограниченного размера блокируют проверку.
- Полные raw proofs и их SHA, индивидуальные проверки прав и текста лицензии,
  страницы, изображения и credit сохранены. Другой адрес, ссылка, текст условий,
  HTML, страница или изображение по-прежнему блокируют материал. Порядок выбора
  сохранённого proof и точные привязки прежних изображений не меняются.
- Добавлен отдельный типизированный путь только для корпуса дублей после
  аудируемого завершения доказанного локального отказа до изображения/моделей.
  Он требует точной записи PostgreSQL, исходного raw/native hash, reserve binding,
  terminal claim и двух scoped Audit, отсутствия моделей, правок, GET-артефактов,
  trace и внешнего состояния. Возвращается только полный английский исходник
  для dedup. Прежняя ветка отменённых изображений побайтно сохранена;
  `ARTICLE_IMAGE_PROOF_INVALID` не добавлен в общий список безопасных отказов.
  Исходная ошибка и failed-история не становятся quality passed и не разрешают
  повтор статьи или неизвестного исхода.
- Локально прошли 594 проверки: 456 сценариев изображений за 28,85 с и 138
  сценариев корпуса дублей за 237,54 с, без ошибок и пропусков. Добавлены 68
  проверок CF/raw/лицензии/страницы/изображения и 78 проверок типизированного
  завершения и подмен доказательств. Проверены оба формата v1/v2, один GET,
  неизменность raw proofs и чтение корпуса исключительно через SELECT.
  Critical Ruff E4/E9/F и diff-check успешны. Модели и production не вызывались;
  отдельная Linux/PostgreSQL QA20 и развёртывание этой версии ещё не выполнены.

## 0.11.3 — 2026-10-29: ограниченный вход редактора без потери исходных замечаний

- Установлена причина прежнего HTTP 400 редактора: вход 19016 токенов превысил
  фактический контекст Qwen 16384 при одном слоте. Серверный guard отклонил
  слишком длинный вход до генерации текста; OpenCode сохранил её как HTTP 503.
  Большую часть входа составляли повторённые данные LanguageTool. Старый запрос
  не повторялся, его исходный отказ и доказательства сохранены.
- Только будущая `hourly-practical-v2` использует отдельный
  `article-model-feedback-v1`. Полные raw events остаются в неизменяемом
  snapshot и trace. Модель получает каждый Min issue/warning и все блокирующие
  LT findings, включая точный UTF-16 span, сообщение и полный список замен;
  убраны повторы и транспортные поля. Оригинал, перевод, числа и literal URL
  не обрезаются. Raw feedback, контекст и модельный вход связаны hashes в claim,
  Audit, trace и evidence; обе ограниченные попытки сохраняют свои входы.
- Новый короткий промпт редактора занимает 1027 байт. Прежний v8-промпт,
  контекст и обработка ответов старых записей не меняются. На сохранённом
  проблемном snapshot чистая локальная реконструкция дала 11014 вместо 75848
  байт; генерации для этой статьи не было.
- До создания editor claim и запроса модели действует консервативная граница
  11263 UTF-8 байта: из 16384 оставлены 4096 на ответ, 1024 на chat context и
  один защитный токен. Превышение возвращает MODEL_INPUT_BUDGET. Полный известный
  исходный отказ сохраняется с отдельным snapshot/Audit и штатно отменяется;
  качество не становится passed. Это не карантин инфраструктурной ошибки.
  Неизвестный, failed, потерянный или незавершённый claim проверяется раньше
  бюджета и по-прежнему запрещает повтор.
- Исправлена только тестовая постановка ленивой загрузки фото: прямой receipt
  может вернуть None до появления IMG, затем общий bounded wait обязан увидеть
  настоящее изображение. На Linux прошли все 138 браузерных сценариев за 82,54 с;
  runtime worker не менялся. Исходный QA18 с 2731 passed и одним отказом fixture
  сохранён; полный QA19 нового набора ожидает запуска.
- Локально прошли 323 проверки редактора и резерва в четырёх модулях за 81,34 с,
  без ошибок и пропусков, включая 27 новых сценариев. Проверены полный цикл с кратким входом,
  свежими Min/LT, вторую правку по последнему кандидату, подмену budget proof,
  сохранность всех замечаний, старый replay и отсутствие model request при
  известном превышении. Ruff и diff-check успешны.
  Эта версия ещё не развёрнута; новая политика на VM не активирована.

## 0.11.3 — 2026-10-29: отдельная практическая рубрика для фактических ответов LanguageTool

- Добавлена явно выбираемая `hourly-practical-v2` для будущих записей.
  LanguageTool возвращает `issueType=uncategorized` в том числе для обычного
  согласования, запятой и стиля. В v1 такие ответы блокировались раньше
  применения практического языкового бюджета. V2 распознаёт только известные
  категории GRAMMAR, STYLE и PUNCTUATION при прежних проверках структуры,
  типа и границ UTF-16. Грамматика расходует прежний ограниченный бюджет;
  стиль и необязательная пунктуация остаются советами. Неизвестные категории,
  типы и повреждённые ответы не становятся советами.
- Исходные LT matches, замечания и raw моделей сохраняются в evidence.
  Версия рубрики закрепляется до первого запроса в записи, попытке, Audit,
  варианте и согласовании; смешение v1/v2 отклоняется. Старые правила v1,
  meaning-first и legacy сохраняют прежнее поведение и прежние промпты.
  Исторические отказы не пересматриваются и не возвращаются в резерв.
- Новый отдельный промпт просит явно сверять содержательные предложения
  и отрицания not/no/without: аудит обнаружил, что положительный вердикт
  Ministral иногда пропускает такие ошибки. Это уточнение не гарантирует
  смысловую безошибочность. Проверки основного объекта, фактов, чисел, literal
  URL, языка, прав, инфраструктуры, дедупликации и интервала сохранены.
- На Windows прошли 295 регрессионных проверок в семи модулях; одна проверка
  symlink пропущена из-за недоступной привилегии хоста. После обезличивания
  fixtures повторно прошли 32 проверки новой классификации. Использованы четыре
  наблюдавшиеся структуры LT с синтетическими русскими фразами; исходные
  статьи и runtime-идентификаторы в публичные fixtures не включены.
  Независимый replay восьми сохранённых v1 LT samples совпал с прежним
  кодом; три прежних промпта побайтово сохранены. Ruff и diff-check успешны.
- Версия 0.11.3 согласована в пакете. Развёртывание и активация новой рубрики
  на VM пока не выполнены; действующая политика этой правкой не меняется.

## 0.11.2 — 2026-10-29: завершена сверка метаданных первой доставки

- Отдельной аудируемой сверкой удалена только устаревшая служебная ошибка
  Bridge первой иллюстрированной статьи. Фактическая доставка уже была
  подтверждена; новых submit, upload или Send нет. Исходная unknown observation,
  её ошибка и история сохранены.
- Сквозная проверка первой записи теперь согласована: Postiz PUBLISHED,
  подтверждённый dispatch, доставленный слот, прежние текст и исходное
  изображение. Два свежих чтения MAX подтвердили ровно одно сообщение,
  изображение перед жирным заголовком и обычный основной текст.
- 19 локальных проверок guard прошли. Сверка business data всех 37 таблиц
  подтвердила только ожидаемое исправление метаданных и один Audit; все
  113 записей до установки 0.11.2 сохранены. Это разовая сверка доказанного
  результата, не разрешение повторять отправку с неизвестным исходом.

## 0.11.2 — 2026-10-29: обычная доставка иллюстрированной статьи и сверка Postiz

- ESA/Hubble POTW 2535a прошла обычный серверный цикл до PUBLISHED
  в 13:38:12 МСК, без восстановительного helper. Сквозная проверка подтвердила
  точные согласование, изображение, dispatch, доставленный слот и Postiz.
  Два свежих reload MAX нашли ровно один полный текст 2748 символов,
  фотографию выше настоящего жирного заголовка и обычный основной текст;
  обе исключённые строки подписи отсутствуют. Проверены 2033210 байт исходного
  изображения Postiz; все 113 записей до установки 0.11.2 остались неизменными.
- Для первой уже подтверждённой доставки выполнена одна ограниченная сверка
  Temporal: completed submit события 24 сохранён, продолжение после границы
  27 выполнило новый checkPostStatus 31/33 и штатный updatePost 37/39.
  Тот же пост стал PUBLISHED, новый run завершился с 67 событиями; новых
  submit, upload, Send, finalize, plug-отправок и дочерних задач нет.
  Унаследованные getPost/getPostsList/submit совпали с исходной историей;
  прежние 1030 событий, unknown observation и ошибка сохранены.
- Закрытые guards этой разовой операции прошли 48 локальных проверок.
  Финальный worker ранее прошёл 138 фокусных браузерных проверок, отдельно
  успешны 38 прежних сценариев. Полная qa-v17 из 2642 тестов остаётся проверкой
  предшествующего baseline и не выдаётся за повторный прогон финального worker.
- README, текущие разделы VM и адаптера обновлены по фактической доставке.
  Остаточная ошибка Bridge первой записи ещё сверяется отдельно; её цепочка
  пока не объявляется полностью согласованной. Обычную полную цепочку
  подтверждает вторая статья. Готовый резерв на проверенном срезе равен нулю
  при цели шесть, NOIRLab 2541 готовится; горизонт источников 43800 часов включён.
  Заполненный резерв и бесконечная почасовая готовность не утверждаются.
- Проверены 74 локальные ссылки в восьми связанных документах, повреждённых
  ссылок нет; diff-check успешен. Версия согласована как 0.11.2; runtime-код
  в этом обновлении документации не менялся.

## 0.11.2 — 2026-10-29: доставка изображения сверена без повторной отправки

- Существующий пост ESA/Hubble POTW 2536a дважды найден после свежего reload
  ровно в одном экземпляре. Подтверждены полный текст, фотография 1920x1440
  перед заголовком, настоящий жирный заголовок и обычное тело; обе исключённые
  строки подписи отсутствуют. Исходный upload SHA сохранён отдельно от
  обработанных MAX пикселей.
- Одноразовая аудируемая native reconcile зафиксировала published/verified
  без publish/upload/Send. Исходная unknown observation и её ошибка сохранены;
  счётчик физической отправки остался равен одному. Слот получил факт доставки,
  адресат возвращён на паузу между отправками; остальные записи не изменялись.
- Дополнительно исправлено ожидание истории после reload: подпись может
  появиться позже редактора, поэтому её отсутствие ждёт общий предел 15 секунд,
  а лишнее совпадение сразу блокирует подтверждение. Это ожидание только чтения.
  Финальные 138 локальных браузерных проверок прошли; прежние 38 проверок
  транспорта также прошли. Полная qa-v17 из 2642 проверок предшествует этой
  узкой правке worker и не выдаётся за повторный прогон финального файла.
- Обе правки worker установлены атомарно без перезапуска API. При каждой
  установке business data 37 таблиц и журнал доставки сохранились. Версия
  Python остаётся 0.11.2 в том же наборе изменений.
- Postiz после длительного pending завершил собственную задачу со статусом
  ERROR, хотя MAX уже подтвердил сообщение. В журнале редакции честно
  сохранён awaiting_postiz; полная цепочка и освобождение очереди ожидают
  отдельной сверки статуса Postiz без новой отправки. Готовый резерв на этом
  этапе содержит одну следующую статью, целевой размер остаётся шесть.

## 0.11.2 — 2026-10-29: установлен worker чтения ленивого фото MAX

- Установлена узкая поправка `browser_worker`: прокрутка крупного placeholder
  или изображения выше точной подписи ограничена одним найденным постом.
  После ленивой загрузки повторно проверяются полный текст, положение,
  размер, пропорции, жирный заголовок и обычный основной текст. Заглушка сама
  по себе подтверждением не является.
- Добавлен точный HTTPS-host `i.oneme.ru` без wildcard и userinfo. Объявленный
  src и фактический currentSrc проверяются независимо, включая отказ при
  автоматическом HTTP→HTTPS upgrade браузера. Подписанный query не попадает
  в receipt proof; SHA исходного upload сохранён, SHA преобразованных MAX
  пикселей не утверждается. Старые origin и текстовые маршруты сохранены.
- Локально прошли 132 проверки receipt/изображения за 86,68 с и 38 прежних
  браузерных сценариев за 105,34 с, без ошибок и пропусков. В headless Chrome
  проверены длинная подпись, offscreen placeholder, фото 1920×1440, два reload,
  native bold, обычное тело и ровно один Send; опасные host/схемы и ложные
  изображения отклонены. Ruff и diff-check успешны.
- При установке одного worker API оставался онлайн, business data всех
  37 таблиц сохранены. Полная qa-v17 из 2642 тестов остаётся проверкой прежнего
  baseline; новый worker имеет отдельные 170 фокусных проверок. Инструкция
  адаптера дополнена контрактом receipt и no-Send reconcile.
- Нативная сверка уже отправленного сообщения ещё ожидается. Исходная попытка,
  её unknown и причина сохраняются до успешного штатного reconcile;
  повторного Send, upload или нового dispatch этот патч не разрешает.

## 0.11.2 — 2026-10-29: подтверждение лениво загружаемой фотографии MAX

- Первое иллюстрированное сообщение фактически появилось в MAX с жирным
  заголовком и новой подписью. Полный текст найден после двух reload ровно
  в одном экземпляре; прежние строки подписи отсутствуют. Повторного Send нет.
- Старое подтверждение ошибочно считало сообщение исчезнувшим: длинная подпись
  оставляла фото за пределами экрана в image-placeholder, а после прокрутки
  MAX показывал JPEG с точного HTTPS-host i.oneme.ru, не учтённого селектором.
  RO-сверка увидела 1920x1440 над заголовком; исходный upload SHA сохранён,
  пиксели после обработки MAX не называются побайтово исходными.
- Готовится узкая поправка чтения: прокрутка внутри точного сообщения для
  загрузки фото и разрешение наблюдаемого точного CDN-host. Заглушка сама
  подтверждением не является; размер, положение, пропорции, точный текст,
  жирный заголовок и обычное тело остаются обязательными. Unknown отправки
  будет сверяться существующим no-Send reconcile, без повтора публикации.
- До завершения сверки служебный dispatch остаётся unknown, Postiz QUEUE;
  следующий текст уже прошёл качество и сохранён как quality_ready.

## 0.11.2 — 2026-10-29: CAS развёрнут, тот же пост назначен с изображением

- Установлен Postiz `0.11.2-illustrated-cas` на закреплённой базе
  `0.10.8-reliability`. При замене образа все 114 записей и business data
  37 таблиц сохранились, тот же DRAFT остался неизменным. API агента не
  останавливался; обе compiled-копии browser provider сохранены.
- CAS разрешает только точные draft/schedule для одного DRAFT. Назначение
  сохраняет content, settings, group, integration и одно изображение;
  проверяются будущая дата UTC, expected hash и mutation lease. Шесть знаков
  дробной секунды Python поддерживаются без замены или округления даты.
  Опасные типы, изменённый snapshot, потоки и повторная публикация блокируются.
- На фактическом compiled guard прошла 81 проверка; отдельно успешны 8
  симуляций сборки и проверка реального snapshot Prisma с payload Python.
  Новые исходник и compiled hash закреплены в manifest сборки, как и старый
  образ с его preimage. Это проверки назначения, а не доказательство MAX Send.
- Доказанный HTTP 409 до контроллера разобран одной аудируемой сверкой:
  старый отказ сохранён, перевод и изображение не создавались повторно,
  новый Postiz post не создавался. После штатного start73 обычный обработчик
  успешно назначил тот же ESA/Hubble POTW 2536a.
- Свежий GET в 11:40 МСК подтвердил QUEUE на 11:43:52 МСК: прежние 3045
  символов, одно JPEG, точное согласование и pending dispatch, ноль attempts.
  Следующая ESA/Hubble POTW 2535a готовится независимо; известный отказ
  изображения другого источника сохранил отмену и не заблокировал подбор.
  Фактическая доставка нового формата в MAX пока ожидает отдельной сверки.
- Python остаётся 0.11.2 с прежними результатами qa-v17, без правок runtime.
  README и текущий статус VM обновлены. Восемь документов прошли проверку
  локальных ссылок; ограниченный аудит 474 публичных файлов не выявил
  приватных путей или строгих сигнатур ключей. Всю Git-историю заново не
  проверяли; подтверждение расписания не подменяет подтверждение доставки.

## 0.11.2 — 2026-10-29: исправление CAS при назначении поста с изображением

- Живой проход впервые довёл новый формат до DRAFT с одним изображением:
  перевод, независимый Ministral и LanguageTool завершились успешно.
  Назначение расписания получило HTTP 409 до изменения Postiz.
- Проверка установленного compiled guard показала причину: CAS принимал
  только type=draft и отвергал type=schedule до mutation/start. Изолированное
  выполнение именно установленного модуля подтвердило ноль bridge calls/leases;
  свежий GET сохранил тот же DRAFT, текст и изображение, без dispatch/approval.
- Готовится узкое разрешение CAS для schedule с сохранением одного точного
  поста, контента, изображения, адресата, версии и mutation lease. Штатный
  Python-код и его 124 runtime-файла остаются прежними qa-v17; проверка Node
  и фактическая доставка описываются отдельно после завершения.
- Существующий черновик не пересоздаётся, модели не пересэмплируются.
  Отдельная сверка доказанного отказа до контроллера сохраняет прежний отказ
  и позволяет только новое точное назначение того же черновика, без снятия
  настоящих sending/unknown. На время исправления общая пауза 72.

## 0.11.2 — 2026-10-29: установка пятилетнего корпуса с сохранением истории

- Полная qa-v17 прошла 2642 теста в 52 модулях за 826,73 с на изолированной
  PostgreSQL, без ошибок и пропусков. Это проверка исходников и fakes;
  фактическая доставка нового формата подтверждается отдельно.
- Python 0.11.2 установлен на VM, ready/autonomous после короткого перезапуска
  за 1,672 с. Все 113 записей сохранены; сверка business data 37 таблиц выявила
  только один ожидаемый startup Audit. Схема, модели, приватная конфигурация
  и прежний образ Postiz не менялись.
- По точному ответу владельца «До 5 лет» на паузе 70 изменён только возраст
  будущего источника: 8760 → 43800 часов. Прежние owner instruction сохранены;
  девять полных политик трёх источников для текстового формата, v1 и v2
  архивированы по hashes до изменения. Добавлен один Audit активации политики.
- Для 26 записей подтверждён exact policy replay. Остальные 87 исторических
  записей не реконструировались из этой текущей политики и сохранены без
  переоценки, повторной подготовки или изменения hashes. Отмены и источники
  остаются в дедупликации; лимит 350 слов и интервал 3600 секунд сохранены.
- Отдельный штатный start установил control 71 в 10:57 МСК. Началась подготовка
  ESA/Hubble POTW 2536a, изображение получено; перевод и дальнейшая проверка
  продолжаются. Фактическая доставка v2 в MAX и наполненный резерв пока не
  объявляются подтверждёнными.
- README и текущий статус VM обновлены. Восемь документов прошли проверку
  локальных ссылок, 472 публичных файла — ограниченный поиск приватных путей
  и строгих сигнатур ключей, без находок. Все 124 локальных runtime-файла
  совпали с замороженным manifest qa-v17; этот статический аудит не является
  полной проверкой всех возможных секретов в Git-истории.

## 0.11.2 — 2026-10-29: корпус пяти лет и устойчивый отказ изображения

- По прямому ответу владельца «До 5 лет» подготовлено расширение возраста
  источника до 43800 часов в прежних разделах NOIRLab/ESA/Hubble. Срок не
  меняет права, полные тексты, качество, интервалы или историю источников.
  Точные прежние политики сохраняются по hash для воспроизведения старых записей.
- Реальная подготовка v2 выявила расхождение: полная загрузка допускала 10 MiB,
  а 512 диапазонов по 8192 байта ограничивали Range четырьмя MiB. Бюджет теперь
  вычисляется из общего лимита (1280 диапазонов); ETag, два соединения, таймаут,
  однократность каждого диапазона и общий предел 10 MiB сохранены.
- Источник с известным отказом изображения до первой модели остаётся отменённым
  и использованным. Для проверки смысловых дублей нужен его полный сохранённый
  input, а не несуществующий журнал перевода; повреждённые доказательства и
  неизвестные исходы сохраняют блокировку. Проверки этого изменения продолжаются.
- Установленный 0.11.1 прошёл qa-v16: 2555 тестов в 50 модулях за 753.08 с,
  без ошибок и пропусков, на отдельной PostgreSQL. При установке 112 записей
  и business data 37 таблиц сохранились; ready после перезапуска за 1.60 с.
  v2 активирован отдельным Audit, затем start69. Новая фотография отклонена до
  моделей; опубликованным новый формат не объявляется. Сейчас общая пауза 70.
- Фокусные проверки NASA/science/смешанного подбора и нового pre-model dedup
  прошли 462 теста без ошибок/пропусков. На VM строгий RO replay прочитал все
  113 полных исходников, после чего отдельный аудит закрыл только незавязанный
  claim известной локальной ошибки корпуса. Все 113 записей и старый код ошибки
  сохранены; модели, source GET, Postiz и MAX при сверке не вызывались.

## 0.11.1 — 2026-10-29: подпись без архивной и машинной строк

- По новому прямому поручению владельца article-illustrated-v2 убирает обе
  указанные строки из будущих публикаций. Источник, CC BY 4.0, полный credit
  изображения, нейтральное обозначение адаптации и жирный заголовок сохраняются.
  Прежний v1 и текстовые подписи воспроизводятся без переписывания истории.
- Перед изменением сервер поставлен на паузу 68: новой внешней очереди нет.
  Первая подготовка v1 и её полный trace сохранены; опубликованным новый формат
  ещё не объявляется. Изменение версии согласовано в pyproject и __init__.
- Для установленного 0.11.0 qa-v15 прошёл 2247 тестов в 50 модулях за 639.59 с
  на отдельной PostgreSQL с fakes. Установка сохранила 111 записей и business
  data 37 таблиц; перезапуск добавил один startup Audit, активация один Audit.
  До нового поручения выполнялся start67. Это не доказательство доставки v2.
- Проверки, установка 0.11.1 и фактическая публикация нового формата продолжаются.
- Фокусная регрессия v1/v2 прошла 617 тестов: 512 проверок изображения/браузера
  и 105 проверок атрибуции, policy replay и полной цепочки на mocks. Подтверждены
  реальные native bold и reload в headless Chrome; это не доставка в MAX.
- Первую локальную запись v1 отменили отдельным точным аудитом после известного
  завершения моделей и нуля внешних объектов. Сохранены raw/trace и занятый
  источник; все 111 прежних записей неизменны. Освобождён только её старый claim.
- README и инструкция VM актуализированы; ещё шесть инструкций помечены как
  исторические. Проверены локальные ссылки, 470 публичных файлов и ограниченный
  набор из 64 неопубликованных коммитов/668 версий файлов: приватных путей и
  строгих сигнатур ключей не найдено, 20 URL-срабатываний — тестовые fixtures.
  Это не абсолютная гарантия отсутствия любых секретов во всей Git-истории.

## 0.11.0 — 2026-10-28: жирный заголовок в новом формате

- По дополнительному поручению владельца иллюстрированный пост использует
  настоящее жирное начертание заголовка в редакторе MAX, без буквальных `**`.
  Текст snapshot остаётся прежним; признаки берутся из подписанного заголовка
  и presentation contract. Основной текст должен остаться обычным.
- Точный qa-v14 без этой последней правки форматирования прошёл 2237 тестов
  в 50 модулях на отдельной PostgreSQL с fakes, без ошибок и пропусков.
  Production API оставался онлайн на паузе 66, все 111 записей и business data
  37 таблиц сохранились; исключались только runtime/ledger counters.
- В настоящем пустом редакторе MAX выполнена обратимая проверка: выделенный
  заголовок жирный, тело обычное, полный текст не изменён; затем composer
  восстановлен пустым после reload. Ноль загрузок вложений и Send, это ещё
  не доказательство публикации нового формата.
- Полная регрессия с новым форматированием и живая установка продолжаются.
- README и инструкция VM обновлены под кандидат 0.11.0 с явным отделением
  текущей VM 0.10.8 от ещё не установленного кандидата. В 470 публичных файлах
  не найдены приватные пути/строгие сигнатуры ключей, локальные ссылки проверены;
  это не объявляется полным аудитом всей Git-истории.

## 0.11.0 — 2026-10-28: иллюстрации научных статей и новая подпись

- По прямому поручению владельца подготовлен article-illustrated-v1: изображение
  перед текстом и нейтральное «Перевод и адаптация.» вместо машинной подписи.
  Полные credits, источник и лицензия сохранены; старый формат воспроизводится
  по прежним marker/policy hashes без изменения истории.
- Изображение выбирается по точному ID статьи из официального JPEG 2048x1536
  (при отсутствии такого файла — из объявленного Publication JPEG)
  NOIRLab/ESA/Hubble. Сохраняются полные права, HTML, credits и hash файла.
  JPEG проверяется до моделей: до 10 MiB/40 MP, длинная сторона от 1600 пикселей,
  короткая от 800; повтор неизвестной загрузки запрещён durable claim.
- Картинка связывается с reserve/variant/approval и сохраняется при Postiz schedule.
  Браузер сверяет крупное изображение над подписью после reload, без повторного
  Send. Доставленные пиксели после преобразования MAX не называются исходным SHA.
- Для сети VM добавлена ограниченная передача диапазонами HTTP с If-Match/ETag:
  до 512 диапазонов по 8192 байта, два соединения, без повторов диапазонов.
  Полный JPEG 1920x1200/1600376 байт реально получен на VM за 46 секунд;
  это проверка загрузки, не публикация. HTTP 401/403/429 останавливают источник.
- Только новый формат сохраняет две буквальные mailto-ссылки официального
  блока NOIRLab; письма не отправляются. Абзац источника не обрезается,
  прежний parser/replay остаётся строгим. Старый текстовый резерв не учитывается
  как готовый резерв формата с обязательным изображением.
- Пауза во время чистого подбора источника теперь закрывает только selecting
  claim без записи и моделей; новая ревизия управления, token, отсутствие
  bind/model history проверяются в одной транзакции. Bound/unknown не снимаются.
- Версия пакета согласована в двух файлах, новое поручение сохранено в AGENTS.
  Изолированные проверки и живая установка этого изменения ещё выполняются.

## 0.10.8 — 2026-10-28: установка постоянного исправления без остановки API на время QA

- Точный qa-v12 прошёл 1936 тестов в 43 модулях за 573.46 секунды на отдельной
  PostgreSQL с fakes: без failed/errors/skipped, все 462 staged файла неизменны.
  Production worker оставался онлайн. Сверка всех 37 таблиц сохранила business
  data; из равенства исключены только editorial_control.runtime и счётчики
  editorial_article_ledger.revision/updated_at. Это не исключение для records,
  approvals, dispatches, slots или истории.
- Пройдены 87 локальных Node-тестов, по 28 проверок настоящего compiled JS
  backend и orchestrator в образе. В изолированной сети обе копии провайдера
  прошли реальный отказ TCP → pending, затем только status локального HTTP
  fixture → completed. Ни модели, ни MAX этими тестами не вызывались;
  успешный fixture не объявляется живой доставкой или сбоем production.
- На VM установлен закреплённый образ 0.10.8-reliability и ровно 15 публичных
  diff-файлов Python/провайдера/тестов/документов/compose. Сначала обновлён
  провайдер при доступном API; затем на паузе 64 сохранены обе БД и runtime,
  исходники установлены с работающим API, выполнен короткий перезапуск Python.
  Source/import/distribution равны 0.10.8, схема 0008 без миграции. Все 108
  records и 37 business-таблиц при установке неизменны; перезапуск добавил
  только ожидаемый startup Audit. Приватная конфигурация сохранена.
- Установлены постоянные защиты: только типизированный отказ fetch сохраняет
  прежний pending провайдера; HTTP/auth/config/JSON и terminal отказы остаются
  ошибками. Отправитель закрывает просроченный отменённый слот в missed лишь
  после свежего точного Postiz ERROR, нуля attempts/receipt, отозванного approval
  и проверки всех привязок/leases под текущим fence. Dispatch sending/unknown
  или возможная доставка требуют сверки. Отменённая статья не восстанавливается,
  её источник остаётся использованным; занятые календарные часы пропускаются.
- Штатный start возобновил control 65: один worker, waiting_dispatch без ошибок.
  Сохранён тот же будущий QUEUE на 16:12:43 МСК, исходные текст/дата/approval,
  ноль attempts и отсутствие нового POST. Все 122 runtime-файла совпали с qa-v12.
  Публикация 15:12:42 МСК остаётся PUBLISHED; после перезапуска полный текст
  снова независимо прочитан в MAX дважды, по одному точному экземпляру.
- Обе новые compiled-копии дополнительно вызвали настоящий API status агента
  для существующей опубликованной и будущей записи: четыре проверки дали
  соответственно completed и pending. Выполнено ноль submit/Send; это живая
  проверка чтения статуса, а не новая публикация или искусственный сбой.
- После установки 0.10.8 сервер фактически доставил следующую новую статью
  в 16:12:55 МСК: Postiz PUBLISHED, один published attempt, без автоправок,
  шесть замечаний LT сохранены как advice. Интервал от прежней доставки —
  3612.324343 секунды. Полная сверка цепочки подтвердила все 122 runtime-файла
  0.10.8 и точную сохранность 87 прежних записей. Полный текст независимо
  прочитан в MAX дважды: по одному точному экземпляру. Это двенадцатая новая
  доставка после активации практичной рубрики; отдельное сравнение полного
  EN/RU не выявило существенного изменения смысла.
- Следующий точный pending назначен на 17:12:56 МСК. В снимке 16:31 МСК:
  110 records, 46 published, 57 cancelled, три quality_ready, один pending,
  одна новая подготовка, прежние human и failed. Пополнение резерва автоматически
  продолжается через MADLAD/Ministral без текущей ошибки; sending/unknown
  отправок и leases нет. Старые отказы не восстановлены. Production-сбой
  намеренно не создавался; недоступность сети/MAX всё ещё может задержать
  доставку, догоняющих пачек нет.

## 0.10.8 — 2026-10-28: устойчивость почасовой очереди при недоступности агента

- Провайдер MAX сохраняет pending при временном транспортном отказе агента.
  Повтор submit или отправки не выполняется; после восстановления продолжается
  проверка результата. Ошибки доступа, протокола и известные terminal отказы
  не подменяются успешной доставкой.
- Для точной отмены после Postiz ERROR подготовлено автоматическое закрытие
  слота только с доказанными нулём попыток, отозванным approval и отсутствием
  внешнего результата/leases. Исходный текст, отмена и дедупликация сохраняются.
  sending/unknown остаются заблокированы. Занятый час missed не используется повторно.
- Добавлена сборка трёх файлов провайдера поверх закреплённого готового образа
  без пересборки интерфейса. Версия Python согласована в обоих файлах.
  Адресные тесты, полная регрессия и установка этой версии ещё выполняются.

## 0.10.7 — 2026-10-28: проверка установки и освобождение несостоявшегося слота

- Полная регрессия qa-v11: 1885 passed в 42 модулях на изолированной
  PostgreSQL, без failed/errors/skipped. Все 455 staged файлов неизменны;
  37 production-таблиц с 108 записями и 254 core/runtime файла совпали до/после.
  Известный pending проверялся только чтением. Тесты использовали fakes и сами
  по себе не подтверждают работу моделей или доставку MAX.
- После закрытого backup обеих БД установлены шесть файлов 0.10.7.
  Source/import/distribution согласованы, схема 0008 без миграции. Все модели
  БД, 108 записей, pending/slot и приватная конфигурация сохранены точно;
  установка не запускала worker и не выполняла отправку.
- Установлена причина остановки после фактической доставки 10:10:50 МСК:
  пока агент был остановлен для исправлений, Postiz получил
  MAX_BROWSER_AGENT_UNAVAILABLE в 11:37–11:40 МСК. При запуске в 11:51:13 МСК
  sync впервые импортировал ERROR, отозвал approval и отменил dispatch без
  единой попытки отправки. Его pending-слот со старой control revision остался
  занят и блокировал следующие статьи. Время возникновения ERROR у Postiz
  отдельно не установлено; 11:51:13 — время наблюдаемого импорта.
- На общей паузе 62 и остановленном сервисе выполнена одна адресная сверка
  точного отменённого задания: свежий Postiz GET ERROR, неизменные текст/дата,
  отозванное согласование, ноль attempts и отсутствие leases/receipt доставки.
  Только просроченный слот переведён в missed со снятием active_target и новой
  Audit-записью; все 108 records и остальные 35 таблиц неизменны. Исходник,
  отмена, dispatch, approval и история сохранены; повторной отправки не было.
- Зафиксировано ограничение обслуживания: общая пауза агента не останавливает
  уже назначенную очередь Postiz. API агента нельзя останавливать при будущем
  QUEUE без завершения/сверки отправки либо согласованной остановки отдельного
  provider worker с проверкой внешнего исхода. Автоматический перевод
  sending/unknown в missed не добавлен; освобождение было одноразовым.
- Единственный серверный worker возобновлён штатным start 62→63. Следующая
  новая статья фактически доставлена в 15:12:42 МСК: один published attempt,
  Postiz PUBLISHED, точные approval/text/date/quality bindings. Кандидат без
  автоправок, Ministral и hard gates пройдены, пять замечаний LT сохранены
  как advice практичной рубрики. Полный текст независимо прочитан в MAX
  дважды: точное совпадение и ровно один экземпляр в каждой проверке.
  Это одиннадцатая новая доставка после активации рубрики; перерыв между
  10:10 и 15:12 не объявляется непрерывной почасовой работой.
- Следующий точный pending назначен на 16:12:43 МСК, ещё четыре записи
  quality_ready. Внешних мутаций при независимой сверке не было; отменённая
  статья не восстановлена, отправок догоняющей пачкой нет. Автоматическое
  восстановление подобного известного сбоя ещё не реализовано в 0.10.7.

## 0.10.7 — 2026-10-28: точность даты при возобновлении прежнего QUEUE

- После активации практичной рубрики сервер самостоятельно подтвердил десять
  новых доставок. SELECT-сверка показала ровно по одному slot/approval/dispatch
  и одному published attempt; интервалы 3610.994–3616.588 секунд. Старые 87
  записей сохранены точно. Резерв достигал шести дважды: 02:15:39 и 05:38:38 МСК.
  Первая и десятая публикации независимо прочитаны в MAX два раза каждая:
  точный полный текст, по одному экземпляру, при строгой сверке ожидающего QUEUE.
- Для пополнения найдены ещё семь допустимых полных подписей 250–350 слов.
  Штатными pause/settings/start изменён только мягкий предел 250→350,
  control 56→59. Старые тексты и утверждённая дата ожидающей публикации
  сохранены. При возобновлении обнаружено точное расхождение точности:
  native due 1793175051.701083 и Postiz GET 1793175051.701; попыток отправки нет.
- Исправлен только resume известного pending: binding, cadence и аудит
  используют исходную подписанную дату dispatch; наблюдаемая дата GET
  допускает разницу менее 1 мс и обязательно конечна. Approval, slot token,
  текст, даты в БД, rights/quality и неизвестные исходы не меняются. Нового POST,
  schedule или согласования этот путь не создаёт. Версия согласована в двух файлах.
- Первые 14 адресных regression-проверок прошли; добавлены ещё две проверки
  фактического интервала. Полная регрессия, установка и живое возобновление
  этого исправления на момент записи ещё не подтверждены.

## 0.10.6 — 2026-10-28: установка и явная активация практичной рубрики на VM

- Точный qa-v10 прошёл 1869 тестов в 41 модуле на отдельной PostgreSQL,
  без ошибок и пропусков. Все 454 staged hashes сохранились. Дополнительная
  сверка подтвердила неизменность 252 production core/config/env/metadata
  файлов и всех 37 таблиц целиком; 87 записей, пауза 55 и пустые operational
  counters сохранены. Это проверки с fakes, не реальные модели или MAX.
- После полного backup на VM установлены ровно 14 diff-файлов. Source и
  metadata равны 0.10.6; схема 0008 без миграции, образ Postiz прежний.
  Все таблицы, claims и приватная конфигурация совпали до/после установки.
  Установщик допускает замену только двух известных публичных .example.json;
  рабочие файлы config и policy установкой не заменялись.
- Отдельная одноразовая активация изменила только review_rubric и добавила
  точное новое поручение в owner_instruction базовой политики. Зарегистрированные
  NASA/NOIRLab/ESA политики получили hourly-practical-v1 только для будущих
  записей. Политика, приватный before image и hashes закреплены в Audit.
  Штатный ServerState.control возобновил control 55→56, затем запущен
  единственный серверный worker. Добавлены ровно два Audit; все 87 записей,
  старые отказы/unknown и адресаты сохранены точно. Replay старых критериев
  и повторная публикация старых источников не выполнялись.
- На момент запуска новый резерв ещё пуст и новая фактическая доставка MAX
  не подтверждена. Установка и успешные тесты не объявляются наполнением канала.

## 0.10.6 — 2026-10-28: практичные критерии почасового машинного перевода

- По новому прямому поручению владельца подготовлена отдельная
  hourly-practical-v1. Стиль, буквальные обороты, варианты имён и отдельные
  языковые ошибки становятся сохраняемыми советами LT. Для типизированных
  грамматических/орфографических замечаний действует бюджет
  max(8, ceil(N русских слов / 10)); URL, ранее доказанные термины и необязательные
  стиль/типографика его не расходуют. Невалидный LT и массовые ошибки блокируют.
- Новый более короткий промпт независимого Ministral сначала проверяет
  идентичность основного объекта и существенный смысл; числа, отрицания,
  центральные факты, причинность и направление остаются блокирующими.
  Противоречивое approved=true с непустыми issues не превращается в одобрение.
  Raw моделей и LT сохраняются; права, язык, ссылки, hard gates, два durable
  repair claims, exact approval/слоты/интервал 3600 секунд и дедупликация прежние.
- Рубрика выбирается явно в политике только для будущих записей, с привязкой
  record/attempt/Audit, prompt hash, evidence и повторной независимой проверкой
  изменённого текста. Прежние markerless и meaning-first-v1 записи сохраняют
  старые критерии. Пример политики выключен; массового восстановления нет.
  Версия согласована в pyproject и __init__, поручение добавлено в AGENTS.
- Старый кандидат 87 завершился not_repairable и отменён без внешнего состояния.
  Read-only сверка выявила ложный semantic approved: телескоп Gemini South
  превратился в созвездие, а предупреждение модели не стало отказом. Это
  ограничение рецензента сохранено в истории; новый промпт отдельно проверяет
  основной объект. По переходному watch control поставлен на паузу 54→55
  только после завершения моделей; 87 записей, все отказы и старый unknown
  сохранены, активных отправок, slots, моделей и leases нет.
- Проверки модуля качества: 316 passed; после уточнения бюджета и точного
  replay свежего scientific evidence отдельно 29 практических тестов passed.
  Дополнительно прошли 95 проверок автоматической политики/коррекции и 8
  итоговых новых сценариев, включая полную fake-цепочку до однократной доставки
  и паузы. Ruff и diff-check успешны. Полная изолированная
  QA, установка, активация новой политики, наполненный резерв и новая
  фактическая доставка MAX на момент этой записи ещё не подтверждены.

## 0.10.5 — 2026-10-28: короткие полные исходники для наполнения резерва

- Ограниченная подготовка NOIRLab iotw2619a завершена известным
  not_repairable после семантического approved и трёх словарных замечаний LT.
  Запись отменена штатно без DRAFT/approval/отправки; полный исходник, перевод,
  проверки, ответ Qwen и занятый источник сохранены. Повтор не выполняется.
- Read-only аудит третьей страницы NOIRLab выполнил десять различных GET
  без повторов и нашёл семь новых полных подписей 182–244 слова. Повторно
  проверены parser, terms/rights hashes, текущие политики, все 86 записей,
  исключения и пятиграммы; между новыми кандидатами overlap не выше 0.251.
  Семь исходников не объявляются семью проверенными переводами.
- Для следующего подбора штатными ServerState.control/settings под единственным
  worker lock изменён только мягкий max_words 500→250: pause 51→52,
  settings 52→53, start 53→54. Полный снимок БД после каждого этапа подтвердил
  сохранность истории и адресатов; добавлены ровно три записи аудита.
  Резерв 6/3/12/batch 3, права, полный текст, независимые Min/LT и все hard
  gates прежние. Прошли AST и проверки допустимого diff/защиты истории.
- Временный API-only обработчик остановлен, запущен единственный обычный
  серверный worker. Исторические отмены не восстанавливаются. Подтверждённого
  нового перевода в резерве и новой фактической доставки MAX пока нет.

## 0.10.5 — 2026-10-28: проверка полного ответа редактора и возобновление подготовки

- На границе кандидатов сохранены пауза 50, все 85 записей, отказы и прежний
  неизвестный исход. Для будущих запросов Qwen настроены max_tokens 4096,
  response_format=json_object и reasoning_effort=none; thinking=false и
  прежний sampling сохранены. Таймаут клиента поднят с 600 до 1200 секунд.
  Независимый Ministral, MADLAD/его contract и SHA, сегменты 600 символов,
  права, hard gates и два durable claims не менялись. Приватные before images
  и точные CAS receipts сохранены.
- Синтетическая живая цепочка ArticleRepair V8 → независимый Ministral →
  LanguageTool/hard gates прошла. Настоящий wire подтвердил параметры запроса,
  полные SSE-ответы stop без reasoning: Qwen 93 токена/73 секунды, Ministral
  138 токенов/94 секунды. Выполнено ровно по одному запросу каждой модели;
  статей, DRAFT, согласований и публикаций этот тест не создавал.
- Первое диагностическое обращение отвергнуто локальным посредником до
  upstream POST: посредник не поддерживал stream=true. Это подтверждено
  точными config/process/FD/inode/timestamps, неизменным пустым каталогом
  обязательных claims и журналом OpenCode. Отдельная аудируемая сверка закрыла
  только этот синтетический claim как diagnostic_no_upstream. Исходные raw и
  completed=false сохранены; неизвестные исходы статей этим не снимаются.
  Для SSE-посредника прошли Ruff и 10 локальных fixture-проверок.
- Диагностические службы остановлены после завершения запросов, рабочий
  общий API восстановлен, перезапущен только проектный OpenCode. Control
  возобновлён 50→51 штатным ServerState.control под worker lock; служба
  отправки ещё не запущена. Все таблицы, кроме control и одной новой записи
  аудита, сохранены точно; все адресаты остаются на паузе.
- Начата подготовка одного полного ранее не использованного текста NOIRLab
  из сохранённых raw: 248 слов, 2257 символов, права/условия и вся история
  проверены заново, максимальное совпадение пятиграмм 0.2091 < 0.40.
  Используются штатные reserve claims, MADLAD и независимые проверки; сетевых
  повторов источника и возврата отменённых записей нет. На момент записи
  резерв ещё пуст и новая фактическая доставка MAX не подтверждена.

## 0.10.5 — 2026-10-27: проверенная установка V8 на VM

- Точная qa-v9 прошла 1832 теста на отдельной PostgreSQL, без ошибок и пропусков.
  Все 451 staged hashes и рабочие данные production до/после QA совпали.
  Выполнялись 39 модулей с fakes, реальные модели и MAX тестами не вызывались.
- Для строгого baseline 0.10.4 собран отдельный ops-архив из qa-v8 с заменой
  только двух уже установленных документов; код и тесты остались байтово
  прежними. На VM подтверждены 120 core hashes и оба документа. Исторические
  отклонения вспомогательных файлов перечислены отдельно, массовой синхронизации
  не было. Тело прежнего CHANGELOG дополнительно сверено без изменений.
- После backup установлены ровно 12 diff-файлов .5. Source и metadata равны
  0.10.5, схема 0008 без миграции; все 37 таблиц, 82 записи и приватная
  конфигурация сохранены по hashes. Образ Postiz не менялся.
- Отдельная аудируемая активация перевела control 48→49 и запустила единственный
  серверный обработчик. Для новых исправлений действует article-repair-v8;
  старые raw, отказы, claims и неизвестный источник сохранены без переоценки.
  Профиль Qwen, сегменты 600, фильтр 500 слов и резерв 6/3/12/batch 3 не менялись.
- На момент установки quality_ready = 0 и новых подтверждённых доставок нет.
  Следующий этап — фактическая проверка нового кандидата и доставки в MAX;
  успешная QA и установка не объявляются наполнением канала.

## 0.10.5 — 2026-10-27: реальные ошибки и ошибочные предупреждения редактора

- В новом завершённом отказе Qwen назвал неверную форму научного термина
  допустимой стилистикой и отказался исправлять весь кандидат из-за спорных
  предупреждений Ministral. Исходный отказ, LanguageTool и текст сохранены;
  отменённая запись не возобновляется и заново модели не передаётся.
- Для следующих новых кандидатов подготовлен article-repair-v8: ошибочные
  или необязательные замечания одного проверяющего не отменяют реальные
  грамматические и лексические ошибки другого. Допускается точная по смыслу,
  грамотная русская перефразировка без удаления фактов, имён, чисел и ссылок.
  Корректный редкий термин не превращается в ошибку из-за словаря; невозможность
  безопасного исправления по-прежнему требует явного not_repairable.
- Протокол ответа, два durable claims, строгая защита от Latin-маскировки,
  исходники, независимые Min/LT, hard gates и exact approval остаются прежними.
  Контракты и промпты V3–V7 сохраняются для точного воспроизведения истории.
  Версия исходников согласована в pyproject и __init__.
- Локально: 42 проверки V8/Unicode прошли; историческая и автоматическая
  регрессия дала 370 passed и один сбой test fixture, который менял V7-файл
  вместо проверяемого нового V8. После исправления fixture все 7 адресных
  проверок прошли, включая сохранение старых отказов при изменении V7/V8.
  Ruff и diff-check успешны. Это проверки с fakes, без новых запросов моделей.
- Полная изолированная VM QA и установка этой версии ещё не выполнены.
  Рабочая 0.10.4 поставлена на паузу 48 между кандидатами; все 82 записи и
  отказы сохранены, активных моделей, отправок и leases нет.
  Новая фактическая доставка и наполненный резерв пока
  не подтверждены. Этот раздел не объявляет подготовку успешной публикацией.

## 0.10.4 — 2026-10-27: расширение подбора и профиль корректора

- Проверены сохранённые исходники и дополнительные официальные каталоги.
  При прежнем фильтре 350 слов новый короткий контент оказался ограничен:
  часть NASA совпадает с историей, два неиспользованных полных текста ESA/Hubble
  содержат 398/404 слова, но всего 2694/2913 символов EN. Фильтр подбора повышен
  до 500 слов через штатный API. Полный исходник сохраняется; окончательный
  предел 3500 символов, права, ссылки, числа, независимые Min/LT и дедупликация
  не менялись. При изменении сохранены все 79 записей по общему hash.
- Один новый Qwen-ответ завершился HTTP 200 за 490 секунд, но повторял отказ
  и оборвался внутри JSON-строки reason. Полный raw и новый request journal
  сохранены; чистый V7 replay подтвердил протокольный отказ до schema/QA.
  Источник отменён без повторного запроса и без внешнего состояния. Следующий
  кандидат завершился явным not_repairable и также остался в истории.
- На границе между кандидатами общий control поставлен на паузу 45 при нулевых
  моделях, отправках и leases. Для будущих Qwen-запросов применены temperature
  0.7, top_p 0.8, top_k 20, min_p 0 и presence_penalty 1.5 по
  [официальной карточке Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B/blob/3770784d47152821ff8b46455b3abc794854235b/README.md).
  max_tokens 2048, thinking=false, timeout 600 секунд и независимый рецензент
  сохранены. Приватный before image и точный diff подтверждают сохранность
  остальных настроек. Перезапущен только OpenCode данного проекта; проверен
  ответ /api/info версии 2.0.17, без inference. Настройки подбора записаны
  revision 46, цикл возобновлён revision 47. Прежние отказы не пересматривались.
- Дополнительно восстановлены два отсутствующих публичных benchmark-промпта
  из точного qa-v8 архива с exclusive create; все 120 проверяемых файлов
  runtime/prompts совпали с манифестом. Секреты и прочие файлы не заменялись.
- После запуска выбран новый полный текст ESA/Hubble. На момент записи резерв
  ещё пуст; новая фактическая доставка MAX не подтверждена. Эффект нового
  профиля оценивается обычными проверками, успешной публикацией не объявлен.

## 0.10.4 — 2026-10-27: снятие одной блокировки и запуск на VM

- По прямому поручению владельца неудачная подготовка с неизвестным исходом
  завершена как failed с model_result_unknown, её claim — abandoned_unknown.
  Источник остаётся использованным; повтор перевода или публикация этой записи
  запрещены. Исходная ошибка OpenCode, raw, единственная попытка коррекции,
  Model Audit и все остальные 76 записей сохранены. Отдельный Audit содержит
  точное поручение, границы исключения и hashes полного приватного before image.
  Первый контроль транзакции выявил ошибку сортировки снимка и полностью
  откатился; после исправления канонической сортировки применение подтверждено.
- Точная qa-v8: 1773 passed, без ошибок и пропусков в отдельной PostgreSQL VM;
  все 449 файлов исходников неизменны, production до/после тестов совпадает.
  Перед установкой сохранён и восстановлен один устаревший test-file baseline;
  это не меняло runtime или БД. Другие исторические отклонения вспомогательных
  файлов зафиксированы отдельно и массово не переписывались.
- После проверенного backup установлены 14 файлов .4. Source и metadata равны
  0.10.4, схема 0008 без миграции. Hashes всех 37 таблиц, 77 записей и приватных
  настроек совпали до/после установки. Образ Postiz не менялся. Отдельная
  аудируемая активация перевела общий control 43→44 и запустила единственный
  серверный обработчик; reserve target 6, low 3, maximum 12, batch 3 сохранены.
  Перевод идёт полными текстами сегментами до 600 символов, без overlap;
  права, независимые Min/LT, два repair claims, дедупликация и интервал доставки
  не менее 3600 секунд сохраняются. Прочие маршруты и desktop heartbeat выключены.
- На момент запуска quality_ready = 0; новая фактическая доставка MAX ещё не
  подтверждена. Установка и тесты не объявляются наполнением канала.

## 0.10.4 — 2026-10-27: смешанная латиница и сохранение сессий OpenCode

- В живом исправлении 0.10.3 обнаружен пробел: старый guard запрещал полную
  замену русского слова латиницей, но пропускал «Хорáлек» с латинской á внутри.
  Этот кандидат не опубликован; исходный отказ и обе коррекции сохранены.
  Новый article-repair-v7 блокирует полные и смешанные Latin-подмены до Min/LT.
  V3–V6 воспроизводят прежние raw/prompt/hash для аудита, V6 prompt неизменён;
  невалидный полный V7 response сохраняется как protocol_guard без повторов.
- Исправлен разрушительный finally session-адаптера: после timeout он прежде
  делал interrupt/DELETE и терял возможность получить результат. Новый приватный
  журнал сохраняет intent/prompt SHA до сети, создание/SID до generate, полный
  response/status до разбора и только затем разрешает обычную очистку успеха.
  Любой timeout/HTTP/JSON/empty/disk failure удерживает сессию без повторного
  запроса. Duplicate keys/NaN не считаются успехом. Symlink/junction не может
  направить приватный журнал в папку исходников; tuple/usage и stateless прежние.
- Локально: 17 новых Unicode tests, 332 смежных regression, 315 проверок
  исторических/current repair контрактов; journal и смежные модули — 418 passed,
  включая 35 новых cases. Ruff/diff-check успешны. Окончательная VM QA ещё нужна;
  0.10.4 не установлена и новой живой доставкой не объявляется.
- Рабочая 0.10.3 дошла до 77 записей: 41 cancelled, 34 прежних published,
  один исторический human draft и одна needs_attention. Qwen получил timeout;
  точный prompt восстановлен, но payload→SID связь и полный ответ утрачены.
  GET сессии даёт 404, список/SQLite пусты, логовый InterruptError связан только
  временем. Это не completed result. Сохранены forensic snapshots и исходные
  ошибки; claim остаётся blocked_unknown, повтор и протокольный карантин не делались.
  Общая пауза revision 43, DRAFT/approval/dispatch/leases новых публикаций нет,
  quality_ready резерв пуст. До разрешённой сверки/нового прямого решения
  владельца автоматический цикл не возобновляется.

## 0.10.3 — 2026-10-27: установка проверенного словаря на VM

- Точная qa-v7 прошла 1373 теста в отдельной PostgreSQL БД VM без ошибок/skips;
  все 445 staged hashes совпали, production revision 41 и 68 записей/claims
  сохранились. Пакет qa-v6 с двумя сбоями не устанавливался.
- После private backup установлены 13 diff-файлов относительно qa-v5.
  Source/installed metadata равны 0.10.3, схема 0008 без миграции. Все 37
  таблиц совпали по row-multiset hashes, runtime и прежняя история сохранены;
  проверена добавочность CHANGELOG. Образ Postiz не менялся.
- При запуске сверены три сохранённых первичных снимка. Отдельный Audit
  зафиксировал release activation source-bound-terms-v1 для новых кандидатов;
  все 68 старых записей остались без нового маркера и совпали по общему hash.
  Настройки и translation config с бюджетом 600 не менялись; semantic override
  не применялся. Общий control возобновлён revision 42, единственный server
  owner запущен. Прочие маршруты и desktop heartbeat не включались.
- Начался новый подбор. Резерв пока пуст, новая фактическая доставка ещё не
  подтверждена; успешная установка не считается проверкой публикации.

## 0.10.3 — 2026-10-27: исправление legacy-конструктора после VM QA

- Точная qa-v6 на отдельной PostgreSQL VM дала 1371 passed / 2 failed без skips;
  production revision 41, все 68 записей/claims и 445 source hashes сохранены.
  Оба сбоя обнаружили одну регрессию: конструктор проверки без record ошибочно
  открывал DB session, хотя новый словарь в этом legacy-пути выключен.
  Неуспешная сборка не установлена; failed receipt и log сохранены локально.
- DB/Audit binding теперь вызывается только для существующего record. Для новой
  durable-записи все проверки источника, marker и Audit остаются обязательными.
  Повтор локально: два прежних wiring-теста и 37 integration/tamper tests прошли;
  Ruff и diff-check успешны. Независимый read-only review не выявил ослабления.
  Для установки требуется новая точная VM qa-v7; живая доставка ещё не заявлена.

## 0.10.3 — 2026-10-27: проверенные научные написания без переоценки истории

- Живой новый ESA/Hubble-кандидат 0.10.2 сохранил ошибку Dove → «Голубые»;
  Ministral её не выявил, LanguageTool заблокировал текст, Qwen вернул
  not_repairable. Запись отменена без DRAFT/approval/dispatch. Сохранены
  начальный текст, исходное одобрение с warnings, LT и отказ; это не доставка.
  Цикл остановлен между кандидатами revision 41: 68 записей, ноль model claims,
  активных слотов, отправок и leases. Ошибочная версия не восстанавливается.
- Устранена причина части ложных орфографических блокировок: только три
  source-bound области Хаббл, Годдарда и конечные формы «звездообразующий».
  Первичные снимки ИКИ РАН/САО РАН получены HTTP 200, hashes закреплены;
  [границы и ссылки](docs/SCIENTIFIC_SPELLING.md). Это не новые источники статей.
  Требуются точные EN narrative/RU context, UTF-16 позиции и конкретный LT
  UnknownWord rule; для повторного Хаббла сохраняется именованный anchor.
  Raw LT остаётся полным; grammar, опечатки, смысл, прочие слова и права
  этим доказательством не снимаются.
- Отдельный source-bound-terms-v1 включён только для новых production automatic
  records и закрепляется в record/attempt/Audit до моделей. Маркер, source/input/
  policy/candidate hashes, record_id, полный EN/RU, review raw и LT raw связаны
  с trace/evidence и проверяются перед approval. Исторические human/recovery
  и записи без маркера сохраняют старый валидатор. Старые отказы не переоцениваются.
  Смешанный LT отказ по-прежнему требует адресной Qwen-правки и новых Min/LT;
  остаются два durable claim, запрет unchanged/unknown повтора и весь старый аудит.
- Локально: 123 теста узкого словаря и 37 финальных integration/tamper tests
  прошли; предыдущий combined regression 116 passed. Ruff чистый. Изолированная
  VM QA окончательной сборки, установка 0.10.3 и новая доставка ещё не заявлены.

## 0.10.2 — 2026-10-27: установка и запуск нового подбора

- Точная qa-v5 прошла 772 теста в отдельной PostgreSQL БД VM без ошибок/skips.
  Все 441 staged hashes совпали; production pause revision 39, 67 записей
  и reserve-claim history сохранены. В набор вошли 11 новых тестов ротации
  и два прежних теста независимого fallback; уточняется ранний счёт десяти.
- На безопасной паузе и остановленном server owner сохранён новый private backup,
  установлены 13 diff-файлов относительно qa-v3. Схема осталась 0008, все 37
  таблиц совпали по row-multiset hashes; рабочие config, cookies, данные и история
  не переписывались установкой. Source/installed metadata равны 0.10.2.
  Прежний текст CHANGELOG сохранён точным суффиксом новых записей.
- Отдельным Audit прямого поручения владельца начата проба `segment_chars=600`
  только для новых записей закреплённого MADLAD; прежний private config сохранён
  для отката. Общие настройки 6/3/12/3, фильтры, интервал и политики прежние,
  control revision 40. Benchmark A01 остаётся отклонённым изолированным опытом,
  старые статьи не восстанавливаются. Единственный server owner запущен;
  desktop heartbeat и прочие маршруты не включались.
- Новая фактическая доставка на момент этой записи ещё не подтверждена;
  резерв quality_ready пуст. Установка и успешные тесты не являются доставкой.

## 0.10.2 — 2026-10-27: смена источника между кандидатами резерва

- Прежний open_science вращал приоритет только по часу. После нескольких
  известных отказов резерв продолжал выбирать тот же источник до конца часа.
  В режиме article-reserve-v1 следующий подбор теперь начинается со следующей
  зарегистрированной политики после последней записи резерва. Исторические
  записи не меняются; начальный и прежний почасовой режимы сохраняют ротацию
  по часу. Права, фильтры, cursors, claim fencing и общая дедупликация прежние.
- Новые десять тестов проверили смену после отменённой/готовой/опубликованной
  записи, исторический хвост и неизвестный источник без изменения аргументов
  selectors. Ruff и diff-check успешны. Предыдущая точная qa-v4 прошла
  761 тест на отдельной PostgreSQL VM без skips; все 440 hashes и production
  pause revision 39/67 записей/claim history сохранены. Изменение ротации
  требует отдельного qa-v5 до установки.
- Единственная независимая Ministral/LT-проверка полного пробного A01 с
  бюджетом 600 завершилась отказом: изменено название конкретного кратера,
  потеряно отношение наложения высотной модели на снимок; сохранены также
  прочие исходные замечания. Полный raw не заменён одобрением. Это отдельный
  эксперимент без ledger mutation/approval/dispatch и без права публикации.

## 0.10.2 — 2026-10-27: явный размер фрагмента и проверка перекрытия

- MADLAD получил opt-in `segment_chars` 400–1400; отсутствие поля сохраняет
  прежние 1400. Другие переводчики не принимают уменьшенный бюджет. Остатки
  исходника не обрезаются; перекрытия и служебной разметки в рабочем маршруте нет.
  Новый режим сохраняет размеры, порядок и SHA запросов/ответов сегментов,
  pinned worker evidence и контракт в прежнем событии translation_returned.
  Согласования, Qwen claims, Ministral, LanguageTool, числа, ссылки и права
  не ослаблены; старые отклонённые записи не пересэмплируются.
- Отдельный экспериментальный planner/parser/stitcher проверяет центральные
  spans с соседним контекстом и точными маркерами, без fuzzy удаления текста.
  Production factory к нему не подключена. Одна живая ASCII-проба завершилась
  повторением маркеров до 1024 tokens: complete=false, известный length,
  248,91 секунды. Полные input/raw и hashes сохранены только в ignored runtime;
  новая разметка не подбиралась повторными запросами.
- Проверка замороженных двадцати статей без моделей: 19 подходят под строгие
  окна 400–600, одно предложение содержит 665 символов. На общих 19 текстах
  перекрытие требует 1,72 объёма входа и 80 запросов вместо прежних 36.
  Отдельный полный A01 переведён новым адаптером 600 без изменения production
  ledger: два body-запроса 474/157 символов, суммарно 41,73 секунды. Перевод
  содержит смысловые ошибки; завершение запросов не объявляется quality PASS.
- Целевые локальные проверки: 324 passed, два ожидаемых Windows skips для
  Linux pipe selector; Ruff и diff-check успешны. Production безопасно
  поставлен на паузу revision 39 между кандидатами, с нулём model claims,
  отправок и leases; сохранены 67 записей. Установка 0.10.2 и новая доставка
  пока не заявляются. Предыдущие тесты 0.10.1 не являются ими.

## 0.10.1 — 2026-10-27: установка и настройка полного научного исходника

- Точная qa-v3 прошла 435 тестов на отдельной PostgreSQL БД VM без ошибок/skips;
  437 staged hashes, production revision 36, 62 записи и reserve-claim history
  совпали до/после. Выполнена установка только шести diff-файлов относительно
  фактически установленного qa-v2; source/installed metadata равны 0.10.1.
- Сохранены повторные private backups. Все 37 таблиц editorial DB совпали по
  row-multiset hashes до/после установки; схема осталась 0008, миграции/старые
  согласования/конфигурация не переписывались. Образ Postiz 0.10.0 сохранён:
  UI этим патчем не менялся. Полный source regression: 350 passed.
- Read-only аудит шести неиспользованных полных подписей обнаружил четыре
  структурно корректных текста длиной 305/324/324/404 слова; два текста остались
  заблокированы прежней проверкой ссылок. При 180 и 300 словах кандидатов в этой
  выборке не было. На общей паузе штатно изменён только nasa.max_words 180→350
  с отдельным Audit доказательства; авторы/ключевые слова/рейтинг сохранены.
  Исходник не обрезается; hard limit русского поста 3500 символов, права,
  числа/ссылки, независимые Ministral/LT и все проверки качества неизменны.
- Цикл возобновлён revision 38 с прежним резервом 6/3/12/3. Первый новый подбор
  выполняется; живая доставка этой версии на момент записи ещё не подтверждена.

## 0.10.1 — 2026-10-27: безопасный обход неподдержанных карточек каталога

- Первый живой подбор 0.10.0 не создал статьи: NASA не нашёл подходящего текста,
  а сохранённые страницы ESA и NOIRLab содержали по одной карточке вне точного
  разрешённого URL-контракта и блокировали остальные карточки того же каталога.
  Цикл остановлен на общей паузе revision 36, 62 записи сохранены; активных
  подготовок, слотов, отправок и leases нет.
- Реализована узкая фильтрация чистых same-origin image-namespace карточек
  вне разрешённого маршрута с сохранением исходного HTML, hashes и отказа.
  Такие ссылки не запрашиваются. URL-контракт статьи, проверка прав, credits,
  исходного текста и машинного качества не расширяются; небезопасный URL,
  повреждённые каталог, пагинация и checkpoint по-прежнему блокируют источник.
- На сохранённых реальных каталогах осталось по 19 разрешённых карточек и
  одному сохранённому отказу; пагинация продолжается без сброса checkpoint.
  Целевые проверки: 34 passed; полный source regression и точный VM QA выполняются
  отдельно до установки. Новая живая доставка пока не заявляется.

## 0.10.0 — 2026-10-26: установка на VM и запуск резерва

- Точная сборка qa-v2 прошла 417 тестов в отдельной PostgreSQL БД VM без skips;
  hashes всех 437 staged-файлов до/после совпали. Production оставался на общей
  паузе: 62 записи, настройки и весь ledger совпали по hashes, внешних операций нет.
- Сохранены private PostgreSQL backups обеих БД, runtime и исходное состояние.
  На общей паузе установлены 32 изменённых публичных файла и миграция 0008;
  source/installed metadata согласованы на 0.10.0. Все прежние 62 записи, ledger,
  private config и TOPIC сохранены; прежняя история CHANGELOG осталась точным
  суффиксом новой, код прошёл строгую сверку baseline.
- Собран образ max-postiz-linux:0.10.0-editorial, SHA256
  782787e5cf1559d76d3c89e7f0804af68acd2e60e70bac96bec75ed963dc4587.
  Пересоздан только контейнер Postiz, БД/volumes/очереди сохранены. Новые UI и
  BFF прошли 44 проверки и сборку Next/TypeScript; все 29 stack-checks успешны.
- Отдельным Audit прямого поручения владельца включён article-reserve-v1 с
  настройками 6/3/12/3 только для новых задач open_science/max_test. Прочие фильтры
  сохранены, global control revision 35; человеческое согласование не использовано.
  Единственный server owner запущен, desktop heartbeat не включался.
- Новая живая доставка на момент этой записи ещё не подтверждена: проверяется
  первая подготовка/отправка. История и неизвестные исходы не переотправлялись.

## 0.10.0 — 2026-10-26: резерв проверенных статей и независимая отправка

- По прямому поручению владельца добавлен article-reserve-v1: настраиваемый запас
  quality_ready 6/3/12 и до трёх новых источников за проход. После двух известных
  неудачных Qwen-правок сохраняются отказ, raw и claims, выбирается другой источник.
  Отменённые и исторические записи не восстанавливаются и не переоцениваются.
- Подготовка моделей отделена от короткого прохода отправителя в одном серверном
  владельце; разные экземпляры ledger сливают только независимые records.
  PostgreSQL claims и publication_slots (миграция 0008) защищают подготовку,
  exact назначение и адресата от дублей, конкуренции, рестарта и lost claim.
- Готовый резерв локален до назначения: нет Postiz DRAFT, approval и dispatch.
  Перед DRAFT и approval повторяются права, source/input/trace/evidence/prompt
  hashes, независимые Ministral/LanguageTool и прежние hard gates. MADLAD и
  максимум двух адресных правок сохранены. Неизвестный внешний исход запрещает
  замену; проверенный MAX delivered_at сохраняется до сверки Postiz.
- В Postiz добавлены настройки запаса, его остаток, ближайшая отправка и отдельный
  статус подготовки. По умолчанию новая политика выключена; старые настройки
  читаются без изменения сохранённых исторических согласований.
- На действующей 0.9.5 найден известный отказ каталога: ESA включил comparisons
  URL, NOIRLab — ID без разрешённого суффикса. Они остаются запрещены. На границе
  парсинга каталога отказ теперь SCIENCE_SOURCE_CATALOG_INVALID с сохранённой
  причиной; блокируется весь такой каталог/источник, а независимые разрешённые
  источники доступны прежнему подбору. Повреждённый checkpoint не маскируется.
- Полный локальный прогон с изолированным PostgreSQL: 3091 passed, 4 платформенных
  skip Windows. После финальных проверок границ отдельно: science 332 passed,
  подготовка 19 passed и контроллер/атомарная доставка 25 passed с PostgreSQL.
  В отдельной PostgreSQL БД VM исходная сборка резерва прошла 85 тестов без skips,
  все 62 исторические записи и настройки до/после совпали. UI: 44 passed, strict
  TypeScript; Ruff и diff-check чистые. Изменённая обработка каталога требует
  повторного точного VM прогона до установки.
- Развёртывание и новая живая доставка 0.10.0 пока не подтверждены. Прежние живые
  проверки 0.9.5 и офлайн-проверки не считаются ими; результат установки будет
  добавлен новой записью. Сеть VPN восстановлена штатным перезапуском туннеля.

## 0.9.5 — 2026-10-26: проект резерва для почасовой доставки

- По новому запросу владельца описан переход от одного кандидата в час к
  отдельным подготовке, резерву quality_ready и слотам доставки. Предложены
  настраиваемые уровни 6/3/12 и немедленный выбор другого источника после
  двух неудачных адресных правок без сброса claims и прежних отказов.
- Разделены известный отказ до отправки и неизвестный внешний исход:
  замена не разрешена при sending/unknown/lease или возможной доставке.
  Сохранены независимые Ministral/LT, права, exact hashes, вся дедупликация,
  фактический интервал 3600 секунд и запрет догоняющих пачек.
- Проверены текущие guards server_cycle/article_cycle/automatic_policy:
  одна подготовка занимает час, долгий prepare синхронно занимает проход
  сервиса. В плане предусмотрены независимый короткий dispatch и проверки
  конкурентных claims. Это проект, runtime и его политика не изменены.
  Проверка документации: git diff --check; живые тесты новой схемы не заявляются.

## 0.9.5 — 2026-10-25: первая живая доставка MADLAD и сверка MAX

- Единственный серверный цикл самостоятельно выбрал NOIRLab Image of the Week
  `iotw2602a`, выполнил перевод `madlad400-3b-q4k-causal-v2`, hard gates,
  независимый Ministral и LanguageTool. Получены approved=true, issues=[],
  пять сохранённых advisory warnings и ноль нерешённых LT-замечаний.
  Эта статья прошла сразу: живой Qwen repair не требовался; ограниченная
  автокоррекция проверена тестами, но не выдаётся за выполненную на этой статье.
- Policy approval, DRAFT и отправка относятся к одной точной версии. Postiz
  post `cmvoax5an0000s29nyquzvrhk`, dispatch
  `14591ab4-c2f6-4c04-924f-dbd91b2730f1`: одна попытка published/verified
  25 октября в 23:52:08 Europe/Moscow, Postiz PUBLISHED с точными текстом и датой.
- Независимое чтение MAX в 23:54:16–19, включая перезагрузку, подтвердило один
  пост и посимвольное совпадение всех 1640 символов. SHA256 текста:
  `7a944f7020497f9fa9c635e192e3b5cd8ad5c798d057ffd9884c71365fd123e5`.
  Приватный проверочный скрипт первоначально считал вложенную DOM-обёртку
  отдельным текстовым узлом. Проверка ограничена единственным постом и его
  видимым literal-узлом; нормализация не заменяет сравнение. Первые неуспешные
  отчёты сохранены; production-публикация не повторялась и не редактировалась.
- Сохранены все 59 прежних записей; кроме отдельно аудированного карантина
  старого отказа остальные 58 совпадают по hash. Теперь 60 записей, 34 published.
  После доставки все пять адресатов paused, активных отправок, mutation leases
  и legacy intents нет. Серверный цикл остаётся включён; следующий подбор в
  00:00, следующая отправка не ранее 26 октября 00:52:09 МСК и только после QA.
- Исходные raw, traces, backup БД и доказательства остаются в ignored data.
  Калман и сглаживание вердиктов не добавлены. Итоговая проверка документации:
  git diff --check; ранее исправленные критические ветки — 414 passed на VM.
  Успех одной доставки не является гарантией ежечасного прохождения качества.

## 0.9.5 — 2026-10-25: проверка и установка на VM

- Первый полный VM-прогон: 2979 passed, 13 failed, один platform skip.
  Один отказ выявил описанный ниже private-path дефект; двенадцать —
  устаревшую recovery-фикстуру, смешивавшую V2 записи и V1 trace/context.
  Исправлена только фикстура, строгий runtime guard сохранён. Теперь
  отдельно проверяются согласованные V1/V2 и несовпадение их маркеров.
- Перепроверка исправленных веток и критической цепочки на изолированной
  PostgreSQL БД VM: 414 passed. Исходный полный отчёт и новый отчёт сохранены
  отдельно. Все остальные файлы сравнивались по SHA; Ruff и diff-check чистые.
- На общей паузе установлены только 14 изменённых публичных файлов; рабочие
  TOPIC, приватные настройки и история не заменялись исходными примерами.
  Source и installed package metadata согласованы: 0.9.5.
- Единственный старый полный Latin-mask отказ проверен без модели/HTTP,
  помещён в адресный карантин и отменён с сохранением failed claim/raw/часа.
  Все 59 записей сохранены, остальные 58 записи побуквенно совпали по
  каноническому hash. Новый переводчик выбран в конфигурации с Audit.
  Основной обработчик установлен на прежней общей паузе; публикация ещё
  не подтверждена и не считается результатом этих проверок.

## 0.9.5 — 2026-10-25: MADLAD и ограниченный цикл адресных исправлений

- По новому поручению владельца для automatic max_test добавлен точный
  `madlad400-3b-q4k-causal-v2`. Адаптер требует contract и SHA исправленного
  worker, весов, tokenizer и config каждого ответа; дефектный прежний alias
  не допускается. Исторический Hy и отдельные human-пути сохраняются.
- Отдельный production gateway использует постоянные артефакты и Python,
  запускает один собственный CPU worker на сегмент и освобождает его память
  до ответа. Нет fallback, повторов inference и согласования по health.
  Raw, claims и неизвестные исходы сохраняются в закрытом runtime.
- Связь VM с loopback gateway ограничена отдельным SSH forced command.
  Глобальный запрет port forwarding OpenMediaVault сохранён. Исходный
  сравнительный стенд, его отказы и исправленный Candle patch не переписаны.
  Для unified diff явно сохранены LF и значимые пробелы строк контекста.
- Сохранены независимые Ministral и LanguageTool, hard gates, два durable
  claim на адресное исправление Qwen, exact version approval, дедупликация
  всей истории и запрет повторения неизвестного/неизменённого отказа.
  Принятие кандидата и причины остановки отделены от предложений редактора;
  Калман, сглаживание оценок и повторные опросы ради passed не добавлены.
- Перед runtime-правками проверены 59 записей, отсутствие отправок/leases
  и точное сохранение исходных таблиц/настроек; сохранён закрытый PostgreSQL
  dump и архив runtime. Пакет согласованно обновлён до 0.9.5.
- Для старого полного отказа `ARTICLE_REPAIR_LATIN_MASK_FORBIDDEN` добавлен
  отдельный адресный карантин по прежнему exact trace/input/prompt/claim.
  Чистый replay обязан воспроизвести тот же отказ без модели и HTTP; старый
  failed сохраняется вместе с одноразовыми Audit. Таймаут, повреждённое
  доказательство, lost claim и внешнее состояние не снимаются. Текст не passed.
- Проверки адаптера/QA: 124 passed; исторических human/policy/repair путей:
  123 passed. Gateway на Linux: 28 passed, включая pipes и cleanup.
  Карантин и отрицательные проверки: 96 passed. Один технический EN→RU smoke
  через production-соединение завершился с EOS за 6,18 с; собственный worker
  выгружен до ответа. Это не статья и не доставка. Живая публикация и проверка
  автокоррекции на момент этой записи ещё не завершены; результат будет
  зафиксирован отдельной записью, без подмены тестов доставкой.

## 0.9.5 — 2026-10-25: проверка private-path в окружении с вложенными data

- Полный VM-прогон выявил обход проверки `state_dir` через `..`, когда
  родительский путь уже содержал `data`. Теперь компоненты `..` запрещены
  до разрешения пути; проверка разрешённого частного каталога сохранена.
- Расширенный Linux-прогон gateway: 30 passed, включая внешние каталоги
  `data`, корректный вложенный путь, pipes, неизвестный исход и cleanup.
  Исправлен только уже установленный новый gateway в простое; завершённый
  технический raw и claim сохранены, запрос модели не повторялся.
  Рабочая редакция всё ещё на паузе, отправок и leases нет.

## 0.9.4 — 2026-10-25: сравнение четырёх переводчиков завершено

- Завершены 80 выбранных попыток на двадцати одинаковых полных статьях:
  Hy 20/20, Hy с глоссарием 20/20, исправленный MADLAD 20/20, TranslateGemma
  16/20. Четыре ReadTimeout Gemma оставлены неподтверждёнными, без повторного
  перевода или фиктивной смысловой оценки. Семь старых MADLAD-попыток из
  дефектного backend сохранены отдельно и не подменены новым экспериментом.
- По сохранению фактов, PASS и скорости выбран MADLAD-400-3B Q4 на исправленном
  Candle как основа черновика: 10/20 без существенных искажений/пропусков,
  9/20 смысловых PASS со ссылками, медиана 4:26. У Hy — 3/20 и 8:47,
  у Hy с глоссарием — 6/20 и 12:04, у Gemma — 6/16 и 4:40.
  На общих шестнадцати статьях MADLAD также первый: 8 без существенных ошибок,
  7 PASS, медиана 4:12. Ограничения одного ИИ-оценщика и малой выборки описаны
  в `docs/TRANSLATION_20_ARTICLES.md`; это не универсальная точность модели.
- Все 76 полных кандидатов получили свежие LT-доказательства по exact RU
  при прежних hard gates и source-bound правилах. Всего один кандидат прошёл
  совокупность критериев стенда; это не новый Ministral verdict, policy approval
  или разрешение публикации. Русский текст MADLAD требует редактуры.
- Оценки сохранены до раскрытия owner-map. Сводка сверяет 80 уникальных
  task/source/candidate/terminal hashes, две исходные цепочки контрактов и два
  отчёта качества, без переписывания заголовков/истории. Raw, отказы, замечания
  и закрытый backup остаются в ignored data.
- Уточнён фактический startup: неизменённый native gateway делает один
  служебный перевод вне корпуса; все 20 MADLAD-статей тёплые по backend.
  Неточное описание отсутствия smoke сохранено в замороженном профиле,
  исправление оформлено отдельным доказательством. Замеры и ответы не менялись.
- Проверки: три Rust-теста, прямой/обратный patch check, четыре регрессии
  безопасного продолжения на MockTransport и фактические model/LT-прогоны.
  Финальный read-only контроль подтвердил прежние 59 записей, хеши шести
  таблиц и трёх настроек, ноль активных отправок/leases. Контроллеры завершены,
  частные порты свободны, общие inference-службы не перезапускались.
- Пакет и рабочий переводчик остаются 0.9.4/Hy. Управление сохранено в найденной
  паузе revision 31 с прежним `ARTICLE_RECONCILIATION_REQUIRED`; benchmark не
  устраняет этот отдельный производственный отказ и не подтверждает доставку MAX.

## 0.9.4 — 2026-10-25: исправлены causal-позиции лабораторного MADLAD

- В отдельной копии pinned Candle исправлены relative-position buckets
  quantized T5: encoder остаётся bidirectional, decoder использует causal
  формулу эталонного Transformers. Добавлены воспроизводимый patch и инструкция;
  рабочий Hy и публичный ArticleQuality gate не менялись.
- Три Rust-теста прошли: 1026 фиксированных эталонных значений и контрпример
  causal distance 16. Отдельный release binary собран с прежними locked/offline
  зависимостями; SHA-256 `7b3fd9c77e130992a9b233c30b26a0245b9bb4386a5ecc7250f244d90d4e97cd`.
  Прямой и обратный `git apply --check` прошли без изменения обеих копий.
- Исходные module/binary/Cargo.lock сохранены в закрытом backup. Повторная
  проверка SHA подтвердила прежние веса, tokenizer, config и worker. Старые
  MADLAD-измерения из дефектного backend сохранены отдельно и исключаются
  из сравнения качества; неопределённая седьмая попытка не переименована в passed.
- Для исправленной сборки заморожен отдельный профиль на тех же двадцати
  статьях, с прежними greedy/seed/лимитом, segmenter и числовым formatter.
  Три остальных профиля не переоценивались: проверена их точная неизменность
  при объединении двух контрактов без переписывания raw заголовков и цепочек.
- Живой новый прогон завершил первые четыре статьи без ошибок; полная оценка
  точности и скорости ещё не закончена. Это не интеграционная проверка MAX:
  публикации остаются на прежней паузе; согласования, история и защита от дублей
  не изменены.

## 0.9.4 — 2026-10-25: выявлен дефект изолированного MADLAD backend

- После трёх полных MADLAD-ответов и трёх отказов `length` проверены raw:
  одинаковые восьмисловные фрагменты повторялись до 71 раза. Это не основание
  снижать требования качества или увеличивать лимит ради принятия ответа.
- При сверке pinned Candle quantized T5 с эталонным Transformers T5 найдено
  неверное применение двунаправленных relative-position buckets к декодеру.
  Например, расстояние 16 получает bucket 10 вместо causal bucket 16.
  Эти измерения не позволяют сделать вывод о качестве корректного MADLAD.
- Остановлен только собственный контроллер стенда; его семь начатых MADLAD
  задач, raw, отказы и незавершённая седьмая попытка сохранены без перезаписи.
  Неизвестный исход не превращён в успешный перевод. Частные порты освобождены,
  общие inference-службы и рабочий переводчик не перезапускались.
- Перед остановкой повторная read-only сверка подтвердила прежние 59 записей,
  контрольные хеши шести таблиц и трёх настроек; активных отправок и leases нет.
  Публикации остаются на найденной общей паузе. Исправленный MADLAD-профиль
  ещё требует отдельного проверенного прогона; победитель пока не определён.

## 0.9.4 — 2026-10-25: продолжение остановленного сравнения переводчиков

- Проверена фактическая остановка стенда 24 октября в 05:13 МСК: сохранены
  20 полных переводов Hy, 20 Hy с глоссарием, пять TranslateGemma и один
  неопределённый исход TranslateGemma A06 после ReadTimeout 600 секунд.
  MADLAD до остановки не запускался; выбора победителя и полной оценки не было.
- По новому поручению владельца запущено отдельное закрытое продолжение
  только 34 ещё не начатых задач: TranslateGemma A07–A20 и MADLAD A01–A20.
  Исходный журнал и его ошибка сохранены побайтно. Любая прежняя начатая
  задача, включая timeout, исключена из повторного перевода.
- Продолжение использует неизменные корпус, prompt, веса, параметры и adapter.
  Для каждой новой статьи отдельный append-only журнал; неопределённый исход
  остаётся непроверенным и не превращается в model FAIL или passed. Перед
  переходом к другой статье завершаются только собственные процессы стенда.
- Проверки: совпали hashes замороженных входов, исходного журнала и бинарника
  MADLAD; частные порты свободны, общие модели спят. Четыре локальные регрессии
  на MockTransport проверили запрет повтора прежнего unknown, единственную новую
  статью, неизменность истории и отказ на повреждённую цепочку. Это проверки
  продолжения, не оценка точности моделей. Живой запуск достиг TranslateGemma A07.
- Рабочая конфигурация и пакет 0.9.4, проверки качества, дедупликация и общая
  пауза публикаций не изменены. Итоги точности/скорости остаются незавершёнными;
  неопределённый исход A06 должен учитываться в окончательном сравнении.

## 0.9.4 — 2026-10-23: изолированный стенд четырёх переводчиков на двадцати статьях

- По поручению владельца подготовлено сравнение текущего Hy, того же Hy
  с заранее заданным глоссарием, MADLAD-400-3B Q4 и TranslateGemma 12B Q4.
  До запуска заморожены двадцать полных текстов NASA/NOIRLab/Hubble,
  187 фактов и 62 термина; исходники и ответы остаются в ignored data.
- Добавлены отдельные runner, контроллер собственных процессов и loopback
  адаптеры с сохранением raw, хешей, ошибок, времени и завершённости.
  Рабочий Hy prompt/Translator и одинаковое числовое форматирование сохранены.
  Известный обрыв не пересэмплируется; неизвестный HTTP блокирует продолжение.
- Отдельный checker выполняет прежние hard gates, article-links-v2 и свежий
  LanguageTool; семантическое решение в нём явно pending. Подготовлены
  анонимные пакеты для независимой проверки полного EN/RU.
- Исправлены два подготовительных дефекта стенда: финальный управляющий EOS
  MADLAD больше не попадает в текст (полные token IDs сохранены); путь Python
  внутри venv не раскрывается в системный interpreter через symlink.
  Старые smoke, freeze и неудачный запуск до первого модельного HTTP сохранены.
- Проверки: 95 passed, один Windows skip из-за отсутствия права создания
  symlink; тот же сценарий на Linux входит в 19 passed controller tests.
  MADLAD собран с pinned Candle/locked dependencies и выполнил отдельный
  EOS-complete smoke; это не результат двадцати статей. Ruff и diff-check
  проходят. Полные живые замеры и выбор победителя ещё не завершены.
- Рабочие пакет/конфигурация остаются 0.9.4. Подготовка временно поставлена
  на общую паузу, контрольные хеши истории/таблиц/настроек сохранены.
  Ни публикации, ни approvals/dispatch, ни восстановление прежних отказов
  стенд не выполняет; после измерений обязательна повторная сверка хешей.

## 0.9.4 — 2026-10-23: результат проверки короткой статьи в 15:00 МСК

- Штатный VM-цикл выбрал новый полный текст NOIRLab в пределах 180 слов.
  Hy заменил десятичную точку запятой, потерял ссылку CTIO и допустил
  смысловые ошибки в названиях Магеллановых Облаков и положении Канопуса.
- Автоматический редактор восстановил только ссылку. Остальные ошибки
  сохранились; числовой валидатор изолировал завершённый ответ как известный
  отказ. Это `protocol_guard`, а не отрицательное решение модели. Новые
  Ministral/LanguageTool, DRAFT, approval и dispatch не создавались.
- Проверка показала: одного ограничения длины недостаточно для выхода на
  почасовую публикацию. Новые исключения, повторы и ослабления проверок
  не добавлены. Источник, raw, отказ и занятый час сохранены; активных
  отправок и leases нет. Фактическая публикация нового источника не достигнута.

## 0.9.4 — 2026-10-23: начальный режим коротких полных статей

- По поручению владельца приоритетом стала регулярная публикация без новых
  усложнений алгоритма. На рабочей VM предел отбора уменьшен с 400 до 180
  английских слов. Переводится полный подходящий исходник; обрезания текста нет.
- В текущей длинной статье ESA/Hubble редактор вернул `not_repairable` вместо
  исправленного текста. Исходный отказ, raw, источник и занятый час сохранены;
  статья не согласована и не отправлена. Новые recovery-пути не добавлялись.
- Настройка изменена через штатный API на общей паузе после закрытого backup.
  Readback подтвердил единственное изменение `nasa.max_words`; остальные
  фильтры, источники и Reddit-настройки совпали. VM-цикл возобновлён,
  следующий свободный календарный час — 15:00 МСК. Новых публикаций пока нет.
- Проверки смысла, чисел, ссылок, LanguageTool, права, история и дедупликация
  сохранены. Изменение только настройки не требует нового запуска моделей
  для прежнего отказа; его повторная оценка не выполняется.

## 0.9.4 — 2026-10-23: полные literal URL со скобками перед публикацией

- При сверке штатного цикла 10:00 МСК обнаружен дефект прежнего извлечения
  ссылок: закрывающая скобка внутри URL отбрасывалась, поэтому полный адрес,
  усечённый адрес и изменённый суффикс могли считаться одинаковыми.
  Отправка остановлена общей паузой до исправления. Начатый Hy завершился
  известным отказом качества; запись отменена с сохранением raw, исходника,
  занятого часа и остальных 55 записей. Повторных запросов модели нет.
- Новый `article-links-v2` сохраняет целые скобки, literal query, fragment
  и percent encoding. Повреждённый URL остаётся исходным повреждённым токеном
  для диагностики, а не исправляется кодом. Исторический v1 не переписывается.
- Будущие QA, автокоррекция `article-repair-v6`, доказательства и допуск к
  публикации используют точную новую версию. Связь записывается до Hy в
  журнале, attempt и Audit. Старые v3/v4/v5 промпты и replay сохраняются.
  Перед будущей отправкой дополнительно проверяются полные ссылки старого DRAFT.
- Сохранены проверки чисел, языка, смысла, Ministral/LanguageTool, история,
  дедупликация и интервал доставки. Перед правкой создан закрытый backup.
- Первый широкий прогон выявил пять сбоев совместимости восстановления RONI/MUR
  с новым контекстом ссылок; исправлена привязка staged/recovery trace к его
  исторической или новой версии, без нового решения Ministral. Старые failed
  claims, raw, исходники и запрет повторной remote mutation сохраняются.
- Повторный полный прогон текущего снимка на отдельной PostgreSQL БД VM:
  1231 passed, одна прежняя deprecation warning. Включены новые URL/QA/repair
  guards, политики, отправка, исторические human-пути и staged RONI/MUR recovery.
  Ruff и diff-check проходят; старые промпты побайтно сохранены. Фактическая
  публикация нового источника пока не подтверждена.

## 0.9.3 — 2026-10-23: точная диагностика потерянных ссылок для редактора

- В цикле 08:00 МСК Hy сохранил научные числовые значения, но потерял три
  narrative-ссылки. Цифры в URL вызвали числовой отказ. Редактор вернул точный
  прежний перевод; `ARTICLE_REPAIR_UNCHANGED` сохранил отказ без DRAFT,
  согласования или отправки. Этот исходник и занятый час остаются в истории.
- Новый `article-repair-v5` передаёт редактору точные исходные, пропущенные
  и посторонние URL. Отдельный промпт объясняет восстановление целого URL,
  включая числа внутри адреса. Приложение не дописывает потерянные ссылки.
  Старые v3/v4 промпты, контекст и доказательства сохраняются для точного replay;
  новые правила не переоценивают прежние отказы.
- Числа, ссылки, смысл, свежие Ministral/LanguageTool, запрет неизменённого
  повтора, дедупликация и интервал доставки сохраняются. Перед исправлением
  сверены отправки и leases, включена общая пауза и создан закрытый backup.
- Проверки: на отдельной PostgreSQL БД VM прошли 458 тестов парсера, карантина,
  автокоррекции, серверного цикла, политик, дедупликации и dispatch-only обработчика.
  Локально — 153 теста парсера, 86 тестов карантина/автокоррекции и дополнительный
  regression; Ruff и diff-check проходят. Четыре реальных старых raw воспроизведены
  чисто, с прежними отказами, без моделей и HTTP. Фактическая публикация нового
  источника пока не подтверждена и будет проверяться в следующем штатном цикле.

## 0.9.2 — 2026-10-23: продолжение после полного числового отказа редактора

- При сверке живого цикла обнаружена остановка после полного ответа редактора
  с `TRANSLATION_NUMBER_CHANGED`: из предложенного текста исчезло исходное
  эквивалентное значение в милях. Проверка обоснованно отклонила кандидат,
  но завершённый известный отказ не позволял продолжить следующие часы.
- Такой полный ответ теперь допускает только отказный карантин с повторной
  чистой проверкой сохранённого raw. Новая адресная одноразовая операция для
  прежнего `failed` требует общей паузы, точных claims, входа, промптов, источника,
  политики и отсутствия DRAFT, approval, dispatch и leases. Сохраняются старый
  отказ, raw, время, исходник и занятый час; повторного запроса модели нет.
- Числа, ссылки, смысл, LanguageTool и условия публикации не ослаблены.
  Таймаут, неизвестный исход и потерянный claim этим путём не снимаются.
- При разборе отдельного отказа Hubble найден корректно восстановленный URL,
  отклонённый из-за Markdown-обёртки. Новый `article-repair-v4` приводит только
  безопасные HTTP(S)-ссылки к прежнему обычному тексту перед diff, replay guard
  и всеми hard gates. Косметический повтор остаётся `UNCHANGED`; потерянный URL
  код не дописывает. Исторический v3 сохраняет прежнюю строгую интерпретацию;
  старые отказы и отменённые статьи повторно не оцениваются и не отправляются.
- Проверки: 415 тестов на отдельной PostgreSQL БД VM, включая парсер редактора,
  старый v3 replay, карантин, автокоррекцию, политики, дедупликацию и dispatch-only
  обработчик. Локально прошли 118 тестов парсера и 53 теста карантина; Ruff и
  diff-check проходят. Это отдельно от ожидаемой живой публикации нового текста.

## 0.9.1 — 2026-10-23: проверка живого подбора и продолжения после отказа

- На VM установлена версия 0.9.1; проверены hashes всех 400 публичных файлов,
  import/distribution версии и 29 эксплуатационных проверок. Postiz остаётся
  единственной панелью, прежний Hub выключен, desktop-автоматизация на паузе.
- Включён режим «Открытая наука». После адресного карантина первого полного
  отказа NOIRLab следующий штатный час в 01:00 МСК самостоятельно закрыл
  отклонённую запись и выбрал другую статью. Исходный URL и час не освобождены.
- Во втором переводе числовой gate обнаружил дроби с изменённой нотацией;
  автоматически вызван редактор. Его полный ответ также потерял исходную ссылку:
  новый протокол сам сохранил отказный карантин без вмешательства оператора.
  Ни один из двух кандидатов не получил DRAFT, approval или dispatch.
- Подтверждены все прежние 50 записей без изменений, неизменный старый JSON-журнал,
  базовая NASA-политика и прежние пять источников. В журнале теперь 52 записи;
  прежние 34 PUBLISHED и два DRAFT сохранены, отправок и leases нет, все адресаты
  paused между публикациями. VM-цикл включён, следующий штатный час — 02:00 МСК.
- Ограничение проверки: фактическая доставка материала нового источника пока
  не подтверждена. Отклонённые переводы не выданы за успешную живую публикацию;
  все исходники, raw и доказательства сохранены только в ignored data.

## 0.9.1 — 2026-10-23: завершённый отказ редактора при потере ссылки

- На первом живом тексте NOIRLab автоматический редактор потерял исходную
  ссылку. Строгая проверка остановила вариант до создания DRAFT; положительный
  ответ Ministral не заменяет проверку ссылок и LanguageTool.
- Полный известный ответ редактора с `TRANSLATION_REFERENCE_CHANGED` теперь
  допускает проверяемый карантин. Исходные raw, отказ, исходник и занятый час
  сохраняются; новых моделей, согласования или отправки карантин не вызывает.
  Следующий штатный час может продолжить подбор без догоняющей публикации.
- Для уже завершённого отказа добавлена отдельная одноразовая операция только
  на общей паузе: повторно проверяются сохранённый raw, все привязки и отсутствие
  DRAFT, согласований, отправок и leases. Неизвестный исход остаётся блокирующим.
- Проверки: 51 локальный тест карантина и автокоррекции; на отдельной БД VM —
  150 тестов связанных политик, подбора и dispatch-only обработчика. После
  сохранения всех прежних тестов карантина прошли ещё 128 проверок карантина
  и серверного цикла. Ruff и diff-check проходят. Живая доставка этой
  отклонённой статьи не заявляется.

## 0.9.0 — 2026-10-23: дополнительные научные источники и отдельные политики прав

- По поручению владельца добавлены полные научные тексты NOIRLab Image of the
  Week и ESA/Hubble Picture of the Week. Проверены официальные условия CC BY
  4.0, разрешающие переводы и повторную публикацию. Медиа не загружаются.
  Attribution, источник, лицензия и машинное редактирование включены в точный
  согласуемый текст; их утрата или изменение блокируют согласование.
- Для новых источников политики выводятся из неизменной NASA-политики с точными
  source ID, разделами URL и доказательствами прав. Общие target, рубрика,
  час и лимиты доставки прежние. Новые права требуют полного разрешения
  хранения, перевода и публикации; неизвестный источник не получает NASA-политику.
- Сборщик сохраняет полный narrative, все HTML-ссылки, credits, исходные HTML
  и контрольные суммы в ignored data. Условия сравниваются с проверенным
  смысловым текстом; их изменение останавливает источник. Прежние исключения,
  отменённые записи и межисточниковые повторы участвуют в общей дедупликации.
- В Postiz добавлен режим «Открытая наука» с общими фильтрами авторов и слов.
  Приоритет источников вращается по часу. Известный read-only отказ одного
  источника позволяет проверить другой; ошибки целостности, пауза и потеря
  лидерства останавливают цикл. В час переводится не более одной новой статьи.
  Неизменённые отказы не пересэмплируются; автокоррекция, Ministral и LT прежние.
- Закрыты индивидуальные исключения прав в credits, narrative и служебных
  блоках, включая NC, ND и personal use. Сохранённое доказательство повторно
  принимается только при точном совпадении полного неизменяемого содержимого.
  HTTP 401/403/429 или challenge сохраняет запрет источника без повторов.
- Конфигурация новых HTML-источников использует встроенный профиль
  `server_science`; общий сборщик отклоняет его до HTTP. Проверяется установка
  полного примера по действующей схеме и закрыт обход строгого импортера.
- На VM обнаружено зависание повторно используемого HTTP-соединения после
  успешного каталога. Для этого сборщика GET используют отдельные соединения
  с чтением до 60 секунд, без повторов, смены UA/proxy или обхода ограничений.
  Проверены шесть настоящих GET: оба каталога, полные статьи и условия прав
  вернули HTTP 200; старые 50 записей не изменены, модели не вызывались.
- Проверки: 1204 регрессионных теста в отдельной PostgreSQL БД на VM;
  после окончательных исправлений — 406 целевых тестов сборщика, политик,
  атрибуции, подбора и общего импорта. В сборке Postiz прошли 43 проверки формы/SSR/TypeScript.
  Ruff и diff-check проходят. Это отдельно от проверки живой публикации.

## 0.8.1 — 2026-10-22: живая автокоррекция и повторный подбор будущих источников

- Подтверждён полностью автоматический цикл NASA SVS 5682: исходный перевод и
  первая содержательная правка отклонены LanguageTool, вторая правка прошла
  новые независимые Ministral и LT. Все исходные raw, отказы, замечания и два
  durable repair claim сохранены; повторной оценки неизменённого текста нет.
- Фактическая доставка — 22 октября в 13:20 МСК: одно policy-согласование,
  один dispatch и одна попытка, verified и Postiz PUBLISHED. Все 1355 символов
  сообщения в MAX точно совпадают с замороженным snapshot и текстом Postiz.
  После доставки все адресаты paused; история содержит 50 записей, в Postiz
  34 PUBLISHED и два прежних DRAFT. Приватные доказательства сохранены в data.
- Штатные последующие циклы продолжают проверять источник. В наблюдавшиеся
  17:00 и 23:00 новой статьи нет: разрешённый корпус использован или отсеян
  прежними ограничениями. Пустой час не считается доставкой и не вызывает
  восстановления отменённых записей, ослабления фильтров или догоняющей пачки.
- Исправлена отдельная ошибка checkpoint: будущая дата Search/Page API больше
  не заносит материал в список окончательно просмотренных. После наступления
  даты или исправления ошибочной даты источник проверяется обычным подбором;
  права, ссылки, тип, возраст, длина и дедупликация остаются обязательными.
- Добавлены изолированные проверки полного пути одной и двух автокоррекций
  через policy, тот же Postiz post, единственную отправку и последующую паузу.
  Отдельные регрессии проверяют обе будущие даты и сохранение отказов прав,
  небезопасной ссылки и неподдерживаемого типа. Фикстуры не считаются MAX.
- До обновления сверены нулевые отправки/leases, пауза адресатов и сохранена
  закрытая копия двух БД, исходников, настроек и evidence. На VM в отдельной
  PostgreSQL БД прошли 494 проверки; после уточнения порядка чтения даты —
  40 проверок окончательной версии. Локально прошли 38 проверок подбора и две
  проверки доставки; Ruff, diff-check и независимый review без замечаний.
  Исторические seen не сбрасываются: прежние отказы не восстанавливаются.
- На VM развёрнута согласованная версия 0.8.1, единственный серверный цикл
  возобновлён. Эксплуатационная проверка — 29 checks passed. Все 50 записей
  и исходный JSON побуквенно сохранены, отправок/leases — 0, все адресаты paused.
  Hub disabled/inactive, desktop-автоматизация не включалась. Следующая новая
  доставка зависит от появления подходящего разрешённого источника; пустые
  часы не обходятся повторным переводом или отправкой старого материала.

## 0.8.0 — 2026-10-22: ограниченное автоматическое исправление перевода

- По новому поручению владельца добавлен отдельный Qwen35-9B редактор после
  известного pre-DRAFT отказа Hy. Редактор предлагает содержательную правку по
  полному EN/RU и исходным замечаниям; каждый изменённый кандидат заново проходит
  независимые Ministral и LanguageTool. Hard gates, права, числа, ссылки,
  грамматика, дедупликация и фактический интервал доставки не ослаблены.
- Максимум две durable-попытки на запись в исходном текущем часу. Уникальный
  PostgreSQL Audit claim фиксируется до запроса модели; неизвестный исход,
  потеря claim, невалидный ответ и инфраструктурный сбой не разрешают повтор.
  Безопасный отказ редактора и прежний кандидат сохраняют отказ качества;
  занятый час и источник остаются в истории, следующий час не догоняет пропуски.
- Полные входы, точные замены, raw и traces сохраняются отдельно в ignored data;
  проверяются hashes источника, политики, промптов, кандидатов и доказательств.
  Форматные изменения и подмена русских слов латиницей не обходят отказ.
  Создаётся один DRAFT той же записи, согласование по-прежнему выполняет policy.
  Незавершённый repair claim блокирует publish и policy approval.
- В живой изолированной проверке редактор исправил числовую нотацию, но не
  перечислил её в собственном списке правок; v1 честно остановился до Ministral
  и DRAFT. В контракте article-repair-v2 весь фактический diff вычисляется и
  проверяется кодом отдельно от сохранённых model_changes. Полнота аудита больше
  не зависит от второго пересказа модели; каждое заявленное изменение и цитата
  по-прежнему проверяются, новые hard gates/Ministral/LT обязательны.
- Для production выбран article-repair-v3 с простым плоским ответом title/body
  и вычисляемым кодом полным diff. Второй изолированный запрос v2 вернул сломанный
  JSON и также заблокирован без повторного запроса. Его raw сохранён; такой ответ
  не исправляется догадками и не считается одобрением. Новый плоский формат
  убирает ненужное дублирование текста; проверки смысла и грамматики прежние.
- Полностью сохранённый protocol-invalid ответ редактора получает отдельный
  аудируемый карантин без повторного запроса и без DRAFT/approval. Статья сохраняет
  исходный отказ и закрывается только после истечения часа; новый источник
  выбирается обычным путём. Повреждённый proof, таймаут, отсутствие ответа,
  неизвестный исход и потерянный claim сохраняют общую блокировку.
- Живая независимая проверка сохранённого изменённого Qwen-кандидата: новый
  Ministral approved=true, свежий LT оставил unknown-word «микрограммам».
  Результат ARTICLE_QUALITY_REJECTED сохранён, словарь не расширен, отправки нет.
  Это проверка реальных моделей/LT без DRAFT, не новая доставка MAX.
- Перед изменениями VM сверены нулевые active dispatches/leases и пауза всех
  адресатов; сохранены закрытые копии двух БД, настроек, исходников и evidence.
  На VM прошли 458 проверок, включая настоящую отдельную PostgreSQL БД,
  одноразовые claims, конкурентных вызывающих, одну DRAFT и отсутствие approval
  в корректоре. После финальной проверки exact context локальный набор 31 passed;
  независимый review, Ruff и diff-check прошли. Фикстуры не считаются доставкой.
- Развёрнуты согласованные source/import/distribution 0.8.0; финальный VM-набор
  exact-context/карантина — 31 passed, эксплуатационная проверка — 29 checks.
  Единственный VM worker возобновлён; неполный час обновления пропущен, следующая
  подготовка назначена обычным расписанием на 13:00 МСК. Desktop остаётся PAUSED,
  старый Hub disabled/inactive. Общий inference не перезапускался.
- Финальная сверка: 49 уникальных записей, все 42 прежние записи полностью
  совпадают, прежний JSON неизменён; 33 PUBLISHED и 2 старых DRAFT в Postiz.
  Все адресаты paused, active dispatches/leases — 0. Просроченный известный отказ
  5665 закрыт с сохранением источника, часа, raw и причины; восстановления нет.
  Новую доставку MAX этот запуск не подтверждает. Положительный путь коррекции
  проверен изолированными тестами; живой проверенный кандидат остался отклонён LT.

## 0.7.2 — 2026-10-22: подтверждённая доставка и актуальная ошибка панели

- Через единственный VM worker выполнена новая доставка NASA SVS 5666:
  22 октября в 07:56 МСК, один Postiz ID, одно policy-согласование и одна
  попытка dispatch. Подтверждены verified, Postiz PUBLISHED и точное совпадение
  всех 2593 символов фактического сообщения MAX, включая источник и подпись.
  Все адресаты после доставки вернулись на паузу; история содержит 47 записей.
- Первый Hy-кандидат сохранён с отказом. Перед DRAFT исправлены проверенные
  по EN замена миль километрами, пропуск причинности, неточная отсылка к
  воздействию пожаров и замечание LT. Изменённый кандидат прошёл новые Ministral
  и LanguageTool; прежний raw, предупреждения и отказ не заменялись одобрением.
- Успешная проверка готовой версии и подтверждённые healthy pending/verified
  PUBLISHED очищают прежнюю текущую ошибку панели. Unknown, rejected, failed,
  неполная сверка и инфраструктурные ошибки сохраняют блокировку и диагностику.
  Исторические ошибки записей, raw и доказательства не меняются.
- До переключения кода повторно проверены нулевые активные отправки/leases,
  общая пауза и создана закрытая копия обеих БД, исходников и доказательств.
  На VM прошли 98 проверок контроллера, общей паузы, гонок и dispatch-only worker
  в отдельной БД; локальный набор контроллера — 71 passed, без суммирования
  пересечений. Независимый review, Ruff и diff-check прошли.
- Эксплуатационная read-only проверка VM: 29 checks passed. Новый сервис включён,
  прежний Hub выключен; desktop automation остаётся PAUSED. Postiz сохраняет
  прежние 2 DRAFT и 32 PUBLISHED. Новых вызовов inference эта проверка не делала.
- Возвращён широкий подбор NASA без фильтра одной тестовой статьи; настраиваемый
  предел исходника — 400 слов, прежний предел поста — 3500 символов. Сервер
  самостоятельно начал следующую уникальную статью 5669 в текущем часу.
- Продолжение подтверждено второй фактической доставкой: NASA SVS 5669,
  08:56 МСК, одна попытка, verified и Postiz PUBLISHED. Все 3046 символов
  сообщения MAX точно совпали с согласованным snapshot. Фактический интервал
  двух новых доставок — 3610,51 секунды. Содержательно исправленный кандидат
  повторно прошёл Ministral и LT, исходные отказы сохранены.
- Финальная сверка: 49 уникальных записей, все 42 прежние записи совпадают
  полностью, исходный JSON неизменён. В Postiz 33 PUBLISHED и 2 прежних DRAFT;
  активных отправок и mutation leases нет, все адресаты paused. Глобальный
  VM-цикл включён. Следующая статья 5665 остановлена известным pre-draft отказом
  качества без отправки; её отказ и занятый час сохранены, следующий час — 10:00.

## 0.7.1 — 2026-10-22: честный отказ Hy и окно исправления текущей статьи

- Живая сверка обнаружила четыре отказа после переноса: Hy не принимает
  repair feedback и кэширует exact RU. Удалены две фиктивные попытки того же
  неизменяемого перевода; содержательный отказ, raw и замечания сохраняются.
  Переводчики с настоящим изменением кандидата сохраняют прежние три попытки.
- Известный pre-draft отказ текущего часа сохраняется для разрешённой адресной
  правки через `prepare --retry-record --candidate`. Автоматическое закрытие
  происходит после истечения часа. Уже отменённые записи не восстанавливаются;
  invalid review, инфраструктура, unknown и начатые мутации не снимаются.
- Закрыт обход отказа первичного Hy через операторский кандидат: канонический
  полный trace связывает отклонённый текст с записью, исходником, входом и
  промптом. Неизменённый текст, пробелы/переносы и нормализация Markdown-ссылок
  не разрешают новый опрос Ministral. Неполное доказательство блокирует повтор;
  содержательная правка требует новых Ministral и LanguageTool.
- Такой же запрет форматного повтора распространяется на последующие
  отклонённые операторские кандидаты. Для новых попыток сохраняется отдельный
  replay hash; прежние exact/raw hashes не меняются. Старые попытки без этого
  поля требуют связанного канонического trace и при его отсутствии блокируются.
- До runtime-изменений проверены отсутствие активных отправок/leases и общая
  пауза; сохранены закрытые копии обеих БД, исходников, настроек и доказательств.
- Проверки quality/dedicated/recovery: 384 passed, включая чувствительные
  регрессии числа вызовов Hy и запрета повторной оценки неизменного отказа.
  Контроллер: 58 passed. Новый набор защиты отказов: 35 passed, включая
  23 повреждения доказательств и повторы последующего кандидата. На VM проверены
  268 различных регрессий в отдельной БД: после исправления тестового переноса
  строки все 35 replay-тестов повторно прошли. Ruff и diff-check прошли.
  Это изолированные проверки без живых вызовов моделей и внешних публикаций.
  Полная новая доставка в MAX этой записью ещё не подтверждается.

## 0.7.0 — 2026-10-22: ширина редакции в узкой панели Postiz

- Панель редакции ограничена шириной родителя: `width: 100%`, `min-width: 0`
  и `box-sizing: border-box`. Минимальная ширина сброшена только у локальных
  карточек, сетки, полей и обёртки таблицы; широкая таблица прокручивается
  отдельно. Глобальные стили и JavaScript не изменялись.
- Локально прошли сохранённые 40 контрактных проверок. Уже запущенная сборка
  выполнила 41 проверку с временным CSS-тестом, который затем удалён из
  исходников; основной набор остаётся из 40 проверок. Полные webpack,
  TypeScript и Next routes прошли, новый образ собран за 307 секунд.
- Работающие контейнеры и сервисы не перезапускались. Геометрия окна 555 px
  этой локальной проверкой не подтверждается: её проверяют в браузере после
  переключения образа. История публикаций и правила отправки не изменялись.
- После адресного переключения только Postiz проведена живая браузерная
  проверка: ширина панели и родителя совпадает (539,2 px в окне 555 px),
  правая граница не обрезана, кнопки и дата следующего цикла полностью видны.
  Серверный worker и его сохранённое состояние не перезапускались.

## 0.7.0 — 2026-10-22: переключение VM, сохранение истории и эксплуатационные проверки

- На VM включён единственный `max-postiz-editorial.service`; прежний Hub
  остановлен и отключён от автозапуска. Postiz использует новый внутренний
  bridge и нативную «Редакцию». Nginx и firewall закрыли 8090/8091; 8092 доступен
  только Docker, пользовательская панель остаётся на 4007. БД и volumes сохранены.
- В PostgreSQL точно перенесены 42 прежние записи. Исходный JSON, IDs, hashes,
  отказы, отмены и история 31 доставки сохранены; закрытые резервные копии обеих
  БД и всех приватных доказательств созданы до переключения. 29 read-only
  проверок работающей VM прошли, внешних мутаций при этих проверках не было.
- В браузере проверены сохранение настроек после reload, start/pause и новый
  owner-browser через Postiz с подключённым WebSocket. С Windows подтверждены
  закрытые 8090/8091/8092 и доступный Postiz 4007; чужой/анонимный доступ блокируется.
- Из сетевой и startup-диагностики удалена обязательность старого Hub. Старые
  setup-команды прекращаются до изменений при обнаружении миграции, чтобы
  не восстановить прежние nginx/auth/worker. Browser installer не включает
  остановленный обработчик. Основная инструкция — `docs/VM_EDITORIAL.md`.
- Статус показывает следующую границу часа или уже назначенную дату отправки;
  активные этапы очищают устаревшее время ожидания. Это изменение отображения,
  а не перенос даты или повтор запуска. Прошли 45 адресных controller tests.
- После контролируемого restart сохранились общая пауза и точная история;
  повторные 29 migration checks и 29 stack checks прошли. Цикл включён из
  Postiz: использованный час не повторился, следующий подбор показан на
  22 октября 02:00 МСК. Все адресаты остаются paused до разрешённой доставки.
- Изолированный прогон на VM: 373 passed; эксплуатационные регрессии:
  64 passed, 1 Windows symlink skipped; нативная панель: 40 контрактных
  проверок и полная сборка Next/TypeScript. Эти наборы частично пересекаются.
- Первый автономный живой подбор выбрал NASA SVS 5656. Hy вернул реальные
  ошибки перевода/орфографии; положительный Ministral не отменил отказ LT.
  Неизменный кандидат не оценивался повторно, raw/trace и использованный час
  сохранены; запись отменена без DRAFT/approval/dispatch. Это подтверждает
  защитную ветку, но не подтверждает новую доставку версии 0.7.0 в MAX.
- Сборщик Reddit подготовлен и проверен на фикстурах. Разрешённого живого API,
  OAuth и прав на внешние переводы пока нет; публикация Reddit не включена.

## 0.7.0 — 2026-10-22: явный WebSocket-путь входа в MAX

- Исправлена ссылка «Вход в MAX» в Postiz: установленный noVNC строит
  WebSocket URL от корня origin, поэтому ссылка явно передаёт
  `path=owner-browser/websockify`. Проверяется точный URL и использование
  общей константы в интерфейсе; маршрут без закрытого префикса не подставляется.
- Прошли 40 контрактных проверок локально и внутри нового образа, строгая
  проверка TypeScript, production webpack и Next routes. Изолированный
  контейнер без сети подтвердил исправленный путь в клиентском bundle,
  owner-browser 204 и сохранность трёх прежних provider/CAS модулей.
- Образ `0.7.0-editorial` пересобран за 267 секунд. Работающий контейнер
  Postiz, БД и сервисы не перезапускались; фактическое WebSocket-соединение
  после переключения образа этой проверкой ещё не подтверждено.

## 0.7.0 — 2026-10-22: внутренний сетевой маршрут новой редакции

- После точного переноса 42 записей новая API-only проверка обнаружила UFW-блок
  Docker→8092: прежнее разрешение относилось только к 8091. Добавлен отдельный
  prepare/retire-hub сценарий firewall: новый API допускается только из того же
  Docker CIDR; после проверки удаляются старые разрешения 8090/8091. SSH/VPN и
  пользовательский Postiz 4007 не изменяются. Проверены bash -n, API/owner
  отрицательные сценарии и реальный status MAX из существующего контейнера
  через новый bridge; 42 записи и их hashes совпадают, внешних мутаций нет.

## 0.7.0 — 2026-10-22: автономная редакция на VM и единая панель Postiz

- По прямому поручению владельца подготовлен серверный цикл без зависимости
  от desktop Codex: один PostgreSQL leader, ограниченный подбор NASA, прежние
  Hy → независимый Ministral → LanguageTool, exact policy approval и dispatch.
  Общая пауза проверяется также при прямом вызове прежних CLI.
- Управление и полный журнал статей перенесены в новые таблицы PostgreSQL с
  сохранением старых ID, hashes, trace, отмен, approvals и dispatches. CAS и
  authoritative marker запрещают потерю истории и возврат к старому JSON.
  Закрытая копия обеих БД и приватных данных сохранена до runtime-изменений.
- В Postiz добавлены нативные «Редакция», настройки, общая пауза/запуск,
  история/ошибки и защищённый вход в MAX. BFF проверяет cookie/owner/org/Origin;
  прежние CAS/provider guards сохранены. Образ 0.7.0-editorial успешно собран:
  39 контрактных проверок, webpack, полные TypeScript и Next routes.
- OAuth-сборщик Reddit поддерживает автора, ключевые слова, рейтинг/комментарии,
  давность, subreddit, bounded pagination, оригиналы crosspost и scoped права.
  144 адресных/совместимых теста прошли; живого одобрения и OAuth пока нет.
  Публикация Reddit остаётся закрытой до отдельной source policy и прав.
- Независимый review выявил гонку pause/approval, потерю fencing после stop
  и crash-gap marker; исправлены транзакционная проверка паузы, отозванный
  fence и восстановление marker. Локально прошли 147 chain checks и118 новых
  state/source checks; 4 PostgreSQL checks на Windows упёрлись в недоступную
  локальную БД и переносятся на изолированную БД VM. Это ещё не живая проверка
  миграции и доставки: результаты переключения фиксируются отдельной записью.

## 0.7.0 — 2026-10-22: проверка перед переключением VM

- На отдельной PostgreSQL БД VM прошли 373 проверки, включая новую миграцию,
  единственного владельца worker, CAS журнала и восстановление резервной копии;
  локально — 365 checks, отдельно финальный controller/NASA suite — 63.
  Один upstream Starlette/httpx deprecation warning сохранён как ограничение.
- Живой read-only probe восстановил полный корпус42/42, включая11 отменённых
  источников, и выявил отсутствие page_type в search API. Исправление сохраняет
  строгий type guard полной страницы; последующий probe нашёл полный новый текст
  за6 GET без claim/моделей/публикации. Bounded pagination использует отдельный
  PostgreSQL cursor и не застревает на первых30 результатах; новые arrivals
  проверяются первыми, количество запросов ограничено.
- Финальный Postiz image 0.7.0-editorial собран и проверен: 39 контрактных tests,
  webpack/TypeScript/Next routes, owner-browser204, строгие revisions. Прежние
  provider/CAS модули совпали с базой. Фазы и ошибки отображаются по-русски.
- Перед переключением сохранены14331 приватный файл доказательств и исходников,
  обе БД, конфигурация и nginx. Устаревшая Windows TEST_DATABASE_URL отключена;
  актуальная VM credential отличается, её менять не потребовалось. Переключение
  и фактическая новая доставка ещё не подтверждены этой записью.

## 0.6.25 — 2026-10-21, 08:06 МСК: проверка развёртывания и сохранённой паузы

- Commit ec10cd2 опубликован на GitHub и развёрнут на VM: 351 исходный файл
  совпал с manifest, source/import/distribution — 0.6.25. Перед заменой сохранён
  отдельный source backup, quiet guard подтвердил отсутствие jobs/отправок/leases
  и все пять paused. Образ Postiz 0.5.1 и runtime-настройки не менялись.
- На VM прошли 326 адресных quality/policy/protocol/RONI/link тестов за 20,08
  секунды; один upstream Starlette/httpx deprecation warning. Health — 28/28.
  Это изолированные проверки и эксплуатационная готовность, а не живая оценка
  исправленного перевода: новый Ministral/LT для 5586 не запускался.
- Heartbeat ACTIVE с точным сохранённым промптом 0.6.25, прежними расписанием и
  чатом. Отменённая 5586 не восстановлена: исходник, час и первоначальный отказ
  остаются использованными, повторной подготовки/публикации нет. Следующий запуск
  сначала сверяет dispatches и выбирает другой источник в свободном текущем часу.
  Подготовка по-прежнему зависит от работающего desktop Codex.

## 0.6.25 — 2026-10-21: точная проверка научного «пространство-время»

- В новой NASA SVS 5586 самостоятельно выявлены смысловые ошибки первого Hy:
  сжатие вместо спирального сближения, потеря ожидаемого обнаружения и роли ESA,
  неверная привязка размера орбиты, а также грамматика первой фразы. Первое
  одобрение Ministral этих ошибок не снимает; LT остановил кандидат, DRAFT,
  approval и dispatch не создавались. Все три внутренних cached кандидата,
  единственный raw/parsed Ministral и исходный отказ сохранены приватно.
- Независимо проверенный изменённый кандидат сохраняет полный EN и числа;
  исправляет фактические ошибки и две запятые. Вместо ложного LT «солнечные массы»
  используется эквивалентное отношение 0.4 массы Солнца. Буквальный numeric gate
  не менялся; неподанный вариант с десятичной запятой сохранён отдельно.
- Правильное «пространство-время» подтверждено первичной публикацией ТМФ на
  MathNet (tmf6729). Добавлена узкая квалификация exact source/RU context,
  MORFOLOGIK/misspelling/UnknownWord/TYPOS и UTF-16 позиции. Полный match и
  источник доказательства сохраняются; прочие замечания блокируют. Старые
  recovery, grammar/числовые/правовые guards и рубрика не расширяются. Независимый
  review выявил и закрыл попадание нового правила в общий saved-verdict путь:
  теперь default False, только два fresh meaning-first callsite ставят отдельный
  контракт; automatic evidence требует его точного значения и запрещает сочетание
  с protocol_recovery. Legacy и прежние научные recovery остаются без нового допуска.
- В 07:58 МСК запись 5586 закрыта только через cancel-preparation: времени
  занятого подготовительного часа недостаточно для исправления runtime и новой
  проверки Min/LT. Полные EN/RU, финальный исправленный кандидат и raw сохранены;
  источник, час, первоначальный отказ и попытки не сброшены. Независимый RO guard
  подтвердил отсутствие Variant/approval/dispatch/lease. Поздний retry и публикация
  не выполнялись; следующему свободному запуску нужен другой источник.
- Перед runtime сохранён закрытый backup 0.6.24 с обеими БД, журналом и
  настройками: jobs/активных отправок/leases нет, все пять адресатов paused.
  Версии source/package и сохранённый промпт обновляются согласованно.
- Windows: 273 quality-проверки, пять lifecycle/contract случаев policy и
  86 correction/recovery проверок прошли. В широком наборе прошли 216 случаев;
  единственная прежняя protocol fixture явно отделена от fresh marker, после
  чего все 15 protocol evidence тестов прошли. Два test doubles принимают новый
  keyword argument. Ruff, pip check, согласованные версии 0.6.25 и diff-check
  успешны; независимый review не оставил блокеров. Развёртывание проверяется
  отдельно: локальные тесты и исправленный кандидат не подтверждают живой перевод
  или доставку статьи 5586, которая остаётся отменённой.

## 0.6.24 — 2026-10-21, 07:34 МСК: проверка развёртывания загрузчика

- Commit 7a6c173 опубликован на GitHub и развёрнут на VM: все 351 исходный файл
  совпали с manifest, source/import/distribution — 0.6.24. После закрытого backup
  и штатного старта прежнего сервиса работает один dispatch-only worker; образ
  Postiz 0.5.1 не менялся. На VM прошли 164 адресных теста, затем 28/28 health checks.
  Короткий HTTP warm-up после старта завершился без дополнительного перезапуска.
- Новый штатный live fetch NASA SVS 5366 сохранил полный narrative и DOI ровно
  один раз: все четыре поля совпали с независимо разобранным DOM-эталоном.
  Старый input и доказательство потери ссылки сохранены приватно. Это подтверждает
  живую загрузку текста, но не его перевод или отправку.
- Последующий prepare правильно вернул STALE_SOURCE до claim и моделей:
  дата 19 сентября 2024 старше текущих 8760 часов. Дата и политика не менялись;
  ledger остался из 39 записей, новая статья и час не созданы. Следующий материал
  выбирается в действующем диапазоне дат с прежней дедупликацией.
- Read-only аудит подтвердил Brunei verified/PUBLISHED, все пять адресатов paused,
  отсутствие активных отправок и leases, один worker без рестартов и ошибок.
  Heartbeat ACTIVE, сохранённый промпт 0.6.24, прежние расписание и чат совпадают.
  Продолжение подготовки по-прежнему зависит от работающего desktop Codex.

## 0.6.24 — 2026-10-21: сохранение HTML-ссылок научного источника

- Brunei (NASA SVS 15084) опубликована в 07:09:11 МСК: один verified dispatch,
  Postiz PUBLISHED и полный фактический текст MAX сверены. Интервал после Salton —
  3661,07 секунды; все пять адресатов снова paused, активных отправок и leases нет.
- При проверке NASA SVS 5366 обнаружено, что общий HTML-очиститель оставлял
  подпись ссылки на научную публикацию, но удалял DOI href. Добавлен отдельный
  обработчик ссылок narrative в загрузчике NASA: видимый текст и HTTP(S) адреса
  сохраняются как Markdown для прежнего article-links-v1. Относительные ссылки
  разрешаются от канонической страницы; дополнительные запросы и медиа не нужны.
- Небезопасные схемы, userinfo, обфусцированные адреса, неоднозначные подписи,
  вложенные/дублированные/несбалансированные anchors блокируют загрузку явно.
  Общий clean_html, критерии качества и guards типа страницы, даты, прав и размера
  не менялись. Найденный независимым review пробел баланса тегов устранён до выпуска.
- Старый входной файл без DOI и доказательство дефекта сохранены приватно.
  Независимое DOM-представление исходника восстанавливает один exact DOI и все
  прежние видимые слова: 1363 → 1407 символов с Markdown. Это проверка сохранённого
  API, не живая загрузка новой версии и не подтверждение перевода или отправки.
- На Windows прошёл широкий набор из 253 проверок загрузки, форматирования,
  качества и цепочки статей. После финального исправления баланса anchors прошли
  76 адресных проверок, включая все 52 теста загрузчика. Ruff, pip check,
  source/import/distribution 0.6.24 и diff-check успешны; независимый review — без
  оставшихся блокеров. Перед runtime сохранён закрытый backup исходников,
  настроек, журнала и обеих БД 0.6.23; jobs/отправок/leases нет, все адресаты paused.
  Развёртывание и живой результат будут зафиксированы отдельно после проверки.

## 0.6.23 — 2026-10-21, 03:43 МСК: живая проверка RONI recovery

- Commit 2690c8e сохранён на GitHub и развёрнут на VM: 351 файл сверён,
  source/import/distribution 0.6.23. Postiz 0.5.1 не пересобирался; работает
  один прежний dispatch-only worker. На VM прошли 185 адресных тестов за
  27,19 секунды, один upstream warning; эксплуатационная проверка — 28/28.
- Read-only проверка фактического failed trace подтвердила точные источник,
  кандидата, промпт, два UnknownWord и положительный raw Ministral с пустыми
  issues. Затем один отдельный RONI recovery выполнил свежие hard gates и LT,
  квалифицировав только два точных научных названия. Исходные отказ, failed
  claim и raw/warnings сохранены; нового опроса модели не было.
- Один native CAS обновил тот же Postiz DRAFT. Полный EN/RU, ревизия 6,
  новый content/evidence/trace hash и точный remote текст проверены; состояние
  automatic_ready. Согласований и dispatches на этой стадии нет, все пять
  адресатов paused, активных отправок и leases нет. Это живая коррекция
  черновика, а не подтверждение его доставки.
- Будущие 04:06 МСК прошли preflight: интервал после фактической NISAR —
  3647,24 секунды. Назначение выполняется отдельно для нового exact hash.
  Heartbeat ACTIVE с точным промптом 0.6.23, прежними расписанием и чатом;
  подготовка по-прежнему зависит от работающего desktop Codex.

## 0.6.23 — 2026-10-21: название RONI в научной проверке орфографии

- NISAR (NASA SVS 5615) доставлена в 03:05:12 МСК: один verified dispatch,
  Postiz PUBLISHED и полный фактический текст MAX сверены. Интервал после
  предыдущей статьи — 3659,44 секунды; все пять адресатов снова paused.
- В новой статье NASA SVS 5685 исправлено реальное искажение: трёхмесячное
  среднее должно относиться к центральному месяцу, а не рассчитываться по
  одному месяцу. Исправленный текст получил положительный Ministral без issues,
  но LT остановил его на двух правильных «Ниньо», предлагая «Нино». Русская
  страница ВМО в разделе «Измерения» подтверждает точное название RONI.
- Добавлена отдельная узкая source-bound квалификация названия и отдельный
  одноразовый RONI recovery по полному trace и exact pending snapshot. Прежний
  MUR-путь не расширяется. Старые failed claim/raw/отказ сохраняются; нового
  Ministral нет, свежие hard gates и LT обязательны перед same-post native CAS.
  Отрицательные verdict, иные LT-ошибки, unknown и начатая remote mutation
  остаются блокирующими. Восстановление не назначает дату и не согласует отправку.
- До изменений runtime сохранены закрытый backup исходников, настроек, журнала
  и обеих БД 0.6.22; отправок, jobs и leases нет, все адресаты paused.
  Результаты проверок, развёртывания и живой коррекции будут записаны отдельно
  после завершения. Новый черновик ещё не является доставленной публикацией.
- До развёртывания прошли 313 quality/rubric/protocol проверок, 463 проверки
  цепочки публикации и 26 новых проверок RONI recovery. Ruff, pip check,
  version consistency и diff-check успешны; независимый code review блокеров
  не обнаружил. Это offline/mock проверки, не доказательство живой коррекции.

## 0.6.22 — 2026-10-21, 00:46 МСК: живая проверка исправленного черновика

- Код a93a9d3 сохранён на GitHub и развёрнут на VM: 349 файлов сверены,
  source/import/distribution 0.6.22. Postiz 0.5.1 сохранён без новой сборки;
  служебная проверка после старта прошла 28/28. На VM завершены 865 тестов
  за 259,82 секунды, один upstream warning; тесты не выданы за публикацию.
- Для NASA SVS 5600 полная trace-привязка проверена на фактическом pending
  snapshot. Одно отдельное recover-staged-spelling повторило hard gates и LT,
  квалифицировав только научный термин; исходный raw Ministral и два warnings
  сохранены побайтно, нового inference не было. Прежний failed correction claim
  и его отказ остались неизменными. Новый recovery claim завершён однократно.
- Один native CAS обновил тот же Postiz DRAFT; полный исправленный текст,
  evidence/trace hash и revision 6 сверены. Возвращён automatic_ready с hash
  29dc5337a8d2913b81b266fc65c5e19806002455ce7b9c65670e45c9bd4d5248.
  Ни approval, ни dispatch на этом этапе нет, все пять адресатов paused,
  активных отправок и leases нет. Источник, исходный час и дедупликация сохранены.
- Read-only preflight подтвердил будущие 01:03 МСК и интервал 3650,11 секунды
  после фактической PACE; scheduling и approval выполняются отдельно после этого
  результата. Это подтверждение подготовки, не доставки следующей статьи.
- Heartbeat ACTIVE с точным промптом 0.6.22 и прежними расписанием/чатом.
  Подготовка зависит от работающего desktop Codex; отправляет прежний единственный
  dispatch-only worker. Новые маршруты и Reddit не включались.

## 0.6.22 — 2026-10-21: научный термин в проверке орфографии

- Первая живая коррекция 5600 получила положительный Ministral для исправленного
  текста, но LT остановил её на «многомасштабного», предложив «много масштабного».
  Это unknown-word словаря: форма «многомасштабного анализа» подтверждена первичной
  статьёй Копысова и Сагдеевой в «Вычислительных методах и программировании»,
  2005, 6(1), 1–8 (Math-Net vmp623). До отказа внешних изменений Postiz,
  approvals и dispatches не было; прежний текст и failed claim сохранены.
- Добавлена узкая source-bound орфографическая квалификация только точного
  термина, правила MORFOLOGIK UnknownWord и UTF-16 позиции; остальные опечатки
  и грамматические замечания не снимаются. Отдельное одноразовое восстановление
  требует полного неизменённого trace, точного pending snapshot и кандидата,
  исходного positive Ministral с пустыми issues и доказанного отказа только LT
  до любой записи Postiz. Модели не опрашиваются; обязательны новые hard gates
  и LT, прежние отказ/claim/raw остаются в истории. Same-post native CAS,
  пауза, дедупликация и отдельный publish сохраняются.
- До новой правки сохранены исходники, настройки, журнал и обе БД версии 0.6.21.
  Результаты тестов, развёртывания и живого восстановления будут записаны после
  завершения. Это правило не превращает содержательный отказ модели в одобрение.
- До развёртывания прошли 203 проверки quality/rubric/protocol, 60 проверок
  correction/recovery и четыре ключевых повтора после последней защиты хеша
  сохранённого промпта. Ruff и diff-check успешны; это offline/mock результат.

## 0.6.21 — 2026-10-21, 00:33 МСК: результат развёртывания

- Commit be2e044 сохранён на GitHub, 348 файлов сверены на VM; source/import/
  distribution 0.6.21. Образ Postiz 0.5.1 проверен по image ID, source/compiled
  guard hash и 10 исполняемым контролям; frontend/backend/orchestrator online
  без перезапусков. После окончания запуска API эксплуатация прошла 28/28.
- На VM прошли 809 адресных тестов за 238,33 секунды, один upstream warning.
  Это offline/mock проверки, не доказательство отправки новой статьи.
- Штатный correct-staged для 5600 выполнил один новый Ministral: positive с
  двумя advisory warnings. LT дал единственный unknown-word на верном термине;
  операция завершилась needs_attention до native POST, сохранив fail-closed
  pending metadata и durable claim. Ни approval, ни dispatch не созданы,
  исходный DRAFT не перезаписан. Повтор операции или модели не выполнялся.
- Heartbeat ACTIVE с точным промптом 0.6.21, прежними расписанием и чатом.
  Все пять адресатов paused; для подготовки по-прежнему нужен desktop Codex.

## 0.6.21 — 2026-10-21: исправление автоматического Postiz DRAFT

- PACE (NASA SVS 5599) фактически доставлена 21 октября в 00:02:09 МСК:
  verified dispatch, Postiz PUBLISHED, одна попытка. В MAX сверены точная проза,
  оба полных URL, служебная подпись и один экземпляр заголовка. Интервал после
  предыдущей доставки — 3656,37 секунды; после результата все пять адресатов
  paused, активных отправок и mutation leases нет.
- Следующий Hy-перевод NASA SVS 5600 получил положительный Ministral и LT,
  но независимая сверка выявила реальные ошибки: JPL названа проектом,
  пропущено точное описание MUR, форматы визуализации приписаны данным.
  Такой passed результат не принят за смысловую гарантию и не отправлен.
- Добавлен отдельный correct-staged для изменённого кандидата того же
  автоматического DRAFT: exact old hash, текущий час, проверка источника/политики,
  отсутствие approvals/dispatches/leases, private backup и durable claim.
  Новый Ministral и LanguageTool предшествуют единственному native обновлению
  того же Postiz ID без назначения даты. Старые текст, evidence/raw/trace и
  история сохраняются; неизвестный исход блокируется без повтора. Человеческий
  режим и approval API не используются. Native rotation group аудируется.
- Native guard Postiz и Hub получили compare-and-swap: ожидаемый remote hash
  проверяется свежим GET после получения единственной штатной mutation lease.
  Конкурентная правка блокируется до controller, подтверждение CAS проверяет
  клиент. Ошибка GET до записи освобождает только собственный lease; unknown
  результата записи не разрешает повтор. Образ 0.5.1 собирает только guard
  поверх проверенного 0.5.0, сохраняя frontend и прежние compiled repairs.
- До изменений сохранены исходники/конфигурация/журнал и обе БД VM; прежние
  исходники 0.6.20 находятся на GitHub. Проверки и результат развёртывания
  фиксируются отдельной записью после завершения; локальные тесты не являются
  доказательством живого исправления или доставки следующей статьи.
- До развёртывания прошли 41 проверка correct-staged, 18 проверок Postiz-клиента,
  адресные native CAS/bridge-регрессии, Ruff и diff-check. В Docker-сборке
  выполнены 10 контролей фактического compiled guard с локальными зависимостями;
  живой bridge и отправка этими тестами не вызывались.

## 0.6.20 — 2026-10-20, 23:01 МСК: подтверждение развёртывания и доставки

- Исходники 5797838 сохранены на GitHub и развёрнуты на VM: 340 файлов сверены,
  source/import/distribution 0.6.20. Приватный source-only rollback не перезаписывает
  БД, текущий журнал, настройки или секреты. Перезапущен тот же Hub service с
  --dispatch-only; один процесс, NRestarts=0. На VM прошли 29 адресных проверок
  dispatch/cadence (один upstream deprecation warning), эксплуатация — 28/28.
- Почасовая automation ACTIVE, точный промпт 0.6.20 и прежние расписание/чат
  сохранены. Новые источники и остальные маршруты не включались.
- Тому же NASA SVS 5632 DRAFT назначены 23:01 МСК; отдельная hourly_article_policy
  создала одно согласование и один dispatch. В 23:01:13 получены verified и
  Postiz PUBLISHED с одной попытки. В фактическом MAX сверены точная проза,
  оба буквальных URL в отдельных link nodes, attribution, время 23:01 и один
  экземпляр заголовка. AX отделяет ссылки от прозы, поэтому проверка не подменяет
  полное строковое сравнение результатом с пропущенным URL.
- Интервал после предыдущей доставки — 54303,62 секунды; пропущенные часы не
  догонялись. После результата все пять адресатов paused, активных dispatch и
  mutation leases нет. Прежний отказ, новый verdict, три advisory warnings и LT
  сохранены вместе с точными EN/RU/hash; ручное согласование не использовалось.
- Повторный Status подтверждает AC 0/0/0 и неизменность DC. В 22:34–22:57 новых
  power/sleep/time-change событий нет, но была задержка исполнения около 21 минуты.
  Её причина этим аудитом не установлена; исправление питания не объявляется
  доказательством непрерывного desktop heartbeat или полной автономности VM.
  Для подготовки по-прежнему нужны работающий Codex, сеть и модели.

## 0.6.20 — 2026-10-20: защита почасовой подготовки от сна рабочего места

- Журналы Windows подтвердили сон при закрытии крышки с последующей гибернацией
  через 60 секунд при питании от сети. VM, модели и единственный dispatch-only
  worker оставались доступны; desktop-подготовка зависит от работающего Codex.
  Периоды гибернации 08:19–15:40 и 17:42–22:04 МСК объясняют часть перерыва;
  промежуток бодрствования 15:40–17:40 не объяснён этими событиями.
- Добавлена обратимая настройка только AC lid/sleep/hibernate с приватной
  резервной копией исходных значений, проверкой неизменности DC и отдельным
  восстановлением. Первое реальное применение остановилось до backup/мутаций:
  два Git в PATH дали неоднозначный массив executables. Исправлен выбор первого
  конкретного Application для Git и powercfg; добавлена регрессия этого случая.
- Пройдены 10 mock-контролей настоящего PowerShell-кода (один pytest), Ruff и
  diff-check. Независимо проверены Status и исходные девять mock-контролей
  в Windows PowerShell 5.1. Моки не выданы за изменение питания.
- 22:34:52 МСК: реальный Apply завершён verified. AC lid/sleep/hibernate стали
  0/0/0; DC остались 1/1200/60, активная схема прежняя. Уникальные backup, intent
  и receipt сохранены приватно. Restore проверен моками; живой сон/откат не
  запускались. Работа от батареи, выключение, закрытие Codex и потеря сети по-прежнему
  могут прерывать подготовку; защита не является гарантией круглосуточной работы.
- До изменений сохранены приватные исходники/конфигурация/журнал и обе БД VM;
  исходная 0.6.19 уже сохранена на GitHub. Перед резервированием активных отправок,
  leases и jobs нет, все пять адресатов paused. Версии пакета и актуальный
  промпт согласованно переведены на 0.6.20.
- Последняя фактическая доставка NASA SVS 5595 подтверждена в 07:56:09 МСК:
  один verified dispatch, одна попытка, Postiz PUBLISHED и точный текст MAX.
  Просроченная подготовка 5594 получила ARTICLE_SLOT_EXPIRED до нового inference;
  исходник, прежний отказ, исправленный кандидат и использованный час сохранены.
  Защита не обходилась; пропущенные часы не догоняются.
- После отдельного приватного экспорта EN/RU и trace старую pre-draft 5594 закрыли
  штатным cancel-preparation. Отсутствие Variant/DRAFT/approval/dispatch/lease и
  remote post проверено; источник, час, отказ, кандидат и история не сброшены.
- Для текущего часа выбран один новый полный текст NASA SVS 5632 с проверенными
  правами и дедупликацией всех 30 прежних источников. Реальные ошибки Hy (будущее
  время, потерянные эфемериды, несогласованное название) исправлены в изменённом
  кандидате того же record. Свежие Ministral и LanguageTool успешны; один Postiz
  DRAFT, exact hash, три advisory warnings сохранены. На этом этапе approval и
  dispatch отсутствуют; DRAFT не принят за публикацию.

Даты указаны по Europe/Moscow. Новые записи добавляются сверху при каждом
законченном изменении проекта; секреты и содержимое публикаций сюда не попадают.

## 0.6.19 — 2026-10-20: ограниченный advisory-контракт и адресное восстановление

- Полный живой цикл новой статьи выявил протокольный сбой: Ministral вернул
  положительное типизированное решение без issues, но четыре advisory warnings
  превысили общий прежний лимит трёх. Система корректно остановилась до DRAFT.
- Advisory warnings отделены от содержательных issues: до 8 строк, до 1024
  символов каждая и 8192 UTF-8 байт суммарно. Типы, exact keys, отрицательные
  решения, существенные ошибки и все hard gates сохраняют блокировку; raw и
  замечания не усекаются. Семантический промпт/рубрика не меняются.
- Добавлен отдельный одноразовый recover-review-protocol только для доказанного
  warning-count-only сбоя последнего pre-draft trace. Exact hashes, текущая
  политика и отсутствие staging/approval/dispatch/lease обязательны. Сохранённый
  положительный verdict не пересэмплируется; новые hard gates и LanguageTool
  формируют новую evidence. Исторические review_invalid/rejected не переписаны.
- Перед runtime-изменениями сохранены исходники/настройки/журнал и обе БД;
  исходная 0.6.18 с тегом уже находится на GitHub. Проверки, развёртывание и
  фактический результат следующей доставки фиксируются после завершения;
  незавершённая подготовка не считается публикацией.
- Локально: 93 targeted protocol/meaning-first/evidence и 176 legacy/automatic/
  migration проверок прошли; наборы частично пересекаются. Отдельно подтверждены
  запрет отрицательного/невалидного verdict, повреждённой схемы и повторного
  семплирования. Ruff/diff-check успешны. Это ещё не доказательство новой доставки.
- Для cycle/CLI прошли 38 адресных проверок восстановления, включая дедупликацию,
  backlog 24 и чужие unknown/staging до и после нового LanguageTool. Интеграционный
  cycle/automatic набор дал 160 PASS до последнего малого дополнения backlog;
  оно отдельно покрыто свежим адресным набором. На рабочей VM набор повторяется
  после развёртывания; локальные результаты не подменяют его.
- Развёрнута 0.6.19 в source/import/distribution; сверены 336 файлов. На VM
  завершены 730 тестов (один upstream warning), 28/28 эксплуатационных проверок
  успешны. Независимый итоговый аудит исходников блокеров не нашёл.
- 20 октября, 01:39 МСК: выполнено одно адресное protocol recovery новой статьи.
  Прежние два неуспешных preparation attempts и старый trace сохранились точно;
  positive raw Ministral и все четыре предупреждения не менялись. Повторных
  inference нет, свежий LanguageTool и hard gates успешны. Создан один DRAFT.
- Для того же поста назначены 01:50 МСК; обычная hourly_article_policy создала
  одно согласование и одно pending-задание с неизменным проверенным текстом.
  Heartbeat ACTIVE с точным промптом 0.6.19 и прежним почасовым расписанием;
  назначенную отправку выполняет прежний единственный dispatch-only worker.
  На этом этапе публикация ещё ожидается, pending не принят за доставку.
- 20 октября, 01:50:14 МСК: полный цикл новой NASA SVS 5670 завершён живой
  публикацией. Один dispatch verified, Postiz PUBLISHED, одна попытка. Точный
  основной текст, обе буквальные ссылки, attribution/footer и отметка 01:50
  независимо сверены в фактическом MAX; заголовок встречается один раз.
  Интервал после SSHA — 3660,42 секунды. Все пять адресатов снова paused,
  активных отправок и mutation leases нет. История/trace сохранены; новый
  протокол не потребовал повторного семплирования положительного verdict.

## 0.6.18 — 2026-10-20: согласованные лимиты почасовой политики

- Второй живой цикл выявил конфликт: max_test использует профиль test с прежним
  интервалом 120 минут и лимитом 16 в сутки, тогда как связанная автоматическая
  политика требует минимум 3600 секунд и максимум 24. Postiz подтвердил тот же
  QUEUE на будущую дату, но Hub отказал до создания approval/dispatch.
- Только для уже проверенного automatic hourly планирование использует лимиты
  связанной политики и Europe/Moscow. Обычные маршруты и human сохраняют профиль.
  Общая проверка выполняется до изменения Postiz и повторяется под блокировкой
  адресата при approval; actual-delivery cadence, дедупликация и lease сохранены.
- Добавлено адресное одноразовое reconcile-approval подтверждённого QUEUE только
  после SCHEDULE_GAP_TOO_SHORT: exact hash/date/target/evidence, отсутствие любых
  прежних approvals/dispatches/lease, durable claim и audit. Нет повторного POST,
  переноса даты, новой оценки моделей или человеческой роли. Unknown не снимается.
- Default status после завершения отправки старого мигрированного черновика
  финализирует именно его незавершённый ledger, даже если последняя по порядку
  запись уже опубликована. Приоритет sending/unknown и активных dispatch сохранён;
  следующий свободный час не блокируется устаревшим pending в журнале.
- Перед исправлением сохранены закрытые исходники/настройки/ledger и обе БД;
  исходная 0.6.17 уже сохранена на GitHub. Проверки и runtime-результат фиксируются
  ниже после завершения; назначенная публикация ещё не считается доставленной.
- Локально прошли 82 integrated automatic/reconcile/migration теста и 15 тестов
  лимитов/истории; дополнительно проверены гонка после claim и финализация старого
  published record. Ruff/diff-check успешны, независимый статический review без
  блокеров. Эти результаты не являются подтверждением новой живой доставки.
- На рабочей VM source/import/distribution 0.6.18: сверены 333 исходных файла,
  завершены 632 теста (один upstream warning), 28/28 health checks успешны.
  Перед изменением runtime подтверждены нулевые отправки/lease; прежний
  единственный dispatch-only worker перезапущен без запуска других маршрутов.
- 20 октября, 00:24 МСК: после свежей сверки отсутствия статьи в MAX выполнен
  один reconcile-approval для того же SSHA QUEUE. Созданы одно согласование
  hourly_article_policy и одно pending-задание на прежние 00:49:00 МСК;
  текст, revision и Postiz post сохранены. Повторных scheduling POST, inference
  и отправки нет. Исходный отказ и причина восстановления сохранены в аудите.
- Почасовой heartbeat снова ACTIVE с точным промптом 0.6.18 и прежним расписанием
  на пятой минуте; конфигурация сверена после записи. До наступления даты работает
  существующий VM worker. Новая доставка пока не подтверждена: следующий heartbeat
  должен сверить dispatch, Postiz PUBLISHED и фактический текст MAX, затем паузу.

## 0.6.17 — 2026-10-20: ссылки для текстового транспорта MAX

- Живая публикация выявила отсутствие Markdown-рендеринга в браузерном MAX.
  Inline-ссылки нормализуются до gates/Ministral/LanguageTool: подпись остаётся
  в предложении, каждый literal URL вынесен на отдельную строку. Оригинал не
  изменяется; доказательства и хеши относятся к конечному тексту для отправки.
- Canonical candidate hash учитывает нормализацию, raw input сохраняется
  отдельно: эквивалентный Markdown/plaintext отказ не пересэмплируется.
  Старые traces сохраняют прежний контракт; staged-пост не переписывается
  молча. Ранее доставленная 5654 остаётся в истории без повторной отправки.
- Точный служебный заголовок/footer отделяется от review-сегмента и при одном,
  и при двух переводах строки после Postiz. Прежний точный footer-only с двумя
  LF поддержан для совместимости. Чужие ссылки, неполная атрибуция с одним LF,
  содержательный текст и научные числа не удаляются. Старый неуспешный preflight
  миграции 5591 не сбрасывается: новая отправка или повтор модели не выполнялись.
- Локально: 145 quality-проверок, 73 replay/trace-проверки, 34 stage-rejected
  и 77 boundary/human/migration проверок прошли; наборы частично пересекаются.
  Ruff и diff-check успешны. Состояние развёртывания фиксируется отдельно ниже.
- Развёрнута рабочая 0.6.17 (import и distribution), сверены 331 исходный файл.
  На VM завершены 590 тестов (один upstream deprecation warning), 28/28 health
  checks успешны. Existing automatic_ready 5663 остаётся допустимым с тем же
  точным hash, без новой оценки, согласования или отправки при развёртывании.
  Есть закрытая предшествующая копия исходников, настроек, журнала и обеих БД.
- 20 октября, 00:01 МСК: heartbeat max-postiz возобновлён в ACTIVE с промптом
  0.6.17 и прежней почасовой периодичностью на пятой минуте. Политика automatic
  включена; единственный worker dispatch-only, все адресаты между публикациями
  paused. Нулевая активная отправка и lease подтверждены. Почасовая подготовка
  по-прежнему требует работающего Codex на компьютере владельца; уже назначенную
  отправку выполняет VM. Новый plaintext-формат ссылок проверен тестами, отдельная
  живая публикация новой версии ещё не выполнялась из-за ограничения интервала.
- 20 октября, 00:02 МСК повторно обновлены Gmail-переписка и поиск писем по
  Reddit №18605497: нового ответа/одобрения нет. Свежий read-only status VM
  подтверждает отсутствие OAuth-параметров и выключенный Reddit. Дубликат заявки
  и внешние сообщения не отправлялись.

## 0.6.16 — 2026-10-19: автоматический почасовой цикл и критерии по смыслу

- По новому прямому решению владельца отменён обязательный human gate для
  почасового max_test. Добавлен явный automatic-режим с отдельным actor и аудитом
  точной версии/даты/адресата/доказательств. Старый human-режим и история сохранены;
  человеческие checkbox, cookie и роль editor автоматизацией не имитируются.
- Новая рубрика meaning-first-v1 отделяет стилистические предупреждения от
  существенных искажений, пропусков и выдуманных фактов. Числа, URL, язык, права,
  орфография/грамматика и инфраструктура сохраняют блокировку. Raw/parsed ответы,
  warnings, LT и хеш промпта сохраняются; negative не превращается в positive.
- Актуализированы правила, пример политики, актуальный промпт, инструкция и
  паспорт компонентов. Перед изменением VM сохранены закрытые копии исходников,
  настроек, журнала и обеих БД; исходный 0.6.15 подтверждён на GitHub.
- Reddit: браузерная Gmail-проверка 19 октября не нашла нового ответа после
  уточнения от 17 октября. VM OAuth status: одобрения, client ID и refresh token
  нет, Reddit остаётся выключенным. Connector требует авторизации, браузерный
  просмотр с действующей сессией выполнен; письма не отправлялись.
- На этапе подготовки пройдены 188 локальных quality/legacy тестов и Ruff.
  Эти проверки не доказывают живую доставку или процент прохождения переводов;
  развёртывание и итоговые проверки фиксируются отдельно ниже.
- Контракт automatic проверен 36 тестами; отдельно прошли переход границы часа
  и canonical hash промпта при CRLF/LF. Адресная миграция — 18 тестов, readonly
  автоматическая карточка/API — 7 тестов; прежний human API — 41/41. При review
  найден и устранён конфликт вложенных mutation leases: единственный владелец
  блокировки — установленный Postiz guard, завершение ожидается только чтением.
  Unknown/timeout сохраняет needs_attention без повторного POST или unlock.
  Локальные staged-правки automatic явно блокируются до отдельного пути новой
  проверки; до DRAFT доступна аудируемая правка candidate. Живая доставка ещё
  не подтверждена этими offline проверками.
- Общий локальный интеграционный набор automatic/migration/human/exception/cycle/
  dispatch-only/bridge завершён: 249/249 passed. Последние регрессии границы часа,
  CRLF/LF и выбора старого активного dispatch прошли отдельно; Ruff и diff-check
  успешны. Эти результаты относятся к локальному стенду, до запуска рабочей VM.
- На рабочей VM установлена 0.6.16: import/distribution совпадают, сверены
  329 файлов, прошли 537 тестов и 28/28 эксплуатационных проверок. В 23:37 МСК
  включена automatic-политика. Живой отрицательный контроль новой рубрики
  отклонил намеренную потерю отрицания за один запрос; выдачи его за согласование
  или публикацию не было. Начат новый полный Hy-перевод NASA SVS 5654;
  результат доставки фиксируется отдельно после фактической сверки.
- Живой Hy-кандидат 5654 принят новой смысловой рубрикой со стилистическими
  warnings, но остановлен LanguageTool на настоящей грамматической ошибке.
  Через аудируемый candidate той же записи исправлены грамматика и заголовок;
  новая точная версия прошла независимый Ministral и LT. Первая попытка и отказ
  сохранены, создан один DRAFT. Это подтверждает работу разделения рекомендаций
  и блокирующих ошибок, но не даёт статистики прохождения большинства текстов.
- Полный живой цикл 5654 завершён: назначено 23:48:45 МСК, verified dispatch
  подтверждён в 23:48:59, Postiz PUBLISHED, фактический текст независимо проверен
  в MAX. Один исходный Postiz ID, одна отправка, один экземпляр сообщения;
  max_test автоматически вернулся на паузу, active dispatches/lease равны нулю.
  Прежний ICESat-2 после тайм-аута ожидания согласования восстановлен штатным
  ERROR→DRAFT без смены ID/текста/даты и без потери истории; его отправок нет.
- Прежний SSHA-черновик 5663 адресно проверен новой рубрикой и LT один раз:
  automatic_ready, тот же Postiz DRAFT, без согласования и отправки в занятый час.
  Старые доказательства и metadata сохранены отдельным миграционным аудитом.

## 0.6.15 — 2026-10-19: передача отказа Ministral человеку

- По прямому решению владельца валидный содержательный отказ с завершёнными
  hard gates и LanguageTool создаёт один Postiz DRAFT. Исходный raw/parsed verdict
  и все замечания сохраняются со статусом rejected; отказ не становится passed.
  Невалидный ответ, недоступная инфраструктура, числа/язык/права и неуспешный LT
  не снимаются человеческим исключением.
- Hub показывает полные доказательства и требует отдельный checkbox разбора,
  содержательное пояснение и прежнее подтверждение человека. Решение связывается
  с approval, точным текстом/исходником, хешем доказательств, адресатом и датой;
  worker проверяет эту связь перед отправкой. Bearer и CLI не согласуют статью.
- Добавлен stage-rejected: восстанавливает только последний законченный отказ
  из полного канонического trace, повторяет локальные gates и LT adjudication,
  не вызывает модели, сохраняет отмену/попытки/использованный час. Existing
  Variant/RemoteDraft, unknown outcome, активные отправки и lease блокируют повтор.
- Актуализированы правила, инструкция и промпт; версии пакета синхронизированы.
  Проверки: 214 прежних quality/cycle/human тестов, 102 проверки нового quality,
  parser и approval gate, 7 сквозных offline проверок с настоящим валидатором
  доказательств, 41 API-тест; Ruff и синтетический UI без ошибок. Живые согласования
  и публикации этими тестами не выполнялись. Развёртывание проверяется отдельно.
- Дополнительные проверки: 34 теста stage-rejected и 135 тестов согласования,
  отправки и API прошли локально. На рабочей VM — 412 passed, 28/28 health checks,
  import/distribution 0.6.15. Сохранены закрытые копии исходников/настроек и обеих БД.
  Реальный прежний отказ восстановлен из канонического trace в один Postiz DRAFT:
  rejected, три исходных замечания, согласований/dispatch/lease 0. История отмены
  и использованный час сохранены, inference не повторялся. Счётчики Postiz:
  12 PUBLISHED, 3 DRAFT, 0 QUEUE; все адресаты paused. Возобновлён heartbeat с новым
  правилом человеческого исключения. Код, документация и актуальный промпт сохранены
  на GitHub; доставка этой правкой не выполнялась и не заявляется.

## 0.6.14 — 2026-10-19: прямой Hy и обязательный редактор-человек

- По новому поручению владельца почасовой сценарий готовит перевод Hy-MT2-7B,
  независимую сверку Ministral по английскому оригиналу и LanguageTool. Результат
  — Postiz DRAFT, ожидающий человека; прежний CLI publish запрещён. В Hub показаны
  оригинал и перевод, дата того же поста из календаря, отдельное подтверждение
  человека. Bearer не согласует такую статью, правки сбрасывают машинное доказательство.
- Проверка привязана к точному тексту/исходнику. Повтор неизменённого отклонённого
  кандидата не пересэмплируется; ошибка инфраструктуры не становится одобрением.
  Добавлены защита смены ревизии во время staging, запрет медиа, сверка активного
  dispatch после переноса даты, интервал фактической доставки 3600 секунд и пауза
  после verified. Другие маршруты и Reddit этим поручением не включаются.
- Добавлен отдельный режим существующего Hub worker `serve --dispatch-only`:
  он не запускает общий tick, сборщики, recurring, видео или Reddit и выбирает
  только почасовые отправки с человеческим согласованием. Linux unit закрепляет
  этот ограниченный режим; второй worker не создаётся.
- Для Hy и Ministral применён native idle-sleep 15 секунд с закрытым backup
  прежних unit/argv. Gateway пассивно ждёт выгрузки рецензента до Hy и выгрузки Hy
  до проверки; не повторяет inference и не использует POST sleep. Профили моделей
  и лимиты памяти сохранены. Ограничение: чужая нагрузка на хост не блокируется,
  cold start может дать безопасный timeout.
- До правок исходный вариант 0.6.13 сохранён на GitHub отдельным commit и tag
  v0.6.13-pre-human-review-20261019. Обновлены AGENTS, актуальный промпт и инструкции.
  API/UI проверки: 53 теста и 20 финальных API-тестов; gateway/quality: 254 теста,
  Ruff и JS syntax без ошибок. Synthetic UI не вызывал живые согласования.
  Рабочее развёртывание и живой перевод проверяются отдельно; эти локальные тесты
  не являются доказательством доставки в MAX.
- На рабочей VM выполнены 133 проверки новых human/gateway/quality путей.
  Непубликующие живые контроли: Hy-перевод принят (164,36 с), намеренная потеря
  отрицания отклонена Ministral (79,98 с). В реальном NASA-тексте Hy ошибся с
  термином land ice и записью числа; отказ числового gate сохранён. После явной
  правки реальных ошибок Ministral вернул три замечания, противоречащие полному
  кандидату/исходнику; LanguageTool не нашёл ошибок. Отказ не пересэмплировался
  и не заменён одобрением. EN/RU и замечания экспортированы приватно, pre-draft
  запись закрыта после сверки отсутствия внешних операций; источник и час сохранены.
  Нового успешного Postiz DRAFT или живой доставки этот прогон не доказывает.
- В 21:37 МСК возобновлены human-политика, существующий dispatch-only worker и
  heartbeat на пятую минуту часа. Postiz разрешает только main/max, 34 очереди
  исключены, RUN_CRON пуст; image ID сохранён. Все пять адресатов paused,
  новых согласований/отправок 0, счётчики Postiz остались 12 PUBLISHED/1 DRAFT.
  При первом старте frontend ответил раньше API: автоматический безопасный откат
  сохранил паузу; после проверки authenticated GET /posts включение завершено.
  Заключительные Linux-проверки human/dispatch-only/API: 69 passed; проверка
  статусов и запрета локального редактирования: 3 passed. Повтор ранее отклонённой
  статьи не разрешён; следующий запуск выбирает новый источник в новом часу.
- RO-скрипт check-stack расширен до 28 проверок: включены unit/gateway Hy и
  настоящий авторизованный GET /posts Postiz без запуска Hub/БД или inference.
  Шесть тестов проверяют готовность, 401/503, отсутствие конфигурации и защиту
  секрета в сообщении об ошибке. Предыдущий frontend-only сигнал больше не
  считается достаточным для API.
- Заключительная живая сверка 21:40 МСК: 28/28 проверок инфраструктуры и API,
  ровно один dispatch-only Hub процесс; активных dispatch/leases/jobs/recurring
  и OpenCode sessions нет, обе модели спят, bridge без ошибок. Ключи, исходники,
  ответы моделей, экспорт перевода и эксплуатационные доказательства — только
  в ignored data. Эти результаты не заменяют согласование и новую живую доставку.

## 0.6.13 — 2026-10-19: тест Argos → Hy 7B с независимой проверкой

- На втором физическом узле создана отдельная CPU-среда Argos 1.11.0,
  EN→RU 1.9, CTranslate2 INT8 и MiniSBD. Архив и английский ONNX закреплены
  SHA-256; инференс выполняется без сетевых загрузок, два потока, без GPU.
  Сохранены две ошибки совместимости старого Stanza до инференса; исходные
  веса перевода не изменялись. Рабочий прогон завершил 10/10 переводов,
  включая два повтора без response cache и полный NASA-текст.
- Argos независимо оценён по прежнему корпусу: 3/7 PASS, 38/56, полный текст
  NASA — FAIL. Добавлены тестовый каскад с отдельным Ministral, контрольными
  правильным/ложным переводами, ограниченным fallback к Hy и отдельный
  исследовательский вариант маршрутизации сложных входов. Неизвестный исход,
  некорректная проверка и повторное отклонение требуют редактора; согласие
  двух переводчиков не используется как доказательство.
- Пройдены 337 регрессионных тестов и 22 дополнительных теста второго
  эксперимента, Ruff без ошибок. Детальные живые результаты и ограничения
  фиксируются в docs/ARGOS_CASCADE_EVALUATION.md. Это отдельный тестовый стенд:
  основной маршрут Hy и рабочий пакет 0.6.12 на VM112 не переключались,
  пауза Hub/адресатов и отсутствие публикаций сохранены.
- В исходном каскаде завершены восемь входов: по семи коротким последнее
  полученное содержание прошло 5/7, но среди пяти одобренных переводов был
  один ложноположительный результат — потеря двух аппаратов ESCAPADE.
  После дополнительного правила сложности результат последних кандидатов —
  6/7, 49/56; выбраны пять переводов, все пять проходят прежнюю шкалу.
  Это исследование после первого прогона, не слепая проверка; один Hy PASS
  остаётся пограничным из-за синтаксической кальки. Полный NASA и идиома
  не прошли; хорошая версия заголовка блокирована протоколом проверки.
- На 12 ГиБ RAM выявлены давление памяти и дисковое чтение при одновременном
  размещении Hy Q8 и Ministral. Временно проверен idle-sleep рецензента;
  исходный unit восстановлен с совпадением SHA, таймер отката отключён,
  реальный API smoke вернул OK. Исходные timings имеют смешанный профиль,
  общего ускорения E2E они не доказывают. Два сбоя доступности при контролируемом
  перезапуске отделены от смысловых ошибок. Дополнительная первая смысловая
  проверка идиомы после известного 503 распознала ошибку, но превысила лимит
  длины замечаний; исходный отказ не заменён согласием. Автоприёмка и
  автопубликация этим тестом не включаются.

## 0.6.12 — 2026-10-18: выделенный перевод EN → RU и сравнение четырёх моделей

- Подготовлены закреплённые GGUF Hy-MT2-1.8B Q8, Hy-MT2-7B Q8,
  TranslateGemma 12B Q4_K_M и отдельная среда OPUS-MT CTranslate2 INT8.
  Корпус MAX/Postiz содержит семь случаев и два повторных замера на модель.
  Исходные ответы и эксплуатационные отчёты находятся в игнорируемой data/;
  методика и ограничения — в docs/TRANSLATION_MODEL_COMPARISON.md.
- Добавлен отдельный loopback gateway перевода и выбираемый адаптер в подготовке
  статей. Независимая модель сравнивает исходник с переводом; числовой фильтр,
  LanguageTool и отказ при ошибке проверки сохранены. Метаданные называют реальные
  модели. Повтор того же отклонённого перевода использует кеш только внутри задачи
  и не получает новое согласование повторным опросом рецензента.
- Реализованы проверки неверной конфигурации, обрезки ответа, занятости gateway,
  отдельного рецензента и непубликующий live smoke с ложным отрицательным контролем.
  Выполнены 299 локальных регрессионных тестов, Ruff без ошибок; пакет 0.6.12
  установлен на VM112, import/distribution версии совпали. Фактическая связка
  DedicatedTranslator Hy 7B → отдельный Ministral → LanguageTool подтверждена.
  Основной стенд: Hy 7B 6/7, TranslateGemma 5/7, Hy 1.8B 4/7, OPUS 2/7.
  Рабочий Hy 7B: 9/9 запросов без ошибок, четыре CPU-потока, медиана 32,865 с
  по семи входам, пик cgroup 8,214 ГиБ, OOM и перезапусков — 0.
  Пробуждение после простоя проверено.
  Формат чисел восстанавливается только при однозначном совпадении Decimal-
  значений, знаков и количества; прежний gate не ослаблен.
- Независимая проверка приняла отдельный буквальный положительный контроль
  и отклонила заведомую ложь. Полная статья переведена за 284,152 с с пробуждением
  и отклонена за 122,954 с: есть неточности перевода и ошибочные замечания рецензента.
  Контрольный машинный перевод тоже отклонён; альтернативный Qwen 9B не дал
  основания менять рецензента. Автономная приёмка и публикация не подтверждены;
  нужна редактура. Исходные отказы сохранены, согласование не пересэмплировалось.
  Подробные живые замеры и ограничения — в сравнительном отчёте.
  Выбор переводчика не снимает паузу Hub/адресатов и не включает публикацию;
  маршруты Reddit и legacy editor этим изменением не переключаются.

## 0.6.11 — 2026-10-18, 21:10: подтверждена полная пауза Postiz

- Пересоздан только существующий контейнер Postiz, image ID сохранён.
  Фактические RUN_CRON пустой и EXCLUDE_QUEUE из 36 очередей проверены;
  точный runtime compiled module с этими значениями даёт 0 worker definitions.
  PM2 frontend/backend/orchestrator и веб-панели работают, API вернул HTTP 200.
- SQL READ ONLY после пересоздания: 0 QUEUE и будущих публикаций, сохранены
  12 PUBLISHED и 1 DRAFT. В Temporal сохранены 3 служебных workflow.
  В main осталась только старая cached-запись poller с последним доступом
  до запуска нового контейнера; два замера подтвердили неизменность времени.
  Свежих pollers main/max нет. Workflow и очереди не удалялись.
- После применения пройдены 25/25 проверок стека. Политики выключены,
  Hub без worker, автоматизация на паузе. Документация возобновления требует
  нового поручения и разрешения только нужных очередей; массовое включение
  всех processors не предписывается. Это проверка паузы, не новой публикации,
  исправления качества модели или физической перезагрузки серверов.

## 0.6.11 — 2026-10-18, 18:44: проверка развёрнутой паузы

- На VM установлен пакет 0.6.11; import и distribution metadata совпали.
  Перед изменением проверены нулевые активные dispatch/leases, сохранены
  приватный архив исходников/конфигурации, прежний unit и дампы обеих БД.
  Существующий Hub остановлен и запущен с постоянным `90-owner-pause.conf`;
  второй worker не создавался. `systemd-analyze verify` прошёл, ExecStart
  содержит `--no-worker`, панель вернула HTTP 200.
- Политика выключена на VM и Windows, все пять адресатов на паузе.
  Автоматизация Codex `max-postiz` подтверждена как `PAUSED`; остальные
  найденные автоматизации также уже на паузе. В Windows не найдено
  отдельного MAX–Postiz worker или задания Task Scheduler.
- После запуска без worker: 25/25 проверок служб/контейнеров/API, ноль
  активных dispatch, mutation leases и legacy intents. Новая статья не
  публиковалась; очереди и черновики сохранены. Это проверка остановки
  фоновых заданий и доступности панели, не сквозной публикации или reboot-тест.
- Ограничения: ошибочные/некорректные ответы рецензента не устранены заменой
  проверки на согласование; исторический cgroup OOM и неустановленная причина
  перезапуска GPU требуют отдельного продолжения после нового поручения.
  Для повышения лимита памяти нужны дополнительная RAM либо проверенный
  профиль с меньшим потреблением; настройки shared LLM не менялись.

- Дополнение полной паузы Postiz: в его БД сверены 0 QUEUE, 12 PUBLISHED
  и 1 DRAFT. Три служебных Temporal workflow сохранены. Linux compose задаёт
  пустой RUN_CRON и исключение всех 36 фактических очередей, включая max.
  На точном compiled module из установленного custom image проверка
  конфигурации дала 36 → 0 worker definitions без нативных worker/соединений.
  Пауза рассчитана на этот image; при смене версии список сверяют повторно.

## 0.6.11 — 2026-10-18: пауза всех заданий и диагностика GPU143

- По прямому указанию владельца почасовая автоматизация поставлена на паузу,
  политика выключена, адресаты оставлены на паузе. Добавлен постоянный
  systemd drop-in `max-postiz-owner-pause.conf`: Hub сохраняет веб-панель,
  но запускается с `--no-worker`. Актуальный промпт запрещает возобновление
  по запоздалому heartbeat без нового поручения владельца.
- Паспорт компонентов дополнен результатами административного SSH-аудита
  GPU143: kernel, RAM, GPU, driver, служба и параметры модели. Подтверждён
  cgroup OOM в 12:09:29 МСК при лимите 8 GiB. Лимит не повышен: доступно
  лишь 11,60 GiB физической RAM; 10 GiB оставили бы 1,60 GiB другим нагрузкам.
  Настройки shared LLM сохранены. Причина перезапуска в 17:20 не доказана;
  близость загрузки модели к HTTP 503 не выдана за установленную причину.
- Текущая статья остановлена штатно после некорректного JSON рецензента с
  неразрешёнными замечаниями. Draft, Variant, Postiz post, approval и dispatch
  не созданы; отказы, исходник и использованный час сохранены. Проверки
  качества не ослаблялись. Изолированный опыт другого представления входа
  также отклонён; процедура не развёрнута и отменённый текст не пересэмплирован.
- Перед изменением сохранён GitHub tag
  `v0.6.10-pre-gpu-audit-20261018`. Секреты, резервные копии и диагностические
  отчёты хранятся только в ignored data. Версия согласована в pyproject и
  импорте пакета. Проверки развёртывания и оставшиеся ограничения приведены
  следующей датированной записью после сверки VM.


## 0.6.10 — 2026-10-18: проверка доказательств в рецензии перевода

- Инструкция Ministral требует сверять замечания с полными исходником и
  переводом, учитывать другие абзацы и скобки, приводить короткие точные
  фрагменты для конкретного расхождения. Дополнительное упоминание источника
  в заголовке не требуется, если оно отсутствует в исходном заголовке,
  а перевод сохраняет факты и грамматику. Реальные пропуски, ошибки смысла,
  отрицания, языка и темы по-прежнему требуют отказа.
- Код gates, схема ответа, LanguageTool, числовая проверка и защита от
  повторной рецензии отклонённого кандидата не изменены. Повторные замечания,
  противоречившие точному тексту, не были заменены согласованием: текущая
  pre-draft запись отменена штатно после сверки нулевых внешних операций.
  Исходник, использованный час и все отказы сохранены; публикации в этом
  запуске нет. Процедура и актуальный промпт описывают такую остановку,
  а также сверку очереди LLM после клиентского тайм-аута.
- Проверки Windows: 172 tests по article quality/cycle, Ruff и diff-check.
  Новый prompt отдельно проверен через реальные OpenCode/Ministral/LanguageTool
  на двух новых синтетических текстах без БД, Postiz или публикации:
  верный перевод принят, утрата отрицания отклонена, LT — 0 в обоих случаях.
  Каждый пример отправлен один раз; отменённая статья не пересэмплировалась.
- На VM развёрнута 0.6.10: перед заменой сверены пустая очередь Postiz,
  отсутствие активных dispatch и leases, сохранены приватные копии исходников,
  конфигурации, журнала и обеих БД. Перезапущена существующая служба Hub.
  Импорт пакета и distribution metadata совпали; на Linux прошли те же
  172 targeted tests, затем 25 проверок состояния служб, контейнеров и API.
  Глубокие генерации в health-check не запускались. После обновления max_test
  на паузе, активных dispatch и mutation leases нет.
- Ограничение: это узкая калибровка двух решений, а не сквозная публикация
  или доказательство устранения всех ложных замечаний. В отрицательном
  контрольном ответе наряду с реальной потерей отрицания осталось лишнее
  терминологическое замечание; оно сохранено в приватном trace. Следующая
  новая статья требует всех прежних проверок и точного reviewed-hash.
- Версия согласована в pyproject и импорте пакета. Исходная версия сохранена
  в GitHub tag `v0.6.9-pre-review-evidence-20261018`; секреты и runtime
  доказательства остаются в игнорируемых локальных файлах.

## 0.6.9 — 2026-10-18: развёртывание и подтверждённая публикация по расписанию

- На Linux VM развёрнута 0.6.9 после проверки отсутствия активных отправок
  и mutation leases. Сохранены приватные копии исходников, конфигурации,
  журнала и обеих БД; перезапущена только существующая служба Hub.
  Версия импорта и установленная distribution metadata теперь совпадают.
- Проверки развёрнутой VM: 221 targeted tests, восемь контейнеров healthy,
  восемь необходимых служб active/enabled; Hub, Postiz, OpenCode,
  LanguageTool и оба маршрута моделей отвечают. Локально ранее прошли
  237 targeted tests. Для Linux-проверки установлен pytest 9.1.1 из
  закреплённых wheels; требования runtime не изменены.
- Новая текстовая статья NASA прошла Qwen, независимый Ministral,
  LanguageTool (0 замечаний) и сравнение с полным оригиналом. Точная версия
  согласована политикой и поставлена в Postiz на 18 октября 06:22:23 МСК.
  В 06:22:32 подтверждены одна успешная попытка, dispatch verified,
  Postiz PUBLISHED и совпадающий текст в MAX без повторного URL.
- После сверки max_test возвращён на паузу; активных dispatch и mutation
  leases нет. Почасовая автоматизация Codex возобновлена на пятой минуте
  часа; журнал сохраняет интервал не менее 3600 секунд и запрет догоняющих
  пачек. Приватные отчёты и снимок доставки сохранены только в ignored data.
- Актуализированы паспорт компонентов, README и процедура серии.
  Ограничения: подтверждён один новый сквозной запуск после исправления,
  а не многочасовая стабильность. Выбор и редакторская проверка следующих
  статей требуют работающей среды Codex; Reddit остаётся выключен.

## 0.6.9 — 2026-10-18: надёжность подготовки и отложенной публикации статей

- Сохранены все замечания и отрицательный вердикт Ministral при однозначной
  форме `issues: [{"issue":"текст"}]`: нормализация меняет только оболочку,
  сохраняет исходный ответ в приватном trace и позволяет выполнить LanguageTool
  и передать конкретную обратную связь переводчику. Неизвестная форма блокирует.
- Qwen получает точный набор числовых токенов и различия при исправлении,
  включая исходную десятичную точку. Проверка чисел не ослаблена.
- Неизменённый отклонённый текст не получает новую рецензию в пределах
  подготовки. Для явных candidate/revise-путей хеш отказа сохраняется в ledger,
  сверяется между запусками и фиксируется в Audit; после отказа качества
  обычный retry требует явной редакции. Инфраструктурные сбои остаются повторяемыми.
- NASA helper принимает оба выделенных narrative widget: `Basic text` и
  `Basic text with HTML`. Описания медиа и поисковая выдержка по-прежнему
  не заменяют статью; ограничения URL, прав, даты и размера сохранены.
- Почасовое пробуждение Codex перенесено на пятую минуту часа для подготовки
  заранее; интервал по фактическим публикациям остаётся не менее 3600 секунд.
  Процедура уточняет допустимую будущую дату и Published-фильтр списка Postiz.
- Исходная версия сохранена в GitHub tag
  `v0.6.8-pre-chain-reliability-20261018`. Версия согласована в pyproject,
  импорте пакета и текущей документации. Секреты и runtime state в Git не входят.
- Проверки Windows: 237 targeted tests по quality, cycle, NASA fetch, bridge,
  конфигурации и профилю моделей; Ruff и git diff --check прошли. Две реальные
  отрицательные рецензии воспроизведены офлайн с сохранением отказа и достижением
  проверки орфографии. Это не подтверждение новой живой доставки.
- Ограничения: исторический raw-хеш с неизвестными исходными пробелами требует
  сверки приватного trace. Выбор нового источника зависит от работающего Codex;
  существующий worker VM исполняет уже согласованную очередь. Развёртывание
  и новая живая публикация фиксируются отдельной записью после проверки.

## 0.6.8 — 2026-10-18: отдельный предел давности научных материалов NASA

- Почасовой NASA SVS сценарий теперь использует явный `max_source_age_hours`
  (72–8760) из своей локальной политики при подготовке и публикации. Значение
  не меняет общую свежесть других источников и каналов.
- Пример политики и инструкция согласованы: для научного объяснения допустимы
  материалы до года, но исходная дата сохраняется и не обозначается свежей
  новостью. Прежний порог 72 часа дал `STALE_SOURCE` до создания записи.
- Проверки: `tests/test_article_cycle.py` и `tests/test_configuration.py` —
  87 passed; `git diff --check` прошёл. Добавлены проверки принятия статьи за
  30 дней для отдельной политики, отказа сверх её предела и цепочки prepare/publish.
- Ограничение: права и пригодность каждого URL по-прежнему проверяются отдельно;
  максимум один год не разрешает повтор исходника, перевод или сторонний материал.

## 0.6.7 — 2026-10-18: паспорт компонентов и подключений (документация)

- Добавлен docs/COMPONENTS_AND_CONNECTIONS.md: схема обработки и публикации,
  размещение PVE/VM/GPU, версии ПО, Docker-компоненты, модели, LAN/loopback/
  Docker подключения, конфигурационные пути, автозапуск и границы backup.
  Проверенные версии отделены от деклараций deployment и неизвестных полей.
- Read-only аудит 18 октября подтвердил PVE/VM, версии редакционного runtime,
  девять running-контейнеров (восемь healthy, admin-tools без healthcheck),
  backend/build моделей и общий API. Для паспорта не выполнялись inference,
  публикации, загрузки моделей, установка или перезапуск служб.
- Зафиксированы реальные различия: исходники агента 0.6.7 против installed
  metadata 0.6.0; custom Postiz image max-postiz-linux:0.5.0 против upstream
  provenance 2.25.1 и package metadata 1.0.0. Внутренний Qwen endpoint явно
  отделён от неизменного клиентского API 10.20.30.95:8083/v1.
- README обновлён: версия 0.6.7, паспорт как точка входа, текущая почасовая
  NASA/MAX цепочка, Linux как рабочая установка, Windows как отдельный стенд,
  исторические отчёты и выключенные/неподтверждённые направления разделены.
- Проверки: ссылки и обязательные поля документов, отсутствие placeholders
  и секретов в новых текстах, согласованность версии, сохранность прежнего
  CHANGELOG и git diff --check; независимая сверка с приватными live-снимками.
  Пакет и runtime не изменялись, новые тесты кода не добавлялись.
- Ограничения: паспорт — датированный текстовый снимок, не полный образ
  установки. Секреты, действующие настройки, БД, cookies, Docker images,
  модели и desktop scheduler остаются вне Git. Полная пересборка без seed
  image и восстановление всей системы этим аудитом не проверялись. Версия
  пакета остаётся 0.6.7; опубликованная release-tag не переносится.

## 0.6.7 — 2026-10-18: восстановление сети Proxmox и ограниченная мера для e1000e

- После восстановления доступа журнал предыдущей загрузки подтвердил
  e1000e Detected Hardware Unit Hang физического eno1 с 17 октября
  18:43:36 МСК. Хост продолжал работать и исполнял cron; 18 октября
  в 03:18:11 зафиксированы короткое нажатие Power и начало штатного выключения,
  следующая загрузка — 03:19:18. VM 109 и 112 запустились автоматически.
  Точный аппаратный/драйверный триггер зависания пока не установлен.
- Проверен предоставленный доступ к Keenetic, сохранены приватные журналы,
  DHCP/ARP и router ping. По четырём историческим наблюдениям проверена
  физическая MAC; выполнены один прямой WOL и один router WOL. Подтверждена
  отправка пакетов, но не причинная связь WOL с восстановлением. VPN,
  firewall и постоянная конфигурация маршрутизатора не менялись.
- Добавлены deployment/proxmox/guard-eno1-tso.sh и systemd unit. Guard
  закрепляет hostname/PVE/PCI/vendor/device/MAC/driver и меняет только TSO
  физического eno1, проверяя неизменность GSO/GRO/checksums. По умолчанию
  read-only, применение root-only, повторный off идемпотентен; нет reset,
  ifdown, изменения EEE или автоматического включения TSO при остановке.
  Unit ограничивает время ожидания NIC и запускается до pve-guests.
- На Proxmox сохранена закрытая резервная копия исходного состояния и
  заменяемых файлов. Мера применена: unit enabled/active/success, TSO off,
  защищённые features прежние, линк 1 Gbps Full. Сетевая конфигурация,
  работающие VM и службы приложений не перезапускались. Проверены по 16 МиБ
  TCP в обе стороны с одинаковой SHA-256; новых Hardware Unit Hang в окне
  проверки нет. Первичный сбор journal после применения отклонил формат
  времени; отдельная read-only сверка подтвердила результат без повторной
  мутации. Документы NETWORK_RECOVERY и E1000E_RECOVERY описывают факты,
  первичные источники, установку, ограничения и откат.
- Перед изменениями проверены отсутствие sending/unknown и mutation leases,
  сделаны pg_dump и копия ledger. Независимая живая сверка подтвердила
  две прежние статьи: Postiz PUBLISHED, dispatch verified, каждый точный
  текст виден в MAX один раз, в том числе после reload. Истёкшая третья
  prepared закрыта штатным abandon-prepared без внешних действий; ledger,
  исходник и использованный час сохранены. Все адресаты на паузе, активных
  отправок и leases нет. Новых публикаций и согласований этого прогона нет.
- Проверки: 47 targeted tests прошли, 1 Windows symlink-тест пропущен из-за
  отсутствия разрешения; Bash syntax, Ruff, diff и согласованность версии
  проверены. После применения пройдены все 27 глубоких live-checks стека,
  включая реальные ответы Qwen и Ministral. Сетевой helper завершился
  кодом 0 через обычный и явно выбранный Wi-Fi пути. Версия согласована
  в pyproject.toml и __init__.py; исходники и история сохранены на GitHub.
- Ограничения: TSO off — ограниченная мера против известных e1000e TX hangs,
  не доказательство окончательного исправления; возможен рост нагрузки CPU.
  Повторная загрузка ради проверки persistence не выполнялась, длительная
  устойчивость ещё не проверена. Приватные доказательства и backup остаются
  в ignored data/ и закрытом каталоге хоста; пропущенные часы не догоняются.

## 0.6.6 — 2026-10-18, 02:46: локализация сетевого отказа и автономная диагностика

- Повторная проверка установила: отдельный GPU-узел доступен по SSH как через
  WireGuard, так и напрямую через Wi-Fi; существующий ограниченный ключ и
  закреплённый host key прошли проверку, штатный read-only worker status
  успешен, health Ministral вернул HTTP 200 и status=ok. Недоступны физический
  Proxmox, редакционная VM и VM с общим API. Смена доступного адреса Proxmox
  однократной проверкой SSH/8006 серверной подсети не обнаружена.
- Конкуренция LAN/VPN-маршрутов подтверждена, но не является доказанной
  первопричиной: GPU отвечает через оба пути, Proxmox и его гости не отвечают
  через оба. Отказ локализован на Proxmox или его сетевом подключении;
  питание, зависание, NIC/кабель/порт остаются непроверенными гипотезами.
  Системные маршруты, VPN, firewall и службы не изменялись.
- Добавлен scripts/check-network.py: ограниченные параллельные TCP-проверки
  работают без VM и прав администратора, поддерживают отдельный проход через
  заданный интерфейс Windows и сохраняют JSON только внутри ignored data.
  Код 0 означает доступность основных TCP-портов, а не работу приложений или
  живую доставку. Скрипт не читает секреты, не выполняет SSH/публикации/WOL.
- Добавлена инструкция docs/NETWORK_RECOVERY.md с фактами, границами выводов
  и продолжением восстановления; дополнены инструкция автозапуска и сохранённый
  почасовой промпт. Версия пакета согласована в pyproject.toml и __init__.py.
- Проверки: 27 тестов диагностического helper прошли, 1 реальный symlink-тест
  пропущен из-за отсутствия соответствующего разрешения Windows. Ruff чистый.
  Живой запуск helper с обычным и прямым Wi-Fi путями завершился кодом 1,
  корректно отразив недоступность Proxmox/гостей при доступном GPU; это
  подтверждение диагностики отказа, а не восстановления. Проверены diff и
  согласованность версии. Приватные доказательства остаются только в data.
- До изменений сохранён GitHub tag v0.6.5-pre-network-recovery-20261018.
  Ограничения: административной сессии Keenetic и подтверждённого физического
  MAC Proxmox нет; удалённое включение не выполнено. Требуется доступ к
  маршрутизатору либо проверка питания/кабеля на месте. Точная причина требует
  журналов хоста. VM остаётся на последней известной версии 0.6.5; новые
  исходники и история пока не синхронизированы с ней. Публикаций/согласований
  этого прогона нет, состояние прерванной подготовки требует сверки после
  возврата связи. Пропущенные часы не догоняются.

## 0.6.5 — 2026-10-17, 18:51: сетевой сбой при подготовке третьего материала

- После копирования нового NASA-текста и получения перевода пропало
  подключение рабочего компьютера к VM, Proxmox и общему API моделей.
  Диагностика обнаружила конкурирующие маршруты LAN/VPN; подключения через
  явно выбранный Wi-Fi также завершились тайм-аутом. Шлюз локальной сети
  доступен. Для восстановления нужен доступ к сети/серверам; текущий сеанс
  Windows не имеет прав администратора для изменения системных маршрутов.
- Сохранены исходник, исправленный редакторский кандидат, последняя известная
  запись подготовки и сетевой отчёт в ignored data. Локально проверены схема,
  URL, русский язык, числовые токены и длина кандидата. Независимая модель,
  LanguageTool и живая доставка исправленного текста остаются непроверенными.
- Publish для нового материала не вызывался, новой Postiz QUEUE и
  согласования от этого прогона нет. После восстановления сначала требуется
  сверка сохранённой записи; неизвестную операцию не повторять, истёкший
  час не догонять. Последние две доставки до сбоя подтверждены в MAX/Postiz,
  каждое сообщение видно один раз, адресат был на паузе.
- Ограничения: итог подготовки на VM после обрыва соединения неизвестен.
  Подробности и содержимое текста остаются приватными; код версии 0.6.5
  не изменён. Новая история и исходный архив сохранены локально/GitHub;
  синхронизация этой записи на VM ожидает восстановления подключения.

## 0.6.5 — 2026-10-17, 18:41: подготовка заранее с сохранением интервала отправки

- Обнаружено противоречие в почасовом промпте: ранний heartbeat предлагалось
  пропускать целиком, хотя код допускает подготовку заранее и вычисляет дату
  отправки как max(now + 120 секунд, последняя публикация + 3601 секунда).
  Уточнены промпт и инструкция; интервал фактических отправок, блокировки
  неизвестной доставки и запрет догоняющих публикаций сохраняются.
- Проверки: 3 существующих теста расписания прошли за 4.31 секунды — следующий
  пост до истечения интервала, отказ истёкшего слота и полный staging window.
  Перед работой сверены предыдущая verified доставка, Postiz PUBLISHED и MAX:
  оба опубликованных текста видны по одному разу, отправок и leases нет,
  max_test на паузе. Код пакета остаётся версии 0.6.5.
- Ограничения на момент записи: подтверждены две реальные публикации;
  новый материал этого часа ещё готовится. Почасовой выбор и контроль
  зависят от доступности Codex; приватные доказательства остаются ignored.

## 0.6.5 — 2026-10-17, 16:35: первая живая доставка и почасовой контроль

- Подтверждена одна реальная публикация NASA-текста в MAX в 16:32 Moscow:
  одна Postiz QUEUE, один verified dispatch, Postiz PUBLISHED. Браузерная
  квитанция проверила появление точного текста, сохранённый снимок просмотрен.
  Адресат max_test возвращён на паузу; другие маршруты не публиковались.
- Перевод Qwen прошёл явную редактуру; независимый Ministral одобрил точный
  кандидат, LanguageTool вернул ноль замечаний. В provenance и аудит записана
  редакторская правка, а не нетронутый автоматический перевод.
- Включена heartbeat-автоматизация Codex «MAX–Postiz — статьи каждый час»:
  каждый час в 40 минут выбирает новый разрешённый текст, проверяет,
  согласует точную версию и контролирует доставку. Использованный час
  пропускается; следующий новый выбор с 17:40 Moscow. Прежний четырёхчасовой
  сценарий остаётся на паузе. Промпт сохранён в prompts/.
- Проверки: 219 targeted tests passed, Ruff и diff --check прошли;
  подтверждены фактическая доставка, орфография, Postiz и возврат паузы.
  Код 0.6.5 сохранён в GitHub commit 246bd89. Исправлен документированный
  путь browser evidence: data/browser-publications; сами отчёты остаются ignored.
- Ограничения: пока подтверждена одна живая доставка, а не многочасовая
  устойчивость серии. Выбор и контроль требуют доступности Codex и его
  исполнительного компьютера; VM самостоятельно доставляет уже согласованное.
  Reddit не одобрен и не включён. Прямую ссылку на сообщение транспорт не
  возвращает; подтверждение опирается на точный текст, снимок и квитанцию.

## 0.6.5 — 2026-10-17: проверяемая редактура до создания черновика

- В живом NASA переводе модель меняла 11:59 p.m. на семантически верное 23:59,
  что не соответствует строгому сравнению numeric tokens. Gate не ослаблен:
  feedback теперь содержит оба набора чисел и указание сохранять запись,
  переводя пояснения без конвертации времени и единиц.
- Явный prepare --retry-record --candidate принимает редакторский title/body
  только для той же неудачной подготовки без вариантов и внешних действий.
  Новый перевод не запускается, точный кандидат проверяет независимая модель
  и LanguageTool. Сохраняются источник, слот, история и hash кандидата;
  provenance честно помечает редакторскую правку. Версия согласована до 0.6.5.
- Проверки: общий предыдущий набор 212 passed, новые 6 candidate-retry tests
  и 70 quality tests прошли; Ruff и diff --check прошли. Повтор полного
  целевого набора выполняется перед живым согласованием.
- Ограничения на момент записи: отправок этой серии нет; исходный перевод
  второго материала ещё проверяется. Изменения не подменяют одобрение Reddit
  и не снимают проверку точной версии, даты, адресата и фактической доставки.

## 0.6.4 — 2026-10-17: редакторская повторная проверка и защита границ цикла

- Живой reviewer обрывал длинный JSON по лимиту ответа. Промпт теперь требует
  до трёх коротких конкретных замечаний на русском и полный JSON; исправления
  должны опираться на исходник, без добавления научных предположений.
- Добавлен check_candidate без повторного перевода и revise-prepared: точный
  редакторский кандидат проходит прежние смысловые, числовые и языковые gates,
  независимую модель и LanguageTool. Версия Draft/Variant и hash обновляются
  согласованно; отклонённая правка сохраняет текст и блокирует публикацию.
- Добавлен abandon-prepared только для локального неподтверждённого варианта
  без внешних операций и mutation leases; сохраняются исходник, история и
  дедупликация. Исправлен тупик подготовленного текста после истечения часа.
- При синхронизации перед approval сравниваются все содержательные поля,
  включая media, sources, адресата и конфигурацию. Явный due-at тоже требует
  минимум 120 секунд. Версия согласованно повышена до 0.6.4.
- Проверки: предыдущий общий набор 178 passed; новые candidate tests входят
  в 69 quality passed, ещё 21 guard/correction test прошёл отдельно; Ruff и
  diff --check прошли. Все 25 startup checks зелёные. Штатный inspect подтвердил
  текущую авторизованную сессию и правильный канал MAX без ввода и отправки.
- Живая неудачная подготовка закрыта штатно после проверки отсутствия
  Draft/Variant, dispatch и Postiz. Публикаций этой серии пока нет; общий
  повторный набор и новый исходник проверяются. Reddit остаётся выключен.

## 0.6.3 — 2026-10-17: диагностика и исправление живого отказа качества

- Приватный журнал сохраняет фазы, ответы моделей и замечания LanguageTool;
  повторная редактура получает точный предыдущий кандидат и замечания.
  Усилена проверка русского заголовка, управления глаголов и смысловых связей.
- Реальный словарь ошибочно отклонил корректное «Магелланово». Добавлено
  узкое исключение с научным свидетельством для полного названия галактики,
  соответствующего английского исходника, точного правила и UTF-16 позиции.
  Сырые замечания и их разбор сохраняются; остальные ошибки блокируют текст.
- Добавлена безопасная отмена только подготовки без Draft/Variant и внешних
  операций; исходник, час и история сохраняются. Истечение часа до завершения
  подготовки откатывает создаваемые сущности и не оставляет зависший вариант.
- Добавлен воспроизводимый helper native-профиля OpenCode 2.0.17 с приватной
  резервной копией, ограничением длины ответа и отключением thinking Qwen.
  Адрес API и имена моделей сохранены. Версия согласованно повышена до 0.6.3.
- Проверки: 55 quality tests, 16 model-profile tests, 19 trace/cancel/retry
  tests и 3 expiry tests прошли отдельно; Ruff и diff --check прошли.
- Ограничения на момент записи: реальная генерация завершалась отказом
  качества до внешних операций. Первая доставка после исправления и почасовая
  автоматизация ещё проверяются; runtime evidence остаётся ignored.

## 0.6.2 — 2026-10-17: восстановление подготовки после живого тайм-аута OpenCode

- Первый живой prepare остановился с OPENCODE_GENERATION_FAILED до создания
  Draft/Variant и любых публикаций. Исходная запись и ошибка сохранены.
  Обе модели ответили через общий API; короткий запрос через тот же OpenCode
  прошёл за 28.7 секунды. Лимит ожидания развёрнутой задачи был 180 секунд.
- Добавлен явный prepare --retry-record для той же записи и текущего часа:
  сверяются исходник, политика, отсутствие вариантов и внешних операций;
  прежний slot и история ошибок сохраняются. Повтор неизвестной отправки
  эта команда не разрешает. Версия согласованно повышена до 0.6.2.
- Проверки: 11 новых retry tests, Ruff и diff --check прошли; ранее дополнительно
  прошли 23 browser-authorization/boundary tests (всего 118 до retry-изменения).
  На VM в ручном NASA source отсутствуют фоновые collect jobs. При установке
  исправлена конфигурация HTML source: extraction_profile должен быть строкой,
  даже при ручном режиме; схема после исправления прошла.
- Ограничения на момент записи: живой перевод ещё восстанавливается;
  отправок этого теста нет. Реальная доставка и почасовой контроль ещё
  требуют проверки и будут записаны отдельно. Приватные данные не включены
  в исходники; состояние до исправления сохранено в GitHub commit b7f8796.

## 0.6.1 — 2026-10-17: отдельный почасовой тест переведённых статей

- Перед изменениями исходный commit 29f01ac сохранён на GitHub tag
  v0.6.0-pre-hourly-tests-20261017. На VM сохранены закрытые копии исходников,
  конфигурации и PostgreSQL dump; до работ активных dispatches и mutations нет.
- Зафиксировано новое поручение владельца: выбирать, проверять и публиковать
  одну новую статью в час через max_test. Оно не включает Reddit или Пикабу.
  Версия согласованно повышена в pyproject.toml и __init__.py.
- Добавлены generic ArticleQuality (Qwen → независимый Ministral → LanguageTool),
  отдельные промпты и helper копирования полного narrative-текста по проверенной
  NASA SVS-ссылке. Поисковый excerpt и подписи медиа не подменяют статью.
  Исправлено реальное отличие API: metadata URL использует http, при этом
  запрос, сохранённая ссылка и разрешённый источник остаются HTTPS.
- Добавлен защищённый журнал почасового цикла, проверка прав, дат, источников,
  hash исходника/перевода, отдельные prepare/publish/status и согласование
  точного reviewed-hash по поручению владельца. Отправляет прежний worker;
  ошибочные и неизвестные результаты не запускают повторную публикацию.
- Postiz умеет один раз создать связанную QUEUE запись с датой; прежний
  stage_remote без даты сохраняет DRAFT. Подтверждение требует verified
  dispatch и Postiz PUBLISHED; завершённый тест возвращает адресат на паузу.
  Добавлен ручной режим источника без фоновых collect jobs, пример политики,
  инструкция и промпт почасового контроля.
- Проверки: 95 targeted tests прошли (52 cycle/hub/bridge, 36 quality/manual,
  7 NASA fetch), Ruff и git diff --check. Все службы, контейнеры, HTTP/TCP
  и каталог моделей доступны. Реальная NASA-ссылка прочитана: 820 символов
  полного исходного narrative-текста, без скачивания медиа и публикации.
- Ограничения на момент записи: это проверки кода и инфраструктуры; первый
  живой перевод/почасовая доставка ещё проверяются. Reddit не одобрен,
  почасовая автоматизация Codex пока не включена. Живые результаты фиксируются
  следующей записью; исходные секреты и runtime evidence остаются ignored.

## 0.6.0 — 2026-10-17: уточнение заявки Reddit API и актуальный порядок доступа

- До изменений исходный commit 3fc3e93 сохранён на GitHub в tag
  v0.6.0-pre-reddit-access-20261017.
- Проверены действующая Responsible Builder Policy, поля Data Access Request
  и прежний общий ответ поддержки. Форма открылась в рабочем браузере;
  сетевой доступ к ней непосредственно с Linux VM повторно не проверялся.
- Через авторизованный Gmail в прежний тикет отправлено подробное продолжение
  с запросом решения по личному некоммерческому сценарию вне Devvit:
  read-only API, локальный inference, перевод и внешнее распространение.
  Запрошены порядок регистрации и требования к объёму, хранению и удалению;
  новая заявка-дубликат не подавалась. Приватные детали и снимок — только
  в игнорируемых data; исходный репозиторий не открывался публично.
- Актуализированы документ доступа, Linux-инструкция и промпт переноса;
  добавлен промпт продолжения получения доступа. Описаны поля формы,
  callback текущего OAuth-helper и отдельные этапы проверки после одобрения.
- Проверки: Gmail показал «Сообщение отправлено», исходящее письмо видно
  в той же переписке. Локальный OAuth status подтвердил отсутствие client ID,
  client secret, refresh token и user agent, false для обоих разрешений
  и automation_enabled; сетевых API-запросов этот status не выполняет.
  git diff --check и check-ignore приватных доказательств прошли.
- Ограничения: отправка не доказывает приём уточнения командой рассмотрения
  или одобрение. OAuth и API-сбор не включены, внешних публикаций не было.
  Scheduler, полная дедупликация и обработка удаления внешних копий ещё нужны.
  Изменена документация; код и версия пакета не менялись, тесты кода не запускались.

## 0.6.0 — 2026-10-15: автозапуск VM и проверка редакционного стека

- До изменений текущий исходный commit 88ae7d9 сохранён в GitHub tag
  v0.6.0-pre-autostart-20261015; исходные конфигурации VM 109 и 112 сохранены
  на Proxmox в закрытых root-файлах.
- Proxmox теперь запускает VM 109 с LLM первой (order 10, up 90 секунд),
  VM 112 с редакцией второй (order 20, up 30 секунд). VM 110 сохранена
  выключенным резервом; LXC 111 с собственным автозапуском не менялся.
  Порядок воспроизводится отдельным скриптом и при новом создании VM 112.
- В VM 112 включён автозапуск защищённых display/VNC/noVNC; ручная служба
  входа владельца в MAX осталась отдельной. Docker, nginx, Hub, OpenCode,
  LanguageTool и restart policy основных Postiz-контейнеров проверены.
- Добавлены скрипт проверки с Windows и read-only Linux проверка systemd,
  контейнеров, HTTP/TCP и каталога моделей; режим -Deep выполняет один
  реальный короткий ответ Qwen и Ministral. Прокси LAN исключён.
- Проверки: `bash -n` Proxmox-скрипта и его исполнение прошли; оба порядка
  подтверждены `qm config`. Базовый healthcheck прошёл все проверки;
  первоначальный deep check выявил, что 16 токенов Qwen тратит на скрытое
  рассуждение. Тестовый запрос исправлен на `enable_thinking=false`, после
  чего обе модели дали завершённые ответы. VM 112 перезагружена при нуле
  активных dispatches/mutation leases и всех paused targets; Docker, Hub,
  Postiz и дисплейные службы поднялись сами. После перехода Temporal в healthy
  итоговый deep check прошёл с кодом 0. После перезапуска в БД по-прежнему
  один исторический published dispatch, нет активных leases, все targets paused.
- Ограничения: реальная загрузка Proxmox и физического GPU-узла после
  отключения питания не проверялась. Отдельный GPU-компьютер запускается
  независимо; действительность браузерной сессии MAX и доставка поста не
  подтверждаются инфраструктурным healthcheck.

## 0.6.0 — 2026-10-15: инструкция по ручной публикации на Linux VM

- Добавлена пошаговая инструкция для собственного текста и ручного перевода
  разрешённого материала Reddit: ссылки на Hub, Postiz, браузер и канал MAX,
  вход, создание и синхронизация черновика, календарь, согласование, проверка
  доставки и действия при unknown.
- Уточнено фактическое поведение кнопки «Открыть черновик в Postiz»: она
  создаёт запись, а вкладку нужно открыть отдельно. Отмечены статус QUEUE,
  роль владельца и отдельная проверка прав для чужого текста.
- Проверки: кнопки и переходы сверены с Hub UI/API и документацией 0.6.0;
  прямые HTTP-запросы к Hub и Postiz вернули 200. Прежний 503 воспроизводился
  только через прокси рабочего компьютера. Файл доступа проверен на наличие
  паролей без вывода значений; секреты остаются в ignored data.
- Ограничения: инструкция описывает ручной путь, повторную живую публикацию
  не выполняли; одобрения Reddit и полного автоматического цикла пока нет.

## 0.6.0 — 2026-10-14: повторное обращение о разрешённом доступе Reddit

- До изменения истории проверен сохранённый на GitHub main и release tag
  v0.6.0-reddit-intake на commit 535aaa2; исходная версия доступна для возврата.
- Официальная форма недоступна в браузере из-за ERR_NAME_NOT_RESOLVED.
  Через уже авторизованный Gmail отправлен один запрос на указанный в Help
  Center контакт API: с описанием личного некоммерческого сценария, объёма
  10 публикаций каждые четыре часа, локального перевода и внешнего распространения.
  Отдельно запрошены разрешённый путь подачи и требования к правам авторов.
- Проверки: поиск предыдущих обращений за 30 дней не дал результатов;
  Gmail показал подтверждение отправки, письмо открыто в «Отправленных».
  Точный текст и снимок сохранены только в ignored data; git check-ignore пройден.
- Ограничения: это отправленное обращение, не подтверждение получения Reddit,
  не зарегистрированный API ticket и не одобрение. OAuth и сбор Reddit не включены,
  автоматическое расписание не запущено; обработка удаления внешних копий
  остаётся нерешённой. Код и runtime-конфигурация не менялись, тесты не запускались.

## 0.6.0 — 2026-10-14: установка двух входов и итоговая проверка

- Версия 0.6.0 установлена на Linux VM, схема PostgreSQL обновлена до 0006.
  Перед установкой сохранены локальные private backups public-схемы БД
  и прежних исходников. Runtime TOPIC, credentials, browser profile и volumes
  сохранены; Postiz image 0.5.0 не менялся, обновлён Python Hub.
- Проверены отсутствие sending/unknown и mutation leases перед установкой.
  После обновления рабочие счётчики прежние: 21 story/draft, два variants,
  один исторический dispatch, ноль активных dispatches; все адресаты на паузе.
- Реальные Qwen → Ministral → LanguageTool подготовили собственный английский
  технический пример в изолированной PostgreSQL-схеме: ready, проверен дубль,
  reddit_requests=0, postiz_drafts=0, external_posts=0, production_rows_changed=0.
  Схема после проверки удалена; это не материал, полученный от Reddit.
- Проверены реальный owner UI и reload, отдельные поля ручного ввода и Gmail,
  пустое поле пароля, ноль page errors. Исправлено доступное имя MAX selector.
  Первые QA-запуски выявили стартовый 502 и точное имя selector; readiness
  и aria-label исправлены, итоговый QA прошёл. Postiz LOCAL login/calendar/reload
  также прошли без page errors и старых localhost запросов.
- Полный Linux run: 324 passed; после финального изменения API и дополнительной
  проверки неизвестного результата Postiz отдельно прошли 20 intake tests.
  Это не повторный полный run на 325 тестах. Ruff, pip check, diff check прошли;
  wheel и sdist собраны. Gmail TLS соединение проверено без авторизации.
- IFTTT/Reddit account connection и Gmail login пока требуют действий владельца.
  Окно IFTTT сообщает о недоступности reCAPTCHA. Gmail credential не задан,
  забор почты выключен; новых публикаций нет. Два входа и подготовка черновиков
  реализованы; живой автоматический цикл из IFTTT и партии 10/4 часа не заявляются.

## 0.6.0 — 2026-10-14: общие Linux проверки перед установкой

- На Linux завершился полный набор: 324 passed за 156.90 s, включая реальные
  PostgreSQL migrations/locking/restore в случайных изолированных схемах.
  Отдельно прошли 37 Reddit/PostgreSQL tests, Ruff и pip check.
- Windows targeted run: 69 passed. Общий Windows run остановлен: локальная
  тестовая PostgreSQL 127.0.0.1:55438 недоступна. Вместо выдачи этой проверки
  за успешную весь набор выполнен на сервере в изолированных схемах.
- Предварительная синтетическая quality probe использовала старый путь
  migrations и завершилась до вызова моделей; helper исправлен на путь
  проверяемого дерева исходников. Рабочая схема не менялась.
- Открыта регистрация IFTTT: страница сообщает о недоступности reCAPTCHA.
  Аккаунт, OAuth Reddit и Gmail остаются неподключёнными; обход не выполнялся.

## 0.6.0 — 2026-10-14: общая очередь ручного отбора и IFTTT

- До изменений сохранён GitHub tag v0.5.0-pre-reddit-intake-20261014
  на исходном commit a7e0cde. Прежние записи истории сохранены.
- Добавлены форма ручного ввода Reddit в Hub и отдельный вход IFTTT через
  read-only Gmail IMAP. Оба используют новую таблицу PostgreSQL (migration 0006)
  с уникальностью Reddit ID, нормализованного исходника и готового перевода.
- Ссылка без текста сохраняется закладкой без сетевого чтения Reddit.
  Права на точный исходник подтверждает owner; изменение текста отзывает
  подтверждение. Почта не может передать права согласования или публикации.
- Очередь использует сохранённый захват и явное восстановление после обрыва;
  Qwen → независимый Ministral → LanguageTool создают отдельный MAX-вариант.
  Нет автоматического создания Пикабу-варианта для этой очереди.
- Добавлены настройки Gmail и секретный шаблон IFTTT. Читается только ярлык
  Reddit-IFTTT, до 25 писем по 128 KiB, сохраняются UID/UIDVALIDITY.
  Письма не изменяются; ошибки доступа останавливают автоматические попытки.
  Credential хранится только в ignored data, ответы API его не раскрывают.
- Добавлены операторская инструкция и сохранённый промпт. Рабочие секреты,
  cookies и почтовые настройки исключены из исходников и source archive.
- Проверки: 69 targeted tests прошли на изолированном SQLite, Ruff и pip check
  прошли. PostgreSQL, серверный интерфейс и живые модели проверяются отдельно.
- Ограничения: аккаунт IFTTT и Reddit connector ещё не подключены, Gmail
  app password отсутствует. Доставка IFTTT/Gmail и новые публикации MAX
  не подтверждены. Автоматические партии по десять каждые четыре часа
  и автоматическое согласование не включены; смысловые дубли/удаление копий
  требуют следующего этапа. Публичный API/RSS Reddit меняют доступность;
  долгосрочная работа стороннего коннектора не гарантируется.

## 0.5.0 — 2026-10-14: подтверждение перевода и перезапуска OpenCode

- Реальный restart OpenCode сменил credential; уже созданный client
  перечитал его и успешно выполнил inference без пересоздания объекта.
  Значения паролей в отчёт не выводились.
- На собственной синтетической английской истории прошла вся цепочка
  Qwen → Ministral → локальный LanguageTool, результат 352 символа.
  Это реальный вызов моделей через OpenCode, но не живой Reddit:
  reddit_requests=0, external_posts=0. Ранее записанная неудача относится
  к предыдущему запуску до исправлений.
- Общий набор завершился: 302 passed; после последних исправлений
  отдельно прошли 17 credential/Reddit tests и Ruff. pip check прошёл.
- Ручной вход Linux MAX использует существующий проверенный login transport,
  ограничен четырьмя часами и запускается с NoNewPrivileges=yes.
  Автозапуск GUI при boot не включён. Nginx ожидает network-online;
  provision script согласован с фиксированным минимумом RAM 10 GiB.
- Прежние записи истории сохранены. Reddit application/refresh token,
  новое имя публичного канала и production автопубликация не подтверждены;
  запросы на ручной вход и отправку официальной заявки переданы владельцу.

## 0.5.0 — 2026-10-14: работающий Linux экземпляр и проверки переноса

- Успешно собран max-postiz-linux:0.5.0, image SHA
  7940324a4e3d4f7193826b90679dfba192689b335fb9d8c53071277d01fb82e9.
  Новый frontend использует LAN origin. Проверены LOCAL login, календарь,
  reload, отсутствие page errors и запросов к прежнему localhost:4007.
  Повторная UI-проверка под systemd NoNewPrivileges=yes прошла.
- Восстановлены обе БД. В Hub 21 story/draft, два variants и один старый
  dispatch; в Postiz одна PUBLISHED-запись и DRAFT. Проверены нулевые active
  dispatches/mutation leases и пауза всех адресатов. Девять контейнеров Linux
  запущены, включая отдельную PostgreSQL Hub; служебная история Temporal новая.
- MAX provider вызван на существующем DRAFT: bridge/status/pending прошли,
  target paused, approval=false, external_posts=0. Живой доставки из Linux нет.
- Установлен штатный Google Chrome с sandbox и штатным AppArmor-профилем;
  глобальное разрешение user namespaces не ослаблялось. Подготовлен ручной
  owner login через noVNC: loopback backend, VPN/LAN ACL, owner session и
  Origin gate. Проверены anonymous redirect, viewer 403, owner 200,
  foreign Origin 403. Браузер требует ручной авторизации владельца.
- У публичного и внутреннего Postiz разные origins: добавлено явное
  POSTIZ_PUBLIC_ORIGIN. Разрешённый upload URL переписывается на внутренний
  endpoint; посторонние и scheme-relative origins не принимаются.
  Reconnect helper больше не привязан к localhost и его cookie domain.
- Старый Windows worker остановлен. Compose остановлен без удаления volumes;
  после обнаруженного повторного запуска restart policy восьми прежних
  контейнеров изменена на unless-stopped, затем они остановлены повторно.
- Доизменённый GitHub snapshot дополнен двумя исходными корневыми metadata
  файлами без переписывания первого тега: branch pre-linux-vm-backup,
  tag v0.4.1-complete-pre-linux-vm-20261014, commit 54c9c39, 205 файлов.
- Полный набор: 302 passed за 257.82 s, Ruff и pip check прошли.
  Позднейшие проверки смены credentials/Reddit: 17 passed.
- OpenCode client перечитывает managed credentials перед запросами,
  сохраняя приоритет явного env secret; wrapper заменяет access.json атомарно.
  Для JSON-ответов Reddit введены ограниченные повторные попытки без обхода
  quality gate. Промпт review не требует придумывать новые события ради концовки.
- Ограничения: заявка Reddit не отправлена (официальная форма с VM: 403),
  OAuth-приложения/токенов нет. Синтетический тест сложной цепочки перевода
  пока не прошёл целиком; это не выдаётся за живой Reddit или готовую редакцию.
  Batch scheduler/дедупликация Reddit, автоматические согласования и удаление
  источников/постов ещё не реализованы. Автоматическая публикация выключена.
  Операционная инструкция: docs/LINUX_DEPLOYMENT.md.

## 0.5.0 — 2026-10-14: проверки Linux и исправление сборки frontend

- Обе модели дали реальный ответ через OpenCode 2.0.17 внутри Linux VM:
  proxmox/qwen35-9b и proxmox/qwen25-coder-7b (Ministral).
- 23 отдельных Reddit/portability tests и Ruff прошли после исправления
  регистрации SQLite metadata. Добавлен read-only OAuth authorization helper,
  токены сохраняются в игнорируемом .env.local, state проверяется в callback.
- Сборка frontend webpack прошла компиляцию и TypeScript, затем обнаружила
  потерю default-stylesheet.css при bundling jsdom. В Next config явно
  externalized isomorphic-dompurify/jsdom; повторная сборка ещё проверяется.
- Фактический маршрут компьютера владельца — существующий WireGuard,
  source 10.77.0.2. Этот адрес разрешён firewall VM; дополнительная учётная
  запись Tailscale не нужна, установленный daemon выключен, его правила убраны.
- Попытка live migration системного диска завершилась QMP timeout:
  root остаётся на local-zfs, контейнеры — на отдельном 160 GiB диске box.
  Sync root zvol восстановлен в standard перед восстановлением БД.
- sdist теперь включает Linux shell scripts/units, текстовые промпты и
  корневые Git/Docker metadata. Заявка Reddit и внешняя доставка не выполнены.

## 0.5.0 — 2026-10-14: Linux VM и подготовка Reddit OAuth

- На Proxmox создана отдельная Ubuntu 24.04 VM 112: 4 vCPU, 10 GiB RAM,
  системный диск 120 GiB на local-zfs, адрес DHCP 10.20.30.45.
  Существующая VM 109 и общий API LLM не перенастраиваются.
- После проверки задержек SSD/ZFS к новой VM добавлен отдельный диск
  160 GiB на box для контейнеров. Bootstrap, systemd units, firewall,
  внутренний bridge и сборка frontend Postiz под LAN origin сохранены
  в deployment/linux. Во время начальной установки sync отключался только
  для нового системного zvol; таймер восстановления вернул sync=standard.
- Подготовлены приватные дампы Hub/Postiz после проверки: все targets paused,
  нет активных dispatches, sending/unknown и mutation leases; в Postiz одна
  опубликованная запись и один черновик. Cookies Windows не переносились.
- Добавлен Reddit OAuth read client без анонимного fallback и повторов 429/403,
  текстовый shortlist, перевод Qwen, независимый review Ministral и обязательная
  локальная проверка LanguageTool. Промпты сохранены отдельно в prompts.
- Проверки: 13 новых локальных тестов и Ruff прошли; доступ к /v1/models
  с новой VM подтверждён. Это ещё не проверка генерации через OpenCode,
  Reddit OAuth, перенесённого Postiz или доставки в MAX.
- Ограничения на момент записи: сборка/перенос продолжаются, Reddit не одобрен,
  MAX требует нового входа владельца; автоматический цикл не включён.
  Официальная форма Reddit при запросе с VM вернула 403; обход не выполняется.
  Архив исходников теперь сохраняет также .dockerignore и .gitattributes.

## 0.5.0 — 2026-10-14: изолированная проверка переносимости

- Отдельный запуск portability tests выявил зависимость SQLite schema от
  порядка импортов: hub_targets отсутствовала при раннем создании базового
  Service. Регистрация hub metadata теперь выполняется до создания схемы
  для обоих backend, как уже делалось для PostgreSQL.
- Для Linux units/YAML/CJS/промптов закреплены LF; открытый bind внутреннего
  Hub документирован рядом с настройкой и ограничивается firewall VM.
- Проверки повторяются отдельно; живые внешние публикации не запускались.

## Не выпущено — 2026-10-14: начало переноса в Linux VM

- До изменений создан приватный GitHub repository max-postiz-editorial:
  исходный снимок 0.4.1, commit 15ef006, tag
  v0.4.1-pre-linux-vm-20261014. Все 203 файла сверены с исходным архивом,
  индекс проверен по allowlist и просканирован на runtime-секреты.
  Push main и тега выполнен, приватность и удалённый SHA подтверждены.
- Владелец выбрал Linux VM с существующей LLM и разрешил оформление
  доступа Reddit. Проверка серверного доступа и подготовка реализации начаты;
  создание VM, OAuth-доступ и автопубликация пока не объявляются выполненными.

## 0.4.1 — 2026-10-14: план серверной редакции и профиля Reddit

- По уточнению владельца зафиксированы десять отдельных публикаций каждые
  четыре часа, до 60 в сутки: английские истории, наука и юмор, без политики/NSFW.
  Для этого профиля запрошено автоматическое согласование по правилам.
- Подготовлены варианты Linux/Windows VM, LAN/VPN/HTTPS и перенос URL Postiz,
  новая авторизация браузера, политика качества, дедупликация и перезапуск.
  Сохранены план, промпт, выключенный JSON-пример и неотправленный черновик
  заявки Reddit. Начальный формат — текст; медиа/OCR вынесены отдельно.
- Проверены текущие инструкции/код и официальные требования Reddit,
  Tailscale и Caddy. Владелец уточнил: OAuth-приложение ещё не создано.
  OAuth-доступ и права на перевод/внешнюю публикацию остаются условиями запуска;
  текущий MAX adapter не умеет автоматически отзывать пост при удалении источника.
- Версия исполняемого кода не менялась. VM, публичное имя канала и рабочая
  конфигурация не менялись; новый сбор и авторежим не включены. Полученные
  данные входа не внесены в документы или публикуемую конфигурацию.
- JSON-пример проверен: выключен, 6 слотов × 10 = 60 постов в сутки,
  OAuth/права/удаление отмечены неподготовленными. Обновлены переносимые
  артефакты с планом и промптом; runtime-регрессия для документации не запускалась.

## 0.4.1 — 2026-10-13: тестовая публикация подтверждена

- По явному согласованию владельца тестовый текст без вложений поставлен
  в Postiz на 15:21 Europe/Moscow; агент согласовал ревизию 3 и отправил
  её через прежний браузер MAX. Одна попытка, один новый пост.
- Подтверждены точный текст после reload и повторного открытия браузерной
  сессии; Postiz получил PUBLISHED, Temporal workflow завершён COMPLETED.
  Все адресаты после проверки снова paused. Новая живая доставка подтверждена.
- Исправление browser authorization проверено 64 тестами: 48 browser/bridge
  (77.41 s) и 16 hub/PostgreSQL (18.55 s); Ruff прошёл. Артефакты 0.4.1
  обновлены, доказательства и журналы только в ignored data.
- Обновлены промпт адаптера, README, инструкция и отчёт живой публикации;
  результат сверки native ID явно отделён от локального ID операции.
- Native ID и permalink MAX не извлекаются: browser-... — ID операции.
  Чистая повторная сборка overlay, медиа/видео, правка и удаление опубликованного
  сообщения остаются отдельными проверками. Исходный проект MAX не перезаписывался.

## 0.4.1 — 2026-10-13: проверка согласования перед браузерной отправкой

- После явного согласования тестового текста владельцем обнаружена
  несовместимость: browser worker проверял legacy Intent вместо hub Dispatch.
  Добавлена проверка новой очереди без включения legacy-публикаций.
- Перед открытием браузера и непосредственно перед кликом проверяются
  sending, действующая lease, дата, TargetApproval, актуальная версия,
  адресат, пауза, полный snapshot и вложение; повторяется guard Postiz.
- 48 тестов browser/MAX bridge прошли (77.41 s), включая десять новых
  проверок авторизации настоящего worker и прежние browser-контракты.
  Дополнительно 16 hub/PostgreSQL тестов прошли (18.55 s), Ruff прошёл.
  Тестовая живая отправка продолжается.
- Версия пакета и __version__ согласованы. Текст владельца не изменён;
  реальная доставка пока не объявляется успешной.
- Уточнена документация результата браузера: external_id browser-...
  идентифицирует локальную операцию, native ID/ссылка сообщения MAX
  не извлекаются. Не выдавать его за настоящий идентификатор MAX.

## 0.4.0 — 2026-10-13: подготовка тестовой публикации

- По запросу владельца создан отдельный текстовый draft в Postiz для
  прежнего max_test, импортирован в агент через реальный MAX bridge.
  Проверены пауза адресата, отсутствие активных dispatch и mutation lease.
- Точный текст предложен владельцу для согласования по AGENTS.md.
  Состояние awaiting_text_approval хранится в ignored data; согласование,
  постановка в QUEUE и внешняя отправка до ответа не выполнялись.
- Версия кода не менялась; новая живая доставка пока не подтверждена.

## 0.4.0 — 2026-10-13: запуск компонентов

- По указанию владельца запущены локальный PostgreSQL на 55438,
  Docker Desktop и стек Postiz, OpenCode 2.0.17 на 4108, панель и worker
  редакции MAX на 8090. OpenCode и агент работают фоновыми процессами;
  отдельный автозапуск служб Windows не устанавливался.
- Проверены реальный ответ Qwen через OpenCode и общий API 8083,
  HTTP панели и Postiz, локальный вход владельца, восемь контейнеров
  (семь healthy), действующая интеграция MAX и живой pending-мост из контейнера.
- Browser inspect подтвердил доступ к публикации MAX; сообщение не отправлялось.
  Все адресаты сохранили паузу, активных dispatch нет. Состояние и PID
  сохранены в ignored data; runtime-секреты в историю не включены.
- Версия кода не менялась. Проверки запуска не заменяют приёмку реальной
  доставки; прежнее ограничение чистой сборки адаптера сохраняется.

## 0.4.0 — 2026-10-13

- Добавлен собственный провайдер MAX — браузер для Postiz 2.25.1: подключение
  через штатный API, редактор, календарь, pending/status и блокировка изменений.
  Отправляет только наш агент через прежний браузер; токен MAX Bot API не нужен.
- Тестовый канал подключён внутри Postiz. Реальная Qwen3.5-9B подготовила
  черновик; проверены редактор, сохранение правки и импорт ревизии 2.
  Проверен вызов скомпилированного провайдера к живому агенту: pending,
  review_pending, paused; согласований и новых внешних публикаций 0.
- Миграция 0005 добавляет зеркало постов. Согласование связано с полным
  снимком, адресатом, точной датой и хешем медиа. Правки снимают согласование;
  sending/unknown блокируют изменение и слепую повторную отправку.
  Авторский текст без источников отдельно подтверждает владелец.
- Проверки: 276 passed (531.27 s), повторные 22 ключевых теста passed
  (62.39 s), Ruff, скомпилированный контракт провайдера и реальный HTTP-мост.
  Восемь контейнеров запущены, семь healthy; activity worker очереди MAX виден.
- Образ собран и развёрнут; после первой полной сборки исправлены порядок
  импортов и регистрация очереди по закреплённым SHA-256 compiled-модулей.
  Чистая повторная сборка актуального Dockerfile не подтверждена из-за
  ресурсов Docker/WSL; ограничения описаны в отчёте адаптера.
- Во время диагностики отозван и заменён локальный пароль PostgreSQL;
  приватные настройки обновлены, панель перезапущена. Значения не сохраняются
  в документах и исходном архиве.
- Обновлены промпты, инструкция, история и переносимые артефакты 0.4.0.
  Изменения ограничены текущим проектом. Живая доставка остаётся отдельной приёмкой
  после согласования конкретного текста; адресаты оставлены на паузе.
- ZIP relocation smoke прошёл: 197 файлов, targets disabled, без runtime
  секретов; сохранён final Docker image для восстановления. Source patch
  применён к закреплённой базе без сети. Аудит source MAX относительно
  импортированного снимка: 80/85 совпадают, пять файлов источника отличаются;
  они не перезаписывались адаптером. Секреты сканируются в ZIP, wheel и sdist.

## 0.4.0 — 2026-10-12 (в разработке)

- Реализуется собственный провайдер MAX — браузер для установленного Postiz
  2.25.1 и локальный мост к редакционному агенту. Bot API не используется.
- Добавлены зеркало Postiz, миграция 0005, контроль версии/даты/вложений,
  отдельное подтверждение авторского текста владельцем и блокировка правок
  на время sending/unknown. Делегированный ключ не даёт права согласования.
- Первые 15 тестов адаптера прошли; сборка и живая проверка продолжаются.
  Новые внешние публикации не отправлялись.

## Не выпущено — 2026-10-12: подключение MAX внутри Postiz

- Исправлено ошибочное сравнение Vezdepost с Postiz: запрос OWNER:main
  относился к другому репозиторию. Число 652 не характеризует отставание
  Vezdepost; этот вывод удалён из плана и документации.

- Проверен тестовый адресат -79860712657053 и список Add Channel:
  установленный Postiz 2.25.1 не содержит провайдера MAX.
- Владелец подтвердил, что бот не создан; токена и нативной интеграции нет.
  Подключение не выполнено, фиктивная запись в БД не создавалась.
- Проверен MAX provider Vezdepost на commit ff4dbe31bfd5209935d32303de2be1def56ba9ad;
  зафиксированы provenance, требования прав и план адаптации к установленной версии.
- Сохранена инструкция MAX_POSTIZ_CONNECTION.md с официальными шагами
  создания и модерации бота. Работающая инфраструктура и маршруты не менялись;
  внешних публикаций нет. Версия исполняемого пакета остаётся 0.3.2.

## 0.3.2 — 2026-10-12

- По уточнению владельца подключён общий API http://10.20.30.95:8083/v1
  вместо отдельного 8080. Основная модель — proxmox/qwen35-9b;
  Ministral — явный выбор proxmox/qwen25-coder-7b.
- Проверены GET models/health, прямые ответы обеих моделей и реальные
  ответы через OpenCode; Qwen подготовил структурированный русский черновик.
- Исправлен HTTP 503 от унаследованного прокси: скрипт запуска добавляет
  настроенные приватные IP в NO_PROXY дочернего OpenCode, сохраняя прокси
  для остальных адресов. Добавлен регрессионный тест.
- Обновлены активная конфигурация, переносимый пример, промпты, правила
  проекта и отчёт LLM_CONNECTION_REPORT.md. Версия пакета — 0.3.2.
- Проверки: 26 тестов прошли (29.09 s), Ruff src/scripts/tests прошёл;
  панель показывает основную Qwen и подключённый Postiz. Wheel/sdist 0.3.2
  и переносимый ZIP обновлены; секреты исключены.
- В пробном черновике есть ошибка source_ids: подтверждена генерация,
  редакционная готовность к публикации не подтверждена. Адресаты на паузе,
  внешних постов нет, исходный MAX не менялся.

## 0.3.1 — 2026-10-12

- Установлен Docker Desktop 4.94.0 для пользователя: Engine 29.8.2, Compose 5.5.1.
  SHA-256 установщика и подпись Docker проверены. WSL 2.6.1 уже был установлен.
- Развёрнут Postiz 2.25.1 на http://localhost:4007: восемь контейнеров работают,
  семь сервисов имеют успешный healthcheck; admin-tools работает без healthcheck.
  Все образы закреплены по digest в `deployment/postiz/images.lock.yaml`.
- Создан локальный владелец, Public API подключён к редакции. Учётная запись
  и ключ сохранились после перезапуска Postiz и его PostgreSQL; интеграций пока 0.
- Исправлены повторная привязка `127.0.0.1`, DNS-зависимый healthcheck Temporal
  и конфликт порта 8080: Temporal UI доступен на http://localhost:8088.
  Сеть Temporal теперь принадлежит Compose-проекту `max-postiz`.
- Добавлены скрипты управления, bootstrap владельца, фиксации образов и
  браузерной QA. Закрыт вывод cookies в ошибках QA, диагностические сессии
  аннулированы сменой JWT signing key. Секреты остаются в ignored-файлах.
- Сохранён промпт развёртывания; добавлены правила постоянного ведения истории
  в `AGENTS.md` и включение этих файлов в переносимый исходный архив.
- Согласованы версия пакета и `__version__`.
- Проверки: Docker Compose config, 25 контрактных тестов (43.39 s), Ruff,
  pip check, реальные GET integrations/posts, вход и календарь Postiz после
  reload, 0 ошибок JavaScript. Панель редакции перезапущена и видит Postiz.
- Собраны wheel/sdist 0.3.1 и исходный ZIP из 170 файлов. Промпты, правила и
  история включены; приватные env/runtime исключены. Проверка актуальных
  секретов в ZIP и relocation smoke на новом пути прошли. 85 исходных файлов
  MAX сохранили прежние SHA-256.
- MAX/Пикабу сохраняют прежние маршруты и паузу; новых внешних постов нет.
  Нативные социальные интеграции Postiz и approval guard не настроены;
  недоступность LLM остаётся отдельным ограничением.

## 0.3.0 — 2026-10-11

Первичная запись восстановлена по документации и отчёту проверки проекта.

- Реализована редакционная связка: сбор RSS/HTML/API, PostgreSQL-архив,
  дедупликация, локальная LLM через OpenCode, версии, согласование и календарь.
- Подключены прежние адресаты MAX и Пикабу; публикации остаются на паузе.
- Добавлены Postiz API-адаптер и подготовленный Compose, импорт истории MAX,
  зашифрованная резервная копия и переносимый исходный архив.
- Зафиксированы 254 регрессионных теста и 51 дополнительная проверка
  (наборы пересекаются). Живые LLM и Postiz в этой версии не подтверждены.

## 0.12.0 — 2026-10-31: явный локальный HTTP proxy для Telegram

- В тестовой копии добавлен `options.proxy_env`, например `TELEGRAM_PROXY_URL`.
  Разрешён только явно выбранный HTTP proxy на loopback с указанным портом,
  без userinfo, постороннего path, query и fragment. Ambient proxy-переменные
  не включают маршрутизацию, отсутствующая явная настройка не заменяется direct.
- TLS, `trust_env=false`, фиксированный Telegram API origin, запрет redirects,
  exact approval, durable шаги и unknown сохраняются. Injected fixture transport
  не переопределяется proxy mounts и не становится живой интеграцией.
- Проверки: 146 Telegram HTTP/Unicode/media/authorization/proxy тестов passed;
  Ruff для изменённых Python-файлов прошёл. Документация настройки находится
  в `docs/TELEGRAM_PROXY.md`; системные proxy/VPN и исходный checkout не менялись.
- Ограничения: SOCKS не включён; смена env требует нового экземпляра адаптера.
  Создание бота/канала, GET API root и inspect не доказывают доставку поста.
  Живая публикация этой правкой не проверялась; полный QA после изменения
  должен относиться к обновлённым hashes, а не к прежнему frozen snapshot.

## 0.12.0 — 2026-10-31: свежая сверка известной записи VK browser

- Reconcile известного ID выполняет два новых чтения стены даже при прежнем
  confirmed-журнале. Старый proof подтверждает прошлую доставку; при удалённом
  или изменённом тексте/авторе/фото возвращается unknown, ID сохраняется,
  прежний proof отмечается как historical. Повторной отправки/загрузки нет.
- Проверки: 7 focused Playwright/HTTP fixture-тестов passed, включая обе свежие
  загрузки, удалённую запись и смену текста, автора, фото; Ruff прошёл.
  Полный обновлённый модуль и повторный общий QA проверяются отдельно.
- Ограничения: финальные живые DOM selectors VK и новая живая публикация
  по-прежнему не подтверждены. Fixture остаётся fixture и не получает
  verified=true; исходный checkout и рабочий сервер не менялись.

## 0.12.0 — 2026-10-31: личная стена VK и строгая граница browser receipt

- Добавлен явный `personal-wall-settings-v1` для собственной положительной
  стены: точный account/wall, новый пустой composer, пустые соавторы, видимость
  «Все», отсутствие лишних режимов и scoped media. Наблюдённый включённый по
  умолчанию Story switch выключается штатно после отдельного durable intent
  и повторной авторизации; перед click проверяется снова. Это доказательство
  настройки отправителя, а не независимая проверка всех Story аккаунта.
- `vk-spacer-div-v1` сохраняет точный текст наблюдённого preview. Непроверенные
  block boundaries, скрытый BR/текст и лишние вложения блокируют отправку.
  Query `trackcode` допускается только у author href; другие ссылки сохраняют
  строгий запрет query и неподходящих схем/origin.
- Адаптер сравнивает SHA всего текста и каждого изображения в обоих reload
  с реальным frozen plan, проверяет author proof и типы receipt. Reconcile
  строит plan из sealed журнала с точными options/destination; совпадения
  верхнего snapshot hash недостаточно. Malformed stdout остаётся unknown.
- Проверки: 68 focused protocol/Playwright fixture-тестов passed; ранее полный
  модуль 116 passed до последних receipt/link/parser hardening. Полный Ruff
  `src tests scripts` и `git diff --check` прошли. Окончательный общий QA и
  обновлённый полный VK-модуль фиксируются отдельно по финальному source hash.
- Ограничения: живая доставка этим изменением не подтверждена. Контракт
  сообществ сохраняет отдельные явные recipient/author proof. Проверка
  text-only не включает `media_contract_verified`; fixture всегда unverified.

## 0.12.0 — 2026-10-31: DB snapshot и durable origin на границе VK receipt

- Reconcile VK browser теперь требует отдельный frozen DB snapshot и до
  subprocess сравнивает его с request-журналом. План строится по DB snapshot,
  что уточняет предыдущую запись о восстановлении плана только из журнала.
- Confirmed stdout связывается с перечитанным после worker sealed журналом,
  включая точные ID/URL/proof/clicks и исходный fixture marker. Marker нельзя
  повысить до live через stdout. Текущая сверка требует свежий timestamp;
  нечисловой, неограниченный, старый или будущий proof остаётся unknown.
- Проверки: 55 focused fixture/protocol тестов passed перед последним
  расширением timestamp controls; отдельные 43 DB/receipt cases passed.
  Full Ruff `src tests scripts` прошёл; окончательный QA по финальным hashes
  фиксируется отдельно. Реальные внешние отправки этой правкой не выполнялись.

## 0.12.0 — 2026-10-31: проверка targets ссылок в тексте VK

- До Send и при обоих чтениях записи каждый anchor внутри полного текста
  обязан вести на точный HTTP(S) URL из согласованного текста или frozen sources.
  Правильный видимый текст с посторонним href больше не считается exact.
  Author/permalink проверяются прежними отдельными правилами.
- Link targets входят в captured snapshot и typed receipt reloads. Неизвестный
  redirect, пустой href, javascript и посторонний адрес дают отказ до click
  либо unknown с сохранением ID после доставки; повторной отправки нет.
- Проверки: 52 focused fixture/protocol tests passed, включая zero-Send,
  допустимые source/body URL, unknown native readback и no-resend. Ruff own
  Python-файлов прошёл; полный модуль и общий QA фиксируются отдельно.
- Ограничения: VK redirect unwrap не реализован без доказанного контракта;
  эта правка не подтверждает живую доставку и не включает media flag.

## 1.3.53 — 2026-11-26: S23 native BrowserWorker binding

- Added an isolated S23 adapter for the verified 0.15.28 `browser_worker.publish`
  and `read_preclick_failure` APIs. It checks the exact title/text snapshot,
  article-illustrated-v2 image asset SHA/dimensions, stages media only under the
  runtime root, serializes writes to the browser profile, and invokes the C03/C11
  pre-click authorization immediately before the worker's native click boundary.
  Delivery evidence must be stored and pinned by S06; a non-confirmed browser
  result remains unknown unless the worker's exact pre-click proof matches.
- Updated reuse manifest with SHA-256 for the adapter and its synthetic tests.
  Checks: focused S23 module — 10 passed; full profile suite and package checks
  are pending this patch's final review. No real Send, VM113 deployment, working
  server mutation, or VM112 start occurred.

## 1.3.54 — 2026-11-26: финальная проверка S23 adapter

- Исправлен безопасный fallback при недоступности read_preclick_failure: без
  совпадающего proof результат сохраняется как unknown, без повторного вызова.
- Финальные проверки набора: весь `multifunctional-platform/profiles` — 360
  passed, 11 skipped (изолированные PostgreSQL DSN не заданы); S23 — 10 passed;
  Ruff и py_compile изменённых файлов прошли. Контрактный package check выполняется
  отдельно. Обновлён SHA модуля в reuse-manifest. Отправок/изменений серверов нет.

## 1.3.55 — 2026-11-26: контрактная проверка S23

- Подтверждён package check `recipes-v1`: 39 встроенных примеров, 4 hash-вектора,
  68 HTTP-операций, 12 native bindings, 42 роли, 16 schema-векторов, 282 схемы,
  15 типов задач и 13 проверенных route edges. Platform-v1: 8 контрактов.
  Все пять SHA в записи `max-browser-s23-contract-ingress` совпадают.
- Совокупно для блока: 360 profile tests passed, 11 DB tests skipped без тестовых
  DSN, 10 S23 focused passed, Ruff, py_compile и git diff --check прошли.
  Проверки синтетические; нативный транспорт не включён в runtime.

## 1.3.56 — 2026-11-26: фиксирование границ доказательств S23

- Дополнена техническая спецификация: точный adapter 0.15.28 и его synthetic
  проверки отделены от Docker/runtime wiring, durable S06, S22 relay и независимой
  MAX readback. Уточнено, что `published_unverified` не подтверждает доставку.
- Проверки документации: контроль структуры и ссылок остаётся в пакетном check;
  исходный профильный набор/ruff/py_compile зафиксированы в 1.3.55. Живого
  транспорта и изменений серверов не было.

## 1.3.57 — 2026-11-26: S23 receipt evidence через C05

- Реализован `C05BrowserAssets` поверх закреплённого `ReceptAssetStore`: чтение
  изображения из S06 проверяет точный asset ref, права по S06 API, размер/MIME,
  offset/EOF, SHA каждого чанка и итоговый SHA. Bounded delivery evidence
  загружается через S06 и закрепляется в scope `publishing`; signing key остаётся
  только у S06. S23 принимает bridge как единый asset dependency.
- Checks: C05/S23 synthetic tests — 13 passed; Ruff изменённых файлов прошёл.
  VM113/Docker, сетевой S06 и native browser runtime не проверялись; отправок нет.

## 1.3.58 — 2026-11-26: S23 + C05 bridge final checks

- Полный `multifunctional-platform/profiles`: 363 passed, 11 skipped (тестовые
  PostgreSQL DSN не заданы). S23/C05 adapter group: 13 passed. Ruff, py_compile,
  recipes-v1 package check (39/4/68/12/42/16/282/15/13), 7-file reuse-manifest
  SHA verification and `git diff --check` прошли.
- Проверен только synthetic transport. Runtime Docker/VM113 и независимый MAX
  readback остаются открыты; никаких внешних Send или серверных изменений.

## 1.3.59 — 2026-11-26: C03 pre-click fencing for S23

- Выпущен branch-only `recipes-v1` OpenAPI 1.3.1: S23 получил только read
  `state.inspect_binding`; S04 остаётся единственным writer/revoker. Обновлены
  contract artifacts, клиенты/сервисы S03/S06/S23 и ревизионный журнал.
- `S03PreclickGuard` перед click повторно подтверждает active binding, исходные
  поля claim/fence, consumed effect и сроки lease/permit. Любая ошибка чтения,
  смена fence, expiry/revoke или malformed proof блокирует Send. Factory точного
  0.15.28 требует S03 client и строит fail-closed guard самостоятельно.
- Checks: full profiles — 365 passed, 11 skipped без test PostgreSQL DSN;
  focused S03/S23/recept-http — 33 passed; Ruff, py_compile, contract check,
  manifest hashes и diff check пройдут после обновления итогового reuse manifest.
  Новая контрактная версия не развернута; отправок не было.
## 1.3.121 — 2026-11-28, Europe/Moscow

- E7 trend-media получил `--inspect-only` для read-only разбора границы между
  созданием нативных MAX/Telegram-вариантов и отдельными обновлениями медиа.
  Режим сверяет полный snapshot и историю ревизий, различает `unchanged`,
  `exactly_applied` и `conflict`; не создаёт файлы, не вызывает методы записи,
  не возобновляет подготовку и всегда возвращает `publishable=false` и
  `resume_authorized=false`.
- Проверки exact runtime 0.15.28: E7 focused tests — 6 passed; Ruff,
  `py_compile` и `git diff --check` прошли.
  Только локальная synthetic/code проверка; VM113 не запускалась, отправок и
  изменений рабочих серверов нет. Полная приёмка E7–E8 остаётся открытой.

## 1.3.122 — 2026-11-28, Europe/Moscow

- Усилен `--inspect-only`: открытие синтетического Hub теперь проверяет, что
  `state_dir` уже существует и не является symlink, до конструктора 0.15.28,
  который иначе мог создать каталог. При отсутствии каталога режим завершается
  до любых файловых изменений.
- Exact runtime 0.15.28: E7 focused tests — 7 passed; Ruff, `py_compile` и
  `git diff --check` прошли. Только локальная synthetic/code проверка; VM113 и
  рабочие серверы не затронуты, отправок нет.

## 1.3.123 — 2026-11-28, Europe/Moscow

- E5/S07 добавлен bounded JSON-LD parser уже полученного HTML. Он извлекает
  структурированное содержание и provenance страницы, но остаётся
  `parsed_unverified`: без сети, проверки прав, медиа-разрешений, C05 storage,
  candidate readiness и cursor commit. Schema.org Type IRI/context разрешаются
  по точному allowlist; неоднозначные и неполные рецепты закрываются ошибкой.
- Exact 0.15.28: parser tests — 15 passed; payload ingredient/step проверен
  против C02 schemas; Ruff и `py_compile` прошли. Live source, права, C05, S07
  worker и VM113 acceptance остаются открытыми; отправок нет.

## 1.3.124 — 2026-11-28, Europe/Moscow

- Добавлен pure S07 preview adapter: он переводит output parser в
  C02 `PrepCollectedCandidate`, закрепляя AssetRef SHA для исходного HTML,
  extraction JSON и terms bytes. Перед сборкой точная версия парсера повторно
  обрабатывает исходный HTML; несовпадение с extraction блокируется.
- Preview всегда помечает text rights как `unverified`; все флаги прав, C05
  receipt, media readiness, source policy и cursor остаются false. Candidate
  hash/identity детерминированы; вложенная C02 структура проверяется отдельно.
- Exact 0.15.28: combined parser/preview tests — 23 passed, оба payload
  ingredient/step и `PrepCollectedCandidate` сверены с recipes-v1.2.0 schemas;
  Ruff, `py_compile`, `git diff --check` прошли. Live S07/C05/source/VM остаются
  открытыми; отправок нет.

## 1.3.125 — 2026-11-28, Europe/Moscow

- Ужесточен pure S07 preview adapter: исходный HTML ограничен 2,000,000 байтами,
  extraction JSON и terms bytes — 8 MiB каждый до хеширования/декодирования.
  Парсер версии `recipe-jsonld-v1` повторно обрабатывает оригинал; несовпадение
  extraction или вложенных C02 полей отклоняется.
- Exact 0.15.28: combined parser/preview suite — 25 passed; C02 schemas,
  Ruff, `py_compile`, `git diff --check` passed. Live S07/C05/source rights,
  VM113 acceptance remain open; no external sends.

## 1.3.126 — 2026-11-28, Europe/Moscow

- Добавлен pure S07 batch/cursor eligibility planner: он блокирует устаревшие
  наблюдения claim/cursor/terms, partial/unprocessed items, неизвестные исходы
  и неполный набор receipt refs; dedup/skip сохраняют явный учёт.
- Exact 0.15.28: planner tests — 15 passed; Ruff, `py_compile`,
  `git diff --check` passed. Результат только `planned_not_committed`;
  аутентификация C05, права, C06 CAS, live source и VM acceptance не доказаны.

## 1.3.127 — 2026-11-28, Europe/Moscow

- Уточнён S07 planner: пропуск принимается только с явным C06 skip code и
  списком evidence refs; использованные ссылки должны быть объявлены и
  наблюдаться. Добавлены проверки несовпадающих типов claim/page status.
- Exact 0.15.28: planner tests — 17 passed; Ruff, `py_compile`,
  `git diff --check` passed. Planner только вычисляет eligibility; C05/C06
  подтверждение и VM acceptance остаются открытыми.

## 1.3.128 — 2026-11-28, Europe/Moscow

- Согласована reuse matrix с закреплённым чистым source checkout `774f58d`:
  final overrides пересчитаны по историческим component paths, новые S07
  additions вынесены в `implementation_addenda`.
- Exact 0.15.28 verifier на чистом worktree и закреплённом source bundle:
  303 source files checked, 0 mismatches (264 release checkout, 39 package
  bundle). VM и рабочие серверы не менялись; live acceptance не заявляется.

## 1.3.134 — 2026-11-28, Europe/Moscow

- NEWS worker сохраняет ограниченный `error_code` в безопасном результате,
  чтобы профильная блокировка русского режима без перевода была видна оператору.
- Проверки NEWS RU и storage governance на точном 0.15.28 — 104 passed;
  Ruff, `py_compile`, схемы, Compose config и `git diff --check` прошли.
  VM113 acceptance и live pipeline остаются открытыми.

## 1.3.135 — 2026-11-28, Europe/Moscow

- NEWS RU gate derives a per-item parser signal from the actual title/body,
  rejects non-Russian Cyrillic markers, and requires conservative Russian
  lexical evidence. Unconfirmed Cyrillic now remains a durable intake reason.
- NEWS RU and storage governance regression on exact 0.15.28: 110 passed;
  Ruff, `py_compile`, and source-matrix tests passed. Runtime/VM113 acceptance
  remains pending the active 72-hour window.

## 1.3.136 — 2026-11-28, Europe/Moscow

- Closed NEWS audit gaps: runtime/profile translation mismatch blocks before
  preparation; Russian-language gate is per-item, normalizes Unicode and
  rejects ambiguous or foreign-Cyrillic material with a recorded reason.
- Exact 0.15.28 NEWS+storage suite: 110 passed; reuse-matrix tests: 4 passed
  (114 total). Ruff, `py_compile`, and RU Compose merge passed. The language
  gate remains a conservative heuristic; VM113 acceptance is pending.

## 1.3.137 — 2026-11-28, Europe/Moscow

- Legacy NEWS observations that fail the current RU preview gate now receive a
  terminal review-required claim bound to observation ID, profile revision and
  reason; the worker reads existing claims before preview and will not repeat it.
  Configuration mismatch stops the worker and makes readiness fail.
- Exact 0.15.28 NEWS tests: 94 passed; storage governance: 23 passed; reuse
  matrix: 4 passed (121 total). Ruff, `py_compile` and RU Compose merge passed.
  VM113 runtime acceptance is still pending.

## 1.3.138 — 2026-11-28, Europe/Moscow

- Tightened Russian lexical gating to require signals in both title and body,
  including a bounded signal density; Bulgarian text with inserted Russian words
  remains rejected. Added a terminal claim for prior observations rejected at
  preview so subsequent cycles skip the exact observation.
- Exact 0.15.28 NEWS tests: 95 passed; storage governance: 23; reuse matrix: 4
  (122 total). Ruff, `py_compile` and RU Compose merge passed; merged worker
  config has translation=none, no MADLAD network and no published ports. Language
  gate is heuristic; VM113 acceptance remains pending.

## 1.3.129 — 2026-11-28, Europe/Moscow

- Расширен E8 RSS fixture явным русскоязычным NEWS сценарием и отказами для
  неподдерживаемого языка/чужого профиля. Документация уточняет, что это только
  синтетический feed, а не приемка language gate или публикационного маршрута.
- Exact 0.15.28 tests: 7 passed, 1 PostgreSQL skipped; Ruff и diff check прошли.
  D12 72-часовое окно продолжено без изменений; VM113 acceptance отложен до конца.

## 1.3.130 — 2026-11-28, Europe/Moscow

- E8 NEWS collector rehearsal now has an explicit `--news-russian` synthetic mode:
  it provisions only NEWS with `topics.languages=["ru"]`,
  `pipeline.translation="none"`, Russian feed hints and actual Russian fixture text.
  Other profiles and the existing English default remain unchanged.
- Exact 0.15.28 E8 fixture tests, Ruff and diff check are recorded in the platform
  changelog. Database-backed collection and VM113 acceptance still require the
  post-soak window; no publication or production service was touched.

## 1.3.131 — 2026-11-28, Europe/Moscow

- Уточнён regression static-language-hint: проверка теперь использует английский
  фактический текст с `language_hint=ru` и требует отказ до подготовки. Короткий
  болгарский Cyrillic fixture проверял лишь предварительный script gate, который по
  контракту не заменяет независимые языковые модели; в reuse manifest обновлён его
  точный override hash.
- Combined exact 0.15.28 tests: 52 passed, 1 PostgreSQL skipped; Ruff и diff check
  прошли. DB-backed collection/live model/Compose acceptance не подтверждены.

## 1.3.149 — 2026-11-28, Europe/Moscow

- E3 browser harness now exercises Postiz's native `/auth/login` UI. Its request
  guard accepts one exact synthetic `.invalid` local-login payload and rejects any
  extra auth/profile mutation; login and profile-write URLs reject query strings and
  fragments. Credentials/cookies are not emitted or logged.
- Exact venv 0.15.28 E3 tests: **45 passed**; Ruff, compile and diff-check passed.
  No Playwright runtime, Docker, VM113, or real send was run; D12 remains active and
  the prior timeout cause/runtime acceptance remain unresolved.

## 1.3.148 — 2026-11-28, Europe/Moscow

- Уточнил docstring gateway probe и имя регрессионного теста: probe проверяет HTTP
  auth/alias responses и не заявляет прямое измерение model/backend calls.
- Exact 0.15.28: gateway probe + service unit suite — **5 passed**; Ruff и diff-check
  прошли. Runtime gateway не запускался.

## 1.3.147 — 2026-11-28, Europe/Moscow

- Убрал `model_calls: 0` из runtime probe: HTTP 422 сам по себе не доказывает,
  что конкретный gateway не обращался к backend. Квитанция содержит только ответы
  HTTP; отсутствие upstream вызова подтверждает отдельный gateway unit test с пустым
  mock-счётчиком. Runtime acceptance это различие сохраняет.
- Повторный exact 0.15.28 `profiles + E8`: **961 passed, 28 skipped**; Ruff,
  `py_compile`, `git diff --check` прошли. Контейнер и VM113 не запускались.

## 1.3.146 — 2026-11-28, Europe/Moscow

- Усилил NEWS RU gateway probe: вместо фиксированного нулевого значения он получает
  отдельный случайный synthetic neighbor-profile token и требует HTTP 401; секреты
  не попадают в квитанцию. Неизвестный alias проверяется через gateway без inference.
- После fail-closed правки валидатора профилей и fixture gateway probe точный набор
  0.15.28 `profiles + E8`: **961 passed, 28 skipped**. Локальные E2/E3/E5 tests с
  утверждённым source snapshot: **114 passed, 3 skipped**. Docker и VM113 runtime
  недоступны для этого прогона; D12 продолжается, отправок нет.

## 1.3.145 — 2026-11-28, Europe/Moscow

- Full exact 0.15.28 profile/E8 regression found that `validate_directory` treated
  the synthetic storage-policy example as a profile and ignored the new RU-only
  NEWS template in stale fixed counts. The profile scan now distinguishes
  versioned policy documents; template/Compose assertions and reuse hashes are
  synchronized.
- Final local profile + E8 suite: **959 passed, 28 skipped**, one Starlette
  deprecation warning. Skips require dedicated PostgreSQL/fixture environments.
  No VM113 runtime, model inference or external sends were run; D12 continues.
## 1.3.167 — 2026-11-28, Europe/Moscow

- D11 local NEWS admission validation: compatibility fix for disabled non-Compose
  harnesses and updated current-source reuse hashes. On the pinned 0.15.28 venv,
  complete profiles + E8 regression passed: **1049 passed, 33 skipped, 1 warning**;
  focused admission tests passed: **57 passed, 2 skipped**. `git diff --check` passed.
- PostgreSQL/service-fixture and Windows symlink cases remain skipped. Docker/Compose
  runtime, VM113 and active D12 soak were not run or changed; no external sends.
## 1.3.168 — 2026-11-28, Europe/Moscow

- D11 review fix: exact policy/snapshot byte hashes are now attached to allowed
  admission receipts and durably recorded in immutable poll outcome/prepare claim
  evidence. Added receipt scope/state validation and a regression for legacy unset
  mode; focused set: **80 passed, 8 skipped**. Full suite pending.
- Docker, VM113, active D12 soak and external sends were not changed.
## 1.3.169 — 2026-11-28, Europe/Moscow

- Full local profiles + E8 regression after D11 admission receipt hardening passed
  **1052 tests, 33 skipped, 1 warning** on pinned 0.15.28. Ruff, Python compile,
  NEWS Compose YAML, reuse-manifest JSON, 16 pinned source/addendum hashes and
  `git diff --check` passed.
- Docker daemon unavailable; VM113 and active D12 soak untouched; no external sends.

## 1.3.256 — 2026-11-29, Europe/Moscow

- Refreshed the E8 current-source pin to clean commit `65438c22b6aa2550ab957fd3cf0fa90ff142539e` for the NEWS metrics acceptance test. Independent matrix verification matched 264 release-checkout files, 39 exact 0.15.28 package-bundle files and 169 overrides. `python scripts/check.py` passed: 8,327 passed, 145 skipped, 0 failed/errors; skips include Linux-only tests, unavailable Windows symlink privileges, and unconfigured PostgreSQL test URLs. No PostgreSQL, Docker, VM113 or external integration was run for this repin.
## 1.3.257 — 2026-11-29, Europe/Moscow

- Fixed NEWS metrics disposable-PostgreSQL role cleanup: pre-existing fixed roles are rejected without mutation, and teardown is limited to roles created successfully by the current test. Focused exact 0.15.28 tests: 17 passed, 2 skipped for Windows symlink capability and missing explicit PostgreSQL fixture marker. Ruff and py_compile passed; full canonical check is pending. No PostgreSQL, Docker, VM113 or external effect was run.

## 1.3.258 — 2026-11-29, Europe/Moscow

- Corrected verification scope: the earlier root `python scripts/check.py` result used package 0.15.18 and is not evidence for the required 0.15.28 platform. The exact 0.15.28 `profiles + deployment/e8` suite completed with 1,295 passed, 37 skipped, 1 warning; focused NEWS metrics provisioning tests completed with 21 passed and 2 skipped. Ruff, py_compile and `git diff --check` passed. The gated native PostgreSQL case skipped because no explicit disposable DB was configured; Docker/VM113 and production acceptance remain outstanding.

## 1.3.259 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 current-source matrix to `7b3f0cda811331d0ea1bfb2e60b7eecbae3116f9`, preserving historical component hashes and the exact 0.15.28 bundle. The independent verifier matched 264 release-checkout files, 39 package-bundle files and 169 overrides; its regression suite passed 4 tests. Source correspondence only; PostgreSQL, Docker, VM113 and production acceptance remain outstanding.

## 1.3.260 — 2026-11-29, Europe/Moscow

- Added a gated native PostgreSQL replay case for the NEWS metrics role initializer: a second run after an ambiguous caller outcome must converge to the same role OID, no-membership/read-only attributes and explicit CONNECT grant. This proves convergence on replay, not injected loss of a COMMIT acknowledgement. Exact 0.15.28 `profiles + deployment/e8`: 1,295 passed, 37 skipped, 1 warning; targeted role tests 21 passed, 2 skipped; Ruff, py_compile and diff check passed. Native PostgreSQL is unavailable locally; no Docker or VM runtime was exercised.

## 1.3.261 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to `06a3e69e5e48a7034b4675acd9126830647c32ab` after adding the NEWS metrics provisioning replay regression. The verifier matched 264 release files, 39 exact 0.15.28 package-bundle files, and 169 overrides; matrix tests passed 4. Native PostgreSQL, Docker, VM113 and production acceptance remain outstanding.

## 1.3.262 — 2026-11-29, Europe/Moscow

- Hardened control-plane metrics-role provisioning with a test-only `require_new` guard and random role marker. Added disposable PostgreSQL scenarios for refusing an existing role without changing its password verifier, attributes, comment or CONNECT ACL; conflicting cross-instance role mappings now prove fail-closed RLS/provisioning behavior. Cleanup deletes mappings and roles only after marker/OID identity checks in one transaction. Exact 0.15.28 `profiles + deployment/e8`: 1,295 passed, 38 skipped, 1 warning; registry tests 12 passed, 10 skipped; Ruff, py_compile and diff check passed. PostgreSQL cases skipped without the explicit disposable superuser DSN; Docker/VM113 runtime acceptance remains outstanding.

## 1.3.263 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to `0e6a3ac04dc7d9e68b9d7dc35df56f990e4009d6`. The verifier matched 264 release files, 39 exact 0.15.28 package-bundle files and 169 overrides; matrix regression tests passed 4. PostgreSQL, Docker, VM113 and production acceptance remain outstanding.
## 1.3.437 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлен валидированный сбор PSI в отдельный A22 observer path и
  `--require-psi` в capacity summary; старые D12 журналы остаются совместимыми.
  Целевые проверки перечислены в записи multifunctional-platform CHANGELOG.
  VM/runtime/OMV не запускались.
## 1.3.470 — 2026-12-02, Europe/Moscow

- E1 adds a separate offline runtime Compose candidate with an isolated
  per-instance editorial PostgreSQL service, and verifies the prepare launcher
  calls the real `ReserveServerCycle.prepare_once()` only. The regression traps
  `run_once()`, `_schedule()` and `HourlyArticleCycle.publish()`; offline E1
  checks: 3 passed, Ruff, py_compile, JSON/YAML parse, and diff check passed.
  No containers/runtime were started. Candidate remains non-production: model
  gateway, `profile-api`, image/launcher receipts, secret-file support and
  schema migration/restore are still missing.

## 1.3.468 — 2026-12-02, Europe/Moscow

- E8 A22 canonical bind and secret verification now traverses every source path
  through POSIX directory descriptors with `O_NOFOLLOW`, hashes opened file and
  directory descriptors, and fails closed when safe primitives are unavailable.
  The path-based seam is explicit and synthetic-test-only. Instance IDs now
  forbid underscores to make exact volume names unambiguous. Targeted tests:
  40 passed, 6 skips (Windows symlink/mode support and non-POSIX path-swap case);
  Ruff, py_compile, schema validation and `git diff --check` passed. Docker/VM/runtime
  were not used; create-only source revalidation remains mandatory.

## 1.3.469 — 2026-12-02, Europe/Moscow

- E8 A22 hardening independently reviewed: no remaining code findings. Final
  focused canonical suite is 40 passed / 6 platform skips. The production
  Compose order remains unestablished: offline rendering accepts only the
  six-service model fixture; the E1 full-stack candidate fails its `extends`
  reference, and the integration fixture is not a production substitute.
  Candidate stays non-executable; no Docker, VM or runtime was used.

## 1.3.471 — 2026-12-02, Europe/Moscow

- E1 worker regression now enters the active preparation path on the real
  `ReserveServerCycle`, creates and finishes a synthetic quality-ready claim,
  and proves one `prepare_once()` with zero `run_once()`, `_schedule()` or
  publish calls. Compose CLI environment is allowlisted to Docker discovery
  variables, excluding ambient E1/EDITORIAL/COMPOSE overrides. Unpinned image
  inputs are explicitly candidate placeholders; digest/approved-receipt
  preflight is required but not implemented. Target E1 tests: 5 passed; Ruff,
  py_compile, JSON/YAML parse, and diff check passed. No runtime/VM.

## 1.3.472 — 2026-12-02, Europe/Moscow

- E8 security hardening: the legacy soak-controller path now rejects any NEWS
  profile unless the explicit `--news-russian` RU execution gate is selected,
  before journal/Docker operations. Canonical prestart accepts only default or
  explicit bridge networks; plugin drivers are rejected by builder and lock
  schema. Targeted soak-controller + canonical-prestart tests: 37 passed, 6
  Windows/POSIX-capability skips; Ruff, py_compile, schema JSON parse, and diff
  check passed. No D12, VM or runtime was changed.

## 1.3.473 — 2026-12-02, Europe/Moscow

- E1/E8 NEWS RU full-source offline merge audit now uses the real Postiz,
  generated profile/control/role, poll-worker, NEWS RU and E2/E8 model Compose
  inputs; it excludes the integration fixture. `docker compose config` rendered
  21 default services, zero published ports and six external networks. The
  regression and manifest record the duplicate editorial DBs/preparation roles,
  gateway/router network mismatch, generated `create_host_path=true` mounts,
  secret exposure and placeholder image evidence. Canonical manifest stays
  incomplete; targeted test passed (1), Ruff, py_compile, manifest JSON parse
  and diff check passed. No runtime/VM.

## 1.3.474 — 2026-12-02, Europe/Moscow

- Добавлен отдельный candidate-only Compose overlay для NEWS RU: `model-gateway`
  подключён только к `profile_model` и E2 `ai_internal`, зависит от healthy
  `llama-router`; `model_backend` удалён из итогового render. Router и gateway
  — единственные участники `ai_internal`; worker и его sidecar остаются в
  `profile_model`/общем worker namespace. Manifest, offline probe, README и
  TECHNICAL_SPEC синхронизированы; production manifest остаётся incomplete.
  Offline `docker compose config` regression: 1 passed; Ruff, py_compile,
  manifest JSON parse и `git diff --check` прошли. Проверялись только synthetic
  variables. Секреты/DB маршруты, gateway policy/model authorization, UI/API,
  pins и runtime evidence остаются блокерами; runner не менялся, runtime/VM
  не запускались.

## 1.3.475 — 2026-12-02, Europe/Moscow

- Уточнён candidate-only NEWS RU merge по контракту Postiz BFF: исключены E1
  `editorial-api`, `editorial-db`, `editorial-integration` и их неиспользуемые
  `editorial-state`/`editorial-db-data` volumes; используются E3
  `postgres`/`editorial-db-init` и `profile-api`, отдельный `postiz-db` сохранён.
  Postiz направлен на исходно проверенный BFF endpoint и подключён к точной
  per-instance external `bff` сети вместе с собственной infra-сетью, без E3
  private DB attachment. DSN/key для E3 API и BFF заданы штатными secret files.
  Offline inventory теперь 18 services и 6 external networks; manifest остаётся
  incomplete. Targeted Compose/E1 compatibility tests: 6 passed; Ruff,
  py_compile, manifest JSON parse и `git diff --check` прошли. Старые E1
  Compose/fixtures не менялись. Только synthetic `docker compose config`, без
  контейнеров, build, VM или runtime. BFF browser read-back, secrets, внешний
  DB/control/NEWS routes и production image receipts остаются непроверенными.

## 1.3.476 — 2026-12-02, Europe/Moscow

- Разведены области E1 и E8 в документации: E1 — отдельный восьмисервисный
  offline candidate; выбранный E8 render — 18 default services. Исторические
  E1 runtime-команды помечены как runbook без текущего разрешения. Manifest
  фиксирует точный список E1 services, actual Compose source order (включая
  generated control/instance/role files) и ограничение: digest относится только
  к Postiz image. Добавлены consistency assertions. Проверки: E8 full-merge и E1
  Compose tests — 6 passed; Ruff, py_compile, manifest JSON parse и diff-check
  прошли. Candidate остаётся incomplete; проверялся только synthetic offline
  Compose config, без runtime/VM/реальных отправок.
## 1.3.477 — 2026-12-02, Europe/Moscow

- E8 offline NEWS RU provenance now covers ordered hashes for 9 Compose sources,
  3 generated Compose artifacts, generator and recipe-validation closure, all
  five profile examples, launcher/BFF inputs, and Python lock files. Rendering
  uses a stable captured-byte snapshot; generator imports are confined to it.
  Docker Compose 5.5.1 executable SHA and CPython 3.12.0 Windows AMD64/dependency
  pins are checked. Ambient Docker/context/Compose variables are scrubbed; remote
  include/extends are rejected. Canonical effective-config SHA normalizes only the
  exact temp root. Target E8/E1 tests: 8 passed; Ruff, py_compile, manifest hash
  consistency/JSON parse, and diff-check passed. Hashes are provenance, not
  signatures or approval; manifest remains incomplete. No runtime/VM.
## 1.3.478 — 2026-12-02, Europe/Moscow

- Full offline NEWS RU provenance probe now skips before snapshot creation unless
  running on the receipted CPython 3.12.0 Windows AMD64 host; the skip explicitly
  does not accept Linux/macOS. On the supported host, absent Compose or mismatched
  version/SHA remains a failure. Added regressions for early unsupported-host skip
  and supported-toolchain drift. Target E8/E1 tests: 11 passed; Ruff, py_compile,
  manifest JSON/hash consistency, and diff-check passed. Manifest remains
  incomplete; no runtime/VM.
## 1.3.507 — 2026-12-03, Europe/Moscow

- E8 platform regressions passed on the updated local tree: 691 passed, 28
  skipped, one Starlette/httpx deprecation warning. The Windows receipt reader,
  canonical prestart image/security pins, and NEWS RPC build-path checks passed.
  Skips require PostgreSQL DSNs, Linux/POSIX semantics, root-owned fixtures, or
  Windows symlink permission. No Docker build, VM, runtime, or delivery was
  performed; package remains 0.15.28.

## 1.3.510 — 2026-12-03, Europe/Moscow

- Formatted the external pytest-basetemp option in `scripts/check.py` and its
  tests. The prior full check `20261202T231719Z-f58c8961` completed 8,470 passed,
  0 failed, 216 skipped; formatter and `git diff --check` failed. After formatting,
  `tests/test_check.py` passed 102 tests with one existing Starlette/httpx warning.
  A new full check is pending. No package version or runtime changed; package
  remains 0.15.28.

\n
## 1.3.510 — 2026-12-03, Europe/Moscow

- Formatted the external pytest-basetemp option in `scripts/check.py` and its
  tests. The prior full check `20261202T231719Z-f58c8961` completed 8,470 passed,
  0 failed, 216 skipped; formatter and `git diff --check` failed. After formatting,
  `tests/test_check.py` passed 102 tests with one existing Starlette/httpx warning.
  A new full check is pending. No package version or runtime changed; package
  remains 0.15.28.
## 1.3.556 — 2026-12-04, Europe/Moscow

- Устранена P2 pathname race в одноразовом marker create-only executor:
  POSIX удерживает descriptor родительского каталога, открывает marker
  относительно него без symlink-following и проверяет pathname после `fsync`;
  подмена poison-ится и закрывается кодом `A22N_EXECUTOR_MARKER_PATH_CHANGED`.
  Добавлены regression и документация. Executor/authorization: 70 passed;
  локальный стенд и VM не запускались, gate Compose/socket binding остаётся закрыт.
- В промпте и ТЗ помечены исторические результаты 2 декабря и уточнён read-back
  `docker compose create`: все точные контейнеры должны быть `created`, ни один
  не запущен. Обновлены README/agent guide; `git diff --check` выполнен.
## 1.3.557 — 2026-12-04, Europe/Moscow

- Снята read-only байтовая/inode-инвентаризация VM102: root containerd
  15,751,098,368 B, Docker root 71,315,456 B; dedicated volume: 38,554,636,288 B
  free с Qwen/Ministral и image archive уже на нём. После переноса measured root
  trees расчётный запас сверх 25% — 9,601,830,912 B (8.94 GiB), до учёта pinned
  images/rebuild peaks/DB/WAL/backup. Inode не ограничивают. Budget/migration
  остаются unapproved; VM/Docker не менялись.
- После marker-path regression полный E8: 805 passed, 33 skipped, 1 existing
  warning; JUnit в ignored `data/check-runs/a22n-e8-20261204-postmarker/`.
  Пропуски — Windows Linux/POSIX capabilities и отсутствующие PostgreSQL/service
  fixtures; VM runtime acceptance не заявлена.

## 1.3.558 — 2026-12-04, Europe/Moscow

- Через read-only QGA внутри VM102 пересчитаны SHA-256 обеих staged моделей:
  Qwen 5,627,045,216 B / `19fadda28b2f4bd939fb4590db978acf8f0d6da274ac7ea8f7f2cdc92f1470a4`
  и Ministral 5,198,387,680 B / `be5068ea6a5f25a1ec62020d24eafff994b9e75cf893406c375dd1f151a49c3e`;
  размеры и хеши совпали с `deployment/e2/models.lock.json`. Hy-MT не staged.
  Модели не запускались; гостевая среда не менялась.
## 1.3.559 — 2026-12-04, Europe/Moscow

- Добавлен offline artifact-only A22-N create/read-back comparator: сверяет полный
  normalized `effective_config`, image IDs, exact labels, networks, mounts,
  volume identities и исходные pins; mismatch, неполное наблюдение и невалидные
  типы fail closed. Добавлены regressions для altered security/ports/env/command/
  resources, duplicate compose inputs и alias spoof. Output — candidate-only,
  `authorization=false`; Docker/VM не вызываются.
- Независимый security review подтвердил исправление перечисленных comparator
  дефектов. Новый набор: 41 passed; полный E8 на актуальном snapshot: 846 passed,
  33 skipped, 0 failed/errors, 1 existing warning. JUnit в ignored
  `data/check-runs/a22n-e8-20261204-postreconciliation/`. Исполнительный gate
  остаётся пустым; create/read-back/rehearsal/72h не запускались.

## 1.3.561 — 2026-12-04, Europe/Moscow

- E8: повторно проверен staged archive VM102 по точному SHA и структуре
  `manifest.json`. Значения image lock — OCI/Docker manifest/index digests, но
  runner сравнивает их как Docker config image IDs (`.Id`). Зафиксированы
  read-only mappings всех пяти image refs к config digest, включая linux/amd64
  выбор для двух OCI index. Архив нельзя использовать до исправления pin
  semantics и полной проверки service mapping. Только
  read-only диагностика; VM/Docker не
  менялись. Root `scripts/check.py` продолжает текущий pytest (67%); отдельные
  тесты и перезапуск не выполнялись.

## 1.3.560 — 2026-12-04, Europe/Moscow

- Удалена устаревшая фраза о незавершённом marker pathname hardening в E8 README;
  теперь статус согласован с реализованным dir-fd/openat, post-fsync check и
  regression. Рабочий код, VM и Docker не менялись.
## 1.3.563 — 2026-12-04, Europe/Moscow

- Синхронизированы промпт, `agent.md` и §10.1 ТЗ с фактическим E8 suite
  856 passed / 33 skipped и read-only подтверждением целостности A22-N image
  archive на VM102. Provenance, Docker load, runtime launch и A22-N не
  подтверждены; Docker/VM не менялись. Код пакета 0.15.28.

- Зафиксирован новый read-only SSH/QGA замер Inspur/VM102: 16 vCPU, 32 GiB,
  свободная память, OOM/PSI, пустой Docker и измеренные root/data тома. Запуск,
  изменение хранилища и VM не выполнялись; выявлено расхождение версии PVE.

- `python scripts/check.py` на обновлённом дереве завершился успешно: 8,470
  passed / 216 skipped / 0 failed/errors; все стадии прошли. Report:
  `data/check-runs/20261204T024123Z-95936647/report.json`. Skips включают
  Linux/POSIX и отсутствие `TEST_DATABASE_URL`; это не VM/PG acceptance.

\r\n
## 1.0.1018 — 2026-12-04, Europe/Moscow

- Для E8 candidate renderer проведён actual local standalone Compose replay на двух временных synthetic owner/NEWS проектах. Pinned executable SHA/version: `3164a73bb589bbd40b4b905338c2381429e0a96cc056e6c99c985d59ff235695` / 5.5.1; direct `config` и replay render SHA совпали для обоих проектов, shared network policy также совпала. Зафиксировано в E8 README/TECH_SPEC и agent.md.
- Проверка: renderer + control-network binding — 51 passed; actual CLI запускал только `version` и `config --format json`; receipt `daemon_contacted=false`, `executable=false`; временные файлы удалены. Полный `scripts/check.py` для нового набора ещё предстоит. Это synthetic CLI proof, не production snapshot/runtime acceptance.

## 1.0.1038 — 2026-12-05, Europe/Moscow

- Исправлен устаревший SHA-256 Compose fixture в A22-N canonical input manifest; добавлена проверка, что ordered fixture Compose hashes соответствуют исходникам. Зафиксировано, что три generated snapshot hash относятся к отсутствующим в checkout историческим артефактам.
- Проверки: целевой файл `test_news_full_merge_inventory.py` — 9 passed. Полный прогон: 8,470 passed / 216 skipped / 0 failed; все этапы, кроме финального diff gate, прошли. Тот gate обнаружил лишнюю пустую строку EOF в этих двух CHANGELOG; исправлена, `git diff --check` после исправления проходит. Отчёт `data/check-runs/20261204T211541Z-c6ebfc8c/report.json`; PostgreSQL не запускался. A22-N incomplete; Docker/VM/отправки не запускались.

## 1.0.1326 — 2026-12-06, Europe/Moscow

- На VM113 штатные D11 collectors измерили место и inode трёх ext4-томов, WAL NEWS, uploads Postiz и Elasticsearch. Старые device IDs были отклонены после перезагрузки; обновлённая схема проверяет те же UUID, точки и корни монтирования. Документация дополнена. Квитанция в data/check-runs/news-ru-vm113-a22n-storage-measurement-fragments.json. Целевой Redis-том пока не создан, полный бюджет и подписанный снимок A22-N не сформированы.

## 1.0.1327 — 2026-12-06, Europe/Moscow

- Добавлено получение актуальных device ID для штатного D11 layout по заранее закреплённым ext4 UUID, путям и корням монтирования. Штатная проверка устройства сохранена. На VM113 новый режим измерил три тома и отклонил подменённый UUID. Проверки: 14 целевых pytest, Ruff и git diff --check. Утверждённая конфигурация сборщика и подписанный снимок A22-N ещё не выпущены.

## 1.0.1328 — 2026-12-06, Europe/Moscow

- Исправлена проверка PostgreSQL реестра, которая ожидала версию 3 при штатной схеме 5; теперь она сверяет версию модуля реестра. На VM113 заново прошли штатные PostgreSQL-проверки реестра и API профилей на одноразовой БД без внешней сети, включая CAS, идемпотентность, историю, уникальность привязки и резерв рецептов. Тестовая БД удалена. Квитанция в data/check-runs/news-ru-vm113-registry-profile-api-current.json. Полный PostgreSQL gate и A22-N не завершены.

## 1.0.1313 — 2026-12-06, Europe/Moscow

- В Compose Postiz закреплён отдельный Redis-том /data на экземпляр. Для действующего экземпляра перед пересозданием требуется штатная копия RDB и проверка восстановления, поскольку данные прежнего анонимного тома сами не переносятся. Обновлены отпечатки диагностического Compose NEWS RU. Проверка: 15 целевых тестов, включая воспроизводимый рендер полного синтетического кандидата. Развёрнутый стек VM113 не менялся, новый runtime pin и полный A22-N ещё не приняты.

## 1.0.1315 — 2026-12-06, Europe/Moscow

- На VM113 обновлённый Compose запустил закреплённый Redis в отдельном тестовом проекте. Docker inspect подтвердил именованный том /data с метками проекта на устройстве 8:0, закрытую сеть и отсутствие опубликованных портов. После принудительного пересоздания контейнера запись прочитана из того же тома. Автоматический пул Docker исчерпан; тест прошёл на проверенной свободной внутренней подсети, конфигурация Docker не менялась. Временный проект удалён. Полный NEWS RU и A22-N не запускались.

## 1.0.1314 — 2026-12-06, Europe/Moscow

- Реестр хранения обновлён до ревизии 9. В нём закреплены четыре объявления актуального E1 Compose Postiz: PostgreSQL, Redis, Elasticsearch и uploads. Привязка фактических томов остаётся отдельной проверкой A22-N, автоматическая очистка по реестру не разрешена. Проверка: 86 целевых тестов реестра и сверки Docker, Ruff и git diff --check. На VM113 изменений не было.

## 1.0.1346 — 2026-12-06, Europe/Moscow

- Для агента 0.15.28 зафиксирована проверка Linux `memfd` на VM113. После замены исходного файла защищённая копия выполнилась, запись в дескриптор была отклонена, повторное открытие изменённого файла не прошло проверку SHA-256.
- Windows: 37 целевых тестов прошли, один Linux-only тест пропущен. На VM113 проверка выполнена отдельно со штатным помощником и локальными `true`/`false`. Compose не запускался, окно A22-N не началось.

## 1.0.1347 — 2026-12-06, Europe/Moscow

- В предпусковой проверке A22-N для 0.15.28 исправлено сравнение метаданных открытого каталога секретов. Сравнение использует результат fstat перед сохранением пары с путём.
- До правки на VM113 23 теста завершились ошибкой и 15 прошли. После правки на Windows 32 прошли, шесть POSIX-проверок пропущены. Повтор на VM113 и обязательные регрессии исправленного снимка ещё не подтверждены.

## 1.0.1348 — 2026-12-06, Europe/Moscow

- В Linux-фикстуре предпусковой проверки A22-N (агент 0.15.28) устранена рекурсия mock при чтении POSIX-метаданных. Найдена повторным прогоном на VM113 после исправления доступа к fstat. Windows-проверка и diff-check выполнены. Подтверждение исправленной фикстуры на VM113 ожидается.

## 1.0.1349 — 2026-12-06, Europe/Moscow

- Исправлены три POSIX-фикстуры предпуска A22-N (агент 0.15.28): учёт подменённого open в проверке dir_fd, изолированная проверка предка bind-пути и допустимый режим файла-цели ссылки. Проверки валидатора сохранены.
- До исправления фикстур на VM113 прошли 35 тестов из 38. После правки на Windows 32 прошли, шесть пропущены. Повторный Linux-прогон ещё нужен.

## 1.0.1350 — 2026-12-06, Europe/Moscow

- На VM113 для предпуска A22-N (агент 0.15.28) повторно запущен полный модуль test_a22n_canonical_prestart.py с исправлениями fstat и POSIX-фикстур. Прошли все 38 тестов без пропусков.
- Журнал: `data/check-runs/news-ru-vm113-a22n-canonical-prestart-final.log`. Временный каталог удалён. Контейнеры не запускались, текущие полные регрессии начаты до этих исправлений, окно A22-N не началось.

## 1.0.1351 — 2026-12-06, Europe/Moscow

- В ТЗ агента 0.15.28 уточнена целевая VM113 и имя изолированного проекта A22-N в последовательности допуска и матрице приёмки. Исторический контракт VM102 сохранён. Сверено с исполнителем VM113, окно не началось.

## 1.0.1352 — 2026-12-06, Europe/Moscow

- Промпт реализации для агента 0.15.28 синхронизирован с ТЗ по целевой VM113, проекту A22-N и сохранению паузы боевого NEWS RU. Проверены идентификаторы проекта и ограничения отправки, diff-check прошёл. Изменение документационное, A22-N ещё не запущен.

## 1.0.1353 — 2026-12-06, Europe/Moscow

- В синтетической финансовой фикстуре 0.15.28 добавлено разрешение читать собственный исходный C05 asset для обязательной сверки после записи. Реальные полномочия не менялись. Воспроизведено на локальном PostgreSQL 16.15. Второй сценарий требует собственной БД фактов. Повторный прогон ожидается.

## 1.0.1354 — 2026-12-06, Europe/Moscow

- Подтверждена финансовая фикстура 0.15.28 на PostgreSQL 16.15. Архивный сценарий с C05 прошёл в прогоне с пятью успешными тестами. Сценарий точной синтетической котировки прошёл в отдельном экземпляре PostgreSQL после отказа проверки ACL при совместном размещении. Оба тестовых экземпляра остановлены. Живых отправок и развёртывания Finance на VM113 не было.

## 1.0.1355 — 2026-12-06, Europe/Moscow

- В E8 README добавлена сводка проверок 0.15.28 на VM113 по образам, сети, Compose, моделям и часам. Сверена с локальными квитанциями и 38 Linux-тестами. Допуск, хранилище и доступ OMV ещё открыты. Окно A22-N не началось.

## 1.0.1356 — 2026-12-06, Europe/Moscow

- Документирован синтетический OpenCode RPC-тест агента 0.15.28 на VM113 с точными образами A22-N. Оба этапа подтвердили русский язык после выравнивания путей сессии тестового клиента и сервера. Очистка проверена. Полный цикл, 72-часовое окно и доставка не запускались.

## 1.0.1357 — 2026-12-06, Europe/Moscow

- В E8 README зафиксирован отказ итоговой проверки синтетического черновика 0.15.28 после положительного независимого ревью: MISSING_SOURCE_LINK и CLAIM_NOT_IN_BODY. Исходная квитанция сохранена. Доставка и окно A22-N не запускались.

## 1.0.1358 — 2026-12-06, Europe/Moscow

- В E8 README зафиксирован успешный новый синтетический черновик NEWS RU на точных образах 0.15.28 в VM113. Проверены независимое ревью того же хеша и отсутствие причин отказа validate_draft. Ревизия Hub не создавалась, отправок и старта A22-N не было.

## 1.0.1359 — 2026-12-06, Europe/Moscow

- В E8 README добавлена проверка исходного журнала D12 VM113 для платформы 0.15.28. С OMV напрямую прочитаны 2161 запись, 2160 непрерывных интервалов и нулевой OOM. Журнал и решение владельца сохранены. Отдельная приёмка A22-N не началась.
