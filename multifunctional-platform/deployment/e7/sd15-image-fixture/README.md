# Фиксированный сценарий генерации изображения на стенде

Для проверки E7 используется один предметный кадр: жёлтая керамическая чашка
на голубом столе. Формат 512×512, batch 1, 16 шагов Euler, seed 11328.
Граф использует обычные узлы ComfyUI. `workflow.json` содержит все входы,
`pin.json` привязывает граф и файл checkpoint к штатному валидатору 0.15.28.
Тестовый результат предназначен для локального просмотра и проверки байтов.

| Артефакт | Проверяемое значение |
|---|---|
| Идентификатор модели в сценарии | `sd15-emaonly-fixture` |
| Файл | `models/checkpoints/v1-5-pruned-emaonly.safetensors` |
| Размер по метаданным LFS | 4 265 146 304 байта |
| SHA-256 по метаданным LFS | `6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa` |
| SHA-256 графа по fingerprint агента | `6046c2a5304f1e2c2bdc484a6081571e72411531dc1942a4a7bd17f54a71ad34` |
| SHA-256 исходных байтов README модели | `2079161f9df7524bd9eca5e53ff5911271b8551e0f868b7b5a92b84776df28a3` |
| SHA-256 исходных байтов license.txt | `be351ebe7ac01bcdbb018639aadcfd38f136b7dc3f2a3d4d3a24db51d1b210ef` |

Издатель зеркала указывает CreativeML Open RAIL-M; текст условий включает
ограничения использования. Храните сами веса вне Git. При подготовке стенда
сверьте SHA-256 полного файла перед загрузкой в backend. Для приёмки нужны
фактический запуск, выходной PNG, проверка размеров, прав, бюджета и дедлайна.
Этот тест не включает внешнюю публикацию и не выбирает модель для продакшена.
[Закреплённый checkpoint](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/blob/451f4fe16113bff5a5d2269ed5ad43b0592e9a14/v1-5-pruned-emaonly.safetensors),
[карточка модели](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/blob/451f4fe16113bff5a5d2269ed5ad43b0592e9a14/README.md),
[текст условий](https://huggingface.co/spaces/CompVis/stable-diffusion-license/blob/14d42d09bffd871b1666a084fc954a50cff72ac0/license.txt).
