# Этап 0. Манифест переносимых источников

Дата: 2026-11-07, Europe/Moscow. Статус: манифест этапа 0.

Манифест связывает стенд [recept-dev](STAGE0_VM_STAND.md), исходную базу кода и переносимые ресурсы. Переносимые компоненты определены в [поэтапном плане](../IMPLEMENTATION_PLAN.md), раздел «Что переносим из существующего проекта». Данные исходного проекта описаны по факту; манифест не включает секреты и runtime-данные.

## Исходная база

- Пакет `max-postiz-agent` 0.11.9 (версия синхронна в `pyproject.toml` и `src/max_postiz_agent/__init__.py`).
- Python >=3.12.
- Git HEAD `c68a463a1e906518291f9830107639684425503e`, ветка `codex/publication-chain-reliability`.

## Ключевые модули `src/max_postiz_agent`

| Файл | Строк | Назначение |
| --- | --- | --- |
| collectors.py | 177 | RSS/HTML/messenger-коллекторы |
| network.py | 140 | ограниченный HTTP (DNS pinning, TLS SNI) |
| json_source.py | 85 | JSON API ingestion, bounded pagination |
| translation.py | 335 | EN→RU перевод, независимые editorial gates |
| translation_chunks.py | 314 | durable plan/input/raw до парсинга, без fallback |
| article_quality.py | 1088 | локальная проверка перевода |
| automatic_correction.py | 511 | одна аудируемая правка, никогда не approve/send |
| article_repair.py | 467 | ограниченный repair |
| media.py | 121 | проверка изображений |
| article_images.py | 390 | качество/права изображений, прямой GET |
| video_tools.py | 208 | video QA |
| article_reserve.py | 1111 | durable claims резерва и доставка в слот |
| hourly_reserve.py | 369 | почасовой контроллер, exact approval/dispatch |
| holidays.py | 173 | праздники/паузы |
| calendar_schedule.py | 38 | валидация даты и слота |
| panel_calendar.py | 106 | серверный обработчик календаря |
| postiz.py | 173 | публичный API Postiz без неявного retry мутаций |
| max_bridge.py | 475 | review/статус, одобрение только владельца |
| browser_publisher.py | 116 | публикация через project-owned browser profile |
| adapters.py | 402 | stateless generation OpenCode, результаты доставки MAX |
| server_api.py | 146 | — |
| hub_models.py | 142 | SQLAlchemy multi-platform |
| db.py | 339 | PostgreSQL locking, single-writer SQLite dev |
| service.py | 1050 | сбор, editorial workflow, резервации, outbox |
| article_sources.py | 168 | проверка прав и URL источника |
| backup.py | 252 | шифрованный portable state, restore только в пустую установку |
| portability.py | 42 | архив Windows→Linux без секретов |

Всего в пакете 71 модуль.

## Прочие значимые модули

`api.py` 676; `hub.py` 1013; `hub_cli.py` 143; `hub_api.py` 330; `article_cycle.py` 1846; `article_repair_cycle.py` 993; `automatic_policy.py` 627; `automatic_migration.py` 222; `server_cycle.py` 428; `server_science.py` 730; `server_nasa.py` 596; `server_sources.py` 345; `server_state.py` 300; `browser_worker.py` 826; `human_review.py` 306; `completed_review.py` 284; `image_pipeline.py` 750; `hybrid.py` 685; `reddit.py` 269 / `reddit_intake.py` 237 / `reddit_mail.py` 183 (выключенный пример, не рабочий авторежим); `config.py` 234; `cli.py` 290.

## deployment/

- `deployment/postiz/` — compose.yaml, .env.example, dynamicconfig, images.lock.yaml, upstream-manifest.json.
- `deployment/postiz-max/` — 35 файлов: Dockerfile.*, compose.bridge.yaml, TS-интеграция max-browser provider и editorial-панели, patch/build/test-скрипты `.cjs`, манифесты.
- `deployment/linux/` — 30 файлов: compose.yaml, Dockerfile.postiz, bootstrap.sh, check-stack.py, verify-runtime.py, legacy_guard.py, restore-databases.sh, nginx-конфы, 8 systemd unit'ов `max-postiz-*`, QA-скрипты.
- `deployment/translation/` — 27 файлов: madlad_service.py, madlad_ssh_stdio.py, candle_t5_worker.rs, candle-t5-causal-position.patch, models.lock.json, argos-model.lock.json, systemd-юниты перевода, benchmarks.
- Дополнительно: `deployment/proxmox/` (guard-eno1-tso.sh), `deployment/comfy/` (nodes_vm109), `deployment/upstream/`.

