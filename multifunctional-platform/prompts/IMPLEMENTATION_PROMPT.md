# Промпт реализации многофункциональной редакции

## Восстановление опоры при дословном совпадении · 20 декабря 2026 года

При отказе за копирование в selective-v3 разрешено исправить одиночную ссылку,
если предложение целиком совпало с одним полным фрагментом исходника и встречается
в оригинале ровно один раз. Не угадывать номер по частичному совпадению.
Сохранять хеш первоначального ответа. Использовать один общий запрос коррекции
и заново проверить итоговый текст. При воспроизведении выбирать только план,
совпадающий с хешем записанного задания. Не повторять вызов при потере ответа.

## Короткая заметка по одному событию · 20 декабря 2026 года

Передавай Qwen инструкцию `deployment/news-prepare-go/prompts/focused_evidence.md` в поле `evidence_format` для новых заданий selective-v3. Сосредоточь текст на одном событии. Сверяй число групп с числом предложений и принадлежность каждого числа событию. Воспроизводи прежнюю инструкцию только при совпадении хеша входа с журналом. Проверяй обе версии и отказ при подмене.

## NEWS RU на VM113 · Ministral в резерве с 20 декабря 2026 года

Это решение заменяет указания о вызове Ministral в NEWS RU, включая спорные
новости, диагностику языка и неудачную правку. В обоих Go-образах установлен
`NEWS_MINISTRAL=reserve`. Не запускайте резервную модель для новых задач,
тестов или восстановления. Сохраняйте исторические квитанции. Шлюз показывает
только Qwen, отклоняет запросы к резервной модели и проверяет готовность по Qwen.
В selective-v3 Qwen готовит текст, Go проверяет факты и ограничения. Спорные
черновики получают маршрут `manual` с `EDITOR_REVIEW_REQUIRED`. Не считать
отсутствующее ревью пройденным. Порядок согласования публикаций сохраняется.
Возврат модели в работу требует отдельного решения владельца.


## Расширение входящего сбора NEWS RU

Проверь tgfeed, TeleGraphite и механизмы nyan для Telegram, PyMax или
max-cli для MAX. Используй отдельный аккаунт MAX для чтения. Сначала
сравни их с существующими сборщиками 0.15.28. Сохрани PostgreSQL, Go,
Qwen и OpenCode 2.6.4. Проверяй курсор после перезапуска, поздние правки,
дубли сообщений и одинаковые события на разных площадках. При расширении
реестра сохраняй текущие опросы. Подтверди результат чтением из БД.

### План внедрения сбора Telegram и MAX на VM113

