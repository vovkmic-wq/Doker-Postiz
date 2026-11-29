# D12: окно независимого наблюдения VM113

Дата: 27 ноября 2026, Europe/Moscow. Процедура предназначена для непрерывного наблюдения во время E3/finance и тестовых стеков. Она ничего не выключает, не приостанавливает и не меняет на VM113, VM112 или гипервизоре. Не запускайте контролируемый отказ в этом окне.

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
     python3 /opt/acceptance/guest_capacity.py /srv/max-postiz-e1
   ```

   В текущем срезе гостевой SSH/NIC не подтверждён. На этой Windows станции проверен QGA bridge `data/platform-e3-transfer/vm113.py`; ниже команда запускает только `guest_capacity.py`, пишет новый приватный журнал и не передаёт credential в аргументах:

   ```powershell
   $Py = 'data/platform-e0/venv-0.15.28/Scripts/python.exe'
   $Out = 'data/check-runs/d12-vm113-capacity-72h.jsonl'
   New-Item -ItemType Directory -Force -Path 'data/check-runs' | Out-Null
   & $Py multifunctional-platform/deployment/e8/capacity_observer.py `
     --output $Out --count 2161 --period 120 --timeout 70 -- `
     $Py data/platform-e3-transfer/vm113.py exec `
     python3 /opt/acceptance/guest_capacity.py /srv/max-postiz-e1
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

Проверки локально: среда и исходный модуль watchdog 0.15.28 сверены с pinned snapshot; команды здесь read-only. Реальный мониторинг из независимого host и 72-часовая корреляция ещё не проведены.

## Срез VM113 от 28 ноября 2026

На Windows monitor host запущен отдельный `capacity_observer.py` через проверенный
QGA bridge `data/platform-e3-transfer/vm113.py`. На VM113 отсутствовал путь
`/opt/acceptance/guest_capacity.py`, показанный в примерах выше; точный helper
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
операционные критерии. Пока PID 29244 собирает текущий журнал, не запускать
приёмочный разбор и не менять soak.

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
