# E6. Финансовые факты

`finance_facts.py`, `finance_store.py` и `finance_bulletin.py` —
детерминированная основа E6. Они не
опрашивают поставщиков и не содержат котировок; store пишет только в отдельную
схему `editorial_finance`, без AI или publisher. Вызывающая граница обязана
сохранить исходное доказательство и передать результат проверки вместе с точной
версией политики.

`finance_batch.py` and `finance_ingest_runner.py` add a bounded one-shot import
for an immutable staged JSON batch. The package digest covers its canonical body;
scope, aware check time, TTL, exact fact schemas and duplicate IDs are validated;
until an approved provider adapter exists, only `historical` facts are accepted
and all `live`, `delayed` or `close` facts are rejected before opening PostgreSQL.
The runner writes only to `editorial_finance`, uses
existing append-only/dedupe/conflict transactions, and emits counts without
payloads or connection details. New imports require D11 `new_collection` admission
before the first fact write. A transactional advisory lock serializes imports per
instance; a bounded signed-policy receipt and exact batch digest/result counts are
stored in the append-only `ingest_batches` ledger in the same transaction as facts.
Exact committed batch replay returns the stored receipt/counts without repeating
fact writes or re-evaluating capacity. An invalid or disabled/unset admission result
fails closed. Its Docker role is based on the exact 0.15.28
application image, has a read-only staged batch mount, secret-file DSN, no host
ports, no provider egress and no Postiz dependency. It is one-shot and intended
for an operator-reviewed batch, not a live collector.

Schema-owner migration, per-instance importer and preview are separate Compose
commands and DSNs. Each external internal network must attach only the dedicated
PostgreSQL endpoint for that finance instance; do not share a DB network or
cluster between profiles. A schema-v4 database stores one immutable instance binding;
`FORCE ROW LEVEL SECURITY` checks it on facts, conflicts and the batch receipt ledger.
The only supported upgrade is an additive v3-to-v4 migration whose old DDL digest
matches the pinned v3 hash; v1/v2 and unknown DDL are rejected without mutation.
The migration
role is not mounted in the runtime commands. The DB administrator pre-provisions
writer and reader LOGIN roles from the instance slug; the migration verifies
they have no role membership in either direction, ownership of any PostgreSQL
object, or explicit ACLs outside the allowlist for this schema, its three tables,
the exact zero-argument binding function, and CONNECT to this database. Ambient
PUBLIC ACLs are limited to current-database CONNECT/TEMPORARY and `public` schema
USAGE; implicit PUBLIC EXECUTE on user functions is audited too, and both
finance functions explicitly revoke that default. It then grants
INSERT/SELECT and SELECT-only respectively. The runner checks
both `session_user` and the database binding before reading or writing; a wrong
instance, shared database, or wrong secret fails closed. Existing schema v1/v2
is not silently upgraded and requires a separately reviewed migration.

## Вход факта

Каждый факт имеет строгий набор полей: ID, метрику, инструмент, единицу,
валюту ISO-4217, площадку, период, decimal-строку значения, market time,
observation time, receive time, availability и provenance. В provenance нужны
издатель, стабильный source ID, HTTPS URL, content SHA-256, статус прав
`verified` и SHA-256 evidence прав. Неизвестные права, лишние поля, неверный
хеш, naive timestamp и неверный порядок времён отклоняются. Значение нормируется
через `Decimal`, без float и без изменения оригинального доказательства.
Модуль проверяет формат evidence hashes и заявленный rights status, но не
проводит независимую юридическую проверку лицензии.

## Гейты

- The contract is documented in `finance-source-policy.schema.json`. The runtime
  importer and finance profile preview use `finance_source_policy.py` to validate
  the exact per-instance `finance-source-policy-v1` against its deployment SHA-256 pin.
  `finance-fact-batch-v2` includes the policy ID, revision and digest in its own
  batch hash; the runner requires an exact match before opening PostgreSQL.
  The policy allowlists an exact HTTPS URL (or a period-bound path template),
  publisher/source ID, rights-evidence hash, metric, instrument, currency and
  availability. Unknown sources or changed
  rights/policy evidence fail closed. The tracked template is disabled and empty;
  never enable a source until provider terms and the rights evidence have been
  independently reviewed. A digest proves byte identity, not legal permission.

- Freshness вычисляется от market time к переданному timezone-aware `now` и TTL.
  Только свежий `live` допускает `supports_current_claim=true`.
