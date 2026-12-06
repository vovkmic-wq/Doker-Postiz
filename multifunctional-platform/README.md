# Многофункциональная редакционная платформа

Подготовка первого боевого экземпляра NEWS RU на VM113 и условия его запуска
зафиксированы в [инструкции NEWS RU](deployment/e8/VM113_NEWS_RU_PRODUCTION.md).

Срез статуса: **1 декабря 2026**, Europe/Moscow. Документы исходной редакции
1.0.2 от 26 ноября сохранены; конкретный прогресс и ограничения фиксируются
новыми записями в [CHANGELOG.md](CHANGELOG.md).

E3 build input хранится только в ignored `data/check-runs/`. Перед передачей на
VM113 создавай новый receipt-bound пакет из текущего чистого tracked HEAD по
инструкции [E3 runbook](deployment/e3/README.md); проверяй `project_head`, archive
SHA/size, READY digest и adapter hashes из самого receipt, не выбирай пакет по
имени или более ранней записи CHANGELOG. Старые квитанции в runbook и TECHNICAL_SPEC
являются историей. Пакет — только build input: до отдельной Docker/runtime приёмки
он не означает `image_built`, `runtime_verified` или `runtime_eligible`.

Реализация E0–E8 продолжается в отдельной ветке. E0 содержит проверенную матрицу
повторного использования исходников 0.15.28. Аудит 29 ноября фиксировал root
`pyproject.toml` на 0.15.18; 30 ноября рабочие package sources выровнены с
утверждённым snapshot 0.15.28. Они всё ещё не являются build input application
image: E1 устанавливает только закреплённый wheel 0.15.28 по SHA. По E1 и E2 есть отдельные проверки
на VM113, но E2 и полная готовность платформы не закрыты. В E3 реализованы
registry/API/contracts и owner-страница Postiz. Исторические синтетические
VM113-проверки UI/API и RLS выполнялись на Postiz 2.25.1 и специализированных
образах; 2.25.1 теперь классифицирован как test-only из-за CVE и не является
кандидатом на дальнейшее продвижение. Ранее наблюдавшийся timeout browser/BFF
login POST относится к прежней попытке и сам по себе не подтверждает поведение
текущего кандидата 2.26.0. Текущий E3 кандидат — pinned Postiz 2.26.0 с прямым
PM2-managed запуском исходных backend/orchestrator/frontend entrypoints; его
пакет из `a0d19d2` прошёл сборку на VM100 для агента 0.15.28. Четыре
синтетических профиля прошли восстановление БД, старт, браузерный read-back и
проверку запрета перекрёстного чтения и записи. Для VM113 пересобери пакет
из финального коммита и повтори приёмку после D12 по [инструкции E3](deployment/e3/README.md).
Подробности и
исторические границы приведены в [E3 acceptance](deployment/e3/VM113_ACCEPTANCE.md),
[postboot checkpoint](deployment/e3/E3_POSTBOOT_RESTORE_20261127.md) и записях
E3 в [техническом задании](TECHNICAL_SPEC.md). E4–E7 имеют
реализованные модули, локальные и синтетические
проверки, а также отдельные ограниченные runtime-приёмки на VM113. Они не заменяют
полную межпрофильную и сквозную приёмку: требуемые DB/runtime проверки остаются
открытыми. E8 уже ведётся: отдельный off-host архив прошёл сверку visibility
индексов и восстановление 12 БД в изолированный scratch PostgreSQL на VM113.
Полная матрица восстановления, общая согласованная recovery point, смешанная
нагрузка и A22/D12 не завершены. Этот статус
не означает принятие этапов или готовность к production.

1 декабря внешний наблюдатель на OMV начал повторный 72-часовой сбор ресурсов
VM113 после разрывов первого Windows-журнала. Время, ход и условия проверки
описаны в [инструкции D12](deployment/e8/D12_EXTERNAL_MONITOR_WINDOW.md).

Сопоставление критериев A06–A13 с тестами, отдельными runtime-срезами и
незакрытыми gate приведено в [матрице трассировки](docs/A06_A13_TRACEABILITY.md).

