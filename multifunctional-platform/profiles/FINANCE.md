# E6. Финансовые факты

`finance_facts.py`, `finance_store.py` и `finance_bulletin.py` —
детерминированная основа E6. Они не
опрашивают поставщиков и не содержат котировок; store пишет только в отдельную
схему `editorial_finance`, без AI или publisher. Вызывающая граница обязана
сохранить исходное доказательство и передать результат проверки вместе с точной
версией политики.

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

## Граница приёмки

`test_finance_facts.py`, `test_finance_store.py` и `test_finance_bulletin.py`
используют синтетические фикстуры; тест PostgreSQL пропускается без отдельного
`EDITORIAL_FINANCE_TEST_DSN` на БД с суффиксом `_test`/`_fixture`. Нет живого
поставщика, проверки договора API, source polling, пересчёта агрегатов или
PostgreSQL acceptance. `finance_bulletin.py` формирует только reviewable текст
из переданных проверенных фактов, сохраняет provenance и evidence hash,
размечает stale/delayed/close и блокирует конфликтующие значения; он не
получает котировки и не отправляет публикации. Нельзя представлять fixtures как
цены или доказательство текущего рынка. Следующий шаг E6 — согласовать
разрешённые источники/условия и подключить разрешённый ingestion; адресаты и
отправки остаются выключенными.
