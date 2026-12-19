# Индекс внутренних сервисных API

Этот документ инвентаризирует HTTP-маршруты сервисов платформы, которые не
описаны в [Postiz owner API](API.md). Это индекс исходного кода, а не единая
спецификация протокола: способы аутентификации, схемы, ошибки, повторы и
идемпотентность остаются специфичными для каждого сервиса. Перед вызовом
сверяйте точный handler, его зависимости и versioned contract; не считайте
внутреннее DNS-имя или доступность порта разрешением на внешний вызов.

| Сервис / исходник | HTTP-маршруты | Назначение |
| --- | --- | --- |
| Artifact store — [`artifact_store_api.py`](artifact_store_api.py) | `POST /v1/artifact-store/{begin,write-chunk,finalize,inspect-upload,head,read-chunk,export-manifest,import-begin,import-seal,pin,purge}` | Загрузка/чтение объектов, import/export manifests и управление pins; `purge` — отдельная операция с эффектом |
| Job API — [`job_api_service.py`](job_api_service.py) | `GET /health/ready`; `POST /v1/job-api/{name}` | Готовность и команды именованных durable jobs |
| MAX bridge relay — [`max_bridge_relay.py`](max_bridge_relay.py) | `GET /health/live`; `POST /v1/max-bridge/dispatch` | Передача команды MAX bridge; маршрут может пересекаться с внешним эффектом и требует проверки точного dispatch contract |
| MAX browser service — [`max_browser_service.py`](max_browser_service.py) | `GET /health/live`; `POST /v1/max-browser/send` | Работа browser transport; перед вызовом обязательна сверка durable attempt, target ownership и unknown-state правил |
| Media QA — [`media_qa_service.py`](media_qa_service.py) | `GET /health/ready`; `POST /v1/media/qa`; `POST /v1/media/video-qa` | Проверки изображения и видео до дальнейшего использования |
| NEWS model gateway — [`model_gateway_service.py`](model_gateway_service.py) | `GET /health/live`; `GET /health/ready`; `GET /v1/models`; `POST /v1/chat/completions` | Внутренний OpenAI-compatible шлюз с уникальным Bearer token и серверной политикой экземпляра; доступны только закреплённые Qwen aliases; нет маршрутов к данным профиля или внешней публикации |
| Recipe model HTTP — [`recipe_model_http.py`](recipe_model_http.py) | `POST`-маршруты из `contracts/recipes-v1/specs/integration/openapi.json` для операций `model.*`, `opencode.*`, `translation.*`, `review-runtime.*`; `GET /v1/models`; `POST /v1/chat/completions`; `GET /health` | Аутентифицированный HTTP-адаптер синтетического острова моделей; role `S12`–`S15` ограничивает операции. Контрактные пути и схемы берутся из версионированного OpenAPI и `ROLE_HANDOFFS.json` |
| State store — [`state_store_service.py`](state_store_service.py) | Операции `GET`/`POST`, собранные из `contracts/recipes-v1/specs/integration/openapi.json` и таблицы разрешений сервиса; `GET /health/live`; `GET /health/ready` | Durable state/claims/effects API. Набор путей зависит от выбранной роли, credentials и доступных операций; S03 `state.use_effect` может вернуть reason-coded `429` до consume при storage admission denial; см. закреплённые OpenAPI/ROLE_HANDOFFS и `S03` contract |
| Artifact store health — [`artifact_store_service.py`](artifact_store_service.py) | `GET /health/live`; `GET /health/ready` | Liveness и readiness хранилища. Основные операции загрузки/чтения перечислены в строке Artifact store выше |

Маршруты с фиксированными путями извлечены из route decorators; контрактные
маршруты определяются указанной версией OpenAPI и таблицами разрешённых операций.
Они не
подтверждают, что сервис развернут, доступен, прошёл runtime-приёмку или имеет
одинаковую авторизацию с соседним сервисом. Для подробных схем запросов и ответов
см. handlers, модели и versioned contracts, используемые конкретным сервисом.
Внешние отправки или необратимые операции нельзя проверять этим индексом.
