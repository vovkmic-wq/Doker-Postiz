# E2 на VM113

## Шлюз MADLAD

Собран `max-postiz-madlad-e2:0.15.28` поверх проверенного образа E1.
Dockerfile проверяет SHA-256 штатного `deployment/translation/madlad_service.py`
из снимка E0. Исходный шлюз сохраняет alias модели, проверку четырёх
артефактов, блокировку памяти и журнал неизвестных попыток. Контейнер
запускается от UID 10001 с read-only корнем. Модель и конфигурация
монтируются на чтение, состояние хранится отдельно. Фильтр контекста
сборки исключает модели, конфигурацию и содержимое журнала.

На VM113 файлы сборки находятся в `/srv/max-postiz-e1/integration/models`.
Для воспроизведения скопировать в отдельный контекст [Dockerfile](Dockerfile.madlad),
его [фильтр](Dockerfile.madlad.dockerignore), [Compose](compose.models.yaml),
[Docker entrypoint](madlad_container_entry.py) и точный `madlad_service.py`
из снимка E0. Для подключения Qwen/Ministral использовать также
[Compose llama.cpp](compose.llama.yaml) в том же Compose-проекте.
[Пример конфигурации](madlad.example.json) показывает пути внутри контейнера.
Создать отдельные каталоги артефактов и состояния, предоставить UID 10001
доступ на запись только в каталог состояния. Указать абсолютные пути
переменными `MADLAD_CONFIG`, `MADLAD_ASSET_DIR`, `MADLAD_STATE_DIR`.
Проверенный базовый образ задаётся через `EDITORIAL_BASE`.

Compose-профиль запускает модельные роли в отдельной внутренней Docker-сети
`ai_internal`, без опубликованных портов и внешнего egress. Проверены сборка,
запуск CLI и отказ при отсутствии артефактов до записи claim.
Внутри образа прошли 30 существующих тестов шлюза. В них синтетические
артефакты и ответы соседних серверов охватывают целостность, ошибки протокола
и восстановление после неизвестного запроса.
Для рабочего режима нужны утверждённые артефакты с точными хешами и
контракт проверки соседних моделей. Отдельный контейнерный адаптер и
внутренняя сеть проверены ниже.

25 ноября четыре утверждённых артефакта перенесены с OMV через временный
ISO. Файлы на OMV прочитаны без изменений. ISO извлечён и удалён.
[Офлайн-пробник](madlad_offline_probe.py) выполнил реальный короткий перевод
в контейнере с сетью `none`. Ответы о спящих соседях были локальными
фикстурами. Из журнала подтверждён единственный терминальный результат
`returned`, `complete=true`, `EOS`, с кириллицей и четырьмя точными
SHA-256. Время шлюза — 21,99 секунды. После временной потери гостевого
агента повторный запрос не отправлялся. Результат сверили по сохранённой
квитанции. Этот offline-прогон не покрывал холодный запуск других моделей
или общий сетевой контракт; последний проверен отдельным сценарием ниже.

## SIGKILL и восстановление

[Сценарий](run-crash-fixture.sh) использует отдельный Compose-проект
`maxpostiz-e2-crash`, временную PostgreSQL из E1 и готовые синтетические
фикстуры. Скопировать [crash_fixture.py](crash_fixture.py) в `inputs/`
стенда E1. Запускать shell-скрипт только на VM113 с примонтированным
томом стенда. Скрипт ожидает сохранённую попытку и синтетический эффект,
проверяет принадлежность контейнера тестовому проекту и завершает его
сигналом KILL. Новый контейнер читает ту же БД. Смещение часов обработчика
моделирует десятиминутное истечение аренды без ожидания реального времени.

Получен код выхода 137. До истечения аренды отправитель не взял запрос
повторно. После истечения запись перешла в `unknown` с причиной
`SEND_LEASE_EXPIRED`. Сохранены одна попытка, один синтетический
эффект и одно событие истечения аренды. Внешних отправок не было.

На VM113 8 декабря 2026 года оба варианта прошли с агентом 0.15.28 и
временной PostgreSQL 16.15. Для проверки до эффекта запустить скрипт с
`sh run-crash-fixture.sh before-effect`. Второй процесс перед SIGKILL прочитал ту же
запись `sending` и не вызвал транспорт. После SIGKILL (137) и истечения
аренды оба варианта сохранили `unknown` и одну попытку. Число синтетических
эффектов осталось 0 до эффекта и 1 после него. Временные контейнеры и сети
удалены. Для запуска использованы отдельный read-only файл фикстуры
(`E2_CRASH_FIXTURE_PATH`) и Compose overlay с проверенной непересекающейся
подсетью (`E2_CRASH_NETWORK_OVERLAY`). В повторном прогоне с
`sh run-crash-fixture.sh after-effect` второй процесс также проверен после
синтетического эффекта. При действующей аренде транспорт вызван 0 раз,
после SIGKILL остались одна попытка и один эффект в записи `unknown`.

Ещё 24 сценария 0.15.28 прошли для аварийных фаз supervisor и конкурентного
карантина на PostgreSQL. В этих сценариях используются тестовые операции
жизненного цикла. Это частичное покрытие A14 и A17. Для закрытия E2
остаются интеграция Docker-адаптера supervisor,
восстановление после перезагрузки ВМ, общий маршрутизатор, остальные шлюзы, мониторинг и восстановление
из резервной копии.

## Дополнительные модельные роли

[Compose-профиль llama.cpp](compose.llama.yaml) использует проверенное
окружение E1 и [общую точку запуска](llama_entry.py). Для каждой роли
указываются отдельный каталог с `llama-server` и `model.gguf` и два
утверждённых SHA-256. Оба файла проверяются перед запуском. Контейнеры
слушают в пределах `ai_internal`; сеть объявлена `internal: true`, host-порты
не публикуются. Оба Compose-файла нужно запускать одним проектом, чтобы MADLAD
и model peers использовали общий изолированный DNS-контур.

На VM113 проверены три роли. Для Qwen 3.5, Ministral и исторического Hy-MT
подтверждены отказ без утверждённых хешей и передача правильных alias и
аргументов при совпадении хешей синтетических файлов. Qwen сохраняет
`qwen35-9b`, Ministral сохраняет совместимый alias `qwen25-coder-7b`,
Hy-MT включается только профилем `legacy`. Для Qwen, Ministral и Hy-MT реальные
веса/бинарники и вычислительный профиль не приняты. MADLAD проверен отдельно
ниже. Общий маршрутизатор и подключение редакции остаются отдельным шагом.

## Docker-адаптер восстановления

[Сценарий адаптера](docker_supervisor.py) ограничен контейнерами
проекта `maxpostiz-e2-supervisor` без сети и без автоперезапуска.
Он принимает только полные Docker ID. На VM113 подтверждены отказ при
совпадении ролей, реальный SIGKILL с кодом 137, остановка второго
контейнера, освобождение обеих cgroups и запуск новых поколений тех же
контейнеров. При проверке использованы процессы ожидания из образа E1.
После прогона контейнеры удалены.

### Квитанция Docker и штатная транзакция карантина

[docker_quarantine.py](docker_quarantine.py) подключает квитанцию
`docker-pair-v1` к штатной транзакции `oom_quarantine.quarantine` 0.15.28.
Проверка связывает обе роли с ID, образом, boot ID, временем запуска,
cgroup, исходным планом и хешами журналов. Перед фиксацией штатный код
повторно вызывает проверку. При смене поколения контейнера квитанция
отклоняется. Прежний путь systemd остаётся доступен.

[Сценарий VM113](run-docker-quarantine-fixture.sh) снимает реальные
состояния Docker на хосте после SIGKILL (137) и остановки второй роли.
Хост подтверждает освобождение обеих cgroups и держит обе роли
остановленными до завершения теста. Снимок поступает в интеграционный тест
без Docker socket. Внутри отдельной PostgreSQL проходит штатный карантин
синтетической пары. Подтверждены сохранение отправок, идемпотентность
повторного применения, отказ при подмене поколения и отсутствие повторной
отправки. Прогон прошёл на VM113. В этом тесте чтение Docker подменяется
зафиксированным на хосте снимком, а доверие к каталогу временных квитанций
переопределено фикстурой. В рабочем вызове требуется root-каталог и живое
чтение Docker.

