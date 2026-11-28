"""Аутентифицированный Postiz API для профилей и ручного разрешения опроса."""

from __future__ import annotations

import re
from typing import Any, Callable, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from registry import (RegistryError, apply_profile_command, bind_target, get_current_profile,
                      get_source_polling_activation, set_source_polling_activation)


UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
PLATFORM_CONTRACT_VERSION = "1"
PLATFORM_CONTRACT_DIGEST = (
    "sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61"
)


def require_platform_contract(
    x_editorial_contract_version: str | None = Header(default=None),
    x_editorial_contract_digest: str | None = Header(default=None),
) -> None:
    """Отклонить запрос, если версия или digest контракта не совпадает."""
    if (x_editorial_contract_version != PLATFORM_CONTRACT_VERSION
            or x_editorial_contract_digest != PLATFORM_CONTRACT_DIGEST):
        raise HTTPException(status_code=400, detail={"code": "CONTRACT_VERSION_UNSUPPORTED"})


class ProfileCommand(BaseModel):
    """Строгая команда сохранения профиля с ожидаемой revision для CAS."""
    model_config = ConfigDict(extra="forbid", strict=True)
    command_id: StrictStr = Field(pattern=UUID_PATTERN)
    expected_revision: StrictStr | None = Field(default=None, pattern=r"^sha256:[a-f0-9]{64}$")
    config: dict[str, Any]


class TargetBindingCommand(BaseModel):
    """Запрос на постоянное закрепление MAX/Telegram target за экземпляром."""
    model_config = ConfigDict(extra="forbid", strict=True)
    command_id: StrictStr = Field(pattern=UUID_PATTERN)
    platform: StrictStr
    target_id: StrictStr = Field(min_length=1, max_length=256)
    instance_id: StrictStr = Field(min_length=3, max_length=48)


class SourceActivationCommand(BaseModel):
    """Команда ручного включения/паузы сбора источников, не публикации."""
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["SourcePollActivationCommand/v1"] = Field(alias="schema")
    command_id: StrictStr = Field(pattern=UUID_PATTERN)
    expected_profile_revision: StrictStr = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    expected_activation_revision: StrictInt = Field(ge=0)
    state: Literal["paused", "polling"]
    source_ids: list[StrictStr] = Field(max_length=100)