Полный перенос, переключение пользователей и production cutover не выполнены.
По текущему решению NEWS — первая редакция-кандидат на выпуск, с отдельным
русским режимом без вызовов перевода; остальные профили допускаются после неё по
одному. Это порядок разработки и приёмки, не production-разрешение: E9 остаётся
отдельным этапом. RU-профиль не отменяет прав источника, проверок текста и
согласований. До ingestion/draft фактические title/body проходят предварительный
script gate и две независимые проверки Qwen35/Ministral; обе native receipts
закрепляются в claim, расхождение сохраняется как terminal review. Предварительный
gate не отличает все близкие кириллические языки; confidence моделей не калиброван.
Локальная модельная точность и VM113-приёмка остаются непроверенными.
Post-soak NEWS RU harness включает English, mixed-language и слишком короткие
синтетические элементы и проверяет их отказ до подготовки без model calls или Hub
материалов; локальная проверка harness не заменяет ожидающий runtime прогон.

Локально начат D10–D12 storage governance: read-only evaluator, synthetic-only
versioned policy, floor/growth report и dry-run retention planner; описание и
пределы — в [storage governance](docs/D10_D12_STORAGE_GOVERNANCE.md). Эта стадия не
собирает live метрики и не удаляет/архивирует данные. Одноэлементный review proposal
для уже архивированной записи доступен как неисполняемый artifact с обязательной
C05 authorizer/CAS-повторной проверкой. Действующее 72-часовое окно
остаётся без изменений; VM113 acceptance и production retention policy открыты.
Для отдельной ротации резервных копий есть Compose-отчёт по подписанному
синтетическому каталогу. Он сверяет архив и сохраняет последнюю восстановимую
копию, действующие удержания и связанные объекты.
Отдельная роль применяет один утверждённый пакет к изолированному
синтетическому хранилищу и сохраняет квитанцию для безопасного повтора.
Новые проверенные копии добавляются следующей подписанной ревизией каталога.
NEWS poll/prepare overlays дополнительно fail-closed требуют read-only per-instance
policy/snapshot input. Пока нет runtime policy, `required` блокирует новые poll и
prepare операции; synthetic mode разрешён только изолированным тестам с явным
synthetic transport marker. Recovery и read-only reconciliation остаются доступны;
операторские условия описаны в `profiles/README.md` и D10–D12 инструкции.
Ограничения на отправки сохраняются: проверки используют синтетические данные и
транспорт; реальные публикации не выполняются. VM112 остаётся выключенной, а
рабочие серверы не изменяются.

Один развиваемый продукт, общие образы и несколько независимых экземпляров:
новости по темам, рецепты, финансовый вестник, изображения и видео по трендам.
Существующий научный канал сохраняется как совместимый профиль.
Основное решение владельца: **максимально использовать уже готовый код**.

| Документ | Назначение |
| --- | --- |
| [Анализ проекта и серверов](PROJECT_AUDIT.md) | Проверенные исходники, живой срез серверов, расхождения версий, карта переиспользования |
| [Техническое задание](TECHNICAL_SPEC.md) | Архитектура, Docker, четыре профиля, контракты, миграция, этапы и приёмка |
| [Промпт выполнения](prompts/IMPLEMENTATION_PROMPT.md) | Задание исполнителю с порядком работ, ограничениями и доказательствами |
| [agent.md](agent.md) | Основные положения проекта и правила реализации |
| [История комплекта](CHANGELOG.md) | Дата, версия документов, проверки и ограничения |
| [База и карта переиспользования E0](docs/REUSE_MANIFEST.md) | Сверка 0.15.28, план переноса, кулинарный контракт и стенд |
| [Контейнеры и восстановление E2](deployment/e2/README.md) | Шлюз MADLAD и проверка SIGKILL на VM113 |
| [Неактивные шаблоны профилей E3](profiles/README.md) | Пять конфигураций с отдельными ID, без источников и адресатов |
| [API профилей](profiles/API.md) | Маршруты, заголовки контракта, поля запросов и ошибки owner API |
| [Индекс внутренних сервисных API](profiles/SERVICE_API_INDEX.md) | Реестр маршрутов сервисов, не входящих в Postiz owner API |
| [Общие контракты platform-v1](contracts/platform-v1/README.md) | Восемь версионированных схем с закреплённым digest и проверочными примерами |

Начинать чтение с анализа, затем ТЗ. Исполнитель читает также родительский
[AGENTS.md](../AGENTS.md). Код нового приложения привязывается к точному source
snapshot 0.15.28; исходники других версий не используются. Эта ветка не меняет
действующие разрешения на публикацию, не запускает новые каналы и не разрешает
production cutover.

## Что установлено

- Аудит 24 ноября сопоставил установленную редакцию с exact source snapshot и
  wheel 0.15.28; версия закреплена в [reuse manifest](docs/REUSE_MANIFEST.md).
