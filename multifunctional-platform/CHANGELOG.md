# История подпроекта

## 1.0.271 — 2026-11-27, Europe/Moscow

- E2, агент 0.15.28. Добавлен последовательный прогон CPU b12649 через штатный entrypoint и HTTP chat completion с конкретным alias. Проверяются полный хеш GGUF, бюджет памяти, положительные счётчики токенов и непустой текст. Для синтетического перевода Hy-MT требуется ответ на кириллице. До POST фиксируется намерение, в закрытом каталоге гостя сохраняются результат и диагностика.
- 33 адресных теста прогонов и сетевых адаптеров прошли локально. Сценарий доставлен на VM113, bash -n прошёл; запуск при отсутствии полного GGUF завершился отказом до старта контейнера. Полные ответы моделей учитываются отдельными измерениями по завершении переноса.

## 1.0.270 — 2026-11-27, Europe/Moscow

- E5, агент 0.15.28. Обычная сборка профильного API из корня репозитория включает проверку рецептурных настроек и закреплённую JSON-схему Recept; добавлен фильтр файлов Docker-контекста.
- VM113. Из базы `72abd750…` по штатному Dockerfile в режиме `--network none` собран `sha256:db33f6068969f13e4863f79631220b094d386511e3c1210b880b9520a10e1098`. В собранном образе и отдельной PostgreSQL 16 прошли API-проверки сохранения, чтения, CAS, ошибочной редакции рецептурного плана и сохранения старой ревизии. Были смонтированы только сценарий проверки и примеры. Четыре E3 экземпляра продолжают использовать принятый ранее образ.

## 1.0.269 — 2026-11-27, Europe/Moscow

- E5, агент 0.15.28. Рецептурный профиль поддерживает индивидуальные настройки суточного плана, резерва, праздничного календаря и заказов. Проверка использует закреплённые схемы Recept 1.3.1. Просмотр ёмкости учитывает готовые, назначенные, готовящиеся и неизвестные записи.
- Добавлена проверка прав перевода текста и использования каждого исходного фото/видео. Она сопоставляет одобренное профилем поэлементное доказательство и текущий SHA условий с байтами из S06. Выход предназначен для подготовки материала.
- VM113. Профильный ASGI API и отдельный PostgreSQL 16 проверили сохранение старого профиля и нового плана 12/8/4/10, квоту 1, занятый unknown и ответ 422 без смены ревизии. Второй контейнер без внешней сети проверил S19 → HTTP S06 на loopback и том с байтами. Отдельные решения для текста, фото и видео прошли, изменение условий, перенос доказательства между элементами, отсутствие исходного видео и права перевода получили блокировку.
- Получение текущих условий сборщиком, коммерческие права, приёмка иллюстраций, фактическое назначение слотов и обработка заказов требуют отдельной интеграции. Проверки выполнены на синтетических данных.

## 1.0.268 — 2026-11-27, Europe/Moscow

- E5, агент 0.15.28. S03 разрешает запись S08 по действующему grant конкретного задания normalize. В той же транзакции сверяются worker, fence, срок, подтверждённый input, исходная ревизия рецепта, workflow и точная команда продолжения. Новые ссылки требуют подписанных pins; неизменные ссылки того же ресурса наследуются из его предыдущей ревизии. Списки evidence сверх поддерживаемого предела отклоняются целиком.
- На VM113 из синтетического checkpoint выполнен цикл S06 → S04 → S08 → S03 → S04. В работающем образе S03 b9385949… сохранены рецепт и workflow ревизии 2. Переход 2→4 порции дал 200 г риса и 400 мл воды. После перезапуска PostgreSQL, S03 и S04 при остановленном S08 получены прежние результаты. Ровно одно событие продолжения привязано к сохранённой команде. Запись после отзыва grant вернула 409 STALE_CLAIM, новых квитанций — 0.
- На этом же образе отдельно прошли три штатных PostgreSQL/HTTP сценария для CAS/outbox, claims и однократного разрешения эффекта; 40 адресных тестов прошли локально, Ruff без замечаний. Входной checkpoint создан тестовым подготовителем. Полный сбор, перевод, права, медиа и terminal rejected этим прогоном не подтверждены.

## 1.0.267 — 2026-11-27, Europe/Moscow

- E7, агент 0.15.28. В `run_isolated()` receipt handoff перенесён с `docker cp` на ограниченное чтение из живого контейнера: не более 262145 байт, regular-file и `O_NOFOLLOW` проверки внутри контейнера, лимит 256 KiB и проверка JSON/hash на host. На Docker 29.9.0 VM113 `docker cp` не находил файл на tmpfs, хотя `docker exec` видел его; новый путь прошёл.
- На VM113 под `uid=65534,gid=988` проверены синтетический PNG 135 B и синтетический FFmpeg MP4 2859 B в pinned image `sha256:1ca44e7f493d724e5d2f2950ad3c2b133bf593cdf6a557ffadf5a21ef60cc1ce`. Оба receipt и `MediaAsset/v1` прошли проверку; результат только review-only, `publishable=false`, права `unknown`, QA `pending`. Локальный exact 0.15.28 пакет: 6 passed; Ruff passed.
- Внешних действий и отправок не было. Синтетический MP4 не является доказательством A12; реальные генерация/лицензирование, media QA для производственного кандидата и публикация остаются открытыми.

## 1.0.266 — 2026-11-27, Europe/Moscow

- E8/E3. На четырёх test-only Postiz stacks пустой `/uploads` tmpfs заменён отдельным named volume с owner label на профиль; Compose overlay включает `nocopy` и снимает tmpfs. Перед каждым переключением пустота каталога и отсутствие целевого тома проверены. На каждом профиле synthetic marker пережил последующий recreate; 12 cross-profile проверок чтения не нашли чужих файлов. A04 проверил 28 сервисов, 13 внутренних сетей и раздельность mounts.
- Read-only readback подтвердил прежние ревизии четырёх профилей; 16 sibling UI service container IDs не изменились. Локальный exact 0.15.28 test `test_stack_isolation.py`: 5 passed. Изменён только тестовый E3 Compose; E1, Postiz DB, API, рабочие серверы, VM112 и отправки не затронуты. Docker volume backup/restore остаётся отдельной проверкой.

## 1.0.265 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. На VM113 восстановлены четыре каталога редакционных данных каждого профиля, всего 16 каталогов и восемь обычных файлов. Повторная упаковка восстановленного дерева и исходного дерева дала тот же SHA-256, что и архив.
- Снимки реестра, двенадцати баз профилей и редакционных файлов перенесены на отдельный Windows-компьютер. Проверена запись с DPAPI текущего пользователя, отказ при неверном SHA-256 и сохранность существующего файла. Расшифрованная копия вернулась в новый закрытый каталог VM113. Из неё восстановлены 13 БД и 16 каталогов, четыре независимые роли прочитали собственный профиль. Восстановление из уже перенесённой копии заняло 7 секунд. SHA-256 полученного архива a5c9e2b344319b5a4b80ed636886e5b76b9b3e0d44f8fe47d1db4b48c7a78675.
- Измерение относится к малому стенду и раздельным снимкам компонентов. Координированный RPO, Postiz uploads, защищённое восстановление секретов, смена владельца и запуск приложения после восстановления требуют отдельных проверок.

## 1.0.264 — 2026-11-27, Europe/Moscow

- E5, агент 0.15.28. При выходе коэффициента порций или количества ингредиента за поддерживаемый диапазон S08 возвращает предметную причину и `editor_required` без частичной ревизии. Два регрессионных примера воспроизвели исключение и потерю количества на прежнем коде. После исправления на VM113 прошли 63 рецептурных теста.
- Образы S08 и S06 для Recept 1.3.1 закреплены в штатных build/smoke scripts. Проверены подпись и чтение объекта C05 по HTTP, точный пересчёт порций и миграция новой PostgreSQL с тремя S03 HTTP smoke. Образа S04 и сквозной редакционной приёмки с переводом и правами эти результаты не подтверждают. Измерения и image ID приведены в `deployment/e5/README.md`.

## 1.0.263 — 2026-11-27, Europe/Moscow

- E2 follow-up: подтверждённый VM113 build `max-postiz-llama-runtime:b12649-1f8baae` имеет image ID `sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46`. В одноразовых offline контейнерах без model mounts `/runtime/llama-server --version` вернул `version: 1.0.0-dev (build 12649, commit 1f8baae28)`; `ldd` разрешил все зависимости, `--help` завершился с кодом 0. Это binary/linkage smoke без model load/inference; E3 сервисы остались запущены, Qwen/Ministral/Hy-MT runtime acceptance остаётся открытой.

## 1.0.262 — 2026-11-27, Europe/Moscow

- E8/A22, агент 0.15.28. На VM113 четыре параллельных клиента штатного Postiz читали каждый свой профиль с авторизацией. После одного прогрева на профиль проверены 128 ответов с исходной ревизией и паузой. Измерялось время до получения и разбора полного ответа.
- p95 в миллисекундах: news 87,18; recipes 86,91; finance 80,52; trend-media 91,52. Порог ТЗ для API управления — 2000 мс. Это короткая нагрузка на маршрут чтения; смешанный 72-часовой прогон и производительность подготовки материалов остаются открыты.

## 1.0.261 — 2026-11-27, Europe/Moscow

- E2. Закреплён и проверен через GitHub SLSA attestation CPU bundle llama.cpp b12649: signed release/source commit совпали (`1f8baae…`), архив SHA-256 `619afdef…`. `runtime.lock.json` сохраняет source/asset hash gates; локальные тесты exact 0.15.28 прошли: 37 passed.
- На VM113 собран Docker image `sha256:22db9ee2…` на проверенной базе `sha256:b194237a…`, с BuildKit лимитами 384 MiB/1 CPU и без сети. Compose config parse прошёл; запуск без файлов модели ожидаемо остановился на `LLAMA_ARTIFACTS_UNVERIFIED` (exit 78), inference не выполнялся. E3 контейнеры до/после совпали; временный контекст передачи удалён, собранный образ оставлен.
- Сверены четыре staged MADLAD SHA. Полные веса Qwen/Ministral/Hy-MT этим шагом не переносились; live inference, services и общий router не приняты. Предупреждение Docker `InvalidDefaultArgInFrom` остаётся для пустого ARG при анализе Dockerfile; сборка передала локальный tag после проверки, что он разрешается в закреплённый image ID.

## 1.0.260 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. На VM113 создано и восстановлено 12 архивов PostgreSQL четырёх экземпляров: по одной редакционной БД, Postiz и Temporal на профиль. Для каждой исходной службы запускался отдельный временный PostgreSQL того же образа без TCP. Архивы с SHA-256 остаются в закрытом каталоге тестового тома.
- Во всех 12 базах после восстановления совпали отпечатки строк COPY, пустых таблиц и состояний последовательностей с исходными архивами. Рабочие тестовые службы продолжали выполняться. Проверка дополняет восстановление общего реестра; восстановление прочих томов, запуск клона в режиме паузы и полная репетиция отката ещё предстоят.

## 1.0.259 — 2026-11-27, Europe/Moscow

- E3. Для браузерного стенда добавлены генератор конфигурации nginx из закреплённого образа и Compose overlay. Дополнительный loopback-порт 14007 принимает тот же штатный nginx, что и порт 5000. Исходный файл проверяется по SHA-256, конфигурация отдельна для каждого экземпляра и монтируется только для чтения. На VM113 команда `nginx -t` в конечном образе прошла.
- E8. После четырёх браузерных созданий снят архив схемы `editorial_control` с VM113. Восстановление проведено в отдельном PostgreSQL 16.15 без TCP. Сводки девяти таблиц совпали до и после резервирования и после восстановления. Каждая из четырёх восстановленных ролей увидела только текущую ревизию своего профиля. SHA-256 архива `480ec50e7a446c561a4b5a8246816817b87528d8e2b0d37a40e277938e4811a6`. Этот результат относится к центральному реестру. Базы Postiz, assets и остальные журналы требуют самостоятельной проверки восстановления.

## 1.0.258 — 2026-11-27, Europe/Moscow

- E3. Старт finance воспроизвёл гонку инициализации Temporal. Стендовый Compose теперь проверяет `temporal operator namespace describe --address temporal:7233 --namespace default` и запускает Postiz после `service_healthy`. Для новых тестов E1 указан проверенный E3 image ID с адаптером 0.15.28. На VM113 команда проверки namespace прошла во всех четырёх уже запущенных стеках. Первый запуск этих стеков предшествовал исправлению Compose.
- E3. Инвентаризация одновременно работающих четырёх профилей прошла на 28 контейнерах и 13 внутренних сетях. Пересечений каталогов томов или секретов между экземплярами не найдено. Сразу после запуска доступно 3026 МиБ RAM, использовано 443 МиБ swap, на Docker-томе свободно 94 ГиБ.
- E8. Архив коммита `d9fa86a`, SHA-256 `20eb797d20311bb133367f7ffbba227891effa17beb52bf01410b968a226d36e`, передан, независимо проверен и распакован на VM113 (2144 файла). Из архива штатный helper в Docker 0.15.28 подготовил синтетический корень с 13 миграциями, 6 схемами, нулём источников и адресатов. Нативная команда проверки рецепта сборки Postiz подтвердила 7 закреплённых модулей адаптера. Проверка охватывает указанный коммит; полное восстановление данных и 72-часовая нагрузка учитываются отдельно.

## 1.0.257 — 2026-11-27, Europe/Moscow

- E8. Переносимый архив v2 включает десять файлов сборки, интерфейса и проверок Postiz из зафиксированного коммита. Прежняя упаковка возвращала исходный адаптер научного проекта при распаковке. Оригинальные файлы 0.15.28 сохраняются отдельным деревом, а проверенный ZIP по ожидаемому пути позволяет готовить каталоги экземпляров через штатный helper E3.
- 30 локальных проверок упаковщика и подготовки каталога прошли, включая отсутствие страницы Postiz, подмену вложенного ZIP и разделение исходной и адаптированной версий контроллера. Перенос этого формата на VM113 и запуск из распакованной копии учитываются отдельным результатом.

## 1.0.256 — 2026-11-27, Europe/Moscow

- E4 PostgreSQL acceptance на VM113: в exact image `sha256:b194237a2792dfd29042aca0247a09c22b95d7583a2a810a0e3279b0bd4112d1` проверена установленная версия `max_postiz_agent==0.15.28`. Временная БД `e4_news_acceptance_20261127_test` работала на PostgreSQL 16.15 во внутренней Docker-сети без опубликованных портов; лимит пары контейнеров runner/DB — 380 MiB. Прогнаны `test_postgres_append_only_dedup_and_instance_isolation`, `test_postgres_a07_three_sources_update_and_expired_candidate_remain_auditable`, `test_postgres_a08_exact_requested_use_is_persisted_per_news_observation`, `test_postgres_source_observation_and_cursor_advance_are_atomic`, `test_postgres_source_poll_state_is_durable_append_only_and_revision_guarded` и `test_postgres_source_page_candidates_cursor_and_poll_are_one_transaction`: 6 passed, 3 остальных теста этого модуля исключены фильтром.
- После прогона временные БД-контейнер и сеть отсутствуют; отдельная проверка подтвердила, что контейнер E3 `e3ui-news-postiz-1` остался запущен. E3 и рабочие контейнеры не менялись. Приёмка реального NEWS polling/источников, постоянного worker runtime и transports в эту проверку не входит.

## 1.0.255 — 2026-11-27, Europe/Moscow

- Тест API профилей теперь проверяет имя временной контрольной БД и явный признак одноразового окружения до пересоздания схемы. В тесте журнала генерации точный повтор использует исходный набор доказательств, включая привязанный к экземпляру идентификатор запроса провайдера.
- На VM113 три модуля `test_profiles_api.py`, `test_trend_store.py` и `test_media_generation_store.py` прошли целиком с отдельным PostgreSQL 16.15 (24 passed, одно предупреждение Starlette). Проверены права API, сохранение наблюдений, воспроизводимость отбора, неизвестный исход задания и сверка без повторного запуска. Генератор и внешние площадки в этом прогоне не вызывались.

## 1.0.254 — 2026-11-27, Europe/Moscow

- E3/A04–A05. Добавлена проверка работающих Docker-контейнеров тестовых стеков по меткам Compose, image ID, внутренним сетям, привязкам БД и отдельным томам. Проверяются перечни и режимы монтирования секретов и совпадение ключевого файла Postiz с файлом своего API. Между профилями проверяется также вложенность путей. Значения секретов и окружение контейнеров в отчёт не попадают.
- На VM113 для news прошла проверка семи контейнеров и четырёх внутренних сетей с финальными образами API `sha256:0cda862f6394659a78564b50cf5688c0e2c6c9bc16bb11ebb434d04797510dd0` и Postiz `sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9`. Все четыре API уже ответили на `/health`. Доказательство взаимной изоляции требует совместного запуска проверки на четырёх полных стеках.

## 1.0.253 — 2026-11-27, Europe/Moscow

- E6. При первом импорте двух синтетических наблюдений расхождение сохранялось в PostgreSQL, но квитанция показывала ноль конфликтов. Исправленный импортер отмечает конфликт сразу. Повтор пакета читает оба конфликтующих факта без новых вставок.
- На VM113 собран образ `sha256:61cfc83717fd01765df0369ad3297d3838d8a3c7217e8aca644ae9e0c55c5bc6`. Все 44 теста финансового профиля прошли с отдельным PostgreSQL 16.15. Два запуска штатной команды вернули соответственно 2 и 0 новых строк, 1 и 2 отметки конфликта. Проверялись исторические синтетические данные. Поставщик, права на распространение и оперативные котировки остаются открытыми.

## 1.0.252 — 2026-11-27, Europe/Moscow

- При создании news через браузер API попытался взять `FOR UPDATE` на неизменяемом журнале команд. PostgreSQL отклонил операцию до записи. Из чтения журналов команд и активации, а также постоянных привязок адресатов убрана блокировка строки. Сериализацию сохраняют транзакционные advisory locks и блокировки изменяемых строк. Права роли остались минимальными. Конфликт с адресатом, владельца которого скрывает RLS, возвращает `TARGET_ALREADY_OWNED`.
- На VM113 в отдельном PostgreSQL 16.15 прошли все 14 тестов реестра. Реальная API-роль создала профиль, записала состояние паузы, закрепила синтетический адресат и прочитала квитанции повторных команд. БД запретила изменение истории, доступ к соседнему профилю и присвоение его адресата. Нативная проверка четырёх браузерных экземпляров продолжается.

## 1.0.251 — 2026-11-27, Europe/Moscow

- E3/A21. На VM113 проверены роли мобильного API, повтор команды, защита от конкурентного исполнения и сохранение ручной паузы. Прогон трёх штатных модулей `test_mobile_api.py`, `test_mobile_domain.py` и `test_mobile_hold.py` из закреплённого снимка 0.15.28 дал 42 passed, без пропусков, с одним предупреждением Starlette об устаревании test client.
- Тесты использовали ASGI TestClient, установленный wheel, временные SQLite и отдельный PostgreSQL 16.15 с миграциями из того же архива. PostgreSQL работал в изолированной Docker-сети без опубликованных портов. Проверка с реальным мобильным устройством и браузерная приёмка четырёх экземпляров в этот прогон не входили.

## 1.0.249 — 2026-11-27, Europe/Moscow

- E3/A16. На VM113 проверены изменения текста, набора медиа и даты после согласования отдельно для MAX и Telegram. Все шесть изменений дали `APPROVAL_STALE`; число записей о попытках отправки равно нулю. Даты до и после изменения уже наступили, поэтому тест проверяет аннулирование согласования независимо от ожидания слота.
- Прогон `python -m pytest -q tests/check_approval_snapshot.py tests/test_four_platform_hub.py tests/test_telegram_publisher.py` в контейнере без сети дал 204 passed и одно предупреждение Starlette об устаревании test client. Тест скопирован рядом со штатными fixtures из закреплённого архива исходников. Агент импортирован из установленного wheel 0.15.28; image ID `sha256:b194237a2792dfd29042aca0247a09c22b95d7583a2a810a0e3279b0bd4112d1`. Использовались временная SQLite и синтетические транспорты, включая регрессии частичного multipart-результата. Изоляция четырёх экземпляров и приёмка Postiz в браузере проверяются отдельно.

## 1.0.247 — 2026-11-27, Europe/Moscow

- E4: расширен Compose contract test poll-only worker. Проверяются точный базовый образ 0.15.28, обязательный instance scope, read-only source config, отдельное raw-хранилище, file-secret DSN и изоляционные запреты sender/runtime. SHA теста синхронизирован с reuse manifest.
- Exact 0.15.28: NEWS suite — 100 passed, 6 PostgreSQL tests пропущены без `EDITORIAL_NEWS_TEST_DSN`; container contract — 3 passed; source-manifest collector check — 1 passed; Ruff прошёл. DB acceptance на VM113 на момент записи ещё не выполнен.

## 1.0.246 — 2026-11-27, Europe/Moscow

- Для E3 добавлена подготовка синтетического каталога экземпляра из исходного архива 0.15.28 по закреплённому SHA-256. Входные файлы включают схемы приложения, миграции Alembic и отключённую конфигурацию публикаций. Каталог проверяется загрузчиком той же версии. Адреса БД и внешние учётные данные поступают отдельно.
- Ruff и четыре теста подготовки каталога прошли. На VM113 первый API news после инициализации тестовой БД ответил HTTP 200 на `/health` с версией 0.15.28. Браузерная приёмка Postiz ещё продолжается.

## 1.0.245 — 2026-11-27, Europe/Moscow

- VM113 завершила нативную сборку UI из официального Postiz 2.25.1 и контекста E3 с проверенными исходниками агента 0.15.28. Прошли сборки backend и orchestrator, компиляция webpack, TypeScript, генерация страниц, контроль origin и стартового скрипта. Итоговый образ `max-postiz-linux:0.15.28-e3-profiles`, image ID `sha256:a52e0cb999bd9b6549f540fa5345adcb7385e33d7897e3aaf67f3308bdd94879`, тестовый origin `http://127.0.0.1:14007`.
- В отдельном экземпляре news повторная инициализация БД на исправленном образе агента завершилась кодом 0 (`EDITORIAL_INSTANCE_DATABASE_READY`) после подключения миграций и схем 0.15.28. Приёмка UI на одном и четырёх экземплярах продолжается.

## 1.0.244 — 2026-11-27, Europe/Moscow

- После успешной компиляции webpack нативная сборка Postiz UI на VM113 выявила TS7018 в стартовой конфигурации профиля. Указаны типы для тематических фильтров и пустых списков источников и адресатов. Обновлён SHA панели. Добавлена локальная проверка TypeScript с `noImplicitAny` при отключённом `strictNullChecks`, воспроизводящая режим, в котором возникла ошибка.
- Локальный прогон проверок адаптера и сборки прошёл (128 тестов), расширенная проверка типов также прошла. Контекст с исправлениями проверен в госте по SHA-256 `eb0487008a6241d80b0256acef314be0a44b99b632c96d10ad8361c81c9c82ac`. Полный образ и браузер проверяются отдельно.

## 1.0.243 — 2026-11-27, Europe/Moscow

- На VM113 первый запуск `editorial-db-init` выявил несовместимость: проверенный libpq conninfo передавался в SQLAlchemy как URL, и инициализация останавливалась до подключения. Адаптер E3 теперь конструирует URL драйвера `postgresql+psycopg`, сохраняя пароль и разрешённые параметры соединения. Штатный пакет 0.15.28 не изменён.
- Три теста адаптера и конфигурации прошли, включая специальные символы в пароле и параметры TLS. На VM113 собран исправленный образ `sha256:b194237a2792dfd29042aca0247a09c22b95d7583a2a810a0e3279b0bd4112d1`. Приёмка экземпляров требует отдельной проверки через UI.

## 1.0.242 — 2026-11-27, Europe/Moscow

- E3: добавлена браузерная проверка создания синтетического профиля через Postiz с чтением после перезагрузки. Проверяются экземпляр, ручное согласование, пауза и пустые адресаты. Синтаксис и ограничения входных данных проверены локально на окружении 0.15.28. Запуск браузера на VM113 учитывается отдельно.
- OCI-архив официального Postiz 2.25.1 для linux/amd64 доставлен на VM113, размер 1 743 196 160 байт. SHA-256 из гостя совпал с локальным `42b01f412f3076105be772d75827279f8f651d69e43e21fa5339540e4306234c`. Контекст сборки проверен в госте отдельно. Приёмка UI остаётся открытой.

## 1.0.241 — 2026-11-27, Europe/Moscow

- На VM113 собран общий образ редакционных ролей по `Dockerfile.platform` на базе E1 0.15.28. Команда `version-check` вернула `ready`. В контейнере без сети сверены по установленному `RECORD` все 205 файлов пакета `max_postiz_agent`, для которых указан хеш. Image ID `sha256:03907f3178b7de84ae48f18e211c0fe3756b1e95a329f1b77b6dbcca77e4fc48`.
- Исправлена контрольная сумма теста конфигурации профилей в reuse manifest. Локально проверки сборки Postiz и редакционного интерфейса прошли (128 тестов). Эти результаты охватывают образ агента и исходники UI. Браузерный сценарий имеет отдельную приёмку.

## 1.0.240 — 2026-11-27, Europe/Moscow