## Зависимости

| Lock-файл | Пакетов | Ключевые пакеты |
| --- | --- | --- |
| requirements.lock | 40 | fastapi 0.142.2, uvicorn 0.54.0, SQLAlchemy 2.0.54, alembic 1.20.0, psycopg 3.3.6, pydantic 2.13.5, httpx 0.28.1, cryptography 49.0.0, jsonschema 4.26.0, beautifulsoup4 4.15.0, feedparser 6.0.14, opentelemetry-api 1.45.0, tzdata 2026.5 |
| requirements-browser.lock | — | playwright 1.63.0, pyee 13.0.1, greenlet 3.5.6 |
| requirements-images.lock | — | onnxruntime 1.31.0, Pillow 12.3.0, tokenizers 0.23.3, numpy 2.5.3 |
| requirements-deployment.lock | — | PyYAML 6.0.3 |

Selenium в зависимостях нет; браузерная автоматизация — Playwright.

## Тесты

В `tests/` 132 файла. Обязательный исходный набор при переносе:

| Файл | Строк |
| --- | --- |
| test_article_reserve_store | 330 |
| test_article_reserve_preparation | 685 |
| test_reserve_delivery_atomic | 76 |
| test_reserve_preclick_recovery | 465 |
| test_translation | 415 |
| test_translation_provenance | 58 |
| test_translation_madlad_policy | 132 |
| test_article_quality_dedicated | 181 |
| test_max_bridge | 237 |
| test_bridge_mutation_cas | 196 |
| test_repaired_delivery | 101 |
| test_article_images | 624 |
| test_browser_article_image | 653 |
| test_panel_calendar_settings | 181 |
| test_api_adapters_backup | 170 |

## Миграции

Alembic, 8 версий: `0001_initial`, `0002_hybrid`, `0003_multiplatform`, `0004_variant_metadata`, `0005_max_browser_bridge`, `0006_reddit_intake`, `0007_editorial_server`, `0008_article_reserve`.

## Не переносить

- `.env.local` — только имена ключей (значения не переносятся): APP_AUTH_SECRET, APP_EDITOR_SECRET, APP_VIEWER_SECRET, MAX_WEBHOOK_SECRET, TELEGRAM_WEBHOOK_SECRET, MAX_EXISTING_BROWSER_PROFILE, HUB_BACKUP_KEY, POSTIZ_BASE_URL, POSTIZ_API_KEY, MAX_POSTIZ_BRIDGE_KEY, DATABASE_URL, TEST_DATABASE_URL. Шаблон — `.env.example`.
- `data/` — 1669 записей runtime-отчётов, `postgres/`, `browser-publications/`.
- Cookies и browser-профили.
- Config-файлы с секретами по `.gitignore` (config/app.json, config/secrets.env, config/sources.json, config/publishing.json, config/translation.json и другие).
- `.venv`, `node_modules`, build/dist, логи, кэши.

Перенос данных — только через `backup.py`: шифрованный portable state и restore в пустую установку.

## Лицензии

- LICENSE-файла в исходной базе нет, поле `license` в `pyproject.toml` отсутствует — лицензионный пробел, подлежит устранению до поставки.
- `package.json`: `max-channel-agent-runtime` 0.2.0, private; зависимость `@opencode/cli` 2.0.17 (pinned).

## Замечания

- Reddit-модули переносить как код-спецификацию и не выдавать за работающий авторежим: пример выключен, OAuth-приложение не создано.
- systemd unit'ы `deployment/linux` завязаны на имена `max-postiz-*` и хост-инфраструктуру (Proxmox, novnc, eno1-tso) — переносить с адаптацией под ВМ 130.
- `portability.py` и `backup.py` уже реализуют часть переносимости: архив без секретов и шифрованный restore.
- Версию пакета переносить согласованно из двух файлов (`pyproject.toml` и `src/max_postiz_agent/__init__.py`).

## Состояние переноса (2026-11-07)

Исходники переданы в ВМ 130 (/home/recept/src/max-postiz-agent) через git archive HEAD c68a463a — 490 файлов, sha256 архива f944878fa98fc31fcdb1e22ab096483576ca0567b89182163a6dcc028376c2b2, проверка отсутствия секретов и каталога data/ пройдена; маркер STAGE0_MANIFEST.txt создан.