Следуй [плану внедрения в ТЗ](../TECHNICAL_SPEC.md#план-внедрения-сбора-telegram-и-max-на-vm113).
Начни с одного канала Telegram и одного MAX из каталога. Сравни штатный
сбор с прямым чтением через TeleGraphite или nyan. Для простого потока
Telegram проверь tgfeed → RSS, измерь задержку и считай его отдельно.
Для MAX используй PyMax или max-cli только при необходимости и с отдельным
аккаунтом для чтения. Оставь один активный маршрут на каждый канал.

Проведи записи через штатное хранилище и PostgreSQL до Go `news-prepare`.
Для каждой площадки предъяви ID, постоянную ссылку, время и результат
двух опросов. На копии проверь рестарт, правку и совпадение с RSS без
повторной подготовки. Расширяй прошедшие проверку маршруты партиями
до 10 каналов Telegram и 10 каналов MAX. Сверяй непрерывность RSS
и нагрузку после каждой партии. При ухудшении отключи только эту партию.
Укажи реально подключённые каналы, допуск к подготовке и причины отказов.
Проверяй входящий сбор без отправки постов.

## Параллельная доставка и подготовка по фактам

Проверяй условия раздела «Параллельная доставка и подготовка по фактам» в ТЗ. Планируй по одному заданию на каждый канал в окне 600 секунд. Проверяй одновременную работу двух контейнеров при задержке каждого из них, сохранность журнала MAX после пересоздания и отсутствие повторов при unknown. Различай передачу задания, внешнее подтверждение и сохранённую квитанцию.

Сохраняй согласованность лимита selective-v3 в инструкции и запросе. Проверяй прежние квитанции по исходному формату. Для `facts-v1` проверяй разрешённые действия источника и точные фрагменты доказательств до генерации. Не включай маршрут по одной лишь доступности адреса.

## NEWS RU 0.15.28 · переход на selective-v3 · 20.12.2026

На VM113 20 декабря в 08:23:30 МСК включён `selective-v3` для новых материалов
на Go с OpenCode 2.6.4. Проверка целевых показателей и первой доставки продолжается.
Разделы ниже о прежних режимах сохраняют
силу для их воспроизведения и отката. Результаты прежнего выпуска не засчитывать
как доставку через обновлённый конвейер.

### Расширение источников без задержки выпуска

Следуй разделу ТЗ «Расширение охвата NEWS RU и приёмка источников».
Сверь исходные 66 RSS с реестром и журналами. Разбери 8 отказов по границам
ссылки и 5 транспортных ошибок. Для оставшихся 499 строк веди три группы
без пересечений (89 с RSS, 253 с мессенджерами без RSS, 157 остальных).
Проверяй сначала Telegram, затем MAX и параллельно RSS. Подключай партиями
через реестр без пересборки для поддерживаемых форматов. Сохрани NEWS v9,
привязку задания к ревизии реестра и опрос действующих лент.

Проверь отдельные права чтения, хранения, подготовки и публикации.
Подтверди штатное поступление в PostgreSQL VM113 реальной записи каждой
площадки Telegram и MAX с ID, временем и ссылкой. Проверь повторный опрос
и пересечение с RSS без дополнительных заданий. Не используй сессии
отправителей для массового сбора. Сравни нагрузку и интервалы без новостей
по обоим регионам до и после каждой партии, отдельно вечером, ночью,
в выходные и праздники по МСК. При деградации отключи только новую партию.
Укажи результат или причину отсрочки для 565 из 565 строк. Засчитывай
независимые редакции по собственным материалам, первая цель — 100,
условные следующие ориентиры — 200 и 350.

### Проверка редакционного конвейера

Выполняй раздел «NEWS RU 0.15.28 · переход на selective-v3» из
[ТЗ](../TECHNICAL_SPEC.md). Приоритет — устранение ложных отказов,
непрерывный сбор и первая подтверждённая доставка через Go в оба канала.

1. Зафиксируй ≥50 архивных новостей с ожидаемыми решениями до сравнения.
   Проверь в изоляции на VM113 обе версии на одинаковых входах, включая
   намеренные подмены чисел, объектов, мест, дат, отрицаний и оговорок.
2. Согласуй контракты Qwen, шлюза, Go и Hub для 1–3 предложений. Учитывай
   заголовок источника как отдельную опору, несколько связанных фрагментов,
   синонимы и эквивалентные величины. Сохрани защиту фактов, прав, времени,
   географии, ссылок, дублей и неизвестных исходов. Входной язык диагностический.
3. Различай PASS, WARNING и REJECT. Перед единственной адресной правкой
   Qwen сохрани причину, точный исходный ответ, опоры и попытку. Перепроверь
   результат. При риске, споре или неоднозначности привлекай Ministral.
   Запиши причину решения. Не засчитывай пропуск как успешное ревью.
4. Измерь автоматическое прохождение корректных новостей (≥80%), долю
   материалов с Ministral (≤20%) и пропущенные существенные ошибки (0).
   Сохрани прежние квитанции. Проверь откат, независимое ревью кода,
   фактические версии и действующий режим в рабочих контейнерах.
5. Проверь согласование конкретной публикации и паузы. Запланируй через
   Postiz и подтверди чтением MAX и Telegram независимо. Сохрани время,
   ID и ссылки. При неизвестном результате сначала сверь доставку.
6. Веди параллельно расширение до ≥100 уникальных работающих источников,
   продление допуска без перерыва и ручных подтверждений, восстановление
   и оптимизацию ресурсов по ТЗ. Не задерживай разрешённый выпуск ожиданием
   расширения каталога. Не увеличивай диски VM113 и не включай VM112.

### NEWS RU 0.15.28 · связанная опора фактов

При сохранении в Hub формировать отдельный claim на каждый точный фрагмент.
Текст утверждения повторяется для каждой его опоры. Проверять номер, точное
содержание, уникальность и принадлежность тому же материалу. Сохранять
группировку support и исходный запрос ревью без изменений. При ручной
редактуре выпускать новую ревизию со всеми опорами и проверкой именно её
текста. Не использовать склеенную цитату как подстроку источника.

При дословном совпадении в linked-v1 применять один адресный запрос
`linked_copy.md`. Перестраивать предложение без добавления дат и фактов
из соседних фрагментов. Для остальных причин сохранять `linked_repair.md`.
Сравнивать дату без года по дню и месяцу одновременно. Если инициалы
разделяют одно предложение на несколько фрагментов, указывать все нужные
номера. Нумерацию сохранённых материалов не менять. При воспроизведении
прежнего ответа проверять хеш исходной инструкции и неизменность входа.

Шлюз выбирает для точного промпта linked-v1 форму одного предложения с одной
группой ссылок. Сохранять полное предложение и проверять бюджет готового
поста. Не обрезать слова. Обработчик совместим с обеими формами ответа.

При `NEWS_GO_DRAFT_INSTRUCTION=linked-v1` готовить одно или два предложения.
Для каждого сохранять в `support` от одного до трёх точных фрагментов одного
исходника с номерами из `evidence_ids`. Короткий исходник не делить пополам.
При сравнении учитывать эквивалентные даты, числа, единицы и диапазоны.
Сохранять привязку к событию, месту, объекту и оговоркам. Для нескольких
опор, одного предложения или исправления обязательно ревью Ministral.
При исправимом отказе дать Qwen одну попытку правки конкретного предложения
с причиной и опорами. Сохранить исходный ответ и намерение до вызова.
Проверить заново. При повторном отказе проверки фактов использовать ревью
только для диагностики. Не публиковать неподтверждённое и не повторять
неизвестный исход. Для отката вернуть прежний образ и `evidence-v2` после
завершения активных заданий, сохранить журналы обеих версий.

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

## NEWS RU · VM113 · 19.12.2026

Применяй уточнение NEWS-05 от 19 декабря в [ТЗ](../TECHNICAL_SPEC.md) прежде прежних требований об отказе по языку. На 0.15.28 включай `NEWS_RU_INPUT_DIAGNOSTIC=1` согласованно в RSS и news-prepare только для news-ru-production-vm113 без перевода. Сохраняй сигналы парсера, Qwen, Ministral и Hub. Не блокируй по оценке входного языка. Проверяй русский результат, факты, права, географию, свежесть и дубли.

Для новых заметок включай `NEWS_RU_SOURCE_TITLE_REVIEW=1` вместе с NEWS_RU_SHORT_DRAFT, NEWS_RU_COPY_REPAIR и NEWS_RU_EXACT_FACTS, установленными в 1. Сверяй хеши обоих промптов V18 и совместимость шлюза. Передавай заголовок и текст источника вместе, сохраняй точные опоры. Проверяй смысл и существенные уточнения независимо. Не повторяй неизвестный исход. При копировании допускай только одну адресную правку. Сохраняй V17 для истории. Откат проводи согласованно после завершения активных операций с сохранением пауз.

Проверяй Go-кандидаты news-prepare и model-gateway с OpenCode 2.6.4 изолированно. Не считай тест на заглушке подтверждением рабочей генерации или доставки. Обновляй документацию и оба CHANGELOG при изменениях, публикуй в Doker-Postiz без запуска GitHub Actions.

## NEWS-GO-01 · порядок реализации

Доведи [шлюз](../deployment/model-gateway-go/) и [обработчик](../deployment/news-prepare-go/) до самостоятельных служб Go по [ТЗ](../TECHNICAL_SPEC.md). Сначала проверь контракты на одних входах, затем полный цикл с OpenCode 2.6.4, Qwen, Ministral и одноразовой PostgreSQL. Отдельно проверь отказ в доступе, потерю лидерства и запрет повтора неизвестного исхода. Сопоставь задержки, CPU и память. До переключения проверь откат шлюза, затем пары обработчик и OpenCode, без конкурентных писателей. Разделяй статус исходников, изолированных испытаний и внедрения на VM113.

## NEWS RU. Восстановление после превышения лимита класса

Сверь подписанный снимок, фактический том, лимит класса и долю временных фрагментов RSS. Следуй разделу «Контроль места для исходных ответов RSS» ТЗ. Для разрешённого обслуживания используй news_staging_maintenance.plan и reclaim_one в отдельном процессе C05. Сначала проверь точную партию на изолированной копии. Не вызывай синтетическую Compose-роль на рабочих данных. Подтверди повторное чтение с тем же receipt_id, нулевой повтор очистки, физическое освобождение и новый успешный опрос. Не подменяй замер под нагрузкой данными из прежнего окна или ожиданием без опросов.

## NEWS RU на VM113 от 15 декабря 2026 года

Выполни раздел D10–D12 об автоматическом продлении допуска из TECHNICAL_SPEC.md. Отдели постоянную подпись правил от автоматически подписываемых замеров, хешей, квитанций backup и изолированного restore. Переиспользуй наблюдатель, контроль свободного места, роста PostgreSQL и атомарную замену снимка. Добавь расписание и уведомление владельца с причиной и способом устранения. Проверь переход через прежний срок без ручного подтверждения SHA-256 и owner-lock, отказы и восстановление с сохранением ручных пауз. Приложи результаты чтения БД и проверки отсутствия дублей.

Переход с v2 выполняется через параллельную проверку без второго писателя. Сверить доверие, последнюю принятую последовательность и решения обеих схем, затем атомарно переключить единственного издателя. До проверенного перехода действуют проверки v2. При откате запрещены возврат к просроченному снимку и сброс истории. Это требование заменяет прежний порядок регулярного ручного продления только для NEWS RU на VM113 после миграции.

### Досрочное продление на VM113 и приём архива на OMV

Для предварительной проверки на Go обязательны две подписи политики, идентичность четырёх томов и запас байтов и inode, привязки семи писателей и трёх кластеров PostgreSQL. До остановки сверить паузу и точную ревизию. При диагностическом сравнении двух предварительных отчётов фиксировать имя расходящегося поля без содержимого. Не выполнять вторую проверку на Python в рабочем расписании для сравнения результатов.


После возврата писателей запускай единственное восстановление Go через restoreOnce. Не переключайся автоматически на повтор через Python при ошибке. Проверяй отдельное ожидание ресурсов на каждом этапе, общий срок, контрольные суммы всех 14 артефактов и чтение поискового индекса без отказавших шардов. Сравнение исторических квитанций отделяй от подтверждения новой копии на таймере.

Проверяй `storage-scan/poll-control` отдельно от родительского Go-модуля. До захвата сверь закреплённый исполняемый файл, внутреннюю сеть, ревизию и число RSS. В одноразовой PostgreSQL с RLS проверь смену ревизии, завершение активного опроса, потерю ответа после фиксации, обрыв до WRITERS_RESTORED и ручную паузу. При неизвестном результате сначала сверь состояние писателей и реестра. Не возобновляй опросы вслепую.

Проверь рестарт между записями документов и после фиксации пары в журнале.
Сохраняй `authority-job.json` последним. Сверяй существующие байты, запрос
и последнее поколение. Восстанавливай зафиксированную пару чтением без
повторного подписания. При расхождении останови выдачу. В отчёте различай
`WAITING`, воспроизведение архива и фактическую смену поколения с работой
сбора и подготовки по обе стороны прежнего срока.

Перенеси весь цикл продления с Python на Go на VM113 и OMV. Сравни решения
на одинаковых входах без второго издателя. Проверь досрочную копию, сбои,
просрочку и откат. Переключи без остановки сбора и подготовки новостей.
Подтверди по журналам и БД автоматическую смену допуска без пропусков.

Выполни одноимённый подраздел D10–D12. По журналам VM113 и OMV установи,
какое доказательство просрочилось и что задержало его обновление. Отдели
быстрые замеры от передачи архива. Пока действует проверенная пара копии
и восстановления, обновляй подписанные снимки со свежими замерами независимо
от приёма новой копии. Сохраняй исходные сроки всех доказательств.

Рассчитай старт от ближайшего срока архивных доказательств с учётом объёма,
скорости и длительности предыдущих циклов, ожидания таймера, проверки,
изолированного восстановления, переключения и запаса на повтор. Примени
единое время старта на VM113 и у подписанта OMV. Выбери более ранний
из двух моментов — плановые 11 часов после копии или ближайший срок
за вычетом запаса на весь цикл. Убери повторное ожидание 11 часов на OMV.
Проверь, что OMV принимает досрочную копию по этому расчёту и отклоняет
подмену подписи. Срок действующего допуска не меняй. После рестарта
продолжай текущий цикл без дубля. Освободи писателей сразу после
согласованного захвата. Передавай архив в фоне, не задерживая RSS и Go/Qwen.

Сверь манифест, SHA-256 и восстановление той же копии. До прежней границы
атомарно опубликуй новое поколение со свежими замерами и проверь его
у потребителей. При временной ошибке сохрани действующий комплект в пределах
его срока, повтори операцию и предупреди владельца о риске опоздания
с прогнозом и причиной. Не продлевай сроки искусственно.

В изоляции проверь задержку и обрыв OMV, рестарт, смену поколения, битую копию,
просрочку и восстановление с сохранением ручных пауз. На VM113 приложи время
начала и завершения этапов по МСК, прежнюю границу, запас при переключении,
ID поколений и данные PostgreSQL об опросах и подготовке до и после границы.
Подтверди отсутствие пропусков из-за продления, дублей и ручных подтверждений.
Сохраняй действующие правила согласования публикаций.

## NEWS RU от 13 декабря 2026 года

[Техническое задание](../docs/NEWS_RU_MULTISOURCE_SPEC.md) и [промпт выполнения](../prompts/NEWS_RU_MULTISOURCE_PROMPT.md)
задают расширение действующей редакции на VM113. Начать со сверки 565 записей
и 150 RSS. Использовать агент 0.15.28, штатный опрос, PostgreSQL и Postiz.
Считать редакцию один раз независимо от числа площадок. Сбор, подготовка
и публикация требуют отдельных прав. Проверить восстановление копии перед
изменением рабочей БД. Сохранять историю и паузы. Для первого поста согласовать
текст, ссылку, время по МСК и оба канала. Не запускать GitHub Actions.


E8 local follow-up, 10 December 2026: `a22n_final_capacity_observation.py`
coordinates two distinct nonce-bound challenge/receipt rounds, with one
exchange and one durable consume per round, no retry, monotonic sequence/time,
and `executable=false`. It is only an injected adapter seam; production wiring
must call the owner-trusted observer and durable v3 replay path directly. Do
not treat callback output, synthetic tests, or this coordinator as live
provenance or create authorization. A rejected post-consume final check may
leave evidence spent and requires reconciliation. The VM113 consumer/executor
remain fail-closed until authenticated observer transport, anti-rollback and
restore, writer fencing, atomic Compose/socket handoff, Linux read-back and
A22-N workload acceptance are completed.

Состояние промпта сверено 11 декабря 2026 года; датированные записи ниже
сохраняют историю прежних проверок и решений. Последний read-only статус VM113
ведётся в [`README.md`](../README.md) и
[`deployment/e8/VM113_NEWS_RU_PRODUCTION.md`](../deployment/e8/VM113_NEWS_RU_PRODUCTION.md):
RSS→PostgreSQL подтверждён для существующего образа, `new_collection` разрешён,
`new_preparation` закрыт bootstrap policy; прямой guest DNS к 47news не прошёл.
Не выдавай эти наблюдения за A22-N, полную production-приёмку или разрешение E9.

A22-N Docker 29 image contract update (4 December 2026): on VM102 the read-only Docker 29.1.3 containerd image store returned OCI target descriptor digests as local `.Id` for all five pinned roles. The lock v2 keeps `target_descriptor_ids` separate from config digests used only to verify archive bytes. Docker CLI may receive a locally inspected ID; Compose `image:` must use a pinned local tag alias derived from that ID and verified with inspect before rendering. Do not send config IDs to Docker or use a bare `sha256:` as Compose image syntax. This evidence does not authorize `docker load`, tagging, startup, or production allowlisting.

### Исторический срез тестового runtime VM102 — 4 декабря 2026, 11:37 Europe/Moscow

После проверки 08:56 VM102 один раз контролируемо перезагружена при нуле
контейнеров. После загрузки тот же UUID
`7d98e85c-89b0-427d-a602-e6918991106c` смонтирован как ext4 на
`/srv/max-postiz-e1`; Docker и containerd активны с корнями
`/srv/max-postiz-e1/docker-root` и `/srv/max-postiz-e1/containerd-root`.
Подтверждены ноль контейнеров, девять сохранённых image refs, 22,767,202,304 B
свободного места и успешный read-only NTP preflight к `10.20.30.143`.
Проверка подтверждает persistent mount и runtime roots после одного reboot;
это не capacity acceptance полного стека. A22-N не запускался: canonical/full-stack
receipts, доверенные owner/network/observer pins, Docker create/read-back,
атомарная привязка executor к Compose/socket и почасовой synthetic цикл
остаются закрытыми. Сверяй текущую квитанцию в E8 README; прежние snapshots ниже
считать историческими. VM113/D12 и рабочие серверы не менялись, VM112 не включалась.

### Историческая проверка целевого узла — 4 декабря 2026, 22:10 Europe/Moscow

Read-only SSH на Inspur `10.20.30.69` подтвердил VM102 running, но VM113 на этом
узле отсутствует. SSH-аутентификация на Proxmox `10.20.30.142` отклонена, поэтому
не делай выводов о текущем состоянии VM113/VM112. Не подменяй целевую VM113 на
VM102; повторяй read-only проверку только после восстановления доступа к узлу
VM113. На тот момент никаких изменений или запусков в этой сверке не было;
более поздний read-only статус VM113 за 11 декабря приведён в E8 README и runbook.

### Исторический idle baseline VM102 — 4 декабря 2026, 22:18 Europe/Moscow

Через read-only PVE QGA получены: MemAvailable 32,933,019,648 B, swap 0 B,
memory PSI some/full avg10/60/300=0.00, свободно 22,767,202,304 B на
`/srv/max-postiz-e1`, Docker и containerd active, контейнеров 0. OOM counters не
снимались. Это idle baseline, не capacity acceptance полного стека. VM102 может
использоваться только для отдельной Linux-проверки; A22-N workload target остаётся
VM113, статус которой сейчас не подтверждён.

Редакция 1.0.23, 5 декабря 2026, Europe/Moscow.
Это сохранённое задание для последующего запуска. Само создание файла
не разрешает исполнение этапов и не означает начало миграции production.

---

Ты работаешь над подпроектом `multifunctional-platform` действующего MAX Postiz.
Реализуй [техническое задание](../TECHNICAL_SPEC.md), максимально используя
готовый код. Конечный продукт — общая Docker-платформа с независимыми
экземплярами news, recipes, finance и trend_media, совместимым science_legacy,
MAX и Telegram, общей системой состояния/проверок/доставки и настройками профиля.

Первый релиз NEWS RU проходит отдельную D12/A22-N приёмку по разделу 10.1 ТЗ.
Актуальные наблюдения и блокеры A22-N фиксируются в
[`deployment/e8/README.md`](../deployment/e8/README.md).

### Исторический снимок VM102 до переноса runtime roots — 4 декабря 2026, 08:32 МСК

Приведённые ниже измерения относятся к состоянию до переноса Docker/containerd
на UUID-том; read-only проверка после reboot в 11:37 подтверждает новые пути и
их сохранение. До reboot проба на VM102
подтвердила 16 vCPU/32 GiB RAM, 30 GiB MemAvailable, нулевые memory PSI,
swap-in/out и OOM; контейнеров и A22N процессов нет. `pveversion --verbose`
показал отдельные package fields: `pve-manager: 9.3.1` и
`proxmox-ve: 9.3.0`; это разные пакеты, не конфликт версии. Текущий `du -sb` измерил 14,653,313,723 B в
containerd и 88,173,607 B в Docker root; dedicated mount имеет 38,554,636,288 B
free и уже содержит Qwen/Ministral weights и image archive суммарно
11,265,735,360 B. Перенос только измеренных root trees оставил бы
23,813,148,958 B free, или 10,682,757,406 B сверх 25% резерва. Это headroom до
утверждённых image pins, rebuild peak, БД/WAL, логов и backup, а не разрешённый
бюджет. До pin inventory и capacity plan storage roots не менять.
Qwen/Ministral model hashes в госте повторно проверены и совпадают
с `deployment/e2/models.lock.json`; Hy-MT в staged volume отсутствует.
Stage-образ `news-prepare` устарел относительно исходников; trusted
owner/network receipts и observer identity pin отсутствуют. Candidate executor
создан, но fail-closed отказывает при неподтверждённой атомарной привязке Compose
bytes и Docker socket (`A22N_EXECUTOR_COMPOSE_AND_DOCKER_SOCKET_BINDING_UNPROVEN`);
offline artifact-only reconciler теперь есть, но доверенного Docker-observation
collector, аттестованного capture и связи с executor нет; кандидат возвращает
только `authorization=false`. Это блокеры: не запускать compose и не начинать
72-часовой интервал, пока они не закрыты и не приняты независимым review.
Read-only QGA показал Docker 29 containerd snapshotter с 15 GiB под
`/var/lib/containerd` на root FS. Capacity guard обязан проверять и DockerRootDir,
и persistent root реально работающего containerd на том же закреплённом volume;
free bytes/inodes этого общего тома учитываются один раз. Предыдущий targeted
guard/observer/summary/executor snapshot был 138 passed / 6 skipped; OpenCode/
provenance targets — 156 passed / 7 skipped. После marker-path regression
актуальный полный E8 suite после reconciliation hardening прошёл 856 passed /
33 skipped (одна существующая deprecation warning); JUnit:
`data/check-runs/a22n-e8-20261204-postreconciliation/junit.xml`. Новые
41 candidate-reconciliation tests проходят; самостоятельный security review не
нашёл блокирующего дефекта в offline comparator. Закреплённый A22-N image
archive повторно проверен локально и read-only на VM102: OCI descriptor chain,
Linux/amd64 child, config IDs, labels, все layer bytes и Docker-save manifest
mapping соответствуют lock; размер 440,302,464 B, SHA-256
`8ce5b25151c033d56c4661e2cb43ec7cb795e1b1d012f2c09755f8aacbd913b5`. Это
подтверждает только целостность проверенных байтов и ref-to-config mapping,
не provenance, `docker load`, запуск или принятие runtime.
Точный helper временно
исполнен через QGA на VM102 в этом историческом pre-migration snapshot:
containerd root найден на `/` (`/var/lib/containerd`), полный sample отказал
по DockerRootDir кодом `CAPACITY_A22N_DOCKER_MOUNT_MISMATCH`; временные файлы
удалены. Этот отказ относится к pre-migration состоянию и заменён последующей
проверкой persistent runtime roots после reboot; полного stack sample всё ещё нет.
Для full-stack static candidate используй только canonical API
`deployment/e8/a22n_canonical_prestart.py::build_candidate` с
`a22n-canonical-stack-lock.schema.json`; см. статус и поля в E8 README.
Checked-in `a22n-canonical-input-manifest.json` остаётся `incomplete`, production
Compose pins/security evidence и production acceptance не установлены. Не повышай
manifest status и не выводи service inventory из fixture. `offline_full_merge_probe`
фиксирует исторический 18-service single-project render только как synthetic
model/dependency fixture; он не задаёт production topology и не подтверждает
external network boundary. Production — два Compose projects: control-plane owner
создаёт `internal=true` network; NEWS ссылается как `external=true` и содержит
только `profile-api`, `news-poll-worker`, `news-prepare`, без Postiz/OpenCode/
control DB. Пока нет owner identity/receipt или проверки cross-project связи;
сначала owner control plane должен создать и независимо проверить internal
network, затем NEWS может сослаться на неё как external. Это архитектурный
порядок, не разрешение на запуск. Регрессия читает и проверяет hash фактических
generated/control.yaml и generated/instance.yaml из snapshot; она не
подтверждает реальный network ID или связность проектов. Не поддерживай external
networks в execution validator и держи gate закрытым.

Отдельный artifact-only A22 receipt contract v1
(`a22n-external-network-policy.schema.json` и
`a22n-external-network-receipt.schema.json`) описывает externally pinned policy
и подписанные стадии `precreate` и `postcreate`. Он раздельно фиксирует Compose external ownership и Docker
`Internal`, привязывает host/project/instance/Compose/lock hashes, точные network
properties и endpoint identities; его CLI только проверяет артефакты и никогда
не обращается к Docker. Реальных owner key, policy pin, collector или receipt
pair нет; даже успешная синтетическая/подписанная проверка не открывает gate и
не доказывает правдивость наблюдения подписанта.

Дополнительный `a22n_control_network_binding.py` связывает policy v1 без её
изменения с captured owner/NEWS Compose bytes и canonical NEWS lock. NEWS lock
должен включать SHA owner lock, который независимо передаётся как trust input.
Сверяй manifest ref, local image ID, image-config SHA и source/build receipt
SHA references как разные значения; registry digest не является Docker config
ID, а наличие receipt reference не проверяет его подпись или содержимое.
Сверяй полные network attachments, включая aliases и IPv4/IPv6. Shared control
edge допускает только owner init/Postgres и NEWS `profile-api`; poll/prepare
используют отдельные DB маршруты. Binder всегда выдаёт candidate-only, без
owner trust pin результат incomplete. Не подключай его к execution gate и не
ослабляй canonical prestart external-network отказ.
Receipt verifier также ограничивает глубину JSON, требует уникальности
`container_name` и проверяет каждый адрес IPv4/IPv6 по ровно одной IPAM-сети
своего семейства и allocation range; gateway, aux, network/broadcast,
непокрытые или неоднозначные адреса запрещены. CLI читает только bounded
regular files без symlink/reparse traversal, включая nonblocking POSIX обработку
необычных файлов; unsupported safe-open primitives fail closed. Эти offline
проверки не являются runtime inspection или разрешением исполнения.

Пары `deployment/e1/compose.postiz-runtime.yaml` +
`compose.editorial-runtime.yaml` — отдельный восьмисервисный E1 offline candidate,
не selected E8 merge. Исторические E1 команды `build`/`run`/`up` в E1 README не
являются текущим разрешением. Digest Postiz 2.25.1 закрепляет только image
Postiz, не остальные image и не весь stack; E1/E8 receipts и production pins
не установлены. Полный точный input order — в manifest, не выводи его из
изолированного E1 candidate. Selected E8 candidate pins Postiz to the E3 2.26.0
VM100 test image ID listed in the E8 manifest. The hash-snapshotted E3 README is
source evidence: the offline regression checks text fields, but does not parse
receipt bytes or verify an image attestation. This single test image does not
establish a production image set or complete pins; the standalone E1 2.25.1
candidate remains a separate historical scope.

Исторический снимок проверок от 2 декабря 2026, не результат текущего HEAD.
Complete synthetic manifest/pin fixture и
positive regression canonical builder определены в
`deployment/e8/test_a22n_canonical_prestart.py`. На точном 0.15.28 targeted
A22-N команда `.venv\Scripts\python.exe -m pytest
multifunctional-platform/deployment/e8/test_a22n_plan.py
multifunctional-platform/deployment/e8/test_a22n_runtime_negative_cases.py
multifunctional-platform/deployment/e8/test_a22n_prestart_contract.py
multifunctional-platform/deployment/e8/test_a22n_canonical_prestart.py -q
--tb=short` дала 135 passed, 4 skipped (2 Windows symlink, 2 POSIX mode).
Также исторический снимок от 2 декабря: отдельный прогон остальных E8 deployment модулей, кроме этих четырёх, с
absolute paths и `PYTHONPATH=deployment/e8;profiles`: 442 passed, 14 skipped,
1 Starlette/httpx deprecation warning. Пропуски: POSIX flock; unavailable
disposable claims/feed PostgreSQL, `NEWS_PREPARE_HUB_TEST_DSN`, C05 PostgreSQL;
Windows symlink/POSIX modes; finance DB/fixtures; source-bundle symlink privilege;
volume-checkpoint symlink. Ruff, `py_compile`, five JSON Schema meta-validations
и `git diff --check` прошли. Не суммируй run scopes. Отдельный root
`scripts/check.py` run `20261202T032555Z-acb50f11` завершился: environment/package
exact 0.15.28, wheel tests 4/4, dependencies/lint/format/JS dashboard+app/browser/
diff прошли; только root pytest: 8,464 passed, 216 skipped, 0 failed/errors
(4,623.36 s). `postgres_requested=false`; skip причины включают отсутствующий
`TEST_DATABASE_URL`, платформенные POSIX/symlink/cgroup ограничения и monitor PG
config. Root check не включает `multifunctional-platform` suites и не доказывает
PostgreSQL acceptance. Ни один из этих прогонов не проверял live services,
Docker/runtime, VM или actual delivery; production acceptance не заявлена.
Candidate остаётся `candidate_only`; production inventory incomplete.
Приведённые ниже результаты — датированный snapshot локальных прогонов, а не
текущая full-stack или runtime acceptance; последняя offline merge проверка
описана в E8 README.
Узкий `a22n_prestart_contract.py` —
legacy fixture helper; downstream `a22n_plan.py` использует свой runtime-image
lock и остаётся отдельным candidate-only consumer. Его schema
`a22n-plan.schema.json` — v2 с `$id=a22n-plan-v2.json`, строго 0.15.28 и
`plan_status=candidate_only`. Учитывай downstream security contract: image-key
alias/ref/image ID pins, `llama_router` на прямом SHA ID, точные
`privileged=false` и `security_opt=[no-new-privileges:true]`; lock связывает
bridge/internal network definitions/options/IPAM с Compose service attachments,
runtime readback содержит dynamic network/container/endpoint IDs и MAC/IP.
Старый E8 candidate с Compose `service:news-prepare` наследовал DB/control
маршруты и остаётся только историческим evidence; canonical builder и lock schema
теперь отказывают такому режиму. Актуальный offline overlay использует отдельные
пространства: worker на нужных DB/control сетях и `opencode_rpc`, sidecar только
на `opencode_rpc` и профильной model-сети, с закреплённым приватным bind IP и без
host ports. NEWS-only wrapper должен переиспользовать pinned OpenCode 2.0.17,
писать только Basic-auth endpoint receipt в отдельный access volume и держать
Bearer token/config volume только у sidecar; request evidence остаётся у worker,
session workspace sidecar RW/worker RO по точному `location.directory`. Для
OpenCode V2 не задавай `OPENCODE_CONFIG`: проверь nested config, атомарно опубликуй
те же bytes как `/runtime/opencode.json` и запускай из `/runtime`; до приёмки
считай отсутствие `debug-config` readback на pinned 2.0.17 незакрытым gate.
Перед запуском очисти child environment от всех ключей с case-insensitive prefix
`OPENCODE_CONFIG`, включая `_DIR`, `_CONTENT` и будущие варианты.
Shared control-plane остаётся отдельным владельцем внешней сети/БД; не копируй её внутрь
профиля. Текущий overlay — лишь offline candidate: внешний owner, runtime
network/DNS/auth/readback/negative connectivity и derived image receipt не
подтверждены. Manifest остаётся incomplete, runtime acceptance не заявлена,
execution gate пуст.

После hashing bind root и secret file canonical builder повторяет полный
no-follow descriptor walk и сверяет конечный pathname с исходным inode и
device/mode/size/mtime/ctime; rename-and-replace должен быть отклонён. Для A22
QGA guest helper проверяй mount UUID до доступа к файлу, затем root:root parent
directories/helper, запрет group/other write и закреплённый SHA-256
`fae49b9f71aaf195a9bcf86bcf2bb362b226a11a9cd09e46f1de553a54a5ed7c`. Исполняй
только bytes, открытые через `O_NOFOLLOW` fd после проверки, сверяй fstat/path
identity до/после и повторно проверь UUID. Ошибки сообщай только стабильными
safe codes; не передавай stderr или содержимое helper. Windows skip POSIX harness
не является VM/runtime acceptance; gate и manifest остаются закрыты/incomplete.

Соблюдай шесть staged gates из §10.1 ТЗ. Сначала собери отдельно reviewed
immutable prestart lock: exact UI/API/support output image IDs, source/artifact
hashes, canonical merged Compose и per-service security/mount/network/ports/resource
policy. Lock описывает ожидаемое состояние и не доказывает build или наличие
контейнеров. Статический candidate plan всегда остаётся non-executable.

Для изолированного Compose-проекта `a22n-vm113-news-audit` и его тестового
тома на VM113 допускается отдельная
одноразовая exact-hash create-only authorization только на
`docker compose create --pull never --no-build`. Эта команда не принимает
`--no-start`; `create` создаёт только остановленные ресурсы. Read-only inspect
должен подтвердить точный набор сервисов, состояние каждого контейнера `created`
и отсутствие запущенных контейнеров. Authorization receipt
связывает exact lock/merged-Compose hashes, argv, VMID/project, UUID тома,
allowlist services/images/internal networks и одноразовый ID. Collectors, workers
и senders выключены; сети internal. В этом этапе нельзя запускать service/model/
observer/feed/journal или затрагивать боевой экземпляр NEWS RU на VM113
и VM112. Затем read-only
inspect остановленных containers/networks/volumes и сравнение resolved IDs,
images, mounts и Compose config с lock. При несовпадении остановись.

Для следующей фазы требуется отдельная exact-hash одноразовая authorization на
synthetic rehearsal, синтетические источники и адресаты, и runtime read-back.
Только после independent review lock/create/inspect receipts, rehearsal evidence,
observer deployment receipt и всех exact pins допускается отдельно сделать
72-hour plan executable. До этого executable allowlist пуст; candidate/missing/
unknown status должен блокировать любые side effects. Этот контракт ещё требует
кодовых изменений и фактических pins/receipts: prestart lock не утверждён, plan
остаётся candidate/non-executable, а runtime-фазы create/inspect/rehearsal/72h не
запускались. Прежние read-only image/config checks и local tests не являются
исполнением этих фаз или acceptance.

После gate зафиксируй workload, ресурсы и версии. На целевом стенде VM113
собери непрерывные 72 часа внешней телеметрии и почасовых квитанций синтетических
MAX/Telegram. Агент 0.15.28, только русский, MADLAD отключён, вызовов перевода
ноль. VM112 не включай. Предыдущие испытания на Inspur и окно D12 оценивай
по их собственным критериям. Часы между стендами не суммируй.
E9 согласуется отдельно.

## Прочитай до изменений

1. Родительский [AGENTS.md](../../AGENTS.md), текущие поручения владельца
   и инструкции фактически выбранного checkout.
2. [agent.md](../agent.md), [анализ проекта](../PROJECT_AUDIT.md),
   [ТЗ](../TECHNICAL_SPEC.md) и [CHANGELOG подпроекта](../CHANGELOG.md).
3. Актуальные исходники/CHANGELOG работающей версии и применимые инструкции
   проверки кода. Сведения аудита от 24 ноября — отправная точка, не вечная истина.
   Применяй только утверждённую версию `0.15.28` и её provenance-проверенный source
   snapshot/wheel; не переносить и не исполнять предыдущие версии. Не менять принятую
   версию внешних runtime-компонентов без отдельной E2 A/B приёмки.
4. Кулинарный пакет `MAX postiz recept`: концепция, общее ТЗ, архитектура,
   этапы, C01–C14/I01–I12, S01–S42 и пакет интеграции. Сохрани traceability.

Новые промпты сохраняй в `prompts/`. Работа по этому промпту не отменяет
ограничений источников, точных approvals, неизвестных исходов или историю решений.

## Главный инженерный принцип

**Максимально переиспользуй готовый код.** Сначала найди соответствующий модуль,
контракт, Dockerfile и тест; затем решай, какой минимальный адаптер нужен.
Не переписывай очередь, PostgreSQL, MAX/Telegram transport, quality journal,
резерв, claims/CAS, approval, мониторинг или recovery только ради новых названий.

На каждый переносимый компонент запиши `reuse/wrap/adapt/new`, исходный путь и SHA,
целевую роль, прежние регрессионные тесты, изменения контракта и причину нового кода.
При `new` покажи конкретную отсутствующую возможность. Не измеряй успех количеством
новых строк, сервисов или контейнеров. Предметный модуль не должен копировать core.

## Приоритет выпуска NEWS

Первой доведи до изолированной приёмки редакцию NEWS. Отдельный русский
pass-through профиль использует `topics.languages=["ru"]` и
`pipeline.translation="none"`; многоязычный режим остаётся отдельным вариантом.
До Hub ingestion сначала выполни deterministic source-intake gate из следующего
раздела: проверь policy точного URL и независимо оцени фактические title/body. Только
принятый intake-кандидат допускается к обычной NEWS-подготовке; перед draft потребуй
два независимых классификатора `proxmox/qwen35-9b` и `proxmox/qwen25-coder-7b`.
Оба должны вернуть строгое JSON-представление `language=ru`,
`reason_code=RU_CONFIRMED`, confidence не ниже 0.95. Сохрани каждую native completion
квитанцию и хеши контекста/результата в immutable claim event сразу после ответа и
обязательно до следующего model call и draft write; schema v5/v6/v7-to-v8 migrations
должны быть hash-pinned и идти прямым явным маршрутом, где PostgreSQL не принимает
исторический DDL.
Не считай
заявленную моделью confidence калиброванной точностью. Разногласие и низкую
уверенность фиксируй как terminal `review_required`, сбой/неполное доказательство —
как `blocked_unknown`; не запускай draft. Статический `language_hint`
источника храни отдельно от сигнала парсера и per-item evidence. Каждый enabled
RSS/HTML/JSON source обязан иметь `article_url_policy: {origin, path_prefixes}`;
disabled candidates могут не иметь его. Старые активные источники без policy не
считать совместимыми: проверка конфигурации/activation может остановить запуск до
collection; требуй отдельную аудируемую миграцию. Origin — точный HTTPS origin на
порту 443; сравнивай lowercase hostname без конечной точки и эффективный порт.
Проверяй URL каждой статьи по одному decoded path и segment-boundary prefix.
Защитная проверка collector возвращает `SOURCE_ARTICLE_URL_POLICY_REQUIRED` для
источника без policy. URL за пределами origin/prefix, traversal, encoded
separators/backslash и двойное percent-кодирование отклоняй как
`SOURCE_ARTICLE_URL_OUTSIDE_POLICY`. Не разрешай `/` catch-all. Доступность feed URL
не подтверждает права на статью; проверяй rights и условия отдельно. После проверки
сохраняй canonical article URL в Item/material, не заменяя его URL feed/страницы.

Для NEWS RU оценивай фактические title и body отдельно; сохраняй сигнал парсера,
source hint, отдельные признаки каждого поля и combined evidence раздельно.
Переиспользуй общий language/script evidence helper и набор distinctive non-Russian
Cyrillic characters для intake и preview; нормализуй язык к ограниченному base tag.
Combined evidence нужно только для аудита и не отменяет неизвестный/нерусский
результат title или body. Title требует минимум 6 букв, один русский лексический
маркер и 80% кириллицы; NEWS RU body — минимум 30 букв, один русский маркер и
80% кириллицы. Ограничь это послабление intake/preview NEWS RU явным профилем
`news_ru`, который выбирает отдельные RU/BG словари и порог. Default общего
classifier сохраняет исходные словари и два маркера. Отличительные буквы и словарь явных маркеров
других кириллических языков не считай русским.
Этот компактный словарь остаётся эвристикой: один русский маркер без распознанного
foreign marker не доказывает русский язык, и неизвестный кириллический язык может
пройти. Сохраняй независимую языковую проверку до draft; intake pass сам по себе
не разрешает подготовку или публикацию.
Этот лексический intake gate — предварительная эвристика, а не полноценный или
калиброванный языковой классификатор: общие кириллические слова могут встречаться
в других языках. Не заявляй его точность без adversarial-приёмки; положительный
результат не заменяет проверку конкретного разрешённого источника и независимые
языковые проверки до черновика. При сомнении оставляй материал в карантине.
Неопределённый/короткий title и недостаточные данные фиксируй как
`SOURCE_LANGUAGE_UNCERTAIN`; явный нерусский или смешанный title/body и нерусская
кириллическая письменность — как `SOURCE_LANGUAGE_NOT_RU`. Отсутствующий parser
tag и нормализованные `auto`/`und` — только отсутствие parser сигнала; тогда
решай по положительным раздельным title/body evidence. Явный конфликт parser/text
должен оставаться неопределённым. Запиши
`source_language_quarantined` с точной причиной и evidence до deduplication,
материала и задания подготовки; успешный intake запиши как
`source_language_verified`. Не создавай материал, dedup-результат или draft для
quarantined item. В audit entity записывай SHA-256 fingerprint внешнего ID, не raw
ID; parser-language evidence нормализуй и ограничивай длину перед сохранением. В preview используй `NEWS_RU_TITLE_LANGUAGE_UNCERTAIN` для
неопределённого/короткого title и `NEWS_RU_TITLE_NOT_RUSSIAN` для явно нерусского
title, не перезаписывая intake evidence. Сохраняй audit evidence. Для NEWS RU
разрешён opt-in `topic_match_mode=any_token`: одно целое слово из include-терма
может пропустить материал к последующим проверкам; подстрочные совпадения
запрещены. Права, язык, свежесть, excluded topics, dedup и ручное согласование
остаются обязательными.
Причину preview gate отказа сохраняй в terminal claim с точной observation и
revision; не пересматривай тот же неподходящий материал в каждом цикле.
Нерусский, смешанный, короткий или неопределённый материал не должен создать
черновик. Используй только точные источники/разделы из реестра с действующими
условиями; `.ru` не доказывает язык, а отсутствие перевода не даёт права на
републикацию. Для RU worker нет MADLAD readiness/network/вызовов. Сохрани
независимый review и все общие права, дедуп, claims, revisions, approval и unknown.
Перед записью poll outcome, включая success/failure/304, повторно прочитай
activation под коротким shared control-plane fence и держи его до завершения
NEWS DB commit. До fetch создай durable control-plane lease с точными
instance/source/profile/activation revisions и `poll_id`. Закрывай его только
после выхода из внешней NEWS connection transaction, то есть после подтверждённого
commit. Пауза сначала фиксирует `pause_pending` и блокирует новые leases. Worker
закрывает lease только после подтверждённого NEWS commit; API повторяет тот же
pause command после того, как все leases стали terminal, и фиксирует `paused`.
Не снимай lease по TTL; неизвестный NEWS commit, потеря процесса или ошибка
закрытия lease блокируют новую обработку и требуют сверки точного `poll_id`.
Для нового poll до lease запроси assertion у отдельного per-instance issuer.
Issuer сам перепроверяет актуальные подписанные storage policy/snapshot/ready
под snapshot lock; worker не получает issuer DB DSN, таблицу assertions или
возможность передать самодельный receipt. Используй internal-only RPC сеть
только между worker и issuer с отдельным profile bearer secret. Registry v7
потребляет assertion атомарно с lease/event, сохраняет точный immutable JSONB
receipt и возвращает его worker только через read-back durable event до fetch.
Если assertion/lease/receipt имеют unknown или read-back отсутствует, fetch
запрещён. Не создавай другой poll ID и не повторяй внешнее действие. Истечение
допускает reissue лишь после доказательства в БД, что lease отсутствует.
Миграция v6→v7 явная, без изменения исторических событий.
Для bounded reconciliation используй `news_poll_reconciliation.reconcile_poll_lease`:
прочитай control lease и immutable NEWS event по точным instance/source/poll ID,
проверь state schema/hash и закрывай только активный lease с одним допустимым
исходом. Нет события/полного snapshot — `hold_unknown`; конфликт IDs, state или
hash — `conflict`; потерянный ответ закрытия — `finish_unknown`. Не делай fetch,
не снимай lease по времени и не выводи `aborted` из отсутствия NEWS event.
Финишер запускай только на отдельном новом idle control-соединении; требуй
top-level commit boundary и точный read-back terminal state/outcome прежде чем
возвращать `reconciled`; не приписывай изменение строки этому вызову, если
идемпотентный finisher не различает новую запись и совпавшее terminal состояние
(`mutation_performed=null`). NEWS schema v8 сохраняет в каждом новом immutable
poll event точные `activation_revision` и `profile_revision` из lease для success,
not_modified и failure. Reconciliation сверяет обе ревизии между NEWS event и
control lease до закрытия. Исторические v7 events мигрируют с `NULL` без backfill;
такие записи остаются `hold_unknown` и требуют отдельной сверки. Не заявляй
совпадение для старых событий без доказательств. Ручной/PostgreSQL acceptance
и развёрнутый операторский запуск остаются отдельными проверками.
CLI запускай только на disposable instance после окончания D12, не в активном
soak или на рабочем сервере. Проверяй structured status/exit code без fetch;
затем отдельным чтением подтверди poll lease и тот же pause command.
API и NEWS poll worker имеют отдельные per-instance control DB logins и secret-файлы:
API управляет профилем и паузой, worker только читает свой scope и вызывает две
lease-функции. Admin/schema credentials не подключаются к runtime; worker не
получает права менять activation, pause requests, targets, approval или sender.
Advisory fence дополняет durable lease и не охватывает HTTP fetch.
Остальные редакции допускаются по одной после NEWS; их код можно разрабатывать
параллельно только в изолированных тестах. Production cutover и реальные отправки
относятся к E9 и требуют отдельного прямого поручения.

## D10–D12: объём данных и восстановление

Перед запуском сборщика со схемой NEWS v10 перенеси собственную БД
экземпляра на паузе штатной ролью миграции. Сохрани ревизию и ID квитанции
C05 для новых наблюдений. Для исторических строк без этих полей сохраняй
NULL и проверяй точную связь с архивом по независимым доказательствам.

Перед запуском D12 проверь текущий unit и журнал по
[инструкции наблюдения](../deployment/e8/D12_EXTERNAL_MONITOR_WINDOW.md).
Дай активному окну завершиться на OMV. Сохрани исходный журнал и проанализируй
его вместе со статусом Proxmox, watchdog и доказательствами нагрузки.

Инвентаризируй per-instance и shared volumes, bytes/inodes, PostgreSQL relation
sizes без двойного учёта и cluster WAL отдельно, C05/raw/media, Postiz, Temporal,
search, backups, Docker и temp. Считай рост и прогноз до hard floor. Retention
policy versioned и synthetic-only; inventory rows валидируй по
`profiles/retention-record.schema.json`, а C05 evidence — по
`profiles/c05-archive-restore-proof.schema.json`. Для C05 archive ref сохраняй точную
положительную `asset_revision`; legacy verification booleans не являются proof.
Неизвестным классам, старым использованным
источникам, claims/approvals/dispatch/receipts/pins, sending/unknown, карантину,
спорам и holds назначай сохранение. Сначала read-only report и конкретный dry-run.
Архивируй только после manifest, независимого read-back, restore proof и CAS/
повторной проверки holds; физическое освобождение измеряй отдельно. Локальный E8
C05 synthetic fixture доказывает только копирование одного dry-run кандидата на
отдельное устройство с полным read-back; CLI до открытия SQLite требует marker-bound
disposable root и точные instance/role store markers. Он сохраняет исходник и не
вызывает purge authorizer. Перед учётом archive ref повторно валидируй proof против
текущих policy revision, instance/profile, resource/asset ID/revision/hash/size и
archive volume; caller booleans и самохеш не доказывают подлинность и не разрешают
purge. Это не заменяет runtime backup/restore/retention acceptance.
Ротацию резервных копий проверяй отдельно через
`profiles/compose.backup-rotation.yaml`. Закрепи SHA подписанного каталога
и проверь фактический состав архива, все хеши, последнюю восстановимую
копию, активные удержания и транзитивные зависимости. Приёмка удаления
требует повторной сверки текущей ревизии и ссылок под блокировкой.
Проверь отдельную роль `compose.backup-rotation-apply.yaml`: один
независимо утверждённый пакет, сохранение исходника при сбое до удаления,
повтор по тому же пакету и совпадение защищённых байтов после восстановления.
Первый синтетический каталог выпусти отдельной ролью
`compose.backup-rotation-issuer.yaml` из подписанного архива D10.
Закрепи оба SHA, полный состав писателей и компонентов и проверь отказ
при подмене одной из квитанций на архивном томе.
Повтори выпуск с новой копией и закреплённым предшественником. Отдельным
Compose-запуском опубликуй ревизию под блокировкой. Проверь неизменность
старых строк, удержаний и байтов и отказ при конкурентной замене каталога.
Для шифрованного хранилища проверь отдельную квитанцию
`attest_encrypted_backup.py`. В архиве оставь шифротекст и связанные
доказательства. Проверь отказ при подмене SHA открытой копии или подписанта
и выпуск каталога в роли без ключа расшифровки.
Проверь контейнер `compose.backup-openpgp-verifier.yaml` с точным
набором SHA пакетов GnuPG, без сети, с ключом только для чтения и
открытыми байтами во временной файловой системе контейнера.
Не удаляй WAL
вручную, не используй VACUUM FULL автоматически, не обслуживай Postiz/Temporal
универсальным SQL. Hard floor/missing mount/stale critical metric блокирует новые
тяжёлые входы; отправка требует запаса и надёжно сохранённого durable attempt.
Не меняй текущий D12 soak; fault injection и VM113 проверки проводи на отдельной
синтетической копии после окна.

После естественного завершения capacity окна проверь JSONL через
`deployment/e8/summarize_capacity_window.py`: используй ожидаемые count/period/span,
закреплённые планом наблюдения; минимальную длительность окна оценивай по UTC
wall-time меткам наблюдателя. Guest uptime отдельно проверяется на монотонность,
непрерывность и пересчитывает скорости, но его небольшой clock drift не должен
обрезать полный wall-time интервал. Для capacity gate передавай RAM, free bytes,
inode floors и минимальную долю guest uptime от UTC wall-time из актуальной
versioned/approved policy; это позволяет обнаружить паузу VM при полном wall-time.
`minimum_guest_elapsed_fraction` обязательна в measurement evidence схемы и runtime
validator `storage-policy-v2`, а не только в CLI summary.
Для A22-N дополнительно требуй `summarize_capacity_window.py --require-psi` и
положительные `--minimum-docker-root-available-bytes` и
`--minimum-docker-root-available-inodes` из утверждённой capacity policy. Этот
режим требует отдельную пробу файловой системы Docker `data-root` и persistent
root работающего containerd, стабильные identities обоих корней на том же
закреплённом volume во всём окне и отдельный контроль bytes/inode на этой общей
файловой системе; наличие данных только на `/srv/max-postiz-e1` недостаточно.
Каждый sample также должен содержать полный Linux PSI набор cpu/memory/io,
конечные avg10/60/300 в диапазоне 0–100 и неубывающие monotonic totals. Сохраняй
в отчёте полноту и фактические максимумы avg10 без самостоятельного назначения
PSI порогов. Без Docker root samples или обоих порогов acceptance не проходит.
Старые D12/OMV журналы читаются без PSI и Docker root; общий D12 parser их
отбрасывает.
Не придумывай пороги из одного замера. Без любого
обязательного floor или uptime-ratio статус будет
`not_assessed`. Summary returns
`thresholds_authentication=caller_supplied_not_authenticated` and
`input_authentication=unkeyed_sha256_only`; хеш не является подписью, отдельно
сверяй thresholds с разрешённой policy. Он всегда оставляет
`full_d12_acceptance=false`; отдельно коррелируй Proxmox, app watchdog, смешанную
нагрузку, DB/backup/restore и профильные SLO.

Read-only maintenance CLI может вывести один детерминированный
`retention-review-proposal-v1` только после того, как caller-supplied row snapshot
прошёл archive candidate plan и связан с валидным C05 read-back/restore proof.
Привяжи storage report, expected row revision и policy/record/proof digests; proposal
не является подтверждением актуальности строки БД или аутентичности self-hash proof.
Добавь offline preflight, который валидирует digest и пересобирает proposal по явно
переданным актуальным snapshot/policy/revision/proof/report; изменения hold, policy,
row revision или proof должны закрывать preflight. Его успех не является live-read,
lock/CAS или разрешением на purge; это повторяет только проверяемую часть контракта.
Проверяй также численные возраста capacity sample, verified backup и restore test
по policy; отсутствующее, устаревшее или датированное из будущего значение
блокирует proposal независимо от caller-supplied gate boolean. Сравнивай все три
timestamp с одним текущим UTC временем; не своди отрицательный возраст к нулю.
При hard floor, отсутствии обязательного тома/метрики или ненадёжном учёте
PostgreSQL проверку пакета блокируй даже при свежем backup/restore.
При превышении бюджета класса проверка конкретного пакета допустима
с полными свежими метриками и достаточным общим резервом.
Измеряй WAL один раз на кластер за снимок и используй `postgres_clusters`
для кластерного бюджета. Расхождение значений внутри кластера блокирует
допуск, повтор записи той же БД в этом кластере делает снимок невалидным.
Для PostgreSQL используй `storage_postgres_metrics` из образа D11.
Подключай только отдельный scoped login. Собирай снимок целиком и проверяй
остальные компоненты до подписи и допуска.
Для volume counters используй `storage_volume_metrics` в namespace с
закреплёнными монтированиями. Не выводи часть снимка при пропавшем томе,
подменённом устройстве или двух записях об одном устройстве.
Для каталогов компонентов используй `storage_component_metrics`. Не
складывай пересекающиеся каталоги и не подставляй ноль вместо недоступной
метрики. Общий запас проверяй по счётчикам смонтированного тома.
Для подписания объединённых метрик используй `produce_storage_snapshot`.
Сверяй точную политику и независимую квитанцию о проверенных backup/restore;
подключай проверенные сборщики непосредственно перед публикацией. Не
обновляй время просроченного измерения.
Для штатного запуска используй `storage_snapshot_publish` и отдельные
директории результата, доказательств и ключей. Блокируй параллельную запись
и замену на более старый снимок. Перед сбором снимай готовность, а после
публикации привязывай её к точному SHA. При сбое сохраняй предыдущие байты
для сверки и блокируй новые операции даже при свежем предыдущем снимке.
Для фактов о backup/restore используй `storage_recovery_evidence` с
независимо полученными SHA квитанций и полным набором компонентов
конкретного экземпляра. Подтверждай восстановление совпадением отпечатков.
Для D10 сверяй `storage-checkpoint-boundary-v1` через
`verify_coordinated_recovery`. Подпись принадлежит координатору, который
фактически удерживал писателей вне всех операций захвата.
Для Docker-писателей применяй `hold_checkpoint_writers` под блокировкой
административного координатора. Закрепи точные ID и сверяй границу до и
после каждого захвата. При сбое не возобновляй писателей автоматически.
Для visibility переиспользуй нативный snapshot из
`check_e3_search_restore.py`. Включи репозиторий в хешируемый архив,
восстанови точный UUID с read-only mount в пустой узел и сверь mapping,
количество и содержание записей. Отдельно восстанови БД Temporal и
подтверди workflow через штатный API.
Для завершённого синтетического workflow используй
`terminated_workflow_fingerprint` с одним закреплённым run ID. Сверь
SHA истории и visibility между источником и изолированным восстановлением.
Для черновика Postiz сверь точный ID, привязку к интеграции, текст, дату
и состояние `DRAFT` через `draft_recovery_fingerprint` и сравни хеш полного
ответа API до захвата и после восстановления.
Для NEWS проверь одним пакетом основной журнал редакции, обе БД Postiz и
Temporal, native visibility, Redis и uploads. Закрепи состав писателей
до первой остановки и сверяй границу вокруг каждого захвата. Разверни
пустые тома и БД в закрытой сети, восстанови uploads до запуска Postiz,
затем сравни черновик, байты связанного файла, workflow и состояние
`unknown` с защитой от дубля. Прими копию вне ВМ, убери временную исходную
копию и повтори чтение сервисов уже из возвращённого архива.
Включи том C05 с базой манифеста в общее окно. Сверь исходный pin
через `fingerprint_c05_checkpoint_pin` с публичным ключом вне архива.
Проверь ссылки на права и запрет удаления закреплённой ревизии в клоне.
В плане D11 для такого checkpoint явно закрепи C05 в составе компонентов
и писателей. Проверь отказ, если новый подписанный план пропустит C05.

До D11 runtime admission реализуй отдельный P2 path gate для общего каталога
с `.snapshot.lock`: это выделенный реальный каталог на точном закреплённом
storage mount, владелец — точный общий UID publisher/consumer, режим `0700`.
От закреплённой trusted boundary проверь каждый компонент пути без symlink,
недоверенного владельца или untrusted-writable directory; закрепи и сравни
directory identity и mount/device identity. Проверяй каталог и parent chain
до любого открытия или создания lock; при ошибке не должно быть lock side
effect. Оставь сам lock regular, владельцем того же UID и `0600`.
В инвентаре общего D10/D11 окна отдельно укажи admission path, mount/device,
owner/mode, boundary и всех писателей. Это не заменяет отдельное включение C05,
его pin и writer в общий checkpoint. Пока код и runtime receipt не подтверждают
эти условия, P2 считается незакрытым; локальная фикстура и документальный контракт
не являются runtime acceptance.

Для каждого Compose consumer с `required` mode добавь deployment pins
`STORAGE_ADMISSION_DEVICE` (`major:minor`), `STORAGE_ADMISSION_MOUNT_ROOT`
(decoded mountinfo root) и `STORAGE_ADMISSION_DIRECTORY_INODE`. Они должны
проверяться до чтения файлов admission и после lock; файлы и lock обязаны иметь
тот же текущий mount ID, что и каталог. Dynamic mount ID не является pin между
boot. Не разрешай auto-repin и используй `bind.create_host_path: false` для
каждого admission mount. Код без настоящего deployment pin fail-closed.

Подними штатную схему PostgreSQL 0.15.28 миграциями Alembic. Создай
fixture через обычный Hub с локальными синтетическими inbox. После
возврата архива сверь связи материала, черновика, ревизии, согласования,
dispatch и единственной попытки с `unknown`. На паузе не должно быть
новых эффектов. Повтор входного материала не должен создать дубль.
Для переносимого архива используй `portable_checkpoint_seal.py`.
У роли сохранения только публичный ключ. У роли восстановления отдельный
секретный ключ. Закрепи fingerprint шифрующего подключа и оба SHA, затем
сверь подпись D10. Сохраняй доступ к старым ключам, пока от них зависят
копии, и проверь чтение после ротации.
Проверка переносимого пути включает повторный старт изолированных
сервисов из возвращённого шифротекста и штатный read-back всех компонентов.
Для больших архивов установи одинаковый `--max-archive-bytes` на упаковку
и распаковку. Сверь лимит с доступными байтами и inode при одновременном
хранении архива и распакованного клона. Проверь отказ при заниженном лимите.
Для лимита выше 32 МиБ передавай `--destination-budget` и отдельно
закреплённый SHA плана. Проверь отказы на реальной нехватке байтов, inode
и при подмене или исчезновении заявленного mount.
На `portable_checkpoint_seal.py seal` и `open` тоже передавай план с SHA
и отдельный `--max-output-bytes` для каждого результата. Для шифрования
оставь запас на служебные байты, для открытия используй подтверждённый
размер исходного архива. Проверь отказ при усечении даже при нулевом
коде GnuPG и отсутствие опубликованного неполного файла.
Выпускай `support.json` через `storage_support_issue` с отдельным ключом
и независимо закреплёнными входами. В Compose снимай готовность до сбора.
При отказе issuer оставляй допуск закрытым.
Байты классов получай через `storage_class_metrics` с точной политикой и
закреплённой привязкой таблиц. Не подставляй нули вместо неполного измерения.
Для фактов готовности используй `storage_application_evidence`. Сверяй
штатные health endpoints, PostgreSQL и права роли журнала без пробной
записи. Допуск всё равно требует записи durable attempt штатным маршрутом.
Для повторяемого сбора используй `run_storage_observation_cycle.py` и
`compose.storage-observer.yaml`. Цикл снимает готовность до измерений.
При отказе до публикации старый снимок сохраняется, а допуск закрыт.
Передавай закреплённые SHA через подписанный `storage-cycle-pins-v2`.
Включай SHA границы D10. Issuer сверяет её с `storage-recovery-plan-v2`,
подписью отдельного координатора и SHA квитанций. Publisher сверяет тот
же SHA границы в подписанном support v2. Старые v1 сохраняй для аудита.
Передай издателю SHA файла support из результата issuer текущего цикла.
При подмене сохраняй прежний снимок и держи допуск закрытым.
Сохраняй последний номер и хеш комплекта. При восстановлении старого
тома сверяй их с доверенным источником до возобновления наблюдения.
Для расписания используй шаблоны `deployment/e8/systemd/max-postiz-storage-observer@.*`.
Период подтверждай по фактической длительности цикла и TTL политики. До
приёмки VM113 оставляй рабочее расписание выключенным.
Proposal должен связывать checkpoint/volume identity,
устанавливать `apply_allowed=false`, `source_removal_allowed=false` и
`purge_authorization_required=true`, а также перечислять все повторные проверки
актуальных связей/holds и C05 authorizer. Не добавляй к этому пути исполнение или
удаление исходных байтов.

Для NEWS новых сборов и подготовок используй `storage_admission.check_storage_admission`
поверх действующих D11 gates. Compose обязан задавать
`EDITORIAL_STORAGE_ADMISSION_MODE=required` и монтировать `policy.json`/`snapshot.json`
только read-only. Проверку нового poll выполняй после read-only due/activation checks
и до durable lease/fetch; проверку новой подготовки — после чтения/recovery имеющегося
claim и read-only preview, но до нового accepted-candidate claim, model call и ingestion.
Не блокируй read/digest/preview, reconciliation либо recovery существующей попытки.
Отрицательный deterministic preview должен один раз записать terminal claim, даже при
capacity warning, иначе материал будет повторно проверяться каждый цикл.

Unset mode оставлен только для прежних unit harnesses вне обязательного Compose;
пустой/неизвестный режим или input dir без режима блокирует. `synthetic_test` разрешён
только при `E8_SYNTHETIC_TRANSPORT=1` и synthetic dry-run policy. `required` не должен
принимать synthetic policy; он принимает только отдельные storage-policy-v2 и
storage-snapshot-v2 с полным scope/evidence и pin exact policy bytes через
`EDITORIAL_STORAGE_ADMISSION_POLICY_SHA256`; policy и snapshot также должны иметь
Ed25519 подписи от отдельно provisioned trusted keys. Policy authority до подписи
проверяет exact D12/registry/backup/restore artifacts и authorized approval для
точной policy/revision/scope; hashes сами по себе этого не доказывают. D12 evidence старше семи дней и policy validity дольше
семи дней блокируются. Тестовые v2 fixtures не являются D12 evidence и запрещены для
runtime. Не выдавай synthetic thresholds за runtime бюджеты. NEWS collection/preparation,
Recipe job claims и Trend Media image/video submission подключены
к D11 runtime admission. Для каждого нового тяжёлого входа остальных профилей
добавляй отдельную admission-точку перед durable claim и внешним/model/provider
вызовом; сохраняй receipt в immutable событии попытки. Recovery, reconciliation,
polling и чтение существующих задач не блокируй новой admission-проверкой.
Оба Trend Media runner отклоняют legacy `disabled` decision без valid receipt;
unit tests передают только явные синтетические квитанции. Не используй unset mode
как способ обхода D11 admission.
Сериализуй все admitted submit claims per-instance под `READ COMMITTED`, чтобы
запрос после advisory lock видел актуальное состояние. Только receipt `warning`
ограничивает новую генерацию при наличии другого job в `submitting`,
`submit_unknown`, `submitted` или `running`; неизвестный исход удерживает лимит до
сверки. `allowed` проходит сериализованный claim без этого concurrency cap.
Для Recipe проверяй warning в S04 `jobs.claim` после выбора новой accepted job и
до claim_request/state transition/C03 bind; сериализуй по instance. Warning
запрещает новый claim при любом активном Recipe job (`activating`, `running`,
`finishing`). Сохраняй receipt в той же строке `claim_request`; replay исходного
worker/request ID не выполняет capacity check повторно. Blocked job остаётся
accepted, а существующие read/recovery/replay пути не блокируй. Отклоняй
`disabled`/unset-mode decision для нового Recipe claim; Compose `required` не
заменяет fail-closed поведение самого S04.
Для Finance historical import валидируй canonical batch digest и instance, затем
проверь exact committed replay под per-instance advisory transaction lock. Только
новый batch проверяет `new_collection` до первой записи fact. В одной транзакции
фиксируй все факты и append-only `ingest_batches` row с batch hash, bounded receipt,
count и результатом; exact replay отдаёт прежнюю запись без повторной обработки.
Проверяй сохранённую receipt перед replay. `finance-ingest` Compose обязан
использовать `required`, pinned read-only signed inputs и отдельные trusted public
keys; preview и schema initializer не получают этих прав. Schema v4 принимает
только exact известный v3 DDL hash для аддитивной миграции, неизвестные схемы
не меняй и сохраняй отказ до отдельного migration plan.
Для любого `publish_send` (`max_send`/`telegram_send`) S03 сам вычисляет `new_send`
по подписанным per-instance метрикам после проверки permit/binding/fence, но до
атомарного consume durable attempt. Не доверяй квитанции, присланной S23. При
допуске включай точную bounded квитанцию в неизменяемое событие consume до вызова
транспорта; при блокировке оставляй эффект prepared и возвращай известный 429 с
`STORAGE_ADMISSION_*` reason code без native callback. Только явно временные
причины (stale sample, hard floor, class budget, service unavailable) имеют
`policy/wait`; ошибки конфигурации, подписи, scope, покрытия/метрик и неизвестные
коды требуют `dependency/operator`. S22/S23 сохраняют code/category/recovery без
транспортного retry. Unknown/consumed/reconciliation пути не переоценивай.
Пауза профиля сохраняется; capacity допуска не заменяет approval или target policy.
При `allowed_with_warning` NEWS collection ограничивает параллелизм одним source на
цикл и повторно проверяет gate у каждого due source непосредственно перед lease.
Возвращай только bounded warning receipt с policy ID/revision, без snapshot/секретов.
Каждый admission receipt связывай с SHA-256 точных raw bytes policy и snapshot,
profile/instance/operation и сохраняй долговечно до тяжёлой работы: для poll — в
immutable NEWS poll outcome state с покрытием `state_hash`, для NEWS preparation — в
initial immutable claim event до model/ingestion; NEWS runtime grants могут читать
неизменяемый claim journal только в изолированной БД экземпляра для идемпотентной
проверки receipt, без UPDATE/DELETE event. Для Recipe — в durable S04
`claim_request` до C03 bind, для Trend Media — в submit-claim event до ComfyUI. Не
копируй содержимое policy/snapshot или пути в логи. Если poll
outcome commit неизвестен, сохраняй active lease до точной сверки и не запускай
повторный poll.

## Этап 0: установи точную базу

1. Проверь Git status и существующие рабочие деревья, не удаляй и не прячь
   пользовательские изменения. Используй подходящий checkout; новая ветка —
   `codex/…`, если она нужна. Само имя рабочей папки не определяет версию.
2. Повторно прочитай установленную версию, путь реально импортируемого модуля,
   wheel metadata/RECORD и health. На дату аудита runtime VM112 — 0.15.28,
   `/opt/max-postiz/src` — 0.14.8, родитель на D — 0.15.18,
   локальный `origin/main` — 0.15.22. Не переносить старый `src` вслепую.
3. Исходники 0.15.28 найдены в рабочем дереве
   `C:/Users/Михаил/.codex/worktrees/telegram-unknown-recovery/20261011-Max postiz`.
   Его HEAD `aed194d` не включает все незакоммиченные правки. Зафиксируй точный
   исходный snapshot/patch, сверь с установленным wheel и тестовыми доказательствами.
   Не редактируй чужую продолжающуюся работу; при несовпадении собери проверяемую
   базу отдельно и явно обозначь нерешённые расхождения.
4. Определи действительно используемую БД по конфигурации процесса, а не имени
   Docker-контейнера: аудит обнаружил разные счётчики старой и активной БД.
   Изучай DSN/секреты только в памяти, не печатай их.
5. Сними read-only состояние sending/unknown, mutation/dispatch leases,
   preparation claims, recovery-политик, пауз и последних подтверждений.
   Старый unknown с валидным карантином не равен обычному незавершённому Send.
6. Сделай source/reuse/license/release manifests и карту хранения/сетей.
   Зафиксируй отдельно образы Postiz, gateway, identity, supervisor и модели.
7. Проверь доступность, место и ресурсы изолированного стенда. На дату аудита
   VM113 и VM130 остановлены; диск VM112 заполнен на 97%. Не запускай тяжёлую
   сборку на production. Для доступа Windows при прежней конфликтующей маршрутизации
   использовалась привязка к Wi-Fi 10.20.30.93; не меняй сеть самовольно.

## Реализация по этапам

Для отдельного E1 offline candidate render используй только новые
`deployment/e1/compose.postiz-runtime.yaml` и `compose.editorial-runtime.yaml`.
Он содержит восемь сервисов и не является выбранным E8 NEWS RU merge:
см. `offline_full_merge_probe` и E8 README. Исторические E1 `up`/`build`/`run`
команды не дают текущего разрешения на запуск.
Не подключай `compose.integration.yaml` или `integration.py`: это синтетический
test harness с fixture DB/trust auth. API запускай exact 0.15.28
`editorial-agent serve --api-only`; подготовку — отдельным prepare-only адаптером
над `ReserveServerCycle`, без API/dispatch/отправителя. `profile-api` остаётся
отдельной ролью с собственными endpoint-ами. Рендери Compose только offline с
синтетическими env, без `up`, `create` или Docker runtime. Требуй hash-backed
immutable pins и receipts для каждого image и подготовленного launcher; пока их
нет, сохраняй canonical manifest `incomplete` и не объявляй E1/A22 accepted.
Worker обязуется вызывать только `ReserveServerCycle.prepare_once()`; регрессия
должна использовать реальный класс и подтверждать ноль вызовов `run_once()`,
`_schedule()` и `HourlyArticleCycle.publish()`. E1 пара содержит отдельную
редакционную БД; в выбранном E8 candidate эта дублирующая E1 БД/API/worker
удалена в пользу generated E3 DB/profile-api, а model-gateway задаётся отдельным
E8 overlay. Ни одна конфигурация не принята как production stack без reviewed
миграции/restore, полного набора image receipts, сетевых и secret gates.
Переменные image являются candidate placeholders: Compose не проверяет digest
или одобрение receipts. Требуй отдельный runtime preflight для каждого точного
SHA-256 и approved receipt; пока его нет, файлы Compose нельзя запускать.
Пароли и internal key сейчас передаются environment substitutions: env-файл и
родительские каталоги должны иметь защищённые ACL и не попадать в журналы; до
поддержки `_FILE` или проверенного secret mount это production blocker.

Следуй E0–E8 ТЗ и не объявляй следующий этап принятым до прохождения его критериев.
Если поручен только один этап, исполняй его полностью и подготовь конкретный
handoff следующему. Если поручена вся реализация, продолжай независимые разрешённые
этапы до их завершения, фиксируя внешние блокеры, а не выдавая их за успех.

### Сначала контейнерный эквивалент работающего проекта

- Собери приложение из точной базы в один общий image с отдельными командами
  API, prepare, scheduler/publisher и reconciliation. Не включай два sender
  при масштабировании API. Существующие DB guards сохраняются.
- Перенеси Postiz и нужные ему сервисы с закреплёнными версиями. Не выкидывай
  Temporal/Elasticsearch без доказательства, что конкретная сборка от них не зависит.
- Замени host endpoints на service discovery, согласованно поправив allowlist BFF,
  proxy clients и health. Не открывай произвольные URL для обхода старой проверки.
- Перенеси Chromium/Xvfb/login в контейнерный профиль с одним владельцем
  persistent browser volume, sandbox, shm и закрытым CDP/VNC.
- Перенеси модели/LanguageTool/OpenCode/translation gateway и необходимый proxy;
  сохрани aliases и hashes. Старый systemd backend допустим только как явно
  незавершённый переходный режим, не финальный результат.
- Для NEWS prepare используй exact 0.15.28 `HubService` и `NewsModelEditor`;
  durable claim ставь до ingestion/cluster inference, отдельный leader-lock и
  recovery держи fail-closed. Раздели schema-owner и runtime DSN. На каждый профиль
  выдай отдельный gateway token и server-side allowlist aliases; не принимай
  профиль клиента как идентификатор полномочий, не соединяй gateway с БД и не
  публикуй порты. Пер-профиль OpenCode и worker должны быть в отдельных network
  namespaces, соединённых отдельной `opencode_rpc` сетью; OpenCode дополнительно
  подключён только к профильной model-сети, worker — к необходимым DB/control
  сетям. Не допускай наследования DB/control маршрутов sidecar. Общий control-plane
  остаётся отдельным внешним владельцем; не дублируй его БД внутри профиля. Модельные
  сети отделены от sender. Health проверяет живой lock и свежий progress,
  включая долгий inference timeout; один только package version не означает ready.
- Адаптируй restart/recovery через изолированный Docker lifecycle controller.
  Не монтируй Docker socket в API, Postiz, collectors или publisher.
  Проверь остановку дочерних процессов/поколения receipts; не заменяй её одной
  проверкой статуса контейнера. Сохрани scope принятых карантинных исключений.
- Переиспользуй существующие monitoring/backup/security profiles. Проверь
  восстановление в чистой изолированной среде, затем выключенный Windows ПК.

### Затем общие профили и предметные возможности

- Добавь registry стадий и валидируемую конфигурацию. Science становится
  совместимым профилем. Не создавай четыре варианта исходного ядра.
- Раздели идентичность экземпляра, источника, материала, job, адресата,
  publication snapshot и attempt. Каждый экземпляр имеет отдельные БД/тома/ключи.
- Подключи прежние RSS/HTML/JSON collectors. Новые возможности news:
  темы/исключения, свежесть, event clustering, update/correction и объяснимый отбор.
- Recipe реализуй по прежней предметной спецификации: структурированные единицы,
  порции, шаги/температуры, проверки чисел и прав. Обёртки контрактов предпочтительнее
  параллельной несовместимой Recipe модели.
  S07 `recipe-jsonld-v2` может извлекать только ограниченные HTTPS-ссылки на
  исходные изображения: ничего не скачивать, не заполнять ими `Recipe.media` и
  не снимать `unverified` до отдельной проверки условий/прав и C05 read-back;
  поддерживать точный replay исторического `recipe-jsonld-v1`.
- Finance: provenance каждого числа, Decimal, instrument/currency/period/time,
  delayed/stale/conflict gates. Batch v2 обязан связать точные source-policy ID,
  revision и canonical SHA; per-instance allowlist проверяется до открытия БД и
  ограничивает точный HTTPS URL или шаблон пути по периоду, права, метрики,
  инструменты, валюты и availability.
  Пустой/disabled registry остаётся закрытым, пока источник и условия использования
  отдельно не проверены и не одобрены. Никакой торговли и выдумывания котировок.
- Trend media: измеримые observations/score/window/region, затем сбор изображений,
  реальная генерация изображения и видео, job reconciliation, бюджеты и QA.
  Используй существующие ComfyUI/FFmpeg/media adapters. Непроверенный backend
  не объявляй рабочим. При нехватке железа сформулируй измеренный ресурсный блокер.
- Сохрани существующий Postiz UI/mobile API, добавив настройки профиля и понятные
  статусы. Успех на одной площадке не должен скрывать unknown второй.
- В E3 браузерной приёмке ограничивай весь сетевой эффект: HTTP guard дополняй
  WebSocket interception либо сетевым egress deny; WebSocket попытки должны
  блокироваться и отражаться в redacted receipt. Не считай отсутствие HTTP
  запросов доказательством отсутствия внешнего трафика.

## Инварианты, которые нельзя потерять

- Один владелец физического адресата и writable browser profile.
- Exact текст/media/format/дата/адресат/policy/evidence в approval; изменение
  создаёт новую ревизию и повторную проверку, а не тихую замену snapshot.
- Durable attempt до внешнего эффекта. Нет автоматического повторного Send
  при timeout/unknown, нет «доказательства недоставки» по пустому ACK.
- У Telegram и MAX свои receipts и части multipart; успешная часть не повторяется.
- Неизвестная модель/генерация не пересэмплируется; чтение статуса не расходует
  новую попытку. Существующие исключения карантина требуют exact proofs и scope.
- Долгий inference не удерживает sender lock. Отказ модели не останавливает
  доставку ранее подготовленного резерва.
- Не удаляются история, использованные/отменённые источники, raw, approvals,
  claims, права, policy hashes и прежние критерии качества.
- Общая и ручная поканальная паузы не снимаются автоматическим циклом.
- Новые экземпляры paused/manual до явного включения собственной политики;
  потом поддерживают автоматический режим без необходимости согласовывать каждый
  пост вручную, если это разрешено владельцем.
- Научный лимит 3600 секунд и связанные ограничения сохраняются. Параметры
  рецептов/новостей/финансов/медиа принадлежат их собственным политикам.
- Не включаются прежний Hub/desktop heartbeat, Reddit или чужие адресаты.

## Проверки и отчётность

Для каждого этапа предъяви изменённые файлы, минимальный diff, reuse manifest,
контрактные изменения, точные команды/результаты проверок и остаточные ограничения.
Проверяй реальный installed wheel и Docker runtime, а не только импорт из `src`.

Обязательны применимые проверки из родительского AGENTS и выбранной базы:
`python scripts/check.py`; для БД/очередей/claims/отправителя — отдельный прогон
`--postgres`. Используй собственную тестовую БД, не production/fallback secrets.
Профиль `--max-telegram`, если выбран, явно ограничивает доказанное покрытие.
Сохрани Linux/PostgreSQL/browser/crash проверки отдельно от Windows unit-тестов.

Выполни матрицу A01–A24 ТЗ в соответствующих этапах: четыре копии, потери ACK,
двойной sender, частичная пара, stale data, вредоносный источник, повреждённый asset,
OOM/reboot, заполненный диск, restore/rollback, API permissions, реальное видео,
нагрузка и 72h soak. Не подменяй реальные acceptance сценарии дополнительными mocks.
Live отправки выполняй только для отдельно разрешённого адресата/текста/политики.

При каждой законченной правке обновляй CHANGELOG с датой Europe/Moscow,
версией, конкретными проверками и ограничениями. Версию кода меняй согласованно
в pyproject.toml и __init__.py; версия документации независима.
Runtime evidence, cookies, credentials, БД, weights, installers и приватные
отчёты остаются в игнорируемых каталогах и не входят в source archive.
При проверке source bundle сохраняй независимый SHA-256 как trust anchor;
bounded-read regular archive/sidecar inputs without following symlinks, parse
the same bytes that were hashed, and reject duplicate JSON keys in all manifests.

## Production и завершение

Переход к E9 требует отдельного поручения на production, если оно не дано
явно в текущей сессии. До любого запроса разрешения подготовь полный конкретный
план переключения, manifests, restore proof, сверку pending/unknown/leases,
остановку старого владельца, фактические критерии успеха и rollback.
Не задавай повторные вопросы о действиях, которые уже разрешены.

Сначала докажи работу на изолированной копии. После разрешённого cutover
проверь единственного sender и отдельно фактический результат MAX/Telegram.
Не восстанавливай старую БД поверх новых внешних публикаций без переноса receipts.

Финальный отчёт отделяет: сделано в коде, проверено локально, проверено в Docker,
проверено на изолированной VM, установлено на production, подтверждено внешней
доставкой. Назови работающие профили, версии/образы, ресурсные пределы, открытые
блокеры и пути к доказательствам. Не объявляй общий проект законченным,
если один из обязательных профилей или реальная генерация видео ещё не приняты.

Для русскоязычной NEWS E8-репетиции разрешён только явный synthetic feed mode
`render_feed("news", ..., language="ru")`. Английская фикстура остаётся default.
Не считать генерацию RSS доказательством language gate или сквозной приёмки A25;
нужно отдельно проверить разрешённый источник, worker, нулевые translate-вызовы,
дедупликацию, unknown и synthetic read-back двух целей.

Для E8 проверить русскую NEWS коллекцию запускайте отдельной disposable DB-копией
с `rehearse_soak_collectors.py --news-russian`. Флаг использует только NEWS RU/no-
translation профиль; он не меняет English default и другие редакции. Считайте это
только collector rehearsal, не полной A25 приёмкой: нужны штатный worker, две
модельные языковые проверки, отсутствие translate/MADLAD и synthetic target read-back.

The RU collector's preliminary gate checks actual text, script mix, length and parser
signal. It is not a complete language classifier for every Cyrillic language; the
production worker still requires independent Qwen and Ministral RU confirmations
before ingestion/drafting. Verify that an English item with a static `ru` source hint
is rejected at the collector gate, and that model-classified `non_ru`/`uncertain`
items never reach ingestion or draft.

Post-soak NEWS RU full fixture: `run_news_model_fixture.sh setup BUNDLE MODELS news
news-russian`, then `run`. It must omit MADLAD services, use the RU-only/no-translation
profile, and let the production Compose `news-prepare` worker execute the exact
authorized observation on 0.15.28. The observer must only read the worker's durable
completed claim and independently verify the exact draft; it must not call
`prepare_one`. Require zero `translate` generation runs and no MADLAD service. In the
read-only observer, require both durable `language_check` receipts and independently
verify their exact 0.15.28 native OpenCode traces, model aliases, context/result hashes
and Russian decisions. In the same worker container, replay the mirror and completed primary through the штатный
worker function and require `no_candidate`, zero inference, and unchanged claims and
Hub counts. Pause the worker before native synthetic MAX/Telegram dispatch/read-back.
Give each disposable setup a unique Compose project ID. A setup failure may remove only
resources owned by that invocation; a run failure cleanup may be armed only after the
recorded database container ID, image digest, name, owner label and network mode match.
Wait until the active 72-hour D12 window ends before running this scenario. Unit/seed
checks do not count as runtime acceptance.

Use the exact NEWS v9 prepare claim schema. Migrate a paused v8 copy explicitly
before enabling the worker. Preserve every numeric legacy revision, event and
observation fence. Use the registry SHA-256 for new claims. The observer may
wait up to 3,600 seconds in short read-only transactions; stop on a terminal
refusal or revision mismatch without repeating the attempt.

Bind the Russian fixture's seed permit, observer read-back and synthetic dispatch
to the same Hub database scope. Verify that a restored copy with identical
bindings fails the original scope check. A lost MAX response must preserve one
durable attempt and must not add another inbox entry after recovery.

The E8 synthetic runner uses separate databases in one PostgreSQL container.
Mount the per-instance SELECT-only control reader DSN in NEWS prepare and reserve
the administrative DSN for fixture setup. Verify the reader's exact scope and
reject an administrator or a reader for a different instance. Use the separate
`news_prep_<instance_id>` login on the migrated, dedicated Hub DB. Keep admin
credentials in the opt-in provisioner or synthetic setup. Verify native draft
creation and denial of approval, dispatch, scheduled draft and publish-job
writes. Repeat the check on the post-D12 Compose runtime before release.

The Russian fixture must contain a permitted Russian candidate plus English, mixed-
language and too-short cases. On the full worker path, verify each rejected item's
stored reason, `no_candidate` result, absence from Hub materials/drafts, and zero extra
model calls. Include a distinct-GUID cross-source mirror with the same canonical URL
and content, older than the permitted primary. Verify the same event's `new_event` /
`duplicate` history, then invoke the worker for the mirror and primary replay: both
must return `no_candidate` without a second material, draft, revision, generation, or
model call. Keep all cases in the same synthetic RSS run; a unit-only language gate
is insufficient for this acceptance.

In the post-soak `news-russian` E8 model run, after independent draft replay invoke
`soak_dispatch.py` with the exact draft revision/hash and require exactly one
synthetic read-back in each MAX/Telegram fixture inbox. Preserve failed/unknown
fixture dispatch for reconciliation; do not retry the same draft or reset its state.

The RU model harness must use `news_opencode_native.configure` and a unique synthetic
per-run model-gateway token/policy allowing only `qwen35-9b` and `qwen25-coder-7b`.
Keep worker and OpenCode in separate network namespaces: worker joins only the
isolated disposable-DB and `opencode_rpc`; OpenCode joins only `opencode_rpc` and
`profile_model`; the gateway joins `profile_model` and the private router backend.
The DB and worker must not join the router network, no model-gateway port may be published,
and unknown aliases or a neighboring profile token must fail before upstream access.
The acceptance fixture must pass a separately generated neighbor-profile token file,
require HTTP 401 without emitting either token, and send no completion request for the
unknown alias beyond the gateway validation boundary.
Do not treat source-level Compose checks or gateway unit tests as live E8 acceptance.

Для D11 веди также `profiles/storage-data-registry.schema.json` и версионированный
source-derived `storage-data-registry.synthetic.json` по всем пяти профилям.
В реестре раздельно учитывай read-only E2 weights/config, writable MADLAD runtime
state и optional E7 Comfy model root как `fixture_only`; не смешивай fixture с
production профилем; E7 writable output также учти отдельно как `fixture_only` и
не включай для него неявную очистку. E2 profile tags обозначают platform availability,
а не фактическое потребление каждым профилем. Для mounts сверяй обратное покрытие
Compose → registry, case-sensitive source/target, read-only/read-write режим и
уникальность записей. Пока нет host-level read-only замеров,
не заявляй host/device identity, bytes/inodes или retention/budgets.
Реестр обязан указывать source evidence и runtime gaps; пока покрытие partial,
числовые бюджеты/сроки не утверждены, unknown paths/classes сохраняются, а
archive/expiry automation запрещены. Не выводи наличие runtime таблицы, тома или
данных только из DDL/Compose. Для S19/S20 synthetic source contract обязан точно
сопоставлять Compose service, role, отдельный named journal volume, `/var/lib/recipe-role`
и registry record; swap, shared/bind/extra mounts и drift должны fail closed. Это
проверяет декларации и не снимает physical-volume/runtime gap. Сначала read-only
runtime mapping по каждому
экземпляру и shared volume; лишь измерения плюс проверяемое восстановление могут
обосновать отдельную политику.

Для каждого известного path/volume сохраняй точный источник объявления и пару
`volume/source key → container target`; имена Compose без явного уникального имени
не объявляй per-instance/shared на физическом уровне. Разделяй read-only staging
inputs и durable state. Неизвестные host paths, backup/WAL/temp и Docker root
оставляй явными gaps, не подставляй выдуманные шаблоны для retention.

### Историческая security-граница E3 — 29 ноября 2026, Europe/Moscow

Postiz 2.25.1 имел три подтверждённые critical security findings
(CVE-2026-115931, CVE-2026-115932, CVE-2026-115933) и остался только в истории
синтетической E3-приёмки. Не продвигай и не запускай этот образ как production.
Текущий upstream pin и builder указаны в следующем датированном дополнении;
старый флаг `--test-only-vulnerable-upstream` больше не является актуальной
командой. Более позднее дополнение ниже определяет текущий security-кандидат.

### Обновление security-кандидата Postiz — 29 ноября 2026, Europe/Moscow

На дату этой записи upstream v2.26.0 — текущий выпуск Postiz; его официальный
GHCR amd64 image закреплён digest `sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395`,
source commit — `132859f32d854830ce44b509da87409c3ec10a77`. Source pins и адаптеры
уже сверены локально; dashboard method allowlist сохранён, UI/profile overlay
применился на изолированном source fixture. Это только подготовка кандидата:
Docker image не собран, VM113 ещё не принимала его. Используй только новый
`--test-only-upstream-candidate` с loopback origin и `-test-only` tag, затем
получи полный E3 runtime acceptance. Builder намеренно возвращает
`production_eligible=false`; production-кандидат требует immutable release
manifest, проверки schema/workflow изменений и отдельно разрешённого выпуска.
При более новом upstream пересмотри pins и security evidence перед сборкой.
Для любой сборки `--source-root` обязателен: без точного Git HEAD и сверки всех
закреплённых исходников, включая dashboard method allowlist, сборщик должен
завершаться fail-closed до обращения к Docker.
До E3 runtime acceptance отдельно проверь schema diff Postiz 2.26.0: поле
`User.timezoneName` требует управляемой additive migration для существующей БД;
не запускай `prisma db push` автоматически или на retained/production данных.
Не запускай новый Temporal `encryptTokensWorkflow` без отдельного плана для
ENCRYPTION_PROVIDER, проверки восстановления и явного разрешения.

### Уточнение Python source/version gate — 29 ноября 2026, Europe/Moscow

Аудит 29 ноября фиксировал корневые `pyproject.toml` и
`src/max_postiz_agent/__init__.py` этого checkout на 0.15.18. 30 ноября рабочие
исходники и module version выровнены с утверждённым snapshot 0.15.28; это не
меняет build path application images.
Platform E1 обязан устанавливать только проверенный
`max_postiz_agent-0.15.28-py3-none-any.whl` с SHA-256
`95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446` поверх
точного base image. Не используй корневой `src`, `pip install .` или старую
версию wheel для прикладных контейнеров. В остальных application Dockerfiles
сохраняй точный E1 base и assert module/metadata 0.15.28. Новый E1 regression
guard проверяет, что Dockerfile копирует только wheel и не устанавливает
унаследованный source; проверка фиксирует полную allowlist инструкций и точную
`RUN`-цепочку, запрещает parser directives, BuildKit mounts, дополнительные
build inputs и альтернативные pip install пути. Тест должен проходить до любых
runtime сборок.


### E5 S19/S20 network and journal gates — 29 ноября 2026

One-shot planning services use the exact 0.15.28 recipe-role image, stable request ID, per-role token and durable role volume. Derive their network name only as `recipe-${RECIPE_INSTANCE_ID}-recept`; reject arbitrary external network strings. Before API startup, use the host helper to create/check a labeled internal bridge. After API health checks, launch a planning job only through `deployment/e5/run_recipe_planning_job.py`. It verifies pinned SHA-256 hashes of the exact Compose overlay and role Dockerfile, then validates the resolved instance network, exact build context/Dockerfile and network-none build, 0.15.28 role image, `EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28` tag and its exact resolved image ID via read-only image inspection, exact S19/S20 command/entrypoint, per-instance journal name/mount, per-role token-secret mapping, read-only rootfs, non-root user, dropped capabilities, no-new-privileges, and absence of published ports or extra mounts. Windows env/secret file ACLs and each parent directory through the volume root must restrict write/delete access to the current owner, SYSTEM and local Administrators; the secret file owner must have Full Control. Privileged mode, network_mode and added capabilities are rejected. It then runs the network/API-peer guard, requiring exactly one healthy Compose alias for state-store, artifact-store and job-api with the expected instance labels and service identities. It invokes only the selected one-shot service using `docker compose run --build --rm --no-deps`; any failed preflight blocks job launch. Never mount the Docker socket into a business container. Tests are local synthetic contracts, not VM113 network, Docker, API-health or worker acceptance.

### E3 Postiz 2.26.0 disposable schema gate — 29 ноября 2026

For the test-only candidate, include the receipt-bound `run_disposable_migration.py`
and both receipt schemas in each transfer bundle. Before applying, verify
archive/READY, bundle manifest and all pins. Apply only to a separately restored
disposable PostgreSQL database named `_test` or `_fixture`, with the explicit
test flag and exact target-identity file created after independent clone/restore
verification. Match server address/port and database OID before DDL. Hash and
execute the same open SQL bytes. Preserve failure/partial-index state for
inspection; never auto-retry. The target identity is an operator attestation,
not cryptographic restore proof. The runner must check the separately supplied
provisioning receipt SHA-256 against the target identity, but it does not
authenticate the receipt signer. Its result must state
`operator_attested_only=true` and
`disposable_target_cryptographically_verified=false`. This receipt cannot establish production
eligibility or replace native PostgreSQL, backup/restore, Postiz image build or
browser acceptance.

#### Local runner evidence — 29 November 2026

The 0.15.28-pinned packaged runner has been exercised against a separately
initialized local PostgreSQL 17.6 synthetic schema: one initial additive apply
verified the nullable column and five indexes; the corrected current package
then completed two re-runs with all five indexes accepted as exact existing
definitions. A synthetic row remained present. The isolated cluster was stopped.
This does not prove migration on a restored Postiz database, Docker build, VM113
runtime, browser acceptance or production eligibility. Continue with a verified
disposable restore and fresh exact package; do not target working databases.

#### Full-schema local synthetic restore rehearsal — 29 November 2026

Supplemental local evidence used only the exact 2.26.0 Prisma schema with the six
forward-addition declarations removed in an ignored baseline copy. Prisma 6.5.0
created 88 synthetic tables on a separate PostgreSQL 17.6 loopback cluster; a
synthetic user row was dumped, restored into a new disposable database, then the
receipt-bound migration was applied and repeated. Read-back preserved the row,
confirmed nullable TEXT `User.timezoneName` and all five exact valid/ready indexes;
both receipts passed their pinned schema, with 0 and then 5 pre-existing indexes.
Wrong OID, wrong READY digest and a pre-existing wrong index definition were
rejected without changing the protected fixture; the wrong index remains available
for inspection. This is a source-derived synthetic backup/restore rehearsal, not
an independently verified production backup or release authorization. The local
cluster was stopped. Docker, VM113 and external delivery remain untested; continue
to require independent restore evidence before any target is accepted.

Current receipt semantics were retested on the exact packaged runner at project
HEAD `fbeb6430a51b857a5827e797c20e6504a186089f`: two local synthetic PostgreSQL
17.6 re-runs accepted all five exact indexes and preserved the marker row. Both
receipts state that disposability is operator-attested only, not cryptographically
verified, and that production eligibility is false. The provisioning-receipt
file SHA is matched to target identity; its signer is not authenticated by this
runner. Do not treat this as backup/restore or VM113 acceptance.
### E5 S19/S20 active claim and replay verification — 29 ноября 2026

Before planning workers pin any assets, validate the pinned `CoreActiveClaim` and
role-specific task payload schemas, recompute the canonical task input hash, and
cross-bind task type, recipe resource, job ID, operation ID, input hash, worker
identity, and queue epoch across envelope, grant, and proof. Fail closed before
pins or writes on any mismatch. `activating` is an incomplete handshake: repeat
`jobs.claim` with the exact same request ID and parameters, with a bounded wait;
never report successful completion or create a new request ID while activation is
unresolved. Verify crash replay after lost claim, partial asset pin, state write,
and completion responses, plus repeated unknown-command reconciliation. Local
synthetic tests do not satisfy Docker/VM113 durable-volume or restore acceptance.
### E5 normalized Compose model regression — 29 ноября 2026

Keep the daemonless contract test against the installed Docker Compose CLI's real
`config --format json` output for both S19 and S20. Exercise only `version` and
`config`, never `up`, `run`, build, image inspection, or daemon operations in this
test. Verify the exact normalized `x-planner` extension, instance-scoped secret
names and file paths, role-specific commands/tokens/journals, internal network,
base image tag/context/Dockerfile, and no published ports. Record the Compose CLI
version and a redacted normalized-model digest; do not persist secret values or
ephemeral paths. This supplements dictionary-based unit tests and does not satisfy
Docker runtime, volume identity, backup/restore, or VM113 acceptance.

### D12 application-metrics adapter boundary — 29 ноября 2026

Use `deployment/e8/application_metrics_observer.py` only as a bounded, sanitized
envelope recorder. Probe output must bind to the exact CLI instance/profile; use a
unique window ID and required `--lock-dir`; trusted launchers must use one shared,
protected lock directory for the same scope. Keep a durable completion marker after
success and preserve the in-progress marker after interruption; never reuse a window
ID or remove markers without reconciliation. Validate
the pinned state/coverage and profile applicability schema. The adapter does not
query databases or mounts, authenticate probes, enforce filesystem/network read-only
execution, or verify backup/restore receipts; a receipt digest is not proof. Run
only a pinned, reviewed collector with least privilege in an isolated runtime.
Its reduced child environment is not a sandbox. Source-key syntax does not prove
anonymization; use stable per-instance keyed HMACs, not plain hashes. D12 acceptance still requires trusted per-profile collectors, independently
verified backup/restore evidence and an external monitor outside the VM. Passing
local tests is not runtime acceptance.

#### NEWS D12 metrics collector — 29 ноября 2026

Continue the NEWS collector only with dedicated SELECT-only principals: control
registry `metrics_{instance}` (schema v5, explicit v4→v5 migration, closed RLS
mapping) and NEWS `nmetrics_{instance}` in its exact isolated
`{instance}_editorial` database. Require actual `session_user/current_database()`
read-back, no membership/ownership/elevated attributes, no DML/TRUNCATE/lease
functions, and only the authoritative tables read by the probe. NEWS schema setup
must fail closed if the metrics login has unapproved privileges. Keep the normal
initializer non-upgrading. Do not describe two separate DB transactions as one
atomic snapshot. State explicitly that `pending_count` is active preparation claims
only, not all eligible backlog. The `model_queue_*` fields are a durable
bound-to-inference handoff backlog proxy, not actual OpenCode/provider queue depth.
Measure only `prepare_claims` rows in `bound` state; use `updated_at` as the
bound-transition timestamp, and exclude `model_started` because it is active
inference. Use one sample timestamp for queue age and `measured_at`. Check the
maximum as well as the oldest timestamp so any future-dated row fails closed;
malformed, missing or inconsistent empty-queue samples also fail closed.
Quarantine remains
unavailable until a distinct authoritative quarantine source is defined; backup
and restore remain unavailable until independent verified receipts exist. Validate roles against a disposable
PostgreSQL before runtime use; synthetic SQL fakes and source checks are not enough.
Create `nmetrics_{instance}` only through the one-shot role initializer using a
dedicated superuser secret for that isolated profile PostgreSQL cluster. PostgreSQL
16 automatically grants a non-superuser `CREATEROLE` creator an immutable ADMIN
membership in a newly created role, which violates the required no-membership
contract; reject `CREATEROLE`-only provisioners. Do not mount the superuser secret
into runtime services.
The NEWS DB network is external to Compose; before provisioning, independently
verify that the actual Docker network is `Internal=true`, has only the intended
instance NEWS DB member, and reaches a dedicated per-instance PostgreSQL cluster.
If membership or cluster isolation is unknown, refuse role-init. Remove or rotate
the one-shot superuser secret after provisioning and retain redacted evidence.
Treat these roles as persistent-data read-only, not arbitrary-SQL sandboxes: PostgreSQL
normally grants `TEMP` through `PUBLIC`. The pinned probe may execute only `SELECT`
and `SET TRANSACTION ... READ ONLY`, creates no temp objects, and its credentials
must not be passed to other workers. Do not revoke database `TEMP` until the needs of
all roles in that isolated database have been assessed.

### NEWS poll lease revision evidence — 29 ноября 2026

Schema v8 must bind every new immutable poll outcome to the exact control lease
activation/profile revisions. Migration v7→v8 is hash guarded and additive; do not
backfill historical events. Reconciliation accepts only exact revision matches,
holds legacy NULL evidence as unknown and rejects mismatches. Source-level tests do
not replace PostgreSQL migration/worker acceptance on VM113 after the active D12 window.
### E3 Postiz 2.26.0 direct-start candidate

Use the exact upstream `start` commands for backend, orchestrator and frontend,
mapped to direct PM2-managed Node entrypoints. Keep nginx and PM2 supervision;
pin and source-check the process configuration against the exact upstream package
scripts. Startup must not invoke `pnpm pm2`, root schema aliases, Prisma `db push`
or migration commands. Treat direct-process memory savings as unverified until
measured on the disposable VM after D12; run only a test candidate before any
production eligibility decision.

### E3, четырёхпрофильная приёмка VM100 — 1 декабря 2026

Квитанции изолированной VM100 подтверждают четыре экземпляра одного тестового
образа Postiz 2.26.0 с BFF и API агента 0.15.28. На VM113 после окна D12
повтори изолированный запуск и браузерную проверку точной ревизии для
каждой роли, четыре собственных чтения и отказы на 12 чужих чтений и
12 чужих записей. Сверь неизменность реестра, раздельность сетей и томов,
paused/manual и ноль внешних действий. Состав квитанций приведён в
[документации E3](../deployment/e3/README.md).

### OpenCode 2.4.2 experimental candidate

Keep OpenCode 2.0.17 as the accepted runtime pin. A separate candidate directory
pins `@opencode/cli-linux-x64-baseline@2.4.2`, its verified SHA-512 and the exact
0.15.28 source wrapper. Its npm signatures and GitHub-hosted SLSA provenance have
been verified, but the candidate is not accepted until an isolated Docker build
and runtime A/B complete. Do not perform a global version-string replacement or
rewrite legacy receipts/contracts. A/B must use the exact 0.15.28 native adapter
and synthetic/fake provider, and verify authenticated `/api/info`, generation,
tool denial, no egress/redirect, profile-token isolation and lost-response
`unknown`. Then test NEWS RU without MADLAD and recipe compatibility on VM113
after D12. No real sends, VM112 stays off, and the 2.0.17 pin remains unchanged
until every applicable gate passes and a new explicit upgrade decision is made.

E2 local update, 29 November 2026: the candidate context was assembled and
read-back verified against the exact approved 0.15.28 source snapshot and locked
artifact hashes. The canonical exact-wheel E2 suite now reports 86 passed, 3
PostgreSQL/Docker-fixture skips and one existing warning. This is local evidence
only. The Docker Linux daemon is unavailable; do not claim candidate image or
runtime acceptance. Continue the isolated Docker/A-B and VM113 checks after D12;
keep 2.0.17 accepted until those gates pass.

E2 artifact check, 29 November 2026: stream the pinned npm member
`package/bin/opencode` and compare its SHA-256 to the lock. The current read-only
result is ELF64 little-endian x86_64 with matching SHA-256; the binary was not
executed. Treat this as artifact verification, not startup, API, A/B, Docker or
runtime acceptance.

E2 builder hardening, 29 November 2026: pin `runtime.lock.json` by an external
trusted SHA before parsing it. Stage context off-path, serialize publishers with
an exclusive lock, and publish with atomic no-replace semantics on Linux/Windows;
fail closed on unsupported platforms. Test joint lock+Dockerfile tampering,
interruption, existing and dangling-link destinations, malformed/missing/duplicate
archive members, and binary hash/ELF mismatch. Current exact 0.15.28 result: 17
focused passed plus 1 host symlink skip; full E2 97 passed, 4 skips and 1 warning.
This remains local evidence, not Docker/runtime acceptance.
If the host kills the builder before Python cleanup, retain the exclusive lock
and staging directory and block reuse. Remove only the exact stale artifacts after
checking that no builder is active; never auto-delete a potentially active lock.

### NEWS RU database-free preview regression — 29 November 2026

When unit-testing the NEWS preview path with a fake cursor, assert the exact SQL
bind parameters as well as returned rows: instance/observation for the source
candidate and instance/source/received-time for both poll and raw-observation
queries. Keep the production preview function and its provenance, rights,
freshness, topic and actual-text language checks in the test path; do not mock
those gates away. Exercise valid Russian, too-short, mixed-language and
non-Russian candidates, including English text whose feed-level static
`language_hint` falsely says `ru`; expected rejection must be derived from the
actual title/body parser signal. Validate native classification receipts against the
expected model, context/result fingerprints and complete OpenCode response-file
set. These are local regressions only and cannot replace PostgreSQL, Compose,
Postiz browser or post-D12 VM113 acceptance.

### E5 normalized S19/S20 Compose regression — 29 November 2026

`deployment/e5/test_run_recipe_planning_job.py` resolves
`compose.recipe-planning.yaml` with the installed Docker Compose CLI and validates
both role services from the actual `config --format json` model. Use synthetic per-role token files and a unique
fixture instance; scrub ambient Compose interpolation variables. Assert the exact
0.15.28 image/base tags, repository build context and Dockerfile, `network: none`,
role command/request ID, each role's own token and durable journal, internal
per-instance network, non-root/read-only/capability policy and no published ports.
Record CLI version and model SHA in a redacted ignored receipt. This command must
use only `version` and `config` and must not contact a daemon, build or start
containers. It does not establish VM113 runtime, actual volume identity or restore.

### E7 trend-media prepare orchestration regression — 29 November 2026

Before runtime acceptance, exercise the full `prepare_reviewed_variants()` path
with a synthetic Hub session and fake C05 reader. Assert exactly two scoped native
variants, exact revision/source/media hashes after read-back, `review_pending`, and
zero approval/dispatch/transport. Inject read-back mismatch and second-target
partial-update failures; preserve the partial state as a reconciliation stop and
prove there is no automatic retry. This local fake suite does not replace A12/A13,
real C05 rights, image/video backend or VM113 acceptance.

### E2 OpenCode 2.4.2 offline preflight update — 30 ноября 2026

Before candidate image build, the context builder must verify the npm archive
metadata names the pinned package/version/Linux x64 target and that npm integrity
is derived from the exact locked SHA-512. The build helper must reject locks that
do not explicitly mark the image candidate-only and runtime-unaccepted. These
checks do not verify the Sigstore bundle: require the separately recorded
`gh attestation verify` result bound to the same npm digest, and treat retrieval
timeouts as unresolved. The focused suite passes 23 tests with one Windows
symlink skip. No Docker or VM113 runtime gate has passed; preserve the accepted
2.0.17 pin and wait for D12 before A/B.

E2 build-helper test update, 30 November 2026: the focused candidate suite uses
a fake Docker command to assert the no-network build args and fail-closed
behavior for an existing image tag, Docker build failure and base-layer mismatch.
The suite passes 27 tests with one Windows symlink skip. This is not an image
build; do not infer API or runtime compatibility from the fake CLI.


### E2 candidate build and smoke receipt hardening — 30 November 2026

Keep OpenCode 2.4.2 candidate-only and preserve accepted 2.0.17. The networkless build helper must write a fresh exclusive build receipt only after exact image/layer-prefix verification; bind it to candidate image ID and tag, locked E1 base, runtime/Docker input hashes, npm and binary pins, and explicit runtime-unaccepted flags. Before smoke execution verify the receipt and that the locked candidate tag resolves to the supplied image ID. Include its SHA-256 in the acceptance record.

Label candidate/client containers with a unique run ID and role. Cleanup must reconcile generated names after lost Docker CLI responses, validate image and labels before removal, and record unresolved state with a failing exit if ownership cannot be proven. For lost model responses, accept `unknown` only from bounded, hash-linked intent/create/session/failure evidence for the exact prompt, model and session; empty files or disconnected placeholders fail. These are local harness gates only. They do not accept the candidate runtime or change the 2.0.17 pin.


E2 smoke refinement, 1 December 2026: validate the build receipt with a standalone bounded verifier and a separately retained SHA-256 from builder output; state clearly that the receipt is unsigned. Keep candidate and probe writable mounts separate and copy only the loopback access file. Generate acceptance only after cleanup and state comparison. An unresolved container must leave no acceptance manifest. Reject commas in Docker mount source paths. The `denied_tool` scenario must force an OpenAI-compatible `webfetch` tool call only when the offered contract requires a string URL, accepts exactly `text`/`markdown`/`html`, and has only optional timeout in (0, 120]. Bind both provider requests to exact prompt/model/call ID/arguments and matching denial result, and prove a sentinel that counts every valid HTTP method saw zero requests. This implementation is only a prepared smoke gate until the candidate runs. Redirect behavior, token isolation and Docker interruption remain separate runtime gates.

E2 tool-schema precision, 1 December 2026: validate the exact pinned `webfetch` schema and reject unknown tool/function fields (including `defer_loading` and `strict`), explicit `additionalProperties`, and added URL/format/timeout constraints; descriptions and titles remain allowed. Keep regression cases for URL `minLength`/`pattern`, format default/enum and constraints, timeout lower/upper bounds and constraints, boolean numeric lookalikes, and `additionalProperties` true/false. Recompute the probe and smoke-runner SHA values in `runtime.lock.json`, then recompute the full lock SHA in the build helper and its regression. Local tests do not accept the candidate runtime.


E2 journal regression update, 30 November 2026: parse all candidate `unknown` journal JSON with duplicate-key rejection and reject malformed, oversized, symlinked, incomplete, extra or multiple journals. Validate each intent/model/prompt/create/session/failure hash and binding, reject any response evidence, and retain exact probe SHA in runtime lock. Local tests do not replace candidate runtime acceptance on VM113.

### E8 operating constraints — 4 December 2026

Keep A22-N fail-closed until the trusted owner-lock pin, complete current
0.15.28 image/runtime receipts, host-bound owner-network evidence, external
observer identity and reviewed atomic create path exist. Use the exact Compose
5.5.1 platform artifact pin; canonicalize only path separators below the exact
snapshot-root prefix. Do not fall back to Docker Compose 2.40.3 for the current
NEWS RU merge. The VM102 test proves config rendering only, not Docker create or
production readiness. Do not transfer VM102 network IDs/receipts to VM113.

E8 offline base-topology check, 9 December 2026: use
`deployment/e8/news_compose_topology.py` to render the existing 0.15.28
control-plane and NEWS instance Compose outputs into separate documents. Keep
the control project as the sole owner of one `internal: true` shared network;
the NEWS project references the same exact literal name with `external: true`
and only `profile-api` joins it. Preserve exact service-field values and network
membership; reject duplicate YAML keys, network/privacy drift, unexpected
mounts, tmpfs, secrets, volume options, namespace settings, image references,
commands, environments, dependencies, healthchecks, added services, published
ports, and elevated access. Render from captured dependency bytes in an
isolated subprocess and independently verify child artifact and manifest hashes
in the parent. This subprocess is not an OS/network sandbox and retains the
caller's privileges; use it only with reviewed, hash-pinned source. The manifest
is an offline source/render contract only; it does
not include NEWS worker/model overlays or prove external network ownership or
runtime state. Do not use the historical
18-service combined fixture as a production Compose project. Keep runtime/create
fail-closed until separately authorized receipts and live evidence pass.

The owner accepted the OMV D12 observation window despite a `0.862862 s`
shortfall solely for resource-observation duration (2161/2161 successful probes,
2160 continuous intervals, OOM=0). Preserve the source JSONL unchanged; do not
extend this waiver to full D12/A22 or A22-N. The earlier note that VM113 had no
NIC is historical: a later read-only Proxmox screen showed `net0` on `vmbr113`.
This does not establish guest identity, routes, or egress; require separate
read-only guest identity/route confirmation before drawing network conclusions.
Preserve isolation; QGA time-setting from the NTP-synchronized hypervisor is only
a proposal until owner approval. No real sends; keep production NEWS RU paused
until all applicable pins, backup/restore, UI/API and access gates are met.

### Offline two-project Compose render/replay — candidate only

Use `deployment/e8/a22n_compose_render_replay.py::replay_compose_projects`
only with the separately hash-pinned spec, exact source snapshot root, and
synthetic owner/NEWS environment maps. Pass `spec_bytes` and its independently
recorded SHA-256 as `expected_spec_sha256`; the function validates the standalone
Compose binary pin, project/file order, snapshot file and directory hashes,
environment hashes, render hashes, and the shared control-network contract.
It invokes only the pinned binary's `version --short` and
`config --format json`, in a private temporary directory. It has no create/start
operation and does not contact the Docker daemon.

Retain only `ReplayResult.receipt` as the redacted receipt artifact. It records
pinned inputs, project identities, hashes, and safe interpolation metadata;
environment values and rendered JSON bytes are not receipt fields. Keep
`rendered_compose` in memory solely for byte comparison with independently
trusted owner/NEWS lock bytes; do not persist or print it. Receipt flags
`daemon_contacted=false` and `executable=false` mean no daemon was contacted and
the output is not an execution authorization. See
[`deployment/e8/README.md`](../deployment/e8/README.md) under “Actual local
Compose CLI replay” for the recorded synthetic run: standalone Compose 5.5.1 at
the pinned SHA, two temporary projects with matching direct/replay render
hashes. This proves local synthetic CLI compatibility only; checked-in
production owner/NEWS pins, runtime, A22-N and production acceptance remain
absent, so the execution gate stays closed.

### NTP preflight required before D12/A22-N — 4 December 2026

Before a new observation or workload window, run `deployment/e8/ntp_preflight.py`
and retain separate read-only JSON receipts. The OMV observer's chrony must be
synchronized; every Proxmox host must select `10.20.30.143` and report normal
leap status; every networked Linux VM/Docker host must report timesyncd/chrony
synchronized to `.143`. Any missing/failed receipt blocks the start. Containers
inherit the host clock; do not add container-level NTP. A later read-only
Proxmox screen shows VM113 `net0` on `vmbr113`, conflicting with the historical
no-NIC note; neither record establishes guest routes or egress. Do not infer
connectivity until a separate read-only guest identity/route check. Proposed
isolated policy: use the NTP-synchronized PVE host with QGA
`sync-time-on-resume=1`, perform one controlled resume before the
workload, then collect read-only guest/host time skew and QGA RTT during the
window. This does not continuously discipline guest time; pin an allowed skew
before use and fail the window if it is exceeded. This proposal is not approved
or applied; QGA configuration changes and guest time changes require owner
approval. Never change guest time as a side effect of a read-only preflight.
Run the check on each target host and retain its stdout as a separate receipt;
use `--mode chrony --target omv-observer` on OMV, `--mode chrony --target
pve-host` on PVE, and `--mode timesyncd --target networked-host` (or chrony with
the same target) on a networked guest. Only the OMV observer target permits any
upstream; PVE and networked hosts are pinned to `.143` by target policy, and the
CLI cannot override that policy with an arbitrary address. Require
exit code 0 and JSON `passed: true`; any failed or missing receipt blocks the
window. See [`deployment/e8/README.md`](../deployment/e8/README.md) under
“Read-only NTP gates” for the checks and VM113 proposal constraints.

### A22-N sealed Compose descriptor probe — 5 December 2026

The E8 candidate probe `deployment/e8/a22n_compose_fd_probe.py` verifies only
that the pinned standalone Compose 5.5.1 CLI can render a synthetic file passed
as a sealed inherited Linux `memfd` through `/proc/self/fd/N`. It uses a minimal
environment and runs only `version` and `config`; it does not configure or
contact a Docker daemon. The VM102 receipt is
`data/check-runs/a22n-compose-fd-probe-20261205/receipt.json` with SHA-256
`62dee3b38001c28940ffca19aa73e1edc6e181422579c4e71b155ac9d63e28ff`; probe
source SHA-256 is `9c6313aeca049bc78d500fdda734404f58a4950444e7dcc2e42c49f8df76a5cd`.
Treat this as a proven Compose-input transport primitive only. It does not prove
the socket/daemon binding, complete immutable capsule, two-project production
network, authorization, create/read-back, or the target VM113 workload. Keep
the executor fail-closed and the executable allowlist empty.

### Current NTP infrastructure record — owner-reported 4 December 2026

OMV serves `10.20.30.143:123/UDP` (`lan-ntp` Compose at
`/opt/lan-ntp/compose.yaml`, chrony 4.3 `-x`, read-only rootfs, no
`CAP_SYS_TIME`, allowlist `10.20.30.0/24`). Reported upstreams:
`ntp1.vniiftri.ru`, `ntp2.vniiftri.ru`, `ntp.ix.ru`; service status was
Stratum 2 / Leap Normal. Both PVE hosts and networked VM100/101/102/109 were
reported selecting `.143`, with old PVE upstreams retained as fallback. Treat
this as an infrastructure record, not a substitute for fresh receipts before a
window. Containers inherit host time. Proxmox later showed VM113 `net0` on
`vmbr113`, conflicting with the historical disconnected/no-NIC note; guest
identity and routes remain unconfirmed. Its PVE/QGA resume-time proposal is not
approved or applied. Do not change QGA, resume state, guest time, adapters, or
routes until the owner agrees to the skew bound
and method.


### E8 test evidence — 5 December 2026

The exact local 0.15.28 full check passed: 8,470 passed / 216 skipped / 0 failed
from 8,686, all stages including the final diff check. Report:
`data/check-runs/20261204T195236Z-cf323950/report.json`. Skips are primarily
Windows/Linux/POSIX capabilities and the missing PostgreSQL QA configuration.
The Linux VM102 E8 regression passed 259/259 on the exact archived source plus
one reviewed synthetic fixture fix. It did not create containers or perform
model calls/sends. Neither result closes A22-N or production gates; keep VM113
A22-N, full D12, PostgreSQL, backup/restore and target runtime proof open.

## Сбор источников NEWS RU

Переиспользуй установленный `max_postiz_agent.collectors.collect_web` и `SafeHTTP` версии 0.15.28, включая ETag, Last-Modified и обработку 304. Сверяй внешний код по точному коммиту. Сначала сравни файлы, затем переноси только недостающую логику. Для Telegram/MAX нормализуй события после подключения авторизованного входа. Предоставленные файлы содержат 565 записей-кандидатов; каталог не подключён и не проверен на VM113. Прежний счёт 150 — исторический, неполный. Пропускай кандидатов в подготовку только через действующие проверки источника, прав, свежести, языка, происхождения и дедупликации.

### E8 capacity gate for VM113 — 7 December 2026

Receipt v3 is an append-only extension of v2. It carries the exact observed
Docker logical-network-name → 64-character network-ID mapping inside the signed
Docker identity. Verify exact equality against a separately owner-pinned map;
reject missing, extra, malformed, or changed IDs. Do not edit v2 snapshots or
claim live collection from the pure v3 signer/verifier. Observer transport,
durable replay consumption, final fresh measurement, and the execution gate
remain separate requirements.

Use the immutable `deployment/e8/a22n-vm113-create-authorization-v3.schema.json`
to bind the capacity policy SHA-256 and exact final signed observation SHA-256.
Preserve the historical VM113 v2 schema as a separate file; the base
`a22n-create-authorization.schema.json` remains VM102 v1 and must never be mutated
to represent another contract version. Keep VM102 authorization
schema v1 unchanged. Trust the observer public key only when pinned inside the
owner-signed VM113 runtime-binding v3; never accept caller-supplied trusted keys
or expected filesystem identities. Derive mount coverage from the exact
owner-bound mount inventory and verify it covers root, Docker data root and all
absolute bind sources in the exact merged Compose. Revalidate two sequential
fresh signed observations, observer, plan, guest boot, Docker daemon/data root,
byte and inode reserves, and exact digests immediately before durable consume,
then revalidate again inside its consume callback. This currently rechecks the
same signed bytes; it does not obtain a new measurement, so `max_receipt_age`
does not close the capacity TOCTOU window. Do not describe this as fresh capacity
at consume time. Keep the executable A22-N allowlist empty until a trusted
nonce-bound observer produces a new signed receipt, its digest is durably stored,
a final check runs immediately before Docker create, and competing writes are
bounded or isolated. Capacity success remains non-authorizing. Current local
tests are synthetic Windows checks only; they do not prove Linux, VM113, live
capacity, production trust provisioning, Docker effects, or the 72-hour window.

Current fail-closed implementation note, 9 December 2026: the public
`consume_vm113_authorization()` refuses with
`A22N_AUTH_FINAL_CAPACITY_GATE_UNAVAILABLE` before journal access. The
`execute_vm113_create_only(*, plan)` entry point accepts only the plan and
returns `A22N_EXECUTOR_FINAL_CAPACITY_GATE_UNAVAILABLE`; do not add authorization
consume or Docker code there until the independent final-measurement and
bounded/isolated-writer requirements are implemented and reviewed.

#### Nonce-bound capacity verifier extension — 7 December 2026

The isolated E8 helper `deployment/e8/a22n_capacity_challenge.py` and static
Draft 2020-12 schemas define challenge v1 and signed receipt v2. A challenge is
bound to VMID 113, UUID request ID, 32 cryptographically random nonce bytes,
policy/plan/owner-runtime-binding hashes and a UTC expiry no more than 30 seconds
after creation. The receipt must bind that exact challenge, carry a signed
observer sequence and fresh timestamp, match the independently pinned observer
and key identities, guest boot and Docker identity, and exactly match the
already-verified filesystem inventory and byte/inode floors. Reuse the existing
E8 inventory validator; require canonical challenge bytes and explicit
caller-supplied replay snapshots. The signed receipt must bind SHA-256 of the
exact challenge bytes and use canonical Base64 signature encoding. The verifier cannot prove challenge
provenance, so the trusted caller must pass the exact bytes returned by its
local generator. Hash the canonical signed envelope so JSON formatting cannot
vary its digest. Reject duplicate JSON keys,
unknown fields, integral floats where exact integers are required, and
nonce/digest/sequence replays. The verifier does not atomically consume or
advance replay state; callers must serialize and durably commit it.

This is verifier-only code. Do not add a signer/private-key endpoint, observer
network client, automatic retry, executor/authorization integration or allowlist
entry as part of this extension. A future caller must own durable replay state
and complete an independently reviewed final measurement/create handoff first.
Keep the executable allowlist empty; local tests do not establish live capacity
or A22-N acceptance.

#### Atomic receipt replay-state consume — 7 December 2026

Use only `deployment/e8/a22n_capacity_replay.py` for durable receipt replay
state. It is an isolated versioned SQLite ledger, separate from the existing
create-authorization ledger; do not migrate that production v1 store. Keep the
single atomic transaction and durable nonce, canonical payload digest, raw
envelope digest, request ID, observer/key scope, and monotonic sequence. Reject
unknown/corrupt schema and storage failures without empty-state defaults or
automatic repair. Preserve `nonce_bound_capacity_receipt_verified_not_authorized`.
If SQLite commit acknowledgement is lost, reopen and reconcile the exact row
and sequence against a fully valid ledger. Validate the entire `sqlite_master`
inventory and reject added triggers, views, indexes, or other objects. Any
post-commit exception must reconcile; return explicit outcome-unknown when the
read-back cannot prove a committed valid ledger or proven absence.
Do not connect this primitive to an observer, signer, create authorization,
Docker, or an executor. Its local synthetic tests do not establish Linux or
VM113 acceptance; provision and review a private Linux store separately before
any caller can rely on it.
The current ledger has no independently trusted anti-rollback anchor. Replacing
it with an older valid SQLite copy can rewind consumed nonces and sequences;
production use is prohibited until an external monotonic checkpoint and explicit
restore/reconciliation procedure are implemented and tested. Recheck parent and
database device/inode at consume boundaries; describe this as best-effort under
an immutable root-owned `0700` directory, not race-free binding or restore
protection. Production also requires a reviewed method to bind SQLite to the
exact checked database inode and to prevent concurrent privileged path swaps.

#### E8 offline journal copy candidate — 9 December 2026

The unaccepted offline utility may copy authorization rows from schema-v1 to a
new schema-v1 path only. It must not upgrade or extend the authorization
consume schema, create capacity-replay tables, or join the separate
`a22n-capacity-replay-v1` ledger. Do not use it to replace an operational
journal or call it from production startup/executor. Preserve the source, reject
poison/unknown state, publish only a new path, and treat its receipt as copy
provenance only—not anti-rollback proof. A published output without a durable
receipt requires manual reconciliation and a new unique path. Do not claim Linux
durability from Windows-injected fsync tests.

### E8 receipt v3 and authorization v4 follow-up — 9 December 2026

Preserve v1-v3 authorization and v2 capacity-receipt contracts. VM113 authorization
v4 binds the stable owner-approved plan, capacity-policy SHA, runtime-binding SHA,
and exact pre-created Docker network IDs; it must not require the digest of a
fresh receipt that does not exist until the last measurement. V4 verification is
non-executable, treats supplied network IDs as caller claims, and limits the
authorization lifetime to 300 seconds. A v2 receipt is historical only and may
not satisfy a VM113 create gate.

The v3 receipt signer/verifier and separate schema-v1 replay ledger are still
contract helpers, not an observer integration. The replay caller must derive all
trust pins and expected network IDs from the validated owner-signed v4/runtime
binding; never treat caller-supplied values or `verified_not_authorized` as
authorization. Before enabling create, add an authenticated no-retry observer
exchange, independent anti-rollback/restore proof, a complete writer/lifecycle
fence held through the immediate final capacity probe and one exact create-only
effect, then independent Linux/VM113 review. Keep the executable allowlist empty
and both public VM113 consume/create entry points fail-closed until every gate
passes.

#### VM113 receipt downgrade guard — 9 December 2026

The generic replay API may continue accepting v2 for historical evidence, but
the future VM113 create flow must call `consume_vm113_capacity_receipt_v3`,
which rejects v2 before database access. This adapter is still non-authorizing
and takes caller verifier arguments; it does not replace owner-signed binding
derivation or the fresh observer exchange. Do not connect any execution path
until those gates, anti-rollback/restore and the writer fence are reviewed and
tested on Linux.
### E8 replay ledger limits and expiry

Keep the evidence replay ledger bounded at 100,000 receipts and 256
observer/key scopes. Reject new consumes at capacity without purging history;
never auto-prune nonces or sequence evidence. Expiry is exclusive and equality
with the expiry timestamp is already expired. Any future capacity migration
must preserve replay guarantees and be separately reviewed and restored before
deployment. Validation remains O(n) up to the cap. A warm-cache synthetic
Windows measurement was recorded in the E8 spec; before production, repeat
with process RSS, Linux storage and expected concurrency. These local contracts
do not authorize Docker create or production.
E8 expiry regression note, 9 December 2026: the v2 receipt validator checks
`observed_at < created or observed_at >= expires` before checking whether the
timestamp is in the future. Equality with expiry is rejected as outside the
challenge window. Keep this exact boundary covered by a synthetic regression;
this helper remains non-authorizing.


### E8 owner-trusted receipt preflight — 9 December 2026

The helper `a22n_capacity_trust_preflight.consume_vm113_capacity_receipt_with_owner_trust`
joins owner-pinned authorization-v4, exact raw runtime-binding-v3 bytes and
runtime identity, the observer key derived from the owner binding, the
observer-signed policy and mount inventory, a bound challenge, and receipt-v3
ledger replay. A successful result is only
`vm113_capacity_evidence_verified_not_authorized` (replay status
`verified_not_authorized`). It does not consume create authorization, enable
Docker, or enable an executor.

The caller remains responsible for provenance of `measured_network_ids` and
`runtime_identity`; the helper does not establish live held-socket provenance
and does not start observer transport. The Windows test suite uses a test-only
SQLite seam. Latest repeated local result: 202 passed / 1 Windows-only skip;
targeted Ruff and `git diff --check` passed. There is no live VM/Linux/Docker or
production-ledger evidence.

The current prestart-bundle manifest v1/authorization-v2 fixture is historical.
The VM113 verifier now requires authorization-v3, runtime-binding-v3, and two
signed capacity observations, but the manifest does not transport those inputs.
Keep the loader rejecting v2 with
`A22N_PRESTART_BUNDLE_AUTH_VERSION_UNSUPPORTED`; do not reinterpret that bundle
as current evidence. Implement a versioned manifest carrying exact policy,
first/reobservation bytes, owner-derived observer-key binding and mount inventory
before introducing a valid v3 fixture. This gap keeps the E8 prestart/create gate
closed; no Docker action or runtime authorization may follow from local tests.

### E8 receipt freshness and sequence input bounds — 10 December 2026

For receipt v3, including static bundle validation, enforce
`min(signed_policy.max_receipt_age_seconds, 20)` before replay consumption or
reporting a verified receipt. Bound v2/v3 sequence integers to the signed
64-bit SQLite range before persistence and return stable validation errors. The
verifier and replay helper remain non-authorizing; keep live observer,
anti-rollback, Linux and VM113 acceptance gates closed until separately proven.


### E8 replay lookup implementation — 10 December 2026

For the existing schema-v1 evidence ledger, check the candidate challenge nonce and canonical receipt digest through their exact UNIQUE-index lookups; read the current sequence by observer/key scope. Compare latest receipt sequence/request ID per scope in SQL instead of retaining the entire history in Python. Keep full integrity checks, hard-cap row counts, history, transaction order and fail-closed behavior; total work is still O(n) to the configured caps. Do not claim a measured speedup without a reproducible current-hash benchmark. No authorization or VM113 runtime proof follows from this optimization.

### NEWS RU candidate freshness window — 11 December 2026

Use a twelve-hour (`43200` second) maximum publication age in the paused
`news-ru-no-translation` template so unevenly refreshed local feeds can still
yield candidates. Keep the existing poll interval and delivery cadence. Do not
relax source rights, confirmed Russian language, geographic topic matching,
exclusions, deduplication, manual approval or paused state. This template policy
does not activate collection or publication on VM113.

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

Для NEWS RU отдели диагностический обход Docker от рабочего допуска. Подтверди достоверность быстрых замеров при замедленной диагностике, проверь подмену тома и нехватку ресурсов. До сжатия XML обнови всех читателей C05 и восстановление. Проверь чтение старых и новых байтов по SHA, повторный опрос и отсутствие дублей после восстановления. Удали только проверенные временные фрагменты завершённых загрузок без удержаний. Подтверди ротацию двух последних восстановленных поколений и независимое чтение архива OMV. Приведи фактические изменения df по каждому тому.


## VM113 / NEWS RU — Go, 18.12.2026

Для VM113 собери deployment/storage-scan как один исполняемый файл Go. Сравни с Python по точности, времени, CPU и памяти. Каждые 30 секунд проверяй счётчики томов, каждые шесть часов отдельно выполняй диагностику Docker. Не допускай второго издателя. Сохрани подписи, блокировки, контроль PostgreSQL и ручные паузы. Проверь смену снимков, RSS и подготовку по БД во время отказа фонового обхода. До переключения проверь откат.

## NEWS RU на VM113. Срок допуска и сжатие копий от 20.12.2026

В подписанном мандате владельца `interval_seconds` определяет срок следующего
резервирования от времени проверенной копии. Необязательное целое поле
`delegation_ttl_seconds` ограничивает срок действия выданного комплекта
от момента выпуска. Если поле отсутствует, действует прежний предел в один
интервал. Срок комплекта не может быть меньше интервала или больше меньшего
из лимитов возраста копии и восстановления. При выпуске и проверке дополнительно
ограничить срок фактическими датами устаревания обоих доказательств и сроком
самой политики. Не выпускать комплект по копии, для которой наступил срок
замены. Действующий комплект в этот момент остаётся пригоден только до своего
предела и при свежих оперативных замерах. Пара 11 и 13 часов проверена в изоляции.
Применять её только после изменения подписанных правил владельцем.

Если число есть только в заголовке, а предложения прошли проверку по связанным
фрагментам, Go запрашивает у Qwen только заголовок без чисел по тексту заметки.
Используется единственная попытка repair. Предложения и доказательства сохраняются.
После правки обязательны повторная проверка и независимое ревью.

На OMV применять `deployment/e8/omv/news113-import.timer.d/50-after-completion.conf`
к `news113-import.timer`. При загрузке планировать первую проверку через пять
минут, последующие — через пять минут после завершения службы импорта.
Пропущенные во время долгой передачи календарные запуски не восполнять.
Проверять время завершения и следующего запуска по журналу systemd.
Для службы импорта на OMV установить лимит 55 минут через
`deployment/e8/omv/news113-import.service.d/60-transfer-timeout.conf`.
Этот лимит ограничивает время передачи и проверки, срок допуска остаётся прежним.
При смене поколения во время проверки сохранять отказ при несовпадении
плана. Не подписывать устаревшие входы и не менять сроки допуска.

Только для компонента `media` контрольной точки `news-vm113-<12 hex>` создавать
TAR с gzip уровня 1. Сохранить путь артефакта, проверять длину и SHA-256
упакованных байтов, после восстановления сверять исходный перечень файлов,
содержимое и права. Читать и прежние несжатые TAR. При расчёте места учитывать
одновременно архив и распакованную копию, затем архив и копию наблюдателя.
Проверить время захвата, давление ввода-вывода и автоматическое обновление
допуска в рабочем цикле до признания перехода завершённым.

## NEWS RU на VM113. Решение владельца от 20 декабря 2026 года

Для действующего реестра RSS разрешён автоматический выпуск в SPB News 24/7 в MAX и Telegram без предварительного показа текста. Использовать единственный news113-auto.timer и политику news_ru_auto_v1. Исключить 47news, ДП и АиФ. Проверять права каждого материала, свежесть, факты, дубли, паузы и неизменность реестра. Два согласования точной ревизии, времени и адресатов фиксировать в одной транзакции. Отправлять параллельно, результат сверять чтением каждого канала отдельно. При неизвестном исходе исключить повтор до сверки. Сохранять ручную паузу. Прямое использование материалов Telegram и MAX в модели ожидает отдельных разрешений. Для остальных редакций действуют прежние правила.