- E3: добавлен обязательный `EDITORIAL_INSTANCE_ID` в окружение `profile-api` при генерации Compose. Проверены отрендеренный идентификатор и набор проверок профилей в окружении 0.15.28 (49 passed).
- Сверены 22 входа контекста сборки UI с исходным снимком 0.15.28: 15 совпадают после нормализации концов строк, пять доработаны для E3, два файла страницы профилей добавлены в E3. База сборки — официальный Postiz 2.25.1, закреплённый по OCI digest в `Dockerfile.production`.

- Исправление записи 1.0.238 по выводу `df -h` из VM113. DockerRootDir `/srv/editorial-containers/docker` расположен на `/dev/sdb`: 157 ГиБ всего, 51 ГиБ занято, **98 ГиБ доступно**. Для `/srv/max-postiz-e1` доступно 47 ГиБ, для `/` — 5,3 ГиБ. Утверждение о 2,4 ГиБ и заполнении Docker-тома на 99% было ошибочным. Эти измерения относятся к моменту инвентаризации и не подтверждают сборку UI.

## 1.0.239 — 2026-11-27, Europe/Moscow

- Сверена документация NEWS с текущим кодом: исправлено ошибочное утверждение,
  что фильтр не подключён, event persistence отсутствует, а poll planner не
  соединён с persistent runner. Теперь README описывает фактические связи
  `news_pipeline` → `news_store`, append-only наблюдения, worker/runner и
  Docker scaffold, отделяя их от ещё не принятого runtime/DB acceptance.
- Проверка ссылок-кода по текущим исходникам (`rg`) подтвердила вызовы
  `plan_news_candidate` из `news_store`, а `poll_source` из постоянного runner.
  NEWS worker/runner/pipeline regressions на exact 0.15.28 ранее в этом проходе:
  30 passed; `git diff --check` выполнен.
- Ограничения NEWS E4 не меняются: внешний сбор новостей и лицензий, PostgreSQL,
  Docker Compose на VM113, review UI и публикация не подтверждены. Отправок нет.

## 1.0.238 — 2026-11-27, Europe/Moscow

- Уточнено состояние VM113 через read-only Proxmox QGA. `qm status`: VM113
  running, VM112 stopped; конфигурация VM113 — 2 CPU, 12 ГиБ RAM и отдельный
  50 ГиБ disk. В госте этот disk смонтирован как `/srv/max-postiz-e1` (47 ГиБ
  свободно). Docker root — `/srv/editorial-containers/docker` на отдельном
  160 ГиБ filesystem, осталось 2.4 ГиБ (99% занято); root filesystem гостя:
  5.3 ГиБ свободно.
- Инвентаризация Docker read-only: 85 контейнеров всего, 0 запущено; 34 volumes.
  Есть локальный `max-postiz-linux:0.5.1`, закреплённый GHCR Postiz 2.25.1
  отсутствует. Старый образ не использовался. Запись/очистка образов, контейнеров,
  volumes и сетей не выполнялась.
- Точные проверки остаются: package/import 0.15.28; NEWS polling regression
  30 passed; production Postiz preflight 23 passed; diff-check чистый.
- Ограничения E3: свободного места на Docker root недостаточно для полной сборки;
  отдельный scratch volume сам по себе не переносит Docker BuildKit storage.
  Нативный UI, четыре runtime-копии, браузер и PostgreSQL acceptance не приняты.
  VM112 и рабочие серверы не менялись, внешних отправок не было.

## 1.0.237 — 2026-11-27, Europe/Moscow

- Продолжен E3 read-only контроль: Proxmox UI показывает VM113 `running`, 2 CPU,
  12.00 ГиБ RAM, из которых занято 6.72 ГиБ; видны только адреса внутренних
  Docker-сетей 172.18.0.1 и 172.19.0.1. Примечание VM подтверждает изолированный
  клон без NIC. VM112 в дереве ресурсов не отмечена как запущенная.
- Повторно проверен Postiz 2.25.1 production build preflight: 23 теста прошли,
  build status остаётся `NOT_BUILT`; runtime и браузер не проверены.
- Проверен точный импорт и distribution `max-postiz-agent 0.15.28`; NEWS
  persistent poll worker/runner/pipeline regressions — 30 passed.
- Ограничения: текущий свободный диск VM113 и контейнеры в этой проверке не
  читались; предыдущий QGA срез от 26 ноября показывал 0.8 GiB свободно на
  Docker volume, поэтому полноценную сборку/Compose acceptance не заявляем.
  VM112 и рабочие серверы не менялись, отправок не было.

## 1.0.236 — 2026-11-27, Europe/Moscow

- E7: добавлена `record_media_qa` для append-only фиксации полного bounded C05 record, QA envelope и adapted-evidence SHA в новом same-state `completed` event. Completion payload/result не переписывается; job остаётся completed, `rights=unknown`, `qa=pending`, `publishable=false`.
- Добавлены duplicate guard по exact QA evidence и conflict для второго отличающегося результата; coordinator вызывает journal step только после exact C05 read-back и успешной QA/adaptation. Повтор при потерянном ACK идемпотентен через детерминированный event ID; неполная journal-конфигурация отклоняется до C05 side effect. Добавлены regressions потери finalize ACK, повреждённого C05 read-back и недействительной QA receipt — QA/journal не вызываются.
- C05/Docker boundary переиспользуется для MP4: `video` asset и готовый `media_video_qa` verifier проходят тот же read-back, контейнерный input и MediaAsset адаптер с duration/frame receipts; реальные video decode/jobs по-прежнему требуют acceptance на backend. QA executor теперь обязателен для обоих media kinds: прямой host-side FFmpeg/Pillow fallback удалён.
- В receipt явно записывается `caller_asserted_structure_validated`: journal валидирует структуру/связи, но не является криптографической аттестацией S06 или выполнения Docker.
- Проверки на точном package/import 0.15.28: journal fake transaction — 5 passed, C05 composition/recovery/config guards — 13 passed, Docker boundary — 4 passed; полный profiles + E8 — 572 passed, 15 PostgreSQL DSN skips, 1 существующее Starlette предупреждение; Ruff, compileall и diff-check прошли.
- Ограничения: fake transaction не заменяет PostgreSQL acceptance; отдельный DB DSN отсутствует. Реальный Docker/S06/VM113 runtime и Compose worker integration не выполнены; VM112, рабочие серверы и внешние отправки не затронуты.

## 1.0.235 — 2026-11-27, Europe/Moscow

- E7: добавлен host-side Docker QA runner для существующего `media-qa`. Он принимает только immutable image ID и локальный Docker `default` context с Unix socket; переменные удалённого context игнорируются. Кандидат и asset read-only монтируются, сеть отключена, rootfs read-only, capabilities сброшены, действуют ограничения CPU/RAM/PID. QA output ограничен 1 MiB tmpfs и переносится точечно через `docker cp`; receipt читается bounded `O_NOFOLLOW`.
- C05 composition helper теперь принимает тестируемый executor boundary. `make_executor()` совместим с его сигнатурой и возвращает raw QA envelope после проверки. Operation ID стабилен для `(instance_id, request_id)`: другой output для того же запроса конфликтует с immutable C05 спецификацией, второй asset не создаётся.
- Добавлены synthetic regressions: C05 read-back → Docker CLI fake → receipt; immutable image/context checks; same-request changed bytes; fail-closed states. Code review не выявил блокеров. Проверки точным package/import 0.15.28: полный profiles + E8 — 561 passed, 15 PostgreSQL DSN skips, 1 существующее Starlette предупреждение; Ruff, compileall, diff-check прошли.
- Ограничения: Docker runner проверен только через synthetic subprocess fake; реальное Docker execution, S06/PostgreSQL runtime acceptance, generation journal/Compose wiring и VM113 acceptance не подтверждены. VM113 изолирована, SSH требует PVE operator auth; VM112, рабочие серверы и внешние отправки не затронуты.

## 1.0.234 — 2026-11-27, Europe/Moscow

- E7: добавлен synthetic composition helper поверх готового C05/S06 asset interface. Создаёт instance-scoped operation ID, сохраняет generated image как `photo/preparation/internal`, проверяет finalize/head, читает asset обратно порциями и запускает существующий `media_qa_runner` строго на байтах read-back.
- QA receipt связывается с exact C05 record через существующий `adapt_c05_media_asset`; права остаются unknown, QA pending, публикация запрещена. Добавлены replay, scope denial и media type regressions.
- Code review рекомендаций применены: helper принимает только `staging/finalized`, malformed begin/final record завершаются стабильной ошибкой, размеры ограничены 40 млн пикселей до записи. Проверки точным package/import 0.15.28 окружением: новый test module — 5 passed; полный profiles + E8 — 555 passed, 15 PostgreSQL DSN skips, 1 существующее Starlette предупреждение; Ruff, compileall и diff-check прошли.
- Ограничения: QA пока вызывается в том же процессе/temp-dir; нет изолированного контейнерного handoff, S06/PostgreSQL runtime acceptance, worker/Compose wiring или VM113 acceptance. VM112, рабочие серверы и внешние отправки не затронуты.

## 1.0.233 — 2026-11-27, Europe/Moscow

- E7 runner теперь связывает read-only poll уже привязанной Comfy job, bounded raw-history hash, единичный файл output и durable `record_job_state`; повтор после потерянного ACK принимает только совпадающие bytes/size, конфликтующие данные не перезаписывает.
- Завершение остаётся `publishable=false`, права неизвестны, QA ожидает отдельный шаг; caller передаёт measured usage. HTTP poll ограничен 8 MiB, subfolder — 512 символами/16 сегментами, Unicode control characters запрещены.
- Проверки на отдельном Python 3.12 окружении, импортирующем distribution/source 0.15.28: focused suite — 48 passed, 1 skipped без выделенного PostgreSQL DSN; полный profiles + E8 — 550 passed, 15 DB skips, 1 warning; Ruff и compileall прошли.
- Ограничения: нет повторного PostgreSQL acceptance после последних fixes, C05/S06 integration, QA/job worker/Compose wiring, утверждённых workflow/model или реального ComfyUI inference. E3 runtime отдельно не принят.

## 1.0.232 — 2026-11-27, Europe/Moscow

- E3: исправлен source preflight production Postiz build — закреплённые Git blob
  SHA теперь проверяются после нормализации LF/CRLF, что позволяет проверять
  точный upstream snapshot из Windows checkout. Из Docker context больше не
  выпадают `profiles.page.tsx` и `profiles-panel.tsx`; семь локальных UI/BFF
  исходников закреплены в `editorial-manifest.json`, а patcher отвергает
  изменение pinned файла до записи патча.
- Исторический helper на `max-postiz-linux:0.5.1` оставлен только для read-only
  сверки; сборка с ним теперь отклоняется. Для profiles UI применяется pinned
  production recipe Postiz 2.25.1.
- Официальный upstream source tag v2.25.1 (commit
  `91c91f633a0175fb3914dba64c932928c514b72a`) сверился со всеми 13 upstream
  source pins после LF-normalization. `test-production-build.cjs`: 23 passed;
  Postiz overlay/type checks: 104 passed. Версия profile API/worker по-прежнему
  закреплена на 0.15.28.
- Ограничения: Docker engine на рабочей станции недоступен; image build,
  VM113 runtime/UI browser и PostgreSQL acceptance не подтверждены. Read-only
  Proxmox/QGA: VM113 запущена, VM112 выключена, контейнеров в работе нет;
  pinned Postiz image отсутствует, Docker data-root имеет 0.8 GiB свободно при
  занятости 98%. Рабочие серверы не менялись; отправок не было.

## 1.0.231 — 2026-11-27, Europe/Moscow

- E7 добавлен `comfy_image_workflow_verifier.py`: strict pin проверяет
  fingerprint полного графа, точный список ID/type нод, связанный единственный
  `SaveImage`, выбранный checkpoint и SHA-256 файла модели. JSON отвергает
  дублирующиеся ключи; model hash считается потоком, symlink и выход из model
  root отвергаются. Переиспользован canonical `fingerprint` из pinned source
  `0.15.28` (`config.py` SHA-256
  `a899e8d065dbb0534faa61c9f0daa64ccdc08e04916e1629ab092b1df0abd24d`).
- Code review обнаружил и закрыл возможность несоответствия имени checkpoint
  и хешируемого файла: разрешены только `CheckpointLoaderSimple`/
  `CheckpointLoader`, а путь workflow обязан точно совпадать с путем файла
  относительно `models/checkpoints`; разрешено только фактическое поле
  `ckpt_name`, а не произвольный input у loader-ноды.
- Synthetic unit tests: Ruff passed; verifier + runner — 14 passed. Полный
  profiles + E8 набор на exact 0.15.28: 524 passed, 15 пропущено без isolated
  PostgreSQL DSNs, 1 существующее Starlette deprecation warning.
- Ограничения: verifier не подключён к service/Compose; нет утверждённого
  generative image workflow/model и реального ComfyUI inference. Не проверялись
  PostgreSQL, Docker, VM113 или live backend; рабочие серверы не менялись,
  VM112 не включалась, отправок не было.

## 1.0.230 — 2026-11-27, Europe/Moscow

- E7 runner теперь до durable claim требует ровно один `SaveImage` output node
  с валидной graph-связью; известные video outputs запрещены, а отдельный
  trusted image-workflow verifier проверяет весь node graph. Это не допускает
  запуск закреплённого Wan video example через image-only adapter. Regression
  проверяет отказ до claim и до provider call, включая неизвестный output class.
- Проверки на exact 0.15.28: runner/image adapter/store `22 passed, 1 skipped`;
  полный profiles + E8 `521 passed, 15 skipped, 1 warning`; пропуски требуют
  PostgreSQL test DSN. В pinned source есть технический `EmptyImage → SaveImage`
  probe без generative model, но нет approved production image workflow/model.
  Live generation не вызывалась; VM113 и рабочие серверы не менялись; VM112 не
  включалась.

## 1.0.229 — 2026-11-27, Europe/Moscow

- Добавлен E7 `media_generation_runner.py`: модель hash verifier обязателен;
  workflow/backend hashes сравниваются со snapshot до submit; только свежий
  durable claim со state `submitting` вызывает ComfyUI один раз. Budget/deadline
  rejection receipt не трактуется как разрешение submit.
- После сбоя `submitting` переводится в `submit_unknown`; повторная отправка
  запрещена. Добавлен synthetic readback Comfy history+queue с SHA исходных
  response bytes, instance-scoped provider correlation ID и классификацией
  absent/found/ambiguous. Store отклоняет несовместимые match counts, чужой
  provider ID и boolean вместо integer. Model verifier получает workflow и
  обязан связать hash артефакта с checkpoint, выбранным этим workflow.
- Синтетический regression slice на exact 0.15.28: runner + image adapter + store
  `20 passed, 1 skipped` (PostgreSQL DSN не задан); Ruff прошёл. Перезапуск
  PostgreSQL acceptance и реальный ComfyUI не проверялись: локальные PostgreSQL/
  Docker engine недоступны.
- Полный профильный набор вместе с E8 source-bundle tests: `519 passed,
  15 skipped, 1 warning` на exact 0.15.28; все пропуски требуют отсутствующие
  PostgreSQL test DSN.
- Обновлены ТЗ, TREND_MEDIA и reuse manifests. Runner не включён в сервис/Compose;
  генерации, model hash attestation, polling/download/QA и A12/A13 runtime не
  приняты. VM113 и рабочие серверы не менялись; VM112 не включалась, отправок нет.

## 1.0.228 — 2026-11-27, Europe/Moscow

- Добавлен E7 PostgreSQL-журнал заданий генерации: immutable request snapshot
  содержит prompt/workflow/backend/model identifiers и hashes, seed, media kind,
  параметры, дедлайн, Decimal budget/estimate. Durable claim проверяет дедлайн и
  смету; replay возвращает duplicate и не даёт второго submit. Неизвестный ответ
  можно только сверить по прежнему job ID; отсутствие/неоднозначность сохраняет
  `submit_unknown`. DB-триггеры защищают snapshot и append-only event history.
- Добавлено rollback-only PostgreSQL acceptance на отдельном локальном
  `_test`-кластере (cluster остановлен после проверки): бюджет/дедлайн gates,
  claim/event replay, unknown/reconcile, успешный/rejected submit, per-instance
  read и immutability. Объединённый `profiles` + E8 набор на exact 0.15.28:
  505 passed, 14 PostgreSQL tests skipped без их отдельных DSN, 1 warning;
  Ruff проходит.
- После code review закрыты конфликтующий replay remote ID/result и неограниченный
  Decimal exponent; перечислимые JSON-поля теперь отклоняют неверный тип как
  контрактную ошибку. Новые локальные проверки после этих исправлений: Ruff
  проходит, profiles + E8: 505 passed, 15 skipped (PostgreSQL DSN не задан),
  1 warning. PostgreSQL acceptance пропущен, потому что локальные `pg_ctl`/
  PostgreSQL и Docker engine сейчас недоступны. Ранее пройденные 505/14
  результаты относятся к состоянию до этих review-fixes.
- ТЗ, TREND_MEDIA, REUSE_MANIFEST и machine manifest обновлены. Ограничения:
  модуль ещё не подключён к worker/ComfyUI, вызов модели, model hash attestation,
  runtime job orchestration, лицензии, QA и A12/A13 runtime не приняты. VM113,
  VM112 и рабочие серверы не менялись; внешних отправок не было.

## 1.0.227 — 2026-11-27, Europe/Moscow

- Добавлен E7 `comfy_image_adapter.py`: адаптер использует exact 0.15.28
  ComfyUI submit/request-ID/history reconcile и извлекает один bounded
  PNG/JPEG/WebP output; повторного submit-пути нет. Локальная запись SHA-bound
  файла атомарна и запрещает overwrite. Права остаются unknown, QA pending,
  публикация запрещена.
- Добавлены пять synthetic transport/failure tests; E7 media/trend subset —
  72 passed; exact 0.15.28 `test_hybrid.py` — 25 passed, включая unknown submit
  без повтора; объединённый `profiles` + E8 набор — 504 passed, 14 PostgreSQL
  skips без disposable DSN, 1 существующее warning. Ruff и py_compile прошли.
  ТЗ, TREND_MEDIA и source/reuse manifest обновлены. VM113/VM112/рабочие серверы
  и сетевые настройки не менялись.
- Ограничения: нет durable media-job orchestrator, model-hash attestation,
  лицензированных источников, реального ComfyUI workflow/inference и A12/A13
  runtime acceptance; Docker daemon локально недоступен.

## 1.0.224 — 2026-11-27, Europe/Moscow

- Усилена запись квитанции E7 media QA: данные сначала записываются и fsync-ятся
  во временный файл, затем конечное имя атомарно создаётся hard link без
  перезаписи. Ошибка записи/публикации удаляет временный файл; старый receipt
  сохраняется. Ошибка удаления временного имени не меняет финальный результат:
  receipt либо отсутствует, либо полон; при сбое cleanup может остаться скрытый
  временный файл.
  Обновлены docstrings, ТЗ и reuse manifest.
- Exact 0.15.28: `test_media_qa_runner.py` — 6 passed, включая fsync/link/cleanup
  failure-injection и успешный retry; общий `profiles` + E8 suite — 499 passed,
  14 DB acceptance skipped без отдельных DSN, 1 существующее предупреждение.
  Ruff, py_compile и точная source-hash проверка прошли. Docker CLI найден,
  локальный daemon выключен; image build не выполнялся. Ограничения: генератор,
  лицензированные assets, DB, Docker/VM113 runtime и A12/A13 acceptance открыты.

## 1.0.225 — 2026-11-27, Europe/Moscow

- Для commit `e8f2a954886f9fea85d337701a2bf082054e8b0d` собран переносимый E8
  source bundle размером 4 488 620 байт. SHA-256 независимо перечитан как
  `af11824649914ac846f8cac65dc2addcb794d4fb5074f6074803438ccd322b73`;
  verifier подтвердил `verified`, 2 120 файлов и exact package 0.15.28.
- Полный тестовый набор из извлечённого bundle: 499 passed, 14 PostgreSQL
  integration skipped без отдельных DSN, 1 существующее предупреждение.
  Ограничения: bundle ещё не передан в VM113; Docker, isolated DB/restore,
  recovery, UI/browser, 72h soak и внешний мониторинг не приняты.

## 1.0.226 — 2026-11-27, Europe/Moscow

- Повторно выполнен канонический `scripts/check.py` из проверенного source
  snapshot 0.15.28 на Python 3.12.0. Среда, dependency check, installed-wheel
  hash/provenance, lint, format, JavaScript, Chromium smoke, pytest и diff check
  завершились `passed`.
- Полный набор: 8462 passed, 216 skipped, 0 failed / errors, 1 warning.
  Пропуски относятся к Windows-only ограничениям Linux/POSIX сценариев и
  отсутствующей тестовой PostgreSQL DSN. Это подтверждает E0 regression baseline;
  не подтверждает Linux/VM, DB, Docker, production или внешние сервисы.

## 1.0.223 — 2026-11-27, Europe/Moscow

- Зафиксирована гонка при публикации extraction target: используется атомарный
  no-replace rename (`renameat2` на Linux, no-overwrite `os.rename` на Windows).
  Если целевой каталог появился конкурентно, он сохраняется, а staging удаляется.
- Добавлен failure-injection тест, который создаёт чужой target в момент rename;
  E8 suite — 24 passed. Общий `profiles` + E8 набор на 0.15.28 — 496 passed,
  14 PostgreSQL integration skipped без DSN, 1 existing warning; Ruff, compileall
  и `git diff --check` прошли.
- Ограничения: VM113 transfer/read-back, DB runtime, backup/restore, recovery,
  UI/browser и soak acceptance остаются открытыми.

## 1.0.222 — 2026-11-27, Europe/Moscow

- После E8 verifier hardening прогнан общий регрессионный набор профилей и
  transfer tooling из текущего исходного дерева.
- Проверки точного 0.15.28: 495 passed, 14 PostgreSQL integration tests skipped
  без DSN, 1 существующее warning; `git diff --check` прошёл.
- Ограничения: эти проверки не заменяют VM113 transfer/read-back, DB-кейсы,
  backup/restore, recovery, UI/browser и soak; серверы не менялись.

## 1.0.221 — 2026-11-27, Europe/Moscow

- Закрыты два edge case E8 verifier: обязательные pinned version files теперь
  проверяются явно, TOML/Python version parse failures возвращаются стабильным
  `BundleError`; извлечение выполняется в staging sibling и публикуется только
  атомарным rename после полного успеха. При ошибке временный каталог удаляется.
- Добавлены самосогласованные negative bundles без `pyproject`/`__init__`, с
  malformed version metadata, а также failure injection для записи при extraction.
- Проверки точного 0.15.28: E8 suite — 23 passed; Ruff и compileall прошли.
- Ограничения: актуальный commit bundle будет пересобран после фиксации; VM113
  transfer/read-back и runtime acceptance не заявляются.

## 1.0.220 — 2026-11-27, Europe/Moscow

- Локально собран bundle commit `a0cc0071f8df2f8956b11726b71572c372f5b450`:
  4 485 656 байт, 2 120 файлов / 28 544 251 исходный байт. Независимый
  повторный SHA совпал: `c2fbdff512d933557715e6c4ba159114924042a1c46d701e996a2e4dd5e31e7b`;
  verifier сообщил `verified`, после извлечения из bundle общий `profiles` + E8
  offline suite: 489 passed, 14 PostgreSQL tests skipped, 1 existing warning.
- Ограничения: это локальная transfer rehearsal; VM113 не получила этот bundle,
  на VM не выполнялись hash read-back, source tests или runtime tests.

## 1.0.219 — 2026-11-27, Europe/Moscow

- E8 source bundle smoke выявил, что синтетический unit-test private-key маркера
  сам срабатывал на сканере при упаковке исходников. Тест теперь собирает marker
  из частей в runtime; детектор и его проверка сохранены без исключения test-файла.
- Проверки после исправления: E8 offline suite — 17 passed; проверка упаковки
  точного source snapshot 0.15.28 — 873 файла, SHA совпал с reuse manifest.
- Ограничение: новая сборка полного bundle будет повторена на чистом commit;
  VM113 transfer/read-back и runtime acceptance не заявляются.

## 1.0.218 — 2026-11-27, Europe/Moscow

- Дополнена общая regression-проверка после E7 и E8 source-bundle изменений.
- Проверки точного 0.15.28 environment: `profiles` плюс E8 suite — 489 passed,
  14 PostgreSQL integration skipped без DSN, 1 существующее deprecation warning;
  Ruff и `git diff --check` прошли.
- Ограничения без изменений: DB integration и VM113 bundle transfer/read-back,
  backup/restore, runtime recovery, browser/UI, soak и внешний мониторинг ещё
  не приняты; VM112 и рабочие серверы не менялись.

## 1.0.217 — 2026-11-27, Europe/Moscow

- Добавлен E8 source bundle builder/verifier: он комбинирует чистый Git commit
  только для `multifunctional-platform/` с проверенным source snapshot 0.15.28,
  не копируя более старые исходники из рабочей копии. Переносимый архив содержит
  внутренний per-file SHA/size manifest и sidecar; verifier требует отдельный
  ожидаемый archive SHA и commit, полностью проверяет xz, file set, версии,
  пути и типы файлов до извлечения.
- Проверки точного 0.15.28 environment: E8 offline suite — 17 passed; Ruff,
  compileall и `git diff --check` прошли. Проверен текущий pinned source archive:
  SHA `7a0c665d…dd54ab`, 873 файлов, 11 047 827 байт; обе версии равны 0.15.28.
