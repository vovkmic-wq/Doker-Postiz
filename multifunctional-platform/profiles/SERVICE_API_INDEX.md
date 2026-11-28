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

Пути выше извлечены из route decorators в указанном исходном дереве. Они не
подтверждают, что сервис развернут, доступен, прошёл runtime-приёмку или имеет
одинаковую авторизацию с соседним сервисом. Для подробных схем запросов и ответов
см. handlers, модели и versioned contracts, используемые конкретным сервисом.
Внешние отправки или необратимые операции нельзя проверять этим индексом.
