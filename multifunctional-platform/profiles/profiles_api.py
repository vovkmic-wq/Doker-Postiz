"""Postiz-authenticated HTTP adapter for the inactive profile registry."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from registry import RegistryError, apply_profile_command, bind_target, get_current_profile


UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


class ProfileCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    command_id: StrictStr = Field(pattern=UUID_PATTERN)
    expected_revision: StrictStr | None = Field(default=None, pattern=r"^sha256:[a-f0-9]{64}$")
    config: dict[str, Any]


class TargetBindingCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    command_id: StrictStr = Field(pattern=UUID_PATTERN)
    platform: StrictStr
    target_id: StrictStr = Field(min_length=1, max_length=256)
    instance_id: StrictStr = Field(min_length=3, max_length=48)


def attach_profile_api(app: FastAPI, *, connection_factory: Callable[[], Any], owner_dependency) -> None:
    """Mount profile routes on the existing authenticated Postiz API app.

    Connections are short-lived and supplied by the caller from the isolated
    profile-control database. This adapter never activates an instance or sends.
    """
    def run(action):
        try:
            with connection_factory() as connection:
                return action(connection)
        except RegistryError as error:
            code = error.code
            status = 404 if code == "INSTANCE_UNKNOWN" else 409 if code in {
                "REVISION_CONFLICT", "COMMAND_ID_REUSED", "TARGET_ALREADY_OWNED", "PROFILE_IMMUTABLE"
            } else 422
            raise HTTPException(status_code=status, detail={"code": code}) from None

    @app.get("/internal/editorial/profile-instances", dependencies=[Depends(owner_dependency)])
    def list_instances():
        def query(connection):
            with connection.cursor() as cursor:
                cursor.execute("SELECT instance_id, profile_id, current_revision "
                               "FROM editorial_control.instances ORDER BY instance_id")
                rows = cursor.fetchall()
            return [{"instance_id": row[0], "profile": row[1], "revision": row[2], "state": "paused"}
                    for row in rows]
        return run(query)

    @app.get("/internal/editorial/profile-instances/{instance_id}",
             dependencies=[Depends(owner_dependency)])
    def read_instance(instance_id: str):
        value = run(lambda connection: get_current_profile(connection, instance_id))
        if value is None:
            raise HTTPException(status_code=404, detail={"code": "INSTANCE_UNKNOWN"})
        return value

    @app.put("/internal/editorial/profile-instances/{instance_id}")
    def save_instance(instance_id: str, command: ProfileCommand,
                      actor=Depends(owner_dependency)):  # noqa: B008
        if command.config.get("instance_id") != instance_id:
            raise HTTPException(status_code=422, detail={"code": "INSTANCE_ID_MISMATCH"})
        return run(lambda connection: apply_profile_command(
            connection, command_id=str(command.command_id), actor=actor, config=command.config,
            expected_revision=command.expected_revision))

    @app.post("/internal/editorial/profile-target-bindings")
    def claim_target(command: TargetBindingCommand,
                     actor=Depends(owner_dependency)):  # noqa: B008
        return run(lambda connection: bind_target(
            connection, command_id=str(command.command_id), actor=actor, platform=command.platform,
            target_id=command.target_id, instance_id=command.instance_id))
