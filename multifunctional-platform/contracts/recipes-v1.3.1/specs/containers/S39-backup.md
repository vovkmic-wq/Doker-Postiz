# S39 — Резервирование и проверка восстановления

Дата: 2026-11-06, Europe/Moscow. Версия ТЗ: 1.2.
Статус: требования к будущей реализации; не поручение выполнять production backup или restore.
Сервис: `backup`; профиль: `maintenance`; первый этап: 2; тип: `scheduled-or-oneshot`.
Контракты: C03, C04, C05, I01, I11. Зависимости: `state-store`, `job-api`, `artifact-store`.
Основания: [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [контракты](../CONTRACT_CATALOG.md), [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Создавать согласованную копию всех состояний и доказывать восстановление всей редакции в пустую копию.
- Работать по расписанию либо однократно; постоянно работающий daemon не обязателен.
- Не публиковать, не исправлять неизвестные исходы и не менять production политики в ходе проверки копии.
- Начатая/загруженная копия становится успешной только после завершения, integrity и изолированного restore.

## Переиспользование

- Основа: `backup.py`, `portability.py`; расширить на весь контейнерный состав и нативные backup adapters.
- Повторно использовать экспорт артефактов/истории, добавив PostgreSQL, Redis, Temporal и visibility.
- Документировать доступность каждого источника; пропущенный компонент означает неполную копию, не success.
- Перенос текущих production volumes и запуск backup требуют отдельного конкретного поручения.

## Контракт подключения

Для независимой разработки использовать запись S39 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

## Вход и выход

- C03/C04: согласованный export предметных ревизий/outbox, jobs, claims, attempts и unknown без их сброса.
- C05: inventory asset IDs/versions/SHA, bytes, provenance, originals/derivatives и ссылки на права.
- I01: native PG backup/WAL/schema; через собственные адаптеры — Postiz, Redis, Temporal/ES и uploads/config.
- I11: backup/verify/restore invocation с run ID → exit code, manifest, watermark, hashes и проверочный отчёт.
- Manifest включает config/digests, schema versions, mapping IDs, retention и все секретные bundles отдельно.

## Состояние и доступ

- Включать editorial/Postiz/Temporal PostgreSQL, Redis jobs, ES indices, assets/object-store, uploads и config.
- Включать native журналы незавершённых AI/OpenCode операций, если они используются: bindings, session/request IDs, raw/evidence references и закреплённые версии; неизвестный inference после restore остаётся неизвестным.
- Включать monitoring incident/dedup cursors и receipts уведомлений, чтобы восстановление не повторяло прежние alerts и не теряло их unknown.
- Browser sessions, токены и ключи сохранять зашифрованно в ignored local с ACL и отдельным доступом к decrypt key.
- Связать PG LSN, job/outbox cursors и asset manifest одним watermark через maintenance barrier/проверенную процедуру.
- Если общий атомарный snapshot недостижим, задать проверенный порядок freeze/capture/reconcile и предел расхождений.
- Backup-пользователь получает чтение/экспорт, не Send; staging копии не наследуют боевые адресаты/полномочия.

## Сбои и идемпотентность

- Run ID создаёт immutable manifest; повтор verify разрешён, новая копия получает новый ID и собственный watermark.
- Частичная/повреждённая копия остаётся failed/quarantined; прошлую успешную копию не затирать.
- Timeout после remote upload сверять по object/version/checksum; не уничтожать единственную подтверждённую копию.
- Unknown/claims восстанавливаются как блокировки; события после watermark требуют сверки до возможного включения.

## Конфигурация и эксплуатация

- Задать расписание, retention, quota, шифрование, отдельное хранилище/off-host цель и измеряемые RPO/RTO.
- Один scheduler владеет backup запуском; maintenance lock не удерживается во время долгой внешней подготовки.
- Restore только в пустые именованные volumes/БД изолированного Compose-проекта без интернета и права Send.
- Перед запуском восстановленных процессов выключить workers/cron, реальные адресаты и исходящие transport credentials.
- Метрики: последняя завершённая копия/restore, covered components, age, bytes, integrity errors и exit code.

## Приёмка

- Создать данные ready/assigned/rejected/cancelled/running/unknown/verified, обращения, квоты и кампании.
- Завершить копию, проверить hashes/encryption/ACL и восстановить её в пустую сеть без внешних endpoints.
- Настоящие API, Postiz и Temporal клиенты читают те же IDs/ревизии/hashes, histories, mappings и assets.
- Проверить сохранность claims, outbox, квот, sessions и двух площадок без повторной отправки/нового inference.
- Удаление одного component из manifest и порча bytes дают failure; отчёт не объявляет неполный restore успешным.

## Замена A → B → A

1. A создаёт полный bundle по одному watermark; сохранить manifest/format и контрольные клиентские результаты.
2. B — другой реальный backup adapter/toolchain, читающий тот же manifest либо проверяемый преобразователь формата.
3. Восстановить B bundle в пустую копию и повторить реальные клиентские сценарии при неизменных сервисах.
4. Вернуть A и доказать чтение/restore новых копий B либо обратную конверсию без потери IDs/hashes/claims/unknown.
5. Совпадение exit code недостаточно; проверяются bytes, логическая согласованность и отсутствие внешних эффектов.

## Результат поставки

- Контейнер scheduled/oneshot, перечень всех состояний, watermark protocol и зашифрованный bundle format.
- Runbooks backup/integrity/off-host/isolated restore, права, retention и измеренный отчёт RPO/RTO.
- Обезличенные evidence hashes A/B/A; production перенос не следует из наличия общего плана.
