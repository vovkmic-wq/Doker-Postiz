# Основные положения проекта

## Сбор из мессенджеров

В закреплённом маршруте MAX параметр `max_preview_links: true` допускает
только точные ссылки на карточки из последнего успешного разбора указанного
канала. Разрешение действует в памяти текущего клиента и сбрасывается до
повторного чтения канала. Дополнительные параметры URL, произвольные пути
и резервный маршрут для этого режима не разрешены. Без параметра действует
прежний список точных URL.

Курсор `preview_order_v1` хранит порядок обхода одной видимой страницы.
Новые и изменённые анонсы обрабатываются первыми, затем ранее прочитанные
сообщения по очереди. Полные страницы MAX перечитываются даже при неизменном
анонсе. Отпечатки служат только для сортировки. Дедупликация и проверка
ревизий остаются в БД. Курсор передаётся на запись вместе с результатом
опроса. Он не гарантирует восстановление сообщений за пределами страницы.
При ответе 404 или 410 на запрос отдельной записи MAX проверяется следующая
карточка в пределах остатка бюджета страниц. Ошибка доступа к каналу,
ограничение частоты или отсутствие пригодных записей завершают опрос
ошибкой без изменения курсора.

Для Telegram оцениваются tgfeed, TeleGraphite и механизмы nyan. Для MAX
оцениваются PyMax и max-cli с отдельным аккаунтом. Сессии отправителей
не используются. Историю и курсоры хранить в существующей PostgreSQL.
Подготовку выполнять через Go, Qwen и OpenCode 2.6.4. Отдельно учитывать
доступ к источнику, фактическое поступление и отсутствие дублей при
повторном опросе. Не засчитывать RSS как прямое подключение канала.

## Параллельная доставка и подготовка по фактам

Для NEWS RU действуют параллельный запуск MAX и Telegram в пределах 600 секунд, раздельная проверка результата и запрет автоматического повтора неизвестной отправки. Проверяй журнал MAX после удаления контейнера. Инструкция selective-v3 и бюджет Qwen должны разрешать одно–три предложения. Режим `facts-v1` включается только по проверенной политике конкретного источника. Критерии приведены в разделе «Параллельная доставка и подготовка по фактам» ТЗ. Наличие кода в репозитории само по себе не подтверждает установку на VM113.

## NEWS RU 0.15.28 · переход на selective-v3 · 20.12.2026

На VM113 20 декабря в 08:23:30 МСК включён `selective-v3` для новых материалов
на Go с OpenCode 2.6.4. Проверка целевых показателей и первой доставки продолжается.
Разделы ниже о прежних режимах сохраняют
силу для их воспроизведения и отката. Результаты прежнего выпуска не засчитывать
как доставку через обновлённый конвейер.

### Учёт охвата и отчёт владельцу

Применять раздел ТЗ «Расширение охвата NEWS RU и приёмка источников».
Сохранить схему NEWS v9. Опрос действующих лент продолжать параллельно
с подключением Telegram, MAX и RSS. Показать изменение относительно
среза на 08:30 МСК 20.12.2026. Считать отдельно проверенные строки из 565,
технические маршруты, самостоятельные редакции и свежие события.
66 исходных RSS не подтверждают 66 независимых редакций. Цель — минимум
100 с подтверждённым происхождением, чтением записи из PostgreSQL
и повторным опросом без дубля. Входящие Telegram и MAX проверять отдельно
от прав отправителей, без отправки сообщений.

В каждом отчёте назвать источники новых событий, число допущенных
к подготовке и публикации материалов, приостановленные маршруты,
причины и время следующей проверки. Указать результат или конкретную
причину отсрочки по каждой строке. Для Петербурга и Ленобласти сравнивать
одинаковые периоды до и после подключения по свежим уникальным событиям,
пригодным заметкам и интервалам без новостей, отдельно вечером, ночью,
в выходные и праздники по МСК. Сохранить отчёт по задачам команды,
измерениям ресурсов, доставкам, блокерам и ближайшей вехе по МСК.

### Редакционные решения и координация

Критерии и границы работ заданы разделом «NEWS RU 0.15.28 · переход на
selective-v3» в [ТЗ](TECHNICAL_SPEC.md). Qwen готовит 1–3 предложения.
Go проверяет утверждения по заголовку и связанным фрагментам источника.
Различать PASS, WARNING и REJECT. Разрешена одна зарегистрированная
адресная правка Qwen с полной перепроверкой. Риск и неопределённость
требуют рассмотрения Ministral. Решение о публикации остаётся отдельным.

Координатор отвечает за интеграцию и развёртывание. Архитектор проверяет
границы компонентов, автор кода реализует изменения, отладчик воспроизводит
отказы, автор тестов фиксирует контрольную выборку. Независимый ревьюер
проверяет изменения, аудитор безопасности — доступы и данные, аналитик
производительности — ресурсы, специалист по документации — актуальность
ТЗ, промпта, README и истории изменений. Разделять файлы и ответственность.
Не дублировать прогоны или управление рабочими службами.

Для каждого законченного изменения проверять локально и в изоляции на VM113,
проводить независимое ревью, обновлять документацию и CHANGELOG, сверять
проверенный коммит с удалённой main, работающими контейнерами и планом отката.
Исключать секреты и частные данные. Раздельно сообщать код, тесты, внедрение,
фактические доставки по каналам, работу команды, блокеры, измеренную экономию
ресурсов и ближайший результат со сроком по МСК. Сохранить базы и историю
всех редакций. Не включать VM112 и не увеличивать диски VM113.

### NEWS RU 0.15.28 · связанная опора фактов

При сохранении в Hub формировать отдельный claim на каждый точный фрагмент.
Текст утверждения повторяется для каждой его опоры. Проверять номер, точное
содержание, уникальность и принадлежность тому же материалу. Сохранять
группировку support и исходный запрос ревью без изменений. При ручной
редактуре выпускать новую ревизию со всеми опорами и проверкой именно её
текста. Не использовать склеенную цитату как подстроку источника.

При дословном совпадении в linked-v1 применять один адресный запрос
`linked_copy.md`. Перестраивать предложение без добавления дат и фактов
из соседних фрагментов. Для остальных причин сохранять `linked_repair.md`.
Сравнивать дату без года по дню и месяцу одновременно. Если инициалы
разделяют одно предложение на несколько фрагментов, указывать все нужные
номера. Нумерацию сохранённых материалов не менять. При воспроизведении
прежнего ответа проверять хеш исходной инструкции и неизменность входа.

Шлюз выбирает для точного промпта linked-v1 форму одного предложения с одной
группой ссылок. Сохранять полное предложение и проверять бюджет готового
поста. Не обрезать слова. Обработчик совместим с обеими формами ответа.

При `NEWS_GO_DRAFT_INSTRUCTION=linked-v1` готовить одно или два предложения.
Для каждого сохранять в `support` от одного до трёх точных фрагментов одного
исходника с номерами из `evidence_ids`. Короткий исходник не делить пополам.
При сравнении учитывать эквивалентные даты, числа, единицы и диапазоны.
Сохранять привязку к событию, месту, объекту и оговоркам. Для нескольких
опор, одного предложения или исправления обязательно ревью Ministral.
При исправимом отказе дать Qwen одну попытку правки конкретного предложения
с причиной и опорами. Сохранить исходный ответ и намерение до вызова.
Проверить заново. При повторном отказе проверки фактов использовать ревью
только для диагностики. Не публиковать неподтверждённое и не повторять
неизвестный исход. Для отката вернуть прежний образ и `evidence-v2` после
завершения активных заданий, сохранить журналы обеих версий.

## NEWS RU · Выборочная проверка Ministral · 19.12.2026

В режиме `NEWS_GO_DRAFT_INSTRUCTION=evidence-v2` применять правила v1
и исключать `materials[0].id` только из запроса черновика к Qwen.
В заявке сохранять полный вход с идентификатором статьи. Требовать
два предложения с целочисленными номерами исходных фрагментов.
Не заменять UUID номером по догадке. При сверке старых квитанций
воспроизводить исходный запрос без повторного вызова модели.
При дословном совпадении одного предложения разрешена одна правка
только этого предложения. До вызова записать намерение, сохранить
обе квитанции, не менять номера опор. Повторить проверку фактов
и независимое ревью. Не выводить из плана строительства очередность
работ. При неизвестном исходе не повторять запрос.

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

## NEWS RU на VM113 · 19.12.2026

Для агента 0.15.28 действует уточнение NEWS-05 в [ТЗ](TECHNICAL_SPEC.md) и [промпте](prompts/IMPLEMENTATION_PROMPT.md). В режиме NEWS_RU_INPUT_DIAGNOSTIC=1 оценки языка источника только диагностические, включая Hub. Режим V18 объединяет заголовок и полный текст для независимого ревью. Сохраняй доказательства, прежние отказы, ручные паузы и контроль неизвестных исходов. Различай код в Doker-Postiz, проверенный кандидат и фактически работающие контейнеры.

При смене правил или структуры обновляй ТЗ, промпт, применимые инструкции и журналы в одном изменении. Перед публикацией сверяй описания версий в README и навигаторе с пакетом. Отдельно проверяй установленную версию на VM113.

## NEWS-GO-01 · контроль переноса

Следуй [ТЗ](TECHNICAL_SPEC.md) для двух служб Go. Проверяй совместимость с 0.15.28, версии V17 и V18, раздельные OpenCode 2.0.17 и 2.6.4, единственного владельца очереди и откат. В отчёте отделяй Go-сканер от news-prepare и model-gateway. Наличие каталогов в main не подтверждает замену рабочих контейнеров.

## NEWS RU. Ограничения обслуживания

Сборщик RSS имеет только область source. Для временных фрагментов действует отдельная операция C05 с проверкой политики и возраста от времени завершения. Не удаляй каталоги вручную, не подменяй метки тестового хранилища и не меняй исторические квитанции. Сохранение неизменённого объекта и рабочего дедупа обязательно. При изменении образа или конфигурации наблюдателя перепроверь привязки и собери отдельный контрольный замер под фактической нагрузкой.

## NEWS RU на VM113 от 15 декабря 2026 года

Политику подписывает владелец при настройке и изменении правил. Плановые замеры, автоматические backup и изолированный restore, обновление снимка и проверку целостности выполняет сервис без повторных ручных согласований. При ошибке сообщи владельцу причину и необходимые действия. Применяй критерии D10–D12 из TECHNICAL_SPEC.md. Сохраняй ручные паузы и отдельное согласование публикаций.

Переход с v2 выполняется через параллельную проверку без второго писателя. Сверить доверие, последнюю принятую последовательность и решения обеих схем, затем атомарно переключить единственного издателя. До проверенного перехода действуют проверки v2. При откате запрещены возврат к просроченному снимку и сброс истории. Это требование заменяет прежний порядок регулярного ручного продления только для NEWS RU на VM113 после миграции.

## NEWS RU от 13 декабря 2026 года

[Техническое задание](docs/NEWS_RU_MULTISOURCE_SPEC.md) и [промпт выполнения](prompts/NEWS_RU_MULTISOURCE_PROMPT.md)
задают расширение действующей редакции на VM113. Начать со сверки 565 записей
и 150 RSS. Использовать агент 0.15.28, штатный опрос, PostgreSQL и Postiz.
Считать редакцию один раз независимо от числа площадок. Сбор, подготовка
и публикация требуют отдельных прав. Проверить восстановление копии перед
изменением рабочей БД. Сохранять историю и паузы. Для первого поста согласовать
текст, ссылку, время по МСК и оба канала. Не запускать GitHub Actions.