- Ранее на VM113 были проверены E1 сценарии и части E2. Read-only срез Proxmox
  от 26 ноября 2026 подтверждает VM113 `running`, 12 GiB RAM и VM112 `stopped`;
  SSH из Windows недоступен из-за отсутствия NIC, но read-only команды через QEMU
  Guest Agent теперь подтверждены. В системном `/usr/bin/python3` пакет
  `max_postiz_agent` отсутствует. Отдельная проверка точного E1 образа
  `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`
  внутри VM113 подтвердила metadata/import 0.15.28; штатный
  `editorial-agent --help` завершился кодом 0. Проверка была без сети,
  с read-only rootfs и лимитами ресурсов. Это smoke образа, не приёмка
  платформенного Compose-стека/БД. Docker Engine на Windows не запущен.
- Полный локальный `scripts/check.py` для точного snapshot/wheel 0.15.28 завершился
  кодом 0: 8 462 passed, 216 skipped, 0 failed; это не VM113/Docker/DB/live acceptance.
- VM112 в рамках текущей разработки не запускалась и не изменялась. Текущее
  состояние всех VM не выводится из исторического аудита.
- Read-only срез VM113 от 28 ноября подтверждает `running`, VM112 — `stopped`.
  После удаления временного архива передачи свободно 90 135 883 776 байт
  (83,95 GiB) на Docker volume `/srv/editorial-containers` и 9 479 069 696 байт
  (8,83 GiB) на отдельном `/srv/max-postiz-e1`. Эти значения относятся только
  к моменту среза.
- Исторический Postiz 2.25.1 (`sha256:d2b37802…`) доставлялся в локальный Docker
  VM113 и сверялся по SHA архива до импорта. Образ
  `max-postiz-linux:0.15.28-e3-28f80a792983` относится только к прежней
  синтетической приёмке. Security review 29 ноября классифицировал upstream 2.25.1
  и этот производный UI image как test-only из-за CVE-2026-115931,
  CVE-2026-115932 и CVE-2026-115933. Они не имеют production approval и не должны
  продвигаться или переназначаться на production tag. Текущий целевой кандидат —
  Postiz 2.26.0; его receipt-bound пакет ещё не собран от HEAD `e6270dd`, image и
  runtime acceptance отсутствуют. Builder для старого 2.25.1 теперь
  требует explicit test-only override, loopback origin и tag `-test-only`.
  Сейчас `news` Postiz и Temporal работают; три остальных Postiz UI остановлены.
  Внутренние HTTP-проверки Postiz вернули 200. Текущий news read-only browser
  readback прошёл до и после перезагрузки страницы; сведения — в записи 1.0.465.
- Внешнее наблюдение D12 продолжается: capacity observer на Windows host запущен
  28 ноября в 02:02 Moscow через QGA; к 02:30 он записал 15 образцов с шагом
  120 секунд, без разрыва в этом коротком интервале и с `oom_kills=0`. Это не
  72-часовая приёмка. D12 также не имеет валидного app-watchdog для текущего
  `profile-api /health`; профильную готовность нельзя выдавать за heartbeat.
- Готовые механизмы PostgreSQL, резерва, публикации MAX/Telegram, проверки,
  карантина и мониторинга подлежат переносу с сохранением поведения.
- Для новых профилей нужны прежде всего предметные модули, общая конфигурация,
  свежесть новостей, анализ трендов и контейнерные адаптеры.

Проверки реализации используют синтетические данные/транспорт и отдельную ветку.
Реальных публикаций, production DB mutations, включения VM112 или сетевых
изменений не выполнялось. Приватные runtime результаты остаются в игнорируемом
`data/`.

### Последний инженерный checkpoint

На VM113 дополнительно прошла изолированная PostgreSQL-проверка E4 A07.
Результат подтверждает только перечисленные в `deployment/e4/README.md`
синтетические инварианты. Для E2 подтверждены b12649 и отдельные короткие
синтетические completion всех трёх закреплённых моделей на VM113; повторный
Qwen/Hy-MT inference сейчас ограничен штатным memory gate. Полная приёмка E2
и E4–E8 остаётся открытой.

## Предлагаемый результат реализации

Четыре экземпляра запускаются из одинакового набора версионированных образов
с разными профилями и отдельным состоянием. Каждый работает в своей VM либо
в отдельном Compose-проекте на достаточно мощной VM. Общий контейнерный стек
моделей допускается как явно объявленная зависимость. Отказ модели не должен
останавливать доставку уже подготовленного материала.

