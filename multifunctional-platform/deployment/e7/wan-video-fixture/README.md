# Проверочный клип Wan 2.1

Синтетическая сцена с парусником использует seed 42, восемь шагов Euler и
девять кадров по 192 × 192 пикселя при 8 кадрах/с. Граф использует штатные
узлы ComfyUI. Параметры сцены взяты из примера поставки агента 0.15.28.
[Пример Wan для ComfyUI](https://comfyanonymous.github.io/ComfyUI_examples/wan/)

`sources.lock.json` закрепляет ревизию, размеры и хеши трёх файлов.
Разместите их в подкаталогах `models/diffusion_models`, `models/text_encoders`
и `models/vae` соответственно. Имена файлов должны совпадать с графом.
[Файлы модели](https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/tree/d6258323e18f14c60d37899da97ca555f3118259)
· [Лицензия upstream](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B/blob/37ec512624d61f7aa208f7ea8140a131f93afc9a/LICENSE.txt)

В окружении агента 0.15.28 выполните
`python ../sd15-image-fixture/prepare_instance.py <новый-каталог> --wan`
из каталога этой инструкции. Команда создаёт экземпляр через механизм E3
и сверяет весь граф, подготовленный штатным ComfyUI.prepare, с workflow.json.
Для внутреннего адреса comfyui:8188 контрольная привязка равна
`a773976502975415d35a5b6c81534d215392c312ad9828a94a6b23519d8bfc14`.
Получение видео проверяется отдельным запуском обработчика на VM113.
