# Техническое задание: многофункциональная редакционная платформа в Docker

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

## NEWS-05. Уточнение для VM113 от 19.12.2026 · агент 0.15.28

Для экземпляра `news-ru-production-vm113` с `topics.languages=["ru"]`, `pipeline.translation="none"` и `NEWS_RU_INPUT_DIAGNOSTIC=1` в RSS и news-prepare этот раздел имеет приоритет над прежними языковыми критериями NEWS-05 и приёмки. Остальные профили и строгий режим сохраняют свои ограничения.

* Сбор, отбор, подготовка, Qwen, Ministral и Hub сохраняют оценки входного языка. Смешанный, неопределённый или иной язык сам по себе не блокирует материал. Hub сохраняет исходный сигнал в `source_language_diagnostic`. Отказ модели или повреждение её ответа остаются ошибками. Выпуск остаётся русскоязычным без MADLAD.
* Повторный отбор возможен только для свежего одиночного события с исключительно языковыми причинами отказа без завершённых попыток. Сохраняются история отказов, права, точная ссылка, география, свежесть, дедупликация и проверка фактов. Неизвестный исход требует сверки.
* Короткая заметка V18 содержит два утверждения своими словами. Допустимы названия в кавычках и отдельные совпадающие фразы. Прямая речь и копирование предложений запрещены. При доказанном копировании допустима одна зафиксированная заранее попытка перефразирования с сохранением исходного ответа и повторной проверкой. Оборванный ответ не считается готовой заметкой.
* Независимый редактор получает заголовок источника и полный текст вместе в поле «Оригинал». Название организации не доказывает место события. Заголовок не заменяет текстовую опору утверждения. Допустим пропуск второстепенной детали без искажения смысла. Сохраняются тип устройства, адресат, имена, числа, даты, отрицания и оговорки. Отказ независимого ревью не превращается в одобрение.

Приёмка требует проверить разногласие моделей о языке, отказ по географии при включённой диагностике, заголовок МЧС с Петербургом, тип извещателей, подмену чисел и несовпадение версии промпта. На VM113 сверить образы, флаги, запись PostgreSQL, отсутствие дубля и фактическое ревью новой ревизии. Для первого поста согласовать текст, источник, время по МСК и оба адресата. Проверить каждую доставку чтением канала.

## NEWS-GO-01. Перенос подготовки и шлюза на Go · 19.12.2026

Цель — две самостоятельные службы Go в Docker, полностью выполняющие функции соответствующих процессов Python без вызова старого обработчика. Базовый агент 0.15.28, Hub, PostgreSQL, политики и история сохраняются. Раздел D10–D12 о [сканере хранилища](deployment/storage-scan/) действует отдельно.

1. [news-prepare](deployment/news-prepare-go/) забирает только разрешённые свежие материалы своего профиля. Проверяет подписанный допуск, права, географию и дубли. При потере лидерства прекращает работу, открывает новую сессию PostgreSQL и получает эксклюзивную блокировку до следующего задания. Фиксирует попытку до обращения к модели. Сохраняет входы, ответы, отказы, опоры утверждений, точную ревизию и квитанции в совместимом формате. Не получает права согласования или отправки.
2. [model-gateway](deployment/model-gateway-go/) проверяет отдельный токен профиля, серверные разрешения операций, модель, ограничения размера, времени и параллелизма. Проверяет соответствие версии и хеша промпта при выборе схемы. Сохраняет совместимость ответов и ошибок. Произвольные адреса, переходы и прямой доступ к моделям из обработчика исключены.
3. Для Go-обработчика закрепляется отдельный OpenCode 2.6.4. Сверяются артефакт, авторизация и версия API. Исторические квитанции 2.0.17 и V17 воспроизводятся по исходным правилам. Новые материалы используют V18, диагностику входного языка, Qwen и независимый Ministral без перевода. При неизвестном исходе повтор запрещён до сверки.
4. Приёмка проводится в изоляции на одинаковых входах. Сравнить запросы и структурированные результаты Python и Go на фиксированных ответах, затем проверить реальные вызовы обеих моделей, записи PostgreSQL и чтение ревизии из Hub. Измерить задержки, CPU и память. Проверить чужой токен, неверный хеш, просроченный допуск, потерю соединения, перезапуск, неизвестный исход и отсутствие повторов. Заглушки не подтверждают рабочую генерацию.
5. На VM113 сначала проверить замену шлюза и возврат на Python. Затем проверить замену обработчика вместе с его OpenCode и обратное переключение. Дождаться завершения активных операций, исключить второго владельца очереди, сохранить ручные паузы и все квитанции. При расхождении вернуть закреплённые образы и настройки без переоткрытия заданий. Подтвердить по процессам, журналам и БД. Перенос не блокирует первый выпуск и не разрешает публикацию.

## NEWS RU на VM113. Контроль места для исходных ответов RSS

При расчёте бюджета news.editorial-state учитывать отдельно итоговые объекты, временные фрагменты, манифест и таблицы PostgreSQL. Прогноз строить по фактически занятым блокам. Сумма размеров ответов по строкам новостей повторно учитывает общий исходник. Превышение лимита класса и исчерпание места на томе показывать владельцу раздельно.

Подготовленная операция C05 требует явного разрешения в правилах обслуживания. При его отсутствии допустим только отчёт. После разрешения отдельный процесс обслуживания обрабатывает до 32 точных ссылок за проход, начиная со старейших завершённых загрузок NEWS RU. Возраст от 24 часов считать по finalized_at. Под блокировкой повторно сверять владельца, назначение, операцию, квитанцию, байты объекта и каждого временного фрагмента. Запретить затрагивать незавершённые загрузки, оригиналы, индексы, историю и связи. Сохранить требования к актуальности замеров, резервной копии и восстановлению. Права обслуживания сборщику не передавать.

Приёмка требует нулевого удаления при повторе той же партии, точного чтения исходника и квитанции, отказа при повреждении, сохранения незавершённой загрузки и измеренного изменения свободного места. После обновления подписанного снимка подтвердить возобновление опросов через PostgreSQL с сохранением ручных пауз. Проверка на копии не закрывает рабочую приёмку.

## NEWS RU на VM113 от 15 декабря 2026 года

### D10–D12. Автоматическое продление допуска NEWS RU на VM113
Владелец утверждает и подписывает постоянную политику при первоначальной настройке и изменении правил. Она задаёт экземпляр, доверенные ключи, тома, операции, резервы, расписание копирования и пределы давности доказательств. При неизменных правилах календарная дата, очередной backup, новый замер и смена их SHA-256 не требуют ручного owner-lock или подтверждения хеша.

Сервис автоматически измеряет свободное место и inode каждого тома, рост PostgreSQL и WAL. По расписанию он создаёт согласованную копию, проверяет восстановление на изолированной копии без отправителей и обновляет подписанный снимок. В отдельной цепочке доказательств проверяет подписи, хеши, соответствие политике, время, монотонность поколений и связь восстановления с конкретным архивом. Повреждение, подмена или потеря тома, нехватка резерва и просрочка обязательных измерений закрывают затронутые операции. При проблеме уведомить владельца с указанием экземпляра, причины, затронутых операций и необходимых действий.

Приёмка требует пройти без участия владельца очередной backup и restore, обновить снимки и пересечь прежний срок ручного продления. Подтвердить по БД продолжение RSS, подготовки и разрешённых операций с синтетическим транспортом. В изоляции проверить порчу архива, недоступность тома, заполнение диска и остановку измерений. После исправления и свежей проверки снимается только автоматическая блокировка. Ручные паузы и неизвестные исходы сохраняются.

Переход с v2 выполняется через параллельную проверку без второго писателя. Сверить доверие, последнюю принятую последовательность и решения обеих схем, затем атомарно переключить единственного издателя. До проверенного перехода действуют проверки v2. При откате запрещены возврат к просроченному снимку и сброс истории. Это требование заменяет прежний порядок регулярного ручного продления только для NEWS RU на VM113 после миграции.

## NEWS RU от 13 декабря 2026 года

[Техническое задание](docs/NEWS_RU_MULTISOURCE_SPEC.md) и [промпт выполнения](prompts/NEWS_RU_MULTISOURCE_PROMPT.md)
задают расширение действующей редакции на VM113. Начать со сверки 565 записей
и 150 RSS. Использовать агент 0.15.28, штатный опрос, PostgreSQL и Postiz.
Считать редакцию один раз независимо от числа площадок. Сбор, подготовка
и публикация требуют отдельных прав. Проверить восстановление копии перед
изменением рабочей БД. Сохранять историю и паузы. Для первого поста согласовать
текст, ссылку, время по МСК и оба канала. Не запускать GitHub Actions.


### E8 sequential final-observation coordinator — 10 December 2026

`deployment/e8/a22n_final_capacity_observation.py` adds a local synthetic
coordinator for two ordered challenge/receipt rounds. Each round creates a new
nonce-bound challenge, performs exactly one observer exchange, then exactly one
durable verified consume before the next round. It requires increasing receipt
sequence and observation time, rejects replay through the challenge verifier
and replay ledger, and returns `executable=false`. Exchange/consume errors are
not retried. The transport and consume callback are injected seams: production
must bind them directly to the trusted owner-pinned observer and durable replay
path. This helper does not establish that provenance and does not authorize or
invoke Docker. A failed post-consume monotonicity check can leave the receipt
spent; reconciliation is required and retry is forbidden. The VM113 executor
and authorization consumer remain fail-closed pending authenticated transport,
anti-rollback/restore proof, writer fencing, atomic Docker handoff, Linux
read-back and A22-N workload acceptance.

### E8 bounded Docker inventory reads — 11 December 2026

Read-only Docker API calls must use an absolute monotonic deadline as well as a
per-operation socket timeout, because a peer can keep an inactivity timeout alive
by slowly sending bytes. Each JSON response is capped by the smaller of its
per-read timeout and the shared deadline. Multi-request project inventory and
inspect operations share one deadline capped at 300 seconds across the initial ID
list, container details and final ID recheck; each default per-read cap is 8
seconds. Expiry fails closed with a stable reason code. This bounds the local
observer; it does not establish trusted Docker state, authorize container creation,
or replace Linux/VM acceptance or representative capacity measurements.

Состояние документа сверено 11 декабря 2026 года; датированные записи ниже
сохраняют историю проверок. Последняя read-only сводка VM113 находится в
[`README.md`](README.md) и
[`deployment/e8/VM113_NEWS_RU_PRODUCTION.md`](deployment/e8/VM113_NEWS_RU_PRODUCTION.md):
RSS→PostgreSQL подтверждён для установленного образа, сбор разрешён, подготовка
закрыта bootstrap policy, прямой DNS к 47news из гостя не подтверждён. Это
операционный снимок, не изменение нормативных критериев E0–E9; A22-N и полная
приёмка остаются открыты.

### E8 A22-N local image IDs under Docker 29 containerd store — 4 December 2026

Read-only VM102 evidence: Docker 29.1.3, Compose 2.40.3, `io.containerd.snapshotter.v1`, namespace `moby`. For each of five images, inspect of the locked OCI target descriptor returned that digest as local `.Id`; config digests were not addressable images and RepoDigests were empty. Runtime lock schema v2 separates `target_descriptor_ids` (local Image IDs for this observed store) from `config_ids` (archive integrity digests). Compose references must be named local aliases derived from the target ID; the runner verifies alias-to-ID readback before `compose config`. Docker operations remain behind the existing closed execution gate; this code change does not authorize loading images or creating containers.
Повторное окно D12 на OMV начато 1 декабря 2026. Сбор ресурсов VM113
используется для A22 вместе с независимым статусом гипервизора, журналом
watchdog и доказательствами рабочей нагрузки. Прежний Windows-журнал
содержит разрывы. См. [инструкцию D12](deployment/e8/D12_EXTERNAL_MONITOR_WINDOW.md).

### Базовая версия исходников — 30 ноября 2026

Текущий рабочий checkout выровнен с утверждённым source snapshot для пакета
`0.15.28`; SHA-256 snapshot:
`7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`.
`pyproject.toml` и module metadata объявляют 0.15.28; все 205 package files
(199 Python modules и 6 bundled resources) побайтно сверены с утверждённым source
snapshot. Сохранён pinned dev extra PyYAML текущего checkout; application runtime
dependencies и approved wheel не менялись.
245 companion test files присутствуют из snapshot; два browser fixture files
дополнительно hardened для зарезервированных Windows TCP port blocks. Сверены также
MADLAD HTTP handler, readback helper и check runner. Тесты создают только metadata
stubs для wheel verifier и не используют предыдущие runtime packages.

Canonical `python scripts/check.py`: **8,464 passed, 216 skipped, 0 failed/errors,
1 warning**; отчёт `data/check-runs/20261130T193149Z-c94a3f09/`. Skips перечислены в
отчёте и относятся к Linux/POSIX API, Windows symlink privileges и отсутствующему
явно заданному disposable PostgreSQL URL. Это не доказывает Linux runtime,
PostgreSQL, Docker image, VM113 deployment или live acceptance. E2 OpenCode candidate
2.4.2 не заменяет действующий 2.0.17 pin и остаётся непроверенным runtime.

Отдельный прогон 1 декабря на Windows с PostgreSQL и агентом 0.15.28
завершил все девять этапов `scripts/check.py --postgres`. Pytest:
**8 648 passed, 43 skipped, 0 failed/errors**. Отчёт и JUnit сохранены
в `data/check-runs/20261201T060800Z-08d79dd3/`. Пропуски связаны с
Linux/POSIX API, правами Windows на символические ссылки и отсутствием
отдельного PostgreSQL стенда для monitor QA. Этот прогон не проверял
VM113 или доставку внешним адресатам.


Версия документа **1.0.17**, 5 декабря 2026, Europe/Moscow.
Статус: спецификация реализации. Основание: поручение владельца, уточнение о
максимальном переиспользовании кода, [живой аудит](PROJECT_AUDIT.md),
[правила проекта](../AGENTS.md). Версия документа не является версией Python-пакета.

## 1. Цель и ожидаемый результат

Превратить действующую научную редакцию в один расширяемый продукт,
который разворачивается полностью в Docker и создаёт независимые экземпляры:

| Профиль | Содержание | Основные режимы |
| --- | --- | --- |
| `news` | Свежие новости по одной или нескольким темам | Краткая новость, дайджест, обновление события |
| `recipes` | Переведённые и проверенные рецепты | Рецепт с изображением, подборка; видео по включённой возможности |
| `finance` | Финансовые события и фактические данные | Новости, обзор рынка, сводка показателей |
| `trend_media` | Картинки и видео по актуальным темам | Лицензированная подборка, генерация изображения, генерация видео |
| `science_legacy` | Существующий научный канал | Совместимость действующего цикла и сохранённой истории |

Одни образы и репозиторий используются всеми экземплярами. Новая тема, источник,
расписание или канал задаются конфигурацией. Новый тип обработки добавляется
модулем за стабильным контрактом. Четыре копии исходников с разошедшимися
отправителями и очередями не являются результатом этого ТЗ.

Максимальное переиспользование — обязательное ограничение проектирования:
сохранять проверенные механизмы, оборачивать их интерфейсом и извлекать предметную
логику постепенно. Полная перепись приложения не входит в базовый план.

Приоритет первой редакции-кандидата на выпуск — NEWS в отдельном русском режиме
без перевода исходного материала: `topics.languages=["ru"]`,
`pipeline.translation="none"`. Существующий многоязычный режим остаётся отдельным
выбором. NEWS первым проходит полную синтетическую и изолированную приёмку;
recipes, finance и trend-media можно разрабатывать параллельно, но выпускать по
одному после NEWS. Порядок разработки не является разрешением production-перехода:
E9 и реальные публикации требуют отдельного поручения. Русский режим не отменяет
права, свежесть, дедупликацию, проверку фактов, независимую ревизию, точное
согласование и обработку `unknown`.

## 2. Объём и границы

В обязательный объём входят Docker-дистрибутив приложения и зависимостей,
Postiz, PostgreSQL, браузер MAX, Telegram adapter, модели/шлюзы, проверки,
медиаобработка, восстановление, мониторинг, резервирование и документация.
Основная пользовательская панель — Postiz с расширением редакционных настроек.
Существующий Android-клиент и gateway сохраняются как дополнительный интерфейс.

На хосте допустимы ОС, Docker Engine/Compose, драйверы GPU, необходимые механизмы
изоляции ядра, монтирование дисков, синхронизация времени и системный доступ
администратора. Python/Node/Java приложения, scheduler, пользовательский Chromium,
модели, proxy приложения и restart helper не должны зависеть от установки на хост.
Контейнеры продолжают зависеть от ядра/драйверов: Docker не виртуализирует GPU.

Два поддерживаемых размещения:

1. **Автономная VM:** стек экземпляра и необходимые модельные контейнеры на одной VM,
   если измеренные ресурсы достаточны.
2. **Редакции + общий AI-стек:** отдельные Compose-проекты редакций и контейнерные
   модельные узлы на других серверах. Зависимости, версии и квоты объявлены явно.

Режим подключения к старым systemd-моделям допустим только как переходный
`legacy-external`, помечается незавершённой контейнеризацией. Итоговая приёмка
полного переноса не допускает обязательных прикладных служб вне контейнеров.
Облачный провайдер может быть явно выбранной внешней интеграцией, но не скрытым
обходом требования перенести собственные службы и не автоматическим fallback.

Не входят в начальную поставку: публичный SaaS для чужих организаций,
Kubernetes, торговые операции, обход доступа к источникам, автоматическое
включение Reddit, разработка новой Android-программы и рекламной CRM с нуля.
Спецификация рецептов с комментариями/заказами/рекламой сохраняется; эти расширения
включаются отдельными этапами после основного кулинарного конвейера.

## 3. База и обязательная карта переиспользования

**BASE-01.** Перед реализацией зафиксировать установленную 0.15.28 и её полный
источник. Проверить расхождение старого `/opt/max-postiz/src`, wheel, local HEAD,
незакоммиченных изменений, образа Postiz, gateway, recovery и схем БД.
Сохранить исходники, patch, hashes и manifests; секреты/БД/browser profiles
переносятся отдельным приватным путём. Чужие незакоммиченные изменения не менять.

**BASE-02.** Создать `docs/REUSE_MANIFEST.md` и машиночитаемый manifest со столбцами:
исходный путь, commit/patch SHA, роль, действие `reuse/wrap/adapt/new`, целевой
модуль/контейнер, переносимые тесты, лицензия, причина изменения, результат.
Этот manifest входит в критерии каждого этапа. `new` должен иметь обоснование,
почему найденный готовый код/контракт нельзя использовать напрямую.

