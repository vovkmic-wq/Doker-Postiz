# D12: окно независимого наблюдения VM113

Дата: 27 ноября 2026, Europe/Moscow. Процедура предназначена для непрерывного наблюдения во время E3/finance и тестовых стеков. Она ничего не выключает, не приостанавливает и не меняет на VM113, VM112 или гипервизоре. Не запускайте контролируемый отказ в этом окне.

## Повторное окно на OMV — 1 декабря 2026

Первый Windows-журнал сохранён целиком. В нём 2161 запись, из них 2155
успешных проб и шесть `probe_unavailable`; отдельно отмечен
`observation_gap` в записи 1966. SHA-256 закрытого JSONL —
`ce7e559af0a97b993fbb6580c51cdf8f4f3ab821f4355e23999269892525ff56`.
События Windows подтверждают выход ноутбука из сна перед двумя длинными
разрывами. Причина остальных четырёх недоступных проб не установлена.
Строгий разбор отклоняет этот журнал как непрерывное окно.

Внешний [адаптер OMV](omv_d12_capacity_observer.py) использует проверенный
ключ хоста Proxmox и QGA для чтения метрик VM113. Гостевой скрипт находится
в `/srv/max-postiz-e1/d12-monitor-20261128-59db1c08/guest_capacity.py`,
SHA-256 `fe791352ad9caf40d772a4af5c7dab4d5dccdc8872ba77b13ca5ce9c6274245a`.
В JSONL сохраняются коды причин и время этапов route, TCP, SSH/QGA,
QGA exec и разбора гостевого ответа. Сырые ошибки и учётные данные
не записываются. Отказ пробы остаётся видимым в текущем слоте.
Короткая проверка на OMV дала две успешные пробы. Две пробы с намеренно
неверными тестовыми данными для входа вернули `pve_ssh_auth_denied`.
На OMV использована действующая учётная запись Proxmox с административными
правами. Команды адаптера ограничены чтением, отдельной роли Proxmox для
наблюдателя пока нет.

Неудачная SFTP-подготовка оставила пустой manifest в отдельном каталоге
без активной службы. Новый manifest записан в новом приватном каталоге
с поддерживаемым SFTP режимом записи. Активирован один сборщик
`d12-vm113-capacity-20261201-043009.service`. Первая успешная проба
зафиксирована **1 декабря в 07:30:55 МСК**. Плановое окончание —
**4 декабря около 07:31 МСК**. Запланировано 2161 наблюдение через 120 секунд.

Путь к журналу на OMV:
`/var/lib/d12-vm113-monitor/runs/d12-vm113-omv-20261201T043009Z/vm113-capacity.jsonl`.
Манифест `manifest.json` лежит в том же каталоге.
Состояние службы можно читать через `systemctl show`, прогресс — по номеру
и времени последней полной записи JSONL. По завершении нужно сверить журнал
с утверждёнными порогами, журналом Proxmox, watchdog и фактическим составом
нагрузки. Это окно собирает телеметрию ресурсов. Полная приёмка D12/A22 открыта.

Действующее окно запущено с адаптером SHA-256
`f8e1bafbf045e8fdf71428089606f3e006bfdb56d525e2160d8c93afcaa7ac78`.
Этот адаптер отсчитывает интервалы от начала первой пробы. После закрытия
журнала проверяйте фактическую длительность между первой и последней
записями. Если она меньше 259200 секунд, сохраняйте результат как
`CAPACITY_WINDOW_DURATION_TOO_SHORT`.

В локальной версии для будущих окон отсчёт следующих проб начинается
после завершения первой. Это устраняет потерю длительности из-за разницы
в задержках проб. Проверка реальных UTC отметок, разрывов, идентичности
гостя и ресурсных порогов остаётся обязательной.

## Сверка почасовой нагрузки NEWS RU по A22-N

У первого релиза NEWS RU своё непрерывное 72-часовое окно по разделу 10.1 ТЗ.
До запуска сохранить отдельный манифест стенда, времени, нагрузки, версий,
порогов ресурсов и часовых дедлайнов. Внешний наблюдатель собирает D12
в том же интервале и сверяет журнал с состоянием гипервизора, watchdog,
очередями, диском, памятью и точными квитанциями редакционного цикла.
Агент 0.15.28, синтетические входы и адресаты, MADLAD выключен.
Проверять один полный цикл на час и обе цели по одной ревизии для каждого
из 72 часов. Зафиксировать ноль вызовов перевода, причины отклонений и
отсутствие повторных отправок. Подтверждение этой нагрузки оформляется
отдельно от проверки смешанного журнала ниже.