E8 local sequential-observation helper (10 December 2026):
`deployment/e8/a22n_final_capacity_observation.py` performs two synthetic
nonce-bound receipt rounds once each and returns evidence only, never Docker
authority. Its injected transport/consumer do not prove live provenance;
production must use the owner-pinned observer and durable replay path. The
create consumer/executor remain fail-closed until remaining E8/A22-N gates pass.

E8 receipt versioning: preserve nonce-bound capacity receipt v2 as an immutable
historical contract. Use the append-only v3 schema only when a capacity receipt
must bind exact logical Docker network names to observed 64-hex network IDs
under the same Docker daemon identity. Expected mappings come from independent
owner-pinned state; a valid signature or schema alone grants no execution
authority. Current v3 helpers are pure and do not provide observer transport,
durable replay, live Docker inspection, or the final create gate.

A22-N Docker 29 image identity correction (4 December 2026): read-only VM102 evidence is Docker 29.1.3 / Compose 2.40.3 with containerd image store (`io.containerd.snapshotter.v1`, namespace `moby`). `.Id` for all five locked roles matched the lock's target descriptor digest; all five config-digest lookups returned no such image and RepoDigests were empty. Lock schema v2 separates `target_descriptor_ids` from archive-only `config_ids`. Compose consumes named aliases derived from target IDs and the runner verifies alias-to-ID resolution before config rendering; direct CLI calls use target IDs. Other provenance `image_ref` fields remain registry references. No Docker or VM mutation is authorized by this local correction.

### Исторический снимок тестового runtime VM102 — 4 декабря 2026, проверка после reboot в 11:37 Europe/Moscow

Тестовая VM102 на Inspur доступна по SSH/QGA. После зафиксированного раннего
снимка Docker/containerd roots перенесены на отдельный UUID volume
`/srv/max-postiz-e1`; прежние каталоги оставлены для отката. UUID находится в
fstab, root-owned guard проверяет правильный ext4 mount перед стартом, containerd
исполняется с закреплённым `--root`, Docker — с закреплённым `data-root`.
Checksum-сверка до запуска была пустой; после запуска девять tagged image IDs,
refs и volume names совпали с baseline, containers=0. Точный capacity helper
`ff47e6c68594f70841ce3bcca5f7c140db331b16562ca9fda18d968d78c56808` прошёл
`--a22n`: 32,434,167,808 B MemAvailable, 22,767,202,304 B свободного места и
2,919,962 inode на общем Docker/containerd томе, swap/OOM=0. После этого одна
контролируемая перезагрузка подтвердила persistence UUID mount и обоих runtime
roots; свободное место и девять Docker image refs сохранились, контейнеров нет.
Полный стек ещё не оценён. A22-N и его 72-часовое окно не
запущены: остаются полный Compose/runtime pins, owner/network/observer trust,
доверенный Docker read-back и атомарный executor. Не ослабляй gate. VM113/D12
и рабочие серверы не трогали, VM112 не включали; реальных отправок не было.
Сверяй текущие детали по `deployment/e8/README.md`, а ниже расположенные
предмиграционные snapshots считай историческими.

### Историческая проверка доступности PVE и целей — 4 декабря 2026, 22:10 МСК

Read-only SSH на Inspur `.69` с bind к Wi-Fi `.93` подтвердил PVE 9.3.1 и VM102
running; VM113 config на этом узле отсутствует. SSH auth к `.142` отклонён, так
что статус VM113 и VM112 не был установлен в той сессии. Более поздние
подтверждённые read-only сведения см. в `deployment/e8/README.md` и
`deployment/e8/VM113_NEWS_RU_PRODUCTION.md`. Не подменяй A22-N цель VM102;
никаких VM/host/network/Docker изменений при сверке не было.

Read-only QGA idle baseline VM102 на 4 декабря, 22:18 МСК: MemAvailable
32,933,019,648 B, swap 0, PSI some/full 0.00, тестовый том свободен на
22,767,202,304 B, Docker/containerd active, контейнеров 0; OOM counters не
прочитаны. Не трактуй idle snapshot как полный capacity gate или A22-N workload.

## E1/E8 NEWS RU candidate scopes

The E8 source/render replay harness now passed one actual local Compose CLI run
on temporary synthetic owner/NEWS projects, with the exact binary/version and
matching direct/replay render hashes recorded in `deployment/e8/README.md`.
The receipt remains non-executable and says the daemon was not contacted; no
production source snapshot or A22-N runtime gate is accepted by this result.

`deployment/e1/compose.postiz-runtime.yaml` plus
`compose.editorial-runtime.yaml` render a separate eight-service E1 offline
candidate. That candidate has E1 `editorial-api`, `editorial-db`, and
`editorial-integration`; it is not the selected E8 NEWS RU merge and its
historical `up`/`build`/`run` instructions in the E1 README are not current
authorization. Keep E1 `compose.integration.yaml`/`integration.py` as historical
fixture checks, not production merge inputs.

The historical E8 offline single-project NEWS RU render has 18 default services
plus the opt-in `profile-control-role-init`; it is classified only as a synthetic
model/dependency fixture, not production topology or acceptance. Production must
use two Compose projects: the separate control-plane owner creates an
`internal=true` network; the NEWS project references it with `external=true` and
contains only `profile-api`, `news-poll-worker`, and `news-prepare`, without Postiz,
OpenCode, or a duplicate control DB. Exact owner/network identity and receipt are
not established; external network support stays fail-closed in the execution
validator. Required architecture order: the control-plane owner creates and
independently inspects its internal network first; only then may NEWS refer to
it as external. This is not launch authorization. The structural regression
reads the actual generated `generated/control.yaml` and
`generated/instance.yaml` bytes from the snapshot, verifies their recorded
hashes, and checks projects/services/network definitions; it does not establish
live network identity or cross-project reachability. The exact ordered inputs for the historical fixture are in
`deployment/e8/a22n-canonical-input-manifest.json::offline_full_merge_probe`.
Manifest remains `incomplete` and execution gate empty.

`deployment/e8/a22n_external_network_receipt.py` is an artifact-only verifier
for the versioned shared-control-network receipt pair. The policy hash is pinned
outside the receipt; Ed25519 signatures cover each stage, project/instance and
Compose/lock hashes, host/time, network properties and exact endpoint evidence.
Compose owner/NEWS external flags are separate from Docker `Internal`. The
`precreate` stage requires the owner baseline with no NEWS endpoint; `postcreate`
requires unchanged network and owner endpoints plus exactly the locked NEWS
service/image set. This verifier never queries Docker and does not issue startup
authorization. No production key, pinned policy, collector or signed real
receipts exist; external networks remain rejected and the gate stays empty.

`deployment/e8/a22n_control_network_binding.py` binds the unchanged policy-v1
bytes to exact owner/NEWS rendered Compose bytes and the canonical NEWS lock.
The NEWS lock carries the owner-lock SHA, also supplied independently as a trust
input. Keep registry manifest ref, local image ID, image-config SHA, and
source/build receipt SHA references distinct; receipt references are not
receipt verification. Compare full network attachment objects including
aliases and IPv4/IPv6. Only owner init/Postgres and NEWS `profile-api` attach to
the shared control edge; poll and prepare stay on separate DB routes. The binder
is always candidate-only, an absent trust pin is incomplete, and canonical
prestart/execution remain fail-closed for external networks.

The generic signed authorization has a schema-v1 durable consume-only API, and
`deployment/e8/a22n_create_executor.py` retains a candidate create-only
boundary. It accepts only the exact signed
`docker compose create --pull never --no-build` argv and includes a helper for
reserving a pre-provisioned one-shot marker under an inter-process lock. The
current `execute_create_only()` path rejects at its Compose/socket binding guard
before reaching that helper, consuming authorization, or invoking a runner. Any
future command result remains unknown until separate read-only reconciliation;
this module does not itself collect/authenticate an observation or mark a create
accepted. An offline artifact-only comparator exists in
`deployment/e8/a22n_create_reconciliation.py`; it emits candidate-only evidence
with `authorization=false`. The executable
status allowlist remains empty, so the production gate rejects before marker,
consume, or runner. It is not launch authorization.

The create executor gets its payload from `verify_authorization`, which checks
the Ed25519 signature against the root-owned read-only trust-pins mount; it then
requires `verify_actual_evidence` to match runtime/artifact bytes to that signed
payload. Do not pass caller-derived hashes as a purported independent trust
source. `verify_actual_evidence` returns only a match status and authorization
ID, not a payload. The remaining Compose-byte/Docker-socket handoff guard stays
closed until a separately reviewed atomic binding exists.

Current VM113 capacity gate, 9 December 2026: the public
`consume_vm113_authorization()` returns
`A22N_AUTH_FINAL_CAPACITY_GATE_UNAVAILABLE` before journal access. The
`execute_vm113_create_only(*, plan)` function accepts no authorization or
runtime evidence and returns `A22N_EXECUTOR_FINAL_CAPACITY_GATE_UNAVAILABLE`;
its body has no Docker handoff. Keep both gates closed until a fresh capacity
measurement immediately before create and bounded/isolated competing writers
are implemented and reviewed. Capacity replay remains in its independent
schema-v1 SQLite store.

Current VM102 evidence and remaining blockers are recorded in the dated live
snapshot in `deployment/e8/README.md`: the historical staged worker image is
stale for current source; `/var/lib/docker` is on root FS, not the dedicated
50-GiB mount; the trusted owner/network receipts and observer identity pin are
not established; there is no accepted full-stack read-back, synthetic rehearsal,
or 72-hour A22-N window. Do not start it while any gate remains incomplete.
The 4 December 2026 read-only VM102 probe confirmed both DockerRootDir and
Docker 29's containerd persistent root (about 15 GiB) remain on `/dev/sda1`;
the 50-GiB dedicated volume already contains 11 GiB of staging data and has
36 GiB free. A22-N capacity guard now verifies both roots share the exact pinned
volume, recording their identities once with the shared free-space counters.
Windows evidence includes the earlier 123/4 and 794/31 snapshot plus a later
full E8 run documented below. The exact current helper bytes were also executed from
temporary files through QGA on VM102: containerd root resolved to
`/var/lib/containerd` on `/`, device `8:1`; the complete capacity probe failed
closed on DockerRootDir with `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`. Temporary
files were removed. This verifies the active-containerd Linux path and current
rejection only; no storage migration or A22-N start occurred.

A later read-only VM102 probe on 4 December reached Inspur with the explicit
admin key and strict host-key checking. The reported `proxmox-ve` package line
was 9.3.0 (the prior 9.3.1 report needs reconciliation). VM102 had 16 vCPU,
32 GiB assigned RAM, 30 GiB available, zero memory PSI/swap/OOM, no containers,
and no A22N process. Docker 29.1.3 and containerd service OOM counters were zero.
The dedicated volume had 38,554,636,288 B free; current `du -sb` measured
14,653,313,723 B in containerd and 88,173,607 B in Docker root, both still on
the root filesystem. A move of those measured trees alone would leave
10,682,757,406 B above the 25% reserve before pinned images, rebuild peak,
DB/WAL, logs, backups, and recovery space. Migration remains unapproved.