- Ограничения: приёмка пока synthetic; текущий commit bundle не был передан и
  проверен на VM113. Backup/restore, аварийное восстановление, browser/runtime,
  soak и внешний мониторинг остаются незакрытыми; сервисы и отправки не затронуты.

## 1.0.216 — 2026-11-27, Europe/Moscow

- Ужесточён E7 адаптер по реальным структурам C05 и 0.15.28 media QA: строгие
  поля/типы для метаданных и полные поля image/video receipt, decode-флаг,
  три frame fingerprint, допустимые review flags и соответствие flags состоянию.
  Добавлены проверки malformed references и невалидных границ без возврата
  payload в сообщениях ошибок.
- Проверки exact 0.15.28: E7 adapter tests — 27 passed; весь `profiles` —
  472 passed, 14 PostgreSQL integration skipped без DSN, 1 существующее warning;
  Ruff прошёл.
- Ограничения: всё ещё review-only, непубликуемо; проверка происхождения
  квитанций остаётся обязанностью вызывающего сервиса. Runtime и серверы не менялись.

## 1.0.215 — 2026-11-27, Europe/Moscow

- Добавлен review-only адаптер C05 и `media-byte-qa-v1` к существующему
  `MediaAsset/v1`: проверяются exact asset identity/hash/length/MIME, размеры,
  ограниченная длительность видео и детерминированная lineage-квитанция.
  Права остаются `unknown`, QA — `pending`, `publishable=false`; права и
  пригодность изображения не выводятся из byte-QA.
- Проверки точного окружения 0.15.28: 12 новых E7 тестов; полный `profiles`
  набор — 457 passed, 14 PostgreSQL tests skipped без отдельного DSN; Ruff,
  compileall и `git diff --check` прошли.
- Ограничения: адаптер пока не подключён к runtime/Compose и не устанавливал
  фактическую цепочку C05/DB, права, трендовую релевантность, генерацию или
  публикацию. Серверы и VM не менялись; внешних отправок не было.

## 1.0.207 — 2026-11-26, Europe/Moscow

- Зафиксирован VM113 PostgreSQL 16.15 smoke для семантики `DROP OWNED` на
  временных grants schema/table/sequence/function; отмечено влияние стандартного
  `PUBLIC EXECUTE` и чистое удаление контейнера.
- Проверки: QGA read-back показал `before=true`, `after=false` для прямых grants;
  container был `--network none`, `--read-only`, tmpfs-only и удалён; VM112
  осталась stopped, VM113 running; `git diff --check`.
- Ограничения: это не запуск кода проекта и не проверка regression suite, API/RLS,
  Compose или доставленного source bundle; пакет остаётся 0.15.28.

## 1.0.206 — 2026-11-26, Europe/Moscow

- Дополнен E3 progress record: зафиксированы очистка stale grants перед
  allowlist, регрессионный PostgreSQL сценарий для `TRUNCATE`, точные результаты
  offline bundle и оставшийся барьер передачи на VM113.
- Проверки документации: сверка записи с commit `87d7887`, `git diff --check`.
- Ограничения: версия пакета 0.15.28; PostgreSQL regression и VM113 source-tree
  acceptance остаются непройденными.

## 1.0.205 — 2026-11-26, Europe/Moscow

- Provisioning API-роли теперь очищает её прежние grants в control DB и на
  shared database objects через `DROP OWNED` после проверки, что роль ничего
  не владеет; затем выдаются `CONNECT` и allowlist control plane.
- PostgreSQL regression-сценарий заранее выдаёт роли `TRUNCATE` и проверяет,
  что provisioning удаляет это право до проверки изоляции по RLS.
- Проверки на окружении пакета 0.15.28: полный `profiles` suite — 414 passed,
  14 PostgreSQL cases skipped без отдельных DSN; `test_registry.py` — 9 passed,
  5 skipped; Ruff, compileall и `git diff --check` прошли.
- Ограничения: PostgreSQL regression пока не исполнен, Docker Engine локально
  недоступен, bundle на VM113 не передан; живая DB/API-приёмка E3 не завершена.

## 1.0.204 — 2026-11-26, Europe/Moscow

- Переведены на русский docstrings генератора Compose и API профилей: описаны
  dry-run границы плана, контракт запроса, scoped доступ, CAS и polling-only
  активация без разрешения публикаций.
- Проверки: ручная сверка docstrings с текущими сигнатурами и реализациями;
  `git diff --check`; AST-проверка документации публичных символов затронутых
  модулей.
- Ограничения: пакет остаётся 0.15.28; изменены только docstrings и changelog.
  Тесты/runtime не запускались, БД/серверы/VM не менялись.

## 1.0.203 — 2026-11-26, Europe/Moscow

- Read-only inventory Proxmox/QGA: VM113 `running` (2 vCPU, 12 GiB RAM,
  отдельный том 50 GiB), VM112 `stopped`; гостевой Docker доступен, активных
  контейнеров нет. На образе `max-postiz-profile-api-e3:0.15.28`
  (`1299c7388d75`) выполнен ephemeral import/version smoke с `--network none`,
  read-only rootfs, dropped capabilities и ресурсными лимитами; точные module и
  distribution версии `0.15.28`, `profiles_api` импортируется, контейнер удалён.
- Проверки: `docker run --pull=never ...` на VM113; QGA повторно подтвердил
  состояние VM112/VM113 и отсутствие работающего контейнера.
- Ограничения: это не DB/API/Compose приёмка. Передаваемый source archive
  оказался повреждён (xz integrity и ожидаемый SHA не совпали), поэтому тесты
  исходного дерева на VM113 не запускались. VM и сетевые настройки не менялись.

## 1.0.202 — 2026-11-26, Europe/Moscow

- Синхронизированы обе provenance-записи `test_validate_profiles.py` с текущим
  SHA-256; устаревшее расхождение manifest вызывало ложный отказ exact-source
  regression test. Уточнён тест secret mount через объявленный Compose secret.
- Проверки: Ruff `profiles` clean; вся `profiles` suite на pinned source/wheel
  0.15.28 — 414 passed, 14 PostgreSQL integration skipped, 1 deprecation warning;
  `git diff --check`.
- Ограничения: 14 DB checks и Docker/Compose/VM113 acceptance открыты. QGA
  подтвердил отсутствие переданного archive target; runtime test на VM113 не
  запускался, VM112 и рабочие серверы не менялись.

## 1.0.201 — 2026-11-26, Europe/Moscow

- Исправлены lint findings в E3 registry tests: psycopg импортируется в нужном
  тесте, имена SQL-таблиц оформляются через `psycopg.sql.Identifier`, synthetic
  пароль и путь secret-файла явно помечены как тестовые значения.
- Проверки: Ruff для `multifunctional-platform/profiles` — без замечаний;
  точная venv/wheel/source 0.15.28 subset suite — 67 passed, 5 PostgreSQL cases
  skipped; `git diff --check`.
- Ограничения: PostgreSQL role/RLS/migration, Compose и VM113 acceptance
  остаются неподтверждёнными; свежая Proxmox инвентаризация через CUA
  завершилась timeout, конфигурации VM и рабочие серверы не менялись.

## 1.0.200 — 2026-11-26, Europe/Moscow

- Исправлена инструкция provisioning E3: выбор экземпляра и secret file задаёт
  сгенерированный overlay, а не неиспользуемые переменные окружения Compose.
- Проверки: сверка документации с генератором `instance_plan.py`; `git diff --check`.
- Ограничения: документационная правка; Docker/Compose и PostgreSQL acceptance
  остаются открытыми.

## 1.0.199 — 2026-11-26, Europe/Moscow

- Дополнены docstrings для нормализации профиля в стабильные bytes/revision,
  чтения текущей неизменяемой версии и построения сухого изолированного плана.
- Проверки: просмотр последних E3 diff и точных реализаций; `git diff --check`.
- Ограничения: только документация, поведение и версия пакета 0.15.28 не менялись;
  тесты и runtime не запускались.

## 1.0.198 — 2026-11-26, Europe/Moscow

- E3: control registry schema v3 enforces per-instance PostgreSQL RLS by login;
  API receives a dedicated restricted role, while administrator DSN is mounted
  only in one-shot provisioning/init containers. Added explicit digest-gated
  v2-to-v3 migration and strict DSN route validation. API role provisioning
  uses a separate per-instance opt-in Compose overlay alongside the central
  control plane; normal control-plane startup needs no API DSN, and instance
  stacks never receive the administrator DSN. Provisioning requires an explicit
  instance ID and rejects password reuse. Generated control-plane plus
  five-instance Compose set pins platform and PostgreSQL images by digest; the
  source control-plane template fails closed until rendered. It records file
  hashes and refuses a nonempty output directory. Restored the existing bootstrap
  DB username to avoid breaking its named-volume upgrade path.
- Added source docstrings for state/artifact/recipe helpers (docstring_generator).
- Checks: focused 0.15.28 venv suite, 67 passed and 5 PostgreSQL integration
  cases skipped; py_compile and `git diff --check` passed.
- Limits: PostgreSQL role/RLS/migration execution, Docker Compose/runtime and
  VM113 acceptance remain pending; no DB migration, server/VM changes or sends.

## 1.0.197 — 2026-11-26, Europe/Moscow

- Уточнена документация публичных и побочно-эффектных API state store,
  recipe normalizer runner и artifact store: владение состоянием, идемпотентность,
  ограничения повтора при неопределённом результате и основные ошибки.
- Проверки: ручной просмотр точных сигнатур и diff; `git diff --check`.
- Ограничения: поведение не менялось; тесты и runtime-проверки не запускались.

## 1.0.195 — 2026-11-26, Europe/Moscow

- Проверен QEMU Guest Agent VM113 через Proxmox shell: гостевая ОС Ubuntu 24.04.5 LTS, `qm guest exec` вернул `QGA_OK`; системный Python не импортирует `max_postiz_agent`.
- Проверки: read-only `qm agent 113 ping/get-osinfo`, `qm guest exec /bin/echo` и import/version probe; probe завершился ожидаемой ошибкой ModuleNotFoundError, поэтому точный VM runtime 0.15.28 не подтверждён и тесты там не запускались.
- Ограничения: SSH по-прежнему невозможен без NIC; это не доказывает отсутствие отдельной venv/container, требуется узкая проверка exact runtime. Сетевые настройки, рабочие серверы и VM112 не менялись; отправок нет.

## 1.0.194 — 2026-11-26, Europe/Moscow

- Уточнён текущий read-only статус VM113/VM112 и пределы SSH/QGA доступа; добавлено свидетельство полного локального прогона точного snapshot/wheel 0.15.28.
- Проверки: `scripts/check.py` exit 0; 8 462 passed, 216 skipped, 0 failed из 8 678; installed-wheel, lint, format, JavaScript, browser и diff стадии прошли. PostgreSQL сценарии пропущены без `TEST_DATABASE_URL`; Linux/POSIX-only тесты неприменимы на Windows.
- Ограничения: SSH в VM113 не установлен, QGA guest-exec не вызван, VM/Docker/PostgreSQL acceptance не подтверждены; VM112 выключена, рабочие серверы/сети не менялись, отправок нет.

## 1.0.193 — 2026-11-26, Europe/Moscow

- Сверен официальный llama.cpp b12777 CPU x64 release с SLSA attestation: подписанный tag commit `caea914e9d05153aa32b96a846dca543e7cb16be`, source repository digest `436d7e81ca593e294761428b4fe3d6cafef6800f`, asset SHA-256 `15b16eebaaee6beaa652fe7eb8ae7be142d3a364884f8a11d569ba5965717730`.
- Проверки: values сверены с release/attestation страницами; equality gate отвергает кандидата; runtime/model lock не менялись; inference и отправки отсутствуют.
- Ограничения: утверждённый CPU runtime не найден, E2 inference остаётся открытым; серверы и VM112 не менялись.

## 1.0.192 — 2026-11-26, Europe/Moscow

- Повторен полный сбор profiles + E2 с `tests/conftest.py` из точного source snapshot 0.15.28: два Docker recovery файла коллекционируются, их три PostgreSQL теста пропускаются только без `TEST_DATABASE_URL`; ошибочное исключение модулей устранено.
- Проверки: 464 passed, 14 skipped (3 E2 `TEST_DATABASE_URL`, 11 выделенных профильных DB DSN); module и distribution metadata — 0.15.28.
- Ограничения: PostgreSQL/Docker recovery acceptance и VM113 stack в этом прогоне не запускались; это локальная регрессия.

## 1.0.191 — 2026-11-26, Europe/Moscow

- Dockerfile Postiz теперь включает profiles page/panel; добавлен Compose overlay для фиксированного runtime instance/profile и подключения BFF к per-instance API сети.
- Внутренний API key Postiz BFF читается из mounted secret file; instance Compose отдаёт отдельную внутреннюю BFF сеть без host port.
- Проверки: Python profiles + доступный E2 — 464 passed, 11 DB skips на exact 0.15.28; Postiz overlay — 103 passed; Compose control plane, 4 instance manifests и merged synthetic Postiz overlay прошли.
- Ограничения: Postiz image не собран/не запущен, сети и секреты VM113 не проверены; два E2 теста исключены из-за отсутствующего fixture import.

## 1.0.190 — 2026-11-26, Europe/Moscow

- Postiz profiles UI теперь привязана к фиксированному server-side instance ID/profile kind; произвольные ID и смена профиля из соседних копий UI удалены.
- Добавлен тест, гарантирующий single-instance поведение; provenance hashes UI и overlay tests обновлены.
- Проверки: Postiz editorial overlay — 102 passed; earlier exact 0.15.28 profiles/E2 regression — 464 passed, 11 PostgreSQL skips; Docker/VM113 не запускались.
- Ограничения: Postiz image не собран/не развернут, env wiring UI и runtime isolation не подтверждены.

## 1.0.189 — 2026-11-26, Europe/Moscow

- Разделены central profile-control Compose и per-instance Compose: единственный control DB/network, отдельные application PostgreSQL и persistent state/media/logs/queue paths для каждой копии.
- Добавлена безопасная one-shot инициализация app schema/paused state/article ledger через существующие API 0.15.28 без server migration, которая может читать remote Postiz queue; API DSN проверяются, credentials читаются из local secret files.
- Ограничен API scope до своего `instance_id` для профилей и target bindings; обновлён provenance manifest для изменённых source/test файлов.
- Проверки: profiles + доступный E2 набор — 464 passed, 11 PostgreSQL skips; два E2 файла исключены из-за отсутствующего fixture import; четыре instance manifests и control-plane `docker compose config --quiet`; Ruff.
- Ограничения: контейнеры/VM113 не запускались; центральные credential ACL, Postiz UI интеграция и runtime cross-instance acceptance остаются незавершёнными.

## 1.0.188 — 2026-11-26, Europe/Moscow

- Per-instance Compose теперь требует один проверенный shared 0.15.28 image ID/digest для API и initializer; добавлено уточнение статического scaffold статуса в ТЗ.
- Проверки: профили + доступная часть E2 — 460 passed, 11 skipped на exact 0.15.28; generated Compose `config --quiet`, Ruff и `git diff --check` прошли.
- Ограничения: Compose/Docker/VM113 не запускались; два E2 теста не собираются из-за отсутствующего fixture модуля, а 11 PostgreSQL сценариев пропущены без DSN.

## 1.0.187 — 2026-11-26, Europe/Moscow

- Добавлен текстовый генератор изолированного Compose манифеста для каждого валидированного профиля: общий image 0.15.28, отдельные project/database/volume, только внутренняя сеть, API без опубликованного порта и локальные файлы секретов.
- Подключён существующий one-shot initializer control schema; API ожидает его успешного завершения. API и initializer сверяют DSN host/database со своей Compose-границей.
- Проверки: профили и E2 — 460 passed, 11 skipped на подтверждённом окружении 0.15.28 (11 отсутствующих DB DSN; исключены два теста с отсутствующим импортом); Compose config и Ruff прошли.
- Ограничения: манифест не запускался; PostgreSQL image требует утверждённый digest, БД/API и изоляция на VM113 не проверялись.

## 1.0.186 — 2026-11-26, Europe/Moscow

- Добавлен общий `Dockerfile.platform` на exact application 0.15.28 с allowlisted dispatcher для API, news, finance, recipes, media QA, MAX bridge/browser, artifact store и state store; build context исключает tests/data/private artifacts.
- Добавлен offline Compose image check без сети, томов, портов и секретов; dispatcher проверяет обе версии пакета.
- Проверки: profiles + E2 — 457 passed, 14 skipped; 8 shared-image/version tests passed; Compose `config --quiet` и Ruff.
- Ограничения: образ не собирался, VM113 не менялась; per-instance Compose, DB-backed isolation и runtime acceptance остаются открытыми.

## 1.0.185 — 2026-11-26, Europe/Moscow

- Добавлен repository-wide Dockerfile policy test: E1 устанавливает закреплённый wheel 0.15.28; каждый другой image проверяет module и distribution version до первого COPY.
- Проверки: полный profiles + E2 suite — 450 passed, 14 skipped на exact source/wheel 0.15.28; targeted policy suite 12 passed, Ruff clean.
- Ограничения: это статический build guard, Docker build и VM113 runtime не запускались; 14 тестов требуют PostgreSQL DSN.

## 1.0.184 — 2026-11-26, Europe/Moscow

- Все четыре E2 Dockerfile проверяют импортируемый модуль и distribution metadata приложения 0.15.28 до копирования role payload/runtime archive.
- Проверки: profiles + E2 на exact source/wheel 0.15.28 — 449 passed, 14 skipped; static guards/Ruff проверяются до commit.
- Ограничения: Docker daemon/build и VM113 acceptance недоступны; DB сценарии требуют отдельные PostgreSQL DSN, VM112 выключена.

## 1.0.183 — 2026-11-26, Europe/Moscow

- E2 verifier теперь требует подтверждённую attestation и равенство полного release tag commit и source commit, даже при `approved_for_execution=true`; Dockerfile проверяет lock до копирования runtime archive.
- Проверки: profiles + E2 на exact source/wheel 0.15.28 — 445 passed, 14 skipped; новые тесты provenance mismatch и порядка Dockerfile прошли.
- Ограничения: lock текущего llama runtime остаётся запрещённым, образ не собирался; 14 пропусков требуют выделенных PostgreSQL DSN, VM113/Compose runtime не менялись.

## 1.0.182 — 2026-11-26, Europe/Moscow

- Повторно выполнен полный локальный набор `profiles` + `deployment/e2` на точном исходном снимке и wheel приложения 0.15.28.
- Проверки: 443 passed, 14 skipped из-за отсутствующих отдельных PostgreSQL DSN; импортируемый модуль и distribution metadata подтверждены как 0.15.28.
- Ограничения: Docker build, VM113 runtime и DB-backed recovery не проверены; рабочие серверы не менялись, VM112 выключена, внешних отправок нет.

## 1.0.181 — 2026-11-26, Europe/Moscow

- Повторно выполнен E2 local recovery/verifier regression на exact source 0.15.28: Docker API proxy, daemon, boot, supervisor, llama verifier и model lock.
- Проверки: `33 passed`; Proxmox read-only SSH inventory отклонён, DB-backed tests не запускались.
- Ограничения: cleanup прежнего PostgreSQL fixture и VM113 runtime остаются непроверенными; VM112 выключена, отправок нет.

## 1.0.180 — 2026-11-26, Europe/Moscow

- Повторно проверен официальный llama.cpp b12776 CPU artifact: подписанный tag commit `e38ea71` не совпадает с provenance source commit `b671865c7bd44c8c2d4709b5f707bd55f7f612fd`; SHA-256 артефакта записан в E2 runbook, но не принят как runtime.
- Проверки: официальный GitHub release и SLSA attestation 72639188; локальный запуск не выполнялся.
- Ограничения: утверждённая CPU-сборка пока не найдена; архив и веса не скачивались, модельный inference открыт.

## 1.0.179 — 2026-11-26, Europe/Moscow

- Уточнена команда локального запуска E2 recovery fixture tests: helper и фикстуры берутся из утверждённого source/tests snapshot 0.15.28 через `PYTHONPATH` и `-p conftest`; три теста собраны и пропущены без отдельного `TEST_DATABASE_URL`.
- Проверки: точная isolated venv 0.15.28; collection и запуск трёх E2 тестов (`3 skipped` из-за отсутствия DSN).
- Ограничения: PostgreSQL/Docker recovery acceptance этим не подтверждён; VM113 и Compose runtime не запускались, внешних отправок нет.

## 1.0.178 — 2026-11-26, Europe/Moscow

- Проверка Dockerfile закрепляет base image/package 0.15.28 и запрещает старые версии для S23; подтверждены UID 10001 и штатный entrypoint.
- Проверки: 4 S23 entry tests passed, profiles + portable E2 443 passed/11 DB skips, Ruff clean.
- Ограничения: Docker build/runtime/VM113 не запускались.

## 1.0.177 — 2026-11-26, Europe/Moscow

- S23 Compose закрепляет UID 10001 и предварительно назначает owner named browser volume отдельным offline одноразовым контейнером с `CAP_CHOWN`; добавлен static contract test.
- Проверки: 8 focused tests, profiles + portable E2 442 passed/11 DB skips, Ruff и Compose config passed.
- Ограничения: Linux Docker build/volume init runtime и VM113 не запускались.

## 1.0.176 — 2026-11-26, Europe/Moscow

- Добавлен сквозной синтетический S21→S22→S23 scenario: caller mapping, contract HTTP relay, S23 authentication, C03 inspect/use/record и ровно один fake native call.
- Проверки: S22 suite 5 passed; profiles + portable E2 441 passed, 11 DB skips; Ruff clean.
- Ограничения: MAX/browser transport не вызывался, Docker/VM113 runtime не проверялись.

## 1.0.175 — 2026-11-26, Europe/Moscow

- Добавлен S23 runtime entrypoint, который закрепляет S23 caller в S03/S06, C05 asset bridge, проверку установленной версии 0.15.28 и EffectBound native handler; compose изолирован внутренними сетями и named browser volume.
- S22 и S23 закрывают contract clients через router shutdown handlers.
- Проверки: 34 focused tests, profiles + portable E2 440 passed/11 DB skips, Ruff clean, Compose static config passed.
- Ограничения: Docker image/VM113 не запускались; внешний egress к MAX не включён, runtime credentials и сессия отсутствуют.

## 1.0.174 — 2026-11-26, Europe/Moscow

- Зафиксирован локальный E1 regression на точном source snapshot/package 0.15.28 и причина пропуска DB fixture.
- Проверки: `pytest -p conftest deployment/e1` — 1 passed, 1 skipped; Compose config ранее прошёл.
- Ограничения: это не Docker/VM113 runtime acceptance.

## 1.0.173 — 2026-11-26, Europe/Moscow

- Записан актуальный local regression result для profiles + portable E2: 438 passed, 11 PostgreSQL DSN skips; указаны два исключённых integration теста и причина отсутствующего fixture import.
- Проверки: isolated exact-0.15.28 environment.
- Ограничения: нет локального Docker runtime acceptance для этих тестов; VM113 не менялась.

## 1.0.172 — 2026-11-26, Europe/Moscow

- В E2 runbook добавлен upstream кандидат llama.cpp b12777 с release commit, attested source commit и CPU bundle SHA; кандидат не закрепляется из-за расхождения provenance.
- Проверки: официальные GitHub release и SLSA attestation страницы, `git diff --check`.
- Ограничения: без скачивания, исполнения или model inference; VM113 не менялась.

## 1.0.171 — 2026-11-26, Europe/Moscow

- В `TECHNICAL_SPEC.md` записан новый source-level статус E1/S22→S23, contract validation, single-call/unknown semantics и непроверенные runtime-пункты.
- Проверки: сверка с source/reuse manifest и профильной регрессией `381 passed, 11 skipped`; `git diff --check`.
- Ограничения: обновление спецификации не означает сборку образа, VM113 deployment или MAX readback.

## 1.0.170 — 2026-11-26, Europe/Moscow

- Добавлен S22 contract-bound relay в S23 с проверкой токена по SHA-256, фиксированными caller ingress/endpoint, проверкой schema и одноразовым POST; unknown результат не повторяется. Добавлены isolated Dockerfile и Compose без публикации host port.
- `ReceptHTTPClient` получил поддержку `external` POST как effect который может быть выполнен: schema проверки сохраняются, HTTP/network uncertainty классифицируется как unknown.
- Проверки: S22 + Recept client `12 passed` на отдельном окружении source/package 0.15.28; Ruff clean; Compose config --quiet и YAML structure passed.
- Ограничения: синтетический транспорт; сборка контейнера/VM113/реальная сеть не проверены. Отправок нет, рабочие серверы не менялись, VM112 оставлена выключенной.

## 1.0.169 — 2026-11-26, Europe/Moscow

- E1 build теперь проверяет в Dockerfile конкретный SHA-256 wheel 0.15.28 до offline/no-deps installation; локальный `SHA256SUMS` не может подменить ожидаемый пакет. Добавлен статический wheel-pin contract test; README обновлён.
- Проверки: локальный wheel SHA совпал с pin; E1 contract test `1 passed`, Ruff clean, статический Compose config passed.
- Ограничения: Docker build и VM113 rebuild не проводились; рабочие серверы и VM112 не тронуты.

## 1.0.168 — 2026-11-26, Europe/Moscow