Контроллер и проверка журнала принимают явный режим `--news-russian`.
Контроллер требует ровно профиль `news`, а для каждой подготовленной
ревизии — независимое ревью, ноль вызовов перевода и отключённый MADLAD.
В закрытом журнале проверяются все 72 часа и по две цели с номером
той же ревизии. Этот результат проверяет почасовую нагрузку. Полная
приёмка требует сверки с внешним D12 и порогами из манифеста стенда.

План пилотной нагрузки использует два источника. В каждом часе поступают
первичный материал, его зеркало и три отрицательных языковых примера.
После учёта зеркала должно быть четыре уникальных наблюдения. Для отчёта
о сборе передай `--news-russian --russian-worker-fixture`.

На VM102 Inspur для отдельной приёмки подключён тестовый диск 50 GiB
и смонтирован ext4 в `/srv/max-postiz-e1`. Разовый read-only запрос
через Inspur QGA 1 декабря в 22:53:02 МСК подтвердил устройство `8:16`,
49 820 405 760 свободных байт, 3 276 788 inode и OOM=0. Это проверка
тома и маршрута QGA перед запуском. Начало 72-часового окна фиксируется
после запуска почасового цикла и внешнего наблюдателя.

### Фактическое состояние A22-N: read-only сверка 1 декабря 2026 года

Это отдельный стенд VM102, его пробы не относятся к действующему D12 VM113
на OMV и не засчитываются в его журнал. Read-only SSH 1 декабря подтвердил
UUID тома `7d98e85c-89b0-427d-a602-e6918991106c`, 38 554 636 288 свободных
байт, 3 276 781 свободный inode и ноль запущенных контейнеров. Все пять
закреплённых image ID из `a22n-runtime-image.lock.json` присутствуют в Docker
image store; локальная квитанция переноса и проверки также сверена.

Внешний `a22n_external_observer.py` пока только локальный код: закреплённый
SHA identity-файла намеренно пуст, поэтому запуск закрыт до проверки
действительного SSH identity и его независимого deployment receipt. Проверка
гостя показала, что `/srv/max-postiz-e1/a22n/guest_capacity.py` ещё не
установлен. Следовательно, действующей внешней пробы A22-N нет. Код
наблюдателя и гостевой сборщик сначала нужно безопасно развернуть и проверить
в короткой репетиции; только после read-back workload, Compose, метрик и
синтетических read-back целей можно начинать новое 72-часовое окно.
Состояние OMV/VM113 не менялось.

Порядок допуска теперь описывается шестью отдельными фазами. (1) Сначала требуется
reviewed immutable prestart lock: exact UI/API/support output image IDs,
source/artifact hashes, canonical merged Compose, per-service security/mount/network/
ports/resource policy. Этот lock описывает входы/ожидаемую конфигурацию, но не
утверждает, что контейнеры созданы или запущены. (2) Статический candidate plan
остаётся non-executable. (3) Для точного isolated VM102 Compose project и
test-volume может быть отдельно выдана одноразовая authorization, hash-bound к
lock/merged-Compose, exact argv, VMID/project, UUID тома и allowlists services/
images/internal networks, с уникальным одноразовым ID, только на
`docker compose create --pull never --no-build`.
Collectors/workers/senders выключены. Не запускаются
services, модели, observer, feed или journal и не возникают эффекты на действующий
D12 VM113 или VM112. (4) После такого create разрешён только read-only inspect
остановленных containers/networks/volumes и сравнение resolved IDs, image IDs,
mounts и Compose config с lock. (5) Отдельная одноразовая hash-bound authorization
нужна для synthetic rehearsal с синтетическими источниками/адресатами и сбором
runtime read-back. (6) Только после independent review prestart lock и всех
create/inspect/rehearsal receipts, runtime evidence и observer deployment receipt
можно отдельно разрешить executable 72h plan; executable allowlist остаётся пустым,
пока не существуют точные approved pins/receipts.