[Автоматический проход](docker_recovery.py) использует выбор кандидата,
блокировку и фазы 0.15.28. Он сохраняет идентичность обеих ролей,
передаёт Docker-квитанцию штатной транзакции и снимает блокировку отправки
после запуска и проверки здоровья обеих ролей. Два теста на VM113 прошли
с реальным SIGKILL и PostgreSQL. Во втором проходе после введённой ошибки
запуска второй роли уже работающая роль сохранила своё поколение.
Обе роли стали healthy. [Посредник стенда](fixture_docker_relay.py)
выполнял inspect и start на хосте только для двух привязанных контейнеров.
В тестовом контейнере Docker socket отсутствовал.

Для повторения положить `docker_recovery.py`, `docker_quarantine.py`,
`docker_supervisor.py` и `fixture_docker_relay.py` в `inputs/science/libs`,
а `test_docker_quarantine.py` и `test_docker_recovery_boot.py` в
`inputs/science/project/tests` стенда E1. Запустить
`sh run-docker-quarantine-fixture.sh` на VM113.
Роли в этом сценарии синтетические. Регрессионный тест с receipt от прежнего
boot ID прошёл на VM113 и подтвердил отказ до Docker lifecycle; общий прогон —
`3 passed`. Постоянный запуск supervisor и реальная перезагрузка ВМ ещё
не входили в этот ранний relay-прогон; текущий контейнерный controller test описан ниже.

### Контейнерный supervisor и Docker API proxy

[Recovery supervisor](docker_recovery_daemon.py) вызывает штатный `run_once`
в постоянном signal-aware цикле. При незавершённых durable-фазах он повторно
использует сохранённый checkpoint с исходными поколениями контейнеров; ошибки
логируются без текста исключения. Для `AgentError` выводится только `code`,
прошедший проверку формата `[A-Z][A-Z0-9_]{0,95}`. Ошибки получают
ограниченный backoff. После
перезагрузки старый boot ID остаётся блокирующим и не переснимается автоматически.
[Контейнерный профиль](compose.supervisor.yaml) отделяет supervisor от
[узкого Docker API proxy](docker_api_proxy.py): только proxy монтирует socket,
он разрешает inspect/stop/start/kill/wait только двум полным ID и каждый раз
сверяет Compose project, network mode и restart policy, принадлежность точной
сети и её `Internal=true`. Общая controller-сеть
внутренняя и не публикует порт; приложение и publisher не получают socket.
Supervisor читает корень проекта и монтирует cgroups read-only, а квитанции
пишет в отдельный root-owned каталог. Контейнеры ограничены по памяти, CPU и PID.

25 ноября на VM113 собран образ
`max-postiz-recovery-e2:0.15.28` (`sha256:4f9c7edbae077829818cc3a246c9bfb1f98bb01a1c66466143a1cb023566ede1`).
Runtime probe в изолированном контейнере подтвердил повтор цикла после ошибки,
redacted лог и завершение по stop. Затем controller без Docker socket прошёл
через proxy синтетический crash: worker получил exit 137, обе cgroups стали
пустыми, оба контейнера запущены с новыми поколениями. Тестовая пара работала
в сети с `Internal=true`; proxy проверил её принадлежность этой сети. После
прогона контейнеры и внутренняя сеть удалены; образ оставлен на тестовом томе.
Локально прошли 25 тестов supervisor/proxy и Compose config parse.

### Сквозная PostgreSQL-транзакция постоянного supervisor

[Offline pytest image](Dockerfile.recovery-test) собирается поверх закреплённого
E1/recovery image без сети; зависимости тест-раннера закреплены точными hashes
в [lock-файле](requirements.recovery-test.lock) и устанавливаются из локального
wheelhouse. На VM113 сценарий
[run-docker-recovery-daemon-db-fixture.sh](run-docker-recovery-daemon-db-fixture.sh)
поднимает отдельный PostgreSQL в `internal`-сети и пару синтетических Docker
контейнеров. Тестовый контейнер не получает Docker socket. Единственный proxy
разрешает ограниченный набор операций для двух полных ID.

На VM113 прошли все три DB-bound сценария: `test_docker_quarantine.py` —
`2 passed`; `test_docker_recovery_daemon_full.py` — `1 passed` в отдельном
изолированном запуске. В сквозном сценарии использованы существующий recovery
loop и PostgreSQL-транзакция 0.15.28: состояние dispatch не изменилось,
synthetic transport вызван ровно один раз с `unknown`, durable marker стал
`completed`, обе роли получили новые здоровые поколения. Docker receipt
содержал `external_outcome=unknown` и `publication_performed=false`. Каталог
receipts находился на root-owned пути под `/run`; `/tmp` не проходит проверку
доверия. Образ тестов
`sha256:89e4c2a428cfc8d19866b79769b7ba3ac7a23903256f492ee02e2c20815a8f9f`.
Все временные контейнеры, сети и receipt-каталог удалены. VM112 осталась
выключенной; активные службы VM113 не менялись.

Отдельный режим `a17-oom` прошёл на VM113 8 декабря 2026 года.
У синтетического worker лимит 64 МиБ без swap. После взятия точных
привязок ядро завершило дочерний процесс, `oom_kill=1`. Docker вернул
`OOMKilled=true` до и после управляемого завершения PID 1 с кодом 137.
Проверены освобождение cgroup, новые здоровые поколения обеих ролей,
сохранение строк dispatch и отсутствие повторного вызова транспорта.
Для повторения использовать отдельную копию E1 с `E2_A17_ROOT`,
подготовленный каталог кода `E2_A17_E2_DIR` и непересекающиеся
`E2_A17_DB_SUBNET` и `E2_A17_CONTROL_SUBNET`.

Реальная перезагрузка VM113 не выполнялась, поскольку на ней активны
MAX/Postiz-связанные host-службы. Короткие синтетические CPU inference для
Qwen, Ministral и Hy-MT уже выполнены и описаны ниже; новые запросы в текущем
окне не запускались из-за memory gate. Длинная редакционная генерация,
совместная нагрузка, reboot recovery, общий model router и Postiz-to-model
путь остаются открытыми. Внешних отправок не было.

### Мониторинг и резервная копия

[Сценарий восстановления](run-backup-fixture.sh) использует PostgreSQL
стенда E1, `pg_dump` и `pg_restore`. На VM113 подтверждены совпадение
записей диспетчеризации в отдельной БД и сохранение одной попытки со
статусом unknown. Дополнительно прошли три теста 0.15.28: локальный watchdog
и отключённые каналы мониторинга, сохранение изолированного состояния
при восстановлении и шифрованное резервное копирование.

### История выбора артефактов Qwen, Ministral и Hy-MT, 26 ноября

Следующие абзацы фиксируют состояние именно на 26 ноября; последующая
приёмка b12649 и перенос файлов на VM113 от 27 ноября приведены ниже.

26 ноября для Qwen и Ministral найдены точные репозитории HF, commit revisions,
размеры и SHA-256; manifest закреплён в [models.lock.json](models.lock.json).
Read-only hash существующих файлов совпал с этими pins. Hy-MT остаётся pinned
по исходному lock 0.15.28. Эти наблюдения подтверждают источники и hashes, но
не означают, что веса скопированы или запускались на VM113.

Проверка QGA на 26 ноября показала, что VM113 тогда не имела сетевого интерфейса или
внешнего маршрута. `qm guest exec --pass-stdin` ограничен 1 MiB за вызов; такой
канал не используется для переноса multi-GB весов. Сетевые параметры VM113 и
рабочих серверов не менялись. На тот момент manifest явно оставлял `vm113_staged=false` и
`inference_approved=false`; CPU runtime lock также остаётся закрытым, пока не
был принят отдельный закреплённый runtime путь.