- Полная профильная регрессия и E2 suite повторены на отдельном venv с editable snapshot 0.15.28; import/module metadata сверены с `0.15.28`.
- Результаты: profiles `377 passed, 11 skipped`; E2 `57 passed, 3 skipped`; полный Ruff profiles/E1/E2 clean. Python 3.12.0, pytest 9.2.0, Ruff 0.17.6.
- Ограничения: пропуски требуют отдельных тестовых PostgreSQL DSN; Docker Desktop Engine отсутствует, VM113 runtime не запускался. Рабочие серверы не менялись, VM112 выключена.

## 1.0.167 — 2026-11-26, Europe/Moscow

- Удалён неиспользуемый import из E7 media QA runner; обновлён source SHA в machine reuse manifest.
- Проверки: полный Ruff profiles/E1/E2 clean; media QA + candidate gate — 15 passed в isolated env из exact source 0.15.28.
- Ограничения: runtime Docker/video backend не запускались; VM112 и рабочие серверы не менялись, отправок нет.

## 1.0.166 — 2026-11-26, Europe/Moscow

- E1 deployment runbook переведён на immutable digest ранее проверенного exact-0.15.28 runtime image; команды больше не предлагают старый 0.15.22 mobile image как build base или fallback.
- Проверки: `git diff --check`; активные строки E1 README сверены на старый base tag.
- Ограничения: фактическое наличие digest на VM113 повторно не проверялось; шаг требует `docker image inspect` и прекращается без него. Runtime не менялся.

## 1.0.165 — 2026-11-26, Europe/Moscow

- E6 staged importer ужесточен: принимает только `historical`; актуальные/задержанные/закрывающие котировки отклоняются, пока отсутствуют одобренный provider adapter и подтверждённое извлечение source payload. Тем самым пакет не может создать текущую финансовую котировку из непроверенного hash/rights assertion.
- Проверки на pinned 0.15.28: finance suite — 28 passed, 1 PostgreSQL skip; py_compile прошёл. Machine manifest обновлён.
- Ограничения: разрешённые providers и PostgreSQL/Compose runtime не приняты; никаких внешних отправок или изменений рабочих серверов.

## 1.0.164 — 2026-11-26, Europe/Moscow

- E7: существующие image-byte verifier и pinned video QA обёрнуты в one-shot `media_qa_runner.py`, image/container files основаны на 0.15.28. Вход читается с read-only mount с byte limits; сеть отключена; receipt открывается эксклюзивно и всегда `publishable=false`.
- Проверки: runner/image synthetic suite — 14 passed; py_compile и статическая Compose-конфигурация прошли. Source/test hashes записаны в machine reuse manifest.
- Ограничения: видео-FFmpeg suite не запущена на локальном Windows из-за отсутствующего `imageio_ffmpeg`; Docker build/runtime, разрешённые изображения, генератор, права и визуальная релевантность не приняты. Этап E7 остаётся открытым; VM112 и рабочие серверы не менялись, отправок нет.

## 1.0.163 — 2026-11-26, Europe/Moscow

- E6: добавлены `finance_batch.py`, one-shot `finance_ingest_runner.py`, exact-0.15.28 Dockerfile и отдельная Compose роль для записи owner-staged пакета в существующую `editorial_finance` schema. Проверяются canonical SHA-256, bounded input/count, instance scope, aware time/TTL, exact fact shape и duplicate IDs; DB store переиспользуется без нового persistence-кода.
- Проверки: finance batch/facts/store/bulletin suite — 27 passed, 1 skipped без отдельного PostgreSQL DSN; py_compile и `docker compose config --quiet` прошли. Source and test hashes added to machine manifest.
- Ограничения: полная профильная suite на этом Windows Python не собрала 25 модулей из-за отсутствующих jsonschema/fastapi/feedparser/cryptography; focused E6 suite прошёл. Ruff отсутствует. Importer ещё не собран/запущен на VM113; источник, rights proof, extraction correctness и PostgreSQL runtime требуют отдельного acceptance. CBR не включён до commercial/rights review. VM112 выключена, рабочих серверов и отправок не касались.

## 1.0.162 — 2026-11-26, Europe/Moscow

- Повторно запущен закреплённый Node contract suite: 186 passed, 0 failures, 8 suites; вывод подтвердил 0 Docker calls и 0 runtime mutations. Это покрывает Postiz provider/BFF/CAS и owner portal contracts.
- Ограничения: тесты используют mocks и не подтверждают живой Postiz UI, Compose или VM113 runtime. VM112 выключена; внешних отправок нет.

## 1.0.161 — 2026-11-26, Europe/Moscow

- Синхронизированы E1/E2 reuse manifests с текущими source/test SHA; JSON-манифест покрывает API/worker fixture, model peer hardening и recovery diagnostics, 27 E1/E2 reference hashes проверены без расхождений.
- Проверки: source/tests snapshot 0.15.28; 423 passed, 14 PostgreSQL skips; Ruff clean для profiles/E1/E2; JSON/hash audit и diff check прошли.
- Ограничения: VM113 recovery DB fixture остаётся failed с непроверенной очисткой; local Docker daemon недоступен. VM112 выключена, реальных отправок нет.

## 1.0.160 — 2026-11-26, Europe/Moscow

- Полный E2 unit/regression suite с pinned 0.15.28 source/tests и тем же `-p conftest`, что в fixture: 57 passed, 3 PostgreSQL tests skipped без отдельного DSN. Combined profiles + E2: 423 passed, 14 skipped.
- Ограничения: локальные unit checks не доказывают VM113 Docker runtime; предыдущая VM113 PostgreSQL recovery fixture завершилась `AgentError`, независимый cleanup check ещё не выполнен. VM112 выключена, отправок нет.

## 1.0.159 — 2026-11-26, Europe/Moscow

- E2 model peer probe закреплён на двух внутренних DNS именах, порту 8083 и разрешённых путях; `httpx` отключает ambient proxy и redirects, потоковый ответ ограничен 64 KiB. Unit coverage проверяет redirect, malformed URL и oversized response.
- Проверки на pinned 0.15.28: combined profiles + `test_model_network_adapters`, model locks и recovery daemon — 395 passed, 11 PostgreSQL skipped; Ruff для profiles/E1/E2 чистый, py_compile прошёл.
- Ограничения: VM113 Docker probe после обновления не запускался; прежняя recovery DB fixture остаётся failed с непроверенным состоянием cleanup. VM112 выключена, реальных отправок нет.

## 1.0.158 — 2026-11-26, Europe/Moscow

- E0 повторно сверён: 873 snapshot hashes совпали с baseline; wheel metadata — 0.15.28, 212 RECORD entries без ошибок. E1 integration/Postiz и E2 model/supervisor Compose прошли статический `docker compose config --quiet` с синтетическим env; profile suite — 366 passed, 11 PostgreSQL skips.
- Ограничения: это локальный статический анализ, Docker daemon не запущен; VM113 recovery failure и состояние его cleanup ещё не проверены повторно. VM112 выключена, реальных отправок нет.

## 1.0.157 — 2026-11-26, Europe/Moscow

- Повторная профильная регрессия на исходном снимке пакета 0.15.28: 366 passed, 11 PostgreSQL tests skipped без изолированных DSN, 1 Starlette warning.
- Ограничения: это локальная проверка, не Docker/VM113 acceptance. E2 VM113 recovery fixture остаётся failed с `AgentError`, состояние очистки не перечитано независимо; повторного запуска не было. VM112 выключена, отправок нет.

## 1.0.156 — 2026-11-26, Europe/Moscow

- Recovery daemon журналирует только валидированный `AgentError.code`, сохраняя редактирование исключений; добавлен тест допустимого кода.
- Проверки: daemon unit suite на источниках 0.15.28 — 4 passed; Ruff и py_compile прошли. Предыдущий VM113 PostgreSQL recovery fixture завершился `AgentError` до выполнения pass; из-за отсутствия в рабочей копии локального Proxmox API credential файл не запускался повторно, его очистка требует read-only проверки при восстановлении авторизованного доступа. Только пакет 0.15.28, без внешних отправок; VM112 выключена.

## 1.0.155 — 2026-11-26, Europe/Moscow

- VM113 Docker acceptance: read-only inventory verified Docker 29.9.0, 12 GiB RAM, dedicated 50 GiB volume mounted with 47 GiB free; VM112 remained stopped. Exact installed wheel metadata and module are 0.15.28. Current S23/C03/C05 source and contract bundle ran in a disposable `--network none`, read-only container: 49 passed, 0 failed/skipped.
- Post-run check: 0 running Docker containers; redacted runtime receipt remains ignored under `data/platform-e0/evidence/`; `git diff --check` passed.
- Limits: no full Compose/PostgreSQL or MAX external readback; Qwen/Ministral/Hy-MT inference and rest of E2 remain open.

## 1.0.154 — 2026-11-26, Europe/Moscow

- E1/S23: recipes-v1 1.3.1 добавляет S23 read-only `state.inspect_binding`; S04 остаётся единственным binder. `S03PreclickGuard` перед native click сверяет binding/fence, consumed effect и expiry. E2 local supervisor/proxy/model-lock suite: 43 passed, 3 PostgreSQL tests skipped без отдельного `TEST_DATABASE_URL`, тесты используют точный source/tests snapshot 0.15.28. README фиксирует, что attestation CPU llama.cpp b12711/b12758 подтверждает digest, но source commit не совпадает с commit подписанного release tag; кандидаты не исполнялись.
- Проверки: profiles suite — 366 passed, 11 DB skipped; E2 suite — 43 passed, 3 DB skipped; recipe/platform contract checks, Ruff, py_compile, manifest source SHA и diff check прошли.
- Ограничения: Docker Engine недоступен, новая VM113/container/DB/crash/model inference acceptance не выполнена; VM112 оставлена выключенной, транспорт синтетический, реальных отправок и изменений рабочих серверов нет.

## 1.0.153 — 2026-11-26, Europe/Moscow

- S23 проверяет UTC expiry lease и permit до C03 запроса и повторно непосредственно перед native callback; истечение между проверками блокирует callback и сохраняет effect как unknown.
- Проверки: полный profiles suite — 358 passed, 11 PostgreSQL skipped, с явным PYTHONPATH исходников 0.15.28; Ruff и py_compile прошли.
- Ограничения: нативный BrowserMax callback и контейнерный/runtime relay не подключены; тесты используют синтетический transport.


## 1.0.152 — 2026-11-26, Europe/Moscow

- Добавлен contract-bound FastAPI ingress S23 `/v1/max-browser/send`, S22 credential gate, body limit, C11 snapshot hash/target check, C03 inspect/use/record adapter и обязательный pre-click guard callback.
- Проверки: полный profiles suite — 356 passed, 11 PostgreSQL skipped; запуск с PYTHONPATH точного source 0.15.28; Ruff и py_compile прошли.
- Ограничения: реальный S22 credential provisioning, 0.15.28 BrowserMax/native adapter и Docker/VM113 runtime не подключены; все send callbacks synthetic.


## 1.0.151 — 2026-11-26, Europe/Moscow

- S23 executor добавил предварительный `state.inspect_effect` и cross-check prepared effect, permit, grant binding и fence до use/callback.
- Проверки: полный profiles suite — 350 passed, 11 PostgreSQL skipped; Ruff и py_compile прошли.
- Ограничения: handler `max_browser.send` и S22 relay остаются не подключены; VM113/DB acceptance отсутствуют.


## 1.0.150 — 2026-11-26, Europe/Moscow

- S23 execution helper теперь сначала читает exact effect view из S03 и сверяет permit, resource fence и grant binding; только prepared match допускается к consume.
- Проверки: полный profiles suite — 350 passed, 11 PostgreSQL skipped; Ruff и py_compile прошли.
- Ограничения: helper пока не подключён к обработчику `max_browser.send`/S22; VM113 и PostgreSQL acceptance не выполнены.


## 1.0.149 — 2026-11-26, Europe/Moscow

- Разделены роли выдачи и исполнения C03 permit: S21 получает permit из exact active claim, S23 остаётся отдельным consume/callback/record executor.
- Проверки: полный profiles suite — 348 passed, 11 PostgreSQL skipped; включая ReceptHTTPClient для S21/S23 и их разные разрешённые операции.
- Ограничения: helper ещё не подключён к S21→S22→S23 runtime relay; VM113/DB acceptance отсутствует, внешних действий не было.


## 1.0.148 — 2026-11-26, Europe/Moscow

- EffectExecutor сверяет permit и аргументы шага с точной записью effect_plan до обращения к S03; добавлен mismatch test.
- Проверки: выделенный contract test — 8 passed; Ruff прошёл.
- Ограничения: передача permit через S04 и runtime/DB-приёмка остаются открытыми; внешних действий не выполнялось.


## 1.0.147 — 2026-11-26, Europe/Moscow

- Добавлен `EffectExecutor` и синтетический HTTP contract test для последовательности `use_effect → one callback → record_effect`, включая unknown/spent stop rules.
- Проверки: 344 profiles tests passed, 11 isolated PostgreSQL tests skipped; Ruff и py_compile прошли.
- Ограничения: helper пока не подключён к S04 active claim; live DB/VM113 acceptance отсутствует.

## 1.0.146 — 2026-11-26, Europe/Moscow

- Reuse manifest содержит SHA-256 текущих S03 effect source/tests/schema и активных contract package файлов; исторические VM113 12/18 results отделены от локального source 18/18.
- Проверки: JSON parse и полные проверки branch подтверждены.
- Ограничения: database/runtime acceptance и S02/S04 effect wiring не выполнены.

## 1.0.145 — 2026-11-26, Europe/Moscow

- Исправлена недостоверная фраза о VM113 SSH: адрес `.45` относится к VM112. VM113 доступна только через Proxmox/QGA; authenticated read-only query отклонён shell guard, Docker daemon отсутствует.
- Ограничения: VM113 текущее состояние не проверено в этой сессии; прежний успешный evidence сохраняется как исторический.

## 1.0.144 — 2026-11-26, Europe/Moscow

- TECHNICAL_SPEC уточнён по E4: `news_poll_worker` подключён к NEWS store через legacy adapter и атомарный cursor/poll/candidate commit; отсутствует DB/runtime acceptance.
- Проверки: полный профильный suite ранее завершился 337 passed, 11 PostgreSQL skips.
- Ограничения: изолированный DSN и VM113/Docker runtime недоступны.

## 1.0.143 — 2026-11-26, Europe/Moscow

- Полный локальный regression run для `profiles`: 337 passed, 11 skipped. Все skips требуют isolated PostgreSQL DSN для finance, news, control registry или trend store.
- Ограничения: проверки не являются PostgreSQL/Docker/VM113 acceptance и не подтверждают release/soak. Реальных отправок не было.

## 1.0.142 — 2026-11-26, Europe/Moscow

- E5/S03: добавлены `record_effect` и `reconcile_effect`; локальный API
  dispatcher/source охватывает полный набор из 18 C03 операций. Результаты требуют
  точного executor/effect tuple и подписанных asset pins; повторные IDs требуют
  идентичного тела, устаревшие результаты сохраняются без state transition.
- Проверки: 29 profile tests, Ruff, py_compile, package check 1.3.0 и архивный
  package check 1.2.0 прошли.
- Ограничения: БД v4 не запускалась; Docker и VM113 недоступны. Остались
  producer/relay/job-api wiring, PostgreSQL crash/concurrency acceptance и rollout.

## 1.0.141 — 2026-11-26, Europe/Moscow

- E5/S03: `inspect_job_effects` фиксирует effect ledger scope по parent job,
  operation и input hash; HMAC cursor закрепляет watermark сканирования и offset.
  Реализован HTTP dispatch, покрыты paging, scope mismatch и cursor tampering.
- Проверки: 10 S03 unit tests, Ruff, py_compile и `git diff --check` прошли.
- Ограничения: две effect операции и producer/relay/job-api wiring незавершены;
  Docker/VM113/PostgreSQL acceptance недоступна, runtime не менялся.

## 1.0.140 — 2026-11-26, Europe/Moscow

- Добавлен аддитивный strict contract `recipes-v1` 1.3.0 с `effect_plan` в
  `TaskEnvelope` и parent hash; неизменённый пакет 1.2.0 архивирован. Обновлены
  проверки digest/schema, manifest и реестр contract revisions.
- Проверки: оба package checker прошли; 26 профильных тестов, Ruff, py_compile и `git diff --check` прошли. Docker daemon и VM113 в этой сессии недоступны.
- Ограничения: PostgreSQL/VM113 acceptance, producer/relay/job-api wiring и
  deployment schema v4 не завершены; реальных отправок не было.

## 1.0.139 — 2026-11-26, Europe/Moscow

- E5/S03 source implementation: schema v4 durable effect allowance/events and
  contract-gated begin/use/inspect paths; per-resource fencing, stable HMAC
  permit, one-time concurrent consume, hashed permit storage, audit redaction and
  append-only ledger triggers.
- Проверки: 9 focused unit tests, Ruff, py_compile, Compose YAML и pinned contract
  checker прошли. VM113/PostgreSQL acceptance не проводилась.
- Ограничения: текущий strict contract 1.2.0 не содержит effect_plan; обычные
  tasks не получают permit до contract/producer/relay/job-api extension. VM113
  runtime остаётся schema v3/12 of 18; C03 write fencing, три effect операции,
  S04/C04 and restore незавершены. Synthetic only, no sends.

## 1.0.138 — 2026-11-26, Europe/Moscow

- E0: повторный аудит закреплённого 0.15.28 snapshot: 873 source hashes совпали,
  wheel metadata и package version — 0.15.28, 212 wheel RECORD entries валидны;
  26 synthetic collector tests прошли. Соседнее dirty дерево не изменялось.
- Ограничение: шесть статических UI-файлов source и установленный RECORD
  расходятся при LF-сверке; установленные файлы RECORD-valid, в текущей работе
  они не переиспользуются. Это не runtime/production acceptance.

## 1.0.137 — 2026-11-26, Europe/Moscow

- E5/S03: claim lifecycle endpoints и PostgreSQL v3 migration; monotonic fencing,
  сериализация конкурирующих ресурсов/queue epochs, lease renewal, revocation
  barrier и 10 append-only synthetic events подтверждены на VM113.
- Проверки: 6 S03 unit tests, Ruff, py_compile, YAML; VM113 exact-0.15.28 image
  `sha256:4e2b12d8a755ed7f7689ccda4a81d824f85532f70c11f0205aebd4c30c228be8`;
  migration v3 and claims smoke passed, test containers stopped.
- Ограничения: 12/18 C03 operations; шесть effect operations, commit-bound grant
  validation, S04/C04 workflow и restore остаются открытыми. Синтетика, no sends;
  VM112 выключена, рабочие host-службы не менялись.
- Полный `scripts/check.py` пропущен, поскольку текущие исходники checkout —
  0.15.18; запуск противоречил бы требованию использовать только 0.15.28.
  Использованы focused S03 проверки и Docker acceptance на exact 0.15.28;
  общая suite для исходников 0.15.28 остаётся непроверенной.

## 1.0.136 — 2026-11-26, Europe/Moscow

- E5/S03: smoke расширен synthetic outbox событием и проверкой S02 ack,
  exact replay, конфликтующего input и запрета S01. VM113 подтвердил
  PostgreSQL-backed CAS/audit/ack и liveness; S03 image ID
  `sha256:9ae6f457e3f9e26cfe685a1a4b7a6eca19f22640298e72bbee7abd2a3ff80863`.
- Проверки: 5 S03 unit tests, Ruff, py_compile, smoke YAML; VM113 exact
  0.15.28 build/runtime, HTTP smoke, readiness 503 incomplete. Контейнеры остановлены.
- Ограничения: 8/18 операций; claims/effects/C04/S04/restore отсутствуют.
  Runtime secrets требуют владельца UID 10001 и ограниченных прав. Только synthetic;
  VM112 выключена, рабочие сервисы не менялись.

## 1.0.135 — 2026-11-26, Europe/Moscow

- E5/S03: открыт контрактный endpoint `state.ack_outbox` для S02; запрос
  проверяет точные event/idempotency/job/input значения, повтор остаётся
  идемпотентным.
- Проверки: HTTP auth test подтверждает S02 success и S01 403; S03 unit suite,
  Ruff, py_compile и diff checks.
- Ограничения: VM113/PostgreSQL acceptance этого endpoint ещё не выполнена;
  полный C03 и readiness остаются incomplete. Только synthetic данные, без
  реальных отправок, VM112 выключена.

## 1.0.134 — 2026-11-26, Europe/Moscow

- E5/S03+S05: исправлен bootstrap паролей DB-ролей через временный SQL в tmpfs;
  healthcheck подтверждает login и установленный password verifier. На новом
  VM113 volume проверена отдельная S03 password authentication.
- Добавлен экспериментальный PostgreSQL state-store API/schema/migration и
  exact-0.15.28 Compose image. VM113 smoke подтвердил CAS (один победитель из
  двух), idempotent replay, read/inspect/audit; образ
  `sha256:396124fe4188115e1100cab0415dc875ded57b2057ccf8cdb832a59a33516359`.
- Проверки: 4 unit tests, Ruff, py_compile, Compose/YAML/shell syntax; VM113
  migration и реальный HTTP smoke прошли. Тестовые контейнеры остановлены, данные
  сохранены.
- Ограничения: readiness `S03_INCOMPLETE` (7/18 operations); claims/fencing,
  полная transition matrix, C14, C04 receipt acknowledgement, S04 и
  backup/restore не готовы. Только synthetic data, реальных отправок нет;
  VM112 выключена, production не менялся.

## 1.0.133 — 2026-11-26, Europe/Moscow

- E5/S05: PostgreSQL 16.15 проверен на VM113 в отдельном Compose проекте и
  volume. После выявленной и исправленной capability-ошибки новый контейнер
  прошёл readiness; роли получили раздельные schema ownership без cross-schema
  USAGE; сеть internal, порт не опубликован; synthetic row пережила restart.
- Проверки: VM113 `docker compose config`, ready health, SQL ACL probes,
  `docker inspect` network/ports и restart-persistence probe; контейнер остановлен.
- Ограничения: не проверялись crash/restore, миграции, backup и прикладные
  C03/C04 CAS/fencing. Неудачный первый volume/logs сохранён. VM112 выключена.

## 1.0.132 — 2026-11-26, Europe/Moscow

- E5/S05: VM113 выявила недостаточные Linux capabilities для инициализации
  PostgreSQL named volume при `cap_drop: ALL`. Неудачный контейнер остановлен,
  volume/logs сохранены; добавлены минимальные capabilities для повторной
  проверки на отдельной свежей тестовой БД.
- Проверки: Compose config проходит; сам первый startup выявил restart loop.
- Ограничения: ACL/startup после исправления и C03/C04 остаются непроверенными.
  VM112 выключена, рабочие службы и отправки не затронуты.

## 1.0.131 — 2026-11-26, Europe/Moscow

- E5/S05: ограничены ресурсы PostgreSQL контейнера (768 MiB, 1 CPU, 128 PIDs).
- Проверки: YAML и статические условия конфигурации проходят.
- Ограничения: запуск на VM113 и реальные DB acceptance ещё впереди; рабочие
  серверы не менялись, отправок нет, VM112 выключена.

## 1.0.130 — 2026-11-26, Europe/Moscow

- E5/S05: добавлена изолированная Compose-конфигурация PostgreSQL для будущих
  C03/C04 с отдельным volume, внутренней сетью, secret-файлами и раздельными
  ролями/схемами `s03`/`s04`.
- Проверки: YAML разобран PyYAML; `git diff --check` пройден.
- Ограничения: VM113 startup и PostgreSQL ACL пока не проверялись; S03/S04 API,
  миграции, CAS/fencing, backup/restore и восстановление остаются незавершёнными.
  Инициализация рассчитана на новую изолированную БД; публикаций нет, VM112 не
  включалась, рабочие серверы не менялись.

## 1.0.129 — 2026-11-26, Europe/Moscow

- E5/C05: rebuilt the corrected S06 image on VM113 from exact 0.15.28 base.
  Actual S08 `ReceptHTTPClient`/`C05RecipeRulesAdapter` completed a synthetic
  HTTP upload, finalize, Ed25519 pin, readback SHA check and idempotent repeat.
  Image ID: `sha256:7e1268866a9f5f0916a618012a138438997515554eb2485813724f971bbec2de`.
- Checks: bounded `--network=none` rebuild repeated with same ID; internal-only
  cross-container smoke passed. VM112 stopped, five host services remained
  active, no active test container and no external send.
- Limits: this is not a complete C04 job or C03/S04 workflow. Static hash
  credentials are test-only; C14 identity, object backend, retention/restore,
  PostgreSQL runtime and S03/S04 remain open.

## 1.0.128 — 2026-11-26, Europe/Moscow

- E5/C05: added a runnable S06 Artifact Store boundary on the exact 0.15.28
  base, strict contract-bound role/operation auth, credential hash allowlist,
  Ed25519 pins, health checks and isolated Compose/build artifacts. Added
  cross-container S08→S06 C05 smoke tooling.
- VM113 S06 inspection found the contract requires UTC `Z`, while the store
  emitted `+00:00`. The unknown begin result was reconciled using inspect-upload:
  one staging operation at offset 0 and no finalized asset. Evidence volume is
  retained; timestamp formatting and contract tests were fixed.
- Checks: 23 focused C05/S06 tests passed; Ruff and diff checks passed. A
  preliminary exact-base image built, but final post-fix HTTP acceptance is open.