Этот двухфазный (create-only и затем rehearsal) контракт ещё требует изменений кода
и фактических pins/receipts. На дату записи prestart lock не утверждён, plan
non-executable, а runtime-фазы create/inspect/rehearsal/72h не запускались.
Read-only archive/image/config проверки и local tests 1–2 декабря — только подготовка;
они не запускают сервисы и не меняют действующий D12 VM113 сбор. VM112 остаётся
выключенной. Не трактовать этот документ как разрешение на запуск или runtime
acceptance.

Действующий сбор VM113 продолжается. На одной изолированной VM Inspur
можно пройти весь интервал отдельно с собственным внешним наблюдателем
и конфигурацией, близкой к целевой. Для приёмки выбирается полный результат
одного стенда с его манифестом и квитанциями. Часы между стендами не складываются.

## Сверка почасовой нагрузки A22

После завершения смешанного прогона передайте закрытый JSONL контроллера
и SHA-256, отдельно сохранённый при получении журнала:

```sh
python3 verify_soak_workload.py --journal "$JOURNAL" --expected-sha256 "$JOURNAL_SHA256"
```

Проверка требует 72 полных часа, по пять стадий каждого из четырёх профилей
в каждом часу, достаточную долю своевременных поступлений и отдельные
результаты чтения двух синтетических адресатов. Проверяются точный черновик
и отсутствие повторно использованных идентификаторов черновиков, отправок
и сообщений в пределах каждого транспорта. Для каждого read-back он требует
ревизию, SHA-256 снимка и текста. Для trend-media оба транспорта должны
подтвердить один и тот же SHA-256 медиа.
Поздние события, пропуски и сообщения об отказах делают журнал непригодным
для подтверждения покрытия. В полном отчёте ожидаются 288 материалов
и 576 подтверждений синтетических доставок.

Результат сверяется с отдельными журналами ресурсов, API, очередей,
watchdog и статуса Proxmox в том же интервале. Проверка журнала контроллера
сама по себе оставляет `full_a22_acceptance=false`.

## Что уже доказано

- История фиксирует внешний первый guest capacity sample VM113 и отдельное синтетическое `observed → probe_unavailable → observed`. Для синтетической последовательности гипервизор не останавливался.
- Исторические Proxmox/QGA записи сообщают, что VM113 была `running`; это отдельные снимки. Нет сохранённого реального перехода VM113 `stopped/unavailable/running`, коррелированного по времени с гостевой телеметрией и health watchdog.
- `capacity_observer.py` проверяет ответ команды, запущенной наблюдателем в госте, и сохраняет `observed`, `probe_unavailable` или `invalid_sample`. Недоступность probe — потеря наблюдения, а не доказательство, что VM остановлена.
- `monitor_watchdog` делает bounded GET health endpoint и оценивает актуальность app heartbeat. Он не читает состояние VM у гипервизора. Watchdog `healthy` также не подтверждает, что гостевые ресурсные счётчики доступны.
- `TECHNICAL_SPEC.md` D12 требует монитор вне VM. `docs/ANDROID_MAX_MONITORING.md` пока отмечает, что отдельный внешний наблюдатель не развёрнут. Процедура ниже готовит доказательства и не объявляет D12 принятым.

Локально установленная для этой процедуры среда подтверждена как `max-postiz-agent==0.15.28`; reference source snapshot `data/platform-e0/source-snapshot.zip` содержит `monitor_watchdog.py` с SHA-256 `89b40e6a02396298418b2d2d9bec4a861d905f0588934e4f1a8005c09e2631da`. Другие версии агента использовать нельзя.

## Наблюдение без отказа

Проводите окно на независимом monitor host вне VM113. Гипервизорный probe должен идти отдельным read-only каналом к Proxmox, гостевые метрики — через `capacity_observer`, а прикладное состояние — через watchdog. Храните три журнала в отдельном закрытом и игнорируемом каталоге. Не помещайте туда ключи, заголовки авторизации или полные ответы API.

1. На Linux monitor host заведите SSH alias с проверенным host key и read-only доступом к Proxmox; проверка только выполняет `qm status 113` на гипервизоре:

   ```sh
   ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "$PVE_READONLY_TARGET" 'qm status 113'
   ```

   Повторяйте команду раз в минуту, записывая только UTC timestamp наблюдателя, `vmid=113`, распознанное `running`/`stopped` или `probe_unavailable`, exit code и идентификатор узла. Не сохраняйте сырые ошибки SSH. Если команда не отвечает, гипервизорный статус неизвестен; timeout нельзя преобразовывать в `stopped`.