- `delayed` никогда не называется текущей котировкой и помечается
  `fresh_delayed`/`stale`. `close` маркируется как `dated_close` или
  `stale_close` и не даёт текущего утверждения. Stale и будущие данные блокируют
  такой вывод.
- Разные значения для одной семантической комбинации metric/instrument/unit/
  currency/venue/period/market time возвращаются как конфликт с обоими fact IDs;
  выбор победившего источника не выполняется.
- `percent_change()` отличает относительное изменение от
  `percentage_point_delta()`. Нулевая и отрицательная база относительной
  процентной метрики отклоняется.
- PostgreSQL store имеет закреплённые schema version/DDL SHA, instance-scoped
  advisory lock, exact fact ID/content dedupe, append-only facts/conflicts и
  immutable triggers. Смена fact ID с другим содержимым блокируется. Если
  результат конфликта повторно читается, он остаётся `conflict` и теряет
  `supports_current_claim`.
- База привязана к одному instance ID, а обе таблицы используют ENABLE/FORCE
  RLS с проверкой immutable database binding и restrictive policy. Importer
  и preview сверяют ожидаемый per-instance login с ролью из соединения. В самих
  отображаемых текстовых полях запрещены управляющие символы и разделители строк.

## Граница приёмки

`test_finance_batch.py`, `test_finance_facts.py`, `test_finance_store.py` и
`test_finance_bulletin.py`
используют синтетические фикстуры; PostgreSQL RLS acceptance пропускается без
трёх отдельных `EDITORIAL_FINANCE_TEST_ADMIN_DSN`, `EDITORIAL_FINANCE_TEST_WRITER_DSN`
и `EDITORIAL_FINANCE_TEST_READER_DSN` на одноразовой БД с суффиксом `_test`/`_fixture`.
Нет живого
поставщика, проверки договора API, source polling, пересчёта агрегатов. `finance_bulletin.py` формирует только reviewable текст
из переданных проверенных фактов, сохраняет provenance и evidence hash,
размечает stale/delayed/close и блокирует конфликтующие значения; он не
получает котировки и не отправляет публикации. Нельзя представлять fixtures как
цены или доказательство текущего рынка. Batch digest подтверждает целостность
пакета, но сам по себе не доказывает происхождение значений; source payload,
rights evidence и выбранный поставщик требуют отдельной проверки. Importer
отключён для текущих котировок до этой проверки. ЦБ не включён:
его условия требуют отдельного commercial/rights review до возможного
использования в канале. На VM113 образ импортера из базы агента 0.15.28 прошёл 44 теста с отдельным PostgreSQL 16.15.
Два запуска штатной команды с одним и тем же синтетическим историческим пакетом дали
2 и 0 вставок, 1 и 2 отметки конфликта соответственно. Счётчик `inserted` отражает новые
строки, а `conflict` — обнаруженные при обработке каждого факта расхождения.
Эти счётчики могут пересекаться. Оперативные котировки требуют отдельной приёмки.

## Кандидат источника официальных курсов Банка России