Новый профиль задаётся настройками источников, тем, формата, проверок, расписания
и адресатов. Для новой предметной обработки добавляется небольшой модуль за
общим контрактом; очереди, согласование, отправитель и история не копируются.

Добавлен source-derived реестр хранения пяти профилей с evidence и явными
runtime-пробелами. Он `synthetic_only` и `partial`: бюджеты, сроки и автоматическое
архивирование/истечение не назначены. Неизвестные пути и классы сохраняются.

Реестр связывает known volume mappings с конкретными Compose-файлами и target path;
проектная физическая идентичность для неуникальных Compose volumes остаётся
неразрешённой. Finance batch path выделен как read-only staging input, а не durable
state. Postiz/Temporal/Search и прочие host-dependent пути требуют runtime mapping.


Дополнение 29 ноября: S19/S20 получили Compose one-shot overlay, отдельные journal volumes и fail-closed host-side проверку internal per-instance Recept network/API aliases. Локальные synthetic tests прошли; network/API runtime и durable journal restore не подтверждены.

Дополнение 29 ноября: S19/S20 planning worker проверяет pinned claim schema и все связи envelope/grant/proof до asset pins, а состояние `activating` повторяет с тем же request ID. Synthetic worker regressions прошли (33 focused; общий `profiles + E8` — 1,203 passed, 33 skipped); VM113/Docker/volume restore ещё не приняты.

Дополнение 29 ноября: E5 launch gate дополнительно принят по реальной normalized модели Docker Compose v5.5.1 без daemon, build или job. Результат ограничен проверкой `compose config`; runtime acceptance по-прежнему открыта.

Дополнение 29 ноября: подготовлен отдельный provenance-verified Docker build context OpenCode 2.4.2 для точного base 0.15.28. Текущий принятый runtime 2.0.17 и старые контракты не изменены. На Windows нет Docker Linux daemon; candidate image, native A/B, NEWS RU без MADLAD и recipe compatibility не проверены и не допускаются к эксплуатации.

Дополнение 30 ноября: candidate preflight теперь сверяет npm package metadata
и SRI с точным SHA-512 и отвергает lock без явных candidate-only/runtime-unaccepted
флагов. Точечные тесты: 23 passed, 1 Windows symlink skip. Повторный запрос
GitHub attestation завершился TLS timeout; сохранённый результат предыдущей
проверки остаётся основанием provenance. Образ и runtime не запускались.

Дополнение 30 ноября: к smoke-контракту OpenCode 2.4.2 добавлен сценарий
`denied_tool`: fake provider пытается вызвать `webfetch` к loopback sentinel,
а квитанция требует permission-denied в следующем запросе модели и ноль запросов
на sentinel. Сценарий привязан к точным SHA smoke assets. Это подготовленный
runtime gate, не результат запуска кандидата; redirect, VM113 и A/B ещё не
подтверждены. Принятый 2.0.17 и агент 0.15.28 не менялись.

Дополнение 1 декабря: `denied_tool` требует, чтобы OpenCode передал fake provider
schema функции `webfetch`; фикстура не генерирует её вызов, если эта функция не
предложена. Квитанция связывает вызов и denial с точной парой provider requests.
Loopback sentinel считает каждый корректно разобранный HTTP request независимо
от метода. Проверка 83 focused E2 cases прошла; кандидат/runtime остаются
непринятыми.

Дополнение 30 ноября: E2 PowerShell build helper проверен с fake Docker CLI:
успешные networkless аргументы, конфликт candidate tag, ошибка build и mismatch
слоёв. Всего focused suite: 27 passed, 1 Windows symlink skip; реальный Docker
образ и runtime не запускались.

Дополнение 30 ноября: рабочие исходники и тесты выровнены с утверждённым baseline
0.15.28 (source snapshot SHA-256
`7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab`). Canonical
Windows check прошёл: 8,463 passed, 216 skipped, 0 failures/errors, 1 warning.
PostgreSQL gated tests пропущены без отдельного disposable URL; Docker daemon
недоступен, поэтому VM113 и runtime acceptance ещё не выполнены.