2. Для гостевых ресурсов используйте `capacity_observer.py` с новой JSONL-целью. При доступном гостевом SSH штатный вариант:

   ```sh
   python3 multifunctional-platform/deployment/e8/capacity_observer.py \
     --output "$PRIVATE_DIR/vm113-capacity.jsonl" --count 4321 --period 60 --timeout 20 -- \
     ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "$VM113_READONLY_TARGET" \
     python3 /srv/max-postiz-e1/d12-monitor-20261128-59db1c08/guest_capacity.py /srv/max-postiz-e1
   ```

   В текущем срезе гостевой SSH/NIC не подтверждён. На этой Windows станции проверен QGA bridge `data/platform-e3-transfer/vm113.py`; ниже команда запускает только `guest_capacity.py`, пишет новый приватный журнал и не передаёт credential в аргументах:

   ```powershell
   $Py = 'data/platform-e0/venv-0.15.28/Scripts/python.exe'
   $Out = 'data/check-runs/d12-vm113-capacity-72h.jsonl'
   New-Item -ItemType Directory -Force -Path 'data/check-runs' | Out-Null
   & $Py multifunctional-platform/deployment/e8/capacity_observer.py `
     --output $Out --count 2161 --period 120 --timeout 70 -- `
     $Py data/platform-e3-transfer/vm113.py exec `
     python3 /srv/max-postiz-e1/d12-monitor-20261128-59db1c08/guest_capacity.py /srv/max-postiz-e1
   ```

   Это 72 часа с интервалом 120 секунд; значения swap включатся, если текущая гостевая версия `guest_capacity.py` их возвращает. Внутренний timeout QGA helper — 60 секунд, внешний timeout меньше периода. При переносе на отдельный Linux monitor host используйте SSH-вариант выше либо отдельный уже проверенный QGA adapter; не копируйте credential-файл в исходный репозиторий. QGA bridge с локальным credential-файлом годится для этой станции, но сам по себе не доказывает, что monitor уже развернут на отдельном OMV/monitor host.

3. На monitor host с агентом 0.15.28 снимайте прикладное состояние раз в минуту без уведомлений и отправок:

   ```sh
   monitor-agent --root "$MONITOR_ROOT" watchdog-once \
     --url "$VM113_HEALTH_URL" --instance "$EDITORIAL_INSTANCE_ID"
   ```

   Сохраняйте только JSON stdout (state, incident key, message, `observed_at`) и UTC время вызова. Owner-заголовки, если нужны закрытому endpoint, передавайте через локальные `MONITOR_WATCHDOG_*` environment variables из защищённого хранилища; не записывайте их в shell history или журнал. Не используйте `--notify` в этом наблюдательном окне. Если watchdog-команда не запустилась, отдельно запишите `observer_error`, а не результат `unavailable` от endpoint.

Период для A22 — 72 реальных часа с тем же составом E3/finance и модельной подготовки, что и основной прогон. Файлы создаются заранее с эксклюзивными именами; для каждого источника сохраняются UTC timestamps, интервалы пропусков и SHA-256 закрытых JSONL после завершения. `capacity_observer` не считает скорость через потерянное наблюдение, reboot или сброс счётчиков. Это доказывает только часть D12/A22 про VM, guest capacity и application availability. Полные D12 метрики (source lag, reserve age/ready, pending/unknown/quarantine, model queue, backup/restore и остальные показатели из ТЗ) остаются отдельными обязательными сигналами.

## Сверка состояний

| Гипервизор | Capacity probe гостя | Watchdog приложения | Интерпретация |
|---|---|---|---|
| `running` | `observed` | `healthy` | VM, guest probe и endpoint наблюдались в этом цикле. |
| `stopped` | `probe_unavailable` | `unavailable` | Согласованное свидетельство остановки, если все три записи имеют перекрывающиеся интервалы и hypervisor query успешен. Это не доказывает причину остановки. |
| `running` | `probe_unavailable` | `unavailable` | VM числится работающей; проблема гостевой ОС, QGA/SSH или пути к health. Это не VM stop. |
| `probe_unavailable` | `probe_unavailable` | `unavailable` | Общий сетевой/мониторинговый разрыв либо потеря Proxmox; исход VM неизвестен. Нужен независимый vantage point. |
| `running` | `observed` | `stale`/`unavailable` | VM и guest probe доступны, но приложение/его heartbeat не подтверждены. |

Возврат считается наблюдённым только после нового успешного hypervisor query (`running`), guest `observed` и watchdog `healthy` с согласованными UTC временами. Сравните guest `boot_id`: изменение означает reboot; дельты ресурсов через такой разрыв не интерпретируются. Если во время естественного окна ни один компонент не отказал, результат — “отказ не наблюдался”, а не D12 acceptance. Контролируемое отключение возможно только в отдельном окне по решению владельца и после остановки/согласования остальных работ.

Проверки процедуры от 27 ноября: среда и исходный модуль watchdog 0.15.28 сверены с pinned snapshot. Актуальный ход внешнего сбора описан в разделе повторного окна выше.

## Срез VM113 от 28 ноября 2026

На Windows monitor host запущен отдельный `capacity_observer.py` через проверенный
QGA bridge `data/platform-e3-transfer/vm113.py`. На VM113 отсутствовал путь
`/opt/acceptance/guest_capacity.py`, показанный в первоначальных примерах; точный helper
из этого каталога документации был скопирован в отдельный runtime-каталог
`/srv/max-postiz-e1/d12-monitor-20261128-59db1c08/guest_capacity.py`. Его SHA-256
в госте совпал с исходным: `fe791352ad9caf40d772a4af5c7dab4d5dccdc8872ba77b13ca5ce9c6274245a`.
Helper читает только Linux capacity counters и statvfs тестового тома.

Наблюдатель Windows PID 29244 запущен 28 ноября в 02:02 Europe/Moscow с
`--count 2161 --period 120 --timeout 70`. В 02:30 журнал содержал 15 записей
(sequence 0–14); каждая была `observed`, а последовательность — `continuous`.
В последней точке `oom_kills=0`, `MemAvailable=7 458 430 976` байт и свободно
`9 479 000 064` байта на `/srv/max-postiz-e1`. Ignored JSONL находится в
`data/check-runs/d12-vm113-capacity-72h-20261128.jsonl`; это незавершённый
короткий префикс, а не 72-часовой результат.

PVE observer остаётся активным и на 02:28 записал sequence 393 со статусом
`running`. В его более ранней истории присутствует `probe_unavailable`, поэтому
текущий здоровый суффикс не равен непрерывному 72-часовому окну. Для профиля
`news` выполнен read-only browser readback до и после reload, но он не является
app-watchdog heartbeat и не покрывает D12 метрики источников, резерва, очередей,
моделей, backup и restore. D12/A22 остаются открытыми.

### Read-only срез в 04:02 Europe/Moscow

28 ноября sequence 60 capacity-журнала (`data/check-runs/d12-vm113-capacity-72h-20261128.jsonl`)
имел состояние `observed`, непрерывность `continuous`, `oom_kills=0`,
`MemAvailable=7 422 648 320` байт, свободно `9 470 513 152` байта и
3 175 509 свободных inode на тестовом томе. Это промежуточный отсчёт активного
короткого префикса, а не 72-часовое доказательство.

PVE sequence 486 в 04:01:58–04:01:59 сообщил `running` для VM113; независимый
read-only запрос подтвердил VM112 `stopped` и VM113 `running`. На корневой ФС
гостя оставалось 5,1 GiB (96% занято), на `/srv/max-postiz-e1` — 8,9 GiB.
`docker ps -a` показал работающий Postiz UI только для `news`; UI `recipes`,
`finance` и `trend-media` завершились с кодом 143 около семи часов назад.
Запускать их или смешанный прогон при текущем свободном месте и неготовом
совместном измерении памяти не стали. VM, контейнеры и настройки не менялись.

Для смешанного прогона всё ещё не подготовлены общий exact-ID plan для четырёх
профилей, четыре одновременных готовых материала, восемь ежечасных synthetic
readback, синхронный app-watchdog и полный набор D12 метрик. Поэтому этот свежий
срез уточняет состояние наблюдения, но не закрывает A22/D12.

## Проверяемый разбор capacity JSONL — 29 ноября 2026

После завершения окна локально запусти `summarize_capacity_window.py` на закрытой
копии журнала. Для текущей конфигурации должны совпасть `--expected-count 2161`,
`--period-seconds 120` и `--minimum-duration-seconds 259200`. При наличии утверждённых
resource thresholds добавь все три floors: `--minimum-memory-available-bytes`,
`--minimum-volume-available-bytes` и `--minimum-volume-available-inodes`; без полного
набора status остаётся `not_assessed` и exit code ненулевой. Не выводи floors из
текущего активного окна или synthetic fixture. Скрипт сверяет последовательность,
UTC timestamps, непрерывность boot/device и пересчитывает derived rates; summary
содержит input SHA-256, минимумы доступных ресурсов, CPU p95/peak, swap и I/O peaks.
SHA-256 не является подписью, а переданные thresholds не аутентифицируются.

Даже `capacity_sample_gate_status=passed` доказывает только корректность окна и
переданных floors. Скрипт всегда оставляет `full_d12_acceptance=false` и
`full_stack_workload_proof=false`; для D12 отдельно нужны коррелированные
Proxmox/app-watchdog логи, mixed workload, очереди/источники, backup/restore и
операционные критерии. Приёмочный разбор запускают после закрытия журнала.

Offline checks on exact 0.15.28: `test_summarize_capacity_window.py` — 14 passed;
capacity observer + summary verifier — 25 passed; full `profiles + E8` regression
— 1,132 passed, 33 skipped, 1 existing Starlette warning. These are local code
checks and do not analyze the active window or accept D12.

## Profile application metrics adapter (local contract only)

`application_metrics_observer.py` is a bounded sanitizer for a read-only probe,
not the external monitor or a source of authoritative evidence. Probe JSON must
include the exact `instance_id` and `profile` passed on the CLI, an aware UTC
`snapshot_at`, and the complete fixed metric set. The CLI additionally requires a
unique `--window-id`; the process creates an exclusive lock scoped to instance,
profile and window under required `--lock-dir`, so a second output path cannot
create a competing writer only when every trusted launcher uses the same protected
lock directory. The observer cannot authenticate that path or prevent an operator
from choosing a different one. Completed windows retain a durable marker, and
interrupted windows retain their in-progress marker for reconciliation. Neither is
automatically removed; every new measurement uses a new window ID.

Probe stdout is capped at 256 KiB while being read and the child is killed on
overflow; stderr and rejected payloads are never persisted. The pinned schema
rejects complete coverage with unavailable metrics, partial coverage without any
unavailable metric, and failed states containing observed values. It also enforces
the profile's required metrics. This adapter does not authenticate its caller,
collect application data, enforce read-only filesystem/network access for the
supplied command, or verify backup/restore receipts. Its process gets a reduced
environment and timeout/overflow terminates its process group where supported, but
deployment must still run only a pinned, reviewed collector in an isolated
least-privilege runtime. `source_key` syntax does not prove anonymization; trusted
collectors must generate stable per-instance keyed HMAC tokens, not plain hashes of
predictable identifiers. Receipt hashes alone are not evidence. Deployment still requires trusted per-profile collectors that
query authoritative sources and independently validate backup and isolated-restore
receipts, plus an external monitor outside the VM. Local tests do not accept D12.

## Решение владельца по длительности завершённого окна — 4 декабря 2026

Владелец сообщил итог OMV-журнала: **2161/2161 успешных проб, 2160 непрерывных
интервалов, OOM=0**, измеренная длительность `259199.137138` с. До строгих
`259200` с не хватает `0.862862` с. По прямому решению владельца засчитать этот
результат как завершённое **окно наблюдения за ресурсами**, сохраняя точную
длительность и данную оговорку; это не изменение исходного JSONL и не waiver
остальных критериев.

Исходный журнал остаётся по пути
`/var/lib/d12-vm113-monitor/runs/d12-vm113-omv-20261201T043009Z/vm113-capacity.jsonl`;
его не редактировать и не пересоздавать. В текущей сессии JSONL/manifest и их
SHA не были повторно считаны с OMV. Поэтому независимая проверка checksum,
идентичности гостя, журналов Proxmox/watchdog, состава нагрузки и применимых
порогов здесь не подтверждена. Полная D12/A22 приёмка и отдельное 72-часовое
A22-N NEWS RU окно остаются открытыми.
## NTP preflight для новых окон

До запуска нового D12/A22-N окна сохранить отдельную квитанцию `ntp-preflight`.
Использовать `deployment/e8/ntp_preflight.py` только в read-only режиме:

- на OMV observer выполнить `--mode chrony --target omv-observer`; для него допускается любой выбранный upstream при `Leap status: Normal`;
- на каждом Proxmox узле выполнить `--mode chrony --target pve-host`;
- на каждой сетевой Linux VM/Docker host выполнить `--mode timesyncd --target networked-host` (или `--mode chrony --target networked-host`, если так настроен host);
- не устанавливать NTP-клиент в контейнер: контейнер использует системное время своего хоста.

Target задаёт политику источника: только `omv-observer` может принимать любой
upstream; PVE и сетевые Linux host обязаны использовать `.143`. Для chrony
выбранный `^*` peer должен совпасть с `Reference ID`; обе команды запускаются с
`-n`, чтобы вывод содержал numeric address. Для timesyncd `.143` должен совпасть
с фактическим `ServerAddress`, а не только с `ServerName`. CLI не позволяет
передать произвольный адрес источника.

Каждый запуск должен завершиться кодом 0. Хранить JSON отчёт отдельно от D12 JSONL;
при неверном/невыбранном источнике, ошибке `Leap status`, timeout или недоступном
`chronyc`/`timedatectl` новое окно не начинать. VM113 изолирована и не имеет NIC;
host preflight не подтверждает время внутри гостя. Не добавлять сеть. До A22-N
получить read-only QGA сравнение гостевого времени с PVE и зафиксировать
одобренный способ синхронизации.

**Историческое предложение для VM113, не одобрено и не применено:** оно
предполагало оставить VM без NIC. Более поздний read-only экран Proxmox показал
`net0` на `vmbr113`, но не установил гостевые маршруты или egress. Предложенная
схема использовала NTP-синхронизированные часы PVE и QGA `sync-time-on-resume=1`, затем
выполнить один controlled resume до начала workload. Proxmox синхронизирует время
гостя через `guest-set-time` после resume. Во время окна внешний наблюдатель только
считывает QGA guest time, PVE time и RTT на каждом sample; допустимый skew должен
быть заранее закреплён в плане, его превышение инвалидирует sample/window. Не
делать live clock steps и не добавлять маршрут из VM. Этот механизм не обещает
непрерывную NTP-коррекцию: если read-only контроль выявит чрезмерный drift, окно
закрывается, после чего время можно корректировать только в согласованном
maintenance. QGA настройка, resume и изменение гостевых часов требуют отдельного
согласия владельца. Предложение не меняет и не дополняет байты завершённого D12
журнала выше.

### Текущая LAN-конфигурация NTP — сведения владельца от 4 декабря 2026

OMV предоставляет `10.20.30.143:123/UDP` через Docker Compose
`/opt/lan-ntp/compose.yaml` (контейнер `lan-ntp`, chrony 4.3 `-x`, без
`CAP_SYS_TIME`, read-only rootfs; разрешена подсеть `10.20.30.0/24`). В upstream
указаны `ntp1.vniiftri.ru`, `ntp2.vniiftri.ru` и `ntp.ix.ru`; они были проверены
как доступные с OMV. NTP-пакеты от Yandex (`ntp.yandex.ru`, `time.yandex.ru`)
не ответили и не включены. Контейнер сообщил Stratum 2 / Leap Normal.

Оба PVE и сетевые VM100/101/102/109 переведены на `.143` как основной источник;
прежние PVE upstream оставлены резервом. Для новых Proxmox, VM и Docker-host
первичным источником считать `.143`; перед каждым окном независимо выполнять и
сохранять предписанный `ntp_preflight.py`. Контейнеры получают системные часы
хоста. Эти сведения переданы владельцем и не перепроверены в текущей сессии.
Историческая заметка «VM113 без NIC» конфликтует с более поздним read-only
экраном Proxmox, где показан `net0` на `vmbr113`; guest identity, маршруты и
egress отдельно не подтверждены. Не добавлять сетевые подключения или маршруты
до отдельной read-only сверки. PVE/QGA resume-схема для VM113 остаётся
предложением без согласования и без применения. Завершённый D12 JSONL этими
изменениями не трогать.
