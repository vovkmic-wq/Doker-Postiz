# S25 — max-verifier: независимая сверка доставки MAX

Дата: 2026-11-06, Europe/Moscow. Версия документа: 1.2.
Статус: требования к будущей реализации; независимый verifier не выделен этим документом.
Профиль: `publishing`. Первый этап: 8. Контракты: C01, C11.
Зависимости: `state-store`, `artifact-store`.
Обязательны [общие требования](../CONTAINER_COMMON_REQUIREMENTS.md), [каталог контрактов](../CONTRACT_CATALOG.md) и [общее ТЗ](../../GENERAL_TECHNICAL_SPEC.md).

Разработка и испытания роли выполняются в гостевой ВМ на хосте 10.20.30.142 или 10.20.30.143. При работе на обоих хостах роль размещается в гостевых ВМ по схеме этапа 0. [Требование DEV-VM-01](../../GENERAL_TECHNICAL_SPEC.md#dev-vm-01).

## Назначение и границы

- Независимо прочитать фактический пост MAX и сопоставить с точным согласованным snapshot.
- Проверить адресата, remote ID, текст, фото первым, нативную жирность заголовка, credit и подтверждаемые признаки медиа.
- Не выполнять Send, редактирование, удаление, переназначение слота или автоматический repair публикации.
- Не доверять Postiz PUBLISHED, bridge receipt, pending, owner_attested и успешному login как готовому readback.
- Возвращать доказательства для аудируемого решения владельца состояния; unknown не превращать в отсутствие публикации по одному пустому чтению.

## Переиспользование

- Основа readback-поведения: [browser_publisher.py](../../../src/max_postiz_agent/browser_publisher.py), [max_bridge.py](../../../src/max_postiz_agent/max_bridge.py), [browser_channels.py](../../../src/max_postiz_agent/browser_channels.py).
- Переиспользовать загрузку/сверку сообщения после reload, выделив её из send-процесса в отдельный read-only исполнитель.
- Существующий post-click check отправителя полезен как evidence, но не становится независимым только после переименования функции.
- Новый verifier требует собственных ограниченных полномочий и отдельного пути наблюдения; их наличие предстоит подтвердить.

## Контракт подключения

Для независимой разработки использовать запись S25 в [карте роли](../integration/ROLE_HANDOFFS.json), [правила подключения](../integration/README.md) и [промпт исполнителя](../../prompts/CONTAINER_IMPLEMENTATION_PROMPT.md). Эти файлы задают адреса, форматы, права и проверки на стыках.

Предоставляемые HTTP-операции — max_verifier.readback.

## Вход и выход

- C01/C11 reconcile input: operation/dispatch IDs, destination, expected snapshot/hash, remote ID/receipt при наличии и временные границы поиска.
- Без remote ID разрешён только ограниченный поиск по строгому fingerprint/времени/адресату, не новая отправка контрольного поста.
- Выход: `verified`, `unknown` или доказанный mismatch/absence с evidence; вернуть observed remote ID, время, permalink и method/version.
- Evidence содержит read timestamp, target identity, текст/format observations, media fingerprint/ordering и asset refs/hashes.
- Отдельно отмечать подтверждённые поля и недоступные признаки: сходная thumbnail не является доказанным равенством исходного media SHA.
- Ошибки: `READ_ACCESS_DENIED`, `REMOTE_NOT_IDENTIFIED`, `READBACK_INCOMPLETE`, `SNAPSHOT_MISMATCH`, `EVIDENCE_INVALID`, `RECONCILE_UNKNOWN`.

## Состояние и доступ

- State-store владеет dispatch и решением о разблокировке; verifier имеет право добавлять подписанный отчёт сверки, не переписывать историю попыток.
- Artifact-store сохраняет screenshot/DOM/readback evidence и hashes; private content размещается только в ignored local storage.
- Читающая сессия не даёт send-capability через интерфейс verifier; если платформа технически даёт более широкие права, ограничения проверяются отдельно.
- Нет публикационного endpoint, arbitrary script/shell и прямого SQL; destination и границы поиска авторизуются.

## Сбои и идемпотентность

- Повтор чтения допускается как ограниченная read-only сверка с новым временем наблюдения; сохранять все отчёты, а не заменять прежний raw.
- Тот же operation key/input hash возвращает прежний отчёт; новая наблюдательная попытка имеет отдельный auditable ID и parent reference.
- Нет сообщения в текущем viewport, задержка MAX и недоступность сессии означают unknown, пока отсутствие не доказано достаточным методом.
- Найденный неоднозначный кандидат не снимает блокировку; несколько совпадений требуют разбирательства без resend.
- Restart/замена не освобождают mutation lease или слот; только отдельная подтверждённая C03 reconciliation меняет предметное состояние.

## Конфигурация и эксплуатация

- Закрепить verifier/browser adapter versions, method capabilities, bounded search window, read timeouts и допустимые правила сравнения.
- Readiness проверяет независимое чтение нужного адресата, а не возможность публикации; unsupported media/format observations видны явно.
- Photo-first и bold после reload обязательны; нормализация текста не должна скрывать утрату ингредиента, шага или attribution.
- Метрики: age unverified/unknown, latency, mismatch по полям, неоднозначные находки и read access errors.
- Ресурсы и хранение evidence измеряются; токены/сессии и приватные screenshots не попадают в образы или документацию.

## Приёмка

- PUBLISHED при отсутствии фактического readback остаётся unverified; точное сообщение после reload получает полный подтверждённый отчёт.
- Отклонить другое фото/блюдо, обычный заголовок вместо bold, другой канал, неполный текст и потерянный credit.
- Проверить отсутствие remote ID, два похожих сообщения, недоступный канал и сломанный media evidence: блокировка сохраняется.
- Доказать запрет Send даже при malicious payload и неверной роли; verifier не должен пользоваться transport send endpoint.
- На разрешённом MAX пилоте отдельно подтвердить пригодность метода наблюдения; fixtures не являются живой сверкой.

## Замена A → B → A

- A — выделенный существующий readback; B — другой реальный read-only обработчик MAX через C11 с независимым методом/адаптером.
- Экспортировать pending reconciliations, observed IDs, method versions, original evidence и unknown через владельцев состояния/артефактов.
- На B сравнить те же подтверждаемые поля без изменения publisher/bridge; потерю capability явно считать незакрытой совместимостью.
- Вернуть A, сохранив отчёты B и время наблюдений; решения о повторной отправке в процедуру замены не входят.
- Выбор и live пригодность B пока открыты; restart browser/readback кода не доказывает альтернативную реализацию.

## Результат поставки

- Read-only контейнер C11 reconcile, метод сопоставления, evidence schema, capability manifest и runbook спорных исходов.
- A/B сценарии, запрет Send и отдельный живой readback отчёт при разрешённом пилоте.
- Текущий документ не читает канал, не снимает unknown и не отправляет сообщения.
