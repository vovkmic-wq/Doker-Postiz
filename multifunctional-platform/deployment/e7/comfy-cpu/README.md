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

Веса, граф, prompt и согласование прав принадлежат экземпляру. Они задаются отдельно от образа. В `COMFY_TEST_CHECKPOINT_DIR` должен находиться ровно тот проверенный safetensors, имя которого закреплено входом CheckpointLoaderSimple. Монтируйте тот же файл из единственного экземпляра байтов в `COMFY_MODEL_ROOT` worker согласно его pin. Для изолированного теста задайте `COMFY_CPU_IMAGE` реальным image ID, соедините `compose.comfy-cpu.yaml` с `profiles/compose.media-generation.yaml` и тестовыми хранилищами. Внутренняя сеть `comfy_test` предоставляется только worker и ComfyUI. Провайдер не публикует порт на хост. Начальное ограничение — два CPU, 7 GiB памяти; фактическое потребление устанавливается измерением в VM113.

Штатная проверка `/system_stats` должна подтвердить CPU. Затем передайте один синтетический запрос через существующий worker 0.15.28. Он проверяет закреплённые граф и модель и использует стандартные `/prompt`, `/history`, `/view`. Зафиксируйте ID задания, размеры, SHA выходных байтов, ответ QA и итог C05. При неизвестном исходе сохраняйте журнал и output volume для сверки. Квитанция сборки или HTTP health отличается от квитанции фактически полученного изображения. Production approval и отправки в A12 отсутствуют.

Проверенный комплект на D: содержит исходники и все wheels. В синтетическом стенде зафиксированы 93 активные зависимости метаданных Linux CPython 3.12. Распакованные файлы wheels занимают 1 595 911 358 байт до учёта базового образа и Docker-кэша. Нормализованный tar-контекст — 464 742 400 байт, SHA-256 `f0715295dad5e3ab330db2dcc572a09bef2c571cef486d2a786a0e921c6ddc9b`.
