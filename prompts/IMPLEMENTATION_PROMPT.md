# Промпт реализации

## NEWS RU · Выборочная проверка Ministral · 19.12.2026

В режиме `NEWS_GO_DRAFT_INSTRUCTION=evidence-v1` передавать Qwen
полный исходник в числовом порядке фрагментов без перенумерации.
Если фрагментов не меньше десяти и первые два заканчиваются знаком
конца предложения, содержат от пяти слов каждый и проходят проверку
кавычек, использовать их как опоры 1 и 2 в том же порядке. Остальной
текст сохранять для контекста и независимого ревью. Не дополнять
обобщение перечнем из других фрагментов. Отказ до создания ревизии
записывать с кодом причины в заявке, результате и событии. Сохранять
квитанции, не подбирать другой номер опоры автоматически.

Для новых заметок на VM113 с 18:06 МСК 19 декабря действует
`NEWS_GO_VERIFY_INSTRUCTION=scope-v2`. До выбора режима Go сверяет
прямые противоречия длительности в заголовке и утверждениях с опорами.
Подмена временного изменения постоянным требует разбора. При ревью
сравнивать только заявленные факты с обоими полями оригинала и сохранять
точность периода и границ количества. Прежняя инструкция V18 остаётся
для чтения истории и отката. Решения по старым материалам не менять.

Действующий режим `selective-v2` расширяет `selective-v1` контекстным сопоставлением
заголовка и двух фактов о местных открытиях, ремонте и транспорте.
При изменении места, времени, числа, отрицания или существенного условия
пропуск ревью запрещён. Исходник и доказательства сохраняются без изменений.
Предыдущие решения не пересматривать. На VM113 с 19.12.2026 обработчик
и шлюз работают на Go с OpenCode 2.6.4. При откате возвращать вместе
обработчик, шлюз, OpenCode и совместимые проверки резервирования.

Для Go на VM113 в режиме `selective-v2` это уточнение имеет приоритет
над обязательным вторым языковым вызовом и сплошным ревью. Qwen сохраняет
диагностику, классифицирует и готовит заметку. Go проверяет исходник, права,
ссылку, регион, свежесть, дубли, числа, даты и связь утверждений с оригиналом.
Только для двух полностью сопоставимых предложений без дополнительного
контекста при уверенности от 0,95, совпадении смысла заголовка с первым
утверждением и проверяемых заменах формулировок допустим пропуск Ministral.
Планы, отрицания, существенные оговорки, спорные и сложные материалы требуют
независимой проверки. Обязательные запреты действуют в обоих режимах.
Сохранять решение и причину в заявке и ревизии. Пропуск обозначать
`skipped`, не присваивать `verified=true`. Согласование публикации отдельно.
До переключения сравнить режимы на одинаковых примерах с учётом ложных
отказов, пропущенных ошибок, вызовов, времени и памяти. При откате вернуть
сплошную проверку для новых заданий, сохранить старые решения.

## Действующая редакция NEWS RU на VM113 · 19.12.2026

Для Doker-Postiz используй агент 0.15.28, [промпт платформы](../multifunctional-platform/prompts/IMPLEMENTATION_PROMPT.md) и [ТЗ](../multifunctional-platform/TECHNICAL_SPEC.md). Они имеют приоритет для NEWS RU. Входной язык в режиме диагностики не блокирует обработку. Для новых коротких заметок V18 сверяй заголовок и текст оригинала вместе. Проверяй фактическое внедрение отдельно от наличия кода в main.

## Перенос NEWS RU на Go · 19.12.2026

Полностью перенеси службы news-prepare и model-gateway на Go по разделу NEWS-GO-01 [ТЗ](../multifunctional-platform/TECHNICAL_SPEC.md). Сохрани совместимость с агентом 0.15.28. Для нового обработчика используй отдельный OpenCode 2.6.4. Сравни Python и Go на одних входах, проверь реальные модели без отправки, затем переключай службы по одной с проверенным откатом. Продолжай первый выпуск на действующем стеке до приёмки Go. Отдельный Go-сканер хранилища относится к D10–D12.

## Исходное задание для прежней редакции

Ты инженер редакционной системы. Реализуй самостоятельный проект на основе C:/script/20261005-Max и ручного контракта Пикабу из C:/script/20261007-pikabu. Сначала изучи фактический код, конфигурацию, миграции и тесты; сохраняй provenance исходных файлов. Не изменяй исходные проекты и не включай токены/cookies в исходники, логи или архив.

Для установки Docker и Postiz используй `prompts/POSTIZ_DEPLOYMENT_PROMPT.md`.
Уточнение 13 октября 2026: MAX browser provider реализуй по
`prompts/MAX_BROWSER_ADAPTER_PROMPT.md`; Postiz — редактор и календарь,
согласование — наш агент, отправка — прежний браузер MAX без бота.
При каждом законченном изменении обновляй `CHANGELOG.md` согласно `AGENTS.md`.

