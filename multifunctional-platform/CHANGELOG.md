## 1.3.1355 — 2026-12-08, Europe/Moscow

- E7, агент 0.15.28. На VM113 восстановлен проверенный по SHA-256 синтетический архив журнала генерации. Изолированный штатный контейнер подтвердил `submit_unknown`, три события и неизменность истории при повторе claim. Временная БД удалена, запросов к генератору не было.

## 1.3.1354 — 2026-12-08, Europe/Moscow

- E6, агент 0.15.28. На VM113 восемь проверок свежего XML Банка России прошли на одноразовой PostgreSQL 16.15 с доступом только через loopback. XML и тест сверены по SHA-256. Регулярный сбор не включался, временные контейнеры удалены.

## 1.3.1353 — 2026-12-08, Europe/Moscow

- E6, агент 0.15.28. Зафиксирована проверка свежего XML Банка России: 54 записи разобраны, три инструмента импортированы и прочитаны в изолированной PostgreSQL 16.15 с тестовой политикой, восемь проверок прошли. Повтор и отзыв тестовых прав сохранили историю. Регулярный маршрут Finance на VM113 и публикации не включались.

## 1.3.1352 — 2026-12-08, Europe/Moscow

- E7, агент 0.15.28. В изолированной PostgreSQL 16.15 восстановлен синтетический журнал `submit_unknown` с точной историей из трёх событий и отказом повторной попытке. Отдельно прошли 44 Linux-теста C05. Общая квитанция восстановления для G2 и запуск генерации остаются открытыми.

## 1.3.1351 — 2026-12-08, Europe/Moscow

- E5, агент 0.15.28. В матрице A09 учтено сквозное синтетическое подтверждение S10/C05 → C03 → штатная панель Postiz на VM113. Сверены ревизия, резерв и оба слота. Реальный источник, ответы моделей для него и очередь публикаций не проверялись.

## 1.3.1350 — 2026-12-08, Europe/Moscow

- E5, агент 0.15.28. На VM113 проведена нативная браузерная сверка Postiz 2.26.0 с восстановленной C03 и точной квитанцией одобренной синтетической ревизии S10/C05. Совпали резерв, два слота и соответствие целей до и после reload, чужой профиль вернул 404. Временная сеть удалена, сервисы остановлены. Публикаций и внешних запросов не было.

## 1.3.1349 — 2026-12-08, Europe/Moscow

- E5/E6 Recipes, агент 0.15.28. Одобренный PostgreSQL S10/S19/S20 тест получил opt-in экспорт read-only expected receipt с точными reserve/slot IDs, revision, per-slot targets и snapshot hash; обычные pytest запуски не пишут файл. Существующий native Postiz 2.26.0 browser smoke сверяет те же строки через RecipeSchedule/v1 до и после reload. Legacy planner fixture явно помечен `planner-fixture-no-s10`. Целевой pytest: 2 passed, 3 skipped (PostgreSQL DSNs отсутствуют; Windows не сохраняет POSIX mode bits). Ruff и `git diff --check` прошли. Live readback не запускался; общий C03 backing store нужно подтвердить отдельно.

## 1.3.1346 — 2026-12-08, Europe/Moscow

- E3, агент 0.15.28. В приёмке VM113 зафиксирована сетевая проверка PostgreSQL четырёх тестовых редакций: 4 собственных подключения прошли, 12 перекрёстных отклонены, опубликованных портов БД нет. SQL в этой проверке не выполнялся. Боевой сбор и публикации в неё не входили.

## 1.3.1270 — 2026-12-08, Europe/Moscow

- D11, агент 0.15.28. Ревизия 10 синтетического реестра хранения учитывает две таблицы допуска RSS схемы управления. Для обеих сохраняется действующая политика защищённых данных control plane. Рабочий реестр и VM113 не менялись.
- Windows: 276 тестов хранилища прошли, 33 пропущены из-за платформенных ограничений.

## 1.3.1268 — 2026-12-08, Europe/Moscow

- D11, агент 0.15.28. На VM113 одноразовый контейнер измерил Postiz и Elasticsearch через два прямых read-only монтирования. Штатный счётчик вернул один общий том Docker. Модуль v2 подключался временно; постоянная конфигурация VM113 не менялась. Linux-прогон метрик компонентов и томов: 16 тестов прошли.

## 1.3.1267 — 2026-12-08, Europe/Moscow

- E8 NEWS RU 0.15.28. На VM113 пересобран образ RSS-сборщика, сверены SHA-256 контекста и модуля. Из одноразового контейнера прочитаны три разрешённые ленты, URL вне списка отклонён. Хеши условий трёх лент подтверждены отдельно. Постоянный RSS-сбор и запись в рабочую БД не запускались.

## 1.3.1266 — 2026-12-08, Europe/Moscow

- D11: `storage-component-layout-v2` добавляет необязательный `scan_mount` для отдельных read-only component binds. Компонентный путь проходит штатную проверку `storage_mount_identity`; device bind обязан совпасть с device его owning `volume_id`. Общая ёмкость по-прежнему измеряется один раз, `scan_mount` не попадает в snapshot rows, поведение layout v1 сохранено.
- Проверка: `test_storage_component_metrics.py` — 5 passed; целевой Ruff прошёл. Изменений live VM и collector config/signature не выполнялось.
- Ограничение: v2 поддержан только `storage_component_metrics`; `storage_class_metrics` и G2 `trend_storage_preflight` остаются на v1. Применение в подписанном config требует нового reviewed config pin.

## 1.3.1265 — 2026-12-07, Europe/Moscow

- D11, агент 0.15.28. В Docker-образ наблюдателя добавлен отсутствующий модуль `storage_mount_identity.py`. Пересборка на VM113 прошла, четыре хеша модулей совпали с исходниками. Одноразовый запуск прочитал байты и inode двух томов и отклонил неверное устройство. Добавлена регрессия упаковки. Постоянный наблюдатель и подписанный допуск пока не запущены.

## 1.3.1264 — 2026-12-07, Europe/Moscow

- D10: добавлен read-only `verify_owner_generation_pair` для двух canonical Ed25519 receipts source/restored. Проверяются отдельно закреплённый authority public key, owner-lock/fence/checkpoint/instance/profile, role, общий deployment hash, независимые и различающиеся source/restored runtime hashes, restore receipt SHA, source receipt linkage и независимый sequence floor. Возвращаются SHA-256 точных canonical raw receipts как generation values. Runtime digest трактуется как точный environment identity readback и сам по себе не доказывает изолированный restore. Signer, admission и persistence отсутствуют.
- Проверка: `test_storage_owner_generation.py` — 20 passed, включая синтетические подписанные случаи wrong authority root, runtime digest mismatch и повторяющийся source/restored runtime. Целевой Ruff прошёл. Использовались только синтетические тестовые ключи. VM и внешние действия не запускались.
- Ограничение: floor caller-supplied и не предотвращает rollback; identity readback не заменяет проверку изолированного restore; authority provisioning, signed boundary issuance и runtime admission не выполняются.

## 1.3.1263 — 2026-12-07, Europe/Moscow

- D10/E8, агент 0.15.28. На VM113 прошла изолированная репетиция захвата, возобновления писателя и чтения из восстановленной тестовой PostgreSQL. Полный `scripts/check.py --postgres` прошёл все девять этапов: 8 719 тестов прошли, 43 пропущены, ошибок нет. Рабочий захват и допуск VM113 ещё не выполнены.

## 1.3.1262 — 2026-12-07, Europe/Moscow

- D10, агент 0.15.28. В WSL прошёл 21 тест квитанции захвата и блокировки писателей. Дампы двух синтетических баз сняты под одной блокировкой и восстановлены с SQL read-back в отдельной PostgreSQL 16.15. Квитанция осталась неподписанной. Рабочий захват VM113 не выполнялся.

## 1.3.1261 — 2026-12-07, Europe/Moscow

- D10: добавлен `capture_checkpoint_components` как локальный entry helper поверх кооперативного maintenance lock и writer fence. Выполняет точный caller-supplied component set, фиксирует UTC before/after каждого callback через fence checks и сохраняет нормализованные native facts с SHA-256. Возвращает только `captured_unsigned`; generation evidence отсутствует, caller authorization не проверяется.
- Проверка: синтетические случаи покрывают complete set, неполный план, callback failure, восстановление writer, отказ при сбое восстановления и откат времени между компонентами. Linux suite должен подтвердить crash/lock и fencer семантику; real VM, ключи и отправки не использовались.
- Ограничение: независимые owner-generation anchors, production maintenance-lock integration и подписанная boundary остаются не реализованы. Package remains 0.15.28.

## 1.3.1260 — 2026-12-07, Europe/Moscow

- D10, агент 0.15.28. В документации закреплён результат изолированной репетиции захвата под блокировкой, возобновления писателя и чтения строки из отдельно восстановленной PostgreSQL 16.15. Синтетическая репетиция охватила один компонент; рабочая граница VM113 не подписывалась.

## 1.3.1259 — 2026-12-07, Europe/Moscow

- D10, агент 0.15.28. Изолированная Docker-репетиция PostgreSQL 16.15 подтвердила остановку через штатный SIGINT, код 0 и готовность того же контейнера после возобновления. Временный контейнер и том удалены, рабочие контейнеры VM113 проверены только чтением.

## 1.3.1258 — 2026-12-07, Europe/Moscow

- D10, агент 0.15.28. Добавлена файловая блокировка согласованных захватов вокруг штатной остановки писателей. В изолированном WSL прошли 16 тестов, включая конкуренцию, гибель владельца процесса и подмену файла блокировки. Ruff прошёл. В рабочем захвате VM113 блокировка ещё не применялась.

## 1.3.1257 — 2026-12-07, Europe/Moscow

- E8 NEWS RU 0.15.28. В документации закреплён отчёт 22 успешных тестов хранилища на временной PostgreSQL 16.15. Подтверждены атомарность записи наблюдения и курсора, история опроса и откат при ошибке. Проверка локальная, постоянный RSS-сбор на VM113 ещё не подтверждён.

## 1.3.1256 — 2026-12-07, Europe/Moscow

- E3, агент 0.15.28. На временной PostgreSQL 16.15 прошёл ранее пропущенный тест авторизации владельца, истории и CAS, изоляции профилей и уникальности владельца адресата. Отчёт JUnit закреплён в инструкции E3. Проверка локальная, VM113 не изменялась.

- D10: добавлен persistent Linux `flock` maintenance-lock context с crash release, проверкой inode каталога/файла и без unlink; он оборачивает существующий multi-project Docker writer fence для кооперативных lifecycle callers.
- Проверка: родительский изолированный WSL-прогон `test_checkpoint_capture_coordinator.py` и `test_checkpoint_writer_fence.py` — 15 passed. Локальный Windows запуск Linux-only lock tests не выполнялся. Изменения не развёртывались; signed boundary/production lock integration и owner generations не подтверждены.
- Ограничение: кооперативный локальный lock действует только для участников, использующих тот же path. Авторитетные owner-generation anchors и независимая подпись boundary остаются отдельной работой. Package remains 0.15.28.

## 1.3.1255 — 2026-12-07, Europe/Moscow

- D10: документирован точный отсутствующий интерфейс координатора свежего захвата VM113. Существующие observer/publisher locks не выдают право maintenance lock; helper writer fence не предоставляет auditable fence ID или owner generations. Определена точка интеграции вокруг `hold_checkpoint_writers_multi` и обязательные авторитетные входы; production coordinator не заявляется как реализованный.
- Проверка: read-only сопоставлены `checkpoint_writer_fence.py`, `storage_coordinated_recovery.py`, `run_storage_observation_cycle.py`, `_publication_lock` и D10 контракт. Код и тесты не менялись; VM/Docker, подпись и внешние действия не запускались.
- Ограничение: продолжение реализации требует authoritative maintenance-lock adapter и источника owner-generation/fence evidence; generations не синтезировались.

## 1.3.1254 — 2026-12-07, Europe/Moscow

- NEWS RU 0.15.28. Зашифрованный внешний архив общего захвата VM113 проверен по SHA-256 и размеру, затем расшифрован только в памяти Windows. SHA-256 расшифрованных 112 834 байт совпал с квитанцией общего захвата. Доступ из Linux-наблюдателя и подписанная граница восстановления пока не подтверждены.

## 1.3.1253 — 2026-12-07, Europe/Moscow

- NEWS RU 0.15.28. Через QGA сверены три кластера PostgreSQL и их сети; подготовлен локальный черновик 24 табличных привязок. В инструкции зафиксировано отсутствие контейнеров наблюдателя и RSS-сборщика и отсутствие подтверждённого монтирования внешнего архива в Linux-наблюдателе.

## 1.3.1252 — 2026-12-07, Europe/Moscow

- NEWS RU 0.15.28. Сверены идентификатор снимка и SHA-256 архива между квитанциями захвата и внешнего восстановления VM113. В инструкции перечислены сведения, которые нужны из журнала координатора для подписи границы восстановления.

## 1.3.1251 — 2026-12-07, Europe/Moscow

- NEWS RU 0.15.28. В изолированной копии WSL прошли все 7 тестов издателя манифеста, включая запись через Linux CLI, запрет перезаписи и обнаружение смены каталога вывода. Использованы тестовые ключи. Для VM113 боевой допуск ещё не выпущен.

## 1.3.1250 — 2026-12-07, Europe/Moscow

- Добавлен offline CLI для выпуска `storage-cycle-pins-v2` только по hash-pinned `storage-cycle-pins-approval-v1` и ровно семи JSON-документам. Проверяются точные SHA исходных байтов, scope/image/sequence/UTC validity, policy key ID, отдельные pin-authority key ID и fingerprint, совпадение PEM private key с доверенным Ed25519 public key, каноническая подпись и штатный verifier. Output создаётся no-follow и атомарно без перезаписи; при изменении inode каталога после записи результат возвращается как unknown. Ключи не генерируются.
- Проверка: `test_storage_cycle_pins_issue.py test_storage_cycle_pins.py` — 13 passed, 1 Linux-only CLI integration skip на Windows. Ruff и `git diff --check` прошли. Синтетический builder roundtrip проверен; staged/production keys, VM, Docker и реальная подпись не использовались.
- Ограничение: Linux CLI/output integration требует отдельного локального Linux rerun; approval SHA должен поступать из независимого утверждённого канала. Package remains 0.15.28.

## 1.3.1249 — 2026-12-07, Europe/Moscow

- NEWS RU 0.15.28. В инструкции VM113 описано восстановление подписи через переносимый PEM. Локальная тестовая подпись подтверждает соответствие пары. Перенос на второе устройство и установка доверия на VM113 ещё не подтверждены.

## 1.3.1248 — 2026-12-07, Europe/Moscow

- NEWS RU 0.15.28. В runbook описаны подключение Postiz с другого компьютера или телефона по обычному LAN DNS и HTTPS, отдельная проверка обоих типов устройств и восстановление доступа к ключу подписи при смене компьютера. DNS-проба Windows вернула «DNS-имя не существует», HTTPS завершился без HTTP-ответа. Новые устройства и восстановление ключа пока не проверялись.

## 1.3.1247 — 2026-12-07, Europe/Moscow

- NEWS RU 0.15.28. Подтверждены идентичность выделенного бота, точный канал и право публикации Telegram чтением Bot API из VM113 через Happ. Запрос отправки не выполнялся. Подключение рабочего контейнера отправителя остаётся открытым.

## 1.3.1246 — 2026-12-07, Europe/Moscow

- Подтверждён запуск тестового NEWS Postiz на восстановленном `/uploads` на VM113. Сверены квитанция тома, образ, две внутренние сети, пауза до запуска и состояние в браузере после reload. Хеши профиля совпали, внешних отправок не было.
- Результат относится к одному синтетическому профилю на стеке 0.15.28. Три остальных профиля с восстановленными томами остаются открытыми.

## 1.3.1245 — 2026-12-07, Europe/Moscow

- Повторный запуск миграции для точной схемы v8 теперь повторно проверяет ACL четырёх управляемых функций и отклоняет неучтённый прямой `EXECUTE`, не выполняя DDL, GRANT/REVOKE или изменение `schema_meta`. Добавлена PG-регрессия с лишней ролью: вызов завершается fail-closed, а `proacl`, тело функции и хеш/версия схемы остаются неизменными.
- Проверка: целевой набор `test_registry.py test_profiles_api.py test_poll_admission_assertions.py` на disposable PostgreSQL 16.15 — 67 passed, 2 Windows skips (`O_NOFOLLOW`), 1 предупреждение Starlette/httpx.
- Ограничение: проверены локальные синтетические БД; production DB/VM не затронуты. Package remains 0.15.28.

## 1.3.1244 — 2026-12-07, Europe/Moscow

- На VM113 проведена репетиция штатной миграции реестра 0.15.28 с v5 на v8 на восстановленной копии с ролями и правами без паролей.
- Подтверждены код 0, точный SHA схемы v8 и неизменность одного экземпляра и пяти ревизий. Рабочий реестр остался на v5. Боевой допуск и отправка остаются открытыми.

## 1.3.1243 — 2026-12-07, Europe/Moscow

- Подтверждено выполнение SQL чистой схемы реестра v8 на закреплённом образе PostgreSQL 16.15 в одноразовом контейнере VM113. Проверены SHA-256 файла после передачи, код выполнения, откат транзакции и отсутствие контейнера после завершения. Временный файл удалён.
- Проверка относится к DDL коммита `4a2aeb5` (0.15.28). Миграция копии заполненной БД, боевой допуск и публикации не выполнялись.

## 1.3.1242 — 2026-12-07, Europe/Moscow

- Исправлена PostgreSQL 16 несовместимость NEWS control registry: live schema v8 считает ключи через `jsonb_object_keys`, parenthesizes `CASE`-выражения и квалифицирует изменяемую assertion-строку. Исторические v5/v6/v7 DDL и SHA-256 snapshots сохранены неизменными; добавлены hash-pinned прямые миграции v5/v6/v7→v8, CLI-команды и fail-closed проверка прямых ACL и эффективных прав worker/issuer перед фиксацией версии схемы. Синтетические проверки покрывают повторный init/migration, out-of-band grants, сохранение старых NULL receipts, точную привязку запроса, issuer→lease, rollback/concurrency и паузу.
- Проверка: на PostgreSQL 16.15, в disposable `editorial_control_test`, `test_registry.py test_profiles_api.py test_poll_admission_assertions.py` — 67 passed, 2 skips (Windows не предоставляет `O_NOFOLLOW`), 1 предупреждение Starlette/httpx. CLI `--help`, Ruff для четырёх затронутых Python-файлов и `git diff --check` прошли. Независимый CLI smoke на свежей disposable PG16.15 DB под non-superuser `profile_control` подтвердил direct v5→v8 и повторную штатную инициализацию (`PROFILE_CONTROL_SCHEMA_READY:v8`).
- Ограничение: миграции проверены только на одноразовых локальных БД PostgreSQL 16.15; production DB и живой профиль не изменялись. На реальном обновлении требуется проверенный backup и выбор direct migration строго по точным version/hash. Package remains 0.15.28.

## 1.3.1241 — 2026-12-07, Europe/Moscow

- E0 catalog importer now rejects duplicate JSON object keys at any nesting depth while keeping the reviewed 565-source input and deterministic disabled output unchanged. Added synthetic duplicate-key cases with each input's SHA explicitly pinned in the test, and pinned the generated candidate artifact hash to the existing value.
- Проверка: `python -m pytest multifunctional-platform/profiles/test_source_catalog_import.py -q` — 6 passed; Ruff and `git diff --check` passed. Full regression was not run or restarted; catalog/source activation and VM state were not touched.
- Ограничение: проверены синтетические duplicate-key inputs and the existing local artifact hash only; this does not change catalog admission or source permissions. Package remains 0.15.28.

## 1.3.1240 — 2026-12-07, Europe/Moscow

- E9 NEWS RU 0.15.28. В runbook уточнены входы штатного издателя и отдельно зафиксирован статус A22-N по исключению владельца.
- Повторно совпали SHA-256 четырёх исходных квитанций захвата, восстановления и монтирования. Изолированный отчёт VM113 содержит 63 успешных теста с тестовыми ключами. Боевые ключи и опубликованный снимок не подтверждены.

## 1.3.1239 — 2026-12-07, Europe/Moscow

- Обновлены текущие README и runbook NEWS RU по read-only снимку VM113 от 21:40 МСК и предпусковой проверке E9: ресурсы/тома, сетевые ограничения, разовые доступы к трём RSS URL, состояние profile/DB, модельного API и отсутствие production worker/интеграций/подписанного storage admission. Явно отмечено, что A22-N не запускался и не пройден.
- Проверка: `git diff --check` выполнен после обновления. Проверки VM были только read-only; RSS URL проверялись разовыми GET из гостевой ОС, не из worker. Нет live RSS-записи в DB, прав реальных отправителей, точного поста для согласования или отправок. Подписанный допуск не выпускался, поскольку доверенные policy-authority/observer подписи отсутствуют. Пакет остаётся 0.15.28.

## 1.3.1238 — 2026-12-07, Europe/Moscow

- Добавлена проверка `_require_path_identity` непосредственно перед детерминированными возвратами `committed` и `not_committed` из reconciliation. Изменение identity в этой границе превращает результат в `OUTCOME_UNKNOWN`.
- Проверка: целевые capacity challenge/replay/create-authorization тесты — 144 passed, 1 Windows-only skip; Ruff replay-файлов и `git diff --check` прошли. Новая регрессия инъецирует обнаружение смены identity на последней точке reconciliation и подтверждает, что последующий consume отклоняет тот же nonce.
- Ограничение: проверка является контрольной точкой по device/inode, а не атомарной привязкой открытого SQLite-дескриптора; production integration не менялась. Версия пакета 0.15.28.

## 1.3.1237 — 2026-12-07, Europe/Moscow

- Уточнена граница path identity guard в capacity replay ledger и добавлена проверка после read-back, непосредственно перед успешным возвратом. Только identity change, замеченный на контрольной точке, даёт unknown; это best-effort под неизменяемым root-owned каталогом 0700, не race-free привязка SQLite connection к inode. Исправление также явно запрещает production use без безопасной привязки пути к БД, внешнего monotonic anti-rollback checkpoint и проверенной restore/reconciliation процедуры. Эта запись уточняет формулировку предыдущей записи 1.3.1236, не изменяя её.
- Проверка: целевые challenge/replay/create-authorization suites — 158 passed, 2 skipped; полный `python scripts/check.py` прошёл все 9 этапов — 8,521 passed, 230 skipped, 0 failed (`data/check-runs/20261207T164932Z-41222e04/report.json`). Skips: Linux/POSIX/cgroup/symlink capability ограничения Windows и отсутствующий `TEST_DATABASE_URL`; Postgres режим не запускался. Ruff, форматирование и diff-check прошли. Пакет 0.15.28; VM, Docker и observer не задействованы.

## 1.3.1236 — 2026-12-07, Europe/Moscow

- Добавлены per-consume проверки identity каталога/файла по device+inode после открытия, перед commit и при сверке потерянного подтверждения; замена пути в ходе попытки возвращает unknown. Документировано production-ограничение: локальный SQLite ledger не имеет внешнего anti-rollback anchor, поэтому restore старой валидной копии блокирует дальнейшее принятие квитанций до доверенной монотонной сверки.
- Проверка: целевые challenge/replay/create-authorization suites — 158 passed, 2 skipped; один skip — path rename открытой SQLite БД недоступен на Windows, второй — Linux-only memfd/sealed descriptor executor gate. Полный `python scripts/check.py` прошёл все 9 этапов: 8,521 passed, 230 skipped, 0 failed (`data/check-runs/20261207T152741Z-dd69f517/report.json`). Skips: Linux/POSIX/cgroup/symlink ограничения Windows и отсутствующий `TEST_DATABASE_URL`; Postgres режим не запускался. Ruff и `git diff --check` прошли. Пакет остаётся 0.15.28; VM, Docker и observer не задействованы.

## 1.3.1235 — 2026-12-07, Europe/Moscow

- Ужесточена проверка отдельного capacity replay ledger: полный `sqlite_master` inventory должен точно совпадать с двумя таблицами и autoindex, любые triggers/views/лишние объекты блокируют consume. Любое исключение после начала commit проходит свежий read-back; verified возвращается только при точной записи и валидном ledger, доказанное отсутствие маркируется отдельно, невозможная/противоречивая сверка остаётся `OUTCOME_UNKNOWN`.
- Проверка: targeted capacity challenge/replay и create-authorization suites — 143 passed; новые регрессии проверяют history-deleting trigger до insert, validation error после фактического commit, валидную reconciliation и блокировку повреждённого ledger. Ruff и `git diff --check` прошли. Пакет остаётся 0.15.28.
- Ограничения: только локальный synthetic SQLite на Windows; VM, Docker, observer и Linux durability не проверялись.

## 1.3.1234 — 2026-12-07, Europe/Moscow

- Добавлен отдельный `a22n-capacity-replay-v1` SQLite ledger для атомарного consume nonce-bound capacity receipts. Durable state содержит nonce, canonical semantic payload digest, canonical envelope digest, raw envelope digest, request_id, observer/key scope и sequence; последовательность обновляется транзакционно на пару observer/key. Существующий authorization consume ledger не мигрируется и не изменяется. Результат сохраняет `nonce_bound_capacity_receipt_verified_not_authorized`; observer, signer, authorization, Docker и executor не подключены.
- Проверка: capacity challenge/replay и существующие create-authorization suites — 140 passed; Ruff для новых Python-файлов и `git diff --check` прошли. Синтетические регрессии проверяют reopen/replay, altered envelope/nonce, sequence/scope, rollback, lost commit acknowledgement с read-back через новое соединение, corrupt/unavailable DB, конкурентный consume и отсутствие consume для invalid/stale/below-floor receipts. Неоднозначный read-back выдаёт явный outcome-unknown.
- Ограничения: только локальный Windows synthetic SQLite; root-owned private Linux path, durability на VM113 и live observer не проверялись. Нет автоматического schema migration/downgrade. Пакет остаётся 0.15.28.

## 1.3.1233 — 2026-12-07, Europe/Moscow

- Добавлена текущая контрольная точка NEWS RU в README по сохранённым read-only данным VM113 от 7 декабря. Раздел отделяет локальную проверку кода от live-приёмки, фиксирует отсутствие worker/DB read-back/подписанного допуска, высокий расход RAM, неразрешённое расхождение идентичности VM и состояние A22-N; срез 1 декабря явно помечен историческим.
- Проверка: документ сверён с последними доступными записями runbook; `git diff --check` прошёл. VM и серверы не проверялись повторно и не менялись; RSS-сбор и отправки не запускались. Пакет 0.15.28.

## 1.3.1232 — 2026-12-07, Europe/Moscow

- Добавлен изолированный nonce-bound VM113 capacity verifier: challenge v1 с 256-битным nonce и TTL до 30 секунд; signed receipt v2 включает SHA-256 точных байтов challenge и проверяет Ed25519 по отдельно owner-pinned ключу, раздельные observer/key identities, последовательность, canonical Base64 и envelope digest, replay nonce/digest, policy/plan/runtime hashes, guest/Docker identity, точные mounts и byte/inode floors. Filesystem coverage переиспользует E8 inventory validator; challenge provenance обеспечивает вызывающий код, replay snapshots обязательны, но не атомарно consume-ятся.
- Добавлены статические Draft 2020-12 схемы challenge/receipt и synthetic regression tests. Проверка после независимых code/security reviews: targeted suite — 50 passed; полный `python scripts/check.py` — 8,521 passed, 230 skipped, 0 failed, все 9 этапов прошли (отчёт `data/check-runs/20261207T133228Z-29a065b7/report.json`). Skips: недоступные на Windows Linux/POSIX/cgroup/symlink capabilities и отсутствие `TEST_DATABASE_URL`; Postgres режим не запускался. Ruff и `git diff --check` прошли. Verifier не создаёт подписи, не связывается с observer, не хранит replay state, не подключён к executor; allowlist пуст. VM, Docker, authorization, VM102 v1 и VM113 v3 не менялись; live measurement не выполнялась. Пакет 0.15.28.

## 1.3.1231 — 2026-12-07, Europe/Moscow

- Документирован остаточный TOCTOU capacity gate: проверка внутри consume повторно валидирует прежние байты, но не делает новое измерение. Для A22-N оставлен пустой executable allowlist до появления nonce-bound observer, durable receipt digest, финального pre-create замера и ограничения конкурирующих writers.
- Проверка: A22-N authorization/executor/capacity tests — 161 passed, 1 Linux-only skip; RSS issuer tests — 27 passed, 7 PostgreSQL/Windows skips. Full `scripts/check.py` report 20261207T113129Z-af98a572 — 8,521 passed, 230 skipped, 0 failed on the same code; it predates only this documentation clarification. Current `git diff --check` passes. VM/runtime не менялись; package 0.15.28.

## 1.3.1230 — 2026-12-07, Europe/Moscow

- A22-N schema versions are now immutable artifacts: VM102 v1 remains unchanged, historical VM113 v2 is preserved separately, and VM113 v3 uses its own static JSON Schema for capacity bindings.
- Проверка: targeted A22-N tests — 161 passed, 1 Linux-only skip; полный `scripts/check.py` — 8,521 passed, 230 skipped, 0 failed, все 9 этапов успешны (`data/check-runs/20261207T113129Z-af98a572/report.json`). Skips: PostgreSQL DSN не задан, Linux/POSIX и symlink-возможности недоступны на Windows. Ruff и `git diff --check` прошли. VM/runtime не менялись; live delivery не проверялась. Пакет 0.15.28.
## 1.3.1229 — 2026-12-07, Europe/Moscow

- Связан signed point-in-time capacity verifier с VM113 create authorization/executor через новый schema v3. Owner-signed runtime-binding pin-ит observer key; authorization фиксирует SHA policy и точные bytes последней квитанции. Проверка выводит filesystem coverage из owner-bound mount inventory и сверяет root, Docker data root, bind sources, guest boot, daemon и observer. Перед durable consume и внутри callback повторно валидируются подписи, freshness и byte/inode floors. VM102 v1 контракт не изменён; executable allowlist остаётся пустым.
- Проверка: targeted `test_a22n_create_authorization.py`, `test_a22n_create_executor.py`, `test_a22n_capacity_receipt.py`: 160 passed, 1 Linux sealed-descriptor skip на Windows; Ruff и `git diff --check` прошли. Только синтетическая локальная проверка; VM113, Docker, observer key и live A22-N не запускались.
- В том же наборе RSS admission issuer отклоняет повторяющиеся JSON-ключи до валидации запроса; регрессия проверяет конфликтующий `source_id`. Проверка issuer: 27 passed, 7 skipped без PostgreSQL DSN и Windows `O_NOFOLLOW`; Ruff и `git diff --check` прошли.
- Ограничения: нужна независимая Linux review, live measurements от штатного подписанного observer и связывание v3 bundle с актуальным prestart owner workflow; текущая реализация не делает A22-N executable.

## 1.3.1228 — 2026-12-07, Europe/Moscow

- В VM113 access page добавлен client-side route conflict из read-only `Find-NetRoute`: Windows выбирает `remote-laptop` (metric 0), хотя есть Wi-Fi route `10.20.30.0/24` через `10.20.30.93` (metric 256). Это вероятное, но не доказанное объяснение Edge/Playwright timeout без bind и не server failure. Зафиксированы неизменённые маршруты и успешный curl с Wi-Fi bind.
- Проверка: `git diff --check`; маршруты, VM, сертификаты и runtime не менялись. Версия 0.15.28.

## 1.3.1227 — 2026-12-07, Europe/Moscow

- Обновлены VM113 access page и NEWS RU runbook по переданному read-only Wi-Fi HTTPS probe: 307/200/200, `ssl_verify_result=0`, точный Windows Root CA thumbprint и leaf file SHA-256. Зафиксировано, что `--ssl-no-revoke` понадобился после `CRYPT_E_NO_REVOCATION_CHECK`; revocation status не проверен. Результат не считается визуальной проверкой браузером или подтверждением с других устройств; Root CA без Name Constraints нельзя экспортировать/распространять.
- Проверка: `git diff --check`. VM, сертификаты, Windows store и runtime не менялись; live probe не повторялся. 0.15.28.

## 1.3.1226 — 2026-12-07, Europe/Moscow

- Fail-closed systemd action больше не остаётся active после успешного oneshot: повторные periodic guard failures могут снова запустить конфликтующее действие и остановить relay. Добавлена регрессия для отсутствия `RemainAfterExit`.
- Проверка: целевой `test_news_ru_vm113_https.py` — 28 passed; Ruff и `git diff --check` прошли. VM/runtime не менялись, код 0.15.28.

## 1.3.1225 — 2026-12-07, Europe/Moscow

- README, prompt, agent.md, TECHNICAL_SPEC и D12 runbook помечают прежнее «VM113 без NIC» как историческую запись/предложение и сохраняют расхождение с read-only Proxmox `net0=vmbr113`; фактические guest routes/egress не утверждаются без отдельного read-only read-back. Предыдущий зелёный полный прогон обозначен как исторический, добавлен актуальный результат.
- Проверка: полный локальный `scripts/check.py` на коде 0.15.28 — 8,521 passed, 230 skipped, 0 failed; девять этапов успешны. PostgreSQL пропущен без test DSN; POSIX/Linux и symlink проверки ограничены средой Windows. VM113 и production RSS не проверялись.

## 1.3.1224 — 2026-12-07, Europe/Moscow

- LAN relay теперь требует активный guard timer и проверяет точную семантику nftables ACL до bind порта 443. Остановка timer связывает остановку relay; периодический отказ guard запускает отдельный конфликтующий fail-closed unit без shell-зависимости от вызова `systemctl`.
- Проверка: целевой `test_news_ru_vm113_https.py` — 28 passed; Ruff и `git diff --check` прошли. VM/runtime не менялись; код 0.15.28.

## 1.3.1223 — 2026-12-07, Europe/Moscow

- Исправлено окно гонки NEWS poll admission: shared snapshot lock удерживается на стороне poll worker от финальной issuer admission до durable lease claim. Добавлен focused regression, моделирующий попытку publisher заблокировать snapshot между assertion и commit lease; unknown/retry semantics не изменены.
- Проверка: targeted pytest по admission, worker, storage admission и container контрактам — 79 passed, 9 skipped (`EDITORIAL_CONTROL_TEST_DSN` отсутствует; Windows не поддерживает POSIX no-follow/symlink проверки); Ruff прошёл. Полный `scripts/check.py`, PostgreSQL gate и VM/runtime не выполнялись; версия 0.15.28.

## 1.3.1222 — 2026-12-07, Europe/Moscow

- Закреплён одобренный SHA-256 входного каталога 565 источников в генераторе кандидатов; изменённый каталог требует обновления pin после проверки. Некорректные endpoint/evidence URL теперь блокируются, а не теряются при преобразовании.
- Проверка: целевой `test_source_catalog_import.py` — 4 passed; Ruff и `git diff --check` прошли. Все источники сохранены как disabled/unverified, без сетевого опроса и активации; VM113, БД и реальные отправки не менялись. Код 0.15.28.

## 1.3.1211 — 2026-12-07, Europe/Moscow

- Независимо повторены целевые тесты NEWS poll admission, storage mount identity, worker Compose и runner после закрытия двух блокеров: 91 passed, 8 skipped; Ruff и `git diff --check` прошли.
- Пропуски: отдельная PostgreSQL test DB отсутствует (`EDITORIAL_CONTROL_TEST_DSN`), Windows не поддерживает POSIX no-follow/permission проверки. Запущен отдельный финальный полный `scripts/check.py`; Docker image build, VM113 и runtime остаются непроверенными. Версия агента 0.15.28.

## 1.3.1210 — 2026-12-07, Europe/Moscow

- Исправлена import closure required storage admission: mount identity helpers перенесены в dependency-light модуль, включённый в worker/issuer images. Удалено неявное подтягивание `storage_volume_metrics`, governance CLI и retention proposal, включая внешнюю `findmnt` dependency. SPB overlay наследует строго `/run/news-source-policy.json` и не позволяет host env переопределить путь.
- Проверка: targeted pytest — 40 passed, 2 Windows skips для symlink creation; Ruff и `git diff --check` прошли. Manifest v5 фиксирует hashes двух Dockerfiles и каждого COPY input, 0.15.28 guards, обязательные `/proc` metadata и отсутствие зависимости от findmnt. Image build и runtime `/proc` readback не выполнялись; рабочие контейнеры не менялись.

## 1.3.1209 — 2026-12-07, Europe/Moscow

- Уникализированы номера новых changelog-записей после обнаружения прежней записи с тем же номером; старые записи не переписывались. Повторная локальная проверка затронутых файлов: 90 passed, 8 Windows/PostgreSQL skips; Ruff и `git diff --check` прошли.
- Полный `scripts/check.py` (8 521 passed, 230 skipped) относится к снимку до последних hardening-правок; его необходимо повторить для полного текущего diff. PostgreSQL gate, VM113 и runtime-приёмка не подтверждены. Код версии 0.15.28.

## 1.3.1208 — 2026-12-07, Europe/Moscow

- Compose healthcheck admission issuer заменён с inline token `read_text`/urllib на scoped CLI helper. Helper использует безопасное descriptor-чтение токена и client без redirects; проверяется только instance-specific issuer alias.
- Проверка: targeted security/Compose tests — 12 passed, 3 Windows skips на непереносимых O_NOFOLLOW/POSIX mode checks; Ruff и `git diff --check` прошли. Полный check оставлен владельцу; VM, сеть, БД и runtime не менялись, секреты не выводились, пакет 0.15.28.

## 1.3.1207 — 2026-12-07, Europe/Moscow

- NEWS admission bearer redirect отвергается до повторного запроса; 3xx возвращает отдельный bounded protocol error. Token и DSN issuer/client читаются ограниченным однократным чтением через `O_NOFOLLOW`/`fstat`, без path `lstat`/`read_text`. Public-key fd сверяется с `lstat` по device/inode и проверяется на regular file, размер, владельца и отсутствие group/world write.
- Проверка: targeted security tests — 10 passed, 3 skipped на Windows только для неподдерживаемых O_NOFOLLOW/POSIX mode checks; Ruff и `git diff --check` прошли. Полный check отложен владельцу; без VM, сети, БД и runtime, версия 0.15.28.

## 1.3.1204 — 2026-12-07, Europe/Moscow

- Runbook разделяет однократный разрешённый preflight `spb-governor-news` (точный relay, URL/terms hash, poll permission revision 1) от неработающего постоянного сборщика: preflight не создавал production observation/cursor и не активировал расписание. Каталог 565 остаётся отдельно отключённым.
- Проверка: сопоставлены production receipt и разделы runbook; `git diff --check` прошёл. Только документация, без VM, сети, Docker, БД или отправок; агент 0.15.28.

## 1.3.1203 — 2026-12-07, Europe/Moscow

- Исправлена неточная формулировка VM113 runbook: отдельный timer для RSS не требуется, так как `news_poll_runner` использует долгоживущий цикл. Worker Compose отсутствует; production admission, активная конфигурация источника и подтверждённая DB-запись остаются необходимыми.
- Проверка: сверено с runner/Compose и production read-only receipt; `git diff --check` прошёл. Только документация, без VM/runtime/БД и внешней сети; агент 0.15.28.

## 1.3.1202 — 2026-12-07, Europe/Moscow

- Добавлены ссылки на inert-каталог 565 источников в профильный README и E8 runbook; указаны точные SHA-256 входа и generated candidate artifact. Источники остаются выключенными, а доступ, права, свежесть и допустимость сбора не считаются подтверждёнными.
- Проверка: `git diff --check` прошёл; изменена только документация. Live polling, база, VM и отправки не выполнялись. Полный текущий `scripts/check.py` ещё не завершён; версия агента 0.15.28.

## 1.3.1201 — 2026-12-07, Europe/Moscow

- Зафиксирован результат завершившегося `scripts/check.py` session 65579: 8 521 passed, 230 skipped, 0 failed, 1 Starlette/httpx deprecation warning; прошли все девять этапов отчёта. Продолжительность — около 75 минут. Полный JUnit не включает новые `test_poll_admission_assertions.py` и `test_source_catalog_import.py`, поэтому он относится к предыдущему снимку.
- Проверка: report `data/check-runs/20261206T233307Z-9dbdeca0/report.json`, JUnit `tests.xml`; skips — без `TEST_DATABASE_URL`/PostgreSQL и из-за Linux/POSIX/symlink ограничений Windows. Для нового source catalog целевой тест текущего снимка: 2 passed. PostgreSQL gate и VM/runtime acceptance остаются открыты. Пакет 0.15.28.

## 1.3.1200 — 2026-12-07, Europe/Moscow

- Каноническая запись после параллельного добавления записей с одинаковым номером 1.3.1199: импорт сохраняет все list-valued URL и индексы, включая alternate VK/MAX и regional pages; 565 кандидатов disabled/unverified. Candidate SHA-256 `b896f1e1b3282bdf5cdd1cfb501999597e3fdae36854d26bcefa8bdbe566e29a`. Исторические записи не переписывались; текущая запись имеет новый уникальный номер.
- Проверка: целевой pytest — 2 passed; Ruff, независимый review и генерация с разными hash seeds подтвердили результат. Полный session 65579 оставался активен примерно на 94% и стартовал до этих файлов; он не доказывает текущий полный снимок. Никаких сетевых/VM/runtime изменений; пакет 0.15.28.

## 1.3.1199 — 2026-12-07, Europe/Moscow

- Уточнение к 1.3.1198: полный `scripts/check.py` ранее был запущен (session 65579, `data/check-runs/20261206T233307Z-9dbdeca0`) и на 03:39 МСК продолжался примерно на 75%. Он стартовал до каталога кандидатов и не покрывает последние правки; завершённого полного отчёта для текущего working tree пока нет.
- Проверка: прочитан активный pytest session и его текущий `tests.log`; прогон не перезапускался и не останавливался. Новая запись исправляет статус проверки без переписывания предыдущей истории.

## 1.3.1199 — 2026-12-07, Europe/Moscow

- Исправлена потеря list-valued URL в inert каталоге: `alternate_vk`, `alternate_max`, `regional_pages` сохраняются в исходном порядке с field/index provenance; региональные страницы обозначены как reference-only. Тест сравнивает URL по всем импортируемым полям каждой из 565 строк.
- Проверка: целевой pytest — 2 passed; Ruff прошёл. Добавлены 25 URL из list fields; источники остаются disabled/unverified, сеть, VM, runtime и полный check не запускались. Candidate SHA-256 `b896f1e1b3282bdf5cdd1cfb501999597e3fdae36854d26bcefa8bdbe566e29a`; версия 0.15.28.

## 1.3.1198 — 2026-12-07, Europe/Moscow

- Добавлен детерминированный inert import каталога СПб/ЛО: исходный JSON сохранён побайтно, 565 строк преобразованы в отключённые кандидаты с исходными ID, SHA-256 строк, URL и историческими датами проверки. Ни один URL не запрашивался; все права, допуски и polling выключены.
- Проверка: целевой pytest — 2 passed; генератор дважды выдаёт одинаковые байты и проверяет 565 записей без сети. Свежесть, права и доступность источников не проверялись; активный профиль и `schemas/sources.json` не менялись. Полный `scripts/check.py` не запускался по поручению; версия пакета 0.15.28.

## 1.3.1197 — 2026-12-07, Europe/Moscow

- В E8 эксплуатационный runbook добавлен точечный read-only снимок Proxmox UI: VM113 running, 15 GiB RAM allocated, 10.37 GiB used (69.12%), CPU 7.02% of 2 vCPUs; VM112 stopped. Отделено от guest PSI/OOM/inode и workload A22-N acceptance.
- Проверка: данные прочитаны из Proxmox UI; VM/контейнеры/сети и база не менялись, реальных отправок не было. Полный `scripts/check.py` ещё выполняется и не покрывает последние правки. Пакет остаётся 0.15.28.

## 1.3.1196 — 2026-12-07, Europe/Moscow

- Усилен NEWS RSS admission path: отдельный issuer выдаёт durable lease receipt только после проверки подписанного допуска; worker проверяет привязанный instance endpoint и использует отдельную внутреннюю Compose-сеть с фиксированным RFC1918 IPv4 bind. Render-план хеширует оба Compose-файла и overlay, закрепляет уникальный Compose project и содержит read-only preflight проверки сетевых пересечений. Потеря или невалидность receipt блокирует fetch.
- Проверка: целевой набор — 138 passed, 17 skipped (15 PostgreSQL-сценариев без `EDITORIAL_CONTROL_TEST_DSN`, 2 symlink-сценария недоступны на Windows); `docker compose config -q` и статическая проверка topology прошли, published ports отсутствуют; `git diff --check` прошёл. Полный `scripts/check.py` запущен до последних правок и не подтверждает текущий снимок; PostgreSQL gate и VM runtime не выполнены. На VM113 текущий production admission и worker отсутствуют; RSS-сбор и отправки не запускались. Пакет остаётся 0.15.28.

## 1.3.1195 — 2026-12-07, Europe/Moscow

- Добавлен отдельный Compose overlay для read-only bind mount регионального SPB HTTPS socket (`/run/news-spb-source`), чтобы poll-worker мог использовать изолированный маршрут `.11` без публикации портов, секретов или изменения сетей. Добавлена статическая проверка overlay.
- Проверка: профильные Compose-тесты — 3 passed; `git diff --check` прошёл. Полный `test_news_poll_container.py` дал 5 passed / 1 failed: Windows-тест admission lock завершился `STORAGE_ADMISSION_LOCK_UNSUPPORTED`; новый тест overlay прошёл. Read-only QGA/SQL подтвердили VM113 running, VM112 stopped, DB `paused=true`, revision 1, source cursor rows 0, Postiz integrations 0; отдельный Telegram Bot API read вернул `administrator`/`can_post_messages=true`, MAX не подтверждён. Полный `scripts/check.py` остаётся в работе. Overlay и RSS-worker на VM113 не развёртывались: подписанного storage admission нет, сбор и запись в production БД не запускались. Реальных публикаций не было; версия агента 0.15.28.

## 1.3.1194 — 2026-12-07, Europe/Moscow

- Добавлен строгий Python verifier LAN ACL на PVE: анализируется полный JSON ruleset, ровно одна таблица/цепочка и два ordered verdicts с точными интерфейсом, адресами и портом; отклоняются лишние правила/цепочки, изменение условий/verdict, ошибка nft/JSON. Runbooks явно отмечают, что усиленный helper ещё не развернут, а активный на PVE guard остаётся прежней fragment-check версией.
- Проверка: targeted `test_news_ru_vm113_https.py` — 26 passed, включая mutation verdict, extra rules, изменённые interface/source/destination/ports, chain/order, nft error, пустой/битый JSON, timeout и динамические handles/counters; `ruff check`, `compileall`, helper format-check прошли. Полный `scripts/check.py` пока выполняется. Новый helper на PVE не установлен; out-of-band изменение nftables имеет до 5 секунд задержки обнаружения, перед ручной заменой таблицы relay останавливается. Реальных отправок не было; агент 0.15.28.

## 1.3.1193 — 2026-12-07, Europe/Moscow

- Добавлен fail-closed guard PVE для Postiz LAN relay: 5-секундный timer проверяет наличие ACL на `vmbr0`/`10.20.30.0/24`, разрешающего правила и deny для остальных источников. При нарушении relay останавливается; после восстановления ACL запускается снова. Уточнена инструкция о сертификатном доверии на новых устройствах.
- Проверка: `test_news_ru_vm113_https.py` — 8 passed; контролируемое удаление ACL остановило relay, восстановление nftables вернуло relay и guard timer в active. Полный `scripts/check.py`, браузерный UI readback и подключение второго клиента ещё не подтверждены. Отправок не было, VM112 и рабочие серверы не менялись; версия агента 0.15.28.

## 1.3.1192 — 2026-12-07, Europe/Moscow

- VM113 Postiz доступен из LAN через `https://10.20.30.142/`. PVE ACL привязан к `vmbr0` и `10.20.30.0/24`; TLS relay запущен как `postiz-relay` с минимальной capability, лимитами 32 соединения/300 секунд. Compose overlay очищает host-port mappings, оставляя `127.0.0.1:443` штатному socket bridge. Полный nginx runtime config теперь сохранён в `deployment/e8/nginx.news-ru-vm113-lan.conf`; публичный leaf и SHA внесены в deployment. Документация описывает сертификат, маршрут клиента и откат.
- Проверка: 7 целевых тестов прошли; VM113 Compose config прошёл тихий render, Postiz пересоздан только с тем же закреплённым image ID и стал healthy; `/auth` и API ответили HTTP 200 по Wi-Fi интерфейсу. Полный `scripts/check.py`, browser UI readback и отдельный клиент не проверены. У владельца Windows route table перекрыт VPN, нужен `/32` маршрут с правами администратора. Установленный в его профиле широкоспектральный CA не распространять; direct-leaf trust на других ОС не подтверждён. Реальных публикаций не выполнялось, VM112 и рабочие серверы не менялись.

## 1.3.1191 — 2026-12-06, Europe/Moscow

- NEWS poll worker держит общий snapshot lock publisher-а от финальной `check_storage_admission("new_collection")` до durable poll lease commit; feed/license HTTP выполняется уже после release. Точная bounded receipt записывается в immutable `source_poll_lease_events`. Добавлен явный registry schema v5→v6 переход с receipt-bearing lease-функцией; существующая история lease events сохраняется без переписывания, а poll-роли теряют право на прежний receipt-less lease entry point.
- Проверка: targeted `test_news_poll_worker.py`, `test_storage_admission.py`, `test_registry.py` — 56 passed, 12 skipped (10 PostgreSQL cases: `EDITORIAL_CONTROL_TEST_DSN` отсутствует; 2 symlink cases недоступны на Windows). Ruff, `compileall` и `git diff --check` прошли. PostgreSQL migration execution и full suite в этом срезе не запускались; VM/runtime/Docker не трогались. Пакет остаётся 0.15.28.

## 1.3.1190 — 2026-12-06, Europe/Moscow

- Задокументированы подтверждённые точки доступа Proxmox и VM113, состояние сетевой изоляции, UFW и PVE relay-портов в `docs/VM113_ACCESS.md`; ссылка добавлена в README. Пароль, токены и закрытые ключи в Git не помещались.
- Проверка: read-only SSH к Proxmox, `qm config 113`, API списка VM-firewall rules, nftables и QGA guest `id`/UFW/listeners. Изменений VM, сетевых правил, VM112 и рабочих серверов не выполнялось. Это инвентаризация, не приёмка production.

## 1.3.1189 — 2026-12-06, Europe/Moscow

- Для всех production Compose consumers в `required` mode добавлены обязательные deployment pins `STORAGE_ADMISSION_DEVICE` (`major:minor`), `STORAGE_ADMISSION_MOUNT_ROOT` и `STORAGE_ADMISSION_DIRECTORY_INODE`; reader проверяет их до чтения policy/snapshot/ready, а lock/data проверяются на тот же текущий mount ID. Publisher использует descriptor-relative `O_NOFOLLOW` операции и теперь закрывает dirfd даже при ошибке создания/открытия lock. Admission bind mounts фиксируют `create_host_path: false`.
- Targeted profile suite: 152 passed, 20 skipped, 1 warning. Skips: Linux-only mount/flock/path races и symlink creation unavailable на Windows. Ruff, `compileall` и `git diff --check` прошли. Offline full-merge regression остановилась до render на ранее существовавшем runtime provenance drift `profiles/news_prepare_runner.py` (manifest SHA `bca24a…`, current bytes `d35cd2…`); он не менялся в этом срезе. Compose source hash regression прошла; полный candidate snapshot/effective-config receipt не подтверждён. Manifest остаётся `incomplete`, production pins не выданы; runtime/VM не запускались. Пакет остаётся 0.15.28.

## 1.3.1188 — 2026-12-06, Europe/Moscow

- Reader и snapshot publisher теперь применяют единый Linux private-directory gate непосредственно на `.snapshot.lock`: no-follow descriptor walk каждого компонента, trusted owner/mode parent chain, финальный euid-owned `0700` каталог и сравнение всей цепочки dev/inode до/после flock. Проверки publisher+consumer дополняют lock mode/owner/inode validation и отклоняют replacement пути даже при сохранённом inode lock.
- Добавлены synthetic first-publish success и failure-before-ready после snapshot rename; readiness остаётся удалённой при ошибке. Проверки: два targeted profile-модуля — 18 passed, 12 skipped на Windows из-за Linux-only flock/path-security сценариев; Ruff, `py_compile`, `git diff --check` прошли. Полный check перед этим изменением: 8,521 passed, 230 skipped, 0 failed; повторно не запускался. Версия 0.15.28, production/runtime admission и publisher на VM не запускались.

## 1.3.1187 — 2026-12-06, Europe/Moscow

- Синхронизированы D10/D11 storage docs: `.snapshot.lock` теперь описан вместе с обязательной приватностью admission-каталога (`0700`, owner UID publisher/consumer), trusted parent-chain проверкой и закреплённой directory/mount identity до операций lock. Инвентарь общего окна фиксирует admission path отдельно и сохраняет C05 как самостоятельный обязательный checkpoint component.
- Обновлены D10_D12_STORAGE_GOVERNANCE, TECHNICAL_SPEC, profiles README, agent.md и IMPLEMENTATION_PROMPT. Проверка — сверка текста с текущим publisher diff; тесты не запускались. Не заявляется implementation/runtime acceptance, VM/receipt/runtime не менялись.

## 1.3.1186 — 2026-12-06, Europe/Moscow

- Усилен D11 snapshot publisher: `.snapshot.lock` проверяется на обычный файл, владельца текущего пользователя, точный режим `0600` и совпадение inode между именем и открытым дескриптором до/после flock. Первый lock создаётся через `O_CREAT|O_EXCL` с проверкой созданного inode; unsafe существующие файлы отклоняются. Добавлены cross-platform проверки метаданных и Linux-only lifecycle regressions. Версия агента 0.15.28 не менялась. Целевой модуль и полный `scripts/check.py` ожидают завершения; подписанные production-входы VM113 отсутствуют, live публикация не выполнялась.

## 1.3.1185 — 2026-12-06, Europe/Moscow

- Проверены signed A22-N capacity policy/receipt validator, plan-bound expected filesystem inventory, exact-int VMID/path guards и offline regression suite. Targeted: 69 passed. Полный `python scripts/check.py`: 8,521 passed, 230 skipped, 0 failed; все этапы включая diff-check прошли. Отчет: `data/check-runs/20261206T151128Z-86905f4f/report.json`. Пропуски — Linux/POSIX-only проверки, symlink privilege на Windows и отсутствующая отдельная PostgreSQL test DB; это не подтверждает Linux runtime или live VM. Исполнительный gate остаётся пустым: внешний inventory и trust keys не имеют закреплённого live adapter, validator не подключён к prestart/executor. VM113, D12 и отправки не трогались.

## 1.3.1184 — 2026-12-06, Europe/Moscow

- Ужесточена standalone capacity validation: `vmid` требует точный integer 113, canonical filesystem paths отклоняют NUL/C0/DEL. JSON Schema уточняет integer VMID и базовую форму path; полную cross-field, signature, freshness, inventory и reserve validation выполняет Python validator. Обновлены E8 README и TECHNICAL_SPEC. Тесты не запускались, executor/prestart не подключён.

## 1.3.1183 — 2026-12-06, Europe/Moscow

- Дополнен standalone A22-N capacity validator: обязательный внешний plan-bound expected filesystem inventory exact-сверяется с signed policy, включая полный перечень путей, `/`, Docker data-root, UUID/device/mountpoint и ограничения canonical/overlap paths. Это блокирует omission root/Docker/DB-WAL/archive mounts только при условии полноты внешнего inventory; источник inventory пока не аутентифицирован, поэтому prestart/executor не подключены и gate пуст. Обновлены schema и docs. Тесты не запускались.

## 1.3.1182 — 2026-12-06, Europe/Moscow

- Добавлены signed A22-N capacity policy/receipt contract и standalone fail-closed validator: проверяются точные policy/plan hashes, свежесть двух последовательных наблюдений, observer/guest boot/Docker identity, уникальные filesystem identities, свободные байты и inode против значений подписанной policy. Возвращаемый SHA-256 относится к точным байтам последнего receipt и предназначен для будущей signed authorization binding. Добавлены описание в E8 README и TECHNICAL_SPEC. Проверки не запускались по согласованию API с test writer; тесты ещё не исполнены. В текущий prestart/executor validator не подключён, executable plan statuses пусты: отсутствуют утверждённые текущий live measurement adapter и trust-key interface. VM, стеки и отправители не запускались.
- Добавлены offline targeted tests для подписанной A22-N capacity preflight квитанции: Ed25519 и exact raw SHA, freshness, observer/guest/Docker identity, mount UUID/device/path, отдельные byte/inode floors, неполное покрытие и пустой executable allowlist. Production code не менялся. Тесты намеренно не запускались по координации.

## 1.3.1181 — 2026-12-06, Europe/Moscow

- Read-only QGA `timedatectl` VM113 около 17:48 МСК: synchronized=yes, NTP active, Europe/Moscow, RTC not local. Offset-to-PVE/source receipt отсутствует; A22-N clock preflight остается незакрытым. No VM or network changes.

## 1.3.1180 — 2026-12-06, Europe/Moscow

- Read-only `docker system df` на VM113: images 209/71 active, 69.17 GB size / 24.04 GB reclaimable; containers 333/22 active, 740.1 MB / 737.3 MB reclaimable; volumes 167/122 active, 5.953 GB / 128.8 MB reclaimable; build cache 2,004/0 active, 43.38 GB / 370 MB reclaimable. Reported reclaimable space is not a deletion plan; no prune/remove action was run. Root filesystem remains 96% full and A22-N is not accepted.

## 1.3.1179 — 2026-12-06, Europe/Moscow

- Свежий read-only QGA срез VM113 около 17:40 МСК: видны NEWS RU/Postiz и сервисы профилей 0.15.28. `df /`: `/dev/sda1` 120,791,536 KiB, свободно 5,270,928 KiB, 96%; `df /srv/max-postiz-e1`: `/dev/sdc` 51,290,592 KiB, свободно 7,781,888 KiB, 85%; `df /srv/editorial-containers`: `/dev/sdb` 164,029,204 KiB, свободно 39,343,960 KiB, 75%. Root volume near-full prevents safe 72-hour A22-N start until reviewed and remediated. Срез не является A22-N или production acceptance. VM не менялась, отправок не было.

## 1.3.1178 — 2026-12-06, Europe/Moscow

- Записан свежий read-only инвентарь VM113 из Proxmox UI (`10.20.30.142`, VE 9.2.32): running, 2 vCPU, 15 GiB RAM, диски 120/160/50 GiB и `net0` на `vmbr113`; сводка около 17:24 МСК показывала адреса гостя `198.19.64.2` и `198.18.26.33`, использование 9.59 GiB RAM и 11.78% CPU. Отдельный read-only QGA-запрос через PVE node shell около 17:27 МСК (`qm agent 113 ping && qm agent 113 get-osinfo`) подтвердил доступность QGA, Ubuntu 24.04.5 LTS (Noble, x86_64) и kernel 6.8.0-147-generic. Это supersedes прежнее утверждение об отсутствии `net0` только для текущего наблюдения. Проверены только QGA ping/get-osinfo: guest exec/Docker, guest routes/egress, каналы, NTP и A22-N не проверены. VM/сеть не менялись; `qm help guest` не использовалась для мутаций, VM112 не включалась. Код и тесты не менялись.

## 1.3.1177 — 2026-12-06, Europe/Moscow

- NEWS prepare связывает финальную admission проверку и durable claim общим Linux shared flock с эксклюзивным publisher `.snapshot.lock`. Проверяются существование, regular-file identity, owner/mode и отсутствие конкурирующей публикации; lock не создаётся reader-ом. Compose storage observer работает как `10001:10001`, совпадая с NEWS consumers. Документы обновлены на состояние 6 декабря; 565 файловых источников отмечены как кандидаты, не подключённые/не проверенные на VM113; 150 — исторический неполный счёт. Targeted pytest: 78 passed, 6 skipped; Ruff, compileall и diff-check прошли. JUnit: `data/check-runs/news-prepare-shared-lock-20261206-final/junit.xml`. Три теста реального `flock` отложены на Linux, два symlink cases ограничены Windows, PostgreSQL integration test пропущен без отдельной БД. Advisory lock защищает только writers publisher protocol; прямые host edits могут его обойти. Агент 0.15.28; стенды и отправки не запускались.

## 1.3.1176 — 2026-12-06, Europe/Moscow

- NEWS prepare повторно проверяет подписанный runtime storage admission прямо перед durable claim и блокирует замену policy/snapshot/ready-marker bytes. Добавлены синтетические регрессии на admission success, hard byte/inode floors, обязательный mount, snapshot/ready mutation и сбой записи claim; модель и внешние эффекты не вызываются при отказе. Targeted pytest: 61 passed, 3 skipped; Ruff, compileall и diff-check прошли. JUnit: `data/check-runs/news-prepare-storage-boundary-20261206-final/junit.xml`. Два symlink-теста пропущены из-за ограничений Windows, один PostgreSQL test — отдельная NEWS test DB не задана. Только локальные fixtures, без VM/runtime/отправок; версия 0.15.28.

## 1.3.1175 — 2026-12-06, Europe/Moscow

- Полный локальный `python scripts/check.py` прошёл на Windows/Python 3.12 для агента 0.15.28: 8 521 тест прошёл, 230 пропущено, ошибок нет. Пропуски включают Linux/POSIX, PostgreSQL QA и отсутствие `TEST_DATABASE_URL`. Docker daemon недоступен. Отчёт `data/check-runs/20261206T110657Z-e7fc7ad0/report.json`; Linux, PostgreSQL и VM113 приёмка этим запуском не подтверждены.

## 1.3.1174 — 2026-12-06, Europe/Moscow

- Рассчитана верхняя граница объёма RSS и страниц условий при трёх лентах и интервале 300 секунд. За 24 часа до 9,09 ГБ при 7,97 ГБ свободного места, за 6 часов до 2,30 ГБ до служебных резервов. Это расчёт, не фактический рост. Рабочие настройки не менялись.

## 1.3.1173 — 2026-12-06, Europe/Moscow

- Временный допуск RSS VM113 с отложенными пиками принимает свежий стартовый интервал от 30 секунд. Проверки полного покрытия, восстановления, запаса диска и подписи сохраняются. 63 целевых теста прошли локально. Боевой снимок не выпущен.

## 1.3.1172 — 2026-12-06, Europe/Moscow

- На VM113 штатный наблюдатель NEWS прочитал рабочие БД через роли только чтения. Pending, unknown и модельная очередь равны нулю. Source lag, карантин и допуск резервной копии остались недоступны. Временный контейнер удалён.

## 1.3.1171 — 2026-12-06, Europe/Moscow

- На VM113 создана отдельная роль метрик NEWS с чтением двух таблиц. Проверены запреты чтения наблюдений и изменения состояния опроса. DSN сохранён локально с правами 0600. Боевой сборщик и отправки не запускались.

## 1.3.1170 — 2026-12-06, Europe/Moscow

- На VM113 разрешён только опрос трёх лент: губернатора, Василеостровского района и Ленобласти. Боевой профиль на паузе, целей нет. На VM113 проверен рендер Compose с новым образом, двумя сокетами и обязательным допуском хранения. Контейнер сборщика не создавался.

## 1.3.1169 — 2026-12-06, Europe/Moscow

- На VM113 через Postiz BFF добавлены выключенные RSS Василеостровского района и Ленобласти. Пауза опроса подтверждена без активных leases, затем прежнее разрешение опроса губернаторской ленты восстановлено на новой ревизии. Боевой профиль на паузе, целей отправки нет.

## 1.3.1168 — 2026-12-06, Europe/Moscow

- На VM113 собран обновлённый RSS-образ 0.15.28 из закреплённого локального образа. Сверены SHA двух заменённых файлов. Изолированная проверка двух прокси прочитала 30 записей Петербурга и 20 Ленобласти, посторонние URL отклонены. Рабочий образ не заменён.

## 1.3.1167 — 2026-12-06, Europe/Moscow

- На Proxmox и VM113 установлен выделенный HTTPS-прокси Ленобласти. Межсетевой экран разрешает 198.19.64.13:443 только с адреса VM113 на vmbr113. Под UID 10001 подтверждены 20 записей RSS и SHA условий. Маршрут по умолчанию отсутствует. Источник пока выключен.

## 1.3.1166 — 2026-12-06, Europe/Moscow

- На VM113 подготовлены четыре выключенные партии из 31 официальной RSS-ленты Петербурга. Одна уже зарегистрированная лента исключена из импорта. Проверены схема профиля и SHA файла после записи. Реестр не менялся.

## 1.3.1165 — 2026-12-06, Europe/Moscow

- Проба RSS Ленобласти через временный прокси VM113 завершилась таймаутом. Привязка снята. На Proxmox подтверждено, что разрешённый диапазон HTTPS на vmbr113 оканчивается адресом .12. Правила межсетевого экрана не менялись.

## 1.3.1164 — 2026-12-06, Europe/Moscow

- На Proxmox обнаружен уже занятый адрес кандидата прокси Ленобласти. Кандидат перенесён на свободный при проверке адрес, systemd-конфигурация повторно проверена на VM113. Службы и маршруты не изменялись.

## 1.3.1163 — 2026-12-06, Europe/Moscow

- Подготовлен выключенный профиль RSS правительства Ленобласти с точной политикой и SHA условий. На VM113 прошла проверка отдельного systemd-сокета из временного каталога. Сокет не установлен, новый маршрут и опрос не запускались.

## 1.3.1162 — 2026-12-06, Europe/Moscow

- На узле Proxmox проверены официальная RSS-лента и страница условий Ленинградской области. Два HTTP 200, 20 записей и совпадающие SHA. Отдельный маршрут VM113 для домена ещё не настроен.

## 1.3.1161 — 2026-12-06, Europe/Moscow

- На VM113 штатный сборщик 0.15.28 прочитал 32 официальные RSS-ленты тремя партиями с точными разрешёнными URL. Получено 960 записей, контрольная сумма условий совпала, посторонний URL отклонён. Рабочая БД не подключалась.

## 1.3.1160 — 2026-12-06, Europe/Moscow

- Завершён полный Windows-прогон 0.15.28 с отдельным PostgreSQL, начатый в 11:59 МСК. 8686 тестов прошли, 43 пропущены, ошибок нет. Отчёт 20261206T085913Z-07a75b26; проверки позднейших правок и боевого допуска этим прогоном не подтверждены.

## 1.3.1159 — 2026-12-06, Europe/Moscow

- На VM113 штатный сборщик 0.15.28 под UID 10001 прочитал 30 записей Василеостровского района. SHA условий совпала, посторонний URL отклонён. Контейнер без сети и без рабочей БД. Источник не активирован.

## 1.3.1158 — 2026-12-06, Europe/Moscow

- На VM113 подготовлен выключенный кандидат RSS Василеостровского района с проверенной страницей условий, каталогом и разрешениями только на ссылку и пересказ. Проверена схема профиля и SHA файла после записи. Реестр и отправки не менялись.

## 1.3.1157 — 2026-12-06, Europe/Moscow

- На VM113 все 32 RSS-кандидата Петербурга сопоставлены с официальным каталогом. SHA страницы условий совпала с закреплённой политикой. Для пилота фиксируются самостоятельный пересказ и прямая ссылка, без медиа. Источники пока выключены.

## 1.3.1156 — 2026-12-06, Europe/Moscow

- На VM113 сверены 960 записей из 32 официальных RSS-лент по ссылкам и нормализованным заголовкам. Точных пересечений между лентами в снятой выборке нет. Смысловые повторы отдельно не проверялись. Реестр не менялся.

## 1.3.1155 — 2026-12-06, Europe/Moscow

- На VM113 прочитаны все 32 RSS-кандидата официального домена Петербурга из нового каталога. У одной ленты найдена новость в пределах двух часов, исходная страница открылась. Источники не активировались, отправок не было.

## 1.3.1154 — 2026-12-06, Europe/Moscow

- На VM113 помещён отдельный каталог из 150 выключенных кандидатов. 49 RSS-записей проверены по профильной схеме с неизвестными правами и пустыми разрешениями. SHA копии сверена. Активный реестр не менялся.

## 1.3.1153 — 2026-12-06, Europe/Moscow

- Сверен внешний сборщик с 0.15.28. Три файла совпали, NEWS уже использует общий код. Обновлены ТЗ, промпт, agent.md и руководство VM113. 64 целевых теста прошли локально. Каталог не активирован.

## 1.3.1152 — 2026-12-06, Europe/Moscow

- На VM113 подготовлены четыре открытых ключа допуска в отдельном каталоге. В изолированном контейнере 0.15.28 сверены SHA ключей и проверены две подписи реальных квитанций. Боевой контур не переключён, снимок не выпущен.

## 1.3.1151 — 2026-12-06, Europe/Moscow

- На VM113 в изолированном контейнере 0.15.28 прошли 63 теста временного допуска, подписи, выпуска и чтения снимка. Сеть и рабочая БД не подключались. Тестовые ключи не применялись в боевом контуре.

## 1.3.1150 — 2026-12-06, Europe/Moscow

- На Windows подписан отдельный фактический замер внешнего архива VM113 с SHA шифротекста, размером и свободными байтами тома. Linux inode для внешнего диска не подставлялись. Квитанция не является рабочим снимком допуска.

## 1.3.1149 — 2026-12-06, Europe/Moscow

- На тестовых ключах проверен выпуск снимка с отложенными пиками и пропускной способностью. Подтверждены допуск сбора при достаточном месте и отказ ниже резервного порога. 63 целевых теста прошли. Боевой снимок не выпущен.

## 1.3.1148 — 2026-12-06, Europe/Moscow

- Пробный сбор NEWS RU на VM113 допускает явно отложенные пиковые замеры только при расчётных резервах байтов и inode с запасом 25%. Текущие подписи, покрытие и восстановление остаются обязательными. 61 целевой тест прошёл. Изменение проверено локально.

## 1.3.1147 — 2026-12-06, Europe/Moscow

- Рассчитаны текущие объёмы четырёх классов данных NEWS RU, управления, агента и Postiz на VM113. Они сохранены как стартовый замер, без подмены исторических пиков. Повторный SSH read-back OMV отклонён аутентификацией.

## 1.3.1146 — 2026-12-06, Europe/Moscow

- Подписан и проверен Ed25519 индекс фактов общего захвата и изолированного восстановления VM113. Сверены SHA четырёх дампов, SHA архива и UUID Elasticsearch. Индекс не даёт операционного допуска. Штатная квитанция и снимок ещё открыты.

## 1.3.1145 — 2026-12-06, Europe/Moscow

- Подготовлены четыре раздельных ключа Ed25519 для политики, границы checkpoint, подтверждения и наблюдателя NEWS RU VM113. Приватные ключи защищены DPAPI в игнорируемом локальном каталоге, обратное чтение проверено. Ключи ещё не установлены на VM113 и не использованы для допуска.

## 1.3.1144 — 2026-12-06, Europe/Moscow

- На VM113 сверены восемь файловых привязок работающих контейнеров и измерена внешняя копия на диске D. Метрики внешнего диска получены с Windows, доступ наблюдателя VM113 к этому тому не подтверждён. Снимок не выпущен.

## 1.3.1143 — 2026-12-06, Europe/Moscow

- Подготовлено сопоставление всех 189 наблюдавшихся таблиц VM113 с классами данных по декларациям и фактическим БД. Лимиты и файловые привязки ещё не утверждены, снимок не выпущен.

## 1.3.1142 — 2026-12-06, Europe/Moscow

- На VM113 собран актуальный инвентарь 189 отношений четырёх PostgreSQL и восьми файловых путей. Табличные размеры включают индексы и TOAST. Классификация путей и отношений в подписанную политику ещё не внесена.

## 1.3.1141 — 2026-12-06, Europe/Moscow

- Квитанции общего захвата, восстановления и томов VM113 сведены в индекс допуска. Сверены SHA внешнего архива и UUID Elasticsearch. Подписанный снимок не выпускался.

## 1.3.1140 — 2026-12-06, Europe/Moscow

- На VM113 восстановлен единый внешний архив 13:18 МСК. Проверены четыре БД с ролями и ACL, Redis, файлы и 3 из 3 шардов Elasticsearch. SHA соответствуют единому манифесту. Изолированные ресурсы удалены. Формальные подписи допуска ещё открыты.

## 1.3.1139 — 2026-12-06, Europe/Moscow

- На VM113 снят общий checkpoint в окне 13:18:20–13:18:29 МСК без клиентов PostgreSQL. Три писателя возвращены, Postiz и Temporal healthy. Внешний зашифрованный архив прочитан обратно и сверен по SHA. Восстановление именно общего архива и подпись ещё открыты.

## 1.3.1138 — 2026-12-06, Europe/Moscow

- Попытка общего checkpoint VM113 остановилась до копирования на проверке состояния писателя. Исходные службы возвращены. Обновление журнала Docker healthcheck исключено из сравнения поколения. 12 целевых тестов прошли. Повторный захват ещё не выполнен.

## 1.3.1137 — 2026-12-06, Europe/Moscow

- Добавлена блокировка писателей нескольких Compose-проектов с точным возвратом служб после успеха и ошибки. 22 целевых теста прошли. На VM113 два изолированных контейнера возвращены в работу в обоих сценариях и затем удалены. Боевые службы не останавливались.

## 1.3.1136 — 2026-12-06, Europe/Moscow

- На VM113 прочитаны три дополнительные официальные RSS-ленты Петербурга через существующий HTTPS-маршрут. В ленте Василеостровского района найдена одна запись за последние два часа. Рабочий реестр и пауза отправки не менялись.

## 1.3.1135 — 2026-12-06, Europe/Moscow

- На VM113 сверены клиентские подключения к PostgreSQL перед общим checkpoint. Все 15 соединений принадлежали точным прикладным писателям и были idle. Проверка повторяется внутри окна копирования.

## 1.3.1134 — 2026-12-06, Europe/Moscow

- На VM113 сверены точные привязки трёх прикладных писателей общего checkpoint. Чтение выполнено без остановки контейнеров. Исключение остальных клиентов ещё проверяется в самом окне.

## 1.3.1133 — 2026-12-06, Europe/Moscow

- Уточнена граница штатной блокировки для общего архива VM113. 15 локальных тестов прошли. Возобновление служб после общего окна требует внешнего оркестратора. Работающие контейнеры не останавливались.

## 1.3.1132 — 2026-12-06, Europe/Moscow

- На VM113 сверены восемь активных сервисов и зафиксированы SHA трёх квитанций восстановления. Издатель снимка требует отдельное подписанное доказательство общего окна копирования. Боевой снимок не выпущен.

## 1.3.1131 — 2026-12-06, Europe/Moscow

- На VM113 восстановлен Elasticsearch из свежей внешней копии через репозиторий только для чтения. 3 из 3 шардов восстановлены, mappings совпали, индекс Temporal содержит 6 документов. Временный контейнер удалён. Снимок допуска ещё не выпущен.

## 1.3.1130 — 2026-12-06, Europe/Moscow

- На VM113 из свежей внешней копии восстановлены файлы NEWS, загрузки Postiz и Redis. Сверены SHA и содержимое файлов, Redis проверен через Unix-сокет. 53 файла репозитория Elasticsearch сверены, восстановление индекса ещё открыто. Временные ресурсы удалены.

## 1.3.1129 — 2026-12-06, Europe/Moscow

- На внешний диск сохранены актуальные Redis RDB, репозиторий нативного снимка Elasticsearch, загрузки Postiz и файлы NEWS с VM113. Проверено расшифрование и совпадение SHA. Изолированное восстановление этой копии ещё предстоит.

## 1.3.1128 — 2026-12-06, Europe/Moscow

- На VM113 из свежего внешнего архива восстановлены четыре БД PostgreSQL с ролями, владельцами и ACL. Сверены SHA архивных файлов и контрольные счётчики каталога. Три временных контейнера удалены. Redis, Elasticsearch, uploads и файлы NEWS в эту копию не входят.

## 1.3.1127 — 2026-12-06, Europe/Moscow

- На внешний диск сохранены актуальные логические дампы PostgreSQL NEWS, управления, Postiz и Temporal и роли без паролей. Архив защищён DPAPI, чтение и SHA после расшифрования подтверждены. Это копия PostgreSQL, полный внешний checkpoint и восстановление из этой копии ещё открыты.

## 1.3.1126 — 2026-12-06, Europe/Moscow

- Повторно подтверждены читаемость и точные SHA внешней копии VM113 от 5 декабря. DPAPI расшифрован в памяти. Для допуска ещё требуется актуальный внешний архив.

## 1.3.1125 — 2026-12-06, Europe/Moscow

- На тестовых ключах проверен выпуск снимка временной политики NEWS RU и его чтение штатным допуском. Подтверждены разрешение сбора при наличии места и блокировки при заполнении, подготовке, генерации и отправке. 60 целевых тестов прошли. Боевой снимок не выпущен.

## 1.3.1124 — 2026-12-06, Europe/Moscow

- Добавлена временная подписываемая политика NEWS RU на VM113 для начала сбора до замера пропускной способности. Срок до 24 часов. Подготовка, генерация и отправка заблокированы. 58 целевых тестов прошли. Снимок ещё не выпущен.

## 1.3.1123 — 2026-12-06, Europe/Moscow

- На VM113 сверены фактический Docker root, временные каталоги и tmpfs. Docker делит том с Postiz. Свободное место и inode корневого раздела измерены отдельно. Внешний архив и его восстановление ещё требуют проверки.

## 1.3.1122 — 2026-12-06, Europe/Moscow

- На VM113 сверены входы издателя снимка. Найдены только синтетические политики v1. Актуальные дампы Postiz и Temporal восстановлены в изоляции и сверены по логическому каталогу. Роли, ACL и внешнее восстановление не проверялись. Рабочий снимок ещё не выпущен.

## 1.3.1121 — 2026-12-06, Europe/Moscow

- На VM113 сверены 11 доступных на запись подключений работающих контейнеров NEWS RU, управления и Postiz. Свободные байты и inode учтены по двум файловым системам. Полный реестр ещё требует сверки Docker root, временных файлов и внешнего архива.

## 1.3.1120 — 2026-12-06, Europe/Moscow

- JSON Schema проверяет область исключения по экземпляру, профилю и окну OMV. Добавлены проверки другого окна, другого и отсутствующего SHA журнала. 57 целевых тестов прошли. Изменение проверено локально.

## 1.3.1119 — 2026-12-06, Europe/Moscow

- Исключение NEWS RU связано с идентификатором, точной длительностью и SHA-256 исходного окна OMV. 54 целевых теста прошли, включая локальный выпуск подписанного снимка и отказ при нехватке места. Боевой допуск не выпускался.

## 1.3.1118 — 2026-12-06, Europe/Moscow

- Политика storage-policy-v2 принимает подписываемое исключение до одной секунды для окна NEWS RU на VM113. 40 целевых тестов прошли. Технический допуск ещё не выпущен.

## 1.3.1117 — 2026-12-06, Europe/Moscow

- Зафиксировано решение владельца об исключении по хранилищу NEWS RU на VM113. Сверен контракт storage-policy-v2 и зафиксированы фактические границы доказательств. Технический допуск не выпускался.

## 1.3.1116 — 2026-12-06, Europe/Moscow

- Проверено изолированное восстановление актуальной PostgreSQL NEWS RU на VM113. Контрольные значения совпали. Полный внешний checkpoint и подписанный допуск остаются открыты.

## 1.3.1115 — 2026-12-06, Europe/Moscow

- Штатный автономный сервер 0.15.28 получает доказательство владения блокировкой при включённой опции MAX. 54 целевых теста прошли. Опция на VM113 не включалась, проверка фактического клика и доставка не выполнялись.

## 1.3.1114 — 2026-12-06, Europe/Moscow

- NEWS RU 0.15.28: сборщик поддерживает несколько закрытых HTTPS-маршрутов с отдельным сокетом и точным списком URL для каждого. Прежняя конфигурация совместима. 19 целевых тестов прошли. На VM113 конфигурация ещё не применена.
- MAX 0.15.28: подготовлена опциональная передача доказательства владения PostgreSQL-блокировкой в браузерный worker. 86 целевых тестов прошли, один платформенный пропуск. Подключение к проверке непосредственно перед кликом ещё предстоит.

## 1.3.1113 — 2026-12-06, Europe/Moscow

- На VM113 подготовлены схема NEWS v10 и отдельная роль сборщика в PostgreSQL. Проверены запись наблюдения и запреты на DDL, подготовку и отправку. Боевой профиль на паузе, сборщик ожидает подписанный допуск хранилища.

## 1.3.1112 — 2026-12-06, Europe/Moscow

- Зафиксированы фактические размеры БД NEWS, управления и Postiz на VM113 и объёмы WAL их кластеров. Свежий инвентарь входит в подготовку подписанной политики. Постоянный сбор не запущен.

## 1.3.1111 — 2026-12-06, Europe/Moscow

- Для VM113 запущено внешнее ресурсное окно D12 на OMV с запасом одной пробы сверх 72 часов. Первая проба подтверждена. Сбор, боевой Compose и отправки не менялись.

## 1.3.1110 — 2026-12-06, Europe/Moscow

- E6 на VM113: подтверждены восемь офлайн-тестов точного архива Банка России с PostgreSQL 16.15. Для MAX добавлена и проверена локально опциональная проверка владельца advisory lock, включая аварийное завершение и смену поколения. Подключение к браузерному клику ещё впереди.

## 1.3.1109 — 2026-12-06, Europe/Moscow

- NEWS Telegram: добавлен опциональный Compose-sidecar Happ с loopback HTTP CONNECT только к Bot API. На VM113 подтверждены право бота, отказ стороннего CONNECT, отсутствие внешних эффектов и очистка стенда. Боевой Compose остаётся на паузе.

## 1.3.1108 — 2026-12-06, Europe/Moscow

- E6: закреплён архивный XML Банка России. В изолированной PostgreSQL 16.15 подтверждены тот же пакет и три исторических курса через два пути предпросмотра. Изменение доказательства прав скрывает факты. Автоматический сбор и публикации не включены.

## 1.3.1107 — 2026-12-06, Europe/Moscow

- Отдельный Compose-профиль NEWS Telegram прошёл синтетический запуск на VM113 с PostgreSQL без внешней сети. Конфигурация роли и отдельный dotenv читаются через RO bind, журнал имеет отдельный writable mount. Проверены пауза, неверный pin, второй worker и SIGTERM. Боевой сокет Happ не подключался.

## 1.3.1106 — 2026-12-06, Europe/Moscow

- NEWS 0.15.28 на VM113: 19 синтетических тестов, включая сохранение `unknown` после потери ответа Telegram и передачу PostgreSQL-блокировки без повторного вызова. Ноль реальных отправок. Постоянный Compose ещё не принят.

## 1.3.1105 — 2026-12-06, Europe/Moscow

- Повторная приёмка VM113 на точном wheel 0.15.28: 18 тестов PostgreSQL и dispatch, включая отказ при исчезновении строки управления после claim. Ноль внешних эффектов. Отдельный Compose-сервис и MAX fencing ещё не приняты.

## 1.3.1104 — 2026-12-06, Europe/Moscow

- VM113: пройдены 17 синтетических тестов кандидата NEWS Telegram dispatch на точном wheel 0.15.28 и отдельном PostgreSQL. Отказ остановки после claim подтверждён без вызова Telegram. Временный стенд удалён, боевой Compose не изменялся.

## 1.3.1103 — 2026-12-06, Europe/Moscow

- Ужесточён кандидат NEWS Telegram dispatch на 0.15.28. Обязателен операторский pin идентичности PostgreSQL, одна попытка на проход, сигнал остановки перед claim и непосредственно перед Telegram API. Изолированная регрессия не использует боевого токена.

## 1.3.1102 — 2026-12-06, Europe/Moscow

- Зарегистрирован кандидат `news-dispatch` в общем Docker-входе 0.15.28. Локально подтверждён выбор точной Telegram-привязки, штатный PostgreSQL lock и сохранение чужого истёкшего lease. В VM113 кандидат не развёрнут, должен пройти проверку идентичности БД и остановки перед внешним эффектом.

## 1.3.1101 — 2026-12-06, Europe/Moscow

- В журнал VM113 внесены подтверждённые границы двух штатных циклов dispatch и критерии приёмки отдельной роли NEWS. Требуются проверка точной цели при выборе и обработке leases, общая блокировка и актуальное право перед кликом MAX.

## 1.3.1100 — 2026-12-06, Europe/Moscow

- Зафиксированы версии systemd units действующего Telegram-прокси и приватного сокета VM113. Проверены units и автозапуск. Уточнена граница подключения к паузному Compose: отдельного сервиса отправки пока нет.

## 1.3.1099 — 2026-12-06, Europe/Moscow

- На VM113 развёрнут отдельный Telegram-прокси на Xray Happ с основным выходом текущего профиля. Подтверждены TLS, запрет стороннего сайта и права бота из изолированного контейнера 0.15.28. Публикаций не было.
- Изолированный A/B llama-router на VM113 завершён. Оба контекста получили полный исходник в подготовке и независимом ревью, вернули accept и не зафиксировали усечения. Оба контейнера достигли 7 ГиБ без OOM.

## 1.3.1098 — 2026-12-06, Europe/Moscow

- В авторизованной веб-сессии Chrome подтверждён редактор канала MAX SPB News 24/7 и раздел администраторов. Отдельная сессия отправителя VM113 ещё не подключена.
- Штатный Telegram-адаптер на VM113 подтвердил право публикации через временный VPN-выход в Швеции. Ограниченный relay удалён после проверки, отправок нет. Для постоянного подключения нужен доступный без рабочего компьютера VPN-выход.
- NEWS RU: Bot API подтвердил право выделенного Telegram-бота публиковать в канале SPB News 24/7. Проверка прошла по действующему прокси рабочего компьютера. Маршрут отправителя VM113 пока недоступен. Публикаций не было.

## 1.3.1097 — 2026-12-06, Europe/Moscow

- VM113: актуальный NEWS poll worker собран без сети из закреплённой основы 0.15.28, байты исходников сверены внутри образа, RSS и условия прочитаны по выделенному сокету. Измерены два устройства рабочего NEWS RU. Подписанная политика и снимок рабочего экземпляра ещё не выданы. Добавлены детали тестового восстановления D10.

## 1.3.1096 — 2026-12-06, Europe/Moscow

- D10 на VM113: пройдено изолированное совместное восстановление 0.15.28 с проверкой SHA зашифрованного архива вне гостя. Сошлись Postiz, история Temporal, Redis, видимость, загрузки, C05 и редакционная БД. Исход unknown и защита от дублей сохранились. Внешних эффектов ноль.
- На VM113 подключён выделенный сокет HTTPS для ленты губернатора Петербурга. В контейнере 0.15.28 без сети проверены оба точных URL, закреплённые условия и запрет стороннего пути. Postiz подтвердил ревизию разрешения опроса 1. Профиль на паузе, постоянный сборщик и права отправителей пока не подтверждены.

## 1.3.1095 — 2026-12-06, Europe/Moscow

- E5 на VM113: оба синтетических сценария PostgreSQL прошли в Linux Docker за 93,03 с, контейнеры удалены, отправок нет. D10: закрыт недостающий импорт пакета, проверены отдельные внутренние /28 и запущен исправленный сценарий. Итог совместного восстановления ещё ожидается. `git diff --check` прошёл.

## 1.3.1094 — 2026-12-06, Europe/Moscow

- На VM113 создано отдельное окружение восстановления из проверенного wheel 0.15.28 и закреплённого Linux-образа зависимостей. ABI и импорты проверены, рабочее окружение не менялось. Совместное восстановление ещё не запущено.
- На VM113 запущен изолированный контейнерный E5 из проверенного офлайн-пакета, терминальный результат пока ожидается. Реальных отправок нет. `git diff --check` прошёл.

## 1.3.1093 — 2026-12-06, Europe/Moscow

- D10: на VM113 получена и сверена schema-only выгрузка закреплённого Postiz 2.26.0 из одноразовой PostgreSQL. 88 таблиц и ноль организаций. Кандидатный пакет совместного восстановления собран с ведомостью SHA-256. Прогон ещё не запускался, рабочие БД и окружение не менялись. `git diff --check` прошёл.

## 1.3.1092 — 2026-12-06, Europe/Moscow

- E5 подтвердил сквозную передачу одобренного снимка Recipes до одного резерва и двух точных слотов через S02/S19/S20, PostgreSQL и C05. Повторы не создали новых команд или слотов, отклонённое S10 оставило ноль записей. Оба сценария прошли на одноразовой PostgreSQL 16.15. Проверка использовала синтетические ответы моделей, VM не менялась.
- Подготовлены отдельные socket/service и политика для официальной ленты Петербурга. На VM113 прошёл `systemd-analyze verify`, локально 17 тестов poll runner. С Proxmox подтверждены TLS и SHA выбранного upstream. Маршрут не устанавливался и не запускался. `git diff --check` прошёл.

## 1.3.1091 — 2026-12-06, Europe/Moscow

- Официальная RSS-лента губернатора Санкт-Петербурга зарегистрирована на VM113 в выключенном состоянии с закреплёнными условиями для ссылки и краткой сводки. Чтение через BFF подтвердило новую ревизию, выключенные источники и паузу сбора. Отдельный сетевой маршрут и активация не выполнялись, отправок нет. `git diff --check` прошёл.

## 1.3.1090 — 2026-12-06, Europe/Moscow

- С Proxmox подтверждены HTTP 200 и совпадающие SHA-256 официальной ленты Петербурга и страницы условий. Пост о кампусе снят с предложенного окна после сравнения времени источника с действующим лимитом свежести 7200 секунд. Лента на VM113 не активирована, окно не назначалось, отправок нет. `git diff --check` прошёл.
- Для Recipes подтверждён `PrepReadySnapshot` с одобренным S10, точной ревизией, картой C07 и фото из того же источника в C05. На одноразовой PostgreSQL 16.15 прошли оба сценария, разрешённый и отклонённый. S19/S20 ещё не выполнялись с этим снимком, Ruff и `git diff --check` прошли.

## 1.3.1089 — 2026-12-06, Europe/Moscow

- BFF VM113 подтвердил HTTP 200 для чтения настроек маршрутов при сохранённой паузе: маршрутов и разрешённых MAX-каналов в транспорте пока нет. Локально проверены две официальные RSS-ленты Санкт-Петербурга, обе вернули HTTP 200 и по 30 записей. Новая лента на VM113 ещё не подключена, внешних отправок нет. `git diff --check` прошёл.

## 1.3.1088 — 2026-12-06, Europe/Moscow

- NEWS RU v4 прошёл на VM113 сквозную синтетическую проверку для Санкт-Петербурга. Ревизию 1 приняли независимое ревью и детерминированные проверки. Подтверждена ровно одна доставка MAX и одна Telegram с одинаковым SHA тела, повтор отклонён, вызовов перевода и реальных отправок нет.
- В постоянном paused profile-api VM113 включено подключение Postiz через файловый ключ и частный TLS. Health, GET интеграций и штатное чтение профиля через BFF вернули HTTP 200. Ревизия и паузы сохранены, отправок и активных попыток нет. Интеграции Postiz и права боевых отправителей остаются открытыми. `git diff --check` прошёл.

## 1.3.1087 — 2026-12-06, Europe/Moscow

- Добавлена офлайн-сборка profile-api с проверенным wheel 0.15.28 и точным снимком Publishing. Общая проверка wheel прошла, 204 файла пакета вне Postiz совпали с действующим образом VM113. Compose закрепляет ID кандидата и отключает pull. Новый образ собран на VM113 и в одноразовом контейнере подтвердил GET интеграций с файловым ключом и частным TLS: HTTP 200, записей нет. Постоянный profile-api ещё не переключён. `git diff --check` прошёл.

## 1.3.1086 — 2026-12-06, Europe/Moscow

- PostizClient 0.15.28 поддерживает закрытый файл API-ключа, закреплённый CA либо самоподписанный сертификат для точного имени. Настроенные ранее имена прямой переменной ключа сохранены. Прошли 49 тестов, один Linux-only пропущен. Одноразовая проверка на VM113 подтвердила GET интеграций, HTTP 200 и ноль записей. Постоянный profile-api ещё не переключён.
- Таймаут Telegram локализован за VM113: PVE разрешает DNS, но не устанавливает TCP/443 к Telegram по IPv4. Сети не менялись, отправок не было. `git diff --check` прошёл.

## 1.3.1085 — 2026-12-06, Europe/Moscow

- Добавлен кандидатный Compose overlay для частного Postiz TLS и файлового секрета profile-api на VM113. Локальный рендер подтвердил одну существующую внутреннюю сеть, отсутствие новых портов и подключение файла ключа через Compose secrets. IP Postiz на BFF-сети подтверждён чтением. Overlay не применён, необходима завершённая поддержка параметров в клиенте. `git diff --check` прошёл.

## 1.3.1084 — 2026-12-06, Europe/Moscow

- Проверен существующий Telegram relay с VM113: HTTPS к `api.telegram.org` через него завершился таймаутом. TLS к двум узлам MAX через их relay прошёл с HTTP 403/404. Сети и настройки не менялись, проверки прав и доставки не выполнялись. `git diff --check` прошёл.

## 1.3.1083 — 2026-12-06, Europe/Moscow

- Изолированный образ NEWS RU v4 собран на VM113. Сверены пакет 0.15.28, SHA промптов и исходников. Запущен новый синтетический материал о выставке в Санкт-Петербурге. Сквозной результат и квитанции доставки пока ожидаются. `git diff --check` прошёл.

## 1.3.1082 — 2026-12-06, Europe/Moscow

- NEWS RU v4 формирует одну короткую фразу с точным бюджетом для ссылки и разделителя, сохраняет независимое ревью и повторную проверку журналов v1–v3. Манифест закрепляет v4 и проверку подмены. Прошли 62 целевых теста и `git diff --check`. Сборка изолированного образа запущена на VM113, сквозной результат ещё не подтверждён.

## 1.3.1081 — 2026-12-06, Europe/Moscow

- Зафиксирован завершившийся `scripts/check.py` предыдущего снимка 0.15.28: 8471 тест прошёл, 216 платформенных и PostgreSQL-пропусков, ошибок нет. Более поздние изменения NEWS RU и Postiz этот отчёт не покрывает. `git diff --check` прошёл.

## 1.3.1080 — 2026-12-06, Europe/Moscow

- Зафиксирован отказ синтетического NEWS RU v3 по длине до ревью, доставок нет. В отдельном read-only процессе `PostizClient` 0.15.28 подтвердил HTTP 200 и ноль интеграций через частный TLS на VM113. Постоянная конфигурация и egress отправителя ещё не подтверждены. `git diff --check` прошёл.

## 1.3.1079 — 2026-12-06, Europe/Moscow

- Тест Recipes подтвердил чтение точного результата S10, отчёта и SHA в PostgreSQL, отдельно проверил карту преобразований и набор правил C07. При отклонённом ревью резервов и слотов нет. На одноразовых PostgreSQL 16.15 прошли 14 тестов, кластеры остановлены. Положительное S10 ещё не передаётся в планировщик.
- Postiz на VM113 прошёл чтение списка интеграций из частной сети с проверенным TLS: HTTP 200, интеграций 0. Ключ и конфигурация не менялись. DNS и маршрут MAX/Telegram из Postiz пока недоступны. `git diff --check` прошёл.

## 1.3.1078 — 2026-12-06, Europe/Moscow

- Полный локальный набор каталога E8 с NEWS RU v3: 1038 passed, 37 skipped. Операционные и платформенные пропуски отражены в JUnit. `git diff --check` прошёл. Подтверждение сквозной доставки на VM113 в этот набор не входит.

## 1.3.1077 — 2026-12-06, Europe/Moscow

- E5 связывает фактическую нормализацию C07, проверенный SHA карты C05, ревизию 2, фото и права с синтетическим резервом и слотами. Отдельно проверена ссылка на правила C07. Оба HTTP-сценария прошли на одноразовых PostgreSQL 16.15, Ruff и `git diff --check` прошли. В этом сценарии перевод и S10 ещё не запускались.

## 1.3.1076 — 2026-12-06, Europe/Moscow

- Зафиксирована целевая проверка NEWS RU v3 на одноразовой PostgreSQL 16.15: 91 тест без пропусков, кластер остановлен. `git diff --check` прошёл. Сквозная доставка на VM113 проверяется отдельным синтетическим прогоном.

## 1.3.1075 — 2026-12-06, Europe/Moscow

- Изолированный образ NEWS RU v3 собран на VM113 с закреплённой базой 0.15.28 и проверкой SHA-256 исходных файлов в контейнере. Начат синтетический прогон нового материала Санкт-Петербурга; процесс и один обработчик подтверждены. Квитанции доставки пока открыты. Боевые службы и отправитель не менялись. `git diff --check` прошёл.

## 1.3.1074 — 2026-12-06, Europe/Moscow

- NEWS RU v3 получает лимит из канала и учитывает точную ссылку и число абзацев. Повторная сверка журнала пересчитывает контекст и отклоняет подмену; промпты v1/v2 и независимого ревью сохранены. Прошли 58 целевых тестов и проверок манифеста, Ruff и `git diff --check`. Изолированная сборка на VM113 запущена; сквозной прогон с новым материалом ещё не подтверждён.

## 1.3.1073 — 2026-12-06, Europe/Moscow

- E5 использует архивное PNG и отдельные доказательства прав текста и фото для S19/S20. Оба HTTP-сценария прошли на одноразовых PostgreSQL 16.15. Положительный дал один резерв, два слота и чтение S01; отрицательный сохранил ноль новых слотов при unknown. Карта пересчёта и отчёт S10 пока синтетические. Ruff и `git diff --check` прошли.

## 1.3.1072 — 2026-12-06, Europe/Moscow

- Добавлен снимок кандидата NEWS RU v3 в текущий список входов Compose. Тест отвергает подмену промпта v3 и сохраняет проверки v1/v2. Локально 10 тестов инвентаризации прошли. На VM113 чтением подтверждены закреплённый базовый образ 0.15.28, завершение предыдущего прогона и 5,4 ГБ свободного места в Docker; новый образ ещё не собирался. `git diff --check` прошёл.

## 1.3.1071 — 2026-12-06, Europe/Moscow

- Добавлен JUnit совместной проверки прав Recipes, артефактов C05, планировщика и проекции E8. Локально 56 passed, `git diff --check` прошёл. Включение подтверждённого фото в полный сценарий E5 остаётся открытым.

## 1.3.1070 — 2026-12-06, Europe/Moscow

- Уточнено доказательство отказа NEWS RU по длине: синтетический Hub использовал 360 символов на текст со ссылкой, а чтение боевого `instance-config/TOPIC.md` на VM113 подтвердило 3500 для `main`. Конфигурация и состояние отправителя при проверке не менялись. `git diff --check` прошёл.

## 1.3.1069 — 2026-12-06, Europe/Moscow

- Синтетическая проверка прав Recipes читает байты PNG из C05 и сверяет SHA, доказательство из оригинала и отдельные условия для фото. Изменённые условия блокируют фото, подменённый URL отклоняется. Прошли 18 целевых тестов и Ruff. Полная цепочка до резерва ещё не проверена.
- NEWS RU на VM113 прошёл модельное ревью регионального черновика, затем остановился на `LENGTH_EXCEEDED` в `review_required`. Исходная ревизия сохранена, синтетической или реальной доставки не было. `git diff --check` прошёл.

## 1.3.1068 — 2026-12-06, Europe/Moscow

- Подготовка Recipes E8 возвращает проверенные ссылки C05 на карту пересчёта, отчёт S10, доказательство прав на текст и условия лицензии через отдельную проекцию. Сохранены формат и хеш действующего доказательства E8, а также отдельные проверки набора правил C07 и карты пересчёта. Прошли 13 целевых тестов, Ruff и `git diff --check`. Стыковка с полноценной приёмкой E5 и правами на фото остаётся открытой.

## 1.3.1067 — 2026-12-06, Europe/Moscow

- Зафиксированы результаты двух сценариев E5–E6 на одноразовых PostgreSQL 16.15. Положительный подтвердил точный резерв и слоты и чтение S01; отрицательный оставил резерв в ready, не выдал claim чужой роли и сохранил ноль новых слотов при unknown. `git diff --check` прошёл. Входные ссылки на доказательства были синтетическими, сквозной сценарий с фото и S10 остаётся открытым.

## 1.3.1066 — 2026-12-06, Europe/Moscow

- Исправлен Windows-запуск E5: временный каталог допуска передаётся по каноническому пути, временный токен S01 закрывается до повторного открытия. Одноразовая PostgreSQL 16.15 с разрешением имени `state-store` на loopback внутри тестового процесса: один резерв, два слота, два точных повтора и чтение календаря от имени владельца. Ruff и `git diff --check` прошли. Использованы синтетические ссылки на доказательства; проверка фактических результатов подготовки и прав на фото остаётся открытой.

## 1.3.1065 — 2026-12-06, Europe/Moscow

- Сценарий E5 сверяет точные адресаты, ревизию рецепта и снимок обоих слотов, а также ссылки на доказательства в сохранённом резерве. Ruff и `git diff --check` прошли. Локальная одноразовая PostgreSQL 16.15 вернула неизвестный исход `jobs.claim` до новых проверок, кластер остановлен. Сквозная приёмка с фактическими доказательствами S10 и правами на фото остаётся открытой.

## 1.3.1064 — 2026-12-06, Europe/Moscow

- Подготовка синтетического NEWS RU проверяет версию исходников и свободный путь настроек до записи профиля и результатов сбора в PostgreSQL. Инициализация Hub по-прежнему использует темы точной ревизии профиля. Локально 24 теста прошли, один пропущен из-за отсутствия отдельной PostgreSQL. Ruff и `git diff --check` прошли. Эта правка на VM не разворачивалась.

## 1.3.1062 — 2026-12-06, Europe/Moscow

- `soak_hub_setup.create_tree(..., news_topics=...)` принимает только ограниченную RU NEWS topic-конфигурацию и записывает её до расчёта Hub settings hash. `seed_news_model_acceptance.seed(..., news_russian=True)` сначала регистрирует synthetic профиль, сверяет instance/profile/translation/language, затем строит и инициализирует Hub с его exact include/exclude. Старый порядок non-RU seed и прежние вызовы `create_tree` сохранены. Проверки: `test_seed_news_model_acceptance.py` — 6 passed; Ruff и `git diff --check` прошли. Без VM, E9 и live Hub.

## 1.3.946 — 2026-12-06, Europe/Moscow

- Добавлен read-only сбор идентичности демона, control network, привязок endpoint и контейнеров двух Compose-проектов через уже удерживаемый Docker socket. Каждый ограниченный GET сверяет peer до запроса. Повторный замер блокирует вывод при изменении фактов. Результат явно не авторизует runtime.
- Проверки на Windows в точном окружении 0.15.28: 44 passed, 2 Linux-only skips для executable memfd и Unix socket handoff. Синтетический HTTP проверяет GET-only, неизменность, подмену peer, демона, имени/ID сети и endpoint. Ruff и git diff --check прошли. Live Docker, VM и trust pins не менялись.

## 1.3.940 — 2026-12-06, Europe/Moscow

- Добавлен synthetic test штатного Linux default-root-FD пути для VM113 prestart bundle: signed bundle проходит read-only verifier; symlink root и небезопасные права корневого каталога отклоняются без изменения файлов. Windows targeted: 4 passed, 2 ожидаемых skips; Ruff, compileall, diff-check прошли. Runtime/VM при этой проверке не запускались.

## 1.3.931 — 2026-12-06, Europe/Moscow

- Для NEWS RU `draft`/`translation_mode=none` добавлен raw-контракт `news-ru-draft-segments-v1`: код собирает final body/claims только из ordered segments и доверенных material ID/URL; quote сверяется с единственным исходным материалом. Существующие права, reprint, exact-link/number и independent-review gates остались на финальном объекте; повтора generation нет.
- Exact replay повторно проектирует final из сохранённого native response и source context, сверяет raw response SHA-256, normalized result fingerprint и отдельные immutable draft/verify prompt-prefix pins. Draft/verify contract versions должны совпадать; legacy generation rows без version markers читаются старым путём. `news_ru_draft.py` добавлен в Dockerfile; обновлены обе active candidate-only runtime input lists. Manifest остаётся `incomplete`; historical VM113 source bundle и approved snapshots не изменялись.
- Проверки: focused NEWS RU/editor/replay suite — 141 passed, 1 skipped из-за отсутствующей disposable PostgreSQL в первом запуске; отдельный PostgreSQL 16.15 прогон `editorial_news_claims_test` — 86 passed / 0 skipped, `data/check-runs/news-ru-segments-postgres-20261206-disposable.xml`. Ruff, compileall и `git diff --check` прошли; независимый Code Reviewer блокеров не нашёл.
- Отдельный предыдущий few-shot fixture receipt `data/check-runs/news-ru-vm113-integrated-few-shot-status.json` подтверждает только свой экспериментальный образ и один synthetic readback на MAX/Telegram при нуле переводов; это не segments-v1 inference/acceptance. В этом изменении VM/runtime и реальные отправки не выполнялись; версия пакета 0.15.28.

## 1.3.592 — 2026-12-05, Europe/Moscow

- Зафиксированы Linux VM102 E8 regression (259 passed) и исправление synthetic root-only path-swap фикстуры, подтверждённое независимым reviewer. Добавлены точные границы: только Compose version/config, 0 контейнеров, нет inference/delivery.
- Обновлены TECHNICAL_SPEC до 1.0.16 и implementation prompt до 1.0.22. Полный `scripts/check.py` на 0.15.28 прошёл: 8,470 passed / 216 skipped / 0 failed из 8,686; report `data/check-runs/20261204T195236Z-cf323950/report.json`. Skips — платформенные возможности и ненастроенный PostgreSQL QA; gate `--postgres` не выполнен. VM112, рабочие серверы, D12 и production runtime не менялись.

## 1.3.591 — 2026-12-04, Europe/Moscow

- Документирован owner-reported NTP service OMV на `10.20.30.143:123/UDP`, его upstream и параметры безопасности, текущее применение для PVE и сетевых VM, а также обязательный свежий NTP preflight до D12/A22-N. VM113 остаётся без NIC; QGA/resume time sync явно помечен как неодобренное предложение.
- Обновлены TECHNICAL_SPEC до 1.0.15 и implementation prompt до 1.0.21. Проверка: документальная сверка с `ntp_preflight.py` и его тестами, `git diff --check`; никаких изменений VM/серверов, свежей live-проверки или D12 запуска не было.


## 1.3.590 — 2026-12-04, Europe/Moscow

- Убрана лишняя пустая строка в EOF нового A22 reconciliation test, выявленная staged diff gate. Обновлён platform changelog.
- Проверка: `test_a22n_create_reconciliation.py` — 41 passed; staged `git diff --check` повторяется перед commit. Runtime/VM не менялись.

## 1.3.589 — 2026-12-04, Europe/Moscow

- Зафиксирован новый idle QGA snapshot VM102 для планирования независимых Linux-проверок; разделены измеренное состояние и не подтверждённая capacity A22-N. OOM counters явно отмечены как неснятые.
- Проверка: `free -b`, memory PSI, свободное место `/srv/max-postiz-e1`, список контейнеров и статусы Docker/containerd получены read-only через PVE QGA. Runtime не менялся; `git diff --check` выполнен.

## 1.3.588 — 2026-12-04, Europe/Moscow

- Синхронизированы E8 runbook, ТЗ 1.0.14, implementation prompt 1.0.20 и agent.md с актуальной read-only проверкой узлов: Inspur `.69` содержит работающую VM102, но не VM113; SSH-аутентификация к целевому PVE `.142` отклонена. Зафиксирован запрет подменять A22-N VM102 и не делать выводов о VM112.
- Проверка: выполнены read-only `pveversion --verbose`, `qm status 102/113` на `.69`; на `.142` завершена попытка SSH auth без изменения состояния. `git diff --check` выполнен после документации.

## 1.3.587 — 2026-12-04, Europe/Moscow

- Согласованы README, agent.md и техническое задание о A22 create executor: текущая ветка отклоняется до durable marker/intent, consume и runner; marker locking описан как tested helper/future path, а не выполненная операция.
- Проверка: independent reviewer finding сверён с `execute_create_only()`; `git diff --check` выполнен после правки. Никаких VM/Docker/runtime действий не выполнялось.

## 1.3.586 — 2026-12-04, Europe/Moscow

- Синхронизирован технический статус E8: после synthetic Compose CLI replay полный `scripts/check.py` уже прошёл, а не ожидается. Явно сохранены область доказательства и ограничения PostgreSQL/платформенных skips.
- Проверка: проверен JSON отчёта `data/check-runs/20261204T174252Z-ee7a0591` — 8,470 passed / 216 skipped / 0 failed, Python 3.12.0, package 0.15.28, `postgres_requested=false`; `git diff --check` выполнен после правки. A22-N и production/runtime acceptance остаются незаявленными.

## 1.3.585 — 2026-12-04, Europe/Moscow

- Повторный полный `python scripts/check.py` прошёл после исправления NTP/change-log diff: 8,470 passed / 216 skipped / 0 failed из 8,686, все стадии включая diff успешны. Report `data/check-runs/20261204T174252Z-ee7a0591/report.json`; wheel/agent 0.15.28.
- Skips — Windows/Linux capability differences, отсутствие `TEST_DATABASE_URL` и owned-monitor PostgreSQL QA. PostgreSQL, VM113, Docker daemon, live NTP и production acceptance не проверялись этим прогоном.

## 1.3.584 — 2026-12-04, Europe/Moscow

- Follow-up проверки NTP policy fix: полный pytest этап `scripts/check.py` завершился с 8,470 passed / 216 skipped / 0 failed из 8,686; все остальные этапы кроме финального diff gate прошли. Исправлены только лишние конечные пустые строки CHANGELOG, затем `git diff --check` прошёл. Полный скрипт повторно не запускался; PostgreSQL gate не запускался, `TEST_DATABASE_URL` не задан.

## 1.3.583 — 2026-12-04, Europe/Moscow

- Устранены две ошибки NTP preflight: chrony tracking читается с `-n` и сравнивается по numeric peer; обязательный `--target` закрепляет разные правила OMV observer, PVE и сетевых хостов, без свободного source override. Runbook, prompt, спецификация и agent guidance приведены к этому CLI-контракту.
- Проверки: `test_ntp_preflight.py` — 10 passed; Ruff check и format check прошли. Live NTP не перепроверялся после изменения; прежние runtime квитанции не перезаписывались. Это не D12/A22-N acceptance; VM113, Docker и рабочие серверы не менялись.

## 1.3.582 — 2026-12-04, Europe/Moscow

- Отформатированы только новые `a22n_create_executor.py` и `test_a22n_create_executor.py`; соседние исторические модули не форматировались.
- Проверки: `test_a22n_create_executor.py` — 11 passed; targeted `ruff check` и `ruff format --check` — passed. Runtime/VM/Docker acceptance не заявляется.

## 1.3.581 — 2026-12-04, Europe/Moscow

- E8 create candidate использует payload только из проверенной Ed25519-авторизации с root-owned read-only trust pins и требует отдельного `actual_evidence_matched_not_consumed` для точных runtime/artifact bytes. Caller-supplied digest map больше не выдаётся за независимый trust channel; regression фиксирует отказ до consume/effect при провале evidence verification. Исполнитель остаётся закрыт на атомарной Compose/socket привязке.
- Проверки: `test_a22n_create_executor.py` — 11 passed; полный `python scripts/check.py` на Python 3.12.0/package 0.15.28 — passed, pytest 8,470 passed / 216 skipped / 0 failed из 8,686. Отчёт `data/check-runs/20261204T134218Z-ebd029b4/report.json`. Skips — Windows/POSIX capabilities, symlink privilege, отсутствие `TEST_DATABASE_URL` и owned-monitor PostgreSQL QA; PostgreSQL gate не запускался. Это не Linux mount, VM, Docker socket/create, A22-N или production acceptance; рабочие серверы и отправки не затрагивались.

## 1.3.580 — 2026-12-04, Europe/Moscow

- Статус двух production NEWS overlay после tag-loader: E3 profile-api source проходит source validation. OpenCode RPC overlay теперь корректно читается, но его `build` намеренно отклоняется candidate production renderer до отдельного pinned image overlay/receipt; Compose merge semantics данным source-only этапом не проверялась.
- Результаты: 65 focused tests passed, Ruff/format/diff-check прошли. Никаких CLI, daemon, VM или runtime действий не выполнялось.

## 1.3.580 — 2026-12-04, Europe/Moscow

- E8 offline source preflight разрешает штатные Compose tags `!reset`/`!override` с safe scalar/sequence/mapping constructors; все иные custom tags остаются fail-closed. E3 profile API overlay проходит source validation; OpenCode RPC build overlay распознаётся и блокируется до закрепления отдельного image/receipt.
- Проверки: renderer/control-network pair — 65 passed; полный `python scripts/check.py` прошёл на 0.15.28, 8470 passed, 216 skipped, 0 failed из 8686; report `data/check-runs/20261204T120813Z-b3fc8da3/report.json`. Skips: Windows/POSIX capabilities, symlink privilege, `TEST_DATABASE_URL` и owned-monitor QA; PostgreSQL gate не запускался. Одно Starlette/httpx deprecation warning. Нет VM/Docker/runtime или A22-N acceptance.

## 1.3.579 — 2026-12-04, Europe/Moscow

- E8 source preflight использует restricted SafeLoader для известных Docker Compose `!reset`/`!override`, включая scalar null, sequence, list и mapping. Неизвестные YAML tags fail closed; секретные literal gates остаются действующими, runtime secret path разрешён только как `_FILE` reference в `/run/secrets/`.
- Проверка: focused renderer/control-network pair — 65 passed; Ruff, format и diff-check прошли. Два production NEWS overlay парсятся; E3 source проходит проверки. OpenCode overlay продолжает блокироваться существующим запретом `build`; Compose CLI, daemon, VM не запускались. Agent 0.15.28.

## 1.3.578 — 2026-12-04, Europe/Moscow

- Финальный `python scripts/check.py` прошёл на коде 0.15.28: wheel build/readback/extractor, lint, format, JavaScript, browser smoke, полный pytest и diff. Отчёт `data/check-runs/20261204T104455Z-8ed3b8c5/report.json`; 8470 passed, 216 skipped, 0 failed из 8686.
- Skips — POSIX/Linux-only возможности и symlink privilege на Windows, незаданный owned-monitor QA и отсутствие `TEST_DATABASE_URL`; PostgreSQL gate не запускался. Первая попытка была отвергнута wheel source-stability guard во время параллельного changelog edit; повторный прогон после стабилизации прошёл. Изменения не являются Docker/runtime, A22-N или production acceptance; VM и отправки не затрагивались.

## 1.3.577 — 2026-12-04, Europe/Moscow

- Ужесточен source-level Compose preflight: `configs` и `secrets` без exact pinned `file` source (включая `external: true`) отвергаются до временной копии, runner и renderer. Добавлен отдельный regression для external config.
- Проверка: focused renderer/control-network pair — 57 passed; Ruff, format и diff-check прошли. Полный check.py завершился отдельной ошибкой installed-wheel, вне этого изменения; actual runtime/VM acceptance не заявляется.

## 1.3.576 — 2026-12-04, Europe/Moscow

- В `prompts/IMPLEMENTATION_PROMPT.md` добавлены краткая инструкция candidate-only `replay_compose_projects`, семантика безопасного receipt и ссылка на подтверждённый synthetic CLI replay; уточнены команды запуска NTP preflight для chrony/timesyncd и требования к receipt.
- Проверки: ручная сверка с API renderer, CLI параметрами NTP и E8 README; `git diff --check` выполнен для документационных правок. Только локальные synthetic evidence; production pins/runtime, VM/Docker и A22-N acceptance не заявляются, production manifest не менялся.

## 1.3.575 — 2026-12-04, Europe/Moscow

- Snapshot directory pin включает точный набор nested/empty directories и хэши; внешний исходник сверяется повторно после каждого config и перед receipt. Для bind-directory inputs добавлен preflight sensitive-path/credential-content guard с требованием synthetic placeholder без запрета обычных исходников.
- Проверка: focused renderer/control-network pair — 56 passed; Ruff, format и diff-check прошли. Мокированный drift empty directory после config отклоняется. Полный runtime/repository Compose replay не заявляется.

## 1.3.574 — 2026-12-04, Europe/Moscow

- До создания временной replay-копии, вызова CLI и копирования файлов выполняется source-level synthetic preflight file-backed config/secret; отказанный secret не вызывает runner и не попадает во временный каталог. Post-render closure проверка сохранена.
- Проверка: focused renderer/control-network pair — 53 passed; Ruff, format и diff-check прошли. Репозиторный actual Compose replay не запускался.

## 1.3.573 — 2026-12-04, Europe/Moscow

- E8 renderer exact-closure hardening после независимого ревью: сравнение фактического directory tree bind mount с pin; configs/secrets file обязаны быть точными regular-file inputs и содержать только synthetic placeholder; разрешено штатное имя чувствительного ресурса для объекта `{file: ...}` при сохранении проверок.
- Проверка: focused renderer/control-network pair — 52 passed; Ruff, format и diff-check прошли. Настоящий Compose replay и полный check.py выполняет координатор; Docker/runtime acceptance не заявляется.

## 1.3.572 — 2026-12-04, Europe/Moscow

- Закрыты actionable E8 renderer review findings: secret-shaped/sensitive literal YAML, `$NAME` и `${NAME-default}` interpolation с deny для reserved host vars, boundary-aware sensitive-key matching без false positives на `author`/`compass`, directory snapshot inventory только для bind mount, exact regular-file inventory для configs/secrets, запуск приватной копии standalone Compose binary после SHA-проверки. Добавлены регрессии на source mutation во время проверки CLI и secret/interpolation cases.
- Проверка: `test_a22n_compose_render_replay.py` + `test_a22n_control_network_binding.py` — 51 passed. Actual Compose config replay и полный `scripts/check.py` остаются для родительского агента; VM/runtime acceptance не заявляется. Код пакета остаётся 0.15.28, execution gate закрыт.

## 1.3.571 — 2026-12-04, Europe/Moscow

- Добавлен candidate-only E8 renderer/receipt для раздельного control-owner и NEWS Compose: standalone CLI закреплён путём/SHA/version, snapshot/file order и rendered hashes; synthetic env проходит allowlist/hash, секреты и render bytes не попадают в receipt. Реализованы fail-closed проверки общей control network, сервисных attachment, отсутствующих file inputs и запрещённых `.env`/`env_file`/`include`/`extends`/`build` источников. A22 execution gate не менялся.
- Проверки: focused synthetic renderer suite — 15 passed; Ruff check/format успешны. Обновлены E8 README и TECHNICAL_SPEC; `IMPLEMENTATION_PROMPT.md` получил текущую post-reboot отметку VM102. Ограничения: actual two-project render из настоящих owner/NEWS snapshot inputs и полный `scripts/check.py` после этого набора не запускались; VM113 runtime/A22-N и production acceptance отсутствуют.

## 1.3.570 — 2026-12-04, Europe/Moscow

- Завершён полный `python scripts/check.py` после фиксации `/usr/bin/chronyc` и `/usr/bin/timedatectl`: пакет 0.15.28, 8470 passed, 216 skipped, 0 failed; wheel/lint/format/JS/browser/diff успешны. Подробный JSON: `data/check-runs/20261204T083148Z-92fea96c/report.json`.
- VM102 на Inspur прошла read-only NTP preflight до и после контролируемого reboot; UUID-backed mount и Docker/containerd roots сохранились, Docker/containerd active, containers=0, 9 image refs сохранились. VM113/VM112 и рабочие серверы не менялись; отправок не было.
- Ограничения: skips включают Windows/Linux capability и незаданный `TEST_DATABASE_URL`; интеграционная PostgreSQL-проверка не выполнялась. Один reboot VM102 не подтверждает 72-часовую A22-N или production readiness; VM113 остаётся без сетевого интерфейса. Предложенный способ времени VM113 не применён.

## 1.3.569 — 2026-12-04, Europe/Moscow

- Убрана зависимость read-only NTP preflight от пользовательского `PATH`: вызываются фиксированные `/usr/bin/chronyc` и `/usr/bin/timedatectl`; добавлен regression на точные executable paths.
- Проверки: `test_ntp_preflight.py` — 7 passed; Ruff и `git diff --check` прошли. Live read-only preflight на Inspur PVE `.69` и VM102 прошёл на фиксированных `/usr/bin` путях. VM102 тестово перезагружена; UUID mount и оба runtime roots вернулись, Docker/containerd active, containers=0, 9 image refs сохранены. Обязательный полный `scripts/check.py` выполняется, run `20261204T083148Z-92fea96c`. Лимит: persistence проверена одним reboot на VM102, не является A22-N или VM113 acceptance.

## 1.3.568 — 2026-12-04, Europe/Moscow

- Ужесточена read-only NTP-проверка: chrony должен показать один и тот же peer в `sources` и `tracking`; timesyncd при закреплённом IP сверяет именно фактический `ServerAddress`. Добавлены регрессии на несовпадение peer и отсутствующий resolved address. Обновлены VM113 runbook/ТЗ/agent/prompt/README с предложением QGA sync-on-resume и контролем skew без NIC; оно не одобрено и не применено. Исправлен разделитель заголовков двух старых platform changelog entries.
- Проверки: обязательный `python scripts/check.py` прошёл, wheel/lint/format/JS/browser/diff успешны, pytest — 8470 passed, 216 skipped, 0 failed (1 существующее предупреждение Starlette/httpx); JSON-отчёт `data/check-runs/20261204T070154Z-59633a76/report.json`. NTP-модуль — 6 passed; PostgreSQL gate не запускался (`TEST_DATABASE_URL` отсутствует), 216 skips включают Windows/Linux capability и PG ограничения. Live NTP после ужесточения не повторялся; это не доказывает Linux/VM приёмку.

## 1.3.567 — 2026-12-04, Europe/Moscow

- Добавлен `deployment/e8/ntp_preflight.py`: read-only проверки chrony `^*` source + `Leap status: Normal` и systemd-timesyncd `NTPSynchronized`/`ServerAddress`; добавлены unit fixtures. В D12/A22 docs закреплены source `.143` для новых PVE/VM, inherited Docker clock, обязательный хостовый preflight и отдельное решение времени изолированной VM113.
- Проверки: 26 focused E8 tests passed; Ruff и `git diff --check` прошли. Read-only preflight прошёл на Inspur PVE `.69` и VM102; `.142`/VM113 в текущей сессии не проверены. Скрипт не настраивает NTP и не меняет сеть/гостевые часы.

## 1.3.566 — 2026-12-04, Europe/Moscow

- Исправлена платформенная нормализация Compose hash для Windows/Linux; синхронизированы E8/README, ТЗ, implementation prompt, agent.md и D12 closeout. Зафиксирован owner-approved зачёт только 72h D12 resource observation с оговоркой о 0.862862-с недоборе; полная D12/A22 приёмка отдельно остаётся открытой.
- Проверка: `test_news_full_merge_inventory.py::test_synthetic_single_project_model_fixture_renders_but_is_not_production` — 1 passed. На VM102: официальная Linux Compose 5.5.1 с digest-проверкой успешно рендерит 18 сервисов; после path normalization cross-platform structural diff=0 и effective hash `0ff2…33bd`. Docker Compose 2.40.3 отказал на duplicate `security_opt`. Никаких Compose ресурсов не создавалось.
- Ограничения: trusted owner-lock, полной image/runtime pin-связки, фактического owner network receipt, external observer для будущего A22-N окна и атомарного исполнительного gate нет. VM113 не доступна для подготовки; у неё нет сетевого интерфейса. Боевой NEWS RU и A22-N не запущены; внешних отправок нет.

## 1.3.565 — 2026-12-04, Europe/Moscow

- Зафиксирована изолированная storage migration VM102: Docker/containerd roots размещены на UUID-томе с проверкой mount identity и systemd ordering; исходные roots сохранены. Обновлены E8 status, техническое задание, implementation prompt и agent.md.
- Проверка: checksum rsync до старта чистый; Docker/containerd active; точные 9 tagged image IDs/refs и volume names совпали, containers=0; закреплённый guest capacity helper прошёл с Docker и containerd на UUID volume. A22-N не запускался. Ограничения: полный stack capacity/часовой цикл, owner/network/observer receipts, trusted Docker reconciliation, atomic executor и reboot persistence не приняты. VM113/D12, VM112 и production не трогали.

## 1.3.564 — 2026-12-04, Europe/Moscow

- В E8 A22-N различены OCI target descriptor digest (Docker 29 local Image ID) и config digest (только archive integrity). Compose uses locally pinned aliases; preflight checks alias-to-ID resolution. Обновлены runtime lock schema v2, runner, regression contracts and docs.
- Проверки: E8 targeted pytest — 53 passed, 1 skipped (isolated PostgreSQL отсутствует); Ruff, `py_compile` и `git diff --check` прошли. Полный `scripts/check.py` не запускался по согласованному ограничению. VM/Docker не трогались; read-only VM102 наблюдения не заменяют runtime acceptance или production allowlist.

## 1.0.1006 — 2026-12-04, Europe/Moscow

- Финальный root `scripts/check.py` прошёл: 8,470 passed, 216 skipped,
  0 failed/errors; установленный wheel, lint, формат, JavaScript, browser и diff
  тоже прошли. Пропуски не покрывают Linux/POSIX runtime, symlink privilege,
  PostgreSQL (`TEST_DATABASE_URL` отсутствует) и VM acceptance. Отчёт:
  `data/check-runs/20261204T012051Z-9e3cd142/report.json`. A22-N image verifier
  подтверждён локально и read-only на VM102, но полный A22-N execution gate
  остаётся закрытым по owner/network и full-stack receipts. Никаких Docker/VM
  изменений и внешних отправок. Код 0.15.28.

## 1.0.1005 — 2026-12-04, Europe/Moscow

- Canonical input manifest теперь закрепляет SHA самого A22-N image verifier;
  test snapshot проверяет его путь и байты. Повторный review image verifier
  нашёл, что замечания по layer digest, TOCTOU и JSON recursion закрыты, новых
  блокеров нет. Финальный E8: 856 passed, 33 skipped, 1 warning. Требуется
  завершить root `scripts/check.py`; архивное подтверждение ограничено текущими
  байтами проверки и не является разрешением на последующий Docker load.
  A22-N runtime не запущен, Docker/VM не менялись. Код агента 0.15.28.

## 1.0.1004 — 2026-12-04, Europe/Moscow

- Закрыты два security findings A22-N image verifier: OCI layer bytes теперь
  проверяются по SHA-256 descriptor, hash/parse используют один no-follow
  descriptor с post-parse и повторной digest-сверкой, глубокая JSON
  рекурсия нормализована в отказ. Новые regressions покрывают подмену layer
  при совпавшем outer hash и открытый file stream. Целевые проверки: 28 passed;
  полный Windows E8: 856 passed, 33 skipped, 1 warning. Актуальный verifier
  read-only исполнен через QGA на VM102 и подтвердил outer SHA, layer digests и
  пять config IDs. Docker и VM не менялись. Повторный independent review и
  единая `scripts/check.py` остаются незавершёнными; A22-N запуск заблокирован
  отсутствующим owner/network receipt и runtime acceptance. Версия 0.15.28.

## 1.0.1003 — 2026-12-04, Europe/Moscow

- Разделены A22-N OCI manifest/index pins и Docker config IDs. Архивный
  verifier проверяет pinned descriptor chain, Linux/amd64 config digest,
  service labels, Docker manifest и упорядоченные layer mappings. Исправлен
  canonical NEWS fixture под фактические runtime image refs. Image pin tests:
  18 passed; связанные merge inventory tests включены в целевой результат
  26 passed; полный E8: 854 passed, 33 skipped, 1 warning. Read-only QGA на
  VM102 тем же verifier-кодом подтвердил 440,302,464 bytes, ожидаемый SHA и все
  пять config IDs. Docker load и изменение VM не выполнялись; полный стек и
  A22-N окно ещё не приняты. Версия агента 0.15.28.

## 1.0.996 — 2026-12-04, Europe/Moscow

- Документирован неутверждённый storage ceiling VM102: после копирования
  примерно 15 GiB containerd остаётся около 21 GiB free; за пределом
  обязательного 25% резерва — около 8.75 GiB до учета rebuild/runtime роста.
  Зафиксирован запрет миграции до точного non-double-counted byte/inode
  inventory и capacity plan. Только документация; кода и VM-изменений нет.

## 1.0.995 — 2026-12-04, Europe/Moscow

- Для OpenCode config reader устранён Windows `ctime` false positive при
  сохранении проверки dev/inode/mode/owner/size/mtime. Закреплён новый SHA
  runtime-файла в Dockerfile и incomplete canonical input manifest. Полный E8
  после переноса `basetemp` на D: прошёл: 804 passed, 33 skipped, 1 warning;
  OpenCode/RPC + provenance targets: 156 passed, 7 skipped. Точный guest helper
  SHA был сверён через QGA на VM102 и вернул `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`;
  временная копия удалена. JUnit сохранён в ignored `data/check-runs`. A22-N
  не начат, VM configuration не менялась.

## 1.0.994 — 2026-12-04, Europe/Moscow

- Create executor теперь fail-closed при неподтверждённой атомарной привязке
  проверенных Compose bytes и Docker socket; race tests подтверждают отказ до
  intent/consume/runner. `summarize_capacity_window` не сравнивает нестабильный
  Windows `ctime`, POSIX сохраняет его сверку. Executor+authorization: 69 passed;
  полный E8: 801 passed, 33 skipped, 1 warning; целевой набор: 138 passed,
  6 skipped. Ruff, py_compile и diff-check прошли. A22-N не начат.

## 1.0.993 — 2026-12-04, Europe/Moscow

- Добавлен A22-N-only fail-closed gate для DockerRootDir и active containerd
  persistent root по точным mountpoint, device и UUID-backed `findmnt` target;
  root-FS storage отклоняется, dedicated mount принимается только при полном
  совпадении. Missing/replaced mount покрыты тестами. Legacy D12 `read_sample()`
  и CLI неизменны. Capacity/external-observer suites: 85 passed, 5 skipped из-за
  Windows/Linux capabilities; package version remains 0.15.28.

## 1.0.992 — 2026-12-04, Europe/Moscow

- Read-only QGA на VM102 исполнил временную копию текущего pinned helper:
  `containerd_storage_sample()` определил `/var/lib/containerd` на `/`, device
  `8:1`; полный A22-N sample отказал по DockerRootDir с
  `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`. Временные файлы удалены, Docker daemon,
  VM и mounts не менялись. Это подтверждает Linux fail-closed path, но не
  dedicated-volume acceptance. Полный Windows E8 suite завершился 794 passed,
  31 skipped; package остаётся 0.15.28.

## 1.0.991 — 2026-12-04, Europe/Moscow

- Зафиксирован полный локальный Windows E8 pytest: 794 passed, 31 skipped, одна
  имеющаяся Starlette/httpx deprecation warning. Причины пропусков: Linux/POSIX
  filesystem, permission, symlink, flock и guest-loader возможности Windows;
  не настроены disposable PostgreSQL и service fixtures. Ruff, py_compile и
  diff-check для изменений прошли. Linux helper на VM не развёрнут и не принят;
  package остаётся 0.15.28.

## 1.0.990 — 2026-12-04, Europe/Moscow

- A22-N capacity sample теперь fail-closed проверяет persistent root реально
  работающего systemd containerd вместе с DockerRootDir и закреплённым ext4
  volume; идентичность containerd записывается внутри общей квитанции free
  space без двойного счёта. Обновлены observer pin, summary validation,
  регрессии, ТЗ, implementation prompt, agent.md и E8 README.
  Локально: 123 passed, 4 skipped; Ruff, py_compile и `git diff --check` прошли.
  Пропуски: Linux FS metadata, POSIX flock, root-owned fixture, POSIX guest
  loader. Linux helper на VM и полный стек ещё не проверены; VM и Docker не
  менялись. Package остаётся ровно 0.15.28.

## 1.0.989 — 2026-12-04, Europe/Moscow

- Synthetic executor tests теперь выставляют POSIX marker mode 0600 для
  проверки production file-permission guard и межпроцессной flock на Linux.
  Ограничено тестовыми фикстурами, без runtime/Docker changes. `git diff --check`
  прошёл; package remains 0.15.28.

## 1.0.988 — 2026-12-04, Europe/Moscow

- Зафиксирован read-only QGA/Linux probe актуального helper на VM102: root-FS
  Docker data-root ожидаемо отклонён как `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`.
  Отдельный Docker data-root не создавался, сервисы не менялись; live
  acceptance не установлена. Синхронизированы README, ТЗ, prompt и agent.md;
  `git diff --check` прошёл. Package remains 0.15.28.

## 1.0.987 — 2026-12-04, Europe/Moscow

- §10.1 ТЗ дополнен ссылкой на live A22-N состояние VM102 и точными
  предпусковыми блокерами; implementation prompt edition 1.0.12 отражает
  текущий fail-closed executor и storage guard. Docker/VM runtime не запускались;
  `git diff --check` прошёл. Package remains 0.15.28.

## 1.0.986 — 2026-12-03, Europe/Moscow

- Ужесточен только A22-N `read_a22n_sample`: DockerRootDir обязан иметь точный
  mountpoint `/srv/max-postiz-e1`, тот же device, что и базовый volume sample,
  и UUID из pinned policy по strict `findmnt` target/UUID. Проверены root-FS,
  точный dedicated mount, missing/replaced UUID и target. Legacy D12
  `read_sample()` и его schema/CLI не изменены. Capacity/external-observer:
  71 passed, 4 skipped на Windows/POSIX-specific этапах; package 0.15.28.

## 1.0.985 — 2026-12-03, Europe/Moscow

- ТЗ §10.1, implementation prompt и agent.md теперь указывают на точный статус
  A22-N и E8 README: candidate executor не принимает create, execution
  allowlist пуста, независимые owner/network/observer receipts и image/source
  pins отсутствуют. Добавлен read-only SSH/QGA снимок VM102 от 23:39 МСК:
  30,910 MiB MemAvailable, 36 GiB свободно на выделенном томе, Docker data-root
  на root FS, контейнеров нет. Executor+authorization: 67 passed; независимый
  review race fix прошёл; `git diff --check` прошёл. Runtime и 72-часовой прогон
  не запускались.

## 1.0.984 — 2026-12-03, Europe/Moscow

- Устранена межпроцессная check-then-append гонка в A22-N create marker:
  атомарная reservation выполняется под exclusive POSIX flock или Windows
  msvcrt lock и удерживает lock до durable `fsync`. Marker pre-provisioned с
  одним NUL sentinel; timeout блокировки закрывает попытку. Тест двумя
  процессами и разными authorization hash доказывает ровно один проход до fake
  runner. Executor: 8 passed; вместе с authorization: 67 passed. Execution
  allowlist остаётся пустым; package version 0.15.28.

## 1.0.983 — 2026-12-03, Europe/Moscow

- Добавлен отдельный A22-N create-only executor поверх signed authorization
  consume: проверяет external authorization/receipt pins, точные service и
  daemon/project-bound command, сохраняет one-shot intent до consume/эффекта и
  никогда не повторяет create. Любой ответ Docker считается unknown до
  read-only reconciliation; предшествующий intent закрывает последующие
  попытки. Execution allowlist оставлен пустым. Executor suite: 7 passed;
  executor + authorization: 66 passed. Ruff, py_compile и `git diff --check`
  прошли; package version остаётся 0.15.28.

## 1.0.982 — 2026-12-03, Europe/Moscow

- Recorded the second full PostgreSQL-enabled repository check: environment,
  wheel, lint, formatting, JavaScript, browser and diff stages passed; pytest
  exited with Windows `0xC0000005` at 31% without JUnit while running
  `test_postgres_idle_cycles_do_not_load_full_history` (report
  `data/check-runs/20261203T191010Z-10411a2a/report.json`). That isolated test
  passed both with watchdog disabled (18:15) and with the standard 120-second
  watchdog (18:20), so the full-process native fault remains unresolved. The
  in-flight PostgreSQL concurrency test passes. Linux full-suite verification
  remains open; no real sends, working-server changes or VM112 activity.

## 1.0.981 — 2026-12-03, Europe/Moscow

- Matched the PostgreSQL in-flight model/ready-dispatch regression watchdog to
  the measured synthetic path: 30 seconds for PostgreSQL, retaining 15 seconds
  for SQLite. Assertions proving ready dispatch completes while model work is
  blocked are unchanged. Targeted test passed (1 passed, 45.36 seconds); the
  full PostgreSQL check is being rerun. No external sends or working-server
  changes; VM112 remains off. Linux/production acceptance remains open.

## 1.0.980 — 2026-12-03, Europe/Moscow

- Recorded the full repository check result for the E8/A22-N consume-only slice:
  8,470 passed, 216 skipped, 0 failed/errors; report
  `data/check-runs/20261203T121200Z-fb798266`. PostgreSQL mode was attempted but
  could not start because `TEST_DATABASE_URL` is unset. Linux mount/flock
  acceptance remains untested. `git diff --check` is rerun after this entry.

## 1.0.979 — 2026-12-03, Europe/Moscow

- Serialized A22-N consume through final commit durability/read-back/poison
  handling with a bounded exclusive POSIX `flock` on the verified journal fd.
  Locking is required on production; timeout or unavailable lock fails closed.
  Added a post-commit ambiguity-window regression proving the next consumer
  waits and rejects on the durable poison marker. Targeted suite: 59 passed.
  Synthetic Windows SQLite tests do not establish Linux mount/durability
  acceptance. No Docker/SSH/VM or runtime effects.

## 1.0.978 — 2026-12-03, Europe/Moscow

- Hardened A22-N durable consume against waiting-writer poison races by
  rechecking the marker under the SQLite writer lock. Pinned exact consume
  schema/index inventory; reject triggers/views/extra objects and verify nonce
  in read-back. Added poisoned-waiter contention and trigger injection tests.
  Targeted authorization suite: 58 passed; Ruff, py_compile, schema validation
  and `git diff --check` passed. No Docker/SSH/VM; SQLite tests are synthetic and
  do not prove Linux mount/durability acceptance.

## 1.0.977 — 2026-12-03, Europe/Moscow

- Added signed A22-N create-authorization durable consumption before effects.
  Each call revalidates raw authorization/actual evidence, independent pins and
  current expiry, then records unique ID/nonce and exact raw/bindings hashes in
  a SQLite `BEGIN IMMEDIATE` transaction with DELETE/EXTRA durability, integrity
  checks, read-back and a persistent poison marker for ambiguous commit/fsync.
  Production is fixed to the pre-provisioned root-only subdirectory on the exact
  UUID-matched ext4 `/srv/max-postiz-e1` mount; missing state fails closed.
  Restore rollback has no anti-rollback witness; reconciliation is outside this
  change. Updated E8 README, TECHNICAL_SPEC, agent and prompt. Targeted tests: 56
  passed; Ruff, py_compile, schema and diff check passed. Windows SQLite tests do
  not establish Linux mount/durability acceptance. Gate remains empty; no
  executor, Docker/SSH/VM, or runtime effect.

## 1.0.976 — 2026-12-03, Europe/Moscow

- E1 README now records the library-only API, missing CLI/collector, caller
  evidence responsibilities, and the limit that local image IDs do not prove
  the deployed Compose or Docker target. Documentation-only; `git diff
  --check` passes. No runtime or VM change.

## 1.0.975 — 2026-12-03, Europe/Moscow

- Recorded final E1-preflight verification: root `scripts/check.py` passed on
  0.15.28 (4/4 wheel checks; 8,470 passed, 216 skipped, 0 failed; report
  `data/check-runs/20261203T101923Z-ed4e21b4`) and the E8/profiles/E1 platform
  suite passed 2,064 with 97 skips and one existing Starlette/httpx warning.
  PostgreSQL acceptance was not run because no explicit disposable test DSN was
  configured. Inspur VM100/101/102 inspection remained read-only; no container
  deployment or real delivery was performed. External A22-N gates remain open.

## 1.0.974 — 2026-12-03, Europe/Moscow

- Removed public inspector injection from E1 runtime preflight. Production
  calls now unconditionally verify the pinned Docker CLI and perform read-only
  image inspections. A private unit-test helper reports synthetic evidence as
  `synthetic_inspection_only_not_live`; regression coverage rejects the former
  public callback API. Targeted E1 tests: 19 passed; Ruff, py_compile, receipt
  schema validation, and `git diff --check` passed. No Docker/SSH/VM; production
  trust pins and approved receipts remain unavailable.

## 1.0.973 — 2026-12-03, Europe/Moscow

- Closed three E1 preflight review findings: expiry is checked against an
  internal UTC clock, inspect stdout is bounded to 256 bytes with stderr
  discarded, and the CLI executes through its already-hashed open fd to avoid
  path replacement between verification and exec. Added regressions for caller
  clock rejection, expiry after prior validation, oversized output and timeout.
  Focused tests: 19 passed; Ruff, py_compile, receipt schema/reuse manifest JSON,
  and `git diff --check` passed. No Docker/SSH/VM/runtime; production pins and
  receipts remain absent, so live preflight is unavailable.

## 1.0.972 — 2026-12-03, Europe/Moscow

- Added the offline E1 eight-image runtime preflight, closed receipt schema,
  synthetic regressions, and synchronized candidate-scope documentation and
  reuse manifest. Only after independent root-owned read-only trust pins and
  every signed receipt/source/merged-compose binding validate may it run the
  fixed read-only `docker image inspect` and pinned `/usr/bin/docker` SHA-256;
  no build/pull/create/start path exists.
  Production pins and receipts are absent, so actual preflight remains
  fail-closed. Focused tests: 17 passed; Ruff, py_compile, JSON Schema check, and
  `git diff --check` passed. No Docker, VM, SSH, runtime, or live acceptance.

## 1.0.971 — 2026-12-03, Europe/Moscow

- Removed trailing blank lines from the E1 Compose regression and E8 canonical
  prestart module after staged diff validation flagged them. No behavior changed;
  full root/platform test suites passed before this whitespace-only cleanup, and
  `git diff --cached --check` passes afterward. No runtime action.

## 1.0.970 — 2026-12-03, Europe/Moscow

- Recorded current-tree validation after A22-N authorization and parser changes.
  Root `scripts/check.py` run `20261203T081906Z-a1a0827c` passed all stages:
  root pytest 8,470 passed, 216 skipped, 0 failed; installed wheel 4/4.
  Separate E8 + profiles + E1 Compose suite passed 2,045 with 97 skips and one
  existing Starlette/httpx warning. Skips include missing isolated PostgreSQL
  DSNs and Windows/POSIX capability gaps. No VM, Docker runtime, owner/observer
  trust, synthetic delivery, or 72-hour A22-N acceptance is established.

## 1.0.969 — 2026-12-03, Europe/Moscow

- Added raw parser regressions for invalid UTF-8, trailing bytes after a valid
  document, and JSON-invalid `NaN`, `Infinity`, and `-Infinity` constants.
  The parser rejects them with the stable `A22N_AUTH_JSON_INVALID` code.
- Targeted E8 tests: 50 passed; Ruff, py_compile, schema check, and
  `git diff --check` passed. No full `scripts/check.py` or runtime check ran.

## 1.0.968 — 2026-12-03, Europe/Moscow

- Public `verify_authorization` and `verify_actual_evidence` no longer accept a
  caller-provided clock. The evidence function accepts raw signed bytes only
  and rechecks pins, signature, schema and expiry against current UTC every
  time before matching evidence.
- Regressions confirm forged dictionaries are rejected, expiry after an
  earlier validation blocks evidence comparison, and valid evidence remains
  informational. Targeted E8 pytest: 45 passed; Ruff, py_compile, schema and
  diff checks passed. Execution/consume remain fail-closed.

## 1.0.967 — 2026-12-03, Europe/Moscow

- `verify_actual_evidence` now takes the original raw authorization bytes and
  reruns signature, independent-pin, schema and current-expiry checks before
  comparing actual evidence. Caller-created status dictionaries are rejected.
- Added regressions for a forged dict, expiration after initial validation,
  and successful current authorization. Targeted E8 pytest: 45 passed; Ruff,
  py_compile, schema validation and `git diff --check` passed.
- Results remain informational; nonce consumption and Docker execution remain
  fail-closed.

## 1.0.966 — 2026-12-03, Europe/Moscow

- Trust-pin validation now binds the open file descriptor mount ID to the sole
  read-only `/run/secrets` mount and rejects stacked, duplicate, ancestor-only,
  mismatched, or file-specific mounts. Reads remain bounded and require a
  root-owned regular file.
- Added raw authorization JSON parsing with a 64 KiB cap, nesting limit 32,
  and duplicate-key rejection before dictionary/schema processing. Network IDs
  require a full 64-character lowercase hex Docker ID.
- Targeted E8 pytest: 43 passed; Ruff, py_compile, schema validation and
  `git diff --check` passed. No Docker or nonce consumption was enabled.

## 1.0.965 — 2026-12-03, Europe/Moscow

- Bound A22-N to a single canonical merged Compose file and exact Linux create
  command, fixed socket and sanitized environment. Disabled implicit `.env`
  loading with `COMPOSE_DISABLE_ENV_FILE=1`; rejected extra file paths,
  environment overrides, noncanonical/traversal paths, and Windows transports.
- Added independent Docker CLI and Compose plugin path/version/SHA evidence,
  bounded reads, and exact read-only `/run/secrets` mountpoint checks. Offline
  tests: 33 passed; Ruff, py_compile, schema validation, and diff-check passed.
- No production pins are installed. Consume and execution remain fail-closed;
  no Docker, SSH, VM, runtime, or delivery operation was performed.

## 1.0.964 — 2026-12-03, Europe/Moscow

- A22-N authorization now applies the strict schema before semantic parsing and
  compares observed VMID, NEWS instance, project, and 0.15.28 against the signed
  target, preventing a valid signature from masking malformed or wrong-runtime
  evidence.
- Added negative tests for malformed signed service values and target identity
  drift. Validation results will be appended after rerun; consume/execute remain
  closed.

## 1.0.963 — 2026-12-03, Europe/Moscow

- Corrected A22-N authorization boundaries: signature/payload validation is
  explicitly separate from actual evidence matching, which hashes supplied
  artifact bytes and compares observed network, volume, host, daemon, service,
  image and exact command facts. The versioned JSON Schema is applied by the
  verifier. Trust pins use the fixed root-owned read-only `/run/secrets` mount;
  production pins are absent.
- Targeted tests: 18 passed; Ruff and `git diff --check` passed. No Docker,
  SSH, VM, runtime, or external delivery was performed.
- Durable nonce consumption and execution remain fail-closed.

## 1.0.962 — 2026-12-03, Europe/Moscow

- Added an offline Ed25519 A22-N create-authorization envelope and strict
  verifier bound to VM102, NEWS, agent 0.15.28, candidate/lock/manifest/Compose,
  source and image receipts, network IDs, volume UUID, allowlists, expiry, and
  exact create argv/cwd/env/tool digest and version. Signer, policy, and
  owner-lock pins are read separately from an operator-managed trust file;
  no such production pins are present in this checkout.
- Added offline signature, pin-substitution, expiry, binding, and command tests.
  Targeted pytest: 16 passed; Ruff, py_compile, and `git diff --check` passed.
- Durable one-time nonce consumption is deliberately fail-closed because a
  cross-platform durable atomic CAS journal is not implemented. No Docker or
  runtime command is executed, and the empty NEWS RU execution-status gate is
  unchanged. These tests use disposable cryptographic test keys only.

## 1.0.961 — 2026-12-03, Europe/Moscow

- Corrected the staged A22-N create-only command in the spec, implementation
  prompt, agent guide and D12 runbook: `docker compose create` does not accept
  `--no-start`; this subcommand creates containers without starting them.
  Retained `--pull never --no-build` and all one-time authorization controls.
- Checked against the official Docker Compose CLI reference. No remote Compose
  command was run; VM102 verification is still blocked by this workstation's
  unreachable Wi-Fi path to Inspur.

## 1.0.960 — 2026-12-03, Europe/Moscow

- The exact current platform regression passed: `profiles` + E8 + E1 editorial
  Compose, **1,995 passed, 97 skipped, 1 existing Starlette/httpx warning**;
  JUnit is under ignored `data/check-runs/20261203T-platform-e8-0.15.28/`.
  Skips include unavailable profile-specific disposable PostgreSQL DSNs and
  Windows/Linux filesystem differences. This does not establish PostgreSQL,
  Docker runtime, VM102, or live-source acceptance. Root `scripts/check.py`
  separately passed 8,470 / 216 skips. VM102 DB cleanup and PostgreSQL
  acceptance remain pending LAN recovery.

## 1.0.959 — 2026-12-03, Europe/Moscow

- Current 0.15.28 root verification passed as run `20261203T041411Z-59de5fae`:
  8,470 passed, 216 platform/configuration skips, no failures or errors; lint,
  format, JS, browser, wheel and diff gates passed. PostgreSQL coverage was not
  included in that pass.
- The separate `--postgres` attempt `20261203T054216Z-f0455bee` is incomplete:
  a 120-second PostgreSQL connect timeout followed loss of the Wi-Fi route and
  SSH tunnel to test VM102. The process was stopped without accepting partial
  results. Its isolated temporary PostgreSQL container and local ignored secret
  need cleanup after Inspur connectivity returns. No production service, VM112,
  or external destination was changed; no real sends. The A22-N execution gate
  remains closed pending approved receipts and runtime acceptance.

## 1.0.958 — 2026-12-03, Europe/Moscow

- Added the candidate-only bridge from signed external-network receipt pairs to
  the NEWS canonical candidate. The builder consumes raw signed evidence and
  source artifacts, requires a trusted owner-lock digest, and binds exact
  policy/receipt/Compose/lock hashes, network ID and endpoint-identity digest.
  Only the pinned `control` network and `profile-api` attachment pass; the
  ordinary canonical external-network path still fails closed, and execution
  remains disabled. Focused E8 tests: 93 passed, 9 platform-specific skips;
  Ruff, py_compile and scoped diff-check passed. No VM/runtime/network action;
  production owner evidence remains absent and manifest incomplete. Package is
  0.15.28.

## 1.0.957 — 2026-12-03, Europe/Moscow

- Expanded A22-N storage regressions: independently failing Docker-root byte and
  inode floors, each data-root/mount/device identity mutation, missing test-volume
  mount before Docker query, Docker info failure/malformed response, and legacy
  D12 parser filtering of the new storage field. Focused E8 suite: 116 passed, 4
  Windows/POSIX skips. The immediately prior full check passed at
  `20261203T022728Z-da86b65b` with 8,470 passed and 216 skips; only tests and this
  changelog entry changed afterward. Live Linux sampler/VM acceptance remain open.
  Agent stays 0.15.28.

## 1.0.956 — 2026-12-03, Europe/Moscow

- Full checkout verification after the A22-N capacity change passed
  `scripts/check.py` run `20261203T022728Z-da86b65b`: 8,470 passed, 0
  failed/errors, 216 platform/configuration skips. Report is in
  `data/check-runs/20261203T022728Z-da86b65b/report.json`. Linux Docker-root
  sampler, PostgreSQL integration, current VM image build, trusted observer
  identity receipt, and A22-N acceptance remain unverified/blocked. Agent stays
  0.15.28; no runtime or VM modifications.

## 1.0.955 — 2026-12-03, Europe/Moscow

- Added separate Docker data-root filesystem accounting to A22-N while retaining
  the legacy D12 sample/parser contract. Observer validates and preserves the
  nested storage identity; window analysis requires stable Docker-root identity
  and both capacity floors alongside data-volume floors for the A22-N PSI gate.
  Filesystem capacity is read through a held directory descriptor and a path
  replacement fails closed. Updated pinned guest-helper SHA and runbooks.
  Focused E8 tests: 94 passed, 4 Windows/POSIX skips; diff check passed. Live
  Linux sampler is still pending on VM102; A22-N remains blocked by missing
  trusted identity pin and incomplete deployment receipts. No VM/runtime change;
  agent remains 0.15.28.

## 1.0.954 — 2026-12-03, Europe/Moscow

- Fixed A22-N external observer targeting: it now points to the verified Inspur
  PVE host `10.20.30.69` with the matching ED25519 fingerprint, rather than the
  separate Proxmox node. Added a static regression. The observer remains
  fail-closed because the trusted identity-file hash is unconfigured and the
  guest helper is absent. Tests: 34 passed, 3 Windows/POSIX skips. No VM/runtime
  changes; agent remains 0.15.28.

## 1.0.953 — 2026-12-03, Europe/Moscow

- Recorded the live read-only VM102/Proxmox snapshot and prestart result in the
  E8 runbook. VM102 is running, but no A22-N containers or helper are present;
  Docker data root is on the root filesystem and the execution gate rejects the
  candidate. Focused offline checks: 160 passed, 10 platform skips. No VM, VM113,
  production, or destination changes; agent remains 0.15.28.

## 1.0.952 — 2026-12-03, Europe/Moscow

- Verification addendum for the root check runner: run
  `20261203T003620Z-63776957` completed environment, dependencies, wheel, lint,
  format, JavaScript, browser, pytest and final diff stages. Pytest reported 8,470
  passed, 0 failed/errors and 216 platform/configuration skips. This does not
  establish live platform acceptance or close the incomplete A22-N manifest.
  Package remains 0.15.28; no runtime/VM action.

## 1.0.951 — 2026-12-03, Europe/Moscow

- Recorded the root check-runner formatting follow-up. The prior full suite
  completed 8,470 passed, 0 failed, 216 skipped, but the run failed formatter and
  final diff checks. The root tooling tests pass after formatting (102 passed,
  one existing Starlette/httpx warning); a new full check is pending. No platform
  runtime or package version change; agent remains 0.15.28.

## 1.0.950 — 2026-12-03, Europe/Moscow

- Synced the platform change history with the root test harness correction:
  synthetic normal-pytest runs now write one passing JUnit case, while the
  installed-wheel fixture remains unchanged. This responds to three reported
  helper-only failures; tests were not rerun in this turn. No runtime/VM action;
  package remains 0.15.28.

## 1.0.949 — 2026-12-03, Europe/Moscow

- Recorded the root check runner's optional external pytest basetemp behavior
  in the project change history. The default remains per-run storage under
  `data/check-runs`; an override creates a unique target outside the checkout,
  preserves all reports in the check-run directory, and fails closed on unsafe
  or pre-existing targets. Regression tests were added but not run per
  coordinator instruction. This tooling change does not establish platform or
  runtime acceptance; package remains 0.15.28.

## 1.0.947 — 2026-12-03, Europe/Moscow

- Corrected Windows receipt-input cross-API identity checks to ignore ctime
  differences between `lstat` and opened-handle `fstat`, while preserving
  ctime checks in same-API path snapshots and descriptor read-before/after
  mutation checks. Added stable-file identity and Windows reader regressions;
  updated the NEWS-stack empty `security_opt` expected code. Tests remain
  pending because the coordinator requested no test runs before review. No
  runtime/VM changes; package remains 0.15.28.

## 1.0.946 — 2026-12-03, Europe/Moscow

- Verification correction: root `scripts/check.py` run
  `20261202T212911Z-afe23787` terminated with ENOSPC: tests logged 8,269
  passed, 40 failed, 155 errors, and 216 skipped. The run is not successful;
  `data/check-runs/20261202T212911Z-afe23787/report.json` is 0 bytes, so its
  final structured report is unavailable. The root check does not include the
  E8 platform suite. The coordinator reports basetemps were preserved/moved to
  D:. E8 targeted suites for this patch remain pending; manifest stays
  incomplete, package 0.15.28.

## 1.0.945 — 2026-12-03, Europe/Moscow

- Fixed RPC image Dockerfile/COPY paths relative to its actual platform build
  context. Canonical lock validation now keeps manifest digest and local image
  ID independent, and both code and schema reject security options beyond the
  single pinned `no-new-privileges:true`. Added static path and adversarial
  candidate regressions. The offline synthetic Compose config render used CLI
  5.5.1 and updated the two affected input hashes plus effective-config digest;
  no build/runtime/VM action. Full `scripts/check.py` ended ENOSPC and does not
  cover the platform E8 suite; targeted pytest is pending coordinator review.
  Production manifest stays incomplete, execution gate stays closed, package
  remains 0.15.28.

## 1.0.944 — 2026-12-03, Europe/Moscow

- E1 and profiles offline suites passed: 1,295 passed, 67 skipped, one
  Starlette/httpx warning. Root fixture plugin was explicitly loaded for E1.
  Skips require disposable PostgreSQL test DSNs, Linux/POSIX filesystem
  behavior or Windows symlink privilege; E1 continuous PostgreSQL fixture
  skipped because `TEST_DATABASE_URL` is not configured. No Docker, VM,
  database service or runtime integration was run.

## 1.0.943 — 2026-12-03, Europe/Moscow

- Documented that the historical VM102 A22-N `exact_pass` source comparison
  covered the 1 December source snapshot only. The staged NEWS prepare image
  does not contain the current checkout versions of three NEWS source files;
  rebuild and re-pin are required before runtime use. The VM102 image-stage
  receipt reports zero containers started, and its QGA baseline predates image
  staging. No VM/Docker/runtime action; A22-N 72-hour acceptance remains not
  started and the execution gate stays closed.

## 1.0.942 — 2026-12-03, Europe/Moscow

- E8 static-analysis addendum: Ruff passed on all changed Python files and
  `py_compile` compiled all 37 changed Python files. Repository-wide Ruff over
  E8/E1/profiles still reports 16 findings in unchanged legacy paths; none were
  auto-fixed. `git diff --check` passes. These local checks do not prove
  runtime/VM acceptance; package remains 0.15.28 and production manifest remains
  incomplete.

## 1.0.941 — 2026-12-03, Europe/Moscow

- Full E8 offline test suite completed on Windows with platform import paths:
  681 passed, 30 skipped, one Starlette/httpx deprecation warning. Skips cover
  Windows/POSIX filesystem capabilities, unavailable PostgreSQL/service
  fixtures, and missing pinned fixture plugins. This does not establish
  container, VM, external-network, database-service, or delivery acceptance.
  Log: `data/check-runs/20261203-e8-full-tests.log`; manifest remains incomplete.

## 1.0.940 — 2026-12-03, Europe/Moscow

- E8 control-network binder plus canonical-prestart regression completed:
  50 passed, 6 skipped for Windows symlink creation and POSIX `openat`/
  permission-bit capabilities. External networks remain rejected by canonical
  prestart; candidate binding is non-executable and execution statuses remain
  empty. No Docker, VM, runtime, PostgreSQL, or live delivery was checked.

## 1.0.939 — 2026-12-03, Europe/Moscow

- Verification addendum for the current E8 candidate binder and platform tree:
  root `python scripts/check.py` passed on the exact checkout, report
  `data/check-runs/20261202T195110Z-b5362cb3/report.json`, package 0.15.28,
  8,464 passed / 216 skipped / 0 failed or errors. The skips cover Linux/POSIX
  capabilities, unavailable Windows symlink privilege, and absent PostgreSQL
  QA configuration (`TEST_DATABASE_URL`). PostgreSQL and live delivery were
  not checked. This local run does not establish VM/runtime or production
  acceptance; manifest remains incomplete and execution stays fail-closed.

## 1.0.938 — 2026-12-02, Europe/Moscow

- Made A22 owner-control and NEWS-external-control network parsing fail closed
  on unrecognized properties, including `enable_ipv6`/`attachable`; NEWS may
  specify only the external reference and name. Focused binder regression:
  23 passed; Ruff, py_compile, and `git diff --check` passed. Existing policy and
  schema semantics were not widened, external networking remains unsupported by
  the execution gate, and production manifest remains incomplete. No Docker,
  runtime, or VM action; agent package remains 0.15.28.

## 1.0.937 — 2026-12-02, Europe/Moscow

- Added candidate-only A22 cross-binding for separately owned control-plane and
  NEWS Compose artifacts. NEWS external control is pinned to `profile-api` only;
  owner service image refs, local image IDs, image-config hashes and receipt
  references are distinct; complete service network attachments are compared.
  The NEWS lock records the owner-lock SHA and an independent trust pin is
  required, but no real pin/artifacts are checked in. Policy v1, canonical
  external-network rejection and the empty execution gate are unchanged.
  Targeted binder + canonical-prestart tests: 44 passed, 6 skipped (Windows
  symlink privilege and POSIX openat/mode checks); Ruff, py_compile, JSON/schema
  validation and `git diff --check` passed. No runtime, Docker, VM, or live
  network check was performed. Manifest remains incomplete; agent 0.15.28.

## 1.0.936 — 2026-12-02, Europe/Moscow

- Hardened A22 signed receipt artifact validation with family-specific IPAM
  subnet/range membership, reserved-address and ambiguity checks, unique
  container names, bounded JSON nesting, and bounded regular-file CLI inputs.
  POSIX uses descriptor-relative no-follow/nonblocking opens; Windows rejects
  reparse components and verifies the opened handle against path identities.
  Targeted receipt suite: 34 passed, 3 skipped; Ruff, py_compile, policy/receipt
  schema JSON parsing, and diff check passed. Windows symlink creation was
  unavailable to the test account; POSIX FIFO/device cases did not run on this
  host, while a synthetic reparse-attribute check passed. This remains artifact
  verification only; no runtime/VM inspection or production authorization exists.

## 1.0.935 — 2026-12-02, Europe/Moscow

- Added versioned artifact-only schemas and a read-only verifier for paired
  Ed25519 A22 shared control network receipts. The pinned policy binds host,
  signer, project/instance identities, Compose/lock hashes, service/image
  allowlists, network definition and freshness. Precreate requires exactly the
  owner baseline; postcreate requires the unchanged network/owner endpoints plus
  the exact NEWS locked service set. Compose external ownership is distinct from
  Docker `Internal`. Synthetic adversarial tests: 20 passed; Ruff, py_compile,
  schema JSON parsing, and diff check passed. No real owner policy/key/receipts or
  collector exist; external network support and execution gate remain fail-closed.

## 1.0.934 — 2026-12-02, Europe/Moscow

- Pinned the generated NEWS project's exact external `control` network
  membership to `profile-api` alone. Added checks against DB/init/poll/prepare/
  Postiz attachment drift. Legacy external-network inventory and contradictory
  merged `control` definition are now explicitly historical fixture diagnostics;
  generated artifact SHA values are snapshot provenance, not production pins.
  Targeted inventory/provenance suite: 8 passed; manifest JSON and diff check
  passed. External-network runtime support remains fail-closed and production
  status incomplete.

## 1.0.933 — 2026-12-02, Europe/Moscow

- The offline boundary regression now checks the actual generated control and
  NEWS Compose artifact bytes and their snapshot hashes, not only manifest
  fields. It verifies separate project names, the control DB/init inventory and
  internal owner network, and NEWS's exact external reference with no network
  creation properties. Docs clarify owner-first inspection order and that it
  grants no runtime authorization. Targeted full-merge/inventory suite: 8 passed;
  manifest JSON and `git diff --check` passed. Network identity, owner receipt,
  and live cross-project reachability remain unestablished; manifest incomplete.

## 1.0.932 — 2026-12-02, Europe/Moscow

- Corrected E8 scope across manifest, README, TECHNICAL_SPEC, IMPLEMENTATION_PROMPT
  and agent.md: production NEWS and shared control plane are separate Compose
  projects. Control owner creates `internal=true` network; NEWS references it as
  `external=true` and its target service set is profile-api/news-poll-worker/
  news-prepare, without Postiz/OpenCode/control DB. The 18-service merged render
  is only a synthetic model/dependency fixture; its contradictory control
  network is diagnostic and not production acceptance. Added structural guard.
  Targeted offline full-merge/inventory suite: 8 passed; `git diff --check` passed.
  External-network validator support remains absent/fail-closed; owner identity,
  receipt and cross-project reachability remain unestablished. No runtime/VM.

## 1.0.931 — 2026-12-02, Europe/Moscow

- NEWS OpenCode now strips all child environment variables with case-insensitive
  `OPENCODE_CONFIG` prefix, including `OPENCODE_CONFIG_DIR`, `_CONTENT`, future
  keys and mixed-case variants. Regression also confirms unrelated `PATH` stays
  intact. Focused RPC and offline Compose-provenance checks: 14 passed, 1 Windows
  POSIX-mode skip; Ruff, py_compile, source hash consistency and diff check passed.
  Candidate status remains incomplete; no runtime/VM was started.

## 1.0.930 — 2026-12-02, Europe/Moscow

- Corrected NEWS OpenCode startup config discovery: V2 does not reliably honor
  `OPENCODE_CONFIG`, so the wrapper verifies the nested config, its deny-all tool
  policy, private ownership/mode and no-symlink identity; it atomically publishes
  identical bytes at `/runtime/opencode.json`, clears ambient config env vars,
  and runs with cwd `/runtime`. Dockerfile makes `/runtime` tree UID/GID
  10001:10001 and mode 0700 before fresh named-volume copy-up. Manifest source
  hashes were refreshed. Focused wrapper plus offline merged-Compose provenance:
  14 passed, 1 Windows-only POSIX-mode skip; Ruff, py_compile and diff check passed.
  Pinned OpenCode 2.0.17 binary is absent on this host, so `debug-config`/effective
  settings readback is not established; candidate remains incomplete.

## 1.0.929 — 2026-12-02, Europe/Moscow

- E8 OpenCode startup now sets `OPENCODE_CONFIG` to the exact file produced by
  `news_opencode_native.configure` and fails closed before process start when the
  config path is absent, symlinked or unresolved. RPC Dockerfile pre-creates the
  runtime config directory and chowns `/runtime` recursively to UID/GID
  10001:10001 so a fresh named-volume copy-up is writable. Regression tests cover
  argv/env, no token/password logging, absent config refusal and image ownership
  instructions; source hashes are refreshed. Focused offline suite: 14 passed;
  Ruff, py_compile, compose provenance and diff check passed. No runtime/VM; live
  named-volume ownership remains unverified.

## 1.0.928 — 2026-12-02, Europe/Moscow

- Resolved four stale descriptions of the NEWS RU OpenCode graph without deleting
  historical evidence. README and REUSE_MANIFEST label 28 November shared-
  namespace evidence as historical; TECHNICAL_SPEC records the offline split;
  IMPLEMENTATION_PROMPT now states worker DB/control+RPC and sidecar RPC+model
  attachments. Contract-focused pytest: 30 passed; `git diff --check` passed.
  Candidate remains incomplete and non-executable; no runtime/VM was used.

## 1.0.927 — 2026-12-02, Europe/Moscow

- Verification addendum for E8 NEWS RU OpenCode network isolation: the final
  focused canonical prestart, NEWS stack, downstream plan, RPC, full-merge
  provenance and model-editor suite passed **188 tests, 6 skipped**. Skips are
  Windows-only symlink, POSIX metadata and openat capability cases. Ruff,
  py_compile, manifest/schema JSON parsing and `git diff --check` passed. Offline
  merge used only `docker compose config`; no daemon/runtime or VM. Candidate
  remains incomplete/non-executable pending external owner, runtime reachability,
  and image receipt evidence.

## 1.0.926 — 2026-12-02, Europe/Moscow

- NEWS RU OpenCode RPC candidate is reconciled across Compose, canonical prestart,
  downstream lock schema, fixtures, README, TECHNICAL_SPEC, IMPLEMENTATION_PROMPT,
  and agent.md. Worker attaches to required DB/control networks plus `opencode_rpc`;
  sidecar attaches only to `opencode_rpc` and `profile_model`, with exact private
  bind IP and no published host port. Legacy service namespace sharing is rejected.
  Focused canonical/network/RPC/merge/model-editor pytest: 182 passed, 6 skips for
  Windows symlink/POSIX permission/openat capabilities. Remaining E8 tests, Ruff,
  py_compile, manifest checks, and diff check are pending. Candidate remains
  incomplete/non-executable; external network ownership, runtime reachability,
  and derived RPC image receipt are not established. No Docker runtime/VM.

## 1.0.925 — 2026-12-02, Europe/Moscow

- E8 architecture is synchronized across TECHNICAL_SPEC 1.0.11,
  IMPLEMENTATION_PROMPT 1.0.11, agent.md, README and manifest. Shared control
  remains external to the profile; current Compose's contradictory `control`
  declaration stays unresolved. OpenCode namespace-sharing is classified as a
  historical candidate risk, and the required `opencode_rpc` topology plus
  negative connectivity checks are now explicit. The current lock still cannot
  represent this target or independently inspect the shared external network.
  Final focused merge test: 1 passed; Ruff, manifest JSON parse and diff check
  passed. The full offline suite result is recorded in 1.0.924; no runtime/VM.

## 1.0.924 — 2026-12-02, Europe/Moscow

- E8 manifest and offline Compose regression now pin both direct service/network
  attachments and the inherited OpenCode sidecar routes. README names the DB and
  control-plane reachability as an unresolved security blocker, documents the
  dedicated `opencode_rpc` target design, and retains the shared control DB as
  externally owned pending exact network inspection. Candidate remains
  incomplete. Full E8/Profiles/E1 Compose suite: 1,895 passed, 92 skipped,
  1 Starlette/httpx deprecation warning; skips require unavailable DB/service
  fixtures or Linux/POSIX filesystem semantics. No VM/runtime or real delivery.

## 1.0.923 — 2026-12-02, Europe/Moscow

- E8 NEWS RU offline Compose regression now pins every service-to-network edge,
  allowed network namespace mode, and the absence of `extra_hosts`/link routes.
  It keeps all six external network owners explicitly unresolved, including the
  contradictory `control` declaration, and guards the candidate-only status.
  Focused pinned-host Compose render: 1 passed. Security review still finds
  OpenCode namespace inheritance across DB/control networks; architectural
  review confirms shared control-plane ownership must stay external. No Docker
  runtime, VM, production service, or external delivery was tested.

## 1.0.922 — 2026-12-02, Europe/Moscow

- E8 Postiz provenance is now described as a pinned VM100 test image ID plus
  hash-snapshotted README source evidence; the offline assertion does not verify
  receipt bytes or an image attestation. The manifest key names and unresolved
  image blockers now make that scope explicit. Added regressions for exact
  `not_established` / `rendered_candidate_only_not_production_acceptance` states.
  Exact 0.15.28 offline suite across `deployment/e8`, `profiles`, and the E1
  editorial Compose test: 1,895 passed, 92 skipped, 1 existing Starlette/httpx
  deprecation warning. Skips require Linux/POSIX filesystem semantics or
  unavailable disposable PostgreSQL/service fixtures. No Docker runtime, VM,
  PostgreSQL acceptance, or external sends were exercised. `git diff --check`
  and Ruff/py_compile for the touched E8 test passed.

## 1.0.921 — 2026-12-02, Europe/Moscow

- E8 canonical bind-root and secret-source hashing now repeats the complete
  no-follow descriptor walk after hashing and verifies final pathname identity,
  detecting file, directory-root, and secret rename/replacement. A22 QGA
  guest-side loader checks volume UUID before/after, securely opens the helper
  by O_NOFOLLOW fd, requires root:root protected directories and a root:root
  regular file, verifies pinned SHA-256
  `7b7aee224c5afb0d2167a6dd8512512b8ef9e9ae75648e1b04cd51fa1a45ab4b`, checks
  fstat/path identity around execution, and runs only verified bytes. Stable
  allowlisted error codes replace raw stderr/content. Focused suites: 60 passed,
  9 skipped; Ruff, py_compile, pin consistency, and diff check passed. The
  POSIX guest-loader execution harness is skipped on Windows; no VM/runtime or
  Compose was run. Manifest remains incomplete and execution gate empty.

## 1.0.920 — 2026-12-02, Europe/Moscow

- E8 offline NEWS RU merge now resolves Postiz to the exact E3 Postiz 2.26.0
  VM100 test image ID and binds the E3 README image receipt into snapshot
  provenance. The E1 2.25.1 historical candidate remains unchanged. Added exact
  image/readme evidence assertions and a negative old-image-digest regression.
  Manifest remains incomplete: 17 service image pins and all runtime
  effective-config receipts are absent. Targeted offline full-merge test:
  7 passed; no container creation, VM, or runtime checks.

## 1.0.911 — 2026-12-02, Europe/Moscow

- E1 offline Compose candidate now includes a separate instance-scoped editorial
  PostgreSQL service. The preparation-only adapter uses the real
  `ReserveServerCycle.prepare_once()`; a regression traps `run_once()`,
  `_schedule()` and `HourlyArticleCycle.publish()`. Runtime Compose regression:
  3 passed; Ruff, py_compile, JSON/YAML parse, and diff check passed. Updated the
  E1 runbook/spec/prompt/agent and marked these inputs in the A22 manifest as
  candidate-only. No containers/runtime/VM were used. Production remains
  blocked by missing model gateway and profile-api linkage, immutable image and
  launcher receipts, secret-file support, and migration/backup/restore proof.

## 1.0.908 — 2026-12-02, Europe/Moscow

- E8 A22: bind/secret file hashing now checks descriptor mtime/ctime stability
  around reads; deterministic same-size metadata race regression passes. Pin
  `/srv/max-postiz-e1` owner/group to root:root. Explicit Compose volume names
  must exactly equal `<instance_id>_<logical_volume_key>`, preventing collisions
  for overlapping instance prefixes. Focused canonical modules: 38 passed, 5
  Windows symlink/POSIX-mode skips. README/TECHNICAL_SPEC updated; create-only
  revalidation remains mandatory. No runtime/VM; inventory remains incomplete.

## 1.0.907 — 2026-12-02, Europe/Moscow

- E8 A22 file and secret digest readers now compare device/inode, mode, size,
  mtime and ctime before/after hashing and the current path identity; a same-size
  content mutation detected during the read fails closed. Added a deterministic
  metadata-change regression. README/TECHNICAL_SPEC record the check and retain
  the later create-only revalidation requirement. Targeted tests are rerunning;
  no runtime/VM was used.

## 1.0.906 — 2026-12-02, Europe/Moscow

- E8 A22 bind `source_sha256` is computed and compared with pinned lock data:
  file-byte digest or deterministic sorted tree digest over relative POSIX path,
  type, mode, and regular-file content digest. Symlinks/special files fail
  closed. Explicit volume names must start with the exact `<instance_id>_`
  prefix; unnamed volumes remain project-scoped. Added tampered file/tree and
  cross-instance name regressions. Focused canonical tests: 35 passed, 5 Windows
  symlink/POSIX-mode skips. README and TECHNICAL_SPEC describe the digest and
  create-only revalidation limit. No runtime/VM; production inventory remains
  incomplete.

## 1.0.905 — 2026-12-02, Europe/Moscow

- E8 A22 canonical prestart hardening: host-backed named-volume driver options
  and external networks fail closed; bind mount paths are resolved without
  following symlink components and must remain inside the pinned root. Secret
  source files must be regular files under the protected per-instance secrets
  directory; actual content digest, owner/group and private mode must match the
  lock. Focused `test_a22n_canonical_prestart.py` +
  `test_a22n_prestart_news_stack.py`: 31 passed, 4 Windows capability skips.
  No runtime/VM; production manifest is still incomplete, and external networks
  remain unsupported until separate runtime-inspection evidence exists.

## 1.0.904 — 2026-12-02, Europe/Moscow

- E8 документация синхронизирована с отдельным root `scripts/check.py`
  `20261202T032555Z-acb50f11`: package 0.15.28, wheel/dependency/lint/format/JS/
  browser/diff stages passed; root pytest 8,464 passed, 216 skipped, 0 failed/errors
  (4,623.36 s). `postgres_requested=false`; `scripts/check.py` не включает platform
  E8 scopes. Runtime, VM, live services, PostgreSQL или доставка не проверялись.

## 1.0.902 — 2026-12-02, Europe/Moscow

- Обновлены E8 README и контрактные документы: отдельная A22-N targeted suite
  (135 passed, 4 Windows/environment skips) и оставшиеся E8 модули (442 passed,
  14 skips, 1 Starlette/httpx warning) на 0.15.28; результаты не объединены.
  Записаны scope, команды, skip causes и отсутствие runtime/доставки. Root
  `scripts/check.py` ещё выполняется; его результат не приписан.

## 1.0.901 — 2026-12-02, Europe/Moscow

- E8 A22-N: added synthetic two-network regressions for duplicate runtime Docker
  network IDs/names in builder and plan validation; retained precise fail-closed
  assertions for malformed or incomplete runtime evidence and locked network
  artifacts. Targeted A22 modules: 135 passed, 4 Windows/environment skips;
  remaining E8 deployment tests: 442 passed, 14 skips. Ruff, `py_compile`, five
  JSON Schema meta-validations, and `git diff --check` passed. Package verified
  as 0.15.28. Skips are platform limitations or absent disposable PostgreSQL/
  fixture services; no Docker, VM, runtime, network, or external publishing was
  used. This does not establish production lock completeness or live acceptance.

## 1.0.900 — 2026-12-02, Europe/Moscow

- E8 A22-N: `validate_plan` now detects duplicate runtime network IDs/names
  before lock-definition comparison, matching the builder's stable failure
  behavior for mutated candidate artifacts. Targeted tests are being rerun;
  no runtime/VM was used.

## 1.0.899 — 2026-12-02, Europe/Moscow

- E8 A22-N: detect duplicate assigned Docker network IDs/names before comparing
  each runtime definition to its lock, preserving the stable
  `A22N_RUNTIME_NETWORK_ID_COLLISION` result for duplicate runtime names.
  Targeted tests are being rerun; no runtime/VM was used.

## 1.0.898 — 2026-12-02, Europe/Moscow

- E8 A22-N: builder and plan validator reject duplicate Docker network IDs or
  runtime names across distinct logical network keys. Runtime evidence schema
  documents the cross-entry invariant that JSON Schema cannot express alone.
  Targeted regression is pending Test Writer; no runtime/VM was used.

## 1.0.897 — 2026-12-02, Europe/Moscow

- E8 A22-N: plan role records now use normalized service evidence, so the
  OpenCode sidecar exposes only its target's inherited logical networks.
  Closed role schemas explicitly enumerate base and role-specific properties,
  removing the `allOf`/`unevaluatedProperties` validation ambiguity. Targeted
  pytest is pending Test Writer; no runtime or VM was used.

## 1.0.896 — 2026-12-02, Europe/Moscow

- Документация E8/§10.1 описывает downstream `a22n-plan.schema.json` v2:
  exact image aliases/pins и security flags; bridge/internal network definitions,
  options/IPAM и Compose attachments; dynamic runtime IDs/endpoints; отдельную
  сверку raw `HostConfig.NetworkMode` с normalized OpenCode service-mode и точным
  namespace target. Targeted tests pending Test Writer. Production lock extension
  и runtime inspect evidence отсутствуют; candidate_only, gate пуст, runtime не
  запускался. API/profile/Compose не менялись.

## 1.0.895 — 2026-12-02, Europe/Moscow

- Hardening A22-N downstream contract: per-image-key alias patterns are derived
  from the fixed alias allowlist, with `llama_router` limited to its direct SHA ID;
  Compose/runtime/lock now require explicit `privileged=false` and
  `no-new-privileges:true`. Runtime evidence separates normalized network mode
  from raw Docker mode. The only namespace-sharing path is OpenCode
  `service:news-prepare` mapped to `container:<pinned-target-ID>`, with inherited
  target network IDs and no own endpoint. Ruff, `py_compile`, JSON Schema checks,
  and `git diff --check` passed; targeted tests are pending. No runtime/Docker/VM;
  production network IDs are absent and execution remains blocked.

## 1.0.894 — 2026-12-02, Europe/Moscow

- E8/A22-N downstream plan schema v2 и валидатор связывают exact Compose network
  definitions (bridge/internal/name/allowed options/IPAM), статические service
  attachments в lock, и динамические network/container/endpoint/MAC/IP evidence
  в отдельном runtime artifact. IP addresses проверяются по закреплённому IPAM.
  `no-new-privileges:true` обязателен и точно совпадает в Compose, runtime и lock.
  Ruff, `py_compile`, JSON Schema validation и `git diff --check` прошли;
  targeted pytest ожидает Test Writer. Runtime/VM/Docker не запускались; реальные
  network IDs не выдумывались, production lock extension отсутствует и execution
  gate остаётся пустым.

## 1.0.893 — 2026-12-02, Europe/Moscow

- E8 canonical prestart documentation обновлена по targeted synthetic run:
  `test_a22n_memory_inventory.py`, `test_a22n_prestart_contract.py`,
  `test_a22n_prestart_news_stack.py`, `test_a22n_canonical_prestart.py` —
  57 passed; Ruff, `py_compile`, `git diff --check` прошли. Это не полный
  project check и не production acceptance. Docker/VM/runtime не запускались;
  checked-in production manifest остаётся incomplete, pins не подтверждены.

## 1.0.892 — 2026-12-02, Europe/Moscow

- Синхронизированы E8 README, TECHNICAL_SPEC, prompt и agent.md с актуальным
  synthetic complete 15-service fixture и positive builder regression в
  `test_a22n_canonical_prestart.py`. Targeted test result pending; suite не
  заявлен пройденным. Результат ограничен `candidate_only`, без production pins,
  runtime или acceptance. Проверка: `git diff --check`; код, тесты, Docker и VM
  не менялись/не запускались.

## 1.0.891 — 2026-12-02, Europe/Moscow

- Добавлены тесты полного синтетического 15-service NEWS RU inventory для
  canonical A22-N builder, включая Postiz UI, точную роль OpenCode sidecar и
  `network_mode: service:news-prepare`; проверены pins, no-new-privileges,
  service-set, malformed/duplicate JSON, UID/GID и fail-closed incomplete manifest.
  Sampler регрессии подтверждают image/container pins для ролей, workloads и
  support services. Targeted pytest: 57 passed; Ruff, py_compile и git diff --check
  прошли. Все pins/receipts синтетические `.invalid`; production manifest остаётся
  incomplete, Docker/VM/runtime не запускались.

## 1.0.890 — 2026-12-02, Europe/Moscow

- Исправлена проверка A22 sampler: `api` role и `profile_api` workload должны
  указывать на один Compose service; точное ожидаемое пересечение проверяется
  без сравнения разнородных типов. Добавлена regression на чужой API service.
  Targeted pytest ждёт завершения code freeze; runtime/VM/Docker не запускались.

## 1.0.889 — 2026-12-02, Europe/Moscow

- Исправлен canonical lock `roles`: ключи принимают Compose service names
  (`news-prepare`, `postiz-db`), значения ограничены синтаксисом role names.
  Regression после первоначального schema rejection передана Test Writer;
  повторный targeted pytest ожидает выполнения. Candidate-only; runtime/VM/Docker
  не запускались.

## 1.0.888 — 2026-12-02, Europe/Moscow

- E8/A22-N, агент 0.15.28: memory observer NEWS теперь проверяет inventory всех
  Compose services по pinned container ID и image ID, включая отдельный Postiz UI,
  API, model/poll workers и support services; несовпадение или неполный список
  завершает пробу fail-closed. Legacy mapping сохранён. В обоих prestart validators
  числовой UID:GID проверяется строгим каноническим шаблоном с ненулевым UID,
  schemas синхронизированы. `py_compile`, Ruff source check и `git diff --check`
  прошли; targeted pytest ожидает выполнения Test Writer. Runtime/VM/Docker не
  запускались, execution allowlist остаётся пустым, production manifest incomplete.

## 1.0.887 — 2026-12-02, Europe/Moscow

- Документация E8 уточняет один authoritative full-stack candidate builder
  `a22n_canonical_prestart.build_candidate`; checked-in manifest остаётся
  incomplete, а complete synthetic manifest/positive regression ещё отсутствуют.
  `a22n_prestart_contract` помечен legacy fixture helper, `a22n_plan` — отдельным
  downstream candidate-only путём; execution gate пуст. Production merge/pins и
  runtime не приняты. ТЗ, README, prompt и agent.md закрепляют только 0.15.28.
  Проверки: `git diff --check` и текстовая сверка; Docker/VM/runtime не запускались.

## 1.0.886 — 2026-12-02, Europe/Moscow

- Prestart candidate validator now checks service values are mappings before field
  access and rejects bool CPU limits instead of converting True to 1.0. Regression
  tests: 23 passed; Ruff, py_compile, git diff --check passed. Candidate-only; current
  E2 merged Compose/init inventory remains unsupported and unaccepted. No runtime.
## 1.0.885 — 2026-12-02, Europe/Moscow

- A22 prestart schema/builder теперь требуют security_opt: no-new-privileges:true;
  target paths проверяются как абсолютные канонические имена, normalizing aliases
  запрещаются, повторы/перекрытия после normalization блокируются. Unknown fields
  и host bind mounts остаются fail-closed. Текущий Compose содержит неподдержанные
  pull_policy/init/pids_limit/cpus/mem_limit/memswap_limit/environment/tmpfs/
  healthcheck/IPAM и не может получить candidate. Runtime builder gaps (full merge
  positive fixture, init roles running requirement, duplicate JSON regressions) вне
  этого изменения и требуют отдельного пункта. Tests 21 passed; Ruff, py_compile,
  diff-check passed. Без Docker/VM/runtime/acceptance.

## 1.0.884 — 2026-12-02, Europe/Moscow

- E8 staged contract: 22n-prestart-lock.schema.json и pure
  22n_prestart_contract.py сравнивают каждый Compose service с lock и role
  bindings, включая exact image ID/source-build receipt hashes, security settings,
  named mounts, private internal networks, no published ports и limits. План только
  candidate_only, текущий execution gate остаётся fail-closed. Реальные pins/receipts
  отсутствуют; provenance hash не является подписью/approval. Synthetic tests 16
  passed; Ruff/py_compile/git diff --check passed. Без Docker/VM/runtime.

## 1.0.883 — 2026-12-02, Europe/Moscow

- Контракт A22-N уточнён по staged flow: immutable prestart lock без runtime
  claims, non-executable candidate, hash-bound one-time create-only на exact
  VM102 scope, inspect stopped ресурсов, отдельная synthetic rehearsal и
  разрешение 72h plan только после independent review/receipts. ТЗ, prompt,
  agent.md и D12 runbook синхронизированы; runtime-фазы не выполнены, нужны code
  changes и точные pins/receipts. Только `git diff --check`/text review; VM/runtime
  не запускались, VM112 off, действующий D12 VM113 не менялся.

## 1.0.882 — 2026-12-02, Europe/Moscow

- Уточнён staged fail-closed контракт A22-N в TECHNICAL_SPEC §10.1, prompt,
  agent.md и D12 runbook: immutable lock с exact image/source hashes и security
  policy; candidate plan non-executable; one-time hash-bound `create --no-start`
  на VM102; stopped-container/resource inspect; отдельно авторизованная synthetic
  rehearsal; независимый review/receipts перед 72h executable plan. Контракт
  ещё требует code changes и pins/receipts; ни одна фаза не выполнена как
  acceptance. Только `git diff --check` и text review; VM/runtime не запускались,
  VM112 off, действующий D12 VM113 не менялся.

## 1.0.882 — 2026-12-02, Europe/Moscow

- A22-N contract синхронизирован в ТЗ §10.1, prompt, agent.md и D12 runbook:
  immutable prestart lock → non-executable candidate → exact-hash create-only
  на VM102 → stopped-resource inspect → отдельно разрешённая synthetic rehearsal
  → independent review/receipts → executable 72h план. Контракт требует code
  changes и фактических pins/receipts; runtime фазы не запускались. Проверки:
  `git diff --check`, сверка текста. VM/runtime не запускались, VM112 off,
  действующий D12 VM113 не менялся; acceptance не заявлена.

## 1.0.881 — 2026-12-02, Europe/Moscow

- Текущий локальный набор `profiles + E8`: 1 755 passed, 84 skipped, 0 failed,
  одно предупреждение Starlette deprecation. Пропуски связаны с ограничениями
  POSIX-возможностей Windows и отсутствующими обязательными disposable DB.
  Это только локальные проверки; VM/runtime и реальные отправки не выполнялись.

## 1.0.880 — 2026-12-02, Europe/Moscow

- Strict JSON decoding now rejects duplicate object keys recursively for the A22 QGA
  bridge/guest evidence and capacity journal. Stable error codes and tests cover
  bridge duplicates, duplicate pressure fields at nested/top level, and the unchanged
  legacy D12 parser. Targeted tests: 63 passed, 1 Windows skip; Ruff, py_compile,
  git diff --check passed. No VM/runtime/OMV.

## 1.0.879 — 2026-12-02, Europe/Moscow

- E8 PSI parser требует точные уникальные key=value токены и отвергает лишние или
  malformed поля. Legacy helper пропускает OSError/ValueError/UnicodeDecodeError,
  сохраняя counters; A22 observer отклоняет sample без/с некорректным PSI.
  Проверки: targeted E8 pytest 90 passed, 1 Windows skip; Ruff, py_compile и
  git diff --check прошли. VM/runtime/OMV не запускались.

## 1.0.878 — 2026-12-02, Europe/Moscow

- Совместимость PSI: guest helper не ломает legacy гость при недоступном /proc/pressure;
  A22 observer fail-closed с guest_pressure_missing. Добавлены регрессии optional
  helper и отказ A22; запись 1.0.877 приведена к корректному форматированию.
  Проверки: E8 targeted pytest 84 passed, 1 Windows skip; Ruff, py_compile и
  git diff --check прошли. VM/runtime/OMV не запускались.

## 1.0.877 — 2026-12-02, Europe/Moscow

- E8/A22-N PSI acceptance CLI дополнена проверкой обязательного --require-psi:
  legacy журнал завершает CLI кодом 2 с CAPACITY_WINDOW_PSI_REQUIRED. Финальные
  целевые проверки: 82 passed, 1 Windows skip; Ruff, py_compile и
  git diff --check прошли. Остальные D12/OMV тесты подтверждают неизменность старого parser.

## 1.0.876 — 2026-12-02, Europe/Moscow

- E8/A22-N PSI: guest helper читает cpu/memory/io pressure; только A22 observer переносит
  полный валидированный payload. D12/OMV parser сохраняет старый формат. Summary
  допускает старые журналы без PSI, --require-psi требует каждый sample, проверяет
  finite диапазоны и monotonic totals, сообщает полноту/max avg10 без порогов.
  Проверки: E8 targeted pytest 81 passed, 1 Windows skip; Ruff, py_compile и
  git diff --check прошли. VM/runtime/OMV не запускались.

## 1.0.874 — 2026-12-02, Europe/Moscow

- E8/A22-N. Process/network sentinel regression применяется к обоим путям
  plan builder, включая чтение входных файлов. `test_a22n_plan.py`: 48 passed;
  Ruff, `py_compile` и `git diff --check` прошли. VM/runtime не запускались.

## 1.0.873 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлены регрессии точных SHA исходных артефактов и отсутствия
  subprocess/system/network вызовов в чистом plan builder. `test_a22n_plan.py`:
  48 passed; Ruff, `py_compile` и `git diff --check` прошли. Проверки локальные;
  VM/runtime не запускались. Full-stack lock отсутствует, NEWS RU fail-closed.

## 1.0.872 — 2026-12-02, Europe/Moscow

- E8/A22-N. Внешний observer CLI теперь использует общий fail-closed
  `a22n_execution_gate` до trust check, lock, output и probe. Тесты покрывают
  отсутствие status, candidate, unknown и arbitrary status без создания
  файлов/вызова probe. Отдельная read-only identity/host trust проверка
  сохранена. `test_a22n_external_observer.py`: 24 passed, 1 Windows skip;
  Ruff, py_compile и `git diff --check` прошли. Runtime/VM не запускались.

## 1.0.871 — 2026-12-02, Europe/Moscow

- Синхронизированы TECHNICAL_SPEC §10.1/A22-N, IMPLEMENTATION_PROMPT.md,
  agent.md и D12_EXTERNAL_MONITOR_WINDOW.md с новым fail-closed gate: сначала
  approved/reviewed full-stack security lock и точные UI/API pins/service
  aliases, затем executable plan, observer identity receipt/guest helper,
  rehearsal и только потом A22-N. Candidate/missing/unknown plan не допускает
  side effects. Выполнены только `git diff --check` и текстовая сверка с
  changelog 1.0.865–1.0.869; VM/runtime не запускались. Приёмка не заявлена;
  VM112 off, действующий D12 VM113 не изменён.

## 1.0.870 — 2026-12-02, Europe/Moscow

- E8/A22-N. Shell runner вызывает общий пустой NEWS RU executable-status gate
  до setup/run эффектов; controller использует тот же gate. Observer отвергает
  пустой/неверный или не совпадающий identity pin до lock/journal/output. SHA
  архива проверяется один раз в общем preflight до любых setup контейнеров,
  БД, editor и seed. Targeted suite: 26 passed, 1 platform skip; Ruff,
  py_compile и `git diff --check` прошли. Проверки локальные, без runtime.

## 1.0.869 — 2026-12-02, Europe/Moscow

- E8/A22-N. Регрессия runner теперь проверяет locked archive verification,
  image ID checks/tags и порядок `dc config` → `dc up -d --no-build`, включая
  отсутствие build/pull и сохранение `dc start` для non-RU. Targeted тест:
  1 passed; `git diff --check` прошёл. Никакого runtime/Docker не запускалось.

## 1.0.868 — 2026-12-02, Europe/Moscow

- E8/A22-N. До любых side effects `soak_controller --news-russian` требует
  executable plan status. Сейчас allowlist статусов намеренно пуст, поэтому
  candidate/missing/unknown/любое иное значение завершается стабильным
  `A22N_CANDIDATE_PLAN_NOT_EXECUTABLE`. Регрессии подтвердили ноль Docker/API,
  watcher, Journal и scheduling вызовов; остальные профили не затронуты.
  Targeted `test_soak_controller.py`: 12 passed; Ruff и `git diff --check`
  прошли. A22 и acceptance остаются заблокированы до reviewed security evidence.

## 1.0.867 — 2026-12-02, Europe/Moscow

- E8/A22-N. Builder/schema требуют кандидатный статус и hash-backed security
  lock с точным merged Compose SHA и полным inventory role/workload/support
  services. Compose/runtime security snapshots сверяются; неизвестные mounts,
  capabilities, devices, host namespaces, shell command, root user и writable
  root блокируются. Текущий production lock отклоняется стабильным
  `A22N_FULL_STACK_SECURITY_LOCK_REQUIRED`; README уточняет ограничение.
  Targeted pytest: 47 passed; Ruff, py_compile, JSON Schema и `git diff --check`
  прошли. Synthetic tests не являются security acceptance или runtime proof.

## 1.0.866 — 2026-12-02, Europe/Moscow

- E8/A22-N. Подготовка NEWS RU теперь закрепляет штатную комбинацию
  `--russian-worker --worker-readback --pinned-models`, без которой фактический
  `soak_news_prepare.py` не выполняет модельный сценарий/чтение квитанции.
  Добавлены сборочный happy-path и отрицательные случаи отсутствия каждого
  флага. Targeted pytest: 34 passed; Ruff, py_compile, схема и `git diff --check`
  прошли. Только синтетика, без Docker/VM/OMV/runtime.

## 1.0.865 — 2026-12-02, Europe/Moscow

- E8/A22-N. Закрыты findings по split-argv secrets, разрешённым executable и
  scripts, точным CLI-флагам, instance и повторному чтению lock; UI/API и весь
  Compose inventory сверяются с lock и role/workload evidence. Targeted pytest:
  32 passed; Ruff, py_compile, JSON Schema и `git diff --check` прошли.
  План собирается только с синтетическими UI/API pins в тестах: реальная lock
  пока не покрывает UI/API и некоторые service aliases, поэтому сборка штатного
  плана должна отказать. SHA остаются provenance, 0.15.28 декларативна; запуск
  требует отдельной проверки wheel контроллером. Нужна защищённая staging ACL;
  никакой Docker/VM/OMV/runtime или полный check не запускался.

## 1.0.864 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлены artifact-only `a22n_plan.py`, версия `a22n-plan-v1`
  JSON Schema и негативные проверки для сборки однопрофильного NEWS plan.
  План отклоняет несовпадение Compose/runtime/lock/instance/volume, отсутствующие
  роли или UI/API workload, публичные сети/порты, inline secrets и небезопасные
  артефакты. Targeted pytest: 22 passed, 1 symlink skip. Сервисы и VM не запускались.

## 1.0.863 — 2026-12-02, Europe/Moscow

- E8/A22-N. Строковый Compose тест дополнен реальным merge проверкой без
  запуска сервисов. Windows Docker Desktop Compose 5.5.1 прошёл регрессию
  merged images/build/ports; целевой VM102 Compose 2.40.3 также отдельно
  подтвердил merge. Действующий полный check run начался до добавления теста.

## 1.0.862 — 2026-12-02, Europe/Moscow

- E8/A22-N. Проверен точный Compose merge на VM102 с установленной версией
  2.40.3: пять build directives сброшены, шесть сервисов NEWS/router разрешены,
  опубликованных портов нет. Команда только сформировала config; сервисы,
  сети и volumes не запускались. Временный конфигурационный стенд удалён.
  Полный `scripts/check.py` остаётся в работе.

## 1.0.861 — 2026-12-02, Europe/Moscow

- E8/A22-N. Добавлена потоковая проверка SHA-256 lock-архива до запуска NEWS
  RU fixture. Read-only прогон helper на VM102 подтвердил текущие 440 302 464
  байта архива: `8ce5b251…13b5`. Тесты digest guard прошли. На Windows целевой
  набор — 33 passed, 5 пропусков из-за symlink/POSIX mode/flock; `bash -n`,
  `py_compile` и `git diff --check` прошли. Сервисный стек ещё не запускался.

## 1.0.860 — 2026-12-01, Europe/Moscow

- E8/A22-N. Compose override использует закреплённые worker и model-gateway
  образы, снимает `build` у пяти связанных сервисов; runner сверяет image IDs
  до Compose config и старта. На VM102 сравнение файлов внутри загруженных
  образов подтвердило SHA всех 28 worker COPY и gateway модуля, версия пакета
  в обоих образах — 0.15.28. Сравнение проведено в одноразовых контейнерах
  `--network none`; сервисный стек не запускался. Целевые тесты: 32 passed,
  5 пропущены по ограничениям Windows; `bash -n`, `py_compile`, `git diff --check` прошли.

## 1.0.859 — 2026-12-01, Europe/Moscow

- E8/A22-N. На изолированной VM102 проверена Linux-блокировка журнала
  внешнего observer: конкурент ожидал заданные 150 мс, завершился безопасным
  `A22N_LOCK_TIMEOUT`, штатный захват после освобождения прошёл. Временный
  каталог на VM102 удалён. Эта проверка не запускает A22-N. Target unit tests:
  32 passed, 5 skipped по ограничениям Windows; полный check ещё выполняется.

## 1.0.858 — 2026-12-01, Europe/Moscow

- E8/A22-N. Observer использует bounded non-blocking lock acquisition с
  фиксированным таймаутом, чтобы конкурентный или зависший процесс не удерживал
  окно без пробы. Целевые проверки: 32 passed, 5 skipped на Windows по
  платформенным ограничениям; `py_compile` и `git diff --check` прошли.
  Полный `scripts/check.py` ещё не проверил эту правку.

## 1.0.857 — 2026-12-01, Europe/Moscow

- E8/A22-N. Внешний observer получил абсолютный монотонный deadline на слот:
  сетевые timeout ограничены оставшимся бюджетом, retry не запускается без
  резерва времени, а превышение периода останавливает окно. Целевые проверки:
  32 passed, 4 skipped (ограничения symlink/POSIX mode на Windows); shell
  syntax, py_compile и diff check проверены. Полная проверка текущего состояния
  ещё не завершена.

## 1.0.856 — 2026-12-01, Europe/Moscow

- E8/A22-N. Документировано отдельное состояние VM102: read-only SSH
  подтвердил UUID и свободные ресурсы тома, закреплённые image ID, ноль
  контейнеров и отсутствие гостевого helper. A22 внешний наблюдатель ещё не
  запускается, потому что identity SHA не закреплён. Окно 72 часа не начато;
  D12 VM113 на OMV остаётся отдельным действующим прогоном. Целевые проверки:
  30 passed, 4 пропущены из-за ограничений Windows; полный check ещё выполняется.

## 1.0.855 — 2026-12-01, Europe/Moscow

- A22-N получает отдельный pinned runtime image lock и Compose override
  на проверенный образ R24. Только NEWS RU fixture подключает override;
  исторические E2/VM113 pins сохранены. Целевой набор на 0.15.28: 26 passed,
  1 skip (изолированный PostgreSQL не настроен). Полный check текущего HEAD
  ещё не запускался. 72-часовой интервал не начат.

## 1.0.854 — 2026-12-01, Europe/Moscow

- Проверка `scripts/check.py` на Python 3.12 завершилась успешно:
  8464 теста прошли, 216 пропущены по зафиксированным причинам, ошибок
  нет; wheel 0.15.28 прошёл 4 проверки. Установленный source snapshot
  не содержит изменений кода относительно HEAD `2a7c7d8`; этот commit
  содержал только документацию. Проверка не выполняла живую интеграцию.

## 1.0.853 — 2026-12-01, Europe/Moscow

- E8/A22-N. На выделенный ext4-том VM102 Inspur перенесены Qwen и
  Ministral; размеры и SHA-256 совпали с закреплёнными моделями. Архив
  пяти Docker-образов R24 сверён по SHA-256, загружен, а точные image ID
  проверены. CPU runtime подтвердил SHA бинарника, llama.cpp b12649 с
  commit `1f8baae28` и полностью разрешённые зависимости `ldd`.
- Найдено несоответствие для запуска: текущий Compose закрепляет image ID
  `22db9ee2…`, а поставленный R24 комплект содержит runtime `fa7f1062…`.
  Контейнеры не стартовали. До A22-N остаётся разрешить и проверить pin,
  собрать актуальный стенд и запустить внешний наблюдатель. Существующий
  D12 VM113 продолжается; VM112 выключена; реальных отправок нет.
- Текущий `scripts/check.py` на Windows ещё выполняет pytest и был запущен
  до HEAD `2a7c7d8`; его итог не засчитывается для текущего HEAD.

## 1.0.852 — 2026-12-01, Europe/Moscow

- A22-N. VM102 получила выделенный тестовый том 50 GiB. Разовая проба
  Inspur QGA подтвердила отдельный ext4 и доступность метрик. Подготовка
  постоянного стенда и запуск 72-часового интервала остаются открытыми.

## 1.0.851 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. R24 завершил сквозную синтетическую репетицию на VM100
  без MADLAD и вызовов перевода. Квитанции двух целей привязаны к одной
  ревизии. Для A22-N фиксируются по пять входных элементов двух
  источников за час, из них один зеркальный. 41 тест прошёл, один
  требует PostgreSQL. Полное окно и приёмка VM113 остаются открытыми.

## 1.0.850 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. R23 сохранил написание даты, получил противоречивое
  ревью и завершился `blocked_unknown` без отправок. Подтверждение
  теперь явно требует пустой `issues`. 44 целевых теста прошли,
  один требует PostgreSQL. Сквозная репетиция R24 запущена.
- A22-N. Добавлен отдельный режим NEWS RU почасового контроллера и
  проверки журнала. Подтверждены 48 тестов, один требует PostgreSQL.
  Проверяются 72 часа, независимое ревью, отсутствие перевода и
  совпадение ревизии в двух синтетических целях. Стенд ещё не запущен.

## 1.0.849 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. R22 прошёл независимое ревью, штатная проверка чисел
  удержала черновик при записи словесной даты цифрой. Новый промпт
  сохраняет написание дат и количеств. Подтверждены 44 целевых теста
  и Ruff. Один тест требует PostgreSQL, сквозной R23 открыт.

## 1.0.848 — 2026-12-01, Europe/Moscow

- D12/A22-N. Описано отдельное 72-часовое окно NEWS RU с внешним
  наблюдателем на одном стенде, 72 ревизиями и 144 синтетическими
  подтверждениями. Сверены критерии в ТЗ, промпте, agent.md и D12
  runbook. Новое окно NEWS RU ещё не запущено.

## 1.0.847 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. В запросе R21 подтверждены исходная дата и её эквивалент
  в черновике. Независимому ревью добавлены явная сверка представлений
  даты и требование ссылаться на текст для каждого замечания. Отказ R21
  сохранён. Локально 44 теста прошли, отдельный тест PostgreSQL прошёл
  на VM102. Ruff прошёл. Модельная приёмка нового сюжета проводится отдельно.

## 1.0.846 — 2026-12-01, Europe/Moscow

- E6/A10. Добавлены две проверенные квитанции нативного чтения Postiz 2.26.0
  на VM102. Chromium проверил владельца, перезагрузку, изоляцию и отзыв прав.
  Отправок было ноль. Полная штатная точка входа и актуальный поставщик
  финансовых данных остаются в приёмке.

## 1.0.845 — 2026-12-01, Europe/Moscow

- E6. Обновлён финансовый fixture текущей роли импорта и паузы.
  На VM102 прошёл браузерный тест компонентов с PostgreSQL 17.11
  и инструментами Postiz 2.26.0, без внешнего трафика.
  Полный нативный маршрут отдельно открыт. Ruff и Bash syntax прошли.

## 1.0.844 — 2026-12-01, Europe/Moscow

- A10/A11 на VM102. 75 финансовых и 42 трендовых теста прошли
  с PostgreSQL без внешней сети. Трассировка содержит хеши JUnit
  и границы доказательства. Приёмка актуальных внешних источников
  и сквозной проверки финансового Postiz остаётся открытой.

## 1.0.843 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. Новая репетиция проверяет один атрибутированный факт
  и сохранение условий. Отказы предыдущих прогонов сохранены.
  67 локальных тестов прошли, два пропущены без PostgreSQL.
  Синтетическая сквозная доставка остаётся открытой.

## 1.0.842 — 2026-12-01, Europe/Moscow

- A19 на VM102. PostgreSQL и тесты работали без сетевых интерфейсов,
  кроме loopback, с Unix socket и двумя независимыми inbox. Четыре
  теста прошли, временная БД удалена. VM101 завершила полный
  PostgreSQL-прогон на `9e450a2`: 8 682 прошли, девять пропущены.
  R20 NEWS RU сохранил отказ и ноль dispatch. Приёмка остаётся открытой.

## 1.0.841 — 2026-12-01, Europe/Moscow

- NEWS storage preflight запускается отдельной Compose-ролью для синтетики.
  VM102 подтвердила чтение точной архивной ссылки и три отказа из-за
  лишних прав. Временные контейнеры и сеть удалены. На Windows прошли
  89 целевых тестов и три пропущены. Purge и приёмка VM113 открыты.

## 1.0.840 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. В отдельном стенде применяется короткий профильный
  промпт с примером пересказа. Рецензент сверяет черновик со снимком,
  штатная проверка блокирует полную перепечатку. 67 локальных тестов,
  два пропуска без PostgreSQL. Подтверждение синтетической доставки открыто.

## 1.0.839 — 2026-12-01, Europe/Moscow

- C05 записывает ссылки и проверяет объект под одной SQLite-блокировкой.
  Purge учитывает родителя незавершённой ревизии. На VM102 прошли
  47 тестов, на Windows 44 целевых и три пропуска. R19 на VM100 сохранил
  полный отказ, один черновик, ноль переводов и dispatch.
  Сквозной writer barrier и доставка остаются открытыми.

## 1.0.838 — 2026-12-01, Europe/Moscow

- NEWS storage preflight проверяет точный запечатанный C05 объект и
  актуальные ссылки в PostgreSQL. Пропущенный или неизвестный статус
  storage gate блокирует предложение. На VM102 прошли 89 тестов,
  на Windows 86 и три пропуска. Writer barrier, runtime-авторизация
  и приёмка VM113 остаются открытыми.

## 1.0.837 — 2026-12-01, Europe/Moscow

- VM102, NEWS v10. Из отдельной копии восстановлены БД и том C05.
  Прочитана точная запись и объект 78 848 байт с прежней квитанцией.
  Сохранены дедупликация, ID неизвестной попытки и два события аудита.
  Привязка SHA-256 квитанции добавлена в runbook.
  Приёмка рабочего архива и VM113 остаётся открытой.

## 1.0.836 — 2026-12-01, Europe/Moscow

- NEWS v10. Атомарно сохраняет ревизию C05 и ID квитанции, добавлен
  индекс точной ссылки. Миграция из v9 не дополняет прежнюю историю.
  На VM102 прошли 90 тестов PostgreSQL 17.11, временная БД удалена.
  Обновлены ТЗ, промпт, справочник, agent.md и reuse manifest.
  Рабочий авторизатор и приёмка VM113 открыты.

## 1.0.835 — 2026-12-01, Europe/Moscow

- NEWS RU. В запросах draft/verify читаемая дата публикации источника
  сверяется с исходным timestamp при replay. Рецензент проверяет по
  сохранённому оригиналу. Новый сюжет проверяет атрибуцию пресс-службы.
  67 локальных тестов прошли, два пропущены без отдельной PostgreSQL.
  Сквозной прогон с двумя синтетическими целями остаётся открытым.

## 1.0.834 — 2026-12-01, Europe/Moscow

- C05 выдаёт квитанцию захвата после перечитывания точного объекта.
  Положительный повтор сохраняет прежнюю квитанцию. Retired, отсутствующий
  и испорченный объекты блокируют захват. На VM102 прошли 63 теста,
  на Windows прошёл 61 тест и пропущены два Linux-теста.
  На VM100 R18 сохранён отказ Ministral с одним
  черновиком, нулём переводов и нулём dispatch. Обе синтетические цели открыты.

## 1.0.833 — 2026-12-01, Europe/Moscow

- C05. Синтетический архивный сценарий перепроверяет запечатанный checkpoint
  и текущие байты в отдельном чтении. VM102 подтвердила 8 МиБ на read-only
  ext4 и отклонение неверного digest. Повтор seal сохраняет прежнюю квитанцию.
  На VM102 прошли 40 тестов, на Windows 38, два Linux-теста пропущены.
  Рабочий authorizer и проверка актуальных holds остаются открытыми.

## 1.0.832 — 2026-12-01, Europe/Moscow

- C05. Одновременные повторы одного purge возвращают одну квитанцию
  и удаляют файл один раз. Сценарий подтверждён на VM102 и Windows.
  В целевой выборке 40 Linux-тестов и 38 тестов Windows прошли,
  два Linux-теста пропущены на Windows. Runtime-авторизация остаётся открытой.

## 1.0.831 — 2026-12-01, Europe/Moscow

- C05. Перед финальной квитанцией purge синхронизирует каталог объектов
  на Linux. Восстановление повторяет синхронизацию, даже если объект уже
  удалён. Инъекция ошибки на VM102 оставила попытку в `purging` до
  успешного повтора. На VM102 прошли 39 тестов, на Windows 37 и два пропуска.
  D10–D12 пока не применяет purge через рабочий авторизатор.

## 1.0.830 — 2026-12-01, Europe/Moscow

- NEWS RU. R17 на VM100 дошёл до независимой проверки и сохранил отказ
  без переводов и отправок. Новый сюжет проверяет датированное событие.
  Инструкция требует прямых доказательств связей и проверяет перепечатку
  по публичному тексту. 40 локальных тестов прошли, два требуют PostgreSQL.
  Синтетическая доставка MAX и Telegram в модельном прогоне ещё не принята.

## 1.0.829 — 2026-12-01, Europe/Moscow

- C05. Одноразовый синтетический Compose job освобождает staging только
  по точному upload ID и asset. На VM102 подтверждены 32 удалённых
  фрагмента, ноль на повторе и прирост 8 392 704 байта и 33 inode
  на копии ext4. Объект, история и квитанция сохранены.
  Ruff прошёл, 37 локальных и 35 Linux-тестов прошли. Live retention открыт.

## 1.0.828 — 2026-12-01, Europe/Moscow

- D10–D12. На VM102 подтверждены сохранность архива ext4 после
  перемонтирования и восстановление 8 МиБ через C05 с точным хешем.
  Отдельно измерены 8 МиБ объекта и 8 МиБ завершённых staging-файлов.
  Стенд использует отдельные файловые системы на одном диске ВМ.
  Purge не выполнялся. Физическое освобождение места остаётся открытым.

## 1.0.827 — 2026-12-01, Europe/Moscow

- D10–D12. Preflight retention проверяет возраст по UTC timestamp
  и увеличивает возраст backup/restore на время после отчёта.
  Регрессия воспроизвела принятие устаревшего отчёта до правки.
  По 88 тестов прошли локально и на VM102. Ruff прошёл.
  Авторизация и фактическое освобождение места остаются отдельными этапами.

## 1.0.826 — 2026-12-01, Europe/Moscow

- NEWS RU. Промпт требует поля текущего задания в корне JSON.
  Классификатор на VM100 вернул вложенный результат и был остановлен
  с `NEWS_CLASSIFICATION_INVALID`. Черновиков и отправок нет.
  32 теста прошли. Модельная приёмка нового промпта открыта.

## 1.0.825 — 2026-12-01, Europe/Moscow

- E3. Архив схемы Postiz 2.26.0 на диске D не содержит строк данных.
  VM102 восстановила 88 пустых таблиц, повторила хеш схемы VM100
  и проверила колонку и пять индексов. Свежий владелец зарегистрирован
  в изолированном Postiz, ноль публикаций. Временный стек удалён.
  Приёмка на VM113 открыта до окончания D12.

## 1.0.824 — 2026-12-01, Europe/Moscow

- E2/E8. NEWS RU получил явный тестовый бюджет контекста 6144 токена
  при прежних 7 ГиБ. На VM100 ответ с контекстом 4096 токенов оборвался
  внутри строки JSON и сохранился как неизвестный исход. 41 тест и Ruff
  прошли, один тест требует PostgreSQL. Проверка нового режима открыта.

## 1.0.823 — 2026-12-01, Europe/Moscow

- На VM101 завершён `scripts/check.py --postgres` для 0.15.28.
  Все 68 специальных тестов PostgreSQL прошли. Единственный отказ
  воспроизведён при `umask 077`: каталог теста оказался закрытым.
  Права фикстуры исправлены, требования приложения сохранены.
  VM102 прошла 114 тестов readiness. Полный повтор остаётся открытым.

## 1.0.822 — 2026-12-01, Europe/Moscow

- E3. VM102 загрузила все шесть Linux amd64 образов из проверенного
  архива. Повторно сверены ID, порядок слоёв и установленный агент
  0.15.28 в контейнере API без сети. Синтетическая приёмка VM113
  остаётся после D12.

## 1.0.821 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. В изолированной конфигурации лимит заметки — 360 символов
  включая URL. Промпт требует короткий пересказ и не более двух главных
  утверждений. Прошли 78 целевых тестов и Ruff, два теста PostgreSQL
  пропущены. Сквозная проверка с новым лимитом ещё открыта.

## 1.0.820 — 2026-12-01, Europe/Moscow

- NEWS RU. Проверка Ministral на VM100 завершилась за 496,099 с.
  Сохранены `review_required`, один черновик и ноль отправок.
  Синтетический выпуск получил новый бюллетень. Промпт разделяет
  самостоятельный пересказ и цитаты доказательства. 78 тестов и Ruff
  прошли, два теста требуют PostgreSQL. Проверка двух целей открыта.

## 1.0.819 — 2026-12-01, Europe/Moscow

- E3. Подготовлен архив шести Linux amd64 образов четырёхпрофильного
  прогона VM100. Исходный и локальный SHA-256 совпали. Проверены
  OCI-дескрипторы, 123 объекта и порядок слоёв. Образы пока остаются
  в комплекте на диске D, VM113 не использовалась.

## 1.0.818 — 2026-12-01, Europe/Moscow

- NEWS RU. Подготовка и независимая проверка E8 блокируют совпадение
  полной последовательности слов исходника в черновике. Исторический
  отказ и исходная квитанция модели сохранены. Read-only копия VM100
  подтвердила новый код причины при прежнем SHA-256 ревизии и нуле
  согласований и отправок. 88 тестов и Ruff прошли, два теста требуют БД.

## 1.0.817 — 2026-12-01, Europe/Moscow

- E8 NEWS RU. Лимит клиента для свежего изолированного сценария — 900 с.
  VM100 на прежнем лимите подтвердил `blocked_unknown` без сохранённого
  черновика и отправок. Часовая граница и защита неизвестного исхода
  сохранены. 70 тестов и Ruff прошли, два теста PostgreSQL пропущены.
  Проход до двух синтетических целей ещё открыт.

## 1.0.816 — 2026-12-01, Europe/Moscow

- NEWS проверяет согласованность метаданных OpenCode с исходными байтами
  и повторно сверяет файлы квитанции. Четыре регрессии выявили прежний
  пропуск несовпадений. Локально 53 теста прошли, один пропущен без
  PostgreSQL. Ruff и `git diff --check` прошли. На read-only копии VM100
  подтверждён старый отказ с точным хешем ревизии. VM113 не использовалась.

## 1.0.815 — 2026-12-01, Europe/Moscow

- NEWS RU: отдельная копия PostgreSQL 16.15 на VM100 подтвердила
  `review_required` и совпадение SHA-256 первой ревизии в Hub и claim.
  Проверен исходный отказ Ministral. Подтверждены ноль согласований,
  отправок и новых вызовов моделей. Сквозная приёмка остаётся открытой.

## 1.0.814 — 2026-12-01, Europe/Moscow

- NEWS RU. На VM100 подтверждены шесть потоков и Docker-квота, один слот,
  7 ГиБ и отсутствие вызовов перевода. Ministral завершил проверку за
  435,491 с. Черновик повторил исходный текст полностью и сохранён как
  `review_required`. Ревизия удержана, отправок нет.
- Промпт требует самостоятельный краткий пересказ и сверку по снимку
  оригинала. Три целевых теста прошли. Выпуск на две синтетические цели открыт.

## 1.0.813 — 2026-12-01, Europe/Moscow

- E2/E8. Тестовый CPU-роутер принимает шесть потоков при совпадающем
  Docker-лимите. Один резидентный слот, 7 ГиБ и хеши моделей сохранены.
  Проверены 12 тестов, Ruff и diff. VM113 сохраняет свой бюджет.
- Прогон NEWS RU на четырёх CPU завершился `blocked_unknown` на сроке
  проверки Ministral. Подтверждены ноль сохранённых черновиков и отправок.
  Бюджет шести CPU пока требует проверки на VM100.

## 1.0.812 — 2026-12-01, Europe/Moscow

- Изолированный прогон на VM102 с PostgreSQL 17.11 и закреплённым wheel
  0.15.28 прошёл 106 тестов без пропусков. Проверены профильные роли и
  API, NEWS-хранилище, обработчик, квитанции и роль Hub. Контейнер удалён.
  SHA-256 JUnit совпал. Полный прогон VM101 и приёмка VM113 остаются открыты.

## 1.0.811 — 2026-12-01, Europe/Moscow

- NEWS RU уточняет место полной ссылки в `body`. На VM100 новый черновик
  прошёл проверку цитат, но получил `MISSING_SOURCE_LINK`. Локально прошли
  три проверки. Приёмка с уточнённым промптом остаётся открытой.
- VM102, exact wheel 0.15.28: C05 — 39 прошли. Profiles/E8 — 1648 прошли,
  42 пропущены без отдельных БД или сервисных фикстур. SHA-256 обоих JUnit
  совпали на VM102 и локально.

## 1.0.810 — 2026-12-01, Europe/Moscow

- C05 закрывает SQLite-соединение по завершении транзакции, чтобы
  фоновое освобождение соединений не меняло WAL во время read-only проверки.
  Формат манифеста и правила транзакций сохранены.
- 39 целевых тестов прошли. Локально profiles и E8: 1615 прошли,
  75 пропущены. Ruff и `git diff --check` прошли. VM113 не использовалась.

## 1.0.809 — 2026-12-01, Europe/Moscow

- ТЗ и промпт E3 синхронизированы с четырёхпрофильным браузерным проходом
  VM100. Проверены SHA-256 архива, матрицы чтений и записей и точное
  совпадение снимков реестра. Повтор для этого образа на VM113 открыт.

## 1.0.808 — 2026-12-01, Europe/Moscow

- Синтетический NEWS RU дополняет исходный промпт 0.15.28 правилами
  дословного совпадения утверждений и цитат. Запуск сверяет SHA-256,
  записанный при подготовке изолированного экземпляра.
- Для черновика VM100 подтверждён `CLAIM_NOT_IN_BODY`. Прошли 45 локальных
  тестов, Ruff и `bash -n`. Два теста PostgreSQL пропущены локально.
  Проверка уточнённого промпта до двух синтетических целей ещё открыта.

## 1.0.807 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Сверка различает исходный ответ модели и
  сохранённый черновик с `checks`. Точный отказ сохраняется для редактора.
- Скопированная БД на VM100 подтвердила `review_required` и ноль отправок.
  88 локальных тестов прошли. Новая синтетическая репетиция открыта.

## 1.0.806 — 2026-12-01, Europe/Moscow

- D11 Finance, агент 0.15.28. На VM100 PostgreSQL 16.15 подтвердил
  миграцию v3 → v4, точное сохранение истории и отказ неизвестной схемы.
- Scoped writer сохранил одну новую партию, повтор не добавил записи.
  Сквозная проверка с моделями и производственной политикой остаётся открытой.

## 1.0.805 — 2026-12-01, Europe/Moscow

- E2/E8, агент 0.15.28. Роутер принимает два или четыре CPU и запускает
  столько же потоков. Закреплённые веса и память не изменились.
- На VM100 редакционная проверка с двумя CPU не уложилась в 600 секунд.
  13 проверок прошли. Docker подтвердил четыре CPU и четыре потока в новом
  прогоне. Итоговая проверка моделей остаётся открытой.

## 1.0.804 — 2026-12-01, Europe/Moscow

- NEWS 0.15.28. Исправлен ложный `unhealthy` для отрицательного ключа
  advisory lock. Перед и после модели проверяется текущий владелец.
- PostgreSQL 16.15 на VM100 подтвердил реальную проверку ключа и отказ
  после освобождения. Шесть проверок на VM100 и 63 локально прошли.

## 1.0.803 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Перед удалением фикстуры сохраняется
  `news-attempts.csv` со счётчиками claims, событий и кодов ошибок.
- На VM100 проверено read-only чтение текущей попытки и двух языковых
  квитанций. 25 локальных проверок прошли. Итоговый черновик ещё проверяется.

## 1.0.802 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Проверка зеркала и повтора запускается через
  stdin внутри read-only worker до паузы и синтетического dispatch.
- CLI прочитан на VM100 в Docker без сети. Локально 25 проверок прошли,
  одна пропущена без PostgreSQL. Сквозная проверка повтора ещё открыта.

## 1.0.801 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Обе модели используют `json_object`.
  Для Qwen закреплена отключающая reasoning опция прежнего E8 шаблона.
- Проверка 56 тестов прошла. Предыдущий реальный SSE ответ Qwen дошёл
  до OpenCode, но вышел за формат. Новый прогон VM100 остаётся открытым.

## 1.0.800 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Шлюз пропускает SSE-части до конца генерации,
  сохраняет лимит ответа и освобождает слот при отключении.
- Восемь тестов шлюза прошли. На VM100 исходная транспортная ошибка
  сохранила `blocked_unknown` без черновика и отправок. Приёмка нового
  контейнера с моделями остаётся открытой.

## 1.0.799 — 2026-12-01, Europe/Moscow

- NEWS, агент 0.15.28. Штатный обработчик освобождает блокировки таблиц
  реестра до inference, сохраняя read-only и профильные границы.
- В PostgreSQL 16.15 на VM100 проверены read-only, свой и чужой профиль
  и завершение транзакции после чтения. Сквозная проверка с этим образом
  остаётся открытой.

## 1.0.798 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Читающие запросы событий больше не оставляют
  внешнюю транзакцию, которая откладывала фиксацию попытки до конца inference.
- На VM100 независимое соединение PostgreSQL 16.15 увидело запись до
  вызова модели. Потеря ответа сохранила `blocked_unknown`, новый сеанс
  пропустил запись. Полный сценарий с моделями и адресатами остаётся открытым.

## 1.0.797 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Шлюз совместим с нативным запросом OpenCode
  2.0.17, отключающим хранение у провайдера через `store: false`.
- VM100. Форма запроса подтверждена в отдельном контейнере без сети.
  43 локальные проверки прошли. Приёмка нового Compose-прогона открыта.

## 1.0.796 — 2026-12-01, Europe/Moscow

- E8 NEWS RU, агент 0.15.28. Docker Compose использует правильный корень
  сборки, путь к комплекту моделей и заранее созданную закрытую сеть.
  BuildKit получает локальный тег, сверенный с точным ID редактора.
- На VM100 собран CPU-рантайм b12649, синтетическая подготовка PostgreSQL
  16.15 нашла четыре материала и отдельно подтвердила зеркало и три отказа.
  Девять локальных проверок прошли. Приёмка inference и адресатов открыта.

## 1.0.795 — 2026-12-01, Europe/Moscow

- E8 Finance, агент 0.15.28. Одноразовый запуск выдаёт раздельные роли
  PostgreSQL, закрепляет политику синтетического источника и записывает
  квитанцию допуска вместе с партией. Hub DSN создаётся одним владельцем.
- VM100. Seeder подтвердил 20 наблюдений, 72 запланированные партии и один
  сохранённый факт после повторного запуска. Попытка записи будущего часа
  отклонена. Сквозная проверка контейнеров с моделями остаётся открытой.

## 1.0.794 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. S04 сохраняет квитанцию допуска в БД и возвращает точную
  версию контракта. Финансовая роль пишет новые факты с блокировкой по
  экземпляру, сохраняя запрет на изменение истории и изоляцию RLS.
- Исправлена одноразовая фикстура D12 NEWS для PostgreSQL.
  На VM100 прошла матрица из 39 синтетических сценариев, два сценария
  Finance дополнительно прошли на отдельных кластерах PostgreSQL 17.11.
  Штатный запуск финансового E8 и приёмка VM113 остаются открытыми.

## 1.0.793 — 2026-12-01, Europe/Moscow

- Агент 0.15.28. Общая проверка образов теперь подтверждает проверку
  версии OpenPGP до загрузки файлов. NEWS-фикстуры с DSN задают
  приватные права независимо от `umask`.
- VM100, 1 635 тестов `profiles + E8`, 40 пропусков из-за отдельных
  fixtures. Ещё 76 тестов прошли на временном PostgreSQL 17.11.
  Офлайн-сборка прошла. В документации E7 исправлен статус уже
  подтверждённого синтетического выбора темы. Окно D12 остаётся открытым.

## 1.0.792 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Роль OpenPGP собирается офлайн на GnuPG 2.2.40
  из шести закреплённых пакетов. Она импортирует временный подключ
  в приватный tmpfs. Архив и ключи подключаются только для чтения.
- VM100 проверила семикомпонентный NEWS-архив и последующую регистрацию
  пяти защищённых объектов. Неверный дайджест и попытки заменить пути
  отклонены. Сборка отклонила изменённый пакет. Рабочие ключи и приёмка
  VM113 впереди.

## 1.0.791 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Отдельный проверяющий открывает OpenPGP во временном
  каталоге и подписывает связь шифротекста с точным D10-архивом и квитанциями.
  Compose-роль каталога сверяет доказательство и хеши архива без ключа
  расшифровки.
- VM100, 35 целевых Linux-тестов и сквозной проход с семью компонентами NEWS.
  Подмена SHA открытой копии и чужой подписант отклонены. GnuPG работал
  на Linux-госте. Его контейнер, рабочие ключи и приёмка VM113 открыты.

## 1.0.790 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Подписанный каталог допускает следующую проверенную
  копию без изменения прежних записей и политики. Отдельный Compose
  publisher с публичным ключом фиксирует ревизию в синтетическом архиве.
- VM100, 32 целевых Linux-теста. Проверены две подписанные копии,
  совпадение всех восьми объектов, повтор выдачи квитанции и отказы
  при переписывании удержаний и смене каталога. Приёмка на VM113
  и привязка шифрованного рабочего хранилища открыты.

## 1.0.789 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Compose-роль выдаёт первую подписанную ревизию
  каталога из точного архива D10 и сверяет объекты по SHA-256. Временное
  извлечение очищается и при успешном выпуске, и при отказе.
- VM100, 17 целевых Linux-тестов. Отдельная роль выпустила каталог
  семикомпонентного NEWS-архива и отклонила подмену квитанции, свидетеля
  и состава писателей. Проверен синтетический начальный каталог.
  Последующие ревизии, шифрованное рабочее хранилище и VM113 открыты.

## 1.0.788 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Реализована отдельная Compose-роль применения
  точного пакета ротации. Проверяет актуальную ревизию, наличие объекта,
  ссылки и удержания под блокировкой, сохраняет намерение и подписанную
  следующую ревизию до удаления одного объекта.
- VM100, 24 целевых Linux-теста, SIGKILL после фиксации каталога и штатное
  продолжение через Compose с неизменной квитанцией при повторе.
  Независимый замер свободных блоков tmpfs показал +33 546 240 байт.
  Истёкший или конфликтующий пакет сохраняет объект для ручной сверки.
  Приёмка на VM113 и рабочий выпуск каталога открыты.

## 1.0.787 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Отдельная Compose-роль сверяет подписанный каталог
  резервных копий с содержимым синтетического архива. Отчёт сохраняет
  последнюю проверенную копию, неистёкшие и удерживаемые объекты, их полные
  зависимости и предлагает только истёкшие объекты без ссылок.
- VM100, 16 целевых Linux-тестов. Compose подтвердил изоляцию, одинаковый
  повтор отчёта, отказ при лишнем файле и отсутствующем монтировании.
  Блокировка и применение точного пакета, рабочий каталог и VM113 впереди.

## 1.0.786 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Повторно использован закреплённый бюджет Linux-тома
  для OpenPGP. Лимит процесса ограничивает временный файл, перед публикацией
  повторно проверяются резервы, а для открытого архива сверяется точный SHA-256.
- VM100 проверила низкий запас байтов и inode, усечение при открытии,
  отказ при достижении предела шифрования, чтение NEWS и отдельный
  сквозной проход с 192 МиБ синтетических данных. Локально 19 тестов
  прошли, один Windows-тест с симлинком пропущен. Приёмка на VM113 открыта.

## 1.0.785 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Проверяются байты, inode и точный mount назначения.
  На VM100 реальные малые тома вызвали штатные отказы. NEWS и 192 МиБ
  синтетического архива восстановились с проверенным резервом.
- Прошли 19 тестов и Ruff, один пропуск из-за symlink на Windows.
  Рабочий объём и VM113 остаются открытыми.

## 1.0.784 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. На VM100 подтверждён запуск всего NEWS-стека из
  возвращённой копии OpenPGP и штатное чтение семи компонентов.
- Прошли 33 теста. Рабочие ключи, полный рабочий объём и VM113 открыты.

## 1.0.783 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Архив передаётся потоком с явным пределом размера
  и проверкой digest до публикации. На VM100 восстановлены 192 МиБ
  под лимитом адресного пространства 128 МиБ. Прежний архив совместим.
- Целевые тесты и Ruff прошли. Рабочий объём и приёмка VM113 открыты.

## 1.0.782 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Linux сверил архив NEWS с двумя тестовыми
  ключами OpenPGP после получения шифротекста с другого хоста. Проверены
  запреты неверного ключа, подмены SHA и перезаписи, поток 64 МиБ и Ruff.
- Рабочие ключи, большие архивы и приёмка VM113 остаются открытыми.

## 1.0.781 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Единый архив VM100 теперь проверен со штатной
  схемой PostgreSQL. Восстановлены 40 таблиц, точная цепочка редакции,
  исход `unknown` и защита от дубля, вместе с остальными компонентами NEWS.
- Прошёл 31 целевой тест. Ключи рабочего архива и VM113 остаются открытыми.

## 1.0.780 — 2026-12-01, Europe/Moscow

- D10/D11, агент 0.15.28. C05 вошёл в общий архив NEWS на VM100.
  Проверены восстановление из копии вне ВМ и закрытие допуска D11
  при несовпадении состава с подписанной границей.
- Прошли 63 теста, один пропуск из-за symlink на Windows. Полная
  редакционная схема, ключи рабочего архива и VM113 остаются открытыми.

## 1.0.779 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Клон C05 на VM100 сохранил оригинальный pin,
  байты и ссылку на права. Закреплённая ревизия заблокировала purge.
- Прошли 38 тестов и Ruff, один пропуск из-за symlink на Windows.
  Добавление C05 в общий архив и приёмка VM113 остаются открытыми.

## 1.0.778 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Штатный Compose-цикл передаёт точный SHA
  отчёта issuer в publisher. VM100 подтвердила отказ при замене
  подписанного отчёта и повторное открытие допуска новым циклом.
- Прошли 238 тестов и Ruff, два пропуска из-за symlink на Windows.
  Выкатка на VM113 остаётся открытой.

## 1.0.777 — 2026-12-01, Europe/Moscow

- D10/D11, агент 0.15.28. Support v2 и Compose-цикл привязывают допуск
  к SHA подписанной общей точки восстановления.
- На VM100 проверены архив вне ВМ, закрытие допуска при изменённой
  границе и v1, повторное открытие после v2. Прошли 237 тестов и Ruff,
  два пропуска связаны с symlink на Windows. VM113 остаётся открытой.

## 1.0.776 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. VM100 восстановила Postiz, Temporal, Elasticsearch,
  Redis, uploads и синтетическую редакционную БД из одного архива вне ВМ.
  Проверены байты связанного файла, история workflow, unknown и дедуп.
- Прошли 50 целевых тестов, один пропущен из-за symlink на Windows.
  Полная редакционная схема, C05, ключи рабочего архива и VM113 открыты.

## 1.0.775 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Синтетический черновик Postiz 2.26.0 на VM100
  восстановлен из дампа БД и прочитан через public API. Сохранены
  организация, владелец, ID записи, привязка и состояние `DRAFT`.
- Совместный захват Postiz и Temporal под Docker fence проверен
  штатными API после восстановления. Прошли 32 целевых теста и Ruff.
  Восстановление полного архива и приёмка VM113 остаются открытыми.

## 1.0.774 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. VM100 восстановила Temporal PostgreSQL и его
  visibility snapshot. API вернул тот же run ID и совпадающие SHA
  истории и visibility в изолированном клоне.
- 18 тестов и Ruff прошли. Захват полного стека Postiz/Temporal и
  изолированная приёмка VM113 остаются открытыми.

## 1.0.773 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Переиспользован нативный snapshot Elasticsearch
  в согласованном архиве VM100. Проверены пустой узел, отказ по чужому UUID
  и восстановление search, PostgreSQL, Redis и uploads из копии вне ВМ.
- 21 тест прошёл, один пропущен из-за symlink на Windows. Ruff прошёл.
  Основная БД Temporal, Postiz и приёмка полного стека остаются открытыми.

## 1.0.772 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Добавлена проверяемая передача синтетического
  checkpoint с отдельным ключом свидетеля. Зашифрованный архив сохранён
  на другом хосте. На VM100 восстановлены PostgreSQL, Redis и uploads
  после удаления исходной копии. Проверены `unknown` и дедупликация.
- Целевые тесты и Ruff прошли. Лимит пакета 32 МиБ. Производственный
  архив полного стека и приёмка VM113 остаются открытыми.

## 1.0.771 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. `hold_checkpoint_writers` повторно проверяет
  состав и поколения закреплённых Docker-писателей во время захвата.
  VM100 подтвердил остановку трёх писателей и отказ после перезапуска.
- 183 теста прошли, два пропущены из-за ограничений Windows.
  Рабочий координатор полного состава и приёмка VM113 остаются открытыми.

## 1.0.770 — 2026-12-01, Europe/Moscow

- D10, агент 0.15.28. Docker проверяет подписанную checkpoint boundary
  и квитанции восстановления. На VM100 прошла изолированная репетиция
  PostgreSQL, Redis и uploads, включая отказ на захвате вне окна.
- 179 тестов прошли, два пропущены из-за ограничений Windows. Архив
  был временным. Рабочий fence и полный checkpoint остаются открытыми.

## 1.0.769 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Шаблоны systemd запускают разовый Compose-цикл.
  VM100 подтвердил два запуска по таймеру, отказ при просрочке подписанных
  входов и восстановление после их замены. Временный таймер остановлен.
- Windows-прогон предыдущего состояния завершился с 8464 успешными
  и 216 пропущенными тестами. Рабочий интервал и VM113 ещё открыты.

## 1.0.768 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Шесть входных SHA передаются подписанным
  комплектом. Сохранённый номер блокирует откат и конфликт одинаковых
  номеров. VM100 подтвердил отказ при подмене, просрочке и чужом экземпляре.
- 174 теста прошли, два пропущены из-за ограничений Windows. Рабочий
  выпуск комплектов, расписание и приёмка VM113 остаются открытыми.

## 1.0.767 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Разовый Compose-цикл снимает готовность,
  передаёт измеренные факты по SHA и атомарно публикует снимок.
  VM100 подтвердил готовность при полном цикле и отказ при порче архива.
- 165 тестов прошли, два пропущены из-за ограничений Windows.
  Расписание, обновление доверенных pins и VM113 остаются открытыми.

## 1.0.766 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `storage_application_evidence` читает готовность
  штатных API и C05, сверяет БД и права writer на durable journal.
  VM100 подтвердил отказ допуска после отзыва INSERT.
- 161 тест прошёл, два пропущены из-за ограничений Windows.
  Приёмка VM113 и доставка доверенных pins остаются открытыми.

## 1.0.765 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `storage_class_metrics` выводит проверенные
  размеры объявленных таблиц и каталогов. На VM100 измеренные байты
  класса подписаны, привязка к чужой БД отклонена.
- 151 локальный тест прошёл, два пропущены из-за ограничений Windows.
  Сигналы готовности сервисов в VM100 оставались фикстурами.

## 1.0.764 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `storage_support_issue` проверяет закреплённый план,
  факты приложения и пару квитанций, перечитывает архив и атомарно
  публикует поддержку. На VM100 проверен выпуск и отказ на порче архива.
- 148 локальных тестов прошли, два пропущены из-за прав Windows.
  Источник рабочих фактов приложения, согласованный backup и VM113 открыты.

## 1.0.763 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Проверяются точная пара backup/restore, отпечатки
  восстановления и сохранённые архивы. Docker на VM100 принял реальные
  копии двух компонентов и отклонил повреждённый архив.
- Локально 143 теста прошли, два пропущены из-за прав Windows. Полное
  согласованное резервирование, подпись support и VM113 остаются открытыми.

## 1.0.762 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `required` проверяет файл готовности и SHA
  снимка. Готовность снимается до сбора и возвращается после атомарной
  записи. Ошибка сбора оставляет прежний снимок для сверки.
- На VM100 пропавший каталог немедленно закрыл допуск при свежем
  снимке. Новый корректный прогон его восстановил. Локально 135
  тестов прошли, два пропущены из-за прав Windows. VM113 ещё открыта.

## 1.0.761 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `storage_snapshot_publish` собирает реальные метрики
  и атомарно обновляет snapshot.json под блокировкой. На VM100 штатный
  допуск подтвердил снимок. Старый, параллельный и неполный прогоны
  не заменили сохранённые байты.
- 135 локальных тестов прошли, два пропущены из-за ограничений Windows.
  До истечения TTL действует последний валидный снимок. Эксплуатационные
  квитанции и приёмка VM113 остаются открытыми.

## 1.0.760 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Модуль проверки и подписи runtime snapshot v2
  привязывает метрики и независимую квитанцию к точной политике.
  Тестовый снимок принят штатным адаптером. Hard floor блокирует допуск.
- Прошли 133 теста, два пропущены из-за прав Windows. Штатный запуск
  сборщиков, публикация снимка и приёмка VM113 остаются открытыми.

## 1.0.759 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `storage_component_metrics` считает выделенные
  блоки и уникальные inode на закреплённом монтировании компонента.
  Неполный обход отклоняется без частичных счётчиков.
- Docker на VM100 подтвердил отказ допуска из-за недоступного компонента.
  Локально прошли 123 теста, два пропущены из-за прав Windows. Объединение
  метрик и проверка VM113 открыты.

## 1.0.758 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `storage_volume_metrics` сверяет Linux mount ID,
  путь, устройство и корень до чтения байтов и inode. Отклоняет fallback
  на обычный каталог, ссылки и двойной учёт общего устройства.
- Проверка Docker на VM100 и 121 локальный тест прошли. Два пропуска
  связаны с правами Windows. Полные метрики и VM113 остаются открытыми.

## 1.0.757 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Read-only модуль Docker-образа собирает размеры БД,
  физические таблицы с индексами и TOAST и один WAL total на кластер.
  Проверяет system identifier, ожидаемого пользователя, БД и права роли.
- На VM100 прошло чтение двух PostgreSQL 16.15 с одной выборкой WAL,
  отдельным SCRAM логином и узкими разрешениями. Локально 115 тестов прошли,
  два пропущены из-за ограничений Windows. Полный снимок и VM113 открыты.

## 1.0.756 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. `postgres_clusters` возвращает один WAL total
  на кластер. Противоречивые чтения закрывают все допуски, дубли БД
  отклоняются. На VM100 Docker CLI проверен на двух БД PostgreSQL 16.15.
- Локально 108 тестов прошло, два пропущено из-за прав Windows на
  символические ссылки. Штатный runtime collector и VM113 ещё открыты.

## 1.0.755 — 2026-12-01, Europe/Moscow

- D11/E8, агент 0.15.28. Отдельная PostgreSQL 16.15 на VM100 подтвердила
  измерение БД, таблицы и WAL на разных файловых системах. Штатный CLI
  блокировал новые операции и проверку архива до заполнения WAL.
- Принудительная запись исчерпала WAL tmpfs и дала ошибку PostgreSQL
  ENOSPC. Квитанция и границы проверки зафиксированы в D10–D12.
  Отправок не было. Приёмка рабочих метрик и VM113 остаётся открытой.

## 1.0.754 — 2026-12-01, Europe/Moscow

- D11, агент 0.15.28. Проверка конкретного архивного пакета блокируется
  при hard floor и неполных или ненадёжных метриках даже при свежем
  backup/restore. Превышение одного бюджета класса сохраняет возможность
  проверки при достаточном запасе тома.
- Локально 105 тестов прошли, два пропущены из-за прав Windows. Штатный
  Docker CLI на VM100 проверен при реальном ENOSPC по байтам и inode
  и после освобождения tmpfs. Метрики PostgreSQL в этой проверке
  синтетические. VM113 и физическая очистка постоянного архива открыты.

## 1.0.753 — 2026-12-01, Europe/Moscow

- D10/E8, агент 0.15.28. На VM100 проверены раздельные ext4/tmpfs,
  восстановление точной ревизии C05 после завершения процесса между
  копированием и фиксацией, отказ при порче архива и сохранение исходника.
  12 тестов C05 прошли. Квитанция и границы проверки описаны в E8 runbook.
  Проверки постоянного архива, физической очистки и VM113 остаются открытыми.

## 1.0.752 — 2026-12-01, Europe/Moscow

- В ТЗ добавлен отчёт локального Windows-прогона с PostgreSQL для агента
  0.15.28. Все девять этапов прошли. Pytest дал 8648 успешных тестов,
  43 пропуска и ноль отказов. Приёмка на VM113 остаётся открытой.

## 1.0.751 — 2026-12-01, Europe/Moscow

- Фикстура сбора квитанции E8 задаёт права 0600 явно. Целевой тест
  на Linux VM100 прошёл с точным файлом текущей рабочей копии. Агент
  0.15.28. Изменение ограничено тестом.

## 1.0.750 — 2026-12-01, Europe/Moscow

- E2, агент 0.15.28. Smoke-контракт OpenCode 2.4.2 связывает схему webfetch
  и отказ с конкретными запросами к синтетическому провайдеру. Артефакты
  проверки закреплены по SHA-256.
- Локально 100 тестов прошли, три пропущены из-за ограничений Windows
  на символические ссылки. Ruff прошёл. Проверка кандидата в Docker,
  переадресации и совместимость с NEWS RU остаются открытыми.

## 1.0.749 — 2026-12-01, Europe/Moscow

- D12/A22, агент 0.15.28. Задокументированы повторное окно OMV для VM113,
  диагностика SSH/QGA и сверка журнала синтетической нагрузки. Проверяются
  уникальность ID сообщений по транспорту, хеши текста и снимка, совпадение
  хеша медиа trend-media для MAX и Telegram.
- Прошли 67 локальных тестов. Активный наблюдатель оставлен без изменений.
  Для A22 ещё требуются полное окно и сверка с журналами гипервизора,
  watchdog и синтетических сценариев.

## 1.0.748 — 2026-12-01, Europe/Moscow

- RU setup сохраняет `hub_database_scope` в разрешении и квитанции.
  Наблюдатель сверяет его при открытии Hub и в read-only транзакции чтения
  черновика. Runner сверяет квитанции setup/read-back и передаёт тот же
  отпечаток штатному `soak_dispatch.py`.
- PostgreSQL 16.15 на VM100 подтвердила точный черновик, один read-back
  MAX и один Telegram. В отдельной копии потеря ответа после записи MAX
  оставила `unknown` и одну попытку. Два зашифрованных снимка, до отправки
  и после `unknown`, восстановлены в разные БД на паузе. Состояния,
  snapshot hashes и число записей inbox сверены, повтор не возник.
- Обе восстановленные БД отклонены при подстановке исходного scope.
  Независимый seed-read-back подтвердил совпадение scope с разрешением
  и PostgreSQL. Прошла 31 целевая проверка, одна пропущена без
  выделенной PostgreSQL. Ruff и Bash прошли. Модельные вызовы,
  реальные отправки и модификации VM113 не выполнялись.

## 1.0.747 — 2026-12-01, Europe/Moscow

- Сборка NEWS 0.15.28 из проверенного архива воспроизвела `PermissionError`
  под UID 10001. Оба Dockerfile выставляют `0444` для добавленных исходников и
  проверяют штатные импорты от UID 10001 при сборке без сети.
- VM100 подтвердила запуск шлюза. Синтетический backend получил один запрос
  от владельца и не получил его токен. Чужой токен вернул HTTP 401 на списке
  моделей и на запросе генерации. Незаявленная модель вернула HTTP 422.
  DNS backend был недоступен клиенту профильной сети.
- 9 целевых тестов и Ruff прошли. Точные файлы сборки переиспользуют
  проверенный архив `888b798`. Сквозная проверка с моделями, VM113 и
  синтетическими целями остаётся после D12.

## 1.0.746 — 2026-12-01, Europe/Moscow

- Миграция NEWS v8 → v9 закрепляет SHA реестра в новых prepare claims.
  Числовое значение старой записи остаётся в `legacy_profile_revision`,
  прежние события не перезаписываются. Существующий `blocked_unknown`
  блокирует захват того же наблюдения. Runtime может записывать только
  новое поле, оба поля ревизии неизменяемы.
- E8 наблюдает точный claim в независимых read-only транзакциях до часа
  и завершает ожидание при конечном отказе или несовпадении ревизии.
  Порог учитывает пять последовательных модельных вызовов до 600 секунд.
- На VM100 с PostgreSQL 16.15 прошли 44 теста, локально с настоящей БД 63.
  Общий набор `profiles + deployment/e8` дал 1 477 успешных проверок,
  48 пропусков из-за отдельных DB/service fixtures и Windows symlinks,
  одно предупреждение Starlette. Ruff и `git diff --check` прошли.
- VM113, D12 и рабочие серверы не затронуты. Модели и отправки
  не запускались. Приёмка полного сценария A25 остаётся после D12.

## 1.0.745 — 2026-12-01, Europe/Moscow

- Сборщик E8 использует `provision_instance_poll_worker_role` и получает
  отдельный профильный DSN для lease. Штатный запрет на lease без scope
  сохраняется. Русская тема связана между реестром и Hub; английский
  сценарий сохраняет `observatory`.
- RU setup настраивает JSON-объект для языковых и редакционных вердиктов
  одного экземпляра Ministral. Многоязычная проверка оставляет свою схему.
- На VM100 синтетический setup 0.15.28 в отдельной PostgreSQL 17.11
  сохранил два закрытых успешных lease, допущенный первоисточник,
  зеркало и три отклонения. Независимая сверка подтвердила профильные
  Hub и control логины, отсутствие translation-конфигурации, материалов Hub,
  черновиков, согласований и отправок. Контейнер и сеть удалены.
- 29 целевых тестов и Ruff прошли, один тест без локального PostgreSQL DSN
  пропущен. Прогон с моделями и синтетическими целями остаётся после D12.
- Подготовка повторена на PostgreSQL 16.15 с побайтно совпавшей OCI
  конфигурацией и цепочкой слоёв. Образ OpenCode 2.0.17 собран без сети
  поверх тестового 0.15.28. Проверка API с аутентификацией прошла
  в отдельном сетевом пространстве без модели.
- Qwen и Ministral перенесены на VM100 и проверены по размеру и SHA-256
  из `models.lock.json`. Подготовка артефактов сохраняет прежний
  статус допуска к эксплуатации и не подтверждает inference.

## 1.0.744 — 2026-12-01, Europe/Moscow

- Для отдельной Hub БД NEWS добавлены `news_prep_<instance_id>` и opt-in
  `compose.news-prepare-hub-provision.yaml`. Роль использует существующие
  `HubService.ingest`, `edit_story` и durable job claim из версии 0.15.28.
  Startup сверяет login и триггеры ограничения записей. Worker получает
  только runtime URL Hub, SELECT-only DSN реестра и DSN NEWS events.
- В отдельной PostgreSQL 17.6 проверены штатный ingest, durable claim,
  сохранение черновика и точной первой ревизии, завершение edit job,
  отказ администратора и роли другого экземпляра. PostgreSQL отклонила
  изменение адресатов, запись approvals/dispatch, прямое согласование
  или планирование черновика, ложную ревизию и задание публикации.
- Пакет тестов `profiles + deployment/e8` дал 1 471 успешный тест,
  46 пропусков из-за отдельных DB/service fixtures и Windows symlinks,
  одно предупреждение Starlette. Проверки Compose config, Ruff и Bash
  завершились успешно. Тест роли Hub прошёл отдельно с настоящей БД.
- Синтетическая RU конфигурация передаёт worker отдельный Hub DSN.
  Сквозная приёмка Compose/model и synthetic MAX/Telegram остаётся после
  D12. Рабочие серверы, VM112 и VM113 не менялись.

## 1.0.743 — 2026-12-01, Europe/Moscow

- Штатный NEWS worker 0.15.28 связывает read-only подключение к реестру с
  существующей ролью `metrics_control_dsn` экземпляра. Синтетическая RU
  подготовка выдаёт её через штатный provisioning; admin DSN остаётся
  доступен отдельным командам настройки и сверки.
- Изолированная PostgreSQL 17.11 на VM100 прошла 22 проверки, включая read-only
  транзакцию, чтение состояния своего профиля и отказ для сессии другого
  экземпляра и администратора. JUnit сверён по SHA-256. Локально 46 тестов и
  Ruff прошли, 10 PostgreSQL-тестов локально пропущены из-за отсутствия DSN.
- Подготовка NEWS RU с моделями и синтетическими целями и ограничение прав
  Hub БД остаются открыты. VM113 и D12 не затронуты, отправок не было.

## 1.0.742 — 2026-12-01, Europe/Moscow

- На VM100 восстановлены четыре отдельные синтетические БД Postiz и
  проверена миграция 2.26.0. Все четыре профильных API ответили HTTP 200
  и подтвердили версию установленного пакета 0.15.28.
- NEWS, recipes, finance и trend-media прошли Chrome → Postiz → BFF → API →
  PostgreSQL с одной командой создания на экземпляр и точной ревизией
  после reload. Реестр подтвердил paused/manual, ноль источников, целей,
  привязок, активаций и аренд. Матрица чтения дала 4 × HTTP 200 и 12 × HTTP 404.
- Все 12 попыток записи чужого профиля с его точной ревизией получили
  HTTP 404. Повторный аудит реестра совпал побайтно с исходным.
- Проверены 28 сервисов, 13 сетей и отдельные тома загрузок. Хеш архива
  квитанций совпал на VM100 и локально. Проверка образа на VM113 остаётся
  после окна D12. Отправок не было.

## 1.0.741 — 2026-12-01, Europe/Moscow

- На VM100 запущен штатный API-only режим платформы 0.15.28 из закреплённого
  wheel в отдельном тестовом Python-образе. Редакционная и контрольная
  БД отделены от Postiz. Контрольная роль ограничена NEWS. Внутренняя
  сеть не публикует порты.
- Chrome создал `e3-vm100-news` один раз через полный образ Postiz,
  BFF и API. После reload UI и API показали одну точную ревизию.
  БД подтвердила paused, ноль источников и адресатов. Чужой профиль
  недоступен. Полный browser receipt сохранён в игнорируемом каталоге.
- 38 тестов browser probe прошли. Селекторы соответствуют фактической
  форме 2.26.0. Точный внешний запрос CSS блокируется как ожидаемый.
  Приёмка четырёх экземпляров и VM113 остаётся открытой.

## 1.0.740 — 2026-12-01, Europe/Moscow

- Полный тестовый образ E3 из `a0d19d2` собран на VM100 без сети с
  повторно проверенным архивом и SHA всех 30 файлов адаптера.
  ID образа `sha256:7d3c7ad67d9399845b8956621c0c5f56be777b8a6d82136cd83be0bc476f7082`.
- На полном образе подтверждены три процесса PM2, HTTP 200 страницы
  входа, HTTP 401 редакционного API без сессии, синтетический вход
  и чтение ожидаемого владельца. Результат относится к VM100 и 0.15.28.
  Профильный BFF и четыре экземпляра пока не проверены.

## 1.0.739 — 2026-12-01, Europe/Moscow

- Исправлен старт Postiz 2.26.0 после реального HTTP 502 на VM100.
  PM2 получает `production-processes.config.cjs`. Frontend стартует
  из существующего `/app/node_modules/next/dist/bin/next`.
  Закреплены SHA обоих файлов и проверка пути Next при сборке.
- Все 146 локальных Node-проверок прошли. Тестовый слой собран без сети,
  сверена цепочка слоёв исходного образа. PM2 подтвердил backend,
  orchestrator и frontend online. Chrome проверил 401 без сессии,
  успешный вход и точного синтетического владельца. Чтение профиля
  через BFF и повтор сборки из финального пакета остаются открытыми.

## 1.0.738 — 2026-12-01, Europe/Moscow

- E3 loopback nginx renderer требует точный immutable image ID вместо
  встроенного образа. Проверяет SHA исходного nginx и единственный
  исходный listener. На VM100 сверены конфигурация из закреплённого
  базового образа, итоговый listener и отказ для ссылки вместо ID.
- Обновлена команда в инструкции. Для 0.15.28 продолжаются экспорт
  кандидата и последующая проверка запуска в изолированной сети.

## 1.0.737 — 2026-12-01, Europe/Moscow

- На VM100 подготовлены внутренние зависимости тестового Postiz E3.
  Проверены миграция и контрольная строка синтетической БД, Redis PING,
  Elasticsearch health, Temporal namespace и запрос visibility. У
  тестовых сервисов нет опубликованных портов.
- Сборка frontend на 0.15.28 дошла до трассировки после webpack,
  TypeScript и генерации статических страниц. Итоговый образ и браузер
  пока не проверены. VM113 не задействована.

## 1.0.736 — 2026-12-01, Europe/Moscow

- Журнал VM100 подтвердил сборку backend и orchestrator Postiz 2.26.0
  после наложения адаптера и генерации Prisma Client без сети.
  Frontend продолжает сборку. Для следующей проверки на VM100
  подготовлены закреплённый Redis и проверенный wheel 0.15.28.
- Итогового Docker image ID, запуска приложения и браузерной приёмки пока нет.

## 1.0.735 — 2026-12-01, Europe/Moscow

- На VM100 проверен receipt-bound runner E3 из пакета `3e73eac`.
  Из синтетического дампа восстановлены 88 таблиц PostgreSQL 17.11.
  Первый запуск миграции нашёл 0 готовых индексов, повтор — 5.
  Оба подтвердили nullable timezoneName и точные индексы. Контрольная
  строка сохранилась. Локальные квитанции сверены по SHA-256.
- Одноразовый контейнер удалён. Версия агента 0.15.28. Это проверка
  синтетического восстановления и миграции; образ и браузер ещё открыты.

## 1.0.734 — 2026-12-01, Europe/Moscow

- Пакет E3 из `3e73eac` доставлен на изолированную VM100 и повторно
  проверен по 1427 членам архива и 30 хешам адаптера. На Linux прошёл
  `--check` из извлечённого пакета. Buildx 0.30.1 сверён с APT-индексом
  и размещён в отдельном Docker config прогона.
- Запущена загрузка закреплённого базового образа перед автономным
  Docker build. Этап пока не подтверждает образ или запуск приложения.
  Версия агента 0.15.28. VM113 не задействована.

## 1.0.733 — 2026-12-01, Europe/Moscow

- Интеграционные фикстуры реестра выполняют паузу с ролью API, а аренду
  источника и завершение опроса с ролью NEWS poll worker. Проверка REST
  разделяет подключения NEWS и FINANCE и подтверждает межпрофильные 404,
  уникальность адресата и `in_flight_polls`. Админ требуется для подготовки
  и уборки фикстуры и чтения каталога при проверке блокировки.
- Повтор реестра, API, NEWS store, NEWS translation/C05 и NEWS metrics
  на VM100: 53 passed, 0 skipped, 1 предупреждение Starlette. Агент 0.15.28,
  PostgreSQL 17.11; XML SHA-256 `8d1257877a24024f618c822ee81cdfd7e6a0c38550c4899d78dbf20f56e43d90`.
  Одноразовая БД удалена. VM113 и браузерный стек Postiz не участвовали.

## 1.0.732 — 2026-12-01, Europe/Moscow

- NEWS-макет миграции перечисляет все последовательности через `pg_class`,
  включая `GENERATED AS IDENTITY`, и сверяет эффективные права по OID.
  Роль подготовки сохраняет предусмотренные права. Роль метрик не получает
  привилегий на последовательности.
- На VM100 в одноразовом PostgreSQL 17.11 прошли все 12 тестов
  `test_news_prepare_schema.py` и `test_news_metrics_postgres.py` на 0.15.28.
  Добавленный отрицательный сценарий выдаёт тестовой роли лишний USAGE
  и подтверждает отказ миграции. Контейнер удалён. D12/A22 остаются открытыми.

## 1.0.731 — 2026-12-01, Europe/Moscow

- Устранён отказ `ACTIVATION_COMMIT_UNKNOWN` при паузе под штатной
  ограниченной ролью API. Проверка запроса паузы использует существующую
  блокировку экземпляра. Гранты, RLS и функции записи сохранены.
- VM100: отдельные PostgreSQL 17.11 и копия исходников 0.15.28.
  Первый прогон `pg-profile-GM3ufe`: 46 passed, 7 failed. В повторе
  `pg-profile-recheck-3qeizs` прошли 3 теста, включая роль API и NEWS
  translation RLS/C05 с промптами из утверждённого архива. Проверка NEWS
  metrics дошла до `NEWS_SCHEMA_RUNTIME_ROLE_PRIVILEGE_INVALID`.
  Остальные отказы первого прогона требуют разбора. Изолированные БД удалены.

## 1.0.730 — 2026-12-01, Europe/Moscow

- Упаковщик E3 один раз разрешает Git HEAD. Список адаптеров, байты файлов,
  манифест и receipt привязаны к этому коммиту. Регрессия со сменой текущего
  коммита после первого чтения проверяет байты архива и квитанцию.
- 5 локальных тестов на 0.15.28 и Ruff прошли. Пересобран пакет из
  `3e73eac`, подтверждены 1427 записей архива, все 30 хешей адаптера,
  receipt/READY и `--check` извлечённого сборщика. VM113 не задействована.

## 1.0.729 — 2026-12-01, Europe/Moscow

- Подготовлен E3 build input на Postiz 2.26.0 из `3e73eac` для платформы
  0.15.28. Сверены 1427 записей архива, receipt/READY, 30 файлов адаптера и
  12/2/7 исходных pins сборщика. Путь и хеши приведены в инструкции E3.
- 146 локальных Node-проверок Postiz и 42 проверки NEWS RU прошли.
  В NEWS RU одно предупреждение Starlette. Docker build, PostgreSQL,
  браузер VM113 и синтетическая доставка остаются открытыми.

## 1.0.728 — 2026-12-01, Europe/Moscow

- `verify_soak_workload.py` сверяет закрытый JSONL контроллера с независимо
  сохранённым SHA-256. Для 72 часов требует 288 подготовленных материалов
  и 576 раздельных синтетических readback, проверяет полноту и порядок
  стадий, показатели поступления, привязку к черновику и повторы ID.
- Локально на 0.15.28 прошли 40 целевых тестов и Ruff. Инструкция D12
  добавляет команду проверки. Синтетическая проверка журнала не заменяет
  корреляцию ресурсов, API, очередей, watchdog и Proxmox на VM113.

## 1.0.727 — 2026-12-01, Europe/Moscow

- Исправлен отсчёт в адаптере OMV для будущих окон D12: первая завершённая
  проба задаёт начало расписания. При неодинаковой длительности проб
  локальный сценарий теперь покрывает запрошенный интервал с тем же
  числом записей.
- 48 целевых тестов на 0.15.28, Ruff и проверка diff прошли. Исправление
  локальное. Для оценки окна от 1 декабря используется фактическая
  длительность закрытого JSONL и исходные критерии D12/A22.

## 1.0.726 — 2026-12-01, Europe/Moscow

- Каталог шаблонов пропускает версионированный документ финансовой политики
  при построении плана Compose. Профиль с подставленной версией финансовой
  политики всё ещё проходит через проверку схемы профиля. Тест настройки
  источника сохраняет независимость от русскоязычного второго NEWS-шаблона.
- В дополнении к карте переиспользования сверены хеши адаптера, worker,
  store и связанных тестов NEWS с ревизиями привязки опроса и покрытия
  сбоев commit. Исторические записи сохранены.
- Финальный `profiles + E8` на 0.15.28: 1460 passed, 45 skipped,
  1 предупреждение Starlette. Включён RSS → C05 → синтетический транспорт.
  Проверка карты исходников отдельно сверила 264 файла чистого checkout
  и 39 файлов архива 0.15.28. Пропуски требуют PostgreSQL или отдельных
  сервисных фикстур либо права на symlink в Windows. VM113 и внешняя
  доставка этими проверками не охвачены.

## 1.0.725 — 2026-12-01, Europe/Moscow

- Сверены сохранённые доказательства локального прогона
  `20261201T043944Z-da93e41a` на 0.15.28. Сборка wheel, probe extractor
  и проверка readback отработали. Снимок расходится с двумя файлами
  документации E8, которые редактировались до конца проверки. Штатный
  сценарий отклонил прогон и пропустил полный pytest. Требуется повтор
  на неизменяемом checkout.

## 1.0.724 — 2026-12-01, Europe/Moscow

- Сбор ресурсов VM113 перенесён на OMV. Новый JSONL сохраняет время этапов
  пробы и коды сбоев маршрута, SSH, QGA и разбора ответа. Первый Windows-журнал
  сохранён с шестью неудачными пробами и разрывом наблюдения.
- После ошибки режима записи SFTP новый manifest размещён в отдельном
  приватном каталоге. В инструкции D12 зафиксированы путь к проверенному
  гостевому скрипту, первая проба и плановое окончание повторного окна.
- 47 целевых тестов прошли на 0.15.28. Ruff и `git diff --check` прошли.
  Read-back короткой проверки подтвердил две успешные пробы и два отказа
  `pve_ssh_auth_denied`. Для D12/A22 нужны закрытый журнал, подтверждение
  состава нагрузки, утверждённые пороги и корреляция с Proxmox и watchdog.

## 1.0.723 — 2026-12-01, Europe/Moscow

- E2 OpenCode 2.4.2 candidate lock и build helper приведены к одному
  runtime.lock SHA-256 после закрепления строгой схемы `webfetch`. Предыдущая
  локальная попытка выявила устаревший hash в build helper; после обновления
  зафиксированная регрессия его проверяет.
- Проверки точного checkout: E2 smoke/context — 89 passed, 3 skipped из-за
  ограничений Windows symlink; Ruff, `py_compile` и `git diff --check` прошли.
  Docker и VM113 не запускались. D12 наблюдатель всё ещё работал при проверке;
  принятое OpenCode 2.0.17 и версия агента 0.15.28 не менялись.

## 1.0.722 — 2026-12-01, Europe/Moscow

- Устранена возможность ложноположительного `denied_tool`: fake provider
  возвращает вызов только если первый запрос содержит доступную schema
  `webfetch`; квитанция связывает schema, точный prompt/model, call ID,
  функцию, URL/format и соответствующий denial в tool result. Sentinel считает
  каждый разобранный HTTP request, включая неподдерживаемые методы.
- Проверки: E2 smoke/context — 83 passed, 3 skipped из-за Windows symlink.
  Полный `scripts/check.py` запускается после изменения; Docker и VM113 ещё не
  проверялись. Code reviewer подтвердил закрытие прежнего пробела по exact
  conversation binding; test audit подсказал требование к offered schema.
  Принятый OpenCode 2.0.17 и пакет 0.15.28 сохранены.

## 1.0.721 — 2026-11-30, Europe/Moscow

- Добавлен изолированный OpenCode 2.4.2 `denied_tool` smoke-сценарий: fake
  provider запрашивает `webfetch` на loopback sentinel, проверяется отказ в
  следующем provider request и ноль обращений к sentinel. Обновлены E2 runner,
  тесты и документы; lock hashes пересчитаны после правки.
- Локальные проверки: E2 smoke/context — 71 passed, 3 skipped (Windows
  symlink); `scripts/check.py` — 8464 passed, 216 skipped, 0 failed, включая
  wheel, lint, format, JavaScript, browser и diff. PostgreSQL-часть пропущена:
  `TEST_DATABASE_URL` не задан; Linux-only проверки пропущены на Windows.
- Настоящий кандидат/Docker/VM113 не запускались;
  redirect behavior, токены профилей, cleanup interruption, NEWS RU и recipes
  остаются runtime gates. Принятый OpenCode 2.0.17, пакет 0.15.28, D12 и
  рабочие серверы не менялись; отправок нет.

## 1.0.720 — 2026-11-30, Europe/Moscow

- Усилен E2 `unknown`-журнал: JSON отвергает повторяющиеся ключи; проверки требуют единственный полный журнал с точными intent/model/prompt/hash/session/create/failure bindings, без лишних или response-файлов. Добавлены negative cases на неверный transport, digest, статус create, чужую session, неверный failure, malformed/oversized/symlink evidence и несколько журналов.
- Контекстный runtime lock пересчитан для точного smoke probe; build helper и smoke runner снова связаны точными SHA. Проверки: 67 passed, 3 skipped из-за Windows symlink; Ruff, `py_compile`, `git diff --check` и read-back context-r13 passed. Docker, VM113 и сетевые службы не затронуты, D12 оставлен работать.

## 1.0.719 — 2026-11-30, Europe/Moscow

- Связал OpenCode 2.4.2 candidate build с обязательной локальной build receipt и отдельно передаваемым SHA-256 из stdout builder: receipt фиксирует image ID/tag, E1 base ID, lock/Docker inputs, npm/binary pins и layer-prefix. Новый `verify_build_receipt.py` проверяет ограниченный размер, внешний digest, схему и точное соответствие lock. Квитанция не подписана и не удостоверяет автора сборки.
- Изолировал журнал клиента от записи candidate-контейнера, связываю acceptance с итогом cleanup и не оставляю success-shaped manifest при unresolved; Docker mount paths с запятыми отклоняются. Unknown теперь требует bounded/hash-linked intent/create/session/failure. Контейнеры reconciled по run/role labels, имени и image ID.
- E2 focused tests: 46 passed, 2 skipped (Windows symlink capability). Docker image, candidate runtime, VM113 и внешние endpoints не запускались; D12 продолжает работать, accepted OpenCode 2.0.17 и agent 0.15.28 не менялись. Tool-denial attempt, redirect, per-profile isolation и реальный Docker cleanup остаются runtime gates.

## 1.0.718 — 2026-11-30, Europe/Moscow

- Усилен офлайн тест OpenCode candidate build helper: fake Docker CLI проверил успешные аргументы `--network=none`, отказ при уже существующем candidate tag, передачу ошибки Docker build и отказ при несовпадении префикса слоёв. Тестовый PowerShell subprocess получает только системные переменные среды; учётные данные ему не передаются. Тесты выполнялись без daemon и не создавали образ.
- Focused E2 suite: 27 passed, 1 skipped из-за Windows symlink; Ruff и `git diff --check` прошли. Provenance bundle и runtime A/B остаются отдельными gates; D12 продолжается.

## 1.0.717 — 2026-11-30, Europe/Moscow

- Повторены три scoped E3 Node suites Postiz 2.26.0 на текущей ветке и Node 26.7.0: 146 passed, 0 failed. Это проверки source contracts; Docker, БД, VM и сетевые службы не запускались. Image build, browser/read-back и VM113 runtime acceptance остаются открыты.

## 1.0.716 — 2026-11-30, Europe/Moscow

- Укреплён изолированный preflight OpenCode 2.4.2: builder сверяет npm name/version/OS/CPU и проверяет, что SRI `npm_integrity` кодирует тот же SHA-512, что закреплён для tarball. Build helper теперь явно отказывает для lock без `candidate_only=true` и `runtime_accepted=false`. Принятый pin 2.0.17 и версия приложения 0.15.28 не менялись.
- E2 candidate suite: 23 passed, 1 skipped из-за ограничения Windows symlink; Ruff lint и `git diff --check` прошли. Docker build, runtime A/B и VM113 не проверялись. Повторная загрузка GitHub attestation завершилась TLS timeout; предыдущая запись проверки сохранена. D12 продолжает работать.

## 1.0.715 — 2026-11-30, Europe/Moscow

- Offline check актуального handoff `recipes-v1.3.1` завершился успешно на
  exact Python 0.15.28: проверены 42 роли, 282 схемы, 68 HTTP операций, 12
  native bindings, 15 task types, 16 schema vectors, 4 hash vectors и 15
  verified route edges. Файлы не перегенерировались (`--write` не использован).
  Это подтверждает статические recipe contracts, но не контейнерную или VM113
  интеграцию; D12 продолжается.

## 1.0.714 — 2026-11-30, Europe/Moscow

- E0 reuse-source matrix и E8 volume-checkpoint локальные тесты на package 0.15.28:
  8 passed, 1 skipped из-за недоступного Windows Developer Mode для symlink.
  Это проверяет source/volume contracts, но не архивное восстановление,
  физическое освобождение или VM113 runtime. Рабочие службы и D12 не затронуты.

## 1.0.713 — 2026-11-30, Europe/Moscow

- Локальная E1 suite в exact 0.15.28 окружении: wheel/Dockerfile pin 7 passed;
  PostgreSQL continuous fixture пропущен, поскольку отдельный `TEST_DATABASE_URL`
  не настроен. Ruff прошёл. Это подтверждает статический wheel gate, но не
  контейнерную сборку, PostgreSQL runtime или VM113. Docker Desktop недоступен;
  текущий D12 процесс не затрагивался.

## 1.0.712 — 2026-11-30, Europe/Moscow

- Уточнён E3 status wording: исторический bundle от `1ad1c75` теперь описан как
  устаревший относительно последующих изменений ветки без привязки статуса к
  HEAD, который неизбежно меняется от самой документационной записи. Передача
  по-прежнему требует rebuild из финального tracked состояния после D12.
  Markdown diff check прошёл; runtime не запускался.

## 1.0.711 — 2026-11-30, Europe/Moscow

- Сводка E3 исправлена по проверенному runbook: последний известный
  receipt-bound Postiz пакет собран от `1ad1c75`, не от прежнего `b28c6efd`, и
  уже устарел относительно HEAD `144c86e`. Read-only Node builder `--check`
  подтвердил 12 upstream, 2 editor, 7 adapter и startup pins; образ не собран.
  SHA-512 локального OpenCode 2.4.2 tarball совпал с candidate lock для агента
  0.15.28; runtime acceptance и production eligibility остаются false. E3
  package refresh, Docker/runtime/VM113 проверки отложены до завершения D12.

## 1.0.710 — 2026-11-30, Europe/Moscow

- Локальная synthetic/regression область E3–E8 завершилась на точном package
  0.15.28: 409 passed, 9 skipped, 1 существующее предупреждение. Области
  `tests`, `profiles` и `deployment/e8` добавлены в `PYTHONPATH` для штатных
  shared imports/fixtures. Пропуски: Windows symlink/ACL ограничения и
  отсутствующие отдельные disposable PostgreSQL базы. VM113, Docker и внешние
  цели не запускались; runtime acceptance не подтверждена.

## 1.0.709 — 2026-11-30, Europe/Moscow

- Расширенная локальная регрессия `profiles + deployment/e2` на package 0.15.28
  завершилась: 1 222 passed, 39 skipped, 1 существующее предупреждение. Для
  standalone выбора E2 pytest загружался с общими `tests/conftest.py` и импортами
  из `tests`; три PostgreSQL recovery fixtures ожидаемо пропущены без отдельной
  `TEST_DATABASE_URL`. Остальные пропуски относятся к явно не заданным
  PostgreSQL/service fixtures и Windows symlink privilege. Docker и VM113 не
  запускались; полный gate повторить после D12.

## 1.0.708 — 2026-11-30, Europe/Moscow

- Зафиксирован helper тестов subprocess: дочерний PowerShell может выдавать
  системные байты вне UTF-8; явные `encoding="utf-8", errors="replace"`
  сохраняют stderr как строку, не теряя ASCII-маркеры installer-регрессий.
  Добавлен тест с невалидным stderr байтом. Точная среда 0.15.28: targeted
  installer suite — 5 passed; Ruff, `py_compile` и `git diff --check` прошли.
  Полный gate отложен до конца D12 окна. VM113 и рабочие службы не затрагивались.

## 1.0.707 — 2026-11-30, Europe/Moscow

- Полный `python scripts/check.py` на текущем дереве прошёл все этапы до pytest,
  но завершился с 8 461 passed, 216 skipped и двумя падениями в старых Windows
  installer tests: потоки PowerShell stderr один раз не декодировались как UTF-8,
  поэтому `subprocess.run` вернул `stderr=None`. Оба теста повторно запущены
  отдельно и прошли (2 passed); причина неповторившегося сбоя полного запуска
  пока не установлена. Новый NEWS D12 E2E тест штатно пропущен без opt-in.
  Полный gate требует повторного запуска после завершения текущего D12 окна.
  VM113, Docker, PostgreSQL и рабочие сервисы не запускались/не менялись.

## 1.0.706 — 2026-11-30, Europe/Moscow

- Укреплена одноразовая NEWS D12 E2E fixture: попытка `CREATE DATABASE`
  фиксируется до запроса, чтобы потерянный ответ разрешался только через
  marker/OID read-back; очистка secret-файлов, синтетической строки, БД и ролей
  выполняется независимыми fail-closed шагами и собирает только безопасные коды.
  Перед password-bearing role DDL fixture отключает и проверяет PostgreSQL
  statement/error/parameter logging и отказывается при любом preload module
  (включая pgAudit и auto_explain).
  Ошибки подключения cleanup сведены к безопасному `Exception`-коду, чтобы одна
  недоступная БД не прерывала остальные marker/OID cleanup попытки. Дополнительно
  обработана короткая запись защищённого файла. Python 0.15.28:
  `py_compile`, focused Ruff и `git diff --check` прошли; pytest штатно пропустил
  один opt-in тест без маркера. PostgreSQL/Docker/VM и живые сервисы не запускались.

## 1.0.705 — 2026-11-30, Europe/Moscow

- Добавлен отдельный skip-by-default D12 NEWS metrics E2E тест: opt-in маркер,
  два приватных DSN-файла, только loopback PostgreSQL с точными именами и
  комментариями fixture-баз, два штатных provisioner, реальный read-only probe
  и `application_metrics_observer.observe`. Используется синтетическая source
  poll state запись и marker/OID-bound очистка ролей и временной NEWS БД;
  неизменяемые control audit записи остаются в disposable DB. Документированы
  обязательные preconditions и будущая команда запуска.
- Проверки в точной среде 0.15.28: `py_compile` passed, focused Ruff passed,
  focused pytest: 1 skipped по умолчанию без opt-in. PostgreSQL, Docker, VM113,
  рабочие базы и внешние цели не запускались; live acceptance не подтверждена.

## 1.0.704 — 2026-11-30, Europe/Moscow

- Полный `python scripts/check.py` после source-bundle hardening прошёл: package
  0.15.28, locked dependencies, wheel, Ruff, форматирование, обе JavaScript-части,
  browser и diff; pytest 8 463 passed, 0 failed, 216 skipped. Пропуски — Linux/POSIX
  API, отсутствие symlink privilege на Windows и не заданный `TEST_DATABASE_URL`.
  Отчёт: `data/check-runs/20261130T062631Z-80585559/report.json`. Live delivery,
  PostgreSQL acceptance и VM113 runtime не выполнялись; D12 окно остаётся активным.

## 1.0.703 — 2026-11-30, Europe/Moscow

- E8 source bundle читает archive, sidecar и pinned ZIP только как regular-файлы
  с ограничением размера до накопления байтов; проверка TAR использует те же
  байты, для которых вычислен SHA. Запрещены duplicate JSON keys, добавлены
  регрессии для symlink/non-regular, oversized inputs и независимого expected
  digest; сборщик больше не перечитывает pinned ZIP. E8 bundle + E3 root tests:
  37 passed, 3 skipped (Windows symlink privilege), Ruff, py_compile и diff check
  passed. Полный gate запускается после этого hardening; VM113/runtime не менялись.

## 1.0.702 — 2026-11-30, Europe/Moscow

- Повторный полный `python scripts/check.py` после ownership-hardening прошёл:
  environment, locks, wheel, Ruff, format, JavaScript, browser, diff; pytest
  8 463 passed, 0 failed, 216 skipped. Пропуски: Linux/POSIX-only API,
  Windows symlink privilege и отсутствующий `TEST_DATABASE_URL`. Отчёт:
  `data/check-runs/20261130T043130Z-6cf075cf/report.json`. PostgreSQL acceptance,
  Docker/VM113 runtime и live delivery не проверялись; текущий D12 soak остаётся
  активным. Wheel/package: строго 0.15.28.

## 1.0.701 — 2026-11-30, Europe/Moscow

- Устранён риск удаления чужого/предыдущего fixture при cleanup: новый random
  Compose project ID создаётся отдельно на setup; run читает его из fixture,
  а trap удаления активируется лишь после проверки точного DB ID, image digest,
  container name, owner label и network mode. Ошибка setup чистит ресурсы только
  если invocation создал каталог fixture; успешный setup сохраняет его для run.
  ТЗ, prompt и E8 README синхронизированы. Bash -n, Ruff, py_compile, diff check и
  E8 focused suite: 45 passed, 1 skipped (нет dedicated PostgreSQL). Полный gate
  1.0.700 прошёл до этой lifecycle-доработки и не покрывает её; повторный full gate
  выполняется отдельно. VM113/Docker runtime не запускались; D12 активен.

## 1.0.700 — 2026-11-30, Europe/Moscow

- Полный локальный `python scripts/check.py` для E8 изменений прошёл: wheel,
  lint, format, JavaScript, браузер, diff; pytest — 8 463 passed, 0 failed,
  216 skipped. Пропуски относятся к отсутствию `TEST_DATABASE_URL`, Linux/POSIX
  API и Windows symlink privilege. Отчёт:
  `data/check-runs/20261130T031322Z-c7faae46/report.json`. Live delivery не
  проверялась; Docker/VM113 runtime и PostgreSQL acceptance не подтверждены.
  К версии агента применён только код 0.15.28.

## 1.0.699 — 2026-11-30, Europe/Moscow

- E8 runner очищает принадлежащие текущему fixture сети/контейнеры при ошибке
  setup, но сохраняет их после успешного setup для отдельной run-фазы; cleanup
  run охватывает preflight до Compose config/build и сохраняет метрики контейнеров.
  Read-only verifier привязывает receipts к instance/observation/claim и проверяет
  OpenCode status/body/prompt metadata; расширены негативные тесты. Локально:
  45 passed, 1 skipped (нет отдельного PostgreSQL), Ruff, py_compile, Bash -n и
  `git diff --check` passed. Полная `scripts/check.py` ещё не запущена; Docker и
  VM113 runtime отложены до завершения D12 окна. Привилегии Hub/control fixture
  остаются отдельным release blocker.

## 1.0.698 — 2026-11-30, Europe/Moscow

- E8 observer сверяет обе сохранённые RU language-check квитанции с нативными
  OpenCode request/response файлами 0.15.28, точными model/context/result hashes и
  решением RU; read-only входы control/NEWS ставят транзакции в READ ONLY. Cleanup
  trap установлен до Compose config/build, добавлены regressions на порядок
  cleanup/readback и missing/duplicate/несовпадающие model traces. Focused suite:
  24 passed, 1 skipped (нет disposable PostgreSQL), py_compile, Bash syntax и diff
  check passed. Ранее прошедший full gate относится к предыдущему commit и не
  включает эту правку. E8 fixture использует postgres credentials для Hub/control,
  поэтому не доказывает least-privilege DB isolation; scoped runtime roles остаются
  release blocker. Docker/VM113 не запускались; D12 окно активно.

## 1.0.697 — 2026-11-30, Europe/Moscow

- Исправлен порядок NEWS RU acceptance runner: сначала ожидается completed claim
  и независимый read-back реального Compose worker, затем выполняется replay
  primary/mirror; до синтетической dispatch worker остаётся на паузе. Добавлена
  регрессия порядка. Полный `scripts/check.py` на предшествующем варианте прошёл:
  8 463 passed, 216 skipped, 0 failed; после последней shell-правки focused
  suite: 20 passed, 1 skipped, Bash syntax и diff check passed. PostgreSQL skip
  вызван отсутствием TEST_DATABASE_URL; Docker runtime и VM113 ещё не проверены.
  D12 окно остаётся активным.

## 1.0.696 — 2026-11-30, Europe/Moscow

- E8 RU проверяет mirror и completed-primary replay внутри фактического
  Compose worker-контейнера: оба вызова должны вернуть `no_candidate` без
  inference и изменений claims/Hub counts. Observer ограничен read-only
  проверкой durable результата, а NEWS runner использует ровно один принятый
  источник, зеркало и три language-gate отказа. Синхронизированы E8 README,
  ТЗ и implementation prompt. Локально: 30 focused tests passed, 1 skipped
  (нет выделенного тестового PostgreSQL), py_compile, Bash syntax и diff check
  passed; Compose merge проверен contract test без Docker daemon. PostgreSQL/
  model/Docker runtime и VM113 acceptance не подтверждены; D12 soak активен.

## 1.0.695 — 2026-11-30, Europe/Moscow

- E8 RU harness теперь собран поверх production Compose `news-prepare`,
  `news-prepare-opencode` и per-profile `model-gateway`; добавлены scoped
  synthetic DB networks, separate runtime/metrics DSNs, storage inputs и private
  bind directories. Подготовка в RU варианте не вызывается observer-контейнером:
  он только читает completed claim, проверяет exact draft, отсутствие translate,
  отклонённые материалы и duplicate mirror, после чего запускает synthetic
  read-back диспетчеризации. Проверка Compose merge без daemon, Bash syntax,
  py_compile, diff check и 14 focused tests прошли. Реальный Docker/VM113 runtime
  ещё не подтверждён; D12 soak активен, VM113 и рабочие службы не менялись.

## 1.0.694 — 2026-11-30, Europe/Moscow

- Сохранил совместимость default E8 seeder с network-namespace Postgres:
  loopback DSN допускается только с `E8_SYNTHETIC_TRANSPORT=1` и отдельным
  `E8_DATABASE_LOOPBACK_FIXTURE=1`. Compose-worker путь по-прежнему требует
  контейнерный DB hostname; production/non-disposable DSN блокируются. Exact
  0.15.28 focused seeder/storage/Compose-contract tests: 11 passed; py_compile
  и diff check passed. Runtime acceptance не запускалась.

## 1.0.693 — 2026-11-30, Europe/Moscow

- Добавлен генератор полного `storage-policy-v1`/`storage-snapshot-v1` набора
  для synthetic NEWS worker, с отдельным instance scope, актуальными synthetic
  измерениями и запретом перезаписи. Admission adapter подтвердил допуск только
  своему instance и отказ соседнему. Общие E8/worker focused tests: 10 passed.
  Это локальная контрактная проверка; интеграция генератора с Compose runner и
  Docker/VM113 acceptance ещё не выполнены.

## 1.0.692 — 2026-11-30, Europe/Moscow

- Добавлен E8-only Compose overlay для штатного NEWS prepare worker: admission
  разрешён только в `synthetic_test`, выставлен маркер E8, сеть ограничена
  профилем и его БД; MADLAD, публикационные сети и опубликованные порты не
  добавляются. Контракт overlay и seeder: 9 focused tests passed; это пока
  статическая/local проверка — overlay ещё не подключён к runtime runner.
  Docker/VM113 не менялись, D12 soak активен.

## 1.0.691 — 2026-11-30, Europe/Moscow

- Исправлен E8 seeder: файл `hub.dsn`, ранее используемый проверками, теперь
  создаётся только из контейнерно-доступного `DATABASE_URL` disposable-БД с
  суффиксом `_fixture`/`_test`; production URL и loopback отвергаются. Добавлены
  проверки сериализации/прав secret-файлов и запрета перезаписи. Exact 0.15.28:
  4 focused tests passed; `py_compile` и `git diff --check` passed. VM/Docker
  acceptance по-прежнему не выполнялась; D12 soak активен.

## 1.0.690 — 2026-11-30, Europe/Moscow

- E8 NEWS RU synthetic seeder now writes the native model policy and profile as
  separate exclusive, mode-0600 JSON files for the штатный Compose sidecar; the
  gateway token remains a separate secret and is not serialized into either
  file. Exact-package code is still 0.15.28. Focused regression: 1 passed;
  `py_compile` and `git diff --check` passed. This is local fixture preparation
  only: Docker/VM113 runtime validation remains pending D12 soak completion.

## 1.0.689 — 2026-11-30, Europe/Moscow

- На текущем checkout `b347e4d` повторно пройдены локальные exact-version
  регрессии: E2 — **97 passed, 4 skipped**; `profiles + deployment/e8` —
  **1,377 passed, 41 skipped**, одна существующая Starlette/httpx warning.
  Skips связаны с отсутствующими отдельными PostgreSQL fixtures и ограничениями
  Windows по symlink. VM113/Docker runtime этим не подтверждены; D12 soak и
  состояние рабочих служб не менялись.

## 1.0.688 — 2026-11-30, Europe/Moscow

- Обновлён E3 receipt-пакет Postiz 2.26.0 с tracked HEAD `1ad1c75`.
  Независимо проверены архив (25,134,128 байт), SHA-256
  `b44d4926ad1dde25433f2aa7f613315f079c18af27ad842b7811ae6ca5a3ab2c`, READY,
  1,427 безопасных членов архива и 30 adapter pins; packaged builder подтвердил
  12 upstream, 2 editor и 7 adapter pins. Packager: 4/4; scoped Postiz suites:
  146/146. Это только build input: Docker и VM113 не запускались, D12 soak ещё
  активен. Рабочие серверы и внешние адресаты не менялись.

## 1.0.687 — 2026-11-30, Europe/Moscow

- Итоговый canonical check на подтверждённом коде 0.15.28 прошёл: **8,463 passed,
  216 skipped, 0 failed/errors, 1 warning**. Все локальные stages включая wheel,
  lint, format, JS, browser и diff прошли. Пропуски ограничены Linux/POSIX,
  Windows symlink privilege и отсутствием disposable `TEST_DATABASE_URL`.
  Hashes текущего source delta и receipt добавлены в `docs/reuse-manifest.json`.
  VM113/Docker/PostgreSQL runtime и live acceptance этим не подтверждены.

## 1.0.686 — 2026-11-30, Europe/Moscow

- Основной пакет синхронизирован с утверждённым 0.15.28 source snapshot; NEWS/E2
  проверки используют companion tests, корректные read-back helpers и snapshot-
  aligned check gate. Windows browser fixtures обходят исключённые динамические
  TCP port blocks. Focused regressions: 288 passed и 5 fixture tests passed;
  полный повторный прогон выполняется. PostgreSQL/Docker/VM113 и live acceptance
  не выполнялись.

## 1.0.684 — 2026-11-29, Europe/Moscow

- E2 build helper проверяет runtime.lock по доверенному внешнему SHA-pin до
  чтения metadata. Context публикуется через staging и no-replace rename под
  эксклюзивной резервацией; есть cleanup interruption и regression malformed,
  missing/duplicate member, output collision, dangling symlink, lock+Dockerfile
  mutation. Exact 0.15.28 E2: 97 passed, 4 skips, 1 warning; focused 17 passed,
  1 symlink skip. Docker и VM runtime не менялись.

## 1.0.683 — 2026-11-29, Europe/Moscow

- Payload OpenCode 2.4.2 из закреплённого npm tarball read-only проверен как
  64-bit little-endian ELF x86_64; SHA-256 совпал с lock. Бинарник не запускался;
  Docker/runtime A/B и VM113 остаются незавершёнными.

## 1.0.682 — 2026-11-29, Europe/Moscow

- Подготовлен ignored E2 OpenCode 2.4.2 context; SHA-512 npm archive и hashes
  source/wrapper/Dockerfile/.dockerignore проверены по lock. Exact 0.15.28 E2
  runner: 86 passed, 3 PostgreSQL/Docker-fixture skips и 1 existing warning.
  Docker build, VM113 runtime и A/B не выполнялись; 2.0.17 pin не менялся.

## 1.0.681 — 2026-11-29, Europe/Moscow

- E7 fake-Hub regression покрывает полный `prepare_reviewed_variants()` orchestration:
  две review_pending цели, точный read-back, без approval/dispatch/transport; mismatch
  и частичный update не повторяются. Exact 0.15.28 файл: 10 passed; полный `profiles
  + E8`: 1,377 passed, 41 skipped, 1 existing warning; Ruff прошёл. Реальный C05,
  PostgreSQL, Docker и VM113 не запускались.

## 1.0.680 — 2026-11-29, Europe/Moscow

- Полный exact 0.15.28 `profiles + deployment/e8`: 1,374 passed, 41 skipped,
  1 существующее Starlette/httpx deprecation warning; причины skips — отдельные
  PostgreSQL/service fixture и Windows symlink. Обновлены E8 acceptance evidence
  и reuse manifest; VM/Docker runtime не затрагивались.

## 1.0.679 — 2026-11-29, Europe/Moscow

- Усилен NEWS RU preview test для русского источника с ложным статическим
  `language_hint="ru"` и английским текстом; prompt и TECHNICAL_SPEC закрепляют
  проверку фактического title/body. Focused exact 0.15.28 тест: 5 passed; NEWS RU
  subset: 82 passed, Ruff/diff check passed. VM и runtime не менялись.

## 1.0.678 — 2026-11-29, Europe/Moscow

- Уточнён текущий E3 regression evidence: точный scoped набор завершился 146/146
  (build 26, startup 11, UI/API 109). Ранее записанные 148 не воспроизвелись на
  текущем checkout и остаются историческим значением до сверки. VM/runtime не
  запускались.

## 1.0.677 — 2026-11-29, Europe/Moscow

- README больше не фиксирует изменяющиеся project HEAD/archive hashes как текущие.
  Перед E3 передачей runbook требует новый пакет из чистого tracked HEAD и выбор
  только по receipt/READY/source hashes; старые receipts явно остаются историей.
  `git diff --check` прошёл; VM и runtime не менялись.

## 1.0.676 — 2026-11-29, Europe/Moscow

- Записан новый ignored E3 пакет Postiz 2.26.0 от `c1e6246`: archive SHA-256
  `aa60380c61232eb1b9c67f591f068fc6ad22ea0330d9a4033f76d62aa0317757`, 30
  adapter hashes, 1,427 safe archive members; READY, receipt и extracted builder
  `--check` сверены (12 upstream, 2 editor, 7 adapter pins). Image/runtime/VM113
  acceptance не выполнялись; перед post-D12 запуском нужен refresh от final HEAD.

## 1.0.675 — 2026-11-29, Europe/Moscow

- Синхронизирован обзор E3 с текущей целью Postiz 2.26.0. Исторические UI/RLS
  результаты Postiz 2.25.1 явно помечены как test-only и не смешиваются с прежним
  login timeout; текущий receipt-bound пакет от `b28c6efd` не выдаётся за
  собранный image или VM113 acceptance и требует обновления от финального HEAD.
  Проверены ссылки на TECHNICAL_SPEC и E3 acceptance, `git diff --check` прошёл;
  runtime и серверы не менялись.

## 1.0.674 — 2026-11-29, Europe/Moscow

- Reused the existing E5 real-Compose model test in the host launcher suite and
  removed a duplicate profile test. Explicit UTF-8 decoding fixes Windows paths
  containing Cyrillic characters. E5 passed 63 tests with one Windows-only skip;
  full `profiles` + E8 passed 1,373 with 41 skips and one existing warning.
  Docker runtime and VM acceptance remain open.

## 1.0.673 — 2026-11-29, Europe/Moscow

- Added a daemonless Compose CLI regression for the resolved S19/S20 model. Four
  focused tests and the full pinned 0.15.28 `profiles` + E8 suite passed (1,374;
  41 skips; one existing warning). Compose 5.5.1 model digest is recorded in an
  ignored receipt; no Docker runtime or VM was used.

## 1.0.672 — 2026-11-29, Europe/Moscow

- Full exact 0.15.28 `profiles` + E8 regression passed 1,373 tests, 41 explicit
  PostgreSQL/service-fixture or Windows symlink skips, one existing deprecation
  warning. JUnit is retained under ignored `data/check-runs`; runtime acceptance
  remains open.

## 1.0.671 — 2026-11-29, Europe/Moscow

- Synced NEWS RU preview and native-receipt regressions into the active spec and
  implementation prompt. Fake-cursor bindings and unmocked gates are explicit.
  The exact 0.15.28 local suite has 48 passes; PostgreSQL, Docker, browser and
  VM113 acceptance remain open.

## 1.0.670 — 2026-11-29, Europe/Moscow

- NEWS RU now directly tests native language receipt validation (model,
  context/result hashes, missing/malformed completion evidence) and the actual
  preview path with synthetic provenance, rights, topic and Russian/mixed/short
  content. Its fake cursor asserts exact instance/observation/source/time SQL
  bindings. Exact pinned 0.15.28 suite: 48 passed; Ruff/diff checks passed.
  PostgreSQL, Docker and VM113 were not used; active D12 and external delivery
  remain untouched.

## 1.0.669 — 2026-11-29, Europe/Moscow

- NEWS RU synthetic coverage now proves the RU Compose override removes the
  MADLAD network, the first native language receipt is persisted before the
  independent reviewer starts, and the exact 0.95 confidence boundary is
  enforced before ingestion. Pinned 0.15.28 NEWS RU suite: 37 passed; Ruff and
  diff check passed. PostgreSQL, Docker, VM113 runtime and external delivery
  were not used; active D12 remains untouched.

## 1.0.668 — 2026-11-29, Europe/Moscow

- Added a separate OpenCode 2.4.2 candidate context for exact agent 0.15.28,
  pinned to the E1 image ID, Dockerfile/wrapper SHA-256, archive SHA-512 and binary
  SHA-256. Verified npm signatures and SLSA GitHub Actions provenance (workflow,
  ref, source commit, run and hosted runner). Base/tag, Dockerfile, `.dockerignore`
  and wrapper pin issues were fixed; six isolated context tests pass. Candidate is explicitly
  non-accepted/non-production; active 2.0.17 remains pinned. Docker image build
  and A/B/runtime checks remain pending because this host has no Linux daemon.
  No VM or external sends were used.

## 1.0.667 — 2026-11-29, Europe/Moscow

- Для E3 direct-start изменения собран новый receipt-bound Postiz 2.26.0 пакет
  с commit `b28c6efd`. Архив 25,135,224 bytes, SHA-256
  `8bbefe13b0a0be3c820399d54e6f17294f9a50cab8393457339816b116a5c30e`; READY
  SHA `83565f3ccaabc81bae5a8bd2ce2a272b8355c3f3f84638d9316f6420b1095b99`.
  Read-back проверил все 30 adapter hashes и builder (12/2/7); образ, VM и
  runtime не запускались, `production_eligible=false`.

## 1.0.666 — 2026-11-29, Europe/Moscow

- E3 Postiz 2.26.0 uses direct pinned PM2 entrypoints for backend, orchestrator
  and frontend rather than three pnpm wrappers. The source checker binds commands
  to the exact pinned package scripts and verifies the startup/config hashes.
  Local candidate suites: 146 passed; builder `--check` passed with 12 upstream,
  2 editor and 7 adapter pins. No Docker image/runtime or VM113 was used. This
  Windows host has no native `sh`; the WSL launcher has no installed distribution,
  so shell syntax is checked by source contracts pending VM runtime acceptance.

## 1.0.665 — 2026-11-29, Europe/Moscow

- D12 storage governance отвергает будущие timestamps capacity sample,
  проверенного backup и restore test вместо признания их свежими. Все даты
  сравниваются с одним UTC временем; неверный вход закрывает расчёт retention gate.
- Добавлены регрессии для synthetic v1 evaluator и подписанного runtime-v2 пути;
  не-timezone-aware `now` также отклоняется. Точный storage/D12 набор на Python
  0.15.28: 171 passed, 2 skipped (Windows не разрешил создать symlink); Ruff и
  `git diff --check` прошли. Единый `scripts/check.py` остановился на известном
  version-metadata gate: checkout декларирует 0.15.18 при установленном 0.15.28;
  0.15.18 не устанавливался. Активный soak, VM113, Docker runtime и отправки не
  затрагивались.

## 1.0.664 — 2026-11-29, Europe/Moscow

- На текущем checkout с установленным пакетом 0.15.28 выполнен полный локальный
  набор `deployment/e3`: 54 passed, 0 skipped. Это охватывает синтетические
  bundle, instance-root, stack-isolation и browser-probe контракты; не запускает
  Docker daemon, VM113 или browser runtime. E3 runtime acceptance остаётся
  открытой до D12 и последующей проверки на VM113.

## 1.0.663 — 2026-11-29, Europe/Moscow

- Подготовлен receipt-bound transfer bundle Postiz 2.26.0 для project snapshot
  `e69f978`. Archive 25,133,764 bytes, SHA-256
  `76b210b11f0b7faba8a97876e8b0c485e8820e2b3a0165cf46f561fa87358416`; READY
  SHA `07b3f653542bd7e818b5cbdbca176afa1a72c4ba705bcb220c7d09cbb59c81c9`.
  Independent read-back проверил safe members, receipt/READY/manifest, 29 adapter
  hashes и builder pins 12/2/7. `--check` завершился успешно; image не собран,
  VM не затрагивалась, runtime eligibility остаётся false. README и ТЗ отражают
  snapshot; bundle хранится в ignored `data/check-runs`.

## 1.0.662 — 2026-11-29, Europe/Moscow

- Усилена NEWS v8 regression-приёмка: fault injection после INSERT poll event
  подтверждает `SOURCE_POLL_COMMIT_UNKNOWN` и атомарный rollback event/state;
  PostgreSQL tests отклоняют неверные v7 version/digest и подтверждают rollback
  DDL при сбое metadata update. Добавлены malformed revision cases для lease и
  event; reuse-manifest source hashes синхронизированы.
- На отдельном локальном PostgreSQL 17.6 точные NEWS store/reconciliation tests:
  58 passed, 0 skipped. Финальный широкий набор `profiles + deployment/e8`:
  1354 passed, 41 skipped, 1 предупреждение Starlette/httpx. Пропуски остаются
  явными PostgreSQL/service fixtures и Windows symlink gates. Проверки
  синтетические; VM113/D12 и runtime не менялись.

## 1.0.661 — 2026-11-29, Europe/Moscow

- Все оставшиеся E6/E8 прямые poll-event фикстуры переведены на реальные
  профильно-ограниченные poll-worker роли: сначала durable lease из точной
  активации, затем событие с совпадающими ревизиями, затем закрытие lease.
  E6 перед изменением профиля явно ставит активацию на паузу. Изменения не
  затрагивают рабочие серверы.
- Проверки на 0.15.28: полный `profiles + deployment/e8` — 1344 passed,
  39 skipped, 1 предупреждение Starlette/httpx; изолированная PostgreSQL
  проверка E6 failure и E8 synthetic finance success подтвердила точные
  activation/profile revisions и закрытие lease. E8 перед завершением lease
  делает top-level commit и точный read-back poll outcome. После этой правки
  целевой E8/NEWS набор — 61 passed, 9 skipped; Ruff, py_compile и
  `git diff --check` прошли. Полный E8 четырёх-БД soak остаётся gated.
  Обязательный корневой `scripts/check.py` остановился на environment gate:
  метаданные checkout заявляют 0.15.18, тогда как разрешённая среда — 0.15.28;
  старый пакет не устанавливался. D12 на VM113 продолжается.

## 1.0.660 — 2026-11-29, Europe/Moscow

- NEWS poll events теперь сохраняют nullable `activation_revision` и
  `profile_revision`; добавлена hash-pinned additive migration v7→v8, передача
  ревизий через success/304/failure и сверка события с точной control lease.
  Старые события без доказательств остаются `hold_unknown`, без backfill.
- Обновлены миграционные, worker и reconciliation тесты, API/эксплуатационные
  документы, ТЗ, промпт и hashes текущего source matrix. Целевой локальный набор
  на 0.15.28 с отдельным disposable PostgreSQL 17.6: 90 passed, 0 skipped,
  включая повтор миграции v7→v8 и сохранение старых NULL-доказательств; широкий
  набор `profiles + deployment/e8` без опциональных БД/сервисов:
  1344 passed, 39 skipped, 1 предупреждение Starlette/httpx. PostgreSQL,
  symlink и service-fixture skips перечислены pytest и не подтверждают runtime.
  Runtime acceptance не заявлена. D12 на VM113 продолжается, VM113 не изменялась.

## 1.0.659 — 2026-11-29, Europe/Moscow

- Receipt-bound Postiz 2.26.0 build input пересобран для HEAD `b87ccb7` в
  игнорируемом `data/check-runs`. Независимая проверка подтвердила archive SHA/
  размер, READY→receipt digest, 29 adapter hashes и packaged builder pins
  (12 upstream, 2 editor, 7 adapter); unit suite упаковщика: 4 passed, py_compile,
  Ruff и diff check прошли. `image_built=false`,
  `runtime_verified=false`, `runtime_eligible=false`; Docker/VM113 не запускались,
  D12 продолжается.

## 1.0.658 — 2026-11-29, Europe/Moscow

- После обновления D10 registry/source parity выполнен широкий локальный набор
  `profiles + deployment/e8` в окружении 0.15.28: 1329 passed, 38 skipped,
  1 существующее предупреждение Starlette/httpx, 0 failed. Причины skips включают
  отсутствующие disposable PostgreSQL/Docker fixtures и Windows symlink; это не
  подтверждает VM113/runtime acceptance.

## 1.0.657 — 2026-11-29, Europe/Moscow

- В D10-реестр добавлена обнаруженная source-level таблица
  `editorial_control.metrics_role_instances`, ревизия реестра повышена до 8.
  Добавлен тест обратной полноты для независимо закреплённого набора из 16
  declaration-verified исходников, включая SQLite-таблицы, и mutation checks для
  пропущенного файла/строки. Проверки локальные на 0.15.28; реестр остаётся
  partial/synthetic-only и не является runtime-инвентаризацией.

## 1.0.656 — 2026-11-29, Europe/Moscow

- Усилен негативный тест protected states: он сначала подтверждает валидность
  исходного реестра и затем требует ошибку именно на поле `protected_states`, чтобы
  посторонняя ошибка фикстуры не маскировала регрессию. Проверки: целевой набор
  registry-тестов и diff check в локальном окружении 0.15.28.

## 1.0.655 — 2026-11-29, Europe/Moscow

- Схема синтетического реестра D10 теперь требует сохранять все защищённые состояния:
  active, sending, unknown, quarantine, disputed, claim, approval, dispatch, receipt,
  pinned, used и cancelled. Добавлен параметризованный негативный тест для удаления
  каждого состояния. Проверки — локальные на точном окружении 0.15.28; статус
  inventory остаётся partial/synthetic-only, runtime и разрешение очистки не заявляются.

## 1.0.654 — 2026-11-29, Europe/Moscow

- На изолированном loopback PostgreSQL 17.6 выполнен синтетический dump/restore
  полной схемы Postiz 2.26.0: 88 таблиц и marker row восстановлены в новую БД,
  receipt-bound runner применил миграцию и подтвердил идемпотентный повтор
  (0 → 5 точных индексов). Проверены receipts, nullable TEXT и все valid/ready
  индексы; wrong OID/READY/index-shape отклонены, неверный индекс сохранён для
  анализа. Локальный кластер остановлен; рабочие серверы не менялись. Это не
  production backup proof и не VM113/Docker/browser acceptance.

## 1.0.653 — 2026-11-29, Europe/Moscow

- Обновлён receipt-bound пакет Postiz 2.26.0 до HEAD `27d0da3` для будущей
  post-soak проверки VM113. Независимая сверка подтвердила archive/READY/receipt/
  manifest и 29 adapter hashes, bundled `--check` подтвердил 12 upstream + 2
  editor + 7 adapter pins. Артефакт остаётся `runtime_eligible=false`; Docker не
  запускался, D12 ещё работает, transfer и E3 browser/runtime acceptance не
  выполнены.

## 1.0.652 — 2026-11-29, Europe/Moscow

- Исправлена передача многострочного Python verifier через Windows PowerShell:
  он исполняется из временного `.py` в safe-path режиме `-P`, исключающем
  подмену импорта из общей temp-папки, и удаляется в `finally`. Изолированный
  fault-path harness в чистом Python path доказал импорт decoy `zipfile.py` без
  `-P` и загрузку стандартного модуля с `-P` в точной temp-папке runner;
  проверены возврат pytest-кода 23, отказ
  verifier с кодом 1, очистка классов DSN/DATABASE_URL/Docker/recovery,
  сохранение изначально отсутствующих переменных и полное восстановление среды,
  `PYTHONPATH`, каталога и временного файла после обоих сбоев. Harness прошёл;
  exact 0.15.28 E2
  suite: 80 passed, 3 skipped (требуют disposable PostgreSQL/Docker), 1
  существующее предупреждение. Локальная проверка; Docker recovery и VM113
  runtime остаются открыты.

## 1.0.651 — 2026-11-29, Europe/Moscow

- Исправлен E2 local runner: он использует `.venv` текущего checkout и
  закреплённые `src`/`tests` каталоги 0.15.28 snapshot. Штатная команда сверила
  wheel SHA, 205 package files и два recovery fixture pins; E2 suite: 80 passed,
  3 PostgreSQL/Docker fixture skips, 1 warning. Обновлены E2 README, техническое
  задание и reuse manifest. VM113 и Docker runtime не запускались.

## 1.0.650 — 2026-11-29, Europe/Moscow

- Повторно выполнены три scoped Postiz 2.26.0 candidate suites на отдельной
  ветке: **148 passed, 0 failed, 0 skipped**. UI contract запускался с pinned
  tooling TypeScript 5.5.4, React/react-dom 19.2.4 и @types/react 19.1.8.
  Обновлены E3 README, TECHNICAL_SPEC и reuse evidence. Это локальная проверка
  контрактов; Docker image, PostgreSQL migration и VM113 runtime не выполнялись.

## 1.0.648 — 2026-11-29, Europe/Moscow

- Подготовлен receipt-bound E3 transfer bundle Postiz 2.26.0 из текущего HEAD
  `cf203f3` на отдельной ветке `codex/multifunctional-platform-e3-receipt`.
  SHA-256 архива `92afcafb8e87954be75d55de6398adcd7bbda06f9168982cb464cb1d47d7ae47`,
  READY/receipt SHA-256 `ac97f95c88204bdb062a565f7e44cfafef4024813ed572634702d5326433ee63`.
  Проверены все 29 adapter-файлов и builder pins (12 upstream, 2 editor,
  7 adapter). Exact 0.15.28 regressions: NEWS RU/gateway 112 passed; storage,
  retention и capacity 150 passed, 2 Windows symlink skips; E3 package/root tests
  8 passed. Docker image и VM113 runtime не запускались; D12 soak продолжается.

## 1.0.647 — 2026-11-29, Europe/Moscow

- Hardened D10 mount inventory against case-sensitive Compose source/target drift;
  the parser now preserves environment-variable and Linux path case. Added separate
  `trend_media.fixture-output` inventory for the writable `comfy_test_outputs` volume,
  explicitly fixture-only with no implicit cleanup. E7 input/output are separate
  fixture classes. Exact 0.15.28 verification: registry suite 20 passed; full
  `profiles + deployment/e8` 1,313 passed, 38 skipped, 1 existing warning; Ruff and
  diff check passed. VM/runtime storage placement and retention policy remain
  unresolved.

## 1.0.646 — 2026-11-29, Europe/Moscow

- Corrected the D10 model storage inventory after review: E2 weights/configuration,
  writable MADLAD runtime state and the optional E7 Comfy model-test root are separate
  classes; the Comfy root is `fixture_only` for `trend_media`, not a production store.
  E2 profile tags now explicitly mean platform availability. Registry rows record
  mount access mode; schema rejects duplicate locations, and tests compare all bind/
  volume declarations in the four E2/E7 Compose files in both directions, including
  modes and duplicate detection. Exact 0.15.28 verification: focused registry suite
  20 passed; full `profiles + deployment/e8` 1,313 passed, 38 skipped, 1 existing
  warning; Ruff and diff check passed. Runtime placement/size and production retention
  remain unresolved.

## 1.0.645 — 2026-11-29, Europe/Moscow

- Prepared the pinned Postiz 2.26.0 VM113 transfer bundle locally from source commit
  `132859f32d854830ce44b509da87409c3ec10a77`. Independent read-back verified the
  `READY`/receipt binding, archive size and SHA-256, manifest, and all 29 adapter-file
  hashes (`40543043c20350cc233c521527721cd4ffbd043be0076a74dead8e53e15112da`). The
  bundle states `runtime_eligible=false`; it was not transferred, built into a Docker
  image, or run on VM113. Focused package/migration tests: 23 passed, 2 Windows
  symlink skips; local source check passed. Browser, Docker, native PostgreSQL and
  VM113 acceptance remain open.

## 1.0.644 — 2026-11-29, Europe/Moscow

- Extended the synthetic D10 storage registry with source-verified E2 model weight,
  configuration and runtime-state mounts plus the E7 ComfyUI model root. These remain
  unresolved for physical host/device placement and runtime byte/inode usage; no budget
  or cleanup policy was introduced. Improved Compose mount parsing for environment
  paths with subpaths. Exact 0.15.28 checks: storage registry 19 passed; full
  `profiles + deployment/e8` 1,312 passed, 38 skipped, 1 existing warning; Ruff and
  `git diff --check` passed.
  Runtime PostgreSQL, Docker and VM113 acceptance remain open.

## 1.0.643 — 2026-11-29, Europe/Moscow

- Re-pinned the E8 current-source matrix to `51ef7aad1d481a8042aa9b93f7224e740fcee6b8` after the NEWS queue fail-closed follow-up. Independent verification against the clean worktree and exact source bundle passed: 264 checkout files, 39 package files, 169 overrides, package 0.15.28. Added the evidence note to REUSE_MANIFEST; PostgreSQL role/query execution, Docker and VM113 acceptance remain outstanding.

## 1.0.642 — 2026-11-29, Europe/Moscow

- Hardened NEWS handoff-backlog telemetry: verify both oldest and newest `bound.updated_at` values so any future-dated row fails the whole sample; use the same NEWS sample timestamp for age and `measured_at`; accept a valid empty queue as observed zero. Tests also cover malformed timestamp/count/result shapes. Clarified in the prompt, spec and E8 guide that `model_queue_*` is the durable bound-to-inference handoff backlog, not actual OpenCode/provider queue depth. Exact Python 0.15.28 probe suite: 39 passed, 1 Windows symlink skip; exact `profiles + deployment/e8`: 1,310 passed, 38 skipped, 1 existing warning; Ruff, py_compile and diff check passed. Native PostgreSQL semantics/privileges, Docker and VM113 acceptance remain open.

## 1.0.641 — 2026-11-29, Europe/Moscow

- Re-pinned the current-source matrix to `99164300fa6f9bef382a44806869913f33dae2d2` after the D12 NEWS model-queue update. The verifier passed against a clean managed worktree and the fixed source bundle: 264 checkout files, 39 package files, 169 overrides, package 0.15.28. Updated the source matrix, current hashes and reuse-manifest narrative; immutable historical evidence remains unchanged.

## 1.0.640 — 2026-11-29, Europe/Moscow

- NEWS D12 now reports model queue count and oldest age from the durable `prepare_claims` `bound` state only; `updated_at` is the persisted `claimed → bound` time, while `model_started` remains active inference. Missing, malformed, or future-dated samples fail closed; quarantine and backup/restore remain unavailable without separate authoritative evidence. Updated the prompt, E8 operations guide, and technical spec. Exact Python 0.15.28 probe suite: 31 passed, 1 Windows symlink skip; exact `profiles + deployment/e8`: 1,302 passed, 38 skipped, 1 existing warning; Ruff, py_compile, and diff check passed. Native PostgreSQL role/transaction, Docker, and VM113 acceptance remain open.

## 1.0.639 — 2026-11-29, Europe/Moscow

- Added a loopback-only, opt-in disposable PostgreSQL acceptance test for the actual NEWS metrics login: identity/database, `READ ONLY` transaction, role attributes, exact table grants, persistent DML/DDL denial, and removal of synthetic roles. It requires explicit `EDITORIAL_NEWS_METRICS_TEST_DISPOSABLE=1` and the exact `news_metrics_fixture_editorial` database; ordinary runs skip it. The test and its safety boundary are documented. Exact Python 0.15.28 `profiles + deployment/e8`: 1,290 passed, 37 skipped, 1 existing warning; Ruff/py_compile passed. Native DB execution remains unverified.

## 1.0.638 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to `744c6491f206a7e9a6d8bfba0fa03f01572b988f` after adding metrics-role main/DSN wiring tests. The independent matrix verifier is run against that clean checkout and the fixed 0.15.28 source bundle; historical component source evidence remains unchanged.

## 1.0.637 — 2026-11-29, Europe/Moscow

- Added `news_metrics_role_provision.main()` credential-wiring regressions: exact database/host/user checks, duplicate-secret rejection, and a synthetic successful call that proves only the validated admin DSN reaches the connection factory. Together with existing-role dependency/membership and DSN-file tests, role-provisioner suite is 16 passed, 1 Windows symlink skip. Full exact Python 0.15.28 `profiles + deployment/e8`: 1,290 passed, 36 skipped, 1 existing warning; Ruff passed. No DB/Docker/VM runtime used.

## 1.0.636 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to commit `099757b183d72b6883c88b1290f082dbd065ff6e` after documenting the PostgreSQL TEMP privilege boundary. Independent verification is rerun against the clean checkout and exact 0.15.28 package bundle; historical component hashes remain unchanged.

## 1.0.635 — 2026-11-29, Europe/Moscow

- Clarified the NEWS metrics credential contract: read-only applies to persistent application data; PostgreSQL normally grants `TEMP` through `PUBLIC`, so the DSN is not an arbitrary-SQL sandbox. The pinned probe is regression-tested to issue only `SELECT` and `SET TRANSACTION ... READ ONLY`; TEMP ACL changes require assessing all roles in that isolated DB. Exact Python 0.15.28 `profiles + deployment/e8`: 1,284 passed, 36 skipped, 1 existing warning; probe suite 24 passed, 1 Windows symlink skip; Ruff and diff check passed. Disposable PostgreSQL privilege/transaction acceptance remains outstanding.

## 1.0.634 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source checkout to commit `edebd563b55c9e869ab8bdbc298948ab9327f109` after hardening NEWS metrics DSN provisioning. The independent verifier passed for all 303 source files (264 release checkout + 39 package bundle), 169 final overrides, and the unchanged exact 0.15.28 bundle SHA. This refresh only updates current-source proofs; historical component evidence remains intact.

## 1.0.633 — 2026-11-29, Europe/Moscow

- Hardened the NEWS metrics role initializer's DSN reader with bounded no-follow file access, inode consistency, regular-file validation and rejecting group/world write bits on POSIX. Added synthetic coverage for admin privilege denial, resetting existing role privileges, revoking memberships, refusing owned/cross-database role dependencies, invalid/oversized DSNs and symlink rejection. Exact Python 0.15.28 `profiles + deployment/e8`: 1,283 passed, 36 skipped, 1 existing warning; role-provisioner tests 10 passed, 1 Windows symlink skip; Ruff passed. PostgreSQL/Docker/VM acceptance remains outstanding.

## 1.0.632 — 2026-11-29, Europe/Moscow

- Added D12 probe checks for server-reported role/database identity mismatches while driver metadata is expected, plus revision/activation fences across separate control and NEWS snapshots. Re-pinned the E8 source matrix to clean commit `253070a1c02f7792a2f303665b98d0ac537d0c5e`; independent verification checked 303 files (264 checkout + 39 package bundle), 169 overrides, package 0.15.28 and the pinned bundle SHA. Exact Python `profiles + deployment/e8`: 1,278 passed, 35 skipped, 1 existing Starlette/httpx warning; probe tests 23 passed, 1 Windows symlink skip. VM/Docker/working servers untouched; native PostgreSQL proof is pending.

## 1.0.631 — 2026-11-29, Europe/Moscow

- Added probe regressions where `connection.info.user` remains expected but PostgreSQL reports a wrong `session_user` or database, independently for control and NEWS connections. Added profile revision, activation revision, state and source-set changes during the cross-database snapshot; every case must return unavailable metrics. Exact Python 0.15.28 probe suite: 23 passed, 1 Windows symlink skip; Ruff passed. Disposable PostgreSQL proof is still required.

## 1.0.630 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to commit `1bf2d05eefe93c5ed643f97fc943e2de36f16eba` after adding the NEWS/control-plane D12 metrics roles; historical component hashes remain unchanged. Independent matrix verification checked 303 files (264 release checkout + 39 package bundle), with 169 final overrides, exact source bundle SHA, and package 0.15.28. Exact Python 0.15.28 `profiles + deployment/e8`: 1,270 passed, 35 skipped, 1 existing Starlette/httpx warning; targeted D12 subset 95 passed, 10 skipped; Ruff and `git diff --check` passed. PostgreSQL DSN integration and Docker/VM acceptance remain outstanding.

## 1.0.629 — 2026-11-29, Europe/Moscow

- Updated the generated control-plane role-provision Compose regression to require the new per-instance metrics DSN, and closed review coverage for effective schema/database `CREATE` privileges on both metrics roles. Exact Python 0.15.28 targeted set: 95 passed, 10 skipped; role-Compose tests 6 passed; Ruff passed. Full suite requires refreshing the pinned source matrix to this branch revision before it can pass its exact-source assertion. PostgreSQL, Docker and VM acceptance remain unverified.

## 1.0.628 — 2026-11-29, Europe/Moscow

- NEWS and control-plane D12 metrics-role audits now reject effective `CREATE` on their scoped schema or database, including privileges inherited from `PUBLIC`; NEWS synthetic regressions cover schema and database grants, and the PostgreSQL role acceptance asserts both are false. Exact Python 0.15.28: focused NEWS/control/E8 subset 95 passed, 10 skipped; NEWS schema subset 9 passed; Ruff passed. Full `profiles + deployment/e8` remains incomplete due to a stale source hash in the legacy collector fixture (`test_validate_profiles.py` changed in the worktree); PostgreSQL DSN-dependent checks and VM113/Docker acceptance remain outstanding. No database, Docker, VM, or live system was used.

## 1.0.627 — 2026-11-29, Europe/Moscow

- Добавлен локальный D12 application-metrics envelope adapter v2: строгая scope-привязка probe, stdout 256 KiB, reduced child environment, завершение process group при timeout/overflow где поддерживается, окно наблюдения с эксклюзивным lock в общем защищённом `--lock-dir`, durable completion marker и сохранение in-progress marker после прерывания; JSON Schema проверяет согласованность state/coverage и required metrics профиля. Документация фиксирует, что адаптер не обеспечивает sandbox/read-only collector, keyed source token и независимую проверку backup/restore; receipt SHA не proof и D12 не закрыт. Exact Python 0.15.28: 41 focused tests; полный `profiles + E8` 1,244 passed, 33 skipped, 1 warning; Ruff/py_compile/diff check passed. Только локальные синтетические проверки; VM/Docker/live systems не использовались.
## 1.0.626 — 2026-11-29, Europe/Moscow

- E5 launcher теперь принимает только точный Compose `x-planner` anchor и проверяет, что normalized secret names остаются привязаны к instance/role. Добавлен реальный daemonless `docker compose config --format json` regression для S19/S20; он обнаружил расхождения нормализованного YAML, устранённые строгими allowlist-проверками. Exact Python 0.15.28: 57 passed, 1 Windows ACL skip; Ruff passed. Compose v5.5.1 redacted normalized-model SHA-256 `fdd2eb01f7fde308fcdde6242922a47ebf385c034ed47de2aa20ca64358385cb`; команды ограничены `version`/`config`, Docker daemon, jobs, VM113/VM112, рабочие серверы не задействованы.

## 1.0.625 — 2026-11-29, Europe/Moscow

- Исправлены два P2 S19/S20 worker: активный claim теперь валидируется по закреплённой schema и hash, до asset pins подтверждаются task/resource/job/operation/input/epoch/worker bindings; `activating` повторно запрашивается тем же request ID и ограниченно завершается ошибкой без побочных эффектов. Добавлены synthetic crash/replay и negative binding regressions. Exact Python 0.15.28: focused 33 passed; `profiles + E8` 1,203 passed, 33 skipped, 1 existing warning; Ruff/py_compile passed. Docker/VM113 не использовались, рабочие серверы и VM112 не менялись.

## 1.0.624 — 2026-11-29, Europe/Moscow

- D10 registry now validates the exact S19/S20 role, command, named per-instance journal volume, `/var/lib/recipe-role` mount and unique `recipes.role-evidence` source record using the Compose YAML; mutation tests reject swap/shared/host-bind/extra/external mounts, duplicate class/location, and registry reference/scope drift. E5 documentation regression now checks the guarded `--no-deps` wrapper. PyYAML 6.0.3 added to dev dependency lock/extra for source YAML tests; CODE_CHECKS.md reflects the install path. Exact Python 0.15.28 `profiles + E8`: 1,170 passed, 33 skipped, 1 warning. Runtime/Docker/VM113/VM112 unchanged.

## 1.0.623 — 2026-11-29, Europe/Moscow

- Закрыт P2 по TOCTOU секретов на Windows: ACL проверяется также по всей цепочке родительских папок до корня тома, включая владельца и generic write/create/delete/ACL rights. Добавлены synthetic PowerShell→parser проверки, parent ACL regressions для обычных и generic write прав, отказ обоих role secrets и полный argv проверки network guard. Exact Python 0.15.28 E5: 62 passed, 1 skipped; Ruff, py_compile, diff check прошли. Текущий локальный `data` имеет Modify ACE для Authenticated Users и поэтому fail-closed отклоняется; права файлов/папок не менялись, Docker/VM113 не запускались.

## 1.0.622 — 2026-11-29, Europe/Moscow

- E5 launcher теперь проверяет Windows ACL env/secret файлов (owner + SYSTEM + Administrators only), а документация согласована с фактическим `EDITORIAL_BASE` tag и read-only сверкой его ID. Исправлен тест исключения/таймаута, теперь он подтверждает остановку после вызова network guard. Exact Python 0.15.28 E5: 52 passed, 1 skipped; Ruff, py_compile и diff check прошли. Синтетические локальные проверки, без Docker/VM113/реальных отправок.

## 1.0.621 — 2026-11-29, Europe/Moscow

- Ужесточён host-side S19/S20 launcher: pinned Compose/Dockerfile hashes, точный build context, отдельный persistent journal и token secret каждой роли, запрет privileged/network_mode/extra mounts, точная команда без entrypoint. Расширены негативные проверки ошибок config, guard и launch. 0.15.28 E5 suite: 41 passed; Ruff/py_compile/diff check пройдены; runtime-приёмка не проводилась.
## 1.0.620 — 2026-11-29, Europe/Moscow

- E5 S19/S20 получили обязательную host-side запускную обвязку с fail-closed Compose/network/API preflight; прямой Compose запуск больше не документируется как поддерживаемый путь. Сверяются pinned 0.15.28 role image, digest base image, instance network, exact command и уникальные healthy API peers. Exact 0.15.28 E5: 21 passed; Ruff/py_compile прошли. VM113 acceptance остаётся после D12.
## 1.0.619 — 2026-11-29, Europe/Moscow

- Добавлены E8 regression cases для runtime missing ratio, отрицательных schema значений/типов, точной threshold boundary и CLI с отсутствующим только ratio floor. Exact 0.15.28: focused 49 passed; `profiles + E8` 1,161 passed, 33 skipped, 1 warning. Это локальные проверки; VM113/Docker/PostgreSQL/D12 acceptance остаются открыты.
## 1.0.618 — 2026-11-29, Europe/Moscow

- Guest uptime fraction теперь входит в обязательное signed measurement evidence `storage-policy-v2`; схема и runtime validator отклоняют отсутствие или неверный тип/диапазон. Добавлена регрессия схемы и синхронизированы prompt, storage governance, E8 README, TECHNICAL_SPEC и reuse manifest. Python 0.15.28: focused 42 passed; `profiles + E8` 1,154 passed, 33 skipped, 1 warning; Ruff, py_compile, git diff check прошли. Локальная проверка не утверждает production thresholds и не закрывает D12/runtime acceptance.
## 1.0.617 — 2026-11-29, Europe/Moscow

- D12 capacity pass теперь требует отдельный caller-supplied минимум guest uptime / UTC wall-time ratio, предотвращающий ложный pass при приостановленном guest clock. Без ratio результат fail-closed `not_assessed`; CLI не аутентифицирует пороги, их необходимо независимо сверить с подписанной approved policy. exact 0.15.28: verifier 20 passed, полный `profiles + E8` — 1,147 passed, 33 skipped, 1 warning; Ruff и py_compile прошли. Snapshot текущего журнала: ratio 0.999927065, но без утверждённых порогов D12 не принят. Обновлены IMPLEMENTATION_PROMPT, TECHNICAL_SPEC и E8 README.

## 1.0.616 — 2026-11-29, Europe/Moscow

- Добавлена отрицательная проверка минимального D12 wall-time; она не даёт принять окно короче requested span. Exact 0.15.28 regression: E8 verifier 16 passed; полный `profiles + E8` — 1,143 passed, 33 skipped, 1 warning. TECHNICAL_SPEC и E8 README отражают новый результат; это локальная регрессия, не D12/runtime acceptance.

## 1.0.615 — 2026-11-29, Europe/Moscow

- После исправления D12 wall-time verifier повторно пройдены полный `profiles + E8` набор exact 0.15.28 (1,142 passed, 33 skipped, 1 warning), E8 verifier (15 passed), Ruff и py_compile. Обновлены E8 README и TECHNICAL_SPEC. Live journal snapshot остаётся с caller thresholds отсутствующими: `capacity_sample_gate_status=not_assessed`, `full_d12_acceptance=false`; VM113 не изменялась.

## 1.0.614 — 2026-11-29, Europe/Moscow

- Исправлен D12 summary verifier: требование минимальной длительности применяется к UTC wall-time окну, guest uptime по-прежнему сверяется по каждой непрерывной паре и используется в производных скоростях. Добавлен drift regression. Точный Python 0.15.28 E8 verifier: 15 passed; текущий D12 log snapshot дал window_complete=true (862 samples, wall 103,321.572 s, guest 103,314.035 s), но без утверждённых floors `capacity_sample_gate_status=not_assessed`, `full_d12_acceptance=false`. Обновлены IMPLEMENTATION_PROMPT, TECHNICAL_SPEC и E8 README; live observer не трогался.

## 1.0.613 — 2026-11-29, Europe/Moscow

- Повторно выполнен штатный E2 offline runner: подтверждены точный wheel SHA/версия 0.15.28, 205 package-file bytes и два recovery fixture pins; suite: 80 passed, 3 skipped без `TEST_DATABASE_URL` и выделенного PostgreSQL/Docker fixture, 1 warning. Дополнен E2 README, границы evidence: DB/Docker/VM113/model runtime не подтверждены.

## 1.0.612 — 2026-11-29, Europe/Moscow

- Full local `profiles` + `deployment/e8` regression completed in the pinned 0.15.28 environment: 1,141 passed, 33 skipped, one Starlette/httpx deprecation warning. Skips require separate PostgreSQL DSNs/service fixtures or Windows symlink capability. E3 migration runner separately: 19 passed, 2 symlink cases skipped. This is offline/mock evidence only; no model, Docker, VM113, external destination, or working server was run.

## 1.0.611 — 2026-11-29, Europe/Moscow

- Добавлены E3 отказные тесты для symlink target identity до подключения и symlink-перехода nested adapter за пределы receipt-bound bundle. Exact 0.15.28: migration runner 19 passed, 2 skipped из-за запрета symlink в Windows-среде; Ruff/py_compile прошли. Symlink ветви остаются непроверенными локально до Linux запуска; runtime acceptance не заявляется.

## 1.0.610 — 2026-11-29, Europe/Moscow

- Повторно пройдены offline NEWS RU языковой шлюз/подготовка (42 теста) и опрос источников/claims/pipeline (99 тестов) закреплённым 0.15.28; E3 migration runner suite — 19 passed. Ревьюер не нашёл P1/P2 в новой проверке database-name mismatch. Эти тесты не подтверждают VM113/Docker/сквозную production acceptance; D12 и рабочие системы не затронуты.

## 1.0.609 — 2026-11-29, Europe/Moscow

- Added a regression case proving the Postiz disposable migration runner rejects a DSN/live database-name mismatch before any DDL, complementing endpoint and OID mismatch coverage. Exact 0.15.28 checks: runner tests 19 passed, Ruff, py_compile and diff-check passed. This is local synthetic test code only, with no database, Docker, VM113, VM112, production server, or send activity.

## 1.0.607 — 2026-11-29, Europe/Moscow

- Re-tested the fresh receipt-bound `fbeb643` Postiz 2.26.0 bundle against isolated local PostgreSQL 17.6 synthetic data: two packaged re-runs verified all five indexes and preserved the marker row. Receipts explicitly remain operator-attested only, not cryptographically verified, and `production_eligible=false`. Exact 0.15.28: 22 runner/package tests, E3 suites 148, reuse-matrix 4, Ruff/py_compile/diff-check passed. No restored Postiz DB, Docker, VM113, VM112, working-server changes or sends.

## 1.0.606 — 2026-11-29, Europe/Moscow

- E3 migration receipts now distinguish operator attestation from cryptographic verification: runner requires a separately supplied provisioning receipt and checks its SHA-256 against target identity; output states `operator_attested_only=true` and `disposable_target_cryptographically_verified=false`. Added negative/fault-injection cases for identity/hash/endpoint, unsafe schema, connection/readback, archive tampering and interrupted concurrent index. Exact 0.15.28: 22 runner/package tests, Postiz suites 148 passed, reuse-matrix 4 passed; Ruff, py_compile and diff-check passed. Fresh packaged native-PG retest pending; no VM113/VM112/server changes or sends.

## 1.0.605 — 2026-11-29, Europe/Moscow

- Recorded exact Postiz 2.26.0 receipt-bound bundle pins and local native PostgreSQL 17.6 test: one initial synthetic apply plus two idempotent packaged re-runs; five indexes verified and marker row preserved. Updated E3 README, spec, prompt and reuse docs. Exact 0.15.28 helper tests 11 passed, Postiz suites 148 passed, reuse-matrix tests 4 passed, Ruff/py_compile/diff-check passed. No restored Postiz DB, Docker, VM113 or production acceptance; D12/VM112 unchanged.

## 1.0.604 — 2026-11-29, Europe/Moscow

- Corrected pre-existing index comparison to match PostgreSQL `quote_ident` output (mixed-case names quoted, lowercase names unquoted). The mismatch was discovered on the second real run against the isolated local PostgreSQL fixture; index definitions and synthetic row remain intact. Re-run awaits a fresh package containing this fix. No VM/server changes or sends.

## 1.0.603 — 2026-11-29, Europe/Moscow

- Normalized PostgreSQL `inet_server_addr()` with `host()` for the exact disposable target identity comparison; the issue was found before DDL during isolated integration setup. Checks: 11 synthetic runner/package tests, Ruff, py_compile and diff-check. Native PostgreSQL rerun awaits a fresh transfer package. VM113/D12, VM112 and working services untouched.

## 1.0.602 — 2026-11-29, Europe/Moscow

- Fixed the Postiz migration runner's Psycopg 3 cursor usage and SQL hash/read TOCTOU; added an explicit disposable-target identity matched against live address/port/database OID, plus a pinned identity schema in the receipt-bound package. Checks: 11 synthetic tests, Ruff, py_compile, Postiz E3 candidate suites 148/148, diff-check. Native PG rerun is pending a fresh committed package. VM113/D12, VM112 and working servers were untouched; no sends.

## 1.0.601 — 2026-11-29, Europe/Moscow

- Added a receipt-bound Postiz 2.26.0 additive migration runner for a separate disposable DB. It verifies bundle/adapter pins, rejects production DB names and conflicting columns/indexes, runs `CREATE INDEX CONCURRENTLY` in autocommit, and verifies catalog read-back. The E3 transfer package includes the runner and receipt JSON schema. Checks: 10 synthetic tests, Ruff and py_compile; native PostgreSQL/VM113 remain pending. D12 and servers were untouched.

## 1.0.600 — 2026-11-29, Europe/Moscow

- Refreshed the A06–A13 traceability tested code baseline to `1c1e2a1` and exact 0.15.28 results (1141/33/1); matrix/reuse tests: 28 passed. Preserved the prior `bf30dac` source cut byte-for-byte in a history file (SHA-256 `c2c5b2ed7290465d0a6293f2bd412566a5b5d74891b233f4cb5044b894f468b8`) and marked E2 evidence as its own historical snapshot. No PostgreSQL/Docker/VM113 runtime acceptance changed.

## 1.0.599 — 2026-11-29, Europe/Moscow

- Fixed the NEWS RU runtime ACL P1: the runtime role receives SELECT on immutable per-instance claim events for receipt idempotency; the privilege audit allows only SELECT plus existing column-scoped INSERT, and denies event UPDATE/DELETE. Added a synthetic failure-after-first-receipt test proving the second model failure is fenced and inference is not replayed. Exact 0.15.28: focused 24 passed; full synthetic `profiles + deployment/e8` 1141 passed, 33 skipped, 1 existing warning; Ruff, py_compile and diff-check passed. PostgreSQL runtime remains unverified. No VM/server changes or sends.

## 1.0.598 — 2026-11-29, Europe/Moscow

- P2 hardening for NEWS RU: each native language receipt is committed as an immutable claim event before the next model operation and before Hub ingestion; exact v6→v7 NEWS schema migration admits the new event type. Pinned 0.15.28 tests: NEWS subset 233 passed/7 skipped; full `profiles + deployment/e8` 1139 passed/33 skipped/1 existing warning; Ruff and py_compile passed. PostgreSQL runtime, Docker, VM113 and external delivery were not run.

## 1.0.597 — 2026-11-29, Europe/Moscow

- Re-ran the complete pinned 0.15.28 synthetic `profiles + deployment/e8` regression after E5 planner network hardening: 1135 passed, 33 skipped, 1 existing Starlette/httpx deprecation warning. PostgreSQL/service fixtures and Windows symlink support account for skips; Docker daemon and PostgreSQL are unavailable locally, so no runtime/VM113 acceptance is claimed.

## 1.0.596 — 2026-11-29, Europe/Moscow

- Hardened S19/S20 network scoping: deterministic per-instance network and a host-side fail-closed guard for internal bridge labels and unique healthy API aliases; corrected planner journal scope to per_instance. Exact 0.15.28 validation: 19 network/compose/registry tests and 72 related API/recipe tests passed; Ruff and Compose config checks passed. No Docker runtime or server deployment.

## 1.0.595 — 2026-11-29, Europe/Moscow

- Planning runbook and its regression now explicitly use docker compose run --build --rm so the local exact-version image exists under the no-pull policy. Validation follows; no Docker runtime.

## 1.0.594 — 2026-11-29, Europe/Moscow

- D10 registry revision advanced to 3 for the S19/S20 source-level Compose journal binding. Exact local contract tests, Ruff and Compose config validation are included; no native Docker runtime or VM113 acceptance.

## 1.0.593 — 2026-11-29, Europe/Moscow

- Added one-shot S19/S20 recipe planning Compose overlay with the exact 0.15.28 role image, separate token secrets and per-instance journal volumes; Dockerfile now includes the CLI module. Exact local contract suite: 10 passed. No Docker daemon or VM113 runtime.

## 1.0.592 — 2026-11-29, Europe/Moscow

- Bumped D10 source-derived registry revision to 2 for the SQLite journal inventory additions; partial and synthetic-only constraints remain. Exact 0.15.28 registry suite: 8 passed; Ruff and `git diff --check` passed.

## 1.0.591 — 2026-11-29, Europe/Moscow

- Added source-verified planner claims table with unresolved storage placement; the missing production Compose volume remains an explicit blocking gap. Exact 0.15.28 registry suite: 8 passed; Ruff passed.

## 1.0.590 — 2026-11-29, Europe/Moscow

- Added source-derived SQLite journals for recipe model roles and an explicit production-blocking gap for the caller-path planning worker journal without a Compose mount. Exact 0.15.28 registry tests: 8 passed; Ruff passed. Whitespace corrected before final diff check; no deployment.

## 1.0.589 — 2026-11-29, Europe/Moscow

- D10 registry now includes source-verified recipe worker `claim`, `heartbeat` and S02 relay `sent` SQLite tables with dedicated journal mounts; added regression assertion and documented unresolved host/project-volume identity. Focused exact 0.15.28 validation: 8 passed; Ruff and `git diff --check` passed. No VM, Docker runtime or live DB touched.

## 1.0.588 — 2026-11-29, Europe/Moscow

- Добавлен D12 JSONL capacity-window verifier с пересчётом interval metrics, проверкой count/UTC/boot/device continuity, minima/p95/peaks и отчетом с unkeyed input hash/caller-supplied thresholds. Capacity status не проходит без полного RAM/volume-bytes/inode threshold set; отчет явно не принимает full D12. Exact 0.15.28: 14 verifier tests, 25 combined observer/verifier tests и полный `profiles + E8` regression 1,132 passed/33 skipped/1 warning; Ruff passed. Текущий soak не использовался verifier-ом и не менялся.

## 1.0.587 — 2026-11-29, Europe/Moscow

- Добавлен `scripts/check-e2-local.ps1`: закрепляет SHA wheel 0.15.28, metadata/import version, байты 205 package files и hashes recovery fixtures; очищает DSN/Docker-control переменные только на время запуска и выполняет E2 tests с штатным fixture plugin. End-to-end запуск: 80 passed, 3 PostgreSQL-bound skipped, 1 warning; фиктивные environment values восстановлены после процесса. VM113 и Docker daemon не использовались.

## 1.0.586 — 2026-11-29, Europe/Moscow

- E2 focused recovery/supervisor/API-proxy/llama verifier suite собран с pinned source snapshot и `conftest` 0.15.28: 33 passed, 3 PostgreSQL-bound tests skipped без `TEST_DATABASE_URL`. Фикстуры побайтно совпали с extracted 0.15.28 snapshot. Это local-only; Docker runtime, DB-bound recovery и VM113 не проверялись.

## 1.0.585 — 2026-11-29, Europe/Moscow

- Исправлена область E3 local regression evidence: действующие Postiz 2.26.0 production-build/startup/editorial suite — 148 passed. Более широкий root-level набор включал retired mocked CAS/provider/schedule image harnesses и два setup error, поэтому 192 не принимается как E3 current-candidate итог. Старый runtime/image не запускался; Docker build и VM113 acceptance не пройдены.

## 1.0.584 — 2026-11-29, Europe/Moscow

- Зафиксирована локальная подготовка receipt-bound Postiz 2.26.0 bundle из HEAD 5acc572: 25,127,504 байта, архивный SHA-256 e1a641cba1d3e5b736c24657a117ba8f40c216ee3c13264e1b56088bd2993c83 и receipt SHA-256 5b94f58b72cdf160c2f627e87f5076ae8151e9c6ed2d188da26531360aefd28a. Содержимое и 26 pins сверены; package tests 4 passed, builder tests 26 passed, bundled --check подтвердил source pins. Docker, VM113 и runtime не запускались; D12 продолжается.

## 1.0.583 — 2026-11-29, Europe/Moscow

- Добавлена проверка возрастов capacity sample, verified backup и restore test при построении retention proposal. Отсутствующее, некорректное или просроченное значение закрывает путь, независимо от caller-supplied gate boolean. Exact 0.15.28: C05 fixture + storage governance — 49 passed; Ruff и py_compile passed. Это локальная проверка, без live DB/CAS и purge.

## 1.0.582 — 2026-11-29, Europe/Moscow

- Добавлен offline `preflight_retention_review_proposal`: проверка digest и пересборка review proposal по caller-supplied текущим снимкам; изменённый pin/hold и row revision закрывают путь. Это не live DB read, lock/CAS или разрешение на purge. E8 synthetic C05 fixture: 12 passed, Ruff passed на exact 0.15.28. Production retention остаётся открытым.

## 1.0.581 — 2026-11-29, Europe/Moscow

- Storage governance test matrix расширена отдельным расчётом byte/inode hard floor для temporary, restore, log и backup-build reserves; проверки проходят ровно на пороге и блокируют новое тяжёлое действие. Governance: 37 passed; focused D10: 72 passed; полный `profiles + E8`: 1118 passed, 33 skipped, 1 warning на 0.15.28. Live capacity acceptance остаётся открыта.

## 1.0.580 — 2026-11-29, Europe/Moscow

- C05 fault-injection покрывает прерывания после начала import, после durable chunk write и на independent archive read-back. Replay закреплённого operation ID завершает тот же архив без дубля и сохраняет исходный asset; 12 E8 fixture tests, 64 D10 focused и 1110 full `profiles + E8` passed на 0.15.28. Внешний store, Docker runtime и VM не использовались.

## 1.0.579 — 2026-11-29, Europe/Moscow

- Добавлены schema и одноэлементный `retention-review-proposal-v1`: archive candidate, C05 proof, policy-bound storage report того же instance и expected row revision связаны hashes. У unkeyed C05 proof явно указан статус caller-supplied/unauthenticated. CLI выдаёт только review artifact с `apply_allowed=false`; записи в DB/C05/файлы и будущий apply отсутствуют. Применение требует live reread, lock/CAS и штатный authorizer. Focused набор: 61 passed; полный `profiles + E8` на exact 0.15.28: 1107 passed, 33 skipped, 1 warning. Runtime acceptance не заявляется.

## 1.0.578 — 2026-11-29, Europe/Moscow

- Исправлена строка A10: добавлен ограниченный исторический synthetic finance browser/API read-back на Postiz 2.25.1 с явной пометкой test-only и открытыми full E6/current-image/provider/license/PostgreSQL gates. Матрица ссылается на точный runtime отчет; новая runtime-приёмка не заявляется.

## 1.0.577 — 2026-11-29, Europe/Moscow

- E1 wheel gate ограничен fail-closed allowlist Dockerfile и одной точной `RUN`-цепочкой, чтобы блокировать скрытые источники через дополнительные инструкции, BuildKit mounts, parser directives и альтернативный pip install. `test_wheel_pin.py`: 7 passed в exact 0.15.28; runtime image не собирался.

## 1.0.576 — 2026-11-29, Europe/Moscow

- E1 wheel pin regression расширен проверкой, что Dockerfile не копирует/устанавливает legacy корневой source, включая `ADD`/lowercase `copy` обходы. 4 теста прошли в exact 0.15.28 venv, wheel SHA совпал с утверждённым pin; статический поиск active Docker/Compose не нашёл старых 0.15.x build pins. Сборка image/runtime не выполнялась.

## 1.0.575 — 2026-11-29, Europe/Moscow

- Добавлена матрица трассировки критериев A06–A13 к локальным тестам, отдельным VM113/runtime evidence и оставшимся gates. Все 32 упомянутых Python test modules существуют; `git diff --check` прошёл. Матрица подчёркивает различие synthetic checks и полной production acceptance.

## 1.0.574 — 2026-11-29, Europe/Moscow

- В exact 0.15.28 isolated venv полный `profiles` + `deployment/e8` suite: 1102 passed, 33 skipped, 1 warning. Skips относятся к отсутствующим disposable PostgreSQL/service fixtures и Windows symlink capability; runtime, модели, Docker, VM113 и реальные отправки не запускались.

## 1.0.573 — 2026-11-29, Europe/Moscow

- В exact 0.15.28 isolated venv пройдено 119 NEWS RU language/prepare/model-editor/OpenCode/fixture tests. Это mock/synthetic regression, не inference или VM acceptance; Docker и внешние назначения не запускались, D12 продолжает удерживать A25 runtime.

## 1.0.572 — 2026-11-29, Europe/Moscow

- Добавлен transfer bundle builder для тестовой E3-проверки Postiz 2.26.0 на VM113 после D12. Пакет включает только закреплённый upstream checkout и committed adapter allowlist/Dockerfile, связывает archive SHA/size receipt с READY marker, отказывает для существующего пути и symlink/junction компонентов. Четыре offline unit-теста, `py_compile`, Ruff, pinned builder `--check`, digest/traversal, collision и junction probes прошли. Runtime eligibility остаётся false; Docker/VM113 не запускались, реальные отправки отсутствуют.

## 1.0.571 — 2026-11-29, Europe/Moscow

- PGlite/PostgreSQL-WASM 19.0 успешно исполнил Postiz 2.26 additive migration на синтетических таблицах, verifier и повтор; строки сохранились, неверная timezone-колонка и одноимённый неверный индекс отклонены. Native PostgreSQL, Docker и VM113 не использовались; E3 acceptance остаётся открытой.

## 1.0.570 — 2026-11-29, Europe/Moscow

- Усилен verifier Postiz migration: канонический B-tree key clause, valid/ready, без INCLUDE и отличающихся operator class/collation/order; independent static review пройден. SQL не применялся, PostgreSQL runtime и failure-retry поведение не проверены.

## 1.0.569 — 2026-11-29, Europe/Moscow

- Добавлен отдельный E3 migration bundle для поля timezone и пяти новых индексов Postiz 2.26.0 с concurrent, idempotent DDL и post-migration catalog verification. Сверка точного DDL с Prisma 6.5.0 diff прошла; проверка на disposable PostgreSQL, Docker и VM113 ещё не выполнялась.

## 1.0.568 — 2026-11-29, Europe/Moscow

- Зафиксирован runtime blocker Postiz 2.26.0: schema добавляет timezoneName и пять индексов, но release diff не содержит миграции; обновлены E3 runbook, ТЗ и промпт с требованием управляемого upgrade на disposable DB. Ручной token-encryption workflow исключён из E3 старта. Источник проверен статическим Git diff; runtime не запускался.

## 1.0.567 — 2026-11-29, Europe/Moscow

- Усилен E3 provenance gate: Postiz 2.26.0 test-only image нельзя собирать без обязательного `--source-root`; точный upstream commit и dashboard allowlist проверяются до Docker. Добавлен отказной тест; scoped E3 suite — 148 passed. Обновлены implementation prompt и E3 runbook; runtime и image не запускались.

## 1.0.566 — 2026-11-29, Europe/Moscow

- После выявления актуального upstream v2.26.0 переведён active Postiz candidate на официальный linux/amd64 digest, закреплены release commit и 12 source pins, включая allowlist `/integrations/function`; адаптированы 2.26 self-hosted fonts и backend main parser patch. Проверено exact source root; 11 UI/API файлов применены и TypeScript 5.5.4 transpiled на isolated source fixture; 147 Node acceptance tests passed. Image не построен, VM113/Docker runtime не менялся. Историческая 2.25.1 acceptance не переносится; prisma indexes/token-encryption workflow требуют отдельного review.

## 1.0.565 — 2026-11-29, Europe/Moscow

- Синхронизированы README и implementation prompt с E3 security hold Postiz 2.25.1: явно указано, что builder-only ограничения не защищают от ручного retag/direct Compose, production требует security-fixed pin, immutable identity manifest и повторную E3-приёмку. Исправлена неточная формулировка о затронутой версии. На pinned 0.15.28 локально прошли NEWS tests (226 passed, 7 PostgreSQL skips) и полный E2 source suite (80 passed, 3 PostgreSQL skips, 1 existing warning); Docker и VM113 не запускались.

## 1.0.564 — 2026-11-29, Europe/Moscow

- Postiz 2.25.1 сохранён только как E3 test pin после подтверждения трёх critical CVE. Build CLI теперь fail-closed для обычной сборки; разрешённая synthetic-сборка ограничена loopback и `-test-only`, а image labels отражают уязвимый статус. Проверен diff 2.25.1→2.25.3 (162 paths, 7 adapter-pin overlaps) и 24 builder tests. Runtime и VM113 не затрагивались.

## 1.0.563 — 2026-11-29, Europe/Moscow

- E3 source provenance подтверждён для Postiz v2.25.1 commit `91c91f633a0175fb3914dba64c932928c514b72a`; source gate проверяет exact HEAD и 11 hashes, неподходящий checkout fail-closed. Изолированный `--check` и targeted 145 Node tests прошли; image/runtime acceptance не заявляется. Два отдельные тестовых harness из широкого glob требуют готовых `/app` outputs/EDITORIAL_TOOLING и в этом checkout не запускаются. Production security disposition по более поздним upstream fixes остаётся открытым.

## 1.0.562 — 2026-11-29, Europe/Moscow

- E3 Postiz build provenance теперь закрепляет upstream commit и отклоняет чужой source-root до сборки. Official v2.25.1 checkout совпал по 11 SHA pins; `--check --source-root` прошёл, image не собран. Scoped Node suite: 145 passed. Описан release security hold перед production. VM113 runtime не запускался.

## 1.0.562 — 2026-11-29, Europe/Moscow

- E3 Postiz source manifest фиксирует upstream 2.25.1 commit; перед сборкой source-root обязан совпасть по Git HEAD и 11 проверяемым исходникам. Проверен официальный commit и `build-production-image.cjs --check --source-root`; 23 builder-теста прошли. Image/runtime acceptance отсутствует. Зафиксировано, что production ждёт security disposition по текущей upstream-рекомендации обновления.

## 1.0.561 — 2026-11-28, Europe/Moscow

- Machine reuse manifest фиксирует активный recipes-v1 1.3.2 и сохраняет 1.3.1
  отдельно. Archive описан точно: 75 файлов сверены с Git, `.gitattributes` добавлен
  как архивные метаданные. E5 build/smoke tags приведены к 1.3.2. JSON и shell syntax
  проверены; полный profiles + E8 набор: 1102 passed, 33 skipped, 1 warning. Bash syntax прошёл; runtime не запускался.

## 1.0.560 — 2026-11-28, Europe/Moscow

- Контракт `recipes-v1` обновлён до 1.3.2 для reason-coded storage admission 429
  до consume; прежняя 1.3.1 целиком заархивирована и проверена по байтам.
  `check_package.py` прошёл; focused S03/S06/S22/S23/transport — 66 passed,
  1 warning. Docker, PostgreSQL, VM113 не проверялись; контракт branch-only.

## 1.0.559 — 2026-11-28, Europe/Moscow

- Уточнена диагностика D11: capacity/sample/service allowlist возвращает
  `policy/wait`, структурные/config/signature/scope/unknown ошибки —
  `dependency/operator`; bounded reason code сохраняется через S03→S23→S22.
  Focused: 102 passed, 2 skipped; profiles + E8: 1100 passed, 33 skipped, 1
  warning. Runtime acceptance не выполнялась.

## 1.0.557 — 2026-11-28, Europe/Moscow

- Расширена D11 S03 regression: отдельно покрыты оба адресата MAX/Telegram,
  отсутствие storage admission для model-step и consumed replay без повторной
  оценки. Exact 0.15.28 focused — 99 passed, 2 skipped; полный profiles + E8 —
  1097 passed, 33 skipped, 1 warning. Пропуски связаны с отсутствующими disposable
  PostgreSQL/service fixtures и Windows symlink support. Runtime не запускался.

## 1.0.556 — 2026-11-28, Europe/Moscow

- Сверена D11 S03 запись в ТЗ с фактической проверкой: синтетический
  `docker compose config --quiet` прошёл, контейнеры не запускались. Перенос в
  runtime/PostgreSQL/VM113 и production-policy остаются незакрытыми.

## 1.0.555 — 2026-11-28, Europe/Moscow

- Дополнено evidence D11 S03: review не выявил блокеров; `docker compose config --quiet`
  прошёл с синтетическими переменными и без запуска контейнеров. Причины отказа
  storage admission пока нормализуются до общего кода; runtime DB/VM не проверены.

## 1.0.554 — 2026-11-28, Europe/Moscow

- D11 `new_send` теперь используется общей политикой хранения и fail-closed
  адаптером. S03 повторно вычисляет gate перед consume prepared MAX/Telegram
  `publish_send` permit, добавляет разрешённую bounded receipt в immutable C03
  consume event до transport callback. Blocked оставляет effect prepared; S22/S23
  передают известный 429 policy result без retry.
- Compose state-store требует scoped signed policy/snapshot inputs и два trusted
  public keys; Dockerfile включает evaluator. Runtime migration не нужна: C03 event
  уже хранит неизменяемый JSONB request. Синхронизированы prompt, agent, storage
  runbooks и техническое задание; версия приложения остаётся 0.15.28.
- Локально exact 0.15.28: focused S03/S22/S23/storage tests — **96 passed, 2
  skipped, 1 existing warning**. Docker/PostgreSQL/VM113 не запускались; production
  policy не утверждена, D12 окно не тронуто, реальные отправки отсутствуют.

## 1.0.553 — 2026-11-28, Europe/Moscow

- E3 browser probe дополнен fail-closed WebSocket guard: блокируются все
  WebSocket попытки, redacted receipt хранит только схему и host, а попытка
  делает acceptance неуспешной. Добавлены тесты закрытия соединения и редактирования
  query/userinfo.
- Уточнена классификация login timeout: отдельно видны page/form timeout,
  незафиксированный/отклонённый запрос и timeout ответа. Содержимое credentials
  не читается для диагностики.
- Проверено локально на проектной среде 0.15.28: `test_browser_probe.py` —
  **35 passed**. VM113, Docker и браузер не запускались; причина прежнего live
  timeout не установлена, E3 UI acceptance остаётся открытым.

## 1.0.552 — 2026-11-28, Europe/Moscow

- Finance D11: новый historical batch проходит `new_collection` admission перед
  фактами. Exact replay сверяется с неизменяемым `ingest_batches` receipt ledger;
  receipt/digest/counts записываются атомарно с facts. Потеря ACK не запускает
  автоматический повтор, возвращает `FINANCE_COMMIT_UNKNOWN`.
- Schema v4 сохраняет старые факты и допускает только exact известную migration
  v3→v4; RLS/ACL/immutable trigger распространены на ledger. Writer Compose
  использует required signed read-only inputs; preview/schema миграция не получает
  admission-секреты. Source-derived registry, prompt, agent, спецификация, FINANCE
  runbook и CHANGELOG обновлены. Версия приложения остаётся 0.15.28.
- Фокусные synthetic tests: **35 passed, 1 skipped**; полный pinned-0.15.28 набор
  `profiles + deployment/e8`: **1087 passed, 33 skipped, 1 existing warning**.
  Реальный PostgreSQL migration/RLS, Docker и VM113 не проверялись. Finance policy
  не утверждена; котировки и публикации не запрашивались/не отправлялись.

## 1.0.551 — 2026-11-28, Europe/Moscow

- D11 Recipe claims подключены к S04 storage admission до фиксации новой
  claim-request и C03 bind. Блокировка оставляет работу в accepted; долговечный
  bounded receipt возвращается при replay, а warning допускает один активный
  Recipe job на instance.
- Recipe `job-api` Compose закрепляет `required`, policy pin, signed read-only
  inputs и отдельные trusted public keys; `claim_request` получает совместимую
  nullable receipt колонку. Добавлены локальные тесты blocked/warning/replay и
  синхронизированы требования D11 в prompt, agent, S04 и runbook.
- Code review выявил и помог закрыть P2: новый S04 claim отклоняется при unset/
  disabled mode, даже если Compose env отсутствует.
- Проверено pinned 0.15.28: `test_job_api_service.py` — **7 passed**; полный
  `profiles + deployment/e8` — **1080 passed, 33 skipped, 1 existing warning**.
  Runtime PostgreSQL migration, Docker и VM113 не запускались; D12 окно
  сохранено. Production policy не утверждена, finance admission остаётся открытым.
  Рабочие серверы не менялись, VM112 выключена, реальных отправок нет.

## 1.0.550 — 2026-11-28, Europe/Moscow

- D11 Trend Media: production Compose для image и video generation требует runtime
  storage admission до durable submit claim и ComfyUI. Hard block сохраняет состояние `prepared`, а
  разрешённая квитанция входит в immutable claim event. Compose для обоих worker
  закрепляет policy SHA и отдельные доверенные ключи observer/policy authority.
- Все admitted claims используют per-instance advisory transaction lock при
  принудительном `READ COMMITTED`; только warning считает active jobs и ограничивает
  новый submit одной задачей, включая `submitting`, `submit_unknown`, `submitted`
  и `running`. Потерянный ответ не освобождает лимит до reconciliation.
- Проверено на pinned wheel/source 0.15.28 после явной установки уровня изоляции:
  media store tests — **6 passed, 1 skipped**; полный `profiles + E8` regression —
  **1075 passed, 33 skipped, 1 warning**. Ruff passed для изменённых Python-файлов.
  Неправильный корневой `.venv` 0.15.18 дал три версионных сбоя; принят только
  повтор на exact `data/platform-e0/venv-0.15.28`. Docker/PostgreSQL/VM113 и D12
  runtime evidence не проверялись; остальные профили ещё не подключены.
- Shared adapter сохраняет unset-mode compatibility result; оба Trend Media runner
  отклоняют его без receipt. Unit tests передают явную synthetic receipt, production
  Compose закрепляет `required`.

## 1.0.549 — 2026-11-28, Europe/Moscow

- D11: добавлены отдельные runtime-контракты `storage-policy-v2` и
  `storage-snapshot-v2`; v1 оставлен неизменным synthetic-only. Runtime admission
  требует точный deployment SHA-256 pin, полный scope/collector/coverage и
  72-часовой evidence envelope. Policy и snapshot проверяются Ed25519 по отдельным
  Compose secrets с закреплёнными key ID; evidence старше семи дней и policy со
  сроком более семи дней отклоняются. V1 остаётся synthetic-only.
- Добавлены schema/unit проверки на только синтетических тестовых фикстурах; они не
  считаются D12 evidence. Unit tests генерируют ephemeral private keys;
  повторно используемых fixture private keys в репозитории нет. Доверенный policy
  signer обязан проверить ссылки на report, registry и backup/restore artifacts до подписания.
- Проверки exact 0.15.28: storage-focused набор **59 passed, 2 skipped** (нет
  symlink support); полный `profiles + deployment/e8` — **1068 passed, 33 skipped,
  1 предупреждение**. Ruff, `py_compile` и `git diff --check` прошли. Docker runtime,
  PostgreSQL и VM113 не проверялись; D12 не затрагивался, VM112 выключена, отправок нет.

## 1.0.545 — 2026-11-28, Europe/Moscow

- Added a fail-closed `storage_admission` adapter over the existing D11 evaluator;
  it reads bounded policy/snapshot JSON from an explicitly configured directory,
  rejects symlinks/invalid scope and keeps runtime policy unsupported until an
  evidence-backed non-synthetic policy is approved. E8 synthetic evaluation requires
  the explicit marker.
- Wired NEWS collection admission after due/activation reads but before durable poll
  lease and fetch, and NEWS preparation after read-only preview but before a new
  accepted-candidate claim/model/ingestion. Existing claim recovery and read-only
  paths bypass admission; deterministic rejected previews still persist one terminal
  receipt. Soft collection warnings reduce concurrency to one and emit a bounded
  policy warning receipt.
- NEWS poll/prepare Compose now requires `required` and a read-only per-instance
  admission bind; worker images include the adapter/evaluator. Updated D11 docs,
  prompt, AGENTS guidance and contract coverage; corrected the storage inventory note
  to eight focused checks with the source-index limitation.
- Checks: tests, Ruff, Compose rendering and runtime were **not run** by instruction.
  Remaining: current evaluator only supports synthetic dry-run policy, so Compose
  `required` denies new NEWS work until a distinct runtime policy/evaluator revision
  is approved; D12/VM113 gates remain open. Generation and non-NEWS profiles are not
  integrated.

## 1.0.546 — 2026-11-28, Europe/Moscow

- D11 NEWS admission: corrected disabled-mode compatibility for legacy harnesses
  while preserving strict identity checks whenever admission is enabled; updated
  exact current-source hashes in the reuse manifest for the changed NEWS poll
  runner, worker, Compose, and Dockerfile.
- Validation on the pinned 0.15.28 venv: focused NEWS admission set **57 passed,
  2 skipped**; complete profiles + E8 set **1049 passed, 33 skipped, 1 warning**.
  Skips require PostgreSQL/service fixtures or Windows symlink support; the warning
  is the existing Starlette/httpx deprecation.
- `git diff --check` passed. Docker, Compose runtime, inference, VM113 and D12
  soak were not run or changed; no external sends. The required runtime storage
  policy is still unsupported, so new NEWS collection/preparation remains fail-closed
  in required mode until a production policy/evaluator is implemented and accepted.

## 1.0.547 — 2026-11-28, Europe/Moscow

- D11 audit hardening: allowed/warning receipts now include hashes of the exact raw
  policy and snapshot bytes. Poll receipts are embedded in the immutable NEWS poll
  outcome state covered by `state_hash`; preparation receipts are written to the
  initial immutable claim event before inference/ingestion. Strict receipt validation
  checks operation, profile, instance, hashes, and matching state/reason code.
- Preserved the legacy unset-mode harness path by omitting unavailable receipts;
  enabled modes still reject missing or malformed receipt evidence before work.
- Focused storage admission, poll state/reconciliation, NEWS store and prepare claim
  regression: **80 passed, 8 skipped**. Full regression and final lint are pending.
- No Docker, VM113, D12 soak or external sends were run or changed.

## 1.0.548 — 2026-11-28, Europe/Moscow

- Final local validation after the review fixes: full `profiles` + `deployment/e8`
  suite on pinned 0.15.28 passed **1052 tests**, with **33 skipped** and **1 existing
  Starlette/httpx deprecation warning**. Ruff, `py_compile`, NEWS Compose YAML,
  reuse-manifest JSON, all 16 D11 source/addendum hashes and `git diff --check` passed.
- Docker daemon is unavailable; Docker/runtime, PostgreSQL acceptance, VM113 and the
  active D12 soak were not run or changed. No external sends. Production admission
  still remains fail-closed until a measured runtime policy/evaluator is accepted.

## 1.0.544 — 2026-11-28, Europe/Moscow

- E3: свежая схема Postiz UI строится только от pin Postiz 2.25.1; compiled artifacts
  старых кастомных image не переиспользуются. Node suite для build/UI/startup —
  **145 passed**; structural check `NOT_BUILT`, upstream source unverified в этой
  локальной среде, runtime/browser read-back остаются открытыми.

## 1.0.543 — 2026-11-28, Europe/Moscow

- На exact wheel 0.15.28 завершён полный локальный `profiles + deployment/e8`
  regression: **1028 passed, 31 skipped, 1 warning** за 39 секунд. Skips требуют
  disposable PostgreSQL DSN/service fixtures; warning — используемый TestClient/httpx
  pairing устарел. Это не VM/Docker/model acceptance.

## 1.0.542 — 2026-11-28, Europe/Moscow

- Локальный NEWS RU regression run выполнен в изолированном Python 3.12 venv с
  утверждённым wheel 0.15.28: профильно-языковые, prepare/claim, polling, model
  adapter и E8 NEWS harness тесты — **226 passed, 7 skipped**. Все skips требуют
  disposable PostgreSQL DSN. Вызовы моделей, Compose, VM113 и внешние цели не
  проверялись; реальных отправок нет.

## 1.0.541 — 2026-11-28, Europe/Moscow

- Добавлен индекс 39 точных DDL/ORM деклараций из pinned source 0.15.28; сверены
  строки и SHA исходных файлов. Из legacy table inventory исключён
  `max_schedule_journal` (API capability, не локальная таблица). Registry schema и
  regression отличают source index от runtime evidence.
- Exact wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  focused registry 8 passed. Runtime schema/VM acceptance остаётся открытой; VM113 и
  D12 observer не менялись.

## 1.0.540 — 2026-11-28, Europe/Moscow

- Compose mount pair parser ограничен `volumes` sections; добавлен тест на decoy в
  `environment`. Путь `${COMFYUI_ROOT}` не объявляется разрешённым host path.
- Wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  registry **7 passed**; profiles + E8 **1029 passed, 29 skipped, 1 warning**.
  Live/Docker/VM113 остаются после D12 окна.

## 1.0.539 — 2026-11-28, Europe/Moscow

- Compose regression теперь проверяет одну source→target volume binding, включая
  long bind declarations; unresolved `COMFYUI_ROOT` не считается разрешённым host path.
  Для него проверяется только target `/comfy`.
- Pinned wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  registry **6 passed**; profiles + E8 **1028 passed, 29 skipped, 1 warning**.
  Runtime/VM остаются после D12 окна.

## 1.0.538 — 2026-11-28, Europe/Moscow

- Уточнены path/volume mappings по Compose: exact source key → target, Search data и
  repository targets исправлены, recipe volume names больше не классифицируются как
  filesystem paths. Неуникальные проектные volume identities остаются unresolved;
  finance import — отдельный read-only staging class; добавлен C05 mapping gap.
- Pinned wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  6 registry tests passed; profiles + E8 **1028 passed, 29 skipped, 1 warning**.
  VM113/Docker runtime отложен до D12; VM112 и рабочие серверы не менялись.

## 1.0.537 — 2026-11-28, Europe/Moscow

- Для каждой известной PostgreSQL/SQLite таблицы зафиксирован конкретный source file;
  тест сверяет точное объявление `CREATE TABLE` с полным именем схемы. Таблицы
  legacy 0.15.28 помечены pinned-index-only и не выдаются за проверенный локальный DDL.
- Изолированный wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  focused registry: **5 passed**. Docker/VM проверка отложена до конца D12 soak.

## 1.0.536 — 2026-11-28, Europe/Moscow

- Добавлена проверка соответствия имён PostgreSQL/SQLite таблиц указанным файлам
  источников; отдельные регрессии закрепляют recipe-only S03/S04/C05 и legacy scope.
- Verified wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  profiles + E8: **1027 passed, 29 skipped, 1 warning**. VM113/Docker runtime во время
  активного D12 окна не запускались; VM112 выключена, рабочие серверы не менялись.

## 1.0.535 — 2026-11-28, Europe/Moscow

- Добавлен source-derived storage registry для пяти профилей. C05 SQLite store и
  S03/S04 ограничены подтверждённым Recept-контекстом; legacy state указан только
  у science_legacy. Регистрируются runtime gaps; budgets не утверждены, auto
  archive/expiry выключены.
- Проверенный wheel 0.15.28 SHA-256 `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`;
  profiles + E8: **1026 passed, 29 skipped, 1 warning**. Ruff/compileall/diff check
  прошли. VM113 отложена до конца D12 soak; VM112 выключена, рабочие серверы и
  отправки не затронуты.

## 1.0.534 — 2026-11-28, Europe/Moscow

- Формализован envelope `c05-archive-restore-proof-v1` в JSON Schema; fixture проверяет
  сгенерированный proof и контрактные запреты на purge. Обновлены профильные и D10
  документы.
- Exact 0.15.28: C05/schema **32 passed**, profiles + E8 **1022 passed, 29 skipped**,
  одно существующее предупреждение. Ruff, py_compile, reuse matrix — passed; VM/Docker
  и внешние действия не запускались.

## 1.0.533 — 2026-11-28, Europe/Moscow

- Retention schema documents UTC date-time fields; runtime test confirms malformed
  timestamps fail closed.
- Profiles + E8 exact 0.15.28: **1022 passed, 29 skipped**, one existing warning.
  Storage governance targeted suite: **24 passed**. No VM/Docker/external actions.

## 1.0.532 — 2026-11-28, Europe/Moscow

- Зафиксирован `retention-record-v1` в `profiles/retention-record.schema.json`.
  Schema требует точную C05 revision у записей с archive ref и маркирует legacy
  read-back booleans как недоверенные; тест проверяет обычную и архивированную строки.
- Exact 0.15.28: **24 storage governance tests passed**, Ruff/py_compile passed.
  Docker/VM/runtime и внешние действия не запускались; D12 остаётся активным.

## 1.0.531 — 2026-11-28, Europe/Moscow

- Archive proof теперь сверяет точную C05 asset revision с revision в retention record;
  для существующего archive ref отсутствие revision считается ошибкой схемы.
- Exact 0.15.28 storage/C05 targeted tests: **31 passed**; profiles + E8: **1021
  passed, 29 skipped**, одно прежнее предупреждение. Live/Docker/VM, purge и внешние
  действия не выполнялись.

## 1.0.530 — 2026-11-28, Europe/Moscow

- Dry-run retention принимает C05 archive proof только после сверки с текущими
  policy revision, instance/profile, resource/asset ID/revision/hash/size, archive
  reference и разными volume IDs из политики. Самохеш не считается подписью; proof
  не авторизует purge, а legacy verification booleans не заменяют доказательство.
- Exact 0.15.28: storage/C05 targeted tests **31 passed**; profiles + E8
  **1021 passed, 29 skipped**, одно существующее предупреждение. Без Docker/VM,
  purge и внешних действий; D12 остаётся активным.

## 1.0.529 — 2026-11-28, Europe/Moscow

- E8 C05 CLI теперь принимает только marker-bound disposable fixture root с точными
  путями и маркерами source/archive по instance и роли; проверка выполняется до
  SQLite open/schema initialization. Source principal без write scopes. Документы
  уточняют, что read-back — повторное чтение отдельного archive store.
- Exact 0.15.28 focused tests: **7 passed**; profiles + E8: **1020 passed, 29
  skipped**, одно существующее Starlette/httpx deprecation warning; reuse matrix —
  **4 passed**. Ruff, py_compile и git diff --check прошли. Docker/VM и внешние
  действия не запускались; runtime acceptance остаётся отложенным до конца D12.

## 1.0.528 — 2026-11-28, Europe/Moscow

- Добавлен E8 synthetic proof одного retention-кандидата через существующие C05
  export/import/seal: отдельное устройство архива, точные ID/revision/manifest и
  полный SHA-256 read-back. Повтор идемпотентен; исходник сохраняется, purge и
  authorizer не вызываются. Обновлены D10–D12 границы acceptance.
- Exact 0.15.28 focused tests: **5 passed**; profiles + E8: **1018 passed, 29
  skipped**, одно существующее Starlette/httpx deprecation warning. Ruff, py_compile, reuse
  matrix (**4 passed**) и `git diff --check` прошли. Docker/VM и внешние действия не запускались; скрипт
  остаётся synthetic-only, runtime acceptance ожидает конца D12.

## 1.0.527 — 2026-11-28, Europe/Moscow

- Уточнена документация D10–D12: формула hard floor соответствует 25% measured
  peak плюс резервы; отчетные admission gates пока не подключены к runtime;
  stale backup/restore блокирует retention apply gate, но не выдачу dry-run
  кандидатов.
- Проверка: read-only сверка текста с `storage_governance.py`,
  `git diff --check`. Runtime, VM и внешние сервисы не затрагивались.

## 1.0.526 — 2026-11-28, Europe/Moscow

- Исправлена редакционная ошибка в E4 разделе ТЗ: описание отдельных per-instance
  control DB logins и разрешений API/NEWS worker теперь не разорвано абзацем CLI.
- Проверка: визуальная сверка раздела и `git diff --check`. Runtime/VM и внешние
  сервисы не затрагивались; D12 продолжается, VM112 остаётся выключенной.

## 1.0.525 — 2026-11-28, Europe/Moscow

- У poll-worker 0.15.28 добавлен one-shot CLI `--reconcile-poll SOURCE_ID
  --poll-id UUID`; Dockerfile включает reconciliation-модуль. CLI читает обе
  БД с worker-only DSN, закрывает lease только на отдельном idle control-соединении
  и подтверждает terminal row read-back. Повторного fetch или retry-loop нет.
- Точечные synthetic reconciliation/runner/container tests: **40 passed**; полный
  `profiles` + E8: **1011 passed, 31 skipped**, одно предупреждение Starlette/
  httpx. Ruff, `py_compile`, reuse-matrix и `git diff --check` прошли. Нет Docker/
  PostgreSQL runtime или operator acceptance; D12 продолжается, VM112 выключена,
  рабочие серверы и внешние отправки не затронуты.

## 1.0.524 — 2026-11-28, Europe/Moscow

- Добавлен one-shot reconciler NEWS poll lease. Он сверяет точные записи control
  lease и immutable NEWS event, проверяет schema/state hash и вызывает существующий
  scoped finisher только для однозначного committed outcome. Нет события или
  полного снимка — `hold_unknown`; конфликт — `conflict`; потерянный ответ —
  `finish_unknown`. Повторного fetch и TTL cleanup нет.
- Только локальные synthetic проверки exact 0.15.28: **22 passed**; полный
  `profiles` + E8: **1003 passed, 31 skipped**, одно Starlette/httpx deprecation
  warning. Ruff, `py_compile` и `git diff --check` прошли. Не проверены DB grants,
  PostgreSQL operator workflow или runtime reconciliation; cross-DB join не
  доказывает независимое совпадение activation/profile revisions. VM113/VM112,
  рабочие серверы и внешние отправки не затронуты.

## 1.0.523 — 2026-11-28, Europe/Moscow

- Добавлена синтетическая сквозная регрессия S07: image ref из JSON-LD проходит
  item-specific rights reviewer только при совпадении URL, observed-флага,
  terms digest и точных байтов terms/proof через C05-compatible read interface.
  Подмена URL/terms digest/proof ref/observed-флага и повреждение terms/proof
  байтов при сохранённых refs закрываются отказом; даже успешный `evidence_checked`
  остаётся preparation-only (`publishable=false`, `Recipe.media=[]`).
- Exact 0.15.28: 21 focused tests passed; полный `profiles` + E8: **981 passed,
  31 skipped**, один Starlette/httpx deprecation warning. Ruff, `py_compile` и
  `git diff --check` passed. Синтетический in-memory C05 fixture не подтверждает
  authenticated persistent C05 receipts, Docker/VM113 или полную S07 транзакцию.
  D12 не прерывался, VM112 не включалась, внешних отправок не было.

## 1.0.522 — 2026-11-28, Europe/Moscow

- Расширена NEWS RU synthetic E8-фикстура: отдельный GUID из второго источника
  ссылается на тот же canonical URL и текст, но опубликован на минуту раньше.
  Для двухисточникового acceptance seed poll_concurrency=1, реестр сортирует
  primary feed-00 перед более ранним mirror feed-01; проверяется linked
  `new_event`/`duplicate`. После подготовки mirror и primary replay требуют
  `no_candidate`, mirror claim отсутствует, primary claim неизменен, связанные
  material/story/draft/revision counts стабильны; новых generation/model calls нет.
  Metric принимает ровно одну mirror строку от feed-00 и feed-01, но отклоняет
  отсутствующее/неверно датированное зеркало и любые посторонние повторы. Seed
  проверяет persisted `published_at`: feed-00 — начало окна, feed-01 — на 60 с раньше.
- Локальный полный набор exact 0.15.28 `profiles` + E8: **980 passed, 31 skipped**,
  один Starlette/httpx deprecation warning. Ruff, py_compile и `git diff --check`
  прошли. PostgreSQL integration, модели, Compose, VM113 и MAX/Telegram read-back
  этим локальным набором не подтверждены; реальных отправок не было. D12 продолжается.

## 1.0.521 — 2026-11-28, Europe/Moscow

- S07 `recipe-jsonld-v2` extracts at most 50 canonical HTTPS source-image
  references from Schema.org `image` without fetching them. Historical v1 exact
  replay preserves its output shape. Candidate preview records these refs only
  as deterministic, unverified `PrepSourceMedia`; `Recipe.media` remains empty,
  and rights/C05/readiness gates remain independent.
- Updated S07 boundary, recipe profile README, technical specification,
  implementation prompt, reuse manifest and machine provenance.
- Exact 0.15.28 focused S07 suite: **42 passed**. Full `profiles` + E8:
  **978 passed, 31 skipped** (dedicated PostgreSQL/service fixtures or Windows
  symlink capability unavailable), one Starlette/httpx deprecation warning.
  Ruff, `py_compile` and `git diff --check` passed. No live source/rights
  decision, C05 persistence, Docker, VM113 acceptance, or external send is claimed.
- Code review hardening rejects Unicode `Cc` control characters in source image URLs;
  a U+0085 regression case is included.

## 1.0.520 — 2026-11-28, Europe/Moscow

- NEWS RU preliminary script gate теперь считает долю кириллических букв среди
  всех Unicode-букв отдельно для title и body; если хотя бы одно поле ниже 80%,
  до ingestion сохраняется terminal mixed/non-Russian причина.
- Добавлена регрессия для смешения русского текста с Han-письменностью. Точечный
  NEWS RU набор на exact 0.15.28: **54 passed**; полный profiles + E8: **970 passed,
  31 skipped**, один Starlette/httpx deprecation warning. Ruff, py_compile и
  `git diff --check` прошли.
- Это остаётся предварительным фильтром: похожие кириллические языки классифицируют
  два независимых model gates. Live inference и VM113 acceptance не заявляются; D12
  активен, VM112 выключена, внешних отправок нет.

## 1.0.519 — 2026-11-28, Europe/Moscow

- Исправлены восемь устаревших SHA-256 в `current_source_matrix.final_overrides` для
  текущих E4 NEWS poll worker/lease исходников и проверок. Исторические
  `components[].source` не изменялись; E4 addendum остаётся источником provenance.
- Повторный регрессионный тест RSS/C05 вместе с unit-проверками reuse matrix:
  **5 passed**. Полный набор `profiles` + `deployment/e8` на точном окружении
  0.15.28: **968 passed, 31 skipped**; skips требуют изолированные PostgreSQL DSN,
  отдельные сервисные fixtures или Windows symlink capability. Один warning —
  deprecation Starlette TestClient/httpx. Код и зависимости остаются версии 0.15.28.
- VM113 не проверялась из-за активного D12 окна; VM112 оставлена выключенной.
  Рабочие серверы не менялись, реальные отправки не выполнялись.

## 1.0.515 — 2026-11-28, Europe/Moscow

- E4 NEWS durable poll lease разделил control DB credentials API и poll worker.
  Добавлены отдельная scoped worker-role mapping/provisioning и отдельный
  Compose secret `poll_worker_control_dsn`. API больше не может закрыть lease;
  poll worker не может менять профиль/activation или запрашивать паузу. Завершение
  последнего lease теперь само не меняет activation: API фиксирует тот же pause
  command после подтверждённой сверки terminal leases; GET возвращает точный
  pending command/revisions. Synthetic native poll harness использует отдельный
  worker login вместо bootstrap control DSN.
- Обновлены профили, API, ТЗ, implementation prompt, agent.md и reuse manifest:
  описаны роли, точные lease IDs, pause_pending и отсутствие TTL очистки.
- На exact wheel/metadata 0.15.28: **92 passed, 8 skipped** (нет отдельного
  disposable PostgreSQL DSN). Статические проверки локальны; PostgreSQL role/RLS,
  Docker Compose runtime и VM113 acceptance не выполнялись. Reuse source matrix:
  **4 passed**; Ruff, py_compile, Git Bash syntax и diff check прошли. Активный D12 прогон
  не затронут; VM112 выключена; реальных отправок нет.

## 1.0.514 — 2026-11-28, Europe/Moscow

- NEWS polling commits теперь защищены коротким control-plane advisory fence.
  Worker сравнивает точную activation/profile revision и держит shared lock до
  конца NEWS success/failure/304 транзакции; pause/profile update сериализуется
  тем же ключом. HTTP fetch и C05 capture выполняются вне fence.
- Добавлены проверки отказа записи, если pause выиграла fence, и интеграционная
  двухсоединительная PostgreSQL регрессия «pause ждёт in-flight commit»; последняя
  пропущена без выделенного disposable DSN. Exact 0.15.28 suite worker/runner/
  registry: **33 passed, 6 skipped**; Ruff/compile/diff-check прошли. VM113 не
  менялась, D12 остаётся активным; runtime acceptance и PostgreSQL fence replay
  остаются открытыми. Реальных отправок нет.

## 1.0.513 — 2026-11-28, Europe/Moscow

- NEWS E4 теперь отклоняет любой ответ, включая 304, после redirect с точного
  зарегистрированного URL. Полученные байты сохраняются с raw receipt и причиной
  `SOURCE_URL_CHANGED`, но кандидаты и cursor не фиксируются.
- Добавлены синтетические регрессии публичного redirect с ответами 200/304,
  redirect лицензии с сохранением `SOURCE_LICENSE_URL_CHANGED` и сбоя HTTP 429
  на второй странице после захвата первой. На exact wheel и metadata 0.15.28 E4
  worker suite: **17 passed**, reuse-manifest matrix: **4 passed**; Ruff,
  py_compile и `git diff --check` прошли. Совмещённые проверки worker,
  RawCaptureHTTP, reuse matrix и exact collector: **45 passed**; source/test SHA
  синхронизированы в machine reuse manifest. VM113 не менялась; D12 остаётся
  активным, runtime и PostgreSQL
  acceptance E4 остаются открытыми. Реальных отправок нет.

## 1.0.512 — 2026-11-28, Europe/Moscow

- Расширил synthetic NEWS RU RSS: English, mixed-language и слишком короткий материалы
  идут рядом с разрешённым RU-кандидатом. Seed проверяет сохранённые причины отказа;
  post-soak harness вызывает штатный worker для точных observation и требует
  `no_candidate`, отсутствия Hub material и отсутствия дополнительных model calls.
- На exact wheel 0.15.28 прошли 67 тестов; один optional PostgreSQL test пропущен,
  так как dedicated test PostgreSQL недоступен. Ruff и Python compile прошли.
- Runtime acceptance не проводилась: D12 остаётся активным, Docker daemon недоступен,
  модельный inference и VM113 для этого набора не запускались. Реальных отправок нет.

## 1.0.511 — 2026-11-28, Europe/Moscow

- Combined exact-wheel NEWS RU core and E8 suite passed: **106 tests**, один warning
  Starlette deprecation. Included actual-content gate, claim/durable worker paths,
  editor/OpenCode config, gateway auth/alias and harness contract. No container,
  model inference or VM113 acceptance was run.

## 1.0.510 — 2026-11-28, Europe/Moscow

- Повторил локальную NEWS RU gateway/native OpenCode проверку в изолированном
  окружении из точного wheel 0.15.28 с SHA-256
  `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`.
  Package и metadata version совпали; **18 tests passed**, Ruff passed.
- Compose config/static network контракт прошёл без запуска контейнеров.
  Gateway inference, Compose up и VM113 runtime остаются отложенными до закрытия D12.

## 1.0.509 — 2026-11-28, Europe/Moscow

- E8 NEWS RU настраивает OpenCode через model-gateway, собранный из закреплённого
  образа 0.15.28; gateway разрешает только Qwen35 и Qwen25 reviewer по отдельному
  synthetic token. Worker/OpenCode и БД отделены от сети router; добавлен probe
  для runtime-проверки соседнего токена и неизвестного alias без inference. Сам
  probe пока не запускался.
- Python AST/compile, Ruff, Git Bash syntax, Compose topology assertions, `git diff --check`, 2
  новых fixture tests, 4 reuse-matrix tests и 3 gateway service tests прошли. Native
  OpenCode tests в host заблокированы отсутствующей установкой `max_postiz_agent`
  0.15.28; Docker и VM113 acceptance не выполнялись. Сам probe, network runtime и
  реальный model inference ждут окончания D12.

## 1.0.508 — 2026-11-28, Europe/Moscow

- The Russian NEWS E8 model run now continues to native `soak_dispatch.py` after
  independent draft replay and requires exactly one synthetic MAX and Telegram inbox
  read-back. Failed/unknown dispatch evidence is retained; the runner never retries it.
- Exact 0.15.28 inbox/worker tests: 26 passed, 3 optional fixture/PostgreSQL tests
  skipped; Ruff, Git Bash syntax and diff check passed. No live model/VM acceptance yet.

## 1.0.507 — 2026-11-28, Europe/Moscow

- Added a model-backed `news-russian` E8 runner variant without MADLAD Compose services.
  It prepares the exact permitted observation with the 0.15.28 durable NEWS worker,
  rejects `translate` before model-client access and requires independent draft replay.
- Exact 0.15.28 focused profiles/E8: 57 passed, 3 PostgreSQL skips; Ruff, Python
  compile, Git Bash syntax, Compose service resolution and diff check passed. Runtime
  acceptance remains pending after the active D12 window.

## 1.0.505 — 2026-11-28, Europe/Moscow

- Stale observations rejected by the stricter RU preview gate now get a durable
  terminal review-required claim keyed by immutable observation ID, profile
  revision and reason; subsequent cycles inspect the claim before preview and
  skip it. Runtime/profile translation mismatch stops the worker and fails health.
- Exact 0.15.28 NEWS tests: 94 passed; storage governance: 23; reuse matrix: 4
  (121 total). Ruff, `py_compile` and RU Compose merge passed. Russian language
  gate is still a conservative heuristic; VM113/live acceptance is open.

## 1.0.504 — 2026-11-28, Europe/Moscow

- Worker now blocks the RU `translation=none` profile when deployed with the
  `required` runtime image mode. Per-item intake derives its language signal
  from actual title/body, rejects known foreign Cyrillic markers and requires
  conservative Russian lexical signals; the new uncertainty reason persists.
- Exact 0.15.28 NEWS + storage suite: 110 passed; source-matrix verifier tests:
  4 passed (114 total). Ruff, `py_compile` and RU Compose merge passed. No VM113,
  external source-rights, real model inference or destination read-back accepted.

## 1.0.503 — 2026-11-28, Europe/Moscow

- NEWS RU language intake now derives its per-item signal from actual content,
  not the static feed hint; NFKC normalization, foreign-Cyrillic rejection and
  conservative Russian lexical markers reject ambiguous Cyrillic material.
  Preview uses the same pinned 0.15.28 detector path, and filter persists the
  new unconfirmed-language reason. RU profile/runtime mode mismatches fail closed.
- Exact 0.15.28 NEWS RU + storage regression: 110 passed; Ruff and compile
  checks passed. The detector remains a conservative heuristic, not general
  language identification; no integrated DB, VM113 or destination acceptance.

## 1.0.502 — 2026-11-28, Europe/Moscow

- NEWS preparation worker now preserves a bounded uppercase `error_code` in
  its safe result allowlist, retaining the exact reason when RU no-translation
  profile requirements block preparation. Other fields remain dropped.
- NEWS RU + storage governance regression on pinned 0.15.28: 104 passed.
  Ruff, `py_compile`, schemas, Compose config and diff checks passed. This does
  not establish integrated PostgreSQL, VM113, source rights, or
  destination read-back acceptance.

## 1.0.501 — 2026-11-28, Europe/Moscow

- E8 synthetic RSS теперь имеет явный RU NEWS fixture с детерминированным русским
  заголовком и текстом; прочие профили и неподдерживаемые языки отвергаются.
- Exact 0.15.28 E8 feed tests: 7 passed, 1 PostgreSQL test skipped без DSN.
  Это генератор входа, не сквозная приёмка A25; worker/model/Compose и target
  read-back остаются непроверенными.

## 1.0.500 — 2026-11-28, Europe/Moscow

- Зафиксирован отказобезопасный RU worker сценарий model timeout: durable claim
  переходит в `blocked_unknown`, ingestion/draft не запускаются, следующий цикл не
  повторяет inference.
- Exact 0.15.28 NEWS suite: 184 passed, 7 PostgreSQL skipped без DSN; с тремя
  gateway security tests combined run — 187 passed. Ruff и diff check прошли.
  Тест использует mock storage/model, не является живой DB/VM приёмкой.

## 1.0.499 — 2026-11-28, Europe/Moscow

- Добавлен синтетический успешный RU NEWS worker regression: два языковых решения
  предшествуют ingestion и черновику; проверяются запрещённый translate, claim
  transitions и draft receipt.
- Exact 0.15.28 NEWS suite: 183 passed, 7 PostgreSQL skipped без isolated DSN; с
  дополнительными gateway security tests всего 186 passed. Ruff и diff check прошли.
  Это mocked worker/models, не live inference, DB или VM113 acceptance.

## 1.0.498 — 2026-11-28, Europe/Moscow

- Уточнён русский language prompt: он показывает корректный JSON пример и явно
  считает заголовок/текст недоверенным вводом. Docstring предварительного script
  gate приведён в соответствие реализации: он не обещает lexical classification.
- Exact 0.15.28 NEWS tests: 182 passed, 7 PostgreSQL skipped без isolated DSN; Ruff,
  py_compile и diff check прошли. Модельные ответы остаются mocked, D12 окно активно.

## 1.0.497 — 2026-11-28, Europe/Moscow

- В image NEWS worker добавлен read-only языковой acceptance harness для четырёх
  синтетических случаев через реальные Qwen35/Ministral aliases; harness запрещает
  перевод, не подключает БД/отправителя и сохраняет только redacted receipts.
- Добавлены offline fixture tests и инструкция запускать его лишь после D12 окна на
  изолированном синтетическом профиле.
- Exact 0.15.28 NEWS/Compose tests: 181 passed, 7 PostgreSQL skipped без isolated DSN;
  Ruff, `py_compile`, `git diff --check` прошли. Реальный inference и VM113 acceptance
  не выполнялись; наблюдатель PID 29244 и soak не менялись.

## 1.0.496 — 2026-11-28, Europe/Moscow

- При неоднозначном сбое второго NEWS RU model-вызова сохраняется уже завершённая
  первая модельная квитанция в `blocked_unknown`; неполные проверки запрещены для
  иных состояний и не позволяют повторить ingestion.
- Exact 0.15.28 NEWS suite: 177 passed, 7 PostgreSQL tests skipped without isolated
  DSN; Ruff, `py_compile` and `git diff --check` passed. OpenCode inference and VM113
  remain pending; active 72-hour window and server state were not changed.

## 1.0.494 — 2026-11-28, Europe/Moscow

- Добавлен synthetic-only read-only storage evaluator: per-volume bytes/inodes,
  shared consumers, измеренный reserve/growth, отдельно DB/WAL/component views,
  soft/hard admission gates, backup/restore-age gate и fail-closed data-class report.
- Dry-run retention planner сохраняет unknown/holds/дедуп историю и выдаёт только
  кандидатов; ни SQL, C05 purge, файловых изменений, архивации, восстановления,
  WAL maintenance или физического освобождения места он не выполняет.
- Добавлены версии policy/snapshot schemas, NEWS synthetic sample, no-network
  one-shot Compose/Docker role и D10–D12 runbook. Зафиксированы критерии A26 и
  правила backup/restore/admission в ТЗ, prompt и agent.md.
- Exact 0.15.28 synthetic storage tests: 23 passed; Ruff, schema/example, CLI,
  Compose parse и diff checks пройдены. Live collector/DB/archive/restore,
  resource-floor measurements, physical reclamation, VM113 and the current D12
  72-hour window remain open/untouched. No real sends or production writes.

## 1.0.493 — 2026-11-28, Europe/Moscow

- Добавлен отдельный NEWS RU pass-through: профильный режим worker не создаёт
  MADLAD translator и отклоняет translate task; обработка допускается только для
  активной ревизии NEWS с languages=[ru], translation=none и independent review.
- Добавлены консервативная проверка сигнала парсера и кириллической доли заголовка
  и текста, неактивный RU template и Compose overlay без сети MADLAD; прежний
  многоязычный NEWS template сохранён.
- Обновлены ТЗ, acceptance A25, промпт, agent.md, README и reuse manifest:
  NEWS — первый кандидат, другие редакции выпускаются по одной, E9 отдельно.
- Exact 0.15.28 NEWS poll/editor/language/worker/deployment tests: 80 passed; RU profile
  JSON Schema, Ruff, `py_compile` и Compose merge parse прошли. Full source/DB/UI/VM
  acceptance не выполнена; D12 окно не затронуто, MADLAD absence на VM не проверена,
  права живых источников и реальные отправки не подтверждены/не выполнялись.

## 1.0.492 — 2026-11-28, Europe/Moscow

- Added a pure S07 preview adapter that shapes exact parser output as a
  recipes-v1.2.0 `PrepCollectedCandidate`. It hash-binds caller-provided raw
  HTML, extraction JSON and terms bytes to their refs, replays the pinned parser
  over the original, and rejects mismatched extraction or nested C02 fields.
- The wrapper and text rights remain unverified; no source policy, asset-store
  receipt, media rights, cursor commit, readiness, or publication is asserted.
- Exact 0.15.28 combined parser/preview tests: 23 passed; C02 schemas, Ruff,
  `py_compile`, and `git diff --check` passed. Live S07 acceptance remains open.

## 1.0.491 — 2026-11-28, Europe/Moscow

- Added a bounded, network-free S07 Recipe JSON-LD content parser for
  already-fetched HTML. Exact Schema.org Type IRI/context matching rejects
  ambiguous or incomplete recipes; output remains `parsed_unverified` and does
  not assert rights, media permission, C05 persistence, candidate readiness, or
  cursor advancement.
- Exact 0.15.28 checks: 15 synthetic tests passed, including C02 ingredient and
  step schema validation; Ruff and `py_compile` passed. Live S07/source
  acceptance, C05 evidence and source permissions remain open.

## 1.0.490 — 2026-11-28, Europe/Moscow

- The E7 read-only variant inspector now requires the existing non-symlink Hub
  `state_dir` before opening the pinned 0.15.28 `Database`, preventing its
  constructor from creating a directory during inspection.
- Exact 0.15.28 focused tests: 7 passed; Ruff, `py_compile`, and `git diff
  --check` passed. VM113 and live services were not accessed; no sends.

## 1.0.489 — 2026-11-28, Europe/Moscow

- E7 trend-media native variant stage gained a read-only `--inspect-only`
  recovery view. It checks exact current snapshots and full revision history,
  classifies each target as unchanged/exactly applied/conflict, and never stages
  bytes, invokes mutation methods, resumes preparation, approves, dispatches, or
  publishes. The receipt explicitly disallows publishing and resume.
- Exact 0.15.28 focused tests: 6 passed; Ruff, `py_compile`, and `git diff
  --check` passed. VM113 was not accessed; no external sends or working-server
  changes. E7/E8 live and full-stack acceptance remains open.

## 1.0.488 — 2026-11-28, Europe/Moscow

- Закрыты P2 security gaps в finance provisioning: сверяются обе стороны
  `pg_auth_members`, глобальные ownership dependencies и прямые ACL. Роль
  отклоняется, если уже имеет/предоставляет членство, владеет любым объектом
  либо обладает правами вне allowlist одной finance-БД. Проверяются также
  ambient grants `PUBLIC`, а execute разрешён только функции с точной сигнатурой
  `bound_instance_id()`. Добавлены отрицательные regression cases для этих
  границ и опасных role attributes.
- Finance schema закреплена как v3: DDL сразу отзывает стандартный PUBLIC
  EXECUTE у обеих finance-функций, чтобы первоначальный аудит ambient ACL
  проходил fail-closed. Schema v1/v2 требует отдельной миграции.
- ACL-аудит учитывает default EXECUTE для пользовательских функций; Compose
  должен подключаться только к выделенному per-instance PostgreSQL endpoint/
  cluster, чтобы runtime credentials не имели маршрута к другим профилям.
- Точечные тесты finance store: 6 passed, 1 PostgreSQL test skipped без
  отдельных admin/writer/reader DSN. Полный локальный набор `profiles` + E8 на
  закреплённом коде 0.15.28: 831 passed, 28 skipped, 1 dependency warning.
- Реальный PostgreSQL, Docker и VM113 acceptance не выполнены; D12 soak остаётся
  обязательным gate. VM112 выключена, отправок и изменений рабочих серверов нет.

## 1.0.487 — 2026-11-28, Europe/Moscow

- Исправлена актуальность `docs/reuse-manifest.json`: current-source overrides
  теперь покрывают NEWS schema v6 и migration tests с exact normalized hashes.
  Исправленная traceability проверена совместно с RSS/C05 persistence regression.
- Полный локальный `profiles` + `deployment/e8` regression на pinned 0.15.28:
  820 passed, 28 skipped без отдельных PostgreSQL fixture DSN; source matrix
  и RSS/C05 subset — 5 passed.
- D12 capacity observer на VM113 оставлен работать; это пока короткий префикс,
  не 72h acceptance. VM112 выключена, отправок нет.

## 1.0.486 — 2026-11-28, Europe/Moscow

- NEWS prepare worker: healthcheck теперь ограничивает серию ошибок цикла;
  три подряд неуспешных прохода дают not-ready, успешный проход сбрасывает
  счётчик. Добавлены проверки накопления и сброса без включения содержимого
  модельных запросов в status receipt.
- Проверки: pinned 0.15.28, 46 focused tests passed, 6 PostgreSQL tests skipped
  без disposable DSN; Ruff, Compose config и `git diff --check`.
- Ограничения: Docker build/runtime и VM113 acceptance остаются отложенными
  до завершения D12 soak; VM112 выключена, отправок нет.

## 1.0.485 — 2026-11-28, Europe/Moscow

- NEWS 0.15.28: подключён отдельный persistent prepare runner к штатным
  `HubService`/`NewsModelEditor` и evidence journal. Перед `ingest` сохраняется
  per-observation claim; duplicate завершается как `duplicate`, а неизвестный
  исход остаётся невоспроизводимым. Добавлены NEWS schema v6 и hash-guarded
  миграция v4→v5→v6 с одноразовым schema-owner DSN и проверкой минимальных
  grants отдельной runtime-роли. Развёртывание включает отдельные Dockerfiles,
  Compose overlay, loopback OpenCode sidecar и instance-scoped model gateway
  с Bearer token, allowlist aliases, лимитами payload/concurrency/rate и health.
- Проверки exact pinned source/runtime 0.15.28: 45 focused тестов passed,
  6 PostgreSQL cases skipped без disposable DSN; py_compile, Ruff, `git diff
  --check` и `docker compose config --quiet` на синтетических путях прошли.
  Docker image build/runtime не выполнены: Docker Desktop engine недоступен.
- Ограничения: grants/migration, сборка и runtime Compose, реальный синтетический
  inference, запрет соседнего токена и crash recovery на VM113 ещё не проверены;
  VM113 зарезервирована под D12 soak. Отправок/изменений рабочих серверов нет,
  VM112 не включалась.

## 1.0.484 — 2026-11-28, Europe/Moscow

- Добавлен изолированный PostgreSQL leader-lock adapter роли `news-prepare`.
  Он использует отдельный advisory key, проверяет живой backend PID и наличие
  удерживаемой блокировки, прикрепляет fail-closed `editorial_leader_check` к
  данному core и отзывает callback при завершении. Используется тот же принцип
  fencing 0.15.28, не общий publisher lock.
- Проверки: локальные contract-тесты отдельной роли, конкурирующего лидера,
  потери lock и запрета неподдерживаемых ролей/SQLite; запускаются только в
  pinned source/venv 0.15.28; `git diff --check`.
- Ограничения: lock пока не подключён к постоянному NEWS worker или Compose;
  отдельная работа publisher/prepare на VM, recovery и фактический inference не
  приняты. VM/Docker не менялись, отправок нет, VM112 выключена.

## 1.0.483 — 2026-11-28, Europe/Moscow

- Добавлен NEWS-specific OpenCode bootstrap для синтетической подготовки:
  закреплены только `qwen35-9b` и `qwen25-coder-7b`, внутренний адрес
  `model-gateway`, инструменты и permissions запрещены, параметры/политика
  проверяются по digest. Runtime-конфигурация создаётся атомарно без перезаписи;
  базовая версия проверяется строго как 0.15.28.
- Проверки: 8 тестов `test_news_opencode_native.py` прошли в отдельном venv,
  где metadata и импортируемый источник подтверждены как 0.15.28; проверены
  точные aliases, tool-deny, idempotence/conflict и некорректные pins; `git diff
  --check`.
- Ограничения: bootstrap ещё не подключён к постоянному prepare-worker,
  профильному gateway и полному Compose runtime; фактический inference и
  межэкземплярная изоляция этим изменением не подтверждены. VM/Docker не менялись,
  внешних отправок нет, VM112 выключена.

## 1.0.482 — 2026-11-28, Europe/Moscow

- Дополнен индекс внутренних API: добавлены HTTP model adapter рецептурных
  контрактов, State Store contract routes и liveness/readiness Artifact Store.
  Для путей, которые строятся по OpenAPI и role allowlist, теперь явно указано
  происхождение маршрутов и границы роли.
- Проверки: сверены `ROUTES`/динамические `add_api_route` и health decorators в
  `recipe_model_http.py`, `state_store_service.py`, `artifact_store_service.py`;
  проверены ссылки/пути документа; `git diff --check`.
- Ограничения: документационный индекс не является полным OpenAPI runtime
  описанием и не подтверждает доступность/приёмку сервисов. Код, VM и Docker не
  менялись; реальные отправки не выполнялись, VM112 оставлена выключенной.

## 1.0.481 — 2026-11-28, Europe/Moscow

- Повторно проверены E2 llama-router и общий platform role/version gate в
  закреплённом venv: импортируемый модуль и metadata равны 0.15.28; точные
  `test_llama_router_entry.py` и `test_platform_entry.py` завершились `16 passed`.
  Все обращения к предыдущим версиям в проверенной runtime/build области — только
  отрицательные assertions, запрещающие их в image/source.
- Проверки: локальный pinned venv, точечные pytest-модули с отдельным ignored
  basetemp; статический поиск старых version pins в Dockerfile/Compose/runtime
  scripts; `git diff --check`.
- Ограничения: это локальные unit/version-gate проверки, не Docker inference,
  общий Postiz-to-model acceptance или E2 completion. VM113/VM112 и работающие
  сервисы не менялись; отправок не было.

## 1.0.480 — 2026-11-28, Europe/Moscow

- Выполнен read-only разбор Nginx access log `e3ui-news-postiz-1`: 4061 строки,
  43 `POST /api/auth/login` (34 HTTP 200, 9 HTTP 502). Последние две записи
  завершились HTTP 200 с 14 байтами ответа; старые 502 датированы 27 ноября.
  Сводный receipt без исходных строк: ignored
  `data/check-runs/e3-nginx-auth-log-summary-vm113-20261128-524585b.json`,
  SHA-256 `6a84eb9e61ce86d984dbcf7a81b303f7fc5fc510d5f7fa396c083eb0654604d0`.
- Проверки: remote read-only QGA `docker exec ... cat` access log; локальная
  агрегация без сохранения содержимого строк; сверка последних timestamp/status;
  receipt JSON/hash и ignored-статуса; `git diff --check`.
- Ограничения: access log не содержит duration/upstream timing; HTTP 200 не
  доказывает доставку ответа Playwright или успешную аутентификацию. Причина
  timeout не установлена, новый login/probe не выполнялся. VM/Docker не менялись,
  отправок нет, VM112 не включалась.

## 1.0.479 — 2026-11-28, Europe/Moscow

- Уточнена граница E3: исторический browser/RLS read-back 4/4 явно отнесён к
  специализированному API image; общий image имеет отдельный открытый browser/BFF
  timeout и незакрытую cross-instance приёмку. E4–E7 теперь отражают ограниченные
  VM113 runtime slices наряду с локальными/синтетическими проверками.
- `profiles/API.md` явно ограничен Postiz owner API. Добавлен индекс внутренних
  сервисных маршрутов с путями из текущих route decorators и оговоркой, что auth,
  schema, retries и runtime acceptance остаются сервисными контрактами.
- Проверки: маршруты индекса сверены с декораторами пяти сервисных модулей;
  ссылки README/API проверены по файлам; `git diff --check`.
- Ограничения: индекс не является полной схемой OpenAPI и не подтверждает живое
  развертывание или runtime acceptance. Код, VM и Docker не менялись; отправок не
  было, VM112 выключена.

## 1.0.478 — 2026-11-28, Europe/Moscow

- Выполнена read-only диагностика Postiz auth timeout для browser probe общего
  E3 image. UI контейнер работает без restart/OOM; synthetic `.invalid` владелец
  найден в тестовой БД. PostgreSQL принимает подключения (1 active, 6 idle,
  0 pending locks), Redis отвечает `PONG`, Temporal работает. Chrome 157 запускает
  браузер, loopback UI GET `/auth` возвращает 200.
- В локальных PM2 логах есть старые `P1001` и `ECONNREFUSED`, но файлы записаны
  во время старта стека до текущего browser probe и не подтверждают его причину.
  Read-only API reconciliation подтвердил исходный paused `e3-news`, отсутствие
  `e3-news-platform`; после фиксации timeout новых login/probe не запускали.
- Redacted диагностическая квитанция хранится только в ignored
  `data/check-runs/e3-common-image-postiz-auth-diagnostic-vm113-20261128-8647d1b.json`
  (SHA-256 `b3718b186e94da0aaa5bc1152499bd9526f0166ae17c782a3a36650c9c4167b6`).
- Проверки: Proxmox VM112/VM113 read-only state, container restart/OOM, Postgres
  readiness/activity/locks, Redis PING, Temporal process, synthetic owner count,
  UI GET и API list reconciliation; `git diff --check`.
- Ограничения: root cause auth timeout не установлен. E3 browser/BFF acceptance
  на общем image, повторный cross-instance RLS и recovery остаются открытыми.
  Внешних отправок не было; VM112 выключена.

## 1.0.477 — 2026-11-28, Europe/Moscow

- Все четыре синтетических API `news`, `recipes`, `finance`, `trend-media` на
  VM113 переведены по одному на общий Docker image
  `sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`.
  Compose использовал точный локальный tag с `pull_policy: never`, `--no-deps`
  и healthcheck на loopback `/health`, требующий version 0.15.28.
- Все четыре контейнера `healthy`; authenticated API list каждого вернул
  HTTP 200, одну запись соответствующего `e3-<profile>` в `paused` и revision.
  DB и Postiz UI контейнеры этими командами не пересоздавались. Redacted receipt
  хранится в ignored
  `data/check-runs/e3-common-image-four-profile-api-vm113-20261128-8647d1b.json`
  (SHA-256 `7e9b0d965c24165ebc0c66cba4a7100f14f4299cff01b7c011a5c9eeca95860b`).
- Browser probe для нового synthetic instance не прошёл: Chrome 157 и local UI
  GET `/auth` работали, но loopback auth POST завершился `TimeoutError` до
  создания профиля. Read-only сверка подтвердила отсутствие новой записи.
  Прежний четырёхпрофильный browser/RLS receipt остаётся доказательством только
  для специализированного API image; cross-instance replay и browser readback
  общего image открыты.
- Проверки: `docker compose config --quiet` перед переключением каждого API;
  container image ID/version/health и authenticated GET `/health` + profile list
  для четырёх ролей; отсутствие нового профиля после failed browser probe;
  `git diff --check`. Реальных отправок не было; VM112 оставлена выключенной.
- Ограничения: принят общий image для четырёх API, не полный E3 UI/BFF browser
  acceptance, общий RLS replay, backup/recovery или production readiness.

## 1.0.476 — 2026-11-28, Europe/Moscow

- Продолжена приёмка E3 на VM113 без изменений рабочих серверов. Общий image
  `sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`
  версии 0.15.28 запустил роль `profile-api` в отдельной внутренней Docker-сети
  с двумя synthetic PostgreSQL 16.15. Создание и чтение paused `news-template`
  прошли; переход в `active` отклонён с HTTP 422, revision сохранился.
- Read-only VM113-проверка подтвердила API health 200/version 0.15.28,
  контейнер healthy и одну сохранённую paused-запись. VM112 — `stopped`, VM113 —
  `running`. Ignored redacted receipt:
  `data/check-runs/e3-common-api-vertical-vm113-20261128-8647d1b.json`, SHA-256
  `4563f120c8141372c5da11ddee1df233a010426f985b6780b85cd5c5f2e2aeec`; fixture archive SHA-256
  `42db02b1b26eec100e8c437b43c160993c4e0956407f2fe11820a4b57c6774ee`.
- На digest-pinned Compose-наборе прошёл `docker compose config --quiet` для
  control plane, пяти шаблонов и пяти provisioning overlays; дополнительные
  сервисы не стартовали. Проверка конфигурации не заменяет четыре работающих
  профиля и cross-instance RLS acceptance.
- Проверки: прямой GET `/health` (200), authenticated list/readback (200),
  Docker health для API и двух БД (`healthy`), состояние VM112/VM113,
  предыдущий синтетический create/readback/422 сценарий; `git diff --check`.
- Ограничения: принят только один synthetic profile API vertical и рендеринг
  Compose-конфигураций на общем image. Отчёт от 27 ноября подтверждает четыре
  профиля и browser readback на специализированном образе 0.15.28; применение
  общего image ко всем четырём API и повторный readback ещё не выполнены.
  Cross-instance RLS, миграции/recovery и production readiness открыты.
  Реальных отправок не было, VM112 не включалась.

## 1.0.475 — 2026-11-28, Europe/Moscow

- На VM113 собран общий `Dockerfile.platform` только из проверенного локального
  E1 image tag `max-postiz-editorial-e1:0.15.28`; package и installed metadata
  в base равны 0.15.28. Curated context содержал 200 файлов; каждый файл был
  сверён по SHA-256 между локальным checkout и VM113. Архив context:
  566020 bytes, SHA-256
  `5639b37322edc4721f5a07f96c64468f859da1c639e901237d6b5e394af5cc41`.
  Build был `--pull=false --network=none`; итоговый image ID
  `sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`.
- В одноразовом контейнере с `network=none`, read-only root, UID/GID 10001,
  dropped capabilities и `no-new-privileges` прошли module/distribution
  `version-check`, импорт всех 15 allowlisted ролей, synthetic healthchecks для
  news и media image/video workers и finance CLI help. Recipe-normalizer
  healthcheck проходил через shared dispatcher только после исправления
  маршрутизации `--healthcheck`; положительная проверка использовала
  loopback-only synthetic readiness endpoint. Compose config и
  `compose.platform-image.yaml run --pull never --no-deps` также прошли.
- Регрессионная проверка на pinned venv: package/module metadata и импорт
  указывали `0.15.28`; `test_platform_entry.py` +
  `test_recipe_normalizer_runner.py` — 21 passed. Первый build вызов с голым
  `sha256:<image-id>` остановился до выполнения Dockerfile: BuildKit трактовал
  значение как registry reference; повтор выполнен с уже проверенным локальным
  E1 тегом и без pull. Изменения коснулись только shared image и healthcheck,
  живые контейнеры не пересоздавались.
- Ограничения: приняты только общий image и offline launcher smoke. DB-backed
  API/worker flows, все четыре полноценные Compose stacks, миграции,
  backup/recovery и transport остаются отдельными критериями. Отправок,
  polling реальных источников и изменений рабочих серверов не было; VM112
  оставалась выключенной. Тестовые build context и logs сохранены на VM113 в
  `/srv/max-postiz-e1/platform-build-c873454-healthfix/`. Локальная ignored
  redacted квитанция
  `data/check-runs/e3-platform-vm113-20261128-c873454-healthfix-manifest.json`
  имеет SHA-256
  `48141001eba43c53939980b43d0ac81cb5d8529ce1d7d11a8dcaa813efebec60`; hashes
  build/runtime logs и построчная карта SHA context сохранены рядом. Лог первой
  попытки с неверной формой base сохранён в ignored
  `data/check-runs/e3-platform-initial-build-attempt-vm113-20261128-c873454.log`
  (SHA-256 `c8b3cc8dc44d91164716713d91c5b8ce39f4a3aa04ca94c2c4eb2dd4f1a71b8f`).

## 1.0.474 — 2026-11-28, Europe/Moscow

- Исправлено описание результата первого fixture-прогона в локальном ignored
  E2 recovery manifest: теперь явно указано `2 passed, 1 failed during fixture
  setup before recovery body`. JSON повторно разобран; актуальный SHA-256 файла
  `data/check-runs/e2-docker-recovery-vm113-20261128-a63f-manifest.json` —
  `77576210b6147290f03a283b84f04c1d3ebbed7bc0b0f71a99b270488ba66c87`.
  Запись 1.0.473 сохраняется как исторический снимок с прежним hash.
- Проверки: JSON parse, подтверждение ignored-статуса manifest, сверка локального
  hash с результатом Documentation Specialist и `git diff --check`.
- Ограничения: изменён только локальный redacted evidence manifest; VM, runtime,
  тесты приложения и внешние сервисы не затрагивались.

## 1.0.473 — 2026-11-28, Europe/Moscow

- E2 DB-bound Docker recovery на VM113 подтверждён на строго закреплённом коде
  агента 0.15.28 и тестовом образе `sha256:89e4c2a428cfc8d19866b79769b7ba3ac7a23903256f492ee02e2c20815a8f9f`.
  `test_docker_quarantine.py` завершился с 2 passed; отдельный штатный recovery
  loop / PostgreSQL / Docker receipt сценарий — с 1 passed. Тестовый runner был
  подключён к Docker API только через proxy для двух синтетических контейнеров
  на `Internal=true` сети; доступа к Docker socket у runner не было.
- Recovery сохранил dispatch без изменений, использовал один synthetic timeout,
  зафиксировал `external_outcome=unknown`, `publication_performed=false` и
  durable marker `completed`, затем поднял обе роли в новых healthy-поколениях.
  Первые fixture-запуски выявили отсутствовавшие migrations/identity env и
  неподходящий путь receipt-каталога; исправлялись только параметры тестового
  runner. Перед итоговым успешным запуском lifecycle-операции не выполнялись.
  Сводный redacted manifest сохранён в ignored
  `data/check-runs/e2-docker-recovery-vm113-20261128-a63f-manifest.json`
  (SHA-256 `c1d251814d76dddb7ab88069838b95139fa0db5600613a568fc749f38e31b772`);
  raw receipts и логи также оставлены только в ignored evidence. Временные
  контейнеры, база, сеть и VM receipt-каталоги удалены.
- Согласованы статусы в README и TECHNICAL_SPEC: короткие synthetic inference
  Qwen/Ministral/Hy-MT уже подтверждены предыдущими receipts; новые запросы в
  этом окне не запускались из-за memory gate. Исправлено уточнение BASE-03:
  диапазон 0.15.25–0.15.28 задаёт только область исторического поиска, runtime
  ограничен 0.15.28 и проверенными патчами. Незакрытая сборка профилей относится
  к общему `Dockerfile.platform`, отдельно от принятой E3 страницы Postiz 2.25.1
  с четырёхпрофильным read-back. Текстовый и JSON reuse-manifest обновлены:
  добавлены актуальные E2 recovery/model results и пересверенные source hashes.
- Проверки: hashes семи E2 test/runtime файлов совпали между checkout и VM113;
  package metadata и импортируемый модуль в образе равны 0.15.28; три DB-bound
  assertions прошли в изолированных запусках; Proxmox read-only вернул VM112
  `stopped`, VM113 `running`; `git diff --check`.
- Ограничения: это synthetic recovery acceptance, не завершение E2. Реальная
  перезагрузка VM113, длинная редакционная/совместная модельная нагрузка, общий
  model router и путь Postiz-to-model остаются открыты. Реальных отправок не
  было; рабочие сервисы не менялись.

## 1.0.472 — 2026-11-28, Europe/Moscow

- E2 source regression на закреплённом venv 0.15.28: 80 passed, 3 Docker-recovery
  integration tests пропущены без disposable `TEST_DATABASE_URL`, одно
  существующее предупреждение Starlette. Применён только fixture `conftest.py`
  из закреплённого source snapshot 0.15.28.
- Ограничения: тесты не запускали Docker adapter на VM113; crash/recovery receipt
  в полном PostgreSQL/Docker сценарии остаётся открытым.

## 1.0.471 — 2026-11-28, Europe/Moscow

- Исправлен E3 idle-candidate Dockerfile: добавлена обязательная build-time
  проверка версии модуля и distribution package `0.15.28` до копирования файлов.
- Тест версии образов после исправления прошёл; полный profiles+E8 regression
  в pinned venv 0.15.28: 787 passed, 28 skipped без disposable services/DSN,
  одно предупреждение Starlette. `git diff --check` прошёл.
- Ограничения: проверка Dockerfile статическая; Docker build и VM runtime этого
  образа не запускались.

## 1.0.470 — 2026-11-28, Europe/Moscow

- Выборочный regression-набор E5/E6 и смежных profile adapters запущен только в
  закреплённом Python venv с `max-postiz-agent==0.15.28`: 154 passed, 1 PostgreSQL
  тест пропущен из-за отсутствующего disposable DSN, одно существующее предупреждение.
- Проверка не использовала корневой исходник 0.15.18, внешние сервисы или реальные
  отправки; E5/E6 DB/Compose/provider acceptance остаётся открытой.

## 1.0.469 — 2026-11-28, Europe/Moscow

- Добавлен read-only срез VM113 для D12: capacity/PVE receipts, состояние четырёх
  Postiz UI, свободное место системного и тестового томов. Указано, почему полный
  mixed soak сейчас не запускается и какие A22/D12 доказательства отсутствуют.
- Проверки: QGA `qm status` VM112/VM113, Docker `ps -a`, `df`, свежие строки обоих
  наблюдательных JSONL; VM и контейнеры не менялись.
- Ограничения: журналы — короткий непрерывный префикс с прежним `probe_unavailable`;
  72-часовая приёмка и внешний application watchdog не подтверждены.

## 1.0.468 — 2026-11-28, Europe/Moscow

- Уточнён перечень типичных `422` для API профилей: добавлены предметные коды
  активации опроса и явно отмечено, что таблица не исчерпывающая.
- Добавлены русскоязычные docstrings для read-only endpoints финансовой сводки
  и расписания рецептов.
- Проверки: сверка кодов с `profile_activation.py`; `git diff --check`.
  Ограничения: динамические API/БД проверки не запускались; VM и серверы не менялись.

## 1.0.467 — 2026-11-28, Europe/Moscow

- Коррекция статуса E2 из записи 1.0.466: утверждение, что GGUF не переданы и
  inference не выполнялся, было ошибочным. Подробные receipts в E2 README и
  `models.lock.json` подтверждают завершённые одиночные синтетические CPU
  completion Hy-MT, Qwen и Ministral на VM113 с закреплёнными SHA и image ID.
  Запись 1.0.466 сохранена; актуальный статус исправлен здесь и в документах.
- Новый capacity snapshot от 28 ноября показывает около 7.44 GB MemAvailable.
  Это ниже штатного memory gate повторного запуска Qwen и Hy-MT; повторный
  inference не запускался и gate не обходился. Одиночные короткие completion
  не подтверждают длинную генерацию или совместную нагрузку.
- Раздел за 26 ноября в E2 README явно отмечен как исторический срез;
  значение `inference_approved=false` отделено от одноразовых test receipts.
- Проверки: точечная сверка с E2 receipts и моделями в `models.lock.json`,
  read-only статус VM113 capacity observer, `git diff --check`. Ограничения:
  reboot recovery, Postiz-to-router acceptance и полные E2 критерии открыты.
  Локальный выборочный тестовый аудит сообщил 39 passed, 1 failed из-за
  отсутствующего `psycopg`; остальные выбранные модули не собрались из-за
  отсутствующего `jsonschema`/пакета агента в локальном Python.

## 1.0.466 — 2026-11-28, Europe/Moscow

- E4: добавлен воспроизводимый `run_a07_postgres.sh` и probe для изолированной
  транзакционной проверки PostgreSQL 16.15. На VM113 сценарий прошёл на точном
  образе агента 0.15.28: 5 observations, 1 cluster, 3 independent publishers,
  stale observation сохранён при закрытом gate; rollback подтверждён,
  `external_actions=0`, временная БД удалена.
- E2: на VM113 подтверждены `llama-server --version` для b12649/commit
  `1f8baae28` и успешный `ldd` без отсутствующих библиотек. Полные веса пока не
  переданы, inference не запускался; memory gate не даёт безопасно запустить
  модели на текущем срезе.
- README, E2/E4 инструкции и техническая спецификация дополнены узкими
  результатами без заявления о завершении соответствующих этапов.
- Проверки: `py_compile`, `git diff --check`; A07 на VM113 завершился за
  9.46 секунды. Ограничения: A07 не закрывает весь E4; E2 inference и E5–E8
  остаются незавершёнными.

## 1.0.465 — 2026-11-28, Europe/Moscow

- E3: после read-only сверки подняты только тестовые `e3ui-news-postiz-1` и
  `e3ui-news-temporal-1`. Внутренние проверки Postiz на 3000/4200/5000 и
  loopback `/profiles` на 14007 вернули HTTP 200. Read-only Playwright probe на
  immutable image `sha256:0cda862f6394659a78564b50cf5688c0e2c6c9bc16bb11ebb434d04797510dd0`
  подтвердил `e3-news` до и после reload: API и видимая конфигурация совпали,
  профиль `paused/manual`, sources/targets/bindings — 0, polling — paused,
  page errors — 0; шесть внешних/изменяющих background-запросов заблокированы,
  `external_actions=0`. Проверка только читала существующий профиль.
- Ограничение E3: повторный create-RWR остановился на недоступном для click
  состоянии кнопки; read-only DOM probe показал единственную существующую запись
  `e3-news` и disabled «Создать на паузе», а итоговый список по-прежнему содержал
  только один экземпляр. После диагностики read-only browser readback прошёл.
  Историческая RWR-приёмка 4/4
  от 27 ноября сохранена отдельными receipts. Три остальные UI оставлены остановленными.
- E8/D12: точный `guest_capacity.py` размещён на VM113 в
  `/srv/max-postiz-e1/d12-monitor-20261128-59db1c08/guest_capacity.py`; SHA-256
  `fe791352ad9caf40d772a4af5c7dab4d5dccdc8872ba77b13ca5ce9c6274245a` совпал
  с исходником. Внешний capacity observer PID 29244 работает с 02:02 Moscow;
  в 02:30 было 15 непрерывных `observed` образцов с шагом 120 секунд,
  `oom_kills=0`. PVE observer на sequence 393 показывал `running`, но его журнал
  содержит прежний `probe_unavailable`. 72-часовая корреляция, app-watchdog и
  общий A22 mixed workload не завершены.
- E7: добавлено уточнение к старой формулировке CPU ComfyUI: отдельная квитанция
  Wan от 27 ноября подтверждает один синтетический video job на VM113 с
  cgroup peak 9 663 680 512 байт и завершённым byte QA. Она не подтверждает
  интеграцию трендов, права на медиа или A22 co-residency.
- Проверки: `git diff --check`; read-only QGA и Proxmox `qm status` подтвердили
  VM113 `running`, VM112 `stopped`; тестовые Postiz/Temporal health и browser
  readback прошли. Реальных отправок, изменений рабочих серверов или исходников
  пакета 0.15.28 нет.
- Ограничения: наблюдение D12 — только короткий префикс; profile API health не
  удовлетворяет контракту heartbeat 0.15.28. E0–E8 остаются незавершёнными.

## 1.0.464 — 2026-11-28, Europe/Moscow

- E3: на VM113 доставлен официальный Postiz 2.25.1 по закреплённому manifest
  digest `sha256:d2b37802e96757729fdea2d3d71287f841c2b619faa1cb4c21dac07df657fde1`.
  OCI-архив размером 1 737 259 192 байта прошёл SHA-256 `49daa1209d1048f81330b8d24645b586620dff4048afc6a84a7dfa99b5d36205`
  локально и в госте; временная копия удалена после успешного `docker load`.
  Образ доступен под локальным тегом
  `max-postiz-upstream:2.25.1-d2b37802` (image ID
  `sha256:9222029f2f1cfbeaaed6630f9c69ab375db8883eb6678028d03063da04743871`);
  RepoDigest сохраняет exact manifest digest.
- Проверки E3: no-network base-reference probe прошёл и был удалён. На VM113
  уже присутствует ранее собранный UI `max-postiz-linux:0.15.28-e3-28f80a792983`
  (`sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9`).
  Существующие VM113 receipts подтверждают сценарий сначала для `news`, затем
  для четырёх профилей, PostgreSQL/RLS и browser reload 4/4. Этот проход UI заново
  не собирал и браузер не запускал; сейчас четыре UI-контейнера имеют статус
  `Exited (143)`. Число работающих контейнеров до и после импорта — 37.
- Исправленный текущий read-only срез дисков после удаления временного архива:
  `/srv/editorial-containers` — 90 135 883 776 байт свободно (157 GiB volume);
  `/srv/max-postiz-e1` — 9 479 069 696 байт свободно (49 GiB volume).
  VM113 `running`, VM112 `stopped`.
- Ограничения: UI-acceptance дана по сохранённым синтетическим квитанциям от
  27 ноября; текущее повторное открытие четырёх UI-контейнеров не выполнялось.
  Реальных отправок и изменений рабочих серверов нет; E0–E8 в целом остаются
  незавершёнными.

## 1.0.463 — 2026-11-28, Europe/Moscow

- E8/D10: дополнительно восстановлены 12 БД из отдельного off-host inventory
  архива в PostgreSQL 16.15 scratch-контейнер на VM113 (`--network=none`, без
  опубликованных портов и persistent volume). Для каждой БД проверены таблицы,
  полные COPY-строки, пустые таблицы и sequence values против исходного dump;
  все 12 fingerprint совпали (40 editorial, 88 Postiz и 37 Temporal таблиц на
  профиль; 660 всего).
- Проверки: SHA outer archive и manifest, повторная проверка 17 member SHA,
  `postgres --version 16.15`, 12/12 restore, отсутствие остаточного scratch
  контейнера, совпадение идентификаторов всех ранее работавших контейнеров до и
  после прогона. Первая конфигурация с переопределённой `listen_addresses` не
  прошла readiness; контейнер удалён, успешный запуск выполнен командой образа
  по умолчанию в изолированной сети.
- Ограничения: это отдельный набор компонентных снимков, не общий consistent
  backup; приложения к clone не подключались, browser credentials и внешнее
  состояние не восстанавливались. A19/D10 и полный E8 остаются открытыми.

## 1.0.463 — 2026-11-28, Europe/Moscow

- E8/D10: дополнительно восстановлены 12 БД из отдельного off-host inventory
  архива в PostgreSQL 16.15 scratch-контейнер на VM113 (`--network=none`, без
  опубликованных портов и persistent volume). Для каждой БД проверены таблицы,
  полные COPY-строки, пустые таблицы и sequence values против исходного dump;
  все 12 fingerprint совпали (40 editorial, 88 Postiz и 37 Temporal таблиц на
  профиль; 660 всего).
- Read-only проверка также сверила 17 member SHA и visibility индексы, затем
  подтвердила удаление scratch-контейнера и неизменность ID ранее работавших
  контейнеров. VM113: Docker root `/srv/editorial-containers` на отдельном
  157-GiB томе, свободно 83.9 GiB; отдельный `/srv/max-postiz-e1` — 49 GiB,
  свободно 8.9 GiB; доступно 8.5 GiB RAM. Proxmox показал VM113=`running`,
  VM112=`stopped`.
- D12 наблюдатель на Windows остаётся активным: 272 записи с 19:55 до 00:26,
  один недоступный probe занял 36 минут; после него несколько последовательных
  снимков выполнены с интервалом в секунды. Этот интервал не является непрерывным
  одноминутным 72-часовым доказательством; контроллер не перезапускался.
- Проверки: pinned `postgres --version 16.15`, 12/12 isolated restore, hashes,
  row/empty-table/sequence fingerprints, контейнеры до/после, `git diff --check`.
  Первая конфигурация с переопределённой `listen_addresses` не прошла readiness;
  контейнер удалён, успешный запуск выполнен командой образа по умолчанию в
  изолированной сети.
- Ограничения: это отдельный набор компонентных снимков, не общий consistent
  backup; приложения к clone не подключались, browser credentials и внешнее
  состояние не восстанавливались. A19/D10 и полный E8 остаются открытыми.

## 1.0.462 — 2026-11-28, Europe/Moscow

- E8: сверены все 17 файлов отдельного visibility inventory по SHA-256 и
  read-only сопоставлено состояние целевого `temporal_visibility_v1_dev` на
  четырёх Elasticsearch VM113. Mapping и нулевое число документов совпали в
  news/trend-media; отсутствие индекса совпало в recipes/finance.
- Полный каталог не признан идентичным: два краткоживущих Elasticsearch
  log/ILM system-индекса присутствовали в архиве и отсутствовали в текущем
  срезе. Проверка не меняла контейнеры или данные; README обновлён по результату.
- Проверки: локальная проверка outer/member SHA (17 из 17), read-only QGA →
  `docker exec`/HTTP GET к четырём Elasticsearch, сравнение mapping/health/docs
  и `_search` total, `git diff --check`. Реальных отправок не было; VM112 и
  рабочие серверы не трогались.
- Ограничения: двенадцать DB dumps из этого архива не восстанавливались;
  отдельные component snapshots не являются общей recovery point. Полные E8,
  A19/D10, mixed soak и A22/D12 остаются открытыми.

## 1.0.461 — 2026-11-27, Europe/Moscow

- E8/A19: восстановлен проверенный off-host bundle на VM113 из отдельной
  DPAPI-копии. SHA архива совпал до и после передачи; закреплённый образ
  PostgreSQL 16.15 совпал с config и платформой исходного OCI-графа, проверены
  все 14 слоёв и DiffID.
- `check_received_fixture.sh` теперь после `pg_restore` сравнивает fingerprint
  всех COPY-строк, пустых таблиц и sequence values с logical stream исходного
  dump. На VM113 проверены 13 баз, четыре scope роли и 16 архивов файловых
  деревьев; контроль завершился за 9 секунд, временный контейнер удалён.
- Проверки: `bash -n`, точная проверка Docker image/`postgres --version 16.15`,
  read-only сверка VM112=`stopped`/VM113=`running`, повторный off-host restore
  checker с code 0, отсутствие остаточного контейнера, `git diff --check`.
- Ограничения: контрольные точки компонентов раздельные, не являются общей
  production recovery point. Четыре Temporal visibility JSON в отдельном
  17-файловом архиве ещё не сопоставлены с журналом/живым состоянием; A22/D12,
  смешанный 72-часовой soak и production readiness остаются открытыми. Отправок
  и изменений рабочих серверов не было.

## 1.0.460 — 2026-11-27, Europe/Moscow

- Обновлён вводный статус README по текущей истории: E8 уже ведётся, но полная
  приёмка, mixed soak/A22/D12 и production cutover остаются открытыми. Добавлена
  справка owner API профилей: маршруты, заголовки platform-v1, поля команд,
  ошибки и границы polling-only; ссылки добавлены в оба README.
- Сверено с `profiles/profiles_api.py`, `registry.py`, `profile_activation.py`,
  finance/recipe readers, схемой профиля и существующим API тестом.
- Проверки: AST-сверка маршрутов с API: 9 из 9; проверка локальных ссылок,
  `git diff --check` и нормализация README к LF; тесты и серверы не запускались.
- Ограничения: это документирование реализации и синтетических acceptance;
  PostgreSQL/browser read-back, полная E3/E8 приёмка и live-send не заявлены.
## 1.0.459 — 2026-11-27, Europe/Moscow

- Finance E8 переиспользует read-only native source-preview с явным
  `expected_profile="finance"`; обычный вызов по умолчанию по-прежнему
  ограничен news. Добавлена регрессия на явное finance-разрешение и отказ
  неявному чтению finance из news-маршрута.
- Проверки exact 0.15.28: finance prepare — 4 passed, 2 пропущены без
  выделенных PostgreSQL DSN/source; Ruff, py_compile и `git diff --check`
  прошли.
- Ограничение: DB-backed preview и finance PostgreSQL acceptance требуют
  отдельной тестовой DSN; внешних отправок не было.

## 1.0.458 — 2026-11-27, Europe/Moscow

- Исправлен E8 finance bulletin: при разрешении источника только на `summary`
  публикационный текст содержит заголовок, ссылку и проверенное краткое
  резюме, а не полный текст источника. В доказательствах остаётся только SHA
  исходного текста и provenance.
- Восстановлены без изменений исторические записи CHANGELOG 1.0.457, 1.0.315,
  1.0.272 и их исходные разделители.
- Проверки exact 0.15.28: finance prepare — 3 passed, 2 пропущены без
  выделенных PostgreSQL DSN/source; Ruff, py_compile и `git diff --check`
  прошли.
- Ограничение: PostgreSQL-backed finance acceptance не запускалась; внешних
  отправок не было.

## 1.0.457 — 2026-11-27, Europe/Moscow

- E7/A12, агент 0.15.28. Подготовлена новая отдельная paused/manual ревизия fictional trend-профиля для одного private Wan video test; профиль прочитан ограниченной ролью. В disposable e7_control_ee928c4c8f52_fixture сохранён immutable video job trend-glass-video-54347ed84e43cec57b1bec7c5c6681050c7f5ed1, request SHA-256 0da29c46…615a209; event history содержит только prepared. Selection/source, отдельные video terms, три model artifacts, Apache-2.0 evidence, workflow и backend binding закреплены в snapshot.
- Независимый read-only readback ограниченной ролью подтвердил profile revision sha256:e9026bc367c891de7dc6b9b6311034df3e7d0051ccfd17ef55ec5520555721e7, paused/manual, video enabled только для synthetic test, 0 enabled sources, 0 targets, роль без privileged flags и membership. Receipt SHA-256 c26cf990…1d43a2d. Локально exact 0.15.28: 3 tests passed, Ruff и py_compile passed. Submit/inference/C05/video QA не выполнялись; rights остаются unknown, publishable=false, sends=0.

## 1.0.456 — 2026-11-27, Europe/Moscow

- E8, VM113, агент 0.15.28. Зафиксирован конечный результат запуска Ministral для baked-apples-v4. Обработано 3695 токенов, сгенерировано 1024, сервер сообщил truncated=0. Сверены состояние unit, остановка контейнера и отдельные записи обоих сервисов. C03 зарегистрировал два неизвестных исхода, C04 сохранил running. Решение S10 отсутствует; повторных запросов и отправок не было.

## 1.0.455 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. Проверяющий скрипт рецепта повторно строит весь перевод из оригинала, нормализованного рецепта и сохранённых байтов MADLAD. На VM113 четыре сегмента baked-apples-v4 воспроизвели сохранённый документ и русскую ревизию 3.
- Исправлен HTTP-стенд Ministral для проверок ёмкости контекста. В отдельном локальном PostgreSQL успешно прошли два сквозных случая (одобрение и отказ с синтетическим ответом), отдельно прошёл тест целостности сегментов. На VM113 проверен контекст 8192. Фактическое решение S10 и полный профильный soak требуют отдельного результата.

## 1.0.454 — 2026-11-27, Europe/Moscow

- E8: добавлен runner изолированной репетиции Temporal visibility, который проверяет SHA private PG dump, восстанавливает его только в отдельный scratch-контейнер и запускает штатный autosetup точного Temporal image; тесты подтверждают pins, внутреннюю сеть, отсутствие портов и сохранение счётчиков. Postiz idle-кандидат сохраняет точные Node/Next production commands и PM2, убирая per-role pnpm wrappers только в новом отдельном image tag; исходные E3 image/Compose не меняются.
- Проверки: exact Python environment 0.15.28, py_compile, 13 локальных tests и Ruff прошли. Ограничения: Temporal candidate не запускался из-за выделенного trend memory window; PM2-кандидат проверен только статически, не собран и не измерен. Runtime acceptance/capacity не заявляются.

## 1.0.453 — 2026-11-27, Europe/Moscow

- E7/A12, 0.15.28. Подготовлены отдельные синтетические terms и runbook для одного приватного Wan video job на сохранённой fictional trend selection. Указаны exact source/selection/model/workflow/license hashes, одноразовый submit, no-resubmit при unknown, выгрузка Comfy перед C05/video QA и обязательное сохранение `review_only`, `rights=unknown`, `publishable=false`.
- Terms допускают использование только авторского текста в одном изолированном видео-тесте и приватную проверку; права на модель и output для внешнего использования не заявляются. Условия не переносятся на предыдущий PNG. Документация проверена `git diff --check`; WAN job/inference, C05 и visual QA нового видео не запускались. Следующий heavy запуск ждёт отдельного VM113 resource window.

## 1.0.452 — 2026-11-27, Europe/Moscow

- E7/A12, synthetic trend, агент 0.15.28. Изолированное задание связало selection/score, исходный synthetic material, отдельные image-generation terms, model/workflow pins и backend binding. Профильная ревизия применялась отдельным disposable admin-соединением; ограниченная `score_reader` прочитала точную ревизию без расширения её прав.
- На VM113 один durable Comfy CPU submit прошёл `prepared → submitted → running → completed`; повторной отправки не было. Выход PNG 512×512, 572620 байт; SHA-256 до/после C05 — `91f21f7a…b9e656`. Comfy 0.46.0 peak `7516192768` байт при лимите 7 GiB, OOM=0, минимум MemAvailable 3953724 KiB. После остановки Comfy один C05/S06 write/readback дал integrity `verified`, revision 1. Byte QA: Pillow decode/verify, одно durable media-QA событие revision 6.
- Состояние сохраняется `review_only`, `rights=unknown`, `publishable=false`, отправок 0. Независимый визуальный осмотр отмечает частичное соответствие: теплица и цветы видны, но стеклянность большинства растений выражена слабо; approval не ставился. Приватные PNG и receipts остаются в ignored `data/platform-e7/trend-generation-prep-20261127-v1/`; QA receipt SHA-256 `dba7a9e5…f78aa02`. Video inference не выполнялся.

## 1.0.451 — 2026-11-27, Europe/Moscow

- E8, 0.15.28. Из 21 пропуска канонического Linux-прогона 12 тестов Owned Monitor прошли в отдельном PostgreSQL 17.11 со штатным именем кластера и портом, ещё 3 теста PowerShell прошли на Windows. Оба дополнительных запуска завершились кодом 0. Оригинальный XML канонического прогона сохранён. Открыта проверка 6 Linux-тестов в делегированной cgroup.

## 1.0.450 — 2026-11-27, Europe/Moscow

- A19/A22. Наблюдатель очереди сверяет рабочую БД отправителя и обе привязки MAX/Telegram до подготовки, а затем при каждом измерении. Входные данные всех четырёх сценариев сверяются с профилем и фактической БД, повтор ранее использованного черновика отклоняется до вызова make_variants. Проверки читают PostgreSQL без записи.
- На двух локальных PostgreSQL БД с настоящей инициализацией Hub 0.15.28 и одинаковыми нулевыми очередями прошли собственные проверки и отклонены чужой профиль, привязки и идентификатор БД. Содержимое всех 40 таблиц до/после совпало. Отпечаток приватного отчёта f28ad299ece61c7476733630a62737c213d7dafc1354f9c7125d3e286cd2808c. В полном наборе deployment/e8 с фикстурами 0.15.28 на Windows прошли 108 тестов, 4 пропущены. Эта проверка дополняет текущую репетицию и не засчитывает часы A22.

## 1.0.449 — 2026-11-27, Europe/Moscow

- E8, канонический Linux-прогон исходного агента 0.15.28. Штатная команда scripts/check.py --postgres --test-timeout 21600 прошла с изолированным PostgreSQL и включённой песочницей Chrome. Независимый разбор JUnit XML показал 8 689 тестов: 8 668 успешных, 21 пропуск по условиям среды, 0 failures и 0 errors. Хеши отчётов и ограничения зафиксированы в deployment/e8/README.md. Смешанная приёмка платформы на VM113 продолжается.

## 1.0.448 — 2026-11-27, Europe/Moscow

- D12/A22, 0.15.28. Добавлены минутные измерения памяти контейнеров ролей в журнал смешанной нагрузки. В выборку входят RSS, число процессов, cgroup memory.current/peak, anon/file и oom_kill. Сборщик проверяет владельца cgroup и не учитывает исчезнувший процесс или PID, перешедший в другую cgroup. На VM113 прочитаны четыре API и отдельный CPU ComfyUI: RSS ComfyUI 548462592 байта, пик cgroup 831004672 байта до генерации, OOM 0. Прошли 18 локальных тестов capacity/soak. Измерение после прогрева и полный 72-часовой интервал остаются открытыми.

## 1.0.447 — 2026-11-27, Europe/Moscow

- A22/E8. Контроллер измеряет p95 собственной проверкой API из релиза: проверяет образ и изоляцию контейнера, выполняет одно начальное и 25 последующих чтений профиля. Команда плана не может заменить измерение. При превышении двух секунд журнал сохраняет измеренное значение и проверка завершается неуспешно.
- На VM113 по 25 чтениям каждого API получены p95: news 10,73 мс, recipes 11,82 мс, finance 8,40 мс, trend-media 19,66 мс. Прошли 7 тестов контроллера. Это отдельная выборка API в окно подготовки trend-media; Postiz и Temporal временно остановлены, 72-часовая смешанная нагрузка ещё не проверена.

## 1.0.446 — 2026-11-27, Europe/Moscow

- D11/E8, агент 0.15.28. Рендер экземпляров и control plane, профильный API и стенд Postiz задают ротацию журналов Docker: до трёх файлов по 4 МиБ на контейнер. В 13 конфигурациях сверено 31 объявление сервиса; прошли 52 локальных теста. На VM113 в изолированном контейнере из 16 386 синтетических строк сохранилась 9 071 строка: начальная метка удалена ротацией, последняя доступна через docker logs. Параметры действуют при создании контейнеров; текущие редакционные стеки этой проверкой не пересоздавались.
- A24. Исходный архив контрольной точки b43d5da собран из чистого checkout, проверен и распакован: 2 387 файлов, версия 0.15.28, SHA-256 2bd1679421d1f80e342b9147c41b00c6fd8dfccd2b21ebf6b6ba9d9d6ca69d3a. Пять выбранных файлов дополнительно совпали с Git побайтно. Настройки ротации внесены после этой контрольной точки.

## 1.0.445 — 2026-11-27, Europe/Moscow

- E8/D10, VM113. Перед ремонтом поиска в recipes и finance проверены namespace: в каждом default нет исполнений, в temporal-system сохранены 4 исполнения, включая 2 current. Все 12 профильных БД скопированы и восстановлены в изолированных PostgreSQL, отпечатки данных совпали. На D: сохранён проверенный зашифрованный архив этих дампов и четырёх описаний состояния видимости. Штатное восстановление пропавших индексов ещё предстоит.

## 1.0.443 — 2026-11-27, Europe/Moscow

- E3/E8, VM113, 0.15.28. Готовность Temporal для новых стендов требует успешного чтения namespace и списка процессов. На четырёх действующих тестовых контейнерах выполнена точная команда Compose: news и trend-media вернули 0; recipes и finance — 1 после истечения срока запроса списка.
- Новый read-only скрипт отдельно сверяет индекс, прикладное чтение и оба постоянных тома. Проверка VM113 завершилась кодом 1: индекс и чтение доступны в двух профилях из четырёх, проектные тома индекса и репозитория отсутствуют во всех четырёх. Это уточняет границы ранее пройденной проверки браузера. Для восстановления видимости и замены временных томов нужны отдельные проверки данных.

## 1.0.442 — 2026-11-27, Europe/Moscow

- E8, VM113, агент 0.15.28. Добавлена раздельная подготовка порций и постановка перевода в очередь. Переход ко второй фазе требует успешной нормализации и полного совпадения сохранённого задания с исходным. В новом контуре baked-apples-v4 штатный S08 завершил нормализацию с кодом 0. В PostgreSQL подтверждены две ревизии: 2 порции с 250 г яблок и 2 г корицы и 4 порции с 500 г и 4 г. В C04 одно завершённое задание.
- Для отдельной внутренней сети создан контейнер Ministral с окном 8192, ограничением памяти 7 GiB и весами только для чтения. В госте SHA-256 файла весов и самого llama-server совпали с закреплёнными. Статус контейнера created; запуска модели и вердикта по яблокам ещё нет.

## 1.0.441 — 2026-11-27, Europe/Moscow

- E8, стенд рецептов. Рендер Compose и запуск нормализации принимают точный идентификатор новой политики baked-apples-v4. Оба скрипта проверены py_compile. Допуск ограничен перечисленными синтетическими политиками.

## 1.0.440 — 2026-11-27, Europe/Moscow

- E8, рецепты 0.15.28. Добавлен отдельный синтетический источник baked-apples-v4 для следующего прохода S08–S10. У него собственные исходный текст, адрес, рецепт, trace и политика. Локально сверены три исходных набора, идентификаторы, ингредиенты и шаги с оригиналами. Модельное заключение для яблок ещё не получено.

## 1.0.439 — 2026-11-27, Europe/Moscow

- E8, рецепты, агент 0.15.28. На VM113 журнал исходного запроса cucumber-v3 показал окно 4096 и truncated=1. На вход пришлось 3661 токенов, на ответ — 435 при бюджете 1024. Сохранённый вердикт отсутствует. Запрос повторно не выполнялся.
- S15 перед началом эффекта генерации сверяет модель и ёмкость единственного слота, применяет штатный шаблон llama.cpp и считает токены штатным токенизатором. В окно должен помещаться весь вход и весь согласованный бюджет ответа. Проверки границ и срока запроса прошли локально, 5 тестов; Ruff прошёл. Новый сквозной прогон с увеличенным окном ожидает отдельного материала и свободной памяти VM113.

## 1.0.438 — 2026-11-27, Europe/Moscow

- D10/E8, VM113: штатный snapshot Elasticsearch 7.17.27 успешно восстановлен в новый изолированный узел. Схема индекса взята из E3 news, в отдельную БД поиска внесена одна синтетическая запись Temporal. После пересоздания исходного контейнера запись и mapping сохранились. Затем snapshot LaAarweTQWunAG061KXBOA восстановлен в пустой целевой проект, запись и mapping совпали. Фактический mount репозитория на целевом узле проверен как read-only; сеть none. Unit завершился с кодом 0. Исходные редакционные узлы этим прогоном не мигрировались.

## 1.0.437 — 2026-11-27, Europe/Moscow

- D10/E3: добавлена конфигурация постоянного тома индекса Temporal и отдельного тома snapshot-репозитория Elasticsearch 7.17.27. На VM113 docker compose config для четырёх тестовых проектов показал восемь разных томов. В существующем news обнаружены tmpfs, отсутствие path.repo и пустой индекс temporal_visibility_v1_dev. Исходные E3 контейнеры не пересоздавались.
- Добавлен изолированный сценарий проверки штатного snapshot API: реальная схема Temporal, синтетическая запись, пересоздание исходного узла, восстановление в новый узел из репозитория только для чтения. py_compile прошёл. Живая проверка этого сценария ожидает свободного окна моделей.

## 1.0.436 — 2026-11-27, Europe/Moscow

- E8/D10: данные четырёх Redis 7.2.16 на VM113 сохранены штатным экспортом RDB и восстановлены в отдельных контейнерах без сети. Проверены SHA-256, целостность RDB и соответствие ключей, значений и абсолютных сроков истечения во всех 16 логических БД каждой редакции. В момент проверки эти четыре экземпляра были пустыми.
- На отдельном непустом тестовом экземпляре та же процедура восстановила строку с TTL и hash с тем же именем в другой логической БД. В редакционные Redis тестовые ключи не добавлялись. Общая согласованная точка восстановления Redis с БД и файлами остаётся открытой.

## 1.0.435 — 2026-11-27, Europe/Moscow

- E8/A19: том Postiz создаётся как кандидат с уникальной меткой запуска. Перед подключением проверяются SHA-256 завершённой квитанции, принадлежность профилю и актуальное содержимое тома. Поддержаны прежние завершённые квитанции. Сценарий использует неизменяемый ID образа и проверяющий скрипт из того же каталога.
- На VM113 повторно созданы и проверены четыре изолированные копии uploads, квитанция сохранена вне VM (SHA-256 4e41f85e3e76bbbd677601b0e42774a33c74a61eabe3bea8a25e7275b9c8662d). Исходные mounts всех четырёх контейнеров сверены отдельно. Локально 5 тестов прошли, один symlink-тест пропущен на Windows. Одновременный снимок всех компонентов ещё не проверен.

## 1.0.434 — 2026-11-27, Europe/Moscow

- E8/A19: на VM113 проведён откат с PostgreSQL 16.15. Миграции 0.15.28 развернули исходную БД и два пустых клона через приватный Unix socket. Обе копии восстановились с прежними ID/hashes отправок. Состояние unknown и пауза сохранились, сообщений в двух независимых синтетических inbox не прибавилось. Четыре теста прошли при отключённой сети. В README приведён порядок воспроизведения. Этот тест покрывает откат Hub, общий откат всех стеков остаётся открытым.

## 1.0.433 — 2026-11-27, Europe/Moscow

- На VM113 точный агент 0.15.28 прошёл synthetic-only E7 trend selection в двух свежих `_fixture` клонах PostgreSQL. Проверены source/terms/publisher hashes, scoring provenance, CAS, replay/idempotency и cross-instance RLS отказ; независимый readback подтвердил три observations, один score и одну selection. Seed counts не изменились.
- Runner завершился с exit 0 в лимитах 768 MiB / 1 CPU. Генерация и visual review не выполнялись, подписи нет, результат `publishable=false`, внешних отправок 0. Остановка коснулась только двух тестовых DB контейнеров; их volumes сохранены. Игнорируемая приватная квитанция содержит selection ID, score и полную provenance; публичная квитанция runner SHA-256 `857ba06ac62fb28e64759c30b457ec59e590a0c3b8c8831c357780aedbb3d4b6`.

## 1.0.432 — 2026-11-27, Europe/Moscow

- E8 C05 replay теперь открывает согласованный временный снимок `manifest.sqlite3` + WAL, проверяет стабильность исходных файлов и читает снимок через SQLite `mode=ro`; transient SHM/база/объекты источника не меняются, схема не мигрируется. NEWS source/evidence replay также читает без eager writer; writer создаётся только на новом C05 effect и затем обновляет read snapshot.
- Финансовый replay связывает каждый peer fact preview с его C05 source receipt, scope, identity, SHA и quote bytes; повторный read-only набор обязан дать тот же полный preview и rights evidence. На exact 0.15.28 прошли 15 тестов; два PostgreSQL acceptance теста пропущены без четырёх fixture DSN. Ruff, py_compile и diff-check прошли. VM не менялась; полный DB/VM finance прогон остаётся открытым.

## 1.0.431 — 2026-11-27, Europe/Moscow

- E8/A19: добавлена проверка двух зашифрованных резервных копий штатного Hub 0.15.28. Первая снята в паузе перед синтетической отправкой, вторая — после записи сообщения в отдельном MAX inbox и потери подтверждения. Обе восстановлены в новые БД. Проверены ID и hashes обеих отправок, пауза адресатов, сохранение unknown и неизменное число сообщений после штатного publish_due.
- Локально и в отдельном Linux-контейнере на VM113 (network=none, без реальных отправок) прошли четыре теста. В этом сценарии использовались SQLite и два независимых inbox; перенос нескольких PostgreSQL БД и томов — отдельная проверка.

## 1.0.430 — 2026-11-27, Europe/Moscow

- Совместимость synthetic trend profile с закреплённым 0.15.28 validator: publisher group evidence остаётся у каждого disabled source, но не записывается в `topics.publisher_groups`, которое эта версия schema не принимает для `trend-media`. Ошибка PROFILE_INVALID из первого гостевого профиля отражена; никаких observations, scores или selections не появилось. Добавлена regression проверки источников/прав и paused state.
- Exact 0.15.28 локальный trend scoring/selection + fixture suite: 32 passed; Ruff и py_compile прошли. Повторная PostgreSQL попытка требует новых `_fixture` database clones. Предыдущая изолированная clone сохранена для истории, seed базы не менялись.

## 1.0.429 — 2026-11-27, Europe/Moscow

- E8, VM113: финансовый выпуск прошёл четыре реальные генерации на 0.15.28 (Qwen classify, три сегмента MADLAD, Qwen draft и независимый Ministral verify). В PostgreSQL один материал, один черновик и ноль dispatch. Рецензент вернул verified=false, 10 замечаний; SHA-256 сырого ответа c15b973c9cca0d566c77a651e5f4500cff330c1c2241886b8ca7b28b3c4f8f89. Итог review_required: CLAIM_NOT_IN_BODY, EDITOR_REVIEW_REQUIRED, TRANSLATION_EDITOR_REVIEW, UNSUPPORTED_NUMBER. Исходная историческая цена 12.50 SYN, в тексте 12,5; UTC timestamp и инструмент не сохранены в исходной записи целиком в той же форме. Ни одного OOM kill по журналам контейнеров. Повтор задания не выполнялся.
- Полный штатный scripts/check.py --postgres на закреплённом исходном архиве: 8645 passed, 43 skipped, 1 setup error. Браузерная фикстура VK исчерпала 32 соседних порта. В её диапазоне обнаружен зарезервированный Windows блок 55891–55990. Семь параметров этой группы прошли отдельно на том же исходном дереве; полный результат остаётся failed.

## 1.0.428 — 2026-11-27, Europe/Moscow

- E7 acceptance Compose теперь монтирует обе пары ролей, которые использует штатный `trend_score_integration`: отдельные `*_TEST_DSN_SECRET_FILE` для клонирования и ограниченные `*_DSN_SECRET_FILE` для runtime чтения/записи. Имена ролей и значения DSN остаются только в закрытых файлах.
- Exact 0.15.28 unit/regression: 32 trend scoring/selection + fixture tests passed; Ruff and py_compile passed. Первый гостевой запуск создал отдельную пустую clone pair, но не зарегистрировал профиль и не записал observations/scores/selections; read-only сверка подтвердила, что fixture seed counts не менялись. Следующий сохранённый runner раскрыл отсутствующие runtime DSN mounts и корректно skipped до новых БД. Compose wiring исправлена; end-to-end PostgreSQL результат ещё предстоит.

## 1.0.427 — 2026-11-27, Europe/Moscow

- E8/D11: смешанный контроллер проверяет свободные байты и иноды рабочего тома после опроса и до записи новых фактов или вызова редактора. Минутный наблюдатель останавливает прогон с отдельной причиной по исчерпанному ресурсу. Старые планы получают настраиваемый резерв в 128 инодов.
- Шесть локальных тестов контроллера прошли, включая оба случая отказа до записи. На VM113 в живом замере доступны 9 489 158 144 байта и 3 177 327 инодов. Том не заполнялся искусственно.

## 1.0.426 — 2026-11-27, Europe/Moscow

- E8: при прямом запуске синтетического Hub перед открытием БД и транспортов проверяются IPv4 и IPv6. Внешний маршрут IPv6 по умолчанию блокирует запуск даже при изолированном IPv4.
- Регрессионный тест проверил изолированную сеть и два варианта внешнего маршрута. На VM113 проверка реальных таблиц прошла в контейнере агента 0.15.28 с сетью none. Реальных отправок не выполнялось.

## 1.0.424 — 2026-11-27, Europe/Moscow

- E8, VM113: из Git-архива 4a9cbcc доставлены модули проверки; SHA-256 переданного архива совпал в госте. На изолированном контейнере образа 0.15.28 с сетью none и двумя томами только для чтения штатная сверка подтвердила все контрольные суммы: finance 27, news 16, recipes 27, trend-media 18. Этот прогон проверил код в контейнере. Приёмка четырёх редакций под одновременной нагрузкой продолжается.

## 1.0.423 — 2026-11-27, Europe/Moscow

- E8 сверяет SHA-256 транзитивно импортированных модулей независимой проверки четырёх профилей до запуска смешанного прогона. Для финансов охвачены журнал генераций и хранилище фактов, для медиа — выбор тренда и контроль видео. Расхождение блокирует старт.
- Проверка контроллера версии 0.15.28: пять локальных тестов, включая подмену хеша зависимости. Полный прогон 72 часа остаётся открытым.

## 1.0.425 — 2026-11-27, Europe/Moscow

- E7 trend acceptance Compose использует только две явно заданные внешние тестовые сети `EDITORIAL_CONTROL_NETWORK` и `EDITORIAL_TREND_NETWORK`; тестовая служба больше не требует Docker-пула для `*_default`. Контейнер получает доступ ровно к выделенным registry/observation fixture сетям.
- Добавлен из-за исчерпания VM113 automatic address pools при конфигурации прежнего тестового Compose; runtime acceptance будет отражён после повторного запуска. До этого commit локальный smoke E7 остановился до старта тестового контейнера и до подключения к БД; данные не менялись.

## 1.0.421 — 2026-11-27, Europe/Moscow

- E8/D12: добавлена 72-часовая read-only процедура с отдельными каналами Proxmox `qm status`, guest `capacity_observer` и application `monitor_watchdog` версии 0.15.28, включая локальный QGA command для текущей Windows станции. Зафиксировано отсутствие реального коррелированного VM stop/recovery свидетельства и различие между потерей guest probe и остановкой VM. Среда и CLI-параметры проверены локально; окно не запускалось, VM не менялась, D12 acceptance не достигнута.

## 1.0.420 — 2026-11-27, Europe/Moscow

- При оценке памяти E8 Linux-проба учитывает объём swap и скорость чтения/записи страниц отдельно от I/O тома данных. Старые снимки поддерживаются, скорости через пропуск или сброс не вычисляются. Неожиданный выход гостевого наблюдателя останавливает прогон с ошибкой. 14 тестов прошли. Независимый наблюдатель на Windows получил от VM113 реальные счётчики swap при работе финансового стенда. Эти измерения покрывают короткое окно; A22 остаётся открытым. Агент 0.15.28.

## 1.0.422 — 2026-11-27, Europe/Moscow

- Расширен E7 trend-selection acceptance result: сохраняются точные profile revision, score/selection IDs, score, selected topic, observation IDs, полная hash-only provenance и source/terms/publisher fixture hashes. Это позволяет независимому QA проверить выбор по тем же staged inputs; публикационная готовность остаётся false.
- Локальная exact 0.15.28 regression: 31 trend scoring/selection и synthetic-fixture tests passed; Ruff и py_compile прошли. PostgreSQL acceptance будет описан отдельной квитанцией. VM/БД для этой записи ещё не запускались.

## 1.0.419 — 2026-11-27, Europe/Moscow

- Добавлена изолированная synthetic-only trend fixture: авторский fictional source и terms, три distinct publisher-group/region evidence записи, точные content/terms/rights hashes и paused/manual trend-media профиль без активных источников, медиа-генерации и targets. Shared E7 DB integration теперь использует эту фикстуру вместо демонстрационных AI наблюдений. Добавлен hash-bound deterministic score/selection regression и pending handoff независимому reviewer; ни подпись, ни готовность, ни внешние права для результатов не созданы.
- Проверки на exact 0.15.28: trend scoring/selection и synthetic fixture — 31 passed; Ruff и py_compile трёх изменённых Python-файлов прошли. Live/PG integration, VM и inference не запускались. Ограничение: это синтетическая локальная проверка, не доказательство реальной популярности, модели или права внешнего использования.

## 1.0.418 — 2026-11-27, Europe/Moscow

- До и после модельной проверки NEWS повторно читаются действующая редакция профиля, исходное событие, его права, свежесть и квитанция опроса. Изменение источника при обработке блокирует положительный результат. Девять целевых тестов прошли, включая отзыв источника после ответа модели и сохранение unknown без второй попытки. Проверка синтетическая, агент 0.15.28.

## 1.0.417 — 2026-11-27, Europe/Moscow

- Проверка перевода NEWS получает C05-ссылку из курсора psycopg и сопоставляет её с точным успешным опросом и хешем его состояния. В снимке защиты от побочных действий учитываются также hub_approvals. На VM113 проверены настоящие исходные байты feed-01 и отказ при подмене идентификатора экземпляра, опроса и хеша состояния. Три локальных PostgreSQL-теста прошли. Агент 0.15.28; публикаций и модельных вызовов в этой проверке не было.

## 1.0.416 — 2026-11-27, Europe/Moscow

- Проверен холодный запуск отдельного рецептурного стенда VM113 для `cucumber-v3` из 86965aa. Проверены архив 66 файлов, пять Docker-образов без сети, готовность C03/C04/C05 и конфигурация восьми сервисов. Аудируемый источник и политика имеют новые хеши. Изолированный S08 пересчитал 150 г огурца и 1 г соли с двух на четыре порции. В гостевой БД 0 заданий и 0 модельных эффектов. Состояние раннего неизвестного результата находится в прежней БД. Новое модельное испытание ожидает свободного окна VM113 после finance.

## 1.0.415 — 2026-11-27, Europe/Moscow

- Передача квитанции NEWS в независимую проверку теперь создаёт файл от UID 10001 с режимом 0600; на VM113 в контейнере без сети проверены чтение исходного JSON и запрет перезаписи. Завершение модельного стенда сохраняет состояния генераций и счётчики перед остановкой БД, включая ранние ошибки. Проверены синтаксис Bash и три комбинации кода завершения и сбоя сохранения. Агент 0.15.28. Полный модельный маршрут NEWS ещё открыт.

## 1.0.414 — 2026-11-27, Europe/Moscow

- На VM113 проверены нативные OpenCode и Ministral до вычисления ответа для одного рецепта. C03 зафиксировал создание сессии за 0,7 с, десять продлений lease и неизвестный исход отправки в модель через 600,1 с. S15 имеет потреблённое разрешение. Полный ответ, итог S10 и 72-часовой soak остаются открытыми. Публичных отправок и повторов не было.
- Для нового задания убран отдельный 600-секундный предел чтения S13/S15. Генерация использует остаток закреплённого срока S02 до 3600 с, прочие HTTP-таймауты остаются короткими. Добавлены независимая проверка принятого или отклонённого результата через C03/C05 и отдельный источник с огуречным салатом для будущего опыта. Проверки таймаутов и SSE прошли; обе ветви приёмки на двух парах локальных PostgreSQL прошли с новым читателем (2 passed за 45,46 с). Новый нативный модельный вызов пока не запускался.

## 1.0.413 — 2026-11-27, Europe/Moscow

- На VM113 matched-контроль с верным переводом получил структурированный отказ Ministral. Исходный ответ и три замечания сохранены; приёмка положительного решения открыта. На свежем стенде отдельно проверены ограниченная роль NEWS, пять TCP-правил SCRAM и отказ при неправильном пароле. Проверки не создавали отправок; агент 0.15.28.

## 1.0.412 — 2026-11-27, Europe/Moscow

- На VM113 инициализация профиля и роли NEWS прошла на 91b7510. Проверка pg_hba_file_rules выявила, что образ PostgreSQL оставлял trust для TCP loopback перед общим SCRAM-правилом. Новый стенд задаёт --auth-host при initdb и проверяет все активные TCP-правила до создания прикладных БД. Синтаксис bash проверен. Агент 0.15.28; гостевой повтор в отдельном кластере предстоит.

## 1.0.411 — 2026-11-27, Europe/Moscow

- На VM113 создание второй редакции NEWS и термов C05 прошло, но инициализатор роли остановился с NEWS_TRANSLATION_ROLE_CREDENTIAL_INVALID: стенд использовал trust и не передавал пароль администратора. Новый изолированный кластер создаётся с SCRAM и отдельными случайными учётными данными администратора и прикладной роли. bash -n прошёл. Повторная гостевая проверка нового кластера ещё предстоит. Агент 0.15.28.

## 1.0.410 — 2026-11-27, Europe/Moscow

- На VM113 подтверждены контрольная сумма и извлечение полного архива исходников 5f7ab3e с агентом 0.15.28. В полученном дереве пять Linux-тестов резервирования/восстановления тома прошли без сети. Полный прогон платформы с PostgreSQL на Windows: 880 passed, 3 skipped. Отдельно проверены Linux symlink и роль/изоляция журнала переводов в локальном PostgreSQL; этот прогон не включал Docker-регрессии E2 и независимый тест трендов с выделенными ролями. Канонический прогон агента и E8 в работе.

## 1.0.408 — 2026-11-27, Europe/Moscow

- В матрицу переиспользования добавлена цепочка финансового выпуска E8, включая чтение RSS, журнал событий, расчёт фактов, исходники C05 и проверку моделей. На чистом коммите 1dbe5c7 проверены хеши 264 путей платформы и 39 путей архива агента 0.15.28. На VM113 два синтетических опроса дали 20 записей, девять конфликтов и подтверждённый архивный источник. Полный финансовый inference и A22 остаются открытыми.

## 1.0.409 — 2026-11-27, Europe/Moscow

- NEWS E8 review-only теперь подключён к штатному model fixture runner. Setup создаёт отдельную synthetic rights revision с разрешением `full_translation`, сохраняет точные terms в C05 и создаёт минимальную per-instance PostgreSQL RLS роль для claims. Review вызывает `ArticleQuality.check_candidate` на уже сохранённых title/body текущего DraftRevision; несовпадение после нормализации завершает результат как unknown, без изменения native checks или draft. Добавлены CLI seed/review и PostgreSQL integration с реальными C05/RLS.
- Exact 0.15.28 проверки: 8 unit passed, 1 PostgreSQL integration passed на отдельном loopback disposable-кластере, Ruff и py_compile passed; shell syntax runner прошёл Git Bash. Кластер остановлен. Полный модельный запуск, VM, approval, dispatch и отправки не выполнялись; unknown/rejected исходы остаются reconciliation-only.

## 1.0.407 — 2026-11-27, Europe/Moscow

- Повторное чтение исходной новости блокируется, если в её событии после отбора зарегистрировано числовое расхождение. Проверка применяется при подготовке и независимой сверке черновика. В трёх тестах с локальным PostgreSQL проверены RSS, раннее чтение материала и блокировка после расходящегося наблюдения. Агент 0.15.28. Длительная смешанная нагрузка остаётся открытой.

## 1.0.406 — 2026-11-27, Europe/Moscow

- На VM113 прежняя финансовая лента из двух источников дала десять событий с десятью конфликтами, поэтому отбор корректно не нашёл подходящего материала. Для новой синтетической ленты подготовлены отдельные выпуски архива и пара заведомо расходящихся сообщений. Отбор связывает архив с точным RSS ID и повторно проверяет актуальность, права и версию события. Проверены 72 входных набора штатным кластеризатором, четыре варианта RSS и четыре теста финансового пути с PostgreSQL. Не запускались реальные отправки. Агент 0.15.28; E8 открыт.

## 1.0.405 — 2026-11-27, Europe/Moscow

- На VM113 проверена цепочка S08 → S02 → S09. В собственном C04 перевод тестового рецепта завершён, все четыре обращения к закреплённому MADLAD независимо записаны в C03. Для нативного LanguageTool 6.6 подтверждён HTTP 200 на русском контрольном тексте. Указаны фактические хеши сборки и политики. Внешних отправок не было. Результат S10 и приёмка 72 часов пока открыты.

## 1.0.404 — 2026-11-27, Europe/Moscow

- Исправлена проверка выбранного финансового события во время пополнения ленты. Проверка читает последнюю допустимую версию конкретного события с учётом срока и прав. Обычная выдача панели ограничена 20 строками. В четырёх тестовых PostgreSQL БД исходное наблюдение прошло проверку после прихода 21 отдельного события; после содержательного обновления оно стало недействительным. Прошли четыре целевых теста. Агент 0.15.28; финансовый inference и A22 открыты.

## 1.0.403 — 2026-11-27, Europe/Moscow

- На VM113 проверен почасовой финансовый писатель агента 0.15.28. Из 72 закреплённых входов обработан текущий, в отдельной PostgreSQL БД после двух вызовов одна строка. Прочитаны исходные байты C05, соседние часы заблокированы. Длительное наблюдение и модельная проверка выпуска остаются открытыми.

## 1.0.402 — 2026-11-27, Europe/Moscow

- Финансовая нагрузка E8 поддерживает 72 разные исторические котировки с заранее закреплёнными хешами. Контроллер вызывает выделенный писатель только в соответствующем реальном часу. Повтор сверяет сохранённую партию и дедупликацию PostgreSQL. Четыре проверки финансового стенда и три проверки контроллера прошли локально. На предыдущем полном прогоне платформы прошли 875 тестов, два пропущены. Непрерывные 72 часа на VM113 ещё не проверены. Агент 0.15.28.

## 1.0.401 — 2026-11-27, Europe/Moscow

- E8: добавлен read-only отчёт A22 по памяти четырёх UI E3 и отдельным singleton Qwen/Wan прогонам. Scope и временные снимки явно разделены; по ТЗ A22 требует четыре параллельных экземпляра и модельную нагрузку в mixed soak, но не четыре VM. Для зачёта full-stack UI должны оставаться активны во время модельной нагрузки. Совместный inference не запускался, конфигурации VM113 не менялись; ёмкость и A22 остаются неподтверждёнными.

## 1.0.400 — 2026-11-27, Europe/Moscow

- Финансовый выпуск E8 при подготовке и повторной проверке сверяет исходную котировку в томе C05 экземпляра, идентификатор квитанции, длину, SHA-256 и нормализованные поля с финансовой партией. На локальном PostgreSQL прошли два теста, включая подмену значения и квитанции. На VM113 подготовлены четыре тестовые базы и исходная синтетическая котировка. Сквозной финансовый inference ещё не подтверждён. Агент 0.15.28.

## 1.0.399 — 2026-11-27, Europe/Moscow

- Рецептурный профиль S13/S15 использует полный запрос OpenCode 2.0.17 с SSE. Сохраняются исходные байты ответа, остановка и терминатор потока. Проверка сверяет шаблон system prompt, независимые ID и дату сессии, параметры, текст решения и C05. Для нового протокола предусмотрена отдельная версия тестовой политики.
- Проверены обе ветви решения на изолированном PostgreSQL с исходными клиентами агентского wheel 0.15.28, тестовым HTTP и шаблоном из двух нативных сессий (2 passed за 48.35 с). Прошёл тест повреждённых SSE. Реальные рецептурные MADLAD, Ministral и HTTP LanguageTool на VM113 ожидают отдельной проверки.

## 1.0.398 — 2026-11-27, Europe/Moscow

- E8. Стенд моделей получил параметр finance. Он использует тот же образ агента и приватный маршрутизатор, создаёт дополнительную тестовую БД фактов, сохраняет вымышленную историческую котировку в C05 и фиксирует хеш пакета в одноразовом разрешении. Режим news остался значением по умолчанию.
- Два целевых теста с четырьмя PostgreSQL БД прошли. Авторизованное чтение C05 вернуло исходную котировку с точно теми же значением, валютой, площадкой и временем, что в пакете. Это подготовка к запуску финансового экземпляра на VM113.

## 1.0.397 — 2026-11-27, Europe/Moscow

- E8, финансовая редакция. Перед выдачей ready команда заново открывает четыре БД и проверяет сохранённый бюллетень, тему, время события, права и журналы классификации, автора и независимого рецензента версии 0.15.28. Использована существующая сверка модельных ответов новостного редактора.
- Интеграционный тест на четырёх отдельных PostgreSQL прошёл: обычный review_required сохранён, подстановка положительной метки без модельного журнала блокируется; обе синтетические очереди доставки пусты. В общем прогоне 871 passed, 2 skipped и 2 ошибки в изменяемом рецептурном wire-адаптере (несогласованный аргумент budget). Совместная работа настоящих моделей с финансовым бюллетенем требует отдельного гостевого испытания.

## 1.0.396 — 2026-11-27, Europe/Moscow

- NEWS gained a separate `review_only` machine-quality path pinned to agent 0.15.28 `ArticleQuality`. It requires an exact NEWS profile revision, explicit `full_translation` terms/evidence hashes for the source, hard news gates, and a byte-bound native `DraftRevision` that still carries `TRANSLATION_EDITOR_REVIEW`; it never edits native checks, approves, dispatches, or publishes. Quality trace and result are persisted as C05 `quality_evidence`, independently read back, and bound to a one-shot PostgreSQL claim. Rejection is terminal; unknown outcomes require reconciliation; exact replay reads the stored evidence without rerunning models or C05 writes. Existing RSS rights are not modified; the explicit grant exists only in the synthetic test fixture. Local exact 0.15.28 checks: 7 tests passed, Ruff and bytecode compilation passed; an isolated local PostgreSQL cluster passed DDL, claim/finalize/readback/replay and immutable-delete checks. No VM, live NEWS source, model endpoint, approval, or send was used. E8-controller integration and production role grants remain open.

## 1.0.395 — 2026-11-27, Europe/Moscow

- В инструкции рецептурных ролей записан фактический HTTP-контракт OpenCode 2.0.17 с S15. На VM113 обычный JSON при stream=false привёл к ошибке, при stream=true с корректно завершённым SSE команда прошла. Две независимо сохранённые сессии подтвердили точное совпадение системного текста после подстановки штатного ID. Хеши сырых тестовых запросов 7e6c1500866229ad9ff30a4512d8d45d2cf8a6ee0b7bbde0a279134c14d11848 и e770b9e4732027dbec5aa99caa12b80c036e55dbfcbd2f8a998b91397066c4a3.
- После исправления проверки образа LT полный локальный прогон платформы дал 865 passed и 2 skips (Windows symlink и отсутствующая пара DSN для trend runner). Два испытания аварий Docker выполняются отдельно в Linux. Для закреплённого пакета запущен отдельный канонический scripts/check.py --postgres с новой локальной БД; итог в этой записи ещё не зафиксирован.

## 1.0.394 — 2026-11-27, Europe/Moscow

- На VM113 собраны пять изолированных образов из 64 проверенных файлов коммита 0ca9fc5. В отдельной сети подняты PostgreSQL, C03/C04 и S06. Закреплены оригинал 79d84511… и политика d7e78b5c…. S08 завершил normalize, S02 завершил advance-workflow, C04 принял единственное задание translate. После чтения результата оба worker остановлены. В Compose исправлена передача tmpfs единым параметром.
- LanguageTool 6.6 упакован из исходного кешированного архива VM113 с SHA-256 53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631. Первая стадия сборки исполняет проверку версии 0.15.28 и сверяет закреплённый манифест всех 1987 файлов Java и LanguageTool. Подтверждён rootless java -version в образе sha256:d63baad8e24fd86abd562651f972a133d08f458deb5e5664d06091e5df2b7337; тест подмены и общий контроль версий прошли.
- C04 реализует jobs.heartbeat через исходный renewal_id в C03 с неизменной ревизией очереди. S09/S10 хранят ID продления в собственном журнале и останавливают новые операции при утрате подтверждения. Локально две сквозные проверки в PostgreSQL прошли за 40,23 с, включая потерю ответа и повтор по тому же ID, неверного исполнителя и запрет продления терминального задания. Ещё семь тестов прошли. Добавлены подготовительные скрипты отдельного стенда. Реальные рецептурные MADLAD/Ministral и HTTP-проверка LanguageTool этим этапом не подтверждены.

## 1.0.393 — 2026-11-27, Europe/Moscow

- E8, VM113. Реальный Ministral с закреплённым GGUF через OpenCode 2.0.17 и агент 0.15.28 корректно вернул JSON по новой схеме. Для заведомо ошибочного пересказа получено verified=false с четырьмя общими классами замечаний. Повторное чтение семи файлов сессии подтвердило SHA-256 сырых байтов ответа 3e948682ce965627be757b61cbfe6686eca9715cf576990743b4df6048eb4c87. Обработка 1466 входных токенов заняла 123,64 с, генерация 49 токенов — 16,37 с. Причина численного расхождения в замечаниях явно не указана.
- Добавлен парный контроль matching с тем же оригиналом и исправленным пересказом, отдельным одноразовым маркером и проверкой положительного решения. CLI проверен. До модельного прогона этого контроля из одного отрицательного ответа нельзя вывести надёжность разделения верного и неверного перевода.

## 1.0.392 — 2026-11-27, Europe/Moscow

- Повторно сверена матрица reuse на чистом 4b0d56a: 255 файлов платформы и 39 файлов архива 0.15.28. Ошибка входа в тестовый Postiz при browser readback теперь содержит номер HTTP-статуса. Тело ответа и cookie в диагностический код не попадают.
- Проверка browser helper: 12 passed. Общая локальная репетиция дала 863 passed, 2 skips, 1 failure: политика образов не учитывает новый отдельный Java-контейнер LanguageTool. Linux Docker recovery проверяется отдельно. Это открытая регрессия до исправления и повторного прогона.

## 1.0.390 — 2026-11-27, Europe/Moscow

- E8. Для измерения нового формата добавлен одноразовый отрицательный контроль: независимый рецензент сравнивает оригинал о ремонте 12 опор с утверждением о замене 120. Контроль требует отрицательного решения с непустыми замечаниями, сохраняет хеш оригинального ответа и не создаёт редакционных заданий или отправок. Схема берётся из того же определения, что и в настройках новостного экземпляра.
- Проверены загрузка CLI агента 0.15.28 и компиляция обоих модулей. Полный запуск отрицательного контроля ожидает выделенный тестовый endpoint Ministral.

## 1.0.391 — 2026-11-27, Europe/Moscow

- E7 trend-selection acceptance now creates unique `_fixture` copies from explicitly marked `control`/`trends` seeds, transfers effective DB `CONNECT/CREATE/TEMP` grants, and scopes the restricted test role only inside the control clone. Local exact 0.15.28 checks: 19 passed, 1 DSN-dependent test skipped; Ruff and bytecode compilation passed. A temporary PostgreSQL 17.6 loopback cluster separately passed real clone/ACL verification.
- On VM113 the pinned 0.15.28 Docker runner passed the concurrent CAS/idempotency/replay slice against two fresh cloned databases. The foreign profile select was rejected by RLS and created no foreign selection row; `publishable=false`, `external_sends=0`. Seed database counts were unchanged; the ephemeral runner and only the two E7 test PostgreSQL containers were stopped. Their volumes remain preserved.
- The fixture-only `score_writer` password was rotated in its two ignored consumers (`tw` DSN and `writer-init.sql`); the new credential passed an internal read-only connection check. The previous credential was not tested. Public evidence hashes: source `4977d4f7…5a04c9a2`, image `82c100cd…7d5452`, bundle `068c5ade…48d00e64`, runner output `4acb4b5e…5fddef5e2`, private selection receipt `c3bbfec1…b09f614b`. Exact selection IDs and score are in the ignored private receipt.
## 1.0.388 — 2026-11-27, Europe/Moscow

- На VM113 агент 0.15.28 завершил classify (Qwen, accept 0.9), translate (MADLAD) и draft (Qwen) для английской новости о ремонте телескопа. Независимый Ministral обработал 2653 входных и сгенерировал 512 токенов. Ответ содержал Markdown и нарушал JSON-контракт. Hub вернул INVALID_EDITOR_RESULT, в БД один материал, ноль черновиков и ноль отправок. SHA-256 ответа рецензента cd4562ba2784dae470bf08fe816560872e47792e70a8e135dad49234997cbb01. Все три измеренных cgroup завершили работу с oom_kill 0.
- Для новых изолированных выпусков alias рецензента получает JSON Schema с булевым verified и массивом замечаний. В отдельной проверке в госте штатный OpenCode 2.0.17 передал точную схему по HTTP через адаптер версии 0.15.28 и сохранил синтетический отрицательный вердикт с замечанием. SHA-256 квитанции 4e2fe55297227f24bd6bc4fade99dec55b7eb64b496d55d0143ea502fa429c13. Прошлый ответ сохранён. Реальное применение схемы Ministral требует отдельной проверки на новом задании.

## 1.0.387 — 2026-11-27, Europe/Moscow

- Подготовлен воспроизводимый пакет VM113 для отдельной сборки S02/S09–S15 и её C03/C04/C05/S08. Состав выбирается из закреплённого коммита Git по явным COPY пяти Dockerfile, манифест хранит SHA-256 каждого файла, всего архива и закреплённые ID двух базовых образов.
- Для нативного OpenCode применены проверенные в E2 ограничения 768 МиБ, одно ядро и tmpfs 256 МиБ. Локально прошла проверка Docker Compose, контекст предыдущего коммита содержал 64 файла. Этот шаг готовит доставку, сборка и запуск ролей на VM113 требуют отдельного окна.

## 1.0.386 — 2026-11-27, Europe/Moscow

- Добавлены один образ агента 0.15.28 и Compose для семи раздельных ролей S02/S09/S10/S12–S15 плюс нативный OpenCode 2.0.17. Исходящие токены, разрешённые вызывающие стороны и журналы разделены. OpenCode работает через закрытый S15, а S02 переносит в C04 только разрешённые задания подготовки и сверяет исход по ключу идемпотентности.
- Исправлена передача входных данных между владельцами C05. S02 сохраняет подписанные ссылки на точные байты в C03 workflow, S09 и S10 независимо читают и проверяют их с исходным хешем задания. Новый обработчик сверяет завершение прежнего задания при перезапуске.
- Проверены два сценария на четырёх изолированных БД PostgreSQL с TCP-сервисами C03/C04/S06/S12–S15, отдельными полномочиями C05 для каждой роли и подписанными доказательствами. Принятый и отклонённый рецепты прошли проверку и повторное чтение за 38,74 с; после review следующего перехода не было. Дополнительно прошли 13 тестов, проверка Compose и импорт из закрытого перечня файлов Docker-контекста. Нативные ответы моделей и LanguageTool были синтетическими. Сборка образа, реальный рецептурный inference на VM113 и длительный прогон остаются открыты.

## 1.0.385 — 2026-11-27, Europe/Moscow

- E8. После независимого ревью устранены два разрыва в проверке новости. Команда подготовки выдаёт ready только после чтения источника, ревизии и журналов моделей. Классификация повторно проверяется по исходному контексту и порогу зарегистрированного канала. Контроллер сохраняет отдельную сверку перед передачей в синтетический транспорт.
- 11 локальных тестов редактора прошли на 0.15.28. Повреждение журнала классификатора и оценка ниже порога блокируют приёмку. На VM113 для отдельного EN материала на снимке fe80dcb PostgreSQL подтвердил завершённую классификацию Qwen и перевод MADLAD, дальнейшие стадии проверяются отдельно.

## 1.0.384 — 2026-11-27, Europe/Moscow

- S12, S13, S14 и S15 принимают аутентифицированные запросы закреплённого контракта. S15 связывает единственный разрешённый запрос к модели с исходным заданием, полным промптом и параметрами. Журналы SQLite и сохранённые ответы C05 дают повторное чтение после завершения.
- Локально проверены два исхода рецептурного конвейера от S08 через S02/S09 до S10. C03, C04 и четыре модельные роли работали на отдельных TCP-портах loopback. Использованы четыре свежие БД PostgreSQL, подписанные артефакты и клиенты агента 0.15.28. Оба теста прошли за 27,43 с, включая повтор без нового обращения к модели. Нативные ответы MADLAD, OpenCode, Ministral и LanguageTool были синтетическими. Запуск этой цепочки в Compose на VM113 и проверка реального inference остаются открыты.

## 1.0.382 — 2026-11-27, Europe/Moscow

- E8 trend-media prepare-only slice: разрешён штатный одноразовый claim `prepare_item` для `trend-media`; добавлен отдельный runner, который повторно проверяет выбор темы, завершённый job, C05 asset, QA, права и независимую подпись ревью, затем через Hub 0.15.28 создаёт ровно две review-pending версии с проверенным media. Staging content-addressed, без approval/dispatch/publish; receipt фиксирует ревизию, evidence SHA и нулевые dispatch/approvals.
- На exact 0.15.28: 4 целевых pytest passed, Ruff passed, CLI `--help` прошёл. Сквозной VM runtime не запускался: необходимы подходящие права `image`/`video`, exact C05/job и независимый подписанный review для профиля; без них runner остаётся fail-closed.

## 1.0.381 — 2026-11-27, Europe/Moscow

- E5/E8. S02 продолжает завершённый S08 из зафиксированной очереди: проверяет английский оригинал и права C06, читает карту конверсии, формирует запечатанные сегменты S09. После S09 ставит S10 с точными ревизиями и четырьмя одноразовыми действиями. C03 ограничивает запись одного workflow и одного внутреннего задания включённой политикой, закреплённой в БД и на стороне сервиса. C04 повторно сверяет предшественника и новый outbox перед завершением.
- Сквозные проверки на четырёх локальных PostgreSQL начинались с одного тестового checkpoint перед S08. Обе модельные задачи появились через обычные C03/C04: проверены нативная нормализация, проверенный и отклонённый варианты перевода, запрет записи при недоступной политике и повторная обработка без новых задач и вызовов. 22 целевых регрессии прошли. Ответы модельных сервисов и LanguageTool синтетические. Внешних отправок не было. Отдельная сборка сетевых ролей на VM113 и длительный запуск остаются.

## 1.0.379 — 2026-11-27, Europe/Moscow

- E8. Зафиксированы фактическая память четырёх тестовых стеков и условия отдельного запуска Qwen. После восстановления четырёх UI проверены режим paused/manual, отсутствие HTTP-мутаций, образы и отдельные uploads-тома. SHA-256 журнала браузера 94ec63b2f4dc28d1f1cfd37c84cd4869b3df84e62bb770ab82c2562314bb2788.
- Показатели относятся к коротким раздельным замерам. Достаточность VM113 для 72 часов совместной нагрузки и четырёх выпусков в час остаётся открытой.

## 1.0.378 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. Проверка готового материала сверяет конфигурацию экземпляра с конфигурацией черновика и его исторической ревизии. При синтетической отправке с закреплённой ревизией совпадение хеша и редакционная готовность проверяются до создания вариантов и повторно перед согласованием.
- Локальная проверка со штатным Hub и двумя синтетическими inbox: 2 passed. Неверный хеш оставляет таблицу вариантов пустой, неверная конфигурация блокирует чтение закреплённого черновика.

## 1.0.377 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. Перед передачей классификации в штатный редактор проверяются числовая оценка от 0 до 1, допустимое решение и содержимое поля reason. Пустой ответ, логическое значение вместо числа и неизвестное решение блокируют обработку.
- Проверки редактора и сохранённых сессий: 10 passed, включая шесть невалидных ответов. В отдельном локальном прогоне до этой правки прошли 854 теста; для Windows symlink и PostgreSQL trend runtime были пропуски, два Linux Docker-теста проверяются отдельно. VM112 при проверке после первого модельного опыта была выключена.

## 1.0.376 — 2026-11-27, Europe/Moscow

- E5/E8. Рецензент S10 проверяет C08 по исходному рецепту, закреплённому промпту и версии рубрики. Раздельные допуски C03 ограничивают создание сессии OpenCode, передачу сообщения, запрос к Ministral и проверку LanguageTool. Исходные русские замечания и позиции UTF-16 сохраняются вместе с подписанными C05-снимками. Проверка E8 повторно читает четыре исходных эффекта, ответ провайдера, отчёт LanguageTool, права и ревизии.
- На четырёх свежих локальных PostgreSQL отдельно воспроизведены успешный и отклонённый рецепты. В каждом случае получены ровно четыре вызова, при повторе C04 прочитал сохранённое решение. Подмена замечаний LanguageTool блокируется. Использованы нативные клиенты 0.15.28 и синтетические ответы OpenCode, Ministral, MADLAD и LanguageTool. Дополнительно 29 регрессионных тестов прошли. Отдельные сетевые контейнеры S09–S15, реальный рецепт на VM113 и 72-часовой прогон ожидают проверки.

## 1.0.375 — 2026-11-27, Europe/Moscow

- E8. В матрице повторного использования закреплены исходники редактора новостей, чтения журналов, адаптер и зависимости агента 0.15.28. Проверка на чистом fe80dcb подтвердила 255 файлов платформы и 39 файлов закреплённого пакета.
- VM113 сверила SHA-256 тестового комплекта fe80dcb (5416140aa82f06232b4ea098c81da6129c7375ef83b05384f3f107012cde3ebb). Подготовка второго изолированного экземпляра завершилась успешно, два RSS-источника дали 20 записанных наблюдений. Это результат сбора до запуска редактора.

## 1.0.374 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. На VM113 штатный OpenCode получил решение Qwen по первому EN материалу, relevance 0.4, decision review. Hub остановил подготовку с OUT_OF_SCOPE. База содержит один материал, ноль черновиков и ноль отправок. Семь файлов журнала сохранены, SHA-256 сырых байтов ответа 02f20091c206cb6076a5144241a80fc6fcb78b04fc5c37ad2d232524136e5627. В трёх измеренных группах OOM kill равен нулю.
- Для отдельного опыта добавлена помеченная как вымышленная новость об открытии телескопа после ремонта. Новый permit задаёт вторую RSS-ленту и точный идентификатор элемента. Прежний permit продолжает выбирать первую ленту. RSS-тесты локально: 5 passed, 1 пропуск без PostgreSQL DSN. Полный проход новой новости через модели требует проверки в госте.

## 1.0.373 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. В новых синтетических экземплярах редактор получает тот же тематический фильтр, который применял сборщик. При подготовке новости и повторной проверке черновика списки включённых и исключённых тем сверяются с сохранённой ревизией профиля.
- Локально созданы и прочитаны четыре конфигурации Hub, сверены четыре фильтра. Тесты RSS дали 5 passed и один пропуск PostgreSQL при запуске без DSN. Уже начатый на VM113 опыт сохраняет исходный снимок настроек.

## 1.0.372 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. При проверке новости перечитывается журнал Qwen, создавшего черновик. Проверяются модель, задача, входной контекст, точный текст результата и хеши файлов сессии. Для Ministral сохраняется независимая сверка решения по тому же кандидату.
- Локальные тесты клиента и повторного чтения журнала прошли (4). Повреждение ответа автора блокирует проверку как для английского, так и для русского исходника. Тесты используют синтетический HTTP.

## 1.0.371 — 2026-11-27, Europe/Moscow

- E8, агент 0.15.28. В инструкции передачи зафиксированы commit, размер и SHA-256 архива, проверенного и распакованного на VM113. Повторное хеширование локального tar.xz и распакованного source-snapshot.zip в госте подтвердило оба значения. Последующие изменения платформы требуют отдельной сборки и проверки.

## 1.0.370 — 2026-11-27, Europe/Moscow

- E5/E8. Работник S09 проверяет план до первого сегмента, запрашивает одноразовый допуск C03 для S14 и использует DedicatedTranslator из 0.15.28. Сохраняются точные входы, ответы, идентификаторы нативных запросов и подписанные C05-артефакты. При повторном входе завершённая операция читается по исходному идентификатору и SHA.
- C03 и C04 связывают модельную задачу с актуальным исходным рецептом, fence и полным списком сохранённых результатов. Финальный ответ C03 теперь соответствует закреплённой схеме recorded/reconciled, в том числе при чтении старой квитанции. История аудита сохранена.
- 23 целевых локальных теста прошли. Отдельный сквозной тест использовал две свежие PostgreSQL, настоящие C03/C04 и подписанный C05: S09 завершил задачу, повтор прочитал тот же результат без второго запроса. Нативный HTTP-ответ MADLAD в этом тесте синтетический. Остаются реальная генерация по рецепту, S10 с независимым Ministral и LanguageTool, отдельная проверка на VM113 и смешанный 72-часовой прогон.

## 1.0.369 — 2026-11-27, Europe/Moscow

- Сверена матрица переиспользования для чистой ветки 20986f2: 241 путь сборки и 37 файлов из исходного архива 0.15.28. Исторические SHA компонентов сохранены.
- В полном локальном наборе платформы с отдельными базами PostgreSQL прошли 848 тестов; один Windows symlink test пропущен, отдельные Linux Docker crash-тесты в этот запуск не входят. Реальные сроки полного материала и совместное потребление ресурсов четырёх экземпляров проверяются на стенде.

## 1.0.368 — 2026-11-27, Europe/Moscow

- Добавлен штатный b12649 router с одним CPU-слотом Qwen/Ministral. MADLAD 0.15.28 читает реальные состояния обоих соседей из того же закрытого Docker-проекта. На VM113 обе модели обнаружены после проверок весов, MADLAD health вернул 200, оба контейнера завершили проверку без OOM. Проверены 5 локальных сценариев контроля каталога/состояний.
- Для сквозного запуска news добавлены фазы инициализации и однократной подготовки. На VM113 в новом изолированном экземпляре созданы три тестовые БД, сохранены 10 RSS-наблюдений, закреплена ревизия и разрешение на час. Установка/обращение к работающим серверам не требуются. Решение настоящего редакционного запроса и нагрузка четырёх профилей проверяются отдельно.

## 1.0.367 — 2026-11-27, Europe/Moscow

- E7: standalone runner печатает redacted JSON receipt из общей integration
  функции: два экземпляра, scoped CAS/idempotency, cross-instance rejects,
  replay invariants, publishable=false и external_sends=0. Pytest wrapper
  продолжает вызывать ту же функцию и игнорирует return value.
- Локально точечные 17 тестов trend scoring прошли, DSN-dependent тест
  пропущен. VM smoke ожидает текущего окна E3 и будет сохранён отдельной
  квитанцией.

## 1.0.366 — 2026-11-27, Europe/Moscow

- Для будущих тестовых изображений/видео профиль может закрепить открытый ключ независимого проверяющего до выбора темы. После генерации подпись Ed25519 связывает отчёт с точными условиями, источником, экземпляром, ревизией, часом, selection, job, workflow, файлом и текстом. Прежние заранее закреплённые отчёты читаются по их хешу.
- Локальный тест через настоящий VolumeAssetStore C05 принял корректную подпись и прежний формат. Подмена задания, незакреплённый ключ и неверная подпись отклонены. Само вынесение независимого решения для сквозной генерации VM113 ещё предстоит.

## 1.0.365 — 2026-11-27, Europe/Moscow

- E7: вынесен общий PostgreSQL integration case и синтетические policy/observations
  в pytest-независимые модули. Pytest entrypoint и контейнерный runner вызывают
  одну функцию с одинаковыми assertions; удалена подмена `sys.modules['pytest']`.
- Точечно локально: 17 trend-scoring тестов прошли, один DSN-dependent тест
  пропущен из-за отсутствия disposable DB; standalone runner дал ожидаемый skip.
  VM повтор не запускался, ожидание отдельного go после восстановления E3.

## 1.0.364 — 2026-11-27, Europe/Moscow

- E8. Рецептурный тестовый вход сверяет источник, точные результаты S08/S09/S10 из C03 и байты C05 до передачи в штатный Hub 0.15.28. C08 пересобирается из закреплённых ответов MADLAD для каждого поля и сегмента. Повтор идентификатора операции, подмена оригинала или весов останавливают обработку.
- Контроллер сравнивает SHA фактически разрешённых в контейнере Python-модулей, включая проверку независимого редактора новостей. Семь локальных тестов прошли. В отдельном PostgreSQL проверены чтение результата S08, артефакты C05 и отказ при подмене. В тесте C08 использовались синтетические ответы. Предстоят выполнение S09/S10 с настоящими моделями, сквозной рецепт на VM113 и смешанный прогон 72 часа.

## 1.0.363 — 2026-11-27, Europe/Moscow

- Принята реальная генерация 0.15.28 → OpenCode 2.0.17 → llama.cpp b12649 на VM113: Qwen ответил green за 27,478 с, Ministral ответил yellow за 27,736 с. Прочитаны оба HTTP 200, точные модели, промпты и ответы, сверены семь файлов журнала на каждую сессию. Все четыре контейнера завершили проверку без OOM, код завершения контроллера 0.
- Для последовательной загрузки весов временно остановлены четыре тестовых Postiz UI и два Elasticsearch на VM113. Это отдельное ресурсное окно; воспроизводимость полных редакционных циклов и 72-часовая стабильность при четырёх активных панелях требуют самостоятельной проверки. VM112 при контрольном чтении остановлена.

## 1.0.362 — 2026-11-27, Europe/Moscow

- E7: VM113 обнаружила ограничение acceptance image: в закреплённом E1 0.15.28
  отсутствует pytest. Первый тестовый контейнер завершился до вызова assertions;
  исходные PostgreSQL control/trends не менялись. Для диагностики созданы две
  отдельные пустые `_fixture` копии из сохранённых БД, исходные volumes и
  контейнеры оставлены на месте, обе службы остановлены.
- Harness переведён на offline standard-library runner, который вызывает ту же
  integration-функцию с исходными assertions без установки пакетов. Локально
  прошли py_compile, runner отработал ожидаемый skip при отсутствии DSN, новый
  source context 63bd88a подготовлен. Повторный VM прогон ожидает отдельного
  окна; первый запуск не исполнял тестовую логику.

## 1.0.361 — 2026-11-27, Europe/Moscow

- Через нативный клиент агента 0.15.28 и настоящий сервер OpenCode 2.0.17 на VM113 прошёл один streaming chat-запрос к закрытому синтетическому провайдеру. Проверены ожидаемый ответ, семь файлов журнала и SHA квитанции. Длительность 2,499 с. Добавлен воспроизводимый запуск настоящих Qwen/Ministral в том же сетевом пространстве с проверкой ёмкости памяти и хешей на VM113.
- В госте сверены все шесть файлов нового комплекта, UUID тома и ID образа. Локальные проверки с отдельными PostgreSQL: 839 passed, 1 Windows symlink skip. Сквозной inference реальных моделей через OpenCode и 72-часовой смешанный запуск остаются отдельными проверками.

## 1.0.360 — 2026-11-27, Europe/Moscow

- При подготовке news штатный Hub записывает в generation_runs контрольные суммы входа и результата и ссылку на точный журнал OpenCode 0.15.28. Для английского источника сохраняются проверенные метрики MADLAD. При независимом чтении черновика проверяются семь файлов сессии Ministral, текст ответа, исходная запись, канал, результат Qwen и перевод. Параллельные задачи одного клиента получают свою квитанцию.
- Четыре локальных теста с настоящими клиентами и тестовым HTTP прошли для RU/EN, включая подмену черновика, замену raw-ответа и отсутствие закреплённых артефактов MADLAD. Решение о готовности черновика и прежняя обязательная редакторская проверка перевода сохраняются. Проверка реального генеративного запроса через OpenCode на VM113 продолжается.

## 1.0.359 — 2026-11-27, Europe/Moscow

- Добавлена штатная тестовая подготовка finance из конкретного свежего события и архивного пакета с проверенным SHA. Квитанция связывает ревизию, событие, исходный пакет/конфликты и фактический черновик. News и finance используют общий захват edit, отдельные разрешения и файлы claims. У финансового экземпляра доступна явная настройка закреплённых MADLAD и OpenCode.
- Локально 9 тестов, включая 4 раздельных PostgreSQL, приёмник без внешнего транспорта, конфигурацию session, ложное разрешение news, подмену пакета и повтор claim. Offline-редактор реально вернул review_required. Получено 1 material, 1 draft, 1 завершённая edit job и 0 dispatch; независимая сверка отклонила подменённое событие и исходный непроверенный черновик. Реальный модельный результат finance, UI и непрерывная нагрузка по-прежнему требуют проверки на VM113.

## 1.0.358 — 2026-11-27, Europe/Moscow

- Тестовый Hub получает целиком миграции и alembic.ini из закреплённого 0.15.28. Опциональная настройка news включает закреплённые MADLAD и OpenCode session с нулём автоматических исправлений формата; локальная проверка созданного дерева настроек прошла.
- VM113 обнаружила 4 000/4 000 записей без дублей за два интервала. Отдельный Hub доставил один текст в синтетические MAX и Telegram с независимым чтением без повторов и неизвестных исходов. Остаток одной edit-задачи и правила учёта описаны в VM113_SHORT_SOAK_20261127.md. Семь локальных проверок предыдущей серии прошли. Полная 72-часовая приёмка остаётся открытой.

## 1.0.357 — 2026-11-27, Europe/Moscow

- VM113 собрала OpenCode 2.0.17 из закреплённого E1 с проверкой версии модуля и wheel 0.15.28. Исправлены права чтения скрипта под UID 10001 и исключения контекста сборки. Штатный клиент дважды прошёл аутентификацию в контейнере с 768 MiB без сети и OOM. Добавлена одноразовая проверка ответа и журнала сессии для следующей проверки Qwen/Ministral.
- Сверены 241 файл ветки f6ff59c и 37 файлов архива исходников. Локальный набор с тестовыми PostgreSQL, кроме двух отдельных Linux Docker сценариев: 835 passed, 1 пропуск Windows symlink. Подготовка материала с моделями в смешанном 72-часовом прогоне ещё не принята.

## 1.0.355 — 2026-11-27, Europe/Moscow

- В E8 рецептурный replay ищет историю S08 отдельно от текущей ревизии, требует полный PrepTranslateOutput S09 и одобренный независимый PrepReviewOutput S10 для точной пары EN/RU, проверяет C05-входы/ответы и отчёт LanguageTool. Проверка trend-media пересчитывает хеш полного замороженного запроса генерации.
- На локальном PostgreSQL исходные строки S08 получены через настоящий нормализатор с тестовым клиентом C03 и записаны в отдельную тестовую схему. Перечитаны policy, карта и результат из настоящего C05; изменение хеша workflow и отсутствие S09/S10 блокируют. Полная связка перевода и модельного review в четырёхпрофильном soak ещё не принята; 7 локальных регрессий прошли.

## 1.0.356 — 2026-11-27, Europe/Moscow

- E7: подготовлен воспроизводимый Docker acceptance harness для trend
  select/replay-selection из точного commit `63bd88a`. Harness строит чистый
  git archive на pinned image агента 0.15.28 без build-сети, принимает только
  две разные Internal Docker-сети и четыре DSN-файла, проверяет Compose без
  публикации портов и запускает только тестовый сервис.
- Локально прошли `py_compile` и CLI `--help`; целевой pytest завершился
  ожидаемым skip, так как disposable PostgreSQL DSN отсутствуют. Подготовка
  архива `63bd88a` прошла. Docker/DB/VM runtime не запускались; реальный
  acceptance ожидает завершения soak_test и согласованного окна.

## 1.0.354 — 2026-11-27, Europe/Moscow

- Для изолированной подготовки новости добавлен режим `--pinned-models`. Штатный клиент агента 0.15.28 обращается к Qwen для подготовки и к независимому Ministral для проверки. MADLAD проверяет контракт и SHA каждого переведённого сегмента. Два теста с синтетическим HTTP проверили выбор моделей, запрет инструментов, журнал обеих сессий и отказ при отсутствии контрольных сумм. Сквозная подготовка через реальные модели на VM113 ожидает проверки.

## 1.0.353 — 2026-11-27, Europe/Moscow

- Добавлены отсутствовавшие в образе RSS-сборщика модули валидации плана рецептурного профиля и закреплённая схема. На VM113 первый bootstrap зарегистрировал news и выявил ModuleNotFoundError в recipes до создания worker или отправок. Оба временных экземпляра PG остановились, результаты сохранены отдельно. Повторная гостевая проверка нагрузки ещё не завершена.

## 1.0.352 — 2026-11-27, Europe/Moscow

- E8 проверяет сохранённое решение и замечания редактора непосредственно в текущей ревизии Hub перед принятием квитанции подготовки. Текстовый replay поддерживает точное штатное оформление 0.15.28 с заголовком и подписью источника.
- Локально 7 тестов и отдельный прогон на четырёх PostgreSQL: архивный финансовый факт и событие воспроизведены, подмена observation_id отклонена, исходный offline-черновик с EDITOR_REVIEW_REQUIRED остановлен до отправки. Результат реальной модельной проверки и смешанный 72-часовой прогон остаются открытыми.

## 1.0.351 — 2026-11-27, Europe/Moscow

- E2/E8. Подготовлена изолированная сборка OpenCode 2.0.17 для агента 0.15.28. Используется исходный serve_opencode.py из закреплённого архива и официальный Linux x64 baseline из его npm lock. Проверяется SHA-512 пакета и SHA-256 ELF, npm install не требуется.
- Локально получены и проверены 90 133 472 байта tarball и 203 130 336 байт ELF. Файл передан на VM113; гостевой SHA-256 tarball 1e76b987ad8000589135222611d27860548cc85395cdd5983827d8f43389505e совпал. Утилита сборки сформировала контекст на диске D. Запуск процесса, проверка версии через /api/info и генерация через OpenCode пока не включены в этот результат.

## 1.0.350 — 2026-11-27, Europe/Moscow

- E3/A20 postboot restoration checkpoint added at `deployment/e3/E3_POSTBOOT_RESTORE_20261127.md`. After successful A20 boot acceptance, all 16 UI-specific dependencies and 4 Postiz UI containers were restored with original IDs; baseline comparison passed 29/29 for IDs, images, mounts, restart policies/counts and running state.
- Native E8 browser readback passed 4/4 with paused/manual state, zero sources/targets/bindings, zero HTTP mutations and external requests, and no cookie inspection. A04 passed for 28 services and 13 internal networks with no cross-profile mount overlap. No external publications or VM112/production changes; 72-hour soak remains unproven.

## 1.0.349 — 2026-11-27, Europe/Moscow

- E8 получил независимую сверку исторических финансовых фактов и события, нормализации рецепта по C03/C05 и выбора тренда по score/selection, generation job и повторному декодированию байтов QA. Для медиа сверяются права из зарегистрированного профиля и SHA вложения обоих адресатов до согласования и при чтении синтетических приёмников.
- В версии агента 0.15.28 локально прошли 6 тестов, включая подмену байтов/QA, отсутствие вложения у варианта и запрет повторной отправки. Полные проверки трёх CLI с производителями материалов, перенос на VM113 и 72-часовая нагрузка остаются открытыми. Исторический нормализатор не заменяет проверку перевода; генерация с неизвестными правами не является готовым материалом.

## 1.0.348 — 2026-11-27, Europe/Moscow

- A20. Первый post-reboot запуск безопасно пропустился: dedicated ext4 том `/srv/max-postiz-e1` отсутствовал в `/etc/fstab`. Проверены UUID/label и нижележащий путь; до mount сохранены закрытые копии исходного `fstab` и дерева точки монтирования. UUID закреплён в `fstab`, Docker и A20 требуют оба отдельные тома через `RequiresMountsFor`; `findmnt --verify` и `systemd-analyze verify` завершились без ошибок (оставлено существующее предупреждение `swapfile`).
- После второго reboot systemd автоматически выполнил штатный E1 acceptance на 0.15.28. Для boot ID `23f15de9-f6e1-4e5c-8765-d8e2162d62bf` receipt SHA-256 `b535522ed1503a89b8bdc606e79ac80fdc3cd90bd9ea11c2729175420d8d5b44`: 3 PostgreSQL fixture tests, native Postiz path passed, один synthetic dispatch, повторов и external publications 0, OOM 0. A20 containers/network очищены. Одноразовый unit отключён и marker снят после приёмки; постоянные mount dependencies сохранены.
- Отчёт без секретов и приватных данных: `deployment/e2/A20_VM113_ACCEPTANCE.md`. Состояние E3 после восстановления проверяется отдельно архитектором.

## 1.0.347 — 2026-11-27, Europe/Moscow

- E8. Изолированная подготовка новостей связала зарегистрированный источник, неизменяемый снимок опроса и штатные ingest/edit_story 0.15.28. Тестовый допуск задаёт экземпляр, ревизию и часы. До обращения к редактору сохраняется исключительная запись попытки; неизвестный исход удерживается для сверки, штатная очередь не может повторить редактирование.
- На трёх выделенных локальных PostgreSQL и настоящем журнале C05 проверен англоязычный RSS: в Hub сохранён один материал, редактор явно вернул OFFLINE_TRANSLATION_UNAVAILABLE, исходный edit попал в dead_letter, черновиков и отправок ноль. Повтор того же часа отклонён. Для успешной подготовки англоязычной новости требуется проверка с подключёнными моделями.

## 1.0.345 — 2026-11-27, Europe/Moscow

- E8/A22. Перед тестовой отправкой контроллер требует независимую сверку исходного материала, evidence и содержимого точной ревизии Hub. News verifier читает три базы, сопоставляет экземпляр, observation, права, поля Material, Story и DraftRevision. Обработчик отправки снова проверяет ревизию, SHA черновика и исходники вариантов. При потере SQLite inbox новый пустой журнал не создаётся.
- Локально на трёх PostgreSQL успешно проведён отдельный русский синтетический RSS-материал через нативные ingest/edit, независимое повторное чтение и две изолированные цели, по одной попытке на каждую. На повторном событии с совпадающим текстом и новым URL выявлена подмена старого черновика, verifier её отклонил. Четыре теста контроллера и транспорта прошли; отдельная англоязычная проверка упёрлась в OFFLINE_TRANSLATION_UNAVAILABLE. Приёмка английских источников и 72 часов остаётся открытой; добавлены команды короткой гостевой репетиции.

## 1.0.344 — 2026-11-27, Europe/Moscow

- E8. Матрица проверена на чистом коммите 7b2be5d с предварительным просмотром источника. Сверены 241 файл ветки и 37 файлов пакета 0.15.28. После сверки на Windows прошли 829 тестов, один symlink-тест пропущен. Это проверка кода и изолированных PostgreSQL, сквозной часовой выпуск четырёх редакций проверяется отдельно.

## 1.0.343 — 2026-11-27, Europe/Moscow

- E4/E8. Штатный контейнер сбора показывает предварительный результат по точным ID экземпляра, наблюдения и ревизии профиля. Существующий Item 0.15.28 связан с журналами PostgreSQL, успешным опросом и хешами C05. Задание подготовки и внешняя отправка при просмотре не создаются.
- Локальная проверка реального RSS-парсера с синтетическим транспортом и PostgreSQL подтвердила получение исходного Item и отказ после снятия права на сводку или замены ревизии. В полном прогоне 828 тестов прошли, один symlink пропущен, проверка матрицы обнаружила изменённые исходники сборщика. Матрица сверяется по коммиту исходников.

## 1.0.342 — 2026-11-27, Europe/Moscow

- E8/A22. Реализованы почасовой контроллер четырёх изолированных экземпляров, измерение очередей/ресурсов/API и две независимые синтетические принимающие БД для штатного Hub publisher. Временные DB/тома каждого экземпляра отделены. Регистрация Hub закрепляет 100 собственных RSS endpoint, канал main и только MAX/Telegram fixtures. Публикация использует обычный approve_variant и publish_due с проверкой качества. Неизвестный исход ставит обработку экземпляра на сверку.
- На Windows в четырёх параллельных процессах 0.15.28 с восемью PostgreSQL БД, раздельными C05 и синтетическим HTTP прочитаны 4000/4000 входов, по 1000 за два интервала у каждого профиля; p95 news 34,81 с, recipes 37,22 с, finance 35,69 с, trend-media 37,03 с. Отдельный штатный Hub тест подтвердил две exact доставки в независимые локальные inbox и отсутствие второй попытки; 9 тестов пройдено. Отдельно проверено создание PostgreSQL Hub для news. Не выполнялся 72-часовой прогон на VM113: он требует профильной подготовки и независимых свидетельств готовности каждого материала, сквозных синтетических маршрутов и непрерывного внешнего наблюдения.

## 1.0.341 — 2026-11-27, Europe/Moscow

- E8. Повторена проверка матрицы рабочих исходников на чистой копии f1d0e5d после включения рецептурного сборщика. Проверены 241 файл ветки и 37 файлов архива пакета 0.15.28. Сверка относится к исходникам, а не к готовности публикационных маршрутов.

## 1.0.339 — 2026-11-27, Europe/Moscow

- E6/E8. Проверка одного RSS-источника на экземпляр обнаружила отказ рецептурного профиля при записи событий. Журнал принимает исходные материалы recipes после штатных проверок темы, языка, прав и свежести. Отдельные C03-проверки рецепта сохраняются. Научный профиль продолжает использовать собственный путь.
- Повторная локальная проверка четырёх экземпляров на PostgreSQL и C05 сохранила по 10 из 10 синтетических документов каждого профиля. Прогон с шестью временными БД: 825 тестов прошли, один Windows symlink пропущен. Подготовка проверенного рецепта из записи ленты и 72-часовой прогон остаются отдельными проверками.

## 1.0.338 — 2026-11-27, Europe/Moscow

- Матрица текущих исходников проверена на чистой копии d726f6b после подключения сбора лент и отбора тем для trend-media. Сверены 241 файл рабочей ветки и 37 файлов пакета 0.15.28. Полный локальный прогон с временными PostgreSQL после сверки прошёл: 824 теста, один пропуск Windows symlink. Реальную загрузку четырёх редакций в течение 72 часов эта проверка не охватывает.

## 1.0.337 — 2026-11-27, Europe/Moscow

- E8/A22. Добавлен календарь TLS replay с 100 RSS на профиль и десятью устойчивыми ID на источник каждый час. Общий UTC-start сохраняет адреса и время после рестарта. Проверка журнала PostgreSQL считает пропуски, повторы, p95 и число обнаруженных элементов за два poll-интервала.
- Проверены генерация наборов для четырёх профилей, границы 72 часов, повторы, подмена источника и чтение 1000 строк на отдельной локальной PostgreSQL. Шесть тестов прошли, bash -n прошёл. Это подготовка источников и измерения ingestion. Гостевой смешанный прогон и восемь синтетических маршрутов пока не приняты.

## 1.0.336 — 2026-11-27, Europe/Moscow

- E7. Экземпляр trend-media использует существующий обработчик RSS/API/HTML, фильтры прав/свежести и журнал событий в собственной PostgreSQL. Тест с синтетической RSS-лентой через collect_web 0.15.28, реальным томом C05 и PostgreSQL подтвердил один GET, приём записи, идентичность SHA исходных байтов и принадлежность издателю.
- В локальном прогоне 822 теста прошли, один symlink пропущен, контроль происхождения выявил изменённый validate_profiles.py. Матрица сверяется отдельной записью по коммиту исходников. Преобразование материалов ленты в числовые наблюдения требует отдельной проверки.

## 1.0.335 — 2026-11-27, Europe/Moscow

- E7/A11. Docker-образ расчёта трендов из 2ea022c отработал на VM113 с агентом 0.15.28 и двумя отдельными PostgreSQL. Шесть синтетических наблюдений воспроизвели оценки скользящего часа и суток по Москве, в том числе после смены ревизии профиля. Проверены запрет записи в реестр, RLS, пустое окно, отказ для чужого снимка и устаревшей ревизии.
- Новый отчёт deployment/e7/VM113_TREND_SCORE_ACCEPTANCE.md фиксирует границы окон, покрытие, хеш квитанции и условия стенда. Изолированные службы остановлены. Реальные источники и публикации в проверке не участвовали.

## 1.0.333 — 2026-11-27, Europe/Moscow

- E7. Контейнер trend-score выбирает темы из сохранённых оценок одной ревизии и одного окна. Используются штатный отбор по категориям и PostgreSQL-журнал повторов. Время операции фиксируется под блокировкой экземпляра, повтор команды возвращает исходную квитанцию. Исторический отбор воспроизводится после изменения настроек.
- На двух локальных тестовых БД проверены конкурентный вызов с одним ID, пауза для повторной темы, смена ревизии и воспроизведение. Дополнительно проверены истечение TTL окна и смена суток в часовом поясе профиля. На Windows прошли 817 тестов, один тест создания символьной ссылки пропущен. Новый select на гостевой VM этой записью не подтверждён.

## 1.0.332 — 2026-11-27, Europe/Moscow

- E8. Матрица переиспользования проверена на чистой копии 2ea022c после изменений календарного расчёта, упаковки Wan и подготовки A20. Сверены 241 файл рабочей ветки и 37 файлов закреплённого пакета 0.15.28. Исторические ссылки сохранены. Проверка относится к исходникам; запуск после перезагрузки и смешанный прогон на 72 часа оцениваются отдельно.

## 1.0.331 — 2026-11-27, Europe/Moscow

- E7/A11. Добавлен контейнерный обработчик 0.15.28 для оценки тренда по точной ревизии профиля и воспроизведения квитанции. Используются существующие реестр PostgreSQL, журнал наблюдений и формула оценки. Усечение входной выборки блокирует расчёт.
- Локально на двух раздельных тестовых БД проверены штатные команды init, score и replay, отказ для просроченного окна, чужой квитанции и другой ревизии. Прогон на Windows с шестью временными БД: 815 passed, один тест symlink пропущен. Отдельные 34 теста календарного расчёта и хранилища прошли на VM113. Новый контейнер на VM113 проверяется отдельно.

## 1.0.329 — 2026-11-27, Europe/Moscow

- E7. Compose разрешает использовать отдельно image или video worker. Переменные задания и каталога pin задаются для выбранной роли. У каждого монтирования pin выставлены read-only и запрет создания отсутствующего каталога.
- На VM113 воспроизведён отказ интерполяции из-за переменных неактивного профиля, затем оба профиля независимо прошли docker compose config. Отдельно проверено, что Docker отклоняет запуск контейнера при отсутствующем каталоге pin. Локально 23 теста обработчиков прошли на 0.15.28. Повтор генерации в этой проверке не требовался.

## 1.0.330 — 2026-11-27, Europe/Moscow

- A20. Подготовлен guarded systemd oneshot для автономной E1 synthetic acceptance после отдельного разрешения и нового boot ID. Исправлено извлечение synthetic owner/organization ID из JSON в Bash; проверены shell syntax и оба захвата на VM113. Script hash `f5ae479fd0ed818b7c2652c2e808552f727f38906252cb2744b380ad23062586` установлен на VM113.
- `systemd-analyze verify` и read-only A20 preflight прошли: exact 0.15.28 images, два отдельных ожидаемых volume mounts, disk guards, свободная внутренняя сеть `/27`, legacy 0.14.5 service/watcher выключены. На момент проверки доступно 9 998 944 KiB RAM. Acceptance unit оставлен disabled/inactive, approval marker отсутствует; контейнерный A20 запуск и reboot не выполнялись.
- После reboot E3 UI зависимости с `restart=no` ожидаемо останутся остановленными; перед их запуском предусмотрены проверки существующих paused/manual профилей, пустых sources/targets/bindings, `activation=paused`, закреплённых image IDs и A04 изоляции. Внешних отправок не было.

## 1.0.327 — 2026-11-27, Europe/Moscow

- E7/A12. На VM113 штатный обработчик 0.15.28 выполнил один запуск Wan 2.1. Получен MP4/H.264 из девяти кадров 192 × 192 при 8 кадрах/с, 16 283 байта, SHA-256 90f8f8c3992af42808563f713ea1daf3fdaf63f51478eb9735c83d11f20a08c7. Проверена полная цепочка от durable PG до повторного чтения финализированных байтов C05 и независимого декодирования QA.
- Сохранён Compose overlay с фактически проверенными параметрами CPU/FP8/FP16, лимитом 9 GiB и отключённым swap cgroup. Генерация заняла 328,690 с, бюджет учтён как 0 RUB, OOM=0. Файл непубликуемый, качество изображения ограничено. Четыре службы временного стенда остановлены, тома и квитанции оставлены для сверки.

## 1.0.326 — 2026-11-27, Europe/Moscow

- Чтение истории наблюдений по границам окна сравнивает моменты времени в PostgreSQL. Входы с эквивалентными смещениями Z, +00:00 и +03:00 попадают в один и тот же запрос; неизменяемый payload и его fingerprint сохранены.
- 10 тестов хранилища прошли с PostgreSQL. Для обеих версий окна по трём наблюдениям повторное чтение в другом часовом поясе вернуло исходные ID.

## 1.0.325 — 2026-11-27, Europe/Moscow

- E7/A11. Введён явный режим trend-score-v2 для скользящего часа и текущего календарного дня по IANA timezone редакции. В истории PostgreSQL сохраняются конец окна измерения, часовой пояс, режим и рассчитанные границы. Входные наблюдения сверяются с точным окном; устаревшая отсечка или метрика, записанная до закрытия окна, отклоняется. Для v1 по-прежнему действует исходная версия расчёта.
- 34 теста прошли с выделенной PostgreSQL. Проверены воспроизведение обоих сохранённых рейтингов для Europe/Moscow, весенний и осенний переходы в Europe/Berlin, первые секунды дня, небольшая задержка получения метрики и истечение TTL. Использованы синтетические наблюдения; тест гостя поставлен после тяжёлого Wan.

## 1.0.324 — 2026-11-27, Europe/Moscow

- E7. Все три артефакта Wan 2.1 полностью сверены на VM113 с закреплёнными SHA-256. Повторная проверка через read-only монтирование под UID 10001 подтвердила доступ к 9 828 025 775 байтам, включая текстовый энкодер на 6 735 906 897 байт. Штатный агент 0.15.28 в госте подготовил тот же граф и привязку, что и локальная копия.
- E8. Кандидат исходного архива коммита 57ce060 (8 083 168 байт, SHA-256 ed5153c8b21f4fa4959bacf658a8a61ff5f6a63692778fda2f3717c0a6a53d49) собран из чистого checkout, передан в VM113 и извлечён с идентичной квитанцией: 2242 файла, 33 141 744 байта. Это проверка исходников; проверка видео и смешанный soak продолжаются.

## 1.0.322 — 2026-11-27, Europe/Moscow

- Установлена причина ARTICLE_RECONCILIATION_REQUIRED в повторной проверке Docker daemon. Тест 0.15.28 моделирует таймаут с переводом времени на дату отправки, а квитанция брала текущее время гостя. В тесте источник времени для квитанции согласован с часами исходной фикстуры. Рабочий обработчик и проверки порядка timestamps сохранены.
- На VM113 сквозной тест прошёл на реальных тестовых контейнерах и PostgreSQL: worker и gateway остановлены и возвращены healthy, идентификаторы сохранены, StartedAt изменился. Журнал сохранил неизвестный исход и запрет повтора; проверена единственная синтетическая попытка. Внешних отправок не было. Для двух частных Docker-сетей потребовались явно выбранные свободные подсети /27.

## 1.0.321 — 2026-11-27, Europe/Moscow

- Матрица текущего исходного кода сверена на отдельном чистом checkout 97317c2 с архивом пакета 0.15.28. Проверены 241 файл checkout и 37 файлов пакета с 78 явно закреплёнными текущими хешами. Исторические component proofs сохранены.
- На VM113 три теста Docker quarantine и boot прошли с отдельной внутренней подсетью, как и пять проверок архива тома. Отдельный daemon-тест с PostgreSQL и Docker proxy вернул ARTICLE_RECONCILIATION_REQUIRED; для этого запуска успешное автоматическое восстановление не подтверждено.

## 1.0.320 — 2026-11-27, Europe/Moscow

- E8/A22. На VM113 финансовый обработчик опросил 100 RSS-источников. PostgreSQL зафиксировал 100 курсоров, 1000 уникальных записей и 1000 принятых для сводки наблюдений с проверенными темой, правами, автором и группой издателя. Все записи обнаружены до 120 с, p95 — 61,58 с. Остальные этапы финансового цикла проверяются отдельно.
- Интеграционная проверка парсера 0.15.28 сверяет канонический SHA каждого входа с матрицей текущих файлов и сохраняет исторические доказательства. В локальном наборе с отдельными PostgreSQL БД 809 тестов прошли, один пропущен из-за создания symlink на Windows. Все пять тестов архива, включая symlink, прошли на VM113. Тесты E2 с настоящим Docker запускаются в госте отдельно.

## 1.0.319 — 2026-11-27, Europe/Moscow

- E7/A12. Адаптер видео читает штатную форму history закреплённого ComfyUI 0.46.0. SaveVideo возвращает MP4 через PreviewVideo в массиве images с признаком animated=[true]. Отдельный videos по-прежнему поддерживается. В обоих случаях единственный допустимый файл должен принадлежать точному узлу SaveVideo закреплённого графа.
- 17 тестов video worker прошли с 0.15.28, включая неверный тип animated, посторонний узел и PNG. На VM113 подготовлены отдельные постоянная БД, S06, QA и одно тестовое задание. Генерация и побайтовая проверка MP4 требуют прогона с полными весами.

## 1.0.316 — 2026-11-27, Europe/Moscow

- E8/A22. При записи страницы PostgreSQL проверяет конфигурацию источников до обработки пакета, а обработчик применяет к каждому материалу прежние правила прав, срока годности, дедупликации и кластеризации. Устранена повторная проверка схемы того же профиля на каждый материал. Публичные функции при прямом вызове продолжают проверять входную конфигурацию.
- В первом прогоне на VM113 все 1000 материалов из 100 RSS-источников сохранились, за 120 с обнаружено 890; p95 — 163,99 с. Профилировщик насчитал 2400 проверок профиля (114,1 с накопленного времени в диагностическом прогоне). В повторном прогоне на той же VM после правки сохранились все 100 курсоров и 1000 уникальных материалов, все 1000 обнаружены за два интервала; p95 — 73,18 с. Пройден 77-тестовый набор NEWS с локальной PostgreSQL. Смешанный 72-часовой прогон четырёх профилей остаётся отдельным критерием.

## 1.0.315 — 2026-11-27, Europe/Moscow

- E8. Финальная source matrix обновлена для чистого release commit `94274eb8ae77fb37f09d095dd1c7d7561df0be4e` и закреплённого source bundle 0.15.28. Добавлен компонент E7 ComfyUI video worker с 28 исходниками/тестовыми материалами; исторические proofs не перезаписывались.
- Проверка матрицы: 241 файл release checkout и 37 package-bundle файлов, 73 явных final overrides, 5 исторических evidence paths и 13 metadata keys; source-matrix tests 4 passed. VM не использовалась.

## 1.0.314 — 2026-11-27, Europe/Moscow

- E7/A12, изображение. C05 читает медиа по частям до 262 144 байт согласно S06. На VM113 после исправления прочитан весь финализированный PNG 512 × 512 прежнего задания, подтверждены ревизия C05, одинаковый SHA файла и результата и квитанция image_bytes_verified. Журнал сохранил один submit. От claim до чтения прошло 441,689 с, в ComfyUI — 318,025 с. Тестовые сервисы остановлены с сохранением томов и приватных квитанций.
- 14 локальных проверок прошли на 0.15.28, включая регрессию для PNG крупнее разрешённой части S06. Эти результаты покрывают генерацию изображения. Видео требует собственной проверки. Внешних отправок не было.

## 1.0.313 — 2026-11-27, Europe/Moscow

- E7/A12 video worker. Добавлен отдельный allowlisted worker на точном ComfyUI 0.15.28 с durable submit claim, history/queue reconcile без повторного submit, strict pin graph и проверкой трёх Wan artifacts по размеру и SHA. MP4 проходит независимый video QA, C05 read-back и остаётся review-only, права unknown и публикация выключена.
- Локальный exact 0.15.28 набор: 90 passed, 1 существующее предупреждение Starlette/httpx; Ruff и py_compile чистые. Проверены синтетические pin/graph/model bytes/MP4, включая replay и C05 QA. VM inference и A12 acceptance не выполнялись.

# История подпроекта

## 1.0.312 — 2026-11-27, Europe/Moscow

- E7. На VM113 SD1.5 завершила один запрос за 318,025 с. Получен PNG 512 × 512 из 432 901 байта с SHA-256 e68b792c8b380f7582e583d57825602439d412ebc2cc7390005682d5971c8566. При пике 7 GiB OOM не зарегистрирован. При первом чтении результата журнал отклонил строковый cost с MEDIA_USAGE_INVALID.
- Обработчик передаёт стоимость в формате amount/currency, валюту читает из неизменяемого бюджета задания. PostgreSQL считает время от сохранённого submit-claim до чтения результата, включая ожидание между запусками worker. Проверки на выделенной тестовой PostgreSQL и в наборе worker/store — 12 passed. Окончание C05/QA для исходного задания проверяется отдельным poll.

## 1.0.310 — 2026-11-27, Europe/Moscow

- E8/A22. Режим replay существующего E4 TLS-стенда формирует 100 RSS-источников, один пакет из 1000 материалов и измеряет задержку обнаружения по времени записи в PostgreSQL. Проверяются полнота, отсутствие потери или удвоения записей и порог 95% за два poll-интервала.
- Локально прочитаны по HTTP все 100 лент, разобраны 1000 разных GUID с общей датой. На VM113 прошли проверки синтаксиса Python и Bash, запуск рабочего контейнера поставлен после E7 inference. Фактическая задержка и результат в БД будут известны после прогона.

## 1.0.308 — 2026-11-27, Europe/Moscow

- E8/A22. Внешний монитор VM113 теперь измеряет загрузку CPU по разности гостевых счётчиков Linux. Время guest не складывается с user повторно, idle и iowait исключены из занятости. Разрывы наблюдений и сброшенные счётчики не дают расчётной загрузки. Журналы прежнего формата совместимы.
- Девять тестов наблюдателя прошли. На VM113 две последовательные пробы дали 22,76% занятости CPU за первый интервал. Идёт накопление измерений. Это значение одного интервала; для приёмки A22 нужны 72 часа смешанной нагрузки с четырьмя экземплярами.

## 1.0.307 — 2026-11-27, Europe/Moscow

- E7. Поставщик ComfyUI запускается под UID 10001 с read-only rootfs. На VM113 независимый HTTP read-back подтвердил CPU, точный checkpoint и 12 типов узлов. Сверены содержимое контекста и SHA архива на D: и в госте.
- Подготовка экземпляра агента 0.15.28 теперь поддерживает закреплённый граф Wan 2.1. Подготовленный граф и привязка проверены локально. Генерация изображения и видео с записью в C05 требует отдельных проверок.

## 1.0.304 — 2026-11-27, Europe/Moscow

- E8. Исторические `components[].source` proofs оставлены без переписывания; добавлена отдельная финальная матрица для 264 файлов из чистого release checkout и закреплённого source bundle 0.15.28. 59 текущих overrides отделяют финальное содержимое адаптеров от исторических hashes.
- Добавлен read-only checker с проверкой clean Git commit, SHA/версии source bundle, полного source matrix, path aliases и явной классификации пяти старых evidence paths и 13 metadata keys. Локальный набор: 4 passed; вся матрица на чистом checkout: 227 Git files + 37 package files, 0 расхождений. VM не использовалась; старые исходники в archive не добавлялись.

## 1.0.303 — 2026-11-27, Europe/Moscow

- E7/A12. Веса SD1.5 объёмом 4 265 146 304 байта полностью размещены на VM113. Штатный валидатор 0.15.28 под UID 10001 проверил весь SHA-256 модели и граф и прочитал один inode через оба Docker-монтирования. Compose задаёт единый корень моделей, alias comfyui на закрытой сети и путь к pin.json. Подготовка экземпляра переиспользует E3 и проверяет точный результат штатного ComfyUI.prepare до запуска backend. На VM113 build_runtime сверил привязку dee2faf0…; HTTP submit и выходной PNG в этой проверке отсутствуют.

## 1.0.302 — 2026-11-27, Europe/Moscow

- E8, только synthetic E3. Добавлен нативный read-only browser probe, который сверяет `/profiles`, scoped API, состояние paused/manual, пустые bindings и точные revision/config hashes до и после reload; внешние запросы блокируются, mutations запрещены. Закреплены приватная квитанция VM113 и инструкции в `deployment/e8/UPLOADS_ACCEPTANCE.md`.
- Проверки exact 0.15.28: 12 contract tests прошли; на VM113 все четыре профиля прошли браузерный readback. ID контейнеров, `/uploads` и read-only key mounts сохранены; отправок не было.
- Ограничение: проверен только синтетический E3 management UI и readback, не публикационный transport и не остальные E3 acceptance.

## 1.0.301 — 2026-11-27, Europe/Moscow

- E5/E6. Штатные S19/S20 оставляют на тестовом томе журнал, доказательства, резерв и два слота. Добавлены постоянные финансовые данные для штатного интерфейса и отдельное наблюдение нового синтетического события после истечения TTL. PostgreSQL выдаёт читателям отдельные роли. На VM113 независимый S01-клиент прочитал один резерв и два слота через Docker DNS, финансовый клиент прочитал одно событие и две исторические оценки с одним конфликтом. Тесты прошли через отдельные сети и тома профилей на 0.15.28. Создание поверх существующих экземпляров заблокировано. Проверка двух новых экранов в нативном Postiz предстоит.
- E3/E8. После возврата первоначальных 12 контейнеров на VM113 все четыре профиля прошли проверку в браузере с reload. Сохранены ID и тома, ревизии и хеши конфигураций, paused/manual и пустые привязки. SHA-256 приватной браузерной квитанции 94ec63b2f4dc28d1f1cfd37c84cd4869b3df84e62bb770ab82c2562314bb2788. Архив сборки 5dbf24e проверен на VM113: 2 217 файлов, 8 046 872 байта, SHA-256 52946389b7f3bbd5c516dd128dd3d3a9fd90cd423005cd34809ac642b089028b. В локальном полном прогоне 757 passed, 20 skipped. Архив относится к указанному коммиту.

## 1.0.300 — 2026-11-27, Europe/Moscow

- E7. Полный адресный локальный набор worker, entrypoint, generation runner, C05 и Docker QA на exact 0.15.28: 64 passed, одно существующее предупреждение Starlette/httpx; Ruff clean; source/test hashes reuse-manifest обновлены. VM113 ретест пока не выполнен: свободная память 3.45 GiB ниже 6 GiB guard во время E3 восстановления/Ministral окна.

## 1.0.299 — 2026-11-27, Europe/Moscow

- E7. Синхронизированы source/test SHA в `docs/reuse-manifest.json` для worker, QA, shared entrypoint, Compose, Dockerfiles и текущих regression тестов. Записан частичный VM113 результат: QA не прошёл startup из-за старой роли в base dispatcher и недоступного synthetic bind mount; durable worker job не отправлялся. Ретест ожидает безопасного окна.

## 1.0.298 — 2026-11-27, Europe/Moscow

- E7. Уточнена инструкция развёртывания: `EDITORIAL_BASE` задаётся локальным образом repo:tag после проверки его `.Id`, потому что bare Docker image ID нельзя использовать как `FROM`. Документированы текущий dispatcher в обоих component image и выбор allowlisted роли через CMD. Runtime результат не изменён.

## 1.0.297 — 2026-11-27, Europe/Moscow

- E7. Добавлена проверка реальных media-generation/QA модулей через общий entrypoint: worker healthcheck и регистрация QA endpoint без запуска сервера. На exact 0.15.28 локально: 16 passed, одно существующее Starlette/httpx предупреждение; Ruff clean. На VM113 предыдущий запуск QA подтвердил `PLATFORM_ROLE_UNKNOWN` из-за прежнего dispatcher в base; оба E7 image теперь включают текущий `platform_entry.py`. Повторный runtime ждёт завершения восстановления E3 и подтверждения архитектора.

## 1.0.296 — 2026-11-27, Europe/Moscow

- E4/E8. Исправлены 61 вхождение SHA-256 для 36 файлов, для которых Windows-вариант с CRLF был побайтово эквивалентен исходнику Git с обязательным LF после преобразования окончаний строк. Проверены 23 хеша компонента ingestion по содержимому Git и точного снимка 0.15.28; 14 тестов штатных сборщиков прошли. Содержательные расхождения других компонентов в матрице переиспользования требуют отдельной сверки истории.

## 1.0.295 — 2026-11-27, Europe/Moscow

- E2, агент 0.15.28. Полные файлы трёх GGUF на VM113 сверены с закреплёнными SHA-256. Сохранены хеши трёх квитанций реального CPU inference. Ministral отклонил запрос в 550 токенов при контексте 512; первоначальный отказ сохранён. При контексте 1024 ответил «Yellow.» за 37,692 с, 550 входных токенов и 3 выходных, cgroup peak 3 829 317 632 байт, OOM 0. Оба Compose-сервиса Qwen/Ministral прошли независимый HTTP readback по Docker DNS, порты хоста закрыты. Исправлена очистка профиля legacy и подтверждено удаление оставшихся тестовых контейнера и сети. Предыдущие замеры не были эксклюзивными для всей VM.
- Локальный набор E2: 75 passed, 3 пропущены без DSN. Отдельно на VM113 набор БД профилей/тома прошёл 56 проверок на временном PostgreSQL. Совместная нагрузка полного стека, реальный reboot и 72-часовой тест остаются открытыми.

## 1.0.294 — 2026-11-27, Europe/Moscow

- E7. Оба component image включают текущий `platform_entry.py` в собственный каталог модулей, поэтому `python -m platform_entry` берёт allowlist из проверяемого E7 образа, а не из более ранней копии pinned base. Добавлена regression проверка обоих Dockerfile. Локальный exact 0.15.28 entrypoint/worker suite: 15 passed; Ruff clean. Пересборка и VM запуск ожидают окончания окна Ministral.

## 1.0.293 — 2026-11-27, Europe/Moscow

- E8/A22. Внешний наблюдатель различает пропуск измерений, даже когда часы работающего гостя продвинулись ровно на один период. Сохраняются оба интервала, расчёт скорости I/O через разрыв пропускается. Уведомление в stdout включает также перезагрузку и сброс счётчиков. Проверены семь сценариев локально. Эти проверки не подтверждают 72 часа смешанной нагрузки на VM113.

## 1.0.292 — 2026-11-27, Europe/Moscow

- E4/NEWS-01, агент 0.15.28. Профили news и finance принимают дополнительные фильтры по объектам, месту, автору и группе издателей. Имена авторов привязаны к сохранённым байтам RSS/Atom. Локально прошли 48 адресных тестов. Полная проверка рабочего дерева на 0.15.28 дала 754 passed и 20 skipped. На VM113 финальный образ f0bb2194 штатного финансового обработчика отобрал одну запись с четырьмя фильтрами, сохранил событие в PostgreSQL и включил его в дайджест. После изменения условий источника запись исчезла из дайджеста с сохранением истории. Данные синтетические, внешние публикации выключены. Для HTML и JSON API извлечение автора в этом прогоне не проверялось.

## 1.0.291 — 2026-11-27, Europe/Moscow

- E7. Добавлены роли `media-generation` и `media-qa-service` в allowlist и проверка их запуска через штатный `platform_entry`. Dockerfile компонентов наследуют общий entrypoint образа, задают роль через CMD и сохраняют в `PYTHONPATH` путь `platform_entry`. Compose не публикует порты и не монтирует Docker socket. На точном пакете 0.15.28 entrypoint и worker/QA тесты: 15 passed; Ruff clean. VM113 runtime для текущего исправления ещё не подтверждён.

## 1.0.290 — 2026-11-27, Europe/Moscow

- E3/E8. В проверке paused/manual появился режим --before-start для чтения профиля до включения самого Postiz. Через три внутренних GET сверяются состояние профиля, ревизия активации, пустые привязки и два независимых контрольных хеша. На VM113 все четыре профильных API вернули safe_to_start_postiz при фактическом exited своих UI-контейнеров; подстановка неверного baseline дала blocked/E8_PRESTART_BASELINE_MISMATCH. Семь локальных регрессий прошли. UI остаются остановленными до конца окна E2. Браузерное чтение после их запуска требуется отдельно.

## 1.0.289 — 2026-11-27, Europe/Moscow

- E7/A12. Подготовлен граф для изолированного теста SD1.5 (512×512, seed 11328) и pin в формате существующего ComfyImageWorkflowVerifier агента 0.15.28. Граф прошёл verify_image_workflow. Для checkpoint закреплены ревизия зеркала, размер и SHA-256 LFS. Прочитаны и захешированы карточка модели и текст CreativeML Open RAIL-M из закреплённых ревизий. Локальная передача файла весов начата. Полный локальный SHA, исполнение графа на VM113, выходной PNG и видео при этой проверке не подтверждены. Публикация выключена.

## 1.0.288 — 2026-11-27, Europe/Moscow

- E2/A22. После сверки полного гостевого SHA Qwen3.5-9B в VM113 ответил «Green» на один синтетический запрос через реальный llama.cpp CPU API. 25/2 токена, stop, 2,363 с после готовности. Перед удалением контейнера сохранены memory.peak, memory.events и RSS процесса. memory.peak 7237656576 B, oom/oom_kill 0, max 1030. Хеш квитанции и измерения приведены в E2 README. Локально 28 тестов completion, verifier и observer прошли. Длинный контекст и одновременная работа с полными четырьмя стеками не проверены.

## 1.0.287 — 2026-11-27, Europe/Moscow

- E7, package 0.15.28. Добавлен однократный `media-generation-worker`: он обрабатывает только один заданный durable request, отправляет лишь новый claim, неизвестный результат только сверяет, а завершённый image job проверяет по exact локальным bytes, сохраняет/readbacks через C05/S06 и добавляет неизменяемое QA evidence событие.
- Добавлен отдельный внутренний HTTP QA service и Compose deployment для worker + QA. QA выполняется в выделенном контейнере на internal network; worker не монтирует Docker socket. Вход ограничен 14 MiB JSON / 10 MiB image; transport не повторяет запросы. `MediaAsset/v1` остаётся `review_only`, `publishable=false`, rights `unknown`, QA `pending`.
- Локальный synthetic exact 0.15.28 прогон: worker, Compose, QA service, generation runner и C05 QA — 61 passed, 1 существующее предупреждение Starlette/httpx; Ruff passed. Compose `config --quiet` прошёл с фиктивными значениями. VM Compose/worker, isolated PostgreSQL и S06 HTTP ещё не прогонялись; Comfy model/workflow pin отсутствует, реальная генерация и A12 не заявляются. Video QA contract остаётся отдельным и не подключён к текущему image-only generation runner.

## 1.0.286 — 2026-11-27, Europe/Moscow

- E4/E6/A08. Сводка скрывает ранее собранное сообщение, когда журнал источника подтверждает смену текста лицензии или её адреса после сохранения наблюдения. На VM113 реальный polling одного финансового профиля сначала дал сводку с одним событием. По истечении интервала синтетический HTTPS-источник изменил условия; в PostgreSQL зафиксирован SOURCE_LICENSE_TERMS_CHANGED, курсор остался на ревизии 1, повторное чтение вернуло пустую сводку. Исходный текст, событие и решение первоначальной проверки сохранились в журнале. Проверялись отдельные CLI-процессы сборщика и чтения; обновлённый UI образ здесь не пересобирался.

## 1.0.285 — 2026-11-27, Europe/Moscow

- E2, агент 0.15.28. Штатный Compose теперь монтирует по одному существующему файлу GGUF read-only, сохраняет приватность каталога хоста и проверяет закреплённые хеши бинарника и весов. Добавлена HTTP-проверка готовности. На VM113 compose up --wait запустил Hy-MT из каталога 0700. Из отдельного контейнера через внутренний DNS подтверждены GET /health и /v1/models с точным alias. Второй запрос генерации не выполнялся. Проект проверки остановлен. 13 тестов pin/runtime прошли локально; проверка Compose-сервисов Qwen и Ministral ещё требуется.

## 1.0.284 — 2026-11-27, Europe/Moscow

- E6/A10. Исправлена потеря значимых цифр при канонизации Decimal. Значения 12.123456789012345678901234567891 и 12.123456789012345678901234567892 ранее превращались в одно, из-за чего пропадал конфликт. Теперь все разряды сохраняются при импорте, повторном чтении и сверке. Разность процентных пунктов считается точно в поддерживаемом диапазоне; относительный процент округляется до 28 значимых цифр на последнем делении независимо от настроек вызывающего кода.
- 22 локальные проверки фактов, сводки и хранения прошли, 1 тест PG пропущен локально. На VM113 через штатный контейнер 73c230eb… два исторических пакета импортированы в PostgreSQL; повторное чтение первого показало оба точных значения и один конфликт, повторный импорт не добавил строк. Исторические строки не переписывались. Для ранее округлённой записи исходную точность можно установить только по сохранённому исходному пакету.

## 1.0.283 — 2026-11-27, Europe/Moscow

- E8/A22. Добавлены выборка Linux RAM/OOM, инодов и I/O отдельного тома и внешний процесс записи JSONL. Дельты не вычисляются через пропуск, перезагрузку или сброс счётчика. На VM113 начат внешний замер с периодом 60 с в окне E2, первый снимок: MemAvailable 11197575168 B, на томе свободно 35265617920 B, OOM kills 0. Отдельный синтетический процесс воспроизвёл три последовательных результата observed → probe_unavailable → observed; шесть тестов прошли. Отказ самой VM и 72-часовой смешанный прогон здесь не воспроизводились.

## 1.0.282 — 2026-11-27, Europe/Moscow

- E2. На VM113 прошёл реальный CPU inference Hy-MT2-7B Q8 с полным гостевым SHA-256. Один запрос после прогрева вернул «Небо синее.» за 4,268 с; 18 входных и 8 выходных токенов, finish_reason=stop. В README E2 приведены хеши модели, образа, intent и ответа. Двенадцать тестовых UI-сервисов временно остановлены для освобождения памяти; доступность четырёх полных стеков при inference не проверена.
- E8. Для коммита 72e24f3 собран и доставлен на VM113 архив исходников 0.15.28. SHA-256 71823c6e107e86c75763f342b7eb9591ac2b5480b266828348a8bc25ac730680. Проверяющий процесс в госте сверил независимо переданные SHA и commit и распаковал 2196 файлов (32730502 байта), включая Postiz overlay и тест рецептурного расписания. Это архив зафиксированной версии разработки; более поздние изменения требуют новой сборки.

## 1.0.281 — 2026-11-27, Europe/Moscow

- E8/A22. Добавлен замер задержки штатного авторизованного GET профиля через API и PostgreSQL. На VM113 после первого отдельного запроса измерены 25 последовательных чтений на экземпляр. p95: news 14,56 мс; recipes 14,78 мс; finance 11,75 мс; trend-media 14,65 мс. Для всех 100 запросов проверены статус и неизменность ответа внутри своего профиля. Четыре серии прошли в окне подготовки E2 на loopback контейнеров API. Это короткий замер одного endpoint; смешанная нагрузка, путь через браузер и 72-часовое наблюдение остаются открытыми.

## 1.0.280 — 2026-11-27, Europe/Moscow

- Проверен полный локальный набор multifunctional-platform с wheel 0.15.28 и conftest из закреплённого snapshot: 734 passed, 20 skipped, 1 warning. Из пропусков четыре требуют TEST_DATABASE_URL для E1/E2, пятнадцать — PostgreSQL для профилей, один — Linux symlink. Результаты относятся к рабочему дереву на момент прогона.
- Уточнение к 1.0.277: в перечисленных пяти модулях не было теста из test_profiles_api.py. На VM113 в отдельном временном PostgreSQL 16.15 повторно выполнены все шесть модулей (включая API) и test_volume_checkpoint.py на Linux: 56 passed, без пропусков; одно предупреждение FastAPI/Starlette в тестовом клиенте. Четыре DB-сценария E1/E2 в этот повтор не вошли.

## 1.0.279 — 2026-11-27, Europe/Moscow

- E4/E6, агент 0.15.28. Финансовый профиль использует штатный сборщик новостей, фильтр тем/прав/свежести и объединение событий. Команда --event-digest читает до 20 свежих событий своего экземпляра для редакционной проверки. Она возвращает заголовки, ссылки и идентификаторы наблюдений и учитывает разрешение источника на сводку.
- На VM113 профиль finance в изолированной сети получил один синтетический календарь регулятора через HTTPS и сохранил событие в PostgreSQL. Второй запуск образа 5a7c9650… прочитал это событие с исходным URL через --event-digest. Локально прошли 57 проверок фильтрации, кластеризации и обработки опросов. Реальный финансовый поставщик и создание черновика в Postiz этим прогоном не проверялись.

## 1.0.278 — 2026-11-27, Europe/Moscow

- E7, агент 0.15.28. Исправлена граница durable claim: submit и reconcile теперь требуют отдельное autocommit-соединение PostgreSQL в состоянии IDLE. Это исключает внешний HTTP submit внутри незавершённой транзакции/savepoint. Локально точечный runner suite: 28 passed; Ruff passed.
- На VM113, image `sha256:1ca44e7f493d724e5d2f2950ad3c2b133bf593cdf6a557ffadf5a21ef60cc1ce` и PostgreSQL 16.15 `sha256:cadebe7c08430c896edac883fa92f8de2c36e330805e770fbee8a7eae13f144f`, synthetic A13 прогон подтвердил внешний readback `submitting|none|2|2` до SIGKILL. Worker завершён с кодом 137; после сбоя тот же claim сохранился. Read-only сверка history/queue восстановила synthetic job в `submitted|synthetic-a13-job-6|4|4`; единственный HTTP POST, по одному GET history/queue, повторный submit вернул `not_submitted`.
- Только внутренняя сеть без опубликованных портов; модель не загружалась, inference и A12 не выполнялись, реальных отправок не было. Промежуточные timeout прогоны r7/r8 закрыты GET-only сверкой; r6 оставил только изолированный synthetic fixture artifact без повторного submit. После восстановления QGA удалены все завершённые стеки r7–r9; E3/E5 не затронуты. Приёмка живой модели/ComfyUI и A12 остаётся открытой.

## 1.0.277 — 2026-11-27, Europe/Moscow

- Общая регрессия профилей 0.15.28. Обновлена тестовая имитация Docker-проверки C05 под фактический запуск media_qa_runner и чтение квитанции через exec. Dockerfile.job-api использует штатную проверку обеих версий пакета. Обновлён хеш валидатора профилей после изменения правил рецептов.
- Локально 575 тестов прошли, 15 проверок PostgreSQL пропущены из-за отсутствия локального DSN. На VM113 пять модулей (news, finance, media jobs, control registry, trends), включающие эти 15 проверок, выполнены в одной новой временной БД PostgreSQL 16.15 на Docker loopback: 43 passed, 0 skipped. Внешние поставщики и публикации в этих тестах не задействованы.

## 1.0.272 — 2026-11-27, Europe/Moscow

- E8, только synthetic E3. В Postiz 2.25.1 через локальную сессию тестового редактора ровно один раз загружен PNG по штатному `/media/upload-server`; readback записи и байтов совпал: 76 B, SHA-256 `30a8c886…27aff6`. Cookie не читались/не логировались, отправки не выполнялись.
- Отдельный checkpoint четырёх E3 `/uploads` томов (`4e8c2028`) восстановлен в новые network-isolated volumes на exact 0.15.28 helper image. Сверены полный список путей, включая корень, типы, размеры, mode, uid/gid, SHA-256; news PNG остался только в news, restore volumes к запущенным стекам не подключались. После этого A04 подтвердил 28 сервисов, 13 внутренних сетей и закреплённые образы.
- После восстановления все четыре read-only BFF/API проверки подтвердили `paused/manual`, paused activation, нулевые sources/targets/bindings и те же конфигурационные SHA; HTTP mutations=0. `docker inspect` подтвердил `restart=no` для четырёх Postiz UI контейнеров.
- Добавлены внешний Compose restore overlay и paused-state gate helper. Локально 25 тестов прошли, один Windows-only symlink тест пропущен, Ruff прошёл. Отдельный checkpoint не менял основной E8 DB/editorial fixture bundle; restore volumes не подключались, старт из них не выполнялся.

## 1.0.276 — 2026-11-27, Europe/Moscow

- E6, агент 0.15.28. Режим finance-ingest --review строит исторический бюллетень из единого снимка PostgreSQL. Он сверяет исходные факты и включает связанные наблюдения своего экземпляра из последующих пакетов. При несовпадении данных либо превышении 1000 фактов просмотр блокируется. На VM113 штатный контейнер после первого импорта вернул один факт; после второго при чтении первого пакета показал оба значения и один конфликт, без допуска к публикации. В локальных тестах preview/import прошли 27 проверок. Провайдер текущих рыночных данных здесь не подключался.

## 1.0.275 — 2026-11-27, Europe/Moscow

- E6, агент 0.15.28. Импорт исторического пакета выполняется в одной транзакции PostgreSQL. При конфликте идентификатора в конце пакета откатываются и предыдущие новые факты, и созданные записи о расхождениях. Штатный образ fb75438f… на VM113 проверен на синтетических данных: после отказа таблица сохранила два исходных факта и прежнее число конфликтов. Повтор принятого пакета добавил ноль фактов. Локально прошли 14 тестов, один отдельный тест с PostgreSQL DSN пропущен. Импорт реальных котировок здесь не проверялся.

## 1.0.274 — 2026-11-27, Europe/Moscow

- E4, агент 0.15.28. На VM113 штатный обработчик опросил три синтетических HTTPS-источника одного профиля и сохранил по одному материалу каждого типа. Немедленный повтор дал три not_due. После интервала ревизия курсора JSON API выросла до 2, RSS после 304 и HTML после ARTICLE_SELECTOR_NO_MATCH сохранили ревизию 1. Скрипт завершился с E4_THREE_SOURCES_OK. Использовались PostgreSQL и изолированная сеть. Внешние источники и защита от перенаправлений в этом прогоне не проверялись.

## 1.0.273 — 2026-11-27, Europe/Moscow

- E4, агент 0.15.28. Первый запуск источника теперь показывает lag=0. При повторной проверке лицензии ответ 304 самого RSS сохраняет статус not_modified и байтовое доказательство условий без продвижения курсора. На VM113 штатный контейнер прошёл HTTPS/ETag/304 и 429 с Retry-After=190 через PostgreSQL и локальное хранилище. Три фактических опроса дали одно событие, один материал, одну ревизию курсора и четыре наблюдения исходных байтов. Образ 78c282bd…; 20 адресных тестов прошли локально. Источник и условия синтетические.
- E6. Импорт сравнивает instance_id входного пакета с EDITORIAL_INSTANCE_ID экземпляра до подключения к БД. Проверены отсутствие и несовпадение области: штатный контейнер 212d3bda… на VM113 вернул exit 2, схема в свежем PostgreSQL ещё не появилась. Два исторических факта своего профиля импортированы; replay не добавил строк. 11 тестов импорта прошли локально. Текущие рыночные данные этим прогоном не проверялись.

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

## 1.0.218 — 2026-11-28, Europe/Moscow

- Исправлена проверка производительности E4: синтетический HTTPS replay fixture
  теперь обслуживает независимые источники параллельно с увеличенной очередью;
  тест ограниченного параллелизма использует `Barrier` вместо таймера, а SQL
  receipt использует явные фиксированные имена таблиц.
- Исправлен race C05 при одинаковом content-addressed raw asset: `ACCESS_DENIED`
  сверяется по тому же владельцу, operation и спецификации и считается успехом
  только после проверки завершённой квитанции. Добавлен детерминированный тест.
- Неуспешная квитанция NEWS теперь содержит `source_id`; для общего
  `COLLECTOR_FAILED` добавляется только класс исключения, без его текста.
- Исправлен API.md по фактическим форматам `AgentError`, `HTTPException` и
  ошибок FastAPI/Pydantic; добавлены отсутствовавшие коды валидации Registry.
- Проверки exact 0.15.28: focused subset — 146 passed, 6 PostgreSQL tests
  skipped без `EDITORIAL_NEWS_TEST_DSN`, 1 существующее предупреждение;
  C05 stress — 1,200 параллельных операций без ошибок; Ruff, compileall,
  `git diff --check` и canonical source hashes прошли. VM113 replay после
  исправления C05: 990/1000, 99/100 sources, p95 18.05 сек; остался один
  `COLLECTOR_FAILED`, поэтому порог приёмки не достигнут. Новый pinned image
  `sha256:5499ae1e…` собран и прошёл healthcheck; replay r3 прошёл: 100/100
  sources/cursors, 1000/1000 received/distinct/accepted, 1000/1000 в окне
  120 секунд, p95 20.062 секунды; все worker outcomes успешны.
- Ограничения: принята только синтетическая throughput-проверка E4; mixed
  four-profile A22, recovery и полная приёмка E4–E8 остаются открытыми.

## 1.0.493 — 2026-11-28, Europe/Moscow

- Hardened the S07 candidate preview with pre-parse byte caps: 2,000,000 bytes
  for source HTML and 8 MiB each for extraction and terms artifacts. The adapter
  replays the exact `recipe-jsonld-v1` parser and rejects changed C02 nested
  fields or mismatched extraction.
- Exact 0.15.28 combined parser/preview suite: 25 passed; C02 schema checks,
  Ruff, `py_compile`, and `git diff --check` passed. Live S07/source/C05 and
  VM113 acceptance remain open; no external sends.

## 1.0.494 — 2026-11-28, Europe/Moscow

- Added a pure S07 cursor eligibility planner. It blocks stale claim/cursor/terms
  observations, partial pages, unprocessed or unresolved items, and missing or
  undeclared receipt references; duplicates and skips remain accounted.
- Exact 0.15.28 planner tests: 15 passed; Ruff, `py_compile`, and `git diff
  --check` passed. The output is `planned_not_committed`; it does not authenticate
  C05 receipts or claims, assess rights, perform C06 CAS, or prove live acceptance.

## 1.0.495 — 2026-11-28, Europe/Moscow

- Hardened the S07 planner so each skip carries a typed C06 skip code and an
  evidence-ref list; supplied evidence must be both declared and observed.
  Added malformed claim/page-status type regressions.
- Exact 0.15.28 planner suite: 17 passed; Ruff, `py_compile`, and `git diff
  --check` passed. Planner remains noncommitting; C05/C06 and VM acceptance
  remain open.

## 1.0.496 — 2026-11-28, Europe/Moscow

- Reconciled the reuse matrix with clean pinned source checkout `774f58d`.
  Historical final overrides are recalculated against their exact release or
  package source; new S07 implementation hashes stay in `implementation_addenda`.
- Exact 0.15.28 source-matrix verifier on a clean worktree and pinned source
  bundle: 303 files checked, zero mismatches (264 release checkout, 39 package
  bundle). No VM/live acceptance is asserted.

## 1.0.497 — 2026-11-28, Europe/Moscow

- Added a consistency gate requiring declared page item count to equal accounted
  outcomes plus explicit unprocessed items; mismatch blocks cursor eligibility.
- Exact 0.15.28 planner suite: 19 passed; Ruff, `py_compile`, and `git diff
  --check` passed. This checks the supplied report, not source completeness or
  durable C06 CAS.

## 1.0.498 — 2026-11-28, Europe/Moscow

- S07 planner now rejects duplicate stored candidate IDs, conflicting hashes for
  one ID, and duplicate candidate hashes under different IDs.
- Exact 0.15.28 planner suite: 22 passed; Ruff, `py_compile`, and `git diff
  --check` passed. This remains a local eligibility check, not live C06 CAS.

## 1.0.499 — 2026-11-28, Europe/Moscow

- S07 cursor planning now rejects repeated stored candidate IDs, conflicting
  hashes for one ID, and identical hashes under different IDs.
- Exact 0.15.28 planner suite: 22 passed; Ruff, `py_compile`, and `git diff
  --check` passed. No external effects or C06 CAS are performed.

## 1.0.500 — 2026-11-28, Europe/Moscow

- Updated the S07 boundary document to match declared item count and duplicate
  candidate identity checks in the noncommitting cursor planner.
- Documentation reconciled with 22 passing exact 0.15.28 planner tests and the
  append-only reuse addendum; no live source, rights, or C06 CAS is asserted.

## 1.0.501 — 2026-11-28, Europe/Moscow

- Hardened the recipe rights evaluator: media proof binds
  `observed_in_original`; C05 read-back verifies every chunk metadata field and
  whole-object SHA; read transport failure is `evidence_unavailable`, malformed
  terms input is rejected before decisions.
- Exact 0.15.28 rights suite: 9 passed; Ruff, `py_compile`, and `git diff
  --check` passed on a synthetic C05 fixture. Live rights/source/VM and media
  publication remain unaccepted.

## 1.0.506 — 2026-11-28, Europe/Moscow

- RU language evidence must appear in both title and body and meet a conservative
  density threshold; short/mixed/foreign-Cyrillic/ambiguous material is rejected.
  Old observations that fail preview are fenced by a terminal review-required
  claim containing the exact observation, revision and reason.
- Exact 0.15.28 NEWS tests: 95 passed; storage governance: 23; reuse matrix: 4
  (122 total). Ruff, `py_compile` and RU Compose merge passed; merged worker
  config has translation=none, no MADLAD network and no published ports. This
  remains a heuristic gate; no VM113 or live source/destination acceptance.

## 1.0.501 — 2026-11-28, Europe/Moscow

- E8 synthetic RSS now supports a Russian-only NEWS fixture with deterministic Russian
  title/body text and rejects unsupported language/profile combinations. English fixtures
  retain their existing default.
- Added a feed-level regression for RU content and invalid language selection. The fixture
  does not itself establish source-language gating, model inference, worker preparation,
  MADLAD-off readiness, or two-target read-back; these remain E8 acceptance work.

## 1.0.513 — 2026-11-28, Europe/Moscow

- Исправил обнаружение профилей: валидатор каталога примеров пропускает отдельные
  versioned policy/config документы с собственным `schema`, не пытаясь разобрать
  их как профиль. Добавил регрессию для синтетической политики хранения NEWS.
- Проверки exact 0.15.28: профильная/E8 регрессия после исправления, `git diff --check`.
  Интеграционные PostgreSQL проверки пропускаются без выделенной тестовой БД;
  VM113 acceptance ждёт завершения D12. Реальные отправки не выполнялись.

## 1.0.518 — 2026-11-28, Europe/Moscow

- E3 `browser_probe.py` переведён с прямого APIRequestContext login на штатную
  форму Postiz. Fail-closed guard пропускает один точный синтетический `.invalid`
  owner POST и проверяет `provider=LOCAL`; query/fragment на login/create URL
  блокируются, дополнительные мутации запрещены.
- Точный venv 0.15.28: E3 suite — **45 passed**, Ruff, py_compile и diff-check прошли.
  Browser/runtime приёмка не выполнялась: Playwright host package и Docker daemon
  отсутствуют, D12 ещё активен; прежняя причина timeout не установлена.

## 1.0.517 — 2026-11-28, Europe/Moscow

- Переименовал gateway probe description и тест, чтобы они описывали только
  наблюдаемые HTTP auth/alias ответы, без неподтверждённого утверждения о model calls.
- Тесты gateway probe/service на точном venv 0.15.28: **5 passed**; Ruff/diff-check
  прошли. Docker runtime не запускался.

## 1.0.516 — 2026-11-28, Europe/Moscow

- Убрал неподтверждённый runtime `model_calls=0`: probe NEWS gateway фиксирует только
  наблюдаемые HTTP статусы. Отсутствие upstream вызова для запрещённого alias
  проверяется unit-тестом gateway с пустым backend mock; runtime-отчёт не заявляет
  независимый backend counter.
- На закреплённом окружении 0.15.28 повторно прошли `profiles + E8`: **961 passed,
  28 skipped**; Ruff, compile и diff-check прошли. VM113 и Docker не запускались.

## 1.0.515 — 2026-11-28, Europe/Moscow

- В NEWS RU harness добавил отдельный синтетический токен соседнего профиля. Probe
  требует от него HTTP 401, отвергает повторное использование токена до сетевого
  вызова и не выводит credentials. Синхронизировал runbook, prompt, TECH_SPEC и reuse hash.
- Точная локальная venv 0.15.28: `profiles + E8` — **961 passed, 28 skipped**;
  E2/E3/E5 с утверждённым source snapshot — **114 passed, 3 skipped**. Skip требуют
  изолированной PostgreSQL/fixture среды. Compose runtime и VM113 не запускались;
  реальные отправки отсутствуют.

## 1.0.514 — 2026-11-28, Europe/Moscow

- Синхронизировал проверки шести инертных шаблонов (включая отдельный RU NEWS),
  их Compose-набор и точный выбор `news-template` в проверке ревизии. Обновил
  current-source overrides для изменённых валидатора и теста.
- На закреплённом venv и wheel 0.15.28: полный набор profiles + E8 — **959 passed,
  28 skipped**, одно предупреждение Starlette. Skip требуют выделенных PostgreSQL
  или fixture-плагинов. Runtime VM113 и inference не запускались; внешних отправок нет.

## 1.0.515 — 2026-11-28, Europe/Moscow

- E4: добавлен короткий shared activation fence для финального NEWS commit всех
  исходов poll: success, failure и 304. Fetch и запись C05 остаются вне fence;
  синтетический worker test проверяет остановку batch, если pause уже победила.
- Независимый code review выявил оставшийся P2: при потере control-сессии во время
  NEWS commit advisory fence может исчезнуть раньше независимой NEWS-транзакции.
  Из-за этого текущий механизм сериализует только штатную конкуренцию при живом
  соединении и не доказывает строгую межбазовую гарантию паузы. Добавлен план
  durable in-flight leases, `pause_pending` и сверки unknown по `poll_id`; это
  остаётся незавершённым требованием E4.
- Проверки на закреплённом venv и wheel 0.15.28: 33 passed, 6 optional PostgreSQL
  skipped (нет `EDITORIAL_CONTROL_TEST_DSN`); Ruff, py_compile и `git diff --check`
  прошли. Runtime/VM113 не запускались из-за активного D12 окна; отправок не было.

## 1.0.516 — 2026-11-28, Europe/Moscow

- E4: реализованы schema v4 durable per-source poll leases, неизменяемые события
  lease/pause и pause request с состоянием `pause_pending`. Новые poll leases
  блокируются после запроса паузы; подтверждённая пауза фиксируется только после
  завершения NEWS connection transaction и закрытия последнего lease. При
  неизвестном commit или потере процесса активный lease не истекает автоматически.
- Worker передаёт `poll_id` и точные profile/activation revisions; runner закрывает
  lease лишь после выхода из NEWS connection context. Добавлена явная digest-pinned
  миграция control registry v3→v4 с grant новых таблиц существующим scoped ролям.
- Проверки на exact wheel 0.15.28: 42 passed, 11 optional PostgreSQL tests skipped
  (нет disposable DSN); Ruff и py_compile прошли. Docker daemon отсутствует,
  поэтому Compose/PostgreSQL runtime не проверялись. VM113 не менялась, D12 остаётся
  активным; реальных отправок не было. Точная operator reconciliation неизвестного
  lease и PostgreSQL acceptance остаются открытыми.

## 1.0.640 — 2026-11-29, Europe/Moscow

- Re-pinned the E8 current-source matrix to clean commit `65438c22b6aa2550ab957fd3cf0fa90ff142539e` after adding the gated NEWS metrics PostgreSQL acceptance test. Independent verification matched 264 release-checkout files, 39 exact 0.15.28 package-bundle files, and 169 overrides; source bundle SHA stayed `7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`. The unified `python scripts/check.py` run passed: 8,327 passed, 145 skipped, 0 failed/errors; platform skips include Linux-only checks and Windows symlink restrictions, and PostgreSQL URL-dependent checks were skipped. Native PostgreSQL execution remains unverified; this pin is not runtime acceptance.
## 1.0.641 — 2026-11-29, Europe/Moscow

- Hardened the opt-in NEWS metrics PostgreSQL acceptance test so it refuses a pre-existing fixed metrics role and cleans up only roles successfully created by that test invocation. Added a regression proving `require_new` rejects an existing role before ALTER/REVOKE/DROP OWNED. Exact 0.15.28 focused role/PostgreSQL-gate tests: 17 passed, 2 skipped (Windows symlink privilege; explicit disposable PostgreSQL marker absent). Ruff and py_compile passed. Native PostgreSQL, Docker and VM113 checks remain outstanding.

## 1.0.642 — 2026-11-29, Europe/Moscow

- NEWS metrics role provisioning now requires a PostgreSQL superuser because PostgreSQL 16 gives a CREATEROLE-only creator an immutable ADMIN membership in the created role. Expanded the gated native acceptance case to assert CREATEROLE denial without mutation, no metrics-role membership, and rejection of an existing fixed role without changing its OID, password hash, attributes, marker or explicit CONNECT ACL; cleanup is restricted by marker and OID. External `news_db` network isolation and removal/rotation of the temporary superuser secret are explicit deployment gates. Exact Python 0.15.28 `profiles + deployment/e8`: 1,295 passed, 37 skipped, 1 warning; focused tests: 21 passed, 2 skipped; Ruff, py_compile and diff check passed. Native PostgreSQL was skipped without the explicit disposable fixture. Earlier `scripts/check.py` evidence used 0.15.18 and is not 0.15.28 evidence; no Docker/VM113 runtime acceptance.

## 1.0.643 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to commit `7b3f0cda811331d0ea1bfb2e60b7eecbae3116f9` for the NEWS metrics superuser and disposable-role hardening. Independent verification matched 264 release-checkout files, 39 exact 0.15.28 package-bundle files, and 169 overrides; source bundle SHA remains `7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`. Matrix tests: 4 passed. This is source correspondence only; isolated PostgreSQL, Docker, VM113 and production acceptance remain outstanding.

## 1.0.644 — 2026-11-29, Europe/Moscow

- Extended the opt-in PostgreSQL acceptance test with an idempotent replay of NEWS metrics-role provisioning, asserting stable role OID, nonprivileged/no-membership attributes and exact CONNECT grant. This checks safe convergence after an ambiguous caller result but does not inject a lost COMMIT acknowledgement. Exact Python 0.15.28 `profiles + deployment/e8`: 1,295 passed, 37 skipped, 1 warning; focused tests: 21 passed, 2 skipped; Ruff, py_compile and `git diff --check` passed. Native DB, Docker and VM113 acceptance remain outstanding.

## 1.0.645 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to `06a3e69e5e48a7034b4675acd9126830647c32ab` for the replay regression. Independent verification matched 264 release-checkout files, 39 exact 0.15.28 package-bundle files, 169 overrides and the pinned bundle SHA; matrix tests passed 4. This remains local source evidence, not PostgreSQL/Docker/VM113 runtime acceptance.

## 1.0.646 — 2026-11-29, Europe/Moscow

- Added an opt-in fail-closed provisioning mode for creating a fresh control metrics role and a random test-only marker for safe disposable cleanup. Expanded gated PostgreSQL acceptance to cover collision refusal with unchanged OID/password/attributes/comment/CONNECT ACL and cross-table instance mapping conflicts with no RLS scope. The exact 0.15.28 suite passed 1,295 tests with 38 skips and 1 warning; native PostgreSQL remains skipped without the explicit disposable superuser DSN. Docker and VM113 acceptance remain outstanding.

## 1.0.647 — 2026-11-29, Europe/Moscow

- Re-pinned the clean E8 source matrix to `0e6a3ac04dc7d9e68b9d7dc35df56f990e4009d6` for control metrics role collision and cleanup hardening. Independent verification matched 264 release-checkout files, 39 exact 0.15.28 bundle files and 169 overrides; matrix regression tests passed 4. This is source correspondence only, not native PostgreSQL/Docker/VM113 acceptance.

## 1.0.650 — 2026-11-29, Europe/Moscow

- Исправлена передача многострочного Python verifier через Windows PowerShell:
  теперь он исполняется из временного `.py` и удаляется в `finally`. Добавлен
  изолированный fault-path harness: код pytest 23 передаётся вызывающему коду,
  переменные DSN/Docker убраны из процесса теста, исходные окружение и каталог
  восстановлены. Harness прошёл; exact 0.15.28 E2 suite: 80 passed, 3 skipped
  (требуют disposable PostgreSQL/Docker), 1 существующее предупреждение. Локальная
  проверка; Docker recovery и VM113 runtime остаются открыты.

## 1.0.649 — 2026-11-29, Europe/Moscow

- Исправлена проверка закреплённой схемы D12: SHA-256 вычисляется по каноническим
  LF-байтам, одинаковый JSON проходит на Windows с CRLF и в Linux-контейнере с LF.
  Добавлена регрессия обоих форматов. Точный Python 0.15.28: D12 observer 42 passed;
  D10 registry и E8 source-matrix вместе 24 passed; полный набор `profiles +
  deployment/e8` — 1,314 passed, 38 skipped, 1 warning. Пропуски требуют отдельных
  PostgreSQL DSN, поддержки Windows symlink или pinned fixture plugin. Тесты
  использовали только локальный игнорируемый source snapshot 0.15.28. Docker,
  PostgreSQL, VM113 и реальные отправки не использовались.
## 1.0.875 — 2026-12-02, Europe/Moscow

- E8/A22-N. Guest helper собирает полный Linux PSI; только A22 observer переносит
  валидированные серии в журнал. D12/OMV parser сохраняет старый формат.
  Capacity summary допускает старые журналы без PSI, а `--require-psi` требует
  полный набор и строит наблюдённые максимумы avg10 без новых порогов. Проверки:
  targeted E8 pytest, Ruff, py_compile и `git diff --check` — результат будет
  внесён append-only после завершения. VM/runtime/OMV не запускались.


\n
## 1.0.906 — 2026-12-02, Europe/Moscow

- E8 A22 bind `source_sha256` is now computed and compared with pinned lock data:
  file-byte digest or deterministic sorted tree digest over relative POSIX path,
  type, mode, and regular-file content digest. Symlinks/special files fail
  closed. Added tampered tree/file regressions. Focused tests are rerunning;
  no runtime/VM was used. Named explicit volumes must use the exact
  `<instance_id>_` prefix; project-scoped unnamed volumes remain valid.
## 1.0.909 — 2026-12-02, Europe/Moscow

- E8 A22 canonical bind/secret verification now walks source paths using POSIX
  directory descriptors and `O_NOFOLLOW`, enumerates trees through opened directory
  descriptors, and hashes opened file descriptors. Unsupported production hosts
  fail closed; path-based access remains behind the explicit synthetic-test seam.
  Canonical instance IDs reject `_` to avoid ambiguous exact volume namespaces.
  README and TECHNICAL_SPEC document the constraint. Exact targeted modules:
  40 passed, 6 skips (four Windows symlink capability, one Windows POSIX-mode,
  one non-POSIX openat path-swap); Ruff, py_compile, schema validation and diff check
  passed. No Docker/VM/runtime. Candidate remains non-executable and create-only
  revalidation remains required.

## 1.0.910 — 2026-12-02, Europe/Moscow

- Reviewed final E8 A22 prestart hardening: openat/O_NOFOLLOW traversal, exact
  instance-scoped volumes, protected secret-root owner, and stable file/tree
  digests have no remaining code findings. Targeted suite: 40 passed, 6
  Windows/non-POSIX skips. The two existing 1.0.906 notes describe different
  snapshots and are retained unchanged; current final evidence is this entry
  together with 1.0.909. Full production Compose is still unresolved, so the
  candidate remains non-executable. No Docker/VM/runtime was used.

## 1.0.912 — 2026-12-02, Europe/Moscow

- E1 follow-up corrects the worker regression to enter the active preparation
  path on the real `ReserveServerCycle`, finish a synthetic quality-ready
  claim, and prove one `prepare_once()` with zero `run_once()`, `_schedule()`
  or publish calls. Offline Compose now uses a sanitized CLI environment that
  excludes ambient Compose interpolation. Variable images are explicitly
  candidate placeholders; the required digest/approved-receipt preflight is
  not implemented. Target E1 tests: 5 passed; Ruff, py_compile, JSON/YAML parse
  and diff check passed. No runtime/VM; production pins and gateway remain open.

## 1.0.913 — 2026-12-02, Europe/Moscow

- E8 security: legacy soak-controller mode refuses any plan containing NEWS
  unless `--news-russian` invokes the RU execution gate before journal/Docker
  side effects. Canonical prestart lock schema and builder now accept only
  default/explicit bridge drivers and reject pinned plugin networks. Targeted
  tests: 37 passed, 6 Windows/POSIX-capability skips; Ruff, py_compile, schema
  JSON parse, and diff check passed. No D12, VM or runtime was changed.

## 1.0.914 — 2026-12-02, Europe/Moscow

- E1/E8 offline NEWS RU source merge is reproducibly rendered from real
  per-instance/control/role and application Compose sources, with the fixture
  overlay excluded. It yields 21 default services, zero published ports and
  six unresolved external networks. The manifest/test record the service-role
  inventory plus DB/worker duplication, API distinction, gateway/router
  network mismatch, secret exposure, generated bind behavior and missing image
  receipts. Canonical status remains incomplete. Targeted render test: 1 passed;
  Ruff, py_compile, manifest JSON parse and diff check passed. No runtime/VM.

## 1.0.915 — 2026-12-02, Europe/Moscow

- Added a separate candidate-only NEWS RU network overlay to the full offline
  source render. `model-gateway` now uses only `profile_model` and E2
  `ai_internal`, waits for healthy `llama-router`, and removes the `model_backend`
  external definition. Only gateway/router attach to `ai_internal`; NEWS worker
  remains on `profile_model` and OpenCode shares its namespace. Manifest and
  offline regression now assert exact service/network inventory and zero
  published ports. Targeted Compose render: 1 passed; Ruff, py_compile, manifest
  JSON parse, and diff check passed. Canonical manifest stays incomplete:
  gateway policy/authorization, database and secret boundaries, UI/API routes,
  image pins and runtime evidence are unresolved. No runner, runtime, or VM was
  changed or started.

## 1.0.916 — 2026-12-02, Europe/Moscow

- Corrected the candidate NEWS RU merge to use one E3 editorial application DB:
  removed E1 `editorial-api`, `editorial-db`, `editorial-integration`, and their
  unused `editorial-state`/`editorial-db-data` volumes, kept
  `postiz-db`, and reused generated `postgres`, `editorial-db-init`, and E3
  `profile-api`. Postiz follows the source-verified BFF endpoint over the exact
  per-instance external `bff` network plus its own infra network, without E3
  private DB attachment. API and BFF credentials use existing Compose secret
  files. Offline manifest/test inventory is 18 default services and six
  external networks; status remains incomplete. E8 full-merge and E1 legacy
  Compose checks: 6 passed; Ruff, py_compile, manifest JSON parse, and diff
  check passed. Existing E1 candidate/fixtures and runners were not changed.
  Only synthetic `docker compose config` was rendered; no containers/build/VM.
  Secret contents/parity, live BFF read-back, external DB/control/NEWS network
  ownership and production pins remain unverified.

## 1.0.917 — 2026-12-02, Europe/Moscow

- Разведены области E1 и E8 в документации: E1 — отдельный восьмисервисный
  offline candidate; выбранный E8 render — 18 default services. Исторические
  E1 runtime-команды помечены как runbook без текущего разрешения. Manifest
  фиксирует точный список E1 services, actual Compose source order (включая
  generated control/instance/role files) и ограничение: digest относится только
  к Postiz image. Добавлены consistency assertions. Проверки: E8 full-merge и E1
  Compose tests — 6 passed; Ruff, py_compile, manifest JSON parse и diff-check
  прошли. Candidate остаётся incomplete; проверялся только synthetic offline
  Compose config, без runtime/VM/реальных отправок.
## 1.0.918 — 2026-12-02, Europe/Moscow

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
## 1.0.919 — 2026-12-02, Europe/Moscow

- Full offline NEWS RU provenance probe now skips before snapshot creation unless
  running on the receipted CPython 3.12.0 Windows AMD64 host; the skip explicitly
  does not accept Linux/macOS. On the supported host, absent Compose or mismatched
  version/SHA remains a failure. Added regressions for early unsupported-host skip
  and supported-toolchain drift. Target E8/E1 tests: 11 passed; Ruff, py_compile,
  manifest JSON/hash consistency, and diff-check passed. Manifest remains
  incomplete; no runtime/VM.
## 1.0.948 — 2026-12-03, Europe/Moscow

- E8 platform suite on the patched tree passed: 691 passed, 28 skipped, one
  Starlette/httpx warning. The receipt CLI test now passes on Windows, along
  with canonical image/security pin regressions and static NEWS RPC build-path
  resolution. Skips are Windows/Linux capability gaps, root-owned fixture
  requirements, and unconfigured PostgreSQL DSNs. No Docker/runtime/VM action;
  package remains 0.15.28 and production manifest remains incomplete.

## 1.0.951 — 2026-12-03, Europe/Moscow

- Recorded the root check-runner formatting follow-up. The prior full suite
  completed 8,470 passed, 0 failed, 216 skipped, but the run failed formatter and
  final diff checks. The root tooling tests pass after formatting (102 passed,
  one existing Starlette/httpx warning); a new full check is pending. No platform
  runtime or package version change; agent remains 0.15.28.

\n
## 1.0.951 — 2026-12-03, Europe/Moscow

- Recorded the root check-runner formatting follow-up. The prior full suite
  completed 8,470 passed, 0 failed, 216 skipped, but the run failed formatter and
  final diff checks. The root tooling tests pass after formatting (102 passed,
  one existing Starlette/httpx warning); a new full check is pending. No platform
  runtime or package version change; agent remains 0.15.28.
## 1.0.997 — 2026-12-04, Europe/Moscow

- Усилена защита pathname одноразового create marker через directory fd,
  relative no-follow open и post-`fsync` identity check; замена marker
  fail-closed с `A22N_EXECUTOR_MARKER_PATH_CHANGED`. Новый replacement-race
  regression; executor/authorization: 70 passed. VM/Docker не запускались.
- ТЗ, implementation prompt, agent.md и E8 README синхронизированы: результаты
  2 декабря помечены историческими, `docker compose create` подтверждается
  read-only inspect как точный набор `created` контейнеров без running state.
  Исполнительный allowlist и Compose/socket gate остаются закрытыми.
## 1.0.998 — 2026-12-04, Europe/Moscow

- Уточнён storage ceiling VM102 по точным read-only `df`/`du`/Docker данным:
  containerd 15,751,098,368 B, Docker root 71,315,456 B, dedicated volume free
  38,554,636,288 B, staged Qwen/Ministral/image archive перечислены по байтам.
  После measured root transfer остаётся 9,601,830,912 B сверх 25% резерва;
  image pin set, rebuild peak, БД/WAL/backup не учтены — миграция не одобрена.
- Полный Windows E8 повтор на актуальном snapshot после marker race fix:
  805 passed, 33 skipped, 1 существующее предупреждение; JUnit сохранён в
  ignored `data/check-runs/a22n-e8-20261204-postmarker/`. VM/Docker не менялись.

## 1.0.999 — 2026-12-04, Europe/Moscow

- Повторно проверены на VM102 через QGA байты Qwen и Ministral: точные SHA-256
  и размеры совпали с models.lock.json; Hy-MT отсутствует в staging. Только
  read-only hashing, без inference/Docker/VM changes. README, agent.md и prompt
  дополнены evidence; A22-N image/runtime pins всё ещё неполны.
## 1.0.1000 — 2026-12-04, Europe/Moscow

- Создан `a22n_create_reconciliation.py` как artifact-only candidate для
  будущего create/read-back: exact lock/Compose/source pins, полный normalized
  service `effective_config`, container/network/volume inventory, labels,
  mounts и volume identity. Кандидат не собирает и не аутентифицирует Docker
  observation, не связан с executor и возвращает `authorization=false`.
- Закрыты review findings по volume alias ambiguity, strict JSON bools,
  exact label maps, `RecursionError`, полному service config и повторным source
  paths; independent security review не нашёл блокирующего дефекта в офлайн
  comparator. Suite 41 passed; integrated E8 846 passed / 33 skipped / 1 warning.
  VM/Docker не менялись; trusted observer/capture и execution gates остаются
  незакрытыми.

## 1.0.1002 — 2026-12-04, Europe/Moscow

- Повторно проверен staged A22-N archive на VM102 через read-only QGA. SHA и
  размер совпали с lock, но значения image lock являются OCI/Docker
  manifest/index digests, а runner использует их как Docker config image IDs.
  У всех пяти записей `RepoTags=null`. Из архива read-only разрешены mappings:
  `0d93fb…→cadebe…`, `b420bf…→1703a3…`, `fa7f10…→4c844a…`,
  `f6bb90…→628108…→83b97e…` и `8a1fc2…→e2a9c7…→97ce89…`.
  До загрузки/использования нужно исправить mapping и verifier на полный
  service-to-config mapping. Архив не
  загружался, VM и Docker не менялись. Полный local `scripts/check.py` остаётся
  активным на 67%; кода не меняли и тесты не перезапускали.

## 1.0.1001 — 2026-12-04, Europe/Moscow

- E8 README скорректирован: предыдущая формулировка о планируемом исправлении
  marker pathname race заменена на точное описание уже проверенного исправления.
  Runtime/VM/Docker не затрагивались.
## 1.0.1008 — 2026-12-04, Europe/Moscow

- Синхронизированы действующий промпт, `agent.md` и §10.1 ТЗ с E8 результатом
  856 passed / 33 skipped и read-only проверкой закреплённого OCI-архива на
  VM102. Явно ограничено значение доказательства: целостность байтов и mapping
  не подтверждают provenance, Docker load или запуск. VM/Docker не менялись.

- Добавлен свежий read-only Inspur/VM102 snapshot: фактические ресурсы,
  OOM/PSI, свободное место и расхождение результата `pveversion` с ранее
  сообщённой версией. Перенос Docker/containerd не одобрен.

- Обязательный root `python scripts/check.py` завершился с кодом 0: 8,470
  passed / 216 skipped / 0 failed/errors; report
  `data/check-runs/20261204T024123Z-95936647/report.json`. Skips по
  PostgreSQL и Linux/POSIX не закрывают соответствующие runtime-приёмки.


\r\n
## 1.3.573 — 2026-12-04, Europe/Moscow

- Проведён actual local Compose CLI config/replay test на двух раздельных temporary synthetic projects с совпавшими output hashes и owner-internal/NEWS-external policy. Записаны standalone binary SHA/version и spec/render hashes в E8 README и TECHNICAL_SPEC; agent.md указывает, что доказательство candidate-only.
- Проверки: focused pair — 51 passed; actual `version --short`/`config --format json` на Compose 5.5.1, без Docker daemon; receipt не executable. Полный `scripts/check.py` ещё не выполнен. Настоящие owner/NEWS production inputs, trusted network receipts и A22-N runtime не приняты.

## 1.3.593 — 2026-12-05, Europe/Moscow

- Сверен A22-N fixture Compose provenance: исправлен stale hash, добавлен regression, сохраняющий точное соответствие текущим ordered Compose sources. Документация отделяет исторические generated snapshot hashes от source files.
- Проверки: `test_news_full_merge_inventory.py` — 9 passed; полный `scripts/check.py` дал 8,470 passed / 216 skipped / 0 failed, но его финальный diff gate поймал лишнюю пустую строку EOF в CHANGELOG. Исправление проверено `git diff --check`. Отчёт `data/check-runs/20261204T211541Z-c6ebfc8c/report.json`; PostgreSQL gate не запускался. A22-N остаётся incomplete; Docker daemon, VM и внешние отправки не использовались.

## 1.3.594 — 2026-12-05, Europe/Moscow

- Добавлена проверяемая E8 sealed-memfd Compose input probe и receipt на VM102. Обновлены TECHNICAL_SPEC до 1.0.17 и IMPLEMENTATION_PROMPT до 1.0.23; уточнены доказанные и не доказанные границы create-only handoff.

- Проверки: probe unit tests — 4 passed; pinned Compose 5.5.1 на VM102 успешно обработал только `version/config`, контейнеров до/после 0, временные файлы удалены. Полный `scripts/check.py` выполняется до завершения. Production/A22-N acceptance не заявлена.

## 1.3.595 — 2026-12-05, Europe/Moscow

- На отдельном томе VM113 подготовлены NEWS RU в `paused`, 11 исходных Compose-файлов и пакет Postiz 2.26.0 из `676fd5a` для агента 0.15.28. В инструкции NEWS RU сведены результаты R24, E3, D12 и границы прежних тестов.
- Проверка: прочитан и провалидирован профиль, SHA-256 артефактов совпали, штатный builder `--check` подтвердил 12/2/7 pins. Upstream Docker-образ отсутствует, у builder только тестовый loopback, внешний маршрут отсутствует. Новый стек не запускался. Прежний общий `scripts/check.py` для memfd завершился неполным отчётом из-за заполнения C:.

## 1.3.596 — 2026-12-05, Europe/Moscow

- Подготовлены origin `https://postiz-news.vm113.home.arpa`, локальный сертификат, выключенный RSS Банка России с условиями использования и декларация разрешённого API моделей. Postiz builder получил отдельный режим для HTTPS кандидата с закреплённым OCI контекстом. Версия агента 0.15.28.
- Проверка: 27 тестов сборщика и `git diff --check`; OpenSSL подтвердил SAN и явное доверие к staged-сертификату. Импорт upstream 2.26.0 подтверждён по config ID, привод VM113 снова пуст. HTTPS сборка приняла локальный образ после отказа драйвера на `oci-layout://`. Общий `scripts/check.py` завершился ошибкой installed-wheel после сборки wheel. Сетевой маршрут и сквозной HTTPS runtime остаются открытыми.

## 1.3.597 — 2026-12-05, Europe/Moscow

- Для E9 подготовлен и доставлен TLS overlay NEWS RU на VM113. Отдельно проверены Compose merge с E1 и синтаксис Nginx. При проверке профиля на VM113 состояние `paused`, активных источников и адресатов нет, контейнеров нового проекта нет, NIC отсутствует.
- Независимое ревью разделило пригодность кандидата для изолированной проверки и открытые условия E9: неизменяемый источник BuildKit, фактический HTTPS/UI/API, ограниченная сеть, A22-N, подтверждённый restore и единоличное владение каналами. Реальных отправок не было.
- Сборка HTTPS кандидата завершилась, Docker ID `3ba50ecdd449`. Отдельный TLS 1.3 handshake с подтверждённым именем на образе и три регрессионных теста overlay прошли. Контейнер проверки удалён.

## 1.3.598 — 2026-12-05, Europe/Moscow

- Добавлено доказательство по файловым слоям HTTPS кандидата NEWS RU на VM113: 13 из 29 совпали с упорядоченным списком базовых `diff_ids`. Проверены исходный OCI config и оба точных Docker image ID. Привязка манифеста и конфигурации BuildKit остаётся открытой.

## 1.3.599 — 2026-12-05, Europe/Moscow

- Изолированная репетиция источника по digest на VM113 сверила SHA-256 ответа loopback реестра. BuildKit отказал на загрузке метаданных, поскольку ожидал HTTPS. Точный журнал указан в инструкции VM113. Новый образ из репетиции не получен.

## 1.3.600 — 2026-12-05, Europe/Moscow

- На VM113 проверена сборка в кеш с точным `FROM` по digest через HTTPS loopback реестр. SHA-256 исходного манифеста совпал, журнал `news-ru-vm113-digest-rehearsal-https-r2`, временное доверие отозвано. Полная сборка NEWS RU и запуск Compose остаются открытыми.

## 1.3.601 — 2026-12-05, Europe/Moscow

- На VM113 запущена полная сборка Postiz 2.26.0 с неизменяемой ссылкой на базовый образ через HTTPS loopback. Журнал подтвердил разрешение digest и начало сборки. 27 тестов сборщика и `git diff --check` прошли. Работающий Compose и доставки этой проверкой ещё не подтверждены.

## 1.3.602 — 2026-12-05, Europe/Moscow

- Добавлены проверки аргументов сборки Postiz по digest: недопустимые порты и прежний тег отклоняются. 27 тестов сборщика прошли. На VM113 подтверждён активный процесс сборки с закреплённым источником. Готовый образ и Compose пока не подтверждены.

## 1.3.603 — 2026-12-05, Europe/Moscow

- На VM113 проверен Compose render для отдельной плоскости управления, настройки роли и NEWS RU 0.15.28 на паузе. Файлы закреплены SHA-256, рендер не публикует порты, роль доступна через профиль provision. Проверка не создаёт ресурсов и не подтверждает работающий HTTPS стек.

## 1.3.604 — 2026-12-05, Europe/Moscow

- На VM113 созданы отдельные файлы учётных данных PostgreSQL для плоскости управления NEWS RU с правами 0600. Рендер с отдельным Compose project и частной сетью принят. База и контейнеры пока не запущены.

## 1.3.605 — 2026-12-05, Europe/Moscow

- На VM113 запущено `news-ru-vm113-control-after-build`, которое ждёт успешной сборки Postiz по digest перед инициализацией частной сети и БД управления NEWS RU. Проверены состояние задания и предварительный рендер. Готовность БД и схемы пока не подтверждены.

## 1.3.606 — 2026-12-05, Europe/Moscow

- На VM113 подготовлены три раздельных файла подключения для API, сборщика и метрик NEWS RU; права 0600. Рендер явного профиля provision прошёл с реальными путями. Подключение и права в PostgreSQL ещё не проверены.

## 1.3.607 — 2026-12-05, Europe/Moscow

- Запущено задание `news-ru-vm113-roles-after-control`. Оно дожидается успешной инициализации отдельной плоскости управления, сверяет health PostgreSQL и владельца сети и только затем запускает одноразовую настройку ролей. Активность задания подтверждена; реальное подключение ролей ещё не подтверждено.

## 1.3.608 — 2026-12-05, Europe/Moscow

- На VM113 проверен выделенный том, созданы пять каталогов данных NEWS RU, отдельные PostgreSQL DSN, пароль и ключ внутреннего API с правами 0600. Значения не выводились. Настройка владельца Postiz и запуск экземпляра остаются открытыми.

## 1.3.609 — 2026-12-05, Europe/Moscow

- Полная сборка Postiz 2.26.0 от неизменяемого HTTPS источника на VM113 завершилась (Docker ID `a070a814172d`). БД управления повторно запущена с явно выбранной частной подсетью после исчерпания автоматического пула. Проверены отсутствие пересечений, пустой том проекта и точный ранее созданный контейнер проверки образа. Главный HTTPS стек и E9 ещё не подтверждены.

## 1.3.610 — 2026-12-05, Europe/Moscow

- PostgreSQL отдельного NEWS RU healthy. Обнаружен старый набор модулей в образе с пакетом 0.15.28: журнал подтвердил схему v3, CLI не содержит migrators v3→v5, настройка ролей упала на отсутствующей таблице. На VM113 запущена пересборка ролей из `676fd5a` с проверенным исходным архивом. Миграции и повтор настройки ролей ещё предстоят.

## 1.3.611 — 2026-12-05, Europe/Moscow

- На VM113 отдельная плоскость управления NEWS RU обновлена до схемы v5 через штатный образ `11a18a2b3270`. Архив v3 создан и читается pg_restore -l; восстановление не проверено. Три роли API, сбора и метрик подтверждены SQL как обычные логины без административных прав. HTTPS приложение ещё не запущено.

## 1.3.612 — 2026-12-05, Europe/Moscow

- В `news-ru-vm113-control-restore-v3` прошла проверка восстановления архива через pg_restore в одинарной транзакции. Временный PostgreSQL был без сети и с tmpfs, затем удалён. SQL подтвердил v3 в копии и v5 в действующей БД. Это проверка БД управления, остальные данные NEWS RU не включены.

## 1.3.613 — 2026-12-05, Europe/Moscow

- На VM113 запущен только отдельный прикладной PostgreSQL NEWS RU с фиксированным свободным IPAM. Проверены частная сеть, отсутствие опубликованных портов и единичный контейнер проекта. Health ещё в проверке. API, регистрация владельца и Postiz остаются открытыми.

## 1.3.614 — 2026-12-05, Europe/Moscow

- Прикладной PostgreSQL NEWS RU на VM113 healthy; одноразовый `editorial-db-init` завершился с `EDITORIAL_INSTANCE_DATABASE_READY`. Настройки без целей и источников переданы с проверкой SHA-256. Первичный отказ на отсутствующей точке вложенного mount исправлен созданием каталогов; API и Postiz ещё не развернуты.

## 1.3.615 — 2026-12-05, Europe/Moscow

- На VM113 запущен отдельный PostgreSQL Postiz NEWS RU в новой внутренней сети `198.19.250.48/28`. Сверены отсутствие пересечений, выделенные тома и Compose config. Схема Postiz, HTTPS runtime и отправки остаются неподтверждёнными.

## 1.3.616 — 2026-12-05, Europe/Moscow

- На VM113 исходно пустая отдельная БД Postiz NEWS RU успешно синхронизирована Prisma из образа `a070a814172d`. PostgreSQL показал 88 таблиц. Команда останавливается при непустой схеме; не переданы флаги принудительного сброса. HTTPS runtime и привязка владельца остаются открытыми.

## 1.3.617 — 2026-12-05, Europe/Moscow

- В отдельной сети Postiz NEWS RU запущены Redis и Elasticsearch из закреплённых образов. Temporal создан и ждёт здорового Elasticsearch. Рендер проверен; общий health и первый запуск HTTPS не подтверждены.

## 1.3.618 — 2026-12-05, Europe/Moscow

- Запущено задание `news-ru-vm113-postiz-app`: ожидает готовности Temporal, затем проверяет приватную сеть, ресурсы, свободный loopback-порт, точный ID и HTTPS endpoint Postiz. PostgreSQL, Redis и Elasticsearch уже healthy. Владельцы, профиль API и отправки не активировались.

## 1.3.619 — 2026-12-05, Europe/Moscow

- На VM113 Postiz и все четыре зависимости healthy. По внутренней сети проверены TLS и HTTP 200 для `/auth` и `/api/auth/can-register`, HTTP 401 для `/api/user/self` без сессии. Порт host loopback:443 не ответил на раннюю проверку. Профиль API, вход владельца и внешние контуры остаются открытыми.

## 1.3.620 — 2026-12-05, Europe/Moscow

- На VM113 временный `news-ru-vm113-https-loopback.socket` принимает HTTPS только на 127.0.0.1:443 и передаёт его в частную сеть после проверки контейнера. TLS и ответы 200/200/401 подтверждены. Вход владельца и профильный API ещё не проверены.

## 1.3.621 — 2026-12-05, Europe/Moscow

- Подтверждена нативная регистрация первого синтетического владельца Postiz на VM113, вход и read-back аккаунта через HTTPS. Проверены флаги сессии и закрытие регистрации после первого владельца; значения секретов не выводились. API NEWS RU и E9 ещё не подтверждены.

## 1.3.622 — 2026-12-05, Europe/Moscow

- В БД Postiz подтверждены единственный активный владелец SUPERADMIN и отсутствие интеграций. API NEWS RU запущен с точной связкой владельца и организации; `NEWS_RU_PROFILE_API_READY` подтверждён внутренним HTTP. BFF, редакционная нагрузка и E9 ещё не проверены.

## 1.3.623 — 2026-12-05, Europe/Moscow

- Проверен сквозной HTTPS BFF на VM113: анонимный GET 401, владельцу 404 до создания, PUT 200, GET 200 с точным paused конфигом `sha256:e276a209ef679154d99c539443732e53106fb0ea6e65a0f2a017ba508d0ffe45`. Профиль без источников и адресатов. Внешняя доставка и A22-N не проверены.

## 1.3.624 — 2026-12-05, Europe/Moscow

- На VM113 подтверждено восстановление отдельного PostgreSQL Postiz из архива `830115a5e723fdd40e87767bf4f3304a8bbdd48ba58ff217366692af7781ad37` в одноразовом контейнере без сети. Сверены 88 таблиц, один тестовый пользователь, ноль интеграций и публикаций. Копии остальных служб не входили в эту проверку.

## 1.3.625 — 2026-12-05, Europe/Moscow

- Проверены границы чтения NEWS RU через HTTPS на VM113: чужой Origin 403, запрос другого профиля 404, чтение своей точной ревизии 200. Ревизия по-прежнему paused, источники и адресаты пусты. Это проверка маршрутов чтения, не приёмка всех профилей.

## 1.3.626 — 2026-12-05, Europe/Moscow

- На VM113 HTTPS BFF сохранил выключенную RSS-ленту Банка России через проверку текущей ревизии. Read-back `sha256:dd6f677974825daa37a9fa52a2eaa81e07f14e1e075ff8ce1f84d38b3cf144f8`: paused, ноль активных источников и целей. Сверен SHA-256 условий использования. Сбор, нагрузочная приёмка и отправки не запускались.

## 1.3.627 — 2026-12-05, Europe/Moscow

- Отдельные логины API, сборщика и метрик проверены на VM113 с собственными файлами DSN, подключёнными только на чтение. Результат: три успешных подключения, ожидаемая привязка экземпляра, отсутствие DML по таблице экземпляров и CREATE у метрик. Лента остаётся выключенной, тест не запускает сборщик.

## 1.3.628 — 2026-12-05, Europe/Moscow

- На VM113 проверен живой read-only вызов штатного `run_cycle` NEWS RU из образа 0.15.28. Результат paused, HTTP и подключение к NEWS БД не запрошены, число poll leases осталось нулевым. Это проверка паузы, не активного сбора или A22-N.

## 1.3.629 — 2026-12-05, Europe/Moscow

- В 12:22:52 МСК на PVE прошёл штатный NTP preflight по источнику 10.20.30.143. Временная скобка host→QGA→host показала отставание VM113 на 53,10–53,85 с; ширина скобки 743,884 мс. NIC отсутствует, настройки времени не изменены. Допуск A22-N по времени VM ещё не доказан.

## 1.3.630 — 2026-12-05, Europe/Moscow

- На VM113 сверены mountpoint и UUID: Docker на `/srv/editorial-containers` (8:16), стандартный путь containerd на корневой ФС (8:1), NEWS RU на `/srv/max-postiz-e1` (8:32). Фактический корень containerd отдельно не подтверждён конфигурацией демона. Текущий A22-N helper требует UUID тестового VM102 и единый том Docker/containerd. Эти данные недостаточны для допуска VM113; миграция и запуск окна не выполнялись.

## 1.3.631 — 2026-12-05, Europe/Moscow

- Проверен штатный `containerd_storage_sample()` на VM113. Он отказал с `CAPACITY_CONTAINERD_CONFIG_UNPINNED` при disk config и отсутствии `--root` у демона. `containerd config dump` сейчас показывает стандартный путь. Рабочая привязка процесса и запуск A22-N остаются открытыми.

## 1.3.632 — 2026-12-05, Europe/Moscow

- На VM113 открытый дескриптор процесса containerd и inode файла указали на активную Bolt DB в `/var/lib/containerd`, устройство 8:1, корневая ext4. Это подтверждает раздельное размещение метаданных containerd и данных Docker, но не заменяет проверку всех путей и политику томов A22-N. VM112 остановлена.

## 1.3.633 — 2026-12-05, Europe/Moscow

- Подтверждено изолированное восстановление актуальной БД управления NEWS RU v5: SHA-256 архива `595c9a7dbfa5f47cfed215a0d9c5d1dd36ae0a2bd03cc5bc33093d846bb13626`, совпала paused-ревизия `dd6f67797482…`, leases нет. Копия восстановлена с `--no-acl`, поэтому полное восстановление ролей и прав ещё не подтверждено.

## 1.3.634 — 2026-12-05, Europe/Moscow

- На VM113 повторно проверено восстановление архива v5 с ACL в изолированном PostgreSQL. Три роли созданы как NOLOGIN без исходных секретов. При проверке от имени каждой роли читается только свой экземпляр, у метрик нет DML по instances и CREATE. Копия удалена; восстановление глобальных секретов в этой проверке не выполнялось.

## 1.3.635 — 2026-12-05, Europe/Moscow

- Восстановление прикладной БД NEWS RU на VM113 завершилось. SHA-256 архива `64584aeb05ee94a9254e39f9514d176d5e35f50ec5e1cad533a51284e745f76c`; миграция 0010, 40 таблиц, хеш колонок совпал. Временный PostgreSQL без сети удалён; файлы и межсервисная согласованность не проверялись.

## 1.3.636 — 2026-12-05, Europe/Moscow

- Инструкция NEWS RU актуализирована по состоянию VM113: восемь работающих контейнеров, семь Docker health checks и ранее проверенный HTTP health API, HTTPS только на loopback, профиль paused. Отдельно отражены доказательства трёх восстановлений и непроверенная единая точка. VM109 работает, VM112 остановлена.

## 1.3.637 — 2026-12-05, Europe/Moscow

- Восстановлен архив PostgreSQL Temporal NEWS RU на VM113, SHA-256 `521c985d398edd1742367add9eb853ef9a25620ac277f8a08ce7db8749a327f4`. Схема 1.17, 37 таблиц и 2 namespace совпали с исходником. Индекс Elasticsearch visibility green, 2 документа; снимок и восстановление индекса в эту проверку не входят.

## 1.3.638 — 2026-12-05, Europe/Moscow

- Переиспользован E3 overlay репозитория Elasticsearch для NEWS RU. Проверен точный существующий том индекса и сохранена карта полей до пересоздания только Elasticsearch. Задание `news-ru-vm113-visibility-snapshot` активно; результат снимка и восстановления пока не подтверждены.

## 1.3.639 — 2026-12-05, Europe/Moscow

- Снимок `paused_visibility` для `temporal_visibility_v1_dev` завершился без ошибок шардов. Временный Elasticsearch восстановил снимок из read-only репозитория, mapping и хеш двух документов совпали. Временный узел удалён; отдельно не проверялась согласованность с общей точкой PostgreSQL и uploads.

## 1.3.640 — 2026-12-05, Europe/Moscow

- Сверена точная привязка working Postiz uploads, архив `84ff92691f909a05b224e1c56abb4864f01b4f8e3c854e4bb4c7baf1d3f6d652` распакован изолированно. До и после в томе ноль файлов; это не подтверждает восстановление непустого архива или общей точки всего стека.

## 1.3.641 — 2026-12-05, Europe/Moscow

- NEWS RU 0.15.28 TLS overlay переведён на локальное имя Postiz с хешем проверенного image ID в теге. В runbook описана сверка точного ID и HTTPS origin. Сохранены `pull_policy: never`, loopback и read-only TLS mounts. Три целевых теста, рендер Compose с синтетическим alias и `git diff --check` прошли. VM не менялась.
- В решении E9 зафиксировано состояние VM113 в 12:35 МСК: восемь контейнеров, HTTPS 307 на loopback с проверкой сертификата, OOM kill 0, гостевые часы отстают примерно на 54 секунды. До переключения открыты A22-N, постоянный HTTPS, ограниченный доступ к источнику и моделям, общая точка восстановления, сверка точных каналов и журналов отправок.

## 1.3.642 — 2026-12-05, Europe/Moscow

- Добавлен режим QGA для read-only проверки времени VM113 на PVE. 13 тестов и Ruff прошли. На PVE выбран NTP 10.20.30.143, живой тест с диагностическим порогом 30 с вернул смещение от −53,915 до −53,340 с. На VM113 подтверждены разные тома Docker, containerd и NEWS. A22-N не запущен, системные часы и тома не менялись.

## 1.3.643 — 2026-12-05, Europe/Moscow

- Восстановлена реализация a22n_compose_fd_probe.py. Она проверяет SHA standalone Compose, передаёт синтетический YAML через запечатанный Linux memfd и выполняет config без обращения к Docker API. Четыре теста, Ruff и проверка закреплённого CLI 5.5.1 в WSL прошли. Исторический отчёт VM102 относится к прежнему исходнику. Штатный бинарник VM113 отличается, права на создание контейнеров и A22-N не подтверждены.

## 1.3.644 — 2026-12-05, Europe/Moscow

- Восстановленный probe прошёл на целевой VM113 с точным SHA Compose 5.5.1. Сверены запечатывание memfd, один синтетический сервис и SHA результата. Список ID всех 287 контейнеров не изменился. Квитанция за 12:42:44 МСК сохранена в игнорируемом каталоге. Проверка не подтверждает привязку daemon/socket, рендер рабочего стека или готовность A22-N.

## 1.3.645 — 2026-12-05, Europe/Moscow

- Для NEWS RU на VM113 сохранена закрытая Compose/runtime квитанция. Два рендера JSON совпали; 8 из 8 контейнеров совпали по ID образа, набору сетей и явным монтированиям. Записаны фактические ID сетей. Дополнительные монтирования, порты и рабочий A22-N манифест пока не сверены, VM и контейнеры не менялись.

## 1.3.646 — 2026-12-05, Europe/Moscow

- Сохранена закрытая квитанция runtime-границ NEWS RU на VM113. Проверены стабильная идентичность Unix socket во время GET, Docker data-root, четыре сети internal, отсутствие Docker publish и privileged, read-only привязки TLS и секретов. HTTPS слушает только loopback. Проверка не открывает create-only executor и не заменяет A22-N.

## 1.3.647 — 2026-12-05, Europe/Moscow

- Подтверждена передача Unix socket в Compose через O_PATH и /proc/self/fd на синтетическом WSL стенде с намеренной заменой пути. Закреплённый Compose 5.5.1 выполнил только HEAD /_ping и GET списка контейнеров на исходном сокете. Связанный подписанный handoff Compose и Docker для create не реализован.

## 1.3.648 — 2026-12-05, Europe/Moscow

- Закреплённый Compose 5.5.1 на VM113 выполнил ps на пустом синтетическом проекте с двумя дескрипторами: запечатанным входом и O_PATH для /run/docker.sock. В WSL замена пути сокета не перенаправила запросы. Прошли 15 тестов и Ruff. Квитанция в data/check-runs/a22n-compose-fd-probe-20261205/receipt-vm113-joint.json. Подписанный запуск create и приёмка A22-N остаются закрытыми.

## 1.3.649 — 2026-12-05, Europe/Moscow

- Для совместного probe A22-N добавлены ограниченный GET /info и проверяемые daemon ID, device/inode и peer PID/UID/GID. VM113 подтвердила соответствие предыдущей квитанции в 12:50:11 МСК. 17 целевых тестов и Ruff прошли, сохранён receipt-vm113-daemon-identity.json. Историческая схема подписи VM102 сохранена, A22-N не запущен.

## 1.3.650 — 2026-12-05, Europe/Moscow

- Введён формат a22n-vm113-runtime-binding-v1 для подписи загрузки VM113, Docker daemon, socket и хешей Compose и CLI. Probe возвращает boot ID. Верификатор повторно использует доверенный ключ владельца и возвращает диагностический статус без полномочий create. 84 целевых теста и Ruff прошли, VM не менялась.

## 1.3.651 — 2026-12-05, Europe/Moscow

- Уточнено размещение A22-N на VM113 по живому замеру 12:53:14 МСК. Модель полного копирования на действующий том Docker оставляет 32 599 494 656 B до роста, что ниже ориентира 25% от этого тома. Ориентир не заменяет утверждённые пороги workload. VM109 работает, VM112 выключена, миграция не выполнялась.

## 1.3.652 — 2026-12-05, Europe/Moscow

- check_e3_redis_restore.sh получил ограниченный режим --vm113-news-paused с UUID тома, метками проекта и закреплённым образом. На VM113 восстановлены 16 пустых баз текущего NEWS RU и отдельно две непустые синтетические записи. Сверены инвентари, временные контейнеры удалены, локальные квитанции сохранены. Общий restore и A22-N ещё не приняты.

## 1.3.653 — 2026-12-05, Europe/Moscow

- На VM113 завершена непустая репетиция восстановления файлов Postiz с точным образом агента. Сверены SHA-256, байты и метаданные вложенного PNG, неизменность рабочего тома и ID контейнеров. 5 локальных тестов прошли, 1 Windows symlink skip. Сохранена закрытая квитанция, общий backup/restore ещё не принят.

## 1.3.654 — 2026-12-05, Europe/Moscow

- Снят общий логический checkpoint NEWS RU VM113 в 12:58:11–12:58:19 МСК под краткой паузой API/Postiz/Temporal. Сфотографированы четыре PostgreSQL БД и роли без паролей, Redis, два файловых архива и индекс Temporal. Зафиксированы SHA и размеры. Временный proxy восстановлен после systemd start-limit, внешние отправки не выполнялись. Совместное восстановление и внешний экземпляр архива не проверены.

## 1.3.655 — 2026-12-05, Europe/Moscow

- Общий checkpoint VM113 за 12:58 восстановлен по SHA десяти файлов и точному UUID snapshot. Подтверждены 15/40/88/37 таблиц, точная ревизия NEWS RU, 0 target bindings, 0 интеграций и постов, 16 Redis БД, восстановление файлов и двух документов Elasticsearch. Временные контейнеры удалены. Сохранены две закрытые квитанции. Сквозной запуск восстановленного приложения и внешняя копия ещё не приняты.

## 1.3.656 — 2026-12-05, Europe/Moscow

- Внешняя копия общего снимка VM113 защищена DPAPI CurrentUser на диске D. Подтверждены SHA 10 файлов checkpoint, 14 файлов репозитория и точный snapshot UUID после расшифровки в памяти. Зависимость от ключей Windows остаётся. Сквозной запуск восстановленного приложения и переносимый архив ещё открыты.

## 1.3.657 — 2026-12-05, Europe/Moscow

- На VM113 прошёл профильный API readback с восстановленным checkpoint: две отдельные БД, новые пароли ролей, явная внутренняя подсеть, ноль опубликованных портов. Исправлен alias прикладной БД в тестовой копии: штатная проверка отклоняет DSN с именем, отличным от postgres. Временные ресурсы удалены, действующие ID сохранены. HTTPS/Postiz на восстановленной копии остаётся открытым.

## 1.3.658 — 2026-12-05, Europe/Moscow

- Подтверждён запуск изолированного Postiz 2.26.0 и API 0.15.28 на восстановленных данных одного checkpoint. HTTPS/auth/BFF дали 200/200/200, анонимное чтение 401. Точная паузная ревизия сохранена. Открыто исправление E8 регрессии старых обращений к image lock v1; A22-N и E9 ещё не пройдены.

## 1.3.659 — 2026-12-05, Europe/Moscow

- Устранены обращения планировщика A22-N к устаревшему полю images. Проверяются точные OCI target descriptor IDs и локальные aliases, включая llama-router. Config digest остаётся доказательством целостности архива. E8: 929 тестов прошли, 33 пропущены из-за POSIX/Windows и отсутствующих выделенных PostgreSQL или service fixtures. Квитанция news-ru-current-e8-tests-lock-v2.xml. A22-N и create не запускались.

## 1.3.660 — 2026-12-05, Europe/Moscow

- VM113 проверена по двум пространствам Docker ID. Классический overlay2 не разрешает ни одного из пяти target descriptor IDs VM102, PostgreSQL найден по config ID. Четыре других образа отсутствуют по config ID. Полные Qwen и Ministral проверены SHA локально на VM113. Требуется отдельная привязка образов к целевому daemon; A22-N не запущен.

## 1.3.661 — 2026-12-05, Europe/Moscow

- Сохранена квитанция диагностики передачи R24. SHA исходника совпал, но поток до VM113 остался неполным. Inspur eno1 согласовал 10 Мбит/с, PVE VM113 — 1 Гбит/с; причина режима Inspur не установлена. Повторный LAN-перенос ограничен по скорости. VM112 выключена, VM109 работает.

## 1.3.662 — 2026-12-05, Europe/Moscow

- Добавлен a22n_vm113_image_readback.py с отдельной проверкой overlay2, data-root, архива R24, config IDs и ordered RootFS diff IDs. V2 lock VM102 сохранён. 27 тестов и Ruff прошли. На VM113 продолжался медленный LAN-перенос, сверка всех образов не выполнялась и полномочий create не выдано.

## 1.3.663 — 2026-12-05, Europe/Moscow

- Получен свежий образ сборщика NEWS RU для VM113 из 27 исходных файлов с Dockerfile. Зафиксированы base ID, image ID, SHA исходников и совпадение всех 26 файлов в контейнере. Сетевой опрос и A22-N не запускались. Квитанция news-ru-vm113-poll-worker-build.json.

## 1.3.664 — 2026-12-05, Europe/Moscow

- На живом синтетическом RSS обнаружен и исправлен отсутствующий модуль news_ru_language.py в Dockerfile poll worker. Пересобран точный образ VM113, SHA 27 файлов совпали. Рабочий entry point обработал две локальные HTTPS-ленты с выделенной poll-ролью и тестовым storage-admission, 4/4 входа подтверждены в PostgreSQL. 17 тестов и Ruff прошли. Модельное ревью, доставка и A22-N ещё открыты.

## 1.3.665 — 2026-12-05, Europe/Moscow

- Подготовлены локальные образы news-prepare, model-gateway и news-opencode-rpc на VM113 с проверенными базами 0.15.28 и OpenCode 2.0.17. Сверены SHA исходников и бинарника OpenCode, импорт модулей и неизменность текущих контейнеров. 19 тестов прошли, один POSIX skip. Квитанция news-ru-vm113-prepare-build.json. Модельный сценарий и A22-N ещё не запущены.

## 1.3.666 — 2026-12-05, Europe/Moscow

- Свежий model-gateway на VM113 проверен с локальным b12649 и закреплёнными GGUF: свой токен 200, чужой 401, MADLAD alias 422, оба разрешённых CPU inference 200. Зафиксированы SHA ответов и отсутствие OOM. Прогон закрывает только модельный шлюз, а не OpenCode и A22-N.

## 1.3.667 — 2026-12-05, Europe/Moscow

- Для VM113 исправлены режим выполнения OpenCode 2.0.17 и настройка service_dns, пересчитаны актуальные SHA A22-N. Локально 27 целевых тестов прошли, один POSIX skip. На VM113 восемь контейнеров NEWS RU, HTTPS на loopback HTTP 307 при проверке сертификата, TLS-ключ 0600. E9 разрешён владельцем, переключение ожидает отдельной приёмки A22-N и точных целей, текста и времени первого выпуска. Обновлён ранбук. Реальных отправок не было.

## 1.3.668 — 2026-12-05, Europe/Moscow

- На VM113 закреплённый бинарник выводит opencode v2.0.17. Уточнена строгая проверка этого формата и обновлены SHA активного A22-N манифеста. Изолированная Docker-сборка прошла, проверены версия агента 0.15.28, запуск OpenCode от UID 10001 и SHA четырёх файлов. Список контейнеров совпал до и после. 24 целевых теста прошли, один POSIX skip. RPC-запросы и отправки не выполнялись.

## 1.3.669 — 2026-12-05, Europe/Moscow

- На VM113 OpenCode RPC 2.0.17 запущен в одноразовой внутренней Docker-сети на точном образе 0.15.28. /api/info вернул 401 без credentials, 200 с временной локальной учётной записью и точную версию 2.0.17. Опубликованных портов нет, контейнер и сеть удалены, предыдущие контейнеры сохранены. Квитанция news-ru-vm113-rpc-auth.json. Модельный запрос и отправка не запускались.

## 1.3.670 — 2026-12-05, Europe/Moscow

- На VM113 штатный OpenCode session вернул 503 Model unavailable до обращения к шлюзу. В отдельной синтетической копии тот же закреплённый конфиг в каталоге сессии позволил Qwen и Ministral независимо подтвердить русский язык, обе квитанции opencode-completed-generation-v1. Временный диагностический способ требует замены на приватную конфигурацию sidecar, недоступную рабочему процессу подготовки. Три внутренние сети, ноль опубликованных портов, OOM без прироста, существующие контейнеры сохранены. Черновик и доставка не проверялись.

## 1.3.671 — 2026-12-05, Europe/Moscow

- Для OpenCode RPC добавлен приватный tmpfs каталога сессий в sidecar. Проверенный конфиг провайдера публикуется там с режимом 0600, обработчик видит только том доступа RPC. Обновлены активные SHA и рендер Compose. E8: 935 passed / 33 skipped, Ruff и diff-check прошли. На VM113 собран образ 0.15.28, SHA четырёх файлов совпали. Изолированный повтор завершился без квитанции генерации; требуется извлечь причину завершения клиента. Ресурсы теста очищены, существующие контейнеры сохранены, OOM без прироста, отправок нет.

## 1.3.672 — 2026-12-05, Europe/Moscow

- На VM113 два отдельных синтетических прогона подтвердили определение русского языка через штатный RPC с приватным tmpfs: Qwen 117,88 с и Ministral 108,46 с, обе квитанции opencode-completed-generation-v1. В контейнере подготовки файл конфига отсутствует. Шлюз принял свой токен и отклонил соседний токен и MADLAD alias. Ноль опубликованных портов, OOM без прироста, существующие контейнеры сохранены. Черновик, сквозной RSS цикл и доставка остаются открытыми.

## 1.3.673 — 2026-12-05, Europe/Moscow

- На VM113 закреплённый Qwen через OpenCode RPC сформировал русский синтетический черновик (HTTP 200, SHA ответа 281463c6…). Локальный сборщик квитанции остановился из-за неверного ключа model. После исправления сборщика точный сохранённый черновик передан Ministral без повторного вызова Qwen. Независимое ревью завершилось httpx.ReadTimeout после 360 с, вердикта нет, запрос не повторён. Тестовые ресурсы удалены, OOM без прироста, отправок нет. Полный scripts/check.py на более раннем снимке прошёл: 8470 passed / 216 skipped.

## 1.3.674 — 2026-12-05, Europe/Moscow

- На VM113 отдельный контроль Ministral с новым точным черновиком дошёл до CPU-обработки 95% промпта (1536 токенов за 176,4 с по журналу router). OpenCode затем вернул HTTP 503 ECONNRESET, SHA ответа 5baf1d16…. Какой компонент закрыл соединение, пока не установлено. Вердикта нет, запрос не повторён. Три внутренние сети, OOM без прироста, тестовые ресурсы удалены, отправок нет. Квитанция news-ru-vm113-private-independent-review.json.

## 1.3.675 — 2026-12-05, Europe/Moscow

- На VM113 OpenCode RPC и штатный шлюз приняли завершённый SSE-ответ от синтетического upstream после 330,32 с без событий при немедленных HTTP-заголовках. Клиент получил валидную квитанцию за 331,54 с. Проверка исключает универсальный 300-секундный предел для открытого SSE после заголовков. Причина сброса реального Ministral пока не определена. Проверка трёх внутренних сетей, отсутствие опубликованных портов, неизменность существующих контейнеров и счётчика OOM подтверждены. Реальная модель и отправка в этом тесте не вызывались.

## 1.3.676 — 2026-12-05, Europe/Moscow

- На VM113 синтетический upstream удержал HTTP-заголовки 330,32 с. OpenCode через штатный шлюз получил завершающее событие и вернул проверяемую квитанцию за 330,88 с. Проверка вместе с прогоном открытого потока исключает универсальный 300-секундный предел для проверенного пути. Сбой Ministral остаётся открытым, фактического inference и отправок в этом прогоне нет. Временные ресурсы удалены, OOM без прироста. Квитанция news-ru-vm113-delayed-headers.json.

## 1.3.677 — 2026-12-05, Europe/Moscow

- На VM113 Ministral напрямую через штатный шлюз вернул HTTP 200 и завершённый SSE для нового синтетического контроля: заголовки 21,91 с, первое событие 236,72 с, итог 245,35 с, verified=true и issues=[]. Промпт 1764 токена, декодирование 18 токенов. Cgroup зарегистрировал 902 события достижения лимита 7 GiB, oom/oom_kill=0. OpenCode в этом прогоне не участвовал, поэтому причина сброса штатного ревью ещё не доказана. Тестовые ресурсы удалены, отправок нет. Квитанция news-ru-vm113-ministral-direct.json.

## 1.3.678 — 2026-12-05, Europe/Moscow

- Новый синтетический контроль Ministral через OpenCode на VM113 при лимите модели 8 GiB завершился HTTP 503 ECONNRESET через 352,43 с. Контейнер работал, cgroup max/oom/oom_kill=0. Журнал подтвердил генерацию как минимум 250 токенов после prefill, при прямом контроле ранее было 18 токенов. Повышение лимита не устранило сброс, исход сохранён без повтора, временные ресурсы удалены. 55 целевых тестов прошли, один POSIX skip. Отправок нет. Квитанция news-ru-vm113-private-review-8g.json.

## 1.3.679 — 2026-12-05, Europe/Moscow

- На VM113 штатный NewsModelEditor через OpenCode и шлюз отправил синтетическому upstream запрос ревью: модель qwen25-coder-7b, response_format=json_object, max_tokens=4096, temperature=0, stream=true. Запрос содержал системное сообщение 1552 и пользовательское 4262 символа. Синтетический ответ прошёл чтение квитанции и привязку к точному черновику. Реальная модель и отправка не запускались. Квитанция news-ru-vm113-review-wire.json.

## 1.3.680 — 2026-12-05, Europe/Moscow

- Шлюз NEWS закрепляет для JSON-ответов Ministral две схемы: определение языка или независимый вердикт, с лимитом 512 токенов. Схемы клиента отклоняются. 50 целевых тестов и Ruff прошли, полный scripts/check.py запущен. На VM113 новый образ 0.15.28 с b12649 вернул проверяемый отказ за 241,89 с (50 выходных токенов); исход привязан к точному черновику без claims и сохранён. Положительное ревью и языковая ветвь на обновлённом шлюзе ещё требуют живой проверки. OOM=0, временные ресурсы очищены, отправок нет. Квитанция news-ru-vm113-review-schema.json.

## 1.3.681 — 2026-12-05, Europe/Moscow

- На VM113 обе ветви структурированного ответа Ministral проверены через OpenCode и обновлённый шлюз. Определение языка вернуло RU_CONFIRMED (38 токенов). Ревью завершилось штатной квитанцией за 233,86 с (72 токена) с отказом, включая предположение о дубле и недостаточную уверенность. Исходный вердикт сохранён, повторов и отправок нет. Временный контур удалён, OOM=0. Квитанция news-ru-vm113-review-schema-two-branches.json.

## 1.3.682 — 2026-12-05, Europe/Moscow

- Для NEWS RU 0.15.28 упакован отдельный промпт независимой проверки фактов, без передачи модели проверки истории, темы, прав или отправки. Сохранены точный контекст, формат журнала и привязка кандидата. Активный inventory закрепляет SHA промпта, Dockerfile и шлюза. 79 целевых тестов прошли, один пропуск из-за недоступного изолированного PostgreSQL. На VM113 сверены 29 файлов образа. Ministral подтвердил точный черновик за 165,39 с и отклонил подмену бесплатного входа платным за 179,43 с. Две квитанции сохранены, OOM=0, временные ресурсы удалены, отправок нет. Сквозной RSS цикл остаётся открытым.

## 1.3.683 — 2026-12-05, Europe/Moscow

- Предпусковая сверка VM113 для NEWS RU подтвердила 5 точных локальных image ID. Штатный R24 runner закрыт: доступно 7549720 КиБ при минимуме 8703181 КиБ, Docker/containerd/NEWS на разных устройствах, архив отсутствует, часы отстают на 52,131–55,166 с. Обновлён ранбук, сохранена read-only квитанция. Контейнеры не создавались, рабочий стек и публикации не затронуты.

## 1.3.684 — 2026-12-05, Europe/Moscow

- На VM113 перенесён префикс архива R24 из локального частичного файла: 300154880 B, SHA-256 префикса совпал с D:. Остаток 140147584 B не получен из-за SFTP timeout на Inspur. Прямой маршрут, явный Wi-Fi, чтение по 1024 B и SSH jump до VM102 проверены. Архив остаётся частичным, Docker не импортировал его. Квитанция news-ru-vm113-r24-prefix-stage.json. Сетевые настройки и рабочие контейнеры не менялись.

## 1.3.685 — 2026-12-05, Europe/Moscow

- На VM113 под агентом 0.15.28 прошёл точный E8 NEWS archive preflight на отдельном PostgreSQL. Связанные, устаревшие и конфликтующие ссылки удержали исходник, повреждённый архив отклонён, исходное содержимое сохранилось. Независимый C05 copy/read-back на двух разных tmpfs совпал по SHA-256, устройства различались. Временный PostgreSQL и сеть удалены. Постоянные диски и физическое освобождение места этим тестом не проверялись. Квитанция news-ru-vm113-retention-real-mount.json.

## 1.3.686 — 2026-12-05, Europe/Moscow

- На VM113 под агентом 0.15.28 прошли 24 проверки на двух одноразовых PostgreSQL. 14 подтверждают дедуп, атомарность, миграции NEWS v7–v10, durable unknown, лидерство и защиту архива. 10 подтверждают forced RLS, запрет доступа к соседнему профилю, ограничения poll и metrics, CAS и паузу с блокировкой новых leases. Использованы отдельные внутренние сети, контейнеры тестов удалены. Квитанции news-ru-vm113-news-pg-scopes.json и news-ru-vm113-profile-roles.json. Полный PostgreSQL gate и отправки не выполнялись.

## 1.3.687 — 2026-12-05, Europe/Moscow

- На VM113 прошли два штатных теста Hub 0.15.28 с синтетическими inbox MAX и Telegram. Позитивный маршрут на SQLite подтвердил по одной доставке и отклонение неверного SHA и повтора. Отдельный A19 на PostgreSQL 16.15 через Unix socket подтвердил восстановление двух checkpoint, неизменность snapshot SHA и состояний pending/unknown, сохранение пауз и ноль повторных эффектов после restore. Оба контейнера работали без сетевых интерфейсов Docker, временные ресурсы удалены. Эта проверка использует подготовленную фикстуру и не закрывает сквозной RSS цикл или A22-N. Квитанция news-ru-vm113-synthetic-dispatch.json.

## 1.3.688 — 2026-12-05, Europe/Moscow

- Подготовлен локальный снимок-кандидат 2b0f30d585ad из 38 правок отдельного worktree без изменения HEAD и индекса основной ветки. Штатный source_bundle 0.15.28 проверил 2729 файлов локально и после доставки на VM113. SHA-256 архива b4b2111eb10776e8f9f76ad2c572f7b16d64c399c89bfec7bfd513d88ade42f9. После краткого таймаута QGA повторное read-only чтение прошло. Архив не распаковывался, запуск не разрешён, публикации не было.

## 1.3.689 — 2026-12-05, Europe/Moscow

- На VM113 проверенный снимок 2b0f30d585ad распакован в отдельный каталог. Закреплённый Linux Compose 5.5.1 дважды отрендерил 18 сервисов без опубликованных портов и с совпадающим нормализованным SHA 36865e80… из квитанции Windows. Read-only рендер не получил Docker socket. Проверка provenance выявила три расхождения: editorial.controller.ts отличается только окончаниями строк, pyproject.toml и requirements-dev.lock содержательно отличаются в закреплённом исходном архиве и текущей Windows-копии. Сохранены квитанции; результат не закрывает A22-N и запуск не выполнялся.

## 1.3.690 — 2026-12-05, Europe/Moscow

- Для офлайн-рендера VM113 закреплены точные SHA исходного 0.15.28 ZIP, Linux Compose 5.5.1 и трёх отличающихся файлов. Содержательные различия pyproject.toml и requirements-dev.lock ограничены PyYAML 6.0.3 для проверки Windows; Postiz-контроллер отличается окончаниями строк. Windows-квитанция сохранена. 10 тестов инвентаризации прошли; на VM113 новая проверка всех входов прошла, два рендера 18 сервисов совпали с SHA 36865e80…, опубликованных портов нет. Сервисы из манифеста не создавались. Квитанция news-ru-vm113-source-compose-provenance.json.

## 1.3.691 — 2026-12-05, Europe/Moscow

- На действующем HTTPS-экземпляре VM113 Postiz 2.26.0 проверены TLS с явным доверием, /profiles и BFF 200, анонимный 401, чужой Origin 403, Secure/HttpOnly/SameSite. Ревизия NEWS RU dd6f6779… совпала. Профиль и сбор paused, настроена одна выключенная лента, целей и привязок ноль, перевод none. Проверка HTTP через loopback, внешний вход и браузерный сценарий в этом прогоне не выполнялись. Квитанция news-ru-vm113-production-https-readback.json. Отправок нет.

## 1.3.692 — 2026-12-05, Europe/Moscow

- Chrome на VM113 вошёл в Postiz, но панель профиля не открылась: у действующего контейнера отсутствуют EDITORIAL_INSTANCE_ID и EDITORIAL_INSTANCE_PROFILE, HTTPS HTML показывает сообщение о ненастроенном экземпляре. Оба значения добавлены в VM113 HTTPS overlay, 3 теста прошли. На восстановленной копии Postiz 2.26.0 с новыми переменными HTTPS, вход и BFF 200, точная ревизия paused. В HTML появился ID экземпляра и исчезло сообщение об отсутствии конфигурации. Чтение конфигурации после гидратации браузером ещё не подтверждено. Временная копия удалена, действующий Postiz не перезапускался, отправок нет.

## 1.3.693 — 2026-12-05, Europe/Moscow

- Chrome 155 на изолированной копии Postiz 2.26.0 с двумя переменными профиля прочитал конфигурацию NEWS RU и подтвердил её совпадение с BFF при повторном чтении. Ревизия, пауза, выключенная лента и ноль целей сохранены, ошибок страницы ноль. Сетевой фильтр заблокировал два внешних запроса и один фоновый POST. Clone удалён. Отдельный Compose config для текущего VM113 показал ровно две ожидаемые переменные при неизменных остальных настройках. Действующий контейнер не заменялся, отправок нет.

## 1.3.694 — 2026-12-05, Europe/Moscow

- На VM113 применён слой postiz-profile-env.yaml. Точный образ Postiz 2.26.0 сохранён, заменён только контейнер Postiz, прочие ID совпали. SHA checkpoint проверен, откат подготовлен. Chrome 155 сверил UI и BFF на точной ревизии до и после подтверждённой навигации. Профиль и сбор paused, целей нет, ошибок страницы ноль. Квитанции apply и production-chrome-readback сохранены; внешних отправок нет.

## 1.3.695 — 2026-12-05, Europe/Moscow

- Зафиксирована повторная read-only проверка E9 на VM113: HTTPS слушает только loopback, маршрутов к моделям и NTP нет, MemAvailable 7 070 380 КиБ, OOM 0. Конфигурация VM113 не менялась, A22-N и переключение остаются открыты.

## 1.3.696 — 2026-12-05, Europe/Moscow

- Проверена возможность горячего увеличения памяти VM113 по активной конфигурации и установленному модулю Proxmox. 15 ГиБ остаются в pending с изменением boot, свободного swap на хосте нет. В регламенте уточнены порядок сверки при новом запуске, доказательство TLS по SPKI и статус восстановления компонентов. Конфигурация и контейнеры не менялись.

## 1.3.697 — 2026-12-05, Europe/Moscow

- На VM113 сверены точные образы и Compose-хеши восьми работающих и двух успешно завершённых одноразовых сервисов NEWS RU 0.15.28. Зафиксированы четыре внутренние сети, RAM, swap, OOM, байты и inode каждого тома. A22-N остаётся закрытым, конфигурация VM не менялась.

## 1.3.698 — 2026-12-05, Europe/Moscow

- HTTPS overlay NEWS RU на 0.15.28 передаёт точный локальный image ID Postiz 2.26.0 вместо тега. Три целевых теста прошли. На VM113 Compose 5.6.0 сохранил фактический ID и отклонил пустой pin в режиме config. Стек не пересоздавался, A22-N и E9 открыты.

## 1.3.699 — 2026-12-05, Europe/Moscow

- На VM113 журнал BuildKit связал закреплённый базовый манифест Postiz 2.26.0 с точным ID работающего образа. Сверены все 13 базовых слоёв и выходной ID. Изменений VM и публикаций не было. A22-N и E9 открыты.

## 1.3.700 — 2026-12-05, Europe/Moscow

- Проверен TLS действующего Postiz на VM113: права и тип файлов, read-only mounts, SHA Nginx, соответствие сертификата ключу и сертификат loopback. Проверка не изменяла VM. Внешнее доверие и E9 остаются открыты.

## 1.3.701 — 2026-12-05, Europe/Moscow

- Сборщик Postiz 2.26.0 для NEWS RU 0.15.28 требует loopback-реестр с закреплённым digest и больше не передаёт BuildKit изменяемый тег. Отказ без порта проверен до обращения к Docker. Все 27 тестов адаптера прошли. Новая сборка и пересоздание контейнеров не выполнялись.

## 1.3.702 — 2026-12-05, Europe/Moscow

- Сверены квитанции восстановления VM113 по единому SHA манифеста и повторно проверен хеш зашифрованной копии. Полный Windows-прогон 0.15.28 на предыдущем снимке завершён: 8470 passed, 216 skipped, без PostgreSQL. Полная репетиция отката и E9 открыты.

## 1.3.703 — 2026-12-05, Europe/Moscow

- На VM113 проверен штатный OpenPGP round trip синтетического архива: раздельные связки, точное совпадение байтов, отказ при неверном SHA без выходного файла. Временные ресурсы удалены. Боевой архив не менялся, E9 открыт.

## 1.3.704 — 2026-12-05, Europe/Moscow

- Разово синхронизировано время VM113 через QGA от Proxmox, использующего NTP OMV. Два контрольных замера уложились в 0,72 с с учётом задержки. Сеть и контейнеры не менялись. На Inspur прекращены дальнейшие тесты по поручению владельца; отчёт VM101 сохранён, PostgreSQL-прогон не дошёл до тестов из-за отсутствия Node.js в окружении запуска.

## 1.3.705 — 2026-12-05, Europe/Moscow

- VM113 запущена с 15 ГиБ, сохранён порядок boot. Включены закрытый мост, ограниченные relay и постоянный OMV NTP; проверены RSS, модели, основные MAX и запрет прямых маршрутов. Telegram и static.max.ru недоступны на upstream. Docker восстановился после задержки I/O. У постоянного HTTPS-прокси добавлено ожидание Docker, TLS ответил 307. Рабочие цели не подключались, отправок не было.

## 1.3.706 — 2026-12-05, Europe/Moscow

- Исправлена упаковка адаптера Finance 0.15.28: копируются storage_admission и storage_governance, на сборке проверяются импорты Finance и API. На VM113 собран исправленный образ и прошёл изолированный Finance/PostgreSQL/Chromium сценарий с отзывом прав и нулём внешних запросов. Локально 30 тестов прошли и один пропущен без отдельного PostgreSQL. Боевой экземпляр не менялся.

## 1.3.707 — 2026-12-05, Europe/Moscow

- Актуализированы действующие SHA-256 образа API и файлов NEWS collector, исторические записи сохранены. Повторная целевая проверка E3 и RSS/C05 на коротком Windows basetemp: 21 passed. Документирован штатный импорт фикстур. Повторный полный Windows-прогон каталога платформы: 2578 passed, 105 skipped, 1 warning; Linux/PG и развёрнутая приёмка этим прогоном не закрыты.

## 1.3.708 — 2026-12-05, Europe/Moscow

- На отдельном томе VM113 создан gzip-архив семи образов кандидата A22-N. Проверены 326 blob, семь config ID и SHA архива, квитанция сохранена. Запуск нагрузки не выполнялся. Первый partial отделён от проверенного архива.

## 1.3.709 — 2026-12-05, Europe/Moscow

- Проверен Docker-граф семи образов VM113. Исходный OCI-индекс содержал одну роль, поэтому отдельно собран OCI layout всех семи образов из 326 проверенных blob. Повторное чтение индекса сверило config ID, порядок слоёв и размеры. Исходный архив сохранён, допуск A22-N не выдавался.

## 1.3.710 — 2026-12-05, Europe/Moscow

- На VM113 дважды отрендерен синтетический Compose-кандидат с 18 сервисами и 12 точными локальными image ID. Модель воспроизводима, build и опубликованных портов нет. Список контейнеров не менялся. Раздельные проекты и подписанное разрешение A22-N ещё открыты.

## 1.3.711 — 2026-12-05, Europe/Moscow

- На VM113 собран и считан OCI layout всех 12 образов для 18 сервисов. Раздельные Compose-рендеры control и NEWS совпали при повторе, найден блок из 11 непересекающихся подсетей. Сети и контейнеры не создавались, подписанное разрешение A22-N ещё отсутствует.

## 1.3.712 — 2026-12-05, Europe/Moscow

- Добавлена проверка подписанной привязки VM113 v2 с обязательными SHA обоих Compose, CLI, OCI, фактической сети и томов. Проверены отказы при подмене каждого дополнительного файла. 85 тестов авторизации и исполнителя прошли. Считаны три фактических тома VM113. Контейнеры и сети не создавались.

## 1.3.713 — 2026-12-05, Europe/Moscow

- Для Finance на базе 0.15.28 добавлен локальный адаптер XML Банка России в finance-fact-batch-v2. Политика остаётся выключенной. На публичном XML сформированы три исторических факта, без записи в БД. 55 тестов Finance и Ruff прошли, образ ingest после изменения не собирался.

## 1.3.714 — 2026-12-05, Europe/Moscow

- На VM113 собран Finance ingest 0.15.28. Публичный XML Банка России импортирован штатным путём в одноразовую PostgreSQL: три исторических факта, один пакет, повтор без дублей, reader без INSERT. Отдельная внутренняя сеть и БД удалены. Боевые конфигурации не менялись.

## 1.3.715 — 2026-12-05, Europe/Moscow

- Finance 0.15.28 распознаёт одинаковый XML CBR с разными временами наблюдения как дубликат, проверяя точную неизменность содержимого и доказательств. VM113: повторный захват дал три duplicate с сохранённой первой записью, временная БД удалена. 64 теста прошли, один пропуск без локальных DSN. Обновлённый API прошёл отдельный E6 PostgreSQL/Chromium сценарий без внешних запросов. Источник не включён.

## 1.3.716 — 2026-12-05, Europe/Moscow

- Проверены точные Compose owner/NEWS в sealed memfd и Docker Unix socket на VM113 в режиме ps. Совпали boot ID, daemon ID и socket device/inode до и после, контейнеры не менялись. 96 тестов A22-N прошли. Исполнитель создания и 72-часовой прогон ещё закрыты.

## 1.3.717 — 2026-12-05, Europe/Moscow

- Проверка A22-N запускает Compose из запечатанного исполняемого memfd и сверяет SHA-256 копии после запечатывания. VM113: изменение исходного файла после запечатывания не изменило выполняемые байты, два проекта (3 и 15 сервисов) прошли read-only Compose ps, список контейнеров совпал до и после. Windows: 96 тестов прошли, Linux-only проверка выполнена отдельно в госте. Создание контейнеров и 72-часовой прогон не запускались.

## 1.3.718 — 2026-12-05, Europe/Moscow

- Проверка A22-N на VM113 принимает подписанную привязку v2 для NEWS: сравнивает байты запечатанных дескрипторов Compose и CLI, идентичность удерживаемого сокета и связанные артефакты до read-only запуска Compose. 99 целевых тестов прошли, один Linux-only тест пропущен на Windows. Подписанная проверка на VM113 ещё не выполнена, создание контейнеров закрыто.

## 1.3.719 — 2026-12-05, Europe/Moscow

- VM113, 18:26 МСК: после увеличения RAM запас над порогом штатного A22-N fixture составил 3 017 467 КиБ. OOM=0, PSI memory avg10=0, NTP синхронизирован. В 81 сети Docker пересечений с кандидатным диапазоном не обнаружено. Доверенный owner pin на VM113 отсутствует. Проверка только на чтение, запуск A22-N не выполнялся.

## 1.3.720 — 2026-12-05, Europe/Moscow

- VM113: 32 синтетических Linux-теста D10–D12 прошли с проверенным wheel 0.15.28. Проверены ротация и восстановление после прерываний, измерение томов и компонентов. Временное окружение удалено. Docker/PostgreSQL-приёмка и физическое освобождение тома остаются отдельными проверками.

## 1.3.721 — 2026-12-05, Europe/Moscow

- VM113: штатный D10 collector на 0.15.28 измерил две синтетические БД одного временного PostgreSQL-кластера. Проверены размеры таблиц вместе с индексом и TOAST без повторного счёта, одна выборка WAL на кластер, отказ записи для observer и отказ при неверном ID кластера. Временные контейнеры удалены, общий цикл retention остаётся открытым.

## 1.3.722 — 2026-12-05, Europe/Moscow

- VM113: на отдельном PostgreSQL с WAL tmpfs 96 МиБ штатный коллектор и D11 dry-run policy дали ready при WAL 16 МиБ, warning при 32 МиБ и blocked при 48 МиБ. Сбор и отправка заблокированы в отчёте при свободных 48 МиБ, до ENOSPC. Контейнеры удалены. Реакция работающих обработчиков этим тестом не проверялась.

## 1.3.723 — 2026-12-05, Europe/Moscow

- Добавлена регрессия NEWS poll worker со штатным D11 evaluator: при низком запасе нет durable lease и HTTP-запроса, после восстановления мощности ручная пауза сохраняется, а активный источник снова проходит до lease. Изолированный тест использует синтетический профиль. 184 целевых теста прошли, два пропуска из-за недоступных symlink в Windows. Живой poll worker не менялся.

## 1.3.724 — 2026-12-05, Europe/Moscow

- Дополнение reuse manifest закрепляет актуальную регрессию NEWS D11 и проверку источников E4, исторические SHA сохранены. Повторный локальный набор платформы E0–E8 на 0.15.28: 2602 прошли, 106 пропущены из-за ограничений Windows/POSIX и отсутствия отдельных PostgreSQL DSN и runtime fixtures, один warning. Отчёт data/check-runs/platform-e0-e8-20261205T183620. VM и внешние сервисы не менялись.

## 1.3.725 — 2026-12-05, Europe/Moscow

- VM113: повторён штатный C05 archive/restore fixture на 0.15.28, с раздельными временными каталогами на устройствах 8:32 и 8:0. После аварийного выхода до seal повтор сохранил одну ревизию, восстановление подтвердило ID, размер и SHA, испорченная копия отклонена. Исходник остался доступен, purge не вызывался; долговременная архивная эксплуатация и полный цикл retention остаются открыты.

## 1.3.726 — 2026-12-05, Europe/Moscow

- VM113: штатная Compose-роль C05 staging reclaim на 0.15.28 прошла три синтетических цикла на отдельном тестовом каталоге. В каждом удалены 32 фрагмента, освобождены 8 392 704 байта и 33 inode. Повтор удалил ноль, итоговый объект и квитанция сохранены. Сеть выключена, рабочие данные и C05 purge не затрагивались.

## 1.3.727 — 2026-12-05, Europe/Moscow

- Проверка связей NEWS перед retention отклоняет результат, если PostgreSQL применяет RLS к чтению, даже если счётчики равны нулю. Изолированный PostgreSQL на VM113 подтвердил видимую ссылку до и после RLS и отказ при скрытой ссылке. 30 целевых тестов прошли, один локальный пропуск без DSN. Удаление исходных данных не выполнялось.

## 1.3.728 — 2026-12-05, Europe/Moscow

- VM113: полный модуль C05 archive/restore и NEWS preflight прошёл в 15 тестах с точным wheel 0.15.28 и отдельной PostgreSQL БД через Unix socket. Подтверждены точная, legacy и конфликтующая ссылки, изоляция чужого экземпляра и отказ при недоступном архиве. PostgreSQL без сети, тестовый контейнер и каталог удалены. C05 purge не выполнялся.

## 1.3.729 — 2026-12-05, Europe/Moscow

- Добавлен read-only сборщик VM113 для трёх раздельных устройств NEWS, Docker и containerd. Корень containerd проверяется по открытой базе метаданных активного процесса, UUID и присутствие полного PSI проверяются до выдачи пробы. Учтена нулевая системная строка CPU full, обновлён SHA общего helper. На VM113 проба 8:32, 8:0, 8:17 прошла. 86 локальных тестов прошли, пять Linux/POSIX-пропусков. Подключение на OMV и A22-N ещё открыты.

## 1.3.730 — 2026-12-05, Europe/Moscow

- Разовая внешняя проба OMV → Proxmox → QGA VM113 прошла в 18:50 МСК с проверкой ключей SSH и хешей обоих модулей. Маршрут enp6s0, QGA 868 мс, SSH/QGA 1221 мс. Прочитаны отдельные показатели NEWS, Docker и containerd. Действующий D12 и постоянные службы не изменены, окно A22-N не начато.

## 1.3.731 — 2026-12-05, Europe/Moscow

- Анализатор A22-N получил явный режим VM113: проверяет отдельные идентичности NEWS/Docker/containerd, полный PSI и отдельные минимумы байт и inode. Смена устройства и попытка прочитать новый формат старым режимом отклоняются. Реальная разовая проба OMV нормализуется, 82 локальных теста прошли, четыре Windows/POSIX-пропуска. Постоянное окно не запущено.

## 1.3.732 — 2026-12-05, Europe/Moscow

- Разовый OMV probe для VM113 записал две пробы журнала с чтением трёх файловых систем и проверки SHA модулей в госте. Анализатор подтвердил непрерывность 22,238 с и OOM=0. Пороговая оценка не выставлялась, 72-часовой прогон не запущен. 59 целевых тестов прошли, один Windows symlink skip. Службы и прежний D12 журнал не менялись.

## 1.3.733 — 2026-12-05, Europe/Moscow

- VM113: два независимых рендера в одинаковом временном корне дали побайтно одинаковые control (3 сервиса) и NEWS (15 сервисов). Оба прошли read-only Compose ps с закреплёнными CLI и сокетом. Сырые JSON и SHA сохранены локально. Это кандидат на проверку, пути fixture и сети для запуска не подготовлены, подпись не выпускалась.

## 1.3.734 — 2026-12-05, Europe/Moscow

- Кандидат VM113 A22-N: у 19 bind mounts явно отключено автоматическое создание каталогов. Подготовка отклоняет выход bind/secret путей за изолированный корень. Обновлённая пара прошла Compose ps на VM113, контейнеры не менялись. 36 локальных тестов прошли, шесть Windows/POSIX-пропусков. Фактическое содержимое тестовых томов ещё не подготовлено.

## 1.3.735 — 2026-12-05, Europe/Moscow

- VM113: подготовлены пять пустых каталогов записи NEWS A22-N (PostgreSQL, state, media, logs, hourly-articles) на закреплённом ext4 8:32. Проверены владельцы, режим 0700, отсутствие пересечения с существующими Docker mounts и сохранение inode при повторе. Контейнеры не менялись. Входы только для чтения, сети и запуск остаются открыты.

## 1.3.736 — 2026-12-05, Europe/Moscow

- Кандидат NEWS A22-N на VM113 использует Qwen и Ministral только через две точные read-only привязки llama-router. В госте пересчитаны SHA-256 и размеры обоих файлов по models.lock.json, подготовлены read-only входы router, sealed Compose ps прошёл. Веса не копировались, inference и контейнеры не запускались. 19 локальных тестов прошли, один Linux-only пропуск.

## 1.3.737 — 2026-12-05, Europe/Moscow

- VM113: в корне кандидата A22-N подготовлены восемь закрытых синтетических файлов для control, NEWS, внутреннего API и шлюза моделей. Проверены согласованность DSN, разные значения секретов, владельцы и режим 0400. Повтор сохранил файлы и inode. Сохранена квитанция только с метаданными, роли и базы не инициализировались.

## 1.3.738 — 2026-12-05, Europe/Moscow

- VM113: подготовлены policy шлюза, policy OpenCode и профиль двух моделей NEWS RU. Валидация выполнена закреплёнными образами gateway и OpenCode версии агента 0.15.28 без сети. Разрешены только Qwen и Ministral, инструменты OpenCode запрещены. Модели не вызывались, контейнеры проверки удалены.

## 1.3.739 — 2026-12-05, Europe/Moscow

- VM113: подготовлен paused-профиль NEWS RU с двумя синтетическими источниками, translation=none и без адресатов. Штатный генератор подтвердил 144 RSS-ответа для 72 часовых партий, зеркало и отрицательные языковые случаи присутствуют в данных. TLS-сертификат проверен для адреса fixture. RSS-сервис и профиль не активированы.

## 1.3.740 — 2026-12-05, Europe/Moscow

- VM113: штатный RSS handler на 0.15.28 в одноразовом контейнере с одним loopback проверен по HTTPS. За 72 моделированных часа 144 ответа HTTP 200 совпали с хешами, 144 условных запроса дали 304, четыре недопустимых маршрута — 404. Контейнер удалён, реальные источники и публикации не использованы.

## 1.3.741 — 2026-12-05, Europe/Moscow

- VM113: подготовлены шесть закрытых DSN для синтетических ролей NEWS. В отдельной PostgreSQL штатные provision/migrate из закреплённого 0.15.28 подготовили схему v10 и приняли повтор. Роль подготовки пишет claims без доступа к вставке наблюдений, роль метрик не пишет claims. Временная БД удалена, роли кандидата ещё не применены. Запись наблюдений отдельной ролью poll остаётся открытой.

## 1.3.742 — 2026-12-05, Europe/Moscow

- Добавлена одноразовая штатная команда provisioning для отдельной роли NEWS poll и включена в источник образа news-prepare. VM113: на временной PostgreSQL функция записала наблюдение, обновила курсор состояния до ревизии 2, отклонила три недопустимые операции и повторную выдачу роли. 17 локальных тестов прошли. Образ с новой командой и Compose-вызов ещё не собраны.

## 1.3.743 — 2026-12-05, Europe/Moscow

- VM113: пересобран NEWS Prepare на закреплённой базе 0.15.28. Команда инициализации роли сборщика прошла на временной PostgreSQL через закрытую Docker-сеть, вход созданной ролью подтверждён. Overlay подключает одноразовый шаг после схемы, исправляет привязки приватной БД/control и резервирует внутреннюю сеть RSS. Двойной рендер 16 сервисов/8 сетей совпал, кандидат не запущен.

## 1.3.744 — 2026-12-05, Europe/Moscow

- VM113: добавлена одноразовая инициализация логина подготовки до миграции, роль poll после миграции. Синтетическая PostgreSQL подтвердила порядок и раздельные права записи. Пересобран точный образ 0.15.28, SHA модуля сверён. Кандидат 17 сервисов побайтно воспроизводим. 37 локальных тестов прошли, один Windows symlink skip. Сервисы кандидата не запущены.

## 1.3.745 — 2026-12-05, Europe/Moscow

- VM113: подключён синтетический RSS overlay к внутренней сети кандидата и собран отдельный poll-образ на 0.15.28 с точным CA fixture. Штатный SafeHTTP получил две ленты, условия и два 304 в одноразовой внутренней сети без default route и published ports. Тестовые ресурсы удалены. Диагностический рендер не запускает A22-N.

## 1.3.746 — 2026-12-05, Europe/Moscow

- VM113: штатный NEWS poll worker 0.15.28 прочитал обе синтетические RSS и сохранил наблюдения и четыре raw-квитанции. Немедленный повтор вернул not_due для обеих лент, счётчики наблюдений совпали. Внутренний RSS IP вынесен за диапазон динамического IPAM. Временная сеть и БД удалены, отправок не было.

## 1.3.747 — 2026-12-05, Europe/Moscow

- VM113: штатный poll и read-only preview NEWS RU на 0.15.28 подтвердили один пригодный русский материал, зеркало привязано к тому же событию с решением duplicate. Три отрицательных записи отклонены по разным языковым причинам. Сохранились четыре raw-квитанции, модели и отправки не вызывались. Временная БД и сеть удалены.

## 1.3.748 — 2026-12-05, Europe/Moscow

- Кандидат VM113 A22-N закрепляет контекст llama-router 6144 вместо незаполненного значения. Попытка запуска отдельной модельной проверки через QGA истекла до получения PID. Повторный read-only осмотр не нашёл контейнеров или сети этой проверки, боевой Postiz healthy, доверенный owner pin отсутствует. Inference этим запуском не подтверждён.

## 1.3.749 — 2026-12-05, Europe/Moscow

- Зафиксирована частичная проверка пункта 1 на VM113 в инструкции NEWS RU: 11 RSS-записей прочитаны штатным сборщиком из действующего контейнера. Каталог моделей доступен через временный ограниченный маршрут, генерация общего API недоступна. Локальная генерация изменила дату, ответ независимой проверки завершился по лимиту токенов.
- Проверены сохранённые квитанции и `git diff --check`. Штатная модельная цепочка остаётся открытой. Отправок и перевода не было.

## 1.3.750 — 2026-12-05, Europe/Moscow

- Уточнена граница модельной диагностики VM113: штатное NEWS RU ревью использует `verified` и `issues`, а OpenCode задаёт до 4096 токенов. Прямая проба с 48 токенами не проверяла эту цепочку.
- Проверены модельный адаптер, native OpenCode и RPC: 58 passed, 1 POSIX skip на Windows. Прямой вызов с промптом штатного ревью запущен на новом синтетическом примере, отправки закрыты.

## 1.3.751 — 2026-12-05, Europe/Moscow

- Промпт NEWS RU направляет Ministral к полному `materials[0].text` для сверки фактов и отдельно определяет время публикации. В прямой синтетической пробе предыдущего промпта на VM113 получен полный ошибочный отказ по дате и количеству.
- Проверены 38 локальных тестов и `git diff --check`. Обновлённый промпт ещё не проверен на модели, временные ресурсы пробы удалены.

## 1.3.752 — 2026-12-05, Europe/Moscow

- На VM113 прямая проба Qwen и Ministral через изолированный модельный шлюз завершилась успешной проверкой нового синтетического примера. Временные ресурсы удалены. Постоянный маршрут и A22-N остаются открыты.
- Локальные тесты A22-N: 493 passed, 17 Windows skips. Проверен `git diff --check`.

## 1.3.753 — 2026-12-05, Europe/Moscow

- VM113: собран кандидат NEWS Prepare 0.15.28 из текущего Dockerfile. Из контейнера без сети прочитан и сверен хеш промпта. Боевая конфигурация осталась на паузе.
- Проверен `git diff --check`. Запуск через OpenCode и A22-N ещё не приняты.

## 1.3.754 — 2026-12-05, Europe/Moscow

- Проверены RPC-образ OpenCode на VM113 и синхронизация часов гостя. OpenCode 2.0.17 и три файла обвязки совпали с закреплёнными исходниками.
- Зафиксирован отказ текущего A22-N execution gate и отсутствие pin владельца. Проверен `git diff --check`. Синтетический runner и отправки не запускались.

## 1.3.755 — 2026-12-05, Europe/Moscow

- Кандидат NEWS RU на VM113 дважды отрендерен с актуальным образом worker. Подтверждены 18 сервисов и ноль опубликованных портов. Проверены реальные устройства и запас места по трём разделам.
- Проверен `git diff --check`. Это конфигурационная проверка одно-проектного стенда. Сервисы и сети не создавались.

## 1.3.756 — 2026-12-05, Europe/Moscow

- Раздельный тестовый Compose с новым NEWS worker 0.15.28 дважды воспроизведён на VM113. Общая сеть управления объявлена внутренней у владельца и внешней у NEWS. Опубликованных портов нет, пересечений планируемых подсетей с действующими маршрутами и подсетями Docker не найдено.
- Проверен `git diff --check`. Фактический ID будущей сети ещё не получен.

## 1.3.757 — 2026-12-05, Europe/Moscow

- Канонический манифест A22-N фиксирует текущие хеши NEWS Dockerfile и промпта. Проверка исторического пакета VM113 требует отдельные точные хеши этих двух файлов.
- 41 целевой тест прошёл. Включена проверка отказа при подмене промпта исторического пакета. Контейнеры не запускались.

## 1.3.758 — 2026-12-05, Europe/Moscow

- Новый образ NEWS 0.15.28 проверен в раздельном рендере с login init и poll role init. Оба инициализатора подключены только к приватной сети БД. Подтверждена последовательность от создания логина до запуска сборщика.
- Проверен `git diff --check`. Граф воспроизводится без опубликованных портов. Приёмка выполнения остаётся открытой.

## 1.3.759 — 2026-12-05, Europe/Moscow

- Повторены штатные команды инициализации PostgreSQL с новым образом NEWS Prepare на VM113. Схема v10 и изоляция прав подтверждены. Квитанция в `data/check-runs/news-ru-vm113-current-worker-role-receipt.json`.
- Одноразовые ресурсы удалены. Проверен `git diff --check`. Проверка не открывает допуск к A22-N.

## 1.3.760 — 2026-12-05, Europe/Moscow

- Закреплённые образы NEWS worker и OpenCode RPC на VM113 прошли проверку связи по служебному DNS с обязательной аутентификацией. Квитанция в `data/check-runs/news-ru-vm113-opencode-wire-receipt.json`.
- Проверен `git diff --check`. Одноразовые ресурсы удалены. Inference через OpenCode и A22-N ещё не приняты.

## 1.3.761 — 2026-12-05, Europe/Moscow

- Сквозная модельная проба через отдельный OpenCode RPC на VM113 прошла. Qwen сохранил дату, 18 карт и ссылку. Ministral вернул verified=true без замечаний. Шлюз проверен перед запросом.
- Проверен `git diff --check`. Реальных отправок не было. RSS → очередь NEWS → синтетические адресаты в этой пробе не запускались.

## 1.3.762 — 2026-12-05, Europe/Moscow

- Устранена зависимость тестов read-back NEWS от порядка импорта соседних тестов. Целевой запуск дал 27 passed, три пропуска из-за отсутствующих тестовых сервисов и плагина.
- Проверен `git diff --check`. Сценарий доставки и VM113 не менялись.

## 1.3.763 — 2026-12-05, Europe/Moscow

- Сборщик NEWS выполняет запросы к зарегистрированным лентам и условиям без HTTP-переадресации. Сохранены штатное закрепление DNS и проверка TLS в SafeHTTP.
- Пройдено 34 целевых теста. Проверен `git diff --check`. Постоянный маршрут на VM113 ещё не подключён.

## 1.3.764 — 2026-12-05, Europe/Moscow

- NEWS poll worker с запретом переадресации пересобран на VM113 из базы 0.15.28. Контейнерная проверка подтвердила SHA-256 исходника и один запрос при HTTP 302.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-current-poll-build-receipt.json`. Боевой экземпляр не обновлялся.

## 1.3.765 — 2026-12-05, Europe/Moscow

- Добавлен опциональный доступ NEWS poll worker к разрешённым HTTPS URL по выделенному Unix-сокету с исходными Host и TLS SNI. Переадресации по-прежнему запрещены.
- Прошли 40 тестов runner, worker и контейнерной конфигурации. Проверен `git diff --check`. Реальная проверка TLS через сокет на VM113 остаётся открытой.

## 1.3.766 — 2026-12-05, Europe/Moscow

- VM113: контейнер без сетевого маршрута получил RSS и условия Банка России через Unix-сокет с исходной TLS-проверкой. Запрос постороннего пути отклонён. Временный сокет удалён.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-source-https-relay-live.json`. Боевой экземпляр не менялся.

## 1.3.767 — 2026-12-05, Europe/Moscow

- Закреплены systemd socket и service HTTPS-источника NEWS RU на VM113. Сокет активен и включён при старте. В одноразовом контейнере 0.15.28 проверены лента и условия через постоянный сокет.
- Проверен `git diff --check`. Квитанции в `data/check-runs/news-ru-vm113-source-socket-install.json` и `news-ru-vm113-source-socket-systemd-readback.json`.

## 1.3.768 — 2026-12-05, Europe/Moscow

- Собран и проверен NEWS poll worker 0.15.28 с постоянным HTTPS-сокетом VM113. 11 элементов RSS и страница условий прочитаны из закреплённого образа без подмены runner.
- Проверены повторяемый Compose, режимы монтирования и `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-source-socket-final-image.json`. Сквозная подготовка и отправки не выполнялись.

## 1.3.769 — 2026-12-05, Europe/Moscow

- Проверка VM113 на стороне внешнего наблюдателя использует тот же контракт раздельного хранения, что и анализатор окна. Некорректный PSI, повтор одного устройства и дубли ключей не засчитываются как успешная проба.
- 95 тестов прошли, 4 пропущены из-за ограничений Windows. Проверены сохранённая проба OMV и `git diff --check`. Новое 72-часовое окно не запускалось.

## 1.3.770 — 2026-12-05, Europe/Moscow

- Подтверждено совпадение политики источника Банка России с HTTPS-сокетом VM113 и фактическим ответом из актуального образа. Кандидат NEWS RU валиден, на паузе, лента выключена.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-cbr-profile-relay-closure.json`. VM112 осталась выключена.

## 1.3.771 — 2026-12-05, Europe/Moscow

- Финальные сборки NEWS poll и prepare 0.15.28 проверены на VM113 в синтетическом потоке RSS → записи → preview. Подтверждены дедупликация, языковой контроль и четыре raw-квитанции.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-final-poll-rss-db-status.json`. Модели и адресаты в этой пробе не запускались.

## 1.3.772 — 2026-12-05, Europe/Moscow

- В двухпроектном кандидате VM113 выделен секрет подготовки Hub. API и обработчик используют разные учётные данные. Для worker сохраняются отдельные БД управления, событий и Hub.
- 29 локальных тестов прошли, два теста PostgreSQL пропущены без DSN. Проверен `git diff --check`. Ранее сохранённый рендер не подтверждает это изменение.

## 1.3.773 — 2026-12-05, Europe/Moscow

- Роль подготовки Hub проверена на VM113 в синтетической БД. Получена ревизия 1, согласований и отправок ноль, четыре запрещённые записи отклонены.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-hub-role-current-status.json`. A22-N и боевой экземпляр не запускались.

## 1.3.774 — 2026-12-05, Europe/Moscow

- Подтверждена конфигурационная изоляция DSN Hub в двухпроектном Compose VM113 с 3 управляющими и 17 NEWS-сервисами. Рендер повторяем, опубликованных портов нет.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-a22n-current-hub-role-render.json`. Тестовый граф не запускался.

## 1.3.775 — 2026-12-05, Europe/Moscow

- Квитанция инициализатора NEWS использует текущую константу версии схемы вместо устаревшей цифры. Миграция и схема данных не менялись.
- Прошли 40 целевых тестов, один пропущен без PostgreSQL. Проверен `git diff --check`. На VM113 новый образ ещё не установлен.

## 1.3.776 — 2026-12-05, Europe/Moscow

- Исправленная квитанция NEWS Prepare проверена на VM113 через штатную команду и чтение schema_meta. Оба результата показали v10. Квитанция в `data/check-runs/news-ru-vm113-schema-v10-readback.json`.
- Проверен `git diff --check`. Временная БД удалена, новый образ ещё не включён в рабочий прогон.

## 1.3.777 — 2026-12-05, Europe/Moscow

- Проверены точный хеш ревизии, запрет повтора и независимый read-back двух синтетических адресатов на VM113. Квитанция в `data/check-runs/news-ru-vm113-hub-role-dispatch-status.json`.
- Проверен `git diff --check`. Это отдельная проверка доставки с тестовым редактором. Временная БД и сеть удалены, сквозной RSS → реальные модели → синтетические адресаты ещё не принят.

## 1.3.778 — 2026-12-05, Europe/Moscow

- На VM113 проверена связь RSS-наблюдения, SHA доказательства, версии профиля и уникального claim. Штатный обработчик после разрыва подключения блокирует неизвестный исход и повтор.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-claim-recovery-status.json`. Инфраструктурный сценарий не заменяет проверку успешной подготовки и доставки.

## 1.3.779 — 2026-12-05, Europe/Moscow

- На VM113 свежий RSS прошёл штатный worker и реальные модели до готовой ревизии в изолированном Hub. SHA-256 ревизии a80e6406ce48e87a9a997a1088064e41348739b853716c2b0bec83d9a569c746.
- Проверен `git diff --check`. Отправок не было. Сквозная доставка на локальные MAX и Telegram проверяется в новом примере, A22-N не запущен.

## 1.3.780 — 2026-12-05, Europe/Moscow

- Снята актуальная квитанция изоляции E3 на VM113 для NEWS, рецептов, финансов и тренд-медиа. Четыре пары API/PostgreSQL healthy и имеют раздельные сети хранения.
- Проверен `git diff --check`. Квитанция в `data/check-runs/news-ru-vm113-e3-current-network-isolation.json`. Изменений на VM нет.

## 1.3.781 — 2026-12-05, Europe/Moscow

- VM113 прошла синтетический сквозной NEWS RU цикл с реальными моделями до чтения обеих локальных доставок. SHA-256 ревизии f5ca47f7c17e2e4e99735a23a699280a386119b0552210a27041f485a6616420. Текст в обоих inbox имеет одинаковый хеш, попыток по одной, переводов ноль.
- Проверен `git diff --check`. 72-часовая приёмка и боевое переключение не выполнялись, VM112 выключена.

## 1.3.782 — 2026-12-05, Europe/Moscow

- В эксплуатационной документации уточнены границы одиночной пробы NEWS и подписанного запуска A22-N. Зафиксированы VM102-специфичные контракты create и наблюдателя и отдельная проверочная привязка VM113.
- 121 тест прошёл, три пропуска POSIX на Windows. Проверен `git diff --check`.

## 1.3.783 — 2026-12-05, Europe/Moscow

- Добавлен фиксированный VM113-режим внешнего наблюдателя с собственными SSH-пинами и проверкой трёх файловых систем. VM102 и VM113 не могут использовать чужие закрепления.
- 97 тестов прошли, четыре пропуска на Windows. Квитанция однократной QGA-пробы в `data/check-runs/news-ru-vm113-a22n-keyed-observer-guest-readback.json`. Проверен `git diff --check`. Запуск A22-N по-прежнему закрыт.

## 1.3.784 — 2026-12-05, Europe/Moscow

- VM113-наблюдатель закрепляет подтверждённый ключ хоста Proxmox. Квитанция в `data/check-runs/news-ru-vm113-observer-hostkey-readback.json`. Отдельный отпечаток ключа клиента ещё нужен.
- 38 тестов прошли, три пропуска Windows. Проверен `git diff --check`. Настройки SSH рабочих серверов не менялись.

## 1.3.785 — 2026-12-05, Europe/Moscow

- `verify_vm113_create_preflight` проверяет подписанный допуск VM113 v2 вместе с точной runtime-привязкой v2 и артефактами. Возвращает квитанцию без потребления допуска.
- 86 тестов прошли. Проверен `git diff --check`. VM102 v1 сохранён. Docker create и окно A22-N не запускались.

## 1.3.786 — 2026-12-05, Europe/Moscow

- Связана проверка допуска VM113 v2 с read-only проверкой Compose через неизменяемые дескрипторы. Квитанция VM113 `data/check-runs/news-ru-vm113-current-fd-ps-probe.json` подтверждает только ps.
- 101 тест прошёл, один пропущен на Windows. Проверен `git diff --check`. Реальная подпись и мутационный исполнитель ещё не подключены.

## 1.3.787 — 2026-12-05, Europe/Moscow

- Добавлена сверка 72-часового журнала NEWS RU с отдельно закреплённой сводкой наблюдения VM113. Проверка требует покрытия всего окна нагрузки и совпадения хеша тела публикации в синтетических MAX и Telegram.
- Проверка: 83 теста прошли, один пропущен из-за запрета создания симлинков на Windows. A22-N на VM113 не запускался.

## 1.3.788 — 2026-12-05, Europe/Moscow

- В инструкции E8 описана сверка закрытого журнала NEWS RU с независимой сводкой ресурсов VM113 и порядок запуска внешнего наблюдения.
- Read-only QGA подтвердил на VM113 15 345 532 КиБ MemTotal и отсутствие файла доверенных пинов A22-N. Контейнеры Postiz и профильной БД/API работают. Окно не запускалось, конфигурация VM не менялась.

## 1.3.789 — 2026-12-05, Europe/Moscow

- Выделена передача неизменяемого Compose-ввода через memfd для повторного использования исполнителем допуска VM113. На VM113 дочерний процесс прочитал точные байты, попытка записи была отклонена, дескриптор закрыт.
- 101 локальный тест прошёл, один Linux-only тест пропущен на Windows, ruff прошёл. Изменяющие команды Docker не выполнялись, A22-N не запускался.

## 1.3.790 — 2026-12-05, Europe/Moscow

- Выделено удержание inode Docker-сокета с проверкой идентичности демона до и после передачи. На VM113 дочерний процесс получил тот же inode, запрос /info прошёл, дескриптор закрыт.
- 15 целевых тестов прошли, один Linux-only тест пропущен на Windows, ruff прошёл. Изменяющие команды Docker не запускались.

## 1.3.791 — 2026-12-05, Europe/Moscow

- Предпусковой Docker Compose ps проверяет также остановленные контейнеры проекта. На VM113 read-only проба с закреплёнными Compose CLI, входом и Docker-сокетом вернула ps_only=pass.
- 15 целевых тестов прошли, один Linux-only тест пропущен на Windows, ruff прошёл. Подписанный запуск и отправки не выполнялись.

## 1.3.792 — 2026-12-05, Europe/Moscow

- Допуск VM113 v2 сверяет имя проекта, точный набор сервисов и ID образов в закреплённом Compose с подписанным списком. Тест с согласованными хешами и подменённым образом подтверждает отказ.
- 102 целевых теста прошли, один Linux-only тест пропущен на Windows, ruff прошёл. Вызов Docker create не выполнялся.

## 1.3.793 — 2026-12-05, Europe/Moscow

- Допуск VM113 v2 использует существующий одноразовый журнал SQLite и повторно проверяет подпись, срок и идентичность Docker под блокировкой записи. Тест подтвердил отказ при подмене inode между проверками и блокировку повтора после записи допуска.
- 87 целевых тестов и ruff прошли. Проверялся временный журнал, исполнитель Docker create на VM113 не запускался.

## 1.3.794 — 2026-12-05, Europe/Moscow

- Добавлен исполнитель VM113 v2: после проверки допуска и его одноразовой записи передаёт Compose CLI, конфигурацию и Docker-сокет через удерживаемые дескрипторы для одного create. Пустой список исполняемых планов сохраняется. Исход команды требует независимой сверки.
- 90 целевых тестов и ruff прошли. Порядок проверен с подставным runner, живой Docker create не выполнялся.

## 1.3.795 — 2026-12-05, Europe/Moscow

- Сверка результата create VM113 v2 требует совпадения VM, загрузки, Docker-демона, сокета и peer credentials с ожидаемой подписанной привязкой. Прежний формат наблюдения сохранён. Обновлена инструкция VM113.
- 61 целевой тест и ruff прошли. Тесты используют синтетические наблюдения; реальный post-create сбор на VM113 ещё не выполнялся.

## 1.3.796 — 2026-12-05, Europe/Moscow

- Добавлен read-only Docker inventory по точной метке Compose с включением остановленных контейнеров. Исполнитель VM113 проверяет пустой проект до записи допуска. На VM113 запрос нашёл 0 контейнеров аудита и 2 контейнера профильной пары.
- 31 целевой тест прошёл, один Linux-only тест пропущен на Windows, ruff прошёл. Полная нормализация post-create ещё не выполнена, изменений Docker не было.

## 1.3.797 — 2026-12-05, Europe/Moscow

- Добавлен сбор состояния, роли и ID образа контейнеров через закреплённый Docker-сокет. Переменные окружения не входят в результат. При изменении состава проекта во время чтения сверка прерывается.
- На VM113 read-only подтверждены running для profile-api и postgres, аудит-проект пуст. 33 теста прошли, один Linux-only тест пропущен на Windows, ruff прошёл. Полная сверка конфигурации после create ещё открыта.

## 1.3.798 — 2026-12-05, Europe/Moscow

- Добавлен read-only сбор точного Docker network ID, driver, internal, IPAM и labels для сверки после create. На VM113 прочитаны два разных внутренних bridge-сегмента профильной пары.
- 68 целевых тестов прошли, один Linux-only тест пропущен на Windows, ruff прошёл. Изменений сетей и контейнеров не было. Отдельная сеть A22-N ещё не принята.

## 1.3.799 — 2026-12-05, Europe/Moscow

- Docker inspect собирает фактические параметры контейнерной изоляции отдельно от полей Compose: rootfs, privileges, capabilities, устройства, namespaces и привязки портов.
- На VM113 profile-api с read-only rootfs; PostgreSQL с writable rootfs. У обоих privileged=false и нет опубликованных портов. 70 тестов и ruff прошли, один Linux-only тест пропущен на Windows. Изменений VM и запуска A22-N не было.

## 1.3.800 — 2026-12-05, Europe/Moscow

- Post-create сверка VM113 v2 проверяет отдельно наблюдаемые Docker controls: rootfs, capabilities, namespaces, устройства, порты и фактический сетевой режим. Схема v1 сохранена.
- 51 тест и ruff прошли, включая отказы для privileged, опубликованного порта, host network и device request. Полный runtime inventory нового стека ещё не снят.

## 1.3.801 — 2026-12-05, Europe/Moscow

- На VM113 повторно проверены точные Compose-кандидаты control (3 сервиса) и NEWS (15) через закреплённые CLI и Docker-сокет. Оба проекта пусты, включая остановленные контейнеры. Квитанция в data/check-runs/news-ru-vm113-a22n-pair-readonly-recheck.json.
- Сверены имена 11 кандидатных сетей с Docker: совпадений нет. Доверенный pin владельца отсутствует. Изменений VM и запуска A22-N не было.

## 1.3.802 — 2026-12-05, Europe/Moscow

- На VM113 для точного Compose control сверены локальные ID всех трёх образов и наличие двух непустых обычных файлов для синтетической БД, без чтения их содержимого. Квитанция в data/check-runs/news-ru-vm113-a22n-owner-bootstrap-preflight.json.
- Проверка read-only. Выделенная сеть и endpoint evidence владельца control ещё не получены. Подписанный запуск не выполнялся.

## 1.3.803 — 2026-12-05, Europe/Moscow

- На VM113 создан выделенный bridge control 198.19.128.32/28, internal=true. Запущен только синтетический a22n-vm113-control-audit из точного Compose с локальными закреплёнными образами. PostgreSQL healthy, контроль образа и инициализация завершились кодом 0. На сети одна активная точка подключения.
- Квитанции в data/check-runs/news-ru-vm113-a22n-control-network-bootstrap.json и news-ru-vm113-a22n-control-bootstrap-result.json. NEWS не запущен, 72-часовое окно не началось, реальных отправок не было.

## 1.3.804 — 2026-12-05, Europe/Moscow

- На VM113 повторно подтверждена сеть control и единственный здоровый endpoint PostgreSQL. Read-only unsigned inventory сохранён в data/check-runs/news-ru-vm113-a22n-unsigned-network-inventory.json. Контейнеры NEWS отсутствуют.
- Добавлена отдельная проверка подписанного precreate без требования postcreate. 38 тестов прошли, три платформенных пропуска Windows, ruff прошёл. Подпись владельца и запуск NEWS остаются открыты.

## 1.3.805 — 2026-12-05, Europe/Moscow

- Owner-lock для синтетического control VM113 принимает прямые локальные ID только при точном совпадении с закреплёнными образами, а явную IPAM-подсеть только при совпадении с наблюдаемой сетью и независимой политикой.
- 26 целевых тестов и ruff прошли. Схема пригодна для текущего рендера; полный owner-lock с подтверждениями происхождения образов и подписью ещё не собран. VM не менялась.

## 1.3.806 — 2026-12-05, Europe/Moscow

- На VM113 сверены два уникальных образа control: SHA индекса OCI, digest и размер manifest/config, точные Docker image IDs и упорядоченные RootFS diff IDs. Квитанция в data/check-runs/news-ru-vm113-a22n-control-oci-provenance.json.
- У локальных копий RepoDigests пусты; подтверждена идентичность локальных артефактов, независимые source/build receipts ещё требуются. Проверка не меняла VM и не запускала NEWS.

## 1.3.807 — 2026-12-05, Europe/Moscow

- На VM113 version-check control подтвердил агент 0.15.28, чтение PostgreSQL выявило схему v3 у старого bootstrap-образа. Только отдельная синтетическая БД control переведена штатными миграциями v3→v4→v5 из точного локального образа API 0.15.28.
- Обе команды завершились кодом 0, после каждой сверены DDL SHA-256 и нулевое число экземпляров. Квитанция в data/check-runs/news-ru-vm113-a22n-control-schema-migration.json. Контрольный Compose ещё требует обновления initializer для чистого развёртывания. Рабочие БД не менялись.

## 1.3.808 — 2026-12-05, Europe/Moscow

- Добавлен Compose override VM113 для инициализатора control из закреплённого образа API 0.15.28. На VM113 чистый отдельный стек создал схему v5 с ожидаемым DDL SHA-256 и нулём экземпляров после завершения one-shot initializer.
- Первая проба оставила созданный контейнер, он удалён по точному ID. Следующее чтение оказалось преждевременным после compose up --wait; итоговая проверка дождалась docker wait и удалила временные контейнеры, сеть и том. Квитанция в data/check-runs/news-ru-vm113-a22n-control-v5-fixture.json. Рабочий control и NEWS не менялись.

## 1.3.809 — 2026-12-05, Europe/Moscow

- На VM113 обновлён только one-shot инициализатор выделенного control A22-N до закреплённого образа API 0.15.28. Он завершился с кодом 0, PostgreSQL подтвердил v5 и ноль экземпляров. ID и время запуска PostgreSQL, его mounts и endpoint не изменились.
- Compose отрендерен дважды с совпадающими байтами. Точный кандидат и квитанция сохранены в data/check-runs/news-ru-vm113-a22n-control-v5-exact-candidate.json и news-ru-vm113-a22n-control-v5-runtime.json. NEWS и окно A22-N не запущены.

## 1.3.810 — 2026-12-05, Europe/Moscow

- В выделенной синтетической БД control на VM113 штатным profiles_registry_role_init из текущего checkout с закреплённым API 0.15.28 созданы три роли NEWS RU: api, poll и metrics. PostgreSQL подтвердил LOGIN без superuser, createdb, createrole, replication и bypassrls.
- Квитанция в data/check-runs/news-ru-vm113-a22n-control-role-provision.json. Реестр экземпляров пуст; прикладные сервисы NEWS не запускались, права рабочей БД не менялись.

## 1.3.811 — 2026-12-05, Europe/Moscow

- Штатной командой реестра зарегистрирована точная синтетическая ревизия NEWS RU в выделенном control VM113: paused, источники выключены, перевод отключён, целей публикации нет.
- Через отдельные DSN подтвердились вход API, poll и metrics, RLS-привязка и чтение точной ревизии. Из трёх ролей UPDATE экземпляра доступен только API. Квитанция в data/check-runs/news-ru-vm113-a22n-paused-profile-registration.json. Сервисы NEWS и отправки не запускались.

## 1.3.812 — 2026-12-05, Europe/Moscow

- На VM113 проверены реальные входы сохранённого 15-сервисного NEWS Compose: все 12 уникальных образов локальны, опубликованных портов нет, сеть control присутствует. Найдены четыре отсутствующих файла секретов, восемь bind-назначений без источника и пять устаревших внешних сетей.
- Квитанция в data/check-runs/news-ru-vm113-a22n-news-input-inventory.json. Этот ранний рендер нельзя применять. Более поздние кандидаты уже оставляют внешней только control, но итоговый рендер должен также содержать отдельное подключение NEWS Hub. VM не менялась.

## 1.3.813 — 2026-12-05, Europe/Moscow

- На VM113 повторно отрендерен 17-сервисный Compose NEWS из актуального overlay: единственная внешняя сеть control, отдельный Hub DSN у prepare worker, штатный порядок выдачи ролей, ноль опубликованных портов и build. Два рендера совпали, SHA нормализованной модели 8696f92dbc829f8dbabbe57c96e0f7287fd9ccb078ce8221bb96c04cfd1cad9d.
- Черновая модель и квитанция сохранены в data/check-runs/news-ru-vm113-a22n-news-hub-role-offline-*.json. В рендере 20 секретов и 19 bind-источников указывают на временный корень, нужен повтор с постоянными входами. Контейнеры не менялись.

## 1.3.814 — 2026-12-05, Europe/Moscow

- Для 17-сервисного NEWS Compose установлены постоянные пути всех 19 bind-источников и 20 секретов, включая выделенный путь Hub. На VM113 повторно подтверждены наличие файлов моделей, локальных image IDs и сети control.
- Рендер остаётся кандидатом. Отсутствуют пять файлов секретов и шесть bind-назначений, перечисленных в data/check-runs/news-ru-vm113-a22n-news-persistent-input-inventory.json. VM не менялась, NEWS не запускался.

## 1.3.815 — 2026-12-05, Europe/Moscow

- На VM113 штатным soak_hub_setup подготовлены два постоянных дерева настроек NEWS из 56 файлов каждое и два источниковых fixture-файла. Проверены SHA переданного архива и байты на диске. Настройки содержат только fake MAX/Telegram, перевод отсутствует.
- Квитанция в data/check-runs/news-ru-vm113-a22n-permanent-settings-stage.json. Bind-настройки и source-config готовы; Hub DSN и подписанный storage-admission ещё открыты. NEWS и окно A22-N не запускались.

## 1.3.816 — 2026-12-05, Europe/Moscow

- На VM113 подготовлен root-owned bind-каталог storage-admission на выделенном томе NEWS. Замерены свободные байты, inode и независимые устройства NEWS, Docker и containerd; квитанция в data/check-runs/news-ru-vm113-a22n-admission-volume-baseline.json.
- В контейнере 0.15.28 без сети подтверждён отказ new_collection при отсутствии подписанной политики и snapshot. Метрики томов не заменяют подтверждения backup/restore и подписанную публикацию. NEWS не запущен.

## 1.3.817 — 2026-12-05, Europe/Moscow

- На VM113 при подготовке Hub обнаружено, что Database создаёт data/state даже при PostgreSQL, а readonly settings не позволяют создать каталог. Добавлен bind существующего state для NEWS prepare и подготовлены пустые каталоги назначения в деревьях конфигурации.
- В закреплённом worker без сети воспроизведён отказ без state, после подготовки каталогов и mount создание Database прошло. 10 Compose-тестов прошли. Пробные контейнеры и сеть подготовки удалены. Кластер PostgreSQL сохранён на отдельном томе; схема Hub, роль и DSN пока не подтверждены.

## 1.3.818 — 2026-12-05, Europe/Moscow

- На VM113 продолжена подготовка пустой отдельной БД news_ru_template_hub_test на выделенном кластере NEWS. Штатные миграции из закреплённого worker 0.15.28 прошли. Проверены require_schema, ограниченная роль news_prep_news_ru_template и её реальное подключение.
- Отдельный DSN сохранён локально с mode 0400 для UID 10001, содержимое не выводилось. Временный PostgreSQL и внутренняя сеть удалены, данные сохранены на выделенном томе. Квитанция в data/check-runs/news-ru-vm113-a22n-news-hub-database-state-bind.json. Публикации и A22-N не запускались.

## 1.3.819 — 2026-12-05, Europe/Moscow

- На VM113 выполнена изолированная логическая проверка Hub: pg_dump custom из выделенной БД, pg_restore в новый PostgreSQL без сети на tmpfs. Совпали отпечатки колонок и grants роли подготовки, Alembic head 0010, ноль историй и черновиков.
- Квитанция в data/check-runs/news-ru-vm113-a22n-hub-logical-restore.json. Архив использовался в памяти; это не внешний checkpoint всего NEWS и не подпись storage-admission. Временные контейнеры удалены, отправок не было.

## 1.3.820 — 2026-12-05, Europe/Moscow

- На VM113 read-only проверена возможность отдельного Postiz bootstrap для NEWS: три кандидатных тома свободны, опубликованных портов нет, DSN Postiz и пароль Temporal согласованы с отдельным PostgreSQL. В итоговом кандидате регистрация закрыта.
- Файлы идентичности пользователя и организации ещё отсутствуют. Их значения должны быть считаны через /api/user/self созданной синтетической учётки именно этого Postiz. Квитанция в data/check-runs/news-ru-vm113-a22n-postiz-owner-bootstrap-preflight.json. Контейнеры не менялись.

## 1.3.821 — 2026-12-05, Europe/Moscow

- На VM113 bootstrap Postiz подтвердил HTTP 400 на регистрации через loopback. Проверка выделенного тома выявила пустую DB-схему. Prisma migrate deploy не нашёл поставленных миграций, применено одноразовое db push без разрешения потери данных строго в пустой синтетической БД.
- Закреплённый Postiz создал 89 таблиц, включая User. Временные контейнеры и сети удалены, выделенные тома сохранены. Квитанция в data/check-runs/news-ru-vm113-a22n-postiz-schema-stage.json. Учётка, идентификаторы и запуск NEWS ещё не подтверждены.

## 1.3.822 — 2026-12-05, Europe/Moscow

- На VM113 после подготовки Prisma-схемы создана одна синтетическая учётка выделенного Postiz. После закрытия регистрации вход через loopback вернул HTTP 200 и те же идентификаторы пользователя и организации.
- Идентификаторы сохранены в отдельных файлах mode 0400 для UID 10001, содержимое не выводилось. Временный проект остановлен и удалён, три выделенных тома сохранены. Квитанция в data/check-runs/news-ru-vm113-a22n-postiz-owner-after-schema-result.json. 74 профильных теста прошли, три платформенных пропуска Windows.

## 1.3.823 — 2026-12-05, Europe/Moscow

- На VM113 из актуального poll 0.15.28 без сети собран производный RSS-образ с точным сертификатом синтетической ленты. Проверены цепочка RootFS, версия и сертификат. Новый image ID начинается с 307409d3.
- В отдельной внутренней сети подтверждены две ленты HTTP 200, terms 200, оба запроса ETag 304, маршрута по умолчанию нет. Первая проба истекла по таймауту, её сеть удалена; повтор с именованными контейнерами прошёл, ресурсы удалены. Квитанции в data/check-runs/news-ru-vm113-a22n-rss-poll-current-*.json. Боевой образ не менялся, A22-N не запущен.

## 1.3.824 — 2026-12-05, Europe/Moscow

- На VM113 дважды совпал рендер полного 18-сервисного кандидата NEWS с выделенным Hub, RSS-репликой и проверенными файлами владельца Postiz. Регистрация закрыта, published ports и build отсутствуют, внешняя сеть только control. IPAM RSS overlay заменяет прежнюю подсеть полностью.
- SHA рендера 65a346e4ce4789654c73700d129c78ec3cec75b18b9c75096280cef245a3b824. Два отсутствующих файла входов — открытые ключи storage-policy и storage-snapshot. Время RSS в рендере тестовое и требует замены на точный слот. Квитанция в data/check-runs/news-ru-vm113-a22n-news-rss-postiz-candidate-readback.json. Контейнеры не запускались.

## 1.3.825 — 2026-12-05, Europe/Moscow

- На VM113 пять штатных one-shot служб инициализировали отдельную БД редакции и схему событий NEWS v10. Подтверждены ограниченные роли nmetrics, npoll и nrt, ноль событий и неизменный Alembic head 0010 в отдельной БД Hub.
- Квитанция в data/check-runs/news-ru-vm113-a22n-news-events-schema-stage.json. Временный PostgreSQL и сеть удалены; выделенный том сохранён. Основные сервисы NEWS и A22-N не запускались.

## 1.3.826 — 2026-12-05, Europe/Moscow

- На VM113 восстановлены четыре выделенные PostgreSQL БД control, NEWS, Hub и Postiz в отдельном контейнере без сети. Сверены каталоги схем и критические данные: профильная ревизия, версия и число событий, версии Hub и число записей, синтетическая учётка Postiz.
- Архив сохранён вне VM на D: с DPAPI CurrentUser и проверен расшифровкой с диска; открытая копия удалена с VM. Квитанция в data/check-runs/news-ru-vm113-a22n-postgres-checkpoint-offhost-receipt.json. Redis/search, C05 и согласованные файловые данные в этот PostgreSQL checkpoint не вошли. Отправок не было.

## 1.3.827 — 2026-12-05, Europe/Moscow

- Повторены фактические read-only пробы OMV → PVE → VM113: штатная D12 и отдельная split-storage проба с закреплёнными helper hash. За 2087 мс считаны три устройства 8:32, 8:0, 8:17, доступная память 13593276416 байт и OOM=0.
- Подключение существующим ключом OMV вернуло SSH 255. Отдельная закреплённая учётная запись A22-N ещё не настроена; одноразовая проба использовала прежний разрешённый маршрут с паролем и strict host key. Наблюдатели и настройки серверов не менялись. Квитанция в data/check-runs/news-ru-vm113-a22n-fresh-omv-split-probe.json.

## 1.3.828 — 2026-12-05, Europe/Moscow

- На OMV подготовлен отдельный Ed25519-ключ наблюдателя VM113 и отдельный known_hosts с проверенным отпечатком Proxmox. Закреплён SHA файла идентичности. Проверка trust_preflight на OMV прошла, 38 тестов прошли и три POSIX-теста пропущены на Windows.
- Proxmox пока отклоняет вход новым ключом. Настройки доступа Proxmox и действующий D12 не менялись. OMV Python 3.9.2 без tomllib, поэтому до установки нужен совместимый запуск полного модуля. Квитанции в data/check-runs/news-ru-vm113-a22n-omv-*.json.

## 1.3.829 — 2026-12-05, Europe/Moscow

- Наблюдатель A22-N загружается на OMV Python 3.9.2: tomllib импортируется только внутри гостевой проверки containerd, аннотации отложены, TCP-проба использует стандартный socket вместо отсутствующего nc. Пины helper пересчитаны.
- Проверен полный временный модуль на OMV: trust preflight и TCP до Proxmox прошли, живой SSH ответил ssh_auth_denied. 88 тестов прошли, 5 платформенных пропусков. Квитанция в data/check-runs/news-ru-vm113-a22n-omv-full-observer-preflight.json. Постоянные сервисы и права Proxmox не менялись.

## 1.3.830 — 2026-12-05, Europe/Moscow

- Добавлен SSH forced-command для ключа наблюдателя VM113. Принимает только a22n-vm113-capacity с допустимым таймаутом и выполняет фиксированную read-only QGA-пробу. На Proxmox временная проверка отклонила произвольную команду и прочитала три устройства VM113, OOM=0.
- 45 тестов прошли, три платформенных пропуска Windows, ruff прошёл. authorized_keys и рабочие службы не менялись; для постоянного наблюдателя остаётся установить утверждённое ограничение ключа. Квитанция в data/check-runs/news-ru-vm113-a22n-proxmox-forced-probe-readback.json.

## 1.3.831 — 2026-12-05, Europe/Moscow

- Канонический контракт VM113 сверяет три конкретных роли NEWS на control: API, сборщик и worker подготовки. Политика фактических endpoint ожидает PostgreSQL владельца, краткоживущий initializer остаётся в Compose-инвентаре. Прямые image IDs допустимы только для указанных синтетических проектов и при точном соответствии pin.
- 27 тестов binding прошли, ранее объединённая сверка дала 58 passed и 6 Windows skips, ruff прошёл. Изменения не открывают gate запуска и не заменяют подписанную runtime-квитанцию. VM не менялась.

## 1.3.832 — 2026-12-05, Europe/Moscow

- На VM113 обновлён OCI-набор актуальных Compose NEWS и control: 21 роль, 13 точных уникальных образов. Добавлены три недостающих образа, проверены SHA-256 и размеры всех manifest, config и layer blobs. Старый OCI layout оставлен на месте.
- Экспорт по ID не покрыл полный индекс; экспорт по отдельным локальным digest-алиасам прошёл. Квитанция в data/check-runs/news-ru-vm113-a22n-current-full-oci-readback.json. 223 профильных теста прошли, три платформенных пропуска Windows. Контейнеры не менялись.

## 1.3.833 — 2026-12-05, Europe/Moscow

- Добавлен VM113 Compose override для файловых секретов Postiz, PostgreSQL и Temporal. Из рендера удалены значения DSN и паролей. Postiz читает свои файлы идентичности mode 0400 под UID 0, профильный API сохраняет отдельные файлы под UID 10001.
- На VM113 первая проверка выявила отказ чтения у Postiz с cap_drop=ALL; после разделения файлов тесты двух startup-обёрток на закреплённых образах без сети прошли. Два Compose-рендера совпали, SHA начинается с 9acb2827. Квитанция в data/check-runs/news-ru-vm113-a22n-postiz-file-secrets-smoke.json. Полный старт не выполнялся.

## 1.3.834 — 2026-12-05, Europe/Moscow

- Для изолированного Compose NEWS RU на VM113 добавлена проверка /health профильного API, от которой зависит старт Postiz.
- На VM113 подняты семь сервисов. Проверены HTTP 200 для health, входа и чтения точной приостановленной ревизии через Postiz, HTTP 401 без сессии и закрытая регистрация. Временные контейнеры удалены, контрольная сеть сохранила прежние подключения. 10 тестов Compose прошли. Проверка не включала отправки и запуск 72-часового окна A22-N.

## 1.3.835 — 2026-12-05, Europe/Moscow

- На VM113 штатный Redis self-test на закреплённом образе NEWS RU проверил непустой RDB: данные в двух логических БД, включая запись с TTL, совпали после восстановления в контейнере без сети. Сверены инвентари всех 16 логических БД. RDB 296 байт, SHA-256 начинается с 617ea454. Это проверка синтетического компонента, полный подписанный резервный пакет ещё не проверен.

## 1.3.836 — 2026-12-05, Europe/Moscow

- На VM113 проверено восстановление синтетического индекса Temporal на закреплённых образах NEWS RU. Схема взята из образа Temporal, исходный Elasticsearch пересоздан, снимок прочитан из репозитория только для чтения на отдельном узле без сети. Содержимое одного документа и схема совпали. Временные контейнеры удалены, квитанция сохранена в data/check-runs/news-ru-vm113-a22n-search-fixture-restore.json. Полный резервный пакет не проверялся.

## 1.3.837 — 2026-12-05, Europe/Moscow

- На VM113 восстановлены четыре каталога синтетического NEWS RU из архива с сохранением владельцев, прав и расширенных атрибутов. Два файла, 20 480 байт в архиве, SHA-256 начинается с 41d4a8dc. Для точного тома Postiz подтверждено восстановление пустого инвентаря, 10 240 байт, SHA-256 начинается с 7974378a. Исходные данные не изменялись. Квитанции сохранены в data/check-runs. Проверка не покрывает непустые загрузки Postiz и согласованный подписанный пакет.

## 1.3.838 — 2026-12-05, Europe/Moscow

- С VM113 снята зашифрованная внехостовая копия проверенных компонентов NEWS RU: Redis, файлы экземпляра, том загрузок Postiz и репозиторий снимка Temporal. Проверены SHA-256 исходных архивов и обратное чтение с диска после DPAPI. Размер до шифрования 5110 байт, SHA-256 начинается с 814cd8ca. Квитанция в data/check-runs/news-ru-vm113-a22n-component-fixtures-offhost.json. Копии компонентов получены в разных проверках и не образуют согласованную подписанную точку восстановления.

## 1.3.839 — 2026-12-05, Europe/Moscow

- В штатный сценарий проверки восстановления Elasticsearch добавлен флаг --news-ru. Схема берётся из закреплённого локального образа Temporal, без чтения действующего E3. На VM113 штатная команда восстановила тестовый документ и схему из репозитория только для чтения. Три целевых теста и Ruff прошли, полный scripts/check.py запущен. Квитанция в data/check-runs/news-ru-vm113-a22n-search-cli-restore.json. Согласованный резервный пакет этой проверкой не принят.
- Первый полный scripts/check.py остановился на wheel после успешных сборки и изолированной пробы. README менялся в ходе проверки, а gate требует неизменности всего отслеживаемого дерева. Запущена повторная проверка стабильного снимка.

## 1.3.840 — 2026-12-05, Europe/Moscow

- На VM113 создано приватное Python-окружение из закреплённого образа агента 0.15.28 без установки системных пакетов. В синтетическом C05 остановлен источник, восстановлен архив 133 120 байт, сверены исходная подпись pin, байты и ссылка на права. Purge отклонён до обращения к authorizer. Квитанция в data/check-runs/news-ru-vm113-a22n-c05-fixture-restore.json. Согласованный пакет всего экземпляра ещё не проверен.

## 1.3.841 — 2026-12-05, Europe/Moscow

- Собран локальный пакет ограниченной SSH-команды внешнего наблюдателя VM113. На Proxmox временная копия отказала произвольной команде и прочитала пробу VM113 через QGA за 834 мс. SHA-256 пакета начинается с 38a7d7d9. Первая упаковка zipapp не работала из-за чтения файла guest_capacity.py как обычного файла, проверен архив с извлечением в приватный каталог. Постоянная конфигурация Proxmox и SSH-ключи доступа не менялись.

## 1.3.842 — 2026-12-05, Europe/Moscow

- На VM113 два рендера полного кандидата NEWS RU с healthcheck API дали побайтно одинаковый JSON. В Compose 18 сервисов, 13 закреплённых образов и ноль опубликованных портов. SHA-256 начинается с 67330194. Чтение через проверенный Compose с закрытым memfd и закреплённым сокетом Docker прошло в режиме ps. Квитанции сохранены в data/check-runs. Запуск кандидата не выполнялся.

## 1.3.843 — 2026-12-05, Europe/Moscow

- На VM113 сверены 13 image ID итоговых Compose с OCI-архивом и актуальная сеть Docker. Семь внутренних подсетей кандидата не пересекаются, control содержит один ожидаемый PostgreSQL endpoint. На месте все 15 bind-источников и 24 из 26 файлов секретов. Отсутствуют открытые ключи storage policy и storage snapshot. Новые сети и контейнеры не создавались.

## 1.3.844 — 2026-12-05, Europe/Moscow

- Тестовые E5 и E6 теперь передают S04 scoped synthetic_test policy/snapshot через общий генератор. Прежняя конфигурация без режима давала disabled, который не удовлетворяет обязательной квитанции claim. Боевой путь не менялся. 10 целевых тестов прошли. Первая копия на VM113 не читалась контейнером из-за режима временных файлов; исправлены права только тестовых скриптов, запущена свежая одноразовая БД.
- После добавления синтетической политики VM113 прошла отказ на допуске и выявила несовпадение ресурса fencing. S04 выдаёт reserve для S19 и slot для S20. Обработчик теперь сверяет эти точные ресурсы по payload, сохраняя проверку recipe_id и остальные проверки claim. 33 теста обработчика прошли. На VM113 запущено сравнение на новой одноразовой БД.

## 1.3.845 — 2026-12-05, Europe/Moscow

- На VM113 завершён изолированный E5 S19/S20 с PostgreSQL и Chromium. Получены один рецепт, один резерв, два слота, два точных replay и чтение после reload. Сценарий unknown сохранил ноль записей слотов, чужая роль получила empty. Перезапуск PostgreSQL сохранил ожидаемые записи. Временная сеть удалена, код сервиса 0. Локально 106 прошли и один POSIX-тест пропущен на Windows. Полный нативный Postiz и E5 целиком этой проверкой не приняты.

## 1.3.846 — 2026-12-05, Europe/Moscow

- На VM113 подготовлены свежие данные для нативной проверки Postiz Recipes на исправленном образе 0.15.28. Seed завершился кодом 0: один рецепт, один резерв, два слота и два точных replay. Отдельные PostgreSQL и читатель S03 работают в двух внутренних сетях без опубликованных портов. Старый стенд сохранился. Браузерный сценарий с текущим Postiz ещё не запускался.

## 1.3.847 — 2026-12-05, Europe/Moscow

- На VM113 подготовлен отдельный Compose Postiz 2.26.0 для текущей проверки Recipes. Первое конфигурирование выявило двойной mount /uploads. Убрана старая запись tmpfs, два рендера совпали, SHA начинается с 34e63e02. Запущена подготовка PostgreSQL, Redis, Elasticsearch и Temporal без опубликованных портов. Postiz, профильный API и браузерный сценарий ещё не запущены.

## 1.3.848 — 2026-12-05, Europe/Moscow

- На изолированном Postiz 2.26.0 для Recipes инициализирована отдельная пустая PostgreSQL. Prisma завершилась кодом 0, появилось 88 таблиц. Создан один синтетический владелец, регистрация закрыта, повторный вход и user/self вернули HTTP 200 и те же идентификаторы. Порты не опубликованы. Профильный API и чтение расписания через браузер ещё не подключены.

## 1.3.849 — 2026-12-05, Europe/Moscow

- На VM113 штатный reader из точного образа API 0.15.28 прочитал один резерв и два слота через S03 на внутренней сети. Поднят отдельный PostgreSQL для API, создана схема control v5, под выделенной ролью прочитан приостановленный профиль e56-recipes. Полный процесс API и браузерный маршрут Postiz ещё не запускались.

## 1.3.850 — 2026-12-05, Europe/Moscow

- Штатный API Recipes 0.15.28 запущен на VM113, /health вернул 200. Подключены три внутренние сети, внешних портов нет. Первая инициализация выявила права на каталог конфигурации, исправленные только в тестовой копии. Через Postiz браузерная сессия получила 200 на профиль, активацию и слоты. Страница /profiles вернула 200, но не показала панель Recipes; проверка остановилась по timeout на кнопке Показать слоты. Квитанции и диагностический журнал сохранены.

## 1.3.851 — 2026-12-05, Europe/Moscow

- На VM113 нативная проверка Recipes прошла в Postiz 2.26.0 с API 0.15.28. Причина пустой панели: клиентский API origin закреплён при сборке, а первый стенд открывал HTTP loopback. Тест установил тот же HTTPS origin только внутри namespace, с отдельным сертификатом и проверенной привязкой к 127.0.0.1. Chromium сверил резерв и два слота после reload. Чужой профиль вернул 404, шесть фоновых запросов заблокированы, внешних запросов и записей ноль. В Postiz ноль постов и интеграций. Тестовые сервисы остановлены, данные сохранены.

## 1.3.852 — 2026-12-05, Europe/Moscow

- Сценарий нативной приёмки Recipes получил явный режим HTTPS loopback для тестового проекта VM113. Проверяет разрешение имени до входа, доверяет только указанному сертификату и дожидается закрытой регистрации перед единственной попыткой входа. На VM113 штатная команда после запуска стенда прошла с кодом 0: reload совпал, чужой профиль 404, внешних запросов и редакционных записей ноль. Сервисы остановлены. 39 целевых тестов прошли. A22-N этим прогоном не проверялся.

## 1.3.853 — 2026-12-05, Europe/Moscow

- В Compose-кандидат NEWS RU добавлены ID и тип редакции для страницы /profiles. На VM113 изолированный Postiz 2.26.0 через HTTPS loopback прочитал в Chromium точную приостановленную ревизию и подтвердил её после reload. Два настроенных источника, активация в паузе, ноль адресатов и привязок. Первый сценарий ожидал ноль настроенных источников, повтор сверил два объекта по закреплённому SHA. Ноль редакционных записей, четыре фоновых запроса заблокированы, временные контейнеры удалены. 10 тестов Compose прошли. A22-N не запущен.

## 1.3.854 — 2026-12-05, Europe/Moscow

- Штатный postiz_paused_browser_readback.py поддерживает NEWS RU через ограниченный HTTPS loopback. Сверяет два настроенных источника, пустую активацию, ноль адресатов и закреплённый SHA конфигурации после reload. 23 целевых теста и Ruff прошли. На VM113 штатный сценарий с семью изолированными сервисами завершился кодом 0. Непредусмотренных внешних запросов и редакционных записей ноль. Контейнеры удалены, контрольная сеть сохранила прежние подключения. 72-часовой прогон не запущен.

## 1.3.855 — 2026-12-05, Europe/Moscow

- На VM113 обновлён полный рендер A22-N с привязкой Postiz к NEWS RU. Два рендера совпали, SHA начинается с 65b80147. Подтверждено, что единственные изменения кандидата — ID и тип редакции. На закреплённых образах сбор и подготовка штатно заблокированы с STORAGE_ADMISSION_INPUT_UNAVAILABLE. Проверены отсутствие policy/snapshot и двух открытых ключей, заглушки SHA политики и отсутствие файла доверенных owner pins. Реальные рабочие роли не запускались.

## 1.3.856 — 2026-12-05, Europe/Moscow

- Снята актуальная неподписанная инвентаризация для A22-N на VM113. Сверены фактический Docker-сокет, закреплённый Compose 65b80147, OCI-индекс, единственная точка подключения control и UUID трёх томов. Проверено отсутствие контейнеров проекта NEWS и файла доверия владельца. Свободно 8 463 474 688 байт на NEWS, 48 191 188 992 на Docker и 5 351 395 328 на containerd. Квитанция в data/check-runs/news-ru-vm113-a22n-current-unsigned-runtime-facts.json. Инвентаризация не выдаёт разрешение на запуск.

## 1.3.857 — 2026-12-05, Europe/Moscow

- Штатный изолированный сценарий E4 теперь использует общий генератор synthetic_test policy/snapshot и проходит проверку допуска сборщика. На VM113 на актуальном образе NEWS запущены отдельные сценарии RSS/API/HTML и RSS 304/429. В первом подтверждены три успешных исходных опроса и три not_due до срока. Локально 38 целевых тестов прошли. Итоговые журналы ожидаются.
- RSS/API/HTML на VM113 завершился кодом 0: RSS вернул 304 без смены курсора, API сохранил обновление на ревизии 2, а ARTICLE_SELECTOR_NO_MATCH у HTML сохранил прежний курсор. PostgreSQL подтвердил историю всех трёх источников.

## 1.3.858 — 2026-12-05, Europe/Moscow

- На VM113 второй сценарий E4 завершился кодом 0. RSS вернул 304, затем HTTP 429 с Retry-After 190. Следующий вызов вернул not_due с 189 секундами остатка. PostgreSQL сохранил cursor_revision=1 и одно наблюдение. Отдельно запущен Finance с синтетическим изменением условий источника, начальная сводка прочитана.
- Сценарий Finance на VM113 также завершился кодом 0. После изменения синтетических условий источник получил SOURCE_LICENSE_TERMS_CHANGED. Событие исчезло из сводки, а прежнее наблюдение и курсор сохранились. Реальный источник не подключался.

## 1.3.859 — 2026-12-06, Europe/Moscow

- На VM113 прошёл тест метрик NEWS/D12 на агенте 0.15.28, двух одноразовых PostgreSQL БД и Docker network none. Сверены 24 файла исходников. Метрики задержки источника, pending и unknown записаны внешним по отношению к probe процессом; в журнале нет URL источника или значений секретов. Сначала обнаружены старый файл миграции в копии и отсутствие py.py в тестовом окружении, исправлено только в одноразовом контексте. Временная PostgreSQL удалена. Покрытие partial, данные об архиве и карантине не проверены.

## 1.3.860 — 2026-12-06, Europe/Moscow

- Расширен сквозной тест NEWS/D12: добавлены ненулевые pending, unknown и очередь модели, завершённая запись и запись соседнего профиля. На VM113 текущие 24 файла и агент 0.15.28 подтвердили pending=2, unknown=1, очередь модели=1 и возраст от 120 секунд через штатный наблюдатель. Соседняя запись в агрегат не вошла. Одноразовая PostgreSQL без внешней сети удалена. Покрытие остаётся partial для архива и карантина.

## 1.3.861 — 2026-12-06, Europe/Moscow

- NEWS/D12 умеет читать даты и SHA-256 бэкапа и восстановления из подписанного storage-support-evidence-v2. Проверяются точный профиль, закреплённые SHA политики и границы, независимый открытый ключ и свежесть. Без подтверждения метрики остаются receipt_unverified. Локально 98 прошли, один Windows skip. На VM113 в контейнере 0.15.28 без сети прошли все 99. Использованы тестовые подписи; рабочий пакет и ключи не подключены.

## 1.3.862 — 2026-12-06, Europe/Moscow

- Добавлены отдельные Dockerfile и Compose для штатного наблюдателя приложения NEWS. На VM113 образ агента 0.15.28 собран без сети из закреплённого локального poll-образа. Первый FROM по config ID BuildKit ошибочно трактовал как ссылку registry; повтор использовал локальный тег с обязательной сверкой image ID. Образ 04ef26f3, проверка --help прошла, два Compose-рендера совпали. Одна роль, два внешних внутренних сегмента БД и ноль опубликованных портов. Длительное наблюдение и реальные подписанные квитанции ещё не подключены.

## 1.3.863 — 2026-12-06, Europe/Moscow

- Штатный NEWS application observer отработал один замер через Compose на VM113. Две одноразовые PostgreSQL на отдельных внутренних сетях и выделенные роли дали pending=1 и model_queue_count=1. Без подписанного пакета метрики восстановления остались receipt_unverified, coverage=partial. Журнал и lock завершения сверены, контейнеры и обе временные сети удалены. Ошибки подготовки фикстуры устранены в новой БД: использована штатная начальная пауза и зафиксированы роли до подключения мигратора. Постоянное наблюдение не запускалось.

## 1.3.864 — 2026-12-06, Europe/Moscow

- Добавлен хостовый запуск наблюдателя NEWS с проверкой точного локального image ID, двух внутренних Docker-сетей и фактических привязок работающих БД без опубликованных портов. На VM113 подменённый ID сети отклонён до записи журнала, верные ID дали один замер pending=1 и queue=1. Временные сети и БД удалены. Шесть целевых тестов и Ruff прошли. Проверка рассчитана на неизменную топологию Docker в момент запуска, постоянный мониторинг не запускался.

## 1.3.865 — 2026-12-06, Europe/Moscow

- На VM113 выполнен сквозной тест метрик восстановления с двумя настоящими синтетическими PostgreSQL. После остановки писателя сняты дампы control и NEWS, оба восстановлены на узле Docker без сети, отпечатки контрольных строк совпали. Штатный verifier принял подписанную тестовым ключом границу; наблюдатель через Compose записал обе метрики с точными SHA квитанций. Зашифрованный комплект прочитан с диска вне VM, SHA начинается с ea20ebde. Тестовые контейнеры удалены, ключи подписи не использованы для допуска A22-N, остальные компоненты полного стека в этот пакет не входят.

## 1.3.866 — 2026-12-06, Europe/Moscow

- С зашифрованной внехостовой копии ea20ebde восстановлены обе синтетические PostgreSQL в новом контейнере VM113 без сети. Сверены SHA-256 всех девяти файлов, подпись исходной границы, архивная подпись support и отпечатки контрольных строк. Устаревший support отвергнут как свежая метрика. Новые временные незашифрованные файлы удалены. Принят только двухкомпонентный синтетический сценарий, полный пакет A22-N и его доверенные подписи остаются открыты.

## 1.3.867 — 2026-12-06, Europe/Moscow

- На VM113 в одном изолированном синтетическом окне проверены закреплённые Redis и Elasticsearch из кандидата NEWS RU. Redis сохранил контрольную запись после пересоздания контейнера и восстановил её из RDB на новом томе. Elasticsearch восстановил документ и mapping Temporal из отдельного репозитория, смонтированного для восстановления только для чтения. Тестовые контейнеры, тома и репозиторий удалены. Квитанция в data/check-runs/news-ru-vm113-a22n-redis-search-joint-restore.json. Полная согласованная копия и A22-N ещё не приняты.

## 1.3.868 — 2026-12-06, Europe/Moscow

- В Compose Postiz закреплён отдельный Redis-том /data на экземпляр. Для действующего экземпляра перед пересозданием требуется штатная копия RDB и проверка восстановления, поскольку данные прежнего анонимного тома сами не переносятся. Обновлены отпечатки диагностического Compose NEWS RU. Проверка: 15 целевых тестов, включая воспроизводимый рендер полного синтетического кандидата. Развёрнутый стек VM113 не менялся, новый runtime pin и полный A22-N ещё не приняты.

## 1.3.869 — 2026-12-06, Europe/Moscow

- Реестр хранения обновлён до ревизии 9. В нём закреплены четыре объявления актуального E1 Compose Postiz: PostgreSQL, Redis, Elasticsearch и uploads. Привязка фактических томов остаётся отдельной проверкой A22-N, автоматическая очистка по реестру не разрешена. Проверка: 86 целевых тестов реестра и сверки Docker, Ruff и git diff --check. На VM113 изменений не было.

## 1.3.870 — 2026-12-06, Europe/Moscow

- На VM113 обновлённый Compose запустил закреплённый Redis в отдельном тестовом проекте. Docker inspect подтвердил именованный том /data с метками проекта на устройстве 8:0, закрытую сеть и отсутствие опубликованных портов. После принудительного пересоздания контейнера запись прочитана из того же тома. Автоматический пул Docker исчерпан; тест прошёл на проверенной свободной внутренней подсети, конфигурация Docker не менялась. Временный проект удалён. Полный NEWS RU и A22-N не запускались.

## 1.3.871 — 2026-12-06, Europe/Moscow

- На VM113 закреплённый Compose дважды одинаково отрендерил неподписанного кандидата NEWS RU из 18 служб с именованным томом Redis. Все семь заданных внутренних подсетей проверены на пересечения с Docker и маршрутами гостя, одновременно выделены в отдельном тесте и удалены. Существующая контрольная сеть сверена по фактическому ID. Выделение подтверждено только для проверенного состояния VM113. Контейнеры полного кандидата не создавались, новая квитанция не является разрешением на A22-N или отправку.

## 1.3.872 — 2026-12-06, Europe/Moscow

- На VM113 в одном изолированном синтетическом сценарии сняты и восстановлены четыре PostgreSQL (control, NEWS, Hub и Postiz), Redis и Elasticsearch. Совпали отпечатки схем и контрольных записей PostgreSQL, запись Redis и документ со схемой индекса Elasticsearch. Временные контейнеры, тома и незашифрованные данные удалены. Квитанция в data/check-runs/news-ru-vm113-a22n-six-component-joint-restore.json. Файловые тома, C05, журнал Temporal и подтверждённая общая граница с внехостовой копией в эту проверку не входят. A22-N не запускался.

## 1.3.873 — 2026-12-06, Europe/Moscow

- На VM113 к общему синтетическому тесту восстановления PostgreSQL, Redis и Elasticsearch добавлены PostgreSQL Temporal и том uploads. Сверены схема, число записей и отпечаток строк истории Temporal, а также инвентарь файлового тома. Временные ресурсы удалены. Квитанция в data/check-runs/news-ru-vm113-a22n-temporal-uploads-joint-restore.json. Вызов Temporal API из восстановленного полного стека, C05 и внехостовой архив в этом же сценарии ещё не проверены. A22-N не запускался.

## 1.3.874 — 2026-12-06, Europe/Moscow

- На VM113 закреплённые версии PostgreSQL, Elasticsearch и Temporal восстановлены в изолированных контейнерах после остановки тестового писателя Temporal. Штатные workflow show и workflow list вернули прежние отпечатки истории и записи поиска завершённого синтетического workflow. Первый запуск показал, что health отвечает до готовности namespace; повтор выдержал отдельную проверку namespace. Временные ресурсы удалены. Квитанция в data/check-runs/news-ru-vm113-a22n-temporal-native-recovery.json. Полный общий архив с C05 пока не проверен, A22-N не запущен.

## 1.3.875 — 2026-12-06, Europe/Moscow

- На VM113 в совместный синтетический сценарий PostgreSQL, Redis, Elasticsearch, Temporal и uploads включён C05. После восстановления подтверждены подпись, права, точные байты и отказ удаления закреплённого объекта. 20 файлов сохранены вне VM в зашифрованном DPAPI-архиве, чтение и SHA-256 проверены с диска D. Временный незашифрованный файл VM и тестовые ресурсы удалены. Новое развёртывание из этого внехостового архива и доверенная граница A22-N ещё не приняты. Предыдущий снимок 0.15.28 прошёл scripts/check.py: 8470 passed, 216 skipped; последние правки Compose и реестра проверены отдельно.

## 1.3.876 — 2026-12-06, Europe/Moscow

- Из зашифрованного внехостового архива 89bc794b восстановлен изолированный набор NEWS RU на VM113. Проверены 20 файлов, пять PostgreSQL, Redis, Elasticsearch, uploads и подтверждённая подпись и защита C05. Временная открытая копия и тестовые ресурсы удалены. Повторно прошли 101 целевой тест Compose, реестра и сверки Docker. Проверен слой хранения, сквозной запуск приложений из этого конкретного архива и доверенный допуск A22-N ещё открыты.

## 1.3.877 — 2026-12-06, Europe/Moscow

- После потери управления VM113 через QGA выполнена штатная перезагрузка только VM113. Гостевой агент снова отвечает, новый boot ID подтверждён, временных файлов восстановления в /dev/shm нет. Docker восстанавливает существующие контейнеры с высоким I/O pressure, новый сценарий Postiz не запускался. VM112 проверена и остаётся выключенной.

## 1.3.878 — 2026-12-06, Europe/Moscow

- На VM113 после готовности Docker выполнен изолированный запуск семи служб и чтение NEWS RU в Postiz 2.26.0 через HTTPS и Chromium. Postiz, NEWS и Temporal PostgreSQL, Redis и uploads восстановлены из зашифрованного архива 89bc794b. Профиль прочитан через прежнюю синтетическую контрольную БД; Elasticsearch в браузерном прогоне поднят отдельно. Подтверждены та же ревизия после reload, пауза, ноль адресатов и мутаций. Временный проект и файлы удалены. Квитанция в data/check-runs/news-ru-vm113-a22n-offhost-browser.json. A22-N ещё не запущен.

## 1.3.879 — 2026-12-06, Europe/Moscow

- На VM113 из внехостового зашифрованного архива 89bc794b восстановлен изолированный восьмисервисный стенд Postiz 2.26.0. В этом же запуске использованы архивные PostgreSQL control/NEWS/Postiz/Temporal, снимок Elasticsearch, Redis и uploads; для нового контрольного контура создан отдельный тестовый доступ. Chromium по HTTPS подтвердил прежнюю ревизию NEWS RU после reload, паузу, ноль адресатов и мутаций. Прежняя контрольная сеть сохранила состав участников. Тестовые ресурсы и открытая копия удалены. Квитанция в data/check-runs/news-ru-vm113-a22n-full-offhost-browser.json. Сквозная нагрузка A22-N и допуск остаются открыты.

## 1.3.880 — 2026-12-06, Europe/Moscow

- После перезагрузки VM113 переснята квитанция доступности A22-N: закреплённый Compose прочитал пустой проект из запечатанного дескриптора через удерживаемый Docker socket, локальные image ID и прежний ID внутренней контрольной сети сверены. Записаны новый boot ID, идентификатор daemon, устройство и inode socket и свободное место томов. Проверено 104 целевых теста, один Linux-only тест пропущен на Windows и проверка дескриптора выполнена на VM113. Независимые owner trust pins и публичные ключи storage policy/snapshot отсутствуют. Контейнеры A22-N не создавались.

## 1.3.881 — 2026-12-06, Europe/Moscow

- На VM113 штатные D11 collectors измерили место и inode трёх ext4-томов, WAL NEWS, uploads Postiz и Elasticsearch. Старые device IDs были отклонены после перезагрузки; обновлённая схема проверяет те же UUID, точки и корни монтирования. Документация дополнена. Квитанция в data/check-runs/news-ru-vm113-a22n-storage-measurement-fragments.json. Целевой Redis-том пока не создан, полный бюджет и подписанный снимок A22-N не сформированы.

## 1.3.882 — 2026-12-06, Europe/Moscow

- Добавлено получение актуальных device ID для штатного D11 layout по заранее закреплённым ext4 UUID, путям и корням монтирования. Штатная проверка устройства сохранена. На VM113 новый режим измерил три тома и отклонил подменённый UUID. Проверки: 14 целевых pytest, Ruff и git diff --check. Утверждённая конфигурация сборщика и подписанный снимок A22-N ещё не выпущены.

## 1.3.883 — 2026-12-06, Europe/Moscow

- Исправлена проверка PostgreSQL реестра, которая ожидала версию 3 при штатной схеме 5; теперь она сверяет версию модуля реестра. На VM113 заново прошли штатные PostgreSQL-проверки реестра и API профилей на одноразовой БД без внешней сети, включая CAS, идемпотентность, историю, уникальность привязки и резерв рецептов. Тестовая БД удалена. Квитанция в data/check-runs/news-ru-vm113-registry-profile-api-current.json. Полный PostgreSQL gate и A22-N не завершены.

## 1.3.884 — 2026-12-06, Europe/Moscow

- На VM113 два теста роли наблюдателя NEWS прошли на одноразовой PostgreSQL с парольной аутентификацией и доступом только через loopback в Docker. Проверены изоляция экземпляров, отказ записи и очистка тестовой роли только при совпадении её идентификатора. Исходный профиль не менялся, тестовые контейнер и файл DSN удалены. Квитанция в data/check-runs/news-ru-vm113-metrics-postgres-current.json. Полный PostgreSQL gate и A22-N ещё открыты.

## 1.3.885 — 2026-12-06, Europe/Moscow

- E6. На отдельной локальной PostgreSQL 16.15 прошли 36 тестов финансового хранилища и пакетного импорта. Реальная БД подтвердила дедупликацию, сохранение конфликтующих фактов, запрет UPDATE, отказ перекрёстной записи и запрет записи читателю. Тестовый сервер доступен только на loopback и остановлен после прогона. Квитанция в data/check-runs/finance-isolated-postgres-e6-current.log. Прогон не включал боевые источники, Postiz, отправку или A22-N.

## 1.3.886 — 2026-12-06, Europe/Moscow

- E5/E7. На отдельной PostgreSQL 16.15 прошли девять тестов журнала генерации медиа и нативного рецептурного S09 с локальными синтетическими HTTP-сервисами, в том числе ветви approved и rejected. PostgreSQL остановлена. Итог pytest записан в data/check-runs/recipes-media-isolated-postgres-current.log; консольный launcher после записи отчёта закончил с ошибкой кодировки Windows. Реальные модели, внешние источники и отправки не проверялись.

## 1.3.887 — 2026-12-06, Europe/Moscow

- E4/E8. На отдельной PostgreSQL 16.15 прошли 53 теста NEWS, включая атомарность курсора и страницы источника, дедупликацию и изоляцию экземпляров, миграции V7–V10, сохранение unknown после сбоя модели и чтение подписанных доказательств C05 через ограниченные роли. Использованы отдельные loopback-базы для claims и review. Тестовый сервер остановлен. Отчёт в data/check-runs/news-isolated-postgres-current.log. A22-N и реальные отправки не выполнялись.

## 1.3.888 — 2026-12-06, Europe/Moscow

- D11. Штатный PostgreSQL-сборщик проверен на двух одноразовых базах PostgreSQL 16.15 с отдельной непривилегированной ролью. Размеры таблиц по pg_total_relation_size совпали с прямым запросом, WAL измерен один раз на кластер, неверный ID кластера и чтение записей через роль сборщика отклонены. Тестовый сервер остановлен. Отчёт в data/check-runs/d11-postgres-collector-current.json. Политика хранения и приёмка VM113 этой локальной проверкой не утверждены.

## 1.3.889 — 2026-12-06, Europe/Moscow

- D10. На VM113 штатная защита назначения архива проверена в частном Linux mount namespace. При 512 КиБ свободного места и отдельно при одном свободном inode защита отказала до записи. Поддельный SHA и отсутствующий mount отклонены; контрольная запись с достаточным резервом прошла. Временные tmpfs размонтированы. Квитанция в data/check-runs/news-ru-vm113-d10-tmpfs-budget.json. Проверка не заполняла рабочие тома и не запускала A22-N.

## 1.3.890 — 2026-12-06, Europe/Moscow

- D11. На VM113 изолированный PostgreSQL 16.15 прошёл 19 замеров с отдельным WAL tmpfs 24 МиБ. Сбор, подготовка, генерация, отправка и ретенция блокировались уже при 4 МиБ свободного WAL, когда основной PGDATA оставался в норме и исходная запись читалась. Только в одноразовой БД синтетическая нагрузка без контроля затем воспроизвела ENOSPC. Контейнер удалён. Отчёт в data/check-runs/news-ru-vm113-d11-wal-budget.json. Остальные входы политики были синтетическими, боевой допуск и A22-N не запускались.

## 1.3.891 — 2026-12-06, Europe/Moscow

- D10–D11. В отдельной PostgreSQL 16.15 выполнены 29 синтетических циклов NEWS с опросом, повтором и dry-run планом хранения. Защищённая история выросла до 311296 байт при лимите 303104; следующий цикл остановлен по бюджету класса при нормальных синтетических метриках тома. Повторы не добавляли строк, unknown сохранялся, рассчитан точный отпечаток истории. Тестовый сервер остановлен. Отчёт в data/check-runs/news-d10-retention-growth-local.json. Это проверка лимита, физической очистки и новой операции восстановления здесь не было.

## 1.3.892 — 2026-12-06, Europe/Moscow

- D10–D11. После 29 циклов NEWS остановленный одноразовый PostgreSQL 16.15 восстановлен из физической копии на другом локальном порту. Сошёлся отпечаток всей истории; четыре повторных наблюдения не добавили строк, триггер отказал при попытке изменить восстановленную историю. Копия заняла 7128976 байт, открытый архив удалён, обе БД остановлены. Квитанция в data/check-runs/news-d10-retention-growth-restore-local.json. Проверка не применяла очистку и не запускала A22-N.

## 1.3.893 — 2026-12-06, Europe/Moscow

- A22-N. На VM113 закреплённые образы NEWS poll и prepare проверены в обязательном режиме storage admission. Оба отказали при отсутствии снимка, политике dry-run, снимке другого экземпляра и несовпадении закреплённого SHA политики. Все восемь проверок прошли без сети; тестовые контейнеры удалены. Квитанция в data/check-runs/news-ru-vm113-a22n-storage-negative-required.json. Утверждённая политика и A22-N ещё не запущены.

## 1.3.894 — 2026-12-06, Europe/Moscow

- E3. На одноразовой PostgreSQL 16.15 четыре API NEWS/recipes/finance/trend-media использовали свои роли. Все четыре собственные правки сохранены в паузе, все 12 перекрёстных HTTP-записей вернули 404, прямой SQL изменил ноль чужих строк. Отпечаток восьми ревизий после отказов совпал. Тестовый сервер остановлен. Квитанция в data/check-runs/e3-four-profile-write-isolation-postgres.json. Проверка выполнена через ASGI TestClient и PostgreSQL, четыре отдельных Compose-стека здесь не запускались.

## 1.3.895 — 2026-12-06, Europe/Moscow

- E3. После перезагрузки VM113 read-only сверка четырёх существующих тестовых API 0.15.28 подтвердила четыре собственных HTTP 200 и 12 перекрёстных HTTP 404. Профили на паузе, адресатов нет. Сверены девять внутренних сетей и четыре раздельных редакционных тома PostgreSQL. Postiz UI этих тестовых стеков остаются остановлены. Квитанция в data/check-runs/news-ru-vm113-e3-four-api-readonly-post-reboot.json. Конфигурация и данные не менялись.

## 1.3.896 — 2026-12-06, Europe/Moscow

- D11. На VM113 из опубликованного снимка 126fb6d без сети собран образ storage-governance 0.15.28, image ID e612fe5986b8. Сверены SHA файлов контекста и модуля UUID внутри образа, проверены CLI и доступность findmnt. Временный контекст удалён, состав контейнеров не изменился. Квитанция в data/check-runs/news-ru-vm113-d11-storage-image.json. Образ пока не закреплён доверенной политикой наблюдения и не развёрнут.

## 1.3.897 — 2026-12-06, Europe/Moscow

- D11. На VM113 новый образ storage-governance 0.15.28 измерил свободные байты, inode и занятые блоки в двух read-only bind mounts на разных реальных томах. Сборщик запущен под UID 10001 без сети и Docker socket, две ссылки на один файл учтены как один inode, неверный device ID отклонён. Временные каталоги удалены. Квитанция в data/check-runs/news-ru-vm113-d11-container-volume-usage.json. Измерялись синтетические файлы; подписанная политика и A22-N ещё открыты.

## 1.3.898 — 2026-12-06, Europe/Moscow

- D11. На VM113 новый образ storage-governance прошёл сквозную проверку с временными тестовыми ключами: проверены архив PostgreSQL и uploads, подписана граница, опубликован снимок, штатный gate разрешил синтетический сбор. После повреждения тестового архива support и readiness исчезли, прежние байты снимка сохранились. Временный стенд удалён. Квитанция в data/check-runs/news-ru-vm113-d11-signed-fixture.json. Метрики приложения и утверждение политики были тестовыми, доверенный A22-N не запускался.

## 1.3.899 — 2026-12-06, Europe/Moscow

- В E8 README сведены проверяемые результаты VM113 по внехостовому восстановлению NEWS RU, сборке и подписанию тестового снимка D11 и новой проверке Docker после перезагрузки. Перечислены квитанции и открытые условия A22-N. Изменена только документация, прогоны не перезапускались.

## 1.3.900 — 2026-12-06, Europe/Moscow

- D11. На VM113 после повреждения тестового архива восстановлены его исходные байты, заново проверена квитанция и выпущен support. Намеренно неверный SHA support не открыл сбор и сохранил предыдущий снимок. С точным SHA публикация восстановила readiness и штатный допуск синтетического сбора. Временный стенд удалён. Отчёт в data/check-runs/news-ru-vm113-d11-signed-recovery.json. Ключи и политика одноразовые, A22-N и реальные отправки не запускались.
## 1.3.901 — 2026-12-06, Europe/Moscow

- Подтверждена проверка защищённого дескриптора исполняемого файла на VM113 для NEWS RU 0.15.28: запуск исходных байтов после замены файла, отказ записи в `memfd` и отказ при несовпадении SHA-256. Windows: 37 успешных целевых тестов и один пропуск Linux-only проверки.
- Проверка выполнена на локальных `true`/`false`. Контейнеры не запускались, подписанный допуск и подтверждение хранилища для A22-N остаются необходимыми.

## 1.3.902 — 2026-12-06, Europe/Moscow

- В предпусковой проверке A22-N для 0.15.28 исправлено сравнение метаданных открытого каталога секретов. Сравнение использует результат fstat перед сохранением пары с путём.
- До правки на VM113 23 теста завершились ошибкой и 15 прошли. После правки на Windows 32 прошли, шесть POSIX-проверок пропущены. Повтор на VM113 и обязательные регрессии исправленного снимка ещё не подтверждены.

## 1.3.903 — 2026-12-06, Europe/Moscow

- В Linux-фикстуре предпусковой проверки A22-N (агент 0.15.28) устранена рекурсия mock при чтении POSIX-метаданных. Найдена повторным прогоном на VM113 после исправления доступа к fstat. Windows-проверка и diff-check выполнены. Подтверждение исправленной фикстуры на VM113 ожидается.

## 1.3.904 — 2026-12-06, Europe/Moscow

- Исправлены три POSIX-фикстуры предпуска A22-N (агент 0.15.28): учёт подменённого open в проверке dir_fd, изолированная проверка предка bind-пути и допустимый режим файла-цели ссылки. Проверки валидатора сохранены.
- До исправления фикстур на VM113 прошли 35 тестов из 38. После правки на Windows 32 прошли, шесть пропущены. Повторный Linux-прогон ещё нужен.

## 1.3.905 — 2026-12-06, Europe/Moscow

- На VM113 для предпуска A22-N (агент 0.15.28) повторно запущен полный модуль test_a22n_canonical_prestart.py с исправлениями fstat и POSIX-фикстур. Прошли все 38 тестов без пропусков.
- Журнал: `data/check-runs/news-ru-vm113-a22n-canonical-prestart-final.log`. Временный каталог удалён. Контейнеры не запускались, текущие полные регрессии начаты до этих исправлений, окно A22-N не началось.

## 1.3.906 — 2026-12-06, Europe/Moscow

- В ТЗ агента 0.15.28 уточнена целевая VM113 и имя изолированного проекта A22-N в последовательности допуска и матрице приёмки. Исторический контракт VM102 сохранён. Сверено с исполнителем VM113, окно не началось.

## 1.3.907 — 2026-12-06, Europe/Moscow

- Промпт реализации для агента 0.15.28 синхронизирован с ТЗ по целевой VM113, проекту A22-N и сохранению паузы боевого NEWS RU. Проверены идентификаторы проекта и ограничения отправки, diff-check прошёл. Изменение документационное, A22-N ещё не запущен.

## 1.3.908 — 2026-12-06, Europe/Moscow

- В синтетической финансовой фикстуре 0.15.28 добавлено разрешение читать собственный исходный C05 asset для обязательной сверки после записи. Реальные полномочия не менялись. Воспроизведено на локальном PostgreSQL 16.15. Второй сценарий требует собственной БД фактов. Повторный прогон ожидается.

## 1.3.909 — 2026-12-06, Europe/Moscow

- Подтверждена финансовая фикстура 0.15.28 на PostgreSQL 16.15. Архивный сценарий с C05 прошёл в прогоне с пятью успешными тестами. Сценарий точной синтетической котировки прошёл в отдельном экземпляре PostgreSQL после отказа проверки ACL при совместном размещении. Оба тестовых экземпляра остановлены. Живых отправок и развёртывания Finance на VM113 не было.

## 1.3.910 — 2026-12-06, Europe/Moscow

- В E8 README добавлена сводка проверок 0.15.28 на VM113 по образам, сети, Compose, моделям и часам. Сверена с локальными квитанциями и 38 Linux-тестами. Допуск, хранилище и доступ OMV ещё открыты. Окно A22-N не началось.

## 1.3.911 — 2026-12-06, Europe/Moscow

- Документирован синтетический OpenCode RPC-тест агента 0.15.28 на VM113 с точными образами A22-N. Оба этапа подтвердили русский язык после выравнивания путей сессии тестового клиента и сервера. Очистка проверена. Полный цикл, 72-часовое окно и доставка не запускались.

## 1.3.912 — 2026-12-06, Europe/Moscow

- В E8 README зафиксирован отказ итоговой проверки синтетического черновика 0.15.28 после положительного независимого ревью: MISSING_SOURCE_LINK и CLAIM_NOT_IN_BODY. Исходная квитанция сохранена. Доставка и окно A22-N не запускались.

## 1.3.913 — 2026-12-06, Europe/Moscow

- В E8 README зафиксирован успешный новый синтетический черновик NEWS RU на точных образах 0.15.28 в VM113. Проверены независимое ревью того же хеша и отсутствие причин отказа validate_draft. Ревизия Hub не создавалась, отправок и старта A22-N не было.

## 1.3.914 — 2026-12-06, Europe/Moscow

- В E8 README добавлена проверка исходного журнала D12 VM113 для платформы 0.15.28. С OMV напрямую прочитаны 2161 запись, 2160 непрерывных интервалов и нулевой OOM. Журнал и решение владельца сохранены. Отдельная приёмка A22-N не началась.

## 1.3.915 — 2026-12-06, Europe/Moscow

- NEWS RU `translation=none` получил отдельный writer prompt для явного exact-substring контракта `claims[].text` в `body` и точной ссылки/ID исходника. Используется штатный 0.15.28 `OpenCode.generate_text()` с native session journal/receipt и одной попыткой (`max_format_repairs=0`); generic/non-RU path и fail-closed validator сохранены. Dockerfile worker копирует prompt; текущий candidate-only manifest фиксирует его source hash.
- Проверка: 7 targeted pytest passed на Python 3.12.0 / `max-postiz-agent==0.15.28`, включая RU-only prompt route, unchanged generic route, missing prompt refusal и `CLAIM_NOT_IN_BODY`; целевые `compileall` и `git diff --check` прошли. VM113 candidate image build содержит prompt SHA-256 `fcfb5348eefe9907afd67d45dd4ddeaf299762d2c0e844792d73c66b96693dee` и editor SHA-256 `3264eb601fca56594f26bdc8884e79d38e24461a924616dda8e51329437dd233` по owner report; новая синтетическая E2E ещё продолжается. Это не image authorization: E9 требует отдельно reviewed immutable image/build receipt, bound к точному prompt hash; manifest остаётся incomplete, реальные отправки не выполнялись.

## 1.3.916 — 2026-12-06, Europe/Moscow
- На VM113 добавлены ограниченные маршруты MAX к st.max.ru и api.oneme.ru.
  Через HTTPS и отдельный Chrome проверено открытие веб-клиента и публичного
  канала. Telegram через прямой маршрут получил таймаут. Bot API через
  существующий локальный Happ ответил 302, подключение прокси к VM113 не
  применено. Права отправителей и привязки целей остаются непроверенными.
- На новой синтетической ревизии агента 0.15.28 проверка дословных утверждений
  прошла, защита NEWS_SOURCE_REPRINTED оставила ревизию на проверке.
  Отправок не было. Временная сеть удалена, боевой стек на паузе.

## 1.3.917 — 2026-12-06, Europe/Moscow

- Для NEWS RU после `NEWS_SOURCE_REPRINTED` уточнён writer prompt: краткое самостоятельное резюме своими словами, дословная подстрока `claims[].text` сохраняется в body, а короткая точная `claims[].quote` используется только как evidence. Guard `reprints_news_source()` (NFKC + casefold и полная непрерывная цепочка слов) не ослаблялся; исторические ревизии не переоценивались.
- Обновлён hash в incomplete E8 runtime provenance на `013c76bfff09aaa8addbaafa7958d8ed21fa7c606e187aecf50c069b0cc25f78`. Targeted suite: 10 passed; Ruff, `compileall`, `git diff --check` прошли. Build receipt `data/check-runs/news-ru-vm113-paraphrase-build-result.json` подтверждает через QGA изолированный image VM113 на 0.15.28; fresh one-shot synthetic E2E pending. Это не acceptance и не E9 authorization, для которого нужен отдельный reviewed immutable image/build receipt bound к exact prompt SHA.

## 1.3.918 — 2026-12-06, Europe/Moscow

- Дополнительный локальный прогон полных NEWS RU/E8 модулей после уточнения prompt завершился: 74 passed / 1 skipped. Причина единственного skip — изолированная PostgreSQL для claims test не настроена. VM113 one-shot synthetic E2E ещё ожидается; production acceptance/E9 не заявлены.

## 1.3.919 — 2026-12-06, Europe/Moscow
- На VM113 через штатный HTTPS API реестра закреплены два физических
  адресата SPB News 24/7 за `news-ru-production-vm113`: MAX
  `-82060464672925` и Telegram `-1005664639980`. Для обоих получен 201,
  повторное чтение подтвердило ровно эти ID. Ревизия, пауза профиля и сбора
  сохранены, активных отправок и новых dispatch нет.
- Права отправителей не подтверждены. API настройки транспорта вернул
  `POSTIZ_NOT_CONFIGURED` при регистрации выключенного Telegram-маршрута.
  В BFF нет загруженных транспортных целей и разрешённых MAX-каналов.
  Профильная схема 0.15.28 требует хранить физические привязки отдельно
  от настроек paused-профиля. Публикаций не было.

## 1.3.920 — 2026-12-06, Europe/Moscow
- Для SPB News 24/7 создан выделенный Telegram-бот
  @spb_news_24_7_postiz_bot. Секрет сохранён в приватном локальном файле.
  Bot API getMe, getChat и getChatMember подтвердили ID адресата,
  администратора и право публикации. Независимый флаг управления личными
  сообщениями снят. API оставляет обязательный для администратора
  can_manage_chat и разрешённый can_post_messages.
- В веб-сеансе MAX на рабочей станции виден редактор поста точного канала.
  Owner Browser у нового NEWS RU в VM113 вернул 404 после аутентификации.
  Действующий login unit относится к другому каталогу конфигурации.
  Postiz API-ключ в настройках экземпляра отсутствует. Маршрут Telegram
  из VM113 и права MAX-сессии самого экземпляра ещё не проверены.
  Транспортные цели остаются выключенными, публикаций не было.

## 1.3.921 — 2026-12-06, Europe/Moscow

- На VM113 в изолированном Linux-контейнере 0.15.28 прошёл весь модуль
  create executor: 15 тестов. Новый тест проверил реальные запечатанные memfd,
  удерживаемый inode отдельного Unix-сокета и передачу трёх дескрипторов
  дочернему процессу. Тестовый CLI сверил SHA и выполнил GET по синтетическому
  сокету. Реальный Docker socket не подключался, проверка допуска выполнена
  отдельно. Штатный запуск VM113 остаётся закрытым.
- Отдельный изолированный PostgreSQL-прогон подготовщика 0.15.28 на VM113
  прошёл без пропусков: 32 теста, включая фиксацию попытки до модели
  и сохранение unknown. Временный контейнер удалён.
- В новой сквозной синтетике проверены хеши фактических промптов подготовки и
  ревью. Ревизия 1 вновь остановлена проверкой NEWS_SOURCE_REPRINTED.
  До синтетической доставки тест не дошёл, временная сеть удалена.

## 1.3.922 — 2026-12-06, Europe/Moscow
- На VM113 в изолированном Linux-контейнере 0.15.28 прошли 53 теста
  D10–D11: формирование и публикация подписанного снимка, допуск по данным
  о хранилище, ротация резервных копий и восстановление пакета. Включены все
  10 случаев, которые Windows пропускает из-за symlink и файловых блокировок.
  Для NEWS poll fixture использован закреплённый снимок исходников 0.15.28.
  Квитанция в data/check-runs/news-ru-vm113-d10-d11-isolated-5e0ced2e309c.json.
- Тесты работали без сети на синтетических файловых данных. Политика и тома
  рабочего стека не затронуты. Приёмка длительной нагрузки и измерение
  физического освобождения места на рабочем томе остаются отдельными проверками.

## 1.3.923 — 2026-12-06, Europe/Moscow
- Повторены локальные проверки Finance и Recipes для 0.15.28. Прошёл 161
  тест обработки источников, прав, перевода, планирования и финансовых фактов.
  Один тест финансовых ролей пропущен в первом прогоне из-за отсутствия DSN.
- В отдельной PostgreSQL 16.15 прошли все 36 тестов Finance store/batch,
  включая пропущенный тест: история и конфликт оценок, запрет изменений,
  разграничение ролей чтения и записи, запрет доступа к другому экземпляру.
  Одноразовая БД остановлена. Проверка не запускала отправителя и не
  подтверждает поставщика данных или полный production Compose.
- Отчёты: data/check-runs/news-platform-e5-e6-current-local-20261206.xml
  и data/check-runs/finance-isolated-postgres-e6-recheck-20261206.log.

## 1.3.924 — 2026-12-06, Europe/Moscow
- На точной базе 0.15.28 локально прошли 213 синтетических тестов E7:
  тренды и выбор темы, проверка изображений и видео, журнал генерации и
  подготовка вариантов без права публикации. Шесть тестов базы данных в
  первом прогоне были пропущены из-за отсутствия изолированных DSN.
- В отдельной PostgreSQL 16.15 прошли 23 теста без пропусков. Повтор
  включал все шесть ранее пропущенных проверок: расчёт и replay штатной
  командой с ограниченной ролью, неизменяемая история трендов, сбор RSS
  для трёх профилей, журнал заданий медиа. Кластер остановлен.
  Отчёт: data/check-runs/e7-trend-disposable-postgres-20261206.xml.
- Прежние отдельные прогоны SD 1.5 и Wan на VM113 подтверждают генерацию
  синтетических файлов. Для полного E7 остаются утверждённые источники и
  права, сквозной маршрут от выбранной темы до проверки ассета и замер
  совместной нагрузки. Реальных публикаций не выполнялось.

## 1.3.925 — 2026-12-06, Europe/Moscow
- На текущем 0.15.28 прошли 128 целевых E4-тестов без пропусков с
  отдельной PostgreSQL 16.15. Покрыты приём RSS, неизменяемая история
  наблюдений, повторы и обновления, курсоры, восстановление опроса,
  фехтование lease, изолированный HTTPS-адаптер и состав образа сборщика.
  Проверка использовала синтетический источник и закреплённый снимок
  исходников 0.15.28. Тестовый кластер остановлен, отправок не было.
- Отчёт data/check-runs/e4-news-poll-postgres-20261206.xml. Этот прогон
  дополняет отдельные проверки A06/A07 и throughput. Длительная смешанная
  нагрузка остаётся отдельной приёмкой.

## 1.3.926 — 2026-12-06, Europe/Moscow
- На VM113 новый короткий синтетический RSS прошёл сбор, подготовку 0.15.28
  и независимое ревью. Сравнение фактического запроса, сырого результата
  и итоговых проверок показало: 31 слово в источнике, 36 в исходном
  черновике, полного совпадения исходной последовательности нет.
  Все четыре цитаты найдены в источнике, но не все поля claims[].text
  дословно входят в черновик, отсутствует точный URL. Ревизия 1 сохранена
  в review_required с CLAIM_NOT_IN_BODY и MISSING_SOURCE_LINK.
- Временная сеть удалена, синтетической доставки и реальных отправок не
  было. Квитанция сохраняет хеши и счётчики без исходного текста:
  data/check-runs/news-ru-vm113-integrated-reprint-baseline-status.json.
  Снимок памяти получен после выхода задачи и не доказывает пиковый запас
  для inference или длительную приёмку.

## 1.3.927 — 2026-12-06, Europe/Moscow
- На рабочем дереве 0.15.28 прошли 75 тестов E3 с одноразовой PostgreSQL
  16.15, без пропусков. Проверены полномочия владельца API, CAS ревизий,
  владение целями, изоляция профилей, проверки браузерного чтения и
  восстановления поиска. Временный кластер остановлен.
- JUnit data/check-runs/e3-profile-postiz-postgres-20261206.xml подтверждает
  75/75. Обёртка Windows завершилась ошибкой кодировки при выводе
  предупреждения Starlette после сохранения отчёта. Исправлен вывод
  повторно используемой локальной команды. Это регрессия контрактов и
  фикстур, без нового запуска боевого Postiz или отправок.

## 1.3.928 — 2026-12-06, Europe/Moscow
- На VM113 во время синтетической генерации на 0.15.28 измерена память
  модельного router. Пик достиг ограничения 7 ГиБ. За 27 секунд счётчик
  memory.events:max вырос с 3436 до 5255 без OOM; при втором замере
  3,11 ГиБ приходилось на анонимную память и 3,87 ГиБ на файловые страницы.
  MemAvailable гостя в тот момент составлял 8,29 ГиБ.
- Снимки в data/check-runs/news-ru-vm113-integrated-few-shot-capacity-*.
  Нужны сравнение под одной и той же синтетической нагрузкой и непрерывные
  замеры с финальным составом стека. Ограничения контейнеров не менялись,
  длительная приёмка и реальные отправки не выполнялись.

## 1.3.929 — 2026-12-06, Europe/Moscow
- На рабочем дереве 0.15.28 прошли 100 локальных тестов E2 без пропусков:
  модельный шлюз, адаптеры сети, закреплённый запуск OpenCode и llama-router,
  Docker-квитанции и восстановление supervisor. Отчёт
  data/check-runs/news-e2-runtime-recovery-current-20261206.xml.
- Дополнительная проба активного синтетического router на VM113
  связала предел 7 ГиБ с фактической конфигурацией: 2 CPU и 6144 токена
  контекста. Контейнер достиг лимита без OOM, но с повторными событиями
  memory.events:max. Код также допускает 4096 токенов. Это возможный
  параметр для сравнения на отдельной синтетике, если входы укладываются
  целиком. Текущие лимиты и Compose не менялись.

## 1.3.930 — 2026-12-06, Europe/Moscow

- Добавлены необязательные cgroup v2 лимиты, события давления, показатели файлового кеша/refault и swap в детализацию `workload_memory`; отсутствие дополнительных kernel counters сохраняет прежнюю совместимость, unlimited фиксируется явно. Документировано, как читать эти значения вместе с гостевым запасом памяти и PSI.
- Проверка: `test_capacity_observer.py` — 52 passed, 2 skipped (Docker storage/containerd проверки требуют Linux); `py_compile`, Ruff и `git diff --check` прошли. Проверка локальная; VM, Docker и NEWS draft не менялись.
- Текущий collector прочитан через QGA во время синтетической генерации на VM113. Он вернул limit 7 ГиБ, счётчик max=5778, нулевой OOM и разбивку памяти. Квитанция: data/check-runs/news-ru-vm113-current-collector-readback.json. Рабочий запуск наблюдателя не менялся.
- В изолированном Linux-контейнере 0.15.28 на VM113 прошли все 60 тестов сборщика и привязки контейнеров A22-N, без пропусков. Контейнер работал без внешней сети. Квитанция: data/check-runs/news-ru-vm113-d12-capacity-isolated-6435fc2823a8.json.


## 1.3.933 — 2026-12-06, Europe/Moscow

- Добавлен режим read-only подготовки доказательств для свежего синтетического выбора Wan в E7. Он проверяет точные ID и возраст, воспроизводит исходные квитанции и фиксирует требование новых условий для одного частного запуска. Исторический grant применяется только к исходному ID. Просроченные квитанции и существующие задания, в том числе unknown, нельзя использовать для новой подготовки.
- Целевые проверки: 29 passed, Ruff и diff-check прошли, сохранён `data/check-runs/e7-wan-fresh-preflight.xml`. Локальная одноразовая PostgreSQL 16.15 и ограниченная роль подтвердили чтение свежего выбора штатного runner без создания таблицы журнала медиа. Квитанция `data/check-runs/e7-wan-fresh-preflight-postgres.json`, PostgreSQL остановлена. Отдельная сквозная приёмка E7 остаётся открытой до закрепления условий для нового выбора на целевом тестовом стенде и проверки выходных байтов. VM и генерация не запускались.

## 1.3.934 — 2026-12-06, Europe/Moscow

- В изолированном тесте NEWS RU на VM113 воркер 0.15.28 с контрактом segments v1 подтвердил хеши обоих промптов, точную ссылку, цитату и независимое ревью. Числовая проверка вернула UNSUPPORTED_NUMBER, черновик остался review_required, сценарий не дошёл до доставки. Квитанция: data/check-runs/news-ru-vm113-integrated-segments-status.json.
- Тест вне темы «обсерватория» дал INCLUDE_TOPICS_NOT_MATCHED до модели. Для следующего отдельного теста по допущенной теме добавлена диагностика неподтверждённых числовых токенов в локальный стенд. Статус A22-N и реальные отправки не подтверждены.

## 1.3.935 — 2026-12-06, Europe/Moscow

- Полная команда scripts/check.py завершилась успешно на предыдущем рабочем снимке агента 0.15.28. Pytest: 8471 passed, 216 skipped, 0 failed. Wheel, зависимости, lint, формат, JS, Chrome и diff прошли. Отчёт: data/check-runs/20261206T003118Z-3ddbbd64/report.json.
- Пропуски включают Linux/POSIX и ограничения Windows на symlink, отдельные PostgreSQL и аппаратные проверки. Команда запущена до последних изменений NEWS RU, E7 и A22-N, поэтому для текущего набора изменений нужен новый полный прогон. Живая доставка этим отчётом не проверялась.

## 1.3.937 — 2026-12-06, Europe/Moscow

- Уточнение к 8471 passed / 216 skipped в data/check-runs/20261206T003118Z-3ddbbd64/report.json: причины пропусков относятся к Linux/POSIX API и ограничениям Windows на создание symlink либо к отсутствующей отдельной PostgreSQL. Отдельные аппаратные причины в отчёте не перечислены. Результат предыдущего снимка не изменился.


## 1.3.936 — 2026-12-06, Europe/Moscow

- Разграничены три синтетических сигнала в журнале отбора и один лицензированный оригинал в профиле частной генерации Wan. Допуск проверяет точный единственный отключённый источник и его URL, publisher, оригинал, terms и rights evidence. Существующие многоисточниковые профили не конвертируются. Новых прав на другой выбор или внешнее использование нет.
- Проверка: 38 целевых тестов, Ruff и git diff --check прошли. Точные отказы до записи в профиль и readback допустимой единичной ревизии подтверждены локально. `data/check-runs/e7-wan-exact-source.xml`. Сквозной E7 на VM и генерация не запускались.
## 1.3.938 — 2026-12-06, Europe/Moscow

- Добавлен schema-backed CLI для чтения bounded A22-N VM113 bundle из anchored directory. Он безопасно читает manifest и артефакты без symlink traversal, проверяет ограничения и SHA, затем повторно использует Ed25519/pin/expiry verifier для v2 authorization и runtime-binding. Итог намеренно неполный: signed runtime остаётся заявлением, свежих наблюдений VM113/Docker нет.
- Сохранён существующий live v2 verifier и пустой execution gate; bundle CLI не делает runtime вызовов, не меняет авторизационные журналы и не создаёт маркеры. Внеполосные trust pins по-прежнему читаются штатным verifier из фиксированного root-owned mount.
- Проверка: `test_a22n_vm113_prestart_bundle.py` и две focused группы существующего authorization suite — 21 passed / 1 skipped (Windows symlink creation unavailable); Ruff, py_compile и `git diff --check` прошли. Linux dirfd ветка и VM113 не запускались; полный acceptance не заявляется. Пакет остаётся 0.15.28.


## 1.3.939 — 2026-12-06, Europe/Moscow

- Wan fixture выполняет read-only допуск профиля до инициализации схемы и выдачи прав к журналу, затем повторяет проверку с точным CAS. Гонка ревизий останавливает запись профиля и задания. Исторический CLI и сохранённые квитанции не менялись.
- 40 целевых тестов, Ruff и git diff --check прошли. `data/check-runs/e7-wan-source-preflight-order.xml`. Сквозной E7 и генерация на VM не запускались.

## 1.3.941 — 2026-12-06, Europe/Moscow

- Второй допущенный синтетический пример NEWS RU на VM113 в образе 0.15.28 segments v1 подтвердил точные writer/verify prompt hashes, ссылку и четыре цитаты. Диагностика не нашла неподтверждённых числовых токенов. Независимое ревью вернуло accept, но полный повтор последовательности из 29 слов исходника остановлен NEWS_SOURCE_REPRINTED: review_required, без доставки. Временная сеть удалена, реальных отправок не было. Квитанция: data/check-runs/news-ru-vm113-integrated-segments-numeric-topic-status.json. Проверки публикации не менялись.

## 1.3.942 — 2026-12-06, Europe/Moscow

- На VM113 в изолированном Linux-контейнере 0.15.28 без сети и Docker socket прошли 82 теста A22-N create authorization и prestart bundle, без пропусков. Штатный POSIX root FD принимает синтетический подписанный пакет, отклоняет symlink root и права 0777 без изменений файлов. Квитанция: data/check-runs/news-ru-vm113-a22n-prestart-isolated-eaf166e1d89c.json. Сверка доверенного live runtime и допуск create/start этим прогоном не выполнялись.


## 1.3.943 — 2026-12-06, Europe/Moscow

- В E7 документации раздельно зафиксированы архивное доказательство exact SD1.5 glass-gardens selection→C05→byte QA и частичное визуальное соответствие. Условия одного частного изображения исчерпаны. Проверка повторным декодированием исходных байтов локальная; текущий runtime не использовался.
- В очередь подготовки Wan добавлен новый вымышленный оригинал G2. Нужны отдельно подтверждённые новый selection, source/terms pins, профиль одного источника и storage policy. Старый grant не переносится, grant или job не создавались. 41 целевой тест, Ruff и diff-check прошли, отчёт `data/check-runs/e7-wan-candidate-source.xml`. VM и Docker не запускались.


## 1.3.947 — 2026-12-06, Europe/Moscow

- Синтетический fixture G2 paper-moon-lanterns-v2 включён в существующий E7 selection runner как отдельный pinned набор входов. Legacy defaults сохранены. Отчёт фиксирует полную квитанцию выбора, профильную ревизию, время и три отдельных provenance hashes; video_generation_authorized=false.
- На одноразовой PostgreSQL 16.15 и exact 0.15.28 legacy и G2 прошли CAS, cross-instance RLS и restricted readback. Журнал медиа отсутствовал, БД остановлена. `data/check-runs/e7-selection-paper-moon-lanterns-v2-pg-01528.json`. 52 focused tests, Ruff и diff-check прошли, Compose проверена статически. Нужны fresh target selection, отдельные terms и приёмка модели. VM и inference не запускались.

## 1.3.948 — 2026-12-06, Europe/Moscow

- Сборщик фактов A22-N проверяет, что control network принадлежит закреплённому Compose-проекту владельца: строки com.docker.compose.project и com.docker.compose.network должны точно совпасть с owner project и ключом control. Сборка владельца управляет этой сетью; NEWS подключает её как external. Отсутствующая или чужая метка блокирует оба прохода чтения.
- Windows: 48 passed, 2 Linux-only skips (memfd, O_PATH и FD handoff), Ruff и diff-check прошли, отчёт data/check-runs/a22n-held-network-owner-labels-local.xml. До правки меток та же группа в отдельном Linux-контейнере VM113 прошла 46 тестов после переноса чистого PyYAML 6.0.3 из lock в тестовый архив; отчёт data/check-runs/news-ru-vm113-a22n-held-network-isolated-c1b05981f9ea.json. Для текущей правки нужен отдельный Linux-прогон. Допуск runtime и реальные отправки не выполнялись.
## 1.3.949 — 2026-12-06, Europe/Moscow

- Новые NEWS RU `draft`/`translation_mode=none` используют versioned prompt `news-ru-draft-segments-v2` (`NEWS_RU_DRAFT_V2.md`, immutable normalized SHA-256 `2c5b89e3d07e13c165a079c102201fe811e6ea742fb56accd290a5aef5ca0ea5`). Few-shot показывает краткий самостоятельный пересказ с точными короткими цитатами и дословными числовыми токенами `2,4`/`2027`; неподтверждённые добавления не вносятся. Детерминированная проекция, `NEWS_SOURCE_REPRINTED`, `UNSUPPORTED_NUMBER`, права и независимый review остались прежними.
- Exact replay маршрутизируется по version marker: v1 сохраняет старый prompt-файл и оба старых pins; v2 привязан к новому draft pin и по-прежнему к независимому verify pin. Legacy rows без новых markers и старые ревизии воспроизводятся прежним кодовым путём; межверсионная пара draft/review отказана.
- Candidate-only provenance обновлён для v2, runtime input list и `Dockerfile.news-prepare` включают отдельный prompt. Текущий E3 README hash синхронизирован только в offline candidate inventory. Исторический VM113 source bundle и approved snapshots оставлены без изменений; общий manifest остаётся incomplete и execution не разрешает.
- Проверки: NEWS RU focused — 142 passed / 1 skipped из-за отсутствующей isolated claims PostgreSQL; candidate manifest/offline Compose — 3 passed; v2 example и editor/replay — 3 passed. Отдельный PostgreSQL 16.15 `editorial_news_claims_test` — 87 passed / 0 skipped, `data/check-runs/news-ru-segments-v2-postgres-20261206-disposable.xml`. Ruff, py_compile и diff-check прошли. Локальная задача не запускала VM/контейнеры/публикации, version 0.15.28.


## 1.3.950 — 2026-12-06, Europe/Moscow

- Отдельный G2 standby режим готовит одну свежую квитанцию выбора в новых детерминированных disposable клонах. Явные точные seed и роли проверяются read-only, scope без данных или media journal. Частично созданное состояние сохраняется, отказ на занятом clone ID не переиспользует его.
- Exact 0.15.28 / PG16.15 доказаны restricted post-exit readback и повторное чтение digest, отказ на occupied ID и отсутствие media journal, no sends. 45 focused passed, включая обязательные явные host/port/user/database; 1 DB skip покрыт отдельным legacy CLI PG прогоном. Ruff и diff-check прошли. `data/check-runs/e7-selection-paper-moon-lanterns-v2-standby-pg-01528.json`. Для фактического окна нужен постоянный disposable test PostgreSQL; VM/Docker/video не запускались.

## 1.3.951 — 2026-12-06, Europe/Moscow

- VM113, изолированный NEWS RU на агенте 0.15.28, образ sha256:35040ccf20dfad01f953331daf438119abcab85348179a28983ab91abc26557b. Новый синтетический RSS прошёл классификацию, черновик segments v2 и независимое ревью. Точная ссылка, 4 цитаты и числовая проверка подтверждены; полного копирования нет. Оба транспорта подтвердили по одной доставке через синтетическое чтение для ревизии 1; повтор отклонён, переводов и реальных отправок 0. Изолированная сеть удалена.
- Квитанция: data/check-runs/news-ru-vm113-integrated-segments-v2-status.json, SHA-256 c5994cf6ec696d882de17d6f3e742865220ef5a81917f039d818919a04b65320. Это один сквозной цикл. 72-часовой A22-N и production E9 не выполнялись.

## 1.3.952 — 2026-12-06, Europe/Moscow

- Повтор на VM113 после проверки Compose-меток владельца: 50 passed / 0 skipped для held Docker network и create executor, включая Linux memfd/O_PATH. Изолированный контейнер 0.15.28 без сети и без Docker socket использовал только синтетические данные. Квитанция: data/check-runs/news-ru-vm113-a22n-held-network-isolated-0e15fa1f37e3.json. Живой runtime допуск, создание рабочих контейнеров и A22-N не выполнялись.

## 1.3.953 — 2026-12-06, Europe/Moscow

- На VM113 текущий read-only A22-N collector через удерживаемый Docker FD дважды прочитал демон, сеть и контейнеры. Внутренняя control network имеет ожидаемые owner/project метки, один подключённый endpoint; инвентарь владельца содержит три контейнера с учётом остановленных, новый NEWS project пуст. Исходники collector и strict JSON сверены по SHA перед исполнением.
- Локальная квитанция: data/check-runs/news-ru-vm113-a22n-held-network-live-facts.json, SHA-256 26700406e52bde1c5c901d7a8afd0133e55e911b2bd989991fc6077c5d40c7a6. Это только наблюдаемые Docker-факты с runtime_authorized=false. Owner-lock, независимый QGA receipt, mount inventory, create/start и 72-часовой A22-N этим замером не подтверждены.

## 1.3.954 — 2026-12-06, Europe/Moscow

- VM113 / 0.15.28, одна синтетическая подборка G2 в отдельном проекте `trend-synthetic-64bf71a32c09`. Запуск с явно выделенными внутренними /28 прошёл; сети, две PostgreSQL базы и профиль изолированы. Повторное чтение ограниченной ролью после завершения runner подтвердило паузу, точный selection ID `selection-127771d0f26452da119f657b603effcded5b2a6a`, квитанцию `55d38fba4071d97d2afd563cd24596f329440d5f6a66097536945fc31ed35944` и три исходных сигнала.
- Локальная квитанция `data/check-runs/vm113-e7-g2-standby-64bf71a32c09-readback.json`, SHA-256 `1e43a426880306bffbff4c5c15e376d593d3dae9d78ba970c1d4d6067c2d72a9`. Журнал медиа отсутствует, права на генерацию не выданы, отправок 0. Стенд сохранён для следующего этапа E7. Первый отказ автоматического выделения сети не повторялся и сохранён отдельно.

## 1.3.955 — 2026-12-06, Europe/Moscow

- На VM113 повторно вычислены SHA-256 и размеры всех трёх закреплённых Wan файлов, суммарно 9 828 025 775 байт. Совпало с pin.json. Локальная квитанция `data/check-runs/vm113-e7-g2-wan-artifact-rehash.json`, SHA-256 `43725a8487e356e94410e1820f2715d7099582543d1b366c95f410c409d9add1`. Существующие файлы прочитаны без записи. Новый runtime storage допуск, модель и отправки не запускались.

## 1.3.957 — 2026-12-06, Europe/Moscow

- На VM113 из текущих исходников на закреплённой базе 0.15.28 собран обработчик Wan с отключёнными сетью сборки и pull. Образ sha256:347e4f1ce043f493501beb887201a167b08363f8bd2e05ce854858e954009fb3. В одноразовом контейнере без сети импортированы video runner и storage admission, сверены четыре файла с build context.
- Квитанция `data/check-runs/vm113-e7-g2-wan-worker-build-result.json`, SHA-256 `8d68b65d8203b967a16b82609180bb4d80dd1436ff3af3453966fcb59e6ecb00`. Генерация, допуск конкретного профиля к хранилищу и отправки не запускались.


## 1.3.956 — 2026-12-06, Europe/Moscow

- Закреплён авторский exact G2 grant на один private synthetic Wan результат. Отдельный preview проверяет pinned selection/score/source/terms и один disabled canonical publisher в новой paused fixture БД. Трёхсигнальный standby остаётся доступен read-only без конфигурационных изменений.
- 55 локальных целевых тестов и Ruff/diff-check прошли, отчёт `data/check-runs/e7-g2-private-preview.xml`. Исторический путь сохранён. Signed storage, модельные файлы и разрешение runtime ещё не подтверждены; preview не создаёт job и не обращается к провайдеру. VM и отправок не было.

## 1.3.960 — 2026-12-06, Europe/Moscow

- VM113 / 0.15.28. У исходного запуска G2 отсутствовал трендовый fixture module; ошибка подтверждена отдельным импортом без сети. Сохранены исходный журнал, тестовая сеть и PostgreSQL. Исправленный архив сверили, а однократное продолжение подтвердило пустой каталог перед bootstrap и не изменяло standby выбор.
- На отдельной БД прочитан точный профиль назначения на паузе с одним выключенным источником. Штатный read-only preview связал выбор, версию профиля, хеши исходника, условий и Wan workflow. Результат private_video_preview_only, runtime_authorized=false, publishable=false, submit_count=0, external_sends=0. Квитанция `data/check-runs/vm113-e7-g2-destination-44b723ef500a-status.json`, SHA-256 `72d03eeb228213096e0386490631bee88896b92d1eb3e3278d995f3a3ae78043`. Модель и проверка допуска хранилища не запускались.

## 1.3.961 — 2026-12-06, Europe/Moscow

- На VM113 сделан pg_dump отдельной БД назначения G2, 31 987 байт, хеш сверён после записи на отдельный ext4. Резервная копия восстановлена в одноразовом PostgreSQL 16.15 без сети. Сверены ревизия, хеш конфигурации, пауза, отсутствие адресатов, запись одной команды, RLS и привилегии ограниченной роли с исходной БД. Одноразовый контейнер остановлен.
- В первой проверке исправлено ошибочное ожидание отсутствия UPDATE на таблицу instances: роль может обновлять свои строки под RLS, удалять исторические ревизии ей запрещено. Успешный прогон восстановил тот же архив. Квитанция `data/check-runs/vm113-e7-g2-destination-backup-restore.json`, SHA-256 `e6b36bf4f1766b326d30f53faf2cfc817491b02946f2a1c961bc2dc8b6a56e39`. Это только восстановление БД назначения, без C05, медиа, runtime admission и отправок.

## 1.3.962 — 2026-12-06, Europe/Moscow

- На VM113 через QGA точный guest capacity collector по SHA исходников подтвердил три закреплённых UUID файловых систем и разные устройства для NEWS, Docker и containerd. Boot ID совпал с ранее сохранённой квитанцией held Docker. Квитанция `data/check-runs/news-ru-vm113-a22n-qga-mount-live-facts.json`, SHA-256 `2f4447db537268eda9c48f9cce5db2953750c39a62aff1251a0671d4e2cb969a`.
- Это разовый read-only замер через QGA. Он не заменяет свежую подписанную сквозную связку независимого наблюдателя и не разрешает A22-N create/start. Конфигурация и отправки не менялись.

## 1.3.963 — 2026-12-06, Europe/Moscow

- Добавлен `deployment/e7/trend_storage_preflight.py`: read-only byte-level проверка instance-scoped `storage-policy-v2`, подписывающего ключа, collector config SHA, полного набора девяти компонентов, volume/PostgreSQL mapping и readiness plan. Результат неизменно candidate-only; live snapshot, support, mount counters и model admission остаются непроверенными.
- Добавлен `deployment/e7/G2_STORAGE_PREFLIGHT.md`: порядок backup/restore, PostgreSQL/WAL, C05/raw, readiness четырёх critical services и ограничения для отсутствующих Postiz/Temporal/search компонентов. VM113 destination DB restore квитанция остаётся ограниченной control DB; её нельзя считать media/C05 support evidence. Целевой набор: 7 passed; Ruff, py_compile и `git diff --check` прошли. Только пакет 0.15.28, без новых VM/runtime действий или отправок.

## 1.3.964 — 2026-12-06, Europe/Moscow

- На VM113 в отдельной PostgreSQL 16.15 `e7_media_g2_64bf71a32c09_fixture` штатный initialize из образа 0.15.28 создал пустой журнал медиа. Схема 1 с закреплённым DDL SHA, 0 заданий и событий. Контейнер без сети и открытых портов; PUBLIC CONNECT и доступ к схеме закрыты, роль обработчика не создавалась.
- Квитанция `data/check-runs/vm113-e7-g2-empty-media-schema.json`, SHA-256 `2fd4a8989593c7bc327007761969f5a7dc2c579089da0084994d33e7610769c3`. Очередь, администраторский допуск к хранилищу и отправки не активировались.
## 1.3.965 — 2026-12-06, Europe/Moscow

- E7 candidate-only storage preflight rejects component paths equal to a volume mount, duplicate paths, and ancestor/descendant aliases using canonical `PurePosixPath` checks without filesystem access. Distinct layouts remain valid.
- Checks: `test_trend_storage_preflight.py` — 10 passed; Ruff, `py_compile`, and `git diff --check` passed. Runtime admission stays `not_assessed`; no VM/Docker/runtime or model authorization was performed. Applicability evidence for absent services remains unsupported.

## 1.3.966 — 2026-12-06, Europe/Moscow

- На VM113 пустой журнал медиа G2 (PostgreSQL 16.15) выгружен на отдельный ext4 и восстановлен в одноразовом контейнере без сети. Сверены SHA схемы 1, два триггера неизменяемости, 0 заданий/событий и отсутствие PUBLIC CONNECT / schema grants. Исходная БД осталась пустой, контейнер восстановления остановлен.
- Первичная проверка ACL уточнена: ожидается отсутствие PUBLIC CONNECT, а не отсутствие временных таблиц у PUBLIC. Квитанция `data/check-runs/vm113-e7-g2-media-backup-restore.json`, SHA-256 `8a20dd124870692d6efc070d9de96375ba4aec7b7b1964c969a9d9e803720504`. Это только восстановление пустой media DB; C05, допуск хранилища и генерация ещё не проверены.


## 1.3.967 — 2026-12-06, Europe/Moscow

- G2 private preparation получила read-only интерфейс signed required storage v2, locked exact preview, локальный Wan backend pin и аудит отдельного media журнала. Existing exact request, включая unknown, закрывает новый candidate. Base store без RLS не даёт разрешения на запись. Held marker не допускается к runner model/transport path.
- 71 focused тест, Ruff и git diff --check прошли. `data/check-runs/e7-g2-held-preparation.xml`. Исторические snapshots и отправки не менялись. Media grants, prepare job и runtime promotion не выполнены, VM и Docker не запускались.

## 1.3.968 — 2026-12-06, Europe/Moscow

- На VM113 C05 dry-run скопировал один 69-байтный синтетический объект из отдельного hot store на архивный ext4 другого устройства. Подтверждены exact revision, манифест, sealed import, SHA исходных и прочитанных из архива байтов; исходник сохранён, purge не вызван. Контейнер 0.15.28 работал без сети, использованы действующие C05 методы и helper.
- Квитанция `data/check-runs/vm113-e7-g2-c05-physical-archive-dry-run.json`, SHA-256 `bfffc04eca9f331835c1a055f4be287b3ada049a6c7aa3ea01f33cbb6e29b8af`. Это проверка двух C05 store, не HTTP/S06 readiness, signed storage admission или модельный вывод.

## 1.3.969 — 2026-12-06, Europe/Moscow

- На VM113 образ C05/S06 собран офлайн на 0.15.28, SHA-256 образа 6ff2bc983a730d3b60b85bb8cc4be244a03d9124414979f1c65d283a51c6f78c; три файла модуля сверены с текущими исходниками. На отдельном G2 hot store одноразовый S06 с локальным ключом теста вернул HTTP 200 /health/live и /health/ready по loopback.
- Квитанция `data/check-runs/vm113-e7-g2-c05-s06-loopback-health.json`, SHA-256 `9d5a86b4f4a069ca0e3dd843f74f1a61fc0c5e581744b58de78eb73b639e8869`. Служба была без сети и опубликованных портов, после пробы остановлена. Это проверка конкретного образа и store, без текущего рабочего S06 допуска, модели или отправок.


## 1.3.970 — 2026-12-06, Europe/Moscow

- Точная G2-пара instance/request теперь блокирует execution независимо от marker в snapshot. Чужие jobs сохраняют прежний путь; exact unknown не меняет состояние и не вызывает provider. DDL и Docker состав зависимостей сохранены.
- 81 целевой тест и Ruff/diff-check прошли, `data/check-runs/e7-g2-exact-scope-hold.xml`. VM и Docker не запускались.

## 1.3.971 — 2026-12-06, Europe/Moscow

- Синхронизированы SHA-256 исходника гостевой пробы A22-N в обоих загрузчиках. Проверка точных байтов сохранена, pin второго модуля VM113 совпал и сохранён. Локально 545 тестов A22-N прошли, 20 пропущены из-за возможностей POSIX/Linux и прав на symlink в Windows. JUnit: data/check-runs/a22n-current-local-pins-20261206.xml. Развёрнутые наблюдатели и VM не менялись, 72-часовой прогон не стартовал.

## 1.3.972 — 2026-12-06, Europe/Moscow

- Текущие закреплённые модули пробы A22-N прочитали одну реальную выборку из VM113 через SSH с проверенным ключом PVE и QGA. Два модуля загружены в память; парсер принял PSI, swap и идентичность раздельного хранилища. Квитанция data/check-runs/a22n-vm113-current-capacity-single-probe.json, SHA-256 693286f833c969e1d1cf93b2ebfae478394bedcc0469819f08d41f6d5cffcf00. Локальные D12/Capacity тесты: 111 прошли, три пропуска Windows (symlink и два Linux-зависимых теста). Разовая read-only проба не является запуском OMV или 72-часовой приёмкой.
## 1.3.973 — 2026-12-06, Europe/Moscow

- Реализован offline evidence verifier для узкого G2 reduced-topology applicability: раздельно подписанные declaration и полная container inventory привязаны к signed policy/collector, точным source/Compose hashes, instance/project и ожидаемым host/daemon. Только фиксированные service mappings для отсутствующих Postiz/Temporal/search; drift, stale/incomplete inventory, extra services/containers и присутствующие компоненты fail closed.
- Это candidate-only evidence: verifier не меняет collector/publisher, не выдаёт admission, не подменяет все девять component metrics или readiness четырёх critical services. Job API video-route и durable attempt journal остаются `not_assessed`; generic S04 `/health/ready` не засчитывается. Реальные owner pins/receipts и live wiring отсутствуют.
- Проверки: `test_trend_storage_preflight.py` + `test_trend_storage_applicability.py` — 20 passed; Ruff, `py_compile`, `git diff --check` прошли. Version 0.15.28; VM/Docker/runtime не запускались.


## 1.3.974 — 2026-12-06, Europe/Moscow

- G2 held request получил exact INSERT-only store path и перевод immutable deadline в datetime. Задействованы существующие normalization/advisory/unique constraints; старые generic paths сохранены. Exact reader/writer scope, effective role, forced RLS и pin hash обязательны; runtime entrypoint не добавлен.
- Disposable PG16.15 proof подтвердил ровно один INSERT при гонке, effective-role deny, чужие job/events скрыты и unknown read-only. Legacy DB suite 7 passed, PostgreSQL остановлена. `data/check-runs/e7-g2-media-insert-only-local-pg16.json`. Focused 61 passed/1 DSN skip покрыт отдельной PG проверкой. Ruff/diff-check прошли. Нет live grants, VM, Docker или provider calls.

## 1.3.975 — 2026-12-06, Europe/Moscow

- Сверены идентификаторы API и UI из квитанции четырёхпрофильного E3 на VM100 со всеми локальными Docker image ID VM113. Ни один точный ID не присутствует. Квитанция data/check-runs/e3-vm113-vm100-exact-image-readback.json, SHA-256 db5e6ae7e211aad7006465c11073144c57e69167d3ddfcbd0bbcfe84c333322f. Импорт и браузерная проверка не выполнялись, Docker проверен только на чтение.

## 1.3.977 — 2026-12-06, Europe/Moscow

- Квитанция VM100 хранит OCI descriptor ID, а VM113 с overlay2 показывает config ID. Установлено точное соответствие дескрипторов конфигурациям по 123 проверенным OCI-объектам. До импорта на VM113 уже совпадают четыре зависимости (PostgreSQL, Redis, Temporal и Elasticsearch), включая ОС, архитектуру и порядок слоёв. Образы API и Postiz отсутствуют. Квитанция data/check-runs/e3-vm113-classic-image-store-preload.json, SHA-256 7baf13a15b1e77ca38c9e3f9eab651439a1b3d8f5a534fd3a32920267342dad5. Архив содержит шесть образов без тегов; объём распакованных gzip-слоёв 10 614 542 336 байт. Docker проверялся только на чтение.


## 1.3.976 — 2026-12-06, Europe/Moscow

- G2 prepare сверяет фактические точные PostgreSQL predicates для обеих таблиц и их scoped SELECT, владельцев, роль и полный column ACL. Согласованный SHA берётся только из independently installed DB policy, без аргумента caller. Неожиданные permissive/foreign policies отклоняются.
- 66 focused passed / 1 DSN skip, отдельный disposable PostgreSQL16.15 proof с изменениями policy/owner/ACL и legacy 7 passed. Ruff и diff-check прошли. `data/check-runs/e7-g2-media-exact-policy-local-pg16.json`. Runtime caller, grants, VM, провайдер и отправки не запускались.

## 1.3.978 — 2026-12-06, Europe/Moscow

- На отдельный том VM113 перенесены schema-only dump Postiz 2.26.0 (188 076 байт, SHA-256 1bc7c2caf0bd811991561a95254df3752f00e2ce77cb4ce2c753fe30f58e2291) и проверенная карта OCI descriptor/config IDs (SHA-256 323c42dfb6e7223208978fddc3862b9b4adee5ff46667234bc8f37fe9020c2f6). После передачи оба хеша сверены в госте. База и браузер не запускались.

## 1.3.979 — 2026-12-06, Europe/Moscow

- На VM113 schema-only архив Postiz 2.26.0 восстановлен в одноразовой PostgreSQL без сети. Сверен нормализованный SHA-256 схемы 7d96160c4897cc79585b5d4a18949f5450007ac086290f4a5d221d471572945a, все 88 таблиц public пусты. Контейнер удалён, рабочие БД не подключались. Квитанция data/check-runs/e3-vm113-postiz2260-schema-restore.json, SHA-256 8287b8ddd45b18ff960591f27ed0199d40278cf34ab4f3a2bbcbbe6d6f601491. UI/API не запускались.


## 1.3.980 — 2026-12-06, Europe/Moscow

- В G2 fixture event INSERT writer не может задать recorded_at. Точная column ACL сохраняет SELECT, а хронология использует PostgreSQL DEFAULT. Добавлен opt-in disposable PG16.15 regression с явным запрещённым timestamp и проверкой настоящего времени события.
- Локальный PG16.15 — 13 passed вместе с legacy suite и повтор exact RLS proof с 12 legacy тестами, контейнеры не использовались, БД остановлены. `data/check-runs/e7-g2-recorded-at-local-pg16.xml`. Focused 66 passed/2 DSN skips, Ruff и diff-check прошли. Live grants, VM, провайдер и отправки не трогались.

## 1.3.981 — 2026-12-06, Europe/Moscow

- Точный архив шести образов E3 передан на /srv/editorial-containers/e3-vm113-archive-8e805475e9d55def на VM113. 3 102 973 143 байта, SHA-256 8e805475e9d55def62b6482f2542575aea620de53f2414dc5ca5168dc856f89d. Манифест и архив повторно хешированы в госте и завершены под окончательными именами. Это подтверждает перенос, проверка Docker и браузера отдельна.

## 1.3.982 — 2026-12-06, Europe/Moscow

- На VM113 импортирован архив E3 без тегов. Для всех шести образов совпали config ID, ОС, архитектура и порядок слоёв; существующие теги сохранились. Квитанция data/check-runs/e3-vm113-import-verified-20261206.json, SHA-256 1233ab283ca3f0d154c572770dd00bbd5483e629c1a254e13394cbe729b9457a. Браузерная приёмка отдельно.
- Полная локальная проверка снимка 0.15.28, взятого до последних исправлений G2/A22-N: 8471 passed, 216 skipped, ошибок нет. Пропуски обусловлены POSIX/Linux, Windows symlink и отсутствием opt-in PostgreSQL. Отчёт data/check-runs/20261206T020506Z-dd492158/report.json, SHA-256 487c8557dd6aa31e4bec8d1dc0c921f85abfc7d0f34c10acff0a4a1538943f2d.

## 1.3.983 — 2026-12-06, Europe/Moscow

- Для проверки браузера E3 на VM113 отдельно подтверждён локальный тестовый образ sha256:0cda862f6394659a78564b50cf5688c0e2c6c9bc16bb11ebb434d04797510dd0: агент 0.15.28, Playwright 1.63.0, Google Chrome 157.0.8103.38. Проба запущена без сети, только для чтения. Квитанция data/check-runs/e3-vm113-import-browser-toolchain.json, SHA-256 af9e67b1694cba9a592ac7ba4628a4e13503d1206bbb8ba5f54b465875a54987. Проверены инструменты, вход и редакция профилей этой пробой не выполнялись.

## 1.3.984 — 2026-12-06, Europe/Moscow

- Точный комплект E3 Postiz 2.26.0 проверен на VM113 в одноразовой внутренней Docker-сети. Регистрация синтетического владельца, login и user/self вернули HTTP 200; владелец активирован, агент 0.15.28, одна учётная запись, ноль постов и реальных отправок. Подтверждено удаление всех тестовых контейнеров и сети. Квитанция data/check-runs/e3-vm113-postiz2260-fresh-owner.json, SHA-256 842381516a42c5da16af5d61d01ea038f813c51094b7eb98117c8cf8c1668b69. BFF и четыре профиля браузером проверяются отдельно.

## 1.3.985 — 2026-12-06, Europe/Moscow

- На VM113 импортированный API E3 запущен штатной командой version-check без сети и подтвердил ready/0.15.28. Текущий browser_probe.py доставлен в выделенный каталог E3; SHA-256 в госте совпал: aedb26df64066fa6dac27e627359c9dd4c591025818fecc37330e711504c4f87. Сценарий BFF/browser не запускался.

## 1.3.986 — 2026-12-06, Europe/Moscow

- В точном образе Postiz 2.26.0 на VM113 подтверждена собранная страница /profiles в Next.js manifest. SHA-256 исходного nginx.conf совпал с pin команды render_loopback_nginx.sh (3de8784ec0031427edd18b1e40cf7bcb8a6057441a7875ee94a2ac2a4264053a). Пробы без сети, только чтение; HTTP-маршрут BFF отдельно не проверялся.

## 1.3.987 — 2026-12-06, Europe/Moscow

- E3 README дополнен квитанциями импорта Postiz 2.26.0, восстановления схемы и входа на VM113. Node contract/build: 136 прошли, пропусков нет. Полный сценарий BFF и четырёх профилей браузером остаётся открытым.

## 1.3.988 — 2026-12-06, Europe/Moscow

- Chrome 157.0.8103.38 на VM113 запущен через Playwright в отдельном контейнере 0.15.28 без сети. Подтверждена доступность заголовка в DOM локальной data-страницы. Квитанция data/check-runs/e3-vm113-browser-execution.json. Авторизация и BFF этой проверкой не затрагивались.

## 1.3.989 — 2026-12-06, Europe/Moscow

- На VM113 точный импортированный API E3 штатно инициализировал пустой реестр профилей v5 на одноразовой PostgreSQL. Таблица instances пуста. Контейнеры работали без внешней сети через общий приватный loopback, после проверки удалены. Квитанция data/check-runs/e3-vm113-imported-control-init.json. Роли профилей и BFF этой проверкой не затрагивались.

## 1.3.990 — 2026-12-06, Europe/Moscow

- Без сети сверены параметры команды profile-control-role-init в импортированном E3 API на VM113. Подтверждены отдельные DSN для административной, API, poll и metrics ролей и штатные производные имена для e3-vm113-fresh-news. Квитанция data/check-runs/e3-vm113-import-registry-role-contract.json. Роли на этом шаге не создавались.

## 1.3.991 — 2026-12-06, Europe/Moscow

- На одноразовой PostgreSQL VM113 штатный E3 API 0.15.28 создал отдельные API, poll и metrics роли для тестового NEWS. Все три имеют LOGIN без superuser, BYPASSRLS, CREATEDB и CREATEROLE. Контейнер удалён, рабочие роли не менялись. Квитанция data/check-runs/e3-vm113-imported-control-roles.json. BFF и браузер ещё не участвовали.

## 1.3.992 — 2026-12-06, Europe/Moscow

- Штатный renderer подготовил loopback nginx для E3 на VM113, SHA-256 17602841ed3379fa73a7e48ec7d6bae58cf276a7bcfcdffd9e7da3b5a6d5e8e4. nginx -t прошёл в контейнере без сети с отдельным tmpfs для логов. Конфигурация только для будущего тестового контейнера, действующие сервисы не менялись.

## 1.3.993 — 2026-12-06, Europe/Moscow

- Штатный prepare_instance_root подготовил чистый e3-vm113-fresh-news на 0.15.28 из закреплённого source archive, с пустыми источниками и целями. Все 24 файла переданы на выделенный том VM113 и проверены по SHA-256. Квитанция data/check-runs/e3-vm113-fresh-news-root-stage.json. Тестовый профиль ещё не создан.

## 1.3.994 — 2026-12-06, Europe/Moscow

- На VM113 импортированный E3 API 0.15.28 выполнил editorial-db-init для подготовленного NEWS. Подтверждены готовность и 40 таблиц одноразовой PostgreSQL. Первый запуск отклонил неверное имя роли; повтор использовал штатную роль editorial. Контейнер и сеть удалены. Квитанция data/check-runs/e3-vm113-imported-app-init.json.

## 1.3.995 — 2026-12-06, Europe/Moscow

- Подготовлены чистые корни recipes, finance и trend-media на 0.15.28. На выделенном томе VM113 сверены SHA-256 всех 72 файлов; источники и цели пусты. Квитанция data/check-runs/e3-vm113-secondary-roots-stage.json. Контейнеры этих профилей не создавались.

## 1.3.996 — 2026-12-06, Europe/Moscow

- Точные образы E3 на VM113 отдельно инициализировали редакционные БД recipes, finance и trend-media. Для каждой подтверждены готовность и 40 таблиц PostgreSQL. Временные БД и сети удалены. Квитанция data/check-runs/e3-vm113-secondary-app-init.json. Сетевой сценарий BFF и браузер остаются отдельной проверкой.

## 1.3.997 — 2026-12-06, Europe/Moscow

- Для одноразовой Postiz БД подготовлена read-only сверка привязки BFF к единственному активному .invalid владельцу с действующим SUPERADMIN и нулём публикаций. SQL доставлен на VM113 и проверен по SHA-256 5b55326db811672170e31df990af1aef2519091876777286d345f2491d94127a. Запрос не запускался и не подключался к рабочей БД.

## 1.3.998 — 2026-12-06, Europe/Moscow

- Проверка изоляции E3 теперь отклоняет публикацию портов на хосте Docker, включая loopback-привязки, фактические и настроенные port bindings и автоматическую публикацию. Обычный EXPOSE без host binding допустим. 10 целевых тестов прошли; git diff --check чист. На VM изменения не развёртывались.

## 1.3.999 — 2026-12-06, Europe/Moscow

- Для четырёх свежих E3 профилей подготовлен BFF read-only cross-profile probe: один свой paused профиль, три чужих 404 INSTANCE_UNKNOWN на каждого синтетического владельца. Синтаксис Node проверен; копия на VM113 совпала по SHA-256 28ab900e99606696ab5980525217bf2c39a34a075b1ee5a8c206aa0881c5f50f. Вход и BFF-запросы этой пробой ещё не выполнялись.

## 1.3.1000 — 2026-12-06, Europe/Moscow

- Уточнено соответствие config ID Postiz VM113 и OCI-дескриптора в E3 README. Версия 2.26.0 подтверждена по OCI-метке импортированного образа; workspace package.json использует отдельную версию 1.0.0. Контейнеры не менялись.

## 1.3.1001 — 2026-12-06, Europe/Moscow

- На VM113 одноразовый стенд NEWS связал точные образы Postiz/API, поднял отдельные БД и роли. Регистрация, login и user/self вернули HTTP 200, API готов. Подтверждены восемь контейнеров без опубликованных портов в одной внутренней сети (data/check-runs/e3-vm113-single-bff-isolation.json). Browser probe остановился до создания профиля с E3_PROFILES_UI_NOT_READY. Первый запуск ранее остановился из-за синтаксиса Docker-команды; исправлен. Публикаций не было, полный результат E3 остаётся открытым.

## 1.3.1002 — 2026-12-06, Europe/Moscow

- Диагностика E3 на VM113 подтвердила HTTP 200 для /profiles, 106 ресурсов Next.js и обоих чтений BFF, без ошибок JavaScript. Пробный runner пропустил EDITORIAL_INSTANCE_ID и EDITORIAL_INSTANCE_PROFILE в окружении Postiz. Параметры добавлены для свежего тестового NEWS; повтор запущен. Предыдущий диагностический результат data/check-runs/e3-vm113-news-bff-diagnostic.json сохранён.

## 1.3.1003 — 2026-12-06, Europe/Moscow

- E3 NEWS на VM113 прошёл браузерный login → создание paused/manual через Postiz/BFF → чтение после reload. Один PUT, одна запись и одна команда в реестре, источников, целей и внешних эффектов ноль. Ревизия sha256:64a46b2d2a126f8304e5cf1f760aeb230f3a478dffcb604d0f4bcef5df3a0c4b. Гостевой exit 0; Windows-обёртка вернула ошибку cp1251 только на печати после сохранения JSON. Квитанция data/check-runs/e3-vm113-news-bff-scoped-temporal-ready.json, SHA-256 082be4254534f5e27d25dccc4ab25395dae9e139cc5033b09dbfe18daec55d10. Тестовые ресурсы удалены. Остальные три профиля и перекрёстная матрица остаются открытыми.

## 1.3.1004 — 2026-12-06, Europe/Moscow

- На VM113 recipes прошёл браузерный login → создание paused/manual через Postiz/BFF → чтение той же ревизии после reload. Ревизия sha256:f02987fb9ffeddc026395c660551fdd1c707f991944f14cb9894ece387c8ce90, источников, целей и внешних эффектов ноль. Ресурсы теста удалены. Квитанция data/check-runs/e3-vm113-recipes-bff-rehearsal.json, SHA-256 8cb1ed87df91b68cd268487354e752f80dcfcd1c001a7b4b601007b3fc866c3c.

## 1.3.1005 — 2026-12-06, Europe/Moscow

- На VM113 finance прошёл создание paused/manual через Postiz/BFF и чтение той же ревизии в Chrome после reload. Ревизия sha256:004492bd7f2f9db997c67514836f19fac60b014db23b2938e49e3a251c23afd9. Источники, цели и внешние эффекты отсутствуют, временные ресурсы удалены. Квитанция data/check-runs/e3-vm113-finance-bff-rehearsal.json, SHA-256 aeabfd1c15610ab7c2df87c6d78293f936450491a75fe8f824b13d753178725c.

## 1.3.1006 — 2026-12-06, Europe/Moscow

- На VM113 trend-media прошёл создание paused/manual через Postiz/BFF и чтение ревизии после reload. Отдельные прогоны подтверждены для news, recipes, finance и trend-media: по одному PUT, одной записи и команде, ноль источников, целей и внешних эффектов. Тестовые ресурсы удалены. Сводка data/check-runs/e3-vm113-four-separate-browser-runs.json; изоляция четырёх одновременно существующих профилей остаётся открытой.

## 1.3.1007 — 2026-12-06, Europe/Moscow

- Для четырёхпрофильного E3 прочитаны маршруты VM113 и подсети 89 существующих сетей Docker. Найдены 13 непересекающихся /28 для control и отдельных private/BFF/fixture связей. Квитанция data/check-runs/e3-vm113-four-profile-subnet-layout.json. Выделение проверяется повторно при создании; сети на этом шаге не создавались.

## 1.3.1008 — 2026-12-06, Europe/Moscow

- E3 README синхронизирован с четырьмя отдельными браузерными квитанциями VM113. Сохранены ссылки на полные ревизии и хеши, отдельно указан незавершённый совместный тест изоляции. Проверено соответствие сводке, Docker не менялся.

## 1.3.1009 — 2026-12-06, Europe/Moscow

- Для совместного E3 подготовлена проверка одной отклонённой чужой команды NEWS → recipes с актуальной ревизией и строго синтетическим paused/manual профилем. Синтаксис Node проверен, копия VM113 совпала по SHA-256 b9cd715085723d358a9fc04ea10d7c14c34d0e9567477584792310ea2a080c19. Команда не выполнялась; проверка требует сравнения ревизии и счётчика команд после запроса.

## 1.3.1010 — 2026-12-06, Europe/Moscow

- В общем синтетическом реестре E3 на VM113 чужая команда NEWS → существующий recipes через Postiz/BFF вернула HTTP 404. Сверены актуальная ревизия recipes и точное равенство конфигураций и счётчиков команд до и после (по одной команде у обоих). Квитанция data/check-runs/e3-vm113-live-matrix-cross-write-receipt.json. Совместный прогон продолжает готовить остальные профили для матрицы чтений.

## 1.3.1011 — 2026-12-06, Europe/Moscow

- В совместимом стенде на VM113 все четыре профиля созданы браузером и прочитаны после reload; в общем реестре до перекрёстного чтения были четыре записи и четыре команды. Ошибка сценария: лишний символ в docker exec помешал запустить Node для матрицы чтений (exit 127). Контейнеры и сети первого прогона удалены. Символ убран, bash -n прошёл, повтор стартовал в новом временном каталоге matrix-launch-jzQiaGqi. Результат матрицы ещё не получен.

## 1.3.1012 — 2026-12-06, Europe/Moscow

- Точная версия Node в импортированном Postiz на VM113 прошла изолированный запуск скрипта матрицы на 4 синтетических владельцах и 12 ожидаемых 404. Fetch подменён локальными ответами, сеть отключена. Квитанция data/check-runs/e3-vm113-cross-bff-node-offline.json. Это проверка запуска и разбора ответов, живая матрица остаётся отдельной.

## 1.3.1013 — 2026-12-06, Europe/Moscow

- Независимая offline-проверка Compose 5.5.1 подтвердила 17 конфигураций матрицы E3: общий control и по четыре конфигурации для четырёх профилей, с точными образами и нулём опубликованных портов. Созданы чистые корни 0.15.28 под точные Compose instance ID, по 24 файла, без источников и целей. Живой Compose не запускался.

## 1.3.1014 — 2026-12-06, Europe/Moscow

- Четыре чистых каталога с точными ID Compose E3 перенесены в /srv/editorial-containers/e3-vm113-matrix-20261206/roots на VM113. Сверены SHA-256 всех 96 файлов после передачи. Квитанция data/check-runs/e3-vm113-compose-matrix-roots-stage.json. Compose-контейнеры не запускались.

## 1.3.1015 — 2026-12-06, Europe/Moscow

- 27 файлов снимка Compose E3 переданы на VM113 и сверены с манифестом sha256:8d5c742b3c56735d11bdee9219ce6ddf18ae37baeb149b21b5a21f394f62f171. На штатном Linux Docker Compose 5.6.0 пройдены все 17 config-render и структурных проверок. Квитанция data/check-runs/e3-vm113-linux-compose-dry-render.json. Запуск сервисов не выполнялся.

## 1.3.1016 — 2026-12-06, Europe/Moscow

- Совместный E3 Docker-прогон на VM113 завершился exit 0. Все четыре браузерные записи и ревизии сверены, все 12 уникальных перекрёстных GET вернули HTTP 404. Реестр: 4 записи, 4 команды, внешних отправок 0. Удалены 28 профильных контейнеров, сети и временные секреты. Квитанции data/check-runs/e3-vm113-live-matrix-readback.json (d2a3d4edb06b4c76bc454061f2fb3480334b83b07b03f3d40515c7ae0b5f0996), e3-vm113-live-matrix-cleanup.json (ab940de48f6d5ae8d77233675a11f8af90a02598ef89754c27ab00734c14f699). README синхронизирован. Совместный Compose запуск остаётся отдельно.

## 1.3.1017 — 2026-12-06, Europe/Moscow

- На VM113 общий реестр E3 запущен штатным Docker Compose 5.6.0. Проверены манифест пакета из 63 файлов, версия агента 0.15.28, закреплённый образ PostgreSQL, внутренняя сеть и схема v5. Повторное чтение подтвердило здоровую БД, отсутствие опубликованных портов и ноль экземпляров до запуска профилей. Проверка каждого профиля через Compose остаётся открытой.

## 1.3.1018 — 2026-12-06, Europe/Moscow

- На VM113 штатный Compose initializer подготовил отдельные роли API, сбора и метрик для каждого из четырёх тестовых профилей E3. Все четыре запуска завершились успешно, квитанция data/check-runs/e3-vm113-compose-roles-readback.txt. Контейнеры профилей и браузерная матрица через Compose остаются открытыми.

## 1.3.1019 — 2026-12-06, Europe/Moscow

- На VM113 запущены четыре отдельные PostgreSQL E3 через Compose. Проверены рендер конфигурации, успешный штатный editorial-db-init, четыре точных имени БД, статус healthy, отдельные внутренние подсети и отсутствие опубликованных портов. Квитанция data/check-runs/e3-vm113-compose-instance-dbs.txt. Postiz UI и API экземпляров в этом прогоне ещё не поднимались.

## 1.3.1020 — 2026-12-06, Europe/Moscow

- На VM113 для NEWS в тестовом E3 запущены через Compose здоровые PostgreSQL, Redis, Elasticsearch и Temporal без опубликованных портов. Первичный запуск выявил YAML-ошибку в списках tmpfs. Изолированный overlay заменяет списки точными строками в кавычках; рендер проверен до повторного запуска. Из сверенного архива Postiz 2.26.0 восстановлены 88 таблиц схемы. Квитанция data/check-runs/e3-vm113-news-compose-dependencies.txt. Запуск Postiz и проверка браузером остаются открытыми.

## 1.3.1021 — 2026-12-06, Europe/Moscow

- На VM113 запущен закреплённый Postiz 2.26.0 для тестового NEWS E3. Проверка образа выявила отсутствие Python-зависимости httpx для вспомогательного seed-скрипта; для регистрации и входа использован встроенный Node по loopback. Обе операции вернули HTTP 200. После регистрации штатный Compose вернул закрытую регистрацию; проверены здоровый контейнер без опубликованных портов, один синтетический владелец и ноль постов. Квитанция data/check-runs/e3-vm113-news-compose-seeded.txt. Привязка API и браузер остаются открытыми.

## 1.3.1022 — 2026-12-06, Europe/Moscow

- На VM113 тестовый NEWS API 0.15.28 подключён к Postiz через выделенную внутреннюю сеть Compose. Синтетический владелец сверён read-only в Postiz PostgreSQL. Первый read-back использовал неверное имя сети; после сверки фактического имени проверены внутренняя подсеть, рендер без опубликованных портов, закрытая регистрация и HTTP 200 от API из контейнера Postiz. Квитанция data/check-runs/e3-vm113-news-compose-api.txt. Браузерная запись ещё не проверена.

## 1.3.1023 — 2026-12-06, Europe/Moscow

- На VM113 браузерный E3-прогон NEWS через Compose дошёл до создания профиля и вернул E3_PROFILE_CREATE_FAILED. Повторное чтение общего реестра показало 0 экземпляров, 0 ревизий и 0 команд. Артефакт data/check-runs/e3-vm113-news-compose-browser.txt. Причина отказа и браузерная приёмка остаются открытыми.

## 1.3.1024 — 2026-12-06, Europe/Moscow

- На VM113 диагностика NEWS E3 подтвердила 403 EDITORIAL_ORIGIN_REQUIRED: Compose задавал origin 5000, браузер использовал 14007. Изолированный финальный overlay согласовал URL с loopback 14007 при закрытой регистрации и действующей проверке Origin. Закреплённый браузерный тест прошёл: один PUT, точная ревизия после reload, paused/manual, без источников, целей и внешних эффектов. PostgreSQL подтвердил 1 экземпляр, 1 ревизию, 1 команду. Квитанция data/check-runs/e3-vm113-news-compose-browser-final.txt. Остальные профили и взаимная изоляция в Compose остаются открытыми.

## 1.3.1025 — 2026-12-06, Europe/Moscow

- На VM113 через Compose подготовлены зависимости Postiz для рецептов, финансов и тренд-медиа. Все 12 контейнеров healthy, три подсети внутренние, опубликованных портов нет. Из закреплённого архива восстановлено по 88 таблиц схемы. После запуска MemAvailable 8266540 kB. Квитанция data/check-runs/e3-vm113-compose-other-dependencies.txt. Браузерная проверка этих трёх профилей ещё не выполнена.

## 1.3.1026 — 2026-12-06, Europe/Moscow

- На VM113 браузерные сценарии E3 через Compose прошли для рецептов, финансов и тренд-медиа. Точные paused-ревизии читаются после reload; три запроса к существующему NEWS отклонены, внешних эффектов ноль. Квитанция data/check-runs/e3-vm113-compose-other-browser.txt. Общая проверка топологии выявила наследуемое из образа NOT_SECURED=true при закрытой регистрации. Приёмка сетевой топологии и полная матрица разграничения остаются открытыми.

## 1.3.1027 — 2026-12-06, Europe/Moscow

- На VM113 финальный Compose overlay снимает унаследованный NOT_SECURED с помощью null. Рендер подтверждает точный null, все четыре контейнера подтверждают отсутствие переменной и закрытую регистрацию. Проверка фактической топологии прошла для 13 внутренних сетей без опубликованных портов. В финальном режиме 4 собственных чтения вернули 200, все 12 чужих — 404, флаги Secure и HttpOnly подтверждены. Квитанции data/check-runs/e3-vm113-compose-live-graph.txt и e3-vm113-compose-read-isolation.txt. Полная приёмка E3 требует проверки запрета чужой записи и итоговой сверки реестра.

## 1.3.1028 — 2026-12-06, Europe/Moscow

- На VM113 условная запись NEWS в рецепты через финальный Compose Postiz вернула 404 INSTANCE_UNKNOWN. Хеш записей до и после совпал; PostgreSQL подтвердил 4 экземпляра, 4 ревизии, 4 команды и 0 привязок. Квитанция data/check-runs/e3-vm113-compose-cross-write.txt. Сводка совместного прогона добавлена в README E3, стенд оставлен для итоговой сверки перед снятием.

## 1.3.1029 — 2026-12-06, Europe/Moscow

- На VM113 перед остановкой тестового Compose E3 повторно сверены топология и хеш реестра. Остановлены 29 контейнеров тестового стенда. Томá, БД и квитанции сохранены. Список запущенных контейнеров вне стенда совпал до и после. Proxmox подтвердил, что VM112 выключена. Квитанция data/check-runs/e3-vm113-compose-stand-stop.txt.

## 1.3.1030 — 2026-12-06, Europe/Moscow

- После добавления квитанций Compose E3 два E8 provenance-теста выявили устаревший SHA README E3. Обновлён только pin документа в действующей offline inventory. После исправления deployment/e8 на 0.15.28: 1034 passed, 37 skipped (Windows/Linux, PostgreSQL и изолированные fixtures). JUnit data/check-runs/a22n-post-e3-fixed-20261206.xml. Статус A22-N остаётся incomplete, runtime не запускался.

## 1.3.1031 — 2026-12-06, Europe/Moscow

- На VM113 в одноразовом контейнере 0.15.28 без сети и доступа к сокету Docker проверены E8 held-FD, read-only Docker probe и подписанные предпусковые документы на синтетических данных. Первый тестовый пакет не содержал две схемы и PyYAML. После добавления точных схем 54 passed, 1 skipped (python3 вне очищенного PATH), 1 deselected (PyYAML отсутствует в образе; этот тест прошёл на Windows). Квитанция data/check-runs/a22n-post-e3-vm113-linux-regression-fixed.json. A22-N runtime не запускался.

## 1.3.1032 — 2026-12-06, Europe/Moscow

- На VM113 повторно проверен Linux-модуль E8 create executor в одноразовом контейнере 0.15.28. Python из образа предоставлен дочернему процессу через ссылку в слое контейнера, что сняло предыдущий skip санитизированного PATH. Все 15 тестов прошли, включая передачу файловых дескрипторов через синтетический Unix socket. Реальный сокет Docker отсутствовал, сеть выключена. Квитанция data/check-runs/a22n-post-e3-vm113-held-child.json. Целевой A22-N не запускался.

## 1.3.1033 — 2026-12-06, Europe/Moscow

- На VM113 read-only сверены 8 существующих Linux amd64 образов с ранее зафиксированными config ID: шесть E3 и два NEWS poll/prepare. Все 8 локальных ID совпали. Квитанция data/check-runs/a22n-vm113-existing-candidate-image-availability.json содержит хеши входных квитанций. Это подтверждает наличие образов для повторного использования, полный Compose и A22-N не запускались.

## 1.3.1034 — 2026-12-06, Europe/Moscow

- На VM113 read-only подтверждены все 13 локальных Linux amd64 image ID для 18 ролей прежнего инвентаря NEWS. Для OpenCode RPC совпали ID сборки, read-back и инвентаря. Также подтверждено наличие model-gateway и llama runtime. Квитанции data/check-runs/a22n-vm113-prior-role-inventory-recheck.json и a22n-vm113-model-image-availability.json. Проверка не утверждает совместимость прежнего набора с актуальным Compose; A22-N не запускался.

## 1.3.1035 — 2026-12-06, Europe/Moscow

- На VM113 сверены 18 ролей выбранного offline-рендера A22-N с актуальным списком ролей манифеста. Все 12 уникальных image ID присутствуют локально. Отдельно записаны три роли, отличающиеся в каждом из двух исторических наборов, и расхождение ID news-poll-worker. Квитанция data/check-runs/a22n-vm113-selected-render-image-recheck.json. Это сверка доступности и состава прежнего рендера; эффективные настройки полного стека и runtime не приняты.

## 1.3.1036 — 2026-12-06, Europe/Moscow

- На VM113 сверены кандидаты news-poll-worker. ID 3750553d… содержит прежний news_poll_runner.py; ID 307409d3… является производным для синтетического RSS с тестовым CA. Его базовый образ 8af6a939… подтверждён как кандидат без добавленного тестового CA. Одноразовый запуск без сети сверил все 27 упакованных файлов с текущим checkout, агент 0.15.28, UID 10001, расхождений нет. Квитанция data/check-runs/a22n-vm113-poll-worker-source-recheck.json. Полный A22-N не запускался.

## 1.3.1037 — 2026-12-06, Europe/Moscow

- В актуальной копии репозитория дважды отрендерен изолированный Compose-кандидат E8 с проверенным news-poll-worker 8af6a939… . Сравнение с прежним ID 3750553d… подтвердило единственное изменение services.news-poll-worker.image. Все 18 сервисов используют закреплённые ID и pull_policy never, без build и опубликованных портов. Квитанция data/check-runs/a22n-offline-poll-image-reconciliation.json. Рендер не авторизует запуск A22-N.

## 1.3.1038 — 2026-12-06, Europe/Moscow

- В A22-N нормализация bind повторно принимает ровно закреплённые read-only веса llama-router в проекте VM113 и отклоняет тот же mount в чужом сервисе. Применено офлайн к неподписанному NEWS-кандидату: 23 bind, у 15 отключено автосоздание, других изменений в конфигурации нет, повтор даёт точные байты. 37 passed / 6 Windows-only skips, Ruff и diff-check прошли. Квитанция data/check-runs/a22n-vm113-candidate-bind-refreeze.json. Стек не запускался.

## 1.3.1039 — 2026-12-06, Europe/Moscow

- На VM113 закреплённый Linux Compose дважды воспроизвёл нормализованный неподписанный A22-N конфиг с тем же SHA-256. Сохранены 18 сервисов, 23 bind без автосоздания и 26 объявлений файлов секретов. Read-only метаданные подтвердили 15 уникальных bind-путей и выявили два отсутствующих входа: storage_policy_public_key и storage_snapshot_public_key. Квитанции data/check-runs/a22n-vm113-bind-linux-compose-replay.json и a22n-vm113-bind-linux-path-metadata.json. Запуск не выполнялся.

## 1.3.1040 — 2026-12-06, Europe/Moscow

- На VM113 точные кандидатные образы NEWS poll и prepare 0.15.28 в одноразовых контейнерах без сети отказали в новой операции при отсутствии storage inputs. Повторно подтверждено отсутствие двух открытых ключей в путях кандидата. Локальные тесты подписи и допуска: 48 passed, 2 skips Windows symlink. Квитанции data/check-runs/a22n-vm113-storage-current-candidates-denial.json и a22n-storage-signature-local.xml. Для текущего запуска NEWS RU отдельное 72-часовое окно A22-N не пройдено, пропущено по исключению владельца.

## 1.3.1041 — 2026-12-06, Europe/Moscow

- Read-only HTTPS на VM113 подтвердил две физические привязки MAX/Telegram, paused профиль и сбор, ноль транспортных целей и отсутствие географических терминов в действующей ревизии. Локально штатный NEWS gate с предложенными целыми словоформами пропустил Санкт-Петербург и Ленинградскую область и отклонил Псковскую область. Первый локальный запуск пропустил freshness в фикстуре; после исправления прошли все три случая. Квитанции news-ru-vm113-spb-live-scope-readback.json и news-ru-spb-synthetic-filter-rehearsal.json в data/check-runs. Сквозная доставка на географической конфигурации остаётся открытой.

## 1.3.1042 — 2026-12-06, Europe/Moscow

- Read-only PostgreSQL на VM113 подтвердил текущие показатели боевого NEWS RU: 0 dispatch, 0 попыток отправки, 0 leases сбора и 2 привязки каналов. Квитанция data/check-runs/news-ru-vm113-production-queue-readback.txt. Изолированный сквозной SPB-прогон проверен по PID 1191848 и оставался активным на момент сверки, итоговых квитанций ещё нет.

## 1.3.1043 — 2026-12-06, Europe/Moscow

- Изолированный SPB-прогон NEWS RU на VM113 прошёл контроль отбора, зеркала и географического отказа, затем завершился с NEWS_PREPARATION_INTERRUPTED_UNKNOWN. Сквозной выпуск не подтверждён: подготовка не вернула результата, синтетические и реальные отправки не выполнялись. Не повторять тот же неизвестный запрос. Квитанция data/check-runs/news-ru-vm113-spb-integrated-status.json.

## 1.3.1044 — 2026-12-06, Europe/Moscow

- Диагностика первого SPB-прогона VM113 обнаружила готовность llama-router, но не нашла сохранённых запросов или ответов моделей после удаления временных каталогов. Причина unknown не доказана. Запущен отдельный прогон на новой синтетической новости о Ленинградской области с тем же отбором. Тестовый сценарий сохраняет этапы и наличие файлов квитанций перед очисткой, без текста запросов, ответов или секретов. PID 1200885, квитанция data/check-runs/news-ru-vm113-spb-new-material-job.json. Исходный запрос не повторён.

## 1.3.1045 — 2026-12-06, Europe/Moscow

- На VM113 штатный валидатор API 0.15.28 принял проект новой географической конфигурации поверх точной paused-ревизии NEWS RU. Проверены по 9 термов include/places, ноль включённых источников и адресатов отправки. Повторный HTTPS GET подтвердил прежнюю ревизию, запись не выполнялась. Квитанция data/check-runs/news-ru-vm113-spb-proposed-profile-validation.json. Новый сквозной синтетический прогон оставался активным на момент проверки.

## 1.3.1046 — 2026-12-06, Europe/Moscow

- Второй SPB-прогон VM113 на отдельном материале снова завершился NEWS_PREPARATION_INTERRUPTED_UNKNOWN. Журнал по форме подтвердил отсутствие записанных модельных попыток; точная причина пока неизвестна. NEWS prepare теперь пишет в stderr этап и строку собственного обработчика для таких исключений без текста исключения, аргументов или сетевых данных. stdout и защита unknown сохранены. Обновлены два действующих SHA манифеста E8. 42 passed, 1 skip без disposable PostgreSQL, Ruff и diff-check прошли. Новая сборка на VM113 ещё не проверена.

## 1.3.1047 — 2026-12-06, Europe/Moscow

- На VM113 собран отдельный производный NEWS prepare 0.15.28 с диагностикой unknown. Сверены родительские слои и SHA файла обработчика. Первый smoke-вызов остановился из-за экранирования диагностического Python-фрагмента, повтор с корректным кодом прошёл: прежний stdout и ограниченный stderr без текста исключения. Квитанция data/check-runs/news-ru-vm113-worker-diagnostic-build.json. Рабочий образ не заменялся, отправок нет.

## 1.3.1048 — 2026-12-06, Europe/Moscow

- Диагностический SPB-прогон VM113 указал фазу cycle и строку 224, NEWS_PREPARE_PROFILE_BINDING_MISMATCH. Синтетический TOPIC.md Hub оставался с темой обсерватории после замены тем профиля на географические; запуск модели не зарегистрирован. В новом изолированном прогоне с новым материалом темы Hub приведены к точной конфигурации тестового профиля, обязательная сверка не ослаблена. PID 1219449, data/check-runs/news-ru-vm113-spb-topic-aligned-job.json. Итоговые квитанции ещё не получены.

## 1.3.1049 — 2026-12-06, Europe/Moscow

- На VM113 read-only сверены боевой NEWS TOPIC.md и точная ревизия реестра. Один include-терм Hub и ноль в реестре подтверждают рассогласование; исключения совпали, обе паузы сохранены. Квитанция data/check-runs/news-ru-vm113-hub-registry-topic-readback.json. В отдельном синтетическом прогоне записана квитанция согласования девяти тем при ручном ревью; процесс оставался активным.

## 1.3.1050 — 2026-12-06, Europe/Moscow

- NEWS prepare теперь возвращает NEWS_PREPARE_PROFILE_BINDING_MISMATCH при несовпадении тем Hub и реестра, до claim и вызова модели. Первый тест не содержал обязательные поля фикстуры; после исправления 43 passed, 1 skip без тестовой PostgreSQL. Два действующих SHA E8 обновлены. Изолированный SPB-прогон с согласованными темами оставался активным на момент сверки. Боевые настройки не изменялись.

## 1.3.1051 — 2026-12-06, Europe/Moscow

- На VM113 по поручению владельца согласованы девять географических термов NEWS RU в Hub и реестре. Предпроверка выявила CRLF в TOPIC.md; после учёта формата запись через CAS вернула 200 и ревизию d3fbd6ed… . Сохранена резервная копия TOPIC, SHA нового файла подтверждён внутри profile-api. Обе паузы сохранены, включённых источников и транспортных целей ноль, две привязки и пустая очередь. Квитанция data/check-runs/news-ru-vm113-spb-production-topic-sync.json. Изолированный сквозной прогон ещё выполнялся.

## 1.3.1052 — 2026-12-06, Europe/Moscow

- На VM113 read-only подтверждены актуальные ограничения транспорта NEWS: api.telegram.org не разрешается в DNS, web.max.ru отвечает по TLS с хоста. Все три сети контейнера profile-api внутренние. Настройки publishing.json содержат ноль целей и не задают URL и учётные данные Postiz API. Квитанции data/check-runs/news-ru-vm113-prod-egress-readback.txt и news-ru-vm113-prod-route-config-readback.json. Сетевой доступ и права отправителя в боевом стеке не приняты. Изолированный SPB-прогон оставался активным.

## 1.3.1053 — 2026-12-06, Europe/Moscow

- На изолированном NEWS VM113 подтверждены сохранённые ответы классификации и черновика после согласования тем; этап независимого verify оставался активным, OOM=0. Квитанция data/check-runs/news-ru-vm113-spb-topic-active-attempts.json. Независимый статический review диагностики и bind-нормализации без блокеров. По E7/G2 шесть целевых модулей: 86 passed, 1 skip без EDITORIAL_MEDIA_JOBS_TEST_DSN, JUnit data/check-runs/e7-g2-focused-20261206.xml. Реальное задание и QA видео ещё не приняты.

## 1.3.1054 — 2026-12-06, Europe/Moscow

- По E7/G2 повторены семь целевых модулей на отдельной PostgreSQL 16.15 с точным владельцем G2 и явным disposable допуском. После исправления путей, кодировки вывода и параметров одноразового стенда: 88 passed, 0 skipped, одна deprecation warning. PostgreSQL остановлен. JUnit data/check-runs/e7-g2-all-focused-disposable-postgres-20261206.xml. Приёмка генерации видео не закрыта.

## 1.3.1055 — 2026-12-06, Europe/Moscow

- NEWS SPB на VM113 подготовил ревизию 1, независимое ревью accept, все три утверждения найдены в тексте и подтверждены источником, точная ссылка сохранена. Синтетическая отправка остановилась на SOAK_FOREIGN_HUB_DATABASE: темы тестового Hub изменили после записи исходного binding hash. В следующем прогоне на новом материале темы устанавливаются до инициализации fixture Hub, guard не снят. Квитанции data/check-runs/news-ru-vm113-spb-topic-aligned-latest.txt и news-ru-vm113-spb-preinit-topics-job.json. Отправок не было.

## 1.3.1056 — 2026-12-06, Europe/Moscow

- Read-only снимок VM113 при изолированном NEWS: MemAvailable 8633233408 B при ранее измеренном пике Wan 9663680512 B, OOM=0. Повторно подтверждён раздел 8:16 для стенда G2 и три независимых ext4. Это моментальный замер, совместный запуск Wan не выполнялся. Квитанция data/check-runs/vm113-e7-g2-capacity-during-news.json. SPB-прогон с инициализацией Hub после настройки тем оставался активным.

## 1.3.1057 — 2026-12-06, Europe/Moscow

- E7: сохранённый исторический Wan MP4 повторно прошёл full-decode byte QA на точной 0.15.28. Независимый просмотр всех девяти кадров отклонил результат по редакционному качеству из-за размытия, слабой динамики и плохо различимого парусника. Файл остаётся закрытым. Квитанции data/check-runs/e7-wan-historical-private-byte-qa-replay-20261206.json и e7-wan-historical-private-visual-verdict-20261206.json. Также выявлено расхождение двух исходников runner/worker с прежним образом G2, запущена пересборка из актуального дерева без инференса.

## 1.3.1058 — 2026-12-06, Europe/Moscow

- На VM113 пересобран worker E7 из текущих исходников 0.15.28 без сети. Сверены родительские слои и пять файлов в образе b40f588d… . Одноразовый smoke подтвердил execution_held для точного задания G2 и отсутствие ограничения для чужого ID. Без БД, запроса к модели и отправки. Квитанции vm113-e7-g2-wan-worker-current-hold-build-result.json и vm113-e7-g2-wan-worker-current-hold-smoke.json в data/check-runs.

## 1.3.1059 — 2026-12-06, Europe/Moscow

- Обновлена матрица A06–A13 с раздельными verdict исторического Wan и текущего G2. Сверены фактические SHA MP4, листа кадров и технической квитанции. Зафиксированы 88 тестов disposable PostgreSQL и smoke актуального worker; допуск и результат G2 остаются открытыми.

## 1.3.1060 — 2026-12-06, Europe/Moscow

- Сверены измерения VM113 для планирования E7 и E8. Во время синтетического NEWS запас RAM был на 0,96 ГиБ ниже исторического пика Wan ещё до резерва. Два отдельных сквозных замера NEWS заняли около 13 минут. В раздельных пробах Qwen занимал 20–23 с, проверка Ministral 76–146 с, в отдельной streaming-пробе первое событие пришло через 237 с. Замеры разных прогонов не суммируются. Текущий синтетический NEWS оставался активным на стадии черновика, параллельный Wan не запускался.

## 1.3.1061 — 2026-12-06, Europe/Moscow

- На VM113 актуальный тест E2 Docker→PostgreSQL recovery запущен с семью сверенными файлами из отдельного каталога. Первый запуск заблокировало исчерпание пула Docker, повтор использовал две проверенные свободные внутренние подсети. Тест прошёл за 17,53 с; внешних отправок нет, три тестовых проекта очищены. Ошибка импорта re в сборщике результата исправлена независимым чтением сохранённого лога. Квитанция data/check-runs/vm113-e2-current-recovery-ipam-readback.txt. Отдельный NEWS прогон получил accept ревью, но копирование всего исходного текста выявлено NEWS_SOURCE_REPRINTED; отправка заблокирована. Квитанция news-ru-vm113-spb-preinit-topics-live.json.

## 1.3.1063 — 2026-12-06, Europe/Moscow

- В тестовом NEWS seed валидация сбора и paused профиля предшествует инициализации Hub. Из реестра переносится exact include/exclude/languages; география places остаётся в профиле. Регрессия покрывает профиль с places и порядок инициализации. Полный каталог E8: 1035 passed, 37 ожидаемых skips Windows/отдельных сервисов, Ruff и diff-check прошли. JUnit data/check-runs/news-seed-spb-e8.xml. На VM113 запущен отдельный прогон с новым синтетическим источником более 100 слов, прежний отказ перепечатки сохранён.
## 1.3.1175 — 2026-12-06, Europe/Moscow

- Полный локальный `python scripts/check.py` прошёл на Windows/Python 3.12 для агента 0.15.28: 8 521 тест прошёл, 230 пропущено, ошибок нет. Пропуски включают Linux/POSIX, PostgreSQL QA и отсутствие `TEST_DATABASE_URL`. Docker daemon недоступен. Отчёт `data/check-runs/20261206T110657Z-e7fc7ad0/report.json`; Linux, PostgreSQL и VM113 приёмка этим запуском не подтверждены.
## 1.3.1205 — 2026-12-07, Europe/Moscow

- NEWS poll Compose теперь fail-closed требует CPU, memory, PID и maximum concurrency из owner-reviewed launch lock без production defaults; runner отклоняет профильную конкуррентность выше закреплённого cap. Manifest закрепляет точный merge worker + issuer + HTTPS relay + SPB relay и требует перед create owner receipt точной внешней сети с ID, `internal=true` и точным набором endpoints. README описывает границу доказательств.
- Проверка: целевые profile тесты — 107 passed, 2 Windows symlink skips; Ruff и `git diff --check` прошли. Полный suite не перезапускался. Ресурсные значения не назначались; сетевой receipt и merged Compose на VM не проверялись, runtime не запускался. Агент 0.15.28.

\r\n
## 1.3.1212 — 2026-12-07, Europe/Moscow

- В E8 production runbook и README добавлен read-only QGA/Docker/PostgreSQL срез VM113: три source IDs записаны в activation revision 4, но poll-worker отсутствует и NEWS cursor/poll-state/observation counts равны нулю. Отдельно записаны mount bytes/inodes, Docker data-root и точные ограничения проверки.
- Проверка: live данные считаны без записей через `qm`/QGA, `docker ps/images/system df` и PostgreSQL SELECT. VM, контейнеры, сеть и БД не менялись; RSS и публикации не выполнялись. Полный local `scripts/check.py` ещё исполняет pytest; финальный результат ожидается. Код 0.15.28.

## 1.3.1213 — 2026-12-07, Europe/Moscow

- Полный canonical Windows `scripts/check.py` на Python 3.12 и коде 0.15.28 завершился: 8,521 passed, 230 skipped, 0 failed; все стадии отчёта прошли. Точные skips и границы доказательства записаны в E8 README, полный JSON: `data/check-runs/20261207T023355Z-7837377a/report.json`.
- PostgreSQL gate не запускался (`TEST_DATABASE_URL` отсутствует); Linux runtime, Docker image build, VM workload, live delivery и A22-N этим тестом не подтверждены.
## 1.3.1214 — 2026-12-07, Europe/Moscow

- В E8 README/runbook внесены результаты завершённого полного Windows `scripts/check.py` (8,521 passed / 230 skipped / 0 failed) и повторного VM113 read-only QGA/SQL состояния в 06:51 МСК.
- Worker, точный canonical image tag и production signed admission по-прежнему не подтверждены; RSS/DB read-back отсутствуют. PostgreSQL gate, Docker/Linux runtime, live delivery и A22-N не входят в доказательство этого Windows прогона. 0.15.28.
## 1.3.1215 — 2026-12-07, Europe/Moscow

- Built current NEWS poll worker on VM113 as isolated candidate `sha256:ffe0cd15edd232956e3e0bd0366aeebace2b7efec2acb0d51e4db44bcef244d1` from a 30-file manifest-verified context (SHA-256 `218b3d4258ca71ea37d9302b7339ae72659314d6d8aa60ee25a1dd6e88e8ebe2`). A one-shot smoke with `--network none` imported the runner, worker and storage-admission modules at 0.15.28.
- Read-only QGA at 07:06 MSK confirmed the canonical worker tag and service remain absent. Current free space: root 5.1 GiB (96% used), Docker data-root 38 GiB (75%), project volume 7.5 GiB (85%). Production signed policy/snapshot/ready admission is still missing, so the recurring worker was not started and no production RSS rows were written.
- Telegram Bot API read-only check from the workstation confirmed `@spb_news_24_7_postiz_bot` is administrator with `can_post_messages=true`; this does not prove VM113 egress or Postiz integration. MAX browser CDP timed out. No posts were sent. Production services, databases and networks were not changed; package remains 0.15.28.

## 1.3.1216 — 2026-12-07, Europe/Moscow

- Verified the four local receipts referenced by `news-ru-vm113-storage-admission-input-index.json` against their indexed SHA-256 values: coordinated capture, external restore, system mount and running-container mount read-backs all match. The same index records `coordinated_restore_verified=true`, but `boundary_signed=false` and `runtime_snapshot_published=false`.
- Remaining admission inputs are the authorized signed checkpoint boundary and trusted policy/observer signatures plus the runtime snapshot. Bootstrap mode does not remove these gates. No signatures were generated and no production runtime state changed.
- Проверка: локальный hash read-back и `git diff --check`; пакет 0.15.28.

## 1.3.1217 — 2026-12-07, Europe/Moscow

- NEWS poll worker сохраняет ответ issuer `lease_unknown` как сверку/неизвестный результат с исходным детерминированным `poll_id`, не начиная lease, HTTP fetch или commit. Обычный admission denial продолжает возвращать fail-closed `storage_blocked`; правила повтора и lease не изменены.
- Проверка: `test_news_poll_worker.py` и `test_poll_admission_assertions.py` — 45 passed, 7 skipped; Ruff и `git diff --check` прошли. Пять PostgreSQL тестов пропущено без `EDITORIAL_CONTROL_TEST_DSN`, две POSIX проверки — из-за отсутствия `O_NOFOLLOW` в Windows.
- Предшествующий полный `scripts/check.py` завершился 8,521 passed / 230 skipped / 0 failed (`data/check-runs/20261207T042624Z-2ba74391/report.json`); полный прогон после этой точечной правки не выполнялся. Live issuer, PostgreSQL и VM/runtime не проверялись. Версия 0.15.28.

## 1.3.1218 — 2026-12-07, Europe/Moscow

- Усилена регрессия stable poll identity: два одинаковых снимка профиля/активации/источника и ревизий возвращают один UUIDv5 `poll_id`; после увеличения `poll_revision` появляется новый ID. Для каждого `lease_unknown` lease и HTTP fetch не запускаются; обычный admission denial остаётся fail-closed.
- Проверка: `test_news_poll_worker.py` и `test_poll_admission_assertions.py` — 45 passed, 7 skipped; Ruff и `git diff --check` прошли. Пять PostgreSQL тестов пропущено без `EDITORIAL_CONTROL_TEST_DSN`, две POSIX проверки — из-за отсутствия `O_NOFOLLOW` в Windows. Полный набор после этого дополнения не запускался; live issuer/VM/PostgreSQL не проверялись. Версия 0.15.28.

## 1.3.1219 — 2026-12-07, Europe/Moscow

- NEWS relay policy теперь сверяется с обязательным runtime SHA-256 pin до health/readiness и перед созданием HTTP client; байты policy читаются через bounded no-follow descriptor. LAN Nginx candidate использует exact Host allowlist по реальным TLS/loopback listener ports и default-deny, перезаписывает входной XFF адресом peer, применяет 2 MiB default и 12 MiB только к `/api/media/upload-server`.
- Проверка: `test_news_poll_runner.py`, `test_news_poll_container.py`, `test_news_ru_vm113_https.py` — 62 passed; Ruff и `git diff --check` прошли. Полный check ранее прошёл 8,521 passed / 230 skipped / 0 failed до этой правки. Nginx parser отсутствует, поэтому синтаксис runtime и nginx reload не проверены; кандидат не развертывался. VM, Docker, базы и отправки не менялись; версия агента 0.15.28.

## 1.3.1220 — 2026-12-07, Europe/Moscow

- Relay startup/healthcheck теперь парсит и проверяет закреплённые SHA-256 policy bytes тем же pure validator, который используется при создании routes: schema, exact URLs, HTTPS/port/host, public IPv4, existing canonical Unix socket, route limit и duplicate URLs. Неверный JSON или недопустимый route завершает healthcheck fail-closed до issuer/readiness HTTP запроса.
- Проверка: `test_news_poll_runner.py`, `test_news_poll_container.py`, `test_news_ru_vm113_https.py` — 65 passed; Ruff и `git diff --check` прошли. Полный `scripts/check.py` был намеренно отменён до pytest владельцем/координатором, это не failure. VM/DB/runtime не менялись; код 0.15.28.

## 1.3.1221 — 2026-12-07, Europe/Moscow

- Runbook NEWS RU дополнен свежим read-only инвентарём VM113 и расхождением имени/примечания с hardware/network view, состоянием неполного A22-N candidate, отсутствующими подписями storage admission и фактом, что RSS worker/DB read-back/права отправителя из VM113 не подтверждены.
- Зафиксирован full-check результат 8,520 passed / 1 failed / 230 skipped, диагностический focused rerun 3/3 passed и ограничение: original Pikabu browser exception не сохранён, PostgreSQL DSN отсутствует. Это не production acceptance.
- Проверка: `git diff --check`; пакет 0.15.28, VM/DB/runtime и внешние отправки не затрагивались.
## 1.3.1225 — 2026-12-07, Europe/Moscow

- Документация помечает прежнее «VM113 без NIC» как историческую запись и сохраняет расхождение с read-only Proxmox `net0=vmbr113`; фактические guest routes/egress не утверждаются без отдельного read-only read-back. Предыдущий зелёный полный прогон обозначен как исторический, добавлен актуальный результат.
- Проверка: полный локальный `scripts/check.py` на коде 0.15.28 — 8,521 passed, 230 skipped, 0 failed; девять этапов успешны. PostgreSQL пропущен без test DSN; POSIX/Linux и symlink проверки ограничены средой Windows. VM113 и production RSS не проверялись.