def attach_profile_api(app: FastAPI, *, connection_factory: Callable[[], Any], owner_dependency,
                       scope_instance_id: str | None = None, recipe_schedule_reader=None, finance_reader=None) -> None:
    """Подключить маршруты профиля к существующему аутентифицированному Postiz API.

    Фабрика передаёт короткоживущие подключения к отдельной control DB. Необязательный
    ``scope_instance_id`` ограничивает операции одним экземпляром. Активация
    разрешает только опрос источников; адаптер не публикует и не отправляет.
    """
    def run(action):
        """Выполнить DB-операцию и преобразовать RegistryError в HTTP-ответ."""
        try:
            with connection_factory() as connection:
                return action(connection)
        except RegistryError as error:
            code = error.code
            status = 404 if code == "INSTANCE_UNKNOWN" else 409 if code in {
                "REVISION_CONFLICT", "COMMAND_ID_REUSED", "TARGET_ALREADY_OWNED", "PROFILE_IMMUTABLE",
                "PROFILE_POLLING_ACTIVE", "ACTIVATION_REVISION_CONFLICT",
                "ACTIVATION_COMMAND_ID_REUSED", "ACTIVATION_PROFILE_REVISION_CONFLICT",
                "POLL_PAUSE_PENDING", "PAUSE_ALREADY_PENDING"
            } else 500 if code in {"ACTIVATION_COMMIT_UNKNOWN", "ACTIVATION_EVENT_CORRUPT"} else 422
            raise HTTPException(status_code=status, detail={"code": code}) from None

    def enforce_instance_scope(instance_id: str) -> None:
        """Скрыть экземпляры вне закреплённой области API как несуществующие."""
        if scope_instance_id is not None and instance_id != scope_instance_id:
            raise HTTPException(status_code=404, detail={"code": "INSTANCE_UNKNOWN"})

    @app.get("/internal/editorial/profile-instances",
             dependencies=[Depends(owner_dependency), Depends(require_platform_contract)])
    def list_instances():
        """Вернуть сводку профилей и polling activation в разрешённой области."""
        def query(connection):
            """Считать список экземпляров с текущим состоянием опроса."""
            with connection.cursor() as cursor:
                statement = (
                    "SELECT i.instance_id, i.profile_id, i.current_revision, "
                    "COALESCE(a.state, 'paused'), COALESCE(a.activation_revision, 0), "
                    "COALESCE(jsonb_array_length(a.source_ids), 0), "
                    "EXISTS (SELECT 1 FROM editorial_control.source_poll_pause_requests p "
                    "WHERE p.instance_id=i.instance_id AND p.state='pending'), "
                    "(SELECT count(*) FROM editorial_control.source_poll_leases l "
                    "WHERE l.instance_id=i.instance_id AND l.state='active') "
                    "FROM editorial_control.instances i LEFT JOIN editorial_control.profile_activation_state a "
                    "USING(instance_id)"
                )
                if scope_instance_id is None:
                    cursor.execute(statement + " ORDER BY i.instance_id")
                else:
                    cursor.execute(statement + " WHERE i.instance_id = %s ORDER BY i.instance_id",
                                   (scope_instance_id,))
                rows = cursor.fetchall()
            return [{"instance_id": row[0], "profile": row[1], "revision": row[2],
                     "profile_state": "paused",
                     "polling_state": "pause_pending" if row[6] else row[3],
                     "activation_revision": row[4], "enabled_sources": row[5],
                     "in_flight_polls": row[7]}
                    for row in rows]
        return run(query)

    @app.get("/internal/editorial/profile-instances/{instance_id}/finance-digest",
             dependencies=[Depends(owner_dependency), Depends(require_platform_contract)])
    def finance_digest(instance_id: str):
        """Вернуть read-only сводку finance для экземпляра в разрешённой области."""
        enforce_instance_scope(instance_id)
        if scope_instance_id is None:
            raise HTTPException(404, detail={"code": "INSTANCE_UNKNOWN"})
        profile = run(lambda connection: get_current_profile(connection, instance_id))
        if not profile or profile["config"]["profile"] != "finance":
            raise HTTPException(404, detail={"code": "INSTANCE_UNKNOWN"})
        if finance_reader is None:
            raise HTTPException(503, detail={"code": "FINANCE_DIGEST_UNAVAILABLE"})
        from finance_profile_view import FinanceViewUnavailable
        try:
            return finance_reader(profile)
        except FinanceViewUnavailable:
            raise HTTPException(503, detail={"code": "FINANCE_DIGEST_UNAVAILABLE"}) from None

    @app.get("/internal/editorial/profile-instances/{instance_id}/recipe-schedule/{kind}",
             dependencies=[Depends(owner_dependency), Depends(require_platform_contract)])
    def recipe_schedule(instance_id: str, kind: Literal["reserve", "slot"], cursor: str | None = None):
        """Прочитать страницу резерва или слотов рецептов; cursor передаётся без изменений."""
        enforce_instance_scope(instance_id)
        if scope_instance_id is None:
            raise HTTPException(404, detail={"code": "INSTANCE_UNKNOWN"})
        record = run(lambda connection: get_current_profile(connection, instance_id))
        if not record or record["config"]["profile"] != "recipes":
            raise HTTPException(404, detail={"code": "INSTANCE_UNKNOWN"})
        if cursor is not None and not re.fullmatch(r"[A-Za-z0-9_-]{16,512}", cursor):
            raise HTTPException(422, detail={"code": "RECIPE_SCHEDULE_CURSOR_INVALID"})
        if recipe_schedule_reader is None:
            raise HTTPException(503, detail={"code": "RECIPE_SCHEDULE_UNAVAILABLE"})
        from recept_http import ReceptClientError, ReceptRequestRejected
        try:
            page = recipe_schedule_reader(kind, cursor)
        except ReceptRequestRejected as exc:
            if cursor and exc.status_code == 400:
                raise HTTPException(422, detail={"code": "RECIPE_SCHEDULE_CURSOR_INVALID"}) from None
            raise HTTPException(503, detail={"code": "RECIPE_SCHEDULE_UNAVAILABLE"}) from None
        except (ReceptClientError, ValueError, KeyError):
            raise HTTPException(503, detail={"code": "RECIPE_SCHEDULE_UNAVAILABLE"}) from None
        return {"schema": "RecipeSchedule/v1", "instance_id": instance_id, "kind": kind, **page}

    @app.get("/internal/editorial/profile-instances/{instance_id}/activation")
    def read_activation(instance_id: str,
                        _owner=Depends(owner_dependency),  # noqa: B008
                        _contract=Depends(require_platform_contract)):  # noqa: B008
        """Прочитать ручное разрешение опроса; неизвестный экземпляр даёт 404."""
        enforce_instance_scope(instance_id)
        value = run(lambda connection: get_source_polling_activation(connection, instance_id))
        if value is None:
            raise HTTPException(status_code=404, detail={"code": "INSTANCE_UNKNOWN"})
        return value

    @app.put("/internal/editorial/profile-instances/{instance_id}/activation")
    def set_activation(instance_id: str, command: SourceActivationCommand,
                       actor=Depends(owner_dependency),  # noqa: B008
                       _contract=Depends(require_platform_contract)):  # noqa: B008
        """Записать polling-only состояние по ожидаемой revision профиля и активации."""
        enforce_instance_scope(instance_id)
        return run(lambda connection: set_source_polling_activation(
            connection, command_id=command.command_id, actor=actor, instance_id=instance_id,
            expected_profile_revision=command.expected_profile_revision,
            expected_activation_revision=command.expected_activation_revision,
            state=command.state, source_ids=command.source_ids))

    @app.get("/internal/editorial/profile-instances/{instance_id}",
             dependencies=[Depends(owner_dependency), Depends(require_platform_contract)])
    def read_instance(instance_id: str):
        """Вернуть текущую неизменяемую конфигурацию одного экземпляра."""
        enforce_instance_scope(instance_id)
        value = run(lambda connection: get_current_profile(connection, instance_id))
        if value is None:
            raise HTTPException(status_code=404, detail={"code": "INSTANCE_UNKNOWN"})
        return {"instance_id": instance_id, **value}

    @app.get("/internal/editorial/profile-target-bindings",
             dependencies=[Depends(owner_dependency), Depends(require_platform_contract)])
    def list_target_bindings():
        """Перечислить закреплённые адресаты только в разрешённой области."""
        def query(connection):
            """Считать привязки адресатов с учётом области экземпляра."""
            with connection.cursor() as cursor:
                statement = "SELECT platform, target_id, instance_id, bound_at FROM editorial_control.target_bindings"
                if scope_instance_id is None:
                    cursor.execute(statement + " ORDER BY platform, target_id")
                else:
                    cursor.execute(statement + " WHERE instance_id = %s ORDER BY platform, target_id",
                                   (scope_instance_id,))
                rows = cursor.fetchall()
            return [{"platform": row[0], "target_id": row[1], "instance_id": row[2],
                     "bound_at": row[3]} for row in rows]
        return run(query)

    @app.put("/internal/editorial/profile-instances/{instance_id}")
    def save_instance(instance_id: str, command: ProfileCommand,
                      actor=Depends(owner_dependency),  # noqa: B008
                      _contract=Depends(require_platform_contract)):  # noqa: B008
        """Сохранить приостановленный профиль с проверкой ID и CAS revision."""
        enforce_instance_scope(instance_id)
        if command.config.get("instance_id") != instance_id:
            raise HTTPException(status_code=422, detail={"code": "INSTANCE_ID_MISMATCH"})
        return run(lambda connection: apply_profile_command(
            connection, command_id=str(command.command_id), actor=actor, config=command.config,
            expected_revision=command.expected_revision))

    @app.post("/internal/editorial/profile-target-bindings")
    def claim_target(command: TargetBindingCommand,
                     actor=Depends(owner_dependency),  # noqa: B008
                     _contract=Depends(require_platform_contract)):  # noqa: B008
        """Закрепить адресат; операция не включает профиль и не отправляет публикации."""
        enforce_instance_scope(command.instance_id)
        return run(lambda connection: bind_target(
            connection, command_id=str(command.command_id), actor=actor, platform=command.platform,
            target_id=command.target_id, instance_id=command.instance_id))