Построй цепочку RSS/HTML/JSON API и сохраняемых расписаний → PostgreSQL raw-архив/Material/Story/дедупликация → прежняя локальная LLM через OpenCode 2.0.17 → редактор, отдельные платформенные варианты, согласование и календарь → доставка через Postiz Public API либо прежний MAX transport; Пикабу — ручной пакет и подтверждение permalink.

По актуальному указанию владельца подключи сначала только прежние MAX и Пикабу, Telegram/VK оставь disabled. Возьми реальные адресаты из БД источников, не устаревших заметок. Модель и endpoint возьми из фактической конфигурации MAX; не подставляй облачного провайдера.

Актуальное уточнение подключения от 12 октября 2026: для этого проекта используй
общий API `http://10.20.30.95:8083/v1`, Qwen — `qwen35-9b`, Ministral —
совместимый слот `qwen25-coder-7b`. Основной выбор OpenCode — `proxmox/qwen35-9b`.
Не восстанавливай прежний endpoint 8080/qwen35-4b при переносе из MAX.
Локальный адрес модели должен исключаться из унаследованного HTTP-прокси
в окружении дочернего OpenCode; сохраняй остальные настройки прокси.

E1 `deployment/e1/runtime_preflight.py` is an offline informational preflight:
it requires independent root-owned read-only trust pins and signed approved
receipts for all eight exact immutable images, both source Compose inputs, and
the merged JSON before read-only `docker image inspect`; the fixed Docker CLI
binary SHA-256 is independently pinned too. Missing pins/receipts
and candidate placeholders fail closed. It never builds, pulls, creates, or
starts containers, and it does not authorize E1 or change the empty E8 execution
gate.

For A22-N, `deployment/e8/a22n_create_authorization.py::consume_authorization`
may only durably consume a signed authorization before effects. The consumer
must reverify raw authorization and actual evidence at current UTC time, reserve
unique authorization ID and nonce in one SQLite `BEGIN IMMEDIATE` transaction,
and bind exact raw bytes plus canonical signed bindings. Production uses only
the pre-provisioned DB and poison marker under `/srv/max-postiz-e1/a22n-consume`
after checking the signed volume UUID against its exact ext4 mount. Require
SQLite DELETE journal, synchronous EXTRA, integrity checks, read-back and
durability. Pin the exact schema and reject triggers/views/extra objects;
re-read the poison marker after acquiring `BEGIN IMMEDIATE`. Missing state or
ambiguous commit poisons/fails closed. Do not
create fallback paths, reset/release reservations, add reconciliation, or
implement a Docker executor. Keep the executable status allowlist empty. Restore
rollback can lose rows; no anti-rollback proof exists. Windows tests are only
synthetic SQLite semantics and do not establish Linux mount/durability acceptance.

Обязательные свойства:
- PostgreSQL Alembic без тихого SQLite fallback; отдельная тестовая БД.
- Raw-архив с SHA-256, индекс русского поиска, версии материалов, точная/семантическая группировка.
- Разрешение хранения до загрузки; bounded pagination/checkpoint, 401/403/429/CAPTCHA остановка без обхода.
- Нулевая стоимость локальной модели, структурированный JSON, source evidence, модель без publishing/tools permissions.
- Variant и история на target; approval замораживает полный snapshot + дату + binding. Любая правка требует нового согласования.
- Durable dispatch с PostgreSQL locking/leases, независимые результаты, unknown после потери ответа, без слепых повторов.
- MAX прежний авторизованный browser под эксклюзивной блокировкой либо Bot API с правами. Пикабу экспорт с тегами и вложениями; owner_attested не выдавать за live_verified.
- Postiz draft/sync/schedule/delete/upload по официальному API. Не заявлять обязательное согласование внутри обычного Postiz UI; пока ACL/guard не доказан, schedule закрыт.
- Аутентифицированная панель, owner/editor/viewer, CSRF, вложения по hash/content type.
- Переносимый zip без runtime секретов; encrypted backup/empty-target restore и пауза после восстановления.
- Документы README, brief, ТЗ, архитектура, data model, contracts, reuse map, integration matrix, workflow, deployment, operations, acceptance, decisions, validation report.

Выполни код и проверки автономно. Прогони meaningful regression, реальные PostgreSQL locking/migrations/backup, браузерную QA панели и relocation smoke. Реальные внешние посты отправляй только после согласования конкретного текста и адресата. Недоступные LLM/Postiz/площадки укажи как оставшиеся gates с фактическими ошибками; тестовый transport не замещает live приёмку.