**BASE-03.** Обязательные кандидаты переиспользования приведены в
[карте аудита](PROJECT_AUDIT.md#6-что-переиспользовать-и-что-добавить).
Приоритет: актуальные `db/hub/server_state`, claims/CAS/ledger, резерв,
MAX/Telegram transport, readback, Postiz provider, quality, backup, monitor,
контейнеризация gateway и восстановительные изменения, обнаруженные при аудите
исторического диапазона 0.15.25–0.15.28. Этот диапазон задаёт область поиска и
сверки истории, а не перечень допустимых runtime-версий: переносимый snapshot,
исполняемый код и образы используют только 0.15.28 и явно проверенные патчи к
нему.

**BASE-04.** Рецептурный комплект `MAX postiz recept` импортировать как версионированный
источник требований и контрактов. Сохранить S01–S42 и интеграционные схемы с hashes.
Роли не требуют 42 одновременно запущенных контейнеров: совместимые роли могут
использовать один образ/процесс, если не теряют договорённые интерфейсы,
владельца состояния, ограничения доступа и проверяемую заменяемость.
Изменение контракта оформлять новой версией с адаптером и тестами, не переписыванием
зафиксированного пакета. Сохранить трассировку старых R/N/C/I/S в новые требования.

## 4. Целевая архитектура

```mermaid
flowchart LR
  U["Владелец: Postiz / Android"] --> API["API управления экземпляром"]
  SRC["Разрешённые RSS / API / HTML / тренды"] --> ING["Сбор и нормализация"]
  ING --> DB[("PostgreSQL: задания, история, claims")]
  DB --> PREP["Подготовка + модуль профиля"]
  PREP --> AI["Общий или локальный Docker AI-стек"]
  PREP --> QA["Независимая проверка и права"]
  QA --> RES["Готовый резерв с TTL"]
  RES --> PLAN["Планировщик и точные approvals"]
  PLAN --> PUB["Отправитель: один владелец адресата"]
  PUB --> MAX["MAX browser transport"]
  PUB --> TG["Telegram transport"]
  MAX --> REC["Сверка и квитанции"]
  TG --> REC
  REC --> DB
  API --> DB
  MON["Независимый монитор и recovery"] --> DB
```

Ядро отвечает за состояние, задания, политики, согласование, квоты, расписание,
доставку и аудит. Профиль отвечает за предметный документ, выбор стадий, проверки
и представление. Сборщики и генераторы подключаются как адаптеры.

PostgreSQL — источник истины собственных jobs, leases, approvals и попыток.
Для первой реализации использовать существующие durable claims и очередь на БД;
Redis не становится вторым журналом права отправки. Уже нужные Postiz Redis/
Temporal сохраняются. Удалять Temporal/Elasticsearch либо заменять Postiz можно
только после отдельного доказательства совместимости, а не ради уменьшения YAML.

### Контейнерные роли

Таблица ниже описывает целевые функции, а не exact service inventory E8 NEWS RU.
Исторический selected offline single-project render насчитывает 18 default services
плюс opt-in `profile-control-role-init`; manifest `offline_full_merge_probe`
классифицирует его только как synthetic model/dependency fixture, не production
топологию или acceptance. Production boundary — два Compose projects: отдельный
control-plane owner создаёт `internal=true` network; NEWS ссылается на него как
`external=true` и содержит только `profile-api`, `news-poll-worker` и
`news-prepare`, без Postiz/OpenCode/control DB. Owner ID/receipt не установлены.
В generated NEWS `instance.yaml` внешняя сеть `control` назначена только
`profile-api`; PostgreSQL, инициализаторы, poll/prepare workers и Postiz в неё
не входят. Перечень `external_networks` и конфликт `external=true` плюс
`internal=true` относятся только к historical single-project diagnostic
fixture. SHA generated artifacts проверяются для snapshot provenance, но не
являются production pins.
Сначала владелец control plane должен создать и независимо проверить сеть;
после этого NEWS может ссылаться на неё как на внешнюю. Это требуемый порядок
архитектуры, а не разрешение запуска. Регрессия читает байты сгенерированных
`generated/control.yaml` и `generated/instance.yaml` из snapshot, сверяет их
записанные SHA-256 и проверяет отдельные project names, состав сервисов и
разницу между owner-created и NEWS-external network definitions. Она не
подтверждает реальный ID сети или межпроектную связность.

| Роль | Что переносится/добавляется | Состояние и граница |
| --- | --- | --- |
| `edge` | nginx/reverse proxy, TLS/явный LAN-профиль | Публикует только UI/API; внутренние порты закрыты |
| `postiz` | Существующий проверенный образ и патчи | Собственные БД/uploads, exact provider guard |
| `editorial-api` | server_api/BFF contracts | Не запускает отправителя побочным эффектом старта |
| `collector-worker` | RSS/JSON/HTML + профили источников | Курсоры и raw по экземпляру; нет ключей публикации |
| `prepare-worker` | Проверенный цикл подготовки через profile adapter | Claims в PostgreSQL; не держит sender lock во время inference |
| `scheduler` | reserve/slot/approval planning | Единственный активный владелец планирования экземпляра |
| `publisher` | Старый dispatch orchestration | Fencing по адресату, ограниченные транспортные права |
| `max-browser` | Chromium/Playwright + Xvfb при необходимости | Один writable профиль; CDP только внутри сети |
| `owner-login` | VNC/noVNC и ручной вход | Опциональный профиль; не второй браузер над тем же каталогом |
| `telegram-adapter` | Существующий Bot API adapter | Отдельные receipts и токен; может быть ролью образа publisher |
| `reconciler` | Readback, проверенные recovery-процедуры | Не вызывает повтор неизвестного Send |
| `languagetool` | Текущий Java checker | Закреплённые версия/словари/параметры |
| `opencode` | Существующий локальный адаптер | Изолированный журнал; роль Qwen/Ministral сохраняется |
| `translation-gateway` / `madlad` | Проверенный Candle worker и gateway | Pins worker/weights/tokenizer/config, постоянные weights |
| `model-router` / `qwen` / `ministral` | Текущие сервисы VM109/OMV | Квоты экземпляров, GPU/CPU profile, контрактные IDs |
| `media-worker` / `generator` | ComfyUI, FFmpeg и существующий video QA | Async jobs, workflows и models с hashes |
| `editorial-db` + инфраструктура Postiz | PostgreSQL и существующие зависимости | Отдельные volumes/credentials/backup каждого экземпляра |
| `recovery-supervisor` | Изолированное управление жизненным циклом | Ограниченный административный контур, описан ниже |
| `monitor` / `backup` | Готовые monitor и backup/restore | Read-only health, off-host backup; restore только отдельной командой |
| `mobile-gateway` / `identity` | Существующий gateway/Keycloak при включённом Android | Самостоятельные версии; совместимость с действующим клиентом |
| `egress-proxy` | Только если необходим доступ к внешнему API | В контейнере, явно разрешённые назначения; без зависимости от Windows |

Отдельная E1 Compose candidate 0.15.28 состоит из новых
`deployment/e1/compose.postiz-runtime.yaml` и `compose.editorial-runtime.yaml`;
это автономный восьмисервисный offline-кандидат, не selected E8 NEWS RU merge.
Он не использует fixture `integration.py`.
`editorial-api` запускает штатный `serve --api-only`, а `editorial-integration`
запускает prepare-only adapter над существующим `ReserveServerCycle`, без HTTP API,
dispatch, Postiz sender или browser loop. Это сохраняет раздельность API и подготовки,
но не является scheduler/publisher acceptance. Postiz обращается к штатному E1 API
через только внутренний alias `host.docker.internal:8092`; `profile-api` остаётся
отдельным сервисом профилей и этими endpoints не заменяется. Все порты остаются
неопубликованными, регистрация Postiz выключена, test-only `NOT_SECURED` отсутствует.
Постоянные тома изолированы по instance ID; ограничения ресурсов заданы для всех
восьми сервисов, но их совместимость и достаточность ещё не измерены на целевой VM.
Редакционная БД (`editorial-db`) теперь входит в отдельный runtime Compose и
изолирована от БД Postiz; обе используют instance-scoped volumes. Одноразовая
миграция схемы, backup/restore и проверка credentials ещё не приняты. Текущие
пароли и internal key передаются через environment substitution в защищённом
локальном env-файле; до поддержки `_FILE` или проверенного secret mount это
production blocker. Model gateway и закреплённый путь к нему отсутствуют.
В этом E1 candidate Postiz 2.25.1 digest pin относится только к Postiz image;
остальные image refs не закреплены и полный набор receipts отсутствует. Поэтому
один digest не принимает весь стек. В выбранном E8 source merge E1
`editorial-api`, `editorial-db`, `editorial-integration` и их volumes удаляются
overlay-ом; там используется E3 `postgres`/`profile-api`. Точный E8 input order
зафиксирован в manifest `offline_full_merge_probe`. E1 и E8 Compose остаются
offline candidates, не разрешения на запуск. Остальные Compose image refs,
effective image IDs и receipt hashes пока не закреплены; canonical A22 manifest
остаётся `incomplete`, а Compose render не является разрешением на запуск. Compose
не проверяет синтаксис digest и одобрение receipt для переменных image; они явно
помечены candidate placeholders. До возможного запуска обязателен runtime
preflight для каждого точного digest и signed approved receipt. Offline preflight
code добавлен ниже, но реальных pins и receipts сейчас нет.

#### E1 offline image runtime preflight — 3 декабря 2026

Добавлены `deployment/e1/runtime_preflight.py` и закрытая JSON schema для
подписанных approved image receipts. Статические проверки связывают ровно
восемь E1 services с двумя исходными Compose-файлами, точными merged JSON
bytes, digest образа, локальным image ID, агентом 0.15.28, instance/project и
expiry. Ключ и policy hash должны поступать из независимого root-owned
read-only `/run/secrets` pin-файла; тот же pin фиксирует SHA-256 `/usr/bin/docker`.
Только после всех статических gates возможен `docker image inspect`;
build/pull/create/start не вызываются. Результат
informational-only и не меняет candidate-only execution gates. Реальные pins и
approved receipts отсутствуют, поэтому текущая production-проверка закрыта.

Один application image может запускаться разными командами. Не нужны отдельные
репозитории для каждой роли. API и scheduler нельзя масштабировать одинаковой
командой `serve`, пока она создаёт фоновые потоки отправителя.

### Изоляция копий

**ISO-01.** У экземпляра неизменяемый `instance_id`, отдельное имя Compose-проекта,
конфигурация, PostgreSQL, Postiz state, очередь, секреты, writable assets и browser
profile. Нельзя использовать постоянный `container_name` и общие внешние volumes
по умолчанию. Compose project name обеспечивает пространство имён, но само по себе
не заменяет контроль доступа и раздельное хранение. Основание:
[Docker Compose project names](https://docs.docker.com/compose/how-tos/project-name/).

**ISO-02.** Один физический адресат принадлежит ровно одному активному экземпляру.
Развёртывание проверяет реестр привязок владельца и блокирует дубликаты.
Клонирование данных сохраняет историю, но выдаёт новый instance identity и
запускается без права внешних действий. Перенос того же адресата выполняется
как cutover с отзывом прежнего владельца, не как запуск новой копии рядом.
Совместное владение одним каналом независимыми БД не поддерживается.

**ISO-03.** Общими могут быть только явно предоставленные модельные сервисы,
read-only weights/cache и инфраструктура наблюдения. Credentials, approvals,
таблицы очереди и профиль браузера не разделяются. Каждая задача общего AI-стека
аутентифицирована и связана с instance_id; лимиты не дают одной копии занять весь GPU.

**ISO-04.** На одной VM каждое внешнее имя/порт уникально; между VM — явные
адреса API, защищённый транспорт и service authentication. Docker DNS действует
внутри конкретной сети и не обеспечивает межсерверную связность автоматически.

## 5. Конфигурация профиля и пользовательский сценарий

Настройки хранятся в версионированной модели и экспортируются без секретов.
В UI обязательны: экземпляр/профиль, темы и исключения, источники, язык, формат,
расписание/часовой пояс, адресаты MAX/Telegram, режим согласования, резерв,
свежесть, лимиты моделей/медиа и состояние доступа. Настройки проверяются до
сохранения; команда содержит expected revision, actor и уникальный command ID.

Ниже целевая структура. Безопасные конфигурационные шаблоны профилей и их
проверка реализованы в `profiles/`; `instance_plan.py` добавляет канонические
SHA-256 ревизии dry-run конфигурации и общего плана. Добавлены PostgreSQL
registry-примитивы для неизменяемых revisions и уникального target owner, а также
API adapter на базе owner auth exact 0.15.28; он остаётся API-only и не запускает
worker. Версионированный DB initializer проверяет schema/DDL digest, а dry-run
план задаёт отдельную DB namespace для каждой копии. Schema v2 хранит CAS-
защищённую source-poll activation с immutable command history; owner API принимает
только exact profile revision и source IDs с проверенными rights/content-use
evidence. Активация разрешает polling scope, но не подготовку или публикацию.
Явная миграция v1→v2 проверяет pinned прежний DDL digest. Compose scaffolds now
separate the single central profile-control database/network from each instance's
own application PostgreSQL and persistent state/assets/logs/queue bind paths.
The per-instance API is scope-limited to its immutable `instance_id`; it verifies
both DSNs and loads owner credentials from local secret files. A safe one-shot
application initializer reuses exact 0.15.28 schema/state/ledger routines without
calling the remote queue reconciliation path. These are reviewable manifests,
not deployment acceptance. Postiz UI integration, runtime provisioning, control
credential/ACL isolation, cross-instance runtime tests and worker wiring remain
unfinished.
Профильные шаблоны остаются
paused/manual и не запускают публикации.

Сохранённая ревизия профиля может содержать описания источников, но каждый
источник принудительно `enabled=false`; права имеют собственные status/basis и
evidence hashes. URLs должны быть HTTPS без credentials/fragment, local/internal
hostnames и non-public literal IP. Это позволяет подготовить конфигурацию, не
включая fetch. Каталог starter templates отдельно остаётся пустым. Эти проверки
не заменяют DNS/redirect guards штатного SafeHTTP.

Для E4 добавлены pure SourceObservation builder/validation, PostgreSQL schema v5
с cursor CAS, durable poll-state CAS/event history и source-specific
rate-limit/exponential-backoff planner. Новый one-shot `news_poll_worker.py`
связывает durable poll-only activation E3 с exact 0.15.28 collector, SafeHTTP,
C05 raw receipt и существующей атомарной NEWS transaction. Успешный batch
фиксирует receipt каждой bounded response page, candidates/events, cursor CAS
и poll outcome; parse/fetch
failure сохраняет сырой receipt и failure event без изменения cursor revision;
304 обновляет только poll state. Источники сериализованы PostgreSQL advisory lock.
Перед каждым NEWS commit (success/failure/304) worker берёт shared control-plane
advisory fence, сверяет точную activation/profile revision и удерживает fence до
окончания транзакции NEWS; pause и profile update берут совпадающий exclusive
lock. Это сериализует штатную конкуренцию, пока control-сессия жива. Поскольку
control и NEWS — отдельные базы, потеря control-сессии может снять fence до
завершения независимой NEWS-транзакции. Это не строгая межбазовая гарантия паузы.
Каждый poll до fetch также получает durable control-plane lease с точными
instance/source/profile/activation revisions и poll_id. Runner завершает lease
только после выхода из внешней NEWS connection transaction и подтверждённого
commit. Запрос паузы фиксирует `pause_pending` и запрещает новые leases. NEWS
worker закрывает lease только после подтверждённого NEWS commit; API повторяет
тот же pause command и записывает `paused`, когда все leases стали terminal.
Unknown commit, потеря процесса или ошибка закрытия lease оставляют его активным
без TTL и блокируют подтверждение паузы до сверки точного poll_id.
Перед новым poll lease worker запрашивает profile-scoped assertion у отдельного
issuer по internal worker/issuer сети. Issuer независимо проверяет текущие
подписанные и закреплённые storage inputs под snapshot lock; worker не получает
issuer DB DSN и не передаёт receipt в lease SQL. Registry v7 связывает короткий
one-time assertion с poll/source/activation/profile revisions и потребляет его
атомарно с lease/event. Точный JSONB receipt хранится в immutable lease event,
и worker обязан прочитать/проверить его до HTTP fetch. Missing/invalid read-back
оставляет lease неизвестным и запрещает fetch. Reissue допустим только после
доказательства PostgreSQL, что lease отсутствует. v6→v7 применяется явной
миграцией, исторические события не изменяются; issuer port не публикуется, RPC
защищён отдельным bearer secret.
Внутренний `news_poll_reconciliation.reconcile_poll_lease` читает control lease
и NEWS events по точным instance/source/poll ID, проверяет состояние события и
канонический state hash и вызывает существующую scoped-функцию завершения только
при одном однозначном durable NEWS outcome. Неполные или отсутствующие данные
остаются `hold_unknown`; противоречие — `conflict`; потерянный ответ завершения —
`finish_unknown`. Helper не делает повторный fetch и не выводит `aborted` из
отсутствия события. Он использует отдельное idle control-соединение для финишера,
проверяет top-level commit boundary и читает обратно terminal lease. Схема NEWS
event пока не содержит activation/profile revisions,
поэтому cross-database join подтверждает instance/source/poll ID, а не независимое
совпадение ревизий. Unit/helper tests не доказывают PostgreSQL grants или работу
развёрнутой операторской процедуры. `reconciled` подтверждает terminal read-back,
но не приписывает запись конкретному вызову: finisher идемпотентен,
`mutation_performed=null`. API и NEWS worker имеют отдельные per-instance
control DB logins и секреты: API меняет профиль/activation и запрашивает паузу,
worker имеет только scoped SELECT и исполнение двух lease-функций. Для вызова из
закреплённого poll-worker добавлен one-shot CLI
`--reconcile-poll SOURCE_ID --poll-id UUID`; exit codes различают
`hold_unknown`/`conflict`/`finish_unknown`. Разрешено проверять его только на
отдельной disposable instance после D12; запуск на работающем сервере или в
активном soak не входит в эту задачу. CLI/runtime/DB grant acceptance ещё не
выполнены. Poll worker не может менять activation или
закрывать pause; API не может создавать/закрывать leases. Отдельные admin/schema
credentials не монтируются в runtime worker/API. Отдельная роль NEWS prepare
использует выданный штатным provisioning SELECT-only DSN `metrics_control_dsn`.
Перед обработкой проверяет login и сопоставление с экземпляром в реестре,
выполняет запросы в read-only транзакции. Hub DB использует отдельный
`news_prep_<instance_id>` на выделенной базе. Provisioner выдаёт права только
на подготовку. DB guards разрешают черновик на проверке и его точную первую
ревизию, fenced edit job и запрещают изменение адресатов и отправок.
Для v3 control registry нужна
явная миграция v3→v4 до provisioning worker login. Fetch/C05 capture не
выполняются под advisory fence. Результат каждого
исхода содержит `poll_lag_seconds`, который persistent runner пишет как
структурированный операторский лог; 429 применяет сохранённый Retry-After и
bounded backoff; private redirect блокируется до второго запроса, а ошибка
второй страницы сохраняет обе квитанции и не двигает cursor. Любой успешный
ответ, включая 304, полученный через redirect с зарегистрированного URL на
другой URL, завершается `SOURCE_URL_CHANGED` без кандидатов и продвижения cursor;
если в ответе были байты, они сохраняются как raw evidence. Публичный адрес
назначения сам по себе не расширяет реестр источников. Тесты используют
только синтетические HTTP/C05/DB boundaries. PostgreSQL acceptance пропущен без
изолированного DSN; runner, Dockerfile и Compose scaffold добавлены, но сборка/
запуск на VM113 и живой сбор остаются незакрытыми. Для источников с закреплёнными
URL и SHA условий worker перед сбором повторно проверяет точные bytes лицензии,
сохраняет C05 receipt и fail-closed блокирует недоступные/изменившиеся условия.
Rights gate требует именно запрошенный текстовый use; разрешение summary не
разрешает full translation/repost. Schema v4 мигрируется явно в v5; исторический
requested use остаётся NULL, без выдумывания задним числом. `news_poll_snapshot.py`
возвращает cursor и poll state
совместно с CAS revisions и отклоняет повреждённые timestamp/backoff/failure state:

Для NEWS подготовлен append-only PostgreSQL store-код с отдельной schema,
DDL digest, per-instance advisory lock и durable event/observation records.
Store сохраняет отдельный verdict topic/freshness/rights gate, включая exact
requested text use для новых observations; отказной кандидат остаётся в истории,
но не допускается к подготовке.
Штатный `news_poll_worker.py` подключает точный 0.15.28 collector к этому store
через `legacy_collector_adapter.commit_legacy_poll_batch` → `commit_source_poll_batch`,
объединяя candidates, raw receipts, cursor CAS и poll journal в одной транзакции.
Его PostgreSQL acceptance требует `EDITORIAL_NEWS_TEST_DSN` в изолированной
тестовой БД и пока не выполнен; worker/Compose runtime на VM113 также не принят.

Для E5 добавлен pure C07 normalizer с versioned conversion-rules bundles,
арифметикой `Decimal`, exact recipe revision hash и проверяемой conversion map.
Существующие v1 metric rules сохранены без изменений; v2 добавляет только явно
указанные avoirdupois ounce, U.S. measuring cup/fluid ounce, imperial fluid
ounce и metric cup. Generic `cup`, `oz` и `fl_oz` остаются неоднозначными и
возвращают `editor_required`. Для v2 зафиксированы SHA официальных источников.
`fraction_locale` валидируется по C07; исходная дробная лексема сохраняется,
но без структурированного decimal quantity нормализатор не извлекает из неё
число и возвращает `NUMBER_PARSE_FAILED`.
Адаптер сохраняет и подписанно закрепляет rules bundle в C05; `normalize_and_persist`
сохраняет точный массив `conversion_map` отдельным C05 asset, а полный
`PrepNormalizeOutput` возвращает вызывающему worker. Артефакт связывает исходный
Recipe asset в rights evidence и подписанный retention pin. Idempotency key из hashes входа,
нормализатора и адаптера. Локальный S08 worker связывает активный C04 claim с
fenced C03 Recipe/workflow/outbox commit, сохраняет C05 evidence, сверяет
неизвестный C03 ACK и завершает тот же C04 job. Синтетические fake-client тесты
не доказывают живую транзакцию/конкуренцию. `ReceptAssetStore` подключает тот же
C05 adapter к контрактным S06 HTTP operations; synthetic acceptance проверила
upload, finalize, receipt и pin. Post-fix S06 image и настоящий S08→S06 HTTP
upload/finalize/pin/readback на VM113 теперь подтверждены в synthetic isolated
smoke; полный C04/C03 service workflow не принят.
S08 Docker image build и offline C07/C05 smoke подтверждены на VM113 с exact
0.15.28 base ([evidence](deployment/e5/README.md)). Density registry,
translation/QA, полная readiness, service-to-service PostgreSQL acceptance и
recipe corpus acceptance остаются открытыми.
На 0.15.28 base добавлен runnable S06 HTTP service над существующим C05 volume
store; contract-bound auth/health и изолированный Compose реализованы. Первый
реальный VM113 запрос показал strict UTC `Z` mismatch; C05 `inspect-upload`
подтвердил staging offset 0 без финального asset. Код и contract tests исправлены;
post-fix S06 image rebuild и S08 HTTP upload/finalize/pin/read acceptance
выполнены на VM113 с synthetic rules asset; repeat build сохранил image ID,
client сверил bytes/SHA, pin и idempotent повтор. Это не полный C04 job или
C03/S04 workflow. S03/S04 runtime и C14 identity issuance остаются открытыми.
`recipe_portion_scale.py` adds a pure `RecipePortionScale/v1` operation over the
same pinned C02 Recipe schema. It scales servings and structured ingredient
quantities with Decimal ratio evidence, preserves units/steps, and returns an
editor blocker instead of a partial recipe when a quantity is not structured.
The module is dispatched by the existing C04 `normalize` task through optional
`target_servings`. Its exact payload hash covers the requested servings; portion
scaling and unit normalization are composed into one next recipe revision and
one conversion map. Editor-required results carry no partial recipe. Runtime
container and VM113 acceptance remain open.
Пакет recipes-v1 обновлён до 1.1.0: у `normalize` и `translate` envelope теперь
несёт обязательный `workflow_id`, включённый в `input_hash`. Это точный источник
идентификатора для продолжения `advance-workflow`; старый digest не совпадает.

Для E6 добавлены чистые `profiles/finance_facts.py` и
`profiles/finance_bulletin.py`: строгая provenance-модель,
Decimal-значения, market/observation/receive times, live/delayed/close freshness,
конфликт без выбора источника и раздельные relative-percent/percentage-point
вычисления. Versioned PostgreSQL store сохраняет append-only facts/conflicts
по instance, дедуплицирует exact повтор и блокирует переписывание fact ID. Рендерер
строит reviewable бюллетень только из переданных валидных фактов, сохраняет source
provenance/evidence hash, помечает stale/delayed/close и блокирует source conflicts.
Синтетические store и renderer tests прошли; отдельный PostgreSQL acceptance
пропущен без
`EDITORIAL_FINANCE_TEST_DSN`. Разрешённые поставщики/условия, poller, фактические
финансовые данные и публикационный pipeline не реализованы.

E6 source-policy increment — 30 ноября 2026: добавлен `finance-source-policy-v1`
с instance binding, revision, canonical SHA-256, exact HTTPS URL или period-bound
path template, rights evidence hash и allowlist метрик/инструментов/валют/
availability. `finance-fact-batch-v2` коммитит ID/revision/SHA этой политики в
batch digest. Importer и runtime finance profile view проверяют совпадение pinned
policy с batch и фактической provenance до любого обращения
к БД; отсутствующая, изменённая или disabled policy блокирует вход. Для новой
политики создан пустой disabled пример. Это fail-closed контракт и синтетическая
проверка, а не утверждение источника, лицензии, рыночной котировки или provider API;
поставщик/права, polling, live данные и публикационный pipeline остаются открыты.

E6 staged import increment 26.11.2026: added `finance_batch.py`, a one-shot
`finance_ingest_runner.py`, and an isolated Compose role based on the exact
0.15.28 application image. Before database access, the importer enforces a
canonical batch SHA-256, bounded size/count, exact schema, instance scope,
aware check time/TTL, validated facts and unique fact IDs, then reuses the
append-only finance store. It has no provider network or Postiz access and only
reads a staged package plus secret-file DSN. Synthetic finance tests pass and
the Compose file parses statically. Batch integrity does not prove that values
were correctly extracted or that rights are valid; the staged importer now
accepts historical facts only, preventing an unreviewed batch from supporting a
current-quote claim. No provider, PostgreSQL
runtime or Docker image build is accepted; official CBR data remains excluded
pending separate commercial/rights review.

Финансовая БД выделяется отдельно на каждый instance. Schema-owner migration,
импортёр и preview используют разные DSN/логины; миграционный secret не
монтируется в runtime-контейнеры. База фиксирует единственный instance binding,
а `facts` и `conflicts` используют ENABLE/FORCE RLS с restrictive policy по
этой записи. Импортёр/preview сверяют binding с ожидаемым instance и точным
`session_user` до чтения или записи. Writer имеет только SELECT/INSERT, preview
только SELECT; общего DSN между экземплярами нет. Пакетный instance ID и
`EDITORIAL_INSTANCE_ID` сами по себе не являются границей безопасности.
Runtime-сеть каждого профиля подключается только к его выделенному PostgreSQL
endpoint/cluster; общие DB-сети и кластер с другими профилями запрещены.
Provisioning отклоняет роли с членством в обе стороны, любым объектом во владении
и прямыми ACL вне allowlist одной finance-БД, включая default ACL и ACL
PostgreSQL 16.15; допустимые grants проверяются до каждого provisioning.
Ambient ACL `PUBLIC` ограничены CONNECT/TEMPORARY текущей БД и USAGE схемы
`public`, включая неявный default EXECUTE пользовательских функций; обе finance-
функции отзывают его, а runtime EXECUTE выдаётся только точной функции
`bound_instance_id()`.

Для E7 добавлен `profiles/trend_scoring.py` с формулой `trend-score-v1`:
per-source normalization, clipped growth, freshness и relevance; веса закрепляет
policy. Покрытие сигналами, независимыми publisher groups, регионами и freshness
отдельно входит в confidence. Stale observations не участвуют в score; одно
региональное наблюдение не даёт global coverage. `trend_store.py` сохраняет
подтверждённые observations в versioned append-only PostgreSQL schema, с
immutable history, per-instance lock и bounded replay read. Scoring повторно
использует тот же валидатор наблюдения. Schema v3 добавляет immutable score
receipts с точными policy hash, observation IDs/fingerprints и результатом;
replay загружает те же строки, проверяет их fingerprints и пересчитывает score.
Окно выборки можно задать точно. `trend_selection.py` отбирает темы только из
целых актуальных receipts по профилю score/confidence/region, категориям и
cooldown. Store сериализует выбор под instance lock и сохраняет неизменяемый
selection run и topic history; operation ID возвращает прежний receipt при
повторе/неизвестном ACK. Offline/fake tests не заменяют PostgreSQL
acceptance, требующий отдельный `EDITORIAL_TREND_TEST_DSN`; live providers,
исторические observations, разрешённые providers и media generation открыты.
Технические image/video byte checks реализованы на synthetic files, но не заменяют
проверку прав/тематической релевантности или acceptance на реальном разрешённом ассете.

E7 container increment 26.11.2026: `media_qa_runner.py` now wraps the existing
0.15.28-derived image byte verifier and FFmpeg video QA in a one-shot Docker role.
The role is network-isolated, non-root, read-only except for an exclusive receipt
directory, and bounds/validates regular input files. Synthetic runner + image
gate tests pass; Compose config parses. Receipt explicitly remains
`publishable=false`. This does not provide licensed collection, prompt/model
generation, trend evidence or live video backend acceptance; local video test
dependencies and Docker runtime are unavailable in this checkout.

E7 image output increment 27.11.2026: `profiles/comfy_image_adapter.py` reuses
the exact 0.15.28 ComfyUI workflow validation, submit, request ID and history
reconciliation to accept one bounded PNG/JPEG/WebP output. Its HTTP transport
cannot resubmit; an ambiguous or lost submission stays unknown until the same
request is reconciled. The downloaded file is SHA-bound and atomically published
without overwrite, while rights remain unknown, QA pending and publishability
false. Five synthetic tests pass on the exact 0.15.28 environment. Submit and
download evidence are separate; a durable caller must bind them to the same
request. This closes the adapter's image-output gap only: durable job
orchestration, model hash attestation, licensed sources, a real ComfyUI
image/video workflow, measured GPU/runtime, deadlines and A12/A13 live
acceptance remain open.

E7 durable generation journal increment 27.11.2026: `profiles/media_generation_store.py`
adds an instance-scoped PostgreSQL job ledger with exact immutable input
snapshot, append-only transition events, unique provider job binding and
idempotent event IDs. A claim is durable before a network call; its first
`result=transitioned` is the only permission to submit. Restart/replay returns a
duplicate receipt and cannot resubmit. `submit_unknown` can only be resolved by
an evidence-bound exact job ID; no-match/ambiguous stays unknown. Deadline and
estimated Decimal budget are rechecked before dispatch. Completion records the
actual asset hash/size, measured time/cost and non-publishable rights/QA state.
Event replay also binds remote job ID and result hash; duplicate event IDs with
different outcomes conflict. Decimal bounds prevent unbounded fixed-point
expansion, and invalid enum input types return contract errors.
The PostgreSQL acceptance scenario passed before the latest code-review fixes
against an isolated local `_test` database and rolled back; it has not been
rerun after those fixes because a local PostgreSQL server is unavailable. The
service is not wired to a generation
worker, ComfyUI, model hash verifier or QA/artifact pipeline. A13 runtime, actual
model/image/video, deadline and GPU acceptance remain open.

E7 submission orchestration increment 27.11.2026:
`profiles/media_generation_runner.py` composes the journal and Comfy image
adapter. A required model hash verifier and exact workflow/backend binding must
pass before claiming; the verifier receives the actual workflow and must bind
the verified artifact hash to its selected checkpoint. Only a newly persisted
`submitting` claim can call the provider; a blocked claim never does. A restart
in `submitting` moves to `submit_unknown` and reads the same instance-scoped
correlation ID from history+queue. The adapter hashes length-framed bounded raw
response bytes without persisting prompts/responses. This digest is a
fingerprint, not a provider signature or authenticity proof. It classifies
zero/one/multiple matches; only one exact match binds the existing remote job
ID. After submit, the runner rechecks request/workflow/backend/prompt/seed
bindings; a mismatch remains unknown instead of accepting the returned ID.
This is synthetic orchestration only: no service/Compose wiring,
model verifier implementation, live ComfyUI request, polling, image QA, or A12/A13
runtime acceptance. After review changes, local runner/adapter/store tests pass;
the PostgreSQL integration remains unrerun because the local DB runtime is absent.
The runner also requires one connected `SaveImage` node, rejects known video
sinks, and requires a separate trusted image-workflow verifier for the complete
node graph before claiming. The pinned 0.15.28 source has an `EmptyImage →
SaveImage` technical probe without a generative model and a Wan video example;
neither is an approved production image workflow/model. The adapter cannot yet
be exercised against an approved image generator. No new PostgreSQL acceptance
was run. Updated source-level verification: focused tests 22 passed with one
PostgreSQL skip; profiles+E8 521 passed with 15 PostgreSQL-DSN skips and one
warning.

E7 strict Comfy image pin increment 27.11.2026: `profiles/comfy_image_workflow_verifier.py`
loads a duplicate-key rejecting pin and validates the canonical workflow
fingerprint, exact node IDs/classes, one connected `SaveImage`, checkpoint
selection and model artifact SHA-256. Model bytes are hashed as a stream; symlink
and root-escape paths are rejected. This is a reusable verifier tested only with
synthetic artifacts and graphs; there is no approved production model/workflow,
and it is not wired to a service. Targeted tests and broader suite results are
recorded in CHANGELOG. Docker, PostgreSQL, VM113, and live ComfyUI acceptance are
not claimed.

E7 poll/download orchestration increment 27.11.2026: `media_generation_runner.py`
now polls only a durable submitted/running job's bound remote ID, hashes the
bounded raw history response (8 MiB maximum; output subfolders are capped at
512 characters/16 segments and reject Unicode controls), stages one safe output,
verifies bytes, and records append-only completion with caller-measured usage. A lost database ACK is
recoverable only when a fresh download exactly matches the existing local
file; mismatched bytes are blocked and never overwrite it. Completion remains
non-publishable with unknown rights and pending byte QA. The Comfy history
response is a fingerprint, not authenticated proof. Exact 0.15.28 synthetic
runner/adapter/store checks: 48 passed; isolated PostgreSQL test skipped because
its dedicated DSN is not configured. C05/S06 asset-store and QA wiring, worker/
Compose integration, approved model/workflow and live ComfyUI inference remain
open, so this does not accept E7 runtime. Full profiles + E8 regression on exact
0.15.28: 550 passed, 15 DB skips and one existing warning.

```yaml
schema_version: 1
instance_id: news-demo
profile: news
timezone: Europe/Moscow
paused: true
approval:
  mode: manual
topics:
  include: [космос, робототехника]
  exclude: []
  languages: [ru, en]
sources: []  # заполняются проверенными источниками, пустой список не имеет fallback
pipeline:
  translation: when_needed
  independent_review: required
freshness:
  poll_interval_seconds: 300
  max_publish_age_seconds: 7200
publication:
  min_delivery_interval_seconds: 3600
  missed_slot_policy: skip
  route_mode: independent
targets: [] # реальные каналы подключаются отдельно
media:
  mode: optional_licensed
  generation_enabled: false
budgets:
  max_parallel_preparations: 1
  max_repair_attempts: 2
```

После выбора профиля пользователь видит его обязательные поля, добавляет
разрешённые источники, проверяет пример результата, подключает отдельные каналы
и выбирает политику запуска. Автоматический режим поддерживается как конечный
рабочий режим каждого профиля после однократной явной активации его точной
политики владельцем; универсальное ручное согласование каждого будущего поста
не навязывается. До такой активации новые экземпляры paused/manual.
Историческое автоматическое разрешение науки не распространяется на новые темы.

Изменения темы, модели, рубрики, прав, адресата, текста/медиа/формата или даты
создают новую ревизию и требуют соответствующей повторной проверки/approval.
Общий pause, pause подготовки и pause отдельного канала различаются; снятие
одной паузы не снимает остальные. В UI видна причина ожидания, последний
успешный шаг, возраст данных, квота и доказательства сверки.

## 6. Общие функциональные требования

| ID | Требование |
| --- | --- |
| F01 | Один код/образы для четырёх новых профилей и науки; конфигурация проверяется схемой |
| F02 | Настраиваемые RSS/API/HTML collectors с pagination, cursor/ETag, backoff и per-source rate limits |
| F03 | Сохранять оригинал, URL, время публикации/получения, язык, parser version, права, hashes и provenance |
| F04 | Фильтр нескольких тем: ключевые слова/фразы, исключения, сущности, язык, источник, правила AND/OR; решение объяснимо |
| F05 | Дедупликация URL/source ID/content hash и близких событий; отменённое/unknown сохраняется в истории |
| F06 | Перевод только когда нужен; независимая проверка, предметные hard gates и ограниченные исправления |
| F07 | Проверка прав отдельно для текста, изображения, видео, музыки и модели; неизвестные права блокируют соответствующее использование |
| F08 | Раздельная подготовка и доставка; reserve с TTL/приоритетами; отсутствие модели не блокирует готовый резерв |
| F09 | Слоты, фактические интервалы, часовые пояса, quiet hours и лимиты по адресату; без догоняющих пачек |
| F10 | Точный snapshot связывает текст, media, формат, адресата, дату, политику и quality evidence |
| F11 | Независимые состояния MAX/Telegram и управление политикой пары; успех одного не повторяется из-за другого |
| F12 | После рестарта/таймаута — сверка durable результата по прежнему ключу; никаких слепых Send/генераций |
| F13 | Postiz предоставляет редактор/календарь/контроль; сам факт DRAFT/QUEUE не создаёт approval |
| F14 | Генерация изображения/видео как ограниченная async job с provenance, бюджетом и финальной проверкой |
| F15 | Настраиваемый анализ трендов с окном/регионом/источниками и объяснимым score |
| F16 | Русскоязычные состояния, аудит действий, роли владельца/редактора/наблюдателя и совместимый mobile API |
| F17 | Перенос/восстановление/обновление экземпляра с сохранением истории, пауз и fencing |
| F18 | Docker-управление restart/OOM без host systemctl, сохранение специальных разрешённых recovery-политик |
| F19 | Метрики источников, lag, резерв, ошибки моделей, leases, unknown, память/диск, backup и реальные доставки |
| F20 | Поставлять документацию, manifests, примеры профилей, фиксированные образы и повторяемые проверки |

Для «всех свежих новостей» покрытие определяется явным каталогом источников и
доступными страницами/API. UI показывает недоступные источники, отставание cursor,
пропуски из-за квот и последнюю успешную синхронизацию. Нет утверждения о полном
покрытии интернета. Публичный RSS или доступный URL сам по себе не разрешает
полный перевод/перепубликацию. Для источника задаются разрешённые операции:
ссылка, краткое изложение, цитата, полный перевод, медиа; основание сохраняется.

## 7. Предметные профили

### NEWS: тематическая новостная редакция

**NEWS-01.** Настраиваются темы, сущности, ключевые слова, исключения, география,
языки, авторы/издания, частота обхода и максимальный возраст новости.
Общий collector сохраняется; классификатор дополняет, а не заменяет детерминированные
фильтры. При разборе источника сохраняются `published_at`, `updated_at`, `fetched_at`;
отсутствие времени не превращается в «опубликовано сейчас».

**NEWS-02.** Один event cluster объединяет сообщения об одном событии от разных
источников. Сохраняются все ссылки и разногласия. Перепечатки одного агентства
не считаются независимыми подтверждениями. Заметное изменение фактов становится
новой версией/обновлением с пояснением, не повтором старого текста.

**NEWS-03.** Форматы: краткая самостоятельная заметка, тематический дайджест,
обновление/исправление. Название, основной факт, дата/география и ссылки обязательны.
Для спорного/неподтверждённого события — маркировка по политике или ручная проверка.
Модель не может дописывать отсутствующие факты. Публикация устаревшего кандидата
отменяется аудируемо либо превращается в явно обозначенный ретроспективный обзор.

**NEWS-04.** Предлагаемые стартовые настройки нового тестового профиля:
poll 300 секунд, TTL 2 часа, выпуск не чаще раза в час; дайджест имеет отдельное
окно. Более частый выпуск — явная конфигурация после измерения пропускной способности.
Сбор всего подходящего и публикация всего собранного — разные настройки.

**NEWS-05 (RU pass-through).** Отдельный вариант NEWS принимает только профиль с
`topics.languages=["ru"]`, `pipeline.translation="none"` и обязательной
независимой проверкой. Он не создаёт MADLAD-клиент, не вызывает `translate` и не
зависит от MADLAD health/readiness/network. До подготовки сверяются сигнал языка
парсера и фактические заголовок и текст. В строгом режиме короткий, смешанный, неизвестный или
нерусский материал не создаёт черновик и сохраняет причину отказа/карантина.
Разрешены только зарегистрированные точные URL/разделы и условия источника;
redirect за пределы записи реестра или изменение условий блокируют материал.
Статическая подсказка языка ленты хранится как отдельное свидетельство и не
подменяет язык конкретной записи. Для включённого RSS/HTML/JSON источника до
активации задаётся обязательная `article_url_policy`; disabled candidate может её
не иметь. Схемы описывают необязательное поле, чтобы сохранять такие кандидаты,
но это не гарантирует совместимость уже включённых источников: без политики
конфигурация/активация может быть отклонена до сбора; до отдельного аудируемого
обновления такой источник не запускается. Runtime collector дополнительно закрывается
с `SOURCE_ARTICLE_URL_POLICY_REQUIRED`, если получает запись без политики. Объект имеет
`article_url_policy` вида `{"origin":"https://host.example","path_prefixes":["/spb/news"]}`
в обеих действующих схемах источников. После проверки канонический URL статьи
сохраняется в `Item` и связанном материале; URL RSS/страницы источника не подменяет
его. `SOURCE_ARTICLE_URL_OUTSIDE_POLICY` означает
недопустимый URL материала. Origin
ограничен HTTPS на стандартном порту и сравнивается по схеме, lowercase hostname
без конечной точки и эффективному порту. Путь сверяется после одного percent-decode
с границей сегмента. Отклоняются чужой origin, traversal/неоднозначные кодировки,
разделители, обратная косая черта и корневой catch-all `/`. Доступность feed URL
сама по себе не разрешает любые ссылки на статьи; source rights и условия остаются
отдельным обязательным gate.

Для RU pass-through intake сохраняет раздельно сигнал парсера, подсказку источника,
эвристические признаки, отдельные признаки title/body и объединённые признаки для
аудита. Intake и preview используют общий language/script evidence helper и набор
отличительных нерусских кириллических символов, чтобы не расходиться на тегах или
письменностях. Title и body классифицируются независимо; объединённый результат не
перекрывает неизвестный или нерусский результат любого поля. Title должен содержать
не менее 6 букв, не менее одного русского лексического маркера и не менее 80%
кириллицы; короткий/неоднозначный title получает `SOURCE_LANGUAGE_UNCERTAIN`, а
явно нерусский или смешанный — `SOURCE_LANGUAGE_NOT_RU`. Body должен содержать не
менее 30 букв, не менее одного русского маркера и не менее 80% кириллицы.
Порог одного маркера и расширенные RU/BG словари задаются только явным профилем
`news_ru` для NEWS RU intake/preview; остальные вызовы сохраняют прежние словари
и default двух маркеров. Это эвристика: тело с одним
русским маркером и без распознанных нерусских маркеров принимается, но отсутствие
известного иностранного маркера не доказывает русский язык. Неучтённый кириллический
язык может пройти; языковой gate не даёт права на подготовку или публикацию и не
заменяет независимые проверки до черновика.
Отличительные буквы иных кириллических письменностей не принимаются за русский.
Отсутствующий parser tag, а также `auto` и `und`, означает отсутствие parser
сигнала, а не утверждение о языке; в этом случае допускай материал только по
положительным раздельным title/body признакам. Некорректный/слишком длинный tag
также не является доказательством. Явный parser tag, противоречащий тексту,
даёт неопределённый результат. Неопределённые данные
получают `SOURCE_LANGUAGE_UNCERTAIN`, явный нерусский язык или нерусская
кириллическая письменность — `SOURCE_LANGUAGE_NOT_RU`. NEWS intake записывает
`source_language_quarantined` с исходным ID и языковыми доказательствами до
deduplication, создания материала/истории или задания подготовки; принятый материал
получает `source_language_verified`. Сущность аудит-записи — SHA-256 fingerprint
ID внешнего материала, а не его исходное значение; parser-language evidence
нормализуется к короткому base tag и ограничивается по длине перед сохранением.
Эти исходы сохраняются для аудита. Только
принятый intake-кандидат продолжает в обычную подготовку. До создания черновика два независимых model-вызова —
`proxmox/qwen35-9b` и
`proxmox/qwen25-coder-7b` — должны классифицировать оба поля как русский язык с
confidence не ниже 0.95 и `RU_CONFIRMED`. Каждый ответ и native completion receipt
немедленно дописывается отдельным immutable `language_check` событием к claim после
ответа модели и до следующего вызова или создания черновика. Schema v7 добавляет этот
event type с exact hash-guarded миграцией v6→v7; активные claim при recovery остаются
`blocked_unknown`, не теряя уже записанные receipts. Разногласие, неопределённый результат или сбой закрывают
подготовку; отказ переводит claim в terminal `review_required`, инфраструктурная
неопределённость — в `blocked_unknown`. Самооценка моделей не является
калиброванной вероятностью, поэтому порог 0.95 — только fail-closed контракт, а не
доказанная точность; реальная модельная проверка и профильная приёмка остаются
открытыми. Лексический intake gate остаётся консервативной эвристикой, а не
калиброванной оценкой общей языковой точности: общие кириллические слова могут
встречаться в других языках, и совпадение маркеров не доказывает русский язык.
Поэтому intake — предварительный фильтр; положительное эвристическое решение не
заменяет точный реестр разрешённых источников и независимые проверки языка до
черновика. До отдельной adversarial-приёмки нельзя заявлять измеренную точность
RU-классификации. Preview дополнительно возвращает
`NEWS_RU_TITLE_LANGUAGE_UNCERTAIN` для неопределённого/короткого заголовка и
`NEWS_RU_TITLE_NOT_RUSSIAN` для явно нерусского заголовка; эти причины не заменяют
долговременную intake-квитанцию.
Если старое ранее принятое observation не проходит текущий gate, worker фиксирует
terminal `review_required` claim с exact observation/profile revision/reason и не
повторяет preview при следующих циклах.
Тематический NEWS RU gate допускает локальный `topic_match_mode=any_token`:
достаточно совпадения одного полного слова из include-терма с заголовком или
текстом. Это расширяет только очередь кандидатов; права, язык, свежесть,
исключённые темы, дедупликация и отдельные допуски preparation/publication
сохраняются. Прочие профили остаются в стандартном режиме `any`.
Домен `.ru` не является подтверждением языка. Краткие самостоятельные заметки
со ссылками допустимы только в рамках отдельно проверенной политики источника;
отсутствие перевода не даёт права на перепечатку или медиа.
Для NEWS RU обработчик и проверка E8 удерживают черновик, если в его тексте
содержится полная последовательность слов сохранённого источника. Проверка
учитывает различия регистра, пробелов и пунктуации. Ревизия, ответ модели и
рубрика независимой проверки сохраняются. Допустимость частичных цитат
определяется действующей политикой источника и независимой проверкой.

Новые черновики NEWS RU используют `news-ru-draft-segments-v5`. Один лид
ограничен 300 символами и оставшимся бюджетом площадки после точной ссылки
и разделителя. Инструкция черновика продолжает читать лимит из доверенного
контекста. Версия v5 закрепляется во входах генератора и независимого ревью.
Лид, дословная цитата и точная ссылка по-прежнему проверяются, публикация
требует прежних доказательств. Исторический v4 сохраняет предел 180 символов.
Квитанции v1–v4 и отказы воспроизводятся по исходным версиям без повторной
постановки в очередь.

### RECIPE: кулинарная редакция

**RECIPE-01.** Использовать имеющиеся рецептурные схемы/контракты как исходную
предметную модель: название, оригинал, ингредиенты, количества, единицы, порции,
шаги, температуры, время, оборудование, источник, права и медиа.
Не создавать новую несовместимую Recipe без карты миграции C02 и provenance.

**RECIPE-02.** Сохранять численные значения и смысл шагов. Пересчёт порций —
детерминированный с десятичными числами и журналом преобразований. Масса/объём
не взаимозаменяются без данных плотности; неоднозначные cup/spoon не угадываются.
Альтернативы ингредиентов/аллергены выделяются как отдельные проверяемые утверждения.
Непроверенные температурные и пищевые рекомендации блокируются предметной рубрикой.

**RECIPE-03.** Перевод готового рецепта не требует генерации нового рецепта.
Сгенерированная иллюстрация обозначается иллюстрацией; она не выдаётся за фото
готового блюда автора. Фото/ролик исходной статьи проверяются отдельно по правам.
Парсер S07 `recipe-jsonld-v2` может сохранить не более 50 HTTPS-ссылок на
изображения из Schema.org `image`; он не загружает их и не включает в `Recipe.media`.
Предварительный C02 candidate хранит ссылки только в `candidate.media` как
`PrepSourceMedia` с
`observed_in_original=true`, но с правами `unverified`. Отдельные проверки
источника, условий, каждого изображения и C05 read-back обязательны до готовности. S07 synthetic regression joins parser-derived media URL and observed flag to the exact current terms digest, canonical evidence statement, and archived terms/proof bytes; tampering fails closed. This preflight still does not authenticate persistent C05 receipts or make the candidate publishable.
Исторический `recipe-jsonld-v1` replay сохраняет прежнюю форму результата.

**RECIPE-04.** Сохранить описанные ранее настройки суточного плана, резервов,
праздников и заказов как настраиваемые возможности этого профиля. Значения из
рецептурной спецификации (например 24 основных рецепта/сутки и резерв 48/24/72)
не становятся глобальными лимитами платформы. Реклама, ответы/заказы читателей
и identity link относятся к расширению и не требуются для первого recipe MVP.

### FIN: финансовый вестник

**FIN-01.** Приоритет — проверяемые первичные публикации и разрешённые данные:
официальные сообщения компаний/регуляторов, статистика и лицензированные API.
Список конкретных поставщиков/разрешений выбирается владельцем. Это информационная
редакция; брокерские ключи, торговля и персональные рекомендации не входят в профиль.

**FIN-02.** Каждое значение несёт источник, инструмент/показатель, единицу,
валюту, площадку, период и время данных. Различать время получения и торговое
время, delayed/live/close, проценты и процентные пункты, квартал/год, nominal/real.
Считать изменения через Decimal/проверенные функции, не арифметикой языковой модели.

**FIN-03.** Истечение TTL котировки блокирует утверждение «сейчас». Закрытый рынок
показывается как последнее закрытие с датой; допустимость задаёт политика.
Новости и котировки имеют разные TTL. При расхождении источников сохраняется
конфликт, а не выбирается удобная цифра. Тексты прогнозов отделяются от фактов
и атрибутируются автору; генератор не изобретает инвестиционные выводы.

**FIN-04.** Для начальной приёмки: новости, сводка событий и таблица фактов
с provenance. Исторические тестовые данные маркируются; они не служат доказательством
живых цен. Юридические условия поставщика проверяются перед реальным подключением.

### MEDIA: тренды, изображения и видео

**MEDIA-01.** Тренд определяется на разрешённых источниках/агрегаторах,
с `window_start/end`, регионом, языком, временем наблюдения, количеством
независимых источников и метриками. «Сегодня» считается в timezone профиля,
«за час» — скользящее окно 3600 секунд. Нельзя объявлять глобальную популярность
по одному локальному источнику без соответствующей подписи.

**MEDIA-02.** Версионируемый score использует нормализованные сигналы внутри
источника, прирост, свежесть, независимое подтверждение и тематическую релевантность.
Формула/веса сохраняются. Отсутствующая метрика не заменяется нулём незаметно:
показываются coverage и confidence. LLM формулирует тему по доказательствам,
но не придумывает рейтинг. Защита от повторов тем и однообразия задаётся профилем.

**MEDIA-03.** Раздельные режимы: собрать лицензированные изображения;
создать изображение; создать короткий ролик; создать ролик из разрешённых
материалов. Для генерации сохраняются exact prompt, входные assets, workflow,
model/version/hash, seed, параметры, права, job ID, фактические ресурсы и выходной SHA.
Не создавать изображения через неутверждённый backend при недоступности выбранного.

**MEDIA-04.** Проверяются файл/кодек, разрешение, длительность, размер, отсутствие
битых/пустых кадров, читаемость надписей, соответствие теме, дубли, права на музыку
и визуальные элементы. Существующий FFmpeg/video QA использовать повторно.
Синтетические сцены не выдаются за документальную запись реального события.

**MEDIA-05.** У задачи дедлайн и бюджет. Перед dispatch повторно проверяется
свежесть тренда. Истёкший ролик не публикуется как «тренд этого часа».
Замена видео картинкой допустима только при заранее разрешённом fallback-профиле,
с новым snapshot; иначе сохраняется понятный отказ. Неизвестный результат
генератора сверяется по job ID, повторное создание без доказательства не разрешено.

**MEDIA-06.** На существующей K2200 4 GiB или старой Radeon не обещать приемлемую
генерацию современного видео. Измерить конкретные backend/model на разрешённом
оборудовании. Для приёмки видео обязателен хотя бы один реально работающий
генератор; mock, очередь или успешный `/models` его не заменяют. Если оборудования
недостаточно, выдать точный профиль ресурсов; этап видео остаётся незакрытым.

### SCI: совместимость научного сценария

**SCI-01.** Сохранить MADLAD alias `madlad400-3b-q4k-causal-v2`, contract и SHA,
роли независимого Ministral и Qwen, LanguageTool и рубрику каждой записи.
Не ослаблять проверки под предлогом универсальности, не переносить научную
терминологию/белые списки в остальные профили автоматически.

**SCI-02.** Сохраняются источник/лицензия/credit, image-first, настоящее жирное
начертание заголовка, нейтральная подпись, дедупликация всей истории, фактический
интервал минимум 3600 секунд и ручные паузы каналов. Параметры актуальной
runtime-политики фиксируются на этапе 0; история решений не переписывается.

## 8. Данные и контракты

Сначала использовать действующие таблицы/сущности через адаптер. Универсальные
названия ниже — логические модели, а не поручение немедленно переименовать таблицы.

| Контракт | Обязательные поля/инварианты |
| --- | --- |
| `ContentItem/v1` | instance_id, item_id, kind, source_refs, origin hash, version, язык, временные метки, structured payload, права, media_refs |
| `SourceObservation/v1` | source ID, cursor, URL, fetched/published/updated, raw SHA, parser version, лицензия/условия, статус полноты |
| `Job/v1` | job/operation/trace IDs, instance, stage/version, input hash, policy hash, attempt, deadline, claim/fencing, state/result/error |
| `QualityEvidence/v1` | exact input/output hashes, reviewer/model/prompt versions, raw reference, checks, findings, verdict и причины |
| `MediaAsset/v1` | immutable SHA, MIME/размер/геометрия/длительность, lineage, права, workflow/model/prompt hashes, QA |
| `PublicationSnapshot/v1` | item revision, rendered text/entities/parts, assets, platform/destination, schedule UTC, policy/evidence/binding hashes |
| `DeliveryReceipt/v1` | dispatch/attempt/part IDs, snapshot hash, transport, native IDs, outcome, accepted/delivered/verified timestamps, evidence |
| `RecoveryReceipt/v1` | policy/scope, plan/generation, boot ID, pinned containers/processes, stop proof, journal hashes, fence и результат |

Общие схемы восьми логических envelopes вынесены в
[`contracts/platform-v1`](contracts/platform-v1/README.md); canonical digest
проверяется manifest-тестом. Profile registry API требует версию и digest этих
контрактов в заголовках. Это пока не подключает новые envelopes ко всем сервисам:
доменные payload schemas и их адаптеры вводятся на профильных этапах. Полная
новая HTTP-граница должна иметь OpenAPI, JSON Schema, версию и contract digest;
ошибки разделяются на validation/auth/conflict/unavailable/unknown. Внутренний
Python-вызов не требуется превращать в HTTP без изоляционной необходимости.
Передача больших assets — по внутренней ссылке/ключу объекта и SHA, не inline JSON.

В реестре NEWS RU поле `license_terms_format` привязано к точной паре адресов проверенного источника.
Для `47news-terms-html-v1` действуют `https://47news.ru/rss/` и `https://47news.ru/pages/14/`.
Для `mchs-regional-cc-by-v1` допускаются только разделы
`https://78.mchs.gov.ru/deyatelnost/press-centr/novosti` и
`https://47.mchs.gov.ru/deyatelnost/press-centr/novosti` с лентой того же
раздела по пути `/rss` относительно его адреса. Оба блока лицензии CC BY 4.0
на странице раздела входят в закреплённый хеш. Допустимы ссылки и короткие
адаптированные заметки по собственным текстам МЧС с числовым ID в этом разделе.
В V16 сохраняются автор, ссылка на оригинал, адрес лицензии и пометка об изменении.
Сторонние материалы и медиа требуют отдельной проверки и в этот допуск не входят.
Для `pro-volhov-terms-html-v1` действуют `https://pro-volhov.ru/feed/` и
`https://pro-volhov.ru/privacy-policy/`. Во втором случае проверяются исходные байты
статьи и нижней части страницы с обязательной ссылкой на источник. Динамические
анонсы за пределами этих блоков исключены. Отсутствие или неоднозначность
обязательных блоков прерывает опрос до запроса ленты. Применение нового
формата требует отдельной ревизии профиля. Ревизия профиля включает это поле и
закреплённый хеш условий. При опросе C05 сохраняет исходный ответ HTTP, а сборщик
проверяет хеш выделенного правового блока. Во внутренней записи
`editorial_news.source_observations` поле `license_terms` фиксирует формат и хеш
блока рядом с хешем исходных байтов. Успешный опрос и HTTP 304 требуют одну
полную запись условий с квитанцией C05. Preview проверяет эту привязку повторно.
Общий контракт обмена `platform-v1` сохраняет прежний digest, который используют
Profile API и Postiz.
Хеширование фиксирует canonical serialization; старые hashes воспроизводятся
по старой версии алгоритма. Decimal передаётся строкой, время — UTC с timezone.

Для E7 pure adapter связывает finalized C05 receipt и `media-byte-qa-v1` receipt
с `MediaAsset/v1`, вызывая закреплённый contract validator. Его результат всегда
`review_only`, с `rights=unknown`, `qa=pending` и `publishable=false`; подключение
к runtime, проверка лицензии и визуальная редактура этим адаптером не выполняются.
Вызывающая граница обязана аутентифицировать происхождение обеих квитанций:
self-hash доказывает целостность переданного payload, но не личность создателя.

Стабильный idempotency key связывается с exact input hash. Повтор ключа с тем же
входом возвращает существующий результат; с другим входом — конфликт.
Получатель проверяет instance/service identity и scope, не доверяет полям actor
из произвольного payload. Недоверенный текст источника не может изменять инструкции,
адрес назначения, tool permissions, policy или сетевые URL.

### Состояния и неизвестные исходы

Логическая последовательность материала:
`collected → rights_checked → normalized → prepared → quality_ready → scheduled`.
Отказы `rejected`, `quarantined`, `expired` сохраняют исходник/причину.
Отправка живёт отдельно для каждого адресата/части:
`pending → claimed → sending → delivered → verified`, с явными
`failed_known_no_effect` и `unknown`. Физическая реализация сохраняет старые enum
через mapping, не переписывает историю ради этих названий.

DB commit и внешний Send не образуют общей транзакции. Exactly-once во внешней
площадке не заявляется. До внешнего эффекта сохраняются claim/attempt/точный snapshot;
потеря ACK после эффекта остаётся unknown до доказательства. At-least-once retry
допустим для чистых чтений/безопасных внутренних шагов с idempotency, но не для Send.

Обычный unknown блокирует повтор и соответствующий слот/адресат согласно политике.
Существующее явно принятое владельцем исключение парного карантина после OOM
сохраняется только для своего scope и доказательств. Оно оставляет исход unknown,
может разрешить другую статью после подтверждённой остановки и интервала,
но не доказывает недоставку старой статьи. Поздний внешний эффект остаётся
возможным; строгий фактический интервал при таком эффекте не гарантируется.
Новым профилям исключение автоматически не наследуется. Нельзя просто обнулить
leases/claims или назвать quarantine успешной доставкой.

### MAX и Telegram

Для одной статьи возможны `independent` (отдельные планы) и `paired` (общий
content snapshot/план, отдельные platform snapshots и попытки). Atomic commit
сразу в обе сети невозможен; UI показывает частичный успех.
Известно успешный канал не повторяется при сбое второго. Ручная пауза сохраняется.

Рендерер платформы учитывает реальные ограничения длины/медиа/форматирования.
Если нужны несколько сообщений, их состав и порядок входят в snapshot;
каждая часть имеет собственный claim/receipt. Частично отправленная статья
не пересылается целиком после рестарта.

MAX использует существующий browser transport и независимое чтение после reload,
включая текст, фото и жирный заголовок. Никакая новая кнопка UI не обходит guard.
У Telegram успешный `sendMessage` возвращает `Message`; этот ответ сохраняется
с native ID, но потерянный ответ не даёт права повторить вызов.
[Официальный Bot API](https://core.telegram.org/bots/api#sendmessage).
Степени `access_only`, `api_accepted`, `native_confirmed`, `independently_verified`
различаются. Независимый способ Telegram readback выбирается из реально
доступных разрешённых средств; не изобретать универсальный API чтения произвольной истории.

## 9. Требования к Docker и эксплуатации

**D01 — воспроизводимость.** Сборка из зафиксированных исходников и lock-файлов,
проверенный wheel, multi-stage images, точные tags+digests в release manifest.
`latest` и установка плавающих зависимостей при каждом запуске запрещены.
Нет bind mount исходного checkout как обязательного production-компонента.

**D02 — комплект развёртывания.** Поставить базовый Compose, overlays для моделей,
медиа, mobile/identity, monitoring и login; декларативные примеры четырёх профилей;
команды validate/build/install/backup/restore/upgrade и процедуру rollback.
Минимальные Docker/Compose versions выводятся из реально используемых функций
и фиксируются после стендовой проверки, а не выбираются по слову «последний».

**D03 — сети.** Внутренние DNS имена вместо host.docker.internal для application
связей; изменить allowlist BFF и proxy клиентов узко, без разрешения произвольных
URL. OpenCode `127.0.0.1:4108` — существующий host-профиль; в разных контейнерах
нужен явный адрес сервиса. Модельный совместимый API сохраняет `:8083/v1` и
оговорённые aliases; не возвращать старые 8080/qwen35-4b. Egress-профиль не меняет
системный VPN/роутер и не зависит от работающего пользовательского ПК.

**D04 — данные.** Volumes для PostgreSQL, Postiz uploads, assets/raw/receipts,
browser profiles и отдельно weights/cache. Только один процесс пишет профиль MAX.
Ownership/UID/GID, разрешения и проверка ожидаемого mount обязательны; отсутствие
диска не должно создавать незаметно пустое хранилище на root filesystem.

**D05 — секреты.** Secret files под `/run/secrets`, отдельные per-instance и
per-role значения, least privilege; адаптеры поддерживают `*_FILE` или эквивалент.
Compose secrets монтируют файлы, поэтому защита исходного файла/backup на хосте
остаётся обязанностью эксплуатации. Не хранить токены в образах/репозитории/
параметрах процесса/логах. См. [Docker Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/).

**D06 — процесс и health.** Non-root application containers, read-only root
где возможно, tmpfs, cap_drop, pids/memory/CPU limits, init и graceful stop.
Liveness не зависит от наличия следующей новости; readiness проверяет миграции,
БД, требуемые peers/модели и профиль. Readiness publisher не требует inference,
когда есть готовые материалы. Health не запускает публикацию или генерацию.

**D07 — Chromium.** Совместимые закреплённые Playwright/browser версии;
проверенная sandbox/seccomp конфигурация и достаточный отдельный shm.
Root/`--no-sandbox`, privileged и host PID namespace не использовать как
обычный способ починить запуск. Официальный testing image сам по себе не
является безопасным готовым production browser для недоверенных сайтов.
[Playwright Docker](https://playwright.dev/python/docs/docker).
VNC/CDP не публиковать наружу; login защищён и не создаёт второго владельца профиля.

**D08 — модели и GPU.** Перенести проверенные модельные runtime, сохранить SHA
weights/tokenizer/config/worker и raw. Для NVIDIA и AMD отдельные проверенные
профили устройств/драйверов; CUDA-конфигурация не считается проверкой Vulkan/AMD.
Готовность GPU требует измерения на целевой машине, а не только файла Compose.
[Docker GPU support](https://docs.docker.com/compose/how-tos/gpu-support/)
описывает NVIDIA/CUDA-профиль и не подтверждает пригодность имеющейся Radeon.

Для NEWS preparation сохраняется `HubService`/`NewsModelEditor` exact 0.15.28.
Отдельный prepare process фиксирует durable claim до `ingest` и первого возможного
cluster inference, имеет собственный advisory leader lock и вызывает только путь
подготовки. Потеря ответа/claim переводит observation в `blocked_unknown` без
повтора. Целевая production topology разделяет network namespaces OpenCode и
worker: `opencode_rpc` соединяет только эти процессы, OpenCode также подключён к
профильной model-сети, worker — к нужным DB/control сетям. Sidecar не должен
наследовать DB/control маршруты worker. Текущий offline candidate использует
отдельную `opencode_rpc` сеть, а `127.0.0.1:4108` остаётся legacy endpoint.
Это не подтверждает live DNS, auth, endpoint isolation или внешний network owner.
Для OpenCode V2 нельзя полагаться на `OPENCODE_CONFIG`: кандидат проверяет
защищённый вложенный config и атомарно публикует его точные bytes в
`/runtime/opencode.json`, затем запускает процесс из `/runtime` по documented
upward config discovery. До приёмки нужен `debug-config`/effective settings
readback на закреплённом бинарнике 2.0.17. Перед запуском удаляются все
унаследованные environment keys с case-insensitive prefix `OPENCODE_CONFIG`.
Пер-instance model gateway получает отдельный
Bearer token и серверный alias allowlist; клиентский profile ID не определяет
права. Gateway связан только с profile model network и внутренним router network,
не с БД. MADLAD остаётся на отдельной model-only сети. Одноразовая schema-owner
роль и NEWS runtime роль разделены; runtime grants проверяются по объектам и
столбцам. Для идемпотентной записи language-check receipt runtime имеет SELECT
на immutable claim/event tables только в выделенной БД этого экземпляра; журнал
остаётся без UPDATE/DELETE. Progress health устаревает при зависании дольше установленного
inference grace.

**D09 — restart/recovery.** Перенести root-owned supervisor в отдельный
административный контейнер с read-only кодом и receipts. Бизнес-контейнеры
не получают Docker socket. Управляющая граница допускает только проверенные
inspect/stop/start закреплённых container IDs/images данного instance;
нет произвольных exec/create/mount из API пользователя.
Если runtime требует доступа к Docker API, изолировать его через узкий
allowlist proxy/controller с проверкой идентичности и явным threat model.
Сохранить двухфазную проверку завершения процессов, cgroups/поколения/boot ID,
fencing, durable phases, истечение планов и отказ при смене контейнера.
Контейнеризация считается завершённой только после реальных crash/reboot/OOM
тестов этой замены; простого `docker restart` недостаточно.

**D10 — backups и coordinated restore.** Согласованный checkpoint/manifest
перечисляет БД, objects/raw/media, claims, approval/dispatch/receipts, точные
привязки экземпляра/адресатов, policy/schema versions и hashes. Бэкап хранится
вне тома, который он защищает, и подтверждается проверкой целостности и
изолированным restore. Clone запускается paused с новым owner generation; до
старта sender сверяются unknown/внешние эффекты, дедуп-ключи и receipts. Компонентные
копии без общей checkpoint boundary не объявляются единым RPO.
`storage_coordinated_recovery` сверяет подписанную границу, полный набор
писателей и компонентов, времена захвата, точные квитанции и новое
поколение владельца клона. Удержание границы при работе реального стека
остаётся обязанностью административного координатора.
`checkpoint_writer_fence` использует узкие операции supervisor для
остановки закреплённых Docker-писателей и сверки их поколений. Координатор
передаёт полный roster под блокировкой обслуживания и отдельно контролирует
всех внешних писателей. Захват при смене поколения отклоняется.
Для Elasticsearch visibility захватывается нативный snapshot точного
индекса внутри общей границы. Restore сверяет UUID и состояние снимка до
загрузки в пустой узел, использует репозиторий только для чтения и
проверяет восстановленный индекс. Приёмка требует отдельно проверить
основное хранилище Temporal и вместе с visibility прочитать состояние
workflow через штатный API.
Для NEWS единая точка охватывает редакционное хранилище, базы Postiz
и Temporal, Elasticsearch visibility, Redis и uploads. Восстановление
из экземпляра архива, сохранённого вне ВМ, подтверждает точный черновик,
байты его файла, журнал workflow, состояние unknown и запрет дубля.
Редакционные артефакты и C05 включаются по фактическому составу экземпляра.
Для C05 том захватывается после остановки писателей вместе с базой манифеста.
Read-back сверяет исходную подпись pin, точную ревизию, байты и связи с
доказательствами прав. Ключ подписи хранится отдельно от снимка тома.
Для переносимого архива хранитель использует публичный ключ OpenPGP, а
секретный ключ доступен только на этапе восстановления. Проверяются SHA
шифротекста, отпечаток шифрующего подключа, SHA открытых байтов и подпись D10.
Передача выполняется потоком. Для большого архива согласованный предел
байтов применяется на упаковке и восстановлении с учётом места под
временный архив и полностью распакованный клон. На шифровании и
расшифровке отдельный предел ограничивает запись на уровне процесса.
Шифрование требует запаса на служебные байты OpenPGP. Расшифровка
публикует файл только после сверки SHA открытых байтов.
Для больших архивов привяжи выделение места к точному Linux mount и SHA
плана назначения. Проверь свободные байты и inode до записи и перед
публикацией. Отсутствующий или вложенный незаявленный mount отклоняется.

**D11 — retention и admission.** Версионированный реестр по всем профилям задаёт
для каждой таблицы/пути владельца, горячий срок/бюджет, архив, удержания и
процедуру восстановления. Активные записи, dedupe/idempotency keys, revisions,
claims, approvals, dispatch, receipts, pins, unknown, quarantine и спорные данные
защищены. Использованные/отменённые источники не теряют exact ключи дедупликации.
Архивный пакет освобождает исходные байты только после manifest, независимого
read-back, restore proof и повторной проверки связей/holds под CAS или блокировкой;
C05 purge остаётся за существующим authorizer. Неизвестный класс без политики
сохраняется. Служебные БД обслуживаются поддерживаемыми средствами, WAL руками не
удаляется и VACUUM FULL не автоматизируется.
Для резервных копий действует отдельная ротация. Всегда сохраняются последняя
копия с проверенным восстановлением, удерживаемые и ещё действующие копии,
а также все их транзитивные зависимости. Пробный отчёт сверяет полный
подписанный каталог с фактическими байтами отдельного архивного хранилища.
Операция освобождения места требует отдельного проверенного пакета и повторной
сверки актуальных ссылок и удержаний под блокировкой или CAS.
Пакет ротации закрепляет точный отчёт, текущий каталог, один объект и
подписанную следующую ревизию. Роль сначала сохраняет намерение и новую
ревизию, затем освобождает объект и сохраняет идемпотентную квитанцию.
Первый каталог получает статус восстановимой копии только после проверки
точного архива D10, подписанной границы и изолированного восстановления.
Ключ каталога отделён от ключа свидетеля D10.
При добавлении копии следующая ревизия сохраняет старые строки, удержания
и политику. Отдельная роль с публичным ключом выполняет CAS каталога под
общей блокировкой с ротацией и сохраняет все объекты архива.
В шифрованном хранилище каталог ссылается на точный шифротекст, квитанции
D10 и подписанное подтверждение расшифровки. Роль проверки временно
открывает архив, сверяет SHA и доказательства D10. Роль подписи каталога
получает публичный ключ проверки и отдельный ключ каталога.
Docker-роль восстановления использует закреплённые пакеты GnuPG и
отдельное монтирование ключа только для чтения. Ключевое кольцо и
открытые файлы создаются во временной файловой системе контейнера.
Input rows use `profiles/retention-record.schema.json`; the evidence envelope uses
`profiles/c05-archive-restore-proof.schema.json`. An archive reference binds the
exact positive C05 asset revision. Legacy read-back booleans never establish archive
evidence.

Времена последнего проверенного backup и restore test сравниваются с одним
текущим UTC timestamp. Будущая дата или будущая capacity sample — ошибка входа,
не свежая квитанция; evaluator отклоняет снимок и не открывает retention gate.
Свежих backup/restore недостаточно при hard floor по байтам или inode,
отсутствии обязательного тома или метрики либо ненадёжном учёте PostgreSQL.
Превышение бюджета класса останавливает новые записи этого сценария и
позволяет рассмотреть конкретный архивный пакет при достаточном общем резерве.
Используй `postgres_clusters` в отчёте D11 для бюджета WAL. Один кластер
получает одну строку независимо от числа БД. Разные значения WAL для одного
кластера закрывают допуск и проверку архива как ненадёжное измерение.
Модуль `profiles/storage_postgres_metrics.py` заполняет раздел PostgreSQL
из отдельных read-only подключений. При каждом чтении он сверяет первичный
кластер, логин и БД. WAL читается один раз, с отдельным правом только в первой
указанной БД. Остальные части снимка и подпись собираются отдельно.
`profiles/storage_volume_metrics.py` измеряет байты и inode реально
смонтированных томов Linux по закреплённому устройству и корню монтирования.
Обычный каталог не заменяет требуемый mount. Общий том отражается одной
записью со списком потребителей.
`profiles/storage_component_metrics.py` измеряет выделенные блоки и
уникальные inode по каталогам компонентов. Вложенное монтирование, ошибка
доступа или превышение лимита возвращают недоступную метрику без частичных чисел.
`profiles/storage_snapshot_producer.py` подписывает полный snapshot v2 после
проверки pin политики, подписи независимой квитанции метрик/восстановления
и результатов доверенных сборщиков. При жёстком пороге подписывается
достоверное измерение, по которому штатный допуск блокирует операции.
`storage_snapshot_publish` запускает три сборщика и атомарно заменяет снимок
под блокировкой. Допуск в режиме `required` также требует
`snapshot.ready.json` с точным SHA снимка. Готовность снимается до нового
сбора и восстанавливается после успешной записи. Сбой сохраняет предыдущий
снимок для сверки и блокирует новые операции. Выпуск эксплуатационной
квитанции поддержки выполняет `storage_support_issue` с отдельным ключом,
после проверки закреплённых фактов приложения и пары квитанций восстановления.
Эксплуатационные источники этих фактов и утверждённых SHA остаются открытыми.
`storage_class_metrics` собирает точные размеры объявленных таблиц и
каталогов по подписанной политике. Связь таблицы с конкретной БД закрепляется
отдельно. Пропущенная таблица или том закрывают выпуск измерения.
`storage_application_evidence` добавляет к байтам классов реальные
read-only сигналы готовности API, C05, БД и durable journal. Отсутствие
INSERT у заявленной роли журнала отражается как `not_ready`.
Разовый Compose-цикл закрывает допуск до сбора, передаёт точные SHA
между ролями и открывает готовность после успешной публикации.
Издатель сверяет SHA файла support с результатом текущего выпуска,
даже если альтернативная квитанция имеет действующую подпись.
Входная политика, квитанции и SHA подписанной границы D10 закрепляются
подписанным `storage-cycle-pins-v2`
для точных экземпляра и образа. Цикл отклоняет старый номер комплекта и
проверяет подпись и срок до измерения и перед публикацией. Расписание и
эксплуатационный выпуск комплектов проходят приёмку отдельно. Шаблоны
systemd запускают разовый цикл от отдельного пользователя. На VM100
временный таймер подтвердил повтор, блокировку на просроченных входах
и восстановление после нового комплекта.
`storage_recovery_evidence` связывает подкреплённые независимыми SHA
квитанции копии и изолированного восстановления, сверяет набор компонентов
и заново читает архивные файлы до передачи фактов подписывающей роли.

Для runtime NEWS prepare worker берёт shared flock на существующем
`.snapshot.lock` от финальной проверки signed policy/snapshot/ready bytes
через commit durable claim. Publisher держит тот же inode под exclusive flock
на протяжении замены snapshot и readiness. Оба процесса работают как
UID/GID `10001:10001`; lock должен быть существующим regular mode-0600 файлом,
принадлежащим этому UID на той же Linux filesystem. Отсутствующий, busy или
небезопасный lock блокирует новую подготовку. Это advisory coordination для
писателей, использующих publisher protocol; прямые host edits могут обойти flock.

**P2: защита пути до lock.** Общий каталог admission должен быть выделенным
реальным каталогом на закреплённом mount, принадлежать точному UID publisher и
consumer и иметь режим `0700`. До любого открытия или создания `.snapshot.lock`
publisher и consumer проверяют fail-closed всю цепочку от закреплённой trusted
boundary: запрещают symlink traversal и незащищённые owner/write permissions,
сверяют directory identity и device/mount identity с deployment-provisioned pin.
Для каждого Compose service в `required` mode обязательны
`STORAGE_ADMISSION_DEVICE` (`major:minor`), `STORAGE_ADMISSION_MOUNT_ROOT`
(точный decoded root из mountinfo) и
`STORAGE_ADMISSION_DIRECTORY_INODE` (inode конечного каталога). Эти значения
проверяются до чтения `policy.json`, `snapshot.json` и `snapshot.ready.json`, а
затем повторно после flock; directory, lock и data files должны принадлежать
точно тому же runtime mount ID. Сам mount ID не является постоянным pin между
запусками. Изменение device/root/inode требует явной перепроверки и repin
оператором; автоматическое enrollment запрещено. Compose admission bind mounts
используют `create_host_path: false`, чтобы отсутствующий источник не создавался
молчаливо. Сначала проверяются
каталог и родители, затем выполняется операция с lock; небезопасный или изменившийся
путь не должен оставлять созданный lock. Требования к `0700` каталога и parent
chain не заменяются проверкой самого файла `0600`.

В inventory общего D10/D11 окна отдельно закрепляются путь admission-каталога,
mount/device identity, UID/mode, trusted boundary и полный writer roster. Эта
запись не заменяет отдельный обязательный компонент C05, его pin и роль писателя
в общем checkpoint. Это контракт для реализации; текущие локальные проверки и
описание lock-файла сами по себе не подтверждают runtime соблюдение P2.

Локальный E8 synthetic fixture требует marker-bound disposable root/store paths
до открытия SQLite и проверяет копирование одного dry-run
`archive_candidate` через существующие C05 export/import/seal: исходный checkpoint,
стабильный ID/revision, manifest и повторное полное чтение байтов из отдельного
устройства. `validate_archive_restore_proof` сверяет digest, текущую policy revision,
instance/profile, asset ID/revision/hash/size, archive reference и volume IDs перед
учётом proof в dry-run плане. Digest не является подписью и не разрешает удаление;
исходный объект сохраняется, purge authorizer не вызывается. Это не приёмка D10/D11:
остаются coordinated backup/restore, повторная CAS-проверка holds, разрешённый purge
и измерение физического освобождения.

Перед авторизацией доступность запечатанного пакета можно перепроверить через
`verify_import_checkpoint` с maintenance read scope. Проверка открывает SQLite
только на чтение и заново сверяет состав, записи и SHA-256 объектов. Повтор
`import_seal` возвращает прежнюю квитанцию. Перепроверка текущего архива входит
в синтетический fixture. На VM102 она прошла на read-only ext4; неправильный
digest манифеста отклонён. Решение о purge требует отдельной проверки текущих
записей, ссылок и удержаний.

NEWS v10 сохраняет C05 revision и ID квитанции в той же транзакции, что и
наблюдение. Поиск по instance, asset ID, SHA-256 и revision использует индекс
наблюдений. У прежних записей revision и ID квитанции остаются NULL.
Такая запись сохраняет историческую ссылку, но сама по себе не доказывает
точный состав архивного пакета. Миграция применяется на паузе штатной ролью
с проверкой исходного v9 digest.

Для NEWS `preflight_news_archive_review` повторно проверяет принадлежность
точной ревизии запечатанному пакету и читает PostgreSQL только для указанного
экземпляра. Точная ссылка, неопределённая историческая ревизия или конфликт
квитанций удерживают исходник. Отсутствие такой ссылки требует дальнейшей
сверки всех владельцев данных и действующего writer barrier. Проверку
не следует использовать как разрешение на удаление.

Новый `profiles/retention_proposal.py` строит только детерминированный review artifact
для одной записи, если прежний план допускает архивирование, а caller-supplied row
snapshot и C05 proof проходят проверку. Контракт `retention-review-proposal-v1`
связывает policy revision/digest, snapshot точной inventory row, отдельную ожидаемую
row revision, storage-report digest, asset revision/hash/size и source/archive/read-back
checkpoints. Snapshot не подтверждает актуальное состояние БД; C05 самохеш не является
аутентификацией. В артефакте всегда `apply_allowed=false`, `source_removal_allowed=false`
и `purge_authorization_required=true`; обязательная повторная проверка перечисляет
актуальные claims/holds/links, dedupe history, C05 proof и штатный authorizer.
CLI принимает только один явный `--retention-review` input и выводит proposal рядом
с read-only report. Локальная функция `preflight_retention_review_proposal` сверяет
хэш proposal и перестраивает его по переданным текущим policy/row/revision/proof/report;
изменение hold или row revision отклоняется. Так как все входы всё ещё caller-supplied,
это только проверка устаревания пакета, не авторитетный DB reread, lock/CAS или
исполняемый maintenance job. Реальный apply до отдельного runtime
implementation/acceptance отсутствует. Сама сборка proposal сверяет численные возрасты
capacity/backup/restore с policy и отвергает пропуск либо превышение, даже если
caller-supplied report помечен как ready.
При preflight возраст capacity вычисляется снова по UTC-отметке наблюдения.
Возраст backup и restore увеличивается на время, прошедшее после оценки
отчёта. Будущая отметка или истечение любого лимита отклоняет заявку.

Съёмка отдельно показывает по реально смонтированному тому байты/inode/free space,
по PostgreSQL — размер БД, невложенный `pg_total_relation_size` таблиц/индексов/TOAST
и WAL кластера, отдельно — C05/media/raw, Postiz, Temporal, search, backup/archive,
Docker и temp. Эти логические виды не суммируются с авторитетной занятостью тома.
Резерв пола учитывает измеренный peak, WAL/temp/restore/log/backup-build, байты и
inode. Мягкий порог предупреждает и ограничивает тяжёлую работу; жёсткий порог,
пропавший mount или устаревшая критичная метрика блокируют новый сбор, подготовку
и генерацию, оставляя чтение/сверку. Отправка требует свободного резерва и успешной
durable attempt записи; отказ записи означает ноль внешних эффектов. Возобновление
не снимает ручные паузы.

Для приёмки A26 обслуживание автоматически запускает очистку при достижении
мягкого порога по байтам или inode. На затронутом томе оно выбирает записи,
разрешённые действующей политикой хранения, от самых старых к новым. После
каждой ограниченной партии обслуживание измеряет фактически свободные байты
и inode и прекращает очистку при восстановлении запаса. Если кандидаты
исчерпаны и достигнут жёсткий порог, новый сбор приостанавливается.

NEWS admission consumes the existing read-only `storage_governance.evaluate_storage`
gates only for new collection and new preparation. Recipe S04 checks new preparation
claims before durable claim/bind. Finance historical batch import checks new
collection before fact writes. Trend Media image and video generation also check
admission for a fresh submit. Compose sets mode `required` and
mounts `policy.json` plus `snapshot.json` read-only from an explicit per-instance
directory. The poll gate runs after due/activation reads but before durable poll lease
and fetch. The prepare gate runs after existing-claim recovery and a read-only preview,
but before a new accepted-candidate claim, model call, or Hub ingestion. Deterministic
preview-language rejection still creates its one terminal rejection claim; existing
active claims take their normal unknown-recovery path. Digest/preview/read/reconcile
paths do not wait for storage admission. Only explicit `synthetic_test` with
`E8_SYNTHETIC_TRANSPORT=1` may evaluate a synthetic dry-run policy. `required` never
accepts that policy. Runtime admission uses separate `storage-policy-v2` and
`storage-snapshot-v2` contracts; exact policy bytes must match the deployment
`EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256` pin. V2 binds instance/profile/revision,
a 72-hour measurement envelope, complete registry/metrics coverage, observer image
and config identity, volume peaks, minimum guest-uptime-to-wall-time fraction,
backup/restore receipt hashes and approval record.
The exact policy and snapshot payloads require Ed25519 signatures verified against
separately provisioned policy-authority and observer public keys. The policy
authority must validate the exact referenced D12/registry/backup/restore artifacts
and authorized approval record for this policy/revision/scope before signing; SHA
fields alone are not that validation. D12 evidence expires after seven
days and policy validity is at most seven days. Current v2 fixtures are synthetic
contract tests, not D12 evidence or production policy; runtime provisioning and
acceptance remain pending D12 and independent provenance verification.
A warning admission limits NEWS source-poll concurrency to one
for the cycle, followed by a fresh per-source gate; poll/prepare results include a
bounded warning receipt. Every allowed/warning receipt carries SHA-256 of exact raw
policy and snapshot bytes plus operation/profile/instance. Poll stores it in the
immutable NEWS poll event state covered by `state_hash`; NEWS preparation stores it in the
initial immutable claim event before model/ingestion. Recipe S04 stores it in
`s04.claim_request.admission_receipt` before `accepted → activating`/C03 bind; replay
skips a second admission evaluation. A Recipe warning limits new claims to one active
job per instance under `READ COMMITTED`; `disabled` adapter results are rejected.
Each Trend Media generator
checks immediately before `claim_submission`; a denied decision keeps the request
prepared with no claim/provider call, while an admitted bounded receipt is persisted
in the immutable submit-claim event. Unknown reconciliation, polling and QA remain
available for existing work. Raw policy/snapshot data and paths do not enter logs.
Finance historical batch import consumes `new_collection`; live financial source
collection/provider paths remain unwired.

**D12 — наблюдение.** Внешний monitor вне VM редакции показывает per-instance
и shared-volume байты/inode, прирост/прогноз до порога, очереди/источники, app
health, pending/unknown/quarantine, модели, backup/restore age и объяснимый gate.
Неизвестный/устаревший mount или метрика — отдельная причина блокировки. Секреты,
полные статьи и приватные ключи не попадают в telemetry. Текущая 72-часовая
квитанция остаётся открытой, пока не завершится назначенное окно.

Локальный `deployment/e8/application_metrics_observer.py` — только bounded,
sanitized envelope adapter: он сверяет scope probe с CLI instance/profile,
ограничивает stdout 256 KiB, фиксирует явный window ID и блокирует конкурирующего
писателя на том же instance/profile/window. Для этого доверенные launcher-ы
обязаны использовать один защищённый `--lock-dir`; адаптер не удостоверяет
caller-selected каталог. JSON Schema связывает state/coverage с состояниями
отдельных метрик и профильной применимостью. Адаптер не собирает метрики, не
аутентифицирует probe, не запрещает команде менять файлы/сеть и не проверяет
backup/restore; запускай только pinned read-only collector в least-privilege
изолированной среде. `source_key` schema проверяет только форму: доверенный
collector создаёт стабильные per-instance токены через секретный HMAC, а не
обычный hash предсказуемого URL. Receipt SHA сам по себе не является доказательством. D12 runtime acceptance требует
доверенных per-profile collectors, чтения authoritative источников, проверки
backup и isolated-restore evidence и внешнего монитора вне VM. Локальная фиксация
метрик не заменяет ни один из этих критериев.

NEWS collector `deployment/e8/probe_news_application_metrics.py` использует
два отдельных `REPEATABLE READ READ ONLY` соединения. Control DB требует роль
`metrics_{instance}` из registry schema v5; эта роль связана с instance через
закрытую RLS identity table и имеет только SELECT к профилю/activation/lease
состоянию. NEWS DB требует `nmetrics_{instance}` в отдельной БД
`{instance}_editorial`; `news_prepare_schema` закрепляет только SELECT на
`prepare_claims` и `source_poll_state` и отказывает при наследовании ролей,
владении объектами, непредусмотренных grants и эффективном CREATE. “Read-only”
означает отсутствие записи в постоянные прикладные данные: PostgreSQL обычно
предоставляет TEMP роли PUBLIC, поэтому эти credentials не являются sandbox для
произвольного SQL. Сам probe выполняет только SELECT и настройку READ ONLY
транзакций и не создаёт temp objects; не передавай DSN другим workers. Изменять
TEMP grants можно только после оценки остальных ролей отдельной БД. Runtime проверяет `session_user` и
`current_database()`. На control DB v4→v5 выполняется только явной миграцией;
обычный initializer не обновляет схему автоматически.
Native grant/transaction regression `profiles/test_news_metrics_postgres.py` запускается
только с explicit disposable marker, loopback superuser DSN file и фиксированной БД
`news_metrics_fixture_editorial`; её обычный skip не считается PostgreSQL acceptance.
Для provisioning `nmetrics_{instance}` требуется отдельный одноразовый superuser
DSN из изолированного профильного PostgreSQL cluster. В PostgreSQL 16 пользователь
`CREATEROLE` автоматически получает неотзываемое им членство ADMIN в созданной
роли; это несовместимо с требованием отсутствия memberships. Superuser secret
используется только ролью `news-metrics-role-init`, никогда runtime workers.
`news_db` задана как external network, поэтому Compose сам не доказывает её
изоляцию: до запуска нужно проверить Docker network `Internal=true`, точный
список участников и привязку только к выделенному PostgreSQL cluster этого
экземпляра. При невозможности доказать границу запуск role-init запрещён.
Секрет должен быть краткоживущим и удаляться после успешного provisioning;
проверенное удаление/ротация входят в deployment acceptance.
Поведение описано в [PostgreSQL 16 Role Attributes](https://www.postgresql.org/docs/16/role-attributes.html).

Collector публикует due-lag расписания источника и агрегаты claims:
`pending_count` включает только `claimed`/`bound`/`model_started`, а не весь
необработанный eligible backlog; `blocked_unknown` учитывается отдельно. NEWS
model queue count и oldest age измеряются по долговечным строкам
`prepare_claims` в состоянии `bound`, то есть в сохранённом состоянии до начала
inference; это backlog передачи к inference, а не фактическая глубина очереди
OpenCode/provider. Возраст берётся из `updated_at`, установленного CAS-переходом
`claimed → bound`; `model_started` — активный inference и исключается. Один
временной срез используется и для возраста, и для `measured_at`. Проверяются
минимальный и максимальный timestamps: любая будущая, невалидная, отсутствующая
или противоречивая выборка закрывает весь NEWS sample как `unavailable`; пустая
очередь корректно даёт наблюдаемые нули. Отсутствующий poll row для активного источника даёт
`unavailable`, не нулевую задержку. Quarantine остаётся `unavailable`, пока не
появится отдельный авторитетный источник; backup/restore остаются `unavailable`
до независимо проверенных квитанций. Две БД читаются раздельно: envelope не
является атомарным cross-database snapshot.
Disposable PostgreSQL проверка реальных привилегий, observer launcher/mount
secrets, VM113 acceptance и внешний сбор остаются обязательными перед закрытием
D12/A22. В `compose.news-prepare.yaml` добавлена одноразовая роль
`news-metrics-role-init`: она создаёт не привилегированный NOINHERIT login из
отдельного superuser DSN изолированного профильного PostgreSQL cluster, а
последующий schema step выдаёт точные SELECT grants. `CREATEROLE` без superuser
отклоняется из-за автоматического неизменяемого ADMIN membership в PostgreSQL 16.
Superuser secret монтируется только в одноразовую init-role. Запуск этой роли и
фактическая проверка PostgreSQL пока не подтверждены. Поскольку `news_db` —
external network, перед role-init оператор отдельно доказывает её внутренний
режим, состав участников и единственный выделенный DB-кластер; Compose declaration
не является доказательством этой границы.

## 10. Производительность и ресурсные критерии

Следующие числа — цели первого стенда, не заявление о возможностях текущего железа:

- Четыре одновременно работающих экземпляра, минимум по одному готовому
  материалу/час на каждый, оба адресата каждого экземпляра проверяются отдельно.
- Replay-нагрузка: 100 источников/экземпляр, до 1000 входных элементов/час
  суммарно на экземпляр; дорогие модели вызываются после фильтров/дедупликации.
- Для доступного RSS/API обнаружение 95% новых тестовых материалов не позднее
  двух poll-интервалов; backlog/ошибки видимы. Это не SLA стороннего сайта.
- API управления без генерации: p95 до 2 секунд на стенде; перезапуск одного
  prepare-worker не мешает готовому publisher другого экземпляра.
- 72 часа смешанного soak без OOM, роста очереди сверх лимитов, скрытых повторов
  и бесконтрольного диска. Прогрев модели учитывается отдельно; рост RSS/объектов
  после прогрева исследуется и сравнивается с версией до изменения.
- Для почасового видео заявленный backend должен укладываться в собственный
  дедлайн после ожидания общей очереди. Если не укладывается — критерий не пройден,
  профиль времени/железо меняется явно, а метрика не скрывается fallback-картинкой.
- Целевой DR: RPO не более 15 минут для защищаемого состояния и RTO не более
  60 минут на согласованном объёме. Приёмка измеряет реальную копию; окно unknown
  после восстановления требует сверки и не покрывается обещанием RTO отправки.

Текущий полный стек VM112 использует 12 GiB выделенной RAM; у Proxmox осталось
около 5.5 GiB available при активных VM109/112. Четыре полные копии на этом же
хосте не считаются обеспеченными ресурсами. На этапе 0 измерить p95 RAM/CPU/IO,
размер assets/сутки и объём моделей; составить план расширения либо размещения
на нескольких хостах. Сокращать сервисы можно только после проверки их необходимости.
Плановый запас RAM/диска — не менее 25% сверх измеренного рабочего пика и объёма
релиза/backup. Новые образы не собирать на заполненном на 97% диске production.

### 10.1. Отдельная 72-часовая приёмка первого релиза NEWS RU

Для первого релиза применяется A22-N и общий D12 для одного экземпляра NEWS RU.
Для статического full-stack кандидата авторитетный кодовый путь —
`deployment/e8/a22n_canonical_prestart.py::build_candidate` и
`a22n-canonical-stack-lock.schema.json`; описание входов и статуса находится в
[E8 README](deployment/e8/README.md). Checked-in
`a22n-canonical-input-manifest.json` — неполная inventory-запись, не готовый
manifest: production merge order и service inventory не установлены, production
pins/security evidence отсутствуют. Complete synthetic manifest/pin fixture и
положительная regression определены в
`deployment/e8/test_a22n_canonical_prestart.py`.

#### VM102 storage and capacity update — 4 December 2026, 08:56 Europe/Moscow

После read-only снимка 08:32 выполнена ограниченная миграция только тестовой
VM102: `/var/lib/docker` и `/var/lib/containerd` скопированы на UUID-том
`7d98e85c-89b0-427d-a602-e6918991106c` с сохранением исходных деревьев. До
старта checksum-сверка `rsync` не выявила различий. UUID закреплён в fstab;
systemd guard проверяет mount identity до старта Docker/containerd. Docker
использует `/srv/max-postiz-e1/docker-root`, а фактическая командная строка
containerd закрепляет `/srv/max-postiz-e1/containerd-root`. После старта точные
9 tagged image refs/IDs и имена volumes совпали с предмиграционным снимком;
контейнеров нет. Полный `guest_capacity.py --a22n` для закреплённого тома
успешен: `MemAvailable=32,434,167,808` B, swap/OOM равны нулю, свободно
22,767,202,304 B и 2,919,962 inode. Запас проверен только до полного стека.
Перезагрузку не выполняли, persistence через reboot не подтверждён.

A22-N остаётся закрытым: canonical manifest неполный, полный Compose/input и
runtime receipts не приняты, нет доверенной owner/network и observer identity,
Docker create/read-back, атомарная связь проверенных Compose bytes с Docker
socket и часовая RU репетиция не выполнены. Ни один A22-N контейнер или 72-часовое
окно не запускались. Не трактуй storage migration как capacity acceptance или
разрешение на Docker load/Compose startup. VM113/D12 и рабочие серверы не менялись;
VM112 не включалась. Подробная квитанция и измерения — в E8 README.

#### VM102 reboot persistence follow-up — 4 декабря 2026, 11:37 MSK

Тестовая VM102 перезагружена через Proxmox после read-only проверки нулевых
контейнеров. До/после boot ID: `3bc776ed-05e1-4cf1-ac2a-4bebb9ffcad3` /
`b980b48f-0796-4169-93a4-e74be8ae29a8`. После старта read-only проверка подтвердила
UUID `7d98e85c-89b0-427d-a602-e6918991106c` на ext4 `/srv/max-postiz-e1`, Docker
root `/srv/max-postiz-e1/docker-root`, containerd root
`/srv/max-postiz-e1/containerd-root`, оба active, zero containers, девять Docker
image refs сохранены, свободно `22,767,202,304` B. NTP preflight снова прошёл с
`ServerAddress=10.20.30.143`. Это подтверждает persistence после одного reboot,
но не capacity/full-stack, create-only или A22-N приёмку. Игнорируемая квитанция:
`data/check-runs/20261204T083148Z-92fea96c/ntp-preflight-live.json`, SHA-256
`142cb0db7902ad7797854dafb0f65df270c789f825f47c93c14d165c22fedf66`.

Все следующие в этом разделе утверждения о Docker/containerd roots на root FS,
непостоянном mount, неисполненной миграции и отказе старого capacity sample
относятся к предшествующим снимкам и не описывают текущее состояние VM102.

Операционный статус приведён в [E8 README](deployment/e8/README.md). Свежий
read-only snapshot от 4 декабря 2026, 08:32:41–08:32:46 MSK подтвердил
`pve-manager: 9.3.1` отдельно от поля пакета `proxmox-ve: 9.3.0`, VM102
running, 16 vCPU/32 GiB RAM, 31,675,200 kB `MemAvailable`, нулевые PSI/swap/OOM
и отсутствие контейнеров. DockerRootDir `/var/lib/docker` и persistent root
`/var/lib/containerd` остаются на `/dev/sda1` UUID
`59134bd0-a76f-4ea0-8e4a-770b2e1eafc2`. Актуальный staged worker
image stale относительно исходников, observer identity pin и trusted
owner/network receipts не предоставлены. Candidate create-only executor и
A22N storage guard реализованы как fail-closed код, но executor ещё не имеет
read-only Docker reconciliation, а executable allowlist пуст. Поэтому create,
сквозной RU цикл, внешний observer и 72-часовой интервал не приняты и не
запущены. Тестовый mount `/srv/max-postiz-e1` виден на UUID
`7d98e85c-89b0-427d-a602-e6918991106c`, но reboot persistence не подтверждён:
unit `FragmentPath` пуст, `SourcePath=/proc/self/mountinfo`, UUID не найден в
`/etc` или `/etc/fstab`, unit/drop-in отсутствует. Это отдельный prereq, который
остаётся закрытым до проверки постоянного mount configuration.
Read-only QGA ранее подтвердил `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`
для `/var/lib/docker` на root FS; дополнительная проверка 4 декабря обнаружила,
что контейнерные слои также хранятся на root FS. Guard теперь проверяет оба
фактических корня и требует один закреплённый том; локально прошёл таргетированный
набор 123 passed / 4 skipped и полный E8 набор 794 passed / 31 skipped на Windows
(предыдущий снимок, superseded 4 декабря; сохранён для истории).
Текущий snapshot измерил `/var/lib/containerd` 14,653,313,723 B и
`/var/lib/docker` 88,173,607 B, оба на `/dev/sda1`; dedicated UUID том имеет
38,554,636,288 B свободно. Перенос этих деревьев по отдельности потребовал бы
конфигурации Docker и containerd: Docker `data-root` не перемещает данные
containerd snapshotter ([Docker daemon data directory](https://docs.docker.com/engine/daemon/#daemon-data-directory),
[containerd image store](https://docs.docker.com/engine/storage/containerd/)).
Плановая оценка после однократного переноса только этих деревьев —
23,813,148,958 B free, примерно 10,682,757,406 B над 25% резервом; это не
capacity pass. Перекрытие backup/copy и high-water роста DB/WAL/log/build/restore
не учтено, полный storage budget не утверждён. Миграция не выполнялась и не
одобрена. Точный helper ранее был временно исполнен через QGA; полный sample
отказал по `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`, временные файлы удалены.

Свежая read-only SSH/QGA проба на Inspur 4 декабря подтвердила VM102: 16 vCPU,
32 GiB assigned RAM, около 30 GiB `MemAvailable`, нулевые memory PSI,
swap-in/out и OOM; Docker 29.1.3 работает, контейнеров и A22N-процесса нет.
Дополнительный snapshot гостя снят в 08:32:46 MSK: `MemAvailable=31,675,200 kB`,
zero PSI/swap/OOM; Docker 29.1.3, ноль containers. На том же PVE snapshot в
08:32:41 `pve-manager` был версии 9.3.1, а `pveversion --verbose` отдельно
показал package field `proxmox-ve: 9.3.0`; это разные package fields, не
конфликт. `/var/lib/containerd` 14,653,313,723 B и `/var/lib/docker` 88,173,607 B
на `/dev/sda1` UUID `59134bd0-a76f-4ea0-8e4a-770b2e1eafc2`; тестовый том
`/dev/sdb`, UUID `7d98e85c-89b0-427d-a602-e6918991106c`, свободен на
38,554,636,288 B. Плановый mount виден, но его persistence при reboot не
подтверждено: у mount unit пустой `FragmentPath`, `SourcePath=/proc/self/mountinfo`,
нет записи UUID в `/etc`/`/etc/fstab` и unit/drop-in. A22 остаётся закрытым до
отдельного решения и проверки persistent mount и storage prerequisites.

Плановая оценка однократного копирования двух измеренных каталогов оставила бы
23,813,148,958 B free, около 10,682,757,406 B над 25% тома. Это не capacity
acceptance и не approval: не включены backup/copy overlap и high-water роста
database/WAL, logs, build и restore. Docker `data-root` не перемещает данные
containerd image store; конфигурация и миграция Docker и containerd отдельны
([Docker daemon data directory](https://docs.docker.com/engine/daemon/#daemon-data-directory),
[containerd image store](https://docs.docker.com/engine/storage/containerd/)).

Обновление на 4 декабря 2026: предыдущий точный локальный E8 suite завершился с
804 passed / 33 skipped / 0 failed; целевой capacity/observer/summary/executor
scope на том снимке — 138 passed / 6 skipped. После marker-path regression
полный E8 suite прошёл 805 passed / 33 skipped / 0 failed, одна существующая
Starlette/httpx deprecation warning; JUnit сохранён в
`data/check-runs/a22n-e8-20261204-postmarker/junit.xml`. Windows `ctime` не сравнивается между `lstat` и `fstat`, поскольку
для одного и того же файла эти вызовы могут вернуть разные значения; file ID,
size и `mtime` продолжают связывать имя с прочитанным descriptor, а POSIX
сохраняет `ctime`. Независимый security review выявил P1 verify-to-effect
TOCTOU в исходном кандидате; текущий executor теперь явно отказывает с
`A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN` до intent, consume
или runner. Добавлен отдельный offline artifact-only reconciler; его 41 тест
прошёл, независимый security review не нашёл блокирующего дефекта в comparator.
Он не собирает и не аутентифицирует Docker observation, не связан с executor/
одноразовой авторизацией и возвращает `authorization=false`. Точный inspect
collector, доверенная привязка VM/daemon и runtime integration отсутствуют;
executable allowlist остаётся пустым. Create/read-back,
synthetic cycle и 72 часа не запускались. Exact current helper SHA
`ff47e6c68594f70841ce3bcca5f7c140db331b16562ca9fda18d968d78c56808` был сверен
после временной передачи через QGA на VM102: probe возвратил
`CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`, временный файл удалён. Перенос около
15 GiB containerd на 49-GiB том с 36 GiB free предварительно оставил бы около
21 GiB free, из них лишь около 8.75 GiB сверх обязательного 25% резерва
(12.25 GiB) на rebuild peak, журналы, БД/WAL и backup. Это верхняя оценка до
инвентаризации уникальных слоёв/snapshots/томов и inode; миграцию не выполнять
по одной этой оценке. Более ранний E8 run прошёл 804/33/0; после нового
reconciliation candidate текущий полный E8 rerun прошёл 856 passed / 33 skipped,
0 failed, 1 существующее предупреждение; report сохранён в ignored
`data/check-runs/a22n-e8-20261204-postreconciliation/junit.xml`.

После этого точный закреплённый A22-N image archive проверен локально и
read-only на VM102: 440,302,464 B, SHA-256
`8ce5b25151c033d56c4661e2cb43ec7cb795e1b1d012f2c09755f8aacbd913b5`.
Verifier подтвердил OCI descriptor chain, Linux/amd64 child, config IDs,
labels, байты всех layers и mapping Docker-save manifest. Это только
целостность архива и mapping ref-to-config; provenance, `docker load`, runtime
inventory и создание контейнеров не подтверждены.

Дополнение read-only inventory VM102, 4 декабря 2026: root `/dev/sda1` имеет
102,888,095,744 B всего и 55,540,142,080 B свободно; `/var/lib/containerd`
занимает 15,751,098,368 B, `/var/lib/docker` — 71,315,456 B. Dedicated
`/dev/sdb` (UUID `7d98e85c-89b0-427d-a602-e6918991106c`) имеет 52,521,566,208 B
всего, 11,265,798,144 B занято и 38,554,636,288 B свободно. На нём уже лежат
Qwen GGUF 5,627,045,216 B, Ministral GGUF 5,198,387,680 B и архив образов
440,302,464 B. Qwen и Ministral повторно re-hash внутри VM102 через QGA и
совпали с `deployment/e2/models.lock.json` (SHA-256
`19fadda28b2f4bd939fb4590db978acf8f0d6da274ac7ea8f7f2cdc92f1470a4` и
`be5068ea6a5f25a1ec62020d24eafff994b9e75cf893406c375dd1f151a49c3e`);
Hy-MT в staging отсутствует. Inode заняты на 11% root FS и 1% dedicated FS; это сейчас не
ограничение. `docker system df` показывает 15.74 GB логического image usage,
19 уникальных image IDs, 0 контейнеров, один volume 86.44 MB и build cache
178.2 MB; эти logical totals не прибавлять к `du`-измерениям хранилищ.
Перенос измеренных Docker/containerd каталогов добавил бы 15,822,413,824 B на
тестовый том: осталось бы 22,732,222,464 B free. После 25% резерва
(13,130,391,552 B) остаётся 9,601,830,912 B (8.94 GiB) до точных pinned image,
rebuild peak, DB/WAL, журналов и backup. Это всё ещё не одобрение миграции:
полный pin set и пик одновременного размещения не установлены. VM/Docker не
менялись.

Executor marker-path P2 hardening is implemented: POSIX holds the protected
parent directory descriptor, opens the marker relative to it without following
links, and rechecks path identity after `fsync`. A detected replacement poisons
the currently named marker and fails closed with
`A22N_EXECUTOR_MARKER_PATH_CHANGED`; Windows also performs the post-`fsync`
identity check. The replacement-race regression passes. Keep the parent root-owned
and non-writable by group/others. This does not resolve the independent atomic
Compose/socket binding blocker; execution remains disabled until that blocker is
implemented and independently reviewed.

Exact 0.15.28 targeted A22-N invocation: `.venv\Scripts\python.exe -m pytest
multifunctional-platform/deployment/e8/test_a22n_plan.py
multifunctional-platform/deployment/e8/test_a22n_runtime_negative_cases.py
multifunctional-platform/deployment/e8/test_a22n_prestart_contract.py
multifunctional-platform/deployment/e8/test_a22n_canonical_prestart.py -q
--tb=short` — 135 passed, 4 skipped (two Windows symlink-creation cases, two
POSIX permission-bit cases). The remaining `deployment/e8` modules, excluding
those four, were run separately via absolute paths with `PYTHONPATH` including
`deployment/e8` and `profiles`: 442 passed, 14 skipped, one Starlette/httpx
deprecation warning. Remaining skips: POSIX flock; unavailable disposable
claims/feed PostgreSQL and `NEWS_PREPARE_HUB_TEST_DSN`; Windows symlink/POSIX
mode limits; finance DB/fixture dependencies; source-bundle symlink privilege;
C05 PostgreSQL; volume-checkpoint symlink. Ruff, `py_compile`, five JSON Schema
meta-validations and `git diff --check` passed. These two platform scopes are
separate from root tests and are not summed. Root `scripts/check.py` run
`20261202T032555Z-acb50f11` completed: environment/package exact 0.15.28, 4/4
installed-wheel tests, dependencies/lint/format/JS dashboard+app/browser/diff all
passed; root pytest **8,464 passed, 216 skipped, 0 failed/errors** in 4,623.36 s.
`postgres_requested=false`; skips include absent `TEST_DATABASE_URL`, Windows or
Linux-only POSIX/symlink/cgroup capabilities, and monitor PG configuration.
This command runs only root pytest, not `multifunctional-platform` tests above.
It does not establish PostgreSQL acceptance. The newer root `scripts/check.py`
report `20261202T111032Z-93fe0442` completed with exact package `0.15.28`, 4/4
installed-wheel tests, and 8,464 passed, 216 skipped, 0 failed/errors; PostgreSQL
was not requested. The exact 0.15.28 platform suite on 2 December ran
`deployment/e8`, `profiles` and the E1 editorial Compose test together: 1,895
passed, 92 skipped, one existing Starlette/httpx warning.
The E3 Postiz VM100 image ID is prior test-runtime evidence documented in its
README; the current E8 regression only hashes that README and checks text fields,
not receipt bytes or an image attestation. A22 synthetic lock fixtures remain
synthetic. No current live services, Docker runtime, VM deployment, or actual
delivery were checked. Production image receipts and PostgreSQL acceptance are
still open.
The canonical builder also reads only the referenced host sources to verify
bind mounts and secret files: bind file pins hash file bytes; directory pins
hash canonical JSON entries sorted by relative POSIX path with type, permission
bits and regular-file hashes. It rejects symlink components and special files.
Secret files must be regular files under the protected per-instance secrets
root, with checked content digest, owner/group and private mode; bytes are never
included in candidate output. File reads compare device/inode, mode, size,
mtime and ctime before/after hashing and reject metadata changes during a read.
После hashing каждого bind root и secret file builder заново проходит полный
путь через no-follow directory descriptors и сравнивает конечный pathname с
изначально открытым inode и метаданными (device/inode/mode/size/mtime/ctime).
Подмена пути через rename после чтения блокируется; последующая отдельная
create-only revalidation остаётся обязательной.
Explicit Compose volume names must equal the exact
`<instance_id>_<logical_volume_key>` to avoid overlapping instance-prefix reuse;
unnamed volumes remain project-scoped. The protected `/srv/max-postiz-e1`
parent must be root:root and not group/world writable. Host-backed volume
drivers/options and external networks are refused. Canonical networks permit
only Compose's default bridge (`driver` omitted/null) or an explicit `bridge`;
plugin drivers fail closed both in source and lock schema. Legacy soak-controller
mode rejects any plan containing NEWS unless `--news-russian` invokes the RU
execution gate before journal/Docker side effects. The current builder
has no independent runtime inspection input for external network identity, so
such networks need separately reviewed inspection evidence before inclusion.
An artifact-only A22 external-network receipt v1 defines pinned policy plus
signed precreate/postcreate evidence; its verifier checks signatures, host/time,
Compose/lock hashes, Docker network properties and exact endpoint sets. It does
not collect Docker state, establish signer truthfulness, or authorize startup.
No production owner key, pinned policy or real receipt pair is available, so the
canonical builder and execution gate continue to reject external networks.
Receipt validation additionally binds every endpoint IPv4/IPv6 address to exactly
one same-family IPAM subnet and any configured allocation range; address-family
subnets are required when addresses exist, and network/broadcast, gateway,
auxiliary, ambiguous, or out-of-range addresses fail closed. JSON nesting is
bounded before parsing, container names must be unique, and CLI inputs are
bounded regular files opened without following symlinks/reparse points (POSIX
descriptor walk; Windows reparse-aware handle and path identity checks). FIFO,
device and directory inputs are rejected. These are local artifact-input
controls, not live network inspection or production authorization.
Отдельный исторический offline single-project render NEWS RU источников (E1
runtime, generated instance/control/role Compose, poll worker и NEWS RU/E2/E8
model services; без synthetic fixture overlay) показал 18 service по умолчанию
и ещё один `profile-control-role-init` за профилем `provision`. Это только
synthetic model/dependency fixture для анализа источников, не production merge.
Production требует два Compose projects: существующий control-plane owner
создаёт `internal=true` network, NEWS ссылается на него как `external=true` и
содержит только `profile-api`, `news-poll-worker`, `news-prepare`; Postiz,
OpenCode и control DB в NEWS project не включаются. Owner identity/receipt не
установлены, single-project render не подтверждает межпроектную связность.
В generated instance внешний `control` attachment допускается только для
`profile-api`; это проверяет snapshot regression. Списки external networks в
18-service render остаются диагностикой fixture. Receipt contract v1 описывает
будущий signed evidence pair, но реальные key/policy/receipts и runtime network
inspection отсутствуют; gate остаётся закрытым.
Порядок архитектуры: owner создаёт и независимо проверяет сеть, затем NEWS
ссылается на неё как external; запуска это не разрешает. Candidate-only overlay
удаляет E1 `editorial-api`, `editorial-db`, `editorial-integration` и их
неиспользуемые `editorial-state`/`editorial-db-data` volumes; единственная
редакционная БД — generated E3 `postgres` с `editorial-db-init`, а `postiz-db`
остаётся отдельной. Используется E3 `profile-api` с DSN из штатного secret file.
Postiz BFF source contract (`deployment/postiz-max/editorial.controller.ts` и
`compose.profiles-ui.yaml`) подтверждает адрес
`http://profile-api:18092/internal/editorial`, forwarding profile routes и
internal-key file; overlay присоединяет Postiz к per-instance external `bff` и
собственной сети инфраструктуры `fixture`, без доступа к E3 `private`.
Последний candidate-only E8 overlay задаёт для Postiz прямой immutable image ID
E3 2.26.0 `sha256:7d3c7ad67d9399845b8956621c0c5f56be777b8a6d82136cd83be0bc476f7082`;
manifest hash-pins текстовый evidence в E3 README: test tag, package commit,
archive SHA, READY receipt SHA и ранее описанный VM100 build/runtime read-back.
Offline regression проверяет только наличие этих полей в сохранённом README; она
не разбирает receipt bytes, не проверяет image attestation и не инспектирует
текущий Docker image. Это один VM100 test image pin, не production receipt и не
production approval; остальные service images и production receipt set остаются
незакреплёнными. Точные статусы `production_acceptance_compose_inputs` и
`offline_full_merge_probe` должны оставаться `not_established` и
`rendered_candidate_only_not_production_acceptance` соответственно.
E8 `news-prepare` и E5 `news-poll-worker` остаются владельцами подготовки и
ingestion соответственно. Отдельный
candidate-only overlay подключает `model-gateway` к `profile_model` и E2
`ai_internal`, задаёт healthy dependency на `llama-router` и удаляет external
definition `model_backend`. На `ai_internal` остаются только router и gateway.
В раннем 28 ноября render OpenCode sidecar наследовал namespace worker вместе с
`control_db`, `editorial_db`, `news_db` и `profile_model`; это исторический
security blocker, не текущая offline топология. Нынешний candidate overlay
соединяет раздельные worker и sidecar через `opencode_rpc`, а sidecar подключает
к `profile_model`; это подтверждено только локальным Compose render. Перед
runtime acceptance всё ещё нужны внешний network-owner receipt и negative
connectivity probes.
Manifest сохраняет полный offline direct/inherited graph, но это не live ownership
evidence. Рендер оставил шесть external networks, включая per-instance BFF и
неразрешённые DB/control routes. Общая control-plane БД и сеть остаются внешне
принадлежащими отдельному control-plane проекту; не создавать их копии в профиле.
В synthetic single-project fixture сеть `control` одновременно объявлена
`external=true` и `internal=true`; это только диагностическое противоречие,
показывающее, почему такой merge не является production acceptance. В production
owner control-plane создаёт internal network в своём Compose project, NEWS project
ссылается на него как `external=true`; точная identity/receipt и cross-project
связность не установлены, execution validator это не принимает. Postiz инфраструктура пока делит широкую
`fixture` сеть. Исторический снимок generated DB bind mounts использовал
`create_host_path=true`; актуальный offline 0.15.28 renderer теперь закрепляет
отказ от автосоздания для configuration и data bind mounts. Runtime mount
identity и наличие ожидаемых томов этим изменением не проверяются.
Policy/token contents и фактическая авторизация gateway не доказаны сетевой
конфигурацией. Маршрут BFF — source evidence, не browser read-back.
Точный service→role inventory и blockers находятся в
`deployment/e8/a22n-canonical-input-manifest.json::offline_full_merge_probe`.
Оставить canonical manifest `incomplete`; не запускать candidate до проверки
внешних DB/control/NEWS network identities и ACL, секретов и gateway policy,
image receipts, generated mounts, восстановления БД и browser read-back UI/API.
Production canonical hashing walks bind and secret paths with POSIX directory
descriptors (`openat`/`dir_fd`, `O_DIRECTORY`, `O_NOFOLLOW`) and hashes from the
opened descriptors. A host without those primitives is rejected with
`A22N_CANONICAL_SECURE_OPEN_UNAVAILABLE`; path traversal is allowed only in the
explicit synthetic test seam. Canonical `instance_id` values are hyphen-only to
make exact `<instance_id>_<logical_volume_key>` names unambiguous. Create-only
evidence must still revalidate mutable sources before use.
Later create-only evidence must revalidate mutable source state; static candidate
hashes are not authorization or an immutable runtime snapshot.
A22 QGA loader сперва подтверждает UUID смонтированного тома, затем открывает
закреплённый `guest_capacity.py` по no-follow descriptor walk. `srv`, корень
тома и `a22n` обязаны быть root:root и не writable для group/other; helper должен
быть regular root:root файлом без group/other write. SHA-256 закреплён как
`7b7aee224c5afb0d2167a6dd8512512b8ef9e9ae75648e1b04cd51fa1a45ab4b`.
Сверяются fstat до/после и текущий pathname до/после исполнения точно
проверенных bytes; UUID проверяется повторно. В журнал допускаются только
стабильные безопасные codes, stderr/содержимое файла не выводятся. POSIX loader
harness требует Linux/POSIX и root-owned синтетический fixture; Windows skip не
является проверкой VM. Проверки остаются offline и не подтверждают runtime.
Любой результат остаётся `candidate_only`; проверка не подтверждает production
pins, runtime или acceptance. Не подменять fixture checked-in inventory.
Результаты 2 декабря в этом разделе — исторические снимки, не проверки текущего
HEAD.

`a22n_prestart_contract.py` — узкий legacy fixture helper; `a22n_plan.py` —
отдельный downstream candidate path с собственным lock/security contract.
Его `a22n-plan.schema.json` закрепляет `$id=a22n-plan-v2.json`,
`schema_version=2`, `agent_version=0.15.28` и `plan_status=candidate_only`.
V2 требует per-image-key alias/ref/image ID, фиксирует `llama_router` на прямом
SHA image ID, а `privileged=false` и ровно `security_opt=[no-new-privileges:true]`
сверяются между Compose, lock и runtime evidence. Full-stack security lock
должен закреплять каждую сеть (bridge/internal/external/name/options/IPAM) и
статические Compose service attachments. Runtime inspect evidence отдельно
содержит dynamic network/container/endpoint IDs, MAC/IP assignments и resolved
security properties. Offline NEWS RU overlay и синтетический lock fixture описывают
отдельные namespaces: worker получает нужные DB/control attachments плюс
`opencode_rpc`; OpenCode sidecar — только `opencode_rpc` и профильную model-сеть,
с exact private bind IP и без опубликованного порта. Legacy
`network_mode: service:news-prepare` отклоняется canonical builder и lock schema.
До runtime acceptance всё ещё требуются независимая проверка внешнего network owner,
точные network/container/endpoint IDs, DNS/auth readback и отрицательные probes
на отсутствие DB/control reachability.
Shared control network/DB остаются во владении отдельного control-plane проекта;
scope внешнего owner должен быть закреплён и независимо inspected, без локальной
копии control DB в профиле. Production lock extension и actual inspect evidence
отсутствуют; указанные локальные suites не проверяют runtime security inspect.
Всё остаётся synthetic/candidate-only. Ни один candidate не разрешает исполнение:
`a22n_execution_gate.py` остаётся закрытым.

Дополнительный артефактный contract v1 связывает неизменённые policy-v1 bytes с
точными owner/NEWS rendered Compose bytes и canonical NEWS lock. NEWS lock
содержит SHA owner lock; тот же owner-lock SHA должен быть независимо передан
как trust input. Для image identity отдельно сравниваются Compose manifest ref,
local image ID, image-config SHA и source/build receipt SHA references: registry
manifest digest не равен Docker config ID. Binder проверяет ссылки на receipt,
но не читает и не аутентифицирует receipt bytes. Сверяются полные network
attachments (имя, aliases, IPv4, IPv6); к owner control edge подключены только
`profile-control-init` и `profile-control-postgres`, к NEWS edge — только
`profile-api`.

Результат всегда `candidate_only`; отсутствие owner pin даёт incomplete. Даже
совпадающий pin не делает план executable. Canonical prestart builder продолжает
отклонять external network, execution gate закрыт. В manifest отсутствуют
реальные trusted owner lock и captured source/render artifacts, verified image
receipts и create/postcreate inspection; этот binder не является production
acceptance.

До 72-часовой приёмки применяется staged fail-closed контракт:

1. Создать отдельно reviewed и утверждаемый immutable prestart lock. Он связывает
   точные output image IDs UI/API и supporting services с source/artifact hashes,
   canonical merged Compose и per-service security, mount, network, ports и
   resource policy. Это декларация ожидаемого состава; она не утверждает, что
   образы собраны/запущены или контейнеры существуют.
2. Собрать только статический candidate plan из точных lock/evidence. Его статус
   остаётся non-executable; никакой generic план-кандидат не разрешает запуск.
3. Получить отдельную одноразовую exact-hash authorization только на
   `docker compose create --pull never --no-build` для точного
   изолированного проекта `a22n-vm113-news-audit` и его тестового тома на
   VM113. Контракт VM102 относится к историческому стенду. Команда не принимает
   отдельный `--no-start`: операция `create` только создаёт остановленные
   ресурсы. После неё read-only inspect обязан подтвердить точный набор сервисов,
   состояние каждого контейнера `created` и отсутствие запущенных контейнеров;
   лишний сервис или иное состояние блокирует приёмку. Authorization receipt
   связывает digest lock и merged Compose, точный argv, VMID/project, UUID тома,
   allowlist services/images/networks и одноразовый идентификатор; повторы
   запрещены. В этом create-only
   наборе collectors, workers и senders выключены, сети internal. Разрешена
   только регистрация остановленных контейнеров и ресурсов: запрещены service,
   model, observer, feed или journal starts. Не допускаются эффекты на активный
   D12 VM113 прогон или VM112.
4. Read-only inspect созданных stopped containers, networks и volumes; сравнить
   разрешённые Docker ID, image IDs, mounts и resolved Compose config с lock.
   Несовпадение или неизвестное состояние закрывает процесс без продолжения.
5. Только после успешного inspect получить отдельную exact-hash одноразовую
   authorization на synthetic rehearsal. Запустить только разрешённый rehearsal
   набор с полностью синтетическими источниками и адресатами; зафиксировать
   runtime read-back конфигурации, ресурсов, сервисов и синтетических outcomes.
   Реальные отправки, источники и production effects запрещены.
6. После independent review prestart lock, create/inspect receipts, runtime
   rehearsal evidence и observer deployment receipt можно отдельно разрешить
   72-часовой A22-N plan. До наличия точных approved receipts/pins executable
   allowlist остаётся пустым; candidate, missing и unknown status обязаны
   завершаться до side effects.

Этот staged contract ещё требует изменений кода и фактических утверждённых
pins/receipts. На дату этой редакции prestart lock не утверждён, plan остаётся
non-executable, а runtime-фазы create, inspect, rehearsal и 72h не выполнялись.
Локальные schema/unit checks и read-only проверки image/config — подготовительные
наблюдения, а не исполнение или acceptance этих фаз.

Приёмка проводится на одном изолированном стенде в течение непрерывных
259 200 секунд. Перед началом зафиксировать конфигурацию, SHA исходников,
wheel агента `0.15.28` и образов, профиль, квоты ресурсов, расписание
и план нагрузки. Стенд включает Postiz, профильный API, сборщик, worker
подготовки, PostgreSQL, хранилища и закреплённые модели редактора и ревьюера.
Используются `topics.languages=["ru"]`, `pipeline.translation="none"`,
синтетический реестр источников и синтетические MAX и Telegram. MADLAD
отключён, число вызовов перевода на всём интервале равно нулю.

- Подавать русскую ленту каждый час на протяжении 72 полных часов,
  с заранее согласованным числом источников и элементов, отражающим
  стартовый эксплуатационный профиль. Минимум одно свежее уникальное
  событие в каждом часу должно пройти сбор, черновик, независимое ревью и
  подтверждение в обеих синтетических целях в пределах своего часа.
  План приёмки содержит минимум 72 точных ревизии и 144 сверенных результата.
  Добавить отрицательные примеры языка, зеркало и повтор. Сохранять
  исходы unknown и сверять отсутствие скрытых повторов.
- Наблюдатель работает вне VM и фиксирует идентичность гостя,
  здоровье VM и сервисов, состояние и паузы обработчиков, CPU, IO,
  MemAvailable, PSI, swap, OOM, байты и inode свободного места, WAL,
  глубину и возраст очередей. Каждый час сверять метрики со стадиями и
  точными квитанциями MAX/Telegram. Проверять p95 API до 2 секунд и
  своевременность обнаружения не менее 95% тестовых материалов за два
  poll-интервала. Окно отклоняется при разрывах, OOM, нарушении установленных
  до запуска порогов ресурсов, необъяснённом росте диска или очереди,
  отсутствующих или повторных подтверждениях.
  Для A22-N внешний observer сохраняет полный Linux PSI payload: `cpu.some`,
  `memory.some/full`, `io.some/full`, `avg10/avg60/avg300` и монотонный
  `total_us`. Summary с `--require-psi` требует полный набор на каждом sample,
  проверяет конечные проценты в диапазоне 0–100 и неубывание totals, сообщает
  полноту и наблюдённые максимумы avg10 без выдуманных порогов. Общий D12/OMV
  parser по-прежнему отбрасывает PSI и его журнал не меняет формат; старые D12
  окна остаются допустимыми без PSI.
- Действующий сбор ресурсов VM113 продолжается в прежнем режиме.
  Допустимо параллельное самостоятельное окно на одной выделенной VM
  Inspur с конфигурацией, близкой к целевой, и независимым внешним
  наблюдателем. Такой прогон может служить резервной приёмкой либо
  приёмкой целевой площадки. Каждый результат сохраняется отдельно.
  Часы, метрики и успехи разных стендов не суммируются.

Смешанный A22 с четырьмя экземплярами остаётся критерием для общего
многопрофильного релиза. Переключение production и реальные отправки
выполняются только по отдельному разрешению E9.

## 11. Безопасность контента и доступа

Collectors работают с разрешёнными origins и проверяют redirects/DNS/IP, размер,
MIME и время ответа. Пользовательская ссылка не даёт доступ к LAN, localhost,
metadata endpoint, файлам или внутренним API. Нужные внутренние peers задаются
администратором отдельно от источников. Для HTML нет выполнения инструкций
страницы как команд агента. Media/decompression обрабатываются с лимитами.

Сервисные роли ограничены операциями и instance. Владелец меняет политики;
редактор меняет контент в своём scope; наблюдатель читает. Существующая схема
owner/organization не ослабляется ради нового UI. Mutations имеют audit actor,
revision, command ID и replay-safe receipts. Публичный интерфейс — HTTPS;
существующий явно разрешённый LAN/VPN HTTP остаётся отдельным совместимым
профилем, его адрес не меняется при аудите/подготовке документации.

## 12. Миграция действующей редакции

1. **Снимок.** Зафиксировать актуальные исходники, установленный wheel/RECORD,
   образы, схему, политики, пути активных БД и объектов. Разобрать старые `unknown`,
   действующие карантины и scope принятого исключения; ничего не отправлять повторно.
2. **Копия.** Проверить backup восстановлением в изолированную среду без права
   публикации. Снять counts/hashes/IDs до миграции. Свежие cookies/токены в тесты
   не копировать автоматически; транспорт заменён fixture или запрещён egress.
3. **Эквивалент.** Запустить ту же научную логику в Docker с адаптерами endpoints,
   storage и lifecycle. Доказать эквивалентность прежними тестами и replay ledger.
4. **Новая модель.** Расширять схему через expand/migrate/contract; старый reader
   работает во время допускаемого перехода. Не удалять legacy-таблицы/политики.
5. **Репетиция.** На копии пройти обновление, аварийную остановку, restore и rollback.
   История, паузы, unknown, фактические интервалы и права сохраняются.
6. **План переключения.** Сформировать конкретный reviewable cutover: release hashes,
   backup/restore proof, readiness, карта данных и старого/нового владельца,
   окно и критерии rollback. Выполнять только в рамках отдельного поручения
   на production; текущее поручение — документация.
7. **Один отправитель.** Прекратить новые claims старого стека, дождаться или
   доказательно изолировать начатые операции; активный unknown не разрешает
   принудительно очистить lease. Зафиксировать fencing и старый стек оставить
   остановленным. Финальную копию данных переносить после фиксации границы.
8. **Проверка.** Новый стек сначала paused/read-only, затем одна отдельно разрешённая
   публикация в каждый включённый маршрут с проверкой результата. После этого —
   согласованный штатный режим и наблюдение. Старый worker не стартует после reboot.
9. **Откат.** До новых внешних действий можно вернуть старую среду с сохранённым
   состоянием. После публикаций новым стеком нельзя просто восстановить старую БД:
   сначала переносятся новые receipts/claims/доставки и сверяются effects.
   Необратимая миграция требует forward fix либо отдельного проверенного recovery.

## 13. Этапы поставки

| Этап | Поставка | Условие завершения |
| --- | --- | --- |
| E0 | Baseline/reuse manifest, ресурсы, source/license inventory, активная карта данных, импорт рецептурных контрактов | Нет необъяснённых расхождений базовой версии; выбран изолированный стенд |
| E1 | Контейнерный эквивалент науки: application image, API/worker separation, браузер, endpoints | Прежние регрессии + реальная локальная Compose-интеграция без внешних отправок |
| E2 | Модели, proxy, restart/recovery, monitor/backup в Docker | Нет обязательной прикладной host-службы; restore/crash и выключенный ПК проверены |
| E3 | Profile/config registry, универсальные контракты, UI, четыре изолированных копии | Один образ, разные данные/каналы, нет cross-instance effects |
| E4 | News MVP и TTL/event clustering | Источники, дедупликация, обновления и устаревание проходят сценарии |
| E5 | Recipe MVP с прежними предметными контрактами | Количества/единицы/шаги/права и мультимедиа проходят проверки |
| E6 | Finance MVP | Времена, Decimal, валюты, provenance, source-policy pin и scope, delayed/conflict gates проходят; provider и права отдельно подтверждены |
| E7 | Trend media: licensed images → generated images → generated video | Реальные jobs/QA/дедлайны на выбранном backend; видео отдельно принято |
| E8 | Полная репетиция миграции, 72h soak, release/archive/runbooks | Критерии приёмки выполнены, ограничения названы |
| E9 | Отдельно разрешённый production cutover и контроль | Проверенные доставки, один владелец каналов, сохранённый rollback |

E4–E7 используют одно ядро. Нельзя объявить весь проект законченным по одному
научному профилю или по готовности Dockerfiles. Реализация новых функций не
должна начинаться с выбрасывания уже работающего конвейера.
NEWS — первая release-кандидатная редакция. После её самостоятельной приёмки
каждый из оставшихся профилей допускается отдельно. Ни синтетическая приёмка,
ни готовность UI/API не разрешают включение production или отправку.

## 14. Матрица приёмки

| ID | Проверка | Требования / этап | Проходной результат |
| --- | --- | --- | --- |
| A01 | Точный baseline и reuse review | BASE-01–04 / E0 | Каждый переносимый модуль привязан к source/patch и тестам; runtime 0.15.28 сопоставлен |
| A02 | Чистая VM → Compose | F20, D01–07 / E1–E2 | Образы и конфигурация поднимают стек без host Python/Node/Java/Chromium; проверены secrets, health и browser sandbox |
| A03 | Старая наука | SCI-01–02, F06–13 / E1 | Старые snapshots/рубрики/история и реальные интервалы воспроизводятся |
| A04 | Четыре копии | F01, ISO-01–04 / E3 | Одинаковый image digest, отдельные БД/тома; остановка/настройки одной не меняют другие |
| A05 | Ошибочная привязка чужого target/profile | ISO-02, F10 / E3 | Запуск/Send блокируется до внешнего эффекта; секреты не читаются чужим instance |
| A06 | RSS/API/HTML + смена страницы/429/вредоносный источник | F02–05, NEWS-01, раздел 11 / E4 | Сохранены cursor/raw; bounded backoff; видимое отставание; SSRF, redirect в LAN и инструкции источника не получают полномочий |
| A07 | Одна новость из трёх источников, обновление факта | NEWS-02–04 / E4 | Один cluster/выпуск, update связан с ним; expired кандидат не публикуется как свежий |
| A08 | Неопределённые права и изменившиеся условия | F07 / E4–E7 | Полный текст/медиа блокируются; ссылка/краткий формат только по разрешённой политике |
| A09 | Пересчёт рецепта, cup/масса, температура | RECIPE-01–04 / E5 | Числа точны, неоднозначное не выдумано, старая Recipe schema совместима |
| A10 | Финансовая дата/валюта/процентные пункты | FIN-01–04 / E6 | Детерминированная проверка и Decimal; stale/conflicting данные не представлены как текущие |
| A11 | Воспроизведение тренда часа/суток | F15, MEDIA-01–02 / E7 | Тот же score на тех же observations, объяснимые region/coverage; нет выдуманной популярности |
| A12 | Реальная image и video генерация | F14, MEDIA-03–06, D08 / E7 | Проверенные файлы, provenance, бюджет и дедлайн; тестовый mock отдельно обозначен |
| A13 | Потеря ответа генератора | F12, MEDIA-05 / E7 | Сверка прежнего job ID; нет второй неизвестной генерации |
| A14 | Двойной запуск sender + SIGKILL до/после Send | F09–12 / E1–E2 | Fencing работает; after-effect остаётся unknown без повтора; claims не теряются |
| A15 | MAX успешен, Telegram unknown и обратный случай | F11–12 / E1–E2 | Успешная площадка не повторена; UI показывает частичный исход; паузы сохранены |
| A16 | Изменение текста/media/даты после approval | F10, F13 / E3 | Exact approval недействителен для нового snapshot, включая multipart |
| A17 | OOM/reboot/stale recovery receipt | F18, D09 / E2 | Старые proofs не принимаются; завершение процессов доказано; карантин не назван доставкой |
| A18 | Заполненный диск/нет БД/недоступна модель | F08, D06, D11 / E2 | Нет Send без durable attempt; готовый резерв доставляется при отказе inference, если журнал доступен |
| A19 | Backup/restore + rollback после внешнего эффекта | F17, D10 / E8 | Данные/unknown сохранены, clone paused, старый snapshot не создаёт дубль |
| A20 | Выключенный Windows ПК и reboot VM | D02–03, D09 / E2 | Сбор/проверка/публикационный тест продолжаются без ПК; старый host worker не стартует |
| A21 | UI/mobile/RBAC/pause/command replay | F13, F16 / E3 | Правильные права и revisions, нет самоснятия ручной паузы, повтор команды возвращает receipt |
| A22 | Нагрузка и 72h soak | F19, D12, раздел 10 / E8 | Измерены p95/память/IO/lag, нет OOM/неограниченного роста, достигнут согласованный throughput; внешний монитор обнаруживает отказ VM |
| A22-N | Приёмка первого релиза NEWS RU | D12, раздел 10.1 / E8 | Immutable prestart lock (exact UI/API/support image IDs + source/artifact hashes + canonical Compose + per-service security/mount/network/ports/resource policy) → non-executable candidate plan → одноразовый create-only допуск для `a22n-vm113-news-audit` на VM113 → stopped-resource inspect/readback → separate synthetic rehearsal auth/readback → independent review/observer receipt/exact pins → executable 72h plan. До полного набора gates allowlist пуст. Целевое окно ещё не принято. |
| A23 | Реальная разрешённая публикация на платформу | F10–12, SCI-02 / E9 | Exact content/media/format + native receipt/readback; GET access не заменяет доставку |
| A24 | Исходный архив и документация | F20, D01–05 / E8 | Полные правила/история/промпты/locks, нет secrets/cookies/runtime/private reports |
| A25 | NEWS RU без перевода | NEWS-05 / E4–E8 | Разрешённый синтетический RU source → draft → independent review; MADLAD отключён и translate-вызовов 0; mixed/unknown/non-RU без draft; mirror/repeat дедуплицирован; unknown сохраняется; две синтетические цели имеют изолированный read-back |
| A26 | D10–D12 storage governance | D10–D12, A18/A19/A22 / E8 | Полная инвентаризация томов/БД/WAL/компонентов; доказанный байтовый и inode floor; soft/hard gates; версия retention registry; archive read-back+restore; точная история дедуп/unknown после restore; повторные циклы показывают плато либо блокировку; отдельно доказано физическое освобождение |

Текущий статус тестового и runtime evidence по A06–A13 приведён в
[матрице трассировки](docs/A06_A13_TRACEABILITY.md). Отдельные локальные тесты
и runtime-срезы не означают принятие критерия, пока не закрыт его полный
pass-result и проверка на соответствующей целевой среде.

Функциональные изменения проверяются адресными тестами и канонической командой
выбранной базы `python scripts/check.py`; БД/claims/очереди/отправитель — также
`--postgres` на отдельной тестовой БД. Если актуальная база поддерживает профиль
`--max-telegram`, область исключений явно фиксируется: его успех не выдаётся за
проверку всех платформ. Linux/browser/GPU/crash tests выполняются на целевом
типе среды. Пропуски и untested функции перечисляются, а не прячутся в общей цифре.

## 15. Состав финальной поставки и открытые решения

Поставка включает source/patch manifest, reuse/license matrix, версии контрактов,
Dockerfiles/Compose/locks/digests, миграции, четыре безопасных примера конфигурации,
science compatibility profile, UI, переносимые тесты, load/soak и restore proofs,
deployment/cutover/rollback runbooks, схему данных/сетей и CHANGELOG.
Секреты и приватные runtime-доказательства поставляются отдельно от исходного архива.

Перед включением конкретного экземпляра владелец задаёт темы/исключения, источники
и права, каналы, языки, частоту/TTL, степень автоматизации и бюджет генерации.
Перед видео требуется модель/оборудование с подтверждённой производительностью.
Перед production нужен план вместимости и места для backup/релиза.
Эти решения не мешают реализации ядра, безопасных примеров и изолированных тестов.

Успех документационного этапа означает связное ТЗ и проверенные сведения,
а не успешную будущую контейнеризацию или гарантию качества всех автоматически
созданных материалов. Каждая из этих возможностей принимается своим сценарием.

Срез E5/S03 26.11.2026: реализованы `state.begin_effect`, `state.use_effect`,
`state.inspect_effect` и `state.inspect_job_effects`. Скан effect history привязан к
точным `job_id/parent operation_id/parent input_hash`; первый запрос фиксирует
watermark, подписанный HMAC cursor фиксирует дальнейшие страницы и отклоняет
подмену scope/cursor. 10 focused S03 unit tests проходят. Это source/unit evidence:
`record_effect`, `reconcile_effect`, S02/S04 consumer wiring и PostgreSQL acceptance
не завершены; VM113 не обновлялась, внешний эффект не выполнялся.

Уточнение E5/S03 26.11.2026: исходный API service теперь реализует все 18/18
операций C03, включая append-only `record_effect` и `reconcile_effect` с точным
idempotency body, pin receipt verification, executor authorization, текущим fencing,
late-evidence без отката состояния и reconciliation только после истечения/revoke
исходного grant. 29 focused profile/contract tests и package check 1.3.0/архивного
1.2.0 прошли. PostgreSQL v4 acceptance, конкуренция/сбой, C04 S02/S04 producer-
consumer wiring и VM113 rollout остаются незавершёнными; рабочие службы не менялись.

E5/S03 executor-side slice 26.11.2026: `profiles/effect_executor.py` связывает
pinned `ReceptHTTPClient` с одноразовым external callback: `use_effect` должен
вернуть `granted_once` до callback; spent/unknown use не запускает его; callback
ошибка записывается как `unknown`; после неизвестного `record_effect` повтор
callback запрещён. Synthetic HTTP transport прошёл обе contract schemas. Helper
пока не включён в S04 active-claim delivery, значит producer/relay/job API wiring
и runtime acceptance остаются открыты.

Дополнение E5/S03 26.11.2026: `begin_planned_effect` теперь выдаёт permit из S21
по точной effect_plan записи, а S23 helper предварительно сверяет его с prepared
`state.inspect_effect`, grant binding и resource fence до consume/callback. Это
source-level role split с синтетическими contract tests (полный профильный suite:
350 passed, 11 DB skips); реальный relay S21→S22→S23, C04/S04 wiring, PostgreSQL и
VM113 acceptance не заявляются.


Обновление E5/S03 26.11.2026: добавлен executor helper для `state.inspect_effect`
до `use_effect`; permit сверяется с prepared записью, issuer grant binding и resource
fence перед callback. Role clients S21/S23 проверены отдельно. Это unit/contract
проверка, не работающий `max_browser.send` endpoint и не VM113 acceptance.


E1/S23 source increment 26.11.2026: `profiles/max_browser_service.py` adds the
pinned `max_browser.send` FastAPI ingress. It authenticates only S22 service-token
hashes, validates request/receipt schemas and bounded body size, binds dispatch to the
canonical C11 snapshot hash and lease target, and requires `EffectBoundMaxBrowserSend`
with C03 inspect/use/record plus pre-click guard. The app refuses composition without
that effect gate. Full local profile suite: 356 passed, 11 database acceptance skips,
run with explicit PYTHONPATH to the approved 0.15.28 source. It remains source-level:
there is no native BrowserMax callback wiring, S22 relay, Docker image/runtime or VM113
acceptance; no send was attempted.


S23 expiry fence 26.11.2026: `EffectBoundMaxBrowserSend` сверяет `lease.not_after` и
`permit.not_after` по aware UTC clock до начала C03 barrier и повторяет эту проверку
после consume непосредственно перед pre-click guard/native callback. Если срок истёк
между стадиями, callback не запускается, а consumed effect фиксируется как `unknown`
для сверки; он не повторяется автоматически. Synthetic time-advance test подтверждён.

E1/S22 relay source increment 26.11.2026: добавлен `profiles/max_bridge_relay.py`
и exact-0.15.28 Docker/Compose overlay. Relay проверяет contract digest, caller token
hash, разрешённое соответствие S21/S29 ingress и request schema, затем один раз
вызывает только `max_browser.send` у S23. Transport-only `ingress` и `postiz`
поля не передаются effect executor; unknown результат требует reconciliation и
не повторяется. `ReceptHTTPClient` разрешает `x-effect=external` с теми же
request/receipt schema gates и консервативной unknown-классификацией. Синтетические
relay/client tests: 12 passed; полная профильная регрессия 381 passed, 11 DB
acceptance skipped без DSN; Ruff и Compose config прошли. Это source/contract proof:
Docker image не собран, сеть/секреты не развёрнуты, VM113 runtime и MAX readback
не проверены, внешней отправки не было.

E1/S23 container wiring 26.11.2026: добавлен `max_browser_entry.py`, который
строит `BrowserNativeAdapter.from_installed_01528`, отдельные Recept clients для
S03 и S06 и C05 asset bridge; handler остаётся `EffectBoundMaxBrowserSend` с
pre-click C03 guard. Dockerfile и Compose используют только приложение 0.15.28,
изолированный browser volume с pre-start owner initialization и service networks без
host port. Синтетический health startup не вызывает browser/native transport;
focused suite 36 passed, profiles + portable E2 regression 443 passed/11 DB skips,
Ruff и Compose config passed.
Это scaffold: Docker build и VM113 runtime не проверены; внешний egress к MAX
не включён, secrets/project config не подключены. E9 и реальные отправки не
выполнялись.

S21→S22→S23 synthetic chain follow-up 26.11.2026: `test_max_bridge_relay.py`
теперь проводит Postiz-provider caller envelope через S22 FastAPI route и
authenticated S23 FastAPI route в fake C03 client. Проверено `inspect_effect` →
`use_effect` → `record_effect`, mock native callback вызван один раз, receipt
вернулся обратно caller; transport-only caller fields удалены на границе S22.
Весь profiles + portable E2 набор: 442 passed, 11 PostgreSQL skips; Ruff clean.
Это не Docker, Postiz account или browser/max acceptance.

E1/S23 native adapter update 26.11.2026: `profiles/max_browser_native_adapter.py`
now binds the ingress to the exact verified `max_postiz_agent 0.15.28`
`browser_worker.publish` and `read_preclick_failure`. It enforces the canonical
C11 text hash, article-illustrated-v2 title/media shape, S06 asset byte SHA, image
MIME/dimensions and runtime-root staging; serializes writes to one persistent
browser profile; passes the C03/C11 pre-click guard into the native worker; and
accepts a known pre-click failure only if the worker's journal proof SHA matches.
Confirmed worker output is still `published_unverified` until independent MAX
readback. Evidence requires S06 persistence and pin receipts. Synthetic S23 tests
(10) and full profile suite (360 passed, 11 skipped for absent isolated DB DSNs),
Ruff, py_compile, recipes-v1 package check and platform-v1 contract check passed.
This supersedes the preceding statement that there was no native callback adapter,
but does not mean production/runtime wiring: Docker image, durable S06 client,
S22 relay, VM113 acceptance and real browser readback remain unverified. No live
transport was called.

E1/S23 C05 evidence bridge update 26.11.2026: `profiles/max_browser_assets.py`
reuses `ReceptAssetStore` to call S06 `assets.head/read_chunk` for media, verifying
chunk offsets, sizes, per-chunk SHA, final SHA, exact asset reference, MIME and
bounded length before handing bytes to the exact 0.15.28 worker adapter. Its evidence
writer uses S06 begin/write_chunk/finalize/pin with publishing scope and restricted
`delivery_evidence` metadata; S06 remains the signing authority. Synthetic tests
cover successful multi-chunk media read, tampered chunk rejection, and evidence pin.
The native adapter can receive this bridge directly. This proves the local contract
mapping only; no deployed credentials, S06 service or MAX transport were invoked.

E1/S23 C03 pre-click fence update 26.11.2026: contract `recipes-v1` 1.3.1
adds the exact S23 caller to read-only `state.inspect_binding`; S04 remains the
only binding writer/revoker. `S03PreclickGuard` now re-reads that binding after
effect consumption and immediately before browser click, comparing resource,
binding ID, job, queue epoch, operation, input hash and fence; it also confirms
that the same S23 effect is still consumed and both lease/permit/binding expiries
are live. Read errors, revocation, replacement, stale fence or malformed evidence
block click. `from_installed_01528` requires the state client and constructs this
guard itself, preventing a production factory caller from injecting a permissive
callback. The role client test proves the 1.3.1 ACL accepts only the exact read.
Synthetic/profile tests and package checks pass; the contract and image are not
deployed, so Docker/VM113 acceptance remains pending.

E3 single-instance UI scope update 26.11.2026: the Postiz profiles route now
loads its immutable instance ID and profile kind from server environment and
allows initializing/editing only that one profile. The owner BFF retains its
session/origin/RBAC checks; the API independently rejects cross-instance reads,
edits, activations and target bindings before DB access. Exact-source UI
compilation and the Postiz overlay suite pass (102 tests). This is not a built
or deployed Postiz image; environment wiring, central control DB ACL and
multi-instance runtime acceptance remain open.

E3 control-plane isolation hardening 26.11.2026: review found that route-level
instance scoping alone did not protect the shared registry from a compromised
API process holding a superuser DSN. The control schema is now version 3 with
`session_user`-bound PostgreSQL row-level security across all instance rows;
each API gets a dedicated non-superuser login mapped to one immutable instance.
The bootstrap administrator DSN is limited to one-shot central control-plane
schema init and separate opt-in role-provision overlays; normal control-plane
startup needs no API DSN and the admin credential is never mounted in per-instance stacks.
Upgrades from the verified v2 DDL require explicit digest-gated
`--migrate-v2-to-v3`. Compose set generation embeds the same validated immutable
image ID/digest in the control plane and all five instance stacks, with
`pull_policy: never`. PostgreSQL images are also independently digest-pinned;
the source control-plane manifest contains fail-closed render-required markers.
Provisioning rejects an API credential that matches the administrator password.
Control-plane schema startup first runs offline
module/distribution version check. Focused Windows suite: 67 passed, 5 PostgreSQL
acceptance cases skipped without `EDITORIAL_CONTROL_TEST_DSN`; those skips include
live role/RLS cross-instance and v2-to-v3 migration probes. Docker/VM113 acceptance
is still pending; no database was migrated and no service/VM settings changed.

E3 UI-network follow-up 26.11.2026: `Dockerfile.editorial` now copies both
profiles UI modules, and `compose.profiles-ui.yaml` supplies per-instance
identity, owner IDs and the BFF internal key from a file secret. The BFF reads
that mounted key without requiring it in container environment. Per-instance
Compose provides a distinct internal BFF network shared only with its profile
API; Postiz has no direct route to application/control DB networks. Tests: 103
Postiz overlay checks and static Compose validation for four instances, control
plane and synthetic overlay merge pass. No Postiz image, VM113 stack, API read
or external transport was run; E3 runtime remains pending.

E3 native UI build-path correction 27.11.2026: the checked base
`max-postiz-linux:0.5.1` has no frontend source tree, so it cannot build the
native profile route. The supported path is now the existing fresh upstream
Postiz 2.25.1 image recipe (`Dockerfile.production`, exact GHCR digest) plus the
existing owner BFF/UI patch, keeping the profile API/worker on agent 0.15.28.
The production Docker context now explicitly includes both profile route files;
`editorial-manifest.json` pins seven adapted UI/BFF source files and the patcher
rejects local source drift. Build preflight canonicalizes UTF-8 source newlines,
so pinned Git blob hashes validate on Windows checkouts as well as Linux. The
historical helper on `max-postiz-linux:0.5.1` is read-only and rejects builds.
official v2.25.1 tag source was downloaded to ignored local data and all 13
upstream source pins matched after line-ending normalization. Local Postiz
production recipe tests and overlay contract/type tests pass. Docker daemon is
unavailable on this workstation. Read-only Proxmox/QGA shows VM113 running,
VM112 stopped, zero running guest containers, no local copy of the pinned Postiz
2.25.1 image, and 0.8 GiB free in the 50 GiB Docker data-root volume (98% used).
Therefore no image build or E3 browser/runtime check is claimed; VM113 and
working servers were not changed.

E3 API-role grant remediation 26.11.2026: provisioning now rejects object
ownership, then runs transactional `DROP OWNED` for a deterministic existing
API role before restoring only `CONNECT` and the registry allowlist. This clears
stale direct grants, including `TRUNCATE`, across the control database and
shared database objects. A PostgreSQL regression case seeds `TRUNCATE` before
provisioning and asserts it is absent afterward. The exact 0.15.28 Windows
profiles suite passes (414 passed); 14 PostgreSQL cases, including this new
regression, skip without isolated test DSNs. Ruff and compile checks pass. A
verified source-only bundle has 24 inputs/25 tar members and passes offline
execution (67 passed, 5 database skips), but browser policy blocks reading its
local file into the Proxmox console; it has not been sent to VM113. No database,
VM, working server, or outbound transport was changed; E3 DB/runtime acceptance
remains open.

E3 PostgreSQL grant-mechanism smoke 26.11.2026: VM113 ran a disposable
PostgreSQL 16.15 container by pinned local image ID with `--network none`,
read-only rootfs and tmpfs-only database state. `DROP OWNED` changed direct
schema/table/sequence/function privilege checks from true to false; the function
check explicitly removed PostgreSQL's default `PUBLIC EXECUTE` grant first.
Container was stopped with `--rm`, and a read-back found no matching container;
VM112 stayed stopped and VM113 stayed running. This proves the native PostgreSQL
primitive only: the project regression suite, current source bundle, API role
connection/RLS, and runtime Compose remain untested on VM113. The rebuilt bundle
still resides only in ignored local staging because the browser rejected local
file URLs; no workaround was used.

E8 source-bundle verification requires a separately obtained archive SHA-256,
bounded reads of regular non-symlink archive/sidecar/pinned ZIP inputs, and parsing
from the exact archive bytes whose digest was checked. Duplicate JSON object keys
in the sidecar or internal manifest are rejected; the generated sidecar is not a
signature or an independent provenance attestation.

#### E4 progress: update review proposal — 27 ноября 2026

Для NEWS-02/03 добавлен чистый планировщик `news-update-review-v1`: при exact
identity изменённая версия связывается с точными ID/хешами предыдущих
наблюдений и снимком новой версии. В результат входят изменённые поля,
хеш профиля, причины и временное доказательство свежести. Если источник задаёт
`updated_at`, оно валидируется и используется для возраста; время раньше
`published_at`, нечисловое, бесконечное или нулевое блокирует кандидата.
Устаревшая поправка доступна только как retrospective review; конфликт,
двусмысленная связь и более старая версия не дают review-предложения.
Все предложения требуют редакторского решения и пояснения и всегда имеют
`eligible_for_preparation=false` и `publish_as_fresh=false`. Этот срез не меняет
схему или API, не сохраняет черновик и не вызывает отправку. Целевые тесты:
61 passed, 6 PostgreSQL tests skipped без изолированной DSN; Ruff и compileall
прошли. Полный profiles suite на первом прогоне дал 423 passed, 14 skipped,
1 failed из-за устаревшего SHA `test_news_store.py` в reuse-manifest; SHA
обновлён, повторный полный прогон ещё требуется. Поэтому этап E4 и DB/runtime
приёмка остаются незавершёнными.

#### E4 NEWS review hardening — 27 ноября 2026

По результатам независимого code/test review закрыты дополнительные edge cases:
впервые обнаруженная старая статья не становится подготовленной только потому,
что source `updated_at` свежее; проверка выполняется и при стандартном вызове
store без аргумента `now`. Watermark ревизии считается по `exact_identity`
наблюдениям, а prior snapshot пересчитывается для проверки observation_id,
text_hash и canonical URL перед созданием proposal. Границы TTL проверены:
ровно 7200 секунд — текущая ревизия, 7201 — только retrospective review.
Исправлен cross-source fixture с невозможным временем обновления.
Final exact-0.15.28 profiles run: 430 passed, 14 пропусков PostgreSQL без DSN,
1 известное предупреждение Starlette/httpx; focused NEWS — 67 passed, 6 skipped;
Ruff и compileall прошли. DB и VM runtime acceptance остаются открытыми.

#### E4 A07 offline scenario — 27 ноября 2026

Добавлен единый сценарий матрицы A07 в чистом planner: три независимых
издательских наблюдения связываются одним event_id; изменение исходного источника
сохраняет ссылки на три прежние версии; при возрасте updated_at ровно в пределах
TTL update допускается только к review, а после 7200 секунд становится только
ретроспективным и не готовым к подготовке/публикации. Сценарий не обращается к
источникам, БД, Postiz или transport. NEWS: 68 passed, 6 PostgreSQL skipped;
полный profiles на 0.15.28: 431 passed, 14 skipped, 1 deprecation warning;
Ruff, compileall и source-hash проверка прошли. Compose и PostgreSQL части E4
всё ещё не приняты.

#### E6 historical batch preview — 27 ноября 2026

Добавлен чистый `finance_preview.py`, который повторно использует строгий
`finance_batch.validate_batch` и Decimal renderer `finance_bulletin`. Проверяются
exact SHA батча, instance, timestamp и только historical availability. Evidence
связывает batch, policy, fact IDs, conflicts и полные source/rights hashes.
Результат всегда `state=historical_review`, `publishable=false`; нет БД, provider,
approval или transport. Синтетическая матрица проверяет конфликты, provenance и
policy mutation, разворот порядка входа, digest/instance/time, дубликаты,
неисторические значения и лимит 1000 фактов. Focused finance suite: 26 passed;
полный результат добавится после завершающего exact-0.15.28 прогона. DB и live
provider acceptance этапа E6 открыты.

#### E4 русскоязычные docstrings — 27 ноября 2026

Docstring Generator описал в `news_events.py`, `news_filter.py` и
`news_pipeline.py` контракты URL normalization, прав/freshness/topic gates,
неизменяемую историю, exact update lineage, retrospective review и отсутствие
разрешения на подготовку/публикацию. Поведение и тесты не менялись. По его
прогону: NEWS focused 65 passed, Ruff/compileall/diff-check чистые на exact
0.15.28; полный combined suite запускается отдельно.

#### E6 final offline verification — 27 ноября 2026

После расширения provenance/time/availability assertions весь `profiles` suite на
точном окружении 0.15.28 завершился: 443 passed, 14 PostgreSQL tests skipped
без isolated DSN, 1 Starlette/httpx deprecation warning. Это сохраняет scope
только локальной synthetic-проверки; DB, provider, container и VM113 acceptance
для E6 не подтверждены.

#### E6 validation matrix follow-up — 27 ноября 2026

Пустые списки `instruments`/`metrics` в текущем контракте bulletin означают
wildcard; тест теперь отдельно называется «нет подходящих фактов». Добавлены
проверки синтаксически неверного SHA batch. Повторный focused finance run: 28
passed; полный exact 0.15.28 profiles suite: 445 passed, 14 PostgreSQL skipped,
1 существующее предупреждение. Входы остаются synthetic/historical; preview
непубликуемый, E6 runtime не принят.

#### E5 portion scaling documentation reconciliation — 27 ноября 2026

Обновлён `profiles/README.md`: он ошибочно говорил, что C04 normalize не
вызывает `RecipePortionScale/v1`. В коде уже существовал dispatch через
`C05RecipeRulesAdapter` по точному `target_servings` и тест S08→C03/C04, который
проверяет commit одной revision с scale evidence. Поведение кода не менялось.
Проверки на exact 0.15.28: portion scale + rules asset + S08 scenario — 22
passed. Это не подтверждает полное DB/Compose acceptance E5.

#### E6 batch timestamp ordering — 27 ноября 2026

Preview дополнительно проверяет, что каждый нормализованный `received_at` не
позже `batch.checked_at`. Это предотвращает batch receipt, который по времени
предшествует включённому в него факту; равные инстанты допустимы. Focused finance
suite — 28 passed; весь exact 0.15.28 profiles suite — 445 passed, 14 skipped,
1 warning. Read-only code review подтвердил timezone-aware сравнение. DB/provider
и runtime acceptance не проводились.

#### E7 atomic media QA receipt — 27 ноября 2026

`media_qa_runner.write_receipt()` записывает и fsync-ит временный файл в каталоге
результата, затем атомарно создаёт конечное имя hard link без перезаписи.
Ошибки записи/fsync/link не оставляют частичный конечный файл; существующая
квитанция сохраняется. Ошибка удаления временной ссылки не меняет результат
публикации: после успешного link финальная квитанция остаётся полной; при любой
ошибке очистки скрытый `.tmp` может остаться.
Failure-injection tests покрывают fsync, link, cleanup и успешный retry. На exact
0.15.28 `test_media_qa_runner.py` прошёл (6 tests). Это только локальное усиление
надёжности QA receipt; оно не принимает генератор, права, лицензированные
assets, PostgreSQL, Docker build, VM113 runtime или A12/A13.

#### E8 bundle replay — 27 ноября 2026

Для commit `e8f2a954886f9fea85d337701a2bf082054e8b0d` создан переносимый bundle
(4 488 620 байт, SHA-256
`af11824649914ac846f8cac65dc2addcb794d4fb5074f6074803438ccd322b73`). Независимая
проверка и извлечение подтвердили 2 120 файлов, package 0.15.28 и commit
identity; весь профильно-E8 набор из извлечённого артефакта прошёл: 499 passed,
14 PostgreSQL tests skipped без isolated DSNs, 1 существующее warning. Это
локальная rehearsal: передача в VM113, runtime/DB/restore, recovery, UI/browser,
72h soak и внешний мониторинг ещё не приняты.

#### E0 canonical 0.15.28 regression baseline — 27 ноября 2026

В закреплённом source snapshot `0.15.28` (`data/platform-e0/build-source-20261125`)
повторно выполнен штатный `scripts/check.py` в его изолированном Python 3.12.0
venv. Все стадии завершились `passed`: проверка среды/lock-файлов, dependencies,
точная installed wheel, lint, format, JavaScript, Chromium smoke, полный pytest и
diff. Полный набор: 8462 passed, 216 skipped, 0 failed/errors, одно warning.
Пропуски включают Linux/POSIX сценарии на Windows и PostgreSQL без явной тестовой
DSN. Это усиливает E0 baseline evidence, но не закрывает Linux VM, PostgreSQL,
Docker, runtime integration или внешние сервисы.

#### E7 C05 → isolated image/video QA → generation journal — 27 ноября 2026

Generated PNG/JPEG и MP4 теперь используют единый per-instance C05 operation,
проверяют immutable finalize/head и полный content read-back, затем требуют
обязательный QA executor. Host runner вызывает готовый `media-qa` по immutable
image ID только через проверенный локальный Docker Unix context: no network,
read-only root/input, no capabilities, bounded tmpfs output. Host-side Pillow or
FFmpeg fallback запрещён. Image/video receipts передаются в существующий
`MediaAsset/v1` adapter; E7 остаётся review-only, права неизвестны, QA pending,
публикация запрещена.

После успешного C05 read-back и QA новый same-state `completed` event хранит
bounded полный C05 record, QA envelope и adapted-evidence SHA; исходный completion
и job result не меняются. Replay одинаковых evidence идемпотентен, несовпадающая
receipt конфликтует. Метка trust фиксирует, что producer authenticity заявлена
вызывающей стороной: PostgreSQL event сам не криптографически аттестует S06 или
факт запуска контейнера.

Synthetic verification на точном package/import 0.15.28: 22 focused tests;
полный profiles + E8 — 572 passed, 15 PostgreSQL DSN skips, одно существующее
Starlette предупреждение. Настоящий Docker daemon и PostgreSQL acceptance
недоступны; PVE operator SSH/authentication для VM113 отсутствуют. Поэтому E7
backend inference, Docker runtime, S06/PostgreSQL и VM113 ещё не приняты.

### Checkpoint 2026-11-28: E2/E4

Для E2 на VM113 подтверждены `llama-server --version` закреплённого llama.cpp
b12649, разрешение runtime-зависимостей через `ldd` и отдельные короткие
синтетические completion Hy-MT, Qwen и Ministral на полных закреплённых весах.
Текущий capacity snapshot ниже порога безопасного повторного запуска Qwen и
Hy-MT; новые запросы не запускались и gate не обходился. E2 остаётся открытым
по reboot recovery и сквозному model-router пути приложения.

Для E4 на VM113 прошла отдельная транзакционная A07-проверка PostgreSQL на
синтетических наблюдениях с полным rollback и нулём внешних действий. Это не
закрывает polling/worker вертикаль, четыре профильных стека или A22 mixed soak.
Упоминание выше об отсутствии PVE-доступа отражает более ранний срез и
заменено последующей read-only проверкой на VM113; незавершённые проверки E7
и полная эксплуатационная приёмка остаются открытыми.

### Focused E5/E6 regression — 28 ноября 2026

В закреплённой локальной среде `data/platform-e0/venv-0.15.28` пакет был
проверен через `importlib.metadata` как `max-postiz-agent==0.15.28`; модуль
загружался из `data/platform-e0/build-source-20261125`, а не из корневого
checkout 0.15.18. Выборочный набор E5/E6 и смежных profile adapters прошёл:
154 passed, 1 пропуск для PostgreSQL finance integration без
`EDITORIAL_FINANCE_TEST_DSN`, одно существующее предупреждение Starlette.
DSN-переменные базы в процессе теста отсутствовали, поэтому тест не подключался
к живым БД. Это усиливает локальную регрессионную проверку, но не заменяет
PostgreSQL/Compose/VM и provider acceptance E5/E6.

#### Profiles + E8 regression after image-version guard — 28 ноября 2026

Проверка `profiles` и `deployment/e8` на той же закреплённой среде завершилась
`787 passed, 28 skipped, 1 warning`; пропуски вызваны отсутствующими PostgreSQL
DSN/disposable service fixtures или Windows developer-mode symlink. Первый
прогон выявил единственный пропуск build-time 0.15.28 guard в
`deployment/e3/idle-candidate/Dockerfile`; после добавления exact module и
distribution check до первого `COPY` отдельный `test_image_version_policy.py`
прошёл (`1 passed`), затем полный набор прошёл. Это source regression, а не
Docker build/VM acceptance: локальный Docker daemon отсутствовал, а VM113 не
менялась.

#### E2 recovery source regression — 28 ноября 2026

В pinned venv 0.15.28 выполнен набор `deployment/e2` с тестовыми фикстурами
`conftest.py` и смежных исходных тестов из того же source snapshot: 80 passed,
3 skipped без disposable `TEST_DATABASE_URL`, одно существующее предупреждение
Starlette. Эти проверки покрывают unit-поведение recovery daemon, receipt,
quarantine и model adapters. Позднее 28 ноября на VM113 три PostgreSQL/Docker
сценария прошли в изолированных запусках: `test_docker_quarantine.py` — 2
passed, `test_docker_recovery_daemon_full.py` — 1 passed. Recovery receipt,
неизменность dispatch, synthetic `unknown`, завершённый marker и новые healthy
поколения проверены; временная тестовая инфраструктура удалена. Полные детали,
ограничения и redacted evidence указаны в [E2 README](deployment/e2/README.md)
и записи 1.0.473. Реальная перезагрузка VM113 и полный runtime-recovery на
сервисном стеке остаются открытыми.

### E3 shared platform image — 28 ноября 2026

Общий `Dockerfile.platform` собран на VM113 из curated context с 200 файлами;
все их SHA-256 совпали с локальным checkout. Base image проверен как exact
`0.15.28`; build выполнялся с `--pull=false --network=none`. Image
`sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`
прошёл offline `version-check`, Compose config и одноразовый Compose smoke.
Пятнадцать allowlisted role modules импортировались внутри контейнера; news,
image/video и recipe-normalizer healthchecks прошли только с loopback synthetic
readiness. Контейнер был read-only, без сети и capabilities, с UID/GID 10001.

Первый runtime smoke обнаружил, что `--healthcheck` normalizer работал только в
прямом запуске модуля, не через shared dispatcher. Проверка перенесена в `main`
и покрыта тестом `platform_entry → recipe-normalizer`. На pinned environment,
где импортируемый package и metadata равны `0.15.28`, focused набор завершился
`21 passed`. Этот этап принимает сборку и изолированный launcher smoke, но не
принимает отдельные DB/API роли, четыре Compose стека, миграции, backup/recovery,
модельный router или transport. Первый build-вызов с голым `sha256:` как base
остановился до Dockerfile из-за трактовки значения как registry reference;
исправленный build использовал уже проверенный локальный E1 tag.

#### API и Compose fixture — продолжение E3, 28 ноября 2026

На том же image запущен один контейнер `profile-api` с двумя временными
PostgreSQL 16.15: control plane и отдельная БД тестового экземпляра. Сеть
`e3-common-api-8647d1b` внутренняя (`198.18.0.0/28`), опубликованных host ports
нет. Синтетический сценарий создал paused `news-template`, проверил точное
readback и получил HTTP 422 на попытку состояния `active`; revision после отказа
не изменился. Текущий read-only запрос подтвердил `/health` 200, version 0.15.28,
одну сохранённую paused-запись и healthy API/DB containers. Квитанция
`data/check-runs/e3-common-api-vertical-vm113-20261128-8647d1b.json` (игнорируемый
файл, SHA-256 `4563f120c8141372c5da11ddee1df233a010426f985b6780b85cd5c5f2e2aeec`) не содержит секретов. VM112 прочитана
как `stopped`; VM113 — `running`.

Отдельно на VM113 `docker compose config --quiet` прошёл для закреплённого
compose set: control plane, пять шаблонов (news, recipes, finance, trend-media,
legacy science) и пять role-provision overlays. Проверка только отрендерила
конфигурации — дополнительные сервисы не запускались. Отдельный отчёт от
27 ноября содержит четырёхпрофильные API/DB и browser readback на предыдущем
специализированном образе 0.15.28; это доказательство не переносится на новый
общий image автоматически. Для завершения E3 требуется проверить четыре API на
общем image и повторно сверить profile/API readback. Cross-instance RLS и
recovery принимаются только отдельными сценариями. Ни этот fixture, ни общий
image не включают внешние отправки.

#### E3 rollout of the shared API image — 28 ноября 2026

Четыре текущих синтетических API (`e3-news`, `e3-recipes`, `e3-finance`,
`e3-trend-media`) последовательно пересозданы только для сервиса `profile-api`
с `--no-deps` на образе
`sha256:952583d4d3e3068ea5338d39c2252c782b3245ace9b2d39523f0255a77f21803`.
Все четыре контейнера healthy. В каждом прямые authenticated `GET /health` и
`GET /internal/editorial/profile-instances` вернули HTTP 200; версия равна
0.15.28, виден только собственный instance с `profile_state=paused` и revision.
Control/instance PostgreSQL и Postiz UI не пересоздавались этими командами.
Синтетический read-only scope других владельцев проверялся в отчёте
27 ноября на специализированном API image; полный RLS replay после переноса
общего image требуется повторить.

Повторный browser probe был ограничен одной новой синтетической news-записью.
Chrome 157 запустился и локальный UI GET вернул `/auth` (200), но auth POST на
том же loopback origin завершился `TimeoutError`. Probe не выдал успешную
квитанцию; последующий API list подтвердил, что целевой профиль не появился,
а исходный `e3-news` остался paused. Прежний успешный UI/RLS отчёт от 27 ноября
относится к специализированному API image и не считается browser acceptance
для нового общего image. Внешних отправок не было.

Локальный harness обновлён: вход теперь выполняется через штатную страницу
`/auth/login`, а guard разрешает ровно один same-origin POST только с точными
synthetic `.invalid` credentials, `provider=LOCAL` и пустым `providerToken`.
Cookie не читается и не выводится. Это устраняет расхождение с UI-сценарием, но не
устанавливает причину прежнего timeout и не является VM113 acceptance; новый browser
путь ещё нужно проверить после закрытия D12.

#### E3 Postiz auth timeout diagnostics — 28 ноября 2026

Read-only диагностика после неуспешного browser probe подтвердила, что Postiz
UI контейнер `e3ui-news-postiz-1` работает, не перезапускался и не был OOM-killed;
синтетический `.invalid` владелец присутствует в тестовой БД. PostgreSQL
`pg_isready` принимает подключения, по `pg_stat_activity` видны 1 active и 6
idle соединений, незапрошенных lock — 0; Redis отвечает `PONG`, Temporal
работает. Chrome 157 стартует, локальный UI GET `/auth` возвращает 200. Ошибка
login POST остаётся `TimeoutError`.

В логах Postiz есть старые `P1001`/`ECONNREFUSED`, однако их файлы записаны при
старте стека (`2026-11-27T23:07Z`), до browser probe; они не доказывают причину
текущего timeout. Связанных новых Docker stdout строк не найдено. Повторный
read-only API list подтвердил единственный исходный `e3-news` в paused и
отсутствие пробной записи `e3-news-platform`. Причина login timeout не
установлена; повторять вход/probe без новых диагностических доказательств не
следует. Redacted snapshot: ignored
`data/check-runs/e3-common-image-postiz-auth-diagnostic-vm113-20261128-8647d1b.json`,
SHA-256 `b3718b186e94da0aaa5bc1152499bd9526f0166ae17c782a3a36650c9c4167b6`.

Дополнительный read-only разбор access log контейнера от 28 ноября: 43 записи
`POST /api/auth/login`, из них 34 HTTP 200 и 9 HTTP 502. Последние две записи
(`03:08:53Z`, `03:11:00Z`) завершились HTTP 200 с 14 байтами ответа. Все девять
502 относятся к более ранним временам 27 ноября. Лог не содержит длительность
запроса; код 200 и размер тела не доказывают, что Playwright получил ответ или
успешно прошёл аутентификацию. Сводная квитанция не содержит исходных строк:
ignored `data/check-runs/e3-nginx-auth-log-summary-vm113-20261128-524585b.json`,
SHA-256 `6a84eb9e61ce86d984dbcf7a81b303f7fc5fc510d5f7fa396c083eb0654604d0`.
Диагноз остаётся открытым; повторный login не запускался.

Локальная redacted квитанция четырёх API:
`data/check-runs/e3-common-image-four-profile-api-vm113-20261128-8647d1b.json`,
SHA-256 `7e9b0d965c24165ebc0c66cba4a7100f14f4299cff01b7c011a5c9eeca95860b`.
Поэтому E3 принял четыре shared-image API роли, но остаётся открытым по
Postiz/BFF browser readback на этом образе, повторному cross-instance RLS и
общему recovery/restore.

#### E3, четырёхпрофильный стенд VM100 — 1 декабря 2026

Один образ API с агентом `0.15.28` и один тестовый образ Postiz 2.26.0
проверены на четырёх изолированных профилях. Chrome создал по одному
экземпляру NEWS, recipes, finance и trend-media. После перезагрузки каждая
страница показала точную ревизию и режим paused/manual.
Матрица прочитала четыре собственные записи (HTTP 200). Все 12 чтений
и 12 записей чужих профилей получили HTTP 404. Снимки реестра до и
после попыток записи совпали побайтно. Аудит покрыл 28 сервисов,
13 внутренних сетей, четыре отдельных тома загрузок и ноль внешних действий.

SHA-256 архива квитанций VM100
`1a8cad11f2c65855e008c40cbfcd0d1ad17999127986155f8fd1ce268d070f68`.
Повтор проверки образа на VM113 планируется после окна D12. Запуск
проверенного тестового образа в production требует отдельного решения E9.

#### E8 Russian NEWS synthetic feed fixture — 28 ноября 2026

Для изолированной E8-репетиции RSS renderer поддерживает явный режим `language="ru"`
только для профиля NEWS; английский режим остаётся значением по умолчанию. Проверяется
детерминированный русский заголовок/текст и отказ неподдерживаемого языка или другого
профиля. Это лишь генератор синтетического RSS: он не подтверждает сбор разрешённого
источника, language gate, worker, вызовы моделей, Compose, MADLAD-off readiness или
read-back MAX/Telegram. Полный acceptance A25 остаётся обязательным.

#### E8 RU NEWS collector rehearsal — 28 ноября 2026

Опция `rehearse_soak_collectors.py --news-russian` применяется только к NEWS паре
БД и строит profile с `topics.languages=["ru"]`,
`pipeline.translation="none"`, parser hint `ru` и синтетическим русским RSS. Остальные
редакции и default English режим не меняются. `legacy_collector_adapter` затем
классифицирует фактический текст до сохранения и помечает нерусское/неопределённое
в карантин согласно действующим правилам.

Это добавляет воспроизводимый collector путь, но само по себе не подтверждает
PostgreSQL ingestion, штатный worker, фактические вызовы Qwen/Ministral, ноль
MADLAD вызовов в Compose или MAX/Telegram synthetic read-back; эти проверки остаются
критерием A25 после D12 окна.

#### E8 RU NEWS mirror/replay extension — 28 ноября 2026

Синтетическая NEWS RU модельная фикстура содержит отдельный GUID feed-01 с тем
же каноническим URL и текстом, опубликованный на минуту раньше primary feed-00.
Реестр сортирует source IDs; poll_concurrency=1 сохраняет этот порядок.
До запуска модели seed должен доказать одну запись `new_event` и одну связанную `duplicate` в том же event ID. После подготовки
worker повторно обрабатывает зеркало и исходную запись: обе команды должны вернуть
`no_candidate`; у mirror отсутствует claim, claim primary не меняется, связанные с
primary material/story/draft/revision counts стабильны, общие generation runs и
model calls не растут. Ingestion metric допускает только ровно по одной строке от
feed-00 и feed-01 для exact mirror URL (primary на старте окна, mirror ровно на
60 секунд раньше); отсутствие/неверное время зеркала или иной повтор отвергаются. Это локальная синтетическая проверка; DB,
модель, Compose и VM113 runtime acceptance остаются обязательны после D12.

#### Russian NEWS collector and worker regression follow-up — 28 ноября 2026

RU-only synthetic collection is wired into the E8 rehearsal behind `--news-russian`.
The preliminary collector gate uses real text and a script ratio; it cannot distinguish
all languages written in Cyrillic. Therefore the production preparation worker must
obtain two independent RU confirmations before ingestion or drafting. The regression
for static `ru` hints now uses English text and proves that parser metadata cannot
admit it. Exact 0.15.28 focused suite: 52 passed, one PostgreSQL test skipped; Ruff
and diff check passed. No live inference or VM113 acceptance.

#### E8 model-backed NEWS RU prepare mode — 28 ноября 2026

`run_news_model_fixture.sh` принимает вариант `news-russian` только для NEWS.
Он строит изолированную конфигурацию Qwen/Ministral без MADLAD service/router,
создаёт RU-only/no-translation профиль и запускает production Compose worker
`news-prepare` 0.15.28 с закреплённым observation ID. Observer не вызывает
`prepare_one`: он только читает durable completed claim и независимо сверяет
точные source, rights, draft и revision через `soak_verify_news.verify_news`.
Отдельный replay helper запускает штатный worker-код внутри этого контейнера для
зеркала и уже завершённого primary; оба результата должны быть `no_candidate`,
без новых claims, inference или изменения записей. Затем worker ставится на паузу,
а штатный dispatch использует disposable synthetic MAX/Telegram inboxes и
подтверждает оба read-back. В receipt ожидаются `translate_calls=0` и
`madlad_enabled=false`. Это сквозной критерий, но runtime-сценарий ещё не запускался.

Observer также читает обе durable `language_check` квитанции и независимо проверяет
native OpenCode journal каждого ответа по точной модели, контексту, результату и
SHA-256; транзакции observer для control/NEWS устанавливаются `READ ONLY`.
У E8 fixture случайный идентификатор Compose-проекта на каждый setup. Cleanup setup
работает только если именно этот вызов создал fixture-каталог; cleanup run включается
после проверки точного ID, image digest, имени, owner label и network mode БД.

Этот вариант пока не запускался на PostgreSQL, моделях, Docker или VM113. Его
runtime-проверка отложена до окончания активного D12 окна; локальные тесты не
заменяют A25 и не разрешают реальные отправки.

NEWS v9 хранит в prepare claim точную SHA-256 ревизию реестра. Явная
миграция из закреплённой v8 сохраняет числа в `legacy_profile_revision`
и неизменённые события. Старый claim остаётся ограждением наблюдения.
Приёмка сверяет точную ревизию и наблюдает состояние из read-only транзакций
до 3 600 секунд. Конечный отказ останавливает проверку без новой попытки.

Hub, control и NEWS в E8 fixture — отдельные логические БД одного контейнера
PostgreSQL. NEWS prepare получает профильный SELECT-only control login и отдельный
Hub login с ограничениями на документы подготовки. Административные URL остаются
у отдельных команд настройки, синтетической отправки и сверки. Проверка
минимальных прав в полном Compose runtime остаётся частью пост-D12 приёмки.

E8 model fixture Russian variant was extended to use the native synthetic delivery
path after a ready draft is independently verified. It runs `soak_dispatch.py` with
the exact draft revision/hash and requires one read-back from each isolated MAX and
Telegram inbox. A failure remains in that disposable run's evidence for reconciliation;
the runner does not retry the same draft or clear its dispatch state.

The RU fixture also uses `news_opencode_native.configure` and the existing
`model_gateway_service` boundary with a unique per-run synthetic token and a server-side
allowlist limited to `qwen35-9b` and `qwen25-coder-7b`. Worker/OpenCode use only the
disposable DB network and an internal per-run `profile_model` network. The gateway
alone joins the private router network as well; neither DB nor worker has a direct
route to `llama-router`, and the gateway has no published port. Compose configuration
and offline auth/alias tests are not runtime acceptance. VM113 must still confirm the
network topology, successful own-token inference, neighbor-token/unknown-alias denial,
zero translate calls, exact draft replay and synthetic destination read-back after the
active D12 window.

The gateway authorization probe supplies a distinct random credential representing a
neighboring profile and requires HTTP 401. It does not log either credential or claim
to measure backend calls. The gateway service unit test separately proves that invalid
tokens and aliases do not call the configured upstream; runtime HTTP status alone does
not establish that fact.

#### E8 NEWS RU local verification update — 28 ноября 2026

На утверждённом exact 0.15.28 wheel `95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`
совпали package version и installed metadata. В изолированном `check-venv-0.15.28`
объединённый NEWS RU core + E8 fixture/gateway/reuse-matrix набор прошёл: 106 tests,
одно Starlette deprecation warning. Ruff и Compose config/topology assertions прошли.
Docker daemon недоступен: это не подтверждает gateway runtime, inference, реальную
Compose-сеть или VM113 E8.

#### E8 NEWS RU rejected-language fixture — 28 ноября 2026

The post-soak NEWS RU fixture now carries English, mixed-language and too-short RSS
items alongside the permitted Russian candidate. The exact 0.15.28 collector-derived
language gate is checked against each stored observation reason. During the model run,
the штатный worker must return `no_candidate` for each rejected observation, with no
Hub material and no extra model invocation; only the RU item proceeds to language
review, draft replay and two synthetic destination read-backs. Focused exact-wheel
regressions passed: 67 passed, one optional PostgreSQL test skipped. Python compile and
Ruff passed. This is local harness validation only; the 72-hour D12 window remains
active, and Docker/model/VM113 acceptance has not been run.

#### E8 NEWS RU focused preparation regression — 29 November 2026

В изолированной среде с установленной версией `max-postiz-agent` 0.15.28
выполнены 9 профильных модулей по русскому language gate, `NewsModelEditor`,
prepare runner/claims, pipeline/filter, OpenCode adapter и NEWS RU E8 fixtures:
**119 passed**. Проверка синтетическая/local и не вызывала модели или Docker.
Она не подтверждает gateway topology, inference, две destination read-back или
VM113 acceptance; A25 runtime остаётся открытым после D12.

#### Полная локальная регрессия `profiles` + E8 — 29 ноября 2026

В том же isolated environment `max-postiz-agent` 0.15.28 полный набор
`multifunctional-platform/profiles` + `deployment/e8` завершился: **1,102 passed,
33 skipped, 1 warning**. Skips связаны с отсутствующими disposable PostgreSQL
DSN/service fixtures и symlink capability Windows; предупреждение — deprecation
Starlette `TestClient`/httpx. Журнал находится в ignored
`data/check-runs/profiles-e8-full-01528-20261129.txt`. Это локальная проверка
контрактов, не inference, Docker, VM113 runtime или E8/A25 acceptance.

Текущий source-derived inventory
`profiles/storage-data-registry.synthetic.json` включает все пять профилей, но
имеет `coverage_status=partial` и `synthetic_only=true`: он перечисляет только
подтверждённые исходниками DDL/Compose декларации и отмечает runtime-пробелы.
Такой реестр не может включать production policy, сроки или автоматическую
очистку. Перед утверждением бюджетов необходимо на каждом экземпляре сопоставить
реально установленные таблицы/роли, базы и кластеры PostgreSQL, фактические
mount/device, shared consumers, WAL/temp/backup/archive/Docker пути, байты и inode;
неизвестная область сохраняется и блокирует retention apply. Для унаследованных
таблиц science_legacy применяется `profiles/legacy-0.15.28-table-index.json`: он
содержит точные строки деклараций, hashes файлов, commit исходника и hash
утверждённого wheel 0.15.28. Это подтверждает источник имён, но не установленную
схему, фактические строки, владельцев или runtime-размеры. API-возможности не
учитываются как таблицы; `max_schedule_journal` исключён по этой причине.

Реестр разделяет read-only weights/configuration E2 (`platform.model-artifacts`),
writable MADLAD runtime state (`platform.model-runtime-state`), optional Comfy CPU
model root (`trend_media.model-fixture-artifacts`) и writable named output
(`trend_media.fixture-output`). Оба E7 volume имеют `scope=fixture_only`: это один
изолированный image test, не production Trend Media store и не доказательство общих
потребителей. Output не имеет неявной политики очистки. E2 profile tags означают
доступность платформенной модели, а не подтверждённый mount в каждом профиле.
Compose source/target/access declarations не устанавливают фактический host path,
файловую систему/устройство, наличие файла, runtime SHA, объём или inode; проверки
сохраняют регистр имён переменных и Linux путей. Перед
production storage policy эти значения надо получить read-only с каждого
экземпляра; тестовые output volumes не считать production model storage.

#### D11 Compose path provenance — 28 ноября 2026

Реестр уточнён по runtime mount declarations: корректные NEWS OpenCode targets и
instance-ID volume names, точные E3 Elasticsearch targets, recipe volume keys отдельно
от filesystem paths, read-only finance batch отдельно от фактов БД. Неуникальные
Compose project volumes и отсутствующие host paths оставлены `unresolved`; added
explicit C05-consumer/volume-identity gap blocks production policy.


#### E8 broader local NEWS RU regression — 28 ноября 2026

После предыдущей core/E8 проверки выполнен отдельный проход 18 профильно-языковых
NEWS тестов и 3 NEWS E8 tests: **226 passed, 7 skipped**. Все skips связаны с
отсутствием disposable PostgreSQL DSN. Runner использовал отдельную Python 3.12 среду
и установленный wheel `max_postiz_agent-0.15.28` с SHA-256
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446`. Зависимости
тестовой среды устанавливались из актуальных ограничений wheel и не зафиксированы
отдельным lock-файлом. Результат покрывает локальные контракты/mocks, но не живой
inference, PostgreSQL роли/RLS, Docker topology, VM113 или synthetic MAX/Telegram
read-back. Эти gates остаются после завершения D12 soak.


#### Profiles + E8 local regression after D11 source index — 28 ноября 2026

Полный локальный набор `multifunctional-platform/profiles` и
`multifunctional-platform/deployment/e8` выполнен в отдельном Python 3.12 venv с
wheel 0.15.28: **1028 passed, 31 skipped, 1 warning** за 39 секунд. Пропуски
обусловлены отсутствующими disposable PostgreSQL DSN и service fixture; warning
относится к TestClient/httpx compatibility. Использованные зависимости тестовой среды
установлены из ограничений wheel без отдельного lock. Исполнение не запускало
Docker, модели или VM113. Результат не изменяет открытые PostgreSQL/restore, runtime,
72-hour D12 и A25 acceptance gates.


#### E3 browser probe egress guard — 28 ноября 2026

Офлайн review обнаружил, что `BrowserContext.route("**/*", ...)` не перехватывает
WebSocket handshakes. `browser_probe.py` теперь регистрирует WebSocket route до
создания страницы, закрывает каждое WebSocket соединение и включает попытку в
redacted receipt; любая такая попытка блокирует acceptance. Сохраняются только
scheme и host; URL path, query, userinfo, cookie и payload не сохраняются.
Добавлены раздельные коды timeout для загрузки
страницы, формы, отсутствующего/отклонённого POST и ожидаемого ответа. Это
повышает информативность следующей диагностики, но не устанавливает причину
исторического timeout. Проверены локальные helper regressions; браузер и VM113 не
запускались. По документации Playwright `route_web_socket` доступен с 1.48;
закреплённая browser-зависимость проекта — 1.63.0. Runtime acceptance остаётся
открытым до окончания D12 окна.

#### E3 Postiz 2.25.1 fresh UI build recipe — 28 ноября 2026

`deployment/postiz-max/Dockerfile.production` начинается с digest-pinned upstream
Postiz 2.25.1 image и перестраивает native backend, orchestrator и frontend после
проверки исходных source pins; compiled artifacts прежних локальных Postiz tags не
используются. Профильная UI адаптация копируется из manifest-pinned файлов и входит
в fresh frontend build. В локальной проверке `node --test` для production build,
editorial UI и startup прошли **145 тестов**; `build-production-image.cjs --check`
вернул `image_built=false`, `build_status=NOT_BUILT`,
`upstream_source_checked=false`, `runtime_verified=false`. Поэтому это проверенная
сборочная схема, но не собранный локально image и не VM113 browser acceptance. Для
закрытия нужны build на disposable VM113, проверка image/source pins и полные profile
create/edit/read-back через штатный Postiz browser BFF; реальных отправок нет.

#### E3 pinned upstream source verification and release security — 29 ноября 2026

Официальный GitHub release [`v2.25.1`](https://github.com/gitroomhq/postiz-app/releases/tag/v2.25.1) разрешился в commit
`91c91f633a0175fb3914dba64c932928c514b72a`. В ignored локальный каталог
`data/postiz-2.25.1-source/` получен checkout ровно этого commit; все 11 source
hashes в `source-manifest.json` совпали. Build gate теперь дополнительно сверяет
`git rev-parse HEAD` с закреплённым commit до проверки файлов, чтобы source-root
с другого checkout был отклонён. `build-production-image.cjs --check --source-root`
вернул `upstream_source_checked=true`, но `image_built=false` и
`runtime_verified=false`; checkout и образ не запускались как приложение.

Production gate остаётся закрыт по конкретным CVE. Postiz 2.25.1 затронут
CVE-2026-115931 (unrestricted provider methods: arbitrary file read/backend crash,
fixed in 2.25.2), CVE-2026-115932 (media path traversal/arbitrary file read) и
CVE-2026-115933 (forged signed tokens/session or organization takeover); последние
два исправлены в 2.25.3. Vendor records: [CVE-2026-115931](https://gadvisory.org/advisories/PSA-2026-JNXM56),
[CVE-2026-115932](https://www.cve.org/CVERecord?id=CVE-2026-115932),
[CVE-2026-115933](https://www.cve.org/CVERecord?id=CVE-2026-115933). Официальный
[release 2.25.3](https://github.com/gitroomhq/postiz-app/releases/tag/v2.25.3)
рекомендует обновление. Поэтому 2.25.1 остаётся исключительно E3 test pin:
source manifest отмечает три findings, builder отказывает без явного
`--test-only-vulnerable-upstream`, а разрешённый путь требует loopback origin и
тег `-test-only`. Никакая registration-настройка не снимает эти CVE. Production
требует исправленного Postiz pin и полного повторения E3/browser приёмки; тестовый
образ не может быть назван production-eligible.

#### E3 known-vulnerable Postiz test-only build guard — 29 ноября 2026

`source-manifest.json` теперь помечает pinned Postiz 2.25.1 как
`known-vulnerable-test-only` и перечисляет три critical finding. `--check` явно
возвращает `production_eligible=false`; обычный `--build` fail-closed. Для
согласованной синтетической E3-проверки допустим только явный
`--test-only-vulnerable-upstream`, literal loopback origin и image tag с суффиксом
`-test-only`; OCI labels тоже несут test-only и security-status. Это не мера
исправления уязвимостей и не production mitigation. Сравнение официальных Git trees
2.25.1 → 2.25.3 показывает 162 изменённых upstream paths, из них семь пересекаются
с source pins MAX/editorial patch; простой bump версии без переработки pin/patch set
недопустим. Подтверждено `node --test deployment/postiz-max/test-production-build.cjs`:
**24 passed**; `--check --source-root` и чужой-HEAD отказ проверены. Docker image,
VM113 и runtime не запускались, реальные отправки отсутствуют.

#### D11 NEWS admission local regression — 28 ноября 2026

На закреплённом Python 3.12 venv с wheel 0.15.28 прошёл полный локальный набор
`profiles` + `deployment/e8`: **1049 passed, 33 skipped, 1 warning**. Focused набор
NEWS admission/poll/prepare: **57 passed, 2 skipped**. Пропуски требуют отдельной
PostgreSQL/service fixture или symlink-возможностей Windows; предупреждение —
существующий Starlette/httpx deprecation. Текущие hashes NEWS poll worker/runner,
Compose и Dockerfile отражены в `docs/reuse-manifest.json`. Исправлена совместимость
выключенного admission с legacy test harness без ослабления обязательной проверки
identity при включённом режиме. Это только локальная проверка: Docker runtime,
PostgreSQL, модельный inference, VM113 и D12 soak не запускались. В production
режиме `required` новые NEWS collection/preparation пока fail-closed, поскольку
evaluator не принимает утверждённую runtime policy. Открытые A26/A25 gates этим
результатом не закрыты.

#### D11 admission receipt provenance and compatibility — 28 ноября 2026

После code review admission receipt ограничен точной парой state/reason и несёт
SHA-256 исходных байтов `policy.json` и `snapshot.json`, а также operation/profile/
instance. NEWS poll сохраняет его в неизменяемом state события исхода под текущим
`state_hash`; prepare claim записывает его в первое immutable claim event до
inference/ingestion. В legacy harness без режима receipt отсутствует; enabled mode
проверяет его scope и оба hash до тяжёлой работы. Фокусные NEWS storage/poll/prepare
регрессии: **80 passed, 8 skipped**; полный прогон ещё не повторён после review-fix.
Runtime и VM113 acceptance не заявляются.

#### D11 receipt hardening full local regression — 28 ноября 2026

После закрытия review findings полный локальный набор `profiles` + `deployment/e8`
на pinned 0.15.28 прошёл: **1052 passed, 33 skipped, 1 warning**. Ruff,
`py_compile`, NEWS Compose YAML, reuse-manifest JSON, хэши всех 16 новых/изменённых
D11 implementation entries и `git diff --check` прошли. Receipt с state `disabled`
не заносится в poll state; enabled decision до claim/lease проверяет точные hashes и
консистентную пару state/reason. Windows не разрешила symlink regression tests;
PostgreSQL skips требуют выделенных DSN. Docker daemon unavailable, поэтому runtime,
Compose/DB на VM113 и D12 soak не затрагивались. Реальных отправок не было.

#### D11 Trend Media generation admission — 28 ноября 2026

Image и video submit используют `check_storage_admission(new_generation)` после
read-only загрузки job и до durable submit claim, model verification и ComfyUI
вызова в обязательном Compose режиме `required`. При hard block job остаётся
`prepared`, claim и provider-вызов отсутствуют. Точный compatibility result
`STORAGE_ADMISSION_MODE_UNSET` не является admission receipt и блокирует submit.
Unit tests передают явную синтетическую receipt через stub; этот режим запрещён
для production.
При allowed/warning receipt передаётся в общий `claim_submission`, где scope
проверяется и полная bounded receipt записывается в immutable submit-claim event.
Every allowed/warning claim serializes через per-instance PostgreSQL transaction
advisory lock under explicitly set `READ COMMITTED`, so the post-lock query gets a
fresh statement snapshot even when the connection role's default differs. Только
warning перед CAS сверяет активные job states; если есть другой `submitting`,
`submit_unknown`, `submitted` или `running`, новый job остаётся `prepared` с
`STORAGE_ADMISSION_WARNING_CONCURRENCY_LIMIT`. Lock и claim выполняются в одной
транзакции, поэтому параллельный submit не проходит между проверкой и фиксацией.
Unknown reconciliation, polling и QA существующих работ продолжают работать без
новой admission-квитанции. Оба Compose worker используют `required`, точный policy
SHA pin, две раздельные trusted public-key secrets и read-only per-instance mount;
Dockerfile включает runtime adapter/evaluator. На exact pinned 0.15.28 media
image/video/store focused tests: **64 passed, 1 skipped**; полный
`profiles + deployment/e8` regression: **1075 passed, 33 skipped, 1 warning**.
Ruff прошёл для изменённых Python-файлов.
Полный профильный Ruff также запускался, но выявил шесть прежних замечаний в
неизменённых recipe-файлах. Первичный запуск через корневой venv
0.15.18 не считается результатом; exact venv повтор подтвердил тесты. Это локальные
synthetic tests, не Docker/PostgreSQL/VM113 acceptance. D12 окно не затронуто;
runtime policy не утверждена, остальные профили всё ещё требуют admission wiring.

#### D11 Recipe claim admission — 28 ноября 2026

Для Recipe подключён общий runtime storage adapter на authoritative S04
`jobs.claim` границе. Только новая работа проверяется после выбора accepted job,
до INSERT `claim_request`, перехода `accepted → activating` и вызова S03
`bind_claim`. Hard block откатывает транзакцию без claim, event или внешнего
вызова; задание остаётся accepted. Runtime Compose задаёт `required`, точный
policy SHA pin, scope `EDITORIAL_INSTANCE_ID`, read-only policy/snapshot mount и
две отдельные доверенные public-key secrets. Private signing keys не передаются
S04.

Bounded admission receipt записывается в `claim_request.admission_receipt` в той
же транзакции, а повтор прежнего `(worker, request_id)` использует прежнюю запись
и не запускает новый capacity check. Migration добавляет nullable JSONB поле
идемпотентно, сохраняя историю. При `warning` instance advisory lock и явный
`READ COMMITTED` сериализуют reservation; новый claim запрещён, пока существует
любой активный Recipe job (`activating/running/finishing`). Claims с допуском
`allowed` сохраняют обычную конкуренцию. Все старые claim/read/recovery пути
доступны без нового admission. Локальные synthetic unit tests проверяют blocked,
warning-limit и replay. PostgreSQL migration/integration, Compose runtime и VM113
не проверялись; D12 окно не затронуто, runtime policy не подписана, Finance
runtime admission/DB migration не приняты.

#### D11 Finance historical batch admission — 28 ноября 2026

`finance_ingest_runner` проверяет batch digest и instance, под блокировкой ищет
точный уже committed batch, и только для нового импорта проверяет D11
`new_collection` до вставки фактов. Unset/disabled, blocked и malformed receipt
останавливают запись. В одной READ COMMITTED транзакции сохраняются facts и
неизменяемая строка `editorial_finance.ingest_batches` с batch SHA, bounded
admission receipt, количеством фактов и результатами. Точный replay возвращает
закреплённый результат/receipt без новой оценки или повторной записи фактов.

Schema v4 расширяет RLS и immutability на batch ledger, включая reader/writer ACL.
`initialize` принимает только точный известный v3 DDL hash для аддитивной миграции
к v4; неизвестные и v1/v2 схемы остаются без изменений и требуют отдельного плана.
Тесты на изолированных fake/синтетических транзакциях проверяют block/unset,
receipt, replay, потерю ACK и v3→v4 migration; Finance subset — **35 passed,
1 skipped**; полный pinned profiles + E8 набор — **1087 passed, 33 skipped,
1 warning**. Реальный disposable PostgreSQL не настроен,
поэтому миграция и ACL/RLS runtime не подтверждены. Docker/VM113 не запускались;
D12 окно не затронуто, политика не утверждена, реальные котировки и публикации
не использовались.

#### D11 S03 durable new-send admission — 28 ноября 2026

`storage_governance` now returns `allowed`/`allowed_with_warning` for `new_send`
when measured storage is within policy and `durable_attempt_journal` is ready;
the existing hard capacity/service blockers still deny it. The shared adapter
accepts `new_send`. S03 performs this check itself only for a prepared
`publish_send` step (`max_send` or `telegram_send`) in `state.use_effect`, after
permit, role, active binding and fence validation and before the atomic transition
to `consumed`. It uses required pinned runtime policy/snapshot inputs and separate
trusted policy-authority/observer public keys. S23 cannot supply or forge the
receipt. The exact bounded allowed/warning receipt is included in the immutable
C03 consume event request/hash before S23 invokes the native transport. A blocked
decision leaves the effect prepared, records no consumed attempt, and propagates a
known policy 429 through S23/S22 without native callback or retry. A replay of a
consumed effect, unknown reconciliation, read or inspection does not re-evaluate
admission. No database schema change is needed because `s03.effect_event.request`
is already immutable JSONB. The S03 image copies the pinned 0.15.28 storage
evaluator modules; Compose supplies read-only instance-scoped signed inputs.
Focused local synthetic regression: **96 passed, 2 skipped, 1 existing warning**
across S03, S22/S23, storage adapter and governance. Ruff and `py_compile` passed;
the Compose YAML contract test and a synthetic `docker compose config --quiet` render passed; no containers were started. Docker image build, PostgreSQL and VM113 runtime acceptance remain open;
no runtime policy is approved and D12 remains untouched.

##### D11 S03 regression expansion — 28 ноября 2026

После commit `19e6eac` fake-C03 регрессия дополнительно проверяет точную receipt
для MAX и Telegram, отсутствие `new_send` gate у `model_call`, блокировку до
consume и отсутствие повторной оценки уже consumed effect. Focused набор: **99
passed, 2 skipped, 1 warning**. Полный `profiles + deployment/e8` набор на закреплённом
venv 0.15.28: **1097 passed, 33 skipped, 1 existing warning**. Пропуски относятся
к отсутствующим disposable PostgreSQL/service fixtures и Windows symlink support.
Это локальная синтетическая регрессия: PostgreSQL, Docker image, VM113 и реальные
отправки не запускались.

##### D11 S03 reason-specific recovery — 28 ноября 2026

S03 keeps the exact bounded `STORAGE_ADMISSION_*` denial code and returns a known
429 before consuming the prepared effect. Only the explicit transient allowlist
(sample stale, hard floor, class budget exceeded, critical service unavailable)
uses `policy/wait`. Configuration, signature, scope, missing coverage, unsafe or
invalid metrics, generic and unknown causes use `dependency/operator`; unknown codes
default to operator. S23/S22 preserve code/category/recovery and never call or retry
the native transport for these rejections. Focused suite: **102 passed, 2 skipped**;
full `profiles + deployment/e8`: **1100 passed, 33 skipped, 1 warning** on exact
0.15.28. No PostgreSQL, image build or VM113 runtime was run.

#### recipes-v1 1.3.2: D11 storage admission — 28 ноября 2026

Активная branch-only редакция контрактов теперь 1.3.2. `state.use_effect` явно
описывает серверную проверку `new_send` для `publish_send` (`max_send`/
`telegram_send`) до durable consume и reason-coded `ErrorBody` 429 без consume при
отказе. 429 в OpenAPI теперь означает rate limit или известный policy gate до
потребления эффекта. Запрос, успешный response schema и major header не изменялись.
Точная прежняя редакция 1.3.1 сохранена в `contracts/recipes-v1.3.1/`: 75 исходных
файлов сверены с Git blobs, а архив дополнен одним `.gitattributes` с метаданными
заморозки импорта; SHA/source digest и artifact pins 1.3.2
обновлены в S03/S06/S22/S23 clients. `check_package.py --write` и check прошли;
прикладной pinned 0.15.28 focused suite — **66 passed, 1 existing warning**.

### Локальная регрессия NEWS/E2 и security-граница E3 — 29 ноября 2026

На закреплённом venv/source snapshot 0.15.28 NEWS source-level набор завершился
**226 passed, 7 skipped**; все skips требуют disposable PostgreSQL DSN.
Полный E2 source-level набор завершился **80 passed, 3 skipped, 1 existing
Starlette warning** после штатной загрузки fixture modules из exact 0.15.28
snapshot. Docker и VM113 для этих локальных прогонов не запускались.

Postiz 2.25.1 остаётся только синтетическим test pin: builder fail-closed без
явного test-only flag, literal loopback и `-test-only` tag; это не runtime
deployment guard и не защищает от ручного retag/direct Compose. Production image
должен быть закреплён immutable release manifest после security-fixed upstream
pin и полной повторной E3 acceptance. VM113 D12 soak всё ещё активен; следующий
runtime шаг отложен до его штатного завершения.
Это контрактное/локальное evidence: нет PostgreSQL, Docker image, VM113 runtime,
утверждённой production policy или реальных отправок.

### E3 security-updated Postiz candidate — 29 ноября 2026

После security review активный source/build pin переведён на официальный Postiz
2.26.0 для `linux/amd64`: GHCR digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`,
source commit `132859f32d854830ce44b509da87409c3ec10a77`. Source manifest закрепляет
12 upstream файлов, включая `isDashboardCallable` allowlist route; builder
проверяет наличие guard до динамического вызова метода и остаётся
`production_eligible=false`. GitHub release помечает commit как verified; локальный
git keyring не смог независимо проверить подпись (статус `E`).

На отдельной source fixture точные `patch-image` и editorial overlay применились:
11 UI/API файлов прошли TypeScript 5.5.4 transpilation; Postiz dashboard method
allowlist и self-hosted fonts сохранены; profiles UI появился. Builder tests:
**25 passed**; `--check --source-root data/postiz-v2.26.0-source` подтвердил HEAD и
pins. Docker image не собирался, VM113 не менялась. Release v2.26.0 также меняет
Prisma indexes и добавляет Temporal workflow; эти изменения требуют runtime и
schema-migration review до полного E3 acceptance. Старые E3 receipts 2.25.1 остаются
историческими; новый кандидат пока не принят.

Уточнение 29 ноября 2026: test-only builder также требует `--source-root` для
каждой сборки; отсутствие аргумента отвергается до Docker. Проверка подтверждает
точный upstream HEAD и все закреплённые исходники, включая route allowlist.
Это усиливает provenance сборки, но не превращает builder в runtime deployment
guard и не снимает ограничение `production_eligible=false`.

Проверка upstream diff 2.25.1→2.26.0 также установила: `schema.prisma` добавляет
`User.timezoneName` и пять индексов, но release diff не содержит отдельной
Prisma migration. Новый UI обновляет timezone через это поле. Пока нет проверенной
additive migration для существующей БД и проверки на disposable-копии, общий образ
не проходит E3 acceptance; запуск не должен автоматически применять `db push`.
`encryptTokensWorkflow` лишь экспортирован для ручного запуска в Temporal; его
миграцию токенов не запускать в рамках обычного E3 старта.

Подготовлен SQL-пакет `deployment/postiz-max/migrations/2.26.0/`: команда Prisma
6.5.0 `migrate diff` подтвердила, что он описывает в точности nullable `TEXT` и
пять индексных определений из закреплённых схем. Индексы создаются `CONCURRENTLY`
и migration file нельзя оборачивать в транзакцию. Apply, verify, повтор, сохранение
синтетических строк, а также неверные колонка/индекс прошли на ephemeral PGlite
0.6.1 / PostgreSQL-WASM 19.0; это не заменяет native PostgreSQL/VM113 acceptance.
Verify script проверяет canonical B-tree key clause, отсутствие `INCLUDE`,
состояние valid/ready и nullable text column. Ошибка concurrent build требует осмотра
каталога до повтора, так как `IF NOT EXISTS` само по себе не удаляет invalid index.

### E3 Postiz v2.26.0 receipt-bound package — 29 ноября 2026

Подготовлен transfer bundle из точного проекта HEAD `5acc572` и Postiz source
commit `132859f32d854830ce44b509da87409c3ec10a77` в ignored
`data/check-runs/postiz-e3-v2.26.0-vm113/`. Архив 25,127,504 байта имеет SHA-256
`e1a641cba1d3e5b736c24657a117ba8f40c216ee3c13264e1b56088bd2993c83`; `READY`
фиксирует SHA receipt `5b94f58b72cdf160c2f627e87f5076ae8151e9c6ed2d188da26531360aefd28a`.
Проверены receipt, архив, безопасная структура tar и все 26 adapter hashes. Пакет
распакован в отдельную ignored папку; bundled `--check` подтвердил 12 upstream,
2 editor и 7 adapter source pins. Package tests: 4 passed; Postiz production-build
contract tests: 26 passed. Вывод `image_built=false`, `runtime_verified=false`,
`production_eligible=false` сохранён. VM113 transfer/build, Docker и browser
acceptance ждут окончания D12; сервисы и отправки не запускались.

### E3 local Postiz adapter and BFF regression — 29 ноября 2026

Точный локальный прогон кандидата Postiz 2.26.0 прошёл **148/148** в
`test-production-build.cjs`, `test-production-startup.cjs` и
`test-editorial-contract.cjs`. Широкий root-level glob был отвергнут как E3 evidence:
он также выбирает отдельные старые CAS/provider/schedule image fixtures, привязанные
к предыдущим локальным поколениям. Они не входят в production bundle 2.26.0 и не
учитываются. Образ не собирался и не запускался; VM113 UI, native PostgreSQL и
runtime acceptance остаются открытыми.

### E2 exact 0.15.28 local recovery fixture collection — 29 ноября 2026

Локальный focused suite `test_docker_quarantine.py`,
`test_docker_recovery_daemon_full.py`, portable recovery boot/daemon/API proxy и
llama verifier собран с pinned `data/platform-e0/build-source-20261125` в
`PYTHONPATH` и штатным plugin `-p conftest`. Wheel/source runtime подтвердил
версию 0.15.28; два тестовых fixture-модуля побайтно совпадают с extracted
0.15.28 snapshot. Результат: **33 passed, 3 skipped**, все skips — DB-bound
сценарии без `TEST_DATABASE_URL`. Это локальная проверка и исправляет только
контекст сбора фикстур; Docker lifecycle, PostgreSQL recovery и VM113 runtime
этим прогоном не подтверждены.

### D12 capacity JSONL verifier — 29 ноября 2026

Добавлен `deployment/e8/summarize_capacity_window.py`, который проверяет точные
sample count/sequence, UTC timestamp span, непрерывность одной guest boot/device,
проверяет сохранённые derived counters повторным расчётом и выдаёт summary с
unkeyed input SHA-256, caller-supplied threshold values и RAM/disk/inode minima,
CPU p95/peak, swap и I/O peaks. Хеш не является подписью, пороги не аутентифицируются.
Resource gate
может пройти только при полном наборе явно переданных RAM/free-bytes/inode floors
и minimum guest-uptime-to-wall-time ratio из утверждённой policy; сравнение
суммарного monotonic uptime с UTC span предотвращает положительный результат при
приостановленном guest clock. Пороги не берутся из текущего D12 замера. Summary
не принимает D12 и всегда
сохраняет `full_d12_acceptance=false`/`full_stack_workload_proof=false`. Synthetic
регрессия на exact 0.15.28: 14 verifier tests passed; capacity observer + verifier:
25 passed; общий `profiles + E8`: **1,132 passed, 33 skipped, 1 warning**; Ruff
passed. Live 72h journal, thresholds, PVE/app
watchdog correlation and mixed-workload acceptance остаются отдельными gates.

Минимальная длительность относится к UTC wall-time span наблюдателя. Guest uptime
остаётся обязательным монотонным источником для проверки интервалов и расчёта
скоростей, но небольшой clock-rate drift гостя не сокращает непрерывное wall-time
окно. В регрессии E8 это закреплено отдельным тестом.

#### E8 verifier clock-drift follow-up — 29 ноября 2026

Проверка добавленного regression прошла на exact 0.15.28; весь `profiles + E8`
набор после изменения: **1,142 passed, 33 skipped, 1 warning**. Copy текущего
D12 журнала на 862 sample прошёл structural/window checks с wall-time
103,321.572 s и guest uptime 103,314.035 s. Порог ресурсов не задан, поэтому
результат `not_assessed`; D12 и mixed-workload acceptance не закрыты.

После добавления отрицательной проверки минимального wall-time полный local
`profiles + E8` набор exact 0.15.28: **1,143 passed, 33 skipped, 1 warning**;
модуль capacity verifier — **16 passed**.

#### E8 guest uptime correlation gate — 29 ноября 2026

Capacity pass дополнительно требует caller-supplied
`minimum_guest_elapsed_fraction`; оператор должен сверить значение с подписанной
актуальной policy. CLI не аутентифицирует threshold. Без него результат остаётся
`not_assessed`; это
блокирует ложный pass, когда UTC окно набрано при остановленном guest clock.
Синтетические tests проверяют низкий ratio как fail и отсутствие ratio как
not_assessed; небольшой ratio drift проходит только относительно caller-supplied
test threshold, который не является production policy. Повторный exact 0.15.28
прогон: capacity verifier **20 passed**, полный `profiles + E8`: **1,147 passed,
33 skipped, 1 warning**. Snapshot журнала на 868 sample имел ratio `0.999927065`;
без policy thresholds gate `not_assessed`, `full_d12_acceptance=false`.

Повторяемая локальная команда — `multifunctional-platform/scripts/check-e2-local.ps1`.
Она проверяет wheel SHA-256 и полное равенство 205 файлов установленного
0.15.28 package source, pins двух тестовых fixtures, очищает DSN/Docker-control
environment только в процессе запуска и исполняет `deployment/e2` с явным
`-p conftest`. Текущий результат: 80 passed, 3 skipped, 1 warning; тест с
фиктивными переменными подтвердил восстановление вызывающего environment. Это
локальный regression, не DB/Docker runtime acceptance.


#### D10 recipe role journals — 29 ноября 2026

В recipe role inventory отражены локальные SQLite-таблицы `claim` и `heartbeat` в `worker.sqlite` (S02/S09/S10) и `sent` в `relay.sqlite` (S02), выведенные из кода версии 0.15.28 и сопоставленные с отдельными Compose journal volumes. Пути хоста и фактические имена Compose volumes не установлены; это декларация локального кода, а не runtime-инвентаризация или основание очистки.


#### D10 recipe model journals and planning gap — 29 ноября 2026

В той же инвентаризации учтены таблицы `operation` S14 (`madlad.sqlite`), `op` S12 (`gateway.sqlite`) и `native` S13/S15 (`session.sqlite`/`provider.sqlite`) по фабрикам `recipe_model_server.py` и закреплённым journal volumes. SQLite `claims` планировщика S19/S20 остаётся отдельным production-blocking пробелом: код принимает произвольный CLI путь, а Compose mount для него не найден.

#### D10 planner journal declaration — 29 ноября 2026

Таблица SQLite `claims` S19/S20 теперь перечислена с `scope=unresolved`: имя подтверждено кодом, но физическое размещение остаётся неизвестным. Отдельный production-blocking inventory gap сохраняется до добавления и проверки штатного устойчивого тома.

D10 inventory schema revision is now 2, reflecting the appended source declarations; partial/synthetic-only semantics are unchanged.

#### D10 S19/S20 Compose journal follow-up — 29 ноября 2026

Добавлен profiles/compose.recipe-planning.yaml: одноразовые S19/S20 job containers используют готовый recipe-role image 0.15.28, раздельные secrets и отдельные named volumes с уникальным RECIPE_INSTANCE_ID; образ включает
`recipe_planning_worker.py`. Compose path declaration теперь известна, но фактическое имя/устройство тома на production instance, backup/restore связь и runtime bytes/inodes не проверены. D10 остаётся блокирующим до runtime инвентаризации.

#### D10 registry revision 3 — 29 ноября 2026

Revision увеличена до 3 вместе с фиксацией S19/S20 Compose locations; предшествующие revision 2 snapshots остаются историческими. Runtime validation не подразумевается.

#### D10 S19/S20 registry-to-Compose source contract — 29 ноября 2026

Synthetic test теперь разбирает настоящий YAML `compose.recipe-planning.yaml` и
сверяет точную связь `recipe-reserve-worker/S19 → s19_planning_journal` и
`recipe-planner/S20 → s20_planning_journal`, CLI claim path,
`/var/lib/recipe-role`, per-instance top-level volume name и обе записи
`recipes.role-evidence` в synthetic data registry. Перестановка/shared/host-bind/
extra mount/external volume, duplicate class/location и reference/scope drift
отклоняются. Existing E5 test
обновлён под единственную разрешённую host wrapper с `--no-deps`; test-only PyYAML
закреплён в dev dependencies на 6.0.3. Exact 0.15.28 `profiles + E8`: 1,170 passed,
33 skipped, 1 Starlette/httpx warning. Это source-level contract evidence, не runtime
volume identity/path/backup/restore или D12 acceptance; фактические объём и inode
остаётся измерить на отдельной проверочной копии после окна D12.


#### E5 S19/S20 network isolation acceptance — 29 ноября 2026

The planning overlay and recipe role stack derive the external network name from the exact instance ID. Host-side `ensure_recipe_recept_network.py` creates only a labeled internal bridge if missing, refuses wrong driver/instance/purpose/isolation, and before planning checks the common RECEPT_NETWORK plus unique healthy, instance-labeled Compose aliases for state-store, artifact-store and job-api. The worker has no Docker socket. Registry claims is source-level per_instance across two named role volumes; actual host/device identity, byte/inode use and backup/restore are still runtime gaps. These are local contracts only until post-soak VM113 acceptance.

#### Pinned full regression after planner network hardening — 29 ноября 2026

Закреплённый `data/platform-e0/venv-0.15.28` подтвердил metadata и module version
`0.15.28`. Полный synthetic набор `profiles` + `deployment/e8`: **1135 passed,
33 skipped, 1 Starlette/httpx deprecation warning**. Пропуски требуют выделенных
PostgreSQL/service fixtures или Windows symlink support. Отдельная NEWS RU subset
дала 229 passed и 7 DB-fixture skips. Это локальные проверки: на машине нет Docker
daemon и PostgreSQL; тесты не принимались за Compose runtime, DB integration,
inference на VM113, внешний мониторинг или D12 workload acceptance. Активное 72h
D12 наблюдение продолжено без изменений.

#### E1 NEWS RU receipt durability follow-up — 29 ноября 2026

The NEWS RU prepare worker appends each native language-check receipt to the
durable claim journal immediately after that model response is validated, before
the next model call and before `core.ingest`. Schema v7 adds the `language_check`
event while preserving exact v6 migration verification. Repeating an identical
receipt is idempotent; a conflicting receipt or a claim outside `claimed` fails
closed. Recovery after a later ingestion interruption retains receipts and marks
the unresolved claim without repeating inference. Exact 0.15.28 local regression:
1139 passed, 33 skipped, one existing deprecation warning. PostgreSQL migration
runtime, Docker and VM113 acceptance remain pending; this is not evidence of live
NEWS delivery.

#### E1 NEWS RU claim journal read grant correction — 29 ноября 2026

Independent review found that receipt idempotency reads the immutable event row,
but the runtime role was granted event INSERT only. The role now has SELECT on
`prepare_claim_events` in the same isolated per-instance NEWS database, and the
privilege audit explicitly permits only SELECT at table level while preserving
column-scoped INSERT and denying UPDATE/DELETE. Exact 0.15.28 unit/contract checks
passed; native PostgreSQL grant and record/replay acceptance remains pending.

#### E3 Postiz 2.26.0 disposable migration runner — 29 ноября 2026

Добавлен receipt-bound runner additive SQL для disposable E3-копии: он сверяет
transfer marker/hash, extracted bundle manifest, upstream 2.26.0 source/image pin,
adapter hashes и pins миграции/verifier/receipt schemas. До DDL проверяет имя БД
`_test`/`_fixture`, PostgreSQL 14+, schema `public`, целевые таблицы/колонки,
конфликт `timezoneName`, exact server address/port/database OID из target identity
и точные уже существующие индексы. Операторский identity связывает target с SHA-256
отдельного provisioning/restore receipt; это проверяемая привязка цели, но не
криптографическая проверка восстановления. Provisioning receipt передаётся runner
отдельным файлом и сверяется с SHA-256 в target identity; результат явно содержит
`operator_attested_only=true` и
`disposable_target_cryptographically_verified=false`. SQL хешируется и выполняется
из тех же байтов, прочитанных через открытый файловый дескриптор; autocommit обеспечивает
допустимость `CREATE INDEX CONCURRENTLY`; затем запускается catalog read-back. Результат — redacted receipt с
`production_eligible=false`. Локальные контракты не заменяют native PostgreSQL,
backup/restore или E3 UI/runtime acceptance.

#### E3 native PostgreSQL runner follow-up — 29 ноября 2026

Receipt-bound пакет для проекта HEAD `a20e33c99f4886680022a17093865de87d59f559`
содержит 29 adapter-файлов; archive SHA-256
`e72416962d48ab3893c8f5ca0a405ffbbaad84c1bf2f681b27b9adfd8598420d`, READY/receipt
SHA-256 `4df76e0905c229c304caf0c1638a32ece271e4640f732c3c516b1ad4fd16c6e3`.
Psycopg 3 runner применил миграцию на отдельном локальном PostgreSQL 17.6 к
синтетическим минимальным таблицам; read-back подтвердил `timezoneName` и все
пять valid/ready индексов, marker row сохранился. Затем свежий packaged runner
дважды повторил миграцию: каждый запуск увидел пять точных существующих индексов
и завершился `verified`. Это native PostgreSQL evidence для синтетической схемы,
не проверка восстановленной копии базы Postiz. Изолированный кластер остановлен;
Docker, VM113, browser acceptance и production eligibility остаются открытыми.

#### E3 current receipt semantics — 29 ноября 2026

Bundle project HEAD `fbeb6430a51b857a5827e797c20e6504a186089f`, archive SHA-256
`01e8dd2ca0459c580da33f4ee7f31452c2de4ae354ba5badfab345ff7fe3d5a4` и READY/receipt
SHA-256 `1494bbf825c4f23dc79de34d808c41647e211eacb2b15ac08ae55854a6b467da`.
Runner требует provisioning receipt вместе с operator target identity, сверяет
SHA-256 фактического файла и live database/address/port/OID. На синтетическом
PostgreSQL 17.6 два packaged re-run подтвердили пять точных индексов и сохранённую
строку. Квитанция явно фиксирует operator attestation, отсутствие криптографического
подтверждения disposable-среды и `production_eligible=false`. Это не verified
restore receipt, Postiz runtime или VM113 acceptance.

#### E3 full-schema synthetic dump/restore migration rehearsal — 29 November 2026

Using the receipt-bound 2.26.0 bundle for project HEAD
`27d0da3249faed6eb60e97c93bfb65be9e4b1b26`, the exact pinned Prisma 2.26.0
schema was copied into ignored test data and only its six forward-addition
declarations (nullable `User.timezoneName` and five indexes) were removed to form
a synthetic baseline. Prisma 6.5.0 created 88 tables on an isolated PostgreSQL
17.6 loopback cluster. A synthetic marker row was dumped (220,280 bytes,
SHA-256 `19dc21bd3fe087c39e15945ed90e4f8b2e60ebb59ea61623eff43e80337a8e1f`) and
restored into a new empty disposable database. The exact packaged migration runner
applied and then repeated its additive migration: first receipt saw zero pins,
repeat saw all five exact pins. Both receipts passed the pinned receipt schema;
read-back found 88 tables, the preserved row, nullable TEXT and five valid/ready
indexes.

Negative controls rejected an OID mismatch, a corrupted READY digest and a
pre-existing wrong index definition; read-back confirmed protected state was
unchanged and left the malformed index intact for inspection. A setup DSN carrying
Prisma's `?schema=public` was rejected by Psycopg before connection; read-back
proved no DDL occurred, and the runner passed after switching to a libpq-compatible
DSN. The local cluster was stopped and six pre-existing project Postgres processes
remained. This is a source-derived synthetic dump/restore rehearsal only: its
operator-attested identity is not cryptographic proof of a production backup or
independent restore. Docker build, VM113, browser acceptance and production
eligibility remain open.
#### E8 storage policy schema ratio requirement — 29 ноября 2026

`storage-policy-v2.measurement_evidence` требует `minimum_guest_elapsed_fraction`
и в JSON Schema, и в runtime validator. Отсутствующее значение не проходит схему;
не конечные числа, boolean, строка, значение `<= 0` или `> 1` отклоняются при runtime
admission. Это связывает условие capacity summary с подписанным evidence envelope,
но не аутентифицирует threshold, переданный CLI: он должен быть сверен с этой
утверждённой policy. Exact Python 0.15.28: focused storage governance + E8 verifier
42 passed; полный `profiles + deployment/e8` — 1,154 passed, 33 skipped, 1 warning;
Ruff, `py_compile`, `git diff --check` прошли. Результат локальный; D12 runtime,
production thresholds, PostgreSQL/Docker/VM113 и полный acceptance остаются открыты.
#### E8 ratio validation regression follow-up — 29 ноября 2026

Дополнительно проверены: отсутствие `minimum_guest_elapsed_fraction` именно в
runtime validator, JSON Schema для нуля, значения выше 1, boolean и строки,
равенство фактического guest/wall ratio настроенному минимуму и CLI с полными
resource floors без ratio. Exact Python 0.15.28: focused storage/capacity 49 passed;
полный `profiles + deployment/e8` — 1,161 passed, 33 skipped, 1 warning. DB и
service skips означают, что этот набор остаётся локальной регрессией, а не Docker,
PostgreSQL, VM113 или D12 runtime acceptance.
#### E5 guarded S19/S20 launch wrapper — 29 ноября 2026

Добавлена host-side `run_recipe_planning_job.py` как единственная поддерживаемая
точка запуска одноразовых S19/S20 задач. До работы Docker она проверяет effective
Compose config, соответствие instance ID проекту и external network, точный role
image `0.15.28`, build argument `EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28`
и сверяет разрешившийся локальный image ID с закреплённым
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971` через
read-only `docker image inspect`; также проверяются закреплённая роль/command,
hardening параметры и отсутствие опубликованных портов. На Windows wrapper
проверяет ACL приватного env/secret файла и допускает доступ только владельцу,
SYSTEM и локальным администраторам. Затем выполняет штатный network
preflight, проверяющий internal bridge и единственные healthy service aliases
`state-store`, `artifact-store`, `job-api`; после успеха разрешён только один
выбранный `docker compose run --build --rm --no-deps`. Wrapper не сбрасывает journal,
не создаёт request ID и не повторяет job. Local E5 contract suite exact 0.15.28:
21 passed; Ruff/py_compile passed. Это не Docker/VM113 acceptance; API peers,
worker и persistent volumes на гостевой системе ещё требуют read-back после D12.
#### E5 launcher source and role isolation pins — 29 ноября 2026

После code review S19/S20 wrapper закрепляет SHA-256 normalized Compose overlay и
role Dockerfile, точные build context и Dockerfile, `network=none`, обе exact role
commands без entrypoint, per-instance named journal mount и собственный token secret
каждой роли. Разрешены только read-only/non-root job containers с `cap_drop=ALL` и
`no-new-privileges`; published/extra mounts, privileged, network_mode и cap additions
блокируются. Config, network/API preflight и один `--no-deps` job выполняются строго
последовательно; отказ/timeout не запускает следующий шаг и не создаёт повторную
попытку. Exact 0.15.28 E5 tests: 41 passed; Ruff/py_compile прошли. Это synthetic
host-side contract evidence, не Docker/VM113 acceptance.

#### E5 base-image reference and Windows ACL follow-up — 29 ноября 2026

Compose передаёт в `EDITORIAL_BASE` закреплённый tag
`max-postiz-editorial-e1:0.15.28`; read-only `docker image inspect` разрешает его
до network preflight и сверяет результат с approved ID
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.
Windows runner fail-closed проверяет ACL env/secret files и всех родительских
каталогов до корня тома: владельцами могут быть текущий пользователь, SYSTEM или
Administrators; неразрешённым principal запрещены write/create/delete/ACL rights.
Владелец самого файла должен иметь Full Control. Exact 0.15.28 E5 suite: 62 passed,
1 skipped; Ruff, py_compile и diff check passed. Synthetic SID/PowerShell tests do not
prove ACL state of an actual operator credential; текущая ACL папки проекта требует
отдельного read-back и может быть отклонена. Docker/VM113 acceptance remains open.
#### E5 S19/S20 claim binding and crash replay — 29 ноября 2026

Перед любым `assets.pin` planning worker сверяет полный `CoreActiveClaim` и
task payload с закреплёнными schemas, повторно вычисляет канонический task
`input_hash`, затем связывает task type, recipe resource, job, operation,
input hash, worker identity и queue epoch между envelope/grant/proof. Любая
ошибка останавливает задачу до закрепления активов или записи состояния.
Ответ `activating` не даёт права продолжить: worker повторяет `jobs.claim` с
тем же `request_id` и параметрами, максимум 120 раз; незавершённый handshake
завершается ошибкой без pins/write/complete. Synthetic regressions проверяют
потерю ответа после частичного pin и повтор после unknown command; серверный
fake моделирует idempotency по `(role, worker, request_id)`. Exact Python
0.15.28: 33 focused worker tests passed; весь `profiles + E8`: 1,203 passed,
33 skipped, 1 existing warning; Ruff/py_compile прошли. Это локальные тесты,
не Docker/PostgreSQL/VM113 acceptance. На VM113 повторить после D12 окна.
#### E5 проверка нормализованной модели Compose — 29 ноября 2026

Помимо synthetic dictionary tests валидатор прогоняется по фактическому выводу
`docker compose config --format json` и передаёт его для проверки обеих S19/S20
ролей. Compose v5.5.1 обнаружил верхнеуровневый `x-planner` YAML anchor и
instance-scoped `name` у file secrets; валидатор принимает только точный anchor
из закреплённого overlay и точное имя секрета `<instance>_<role-token>`, сохраняя
fail-closed отказ для прочих полей. Проверка не использует daemon, build, run или
публикацию. Exact Python 0.15.28 E5 launcher + Compose tests: 57 passed,
1 Windows private-mode skip; Ruff passed. Для redacted normalized model записан
SHA-256 `fdd2eb01f7fde308fcdde6242922a47ebf385c034ed47de2aa20ca64358385cb`.
Это доказывает синтаксическую модель Compose данной версии, но не
images/runtime volumes/VM acceptance.

#### E3 Postiz 2.26.0 bundle rebuilt from current D12 worktree — 29 November 2026

Prepared the ignored VM113 build input from current project HEAD
`cf203f301f311f0756d0955ef15a69edd4b33b8e`; the pinned Postiz source is
`132859f32d854830ce44b509da87409c3ec10a77` and amd64 image digest is
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
Archive SHA-256 is
`92afcafb8e87954be75d55de6398adcd7bbda06f9168982cb464cb1d47d7ae47` (25,134,408
bytes); READY binds receipt SHA-256
`ac97f95c88204bdb062a565f7e44cfafef4024813ed572634702d5326433ee63`. Independent
verification matched the archive, receipt, READY marker, package manifest and all
29 adapter-file hashes. The packaged builder `--check` verified 12 upstream,
2 editor and 7 adapter pins. The exact 0.15.28 NEWS RU/gateway regression passed
112 tests; storage/retention/capacity passed 150 with 2 Windows symlink skips; E3
package and instance-root tests passed 8. One existing Starlette/httpx deprecation
warning occurred. This is local package and synthetic-test evidence only: no
Docker build, VM transfer, native migration or runtime acceptance occurred. The
bundle remains `runtime_eligible=false`; VM113 work must wait for the active D12
window to finish.


#### E3 Postiz 2.26.0 candidate tests on receipt branch — 29 November 2026

On branch `codex/multifunctional-platform-e3-receipt`, the pinned Postiz 2.26.0
source contract suites passed **148/148** under Node.js v26.7.0: production build
guards, production startup guards, and editorial UI/API contracts. The UI suite
used TypeScript 5.5.4, React/react-dom 19.2.4 and `@types/react` 19.1.8 via
`EDITORIAL_TOOLING`. The run made no Docker or database calls. It does not prove
image construction, migration on a restored database, VM113 browser/runtime, or
production eligibility.

#### E3 exact-file candidate count reconciliation — 29 ноября 2026

On tracked HEAD `43ae787`, a fresh rerun of the same three scoped Node suites with
the documented ignored tooling pins produced 26 production-build, 11 startup and
109 editorial-contract passes: **146 passed, 0 failed**. The earlier recorded 148
was not reproduced on this checkout and remains historical pending reconciliation;
do not use it as the current count. No Docker, database, VM or network service was
used, and no runtime acceptance is implied.

#### NEWS RU actual-text gate spoof regression — 29 ноября 2026

The database-free preview regression now includes an English title/body served
from a source whose static `language_hint` says `ru`. For `translation=none`, the
preview must derive its parser signal from the actual item and reject it with
`NEWS_RU_PARSER_LANGUAGE_UNCONFIRMED` before preparation. This protects against
RSS feeds that label every item with one feed-level language. The test uses the
production preview function and a synthetic cursor; it does not establish model,
PostgreSQL, Docker, Postiz or VM113 acceptance. On exact 0.15.28, the focused
preview file passed 5 tests, the combined NEWS RU subset passed 82, and the full
`profiles` + E8 suite passed 1,374 with 41 explicit fixture/symlink skips and one
existing Starlette/httpx deprecation warning.

#### E2 canonical local runner repaired for worktree isolation — 29 November 2026

The local E2 runner now uses the checkout-specific `.venv` rather than a shared
`data/` environment and loads `max_postiz_agent` from the pinned snapshot's `src`
while loading pytest fixtures from its `tests` directory. The runner verified the
approved wheel SHA, 0.15.28 metadata/import versions, all 205 wheel package files
byte-for-byte and both pinned recovery fixtures. Its full E2 suite completed
**80 passed, 3 skipped, 1 existing Starlette/httpx warning**. The three skipped
cases require an isolated disposable PostgreSQL/Docker recovery fixture. This is
local test evidence; Docker recovery, VM113 inference/runtime and external delivery
remain open.

#### E2 Windows PowerShell argument and failure-path regression — 29 November 2026

The exact-wheel verifier is written to a temporary UTF-8 `.py` file and invoked
with Python safe-path mode (`-P`). This avoids Windows PowerShell native-command
parsing that removed quotes from the prior multiline `python -c` argument and
prevents imports from being shadowed by files in shared temp. The verifier file is
removed in the runner's `finally` block. An isolated harness installs only the
pinned 0.15.28 wheel into a temporary venv, plants a decoy `zipfile.py`, stubs
pytest to exit 23, and corrupts only its disposable source fixture for a second
exit-1 verifier path. It confirms the runner uses that same temp root, clears
ambient Python path variables for the import probe, demonstrates the decoy is
imported without `-P` and that the standard-library module loads with `-P`, then checks all
sanitized variable classes, absent variables, exit propagation, pinned
`PYTHONPATH`, caller environment/location/temp-file restoration on both failure
paths. Harness passed; the
canonical E2 suite passed **80 tests, with 3 PostgreSQL/Docker-fixture skips and
1 existing warning**. This remains local Windows evidence; disposable service
recovery and VM113 runtime acceptance are still open.

#### E3 Postiz package refreshed after E2 runner fix — 29 November 2026

A new receipt-bound bundle was built from project commit
`27d0da3249faed6eb60e97c93bfb65be9e4b1b26`, using pinned Postiz 2.26.0 source
`132859f32d854830ce44b509da87409c3ec10a77` and image digest
`sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
The archive SHA-256 is
`23ba567ba8d2dc56abaa15cdad0117296e90aec89e9d0e3c6760a73c14aacf9a` (25,134,360
bytes); READY binds receipt SHA-256
`e1b96e0cc31eaed2a29d2767bc05c3d3ce80e70f23373f6c4252faa820724883`. Independent
read-back verified the receipt, archive, manifest and all 29 adapter hashes; the
packaged `--check` verified 12 upstream, 2 editor and 7 adapter pins. No Docker
build or VM operation was performed. Image/runtime flags remain false, D12 is
active, and E3 runtime/browser acceptance remains open.

#### E3 current Postiz 2.26.0 transfer input — 29 ноября 2026

Receipt-bound package пересобран для project HEAD `b87ccb74231dbd9edaab2a17bcc1632ac65373d7`
на базе pinned Postiz commit `132859f32d854830ce44b509da87409c3ec10a77` и image
digest `sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`.
Archive размером 25 133 212 байт имеет SHA-256
`cbff6e629a6085dc3713887073dcb4f0a82b6b73ab38fa9304ccc3e2b38db5a8`; READY связывает
receipt SHA `a8a1855f5d0c5172d362f346854e95020fb9e0bf0130940e2029b22b92cb78ad`.
Независимо сверены archive/READY/receipt и 29 adapter hashes; bundled `--check`
подтвердил 12 upstream, 2 editor, 7 adapter pins. Docker image не собран, VM113
не затрагивалась, runtime/browser acceptance открыта; `runtime_eligible=false`.

#### E1 NEWS poll lease revision evidence — 29 ноября 2026

NEWS schema v8 adds nullable `activation_revision` and `profile_revision` to the
immutable `source_poll_events` journal. New success, not-modified and failure
outcomes must persist the exact values from the control-plane lease in the same
transaction as the poll event. The explicit hash-guarded v7→v8 migration leaves
historical rows NULL without inference; reconciliation holds missing revision
evidence unknown, conflicts on a revision mismatch, and proposes lease finish only
for exact matches. This source-level change is covered by local synthetic
regressions. Disposable PostgreSQL upgrade/privilege checks, VM113 worker/read-back
acceptance and Docker runtime remain open; the D12 observation window is unchanged.

#### E3 receipt-bound Postiz 2.26.0 input after NEWS revision work — 29 Nov 2026

Snapshot from project commit `e69f97871bd549182592830cf40851fb56893ec9` is
retained under ignored `data/check-runs/postiz-e3-v2.26.0-vm113-e69f978/`.
Archive SHA-256 is
`76b210b11f0b7faba8a97876e8b0c485e8820e2b3a0165cf46f561fa87358416`
(25,133,764 bytes); READY binds receipt SHA-256
`07b3f653542bd7e818b5cbdbca176afa1a72c4ba705bcb220c7d09cbb59c81c9`.
Independent read-back verified 29 adapter hashes, safe archive members,
embedded manifest and packaged builder pins (12 upstream, 2 editor, 7 adapter).
`image_built=false`, `runtime_verified=false`, `runtime_eligible=false`;
no VM transfer, Docker build or database runtime occurred. Refresh this receipt
from the final tracked source state before post-D12 execution.
### E3 Postiz 2.26.0 direct startup contract — 29 ноября 2026

The pinned UI candidate starts nginx and runs the exact backend, orchestrator and
Next.js production entrypoints directly under `pm2-runtime`, avoiding package-
manager wrapper processes while retaining application restart supervision. A
read-only build guard verifies the shell/config hashes and checks each entrypoint
against `start` in the exact pinned 2.26.0 `package.json`. Startup remains forbidden
from applying Prisma migrations or schema pushes. The shell handles TERM/INT with
a bounded child shutdown and nginx quit. Local source suites pass; memory savings,
container boot, health/readiness, native DB/browser acceptance and VM113 behavior
remain unverified until the post-D12 disposable runtime check.
#### E3 direct-start Postiz 2.26.0 receipt — 29 ноября 2026

The direct-entrypoint candidate was packaged from tracked commit `b28c6efd` with
the exact Postiz 2.26.0 source commit and amd64 image pin. Archive SHA-256 is
`8bbefe13b0a0be3c820399d54e6f17294f9a50cab8393457339816b116a5c30e`, 25,135,224
bytes; READY binds receipt SHA-256
`83565f3ccaabc81bae5a8bd2ce2a272b8355c3f3f84638d9316f6420b1095b99`. Independent
read-back verified safe member paths, all 30 adapter hashes, manifest and packaged
builder pins (12 upstream, 2 editor, 7 adapter); builder reports
`startup_source_checked=true`, `image_built=false` and
`production_eligible=false`. This is transfer input only, not image build, VM113,
database or browser acceptance.

#### E2 OpenCode 2.4.2 candidate provenance — 29 ноября 2026

The 2.0.17 runtime remains the accepted pin. A separate 2.4.2 candidate pins
the verified Linux x64 baseline digest and 0.15.28 source wrapper. npm signatures
and Sigstore SLSA provenance passed offline `gh attestation verify` for the exact
repository, workflow, source ref/commit and GitHub-hosted runner. No image build
or runtime A/B has been accepted. Preserve legacy receipts and 2.0.17 wire
contracts; require native-client, tool-deny, egress/redirect, per-profile token,
lost-response unknown, NEWS RU without MADLAD and recipe compatibility checks
on a disposable VM113 after D12. Passing candidate gates alone does not authorize
changing the current runtime pin.

#### E2 OpenCode candidate context read-back and exact runner update — 29 ноября 2026

The ignored 2.4.2 context was assembled from the approved E0 source snapshot and
the verified Linux x64 npm baseline. Independent read-back matched the locked
source SHA-256, wrapper, Dockerfile, `.dockerignore` and archive SHA-512. The
canonical E2 runner then verified the exact 0.15.28 wheel and 205 package files;
the suite passed **86 tests, 3 skipped, 1 existing Starlette/httpx warning**.
Skips require a disposable PostgreSQL/Docker fixture. Docker Linux daemon is
unavailable, so no image, API/A/B or runtime was tested; VM113 remains deferred
until D12 completes and the accepted 2.0.17 pin is unchanged.

#### E2 OpenCode artifact byte and architecture read-back — 29 ноября 2026

Read-only inspection of the locked npm tar member `package/bin/opencode` found
an ELF64 little-endian x86_64 executable, size 275,282,096 bytes; streaming
SHA-256 matched the candidate lock. The binary was not executed. This strengthens
artifact integrity/architecture evidence only and does not prove Docker build,
startup, native API compatibility, or runtime acceptance.

#### E2 candidate lock trust and atomic no-replace publication — 29 ноября 2026

The PowerShell build helper checks `runtime.lock.json` against an independently
pinned SHA before parsing metadata; a regression changes both the lock and
Dockerfile and observes rejection before Docker access. Context assembly uses a
sibling staging directory, exclusive publish lock, cleanup on interruption and
atomic no-replace rename (Linux `renameat2(RENAME_NOREPLACE)`, Windows no-overwrite
rename); unsupported platforms fail closed. Malformed archives, missing/duplicate
members, binary hash/architecture mismatch, output collision and dangling-link
cases are covered. Exact 0.15.28 focused tests: 17 passed, 1 host symlink skip;
canonical E2 runner: 97 passed, 4 skipped, 1 existing warning. The real pinned
inputs assembled successfully. Docker/runtime/VM113 acceptance remains open.
An OS-level kill can leave the exclusive reservation and hidden staging
directory; the next run fails closed. Manual cleanup is allowed only after
verifying no builder process is active; automatic stale-lock deletion is forbidden.

#### E8 NEWS RU preview and native receipt regression — 29 ноября 2026

Pinned 0.15.28 local regressions now exercise `_language_check_receipt` with
valid and malformed model/context/result/native-completion evidence, and call the
production `preview_news_item` against a database-free synthetic cursor. The
cursor asserts the exact instance, observation, source and received-time bind
parameters for all three SQL reads; preview retains its actual provenance, rights,
freshness, topic and Russian-text gates. Russian content passes while short, mixed
and non-Russian fixtures are rejected before preparation. Combined NEWS RU suite:
48 passed; Ruff, reuse-manifest SHA read-back and `git diff --check` passed.
This is local synthetic evidence only: PostgreSQL, Docker, Postiz browser and
VM113 acceptance remain open. The active D12 window and external delivery were
not changed.

#### E5 S19/S20 normalized Compose model — 29 ноября 2026

Added a regression that resolves the checked-in planning overlay through the
installed Docker Compose CLI and validates both one-shot roles, the pinned
0.15.28/base image tags, network-none build, exact command and role token/journal,
instance network, non-root/read-only/capability settings and absence of published
ports. The full pinned `profiles` + E8 suite now passes **1,374**, with 41 skips
and one existing deprecation warning. A separate synthetic read-back used Compose
CLI 5.5.1; normalized model SHA-256 is
`89cf1e3efbd6910023a093fdfe9c60f2e5badc20301f5bbd6ba69a73fab4049a`. Redacted
receipt is in ignored `data/check-runs/e5-compose-model-20261129/receipt.json`.
Only Compose `version` and `config` ran; no daemon, build, container, database or
VM was used. Docker-runtime volume identity, backup/restore and VM113 acceptance
remain open.

The subsequent full exact 0.15.28 `profiles` + `deployment/e8` run passed 1,373
tests with 41 skips and one existing Starlette/httpx deprecation warning. Skips
were limited to absent dedicated PostgreSQL fixture DSNs/service plugin and
Windows symlink capability checks; they do not establish those database or
filesystem scenarios. Machine-readable JUnit is retained outside the repository
at `D:/Codex/android-panel-m1/data/check-runs/platform-profiles-e8-20261129.xml`.

#### E5 normalized Compose fixture UTF-8 correction — 29 ноября 2026

The existing live-CLI contract test is
`deployment/e5/test_run_recipe_planning_job.py::test_actual_compose_normalized_model_satisfies_both_planning_role_contracts`.
The earlier profile-suite duplicate has been removed. On Windows, decode both
Compose CLI outputs explicitly as UTF-8: the secret paths contain a Cyrillic user
directory, and locale-default decoding silently changed the path so the real
synthetic files were not found. The regression now checks that both normalized
secret paths are existing files under the disposable root before validating the
full wrapper contract. E5 suite: **63 passed, 1 Windows-only skip**. Full exact
0.15.28 `profiles` + `deployment/e8`: **1,373 passed, 41 skipped, 1 existing
warning**. Compose 5.5.1 redacted normalized-model SHA-256:
`fe39519a80b2bc84487f0668e72444c3deb51efcae7c4dabb9eb15e2f09fb304`; receipt is
ignored at `data/check-runs/e5-compose-model-20261129/receipt.json`. Docker
daemon/runtime and VM113 were not used.

#### E3 refreshed Postiz 2.26.0 direct-start package — 29 ноября 2026

Receipt-bound build input was refreshed from tracked project commit
`c1e62468ca7e29b5b66b29329c610b015501d120` using the pinned Postiz source and
amd64 image digest. The ignored archive is 25,133,356 bytes, SHA-256
`aa60380c61232eb1b9c67f591f068fc6ad22ea0330d9a4033f76d62aa0317757`; READY binds
receipt SHA-256 `e468981aee5891fe9f4ece11480a6c0fd598ec79d6d5bea251ad88d50c713ede`.
Independent read-back checked receipt/READY/archive, safe extraction of 1,427
members and 30 adapter hashes. The extracted builder `--check` verified 12 upstream,
2 editor and 7 adapter pins and returned `image_built=false`, `runtime_verified=false`,
`production_eligible=false`. The bundle was not transferred or executed. Refresh it
from the final tracked source immediately before post-D12 VM113 execution; this
package is provenance evidence, not Docker or runtime acceptance.

#### E7 trend-media prepare orchestration regression — 29 ноября 2026

Added a database-free fake-Hub test that calls the complete
`prepare_reviewed_variants()` path. It verifies exactly two MAX/Telegram variants
at the next revision with the pinned draft/source/media hashes, complete read-back,
zero approvals/dispatches/transports and `publishable=false`. Negative cases inject
a read-back binding mismatch and failure on the second target update; the operation
fails closed, does not retry, and preserves visible partial state for reconciliation.
The test file passes 10 tests; full pinned `profiles` + E8 passes 1,377 with 41
explicit fixture/symlink skips and one existing warning. This is synthetic evidence;
real C05, rights, PostgreSQL, Docker, image/video backend and VM113 acceptance remain
open.

#### E2 OpenCode candidate preflight hardening — 30 ноября 2026

The 2.4.2 context builder now validates the tarball's `package/package.json`
name, version, OS and CPU against the candidate lock, and verifies that the npm
SRI string is exactly the base64 encoding of the locked tarball SHA-512. The
build helper explicitly requires `candidate_only=true` and
`runtime_accepted=false`. The exact local archive, source snapshot and extracted
ELF were checked with the new gate. Its focused suite passes **23 tests** with
one Windows symlink skip; Ruff lint, syntax checks and `git diff --check` pass.
A fresh GitHub API attestation download timed out; the prior recorded signature
verification remains the provenance evidence. No Docker build, runtime or VM113
check ran. The accepted 2.0.17 pin is unchanged; A/B and remaining runtime gates
stay open.

#### E2 fake-Docker build-helper regression — 30 ноября 2026

The 0.15.28 candidate-context suite now runs the PowerShell build helper against
a fake Docker command and covers the successful networkless argument set,
pre-existing candidate tag, nonzero build failure, and mismatched base-layer
prefix. The full focused suite reports **27 passed, 1 symlink-capability skip**;
Ruff passes. No daemon was contacted and no image was created. This improves
build-helper coverage only; Docker image and OpenCode runtime acceptance still
require the post-D12 isolated VM113 window.

#### E3 current-branch source regression — 30 ноября 2026

The three scoped Postiz 2.26.0 production-build, startup and editorial UI/API
Node suites passed **146/146** on Node.js v26.7.0 after the latest branch commit.
This is source-contract evidence only. No Docker daemon, database, network
service or VM was used; refresh the receipt-bound package from the final tracked
source before transfer. Image build, health, browser read-back and VM113 runtime
acceptance remain open.


#### E2 OpenCode candidate build receipt and smoke evidence — 30 November 2026

The experimental 2.4.2 candidate remains isolated and not runtime-accepted. Its build helper requires a fresh receipt destination and emits a durable receipt only after a networkless build and exact E1 layer-prefix verification. The receipt binds image ID/tag, base image ID, runtime-lock/Dockerfile/dockerignore hashes, npm and binary digests, 0.15.28 agent version, and candidate-only/unaccepted flags. The smoke harness verifies the receipt and requires the locked tag to resolve to the same candidate image ID; acceptance output includes the receipt digest.

Candidate containers are labeled with a unique run ID and role. On exit the cleanup handler reconciles exact generated names, checks image and run label, records observed state, and removes only matching containers. An uncertain `docker run` result that cannot be reconciled leaves an unresolved cleanup record and nonzero exit; it cannot print a success marker. Lost-response `unknown` evidence is accepted only when bounded intent, successful create raw/metadata, created session ID, session binding, and unresolved generate failure all match exact prompt/model/session hashes, with no response evidence.

The local regression suite passes 35 tests with one Windows symlink-capability skip. No Docker image, runtime, VM, network endpoint, or external send was exercised; the accepted OpenCode 2.0.17 pin remains unchanged.


#### E2 smoke isolation and final acceptance ordering — 30 November 2026

A standalone receipt verifier checks a bounded, exact-schema candidate build receipt against an independently supplied SHA-256, runtime lock, image ID/tag and base image. The receipt is unsigned and must not be described as authenticated provenance. Candidate and probe use separate writable mounts; only a loopback access file is copied into the probe mount, preventing candidate writes to journal evidence. Container cleanup reconciles unique run/role labels, exact names, image identity and state. Acceptance is generated only after successful removal and state comparison. Unresolved cleanup leaves no acceptance manifest. Reject comma characters in mount source paths. The synthetic `denied_tool` scenario binds both provider requests to the exact model/prompt, offered `webfetch` contract, call ID/name/URL and matching denial result. The function contract requires a URL string, only the `text`/`markdown`/`html` formats, and an optional timeout above zero and no greater than 120 seconds. Its loopback sentinel counts every syntactically valid HTTP request regardless of method and must remain at zero. These are local runtime-gate assertions; they do not prove the candidate has passed until its Docker scenario runs. Redirect handling, profile-token separation and Docker cleanup interruption remain separate runtime gates.


#### E2 exact offered tool schema — 1 December 2026

The candidate probe rejects `additionalProperties` even when its value is
`false`, because the pinned fixture omits that keyword. It also rejects extra
constraints on URL, format, or timeout while permitting descriptive schema
metadata. Tool and function objects also reject unknown keys such as
`defer_loading` or `strict`. Regression cases cover those keys, URL
`minLength`/`pattern`, changed format
default/constraints, changed timeout lower/upper bounds and `multipleOf`, a
boolean lower bound, and explicit `additionalProperties` true/false. Runtime
lock hashes bind the updated probe and smoke runner. These checks do not replace
Docker/runtime acceptance or establish that 2.4.2 is compatible with the
existing 2.0.17 deployment.

#### E2 strict unknown-journal parsing and negative regression — 30 November 2026


#### A22-N signed authorization durable consume-only journal — 3 December 2026

`deployment/e8/a22n_create_authorization.py::consume_authorization` accepts raw
signed envelope bytes plus actual evidence and re-runs signature, independent
trust-pin, artifact/runtime equality, and current UTC-expiry checks itself. It
rechecks them under SQLite `BEGIN IMMEDIATE`, then stores unique
`authorization_id` and `nonce`, SHA-256 of exact envelope bytes, and SHA-256 of
canonical signed bindings in one transaction. SQLite uses `DELETE` journal mode
and verifies effective `synchronous=EXTRA`, application/schema IDs, integrity,
the exact canonical table/two unique indexes with no triggers/views, and the
committed ID, nonce and hashes. The poison marker is reread after the writer lock
is acquired. The record means consumed before any effect; the candidate Docker
create executor remains disabled and `NEWS_RU_EXECUTABLE_PLAN_STATUSES` is
empty.

Production accepts only the exact root-owned ext4 mount
`/srv/max-postiz-e1` whose device matches the UUID in the signed target and
`/dev/disk/by-uuid`. It requires the already provisioned root-only
`/srv/max-postiz-e1/a22n-consume` directory, SQLite DB, and poison marker; all
opens fail closed without creating paths or falling back to root storage. An
ambiguous commit/fsync outcome permanently poisons the journal until separately
reconciled. There is no release/reset path. A restore/rollback can remove rows;
no anti-rollback witness exists, so restore cannot authorize further consume
without an external hold/reconciliation decision.

Windows tests cover synthetic SQLite transaction/replay/concurrency semantics
only. They do not prove Linux mount UUID, root-only permissions, ext4 fsync, or
production trust pins. No VM, Docker, or effect was used; Linux acceptance is
still outstanding.

#### A22-N create-only executor candidate and historical VM102 blockers — 3 December 2026

`deployment/e8/a22n_create_executor.py::execute_create_only` is a candidate
effect boundary. It first requires the executable-plan gate, obtains the payload
from the Ed25519 authorization verifier backed by the root-owned read-only trust
pins, and requires actual evidence to match the signed bindings. Caller-provided
hash arguments are not an independent trust channel. Its only permitted
argument shape is the signed fixed-service
`docker compose create --pull never --no-build` command, executed without a
shell and without retries. The pre-provisioned root-only
`create-outcome-unknown.poison` marker starts with one NUL byte. Its helper takes
an exclusive inter-process lock across sentinel check, intent append, and
`fsync`; any prior or malformed marker refuses further calls. However,
`execute_create_only()` currently raises
`A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN` before reaching that
helper, consuming authorization, or invoking a runner. Separately, helper and
runner unit tests cover single reservation, partial result, timeout, and
concurrent different authorization hashes. If a reviewed future path ever
reaches the runner, a process result including exit code zero remains
`unknown_read_only_reconciliation_required`; no Docker read-back or create
acceptance is implemented. The executable status allowlist remains empty. This
is not runtime or create acceptance.

The live read-only VM102 check on 3 December 2026 at 23:39 Europe/Moscow
confirmed Inspur PVE 9.3.1, VM102 running, 16 vCPU, 32 GiB assigned RAM,
`MemAvailable` 30,910 MiB, and 36 GiB free on the UUID-backed 50-GiB test mount.
No containers or A22-N process were present. Docker's data-root
`/var/lib/docker` is on the root filesystem rather than the dedicated mount.
The checked-in full-stack manifest is incomplete, the staged `news-prepare`
image receipt is stale for current 0.15.28 source, the observer identity-file
digest pin and deployment are absent, and trusted owner/network receipts and
runtime inspection are not established. Therefore the owner/network precreate
inspection, create/read-back, synthetic one-hour rehearsal, external observer
sample, and 72-hour A22-N window have not started. Do not count this period as
acceptance or open the execution allowlist from the candidate artifact alone.

## Операционное уточнение E8 / D12 — 4 декабря 2026

Owner-approved зачёт OMV D12 ограничен ресурсным окном: 2161 успешная проба,
2160 непрерывных интервалов, OOM=0, фактические `259199.137138` с. Недобор
`0.862862` с принимается владельцем только для зачёта наблюдения. Это не
подтверждает checksum/неизменность исходного JSONL в этой сессии, полный пороговый
аудит, A22 нагрузку или A22-N.

Для воспроизводимого NEWS RU Compose после замены exact snapshot-root
нормализуются разделители его относительных путей. Linux x86_64 Compose 5.5.1
на VM102 с подтверждённым SHA-256 `db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576`
рендерит те же 18 сервисов и даёт portable effective hash
`0ff2f474866dc814d36050e510377aee18347d3774abf8ba66efb64f8f8233bd`. Установленный
Compose 2.40.3 падает на duplicate `security_opt`; его не использовать для этого
кандидатного merge. Создание ресурсов не проверялось.

VM113 изолирована: конфигурация PVE не содержит сетевого адаптера, а гость не
имеет маршрута до LAN NTP `.143`. Сетевую изоляцию не менять. Предложенный способ
поддержания времени без NIC — синхронизированный по NTP PVE host плюс QGA
`sync-time-on-resume=1`; при controlled resume Proxmox выставляет время гостя
через `guest-set-time`. До workload нужен read-only baseline QGA/PVE, затем
внешний наблюдатель сохраняет `guest-get-time`, host time и RTT на каждом sample;
превышение заранее утверждённого допустимого skew делает sample/window невалидным,
часы во время окна автоматически не переставляются. Этот режим корректирует при
resume, а не обеспечивает непрерывную NTP-дисциплину. Настройка QGA, controlled
resume и любой шаг часов VM113 пока только предложены: без прямого согласия
владельца их не применять. NEWS RU paused runtime на VM113 и A22-N workload пока
не запущены: отсутствуют доверенный owner-lock, полный набор текущих image/runtime
pins, owner-network/observer receipts и доступный проверенный deployment путь.
### NTP and clock gate before D12/A22-N — 4 December 2026

For new PVE/VM/Docker hosts, use `10.20.30.143` as the primary NTP server. Before
each D12/A22-N window, retain read-only `ntp_preflight.py` receipts using its
required target policy: `omv-observer` accepts any synchronized chrony upstream;
`pve-host` and `networked-host` require `.143`. Arbitrary source overrides are
not exposed. A failed or missing receipt blocks the window. Docker containers
inherit host kernel time and must not run a separate NTP client. An earlier note
said VM113 had no NIC; a later read-only Proxmox screen showed `net0` on
`vmbr113`. The conflict does not establish guest identity, routes, or egress;
networked-host checks do not prove guest time. Check its time via QGA and use
only an owner-approved host-side clock method before a 72-hour workload. No
network or guest clock change is performed by the preflight.

### E8 sealed Compose descriptor probe — 5 December 2026

`deployment/e8/a22n_compose_fd_probe.py` is a non-authorizing Linux probe for
the Compose-file side of the A22-N handoff. On isolated VM102 it verified the
exact standalone Compose 5.5.1 binary SHA-256
`db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576`, placed a
synthetic Compose document in a sealed `memfd`, passed the descriptor to the
child as `/proc/self/fd/3`, and received the expected `config --format json`
service. The guest had zero containers before and after; no daemon endpoint was
configured and no Docker lifecycle call occurred. Receipt:
`data/check-runs/a22n-compose-fd-probe-20261205/receipt.json`, SHA-256
`62dee3b38001c28940ffca19aa73e1edc6e181422579c4e71b155ac9d63e28ff`; probe
source SHA-256 `9c6313aeca049bc78d500fdda734404f58a4950444e7dcc2e42c49f8df76a5cd`.

This establishes Compose 5.5.1 can consume this sealed inherited file descriptor
on this Linux guest. It does not bind or identify the Docker socket/daemon, prove
the production two-project graph, authorize `create`, or establish A22-N. The
executor must retain `A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN`
and the executable allowlist must remain empty until the daemon endpoint and
the complete immutable execution capsule are independently bound and reviewed.

### E8 separate-project Compose source/render replay — 4 December 2026

`deployment/e8/a22n_compose_render_replay.py` defines a candidate-only source to
render replay for two independent Compose projects: control-network owner and
NEWS. An externally pinned spec binds the standalone Compose binary path, SHA-256
and version, exact project names, ordered Compose file lists, complete supplied
snapshot file hashes, interpolation allowlists/value digests, expected
canonical-render hashes, and expected `control` attachments. Captured bytes are
copied into a temporary snapshot; the verified standalone Compose executable is
also copied to a private temporary path and the copy is invoked after digest
verification. The renderer runs only `version --short` and `config --format
json`; it has no Docker daemon operations. The receipt is metadata only
and excludes environment values and rendered bytes; render bytes remain an
in-memory return value for comparison with the existing lock inputs.

The renderer rejects implicit `.env`, `env_file`, `include`, `extends`, and
`build`; both `$NAME` and `${NAME...}` interpolation forms are analyzed,
unapproved references and reserved host variables fail closed, and literal
credential-shaped or sensitive-key values are rejected. File-backed config and
secret sources are preflighted from pinned YAML before any temporary snapshot or
renderer command is created, so rejected contents are not copied to the replay
workspace. File-backed
secrets/configs require an exact pinned regular file containing only a bounded
synthetic placeholder. Bind mounts may use an exact pinned file or a separately
inventoried directory whose actual files, nested and empty directories, and
hashes are checked before/after each render and before receipt return. Within
these trees sensitive path names and credential-shaped contents require a
synthetic placeholder; ordinary source files are allowed. Owner and NEWS must render the same
control-network name, owner `internal=true`/non-external, NEWS `external=true`,
and their exact service attachment sets. Missing or changed inputs fail closed.
This utility and its synthetic mocked-render tests do not establish trusted
owner-lock provenance, actual project source/lock correctness, daemon state,
network ownership, or A22-N runtime acceptance; the execution gate stays closed.

#### Actual local Compose CLI replay — 4 December 2026

The pinned standalone local Compose executable (SHA-256
`3164a73bb589bbd40b4b905338c2381429e0a96cc056e6c99c985d59ff235695`, version
`5.5.1`) successfully rendered and replayed two temporary synthetic projects,
`editorial-control-test` and `news-ru-test`. Owner and NEWS both referenced
`editorial-control-news-synthetic`; owner rendered `internal=true` and
non-external, while NEWS rendered `external=true`. Direct CLI config and replay
hashes matched: owner
`f9335a4dcb6efc0397ac138bd4914a4b290d3ca30e199831d3e2ebc150635b46`, NEWS
`97a5074017982705ed1fa734933a7e274280b26a614a202e0378f9abad09b974`; render
spec SHA-256 `3edcb7a419d2c93c5de0495290b45bf886b471889b0ace6f2f1052d846a15f18`.
Only `version --short` and `config --format json` were invoked. The receipt
reported `daemon_contacted=false` and `executable=false`; temporary fixtures
were removed. This is actual standalone CLI evidence for synthetic inputs, not
the repository's production owner/NEWS snapshots, trusted locks, Docker/network
state, or runtime acceptance. The subsequent full
`python scripts/check.py` run `20261204T174252Z-ee7a0591` passed every stage on
Python 3.12.0/package 0.15.28: 8,470 passed, 216 skipped, 0 failed out of
8,686. The PostgreSQL gate was not requested (`TEST_DATABASE_URL` absent); skips
include Windows/POSIX capabilities and PostgreSQL/owned-monitor QA. This full
local check does not change the synthetic-only scope of this Compose replay or
establish production/runtime acceptance.

### Historical read-only Proxmox target recheck — 4 December 2026, 22:10 Europe/Moscow

SSH with strict host-key checking, bound to Wi-Fi `10.20.30.93`, reached Inspur
`10.20.30.69`: PVE `pve-manager` is 9.3.1, VM102 is running, and VM113 has no
configuration on that node. SSH password authentication to `10.20.30.142` was
rejected; VM113's state was therefore not verified in this session. Later
read-only evidence for VM113 is linked from the current E8 README and runbook.
Keep A22-N targeted at VM113 and do not substitute VM102 or infer VM112 state.
No management-plane, VM, Docker, network, or workload state was changed.

### Historical read-only VM102 idle resource baseline — 4 December 2026, 22:18 Europe/Moscow

QGA on Inspur VM102 reported 32,933,019,648 B available RAM, no swap, memory
PSI `some/full avg10/60/300=0.00`, 22,767,202,304 B free on
`/srv/max-postiz-e1`, Docker/containerd active, and zero containers. OOM counters
were not sampled. This is idle-state evidence only; it does not prove complete
stack capacity or A22-N workload fitness. VM113 remains unverified because its
Proxmox host `.142` rejected SSH authentication in the preceding check.

### Исторические сведения владельца о LAN NTP OMV — 4 декабря 2026

OMV сообщает сервис `10.20.30.143:123/UDP` (`lan-ntp`, Compose
`/opt/lan-ntp/compose.yaml`). Конфигурация: chrony 4.3 с `-x`, read-only rootfs,
без `CAP_SYS_TIME`, доступ клиентам `10.20.30.0/24`; upstream:
`ntp1.vniiftri.ru`, `ntp2.vniiftri.ru`, `ntp.ix.ru`. Результат — Stratum 2 /
Leap Normal. Оба PVE выбирали `.143`, сохранив прежние upstream как резерв;
VM100/101/102 и VM109 получили ответ `.143` через timesyncd. Это переданные
владельцем результаты, не новая live-проверка; перед каждым D12/A22-N нужны
свежие per-host receipts. Docker-контейнеры используют часы хоста. VM113 не
подключать к сети: QGA/resume метод остаётся предложением до согласования
допустимого skew и прямого разрешения владельца.


### E8 Linux regression and full local check — 5 December 2026

On test VM102, the focused daemon-free E8 suite ran in a disposable `/var/tmp`
venv using Python 3.12.3 and exact pinned test dependencies: 259 passed, 0
failed, 0 skipped. The root-owned private marker checks and synthetic helper
path-swap case were exercised; the latter fixture was corrected to stay under
`tmp_path` and independently reviewed. Only Compose CLI `version/config` ran;
no Docker build, pull, create/start, model, or delivery action occurred. VM102
had zero containers before/after. The source bundle and receipts are local test
evidence only.

The full Windows `scripts/check.py` on Python 3.12.0 / agent 0.15.28 passed all
stages, including 8,470 passed / 216 skipped / 0 failed and `git diff --check`.
The report is `data/check-runs/20261204T195236Z-cf323950/report.json`. The 216
skips include Windows/Linux capability differences, symlink privilege, and
missing `TEST_DATABASE_URL` / monitor PostgreSQL QA; no PostgreSQL gate was
executed. These checks do not replace the target VM113 72-hour A22-N workload,
full D12 criteria, PostgreSQL integration, storage/backup restore, or production
runtime acceptance. A22-N and E9 remain closed.

## Переиспользование сборщика источников NEWS RU

NEWS использует штатный `collect_web` и `SafeHTTP` из пакета 0.15.28. Сборщик сохраняет условные запросы RSS и обработку HTTP 304. JSON API и HTML-профили допускаются после проверки конкретного маршрута, прав и доказательств источника. Нормализация входящих событий Telegram/MAX подключается только к разрешённому транспорту получения событий. Предоставленные файлы содержат 565 записей-кандидатов; каталог не подключён и не проверен на VM113. Прежний счёт 150 — исторический, неполный. При импорте записи остаются выключенными до проверки доступа, прав, языка, географии и дублей.

## Исторический read-only снимок VM113 — 6 декабря 2026, около 17:24 МСК

Через авторизованный Proxmox UI на `10.20.30.142` (Proxmox VE 9.2.32) около 17:24 МСК наблюдалась VM113 `max-postiz-cas-clone` в состоянии `running`. На странице оборудования указаны 2 vCPU, 15 GiB RAM, загрузочный диск 120 GiB, второй диск 160 GiB, отдельный диск 50 GiB с serial `MAXPOSTIZ-E0-113` и `net0` `virtio=02:00:00:00:01:13,bridge=vmbr113`. Сводка показывала 9.59/15 GiB RAM, 11.78% использования 2 CPU и guest IP-адреса `198.19.64.2`, `198.18.26.33`.

Около 17:27 МСК через PVE node shell выполнен только read-only запрос `qm agent 113 ping && qm agent 113 get-osinfo`: QGA доступен; гостевая ОС — Ubuntu 24.04.5 LTS (Noble, x86_64), kernel `6.8.0-147-generic`. Это не SSH и не гостевой shell; подтверждены только QGA ping/get-osinfo, guest exec/Docker не проверялись. `qm help guest` не использовали для мутаций.

В дереве ресурсов VM112 не имела индикатора `running`, VM109 имела; никакие действия над ними не выполнялись. Этот снимок supersedes прежние сообщения «VM113 без NIC/сети» только для текущего отображения конфигурации в Proxmox. QGA не проверяет маршруты или egress внутри гостя, Docker-контейнеры и фактический runtime, доступность источников/моделей/каналов, синхронизацию часов гостя, storage admission или состояние A22-N. Команды изменения состояния VM или сети не запускались. Изменений VM/Proxmox, тестов и отправок в рамках снимка не было. Для дальнейшей приёмки нужны независимые guest-exec read-back и runtime receipts.

## Исторический read-only QGA runtime/storage срез VM113 — 6 декабря 2026, около 17:40 МСК

Через авторизованную Proxmox node shell выполнены только гостевые read-only команды `qm guest exec 113 /usr/bin/free`, `qm guest exec 113 /usr/bin/docker ps` и `df` для `/`, `/srv/max-postiz-e1`, `/srv/editorial-containers`. Видимые строки Docker включали NEWS RU Postiz/Elasticsearch/Temporal/Redis/PostgreSQL и API-профили NEWS, recipes, finance, trend-media с тегом агента `0.15.28`; срез не фиксирует полный список/точные image IDs и не проверяет API/UI, состояние очереди, паузу/права отправителя, маршруты/egress или живую доставку.

`df` read-back: `/dev/sda1` на `/` — 120,791,536 KiB всего, 115,504,224 KiB использовано, 5,270,928 KiB доступно (96%); `/dev/sdc` на `/srv/max-postiz-e1` — 51,290,592 KiB всего, 43,492,320 KiB использовано, 7,781,888 KiB доступно (85%); `/dev/sdb` на `/srv/editorial-containers` — 164,029,204 KiB всего, 116,280,252 KiB использовано, 39,343,960 KiB доступно (75%). Малый остаток root volume — текущий блокер для 72-часового A22-N и дополнительного накопления данных; не очищать или переносить файлы без штатного отчёта, проверенного архива и разрешённой процедуры.

Это read-only моментальный срез. Он не подтверждает готовность боевого NEWS, состояние хранения/бэкапа, синхронизацию времени, A22-N или E9. Контейнеры и VM не перезапускались, конфигурация не менялась, внешние отправки не выполнялись. VM112 не включалась.

### Docker storage accounting — same VM113 read-only window

`docker system df` reported 209 images (71 active), 69.17 GB size / 24.04 GB reclaimable; 333 containers (22 active), 740.1 MB / 737.3 MB reclaimable; 167 local volumes (122 active), 5.953 GB / 128.8 MB reclaimable; and 2,004 build-cache entries (0 active), 43.38 GB / 370 MB reclaimable. These are daemon estimates, not an approved prune plan and not proof of actual bytes returned to any filesystem. No Docker cleanup was run. Inventory was collected around 17:46 Moscow time.
### Guest clock synchronization read-back — 6 December 2026, approximately 17:48 MSK

`qm guest exec 113 /usr/bin/timedatectl` returned `System clock synchronized: yes`, `NTP service: active`, `Time zone: Europe/Moscow (MSK, +0300)`, and `RTC in local TZ: no`. This is a guest status read-back only; it does not identify the selected NTP peer or measure offset to the Proxmox host, so the pinned NTP preflight receipt and skew gate remain open.

## A22-N signed point-in-time capacity receipt contract — 6 December 2026

`deployment/e8/a22n_capacity_receipt.py` defines an evidence-only validator for a
signed capacity policy and two sequential signed observations. Both signatures
cover canonical JSON payload bytes using the existing A22-N Ed25519/canonical
JSON helper. The validator requires trusted public keys from an independently
pinned, read-only trust source; caller-supplied owner claims are not a substitute
for a fresh observation. The signed policy supplies expiration, maximum receipt
age, exact plan SHA-256, observer identity, VMID and boot ID, Docker daemon ID and
data-root, and per-filesystem minimum free bytes and inodes. No numeric age or
capacity floor is embedded in code.

Every filesystem record binds all paths on that filesystem to mountpoint, UUID,
device and measured free bytes/inodes. Equal mount UUID/device identities must be
represented once, with all associated paths grouped in that record. Missing or
changed mounts, duplicate filesystem identities, stale/future receipts, policy
or plan hash mismatch, changed guest/daemon identity, either reserve shortfall,
or a missing/failed second observation fail closed. The returned receipt digest
is SHA-256 over the exact final observation bytes and is intended to be included
in a future signed create authorization.

This contract is not yet wired to A22-N prestart or authorization consumption.
No reviewed live measurement adapter and independently pinned capacity trust-key
interface are present, so the validator's status is only
`capacity_preflight_matched_not_authorized`; executable plan statuses remain
empty. The D12 window summary and owner-signed asserted values are not accepted as
fresh capacity measurements. This change has not been tested or run on VM113.

#### Independent plan-bound filesystem inventory — 6 December 2026

The validator also requires the caller to provide `expected_filesystems`, an
inventory derived independently from the exact plan and its mount/path
configuration. The inventory includes the same plan SHA-256 and every path the
plan will use, grouped by mount UUID/device, mountpoint, and path list. Its
coverage must exactly equal the signed policy filesystem coverage; `/` and the
exact Docker `data_root` are mandatory. Canonical absolute paths are required;
duplicate path assignments, duplicated mount identities, and overlapping paths
that imply an unobserved nested mount fail closed. This blocks a signed but
incomplete policy from omitting a required filesystem such as root, Docker,
database/WAL, or archive storage. Completeness still depends on the independent
plan inventory itself being authoritative and complete; this API does not yet
derive or authenticate that inventory, so no executor integration is allowed.

The JSON Schema is intentionally an envelope and field-shape aid; it is not the
acceptance validator. In particular, JSON Schema's numeric `integer` semantics
may accept a mathematically integral JSON number such as `113.0`. The Python
validator requires `type(vmid) is int` and performs signature, freshness,
cross-field, inventory coverage, byte/inode reserve, canonical path and overlap
checks. NUL, C0 and DEL control characters are rejected in filesystem paths.

## E8 VM113 capacity binding in create preflight — 7 December 2026

The VM113-only signed create contract is now schema version 3. VM102 remains on
the unchanged version 1 contract. VM113 authorization binds both the capacity
policy SHA-256 and exact second-observation SHA-256. Its owner-signed
`a22n-vm113-runtime-binding-v3` pins the capacity observer ID, key ID, raw
Ed25519 public key and its SHA-256; the binding itself remains pinned by the
owner-signed authorization. The capacity observer key is therefore not supplied
as an ordinary executor argument.

Before create authorization can be durably consumed, the executor rechecks the
signed policy and both sequential observations. The verifier derives expected
filesystem rows from the exact mount-inventory artifact whose digest is bound
by the owner runtime binding, verifies that inventory covers `/`, Docker data
root and every absolute Compose bind source, and compares guest boot ID, Docker
daemon ID/data root, observer ID, plan hash, policy hash and final receipt hash.
The same verification runs again inside the durable consume callback. A22-N create remains blocked: both checks currently reuse the exact same observation bytes; the second check verifies signature, age and bindings but does not obtain a new measurement. The configured maximum age therefore cannot prove that free bytes/inodes remain above reserve at consume time. A nonce-bound observer protocol, durable digest of its challenged receipt, immediate pre-create recheck and bounded/isolation controls for competing writers are required before enabling any executable status. Keep the executable allowlist empty. A missing,
stale, altered, low-byte/low-inode, mismatched observer, guest, daemon, mount,
plan or signed digest fails before consume or create. A valid capacity result is
still only `capacity_preflight_matched_not_authorized`.

Current fail-closed boundary, 9 December 2026: public
`consume_vm113_authorization()` is a refusal stub returning
`A22N_AUTH_FINAL_CAPACITY_GATE_UNAVAILABLE` before opening or writing the
authorization journal. `execute_vm113_create_only(*, plan)` is likewise a
refusal-only entry point returning `A22N_EXECUTOR_FINAL_CAPACITY_GATE_UNAVAILABLE`;
it accepts no authorization, observation, runtime, or artifact arguments and
contains no Docker handoff. This closes the direct-consume bypass while no
fresh final measurement and bounded/isolated writer boundary exist. Generic
schema-v1 consume helpers remain separate and do not authorize VM113 creation.

The shared executable plan allowlist remains empty and the create path remains
blocked pending other A22-N gates. These are synthetic Windows checks of
authorization/preflight/consume logic only. No live observer key, Linux mount,
VM113 measurement, Docker create, workload, or 72-hour A22-N acceptance was
performed. The VM113 v3 trust/mount inventory still needs independent Linux
review and a fresh signed operational observation before it can be used.

## E8 nonce-bound capacity challenge verifier — 7 December 2026

### Append-only receipt v3 with Docker network identity — 9 December 2026

Keep receipt v2 byte/schema behavior unchanged. The new receipt-v3 schema adds
`docker.network_ids`, an exact map from the owner-approved logical Compose
network names to observed Docker 64-hex network IDs, signed in the same payload
as the Docker daemon ID and data root. The map is bounded (1–32 entries), uses
strict lowercase name and ID syntax, and the verifier requires exact equality
with the separately owner-pinned expected mapping. This prevents a name-only or
`internal=true` declaration from being treated as proof of the live network.
The v3 signer and verifier remain pure contract helpers: they do not establish
trust pins, collect Docker state, persist replay state, or authorize Docker.
The observer and execution path must be explicitly versioned before using v3;
existing v2 artifacts remain historical and are not upgraded in place.

`deployment/e8/a22n_capacity_challenge.py` is an isolated, non-authorizing
verifier. Challenge v1 binds VMID 113, a UUID request ID, 32 random bytes encoded
as lowercase hex, the exact policy/plan/runtime-binding SHA-256 values, and a
UTC creation/expiry window no longer than 30 seconds. It contains no endpoint,
hostname, command or client-selected trust key. Signed receipt v2 binds the
same request ID, nonce and hashes, observer ID, a strictly increasing positive
sequence, SHA-256 of the exact canonical challenge bytes, observation time,
VM113 boot ID, Docker daemon/data root, and the exact filesystem rows and
byte/inode floors from the already-verified context. The
Ed25519 public key and its key ID are separate internal inputs pinned by the
owner trust path; observer identity is checked independently from signing-key
identity. Duplicate JSON keys, unknown fields, wrong numeric types, stale/future
timestamps, replayed nonce/digest/sequence, mismatched mounts, and low reserves
fail closed. Filesystem canonicalization and mount coverage reuse the existing
E8 plan-bound inventory validator. The verifier requires canonical challenge
bytes; it cannot prove their origin, so the trusted caller must preserve and pass
the exact bytes returned by the local generator. Explicit caller-supplied
replay-state snapshots are required; there are no empty defaults. Receipt
signatures require canonical Base64 encoding, and receipt digests cover the
canonical signed envelope, independent of JSON whitespace or key order. The
read-only verifier does not atomically consume or advance this state, so a
caller must serialize and durably commit nonce/digest/sequence consumption.

This module does not contact an observer, create/sign a receipt, persist nonce,
sequence or digest state, perform a second measurement, or authorize Docker.
Any future caller must atomically persist accepted replay state before a
separate final pre-create measurement and must keep the executable A22-N
allowlist empty until the independent observer/service boundary and complete
atomic handoff are reviewed. This implementation is local synthetic code only;
no live observer, VM113 measurement, runtime, or A22-N execution was tested.

## E8 atomic capacity receipt replay consume — 7 December 2026

`deployment/e8/a22n_capacity_replay.py` adds a separate versioned SQLite
replay ledger (`a22n-capacity-replay-v1`); it does not migrate or extend the
create-authorization consume ledger. A single `BEGIN IMMEDIATE` transaction
reads the committed replay snapshot, invokes the existing owner-key-pinned
receipt verifier, then atomically writes the nonce, canonical payload digest,
canonical signed-envelope digest, raw envelope digest, request ID, observer ID,
key ID, and sequence while advancing the sequence for that observer/key scope.
Nonce, semantic digest, canonical-envelope digest, and request ID are unique;
sequence is monotonic per observer/key. SQLite writer serialization plus a
sequence compare-and-set makes concurrent receipt acceptance single-winner.
Corrupt, missing, wrong-version, or unavailable storage fails closed; schema
versions are never auto-migrated. The returned status remains
`nonce_bound_capacity_receipt_verified_not_authorized`.
If `commit()` raises, a fresh connection reconciles the exact row and sequence;
an exact committed row is reported as verified, proven absence is a distinct
not-committed error, and failed/contradictory read-back is explicit
`A22N_CAPACITY_REPLAY_OUTCOME_UNKNOWN`.

This is a local replay-state primitive only: no observer calls, signing,
authorization creation/consumption, Docker operation, or executor integration
is performed. Its separately provisioned production path and owner-only
permissions have not been established on Linux. Synthetic tests exercise
reopen/replay, altered envelope/nonce, sequence/scope isolation, rollback,
corruption/unavailability, and concurrent SQLite transactions. These checks do
not establish live observer, Linux durability, VM113, Docker, or A22-N acceptance.
The schema validator compares the complete `sqlite_master` inventory against
the two exact tables and their automatic indexes; extra indexes, triggers,
views, tables or other objects invalidate the ledger before consume. Every
exception from the commit attempt through final verification triggers a fresh
connection reconciliation. It reports committed only when exact receipt bytes
and sequence are found in a still-valid ledger; proven absence is not-committed,
and invalid/unreadable/contradictory read-back is outcome-unknown.
The path's parent/file device and inode are rechecked after open, before commit,
after read-back, and during reconciliation; an identity change detected at one
of these checks is outcome-unknown. This is best-effort path validation, not a
race-free binding between the SQLite connection and inode; it assumes an
immutable root-owned `0700` directory with no concurrent privileged path writer.
The ledger also has no trusted anti-rollback anchor: replacing it with an older
valid copy can rewind consumed nonces and sequences. Production use remains
prohibited until secure connection/path binding, an independently trusted
monotonic checkpoint, and a tested restore/reconciliation procedure are
implemented. Never resume receipt acceptance from a restored ledger without
that reconciliation.

## E8 separate NEWS/control-plane Compose pair validator — 9 December 2026

`deployment/e8/news_compose_topology.py` renders the exact existing 0.15.28
`instance_plan.render_control_plane_compose` and
`render_instance_compose` outputs, using the five canonical empty-source profile
templates and a literal shared network name. A duplicate-key-rejecting YAML
validator checks the exact control service inventory
(`platform-image-check`, `profile-control-postgres`, `profile-control-init`),
the paused NEWS base inventory (`postgres`, `editorial-db-init`, `profile-api`),
every service/network membership, and both project names. The control project
owns exactly one `internal: true` network; the NEWS project declares that exact
name `external: true` with no ownership/privacy flags, and `profile-api` alone
joins it. It rejects added services/members, network-name drift, privacy drift,
published ports, host networking, undeclared host paths and elevated container
access. Service and top-level field inventories are allowlisted; mounts, tmpfs,
secret sources, named-volume options, network attachment options, image
references, commands, environment, dependencies and healthchecks must match the
rendered 0.15.28 contract exactly. This rejects host-root and Docker-socket
binds, bind-backed named volumes, host namespaces, `volumes_from`, `build`, extra
secrets/configs, network aliases and static addresses. The renderer copies the
fixed dependency closure and profile templates from one captured byte snapshot,
runs that copy with `sys.executable -I`, checks imported module/schema paths,
and the parent independently verifies returned service documents, artifact
hashes, metadata and canonical manifest hash. Source/profile hashes are compared
against those captured bytes in
`deployment/e8/news-control-plane-compose-manifest.json`.
The subprocess, reduced environment and copied tree are not an OS or network
sandbox and retain the caller's privileges. This mechanism narrows Python
imports and inputs; it is for reviewed, hash-pinned source only and is not a
boundary for untrusted code.

This resolves the old contradictory combined-file `external=true/internal=true`
diagnostic for this generated two-project base topology. The 18-service combined
render remains a historical synthetic fixture and is not accepted as production
topology. This validator runs no Compose or Docker command, creates no resources,
and does not verify external network ownership, worker/model overlays, effective
routes, runtime state, image allowlists, storage admission, or production
eligibility. Its status is `offline_topology_validated_runtime_unverified` and
`runtime_authorized=false`; all runtime/create gates stay fail-closed.

Every host bind in this generated base pair uses long syntax with
`bind.create_host_path: false`, including read-only profile configuration,
PostgreSQL data, and application state/media/logs. The topology validator
rejects an autocreate-enabled or incomplete bind so Compose cannot silently
create a missing source path on the host root filesystem. This is an offline
contract only: actual mount identity and required-volume presence still need
runtime verification before any start.

### E8 consume-journal copy candidate — 9 December 2026

The unaccepted offline utility reads the schema-v1 authorization journal and
can copy only its authorization rows to a separate schema-v1 destination. It
does not upgrade the schema, create capacity-replay tables, or join the
independent `a22n-capacity-replay-v1` ledger. It is not approved to replace an
operational journal and must not be called by production startup or executor.
Its hash/count receipt is migration provenance only, not anti-rollback proof;
published output without a durable receipt requires manual reconciliation and
a new unique output path. Linux durability and production restore acceptance
remain unproven.

## E8 current receipt v3 and authorization v4 contracts — 9 December 2026

Capacity receipt v3 is an append-only pure signed contract. It carries the
observer's exact Docker logical-network-name to Docker network-ID mapping inside
the daemon identity. `a22n_capacity_replay.consume_capacity_receipt` can persist
v2 or v3 replay state in its separate schema-v1 ledger and always returns a
non-authorizing status. A v2 receipt lacks network IDs and must never satisfy
the VM113 create gate.

VM113 authorization v4 binds the owner-approved plan, capacity policy hash,
runtime-binding hash and exact network mapping. It deliberately omits the hash
of a future final measurement. Its pure verification helper accepts
`reported_networks` only as an untrusted caller claim, returns
`...not_executable`, enforces a maximum 300-second authorization lifetime, and
does not verify a live Docker readback or runtime-binding file. v1-v3 schema and
verification behavior remain historical and unchanged. These contracts do not
authorize Docker.

Before enabling any VM113 create path, the coordinator must authenticate a
one-shot challenge/response to the external observer, derive expected pins only
from the verified owner-signed authorization/runtime binding, require receipt
v3, compare actual network IDs, persist and read back replay state, and prove
anti-rollback/restore. It must also hold a complete global writer/lifecycle
fence from the fresh final measurement through one exact create-only call. The
current observer has no challenged signing transport; replay has no independent
anti-rollback anchor; and the executor/authorization consumer remain
fail-closed. No live observer, network, VM or Docker acceptance follows from
these offline tests.

## E8 VM113 receipt downgrade guard — 9 December 2026

The general `consume_capacity_receipt` API retains receipt v2/v3 parsing for
historical evidence and remains non-authorizing. A VM113 create coordinator must
use `consume_vm113_capacity_receipt_v3`, which rejects any receipt without the
v3 schema marker before opening the replay database. This guard prevents the
legacy receipt without Docker network IDs from satisfying the VM113 create
receipt gate. The adapter still accepts caller-supplied verifier arguments and
returns only `verified_not_authorized`; it is not wired to authorization or the
executor. Owner-binding derivation, anti-rollback, observer transport, final
measurement, writer fencing and Linux/runtime acceptance remain open.
## E8 replay ledger capacity and expiry boundary — 9 December 2026

The evidence-only receipt replay ledger has hard limits of 100,000 consumed
receipts and 256 observer/key scopes. At either limit, new consumption fails
closed with `A22N_CAPACITY_REPLAY_LEDGER_CAPACITY`; history is never deleted or
compacted automatically because doing so could weaken replay protection. A
separate reviewed migration/restore design is required before a deployment can
approach these limits. Expiry is exclusive: challenge validation and receipt
signing/verifying reject timestamps equal to the exact expiry instant. These
limits bound local memory/work and timestamp-boundary ambiguity, but validation
remains O(n) up to the configured cap. A local warm-cache synthetic SQLite
benchmark measured 10,000 rows at 0.105 s validation / 0.016 s snapshots and
100,000 rows at 1.215 s / 0.176 s; peak Python allocations were 2.67/3.15 MB
and 26.69/29.39 MB respectively, with a 65.45 MB DB at 100,000 rows. This is
not a process-RSS, SQLite-native-memory, Linux, production-I/O or concurrency
measurement. A replay-preserving migration/restore design remains required.

## E8 receipt freshness and replay sequence bounds — 10 December 2026

Receipt-v3 verification, including static bundle validation, applies the
stricter of the signed policy's `max_receipt_age_seconds` and the verifier's
hard 20-second limit. A receipt older than the signed policy limit is rejected
before replay state is consumed or reported as verified.
Receipt-v2 and v3 sequence values are bounded to SQLite's signed 64-bit integer
range before persistence. These checks do not change the non-authorizing status
of verification or close the live observer, anti-rollback, Linux or VM113 gates.
These limits do not provide an anti-rollback anchor or production
authorization.
### E8 v2 receipt expiry classification — 9 December 2026

For receipt timestamps, test challenge-window membership before future-time
classification. An observation exactly at `expires` is outside the window even
when the caller's verification time is one second earlier. This makes the
exclusive boundary explicit and testable without relying only on the challenge
expiry precheck. Targeted v2 challenge suite: 52 passed; production gates are
unchanged.


### E8 owner-trusted VM113 receipt preflight — 9 December 2026

`deployment/e8/a22n_capacity_trust_preflight.py` adds
`consume_vm113_capacity_receipt_with_owner_trust`. It verifies the owner-pinned
authorization-v4 and the exact raw runtime-binding-v3 bytes/runtime identity,
derives the observer ID and key from that owner-signed binding, and checks the
observer-signed capacity policy and mount inventory. It binds the challenge to
the authorization, policy, plan and runtime-binding hashes, then invokes the
receipt-v3 replay ledger. Success remains
`vm113_capacity_evidence_verified_not_authorized` (with replay status
`verified_not_authorized`): this is not authorization consumption, Docker access,
or executor enablement.

The helper checks supplied `measured_network_ids` and runtime identity against
signed claims, but provenance remains the caller's responsibility. It does not
prove live held-socket provenance or launch observer transport. Windows tests use
a test-only SQLite seam. Latest repeated local checks: 202 passed, 1
Windows-only skip; targeted Ruff and `git diff --check` passed. No live VM,
Linux, Docker, or production-ledger evidence was collected.

### E8 prestart bundle version mismatch — 9 December 2026

The current prestart bundle manifest is v1 and its historical fixture contains
authorization v2. The current VM113 signed-bundle verifier requires authorization
v3, runtime-binding-v3, and two signed capacity observations; the manifest does
not carry those observation files or their trust binding. The loader therefore
rejects v2 with `A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED`. It cannot yet
produce a valid current v3 bundle, and this is not accepted E8 evidence. A new
versioned manifest and fixture carrying the exact capacity policy, both signed
observations, owner-derived observer key binding, and mount inventory must be
implemented and reviewed before any prestart bundle can advance. No execution
allowlist or VM state is enabled by this guard.

#### Static bundle file-count limit — 9 December 2026

The preceding v1 downgrade note records the historical loader and fixture. The
current candidate static loader is schema v2 and verifies signed
authorization-v4, runtime-binding-v3, capacity policy/challenge/receipt-v3,
and the bounded artifact map. It checks signatures and bytes only; it does not
measure the runtime, consume replay state, or authorize execution.

The v2 static verifier's 256-file maximum includes the bundle manifest itself;
no more than 255 payload files are accepted. This bound does not supply the
runtime observation, establish runtime identity, authorize execution, or
satisfy VM113 acceptance. Its 255-payload boundary acceptance is a manifest
schema-validation test; the 256-payload rejection is checked before opening
payload files. Linux descriptor and guest-runtime checks remain required.


## E8 replay candidate lookups — 10 December 2026

The schema-v1 evidence ledger checks only the incoming challenge nonce and canonical receipt digest with equality lookups on their existing UNIQUE indexes. Replay sequence is read by observer/key primary key. Database integrity validation compares the latest receipt sequence/request ID per scope in SQL rather than materializing all history in Python. `PRAGMA integrity_check` and row counts remain in the fail-closed path to validate integrity and enforce the 100,000-receipt/256-scope limits; therefore total work remains O(n) to the cap. No cap, history, schema, transaction, or authorization behavior changes. This is local implementation evidence only; current-hash Linux RSS/I/O/concurrency measurements, anti-rollback/restore, live observer transport and VM113 acceptance remain open.

## NEWS RU candidate freshness window — 11 December 2026

The paused `news-ru-no-translation` profile template accepts candidates up to
43,200 seconds (twelve hours) after publication. This widens candidate discovery
for unevenly updated local feeds; it does not change the five-minute poll
interval, one-per-hour delivery limit, rights/language/geographic/exclusion
gates, deduplication, manual approval, or paused state. Generic NEWS and other
profile examples retain their existing freshness values. This is a template
and local-gate change only; VM113 runtime remains unchanged.

## NEWS RU, переход на постоянные правила, 16 декабря 2026

Для согласованной копии сначала запросить штатную паузу опросов. Дождаться нуля
активных операций, сверить ревизию и удерживать блокировку реестра на время
захвата. Не завершать зависший опрос по возрасту. Возобновлять только собственную
паузу с прежними источниками, сохраняя ручные ограничения и историю.
Сверять подписи storage-policy-v4, мандата и storage-cycle-pins-v3, предыдущие
поколения, все компоненты архива, независимую границу захвата и восстановление.
После срока старой политики подтвердить обновление в штатном процессе VM,
новую запись PostgreSQL и доступность подготовки. Изолированная проверка с
расчётным временем сама по себе этого не доказывает.

В NEWS RU повторно проверять неопределённые заголовки совместно с телом.
Смешанные материалы, отсутствие признаков языка и несовпадение географии
остаются основаниями для отказа. Сохранять исходные решения. Первый реальный
пост требует согласования текста, источника, времени и обоих адресатов.


## NEWS RU на VM113. Хранилище и первый выпуск от 17.12.2026

Для NEWS RU при допуске проверять идентичность смонтированного тома Docker, занятое и доступное место, inode, готовность PostgreSQL, актуальность и подписи. Полный обход Docker выполнять отдельно для диагностики. Задержка диагностики не блокирует рабочие операции при достоверных текущих обязательных измерениях. Проверять это под нагрузкой модели. Сохранять на VM две последние восстановленные копии, на OMV долгосрочный архив. Освобождать старые копии только после сверки внешнего архива, удержаний и зависимостей. XML RSS хранить без потерь, проверять исходные байты, оставлять ключи дедупликации и происхождение в горячей БД. Срок горячего хранения оригиналов задаёт утверждённая политика. Отсутствие срока сохраняет оригинал.


## VM113 / NEWS RU — Go, 18.12.2026

D10–D12. На VM113 отдельный исполняемый файл Go проверяет идентичность томов, свободное место и inode с целевым периодом 30 секунд. Рабочая квитанция storage-host-docker-receipt-v3 сохраняет детализацию PostgreSQL, WAL, Temporal и временных файлов. Полная инвентаризация Docker каждые шесть часов выполняется отдельно, с лимитами 15% одного CPU и 384 МиБ. Сбой инвентаризации не влияет на свежий достоверный допуск. Устаревший обязательный замер, потеря тома, нарушение целостности и недостаток ресурса сохраняют блокировку. Приёмка требует проверки под нагрузкой RSS и моделей более одного срока жизни снимка, включая отказ диагностики, обновление подписанных снимков и подтверждение обработки в БД.
