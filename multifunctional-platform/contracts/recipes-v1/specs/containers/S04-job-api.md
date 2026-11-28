# S04 job-api — Сохраняемая очередь заданий

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; текущая поставка — документация.
Профиль: `core`. Первый этап: 2. Контракты: C01, C03, C04.
Обязательная основа: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Владеть устойчивыми заданиями, историей попыток, назначением worker и fencing token кулинарной редакции.
- Предоставлять создание/claim/renew/result/reconcile через C04 без SQL-доступа workers.
- Обеспечить одного актуального владельца и отклонение позднего результата прежнего claim.
- Очередь не обещает exactly-once внешний эффект: повтор доставки задания не разрешает повтор inference/Send.
- Recipe, approval и slot меняет state-store; длительный job не удерживает глобальную блокировку очереди.

## Переиспользование

- Основа: `src/max_postiz_agent/db.py` (`Job`), `service.py`, `article_reserve.py`, `hourly_reserve.py`, `server_state.py`.
- Сохранить durable claims, операционные ключи и блокировку неизвестного исхода, выделив сетевой C04.
- Общие DB sessions/таблицы workers разнести по владельцам; существующий Job-класс не означает готовый JobBus.
- Routing, экспорт очереди и кулинарные job types требуют реализации и новых контрактных проверок.

## Контракт подключения

Для независимой разработки использовать запись S04 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — jobs.cancel, jobs.claim, jobs.complete, jobs.fail_known, jobs.handoff, jobs.heartbeat, jobs.inspect, jobs.late_evidence, jobs.mark_unknown, jobs.reconcile, jobs.submit.

## Вход и выход

- C01 несёт version/job/operation/recipe/trace IDs, `input_hash`, policy и payload; C04 enqueue добавляет job_type, key, available_at, priority, immutable refs.
- Claim возвращает `claim_token`, монотонный fencing epoch, `lease_until`, revision и snapshot задания; случайного ID недостаточно.
- Result/fail/reconcile принимают token, expected revision, state, result/evidence refs и классификацию внешнего эффекта.
- Состояния `accepted/running/succeeded/rejected/failed_known/unknown` различаются; enqueue не завершение, succeeded роли не verified публикации.
- Ошибки: `INVALID_INPUT`, `INPUT_CONFLICT`, `STALE_CLAIM`, `HASH_MISMATCH`, `DEPENDENCY_UNAVAILABLE`, `TIMEOUT_UNKNOWN`, `JOB_ROLE_FORBIDDEN`, `LEASE_CONFLICT`, `RESULT_ALREADY_FINAL`. I01 — внутренний SQL, не интерфейс worker.

## Состояние и доступ

- Собственная область editorial-postgres и SQL-роль; таблицы state-store/Postiz не читаются.
- State-store outbox доставляется в C04 с прежним ключом; согласованность обеспечивается idempotent relay, не общей транзакцией двух HTTP API.
- Очередь хранит refs/hashes/versions, canonical bytes принадлежат artifact-store и предметные результаты — владельцам.
- Producer/worker роли ограничены job_type; переводчик не получает публикационное задание и не ставит verified.
- SQL/service secrets отдельно; нет площадочных tokens/Docker socket; сеть — внутренние C04-клиенты, editorial-postgres и C03 state-store для привязки grant/fence.

## Сбои и идемпотентность

- Прежний enqueue key/hash возвращает тот же job даже после архивирования; иной payload даёт INPUT_CONFLICT.
- Claim/renew атомарны; два workers не получают одинаковый актуальный fencing epoch.
- Claim сначала activating: после reservation epoch вызвать доверенный C03 bind_claim и только по подтверждённому binding выдать active grant. Revoke/handoff завершается после смены локального resource fence state-store; старый commit и смена владельца линейризуются там, без cross-schema SQL.
- При lost ACK сверить inspect_binding по исходному ключу; незавершённый handshake сохраняется, новый token или разрешение эффекта не выдаются. Unavailable state-store блокирует активацию; начатая/unknown модель или отправка не перезапускается новым claim.
- Истёкший lease с недоказанным внешним исходом остаётся unknown, а не автоматически повторяемым.
- Повтор чистого вычисления разрешается только явно объявленной политикой job_type; модель и Send сюда не входят.
- Поздний ответ старого worker может сохраняться как evidence, но не принимается как решение; обрыв result сверяется по ID.

## Конфигурация и эксплуатация

- Закрепить digest/C04 versions, payload limits, lease/heartbeat, clock policy, routing, max inflight и retention dedup/history.
- `/health/live` — процесс; `/health/ready` — DB/schema/ACL и доступность C03 binding/fencing без запуска задания; недоступная привязка запрещает active claims.
- CPU/RAM, claim latency и lock contention измеряются на целевой VM под смешанной нагрузкой; GPU не нужен.
- Постоянное состояние — DB volume; tmpfs/cache не влияет на восстановление очереди.
- Для нового Recipe claim S04 применяет D11 admission после выбора accepted job,
  но до записи `claim_request`, перехода `accepted → activating` и C03 `bind_claim`.
  Hard block оставляет job accepted без durable claim. Квитанция сохраняется в
  `claim_request.admission_receipt`; replay прежнего `(worker, request_id)` не
  переоценивает capacity. В `warning` новые claims ограничены одним активным job
  на instance; блокировка и проверка выполняются в одном `READ COMMITTED` txn.
  Compose задаёт `required`, точный policy hash, read-only signed input mount и
  публичные verification keys; private keys в контейнер не передаются.
- Метрики: backlog/age, inflight, expired/unknown/stale, duplicate enqueue; SIGTERM прекращает claims без автоматического возврата внешних операций в retryable.

## Приёмка

- Сто конкурентных claims одного job дают одного владельца; после смены epoch старый result отклоняется.
- Проверить старый commit одновременно с C03 revoke/bind: после линейризации нового fence старый commit невозможен. Lost bind ACK, restart в activating и недоступный state-store не выдают второй active token или повтор эффекта.
- Потеря enqueue-ответа и повтор key сохраняют ID/историю; другой hash тем же ключом отклоняется.
- Потеря inference-ответа и lease expiry не запускают второго исполнителя; unknown переживает restart/restore.
- Worker переводчика не claim публикацию, не пишет verified и не входит в чужую SQL-схему.
- Restore сохраняет accepted/running/unknown, epochs, dedup keys, сроки и историю поздних результатов.

## Замена A → B → A

- A: SQLAlchemy/PostgreSQL row-lock implementation; B: самостоятельный psycopg backend с собственной схемой и тем же C04.
- Остановить intake, экспортировать jobs/keys/epochs/history и изолировать inflight/unknown, не обнуляя leases.
- Импортировать B, провести реальные конкурентные claims/result/reconcile прежними клиентами и сверить fencing.
- Экспортировать новые записи/epochs, вернуть A и подтвердить, что старые workers обоих этапов не могут завершить job.
- B ещё предстоит реализовать; другой durable backend требует отдельной миграции и семантики, не image-only замены.

## Результат поставки

- Образ, C04 schemas/ACL, retry policy по job_type, export/import и протоколы реальной конкуренции/restore/A/B.
- Сейчас — ТЗ; готовая очередь, fencing и отсутствие повторов при реальном сбое не подтверждены.

