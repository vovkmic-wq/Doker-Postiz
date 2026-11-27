# CPU ComfyUI для проверки изображения A12

Провайдер использует исходники [ComfyUI v0.46.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.46.0) из коммита `a277b5bf213e8a44fa34817b7770b54f86ef4cea` и CPython 3.12 из проверенного E1. В отдельном venv устанавливаются CPU-сборки PyTorch 2.10.0 и torchvision 0.25.0. Их URL и SHA сверены с [официальным индексом CPU](https://download.pytorch.org/whl/cpu/). Размер архива исходников — 12 984 604 байт. В `runtime.lock.json` перечислены 74 wheel на 451 640 601 байт с полными SHA-256 и URL Linux x86-64 для glibc 2.36. Входные зависимости взяты из requirements закреплённого коммита. Для headless API исключены опциональная галерея шаблонов и встроенная документация, загрузку которых upstream обрабатывает отдельно. Штатный frontend package и встроенные узлы SD сохранены.

Сборочный контекст можно подготовить на Windows, без WSL. Сетевой доступ нужен только для получения артефактов. Задайте новый каталог в игнорируемом дереве данных:

```sh
python stage_context.py /path/to/ignored/comfy-context
python stage_context.py /path/to/ignored/comfy-context --verify-only
```

Перенесите полученный каталог на тестовую VM. Сверьте SHA архива до распаковки и проверьте контекст тем же скриптом. В согласованное окно сборки:

```sh
test "$(docker image inspect -f '{{.Id}}' max-postiz-editorial-e1:0.15.28)" = sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971
docker build --network none --pull=false --build-arg EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28 \
  -t max-postiz-comfy-cpu:a12-0.46.0 /path/to/ignored/comfy-context
```

Веса, граф, prompt и согласование прав принадлежат экземпляру. Они задаются отдельно от образа. Укажите в `COMFYUI_ROOT` каталог, в котором находится `models/checkpoints` с закреплённым safetensors. Worker проверяет граф и SHA-256 из этого корня, а провайдер монтирует его подкаталог по тому же параметру Compose. Для изолированного теста задайте `COMFY_CPU_IMAGE` реальным image ID, соедините `compose.comfy-cpu.yaml` с `profiles/compose.media-generation.yaml` и тестовыми хранилищами. Внутренняя сеть `comfy_test` предоставляется только worker и ComfyUI. Провайдер не публикует порт на хост. Начальное ограничение — два CPU, 7 GiB памяти; фактическое потребление устанавливается измерением в VM113.

Штатная проверка `/system_stats` должна подтвердить CPU. Затем передайте один синтетический запрос через существующий worker 0.15.28. Он проверяет закреплённые граф и модель и использует стандартные `/prompt`, `/history`, `/view`. Зафиксируйте ID задания, размеры, SHA выходных байтов, ответ QA и итог C05. При неизвестном исходе сохраняйте журнал и output volume для сверки. Квитанция сборки или HTTP health отличается от квитанции фактически полученного изображения. Production approval и отправки в A12 отсутствуют.

Проверенный комплект на D: содержит исходники и все wheels. В синтетическом стенде зафиксированы 93 активные зависимости метаданных Linux CPython 3.12. Распакованные файлы wheels занимают 1 595 911 358 байт до учёта базового образа и Docker-кэша. Нормализованный tar-контекст — 464 742 400 байт, SHA-256 `f0715295dad5e3ab330db2dcc572a09bef2c571cef486d2a786a0e921c6ddc9b`.

На VM113 сборка под UID 10001 потребовала задать USER и LOGNAME для PyTorch.
После этой правки SHA-256 нормализованного tar-контекста на D: и в госте —
`45c05b6c000333742de832a6f992e8df9c2842659aa17a9d6b11791cb81235fa`
(464 742 400 байт). Итоговый Docker image ID —
`sha256:c9888036030bbf54dd3f95c35d6340b001c3a3938b8046820cc623b425a99189`.
При запуске этого образа с read-only rootfs и закрытой сетью штатный HTTP API
вернул устройство CPU, точное имя checkpoint SD1.5 и описания всех 12 узлов,
проверяемых для обоих сценариев. Docker зафиксировал OOMKilled=false.

Внутри выделенного корня конкретного теста провайдер монтирует в read-only весь
каталог моделей. Для SD1.5 это checkpoints, для Wan — diffusion_models,
text_encoders и vae. Worker читает те же файлы из своего read-only монтирования.

## Wan video worker

Для video job соедините `profiles/compose.media-generation.yaml` с этим overlay.
Overlay подключает `media-video-generation-worker` к той же закрытой сети
`comfy_test` и задаёт `COMFYUI_BASE_URL=http://comfyui:8188` и
`MEDIA_VIDEO_PIN_FILE=/run/pins/pin.json`. В `MEDIA_VIDEO_PIN_ROOT` передаётся
отдельный read-only каталог с закреплёнными `pin.json`; `COMFYUI_ROOT` содержит
все три указанные pin модельные каталоги. Worker проверяет graph и SHA каждого
файла перед единственным submit, а после неопределённого исхода сверяет history
и queue без повторного submit. Завершённый MP4 проходит отдельный video byte QA,
C05 read-back и остаётся `review_only`, `rights=unknown`, `publishable=false`.

Подготовка wiring и локальные синтетические тесты не являются Wan inference или
приёмкой A12. Они не означают, что video job запускался на VM113.

### Уточнение по отдельной приёмке Wan от 27 ноября 2026

Предыдущее предложение относится к этому CPU wiring-разделу и не описывает
последующее отдельное выполнение. В [Wan fixture](../wan-video-fixture/README.md)
зафиксирован один реальный запуск синтетического video job на VM113 через
закреплённый CPU Compose overlay: MP4 полностью декодирован и прошёл byte QA,
`oom=0`, но пик cgroup составил 9 663 680 512 байт. Это доказывает отдельный
A12 test fixture, а не интеграцию трендов, права на медиа или совместную работу
Wan рядом с четырьмя UI профилями; A22 остаётся открытым.