The 4 December 2026 pre-reconciliation E8 rerun passed 805 tests with 33
capability/service-fixture skips and one existing deprecation warning. The
capacity/observer/summary/executor target set passed 138 with 6 skips; the
OpenCode/RPC and provenance target set passed 156 with 7 skips. Ruff,
`py_compile`, and `git diff --check` passed. The candidate executor now refuses
before intent, consume, or Docker runner with
`A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN`; the atomic handoff
and trusted Docker-observation collector are still not implemented. Keep the
executable allowlist empty. The artifact-only comparator is not an observer or
runtime authorization.

After the candidate reconciler landed, the complete Windows `deployment/e8`
suite passed 856 tests with 33 platform/service-fixture skips and one existing
deprecation warning. The separate reconciliation tests pass 41 cases; independent
security review found no remaining comparator defect. JUnit is preserved at
`data/check-runs/a22n-e8-20261204-postreconciliation/junit.xml`. This still does
not establish Linux runtime inspection, trusted observation provenance, Docker
create/read-back, or execution authorization.

The exact locked A22-N image archive was subsequently checked locally and
read-only on VM102: 440,302,464 bytes, SHA-256
`8ce5b25151c033d56c4661e2cb43ec7cb795e1b1d012f2c09755f8aacbd913b5`; the
verifier matched OCI descriptor chain, Linux/amd64 child, config IDs, labels,
all layer bytes, and Docker-save manifest mapping. This is archive byte-integrity
and ref-to-config evidence only. It does not establish registry/build provenance,
authorize `docker load`, prove the daemon inventory, or permit container creation.

Storage capacity is not approved. The 4 December exact read-only sample measured
15,751,098,368 B under `/var/lib/containerd` and 71,315,456 B under
`/var/lib/docker`; the UUID-backed 52,521,566,208-B volume had 38,554,636,288 B
free and already contained Qwen (5,627,045,216 B), Ministral (5,198,387,680 B),
and the 440,302,464-B model image archive. Moving the measured root trees would
leave 22,732,222,464 B free, of which 9,601,830,912 B (8.94 GiB) remains above
the required 25% reserve. Inode use is 11% on root and 1% on the test volume.
This is the measured headroom before pinned images, rebuild peaks, DB/WAL, logs,
and backups; the complete image set and overlapping peak are unknown, so do not
migrate Docker/containerd roots yet.
Qwen and Ministral weights were re-hashed inside VM102 through QGA on 4 December
and match `deployment/e2/models.lock.json` exactly (SHA-256
`19fadda28b2f4bd939fb4590db978acf8f0d6da274ac7ea8f7f2cdc92f1470a4` and
`be5068ea6a5f25a1ec62020d24eafff994b9e75cf893406c375dd1f151a49c3e`). Hy-MT
is absent from the staged model inventory.

The marker pathname race has been hardened: on POSIX the executor holds the
protected directory descriptor, opens the marker relative to it without following
links, and rechecks pathname identity after `fsync`; replacement poisons the
current marker and fails closed with `A22N_EXECUTOR_MARKER_PATH_CHANGED`.
Windows also rechecks identity after `fsync`. This closes the reviewed P2 within
the trusted root-only directory boundary; the separate Compose/socket binding
blocker still keeps execution disabled.

The authorization API revalidates raw signed bytes, actual evidence, pins and
expiry, then reserves unique authorization ID/nonce in the pre-provisioned
SQLite journal on the signed UUID-bound ext4 volume. Reject noncanonical schema
objects, including triggers/views, and reread the poison marker after acquiring
the SQLite writer lock. Missing mounts/files, damaged journals, or uncertain
commits stop consumption; never reset or replay. Restore rollback can lose
consumed rows and has no anti-rollback witness, so a separate reconciliation
hold is required. Windows tests cover synthetic SQLite semantics only, not
Linux mount or durability acceptance.

The E1 Postiz 2.25.1 digest pins only the Postiz image. It does not pin the other
images or accept either the E1 candidate or the 18-service E8 candidate as a
whole. Compose image placeholders do not prove digests or receipt approval. The
offline-only E1 `deployment/e1/runtime_preflight.py` verifies immutable image
refs and signed bindings to both source Compose files and the merged JSON, then
checks a pinned fixed Docker CLI and allows only local read-only image inspect.
Production trust pins and approved
receipts are absent, so it fails closed; it does not authorize E1 or E8
execution. Current Compose work is offline `docker compose config` with
synthetic env only; do not run Compose runtime. Keep ports private,
registration closed, and test-only `NOT_SECURED` absent. The E3 profile-api BFF
route is source-verified but still needs isolated UI/API browser read-back.
The selected E8 offline merge overlays the E1 Postiz test image with the
immutable E3 2.26.0 VM100 test image ID pinned in the E8 manifest. The E3 README
is hash-snapshotted source evidence; the offline regression checks text fields
but does not parse receipt bytes or verify an image attestation. This does not
pin or approve the remaining images and does not change the separate E1 candidate.

Where a preparation worker is enabled, it must call only the real
`ReserveServerCycle.prepare_once()`; the regression instruments the real class
and verifies no calls to `run_once()`, `_schedule()` or
`HourlyArticleCycle.publish()`.

Для внешнего сбора метрик VM113 используй действующее окно OMV, сверяя
точный unit и JSONL по [инструкции D12](deployment/e8/D12_EXTERNAL_MONITOR_WINDOW.md).
Сохраняй исходные журналы и коды пропусков. Для D12/A22 сопоставляй
capacity, статус гипервизора, watchdog и наблюдаемую нагрузку.

Для первого релиза NEWS RU используй отдельные D12/A22-N критерии ТЗ.
Full-stack static candidate строится только через
`deployment/e8/a22n_canonical_prestart.py::build_candidate` и
`a22n-canonical-stack-lock.schema.json`. Checked-in canonical input manifest
намеренно `incomplete`; не превращай его в complete и не выдумывай production
merge order, service pins или security evidence. Synthetic complete fixture и
положительная builder regression определены в `test_a22n_canonical_prestart.py`.
Исторический снимок от 2 декабря 2026 (не текущая проверка HEAD): точный targeted
A22-N набор на 0.15.28:
`.venv\Scripts\python.exe -m pytest multifunctional-platform/deployment/e8/test_a22n_plan.py multifunctional-platform/deployment/e8/test_a22n_runtime_negative_cases.py multifunctional-platform/deployment/e8/test_a22n_prestart_contract.py multifunctional-platform/deployment/e8/test_a22n_canonical_prestart.py -q --tb=short` — 135 passed, 4 skipped: две Windows symlink-capability и две POSIX permission-bit.
Остальные `deployment/e8` модули запускались отдельно по absolute paths с
`PYTHONPATH` из `deployment/e8` и `profiles`: 442 passed, 14 skipped и одно
предупреждение Starlette/httpx deprecation. Причины пропусков: POSIX flock;
disposable claims/feed PostgreSQL и отсутствующий `NEWS_PREPARE_HUB_TEST_DSN`;
Windows symlink/POSIX mode; finance DB/fixture deps; source-bundle symlink
privilege; C05 PostgreSQL; volume-checkpoint symlink. Ruff, `py_compile`, пять
JSON Schema meta-validations и `git diff --check` прошли. Scope не суммировать;
Отдельный root `scripts/check.py` run `20261202T032555Z-acb50f11` завершился:
4/4 installed-wheel checks, dependencies/lint/format/JS dashboard+app/browser/diff
прошли; root pytest дал 8,464 passed, 216 skipped, 0 failed/errors (4,623.36 s).
`postgres_requested=false`; пропуски включают отсутствие `TEST_DATABASE_URL`,
платформенные POSIX/symlink/cgroup ограничения и monitor PG config. Root check
не включает platform E8 suites и не подтверждает PostgreSQL. Все результаты —
раздельные local evidence; живые сервисы, Docker/runtime, VM и actual delivery
не проверялись. Candidate остаётся `candidate_only`, production inventory
incomplete.
`a22n_prestart_contract.py` остаётся узким
legacy fixture helper, `a22n_plan.py` — отдельный downstream candidate path;
его plan schema — `a22n-plan.schema.json` v2 (`$id=a22n-plan-v2.json`), строго
`0.15.28` и всегда `candidate_only`. Не смешивай downstream security lock с
canonical prestart lock и не считай candidate разрешением. V2 должен связывать
image-key aliases/IDs, exact `privileged=false` и
`security_opt=[no-new-privileges:true]`, bridge/internal network definitions,
allowed options/IPAM и Compose attachments. Runtime inspect отдельно доказывает
динамические IDs/endpoints/MAC/IP и effective security. Текущий offline NEWS RU overlay разделяет worker и OpenCode: worker подключён к нужным DB/control сетям и `opencode_rpc`, sidecar — только к `opencode_rpc` и `profile_model`, с exact private bind IP и без опубликованного порта. Старый `network_mode: service:news-prepare` остаётся только историческим кандидатом; canonical builder и full-stack schema его отвергают. Новый overlay остаётся candidate-only: внешняя control сеть/БД и runtime endpoint/изоляция ещё не подтверждены, RPC image receipt отсутствует. Не копируй shared control DB в NEWS экземпляр. Manifest остаётся incomplete, execution gate пуст; production/runtime acceptance не заявлена.

A22 external-network receipt verifier остаётся artifact-only. Он требует bounded
JSON depth, уникальные `container_name`, а каждый endpoint IPv4/IPv6 связывает
ровно с одной IPAM subnet/range своего семейства; gateway, aux,
network/broadcast, отсутствующий subnet и неоднозначное покрытие отклоняются.
CLI inputs должны быть bounded regular files без symlink/reparse traversal;
directories/devices/FIFOs fail closed. POSIX использует descriptor-relative
no-follow/nonblocking open, Windows проверяет reparse attributes и identity
открытого handle. Эти проверки не удостоверяют правдивость collector и не
заменяют независимую runtime inspection.

Canonical host hashing после чтения повторно проходит весь no-follow descriptor
path и сравнивает device/inode/mode/size/mtime/ctime исходного объекта; rename/
replace binds, directory roots и secret files должны fail closed. Для отдельного
A22 guest probe сначала проверяется UUID, затем helper загружается по no-follow
fd, проверяется как root:root и SHA-256
`7b7aee224c5afb0d2167a6dd8512512b8ef9e9ae75648e1b04cd51fa1a45ab4b`; выполнение
использует именно проверенные bytes, fstat/path identity сверяются до и после.
Parent directories root:root и не writable для group/other. Данные выдавать
только safe error codes, без stderr/секретов. Windows skip POSIX harness не
является проверкой гостя или runtime.

Следуй staged контракту §10.1 ТЗ: reviewed immutable prestart lock точных
UI/API/support output image IDs, source/artifact hashes, canonical merged Compose
и per-service security/mount/network/ports/resource policy → static candidate plan
(всегда non-executable) → отдельная exact-hash одноразовая create-only authorization
для точного VM102 project/test-volume. Разрешена только команда
`docker compose create --pull never --no-build`; `create` itself does not start
containers. Read-only inspect must prove every exact project container is in
`created` state and none is running; receipt bound к
lock/Compose hashes, argv, VMID/project, volume UUID, allowlists и одноразовому ID.
Collectors/workers/senders выключены, internal networks →
read-only inspect stopped resources против lock → отдельная exact-hash authorization
synthetic rehearsal и runtime read-back → independent review всех receipts/pins и
observer deployment receipt → отдельно разрешённый executable 72h plan.