Дополнение 30 ноября: OpenCode candidate smoke теперь требует build receipt, связывающий точный образ с закреплёнными build inputs и проверенным E1 layer prefix; receipt SHA входит в acceptance manifest. Потеря ответа Docker проходит reconciliation по уникальным run labels и именам, неоднозначная очистка фиксируется как unresolved и не даёт успешного статуса. `unknown` проверяет содержимое и взаимную связь ограниченных по размеру intent/create/session/failure записей. Локально: 35 passed, 1 Windows symlink skip; Docker и VM113 не запускались.


Дополнение 30 ноября: журнал probe теперь расположен на отдельном writable mount; candidate получает только собственный runtime. В acceptance попадает результат лишь после сравнения состояния и успешного удаления обоих контейнеров. Неоднозначная очистка оставляет unresolved, но не acceptance-файл. Build receipt проверяет отдельный verifier по SHA, сообщённому сборщиком; receipt не подписана. Локально 46 passed, 2 Windows symlink skips; Docker и VM113 не запускались.


Дополнение 30 ноября: regression E2 дополнена строгим JSON-разбором без повторяющихся ключей и отказами для malformed/oversized/symlinked journal, неверных create/session/failure bindings, response-файлов и неоднозначных наборов журналов. 67 passed, 3 Windows symlink skips; VM113 и Docker не запускались.

Дополнение 4 декабря: на VM102 синтетический NEWS RU merge проверен Linux Compose 5.5.1 и сверён с Windows render после нормализации разделителей путей; 18 сервисов, effective SHA `0ff2f474866dc814d36050e510377aee18347d3774abf8ba66efb64f8f8233bd`. Штатный Compose 2.40.3 не принимает merge из-за повторного `security_opt`. Контейнеры не создавались. После отдельного reboot VM102 UUID mount и Docker/containerd roots восстановились, контейнеров нет; это не A22-N acceptance. D12 владелец зачёл только как окно ресурсного наблюдения с точной длительностью 259199.137138 с; полная D12/A22 и workload A22-N открыты. VM113 без NIC, paused NEWS runtime не запущен. См. E8 README и D12 monitor record.
Дополнение 4 декабря: перед новыми D12/A22-N окнами сохранять read-only NTP preflight JSON для OMV, каждого PVE и сетевых VM/Docker host. Для PVE/сетевых Linux host primary — `10.20.30.143`; контейнеры наследуют часы хоста. VM113 остаётся без NIC. Предлагаемый способ: NTP на PVE, QGA `sync-time-on-resume=1`, контролируемый resume перед workload и read-only guest/host skew samples во время окна. Это не непрерывная коррекция; порог skew нужно закрепить до запуска. Схема не одобрена и не применена; QGA/часы менять только после согласия владельца.

Инфраструктурная запись 4 декабря: OMV сообщает LAN NTP на
`10.20.30.143:123/UDP`, Compose `/opt/lan-ntp/compose.yaml`, chrony 4.3 в
контейнере `lan-ntp`, upstream `ntp1.vniiftri.ru`, `ntp2.vniiftri.ru`,
`ntp.ix.ru`. PVE `.69`/`.142` и VM100/101/102/109 сообщали синхронизацию с
`.143`; перед каждым окном всё равно требуются новые отдельные preflight-
квитанции. Это не свежая проверка текущей сессии. VM113 остаётся изолированной,
способ коррекции её часов требует отдельного согласования.

5 декабря: после synthetic root-context regression на VM102 все 259 выбранных E8 Linux проверок прошли; затем полный локальный `scripts/check.py` на 0.15.28 прошёл (8,470 passed / 216 skipped / 0 failed). Docker Compose выполнял только `version/config`, контейнеров нет. Linux-only тестовая фикстура path-swap исправлена и независимо проверена. Отчёт и receipts находятся в `data/check-runs/20261204T195236Z-cf323950` и `data/check-runs/20261204T194500Z-e8linux-0.15.28`. PostgreSQL gate, VM113 A22-N, D12 full acceptance, backup/restore и production runtime остаются открыты; рабочих серверов и VM112 не касались.

5 декабря: на VM102 отдельно проверен pinned Compose 5.5.1 (SHA `db1889184726840f75c4f9c001048430d4f25b3be3cb084d3ddd762bc0aed576`) с синтетическим YAML в sealed memfd, унаследованным CLI как `/proc/self/fd/3`; `config --format json` вернул ожидаемую службу. Контейнеров до и после 0, временные файлы удалены. Квитанция `data/check-runs/a22n-compose-fd-probe-20261205/receipt.json`. Это закрывает только вопрос передачи immutable Compose bytes; Docker socket/daemon ещё не привязан, create-only и A22-N остаются fail-closed.
