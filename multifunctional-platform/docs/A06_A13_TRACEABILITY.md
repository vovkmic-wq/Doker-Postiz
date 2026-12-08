# Трассировка приёмки A06–A13

## Обновление A09 — 8 декабря 2026 года, Europe/Moscow

На VM113 настоящий Postiz 2.26.0 с агентом 0.15.28 подтвердил через штатный
вход и reload точные записи одобренной синтетической ревизии рецепта из C03.
Сверены резерв и два слота, их цели MAX и Telegram. До входа в Postiz
отдельное чтение восстановленной PostgreSQL подтвердило связь обоих слотов
с тем же снимком S10 и доказательствами C05. В сценарии использовались
синтетические ответы моделей. Квитанции и ограничения описаны в
[регламенте нативной приёмки](../deployment/e6/NATIVE_ACCEPTANCE.md).
Допуск реального источника, реальная модельная оценка для него и очередь
публикаций Postiz в эту проверку не входили.

Исторический проверенный code baseline: 29 ноября 2026, Europe/Moscow; branch
`codex/multifunctional-platform-e0`, HEAD `1c1e2a1`. Этот baseline содержит
кодовую часть, на которой получены приведённые ниже результаты; последующие
изменения в этой матрице и reuse manifest документационные. Матрица связывает критерии
`TECHNICAL_SPEC.md` с локальными тестами и отдельными runtime receipts.
«Локально пройдено» и отдельный runtime-срез не означают, что весь критерий или
этап принят.

На текущем source-срезе exact pinned 0.15.28 полный synthetic набор
`profiles` + `deployment/e8` завершился: **1141 passed, 33 skipped, 1 existing
Starlette/httpx deprecation warning**; Ruff, `py_compile` и `git diff --check`
прошли. NEWS RU focused набор дал 24 passed. Skips требуют disposable PostgreSQL
DSN/service fixtures или Windows symlink capability. Эта проверка локальная;
native PostgreSQL ACL/migration, Docker/runtime и VM113 acceptance она не доказывает.

Предыдущий source-срез `bf30dac` (E1 wheel guard) и его показатели 1,102 passed,
33 skipped, E1 guard 7 passed сохранены отдельной
[исторической копией](history/A06_A13_TRACEABILITY-bf30dac.md). E2 suite
80 passed/3 skipped относится к закреплённому snapshot `build-source-20261125`,
а не к этому текущему HEAD. Все строки ниже сохраняют точную область исторических
runtime receipts и ограничения соответствующих приёмок.