- Limits: rebuild and repeat upload/finalize/pin/read/idempotency smoke remain;
  C14 identity issuance, object storage, retention authorization/restore and
  S03/S04 runtime are not implemented. No external sends; VM112 remains stopped.

## 1.0.127 — 2026-11-26, Europe/Moscow

- E5: repeated the read-only VM113 inventory through Proxmox/QGA. VM112 is
  stopped, VM113 is running, no Docker containers are active, and separate
  S03/S04/S06 service images are absent; documented the resulting integration
  prerequisite.
- Checks: VM list/status, Docker container/image inventory and disk space.
  No container/service/VM changes and no external sends.
- Limits: real C03/C04/S06 acceptance remains open; service entrypoints must be
  built from the pinned 0.15.28 base.

## 1.0.126 — 2026-11-26, Europe/Moscow

- E5/S08: built the normalizer image on VM113 on the pinned 0.15.28 base.
  Added repeatable build and offline smoke scripts plus resource/provenance notes.
  Image ID: `sha256:e771a320e23aa72fb15340280556d78a89e3dd9e29efdb95b7278a86def81a5f`.
- Checks: package gate and C07/C05 synthetic smoke passed in the bounded
  no-network container; repeat build retained the image ID; shell syntax, Ruff
  and diff check passed.
- Limits: full C03/C04/S06/PostgreSQL and Compose acceptance remain open. VM112
  was verified stopped; VM113 host services were left active; no external sends.

## 1.0.125 — 2026-11-26, Europe/Moscow

- E5/A09: added a synthetic S08/C03/C04 path for `target_servings`. It proves
  the exact request is bound to the claim, C03 stores the target and one next
  recipe revision, and C04 completes the same job.
- Checks: `test_recipe_normalizer_worker.py` — 5 passed.
- Limits: this synthetic orchestration test is not Docker, VM113 or PostgreSQL
  acceptance; no live sends or server changes.

## 1.0.124 — 2026-11-26, Europe/Moscow

- E5/A09: optional `target_servings` is now part of the existing C07 normalize
  payload. S08 composes portion scaling and unit normalization into one next
  revision and conversion map; editor-required returns the unchanged source
  revision and no partial recipe.
- Checks: profiles suite 321 passed / 11 skipped without isolated DB DSNs;
  Ruff, recipes-v1 package checker and diff check passed.
- Limits: Docker daemon unavailable; no VM113/runtime or isolated DB acceptance.
  No live sends or working-server changes.

## 1.0.123 — 2026-11-26, Europe/Moscow

- E5/A09: added pure `RecipePortionScale/v1` over the pinned C02 Recipe model.
  It scales servings and structured ingredient quantities with Decimal, records
  exact ratio evidence, preserves units/steps and fails closed on lexical-only
  quantities. The module is added to the exact 0.15.28 normalizer image.
- Checks: portion-scale 12 passed; focused C07/C05/packaging 35 passed; profiles
  suite 319 passed / 11 PostgreSQL skipped; Ruff, recipes-v1 package, platform
  contracts and diff check passed.
- Limits: no C04 task dispatch yet, no density corpus, Docker or VM113 runtime.

## 1.0.122 — 2026-11-26, Europe/Moscow

- E4/A08: NEWS schema v5 durably records the exact requested text use; added
  explicit hash-guarded v4→v5 migration, leaving historical use as `NULL`.
  Added rollback-only PostgreSQL acceptance for permitted summary and denied
  full translation.
- Checks: focused NEWS gate/store — 31 passed, 6 PostgreSQL skipped; profiles
  suite — 307 passed, 11 PostgreSQL skipped; Ruff, platform contracts, pinned
  source hashes and diff check passed. A08 DB acceptance remains skipped.
- Limits: no isolated NEWS PostgreSQL DSN; live DB/runtime not accepted.

## 1.0.121 — 2026-11-26, Europe/Moscow

- E4/A08: rights gate сохраняет запрошенный текстовый use и сверяет его с
  конкретным разрешением источника. `summary` больше не подразумевает право на
  full translation/repost; для аудита формат операции входит в gate verdict.
- Checks: NEWS gate/pipeline — 28 passed; profiles suite — 306 passed, 10
  PostgreSQL tests skipped без изолированных DSN; Ruff passed.
- Limits: live права и runtime integration не подтверждены.

## 1.0.120 — 2026-11-26, Europe/Moscow

- E4/A08: added opt-in exact license terms pinning and fail-closed NEWS poll
  revalidation through the pinned 0.15.28 SafeHTTP adapter. Terms response gets
  a durable C05 receipt; mismatch/unavailable/redirect leaves cursor unchanged.
- Checks: focused tests 45 passed; profiles suite 299 passed / 10 skipped for
  missing isolated PostgreSQL DSNs; Ruff passed; pinned source/reuse hashes pass.
- Limits: no live license fetch, DB, Docker or VM113 acceptance. No sends.

## 1.0.119 — 2026-11-26, Europe/Moscow

- E4/A07: added isolated PostgreSQL acceptance for three-source clustering,
  independent publisher counts, linked exact-identity updates and stale gate;
  corrected the PostgreSQL candidate fixture's missing language field.
- Checks: profiles suite — 291 passed, 10 PostgreSQL cases skipped without
  isolated DSNs; Ruff, contract and diff checks passed.
- Limits: A07 database acceptance remains unrun because
  `EDITORIAL_NEWS_TEST_DSN` is not configured; synthetic tests only.

## 1.0.118 — 2026-11-26, Europe/Moscow

- E3: Postiz owner page now manages paused/manual instances, exact revisions,
  poll-only activation and unique MAX/Telegram target bindings through the
  existing owner-authenticated BFF. Added a strict isolated Docker API overlay
  and secret-file control DSN; the runtime package guard requires 0.15.28.
- Checks: Postiz contract suite 101 passed; strict TypeScript passed; profiles
  suite 291 passed / 9 PostgreSQL cases skipped without isolated DSNs; Ruff,
  platform contracts, reuse hashes, Compose config and diff check passed.
- Limits: no image rebuild, Docker/VM113 runtime, PostgreSQL acceptance or live
  browser check. No sending endpoints or real sends were added.

## 1.0.117 — 2026-11-26, Europe/Moscow

- E4/A06: worker tests cover 429 Retry-After/backoff, blocking a redirect to a
  private address before its second request, and retaining both raw pages when
  page two is malformed; parse failure does not advance the cursor.
- Checks: profiles suite — 288 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, contracts, reuse hashes and diff check passed.
- Limits: synthetic HTTP/fake DB; no PostgreSQL acceptance or VM113 runtime.

## 1.0.116 — 2026-11-26, Europe/Moscow

- E4/A06: C05 receipt всех страниц JSON pagination фиксируются вместе с NEWS
  batch; в failure пути ранее полученные страницы сохраняются без изменения
  cursor. Добавлены двухстраничный exact-0.15.28 и 429 Retry-After synthetic tests.
- Checks: profiles suite — 286 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, platform contracts и manifest hashes прошли.
- Limits: DB acceptance использует fake boundary; PostgreSQL, Docker build и
  VM113 runtime не подтверждены.

## 1.0.115 — 2026-11-26, Europe/Moscow

- E4/A06: poll worker включает `poll_lag_seconds` в результаты всех исходов,
  runner публикует только структурированные статусы/отставание в stdout; без
  текста источника, URL, секретов или publish transport.
- Checks: profiles suite — 284 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, platform contract checker, ingestion hashes и diff check прошли.
- Limits: только container log, без UI/metrics; Docker runtime/VM113 и DB
  acceptance не проверены.

## 1.0.114 — 2026-11-26, Europe/Moscow

- E4 correction: parse/normalization failure now writes its C05 raw receipt and
  immutable poll failure event in one NEWS transaction without touching the
  source cursor. The prior adapter path could increment cursor revision while
  retaining the old cursor value; a regression test now guards this boundary.
- E4: added a paused-safe persistent runner, exact-version worker image and
  isolated Compose service with DSN secrets, read-only root, non-root UID and
  dedicated persistent raw-asset volume. The runner only reads activation and
  polls sources; it has no publication transport.
- Checks: profiles suite — 284 passed, 9 skipped without isolated PostgreSQL
  DSNs; Ruff, platform contracts and reuse-manifest hashes passed. Synthetic only.
- Limits: Docker build, PostgreSQL-backed transaction and VM113 runtime remain
  unverified; the external network must be verified internal by deployment.

## 1.0.113 — 2026-11-26, Europe/Moscow

- E4: добавлен одноразовый NEWS poll worker: проверяет закреплённую активацию
  и ревизию профиля, берёт per-source advisory lock, вызывает collector только
  через 0.15.28 adapter, хранит сырой ответ в C05 и атомарно записывает
  кандидатов/курсор/poll state. Добавлены safe failure/backoff и 304 handling;
  результат 304 не коммитится после смены активации.
- Checks: profiles suite — 276 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff прошёл. Synthetic HTTP/DB/C05 фейки; внешних запросов и отправок нет.
- Limits: worker пока не оформлен постоянным контейнером/планировщиком; DB
  acceptance и запуск на VM113 не подтверждены.

## 1.0.112 — 2026-11-26, Europe/Moscow

- E3: control registry schema v2 добавляет CAS/idempotent poll-only activation,
  immutable command history и explicit v1→v2 migration с проверкой прежнего DDL
  digest. Owner API получил GET/PUT status/activation; профиль нельзя менять,
  пока polling не поставлен на паузу.
- Checks: profiles suite — 270 passed, 9 skipped без изолированных PostgreSQL
  DSN; Ruff, platform contract checker, JSON manifest и `git diff --check` прошли.
- Limits: миграция/API не проверены на PostgreSQL; локальный Docker daemon
  недоступен; worker/UI/VM113 runtime остаются открытыми.

## 1.0.111 — 2026-11-26, Europe/Moscow

- E3: добавлен pure source-poll activation planner, связывающий выбор источника
  с exact paused profile revision, actor, command ID, rights и hash source config;
  план даёт только capability `fetch_sources` и не выполняет I/O.
- Checks: `test_profile_activation.py` — 12 passed; Ruff прошёл; hash источников
  добавлен в reuse manifest.
- Limits: durable activation journal/API и worker wiring ещё не подключены.

## 1.0.110 — 2026-11-26, Europe/Moscow

- E1/E3/E5: profile API и recipe worker образы теперь завершают сборку с ошибкой,
  если импортируемый пакет или wheel metadata не равны строго 0.15.28.
- Checks: `test_recipe_normalizer_container.py` — 4 passed; Ruff и `git diff --check` прошли; reuse manifest JSON разобран, новые SHA записаны.
- Limits: Docker build/runtime на VM113 в этом наборе изменений не запускались.

## 1.0.109 — 2026-11-26, Europe/Moscow

- E4: C05-verified RSS/Atom metadata adapter recovers `updated_at` omitted by
  exact 0.15.28 collector Item; transient raw capture is cleared for each response,
  including 304, and reuse-manifest hashes/tests were refreshed.
- Checks: profiles suite — 255 passed, 8 skipped without isolated PostgreSQL
  DSNs; Ruff, contract checker and `git diff --check` passed.
- Limits: only synthetic feed and raw store; NEWS worker/PostgreSQL/VM runtime remain open.

## 1.0.108 — 2026-11-26, Europe/Moscow

- E4: exact 0.15.28 Item adapter preserves validated optional `updated_at` into
  NEWS candidate identity/event planning; reuse-manifest source/test hashes refreshed.
- Checks: exact collector suite included in profiles suite — 253 passed, 8 skipped
  without isolated PostgreSQL DSNs; Ruff, contract checker and `git diff --check` passed.
- Limits: pinned collector currently does not synthesize `updated_at`; runtime
  poll worker and PostgreSQL acceptance remain open.

## 1.0.107 — 2026-11-26, Europe/Moscow

- E4: NEWS freshness and event planning now reject non-finite/oversized
  timestamps and invalid injected clocks fail explicitly instead of bypassing TTL.
- Checks: NEWS filter/event/pipeline suite — 41 passed; profiles suite — 252 passed,
  8 skipped without isolated PostgreSQL DSNs; Ruff and `git diff --check` passed.
- Limits: PostgreSQL acceptance and active collector runtime remain open.

## 1.0.106 — 2026-11-26, Europe/Moscow

- E4: snapshot reader now handles non-string/unhashable outcomes and oversized
  integer timestamps as stable invalid-state errors, never as generic DB errors.
- Checks: profiles suite — 241 passed, 8 skipped without isolated PostgreSQL
  DSNs; Ruff and `git diff --check` passed.
- Limits: no PostgreSQL integration or worker/runtime activation.

## 1.0.105 — 2026-11-26, Europe/Moscow

- E2: повторно проверен официальный llama.cpp b12751 CPU x64 candidate и
  SLSA subject digest; tag/source commit mismatch подтверждён, `approved_for_execution`
  остаётся false, скачивания и запуска нет.
- Checks: сверены upstream release commit `532d674`, attestation 72410348 и
  Ubuntu x64 subject SHA-256; lock не менялся.
- Limits: no approved CPU runtime, VM113 inference/reboot acceptance remains open.

## 1.0.104 — 2026-11-26, Europe/Moscow

- E4: snapshot reader теперь зеркально проверяет durable poll-state invariants:
  конечные timestamps, outcome, failure count, backoff range и error-code shape.
- Checks: profiles suite — 239 passed, 8 skipped без isolated PostgreSQL DSN;
  Ruff и platform-v1 contract checker passed; `git diff --check` passed.
- Limits: PostgreSQL acceptance, collector worker/runtime activation и VM/Docker
  integration не выполнены.

## 1.0.103 — 2026-11-26, Europe/Moscow

- E4: добавлено read-only чтение durable NEWS cursor и poll state одной
  согласованной SQL-операцией с CAS revisions, нулевым baseline и проверкой
  scope/размера/формы. Источники остаются paused; сетевого fetch нет.
- Checks: profiles suite — 234 passed, 8 skipped без изолированных PostgreSQL
  DSN; Ruff и platform-v1 contract checker прошли; `git diff --check` прошёл.
- Limits: адаптер не является worker; права на fetch не проверяются здесь,
  PostgreSQL acceptance, Docker/VM113 integration и runtime activation не выполнены.

## 1.0.102 — 2026-11-26, Europe/Moscow

- E7: implemented synthetic MP4 byte QA with exact 0.15.28 full-decode,
  black/freeze diagnostics and frame-fingerprint algorithms.
- Checks: focused video QA — 4 passed; profiles suite — 229 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: no live generation, rights evidence or editorial relevance acceptance.

## 1.0.101 — 2026-11-26, Europe/Moscow

- E2: recorded a local rerun of seven focused unit/contract suites against exact
  pinned 0.15.28 source (43 passed), separate from VM/container acceptance.
- Limits: no local Docker Engine; full Docker/PostgreSQL fixture and VM113 inference
  not run or newly verified. No server or VM state changed.

## 1.0.100 — 2026-11-26, Europe/Moscow

- E7: image byte verification now follows pinned 0.15.28 `inspect_image`
  constraints (JPEG/PNG, 10 MiB, 40M pixels) and binds actual hash/MIME/size/dims.
- Checks: focused media tests — 11 passed; profiles suite — 225 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: synthetic files only; no rights/trend proof, visual relevance or video QA.

## 1.0.99 — 2026-11-26, Europe/Moscow

- E7: Pillow now decodes/verifies image bytes and binds actual hash, MIME and
  dimensions into the media evidence receipt; separate from declared QA metadata.
- Checks: focused media tests — 11 passed; full profiles suite — 225 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: no rights/legal or trend verification, visual relevance review, video QA,
  generator backend or publication.

## 1.0.98 — 2026-11-26, Europe/Moscow

- E7: added metadata-only media candidate gate for image/video evidence, policy
  dimensions/size/duration, provenance and declared QA assertions. Pass remains
  explicitly review-only and non-publishable.
- Checks: focused media gate — 9 passed; full profiles suite — 223 passed, 8 skipped; contract package check passed
  (42 roles, 281 schemas, 68 HTTP operations).
- Limits: no byte inspection, actual QA, live rights/trend verification, generator
  backend or publication.

## 1.0.97 — 2026-11-26, Europe/Moscow

- E6: added evidence-only finance bulletin rendering on validated 0.15.28-derived
  finance contracts. Preserves exact Decimal and provenance, labels freshness,
  blocks source conflicts even when a conflicting partner is outside display limit.
- Checks: profiles suite — 214 passed, 8 skipped; changed-file Ruff lint/format
  passed; contract package check passed (42 roles, 281 schemas, 68 HTTP operations).
- Limits: synthetic facts only; no provider ingestion, PostgreSQL acceptance,
  Postiz integration, approval or publication.

## 1.0.96 — 2026-11-26, Europe/Moscow

- E7: added `trend-selection-v1` for receipt integrity, score freshness,
  score/confidence thresholds, profile category diversity and cooldown.
- PostgreSQL schema v3 now stores immutable selection runs and selected-topic
  history under an instance lock. Operation IDs bind request hash; retry returns
  the same receipt, changed input under the same ID conflicts. Exact selections
  can be replayed from score receipts and frozen recent history.
- Checks: focused trend tests — 28 passed, 1 skipped; profiles suite — 208
  passed, 8 skipped; targeted Ruff/format, contract package check passed.
- Limits: isolated PostgreSQL acceptance skipped without
  `EDITORIAL_TREND_TEST_DSN`; no live provider, image/video job, or generation
  backend is connected. Schema v2 requires explicit migration to v3.

## 1.0.95 — 2026-11-26, Europe/Moscow

- E7: schema v2 now stores immutable scoring receipts binding exact policy,
  input observation IDs/fingerprints, UTC score time and result. Replay reloads
  exact durable inputs, verifies hashes and recomputes the recorded score;
  reads can filter an exact observation window.
- Checks: focused trend tests — 20 passed, 1 skipped without isolated DSN;
  profiles suite — 200 passed, 8 skipped; Ruff lint, changed-file format and
  contract package checks passed.
- Limits: PostgreSQL runtime test remains skipped; no live trend source,
  selection policy, media collection/generation or QA is connected. Version 1
  schema requires explicit migration to v2; no database was migrated.

## 1.0.94 — 2026-11-26, Europe/Moscow

- E7: добавлена пер-instance append-only PostgreSQL история трендовых
  observations, version/DDL digest guard, exact-content dedupe, immutable trigger
  и ограниченное чтение для replay. Общий валидатор теперь вызывается и до
  persistence, и при scoring.
- Checks: profiles suite — 196 passed, 8 skipped без изолированных DSN;
  Ruff, форматирование и recipes contract package check прошли.
- Ограничения: PostgreSQL acceptance `EDITORIAL_TREND_TEST_DSN` не настроен;
  provider, live collection, topic selection, media jobs/generation/QA открыты.

## 1.0.93 — 2026-11-26, Europe/Moscow

- E4: подключён adapter exact 0.15.28 Item → fully validated NEWS batch →
  existing atomic PostgreSQL poll commit. Validation failure occurs before the
  store call; adapter does not fetch or activate sources.
- Исправлена pinned provenance test: vendor source paths проверяются в snapshot
  0.15.28, локальные adapter paths — в checkout. Targeted collector tests — 12
  passed; profiles suite — 192 passed, 7 skipped без isolated DSN. При первом
  запуске обнаружен и устранён неверный путь проверки manifest hash.
- Ограничения: PostgreSQL acceptance, persistent collector worker, source
  activation/rights verification и runtime integration не проверены.

## 1.0.92 — 2026-11-26, Europe/Moscow

- Повторно закреплены component source hashes по verified 0.15.28 snapshot;
  исправлены девять записей, которые указывали на корневое дерево 0.15.18.
- Проверки: все 45 source references, присутствующих в pinned snapshot, и 75
  контрактных hashes совпали; profiles suite — 190 passed, 7 skipped без DSN.

## 1.0.91 — 2026-11-26, Europe/Moscow

- E4: добавлен чистый маппер Item exact 0.15.28 collector → NEWS candidate с
  строгим ID/text/date/language/URL boundary; отсутствующая дата, переполнение
  timestamp и медиа без поддержки блокируют весь batch до cursor commit.
- Тесты на exact 0.15.28 snapshot и synthetic transport — 10 passed. Маппер
  остаётся неактивным; worker, разрешённые sources, сеть и live PostgreSQL не
  подключались.

## 1.0.90 — 2026-11-26, Europe/Moscow

- Начат E7: `trend-score-v1` оценивает verified observations с per-source
  normalization, clipped growth, freshness, relevance и явными coverage/
  confidence. Stale данные исключаются; региональная выборка не выдаётся за
  global. Добавлены спецификация и synthetic regressions.
- Trend tests — 12 passed; весь profiles suite — 185 passed, 7 skipped без
  isolated PostgreSQL DSNs. Live sources, database, popularity threshold,
  licensed image collector, generation и QA остаются открытыми.

## 1.0.89 — 2026-11-26, Europe/Moscow

- E6: добавлен versioned PostgreSQL event store для append-only финансовых
  фактов и снимков конфликтов, с instance advisory lock, exact dedupe,
  immutability triggers и отказом при неявной миграции. Повтор конфликтного
  факта сохраняет blocked состояние; current claim сбрасывается.
- Finance unit/fake-store tests — 14 passed; отдельный PostgreSQL test skipped
  без `EDITORIAL_FINANCE_TEST_DSN`. Весь profiles suite — 173 passed, 7 skips.
  Живой provider, DB, ingestion и публикационная цепочка остаются открытыми.

## 1.0.88 — 2026-11-26, Europe/Moscow

- Начат E6: добавлен pure finance fact core со строгой provenance/rights hashes,
  ISO currency, явными market/observed/received times, freshness для live/
  delayed/close/historical, сохранением конфликтов и раздельной Decimal
  арифметикой процентов и процентных пунктов. Добавлены руководство и manifest.
- Synthetic finance tests — 11 passed; весь profiles suite — 170 passed,
  6 PostgreSQL skipped без isolated DSN. Поставщики, лицензии, DB, collector,
  live quotes и pipeline не подключены; публикаций нет.

## 1.0.87 — 2026-11-26, Europe/Moscow

- S08: добавлены loopback-only `/health/live` и fail-closed `/health/ready` с
  read-only проверками C03/C04, Docker healthcheck и проверкой endpoint wiring;
  Compose закрепил адреса трёх контрактных peers и worker отклоняет произвольные
  endpoint URL. Исправлен runtime regression в durable claim journal.
- Checks: runner/container tests — 13 passed; весь profiles suite — 159 passed,
  6 PostgreSQL tests skipped без isolated DSN; один upstream Starlette/httpx
  deprecation warning. Полная readiness-приёмка (config hashes/self-check),
  Docker build и VM113 остаются непроверенными; production не менялся.

## 1.0.85 — 2026-11-26, Europe/Moscow

- E5/C07: добавлен S08 worker с exact claim validation, C03 Recipe/workflow/outbox
  commit и C04 completion; recovery читает C03 receipt/C05 output, а `jobs.inspect`
  блокирует повтор в `finishing`. Добавлен Compose wrapper на базе 0.15.28 и
  durable claim-request journal. Обновлены S08 спецификация и reuse manifests;
  внесены явные пределы: это не live C03/C04/Docker/VM приёмка.
- Checks: S08 integration contract check — passed; focused C07/S08/Recept tests —
  47 passed; profiles suite — 152 passed, 6 PostgreSQL skips без isolated DSN;
  Ruff, compose config и YAML parse passed. Docker daemon не поднялся после
  локального старта, VM113 SSH недоступен. VM112 и рабочие серверы не менялись.

## 1.0.86 — 2026-11-26, Europe/Moscow

- Regression статически проверяет состав S08 image, закреплённую базу 0.15.28,
  contract artifacts, non-root runtime, read-only Compose и secret/claim volumes.
  Исправлен Dockerfile: в image включён используемый C05 `artifact_store.py`.
- Checks на тот момент: profiles suite — 155 passed, 6 PostgreSQL tests skipped
  без isolated DSN. Docker daemon и VM113 недоступны; production не трогали.

## 1.0.84 — 2026-11-26, Europe/Moscow

- После добавления `workflow_id` envelope validator пересчитывает JCS `input_hash`
  по точным contract-полям и отклоняет несогласованный C04 grant/proof даже при
  одинаковом поддельном hash в обоих местах. В synthetic fixtures добавлена
  проверка обязательного workflow ID.
- Checks: весь `profiles/` — 141 passed, 6 skipped без isolated PostgreSQL DSN;
  contract package — 42 роли, 281 схема, 68 HTTP operations; Ruff и diff check
  прошли. VM113/runtime не проверялись.

## 1.0.83 — 2026-11-26, Europe/Moscow

- E5/C07: recipes contract обновлён до OpenAPI 1.1.0: `normalize` и `translate`
  envelope содержат обязательный `workflow_id`, он входит в canonical
  `input_hash` и передаётся S02 в `advance-workflow`. Это устраняет связь
  workflow → Recipe без неявных ID-конвенций. Исторические SHA 1.0.0 сохранены.
- Перезакреплены contract artifact hashes в Recept client. Проверки: 17
  targeted passed, contract package check passed; VM/runtime ещё не проверялись.

## 1.0.82 — 2026-11-26, Europe/Moscow

- Повторный полный профильный набор после C04 claim binding: 139 passed,
  6 skipped без изолированных PostgreSQL DSN; одна upstream deprecation warning.
  Контрактный пакет сохранил 42 роли, 281 схему и 68 HTTP-операций.