Банк России предоставляет XML по адресу
https://www.cbr.ru/scripts/XML_daily.asp. Для запроса без параметров
источник возвращает последний зарегистрированный день. Условия сайта
допускают цитирование со ссылкой на первоисточник. Для финансового выпуска
давать ссылку на официальную страницу курсов и указывать Банк России.
[Документация XML](https://www.cbr.ru/development/SXML/),
[официальные курсы](https://www.cbr.ru/currency_base/daily/),
[условия использования](https://www.cbr.ru/About/?PrtId=use),
[пользовательское соглашение](https://www.cbr.ru/user_agreement/).

finance_cbr_daily.py принимает сохранённый XML и закреплённую политику
finance-source-policy-v1. В пакет finance-fact-batch-v2 попадают только
инструменты из политики. Берётся опубликованный VunitRate за единицу
валюты, включая запись с экспонентой. Дата вступления курса в силу
интерпретируется по Europe/Moscow. Запись маркируется historical,
поэтому она не даёт оснований заявлять о текущей рыночной котировке.
Вход ограничен 128 КиБ, DTD, дубли валют и неоднозначные поля отклоняются.

Для локальной подготовки пакета после проверки политики используйте
python -m finance_cbr_daily --xml PATH --instance ID --policy PATH
--policy-sha256 SHA --observed-at ISO_TIME --received-at ISO_TIME
из каталога profiles или в контейнере с тем же модулем. Сбор, PostgreSQL
и публикацию этот вызов не включает. Боевой шаблон политики оставлен
выключенным. Квитанция чтения публичного XML и подготовки трёх фактов
от 5 декабря находится в data/check-runs/finance-cbr-daily-provider-check.json.

### Импорт официальных курсов в тестовую БД на VM113

Собран образ Finance ingest на базе агента 0.15.28. SHA-256 Dockerfile
59ffa7427bb7bcfb9e5cd22466a282ecbb8be969a7285d3f8624eb9e915d95cc,
ID образа sha256:bc451c83028c3ddf40b268e395082acaa62d46f8ddb48b1015277134d5d97a20.
Штатный importer записал три факта из сохранённого публичного XML в
одноразовую PostgreSQL и одну квитанцию пакета. Повтор точного пакета
не добавил записей. Роль чтения получила исходный SHA и статус historical
и не имела INSERT. Для проверки использована синтетическая политика
хранилища и отдельная политика источника.

Первое создание тестовой сети прервалось из-за исчерпанного стандартного
пула Docker. Повтор использовал явно выбранную свободную внутреннюю
подсеть и тот же уже собранный образ. Порты не публиковались. Временная
БД и сеть удалены. Квитанция в
data/check-runs/news-ru-vm113-finance-cbr-ingest/receipt.json.
Боевой сбор и публикации не включались. Дедупликация повторных захватов проверена отдельно ниже.

### Повторный захват XML Банка России

Штатное хранилище распознаёт повтор исторического факта CBR при том же
ID, SHA исходного XML и неизменных данных политики и источника.
Различаться могут только observed_at и received_at. Первая строка
сохраняется без изменений. При изменении исходного SHA или содержательных
данных прежний отказ FINANCE_FACT_ID_CONFLICT сохраняется.

На VM113 исходный импорт записал три факта. Повтор точного пакета
вернул сохранённую квитанцию. Второй пакет с тем же XML и другими
временами захвата дал три duplicate и ноль inserted. В БД остались
три исходные строки с первым временем наблюдения и две квитанции
разных пакетов. Временная БД и сеть удалены. Квитанция в
data/check-runs/news-ru-vm113-finance-cbr-ingest/recapture-receipt.json.
Автоматический сбор и боевой источник по-прежнему выключены.

Обновлённый профильный API собран на VM113 отдельно от действующего
экземпляра. Изолированный тест E6 с PostgreSQL и Chromium прошёл.
Подтверждены reload, скрытие события после отзыва прав, 404 чужого
профиля и 403 чужого владельца, ноль внешних запросов. Квитанция в
data/check-runs/news-ru-vm113-finance-cbr-ingest/api-receipt.json.

6 декабря на локальной изолированной PostgreSQL 16.15 одна и та же
запись пакета из архивного XML Банка России прочитана через
`build_persisted_preview` и настроенный `FinanceDigest`. Сошлись три
точных значения Decimal, дата вступления курсов в силу и SHA исходного XML.
Повтор пакета сохранил прежнюю квитанцию. Изменение доказательства прав
скрыло факты из предпросмотра без изменения сохранённых строк.
Квитанция в `data/check-runs/e6-cbr-persisted-r2-postgres.xml`.
Этот прогон использовал тестовую политику хранения и не включал публикации.

Этот же пакет прошёл восемь тестов в изолированных контейнерах VM113
на агенте 0.15.28 и PostgreSQL 16.15. Контейнеры использовали только
общий loopback, архивный источник не обновлялся из сети. Временные
ресурсы удалены. Квитанция в
`data/check-runs/d10/e6-cbr-linux-docker/receipt.json`.

### Проверка ответа за 8 декабря 2026 года

Рабочая станция получила официальный XML без перенаправления. Парсер
0.15.28 обработал 54 записи с датой действия 8 декабря. Из этого же ответа
три тестовых инструмента прошли штатный импорт и чтение FinanceDigest
в отдельной PostgreSQL 16.15 с тестовой политикой. Значения Decimal,
дата и SHA-256 исходных байтов совпали. Повтор сохранил прежнюю квитанцию.
Смена тестового доказательства прав скрыла факты из просмотра и сохранила
их в БД. Прошли восемь проверок. Рабочий источник остался выключенным.

Тот же XML и тест перенесены на VM113 со сверкой SHA-256. Восемь проверок
также прошли в контейнерах с агентом 0.15.28 и PostgreSQL 16.15. Контейнеры
разделяли только loopback. После прогона временная база и runner удалены.

Прежний маршрут NEWS для RSS Банка России не подтверждает маршрут Finance
к XML. На VM113 отдельный активный сокет Finance к Банку России не найден.
Для регулярного опроса требуется закрепить точный маршрут к XML и условиям
и проверить его из штатного контейнера.