| ID | Уже имеющиеся тесты и evidence | Что ими доказано | Что остаётся до полного gate |
| --- | --- | --- | --- |
| **A06** RSS/API/HTML, смена страницы, 429, hostile source | `profiles/test_news_filter.py`, `test_news_poll_runner.py`, `test_news_poll_snapshot.py`, `test_news_poll_reconciliation.py`, `test_news_poll_container.py`; полный local suite. E4 synthetic replay на VM113: 100 sources, 1,000 distinct items, 1,000 outcomes success, detection p95 20.06 s. | Локальные парсер/filter/cursor/reconciliation контракты и отдельная synthetic throughput цепочка. | Replay не заменяет отдельные приёмочные случаи RSS/API/HTML, смену содержимого, ограниченный backoff, malicious redirect/SSRF и видимое отставание на текущем интегрированном Compose stack. Не включать глобальный обход источников. |
| **A07** cluster новости и update факта | `profiles/test_news_events.py`, `test_news_store.py`, `test_news_poll_worker.py`. На VM113 28 ноября прошла отдельная disposable PostgreSQL A07: 5 observations, 1 cluster, 3 independent publishers, `external_actions=0`. | Транзакционный synthetic срез дедупликации/связи update с кластером и сохранения истории. | Это не полная E4 приёмка, не длительная работа коллектора и не разрешение внешней публикации. Остальные source freshness/TTL/update пути сверить на текущем образе. |
| **A08** неопределённые права и изменившиеся условия | `profiles/test_recipe_source_rights.py`, `test_recipe_candidate_preview.py`, `test_recipe_jsonld_parser.py`, `test_media_asset_adapter.py`, `test_generated_media_c05_qa.py`; полный local suite. | Synthetic fail-closed проверки для отдельных текстовых/медиа proofs, hashes и preview; unpublished candidates остаются `publishable=false`. | Нет единого runtime-доказательства актуальности условий и прав для NEWS/recipe/finance/media на точных источниках, URL-разделах и каждом использовании. Полные перепечатки/медиа без подтверждённой политики не допускаются. |
| **A09** пересчёт рецепта, cup/масса, температура | `profiles/test_recipe_portion_scale.py`, `test_recipe_normalizer.py`, `test_recipe_translation_output.py`, `test_recipe_rules_asset.py`; E5 VM113 S08/C07 synthetic normalizer smoke подтвердил четыре порции, удвоение ингредиента и точную conversion map. | Отдельный runtime numeric-normalization срез и локальные детерминированные проверки чисел/единиц. | Полный рецепт S04→S08→S03/S06/PostgreSQL, перевод, независимая проверка, права на текст и медиа, календарь/резерв и их восстановление ещё не приняты вместе. |
| **A10** finance date/currency/percentage-point | `profiles/test_finance_facts.py`, `test_finance_preview.py`, `test_finance_bulletin.py`, `test_finance_batch.py`, `test_finance_store.py`. В полном regression finance DB test пропущен без отдельного DSN; historical preview всегда `publishable=false`. `deployment/e6/NATIVE_ACCEPTANCE.md` фиксирует синтетическое нативное чтение с Postiz 2.26.0 и PostgreSQL 17.11 на VM102. | Локальные Decimal, freshness/conflict, исторический preview, серверная изоляция и браузерный read-back до и после отзыва прав. | Открыты допуск актуального поставщика, проверка лицензии и полная штатная точка входа текущего экземпляра на VM113. |
| **A11** воспроизводимость тренда часа/суток | `profiles/test_trend_scoring.py`, `test_trend_selection.py`, `test_trend_store.py`, `test_trend_score_runner.py`; synthetic unit coverage в полном regression. Feed collection и DB-bound runner требуют отсутствующие DSN и были пропущены. | Детерминированная формула на фиксированных observations, политика отбора, идемпотентность и сохранение истории на локальных фикстурах. | Не подтверждены актуальные разрешённые live observations, регион/coverage в production источниках, PostgreSQL replay и повторный score из сохранённого реального набора. Популярность нельзя выводить из synthetic данных. |
| **A12** image/video generation и QA | `profiles/test_media_generation_runner.py`, `test_media_generation_worker.py`, `test_media_video_generation.py`, `test_media_video_qa.py`, `test_media_qa_runner.py`, `test_media_asset_adapter.py`. На VM113 выполнен один synthetic Wan CPU video job: MP4 полностью декодирован и прошёл byte QA, OOM 0, cgroup peak 9,663,680,512 B. | Локальные job/QA контракты и отдельный pinned CPU video inference срез на synthetic job. | Не принята полная тренд→разрешённый asset/model→budget/deadline→generation→provenance/C05→independent QA цепочка для image и video. Текущий результат остаётся `review_only`, `rights=unknown`, `publishable=false`; совместная A22 нагрузка отсутствует. |
| **A13** потеря ответа генератора | `profiles/test_media_generation_runner.py`, `test_media_generation_store.py`, `test_media_generation_worker.py`. VM113 synthetic crash/reconcile r9: worker убит после одного принятого POST; restart сверил exact remote job ID, записал `submitted`, replay не создал второй POST. | Отдельный crash-recovery срез сохраняет durable claim и не повторяет неизвестную генерацию. | Использовался локальный HTTP fixture и placeholder model/workflow pins. Это не подтверждает reconciliation с одобренным production Comfy workflow/весами и реальным результатом A12; весь E7 остаётся открытым. |