- PostgreSQL-пропуски и VM113/Docker runtime не засчитаны как пройденные.

## 1.0.81 — 2026-11-26, Europe/Moscow

- E5/C07: добавлена cross-field проверка активного C04 claim. Worker boundary
  сверяет task type, recipe resource, job/operation/input hash, queue epoch и
  expected revision между envelope, grant, proof и `PrepNormalizeInput`.
- Checks: C07 claim/task/result + C05 — 13 passed. Сам claim handshake,
  C03 commit/outbox и завершение C04 этим helper ещё не исполняются.

## 1.0.80 — 2026-11-26, Europe/Moscow

- Повторно проверен весь набор `profiles/` после C07 contract gate: 135 passed,
  6 skipped без DSN изолированных PostgreSQL; одна upstream Starlette/httpx
  deprecation warning. Пропуски не засчитываются как PostgreSQL acceptance.
- Ограничения без изменений: C03/C04 worker и транзакционный Recipe/outbox
  integration не реализованы; VM113 недоступна, локальный Docker daemon выключен.

## 1.0.79 — 2026-11-26, Europe/Moscow

- E5/C07: нормализатор теперь проверяет полный `PrepNormalizeInput` до записи
  правил/результатов и `PrepNormalizeOutput` после вычисления по закреплённому
  `schemas.json` из recipes-v1. Невалидный результат не доходит до C05-записи.
- Checks: C07 contract + C05 adapter — 9 passed. Docker daemon локально не
  запущен; VM113 по Wi-Fi недоступна в этой проверке. C03/C04 worker, запись
  Recipe revision/outbox и приёмка в VM остаются незавершёнными.

## 1.0.78 — 2026-11-26, Europe/Moscow

- E5/C07: артефакт `conversion_map` теперь содержит только точный массив карты,
  ожидаемый последующим S09; полный `PrepNormalizeOutput` возвращается worker как
  результат задания. C05 hash, retention pin и operation identity остаются
  привязаны к неизменяемому input/implementation.
- Checks: C07/C05 — 18 passed; profile suite — 132 passed, 6 skipped without
  isolated PostgreSQL DSNs; Ruff, py_compile, contract package and diff checks
  passed. This fixes the artifact shape before worker/C03/C04 integration; S06
  runtime and VM113 were not started.

## 1.0.77 — 2026-11-26, Europe/Moscow

- E5/C05: добавлен `ReceptAssetStore`, адаптер S08→S06 поверх закреплённого
  Recept HTTP-клиента. Существующий C05 recipe adapter работает с API begin,
  write-chunk, finalize, head/read-chunk и pin; локальный volume backend не заменён.
- Checks: synthetic S06-through-C05 acceptance — 1 passed; profile suite —
  132 passed, 6 skipped without isolated PostgreSQL DSNs; Ruff, py_compile,
  contract package and diff checks passed. S06 server, Docker and VM113 were not
  started; no real sends.

## 1.0.76 — 2026-11-26, Europe/Moscow

- E1/E5: добавлен role-aware HTTP transport для Recept API. Он сверяет закреплённые
  SHA `ROLE_HANDOFFS`, OpenAPI и schemas, проверяет операцию и JSON по caller role,
  маршрутизирует запрос к service provider и ставит контрактные headers. POST
  никогда не повторяется; потерянный/redirected/невалидный write response
  классифицируется как unknown для сверки исходной операции.
- Reuse: адаптирован HTTPX lifecycle/transport pattern из точного 0.15.28
  `src/max_postiz_agent/adapters.py`; права Recept операций и схемы остаются
  привязанными к импортированному contract v1. Проверки только synthetic.
- Checks: Recept HTTP — 8 passed; profile suite — 131 passed, 6 skipped without
  isolated PostgreSQL DSNs; Ruff, py_compile, contract package, JSON/hash and diff
  checks passed.
  VM113/VM112 and working servers unchanged; no real sends.

## 1.0.75 — 2026-11-26, Europe/Moscow

- E5/C07: добавлен путь `normalize_and_persist()`: точный канонический результат
  сохраняется как C05 `conversion_map`, исходный Recipe asset указан как rights
  evidence; operation identity включает hashes входа, нормализатора и адаптера.
  Результат закрепляется отдельным подписанным C05 retention pin. Replay тех же
  байтов тем же кодом возвращает тот же immutable asset. Это не
  заменяет C03 commit новой Recipe revision/outbox и не закрывает C04 claim.
- Checks: C07/C05 — 18 passed; profile suite — 123 passed, 6 skipped без
  отдельных PostgreSQL DSN; Ruff, py_compile, contract package, JSON и diff
  checks прошли. VM113 SSH/22 недоступен при Wi-Fi bind
  `10.20.30.93`; VM113/VM112 и рабочие серверы не менялись, отправок не было.

## 1.0.66 — 2026-11-26, Europe/Moscow

- E2/C05: `write-chunk` и `read-chunk` теперь отклоняют JSON boolean в целочисленных
  полях offset/byte_length/max_bytes. Python трактовал `true` как `1`, что
  расходилось с контрактным integer типом; добавлен regression без фиксации chunk.
- Checks: C05 — 19 passed; профильная suite — 105 passed, 6 skipped без PostgreSQL
  DSN; Ruff, py_compile и `git diff --check` прошли. VM113 runtime недоступен по
  последнему известному адресу, изменения стенда/рабочих серверов не выполнялись.

## 1.0.65 — 2026-11-26, Europe/Moscow

- E2: перепроверены официальные Ubuntu x64 CPU release/provenance кандидаты
  llama.cpp b12728 и b12732. В обоих случаях commit release tag не совпадает
  с source commit SLSA attestation; зафиксированы subject SHA-256 и причина
  отказа. Закрытый runtime lock не менялся, скачивания и запуска не было.
- Checks: сверены официальные страницы релизов и GitHub attestations. Это
  provenance-only проверка; Qwen/Ministral/Hy-MT inference и VM113 runtime
  остаются открытыми. Рабочие серверы и VM112 не затрагивались.

## 1.0.64 — 2026-11-26, Europe/Moscow

- E2/C05: добавлена regression-проверка, что активный подписанный pin блокирует
  purge до обращения к retention authorizer. Это дополняет crash recovery,
  stale-checkpoint и tombstone сценарии предыдущего изменения.
- Checks: profile suite — 104 passed, 6 skipped без PostgreSQL DSN; Ruff,
  py_compile и `git diff --check` прошли. Остальные ограничения C05 из 1.0.63
  сохраняются; VM113/production runtime не запускались и не менялись.

## 1.0.63 — 2026-11-26, Europe/Moscow

- E2/C05: добавлен maintenance purge с exact-current export checkpoint,
  fail-closed callback для отдельного I11 retention authorization, проверкой
  pins/retention/rights references и durable pending/tombstone audit. Физический
  объект удаляется только после записи pending; повтор операции завершает
  восстановление без повторной авторизации. Export исключает tombstone, новые
  ссылки на удалённые asset отклоняются.
- Checks: C05 suite — 17 passed; полная profile suite — 103 passed, 6 skipped
  из-за отсутствующих PostgreSQL DSN; Ruff, py_compile и `git diff --check`
  прошли. Остались runtime wiring I11 authorizer, перенос tombstone в backup,
  production volume/ACL и VM113 Docker acceptance; живые серверы не менялись.

## 1.0.62 — 2026-11-26, Europe/Moscow

- Проверка среза C05 pin 1.0.61 завершена: профильная suite — 99 passed,
  6 skipped без двух PostgreSQL DSN; Ruff, py_compile и `git diff --check` прошли.
  Один предупреждающий вывод — upstream Starlette TestClient/httpx deprecation.
  Runtime signer и реальный backup key provisioning всё ещё не настроены.

## 1.0.61 — 2026-11-26, Europe/Moscow

- E2/C05: добавлена append-only фиксация pins с injected Ed25519 signer, key ID,
  UTC timestamp и повторным возвратом прежнего receipt/signature. Подпись строится
  над canonical UTF-8 payload без поля signature; export включает стабильные
  asset/reference/scope связи. FastAPI pin route отказывает 503, пока runtime не
  предоставил signer; приватный ключ не читается из запроса или исходников.
- Checks: pin signature верифицируется тестовым Ed25519 public key; idempotency,
  export linkage и disabled-signer gate проверяются C05 suite. Полная profile suite,
  Ruff, py_compile и `git diff --check` выполняются ниже. Runtime key provisioning,
  pin restore signature, production ACL provider и VM113/Docker acceptance остаются.

## 1.0.60 — 2026-11-26, Europe/Moscow

- E2/C05: добавлены `import-begin` и `import-seal` с maintenance/write и
  per-asset scope gates. Импорт сохраняет исходные asset ID, revisions, exact
  records и bytes; seal сверяет полный canonical manifest, наличие каждой
  finalized revision и SHA всех объектов. Добавлен empty-checkpoint seal и
  FastAPI routes; stream hashing ограничивает RAM при 1 GiB объектах, Base64 body
  ограничен контрактным максимумом, local volume symlink-пути отклоняются.
- Checks: profile suite — 98 passed, 6 PostgreSQL tests skipped без DSN; Ruff,
  py_compile и `git diff --check` прошли. Synthetic A→export→B→import→seal проверяет
  IDs/metadata/bytes и запрет раннего seal. Реальные volume/VM113 restore, signed
  pins, retention purge и A→B→A на разных backend ещё не приняты.

## 1.0.59 — 2026-11-26, Europe/Moscow

- E2/C05: реализован `export-manifest`: maintenance scope фиксирует immutable
  checkpoint манифеста и выдаёт страницы до 20 records с manifest SHA и cursor.
  Последующие записи не меняют уже созданный snapshot; маршруты подключены к
  FastAPI adapter. Export содержит AssetRef/metadata/pins и не раскрывает пути.
- Checks: 10 C05 tests прошли, включая ACL, pagination, snapshot freeze и
  повторный export; Ruff/py_compile и общая profile suite выполняются отдельно.
  Backup/import seal, перенос байтов, signed pins, retention и restore ещё не
  реализованы. VM113/Docker и PostgreSQL acceptance не выполнялись.

## 1.0.58 — 2026-11-26, Europe/Moscow

- E4/A06: exact source snapshot 0.15.28 RSS и paginated JSON collectors теперь
  тестируются с `C05RawAssetAdapter`, а не memory fake. Все synthetic page bodies
  были финализированы в volume-backed store и прочитаны обратно по asset ID,
  revision и SHA; manifest source hashes проверены перед запуском. Сетевой вызов
  выполнялся только через `httpx.MockTransport`.
- Checks: точный collector suite — 5 passed; итоговая profile suite и статические
  проверки выполняются перед commit. PostgreSQL/Docker/VM113 приёмка отсутствует;
  текущий Proxmox SSH отказал в publickey, локальный Docker Desktop daemon выключен.
  Сетевые маршруты и серверы не менялись.

## 1.0.57 — 2026-11-26, Europe/Moscow

- E4/C05: добавлен `C05RawAssetAdapter`, реализующий NEWS `RawAssetStore` через
  volume-backed AssetStore 1.0.54. Source response сохраняется с детерминированной
  операцией, immutable asset ref, MIME/size/whole-SHA проверкой и повторным чтением;
  synthetic сценарий связывает `RawCaptureHTTP` и `capture_and_commit` с тем же
  устойчивым receipt. Исторический body не публикуется и не отправляется наружу.
- Checks: targeted source-observation + C05 suite проходит; полная NEWS/profile
  suite и ограничения проверяются отдельно. Реальный source egress и PostgreSQL
  batch transaction не выполнялись; синтетический callback не доказывает runtime
  worker или живую атомарность DB.

## 1.0.56 — 2026-11-26, Europe/Moscow

- E4/F02: добавлен `commit_source_poll_batch()` — одна внешняя PostgreSQL
  транзакция связывает durable raw receipt, SourceObservation, cursor CAS,
  event/candidate observations и append-only poll outcome. Вложенные операции
  используют savepoints; ошибка кандидата откатывает всю страницу, а неизвестный
  результат внешнего commit требует сверки журнала перед повтором.
- Checks: новый PostgreSQL rollback/retry acceptance добавлен, локальная NEWS и
  profile suite проверяются ниже; без `EDITORIAL_NEWS_TEST_DSN` живая транзакционная
  приёмка пропускается. HTTP fetch worker и подключения к живой БД пока отсутствуют;
  сетевой сбор и публикация не запускались.

## 1.0.55 — 2026-11-26, Europe/Moscow

- E2/C05: finalize теперь durable фиксирует intent и exact receipt до rename
  объекта. Повтор после сбоя между rename и manifest commit проверяет существующий
  объект по размеру/SHA и завершает ту же запись; добавлена schema-safe миграция
  двух pending-полей и synthetic crash-window test. Идентификатор/receipt не
  пересоздаются после потерянного ответа.
- Checks: 8 AssetStore unit/API tests прошли, включая инъекцию сбоя после rename;
  Ruff прошёл. Отдельный orphan inventory для старых/непривязанных файлов,
  snapshot barrier, backup/restore и cross-volume crash acceptance ещё нужны.
  VM113 и рабочие серверы не затрагивались.

## 1.0.54 — 2026-11-26, Europe/Moscow

- E2/C05: добавлен локальный volume-backed AssetStore: scope ACL от проверенного
  principal, immutable asset revisions, upload operation idempotency, chunk SHA,
  contiguous offsets, whole-object SHA/MIME/size gates, durable per-chunk staging,
  atomic file finalize и ограниченное чтение. Добавлен FastAPI adapter на C05
  begin/write/finalize/inspect/head/read endpoints. Hashing применяет те же
  SHA-256 примитивы и правила целостности, что закреплены в reuse manifest для
  source snapshot 0.15.28; никакой код иной версии не импортируется.
- Checks: семь синтетических unit/API tests прошли, Ruff и py_compile прошли.
  VM113/Docker acceptance в этом изменении не проводилась; реальных отправок и
  изменений рабочих серверов нет. S06 остаётся незавершённым: нет pins,
  export/import/checkpoint, retention purge, готового runtime auth provider,
  crash-reconcile для orphan bytes и проверенного backup/restore или A→B→A.

## 1.0.53 — 2026-11-26, Europe/Moscow

- E4/F02: schema version 4 добавляет durable source poll state с отдельным
  revision CAS и append-only poll-event journal. `commit_source_poll_outcome()`
  атомарно сохраняет ограниченный planner state и event; события защищены от
  UPDATE/DELETE. Версии ниже 4 требуют явной миграции.
- Checks: profile/NEWS + platform-v1 suite — 96 passed, 5 PostgreSQL tests
  skipped без DSN; Ruff, py_compile и `git diff --check` прошли. Полный
  collector/raw/cursor/poll wiring пока не соединён.

## 1.0.52 — 2026-11-26, Europe/Moscow

- E4/F02: добавлен source polling policy с настраиваемым per-source minimum
  interval, exponential backoff, cap, Retry-After seconds/HTTP-date parsing,
  visible due lag и reset после success/not-modified. Profile validation
  проверяет интервалы и соотношение base/max; planner не запускает запросы.
- Checks: profile/NEWS + platform-v1 suite — 96 passed, 4 DB tests skipped без
  DSN; Ruff, py_compile и `git diff --check` прошли. Durable poll-state и worker
  wiring остаются открытыми.

## 1.0.51 — 2026-11-26, Europe/Moscow

- E4/A07: добавлен сквозной offline planner сценарий трёх источников: один
  publisher repost, независимое подтверждение и последующее обновление факта
  связаны с тем же event ID; исходные observations остаются в переданной истории.
- Checks: profile/NEWS + platform-v1 suite — 88 passed, 4 skipped без двух
  изолированных PostgreSQL DSN; Ruff, py_compile и `git diff --check` прошли.
  Это синтетический planner test; DB/collector pipeline runtime отдельно остаётся
  не принятым.

## 1.0.50 — 2026-11-26, Europe/Moscow

- E4 NEWS: PostgreSQL schema version 3 добавляет cursor revisions и append-only
  source observation receipts. `commit_source_page()` атомарно пишет envelope +
  raw asset reference и двигает source cursor под per-source advisory lock и
  revision CAS; источник должен быть в профиле, но остаётся paused/disabled.
- Добавлен rollback-only PG acceptance для raw-first write, cursor advance и
  stale revision. Живое выполнение требует изолированного DSN, текущая среда его
  не предоставляет; DB schema compatibility с версиями ниже 3 требует явной
  миграции и initializer откажет без неё.
- `SourceObservation/v1` нормализует профильные rights hashes в контрактный
  формат `sha256:` и проверяется перед raw write и транзакцией.
- Checks: profile/NEWS + platform-v1 suite — 87 passed, 4 skipped (три DB DSN
  отсутствуют, один control-DB fixture); Ruff, py_compile и `git diff --check`
  прошли. Транзакционный SQL acceptance не выполнен.

## 1.0.49 — 2026-11-26, Europe/Moscow

- E4 NEWS/A06: добавлены проверки точного SafeHTTP 0.15.28, блокирующие redirect
  в loopback до второго запроса и подтверждающие сохранение Retry-After на 429;
  RSS fixture также подтверждает удаление script-разметки из извлекаемого текста.
- Checks: E4 suite — 86 passed, 3 PostgreSQL skipped без тестовых DSN; Ruff,
  py_compile и `git diff --check` прошли. MockTransport исключил внешний egress;
  live source fetch, bounded persisted backoff и runtime activation не выполнены.

## 1.0.48 — 2026-11-26, Europe/Moscow

- E4 NEWS: synthetic transport acceptance вызвал RSS, HTML и paginated JSON
  collectors непосредственно из закреплённого 0.15.28 source snapshot. Raw
  ответы сохраняются обёрткой до передачи парсеру; MockTransport не допускает
  внешнего сетевого egress. Найден и обойдён адаптером empty-path bug 0.15.28
  для необязательных полей title/publication date; базовый snapshot не менялся.
- Checks: E4 suite — 84 passed, 3 PostgreSQL skipped без тестовых DSN; Ruff,
  py_compile и `git diff --check` прошли. Живой сбор, DB cursor CAS, concrete
  raw object store и runtime activation остаются открытыми.

## 1.0.47 — 2026-11-26, Europe/Moscow

- E4 NEWS: добавлен контрактный builder `SourceObservation/v1` и raw-first
  commit boundary. SHA исходного ответа и receipt durable raw store проверяются
  до вызова интерфейса атомарной записи observation + cursor CAS; некорректный
  hash/receipt/commit завершается fail-closed.
- Checks: synthetic tests проверяют platform-v1 schema, порядок raw → cursor,
  неверные hash/receipt и UTC/URL/completeness guards; acceptance прошёл,
  конкретный object store, DB cursor transaction и вызов pinned collector не
  реализованы. Реального сетевого сбора нет.


## 1.0.46 — 2026-11-26, Europe/Moscow

- E4 NEWS: вынесена чистая композиция filter → event planner → lifecycle gate
  в `news_pipeline.py`; PostgreSQL store вызывает ту же функцию. Она возвращает
  причинные blockers и не запускает preparation при paused профиле, выключенном
  source, недостаточных правах, stale/unknown кандидате или event review.
- Добавлены offline интеграционные contract-тесты полной композиции без DB и
  network. Checks: suite — 64 passed, 3 PostgreSQL skipped без DSN; Ruff,
  py_compile, `git diff --check` прошли. DB-backed execution по-прежнему не
  подтверждён, service/collector wiring и Docker/VM acceptance открыты.

## 1.0.45 — 2026-11-26, Europe/Moscow

- E4 NEWS: запись observation теперь объединяет explainable topic/freshness
  фильтр с event planner и per-instance PostgreSQL store. Результат gate
  сохраняется отдельно от event decision; даже отказной кандидат сохраняется
  для истории/dedupe, но не допускается к подготовке. Неизвестные/непроверенные
  права или отсутствие разрешённого content use блокируют gate. Допуск к
  подготовке дополнительно блокируют paused профиль, выключенный source и
  любой event decision, кроме нового события; никаких worker side effects нет.
- DDL обновлён до schema version 2 с явным gate verdict/reason history; версия 1
  без отдельной миграции не меняется на месте, initializer завершится
  `SCHEMA_MIGRATION_REQUIRED`.
- Checks: profile/NEWS suite — 61 passed, 3 PostgreSQL skipped без DSN; Ruff,
  py_compile и `git diff --check` прошли. Gate/store связаны на уровне кода,
  но тест PostgreSQL, collector runtime и Docker/VM integration не выполнены.

## 1.0.44 — 2026-11-26, Europe/Moscow

- E4 NEWS: добавлен versioned PostgreSQL store для per-instance event/observation
  history. DDL digest и schema version проверяются без implicit migration;
  planner вызывается под instance advisory lock, stable observation ID не
  записывается повторно, PostgreSQL triggers запрещают UPDATE/DELETE истории,
  ambiguous observation сохраняется без event foreign key. Добавлен opt-in rollback-only PostgreSQL
  acceptance test с жёстким `_test`/`_fixture` DB-name gate.
- Checks: profile/NEWS suite — 60 passed, 3 PostgreSQL skipped без DSN; Ruff,
  py_compile, schema JSON parse и `git diff --check` прошли. Реальная PostgreSQL
  приёмка и интеграция store с 0.15.28 service/Docker не выполнены.

## 1.0.43 — 2026-11-26, Europe/Moscow

- E4 NEWS: добавлен append-only planner событий. Стабильные URL/content/ID
  сравнения дают отдельные решения для повтора, той же publisher group,
  подтверждённой конфигурацией независимой группы, возможного обновления и
  числового конфликта. При нескольких подходящих event IDs planner требует
  review и не объединяет кластеры. Каждая ветка возвращает неизменяемое новое
  observation для последующей записи, старая история не перезаписывается.
- Пары publisher group/evidence hash валидируются; без такой пары источник не
  считается независимым подтверждением. Сам hash остаётся ссылкой конфигурации,
  а не независимой проверкой содержимого доказательства.
- Checks: profile/NEWS suite — 58 passed, 2 PostgreSQL skipped без DSN; Ruff,
  py_compile и `git diff --check` прошли. Planner не подключён к БД/Service,
  collectors, review UI или publisher; E4 не принят.

## 1.0.42 — 2026-11-26, Europe/Moscow

- E4 NEWS: добавлен детерминированный тематический и freshness gate с AND/OR
  режимом, объяснимыми matched terms/reason codes и явной блокировкой stale,
  missing/future publication time, неизвестного языка, неразрешённого source и
  исключённых тем. Сетевых вызовов и преобразования времени получения в дату
  публикации нет.
- Комплект/ТЗ обновлены до редакции 1.0.2; зафиксирован частичный статус E4.
- Checks: profile/NEWS suite — 43 passed, 2 PostgreSQL skipped без DSN; Ruff,
  py_compile и `git diff --check` прошли. NEWS gate пока не подключён к
  `Service.ingest`; event clustering, corrections, cursor storage и Docker/VM
  acceptance остаются открытыми.

## 1.0.41 — 2026-11-26, Europe/Moscow

- E4: расширена схема paused profile source для RSS, HTML и JSON API; настроены
  bounded items/pages, язык, full-text option, HTML extraction profile и API
  field/cursor mapping. Rights дополняются разрешёнными uses; использование
  требует verified status с evidence hashes.
- Добавлен pure adapter `legacy_collector_adapter.py`, который преобразует
  поля в точный `collect_web` input shape 0.15.28 и запрещает enabled source.
  Reuse manifest связывает адаптер с hashes `collectors.py` и `json_source.py`
  из source snapshot. Collect/fetch/cursor persistence и runtime rights gate
  ещё не подключены.
- Checks: profile suite — 33 passed, 2 PostgreSQL skipped без DSN; Ruff,
  py_compile, JSON parsing и `git diff --check` прошли. Три SHA-256 reused source
  modules совпали с exact 0.15.28 snapshot. PostgreSQL/runtime collector acceptance
  не выполнялись.

## 1.0.40 — 2026-11-26, Europe/Moscow

- E3/E4 groundwork: profile registry may store source definitions only when
  disabled and the instance remains paused/manual. Each source records rights
  state/basis/evidence hashes; profile JSON still cannot own external targets.
  URL validation rejects HTTP, embedded credentials, fragments, local/internal
  hostnames and non-public literal IPs; verified rights require evidence hashes.
  Starter examples remain source-free and directory validation enforces this.
- Checks: profile suite — 30 passed, 2 PostgreSQL skipped without DSN; `git diff
  --check` clean. This stores configuration only: no source fetch, activation,
  Docker provisioning, Postiz UI integration or external send was performed.
- ТЗ уточнено: безопасная запись выключенного источника не равна подключённому
  collector; будущая активация обязана повторно применять SafeHTTP DNS/redirect
  guards и отдельные runtime/rights checks.

## 1.0.39 — 2026-11-26, Europe/Moscow

- E2: проверена официальная provenance-attestation следующего upstream CPU x64
  кандидата llama.cpp b12723. Release tag указывает на source commit прежней
  b12711 attestation, однако attestation самого b12723 указывает на другой
  commit `master`; зафиксированы subject digest и причина отказа от допуска.
- Проверки: сопоставлены официальный release tag, attestation workflow/source
  и subject для Ubuntu x64 CPU. Архив не скачивался и не запускался; VM113,
  рабочие серверы и VM112 не менялись. Runtime lock остаётся закрытым, inference
  Qwen/Ministral/Hy-MT не выполнен.