Проверенный экземпляр Hy-MT2 7B Q8 на OMV совпадает с
`deployment/translation/models.lock.json` по SHA-256 и размеру
7 981 928 896 байт. Штатный бинарник OMV относится к сборке для CUDA/K2200.
У VM113 нет проброшенного GPU и нет утверждённого автономного комплекта
llama.cpp с библиотеками. Для текущих Qwen 3.5 9B и Ministral 3 8B
найдены имена рабочих файлов, но в проверенных тогда манифестах отсутствовали
утверждённые SHA-256 этих сборок. Вычисление контрольной суммы фактически
найденного файла не является утверждением артефакта. На 26 ноября Qwen,
Ministral и Hy-MT ещё не запускались на VM113 с реальными весами. Для отдельного прогона нужны
закреплённые веса Qwen и Ministral, CPU-сборка llama.cpp с хешами
библиотек и перенос проверенных файлов на тестовый том по одному профилю.

На VM109 найдена CPU-сборка `build-host` с отключёнными CUDA, Vulkan и RPC.
Наблюдённый SHA-256 исполняемого файла:
`4293021c83d9e02d1fb5af3f1f16e1030981cbee75928dea1d4d496239069d49`.
Библиотеки требуют glibc 2.38, а базовый образ E1 содержит glibc 2.36.
Утверждённый переносимый CPU-комплект для образа стенда не найден.