## Обновление A10 и A11 — 1 декабря 2026, Europe/Moscow

На VM102 запущены тесты из `47daf6c` с установленным пакетом агента
`0.15.28` и PostgreSQL 17.11. PostgreSQL работал без сети, тестовый процесс
имел только loopback и подключался через Unix socket. Временный контейнер
и socket удалены.

- **A10.** Прошли 75 тестов, включая реальные отдельные логины записи и
  чтения финансовых фактов, отсутствие доступа к чужому экземпляру, конфликт
  котировок, повтор и неизменяемость истории. JUnit SHA-256
  `f9b79f175fd7f7265ea91c6e206541eaad854e74f394c3f396442cc0b09d996e`.
  На VM102 также пройден браузерный тест панели и контроллера с инструментами
  Postiz 2.26.0. Подтверждены права, reload и отказ при отзыве источника.
  Нативный браузерный маршрут Postiz 2.26.0 на VM102 также подтвердил
  чтение из PostgreSQL, reload, 404 чужого экземпляра и сохранение
  исторических оценок после отзыва прав на свежее событие. Обе квитанции
  указаны в `deployment/e6/NATIVE_ACCEPTANCE.md`. Открыты допуск актуального
  поставщика и проверка штатной точки входа полного экземпляра на VM113.
- **A11.** Прошли 42 теста, включая зарегистрированный scoring, восстановление
  оценки и отбора из сохранённого снимка, конкурентный CAS, cooldown и
  отказ чужому экземпляру. Проверен общий RSS-сборщик NEWS, рецептов и
  трендов с отдельными журналами. JUnit SHA-256
  `93766d0d2cb3757ede7319069378d52352fc61913a444e6996c0f467a48d17a6`.
  Открыта приёмка актуальных источников, регионов и покрытия.

## Безопасный порядок следующей приёмки

1. Не запускать VM113 runtime нагрузку, пока D12 72-hour observer активен.
2. После D12 сначала закрыть общий A22 ресурсный gate и актуальный Docker/runtime
   baseline; затем выполнять каждую disposable PostgreSQL, Compose, модельную и
   browser проверку с точными версиями и pinned artifacts.
3. Для любого внешнего эффекта сохранить отдельную точную авторизацию и read-back;
   E9 и реальные публикации не входят в эту матрицу.

Runtime receipts лежат в ignored `data/`, не входят в исходный архив. Ссылки на
конкретные runbooks и границы runtime evidence находятся в `deployment/e4/README.md`,
`deployment/e5/README.md`, `deployment/e7/VM113_A13_CRASH_RECONCILE.md` и
`deployment/e7/comfy-cpu/README.md`.

## Обновление A12 и G2 — 6 декабря 2026, Europe/Moscow

- Исторический синтетический MP4 Wan с SHA-256 `90f8f8c3992af42808563f713ea1daf3fdaf63f51478eb9735c83d11f20a08c7` снова полностью декодирован на 0.15.28. Технический результат — `video_bytes_verified`. Независимый просмотр всех девяти кадров отклонил материал по редакционному качеству из-за размытия, слабой динамики и плохо различимого парусника. Файл остаётся закрытым с `publishable=false`. Квитанции `e7-wan-historical-private-byte-qa-replay-20261206.json` и `e7-wan-historical-private-visual-verdict-20261206.json` в `data/check-runs`.
- Собран новый worker 0.15.28 с SHA-256 ID `b40f588de96a9250172e5e7f892f265e0af70c820c929ff98487aaa17da0399d`. Проверка без сети подтвердила блокировку исполнения точного G2-задания. Изолированная регрессия PostgreSQL 16.15 прошла 88 тестов, включая права записи и хронологию журнала. Полная цепочка G2 с отдельным допуском, результатом генерации, происхождением и независимым QA пока открыта.
