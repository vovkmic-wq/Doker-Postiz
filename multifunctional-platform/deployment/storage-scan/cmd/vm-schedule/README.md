# vm-schedule для VM113

Команда Linux amd64 вычисляет окно резервирования без записи, сетевых запросов, запуска служб или выдачи допуска. Собрать из storage-scan: `CGO_ENABLED=0 go build -trimpath -o /tmp/news113-vm-schedule ./cmd/vm-schedule`. Проверки: `go test -count=1 ./cmd/vm-schedule`, `go vet ./cmd/vm-schedule`.

Запускать от существующей учётной записи с доступом к каталогу `/srv/max-postiz-e1/news-ru-storage-observation-v2`. Корень задаётся программой и доверяется системной конфигурации. Внутри него файлы и каталоги не должны быть символическими ссылками. Размер файла до 1 МиБ.

* admission/cycle-pins-state.json содержит принятые sequence и manifest_sha256.
* pins-trust/policy.pub.pem и pins-trust/verifier.pub.pem содержат открытые ключи Ed25519.
* admission/policy.json, pins/cycle-pins.json, pins/renewal.json, pins/backup.json, pins/restore.json составляют вход renewal.Inspect.
* Повторное чтение принятого состояния и манифеста выявляет смену поколения во время проверки.

При успехе код 0 и один JSON в stdout. Времена UTC RFC3339 с дробной частью при её наличии. Поля sequence, manifest_sha256 и checkpoint_id относятся к предшественнику. start, deadline, switch_by, budget_seconds, retry_seconds, projected_bytes, rate_bytes_per_second соответствуют pinned_plan из profiles/news_backup_schedule.py. slack_seconds равен запасу относительно полного бюджета на текущий момент. warn истинен при запасе ≤ 300 секунд или status, отличном от OK. Состояния renewal.Window.Status — OK, CAPTURE_LATE, SIGNER_LATE, RETRY_RESERVE_USED, EXPIRED. При ошибке код 1 и диагностика в stderr. При смене поколения перечитать входы следующим вызовом.

В обоих местах принятия решения (news113-full-checkpoint и run_due) вызывать без параметров под штатной блокировкой, сверять принятое поколение, отдельно проверять отсутствие незавершённой копии и действующие предохранители. Только action=start означает наступление срока копирования, wait означает ожидание. Даже при EXPIRED разрешено запланировать восстановительную копию, старое доказательство не даёт разрешения на RSS или подготовку. Уведомления и блокировки остаются у вызывающей стороны. При проверенном новом архиве, уже переданном на импорт, использовать `--verified-successor` только для диагностики задержки подписанта. Тогда action=continue, а slack_seconds остаётся консервативной оценкой полного цикла. Флаг не проверяет архив.

Сначала сравнить решение с действующим Python без второго исполнителя, включая начало окна и истечение срока. При расхождении сохранить прежний планировщик. Для отката восстановить вызовы Python в обоих местах без изменения данных и расписания.