Create-only этап не запускает service/model/observer/feed/journal и не затрагивает
действующий D12 VM113 или VM112. До наличия точных reviewed pins/receipts и
runtime evidence executable allowlist пуст; candidate/missing/unknown status
блокирует побочные эффекты. Этот контракт ещё требует изменений кода и фактических
pins/receipts; prestart lock не утверждён, plan non-executable, runtime-фазы
create/inspect/rehearsal/72h не запускались. После допуска проводи
непрерывное 72h окно на одном стенде с внешним наблюдателем, агентом 0.15.28,
синтетическими целями, без MADLAD и переводов. Каждый час сверяй точную ревизию,
две цели и память/OOM, диск, очередь. Сохраняй действующее окно VM113; VM112
не включай. Runtime acceptance заранее не предполагается. Независимое резервное
окно Inspur оценивай отдельно, часы не суммируй.

Для D11 storage admission сохраняй `storage-policy-v1` только synthetic/dry-run.
Runtime использует отдельные v2 policy/snapshot contracts и exact deployment SHA-256
pin плюс Ed25519-подписи от ключей, provisioned вне input-каталога. Policy authority
должен проверить исходные D12/registry/backup/restore artifacts до подписания;
одни хеши этого не доказывают. Test fixtures не являются D12 доказательством;
runtime policy включать только после доверенной проверки происхождения и полного
D12/restore gate.

До runtime D11 также требуется P2 path gate: выделенный реальный admission
каталог на pinned mount, владелец — точный общий UID publisher/consumer, mode
`0700`; вся цепочка от закреплённой trusted boundary без symlink и
untrusted-writable parents; directory и mount/device identity сверены с pin.
Fail closed до любого open/create `.snapshot.lock`; сам lock — regular `0600`
того же UID. В inventory общего окна закрепи путь, identity и writer roster,
сохраняя C05 отдельным обязательным компонентом. Документальное требование не
означает, что код или runtime уже прошли эту проверку.

Для всех Compose consumers в `required` mode deployment должен provision-ить
`STORAGE_ADMISSION_DEVICE` (`major:minor`), `STORAGE_ADMISSION_MOUNT_ROOT`
(decoded mountinfo root) и `STORAGE_ADMISSION_DIRECTORY_INODE`. Проверяй pins
до чтения входов и после flock; directory, lock, policy, snapshot и ready bytes
должны иметь один текущий mount ID. Не закрепляй dynamic mount ID между
перезапусками. Drift device/root/inode требует явной операторской проверки и
repin. Admission bind mounts обязаны задавать `create_host_path: false`.

Для E6 финансового импорта используй `finance-fact-batch-v2` и отдельный
per-instance `finance-source-policy-v1`, закреплённый canonical SHA-256. До
открытия БД сверяй exact policy ID/revision/hash, точный URL или шаблон по
периоду, права, метрику, инструмент,
валюту и availability для каждого факта. Пустая/disabled политика блокирует
вход; не активируй источник по одному checksum и не придумывай провайдера, цену
или разрешение. До отдельной проверки поставщика и условий используй только
синтетические проверки и сохраняй runtime закрытым.

Справочный снимок agent.md актуализирован 4 декабря 2026, Europe/Moscow;
результаты выше от 2 декабря помечены как исторические.

### Сверка базовой версии — 30 ноября 2026

Указание выше о checkout 0.15.18 отражает состояние аудита 29 ноября. Текущая
рабочая ветка выровнена с утверждённым source snapshot 0.15.28, SHA-256
`7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`; текущие
`pyproject.toml` и module version — 0.15.28; существующий pinned PyYAML dev extra
сохранён, application images устанавливают закреплённый wheel. Канонический
локальный check прошёл 8,463 теста; 216 skips и ограничения приведены в
TECHNICAL_SPEC/CHANGELOG. Для
application images по-прежнему использовать установленный wheel и проверенный
E1 base, не заменять их локальной исходной сборкой.

## Строгая версия приложения — уточнение 29 ноября 2026