25 ноября найден upstream-кандидат [llama.cpp b12719](https://github.com/ggml-org/llama.cpp/releases/tag/b12719),
Ubuntu x64. SHA-256 архива совпал с digest GitHub Releases:
`8c96c54bb1e4d993f03efa7f76dd978a9f617381545a8239bba5b8813e1c80b9`.
GitHub attestation ссылается на workflow `release-publish.yml` и исходный commit
`abca6920035ed77c1d80eaf23d066e9d3a7c5b23`, тогда как ref `b12719` указывает
на `22b99122e1dfe1d8a5175bfa2eaa8389699c0b92`. Локальная проверка
`gh attestation verify` завершилась ошибкой проверки issuer. Поэтому архив
сохранён только в игнорируемом `data/platform-e2/`, не распаковывался и не
запускался на VM113; это неподтверждённый кандидат, не утверждённый runtime.
Проверка контейнерной glibc-совместимости и запуск Hy-MT ожидают разрешённый
артефакт с успешно проверяемой provenance и закреплёнными хешами.

25 ноября проверен более новый CPU x64 архив llama.cpp b12711.
GitHub CLI 2.97.0 подтвердил SLSA attestation, её issuer и subject digest;
SHA-256 архива — `ba1b86ce6e6ac6e8c850fcc35cad1683b3d6e21d4f1de472d289df42119652d8`.
Однако release tag `b12711` указывает на commit
`f20c5907c00c1a7edc32209aa97df992152b10b8`, а provenance — на source commit
`abca6920035ed77c1d80eaf23d066e9d3a7c5b23` из `refs/heads/master`.
Поэтому совпадение подписи и файла не доказывает сборку именно из опубликованного
tag. Архив и manifest оставлены в ignored `data/platform-e2/`; он не распакован
на VM113 и не запускается до разрешения этого расхождения.

26 ноября проверен следующий CPU x64 релиз b12723. Подписанный release tag
указывает на `abca6920035ed77c1d80eaf23d066e9d3a7c5b23` — тот же commit,
который упомянут в attestation b12711. Но собственная SLSA attestation b12723
указывает на `2e2f5a03730e4549377762b740c012fbcc1473bb` из `refs/heads/master`,
а не на commit тега. Для `llama-b12723-bin-ubuntu-x64.tar.gz` attestation
содержит subject SHA-256
`51b4360c54a0f6d10e0b3deab6ad893982a9bbf8da05d307b518488552259cf4`.
Следовательно, архив имеет опубликованную digest-attestation, но текущая
проверка происхождения не связывает эту сборку с подписанным tag. b12723 не
заменяет закрытый runtime lock и не разрешён для исполнения. Сверены только
официальные страницы [релиза](https://github.com/ggml-org/llama.cpp/releases/tag/b12723)
и [attestation](https://github.com/ggml-org/llama.cpp/attestations/72185389);
скачивание и запуск не выполнялись. Требуются provenance, сходящаяся с точным
tag/source, и отдельная проверка совместимости на изолированной VM113.

26 ноября повторно проверены более новые официальные CPU x64 кандидаты. Для
[b12728](https://github.com/ggml-org/llama.cpp/releases/tag/b12728) release
показывает commit `ea72294`, а связанная [SLSA attestation
72223009](https://github.com/ggml-org/llama.cpp/attestations/72223009)
указывает source commit `beb9d49339ee29af52428577103b27a4d6f46d7d`;
subject `llama-b12728-bin-ubuntu-x64.tar.gz` имеет SHA-256
`7c8d787ff15384423d6742a42fad8e7e453d61b94a9c4cd85296e800d538b178`.
Для более нового [b12732](https://github.com/ggml-org/llama.cpp/releases/tag/b12732)
release commit `62d6c8c` расходится с source commit [attestation
72379958](https://github.com/ggml-org/llama.cpp/attestations/72379958)
(`9c003a97ab34a69cc49243f9b02014038205ffae`); subject CPU x64 имеет SHA-256
`bf402879b3c22200f758adc64de3a457c2cb57d179ba1bfe2d66143fb23cb897`.
Официальные release assets и provenance доступны, но tag/source связка не
сходится, поэтому ни один кандидат не заменяет закрытый runtime lock. Архивы
не скачивались и не запускались; Qwen/Ministral/Hy-MT inference не проводился.

### Внутренняя сеть моделей и реальный MADLAD

Исходник MADLAD 0.15.28 сохранён без изменений, SHA-256
`0991d4cbfe69fa6fe516cc14e0dfc636c7bad52d6b7515385e68caeb03878c61`.
Новый узкий [Docker entrypoint](madlad_container_entry.py) подключает его к двум
фиксированным peer-контрактам `qwen:8083/props` и `ministral:8083/props` и
слушает на `0.0.0.0:18099` внутри приватной сети. [Общая точка запуска
llama.cpp](llama_entry.py) проверяет alias/port и слушает на интерфейсе своего
контейнера. OpenAI-compatible API обоих model peers остаётся на `:8083/v1`;
произвольный peer URL не задаётся конфигурацией. Network probe проверяет схему,
порт, DNS hostname и путь по allowlist, отключает proxy из окружения и redirects;
каждый ответ ограничен 64 KiB.

Локальные `test_model_network_adapters.py`, `test_models_lock.py` и
`test_docker_recovery_daemon.py` прошли на snapshot 0.15.28: `29 passed`.
Синтетические тесты отдельно проверяют redirect и отклонение oversized body.
`docker compose config --quiet` и проверка итоговой конфигурации подтвердили
внутреннюю сеть, отсутствие `network_mode` и host-published ports. На VM113
отдельная Docker-сеть с синтетическими peers подтвердила service DNS, `/props`,
`/v1/models` и `/v1/chat/completions`. Затем собран образ
`max-postiz-madlad-e2:0.15.28-internal-8083`
(`sha256:619dc4e01aed1475ccbff3c5f8933320a91a726fea3030b6c86d8671660dfcbb`)
и выполнен один реальный MADLAD inference через
[одноразовый сценарий](run-madlad-network-inference-fixture.sh): журнал зафиксировал
`returned`, `complete=true`, точный alias/contract и четыре утверждённых SHA,
время 19,35 с. Для сборки передавался явный `EDITORIAL_BASE`; Compose сообщил
предупреждение `InvalidDefaultArgInFrom`, но сборка завершилась успешно.
Peer-контейнеры были синтетическими; реальные Qwen/Ministral, сквозная связка
с Postiz, постоянный model router и доставка не проверялись. Временные контейнеры
и сеть удалены; квитанция без исходного текста сохранена на VM113 в
`/srv/max-postiz-e1/integration/models/state-e2-network-8083/requests/7a6b5e95-427e-45ca-be14-e7d8860da7a9/terminal.local.json`.

### Уточнение проверки CPU runtime от 25 ноября

Позднее архив b12711 был безопасно упакован в отдельный образ на VM113:
29 файлов и динамические зависимости прошли hash/ldd проверки, а прямой вызов
`llama-server --version` сообщил build 12711. Это не inference и не снимает
расхождение provenance/tag, поэтому кандидат не допущен к запуску модели.
Проверенный через `gh release view` CPU bundle b12680 имеет тот же класс
расхождения: tag commit `12d47ba2f462439240329b4e34a5e173e3267d66`, provenance
commit `bb692efaa43809dd8584fefddda42a54a9a50846`, несмотря на совпадающий
asset digest и проверяемую подпись. Verifier теперь требует точное булево
`approved_for_execution=true` до чтения архива; текущий lock=false.

Адаптер ограничивает CPU ресурсы (по умолчанию 2 потока, контекст 512, batch
128, ubatch 32, GPU layers 0, parallel 1). Контракты и safety gate прошли
16 локальных тестов. Загрузка pinned Hy-MT Q8 остановлена после того, как
скорость упала до десятков KB/s и оценка превысила сутки; неполный файл
не используется. Фактический Hy-MT/Qwen/Ministral inference остаётся
незавершённым. VM112 оставлена выключенной, VM113 не перезапускалась.

Read-only проверка 25 ноября уточнила причину, по которой reboot test отложен:
на VM113 активны host-службы `max-postiz-madlad-tunnel`, `max-postiz-opencode`,
`max-postiz-translation`, `max-postiz-spelling`, `max-postiz-display`,
`max-postiz-novnc` и `max-postiz-vnc`, а также соответствующие процессы.
Сейчас Docker daemon активен, контейнеров нет. Реальный reboot заденет эти
работающие сервисы, поэтому его не выполняли. Временный ISO переноса runtime
отсоединён от VM113 и удалён с Proxmox; SATA CD-ROM теперь `none,media=cdrom`.

25 ноября ещё раз проверены актуальные E2 адаптеры внутри
`max-postiz-recovery-e2-test:1.0.15` (`sha256:89e4c2a428cfc8d19866b79769b7ba3ac7a23903256f492ee02e2c20815a8f9f`),
поверх E1 package 0.15.28. Контейнер работал с `--network none`, read-only
root, временным `/tmp`, без Docker socket; отобранный набор завершился
`41 passed`. Это отдельные adapter/recovery contract tests, не полный pytest
набор научного пакета: локальная Windows-коллекция использует исходный package
0.15.18 и не находит три модуля 0.15.28, которые доступны только в установленном
образе. Эти зависящие от базы тесты запускались на VM113 в предыдущих database
fixtures; полный объединённый набор здесь не заявляется.

В тот же день повторно прошёл `/srv/max-postiz-e1/integration/run-backup-fixture.sh`
с совпадающим SHA-256 скрипта. `E2_BACKUP_RESTORE_OK`; fixture ответил
`postgresql=passed`, `editorial_api=passed`, `browser_sandbox=passed`,
`synthetic_dispatches=1`, `repeated_dispatches=0`, `external_publications=0`.
Восстановленный dispatch snapshot совпал с исходным, запись `unknown` сохранила
одну попытку. Временные контейнеры/сеть удалены. Тестовый ISO отсоединён и
удалён; VM113 осталась running, VM112 — stopped.


## Локальная повторная проверка E2 — 26 ноября 2026

На изолированной Windows checkout повторно выполнены семь focused E2 unit/contract
наборов с явным `PYTHONPATH` на `data/platform-e0/build-source-20261125/src`;
импорт `max_postiz_agent` подтверждён как версия 0.15.28, результат — 43 passed.
Проверены recovery daemon/boot contracts, Docker proxy/supervisor API, model locks,
llama runtime verifier и network adapters. Это локальные проверки с fake transport,
они не используют Docker socket и не подтверждают поведение контейнеров на VM113.
Полный `test_docker_recovery_daemon_full.py` требует живую синтетическую пару Docker
контейнеров и окружение стенда; локальный Docker Engine недоступен, поэтому full
fixture здесь не запускался. VM113 и рабочие серверы в этой повторной проверке
не изменялись; VM112 не включалась.

### Повторная проверка официального CPU bundle 26 ноября

На официальной странице upstream найден более новый кандидат b12751. Подписанный
release tag показывает commit `532d674`, тогда как SLSA attestation 72410348
связывает bundle с source commit `9c003a97ab34a69cc49243f9b02014038205ffae`.
Attestation содержит Ubuntu x64 CPU subject SHA-256
`d0f565208f8b28b1129e95d723a05e58a6ec97c87f7ca933df8023fa60a274ea`, но tag и
source commit расходятся. Поэтому это проверяемый digest, но не утверждённая для
исполнения сборка; текущий `runtime.lock.json` и запрет запуска не изменены.
Архив не скачивался и не запускался, VM113 не менялась, model inference не
выполнялся. E2 остаётся открытым до появления provenance, которая связывает
точный подписанный tag с артефактом.


### Проверка 26 ноября 2026

Локальная регрессия E2 запущена с `PYTHONPATH`, закреплённым на точном
source/tests snapshot 0.15.28, и `-p conftest`: 43 passed, 3 PostgreSQL tests
skipped без `TEST_DATABASE_URL`; synthetic только. Docker Engine в текущей Windows
среде недоступен (Docker Desktop Linux engine pipe отсутствует), поэтому никакой
контейнер или inference в этой итерации не запускался. VM113 не менялась, VM112
не включалась.

Повторно сверены upstream CPU архивы llama.cpp. Attestation b12711
(https://github.com/ggml-org/llama.cpp/attestations/71965502) подтверждает digest,
но source commit `abca692...` отличается от signed release tag commit `f20c590...`.
Актуальная на 26 ноября b12758 также имеет расхождение: tag commit `5a09582...`,
attestation source `07ba74...`; CPU asset digest находится в официальной
attestation (https://github.com/ggml-org/llama.cpp/attestations/72531814). По
зафиксированному E2 критерию source/tag equality это не утверждённый runtime. Ни
архив, ни модельные веса не распаковывались и не исполнялись; Qwen, Ministral и
Hy-MT inference остаётся открытым.

Повторная проверка GitHub upstream 26 ноября: release b12777 показывает
подписанный tag commit `caea914`, а SLSA attestation 72699160 указывает source
commit `436d7e81ca593e294761428b4fe3d6cafef6800f`; эти значения различаются.
Attestation перечисляет Ubuntu x64 CPU bundle
`llama-b12777-bin-ubuntu-x64.tar.gz` с SHA-256
`15b16eebaaee6beaa652fe7eb8ae7be142d3a364884f8a11d569ba5965717730`.
Подпись tag и наличие digest подтверждены отдельно, но это не удовлетворяет
критерию равенства tag/source commit. Bundle не скачивался и не запускался;
`models.lock.json` не изменён, inference не выполнялся. [Release tag](https://github.com/ggml-org/llama.cpp/releases/tag/b12777),
[SLSA attestation](https://github.com/ggml-org/llama.cpp/attestations/72699160).

### Локальная регрессия после S22 — 26 ноября 2026

На отдельном окружении закреплённого snapshot/package 0.15.28 профильная и
portable E2 регрессия: `438 passed, 11 skipped`. Пропуски — выделенные PostgreSQL
DSN. Исключены только `test_docker_quarantine.py` и
`test_docker_recovery_daemon_full.py`: текущий checkout не содержит их
импортируемый `test_oom_quarantine` fixture module. Эти два PostgreSQL/Docker
integration теста этим локальным запуском не подтверждены. Docker build не
запускался, VM113/рабочие серверы не менялись, VM112 не включалась; реальных
отправок нет.

#### Повторный локальный сбор E2 recovery tests — 29 ноября 2026

Проверено, что штатные recovery fixtures доступны из pinned source snapshot
`data/platform-e0/build-source-20261125`: `pyproject.toml`, version module,
`test_hourly_reserve_controller.py` и `test_oom_quarantine.py` побайтно совпадают
с extracted 0.15.28 snapshot. При запуске с этим snapshot в `PYTHONPATH` и
явным `-p conftest` сфокусированный набор supervisor/recovery/API-proxy/llama
прошёл: **33 passed, 3 skipped, 1 warning**. Все skips — PostgreSQL/Docker integration
tests, так как `TEST_DATABASE_URL` не задан. Это закрывает ошибку сбора фикстур
в локальном запуске, но не проверяет DB-bound тесты, Docker daemon или VM113;
никакие контейнеры и внешние отправки не запускались.

Повторить этот безопасный локальный срез можно командой
`multifunctional-platform/scripts/check-e2-local.ps1`. Runner закрепляет wheel
SHA-256, версию/metadata 0.15.28, байты всех package files относительно wheel и
hashes recovery fixtures. Перед pytest он удаляет из дочернего запуска DSN и
Docker-control environment variables, затем восстанавливает их в текущем
PowerShell процессе. Поэтому DB-bound тесты предсказуемо пропускаются, а команда
не подключается к пользовательской БД или Docker daemon. Отдельный запуск с
фиктивными DSN/control values подтвердил восстановление исходных environment
значений после завершения.

#### Повторный запуск всего E2 набора — 29 ноября 2026

После focused regression тот же штатный runner повторил весь каталог E2:
точные SHA wheel 0.15.28, metadata/installed package version, 205 package files
и оба recovery fixture совпали с закреплённым source snapshot. Результат:
**80 passed, 3 skipped, 1 warning**; все пропуски требуют `TEST_DATABASE_URL`
и отдельного PostgreSQL/Docker fixture. Это offline mock regression, а не
Docker, PostgreSQL, VM113 или model-inference acceptance.


### VM113 container acceptance 26 ноября 2026

Через read-only Proxmox API и QEMU Guest Agent повторно проверены VM112=`stopped`
и VM113=`running`: 12 ГиБ RAM, 2 vCPU; отдельный том 50 ГиБ смонтирован
в `/srv/max-postiz-e1`, свободно 47 ГиБ. Внутри VM113 работает Docker Engine
29.9.0, хотя локальный Docker Desktop на Windows недоступен. У VM113 нет
внешнего IPv4.

В одноразовом тестовом контейнере `max-postiz-recovery-e2-test:1.0.15`
сверены package metadata и импортируемый модуль `max-postiz-agent` — оба
`0.15.28`; pytest — 9.1.1. Архив текущего branch source и contract files с SHA-256
`69285f92936141277d57acba4ef85e7063af1281d66c41fee30005a081472524`
передан на отдельный том; hash проверен повторно на госте. Код смонтирован read-only.
Запуск прошёл с `--network none`, read-only rootfs, временным `/tmp`, удалением
всех capabilities и `no-new-privileges`. Пять E1/S23/C03/C05 файлов тестов: **49 passed,
0 failed, 0 skipped** (2 предупреждения).

После прогона `docker ps` показал 0 работающих контейнеров; VM112 осталась
выключенной. Реальный MAX transport, внешний readback, Compose stack и PostgreSQL
acceptance этим сценарием не проверялись. Локальный redacted runtime receipt
сохранён только в ignored `data/platform-e0/evidence/vm113-e1-s23-20261126.json`.

### Уточнение запуска E2 fixture tests — 26 ноября 2026

Причина исключения была в регистрации фикстур, а не в отсутствии файла:
`test_oom_quarantine.py`, `test_hourly_reserve_controller.py` и их зависимости
находятся в утверждённом source/tests snapshot 0.15.28. Для локального запуска
тестов из этого подпроекта добавьте каталог `tests` и корень snapshot в
`PYTHONPATH` и явно загрузите его `conftest.py`:

```powershell
$env:PYTHONPATH = '<exact-0.15.28-snapshot>\tests;<exact-0.15.28-snapshot>'
python -m pytest -p conftest -q `
  multifunctional-platform/deployment/e2/test_docker_quarantine.py `
  multifunctional-platform/deployment/e2/test_docker_recovery_daemon_full.py
```

Проверка 26 ноября на изолированном venv и snapshot 0.15.28 собрала все три
теста; все три пропущены только потому, что `TEST_DATABASE_URL` не задан.
Это устраняет ошибочную диагностику об отсутствующем helper module, но не
подтверждает PostgreSQL/Docker recovery. Никаких контейнеров, БД или серверов
эта локальная команда не меняет.

### Повторная проверка llama.cpp CPU provenance — 26 ноября 2026

На официальной странице releases самый новый опубликованный на момент проверки
релиз — b12776; его подписанный tag указывает commit `e38ea71`. Официальная
SLSA attestation `72639188` для `llama-b12776-bin-ubuntu-x64.tar.gz` указывает
source commit `b671865c7bd44c8c2d4709b5f707bd55f7f612fd` и SHA-256
`27e18f608c7cd1e2f86d70f91bde4299e795113c0065322f6339cbe5135e79c2`.
Короткий tag commit и полный attested source commit различаются; runtime не
утверждён по действующему критерию source/tag equality. Архив не скачивался,
`models.lock.json` не менялся, inference не выполнялся.

### Повторная проверка последнего CPU bundle b12777 — 26 ноября 2026

Официальный release tag b12777 подписан и указывает на commit
`caea914e9d05153aa32b96a846dca543e7cb16be`. Официальная GitHub attestation
`72699160` включает `llama-b12777-bin-ubuntu-x64.tar.gz` с SHA-256
`15b16eebaaee6beaa652fe7eb8ae7be142d3a364884f8a11d569ba5965717730`, но
указывает source repository digest `436d7e81ca593e294761428b4fe3d6cafef6800f`.
Source digest не равен подписанному release commit. Поэтому b12777 также не
проходит закреплённый `verify_runtime.py` gate; `runtime.lock.json` и
`models.lock.json` не изменены, bundle не скачивался и не исполнялся, inference
не выполнялся. [Release](https://github.com/ggml-org/llama.cpp/releases/tag/b12777),
[attestation](https://github.com/ggml-org/llama.cpp/attestations/72699160),
[signed tag commit](https://github.com/ggml-org/llama.cpp/commit/caea914e9d05153aa32b96a846dca543e7cb16be).

### Local recovery/verifier regression — 26 ноября 2026

С exact application source snapshot 0.15.28 и его `tests/conftest.py` выполнены
`test_docker_api_proxy.py`, `test_docker_recovery_daemon.py`,
`test_docker_recovery_boot.py`, `test_docker_supervisor_api.py`,
`test_llama_runtime_verifier.py` и `test_models_lock.py`: **33 passed**.
Это только локальные unit/contract tests. VM113 read-only inventory через
Proxmox SSH не прошёл authentication (`Permission denied`); незавершённый
PostgreSQL fixture cleanup не проверен, поэтому DB-backed recovery не повторялся.
VM112 и рабочие службы не менялись, реальных отправок не было.

### E2 base image version guard — 26 ноября 2026

Все E2 Dockerfiles (`madlad`, supervisor, recovery-test и llama runtime) теперь
проверяют одновременно импортируемый модуль и distribution metadata `0.15.28`
сразу после `FROM` и до добавления файлов роли. Старый или несогласованный base
image завершает build ошибкой. Static regression проверяет наличие guard и его
порядок относительно первого `COPY`. Полный local profiles + E2 suite на
проверенных source/wheel 0.15.28: **449 passed, 14 skipped** (выделенные
PostgreSQL DSN отсутствуют). Сам Docker build не выполнялся.

### b12649 CPU runtime build — 27 ноября 2026

Официальная GitHub SLSA attestation `70965633` проверена `gh attestation verify`
для `llama-b12649-bin-ubuntu-x64.tar.gz`: SHA-256
`619afdef397198af6f03aa5ed892e5d1cf6e156b2c4183a10ee38d0e04840fe1`, source
commit и подписанный release tag совпадают на
`1f8baae28d096624bd47d33d2d179ec479d47720`. Закреплённый runtime lock разрешает
этот bundle только для изолированного CPU-теста на VM113. Проверены SHA всех
29 runtime-файлов и Debian `libgomp1` (`48fec46bda7f5b1638b9e959889bfbc20491247d402d120bb152687eb48143d7`).

На VM113 образ `max-postiz-llama-runtime:b12649-1f8baae` собран из локального
image ID `sha256:b194237a2792dfd29042aca0247a09c22b95d7583a2a810a0e3279b0bd4112d1`
с BuildKit resource limit 384 MiB/1 CPU и `--network=none`; результат имеет ID
`sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46`.
Compose configuration parse прошёл. Контейнер без моделей завершился ожидаемым
кодом 78 `LLAMA_ARTIFACTS_UNVERIFIED`; это подтвердило hash gate без загрузки
весов и inference. Снимки работающих E3 контейнеров до и после совпали. Локальные
тесты exact 0.15.28: 37 passed (`test_llama_runtime_verifier.py`,
`test_model_network_adapters.py`). Четыре уже переданных MADLAD-файла совпали
с закреплёнными SHA. Весов Qwen/Ministral/Hy-MT на VM не переносили этим шагом;
inference и запуск model services не проводились, общий роутер и live API не
принимались. Docker сообщает предупреждение `InvalidDefaultArgInFrom` для
переменного ARG до его передачи; фактическая сборка использовала проверенный
локальный tag, предварительно сопоставленный с точным image ID.

После сборки отдельные одноразовые контейнеры без model mounts и с `--network=none`
проверили `/runtime/llama-server --version` (exit 0, build 12649, commit
`1f8baae28`), `--help` (exit 0) и `ldd` (все зависимости разрешены, `not found`
нет). Эти команды проверяют бинарник и linkage, но не запускают inference.

### Проверка ответа закреплённой модели

После сверки полного GGUF в госте выполните на VM113
`bash run_llama_completion.sh hy-mt2-7b-q8`, затем аналогичную команду для
`qwen35-9b` и `ministral3-8b-abliterated-k2200`. Запускайте по одной модели.
Скрипт проверяет образ, размер и SHA-256 из models.lock.json, доступную память
и монтирует один файл весов для чтения. Штатный entrypoint повторно сверяет
бинарник и веса. У контейнера нет внешней сети. После готовности listener
получает один синтетический запрос на loopback. В закрытом каталоге VM113
остаются намерение запроса, ответ, число токенов, время и диагностика контейнера.
Если после запроса ответ потерян, проверьте этот каталог перед повтором.
Код 75 до запуска означает, что требуется освободить память на тестовой VM.

### Hy-MT2-7B на CPU VM113

27 ноября 2026 года `run_llama_completion.sh hy-mt2-7b-q8` запустил на VM113
закреплённый llama.cpp b12649. После проверки полного файла весов внутри гостя
контейнер на `--network none` получил один запрос через свой localhost.
Для исходной фразы «The sky is blue.» API вернул «Небо синее.».

| Параметр | Проверенное значение |
|---|---|
| Размер GGUF | 7 981 928 896 байт |
| SHA-256 GGUF | `58b3ad55dd6f6fa08c695cddc34fb5f8f708a844f78ae10508071914b0ed67c0` |
| ID образа | `sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46` |
| Токены | 18 входных, 8 выходных, finish_reason=stop |
| Время запроса после готовности сервера | 4,268 с |
| SHA-256 request.intent | `d2eadb03af65431bd7870de4e744f1392ca2922ff198761597a262eceaec9a10` |
| SHA-256 completion.json | `20ca58494ed7163da9c20323303f1cb1786873144b8468de686a0014a19a1e91` |

Перед запуском остановлены 12 тестовых контейнеров Postiz, Temporal и
Elasticsearch четырёх редакций. Проверяющий процесс завершился с кодом 0;
Docker зафиксировал OOMKilled=false. Для одновременной работы четырёх полных
стеков с моделью и для редакционной оценки длинных текстов нужны другие прогоны.

### Доступ к весам и готовность Compose-сервиса

В `QWEN_ASSETS`, `MINISTRAL_ASSETS` и `HY_ASSETS` укажите родительские
каталоги проверенных файлов `model.gguf`. Compose монтирует только файл
выбранной модели, read-only. Родительский каталог на хосте может иметь
режим 0700, а сам файл должен быть читаемым для UID процесса контейнера.
SHA-256 бинарника и каждого GGUF закреплены в Compose. Docker проверяет
готовность через HTTP, включая начальный период для загрузки весов.

На VM113 для сервиса `legacy-translation` прошли штатный `compose up --wait`
и чтение из независимого контейнера той же внутренней сети: GET /health
вернул ok, GET /v1/models вернул ровно hy-mt2-7b-q8. На хосте порт не
публиковался. Сервис остановлен после проверки. Квитанция реального перевода
выше получена отдельным одиночным запросом.

### Qwen3.5-9B на VM113

В том же окне E2 испытан CPU-сервис `qwen35-9b` на b12649. Размер файла —
5 627 045 216 байт; SHA-256 в гостевой ОС
`19fadda28b2f4bd939fb4590db978acf8f0d6da274ac7ea8f7f2cdc92f1470a4`.
На вопрос «What color is grass?» сервис ответил «Green».
После готовности HTTP-сервера запрос занял 2,363 с, 25 входных токенов,
2 выходных, finish_reason=stop. SHA-256 JSON-квитанции
`34ed7d1a98732055e401618885b403a178fd6de69883c00278da535e02634493`.

Перед удалением контейнера проверяющий скрипт прочитал счётчики cgroup v2.
Пик учтённой памяти группы — 7 237 656 576 байт. Процесс модели имел
VmHWM 7 838 120 КиБ. Метрики имеют разные области учёта. Счётчик max достиг
1030; ядро доходило до ограничения памяти контейнера, oom и oom_kill остались 0.
Запуск закончился с кодом 0. Латентность и память относятся к этому короткому
запросу и выбранному контексту модели.

### Размещение CPU-моделей на VM113, 27 ноября

Все три файла GGUF размещены на отдельном томе VM113. Для каждого в гостевой
ОС прочитан полный файл и проверен SHA-256 из models.lock.json. Бинарный
образ llama.cpp b12649 общий для трёх сервисов. Параметр vm113_staged
относится к этим файлам на тестовом томе. Разрешение на эксплуатацию моделей
в рабочем контуре оформляется отдельно.

Для проверки одного сервиса из независимого контейнера используйте
`bash check_llama_compose.sh qwen`, `bash check_llama_compose.sh ministral`
или `bash check_llama_compose.sh legacy-translation` в окне тестов VM113.
Каждая команда создаёт собственный проект Compose, проверяет доступную RAM,
запускает один сервис и читает /health и /v1/models по его DNS-имени.
Результат сохраняется в новом каталоге e2-compose-smoke.* на тестовом томе.
Контейнеры и внутренняя сеть этого запуска удаляются по завершении.

### Результат Ministral на VM113

Первый запрос при контексте 512 вернул HTTP 400. Шаблон модели занял 550
токенов, сервер отклонил запрос до обработки. Пустая квитанция и журнал
сохранены. Для сервиса Ministral и одиночного испытания установлен контекст
1024. Второй запуск на тех же весах вернул «Yellow.» на вопрос о цвете
спелого лимона. Вход 550 токенов, выход 3, finish_reason=stop, время
после готовности сервера 37,692 с. Пик cgroup 3 829 317 632 байт, VmHWM
8 754 364 КиБ, счётчики oom и oom_kill равны нулю. Измерения относятся
к одному короткому запросу. Хеши квитанций трёх моделей находятся в
models.lock.json в поле vm113_synthetic_completion соответствующего артефакта.

Оба сервиса прошли Compose-проверку из независимого клиента на VM113:
qwen вернул qwen35-9b, ministral вернул qwen25-coder-7b. Оба вернули ok
на /health при закрытом порте хоста. При этой проверке обнаружено, что
предыдущий тест legacy-translation оставил принадлежащие ему контейнер и
сеть: обычный compose down исключил сервис профиля legacy. Их удаление
проверено по метке проекта. Новый скрипт явно включает legacy при остановке
и проверяет отсутствие контейнеров и сети. Замеры предыдущих запусков
Qwen/Ministral описывают cgroup модели, а не всю VM в эксклюзивном режиме.

### Общий CPU-маршрутизатор Qwen и Ministral для новостного стенда

`compose.llama-router.yaml` запускает проверенный b12649 с двумя смонтированными
GGUF и одним слотом загрузки. Перед запуском проверяются оба SHA-256, размеры,
состав каталога моделей и хеш исполняемого файла. Клиент использует
`http://llama-router:8083/v1` во внутренней сети. Через 10 секунд простоя
включается штатный сон. Состояния моделей опубликованы в `GET /models`.
[Протокол закреплённой версии llama.cpp](https://github.com/ggml-org/llama.cpp/blob/1f8baae28d096624bd47d33d2d179ec479d47720/tools/server/README.md#sleeping-on-idle).

Для совместного запуска с MADLAD объединить `compose.models.yaml`,
`compose.llama-router.yaml` и `compose.madlad-router.yaml`. Последний файл
подключает проверенный исходный шлюз и заменяет только чтение состояний
соседних моделей. Переводчик допускает работу, когда найдены обе ожидаемые
модели и у каждой состояние sleeping или unloaded без признака ошибки.
Проверки объёма памяти, веса, журнал запроса и контроль во время перевода
выполняет штатный код 0.15.28.

27 ноября на VM113 проверен совместный запуск в отдельной внутренней Docker-сети.
При исчерпании стандартного пула Docker использована свободная сеть /28 через
`LLAMA_INTERNAL_SUBNET`. Реальный каталог показал обе модели unloaded, и клиент
в контейнере MADLAD прочитал это состояние и получил HTTP 200 от своего шлюза.
SHA-256 квитанции
`e300d1efab1a4b287f7d66e324dfd001268d4f8fd6a600d6e0771d43a11a2563`.
Для измерения полного сценария используется
[запуск новостного стенда](../e8/run_news_model_fixture.sh) в фазах setup/run.
Первая фаза создаёт три новые тестовые БД, сохраняет наблюдения одного RSS и
выдаёт разрешение на один час. Вторая использует обычную команду
`soak_news_prepare.py --pinned-models`, сохраняет решение и счётчики материалов,
черновиков и dispatch. Повтор по занятому часовому разрешению требует сверки.

### CPU runtime b12649: версия и ограничения inference


На VM113 в изолированном контейнере проверены `llama-server --version`
(`build 12649`, commit `1f8baae28`) и зависимости `ldd`; отсутствующие
библиотеки не обнаружены. Образ runtime имеет immutable ID
`sha256:22db9ee2c672f50447a19b1792f7bd0ac64f4d9ef86c7197664efd2a9cdb4f46`.
Проверка версии и загрузки библиотек не является проверкой генерации текста.

Ранее на VM113 завершены отдельные синтетические CPU completion для Hy-MT,
Qwen и Ministral с полными GGUF и проверкой закреплённых SHA-256; результаты,
включая intent/completion hashes, перечислены выше и в `models.lock.json`.
Это доказывает только одиночные короткие запросы на тех снимках, а не длинную
редакционную генерацию, совместную нагрузку или готовность всего E2.

В новом срезе capacity observer от 28 ноября `MemAvailable` была около
7.44 GB. Она ниже штатного порога повторного запуска Qwen
(7,774,528,864 bytes) и Hy-MT (>10 GB); gate обходить нельзя. Новые inference
в этом окне не запускались. E2 остаётся открытым по reboot recovery,
сквозному пути приложения через общий router и прочим критериям этапа.

`models.lock.json` сохраняет `inference_approved=false`: это не отменяет
одноразовые synthetic receipts выше, а фиксирует отсутствие общего допуска
model pins к эксплуатации. Поле является состоянием аудита lock; оно не
описывает, выполнялись ли ограниченные synthetic completions.

### Локальная регрессия E2 — 29 ноября 2026

На закреплённом `data/platform-e0/venv-0.15.28` и source snapshot
`data/platform-e0/build-source-20261125` полный набор `deployment/e2/test_*.py`
завершился: **80 passed, 3 skipped, 1 existing Starlette warning**. Пропуски —
три PostgreSQL/Docker recovery сценария без disposable `TEST_DATABASE_URL`;
фикстуры загружены штатно из exact 0.15.28 snapshot. Docker и VM113 не запускались.
Это source-level regression, не runtime recovery acceptance.

### E2 runner current-worktree follow-up — 29 November 2026

`multifunctional-platform/scripts/check-e2-local.ps1` now uses this checkout's
`.venv` and adds the pinned source snapshot's `src` plus `tests` directories to
`PYTHONPATH`. The runner verifies the approved 0.15.28 wheel SHA, installed
metadata/import version, all 205 package file bytes and two recovery-fixture pins,
then clears DSN/Docker-control variables only for the test process and restores the
caller environment. The current-worktree run completed **80 passed, 3 skipped,
1 Starlette/httpx warning**. All skips require a disposable PostgreSQL/Docker
fixture; native recovery, VM113 runtime and inference remain unverified.

### Windows PowerShell verifier argument regression — 29 November 2026

The exact-wheel verifier now runs from a temporary UTF-8 Python file with Python
safe-path mode (`-P`) instead of passing multiline source through `python -c`;
Windows PowerShell had stripped quotes from that native-command argument, and
putting the script under shared temp without `-P` could allow import shadowing.
The file is removed in `finally`.
`test-check-e2-local.ps1` creates an isolated temporary checkout with the pinned
0.15.28 wheel and a pytest failure stub. With ambient `PYTHONPATH`, `PYTHONHOME`
and `PYTHONSAFEPATH` cleared for the import probe, a negative control confirms
that the decoy `zipfile.py` loads without `-P`; with `-P`, the imported module is
confirmed to be the standard-library `zipfile`. The runner's temp root is checked
to match the decoy directory. The harness checks
pytest exit 23, all DSN/database/Docker/recovery environment classes, initially
absent variables, pinned `PYTHONPATH`, and caller environment/location restore. A
second run corrupts only the disposable source fixture and verifies verifier exit
1 also restores every tracked variable and removes its temporary script. Both
runner regressions and the canonical E2 suite passed: **80 passed, 3 skipped, 1
existing warning**.
The skipped cases require a disposable PostgreSQL/Docker fixture. No Docker,
PostgreSQL service, VM113 or external destination was used.

### E2 candidate context read-back and suite update — 29 November 2026

The isolated OpenCode 2.4.2 context was assembled from the approved
`data/platform-e0/source-snapshot.zip` and the npm Linux x64 baseline artifact.
The source snapshot SHA-256, wrapper, Dockerfile, `.dockerignore` and archive
SHA-512 match `candidate-2.4.2/runtime.lock.json`. The E2 runner was repeated on
the exact 0.15.28 wheel after adding the candidate-context suite: **86 passed,
3 skipped, 1 existing Starlette/httpx warning**. The skips require a disposable
PostgreSQL/Docker fixture; local Docker Linux daemon is unavailable. The ignored
context was not built or started; 2.0.17 remains the accepted runtime and
VM113/runtime A/B is pending after D12.

The candidate's `package/bin/opencode` member was separately streamed from the
pinned npm tarball without extraction or execution. Its SHA-256 equals the lock,
and its ELF header identifies 64-bit little-endian x86_64. This validates artifact
bytes/architecture only; it does not establish that the process starts or that
its API is compatible.

### E2 candidate lock trust and atomic context publication — 29 November 2026

Before parsing metadata, `build_candidate.ps1` verifies the exact
`runtime.lock.json` SHA-256 against a pin outside the context. The regression
jointly changes the lock and Dockerfile and confirms rejection before Docker is
contacted. Context creation uses a sibling staging directory and an exclusive
publish lock; final publication uses no-replace semantics (`renameat2` on Linux,
Windows `os.rename`). Existing paths, dangling symlinks, interrupted staging,
malformed archives, missing/duplicate binary members, digest and ELF mismatch
fail closed. Focused candidate tests: **17 passed, 1 symlink-capability skip**;
exact 0.15.28 E2 suite: **97 passed, 4 skipped, 1 existing warning**. The skips
are three missing disposable PostgreSQL/Docker fixtures plus Windows symlink
capability. The pinned real inputs assembled successfully into context-r5. No
Docker image or binary was run; runtime and VM113 acceptance remain open.
If the process is killed outside Python cleanup, the exclusive reservation and
staging directory can remain. Treat the next `OUTPUT_LOCKED` as a reconciliation
gate: verify no builder is active before removing that exact stale lock/staging
path; the helper never deletes them automatically.

### OpenCode 2.4.2 candidate provenance — 29 November 2026

An isolated candidate context now exists under
`opencode-runtime/candidate-2.4.2/`. npm registry signatures for the CLI and
Linux x64 baseline were verified; the baseline tarball's SHA-512 matched the
SLSA subject, and `gh attestation verify` accepted the Sigstore bundle with the
exact repository, signer workflow, source ref/commit and hosted-runner policy.
The candidate pins the 0.15.28 source snapshot and keeps the accepted 2.0.17
image and every existing runtime pin untouched. Its image was not built: the
Windows Docker Linux daemon is unavailable. `runtime_accepted=false` and
`production_eligible=false`; `/api/info`, native generation, tool denial, no
egress/redirect, per-profile token isolation, lost-response `unknown`, NEWS RU
and recipe compatibility remain unverified. Run those only in an isolated
post-D12 VM113 window with synthetic providers and no sends.

### OpenCode 2.4.2 offline preflight hardening — 30 November 2026

The isolated candidate builder now checks the exact npm package name, version,
OS and CPU from `package/package.json`, and proves the npm `integrity` string
encodes the same locked tarball SHA-512. Its PowerShell preflight explicitly
requires `candidate_only=true` and `runtime_accepted=false` in addition to the
locked 0.15.28 agent, 2.4.2 runtime and base image. The candidate-context suite
passes 23 tests; one Windows symlink case is skipped because the filesystem
does not permit symlink creation. Ruff lint passes. Docker build and runtime
were not run. A new GitHub attestation download attempt timed out at the API;
the prior recorded verification remains the provenance evidence.

The latest isolated runner regression adds a fake Docker CLI and exercises the
candidate helper's successful `--network=none` command, existing candidate-tag
refusal, failed build propagation and root-layer prefix rejection without a
daemon. The suite now passes **27 tests** with one Windows symlink skip. This
only validates the helper's decisions; it does not build the image or accept
runtime behavior.

### OpenCode candidate build receipt and smoke hardening — 30 November 2026

The 2.4.2 candidate build helper now requires a new, exclusive local receipt path. On success it writes a receipt bound to the candidate image ID and locked tag, exact E1 base image, runtime lock/Dockerfile hashes, npm and binary pins, verified base layer prefix, and explicit candidate-only/runtime-unaccepted flags. The smoke runner requires this receipt, verifies its hash and fields, and confirms the candidate tag resolves to the same image ID before execution. Its acceptance manifest retains the build-receipt SHA-256.

Containers carry a unique run label. Cleanup reconciles exact generated names and validates run label and image before removal. If Docker may have created a container but the CLI did not return its ID, the runner records an unresolved cleanup receipt and exits unsuccessfully. The lost-generation-response check now validates bounded journal files, exact intent/model/prompt, create-body hash and session binding, session/prompt binding, and unresolved generate failure; empty placeholders do not pass.

The focused local suite reports **35 passed, 1 Windows symlink-capability skip**. No Docker daemon, candidate image, VM113 or network service was used. This closes local harness regressions only; runtime A/B remains pending the D12 window.


### E2 smoke isolation and finalization — 30 November 2026

The smoke runner now has a standalone, bounded build-receipt verifier. The operator supplies the SHA-256 printed separately by the builder; the receipt remains unsigned and does not authenticate its producer. Candidate and probe have separate writable runtime mounts. Only the candidate's loopback access file is copied into the probe mount, so candidate cannot write the probe journal. Run/role labels and exact generated names bind cleanup. The acceptance manifest is created only after cleanup and state comparison succeed; unresolved cleanup leaves no acceptance file. Paths with commas are rejected before Docker mount parsing.

Focused E2 tests now pass 46 cases with two Windows symlink-capability skips. Tool-denial attempt, redirect handling, profile-token isolation and real Docker interruption/cleanup still require runtime acceptance.


### E2 unknown-journal negative coverage — 30 November 2026

The 0.15.28 probe now rejects duplicate JSON keys in each journal object. Focused negatives cover request/model/prompt and session mismatch, create status/body hash/size/session-ID mismatch, failure status/session/prompt mismatch, duplicate keys, malformed or oversized files, response evidence, missing/extra/multiple journal directories, and symlink evidence. The runner and runtime lock pin the exact updated probe SHA. Tests: **67 passed, 3 Windows symlink-capability skips**. No candidate runtime, Docker, VM113 or external endpoint was run.

### E2 exact offered tool schema — 1 December 2026

The candidate probe admits only the pinned `webfetch` contract: required
unconstrained string URL, optional exact format enum/default, and optional
numeric timeout in `(0, 120]`. Explicit `additionalProperties` and added URL,
format, or timeout constraints are rejected; descriptive schema metadata is
allowed. Only the tool-item keys `type`/`function` and function keys
`name`/`description`/`parameters` are admitted. Regression cases cover extra
item/function keys, URL `minLength`/`pattern`, changed format
default/constraints, changed timeout bounds/`multipleOf`, a boolean bound, and
`additionalProperties` true/false. Local checks do not replace Docker/runtime
acceptance.

### CPU allocation for an isolated rehearsal

The router defaults to a Docker quota of two CPUs and two llama.cpp threads.
For an isolated model rehearsal, `LLAMA_ROUTER_CPUS` also accepts 4 or 6
after checking the guest has that capacity. The same value sets the quota
and thread count. The entry point rejects other values before opening model
artifacts. The model digests, one resident slot and 7 GiB container limit
stay pinned. Confirm the selected quota on the isolated VM before measuring
latency.

The router defaults to a 4,096-token context.
`LLAMA_ROUTER_CONTEXT_TOKENS=6144` selects the larger bounded context for
an isolated rehearsal. The entry point rejects other values before opening
the models. Keep the 7 GiB container limit and one resident slot. Measure
container memory and check for truncation during the new rehearsal.

### Локальная регрессия и проба памяти, 6 декабря 2026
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

### Сравнение контекста на VM113, 6 декабря 2026

Последовательные прогоны 0.15.28 на одной синтетической новости
из 2230 символов использовали те же веса, инструкции, два CPU,
один резидентный слот и лимит 7 ГиБ. По SHA-256 исходный текст целиком
присутствовал в запросах подготовки и независимого ревью в обоих прогонах.
LLama-router зафиксировал ноль усечений во всех десяти запросах.

| Контекст | Полное время | Пик cgroup, байт | События max | Независимое ревью |
|---|---:|---:|---:|---|
| 4096 | 905,493 с | 7 516 205 056 | 10 683 | accept |
| 6144 | 893,896 с | 7 516 192 768 | 10 968 | accept |

4096 хватило для этого материала. Максимальные измеренные входы составили
2480 и 2481 токен соответственно. Оба прогона достигли лимита памяти без
OOM, поэтому уменьшение контекста не подтвердило экономию пикового бюджета.
Один последовательный прогон на вариант не подтверждает преимущество по
скорости. Боевые настройки модели сохранены. Отправок не было.
Квитанция в `data/check-runs/news-ru-vm113-context-ab-status.json`.