## 1.0.38 — 2026-11-26, Europe/Moscow

- E3: registry initializer теперь считает контрольный SHA-256 по обоим DDL:
  schema metadata и бизнес-таблицам. Любое изменение формы migration metadata
  также требует новой явной версии вместо неявного принятия.
- Regression проверяет точный digest; profile/registry/API suite — 22 passed,
  2 PostgreSQL skipped без DSN; Ruff, py_compile и `git diff --check` прошли.
  Реальная БД не подключалась.

## 1.0.37 — 2026-11-26, Europe/Moscow

- Обновлены статус проекта и ТЗ до редакции 1.0.1: зафиксированы реальные
  границы E1/E2/E3, открытые acceptance пункты и отсутствие подтверждённого
  текущего состояния VM113. README закрепляет требование использовать только
  exact source snapshot 0.15.28 и отделяет E9 production cutover.
- Добавлена ссылка на platform-v1 schemas и уточнено, что profile API пока не
  означает интеграцию envelopes во все сервисы. Проверки: ссылки на новые файлы
  существуют, `git diff --check` чистый; документационный статус не объявляет
  этапы принятыми без runtime доказательств.

## 1.0.36 — 2026-11-26, Europe/Moscow

- E3: добавлен authenticated read-only endpoint со списком владельцев физических
  MAX/Telegram targets. Он использует прежний глобальный unique key и не имеет
  release/transfer mutation. API/PostgreSQL acceptance проверяет synthetic
  binding readback, а permission test — запрет чтения без owner auth.
- Проверки в Python 3.12: профильные/API/контрактные тесты — 32 passed, 2
  PostgreSQL skipped без DSN; Ruff/py_compile/diff-check прошли. На VM113 новый
  endpoint не запускался, Docker/DB acceptance остаются открытыми.

## 1.0.35 — 2026-11-26, Europe/Moscow

- E3: `validate_profile` теперь сначала валидирует полный объект через
  `profile.schema.json` Draft 2020-12 с `FormatChecker`, затем сохраняет прежние
  дополнительные инварианты (paused/manual, без источников/адресатов, безопасный
  интервал, timezone и secret-like keys). Dockerfile включает схему. Добавлены
  регрессии на вложенные unknown field, неверные типы media и repair budget.
- Использована зависимость `jsonschema` из точного `pyproject.toml` source
  snapshot версии 0.15.28; тесты запущены в Python 3.12 проектного окружения.
  Профильные/API/контрактные тесты — 32 passed, 2 PostgreSQL tests skipped без
  DSN; Ruff, py_compile и `git diff --check` прошли.
- Образ на VM113 не пересобирался из-за текущей недоступности SSH; runtime
  проверка изменения остаётся открытой. Отправок и изменений рабочих серверов нет.

## 1.0.34 — 2026-11-26, Europe/Moscow

- E3: dry-run instance plan теперь включает логическое имя отдельной PostgreSQL
  базы и связь с индивидуальным postgres volume для каждого профиля. Тесты
  проверяют уникальность пяти баз/проектов/сетей/томов. Secret-key regression
  сохранён, fixture формируется динамически для чистого Ruff.
- Проверки: профильные/API тесты — 19 passed, 2 PostgreSQL tests skipped без
  DSN; Ruff/py_compile затронутых файлов и `git diff --check` прошли.
- Это только namespace plan, не созданные Docker-ресурсы и не runtime-доказательство
  независимости. VM113 недоступна по TCP/22; производственные данные не менялись.

## 1.0.33 — 2026-11-26, Europe/Moscow

- E3: добавлен явный `profiles_registry_init` для отдельной control DB.
  Registry фиксирует schema version 1 и digest DDL, повторный init идемпотентен;
  неизвестный digest/version и существующая unversioned схема блокируются
  `SCHEMA_MIGRATION_REQUIRED`. API не запускает DDL/миграции при старте.
- Dockerfile образа API включает initializer; acceptance script повторно
  инициализирует disposable PostgreSQL и проверяет schema version. Локальные
  registry/profile/API тесты — 19 passed, 2 PostgreSQL tests skipped без DSN;
  Ruff, py_compile и `git diff --check` прошли.
- Реальная PostgreSQL проверка новой schema metadata ожидает доступности VM113
  или отдельной локальной test DB. Production DB не затрагивалась.

## 1.0.32 — 2026-11-26, Europe/Moscow

- E3: profile API теперь требует заголовки `X-Editorial-Contract-Version` и
  `X-Editorial-Contract-Digest` на list/read/update/target-claim. Неизвестная
  версия или digest даёт `400 CONTRACT_VERSION_UNSUPPORTED` до обращения к БД.
  В API acceptance fixture и тестах используется digest platform-v1 manifest;
  regression проверяет его синхронность со схемой.
- Проверки: профильные/API тесты — 18 passed, 2 PostgreSQL tests skipped без
  DSN; Ruff и py_compile изменённых файлов прошли. VM113 сейчас TCP/22 недоступна
  при источнике Wi-Fi 10.20.30.93; Docker Engine на локальном хосте не запущен.
  Инфраструктуру/маршрутизацию не менял, отправок нет.
- Ограничения E3: UI, provisioning, четыре Compose-копии и runtime-isolation
  acceptance ещё не готовы; контрактная граница пока реализована только для
  profile API.

## 1.0.31 — 2026-11-26, Europe/Moscow

- E3: зафиксированы восемь общих JSON Schema Draft 2020-12 контрактов платформы:
  ContentItem, SourceObservation, Job, QualityEvidence, MediaAsset,
  PublicationSnapshot, DeliveryReceipt и RecoveryReceipt. Семантики рецептурного
  integration package остаются источником доменных C01–C14/I01–I12, без копии
  recipe ядра. Добавлены manifest с canonical SHA-256 и валидируемые примеры.
- Проверки: schema check и contract suite — 10 passed; manifest сообщает 8
  контрактов и digest `sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61`;
  Ruff passed. PostgreSQL/VM не использовались.
- Ограничения: эти схемы не заменяют предметные payload schemas, права или
  authorization/delivery проверки и не доказывают runtime isolation.

## 1.0.30 — 2026-11-26, Europe/Moscow

- E3: добавлен локальный regression-тест, что profile update и target claim
  отвергаются без owner auth до создания DB-соединения. Это закрывает
  permission-boundary для изменяющих маршрутов; тест не заменяет проверку ролей
  на реальном Postiz UI.
- Проверки: профильные/API тесты — 16 passed, 2 PostgreSQL теста skipped без DSN;
  Ruff изменённых файлов, py_compile и `git diff --check` проходят. VM113 в этой
  сессии недоступна по SSH; сетевые настройки не менялись. Рабочие серверы и
  внешние отправки не затрагивались, VM112 оставлена выключенной.
- Ограничения E3 без изменений: нет UI-интеграции, четырёх Compose экземпляров,
  credential provisioning и сквозного доказательства изоляции runtime.

## 1.0.29 — 2026-11-26, Europe/Moscow

- E3: добавлен API adapter, расширяющий FastAPI app из исходного пакета 0.15.28.
  Он извлекает и переиспользует уже подключённый owner dependency, строит core
  через штатный non-activating/no-migration `server_cli.build`, работает в API-only
  режиме и не запускает обработчик/отправителя. Добавлены маршруты списка,
  чтения/обновления paused-профилей и уникального claim MAX/Telegram target.
- Добавлен Dockerfile поверх `max-postiz-editorial-e1:0.15.28`. На VM113
  собран тестовый image `max-postiz-profile-api-e3:0.15.28`, SHA-256 image ID
  `1299c7388d755dfd190b16d9c289642e99642e6868210bd2a5d9ed8a16b54282`.
  Сквозной TestClient/PostgreSQL сценарий на этом image прошёл: owner auth,
  create/update, CAS stale rejection, invalid active state, revision history,
  unique target owner; profile schema/DB/roles — только synthetic.
- Локально: lint для изменённых файлов прошёл, профильные/API тесты — 15 passed, 2 PostgreSQL
  теста пропущены без DSN; тестовый VM113 image использовал точный пакет 0.15.28.
  Ограничения: сервис пока не включён в Compose stack и UI Postiz, использует
  отдельный control DB, миграционный runner/credentials binding/provisioning
  отсутствуют. Реальных адресатов, отправок и активных профилей не было. VM112
  не включалась, host-службы VM113 и рабочие серверы не менялись.

## 1.0.28 — 2026-11-26, Europe/Moscow

- E2: добавлен pinned manifest трёх model artifacts. Для Qwen 3.5 9B и
  Ministral 3 8B read-only SHA-256 и размер существующих копий совпали с
  точными HF revisions; Hy-MT сохранён по lock из source snapshot 0.15.28.
  Добавлен тест, блокирующий mutable revisions и незафиксированные hashes.
- VM113 read-only проверка подтвердила отсутствие сетевого интерфейса/маршрута;
  передача через QGA ограничена 1 MiB на вызов. VM network settings не менялись,
  multi-GB модели не переносились. В manifest стоят `vm113_staged=false` и
  `inference_approved=false`; реальный model inference не выполнялся.
- Проверки: lint прошёл; профильный набор и manifest — 14 passed, 1 DSN-зависимый
  PostgreSQL тест пропущен; JSON и diff checks чистые. Внешних вызовов
  inference/публикаций нет. Требуются изолированный разрешённый путь переноса и
  одобренный runtime artifact для продолжения model tests.

## 1.0.27 — 2026-11-26, Europe/Moscow

- E3: добавлен PostgreSQL control-registry для неизменяемых ревизий безопасных
  профилей, idempotency command ID, optimistic CAS по expected revision и
  чтения текущей ревизии. Добавлена уникальная привязка физического MAX/
  Telegram target к одной копии с idempotent command ID; освобождение и
  перенос привязки не реализованы. Реестр принимает только строгую схему
  paused/manual без источников, адресатов и секретов; активация/провижининг
  отсутствуют.
- Добавлены unit и disposable PostgreSQL проверки, обновлено описание границ
  реестра. Локально: 13 passed, 1 PostgreSQL тест пропущен без DSN; отдельно
  на VM113 в ephemeral PostgreSQL прошли create, повтор команды, update/CAS,
  stale revision rejection, сохранение истории и запрет двойного владельца
  синтетического target. Runner использовал только
  `max-postiz-editorial-e1:0.15.28`; контейнер и internal network удалены.
- Ограничения: это DB-примитив, не HTTP API/UI, миграционный rollout, runtime
  isolation/credential binding или provisioning четырёх копий. Модели не
  запускались и E2 inference остаётся открытым. VM112 не включалась; рабочие
  службы/БД не менялись; внешних отправок не было.

## 1.0.26 — 2026-11-25, Europe/Moscow

- E3 reuse-manifest дополнен точными SHA исходников `server_state.py`,
  `server_api.py` и `db.py` из единственного разрешённого source snapshot 0.15.28.
  Зафиксированы CAS/audit/auth механизмы для адаптации.
- Документировано ограничение: научный `validate_settings()` остаётся строгим;
  новые профильные ревизии/команды требуют отдельного адаптера и схемы, которые
  пока не реализованы.
- `reuse-manifest.json` дополнен тем же решением. Проверки: SHA исходников
  сверены, JSON синтаксически валиден, `git diff --check` чистый. Приложение,
  API и серверы не менялись.

## 1.0.25 — 2026-11-25, Europe/Moscow

- Для продолжения E2 проверены входы из закреплённого llama.cpp commit
  `f20c5907c00c1a7edc32209aa97df992152b10b8`: source tar SHA-256
  `b1900d6f9f1b4a888da614ef4ac363644d1d3c44471b5c14677b2b055716fa28`;
  официальный автономный CMake 3.31.12 совпал с Kitware SHA manifest,
  SHA-256 `0dc2e9a6860f06bf10bd8fadc03e35d9eeb4df46e33763a7e480e987758f385c`.
- Проверен безопасный путь передачи на VM113 через временный ISO; гостевая ОС
  не увидела носитель (`no medium found`), поэтому сборка и inference не
  запускались. Временный `ide2`, ISO, загрузки на Proxmox и пустая точка
  монтирования удалены; VM113 осталась running, VM112 stopped, `sata0` и том
  `scsi2` сохранены. Пять рабочих MAX/Postiz host-служб повторно подтверждены
  active; дополнительных Docker-контейнеров нет. Перезагрузки и внешних
  отправок не было.
- E2 остаётся открытым: необходим отдельный тестовый путь к build toolchain и
  утверждённым модельным файлам; активные службы VM113 не перезапускались.

## 1.0.24 — 2026-11-25, Europe/Moscow

- E3 dry-run план получил канонические SHA-256 ревизии каждого профиля и всего
  плана. Повторная сериализация даёт тот же ID; изменение конфигурации меняет
  соответствующие revision IDs. Имена ресурсов и `resources_created=false`
  сохранены.
- README и ТЗ уточняют границу: это идентификаторы снимков, не runtime registry,
  PostgreSQL/API/UI, активация или доказательство работающей изоляции.
- Проверки: 10 profile tests прошли; валидатор подтвердил пять шаблонов,
  dry-run вывел пять уникальных namespaces и revision IDs; `git diff --check`
  чистый. Python 3.12 в среде без `tzdata`/`pytest` не использовался для
  валидации. Полный E3 не принят; сервисы и Docker-ресурсы не запускались.

## 1.0.23 — 2026-11-25, Europe/Moscow

- Завершена отдельная E0 проверка сборки 0.15.28 из точного source snapshot
  SHA `7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`.
  `pyproject.toml` и `__init__.py` внутри снимка согласованы по версии; build
  выполнен с зафиксированными в файле среды build 1.6.1/setuptools 84.2.1/
  wheel 0.48.0 без обновления зависимостей.
- Сравнены все 212 файлов исходного и rebuilt wheel: content SHA каждого
  совпадает, внутренние RECORD прошли проверку (0 hash/size errors). Общие
  archive SHA различаются, поэтому byte-identical ZIP не заявляется.
- Snapshot распакован и собран только под ignored `data/platform-e0/`.
  Рабочие checkout, VM112/VM113 и службы не менялись; внешних отправок нет.

## 1.0.22 — 2026-11-25, Europe/Moscow

- На VM113 в тестовом runner image E2 повторены 41 тест адаптеров/recovery
  поверх установленного E1 package 0.15.28; контейнер был network-none,
  read-only, без Docker socket. Отдельно повторён backup/restore fixture:
  точный скрипт совпал по SHA; `E2_BACKUP_RESTORE_OK`, dispatch snapshot равен,
  одна запись `unknown`/одна попытка сохранена, external publications=0.
- Локальный полный pytest collection на Windows не стартовал для трёх модулей,
  зависящих от 0.15.28 package; исходный worktree содержит 0.15.18. Поэтому
  указан только отобранный успешный набор VM113 и предыдущий DB fixture, не
  заявлен полный объединённый прогон.
- Тестовая ISO-сессия завершена: VM113 sata0 снова `none`, временный ISO/upload
  удалены, fixture-контейнеры и сеть отсутствуют. VM113 running с 12 ГБ RAM,
  VM112 stopped; host-службы не перезапускались, внешних публикаций не было.
- E2 остаётся открытым: model inference по разрешённым хешам и reboot-recovery;
  E3 пока ограничен inert templates и dry-run namespaces.

## 1.0.21 — 2026-11-25, Europe/Moscow

- Расширен E3 dry-run: один планировщик namespaces формирует отдельные
  Compose project, network и семь volume names для каждого из пяти шаблонов.
  План явно сообщает `resources_created=false`, оставляет адресаты пустыми и
  указывает secrets как внешние file references; ни один ресурс не создаётся.
- Добавлена проверка межпрофильной уникальности имён и paused-state в тестах;
  документация отделяет dry-run план от доказательства изоляции работающего
  Docker runtime.
- Проверки: валидатор/тесты E3 и E2 пройдены после изменения; 25 тестов ожидают
  финального прогона в этой ревизии, JSON/compile/whitespace проверки.
  Registry API/UI, БД-привязки и четыре реальных Compose-копии ещё не реализованы.

## 1.0.20 — 2026-11-25, Europe/Moscow

- На VM113 выполнена read-only проверка systemd/processes: подтверждены активные
  MAX/Postiz MADLAD tunnel, OpenCode, translation, spelling и display/noVNC/VNC
  службы. Docker daemon активен, контейнеров нет. Подтверждены VM112=stopped,
  VM113=running, 12 ГБ RAM.
- Удалён только временный ISO `e2-llama-b12711.iso` и его upload bundle после
  проверки точного подключения к VM113; SATA CD-ROM отсоединён. Тома ВМ,
  сервисы, состояния БД и остальные образы не менялись.
- VM113 reboot test оставлен открытым, потому что остановил бы работающие на ней
  host-службы и нарушил бы ограничение не менять рабочие сервисы. VM112 не
  включалась; внешних отправок не было.

## 1.0.19 — 2026-11-25, Europe/Moscow

- Начата независимая часть E3: добавлены version 1 schema и пять безопасных
  шаблонов science/news/recipes/finance/trend-media с уникальными instance ID.
  Все шаблоны paused/manual; источники, внешние адресаты и генерация отключены.
- Добавлен валидатор шаблонов с проверкой timezone, schedule/skip policy,
  изоляции instance ID, отсутствия секретных полей и отсутствия внешних
  источников/адресатов. Обновлены README и техническое задание с точной границей
  текущей реализации.
- Проверки: валидатор вывел пять уникальных профилей; 8 тестов прошли.
  Эти шаблоны не являются runtime registry или четырьмя изолированными
  развертываниями. E2 остаётся незавершённым из-за одобренного CPU runtime,
  model inference и reboot-проверки на VM113. VM112 выключена, рабочих серверов
  и адресатов не меняли, внешних отправок не было.

## 1.0.18 — 2026-11-25, Europe/Moscow

- Ограничены CPU-параметры общего llama.cpp entrypoint: число потоков, контекст,
  batch/ubatch, CPU-only режим и один параллельный слот; значения проверяются
  до запуска. Compose передаёт их с безопасными значениями по умолчанию и
  использует упакованный в образ entrypoint без host bind mount исходника.
- Добавлен обязательный gate `approved_for_execution=true` до проверки/извлечения
  runtime-файлов. Для текущего кандидата значение false: сборка и inference
  должны завершаться отказом до распаковки.
- Проверены 11 тестов сетевого адаптера, 5 тестов отказа для неподтверждённого
  runtime, Python compile/whitespace checks и Compose config: внутренняя сеть
  включена, host-published ports отсутствуют. Проведение реального inference
  не заявляется.
- Ограничение: найденные официальные b12711 и b12680 CPU bundles имеют
  provenance с commit, отличающимся от release tag. Hy-MT загрузка остановлена:
  маршрут нестабилен и оценка срока достигла десятков часов. Реальные веса
  Qwen/Ministral и одобренный CPU runtime не запускались; следующий тест E2
  зависит от разрешённого runtime с закреплёнными хешами. VM112 выключена,
  рабочие серверы и внешние адресаты не менялись, отправок нет.

## 1.0.17 — 2026-11-25, Europe/Moscow

- Проверен более новый официальный llama.cpp b12711 Ubuntu x64 CPU runtime.
  `gh attestation verify` на GitHub CLI 2.97.0 подтвердил SLSA provenance,
  доверенный issuer и subject digest; digest архива совпал с release metadata:
  `ba1b86ce6e6ac6e8c850fcc35cad1683b3d6e21d4f1de472d289df42119652d8`.
- Найдено неустранённое расхождение: tag `b12711` указывает на
  `f20c5907c00c1a7edc32209aa97df992152b10b8`, provenance — на
  `abca6920035ed77c1d80eaf23d066e9d3a7c5b23` из `refs/heads/master`.
  Файл и provenance сохранены в ignored `data/platform-e2/`, но runtime не
  запускается и не допускается как сборка из tag. Hy-MT/Qwen/Ministral inference
  не выполнялся; VM113/рабочие службы не менялись, отправок нет, VM112 выключена.

## 1.0.16 — 2026-11-25, Europe/Moscow

- Добавлен офлайн-собираемый pytest image с lock-файлом и SHA-256 для каждого
  wheel, а также fixture полного прохода постоянного Docker recovery loop
  через PostgreSQL 0.15.28 и allowlisted Docker API proxy. Receipt пишется
  только во временный root-owned каталог; `/tmp` отвергается штатной проверкой.
- VM113: сборка без сети прошла, image
  `sha256:89e4c2a428cfc8d19866b79769b7ba3ac7a23903256f492ee02e2c20815a8f9f`;
  сквозной fixture завершился `1 passed`. Dispatch остался неизменным,
  synthetic timeout произошёл один раз, marker завершён, обе Docker-роли
  перезапущены и healthy, receipt подтвердил `external_outcome=unknown` и
  `publication_performed=false`. Временные контейнеры, сеть и receipts удалены.
- VM112 осталась выключенной; активные службы VM113 не менялись; реальных
  отправок не было. Перезагрузка VM113, реальные Qwen/Ministral/Hy-MT,
  общий router и Postiz-to-model остаются незавершёнными.

## 1.0.15 — 2026-11-25, Europe/Moscow

- Добавлен постоянный signal-aware Docker recovery loop поверх штатного
  `run_once`, повтор durable binding checkpoint и ограниченный backoff.
  Контроллер отделён от Docker socket внутренним proxy с allowlist двух точных
  container IDs и проверкой project/network/restart policy.
- На VM113 собран recovery image `sha256:4f9c7edbae077829818cc3a246c9bfb1f98bb01a1c66466143a1cb023566ede1`.
  Runtime probe прошёл после синтетического исключения и завершился по stop;
  controller через proxy подтвердил SIGKILL (137), drain обеих cgroups и запуск
  тех же контейнеров в новых поколениях на сети `Internal=true`. Локально 25 тестов прошли; Compose parse
  и shell syntax прошли. Build выдал `InvalidDefaultArgInFrom` warning, сборка
  выполнена с явным `EDITORIAL_BASE`. Временные контейнеры и сеть удалены.
- Сквозной daemon-to-PostgreSQL проход и reboot VM не проверялись; активные
  host-службы VM113 оставлены без изменения. Реальные Qwen/Ministral/Hy-MT,
  общий router и Postiz-to-model остаются незавершёнными. Внешних отправок нет;
  VM112 выключена.

## 1.0.14 — 2026-11-25, Europe/Moscow

- Проверен официальный CPU x64 архив llama.cpp b12719: SHA-256 совпал с
  digest GitHub Releases. Attestation указывает на workflow репозитория, но
  ссылается на исходный commit, отличный от ref тега; `gh attestation verify`
  завершилась ошибкой issuer. Архив оставлен в ignored runtime data,
  не распаковывался и не исполнялся; использовать как утверждённую сборку
  нельзя до разрешения provenance и закрепления runtime hashes.
- Без тестов VM113: проверка ограничена метаданными релиза, digest и attestation.
  Hy-MT/Qwen/Ministral inference не выполнялся; внешних отправок нет,
  рабочие серверы не менялись, VM112 выключена.

## 1.0.13 — 2026-11-25, Europe/Moscow

- Адаптирован внутренний сетевой контракт MADLAD и llama.cpp: фиксированные
  Docker DNS peers, внутренняя сеть без опубликованных портов и совместимый
  модельный API на `:8083/v1`. Штатный MADLAD source 0.15.28 сохранён.
- Локальные 5 adapter-тестов прошли; Docker Compose config подтвердила internal
  network, `:8083/v1`, aliases и отсутствие host ports. VM113 проверила
  `/props`/OpenAI-compatible API с синтетическими peers и один реальный MADLAD
  inference через внутреннюю сеть: `returned`, `complete=true`, 4 утверждённых
  SHA за 19,35 с. Синтетический probe прошёл `/props`, `/v1/models` и
  `/v1/chat/completions`; квитанция сохранена на приватном томе VM113.
  Compose build прошёл с явным `EDITORIAL_BASE`, Docker выдал предупреждение
  `InvalidDefaultArgInFrom`.
- Реальные Qwen, Ministral, Hy-MT, постоянный router и Postiz-to-model путь
  не проверялись. Внешних отправок не было; рабочие серверы не менялись,
  VM112 осталась выключенной.

## 1.0.12 — 2026-11-25, Europe/Moscow

- Добавлен регрессионный сценарий: Docker recovery отклоняет receipt с boot ID
  предыдущего запуска до команды lifecycle. Обновлён VM113 fixture для запуска
  этого сценария вместе с проверками Docker-квитанции.
- На VM113 все три теста прошли (`3 passed`, одно предупреждение Starlette).
  Синтетические контейнеры удалены штатной очисткой. Не проверялись постоянный
  цикл supervisor и реальная перезагрузка VM. Реальных отправок не было;
  рабочие серверы не менялись, VM112 осталась выключенной.

## 1.0.11 — 2026-11-25, Europe/Moscow

- Docker-квитанция подключена к автоматическому проходу с фазами 0.15.28.
  VM113 прошла два теста после SIGKILL, включая продолжение частичного
  запуска без повторного запуска работающей роли.
- PostgreSQL восстановлена в отдельную БД. Проверены журнал и unknown.
  Три существующих теста мониторинга и резервного копирования прошли.
- Найдена CPU-сборка VM109. Для её библиотек нужна glibc 2.38, текущий
  контейнер имеет 2.36. Утверждённый совместимый комплект и закреплённые
  SHA-256 Qwen/Ministral остаются блокерами реального запуска трёх моделей.
  Реальных отправок нет. Рабочие службы не менялись, VM112 выключена.