Корневые `pyproject.toml` и `src/max_postiz_agent/__init__.py` текущего checkout
указывают 0.15.18. Это унаследованная исходная редакция, не разрешённый код
новой платформы; не собирать из неё application image и не использовать её
runtime. Принятый артефакт платформы — только
`max_postiz_agent-0.15.28-py3-none-any.whl`, SHA-256
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`.
E1 Dockerfile устанавливает его из отдельного build context без сети и сверяет
module и installed metadata. Не подменять wheel корневым `src`, `pip install .`
или старым образом; зависимые application images должны использовать
проверенный E1 base и сохранять assert версии 0.15.28. Postiz upstream — отдельная
компонента со своим точным source/image pin, а не версия Python-пакета.
Перед сборкой E1 требуй reviewed allowlist всех Dockerfile-инструкций и полной
`RUN`-цепочки; parser directives, `ADD`, дополнительные источники, BuildKit mounts
и альтернативные pip install команды отклоняй fail-closed.

## Назначение

Создать общую редакционную платформу в Docker: отдельные экземпляры новостей,
рецептов, финансового вестника и изображений/видео по трендам. Сохранить научную
редакцию как профиль совместимости. Публикационные площадки первой поставки —
MAX и Telegram. Основная панель — Postiz; действующий Android-клиент сохраняется.

Главное требование владельца: **максимально использовать уже готовый код**.
Общая история, claims/CAS, резерв, проверки, отправители, readback, мониторинг
и recovery переиспользуются. Новые предметные возможности добавляются модулями,
а не копированием или полной переписью ядра.

Текущий приоритет — NEWS как первый кандидат на выпуск, включая отдельный RU
pass-through (`topics.languages=["ru"]`, `pipeline.translation="none"`). Его
языковой intake хранит `language_hint` источника отдельно от сигнала парсера и
признаков конкретной записи. Web-источник должен иметь `article_url_policy` с
HTTPS-origin и `path_prefixes`; без неё сбор завершается
`SOURCE_ARTICLE_URL_POLICY_REQUIRED`, а недопустимая статья получает
`SOURCE_ARTICLE_URL_OUTSIDE_POLICY`. Проверяются точный нормализованный origin,
стандартный HTTPS-порт и префикс пути по границе сегмента; traversal, неоднозначное
percent-кодирование и `/` catch-all запрещены. Права источника проверяются отдельно.
Проверенный canonical article URL сохраняется в `Item` и связанном материале.
До deduplication и создания материалов RU intake оценивает title и body отдельно;
объединённое evidence сохраняется только для аудита и не отменяет отказ любого
поля. Title требует не менее 6 букв, одного русского маркера и 80% кириллицы; NEWS RU body
— не менее 30 букв, одного русского маркера и 80% кириллицы. Другие вызовы shared
classifier сохраняют исходные словари и default двух маркеров; расширенные словари
включаются только параметром профиля `news_ru`. Это эвристика: неизвестный кириллический
язык может пройти при отсутствии известных foreign markers, поэтому проверяй язык
независимо до draft. Intake gate не даёт разрешения на preparation/publication.
Неопределённый или
короткий title сохраняется в `source_language_quarantined` с причиной
`SOURCE_LANGUAGE_UNCERTAIN`; явный нерусский или смешанный title/body — с
`SOURCE_LANGUAGE_NOT_RU`. Для принятых записей сохраняется `source_language_verified`.
Пустой parser tag, `auto`, `und`, malformed или слишком длинный тег не задаёт язык;
в таком случае решение принимается по положительным title/body evidence. Явный
конфликт parser tag с фактическим текстом остаётся неопределённым.
В preview неопределённый/короткий title получает `NEWS_RU_TITLE_LANGUAGE_UNCERTAIN`,
явно нерусский title — `NEWS_RU_TITLE_NOT_RUSSIAN`. Эти terminal причины не меняют
историю intake. До черновика два независимых model-вызова (`proxmox/qwen35-9b` и
`proxmox/qwen25-coder-7b`) по-прежнему должны подтвердить оба поля как русский язык
с reason `RU_CONFIRMED` и confidence не ниже 0.95. Обе native completion квитанции
и хеши сохраняются в claim; расхождение становится terminal `review_required`,
ошибка вызова/доказательства — `blocked_unknown`. Confidence не калибровано;
лексический intake gate тоже эвристический и может совпасть на общих словах другого
кириллического языка. Он не подтверждает измеренную точность; сохраняй карантин при
сомнении, проверяй exact source policy и требуй независимые языковые проверки до
черновика. Для NEWS RU можно включить `topic_match_mode=any_token`: одно целое
слово из include-терма пропускает материал к последующим проверкам; подстрочные
совпадения не разрешены. Source registry, права, язык, свежесть, exclude-термы и
точные правила допуска остаются обязательны; это не даёт разрешения на публикацию.
При отказе preview сохраняй terminal claim с точной observation/revision/reason,
чтобы не повторять проверку старого материала на каждом цикле. Для RU-пути
подтверждай ноль вызовов перевода. Рецепты,
финансы и trend-media можно разрабатывать параллельно в синтетических копиях;
после NEWS их допускают последовательно, по одному. Это не разрешает production:
E9 и реальные публикации требуют отдельного поручения. Режим без перевода не
ослабляет права, дедупликацию, согласования или сверку неизвестных исходов.

## Документы и полномочия

Прочитать родительский [AGENTS.md](../AGENTS.md),
[ТЗ](TECHNICAL_SPEC.md), [аудит](PROJECT_AUDIT.md) и
[промпт реализации](prompts/IMPLEMENTATION_PROMPT.md).
Этот `agent.md` — паспорт и краткие правила подпроекта. Он не отменяет
родительский AGENTS и датированную историю решений владельца.
Сохранённый промпт не является поручением немедленно запускать production-изменения.

Для рецептов сохранить существующий пакет `MAX postiz recept`, его требования,
контракты и историю. Прежние 42 роли — логические обязанности, не доказательство
готовности 42 контейнеров и не обязательное число запущенных процессов.

## Архитектурные правила

1. Один репозиторий и общие версионированные образы. Темы, источники, расписание,
   формат, язык, модели и адресаты задаются профилем экземпляра.
2. Каждый экземпляр имеет собственные БД, очередь, секреты, тома, Postiz state
   и браузерный профиль. Один физический адресат принадлежит одному экземпляру.
3. Готовые компоненты сначала искать в точной актуальной базе. Для каждого
   решения вести manifest `reuse/wrap/adapt/new` с путями, SHA, тестами и причиной.
4. Не считать номер версии или каталог `src` доказательством совпадения с runtime.
   На дату аудита VM112 импортирует 0.15.28, а старый `src` содержит 0.14.8.
   Найденная локальная 0.15.28 включает незакоммиченные изменения; фиксировать patch.
5. PostgreSQL сохраняет авторитетное состояние. Разделять сбор, подготовку,
   планирование, отправку и сверку; inference не удерживает отправителя.
6. Все собственные прикладные службы работают в Docker. На хосте остаются ОС,
   Docker, GPU drivers, диски и системная инфраструктура. Нет обязательного
   Windows-процесса, host Python/Node/Java, systemd-редакции или host Chromium.
7. Общий AI-стек допустим с квотами и явными зависимостями. Сохранять model pins,
   MADLAD contract, роли Qwen/Ministral и независимую проверку. Не возвращать
   старые 8080/qwen35-4b; loopback между разными контейнерами не является связью.
8. Бизнес-контейнеры не получают Docker socket. Привилегированное восстановление
   изолировано и ограничено закреплёнными контейнерами/планами/квитанциями.
9. S19/S20 planning containers подключаются только к deterministic network
   `recipe-${RECIPE_INSTANCE_ID}-recept`. До запуска проверь/создай его host-side
   helper-ом как labeled `bridge` с `Internal=true`; после старта API проверь
   уникальные Compose aliases и health `state-store`, `artifact-store`, `job-api`.
   Никогда не принимай caller-supplied external network name как доказательство
   изоляции, не допускай worker в сеть с внешним egress и не передавай ему Docker
   socket.
10. D10–D12 capacity/retention сначала работают как synthetic read-only report и
   dry-run. Проверяй inventory rows по `profiles/retention-record.schema.json` и
   envelope по `profiles/c05-archive-restore-proof.schema.json`; сохраняй точный C05
   `asset_revision`, verification booleans не являются proof.
   Сохраняй данные без политики, все unknown/holds и точные ключи дедупа;
   не выполняй универсальный SQL DELETE, ручное удаление WAL или автоматический
   VACUUM FULL. C05 purge разрешён только штатным authorizer после read-back/restore.
   E8 synthetic archive-copy proof требует marker-bound disposable store paths,
   сохраняет источник и не является runtime retention acceptance. Учитывай archive
   ref только с проверенным proof текущей policy/asset; checksum не является
   подписью и не заменяет C05 purge authorizer.
   Review proposal связывает точную policy/row/C05 proof и перечисляет требуемые
   повторные проверки. Offline preflight сверяет digest и перестраивает пакет из
   переданных текущих snapshot; изменившиеся hold/revision должны закрывать его.
   Hard floor, отсутствие обязательного тома/метрики и ненадёжный учёт
   PostgreSQL блокируют проверку пакета при любом возрасте backup/restore.
   Сверяй WAL по `postgres_clusters`, по одной строке на кластер. Повтор
   значения в строках БД служит совместимости. Расхождение закрывает допуск.
   Снимай PostgreSQL метрики через `storage_postgres_metrics` с отдельным
   логином, закреплёнными БД и идентификатором primary. Фрагмент PostgreSQL
   сам по себе не даёт разрешения на операции.
   Байты и inode читай через `storage_volume_metrics` по проверенному
   layout. Общее устройство измеряй одной записью. При изменении устройства
   сверяй deployment mapping до обновления layout.
   Каталоги компонентов измеряй через `storage_component_metrics`; ошибка
   обхода или вложенный mount означают недоступность метрики компонента.
   Подписывай полный v2 через `produce_storage_snapshot` после проверки
   подписанной политики и независимых сведений о восстановлении. Сохраняй
   достоверный hard floor для штатного отказа допуска.
   Запускай `storage_snapshot_publish` с отдельными каталогами входов,
   ключей и результата. Единственный писатель держит блокировку. Новый
   допуск требует `snapshot.ready.json` с SHA сохранённого снимка.
   При сбое сбора сохраняй снимок для сверки и держи допуск закрытым.
   Для квитанций сверяй точную пару backup и изолированного restore,
   отпечатки компонентов и текущие байты файлов через `storage_recovery_evidence`.
   Для общей точки восстановления требуй подписанную границу, все
   компоненты внутри окна и новое поколение владельца клона.
   Docker-писателей останавливай через проверенный supervisor под
   административной блокировкой. Смена поколения отменяет checkpoint.
   Для общей проверки NEWS восстанавливай редакционное состояние, базы
   Postiz и Temporal, нативный visibility snapshot, Redis и uploads
   из одного архива вне ВМ. Сверяй точный черновик, файлы и workflow через
   штатные API. Сохраняй `unknown` и проверяй защиту от повторного ключа.
   Для переносимой упаковки D10 используй публичный ключ для сохранения
   и отдельный секретный ключ для восстановления. Сверяй шифрующий подключ,
   SHA до и после расшифровки и подписанную границу.
   Для крупных файлов закрепляй том, резерв байтов и inode и отдельный
   предел записи OpenPGP на шифровании и открытии.
   Ротация резервных копий сохраняет последнюю проверенную копию, действующие
   копии, удержания и их зависимости. Пробный отчёт сверяет подписанный
   каталог с байтами архива. Изменения требуют отдельного точного пакета.
   Применение повторяет проверки под блокировкой, сохраняет намерение и
   подписанный каталог до удаления, затем сохраняет квитанцию операции.
   Первый каталог выводи из точного проверенного архива D10. Ключ подписи
   каталога отделяй от ключа свидетеля восстановления.
   При добавлении копии сохраняй прежние строки и удержания. Публикуй
   подписанную ревизию отдельной ролью с публичным ключом под общей
   блокировкой с ротацией.
   Шифрованную копию привязывай к каталогу через подписанную проверку
   расшифровки и D10. Ключ восстановления хранит отдельная роль.
   Контейнер GnuPG собирай офлайн по списку SHA пакетов. Во время
   проверки держи временное кольцо и открытые данные в приватном tmpfs.
   Подписывай `support.json` через `storage_support_issue` отдельным ключом.
   Compose снимает готовность до сбора и публикует только после успешного support.
   Измеряй классы через `storage_class_metrics` по защищённым данным политики
   и закреплённой БД. Неполный набор локаций блокирует выпуск.
   Готовность измеряй через `storage_application_evidence` с закреплёнными
   маршрутами и ролью журнала. Проверка не расходует durable attempt.
   Разовый Compose-цикл удерживает блокировку от снятия допуска до публикации
   подписанного снимка. Точные байты промежуточных фактов передаются по SHA.
   Надёжные SHA входов доставляй подписанным комплектом `storage-cycle-pins-v2`.
   Issuer сверяет общий checkpoint D10 и отдельный ключ его координатора.
   Publisher принимает только support v2 с тем же закреплённым SHA границы.
   Передавай издателю SHA точных байтов support из результата текущего issuer.
   Не заменяй ранее принятую последовательность старым комплектом.
   Таймер D11 запускай от отдельного непривилегированного пользователя.
   Подбирай интервал по TTL и времени полного цикла.
   Он не читает авторитетную БД. Proposal всегда остаётся `apply_allowed=false` и
   `source_removal_allowed=false`; реальный apply требует отдельного live lock/CAS
   пути и штатного C05 authorizer. Численные возраста capacity/backup/restore должны
   укладываться в policy; timestamp из будущего отклоняется, отрицательный возраст
   не прижимается к нулю; готовый boolean не заменяет timestamp проверки.
10. NEWS collection/preparation, Recipe S04 claims, Finance historical batch ingestion и Trend Media image/video submit admission используют только
    `profiles/storage_admission.py` поверх read-only D11 evaluator. Compose обязан
    выставлять `EDITORIAL_STORAGE_ADMISSION_MODE=required` и монтировать отдельный
    per-instance input только read-only. Runtime evaluator есть, но production
    policy пока не утверждена, поэтому `required` fail-closed блокирует новую работу.
    `synthetic_test` допустим лишь с
    `E8_SYNTHETIC_TRANSPORT=1` и synthetic dry-run policy; не выдавай его за runtime
    acceptance. Trend Media runner отвергает disabled decision без валидной receipt;
    его unit tests используют явную синтетическую квитанцию. Hard block не создаёт
    poll lease/новый prepare claim/media submit
    claim. Warning ограничивает poll concurrency до 1 и сохраняется в bounded
    receipt; generation receipt сохраняется в immutable submit-claim event до
    ComfyUI. Recipe также отклоняет adapter result `disabled`; отсутствующий mode
    не может выдать claim. Recipe receipt хранится в `s04.claim_request.admission_receipt`;
    replay исходного claim request проходит без нового gate, а hard block оставляет
    job accepted. Finance допускает только новые historical batches после
    `new_collection`; receipt с canonical batch hash хранится в immutable
    `editorial_finance.ingest_batches` атомарно с фактами, replay не пишет повторно.
    Схема v4 мигрирует только известный v3 DDL hash. При Recipe warning один активный job на instance ограничивает
    claims ролей S02/S08/S09/S10/S19/S20. Все новые admitted claims сериализуются
    per-instance в `READ COMMITTED`;
    только warning ограничивает одну активную генерацию, включая `submit_unknown`,
    до сверки. Terminal rejection/recovery, preview,
    unknown reconciliation, polling
    и QA остаются доступными. Docker/PostgreSQL acceptance Recipe/Finance/Trend
    Media и signed runtime policy остаются открытыми. Admission mode unset оставлен
    только для legacy unit harnesses; все runtime Compose workers выставляют
    `required`, и compatibility path запрещён в production.

## Контент и доставка

Браузерные acceptance harness должны ограничивать весь egress, включая
WebSocket handshakes. HTTP route interception сам по себе недостаточен. Любую
неожиданную WebSocket попытку блокировать и фиксировать только redacted endpoint
metadata; query, credentials, cookies и payload не сохранять.

1. Права на текст, медиа, музыку и модели проверяются отдельно. Доступность
   источника и RSS не равна разрешению полного перевода или распространения.
2. Сохранять оригиналы, hashes, версии политик/промптов, raw моделей, отказы,
   отмены, использованные источники, lineage медиа и доказательства качества.
   NEWS poll до fetch фиксирует durable in-flight lease в control DB. Lease
   завершается только после commit NEWS DB. API и poll worker используют разные
   scoped per-instance DB login/secret. API может управлять activation/pause,
   но не создавать или закрывать leases; worker читает свой scope и вызывает
   только две lease-функции, без доступа к activation writes, sender или Docker.
   Pause сначала ставит `pause_pending` и блокирует новые leases. После закрытия
   всех leases API повторяет тот же pause command и фиксирует `paused`. Unknown,
   потеря процесса и ошибка фиксации lease удерживают pause pending; TTL не
   снимает защиту. Короткий advisory fence сериализует штатных writer'ов, HTTP
   fetch не выполняется под ним.
   Перед новым poll lease используй отдельный profile-scoped admission issuer:
   он сам проверяет подпись/пины текущего snapshot, а worker не получает его DB
   credential и не может передать свободно сформированный receipt. RPC доступен
   только worker/issuer на отдельной internal сети и требует profile bearer
   secret. DB атомарно связывает one-time assertion с poll/source/activation и
   точным immutable JSONB lease receipt. Worker обязан прочитать receipt из DB
   event до fetch; missing/invalid/unknown означает ноль fetch и lease остаётся
   unresolved. Не переиздавай истёкший assertion, пока БД не доказала отсутствие
   lease. Schema v6→v7 применяется только явной миграцией; старые NULL события не
   переписывай.
3. Exact snapshot включает текст, формат, медиа, дату и адресата. Postiz DRAFT,
   QUEUE, доступ к каналу и owner_attested не являются подтверждённой доставкой.
4. Не повторять Send или неизвестную генерацию после таймаута. `unknown` сохранять.
   Проверенный специальный карантин применять только в разрешённом scope;
   карантин не превращает неизвестный исход в недоставку или успех.
5. MAX и Telegram имеют независимые attempts/receipts. Частичный успех не
   разрешает повтор успешного канала. Для multipart учитывать каждую часть.
6. Ручные паузы и фактические интервалы сохраняются. Исторические scientific
   правила не переносятся автоматически на новые каналы. Новая копия стартует
   paused/manual; автоматизация включается по отдельной политике владельца.
7. Новости имеют TTL и event clustering; финансы — время/валюты/периоды/Decimal;
   рецепты — количества/единицы/порции/шаги; тренды — измеримые observations.
   Сгенерированное медиа не выдаётся за документальную запись события.
8. При сбое модели можно отправлять уже готовое. При невозможности сохранить
   durable attempt отправка запрещена. Пропущенные слоты не догонять пачкой.
9. Новый MAX/Telegram `publish_send` проходит серверную `new_send` admission в
   S03 непосредственно перед consume durable attempt. S03 вычисляет admission по
   подписанным scoped inputs сам, сохраняет разрешённую квитанцию в immutable
   consume event до callback и оставляет эффект prepared при отказе. Ответ 429
   сохраняет bounded `STORAGE_ADMISSION_*` reason: временные capacity/sample/service
   причины — `policy/wait`, structural/signature/configuration и неизвестные причины —
   `dependency/operator`; S22/S23 не запускают transport и сохраняют классификацию.
   Для уже consumed/unknown/reconciliation новых admission checks нет.

## Порядок работы и доказательства

Сначала анализ/reuse manifest и воспроизводимая база, затем контейнерный
эквивалент науки, общие профили и новые предметные модули. Изменения действующего
сервера — отдельный cutover после проверенной копии и восстановления.
Работа по этому комплекту не разрешает запуск выключенных VM или очистку диска.

Проверять актуальные sending/unknown/leases и принятые recovery-исключения перед
операционными изменениями. Не сбрасывать claims ради удобного старта. Не запускать
старый Hub, desktop heartbeat или второго worker рядом с действующим владельцем.

Функциональные изменения проверять по правилам выбранной базы, включая
канонический check и PostgreSQL для транзакций/очередей. Linux/browser/GPU,
restore, crash и live delivery подтверждать отдельно. Mock, health и наличие
Dockerfile не являются живой интеграцией. Новое видео считается работающим
только после реальной генерации и проверки на выбранном backend.

Каждая законченная правка сопровождается новой записью CHANGELOG с датой
Europe/Moscow, версией, проверками и ограничениями. Версии пакета в pyproject.toml
и __init__.py согласованы. Документационные изменения не требуют фиктивного
повышения Python-версии. Промпты — в `prompts/`.

Пароли, токены, cookies, БД, веса, volumes, установщики, runtime-отчёты и
приватные архивы держать только в игнорируемых местных файлах. Не переносить
прикреплённые секреты в документы. Исходный архив сохраняет правила, промпты,
полную историю версий и фиксированные зависимости, но не runtime-содержимое.

Для E8 synthetic RSS русского NEWS используйте только явный
`render_feed("news", ..., language="ru")`; базовая фикстура остаётся английской.
Эта тестовая генерация не заменяет профильный language gate и не является
подтверждением A25, worker/model/Compose или MAX/Telegram read-back.

Для русской NEWS коллекционной репетиции E8 используйте отдельную пару disposable
БД и `rehearse_soak_collectors.py --news-russian`. Опция создаёт RU-only/no-translation
конфигурацию только для NEWS; без флага сохраняются старые English fixtures.
Не называйте collector rehearsal полной A25 приёмкой.

Схема NEWS v10 сохраняет точную ревизию C05 и ID квитанции для новых
наблюдений. Мигрируйте экземпляр с закреплённой версии v9 в состоянии паузы.
Отсутствующие реквизиты исторических записей сохраняйте как NULL.

The RU collector's script check is only preliminary. Do not claim it distinguishes all
Cyrillic languages; worker-level independent Qwen and Ministral confirmations remain
mandatory before ingestion/draft. Static source language hints must not override the
item's actual text.

Для полной model-backed NEWS RU E8-репетиции после текущего D12 окна используйте
`run_news_model_fixture.sh setup BUNDLE MODELS news news-russian`, затем `run`. Режим
отключает MADLAD Compose, использует RU-only/no-translation профиль, штатный durable
worker 0.15.28, точное observation и независимое чтение черновика; `translate`
блокируется до обращения к модели. OpenCode направляется через уникальный токен
на запуск и allowlist Qwen35/Qwen25 reviewer. Worker/OpenCode подключаются только
к временной БД и внутренней сети профиля; gateway один также подключён к закрытой
сети model-router. Harness содержит probe токена и alias, но он ещё не запускался.
Нужны сетевые проверки и чтение из тестовых MAX/Telegram inbox. Локальный
harness/runtime на VM113 пока не запускался.

NEWS prepare читает реестр через per-instance `metrics_control_dsn` в read-only
транзакции. Worker сверяет login и сопоставление с экземпляром перед обработкой.
Административный DSN нужен только отдельно для provisioning и синтетического
аудита. Hub использует отдельный `news_prep_<instance_id>` на выделенной БД.
Роль создаётся в opt-in Compose provisioner после миграции; worker получает
только runtime URL. Проверяйте запрет записи approvals, dispatch, изменения
адресатов, запланированного черновика и задания публикации.

NEWS v9 привязывает новый prepare claim к SHA-256 ревизии реестра. Старые
числа и события сохраняются при явной миграции v8 → v9 на паузе. Прежний
claim блокирует повторную обработку наблюдения. При проверке дождитесь
конечного статуса в read-only режиме, сверяя точную ревизию.

Вариант `news-russian` после проверки точной ревизии вызывает штатный `soak_dispatch.py`
с точным draft hash и требует один synthetic read-back для каждого fixture inbox MAX
и Telegram. При failed/unknown оставляйте состояние для сверки; не повторяйте тот же
draft и не очищайте его. Реальные адресаты не используются.

Полный synthetic feed должен содержать разрешённый RU-кандидат и отдельные English,
mixed-language и слишком короткий элементы. После окна проверьте для негативных
элементов сохранённую причину языкового отказа, `no_candidate` у штатного worker,
отсутствие Hub material/draft и ноль дополнительных model calls. Unit-проверка gate
не заменяет этот сквозной отрицательный сценарий.

   Поддерживай `profiles/storage-data-registry.schema.json` и актуальный
   source-derived реестр всех пяти профилей. `coverage_status=partial` означает,
   что production policy запрещена; runtime mounts/DB/table presence проверяй
   отдельно на read-only снимке, не угадывай по декларациям. Неизвестное сохраняй,
   пока нет явной политики, подтверждённого бюджета и restore evidence.

   Synthetic source tests точно связывают S19/S20 service-role, отдельный named
   journal volume, mount target и registry record; эти проверки подтверждают только
   согласованность исходных деклараций, не физическое размещение на runtime.

   Для известных paths/mounts сохраняй exact Compose source key и container target
   с отдельной ссылкой на декларацию. Учитывай Compose project prefix: физический
   shared/per-instance scope не выводится из одного volume key. Staging input и
   durable storage — разные классы; неизвестный host path остаётся gap.

## E5 S19/S20 launch boundary — 29 ноября 2026

Планировочные роли запускай на хосте только через
`deployment/e5/run_recipe_planning_job.py`. Wrapper проверяет resolved Compose
overlay, instance-derived internal network, role image 0.15.28 и build argument
`EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28`; до network preflight локальный
image ID проверяется через read-only `docker image inspect` против закреплённого
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.
На Windows ACL env/secret файлов и всех родительских директорий до корня тома
отклоняет права записи/удаления неразрешённых principals; владелец файла должен
иметь Full Control. Также проверяются закреплённые команды S19/S20, read-only rootfs, non-root user,
`cap_drop: ALL`, `no-new-privileges`, `build.network=none` и отсутствие published
ports. Затем проверяет network labels и ровно по одному healthy Compose API alias
`state-store`, `artifact-store`, `job-api`; при любой ошибке job не запускается.
Обычный прямой `docker compose run` не является поддерживаемым entrypoint. Не
передавай Docker socket в контейнер и не меняй request ID/журнал при неизвестном
результате; сверяй ту же попытку по прежнему ID и устойчивому per-role volume.
## E5 S19/S20 claim validation and replay — 29 ноября 2026

До `assets.pin` planning worker обязан проверить pinned `CoreActiveClaim`, schema
payload и канонический task hash, а также exact bindings task type, recipe resource,
job, operation, input hash, worker ID и queue epoch в envelope/grant/proof.
`activating` означает незавершённый handshake: повторять claim только с тем же
request ID и теми же параметрами, ограниченно; по исчерпании попыток завершиться
ошибкой без побочных эффектов. При неизвестном результате сверять ту же durable
попытку; не создавать новый claim ID. Unit/synthetic тесты не заменяют проверку
сервера, Docker volume и restore на VM113 после D12 окна.
Дополнительная E5 проверка запускает только `docker compose config --format json`
для synthetic instance и сверяет реальную normalized model с S19/S20 launch gate.
Никаких image build, daemon calls, `run` или `up` в этом тесте нет. Версия Compose
обязательно указывается в evidence; такой тест не подтверждает runtime volume или
доступность API.
Для D12 `deployment/e8/application_metrics_observer.py` является лишь
ограниченным sanitizer/envelope recorder: probe обязан вернуть точные
`instance_id/profile`; window ID и scope lock обязательны, stdout ограничен.
Держи durable marker как для завершённого, так и для прерванного окна; ID окна
уникален и не переиспользуется.
Schema связывает полноту и applicability с metric states. Не считай этот адаптер
сборщиком или trust root: он не читает authoritative DB/mounts, не удостоверяет
probe, не ограничивает его файловые/сетевые права и не проверяет backup/restore.
Общий защищённый `--lock-dir` должен задаваться доверенным launcher-ом; reduced
env не является sandbox. Source key должен формироваться trusted collector-ом как
стабильный per-instance HMAC, а не plain hash. Digest квитанции не является proof. Runtime
D12 требует доверенные collectors, отдельно проверенные backup/restore receipts
и внешний монитор вне VM; локальный тест D12 не закрывает.

NEWS metrics probe использует только отдельные `metrics_{instance}` control-role
и `nmetrics_{instance}` NEWS-role в точно проверенных БД. Control registry v4→v5
обновлять только отдельной явной миграцией; обычный initializer не должен
мигрировать неявно. Проверяй `session_user/current_database()`, RLS scope,
NOINHERIT/без членства и владения, отсутствие DML/TRUNCATE/lease EXECUTE.
`news-metrics-role-init` получает отдельный одноразовый superuser DSN только для
изолированного профильного PostgreSQL cluster. В PostgreSQL 16 `CREATEROLE` без
superuser автоматически получает неотзываемое ADMIN membership в созданной роли,
поэтому такой provisioner запрещён. Никогда не монтируй superuser secret в runtime.
`news_db` — external Docker network: до one-shot provisioning докажи `Internal=true`,
точный список участников и выделенный PostgreSQL cluster только этого экземпляра;
Compose external declaration этого не доказывает. При неизвестном составе откажись
от role-init. После успешного provisioning удали/ротируй секрет и сохрани redacted
evidence его удаления/ротации.
Read-only contract относится к постоянным данным: PostgreSQL обычно даёт TEMP через
PUBLIC, поэтому DSN нельзя использовать для произвольного SQL или передавать другим
workers. Probe ограничен SELECT и READ ONLY транзакциями и не создаёт temp objects;
не отзывать TEMP в отдельной БД без оценки нужд остальных приложений.
`pending_count` — только active durable claims; две БД дают раздельные read-only
снимки, не один атомарный snapshot. NEWS `model_queue_count` и oldest age считай
только по durable `prepare_claims.state='bound'`; `updated_at` задаётся CAS
переходом `claimed → bound`, а `model_started` означает активный inference, не
очередь. Отсутствующая, повреждённая или будущая timestamp выборка делает весь
NEWS sample unavailable. Quarantine оставляй unavailable без отдельного
авторитетного источника; backup/restore — без независимо проверенных receipts.
До применения проверь privileges на disposable
PostgreSQL; локальные тесты не подтверждают VM/Docker/runtime.

## E3 Postiz 2.26.0 schema migration evidence — 29 ноября 2026

Для локальной репетиции используй только pinned Postiz 2.26.0 и Python package
0.15.28. Синтетический полный Prisma baseline допускается строить из точного
2.26.0 schema, удаляя только шесть объявлений pinned forward migration, затем
обязательно dump/restore в новую disposable PostgreSQL DB перед migration runner. Не подключай retained
данные или рабочую БД; не делай автоматический `db push` по ним. Сверяй receipt,
READY, image/source pins и все adapter hashes, target OID, exact indexes и
marker/read-back. При несовпадении target, READY или index остановись и сохрани
каталог для расследования; не повторяй миграцию вслепую. Synthetic dump/restore
и operator-attested receipt не подтверждают production backup, live VM113,
browser acceptance или release eligibility. D12 должен завершиться до действий
на VM113.
## E3 direct Postiz process startup

For the pinned 2.26.0 candidate, keep backend/orchestrator/frontend commands bound
to the exact upstream package scripts and direct PM2-managed entrypoints. The
startup check is read-only and must reject changed script/config hashes. Never
apply Postiz schema changes during normal container startup. Local source checks
do not prove memory savings, Docker boot, browser acceptance or VM113 runtime.

## OpenCode 2.4.2 candidate boundary — 29 ноября 2026

The candidate under `deployment/e2/opencode-runtime/candidate-2.4.2/` is pinned
and provenance-verified against exact agent 0.15.28, but it is not runtime
accepted. Keep the 2.0.17 image, native wire contract, old receipts and recipe
contracts unchanged. Do not execute candidate code outside its isolated Docker
candidate. Before considering an upgrade, pass the documented synthetic A/B,
NEWS RU without MADLAD, and recipe compatibility gates on the disposable runtime
after D12. Docker image build, native-client compatibility and all runtime gates
remain open; real sends are forbidden and VM112 remains off.

The candidate context preflight also validates npm package metadata and
SRI-to-SHA-512 consistency, while the build helper must see
`candidate_only=true` and `runtime_accepted=false`. Re-download/reverification
of the GitHub attestation may fail transiently; do not treat a timeout as a
signature result or promote the candidate. Retain the 2.0.17 pin until the
isolated provenance, image and runtime gates are available and accepted.


## OpenCode candidate build and cleanup receipt — 30 November 2026

The experimental 2.4.2 candidate is not accepted. Require its exclusive build receipt and verify the exact receipt hash, candidate image ID/tag, E1 base ID, locked input digests, layer-prefix proof, and candidate-only flags before smoke. Confirm the pinned local tag resolves to that exact image. Record the build receipt hash in the smoke manifest.

Use unique run labels for candidate containers. On any interrupted Docker command, reconcile by the generated exact names and verify labels and image before cleanup. If existence or ownership cannot be established, preserve an unresolved cleanup receipt and fail the run. Never report smoke success with unresolved containers. `unknown` requires bounded and hash-linked intent/create/session/failure evidence for the exact synthetic prompt and model; file presence alone is insufficient. These checks do not authorize changing the accepted 2.0.17 runtime.


### OpenCode candidate smoke mount and final receipt — 30 November 2026

Keep probe journal on its own writable mount; candidate gets only its runtime mount and the probe receives a copy of the loopback access file. Compare container state and complete cleanup before creating acceptance. Any unresolved container means no acceptance manifest. The build-receipt digest is passed separately from builder output; the receipt is unsigned. Reject commas in Docker mount source paths. The `denied_tool` scenario must bind both provider requests to exact model/prompt, the `webfetch` call ID/name/URL and its matching permission-denied tool result. The offered function contract must require a string URL; allow exactly the formats `text`, `markdown`, and `html`; and permit only an optional timeout greater than zero and at most 120 seconds. A loopback sentinel counts every valid HTTP request regardless of method and must observe zero. This proves tool denial only after the actual candidate runtime runs. Redirect handling, per-profile token isolation and Docker interruption remain separate runtime acceptance gates.

### OpenCode tool-schema exactness — 1 December 2026

The smoke probe rejects explicit `additionalProperties` and extra constraint
keywords while allowing descriptive schema metadata. Reject unknown keys on
tool/function objects, including `defer_loading` and `strict`. Keep regression coverage
for URL length/pattern, format enum/default/constraints, timeout bounds and
constraints, boolean numeric lookalikes, and `additionalProperties` true/false.
Keep the probe, runner, runtime lock and build-helper digest chain synchronized.
Local checks are not runtime acceptance.


### Candidate unknown journal validation — 30 November 2026

Reject duplicate JSON object keys and require one complete, bounded journal bound to the exact synthetic prompt, model, create response, session and unresolved generate failure. Reject malformed/oversized/symlinked files, missing or extra records, multiple journals and any response record. Keep the probe SHA pinned in runtime lock. Local regressions are not a substitute for VM113 candidate runtime proof.

### Историческая запись E8/D12 — 4 декабря 2026

- D12: владелец засчитал ресурсное окно с измеренной длительностью 259199.137138 с (на 0.862862 с меньше строгой границы) только по observation-duration; 2161/2161 probe, 2160 интервалов, OOM=0. Исходный JSONL сохранять без редактирования. Полная D12/A22 приёмка и отдельный A22-N soak не приняты.
- Compose: фиксированная Linux x86_64 версия 5.5.1 отрендерила синтетические 18 сервисов на VM102 и совпала по portable canonical hash. Установленный 2.40.3 падает на duplicate `security_opt`. Только `config`: контейнеры не создавались.
- A22-N остаётся fail-closed. Не хватает trusted owner-lock SHA, актуальных image/runtime pins, реальных owner-network и observer receipts и проверенного atomic create handoff.
- Запись описывает только состояние, известное 4 декабря. Read-back 11 декабря подтверждает уже работающий RSS poller и запись в БД, но не полный production-стек: preparation остаётся заблокированной допуском bootstrap, локальная смена фильтра ещё не развёрнута. A22-N не принят; публикаций не было. Сверяй текущие детали по `deployment/e8/README.md` и `deployment/e8/VM113_NEWS_RU_PRODUCTION.md`.
### NTP gates for D12/A22-N — 4 December 2026

Before a new window, run `deployment/e8/ntp_preflight.py` on OMV, each PVE host,
and each networked VM/Docker host; keep JSON receipts separate from the D12
journal. Use targets `omv-observer`, `pve-host`, and `networked-host` respectively.
Only OMV may use any synchronized upstream; PVE and networked Linux guests must
select `10.20.30.143`. Containers inherit host clock. A missing/failed receipt
blocks start.
An earlier note said VM113 had no NIC; a later read-only Proxmox screen showed
`net0` on `vmbr113`. This conflict does not establish guest identity, routes, or
egress. Preserve isolation and require a separate read-only guest identity/route
check before network conclusions. Guest clock comparison is via read-only QGA;
any clock correction needs owner approval.

### NTP infrastructure handoff — 4 December 2026

Owner-reported current LAN service: OMV serves `10.20.30.143:123/UDP` from
`/opt/lan-ntp/compose.yaml` (`lan-ntp`, chrony 4.3 `-x`, read-only rootfs, no
`CAP_SYS_TIME`, clients `10.20.30.0/24`). Configured upstreams are
`ntp1.vniiftri.ru`, `ntp2.vniiftri.ru`, and `ntp.ix.ru`; reported output was
Stratum 2 / Leap Normal. Both PVE hosts select `.143` while retaining their
prior upstreams as fallback. VM100/101/102/109 reported `NTPSynchronized=yes`
and `.143` as `ServerAddress`. This is a handoff record, not fresh current
verification; always collect new read-only preflight receipts before D12/A22-N.
Docker containers inherit host kernel time. Do not connect VM113 to the LAN or
alter its QGA/guest clock until an isolated method and skew bound are approved.


### 5 December 2026 — E8 Linux and local check evidence

- VM102 targeted Linux E8 tests: 259 passed / 0 failed / 0 skipped on Python 3.12.3 under root for POSIX protected-path semantics, using an isolated `/var/tmp` venv and source archive. The synthetic path-swap test fixture was fixed to execute only under `tmp_path`; reviewer PASS; production guard unchanged.
- Full current-checkout `scripts/check.py`: passed on Python 3.12.0, package 0.15.28, 8,470 passed / 216 skipped / 0 failed; report `data/check-runs/20261204T195236Z-cf323950/report.json`. Skips include Linux/POSIX-vs-Windows, symlink privileges, and missing `TEST_DATABASE_URL`/owned-monitor PostgreSQL QA.
- No Docker images/services, inference, D12, A22-N or external delivery were launched. VM102 returned to 0 containers. These results do not satisfy VM113/A22-N or production criteria.

### 5 December 2026 — sealed Compose descriptor probe

- Added `deployment/e8/a22n_compose_fd_probe.py` as a non-authorizing probe. On VM102 it verified standalone Compose 5.5.1 SHA-256 `db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576`, passed synthetic YAML by a sealed inherited memfd `/proc/self/fd/3`, and rendered expected `config --format json` output.
- Receipt: `data/check-runs/a22n-compose-fd-probe-20261205/receipt.json`, SHA-256 `62dee3b38001c28940ffca19aa73e1edc6e181422579c4e71b155ac9d63e28ff`; probe source SHA-256 `9c6313aeca049bc78d500fdda734404f58a4950444e7dcc2e42c49f8df76a5cd`. Containers were 0 before/after; scratch files removed. One initial launch was rejected because SCP had not set execute mode; corrected on the temporary file, with no Docker call. This does not bind Docker socket identity, invoke create, or close A22-N. Keep the existing fail-closed executor and empty allowlist.

## Правила переиспользования сборщика

Используй `collect_web` и `SafeHTTP` пакета 0.15.28, которые уже подключены к NEWS. Эвристика `detect_language` даёт вспомогательный сигнал. Решение о допуске русскоязычного текста принимает действующая политика NEWS. Функция `messenger_items` преобразует уже полученные события. Подключение её к новому источнику требует авторизованного входа и проверки коллектора.

## E8 capacity gate for VM113 — 7 December 2026

VM113 A22-N create authorization is version 3 and binds exact capacity-policy
and final-observation hashes. Leave VM102 schema v1 unchanged. The observer
key must come from the owner-signed runtime-binding v3, never from ordinary
caller input. The verified filesystem inventory must be owner-bound to the
exact plan and cover `/`, Docker data root and absolute Compose bind sources.
Verify two fresh sequential signed observations and guest, daemon, mount, plan,
byte and inode bindings before consume; the consume callback repeats that
verification immediately before durable commit. Both validations currently
reuse the same signed observation bytes; they do not take a new measurement, and
the age limit does not close the capacity TOCTOU window. Keep the executable
allowlist empty until a trusted nonce-bound observer produces a fresh signed
receipt, its digest is durably stored, capacity is checked again immediately
before Docker create, and competing writes are bounded or isolated. A valid
capacity preflight remains non-authorizing. Local synthetic tests are not
Linux/VM113 or live workload acceptance.

### VM113 read-only Proxmox UI snapshot — 9 December 2026, 01:34 Europe/Moscow

The authenticated PVE UI at `10.20.30.142:8006` displayed PVE 9.2.32 and VM113
`max-postiz-cas-clone` as running, with 15 GiB configured RAM, 2 vCPU, disks
120/160/50/8 GiB, and `net0` on `vmbr113`. VM112 appeared stopped. This is a
read-only hypervisor UI observation only: it does not report guest
`MemAvailable`/PSI/OOM, mounted filesystem identity/free bytes, Docker state,
guest routes/egress, source collection, or model workload capacity. It is not a
fresh capacity receipt, a network-policy approval, or A22-N acceptance. No VM,
network, Docker, service, or guest state was changed.

### E8 nonce-bound capacity verifier — 7 December 2026

`deployment/e8/a22n_capacity_challenge.py` and its static challenge-v1 and
receipt-v2 Draft 2020-12 schemas implement only an offline verifier. Challenge
v1 uses a random 32-byte nonce, request UUID, VMID 113, exact policy/plan/runtime
binding hashes and a maximum 30-second UTC window. Receipt v2 is Ed25519-signed
and checked against a separately supplied owner-pinned public key/key ID; its
observer ID remains a distinct identity. The verifier checks exact challenge
bindings, fresh observation time, guest/Docker identities, monotonic sequence,
caller-provided replay snapshots, plan-bound filesystem identities and both
capacity floors. Replay snapshots are mandatory inputs and receipt digests use
the canonical signed envelope, and its payload binds SHA-256 of exact challenge
bytes. Canonical Base64 signature encoding is required. Canonical challenge form is checked, but the
verifier cannot prove challenge provenance; a trusted caller must pass the exact
bytes returned by the local generator. Verification does not atomically
consume/advance replay state; the caller must serialize and durably commit that
state. It reuses the established E8 mount inventory validator.

Do not treat this as an observer service or live measurement. It does not create
private keys, fetch receipts, persist replay state, call Docker or authorize
execution. Its return status is explicitly non-authorizing. Keep the executable
allowlist empty; no VM/runtime, historic schema, executor or authorization path
was changed. Targeted synthetic tests passed 50 cases; no VM113 or Linux live
measurement was run.

### E8 atomic capacity receipt replay consume — 7 December 2026

`deployment/e8/a22n_capacity_replay.py` stores verified capacity-receipt replay
state in a separate schema-versioned SQLite database. It atomically records
nonce, canonical semantic payload digest, canonical signed-envelope digest,
raw envelope digest, request ID, observer/key identity and sequence. A writer
transaction serializes consume and updates the monotonic sequence per
observer/key scope. This store is separate from the production authorization
consume ledger; never auto-migrate or share its v1 schema. It fails closed for
missing, corrupt, unavailable or wrong-version state and returns only
`nonce_bound_capacity_receipt_verified_not_authorized`. No observer, signing,
authorization, Docker or executor action is connected. Linux provisioning,
ownership, filesystem durability and live VM113 checks remain unverified. A
lost commit acknowledgement is reconciled from a fresh connection using the
exact receipt row and sequence; failed or conflicting read-back is explicitly
unknown and never authorizes downstream work. Full `sqlite_master` inventory
is exact: triggers, views, added indexes, and any unrecognized object fail
closed before insertion.
Parent/file device and inode are rechecked after open, before commit, after
read-back and during lost-ack reconciliation. An identity change detected at
these points yields unknown; this is best-effort, not race-free connection/inode
binding, and assumes an immutable root-owned `0700` directory with no concurrent
privileged writer. The ledger has no anti-rollback anchor, so production stays
blocked until secure path binding, a trusted monotonic checkpoint and tested
restore reconciliation exist.

## E8 separate NEWS/control-plane Compose pair — 9 December 2026

The deterministic offline contract is `deployment/e8/news_compose_topology.py`
and `deployment/e8/news-control-plane-compose-manifest.json`. It reuses the
exact 0.15.28 `instance_plan` renderers. Control owns one internal network;
NEWS references its exact name as external and only `profile-api` joins it.
Exact service-field values, mounts, tmpfs, secrets, volume options, network
attachment options, duplicate mapping keys and rendered image references are
checked. Rendering uses captured dependency bytes in an isolated subprocess;
the parent independently validates service documents and manifest hashes.
`python -I`, the reduced environment and copied snapshot are not an OS/network
sandbox: the subprocess retains the caller's privileges. Only use this renderer
with reviewed, hash-pinned source; do not execute untrusted source in it.
The paired output covers the paused
profile/control-plane base only; poll/prepare/model overlays and external owner
identity are not included. It is not runtime evidence or authorization. The old
18-service combined render remains a historical fixture, not a production pair.
Keep create/execution allowlists closed until separate owner-bound receipts and
live runtime evidence pass.

### E8 VM113 capacity handoff — 9 December 2026

Current contracts are capacity receipt v3, separate replay ledger schema v1,
and VM113 owner authorization v4. Authorization v4 binds the fixed plan,
policy, runtime-binding hash and exact Docker network IDs but not a future
receipt digest. The verification helper is explicitly non-executable; its
`reported_networks` argument is a caller claim, not live Docker evidence, and
its maximum lifetime is 300 seconds. V2 capacity receipts cannot satisfy the
VM113 create gate. Replay success remains `verified_not_authorized`.

Do not re-enable `consume_vm113_authorization` or the create executor until an
authenticated one-shot external observer transport, owner-derived verifier
inputs, an independently anchored replay/restore mechanism, exact v3 receipt
check, full writer/lifecycle fence and final immediate capacity measurement
through the single exact create have all passed independent Linux review.

For future VM113 create integration, call only
`consume_vm113_capacity_receipt_v3`; the generic replay API's v2 compatibility
is historical and must never satisfy the create gate. The v3-only adapter itself
is non-authorizing and still needs verifier inputs derived from owner-signed
bindings.

Receipt freshness, including in the static bundle loader, is the minimum of the
signed policy's `max_receipt_age_seconds` and the verifier hard limit of 20
seconds. Reject an over-age receipt before replay consumption or verified status.
Bound both v2 and v3 sequence values to signed SQLite 64-bit integers before
ledger writes; do not rely on a database binding error.

The evidence replay ledger is capped at 100,000 receipts and 256 observer/key
scopes. Reaching either limit rejects new consumption without deleting history;
expiry equality is rejected. Do not add automatic pruning: a reviewed migration
and replay-preserving restore procedure is required first. A local synthetic
warm-cache benchmark at 100,000 rows completed validation in 1.215 s and replay
snapshot creation in 0.176 s, with 26.7/29.4 MB peak Python allocations. This
excludes SQLite native memory and process RSS; repeat under Linux with expected
storage/concurrency before production.
For v2 receipt validation, reject `observed_at == expires` as outside the
challenge interval before testing future-time status. The exact boundary has a
synthetic regression; it does not authorize or prove a live observation.


### E8 owner-trusted receipt preflight — 9 December 2026

`consume_vm113_capacity_receipt_with_owner_trust` validates owner-pinned
authorization-v4, exact raw runtime-binding-v3 bytes and runtime identity;
derives the observer key from that owner binding; validates the
observer-signed policy and mount inventory; checks challenge bindings; and
consumes receipt-v3 replay state. Success remains
`vm113_capacity_evidence_verified_not_authorized` (replay status
`verified_not_authorized`); this is not authorization consumption, Docker access, or
executor enablement. The calling layer still owns provenance for supplied
`measured_network_ids` and `runtime_identity`. This helper does not prove live
held-socket provenance and does not launch observer transport. Windows tests use
a test-only SQLite seam. Latest repeated local checks: 202 passed, 1
Windows-only skip; targeted Ruff and `git diff --check` passed. No live
VM/Linux/Docker/production-ledger evidence exists.

The existing prestart-bundle manifest v1 and authorization-v2 fixture are
historical and rejected by the current loader. Current signed-bundle verification
requires authorization-v3, runtime-binding-v3, owner-bound observer trust and two
signed capacity observations, which the v1 manifest cannot carry. Do not treat
the downgrade guard as acceptance. A versioned manifest that transports those
exact inputs remains an E8 blocker; keep executor and create allowlists closed.


### E8 replay lookup implementation — 10 December 2026

The 0.15.28 evidence replay path checks the candidate nonce and canonical envelope digest through existing SQLite UNIQUE indexes and reads latest scope sequence by its primary key. Database validation compares per-scope latest sequence/request ID in SQL without retaining the complete receipt history in Python. Full integrity and row-count checks remain; end-to-end work is O(n) to the 100,000 receipt / 256 scope limits. Preserve replay history, fail-closed boundaries and schema. This is not an anti-rollback anchor, restore proof, observer transport, execution authorization or Linux/VM113 acceptance.

## NEWS RU, 16 декабря 2026

Проверяй паузу RSS и отсутствие активных операций перед общей копией.
Снимай только собственную паузу по CAS. Не переноси утверждения о тестах
постоянной политики в статус рабочего контура без чтения результата
у потребителя. Подпись правил хранилища не разрешает публикации.


## NEWS RU на VM113. Хранилище и первый выпуск от 17.12.2026

При обслуживании NEWS RU не подменять полные замеры прежней версии счётчиками тома. Использовать явно закреплённый v3. Сохранять ручные паузы и неизвестные исходы. Для первого выпуска получить согласование конкретной ревизии, источника, времени и обеих целей. Диск VM113 не расширять.


## VM113 / NEWS RU — Go, 18.12.2026

На VM113 сохраняй раздельные режимы Go-сканера. Рабочий режим выдаёт только квитанцию v3, диагностические volumes и inventory не участвуют в подписании. Учитывай идентификатор монтирования и жёсткие ссылки. Не открывай вложенные файловые системы и цели символьных ссылок. Сохраняй единственного издателя. Порядок проверки описан в deployment/storage-scan/README.md.

## NEWS RU 0.15.28. Проверка первой строки канала

В selective-v3 причина channel_lead_equivalent допустима только для разрешённого facts-v1 с точной опорой на первую строку и подтверждающим контекстом. При перестановке частей сохраняй место, действие, объект и статус планов. Отмена проекта, изменение числа или географии исключают этот путь. Пропущенное ревью не отмечай пройденным. Ministral остаётся в резерве без вызовов. Право на обработку с ИИ проверяй отдельно от доступа к каналу.
На 21 декабря 2026 года на VM113 установлен обработчик 9d59a4c009f1. В профиле 169 настроены 66 RSS и четыре маршрута импорта. Отдельно опрашиваются 10 Telegram и 10 MAX. Подписанная политика хранилища № 14 сохраняет контроль свежести замеров и проверенного восстановления. Новая проверка первой строки испытана в изоляции и в рабочий обработчик не включена.