## 1.0.10 — 2026-11-25, Europe/Moscow

- На VM113 после реального SIGKILL проверена передача снимка Docker в
  штатный карантин 0.15.28 на PostgreSQL. Пройдены идемпотентность и
  отклонение изменённого поколения. Автоматический контроллер ещё не переключён.
- Hy-MT сверен с утверждённым SHA-256. Реальный запуск трёх llama.cpp-моделей
  ожидает закреплённой CPU-сборки и утверждённых хешей Qwen и Ministral.
- Прошёл интеграционный тест после сбоя. Внешних отправок нет.
  Рабочие службы не менялись, VM112 выключена.

## 1.0.9 — 2026-11-25, Europe/Moscow

- Добавлены офлайн-профили Qwen, Ministral и исторического Hy-MT. На VM113
  проверены отказ без утверждённых хешей и запуск синтетических бинарников
  с ожидаемыми alias после сверки SHA-256.
- Docker-адаптер supervisor проверен на двух тестовых контейнерах. Получен
  код 137, обе cgroups освободились, те же контейнеры стартовали повторно.
  Формат долговечной квитанции Docker ещё не подключён к production supervisor.
- Четыре файла MADLAD на OMV совпали с утверждёнными SHA-256. На VM113
  получен реальный завершённый перевод за 21,99 секунды с локальными
  ответами соседей. Терминальный результат подтверждён по журналу.
  VM112 оставлена выключенной. Внешних отправок не выполнялось.

## 1.0.8 — 2026-11-24, Europe/Moscow

- Начат E2 на VM113. Упакован штатный шлюз MADLAD 0.15.28 с проверкой
  исходного SHA и отдельным томом состояния. Прошли CLI, отказ без
  артефактов и 30 существующих тестов.
- Реальный SIGKILL контейнера после синтетического эффекта воспроизвёл
  сохранение unknown без повтора. Прошли 24 регрессии supervisor и
  конкурентного карантина. Реальный inference и Docker-адаптер supervisor
  ещё не проверены. Внешних отправок нет, VM112 оставлена выключенной.

## 1.0.7 — 2026-11-24, Europe/Moscow

- Завершены синтетические сценарии E1 на VM113. Команда «Пауза» прошла
  из Postiz через управляющий мост и сохранила новую ревизию в редакции.
  Повтор со старой ревизией получил 409.
- Штатная точка запуска редакции проверена через ASGI lifespan. За три
  прохода один научный кандидат подготовлен и назначен. На PostgreSQL
  также проверены независимость claims и чтение истории.
- Итог: 3 проверки цикла и PostgreSQL, 4 регрессии науки и один сквозной
  Compose-сценарий. Реальных отправок нет. Тестовый проект удалён, VM112
  выключена. Внешние модели и сбои SIGKILL остаются за рамками E1.

## 1.0.6 — 2026-11-24, Europe/Moscow

- На VM113 проверены отдельные процессы редакционного API и отправителя.
  Настоящий Postiz с отдельной БД, Redis, Temporal и Elasticsearch прошёл
  авторизацию и чтение через штатный клиент.
- Браузерный обработчик MAX прошёл отправку и повторную сверку на существующей
  HTML-фикстуре. Одна попытка, ноль дублей и внешних отправок. Сохранён unknown.
- Рабочие серверы не менялись, VM112 выключена. Постоянный цикл и production
  bridge остаются вне покрытия этого запуска.

## 1.0.5 — 2026-11-24, Europe/Moscow

- В E1 переиспользованы заготовка мобильного стенда и профиль seccomp.
  Проверка на VM113 подтвердила PostgreSQL, авторизацию API, один проход
  отправителя через синтетическую страницу Chrome и отсутствие дубля.
  Запись unknown сохранена. Внешних отправок нет. Git diff --check прошёл.
- Качество материала подменено фикстурой. Проверки Postiz, нативного MAX
  и раздельных процессов остаются в E1. VM112 выключена.

## 1.0.4 — 2026-11-24, Europe/Moscow

- VM113 получила 12 GiB RAM и отдельный том 50 GiB. Проверка E0 по ресурсам
  прошла. VM112 оставлена выключенной.
- Начат E1. На изолированной VM113 Compose собрал редакцию из проверенного
  wheel 0.15.28 поверх готового образа шлюза. Проверены SHA-256, зависимости,
  версия, UID и справка CLI. Полный цикл с БД и браузером ещё не проверен.

## 1.0.3 — 2026-11-24, Europe/Moscow

- Добавлена проверка RAM и свободного места с запасом 25%. Запущена на VM113
  через гостевой агент. Оба порога не пройдены, как и ожидалось.
- После остановки VM112 повторно измерены ресурсы Proxmox. Подготовлен
  вариант расширения стенда. Ресурсы ВМ и рабочие службы не менялись.

## 1.0.2 — 2026-11-24, Europe/Moscow

- Сверены SHA-256 и целостность wheel 0.15.28, все 205 файлов совпали с RECORD.
- Запущена VM113 без сетевого адаптера. Через гостевой агент проверены ресурсы,
  диск и Docker. Полный стек не развёрнут: 4 GiB RAM и 5,4 GiB свободного места
  не дают требуемого запаса. E1 не начат. Рабочие службы не менялись.

## 1.0.1 — 2026-11-24, Europe/Moscow

- Начат E0 в отдельной ветке. Сверены 205 локальных файлов с установленным
  пакетом 0.15.28 и 220 хешированных записей установленного RECORD.
- Зафиксированы локальный снимок, карта переиспользования, план проверки
  хранилищ и выбор VM113. Импортирован и проверен рецептурный контракт v1.
- Проверки: совпадение хешей, целостность ZIP, проверяющий скрипт контракта
  и Git whitespace. Архив wheel и вместимость стенда ещё не проверены.
  Серверы прочитаны без изменений. Версия Python-пакета не менялась.

## 1.0.0 — 2026-11-24, Europe/Moscow

- Создан отдельный подпроект `multifunctional-platform` на диске D:
  анализ, техническое задание, `agent.md`, исполнительский промпт и навигатор.
- Проверены исходники 0.11.9/0.15.18, локальная ссылка main 0.15.22,
  рабочее дерево 0.15.28 и фактически импортируемый пакет VM112 0.15.28.
  Выявлены старый каталог `src` 0.14.8 и расхождение старой/активной БД.
- Выполнен read-only аудит VM112, Proxmox, VM109 через guest agent и OMV:
  службы/контейнеры, состояние VM, модели-каталог, ресурсы, API и агрегаты
  активной БД. Рабочий сетевой доступ получен привязкой к Wi-Fi без смены маршрутов.
- Зафиксированы сохранение готового кода, reuse manifest, контейнерный эквивалент
  науки, четыре профиля, изоляция экземпляров, переход моделей/браузера/recovery
  в Docker, этапы E0–E9 и 24 сценария приёмки.
- Проверки документационного комплекта: UTF-8, локальные ссылки, блоки Markdown,
  уникальность ID приёмки, покрытие требований/профилей, отсутствие приватных
  значений из файла доступа и whitespace/diff. Итоговый результат записан
  в локальном игнорируемом отчёте проверки документов.
- Ограничения: это спецификация. Код/образы/БД/runtime-политики не изменялись,
  VM не запускались, публикации и inference не выполнялись. Точное соответствие
  локального patch всем файлам production 0.15.28 ещё требует baseline-этапа.
  Динамика памяти, полный Telegram egress и пригодность GPU для нового видео
  этой проверкой не установлены. Диск VM112 заполнен на 97%; очистка не выполнялась.
- Версия документации 1.0.0 не меняет версию родительского Python-пакета 0.15.18.

## 1.0.67 — 2026-11-26, Europe/Moscow

- E5/C07: учтён pure Decimal normalizer с закреплённым metric-core registry и
  конверсией °F→°C. Неоднозначные чашки/унции передаются редактору; никакой
  догадки по плотности нет. Машинный reuse-manifest теперь фиксирует SHA кода,
  тестов, правил, S08 и exact source-файлов 0.15.28.
- Checks: 7 синтетических тестов нормализатора и 112 профильных тестов прошли,
  6 PostgreSQL тестов пропущены без изолированного DSN; full lint/compile и
  contract-package check перепроверяются. Ограничения: нет worker и C03/C04/C05
  wiring, Docker-образа, проверенного recipe corpus или VM113 acceptance.
  Реальных отправок и изменений рабочих серверов нет; VM112 не включалась.


## 1.0.68 — 2026-11-26, Europe/Moscow

- E5/C07: исправлен °F→°C коэффициентный truncation. Нормализация теперь
  вычисляет точное рациональное `(F - 32) * 5 / 9` через Decimal, а map
  сохраняет множитель 5 и точную формулу. Regression проверяет крупный вход,
  на котором прежний 12-знаковый коэффициент сдвигал результат на 0,22 °C.
- Checks: C07 — 8 synthetic passed; profile suite — 113 passed, 6 skipped;
  Ruff, py_compile, contract-package check and diff check pass. Это локальный вычислительный компонент; C03/C04 claims/CAS, C05
  persistence wiring, плотности/стандарты, Docker и VM113 acceptance открыты.
  Рабочие серверы не менялись, реальных отправок нет, VM112 не включалась.

## 1.0.69 — 2026-11-26, Europe/Moscow

- E5/C07: добавлен `C05RecipeRulesAdapter`: закреплённый registry сохраняется
  как internal preparation asset, receipt SHA/size/ID проверяются, повтор
  использует тот же C05 asset, а его AssetRef передаётся вычислителю.
  C03/C04 claim/CAS и сохранение результата нормализации не заявляются.
- Checks: 11 C07/C05 synthetic cases; профильный набор — 116 passed, 6 skipped
  без PostgreSQL DSN; Ruff, py_compile, contract package, JSON и diff checks
  проходят. VM113 недоступна по SSH; Docker/VM acceptance открыты. Рабочие
  серверы не менялись, внешних отправок нет, VM112 не включалась.

## 1.0.70 — 2026-11-26, Europe/Moscow

- E5/C07: C05 rules asset теперь фиксируется подписанным pin с lifetime
  retention, scope `preparation` и внедрённым runtime signing key. Повторный
  pin сверяется по точной ссылке, подписи и key ID; локальная проверка
  подтверждает Ed25519 и включение pin в C05 export manifest.
- Checks: адаптер C05 — 3 passed; полная suite и diff проверки выполняются.
  Production signing key не хранится в коде. Claims/CAS, conversion result
  persistence, worker/Docker и VM113 acceptance остаются открытыми; внешних
  отправок и изменений рабочих серверов нет, VM112 не включалась.

## 1.0.71 — 2026-11-26, Europe/Moscow

- Уточнение к записи 1.0.70: проверка не осталась выполняться. Повторный полный
  прогон завершился: profile suite — 116 passed, 6 skipped; Ruff, py_compile,
  пакетный контракт, JSON и diff checks прошли.
- Для следующего C07 набора сверены первичные стандарты: [NIST HB44-2026](https://nvlpubs.nist.gov/nistpubs/hb/2026/NIST.HB.44-2026.pdf)
  задаёт avoirdupois ounce 28.349523125 g и связь measuring cup = 8 US fl oz;
  [UK Units of Measurement Regulations 1995](https://www.legislation.gov.uk/uksi/1995/1804/made)
  задают imperial fl oz 28.4130625 ml; [Australian Bureau of Statistics](https://www.abs.gov.au/ausstats/abs%40.nsf/Lookup/by%20Subject/4363.0~2017-18~Main%20Features~Sugar%20sweetened%20and%20diet%20consumption~43)
  указывает metric cup 250 ml. Эти таблицы пока не включены: нужно закрепить
  точные source snapshots/hashes и precision/tolerance. Generic cup/oz остаются
  `editor_required`; существующие rules v1 и хеш не менялись.


## 1.0.72 — 2026-11-26, Europe/Moscow

- E5/C07: адаптер теперь проверяет Ed25519 pin подпись через обязательный
  verifier, связанный с configured trusted public key. Невалидная подпись
  блокирует C07 до использования C05 evidence; добавлен regression на
  подменённый ответ store. Закрытый signing key остаётся у runtime.
- Checks: C05 adapter — 4 passed; profile suite — 117 passed, 6 skipped; Ruff,
  py_compile, contract package, JSON и diff checks прошли. Остаются открытыми C03/C04 claims/CAS, запись conversion result, worker/Docker, corpus
  и VM113 acceptance. Отправок нет, рабочие серверы не менялись, VM112 выключена.

## 1.0.73 — 2026-11-26, Europe/Moscow

- E5/C07: сохранён неизменный rules v1; добавлен v2 с явными units oz_av,
  fl_oz_us, cup_us_measuring, fl_oz_imperial и cup_metric_250. Источники
  NIST HB44-2026, UK SI 1995/1804 и NSW Health снабжены URL/locator/SHA;
  локальные снимки в ignored `data/platform-e5/unit-sources/` совпали с pin.
  Общие cup/oz/fl_oz по-прежнему требуют редактора. C05 хранит обе версии
  отдельно и фиксирует раздельные retention pins.
- Валидация текущего ABS URL показала redirect на homepage; его snapshot
  исключён, предыдущая исследовательская заметка уточнена этой записью.
  Checks: C07/C05 — 15 passed; profile suite — 120 passed, 6 skipped; Ruff,
  py_compile, contract package, JSON, source hashes и diff checks прошли.
  Версия пакета 0.15.28 и runtime рабочих серверов не менялись.

## 1.0.74 — 2026-11-26, Europe/Moscow

- E5/C07: `fraction_locale` теперь проходит enum/type gate. Сохраняется исходная
  дробная/decimal лексема, но без структурированного decimal quantity число из
  текста не извлекается; возвращается `NUMBER_PARSE_FAILED`. Добавлены тесты
  на 1 1/2 cup с заранее структурированным quantity и отказ без него.
- Checks: C07/C05 — 17 passed; profile suite — 122 passed, 6 skipped; Ruff,
  py_compile, contract package, JSON and diff checks passed. Claims/CAS,
  conversion-result persistence, worker/Docker, corpus and VM113 acceptance
  remain open; no sends or server changes.

## 1.0.75 — 2026-11-26, Europe/Moscow

- E1/S23: добавлен отдельный адаптер точных API пакета 0.15.28
  `browser_worker.publish` и `read_preclick_failure`. Проверяются SHA полного
  текста и закреплённого изображения, article-illustrated-v2 и размеры медиа;
  временный файл остаётся в runtime root. Записи профиля сериализованы,
  C03/C11 guard вызывается у click boundary; подтверждение pre-click failure
  принимается только при точном совпадении proof. Evidence требуется сохранять
  и закреплять в S06; неопределённый результат не повторяется.
- Hashes адаптера и синтетических тестов обновлены в reuse-manifest.
  Проверка S23: 10 passed. Полный профильный прогон и контрактные проверки ещё
  не завершены; нативная доставка, Docker и VM113 не проверялись. Реальных
  отправок и изменений рабочих серверов не было; VM112 не включалась.

## 1.0.76 — 2026-11-26, Europe/Moscow

- E1/S23: окончательная обработка исключения при сверке pre-click proof теперь
  явно сбрасывает proof и ведёт в unknown; отсутствие доказательства не становится
  подтверждённым отказом до отправки и не вызывает повтор транспорта. SHA исходника
  обновлён в reuse-manifest.
- Checks: профильный набор — 360 passed, 11 skipped (DSN изолированной БД не заданы);
  тесты S23 — 10 passed; Ruff и py_compile прошли. Package check закреплённого
  контракта ещё выполняется отдельным шагом. Живой транспорт не вызван, рабочие
  серверы не менялись, VM112 не включалась.

## 1.0.77 — 2026-11-26, Europe/Moscow

- E1/S23: проверен неизменённый контрактный пакет recipes-v1: 39 embedded
  examples, 4 hash vectors, 68 HTTP operations, 12 native bindings, 42 roles,
  16 schema vectors, 282 schemas, 15 task types и 13 route edges; platform-v1
  содержит 8 контрактов. Все пять source hashes S23 совпали с reuse-manifest.
- Для блока подтверждены: профильный набор 360 passed / 11 skipped без
  изолированных DB DSN, 10 S23 focused passed, Ruff, py_compile и diff check.
  Реальный транспорт не включён; отправок и серверных изменений не было.

## 1.0.78 — 2026-11-26, Europe/Moscow

- E1/S23: техническая спецификация теперь отделяет реализованный source-level
  BrowserWorker adapter 0.15.28 от отсутствующих runtime wiring, S06 durable
  client, S22 relay, VM113 проверки и независимой MAX readback. Зафиксировано,
  что `published_unverified` не является подтверждением доставки. Запись уточняет
  ранее перечисленные ограничения без объявления live интеграции.
- Реальный браузерный transport не запускался. Синтетические и контрактные
  проверки кода указаны в предыдущих changelog entries; рабочие серверы не менялись.

## 1.0.79 — 2026-11-26, Europe/Moscow

- E1/S23: добавлен `C05BrowserAssets` поверх готового `ReceptAssetStore`. Снимок
  медиа читается через S06 чанками с проверкой хеша, EOF, длины, MIME и полного SHA.
  Квитанция ограничена 128 KiB, сохраняется как restricted `delivery_evidence` и
  pin-ится S06 в `publishing`; локального ключа подписи нет. `BrowserNativeAdapter`
  теперь принимает bridge единым объектом. Manifest обновлён семью SHA.
- Checks: C05/S23 — 13 passed, Ruff прошёл. Docker/VM113 acceptance и live service
  не запускались; реальные отправки и изменения рабочих серверов отсутствуют.

## 1.0.80 — 2026-11-26, Europe/Moscow

- E1/S23+C05: общий полный профильный набор после C05 bridge — 363 passed,
  11 skipped без отдельной тестовой PostgreSQL. S23/C05 — 13 passed; Ruff,
  py_compile, рецептурный package check, manifest SHA и diff check прошли.
- Ограничение остаётся прежним: integration выполнена через synthetic C05/worker,
  а не через Docker или VM113; реальных отправок и изменений рабочих серверов нет.

## 1.0.81 — 2026-11-26, Europe/Moscow

- E1/S23: recipes-v1 1.3.1 расширяет caller ACL только для `state.inspect_binding`
  (S23 read); создание, продление и отзыв binding остаются у S04. `S03PreclickGuard`
  повторно сверяет активный grant/fence и consumed effect у C03 непосредственно
  перед click, а также сроки binding/lease/permit. Любое расхождение или ошибка
  чтения блокирует click. Factory использует только 0.15.28 и теперь сам создаёт
  guard из обязательного S03 client, исключая production-подмену на разрешающий callback.
- Проверки: 365 profile passed, 11 DB skips без отдельного DSN; 33 focused;
  Ruff/py_compile и генерация контрактов прошли. Итоговый manifest check ещё
  повторяется после последней записи хешей. Docker/VM113 не подключены; реальных
  отправок и обновления работающих серверов нет.

## 1.0.196 — 2026-11-26, Europe/Moscow

- VM113: точный pinned E1 image digest подтвердил metadata/import `max-postiz-agent 0.15.28`; штатный `editorial-agent --help` завершился кодом 0. Dockerfile/compose platform слоя продолжает наследовать только image 0.15.28; root checkout исходников более старой версии не использовался для runtime smoke.
- Проверки: `docker image inspect`; изолированные disposable containers `pip show`, import/version; нативный entrypoint smoke с `--pull=never`, `--network none`, read-only rootfs, ресурсными лимитами, без capabilities и без привилегий. Никакие API, БД, миграции, recovery или отправки не запускались.
- Ограничения: это базовый E1 image smoke, не Docker build/acceptance полного платформенного стека, PostgreSQL, моделей или сетевой интеграции. SSH по-прежнему недоступен; использован QGA. VM112, рабочие серверы, сеть и диски не менялись; внешних отправок нет.

## 1.0.208 — 2026-11-27, Europe/Moscow

- Для E4 NEWS добавлено детерминированное `news-update-review-v1` предложение
  по exact-identity обновлению: lineage предыдущих наблюдений и хешей,
  текущий снимок, changed fields, digest профиля и evidence свежести. `updated_at`
  проверяется и используется для freshness; устаревшие обновления остаются
  только retrospective review. Обновление не допускается к подготовке/публикации.
- Исправлены тестовая дедупликация с динамическим временем и SHA изменённых
  NEWS-файлов в reuse-manifest.
- Проверки: NEWS focused — 61 passed, 6 PostgreSQL cases skipped; Ruff,
  compileall прошли. Первый полный profiles suite: 423 passed, 14 skipped,
  1 failed на устаревшем SHA манифеста; повторный запуск требуется.
- Ограничения: DB acceptance пропущена без `EDITORIAL_NEWS_TEST_DSN`; VM113,
  publisher и внешние отправки не использовались; E4 не завершён.

## 1.0.209 — 2026-11-27, Europe/Moscow

- После review усилены NEWS update lineage checks: исторические snapshots
  пересчитываются против observation_id/text_hash/canonical URL; watermark
  берётся только из exact-identity наблюдений. Старый first-seen материал не
  использует свежее updated_at для подготовки, включая default-clock store path.
- Добавлены регрессии на tampered history, cross-source watermark, default clock
  и границы TTL 7200/7201 секунд; reuse-manifest SHA синхронизированы.
- Проверки exact 0.15.28: полный profiles suite — 430 passed, 14 skipped без
  PostgreSQL DSN, 1 Starlette/httpx warning; NEWS subset — 67 passed, 6 skipped;
  Ruff и compileall прошли.
- Ограничения: PostgreSQL DB acceptance и runtime на VM113 не выполнены;
  publisher и внешние отправки не запускались. E4 остаётся незавершённым.

## 1.0.210 — 2026-11-27, Europe/Moscow

- Добавлен единый synthetic A07 сценарий: три источника → общий event → exact
  update с lineage трёх observations → истёкший update только для retrospective
  review. Текст не становится eligible для подготовки или свежей публикации.
- Обновлён SHA теста NEWS в reuse-manifest.
- Проверки: NEWS — 68 passed, 6 PostgreSQL skipped; весь profiles suite точной
  версии 0.15.28 — 431 passed, 14 skipped, 1 deprecation warning; Ruff,
  compileall и source-hash smoke прошли.
- Ограничения: это offline planner acceptance, не PostgreSQL/Compose/VM113 и не
  внешняя доставка; полный E4 остаётся незавершённым.

## 1.0.211 — 2026-11-27, Europe/Moscow

- Добавлен E6 `finance_preview.py`: reused валидатор точного staged batch и
  Decimal bulletin renderer формируют детерминированный instance-scoped
  historical review receipt. В receipt входят SHA батча и политики, IDs фактов,
  conflicts, source URLs/content hashes и rights evidence; non-historical input,
  неверный digest/instance/time, дубликаты, пустой match и объём выше 1000
  отклоняются. Любой результат жёстко `publishable=false`.
- Обновлены reuse manifest/README/ТЗ для нового среза и синхронизированы hashes.
  Docstring Generator добавил русскоязычные контракты NEWS URL/gates/clustering/
  update lineage без изменения поведения.
- Проверки: focused finance — 26 passed; полный `profiles` suite exact 0.15.28 —
  443 passed, 14 PostgreSQL skips без DSN, 1 существующее предупреждение
  Starlette/httpx; Ruff, compileall и `git diff --check` проходят.
- Ограничения: только synthetic historical preview; PostgreSQL/provider/runtime,
  текущие рыночные данные, approvals и публикации отсутствуют. E6/E4 и E0–E8
  в целом не приняты; VM113/рабочие серверы не менялись.

## 1.0.212 — 2026-11-27, Europe/Moscow

- Уточнены названия E6 тестов для wildcard policy, добавлены malformed SHA
  варианты и explicit source/policy/conflict evidence assertions.
- Проверки: finance subset — 28 passed; полный profiles suite exact 0.15.28 —
  445 passed, 14 PostgreSQL пропусков, 1 существующее предупреждение; focused
  Ruff/compileall, JSON и source-hash проверки прошли.
- Ограничения не изменились: только синтетический historical preview без DB,
  provider, runtime VM113, approval или публикаций.

## 1.0.213 — 2026-11-27, Europe/Moscow

- Исправлено устаревшее описание E5: C04 `normalize` уже dispatch-ит
  `RecipePortionScale/v1` через C05 по `target_servings`; scale evidence проходит
  через S08/C03 и остаётся на редакторское ревью. Тело кода не менялось.
- Синхронизированы текущие README hashes в reuse-manifest.
- Проверки: 22 recipe scale/rules asset/S08 claim-commit теста прошли на exact
  0.15.28; `git diff --check` прошёл.
- Ограничения: это сверка документации и синтетических тестов; полный DB,
  Docker и live workflow E5 остаются незавершёнными.

## 1.0.214 — 2026-11-27, Europe/Moscow

- E6 preview дополнительно блокирует facts с `received_at > batch.checked_at`;
  точное равенство допускается. Повторная ревизия подтвердила, что receipt
  не может датироваться раньше входящих фактов.
- Проверки exact 0.15.28: finance subset — 28 passed; profiles — 445 passed,
  14 PostgreSQL skipped, 1 warning; Ruff/compileall прошли; code review без
  actionable замечаний.
- Ограничения: синтетический offline preview; DB/provider/VM113 runtime и
  публикаций нет.
